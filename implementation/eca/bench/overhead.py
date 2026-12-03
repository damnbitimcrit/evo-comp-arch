"""The contracts' own overhead, at every engine boundary.

For each case (an engine, an operation, a size) the same work is timed in
layers, interleaved within each repetition (so slow drift of the host
affects every layer alike):

  L0   product   the engine's own kernel function(s) computing the result,
                 on NumPy arrays, without its local error (no Values)
  L0b  kernel    the engine's own kernel function returning the result and
                 its local error, on NumPy arrays (no Values)
  L1   execute   engine.execute(Call) with Values: representation and input
                 checks, provenance, digests, the local error and
                 compose.propagate's bound
  L2   inproc    through eca.boundary (session already open): + boundary
                 checks and the derivation cap, values delivered as
                 canonical snapshots
  L3   wire      as L2, but every value is encoded to eca.xf bytes and
                 decoded on the other side

L0 and L0b call the functions of the engine's own module, as the loader
imported it, never a re-implementation, on the same arrays the engine
derives from the case's Values, and they must return the same result as
execute (checked once per case, except for the analog engine, whose read
noise is a new draw on every call). What each case's L0 and L0b run is
recorded with the case (`l0_contains`, `l0b_contains`). A case has no L0
where the engine computes its result and its local error in one function
(analog `simulate_matvec`, lowint `k_mm`). It has no L0b where the engine
states no local error (digital64 `linalg.solve`, the sampler: bound
unknown) or computes it inline (ternary `_mm`) [reasoned: read from the
engines' code, review OVH-3].

Engine-side state. Some engines keep state between calls: the analog
engine's programmed arrays, digital64's LU-factorization cache. Every layer
of a case must do the same engine-side work in every repetition. A case
names the engine-side events of one call (programming events, LU
factorizations) and the engine-instance counters around it. measure() checks
per repetition that they are identical across layers and records every
repetition where they are not. log_results() refuses to log anything when a
result has such a mismatch (review OVH-1). digital64 `linalg.solve` runs
twice. With cache=warm every layer reuses the factorization. With
cache=cold the engine's cache is cleared before every call, outside the
timer, and L0 factors too (review OVH-2).

Also measured: the four phases of every L2/L3 call, taken from CallReport.
  coordinator encode   input digests (recomputed), the v0-prototype JSON
                       frame, eca.xf encoding of the inputs (L3) or their
                       canonical snapshots (L2)
  endpoint decode      frame parse, eca.xf decode of the inputs (L3) and
                       their digest check, the Call
  endpoint encode      eca.xf encoding (L3) or snapshots (L2) of the outputs
  coordinator decode   frame parse, eca.xf decode of the outputs (L3)
These are the boundary's own phases, not stand-alone eca.xf codec times.
Also measured: compose.propagate alone, and, once per engine, the version
handshake (a fresh session's open()).

Statistics: n repetitions after w warm-ups (n fixed in advance); medians with
the distribution-free order-statistic interval. The overhead of a layer is
the median of the paired per-repetition ratios Lk_i / base_i, with the same
interval (pairs are i.i.d. across repetitions; the estimand is the median of
the paired ratio), against L0 and against L0b where they exist. Sample size:
the default n = 31 puts the 95% interval for a median between order
statistics 10 and 22, achieved coverage 0.9706; n = 6 is the least that gives
one (the sample's min and max, 0.9688) [computed: mlog.median_ci]. n = 31 is
a run-time choice, not derived from a target width: these records are
vehicle costs, never limits, and each carries its interval, which shows its
precision [reasoned].

Bytes. The eca.xf VALUE records (with DIGEST nodes) of the inputs and
outputs are exact counts for given values [computed: checked constant over
every repetition]. The v0-prototype JSON frames beside them carry timing
digits (engine_ns, endpoint_*_ns), so their length varies from call to call;
they are reported apart, with an interval, never as exact (review OVH-4).
The handshake's size varies by session through the responder's GREASE
record: its type id (31 + 64k, k = nonce[0] mod 3) is a 1- or 2-byte
varint, so the bytes received take one of two values; the
initiator's GREASE record has k = 0 in every session in this boundary, so
the bytes sent are constant [computed: grease_variants enumerates every
variant; reasoned: boundary._grease]. The input payload
counts element bytes as the etype packs them plus AFFINE scale bytes. Times
are Python-vehicle costs, never architecture limits (owner's rule,
D-exp-framework-04: compare at equal guarantees, separate method cost from
vehicle cost).

Usage:
  OPENBLAS_NUM_THREADS=1 python3 -m bench.overhead --out bench/results/overhead.json [--log] [--reps 31]
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import platform
import sys
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from eca import mlog
from eca.boundary import EngineEndpoint, EngineSession
from eca.core import compose
from eca.core.etypes import ETYPES
from eca.core.value import f64_value
from eca.engines.api import Call, ExecContext
from eca.engines.loader import load_manifest

EMU = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "eca", "emulators")

LAYERS = ("L0", "L0b", "L1_execute", "L2_inproc", "L3_wire")
BOUNDARY = ("L2_inproc", "L3_wire")
PHASES = {
    "coordinator_encode": "coordinator: input digests recomputed and checked, envelope and v0-prototype JSON frame, "
                          "eca.xf encoding of the inputs (L3) or their canonical snapshots (L2) [CallReport.encode_ns]",
    "endpoint_decode": "endpoint: JSON frame parse, eca.xf decode of the inputs (L3), digest check against the "
                       "envelope, the Call [detail.endpoint_decode_ns]",
    "endpoint_encode": "endpoint: eca.xf encoding (L3) or canonical snapshots (L2) of the outputs "
                       "[detail.endpoint_encode_ns]",
    "coordinator_decode": "coordinator: JSON frame parse and eca.xf decode of the outputs (L3) "
                          "[CallReport.decode_ns]",
}
VEHICLE = f"Python {platform.python_version()} + NumPy {np.__version__} vehicle"


class EngineStateMismatch(RuntimeError):
    """A result whose layers did different engine-side work, or whose L0/L0b
    did not compute execute's result: not a measurement of the contract's
    overhead, so it is not logged."""


@dataclass
class Setup:
    """What one case times, built by Case.make from the loaded engine."""
    inputs: list
    params: dict
    seed: int | None
    l0: Callable | None             # the product only (engine's own functions)
    l0_contains: str                # what l0 runs, or 'none: <why>'
    l0b: Callable | None            # kernel + local error (engine's own function)
    l0b_contains: str
    events: Callable[[str, object], dict] | None = None   # engine-side events of one call, from its return value
    state: Callable[[], dict] | None = None   # engine-instance counters, read before and after every call
    before: Callable[[str], None] | None = None   # run before every call of every layer, outside the timer
    cache_state: str | None = None
    same_result: bool = True        # L0/L0b return execute's result bit for bit


@dataclass
class Case:
    name: str                      # e.g. "lowfloat-fp16 linalg.matvec n=128"
    engine: str                    # manifest path relative to eca/emulators
    op: str
    size: dict
    make: Callable                 # (handle, rng) -> Setup
    config: dict | None = None
    kind: str = "engine"
    tags: dict = field(default_factory=dict)


def _f64(rng, *shape):
    return rng.standard_normal(shape)


def _converted(h, x, params=None):
    """Run the engine's own convert op (outside timing) to make valid inputs."""
    r = h.instance.execute(Call("convert", [f64_value(x)], params or {}, ExecContext()))
    return r.outputs[0]


def _module(h):
    """The engine's own module, as the loader imported it: its kernel functions."""
    return sys.modules[type(h.instance).__module__]


def _detail(ret) -> dict:
    """usage.detail of an L1 Result or an L2/L3 CallReport."""
    return dict(ret.usage.detail or {})


def payload_bytes(v) -> int:
    """Element bytes as the etype packs them (trit5: five per byte) plus AFFINE
    scale bytes: the information the value carries, before any framing."""
    a = v.repr.affine
    el = (v.repr.count + 4) // 5 if v.repr.etype == "trit5" else int(v.data.nbytes)
    return int(el + (a.scales.size * ETYPES[a.stype].size if a is not None else 0))


# ------------------------------------------------------------------ cases --
def _lowfloat_matvec(h, rng, n):
    A, x = _converted(h, _f64(rng, n, n)), _converted(h, _f64(rng, n))
    Ad, xd = A.denote(), x.denote()
    LF = _module(h)
    return Setup([A, x], {}, None,
                 lambda: LF.canonical_matmul(Ad.astype(np.float32), xd.astype(np.float32), np.float32),
                 "canonical_matmul(A, x, float32) on the denoted inputs: the product k_matvec computes",
                 lambda: LF.k_matvec(Ad, xd),
                 "k_matvec(A, x): canonical_matmul plus compose.local_matvec (the local error)")


def _lowfloat_convert(h, rng, n):
    X = _f64(rng, n, n)
    LF, f = _module(h), h.instance.fname
    return Setup([f64_value(X)], {}, None,
                 lambda: LF.formats.round_to(X, f, saturate=False),
                 f"formats.round_to(X, {f!r}): the RN-even rounding k_convert does",
                 lambda: LF.k_convert(X, f, False),
                 "k_convert(X): round_to plus compose.convert_local (the local error)")


def _lowint_matvec(h, rng, n):
    A, x = _converted(h, _f64(rng, n, n)), _converted(h, _f64(rng, n))
    LI, eng, op = _module(h), h.instance, "linalg.matvec"
    qa, qx = eng._ints(op, "A", A), eng._ints(op, "x", x)
    sa, ta = eng._scales_along(op, "A", A, n, 0)
    sx, tx = eng._scales_along(op, "x", x, 1, 1)
    return Setup([A, x], {}, None, None,
                 "none: the engine's k_mm computes the integer product, the dequantization and the local error "
                 "in one function; there is no product-only function to call",
                 lambda: LI.k_mm(op, qa, sa, ta, qx, sx, tx),
                 "k_mm: exact int64 product, dequantization in binary64 and the local error, on the integer and "
                 "scale arrays the engine's _ints and _scales_along derive (outside the timer)")


def _analog_matvec(h, rng, n):
    Av, xv = f64_value(_f64(rng, n, n)), f64_value(_f64(rng, n))
    A, x = Av.denote(), xv.denote()          # what execute passes to simulate_matvec
    eng = h.instance
    key = Av.digest()                         # execute's key: every layer reads the same programmed array

    def events(layer, ret):
        d = ret[2] if layer.startswith("L0") else _detail(ret)
        return {"programming_events": d["programming_events"], "reprogram_reason": d["reprogram_reason"]}

    def state():
        return {"programming_events_total": eng.programming_events_total,
                "simulations": getattr(eng, "_call_count", 0), "arrays": tuple(getattr(eng, "_arrays", {}))}

    return Setup([Av, xv], {}, None, None,
                 "none: the engine's simulate_matvec computes the crossbar physics and the modelled local error "
                 "(_matvec_bound) in one call; there is no product-only function to call",
                 lambda: eng.simulate_matvec(A, x, 0, key=key),
                 "simulate_matvec(A, x, now_ns=0, key=A's eca.xf digest), as execute calls it: crossbar physics "
                 "(DAC, read noise, ADC) on the already programmed array, plus the modelled local error",
                 events, state, same_result=False)


def _d64_matvec(h, rng, n):
    Av, xv = f64_value(_f64(rng, n, n)), f64_value(_f64(rng, n))
    A, x = Av.denote(), xv.denote()
    D = _module(h)
    return Setup([Av, xv], {}, None,
                 lambda: D.canonical_matmul(A, x),
                 "canonical_matmul(A, x): binary64 products summed left to right, no BLAS (the product k_matvec "
                 "computes)",
                 lambda: D.k_matvec(A, x),
                 "k_matvec(A, x): canonical_matmul plus compose.local_matvec (the local error)")


def _d64_solve(h, rng, n, cache):
    Av, bv = f64_value(_f64(rng, n, n) + n * np.eye(n)), f64_value(_f64(rng, n))
    A, b = Av.denote(), bv.denote()
    D, eng = _module(h), h.instance
    factorizations = 1 if cache == "cold" else 0
    if cache == "warm":
        LU, perm, _ = D.lu_factor(A)

        def l0():
            return D.lu_solve(LU, perm, b)
        what = ("lu_solve(LU, perm, b), the engine's triangular solves, with lu_factor(A) computed once beforehand; "
                "cache=warm: the engine's LU cache holds the same factorization, so L1..L3 do not factor either")
        before = None
    else:
        def l0():
            LU, perm, _ = D.lu_factor(A)
            return D.lu_solve(LU, perm, b)
        what = ("lu_factor(A) then lu_solve(LU, perm, b), the engine's own LU; cache=cold: the engine's LU cache "
                "is cleared before every call (outside the timer), so L1..L3 factor every time too")

        def before(layer):
            eng._lu_cache.clear()

    def events(layer, ret):
        if layer.startswith("L0"):
            return {"lu_factorizations": factorizations}      # by construction of l0 above
        return {"lu_factorizations": 1 if _detail(ret).get("cache") == "miss" else 0}

    return Setup([Av, bv], {}, None, l0, what, None,
                 "none: linalg.solve's error model is 'unknown': the engine states no local error",
                 events, None, before, cache)


def _ternary_matvec(h, rng, n):
    A, xv = _converted(h, _f64(rng, n, n)), f64_value(_f64(rng, n))
    T, eng, op = _module(h), h.instance, "linalg.matvec"
    q = np.asarray(A.data)
    d = eng._block_scales(op, A)
    X = xv.denote().reshape(-1, 1)

    def l0():
        mem = T.tq1.pack_matrix(q, d)
        t, dm = T.tq1.unpack_matrix(mem, n, n)
        return T.ternary_mm(t, dm, X, n)[0][:, 0]

    return Setup([A, xv], {}, None, l0,
                 "tq1.pack_matrix and tq1.unpack_matrix (the TQ1_0 weight memory the engine computes from, on every "
                 "call) then ternary_mm (add/subtract block sums, binary64 scale products), with the block scales "
                 "the engine's _block_scales derives (outside the timer)",
                 None, "none: the engine computes the local error inline in _mm (no kernel function returns it)")


def _sampler_normal(h, rng, n):
    S, eng, op = _module(h), h.instance, "x-sq0.sample.normal"
    params = {"shape": [n, n], "mean": 0.0, "std": 1.0}
    checked = S.check_params(op, params, max_elements=eng.max_elements, max_samples=eng.max_samples)
    seed = 12345
    return Setup([], params, seed, lambda: S.sample(op, checked, seed)[1],
                 "sample(op, params, seed): the engine's PCG64DXSM generator and normal variates",
                 None, "none: a sample has no local error (the engine states its bound as unknown)")


def cases(sizes) -> list[Case]:
    out = []
    for n in sizes:
        out.append(Case(f"lowfloat-fp16 linalg.matvec n={n}", "lowfloat/fp16.plugin.json", "linalg.matvec",
                        {"m": n, "n": n}, lambda h, rng, n=n: _lowfloat_matvec(h, rng, n)))
        out.append(Case(f"lowfloat-fp16 convert n={n}x{n}", "lowfloat/fp16.plugin.json", "convert", {"n": n * n},
                        lambda h, rng, n=n: _lowfloat_convert(h, rng, n)))
        out.append(Case(f"lowfloat-fp8-e4m3 convert n={n}x{n}", "lowfloat/fp8-e4m3.plugin.json", "convert",
                        {"n": n * n}, lambda h, rng, n=n: _lowfloat_convert(h, rng, n)))
        out.append(Case(f"lowint-int8 linalg.matvec n={n}", "lowint/int8.plugin.json", "linalg.matvec",
                        {"m": n, "n": n}, lambda h, rng, n=n: _lowint_matvec(h, rng, n)))
        if n <= 512:
            out.append(Case(f"analog linalg.matvec n={n}", "analog/analog.plugin.json", "linalg.matvec",
                            {"m": n, "n": n}, lambda h, rng, n=n: _analog_matvec(h, rng, n), {"seed": 7}))
    return out


def extra_cases(sizes) -> list[Case]:
    """Cases for plug-ins that may not exist yet; skipped if they fail to load."""
    out = []
    for n in sizes:
        out.append(Case(f"digital64 linalg.matvec n={n}", "digital64/digital64.plugin.json", "linalg.matvec",
                        {"m": n, "n": n}, lambda h, rng, n=n: _d64_matvec(h, rng, n)))
        for cache in ("warm", "cold"):
            out.append(Case(f"digital64 linalg.solve n={n} cache={cache}", "digital64/digital64.plugin.json",
                            "linalg.solve", {"n": n}, lambda h, rng, n=n, c=cache: _d64_solve(h, rng, n, c),
                            tags={"cache": cache}))
        out.append(Case(f"ternary linalg.matvec n={n}", "ternary/ternary.plugin.json", "linalg.matvec",
                        {"m": n, "n": n}, lambda h, rng, n=n: _ternary_matvec(h, rng, n)))
        out.append(Case(f"sampler x-sq0.sample.normal n={n}x{n}", "sampler/sampler.plugin.json",
                        "x-sq0.sample.normal", {"n": n * n}, lambda h, rng, n=n: _sampler_normal(h, rng, n)))
    return out


# -------------------------------------------------------------- measuring --
def _time(fn) -> int:
    t = time.perf_counter_ns()
    fn()
    return time.perf_counter_ns() - t


def _summary(samples) -> dict:
    return {"median_ns": float(np.median(samples)), "ci": mlog.median_ci(samples), "samples": [int(s) for s in samples]}


def _delta(before: dict, after: dict) -> dict:
    """Numeric counters as their change over the call, anything else as its
    value after the call."""
    out = {}
    for k, v in after.items():
        num = isinstance(v, (int, float)) and not isinstance(v, bool)
        out[k] = v - before[k] if num else v
    return out


def _result_of(ret):
    return ret[0] if isinstance(ret, tuple) else ret


def _check_result(s: Setup, layers: dict, ref) -> dict:
    """Do L0 and L0b compute execute's result (bit for bit)?"""
    if not s.same_result:
        return {"matches": None, "why": "not comparable: the engine draws new read noise on every call"}
    y = ref.outputs[0].denote()
    bad = []
    for k in ("L0", "L0b"):
        if k in layers:
            got = np.asarray(_result_of(layers[k]()), dtype=np.float64)
            if got.size != y.size or not np.array_equal(got.reshape(y.shape), y, equal_nan=True):
                bad.append(k)
    return {"matches": not bad, "mismatched": bad}


def _call_row(rep) -> dict:
    d = rep.detail
    return {"coordinator_encode": rep.encode_ns, "endpoint_decode": d["endpoint_decode_ns"],
            "endpoint_encode": d["endpoint_encode_ns"], "coordinator_decode": rep.decode_ns,
            "engine_ns": rep.engine_ns, "check_ns": d["check_ns"], "total_ns": rep.total_ns,
            "value_to": d["value_bytes_to"], "value_from": d["value_bytes_from"],
            "frame_to": d["frame_bytes_to"], "frame_from": d["frame_bytes_from"]}


def _counts(xs) -> dict:
    """{value: count} with string keys (JSON)."""
    return {str(k): v for k, v in sorted(collections.Counter(int(x) for x in xs).items())}


def measure(case: Case, reps: int, warmup: int, rng) -> dict:
    path = os.path.join(EMU, case.engine)
    if not os.path.exists(path):
        return {"case": case.name, "skipped": f"{case.engine} not present"}
    h = load_manifest(path, case.config)
    try:
        s = case.make(h, rng)
    except Exception as e:  # pragma: no cover - reported, not hidden
        return {"case": case.name, "skipped": f"input construction failed: {e!r}"}
    s_in = EngineSession(h, transport="inproc")
    s_in.open()
    s_w = EngineSession(h, transport="wire")
    s_w.open()

    def ctx():
        return ExecContext(seed=s.seed)

    layers = {}
    if s.l0 is not None:
        layers["L0"] = s.l0
    if s.l0b is not None:
        layers["L0b"] = s.l0b
    layers["L1_execute"] = lambda: h.instance.execute(Call(case.op, s.inputs, dict(s.params), ctx()))
    layers["L2_inproc"] = lambda: s_in.call(case.op, s.inputs, dict(s.params), ctx())
    layers["L3_wire"] = lambda: s_w.call(case.op, s.inputs, dict(s.params), ctx())

    if s.before:
        s.before("L1_execute")
    result_check = _check_result(s, layers, layers["L1_execute"]())
    for _ in range(warmup):
        for k, f in layers.items():
            if s.before:
                s.before(k)
            f()
    samples = {k: [] for k in layers}
    rows = {k: [] for k in BOUNDARY}
    first, mismatches = None, []
    for i in range(reps):
        ev_row = {}
        for k, f in layers.items():
            if s.before:
                s.before(k)
            st0 = s.state() if s.state else None
            t = time.perf_counter_ns()
            ret = f()
            samples[k].append(time.perf_counter_ns() - t)
            ev = _delta(st0, s.state()) if s.state else {}
            if s.events:
                ev.update(s.events(k, ret))
            ev_row[k] = ev
            if k in rows:
                rows[k].append(_call_row(ret))
        if first is None:
            first = ev_row
        if any(ev_row[k] != ev_row["L1_execute"] for k in ev_row):
            mismatches.append({"rep": i, **ev_row})

    # propagate alone, on the output of one execute
    if s.before:
        s.before("L1_execute")
    out = h.instance.execute(Call(case.op, s.inputs, dict(s.params), ctx())).outputs[0]
    y = out.denote()
    lam = compose.LocalError(np.zeros(y.shape), "certified")
    prop = [_time(lambda: compose.propagate(case.op, s.inputs, y, lam)) for _ in range(reps)]
    s_in.close()
    s_w.close()

    w = rows["L3_wire"]
    vto, vfrom = {r["value_to"] for r in w}, {r["value_from"] for r in w}
    res = {"case": case.name, "engine": h.descriptor["name"], "manifest": case.engine, "config": case.config,
           "op": case.op, "size": case.size, "reps": reps, "warmup": warmup, "cache_state": s.cache_state,
           "l0_contains": s.l0_contains, "l0b_contains": s.l0b_contains,
           "engine_state": {"consistent": not mismatches and result_check["matches"] is not False,
                            "events_per_call": first, "n_mismatched_reps": len(mismatches),
                            "mismatches": mismatches[:5], "result_check": result_check},
           "payload_bytes_in": sum(payload_bytes(v) for v in s.inputs), "payload_bytes_out": payload_bytes(out),
           "bytes": {"value_to": min(vto), "value_from": min(vfrom), "value_constant": len(vto) == len(vfrom) == 1,
                     "value_to_observed": _counts(r["value_to"] for r in w),
                     "value_from_observed": _counts(r["value_from"] for r in w),
                     "frame_to": _counts(r["frame_to"] for r in w),
                     "frame_from": _counts(r["frame_from"] for r in w),
                     "frame_total_samples": [r["frame_to"] + r["frame_from"] for r in w],
                     "frame_note": "v0-prototype JSON invocation frames (envelope, ctx; usage and timing digits "
                                   "on the way back): not eca.xf, and their length varies with the timing digits"},
           "layers": {k: _summary(v) for k, v in samples.items()},
           "phases": {k: {p: {**_summary([r[p] for r in rows[k]]), "contains": PHASES[p]} for p in PHASES}
                      for k in BOUNDARY},
           "propagate_alone": _summary(prop),
           "ratios": {}}
    for k in BOUNDARY:
        for extra in ("engine_ns", "check_ns"):
            res["phases"][k][extra] = _summary([r[extra] for r in rows[k]])
    bases = [b for b in ("L0", "L0b") if b in samples]
    for b in bases:
        base = np.array(samples[b], dtype=np.float64)
        for k in ("L0b", "L1_execute", "L2_inproc", "L3_wire"):
            if k == b or k not in samples:
                continue
            r = np.array(samples[k], dtype=np.float64) / base
            res["ratios"][f"{k}/{b}"] = {"median": float(np.median(r)), "ci": mlog.median_ci(r)}
    return res


def grease_variants(h) -> list[list[int]]:
    """(bytes sent, bytes received) of a session open for every GREASE
    variant: both sides' nonce bytes 0..1 over {0, 1, 2} x {0, 1}, which
    covers every type id (31 + 64k, k = nonce[0] mod 3) and copy-safe flag
    the boundary derives from them [reasoned: boundary._grease]."""
    out = set()
    for c0 in range(3):
        for c1 in range(2):
            for e0 in range(3):
                for e1 in range(2):
                    en = bytes([e0, e1]) + bytes(14)
                    s = EngineSession(h, transport="wire", nonce=bytes([c0, c1]) + bytes(14),
                                      endpoint_factory=lambda handle, en=en, **kw: EngineEndpoint(handle, nonce=en, **kw))
                    r = s.open()
                    out.add((r.bytes_sent, r.bytes_received))
                    s.close()
    return [list(v) for v in sorted(out)]


def measure_handshake(engine: str, config: dict | None, reps: int) -> dict:
    """The version handshake alone: `reps` fresh sessions' open() (random
    nonces, as in use), once per engine; and its byte counts, observed and
    over every GREASE variant."""
    h = load_manifest(os.path.join(EMU, engine), config)
    hs, seen = [], collections.Counter()
    for _ in range(reps):
        s = EngineSession(h, transport="wire")
        t = time.perf_counter_ns()
        r = s.open()
        hs.append(time.perf_counter_ns() - t)
        seen[(r.bytes_sent, r.bytes_received)] += 1
        s.close()
    totals = [a + b for (a, b), c in seen.items() for _ in range(c)]
    return {"kind": "handshake", "case": f"{h.descriptor['name']} session open", "engine": h.descriptor["name"],
            "manifest": engine, "config": config, "reps": reps, "warmup": 0, "time": _summary(hs),
            "bytes": {"observed": [[a, b, c] for (a, b), c in sorted(seen.items())],
                      "total_samples": totals, "variants": grease_variants(h),
                      "cause": "the responder's GREASE record (eca.xf SPEC 2): its type id 31 + 64k, k = nonce[0] "
                               "mod 3 of the responder's random session nonce, is a 1- or 2-byte varint, so the bytes "
                               "received differ by session; the initiator's GREASE record has k = 0 in every session "
                               "in this boundary (bytes sent constant) [computed: 'variants' enumerates both sides' "
                               "nonce bytes 0..1 over {0, 1, 2} x {0, 1}]"}}


# ---------------------------------------------------------------- logging --
def _ci_times(samples, warmup: int):
    u = mlog.ci_median(samples)
    return {**u, "lo": u["lo"] * 1e-9, "hi": u["hi"] * 1e-9}, mlog.stats_of(np.array(samples) * 1e-9, warmup=warmup)


def _refuse(results: list[dict]) -> None:
    bad = [r for r in results if "engine_state" in r and not r["engine_state"]["consistent"]]
    if bad:
        raise EngineStateMismatch(
            "not logged: engine-side work differs across layers, or L0/L0b do not compute execute's result, in: "
            + "; ".join(f"{r['case']} ({r['engine_state']['n_mismatched_reps']} repetitions, "
                        f"result check {r['engine_state']['result_check']})" for r in bad))


def log_results(results: list[dict], command: str, path: str | None = None) -> list[str]:
    """Append the results' records to the measurement log (`path`, default
    mlog.LOG_PATH). Refuses, before writing anything, when any result's
    layers did different engine-side work (EngineStateMismatch).

    Cost-model cells (mix, workload, size, set, quantity/component), one
    record each: L0 time is compute; L0b time is the total of the reduced
    workload 'kernel + local error'; L3 time is total (it includes the
    kernel); each ratio and the handshake have a workload of their own."""
    _refuse(results)
    ids = []

    def add(*a, **k):
        ids.append(mlog.append_v1(*a, path=path, **k))

    for r in results:
        if "skipped" in r:
            continue
        if r.get("kind") == "handshake":
            cost = {"mix": r["engine"], "workload": "session open (eca.xf HELLO/SELECT handshake), per session",
                    "workload_set": "synthetic"}
            u, st = _ci_times(r["time"]["samples"], 0)
            add(f"{r['engine']}: eca.xf version handshake wall time, one fresh session's open() (HELLO/SELECT)",
                "time", r["time"]["median_ns"] * 1e-9, "s", u, "measured", command, stats=st,
                cost={**cost, "quantity": "time", "component": "contract"},
                prototype_limit=f"{VEHICLE} time; not an engine or architecture property")
            b = r["bytes"]
            u = mlog.ci_median(b["total_samples"])
            add(f"{r['engine']}: eca.xf version handshake bytes (sent + received), one fresh session's open()",
                "bytes", float(np.median(b["total_samples"])), "bytes", u, "measured", command,
                stats=mlog.stats_of(b["total_samples"]),
                cost={**cost, "quantity": "bytes", "component": "contract"},
                detail={"observed": b["observed"], "variants": b["variants"], "cause": b["cause"]},
                notes="size varies by session with the GREASE record's type id; 'variants' lists (sent, received) "
                      "for every GREASE variant [computed], 'observed' what the random nonces gave")
            continue
        W = f"{r['op']} {json.dumps(r['size'], sort_keys=True)}"
        if r.get("cache_state"):
            W += f" cache={r['cache_state']}"
        base = {"mix": r["engine"], "workload_set": "synthetic"}
        common = {"case": r["case"], "l0_contains": r["l0_contains"], "l0b_contains": r["l0b_contains"],
                  "engine_events_per_call": r["engine_state"]["events_per_call"],
                  "cache_state": r["cache_state"], "reps": r["reps"], "warmup": r["warmup"]}
        layer_tags = {
            "L0": (W, "compute", "L0 product only on arrays (the engine's own kernel functions): "),
            "L0b": (f"{W} [L0b kernel + local error]", "total",
                    "L0b engine kernel with its local error on arrays: "),
            "L3_wire": (W, "total", "L3 through eca.boundary with eca.xf encode/decode, kernel included"),
        }
        for layer, (wl, comp, note) in layer_tags.items():
            if layer not in r["layers"]:
                continue
            L = r["layers"][layer]
            u, st = _ci_times(L["samples"], r["warmup"])
            det = dict(common)
            if layer == "L3_wire":
                det["phases"] = {p: {"median_ns": v["median_ns"], "ci": v["ci"], "contains": v.get("contains", "")}
                                 for p, v in r["phases"]["L3_wire"].items()}
            add(f"{r['case']}: {layer} wall time", "time", L["median_ns"] * 1e-9, "s", u, "measured", command,
                stats=st, cost={**base, "workload": wl, "quantity": "time", "component": comp},
                prototype_limit=f"{VEHICLE} time; not an engine or architecture property",
                notes=note + (r["l0_contains"] if layer == "L0" else r["l0b_contains"] if layer == "L0b" else ""),
                detail=det)
        for name, q in r["ratios"].items():
            u = q["ci"]
            add(f"{r['case']}: {name} wall-time ratio (paired per repetition)", "ratio", q["median"], "n/a",
                {"kind": "ci", "estimand": "median", "lo": u["lo"], "hi": u["hi"], "level": 0.95,
                 "method": u["method"] + " on paired per-repetition ratios", "n": u["n"], "stopping": mlog.FIXED_N,
                 "derivation": "measured", "assumptions": "independent, identically distributed repetitions; "
                                                          "layers interleaved"},
                "measured", command, cost={**base, "workload": f"{W} [{name}]", "quantity": "ratio",
                                           "component": "contract"},
                prototype_limit="Python vehicle: interpreter overhead dominates small cases", detail=common)
        b = r["bytes"]
        vb = b["value_to"] + b["value_from"]
        add(f"{r['case']}: eca.xf value bytes per call (VALUE records with DIGEST, to engine + back); "
            f"input payload {r['payload_bytes_in']} B, output payload {r['payload_bytes_out']} B",
            "bytes", int(vb), "bytes",
            {"kind": "exact"} if b["value_constant"] else
            {"kind": "abs.interval", "lo": min(map(int, b["value_to_observed"])) + min(map(int, b["value_from_observed"])),
             "hi": max(map(int, b["value_to_observed"])) + max(map(int, b["value_from_observed"])),
             "derivation": "measured", "note": "not constant over the repetitions"},
            "computed" if b["value_constant"] else "measured", command,
            cost={**base, "workload": W, "quantity": "bytes", "component": "contract"},
            detail={**common, "value_to": b["value_to"], "value_from": b["value_from"],
                    "payload_in": r["payload_bytes_in"], "payload_out": r["payload_bytes_out"],
                    "payload_note": "element bytes as the etype packs them plus AFFINE scale bytes"},
            notes="eca.xf draft.2 VALUE records of these values with digests on; constant over all "
                  f"{r['reps']} repetitions [computed]; the v0-prototype frames are a separate record")
        fs = b["frame_total_samples"]
        add(f"{r['case']}: v0-prototype JSON invocation frame bytes per call (to engine + back), beside eca.xf",
            "bytes", float(np.median(fs)), "bytes", mlog.ci_median(fs), "measured", command,
            stats=mlog.stats_of(fs), cost={**base, "workload": f"{W} [v0-prototype frames]", "quantity": "bytes",
                                           "component": "contract"},
            prototype_limit="v0-prototype invocation envelope (no draft covers it); length varies with the timing "
                            "digits it carries",
            detail={**common, "frame_to": b["frame_to"], "frame_from": b["frame_from"]}, notes=b["frame_note"])
    return ids


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--reps", type=int, default=31)
    ap.add_argument("--warmup", type=int, default=5)
    ap.add_argument("--sizes", default="16,128,512")
    ap.add_argument("--log", action="store_true")
    a = ap.parse_args(argv)
    if a.reps < 6:
        # the order-statistic interval for a median at 95% needs n >= 6
        # (mlog.median_ci); fewer would skip every case
        ap.error(f"--reps {a.reps}: at least 6 repetitions are needed for a 95% interval on a median")
    sizes = [int(s) for s in a.sizes.split(",")]
    rng = np.random.default_rng(2026)
    results, engines = [], {}
    for c in cases(sizes) + extra_cases(sizes):
        t = time.time()
        try:
            r = measure(c, a.reps, a.warmup, rng)
        except Exception as e:
            r = {"case": c.name, "skipped": f"failed: {e!r}"}
        if "skipped" in r:
            msg = "skipped " + r["skipped"]
        else:
            engines.setdefault((c.engine, json.dumps(c.config, sort_keys=True)), c.config)
            q = r["ratios"].get("L3_wire/L0") or r["ratios"].get("L3_wire/L0b")
            msg = (f"L3/{'L0' if 'L3_wire/L0' in r['ratios'] else 'L0b'} {q['median']:.2f}"
                   + ("" if r["engine_state"]["consistent"] else "  ENGINE STATE MISMATCH"))
        print(f"{c.name}: {msg} ({time.time() - t:.1f}s)", flush=True)
        results.append(r)
    for (eng, _), cfg in engines.items():
        try:
            results.append(measure_handshake(eng, cfg, a.reps))
        except Exception as e:
            results.append({"case": f"{eng} session open", "skipped": f"failed: {e!r}"})
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)

    def slim(d):
        if isinstance(d, dict):
            return {k: slim(v) for k, v in d.items() if k not in ("samples", "total_samples", "frame_total_samples")}
        return d

    with open(a.out, "w") as f:
        json.dump({"command": " ".join([sys.executable.split('/')[-1], "-m", "bench.overhead"] + (argv or sys.argv[1:])),
                   "OPENBLAS_NUM_THREADS": os.environ.get("OPENBLAS_NUM_THREADS", "unset"),
                   "results": [slim(r) for r in results]}, f, indent=1)
    if a.log:
        cmd = "cd implementation/eca && OPENBLAS_NUM_THREADS=1 python3 -m bench.overhead " + " ".join(argv or sys.argv[1:])
        try:
            ids = log_results(results, cmd)
        except EngineStateMismatch as e:
            print(str(e), file=sys.stderr)
            return 2
        print(f"logged {len(ids)} records: {ids[0]} .. {ids[-1]}" if ids else "nothing logged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
