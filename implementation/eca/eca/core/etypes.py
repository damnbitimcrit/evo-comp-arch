"""Element types of eca.xf 1.0.0-draft.2 (SPEC section 6.3), and how this
implementation stores each one in memory.

Only the thirteen draft.2 etypes may cross an engine boundary. Formats that an
engine uses internally but draft.2 cannot carry (FP8 E4M3/E5M2, INT4) are
converted at the boundary to an etype that holds them exactly (f16, i8). That
costs bytes; it is reported as friction in
architecture/proposals/2026-11-30-ref-impl-xf-etypes.md, never worked around
with a private code (no silent fork).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class EType:
    name: str
    code: int              # eca.xf etype code
    size: int              # bytes per element on the wire (0 for trit5: packed)
    storage: np.dtype      # in-memory storage dtype of Value.data
    is_float: bool
    u: float | None        # unit roundoff for round-to-nearest (None: exact)
    p: int | None          # significand bits incl. implicit bit (floats)
    emin: int | None       # minimum normal exponent (floats)
    emax: int | None


ETYPES: dict[str, EType] = {}


def _add(e: EType) -> None:
    ETYPES[e.name] = e


_add(EType("f64", 1, 8, np.dtype("<f8"), True, 2.0 ** -53, 53, -1022, 1023))
_add(EType("f32", 2, 4, np.dtype("<f4"), True, 2.0 ** -24, 24, -126, 127))
_add(EType("f16", 3, 2, np.dtype("<f2"), True, 2.0 ** -11, 11, -14, 15))
# bf16 is stored as its raw 16-bit pattern (numpy has no bfloat16 dtype).
_add(EType("bf16", 4, 2, np.dtype("<u2"), True, 2.0 ** -8, 8, -126, 127))
for _n, _c, _s, _dt in (("i8", 5, 1, "<i1"), ("i16", 6, 2, "<i2"), ("i32", 7, 4, "<i4"), ("i64", 8, 8, "<i8"),
                        ("u8", 9, 1, "<u1"), ("u16", 10, 2, "<u2"), ("u32", 11, 4, "<u4"), ("u64", 12, 8, "<u8")):
    _add(EType(_n, _c, _s, np.dtype(_dt), False, None, None, None, None))
# trit5 is stored unpacked, one int8 in {-1, 0, +1} per element; it is packed
# five per byte (first trit most significant) only on the wire.
_add(EType("trit5", 13, 0, np.dtype("i1"), False, None, None, None, None))

BY_CODE = {e.code: e for e in ETYPES.values()}
FLOAT_ETYPES = tuple(n for n, e in ETYPES.items() if e.is_float)
INT_ETYPES = tuple(n for n, e in ETYPES.items() if not e.is_float and n != "trit5")


def wire_nbytes(etype: str, count: int) -> int:
    """DATA length implied by the representation (eca.xf section 6.2)."""
    e = ETYPES[etype]
    if etype == "trit5":
        return (count + 4) // 5
    return e.size * count


def bf16_bits_to_f64(bits: np.ndarray) -> np.ndarray:
    b = np.asarray(bits, dtype=np.uint16).astype(np.uint32) << np.uint32(16)
    return b.view(np.float32).astype(np.float64)


def storage_to_f64(etype: str, data: np.ndarray) -> np.ndarray:
    """Denoted reals of the stored elements, before any AFFINE scale.

    Exact for every etype: binary16/32 and bfloat16 widen exactly to binary64,
    and |int| < 2**53 for every integer etype except i64/u64, whose
    conversion is exact only below 2**53 (checked)."""
    if etype == "bf16":
        return bf16_bits_to_f64(data)
    out = np.asarray(data).astype(np.float64)
    if etype in ("i64", "u64"):
        if np.any(np.abs(out) > 2.0 ** 53):
            raise OverflowError("i64/u64 element beyond 2**53 has no exact binary64 value")
    return out
