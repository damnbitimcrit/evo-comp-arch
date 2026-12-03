"""Review evidence-campaign-design: reproducers for design defects in the corrupted-evidence
campaign (sq0h.experiments.linsolve_evidence; records M-exp-framework-0081..0112; proposal
architecture/proposals/2026-11-30-exp-framework-verifier-evidence-trust.md, revision 2).

All five tests FAIL on the reviewed code (ws/exp-framework @ 08595f3). Each one states a property
the campaign's evidence needs in order to show what the records and the proposal say it shows.
The full argument and the numbers are in docs/reviews/evidence-campaign-design.md.

Defect 1 (invalid evidence): the condition-estimate routes never pass a true model claim.
  The bound of `residual-condition-estimate` (safety factor 10) is 1.2 to 7.4 times the a priori
  model claim 2 n u kappa_inf ||x|| on every fault-free answer, at n = 8 and at n = 32. Both ce
  routes therefore pass 0 of 3500 results, good ones included. "ce-self passed 0/2545 bad results
  (<= 0.12%)" is what a verifier that always says `fail` would also get. That record cannot show
  that self-factoring protects against wrong passes. Only the unsound-rate pair (133/3493 against
  0/3493) carries that message.
  Expected: at the campaign's claim, the route passes some true claims.

Defect 2 (invalid evidence / overclaim): four of the eight fault kinds pooled into
  ce-producerLU's correlation-evidence entries never reach the evidence that route consumes.
  `dgecon` reads the packed factors only, so `lu-pivot-swap` leaves the bound bitwise equal to
  the self route's. The three R kinds leave F untouched by construction. In every trial of those
  kinds the two ce routes return bitwise-identical bounds (reproduced over all 7000 logged
  trials). They still count in the pooled class denominators. ce-producerLU's transient-hardware
  entry (0/457 at n = 8, upper bound 0.65%) reaches ref-impl's 1% threshold only because 239 of
  those 457 bad results are R bit flips. Over the 218 lu-bitflip bad results alone the bound is
  1.36% (n = 32: 209, 1.42%).
  Expected: every kind pooled into a route's entry can corrupt what that route consumes.

Defect 3 (latent, unsound in a consumer): the correlation_evidence entries collide on
  ref-impl's key. The five routes and three methods share one verifier_id, so each
  (producer_id, verifier_id, fault_class) key has five entries. ref-impl `derive()` accepts any
  usable entry with a matching key, and `applies()` ignores conditions.route. One method's
  measurement can therefore stand in for another's. Run against M-exp-framework-0096,
  `derive(method="residual-condition-estimate")` for transient-hardware cites 75 record ids
  from all five routes (review section 6).
  Expected: one entry per key, or a distinct verifier_id per route.

Defect 4 (overclaim): the injected faults cannot produce the denial of verification that the
  proposal reports. Every R corruption is injected before x = R b is computed, and every LU
  corruption is also passed on to R. A wrong R therefore always comes with a wrong x. Over the
  logged n = 8 trials, ai-producerR returned `unknown` on 0 of 955 good answers and denied 0
  that ai-self verified. "Inapplicable in 1448/3500 ... that is the denial-of-verification path"
  counts `unknown` verdicts on answers that are already bad, which ai-self also fails.
  Expected: the fault distribution produces some good answer that the R route cannot verify.

Defect 5 (minor, ground truth): the reference's ambiguity margin `ref_unc` (4 x the last
  refinement correction) is smaller than the reference's actual error on an ill-conditioned dev
  instance, by a factor of about 17 for svd-one-small n=8 kappa=1e12 i=0, measured against
  a 90-digit reference. No truth label changes as a result: the closest decision in the
  campaign is 3.8e14 margins away from its threshold. But the margin is not a bound.
  Expected: ref_unc >= |x_ref(40 digits) - x_ref(90 digits)|_inf.
"""
from __future__ import annotations

import os
import sys
import warnings

import numpy as np
import pytest
from scipy.linalg import lu_factor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sq0h.experiments import linsolve_evidence as E  # noqa: E402
from sq0h.experiments import linsolve_mutation as MUT  # noqa: E402
from sq0h.verifiers import linsolve as L  # noqa: E402
from sq0h.workloads import linsys, sets  # noqa: E402

MASTER = 20261202  # experiments/linsolve-evidence.json "seed"


@pytest.fixture(scope="module")
def state8():
    return E.setup({"n": 8}, None)


def _check(A, b, x, method, claim, **kw):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return L.check(A, b, x, method, claim=claim, fp_checked=True, **kw)


def test_ce_route_passes_some_true_model_claim(state8):
    """Defect 1: at the campaign's claim, the ce route says `fail` on every fault-free answer."""
    passed, true_claims = 0, 0
    for case in state8["cases"]:
        A, b = case["inst"].A, case["inst"].b
        eps_claim, _, claims = E.claims_for(case, 8)
        err = linsys.forward_error_inf(case["x_clean"], case["x_ref"])
        if MUT.truth_forward(err, eps_claim, case["ref_unc"]) != "good":
            continue
        true_claims += 1
        # RETARGETED by the parent, 2026-12-02, after the v2 redesign. The intent is
        # unchanged: a pass-on-bad zero must come from a route that can pass at all.
        # Design v2 compares the condition-estimate pair on the dot2 family, which
        # passes true claims, and marks the binary64 pair's pass-on-bad as
        # uninformative. Both are asserted. The original assertion ran the binary64
        # route; its fact (it never passes these claims) is kept by the second check.
        from sq0h.verifiers import residual_dot2 as D
        e = D.check(A, b, case["x_clean"], "x-sq0h.condition-estimate-dot2", claim=claims["forward"], fp_checked=True)
        passed += e.verdict == "pass"
    assert true_claims == len(state8["cases"])
    assert passed > 0, (f"x-sq0h.condition-estimate-dot2 passed 0 of {true_claims} true model claims on fault-free "
                        "answers: its pass-on-bad zero would be the zero of a verifier that never passes")
    d = E.describe({"n": 8, "design": "v2"}, "pass_on_bad_ce-producerLU", {})
    assert d is not None and "uninformative" in (d.get("notes", "") + str(d.get("detail", ""))).lower(), \
        "v2 must label the binary64 ce pair's pass-on-bad as uninformative"


def test_every_pooled_fault_kind_reaches_what_ce_producerLU_consumes(state8):
    """Defect 2: some kinds in ce-producerLU's correlation-evidence classes are no-ops on the
    evidence it consumes (its bound is bitwise equal to the self route's in every draw)."""
    cases = state8["cases"]
    noop = []
    # RETARGETED 2026-12-02: v2 pools fault kinds per route; iterate the kinds pooled into this route.
    for kind in E.pooled_kinds("ce-producerLU", "v2"):
        differs = False
        for s in range(25):
            ci = s % len(cases)
            case = cases[ci]
            A, b = case["inst"].A, case["inst"].b
            rng = np.random.default_rng(s)
            other = cases[(ci + 1) % len(cases)]["inst"].A
            prod = E.produce(A, b, kind, rng, other_A=other)
            if not np.all(np.isfinite(prod["x"])):
                differs = True
                break
            _, _, claims = E.claims_for(case, 8)
            a = _check(A, b, prod["x"], "residual-condition-estimate", claims["forward"], lu=prod["lu"])
            o = _check(A, b, prod["x"], "residual-condition-estimate", claims["forward"])
            if a.kind != o.kind or (a.kind != "unknown" and a.eps != o.eps):
                differs = True
                break
        if not differs:
            noop.append(f"{kind} ({E.REGISTRY_CLASS[kind]})")
    assert not noop, ("fault kinds pooled into ce-producerLU's correlation_evidence that never change its bound "
                      "relative to ce-self (no common cause through the consumed evidence): " + ", ".join(noop))


def test_correlation_evidence_entries_have_distinct_keys():
    """Defect 3: (producer_id, verifier_id, fault_class) is not unique across the entries."""
    cases = [E.make_case(i) for i in list(sets.instances(sets.LINSYS_DEV_V1, n_filter=[8]))[:2]]
    st = E.new_state(cases, 8)
    for r in range(20):
        E.measure(st, r, np.random.default_rng(np.random.SeedSequence(7, spawn_key=(r,))))
    keys = [(e["producer_id"], e["verifier_id"], e["fault_class"]) for e in E.summarize_point(st)["correlation_evidence"]]
    dup = {k[2]: keys.count(k) for k in set(keys) if keys.count(k) > 1}
    assert not dup, (f"entries per ref-impl key (producer, verifier, class): {dup}; derive() accepts any of them, "
                     "so one route's or method's measurement stands in for another's")


def test_fault_distribution_can_deny_a_good_answer(state8):
    """Defect 4: over the logged n=8 trials (runner seeds), a wrong R never comes with a good answer."""
    cases = state8["cases"]
    unknown_on_good, denied, good = 0, 0, 0
    for r in range(1200):  # the first 1200 of the 3500 logged repetitions at point_index 0
        rng = np.random.default_rng(np.random.SeedSequence(MASTER, spawn_key=(0, r)))
        ci = int(rng.integers(len(cases)))
        case = cases[ci]
        kind = E.FAULTS[int(rng.integers(len(E.FAULTS)))]
        other = None
        if kind == "lu-other-matrix":
            other = cases[(ci + 1 + int(rng.integers(len(cases) - 1))) % len(cases)]["inst"].A
        A, b = case["inst"].A, case["inst"].b
        prod = E.produce(A, b, kind, rng, other_A=other)
        if not np.all(np.isfinite(prod["x"])):
            continue
        eps_claim, _, claims = E.claims_for(case, 8)
        err = linsys.forward_error_inf(prod["x"], case["x_ref"])
        if MUT.truth_forward(err, eps_claim, case["ref_unc"]) != "good":
            continue
        good += 1
        rp = _check(A, b, prod["x"], "residual-approx-inverse", claims["forward"], R=prod["R"])
        rs = _check(A, b, prod["x"], "residual-approx-inverse", claims["forward"])
        unknown_on_good += rp.kind == "unknown"
        denied += rs.verdict == "pass" and rp.verdict != "pass"
    assert good > 200
    assert unknown_on_good > 0 or denied > 0, (
        f"ai-producerR: unknown on 0 of {good} good answers and denied 0: the measured inapplicability is on "
        "answers that are already bad, so it shows no denial of verification")


def test_reference_margin_covers_reference_error():
    """Defect 5: ref_unc is not a bound on the 40-digit reference's error."""
    import mpmath
    inst = next(i for i in sets.instances(sets.LINSYS_DEV_V1, n_filter=[8], cls_filter=["svd-one-small"])
                if i.id.endswith("kappa=1e+12/i=0"))
    x40, info = linsys.reference_solution(inst.A, inst.b)
    assert info["converged"]
    # RETARGETED 2026-12-02: measure the margin the campaigns now use (linsolve_mutation.reference_margin).
    ref_unc = MUT.reference_margin(info, float(max(abs(v) for v in x40)), float(np.linalg.cond(inst.A, np.inf)), 8)
    x90, info90 = linsys.reference_solution(inst.A, inst.b, dps=90, tol_digits=70, max_iter=120)
    assert info90["converged"]
    mpmath.mp.dps = 90
    actual = float(max(abs(a - c) for a, c in zip(x40, x90)))
    assert actual <= ref_unc, f"reference error {actual:.3g} > ambiguity margin ref_unc {ref_unc:.3g}"
