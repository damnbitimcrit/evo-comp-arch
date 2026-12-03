"""BA64 bound arithmetic, written independently from `eca.spec.uncertainty` section 7.

Source: `architecture/spec/uncertainty.md` Rule 7.1 on `ws/formal` @ 4964e9e
(draft.3), read as text. Formal's executable reference
(`architecture/spec/uncertainty/reference.py`) and ref-impl's `eca/core/ba64.py`
were deliberately NOT read or imported: this module is a second implementation
from the specification, so that agreement on formal's conformance vectors is
evidence about the specification, not a copy checked against itself.

Profile `ba64` (profile 1), as this module reads it:
- up(x o y)   = nextUp(RN(x o y)),   o in {+, -, *, /}; up(sqrt x) likewise.
- down(x o y) = nextDown(RN(x o y)); down(sqrt x) with x < 0 read as 0.
- Terms of a sum and non-negative factors round with the whole; a subtrahend
  or a divisor rounds the opposite way. A value enters as itself (exact).
- Sums are evaluated left to right in increasing index order; the first term
  enters unchanged; the empty sum is 0. Matrix-vector products row by row.
- max(z) is exact. No FMA, no reassociation.
- In an upper bound a zero factor is exact, so 0*(+inf) is 0 before rounding;
  any other NaN is +inf. A NaN in a lower bound makes the rule inapplicable.
- Constants that are not binary64 enter rounded outward; eta = 2^-1075 enters
  as 2^-1074.
- Round-to-nearest-even with gradual underflow is required and is probed at
  start-up (`check_fp_mode`).

Vectorised helpers apply the scalar rule elementwise across independent sums,
so every sum keeps the canonical order. numpy ufuncs are called one operation
at a time (multiply, then add), so no fused multiply-add can occur.
"""
from __future__ import annotations

import math

import numpy as np

INF = math.inf
U64 = 2.0 ** -53          # unit roundoff of binary64, round to nearest
ETA64 = 2.0 ** -1074      # eta = 2^-1075 enters as RU(eta) = 2^-1074 (Rule 7.1 item 5)


class Inapplicable(ArithmeticError):
    """A lower bound that must be positive is not, or a lower bound met a NaN.

    Rule 7.1: the rule is then inapplicable, never silently wrong.
    """


class FPModeError(RuntimeError):
    """The floating-point environment is not RN with gradual underflow."""


# ----------------------------------------------------------------------------
# Floating-point mode probes (Rule 7.1 item 7)
# ----------------------------------------------------------------------------

def _probe_values(xp_mul, xp_add, xp_div):
    """Return a dict of probe name -> bool (True means the probe passed)."""
    one = 1.0
    tiny = 2.0 ** -1074          # least subnormal
    minnorm = 2.0 ** -1022
    return {
        # Round up (and toward +inf) would give 1 + 2^-52.
        "rn_tie_up": xp_add(one, 2.0 ** -53) == one,
        # Round down / toward zero would give 1 - 2^-53.
        "rn_tie_down": xp_add(one, -(2.0 ** -54)) == one,
        # Round down on negatives would give -1 - 2^-52.
        "rn_tie_neg": xp_add(-one, -(2.0 ** -53)) == -one,
        # Not a tie: must round to the nearer neighbour (catches toward-zero).
        "rn_nearest": xp_add(one, 3.0 * 2.0 ** -54) == one + 2.0 ** -52,
        # Flush-to-zero would make this 0.
        "no_ftz": xp_div(minnorm, 2.0) == 2.0 ** -1023,
        # Denormals-are-zero would read `tiny` as 0.
        "no_daz": xp_mul(tiny, 2.0) == 2.0 ** -1073,
        "no_daz_add": xp_add(tiny, tiny) == 2.0 ** -1073,
    }


def fp_mode_report() -> dict:
    """Probe both the Python float path and the numpy ufunc path."""
    py = _probe_values(lambda a, b: a * b, lambda a, b: a + b, lambda a, b: a / b)

    def npwrap(f):
        def g(a, b):
            return float(f(np.array([a], dtype=np.float64), np.array([b], dtype=np.float64))[0])
        return g

    nps = _probe_values(npwrap(np.multiply), npwrap(np.add), npwrap(np.divide))
    report = {f"py.{k}": bool(v) for k, v in py.items()}
    report.update({f"np.{k}": bool(v) for k, v in nps.items()})
    return report


def check_fp_mode() -> dict:
    """Raise FPModeError unless every probe passes; return the report."""
    rep = fp_mode_report()
    bad = [k for k, v in rep.items() if not v]
    if bad:
        raise FPModeError("floating-point mode is not RN with gradual underflow: failed " + ", ".join(bad))
    return rep


# ----------------------------------------------------------------------------
# Scalar operations
# ----------------------------------------------------------------------------

def _nu(x: float) -> float:
    return math.nextafter(x, INF)


def _nd(x: float) -> float:
    return math.nextafter(x, -INF)


def add_up(a: float, b: float) -> float:
    s = a + b
    if s != s:
        return INF
    return _nu(s)


def sub_up(a: float, b: float) -> float:
    s = a - b
    if s != s:
        return INF
    return _nu(s)


def mul_up(a: float, b: float) -> float:
    """Upper bound of a*b for non-negative magnitudes a, b (Rule 7.1 item 6)."""
    if a == 0.0 or b == 0.0:
        return _nu(0.0)
    p = a * b
    if p != p:
        return INF
    return _nu(p)


def div_up(a: float, b: float) -> float:
    """Upper bound of a/b; `b` must be a positive lower bound."""
    if not b > 0.0:
        raise Inapplicable(f"divisor lower bound {b!r} is not positive")
    q = a / b
    if q != q:
        return INF
    return _nu(q)


def sqrt_up(a: float) -> float:
    if a != a:
        return INF
    return _nu(math.sqrt(a))


def add_down(a: float, b: float) -> float:
    s = a + b
    if s != s:
        raise Inapplicable("NaN in a lower bound")
    return _nd(s)


def sub_down(a: float, b: float) -> float:
    s = a - b
    if s != s:
        raise Inapplicable("NaN in a lower bound")
    return _nd(s)


def mul_down(a: float, b: float) -> float:
    if a == 0.0 or b == 0.0:
        return _nd(0.0)
    p = a * b
    if p != p:
        raise Inapplicable("NaN in a lower bound")
    return _nd(p)


def div_down(a: float, b: float) -> float:
    if b != b or a != a:
        raise Inapplicable("NaN in a lower bound")
    q = a / b
    if q != q:
        raise Inapplicable("NaN in a lower bound")
    return _nd(q)


def sqrt_down(a: float) -> float:
    if a != a:
        raise Inapplicable("NaN in a lower bound")
    return _nd(math.sqrt(max(a, 0.0)))


def sum_up(terms) -> float:
    terms = list(terms)
    if not terms:
        return 0.0
    s = terms[0]
    for t in terms[1:]:
        s = add_up(s, t)
    return s


def sum_down(terms) -> float:
    terms = list(terms)
    if not terms:
        return 0.0
    s = terms[0]
    for t in terms[1:]:
        s = add_down(s, t)
    return s


def gamma_up(n: int, u: float = U64) -> float:
    """Upper bound of gamma_n = n u / (1 - n u)."""
    nu = mul_up(float(n), u)
    d = sub_down(1.0, nu)
    if not d > 0.0:
        raise Inapplicable(f"gamma_{n}: n u >= 1")
    return div_up(nu, d)


# ----------------------------------------------------------------------------
# Vectorised elementwise operations (independent sums only)
# ----------------------------------------------------------------------------

def vup(x: np.ndarray) -> np.ndarray:
    x = np.where(np.isnan(x), np.inf, x)
    return np.nextafter(x, np.inf)


def vdown(x: np.ndarray) -> np.ndarray:
    if np.isnan(x).any():
        raise Inapplicable("NaN in a lower bound")
    return np.nextafter(x, -np.inf)


def vadd_up(a, b):
    return vup(np.add(a, b))


def vsub_up(a, b):
    return vup(np.subtract(a, b))


def vadd_down(a, b):
    return vdown(np.add(a, b))


def vsub_down(a, b):
    return vdown(np.subtract(a, b))


def vmul_up(a, b):
    """Elementwise upper bound of a*b, non-negative magnitudes."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    with np.errstate(invalid="ignore", over="ignore"):
        p = np.multiply(a, b)
    zero = (a == 0.0) | (b == 0.0)
    p = np.where(zero, 0.0, p)
    return vup(p)


def vmul_down(a, b):
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    with np.errstate(invalid="ignore", over="ignore"):
        p = np.multiply(a, b)
    zero = (a == 0.0) | (b == 0.0)
    p = np.where(zero, 0.0, p)
    return vdown(p)


def rowsum_up(M: np.ndarray) -> np.ndarray:
    """Upper bound of each row's sum, canonical order (column 0 first)."""
    M = np.asarray(M, dtype=np.float64)
    if M.shape[1] == 0:
        return np.zeros(M.shape[0])
    acc = M[:, 0].copy()
    for j in range(1, M.shape[1]):
        acc = vadd_up(acc, M[:, j])
    return acc


def rowsum_down(M: np.ndarray) -> np.ndarray:
    M = np.asarray(M, dtype=np.float64)
    if M.shape[1] == 0:
        return np.zeros(M.shape[0])
    acc = M[:, 0].copy()
    for j in range(1, M.shape[1]):
        acc = vadd_down(acc, M[:, j])
    return acc


# ----------------------------------------------------------------------------
# Norms (infinity norm throughout: induced, cheap)
# ----------------------------------------------------------------------------

def vec_norm_inf(x: np.ndarray) -> float:
    """max |x_i|, exact (no rounding). Raises on non-finite entries."""
    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return 0.0
    return float(np.max(np.abs(x)))


def mat_norm_inf_up(A: np.ndarray) -> float:
    return float(np.max(rowsum_up(np.abs(A))))


def mat_norm_inf_down(A: np.ndarray) -> float:
    return float(np.max(rowsum_down(np.abs(A))))


# ----------------------------------------------------------------------------
# Linear-solve quantities (uncertainty section 6.3)
# ----------------------------------------------------------------------------

def residual_rn(A: np.ndarray, b: np.ndarray, x: np.ndarray) -> np.ndarray:
    """r_hat = fl(b - A x) in RN, canonical order: dot product first, no FMA."""
    A = np.asarray(A, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    x = np.asarray(x, dtype=np.float64)
    n = A.shape[1]
    acc = np.multiply(A[:, 0], x[0])
    for j in range(1, n):
        acc = np.add(acc, np.multiply(A[:, j], x[j]))
    return np.subtract(b, acc)


def residual_norm_bound_inf(A, b, x, u_r: float = U64, rhat: np.ndarray | None = None) -> float:
    """Upper bound of ||r||_inf, r = b - A x exact, from the computed residual.

    ||r|| <= ||r_hat|| + gamma_{n+1} || |b| + |A||x| || + (n+1) eta (1 + gamma_{n+1}).
    `u_r` is the unit roundoff of the arithmetic that computed r_hat; this
    implementation computes r_hat in binary64 only, so u_r must be 2^-53.
    """
    A = np.asarray(A, dtype=np.float64)
    n = A.shape[1]
    if rhat is None:
        rhat = residual_rn(A, b, x)
    rn = vec_norm_inf(rhat)
    absA = np.abs(A)
    absx = np.abs(np.asarray(x, dtype=np.float64))
    # (|A||x|)_i = sum_j up(|a_ij| |x_j|), canonical order
    acc = vmul_up(absA[:, 0], absx[0])
    for j in range(1, n):
        acc = vadd_up(acc, vmul_up(absA[:, j], absx[j]))
    s = vadd_up(np.abs(np.asarray(b, dtype=np.float64)), acc)
    N = float(np.max(s))
    g = gamma_up(n + 1, u_r)
    term_b = mul_up(g, N)
    term_c = mul_up(mul_up(float(n + 1), ETA64), add_up(1.0, g))
    return add_up(add_up(rn, term_b), term_c)


def backward_error_inf_up(A, b, x, r_bound: float) -> float:
    """Upper bound of eta(x) = ||r|| / (||A|| ||x|| + ||b||) (Theorem 6.2), inf-norm."""
    Alo = mat_norm_inf_down(A)
    xn = vec_norm_inf(x)
    bn = vec_norm_inf(b)
    den = add_down(mul_down(Alo, xn), bn)
    return div_up(r_bound, den)


def theta_inf_up(A, R) -> float:
    """Upper bound of ||I - R A||_inf by entrywise enclosure (section 6.3)."""
    A = np.asarray(A, dtype=np.float64)
    R = np.asarray(R, dtype=np.float64)
    n = A.shape[0]
    with np.errstate(invalid="ignore", over="ignore"):
        p = np.multiply.outer(R[:, 0], A[0, :])
    s_plus = vup(p)
    s_minus = vdown(p)
    for k in range(1, n):
        with np.errstate(invalid="ignore", over="ignore"):
            p = np.multiply.outer(R[:, k], A[k, :])
        s_plus = vadd_up(s_plus, vup(p))
        s_minus = vadd_down(s_minus, vdown(p))
    eye = np.eye(n)
    lo = vsub_down(eye, s_plus)
    hi = vsub_up(eye, s_minus)
    m = np.maximum(np.abs(lo), np.abs(hi))
    return float(np.max(rowsum_up(m)))


def inv_norm_bound_inf_up(A, R, theta: float | None = None) -> float:
    """Certified upper bound of ||A^-1||_inf = ||R|| / (1 - theta), theta < 1."""
    if theta is None:
        theta = theta_inf_up(A, R)
    if not theta < 1.0:
        raise Inapplicable(f"theta = {theta!r} >= 1: R is not a good enough inverse")
    Rn = mat_norm_inf_up(R)
    den = sub_down(1.0, theta)
    return div_up(Rn, den)


def solve_forward_bound_inf(N: float, r_bound: float, eps_A: float, eps_b: float, x) -> float:
    """Theorem 6.1: ||x - x*|| <= N/(1 - N eps_A) * (||r|| + eps_b + eps_A ||x||)."""
    xn = vec_norm_inf(x)
    t = mul_up(N, eps_A)
    den = sub_down(1.0, t)
    if not den > 0.0:
        raise Inapplicable("||A^-1|| eps_A >= 1: the perturbed matrix may be singular")
    f = div_up(N, den)
    s = add_up(add_up(r_bound, eps_b), mul_up(eps_A, xn))
    return mul_up(f, s)
