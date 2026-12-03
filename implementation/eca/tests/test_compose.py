"""eca.core.compose against the Formal reference (eca.spec.uncertainty
1.0.0-draft.3, sections 5, 6, 8) and against exact rational arithmetic.

Three kinds of test:
- **bit for bit**: every rule function that the reference defines, on random
  and adversarial inputs, compared as uint64 bit patterns; Inapplicable in the
  same cases; and the 36 conformance vectors (`eca.formalref.UNCERTAINTY_VECTORS`);
- **pipeline pinning**: `propagate` and `element_abs` reproduce, bit for bit, the
  reference rules chained by hand (C5a, C4a, R-*, C4b), so no factor or term can
  drift;
- **soundness**: exact references (Fractions), inputs perturbed within their
  bounds (biased to the extremes, including the C5a extreme), the operation
  run as an engine would (binary64 hardware, or the reference's exact
  simulator for binary32/16, bfloat16 and FTZ+DAZ), and the propagated bound
  checked exactly. `implies` is checked the same way: whenever it says True,
  sampled errors that satisfy the established bound must satisfy the claimed one.
"""
from __future__ import annotations

import itertools
import json
import math
import re
from fractions import Fraction as F

import numpy as np
import pytest

from eca import formalref
from eca.core import ba64
from eca.core import compose as C
from eca.core.value import Affine, Bound, Prov, Repr, Value, f64_value

R = formalref.uncertainty()
HX = float.fromhex
INF = math.inf
NAN = math.nan
MAX = HX("0x1.fffffffffffffp+1023")
SUB = HX("0x1p-1074")
MODES = ("gradual", "ftz", "ftz+daz")
NORMS = ("max", "l1", "l2")

R_E5M2 = R.BinaryFormat("e5m2", 3, -14, 15, (2 - F(2) ** (1 - 3)) * F(2) ** 15)
REF_FORMATS = {"binary64": R.BINARY64, "binary32": R.BINARY32, "binary16": R.BINARY16,
               "bfloat16": R.BFLOAT16, "e4m3": R.E4M3, "e5m2": R_E5M2}


def bits(x) -> np.ndarray:
    return np.ascontiguousarray(np.asarray(x, dtype=np.float64)).view(np.uint64)


def same_bits(a, b) -> bool:
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    return a.shape == b.shape and np.array_equal(bits(a), bits(b))


def ref_call(fn, *args):
    try:
        return fn(*args), False
    except R.Inapplicable:
        return None, True


SPECIALS = [0.0, -0.0, INF, -INF, NAN, SUB, -SUB, MAX, -MAX, HX("0x1p-1022"), 1.0, -1.0, 0.5,
            2.0 ** -53, 2.0 ** -149, 2.0 ** -24, 2.0 ** -14, 2.0 ** -126, 448.0, 464.0, 57344.0, 65504.0]


def rand_floats(rng: np.random.Generator, n: int, lo=-1074, hi=1023, specials=True) -> np.ndarray:
    k = max(1, n // 3)
    sign = rng.choice([-1.0, 1.0], size=k)
    logu = sign * np.ldexp(rng.uniform(1.0, 2.0, k), rng.integers(lo, hi + 1, k))
    raw = (rng.integers(0, 2 ** 63, size=k, dtype=np.uint64) * np.uint64(2)).view(np.float64)
    mid = rng.choice([-1.0, 1.0], size=k) * np.ldexp(rng.uniform(1.0, 2.0, k), rng.integers(-30, 30, k))
    parts = [logu, raw, mid] + ([np.array(SPECIALS)] if specials else [])
    x = np.concatenate(parts)
    rng.shuffle(x)
    return x


def mags(rng: np.random.Generator, shape, lo=-60, hi=10, special_p=0.05) -> np.ndarray:
    """Non-negative magnitudes, with zeros, +inf and subnormals mixed in."""
    m = np.ldexp(rng.uniform(1.0, 2.0, shape), rng.integers(lo, hi, shape))
    if special_p:
        mask = rng.random(shape) < special_p
        m[mask] = rng.choice(np.array([0.0, INF, SUB, 3 * SUB, 2.0 ** -1022]), size=int(mask.sum()))
    return m


def signed(rng: np.random.Generator, shape, lo=-8, hi=8, special_p=0.0) -> np.ndarray:
    v = rng.choice([-1.0, 1.0], shape) * np.ldexp(rng.uniform(1.0, 2.0, shape), rng.integers(lo, hi, shape))
    if special_p:
        mask = rng.random(shape) < special_p
        v[mask] = rng.choice(np.array([0.0, -0.0, INF, -INF, SUB, -SUB]), size=int(mask.sum()))
    return v


# =============================================================================
# Formats and local error models (section 6.2)
# =============================================================================


def test_formats_match_reference():
    """Every format's constants equal the reference's BA64 constants (RU(u),
    RU(eta), RU(2^emin), RD(overflow threshold)). Catches a wrong p, emin,
    emax or max_finite, or a constant entering as RN instead of RU/RD."""
    for name, rf in REF_FORMATS.items():
        f = C.get_format(name)
        assert (f.p, f.emin, f.emax, f.max_finite, f.has_inf) == (rf.p, rf.emin, rf.emax, rf.max_finite, rf.has_inf)
        assert same_bits(f.u_up, R.const_up(rf.u)) and same_bits(f.eta_up, R.const_up(rf.eta))
        assert same_bits(f.tiny_up, R.const_up(rf.tiny))
        assert same_bits(f.threshold_down, R.const_down(rf.overflow_threshold))
        assert C.get_format(rf) == f                       # the reference's object is accepted
    assert C.E5M2.max_finite == 57344 and C.E4M3.max_finite == 448 and not C.E4M3.has_inf
    assert C.get_format("bf16") is C.BFLOAT16 and C.get_format("f16") is C.BINARY16
    with pytest.raises(ValueError):
        C.get_format("binary8")


@pytest.mark.parametrize("fname", list(REF_FORMATS))
@pytest.mark.parametrize("mode", MODES)
def test_local_add_mul_bit_for_bit(fname, mode):
    """local_add / local_mul for every format and subnormal mode against the
    reference, element by element, on values spanning every exponent with
    zeros, subnormals, inf and NaN. Catches a missing eta in the multiply
    (not subsumed for narrow formats, spec test_r_mul_underflow_needs_eta_binary32),
    a 2^emin term missing under ftz, an add that wrongly adds eta under
    gradual underflow, and u entering unrounded."""
    rf = REF_FORMATS[fname]
    rng = np.random.default_rng(len(fname) * 10 + len(mode))
    y = rand_floats(rng, 900)
    for mine, ref in ((C.local_add, R.local_add), (C.local_mul, R.local_mul)):
        want = np.array([ref(v, rf, mode) for v in y.tolist()])
        assert same_bits(mine(y, fname, mode), want), (mine.__name__, fname, mode)
        assert same_bits(mine(float(y[0]), rf, mode), want[0])
    with pytest.raises(ValueError):
        R.local_mul(1.0, rf, "daz")
    with pytest.raises(ValueError):
        C.local_mul(1.0, fname, "daz")
    with pytest.raises(ValueError):
        C.local_add(1.0, fname, "daz")


MV_SHAPES = [(0, 3), (1, 0), (1, 1), (1, 6), (2, 1), (4, 7), (3, 33)]


@pytest.mark.parametrize("fname", list(REF_FORMATS))
@pytest.mark.parametrize("mode", MODES)
def test_local_matvec_bit_for_bit(fname, mode):
    """local_matvec (gamma_n |A||x| + n eta' (1 + gamma_n)) against the
    reference for every format and mode, shapes with n = 0 and m = 1, and
    entries including 0, +-inf, signed zeros and subnormals; Inapplicable
    where n u >= 1 (E4M3 from n = 16, E5M2 from n = 8). Catches gamma applied
    before the sum (spec mutant M32), (n - 1) instead of n in the tail
    (test_matvec_tail_counts_every_product), and a wrong eta' per mode."""
    rf = REF_FORMATS[fname]
    rng = np.random.default_rng(1000 + len(fname) + 7 * len(mode))
    for m, n in MV_SHAPES + [(2, 16), (2, 8)]:
        A = signed(rng, (m, n), special_p=0.1)
        x = signed(rng, (n,), special_p=0.1)
        r, e = ref_call(R.local_matvec, A.tolist(), x.tolist(), rf, mode)
        if e:
            with pytest.raises(C.Inapplicable):
                C.local_matvec(A, x, fname, mode)
            continue
        got = C.local_matvec(A, x, fname, mode)
        assert got.shape == (m,) and same_bits(got, np.array(r, dtype=np.float64).reshape(m)), (m, n)
        # matmul = local_matvec per column
        B = signed(rng, (n, 3), special_p=0.1)
        G = C.local_matmul(A, B, fname, mode)
        assert G.shape == (m, 3)
        for j in range(3):
            assert same_bits(G[:, j], np.array(R.local_matvec(A.tolist(), B[:, j].tolist(), rf, mode),
                                                dtype=np.float64).reshape(m))


@pytest.mark.parametrize("fname", list(REF_FORMATS))
def test_daz_read_and_is_subnormal(fname):
    """daz_read (DAZ as an input R-CONVERT, lambda <= 2^emin) and
    is_subnormal against the reference on finite values of every format,
    including its subnormals and its smallest normal. Catches a wrong
    threshold (< vs <=, wrong emin), the bound not growing by RU(2^emin), and
    -0.0 treated as subnormal. On inf/NaN the reference raises (Fraction of a
    non-finite float); here they are not subnormal (F-U4)."""
    rf = REF_FORMATS[fname]
    f = C.get_format(fname)
    rng = np.random.default_rng(50 + len(fname))
    tiny = f.tiny_f
    x = np.concatenate([rng.choice([-1, 1], 300) * tiny * rng.uniform(0, 2, 300),
                        [0.0, -0.0, tiny, -tiny, math.nextafter(tiny, 0.0), float(f.eta * 2), 1.0]])
    al = mags(rng, x.shape)
    xr, ar = C.daz_read(x, al, fname)
    for i, (v, a) in enumerate(zip(x.tolist(), al.tolist())):
        wx, wa = R.daz_read(v, a, rf)
        assert same_bits(xr[i], wx) and same_bits(ar[i], wa), (v, a)
        assert bool(C.is_subnormal(v, fname)) == R.is_subnormal(v, rf)
    assert not C.is_subnormal(INF, fname) and not C.is_subnormal(NAN, fname)
    with pytest.raises((ValueError, OverflowError)):
        R.is_subnormal(INF, rf)


# =============================================================================
# R-ADD, R-MUL, R-MATVEC (section 6.2)
# =============================================================================


def test_r_add_r_mul_bit_for_bit():
    """R-ADD and R-MUL against the reference, including +inf bounds, NaN
    values, exact zeros (R-MUL with b = 0 and alpha = inf must stay finite,
    Rule 7.1 item 6) and V16 (the review's association counterexample).
    Catches any reassociation of R-MUL (spec mutant M27; the draft.2 order
    flips V16's verdict) and a lost 0*inf convention."""
    rng = np.random.default_rng(3)
    n = 3000
    lam, al, be = mags(rng, n), mags(rng, n, -40, 0), mags(rng, n, -40, 0)
    a, b = signed(rng, n, special_p=0.05), signed(rng, n, special_p=0.05)
    a[:5] = [1.0, 0.0, NAN, INF, -0.0]
    b[:5] = [0.0, 0.0, 1.0, 0.0, 2.0]
    al[:5] = [INF, INF, 0.0, 0.0, INF]
    be[:5] = [0.0, INF, 0.5, INF, 0.0]
    want_add = [R.r_add(*t) for t in zip(lam.tolist(), al.tolist(), be.tolist())]
    want_mul = [R.r_mul(*t) for t in zip(lam.tolist(), a.tolist(), b.tolist(), al.tolist(), be.tolist())]
    assert same_bits(C.r_add(lam, al, be), want_add)
    assert same_bits(C.r_mul(lam, a, b, al, be), want_mul)
    assert math.isfinite(C.r_mul(0.0, 1.0, 0.0, INF, 0.0))
    v16 = [HX(s) for s in ("0x1.b6f79e2f44449p-56", "0x1.6a5368858d8d0p-3", "-0x1.0a54f21584a44p-1",
                           "0x1.3ca0c68577b2dp-11", "0x1.480ec1f0d197cp-11")]
    assert C.r_mul(*v16) == HX("0x1.bde17ec04fbdcp-12") == R.r_mul(*v16)


@pytest.mark.parametrize("m,n", MV_SHAPES + [(6, 40)])
def test_r_matvec_and_matmul_bit_for_bit(m, n):
    """R-MATVEC componentwise against the reference (shapes with n = 0 and
    m = 1, inf bounds and zero entries), and R-MATVEC per column for matmul.
    Catches interleaving the three products (spec mutant M28), using E_A
    with |x| swapped, and a matmul that is not column-by-column R-MATVEC."""
    rng = np.random.default_rng(10 * m + n)
    Lam, A, x = mags(rng, m), signed(rng, (m, n), special_p=0.05), signed(rng, n, special_p=0.05)
    EA, beta = mags(rng, (m, n), -50, -5), mags(rng, n, -50, -5)
    want = np.array(R.r_matvec(Lam.tolist(), A.tolist(), x.tolist(), EA.tolist(), beta.tolist()),
                    dtype=np.float64).reshape(m)
    assert same_bits(C.r_matvec(Lam, A, x, EA, beta), want)
    k = 3
    B, EB, LamM = signed(rng, (n, k), special_p=0.05), mags(rng, (n, k), -50, -5), mags(rng, (m, k))
    got = C.r_matmul(LamM, A, B, EA, EB)
    for j in range(k):
        w = R.r_matvec(LamM[:, j].tolist(), A.tolist(), B[:, j].tolist(), EA.tolist(), EB[:, j].tolist())
        assert same_bits(got[:, j], np.array(w, dtype=np.float64).reshape(m))


def test_r_matvec_normwise_and_induced_bit_for_bit():
    """Normwise R-MATVEC (inf and 2) and the entrywise-to-induced conversion
    against the reference. Catches eps_A (||x|| + beta) expanded or
    reassociated, ||A||_F replaced by ||A||_inf, and sqrt(n) vs n swapped."""
    rng = np.random.default_rng(4)
    for _ in range(200):
        m, n = int(rng.integers(0, 6)), int(rng.integers(0, 9))
        Lam, A, x = mags(rng, m, special_p=0), signed(rng, (m, n)), signed(rng, n)
        eA, bt = float(mags(rng, 1, -50, -5, 0)[0]), float(mags(rng, 1, -50, -5, 0)[0])
        assert same_bits(C.r_matvec_norm_inf(Lam, A, x, eA, bt),
                         R.r_matvec_norm_inf(Lam.tolist(), A.tolist(), x.tolist(), eA, bt))
        assert same_bits(C.r_matvec_norm_2(Lam, A, x, eA, bt),
                         R.r_matvec_norm_2(Lam.tolist(), A.tolist(), x.tolist(), eA, bt))
        for nu in NORMS:
            assert same_bits(C.entrywise_to_induced_inf(nu, eA, n), R.entrywise_to_induced_inf(nu, eA, n))
    e = mags(rng, 50, special_p=0)
    for nu in NORMS:
        assert same_bits(C.entrywise_to_induced_inf(nu, e, 9), [R.entrywise_to_induced_inf(nu, v, 9) for v in e])
    with pytest.raises(ValueError):
        C.entrywise_to_induced_inf("l3", 1.0, 2)


# =============================================================================
# R-CONVERT and quantization
# =============================================================================


@pytest.mark.parametrize("fname", [f for f in REF_FORMATS if f != "binary64"] + ["binary64"])
def test_convert_local_bit_for_bit(fname):
    """convert_local against the reference over the whole range of every
    format: subnormal, normal, around the overflow/saturation threshold,
    beyond it, and non-finite. y is the exact RN conversion (reference
    simulator). Catches a missing saturation check (E4M3 maps 1000 to 448,
    an error of 552 against u|y| + eta = 28: RM-8), < vs <= at the
    threshold, and a threshold entering unrounded."""
    rf = REF_FORMATS[fname]
    rng = np.random.default_rng(70 + len(fname))
    thr = float(rf.overflow_threshold) if fname != "binary64" else MAX
    xs = []
    for _ in range(700):
        r = rng.random()
        if r < 0.3:
            x = thr * rng.uniform(0.9, 1.1)
        elif r < 0.5:
            x = float(rf.tiny) * rng.uniform(0, 2)
        else:
            x = math.ldexp(rng.uniform(0.5, 1), int(rng.integers(rf.emin - rf.p, rf.emax + 2)))
        xs.append(float(rng.choice([-1, 1])) * x)
    xs += [thr, -thr, math.nextafter(thr, 0.0), INF, -INF, NAN, 0.0, -0.0]
    if fname == "binary64":
        xs += [MAX, -MAX, math.nextafter(MAX, 0.0)]
    ys = []
    for x in xs:
        if not math.isfinite(x):
            ys.append(x)
            continue
        y = R.rn_format(F(x), rf)
        ys.append(float(y) if isinstance(y, F) else y)
    want = [R.convert_local(x, y, rf) for x, y in zip(xs, ys)]
    assert same_bits(C.convert_local(np.array(xs), np.array(ys), fname), want)
    # Arbitrary (x, y) pairs, not only y = RN(x).
    yy = rand_floats(rng, 300)
    xx = rand_floats(rng, 300)[: yy.size]
    yy = yy[: xx.size]
    assert same_bits(C.convert_local(xx, yy, rf), [R.convert_local(a, b, rf) for a, b in zip(xx.tolist(), yy.tolist())])


def test_convert_saturation_e4m3_counterexample():
    """Spec test_r_convert_saturation_e4m3: a saturating conversion of 1000
    to 448 has error 552; u|y| + eta does not cover it; the check gives +inf;
    463 (below the threshold 464) gets a finite bound that holds."""
    y = R.rn_format(F(1000), R.E4M3)
    assert y == 448
    assert F(552) > F(ba64.add_up(ba64.mul_up(C.E4M3.u_up, 448.0), C.E4M3.eta_up))
    assert C.convert_local(1000.0, 448.0, "e4m3") == INF
    lam = C.convert_local(463.0, 448.0, "e4m3")
    assert lam < INF and abs(F(463) - 448) <= F(lam)
    assert C.convert_local(464.0, 448.0, "e4m3") == INF


def test_quantize_local_bit_for_bit_and_counterexample():
    """quantize_local against the reference (exact and binary64 quotient,
    with and without the dequantization rounding), and the spec's quantizer
    counterexample (RM-9): q = round(fl(x/s)) misses by 0.5000000000000326 s
    > s/2; the binary64-quotient lambda covers it. Catches lambda = s/2 for
    a floating-point quotient, and a missing s*eta or u|x| term."""
    rng = np.random.default_rng(19)
    n = 1500
    s = np.ldexp(rng.uniform(1, 2, n), rng.integers(-10, 1, n))
    x = (rng.integers(-1000, 1001, n) + 0.5) * s
    x = np.nextafter(x, rng.choice([-INF, INF], n))
    y = np.round(x / s) * s
    for quotient in ("exact", "binary64"):
        want = [R.quantize_local(a, b, quotient) for a, b in zip(x.tolist(), s.tolist())]
        assert same_bits(C.quantize_local(x, s, quotient), want)
        want = [R.quantize_local(a, b, quotient, c) for a, b, c in zip(x.tolist(), s.tolist(), y.tolist())]
        assert same_bits(C.quantize_local(x, s, quotient, y_hat=y), want)
    with pytest.raises(ValueError):
        C.quantize_local(1.0, 0.5, "binary32")
    x0, s0 = -240.2064368806036, 0.460606782129633
    q = round(x0 / s0)
    err = abs(F(q) * F(s0) - F(x0))
    assert q == -522 and err > F(s0) / 2
    assert err <= F(C.quantize_local(x0, s0, "binary64"))
    assert err > F(C.quantize_local(x0, s0, "exact"))          # the exact-quotient lambda is not enough
    qe = round(F(x0) / F(s0))
    assert abs(F(qe) * F(s0) - F(x0)) <= F(C.quantize_local(x0, s0, "exact"))


# =============================================================================
# Section 5 conversions, Rule 6.3, section 6.5 / 8 rules
# =============================================================================


def test_c3_all_pairs():
    """C3 for all nine norm pairs, scalar and with one granule size per
    element, against the reference. Catches sqrt(m) and m swapped, and a
    norm pair that should be free (l1 -> l2 -> max) charged a factor."""
    rng = np.random.default_rng(5)
    eps = mags(rng, 200, -40, 5)
    m = rng.integers(1, 1000, 200)
    for a, b in itertools.product(NORMS, NORMS):
        want = [R.c3(e, a, b, int(k)) for e, k in zip(eps.tolist(), m.tolist())]
        assert same_bits(C.c3(eps, a, b, m), want), (a, b)
        assert same_bits(C.c3(float(eps[0]), a, b, int(m[0])), want[0])
    with pytest.raises(ValueError):
        C.c3(1.0, "max", "l3", 2)


def test_c4a_c4b_bit_for_bit():
    """C4a and C4b (single granule and vectorized across granules) against
    the reference, with their restrictions (Inapplicable for rel, prob.rel,
    and prob.abs in scope each). Catches C4a applied to rel (spec
    counterexample: v* = (1, 0), e = (0, 1/2) satisfies rel(1/2) but element
    2 would need |e_2| <= 0), C4b on scope each (counterexample: probability
    4/5, not 9/10), a rounded first term in the l1 sum, and granule element
    order other than row-major."""
    for kind in ("rel", "prob.rel", "dist.moments", "unknown"):
        for f in (R.c4a, C.c4a):
            with pytest.raises((R.Inapplicable, C.Inapplicable)):
                f(kind, 1.0, 2)
    assert list(C.c4a("abs", 0.25, 3)) == R.c4a("abs", 0.25, 3)
    for kind, scope in (("prob.abs", "each"), ("prob.abs", None), ("rel", None), ("prob.rel", "joint")):
        with pytest.raises(R.Inapplicable):
            R.c4b(kind, [1.0], "max", scope)
        with pytest.raises(C.Inapplicable):
            C.c4b(kind, [1.0], "max", scope)
    rng = np.random.default_rng(6)
    for _ in range(150):
        k = int(rng.integers(0, 40))
        e = mags(rng, k)
        for nu in NORMS:
            for kind, scope in (("abs", None), ("exact", None), ("prob.abs", "joint")):
                assert same_bits(C.c4b(kind, e, nu, scope), R.c4b(kind, e.tolist(), nu, scope)), (k, nu)
    # Vectorized across granules: each granule equals the reference on its
    # row-major elements.
    for dims, gran, block in [((7, 5), "block", (3, 2)), ((4, 6), "tensor", None), ((3, 4), "element", None),
                              ((2, 3, 4), "block", (2, 2, 3)), ((30, 3), "block", (1, 3)), ((5,), "block", (2,))]:
        e = mags(rng, dims)
        gi = _gidx(dims, gran, block)
        flat = e.reshape(-1)
        for nu in NORMS:
            got = C.elements_to_granules(e, dims, gran, nu, block)
            for g in range(max(gi) + 1):
                elems = [flat[i] for i in range(flat.size) if gi[i] == g]
                assert same_bits(got[g], R.c4b("abs", elems, nu)), (dims, gran, nu, g)


def test_c5a_c5b_c7b_c9_bit_for_bit():
    """C5a, C5b (with their Inapplicable cases), C7b, C9a, C9b and the
    certified erfc table against the reference. Catches the C5a factor
    1/(1 - eps) dropped or rounded the wrong way, nu(v) taken as the wrong
    bound direction in C5b, a union bound other than |G| delta, Chebyshev's
    1/k^2 rounded down, and a wrong E_k entry."""
    rng = np.random.default_rng(7)
    eps = np.concatenate([mags(rng, 400, -40, 1), [0.0, 0.5, 1.0, 2.0, INF]])
    vn = np.concatenate([mags(rng, 400, -30, 20), [1.0, 1.0, 1.0, 1.0, 1.0]])
    for mine, ref in ((C.c5a, R.c5a), (C.c5b, R.c5b)):
        res = [ref_call(ref, e, v) for e, v in zip(eps.tolist(), vn.tolist())]
        bad = np.array([r[1] for r in res])
        assert bad.any() and not bad.all()
        with pytest.raises(C.Inapplicable):
            mine(eps, vn)
        ok = ~bad
        assert same_bits(mine(eps[ok], vn[ok]), [r[0] for r in res if not r[1]])
        soft = mine(eps, vn, inapplicable="inf")
        assert np.all(soft[bad] == INF) and same_bits(soft[ok], [r[0] for r in res if not r[1]])
    d = mags(rng, 100, -40, -1, 0)
    ng = rng.integers(1, 10 ** 6, 100)
    assert same_bits(C.c7b(d, ng), [R.c7b(a, int(b)) for a, b in zip(d.tolist(), ng.tolist())])
    for mu, sg, k in zip(mags(rng, 100, -30, 0, 0).tolist(), mags(rng, 100, -30, 0, 0).tolist(),
                         mags(rng, 100, -3, 4, 0).tolist()):
        assert same_bits(C.c9a(mu, sg, k), R.c9a(mu, sg, k))
        for kk in range(1, 9):
            assert C.c9b(mu, sg, kk, 2.0 ** -53) == R.c9b(mu, sg, kk, 2.0 ** -53)
    assert C.ERFC_K_SQRT2_UP == R.ERFC_K_SQRT2_UP
    for f, args in ((C.c9a, (1.0, 1.0, 0.0)), (C.c9b, (1.0, 1.0, 9, 0.0)), (C.c9b, (1.0, 1.0, 0, 0.0))):
        with pytest.raises(C.Inapplicable):
            f(*args)


def test_conjunction_bit_for_bit():
    """Rule 6.3 against the reference, and its counterexample (RM-2): two
    bounds failing on disjoint events of probability 1/10 each give a
    minimum that holds with probability 4/5, so delta must be the sum.
    Catches a conjunction that keeps max(delta) or delta1, and scope each
    accepted without C7b."""
    rng = np.random.default_rng(8)
    for _ in range(100):
        k = int(rng.integers(0, 20))
        a, b = mags(rng, k), mags(rng, k)
        d1, d2 = float(mags(rng, 1, -30, -1, 0)[0]), float(mags(rng, 1, -30, -1, 0)[0])
        for kind in ("exact", "abs", "rel", "prob.abs", "prob.rel"):
            wm, wd = R.conjunction(kind, a.tolist(), b.tolist(), d1, d2)
            gm, gd = C.conjunction(kind, a, b, d1, d2)
            assert same_bits(gm, np.array(wm, dtype=np.float64).reshape(-1)) and same_bits(gd, wd)
    with pytest.raises(C.Inapplicable):
        C.conjunction("prob.abs", [1.0], [1.0], 0.1, 0.1, scope="each")
    with pytest.raises(C.Inapplicable):
        C.conjunction("dist.moments", [1.0], [1.0])
    mins, d = C.conjunction("prob.abs", [0.0, INF], [INF, 0.0], 0.1, 0.1)
    assert list(mins) == [0.0, 0.0] and F(d) >= F(1, 5)
    # NaN magnitude reads as +inf (the reference's min() keeps a leading NaN).
    assert list(C.conjunction("abs", [NAN], [1.0])[0]) == [1.0]


def test_prob_select_evidence_moments_bit_for_bit():
    """R-PROB, R-PROB-IND, R-SELECT, Definition 8.5 and R-MOMENTS against
    the reference. Catches delta' reset or taken from the committed
    candidate only (RM-1: retry-until-satisfied commits wrong results with
    probability 1 - 0.99^K under per-attempt accounting), delta_fault left
    out of Definition 8.5, NaN satisfying it, and R-MOMENTS output corr or
    the Minkowski/root-sum-square choice wrong."""
    rng = np.random.default_rng(9)
    for _ in range(200):
        k = int(rng.integers(0, 12))
        ds = mags(rng, k, -30, -2, 0).tolist()
        assert same_bits(C.r_prob_delta(ds), R.r_prob_delta(ds))
        assert same_bits(C.r_prob_ind_delta(ds), R.r_prob_ind_delta(ds))
        assert same_bits(C.select_delta(ds), R.select_delta(ds))
        assert C.select_delta(ds, committed_deterministic=True) == 0.0
        da, df, rho = (float(v) for v in rng.uniform(0, 0.1, 3))
        assert C.reliability_evidence(da, df, 1 - rho) == R.reliability_evidence(da, df, 1 - rho)
        c, mu, sg = signed(rng, k), mags(rng, k, -30, 0, 0), mags(rng, k, -30, 0, 0)
        L = float(mags(rng, 1, -50, -20, 0)[0])
        for unc in (None, "within-value", "disjoint-src"):
            for li in (False, True):
                assert C.r_moments(c, mu, sg, L, unc, li) == R.r_moments(c.tolist(), mu.tolist(), sg.tolist(), L, unc, li)
    assert C.reliability_evidence(0.02, 0.03, 0.95) and not C.reliability_evidence(0.03, 0.03, 0.95)
    assert not C.reliability_evidence(0.0, 0.06, 0.95) and not C.reliability_evidence(NAN, 0.0, 0.5)
    allowed = [i for i in range(1, 51) if C.reliability_evidence(C.select_delta([0.01] * i), 0.0, 0.95)]
    assert allowed == list(range(1, len(allowed) + 1)) and 1 <= len(allowed) <= 5


# =============================================================================
# Linear solve (section 6.3)
# =============================================================================


def _system(rng: np.random.Generator, n: int, log10_kappa: float):
    U, _ = np.linalg.qr(rng.standard_normal((n, n)))
    V, _ = np.linalg.qr(rng.standard_normal((n, n)))
    A = U @ np.diag(np.logspace(0, -log10_kappa, n)) @ V.T
    b = rng.standard_normal(n)
    x = np.linalg.solve(A, b)
    return A, b, x


def test_linear_solve_bounds_bit_for_bit():
    """residual_rn, residual_bound_inf, backward_error_inf, inv_theta_inf,
    inv_norm_bound_certified_inf and solve_forward_bound_inf against the
    reference on random systems (n = 1..8, condition up to 1e12, with
    deliberately poor approximate inverses), and Inapplicable in the same
    cases. Catches r_hat evaluated sequentially or with FMA (spec mutant
    M30), the enclosure of I - RA interleaved (M31), the 1/(1 - theta) or
    1/(1 - ||A^-1|| eps_A) factor dropped, and a halved backward error."""
    rng = np.random.default_rng(12)
    raised = 0
    for trial in range(120):
        n = int(rng.integers(1, 9))
        A, b, x = _system(rng, n, float(rng.uniform(0, 12)))
        Rinv = np.linalg.inv(A) * (1.0 if trial % 3 else float(rng.uniform(0.05, 2.0)))
        if trial % 7 == 0:
            x = x + rng.uniform(-1e-3, 1e-3, n)
        AL, bL, xL, RL = A.tolist(), b.tolist(), x.tolist(), Rinv.tolist()
        assert same_bits(C.residual_rn(A, b, x), R.residual_rn(AL, bL, xL))
        rb = R.residual_bound_inf(AL, bL, xL)
        assert same_bits(C.residual_bound_inf(A, b, x), rb)
        assert same_bits(C.backward_error_inf(A, b, x, rb), R.backward_error_inf(AL, bL, xL, rb))
        assert same_bits(C.inv_theta_inf(A, Rinv), R.inv_theta_inf(AL, RL))
        r, e = ref_call(R.inv_norm_bound_certified_inf, AL, RL)
        if e:
            raised += 1
            with pytest.raises(C.Inapplicable):
                C.inv_norm_bound_certified_inf(A, Rinv)
            continue
        assert same_bits(C.inv_norm_bound_certified_inf(A, Rinv), r)
        for eA, eb in ((0.0, 0.0), (2.0 ** -40, 2.0 ** -45), (float(rng.uniform(0, 2)) / max(r, 1e-300), 0.0)):
            w, e2 = ref_call(R.solve_forward_bound_inf, r, rb, eA, eb, xL)
            if e2:
                raised += 1
                with pytest.raises(C.Inapplicable):
                    C.solve_forward_bound_inf(r, rb, eA, eb, x)
            else:
                assert same_bits(C.solve_forward_bound_inf(r, rb, eA, eb, x), w)
    assert raised > 0          # the inapplicable branches were exercised


def test_directed_matmul_paths_bit_for_bit():
    """The canonical directed matrix products behind inv_theta_inf, local_matmul
    and r_matmul, on both code paths (finite fast path, general path with
    inf/NaN), against per-entry reference sums of mul_up / mul_down,
    including products overflowing to +-inf (up(-inf) = -MAX, down(+inf) =
    MAX) and 0 * inf or NaN entries (Inapplicable in a lower bound). Catches a
    fast path whose rounding differs from up()/down() at overflow."""
    rng = np.random.default_rng(14)
    raised = 0
    for trial in range(160):
        m, k, n = (int(v) for v in rng.integers(1, 5, 3))
        M = rng.standard_normal((m, k)) * 10.0 ** rng.integers(-300, 308, (m, k))
        N = rng.standard_normal((k, n)) * 10.0 ** rng.integers(-300, 308, (k, n))
        if trial % 4 == 0:
            M.flat[int(rng.integers(M.size))] = float(rng.choice([INF, -INF, 0.0, NAN]))
        Ml, Nl = M.tolist(), N.tolist()
        up = [[R.sum_up([R.mul_up(Ml[i][t], Nl[t][j]) for t in range(k)]) for j in range(n)] for i in range(m)]
        assert same_bits(C._matmul_up(M, N), np.array(up))
        try:
            dn = [[R.sum_down([R.mul_down(Ml[i][t], Nl[t][j]) for t in range(k)]) for j in range(n)]
                  for i in range(m)]
        except R.Inapplicable:
            raised += 1
            with pytest.raises(C.Inapplicable):
                C._matmul_down(M, N)
            continue
        assert same_bits(C._matmul_down(M, N), np.array(dn))
    assert raised > 3


def test_residual_underflow_and_literal_up_counterexamples():
    """Spec RM-12: eight products just below 2^-1075 round to 0, so r_hat = 0
    while ||r|| = 8 * 2^-1075 (1 - 2^-52); without (n+1) eta (1 + gamma) the
    bound fails, with it it holds. Spec RM-7(c): r_hat computed with up()
    breaks the gamma model, RN keeps it. Catches the dropped underflow tail
    and an r_hat computed with directed rounding."""
    n = 8
    a, x, b = [2.0 ** -500] * n, [2.0 ** -575 * (1 - 2.0 ** -52)] * n, [0.0]
    r = abs(F(b[0]) - sum(F(p) * F(q) for p, q in zip(a, x)))
    assert list(C.residual_rn([a], b, x)) == [0.0]
    g = ba64.gamma_up(n + 1)
    no_tail = ba64.add_up(0.0, ba64.mul_up(g, ba64.add_up(0.0, ba64.sum_up(ba64.mul_up(np.array(a), np.array(x))))))
    assert r > F(no_tail)
    assert r <= F(C.residual_bound_inf([a], b, x))
    bb, aa, xx = 1.0, 2.0 ** -40, 2.0 ** -40
    rr = F(bb) - F(aa) * F(xx)
    gam = 2 * F(1, 2 ** 53) / (1 - 2 * F(1, 2 ** 53))
    literal = ba64.up(bb - ba64.up(aa * xx))
    assert abs(F(literal) - rr) > gam * (F(bb) + F(aa) * F(xx))
    assert abs(F(float(C.residual_rn([[aa]], [bb], [xx])[0])) - rr) <= gam * (F(bb) + F(aa) * F(xx))


def test_solve_forward_bound_sound_exact():
    """Theorem 6.1 + certified inverse norm + residual bound, checked in exact
    arithmetic on small systems with perturbed data (spec
    test_solve_forward_certified, through this module). Catches any
    compose-side slip that the bit tests would share with a wrong formula."""
    rng = np.random.default_rng(13)
    checked = 0
    for _ in range(25):
        n = int(rng.integers(2, 5))
        A_ref_f, _, _ = _system(rng, n, float(rng.uniform(0, 8)))
        A_ref = [[F(v) for v in row] for row in A_ref_f.tolist()]
        b_ref = [F(float(v)) for v in rng.standard_normal(n)]
        eps_entry = 2.0 ** -int(rng.integers(30, 60))
        A_hat = np.array([[float(v + F(float(rng.uniform(-1, 1))) * F(eps_entry)) for v in row] for row in A_ref])
        A_hat = np.where(np.abs(A_hat - A_ref_f) <= eps_entry, A_hat, A_ref_f)
        eps_b = 2.0 ** -int(rng.integers(30, 60))
        b_hat = np.array([float(v) for v in b_ref])
        x_hat = np.linalg.solve(A_hat, b_hat)
        eps_A = float(C.entrywise_to_induced_inf("max", eps_entry, n))
        try:
            inv_up = C.inv_norm_bound_certified_inf(A_hat, np.linalg.inv(A_hat))
            fb = C.solve_forward_bound_inf(inv_up, C.residual_bound_inf(A_hat, b_hat, x_hat), eps_A, eps_b, x_hat)
        except C.Inapplicable:
            continue
        assert all(abs(F(A_hat[i, j]) - A_ref[i][j]) <= F(eps_entry) for i in range(n) for j in range(n))
        x_ref = R.frac_solve(A_ref, b_ref)
        err = max(abs(F(float(x_hat[i])) - x_ref[i]) for i in range(n))
        assert err <= F(fb)
        checked += 1
    assert checked >= 10


# =============================================================================
# Conformance vectors
# =============================================================================

_HEX = re.compile(r"^-?(0x|inf$|nan$)")


def _decode(a):
    if isinstance(a, list):
        return [_decode(x) for x in a]
    if isinstance(a, str):
        if a.startswith("fmt:"):
            return C.get_format(a[4:])
        if _HEX.match(a):
            return HX(a)
    return a


def _encode(v):
    if isinstance(v, (float, np.floating)):
        return float(v).hex()
    if isinstance(v, np.ndarray):
        return [_encode(x) for x in v.tolist()]
    if isinstance(v, (list, tuple)):
        return [_encode(x) for x in v]
    return v


def test_uncertainty_conformance_vectors():
    """All 36 conformance vectors of eca.spec.uncertainty 1.0.0-draft.3
    reproduce bit for bit through eca.core.ba64 / eca.core.compose. Every
    vector maps to a function here (the list of unmapped ones must stay
    empty)."""
    with open(formalref.UNCERTAINTY_VECTORS) as f:
        data = json.load(f)
    assert data["bound_arith"] == "ba64" and data["profile"] == 1 and len(data["vectors"]) == 36
    unmapped, wrong = [], []
    for v in data["vectors"]:
        fn = getattr(C, v["fn"], None) or getattr(ba64, v["fn"], None)
        if fn is None:
            unmapped.append(v["id"])
            continue
        if _encode(fn(*_decode(v["args"]))) != v["out"]:
            wrong.append(v["id"])
    assert unmapped == [] and wrong == []


# =============================================================================
# Exact-arithmetic helpers for soundness tests
# =============================================================================


def _gidx(dims, gran, block) -> list[int]:
    """Granule of each element, row-major (test-side implementation of
    uncertainty Definition 2.1, independent of eca.core.value)."""
    idx = list(itertools.product(*[range(d) for d in dims]))
    if gran == "tensor":
        return [0] * len(idx)
    if gran == "element":
        return list(range(len(idx)))
    tiles = [-(-d // b) for d, b in zip(dims, block)]
    out = []
    for multi in idx:
        t = 0
        for k in range(len(dims)):
            t = t * tiles[k] + multi[k] // block[k]
        out.append(t)
    return out


def _ngran(dims, gran, block) -> int:
    if gran == "tensor":
        return 1
    if gran == "element":
        return int(np.prod(dims)) if dims else 1
    return int(np.prod([-(-d // b) for d, b in zip(dims, block)]))


def _nu(es: list[F], norm: str):
    """Exact norm; for l2 the squared norm (compared against squares)."""
    if not es:
        return F(0)
    if norm == "max":
        return max(abs(e) for e in es)
    if norm == "l1":
        return sum(abs(e) for e in es)
    return sum(e * e for e in es)


def _le(es: list[F], norm: str, bound) -> bool:
    """nu(es) <= bound, exactly (bound a float magnitude, possibly +inf)."""
    if bound == INF:
        return True
    b = F(bound) if not isinstance(bound, F) else bound
    v = _nu(es, norm)
    return v <= (b * b if norm == "l2" else b)


def _holds(err: list[F], dims, kind, gran, block, norm, eps, vref: list[F] | None = None) -> bool:
    """Does the bound (abs or rel family) hold for this exact error?"""
    gi = _gidx(dims, gran, block)
    for g in range(_ngran(dims, gran, block)):
        es = [err[i] for i in range(len(err)) if gi[i] == g]
        if kind in ("abs", "prob.abs"):
            if not _le(es, norm, eps[g]):
                return False
        else:
            if eps[g] == INF:
                continue
            vs = [vref[i] for i in range(len(err)) if gi[i] == g]
            e_g, v_g = _nu(es, norm), _nu(vs, norm)
            if not e_g <= (F(eps[g]) ** 2 if norm == "l2" else F(eps[g])) * v_g:
                return False
    return True


def _ball(rng: np.random.Generator, m: int, norm: str, radius: F) -> list[F]:
    """An exact point of the nu-ball of the given radius, biased to its
    boundary (corners for max, vertices for l1, the sphere for l2)."""
    if m == 0:
        return []
    mode = int(rng.integers(3))
    if norm == "max":
        if mode == 0:
            return [radius * int(rng.choice([-1, 1])) for _ in range(m)]
        return [radius * F(float(rng.uniform(-1, 1))) for _ in range(m)]
    if norm == "l1":
        if mode == 0:
            out = [F(0)] * m
            out[int(rng.integers(m))] = radius * int(rng.choice([-1, 1]))
            return out
        w = [F(float(v)) for v in rng.uniform(0, 1, m)]
        s = sum(w) or F(1)
        return [radius * wi / s * int(rng.choice([-1, 1])) for wi in w]
    d = rng.standard_normal(m)
    if mode == 0:
        d = np.zeros(m)
        d[int(rng.integers(m))] = 1.0
    nrm = F(ba64.norm_up(d, "l2")) or F(1)
    return [radius * F(float(di)) / nrm for di in d]


KIND_CHOICES = ("exact", "abs", "rel", "prob.abs", "prob.rel")


def _random_form(rng: np.random.Generator, dims):
    gran = str(rng.choice(["element", "tensor", "block"])) if dims else str(rng.choice(["element", "tensor"]))
    block = tuple(int(rng.integers(1, d + 1)) for d in dims) if gran == "block" else None
    return gran, block, str(rng.choice(NORMS))


def _val(x, bound: Bound | None = None) -> Value:
    """A binary64 program-input Value that keeps 0-d shapes (f64_value turns
    a scalar into shape (1,); reported as a request for value.py)."""
    arr = np.array(x, dtype=np.float64, order="C")
    return Value(Repr("f64", tuple(arr.shape)), arr, bound if bound is not None else Bound.exact(),
                 Prov("program-input"))


def make_input(rng: np.random.Generator, dims, vhat: np.ndarray, kinds=KIND_CHOICES, kind=None):
    """A binary64 Value with a random bound, and an exact reference that the
    bound holds for (error biased to the bound's extremes). Returns
    (Value, reference as row-major Fractions)."""
    kind = kind or str(rng.choice(kinds))
    vhat = np.asarray(vhat, dtype=np.float64)
    flat = vhat.reshape(-1).tolist()
    n = len(flat)
    if kind == "exact":
        return _val(vhat), [F(v) for v in flat]
    gran, block, norm = _random_form(rng, dims)
    gi = _gidx(dims, gran, block)
    ng = _ngran(dims, gran, block)
    err = [F(0)] * n
    eps = []
    for g in range(ng):
        idx = [i for i in range(n) if gi[i] == g]
        if kind in ("abs", "prob.abs"):
            e_g = float(np.ldexp(rng.uniform(1, 2), int(rng.integers(-40, -3))))
            pts = _ball(rng, len(idx), norm, F(e_g))
        else:
            e_g = float(np.ldexp(rng.uniform(1, 2), int(rng.integers(-40, -2))))
            if rng.random() < 0.4:      # the C5a extreme: e = -(eps/(1-eps)) v_hat
                c = F(e_g) / (1 - F(e_g))
                pts = [-c * F(flat[i]) for i in idx]
            else:
                lo = F(ba64.norm_down([flat[i] for i in idx], norm)) if idx else F(0)
                pts = _ball(rng, len(idx), norm, F(e_g) * lo / (1 + F(e_g)))
        for i, p in zip(idx, pts):
            err[i] = p
        eps.append(e_g)
    vref = [F(v) - e for v, e in zip(flat, err)]
    if kind in ("rel", "prob.rel") and not _holds(err, dims, kind, gran, block, norm, eps, vref):
        err = [F(0)] * n          # (defensive; the construction above always holds)
        vref = [F(v) for v in flat]
    assert _holds(err, dims, kind, gran, block, norm, eps, vref)
    extra = {}
    if kind.startswith("prob"):
        extra = {"delta": float(np.ldexp(1.0, -int(rng.integers(5, 30)))), "scope": str(rng.choice(["joint", "each"]))}
    b = Bound(kind, derivation=str(rng.choice(["certified", "measured", "modelled"])), norm=norm, gran=gran,
              block=block, eps=eps, **extra)
    return _val(vhat, bound=b), vref


def _check_out(rng, y_hat: np.ndarray, y_ref: list[F], bound: Bound):
    dims = tuple(y_hat.shape)
    err = [F(v) - r for v, r in zip(y_hat.reshape(-1).tolist(), y_ref)]
    assert bound.kind in ("abs", "prob.abs")
    assert _holds(err, dims, "abs", bound.gran, bound.block, bound.norm, bound.eps.tolist()), \
        (bound, [float(e) for e in err])


def _expected_delta(inputs, lam: C.LocalError) -> float | None:
    ds = []
    for v in inputs:
        b = v.bound
        if b.is_probabilistic:
            ds.append(b.delta if b.scope == "joint" else R.c7b(b.delta, _ngran(v.repr.dims, b.gran, b.block)))
    if lam.delta is not None:
        ds.append(lam.delta)
    return R.r_prob_delta(ds) if ds else None


def _run_op(op, rng):
    """One random soundness case: (inputs, input refs, y_hat, y_ref, lam)."""
    if op in ("arith.add", "arith.mul"):
        dims = [(5,), (2, 3), (3, 2), ()][int(rng.integers(4))]
        a, b = signed(rng, dims, -6, 6), signed(rng, dims, -6, 6)
        (va, ra), (vb, rb) = make_input(rng, dims, a), make_input(rng, dims, b)
        if op == "arith.add":
            y = a + b
            yref = [p + q for p, q in zip(ra, rb)]
            lam = C.local_add(y)
        else:
            y = a * b
            yref = [p * q for p, q in zip(ra, rb)]
            lam = C.local_mul(y)
        return [va, vb], y, yref, lam
    if op == "linalg.matvec":
        m, n = int(rng.integers(1, 5)), int(rng.integers(1, 6))
        A, x = signed(rng, (m, n), -4, 4), signed(rng, (n,), -4, 4)
        (vA, rA), (vx, rx) = make_input(rng, (m, n), A), make_input(rng, (n,), x)
        y = A @ x                                   # BLAS: any order, maybe FMA
        yref = [sum(rA[i * n + j] * rx[j] for j in range(n)) for i in range(m)]
        return [vA, vx], y, yref, C.local_matvec(A, x)
    if op == "linalg.matmul":
        m, k, n = (int(v) for v in rng.integers(1, 4, 3))
        A, B = signed(rng, (m, k), -4, 4), signed(rng, (k, n), -4, 4)
        (vA, rA), (vB, rB) = make_input(rng, (m, k), A), make_input(rng, (k, n), B)
        y = A @ B
        yref = [sum(rA[i * k + t] * rB[t * n + j] for t in range(k)) for i in range(m) for j in range(n)]
        return [vA, vB], y, yref, C.local_matmul(A, B)
    # convert
    fname = str(rng.choice(["binary32", "binary16", "bfloat16", "e4m3", "e5m2"]))
    rf = REF_FORMATS[fname]
    dims = [(4,), (2, 3)][int(rng.integers(2))]
    x = signed(rng, dims, rf.emin - 2, min(rf.emax, 12))
    vx, rx = make_input(rng, dims, x)
    y = np.array([float(R.rn_format(F(v), rf)) for v in x.reshape(-1).tolist()]).reshape(dims)
    return [vx], y, rx, C.convert_local(x, y, fname)


OPS = ("arith.add", "arith.mul", "linalg.matvec", "linalg.matmul", "convert")


@pytest.mark.parametrize("op", OPS)
def test_propagate_sound_exact(op):
    """Soundness of propagate for every op with a composition rule: random
    input bounds of every deterministic and probabilistic kind at element,
    block and tensor granularity in every norm, inputs perturbed to the
    extremes (including the C5a extreme for rel), output in a random
    granularity and norm; the true end-to-end error, computed exactly, never
    exceeds the bound. Catches a dropped term of any rule (|A| beta, E_A |x|,
    E_A beta, alpha beta), C4a applied to rel without C5a, C4b without the
    l1/l2 combination, a wrong granule partition, and the local error left out."""
    rng = np.random.default_rng(OPS.index(op) + 77)
    checked = 0
    for _ in range(160 if op != "linalg.matmul" else 100):
        inputs, y, yref, lam_eps = _run_op(op, rng)
        if not np.all(np.isfinite(y)):
            continue
        lam = C.LocalError(np.asarray(lam_eps).reshape(y.shape), "certified",
                           None if rng.random() < 0.6 else float(np.ldexp(1.0, -int(rng.integers(5, 30)))))
        gran, block, norm = _random_form(rng, y.shape)
        b = C.propagate(op, inputs, y, lam, out_gran=gran, norm=norm, block=block)
        _check_out(rng, y, yref, b)
        want_delta = _expected_delta(inputs, lam)
        if want_delta is None:
            assert b.kind == "abs" and b.delta is None
        else:
            assert b.kind == "prob.abs" and b.scope == "joint" and same_bits(b.delta, want_delta)
        assert b.derivation == min([lam.derivation] + [v.bound.derivation for v in inputs],
                                   key=("claimed", "modelled", "measured", "certified").index)
        checked += 1
    assert checked >= 50


def _ref_element_abs(v: Value) -> list[float]:
    """element_abs built from the reference's rules (C5a with R.norm_up per
    granule, then C4a)."""
    b = v.bound
    flat = v.denote().reshape(-1).tolist()
    if b.kind == "exact":
        return [0.0] * len(flat)
    gi = _gidx(v.repr.dims, b.gran, b.block)
    eps = b.eps.tolist()
    if b.kind in ("rel", "prob.rel"):
        out = []
        for g, e in enumerate(eps):
            vn = R.norm_up([flat[i] for i in range(len(flat)) if gi[i] == g], b.norm)
            r, bad = ref_call(R.c5a, e, vn)
            out.append(INF if bad else r)
        eps = out
    return [eps[gi[i]] for i in range(len(flat))]


@pytest.mark.parametrize("op", OPS)
def test_propagate_matches_reference_pipeline(op):
    """propagate equals, bit for bit, the reference rules chained by hand:
    element bounds via C5a/C4a, then R-ADD / R-MUL / R-MATVEC (per column for
    matmul) / R-CONVERT, then C4b per output granule (elements kept as they
    are at element granularity), and delta via R-PROB with C7b for scope
    each. Catches any change of term order or rounding in the composition
    and any granule/norm mix-up that soundness alone would not see."""
    rng = np.random.default_rng(OPS.index(op) + 300)
    for _ in range(80):
        inputs, y, _, lam_eps = _run_op(op, rng)
        if all(v.bound.kind == "exact" for v in inputs) or not np.all(np.isfinite(y)):
            continue
        lam_eps = np.asarray(lam_eps).reshape(y.shape)
        gran, block, norm = _random_form(rng, y.shape)
        b = C.propagate(op, inputs, y, C.LocalError(lam_eps, "certified"), out_gran=gran, norm=norm, block=block)
        E = [_ref_element_abs(v) for v in inputs]
        V = [v.denote().reshape(-1).tolist() for v in inputs]
        L = lam_eps.reshape(-1).tolist()
        if op == "arith.add":
            el = [R.r_add(L[i], E[0][i], E[1][i]) for i in range(len(L))]
        elif op == "arith.mul":
            el = [R.r_mul(L[i], V[0][i], V[1][i], E[0][i], E[1][i]) for i in range(len(L))]
        elif op == "convert":
            el = [R.add_up(L[i], E[0][i]) for i in range(len(L))]
        elif op == "linalg.matvec":
            m, n = inputs[0].repr.dims
            A = [V[0][i * n:(i + 1) * n] for i in range(m)]
            EA = [E[0][i * n:(i + 1) * n] for i in range(m)]
            el = R.r_matvec(L, A, V[1], EA, E[1])
        else:
            (m, k), (_, n) = inputs[0].repr.dims, inputs[1].repr.dims
            A = [V[0][i * k:(i + 1) * k] for i in range(m)]
            EA = [E[0][i * k:(i + 1) * k] for i in range(m)]
            cols = []
            for j in range(n):
                Bj = [V[1][t * n + j] for t in range(k)]
                EBj = [E[1][t * n + j] for t in range(k)]
                Lj = [L[i * n + j] for i in range(m)]
                cols.append(R.r_matvec(Lj, A, Bj, EA, EBj))
            el = [cols[j][i] for i in range(m) for j in range(n)]
        if gran == "element":
            want = el
        else:
            gi = _gidx(y.shape, gran, block)
            want = [R.c4b("abs", [el[i] for i in range(len(el)) if gi[i] == g], norm)
                    for g in range(_ngran(y.shape, gran, block))]
        assert same_bits(b.eps, np.array(want, dtype=np.float64)), (op, gran, norm)
        wd = _expected_delta(inputs, C.LocalError(lam_eps, "certified"))
        assert (b.delta is None) == (wd is None) and (wd is None or same_bits(b.delta, wd))


def test_element_abs_matches_reference_pipeline():
    """element_abs on every kind, granularity and norm equals the reference's
    C5a + C4a (and None where nothing is derivable). Catches rel converted
    without C5a, nu(v_g) computed as a lower instead of an upper bound, and
    a granule with eps >= 1 getting a finite magnitude."""
    rng = np.random.default_rng(21)
    for _ in range(200):
        dims = [(6,), (3, 4), (2, 2, 3)][int(rng.integers(3))]
        v, _ = make_input(rng, dims, signed(rng, dims, -6, 6))
        got = C.element_abs(v.bound, v)
        assert got.shape == dims and same_bits(got.reshape(-1), _ref_element_abs(v))
    v = f64_value(np.array([1.0, 2.0]), bound=Bound("rel", gran="element", eps=[0.5, 1.5]))
    assert list(C.element_abs(v.bound, v)) == [R.c5a(0.5, 1.0), INF]
    for b in (Bound.unknown(), Bound("dist.moments", eps=[1.0], sigma=[1.0], family="any", corr="any"),
              Bound("abs", sense="backward", eps=[1.0, 1.0])):
        assert C.element_abs(b, f64_value(np.ones(2))) is None
    with pytest.raises(ValueError):
        C.element_abs(Bound("abs", gran="element", eps=[1.0]), f64_value(np.ones(2)))


def test_element_abs_rule14_nonfinite():
    """Rule 1.4: a granule containing NaN or inf carries +inf, whatever the
    stated magnitude; exact on a non-finite value is read as +inf. Catches a
    bound that makes a statement about a non-finite granule."""
    x = np.array([1.0, NAN, 2.0, 3.0])
    v = f64_value(x, bound=Bound("abs", gran="block", block=(2,), eps=[0.1, 0.2]))
    assert list(C.element_abs(v.bound, v)) == [INF, INF, 0.2, 0.2]
    v = f64_value(x, bound=Bound.exact())
    assert np.all(C.element_abs(v.bound, v) == INF)
    v = f64_value(np.array([1.0, 2.0]), bound=Bound.exact())
    assert np.all(C.element_abs(v.bound, v) == 0.0)


def test_element_abs_affine_value():
    """For an AFFINE integer value the denotation s*q is not formed in RN:
    nu(v_g) for C5a must be an upper bound of the exact |s q|. Catches use of
    the rounded denotation (Value.denote) as if it were exact."""
    s = 0.1                                          # not a power of two: s*q is rounded
    q = np.array([3, -7, 100, 1], dtype=np.int8)
    rep = Repr("i8", (4,), affine=Affine("f64", "tensor", None, np.array([s])))
    b = Bound("rel", gran="tensor", norm="l1", eps=[2.0 ** -10])
    v = Value(rep, q, b, Prov("program-input"))
    e = C.element_abs(b, v)
    exact_norm = sum(abs(F(s) * int(t)) for t in q)
    need = F(2.0 ** -10) * exact_norm / (1 - F(2.0 ** -10))
    assert all(F(t) >= need for t in e)


def test_value_abs_bounds_affine_exact():
    """value_abs_up / value_abs_down enclose the exact |s q| of an AFFINE
    value, checked in rationals, including products whose RN is below the
    exact value (0.1 * 100 rounds to 10.0 < 10.000000000000000555).
    Catches the rounded denotation (Value.denote) used as an upper bound."""
    rng = np.random.default_rng(23)
    for s in (0.1, 0.3, 1.0 / 3.0, 2.0 ** -20 * 1.7, 123.456):
        q = rng.integers(-128, 128, 40).astype(np.int8)
        q[:2] = [100, -100]
        rep = Repr("i8", (40,), affine=Affine("f64", "tensor", None, np.array([s])))
        v = Value(rep, q, Bound.exact(), Prov("program-input"))
        up_, dn = C.value_abs_up(v), C.value_abs_down(v)
        for t, u, d in zip(q.tolist(), up_.tolist(), dn.tolist()):
            ex = abs(F(s) * t)
            assert F(d) <= ex <= F(u)
    rep = Repr("i8", (1,), affine=Affine("f64", "tensor", None, np.array([0.1])))
    v = Value(rep, np.array([100], dtype=np.int8), Bound.exact(), Prov("program-input"))
    assert F(float(v.denote()[0])) < F(0.1) * 100 <= F(float(C.value_abs_up(v)[0]))


def test_implies_c5b_needs_lower_norm():
    """abs -> rel (C5b) must use a BA64 *lower* bound of nu(v). On a value of
    1000 subnormals 2^-1074 the l1 upper bound is about twice the exact norm,
    so a claim computed from the upper bound is false: the aligned error
    e = eps v / nu(v) satisfies the abs bound but not the rel claim. implies
    must refuse it. Catches C5b evaluated with an upper bound (or RN)."""
    vhat = np.full(1000, SUB)
    val = _v(vhat)
    eps = 100 * SUB
    est = Bound("abs", norm="l1", eps=[eps])
    cl_eps = float(C.c5b(eps, ba64.norm_up(vhat, "l1")))
    claimed = Bound("rel", norm="l1", eps=[cl_eps])
    nu = sum(F(x) for x in vhat.tolist())
    err = [F(eps) * F(x) / nu for x in vhat.tolist()]
    vref = [F(x) - e for x, e in zip(vhat.tolist(), err)]
    assert _holds(err, (1000,), "abs", "tensor", None, "l1", [eps])
    assert not _holds(err, (1000,), "rel", "tensor", None, "l1", [cl_eps], vref)
    assert not C.implies(est, claimed, val)


def _old_exact_path(lam: C.LocalError, inputs, y, out_gran, norm, block):
    """The first version's exact-inputs behaviour, restated with the
    reference's C4b (its own l1/l2 path crashed on 1-D sums)."""
    dims = tuple(y.shape)
    flat = lam.eps.reshape(-1).tolist()
    if out_gran == "element":
        eps = flat
    else:
        gi = _gidx(dims, out_gran, block)
        eps = [R.c4b("abs", [flat[i] for i in range(len(flat)) if gi[i] == g], norm)
               for g in range(_ngran(dims, out_gran, block))]
    der = min([lam.derivation] + [v.bound.derivation for v in inputs], key=("claimed", "modelled", "measured", "certified").index)
    if lam.delta is None:
        return Bound("abs", derivation=der, norm=norm, gran=out_gran, block=block, eps=eps)
    return Bound("prob.abs", derivation=der, norm=norm, gran=out_gran, block=block, eps=eps,
                 delta=float(lam.delta), scope="joint")


def test_propagate_exact_inputs_behaviour_kept():
    """With exact inputs the result is the local error alone, in the
    requested granularity and norm, for every op (also those without a
    rule, such as linalg.solve and x- ops). Catches a change of the existing
    exact-inputs behaviour (exact inputs must contribute nothing, not even
    one ulp of upward rounding)."""
    rng = np.random.default_rng(31)
    for _ in range(150):
        dims = [(6,), (3, 4), (2, 3, 2)][int(rng.integers(3))]
        y = signed(rng, dims)
        lam = C.LocalError(mags(rng, dims, special_p=0.1), str(rng.choice(["certified", "measured", "claimed"])),
                           None if rng.random() < 0.5 else float(rng.uniform(0, 0.5)))
        gran, block, norm = _random_form(rng, dims)
        op = str(rng.choice(["arith.add", "linalg.solve", "x-acme.fft", "convert"]))
        ins = [f64_value(signed(rng, dims), bound=Bound.exact(str(rng.choice(["certified", "measured"]))))]
        got = C.propagate(op, ins, y, lam, out_gran=gran, norm=norm, block=block)
        want = _old_exact_path(lam, ins, y, gran, norm, block)
        assert (got.kind, got.derivation, got.gran, got.norm, got.block, got.delta, got.scope) == \
            (want.kind, want.derivation, want.gran, want.norm, want.block, want.delta, want.scope)
        assert same_bits(got.eps, want.eps)


def test_propagate_unknown_cases():
    """No local error, unknown / dist.moments / backward inputs, and an op
    without a composition rule on uncertain inputs all give unknown; delta
    >= 1 states nothing. Catches propagation through a rule-less op, and
    moments silently treated as abs."""
    y = np.ones(3)
    lam = C.LocalError(np.zeros(3), "certified")
    ex = f64_value(np.ones(3))
    ab = f64_value(np.ones(3), bound=Bound("abs", eps=[1e-9]))
    assert C.propagate("arith.add", [ex, ex], y, None).kind == "unknown"
    for bad in (Bound.unknown(), Bound("dist.moments", eps=[1e-9], sigma=[1e-9], family="any", corr="any"),
                Bound("abs", sense="backward", eps=[1e-9, 1e-9])):
        assert C.propagate("arith.add", [ex, f64_value(np.ones(3), bound=bad)], y, lam).kind == "unknown"
    for op in ("linalg.solve", "x-acme.fft", "arith.div"):
        assert C.propagate(op, [ab, ab], y, lam).kind == "unknown"
    pa = f64_value(np.ones(3), bound=Bound("prob.abs", eps=[1e-9], delta=0.6, scope="joint"))
    assert C.propagate("arith.add", [pa, pa], y, lam).kind == "unknown"
    assert C.propagate("arith.add", [pa, ex], y, lam).kind == "prob.abs"


def test_propagate_rule14_and_shapes():
    """Rule 1.4 on outputs (a non-finite output element puts +inf on its
    granule) and on inputs (every output element that depends on a
    non-finite input element gets +inf, even through an exact-zero matrix
    entry where BA64's 0 * inf = 0 would otherwise drop it); and shape
    mismatches raise. Catches a finite bound on a NaN output."""
    lam = C.LocalError(np.zeros(4), "certified")
    ab = f64_value(np.ones(4), bound=Bound("abs", gran="element", eps=[1e-9] * 4))
    b = C.propagate("arith.add", [ab, ab], np.array([2.0, NAN, 2.0, 2.0]), lam, out_gran="block", block=(2,))
    assert list(b.eps) == [INF, b.eps[1]] and math.isfinite(b.eps[1])
    A = f64_value(np.array([[1.0, 0.0], [0.0, 1.0]]), bound=Bound("abs", eps=[0.0]))
    x = f64_value(np.array([1.0, INF]), bound=Bound("abs", gran="element", eps=[1e-9, 1e-9]))
    b = C.propagate("linalg.matvec", [A, x], np.array([1.0, 5.0]), C.LocalError(np.zeros(2), "certified"),
                    out_gran="element")
    assert np.all(b.eps == INF)
    with pytest.raises(ValueError):
        C.propagate("arith.add", [ab, f64_value(np.ones(3), bound=Bound("abs", eps=[0.1]))], np.ones(4), lam)
    with pytest.raises(ValueError):
        C.propagate("linalg.matvec", [A, ab], np.ones(2), C.LocalError(np.zeros(2), "certified"))
    with pytest.raises(ValueError):
        C.propagate("arith.add", [ab, ab], np.ones(4), C.LocalError(np.zeros(3), "certified"))


def _rnd_fmt(rng: np.random.Generator, rf, lo_e, hi_e, sub_p) -> float:
    p = rf.p
    sign = int(rng.choice([-1, 1]))
    if rng.random() < sub_p:
        v = F(int(rng.integers(1, 2 ** (p - 1)))) * F(2) ** (rf.emin - p + 1)
    else:
        e = int(rng.integers(lo_e, hi_e + 1))
        v = F(int(rng.integers(2 ** (p - 1), 2 ** p))) * F(2) ** (e - p + 1)
    return float(sign * min(v, rf.max_finite))


@pytest.mark.parametrize("fname", ["binary32", "binary16", "bfloat16"])
def test_propagate_sound_narrow_formats(fname):
    """An engine computing in binary32 / binary16 / bfloat16 (exact simulator
    from the reference: one correctly rounded operation each, sequential or
    pairwise dot products) with uncertain inputs on its own grid; propagate
    with that format's local errors is sound, checked exactly. Catches
    binary64 constants (u, eta) used for a narrow engine, and a matvec tail
    that misses the per-product underflow term."""
    rf = REF_FORMATS[fname]
    rng = np.random.default_rng(len(fname) + 900)
    checked = 0
    for it in range(120):
        op = ["arith.add", "arith.mul", "linalg.matvec"][it % 3]
        if op == "linalg.matvec":
            m, n = int(rng.integers(1, 4)), int(rng.integers(1, 7))
            dims_a, dims_b = (m, n), (n,)
        else:
            dims_a = dims_b = (4,)
        lo = rf.emin if it % 2 else -6
        a = np.array([_rnd_fmt(rng, rf, lo, lo + 8, 0.2) for _ in range(int(np.prod(dims_a)))]).reshape(dims_a)
        b = np.array([_rnd_fmt(rng, rf, -3, 3, 0.05) for _ in range(int(np.prod(dims_b)))]).reshape(dims_b)
        (va, ra), (vb, rb) = make_input(rng, dims_a, a), make_input(rng, dims_b, b)
        if op == "linalg.matvec":
            order = "seq" if it % 2 else "pairwise"
            ys = [R.engine_dot(row, b.tolist(), rf, order=order) for row in a.tolist()]
            if not all(isinstance(t, F) for t in ys):
                continue
            y = np.array([float(t) for t in ys])
            yref = [sum(ra[i * n + j] * rb[j] for j in range(n)) for i in range(m)]
            lam = C.local_matvec(a, b, fname)
        else:
            sym = "+" if op == "arith.add" else "*"
            ys = [R.engine_op(sym, p, q, rf) for p, q in zip(a.tolist(), b.tolist())]
            if not all(isinstance(t, F) for t in ys):
                continue
            y = np.array([float(t) for t in ys])
            yref = [p + q if sym == "+" else p * q for p, q in zip(ra, rb)]
            lam = (C.local_add if sym == "+" else C.local_mul)(y, fname)
        gran, block, norm = _random_form(rng, y.shape)
        bd = C.propagate(op, [va, vb], y, C.LocalError(lam, "certified"), out_gran=gran, norm=norm, block=block)
        _check_out(rng, y, yref, bd)
        checked += 1
    assert checked >= 60


@pytest.mark.parametrize("fname", ["binary16", "binary64"])
def test_propagate_daz(fname):
    """An FTZ+DAZ engine (exact simulator: subnormal inputs read as 0,
    tiny results flushed) with exact and uncertain inputs. With
    op_params={"subnormals": "ftz+daz", "format": ...} propagate applies the
    spec's DAZ input conversion and is sound; without it the bound fails on
    some cases (so the conversion is needed). Includes the spec's binary64
    counterexamples (RM-5): 2^-1060 * 2^100 gives 0 against 2^-960, and
    1.5*2^-1023 + 1.5*2^-1023 gives 0 against 1.5*2^-1022. Catches DAZ
    ignored for exact inputs (the exact-inputs shortcut must not apply)."""
    rf = REF_FORMATS[fname]
    params = {"subnormals": "ftz+daz", "format": fname}
    rng = np.random.default_rng(len(fname) + 1200)
    needed = checked = 0
    for it in range(300):
        op = ["arith.add", "arith.mul", "linalg.matvec"][it % 3]
        if op == "linalg.matvec":
            m, n = int(rng.integers(1, 3)), int(rng.integers(2, 6))
            dims_a, dims_b = (m, n), (n,)
        else:
            dims_a = dims_b = (3,)
        a = np.array([_rnd_fmt(rng, rf, rf.emin, rf.emin + 4, 0.4) for _ in range(int(np.prod(dims_a)))]).reshape(dims_a)
        b = np.array([_rnd_fmt(rng, rf, -2, 6, 0.3) for _ in range(int(np.prod(dims_b)))]).reshape(dims_b)
        kinds = ("exact",) if it % 2 else ("exact", "abs", "rel")
        (va, ra), (vb, rb) = make_input(rng, dims_a, a, kinds), make_input(rng, dims_b, b, kinds)
        if op == "linalg.matvec":
            ys = [R.engine_dot(row, b.tolist(), rf, "ftz+daz") for row in a.tolist()]
            yref = [sum(ra[i * n + j] * rb[j] for j in range(n)) for i in range(m)]
        else:
            sym = "+" if op == "arith.add" else "*"
            ys = [R.engine_op(sym, p, q, rf, "ftz+daz") for p, q in zip(a.tolist(), b.tolist())]
            yref = [p + q if sym == "+" else p * q for p, q in zip(ra, rb)]
        if not all(isinstance(t, F) for t in ys):
            continue
        y = np.array([float(t) for t in ys])
        # The engine's local error is the ftz one, on the inputs it read.
        ar = np.asarray(C.daz_read(a, np.zeros(a.shape), fname)[0]).reshape(dims_a)
        br = np.asarray(C.daz_read(b, np.zeros(b.shape), fname)[0]).reshape(dims_b)
        if op == "linalg.matvec":
            lam = C.local_matvec(ar, br, fname, "ftz+daz")
        else:
            lam = (C.local_add if op == "arith.add" else C.local_mul)(y, fname, "ftz+daz")
        L = C.LocalError(lam, "certified")
        bd = C.propagate(op, [va, vb], y, L, out_gran="element", op_params=params)
        _check_out(rng, y, yref, bd)
        checked += 1
        plain = C.propagate(op, [va, vb], y, L, out_gran="element")
        err = [abs(F(v) - r) for v, r in zip(y.tolist(), yref)]
        needed += any(e > F(p) for e, p in zip(err, plain.eps.tolist()))
    assert checked >= 100 and needed > 5
    if fname == "binary64":
        a, b = HX("0x1p-1060"), HX("0x1p+100")
        y = float(R.engine_op("*", a, b, rf, "ftz+daz"))
        lam = C.LocalError(np.array([C.local_mul(y, fname, "ftz+daz")]), "certified")
        bd = C.propagate("arith.mul", [f64_value([a]), f64_value([b])], np.array([y]), lam, op_params=params)
        assert y == 0 and F(HX("0x1p-960")) <= F(bd.eps[0])
        assert F(HX("0x1p-960")) > F(C.propagate("arith.mul", [f64_value([a]), f64_value([b])], np.array([y]), lam).eps[0])
        s = HX("0x1.8p-1023")
        y = float(R.engine_op("+", s, s, rf, "ftz+daz"))
        lam = C.LocalError(np.array([C.local_add(y, fname, "ftz+daz")]), "certified")
        bd = C.propagate("arith.add", [f64_value([s]), f64_value([s])], np.array([y]), lam, op_params=params)
        assert y == 0 and F(HX("0x1.8p-1022")) <= F(bd.eps[0])


def test_local_error_from_each_and_validation():
    """LocalError.from_each applies C7b over all elements; invalid local
    errors are refused. Catches a per-element delta used as a joint one."""
    L = C.LocalError.from_each(np.ones((2, 3)), "measured", 0.01)
    assert L.delta == R.c7b(0.01, 6)
    assert C.LocalError.from_each(np.ones(200), "measured", 0.01).delta == 1.0
    for bad in (dict(eps=[-1.0], derivation="certified"), dict(eps=[1.0], derivation="proved"),
                dict(eps=[1.0], derivation="certified", delta=1.5)):
        with pytest.raises(ValueError):
            C.LocalError(**bad)


# =============================================================================
# implies
# =============================================================================


def _v(x, bound=None):
    return _val(x, bound)


def test_implies_truth_table():
    """Hand-checked implications (uncertainty section 5). Catches: a check
    that only compares numbers and ignores derivation or sense; prob
    accepted for a deterministic claim; scope each accepted for a joint
    claim without C7b; route A missing (abs l2 tensor eps implies itself,
    while the element route alone would need sqrt(m) eps); C3 factors
    missing; C5a/C5b missing for a mode change."""
    val = _v([1.0, -2.0, 4.0, 0.5])
    I = C.implies
    ab = lambda e, **k: Bound("abs", eps=e, **k)  # noqa: E731
    assert I(Bound.exact(), Bound.unknown(), val) and I(ab([1.0]), Bound.unknown(), val)
    assert not I(Bound.unknown(), ab([INF]), val)
    assert I(Bound.exact(), ab([0.0]), val) and I(Bound.exact(), Bound("rel", eps=[0.0]), val)
    assert I(Bound.exact(), Bound.exact(), val) and not I(ab([0.0]), Bound.exact(), val)
    # C2 and derivation
    assert I(ab([0.1]), ab([0.2]), val) and I(ab([0.1]), ab([0.1]), val) and not I(ab([0.2]), ab([0.1]), val)
    assert not I(ab([0.1], derivation="modelled"), ab([0.2], derivation="certified"), val)
    assert I(ab([0.1], derivation="certified"), ab([0.2], derivation="modelled"), val)
    # C3 within one granule of m = 4 elements
    assert I(ab([0.1], norm="l2"), ab([0.1], norm="max"), val)      # route A, c = 1
    assert I(ab([0.1], norm="l2"), ab([0.1], norm="l2"), val)       # route B alone would fail
    assert not I(ab([0.1], norm="max"), ab([0.1], norm="l2"), val)
    assert I(ab([0.1], norm="max"), ab([float(C.c3(0.1, "max", "l2", 4))], norm="l2"), val)
    assert not I(ab([0.1], norm="max"), ab([math.nextafter(0.2, 0.0)], norm="l2"), val)
    assert I(ab([0.1], norm="max"), ab([0.5], norm="l1"), val)
    # 4 * 0.1 is exact in binary64, but BA64 rounds every computed bound one
    # ulp up on purpose (Rule 7.1), so the exact boundary is not provable.
    assert not I(ab([0.1], norm="max"), ab([0.4], norm="l1"), val)
    # granularity: element -> tensor (C4b) and tensor -> element (C4a)
    e = Bound("abs", gran="element", eps=[0.1, 0.3, 0.2, 0.0])
    assert I(e, ab([0.3]), val) and not I(e, ab([0.29]), val)
    assert I(ab([0.3]), Bound("abs", gran="element", eps=[0.3] * 4), val)
    assert not I(ab([0.3]), Bound("abs", gran="element", eps=[0.3, 0.3, 0.2, 0.3]), val)
    # rel <-> abs need the value (C5a, C5b)
    r = Bound("rel", eps=[2.0 ** -10])
    need = float(C.c5a(2.0 ** -10, 4.0))
    assert I(r, ab([need]), val) and not I(r, ab([math.nextafter(need, 0.0)]), val)
    assert I(ab([2.0 ** -12]), Bound("rel", eps=[float(C.c5b(2.0 ** -12, 4.0))]), val)
    assert not I(ab([5.0]), Bound("rel", eps=[1e9]), val)            # C5b inapplicable (eps >= nu(v))
    # probabilities: C6, C7a, C7b, C8
    pj = lambda e, d, s="joint", **k: Bound("prob.abs", eps=e, delta=d, scope=s, **k)  # noqa: E731
    assert I(ab([0.1]), pj([0.1], 0.0), val)                          # C6
    assert not I(pj([0.1], 0.0), ab([1.0]), val)                      # prob never implies deterministic
    assert I(pj([0.1], 0.01), pj([0.1], 0.01, "each"), val)           # C7a
    pe = Bound("prob.abs", gran="element", eps=[0.1] * 4, delta=0.01, scope="each")
    assert I(pe, Bound("prob.abs", gran="element", eps=[0.1] * 4, delta=0.01, scope="each"), val)
    assert not I(pe, pj([0.1], 0.01), val)                            # each -> joint needs |G| delta
    assert I(pe, pj([0.1], float(C.c7b(0.01, 4))), val)
    assert not I(pj([0.1], 0.02), pj([0.1], 0.01), val)
    # sense
    bw = lambda a, b: Bound("abs", sense="backward", eps=[a, b])  # noqa: E731
    assert I(bw(1e-10, 1e-11), bw(1e-9, 1e-11), val) and not I(bw(1e-9, 1e-11), bw(1e-10, 1e-11), val)
    assert not I(bw(1e-10, 1e-11), ab([1.0]), val) and not I(ab([1e-20]), bw(1.0, 1.0), val)
    # dist.moments only from exact or moments
    mo = lambda mu, sg, fam="any", corr="any": Bound("dist.moments", eps=[mu], sigma=[sg], family=fam, corr=corr)  # noqa: E731
    assert I(mo(1e-9, 1e-8), mo(1e-9, 2e-8), val) and not I(mo(1e-9, 1e-8), mo(1e-9, 1e-9), val)
    assert not I(mo(1e-9, 1e-8), mo(1e-9, 1e-8, fam="gaussian"), val)
    assert not I(mo(1e-9, 1e-8), mo(1e-9, 1e-8, corr="independent"), val)
    assert I(Bound.exact(), mo(0.0, 0.0), val) and not I(ab([1e-20]), mo(1.0, 1.0), val)
    assert not I(mo(1e-9, 1e-8), ab([1.0]), val)


def test_implies_rule14():
    """A claimed finite magnitude on a granule that holds a NaN or an
    infinity is never proved (Rule 1.4), even from a bound that states a
    small magnitude there; +inf on that granule is provable."""
    val = _v([1.0, NAN, 2.0, 3.0])
    est = Bound("abs", gran="block", block=(2,), eps=[0.1, 0.1])
    assert not C.implies(est, Bound("abs", gran="block", block=(2,), eps=[1.0, 1.0]), val)
    assert C.implies(est, Bound("abs", gran="block", block=(2,), eps=[INF, 1.0]), val)
    assert not C.implies(est, Bound("abs", eps=[1.0]), val)
    assert not C.implies(Bound("abs", eps=[1.0]), Bound("abs", eps=[1.0, 2.0]), _v([1.0, 2.0]))  # malformed
    assert not C.implies(Bound.exact(), Bound("abs", eps=[1.0, 2.0]), _v([1.0, 2.0]))            # malformed
    assert C.implies(Bound.exact(), Bound("abs", gran="element", eps=[1.0, 2.0]), _v([1.0, 2.0]))


def _random_bound(rng, dims, kinds=("abs", "rel")):
    kind = str(rng.choice(kinds))
    gran, block, norm = _random_form(rng, dims)
    ng = _ngran(dims, gran, block)
    lo = -30 if kind.endswith("abs") else -20
    eps = np.ldexp(rng.uniform(1, 2, ng), rng.integers(lo, lo + 12, ng))
    return Bound(kind, gran=gran, block=block, norm=norm, eps=eps)


def test_implies_sound_exact():
    """Property test: for random established/claimed pairs (abs and rel, every
    granularity and norm, claimed magnitudes set around the converted
    value so that both verdicts occur), whenever implies says True, errors
    sampled at the extremes of the established bound satisfy the claimed
    bound exactly. Catches any unsound conversion in either route (a missing
    sqrt(m) or m, C5a/C5b direction errors, a granule partition mismatch)."""
    rng = np.random.default_rng(41)
    n_true = n_false = 0
    for _ in range(260):
        dims = [(4,), (2, 3), (3, 2), (6,)][int(rng.integers(4))]
        vhat = signed(rng, dims, -4, 4)
        val = _v(vhat)
        est = _random_bound(rng, dims)
        cl = _random_bound(rng, dims)
        # claimed magnitudes around what the element route proves
        el = C.element_abs(est, val)
        g = C._elements_to_granules(el, dims, cl.gran, cl.norm, cl.block)
        if cl.kind == "rel":
            vn = C.granule_norm_down(np.abs(vhat), dims, cl.gran, cl.block, cl.norm)
            g = np.asarray(C.c5b(g, vn, inapplicable="inf"))
        factor = float(rng.choice([0.25, 0.9, 1.0, 1.0, 1.5, 4.0]))
        cl.eps = np.where(np.isfinite(g), g * factor, 1.0)
        verdict = C.implies(est, cl, val)
        if not verdict:
            n_false += 1
            continue
        n_true += 1
        flat = vhat.reshape(-1).tolist()
        for _ in range(12):
            err = _sample_error(rng, dims, est, flat)
            if err is None:
                continue
            vref = [F(x) - e for x, e in zip(flat, err)]
            assert _holds(err, dims, est.kind, est.gran, est.block, est.norm, est.eps.tolist(), vref)
            assert _holds(err, dims, cl.kind, cl.gran, cl.block, cl.norm, cl.eps.tolist(), vref), (est, cl)
    assert n_true > 60 and n_false > 30


def _sample_error(rng, dims, b: Bound, flat: list[float]):
    """An exact error satisfying bound b on value flat, at its extremes."""
    gi = _gidx(dims, b.gran, b.block)
    err = [F(0)] * len(flat)
    for g in range(_ngran(dims, b.gran, b.block)):
        idx = [i for i in range(len(flat)) if gi[i] == g]
        e_g = F(float(b.eps[g]))
        if b.kind == "abs":
            pts = _ball(rng, len(idx), b.norm, e_g)
        elif rng.random() < 0.5 and e_g < 1:
            c = e_g / (1 - e_g)
            pts = [-c * F(flat[i]) for i in idx]
        else:
            lo = F(ba64.norm_down([flat[i] for i in idx], b.norm))
            pts = _ball(rng, len(idx), b.norm, e_g * lo / (1 + e_g))
        for i, p in zip(idx, pts):
            err[i] = p
    vref = [F(x) - e for x, e in zip(flat, err)]
    if not _holds(err, dims, b.kind, b.gran, b.block, b.norm, b.eps.tolist(), vref):
        return None
    return err


def test_propagate_speed_smoke():
    """A 200 x 200 matvec with element bounds propagates in well under a few
    seconds (Python-speed prototype; the bound is O(mn) BA64 work).
    Catches an accidental O(m n^2) or per-element Python loop."""
    import time
    rng = np.random.default_rng(51)
    A, x = signed(rng, (200, 200), -2, 2), signed(rng, 200, -2, 2)
    vA = _v(A, Bound("abs", gran="element", eps=np.full(40000, 1e-12)))
    vx = _v(x, Bound("rel", gran="tensor", norm="l2", eps=[1e-9]))
    y = A @ x
    t0 = time.perf_counter()
    b = C.propagate("linalg.matvec", [vA, vx], y, C.LocalError(C.local_matvec(A, x), "certified"),
                    out_gran="tensor", norm="l2")
    assert time.perf_counter() - t0 < 5.0 and b.kind == "abs" and math.isfinite(b.eps[0])


@pytest.mark.slow
def test_soundness_long_run():
    """The randomized soundness tests above, with about 15x more cases
    (slow; run with -m slow). Same failure modes as the fast tests."""
    for op in OPS:
        rng = np.random.default_rng(OPS.index(op) + 5000)
        for _ in range(1500):
            inputs, y, yref, lam_eps = _run_op(op, rng)
            if not np.all(np.isfinite(y)):
                continue
            lam = C.LocalError(np.asarray(lam_eps).reshape(y.shape), "certified")
            gran, block, norm = _random_form(rng, y.shape)
            _check_out(rng, y, yref, C.propagate(op, inputs, y, lam, out_gran=gran, norm=norm, block=block))
    rng = np.random.default_rng(5999)
    n_true = 0
    for _ in range(3000):
        dims = [(4,), (2, 3), (3, 2), (6,)][int(rng.integers(4))]
        vhat = signed(rng, dims, -4, 4)
        val = _v(vhat)
        est, cl = _random_bound(rng, dims), _random_bound(rng, dims)
        el = C.element_abs(est, val)
        g = C._elements_to_granules(el, dims, cl.gran, cl.norm, cl.block)
        if cl.kind == "rel":
            vn = C.granule_norm_down(np.abs(vhat), dims, cl.gran, cl.block, cl.norm)
            g = np.asarray(C.c5b(g, vn, inapplicable="inf"))
        cl.eps = np.where(np.isfinite(g), g * float(rng.choice([0.9, 1.0, 1.1, 2.0])), 1.0)
        if not C.implies(est, cl, val):
            continue
        n_true += 1
        flat = vhat.reshape(-1).tolist()
        for _ in range(8):
            err = _sample_error(rng, dims, est, flat)
            if err is None:
                continue
            vref = [F(x) - e for x, e in zip(flat, err)]
            assert _holds(err, dims, cl.kind, cl.gran, cl.block, cl.norm, cl.eps.tolist(), vref)
    assert n_true > 600
