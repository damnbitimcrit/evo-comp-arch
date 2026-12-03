"""Regression tests for the 2026-12-02 independent review of the coordinator
(findings C-F1 .. C-F7 and X-XF-5). Each test reproduces the reviewer's
probe as a mutant or a failing run and checks that the mechanism now
refuses it, or that the outcome is now consistent.

The fakes are those of tests/test_coordinator_protocol.py (TEST FAKES, see
that module's docstring). I4 (true error <= reported bound) is checked with
the exact rational reference where a result is committed.
"""
from dataclasses import replace

import numpy as np
import pytest

from eca import energy
from eca.contracts import xf
from eca.core.value import f64_value
from eca.coordinator import (CallPlan, CheckPlan, Coordinator, FallbackPlan, FaultModel, Mechanism,
                             ProtocolViolation, Request, StepPlan, Vec, BEST, INPUT, LIT, OUT, SELF)
from eca.coordinator.policy import DefaultPolicy
from eca.coordinator.protocol import model_cost
from eca.engines.loader import discover
from eca.verifiers import independence as IND

from test_coordinator_protocol import (A_IN, CERT_FAULT, DEFECT, OP, T, VLINEAGE, _mut_setup,
                                       check_trace_invariants, engine_desc, inputs, plugin, registry, req, step,
                                       true_error_ok, verifier_desc, with_fallback)


# ============================================================ C-F1 / C-F2 ==
class _SelfOnOtherComputation(DefaultPolicy):
    """Review probe r1 as a policy: admit -> engine_step(not the request's
    computation) -> check(SELF) -> commit_met."""

    def __init__(self, variant):
        super().__init__()
        self.variant = variant

    def run(self, mech, plan, ctx):
        self._chosen.pop(id(plan))
        d64 = next(h for h in ctx.registry.engines.values() if h.descriptor["name"] == "digital64")
        mech.admit()
        if self.variant == "other-op":
            st = StepPlan([CallPlan(d64.id, "arith.mul", (INPUT(0), INPUT(1)))])
        else:
            st = StepPlan([CallPlan(d64.id, "arith.add", (LIT(f64_value(np.array(A_IN) * 10)), INPUT(1)))])
        mech.engine_step(st)
        mech.check(SELF)
        mech.commit_met()


@pytest.mark.parametrize("variant", ["other-op", "literal-inputs"])
def test_self_check_refused_unless_the_candidate_is_the_request_op_on_its_inputs(variant):
    """Review C-F1, probe r1 (real registry, digital64): a policy that
    computes arith.mul(a, b), or arith.add(10a, b), and asks check(SELF) for
    a request arith.add(a, b). Catches a mechanism that lets the Rule 5.1
    self-establishing check stand for a bound on another computation (I4
    failed by 17 and 36 against reported bounds near 4e-15)."""
    reg = discover()
    r = {"contract": "eca.req", "version": {"major": 1, "label": "draft.1"},
         "accuracy": {"mode": "abs", "gran": "element", "eps": 1e-12}, "on_unmet": "reject"}
    co = Coordinator(reg, verifier_defect={}, policy=_SelfOnOtherComputation(variant))
    ins = inputs()
    out = co.submit(Request(r, OP, ins))
    viol = out.stats["protocol_violations"]
    assert viol and viol[0]["transition"] == "check", viol
    assert "request op" in viol[0]["reason"]
    # the request still completes (fallback) and the committed bound is honest
    assert out.status == "met" and out.stats["consistency"] == []
    assert out.result.prov.op == OP and tuple(out.result.prov.inputs) == tuple(v.digest() for v in ins)
    assert true_error_ok(out.result)
    assert out.stats["commit"]["via"] == "fallback"


def test_self_check_refused_when_the_capped_bound_does_not_meet_and_reserve_not_released(tmp_path):
    """Review C-F1/C-F2, probe r3: a candidate whose bound is 1e-6 against
    eps 1e-12 (judge.meets False) was accepted by check(SELF), kept as best,
    and the reserve released against it (R 1e9 -> 1e7 ns) with a fallback
    that reads its seed. Catches release against an unverified claim."""
    cand = plugin(tmp_path, engine_desc("cand", time=10.0), config={"behaviour": "noise"})
    cheap = plugin(tmp_path, engine_desc("polish", time=10.0))
    big = plugin(tmp_path, engine_desc("full", time=1000.0))
    co = Coordinator(registry(cand, cheap, big), verifier_defect={})

    def compute(seed):
        if seed.is_inputs:
            return StepPlan([CallPlan(big.id, OP, (INPUT(0), INPUT(1)))])
        return StepPlan([CallPlan(cheap.id, OP, (BEST(), INPUT(1)))])
    run = co.prepare(Request(req(eps=1e-12, deadline=1200.0), OP, inputs()))
    m0 = run.mech
    m = Mechanism(request_id=run.rid, op=OP, inputs=inputs(), limits=m0.B, A=m0.A, defect={},
                  fallback=FallbackPlan(compute, None, False, uses_seed=True), executor=run.executor,
                  judge=run.judge, on_unmet=m0.on_unmet)
    run.mech = m
    run.box["mech"] = m
    m.admit()
    R0 = m.R
    rec = m.engine_step(step(cand.id))
    assert not run.judge.meets(rec, 0.0)[0]
    assert m.check_enabled(SELF)[0] is False
    snap = m.snapshot()
    with pytest.raises(ProtocolViolation, match="does not meet"):
        m.check(SELF)
    assert m.snapshot() == snap and m.best.is_inputs
    m.discard()
    with pytest.raises(ProtocolViolation):
        m.release()
    assert m.R == R0
    out = co.complete(run)
    assert out.status == "met" and out.result.prov.producer == big.id and true_error_ok(out.result)
    check_trace_invariants(out.trace, m.B)


def test_mutant_release_via_self_on_a_candidate_that_is_not_the_request_computation(tmp_path):
    """Review C-F2, probe r3b, with the suite's own _mut_setup: the reserve
    was released (R 5e9 -> 1e8 ns) with no verifier call through
    check(SELF). A candidate computed from inputs that are not the request's
    is refused by check(SELF), the state is unchanged, and release stays
    refused. The exact r3b sequence on a candidate that IS the request op on
    the request inputs, whose Rule 5.1-capped bound meets the requirement,
    is self-establishing (friction F-C1): release against it is then release
    against verified progress, and its bound is honest (I4)."""
    co, run, cheap, fb, v, refine = _mut_setup(tmp_path, release_engine=True)
    m = run.mech
    m.admit()
    R0 = m.R
    refine_cost = m.call_cost(CallPlan(refine.id, OP, (INPUT(0), INPUT(1))))
    m.engine_step(StepPlan([CallPlan(cheap.id, OP, (LIT(f64_value(np.array(A_IN) * 10)), INPUT(1)))]))
    snap = m.snapshot()
    with pytest.raises(ProtocolViolation, match="request op"):
        m.check(SELF)
    assert m.snapshot() == snap
    with pytest.raises(ProtocolViolation):
        m.release(to=refine_cost)
    assert m.R == R0 and v.instance.calls == 0
    m.discard()
    # the r3b sequence proper, on the request's own computation
    m.engine_step(step(cheap.id))
    out = m.check(SELF)
    assert out.kept and m.best.established_by == "rule-5.1" and true_error_ok(m.best.value)
    m.release()
    assert m.R.le(R0) and m.R.lt_some(R0)
    check_trace_invariants(m.trace, m.B)


def test_self_check_refused_for_a_composite_candidate(tmp_path):
    """Review C-F1: a composite step (as_op) is not one call of the request
    op, even when its bound would be accepted (accuracy 'any'), and a
    composite without as_op whose last call reads another call's output is
    not the request op on the request inputs either."""
    c = plugin(tmp_path, engine_desc("stage", time=100.0))
    f = plugin(tmp_path, engine_desc("fb", time=5000.0))
    co = Coordinator(registry(c, f), verifier_defect={})
    zeros = f64_value(np.zeros(4))
    r = {"contract": "eca.req", "version": {"major": 1, "label": "draft.1"}, "accuracy": "any",
         "on_unmet": "reject", "deadline": {"ns": int(1e6 * T), "kind": "hard"}}
    run = with_fallback(co, Request(r, OP, inputs()), f.id)
    m = run.mech
    m.admit()
    for as_op in (OP, None):
        plan = StepPlan([CallPlan(c.id, OP, (INPUT(0), INPUT(1))),
                         CallPlan(c.id, OP, (OUT(0), LIT(zeros)), sizes={"n": 4})], as_op=as_op)
        m.engine_step(plan)
        snap = m.snapshot()
        with pytest.raises(ProtocolViolation):
            m.check(SELF)
        assert m.snapshot() == snap
        m.discard()
    assert m.best.is_inputs


def test_commit_met_rechecks_a_self_established_best(tmp_path):
    """Review C-F1: commit_met re-checks the provenance condition for a
    best established by Rule 5.1. A best planted past the guards (private
    state written, as a broken policy could in Python) is refused."""
    c = plugin(tmp_path, engine_desc("cand", time=100.0))
    f = plugin(tmp_path, engine_desc("fb", time=5000.0))
    co = Coordinator(registry(c, f), verifier_defect={})
    run = with_fallback(co, Request(req(eps=1e-12, deadline=1e6), OP, inputs()), f.id)
    m = run.mech
    m.admit()
    rec = m.engine_step(StepPlan([CallPlan(c.id, OP, (LIT(f64_value(np.array(A_IN) * 10)), INPUT(1)))]))
    m.discard()
    m._best = replace(rec, kind="verified", verified=True, established_by="rule-5.1")   # bypassing the guard
    ok, why, _ = m.can_commit()
    assert not ok and "request op" in why
    with pytest.raises(ProtocolViolation, match="request op"):
        m.commit_met()


# ================================================================== C-F3 ==
def _transfer(nbytes):
    return Vec(0.0, energy.transfer(nbytes), 0.0)


def test_energy_guard_includes_the_boundary_transfer_term_and_rejects_before_spending(tmp_path):
    """Review C-F3, probe r5: an energy limit of 1.5x the only engine's
    model energy. The guards used the model only (1e-9 J) and the outcome
    added the transfer of the bytes crossing (1.09e-8 J): admitted, then
    reported over its limit. The transfer term (payload bytes from the op's
    sizes and the ports' etype widths) is now in F0, so the request is
    rejected before anything runs (eca.req 2.11)."""
    fb = plugin(tmp_path, engine_desc("fb", time=10.0, energy=1e-9))
    co = Coordinator(registry(fb), verifier_defect={})
    out = co.submit(Request(req(eps=1e-12, deadline=1e6, energy={"joules": 1.5e-9}), OP, inputs()))
    model = model_cost(fb.descriptor["operations"][0]["cost_model"], {"n": 4})
    # arith.add on n = 4 f64: two inputs and one output of 4 elements x 8 bytes
    assert Vec.of(out.stats["resources"]["F0"]) == model + _transfer(96)
    assert out.status == "rejected" and out.document["unmet"] == ["energy"]
    assert fb.instance.calls == []


@pytest.mark.parametrize("with_check", [False, True])
def test_energy_admitted_at_its_reserve_is_reported_within_the_limit(tmp_path, with_check):
    """Review C-F3: a limit exactly at what the guards charge (F0, or the
    candidate step + check + reserve) is met, and the reported energy_j is
    at most the limit and at most what the guards charged; the settle
    reason no longer blames measured evidence for a modelled term."""
    good = plugin(tmp_path, engine_desc("good", time=10.0, energy=1e-9))
    fb = plugin(tmp_path, engine_desc("fb", time=20.0, energy=2e-9))
    hs = [good, fb]
    kw = {}
    if with_check:
        v = plugin(tmp_path, verifier_desc("check", time=5.0), kind="verifier")
        hs.append(v)
        kw = dict(verifier_defect=DEFECT, delta_fault=CERT_FAULT)
    else:
        kw = dict(verifier_defect={})
    co = Coordinator(registry(*hs), **kw)
    extra = dict(reliability=1 - 1e-6, min_derivation="certified") if with_check else {}
    run = with_fallback(co, Request(req(eps=1e-12, deadline=1e6, **extra), OP, inputs()), fb.id)
    m = run.mech
    F0 = m.F0
    step_cost = m.step_cost(step(good.id))
    assert step_cost == model_cost(good.descriptor["operations"][0]["cost_model"], {"n": 4}) + _transfer(96)
    if with_check:
        cplan = CheckPlan(v.id, "exact-recompute")
        chk = model_cost(v.descriptor["checks"][0]["cost_model"], {"n": 4})
        # inputs (2 x 4 f64) to the verifier, the candidate to it and back (2 x 4 f64)
        assert m.check_cost(cplan, inputs()[0]) == chk + _transfer(128)
        limit = ((step_cost + m.check_cost(cplan, inputs()[0])) + F0).energy_j
    else:
        limit = (step_cost + F0).energy_j
    r = req(eps=1e-12, deadline=1e6, energy={"joules": limit}, **extra)
    run = with_fallback(co, Request(r, OP, inputs()), fb.id)
    m = run.mech
    m.admit()
    m.engine_step(step(good.id))
    m.check(cplan if with_check else SELF)
    m.commit_met()
    out = co.complete(run)
    e = out.document["evidence"]["energy_j"]
    assert out.status == "met", (out.document, out.stats["settled"])
    assert e["hi"] <= limit and e["hi"] <= m.S.energy_j
    assert out.stats["settled"] is None and out.stats["consistency"] == []
    terms = out.stats["energy_terms"]
    assert all(t["transfer_basis"] == "modelled payload" for t in terms)
    assert sum(t["transfer_model_bytes"] for t in terms) == (224 if with_check else 96)


# ================================================================== C-F4 ==
def test_fallback_certifier_without_delta_defect_is_never_called(tmp_path):
    """Review C-F4, probe r2: a fallback whose certification is a verifier
    of a lineage with no configured delta_defect. F0 included the check, the
    fallback called the verifier and then raised KeyError, stranding the
    request. It is now treated as no certifier: F excludes it, the verifier
    is never called, and the fallback commits its a-priori bound UNMET."""
    eng = plugin(tmp_path, engine_desc("fb", time=10.0))
    ver = plugin(tmp_path, verifier_desc("unconf", lineage="lineage-without-delta-defect"), kind="verifier")
    co = Coordinator(registry(eng, ver), verifier_defect={})
    r = req(eps=1e-12, deadline=1e5, min_derivation="certified", on_unmet="best_effort_with_bounds")
    run = with_fallback(co, Request(r, OP, inputs()), eng.id, cert=CheckPlan(ver.id, "exact-recompute"),
                        cert_needed=True)
    m = run.mech
    assert m.fallback_plan.cert is None
    assert m.F0 == m.step_cost(step(eng.id))
    assert any("delta_defect" in n for n in m.notes)
    m.admit()
    c = m.fallback()
    assert ver.instance.calls == 0
    assert not c.certified and not c.met and m.phase == "UNMET"
    out = co.complete(run)
    assert out.status == "unmet" and true_error_ok(out.result)
    assert any("delta_defect" in n for n in out.stats["notes"])


def test_fallback_certifier_lineage_removed_after_admission_is_not_called(tmp_path):
    """Review C-F4, second guard: fallback() checks the certifier's lineage
    again before calling it (defence in depth: `defect` is a plain dict)."""
    eng = plugin(tmp_path, engine_desc("fb", time=10.0))
    ver = plugin(tmp_path, verifier_desc("check"), kind="verifier")
    co = Coordinator(registry(eng, ver), verifier_defect=DEFECT, delta_fault=CERT_FAULT)
    r = req(eps=1e-12, deadline=1e5, reliability=1 - 1e-6, min_derivation="certified",
            on_unmet="best_effort_with_bounds")
    run = with_fallback(co, Request(r, OP, inputs()), eng.id, cert=CheckPlan(ver.id, "exact-recompute"),
                        cert_needed=True, compute=lambda seed: StepPlan(
                            [CallPlan(eng.id, OP, (INPUT(0), INPUT(1)))], as_op=OP))
    m = run.mech
    m.admit()
    del m.defect[VLINEAGE]
    c = m.fallback()
    assert ver.instance.calls == 0 and not c.certified and not c.met
    out = co.complete(run)
    assert out.status == "unmet"


# ================================================================== C-F5 ==
def test_fallback_engine_failure_commits_a_satisfying_best_as_met(tmp_path):
    """Review C-F5, probe r6: the policy takes the always-enabled fallback
    while best is committable, and the fallback's engine fails. best was
    committed with met = False, so the outcome said unmet ['accuracy'] while
    every predicate held (eca.req 3.2 consistency failures)."""
    good = plugin(tmp_path, engine_desc("good", time=10.0))
    bad_fb = plugin(tmp_path, engine_desc("fbfail", time=10.0), config={"behaviour": "fail"})
    ver = plugin(tmp_path, verifier_desc("check"), kind="verifier")
    co = Coordinator(registry(good, bad_fb, ver), verifier_defect=DEFECT, delta_fault=CERT_FAULT)
    r = req(eps=1e-12, deadline=1e6, reliability=1 - 1e-6, min_derivation="certified")
    run = with_fallback(co, Request(r, OP, inputs()), bad_fb.id)
    m = run.mech
    m.admit()
    m.engine_step(step(good.id))
    assert m.check(CheckPlan(ver.id, "exact-recompute")).kept and m.can_commit()[0]
    c = m.fallback()
    assert c.met and m.phase == "MET"
    out = co.complete(run)
    assert out.status == "met" and out.document["unmet"] == [] and out.stats["consistency"] == []
    assert true_error_ok(out.result)


class _StopsBeforeCommitting(DefaultPolicy):
    """Leaves RUN with a committable best (a broken or interrupted policy)."""

    def __init__(self, engine_id):
        super().__init__()
        self.engine_id = engine_id

    def run(self, mech, plan, ctx):
        self._chosen.pop(id(plan))
        mech.admit()
        mech.engine_step(step(self.engine_id))
        mech.check(SELF)


def test_complete_commits_a_committable_best_before_falling_back(tmp_path):
    """Review C-F5: Coordinator.complete() went straight to the fallback.
    It now commits best when commit_met is enabled (the fallback would spend
    the reserve and compute the same result again). The only engine is also
    the fallback, so a second call means the fallback ran."""
    good = plugin(tmp_path, engine_desc("good", time=10.0))
    co = Coordinator(registry(good), verifier_defect={}, policy=_StopsBeforeCommitting(good.id))
    out = co.submit(Request(req(eps=1e-12, deadline=1e6), OP, inputs()))
    assert out.status == "met" and out.stats["commit"]["via"] == "commit_met"
    assert len(good.instance.calls) == 1 and out.result.prov.producer == good.id
    assert out.stats["consistency"] == []


# ================================================================== C-F6 ==
def _narrow_says_independent(monkeypatch):
    """IND.derive as is, except that a model of producer-algorithm only is
    reported independent at derivation measured (as r7's synthetic
    correlation evidence made it)."""
    real = IND.derive

    def fake(producer, verifier, **kw):
        v = real(producer, verifier, **kw)
        if set(kw["fault_model"].effective()) <= {"producer-algorithm"}:
            return replace(v, independent=True, derivation="measured")
        return v
    monkeypatch.setattr(IND, "derive", fake)


def test_narrow_governance_model_never_sets_the_bare_independent_flag(tmp_path, monkeypatch):
    """Review C-F6, probe r7: a governance model narrowed to one class (with
    evidence for that class) made the bare draft.1 integrity.independent
    true for an in-process pair. The bare flag is now derived against the
    governance default widened by the configured model (never narrower);
    the configured model's verdict travels in stats only."""
    _narrow_says_independent(monkeypatch)
    eng = plugin(tmp_path, engine_desc("prod", time=10.0))
    ver = plugin(tmp_path, verifier_desc("chk"), kind="verifier")
    narrow = FaultModel(("producer-algorithm",), "governance")
    co = Coordinator(registry(eng, ver), verifier_defect=DEFECT, delta_fault=CERT_FAULT,
                     governance_fault_model=narrow)
    out = co.submit(Request(req(eps=1e-12, deadline=1e6, reliability=1 - 1e-6, min_derivation="measured"),
                            OP, inputs()))
    assert out.status == "met" and out.stats["commit"]["established_by"] == ver.id
    assert out.document["evidence"]["integrity"] == {"level": "verified", "independent": False}
    ind = out.stats["independence"]
    assert set(ind["governance"]["fault_model"]["required"]) >= set(IND.GOVERNANCE_DEFAULT.effective())
    assert ind["governance"]["independent"] is False
    assert ind["governance_configured"]["independent"] is True
    assert ind["governance_configured"]["fault_model"]["required"] == ["producer-algorithm"]


def test_narrow_governance_model_does_not_admit_a_bare_independence_requirement(tmp_path, monkeypatch):
    """Review C-F6: the admission analysis uses the same widened model, so a
    requirement integrity.independent = true is still found unsatisfiable
    (and rejected under on_unmet = reject) for an in-process pair."""
    _narrow_says_independent(monkeypatch)
    eng = plugin(tmp_path, engine_desc("prod", time=10.0))
    ver = plugin(tmp_path, verifier_desc("chk"), kind="verifier")
    narrow = FaultModel(("producer-algorithm",), "governance")
    co = Coordinator(registry(eng, ver), verifier_defect=DEFECT, delta_fault=CERT_FAULT,
                     governance_fault_model=narrow)
    r = req(eps=1e-12, deadline=1e6, reliability=1 - 1e-6, min_derivation="measured",
            integrity={"level": "verified", "independent": True})
    out = co.submit(Request(r, OP, inputs()))
    assert out.status == "rejected" and out.document["unmet"] == ["integrity"]
    assert eng.instance.calls == [] and ver.instance.calls == 0


def test_a_governance_model_wider_than_the_default_widens_the_bare_flag_model(tmp_path):
    """Review C-F6: a configured governance model is merged into the
    default, never replaces it (FaultModel.propose semantics)."""
    eng = plugin(tmp_path, engine_desc("prod", time=10.0))
    ver = plugin(tmp_path, verifier_desc("chk"), kind="verifier")
    wide = FaultModel(tuple(IND.GOVERNANCE_DEFAULT.effective()) + ("x-site-specific",), "governance")
    co = Coordinator(registry(eng, ver), verifier_defect=DEFECT, delta_fault=CERT_FAULT,
                     governance_fault_model=wide)
    out = co.submit(Request(req(eps=1e-12, deadline=1e6, reliability=1 - 1e-6, min_derivation="certified"),
                            OP, inputs()))
    assert out.status == "met"
    req_classes = out.stats["independence"]["governance"]["fault_model"]["required"]
    assert set(req_classes) == set(IND.GOVERNANCE_DEFAULT.effective()) | {"x-site-specific"}
    assert out.stats["independence"]["governance_configured"] is None      # same classes: not repeated


# ================================================================== C-F7 ==
def test_composite_independence_is_derived_for_every_engine_on_the_execution_path(tmp_path, monkeypatch):
    """Review C-F7, probe r4: a composite step's candidate was compared with
    the verifier for its `producer_call` engine only. An engine earlier on
    the candidate's execution path that shares a common cause with the
    verifier (forced here through IND.derive) now makes the verdict not
    independent, and every engine on the path is listed."""
    first = plugin(tmp_path, engine_desc("first", time=100.0))
    second = plugin(tmp_path, engine_desc("second", time=100.0))
    fb = plugin(tmp_path, engine_desc("fb", time=5000.0))
    ver = plugin(tmp_path, verifier_desc("check"), kind="verifier")
    real = IND.derive
    seen = []

    def fake(producer, verifier, **kw):
        v = real(producer, verifier, **kw)
        seen.append(producer.component_id)
        return replace(v, independent=producer.component_id != first.id, derivation="measured")
    monkeypatch.setattr(IND, "derive", fake)
    co = Coordinator(registry(first, second, fb, ver), verifier_defect=DEFECT, delta_fault=CERT_FAULT)
    r = req(eps=1e-12, deadline=1e6, reliability=1 - 1e-6, min_derivation="certified")
    run = with_fallback(co, Request(r, OP, inputs(), fault_model=FaultModel(("producer-algorithm",), "requester")),
                        fb.id)
    m = run.mech
    m.admit()
    zeros = f64_value(np.zeros(4))
    plan = StepPlan([CallPlan(first.id, OP, (INPUT(0), INPUT(1))),
                     CallPlan(second.id, OP, (OUT(0), LIT(zeros)), sizes={"n": 4})], as_op=OP, producer_call=1)
    rec = m.engine_step(plan)
    assert rec.producer == second.id
    assert m.check(CheckPlan(ver.id, "exact-recompute")).kept
    m.commit_met()
    seen.clear()
    out = co.complete(run)
    assert out.status == "met"
    rv = out.stats["independence"]["requester"]
    assert rv["independent"] is False
    assert set(rv["engines"]) == {first.id, second.id}
    assert rv["per_engine"][second.id]["independent"] is True
    assert rv["per_engine"][first.id]["independent"] is False
    assert first.id in seen and second.id in seen
    assert out.document["evidence"]["integrity"]["independent"] is False


# ================================================================ X-XF-5 ==
def test_composite_candidate_keeps_copy_safe_children_and_the_unchanged_repr_children(tmp_path):
    """Review X-XF-5: the composite candidate was rebuilt as a bare Value,
    dropping the engine output's VALUE-level NOTEs, its copy-safe unknown
    records (eca.xf Rule 5.3: kept) and the unknown children of REPR, which
    is forwarded unchanged (Rule 5.2: kept byte for byte). Not-copy-safe
    children of the changed records are dropped; the coordinator's
    provenance note is appended to the surviving PROV notes."""
    c = plugin(tmp_path, engine_desc("stage", time=100.0))
    f = plugin(tmp_path, engine_desc("fb", time=5000.0))
    co = Coordinator(registry(c, f), verifier_defect={})
    run = with_fallback(co, Request(req(eps=1e-3, deadline=1e6), OP, inputs()), f.id)
    m = run.mech
    cs = xf.Skipped(0x7B, 1, b"copy-safe")          # t & 3 == 3: safe-to-ignore, copy-safe
    ncs = xf.Skipped(0x79, 1, b"not-copy-safe")     # t & 3 == 1: safe-to-ignore, not copy-safe
    assert xf.is_copy_safe(cs.t) and not xf.is_copy_safe(ncs.t)
    orig = run.executor.call

    def call(*a, **k):
        rep, brec = orig(*a, **k)
        for v in rep.outputs:
            v.notes = ("engine value note",)
            v.prov = replace(v.prov, notes=("engine prov note",))
            v.extras = {"unknown": [cs, ncs], "repr.unknown": [ncs], "prov.unknown": [cs, ncs]}
        return rep, brec
    run.executor.call = call
    m.admit()
    zeros = f64_value(np.zeros(4))
    plan = StepPlan([CallPlan(c.id, OP, (INPUT(0), INPUT(1))),
                     CallPlan(c.id, OP, (OUT(0), LIT(zeros)), sizes={"n": 4})], as_op=OP)
    rec = m.engine_step(plan)
    v = rec.value
    assert v.bound.kind == "unknown" and v.prov.op == OP and v.prov.seed is None and v.prov.verified is None
    assert "engine value note" in v.notes
    assert v.prov.notes[0] == "engine prov note" and "composite step" in v.prov.notes[-1]
    assert tuple(v.extras["unknown"]) == (cs,)
    assert tuple(v.extras["repr.unknown"]) == (ncs,)          # REPR unchanged: forwarded as is
    assert tuple(v.extras["prov.unknown"]) == (cs,)
    assert v.digest() == m.calls[-1].outputs[0].digest()
