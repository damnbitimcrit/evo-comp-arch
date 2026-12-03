"""Statistical primitives for eca.spec.adaptive 1.0.0-draft.1.

Standard library and numpy only (no scipy). Everything here is deterministic.

Contents
  special functions   log_beta, betainc (regularized incomplete beta), gammainc_lower,
                      norm_cdf / norm_ppf, t_cdf / t_ppf, chi2_cdf
  binomial            binom_cdf (float), binom_cdf_exact (Fraction), Clopper-Pearson bounds
  fixed-n plans       zero_failure_n, f_failure_n, power_plan
  sequential          OneSidedMixture (test supermartingale at p_max, SEQ-Z),
                      BetaBinomialCS (Robbins-type mixture confidence sequence),
                      sequential_dp (exact stopping-time law of a threshold design)
  delta accounting    spending schedules, euler_spending_adversary, Ledger (charged at launch)
  e-values            calibrator_kappa, e_to_p
  Monte Carlo         mc_interval, mc_flag_count, mc_detectable_rate (per-record power)

Every function states the result it implements; the proofs are in
architecture/spec/adaptive-validity.md (section numbers given).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Callable, Iterable, Sequence

import numpy as np

# --------------------------------------------------------------------------- special functions


def log_beta(a: float, b: float) -> float:
    return math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)


def _betacf(a: float, b: float, x: float, max_iter: int = 200000, eps: float = 1e-16) -> float:
    """Continued fraction for the incomplete beta function (modified Lentz)."""
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < tiny:
        d = tiny
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < tiny:
            d = tiny
        c = 1.0 + aa / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < tiny:
            d = tiny
        c = 1.0 + aa / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < eps:
            return h
    raise ArithmeticError(f"betacf did not converge (a={a}, b={b}, x={x})")


def betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a, b), a, b > 0."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbt = a * math.log(x) + b * math.log1p(-x) - log_beta(a, b)
    if x < (a + 1.0) / (a + b + 2.0):
        return math.exp(lbt) * _betacf(a, b, x) / a
    return 1.0 - math.exp(lbt) * _betacf(b, a, 1.0 - x) / b


def gammainc_lower(s: float, x: float) -> float:
    """Regularized lower incomplete gamma P(s, x)."""
    if x <= 0.0:
        return 0.0
    if x < s + 1.0:
        term = 1.0 / s
        total = term
        k = 0
        while True:
            k += 1
            term *= x / (s + k)
            total += term
            if abs(term) < abs(total) * 1e-17 or k > 100000:
                break
        return total * math.exp(-x + s * math.log(x) - math.lgamma(s))
    # continued fraction for Q, then P = 1 - Q
    tiny = 1e-300
    b = x + 1.0 - s
    c = 1.0 / tiny
    d = 1.0 / b
    h = d
    for i in range(1, 100000):
        an = -i * (i - s)
        b += 2.0
        d = an * d + b
        if abs(d) < tiny:
            d = tiny
        c = b + an / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < 1e-16:
            break
    return 1.0 - math.exp(-x + s * math.log(x) - math.lgamma(s)) * h


def chi2_cdf(x: float, k: float) -> float:
    return gammainc_lower(k / 2.0, x / 2.0)


def norm_cdf(x: float) -> float:
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def norm_sf(x: float) -> float:
    return 0.5 * math.erfc(x / math.sqrt(2.0))


def _bisect(f: Callable[[float], float], lo: float, hi: float, iters: int = 200) -> tuple[float, float]:
    """f(lo) < 0 <= f(hi) assumed; returns the final bracket (lo, hi)."""
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        if mid == lo or mid == hi:
            break
        if f(mid) < 0.0:
            lo = mid
        else:
            hi = mid
    return lo, hi


def norm_ppf(q: float) -> float:
    if not 0.0 < q < 1.0:
        raise ValueError(q)
    lo, hi = _bisect(lambda x: norm_cdf(x) - q, -40.0, 40.0)
    return hi


def t_cdf(t: float, nu: float) -> float:
    x = nu / (nu + t * t)
    tail = 0.5 * betainc(nu / 2.0, 0.5, x)
    return 1.0 - tail if t >= 0 else tail


def t_ppf(q: float, nu: float) -> float:
    """Quantile of Student's t; returned as the upper end of the final bisection bracket."""
    if not 0.0 < q < 1.0:
        raise ValueError(q)
    lo, hi = -1.0, 1.0
    while t_cdf(lo, nu) > q:
        lo *= 2.0
    while t_cdf(hi, nu) < q:
        hi *= 2.0
    lo, hi = _bisect(lambda x: t_cdf(x, nu) - q, lo, hi)
    return hi


# --------------------------------------------------------------------------- binomial


def binom_cdf(k: int, n: int, p: float) -> float:
    """P(Bin(n, p) <= k), via I_{1-p}(n-k, k+1)."""
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 0.0
    return betainc(n - k, k + 1, 1.0 - p)


def binom_sf(k: int, n: int, p: float) -> float:
    """P(Bin(n, p) >= k)."""
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    return betainc(k, n - k + 1, p)


def binom_cdf_exact(k: int, n: int, p: Fraction) -> Fraction:
    """Exact P(Bin(n, p) <= k) for rational p (integer arithmetic)."""
    p = Fraction(p)
    if k < 0:
        return Fraction(0)
    if k >= n:
        return Fraction(1)
    num, den = p.numerator, p.denominator
    qn = den - num  # (1-p) = qn/den
    total = 0
    c = 1
    for j in range(0, k + 1):
        if j > 0:
            c = c * (n - j + 1) // j
        total += c * num ** j * qn ** (n - j)
    return Fraction(total, den ** n)


def cp_upper(x: int, n: int, alpha: float) -> float:
    """One-sided (1-alpha) Clopper-Pearson upper bound: the p with P_p(X <= x) = alpha.

    Returned as the upper end of the bisection bracket (conservative)."""
    if n <= 0:
        return 1.0
    if x >= n:
        return 1.0
    lo, hi = _bisect(lambda p: alpha - binom_cdf(x, n, p), 0.0, 1.0)
    return hi


def cp_lower(x: int, n: int, alpha: float) -> float:
    """One-sided (1-alpha) Clopper-Pearson lower bound: the p with P_p(X >= x) = alpha.

    Returned as the lower end of the bisection bracket (conservative)."""
    if x <= 0:
        return 0.0
    lo, hi = _bisect(lambda p: binom_sf(x, n, p) - alpha, 0.0, 1.0)
    return lo


def cp_interval(x: int, n: int, conf: float = 0.95) -> tuple[float, float]:
    """Two-sided Clopper-Pearson interval at level conf (alpha/2 in each tail)."""
    a = (1.0 - conf) / 2.0
    return cp_lower(x, n, a), cp_upper(x, n, a)


# --------------------------------------------------------------------------- fixed-n plans


def zero_failure_n(p_max: Fraction | float, alpha: Fraction | float) -> int:
    """Smallest n with (1 - p_max)^n <= alpha, checked exactly in rational arithmetic."""
    p = Fraction(p_max).limit_denominator(10 ** 9) if isinstance(p_max, float) else Fraction(p_max)
    a = Fraction(alpha).limit_denominator(10 ** 9) if isinstance(alpha, float) else Fraction(alpha)
    n = max(1, math.ceil(math.log(float(a)) / math.log1p(-float(p))) - 2)
    q = 1 - p
    while q ** n > a:
        n += 1
    while n > 1 and q ** (n - 1) <= a:
        n -= 1
    return n


def f_failure_n(f: int, p_max: Fraction, alpha: Fraction) -> int:
    """Smallest n with P_{p_max}(Bin(n) <= f) <= alpha (exact). A plan (n, f) passes iff at most f failures."""
    p_max, alpha = Fraction(p_max), Fraction(alpha)
    # float search, then exact correction
    lo = max(f + 1, zero_failure_n(p_max, alpha))
    hi = lo
    while binom_cdf(f, hi, float(p_max)) > float(alpha):
        hi *= 2
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if binom_cdf(f, mid, float(p_max)) > float(alpha):
            lo = mid
        else:
            hi = mid
    n = hi
    while binom_cdf_exact(f, n, p_max) > alpha:
        n += 1
    while n - 1 > f and binom_cdf_exact(f, n - 1, p_max) <= alpha:
        n -= 1
    return n


def acceptance_number(n: int, p_max: Fraction, alpha: Fraction) -> int:
    """Largest f with P_{p_max}(Bin(n) <= f) <= alpha, or -1 if none (exact)."""
    p_max, alpha = Fraction(p_max), Fraction(alpha)
    f = -1
    while f + 1 < n and binom_cdf_exact(f + 1, n, p_max) <= alpha:
        f += 1
    return f


def power_plan(p_true: float, p_max: Fraction, alpha: Fraction, power: float = 0.9,
               n_limit: int = 10 ** 6) -> tuple[int, int, float]:
    """Smallest n (with its acceptance number f) whose fixed-n plan passes with probability >= power at p_true."""
    n = zero_failure_n(p_max, alpha)
    f = acceptance_number(n, p_max, alpha)
    while n <= n_limit:
        while f + 1 < n and binom_cdf(f + 1, n, float(p_max)) <= float(alpha):
            f += 1
        if f >= 0:
            pw = binom_cdf(f, n, p_true)
            if pw >= power:
                # exact confirmation of the acceptance number
                f_exact = f
                while binom_cdf_exact(f_exact, n, p_max) > alpha:
                    f_exact -= 1
                return n, f_exact, binom_cdf(f_exact, n, p_true)
        n += 1
    raise ValueError("no plan within n_limit")


# --------------------------------------------------------------------------- sequential designs


def _lse(v: np.ndarray) -> float:
    m = float(np.max(v))
    if m == -math.inf:
        return -math.inf
    return m + math.log(float(np.sum(np.exp(v - m))))


@dataclass
class OneSidedMixture:
    """Mixture of Bernoulli likelihood ratios at p0 (adaptive-validity.md Theorem 2.12).

    side = 'below': alternatives q < p0, a test supermartingale under every process whose
                    conditional failure probability is >= p0 at every run. Crossing 1/alpha shows
                    p < p0 (MET). w0 is the weight of the point mass q = 0.
    side = 'above': alternatives q > p0, a test supermartingale under p_t <= p0 (UNMET).
    Weights and grid are fixed when the object is built, i.e. before any data.
    """

    p0: float
    side: str = "below"
    w0: float = 0.5
    ratios: Sequence[float] | None = None

    def __post_init__(self):
        p0 = self.p0
        if self.side == "below":
            r = self.ratios or (0.5, 0.25, 0.1, 0.05, 0.02, 0.01, 0.003, 0.001)
            self.q = np.array([p0 * x for x in r])
            self.w = np.full(len(r), (1.0 - self.w0) / len(r))
        elif self.side == "above":
            r = self.ratios or (1.5, 2.0, 3.0, 5.0, 10.0, 20.0, 50.0)
            q = sorted({min(p0 * x, 0.99) for x in r if p0 * x < 1.0})
            self.q = np.array(q)
            self.w = np.full(len(q), 1.0 / len(q))
            self.w0 = 0.0
        else:
            raise ValueError(self.side)
        lp, lq = math.log(p0), math.log1p(-p0)
        self.la = np.log(self.q) - lp            # log-factor per failure
        self.lb = np.log1p(-self.q) - lq         # log-factor per success
        self.lw = np.log(self.w)
        self.l0 = -lq                            # q = 0: log-factor per success; a failure gives 0

    def log_m(self, n: int, s: int) -> float:
        v = self.lw + s * self.la + (n - s) * self.lb
        if self.side == "below" and s == 0 and self.w0 > 0:
            v = np.append(v, math.log(self.w0) + n * self.l0)
        return _lse(v)

    def one_step_factors(self, q_true: float) -> np.ndarray:
        """E[factor | past] of each component under conditional failure probability q_true."""
        fac = q_true * (self.q / self.p0) + (1.0 - q_true) * ((1.0 - self.q) / (1.0 - self.p0))
        if self.side == "below" and self.w0 > 0:
            fac = np.append(fac, (1.0 - q_true) / (1.0 - self.p0))
        return fac


@dataclass
class BetaBinomialCS:
    """Two-sided beta-binomial mixture confidence sequence for a Bernoulli rate (Theorem 2.11).

    M_n(p0) = [B(a+S, b+n-S)/B(a,b)] / [p0^S (1-p0)^(n-S)], C_n = {p0 : M_n(p0) < 1/alpha}.
    The prior (a, b) is part of the plan and fixed before any data.
    """

    a: float
    b: float
    alpha: float

    def log_m(self, n: int, s: int, p0: float) -> float:
        if p0 <= 0.0:
            return math.inf if s > 0 else (log_beta(self.a, self.b + n) - log_beta(self.a, self.b))
        if p0 >= 1.0:
            return math.inf if s < n else (log_beta(self.a + n, self.b) - log_beta(self.a, self.b))
        return (log_beta(self.a + s, self.b + n - s) - log_beta(self.a, self.b)
                - s * math.log(p0) - (n - s) * math.log1p(-p0))

    def interval(self, n: int, s: int) -> tuple[float, float]:
        """(lo, hi) with C_n contained in [lo, hi] (bisection brackets taken outward)."""
        c = math.log(1.0 / self.alpha)
        phat = s / n if n > 0 else 0.5
        if n == 0:
            return 0.0, 1.0
        f = lambda p: self.log_m(n, s, p) - c
        if s == 0:
            lo = 0.0
        else:
            # f decreasing on (0, phat]: find the crossing
            l, h = _bisect(lambda p: -f(p), 1e-300, phat)
            lo = l
        if s == n:
            hi = 1.0
        else:
            l, h = _bisect(lambda p: f(p), phat, 1.0 - 1e-16)
            hi = h
        return lo, hi


@dataclass
class DPResult:
    p: float
    p_met: float
    p_unmet: float
    p_undecided: float
    e_tau_capped: float
    median: int | None
    q90: int | None
    ncap: int

    def as_dict(self):
        return dict(p=self.p, p_met=self.p_met, p_unmet=self.p_unmet, p_undecided=self.p_undecided,
                    e_tau_capped=self.e_tau_capped, median=self.median, q90=self.q90, ncap=self.ncap)


def thresholds(met: OneSidedMixture | None, unmet: OneSidedMixture | None, alpha: float, ncap: int,
               smax: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """a[n] = largest s with log M_met(n, s) >= log(1/alpha) (-1 if none);
    b[n] = smallest s with log M_unmet(n, s) >= log(1/alpha) (n+1 if none). Index n = 0..ncap."""
    c = math.log(1.0 / alpha)
    a = np.full(ncap + 1, -1, dtype=np.int64)
    b = np.full(ncap + 1, 0, dtype=np.int64)
    cur_a = -1
    for n in range(1, ncap + 1):
        if met is not None:
            cur_a = min(cur_a, n)
            while cur_a + 1 <= n and met.log_m(n, cur_a + 1) >= c:
                cur_a += 1
            while cur_a >= 0 and met.log_m(n, cur_a) < c:
                cur_a -= 1
            a[n] = cur_a
    cur_b = None
    for n in range(0, ncap + 1):
        if unmet is None or n == 0:
            b[n] = n + 1
            continue
        hi = n if smax is None else min(n, smax)
        if cur_b is None:
            cur_b = hi + 1
        cur_b = min(max(cur_b, a[n] + 1), hi + 1)
        while cur_b - 1 > a[n] and unmet.log_m(n, cur_b - 1) >= c:
            cur_b -= 1
        while cur_b <= hi and unmet.log_m(n, cur_b) < c:
            cur_b += 1
        b[n] = cur_b if cur_b <= hi else n + 1
    return a, b


def sequential_dp(a: np.ndarray, b: np.ndarray, p: float, ncap: int, tol: float = 1e-15) -> DPResult:
    """Exact law of the first n with S_n <= a[n] (MET) or S_n >= b[n] (UNMET), runs i.i.d. Bernoulli(p)."""
    sd = lambda n: math.sqrt(n * p * (1.0 - p) + 1.0)
    smax = min(ncap, int(ncap * p + 14 * sd(ncap) + 40))
    P = np.zeros(smax + 2)
    P[0] = 1.0
    met = unmet = 0.0
    e_tau = 0.0
    cum = 0.0
    q50 = q90 = None
    n_last = 0
    for n in range(1, ncap + 1):
        n_last = n
        hi = min(n, smax)
        P[1:hi + 1] = P[1:hi + 1] * (1.0 - p) + P[0:hi] * p
        P[0] *= (1.0 - p)
        an = int(a[n])
        bn = int(b[n])
        m_met = float(P[0:an + 1].sum()) if an >= 0 else 0.0
        m_un = float(P[bn:hi + 1].sum()) if bn <= hi else 0.0
        if an >= 0:
            P[0:an + 1] = 0.0
        if bn <= hi:
            P[bn:] = 0.0
        stop = m_met + m_un
        met += m_met
        unmet += m_un
        e_tau += n * stop
        cum += stop
        if q50 is None and cum >= 0.5:
            q50 = n
        if q90 is None and cum >= 0.9:
            q90 = n
        if 1.0 - cum < tol:
            break
    alive = max(0.0, 1.0 - met - unmet)
    e_tau += ncap * alive
    return DPResult(p, met, unmet, alive, e_tau, q50, q90, ncap)


def first_crossing_prob(a: np.ndarray, p: float, ncap: int) -> float:
    """P(exists n <= ncap : S_n <= a[n]) under i.i.d. Bernoulli(p), ignoring any other stopping (exact DP)."""
    b = np.array([n + 1 for n in range(ncap + 1)], dtype=np.int64)
    return sequential_dp(a, b, p, ncap).p_met


# --------------------------------------------------------------------------- delta accounting


def spending_uniform(A: float, K: int) -> Callable[[int], float]:
    return lambda k: A / K if 1 <= k <= K else 0.0


def spending_basel(A: float) -> Callable[[int], float]:
    """delta_k = 6 A / (pi^2 k^2); sum over k >= 1 is A (Basel)."""
    return lambda k: 6.0 * A / (math.pi ** 2 * k * k)


def spending_geometric(A: float) -> Callable[[int], float]:
    return lambda k: A * 2.0 ** (-k)


def euler_spending_adversary(A: float) -> float:
    """1 - prod_k (1 - 6A/(pi^2 k^2)) = 1 - sin(sqrt(6A))/sqrt(6A) (Euler's sine product)."""
    z = math.sqrt(6.0 * A)
    return 1.0 - math.sin(z) / z


@dataclass
class Ledger:
    """The delta ledger of one procedure (adaptive-validity.md Rules A-1 and A-2).

    Exact rational arithmetic. `charge` records an attempt's (or a randomized check's) delta when the
    attempt is LAUNCHED (Definition 1.3), whatever then happens to it: returned, crashed, timed out,
    cancelled or discarded. Nothing is ever removed. `fits(delta)` is the exhaustion guard.
    Only predictable deltas enter the sum: form 'conditional' or 'marginal-fixed-plan', or the cap of a
    nested procedure fixed before the call ('nested-cap'). A p-form delta (a reported delta_commit) is
    refused: summing p-form deltas loses a factor m (Theorem 2.5(i))."""

    cap: Fraction
    spent: Fraction = Fraction(0)
    launched: int = 0
    entries: list = field(default_factory=list)

    FORMS = ("conditional", "marginal-fixed-plan", "nested-cap")

    def fits(self, delta: Fraction, reserve: Fraction = Fraction(0)) -> bool:
        return self.spent + Fraction(delta) + Fraction(reserve) <= self.cap

    def charge(self, delta: Fraction, label: str = "", form: str = "conditional") -> None:
        delta = Fraction(delta)
        if delta < 0:
            raise ValueError("negative delta")
        if form not in self.FORMS:
            raise ValueError(f"delta form {form!r} cannot enter a ledger (only {self.FORMS})")
        self.spent += delta
        self.launched += 1
        self.entries.append((label, form, delta))


# --------------------------------------------------------------------------- e-values


def calibrator_kappa(p: float, kappa: float) -> float:
    """p -> kappa p^(kappa-1), a p-to-e calibrator for kappa in (0, 1) (Vovk-Wang Prop. 2.1 family)."""
    if p <= 0:
        return math.inf
    return kappa * p ** (kappa - 1.0)


def e_to_p(e: float) -> float:
    """The admissible e-to-p calibrator min(1, 1/e) (Vovk-Wang Prop. 2.2)."""
    return 1.0 if e <= 1.0 else 1.0 / e


# --------------------------------------------------------------------------- Monte Carlo helpers


def mc_interval(k: int, n: int, conf: float = 0.99) -> tuple[float, float]:
    """Two-sided Clopper-Pearson interval for a Monte Carlo proportion k/n."""
    return cp_interval(int(k), int(n), conf)


def mc_flag_count(n: int, nominal: float, conf: float) -> int | None:
    """Smallest count k whose two-sided Clopper-Pearson interval at level conf lies above `nominal`
    (its lower end exceeds nominal), or None if no count out of n does.
    The lower end exceeds nominal iff P_nominal(X >= k) < (1 - conf)/2 (monotonicity in p)."""
    a = (1.0 - conf) / 2.0
    if binom_sf(n, n, nominal) >= a:
        return None
    lo, hi = 0, n            # invariant: sf(lo) >= a > sf(hi)
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if binom_sf(mid, n, nominal) < a:
            hi = mid
        else:
            lo = mid
    return hi


def mc_detectable_rate(n: int, nominal: float, conf: float, power: float = 0.9) -> float | None:
    """Smallest true failure probability r at which a record with n trials is flagged (its interval at
    level conf lies above nominal) with probability >= power. None if no outcome can flag it."""
    k = mc_flag_count(n, nominal, conf)
    if k is None:
        return None
    lo, hi = nominal, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if binom_sf(k, n, mid) < power:
            lo = mid
        else:
            hi = mid
    return hi
