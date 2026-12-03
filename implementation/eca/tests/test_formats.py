"""eca.formats: exact rounding into E4M3, E5M2, binary16, bfloat16 (and
binary32), and symmetric INT8/INT4 quantization.

Oracles: ml_dtypes 0.7.0 (float8_e4m3fn, float8_e5m2, bfloat16) and NumPy's
float16, bit for bit, for float32 inputs; an exact rational reference written
here (enumerated grid + Fraction comparisons, no shared code with
eca.formats) for float64 inputs. The exhaustive 2^32 test is
`@pytest.mark.slow` and runs only with `-m slow`.
"""
from __future__ import annotations

import bisect
import math
import os
import time
from fractions import Fraction

import ml_dtypes
import numpy as np
import pytest

from eca import formalref
from eca import formats as F

ORACLE = {"e4m3": ml_dtypes.float8_e4m3fn, "e5m2": ml_dtypes.float8_e5m2,
          "bf16": ml_dtypes.bfloat16, "f16": np.float16}
LOWBIT = ("e4m3", "e5m2", "f16", "bf16")


def _slow_selected(request) -> bool:
    expr = request.config.getoption("markexpr") or ""
    return ("slow" in expr and "not slow" not in expr) or os.environ.get("ECA_RUN_SLOW") == "1"


# ---------------------------------------------------------------- helpers --
def oracle_bits(x32: np.ndarray, name: str) -> np.ndarray:
    with np.errstate(invalid="ignore", over="ignore"):
        return x32.astype(ORACLE[name]).view(F.FORMATS[name].dtype)


def assert_matches_oracle(x32: np.ndarray, name: str) -> int:
    """Bit-exact comparison with the oracle. NumPy's float16 keeps NaN
    payloads where eca.formats returns the canonical quiet NaN; for f16 NaN
    inputs we check that both are NaN and ours is canonical with the input's
    sign. Returns the number of elements compared bit for bit."""
    f = F.FORMATS[name]
    mine = F.encode(x32, name)
    ref = oracle_bits(x32, name)
    if name == "f16":
        nan_in = np.isnan(x32)
        assert np.all(mine[~nan_in] == ref[~nan_in]), _first_diff(x32[~nan_in], mine[~nan_in], ref[~nan_in])
        want = (f.nan_bits | (np.signbit(x32[nan_in]).astype(np.int64) << 15)).astype(np.uint16)
        assert np.all(mine[nan_in] == want)
        assert np.all(np.isnan(ref[nan_in].view(np.float16)))
        return int((~nan_in).sum())
    assert np.all(mine == ref), _first_diff(x32, mine, ref)
    return x32.size


def _first_diff(x, mine, ref) -> str:
    i = np.flatnonzero(mine != ref)
    if not i.size:
        return ""
    j = i[0]
    return f"{i.size} mismatches; first x={float(x[j])!r} ({np.float64(x[j]).hex()}) ours={int(mine[j]):#x} oracle={int(ref[j]):#x}"


def grid_floats(name: str):
    """Independent definition of the format's non-negative finite values,
    enumerated from (exponent field, mantissa field), with the parity of
    the mantissa's last bit (for ties to even), plus the 'next point beyond
    the largest finite value' used to decide overflow: 2^(emax+1) (parity
    even) for IEEE-style formats, and 480 (the NaN slot S.1111.111, parity
    odd) for E4M3FN."""
    f = F.FORMATS[name]
    E_top = (1 << f.ebits) - 1
    vals, par = [], []
    for E in range(E_top + 1):
        for M in range(1 << f.mbits):
            if f.has_inf and E == E_top:
                continue
            if not f.has_inf and E == E_top and M == (1 << f.mbits) - 1:
                continue
            if E == 0:
                v = Fraction(M) * Fraction(2) ** (1 - f.bias - f.mbits)
            else:
                v = Fraction((1 << f.mbits) + M) * Fraction(2) ** (E - f.bias - f.mbits)
            vals.append(v)
            par.append(M & 1)
    if f.has_inf:
        beyond, bpar = Fraction(2) ** (E_top - f.bias), 0
    else:
        beyond, bpar = Fraction((1 << (f.mbits + 1)) - 1) * Fraction(2) ** (E_top - f.bias - f.mbits), 1
    return vals, par, beyond, bpar


class ExactRounder:
    """RN-even of a binary64 number into the format, by exact comparison
    with the enumerated grid (Fractions): no code shared with eca.formats."""

    def __init__(self, name: str):
        self.f = F.FORMATS[name]
        vals, par, beyond, bpar = grid_floats(name)
        self.grid = vals + [beyond]
        self.par = par + [bpar]
        self.gf = [float(v) for v in self.grid]     # exact: all are binary64 numbers
        assert all(Fraction(a) == b for a, b in zip(self.gf, self.grid))

    def __call__(self, x: float, saturate: bool = False) -> float:
        if math.isnan(x):
            return math.nan
        neg = math.copysign(1.0, x) < 0
        a = abs(x)
        if math.isinf(a):
            r = self.f.max_finite if saturate else (math.inf if self.f.has_inf else math.nan)
            return -r if neg else r
        i = bisect.bisect_left(self.gf, a)
        if i < len(self.gf) and self.gf[i] == a:
            k = i
        elif i == len(self.gf):
            k = None                               # beyond the overflow point
        else:
            lo, hi = self.grid[i - 1], self.grid[i]
            da, db = Fraction(a) - lo, hi - Fraction(a)
            if da < db:
                k = i - 1
            elif db < da:
                k = i
            else:
                k = i - 1 if self.par[i - 1] == 0 else i
        if k is None or k == len(self.grid) - 1:   # overflow
            r = self.f.max_finite if saturate else (math.inf if self.f.has_inf else math.nan)
        else:
            r = self.gf[k]
        return -r if neg else r


def boundary_points64(name: str) -> np.ndarray:
    """Every finite value, every midpoint between adjacent values (including
    the overflow threshold max + ulp/2 and the midpoint 0..min_subnormal),
    each with its float64 neighbours, both signs."""
    vals, _, beyond, _ = grid_floats(name)
    v = np.array([float(t) for t in vals] + [float(beyond)])
    mids = (v[:-1] + v[1:]) / 2                    # exact in binary64
    core = np.concatenate([v[:-1], mids, [F.FORMATS[name].overflow_threshold]])
    pts = np.concatenate([core, np.nextafter(core, np.inf), np.nextafter(core, -np.inf)])
    pts = pts[np.isfinite(pts)]
    return np.concatenate([pts, -pts])


def boundary_points32(name: str) -> np.ndarray:
    """As boundary_points64, with float32 neighbours (every point and
    midpoint of these formats is a float32 number: at most 24 bits)."""
    vals, _, beyond, _ = grid_floats(name)
    v = np.array([float(t) for t in vals] + [float(beyond)])
    mids = (v[:-1] + v[1:]) / 2
    core = np.concatenate([v[:-1], mids, [F.FORMATS[name].overflow_threshold]])
    c32 = core.astype(np.float32)
    assert np.all(c32.astype(np.float64) == core), "a boundary point is not a float32 number"
    with np.errstate(over="ignore"):
        pts = np.concatenate([c32, np.nextafter(c32, np.float32(np.inf)), np.nextafter(c32, np.float32(-np.inf))])
    return np.concatenate([pts, -pts])


def specials32() -> np.ndarray:
    pats = np.array([0x00000000, 0x80000000, 0x7f800000, 0xff800000, 0x7fc00000, 0xffc00000,
                     0x7f800001, 0xff800001, 0x7fbfffff, 0x7fffffff, 0x00000001, 0x80000001,
                     0x007fffff, 0x00800000, 0x7f7fffff, 0xff7fffff, 0x3f800000, 0x477fe000,
                     0x477ff000, 0x477fefff, 0x47800000, 0x43e80000, 0x43e7ffff, 0x43e80001],
                    dtype=np.uint32)
    return pats.view(np.float32)


# ----------------------------------------------------------- constants --
def test_format_constants():
    """Catches a wrong bias/emax/NaN convention (e.g. E4M3 with IEEE-style
    infinities would give max 240, E5M2 without them 114688)."""
    e4, e5, h, b = (F.FORMATS[k] for k in LOWBIT)
    assert (e4.p, e4.emin, e4.emax, e4.max_finite, e4.min_subnormal) == (4, -6, 8, 448.0, 2.0 ** -9)
    assert (e5.p, e5.emin, e5.emax, e5.max_finite, e5.min_subnormal) == (3, -14, 15, 57344.0, 2.0 ** -16)
    assert (h.p, h.emin, h.emax, h.max_finite) == (11, -14, 15, 65504.0)
    assert (b.p, b.emin, b.emax) == (8, -126, 127)
    for k in LOWBIT:
        f = F.FORMATS[k]
        assert f.u == 2.0 ** -f.p and f.eta == 2.0 ** (f.emin - f.p)
        fi = ml_dtypes.finfo(ORACLE[k])
        assert float(fi.max) == f.max_finite
        assert float(fi.smallest_subnormal) == f.min_subnormal
        assert float(fi.smallest_normal) == f.tiny
    # the same constants as the Formal reference (uncertainty/reference.py) where it defines them
    ref = formalref.uncertainty()
    for k, rf in (("e4m3", ref.E4M3), ("f16", ref.BINARY16), ("bf16", ref.BFLOAT16), ("f32", ref.BINARY32)):
        f = F.FORMATS[k]
        assert (f.p, f.emin, f.emax) == (rf.p, rf.emin, rf.emax)
        assert Fraction(f.max_finite) == rf.max_finite and Fraction(f.eta) == rf.eta
        assert Fraction(f.overflow_threshold) == rf.overflow_threshold


# --------------------------------------------- float32 inputs vs ml_dtypes --
@pytest.mark.parametrize("name", LOWBIT)
def test_float32_specials_and_boundaries_bit_exact(name):
    """Every representable value, every midpoint (the tie cases: catches
    ties-away or truncation), midpoint +-1 float32 ulp, the overflow
    threshold (catches E4M3 overflow to 448 instead of NaN, or E5M2 to 57344
    instead of inf), the subnormal boundary (catches flush-to-zero), signed
    zeros and NaN/inf patterns."""
    x = np.concatenate([boundary_points32(name), specials32()])
    n = assert_matches_oracle(x, name)
    assert n >= x.size - 20


@pytest.mark.parametrize("name", LOWBIT)
def test_float32_random_patterns_bit_exact(name):
    """2^20 uniformly random float32 bit patterns (fixed seed). Random
    patterns cover every exponent of float32 uniformly, so most land far
    outside these formats' range: that exercises overflow and underflow;
    the boundary test above covers the in-range rounding cases densely."""
    rng = np.random.default_rng(20261130)
    x = rng.integers(0, 2 ** 32, size=1 << 20, dtype=np.uint64).astype(np.uint32).view(np.float32)
    assert_matches_oracle(x, name)


@pytest.mark.parametrize("name", LOWBIT)
def test_float32_random_in_range_bit_exact(name):
    """2^18 random float32 values inside the format's range, log-uniform in
    magnitude from below the smallest subnormal to above the overflow
    threshold: the rounding of typical data."""
    f = F.FORMATS[name]
    rng = np.random.default_rng(7)
    lo, hi = math.log2(f.min_subnormal) - 3, math.log2(f.overflow_threshold) + 1
    mag = np.exp2(rng.uniform(lo, hi, size=1 << 18))
    with np.errstate(over="ignore"):
        x = (mag * rng.choice([-1.0, 1.0], size=mag.size)).astype(np.float32)
    assert_matches_oracle(x, name)


def test_saturate_and_signed_zero():
    """saturate=True clamps finite overflow and infinities to +-max_finite
    and leaves NaN NaN (catches saturating NaN to max); a tiny negative
    value rounds to -0, not +0 (catches lost sign)."""
    x = np.array([1000.0, -1000.0, np.inf, -np.inf, 464.0, 464.5, np.nan, -0.0, -1e-30, 1e-30])
    e4 = F.round_to(x, "e4m3", saturate=True)
    assert list(e4[:6]) == [448.0, -448.0, 448.0, -448.0, 448.0, 448.0] and np.isnan(e4[6])
    assert np.signbit(e4[7]) and np.signbit(e4[8]) and not np.signbit(e4[9]) and e4[8] == 0
    e4n = F.round_to(x, "e4m3")
    assert np.all(np.isnan(e4n[[0, 1, 2, 3, 5]])) and e4n[4] == 448.0
    e5 = F.round_to(np.array([1e6, -np.inf, 61440.0, 61439.0]), "e5m2", saturate=True)
    assert list(e5) == [57344.0, -57344.0, 57344.0, 57344.0]
    e5n = F.round_to(np.array([1e6, -np.inf, 61440.0, 61439.0]), "e5m2")
    assert list(e5n) == [np.inf, -np.inf, np.inf, 57344.0]
    assert F.encode(np.array([-0.0]), "e4m3")[0] == 0x80 and F.encode(np.array([-0.0]), "bf16")[0] == 0x8000


@pytest.mark.parametrize("name", LOWBIT + ("f32",))
def test_decode_exact_and_roundtrip(name):
    """decode of every bit pattern equals the oracle's value exactly (for
    f32: a sample), and encode(decode(b)) == b for every non-NaN pattern
    (catches an off-by-one in bias or subnormal scaling)."""
    f = F.FORMATS[name]
    if f.nbits <= 16:
        b = np.arange(1 << f.nbits, dtype=np.uint64).astype(f.dtype)
        with np.errstate(invalid="ignore"):
            ref = b.view(ORACLE[name]).astype(np.float64)
    else:
        rng = np.random.default_rng(3)
        b = rng.integers(0, 2 ** 32, size=1 << 18, dtype=np.uint64).astype(np.uint32)
        with np.errstate(invalid="ignore"):
            ref = b.view(np.float32).astype(np.float64)
    d = F.decode(b, name)
    nan = np.isnan(ref)
    assert np.array_equal(np.isnan(d), nan)
    assert np.all(d[~nan] == ref[~nan]) and np.array_equal(np.signbit(d[~nan]), np.signbit(ref[~nan]))
    assert np.all(F.encode(d[~nan], name) == b[~nan])
    nb = F.encode(d[nan], name)
    sign = (b[nan].astype(np.int64) >> (f.nbits - 1)) & 1
    assert np.all(nb == (f.nan_bits | (sign << (f.nbits - 1))))


# ------------------------------------------------ float64 inputs vs exact --
@pytest.mark.parametrize("name", LOWBIT + ("f32",))
def test_float64_midpoints_exact_reference(name):
    """Float64 inputs: every midpoint between adjacent values and its float64
    neighbours, against the exact rational reference. Catches double
    rounding through float32: e.g. 1.0625 + 2^-40 is above the E4M3 midpoint
    1.0625, so it must round to 1.125; rounding to float32 first gives
    1.0625 exactly, a tie, which goes to 1.0."""
    if name == "f32":
        # binary32 has 2^32 patterns: a dense random sample of midpoints and
        # neighbours, against the Formal reference's exact rational rounding
        ref = formalref.uncertainty()
        rng = np.random.default_rng(11)
        a = rng.integers(0, 0x7f7fffff, size=3000, dtype=np.int64).astype(np.uint32).view(np.float32)
        a = np.abs(a.astype(np.float64))
        b = np.nextafter(a.astype(np.float32), np.float32(np.inf)).astype(np.float64)
        core = np.concatenate([(a + b) / 2, a, [F.FORMATS["f32"].overflow_threshold, 2.0 ** -150, 2.0 ** -149]])
        x = np.concatenate([core, np.nextafter(core, np.inf), np.nextafter(core, -np.inf)])
        x = np.concatenate([x, -x])
        want = np.array([float(ref.rn_format(Fraction(float(v)), ref.BINARY32)) for v in x])
        assert np.array_equal(F.round_to(x, "f32"), want)
        return
    rounder = ExactRounder(name)
    x = boundary_points64(name)
    if name in ("f16", "bf16"):
        assert x.size > 300_000          # the whole set: about 6 x 32k midpoints/values per sign
    want = np.array([rounder(float(v)) for v in x])
    got = F.round_to(x, name)
    same = (got == want) | (np.isnan(got) & np.isnan(want))
    assert np.all(same), f"{int((~same).sum())} mismatches, first x={x[~same][0]!r}"
    assert np.array_equal(np.signbit(got[~np.isnan(got)]), np.signbit(want[~np.isnan(want)]))
    # bit patterns too (encode goes through the same rounding plus packing)
    assert np.all(F.decode(F.encode(x, name), name)[~np.isnan(want)] == want[~np.isnan(want)])


def test_double_rounding_example():
    """The documented example [computed]: single rounding from binary64 vs
    rounding through binary32 first."""
    x = np.array([1.0625 + 2.0 ** -40])
    assert F.round_to(x, "e4m3")[0] == 1.125
    assert F.round_to(x.astype(np.float32), "e4m3")[0] == 1.0      # what a float32 detour gives
    y = np.array([1.0 + 2.0 ** -8 + 2.0 ** -40])                     # bf16: tie in binary32
    assert F.round_to(y, "bf16")[0] == 1.0078125
    assert F.round_to(y.astype(np.float32), "bf16")[0] == 1.0


@pytest.mark.parametrize("name", LOWBIT)
def test_ml_dtypes_float64_path_characterized(name):
    """Finding out what the oracle does with float64 inputs (task item): on
    the same float64 boundary set, ml_dtypes 0.7.0 (and NumPy's float16)
    agree with the exact reference everywhere, i.e. they round binary64
    directly and do NOT double-round through binary32 [computed]. If a
    future ml_dtypes changes this, the README's statement must change."""
    rounder = ExactRounder(name)
    x = boundary_points64(name)
    want = np.array([rounder(float(v)) for v in x])
    with np.errstate(invalid="ignore", over="ignore"):
        got = x.astype(ORACLE[name]).astype(np.float64)
    same = (got == want) | (np.isnan(got) & np.isnan(want))
    assert np.all(same), f"ml_dtypes float64 path differs from exact RN at {int((~same).sum())} points"


@pytest.mark.slow
def test_exhaustive_float32_all_formats(request):
    """All 2^32 float32 bit patterns, for E4M3, E5M2, bfloat16 and binary16,
    bit for bit against the oracle (chunks of 2^24). Run with -m slow."""
    if not _slow_selected(request):
        pytest.skip("exhaustive 2^32 test: run with -m slow (or ECA_RUN_SLOW=1)")
    chunk = 1 << 24
    counts = {}
    t0 = time.perf_counter()
    for name in LOWBIT:
        n_cmp = 0
        for start in range(0, 1 << 32, chunk):
            x = np.arange(start, start + chunk, dtype=np.uint64).astype(np.uint32).view(np.float32)
            n_cmp += assert_matches_oracle(x, name)
        counts[name] = n_cmp
    dt = time.perf_counter() - t0
    print(f"\nexhaustive: {counts} bit-exact comparisons in {dt:.0f} s")
    assert counts["e4m3"] == counts["e5m2"] == counts["bf16"] == 1 << 32
    # binary16: NaN inputs are checked for class and canonical bits, not payload
    n_nan32 = 2 * ((1 << 23) - 1)
    assert counts["f16"] == (1 << 32) - n_nan32


# --------------------------------------------------------------- quantize --
def _exact_err(q, s, x):
    return abs(Fraction(int(q)) * Fraction(float(s)) - Fraction(float(x)))


def _data(rng, n):
    """Mixed data: normal, heavy-tailed, wide dynamic range, and values
    placed exactly at and next to half-integer multiples of a scale (where
    the binary64 quotient's rounding error decides q)."""
    parts = [rng.standard_normal(n), rng.standard_cauchy(n), np.exp2(rng.uniform(-60, 60, n)) * rng.choice([-1, 1], n)]
    return np.concatenate(parts)


@pytest.mark.parametrize("bits", [8, 4])
@pytest.mark.parametrize("scale_type", ["f32", "f16"])
def test_quantize_range_scale_and_bound(bits, scale_type):
    """q in [-qmax, qmax] and nothing clips; each scale is exactly a
    scale_type number and is the least one with s*qmax >= max|x| (catches a
    scale rounded to nearest, which clips); lam bounds the exact error
    |q*s - x| on every element (catches dropping the binary64 quotient term
    u|x| of R-CONVERT item 2). 3 x 4096 elements per case, all deterministic
    statements: one violation is a bug, and zero violations in 12288
    elements bounds a per-element violation rate below 2.4e-4 at 95%."""
    rng = np.random.default_rng(bits * 10 + len(scale_type))
    qmax = F.qmax_for(bits)
    x = _data(rng, 4096)
    if scale_type == "f16":
        x = np.clip(x, -6e4, 6e4)           # keep max|x|/qmax inside binary16
    for kw in ({}, {"axis": 1}, {"axis": 0}, {"block": (4, 64)}):
        X = x.reshape(48, 256)
        q, s, lam = F.quantize_symmetric(X, bits, scale_type=scale_type, **kw)
        assert q.dtype == np.int8 and q.shape == X.shape and lam.shape == X.shape
        assert np.all(np.abs(q.astype(int)) <= qmax)
        sdt = np.float32 if scale_type == "f32" else np.float16
        assert np.all(s.astype(sdt).astype(np.float64) == s)
        gran, blk = F.quant_granularity(X.shape, kw.get("axis"), kw.get("block"))
        from eca.core.value import granule_index
        gi = granule_index(gran, X.shape, blk)
        gmax = np.zeros(s.size)
        np.maximum.at(gmax, gi, np.abs(X).reshape(-1))
        assert np.all(s * qmax >= gmax)                       # exact (<= 31 bits)
        prev = np.nextafter(s.astype(sdt), sdt(0)).astype(np.float64)
        assert np.all((prev * qmax < gmax) | (s == 0))         # least such scale
        viol = 0
        for qi, si, xi, li in zip(q.reshape(-1), s[gi], X.reshape(-1), lam.reshape(-1)):
            # dequantization is exact in binary64 (item 3 not needed)
            assert Fraction(float(qi) * float(si)) == Fraction(int(qi)) * Fraction(float(si))
            if _exact_err(qi, si, xi) > Fraction(float(li)):
                viol += 1
        assert viol == 0


def test_quantize_bound_tight_cases():
    """Inputs at k*s + s/2 and their binary64 neighbours, where q is decided
    by the rounded quotient: the exact error can exceed s/2 (the uncertainty
    spec's counterexample shape), and lam must still bound it."""
    rng = np.random.default_rng(99)
    worst_ratio = 0.0
    for _ in range(200):
        s = float(np.float32(np.exp2(rng.uniform(-20, 20))))
        k = rng.integers(-126, 127, size=64)
        base = (k + 0.5) * s
        x = np.concatenate([base, np.nextafter(base, np.inf), np.nextafter(base, -np.inf), [127 * s]])
        q, sc, lam = F.quantize_symmetric(x, 8)
        assert sc.size == 1
        for qi, xi, li in zip(q, x, lam):
            err = _exact_err(qi, sc[0], xi)
            assert err <= Fraction(float(li))
            worst_ratio = max(worst_ratio, float(err / Fraction(float(sc[0]))))
    assert worst_ratio <= 0.5 + 1e-9


def test_quantize_lam_bit_identical_to_reference():
    """lam equals the vendored reference quantize_local(x, s, 'binary64') bit
    for bit (catches a different BA64 evaluation order)."""
    ref = formalref.uncertainty()
    rng = np.random.default_rng(5)
    x = _data(rng, 300)
    q, s, lam = F.quantize_symmetric(x, 8)
    for xi, li in zip(x, lam):
        assert li == ref.quantize_local(float(xi), float(s[0]), "binary64")


def test_quantize_zero_granules_and_refusals():
    """An all-zero row gets scale 0, q = 0, and a (tiny, BA64) bound; a
    non-finite input and an f16 scale overflow are refused, not clipped."""
    X = np.zeros((3, 4))
    X[1] = [1.0, -2.0, 0.5, 0.0]
    q, s, lam = F.quantize_symmetric(X, 8, axis=1)
    assert s[0] == 0 and s[2] == 0 and s[1] > 0 and np.all(q[0] == 0) and np.all(q[2] == 0)
    # BA64: up(0.5*0) = 2^-1074, + up(u*0), + up(0*eta): five steps of 2^-1074 (true error 0)
    assert np.all(lam[0] == 5 * 2.0 ** -1074) and np.all(lam[2] == 5 * 2.0 ** -1074)
    with pytest.raises(ValueError):
        F.quantize_symmetric(np.array([1.0, np.inf]), 8)
    with pytest.raises(OverflowError):
        F.quantize_symmetric(np.array([1e7]), 8, scale_type="f16")
    q4, s4, _ = F.quantize_symmetric(np.array([-3.0, 1.0, 3.0]), 4)
    assert list(q4) == [-7, 2, 7] and s4[0] * 7 >= 3.0


def test_int4_pack_roundtrip():
    """Nibble packing is lossless for every INT4 value and odd counts."""
    q = np.array([-8, -7, -1, 0, 1, 7, 3], dtype=np.int8)
    p = F.pack_int4(q)
    assert p.size == 4 and np.array_equal(F.unpack_int4(p, q.size), q)
    rng = np.random.default_rng(1)
    q = rng.integers(-8, 8, size=1001).astype(np.int8)
    assert np.array_equal(F.unpack_int4(F.pack_int4(q), q.size), q)
    with pytest.raises(ValueError):
        F.pack_int4(np.array([8]))
