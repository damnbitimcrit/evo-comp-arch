"""Falsification tests for eca.spec.uncertainty 1.0.0-draft.3.

Each soundness test draws exact references (Fractions), perturbs them within
stated input bounds (including the extreme points of each bound), runs the
operation as an engine would (binary64 hardware, or an exact simulation of a
narrower format or a flush mode), computes the output bound with the
reference rules under BA64, and checks with exact rational arithmetic that the
true error never exceeds the bound.

Counterexample tests reproduce the adversarial reviews' findings (triage rows
RM-1..RM-16): each shows the draft.2 rule failing and the draft.3 rule
holding. Tightness tests make each factor of a bound matter, so that a
weakened rule fails (mutate.py checks this).

Run:  python3 -m pytest -q architecture/spec/uncertainty
"""
from __future__ import annotations

import json
import math
import os
import random
from fractions import Fraction as F

import numpy as np
import pytest

import erfc_table as ET
import reference as R
import uncertainty_vectors as UV

SEEDS = range(20)
HX = float.fromhex
# Tests that isolate selection use an exact mathematical model of an engine:
# it has no implementation, so no design defect, and that is the documented
# justification for 0 that D-formal-31 requires (a real check needs cited evidence).
# Since the answer to the draft.3 reviews every allowance names its form (design or
# per-use, Definition 8.5): the model's 0 is a design allowance.
NO_DEFECT = R.delta_defect_total({"example-model": (0.0, "a mathematical model: no implementation to be defective",
                                                    "design")})


def rnd_float(rng: random.Random, lo_exp=-8, hi_exp=8, subnormal_p=0.0) -> float:
    if rng.random() < subnormal_p:
        return rng.choice([-1, 1]) * rng.randint(1, 2**20) * 2.0 ** -1074
    m = rng.uniform(0.5, 1.0)
    return rng.choice([-1, 1]) * math.ldexp(m, rng.randint(lo_exp, hi_exp))


def perturb(rng: random.Random, ref: F, eps: float) -> float:
    """A binary64 value within eps of ref (exactly), biased to the extremes."""
    for _ in range(100):
        t = rng.choice([-1.0, 1.0, rng.uniform(-1, 1)])
        cand = float(ref + F(t) * F(eps))
        if abs(F(cand) - ref) <= F(eps):
            return cand
    return float(ref) if abs(F(float(ref)) - ref) <= F(eps) else None


# --- BA64 ---------------------------------------------------------------------


@pytest.mark.parametrize("seed", SEEDS)
def test_ba64_upper(seed):
    rng = random.Random(seed)
    for _ in range(2000):
        a, b = rnd_float(rng, -300, 300, 0.05), rnd_float(rng, -300, 300, 0.05)
        assert F(R.add_up(a, b)) >= F(a) + F(b)
        assert F(R.mul_up(a, b)) >= F(a) * F(b)
        assert F(R.sub_down(a, b)) <= F(a) - F(b)
        if a >= 0 and b > 0:
            q = R.div_up(a, b)
            assert q == math.inf or F(q) >= F(a) / F(b)  # +inf is a sound upper bound
        x = abs(a)
        s = R.sqrt_up(x)
        assert F(s) * F(s) >= F(x)


def test_gamma_up():
    for n in [1, 2, 10, 1000, 10**6]:
        exact = F(n) * F(R.U64) / (1 - F(n) * F(R.U64))
        assert F(R.gamma_up(n)) >= exact


# --- R-ADD, R-MUL ---------------------------------------------------------------


@pytest.mark.parametrize("seed", SEEDS)
def test_r_add(seed):
    rng = random.Random(1000 + seed)
    checked = 0
    for _ in range(1500):
        a_ref = F(rnd_float(rng, subnormal_p=0.1)) + F(rng.randint(-5, 5), 2**80)
        b_ref = F(rnd_float(rng, subnormal_p=0.1)) + F(rng.randint(-5, 5), 2**80)
        alpha = abs(rnd_float(rng, -30, -2))
        beta = abs(rnd_float(rng, -30, -2))
        a_hat, b_hat = perturb(rng, a_ref, alpha), perturb(rng, b_ref, beta)
        if a_hat is None or b_hat is None:
            continue
        y = a_hat + b_hat
        bound = R.r_add(R.local_add(y), alpha, beta)
        assert abs(F(y) - (a_ref + b_ref)) <= F(bound)
        checked += 1
    assert checked >= 1000


@pytest.mark.parametrize("seed", SEEDS)
def test_r_mul(seed):
    rng = random.Random(2000 + seed)
    checked = 0
    for _ in range(1500):
        a_ref = F(rnd_float(rng, -540, 0, 0.1)) + F(rng.randint(-5, 5), 2**600)
        b_ref = F(rnd_float(rng, -540, 0, 0.1))
        alpha = max(abs(rnd_float(rng, -600, -2)), 2 * math.ulp(float(a_ref)))
        beta = max(abs(rnd_float(rng, -600, -2)), 2 * math.ulp(float(b_ref)))
        a_hat, b_hat = perturb(rng, a_ref, alpha), perturb(rng, b_ref, beta)
        if a_hat is None or b_hat is None:
            continue
        y = a_hat * b_hat
        if not math.isfinite(y):
            continue
        bound = R.r_mul(R.local_mul(y), a_hat, b_hat, alpha, beta)
        assert abs(F(y) - a_ref * b_ref) <= F(bound)
        checked += 1
    assert checked >= 1000


def test_r_mul_underflow_needs_eta():
    """Without the eta term, a product that underflows breaks the relative model.

    Note (mutation test, 2026-11-30): for a *binary64* engine the explicit eta
    is subsumed by BA64 itself, because up(x) >= nextUp(0) = 2^-1074 >= 2^-1075
    for every computed bound. Dropping eta from local_mul therefore does not
    fail this suite. For narrower engine formats (f32: eta = 2^-150) the term
    is not subsumed and is required."""
    a, b = 2.0 ** -540, 3.0 * 2.0 ** -540  # exact product 3*2^-1080 is subnormal-range
    y = a * b
    err = abs(F(y) - F(a) * F(b))
    assert err > F(R.U64) * abs(F(y))           # relative model alone fails
    assert err <= F(R.local_mul(y))             # with eta it holds


# --- R-MATVEC -------------------------------------------------------------------


@pytest.mark.parametrize("seed", SEEDS)
def test_r_matvec(seed):
    rng = random.Random(3000 + seed)
    checked = 0
    for _ in range(40):
        m, n = rng.randint(1, 6), rng.randint(1, 40)
        A_ref = [[F(rnd_float(rng, -4, 4)) + F(rng.randint(-3, 3), 2**70) for _ in range(n)] for _ in range(m)]
        x_ref = [F(rnd_float(rng, -4, 4)) for _ in range(n)]
        EA = [[abs(rnd_float(rng, -40, -10)) for _ in range(n)] for _ in range(m)]
        beta = [abs(rnd_float(rng, -40, -10)) for _ in range(n)]
        A_hat = [[perturb(rng, A_ref[i][j], EA[i][j]) for j in range(n)] for i in range(m)]
        x_hat = [perturb(rng, x_ref[j], beta[j]) for j in range(n)]
        if any(v is None for row in A_hat for v in row) or any(v is None for v in x_hat):
            continue
        y_hat = (np.array(A_hat) @ np.array(x_hat)).tolist()  # any summation order
        Lam = R.local_matvec(A_hat, x_hat)
        bound = R.r_matvec(Lam, A_hat, x_hat, EA, beta)
        for i in range(m):
            y_ref = sum(A_ref[i][j] * x_ref[j] for j in range(n))
            assert abs(F(y_hat[i]) - y_ref) <= F(bound[i])
        checked += 1
    assert checked >= 30


# --- Linear solve: Theorem 6.1 and 6.2 --------------------------------------------


def make_matrix(rng: random.Random, n: int, log10_kappa: float) -> np.ndarray:
    """Random matrix with prescribed 2-norm condition number (via SVD)."""
    nr = np.random.default_rng(rng.randint(0, 2**31))
    U, _ = np.linalg.qr(nr.standard_normal((n, n)))
    V, _ = np.linalg.qr(nr.standard_normal((n, n)))
    s = np.logspace(0, -log10_kappa, n)
    return U @ np.diag(s) @ V.T


@pytest.mark.parametrize("seed", SEEDS)
def test_solve_forward_certified(seed):
    rng = random.Random(4000 + seed)
    checked = 0
    for _ in range(15):
        n = rng.randint(2, 6)
        A_ref_f = make_matrix(rng, n, rng.uniform(0, 10))
        A_ref = [[F(v) for v in row] for row in A_ref_f.tolist()]
        b_ref = [F(rnd_float(rng, -2, 2)) for _ in range(n)]
        eps_entry = abs(rnd_float(rng, -60, -30))
        # perturb each entry by <= eps_entry -> ||dA||_inf <= n*eps_entry
        A_hat = [[perturb(rng, A_ref[i][j], eps_entry) for j in range(n)] for i in range(n)]
        eps_A = R.mul_up(float(n), eps_entry)
        eps_b = abs(rnd_float(rng, -60, -30))
        b_hat = [perturb(rng, b_ref[i], eps_b) for i in range(n)]
        if any(v is None for row in A_hat for v in row) or any(v is None for v in b_hat):
            continue
        x_hat = np.linalg.solve(np.array(A_hat), np.array(b_hat)).tolist()
        Rinv = np.linalg.inv(np.array(A_hat)).tolist()
        try:
            inv_up = R.inv_norm_bound_certified_inf(A_hat, Rinv)
            r_up = R.residual_bound_inf(A_hat, b_hat, x_hat)
            fb = R.solve_forward_bound_inf(inv_up, r_up, eps_A, eps_b, x_hat)
        except ValueError:
            continue  # certification legitimately fails for near-singular cases
        x_ref = R.frac_solve(A_ref, b_ref)
        err = max(abs(F(x_hat[i]) - x_ref[i]) for i in range(n))
        assert err <= F(fb)
        # Backward error (w.r.t. data used): bound >= exact eta
        r_exact = [F(b_hat[i]) - sum(F(A_hat[i][j]) * F(x_hat[j]) for j in range(n)) for i in range(n)]
        rn = max(abs(v) for v in r_exact)
        an = max(sum(abs(F(v)) for v in row) for row in A_hat)
        eta = rn / (an * max(abs(F(v)) for v in x_hat) + max(abs(F(v)) for v in b_hat))
        assert eta <= F(R.backward_error_inf(A_hat, b_hat, x_hat, r_up))
        assert F(r_up) >= rn
        checked += 1
    assert checked >= 5


def test_inverse_estimate_is_not_an_upper_bound():
    """Why the O(n^2) estimator route is only 'modelled' (section 6.3).

    A crude lower-bound estimate of ||A^-1|| (the norm of A^-1 applied to one
    probe vector) can be far below the truth; the certified route cannot.
    """
    A = np.array([[1.0, 1.0], [1.0, 1.0 + 1e-9]])
    Ainv = np.linalg.inv(A)
    probe = np.array([1.0, 1.0])
    est = np.abs(Ainv @ probe).max() / np.abs(probe).max()
    true = np.abs(Ainv).sum(axis=1).max()
    assert est < true / 1e3


# --- Section 5 conversions ----------------------------------------------------------


@pytest.mark.parametrize("seed", SEEDS)
def test_conversions(seed):
    rng = random.Random(5000 + seed)
    for _ in range(300):
        m = rng.randint(1, 30)
        v_ref = [F(rnd_float(rng, -3, 3)) for _ in range(m)]
        e = [F(rnd_float(rng, -30, -5)) for _ in range(m)]
        v_hat = [float(v_ref[i] + e[i]) for i in range(m)]
        err = [F(v_hat[i]) - v_ref[i] for i in range(m)]
        mx = max(abs(x) for x in err)
        l1 = sum(abs(x) for x in err)
        l2sq = sum(x * x for x in err)
        # C3 max -> l2 with sqrt(m), l2 -> l1 with sqrt(m)
        eps_max = float(mx) if F(float(mx)) >= mx else math.nextafter(float(mx), math.inf)
        c = R.mul_up(R.sqrt_up(float(m)), eps_max)
        assert l2sq <= F(c) * F(c)
        # C5a rel -> abs (tensor, max norm)
        nref = max(abs(x) for x in v_ref)
        rel = mx / nref
        rel_up = R.up(float(rel))
        if rel_up < 1:
            nv = max(abs(x) for x in v_hat)
            absb = R.div_up(R.mul_up(rel_up, nv), R.sub_down(1.0, rel_up))
            assert mx <= F(absb)
        # C5b abs -> rel
        nv = max(abs(x) for x in v_hat)
        if F(nv) > F(eps_max):
            relb = R.div_up(eps_max, R.sub_down(nv, eps_max))
            assert mx <= F(relb) * nref


# --- Exact inputs: the local error is the only term, so it must be right -----
# (Without these, a rule that drops the local error can survive: input bounds
# of 2^-30 mask rounding errors of 2^-53.)


@pytest.mark.parametrize("seed", SEEDS)
def test_local_error_alone_add_mul(seed):
    rng = random.Random(6000 + seed)
    needed_add = needed_mul = 0
    for _ in range(2000):
        a, b = rnd_float(rng, -60, 60, 0.05), rnd_float(rng, -60, 60, 0.05)
        y = a + b
        err = abs(F(y) - (F(a) + F(b)))
        assert err <= F(R.r_add(R.local_add(y), 0.0, 0.0))
        needed_add += err > 0
        y = a * b
        if not math.isfinite(y):
            continue
        err = abs(F(y) - F(a) * F(b))
        assert err <= F(R.r_mul(R.local_mul(y), a, b, 0.0, 0.0))
        needed_mul += err > 0
    assert needed_add > 100 and needed_mul > 100  # rounding really happened


@pytest.mark.parametrize("seed", SEEDS)
def test_local_error_alone_matvec(seed):
    rng = random.Random(7000 + seed)
    needed = 0
    for _ in range(40):
        m, n = rng.randint(1, 5), rng.randint(2, 60)
        A = [[rnd_float(rng, -4, 4) for _ in range(n)] for _ in range(m)]
        x = [rnd_float(rng, -4, 4) for _ in range(n)]
        y = (np.array(A) @ np.array(x)).tolist()
        Lam = R.local_matvec(A, x)
        for i in range(m):
            err = abs(F(y[i]) - sum(F(A[i][j]) * F(x[j]) for j in range(n)))
            assert err <= F(Lam[i])
            needed += err > 0
    assert needed > 20


def test_matvec_underflow_needs_tail():
    """Products that underflow: the gamma_n term alone is not a bound; the
    n*eta*(1+gamma_n) tail is (uncertainty.md sec 6.2)."""
    rng = random.Random(8)
    worst = F(0)
    for _ in range(3000):
        n = rng.randint(2, 8)
        A = [[rng.choice([-1, 1]) * rng.randint(1, 2**20) * 2.0**-560 for _ in range(n)]]
        x = [rng.choice([-1, 1]) * rng.uniform(0.5, 1) * 2.0**-500 for _ in range(n)]
        y = sum(a * b for a, b in zip(A[0], x))  # recursive summation, products underflow
        exact = sum(F(a) * F(b) for a, b in zip(A[0], x))
        err = abs(F(y) - exact)
        g = F(R.gamma_up(n))
        gamma_only = g * sum(abs(F(a)) * abs(F(b)) for a, b in zip(A[0], x))
        worst = max(worst, err - gamma_only)
        assert err <= F(R.local_matvec(A, x)[0])
    assert worst > 0  # the tail is needed: gamma_n|A||x| alone is violated


def test_residual_bound_exact_data():
    """Solve with exact data: the bound is ||A^-1|| times the residual bound;
    check the computed-residual term is needed (r_hat alone can underestimate)."""
    rng = random.Random(9)
    for _ in range(50):
        n = rng.randint(2, 6)
        A = make_matrix(rng, n, rng.uniform(0, 6))
        Al = A.tolist()
        b = [rnd_float(rng, -2, 2) for _ in range(n)]
        x = np.linalg.solve(A, np.array(b)).tolist()
        r_exact = max(abs(F(b[i]) - sum(F(Al[i][j]) * F(x[j]) for j in range(n))) for i in range(n))
        assert r_exact <= F(R.residual_bound_inf(Al, b, x))


# =============================================================================
# draft.3 tests, by triage row (evidence/reports/2026-11-30-formal-1-review-triage.md)
# =============================================================================

NORMS = ("max", "l1", "l2")


def rnd_fmt(rng: random.Random, fmt, lo_e=None, hi_e=None, sub_p=0.2) -> float:
    """A random finite value of fmt (exactly representable in binary64)."""
    p = fmt.p
    lo_e = fmt.emin if lo_e is None else lo_e
    hi_e = fmt.emin + 6 if hi_e is None else hi_e
    sign = rng.choice([-1, 1])
    if rng.random() < sub_p:
        v = F(rng.randint(1, 2 ** (p - 1) - 1)) * F(2) ** (fmt.emin - p + 1)
    else:
        e = rng.randint(lo_e, hi_e)
        v = F(rng.randint(2 ** (p - 1), 2 ** p - 1)) * F(2) ** (e - p + 1)
    return float(sign * min(v, fmt.max_finite))


def prob(space, pred) -> F:
    """P[pred] on a finite probability space [(probability, outcome), ...]."""
    return sum((p for p, w in space if pred(w)), F(0))


# --- An independent BA64 (exact rationals, explicit rounding) -----------------
# Used to check that reference.py's bits follow Rule 7.1's canonical order:
# two implementations, one on hardware RN, one on exact rational arithmetic.

import struct  # noqa: E402


def o_rn(q: F) -> float:
    """Round-to-nearest-even of a rational to binary64, by exact comparison."""
    lo = float(q)
    while F(lo) > q:
        lo = math.nextafter(lo, -math.inf)
    while F(math.nextafter(lo, math.inf)) <= q:
        lo = math.nextafter(lo, math.inf)
    if F(lo) == q:
        return lo
    hi = math.nextafter(lo, math.inf)
    dl, dh = q - F(lo), F(hi) - q
    if dl != dh:
        return lo if dl < dh else hi
    even = lambda v: int.from_bytes(struct.pack(">d", v), "big") % 2 == 0  # noqa: E731
    return lo if even(lo) else hi


def o_up(q: F) -> float:
    return math.nextafter(o_rn(q), math.inf)


def o_down(q: F) -> float:
    return math.nextafter(o_rn(q), -math.inf)


def o_add(a, b):
    return o_up(F(a) + F(b))


def o_mul(a, b):
    return o_up(F(a) * F(b))


def o_sum(xs):
    s = xs[0]
    for x in xs[1:]:
        s = o_add(s, x)
    return s


def o_gamma(n, u=2.0 ** -53):
    nu = o_mul(float(n), u)
    return o_up(F(nu) / F(o_down(1 - F(nu))))


def o_r_mul(lam, a, b, al, be):
    return o_add(o_add(o_add(lam, o_mul(abs(a), be)), o_mul(abs(b), al)), o_mul(al, be))


def o_local_matvec(A, x):
    n = len(x)
    g = o_gamma(n)
    tail = o_mul(o_mul(float(n), 2.0 ** -1074), o_add(1.0, g))
    return [o_add(o_mul(g, o_sum([o_mul(abs(a), abs(v)) for a, v in zip(row, x)])), tail) for row in A]


def o_residual_rn(A, b, x):
    out = []
    for i, row in enumerate(A):
        d = o_rn(F(row[0]) * F(x[0]))
        for a, v in zip(row[1:], x[1:]):
            d = o_rn(F(d) + F(o_rn(F(a) * F(v))))
        out.append(o_rn(F(b[i]) - F(d)))
    return out


def o_residual_bound_inf(A, b, x):
    n = len(x)
    rh = o_residual_rn(A, b, x)
    mags = [o_add(abs(b[i]), o_sum([o_mul(abs(a), abs(v)) for a, v in zip(row, x)])) for i, row in enumerate(A)]
    g = o_gamma(n + 1)
    tail = o_mul(o_mul(float(n + 1), 2.0 ** -1074), o_add(1.0, g))
    return o_add(o_add(max(abs(v) for v in rh), o_mul(g, max(mags))), tail)


# --- RM-7: canonical evaluation order and conformance vectors ------------------


def test_r_mul_canonical_order_review_example():
    """RM-7(a): the review's example. Association changes the bits and the
    verdict; draft.3 fixes left-to-right order, and both implementations agree."""
    lam, a, b, al, be = (2.3796462709189135e-17, 0.17691690118380743, -0.520179333807683,
                         0.0006039200385961945, 0.000625720304108054)
    ref = R.r_mul(lam, a, b, al, be)
    assert ref == o_r_mul(lam, a, b, al, be)
    draft2 = R.add_up(R.add_up(lam, R.add_up(R.mul_up(abs(a), be), R.mul_up(abs(b), al))), R.mul_up(al, be))
    assert draft2 != ref
    thr = HX("0x1.bde17ec04fbdcp-12")
    assert R.satisfies_le(ref, thr) and not R.satisfies_le(draft2, thr)


@pytest.mark.parametrize("seed", range(5))
def test_two_ba64_implementations_agree(seed):
    """RM-7: reference.py (hardware RN) and the exact-rational oracle produce
    the same bits for R-MUL, gamma_n, local_matvec, r_hat and the residual bound."""
    rng = random.Random(12000 + seed)
    for _ in range(60):
        args = [abs(rnd_float(rng, -60, -50)), rnd_float(rng), rnd_float(rng),
                abs(rnd_float(rng, -20, -5)), abs(rnd_float(rng, -20, -5))]
        assert R.r_mul(*args) == o_r_mul(*args)
        n = rng.randint(1, 9)
        assert R.gamma_up(n) == o_gamma(n)
        A = [[rnd_float(rng, -4, 4) for _ in range(n)] for _ in range(rng.randint(1, 3))]
        x = [rnd_float(rng, -4, 4) for _ in range(n)]
        b = [rnd_float(rng, -4, 4) for _ in range(len(A))]
        assert R.local_matvec(A, x) == o_local_matvec(A, x)
        assert R.residual_rn(A, b, x) == o_residual_rn(A, b, x)
        assert R.residual_bound_inf(A, b, x) == o_residual_bound_inf(A, b, x)


def test_residual_order_is_pinned():
    """RM-7(b): r_hat's bits depend on the order and on FMA, so Rule 7.1 fixes
    them (dot product first, increasing index, no FMA)."""
    rng = random.Random(77)
    differ_seq = differ_fma = 0
    for _ in range(300):
        A = [[rnd_float(rng, -2, 2) for _ in range(4)]]
        x = [rnd_float(rng, -2, 2) for _ in range(4)]
        b = [sum(a * v for a, v in zip(A[0], x))]
        canon = R.residual_rn(A, b, x)[0]
        seq = b[0]
        for a, v in zip(A[0], x):
            seq = seq - a * v
        fma = b[0]
        for a, v in zip(A[0], x):
            fma = math.fma(-a, v, fma)
        differ_seq += seq != canon
        differ_fma += fma != canon
    assert differ_seq > 0 and differ_fma > 0


def test_literal_up_residual_breaks_bound():
    """RM-7(c): computing r_hat with up() instead of RN breaks the
    gamma_{n+1} model; draft.3 computes r_hat in RN."""
    b, a, x = 1.0, 2.0 ** -40, 2.0 ** -40
    r = F(b) - F(a) * F(x)
    gam = 2 * F(1, 2 ** 53) / (1 - 2 * F(1, 2 ** 53))
    literal = R.up(b - R.up(a * x))
    assert abs(F(literal) - r) > gam * (F(b) + F(a) * F(x))
    rn = R.residual_rn([[a]], [b], [x])[0]
    assert abs(F(rn) - r) <= gam * (F(b) + F(a) * F(x))


def test_conformance_vectors():
    """vectors.json is current and reference.py reproduces every bit."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "vectors.json")) as f:
        data = json.load(f)
    assert data["bound_arith"] == R.BOUND_ARITH == "ba64" and data["profile"] == R.BOUND_ARITH_PROFILE == 1
    assert [v["id"] for v in data["vectors"]] == [i for i, _, _ in UV.INPUTS]
    for v, (i, fn, args) in zip(data["vectors"], UV.INPUTS):
        assert v["fn"] == fn and v["args"] == args, i
        assert UV.compute(fn, args) == v["out"], i


# --- RM-5, RC-12: flush-to-zero and denormals-are-zero ----------------------


def test_fp_environment_check():
    """Rule 7.1: the start-up check passes here, and its probes detect each
    mode BA64 forbids (checked on the exact simulator)."""
    R.check_fp_environment()
    assert R.rn_format(F(HX("0x1p-1022")) / 2, R.BINARY64, "ftz") != F(HX("0x1p-1023"))
    assert R.engine_op("*", HX("0x1p-1074"), HX("0x1p+1000"), R.BINARY64, "ftz+daz") != F(HX("0x1p-74"))
    assert R.engine_op("+", HX("0x1.8p-1023"), HX("0x1.8p-1023"), R.BINARY64, "ftz+daz") != F(HX("0x1.8p-1022"))


def test_ba64_needs_gradual_underflow():
    """RM-5: BA64 is unsound under FTZ (review's ftz.c), sound under gradual underflow."""
    a, b = HX("0x1.8p-1022"), -HX("0x1p-1022")
    exact = F(a) + F(b)  # 2^-1023, subnormal
    up_ftz = math.nextafter(float(R.rn_format(exact, R.BINARY64, "ftz")), math.inf)
    assert F(up_ftz) < exact
    assert F(R.add_up(a, b)) >= exact


def test_daz_counterexamples_binary64():
    """RM-5: the review's DAZ cases (daz.c), simulated exactly: subnormal inputs
    read as 0. The gradual and the FTZ rule both fail; DAZ modelled as an input
    R-CONVERT (lambda <= 2^emin) holds."""
    fmt = R.BINARY64
    a, b = HX("0x1p-1060"), HX("0x1p+100")
    y = float(R.engine_op("*", a, b, fmt, "ftz+daz"))
    err = abs(F(y) - F(a) * F(b))
    assert y == 0 and err == F(HX("0x1p-960"))
    assert err > F(R.r_mul(R.local_mul(y), a, b, 0.0, 0.0))
    assert err > F(R.r_mul(R.local_mul(y, fmt, "ftz"), a, b, 0.0, 0.0))
    (ar, al), (br, be) = R.daz_read(a, 0.0, fmt), R.daz_read(b, 0.0, fmt)
    assert err <= F(R.r_mul(R.local_mul(y, fmt, "ftz+daz"), ar, br, al, be))

    s = HX("0x1.8p-1023")
    y = float(R.engine_op("+", s, s, fmt, "ftz+daz"))
    err = abs(F(y) - 2 * F(s))
    assert y == 0 and err == F(HX("0x1.8p-1022"))
    assert err > F(R.r_add(R.local_add(y), 0.0, 0.0))
    assert err > F(R.r_add(R.local_add(y, fmt, "ftz"), 0.0, 0.0))
    (_, al), (_, be) = R.daz_read(s, 0.0, fmt), R.daz_read(s, 0.0, fmt)
    assert err <= F(R.r_add(R.local_add(y, fmt, "ftz+daz"), al, be))


def _read(x, alpha, fmt, mode):
    return R.daz_read(x, alpha, fmt) if mode == "ftz+daz" else (x, alpha)


@pytest.mark.parametrize("fmt", [R.BINARY16, R.BINARY64], ids=lambda f: f.name)
@pytest.mark.parametrize("mode", ["ftz", "ftz+daz"])
@pytest.mark.parametrize("tininess", ["after", "before"])
def test_flush_modes_add_mul(fmt, mode, tininess):
    """RM-5: u|y| + 2^emin per operation under FTZ, plus the DAZ input model."""
    rng = random.Random(f"{fmt.name}/{mode}/{tininess}")  # str seeds are deterministic
    needed = 0
    for _ in range(1500):
        a = rnd_fmt(rng, fmt, sub_p=0.3)
        b = rnd_fmt(rng, fmt, fmt.emin, fmt.emin + 6, 0.3) if rng.random() < 0.5 else rnd_fmt(rng, fmt, -3, 3, 0.0)
        for op in "+*":
            y = R.engine_op(op, a, b, fmt, mode, tininess)
            if not isinstance(y, F):
                continue
            yf = float(y)
            exact = F(a) + F(b) if op == "+" else F(a) * F(b)
            (ar, al), (br, be) = _read(a, 0.0, fmt, mode), _read(b, 0.0, fmt, mode)
            if op == "+":
                bound = R.r_add(R.local_add(yf, fmt, mode), al, be)
                gradual = R.local_add(yf, fmt)
            else:
                bound = R.r_mul(R.local_mul(yf, fmt, mode), ar, br, al, be)
                gradual = R.local_mul(yf, fmt)
            err = abs(F(yf) - exact)
            assert err <= F(bound)
            needed += err > F(gradual)
    assert needed > 20  # the flush terms are needed


@pytest.mark.parametrize("mode", ["ftz", "ftz+daz"])
@pytest.mark.parametrize("order", ["seq", "pairwise"])
def test_flush_modes_matvec(mode, order):
    """RM-5: n 2^emin (1 + gamma_n) covers every flush in a dot product of
    length n, in any summation tree (section 6.2 proof), plus DAZ inputs."""
    fmt = R.BINARY16
    t = float(fmt.tiny)
    rng = random.Random(4242 + len(mode) + len(order))
    needed = 0
    for it in range(500):
        n = rng.randint(2, 8)
        if it % 4 == 0:  # adversarial: partial sums land below 2^emin and flush
            row = [(2 - 2.0 ** -9) * t if j % 2 == 0 else -t for j in range(n)]
            x = [1.0] * n
        else:
            row = [rnd_fmt(rng, fmt, fmt.emin, fmt.emin + 4, 0.3) for _ in range(n)]
            x = [rnd_fmt(rng, fmt, -2, 2, 0.1) for _ in range(n)]
        y = R.engine_dot(row, x, fmt, mode, "after", order)
        if not isinstance(y, F):
            continue
        rr = [_read(a, 0.0, fmt, mode) for a in row]
        xr = [_read(v, 0.0, fmt, mode) for v in x]
        Ar, EA = [[a for a, _ in rr]], [[e for _, e in rr]]
        xv, beta = [v for v, _ in xr], [e for _, e in xr]
        Lam = R.local_matvec(Ar, xv, fmt, mode)
        bound = R.r_matvec(Lam, Ar, xv, EA, beta)[0] if mode == "ftz+daz" else Lam[0]
        err = abs(y - sum(F(a) * F(v) for a, v in zip(row, x)))
        assert err <= F(bound)
        needed += err > F(R.local_matvec([row], x, fmt)[0])
    assert needed > 20


def test_r_mul_underflow_needs_eta_binary32():
    """RM-11: for a binary32 engine eta = 2^-150 is not subsumed by BA64, so a
    rule without it fails (kills the local_mul-without-eta mutant)."""
    fmt = R.BINARY32
    a, b = HX("0x1p-75"), 3 * HX("0x1p-76")
    y = float(R.engine_op("*", a, b, fmt))
    err = abs(F(y) - F(a) * F(b))
    assert y == HX("0x1p-149") and err == F(1, 2 ** 151)
    assert err > F(R.mul_up(float(fmt.u), abs(y)))
    assert err <= F(R.local_mul(y, fmt))
    rng = random.Random(31)
    needed = 0
    for _ in range(3000):
        a = rnd_fmt(rng, fmt, -80, -60, 0.0)
        b = rnd_fmt(rng, fmt, -80, -60, 0.0)
        y = R.engine_op("*", a, b, fmt)
        err = abs(y - F(a) * F(b))
        assert err <= F(R.local_mul(float(y), fmt))
        needed += err > F(R.mul_up(float(fmt.u), abs(float(y))))
    assert needed > 100


@pytest.mark.parametrize("fmt", [R.BINARY32, R.BINARY16, R.BFLOAT16], ids=lambda f: f.name)
def test_local_errors_narrow_formats(fmt):
    """Section 6.2 under gradual underflow, for narrower engine formats
    (exact simulation of each operation)."""
    rng = random.Random(len(fmt.name) * 1000 + fmt.p)
    for _ in range(800):
        a = rnd_fmt(rng, fmt, fmt.emin, fmt.emin + 30, 0.2)
        b = rnd_fmt(rng, fmt, -10, 10, 0.1)
        for op in "+*":
            y = R.engine_op(op, a, b, fmt)
            if not isinstance(y, F):
                continue
            exact = F(a) + F(b) if op == "+" else F(a) * F(b)
            lam = R.local_add(float(y), fmt) if op == "+" else R.local_mul(float(y), fmt)
            assert abs(y - exact) <= F(lam)
    for _ in range(150):
        n = rng.randint(2, 12)
        row = [rnd_fmt(rng, fmt, -6, 6, 0.0) for _ in range(n)]
        x = [rnd_fmt(rng, fmt, -6, 6, 0.0) for _ in range(n)]
        for order in ("seq", "pairwise"):
            y = R.engine_dot(row, x, fmt, order=order)
            if isinstance(y, F):
                assert abs(y - sum(F(a) * F(v) for a, v in zip(row, x))) <= F(R.local_matvec([row], x, fmt)[0])


# --- RM-14, RC-15: NaN conventions; overflow (RM-11) ------------------------------


def test_nan_conventions():
    """RM-14: 0*(+inf) = 0 for an exact zero factor; NaN in an upper bound is
    +inf; a NaN lower bound makes the rule inapplicable; NaN never satisfies."""
    b = R.r_mul(0.0, 1.0, 0.0, math.inf, 0.0)  # b_hat = b* = 0 exactly: true error 0
    assert math.isfinite(b) and b >= 0
    assert R.r_mul(0.0, 1.0, 0.0, math.inf, 0.5) == math.inf
    assert R.mul_up(0.0, math.inf) == R.up(0.0) == R.mul_up(0.0, 1.0)
    assert R.add_up(math.inf, -math.inf) == math.inf
    assert R.sub_up(math.inf, math.inf) == math.inf
    assert R.div_up(math.inf, math.inf) == math.inf
    assert R.up(math.nan) == math.inf and R.sqrt_up(math.nan) == math.inf
    for f, args in [(R.down, (math.nan,)), (R.mul_down, (0.0, math.inf)), (R.sub_down, (math.inf, math.inf)),
                    (R.sqrt_down, (math.nan,)), (R.div_up, (1.0, math.nan))]:
        with pytest.raises(R.Inapplicable):
            f(*args)
    assert not R.satisfies_le(math.nan, 1.0)


def test_overflow():
    """Rule 7.1: overflow to +inf in an upper bound is sound; a needed-positive
    lower bound that is not positive makes the rule inapplicable."""
    big = HX("0x1.fffffffffffffp+1023")
    assert R.add_up(big, big) == math.inf and R.mul_up(1e300, 1e300) == math.inf
    assert R.sum_up([big, big, 1.0]) == math.inf
    assert R.const_up(F(10) ** 400) == math.inf and R.const_down(-F(10) ** 400) == -math.inf
    with pytest.raises(R.Inapplicable):
        R.div_up(1.0, R.sub_down(1.0, 1.0))
    with pytest.raises(R.Inapplicable):
        R.solve_forward_bound_inf(2.0, 1e-16, 0.5, 0.0, [1.0])
    with pytest.raises(R.Inapplicable):
        R.c5a(1.0, 3.0)
    with pytest.raises(R.Inapplicable):
        R.gamma_up(2 ** 53)


# --- RM-10: down(sqrt), constants, erfc table ------------------------------------


def test_sqrt_down_and_l2_lower_bound():
    """RM-10: down(sqrt x) = nextDown(RN(sqrt x)) is needed: RN(sqrt x) is
    above sqrt x for many x, so an l2 lower bound needs the nextDown."""
    rng = random.Random(55)
    above = 0
    for _ in range(3000):
        x = abs(rnd_float(rng, -40, 40))
        s = R.sqrt_down(x)
        assert F(s) * F(s) <= F(x) and F(R.sqrt_up(x)) ** 2 >= F(x)
        above += F(math.sqrt(x)) ** 2 > F(x)
        v = [rnd_float(rng, -5, 5) for _ in range(rng.randint(1, 6))]
        lo, hi = R.norm_down(v, "l2"), R.norm_up(v, "l2")
        sq = sum(F(t) ** 2 for t in v)
        assert (lo <= 0 or F(lo) ** 2 <= sq) and F(hi) ** 2 >= sq
        assert F(R.norm_down(v, "l1")) <= sum(abs(F(t)) for t in v) <= F(R.norm_up(v, "l1"))
    assert above > 500
    assert R.sqrt_down(-1e-300) == R.down(0.0)


def test_constants_ru_rd():
    """RM-10: constants enter as RU(c) in upper bounds and RD(c) in lower ones."""
    assert R.const_up(F(1, 2 ** 1075)) == R.ETA64_UP == HX("0x1p-1074")
    assert R.const_down(F(1, 2 ** 1075)) == 0.0
    for c in [F(1, 3), F(2, 3), F(-1, 3), F(1, 10), F(7), F(10) ** 30 + 1, F(1, 2 ** 1080) * 3]:
        u, d = R.const_up(c), R.const_down(c)
        assert F(d) <= c <= F(u)
        assert F(math.nextafter(u, -math.inf)) < c < F(math.nextafter(d, math.inf)) or F(u) == c == F(d)
    assert R.const_up(F(1)) == 1.0 == R.const_down(F(1))


def test_erfc_table_certified():
    """RM-10: the C9b table equals its exact computation (erfc_table.py) and
    each entry is the least binary64 >= erfc(k/sqrt 2)."""
    assert ET.table() == R.ERFC_K_SQRT2_UP
    assert sorted(R.ERFC_K_SQRT2_UP) == list(range(1, 9))
    for k, v in R.ERFC_K_SQRT2_UP.items():
        lo, hi = ET.erfc_bracket(k)
        assert hi - lo < hi * F(1, 2 ** 300)
        assert F(v) >= hi and F(math.nextafter(v, -math.inf)) < lo
    p_lo, p_hi = ET.pi_bracket()
    assert F(314159265358979, 10 ** 14) < p_lo < p_hi < F(314159265358980, 10 ** 14)


# --- Section 5 rows (RM-3, RM-11) ------------------------------------------------


def _exact_norm_ok(e, nu, c) -> bool:
    if nu == "max":
        return max(abs(F(v)) for v in e) <= F(c)
    if nu == "l1":
        return sum(abs(F(v)) for v in e) <= F(c)
    return sum(F(v) ** 2 for v in e) <= F(c) ** 2


@pytest.mark.parametrize("seed", range(5))
def test_c3_all_pairs(seed):
    """C3 for all nine norm pairs, exact; plus a tight case per pair."""
    rng = random.Random(9000 + seed)
    for _ in range(150):
        m = rng.randint(1, 20)
        e = [rnd_float(rng, -20, 0) for _ in range(m)]
        eps = {"max": max(abs(v) for v in e), "l1": R.const_up(sum(abs(F(v)) for v in e)),
               "l2": R.sqrt_up(R.const_up(sum(F(v) ** 2 for v in e)))}
        for a in NORMS:
            for b in NORMS:
                assert _exact_norm_ok(e, b, R.c3(eps[a], a, b, m)), (a, b)
    m, t = 16, 0.5  # all-equal vector: the constants sqrt(m) and m of Lemma 2.3 are attained
    exact = {"max": F(t), "l1": m * F(t), "l2": 4 * F(t)}
    for a, b in [("max", "l2"), ("l2", "l1"), ("max", "l1"), ("max", "max"), ("l1", "l1"), ("l2", "l2")]:
        c = F(R.c3(float(exact[a]), a, b, m))
        assert exact[b] <= c <= exact[b] * (1 + F(1, 2 ** 40)), (a, b)


def test_c4a_restricted_to_abs():
    """RM-3: C4a is unsound for rel (review's counterexample); abs and
    prob.abs are fine; rel goes through C5a first."""
    vstar, e = [F(1), F(0)], [F(0), F(1, 2)]
    assert max(map(abs, e)) <= F(1, 2) * max(map(abs, vstar))  # tensor rel(1/2) holds
    assert not all(abs(e[i]) <= F(1, 2) * abs(vstar[i]) for i in range(2))  # per-element rel fails
    with pytest.raises(R.Inapplicable):
        R.c4a("rel", 0.5, 2)
    with pytest.raises(R.Inapplicable):
        R.c4a("prob.rel", 0.5, 2)
    vhat = [float(vstar[i] + e[i]) for i in range(2)]
    eps_abs = R.c5a(0.5, R.norm_up(vhat, "max"))  # C5a, then C4a
    assert all(abs(e[i]) <= F(x) for i, x in enumerate(R.c4a("abs", eps_abs, 2)))
    # prob.abs: delta and scope unchanged. Space: with prob 1/10 the l2 granule bound fails.
    space = [(F(9, 10), [F(1, 4), F(-1, 4)]), (F(1, 10), [F(3), F(0)])]
    eps_g = math.sqrt(0.125) * (1 + 1e-15)  # >= l2 of the first outcome
    per_elem = R.c4a("prob.abs", eps_g, 2)
    for i in range(2):
        assert prob(space, lambda w: abs(w[i]) <= F(per_elem[i])) >= 1 - F(1, 10)


def test_c4b_restricted():
    """RM-3: C4b is unsound for scope each (review's counterexample); scope
    each goes through C7b first. abs and prob joint are fine, in each norm."""
    d = F(1, 10)
    space = [(d, (1, 0)), (d, (0, 1)), (1 - 2 * d, (0, 0))]  # |e_i| per outcome
    for i in range(2):
        assert prob(space, lambda w: w[i] <= F(1, 2)) == 1 - d  # each: delta = 1/10
    assert prob(space, lambda w: max(w) <= F(1, 2)) == F(4, 5)  # not 9/10
    with pytest.raises(R.Inapplicable):
        R.c4b("prob.abs", [0.5, 0.5], "max", scope="each")
    with pytest.raises(R.Inapplicable):
        R.c4b("rel", [0.5, 0.5], "max")
    joint = R.c7b(float(d), 2)
    assert prob(space, lambda w: max(w) <= F(R.c4b("prob.abs", [0.5, 0.5], "max", "joint"))) >= 1 - F(joint)
    rng = random.Random(14)
    for _ in range(500):
        eps = [abs(rnd_float(rng, -10, 0)) for _ in range(rng.randint(1, 10))]
        e = [F(x) * F(rng.uniform(-1, 1)) for x in eps]
        assert max(abs(v) for v in e) <= F(R.c4b("abs", eps, "max"))
        assert sum(abs(v) for v in e) <= F(R.c4b("abs", eps, "l1"))
        assert sum(v * v for v in e) <= F(R.c4b("abs", eps, "l2")) ** 2
    eps = [0.25] * 9  # tight: errors at the corners
    assert F(R.c4b("abs", eps, "l1")) <= F(9, 4) * (1 + F(1, 2 ** 45))
    assert F(R.c4b("abs", eps, "l2")) <= F(3, 4) * (1 + F(1, 2 ** 45))


def test_c5_prob_rel_and_l2():
    """C5a for prob.rel keeps delta and scope; C5b with an l2 granule uses the
    l2 lower bound (down(sqrt))."""
    rng = random.Random(15)
    for _ in range(400):
        m = rng.randint(1, 8)
        vref = [F(rnd_float(rng, -3, 3)) for _ in range(m)]
        e = [F(rnd_float(rng, -30, -8)) for _ in range(m)]
        vhat = [float(vref[i] + e[i]) for i in range(m)]
        err = [F(vhat[i]) - vref[i] for i in range(m)]
        eps = R.sqrt_up(R.const_up(sum(t * t for t in err)))  # abs, l2
        rel = R.c5b(eps, R.norm_down(vhat, "l2"))
        assert sum(t * t for t in err) <= F(rel) ** 2 * sum(t * t for t in vref)
        r_exact = (sum(t * t for t in err) / sum(t * t for t in vref))
        r_up = R.sqrt_up(R.const_up(r_exact))
        if r_up < 1:  # rel -> abs (C5a), same event, so prob.rel -> prob.abs keeps delta
            a = R.c5a(r_up, R.norm_up(vhat, "l2"))
            assert sum(t * t for t in err) <= F(a) ** 2


def test_c6_c7_c8_exact():
    """C6, C7a, C7b (tight: disjoint failure events) and C8 on a finite space."""
    G, d = 7, F(1, 64)
    space = [(d, g) for g in range(G)] + [(1 - G * d, None)]  # outcome g: granule g fails
    holds = lambda w, g: w != g  # noqa: E731
    for g in range(G):
        assert prob(space, lambda w: holds(w, g)) == 1 - d  # scope each, delta
    p_joint = prob(space, lambda w: all(holds(w, g) for g in range(G)))
    dj = R.c7b(float(d), G)
    assert p_joint >= 1 - F(dj) and p_joint == 1 - G * d  # union bound is tight here
    assert F(dj) <= G * d * (1 + F(1, 2 ** 45))
    assert prob(space, lambda w: holds(w, 0)) >= p_joint  # C7a
    assert 1 - F(R.add_up(dj, 0.5)) <= p_joint  # C8: a larger delta still holds


def test_c9a_chebyshev_exact():
    """C9a: three-point errors attain Chebyshev's bound, so delta = 1/k^2 is
    tight; mean offsets up to mu are covered."""
    for p, a, k in [(F(1, 8), F(1), 1.99), (F(1, 50), F(1), 4.99), (F(1, 2), F(1), 0.999)]:
        var = 2 * p * a * a
        sigma = R.sqrt_up(R.const_up(var))
        for m in (F(0), F(1, 16)):
            space = [(p, m - a), (p, m + a), (1 - 2 * p, m)]
            mu = float(abs(m))
            assert abs(sum(q * w for q, w in space)) <= F(mu)
            eps, delta = R.c9a(mu, sigma, k)
            pr = prob(space, lambda w: abs(w) <= F(eps))
            assert pr >= 1 - F(delta)
            if m == 0:
                assert 1 - F(delta) > pr - F(1, 100)  # centred: tight to within 1/100


def test_c9b_rounded_gaussian():
    """RM-13: a rounded Gaussian breaks erfc when sigma is the rounded error's
    sd; draft.3's C9b (pre-rounding sigma, plus the rounding lambda) holds.
    Units: 1 ulp. Probabilities via math.erfc; the margins are large."""
    Phi = lambda t: 0.5 * math.erfc(-t / math.sqrt(2))  # noqa: E731
    s = 0.3  # pre-rounding sd, in ulps; e = RN(Z): |e| = j iff |Z| in [j - 1/2, j + 1/2)
    p1, p2 = 2 * (1 - Phi(0.5 / s)), 2 * (1 - Phi(1.5 / s))
    sd_rounded = math.sqrt((p1 - p2) + 4 * p2)
    for k in (2, 3):
        tail_draft2 = p1 if k * sd_rounded < 1 else p2  # P[|e| > k sd_rounded]
        assert tail_draft2 > 2 * R.ERFC_K_SQRT2_UP[k]
        eps, delta, der = R.c9b(0.0, s, k, 0.5)
        j = math.floor(eps) + 1  # P[|e| > eps] = P[|e| >= j] = P[|Z| >= j - 1/2]
        assert 2 * (1 - Phi((j - 0.5) / s)) <= delta and der == "modelled"
    with pytest.raises(R.Inapplicable):
        R.c9b(0.0, 1.0, 9, 0.0)


# --- Rule 6.3 (RM-2) -------------------------------------------------------------


def test_rule63_prob_needs_delta_sum():
    """RM-2: the conjunction of two prob bounds holds only with delta1 + delta2
    (review's counterexample: exactly 4/5, not 9/10)."""
    d = F(1, 10)
    space = [(d, (1, 0)), (d, (0, 1)), (1 - 2 * d, (0, 0))]  # |e| per granule
    eps, delta = R.conjunction("prob.abs", [0.0, math.inf], [math.inf, 0.0], float(d), float(d))
    p = prob(space, lambda w: all(w[g] <= F(eps[g]) for g in range(2)))
    assert eps == [0.0, 0.0] and p == F(4, 5)
    assert p >= 1 - F(delta) and F(delta) <= 2 * d * (1 + F(1, 2 ** 45))
    assert p < 1 - d  # keeping one delta would claim 9/10
    with pytest.raises(R.Inapplicable):
        R.conjunction("prob.abs", [1.0], [1.0], 0.1, 0.1, scope="each")


def test_rule63_deterministic():
    rng = random.Random(63)
    for _ in range(300):
        e = [F(rnd_float(rng, -10, 0)) for _ in range(5)]
        b1 = [R.const_up(abs(v) * F(rng.uniform(1, 3))) for v in e]
        b2 = [R.const_up(abs(v) * F(rng.uniform(1, 3))) for v in e]
        eps, delta = R.conjunction("abs", b1, b2)
        assert delta == 0.0 and all(abs(e[g]) <= F(eps[g]) for g in range(5))


# --- R-PROB, R-PROB-IND (RM-11, RM-15) --------------------------------------------


def test_r_prob_union_exact():
    """R-PROB with R-ADD: input and local failure events disjoint, so the
    result holds with probability exactly 1 - sum(delta)."""
    da, db, dl = F(1, 50), F(1, 80), F(1, 200)
    # outcome: (a_hat, b_hat, extra local error); references a* = b* = 0
    space = [(da, (10, 0, 0)), (db, (0, 10, 0)), (dl, (0, 0, 10)), (1 - da - db - dl, (F(1, 2), F(-1, 2), 0))]
    alpha = beta = lam = 1.0
    bound = R.r_add(lam, alpha, beta)
    p = prob(space, lambda w: abs(w[0] + w[1] + w[2]) <= F(bound))
    delta = R.r_prob_delta([float(da), float(db), float(dl)])
    assert p >= 1 - F(delta) and p == 1 - (da + db + dl)
    assert F(delta) <= (da + db + dl) * (1 + F(1, 2 ** 45))


def test_r_prob_ind_needs_independence():
    """R-PROB-IND is exact for independent events and unsound for disjoint
    ones, which is why it needs disjoint noise-source sets and is modelled."""
    ds = [F(1, 20), F(1, 30), F(1, 40)]
    delta = R.r_prob_ind_delta([float(d) for d in ds])
    p_ind = (1 - ds[0]) * (1 - ds[1]) * (1 - ds[2])
    assert p_ind >= 1 - F(delta) and 1 - F(delta) >= p_ind - F(1, 2 ** 45)
    p_disjoint = 1 - sum(ds)
    assert p_disjoint < 1 - F(delta)
    assert p_disjoint >= 1 - F(R.r_prob_delta([float(d) for d in ds]))


# --- R-MOMENTS (RM-4, RC-14, RM-16) -----------------------------------------------


def _moments(space, f):
    m = sum(q * f(w) for q, w in space)
    v = sum(q * (f(w) - m) ** 2 for q, w in space)
    return m, v


def test_r_moments_output_corr_any():
    """RM-4: the review's counterexample. y = Cx with C = [[1,1],[1,1]] and
    independent x: each y_i is right, but y's errors are correlated, so a
    second R-MOMENTS on y must use the general (Minkowski) formula."""
    space = [(F(1, 4), (sx, sy)) for sx in (-1, 1) for sy in (-1, 1)]  # independent, var 1
    y = R.r_moments([1.0, 1.0], [0.0, 0.0], [1.0, 1.0], uncorrelated="within-value")
    assert y["corr"] == "any" and y["family"] == "any"
    assert F(y["sigma"]) ** 2 >= 2
    _, var_z = _moments(space, lambda w: 2 * (w[0] + w[1]))  # z = y1 + y2
    z = R.r_moments([1.0, 1.0], [y["mu"]] * 2, [y["sigma"]] * 2)  # corr any -> Minkowski
    assert F(z["sigma"]) ** 2 >= var_z == 8
    wrong = R.r_moments([1.0, 1.0], [y["mu"]] * 2, [y["sigma"]] * 2, uncorrelated="within-value")
    assert F(wrong["sigma"]) ** 2 < var_z  # sqrt(4) = 2 < 2.83


@pytest.mark.parametrize("seed", range(5))
def test_r_moments_exact_discrete(seed):
    """R-MOMENTS on random finite spaces: correlated inputs (Minkowski),
    independent inputs, and a local error bounded for every outcome."""
    rng = random.Random(16000 + seed)
    for _ in range(60):
        n = rng.randint(1, 3)
        c = [float(rng.randint(-4, 4)) / 2 for _ in range(n)]
        L = float(F(rng.randint(0, 3), 8))
        # correlated: one joint space
        space = [(F(1, 4), ([F(rng.randint(-8, 8), 4) for _ in range(n)], F(rng.randint(-8, 8), 32) * F(L)))
                 for _ in range(4)]
        mus, sds = [], []
        for j in range(n):
            m, v = _moments(space, lambda w: w[0][j])
            mus.append(R.const_up(abs(m)))
            sds.append(R.sqrt_up(R.const_up(v)))
        out = R.r_moments(c, mus, sds, L=L)
        m, v = _moments(space, lambda w: sum(F(c[j]) * w[0][j] for j in range(n)) + w[1])
        assert abs(m) <= F(out["mu"]) and v <= F(out["sigma"]) ** 2
        # independent elements of one value: product space
        marg = [[F(rng.randint(-8, 8), 4) for _ in range(2)] for _ in range(n)]
        prod_space = [(F(1, 2 ** n), [marg[j][(b >> j) & 1] for j in range(n)]) for b in range(2 ** n)]
        mus, sds = [], []
        for j in range(n):
            m, v = _moments(prod_space, lambda w: w[j])
            mus.append(R.const_up(abs(m)))
            sds.append(R.sqrt_up(R.const_up(v)))
        out = R.r_moments(c, mus, sds, uncorrelated="within-value")
        m, v = _moments(prod_space, lambda w: sum(F(c[j]) * w[j] for j in range(n)))
        assert abs(m) <= F(out["mu"]) and v <= F(out["sigma"]) ** 2


def test_r_moments_local_error_minkowski():
    """RM-4, RM-16: a local error that moves with the inherited error needs
    Minkowski (root-sum-square is unsound, hence modelled), and its bound
    must hold for every outcome, not just the realized one."""
    s, L = F(1), F(1, 2)
    space = [(F(1, 2), (s, L)), (F(1, 2), (-s, -L))]  # lambda has the sign of e_inh
    m, v = _moments(space, lambda w: w[0] + w[1])
    mink = R.r_moments([1.0], [0.0], [float(s)], L=float(L))
    rss = R.r_moments([1.0], [0.0], [float(s)], L=float(L), local_independent=True)
    assert v <= F(mink["sigma"]) ** 2 and abs(m) <= F(mink["mu"])
    assert v > F(rss["sigma"]) ** 2 and rss["derivation_cap"] == "modelled"
    # realized-value local bound: y in {1, 2^40}, lambda = u*y. u*|y_realized| at y = 1 is
    # below E[lambda]; the sup over outcomes (a-priori magnitude 2^40) is not.
    u = F(1, 2 ** 53)
    space = [(F(1, 2), F(1)), (F(1, 2), F(2) ** 40)]
    e_lam = sum(q * u * y for q, y in space)
    assert e_lam > F(R.mul_up(float(u), 1.0))
    L_sup = R.mul_up(float(u), 2.0 ** 40)
    out = R.r_moments([1.0], [0.0], [0.0], L=L_sup)
    m, v = _moments(space, lambda y: u * y)
    assert abs(m) <= F(out["mu"]) and v <= F(out["sigma"]) ** 2


# --- R-MATVEC normwise, entrywise-to-induced (RM-11) ---------------------------


@pytest.mark.parametrize("seed", range(5))
def test_r_matvec_normwise(seed):
    rng = random.Random(17000 + seed)
    for _ in range(40):
        m, n = rng.randint(1, 5), rng.randint(1, 12)
        A_ref = [[F(rnd_float(rng, -3, 3)) for _ in range(n)] for _ in range(m)]
        x_ref = [F(rnd_float(rng, -3, 3)) for _ in range(n)]
        eps_e, eps_x = abs(rnd_float(rng, -30, -10)), abs(rnd_float(rng, -30, -10))
        A_hat = [[perturb(rng, A_ref[i][j], eps_e) for j in range(n)] for i in range(m)]
        x_hat = [perturb(rng, x_ref[j], eps_x) for j in range(n)]
        if any(v is None for r in A_hat for v in r) or any(v is None for v in x_hat):
            continue
        y = (np.array(A_hat) @ np.array(x_hat)).tolist()
        Lam = R.local_matvec(A_hat, x_hat)
        err = [F(y[i]) - sum(A_ref[i][j] * x_ref[j] for j in range(n)) for i in range(m)]
        # infinity norm: entrywise max bound -> induced (n eps)
        dA_inf = max(sum(abs(F(A_hat[i][j]) - A_ref[i][j]) for j in range(n)) for i in range(m))
        eA = R.entrywise_to_induced_inf("max", eps_e, n)
        assert dA_inf <= F(eA)
        beta_inf = R.const_up(max(abs(F(x_hat[j]) - x_ref[j]) for j in range(n)))
        assert max(abs(t) for t in err) <= F(R.r_matvec_norm_inf(Lam, A_hat, x_hat, eA, beta_inf))
        # 2-norm with a Frobenius bound
        fro = R.sqrt_up(R.const_up(sum((F(A_hat[i][j]) - A_ref[i][j]) ** 2 for i in range(m) for j in range(n))))
        beta2 = R.sqrt_up(R.const_up(sum((F(x_hat[j]) - x_ref[j]) ** 2 for j in range(n))))
        assert sum(t * t for t in err) <= F(R.r_matvec_norm_2(Lam, A_hat, x_hat, fro, beta2)) ** 2
    # tight: 1x1, A* = 1 - eps, x* = 1 - beta, y = 1 exactly
    e = 2.0 ** -10
    bound = R.r_matvec_norm_inf([0.0], [[1.0]], [1.0], e, e)
    true = 1 - (1 - F(e)) * (1 - F(e))
    assert true <= F(bound) <= true * (1 + F(1, 2 ** 8))


def test_entrywise_to_induced_tight():
    """||dA||_inf <= n eps (max), sqrt(n) eps (Frobenius), eps (l1); a row of
    n equal entries attains all three."""
    n, t = 9, 2.0 ** -20
    dA = [[t] * n, [0.0] * n]
    induced = max(sum(abs(F(v)) for v in row) for row in dA)  # n t
    eps = {"max": t, "l2": 3 * t, "l1": n * t}  # exact entrywise norms of dA (sqrt(9) = 3)
    for norm, e in eps.items():
        c = F(R.entrywise_to_induced_inf(norm, e, n))
        assert induced <= c <= induced * (1 + F(1, 2 ** 45)), norm


# --- R-CONVERT (RM-8, RM-9) ---------------------------------------------------------


def test_r_convert_saturation_e4m3():
    """RM-8: saturating E4M3 maps 1000 to 448; u|y| + eta = 28 is no bound.
    The converter's check |x| < max + ulp/2 gives lambda = +inf."""
    x = 1000.0
    y = R.rn_format(F(x), R.E4M3)
    assert y == 448
    err = abs(y - F(x))
    assert err == 552 and err > F(R.add_up(R.mul_up(float(R.E4M3.u), 448.0), float(R.E4M3.eta)))
    assert R.convert_local(x, 448.0, R.E4M3) == math.inf
    assert R.convert_local(463.0, 448.0, R.E4M3) < math.inf


@pytest.mark.parametrize("fmt", [R.BINARY32, R.BINARY16, R.BFLOAT16, R.E4M3], ids=lambda f: f.name)
def test_r_convert_exact(fmt):
    """R-CONVERT round-to-nearest, exact, over the whole range (subnormal,
    normal, near the overflow threshold, beyond it), composed with an input bound."""
    rng = random.Random(fmt.p * 7 + fmt.emax)
    thr = fmt.overflow_threshold
    for _ in range(1500):
        r = rng.random()
        if r < 0.2:
            x = float(thr) * rng.uniform(0.9, 1.1)
        elif r < 0.4:
            x = float(fmt.tiny) * rng.uniform(0, 2)
        else:
            x = math.ldexp(rng.uniform(0.5, 1), rng.randint(fmt.emin - fmt.p, fmt.emax + 1))
        x = rng.choice([-1, 1]) * x
        y = R.rn_format(F(x), fmt)
        lam = R.convert_local(x, float(y), fmt)
        if not isinstance(y, F) or abs(y) == fmt.max_finite and abs(F(x)) >= thr:
            assert lam == math.inf
            continue
        assert lam < math.inf and abs(y - F(x)) <= F(lam)
        alpha = abs(rnd_float(rng, -20, -5))
        x_ref = F(x) + F(alpha) * F(rng.uniform(-1, 1))
        assert abs(y - x_ref) <= F(R.add_up(lam, alpha))


def test_quantizer_counterexample():
    """RM-9: q = round(fl(x/s)) can miss by more than s/2 (review: 0.5000000000000326 s);
    the floating-point quantizer's lambda covers it; the exact quantizer meets s/2."""
    x, s = -240.2064368806036, 0.460606782129633
    q = round(x / s)
    err = abs(F(q) * F(s) - F(x))
    assert q == -522 and err > F(s) / 2
    assert err <= F(R.quantize_local(x, s, "binary64"))
    qe = round(F(x) / F(s))
    assert abs(F(qe) * F(s) - F(x)) <= F(R.quantize_local(x, s, "exact")) and qe != q


def test_quantizer_random():
    rng = random.Random(19)
    beyond = 0
    for _ in range(20000):
        s = math.ldexp(rng.uniform(1, 2), rng.randint(-10, 0))
        k = rng.randint(-1000, 1000)
        x = (k + 0.5) * s
        x = math.nextafter(x, rng.choice([-math.inf, math.inf]))
        q = round(x / s)
        err = abs(F(q) * F(s) - F(x))
        assert err <= F(R.quantize_local(x, s, "binary64"))
        y = q * s  # dequantized in binary64
        assert abs(F(y) - F(x)) <= F(R.quantize_local(x, s, "binary64", y_hat=y))
        qe = round(F(x) / F(s))
        assert abs(F(qe) * F(s) - F(x)) <= F(R.quantize_local(x, s, "exact"))
        beyond += err > F(s) / 2
    assert beyond > 0


# --- Linear solve: make each factor matter (RM-11, RM-12) --------------------------


def test_inverse_bound_theta_near_one():
    """RM-11: a deliberately poor R (0.1 A^-1) gives theta = 0.9; then
    ||R||/(1 - theta) is within a hair of ||A^-1||, so dropping or halving
    the 1/(1 - theta) factor is unsound."""
    g = np.random.default_rng(1)
    A = (np.eye(3) * 4 + g.standard_normal((3, 3))).tolist()
    Ainv = R.frac_inv([[F(v) for v in r] for r in A])
    true = max(sum(abs(v) for v in r) for r in Ainv)
    Rm = (0.1 * np.linalg.inv(np.array(A))).tolist()
    theta = R.inv_theta_inf(A, Rm)
    exact_theta = max(sum(abs(F(int(i == j)) - sum(F(Rm[i][k]) * F(A[k][j]) for k in range(3))) for j in range(3))
                      for i in range(3))
    assert F(theta) >= exact_theta and 0.89 < theta < 0.91
    b = R.inv_norm_bound_certified_inf(A, Rm)
    assert true <= F(b) <= true * (1 + F(1, 2 ** 30))


def _solve_bound_1x1(a_hat, b_hat, x_hat, eps_A, eps_b):
    inv_up = R.inv_norm_bound_certified_inf([[a_hat]], [[1.0 / a_hat]])
    r_up = R.residual_bound_inf([[a_hat]], [b_hat], [x_hat])
    return R.solve_forward_bound_inf(inv_up, r_up, eps_A, eps_b, [x_hat])


def test_theorem61_each_factor_attained():
    """RM-11: exact 1x1 cases where Theorem 6.1 is attained, one per term:
    the denominator with ||A^-1|| eps_A = 0.9, eps_b, and ||r||."""
    # A_hat = 1, A* = 0.1 (eps_A = 0.9), b = 1, x_hat = 1: x* = 10, error 9 = 10 * 0.9
    err = abs(F(1) - F(1) / (1 - F(0.9)))
    fb = _solve_bound_1x1(1.0, 1.0, 1.0, 0.9, 0.0)
    assert err <= F(fb) <= err * (1 + F(1, 2 ** 40))
    # A exact, b* = 1 - eps_b: x* = 0.75, error 0.25 = eps_b
    fb = _solve_bound_1x1(1.0, 1.0, 1.0, 0.0, 0.25)
    assert F(1, 4) <= F(fb) <= F(1, 4) * (1 + F(1, 2 ** 40))
    # exact data, inaccurate x_hat: A = 2, b = 1, x_hat = 0.75: r = -0.5, error 0.25 = ||A^-1|| ||r||
    fb = _solve_bound_1x1(2.0, 1.0, 0.75, 0.0, 0.0)
    assert F(1, 4) <= F(fb) <= F(1, 4) * (1 + F(1, 2 ** 40))


def test_theorem61_adversarial_2x2():
    """Theorem 6.1 with ||A^-1|| eps_A up to 0.99 and a rank-one perturbation
    aligned to maximize the error (after the review's thm61.py), exact."""
    rng = random.Random(61)
    worst = F(0)
    for _ in range(300):
        Ah = [[float(rng.randint(-20, 20)) for _ in range(2)] for _ in range(2)]
        if Ah[0][0] * Ah[1][1] - Ah[0][1] * Ah[1][0] == 0:
            continue
        Ai = R.frac_inv([[F(v) for v in r] for r in Ah])
        nAi = max(sum(abs(v) for v in r) for r in Ai)
        eps_A = R.const_up(F(rng.randint(50, 99), 100) / nAi)
        s = [rng.choice([-1, 1]) for _ in range(4)]
        dA = [[s[2 * i + j] * F(eps_A) / 2 for j in range(2)] for i in range(2)]
        As = [[F(Ah[i][j]) - dA[i][j] for j in range(2)] for i in range(2)]
        if As[0][0] * As[1][1] - As[0][1] * As[1][0] == 0:
            continue
        bs = [F(rng.randint(-9, 9)) for _ in range(2)]
        bh = [float(v) for v in bs]
        xh = [float(v) + rng.uniform(-0.1, 0.1) for v in R.frac_solve([[F(v) for v in r] for r in Ah], [F(v) for v in bh])]
        xs = R.frac_solve(As, bs)
        try:
            inv_up = R.inv_norm_bound_certified_inf(Ah, np.linalg.inv(np.array(Ah)).tolist())
            fb = R.solve_forward_bound_inf(inv_up, R.residual_bound_inf(Ah, bh, xh), eps_A, 0.0, xh)
        except R.Inapplicable:
            continue
        err = max(abs(F(xh[i]) - xs[i]) for i in range(2))
        assert err <= F(fb)
        worst = max(worst, err / F(fb))
    assert worst > F(1, 2)  # the cases come close to the bound


def test_backward_error_tight_and_attained():
    """RM-11: with an inaccurate x_hat the residual dominates, so the BA64
    backward-error bound is within 1e-6 of the exact eta (kills halving).
    Theorem 6.2's minimum is attained by the rank-one perturbation."""
    rng = random.Random(62)
    for _ in range(100):
        n = rng.randint(2, 5)
        A = make_matrix(rng, n, rng.uniform(0, 4)).tolist()
        b = [rnd_float(rng, -2, 2) for _ in range(n)]
        x = [v + rng.uniform(-1e-3, 1e-3) for v in np.linalg.solve(np.array(A), np.array(b)).tolist()]
        r = [F(b[i]) - sum(F(A[i][j]) * F(x[j]) for j in range(n)) for i in range(n)]
        rn = max(abs(v) for v in r)
        an = max(sum(abs(F(v)) for v in row) for row in A)
        xn, bn = max(abs(F(v)) for v in x), max(abs(F(v)) for v in b)
        D = an * xn + bn
        eta = rn / D
        bound = F(R.backward_error_inf(A, b, x, R.residual_bound_inf(A, b, x)))
        assert eta <= bound <= eta * (1 + F(1, 10 ** 6))
        k = max(range(n), key=lambda j: abs(F(x[j])))
        z = [F(0)] * n
        z[k] = F(1) if x[k] > 0 else F(-1)  # dual of x in the infinity norm
        dA = [[an / D * r[i] * z[j] for j in range(n)] for i in range(n)]
        db = [-bn / D * r[i] for i in range(n)]
        for i in range(n):
            assert sum((F(A[i][j]) + dA[i][j]) * F(x[j]) for j in range(n)) == F(b[i]) + db[i]
        assert max(sum(abs(v) for v in row) for row in dA) == eta * an
        assert max(abs(v) for v in db) == eta * bn


def test_residual_underflow_term_needed():
    """RM-12: products just below 2^-1075 round to 0, so r_hat = 0 while
    ||r|| = 8 * 2^-1075 (1 - 2^-52); without (n+1) eta (1 + gamma) the bound fails."""
    n = 8
    a, x, b = [2.0 ** -500] * n, [2.0 ** -575 * (1 - 2.0 ** -52)] * n, [0.0]
    r = abs(F(b[0]) - sum(F(p) * F(q) for p, q in zip(a, x)))
    assert R.residual_rn([a], b, x) == [0.0]
    g = R.gamma_up(n + 1)
    mags = R.add_up(0.0, R.sum_up([R.mul_up(p, q) for p, q in zip(a, x)]))
    assert r > F(R.add_up(0.0, R.mul_up(g, mags)))
    assert r <= F(R.residual_bound_inf([a], b, x))


# --- R-SELECT and Proposition 8.6 (RM-1, RC-7(b)) ---------------------------------


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """95% Wilson score interval for k successes in n trials."""
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    w = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - w, c + w


def test_select_retry_exact_two_point_engine():
    """RM-1: each attempt is accurate with a wide bound (99/100) or wrong with
    a narrow one (1/100), so every attempt's prob.abs with delta = 0.01 is
    valid. Retry-until-satisfied commits wrong results with probability
    1 - 0.99^K under per-attempt accounting. R-SELECT's accumulated delta
    allows at most m attempts before the deterministic fallback: sound."""
    p_wrong, delta, rho, K = F(1, 100), 0.01, 0.95, 50
    assert p_wrong <= F(delta)  # each attempt's bound is valid
    assert R.reliability_evidence(delta, 0.0, rho, delta_defect=NO_DEFECT)  # per attempt it passes Definition 8.5
    p_per_attempt = 1 - (1 - p_wrong) ** K
    assert p_per_attempt > 1 - F(rho)  # ~0.395: per-attempt delta is unsound under retry
    allowed = [i for i in range(1, K + 1)
               if R.reliability_evidence(R.select_delta([delta] * i), 0.0, rho, delta_defect=NO_DEFECT)]
    m = len(allowed)
    assert allowed == list(range(1, m + 1)) and 1 <= m <= 5
    p_select = 1 - (1 - p_wrong) ** m  # wrong only if an allowed attempt is narrow
    assert p_select <= 1 - F(rho) and p_select <= F(R.select_delta([delta] * m))


def test_select_retry_monte_carlo():
    """RM-1: the review's t-interval experiment (fixed seed). Per-attempt
    delta = 0.05 with retry until the half-width is <= 0.5 fails the 0.95
    requirement badly; R-SELECT (99% intervals, accumulated delta <= 0.05,
    then an exact fallback) meets it."""
    g = np.random.default_rng(5)
    N, n, h = 200_000, 5, 0.5
    t95, t99 = 2.7764451051977987, 4.604094871415897  # Student t quantiles, 4 d.f.
    X = g.standard_normal((N, n))
    m, s = X.mean(1), X.std(1, ddof=1)
    assert abs((np.abs(m) <= t95 * s / np.sqrt(n)).mean() - 0.95) < 0.004
    assert abs((np.abs(m) <= t99 * s / np.sqrt(n)).mean() - 0.99) < 0.002
    acc = t95 * s / np.sqrt(n) <= h
    # retrying until accepted commits a draw from the accepted attempts
    p_fail_per_attempt = (np.abs(m[acc]) > h).mean()
    assert p_fail_per_attempt > 0.15
    # The figures section 8 quotes, with 95% Wilson intervals (owner's G-2 rule):
    # n is the number of accepted attempts for the two conditional rates.
    n_acc = int(acc.sum())
    cover = int((np.abs(m[acc]) <= t95 * s[acc] / np.sqrt(n)).sum())
    miss = int((np.abs(m[acc]) > h).sum())
    lo, hi = wilson(int((np.abs(m) <= t95 * s / np.sqrt(n)).sum()), N)
    assert lo <= 0.95 <= hi  # one attempt's interval covers 0.95
    lo, hi = wilson(cover, n_acc)
    assert 8000 < n_acc < 9000 and hi < 0.65  # committed intervals cover far less than 0.95
    lo, hi = wilson(miss, n_acc)
    assert lo > 0.25  # committed results miss |error| <= 0.5 far more often than 0.05
    k = max(i for i in range(1, 50)
            if R.reliability_evidence(R.select_delta([0.01] * i), 0.0, 0.95, delta_defect=NO_DEFECT))
    X2 = g.standard_normal((N, k, n))
    mm, ss = X2.mean(2), X2.std(2, ddof=1)
    accepted = t99 * ss / np.sqrt(n) <= h
    first = np.argmax(accepted, axis=1)
    wrong = accepted.any(axis=1) & (np.abs(mm[np.arange(N), first]) > h)
    assert wrong.mean() <= 0.05
    assert k == 5 and wilson(int(wrong.sum()), N)[1] < 0.01


def test_derivation_caps():
    """Rule 4.1 and the draft.3 caps: C9b gaussian, R-PROB-IND across values,
    independent local error: at most modelled."""
    assert R.derivation_min("certified", "measured", None) == "measured"
    assert R.derivation_min("certified", R.c9b(0.0, 1.0, 2, 0.0)[2]) == "modelled"
    # Part 2 (D-formal-29): disjoint noise-source sets alone no longer license the
    # cross-value rule; a named model is also needed (Rule 6.4).
    with pytest.raises(R.Inapplicable):
        R.r_moments([1.0], [0.0], [1.0], uncorrelated="disjoint-src")
    lic = R.independence_licence([frozenset({"bank-1"}), frozenset({"bank-2"})],
                                 R.NoiseModel("separate banks, separate supplies", "modelled"))
    assert R.r_moments([1.0], [0.0], [1.0], uncorrelated="disjoint-src", licence=lic)["derivation_cap"] == "modelled"
    assert R.r_moments([1.0], [0.0], [1.0], uncorrelated="within-value")["derivation_cap"] is None


def test_fp_probes_detect_each_forbidden_mode():
    """Rule 7.1: on the exact simulator, RN-even with gradual underflow passes
    every start-up probe, and each forbidden mode (FTZ, DAZ, FTZ+DAZ, and
    rounding up, down or toward zero) fails at least one."""
    def failing(mode, rounding):
        return [name for name, op, a, b, want in R.FP_PROBES
                if R.engine_op(op, HX(a), HX(b), R.BINARY64, mode, rounding=rounding) != F(HX(want))]
    assert failing("gradual", "nearest") == []
    assert any("FTZ" in n for n in failing("ftz", "nearest"))
    assert any("DAZ" in n for n in failing("daz", "nearest"))
    assert any("DAZ" in n for n in failing("ftz+daz", "nearest"))
    for rounding in ("up", "down", "zero"):
        assert any("round" in n for n in failing("gradual", rounding)), rounding


def test_matvec_tail_counts_every_product():
    """Section 6.2: n eta (1 + gamma_n), not (n - 1): with every product
    underflowing by almost eta (binary16, gradual), the error is about n eta."""
    fmt = R.BINARY16
    for n in (4, 8, 16):
        row = [2.0 ** -12] * n
        x = [2.0 ** -12 * (1.5 - 2.0 ** -10)] * n  # each product 2^-24 (1.5 - 2^-10) rounds to 2^-24
        y = R.engine_dot(row, x, fmt)
        err = abs(y - sum(F(a) * F(v) for a, v in zip(row, x)))
        assert err == n * F(2) ** -24 * (F(1, 2) - F(1, 2 ** 10))
        assert err <= F(R.local_matvec([row], x, fmt)[0])
        g = R.gamma_up(n, float(fmt.u))
        short = R.add_up(R.mul_up(g, R.sum_up([R.mul_up(a, v) for a, v in zip(row, x)])),
                         R.mul_up(R.mul_up(float(n - 1), float(fmt.eta)), R.add_up(1.0, g)))
        assert err > F(short)


def test_select_deterministic_commit():
    """R-SELECT items 1 and 4: a committed deterministic bound with eff
    certified and no per-use charge of its own has delta' = 0 whatever was
    launched before it; a probabilistic one carries the accumulated sum.
    Since the answer to the draft.3 reviews the exemption needs eff certified
    (this test called it without a derivation, which encoded the
    unconditional exemption the math review's new defect 5 corrects)."""
    seen = [0.01, 0.0, 0.02]
    assert R.select_delta(seen, committed_deterministic=True, committed_eff="certified") == 0.0
    assert F(R.select_delta(seen)) >= F(0.01) + F(0.02)
    for eff in ("measured", "modelled", "claimed", None):
        with pytest.raises(R.Inapplicable):
            R.select_delta(seen, committed_deterministic=True, committed_eff=eff)
        # with one attempt launched nothing is selected, and its derivation records the assumption
        assert R.select_delta([0.0], committed_deterministic=True, committed_eff=eff) == 0.0
    # a deterministic bound whose lineage has a per-use defect allowance is not exempt
    assert F(R.select_delta(seen, committed_deterministic=True, committed_eff="certified",
                            committed_charge=0.02)) >= F(0.01) + F(0.02)


def test_select_measured_deterministic_winners_curse():
    """R-SELECT item 4 (math review, new defect 5): a measured abs bound is a
    statistical generalization. An engine's error is +3 with probability
    1/100 (a calibration with no failure in 100 runs bounds that rate only by
    about 3/100), otherwise within 1; its measured bound is abs(2). Best of K
    by largest output commits the exceedance with probability 1 - 0.99^K,
    while the old exemption gave delta' = 0. Charging each launched run its
    evidenced exceedance delta restores Proposition 8.6."""
    p = F(1, 100)
    for K, want in ((5, "0.049"), (10, "0.096"), (50, "0.395")):
        true = 1 - (1 - p) ** K
        assert f"{float(true):.3f}" == want
        assert R.select_delta([0.0] * K, committed_deterministic=True, committed_eff="certified") == 0.0
        with pytest.raises(R.Inapplicable):
            R.select_delta([0.0] * K, committed_deterministic=True, committed_eff="measured")
        assert true <= F(R.select_delta([R.const_up(p)] * K))  # charged at launch: sound
    assert not R.reliability_evidence(R.select_delta([0.01] * 10), 0.0, 0.95, delta_defect=NO_DEFECT)


def test_reliability_evidence_counts_fault():
    """Definition 8.5: delta' + delta_fault (+ delta_defect, part 2) <= 1 - rho,
    every term counted."""
    assert R.reliability_evidence(0.02, 0.03, 0.95, delta_defect=NO_DEFECT)
    assert not R.reliability_evidence(0.03, 0.03, 0.95, delta_defect=NO_DEFECT)
    assert not R.reliability_evidence(0.0, 0.06, 0.95, delta_defect=NO_DEFECT)
    assert not R.reliability_evidence(math.nan, 0.0, 0.5, delta_defect=NO_DEFECT)
    assert not R.reliability_evidence(0.02, 0.02, 0.95, delta_defect=0.02)


def test_norm_bounds_directed():
    """RM-12: ||A||_inf for the Rigal-Gaches denominator is a BA64 lower
    bound (down-rounded row sums), not an exact value. Rows [1, 2^-54, ...]
    make an up-rounded sum overshoot by several ulps, so the direction matters."""
    for k in (4, 10, 40):
        M = [[1.0] + [2.0 ** -54] * k, [0.5] * 3]
        exact = max(sum(F(a) for a in row) for row in M)
        lo, hi = R.mat_inf_down(M), R.mat_inf_up(M)
        assert F(lo) <= exact <= F(hi) and F(hi) - exact > 2 * F(2) ** -53
        x, b = [1.0] + [0.0] * k, [0.0, 0.0]
        r = 1.0  # a given residual bound
        assert F(R.backward_error_inf(M, b, x, r)) >= F(r) / exact


# =============================================================================
# Draft.3 part 2: the semantic rows (RC-4, 5, 6, 7(a), 10, 11, 17, 18, 21, 23)
# =============================================================================

import dataclasses  # noqa: E402
import itertools  # noqa: E402

P_, W_, A_, I_ = R.PRESENT, R.WITHHELD, R.ABSENT, R.INVALID


# --- Value states and absorption (RC-4) -----------------------------------------


def _could_become(state):
    """An absent slot may later be produced as present, withheld or invalid;
    the other states are final for this value."""
    return (P_, W_, I_) if state == A_ else (state,)


def _final_strict(states):
    """A strict operation's output state once no input is absent."""
    if I_ in states:
        return I_
    if W_ in states:
        return W_
    return P_


def test_states_absorption_is_forced():
    """Rule 3.3: the strict rule reports the output's final state whenever
    every way the absent inputs can still be produced gives the same final
    state, and absent otherwise. Exhaustive over up to four inputs. This is
    why invalid comes before absent, and absent before withheld."""
    for n in range(1, 5):
        for states in itertools.product(R.SLOT_STATES, repeat=n):
            finals = {_final_strict(c) for c in itertools.product(*map(_could_become, states))}
            want = finals.pop() if len(finals) == 1 else A_
            assert R.strict_state(states) == want, states


def test_states_per_operation():
    """Rule 3.3 per operation: elementwise, matrix-vector (one absent x
    element stops every output element), all-to-all, and the non-strict
    choose (only the operand used counts; the condition is strict)."""
    assert R.states_elementwise([P_, A_, I_, W_], [P_, P_, A_, P_]) == [P_, A_, I_, W_]
    assert R.states_matvec([[P_, P_], [I_, P_]], [P_, P_]) == [P_, I_]
    assert R.states_matvec([[P_, P_], [I_, P_]], [P_, A_]) == [A_, I_]
    assert R.states_all([P_, P_], [W_]) == W_
    # matmul (Rule 3.3, consistency review): C_ij depends on row i of A and column j of B
    assert R.states_matmul([[P_, P_], [P_, A_]], [[P_, I_], [P_, P_]]) == [[P_, I_], [A_, I_]]
    assert R.state_choose(P_, P_, I_, take_a=True) == P_
    assert R.state_choose(P_, A_, P_, take_a=False) == P_
    assert R.state_choose(A_, P_, P_, take_a=True) == A_
    assert R.state_choose(I_, P_, P_, take_a=True) == I_
    with pytest.raises(ValueError):
        R.strict_state(["unknown"])


def test_trit5c_control_codes():
    """Section 3, trit5c (D-formal-30, D-formal-32): 0-242 data; on a stream that declares
    control-code semantics, 243 is present with bound unknown and data
    withheld, 244 invalid, 245 absent, and 246 leaves its slot's elements
    absent and is an event on a calibration epoch. Without the declaration
    they mean nothing here. (Until the answer to the draft.3 reviews, 246 gave
    the slot no state at all, which this test encoded: the consistency
    review's probe P5.)"""
    for b in range(243):
        assert R.trit5c_slot_state(b, True) == R.trit5c_slot_state(b, False) == P_
        assert R.trit5c_event(b, True) is None
    assert [R.trit5c_slot_state(b, True) for b in (243, 244, 245, 246)] == [W_, I_, A_, A_]
    assert R.trit5c_event(246, True) == R.EPOCH_EVENT and R.trit5c_event(246, False) is None
    assert R.strict_state([R.trit5c_slot_state(246, True), P_]) == A_  # dependents are absent, not undefined
    for b in range(243, 256):
        with pytest.raises(R.Inapplicable):
            R.trit5c_slot_state(b, False)
    for b in range(247, 256):
        with pytest.raises(R.Inapplicable):
            R.trit5c_slot_state(b, True)


def _exact_implies(b, d):
    """An independent check of section 5's implication for trit5c slot bounds
    (element granularity, max norm), in exact arithmetic."""
    rank = R.DERIVATIONS.index
    if rank(b["derivation"]) < rank(d["derivation"]):
        return False
    if d["kind"] == "unknown" or b["kind"] == "exact":
        return True
    if b["kind"] == "unknown":
        return False
    eps_ok = all(F(x) <= F(y) for x, y in zip(b["eps"], d["eps"]))
    if b["kind"] == "abs":
        return eps_ok and d["kind"] in ("abs", "prob.abs")
    if b["kind"] == d["kind"] == "prob.abs":
        delta = F(b["delta"]) * (len(b["eps"]) if b["scope"] == "each" and d["scope"] == "joint" else 1)
        return eps_ok and delta <= F(d["delta"])
    return False


def test_trit5c_sender_rule_t7():
    """wp1's test T7, as wp1 states it: bound -> code -> decoded bound. A data
    slot decodes to the stream's declared bound, 243 to unknown. The decoded
    bound never claims more than the slot's own bound implied: whenever a slot
    is sent as data, its bound implies the declared one (checked exactly and
    independently), with eff at least the declared derivation; otherwise it is
    sent as 243 and decodes to unknown. Non-present states keep their code."""
    rng = random.Random(30700)
    kinds = ("exact", "abs", "prob.abs", "unknown")
    sent_data = sent_243 = 0
    for _ in range(3000):
        def bound(kind):
            eps = [rng.choice([0.0, 2.0 ** -20, 2.0 ** -10, 0.5, 1.0]) for _ in range(5)]
            return {"kind": kind, "eps": eps, "delta": rng.choice([0.0, 2.0 ** -12, 0.01, 0.5]),
                    "scope": rng.choice(["joint", "each"]), "derivation": rng.choice(R.DERIVATIONS)}
        b, d = bound(rng.choice(kinds)), bound(rng.choice(("abs", "prob.abs", "unknown")))
        sent = R.trit5c_send(P_, b, d)
        decoded = d if sent == "data" else {"kind": "unknown"}
        if sent == "data":
            sent_data += 1
            assert _exact_implies(b, d)  # never claims more than the slot had
        else:
            sent_243 += 1
            assert sent == 243 and R.trit5c_slot_state(sent, True) == W_ and decoded["kind"] == "unknown"
            assert not _exact_implies(b, d)  # 243 only when the implication is not shown
    assert sent_data > 300 and sent_243 > 300
    # a scope each bound over 5 elements needs C7b to meet a joint declaration
    each = {"kind": "prob.abs", "eps": [0.5] * 5, "delta": 0.01, "scope": "each", "derivation": "certified"}
    joint = {"kind": "prob.abs", "eps": [0.5] * 5, "delta": 0.04, "scope": "joint", "derivation": "certified"}
    assert R.trit5c_send(P_, each, joint) == 243 and R.trit5c_send(P_, each, dict(joint, delta=0.06)) == "data"
    # eff below the declared derivation: not sent as data
    assert R.trit5c_send(P_, dict(each, derivation="modelled"), dict(joint, delta=0.06)) == 243
    for st, code in ((W_, 243), (I_, 244), (A_, 245)):
        assert R.trit5c_send(st) == code and R.trit5c_slot_state(code, True) == st


def _nu_le(z1, z2, nu):
    """nu(z1) <= nu(z2), exactly (l2 by squares)."""
    if nu == "max":
        return max(map(abs, z1), default=0) <= max(map(abs, z2), default=0)
    if nu == "l1":
        return sum(map(abs, z1)) <= sum(map(abs, z2))
    return sum(v * v for v in z1) <= sum(v * v for v in z2)


def test_restriction_to_present_elements():
    """Rule 3.4: when some elements of a granule stop being present, abs and
    prob.abs carry over to the rest, because the norms only shrink under
    restriction. rel does not (C4a's counterexample); it goes through C5a on
    the original granule first."""
    rng = random.Random(30100)
    for _ in range(300):
        m = rng.randint(1, 5)
        e = [F(rng.randint(-20, 20), 8) for _ in range(m)]
        keep = [e[i] for i in range(m) if rng.random() < 0.6]
        for nu in NORMS:
            assert _nu_le(keep, e, nu)
    for k in ("abs", "abs.interval", "prob.abs", "exact", "unknown"):
        assert R.restrict_bound(k) == k
    for k in ("rel", "prob.rel"):
        with pytest.raises(R.Inapplicable):
            R.restrict_bound(k)
    # dist.moments and dist.tv describe the value as produced: they carry over only
    # when presence does not depend on the outcome (this test used to accept
    # dist.moments unconditionally; the math review's last new defect corrects it)
    for k in ("dist.moments", "dist.tv"):
        assert R.restrict_bound(k, presence_depends_on_outcome=False) == k
        with pytest.raises(R.Inapplicable):
            R.restrict_bound(k)
    v_ref, e = [F(1), F(0)], [F(0), F(1, 2)]
    assert max(map(abs, e)) <= F(1, 2) * max(map(abs, v_ref))  # rel(1/2), max norm, holds
    assert not abs(e[1]) <= F(1, 2) * abs(v_ref[1])  # element 1 alone: it fails
    v_hat = [r + d for r, d in zip(v_ref, e)]
    eps = R.c5a(0.5, R.norm_up([float(x) for x in v_hat], "max"))  # C5a first, then restrict
    assert abs(e[1]) <= F(eps)


def test_unknown_kind_reads_unknown():
    """Rule 3.5 (wp1 U-1, D-formal-28): an unknown bound kind reads as unknown, never
    as exact; data the reader cannot read is invalid for it, and by Rule 3.3
    every element that depends on it is invalid, so nothing dependent commits."""
    known = ("exact", "abs", "abs.interval", "rel", "prob.abs", "prob.rel", "dist.moments", "dist.tv", "unknown")
    for kind in known:
        assert R.read_bound_kind(kind, known) == kind
    for kind in ("x-future.kind", "exact.v9", "abs2"):
        assert R.read_bound_kind(kind, known) == "unknown"
    assert R.read_value_state(True) == P_ and R.read_value_state(False) == I_
    assert R.states_matvec([[P_, P_]], [R.read_value_state(False), P_]) == [I_]


def test_rule14_producer_duty():
    """Rule 1.4 (RC-21) as a producer duty, and what a consumer does on a
    violation: a granule with a non-finite entry reads as +inf, and exact on
    a value with one reads as unknown."""
    assert R.read_nonfinite("abs", [1.0, math.nan, 2.0, math.inf], [[0, 1], [2, 3]], [0.5, 0.5]) == \
        ("abs", [math.inf, math.inf])
    assert R.read_nonfinite("abs", [1.0, 2.0, math.inf, 3.0], [[0, 1], [2, 3]], [0.1, 0.1]) == ("abs", [0.1, math.inf])
    assert R.read_nonfinite("prob.abs", [1.0, 2.0], [[0, 1]], [0.1]) == ("prob.abs", [0.1])
    assert R.read_nonfinite("exact", [1.0, math.inf], [[0], [1]], None) == ("unknown", None)
    assert R.read_nonfinite("exact", [1.0, 2.0], [[0], [1]], None) == ("exact", None)


# --- Located values (RC-5) --------------------------------------------------------


def test_located_value_readout():
    """Definition 1.5: a located value's denotation is what its holder reports
    on readout, identified by content digest. A readout with another digest
    is not this value (invalid); a readout not yet made is absent. Its bound
    means what it means for the same data inline."""
    data = struct.pack("<2d", 1.5, -0.25)
    loc = R.Locator("engine:crossbar-3", "buf/17", "f64[2]", R.seed_commitment(data))
    store = {("engine:crossbar-3", "buf/17"): data}
    state, got = R.read_located(loc, lambda h, k: store.get((h, k)))
    assert (state, got) == (P_, data)
    flipped = bytes([data[0] ^ 1]) + data[1:]  # one bit, as a faulty holder or relay might
    assert R.read_located(loc, lambda h, k: flipped) == (I_, None)
    assert R.read_located(loc, lambda h, k: None) == (A_, None)
    ref, eps = [F(3, 2) + F(1, 2 ** 60), F(-1, 4)], 2.0 ** -55
    for vals in (struct.unpack("<2d", got), (1.5, -0.25)):  # located readout and inline value
        assert all(abs(F(v) - r) <= F(eps) for v, r in zip(vals, ref))


# --- Seeded randomness (RC-7(a)) --------------------------------------------------


def test_seed_grinding_exact():
    """Rule 3.1: over a seed drawn uniformly from 100, each run's bound has
    delta = 1/100 (one seed gives a wrong result whose bound is narrow enough
    to pass). Choosing the seed after seeing results commits the wrong result
    every time. A seed committed before the run keeps the delta; retries with
    fresh committed seeds are R-SELECT candidates and accumulate delta."""
    seeds = range(100)
    wrong_and_passes = {0}  # seed 0: wrong result, narrow bound

    def passes(s):
        return s in wrong_and_passes

    assert F(sum(1 for s in seeds if passes(s)), 100) == F(1, 100)  # one honest run
    ground = next(s for s in seeds if passes(s))  # grinding: try seeds until one passes
    assert ground in wrong_and_passes  # P[commit wrong] = 1 against a claimed 1/100
    for K in (1, 5, 20):  # retry with fresh seeds until a bound passes
        p_commit_wrong = 1 - F(99, 100) ** K
        assert p_commit_wrong <= F(R.select_delta([0.01] * K))
    seed = bytes(31) + b"\x2a"
    c = R.seed_commitment(seed)
    assert R.seeded_derivation("measured", seed, c, committed_before_run=True) == "measured"
    assert R.seeded_derivation("measured", seed, c, committed_before_run=False) == "claimed"
    assert R.seeded_derivation("measured", seed, None, committed_before_run=True) == "claimed"
    assert R.seeded_derivation("measured", b"\x01" + seed[1:], c, committed_before_run=True) == "claimed"
    # the generator's output is treated as truly random, which no run-time check shows
    assert R.seeded_derivation("certified", seed, c, committed_before_run=True) == "modelled"


# --- Effective derivation (RC-10) ---------------------------------------------------


def test_effective_derivation():
    """Definition 4.3: a producer's stated derivation is capped by its
    descriptor (eca.engine Rule 5.1), is claimed for an operation with no
    registered rule, and is raised only by a passing attestation that is
    independent, authenticated and bound to the value's integrity tag. The
    review's case: an engine that writes certified, with a claimed error
    model, does not meet min_derivation = certified. Independence is derived
    against the fault model, never read from a lineage label (D-ref-impl-01)."""
    tag = "integrity-tag-of-v"
    fm = frozenset({"algorithm", "library", "transient"})  # the requester's or governance's fault model
    assert R.effective_derivation("certified", "claimed", "lin-P", tag) == "claimed"
    assert R.effective_derivation("certified", "certified", "lin-P", tag, registered=False) == "claimed"
    assert R.effective_derivation("modelled", "certified", "lin-P", tag) == "modelled"
    good = R.Attestation("lin-V", "pass", "certified", tag, authenticated=True,
                         independent_against=fm | {"compiler"},  # a wider derivation is fine
                         evidence_cap="certified")  # the check's own evidence supports certified
    assert R.effective_derivation("claimed", "claimed", "lin-P", tag, [good], fault_model=fm) == "certified"
    assert R.effective_derivation("claimed", "claimed", "lin-P", tag, [good], registered=False,
                                  fault_model=fm) == "certified"
    for bad in (dataclasses.replace(good, lineage="lin-P"), dataclasses.replace(good, self_check=True),
                dataclasses.replace(good, authenticated=False), dataclasses.replace(good, tag="tag-of-other-value"),
                # D-ref-impl-01: a different lineage label alone is not independence (the default) ...
                dataclasses.replace(good, independent_against=frozenset()),
                # ... and independence derived for fewer fault classes than the fault model does not count
                dataclasses.replace(good, independent_against=frozenset({"transient"}))):
        assert not R.attestation_valid(bad, "lin-P", tag, fm)
        assert R.effective_derivation("claimed", "claimed", "lin-P", tag, [bad], fault_model=fm) == "claimed"
    # No fault model: nothing to derive independence against, so no attestation is
    # valid and eff is the base derivation. (This used to raise Inapplicable, which
    # left the consumer without even the base; the consistency review's RC-10 note.)
    assert not R.attestation_valid(good, "lin-P", tag, ())
    assert R.effective_derivation("claimed", "claimed", "lin-P", tag, [good]) == "claimed"
    assert R.effective_derivation("measured", "measured", "lin-P", tag, [good]) == "measured"
    # fail: the bound is not established (it includes "could not tell"): read as
    # unknown, the data stay usable. refuted: the data are shown wrong: invalid.
    failed = dataclasses.replace(good, verdict="fail")
    assert R.effective_derivation("certified", "certified", "lin-P", tag, [good, failed], fault_model=fm) is None
    assert R.attested_state("lin-P", tag, [good, failed], fm) == P_
    refuted = dataclasses.replace(good, verdict="refuted")
    assert R.effective_derivation("certified", "certified", "lin-P", tag, [refuted], fault_model=fm) is None
    assert R.attested_state("lin-P", tag, [good, refuted], fm) == I_
    assert R.attested_state("lin-P", tag, [dataclasses.replace(refuted, authenticated=False)], fm) == P_
    weak = dataclasses.replace(good, derivation="modelled")
    assert R.effective_derivation("measured", "measured", "lin-P", tag, [weak], fault_model=fm) == "measured"
    # d_i is capped by the check's own evidence: a self-declared certified check
    # with no evidence counts for nothing (eca.verifier VI-O3 is open)
    selfdecl = dataclasses.replace(good, evidence_cap="claimed")
    assert R.effective_derivation("claimed", "claimed", "lin-P", tag, [selfdecl], fault_model=fm) == "claimed"
    assert R.Attestation("lin-V", "pass", "certified", tag, True).evidence_cap == "claimed"  # the default
    assert R.effective_derivation("modelled", "modelled", "lin-P", tag,
                                  [dataclasses.replace(good, evidence_cap="measured")], fault_model=fm) == "measured"
    # Rule 3.1's caps are part of eff(B): a seeded bound with no commitment is
    # claimed whatever the descriptor's cap (consistency review, probe P1)
    seed = bytes(31) + b"\x07"
    c = R.seed_commitment(seed)
    for stated, want in (("measured", "claimed"), ("certified", "claimed")):
        assert R.effective_derivation(stated, "certified", "lin-P", tag,
                                      provenance_caps=[R.seeded_derivation(stated, seed, None, False)]) == want
    assert R.effective_derivation("certified", "certified", "lin-P", tag,
                                  provenance_caps=[R.seeded_derivation("certified", seed, c, True)]) == "modelled"


# --- Defect allowance and outcomes (RC-18, D-formal-31) -------------------------------------


def test_delta_defect_justified_and_counted():
    """Definition 8.5 and Rule 8.7: delta_defect has no default, needs a
    justification for every lineage (0 included), counts each lineage once,
    and can change the verdict. rho = 1 gives UNMET, or WAIVED with a named
    waiver that accepts the shortfall, never REQUIREMENT_MET."""
    with pytest.raises(R.Inapplicable):
        R.delta_defect_total({})
    with pytest.raises(R.Inapplicable):
        R.delta_defect_total({"lin-V": (0.0, "")})
    with pytest.raises(R.Inapplicable):  # the form (design or per-use) has no default either
        R.delta_defect_total({"lin-V": (0.0, "a justification")})
    with pytest.raises(R.Inapplicable):
        R.delta_defect_total({"lin-V": (0.0, "a justification", "once")})
    dd = R.delta_defect_total({"lin-V": (1e-6, "formal proof of the checker, M-example-1", "design"),
                               "lin-P": (2e-6, "proof and tests", "design")})
    assert F(dd) >= F(1e-6) + F(2e-6)
    # a per-use allowance is charged by R-SELECT at every use, not here
    assert R.delta_defect_total({"lin-V": (0.01, "held-out mutants, UCB", "per-use")}) == 0.0
    assert R.reliability_evidence(0.03, 0.01, 0.95, delta_defect=NO_DEFECT)
    assert not R.reliability_evidence(0.03, 0.01, 0.95, delta_defect=0.02)
    full = [P_, P_]  # a complete committed value (Definition 8.5, first bullet)
    assert R.requirement_outcome(0.0, 0.0, dd, 1.0, states=full) == "UNMET"
    # Rule 8.7: in BA64, rho = 1 is never met, even with all three terms 0:
    # the left side is at least nextUp(0), the right side down(0) < 0
    assert R.sub_down(1.0, 1.0) < 0 and R.requirement_outcome(0.0, 0.0, 0.0, 1.0, states=full) == "UNMET"
    assert R.requirement_outcome(0.0, 0.0, dd, 1.0, R.Waiver("D-owner-example", 1e-5), states=full) == "WAIVED"
    assert R.requirement_outcome(0.0, 0.0, dd, 1.0, R.Waiver("D-owner-example", 1e-7), states=full) == "UNMET"
    assert R.requirement_outcome(0.0, 0.0, dd, 1.0, R.Waiver("", 1.0), states=full) == "UNMET"
    assert R.requirement_outcome(0.01, 0.0, dd, 0.95, R.Waiver("D-owner-example", 1e-5),
                                 states=full) == "REQUIREMENT_MET"
    for rho in (0.9, 0.99, 1.0):
        assert R.requirement_outcome(0.2, 0.0, dd, rho, R.Waiver("D-owner-example", 1.0), states=full) == "WAIVED"
    # an incomplete value fails Acc for certain: UNMET, and no waiver turns that into WAIVED
    for st in (A_, I_, W_):
        assert R.requirement_outcome(0.0, 0.0, dd, 0.5, states=[P_, st]) == "UNMET"
        assert R.requirement_outcome(0.0, 0.0, dd, 1.0, R.Waiver("D-owner-example", 1.0), states=[P_, st]) == "UNMET"


def test_defect_allowance_needed():
    """Proposition 8.6 with delta_defect. A certified bound (delta' = 0) is
    checked by a lineage that, on 1 request in 50, accepts a false bound. With
    rho = 0.99, Definition 8.5 without delta_defect passes, yet the committed
    result is inaccurate with probability 1/50 > 1/100. With delta_defect =
    1/50 it does not pass at 0.99, and at 0.98 it passes and holds."""
    p_defect = F(1, 50)
    space = [(p_defect, "defect accepts a false bound"), (1 - p_defect, "sound")]
    p_bad = prob(space, lambda w: w != "sound")
    assert R.reliability_evidence(0.0, 0.0, 0.99, delta_defect=NO_DEFECT) and p_bad > F(1, 100)
    dd = R.delta_defect_total({"lin-V": (0.02, "example: a design event of probability 1/50", "design")})
    assert not R.reliability_evidence(0.0, 0.0, 0.99, delta_defect=dd)
    assert R.reliability_evidence(0.0, 0.0, 0.98, delta_defect=dd) and p_bad <= 1 - F(0.98)


# --- Independence licence (RC-11, D-formal-29) ----------------------------------------------


def test_common_mode_correlation_example4():
    """Rule 6.4 and wp1's example 4: readings from one bank share common-mode
    noise. The independent rule understates the mean's sd; Minkowski, the
    default, is sound; and the licence refuses the independent rule because
    every reading names the bank in its noise-source set.

    Exhaustive for n = 4 (x_i = (3/5) Z + (4/5) W_i, Rademacher Z, W_i; sd 1,
    correlation 9/25), and by exact covariance algebra for wp1's n = 100,
    correlation 1/10 (sd of the mean 0.330 against the independent 0.100)."""
    n, a, b = 4, F(3, 5), F(4, 5)
    space = [(F(1, 2 ** (n + 1)), (z, ws)) for z in (-1, 1) for ws in itertools.product((-1, 1), repeat=n)]
    _, var = _moments(space, lambda w: sum(a * w[0] + b * wi for wi in w[1]) / n)
    assert var == a * a + b * b / n == F(52, 100)
    srcs = [frozenset({"bank-7", f"channel-{i}"}) for i in range(n)]
    model = R.NoiseModel("independent per-channel noise", "modelled")
    with pytest.raises(R.Inapplicable):
        R.independence_licence(srcs, model)
    with pytest.raises(R.Inapplicable):
        R.r_moments([0.25] * n, [0.0] * n, [1.0] * n, uncorrelated="disjoint-src")
    default = R.r_moments([0.25] * n, [0.0] * n, [1.0] * n)
    assert var <= F(default["sigma"]) ** 2
    naive = R.r_moments([0.25] * n, [0.0] * n, [1.0] * n, uncorrelated="disjoint-src", licence="modelled")
    assert F(naive["sigma"]) ** 2 < var  # what the licence prevents
    n, rho = 100, F(1, 10)
    var100 = (1 + (n - 1) * rho) / n
    assert var100 == F(109, 1000)
    naive = R.r_moments([0.01] * n, [0.0] * n, [1.0] * n, uncorrelated="disjoint-src", licence="modelled")
    default = R.r_moments([0.01] * n, [0.0] * n, [1.0] * n)
    assert F(naive["sigma"]) ** 2 < var100 <= F(default["sigma"]) ** 2


def test_disjoint_src_not_sufficient():
    """D-formal-29: disjoint noise-source sets are necessary, not sufficient. Two
    readings with disjoint sets but an unlisted shared supply are the same
    noise: sd(x1 + x2) = 2, while the independent rule gives sqrt(2). So the
    licence also needs a named model, and its derivation caps the result."""
    space = [(F(1, 2), z) for z in (-1, 1)]
    _, var = _moments(space, lambda z: z + z)
    srcs = [frozenset({"bank-1"}), frozenset({"bank-2"})]
    with pytest.raises(R.Inapplicable):
        R.independence_licence(srcs, None)
    with pytest.raises(R.Inapplicable):
        R.independence_licence(srcs, R.NoiseModel("", "modelled"))
    lic = R.independence_licence(srcs, R.NoiseModel("banks on separate supplies", "modelled"))
    assert lic == "modelled"
    wrong = R.r_moments([1.0, 1.0], [0.0, 0.0], [1.0, 1.0], uncorrelated="disjoint-src", licence=lic)
    assert F(wrong["sigma"]) ** 2 < var == 4 and wrong["derivation_cap"] == "modelled"
    assert R.independence_licence(srcs, R.NoiseModel("joint noise measured", "measured", ("M-example-1",))) == "measured"
    assert R.independence_licence(srcs, R.NoiseModel("joint noise measured", "measured")) == "modelled"
    assert R.independence_licence(srcs, R.NoiseModel("asserted", "claimed")) == "claimed"
    with pytest.raises(R.Inapplicable):
        R.independence_licence([frozenset({"bank-1"}), R.ANY], R.NoiseModel("m", "modelled"))
    d, cap = R.r_prob_ind([1 / 20, 1 / 30], srcs, R.NoiseModel("banks on separate supplies", "modelled"))
    assert cap == "modelled" and d == R.r_prob_ind_delta([1 / 20, 1 / 30])


def test_src_union():
    """Noise-source sets: a result carries the union of the operation's own
    sources and its inputs' sets; ANY meets every set; a union over the cap
    becomes ANY; a missing own set reads as ANY."""
    none = frozenset()
    assert R.src_union([frozenset({"a"}), frozenset({"b"})], cap=4, own=none) == frozenset({"a", "b"})
    assert R.src_union([frozenset({"a"}), frozenset({"b"})], cap=4, own={"bank-B"}) == frozenset({"a", "b", "bank-B"})
    assert R.src_union([frozenset({"a"}), R.ANY], cap=4, own=none) == R.ANY
    assert R.src_union([frozenset({"a", "b"}), frozenset({"c"})], cap=2, own=none) == R.ANY
    assert R.src_union([frozenset({"a"})], cap=4, own=None) == R.ANY


# --- abs.interval (RC-11) --------------------------------------------------------------


def _ivl(rng):
    """A signed, asymmetric offset interval [lo, hi] of binary64 numbers."""
    c, w = rnd_float(rng, -30, -10), abs(rnd_float(rng, -30, -10))
    lo, hi = sorted([c - w, c + w])
    return lo, hi


def _inside(rng, lo, hi):
    """Offsets inside [lo, hi]: both ends and an interior point (exact)."""
    return [F(lo), F(hi), F(lo) + (F(hi) - F(lo)) * F(rng.randint(0, 64), 64)]


@pytest.mark.parametrize("seed", range(10))
def test_interval_add_mul_sound(seed):
    """R-ADD.I, R-MUL.I (and subtraction through iv_neg): the reference's
    offset v* - y lies in the interval, for asymmetric signed input
    intervals, offsets at the ends and inside, and binary64 engines."""
    rng = random.Random(31000 + seed)
    for _ in range(120):
        a_hat, b_hat = rnd_float(rng), rnd_float(rng)
        (alo, ahi), (blo, bhi) = _ivl(rng), _ivl(rng)
        for pa in _inside(rng, alo, ahi):
            for pb in _inside(rng, blo, bhi):
                a_ref, b_ref = F(a_hat) + pa, F(b_hat) + pb
                y = a_hat + b_hat
                lam = R.local_add(y)
                lo, hi = R.iv_add(-lam, lam, alo, ahi, blo, bhi)
                assert F(lo) <= a_ref + b_ref - F(y) <= F(hi)
                y = a_hat - b_hat
                lam = R.local_add(y)
                lo, hi = R.iv_add(-lam, lam, alo, ahi, *R.iv_neg(blo, bhi))
                assert F(lo) <= a_ref - b_ref - F(y) <= F(hi)
                y = a_hat * b_hat
                lam = R.local_mul(y)
                lo, hi = R.iv_mul(-lam, lam, a_hat, b_hat, alo, ahi, blo, bhi)
                assert F(lo) <= a_ref * b_ref - F(y) <= F(hi)


def test_interval_mul_needs_all_corners_and_is_tight():
    """R-MUL.I: a q + b p + p q is bilinear, so all four corners are needed.
    With a = b = 0 and p, q in [-1, 1], the offset pq reaches -1 at (-1, 1),
    which the two diagonal corners miss. With a = b = 1 and p, q in [0, 1] the
    interval [0, 3] is attained at both ends, while the symmetric R-MUL gives
    [-3, 3], twice as wide."""
    lo, hi = R.iv_mul(0.0, 0.0, 0.0, 0.0, -1.0, 1.0, -1.0, 1.0)
    assert F(lo) <= -1 and F(hi) >= 1 and F(lo) >= -1 - F(1, 2 ** 50) and F(hi) <= 1 + F(1, 2 ** 50)
    diag = [p * q for p, q in ((-1, -1), (1, 1))]
    assert min(diag) == 1  # the diagonal corners alone would claim [1, 1]
    lo, hi = R.iv_mul(0.0, 0.0, 1.0, 1.0, 0.0, 1.0, 0.0, 1.0)
    for p, q in ((0, 0), (1, 1)):
        off = (1 + F(p)) * (1 + F(q)) - 1
        assert F(lo) <= off <= F(hi)
    assert F(lo) >= -F(1, 2 ** 48) and F(hi) <= 3 + F(1, 2 ** 48)  # a few ULPs of BA64 looseness
    sym = R.r_mul(0.0, 1.0, 1.0, 1.0, 1.0)
    assert F(sym) >= 3 and F(hi) - F(lo) < F(sym)  # width 3 against 6


def test_interval_add_lower_end_rounds_down():
    """R-ADD.I's lower end is a lower bound. An offset of exactly 1 + 2^-60
    is attained; rounding the lower end up would claim more than 1 + 2^-53."""
    lo, hi = R.iv_add(0.0, 0.0, 1.0, 1.0, 2.0 ** -60, 2.0 ** -60)
    off = F(1) + F(2) ** -60
    assert F(lo) <= off <= F(hi)
    assert F(R.up(1.0 + 2.0 ** -60)) > off


@pytest.mark.parametrize("seed", range(5))
def test_interval_matvec_sound(seed):
    """R-MATVEC.I: per row, the sum of the terms' ranges; checked exactly with
    offsets at the ends and inside, and a binary64 engine."""
    rng = random.Random(31500 + seed)
    for _ in range(40):
        m, n = rng.randint(1, 3), rng.randint(1, 4)
        A = [[rnd_float(rng, -3, 3) for _ in range(n)] for _ in range(m)]
        x = [rnd_float(rng, -3, 3) for _ in range(n)]
        Pq = [[_ivl(rng) for _ in range(n)] for _ in range(m)]
        qq = [_ivl(rng) for _ in range(n)]
        y = [sum(a * v for a, v in zip(row, x)) for row in A]  # an engine's order
        Lam = R.local_matvec(A, x)
        lo, hi = R.iv_matvec([-v for v in Lam], Lam, A, x,
                             [[p[0] for p in row] for row in Pq], [[p[1] for p in row] for row in Pq],
                             [q[0] for q in qq], [q[1] for q in qq])
        for _ in range(6):
            P = [[rng.choice(_inside(rng, *p)) for p in row] for row in Pq]
            q = [rng.choice(_inside(rng, *qi)) for qi in qq]
            for i in range(m):
                ref = sum((F(A[i][j]) + P[i][j]) * (F(x[j]) + q[j]) for j in range(n))
                assert F(lo[i]) <= ref - F(y[i]) <= F(hi[i])


@pytest.mark.parametrize("seed", range(4))
def test_interval_rules_binary16_engine(seed):
    """R-ADD.I, R-MUL.I and R-MATVEC.I on a binary16 engine, simulated
    exactly, with section 6.2's binary16 local errors as [-lambda, lambda].
    Inputs reach below 2^-14, so products underflow and need eta."""
    fmt = R.BINARY16
    rng = random.Random(32500 + seed)

    def h(lo_e=-12, hi_e=6):
        return float(R.rn_format(F(rnd_float(rng, lo_e, hi_e)), fmt))

    for _ in range(80):
        a_hat, b_hat = h(), h()
        (alo, ahi), (blo, bhi) = _ivl(rng), _ivl(rng)
        y_add = float(R.engine_op("+", a_hat, b_hat, fmt))
        y_mul = float(R.engine_op("*", a_hat, b_hat, fmt))
        la, lm = R.local_add(y_add, fmt), R.local_mul(y_mul, fmt)
        add_lo, add_hi = R.iv_add(-la, la, alo, ahi, blo, bhi)
        mul_lo, mul_hi = R.iv_mul(-lm, lm, a_hat, b_hat, alo, ahi, blo, bhi)
        for pa in _inside(rng, alo, ahi):
            for pb in _inside(rng, blo, bhi):
                a_ref, b_ref = F(a_hat) + pa, F(b_hat) + pb
                assert F(add_lo) <= a_ref + b_ref - F(y_add) <= F(add_hi)
                assert F(mul_lo) <= a_ref * b_ref - F(y_mul) <= F(mul_hi)
        # exact inputs: only the local offset remains, so eta must be in it
        lo, hi = R.iv_mul(-lm, lm, a_hat, b_hat, 0.0, 0.0, 0.0, 0.0)
        assert F(lo) <= F(a_hat) * F(b_hat) - F(y_mul) <= F(hi)
    for _ in range(30):
        m, n = rng.randint(1, 3), rng.randint(1, 4)
        A = [[h(-10, 3) for _ in range(n)] for _ in range(m)]
        x = [h(-10, 3) for _ in range(n)]
        Pq = [[_ivl(rng) for _ in range(n)] for _ in range(m)]
        qq = [_ivl(rng) for _ in range(n)]
        y = [float(R.engine_dot(row, x, fmt, order=rng.choice(["seq", "pairwise"]))) for row in A]
        Lam = R.local_matvec(A, x, fmt)
        lo, hi = R.iv_matvec([-v for v in Lam], Lam, A, x,
                             [[p[0] for p in row] for row in Pq], [[p[1] for p in row] for row in Pq],
                             [q[0] for q in qq], [q[1] for q in qq])
        P = [[rng.choice(_inside(rng, *p)) for p in row] for row in Pq]
        q = [rng.choice(_inside(rng, *qi)) for qi in qq]
        for i in range(m):
            ref = sum((F(A[i][j]) + P[i][j]) * (F(x[j]) + q[j]) for j in range(n))
            assert F(lo[i]) <= ref - F(y[i]) <= F(hi[i])


def test_interval_convert():
    """R-CONVERT.I with both values at hand: the local offset is computed, so
    a saturating E4M3 conversion (1000 -> 448) is enclosed exactly, with no
    overflow hypothesis; and binary16 conversions of exact inputs."""
    y = float(R.rn_format(F(1000), R.E4M3))
    assert y == 448.0
    lo, hi = R.iv_convert(1000.0, y, 0.0, 0.0)
    assert F(lo) <= 552 <= F(hi) and F(hi) - F(lo) <= F(1, 2 ** 40)
    rng = random.Random(31700)
    for _ in range(300):
        x = rnd_float(rng, -10, 10)
        yh = float(R.rn_format(F(x), R.BINARY16))
        alo, ahi = _ivl(rng)
        lo, hi = R.iv_convert(x, yh, alo, ahi)
        for p in _inside(rng, alo, ahi):
            assert F(lo) <= F(x) + p - F(yh) <= F(hi)


def test_interval_conversions_and_conjunction():
    """C11a-d and Rule 6.3 for abs.interval: abs <-> abs.interval, coarsening,
    the moments implication (attained by a two-point error at the ends), and
    the intersection, with an empty intersection reported as Inconsistent."""
    assert R.abs_to_interval(0.25) == (-0.25, 0.25) and R.interval_to_abs(-0.25, 0.125) == 0.25
    assert R.interval_to_abs(*R.abs_to_interval(0.5)) == 0.5
    assert R.interval_coarsen([-1.0, -0.5, 0.0], [0.25, 2.0, 1.0]) == (-1.0, 2.0)
    lo, hi = -0.25, 0.75
    space = [(F(1, 2), -F(hi)), (F(1, 2), -F(lo))]  # e = val - v* = -offset, at both ends
    m, v = _moments(space, lambda e: e)
    mu, sigma = R.interval_to_moments(lo, hi)
    assert abs(m) <= F(mu) and v <= F(sigma) ** 2 and F(sigma) ** 2 <= v * (1 + F(1, 2 ** 48))
    point = R.interval_to_moments(-0.5, -0.5)
    assert point[0] == 0.5 and F(point[1]) <= F(1, 2 ** 1000)  # mu attained by a point interval
    assert R.interval_conjunction(-1.0, 2.0, -0.5, 3.0) == (-0.5, 2.0)
    with pytest.raises(R.Inconsistent):
        R.interval_conjunction(-1.0, 0.0, 0.5, 1.0)


def test_interval_infinite_ends():
    """Rule 7.1 item 6 for abs.interval: an exact zero factor gives 0, a NaN
    lower end is -inf and a NaN upper end +inf, so no NaN escapes, and the
    enclosure holds for any real offset in an unbounded interval. In the
    case a = 0, b = 1, p in [0, inf), q in [-2, -1] the offset p(1 + q) is
    unbounded below and the finite corners give 0. The infinite corners give
    -inf without a NaN, because a +inf term of a lower end is rounded down to
    the largest finite number first. A NaN does arise when an infinite value
    is converted (inf - inf in R-CONVERT.I's local offset): reading it as
    -inf (lower) and +inf (upper) keeps the interval sound; a NaN lower end
    would also be dropped silently by Python's min."""
    cases = [(2.0, -3.0, 0.0, math.inf, -1.0, 1.0), (0.0, 1.0, -1.0, 1.0, -math.inf, 0.0),
             (1.0, 0.0, -math.inf, math.inf, 0.0, 0.0), (-2.0, 5.0, 1.0, math.inf, -math.inf, -1.0),
             (0.0, 1.0, 0.0, math.inf, -2.0, -1.0)]
    for a, b, alo, ahi, blo, bhi in cases:
        lo, hi = R.iv_mul(0.0, 0.0, a, b, alo, ahi, blo, bhi)
        assert lo == lo and hi == hi  # not NaN
        for p in [v for v in (alo, ahi, -1e300, -1.0, 0.0, 1.0, 1e300) if alo <= v <= ahi and math.isfinite(v)]:
            for q in [v for v in (blo, bhi, -1e300, -1.0, 0.0, 1.0, 1e300) if blo <= v <= bhi and math.isfinite(v)]:
                off = (F(a) + F(p)) * (F(b) + F(q)) - F(a) * F(b)
                assert (lo == -math.inf or F(lo) <= off) and (hi == math.inf or off <= F(hi))
    assert R.down_end(math.nan) == -math.inf and R.up(math.nan) == math.inf
    for x in (math.inf, -math.inf):  # converting an infinite value: x - y is inf - inf
        assert R.iv_convert(x, x, -1.0, 1.0) == (-math.inf, math.inf)
    lo, _ = R.iv_add(-math.inf, 0.0, math.inf, math.inf, 0.0, 0.0)  # lo = +inf: a producer MUST NOT emit it (section 3), a reader may still get it
    assert lo == -math.inf


def _o_down_end(q):
    return math.nextafter(o_rn(q), -math.inf)


def _o_corners(a, b, plo, phi, qlo, qhi):
    los, his = [], []
    for p, q in ((plo, qlo), (plo, qhi), (phi, qlo), (phi, qhi)):
        t1lo, t2lo, t3lo = _o_down_end(F(a) * F(q)), _o_down_end(F(b) * F(p)), _o_down_end(F(p) * F(q))
        los.append(_o_down_end(F(_o_down_end(F(t1lo) + F(t2lo))) + F(t3lo)))
        t1hi, t2hi, t3hi = o_up(F(a) * F(q)), o_up(F(b) * F(p)), o_up(F(p) * F(q))
        his.append(o_up(F(o_up(F(t1hi) + F(t2hi))) + F(t3hi)))
    return min(los), max(his)


@pytest.mark.parametrize("seed", range(3))
def test_two_ba64_implementations_agree_on_intervals(seed):
    """Rule 7.1 for abs.interval: reference.py and the exact-rational oracle
    give the same bits for R-ADD.I, R-MUL.I and R-MATVEC.I (bit pinning; the
    conformance vectors do not cover the part-2 rules yet)."""
    rng = random.Random(31900 + seed)
    for _ in range(60):
        a, b = rnd_float(rng), rnd_float(rng)
        (alo, ahi), (blo, bhi), (llo, lhi) = _ivl(rng), _ivl(rng), _ivl(rng)
        assert R.iv_add(llo, lhi, alo, ahi, blo, bhi) == (
            _o_down_end(F(_o_down_end(F(llo) + F(alo))) + F(blo)), o_up(F(o_up(F(lhi) + F(ahi))) + F(bhi)))
        rlo, rhi = _o_corners(a, b, alo, ahi, blo, bhi)
        assert R.iv_mul(llo, lhi, a, b, alo, ahi, blo, bhi) == (_o_down_end(F(llo) + F(rlo)), o_up(F(lhi) + F(rhi)))
        n = rng.randint(1, 4)
        row, x = [rnd_float(rng) for _ in range(n)], [rnd_float(rng) for _ in range(n)]
        P, q = [_ivl(rng) for _ in range(n)], [_ivl(rng) for _ in range(n)]
        ends = [_o_corners(row[j], x[j], P[j][0], P[j][1], q[j][0], q[j][1]) for j in range(n)]
        olo, ohi = llo, lhi
        for e_lo, e_hi in ends:
            olo, ohi = _o_down_end(F(olo) + F(e_lo)), o_up(F(ohi) + F(e_hi))
        got = R.iv_matvec([llo], [lhi], [row], x, [[p[0] for p in P]], [[p[1] for p in P]],
                          [v[0] for v in q], [v[1] for v in q])
        assert got == ([olo], [ohi])


# --- Categorical values, decisions, samplers (RC-6) ------------------------------------


def test_categorical_union_tight():
    """R-CAT (Rely-style reference): the output equals its reference unless the
    input differed from its reference or the engine differed from the
    reference emulation on the input it received. The union bound is attained
    when the two events are disjoint, so neither delta may be dropped."""
    ref_emulation = {0: 1, 1: 2, 2: 0}  # the designated reference emulation, a fixed table
    x_ref, dx, df = 0, F(1, 20), F(1, 50)
    space = [(dx, (2, None)), (df, (0, 2)), (1 - dx - df, (0, None))]  # (x received, engine's deviation)

    def y(w):
        x, dev = w
        return ref_emulation[x] if dev is None else dev

    y_ref = ref_emulation[x_ref]
    p = prob(space, lambda w: y(w) != y_ref)
    assert p == dx + df and p <= F(R.r_cat([float(dx)], float(df)))
    assert p > max(dx, df)
    assert R.categorical_error([1, 2, 3], [1, 0, 3]) == [0, 1, 0]
    errs = R.categorical_error(list("routes"), list("rautes"))
    assert 1 <= F(R.c4b("abs", [float(e) for e in errs], "l1")) < 2  # Hamming distance as an l1 bound


def test_threshold_margin():
    """R-THRESHOLD: a decision certified by margin always equals the reference
    decision [x* >= t]. At x + alpha = t nothing is certified, and the
    reference can differ there. At x - alpha = t the exact rule would
    certify, but BA64's down() goes one ULP below an exact result (Rule 7.1),
    so BA64 does not: sound, one ULP conservative. Rounding the lower margin
    to nearest instead would certify a wrong decision."""
    grid = [F(k, 4) for k in range(-8, 9)]
    for xh in grid:
        for t in grid:
            for al in (F(0), F(1, 4), F(1, 2), F(1)):
                y, eps = R.r_threshold(float(xh), float(t), float(al))
                assert y == int(xh >= t)
                if eps == 0:
                    for xs in (xh - al, xh - al / 2, xh, xh + al / 2, xh + al):
                        assert y == int(xs >= t)
    y, eps = R.r_threshold(0.75, 1.0, 0.25)
    assert y == 0 and eps == math.inf and int(F(1) >= 1) == 1  # x* = 1 is within alpha
    assert R.r_threshold(1.25, 1.0, 0.25) == (1, math.inf)  # exact boundary: one ULP conservative
    assert R.r_threshold(1.5, 1.0, 0.25) == (1, 0.0) and R.r_threshold(0.5, 1.0, 0.25) == (0, 0.0)
    xh, al, t = 1 + 2.0 ** -52, 2.0 ** -52 + 2.0 ** -80, 1.0
    assert (xh - al) >= t and F(xh) - F(al) < F(t)  # RN says the margin is there; it is not
    y, eps = R.r_threshold(xh, t, al)
    assert y == 1 and eps == math.inf


def test_choose_needs_condition_delta():
    """R-CHOOSE (y = c ? a : b): only on the event that the decision c equals
    its reference is the output's reference the used operand's, so the
    condition's delta adds. Exact space: c wrong with probability 1/10 and b
    far from a*, so P[fail] = 1/10 exactly."""
    dc = F(1, 10)
    a_ref, b_ref, eps_op = F(1), F(100), 2.0 ** -20
    space = [(dc, 0), (1 - dc, 1)]  # the decision received; its reference is 1 (take a)

    def fails(c):
        eps, _ = R.r_choose(bool(c), eps_op, eps_op)
        return abs((a_ref if c else b_ref) - a_ref) > F(eps)

    p_fail = prob(space, fails)
    assert p_fail == dc
    assert p_fail > F(R.r_choose(True, eps_op, eps_op)[1])
    assert p_fail <= F(R.r_choose(True, eps_op, eps_op, delta_c=float(dc))[1])


@pytest.mark.parametrize("seed", range(4))
def test_tv_events_and_post_processing(seed):
    """dist.tv: for every event A, |Q(A) - P*(A)| <= TV(Q, P*), with equality
    for A = {Q > P*}; post-processing a sample never increases TV (R-SAMPLE-POST)."""
    rng = random.Random(32000 + seed)
    for _ in range(80):
        k = rng.randint(2, 5)

        def dist():
            w = [rng.randint(0, 6) for _ in range(k)]
            w[0] += 1
            return {i: F(x, sum(w)) for i, x in enumerate(w)}

        P, Q = dist(), dist()
        tv = R.tv_distance(P, Q)
        for mask in range(2 ** k):
            A = [i for i in range(k) if mask >> i & 1]
            assert abs(sum(Q[i] for i in A) - sum(P[i] for i in A)) <= tv
        assert sum(Q[i] - P[i] for i in range(k) if Q[i] > P[i]) == tv
        f = {i: rng.randint(0, 2) for i in range(k)}
        assert R.tv_distance(R.pushforward(P, f.get), R.pushforward(Q, f.get)) <= tv


# --- wp1's stddev (RC-11, D-formal-29) ------------------------------------------------------------


def test_stddev_is_not_a_bound():
    """Section 10: a sample sd is not a bound on sigma. X = +-1 fair (sigma 1)
    and n = 2: the sample sd is 0 with probability 1/2, and C9a with sigma = s
    then claims eps = 0 for an error that is always 1, so the claim fails with
    probability at least 1/2 against delta = 1/9. Only a named procedure
    converts a stddev, and the result is capped at modelled."""
    outcomes = [(F(1, 4), (u, v)) for u in (-1, 1) for v in (-1, 1)]
    assert prob(outcomes, lambda w: w[0] == w[1]) == F(1, 2)  # sample sd 0
    eps, delta = R.c9a(0.0, 0.0, 3.0)  # sigma taken as s = 0
    assert F(eps) < 1 and F(1, 2) > F(delta)
    with pytest.raises(R.Inapplicable):
        R.from_stddev(0.0, 2)
    with pytest.raises(R.Inapplicable):
        R.from_stddev(0.5, 2, {"name": "", "sigma_factor": 16.0, "bias_bound": 0.1})
    out = R.from_stddev(0.5, 2, {"name": "example: upper confidence bound on sigma", "sigma_factor": 16.0,
                                 "bias_bound": 0.1})
    assert out["derivation_cap"] == "modelled" and out["sigma"] >= 8.0


# --- Answer to the two adversarial reviews of draft.3 (2026-12-02) ---------------------------
# Each test reproduces a reviewer's counterexample (scratch scripts review-u3-math and
# review-u3-consistency), showing the draft.3 text failing and the revised rule holding.


def test_select_race_charged_at_launch():
    """R-SELECT (math review new defect 1, consistency review new defect 1,
    eca.spec.adaptive P-UNC-8): a fixed set of engines launched together, each
    wrong with probability d independently, a wrong run finishing first and
    its narrow bound passing. Committing the first finisher with only the
    received candidate charged (draft.3's "examined") passes Definition 8.5
    while P[commit and not Acc] = 1 - (1 - d)^K. Charging every attempt at
    launch gives K d, which bounds it."""
    d = F(1, 16)
    rho = 1 - 2.0 ** -4 - 2.0 ** -30  # 1 - rho = 1/16 + 2^-30
    p = F(0)
    for w1, w2 in itertools.product([True, False], repeat=2):  # True: this engine's bound fails
        pr = (d if w1 else 1 - d) * (d if w2 else 1 - d)
        first_wrong = w1 or w2  # a wrong run finishes first and passes
        p += pr if first_wrong else 0
    assert p == F(31, 256) > 1 - F(rho)
    assert R.reliability_evidence(R.select_delta([float(d)]), 0.0, rho, delta_defect=NO_DEFECT)  # draft.3: on receipt
    launched = R.select_delta([float(d)] * 2)  # both launched: both charged
    assert p <= F(launched) and not R.reliability_evidence(launched, 0.0, rho, delta_defect=NO_DEFECT)
    # the consistency review's case: five engines, delta = 1/100, rho = 0.99
    d5 = F(1, 100)
    p5 = sum((F(1) if any(o) else F(0)) * math.prod(d5 if x else 1 - d5 for x in o)
             for o in itertools.product([0, 1], repeat=5))
    assert p5 == 1 - (1 - d5) ** 5 and f"{float(p5):.4f}" == "0.0490"
    assert R.reliability_evidence(R.select_delta([0.01]), 0.0, 0.99, delta_defect=NO_DEFECT) and p5 > F(1, 100)
    assert p5 <= F(R.select_delta([0.01] * 5)) and p5 > F(1, 100)


def test_select_delta_after_conversion_scope_each():
    """R-SELECT and Definition 8.5 (math review new defect 4): delta_i is the
    candidate's delta after conversion to the requirement's form (scope joint,
    the requirement's G). Two prob.abs candidates in scope each, delta 2^-7,
    over |G| = 10 granules: summing the stated deltas gives 2^-6, less than the
    committed bound's own joint delta (C7b) 10 * 2^-7; the converted charges
    sum to 20 * 2^-7."""
    G, d = 10, 2.0 ** -7
    stated = R.select_delta([d, d])
    one_joint = R.c7b(d, G)
    assert F(stated) < F(one_joint)  # the literal reading: below the bound's own delta_B
    charges = [R.prob_charge(d, "each", G)] * 2
    assert F(R.select_delta(charges)) >= 20 * F(d) and R.prob_charge(d, "joint", G) == d
    assert f"{float(R.select_delta(charges)):.3f}" == "0.156"


def test_defect_allowance_per_use_under_retry():
    """Definition 8.5 (math review new defect 2, consistency review new
    defect 6, eca.spec.adaptive Rule A-9 item 4): a per-use allowance counted
    once is re-rolled by retry-until-satisfied. A producer lineage emits a
    false narrow certified bound on 1 use in 64, otherwise a correct bound too
    wide to pass. Counted once, Definition 8.5 passes while the commit is wrong
    with probability 1 - (63/64)^N. Charged per use, inside each attempt's
    charge, only one attempt fits the budget."""
    m = F(1, 64)
    rho = 1 - 2.0 ** -6 - 2.0 ** -30  # 1 - rho = 1/64 + 2^-30
    once = R.delta_defect_total({"L": (float(m), "mutation testing: 1 false pass per 64 uses", "design")})
    assert R.reliability_evidence(R.select_delta([0.0] * 50, committed_deterministic=True, committed_eff="certified"),
                                  0.0, rho, delta_defect=once)  # draft.3: passes
    for N, want in ((5, "0.076"), (20, "0.270"), (50, "0.545"), (200, "0.957")):
        assert f"{float(1 - (1 - m) ** N):.3f}" == want
    per_use = {"L": (float(m), "mutation testing: 1 false pass per 64 uses", "per-use")}
    dd = R.delta_defect_total(per_use)
    assert dd == 0.0  # charged in delta', not here
    charge = R.attempt_charge(0.0, [float(m)])  # a certified deterministic bound, one use of L
    allowed = [N for N in range(1, 60)
               if R.reliability_evidence(R.select_delta([charge] * N, committed_deterministic=True,
                                                        committed_eff="certified", committed_charge=charge),
                                         0.0, rho, delta_defect=dd)]
    assert allowed == [1]
    assert 1 - (1 - m) ** 1 <= 1 - F(rho)
    # the consistency review's probe P4: an always-wrong engine, a verifier that misses
    # each wrong candidate with probability 1/100, retry up to 20 times until it passes
    mv = F(1, 100)
    assert f"{float(1 - (1 - mv) ** 20):.4f}" == "0.1821"
    checks = [R.attempt_charge(0.0, [0.01])] * 20
    assert F(R.select_delta(checks, committed_deterministic=True, committed_eff="certified",
                            committed_charge=checks[0])) >= 1 - (1 - mv) ** 20
    assert not R.reliability_evidence(R.select_delta(checks[:2]), 0.0, 0.99, delta_defect=NO_DEFECT)


def test_defect_lineages_through_provenance():
    """Definition 8.5 (consistency review new defect 7): a design defect in
    the lineage that produced an input can make B false. x comes from L1 with
    a certified bound that a design defect falsifies with probability p;
    y = x + c (c exact) is computed by L2 with R-ADD and committed. Counting
    only L2 leaves p uncounted; the lineages through provenance include L1. A
    bound re-established by a verifier from exact inputs rests on the
    verifier's lineage only (section 6.7)."""
    p = F(1, 200)
    prov = {"x": ("L1", []), "c": ("exact-input", []), "y": ("L2", ["x", "c"])}
    assert R.defect_lineages(prov, "y") == {"L1", "L2", "exact-input"}
    just = "example: a design event, its argument cited"
    only_l2 = R.delta_defect_total({"L2": (0.0, just, "design")})
    rho = 1 - 2.0 ** -9  # 1 - rho = 1/512 < p
    assert R.reliability_evidence(0.0, 0.0, rho, delta_defect=only_l2) and p > 1 - F(rho)  # unsound
    full = R.delta_defect_total({L: (float(p) if L == "L1" else 0.0, just, "design")
                                 for L in R.defect_lineages(prov, "y")})
    assert not R.reliability_evidence(0.0, 0.0, rho, delta_defect=full)
    assert R.reliability_evidence(0.0, 0.0, 0.99, delta_defect=full) and p <= 1 - F(0.99)
    reset = {"x": ("V-posteriori", []), "y": ("L2", ["x"])}  # x's bound re-established from exact data
    assert R.defect_lineages(reset, "y") == {"V-posteriori", "L2"}


def test_evidence_needs_complete_value():
    """Definition 8.5, first bullet (math review new defect 3, consistency
    review RC-4(b)): Rule 3.4 restricts a bound to elements present with
    data, and Definition 8.1 makes Acc false on any other element. Without
    the completeness condition, a value [present, withheld] whose bound
    carries over passes both other bullets while Acc is false with
    probability 1."""
    states = [P_, W_]  # for example a trit5c 243 slot next to a data slot
    assert R.restrict_bound("abs") == "abs"
    eps = R.c4a("abs", 0.125, 2)
    dd = R.delta_defect_total({"L": (2.0 ** -12, "example: formal proof of the checker", "design")})
    assert all(R.satisfies_le(e, 0.25) for e in eps)
    assert R.reliability_evidence(0.0, 2.0 ** -12, 1 - 2.0 ** -8, delta_defect=dd)  # draft.3's two bullets pass
    acc = all(s == P_ for s in states)
    assert not acc  # P[commit and not Acc] = 1 > 2^-8
    assert not R.commit_evidence(states, eps, [0.25, 0.25], 0.0, 2.0 ** -12, 1 - 2.0 ** -8, delta_defect=dd)
    assert R.commit_evidence([P_, P_], eps, [0.25, 0.25], 0.0, 2.0 ** -12, 1 - 2.0 ** -8, delta_defect=dd)
    assert not R.commit_evidence([P_, P_], eps, [0.25, 0.1], 0.0, 2.0 ** -12, 1 - 2.0 ** -8, delta_defect=dd)
    for st in (A_, I_, W_):
        assert R.requirement_outcome(0.0, 2.0 ** -12, dd, 1 - 2.0 ** -8, states=[P_, st]) == "UNMET"


def test_restriction_moments_needs_fixed_presence():
    """Rule 3.4 (math review, last new defect): dist.moments is over all
    outcomes, not pathwise. e = +-1 with probability 1/2 each satisfies
    dist.moments(mu = 0, sigma = 1). A detector invalidates the element
    exactly when e = -1: given presence, E[e] = 1 > mu. With presence fixed in
    advance the moments are unchanged; converted first with C9a, the
    prob.abs bound is pathwise and carries over."""
    space = [(F(1, 2), -1), (F(1, 2), 1)]
    mean, var = _moments(space, lambda e: F(e))
    assert mean == 0 and var == 1
    present = [(p, e) for p, e in space if e == 1]  # the detector removes e = -1
    cond_mean = sum(p * e for p, e in present) / sum(p for p, _ in present)
    assert cond_mean == 1 > 0  # the carried-over moment bound would be false
    with pytest.raises(R.Inapplicable):
        R.restrict_bound("dist.moments")
    eps, delta = R.c9a(0.0, 1.0, 2.0)  # P[|e| > 2] <= 1/4, pathwise
    assert prob(space, lambda e: abs(e) > F(eps)) <= F(delta)
    assert R.restrict_bound("prob.abs") == "prob.abs"


def test_src_includes_own_and_local_sources():
    """Rule 6.4 (math review new defect 6). (1) Two outputs of one bank B from
    exact inputs: with the operation's own sources in the set, both name bank
    B and the licence refuses the cross-value rule (the true sd of e1 + e2 is
    2, the independent rule gives sqrt 2). (2) R-PROB-IND's local factor: an
    input produced earlier by bank B and a local error on bank B, failure
    events disjoint, 1/10 each: the true failure probability is 1/5, the
    independent formula 0.19. The local error's set is now checked."""
    model = R.NoiseModel("readings assumed independent", "modelled")
    s1 = R.src_union([frozenset()], cap=8, own={"bank-B"})
    s2 = R.src_union([frozenset()], cap=8, own={"bank-B"})
    with pytest.raises(R.Inapplicable):
        R.independence_licence([s1, s2], model)
    old1, old2 = frozenset().union(*[frozenset()]), frozenset()  # draft.3: inputs' union only
    lic = R.independence_licence([old1, old2], model)  # what draft.3 granted
    wrong = R.r_moments([1.0, 1.0], [0.0, 0.0], [1.0, 1.0], uncorrelated="disjoint-src", licence=lic)
    assert F(wrong["sigma"]) ** 2 < 4
    sa, sb, s_local = frozenset({"bank-B"}), frozenset({"bank-C"}), frozenset({"bank-B"})
    model2 = R.NoiseModel("banks B and C on separate supplies", "modelled")
    true = F(1, 10) + F(1, 10)
    d_old, _ = R.r_prob_ind([0.1, 0.0], [sa, sb], model2)  # without the local factor's set ...
    assert F(R.r_prob_ind_delta([0.1, 0.0, 0.1])) < true  # ... the formula gives 0.19 < 0.2
    with pytest.raises(R.Inapplicable):
        R.r_prob_ind([0.1, 0.0, 0.1], [sa, sb], model2)  # one set per factor
    with pytest.raises(R.Inapplicable):
        R.r_prob_ind([0.1, 0.0, 0.1], [sa, sb, s_local], model2)  # the local error shares bank B
    assert true <= F(R.r_prob_delta([0.1, 0.0, 0.1]))  # the union rule needs no licence


def test_convert_flush_modes():
    """R-CONVERT (math review new defect 7): u_t|y| + eta_t needs gradual
    underflow on the result. A converter that flushes tiny results violates it
    by up to 2^(p-1); with the converter's mode as a parameter, ftz gives
    u_t|y| + 2^emin_t, and DAZ on the source format is an input conversion
    first (daz_read in the source format)."""
    for fmt, x in ((R.BINARY16, 2.0 ** -15), (R.BINARY32, 2.0 ** -127), (R.BFLOAT16, 1.5 * 2.0 ** -127)):
        y = R.rn_format(F(x), fmt, "ftz")
        assert y == 0
        err = abs(F(x) - y)
        assert err > F(R.convert_local(x, float(y), fmt))  # the gradual rule fails under flushing
        for mode in ("ftz", "ftz+daz"):
            assert err <= F(R.convert_local(x, float(y), fmt, mode))
    rng = random.Random(30800)
    for _ in range(3000):
        fmt = rng.choice([R.BINARY16, R.BINARY32, R.BFLOAT16])
        x = math.ldexp(rng.uniform(0.5, 1), rng.randint(fmt.emin - fmt.p - 2, fmt.emin + 3)) * rng.choice([-1, 1])
        for mode, tin in (("gradual", "after"), ("ftz", "after"), ("ftz", "before")):
            y = R.rn_format(F(x), fmt, mode, tin)
            assert abs(F(x) - y) <= F(R.convert_local(x, float(y), fmt, mode))
    # DAZ on the source format: a binary32 subnormal read as 0 before converting to binary16
    xs = 2.0 ** -140  # subnormal in binary32
    read, alpha = R.daz_read(xs, 0.0, R.BINARY32)
    y = R.rn_format(F(read), R.BINARY16, "ftz+daz")
    assert read == 0.0 and y == 0
    assert abs(F(xs) - y) <= F(R.add_up(alpha, R.convert_local(read, float(y), R.BINARY16, "ftz+daz")))


def test_iv_matvec_row_order_is_pinned():
    """R-MATVEC.I (math review new defect 8): row i is
    (...((l + lo_i1) + lo_i2) + ...) + lo_in, l folded in first, which is what
    the reference and the exact oracle compute. The other reading,
    l + (sum_j lo_ij), differs in bits in most rows, so the text must say which."""
    rng = random.Random(7)
    differ = 0
    for _ in range(2000):
        n = rng.randint(2, 4)
        row = [rng.uniform(-4, 4) for _ in range(n)]
        x = [rng.uniform(-4, 4) for _ in range(n)]
        P = [sorted([rng.uniform(-1e-3, 1e-3), rng.uniform(-1e-3, 1e-3)]) for _ in range(n)]
        q = [sorted([rng.uniform(-1e-3, 1e-3), rng.uniform(-1e-3, 1e-3)]) for _ in range(n)]
        lam = rng.uniform(0, 1e-15)
        got_lo, got_hi = R.iv_matvec([-lam], [lam], [row], x, [[p[0] for p in P]], [[p[1] for p in P]],
                                     [v[0] for v in q], [v[1] for v in q])
        ends = [R._iv_corners(row[j], x[j], P[j][0], P[j][1], q[j][0], q[j][1]) for j in range(n)]
        olo, ohi = -lam, lam
        for e_lo, e_hi in ends:
            olo, ohi = _o_down_end(F(olo) + F(e_lo)), o_up(F(ohi) + F(e_hi))
        assert (got_lo[0], got_hi[0]) == (olo, ohi)
        alt = (R.down_end(-lam + R.sum_down_end([e[0] for e in ends])), R.up(lam + R.sum_up([e[1] for e in ends])))
        differ += alt != (got_lo[0], got_hi[0])
    assert differ > 1000


def test_granule_indices():
    """Definition 2.1: which elements form each granule (as sets), and the
    granules in row-major order of their tile index; the last tile along an
    axis may be partial."""
    def sets(shape, block):
        return [set(g) for g in R.granule_indices(shape, block)]
    assert sets([2, 3], [1, 2]) == [{0, 1}, {2}, {3, 4}, {5}]
    assert sets([2, 2, 2], [2, 1, 2]) == [{0, 1, 4, 5}, {2, 3, 6, 7}]
    assert sets([3, 2], None) == [set(range(6))]
    assert sets([2, 3], [1, 1]) == [{i} for i in range(6)]
    assert sets([3, 1, 2], [2, 1, 1]) == [{0, 2}, {1, 3}, {4}, {5}]
    assert R.granule_indices([], None) == [[0]]


def test_granule_order_is_pinned():
    """Definition 2.1 and Rule 7.1 (math review new defect 8): the elements of
    every granule are taken in row-major order in every sum and norm. Block
    granules of a rank-3 tensor, and C4b's l1 on one granule: another order
    gives other bits."""
    assert R.granule_indices([2, 3], [1, 2]) == [[0, 1], [2], [3, 4], [5]]
    assert R.granule_indices([2, 2, 2], [2, 1, 2]) == [[0, 1, 4, 5], [2, 3, 6, 7]]
    assert R.granule_indices([3, 2], None) == [[0, 1, 2, 3, 4, 5]]
    assert R.granule_indices([2, 2], [1, 1]) == [[0], [1], [2], [3]]
    vals = [2.0 ** -60, 2.0 ** -60, 3.0, 2.0 ** -60, 2.0 ** -61, 1.0, 1.5, 2.0 ** -59]
    g = R.granule_indices([2, 2, 2], [2, 1, 2])[0]  # elements 0, 1, 4, 5
    rowmajor = R.c4b("abs", [vals[i] for i in g], "l1")
    assert rowmajor == o_sum([vals[i] for i in g]) == 1 + 2.0 ** -52
    assert R.c4b("abs", [vals[i] for i in reversed(g)], "l1") == 1 + 3 * 2.0 ** -52  # another order, other bits


def _o_sqrt_up(q: F) -> float:
    """Oracle up(sqrt(q)) = nextUp(RN(sqrt(q))) for a binary64 q, by exact comparison."""
    r = math.sqrt(float(q))
    while F(r) ** 2 > q:
        r = math.nextafter(r, -math.inf)
    while F(math.nextafter(r, math.inf)) ** 2 <= q:
        r = math.nextafter(r, math.inf)
    lo, hi = r, math.nextafter(r, math.inf)  # lo <= sqrt(q) < hi
    if F(lo) ** 2 == q:
        rn = lo
    else:
        mid = (F(lo) + F(hi)) / 2
        rn = lo if mid * mid > q else hi  # sqrt is never exactly at a midpoint
    return math.nextafter(rn, math.inf)


@pytest.mark.parametrize("seed", range(3))
def test_order_is_pinned_selection_and_norms(seed):
    """Rule 7.1 (math review new defect 9; mutants X01-X06): the canonical
    order of R-SELECT's sum (launch order), delta_defect's sum (bytewise
    lineage order), R-PROB's sum, C4b's l1 and l2, the l2 norm and the
    Frobenius norm (row-major) is pinned against an exact-rational oracle.
    vectors.json does not cover these yet; this oracle pins their bits."""
    rng = random.Random(31000 + seed)
    reorder_differs = 0
    for _ in range(80):
        n = rng.randint(3, 6)
        ds = [abs(rnd_float(rng, -60, -2)) for _ in range(n)]
        assert R.select_delta(ds) == o_sum(ds)
        assert R.r_prob_delta(ds) == o_sum(ds)
        assert R.c4b("abs", ds, "l1") == o_sum(ds)
        reorder_differs += o_sum(ds) != o_sum(ds[::-1])
        sq = o_sum([o_mul(e, e) for e in ds])
        assert R.c4b("abs", ds, "l2") == _o_sqrt_up(F(sq))
        assert R.norm_up(ds, "l2") == _o_sqrt_up(F(sq))
        names = [f"lin-{rng.randint(0, 10 ** 6)}" for _ in range(n)]
        allow = {nm: (d, "example justification", "design") for nm, d in zip(names, ds)}
        order = sorted(allow, key=lambda k: k.encode("utf-8"))
        assert R.delta_defect_total(allow) == o_sum([allow[k][0] for k in order])
        rows, cols = rng.randint(2, 3), rng.randint(2, 3)
        M = [[rnd_float(rng, -30, 3) for _ in range(cols)] for _ in range(rows)]
        flat = [a for row in M for a in row]
        assert R.mat_fro_up(M) == _o_sqrt_up(F(o_sum([o_mul(abs(a), abs(a)) for a in flat])))
    assert reorder_differs > 0


def test_evidence_threshold_is_down_one_minus_rho():
    """Definition 8.5 and Rule 7.1 (math review mutant X07): the right side is
    down(1 - rho) = nextDown(RN(1 - rho)), one ULP below RN(1 - rho) even when
    1 - rho is exact. With delta' two ULPs below RN(1 - rho) the left side
    (two up() additions of 0) reaches RN(1 - rho) and the check fails; three
    ULPs below, it passes. Rounding the right side up instead flips the first."""
    for rho in (0.5, 0.9, 0.95, 0.99, 1 - 2.0 ** -10):
        r = 1.0 - rho
        below = [r]
        for _ in range(3):
            below.append(math.nextafter(below[-1], 0.0))
        assert R.sub_down(1.0, rho) == below[1]
        assert not R.reliability_evidence(below[2], 0.0, rho, delta_defect=0.0)
        assert R.reliability_evidence(below[3], 0.0, rho, delta_defect=0.0)


def test_interval_to_moments_sigma_rounded_up():
    """C11d (math review mutant X17): sigma = (hi - lo)/2 is an upper bound,
    so hi - lo is rounded up. lo = -1, hi = 2^-60: rounding the difference
    down gives sigma = 0.5 < (hi - lo)/2 = 0.5 + 2^-61, which is unsound for
    the two-point error at the ends."""
    rng = random.Random(31100)
    cases = [(-1.0, 2.0 ** -60)] + [tuple(sorted([rnd_float(rng, -60, 3), rnd_float(rng, -60, 3)])) for _ in range(500)]
    for lo, hi in cases:
        mu, sigma = R.interval_to_moments(lo, hi)
        assert F(sigma) >= (F(hi) - F(lo)) / 2 and F(mu) >= max(abs(F(lo)), abs(F(hi)))


def test_c4b_l2_upper_bound_exact():
    """C4b with l2 (math review mutant X18): (sum eps_i^2)^(1/2) is an upper
    bound, so the square root is rounded up. eps = (5115064049.25,): with
    down() the root falls below the exact l2 norm."""
    rng = random.Random(31200)
    cases = [[float.fromhex("0x1.30e1aef140000p+32")], [3.0, 4.0], [1.0, 1.0]]
    cases += [[math.ldexp(rng.randint(1, 2 ** rng.randint(1, 53)), rng.randint(-10, 10)) for _ in range(rng.randint(1, 3))]
              for _ in range(3000)]
    for eps in cases:
        b = R.c4b("abs", eps, "l2")
        assert F(b) >= 0 and F(b) ** 2 >= sum(F(e) ** 2 for e in eps)
    bad = R.sqrt_down(R.sum_up([R.mul_up(e, e) for e in cases[0]]))
    assert F(bad) ** 2 < F(cases[0][0]) ** 2  # what rounding the root down would give


def test_interval_convert_inexact_offset():
    """R-CONVERT.I (math review mutant X16): the local offset x - y is computed
    with down() for the lower end and up() for the upper. When x - y is not a
    binary64 number and an input end cancels it, rounding it to nearest loses
    the enclosure: x = 1, y = -3 * 2^-54, lo_x = -(1 + 2^-52) gives a true
    lower end -2^-54, and RN would give -2^-1074."""
    x, y, a = 1.0, -3 * 2.0 ** -54, -(1 + 2.0 ** -52)
    lo, _ = R.iv_convert(x, y, a, a)
    assert F(lo) <= F(a) + F(x) - F(y) == -F(1, 2 ** 54)
    assert F(R.down_end(a + (x - y))) > F(a) + F(x) - F(y)  # the RN reading
    x, y, a = 1.0, -(2.0 ** -54), -1.0
    _, hi = R.iv_convert(x, y, a, a)
    assert F(hi) >= F(a) + F(x) - F(y) == F(1, 2 ** 54)
    assert F(R.up(a + (x - y))) < F(a) + F(x) - F(y)
    rng = random.Random(31300)
    for _ in range(3000):
        x = rnd_float(rng, -5, 60)
        y = rnd_float(rng, -60, 9)
        d = F(x) - F(y)
        ends = sorted([-float(d) * rng.choice([1.0, 1 + 2.0 ** -52, 1 - 2.0 ** -53]), rnd_float(rng, -60, 9)])
        lo, hi = R.iv_convert(x, y, ends[0], ends[1])
        assert F(lo) <= F(ends[0]) + d and F(hi) >= F(ends[1]) + d


def test_seed_nonce_commitment():
    """Rule 3.1 item 2 (consistency review, Rule 3.1 (a)): a commitment to a
    nonce N with seed_k = PRF(N, request id, k) and the index recorded (the
    seed service of eca.spec.adaptive Definition 1.5) meets item 2. The seed
    must match the PRF at the recorded index, and the nonce the commitment."""
    N = bytes(range(32))
    c = R.seed_commitment(N)
    seed3 = R.prf_seed(N, b"req-1", 3)
    ok = R.seeded_derivation("measured", seed3, c, True, nonce=N, request_id=b"req-1", seed_index=3)
    assert ok == "measured"
    assert R.seeded_derivation("certified", seed3, c, True, nonce=N, request_id=b"req-1", seed_index=3) == "modelled"
    assert R.seeded_derivation("measured", seed3, c, True) == "claimed"  # the commitment is to N, not the seed
    for kw in (dict(seed_index=2), dict(seed_index=0), dict(request_id=b"req-2"), dict(nonce=bytes(32))):
        args = dict(nonce=N, request_id=b"req-1", seed_index=3) | kw
        assert R.seeded_derivation("measured", seed3, c, True, **args) == "claimed"
    assert R.seeded_derivation("measured", seed3, c, False, nonce=N, request_id=b"req-1", seed_index=3) == "claimed"
