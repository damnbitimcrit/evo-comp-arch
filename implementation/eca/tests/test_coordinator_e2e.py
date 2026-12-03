"""The coordinator end to end with the REAL plug-ins from the registry
(eca/emulators/*, exp-framework's vendored linear-solve verifier, the
stand-in verifier), found by their descriptors, never by name.

A test whose plug-in is not loadable yet is skipped with the reason
(digital64 and the stand-ins are written concurrently by another agent).

I4 / I5 (the committed bound is honest; the requirement truly holds) are
checked against exact rational references (fractions), which only tests can
do: the runtime has no reference.

Prototype limits: emulated engines, Python times, the energy PROXY; the cost
models are generous claimed upper bounds, so deadlines here are seconds.
"""
import json
from fractions import Fraction

import numpy as np
import pytest

from eca.core.compose import element_abs
from eca.core.value import f64_value, Repr, Value, Bound, Prov
from eca.coordinator import Coordinator, Request, replay, FaultModel
from eca.coordinator.policy import is_standin, STANDINS_DIR
from eca.engines.loader import discover, find_manifests, load_manifest

REQ = {"contract": "eca.req", "version": {"major": 1, "label": "draft.1"}}
SECOND = 10 ** 9


@pytest.fixture(scope="module")
def registry():
    return discover()


def engines_accepting(reg, op, etype, families=None):
    out = []
    for h in reg.engines_for(op):
        e = next(x for x in h.descriptor["operations"] if x["op"] == op)
        if all(etype in p["reprs"] for p in e["inputs"]) and \
                (families is None or e["error_model"]["family"] in families):
            out.append(h)
    return out


def exact_matvec(A, x):
    return [sum(Fraction(float(a)) * Fraction(float(b)) for a, b in zip(row, x)) for row in A]


def honest(value, ref) -> bool:
    """I4: |v_i - ref_i| <= element magnitude of the committed bound."""
    mags = element_abs(value.bound, value).reshape(-1)
    y = value.denote().reshape(-1)
    return all(abs(Fraction(float(y[i])) - ref[i]) <= Fraction(float(mags[i])) for i in range(len(ref)))


def f32_value(x):
    a = np.ascontiguousarray(np.asarray(x, dtype=np.float32))
    return Value(Repr("f32", a.shape), a, Bound.exact(), Prov("program-input"))


# ================================================================ matvec ==
def test_matvec_f64_met_by_an_ieee_engine_and_replayed(registry):
    """linalg.matvec on binary64 inputs, abs 1e-10. Catches: a committed
    value that is wrong or whose bound is dishonest (exact reference), a
    replay that is not bit for bit, and run-to-run nondeterminism (two runs
    commit the same bits: seeds come from the request, decisions from
    values)."""
    cands = engines_accepting(registry, "linalg.matvec", "f64", ("ieee-rn",))
    if not cands:
        pytest.skip("no ieee-rn linalg.matvec engine accepting f64 is loadable yet (digital64 in progress)")
    rng = np.random.default_rng(11)
    A, x = rng.standard_normal((30, 30)), rng.standard_normal(30)
    r = dict(REQ, accuracy={"mode": "abs", "eps": 1e-10}, on_unmet="reject", deadline={"ns": 10 * SECOND})
    # Only the ieee-rn engines this test is about: with the analog engine's
    # matvec family 'unknown' (friction F-A1) the analog engine is a candidate
    # too, and its non-replayable output in the decision path rightly lowers
    # determinism to 'replayable' (pinned by the next test).
    from eca.engines.loader import Registry as _Reg
    sub = _Reg()
    for h in cands:
        sub.register(h)
    registry = sub
    co = Coordinator(registry, verifier_defect={})
    out = co.submit(Request(r, "linalg.matvec", [f64_value(A), f64_value(x)]))
    assert out.status == "met", out.document["unmet"]
    assert out.result.prov.producer in {h.id for h in cands}
    ref = exact_matvec(A, x)
    assert honest(out.result, ref)
    assert max(abs(Fraction(float(v)) - q) for v, q in zip(out.result.data, ref)) <= Fraction(1e-10)
    assert out.document["evidence"]["integrity"]["level"] == "lineage"
    assert out.stats["consistency"] == []
    v = replay(json.loads(out.replay_log.dumps()), registry)
    assert v.digest() == out.result.digest() and np.array_equal(v.data, out.result.data)
    again = co.submit(Request(r, "linalg.matvec", [f64_value(A), f64_value(x)]))
    assert again.result.digest() == out.result.digest()
    assert out.document["evidence"]["determinism"]["level"] in ("run-to-run", "portable")


def test_log_required_engine_in_the_decision_path_makes_determinism_replayable(registry):
    """When a candidate from a log-required engine (analog) is examined, the
    committed result depends on a non-replayable output (it decided which
    candidate won), so run-to-run determinism cannot be claimed even if an
    ieee engine produced the committed value. Catches: determinism computed
    only from the committed value's producer."""
    analog = [h for h in registry.engines_for("linalg.matvec")
              if any(e["op"] == "linalg.matvec" and e["replay"] == "log-required" for e in h.descriptor["operations"])]
    if not analog:
        pytest.skip("no log-required matvec engine loaded")
    rng = np.random.default_rng(12)
    A, x = rng.standard_normal((30, 30)), rng.standard_normal(30)
    r = dict(REQ, accuracy={"mode": "abs", "eps": 1e-10}, on_unmet="reject", deadline={"ns": 10 * SECOND})
    out = Coordinator(registry, verifier_defect={}).submit(Request(r, "linalg.matvec", [f64_value(A), f64_value(x)]))
    examined = {b["component"] for b in out.stats["boundaries"] if b["kind"] == "engine"}
    if not examined & {h.id for h in analog}:
        pytest.skip("the policy did not examine the analog candidate in this configuration")
    assert out.status == "met"
    assert out.document["evidence"]["determinism"]["level"] == "replayable"
    # The analog descriptor's family is 'unknown' (friction F-A1), so the
    # planner could not predict that its outputs carry prob.abs bounds: each
    # such candidate is recorded as a delta-prediction violation and D is
    # raised after the fact. Soundness rests on the commit guard: the
    # committed delta never exceeds A (friction F-A11).
    assert out.stats["delta_prediction_violations"], "unpredicted probabilistic candidates must be recorded"
    assert all(not v["predicted_prob"] for v in out.stats["delta_prediction_violations"])
    d = out.stats["delta"]
    assert d["commit"] <= d["A"]


def test_matvec_f32_met_by_an_engine_accepting_f32(registry):
    """binary32 inputs: served by whichever engine accepts f32 (lowfloat
    fp32, or digital64), chosen from descriptors and costs."""
    cands = engines_accepting(registry, "linalg.matvec", "f32")
    assert cands, "lowfloat fp32 should accept f32 matvec inputs"
    rng = np.random.default_rng(12)
    A, x = rng.standard_normal((20, 20)), rng.standard_normal(20)
    Av, xv = f32_value(A), f32_value(x)
    r = dict(REQ, accuracy={"mode": "abs", "eps": 1e-3}, on_unmet="reject", deadline={"ns": 10 * SECOND})
    out = Coordinator(registry, verifier_defect={}).submit(Request(r, "linalg.matvec", [Av, xv]))
    assert out.status == "met"
    assert out.result.prov.producer in {h.id for h in cands}
    assert honest(out.result, exact_matvec(Av.denote(), xv.denote()))
    assert out.stats["consistency"] == []


def test_deadline_that_cannot_fit_the_fallback_is_rejected_with_nothing_spent(registry):
    """Catches: admission that starts work it cannot finish by a hard
    deadline (reserve first), or spends anything before rejecting (I6)."""
    rng = np.random.default_rng(13)
    A, x = rng.standard_normal((30, 30)), rng.standard_normal(30)
    r = dict(REQ, accuracy={"mode": "abs", "eps": 1e-10}, on_unmet="best_effort_with_bounds",
             deadline={"ns": 1000, "kind": "hard"})
    out = Coordinator(registry, verifier_defect={}).submit(Request(r, "linalg.matvec", [f64_value(A), f64_value(x)]))
    assert out.status == "rejected" and out.document["unmet"] == ["deadline"]
    assert "result" not in out.document and out.result is None
    assert out.stats["boundaries"] == [] and out.stats["handshakes"] == []
    assert all(v == 0.0 for v in out.stats["resources"]["S"].values())
    assert [t["t"] for t in out.trace] == ["reject"]
    assert out.stats["consistency"] == []


# ================================================================= solve ==
def _solve_case(n=20, seed=3):
    rng = np.random.default_rng(seed)
    return rng.standard_normal((n, n)) + n * np.eye(n), rng.standard_normal(n)


def test_solve_certified_by_exp_framework_verifier(registry, tmp_path):
    """linalg.solve, backward abs 1e-3: no engine's own bound can meet it
    (error model `unknown`), so a candidate is certified by exp-framework's
    residual verifier, registered through its own descriptor, with
    delta_defect given explicitly as a test configuration. Catches: a
    commit without a check, a backward bound that does not cover the true
    backward error (exact Rigal-Gaches reference), integrity.independent
    set from the differing lineage strings, and a replay that is not bit
    for bit."""
    pytest.importorskip("scipy")
    from eca.verifiers.external import register_expfw_linsolve
    reg = discover()
    vh = register_expfw_linsolve(reg, str(tmp_path / "expfw"))
    defect = {vh.lineage: {"delta": 1e-9, "justification":
                           "TEST CONFIGURATION, not evidence: exp-framework's mutation campaign is the proposed "
                           "justification and has not been reviewed for this value"}}
    A, b = _solve_case()
    r = dict(REQ, accuracy={"mode": "abs", "sense": "backward", "eps": 1e-3}, reliability=1 - 1e-6,
             on_unmet="reject", deadline={"ns": 60 * SECOND})
    co = Coordinator(reg, verifier_defect=defect)
    out = co.submit(Request(r, "linalg.solve", [f64_value(A), f64_value(b)], assume=("nonsingular",)))
    assert out.status == "met", (out.document["unmet"], out.stats["notes"])
    ev = out.document["evidence"]
    assert ev["integrity"] == {"level": "verified", "independent": False}
    assert out.result.prov.verified[0] == vh.id
    assert out.stats["commit"]["established_by"] == vh.id
    bd = out.result.bound
    assert bd.sense == "backward" and bd.derivation == "certified"
    assert bd.kind == "prob.abs" and bd.delta == 1e-9           # delta_defect carried (C-SELECT rule 3)
    # exact backward error of the committed x (Rigal-Gaches, inf-norm)
    x = [Fraction(float(t)) for t in out.result.denote()]
    Af = [[Fraction(float(t)) for t in row] for row in A]
    bf = [Fraction(float(t)) for t in b]
    rr = [bf[i] - sum(Af[i][j] * x[j] for j in range(len(x))) for i in range(len(x))]
    nA = max(sum(abs(t) for t in row) for row in Af)
    eta = max(abs(t) for t in rr) / (nA * max(abs(t) for t in x) + max(abs(t) for t in bf))
    assert Fraction(float(bd.eps[0])) >= eta * nA and Fraction(float(bd.eps[1])) >= eta * max(abs(t) for t in bf)
    assert max(float(bd.eps[0]), float(bd.eps[1])) <= 1e-3
    ind = out.stats["independence"]
    assert ind["governance"]["independent"] is False and ind["governance"]["reasons"]
    assert out.stats["consistency"] == []
    v = replay(out.replay_log, reg)
    assert v.digest() == out.result.digest() and np.array_equal(v.data, out.result.data)


def test_solve_without_verifier_defect_cannot_be_certified(registry, tmp_path):
    """The same request with no delta_defect for the verifier's lineage: the
    verifier is never called (D-formal-31), so no bound reaches the
    requirement: best effort commits the fallback's honest bound as unmet."""
    pytest.importorskip("scipy")
    from eca.verifiers.external import register_expfw_linsolve
    reg = discover()
    vh = register_expfw_linsolve(reg, str(tmp_path / "expfw"))
    A, b = _solve_case()
    r = dict(REQ, accuracy={"mode": "abs", "sense": "backward", "eps": 1e-3}, reliability=1 - 1e-6,
             on_unmet="best_effort_with_bounds", deadline={"ns": 60 * SECOND})
    out = Coordinator(reg, verifier_defect={}).submit(
        Request(r, "linalg.solve", [f64_value(A), f64_value(b)], assume=("nonsingular",)))
    assert out.status == "unmet" and "accuracy" in out.document["unmet"]
    assert not any(x["kind"] == "verifier" for x in out.stats["boundaries"])
    assert out.stats["consistency"] == []


# ============================================================ stand-ins ==
def _standin_available():
    for p in find_manifests([STANDINS_DIR]):
        try:
            h = load_manifest(p)
        except Exception:
            continue
        if h.kind == "verifier" and any(c["op"] == "linalg.matvec" for c in h.descriptor["checks"]):
            return h
    return None


def test_standin_verifier_only_when_asked(registry):
    """min_derivation certified on f32 matvec: the engines' bounds are
    claimed (Rule 5.1), so only a verifier can certify. The STAND-IN is used
    only with use_standins=True; its lineage is the engines' own, so the
    governance verdict is not independent. delta_fault certified and
    delta_defect are TEST CONFIGURATION."""
    h = _standin_available()
    if h is None:
        pytest.skip("no stand-in verifier for linalg.matvec is loadable yet (standins/ in progress)")
    rng = np.random.default_rng(14)
    A, x = rng.standard_normal((16, 16)), rng.standard_normal(16)
    Av, xv = f32_value(A), f32_value(x)
    r = dict(REQ, accuracy={"mode": "abs", "eps": 1e-3}, reliability=1 - 1e-6, on_unmet="best_effort_with_bounds",
             deadline={"ns": 30 * SECOND}, acceptable_uncertainty={"min_derivation": "certified"})
    defect = {h.lineage: {"delta": 1e-9, "justification": "TEST CONFIGURATION: stand-in verifier, no evidence"}}
    fault = {"hi": 0.0, "derivation": "certified"}
    off = Coordinator(registry, verifier_defect=defect, delta_fault=fault).submit(
        Request(r, "linalg.matvec", [Av, xv]))
    assert off.status == "unmet" and not any(x["kind"] == "verifier" for x in off.stats["boundaries"])
    on = Coordinator(registry, verifier_defect=defect, delta_fault=fault, use_standins=True).submit(
        Request(r, "linalg.matvec", [Av, xv]))
    assert on.status == "met", (on.document["unmet"], on.stats["notes"])
    assert on.document["evidence"]["integrity"] == {"level": "verified", "independent": False}
    assert honest(on.result, exact_matvec(Av.denote(), xv.denote()))
    assert on.stats["consistency"] == []
