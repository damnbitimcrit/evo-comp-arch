"""The coordinator's mechanism (eca.spec.coordinator 1.0.0-draft.4) under
fake engines and verifiers.

Fake plug-ins are written into pytest's tmp_path (manifest + descriptor +
module) and loaded with the real loader, so every descriptor goes through
the vendored eca.engine / eca.verifier document check, and every value
crosses `eca.boundary` sessions (handshake, eca.xf records). Their
behaviour (wrong values, probabilistic bounds, noise) is set in the
manifest's `config` (the vehicle side), never in the descriptor.

The fakes are FAKES: the verifier's bound is a generous recompute for
arith.add on small binary64 inputs, adequate for these inputs only.
I4 and I5 (true error <= reported bound; the requirement truly holds) need
the reference result: they are checked here with exact rational arithmetic.
"""
import json
import textwrap
from fractions import Fraction

import numpy as np
import pytest

from eca.contracts.descriptors import CONTRACTS_ENGINE, component_id
from eca.core.compose import c7b, element_abs
from eca.core.value import f64_value
from eca.coordinator import (CallPlan, CheckPlan, Coordinator, FallbackPlan, FaultModel, InvariantViolation,
                             Mechanism, ProtocolViolation, Request, StepPlan, Vec, replay, BEST, INPUT, LIT, OUT,
                             SELF)
from eca.coordinator.policy import DefaultPolicy
from eca.coordinator.protocol import acc, model_cost, transfer_vec
from eca.engines.loader import Registry, check_descriptor, load_manifest

OP = "arith.add"
U = 2.0 ** -53
# Fake cost-model times are given in microseconds-of-model and scaled to ns
# here, so that deadlines (also scaled) leave room for the coordinator's own
# Python overhead, which the final outcome measures (elapsed_ns, measured).
T = 1e6

ENGINE_PY = textwrap.dedent('''
    import os
    import numpy as np
    from eca.core.value import Bound, Prov, Repr, Value
    from eca.engines.api import Engine, Result, Usage

    class FakeAdd(Engine):
        """arith.add in binary64; behaves as config['behaviour'] says (TEST FAKE)."""
        def __init__(self, descriptor, config=None):
            super().__init__(descriptor, config)
            self.calls = []

        def execute(self, call):
            cfg = self.config
            beh = cfg.get("behaviour", "correct")
            k = len(self.calls)
            self.calls.append({"seed": call.ctx.seed, "inputs": [v.digest() for v in call.inputs]})
            if beh == "fail":
                raise RuntimeError("fake engine failure")
            a, b = (np.asarray(v.denote(), dtype=np.float64) for v in call.inputs)
            y = a + b
            n = y.size
            if beh == "correct":
                bound = Bound("abs", derivation="certified", gran="element",
                              eps=np.abs(y).reshape(-1) * 2.0 ** -53 + 5e-324)
            elif beh == "wrong":
                y = y + 1.0
                bound = Bound("abs", derivation="certified", gran="element", eps=np.full(n, 1e-300))
            elif beh == "prob":
                seq = cfg["eps_seq"]
                e = float(seq[min(k, len(seq) - 1)])
                bound = Bound("prob.abs", derivation="measured", gran="element", eps=np.full(n, e),
                              delta=float(cfg["delta_each"]), scope="each")
            elif beh == "noise":
                y = y + np.frombuffer(os.urandom(8 * n), dtype=np.uint64).astype(np.float64) * 2.0 ** -94
                bound = Bound("abs", derivation="certified", gran="element", eps=np.full(n, 1e-6))
            else:
                raise ValueError(beh)
            seed = None if call.ctx.seed is None else int(call.ctx.seed).to_bytes(8, "little")
            prov = Prov("engine-output", self.id, call.op, inputs=tuple(v.digest() for v in call.inputs), seed=seed)
            y = np.ascontiguousarray(y.reshape(call.inputs[0].repr.dims))
            return Result([Value(Repr("f64", y.shape), y, bound, prov)], Usage(wall_ns=1, energy_proxy_j=1e-12))
''')

VERIFIER_PY = textwrap.dedent('''
    import numpy as np
    from eca.core.value import Bound, Prov, Value
    from eca.engines.api import Usage
    from eca.verifiers.api import CheckResult, Verifier

    class FakeAddCheck(Verifier):
        """Recompute a + b in binary64 and bound |candidate - (a + b)| with a
        generous margin for the recompute's own rounding (TEST FAKE, sound
        for small normal binary64 inputs only)."""
        def __init__(self, descriptor, config=None):
            super().__init__(descriptor, config)
            self.calls = 0

        def check(self, req):
            self.calls += 1
            a, b = (np.asarray(v.denote(), dtype=np.float64) for v in req.inputs)
            s = a + b
            y = np.asarray(req.candidate.denote(), dtype=np.float64)
            u = 2.0 ** -53
            e = (np.abs(y - s) * (1 + 8 * u) + 4 * u * np.abs(s) + 1e-300).reshape(-1)
            bound = Bound("abs", derivation="certified", gran="element", eps=e)
            prov = Prov("verifier-output", self.id, req.op, inputs=tuple(v.digest() for v in req.inputs))
            claim = req.candidate.bound
            ok = claim.kind == "unknown" or (claim.eps is not None and bool(np.all(e <= np.max(claim.eps))))
            est = Value(req.candidate.repr, np.array(req.candidate.data), bound, prov)
            return CheckResult(est, "pass" if ok else "fail", Usage(wall_ns=1))
''')

FAKE_LINEAGE = "sq0-test-fakes"
VLINEAGE = "sq0-test-fake-verifier"
DEFECT = {VLINEAGE: {"delta": 1e-9, "justification": "test configuration: a fake verifier, no evidence"}}
CERT_FAULT = {"hi": 0.0, "derivation": "certified"}   # test configuration (labelled in each test)


def engine_desc(name, *, family="ieee-rn", params=None, time=1000.0, energy=1e-9, memory=1000.0,
                replay="seed+version"):
    em = {"family": family, "provenance": "claimed"}
    if family == "ieee-rn":
        em["params"] = {"u": U, "eta": 5e-324}
    if params is not None:
        em["params"] = params
    return {"contract": "eca.engine", "version": {"major": 1, "label": "draft.1"},
            "id": component_id("test-coordinator/" + name), "name": name,
            "implementation": {"lineage": FAKE_LINEAGE, "version": "0.0.1"},
            "substrate": "emulator:test", "trust_domain": "local", "contracts": CONTRACTS_ENGINE,
            "operations": [{"op": OP, "inputs": [{"name": "a", "reprs": ["f64"]}, {"name": "b", "reprs": ["f64"]}],
                            "outputs": [{"name": "y", "reprs": ["f64"]}], "error_model": em,
                            "cost_model": {"time_ns": {"terms": [{"coef": time * T, "pow": {}}]},
                                           "energy_j": {"terms": [{"coef": energy, "pow": {}}]},
                                           "memory_bytes": {"terms": [{"coef": memory, "pow": {}}]},
                                           "kind": "upper", "provenance": "claimed"},
                            "replay": replay}]}


def verifier_desc(name, *, lineage=VLINEAGE, time=50.0, derivation="certified"):
    return {"contract": "eca.verifier", "version": {"major": 1, "label": "draft.1"},
            "id": component_id("test-coordinator/" + name), "name": name,
            "implementation": {"lineage": lineage, "version": "0.0.1"}, "trust_domain": "local",
            "checks": [{"op": OP, "certifies": {"sense": "forward", "kind": "abs", "norm": "max", "gran": "element"},
                        "derivation": derivation, "method": "exact-recompute",
                        "precision": {"etype": "f64", "u": U}, "needs": ["inputs"],
                        "cost_model": {"time_ns": {"terms": [{"coef": time * T, "pow": {}}]},
                                       "energy_j": {"terms": [{"coef": 1e-12, "pow": {}}]},
                                       "memory_bytes": {"terms": [{"coef": 100.0, "pow": {}}]},
                                       "kind": "upper", "provenance": "claimed"}}]}


def plugin(tmp_path, desc, *, kind="engine", config=None):
    assert check_descriptor(desc) is None, check_descriptor(desc)
    d = tmp_path / f"{kind}-{desc['name']}"
    d.mkdir()
    (d / "descriptor.json").write_text(json.dumps(desc))
    src, cls = (ENGINE_PY, "FakeAdd") if kind == "engine" else (VERIFIER_PY, "FakeAddCheck")
    (d / "impl.py").write_text(src)
    (d / f"{desc['name']}.plugin.json").write_text(json.dumps(
        {"manifest": "eca.plugin", "version": "v0-prototype", "kind": kind, "descriptor": "descriptor.json",
         "binding": {"kind": "python", "file": "impl.py", "class": cls}, "config": config or {}}))
    return load_manifest(str(d / f"{desc['name']}.plugin.json"))


def registry(*handles):
    reg = Registry()
    for h in handles:
        reg.register(h)
    return reg


A_IN = [1.0, 2.0, 3.0, 4.0]
B_IN = [0.5, 0.25, 1e-3, 7.0]


def inputs():
    return [f64_value(np.array(A_IN)), f64_value(np.array(B_IN))]


def req(eps=1e-12, *, on_unmet="reject", deadline=None, reliability=None, min_derivation=None, **extra):
    r = {"contract": "eca.req", "version": {"major": 1, "label": "draft.1"},
         "accuracy": {"mode": "abs", "gran": "element", "eps": eps}, "on_unmet": on_unmet}
    if deadline is not None:
        r["deadline"] = {"ns": int(deadline * T), "kind": "hard"}
    if reliability is not None:
        r["reliability"] = reliability
    if min_derivation is not None:
        r["acceptable_uncertainty"] = {"min_derivation": min_derivation}
    r.update(extra)
    return r


def true_error_ok(value) -> bool:
    """I4 with the exact reference: |v_i - (a_i + b_i)| <= the bound's
    element magnitude, in exact rational arithmetic."""
    mags = element_abs(value.bound, value)
    if mags is None:
        return False
    y = value.denote().reshape(-1)
    for i, (a, b) in enumerate(zip(A_IN, B_IN)):
        if abs(Fraction(float(y[i])) - (Fraction(a) + Fraction(b))) > Fraction(float(mags.reshape(-1)[i])):
            return False
    return True


def exact_sum_close(value, eps) -> bool:
    """I5 for accuracy abs/element: the true error is within eps."""
    y = value.denote().reshape(-1)
    return all(abs(Fraction(float(y[i])) - (Fraction(a) + Fraction(b))) <= Fraction(eps)
               for i, (a, b) in enumerate(zip(A_IN, B_IN)))


def with_fallback(co, request, fb_engine, *, cert=None, cert_needed=False, compute=None):
    """co.prepare() with a mechanism whose fallback plan the test chooses."""
    run = co.prepare(request)
    m0 = run.mech
    fb = FallbackPlan(compute or (lambda seed: StepPlan([CallPlan(fb_engine, OP, (INPUT(0), INPUT(1)))])),
                      cert, cert_needed)
    m = Mechanism(request_id=run.rid, op=OP, inputs=list(request.inputs), limits=m0.B, A=m0.A,
                  defect=co.verifier_defect, fallback=fb, executor=run.executor, judge=run.judge,
                  on_unmet=m0.on_unmet)
    run.mech = m
    run.box["mech"] = m
    return run


def step(engine_id):
    return StepPlan([CallPlan(engine_id, OP, (INPUT(0), INPUT(1)))])


def check_trace_invariants(trace, B):
    """I1, I1b, I2 recomputed from the trace (independently of the
    mechanism's own assertions)."""
    for t in trace:
        S, R, F = (Vec.of(t[k]) for k in ("S", "R", "F_best"))
        assert S.le(B), ("I2", t)
        if t["phase"] == "RUN":
            assert F.le(R), ("I1", t)
            assert (S + R).le(B), ("I1b", t)


# ======================================================== reject first ==
def test_reject_before_spending_nothing_is_called(tmp_path):
    """Catches: a coordinator that starts an engine (or a handshake) before
    admission, or that spends anything on a request it rejects (I6)."""
    spy = plugin(tmp_path, engine_desc("spy", time=1e6))
    co = Coordinator(registry(spy), verifier_defect={})
    out = co.submit(Request(req(deadline=1e5), OP, inputs()))
    assert out.status == "rejected"
    assert out.document["unmet"] == ["deadline"] and "result" not in out.document
    assert spy.instance.calls == []
    assert out.stats["boundaries"] == [] and out.stats["handshakes"] == []
    assert Vec.of(out.stats["resources"]["S"]).is_zero()
    assert out.stats["consistency"] == []
    assert out.replay_log.committed is None


def test_reject_unsatisfiable_field_under_reject_but_not_under_best_effort(tmp_path):
    """Catches: admission that ignores what no plan can satisfy (eca.req
    2.11: say so before spending), or that rejects a best-effort request.
    integrity.independent = true is unsatisfiable in this prototype under the
    governance default (every component shares the process)."""
    spy = plugin(tmp_path, engine_desc("spy", time=1e3))
    co = Coordinator(registry(spy), verifier_defect={})
    r = req(deadline=1e9, integrity={"level": "lineage", "independent": True})
    out = co.submit(Request(r, OP, inputs()))
    assert out.status == "rejected" and out.document["unmet"] == ["integrity"]
    assert spy.instance.calls == []
    r2 = dict(r, on_unmet="best_effort_with_bounds")
    out2 = co.submit(Request(r2, OP, inputs()))
    assert out2.status == "unmet" and out2.document["unmet"] == ["integrity"]
    assert "result" in out2.document and out2.stats["consistency"] == []


# ===================================================== invariants, a run ==
def test_invariants_hold_through_a_run_with_replanning(tmp_path):
    """Catches: a transition that leaves the reserve below the fallback's
    cost from best (I1), borrows the reserve (I1b) or overspends (I2), seen
    independently of the mechanism's own assertions; and a run whose
    committed value is wrong or whose bound is dishonest (I4, I5 with the
    exact reference)."""
    w = plugin(tmp_path, engine_desc("wrong-cheap", time=100.0), config={"behaviour": "wrong"})
    c = plugin(tmp_path, engine_desc("correct-mid", time=1000.0))
    f = plugin(tmp_path, engine_desc("fallback-portable", time=5000.0, replay="seed"))
    v = plugin(tmp_path, verifier_desc("check"), kind="verifier")
    co = Coordinator(registry(w, c, f, v), verifier_defect=DEFECT, delta_fault=CERT_FAULT)
    r = req(deadline=1e6, reliability=1 - 1e-6, min_derivation="certified")
    out = co.submit(Request(r, OP, inputs()))
    kinds = [t["t"] for t in out.trace]
    assert kinds == ["admit", "engine_step", "check", "engine_step", "check", "commit_met"], kinds
    check_trace_invariants(out.trace, Vec.of(out.stats["resources"]["B"]))
    assert out.status == "met"
    assert out.result.prov.producer == c.id
    assert true_error_ok(out.result) and exact_sum_close(out.result, 1e-12)
    assert out.stats["consistency"] == []


def test_corrupted_bookkeeping_is_caught_by_the_runtime_invariants(tmp_path):
    """Catches: a mechanism whose invariant checks do not run, or that lets
    D decrease (C-SELECT rule 2) when its private state is written."""
    p = plugin(tmp_path, engine_desc("prob", family="empirical", params={"eps_rel": 0, "eps_abs": 1.0,
                                                                          "delta": 2.5e-4}),
               config={"behaviour": "prob", "eps_seq": [1.0], "delta_each": 2.5e-4})
    f = plugin(tmp_path, engine_desc("fb", time=5000.0))
    co = Coordinator(registry(p, f), verifier_defect={})
    run = with_fallback(co, Request(req(reliability=1 - 1e-2), OP, inputs()), f.id)
    m = run.mech
    m.admit()
    m.engine_step(step(p.id))
    m.discard()
    assert m.D > 0
    m._D = 0.0                      # bypassing the read-only property
    with pytest.raises(InvariantViolation, match="D decreased"):
        m.engine_step(step(p.id))


# ======================================================== mutants ==
def _mut_setup(tmp_path, *, deadline=1e6, release_engine=False):
    cheap = plugin(tmp_path, engine_desc("cand", time=1000.0))
    fb = plugin(tmp_path, engine_desc("fb", time=5000.0))
    v = plugin(tmp_path, verifier_desc("check", time=300.0), kind="verifier")
    hs = [cheap, fb, v]
    refine = None
    if release_engine:
        refine = plugin(tmp_path, engine_desc("refine", time=100.0))
        hs.append(refine)
    co = Coordinator(registry(*hs), verifier_defect=DEFECT)
    r = req(deadline=deadline, reliability=1 - 1e-6)
    zeros = f64_value(np.zeros(4))
    compute = None
    if release_engine:
        def compute(seed):
            if seed.is_inputs:
                return StepPlan([CallPlan(fb.id, OP, (INPUT(0), INPUT(1)))])
            return StepPlan([CallPlan(refine.id, OP, (BEST(), LIT(zeros)))])
    run = with_fallback(co, Request(r, OP, inputs()), fb.id, compute=compute)
    return co, run, cheap, fb, v, refine


def test_mutant_unbudgeted_check_is_refused(tmp_path):
    """Mutant unbudgeted-check: a check paid from the reserve. The spendable
    budget (299 ns) cannot pay the check (300 ns) though the reserve (5000 ns)
    could: ProtocolViolation, nothing changes, and the request still
    completes through the fallback within B."""
    co, run, cheap, fb, v, _ = _mut_setup(tmp_path, deadline=5000 + 1000 + 299)
    m = run.mech
    m.admit()
    m.engine_step(step(cheap.id))
    snap = m.snapshot()
    with pytest.raises(ProtocolViolation, match="never paid from the reserve"):
        m.check(CheckPlan(v.id, "exact-recompute"))
    assert m.snapshot() == snap and v.instance.calls == 0
    out = co.complete(run)
    assert out.status == "met" and out.stats["consistency"] == []
    check_trace_invariants(out.trace, m.B)


def test_mutant_release_unverified_and_seeded_fallback_from_best(tmp_path):
    """Mutant release-unverified: releasing the reserve against an
    unverified candidate's fallback cost. Refused before and after the
    engine step; allowed once a check verified progress. Then the fallback
    starts from best verified (its call reads best's digest) and, being
    uncertified, reports the seed's delta_defect (C-SELECT rule 5).
    Catches: release against claims, a fallback that ignores best, and an
    uncertified fallback reporting delta 0 for a checked seed (mutant
    fallback-ignores-seed-delta)."""
    co, run, cheap, fb, v, refine = _mut_setup(tmp_path, release_engine=True)
    m = run.mech
    m.admit()
    assert m.R == m.F0 and m.R.time_ns >= 5000.0 * T
    snap = m.snapshot()
    with pytest.raises(ProtocolViolation, match="not below R"):
        m.release()
    assert m.snapshot() == snap
    m.engine_step(step(cheap.id))
    snap = m.snapshot()
    # F(best) for the refine plan: its cost model plus the modelled payload
    # transfer (arith.add, n = 4, f64: 2 inputs + 1 output x 32 bytes), which
    # every guard and F include since review C-F3
    refine_cost = model_cost(refine.descriptor["operations"][0]["cost_model"], {"n": 4}) + transfer_vec(96)
    with pytest.raises(ProtocolViolation, match="only against verified progress"):
        m.release(to=refine_cost)
    assert m.snapshot() == snap
    out = m.check(CheckPlan(v.id, "exact-recompute"))
    assert out.kept and m.best.verified
    m.release()
    assert m.R == refine_cost
    best = m.best
    c = m.fallback()
    assert m.calls[-1].engine == refine.id and m.calls[-1].inputs[0] == best.value.digest()
    assert not c.certified and c.defect == DEFECT[VLINEAGE]["delta"] and c.delta == c.defect
    o = co.complete(run)
    assert o.status == "met" and o.result.bound.delta == DEFECT[VLINEAGE]["delta"]
    check_trace_invariants(o.trace, m.B)


@pytest.mark.parametrize("mutant", ["fallback-from-unverified", "commit-unverified", "reset-after-recovery",
                                    "commit-inputs", "write-best"])
def test_mutants_forbidden_transitions_are_refused(tmp_path, mutant):
    """Each mutant of the draft's section 4 as a policy request: refused with
    ProtocolViolation, state unchanged. Catches a mechanism that trusts the
    policy to respect the guards."""
    co, run, cheap, fb, v, _ = _mut_setup(tmp_path)
    m = run.mech
    m.admit()
    if mutant == "commit-inputs":
        snap = m.snapshot()
        with pytest.raises(ProtocolViolation):
            m.commit_met()
        assert m.snapshot() == snap
        return
    m.engine_step(step(cheap.id))
    if mutant == "reset-after-recovery":
        m.check(CheckPlan(v.id, "exact-recompute"))
    snap = m.snapshot()
    with pytest.raises(ProtocolViolation):
        if mutant == "fallback-from-unverified":
            m.fallback(seed=m.cand)
        elif mutant == "commit-unverified":
            m.commit_met(record=m.cand)
        elif mutant == "reset-after-recovery":
            m.D = 0.0
        elif mutant == "write-best":
            m.best = m.cand
    assert m.snapshot() == snap


class CommitUnverifiedPolicy(DefaultPolicy):
    """A broken policy: commits the candidate it just received."""

    def run(self, mech, plan, ctx):
        mech.admit()
        mech.engine_step(plan.candidates[0].step(ctx))
        mech.commit_met(record=mech.cand)


def test_broken_policy_is_refused_and_the_request_still_completes(tmp_path):
    """Catches: a coordinator that lets a policy's forbidden transition
    through, or strands the request when a policy breaks."""
    cheap = plugin(tmp_path, engine_desc("cand", time=1000.0))
    fb = plugin(tmp_path, engine_desc("fb", time=5000.0, replay="seed"))
    co = Coordinator(registry(cheap, fb), verifier_defect={}, policy=CommitUnverifiedPolicy())
    out = co.submit(Request(req(deadline=1e6), OP, inputs()))
    assert out.stats["protocol_violations"] and "commit-unverified" in out.stats["protocol_violations"][0]["reason"]
    assert [t["t"] for t in out.trace] == ["admit", "engine_step", "discard", "fallback"]
    assert out.status == "met" and out.result.prov.producer == fb.id
    assert out.stats["consistency"] == []


# ======================================================= on_unmet ==
@pytest.mark.parametrize("on_unmet", ["reject", "best_effort_with_bounds"])
def test_on_unmet_reject_withholds_the_value_best_effort_delivers_it(tmp_path, on_unmet):
    """eps = 0 cannot be met by a rounded sum's bound. Catches: a value
    delivered under `reject`, a value withheld under best effort, an unmet
    list that is not exactly the failing fields (eca.req 3.2), and a
    dishonest bound on the delivered value (I4, exact reference)."""
    f = plugin(tmp_path, engine_desc("fb", time=5000.0))
    co = Coordinator(registry(f), verifier_defect={})
    out = co.submit(Request(req(eps=0.0, on_unmet=on_unmet, deadline=1e6), OP, inputs()))
    assert out.status == "unmet" and out.document["unmet"] == ["accuracy"]
    assert out.stats["reached_bound"]["kind"] == "abs"
    assert out.stats["consistency"] == []
    if on_unmet == "reject":
        assert "result" not in out.document and out.result is None
    else:
        assert "result" in out.document and true_error_ok(out.result)


# ======================================================== C-SELECT ==
def _prob_setup(tmp_path, eps_seq, rho):
    p = plugin(tmp_path, engine_desc("prob", family="empirical", params={"eps_rel": 0, "eps_abs": 1.0,
                                                                          "delta": 2.5e-4}, time=100.0),
               config={"behaviour": "prob", "eps_seq": eps_seq, "delta_each": 2.5e-4})
    f = plugin(tmp_path, engine_desc("fb", time=5000.0))
    co = Coordinator(registry(p, f), verifier_defect={})
    out = co.submit(Request(req(eps=1e-6, deadline=1e6, reliability=rho), OP, inputs()))
    return p, f, out


def _ds(out):
    return [t["D"] for t in out.trace]


def test_c_select_retries_stop_when_the_allowance_is_exhausted(tmp_path):
    """Each attempt's joint delta is 4 x 2.5e-4 = 1e-3; A = 3.5e-3 admits
    three. Catches: retry-until-it-looks-good beyond the allowance (RM-1),
    D reset or decreased, and a fallback that is not taken when the
    allowance runs out (C-SELECT rule 4)."""
    p, f, out = _prob_setup(tmp_path, [1.0], 1 - 3.5e-3)
    assert len(p.instance.calls) == 3
    assert len({c["seed"] for c in p.instance.calls}) == 3          # fresh seed per candidate (R-SELECT 2)
    assert len(f.instance.calls) == 1
    d1 = float(c7b(2.5e-4, 4))
    assert out.stats["delta"]["D"] == acc(acc(d1, d1), d1)
    ds = _ds(out)
    assert ds == sorted(ds)
    assert any("exhaustion" in n for n in out.stats["notes"])
    # the committed bound is the deterministic fallback's: delta_defect only (none here)
    assert out.status == "met" and out.stats["delta"]["commit"] == 0.0
    assert out.result.bound.kind == "abs"


def test_c_select_reported_delta_is_the_accumulated_delta(tmp_path):
    """The third attempt's bound meets the requirement. Catches mutant
    per-attempt-delta (reporting the committed candidate's own delta) and
    forget-discarded-delta: the reported delta is the BA64 sum over all
    three candidates received, in the outcome's committed bound."""
    p, f, out = _prob_setup(tmp_path, [1.0, 1.0, 1e-9], 1 - 3.5e-3)
    assert out.status == "met" and len(p.instance.calls) == 3 and f.instance.calls == []
    d1 = float(c7b(2.5e-4, 4))
    want = acc(acc(d1, d1), d1)
    assert out.result.bound.kind == "prob.abs" and out.result.bound.scope == "joint"
    assert out.result.bound.delta == want == out.stats["delta"]["commit"] == out.stats["delta"]["ghost"]
    assert out.result.bound.delta > d1
    assert out.document["result"]["bound"]["delta"] == want
    assert out.stats["consistency"] == []


def test_d_never_resets_after_a_detected_fault(tmp_path):
    """Mutant reset-after-recovery as a policy request after a check (the
    recovery point): refused, D unchanged, and the next candidate adds to
    it. Catches a mechanism whose D can be restarted."""
    p = plugin(tmp_path, engine_desc("prob", family="empirical", params={"eps_rel": 0, "eps_abs": 1.0,
                                                                          "delta": 2.5e-4}, time=100.0),
               config={"behaviour": "prob", "eps_seq": [1.0], "delta_each": 2.5e-4})
    f = plugin(tmp_path, engine_desc("fb", time=5000.0))
    v = plugin(tmp_path, verifier_desc("check"), kind="verifier")
    defect = {VLINEAGE: {"delta": 0.0, "justification": "test configuration: zero only for this unit test"}}
    co = Coordinator(registry(p, f, v), verifier_defect=defect)
    run = with_fallback(co, Request(req(eps=1e-6, reliability=1 - 1e-2), OP, inputs()), f.id)
    m = run.mech
    m.admit()
    m.engine_step(step(p.id))
    m.check(CheckPlan(v.id, "exact-recompute"))
    d = m.D
    with pytest.raises(ProtocolViolation, match="never reset"):
        m.D = 0.0
    assert m.D == d > 0
    m.engine_step(step(p.id))
    assert m.D == acc(d, float(c7b(2.5e-4, 4)))


# ======================================================= delta_defect ==
def test_a_verifier_lineage_without_delta_defect_is_not_used(tmp_path):
    """D-formal-31 / F-D9: delta_defect never defaults to zero. Catches a
    coordinator that calls (or lets a policy call) a verifier whose lineage
    has no configured allowance, or that accepts a configuration without one."""
    c = plugin(tmp_path, engine_desc("cand", time=1000.0))
    f = plugin(tmp_path, engine_desc("fb", time=5000.0, replay="seed"))
    v = plugin(tmp_path, verifier_desc("check"), kind="verifier")
    with pytest.raises(TypeError):
        Coordinator(registry(c, f, v))                                # no default
    with pytest.raises(ValueError):
        Coordinator(registry(c, f, v), verifier_defect={VLINEAGE: {"delta": 0.0}})   # no justification
    co = Coordinator(registry(c, f, v), verifier_defect={}, delta_fault=CERT_FAULT)
    r = req(deadline=1e6, reliability=1 - 1e-6, min_derivation="certified", on_unmet="best_effort_with_bounds")
    out = co.submit(Request(r, OP, inputs()))
    assert v.instance.calls == 0
    opt = next(o for o in out.stats["verifier_options"] if o["verifier"] == v.id)
    assert not opt["usable"] and "delta_defect" in opt["reason"]
    assert out.status == "unmet" and out.stats["commit"]["at_min"] is False      # nothing could certify
    run = with_fallback(co, Request(r, OP, inputs()), f.id)
    run.mech.admit()
    run.mech.engine_step(step(c.id))
    with pytest.raises(ProtocolViolation, match="no delta_defect"):
        run.mech.check(CheckPlan(v.id, "exact-recompute"))


# =================================================== fault injection ==
@pytest.mark.parametrize("with_correct_candidate", [True, False])
def test_fault_injection_wrong_engine_caught_and_a_correct_result_committed(tmp_path, with_correct_candidate):
    """A fake engine returns wrong values (+1) with confident claimed
    bounds (1e-300). The fake verifier catches it; the run still commits a
    correct result: by re-planning onto another engine, or by the certified
    fallback. Catches commit-unverified and unsound-verifier behaviour, and
    a dishonest committed bound (I4, I5 with the exact reference)."""
    w = plugin(tmp_path, engine_desc("wrong", time=100.0), config={"behaviour": "wrong"})
    hs = [w]
    c = None
    if with_correct_candidate:
        c = plugin(tmp_path, engine_desc("correct", time=1000.0))
        hs.append(c)
    f = plugin(tmp_path, engine_desc("fb-portable", time=5000.0, replay="seed"))
    v = plugin(tmp_path, verifier_desc("check"), kind="verifier")
    co = Coordinator(registry(*hs, f, v), verifier_defect=DEFECT, delta_fault=CERT_FAULT)
    r = req(eps=1e-12, deadline=1e6, reliability=1 - 1e-6, min_derivation="certified")
    out = co.submit(Request(r, OP, inputs()))
    assert len(w.instance.calls) == 1
    assert out.stats["checks"][0]["kept"] in (True, False)       # caught: its established bound fails
    assert out.status == "met"
    assert out.result.prov.producer == (c.id if c else f.id)
    assert out.result.prov.verified[0] == v.id                  # VERIFIED names the verifier
    assert true_error_ok(out.result) and exact_sum_close(out.result, 1e-12)
    assert out.document["evidence"]["integrity"]["level"] == "verified"
    if not with_correct_candidate:
        assert out.stats["commit"]["via"] == "fallback" and out.stats["commit"]["certified"]
        # C-CERT: the reserve covered computing AND certifying the fallback's result,
        # each with its modelled payload transfer (review C-F3): the call moves
        # 96 bytes; the check 64 (inputs) + 2 x 32 (candidate there and back,
        # counted a priori at the widest etype, 8 bytes)
        fb_cost = model_cost(f.descriptor["operations"][0]["cost_model"], {"n": 4}) + transfer_vec(96)
        cert_cost = model_cost(v.descriptor["checks"][0]["cost_model"], {"n": 4}) + transfer_vec(128)
        assert Vec.of(out.stats["resources"]["F0"]) == fb_cost + cert_cost
    else:
        assert len(out.stats["checks"]) == 2                    # two checks by one lineage ...
    # ... delta_defect counted once per lineage the commit rests on (section 1.3)
    assert out.stats["delta"]["defect"] == DEFECT[VLINEAGE]["delta"] == out.stats["delta"]["commit"]
    assert out.stats["delta"]["lineages"] == [VLINEAGE]
    assert out.stats["consistency"] == []


def test_integrity_independent_false_under_governance_requester_verdict_in_stats(tmp_path):
    """The bare draft.1 flag is the governance-default verdict (every class):
    false for in-process components. The requester's narrower model
    (producer-algorithm only) is independent (a defining-property check),
    and that verdict travels in stats with its statement. Catches a
    coordinator that sets the bare flag from lineage strings (different
    here) or from the requester's narrower model (D-ref-impl-01)."""
    c = plugin(tmp_path, engine_desc("correct", time=1000.0))
    f = plugin(tmp_path, engine_desc("fb", time=5000.0, replay="seed"))
    v = plugin(tmp_path, verifier_desc("check"), kind="verifier")
    assert c.lineage != v.lineage
    co = Coordinator(registry(c, f, v), verifier_defect=DEFECT, delta_fault=CERT_FAULT)
    r = req(deadline=1e6, reliability=1 - 1e-6, min_derivation="certified")
    out = co.submit(Request(r, OP, inputs(), fault_model=FaultModel(("producer-algorithm",), "requester")))
    assert out.status == "met"
    assert out.document["evidence"]["integrity"] == {"level": "verified", "independent": False}
    ind = out.stats["independence"]
    assert ind["governance"]["independent"] is False
    assert ind["requester"]["independent"] is True and ind["requester"]["derivation"] == "modelled"
    assert ind["requester_at_required_derivation"] is False        # modelled < measured
    assert ind["requester"]["fault_model"]["required"] == ["producer-algorithm"]
    assert "producer-algorithm" in ind["statement"]
    # the committed deterministic bound carries delta_defect (C-SELECT rule 3)
    assert out.result.bound.kind == "prob.abs" and out.result.bound.delta == DEFECT[VLINEAGE]["delta"]


# ============================================================= replay ==
def test_replay_with_a_log_required_ancestor(tmp_path):
    """A noisy log-required engine (os.urandom noise: not re-drawable)
    produces the committed value. Catches a replay log that omits the
    output only a log can reproduce, or a replay that is not bit for bit."""
    n = plugin(tmp_path, engine_desc("noisy", time=1000.0, replay="log-required"), config={"behaviour": "noise"})
    co = Coordinator(registry(n), verifier_defect={})
    out = co.submit(Request(req(eps=1e-3, deadline=1e7), OP, inputs()))
    assert out.status == "met" and out.result.prov.producer == n.id
    [e] = out.replay_log.entries
    assert e.ancestor and e.logged_outputs is not None
    log = json.loads(out.replay_log.dumps())                    # survives JSON
    v = replay(log, co.registry)
    assert v.digest() == out.result.digest() and np.array_equal(v.data, out.result.data)
    assert v.bound.kind == out.result.bound.kind
    # re-executing the noisy engine would not reproduce it
    again = co.submit(Request(req(eps=1e-3, deadline=1e7), OP, inputs()))
    assert again.result.digest() != out.result.digest()
    assert determinism_level(out) == "replayable"


def determinism_level(out):
    return out.document["evidence"]["determinism"]["level"]


def test_replay_logs_only_what_cannot_be_replayed(tmp_path):
    """A log-required candidate whose output is discarded is not logged in
    full; the committed value (a seed+version fallback) is re-executed with
    its logged seed. Catches a log that stores everything (or nothing) and a
    replay that ignores seeds or versions."""
    n = plugin(tmp_path, engine_desc("noisy", time=100.0, replay="log-required"), config={"behaviour": "noise"})
    f = plugin(tmp_path, engine_desc("fb", time=5000.0))
    co = Coordinator(registry(n, f), verifier_defect={})
    out = co.submit(Request(req(eps=1e-12, deadline=1e7), OP, inputs()))
    assert out.status == "met" and out.result.prov.producer == f.id
    en, ef = out.replay_log.entries
    assert en.engine == n.id and not en.ancestor and en.logged_outputs is None
    assert ef.engine == f.id and ef.ancestor and ef.logged_outputs is None and ef.seed is not None
    v = replay(out.replay_log, co.registry)
    assert v.digest() == out.result.digest()
    assert f.instance.calls[-1]["seed"] == ef.seed
    # a different implementation version cannot replay seed+version
    f.descriptor["implementation"]["version"] = "9.9.9"
    from eca.coordinator import ReplayError
    with pytest.raises(ReplayError, match="seed\\+version"):
        replay(out.replay_log, co.registry)


# ===================================================== composite steps ==
def test_composite_step_costs_the_sum_and_only_its_final_value_is_the_candidate(tmp_path):
    """An engine step of two boundary calls (the second reads the first's
    output). Catches: a composite step charged less than the sum of its
    calls' cost bounds, an intermediate taken as the candidate, a replay log
    that misses an intermediate ancestor or a literal input, and a plan whose
    later call has no declared sizes (its cost could not be bounded).
    The candidate is add(OUT(0), 0), not the request op on the request
    inputs, so its own bound does not establish it (review C-F1: check(SELF)
    is refused); a verifier check of the request's computation does."""
    c = plugin(tmp_path, engine_desc("stage", time=100.0))
    f = plugin(tmp_path, engine_desc("fb", time=5000.0, replay="seed"))
    v = plugin(tmp_path, verifier_desc("check"), kind="verifier")
    co = Coordinator(registry(c, f, v), verifier_defect=DEFECT)
    zeros = f64_value(np.zeros(4))
    bad = StepPlan([CallPlan(c.id, OP, (INPUT(0), INPUT(1))), CallPlan(c.id, OP, (OUT(0), LIT(zeros)))])
    run = with_fallback(co, Request(req(eps=1e-3, deadline=1e6, reliability=1 - 1e-6), OP, inputs()), f.id)
    m = run.mech
    m.admit()
    snap = m.snapshot()
    with pytest.raises(ProtocolViolation, match="declare its sizes"):
        m.engine_step(bad)
    assert m.snapshot() == snap
    plan = StepPlan([CallPlan(c.id, OP, (INPUT(0), INPUT(1))),
                     CallPlan(c.id, OP, (OUT(0), LIT(zeros)), sizes={"n": 4})], label="two-call step")
    total = m.call_cost(plan.calls[0]) + m.call_cost(plan.calls[1])
    assert m.step_cost(plan) == total
    rec = m.engine_step(plan)
    assert m.S == total
    assert len(m.calls) == 2 and rec.call == (1, 0)
    assert m.calls[1].inputs == [m.calls[0].outputs[0].digest(), zeros.digest()]
    snap = m.snapshot()
    with pytest.raises(ProtocolViolation, match="request op"):
        m.check(SELF)
    assert m.snapshot() == snap
    m.check(CheckPlan(v.id, "exact-recompute"))
    m.commit_met()
    out = co.complete(run)
    assert out.status == "met" and out.stats["consistency"] == []
    assert [e.index for e in out.replay_log.entries if e.ancestor] == [0, 1]
    assert replay(out.replay_log, co.registry).digest() == out.result.digest()


def test_measured_cost_above_its_model_is_reported_and_not_used(tmp_path):
    """An engine whose cost model claims 1 ns per call: every real call
    exceeds it. Catches: a violation that goes unreported, or one that
    changes a decision (guards use the model only)."""
    e = plugin(tmp_path, engine_desc("optimist", time=1e-6))
    co = Coordinator(registry(e), verifier_defect={})
    out = co.submit(Request(req(eps=1e-3), OP, inputs()))
    assert out.status == "met"
    v = [x for x in out.stats["cost_model_violations"] if x["resource"] == "time_ns"]
    assert v and v[0]["measured"] > v[0]["model"] and v[0]["component"] == e.id
    assert out.stats["energy_proxy_j"] > 0
    assert out.document["evidence"]["energy_j"]["accounting"] == "ref-impl-energy-proxy"
