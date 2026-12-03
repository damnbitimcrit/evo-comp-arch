"""Tests of the statistical primitives and of the theorems of eca.spec.adaptive 1.0.0-draft.1 (revised
2026-12-02) that can be checked exactly (rational arithmetic, exact measure or exact dynamic programming).

Run:  python3 -m pytest -q architecture/spec/adaptive
"""
from __future__ import annotations

import math
import random
from fractions import Fraction as F
from itertools import product

import numpy as np
import pytest

import adaptive_lib as L


# --------------------------------------------------------------------------- special functions


def simpson(f, a, b, n=20000):
    h = (b - a) / n
    s = f(a) + f(b)
    for i in range(1, n):
        s += (4 if i % 2 else 2) * f(a + i * h)
    return s * h / 3


@pytest.mark.parametrize("a,b,x", [(2.0, 3.0, 0.3), (5.0, 1.5, 0.8), (10.0, 10.0, 0.45), (3.0, 7.0, 0.05)])
def test_adaptive_betainc_against_quadrature(a, b, x):
    lb = L.log_beta(a, b)
    dens = lambda t: math.exp((a - 1) * math.log(t) + (b - 1) * math.log1p(-t) - lb) if 0 < t < 1 else 0.0
    assert abs(L.betainc(a, b, x) - simpson(dens, 1e-12, x)) < 1e-7


@pytest.mark.parametrize("nu,t", [(4, 2.7764451051977925), (19, 1.0), (3, -0.5), (30, 2.0)])
def test_adaptive_t_cdf_against_quadrature(nu, t):
    c = math.lgamma((nu + 1) / 2) - math.lgamma(nu / 2) - 0.5 * math.log(nu * math.pi)
    dens = lambda u: math.exp(c - (nu + 1) / 2 * math.log1p(u * u / nu))
    # P(T <= t) = 1/2 + integral_0^t density (symmetry)
    val = 0.5 + (simpson(dens, 0.0, t) if t >= 0 else -simpson(dens, t, 0.0))
    assert abs(L.t_cdf(t, nu) - val) < 1e-9


def test_adaptive_quantiles_round_trip():
    for q in (0.9, 0.975, 0.995, 0.999375):
        assert abs(L.norm_cdf(L.norm_ppf(q)) - q) < 1e-12
        for nu in (2, 4, 19, 79):
            assert abs(L.t_cdf(L.t_ppf(q, nu), nu) - q) < 1e-12


def test_adaptive_chi2_closed_form():
    for x in (0.3, 1.0, 3.0, 9.0, 25.0):
        assert abs(L.chi2_cdf(x, 4) - (1 - math.exp(-x / 2) * (1 + x / 2))) < 1e-13
        assert abs(L.chi2_cdf(x, 2) - (1 - math.exp(-x / 2))) < 1e-13


# --------------------------------------------------------------------------- binomial and Clopper-Pearson


@pytest.mark.parametrize("n,k,p", [(10, 0, F(1, 10)), (50, 3, F(1, 20)), (299, 0, F(1, 100)),
                                   (459, 15, F(1, 20)), (200, 100, F(1, 2))])
def test_adaptive_binom_cdf_exact(n, k, p):
    assert abs(L.binom_cdf(k, n, float(p)) - float(L.binom_cdf_exact(k, n, p))) < 1e-12


def _pmf_exact(n, p):
    return [float(L.binom_cdf_exact(k, n, p) - L.binom_cdf_exact(k - 1, n, p)) for k in range(n + 1)]


@pytest.mark.parametrize("n", [10, 30, 59])
def test_adaptive_clopper_pearson_exact_coverage(n):
    """One-sided and two-sided CP bounds cover p with probability >= the nominal level, for every p on a grid."""
    alpha = 0.05
    ups = [L.cp_upper(x, n, alpha) for x in range(n + 1)]
    los = [L.cp_lower(x, n, alpha) for x in range(n + 1)]
    two = [L.cp_interval(x, n, 0.95) for x in range(n + 1)]
    for j in range(1, 200):
        p = F(j, 200)
        pmf = _pmf_exact(n, p)
        cov_up = sum(w for x, w in enumerate(pmf) if float(p) <= ups[x])
        cov_lo = sum(w for x, w in enumerate(pmf) if float(p) >= los[x])
        cov_two = sum(w for x, w in enumerate(pmf) if two[x][0] <= float(p) <= two[x][1])
        assert cov_up >= 1 - alpha - 1e-12
        assert cov_lo >= 1 - alpha - 1e-12
        assert cov_two >= 0.95 - 1e-12


def test_adaptive_zero_failure_n_exact():
    for pm, a in [(F(1, 100), F(1, 20)), (F(1, 100), F(1, 100)), (F(1, 1000), F(1, 20)), (F(1, 20), F(1, 20)),
                  (F(1, 10), F(1, 10))]:
        n = L.zero_failure_n(pm, a)
        assert (1 - pm) ** n <= a < (1 - pm) ** (n - 1)


def test_adaptive_f_failure_n_minimal_and_valid():
    for f in range(0, 4):
        for pm, a in [(F(1, 100), F(1, 100)), (F(1, 20), F(1, 20)), (F(1, 10), F(1, 10))]:
            n = L.f_failure_n(f, pm, a)
            assert L.binom_cdf_exact(f, n, pm) <= a < L.binom_cdf_exact(f, n - 1, pm)
            # the plan's false-pass probability is maximal at the boundary: monotone in p (stochastic order)
            assert L.binom_cdf_exact(f, n, pm * F(11, 10)) <= L.binom_cdf_exact(f, n, pm)


# --------------------------------------------------------------------------- Theorem 2.12 (SEQ-Z) and 2.11 (CS)


@pytest.mark.parametrize("p0", [0.001, 0.01, 0.05, 0.1])
def test_adaptive_seqz_one_step_supermartingale(p0):
    """E[factor | past] <= 1 for every component when the conditional failure probability is >= p0 (MET side),
    and <= p0 (UNMET side): the proof of Theorem 2.12, checked on a grid."""
    met = L.OneSidedMixture(p0, "below")
    un = L.OneSidedMixture(p0, "above")
    assert np.allclose(met.one_step_factors(p0), 1.0) and np.allclose(un.one_step_factors(p0), 1.0)
    for r in np.linspace(1.0, 1.0 / p0, 50):
        q = min(1.0, p0 * r)
        assert np.all(met.one_step_factors(q) <= 1.0 + 1e-15)
    for r in np.linspace(0.0, 1.0, 50):
        assert np.all(un.one_step_factors(p0 * r) <= 1.0 + 1e-15)


@pytest.mark.parametrize("p0,alpha,ncap", [(0.01, 0.05, 6000), (0.05, 0.05, 2000), (0.1, 0.1, 1000),
                                           (0.01, 0.01, 6000)])
def test_adaptive_seqz_ville_exact(p0, alpha, ncap):
    met = L.OneSidedMixture(p0, "below")
    a, _ = L.thresholds(met, None, alpha, ncap)
    assert L.first_crossing_prob(a, p0, ncap) <= alpha
    assert L.first_crossing_prob(a, 1.5 * p0, ncap) <= alpha      # a larger constant rate
    # a drifting rate p_t >= p0 that depends on time and on the history S_{t-1} (exact DP over (n, S))
    for rule in (lambda n, s: p0 * (1.0 + (n % 7) / 3.0),
                 lambda n, s: p0 if (n + s) % 3 == 0 else min(1.0, 2.5 * p0),
                 lambda n, s: p0 if s <= n * p0 else min(1.0, 4.0 * p0)):
        assert _crossing_prob_history_dependent(a, rule, ncap) <= alpha


def _crossing_prob_history_dependent(a, rule, ncap):
    """P(exists n <= ncap : S_n <= a[n]) when run n fails with probability rule(n, S_{n-1})."""
    P = np.zeros(ncap + 2)
    P[0] = 1.0
    killed = 0.0
    for n in range(1, ncap + 1):
        s = np.arange(0, n)
        pv = np.array([rule(n, int(k)) for k in s]) if n <= 50 else np.fromiter(
            (rule(n, int(k)) for k in s), dtype=float, count=n)
        new = np.zeros(ncap + 2)
        new[0:n] += P[0:n] * (1.0 - pv)
        new[1:n + 1] += P[0:n] * pv
        P = new
        an = int(a[n])
        if an >= 0:
            killed += float(P[0:an + 1].sum())
            P[0:an + 1] = 0.0
    return killed


@pytest.mark.parametrize("a,b", [(1.0, 1.0), (0.5, 50.0), (2.0, 3.0)])
def test_adaptive_beta_binomial_is_a_martingale(a, b):
    """E[M_{n+1}(p0) | S_n] = M_n(p0) under Bernoulli(p0): the mixture of likelihood ratios is a martingale."""
    cs = L.BetaBinomialCS(a, b, 0.05)
    for p0 in (0.02, 0.3):
        for n in (0, 1, 5, 40):
            for s in range(0, n + 1, max(1, n // 4)):
                lhs = p0 * math.exp(cs.log_m(n + 1, s + 1, p0)) + (1 - p0) * math.exp(cs.log_m(n + 1, s, p0))
                assert math.isclose(lhs, math.exp(cs.log_m(n, s, p0)), rel_tol=1e-10)


@pytest.mark.parametrize("p0,alpha,ncap", [(0.01, 0.05, 4000), (0.1, 0.05, 2000), (0.5, 0.1, 1500)])
def test_adaptive_beta_binomial_cs_time_uniform_exact(p0, alpha, ncap):
    """P(exists n <= ncap : p0 not in C_n) <= alpha, by exact DP over (n, S) (Theorem 2.11 with Ville)."""
    cs = L.BetaBinomialCS(0.5, 0.5 / 0.01, alpha)
    c = math.log(1 / alpha)
    P = np.zeros(ncap + 2)
    P[0] = 1.0
    killed = 0.0
    for n in range(1, ncap + 1):
        P[1:n + 1] = P[1:n + 1] * (1 - p0) + P[0:n] * p0
        P[0] *= 1 - p0
        lo = max(0, int(n * p0 - 12 * math.sqrt(n * p0 * (1 - p0) + 1) - 20))
        hi = min(n, int(n * p0 + 12 * math.sqrt(n * p0 * (1 - p0) + 1) + 20))
        for s in range(lo, hi + 1):
            if P[s] > 0 and cs.log_m(n, s, p0) >= c:
                killed += P[s]
                P[s] = 0.0
    assert killed <= alpha


def test_adaptive_cs_interval_contains_phat_and_is_wider_than_cp():
    cs = L.BetaBinomialCS(1.0, 1.0, 0.05)
    for n, s in [(10, 0), (100, 7), (299, 0), (1000, 500)]:
        lo, hi = cs.interval(n, s)
        assert lo <= s / n <= hi
        cp_lo, cp_hi = L.cp_interval(s, n, 0.95)
        assert hi >= cp_hi - 1e-12 and lo <= cp_lo + 1e-12


# --------------------------------------------------------------------------- Theorem 2.3 (adaptive union bound)


def _random_procedure(rng: random.Random, depth: int, deltas, dependent=False):
    """A random adaptive procedure: at each node, a predictable delta for the next attempt, and a
    continue/stop decision that may depend on every earlier failure indicator (worst-case information).
    With dependent=True the attempt's conditional failure probability given the history is some q <= delta
    chosen per node, so failures depend on the history (conditional validity without independence).
    Returned as a dict from observed history (tuple of bools) to (delta, q, continue?)."""
    policy = {}

    def build(hist):
        if len(hist) >= depth:
            policy[hist] = (None, None, False)
            return
        d = rng.choice(deltas)
        q = d * F(rng.randint(0, 4), 4) if dependent else d
        cont = rng.random() < 0.8 or len(hist) == 0
        policy[hist] = (d, q, cont)
        if cont:
            for o in (False, True):
                build(hist + (o,))
    build(())
    return policy


def _evaluate(policy, d_grid):
    """Exact P(some launched attempt failed and D_tau <= d) for each d."""
    res = {d: F(0) for d in d_grid}
    stack = [((), F(1), F(0), False)]
    while stack:
        hist, prob, D, failed = stack.pop()
        delta, q, cont = policy[hist]
        if not cont or delta is None:
            for d in d_grid:
                if failed and D <= d:
                    res[d] += prob
            continue
        Dn = D + delta
        stack.append((hist + (True,), prob * q, Dn, True))
        stack.append((hist + (False,), prob * (1 - q), Dn, failed))
    return res


def test_adaptive_union_bound_p_form_exhaustive():
    """Theorem 2.3(b): for every predictable delta schedule and stopping rule, and the worst selection
    (commit a failed candidate whenever one exists), P(F_S and D_K <= d) <= d. 300 random procedures."""
    rng = random.Random(20261130)
    deltas = [F(0), F(1, 40), F(1, 20), F(1, 10), F(1, 5)]
    d_grid = [F(k, 40) for k in range(0, 41)]
    for dependent in (False, True):
        worst = F(0)
        for _ in range(300):
            pol = _random_procedure(rng, rng.randint(1, 6), deltas, dependent=dependent)
            res = _evaluate(pol, d_grid)
            for d in d_grid:
                assert res[d] <= d
                if d > 0:
                    worst = max(worst, res[d] / d)
        assert worst <= 1


def test_adaptive_union_bound_is_tight_and_sidak_is_not_valid():
    """Proposition 2.4(a), (b): the construction, measured exactly. U uniform on [0, 1); candidate i is wrong
    with a narrow bound iff U lies in I_i (disjoint intervals of lengths delta_i), and accurate with a wide bound
    otherwise. All K are launched at once (nothing observed before any launch), so each is conditionally valid
    at its launch. Best-of-K by width commits a wrong value with probability exactly sum delta_i > Sidak."""
    rng = random.Random(7)
    for K, deltas in ((20, [F(1, 400)] * 20), (5, [F(rng.randint(1, 30), 1000) for _ in range(5)])):
        ends = [sum(deltas[:i], F(0)) for i in range(K + 1)]
        I = [(ends[i], ends[i + 1]) for i in range(K)]
        wrong = lambda i, x: I[i][0] <= x < I[i][1]
        for i in range(K):                                   # each candidate alone is valid at delta_i
            assert _measure(lambda x: wrong(i, x), ends) == deltas[i]
        # best-of-K by width: a narrow (wrong) candidate is committed iff some candidate is narrow
        p_commit_wrong = _measure(lambda x: any(wrong(i, x) for i in range(K)), ends)
        assert p_commit_wrong == sum(deltas)
        sidak = 1 - math.prod(1 - d for d in deltas)
        assert sidak < p_commit_wrong
        # conditional validity fails for a SEQUENTIAL reading: P(F_2 | candidate 1 wide) = delta_2/(1 - delta_1)
        p2_given_1wide = _measure(lambda x: wrong(1, x), ends) / (1 - deltas[0])
        assert p2_given_1wide > deltas[1]


def test_adaptive_sidak_valid_for_sequential_observed_attempts():
    """Proposition 2.4(e): attempts run one after another, each failure observed before the next launch,
    constant deltas, P(B_k | history) <= delta_k (any dependence on the history), any stopping rule:
    P(some launched attempt fails) <= 1 - prod_k (1 - delta_k). Exact on 300 random procedures."""
    rng = random.Random(20261202)
    for _ in range(300):
        Kmax = rng.randint(1, 6)
        deltas = [F(rng.randint(1, 20), 100) for _ in range(Kmax)]

        def p_fail(hist):
            k = len(hist)
            if k == Kmax or (k > 0 and rng.random() < 0.2):     # stop (any rule of the history)
                return F(0)
            q = deltas[k] * F(rng.randint(0, 4), 4)             # conditional failure prob <= delta_k
            # worst case: a failure is committed at once; otherwise continue
            return q + (1 - q) * p_fail(hist + (False,))
        p = p_fail(())
        sidak = 1 - math.prod(1 - d for d in deltas)
        assert p <= sidak <= sum(deltas)


def test_adaptive_fixed_schedule_marginal_validity_with_dependence():
    """Theorem 2.3(c), exactly. One latent U uniform; attempt k fails iff U in I_k (length delta_k, anywhere,
    overlaps allowed): marginally valid, arbitrarily dependent. The procedure observes each attempt's failure
    and a telltale 1{U in J_k}, stops by a random rule of what it observed, and commits a failure if any.
    With delta_k fixed before the run: P(some launched attempt fails and Delta_K <= d) <= d for every d."""
    rng = random.Random(31)
    for _ in range(200):
        Kmax = rng.randint(1, 5)
        deltas = [F(rng.randint(1, 15), 100) for _ in range(Kmax)]
        starts = [F(rng.randint(0, 100 - int(d * 100)), 100) for d in deltas]
        I = [(a, a + d) for a, d in zip(starts, deltas)]
        J = []
        for _k in range(Kmax):
            a = F(rng.randint(0, 90), 100)
            J.append((a, a + F(rng.randint(1, 10), 100)))
        stop_rule = {}

        def stops(obs):
            if obs not in stop_rule:
                stop_rule[obs] = rng.random() < 0.35
            return stop_rule[obs]

        def outcome(x):
            obs, failed, D = (), False, F(0)
            for k in range(Kmax):
                if k > 0 and stops(obs):
                    break
                D += deltas[k]                               # charged at launch
                fk = I[k][0] <= x < I[k][1]
                failed |= fk
                obs = obs + ((fk, J[k][0] <= x < J[k][1]),)
            return failed, D
        breaks = [e for iv in I + J for e in iv]
        for d in [F(j, 100) for j in range(0, 101, 5)] + [sum(deltas[:k + 1]) for k in range(Kmax)]:
            p = _measure(lambda x: (lambda fd: fd[0] and fd[1] <= d)(outcome(x)), breaks)
            assert p <= d


def test_adaptive_fixed_schedule_needs_fixed_timing():
    """Definition 1.6(b): a fixed schedule of deltas is not enough when the attempts' TIMES are chosen from the
    history. Stationary 3-state drift G -> P (prob a), P -> B, B -> G; an attempt in B fails (wrong, narrow),
    an attempt in P shows a telltale. At every fixed time P(B) = pi_B, so each attempt is marginally valid
    at pi_B. Two attempts, schedule sum 2 pi_B. Exact rational arithmetic."""
    a = F(1, 100)
    M = [[1 - a, a, F(0)], [F(0), F(0), F(1)], [F(1), F(0), F(0)]]
    pi = [1 / (1 + 2 * a), a / (1 + 2 * a), a / (1 + 2 * a)]
    assert all(sum(pi[i] * M[i][j] for i in range(3)) == pi[j] for j in range(3))

    def mpow(L_):
        R = [[F(int(i == j)) for j in range(3)] for i in range(3)]
        for _ in range(L_):
            R = [[sum(R[i][k] * M[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
        return R
    MW = mpow(200)
    total = 2 * pi[2]
    p_fixed = pi[2] + pi[1] * M[1][2] + pi[0] * M[0][2]          # attempts at t = 1, 2
    p_adapt = pi[2] + pi[1] * M[1][2] + pi[0] * MW[0][2]          # at once after a telltale, else wait 200
    assert p_fixed <= total
    assert p_adapt > total


def test_adaptive_launch_accounting_race_and_timeout():
    """Definition 1.3: charging on receipt is invalid when whether or when an attempt returns depends on its
    outcome; charging at launch is valid. Exact enumeration over the 2^G outcome patterns."""
    d = F(1, 100)
    for G in (2, 5, 8):
        # race: G engines launched at once, each wrong w.p. d independently; wrong answers return first;
        # the first received is committed. Commit wrong iff some engine is wrong.
        p = F(0)
        for pat in product((False, True), repeat=G):
            pr = math.prod(d if w else 1 - d for w in pat)
            if any(pat):
                p += pr
        assert p == 1 - (1 - d) ** G
        assert p > d                     # charged on receipt: one candidate, d
        assert p <= G * d                # charged at launch: G d
    # timeout and retry: every received candidate is wrong; G launches, one received
    for G in (5, 100):
        p = 1 - (1 - d) ** G
        assert p > d and p <= G * d


def test_adaptive_record_only_rules_certify_no_informative_bound():
    """Theorem 2.16(b) on a finite instance, by brute force over all 2^16 record-only rules. Truths {0, 1};
    seeds {0..3} uniform; a record is (value w, bound narrow = {w} or wide = {0, 1}, seed s); a rule certifies a
    record at level 0 (a = 0) or not (a = 1). The engine class: every engine valid at delta = 1/4 per attempt.
    A rule is valid against grinding iff no engine and no grinder commits a failing record with a = 0 with
    positive probability. Every valid rule certifies no narrow record (a narrow bound excludes a value)."""
    recs = [(w, nar, s) for w in (0, 1) for nar in (True, False) for s in range(4)]
    idx = {r: i for i, r in enumerate(recs)}
    G = 64
    n_valid = 0
    for rule in range(1 << 16):
        cert = lambda r: not (rule >> idx[r]) & 1          # bit 0 = certified at level 0
        valid = True
        for v in (0, 1):
            # engines with one failing seed s0: there it outputs (1 - v, narrow, s0); elsewhere (v, wide, s)
            for s0 in range(4):
                bad_certified = cert((1 - v, True, s0))
                p_attack = (1 - F(3, 4) ** G) if bad_certified else F(0)   # grind G hidden seeds
                if p_attack > 0:
                    valid = False
                    break
            if not valid:
                break
        if valid:
            n_valid += 1
            assert not any(cert(r) for r in recs if r[1])      # no narrow record is certified
    assert n_valid == 1 << 8                                    # exactly the rules free on the 8 wide records
    # a rule tuned to ONE engine (bad seeds known) can certify narrow records; it fails for the class
    known_bad = {0}
    rule1 = lambda r: not (r[1] and r[2] in known_bad)         # certify every narrow record off seed 0
    assert any(rule1(r) for r in recs if r[1])
    assert rule1((1, True, 2))                                   # an engine whose bad seed is 2 defeats it


def test_adaptive_euler_product():
    A = 0.05
    prod = 1.0
    for k in range(1, 2_000_001):
        prod *= 1 - 6 * A / (math.pi ** 2 * k * k)
    assert abs((1 - prod) - L.euler_spending_adversary(A)) < 1e-7
    assert L.euler_spending_adversary(A) <= A


def test_adaptive_ledger_never_forgets():
    led = L.Ledger(cap=F(1, 20))
    for i in range(5):
        assert led.fits(F(1, 100))
        led.charge(F(1, 100), label=f"attempt {i + 1}, launched")
    assert not led.fits(F(1, 100))
    assert led.spent == F(1, 20) and led.launched == 5
    with pytest.raises(ValueError):
        led.charge(F(-1, 100))
    with pytest.raises(ValueError):                 # a reported delta_commit never enters a ledger (Theorem 2.5(i))
        led.charge(F(1, 100), form="p-form")
    led2 = L.Ledger(cap=F(1, 10))
    led2.charge(F(1, 20), label="engine call with internal selection", form="nested-cap")
    assert led2.spent == F(1, 20)


# --------------------------------------------------------------------------- Theorem 2.8 (reused check sample)


def _transcript_attack(nbits, J, ternary, greedy, rng=None):
    """Exact P(some check passes) for a deterministic attacker on one reused sample y (uniform on {0,1}^nbits).
    A check of x passes iff x == y (delta = 2^-nbits for every fixed x). Non-pass verdicts: bit-only (one
    value), or ternary: FAIL if agreement <= nbits/2, INCONCLUSIVE otherwise. The attacker's candidate at each
    transcript node is chosen greedily (an untested value consistent with the transcript) or at random."""
    ys = list(product((0, 1), repeat=nbits))
    hits = 0
    cache = {}
    for y in ys:
        trans = ()
        for _j in range(J):
            if trans not in cache:
                if greedy:
                    cons = []
                    for y2 in ys:          # values consistent with the transcript (replayed for y2)
                        ok = True
                        for x_prev, verdict in zip(cache_path(cache, trans), trans):
                            if x_prev == y2:
                                ok = False
                                break
                            agree = sum(a == b for a, b in zip(x_prev, y2))
                            v2 = ("F" if agree <= nbits // 2 else "I") if ternary else "N"
                            if v2 != verdict:
                                ok = False
                                break
                        if ok:
                            cons.append(y2)
                    cache[trans] = cons[0] if cons else ys[0]
                else:
                    cache[trans] = rng.choice(ys)
            x = cache[trans]
            if x == y:
                hits += 1
                break
            agree = sum(a == b for a, b in zip(x, y))
            verdict = ("F" if agree <= nbits // 2 else "I") if ternary else "N"
            trans = trans + (verdict,)
    return F(hits, len(ys))


def cache_path(cache, trans):
    """The candidates submitted along a transcript prefix."""
    return [cache[trans[:i]] for i in range(len(trans))]


def test_adaptive_bit_only_reuse_and_transcript_bound():
    """Theorem 2.8, exactly, on y uniform on {0,1}^6 and J = 3 checks (delta = 1/64 per fixed x).
    Bit-only: P(commit) <= sum_j delta = 3/64 for every attacker, and a greedy attacker attains it. With r = 2
    distinguishable non-pass verdicts the bound is sum_j r^(j-1) delta = 7/64, and a greedy attacker attains it:
    one extra non-pass value more than doubles what an attacker reaches."""
    nbits, J = 6, 3
    delta = F(1, 2 ** nbits)
    bit_bound = J * delta
    tern_bound = sum(2 ** (j - 1) for j in range(1, J + 1)) * delta
    assert _transcript_attack(nbits, J, ternary=False, greedy=True) == bit_bound
    assert _transcript_attack(nbits, J, ternary=True, greedy=True) == tern_bound > bit_bound
    rng = random.Random(5)
    for _ in range(30):
        assert _transcript_attack(nbits, J, ternary=False, greedy=False, rng=rng) <= bit_bound
        assert _transcript_attack(nbits, J, ternary=True, greedy=False, rng=rng) <= tern_bound


# --------------------------------------------------------------------------- Theorem 2.5 (composition)


def _measure(pred, breaks):
    """Exact Lebesgue measure of {U in [0,1] : pred(U)} for a pred that is constant between breakpoints."""
    pts = sorted(set([F(0), F(1)] + [b for b in breaks if 0 <= b <= 1]))
    return sum(b - a for a, b in zip(pts, pts[1:]) if pred((a + b) / 2))


def test_adaptive_composing_posthoc_deltas_loses_factor_m():
    """Theorem 2.5(i): U uniform, E_i = {U in [(i-1)/m, i/m)}, delta_i = U - (i-1)/m on E_i and 0 elsewhere.
    Each delta_i is valid in the p-form, P(E_i and delta_i <= u) <= u, yet P(some E_i and sum_i delta_i <= u) = m u."""
    for m in (2, 3, 5):
        for u in (F(1, 100), F(1, 20), F(1, 10)):
            if u > F(1, m):
                continue
            E = lambda i, x: F(i - 1, m) <= x < F(i, m)
            dl = lambda i, x: (x - F(i - 1, m)) if E(i, x) else F(0)
            breaks = [F(i, m) for i in range(m + 1)] + [F(i, m) + u for i in range(m)]
            for i in range(1, m + 1):
                assert _measure(lambda x: E(i, x) and dl(i, x) <= u, breaks) <= u
            p_sum = _measure(lambda x: any(E(i, x) for i in range(1, m + 1))
                             and sum(dl(i, x) for i in range(1, m + 1)) <= u, breaks)
            assert p_sum == m * u
            # weighted Bonferroni max_i delta_i / w_i with w_i = 1/m is valid (Theorem 2.5(ii))
            p_bonf = _measure(lambda x: any(E(i, x) for i in range(1, m + 1))
                              and max(dl(i, x) * m for i in range(1, m + 1)) <= u, breaks + [F(i, m) + u / m for i in range(m)])
            assert p_bonf <= u


def test_adaptive_two_runs_delta_commit_exact():
    """Theorem 2.5(iii): two runs, each examines one candidate at delta s; a failed bound commits with
    delta_commit = s, otherwise a deterministic fallback commits with delta_commit = 0."""
    for s in (F(1, 100), F(1, 20), F(1, 10)):
        p_naive = F(0)
        p_ledger = F(0)
        for f1, f2 in product((False, True), (False, True)):
            pr = (s if f1 else 1 - s) * (s if f2 else 1 - s)
            d_commit = (s if f1 else 0) + (s if f2 else 0)
            spent = s + s
            if (f1 or f2) and d_commit <= s:
                p_naive += pr
            if (f1 or f2) and spent <= 2 * s:
                p_ledger += pr
        assert p_naive == 2 * s * (1 - s) > s       # adding delta_commit: invalid
        assert p_ledger == 2 * s - s * s <= 2 * s   # adding spent ledgers: valid


def test_adaptive_pre_run_events_charged_over_eligible_set():
    """Proposition 2.15's counterexample: two verifier lineages, each defective with probability t (pre-run
    events), the two defects INDEPENDENT (the counterexample's stated assumption). A procedure consults both and
    rests on whichever accepted a wrong candidate (a defective lineage accepts, a sound one rejects). Charging
    only the lineage rested on reports t, but the commit is wrong with probability 2t - t^2. Without the
    independence assumption the value lies anywhere in [t, 2t] (comonotone to disjoint defects); the charge
    over the eligible set, 2t, is valid in every case."""
    for t in (F(1, 100), F(1, 20)):
        p_wrong_charge_t = F(0)
        for d1, d2 in product((False, True), (False, True)):
            pr = (t if d1 else 1 - t) * (t if d2 else 1 - t)
            if d1 or d2:                      # it rests on one defective lineage and reports its t
                p_wrong_charge_t += pr
        assert p_wrong_charge_t == 2 * t - t * t > t
        assert p_wrong_charge_t <= 2 * t      # charging both eligible lineages is valid
        for both in (t, F(0), t * t):         # P(both defective): comonotone, disjoint, independent
            p_union = 2 * t - both
            assert t <= p_union <= 2 * t


def test_adaptive_delta_commit_is_not_posthoc():
    e, A = F(1, 1000), F(1, 20)
    K = int(A / e)
    val = sum((1 - e) ** (i - 1) / i for i in range(1, K + 1))
    assert val > 4  # E[1{fail}/delta_commit] = 4.45 > 1
    # yet the p-form holds: P(fail and delta_commit <= t) = 1 - (1-e)^(t/e) <= t
    for t in (F(1, 100), F(1, 50), F(1, 20)):
        assert 1 - (1 - e) ** int(t / e) <= t


# --------------------------------------------------------------------------- Theorem 2.8 (e-values)


def test_adaptive_e_values_products_and_averages():
    """Sequential product of conditional e-values has expectation <= 1; an average of two dependent e-values
    is an e-value, their product need not be."""
    # E1 = 2 * 1{X1 = 0}, X1 ~ Bernoulli(1/2): E[E1] = 1. E2 = E1 (same data): product E[E1^2] = 2 > 1
    e1 = {0: F(2), 1: F(0)}
    mean = lambda d: sum(F(1, 2) * v for v in d.values())
    assert mean(e1) == 1
    assert mean({k: v * v for k, v in e1.items()}) == 2           # product of dependent e-values: invalid
    assert mean({k: (v + v) / 2 for k, v in e1.items()}) == 1     # average: valid
    # sequential: E2 built from fresh X2 given X1 is conditionally valid; product expectation is 1
    tot = F(0)
    for x1, x2 in product((0, 1), (0, 1)):
        tot += F(1, 4) * e1[x1] * e1[x2]
    assert tot == 1


def test_adaptive_calibrators():
    # kappa p^(kappa-1) integrates to 1 on [0,1]: its antiderivative is p^kappa (checked on [0.01, 1])
    for kappa in (0.1, 0.5, 0.9):
        integral = simpson(lambda p: L.calibrator_kappa(p, kappa), 0.01, 1.0, n=20000)
        assert abs(integral - (1.0 - 0.01 ** kappa)) < 1e-6
        assert 1.0 - 0.0 ** kappa == 1.0
    # min(1, 1/e) is a valid p-value for an e-variable: P(1/E <= u) <= u by Markov, on an example
    e1 = {0: 2.0, 1: 0.0}
    for u in (0.4, 0.5, 0.6):
        assert sum(0.5 for v in e1.values() if L.e_to_p(v) <= u) <= u + 1e-12
    # the VS bound -exp(-1)/(p ln p) is not an e-value: its mean under a uniform p is infinite
    eps = math.exp(-math.e - 1)
    partial = math.exp(-1) * math.log(math.log(1 / eps))  # integral over [eps, 1/e]
    assert partial + (1 - math.exp(-1)) > 1
