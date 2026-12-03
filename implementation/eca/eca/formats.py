"""Exact low-bit number formats: rounding into OCP FP8 (E4M3, E5M2), IEEE
binary16, bfloat16 and binary32, and symmetric INT8/INT4 quantization with
its local-error bound (eca.spec.uncertainty 1.0.0-draft.3, section 6.2,
R-CONVERT).

This is the implementation the low-bit engines compute with. It does NOT use
ml_dtypes at run time; ml_dtypes (and NumPy's float16) are only the test
oracles (tests/test_formats.py).

Rounding (`round_to`, `encode`)
-------------------------------
One rounding, to nearest with ties to even, from the input's EXACT value.
Float64 inputs are never rounded through float32 first. The method is exact
binary64 arithmetic: for |x| with exponent e = floor(log2|x|), the quantum
is 2^(max(e, emin) - (p - 1)); scaling |x| by the inverse quantum is exact
(a power-of-two scaling whose result is a normal or exactly representable
binary64 number), `rint` rounds the scaled value to an integer with ties to
even, and scaling back is exact. Gradual underflow falls out of the
max(e, emin) clamp. [reasoned; tested bit for bit against ml_dtypes and an
exact rational reference]

Overflow: a rounded magnitude above the largest finite value becomes +-inf
in a format with infinities (E5M2, binary16, bfloat16, binary32). E4M3 has
no infinity: it becomes NaN, as ml_dtypes' float8_e4m3fn does [computed:
tests/test_formats.py], or +-448 with `saturate=True`. With `saturate=True`
an infinite input also becomes +-max_finite (the CUDA "satfinite" reading;
the OCP specification was not read in this session [unverified]). NaN keeps
its sign and becomes the format's canonical quiet NaN (E4M3 S.1111.111,
E5M2 S.11111.10, binary16 S.11111.1000000000, bfloat16 0x7fc0|S, binary32
0x7fc00000|S), which is what ml_dtypes produces for E4M3, E5M2 and bfloat16.
NumPy's float16 cast keeps NaN payloads instead; this module does not.

Prototype limits: all arithmetic is host binary64 under NumPy (vectorized, but
Python-speed for small arrays); there is no hardware FP8 here, and nothing
about the speed of these functions says anything about an FP8 engine.

Quantization (`quantize_symmetric`)
-----------------------------------
q = rint(fl64(x / s)) with one symmetric scale s per granule, s the least
value of the scale type with s * qmax >= max|x| over the granule, so no
element clips. INT8: q in [-127, 127]; INT4: q in [-7, 7] (the symmetric
range: -8 is never produced, so that the grid is symmetric and -q is always
representable). The local error per element is R-CONVERT 'uniform
quantization' item 2 (quotient computed in binary64):
    lambda_i = s/2 + u|x_i| + s*eta,   u = 2^-53, eta = 2^-1075 (enters as 2^-1074)
evaluated in BA64 by eca.core.compose.quantize_local (the reference's order). Item 3 (rounded dequantization)
does not apply: q*s has at most 7 + 24 significant bits for f32 or f16
scales, so it is exact in binary64 [reasoned].
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from eca.core import ba64
from eca.core.value import granule_count, granule_index


@dataclass(frozen=True)
class Format:
    """A binary floating-point format with round-to-nearest-even.

    p = mbits + 1 (implicit bit included); emin = 1 - bias; emax is the
    exponent of the largest finite binade."""
    name: str
    ebits: int
    mbits: int
    bias: int
    has_inf: bool          # IEEE-style: exponent all ones holds inf and NaN
    carrier: str           # eca.xf draft.2 etype that holds every value exactly
    storage: str           # numpy dtype of the bit patterns ('uint8', 'uint16', 'uint32')

    @property
    def nbits(self) -> int:
        return 1 + self.ebits + self.mbits

    @property
    def p(self) -> int:
        return self.mbits + 1

    @property
    def emin(self) -> int:
        return 1 - self.bias

    @property
    def emax(self) -> int:
        top = (1 << self.ebits) - 1
        return (top - 1 if self.has_inf else top) - self.bias

    @property
    def u(self) -> float:
        """Unit roundoff 2^-p."""
        return 2.0 ** -self.p

    @property
    def eta(self) -> float:
        """Half the subnormal spacing, 2^(emin - p) (uncertainty spec 6.2)."""
        return 2.0 ** (self.emin - self.p)

    @property
    def tiny(self) -> float:
        """Smallest normal number 2^emin."""
        return 2.0 ** self.emin

    @property
    def min_subnormal(self) -> float:
        return 2.0 ** (self.emin - self.mbits)

    @property
    def max_finite(self) -> float:
        if self.has_inf:
            return (2.0 - 2.0 ** -self.mbits) * 2.0 ** self.emax
        # E4M3FN: the all-ones mantissa at the top exponent is NaN.
        return (2.0 - 2.0 ** (1 - self.mbits)) * 2.0 ** self.emax

    @property
    def ulp_max(self) -> float:
        return 2.0 ** (self.emax - self.mbits)

    @property
    def overflow_threshold(self) -> float:
        """R-CONVERT's saturation check: RN neither overflows nor saturates
        when |x| < max_finite + ulp_max/2 (exact in binary64)."""
        return self.max_finite + self.ulp_max / 2

    @property
    def dtype(self) -> np.dtype:
        return np.dtype(self.storage)

    @property
    def nan_bits(self) -> int:
        """Canonical NaN magnitude (sign bit clear)."""
        if self.has_inf:
            return (((1 << self.ebits) - 1) << self.mbits) | (1 << (self.mbits - 1))
        return (1 << (self.nbits - 1)) - 1

    @property
    def inf_bits(self) -> int | None:
        return (((1 << self.ebits) - 1) << self.mbits) if self.has_inf else None


FORMATS: dict[str, Format] = {
    "e4m3": Format("e4m3", 4, 3, 7, False, "f16", "uint8"),     # OCP FP8 E4M3 (FN: finite + NaN)
    "e5m2": Format("e5m2", 5, 2, 15, True, "f16", "uint8"),     # OCP FP8 E5M2 (IEEE-style specials)
    "f16": Format("f16", 5, 10, 15, True, "f16", "uint16"),     # IEEE binary16
    "bf16": Format("bf16", 8, 7, 127, True, "bf16", "uint16"),  # bfloat16
    # binary32 is here so that the fp32 engine shares the same code path;
    # it is not a low-bit format.
    "f32": Format("f32", 8, 23, 127, True, "f32", "uint32"),
}


def get(fmt) -> Format:
    return fmt if isinstance(fmt, Format) else FORMATS[fmt]


# ------------------------------------------------------------ rounding --
def _f64(x) -> np.ndarray:
    a = np.asarray(x)
    if a.dtype.kind not in "fiu":
        raise TypeError(f"expected a real array, got {a.dtype}")
    with np.errstate(invalid="ignore"):        # widening a signalling NaN raises 'invalid'
        return a.astype(np.float64, copy=False)


def round_to(x, fmt, *, saturate: bool = False) -> np.ndarray:
    """RN-even of every element of x (float64/float32/float16 array) into
    `fmt`, returned as float64 (exact: every value of these formats is a
    binary64 number). Overflow: +-inf (formats with infinities) or NaN
    (E4M3), or +-max_finite when `saturate`. NaN stays NaN with its sign."""
    f = get(fmt)
    x = _f64(x)
    a = np.abs(x)
    with np.errstate(invalid="ignore", over="ignore"):
        _, E = np.frexp(a)                        # a = m 2^E, m in [0.5, 1)
        qexp = np.maximum(E.astype(np.int64) - 1, f.emin) - f.mbits
        r = np.ldexp(np.rint(np.ldexp(a, -qexp)), qexp)
        over = r > f.max_finite                   # NaN compares False
        if np.any(over):
            if saturate:
                r = np.where(over, f.max_finite, r)
            elif f.has_inf:
                r = np.where(over, np.inf, r)
            else:
                r = np.where(over, np.nan, r)
        return np.copysign(r, x)


def encode(x, fmt, *, saturate: bool = False) -> np.ndarray:
    """Bit patterns of RN-even(x) in `fmt`: uint8 (FP8), uint16 (binary16,
    bfloat16) or uint32 (binary32). Same rounding as `round_to`; signed
    zero preserved; NaN -> the canonical quiet NaN with the input's sign."""
    f = get(fmt)
    x = _f64(x)
    r = round_to(x, f, saturate=saturate)
    neg = np.signbit(x)            # sign of the input (also for NaN and for results that round to 0)
    a = np.abs(r)
    fin = np.isfinite(a)
    af = np.where(fin, a, 0.0)
    m, E = np.frexp(af)
    normal = af >= f.tiny
    mant = np.where(normal, np.ldexp(m, f.mbits + 1) - (1 << f.mbits), np.ldexp(af, f.mbits - f.emin))
    biased = np.where(normal, E.astype(np.int64) - 1 + f.bias, 0)
    bits = (biased << f.mbits) | mant.astype(np.int64)
    bits = np.where(np.isnan(a), f.nan_bits, bits)
    if f.has_inf:
        bits = np.where(np.isinf(a), f.inf_bits, bits)
    bits = bits | (neg.astype(np.int64) << (f.nbits - 1))
    return bits.astype(f.dtype)


def decode(bits, fmt) -> np.ndarray:
    """Exact float64 value of every bit pattern (NaN for NaN patterns)."""
    f = get(fmt)
    b = np.asarray(bits).astype(np.int64)
    if np.any((b < 0) | (b >= (1 << f.nbits))):
        raise ValueError(f"bit pattern out of range for {f.name}")
    s = (b >> (f.nbits - 1)) & 1
    E = (b >> f.mbits) & ((1 << f.ebits) - 1)
    M = b & ((1 << f.mbits) - 1)
    Mf = M.astype(np.float64)
    val = np.where(E == 0, np.ldexp(Mf, f.emin - f.mbits),
                   np.ldexp(Mf + (1 << f.mbits), E - f.bias - f.mbits))
    top = (1 << f.ebits) - 1
    if f.has_inf:
        val = np.where((E == top) & (M == 0), np.inf, val)
        val = np.where((E == top) & (M != 0), np.nan, val)
    else:
        val = np.where((E == top) & (M == (1 << f.mbits) - 1), np.nan, val)
    return np.where(s == 1, -val, val)


def on_grid(x, fmt) -> np.ndarray:
    """True where x is a value of `fmt` (NaN counts; +-inf only if the format
    has infinities). For checking that carried inputs (FP8 in f16) really lie
    on the narrower grid, as the engines' error models assume."""
    f = get(fmt)
    x = _f64(x)
    r = round_to(x, f)
    with np.errstate(invalid="ignore"):
        return (r == x) | np.isnan(x)


# ---------------------------------------------------- carrier storage --
def to_carrier(r, fmt) -> np.ndarray:
    """Values already on `fmt`'s grid (float64) -> storage array of the
    format's carrier etype (eca.core.etypes): f16 -> float16, bf16 -> uint16
    bit patterns, f32 -> float32. Exact (checked)."""
    f = get(fmt)
    r = _f64(r)
    if f.carrier == "f16":
        out = r.astype(np.float16)
    elif f.carrier == "bf16":
        out = encode(r, "bf16")
    elif f.carrier == "f32":
        out = r.astype(np.float32)
    else:  # pragma: no cover - no other carriers
        raise ValueError(f.carrier)
    back = decode(out, "bf16") if f.carrier == "bf16" else out.astype(np.float64)
    with np.errstate(invalid="ignore"):
        ok = (back == r) | (np.isnan(back) & np.isnan(r))
    if not np.all(ok):
        raise ValueError(f"values not exactly representable in carrier {f.carrier}")
    return out


# --------------------------------------------------------- quantization --
STYPE_FORMATS = {"f32": "f32", "f16": "f16"}
U64 = ba64.U64
ETA64_UP = ba64.ETA64_UP


def qmax_for(bits: int) -> int:
    if bits not in (8, 4):
        raise ValueError("bits must be 8 or 4")
    return (1 << (bits - 1)) - 1


def quant_granularity(shape: tuple[int, ...], axis: int | None = None,
                      block: tuple[int, ...] | None = None) -> tuple[str, tuple[int, ...] | None]:
    """The eca.xf AFFINE granularity for `quantize_symmetric`'s arguments.

    axis=k reduces over axis k, np.max(|x|, axis=k) style: one scale per
    index combination of the other axes, i.e. block = (1, ..., dims[k], ..., 1).
    For a matrix, axis=1 gives one scale per row (block (1, n)) and axis=0
    one per column (block (m, 1))."""
    if axis is not None and block is not None:
        raise ValueError("give axis or block, not both")
    shape = tuple(int(d) for d in shape)
    if block is not None:
        block = tuple(int(b) for b in block)
        if len(block) != len(shape) or any(b < 1 for b in block):
            raise ValueError("block rank must equal tensor rank and every block dimension be >= 1")
        return "block", block
    if axis is not None:
        if not shape:
            raise ValueError("axis given for a scalar")
        k = axis % len(shape)
        return "block", tuple(max(shape[k], 1) if j == k else 1 for j in range(len(shape)))
    return "tensor", None


def _ru_scale(t_exact_num: np.ndarray, qmax: int, stype: str) -> np.ndarray:
    """Least value c of the scale format with c * qmax >= g (g = per-granule
    max|x|, float64), i.e. RU(g / qmax). c * qmax is exact in binary64 (at
    most 24 + 7 significant bits), so the comparisons are exact."""
    g = t_exact_num
    sf = get(STYPE_FORMATS[stype])
    sdt = np.float32 if stype == "f32" else np.float16
    with np.errstate(over="ignore"):
        c = round_to(g / qmax, sf)              # within one ulp of RU(g/qmax)
    if np.any(~np.isfinite(c)):
        raise OverflowError(f"a granule's scale max|x|/{qmax} exceeds the largest {stype}")
    for _ in range(4):                          # move up while too small
        low = c * qmax < g
        if not np.any(low):
            break
        c = np.where(low, np.nextafter(c.astype(sdt), sdt(np.inf)).astype(np.float64), c)
    for _ in range(4):                          # move down while the predecessor still fits
        prev = np.nextafter(c.astype(sdt), sdt(0)).astype(np.float64)
        fits = (c > 0) & (prev * qmax >= g)
        if not np.any(fits):
            break
        c = np.where(fits, prev, c)
    if np.any(~np.isfinite(c)) or np.any(c * qmax < g):
        raise OverflowError(f"a granule's scale exceeds the largest {stype}")
    return c


def quantize_symmetric(x, bits: int, *, axis: int | None = None, block: tuple[int, ...] | None = None,
                       scale_type: str = "f32") -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Symmetric uniform quantization to INT8 or INT4 with one scale per granule.

    Returns (q, scales, lam):
      q      int8 array of x's shape, |q| <= qmax (127 or 7); INT4 is carried in int8;
      scales float64, one per granule in row-major tile order (eca.xf AFFINE
             order), each exactly representable in `scale_type` ('f32' or
             'f16'); an all-zero granule gets scale 0;
      lam    float64 array of x's shape: the local error bound
             |q_i * s_g(i) - x_i| <= lam_i (R-CONVERT uniform quantization,
             item 2, BA64).
    Granularity: per tensor (default), `axis` (see quant_granularity) or an
    explicit `block`. Non-finite inputs are refused (no finite scale exists).
    """
    if scale_type not in STYPE_FORMATS:
        raise ValueError("scale_type must be 'f32' or 'f16'")
    qmax = qmax_for(bits)
    x = _f64(x)
    if not np.all(np.isfinite(x)):
        raise ValueError("quantize_symmetric: non-finite input has no finite scale")
    dims = tuple(x.shape)
    gran, blk = quant_granularity(dims, axis, block)
    ng = granule_count(gran, dims, blk)
    gi = granule_index(gran, dims, blk)
    ax = np.abs(x).reshape(-1)
    gmax = np.zeros(ng)
    if ax.size:
        np.maximum.at(gmax, gi, ax)
    scales = _ru_scale(gmax, qmax, scale_type)
    s_el = scales[gi]
    with np.errstate(invalid="ignore", divide="ignore"):
        quot = np.where(s_el > 0, x.reshape(-1) / np.where(s_el > 0, s_el, 1.0), 0.0)
    q = np.rint(quot)
    if np.any(np.abs(q) > qmax):            # cannot happen: s * qmax >= max|x| exactly
        raise AssertionError("quantize_symmetric: clipping would occur")
    lam = quantize_local_ba64(x.reshape(-1), s_el)
    return (q.astype(np.int8).reshape(dims), scales, lam.reshape(dims))


def quantize_local_ba64(x, s):
    """R-CONVERT uniform quantization, quotient in binary64, vectorized BA64:
    eca.core.compose.quantize_local(x, s, "binary64"), which follows the
    vendored reference's order ((up(0.5 s) + up(u |x|)) + up(s eta))."""
    from eca.core import compose            # local import: compose is optional for the rounding functions
    return np.asarray(compose.quantize_local(np.asarray(x, dtype=np.float64), np.asarray(s, dtype=np.float64),
                                             "binary64"), dtype=np.float64)


# ---------------------------------------------------------- INT4 packing --
def pack_int4(q) -> np.ndarray:
    """Engine-memory layout for INT4 (not a wire format: eca.xf draft.2 has no
    4-bit etype, so INT4 crosses the boundary as i8). Two's-complement nibbles,
    element 2i in the low nibble of byte i, element 2i+1 in the high nibble;
    an odd count is padded with 0."""
    q = np.asarray(q).reshape(-1).astype(np.int64)
    if np.any((q < -8) | (q > 7)):
        raise ValueError("INT4 values must lie in [-8, 7]")
    if q.size % 2:
        q = np.concatenate([q, [0]])
    nib = (q & 0xF).astype(np.uint8)
    return (nib[0::2] | (nib[1::2] << 4)).astype(np.uint8)


def unpack_int4(packed, count: int) -> np.ndarray:
    p = np.asarray(packed, dtype=np.uint8)
    lo = (p & 0xF).astype(np.int8)
    hi = (p >> 4).astype(np.int8)
    out = np.empty(2 * p.size, dtype=np.int8)
    out[0::2] = lo
    out[1::2] = hi
    out = np.where(out >= 8, out - 16, out).astype(np.int8)
    return out[:count]


def describe_format(fmt) -> dict:
    """Plain-number summary of a format (for READMEs and advisory blocks)."""
    f = get(fmt)
    return {"name": f.name, "p": f.p, "emin": f.emin, "emax": f.emax, "u": f.u, "eta": f.eta,
            "max_finite": f.max_finite, "min_subnormal": f.min_subnormal, "has_inf": f.has_inf,
            "carrier": f.carrier}


def _self_check() -> None:
    """Constants the task and the engines rely on (fails at import if wrong)."""
    e4, e5 = FORMATS["e4m3"], FORMATS["e5m2"]
    assert (e4.max_finite, e4.min_subnormal, e4.eta, e4.emin, e4.emax) == (448.0, 2.0 ** -9, 2.0 ** -10, -6, 8)
    assert (e5.max_finite, e5.min_subnormal, e5.eta, e5.emin, e5.emax) == (57344.0, 2.0 ** -16, 2.0 ** -17, -14, 15)
    assert FORMATS["f16"].max_finite == 65504.0 and FORMATS["f16"].u == 2.0 ** -11
    assert FORMATS["bf16"].max_finite == (2 - 2.0 ** -7) * 2.0 ** 127
    assert FORMATS["f32"].max_finite == float(np.finfo(np.float32).max)
    assert math.isclose(e4.overflow_threshold, 464.0) and e5.overflow_threshold == 61440.0


_self_check()
