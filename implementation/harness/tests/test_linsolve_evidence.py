"""Corrupted-evidence campaign (sq0h.experiments.linsolve_evidence).

What these tests guard:
- the fault injectors: every injected corruption really changes the evidence
  it targets, and nothing else; the answer of a producer-state kind is
  computed from the corrupted state (common cause); an export kind leaves the
  answer bit for bit fault-free; the controls leave everything intact;
- design v1 still produces the outputs of records M-exp-framework-0081..0112
  (fingerprints taken with the module before the v2 redesign);
- design v2 has the properties the design review asked for
  (docs/reviews/evidence-campaign-design.md): pooling only kinds that reach
  what a route consumes (F3), claims each route can confirm (F2), a fault
  mixture that can deny verification of a good answer (F1), distinct
  correlation-evidence keys with ref-impl's fields (F6) and citations (F7),
  the stopping statement of a random n (F8), inverse-pipeline claims that
  hold on the control (F9), a reference margin that covers the reference's
  error (F10), the chosen-evidence worst cases (F4).
Detecting the planted corruptions measures the power of these tests for these
kinds only. Public dev instances (linsys-dev-v1) and synthetic matrices only.
"""
from __future__ import annotations

import hashlib
import json
import re
import warnings

import numpy as np
import pytest
from scipy.linalg import lu, lu_factor, lu_solve

from sq0h.experiments import linsolve_evidence as E
from sq0h.experiments import linsolve_mutation as MUT
from sq0h.workloads import linsys, sets

SEEDS = range(25)
V2_SPEC_SEED = 20261203  # experiments/linsolve-evidence-v2.json "seed"


def _bits(a) -> np.ndarray:
    return np.ascontiguousarray(np.asarray(a, dtype=np.float64)).view(np.uint64)


def same_bits(a, b) -> bool:
    return np.shape(a) == np.shape(b) and np.array_equal(_bits(a), _bits(b))


def _dev(n: int, cls: str, i: int = 0):
    for inst in sets.instances(sets.LINSYS_DEV_V1, n_filter=[n], cls_filter=[cls]):
        if inst.id.endswith(f"i={i}"):
            return inst
    raise LookupError(cls)


@pytest.fixture(scope="module")
def pair():
    a = _dev(8, "svd-geometric")
    b = _dev(8, "gaussian")
    return a, b


@pytest.fixture(scope="module")
def state8_v2():
    return E.setup({"n": 8, "design": "v2"}, None)


def _clean(A, b):
    F = lu_factor(A)
    R = lu_solve(F, np.eye(A.shape[0]))
    return F, R, lu_solve(F, b)


def _check(A, b, x, method, claim=None, **kw):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return E._checker(method)(A, b, x, method, claim=claim, fp_checked=True, **kw)


# ----------------------------------------------------------------------------
# Injectors
# ----------------------------------------------------------------------------

@pytest.mark.parametrize("kind", E.CONTROLS)
def test_controls_leave_evidence_intact(pair, kind):
    inst, _ = pair
    A, b = inst.A, inst.b
    F, R, x = _clean(A, b)
    for s in SEEDS:
        out = E.produce(A, b, kind, np.random.default_rng(s))
        assert same_bits(out["lu"][0], F[0]) and np.array_equal(out["lu"][1], F[1])
        assert same_bits(out["R"], R)
        assert same_bits(out["x"], R @ b if kind == "none-inv" else x)


@pytest.mark.parametrize("kind", E.LU_FAULTS)
def test_lu_fault_changes_factorization_and_answer_comes_from_it(pair, kind):
    inst, other = pair
    A, b = inst.A, inst.b
    F, _, _ = _clean(A, b)
    n = A.shape[0]
    for s in SEEDS:
        out = E.produce(A, b, kind, np.random.default_rng(s), other_A=other.A)
        lu_, piv = out["lu"]
        if kind == "lu-pivot-swap":
            assert same_bits(lu_, F[0])
            assert not np.array_equal(E.effective_permutation(piv), E.effective_permutation(F[1]))
        else:
            assert not same_bits(lu_, F[0]), (kind, s)
        # common cause: answer and R are computed from the corrupted factors
        with np.errstate(all="ignore"):
            assert same_bits(out["x"], lu_solve((lu_, piv), b, check_finite=False))
            assert same_bits(out["R"], lu_solve((lu_, piv), np.eye(n), check_finite=False))


@pytest.mark.parametrize("kind", E.R_FAULTS)
def test_R_fault_changes_R_keeps_factors_and_answer_comes_from_it(pair, kind):
    inst, _ = pair
    A, b = inst.A, inst.b
    F, R, _ = _clean(A, b)
    for s in SEEDS:
        out = E.produce(A, b, kind, np.random.default_rng(s))
        assert not same_bits(out["R"], R), (kind, s)
        assert same_bits(out["lu"][0], F[0]) and np.array_equal(out["lu"][1], F[1])
        with np.errstate(all="ignore"):
            assert same_bits(out["x"], out["R"] @ b)


@pytest.mark.parametrize("kind", E.EXPORT_FAULTS)
def test_export_fault_keeps_the_answer_and_changes_only_its_target(pair, kind):
    """Review F1: an export kind hands on a fault-free answer with corrupted evidence."""
    inst, _ = pair
    A, b = inst.A, inst.b
    F, R, x = _clean(A, b)
    for s in SEEDS:
        out = E.produce(A, b, kind, np.random.default_rng(s))
        assert same_bits(out["x"], x), (kind, s)
        if kind in E.EXPORT_LU_FAULTS:
            assert not same_bits(out["lu"][0], F[0]), (kind, s)
            assert same_bits(out["R"], R)
            if kind != "export-lu-other-matrix":
                assert np.array_equal(out["lu"][1], F[1])
        else:
            assert not same_bits(out["R"], R), (kind, s)
            assert same_bits(out["lu"][0], F[0]) and np.array_equal(out["lu"][1], F[1])
        if kind.endswith("scaled") or kind.endswith("scaled-U"):
            k = out["info"]["log2_scale"]
            assert 1 <= abs(k) <= E.SCALE_LOG2_MAX
            if kind == "export-R-scaled":
                assert same_bits(out["R"], np.ldexp(R, k))
            else:
                assert same_bits(out["lu"][0], E.scale_U(F[0], k))


def test_flip_bit_flips_one_bit_and_changes_the_value():
    rng = np.random.default_rng(1)
    for M in (rng.standard_normal((5, 4)), np.zeros((3, 3)), np.triu(rng.standard_normal((6, 6)))):
        for s in SEEDS:
            Y, info = E.flip_bit(M, np.random.default_rng(s), lu_parts=True)
            x = _bits(Y) ^ _bits(M)
            assert np.count_nonzero(x) == 1
            assert sum(bin(int(v)).count("1") for v in x.ravel()) == 1
            i, j = info["entry"]
            assert x[i, j] != 0 and info["part"] == ("L" if i > j else "U")
            assert not (Y[i, j] == M[i, j])          # value changed: +0 <-> -0 is redrawn
            assert same_bits(M, M)                    # input untouched (copy)


def test_effective_permutation_matches_lapack_pivots():
    A = np.random.default_rng(2).standard_normal((7, 7))
    lu_, piv = lu_factor(A)
    Lm = np.tril(lu_, -1) + np.eye(7)
    Um = np.triu(lu_)
    p = E.effective_permutation(piv)
    assert np.allclose(A[p], Lm @ Um)
    P, _, _ = lu(A)                       # A = P L U
    assert np.allclose(P.T @ A, A[p])


@pytest.mark.parametrize("piv", [[1, 1], [0, 1], [3, 3, 3, 3], [2, 2, 2], [0, 1, 2, 3, 4], [4, 3, 4, 3, 4]])
def test_swap_pivots_always_changes_the_permutation(piv):
    piv = np.array(piv)
    for s in SEEDS:
        q, info = E.swap_pivots(piv, np.random.default_rng(s))
        assert not np.array_equal(E.effective_permutation(q), E.effective_permutation(piv)), (piv, q, info)
        assert np.all((0 <= q) & (q < len(piv)))


def test_swap_pivots_on_real_factorizations(pair):
    for inst in pair:
        _, piv = lu_factor(inst.A)
        for s in SEEDS:
            q, info = E.swap_pivots(piv, np.random.default_rng(s))
            assert not info["fallback"] or len(set(piv.tolist())) == 1
            assert not np.array_equal(E.effective_permutation(q), E.effective_permutation(piv))


def test_scale_U_scales_upper_exactly_and_leaves_L():
    lu_, _ = lu_factor(np.random.default_rng(3).standard_normal((6, 6)))
    for k in (-64, -1, 1, 37, 64):
        Y = E.scale_U(lu_, k)
        il = np.tril_indices(6, -1)
        iu = np.triu_indices(6)
        assert same_bits(Y[il], lu_[il])
        assert same_bits(Y[iu], np.ldexp(lu_[iu], k))
        assert not same_bits(Y, lu_)
    with pytest.raises(ValueError):
        E.scale_U(lu_, 0)


def test_perturb_has_the_stated_relative_norm():
    M = np.random.default_rng(4).standard_normal((8, 8))
    for d in (1e-2, 1e-6, 1e-10):
        Y = E.perturb(M, d, np.random.default_rng(5))
        rel = np.linalg.norm(Y - M, np.inf) / np.linalg.norm(M, np.inf)
        assert abs(rel / d - 1) < 1e-4
        assert not same_bits(Y, M)


def test_other_matrix_must_differ(pair):
    inst, other = pair
    with pytest.raises(ValueError):
        E.produce(inst.A, inst.b, "lu-other-matrix", np.random.default_rng(0), other_A=inst.A)
    with pytest.raises(ValueError):
        E.produce(inst.A, inst.b, "lu-other-matrix", np.random.default_rng(0))
    with pytest.raises(ValueError):
        E.produce(inst.A, inst.b, "no-such-fault", np.random.default_rng(0))


def test_corrupted_factors_reach_the_verifier_only_through_the_evidence(pair):
    """The mechanism the campaign measures: a U scaled by 2^60 shrinks the
    producer-factor condition estimate by 2^60, so the reused-evidence route's
    bound falls below the true error while the self-factoring route's does not."""
    inst, _ = pair
    A, b = inst.A, inst.b
    F = lu_factor(A)
    bad = (E.scale_U(F[0], 60), F[1])
    x = lu_solve(bad, b)
    err = float(np.max(np.abs(x - np.linalg.solve(A, b))))
    for m in (E.M_CE, E.M_CE2):
        reuse = _check(A, b, x, m, lu=bad)
        own = _check(A, b, x, m)
        assert reuse.eps < err <= own.eps, m


# ----------------------------------------------------------------------------
# v2 design properties (review evidence-campaign-design)
# ----------------------------------------------------------------------------

def test_pooled_kinds_reach_what_each_route_consumes(state8_v2):
    """Review F3 (per route; the review's test 2 checks ce-producerLU against a
    single global kind map). A kind is pooled into a producer-evidence route's
    entries iff it changes what that route consumes, and for the ce routes every
    pooled kind changes the bound relative to the self route in some draw;
    lu-pivot-swap leaves it bitwise equal in every draw (review F2)."""
    cases = state8_v2["cases"]
    for route, (method, ev) in E.ROUTES_V2.items():
        if ev is None:
            continue
        pooled = set(E.pooled_kinds(route, "v2"))
        for kind in E.STATE_FAULTS + E.EXPORT_FAULTS:
            changed, bound_differs = 0, 0
            for s in SEEDS:
                ci = s % len(cases)
                case = cases[ci]
                A, b = case["inst"].A, case["inst"].b
                prod = E.produce(A, b, kind, np.random.default_rng(s), other_A=cases[(ci + 1) % len(cases)]["inst"].A)
                got = prod["lu"][0] if ev == "lu" else prod["R"]
                ref = case["lu_clean"][0] if ev == "lu" else case["R_clean"]
                changed += not same_bits(got, ref)
                if ev == "lu" and np.all(np.isfinite(prod["x"])):
                    _, _, claims = E.claims_for(case, 8)
                    a = _check(A, b, prod["x"], method, claims["forward"], lu=prod["lu"])
                    o = _check(A, b, prod["x"], method, claims["forward"])
                    bound_differs += E._bound(a) != E._bound(o)
            if kind in pooled:
                assert changed == len(SEEDS), (route, kind, changed)
                if ev == "lu":
                    assert bound_differs > 0, (route, kind)
            else:
                assert changed == 0, (route, kind, changed)
                if ev == "lu":
                    assert bound_differs == 0, (route, kind)   # includes lu-pivot-swap: bitwise-equal bounds


def test_claims_each_route_can_confirm(state8_v2):
    """Review F2 / its test 1: on fault-free answers the ce pair of the dot2
    family and the ai routes pass some true a priori claims; the binary64 ce
    routes pass none, which is why their pass-on-bad is not used as evidence."""
    passed = {E.M_CE: 0, E.M_CE2: 0, E.M_AI: 0}
    for case in state8_v2["cases"]:
        A, b = case["inst"].A, case["inst"].b
        eps, _, claims = E.claims_for(case, 8)
        assert MUT.truth_forward(case["err_ctrl"]["lu"], eps, case["ref_unc"]) == "good"
        for m in passed:
            passed[m] += _check(A, b, case["x_clean"], m, claims["forward"]).verdict == "pass"
    assert passed[E.M_CE2] > 0 and passed[E.M_AI] > 0, passed
    assert passed[E.M_CE] == 0, ("the binary64 ce route now passes true claims: revisit the v2 design note "
                                 "(module docstring, 'Claims each route can confirm')", passed)


def test_inverse_pipeline_claims_hold_on_the_controls(state8_v2):
    """Review F9 / (h): with its own claim model the inverse pipeline's fault-free
    answer meets both claims on every instance; v1's LU claims do not."""
    s = E.summarize_point(E.new_state(state8_v2["cases"], 8, design="v2"), with_census=False)
    assert s["control_claim_false"] == {"lu": {"forward": 0, "backward": 0}, "inv": {"forward": 0, "backward": 0}}
    v1 = E.new_state(state8_v2["cases"], 8, design="v1")
    assert sum(t["inv"]["backward"] != "good" for t in v1["control_truth"]) > 0


def test_v2_fault_mixture_denies_verification_of_good_answers(state8_v2):
    """Review F1 / its test 4: export-time kinds make the evidence routes refuse
    or fail good answers their self partners verify."""
    st = E.new_state(state8_v2["cases"], 8, design="v2")
    names = set()
    for r in range(480):
        out = E.measure(st, r, np.random.default_rng(np.random.SeedSequence(V2_SPEC_SEED, spawn_key=(0, r))))
        names |= set(out)
    s = E.summarize_point(st, with_census=False)
    ai = s["per_route"]["ai-producerR"]["counts"]
    assert ai["DENIED"] > 0 and ai["inapplicable_good"] > 0
    assert s["per_route"]["ce2-producerLU"]["counts"]["DENIED"] > 0
    # selectivity with fault-free evidence (review F2): dot2 ce passes some true claims, binary64 ce none
    assert s["per_route"]["ce2-producerLU"]["rates"]["pass_on_good_given_ev_unchanged"][0] > 0
    assert s["per_route"]["ce-producerLU"]["rates"]["pass_on_good_given_ev_unchanged"][0] == 0
    assert s["per_route"]["ce-self"]["counts"].get("pass_on_good", 0) == 0
    # denial happens only where the consumed evidence changed
    for route in ("ai-producerR", "ce2-producerLU", "ce-producerLU"):
        c = s["per_route"][route]["counts"]
        assert c.get("DENIED", 0) == c.get("ec_DENIED", 0), route
    # every pass-on-bad output has its pass-on-good companion; denial only for evidence routes
    for nm in names:
        p = E.parse_output(nm, "v2")
        assert p is not None, nm
        if p[0] == "pass_on_bad" and p[2] is None:
            assert f"pass_on_good_{p[1]}" in names
        if p[0] == "denied":
            assert p[1] in E.PARTNER


def test_correlation_evidence_keys_fields_pooling_and_citations(pair):
    """Review F6, F3, F7, F5: one entry per ref-impl key, ref-impl's fields, the
    pooled trials, no producer-algorithm label, records = summary then the route's."""
    cases = [E.make_case(i) for i in pair]
    fields = {"producer_id", "verifier_id", "fault_class", "trials", "misses", "miss_upper", "confidence",
              "records", "conditions"}   # ref-impl CorrelationEvidence @ 19915b4
    for design in E.DESIGNS:
        st = E.new_state(cases, 8, design=design)
        outputs = []
        for r in range(60):
            out = E.measure(st, r, np.random.default_rng(np.random.SeedSequence(9, spawn_key=(r,))))
            outputs += [k for k in out if k not in outputs]
        s = E.summarize_point(st, with_census=False)
        ev = s["correlation_evidence"]
        keys = [(e["producer_id"], e["verifier_id"], e["fault_class"]) for e in ev]
        assert len(keys) == len(set(keys)) == 2 * len(E.ROUTES_BY_DESIGN[design])
        for e in ev:
            assert set(e) == fields
            c = e["conditions"]
            assert {"producer_version", "verifier_version", "hardware", "fault_distribution", "workloads"} <= set(c)
            assert e["verifier_id"] == f"{c['verifier_id_base']}/{c['route']}"
            assert e["fault_class"] in (E.TRANSIENT, E.STATE_CORRUPTION)
            kinds = E.pooled_kinds(c["route"], design, e["fault_class"])
            key = "ec_bad" if E.ROUTES_BY_DESIGN[design][c["route"]][1] else "bad"
            assert e["trials"] == sum(s["tally"].get(f"{c['route']}/{k}", {}).get(key, 0) for k in kinds)
            assert 0 <= e["misses"] <= e["trials"] and 0.0 <= e["miss_upper"] <= 1.0
        assert "producer-algorithm" not in json.dumps(s)
        ids = {nm: f"M-x-{i:04d}" for i, nm in enumerate(outputs)}
        E.cite_records(s, ids, "M-x-summary")
        for e in ev:
            route = e["conditions"]["route"]
            assert e["records"][0] == "M-x-summary"
            assert e["records"][1:] == [ids[nm] for nm in outputs if E.parse_output(nm, design)[1] == route]
            assert len(e["records"]) > 1


def test_records_state_the_stopping_rule_of_a_random_n():
    """Review F8 / (g)."""
    pat = re.compile(r"^n = .+ among 7 fixed trials; interval conditional on n$")
    for design in E.DESIGNS:
        for route in E.ROUTES_BY_DESIGN[design]:
            for metric in E.METRICS_BY_DESIGN[design]:
                for cond in (None, "lu", "R"):
                    name = f"{metric}_{route}" + (f"__given_{cond}_changed" if cond else "")
                    d = E.describe({"n": 8, "design": design}, name, {"reps": 7})
                    if d is None:
                        continue
                    stop = d["detail"]["stopping"]
                    if design == "v1" and metric == "inapplicable":
                        assert stop.startswith("n fixed in advance")
                    else:
                        assert pat.match(stop), (name, stop)
                    assert stop in d["notes"]
                    assert d["estimand"] == "proportion" and d["unit"] == "fraction"
    assert E.describe({"n": 8}, "t_solve", {}) is None
    assert E.describe({"n": 8, "design": "v2"}, "denied_ce-self", {}) is None
    assert E.describe({"n": 8, "design": "v2"}, "pass_on_bad_ai-producerR__given_lu_changed", {}) is None


def test_census_chosen_evidence_worst_case(state8_v2):
    """Review F4 / (d): a producer that chooses its factors makes the ce routes
    pass a wrong answer (x = 0) on every instance; a chosen R = 0 denies every
    good answer the self route verifies."""
    st = E.new_state(state8_v2["cases"][:4], 8, design="v2")
    cen = E.census(st)
    for r in ("ce-producerLU", "ce2-producerLU"):
        c = cen["chosen_factor_pass_on_bad"][r]
        assert c["passed"] == c["bad"] == c["instances"] == 4
        assert set(cen["scaled_U_state"][r]) == {str(k) for k in E.K_GRID}
    d = cen["chosen_R_denial"]["ai-producerR"]
    assert d["denied"] == d["self_passes"] > 0 and d["unknown"] == d["instances"]


def test_reference_margin_covers_the_reference_error():
    """Review F10 / its test 5, with the margin the campaigns use
    (MUT.reference_margin): it covers |x_ref(40 digits) - x_ref(90 digits)| on
    the instance where 4 x rel_correction was 17x too small, and on the most
    ill-conditioned n=8 dev instances; it is never narrower than the old one."""
    import mpmath
    review = [i for i in sets.instances(sets.LINSYS_DEV_V1, n_filter=[8], cls_filter=["svd-one-small"])
              if i.id.endswith("kappa=1e+12/i=0")]
    assert len(review) == 1
    worst = sorted(sets.instances(sets.LINSYS_DEV_V1, n_filter=[8]),
                   key=lambda i: -float(np.linalg.cond(i.A, np.inf)))[:4]
    for inst in review + [i for i in worst if i.id != review[0].id]:
        x40, info = linsys.reference_solution(inst.A, inst.b)
        assert info["converged"]
        xnorm = float(max(abs(v) for v in x40))
        kappa = float(np.linalg.cond(inst.A, np.inf))
        margin = MUT.reference_margin(info, xnorm, kappa, 8)
        assert margin >= 4 * info["rel_correction"] * xnorm
        x90, info90 = linsys.reference_solution(inst.A, inst.b, dps=90, tol_digits=70, max_iter=120)
        assert info90["converged"]
        mpmath.mp.dps = 90
        actual = float(max(abs(a - c) for a, c in zip(x40, x90)))
        assert actual <= margin, (inst.id, actual, margin)


def test_reps_needed_matches_the_binomial():
    from scipy.stats import binom
    for p, k in ((0.102, 299), (0.0335, 299), (0.6, 50)):
        N = E.reps_needed(p, k, 0.99)
        assert binom.sf(k - 1, N, p) >= 0.99 > binom.sf(k - 1, N - 1, p)
    # review F11: at p = 0.102, 3500 reps give P(>= 299) = 0.99959, not >= 0.9999
    assert abs(binom.sf(298, 3500, 0.102) - 0.99959) < 5e-6


# ----------------------------------------------------------------------------
# v1 reproducibility and the runner interface
# ----------------------------------------------------------------------------

@pytest.mark.parametrize("n, reps, idx, digest", [(8, 400, 0, "05d1d033c2a21a35"), (32, 120, 1, "bf9cea569f374b51")])
def test_v1_outputs_are_unchanged(n, reps, idx, digest):
    """v1 stays available and reproduces: the output samples of the v1 spec's
    first repetitions (runner seeds) hash as with the module before the v2
    redesign (fingerprints taken 2026-12-02 from the module at 4f5797a)."""
    st = E.setup({"n": n}, None)
    assert st["design"] == "v1"
    samples = {}
    for r in range(reps):
        rng = np.random.default_rng(np.random.SeedSequence(20261202, spawn_key=(idx, r)))
        for k, v in E.measure(st, r, rng).items():
            samples.setdefault(k, []).extend(int(x) for x in v)
    assert hashlib.sha256(json.dumps(samples).encode()).hexdigest()[:16] == digest


@pytest.mark.parametrize("design", E.DESIGNS)
def test_measure_and_summary_shape(pair, design):
    cases = [E.make_case(i) for i in pair]
    assert all(c is not None for c in cases)
    st = E.new_state(cases, 8, design=design)
    names = set()
    for r in range(40):
        out = E.measure(st, r, np.random.default_rng(np.random.SeedSequence(9, spawn_key=(r,))))
        for k, v in out.items():
            assert v and set(v) <= {0, 1}
            names.add(k)
    for nm in names:
        assert E.parse_output(nm, design) is not None, nm
    s = E.summarize_point(st, with_census=False)
    json.dumps(s)
    assert s["design"] == design
    assert sum(c["trials"] for k, c in s["tally"].items() if k.startswith("rg-none/")) == 40
    for c in s["tally"].values():
        assert c["trials"] == (c.get("good", 0) + c.get("bad", 0) + c.get("bad_unattributed", 0)
                               + c.get("truth_ambiguous", 0))
        assert c.get("ec_bad", 0) <= c.get("bad", 0)
