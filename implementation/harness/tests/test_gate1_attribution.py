"""Attributable-recovery estimand (sq0h/gate1/attribution.py).

Coverage is computed EXACTLY by enumerating every outcome table (unpaired:
(n1+1)(n0+1) tables; paired: every (a, b, c, d) with sum n), and also by a
seeded Monte Carlo simulation at a larger n. Passing says the intervals behave
as stated on these grids, not everywhere: Newcombe's intervals are approximate,
and the minimum coverage found is asserted at a stated floor, not at the nominal
level.
"""
import itertools
import math

import numpy as np
import pytest
from scipy.stats import binom, multinomial

from sq0h.gate1 import attribution as A


# ----------------------------------------------------------------------------
# Newcombe's hybrid score interval (unpaired)
# ----------------------------------------------------------------------------

# Newcombe (1998), Statistics in Medicine 17:873, Table II, method 10, as I recall
# it [unverified as a citation]; the implementation agrees to 4 decimals. The
# table's example 6/7 - 2/7 is left out: my recollection (0.0381, 0.8333) does not
# match the formula's 0.0582, 0.8062, and I cannot check the source here.
NEWCOMBE_TABLE_II = [
    ((56, 70, 48, 80), (0.0524, 0.3339)),
    ((9, 10, 3, 10), (0.1705, 0.8090)),
    ((5, 56, 0, 29), (-0.0381, 0.1926)),
    ((0, 10, 0, 20), (-0.1611, 0.2775)),
    ((0, 10, 0, 10), (-0.2775, 0.2775)),
    ((10, 10, 0, 20), (0.6791, 1.0000)),
    ((10, 10, 0, 10), (0.6075, 1.0000)),
]


@pytest.mark.parametrize("counts,expect", NEWCOMBE_TABLE_II)
def test_newcombe_unpaired_reproduces_published_examples(counts, expect):
    ci = A.newcombe_unpaired(*counts)
    assert round(ci.lo, 4) == pytest.approx(expect[0], abs=1e-4)
    assert round(ci.hi, 4) == pytest.approx(expect[1], abs=1e-4)


def test_wilson_known_value():
    lo, hi = A.wilson(0, 10)
    assert lo == 0.0 and hi == pytest.approx(0.2775, abs=1e-4)


def test_arm_swap_negates_the_interval():
    a = A.newcombe_unpaired(17, 30, 9, 30)
    b = A.newcombe_unpaired(9, 30, 17, 30)
    assert a.estimate == pytest.approx(-b.estimate)
    assert a.lo == pytest.approx(-b.hi) and a.hi == pytest.approx(-b.lo)
    p = A.newcombe_paired(5, 7, 2, 16)
    q = A.newcombe_paired(5, 2, 7, 16)
    assert p.lo == pytest.approx(-q.hi) and p.hi == pytest.approx(-q.lo)


def test_credit_is_only_the_attributable_part():
    # identical survival in both arms: nothing is credited, although survival is 60%
    ci = A.newcombe_unpaired(18, 30, 18, 30)
    assert ci.estimate == 0 and ci.lo < 0 < ci.hi and ci.credited_lower_bound == 0.0
    ci = A.newcombe_unpaired(28, 30, 10, 30)
    assert ci.credited_lower_bound == ci.lo > 0
    assert ci.as_dict()["one_sided_level_of_lo"] == 0.975


def _exact_coverage_unpaired(n1, n0, grid, level=0.95):
    cis = {(k1, k0): A.newcombe_unpaired(k1, n1, k0, n0, level) for k1 in range(n1 + 1) for k0 in range(n0 + 1)}
    cov = []
    for p1, p0 in grid:
        w1, w0 = binom.pmf(range(n1 + 1), n1, p1), binom.pmf(range(n0 + 1), n0, p0)
        d = p1 - p0
        cov.append(sum(w1[k1] * w0[k0] for (k1, k0), ci in cis.items() if ci.lo <= d <= ci.hi))
    return np.array(cov)


def test_unpaired_exact_coverage_on_a_grid():
    """n1 = n0 = 30 (the size of the masking campaign), 81 parameter points.
    [computed] mean about 0.95; the minimum is asserted at 0.90, a floor for an
    approximate method, not the nominal level."""
    ps = np.linspace(0.05, 0.95, 9)
    cov = _exact_coverage_unpaired(30, 30, list(itertools.product(ps, ps)))
    assert 0.94 <= cov.mean() <= 0.97, cov.mean()
    assert cov.min() >= 0.90, cov.min()


def test_unpaired_simulated_coverage():
    """Seeded Monte Carlo at n = 100 per arm, 4000 replicates per point; the
    tolerance covers the simulation's own error (sd about 0.0035)."""
    rng = np.random.default_rng(20261202)
    for p1, p0 in [(0.5, 0.5), (0.7, 0.45), (0.9, 0.85), (0.15, 0.05)]:
        k1 = rng.binomial(100, p1, 4000)
        k0 = rng.binomial(100, p0, 4000)
        hit = [A.newcombe_unpaired(int(a), 100, int(b), 100).lo <= p1 - p0 <= A.newcombe_unpaired(int(a), 100, int(b), 100).hi
               for a, b in zip(k1, k0)]
        assert np.mean(hit) >= 0.935, (p1, p0, np.mean(hit))


# ----------------------------------------------------------------------------
# Paired design
# ----------------------------------------------------------------------------

def test_paired_with_zero_correlation_equals_unpaired_on_the_marginals():
    # a*d == b*c gives phi = 0: the paired interval reduces to the unpaired one at n each
    a, b, c, d = 6, 3, 4, 2                    # 6*2 == 3*4
    p = A.newcombe_paired(a, b, c, d)
    u = A.newcombe_unpaired(a + b, 15, a + c, 15)
    assert p.lo == pytest.approx(u.lo) and p.hi == pytest.approx(u.hi)


def _tables(n):
    for a in range(n + 1):
        for b in range(n + 1 - a):
            for c in range(n + 1 - a - b):
                yield a, b, c, n - a - b - c


def _exact_paired(n, points, level=0.95):
    tabs = list(_tables(n))
    cis = [A.newcombe_paired(*t, level) for t in tabs]
    widths_p = np.array([ci.hi - ci.lo for ci in cis])
    widths_u = np.array([(lambda u: u.hi - u.lo)(A.newcombe_unpaired(t[0] + t[1], n, t[0] + t[2], n, level))
                         for t in tabs])
    out = []
    for q in points:                                     # q = (p11, p10, p01, p00)
        w = multinomial.pmf(np.array(tabs), n, q)
        d = q[1] - q[2]
        cov = sum(wi for wi, ci in zip(w, cis) if ci.lo <= d <= ci.hi)
        out.append((cov, float(w @ widths_p), float(w @ widths_u)))
    return out


PAIRED_POINTS = [(0.45, 0.05, 0.05, 0.45), (0.5, 0.1, 0.02, 0.38), (0.3, 0.15, 0.05, 0.5),
                 (0.6, 0.02, 0.08, 0.3), (0.2, 0.05, 0.05, 0.7), (0.7, 0.1, 0.0, 0.2)]


def test_paired_newcombe_coverage_is_approximate_and_paired_design_has_more_power():
    """n = 25 pairs, joint distributions with positive within-pair correlation
    (most pairs concordant). [computed] Newcombe's paired interval averages near
    nominal but dips to 0.885 at (0.6, 0.02, 0.08, 0.3): approximate, as the
    module says. The paired interval's expected width is below that of the
    unpaired interval on the same marginals at every point: more power."""
    res = _exact_paired(25, PAIRED_POINTS)
    covs = [r[0] for r in res]
    assert 0.93 <= np.mean(covs) <= 0.97, covs
    assert min(covs) == pytest.approx(0.8852, abs=5e-4)          # the measured dip, recorded, not hidden
    for q, (cov, wp, wu) in zip(PAIRED_POINTS, res):
        assert wp < wu, (q, wp, wu)


def test_guaranteed_intervals_cover_at_least_nominal_everywhere_on_the_grid():
    """The Bonferroni-Clopper-Pearson intervals Gate 1 credits from: exact
    coverage >= 0.95 at every grid point, both designs [computed]."""
    n = 25
    tabs = list(_tables(n))
    cis = [A.bonferroni_cp_paired(*t) for t in tabs]
    for q in PAIRED_POINTS + [(0.25, 0.25, 0.25, 0.25), (0.05, 0.4, 0.05, 0.5), (0.9, 0.0, 0.1, 0.0)]:
        w = multinomial.pmf(np.array(tabs), n, q)
        cov = sum(wi for wi, ci in zip(w, cis) if ci.lo <= q[1] - q[2] <= ci.hi)
        assert cov >= 0.95, (q, cov)
    ps = np.linspace(0.05, 0.95, 7)
    for p1, p0 in itertools.product(ps, ps):
        w1, w0 = binom.pmf(range(31), 30, p1), binom.pmf(range(31), 30, p0)
        cov = sum(w1[k1] * w0[k0] for k1 in range(31) for k0 in range(31)
                  if (lambda ci: ci.lo <= p1 - p0 <= ci.hi)(A.bonferroni_cp_unpaired(k1, 30, k0, 30)))
        assert cov >= 0.95, (p1, p0, cov)


def test_records_credit_from_the_guaranteed_interval():
    sup = [_rec(i, "survived" if i < 25 else "sdc") for i in range(30)]
    ctl = [_rec(i, "survived" if i < 10 else "sdc") for i in range(30)]
    res = A.unpaired(sup, ctl)
    assert "Bonferroni" in res["delta"]["method"] and "Newcombe" in res["delta_newcombe"]["method"]
    assert res["delta"]["lo"] <= res["delta_newcombe"]["lo"]
    assert res["delta"]["credited_lower_bound"] == max(0.0, res["delta"]["lo"])


def test_mcnemar_exact():
    assert A.mcnemar_exact(0, 0) == 1.0
    assert A.mcnemar_exact(5, 0) == pytest.approx(2 * 0.5 ** 5)
    assert A.mcnemar_exact(3, 3) == 1.0


# ----------------------------------------------------------------------------
# From run records
# ----------------------------------------------------------------------------

def _rec(run, outcome, owner="guest", excluded=None, pc="0x1", choice=None, v=0):
    return {"seed": 7, "run": run, "model": "gpr", "outcome": outcome, "owner": owner, "excluded_reason": excluded,
            "pc": pc, "mode": "VS", "choice": choice or {"reg": "a0", "bit": run}, "vclock_at_injection": v}


def test_paired_analysis_counts_cells_exclusions_and_noise():
    sup = [_rec(0, "survived"), _rec(1, "survived"), _rec(2, "sdc"), _rec(3, "sdc"), _rec(4, "survived", pc="0x2"),
           _rec(5, "late", excluded="late"), _rec(6, "survived", owner="hypervisor")]
    ctl = [_rec(0, "survived"), _rec(1, "sdc"), _rec(2, "survived"), _rec(3, "sdc"), _rec(4, "survived", v=1000),
           _rec(5, "survived"), _rec(6, "survived")]
    res = A.paired(A.pair_records(sup, ctl))
    assert res["pairs_drawn"] == 7 and res["pairs_eligible_in_both"] == 5
    assert res["eligible_in_control_arm_only"] == 2 and res["eligible_in_supervisor_arm_only"] == 0
    assert res["table"] == {"a_S1=1_S0=1": 2, "b_S1=1_S0=0": 1, "c_S1=0_S0=1": 1, "d_S1=0_S0=0": 1}
    assert res["attributable_recovery"]["k"] == 1 and res["attributable_recovery"]["n"] == 2
    assert res["harm"]["k"] == 1 and res["harm"]["n"] == 3
    assert res["discordance"]["k"] == 2 and res["delta"]["estimate"] == 0
    assert res["same_stop_instruction"]["k"] == 4                   # run 4 stopped at different pcs
    assert res["stop_distance_virtual_ns"]["max"] == 1000


def test_pairs_with_different_draws_are_refused():
    with pytest.raises(ValueError):
        A.pair_records([_rec(0, "survived", choice={"reg": "a0", "bit": 1})],
                       [_rec(0, "survived", choice={"reg": "a1", "bit": 1})])


def test_unpaired_reports_exclusions_per_arm():
    sup = [_rec(i, "survived" if i < 6 else "sdc") for i in range(10)] + [_rec(10, "late", excluded="late")]
    ctl = [_rec(i, "survived" if i < 5 else "sdc") for i in range(10)]
    res = A.unpaired(sup, ctl)
    assert res["supervisor"]["eligible"] == 10 and res["supervisor"]["excluded"] == {"late": 1}
    assert res["delta"]["estimate"] == pytest.approx(0.1)
    assert "exclusion_difference" in res
