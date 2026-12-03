"""Review findings OVH-1..OVH-6 on bench/overhead.py (the contract-overhead bench).

Every test runs the bench's own code at n=16 with a few repetitions. The
assertions are about what each layer computes, which engine-side work it does
and how the results are recorded, never about timings: those are Python
vehicle costs and too noisy at this size to test.

Where a test can observe the defect without the fixed bench's new result
fields (OVH-1 programming count, OVH-2 lu_solve count, OVH-3 kernel outputs,
OVH-4 payload and exact byte records, OVH-5 cost cells), it does that first,
so that it fails on the old bench for the reason the finding gives.
"""
from __future__ import annotations

import collections
import json
import sys

import numpy as np
import pytest

from bench import overhead as ov
from eca import mlog
from eca.boundary import EngineSession
from eca.engines.api import Call, ExecContext
from eca.engines.loader import load_manifest

REPS, WARM = 6, 1


@pytest.fixture(autouse=True)
def _scratch_log(tmp_path, monkeypatch):
    """No test here may write to evidence/: every log goes to tmp_path."""
    path = tmp_path / "ref-impl.jsonl"
    monkeypatch.setattr(mlog, "LOG_PATH", str(path))
    return path


def _all(n=16):
    return ov.cases([n]) + ov.extra_cases([n])


def _case(name: str, cache: str | None = None):
    """The case called `name` (with ' cache=<cache>' when given). The old
    bench had one digital64 solve case without the suffix; accept it so that
    the tests below fail on its behaviour, not on the name."""
    full = f"{name} cache={cache}" if cache else name
    cs = [c for c in _all() if c.name == full] or [c for c in _all() if c.name == name]
    assert len(cs) == 1, (full, [c.name for c in _all()])
    return cs[0]


def _capture(monkeypatch, patch=None) -> list:
    """Make measure()'s load_manifest hand us the handle it loads (and let a
    test patch the freshly imported engine module before the case uses it)."""
    got = []
    real = ov.load_manifest

    def lm(path, config=None):
        h = real(path, config)
        if patch:
            patch(h)
        got.append(h)
        return h

    monkeypatch.setattr(ov, "load_manifest", lm)
    return got


def _module(h):
    return sys.modules[type(h.instance).__module__]


def _setup(case, h, rng):
    """(inputs, l0, l0b) of a case, for the new Setup and the old 4-tuple."""
    s = case.make(h, rng)
    if isinstance(s, tuple):                   # old bench: (inputs, params, bare, seed)
        return s[0], s[2], None, s[1], s[3]
    return s.inputs, s.l0, s.l0b, s.params, s.seed


def _records(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


# ------------------------------------------------------------------ OVH-1 --
def test_ovh1_analog_array_programmed_once(monkeypatch):
    """The analog engine has one array. Every layer must reuse the one
    programming of the case's matrix; the old L0 keyed it by content, so L0
    and L1 evicted each other's array on every repetition."""
    got = _capture(monkeypatch)
    ov.measure(_case("analog linalg.matvec n=16"), REPS, WARM, np.random.default_rng(2026))
    eng = got[0].instance
    assert eng.p.arrays == 1
    assert eng.programming_events_total == 1


def test_ovh1_engine_state_identical_across_layers():
    r = ov.measure(_case("analog linalg.matvec n=16"), REPS, WARM, np.random.default_rng(2026))
    st = r["engine_state"]
    assert st["consistent"] and st["n_mismatched_reps"] == 0
    ev = st["events_per_call"]
    assert set(ev) == {"L0b", "L1_execute", "L2_inproc", "L3_wire"}
    for layer, e in ev.items():
        assert e["programming_events"] == 0, layer
        assert e["programming_events_total"] == 0, layer
        assert e["simulations"] == 1, layer          # each layer simulated the crossbar exactly once
    assert len({e["arrays"] for e in ev.values()}) == 1


def test_ovh1_mismatched_engine_work_is_refused(_scratch_log):
    """A layer that does other engine-side work than the rest (here the old
    L0: the content key reprograms the array) is detected per repetition,
    and log_results refuses to log anything."""
    c = _case("analog linalg.matvec n=16")
    make = c.make

    def bad(h, rng):
        s = make(h, rng)
        A, x = s.inputs[0].denote(), s.inputs[1].denote()
        s.l0b = lambda: h.instance.simulate_matvec(A, x)
        return s

    c.make = bad
    r = ov.measure(c, REPS, WARM, np.random.default_rng(2026))
    st = r["engine_state"]
    assert not st["consistent"] and st["n_mismatched_reps"] == REPS
    assert st["mismatches"][0]["L0b"]["programming_events"] == 1
    ok = ov.measure(_case("lowfloat-fp16 linalg.matvec n=16"), REPS, WARM, np.random.default_rng(1))
    with pytest.raises(ov.EngineStateMismatch, match="analog"):
        ov.log_results([ok, r], "test")
    assert not _scratch_log.exists() or _scratch_log.read_text() == ""


# ------------------------------------------------------------------ OVH-2 --
@pytest.mark.parametrize("cache,fact", [("warm", 0), ("cold", 1)])
def test_ovh2_d64_solve_layers_share_cache_state(monkeypatch, cache, fact):
    counts = collections.Counter()

    def patch(h):
        mod = _module(h)
        for fn in ("lu_factor", "lu_solve"):
            def wrap(*a, _o=getattr(mod, fn), _n=fn, **k):
                counts[_n] += 1
                return _o(*a, **k)
            monkeypatch.setattr(mod, fn, wrap)

    _capture(monkeypatch, patch)
    r = ov.measure(_case("digital64 linalg.solve n=16", cache), REPS, WARM, np.random.default_rng(2026))
    # L0 is the engine's own kernel: every layer, L0 included, runs its lu_solve
    # (the old L0 was LAPACK's np.linalg.solve)
    assert counts["lu_solve"] >= 4 * (REPS + WARM)
    if cache == "cold":
        assert counts["lu_factor"] >= 4 * REPS      # every layer factors, every repetition
    else:
        assert counts["lu_factor"] <= 2             # L0's one factorization and the engine's first miss
    assert r["cache_state"] == cache
    st = r["engine_state"]
    assert st["consistent"]
    assert {k: e["lu_factorizations"] for k, e in st["events_per_call"].items()} == \
        {"L0": fact, "L1_execute": fact, "L2_inproc": fact, "L3_wire": fact}
    assert "cache" in r["l0_contains"].lower() or cache in r["l0_contains"]


# ------------------------------------------------------------------ OVH-3 --
SAME_RESULT_EXCEPT = {"analog linalg.matvec n=16"}      # read noise: a new draw per call


@pytest.mark.parametrize("name", [c.name for c in ov.cases([16]) + ov.extra_cases([16])])
def test_ovh3_l0_is_the_engines_product_only(name):
    """L0 is the result alone (never the local error too), L0b the engine's
    kernel with its local error, both bit-identical to what execute returns."""
    c = [c for c in _all() if c.name == name][0]
    h = load_manifest(f"{ov.EMU}/{c.engine}", c.config)
    inputs, l0, l0b, params, seed = _setup(c, h, np.random.default_rng(5))
    y = h.instance.execute(Call(c.op, inputs, dict(params), ExecContext(seed=seed))).outputs[0].denote()
    assert l0 is not None or l0b is not None
    if l0 is not None:
        out = l0()
        assert isinstance(out, np.ndarray), f"L0 of {name} returns {type(out).__name__}, not the result alone"
        if name not in SAME_RESULT_EXCEPT:
            assert np.array_equal(np.asarray(out, dtype=np.float64).reshape(y.shape), y, equal_nan=True)
    if l0b is not None:
        out = l0b()
        assert isinstance(out, tuple) and len(out) >= 2, "L0b returns the result and its local error"
        if name not in SAME_RESULT_EXCEPT:
            assert np.array_equal(np.asarray(out[0], dtype=np.float64).reshape(y.shape), y, equal_nan=True)


def test_ovh3_what_each_layer0_contains_is_recorded():
    for c in _all():
        r = ov.measure(c, REPS, WARM, np.random.default_rng(3))
        assert "skipped" not in r, r
        assert r["l0_contains"] and r["l0b_contains"], c.name
        assert ("L0" in r["layers"]) == (not r["l0_contains"].startswith("none")), c.name
        assert ("L0b" in r["layers"]) == (not r["l0b_contains"].startswith("none")), c.name
        assert r["engine_state"]["consistent"], (c.name, r["engine_state"])
        assert r["engine_state"]["result_check"]["matches"] is not False, (c.name, r["engine_state"])


# ------------------------------------------------------------------ OVH-4 --
def test_ovh4_payload_counts_affine_scale_bytes(monkeypatch):
    got = _capture(monkeypatch)
    c = _case("lowint-int8 linalg.matvec n=16")
    r = ov.measure(c, REPS, WARM, np.random.default_rng(2026))
    h = got[0]
    inputs = _setup(c, h, np.random.default_rng(2026))[0]
    expected = sum(_module(h)._nbytes(v) for v in inputs)       # the engine's own count
    assert expected > sum(v.data.nbytes for v in inputs)        # there are scale bytes to count
    assert r["payload_bytes_in"] == expected


def test_ovh4_exact_byte_records_hold_eca_xf_value_bytes_only(_scratch_log):
    c = _case("lowfloat-fp16 linalg.matvec n=16")
    r = ov.measure(c, REPS, WARM, np.random.default_rng(2026))
    # the eca.xf value bytes of one call, observed through the boundary itself
    h = load_manifest(f"{ov.EMU}/{c.engine}", c.config)
    inputs, _, _, params, seed = _setup(c, h, np.random.default_rng(2026))
    s = EngineSession(h, transport="wire")
    s.open()
    rep = s.call(c.op, inputs, dict(params), ExecContext(seed=seed))
    vb = rep.detail["value_bytes_to"] + rep.detail["value_bytes_from"]
    assert rep.bytes_to_engine + rep.bytes_from_engine > vb          # the v0 JSON frames come on top
    ov.log_results([r], "test")
    recs = _records(_scratch_log)
    exact = [x for x in recs if x["metric"] == "bytes" and x["uncertainty"]["kind"] == "exact"]
    assert exact and all(x["value"] == vb for x in exact), [(x["subject"], x["value"]) for x in exact]
    frame = [x for x in recs if x["metric"] == "bytes" and "frame" in x["subject"]]
    assert len(frame) == 1 and frame[0]["uncertainty"]["kind"] != "exact"
    assert frame[0]["class"] == "measured"
    b = r["bytes"]
    assert b["value_constant"] and b["value_to"] + b["value_from"] == vb
    assert sum(b["frame_to"].values()) == REPS and sum(b["frame_from"].values()) == REPS


def test_ovh4_handshake_bytes_are_a_set_with_its_cause(_scratch_log):
    hs = ov.measure_handshake("digital64/digital64.plugin.json", None, REPS)
    variants = {tuple(v) for v in hs["bytes"]["variants"]}
    observed = {(s, rcv) for s, rcv, _ in hs["bytes"]["observed"]}
    assert observed <= variants
    assert len({s + rcv for s, rcv in variants}) >= 2         # GREASE type id: 1- or 2-byte varint
    assert "GREASE" in hs["bytes"]["cause"]
    ov.log_results([hs], "test")
    recs = [x for x in _records(_scratch_log) if x["metric"] == "bytes"]
    assert len(recs) == 1 and recs[0]["uncertainty"]["kind"] != "exact"
    assert sorted(map(tuple, recs[0]["detail"]["variants"])) == sorted(variants)


# ------------------------------------------------------------------ OVH-5 --
def test_ovh5_one_cost_cell_per_record_and_l3_is_total(_scratch_log):
    rng = np.random.default_rng(2026)
    res = [ov.measure(_case(n), REPS, WARM, rng) for n in
           ("lowfloat-fp16 linalg.matvec n=16", "lowfloat-fp16 convert n=16x16", "digital64 linalg.matvec n=16")]
    if hasattr(ov, "measure_handshake"):
        res += [ov.measure_handshake(p, None, REPS) for p in
                ("lowfloat/fp16.plugin.json", "digital64/digital64.plugin.json")]
    ov.log_results(res, "test")
    recs = _records(_scratch_log)
    cells = collections.Counter(
        (x["cost"]["mix"], x["cost"]["workload"], json.dumps(x["cost"].get("size"), sort_keys=True),
         x["cost"]["workload_set"], x["cost"]["quantity"], x["cost"]["component"]) for x in recs)
    dup = [k for k, n in cells.items() if n > 1]
    assert not dup, dup
    l3 = [x for x in recs if x["metric"] == "time" and "L3_wire wall time" in x["subject"]]
    assert len(l3) == 3 and all(x["cost"]["component"] == "total" for x in l3)
    hs = [x for x in recs if x["metric"] == "time" and "handshake" in x["subject"]]
    assert len(hs) == 2 and all("session open" in x["cost"]["workload"] for x in hs)
    per_call = {x["cost"]["workload"] for x in recs if "handshake" not in x["subject"]}
    assert not per_call & {x["cost"]["workload"] for x in hs}
    l0 = [x for x in recs if x["metric"] == "time" and x["cost"]["component"] == "compute"]
    assert l0 and all("L0 " in x["subject"] for x in l0)


# ------------------------------------------------------------------ OVH-6 --
PHASES = ("coordinator_encode", "endpoint_decode", "endpoint_encode", "coordinator_decode")


def test_ovh6_four_phases_reported_separately():
    r = ov.measure(_case("digital64 linalg.matvec n=16"), REPS, WARM, np.random.default_rng(2026))
    ph = r["phases"]["L3_wire"]
    for k in PHASES:
        assert ph[k]["median_ns"] > 0 and ph[k]["ci"]["n"] == REPS and ph[k]["contains"], k
    assert "of the case's values alone" not in (ov.__doc__ or "")


def test_ovh6_phases_in_the_l3_record(_scratch_log):
    r = ov.measure(_case("digital64 linalg.matvec n=16"), REPS, WARM, np.random.default_rng(2026))
    ov.log_results([r], "test")
    l3 = [x for x in _records(_scratch_log) if "L3_wire wall time" in x["subject"]][0]
    assert set(PHASES) <= set(l3["detail"]["phases"])


# ------------------------------------------------------- exp-framework --
def test_records_validate_with_exp_framework(_scratch_log):
    import os
    if not os.path.isdir(os.path.join(mlog.EXPFW_WORKTREE, "implementation", "harness")):
        pytest.skip("no exp-framework worktree")
    rng = np.random.default_rng(2026)
    res = [ov.measure(_case(n), REPS, WARM, rng) for n in
           ("analog linalg.matvec n=16", "lowint-int8 linalg.matvec n=16", "sampler x-sq0.sample.normal n=16x16")]
    res.append(ov.measure(_case("digital64 linalg.solve n=16", "cold"), REPS, WARM, rng))
    res.append(ov.measure_handshake("analog/analog.plugin.json", {"seed": 7}, REPS))
    ids = ov.log_results(res, "cd implementation/eca && python3 -m bench.overhead --sizes 16 --reps 6")
    assert ids
    rc, out = mlog.validate_with_expfw(str(_scratch_log))
    assert rc == 0, out
