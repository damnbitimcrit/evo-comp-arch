"""eca.core.ba64 against the Formal reference (eca.spec.uncertainty
1.0.0-draft.3, Rule 7.1), bit for bit.

Every function of eca.core.ba64 is compared with its reference counterpart
(`eca.formalref.uncertainty()`) on random inputs spanning every binary64
exponent (raw random bit patterns and log-uniform values), signed zeros,
subnormals, +-inf, NaN and the reference's FP_PROBES operands. Results are
compared as uint64 bit patterns; Inapplicable must be raised in the same
cases (a vectorized call raises iff the reference raises for at least one
element).

The one intended difference (max-based norms on NaN inputs, where the
reference's Python max() is order-dependent) is tested separately in
`test_max_norms_nan_conservative`.
"""
from __future__ import annotations

import math
from fractions import Fraction as F

import numpy as np
import pytest

from eca import formalref
from eca.core import ba64

R = formalref.uncertainty()
HX = float.fromhex
INF = math.inf
NAN = math.nan
MAX = HX("0x1.fffffffffffffp+1023")
TINY = HX("0x1p-1022")
SUB = HX("0x1p-1074")


def bits(x) -> np.ndarray:
    return np.ascontiguousarray(np.asarray(x, dtype=np.float64)).view(np.uint64)


def same_bits(a, b) -> bool:
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    return a.shape == b.shape and np.array_equal(bits(a), bits(b))


SPECIALS = [0.0, -0.0, INF, -INF, NAN, SUB, -SUB, 2 * SUB, MAX, -MAX, TINY, -TINY,
            math.nextafter(TINY, 0.0), -math.nextafter(TINY, 0.0), 1.0, -1.0, 0.5, 2.0,
            2.0 ** -53, 1.0 + 2.0 ** -52, 1.0 - 2.0 ** -53, 3.0, 2.0 ** 1023, 2.0 ** -1023,
            1.5 * 2.0 ** -1023, 2.0 ** -540, 3 * 2.0 ** -540]
for _name, _op, _a, _b, _w in R.FP_PROBES:
    SPECIALS += [HX(_a), HX(_b), HX(_w)]


def rand_floats(rng: np.random.Generator, n: int, specials: bool = True) -> np.ndarray:
    """Mixture: raw 64-bit patterns (all exponents, NaN payloads, inf),
    log-uniform magnitudes over the whole exponent range, subnormals, and
    the special values above."""
    k = n // 4
    raw = rng.integers(0, 2 ** 63, size=k, dtype=np.uint64) * np.uint64(2) + \
        rng.integers(0, 2, size=k, dtype=np.uint64)
    raw = raw.view(np.float64)
    sign = rng.choice([-1.0, 1.0], size=k)
    logu = sign * np.ldexp(rng.uniform(1.0, 2.0, k), rng.integers(-1074, 1024, k))
    subn = rng.choice([-1.0, 1.0], size=k) * rng.integers(1, 2 ** 52, size=k).astype(np.float64) * SUB
    near1 = rng.choice([-1.0, 1.0], size=k) * np.ldexp(rng.uniform(1.0, 2.0, k), rng.integers(-60, 60, k))
    parts = [raw, logu, subn, near1]
    if specials:
        parts.append(np.array(SPECIALS))
    x = np.concatenate(parts)
    rng.shuffle(x)
    return x


def ref_call(fn, *args):
    """(result, raised?) of a reference scalar call."""
    try:
        return fn(*args), False
    except R.Inapplicable:
        return None, True


# --- start-up check and constants --------------------------------------------------


def test_fp_probes_and_constants_match_reference():
    """Catches a drift between this module's start-up probes or constants and
    the reference's (Rule 7.1 item 7, item 5)."""
    ba64.check_fp_environment()
    assert ba64.FP_PROBES == R.FP_PROBES
    assert ba64._FP_PROBES == [p[1:] for p in R.FP_PROBES]
    assert same_bits(ba64.ETA64_UP, R.ETA64_UP) and ba64.ETA64_UP == HX("0x1p-1074")
    assert ba64.U64 == R.U64 and ba64.MAX64 == R.MAX64
    assert issubclass(ba64.Inapplicable, ValueError)


# --- elementwise operations ---------------------------------------------------------

UNARY = [("up", ba64.up, R.up), ("down", ba64.down, R.down),
         ("sqrt_up", ba64.sqrt_up, R.sqrt_up), ("sqrt_down", ba64.sqrt_down, R.sqrt_down)]
BINARY = [("add_up", ba64.add_up, R.add_up), ("sub_up", ba64.sub_up, R.sub_up),
          ("add_down", ba64.add_down, R.add_down), ("sub_down", ba64.sub_down, R.sub_down),
          ("mul_up", ba64.mul_up, R.mul_up), ("mul_down", ba64.mul_down, R.mul_down),
          ("div_up", ba64.div_up, R.div_up), ("div_down", ba64.div_down, R.div_down)]


@pytest.mark.parametrize("name,mine,ref", UNARY, ids=[u[0] for u in UNARY])
def test_unary_bit_for_bit(name, mine, ref):
    """Each unary BA64 operation, element by element and vectorized, against
    the reference. Catches: NaN not mapped to +inf in up (or to Inapplicable
    in down), a missing nextUp/nextDown, sqrt_down not reading x < 0 as 0,
    -inf mishandled, and a vectorized path that differs from the scalar."""
    rng = np.random.default_rng(100 + len(name))
    x = rand_floats(rng, 4000)
    want, raised = [], []
    for v in x.tolist():
        r, e = ref_call(ref, v)
        raised.append(e)
        want.append(r if not e else 0.0)
        if e:
            with pytest.raises(ba64.Inapplicable):
                mine(v)
        else:
            got = mine(v)
            assert isinstance(got, float)
            assert same_bits(got, r), (name, v.hex(), got, r)
    raised = np.array(raised)
    ok = ~raised
    assert same_bits(mine(x[ok]), np.array(want)[ok])
    assert same_bits(mine(x[ok].reshape(-1, 1)), np.array(want)[ok].reshape(-1, 1))  # shape kept
    if raised.any():
        with pytest.raises(ba64.Inapplicable):
            mine(x)
    assert raised.any() == (name in ("down", "sqrt_up", "sqrt_down"))


def _pairs(rng: np.random.Generator, n: int) -> tuple[np.ndarray, np.ndarray]:
    a = rand_floats(rng, n)
    b = rand_floats(rng, n)[: a.size]
    a = a[: b.size]
    # Adversarial pairs: RN ties, half-ulp addends, overflow, underflow,
    # 0 * inf, inf - inf, subnormal results.
    adv = [(1.0, 2.0 ** -53), (1.0, 1.5 * 2.0 ** -53), (1.0 + 2.0 ** -52, 2.0 ** -53),
           (-1.0, 2.0 ** -53), (MAX, MAX), (-MAX, -MAX), (MAX, 2.0), (2.0 ** -540, 3 * 2.0 ** -540),
           (0.0, INF), (INF, 0.0), (-0.0, INF), (0.0, -INF), (INF, -INF), (INF, INF), (NAN, 0.0),
           (0.0, NAN), (NAN, INF), (1.5 * 2.0 ** -1022, -(2.0 ** -1022)), (SUB, 0.5), (SUB, 2.0 ** 1000),
           (-0.0, -0.0), (0.0, -0.0), (-0.0, 0.0), (1e308, 10.0), (1e-308, 1e-10), (3.0, 0.0), (0.0, 0.0),
           (1.0, INF), (INF, 1e-300), (-1.0, 0.0), (1.0, -0.0)]
    for _name, _op, x, y, _w in R.FP_PROBES:
        adv.append((HX(x), HX(y)))
    aa = np.concatenate([a, [p[0] for p in adv]])
    bb = np.concatenate([b, [p[1] for p in adv]])
    return aa, bb


@pytest.mark.parametrize("name,mine,ref", BINARY, ids=[b[0] for b in BINARY])
def test_binary_bit_for_bit(name, mine, ref):
    """Each binary BA64 operation against the reference. Catches: 0 * inf
    not exact in mul_up (Rule 7.1 item 6: up(0*inf) = nextUp(0)), NaN in an
    upper bound not read as +inf, a NaN lower bound or a non-positive divisor
    not raising, overflow mishandled, FMA or a different rounding direction."""
    rng = np.random.default_rng(200 + len(name))
    a, b = _pairs(rng, 3000)
    want, raised = [], []
    for x, y in zip(a.tolist(), b.tolist()):
        r, e = ref_call(ref, x, y)
        raised.append(e)
        want.append(r if not e else 0.0)
        if e:
            with pytest.raises(ba64.Inapplicable):
                mine(x, y)
        else:
            got = mine(x, y)
            assert same_bits(got, r), (name, x.hex(), y.hex(), got, r)
    raised = np.array(raised)
    ok = ~raised
    assert same_bits(mine(a[ok], b[ok]), np.array(want)[ok])
    # Broadcasting a scalar against a vector gives the same bits.
    if ok.sum() > 3:
        x0 = float(a[ok][0])
        bb = b[ok]
        exp = []
        good = True
        for y in bb.tolist():
            r, e = ref_call(ref, x0, y)
            if e:
                good = False
                break
            exp.append(r)
        if good:
            assert same_bits(mine(x0, bb), np.array(exp))
    if raised.any():
        with pytest.raises(ba64.Inapplicable):
            mine(a, b)


def test_zero_times_inf_and_nan_conventions():
    """Rule 7.1 item 6 (spec test_nan_conventions), vectorized. Catches a
    mul_up that returns NaN or +inf for an exact zero factor."""
    a = np.array([0.0, -0.0, INF, 0.0, 2.0])
    b = np.array([INF, INF, 0.0, -INF, INF])
    got = ba64.mul_up(a, b)
    assert same_bits(got, [SUB, SUB, SUB, SUB, INF])
    assert ba64.add_up(INF, -INF) == INF and ba64.sub_up(INF, INF) == INF
    assert ba64.div_up(INF, INF) == INF and ba64.up(NAN) == INF and ba64.sqrt_up(NAN) == INF
    for f, args in [(ba64.down, (NAN,)), (ba64.mul_down, (0.0, INF)), (ba64.sub_down, (INF, INF)),
                    (ba64.sqrt_down, (NAN,)), (ba64.div_up, (1.0, NAN)), (ba64.div_down, (1.0, 0.0))]:
        with pytest.raises(ba64.Inapplicable):
            f(*args)
    assert not ba64.satisfies_le(NAN, 1.0) and ba64.satisfies_le(1.0, 1.0)


# --- canonical sums --------------------------------------------------------------------

SUMS = [("sum_up", ba64.sum_up, R.sum_up), ("sum_down", ba64.sum_down, R.sum_down),
        ("sum_rn", ba64.sum_rn, R.sum_rn)]


def _sum_rows(rng: np.random.Generator, rows: int, n: int, special_p: float) -> np.ndarray:
    X = np.ldexp(rng.uniform(0.5, 1.0, (rows, n)) * rng.choice([-1.0, 1.0], (rows, n)),
                 rng.integers(-80, 80, (rows, n)))
    if special_p:
        mask = rng.random((rows, n)) < special_p
        X[mask] = rng.choice(np.array(SPECIALS), size=int(mask.sum()))
    return X


def _check_sums(mine, ref, X: np.ndarray) -> None:
    want, raised = [], []
    for row in X.tolist():
        r, e = ref_call(ref, row)
        raised.append(e)
        want.append(r if not e else 0.0)
    raised = np.array(raised)
    if raised.any():
        with pytest.raises(ba64.Inapplicable):
            mine(X, axis=1)
    ok = ~raised
    assert same_bits(mine(X[ok], axis=1), np.array(want)[ok])
    assert same_bits(mine(X[ok].T, axis=0), np.array(want)[ok])          # other axis
    for i in np.nonzero(ok)[0][:5]:
        got = mine(X[i])
        assert isinstance(got, float) and same_bits(got, want[i])        # 1-D input


@pytest.mark.parametrize("name,mine,ref", SUMS, ids=[s[0] for s in SUMS])
@pytest.mark.parametrize("n", [0, 1, 2, 3, 17, 300])
def test_sums_bit_for_bit(name, mine, ref, n):
    """Canonical sums of lengths 0, 1, 2 and long, row by row, on both code
    paths (Python loop for few rows, NumPy loop for many). Catches: the first
    term rounded (it must enter unchanged; spec mutant M26), a reversed or
    pairwise order (M25), the empty sum not 0, NaN handling in up/down sums,
    and the 1-D crash of the first version (fixed: a 0-d accumulator turned
    into a NumPy scalar)."""
    rng = np.random.default_rng(300 + n + len(name))
    for rows in (1, 5, ba64._PY_SUM_MAX_ROWS + 9):
        for special_p in (0.0, 0.05):
            _check_sums(mine, ref, _sum_rows(rng, rows, n, special_p))


def test_sums_adversarial():
    """Hand-picked sums: V07, overflow, inf - inf, -inf + finite (up gives
    -MAX), a lone NaN (first term unchanged), signed zeros, subnormals.
    Catches the same bugs as above on edge values."""
    cases = [[1.0, 2.0 ** -60, 2.0 ** -60, 2.0 ** -60], [MAX, MAX, 1.0], [INF, -INF], [-INF, 1.0],
             [NAN], [NAN, 1.0], [1.0, NAN], [-0.0], [-0.0, -0.0], [0.0, -0.0], [SUB, SUB, -SUB],
             [TINY, -TINY], [1.5 * 2.0 ** -1023, 1.5 * 2.0 ** -1023], [], [-MAX, -MAX], [INF], [-INF]]
    for name, mine, ref in SUMS:
        for c in cases:
            r, e = ref_call(ref, list(c))
            if e:
                with pytest.raises(ba64.Inapplicable):
                    mine(np.array(c))
            else:
                assert same_bits(mine(np.array(c, dtype=np.float64)), r), (name, c)
    assert ba64.sum_up([1.0, 2.0 ** -60, 2.0 ** -60, 2.0 ** -60]) == HX("0x1.0000000000003p+0")


@pytest.mark.parametrize("n", [1, 2, 3])
def test_sums_nan_inf_both_paths(n, monkeypatch):
    """Rows that start with NaN, contain NaN, or meet +inf and -inf, summed on
    the Python path and on the NumPy path. A lone NaN term enters unchanged
    (it stays NaN, and sum_down does not raise); a NaN produced by an
    addition becomes +inf (sum_up) or raises (sum_down). Catches a deferred
    NaN replacement that also hits the one-term case."""
    rows = [[NAN] + [1.0] * (n - 1), [1.0] * (n - 1) + [NAN], [INF] + [-INF] * (n - 1),
            [-INF] + [1.0] * (n - 1), [MAX] * n, [1.0] * n]
    X = np.array(rows * 6, dtype=np.float64)
    for thr in (0, 10 ** 9):
        monkeypatch.setattr(ba64, "_PY_SUM_MAX_ROWS", thr)
        for mine, ref in ((ba64.sum_up, R.sum_up), (ba64.sum_rn, R.sum_rn)):
            want = [ref(r) for r in X.tolist()]
            assert same_bits(mine(X, axis=1), np.array(want)), (thr, mine.__name__)
        res = [ref_call(R.sum_down, r) for r in X.tolist()]
        if any(e for _, e in res):
            with pytest.raises(ba64.Inapplicable):
                ba64.sum_down(X, axis=1)
        else:
            assert same_bits(ba64.sum_down(X, axis=1), np.array([r for r, _ in res]))
        ok = np.array([not e for _, e in res])
        assert same_bits(ba64.sum_down(X[ok], axis=1), np.array([r for r, e in res if not e]))


def test_sum_paths_agree(monkeypatch):
    """The Python-loop and the NumPy-loop implementations of canonical sums
    give identical bits. Catches a divergence between the two paths."""
    rng = np.random.default_rng(7)
    X = _sum_rows(rng, 40, 50, 0.03)
    res = {}
    for thr in (0, 10 ** 9):
        monkeypatch.setattr(ba64, "_PY_SUM_MAX_ROWS", thr)
        res[thr] = (ba64.sum_up(X, axis=1), ba64.sum_rn(X, axis=1))
    assert same_bits(res[0][0], res[10 ** 9][0]) and same_bits(res[0][1], res[10 ** 9][1])


def test_sums_nd_shapes():
    """Sums over an axis of a 3-D array keep the other axes. Catches axis
    bookkeeping errors in the vectorized path."""
    rng = np.random.default_rng(8)
    X = _sum_rows(rng, 6 * 7, 5, 0.0).reshape(6, 7, 5)
    got = ba64.sum_up(X, axis=1)
    assert got.shape == (6, 5)
    for i in range(6):
        for k in range(5):
            assert same_bits(got[i, k], R.sum_up(X[i, :, k].tolist()))
    assert ba64.sum_up(np.zeros((3, 0)), axis=1).shape == (3,)


# --- matrix-vector products ------------------------------------------------------------

SHAPES = [(0, 0), (0, 3), (3, 0), (1, 1), (1, 7), (5, 1), (4, 9), (30, 40), (2, 300)]


@pytest.mark.parametrize("m,n", SHAPES)
def test_matvec_up_bit_for_bit(m, n):
    """matvec_up against the reference's row-by-row canonical sums, on
    non-negative magnitudes including 0, +inf (0 * inf = 0), subnormals and
    NaN. Catches column-interleaved accumulation that differs from the row
    sum, the n = 0 / m = 0 / m = 1 shapes, and a lost 0 * inf rule."""
    rng = np.random.default_rng(400 + 7 * m + n)
    M = np.abs(_sum_rows(rng, m, n, 0.1))
    v = np.abs(_sum_rows(rng, 1, n, 0.1)).reshape(-1)
    want = R.matvec_up(M.tolist(), v.tolist())
    got = ba64.matvec_up(M, v)
    assert got.shape == (m,) and same_bits(got, np.array(want, dtype=np.float64).reshape(m))


@pytest.mark.parametrize("m,n", SHAPES)
def test_matvec_rn_canonical(m, n):
    """matvec_rn equals the reference's canonical RN dot products (the
    residual's order: products, then left-to-right sum, no FMA). Catches FMA
    or a different order (spec mutant M30)."""
    rng = np.random.default_rng(500 + 7 * m + n)
    M = _sum_rows(rng, m, n, 0.05)
    v = _sum_rows(rng, 1, n, 0.05).reshape(-1)
    want = [R.sum_rn([a * x for a, x in zip(row, v.tolist())]) for row in M.tolist()]
    assert same_bits(ba64.matvec_rn(M, v), np.array(want, dtype=np.float64).reshape(m))


def test_matvec_shape_errors():
    """A column-count mismatch raises instead of silently truncating."""
    with pytest.raises(ValueError):
        ba64.matvec_up(np.ones((2, 3)), np.ones(2))
    with pytest.raises(ValueError):
        ba64.matvec_rn(np.ones((2, 3)), np.ones(4))


# --- constants, gamma ---------------------------------------------------------------------


def test_const_up_down_bit_for_bit():
    """RU/RD of rationals (Rule 7.1 item 5) against the reference. Catches an
    off-by-one-ulp RU/RD, wrong overflow results, and a wrong result for
    exact binary64 inputs."""
    rng = np.random.default_rng(9)
    cases = [F(1, 3), F(2, 3), F(-1, 3), F(1, 10), F(7), F(10) ** 30 + 1, F(1, 2 ** 1080) * 3,
             F(1, 2 ** 1075), F(-1, 2 ** 1075), F(0), F(10) ** 400, -F(10) ** 400, F(MAX), F(MAX) + 1,
             F(2) ** 1024 - F(2) ** 970, -(F(2) ** 1024 - F(2) ** 970), F(SUB), F(SUB) / 2]
    for _ in range(400):
        num = int(rng.integers(1, 2 ** 62)) * int(rng.choice([-1, 1]))
        e = int(rng.integers(-1100, 1100))
        cases.append(F(num) * F(2) ** e / int(rng.integers(1, 10 ** 6)))
    for c in cases:
        assert same_bits(ba64.const_up(c), R.const_up(c)), c
        assert same_bits(ba64.const_down(c), R.const_down(c)), c
    for c in cases:
        if abs(c) <= F(MAX):
            assert F(ba64.const_down(c)) <= c <= F(ba64.const_up(c))


def test_gamma_up_bit_for_bit():
    """gamma_n upper bound against the reference for every engine format's
    u, including n = 0 and n u >= 1 (Inapplicable in both)."""
    us = [R.U64, 2.0 ** -24, 2.0 ** -11, 2.0 ** -8, 2.0 ** -4, 2.0 ** -3, 0.5]
    ns = [0, 1, 2, 3, 5, 10, 17, 100, 1000, 10 ** 6, 2 ** 30, 2 ** 52, 2 ** 53, 2 ** 60]
    for u in us:
        for n in ns + list(range(4, 40)):
            r, e = ref_call(R.gamma_up, n, u)
            if e:
                with pytest.raises(ba64.Inapplicable):
                    ba64.gamma_up(n, u)
            else:
                assert same_bits(ba64.gamma_up(n, u), r), (n, u)
    assert ba64.gamma_up(5) == HX("0x1.4000000000006p-51")      # V08


# --- norms ----------------------------------------------------------------------------------

NORM_FUNCS = [("norm_up", ba64.norm_up, R.norm_up), ("norm_down", ba64.norm_down, R.norm_down)]


@pytest.mark.parametrize("name,mine,ref", NORM_FUNCS, ids=["norm_up", "norm_down"])
@pytest.mark.parametrize("nu", ["max", "l1", "l2"])
def test_vector_norms_bit_for_bit(name, mine, ref, nu):
    """Vector norms (BA64 upper and lower) against the reference on NaN-free
    vectors of lengths 0, 1, 2 and long, with signed zeros, subnormals and
    infinities. Catches up/down confusion (l2 lower bound needs down(sqrt),
    RM-10), a rounded first term, and the 1-D sum crash of the first version."""
    rng = np.random.default_rng(600 + len(nu) + len(name))
    for n in (0, 1, 2, 5, 64, 500):
        for special_p in (0.0, 0.1):
            for _ in range(4):
                v = _sum_rows(rng, 1, n, special_p).reshape(-1)
                v = v[~np.isnan(v)]
                r, e = ref_call(ref, v.tolist(), nu)
                if e:
                    with pytest.raises(ba64.Inapplicable):
                        mine(v, nu)
                else:
                    assert same_bits(mine(v, nu), r), (name, nu, n)
    with pytest.raises(ValueError):
        mine([1.0], "l3")


@pytest.mark.parametrize("m,n", SHAPES)
def test_matrix_norms_bit_for_bit(m, n):
    """Induced infinity norm (upper and lower) and Frobenius norm against the
    reference, NaN-free. Catches column sums instead of row sums, a rounded
    first term, the (m, 0) / (0, n) shapes, and up/down confusion (spec
    test_norm_bounds_directed)."""
    rng = np.random.default_rng(700 + 3 * m + n)
    for special_p in (0.0, 0.1):
        M = _sum_rows(rng, m, n, special_p)
        M[np.isnan(M)] = 1.0
        L = M.tolist()
        for mine, ref in ((ba64.mat_inf_up, R.mat_inf_up), (ba64.mat_inf_down, R.mat_inf_down),
                          (ba64.mat_fro_up, R.mat_fro_up)):
            r, e = ref_call(ref, L)
            if e:
                with pytest.raises(ba64.Inapplicable):
                    mine(M)
            else:
                assert same_bits(mine(M), r), (mine.__name__, m, n)
    for k in (4, 10, 40):                       # spec test_norm_bounds_directed rows
        M = [[1.0] + [2.0 ** -54] * k, [0.5] * (k + 1)]
        assert same_bits(ba64.mat_inf_down(np.array(M)), R.mat_inf_down(M))
        assert same_bits(ba64.mat_inf_up(np.array(M)), R.mat_inf_up(M))


def test_max_norms_nan_conservative():
    """The intended deviation (module docstring, friction F-U1). The
    reference's max() on a NaN depends on where it sits: a leading NaN gives
    NaN, a later one is silently ignored, which would let an upper-bound norm
    skip an unbounded entry. Here a NaN reads as +inf in upper bounds and
    makes lower bounds inapplicable, wherever it sits. Catches a regression to
    NaN propagation (NumPy's max) or to ignoring the NaN."""
    assert math.isnan(R.norm_up([NAN, 1.0], "max")) and R.norm_up([1.0, NAN], "max") == 1.0
    assert ba64.norm_up([NAN, 1.0], "max") == INF and ba64.norm_up([1.0, NAN], "max") == INF
    assert ba64.mat_inf_up(np.array([[1.0], [NAN]])) == INF
    assert ba64.mat_inf_up(np.array([[NAN], [1.0]])) == INF
    for f, arg in ((ba64.norm_down, [1.0, NAN]), (ba64.norm_down, [NAN, 1.0])):
        with pytest.raises(ba64.Inapplicable):
            f(arg, "max")
    with pytest.raises(ba64.Inapplicable):
        ba64.mat_inf_down(np.array([[1.0], [NAN]]))
    # NaN in l1/l2 follows the sums (well defined, same as the reference).
    for v in ([NAN, 1.0], [1.0, NAN], [NAN]):
        assert same_bits(ba64.norm_up(v, "l2"), R.norm_up(v, "l2"))
    assert same_bits(ba64.mat_fro_up(np.array([[1.0, NAN]])), R.mat_fro_up([[1.0, NAN]]))


def test_soundness_spot_checks():
    """Every directed result encloses the exact value (exact rational check),
    independent of the reference. Catches a BA64 that matches a wrong
    reference (two implementations agreeing on a wrong answer)."""
    rng = np.random.default_rng(11)
    a = rand_floats(rng, 2000, specials=False)
    b = rand_floats(rng, 2000, specials=False)[: a.size]
    a = a[: b.size]
    fin = np.isfinite(a) & np.isfinite(b)
    for x, y in zip(a[fin].tolist(), b[fin].tolist()):
        s = ba64.add_up(x, y)
        assert s == INF or F(s) >= F(x) + F(y)
        p = ba64.mul_up(x, y)
        assert p == INF or F(p) >= F(x) * F(y)
        try:
            d = ba64.sub_down(x, y)
            assert d == -INF or F(d) <= F(x) - F(y)
        except ba64.Inapplicable:
            pass
        if x >= 0:
            r = ba64.sqrt_up(x)
            assert r == INF or F(r) ** 2 >= F(x)
            lo = ba64.sqrt_down(x)
            assert lo <= 0 or F(lo) ** 2 <= F(x)
