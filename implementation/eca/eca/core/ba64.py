"""BA64 bound arithmetic (eca.spec.uncertainty 1.0.0-draft.3, Rule 7.1),
vectorized over NumPy arrays.

Semantics are those of the Formal session's scalar reference
(`vendor/formal_636a286/architecture/spec/uncertainty/reference.py`), bit for
bit, including the canonical evaluation order:
- `up(x) = nextUp(RN(x))`, `down(x) = nextDown(RN(x))`; NaN in an upper bound
  is +inf; NaN in a lower bound makes the rule inapplicable;
- a zero factor in an upper-bound product is exact (0 * inf = 0);
- sums run left to right, first term unchanged, empty sum 0;
- matrix-vector products row by row, each row a canonical sum.

Vectorization runs *across* independent sums (rows, granules), never inside
one, so the order of every individual sum stays canonical. A vectorized call
raises `Inapplicable` iff the reference raises for at least one element.

One deliberate difference from the reference, on NaN inputs only: the
reference takes `max` with Python's `max()`, whose result on a NaN depends on
where the NaN sits (a leading NaN wins, a later one is ignored). Ignoring a
NaN entry in an upper-bound norm is unsound, so here `norm_up(.., "max")` and
`mat_inf_up` read a NaN as +inf (Rule 7.1 item 6) and `norm_down(.., "max")`
and `mat_inf_down` raise `Inapplicable` (a NaN lower bound). On NaN-free
inputs every function is bit-identical to the reference. Recorded in
notes/friction-uncertainty.md (F-U1).

PROTOTYPE LIMITS: BA64 runs on the host's binary64 hardware through NumPy and
CPython (both checked at import, Rule 7.1 item 7). Canonical sums are an O(n)
loop: a Python-float loop for a few long sums, a NumPy vector loop across many
independent sums. Absolute speed is Python speed.

Tests: `tests/test_ba64.py` compares every function with the reference, bit
for bit, on random and adversarial inputs.
"""
from __future__ import annotations

import math
from fractions import Fraction

import numpy as np

INF = math.inf
MAX64 = float.fromhex("0x1.fffffffffffffp+1023")
ETA64_UP = math.nextafter(0.0, INF)       # RU(2^-1075) = 2^-1074
U64 = 2.0 ** -53

# Below this many independent sums, a canonical sum runs as a Python-float
# loop (about 0.1 us per term); above it, as a NumPy loop across the sums
# (about 2 us per step, shared by all sums). Same bits either way.
_PY_SUM_MAX_ROWS = 24


class Inapplicable(ValueError):
    """A rule's hypothesis failed, or a lower bound is NaN: the rule says nothing."""


# Start-up probes, identical to the reference's FP_PROBES (tests check it):
# (what it guards, op, a, b, result under RN-even binary64, gradual underflow).
FP_PROBES = [
    ("round to nearest, tie to even (down)", "+", "0x1p+0", "0x1p-53", "0x1p+0"),
    ("round to nearest (0.75 ulp rounds up)", "+", "0x1p+0", "0x1.8p-53", "0x1.0000000000001p+0"),
    ("round to nearest, tie to even (up)", "+", "0x1.0000000000001p+0", "0x1p-53", "0x1.0000000000002p+0"),
    ("round to nearest (negative)", "-", "-0x1p+0", "0x1p-53", "-0x1p+0"),
    ("no FTZ: subnormal product", "*", "0x1p-1022", "0x1p-1", "0x1p-1023"),
    ("no FTZ: subnormal difference", "-", "0x1.8p-1022", "0x1p-1022", "0x1p-1023"),
    ("no DAZ: subnormal factor", "*", "0x1p-1074", "0x1p+1000", "0x1p-74"),
    ("no DAZ: subnormal addends", "+", "0x1.8p-1023", "0x1.8p-1023", "0x1.8p-1022"),
]
# Backwards-compatible name (op, a, b, want), as in the first version.
_FP_PROBES = [p[1:] for p in FP_PROBES]


def check_fp_environment() -> None:
    """Rule 7.1 item 7: refuse to compute bounds unless RN-even, gradual
    underflow (no FTZ, no DAZ) and binary64 storage hold, for NumPy's vector
    path (full SIMD width and the scalar tail) as well as Python floats."""
    h = float.fromhex
    ops = {"+": np.add, "-": np.subtract, "*": np.multiply}
    pyops = {"+": lambda x, y: x + y, "-": lambda x, y: x - y, "*": lambda x, y: x * y}
    bad = []
    for name, op, a, b, want in FP_PROBES:
        for width in (1, 4, 17):
            va = np.full(width, h(a))
            vb = np.full(width, h(b))
            if not np.all(ops[op](va, vb) == h(want)):
                bad.append(f"numpy[{width}] {name}")
        if pyops[op](h(a), h(b)) != h(want):
            bad.append(f"python {name}")
    big = h("0x1p+53")
    if (big + 1.0) - big != 0.0:
        bad.append("python binary64 storage (no extended precision)")
    if not np.all((np.full(4, big) + 1.0) - big == 0.0):
        bad.append("numpy binary64 storage (no extended precision)")
    if bad:
        raise RuntimeError("BA64 floating-point mode check failed: " + "; ".join(bad))


check_fp_environment()


def _a(x) -> np.ndarray:
    return np.asarray(x, dtype=np.float64)


def _out(r):
    r = np.asarray(r)
    return r if r.ndim else float(r)


def up(x):
    x = _a(x)
    with np.errstate(all="ignore"):
        r = np.nextafter(x, INF)
    r = np.where(np.isnan(x) | (x == INF), INF, r)
    return _out(r)


def down(x):
    x = _a(x)
    if np.any(np.isnan(x)):
        raise Inapplicable("NaN in a lower-bound computation")
    with np.errstate(all="ignore"):
        r = np.nextafter(x, -INF)
    r = np.where(x == -INF, -INF, r)
    return _out(r)


def add_up(a, b):
    with np.errstate(all="ignore"):
        return up(_a(a) + _a(b))


def sub_up(a, b):
    with np.errstate(all="ignore"):
        return up(_a(a) - _a(b))


def add_down(a, b):
    with np.errstate(all="ignore"):
        return down(_a(a) + _a(b))


def sub_down(a, b):
    with np.errstate(all="ignore"):
        return down(_a(a) - _a(b))


def _mul_upper_rn(a, b):
    a = _a(a)
    b = _a(b)
    with np.errstate(all="ignore"):
        p = a * b
    zero_inf = ((a == 0) & np.isinf(b)) | ((b == 0) & np.isinf(a))
    return np.where(zero_inf, 0.0, p)


def mul_up(a, b):
    return up(_mul_upper_rn(a, b))


def mul_down(a, b):
    with np.errstate(all="ignore"):
        return down(_a(a) * _a(b))


def div_up(a, b):
    b = _a(b)
    if not np.all(b > 0):
        raise Inapplicable("denominator lower bound not positive")
    with np.errstate(all="ignore"):
        return up(_a(a) / b)


def div_down(a, b):
    b = _a(b)
    if not np.all(b > 0):
        raise Inapplicable("denominator not positive")
    with np.errstate(all="ignore"):
        return down(_a(a) / b)


def sqrt_up(a):
    a = _a(a)
    if np.any(a < 0):
        raise Inapplicable("square root of a negative upper bound")
    return up(np.sqrt(np.where(np.isnan(a), INF, a)))


def sqrt_down(a):
    a = _a(a)
    if np.any(np.isnan(a)):
        raise Inapplicable("NaN in a lower-bound computation")
    return down(np.sqrt(np.maximum(a, 0.0)))


# --- canonical sums --------------------------------------------------------------

def _py_sum_up(xs) -> float:
    """Canonical upper-bound sum of a sequence of Python floats (scalar path)."""
    it = iter(xs)
    try:
        s = next(it)
    except StopIteration:
        return 0.0
    nxt = math.nextafter
    for x in it:
        s = s + x
        s = INF if (s != s or s == INF) else nxt(s, INF)
    return s


def _py_sum_down(xs) -> float:
    it = iter(xs)
    try:
        s = next(it)
    except StopIteration:
        return 0.0
    nxt = math.nextafter
    for x in it:
        t = s + x
        if t != t:
            raise Inapplicable("NaN in a lower-bound computation")
        s = nxt(t, -INF)          # nextafter(-inf, -inf) = -inf
    return s


def _py_sum_rn(xs) -> float:
    it = iter(xs)
    try:
        s = next(it)
    except StopIteration:
        return 0.0
    for x in it:
        s = s + x
    return s


def _canon_sum(x, axis, kind: str):
    """Canonical sums along `axis`, vectorized across the other axes."""
    x = np.moveaxis(_a(x), axis, -1)
    lead = x.shape[:-1]
    n = x.shape[-1]
    if n == 0:
        return _out(np.zeros(lead))
    X = x.reshape(-1, n)
    rows = X.shape[0]
    if rows <= _PY_SUM_MAX_ROWS:
        f = {"up": _py_sum_up, "down": _py_sum_down, "rn": _py_sum_rn}[kind]
        with np.errstate(all="ignore"):
            s = np.array([f(r) for r in X.tolist()], dtype=np.float64)
        return _out(s.reshape(lead))
    # NaN is absorbing along a sum (NaN + x = NaN, nextafter(NaN) = NaN), and
    # in the reference a NaN partial sum becomes +inf, which absorbs every
    # later step too (inf + x is inf or NaN -> inf). So the NaN -> +inf
    # replacement (up) or the Inapplicable check (down) can wait until the
    # end of the sum: same bits, same raising cases. With n == 1 no addition
    # happens and the first term enters unchanged, NaN included.
    s = X[:, 0].copy()
    if n == 1:
        return _out(s.reshape(lead))
    with np.errstate(all="ignore"):
        if kind == "up":
            for k in range(1, n):
                s = np.nextafter(s + X[:, k], INF)      # nextafter(inf, inf) = inf
            s[np.isnan(s)] = INF
        elif kind == "down":
            for k in range(1, n):
                s = np.nextafter(s + X[:, k], -INF)
            if np.any(np.isnan(s)):
                raise Inapplicable("NaN in a lower-bound computation")
        else:
            for k in range(1, n):
                s = s + X[:, k]
    return _out(s.reshape(lead))


def sum_up(x, axis: int = -1):
    """Canonical upper-bound sum along `axis` (left to right, first term
    unchanged, empty sum 0). Vectorized across the other axes."""
    return _canon_sum(x, axis, "up")


def sum_down(x, axis: int = -1):
    return _canon_sum(x, axis, "down")


def sum_rn(x, axis: int = -1):
    """Canonical round-to-nearest sum (for r_hat, which is not a bound)."""
    return _canon_sum(x, axis, "rn")


# --- matrix-vector products --------------------------------------------------------

def _mat(M, ncols: int | None = None) -> np.ndarray:
    M = _a(M)
    if M.ndim == 1 and M.size == 0:
        M = M.reshape(0, 0 if ncols is None else ncols)
    if M.ndim != 2:
        raise ValueError(f"expected a matrix, got shape {M.shape}")
    return M


def matvec_up(M, v):
    """(|M| |v|) style upper bound: row i is sum_up_j mul_up(M_ij, v_j).
    Callers pass non-negative magnitudes. Rows are canonical sums (Rule 7.1
    item 3): the products are formed elementwise, then each row is summed
    left to right."""
    v = _a(v).reshape(-1)
    M = _mat(M, v.size)
    m, n = M.shape
    if n != v.size:
        raise ValueError(f"matrix has {n} columns, vector has {v.size} entries")
    if n == 0:
        return np.zeros(m)
    return np.atleast_1d(sum_up(mul_up(M, v[None, :]), axis=1))


def matvec_rn(M, v):
    """Canonical RN matrix-vector product (no FMA, no reassociation)."""
    v = _a(v).reshape(-1)
    M = _mat(M, v.size)
    m, n = M.shape
    if n != v.size:
        raise ValueError(f"matrix has {n} columns, vector has {v.size} entries")
    if n == 0:
        return np.zeros(m)
    with np.errstate(all="ignore"):
        P = M * v[None, :]
    return np.atleast_1d(sum_rn(P, axis=1))


# --- constants and gamma -------------------------------------------------------------

def const_up(c) -> float:
    """RU(c): least binary64 >= c (Rule 7.1 item 5)."""
    q = Fraction(c)
    try:
        f = float(q)
    except OverflowError:
        return INF if q > 0 else -MAX64
    while Fraction(f) < q:
        f = math.nextafter(f, INF)
        if f == INF:
            return INF
    while True:
        g = math.nextafter(f, -INF)
        if g != -INF and Fraction(g) >= q:
            f = g
        else:
            return f


def const_down(c) -> float:
    return -const_up(-Fraction(c))


def gamma_up(n: int, u: float = U64) -> float:
    """Upper bound of gamma_n = n u / (1 - n u)."""
    nu = mul_up(float(n), u)
    den = sub_down(1.0, nu)
    if not den > 0:
        raise Inapplicable("n*u >= 1: gamma_n undefined")
    return div_up(nu, den)


# --- norms -----------------------------------------------------------------------------

def _max_up(a: np.ndarray) -> float:
    """max of non-negative magnitudes; a NaN reads as +inf (see module doc)."""
    if a.size == 0:
        return 0.0
    if np.any(np.isnan(a)):
        return INF
    return float(a.max())


def _max_down(a: np.ndarray) -> float:
    if a.size == 0:
        return 0.0
    if np.any(np.isnan(a)):
        raise Inapplicable("NaN in a lower-bound computation")
    return float(a.max())


def norm_up(v, nu: str) -> float:
    a = np.abs(_a(v)).reshape(-1)
    if nu == "max":
        return _max_up(a)
    if nu == "l1":
        return float(sum_up(a))
    if nu == "l2":
        return float(sqrt_up(sum_up(mul_up(a, a))))
    raise ValueError(nu)


def norm_down(v, nu: str) -> float:
    a = np.abs(_a(v)).reshape(-1)
    if nu == "max":
        return _max_down(a)
    if nu == "l1":
        return float(sum_down(a))
    if nu == "l2":
        return float(sqrt_down(sum_down(mul_down(a, a))))
    raise ValueError(nu)


def vec_inf_up(v) -> float:
    return norm_up(v, "max")


def mat_inf_up(M) -> float:
    """Induced infinity norm (max row sum), upper bound."""
    M = np.abs(_mat(M))
    if M.shape[0] == 0:
        return 0.0
    return _max_up(np.atleast_1d(sum_up(M, axis=1)))


def mat_inf_down(M) -> float:
    """Induced infinity norm, lower bound (down-rounded row sums)."""
    M = np.abs(_mat(M))
    if M.shape[0] == 0:
        return 0.0
    return _max_down(np.atleast_1d(sum_down(M, axis=1)))


def mat_fro_up(M) -> float:
    """Frobenius norm, upper bound; entries in row-major order."""
    return norm_up(_a(M).reshape(-1), "l2")


def satisfies_le(bound: float, threshold: float) -> bool:
    """bound <= threshold, written so that a NaN never satisfies (Rule 7.1)."""
    return bool(bound <= threshold)
