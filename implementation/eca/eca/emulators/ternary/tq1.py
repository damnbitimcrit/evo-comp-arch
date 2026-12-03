"""llama.cpp TQ1_0 block layout and the trit5-raw <-> TQ1_0 byte map, vectorized.

This is the ternary engine's *weight memory* format. It never crosses the
waist: on the wire a ternary value is eca.xf `trit5` (= wp1's trit5-raw, bytes
0..242, control codes 243..255 kept free), and TQ1_0 cannot carry it there,
because its byte map spreads the 243 data values over all of 0..255 (audit B2).

Written from `implementation/trit5/README.md` ("TQ1_0 byte mapping", "TQ1_0
block layout") at commit bdb7d9710bf26ec0deff5a8d09bd8de1d79f6a08, and tested
byte for byte against that directory's independent Python reference
`ref/trit5_ref.py` (tests/test_ternary.py). Nothing here is copied from
llama.cpp or from trit5's C code.

Byte map (README):
    tq1 = ceil(raw * 256 / 243) = (raw * 256 + 242) // 243      raw in 0..242
    raw = floor(tq1 * 243 / 256), valid only if it maps back to tq1
13 bytes are not an image (1, 20, 40, ..., 237); raw 243..255 (control codes)
have no TQ1_0 form.

Block (256 elements, 54 bytes; struct order qs, qh, d):
    qs[b], b = 0..31 : elements  b + 32*n,           n = 0..4   (digit n = 0 most significant)
    qs[b], b = 32..47: elements 160 + (b-32) + 16*n, n = 0..4
    qh[b], b = 0..3  : elements 240 + b + 4*n,       n = 0..3; fifth digit 0 (trit -1)
    d                : IEEE binary16 scale, little-endian
digit = trit + 1; raw = sum digit_n * 3^(4-n).

Every function is NumPy-vectorized over blocks and bytes: no per-element
Python loop (a test times one million trits). Errors carry the status names
of trit5's reference (TRIT5_ERR_TRIT, TRIT5_ERR_CONTROL,
TRIT5_ERR_TQ1_INVALID, TRIT5_ERR_TQ1_TAIL) and the position of the first bad
input in row-major order, as the reference reports it.
"""
from __future__ import annotations

import numpy as np

QK = 256                    # elements per block (llama.cpp QK_K)
QS_BYTES = 48
QH_BYTES = 4
BLOCK_BYTES = 54            # 48 + 4 + 2
# One block as llama.cpp's block_tq1_0 lays it out: qs[48], qh[4], ggml_half d.
# NumPy structured dtypes are packed (align=False): offsets 0, 48, 52.
BLOCK_DTYPE = np.dtype([("qs", "u1", (QS_BYTES,)), ("qh", "u1", (QH_BYTES,)), ("d", "<f2")])
assert BLOCK_DTYPE.itemsize == BLOCK_BYTES

_W5 = np.array([81, 27, 9, 3, 1], dtype=np.int32)
_W4 = np.array([81, 27, 9, 3], dtype=np.int32)          # fifth digit 0 in qh
_DIV = np.array([81, 27, 9, 3, 1], dtype=np.int32)


class TQ1Error(ValueError):
    """`status` is a trit5 status name; `index` the first bad position (an
    int for flat byte arrays, (block, byte) for blocks)."""

    def __init__(self, status: str, index=None):
        super().__init__(f"{status} at {index}")
        self.status = status
        self.index = index


def _first(mask: np.ndarray):
    """Row-major index of the first True (int for 1-D, tuple otherwise)."""
    flat = int(np.argmax(mask.reshape(-1)))
    if mask.ndim <= 1:
        return flat
    return tuple(int(i) for i in np.unravel_index(flat, mask.shape))


# ------------------------------------------------------------- byte map --
def raw_to_tq1_unchecked(raw: np.ndarray) -> np.ndarray:
    """ceil(raw * 256 / 243) for raw in 0..242 (int32 in, int32 out)."""
    return (raw * 256 + 242) // 243


def raw_to_tq1(raw) -> np.ndarray:
    """trit5-raw bytes -> TQ1_0 bytes (uint8). A control code 243..255 has
    no TQ1_0 form: TQ1Error('TRIT5_ERR_CONTROL', first index)."""
    a = np.asarray(raw).astype(np.int32)
    bad = (a < 0) | (a > 242)
    if np.any(bad):
        raise TQ1Error("TRIT5_ERR_CONTROL", _first(bad))
    return raw_to_tq1_unchecked(a).astype(np.uint8)


def _tq1_decode(q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(raw, valid) for TQ1_0 bytes q (int32): raw = floor(q * 243 / 256),
    valid where raw maps back to q (the 13 non-image bytes do not)."""
    raw = (q * 243) >> 8
    return raw, raw_to_tq1_unchecked(raw) == q


def tq1_to_raw(tq1) -> np.ndarray:
    """TQ1_0 bytes -> trit5-raw bytes (uint8). A byte that is not an image
    of any raw value: TQ1Error('TRIT5_ERR_TQ1_INVALID', first index). This is
    stricter than llama.cpp's decoder, which does not check (README)."""
    q = np.asarray(tq1).astype(np.int32)
    if np.any((q < 0) | (q > 255)):
        raise TQ1Error("TRIT5_ERR_TQ1_INVALID", _first((q < 0) | (q > 255)))
    raw, ok = _tq1_decode(q)
    if not np.all(ok):
        raise TQ1Error("TRIT5_ERR_TQ1_INVALID", _first(~ok))
    return raw.astype(np.uint8)


# ---------------------------------------------------------------- blocks --
def block_pack(trits) -> tuple[np.ndarray, np.ndarray]:
    """trits (B, 256) in {-1, 0, +1} -> (qs (B, 48), qh (B, 4)) uint8.
    A single block (shape (256,)) gives (48,), (4,)."""
    t = np.asarray(trits)
    single = t.ndim == 1
    t = t.reshape(-1, QK) if t.size else t.reshape(0, QK)
    if t.size and (t.min() < -1 or t.max() > 1):
        raise TQ1Error("TRIT5_ERR_TRIT", _first((t < -1) | (t > 1)))
    B = t.shape[0]
    d = t.astype(np.int32) + 1                                    # digits 0..2
    raw = np.empty((B, QS_BYTES + QH_BYTES), dtype=np.int32)
    # qs[0..31]: element b + 32n -> d[:, :160] viewed as [n, b]
    raw[:, 0:32] = np.einsum("bnk,n->bk", d[:, 0:160].reshape(B, 5, 32), _W5)
    # qs[32..47]: element 160 + b + 16n
    raw[:, 32:48] = np.einsum("bnk,n->bk", d[:, 160:240].reshape(B, 5, 16), _W5)
    # qh[0..3]: element 240 + b + 4n, n = 0..3, fifth digit 0
    raw[:, 48:52] = np.einsum("bnk,n->bk", d[:, 240:256].reshape(B, 4, 4), _W4)
    q = raw_to_tq1_unchecked(raw).astype(np.uint8)
    qs, qh = q[:, :QS_BYTES], q[:, QS_BYTES:]
    if single:
        return qs[0].copy(), qh[0].copy()
    return np.ascontiguousarray(qs), np.ascontiguousarray(qh)


def block_decode(qs, qh) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Non-raising decode of B blocks: (trits (B, 256) int8, invalid (B, 52),
    tail (B, 52)). `invalid`: the byte is not a TQ1_0 image. `tail`: a qh
    byte (columns 48..51) whose fifth digit is not 0. Trits of a bad byte are
    meaningless. Bytes are numbered qs[0..47], then qh[0..3]."""
    qs = np.asarray(qs, dtype=np.uint8).reshape(-1, QS_BYTES)
    qh = np.asarray(qh, dtype=np.uint8).reshape(-1, QH_BYTES)
    if qs.shape[0] != qh.shape[0]:
        raise ValueError("qs and qh hold different numbers of blocks")
    B = qs.shape[0]
    q = np.concatenate([qs, qh], axis=1).astype(np.int32)        # (B, 52)
    raw, ok = _tq1_decode(q)
    dig = (raw[:, :, None] // _DIV[None, None, :]) % 3            # (B, 52, 5) digits, most significant first
    tail = np.zeros_like(ok)
    tail[:, QS_BYTES:] = dig[:, QS_BYTES:, 4] != 0
    t = np.empty((B, QK), dtype=np.int8)
    t[:, 0:160] = dig[:, 0:32, :].transpose(0, 2, 1).reshape(B, 160)
    t[:, 160:240] = dig[:, 32:48, :].transpose(0, 2, 1).reshape(B, 80)
    t[:, 240:256] = dig[:, 48:52, :4].transpose(0, 2, 1).reshape(B, 16)
    t -= 1
    return t, ~ok, tail & ok


def block_errors(qs, qh) -> list:
    """Per block: None, or (status, byte index) of its first bad byte, with
    the reference's precedence (a byte is first checked for being an image,
    then, in qh, for its tail digit)."""
    _, inv, tail = block_decode(qs, qh)
    bad = inv | tail
    out: list = [None] * bad.shape[0]
    rows = np.nonzero(bad.any(axis=1))[0]
    if rows.size:
        first = np.argmax(bad[rows], axis=1)
        for r, j in zip(rows.tolist(), first.tolist()):
            out[r] = ("TRIT5_ERR_TQ1_INVALID" if inv[r, j] else "TRIT5_ERR_TQ1_TAIL", int(j))
    return out


def block_unpack(qs, qh) -> np.ndarray:
    """(qs (B, 48), qh (B, 4)) -> trits (B, 256) int8 (or (256,) for one
    block given as (48,), (4,)). Raises TQ1Error(status, (block, byte)) at
    the first bad byte in row-major order."""
    single = np.ndim(qs) == 1
    t, inv, tail = block_decode(qs, qh)
    bad = inv | tail
    if np.any(bad):
        b, j = _first(bad)
        raise TQ1Error("TRIT5_ERR_TQ1_INVALID" if inv[b, j] else "TRIT5_ERR_TQ1_TAIL",
                       j if single else (b, j))
    return t[0] if single else t


# ----------------------------------------------------- weight matrices --
def blocks_per_row(n: int) -> int:
    return -(-int(n) // QK)


def pack_matrix(q: np.ndarray, d: np.ndarray) -> np.ndarray:
    """Weight memory for an (m, n) trit matrix: one TQ1_0 block per
    (row, 256-column block), row-major by block; `d` (m, nb) holds each
    block's scale, which must be a binary16 number (checked: TQ1_0's d is
    fp16). A partial last block is completed with trit 0 (TQ1_0 itself has
    no partial blocks: llama.cpp asserts n % 256 == 0)."""
    q = np.asarray(q)
    m, n = q.shape
    nb = blocks_per_row(n)
    d = np.asarray(d, dtype=np.float64).reshape(m, nb)
    d16 = d.astype(np.float16)
    if not np.array_equal(d16.astype(np.float64), d, equal_nan=False) or not np.all(np.isfinite(d)):
        raise ValueError("block scales must be finite binary16 numbers")
    t = np.zeros((m, nb * QK), dtype=np.int8)
    t[:, :n] = q
    mem = np.empty(m * nb, dtype=BLOCK_DTYPE)
    qs, qh = block_pack(t.reshape(m * nb, QK))
    mem["qs"] = qs
    mem["qh"] = qh
    mem["d"] = d16.reshape(-1)
    return mem


def unpack_matrix(mem: np.ndarray, m: int, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Inverse of pack_matrix: (trits (m, nb, 256) int8 with zero padding
    lanes, scales (m, nb) float64). Refuses a memory whose bytes are not
    valid TQ1_0 or whose padding lanes are not 0 (a corrupted memory)."""
    nb = blocks_per_row(n)
    if mem.dtype != BLOCK_DTYPE or mem.shape != (m * nb,):
        raise ValueError("weight memory does not match the matrix shape")
    t = block_unpack(mem["qs"], mem["qh"]).reshape(m, nb, QK)
    pad = nb * QK - n
    if pad and np.any(t[:, -1, QK - pad:] != 0):
        raise TQ1Error("TRIT5_ERR_PADDING", None)
    return t, mem["d"].astype(np.float64).reshape(m, nb)
