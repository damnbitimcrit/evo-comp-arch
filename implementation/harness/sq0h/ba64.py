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
import struct
from fractions import Fraction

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


def _exact_element(e, name: str) -> float:
    """One Python or numpy scalar to binary64, exactly, or Inapplicable."""
    if isinstance(e, (bool, np.bool_)):
        return float(e)
    if isinstance(e, (int, np.integer)):
        try:
            f = float(e)
        except OverflowError:
            raise Inapplicable(f"{name}: integer too large for binary64")
        if int(f) != int(e):
            raise Inapplicable(f"{name}: integer {int(e)} is not exactly representable in binary64")
        return f
    if isinstance(e, float) and type(e) is float:
        return e
    if isinstance(e, np.floating):
        if np.dtype(type(e)).itemsize <= 8:
            return float(e)
        f = np.float64(e)
        if np.longdouble(f) != np.longdouble(e):
            raise Inapplicable(f"{name}: extended-precision value {e!r} is not exactly representable in binary64")
        return float(f)
    raise Inapplicable(f"{name}: element of type {type(e).__name__} is not a binary64 number")


def exact_f64(v, name: str = "input") -> np.ndarray:
    """A private binary64 copy of `v`, or Inapplicable if `v` is not binary64 data.

    Version 0.2.1 (review verify-0.2.0, V1 and N1-N2):
    - Python sequences (lists, tuples, nested) are checked element by element
      BEFORE any conversion. numpy would otherwise round a mixed int/float list
      to float64 silently. Ragged sequences are refused.
    - ndarrays are copied once, then checked on the copy, so the caller cannot
      change the data between the check and the use.
    - Only exact ndarrays are accepted. Subclasses (masked arrays, np.matrix)
      are refused: their semantics (masks, 2-D shapes) are not binary64 data.
    - Accepted dtypes: float64 (any byte order), bool, float16 and float32, and
      integers whose every value is exactly representable. Refused: complex,
      longdouble, object, strings and everything else.
    A bound computed for converted data would be a statement about a different
    problem (review dot2-proof F1, dot2-adversarial F2).
    """
    if isinstance(v, np.ndarray):
        if type(v) is not np.ndarray:
            raise Inapplicable(f"{name}: ndarray subclass {type(v).__name__} is not plain binary64 data")
        arr = np.array(v, copy=True)
    elif isinstance(v, (list, tuple)):
        try:
            obj = np.array(v, dtype=object)
        except ValueError:
            raise Inapplicable(f"{name}: ragged sequence")
        if obj.dtype != object:
            raise Inapplicable(f"{name}: unsupported sequence")
        flat = obj.ravel()
        if any(isinstance(e, (list, tuple, np.ndarray)) for e in flat):
            raise Inapplicable(f"{name}: ragged sequence")
        return np.array([_exact_element(e, name) for e in flat], dtype=np.float64).reshape(obj.shape)
    elif isinstance(v, (bool, int, float, np.generic)):
        return np.array(_exact_element(v, name), dtype=np.float64)
    else:
        raise Inapplicable(f"{name}: {type(v).__name__} is not binary64 data")
    kd, size = arr.dtype.kind, arr.dtype.itemsize
    if kd == "f" and size == 8:
        return arr.astype(np.float64, copy=False)
    if kd == "b" or (kd == "f" and size < 8):
        return arr.astype(np.float64)
    if kd in "iu":
        out = arr.astype(np.float64)
        for a_i, f_i in zip(arr.ravel().tolist(), out.ravel().tolist()):
            if abs(a_i) > (1 << 53) and int(f_i) != a_i:
                raise Inapplicable(f"{name}: integer {a_i} is not exactly representable in binary64")
        return out
    raise Inapplicable(f"{name}: dtype {arr.dtype} is not binary64 and does not convert to it exactly")


def exact_scalar(v, name: str = "scalar") -> float:
    """A binary64 scalar equal to `v`, or Inapplicable (no silent rounding)."""
    if isinstance(v, np.ndarray) and v.ndim == 0 and type(v) is np.ndarray:
        v = v[()]
    return _exact_element(v, name)


# ----------------------------------------------------------------------------
# Floating-point mode probes (Rule 7.1 item 7)
# ----------------------------------------------------------------------------

def f64_from_bits(bits: int) -> float:
    """The binary64 number with this bit pattern. No floating-point arithmetic."""
    return struct.unpack("<d", int(bits).to_bytes(8, "little"))[0]


def bits_of(x: float) -> int:
    """The bit pattern of a binary64 number. No floating-point arithmetic."""
    return int.from_bytes(struct.pack("<d", float(x)), "little")


def exact_fraction(x: float) -> Fraction:
    """The exact rational value of a finite binary64 number, decoded from its bits.

    `Fraction(float)` uses float.as_integer_ratio, which does floating-point
    arithmetic and so depends on the FP mode (DAZ would read a subnormal as 0)."""
    b = bits_of(x)
    sign = -1 if b >> 63 else 1
    e = (b >> 52) & 0x7FF
    m = b & ((1 << 52) - 1)
    if e == 0x7FF:
        raise ValueError("not finite")
    if e == 0:
        return Fraction(sign * m, 1 << 1074)
    v = (m | (1 << 52))
    p = e - 1075
    return Fraction(sign * v * (1 << p), 1) if p >= 0 else Fraction(sign * v, 1 << -p)


#: Probes: (name, op, a_bits, b_bits, expected_bits). Operands are built from bit
#: patterns and results compared as bit patterns, never with float ==: under
#: DAZ a comparison itself reads subnormal operands as 0 (review dot2-adversarial
#: F1, 2026-12-02), so a flushed result would compare equal to the subnormal it
#: should have been.
_PROBES = (
    ("rn_tie_up", "add", 0x3FF0000000000000, 0x3CA0000000000000, 0x3FF0000000000000),     # 1 + 2^-53 -> 1
    ("rn_tie_down", "add", 0x3FF0000000000000, 0xBC90000000000000, 0x3FF0000000000000),   # 1 - 2^-54 -> 1
    ("rn_tie_neg", "add", 0xBFF0000000000000, 0xBCA0000000000000, 0xBFF0000000000000),    # -1 - 2^-53 -> -1
    ("rn_nearest", "add", 0x3FF0000000000000, 0x3CA8000000000000, 0x3FF0000000000001),    # 1 + 3*2^-54 -> 1 + 2^-52
    ("no_ftz_div", "div", 0x0010000000000000, 0x4000000000000000, 0x0008000000000000),    # 2^-1022 / 2 -> 2^-1023
    ("no_ftz_sub", "sub", 0x0018000000000000, 0x0010000000000000, 0x0008000000000000),    # 1.5*2^-1022 - 2^-1022
    ("no_daz_mul", "mul", 0x0000000000000001, 0x4000000000000000, 0x0000000000000002),    # 2^-1074 * 2 -> 2^-1073
    ("no_daz_add", "add", 0x0000000000000001, 0x0000000000000001, 0x0000000000000002),    # 2^-1074 + 2^-1074
    ("no_daz_sub", "sub", 0x0000000000000003, 0x0000000000000001, 0x0000000000000002),    # 3*2^-1074 - 2^-1074
)


def fp_mode_report() -> dict:
    """Probe the Python float path and the numpy ufunc path, by bit pattern."""
    import operator
    py_ops = {"add": operator.add, "sub": operator.sub, "mul": operator.mul, "div": operator.truediv}
    np_ops = {"add": np.add, "sub": np.subtract, "mul": np.multiply, "div": np.divide}
    report = {}
    for name, op, a, b, want in _PROBES:
        got_py = bits_of(py_ops[op](f64_from_bits(a), f64_from_bits(b)))
        av = np.array([a], dtype=np.uint64).view(np.float64)
        bv = np.array([b], dtype=np.uint64).view(np.float64)
        got_np = int(np_ops[op](av, bv).view(np.uint64)[0])
        report[f"py.{name}"] = got_py == want
        report[f"np.{name}"] = got_np == want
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
