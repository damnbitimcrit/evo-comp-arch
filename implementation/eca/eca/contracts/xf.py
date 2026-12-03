"""eca.xf 1.0.0-draft.2: this implementation's own codec.

Written from `architecture/contracts/exchange-format/SPEC.md` (ws/formal @
636a286), read in full including Appendix A. The vendored reference codec
(`eca/vendor/formal_636a286/.../exchange-format/ref/xf.py`) is NOT imported
here; the tests use it as an oracle only.

Three layers
------------
1. **Diagnostic layer** (SPEC Appendix A, what the conformance vectors test):
   `decode_stream`, `encode_stream`, `decode_message`, and negotiation:
   `select`, `transcript_hash`, `check_select`, `check_select_echo`.
2. **Value layer**: `eca.core.value.Value` <-> one `VALUE` record:
   `value_to_msg`, `msg_to_value`, `encode_value`, `value_digest`,
   `checked_digest`, `drop_not_copy_safe` (Rule 5.3), `canonical_value`
   (what a reader would decode, without serializing DATA), `round_magnitudes`.
3. **Streams**: `StreamWriter` / `StreamReader` keep the section 7 state of
   one stream (a file, or one direction of a session) across many messages.

Decisions where the spec text leaves room (each recorded in
`notes/friction-xf.md`; none changes what a valid stream means):
- Error precedence between faults the text does not order (backward-sense
  kind check, `dist.moments` norm check, duplicate-vs-order in HELLO offers
  and SELECT choices) follows the reference codec's order.
- `StreamReader(kind)` takes the stream kind (file / session) and optionally
  the expected HELLO role as **local inputs** and rejects a HELLO whose role
  disagrees (`E_DOMAIN`). `decode_stream` keeps draft.2's behaviour of
  taking the kind from `HELLO.role`, which the vectors require.
- `StreamWriter` writes only `eca.xf` 1 draft.2 (SPEC 7.5: "A writer of this
  revision writes only draft.2"); readers read draft.1 and draft.2.

Retention for forwarding (Rule 5.2): every skipped child is kept. In a
`Value`, NOTE-type records (decoded text or a `Skipped` record of the NOTE
type) stay in `Value.notes`, `Repr.notes`, `Bound.notes`, `Prov.notes`, and
EVIDENCE-type records in `Bound.evidence`, in wire order. Everything else is
in `Value.extras` under these keys (all optional, tuples of `Skipped`):
`unknown` (VALUE level), `repr.unknown`, `affine.notes`, `affine.unknown`,
`bound.unknown`, `prov.unknown`, `inputs.notes`, `inputs.unknown`,
`verified.notes`, `verified.unknown`, `digest.notes`, `digest.unknown`, and
for values read through references `repr_ref.index` / `repr_ref.notes` /
`repr_ref.unknown` (same for `prov_ref`); `digest` is True when the record
carried a DIGEST. Extras are trusted to be what a decoder produced.

Integrity: `DIGEST` (SPEC 6.6) is an unkeyed SHA-256. It detects accidental
corruption (bit flips, truncation, a faulty relay). It does not detect
deliberate modification: whoever can rewrite a value can recompute its
digest. Nothing here authenticates (no `AUTH` key handling; SPEC X-O1).
`Value.digest()` is a cache that goes stale if DATA is changed in place, so
no encoder trusts it: a DIGEST record is always computed from the bytes
emitted, and a cached digest that disagrees is `E_DIGEST` (review X-XF-1)
[computed: tests/test_review_codec.py].

Prototype limits (labelled, not hidden):
- **Python speed.** Per-record overhead is interpreter time (tens of
  microseconds per small value); DATA, magnitudes and trit5 packing are
  vectorized with NumPy, so large tensors cost about one memory copy to
  encode and nothing to decode (zero-copy views).
- **Zero-copy views** decoded by `StreamReader` are read-only and usually not
  aligned to the element size (DATA offsets in a canonical stream are not
  aligned). NumPy handles both correctly; pass `copy=True` for writable,
  aligned arrays. A decoded array keeps its whole input chunk alive.
- **NumPy shapes.** A dimension of 2**63 or more (legal on the wire when
  another dimension is 0) cannot be a NumPy shape: the value layer reports
  `E_LIMIT` for it. The diagnostic layer has no such limit.
- **Magnitude rounding** (RU to f32/f16, e8 by ceil(log2)) uses NumPy casts,
  frexp and integer bit increments: exact operations on IEEE binary64 host
  arithmetic, no computed bounds (those belong to eca.core.ba64).
"""
from __future__ import annotations

import hashlib
import math
import re
import struct
from dataclasses import dataclass
from typing import Any, Iterable

import numpy as np

from eca.core.value import Affine, Bound, Prov, Repr, Value

__all__ = [
    "REVISION", "WRITE_VERSION", "READ_VERSIONS", "ERROR_CODES", "ERROR_NAMES",
    "XFError", "Skipped", "decode_stream", "encode_stream", "decode_message",
    "select", "transcript_hash", "check_select", "check_select_echo", "version_key",
    "value_to_msg", "msg_to_value", "encode_value", "value_digest", "checked_digest",
    "drop_not_copy_safe", "canonical_value", "round_magnitudes",
    "trit5_pack", "trit5_unpack", "is_ignorable", "is_copy_safe",
    "StreamWriter", "StreamReader",
]

REVISION = "1.0.0-draft.2"
XF_CONTRACT = "eca.xf"
WRITE_VERSION = {"major": 1, "label": "draft.2"}
READ_VERSIONS = frozenset({(1, "draft.1"), (1, "draft.2")})   # SPEC 7.5
LIMIT_RANK = 32
LIMIT_ELEMENTS = 2 ** 48
MAX_SAFE_INT = 2 ** 53 - 1

ERROR_CODES = {
    "E_TRUNCATED": 1, "E_NONCANONICAL_VARINT": 2, "E_VARINT_OVERFLOW": 3,
    "E_UNKNOWN_CRITICAL": 4, "E_VERSION": 5, "E_ORDER": 6, "E_DUPLICATE": 7,
    "E_MISSING": 8, "E_UNEXPECTED": 9, "E_LENGTH": 10, "E_SHAPE": 11,
    "E_DOMAIN": 12, "E_REF": 13, "E_DIGEST": 14, "E_UTF8": 15, "E_FIRST": 16,
    "E_NO_COMMON": 17, "E_DOWNGRADE": 18, "E_LIMIT": 19,
}
ERROR_NAMES = {n: c for c, n in ERROR_CODES.items()}


class XFError(Exception):
    """A decode, encode or negotiation failure. `code` is a SPEC 10.2 name."""

    def __init__(self, code: str, detail: str = "", offset: int | None = None):
        super().__init__(f"{code}: {detail}" + ("" if offset is None else f" @ {offset}"))
        self.code = code
        self.detail = detail
        self.offset = offset
        self.messages: list = []     # messages a StreamReader decoded before the failure

    @property
    def number(self) -> int | None:
        return ERROR_CODES.get(self.code)


# ------------------------------------------------------------------ registry --
# type number = id * 4 + flags; bit 0 = safe-to-ignore, bit 1 = copy-safe.
T_HELLO, T_SELECT, T_VALUE, T_DEFS, T_ERROR = 0x04, 0x08, 0x0C, 0x10, 0x14
T_OFFER, T_CHOICE, T_REPR, T_REPR_REF, T_BOUND = 0x18, 0x1C, 0x20, 0x24, 0x28
T_PROV, T_PROV_REF, T_DATA, T_DIGEST, T_NOTE = 0x2C, 0x30, 0x34, 0x38, 0x3F
T_AUTH, T_AFFINE, T_INPUTS, T_EVIDENCE, T_SEED, T_VERIFIED = 0x40, 0x44, 0x48, 0x4D, 0x51, 0x55

TYPE_NAMES = {
    T_HELLO: "HELLO", T_SELECT: "SELECT", T_VALUE: "VALUE", T_DEFS: "DEFS", T_ERROR: "ERROR",
    T_OFFER: "OFFER", T_CHOICE: "CHOICE", T_REPR: "REPR", T_REPR_REF: "REPR_REF",
    T_BOUND: "BOUND", T_PROV: "PROV", T_PROV_REF: "PROV_REF", T_DATA: "DATA",
    T_DIGEST: "DIGEST", T_NOTE: "NOTE", T_AUTH: "AUTH", T_AFFINE: "AFFINE",
    T_INPUTS: "INPUTS", T_EVIDENCE: "EVIDENCE", T_SEED: "SEED", T_VERIFIED: "VERIFIED",
}
TYPE_CODES = {n: t for t, n in TYPE_NAMES.items()}
TYPE_VERSIONS = {t: frozenset({1}) for t in TYPE_NAMES}   # version 1 only (SPEC 2)
TOP_LEVEL = frozenset({T_HELLO, T_SELECT, T_VALUE, T_DEFS, T_ERROR})
BLOB_TYPES = frozenset({T_DATA, T_NOTE, T_EVIDENCE, T_SEED})


def is_ignorable(t: int) -> bool:
    return t & 1 == 1


def is_copy_safe(t: int) -> bool:
    """Copy-safe (bit 1) is meaningful only for safe-to-ignore types (bit 0)."""
    return t & 3 == 3


@dataclass(frozen=True)
class _Kids:
    allowed: frozenset
    repeatable: frozenset
    required: tuple            # groups, in registry.json order


def _kids_spec(allowed=(), repeatable=(), required=()) -> _Kids:
    # NOTE is allowed and repeatable everywhere (SPEC 3 rule 2, 6.1).
    return _Kids(frozenset(allowed) | {T_NOTE}, frozenset(repeatable) | {T_NOTE},
                 tuple(frozenset(g) for g in required))


CHILDREN = {
    T_HELLO: _kids_spec({T_OFFER}, {T_OFFER}, [{T_OFFER}]),
    T_SELECT: _kids_spec({T_CHOICE, T_AUTH}, {T_CHOICE}, [{T_CHOICE}]),
    T_VALUE: _kids_spec({T_REPR, T_REPR_REF, T_BOUND, T_PROV, T_PROV_REF, T_DATA, T_DIGEST}, (),
                        [{T_REPR, T_REPR_REF}, {T_BOUND}, {T_PROV, T_PROV_REF}, {T_DATA}]),
    T_DEFS: _kids_spec({T_REPR, T_PROV}, {T_REPR, T_PROV}),
    T_ERROR: _kids_spec(), T_OFFER: _kids_spec(), T_CHOICE: _kids_spec(),
    T_REPR: _kids_spec({T_AFFINE}),
    T_REPR_REF: _kids_spec(),
    T_BOUND: _kids_spec({T_EVIDENCE}, {T_EVIDENCE}),
    T_PROV: _kids_spec({T_INPUTS, T_SEED, T_VERIFIED}),
    T_PROV_REF: _kids_spec(), T_DIGEST: _kids_spec(), T_AUTH: _kids_spec(),
    T_AFFINE: _kids_spec(), T_INPUTS: _kids_spec(), T_VERIFIED: _kids_spec(),
}

# ------------------------------------------------------------- code tables --
ETYPE_NAMES = {1: "f64", 2: "f32", 3: "f16", 4: "bf16", 5: "i8", 6: "i16", 7: "i32", 8: "i64",
               9: "u8", 10: "u16", 11: "u32", 12: "u64", 13: "trit5"}
ETYPE_CODES = {n: c for c, n in ETYPE_NAMES.items()}
FLOAT_ETYPES = frozenset({"f64", "f32", "f16", "bf16"})
# wire (= storage) dtype of each fixed-size etype; bf16 travels as its bit pattern
WIRE_DTYPE = {n: np.dtype(s) for n, s in (
    ("f64", "<f8"), ("f32", "<f4"), ("f16", "<f2"), ("bf16", "<u2"),
    ("i8", "<i1"), ("i16", "<i2"), ("i32", "<i4"), ("i64", "<i8"),
    ("u8", "<u1"), ("u16", "<u2"), ("u32", "<u4"), ("u64", "<u8"))}
TRIT5_STORAGE = np.dtype("i1")
MTYPE_NAMES = {1: "f64", 2: "f32", 3: "f16", 4: "e8"}
MTYPE_CODES = {n: c for c, n in MTYPE_NAMES.items()}
_MTYPE_SIZE = {1: 8, 2: 4, 3: 2, 4: 1}
STYPE_NAMES = {1: "f64", 2: "f32", 3: "f16"}
STYPE_CODES = {n: c for c, n in STYPE_NAMES.items()}
_FDT = {1: np.dtype("<f8"), 2: np.dtype("<f4"), 3: np.dtype("<f2")}
_UDT = {2: np.dtype("<u4"), 3: np.dtype("<u2")}
KINDS = ("exact", "abs", "rel", "prob.abs", "prob.rel", "dist.moments", "unknown")
SENSES = ("forward", "backward")
DERIVATIONS = ("claimed", "modelled", "measured", "certified")
NORMS = ("max", "l1", "l2")
GRANS = ("tensor", "element", "block")
SCOPES = ("joint", "each")
FAMILIES = ("any", "gaussian")
CORRS = ("any", "independent")
ROLES = ("initiator", "responder", "file")
ORIGINS = ("program-input", "engine-output", "verifier-output", "fallback-output", "conversion")
VERDICTS = ("pass", "fail")
_NO_MAGS = ("exact", "unknown")
_PROB = ("prob.abs", "prob.rel")

_HEX32 = re.compile(r"[0-9a-f]{32}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_LABEL = re.compile(r"draft\.([1-9][0-9]{0,9})")


# ---------------------------------------------------------------- Skipped --
@dataclass(frozen=True)
class Skipped:
    """A record a reader skipped (unknown, other version, not allowed in its
    parent, or a malformed known safe-to-ignore record), kept byte for byte so
    that a relay can forward it (Rule 5.2)."""
    t: int
    v: int
    body: bytes

    @property
    def copy_safe(self) -> bool:
        return is_copy_safe(self.t)

    def diag(self) -> dict:
        return {"t": _I(self.t), "v": _I(self.v), "body": self.body.hex()}

    def encode(self) -> bytes:
        return _rec(self.t, self.body, self.v)

    @staticmethod
    def from_diag(d: dict) -> "Skipped":
        return Skipped(int(d["t"]), int(d["v"]), bytes.fromhex(d["body"]))


def _I(n: int):
    """Diagnostic form of an integer: decimal string above 2**53 - 1 (SPEC 10.1)."""
    return n if n <= MAX_SAFE_INT else str(n)


# --------------------------------------------------------------- uvarints --
_UV_SMALL = tuple(bytes([i]) for i in range(128))


def _uv(n: int) -> bytes:
    """Minimal unsigned LEB128 (SPEC 1)."""
    if 0 <= n < 128:
        return _UV_SMALL[n]
    if n < 0 or n >> 64:
        raise XFError("E_VARINT_OVERFLOW", f"uvarint {n} outside [0, 2**64)")
    out = bytearray()
    while n > 0x7F:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


def _rd_uv(buf, pos: int, end: int) -> tuple[int, int]:
    if pos >= end:
        raise XFError("E_TRUNCATED", "inside a uvarint", pos)
    b = buf[pos]
    if b < 0x80:
        return b, pos + 1
    start = pos
    val = b & 0x7F
    shift = 7
    pos += 1
    while True:
        if pos >= end:
            raise XFError("E_TRUNCATED", "inside a uvarint", start)
        b = buf[pos]
        pos += 1
        if shift == 63 and b > 1:       # tenth byte: only 0x00 or 0x01 fit in 64 bits
            raise XFError("E_VARINT_OVERFLOW", "uvarint above 2**64 - 1 or longer than 10 bytes", start)
        val |= (b & 0x7F) << shift
        if b < 0x80:
            if b == 0:
                raise XFError("E_NONCANONICAL_VARINT", "trailing zero group", start)
            return val, pos
        shift += 7


def _rec(t: int, body, v: int = 1) -> bytes:
    return b"".join((_uv(t), _uv(v), _uv(len(body)), body))


def _utf8(s: str) -> bytes:
    if not isinstance(s, str):
        raise XFError("E_UTF8", f"expected a string, got {type(s).__name__}")
    try:
        return s.encode("utf-8")
    except UnicodeEncodeError:
        raise XFError("E_UTF8", "string is not encodable as UTF-8 (lone surrogate)") from None


def _enc_str(s: str) -> bytes:
    b = _utf8(s)
    return _uv(len(b)) + b


def _code(val: int, table, what: str, off) -> str:
    if val >= len(table):
        raise XFError("E_DOMAIN", f"{what} code {val}", off)
    return table[val]


def _first(p):
    return p[0]


# -------------------------------------------------------------- magnitudes --
def _mag_encode(x: np.ndarray, mt: int) -> bytes:
    """Encode magnitudes in mtype `mt`, rounding toward +inf (SPEC 6.4,
    uncertainty Rule 7.2): RU(m), the least value of the format >= m."""
    x = np.asarray(x, dtype=np.float64).reshape(-1)
    if x.size and (np.isnan(x).any() or np.signbit(x).any()):
        raise XFError("E_DOMAIN", "magnitude is NaN, negative or -0")
    if mt == 1:
        return x.astype("<f8").tobytes()
    if mt in (2, 3):
        with np.errstate(over="ignore"):
            y = x.astype(_FDT[mt])          # round to nearest (IEEE cast); overflow gives +inf
        low = y.astype(np.float64) < x
        if low.any():                        # RN fell below x: the next value up is RU(x)
            bits = y.view(_UDT[mt]).copy()
            bits[low] += 1
            y = bits.view(_FDT[mt])
        return y.tobytes()
    if mt == 4:
        m, e = np.frexp(x)                   # x = m * 2**e, 0.5 <= m < 1 (exact, also for subnormals)
        k = np.where(m == 0.5, e - 1, e).astype(np.int64) + 127   # ceil(log2 x) + 127
        code = np.clip(k, 1, 255)            # <= 2**-126 -> 1; > 2**127 -> 255
        code[x == 0] = 0
        code[np.isinf(x)] = 255
        return code.astype(np.uint8).tobytes()
    raise XFError("E_DOMAIN", f"mtype code {mt}")


def _mag_decode(raw, mt: int, off) -> np.ndarray:
    if mt == 4:
        k = np.frombuffer(raw, dtype=np.uint8).astype(np.int64)
        out = np.ldexp(1.0, k - 127)
        out[k == 0] = 0.0
        out[k == 255] = np.inf
        return out
    out = np.frombuffer(raw, dtype=_FDT[mt]).astype(np.float64)
    if out.size and (np.isnan(out).any() or np.signbit(out).any()):
        raise XFError("E_DOMAIN", "magnitude is NaN, negative or -0", off)
    return out


def round_magnitudes(m, mtype: str) -> np.ndarray:
    """The magnitudes a reader decodes after `m` is encoded in `mtype` (RU)."""
    mt = MTYPE_CODES[mtype]
    return _mag_decode(_mag_encode(np.asarray(m, dtype=np.float64), mt), mt, None)


def _mag_list(x) -> np.ndarray:
    if isinstance(x, np.ndarray):
        return x.astype(np.float64, copy=False).reshape(-1)
    return np.array([math.inf if m == "inf" else float(m) for m in x], dtype=np.float64)


# ------------------------------------------------------------------- trit5 --
# _TRITS[b] = the five trits of byte b, first (most significant digit) first.
_TRITS = np.array([[(b // 3 ** (4 - k)) % 3 - 1 for k in range(5)] for b in range(243)], dtype=np.int8)
_TRIT_W = np.array([81, 27, 9, 3, 1], dtype=np.uint16)


def trit5_pack(t) -> bytes:
    """Pack trits {-1, 0, +1} (row-major) five per byte, first trit most
    significant, padding digit 1 (t = 0) (SPEC 6.3). Vectorized."""
    a = np.asarray(t).reshape(-1)
    if a.size and (a.min() < -1 or a.max() > 1):
        raise XFError("E_DOMAIN", "trit5 element not in {-1, 0, +1}")
    n = a.size
    nb = (n + 4) // 5
    d = np.ones(nb * 5, dtype=np.uint16)
    d[:n] = a.astype(np.int16) + 1
    return (d.reshape(nb, 5) @ _TRIT_W).astype(np.uint8).tobytes()


def _trit5_check(raw, n: int, off) -> np.ndarray:
    b = np.frombuffer(raw, dtype=np.uint8)
    if b.size == 0:
        return b
    if int(b.max()) >= 243:
        raise XFError("E_DOMAIN", "trit5 byte 243-255 (a control code, not data)", off)
    r = n % 5
    if r and (_TRITS[b[-1]][r:] != 0).any():
        raise XFError("E_DOMAIN", "trit5 padding digits are not 1 (t = 0)", off)
    return b


def trit5_unpack(raw, n: int) -> np.ndarray:
    """Inverse of trit5_pack: int8 trits, length n. E_DOMAIN for bytes
    243-255 and for padding other than t = 0. Vectorized (table lookup)."""
    if len(raw) != (n + 4) // 5:
        raise XFError("E_LENGTH", "trit5 data length")
    b = _trit5_check(raw, n, None)
    return _TRITS[b].reshape(-1)[:n]


# ------------------------------------------------------------ versions --
def _label_number(label: str, off=None) -> int | None:
    """'' (adopted) -> None; 'draft.N' (1 <= N <= 2**32 - 1, no leading zero) -> N."""
    if label == "":
        return None
    m = _LABEL.fullmatch(label) if isinstance(label, str) else None
    if m is not None:
        n = int(m.group(1))
        if n <= 2 ** 32 - 1:
            return n
    raise XFError("E_DOMAIN", f"version label {label!r}", off)


def version_key(v: dict) -> tuple:
    """Total order on versions (SPEC 8.1): by major; within a major every draft
    precedes the adopted version; drafts by number."""
    return _vkey(int(v["major"]), v["label"])


def _vkey(major: int, label: str, off=None) -> tuple:
    n = _label_number(label, off)
    return (major, 1, 0) if n is None else (major, 0, n)


def _check_names(names: list, what: str, off) -> None:
    """Contract names strictly increasing, compared bytewise. Like the
    reference codec: any repeat is E_DUPLICATE, else disorder is E_ORDER."""
    keys = [n.encode("utf-8") for n in names]
    if len(set(keys)) != len(keys):
        raise XFError("E_DUPLICATE", f"{what}: repeated contract", off)
    if any(a >= b for a, b in zip(keys, keys[1:])):
        raise XFError("E_ORDER", f"{what}: contracts not in increasing order", off)


# ================================================================ decoder ==
class _Ctx:
    """Definitions of one stream (SPEC 6.7): one counter for REPRs, one for PROVs."""
    __slots__ = ("reprs", "provs")

    def __init__(self):
        self.reprs: list[dict] = []
        self.provs: list[dict] = []


def _view(b) -> memoryview:
    mv = b if isinstance(b, memoryview) else memoryview(b)
    if mv.format != "B" or mv.ndim != 1:
        mv = mv.cast("B")
    return mv


class _Dec:
    __slots__ = ("buf", "ctx")

    def __init__(self, buf, ctx: _Ctx):
        self.buf = buf
        self.ctx = ctx

    def header(self, pos: int, end: int):
        buf = self.buf
        start = pos
        t, pos = _rd_uv(buf, pos, end)
        v, pos = _rd_uv(buf, pos, end)
        n, pos = _rd_uv(buf, pos, end)
        if n > end - pos:
            raise XFError("E_TRUNCATED", "record body runs past its enclosing body or the stream", start)
        return t, v, pos, pos + n, start

    def take(self, pos: int, end: int, n: int, what: str):
        if n > end - pos:
            raise XFError("E_TRUNCATED", what, pos)
        return self.buf[pos:pos + n], pos + n

    def text(self, pos: int, end: int, what: str):
        n, pos = _rd_uv(self.buf, pos, end)
        raw, p2 = self.take(pos, end, n, what)
        try:
            return str(raw, "utf-8"), p2
        except UnicodeDecodeError:
            raise XFError("E_UTF8", what, pos) from None

    @staticmethod
    def need(count: int, size: int, pos: int, end: int, what: str) -> None:
        """SPEC 4 rule 2: right after a count, count x (smallest element size)
        must fit in the remaining body, before any element is read."""
        if count * size > end - pos:
            raise XFError("E_TRUNCATED", f"{what}: count {count} exceeds the remaining bytes", pos)

    def children(self, pos: int, end: int, parent: int) -> list:
        """SPEC 3: child sequence, rules 1-5 per child in order, rule 8 for
        malformed known safe-to-ignore records, rule 6 after the sequence.
        Returns [(type, parsed?, object)] in wire order."""
        spec = CHILDREN[parent]
        buf = self.buf
        out = []
        last = -1
        while pos < end:
            start = pos
            t, pos = _rd_uv(buf, pos, end)
            v, pos = _rd_uv(buf, pos, end)
            n, pos = _rd_uv(buf, pos, end)
            if n > end - pos:
                raise XFError("E_TRUNCATED", "child record runs past its parent", start)
            bs, be = pos, pos + n
            pos = be
            if t < last:                                                  # rule 1
                raise XFError("E_ORDER", f"child type {t} after {last}", start)
            known = t in TYPE_VERSIONS
            allowed = known and t in spec.allowed
            if t == last and allowed and t not in spec.repeatable:        # rule 2
                raise XFError("E_DUPLICATE", f"{TYPE_NAMES[t]} repeated", start)
            last = t
            if not allowed or v not in TYPE_VERSIONS[t]:                  # rules 3, 4, 5
                if t & 1:
                    out.append((t, False, Skipped(t, v, bytes(buf[bs:be]))))
                    continue
                if not known:
                    raise XFError("E_UNKNOWN_CRITICAL", f"type {t}", start)
                if not allowed:
                    raise XFError("E_UNEXPECTED", f"{TYPE_NAMES[t]} in {TYPE_NAMES[parent]}", start)
                raise XFError("E_VERSION", f"{TYPE_NAMES[t]} version {v}", start)
            if t & 1:                                                     # rule 8
                try:
                    obj = _PARSE[t](self, bs, be)
                except XFError:
                    out.append((t, False, Skipped(t, v, bytes(buf[bs:be]))))
                    continue
            else:
                obj = _PARSE[t](self, bs, be)
            out.append((t, True, obj))
        for group in spec.required:                                       # rule 6
            c = sum(1 for tt, k, _ in out if k and tt in group)
            names = "/".join(TYPE_NAMES[g] for g in sorted(group))
            if c == 0:
                raise XFError("E_MISSING", names, end)
            if c > 1 and not group <= spec.repeatable:
                raise XFError("E_DUPLICATE", names, end)
        return out

    def gran(self, pos: int, end: int, off):
        g, pos = _rd_uv(self.buf, pos, end)
        name = _code(g, GRANS, "granularity", off)
        block = None
        if name == "block":
            br, pos = _rd_uv(self.buf, pos, end)
            self.need(br, 1, pos, end, "block dims")
            if br > LIMIT_RANK:
                raise XFError("E_LIMIT", f"block rank {br}", off)
            block = []
            for _ in range(br):
                b, pos = _rd_uv(self.buf, pos, end)
                if b == 0:
                    raise XFError("E_DOMAIN", "block dimension 0", off)
                block.append(b)
        return name, block, pos


def _attach(node: dict, ch: list, bound: bool = False) -> dict:
    """Appendix A: NOTE-type children in `notes` (text, or the skipped record
    at its wire position), EVIDENCE-type ones in BOUND's `evidence`, every
    other skipped child in `unknown`; keys only when non-empty."""
    notes = [o for t, _, o in ch if t == T_NOTE]
    if bound:
        ev = [o for t, _, o in ch if t == T_EVIDENCE]
        if ev:
            node["evidence"] = ev
        unk = [o for t, k, o in ch if not k and t != T_NOTE and t != T_EVIDENCE]
    else:
        unk = [o for t, k, o in ch if not k and t != T_NOTE]
    if notes:
        node["notes"] = notes
    if unk:
        node["unknown"] = unk
    return node


def _known(ch: list, t: int):
    for tt, k, o in ch:
        if k and tt == t:
            return o
    return None


def _p_utf8(d: _Dec, bs, be):
    try:
        return str(d.buf[bs:be], "utf-8")
    except UnicodeDecodeError:
        raise XFError("E_UTF8", "UTF-8 blob", bs) from None


def _p_seed(d: _Dec, bs, be):
    return bytes(d.buf[bs:be]).hex()


def _p_data(d: _Dec, bs, be):
    return d.buf[bs:be]


def _p_hello(d: _Dec, bs, be):
    r, pos = _rd_uv(d.buf, bs, be)
    role = _code(r, ROLES, "role", bs)
    nonce, pos = d.take(pos, be, 16, "nonce")
    ch = d.children(pos, be, T_HELLO)
    offers = [o for t, k, o in ch if k and t == T_OFFER]
    _check_names([o["contract"] for o in offers], "HELLO offers", bs)
    return _attach({"t": "HELLO", "role": role, "nonce": bytes(nonce).hex(), "offers": offers}, ch)


def _p_offer(d: _Dec, bs, be):
    contract, pos = d.text(bs, be, "contract")
    mn, pos = _rd_uv(d.buf, pos, be)
    n, pos = _rd_uv(d.buf, pos, be)
    if n == 0:
        raise XFError("E_DOMAIN", "OFFER with an empty version list", bs)
    d.need(n, 2, pos, be, "OFFER versions")
    vers, keys = [], []
    for _ in range(n):
        major, pos = _rd_uv(d.buf, pos, be)
        label, pos = d.text(pos, be, "label")
        keys.append(_vkey(major, label, bs))
        vers.append({"major": major, "label": label})
    for a, b in zip(keys, keys[1:]):
        if not a < b:
            raise XFError("E_DUPLICATE" if a == b else "E_ORDER", "OFFER versions", bs)
    ch = d.children(pos, be, T_OFFER)
    return _attach({"contract": contract, "min": mn, "versions": vers}, ch)


def _p_select(d: _Dec, bs, be):
    tr, pos = d.take(bs, be, 32, "transcript")
    ch = d.children(pos, be, T_SELECT)
    choices = [o for t, k, o in ch if k and t == T_CHOICE]
    _check_names([c["contract"] for c in choices], "SELECT choices", bs)
    node = {"t": "SELECT", "transcript": bytes(tr).hex(), "choices": choices}
    auth = _known(ch, T_AUTH)
    if auth is not None:
        node["auth"] = auth
    return _attach(node, ch)


def _p_choice(d: _Dec, bs, be):
    contract, pos = d.text(bs, be, "contract")
    major, pos = _rd_uv(d.buf, pos, be)
    label, pos = d.text(pos, be, "label")
    _label_number(label, bs)
    ch = d.children(pos, be, T_CHOICE)
    return _attach({"contract": contract, "major": major, "label": label}, ch)


def _p_auth(d: _Dec, bs, be):
    alg, pos = _rd_uv(d.buf, bs, be)
    if alg != 1:
        raise XFError("E_DOMAIN", f"AUTH alg {alg}", bs)
    tag, pos = d.take(pos, be, 32, "AUTH tag")
    ch = d.children(pos, be, T_AUTH)
    return _attach({"alg": "hmac-sha256", "tag": bytes(tag).hex()}, ch)


def _p_error(d: _Dec, bs, be):
    code, pos = _rd_uv(d.buf, bs, be)        # unknown codes accepted (SPEC 1, 7)
    detail, pos = d.text(pos, be, "ERROR detail")
    ch = d.children(pos, be, T_ERROR)
    return _attach({"t": "ERROR", "code": code, "detail": detail}, ch)


def _p_defs(d: _Dec, bs, be):
    ch = d.children(bs, be, T_DEFS)
    defs = []
    for t, k, o in ch:
        if not k or t == T_NOTE:
            continue
        (d.ctx.reprs if t == T_REPR else d.ctx.provs).append(o)
        defs.append(o)
    return _attach({"t": "DEFS", "defs": defs}, ch)


def _granules(gran: str, dims, block) -> int:
    if gran == "tensor":
        return 1
    if gran == "element":
        return math.prod(int(x) for x in dims)
    c = 1
    for n, b in zip(dims, block):
        c *= -(-int(n) // int(b))
    return c


def _p_repr(d: _Dec, bs, be):
    et, pos = _rd_uv(d.buf, bs, be)
    if et not in ETYPE_NAMES:
        raise XFError("E_DOMAIN", f"etype {et}", bs)
    rank, pos = _rd_uv(d.buf, pos, be)
    d.need(rank, 1, pos, be, "dims")
    if rank > LIMIT_RANK:
        raise XFError("E_LIMIT", f"rank {rank}", bs)
    dims = []
    for _ in range(rank):
        x, pos = _rd_uv(d.buf, pos, be)
        dims.append(x)
    if math.prod(dims) > LIMIT_ELEMENTS:
        raise XFError("E_LIMIT", "more than 2**48 elements", bs)
    fixed = bytes(d.buf[bs:pos])
    ch = d.children(pos, be, T_REPR)
    name = ETYPE_NAMES[et]
    node = {"t": "REPR", "etype": name, "dims": dims}
    aff = _known(ch, T_AFFINE)
    if aff is not None:                      # SPEC 6.3 cross-field order
        if name in FLOAT_ETYPES:
            raise XFError("E_DOMAIN", "AFFINE on a float etype", bs)
        if aff["gran"] == "block" and len(aff["block"]) != rank:
            raise XFError("E_SHAPE", "AFFINE block rank != tensor rank", bs)
        if len(aff["scales"]) != _granules(aff["gran"], dims, aff.get("block")):
            raise XFError("E_SHAPE", "AFFINE scale count != granules", bs)
        node["affine"] = aff
    # SPEC 6.6: canonical REPR with every safe-to-ignore descendant removed.
    # The fixed parts on the wire are canonical (minimal uvarints are enforced).
    node["_canon"] = _rec(T_REPR, fixed + (aff["_canon"] if aff is not None else b""))
    return _attach(node, ch)


def _p_affine(d: _Dec, bs, be):
    st, pos = _rd_uv(d.buf, bs, be)
    if st not in STYPE_NAMES:
        raise XFError("E_DOMAIN", f"stype {st}", bs)
    gran, block, pos = d.gran(pos, be, bs)
    if gran == "element":
        raise XFError("E_DOMAIN", "AFFINE with element granularity", bs)
    cnt, pos = _rd_uv(d.buf, pos, be)
    size = _FDT[st].itemsize
    d.need(cnt, size, pos, be, "scales")
    raw, pos = d.take(pos, be, cnt * size, "scales")
    scales = np.frombuffer(raw, dtype=_FDT[st]).astype(np.float64)
    if scales.size and not np.isfinite(scales).all():
        raise XFError("E_DOMAIN", "AFFINE scale not finite", bs)
    canon = _rec(T_AFFINE, bytes(d.buf[bs:pos]))
    ch = d.children(pos, be, T_AFFINE)
    node = {"stype": STYPE_NAMES[st], "gran": gran, "scales": scales}
    if block is not None:
        node["block"] = block
    node["_canon"] = canon
    return _attach(node, ch)


def _p_ref(t):
    def parse(d: _Dec, bs, be):
        idx, pos = _rd_uv(d.buf, bs, be)
        ch = d.children(pos, be, t)
        return _attach({"index": idx}, ch)
    return parse


def _p_bound(d: _Dec, bs, be):
    buf = d.buf
    k, pos = _rd_uv(buf, bs, be)
    kind = _code(k, KINDS, "bound kind", bs)
    s, pos = _rd_uv(buf, pos, be)
    sense = _code(s, SENSES, "sense", bs)
    dv, pos = _rd_uv(buf, pos, be)
    node = {"kind": kind, "sense": sense, "derivation": _code(dv, DERIVATIONS, "derivation", bs)}
    if kind not in _NO_MAGS:
        nm, pos = _rd_uv(buf, pos, be)
        node["norm"] = _code(nm, NORMS, "norm", bs)
        gran, block, pos = d.gran(pos, be, bs)
        node["gran"] = gran
        if block is not None:
            node["block"] = block
        mt, pos = _rd_uv(buf, pos, be)
        if mt not in MTYPE_NAMES:
            raise XFError("E_DOMAIN", f"mtype {mt}", bs)
        node["mtype"] = MTYPE_NAMES[mt]
        size = _MTYPE_SIZE[mt]
        cnt, pos = _rd_uv(buf, pos, be)
        moments = kind == "dist.moments"
        d.need(cnt, size * (2 if moments else 1), pos, be, "magnitudes")
        raw, pos = d.take(pos, be, cnt * size, "magnitudes")
        mags = _mag_decode(raw, mt, bs)
        if kind in _PROB:
            raw, pos = d.take(pos, be, 8, "delta")
            delta = struct.unpack("<d", raw)[0]
            if not (0.0 <= delta <= 1.0) or math.copysign(1.0, delta) < 0:
                raise XFError("E_DOMAIN", f"delta {delta}", bs)
            sc, pos = _rd_uv(buf, pos, be)
            node["eps"] = mags
            node["delta"] = delta
            node["scope"] = _code(sc, SCOPES, "scope", bs)
        elif moments:
            if node["norm"] != "max":
                raise XFError("E_DOMAIN", "dist.moments needs norm max", bs)
            fa, pos = _rd_uv(buf, pos, be)
            node["family"] = _code(fa, FAMILIES, "family", bs)
            co, pos = _rd_uv(buf, pos, be)
            node["corr"] = _code(co, CORRS, "corr", bs)
            raw, pos = d.take(pos, be, cnt * size, "sigmas")
            node["mu"] = mags
            node["sigma"] = _mag_decode(raw, mt, bs)
        else:
            node["eps"] = mags
    if sense == "backward" and kind not in ("abs", "prob.abs"):
        raise XFError("E_DOMAIN", "backward sense needs kind abs or prob.abs", bs)
    ch = d.children(pos, be, T_BOUND)
    return _attach(node, ch, bound=True)


def _p_prov(d: _Dec, bs, be):
    o, pos = _rd_uv(d.buf, bs, be)
    origin = _code(o, ORIGINS, "origin", bs)
    producer, pos = d.take(pos, be, 16, "producer")
    op, pos = d.text(pos, be, "op")
    ch = d.children(pos, be, T_PROV)
    node = {"t": "PROV", "origin": origin, "producer": bytes(producer).hex(), "op": op}
    inp = _known(ch, T_INPUTS)
    if inp is not None:
        node["inputs"] = inp
    seed = _known(ch, T_SEED)
    if seed is not None:
        node["seed"] = seed
    ver = _known(ch, T_VERIFIED)
    if ver is not None:
        node["verified"] = ver
    return _attach(node, ch)


def _p_inputs(d: _Dec, bs, be):
    n, pos = _rd_uv(d.buf, bs, be)
    d.need(n, 32, pos, be, "input digests")
    raw, pos = d.take(pos, be, 32 * n, "input digests")
    raw = bytes(raw)
    ds = [raw[i:i + 32].hex() for i in range(0, 32 * n, 32)]
    ch = d.children(pos, be, T_INPUTS)
    return _attach({"digests": ds}, ch)


def _p_verified(d: _Dec, bs, be):
    vid, pos = d.take(bs, be, 16, "verifier id")
    vd, pos = _rd_uv(d.buf, pos, be)
    verdict = _code(vd, VERDICTS, "verdict", bs)
    ch = d.children(pos, be, T_VERIFIED)
    return _attach({"verifier": bytes(vid).hex(), "verdict": verdict}, ch)


def _p_digest(d: _Dec, bs, be):
    alg, pos = _rd_uv(d.buf, bs, be)
    if alg != 1:
        raise XFError("E_DOMAIN", f"DIGEST alg {alg}", bs)
    dg, pos = d.take(pos, be, 32, "digest")
    ch = d.children(pos, be, T_DIGEST)
    return _attach({"alg": "sha256", "hex": bytes(dg).hex()}, ch)


def _data_len(etype: str, dims) -> int:
    n = math.prod(int(x) for x in dims)
    return (n + 4) // 5 if etype == "trit5" else n * WIRE_DTYPE[etype].itemsize


def _check_bound_shape(bn: dict, dims, op: str, off) -> None:
    """SPEC 4 rule 3 item 4: backward first (op, granularity, count = 2);
    forward: block rank, then count against granules."""
    if bn["kind"] in _NO_MAGS:
        return
    mags = bn["mu"] if bn["kind"] == "dist.moments" else bn["eps"]
    if bn["sense"] == "backward":
        if op != "linalg.solve" or bn["gran"] != "tensor":
            raise XFError("E_DOMAIN", "backward sense only on a linalg.solve output, tensor granularity", off)
        if len(mags) != 2:
            raise XFError("E_SHAPE", "backward bound needs [eps_A, eps_b]", off)
        return
    block = bn.get("block")
    if bn["gran"] == "block" and len(block) != len(dims):
        raise XFError("E_SHAPE", "bound block rank != tensor rank", off)
    if len(mags) != _granules(bn["gran"], dims, block):
        raise XFError("E_SHAPE", "bound magnitude count != granules", off)


def _digest_hex(canon: bytes, data) -> str:
    """SPEC 6.6: SHA-256(canonical REPR record || complete DATA record)."""
    h = hashlib.sha256(canon)
    h.update(_uv(T_DATA) + _uv(1) + _uv(len(data)))
    h.update(data)
    return h.hexdigest()


def _p_value(d: _Dec, bs, be):
    ch = d.children(bs, be, T_VALUE)
    got = {t: o for t, k, o in ch if k and t != T_NOTE}
    ctx = d.ctx
    node = {"t": "VALUE"}
    if T_REPR_REF in got:                                    # 1. references
        ref = got[T_REPR_REF]
        if ref["index"] >= len(ctx.reprs):
            raise XFError("E_REF", f"REPR_REF {ref['index']} not defined", bs)
        rn = ctx.reprs[ref["index"]]
        node["repr_ref"] = ref
    else:
        rn = got[T_REPR]
        node["repr"] = rn
    if T_PROV_REF in got:
        ref = got[T_PROV_REF]
        if ref["index"] >= len(ctx.provs):
            raise XFError("E_REF", f"PROV_REF {ref['index']} not defined", bs)
        pn = ctx.provs[ref["index"]]
        node["prov_ref"] = ref
    else:
        pn = got[T_PROV]
        node["prov"] = pn
    bn = got[T_BOUND]
    node["bound"] = bn
    data = got[T_DATA]
    if len(data) != _data_len(rn["etype"], rn["dims"]):      # 2. length
        raise XFError("E_LENGTH", "DATA length != size implied by REPR", bs)
    if rn["etype"] == "trit5":                               # 3. trit5 domain and padding
        _trit5_check(data, math.prod(rn["dims"]), bs)
    _check_bound_shape(bn, rn["dims"], pn["op"], bs)         # 4. bound vs REPR and PROV
    node["data"] = data
    dg = got.get(T_DIGEST)
    if dg is not None:                                       # 5. digest
        if dg["hex"] != _digest_hex(rn["_canon"], data):
            raise XFError("E_DIGEST", "DIGEST does not match REPR and DATA", bs)
        node["digest"] = dg
    node["_repr"] = rn
    node["_prov"] = pn
    return _attach(node, ch)


_PARSE = {
    T_HELLO: _p_hello, T_OFFER: _p_offer, T_SELECT: _p_select, T_CHOICE: _p_choice,
    T_AUTH: _p_auth, T_ERROR: _p_error, T_DEFS: _p_defs, T_VALUE: _p_value,
    T_REPR: _p_repr, T_AFFINE: _p_affine, T_REPR_REF: _p_ref(T_REPR_REF),
    T_PROV_REF: _p_ref(T_PROV_REF), T_BOUND: _p_bound, T_PROV: _p_prov,
    T_INPUTS: _p_inputs, T_VERIFIED: _p_verified, T_DIGEST: _p_digest,
    T_DATA: _p_data, T_NOTE: _p_utf8, T_EVIDENCE: _p_utf8, T_SEED: _p_seed,
}


# ---------------------------------------------------------- stream state --
class _State:
    """SPEC 7 stream rules. kind: 'auto' (from HELLO.role, draft.2), 'file' or
    'session' (a local input); role: the HELLO role expected, or None."""

    _FIELDS = ("records", "mode", "hello", "hello_bytes", "select", "select_bytes", "xf")

    def __init__(self, kind: str = "auto", role: str | None = None):
        if kind not in ("auto", "file", "session"):
            raise ValueError(f"stream kind {kind!r}")
        if role is not None and role not in ROLES:
            raise ValueError(f"role {role!r}")
        self.kind, self.role = kind, role
        self.ctx = _Ctx()
        self.records = 0
        self.mode = None
        self.hello = self.hello_bytes = None
        self.select = self.select_bytes = None
        self.xf = None                       # (major, label) once fixed

    def snapshot(self):
        return tuple(getattr(self, f) for f in self._FIELDS), len(self.ctx.reprs), len(self.ctx.provs)

    def restore(self, snap) -> None:
        vals, nr, npv = snap
        for f, v in zip(self._FIELDS, vals):
            setattr(self, f, v)
        del self.ctx.reprs[nr:]
        del self.ctx.provs[npv:]

    def position(self, t: int, off) -> None:
        """Positional rules, after a header and its version decision."""
        if t == T_HELLO and self.hello is not None:
            raise XFError("E_UNEXPECTED", "second HELLO", off)
        if t == T_SELECT and (self.mode == "file" or self.select is not None):
            raise XFError("E_UNEXPECTED", "SELECT in a file stream, or a second SELECT", off)
        if (t == T_VALUE or t == T_DEFS) and self.xf is None:
            raise XFError("E_UNEXPECTED", f"{TYPE_NAMES[t]} before the eca.xf version is fixed", off)

    def record(self, d: _Dec, pos: int, end: int):
        t, v, bs, be, start = d.header(pos, end)
        if self.records == 0 and t != T_HELLO:
            raise XFError("E_FIRST", "a stream starts with HELLO", start)
        self.records += 1
        if t not in TOP_LEVEL:                      # SPEC 3 rules 3-5 at top level
            if t & 1:
                return Skipped(t, v, bytes(d.buf[bs:be])), be
            if t in TYPE_VERSIONS:
                raise XFError("E_UNEXPECTED", f"{TYPE_NAMES[t]} at top level", start)
            raise XFError("E_UNKNOWN_CRITICAL", f"top-level type {t}", start)
        if v not in TYPE_VERSIONS[t]:
            raise XFError("E_VERSION", f"{TYPE_NAMES[t]} version {v}", start)
        self.position(t, start)
        node = _PARSE[t](d, bs, be)
        if t == T_HELLO:
            role = node["role"]
            mode = "file" if role == "file" else "session"
            if self.kind != "auto" and mode != self.kind:
                raise XFError("E_DOMAIN", f"HELLO role {role!r} in a {self.kind} stream", start)
            if self.role is not None and role != self.role:
                raise XFError("E_DOMAIN", f"HELLO role {role!r}, expected {self.role!r}", start)
            xf = _file_xf(node, start) if mode == "file" else None
            self.mode, self.hello, self.hello_bytes, self.xf = mode, node, bytes(d.buf[start:be]), xf
        elif t == T_SELECT:
            xf = _select_xf(node, start)
            self.select, self.select_bytes, self.xf = node, bytes(d.buf[start:be]), xf
        return node, be


def _file_xf(hello: dict, off) -> tuple:
    offers = [o for o in hello["offers"] if o["contract"] == XF_CONTRACT]
    if not offers:
        raise XFError("E_NO_COMMON", "file stream: no eca.xf offer", off)
    vers = offers[0]["versions"]
    if len(vers) != 1:
        raise XFError("E_DOMAIN", "file stream: the eca.xf offer lists more than one version", off)
    v = (int(vers[0]["major"]), vers[0]["label"])
    if v not in READ_VERSIONS:
        raise XFError("E_NO_COMMON", f"file stream: eca.xf {v} is not read by this reader", off)
    return v


def _select_xf(sel: dict, off) -> tuple:
    ch = [c for c in sel["choices"] if c["contract"] == XF_CONTRACT]
    if not ch:
        raise XFError("E_NO_COMMON", "SELECT has no eca.xf choice", off)
    v = (int(ch[0]["major"]), ch[0]["label"])
    if v not in READ_VERSIONS:
        raise XFError("E_NO_COMMON", f"SELECT chooses eca.xf {v}, not read by this reader", off)
    return v


# -------------------------------------------------------------- diag form --
_MAG_KEYS = ("eps", "mu", "sigma")


def _diag(x, key=None):
    if isinstance(x, dict):
        return {k: _diag(v, k) for k, v in x.items() if k[0] != "_"}
    if isinstance(x, list):
        return [_diag(i, key) for i in x]
    if isinstance(x, Skipped):
        return x.diag()
    if key == "data":
        return bytes(x).hex()
    if isinstance(x, np.ndarray):
        out = x.tolist()
        if key in _MAG_KEYS:
            out = ["inf" if m == math.inf else m for m in out]
        return out
    if type(x) is int:
        return _I(x)
    return x


def decode_stream(b) -> list[dict]:
    """Decode a whole stream to the Appendix A diagnostic form, with every
    check of SPEC 4 in order and the SPEC 7 stream rules (kind from HELLO.role)."""
    buf = _view(b)
    end = len(buf)
    if end == 0:
        raise XFError("E_FIRST", "empty stream", 0)
    st = _State("auto")
    d = _Dec(buf, st.ctx)
    pos = 0
    out = []
    while pos < end:
        node, pos = st.record(d, pos, end)
        out.append(node)
    return [_diag(n) for n in out]


def decode_message(b) -> dict:
    """Decode one top-level record without stream rules (negotiation checks)."""
    buf = _view(b)
    d = _Dec(buf, _Ctx())
    t, v, bs, be, start = d.header(0, len(buf))
    if be != len(buf):
        raise XFError("E_TRUNCATED", "bytes after the message", be)
    if t not in TOP_LEVEL:
        if t & 1:
            return Skipped(t, v, bytes(buf[bs:be])).diag()
        raise XFError("E_UNEXPECTED" if t in TYPE_VERSIONS else "E_UNKNOWN_CRITICAL", f"type {t}", 0)
    if v not in TYPE_VERSIONS[t]:
        raise XFError("E_VERSION", f"{TYPE_NAMES[t]} version {v}", 0)
    return _diag(_PARSE[t](d, bs, be))


# ================================================================ encoder ==
def _enc_listed(item, t: int) -> bytes:
    if isinstance(item, str):
        return _rec(t, _utf8(item))
    return _enc_skipped(item)[1]


def _enc_skipped(item) -> tuple[int, bytes]:
    if isinstance(item, Skipped):
        return item.t, item.encode()
    t = int(item["t"])
    return t, _rec(t, bytes.fromhex(item["body"]), int(item["v"]))


def _kids(parts: list, obj: dict, ignorable: bool = True) -> bytes:
    """Children in canonical order: sorted by type, stable for repeats."""
    if ignorable:
        for n in obj.get("notes", ()):
            parts.append((T_NOTE, _enc_listed(n, T_NOTE)))
        for u in obj.get("unknown", ()):
            parts.append(_enc_skipped(u))
    parts.sort(key=_first)
    return b"".join(p[1] for p in parts)


def _hexb(x, n: int | None = None, what: str = "bytes") -> bytes:
    if isinstance(x, str):
        try:
            b = bytes.fromhex(x)
        except ValueError:
            raise XFError("E_DOMAIN", f"{what}: not hex") from None
    else:
        b = bytes(x)
    if n is not None and len(b) != n:
        raise XFError("E_DOMAIN", f"{what}: {len(b)} bytes, expected {n}")
    return b


def _e_gran(o: dict) -> bytes:
    b = _uv(GRANS.index(o["gran"]))
    if o["gran"] == "block":
        blk = o.get("block") or []
        b += _uv(len(blk)) + b"".join(_uv(int(x)) for x in blk)
    return b


def _e_affine(a: dict, critical: bool = False) -> bytes:
    sc = STYPE_CODES[a["stype"]]
    s = np.asarray(a["scales"], dtype=np.float64).reshape(-1)
    body = _uv(sc) + _e_gran(a) + _uv(len(s)) + s.astype(_FDT[sc]).tobytes()
    return _rec(T_AFFINE, body + _kids([], a, not critical))


def _e_repr(rn: dict, critical: bool = False) -> bytes:
    dims = rn["dims"]
    body = _uv(ETYPE_CODES[rn["etype"]]) + _uv(len(dims)) + b"".join(_uv(int(x)) for x in dims)
    parts = []
    if rn.get("affine") is not None:
        parts.append((T_AFFINE, _e_affine(rn["affine"], critical)))
    return _rec(T_REPR, body + _kids(parts, rn, not critical))


def _e_bound(bn: dict) -> bytes:
    kind = bn["kind"]
    body = _uv(KINDS.index(kind)) + _uv(SENSES.index(bn["sense"])) + _uv(DERIVATIONS.index(bn["derivation"]))
    if kind not in _NO_MAGS:
        mt = MTYPE_CODES[bn["mtype"]]
        moments = kind == "dist.moments"
        mraw = bn.get("_mraw")
        if mraw is None:
            mraw = _mag_encode(_mag_list(bn["mu"] if moments else bn["eps"]), mt)
        body += (_uv(NORMS.index(bn["norm"])) + _e_gran(bn) + _uv(mt)
                 + _uv(len(mraw) // _MTYPE_SIZE[mt]) + mraw)
        if kind in _PROB:
            body += struct.pack("<d", float(bn["delta"])) + _uv(SCOPES.index(bn["scope"]))
        if moments:
            sraw = bn.get("_sraw")
            if sraw is None:
                sraw = _mag_encode(_mag_list(bn["sigma"]), mt)
            body += _uv(FAMILIES.index(bn["family"])) + _uv(CORRS.index(bn["corr"])) + sraw
    parts = [(T_EVIDENCE, _enc_listed(e, T_EVIDENCE)) for e in bn.get("evidence", ())]
    return _rec(T_BOUND, body + _kids(parts, bn))


def _e_prov(pn: dict) -> bytes:
    body = _uv(ORIGINS.index(pn["origin"])) + _hexb(pn["producer"], 16, "producer") + _enc_str(pn["op"])
    parts = []
    inp = pn.get("inputs")
    if inp is not None:
        ds = inp["digests"]
        ib = _uv(len(ds)) + b"".join(_hexb(x, 32, "input digest") for x in ds) + _kids([], inp)
        parts.append((T_INPUTS, _rec(T_INPUTS, ib)))
    if pn.get("seed") is not None:
        parts.append((T_SEED, _rec(T_SEED, _hexb(pn["seed"], None, "seed"))))
    ver = pn.get("verified")
    if ver is not None:
        vb = _hexb(ver["verifier"], 16, "verifier") + _uv(VERDICTS.index(ver["verdict"])) + _kids([], ver)
        parts.append((T_VERIFIED, _rec(T_VERIFIED, vb)))
    return _rec(T_PROV, body + _kids(parts, pn))


def _e_ref(t: int, ref: dict) -> bytes:
    return _rec(t, _uv(int(ref["index"])) + _kids([], ref))


def _e_value(m: dict, canons: list | None = None) -> list:
    """A VALUE record as a list of buffers (DATA is not copied here)."""
    parts = []
    canon = None
    if "repr" in m:
        rn = m["repr"]
        parts.append((T_REPR, [_e_repr(rn)]))
        canon = rn.get("_canon")
        if canon is None:
            canon = _e_repr(rn, critical=True)
    else:
        ref = m["repr_ref"]
        parts.append((T_REPR_REF, [_e_ref(T_REPR_REF, ref)]))
        if canons is not None and int(ref["index"]) < len(canons):
            canon = canons[int(ref["index"])]
    parts.append((T_BOUND, [_e_bound(m["bound"])]))
    if "prov" in m:
        parts.append((T_PROV, [_e_prov(m["prov"])]))
    else:
        parts.append((T_PROV_REF, [_e_ref(T_PROV_REF, m["prov_ref"])]))
    data = m["data"]
    if isinstance(data, str):
        data = bytes.fromhex(data)
    parts.append((T_DATA, [_uv(T_DATA) + _uv(1) + _uv(len(data)), data]))
    dg = m.get("digest")
    if dg is not None:
        hx = dg["hex"]
        if hx == "auto":
            if canon is None:
                raise XFError("E_REF", "digest 'auto' needs the referenced REPR")
            hx = _digest_hex(canon, data)
        parts.append((T_DIGEST, [_rec(T_DIGEST, _uv(1) + _hexb(hx, 32, "digest") + _kids([], dg))]))
    for n in m.get("notes", ()):
        parts.append((T_NOTE, [_enc_listed(n, T_NOTE)]))
    for u in m.get("unknown", ()):
        t, b = _enc_skipped(u)
        parts.append((t, [b]))
    parts.sort(key=_first)
    flat = [c for _, cs in parts for c in cs]
    total = sum(len(c) for c in flat)
    return [_uv(T_VALUE) + _uv(1) + _uv(total)] + flat


def _e_message(m: dict, canons: list) -> list:
    t = m.get("t")
    if isinstance(t, int) or (isinstance(t, str) and t.isdigit()):
        return [_enc_skipped(m)[1]]
    if t == "HELLO":
        body = _uv(ROLES.index(m["role"])) + _hexb(m["nonce"], 16, "nonce")
        parts = []
        for o in m["offers"]:
            vs = o["versions"]
            ob = _enc_str(o["contract"]) + _uv(int(o["min"])) + _uv(len(vs))
            ob += b"".join(_uv(int(v["major"])) + _enc_str(v["label"]) for v in vs)
            parts.append((T_OFFER, _rec(T_OFFER, ob + _kids([], o))))
        return [_rec(T_HELLO, body + _kids(parts, m))]
    if t == "SELECT":
        body = _hexb(m["transcript"], 32, "transcript")
        parts = []
        for c in m["choices"]:
            cb = _enc_str(c["contract"]) + _uv(int(c["major"])) + _enc_str(c["label"]) + _kids([], c)
            parts.append((T_CHOICE, _rec(T_CHOICE, cb)))
        if "auth" in m:
            a = m["auth"]
            parts.append((T_AUTH, _rec(T_AUTH, _uv(1) + _hexb(a["tag"], 32, "AUTH tag") + _kids([], a))))
        return [_rec(T_SELECT, body + _kids(parts, m))]
    if t == "DEFS":
        parts = []
        for dn in m["defs"]:
            if dn.get("t") == "REPR":
                parts.append((T_REPR, _e_repr(dn)))
                canons.append(dn.get("_canon") or _e_repr(dn, critical=True))
            else:
                parts.append((T_PROV, _e_prov(dn)))
        return [_rec(T_DEFS, _kids(parts, m))]
    if t == "VALUE":
        return _e_value(m, canons)
    if t == "ERROR":
        return [_rec(T_ERROR, _uv(int(m["code"])) + _enc_str(m["detail"]) + _kids([], m))]
    raise XFError("E_UNKNOWN_CRITICAL", f"cannot encode message type {t!r}")


def encode_stream(msgs: list[dict]) -> bytes:
    """Canonical encoding of a diagnostic form (children sorted by type, stable
    for repeats; minimal uvarints). It encodes what it is given: it does not
    re-run the cross-field checks, so tests can build faulty streams."""
    canons: list = []
    out = []
    for m in msgs:
        out.extend(_e_message(m, canons))
    return b"".join(out)


# ============================================================ negotiation ==
def _triples(choices) -> list:
    return [(c["contract"], int(c["major"]), c["label"]) for c in choices]


def select(hello_i: dict, hello_r: dict) -> list[dict]:
    """SPEC 8.2 selection function over the initiator's offers. Raises
    XFError('E_NO_COMMON') if any contract has no common version."""
    rmap = {o["contract"]: o for o in hello_r["offers"]}
    out = []
    for oi in hello_i["offers"]:
        c = oi["contract"]
        orr = rmap.get(c)
        if orr is None:
            raise XFError("E_NO_COMMON", f"the responder does not offer {c}")
        floor = max(int(oi["min"]), int(orr["min"]))
        mine = {(int(v["major"]), v["label"]) for v in oi["versions"]}
        common = [mv for mv in ((int(v["major"]), v["label"]) for v in orr["versions"])
                  if mv in mine and mv[0] >= floor]
        if not common:
            raise XFError("E_NO_COMMON", f"no common version of {c} at or above major {floor}")
        major, label = max(common, key=lambda mv: _vkey(*mv))
        out.append({"contract": c, "major": _I(major), "label": label})
    return out


def transcript_hash(hello_i_bytes: bytes, hello_r_bytes: bytes) -> str:
    """SHA-256(bytes(HELLO_I) || bytes(HELLO_R)), each record exactly as sent.
    Unkeyed: binds the selection to the HELLOs against accidental change and
    a buggy peer; against an on-path attacker only inside an authenticated
    SELECT (AUTH) or an integrity-protected channel (SPEC 8.4)."""
    return hashlib.sha256(bytes(hello_i_bytes) + bytes(hello_r_bytes)).hexdigest()


def check_select(hello_i_bytes: bytes, hello_r_bytes: bytes, select_msg: dict) -> None:
    """The initiator's check of SELECT_R (SPEC 8.3 step 3): roles (E_DOMAIN),
    transcript (E_DOWNGRADE), selection (E_NO_COMMON), choice list incl.
    floors (E_DOWNGRADE). NOTE children are not compared."""
    hi = decode_message(hello_i_bytes)
    hr = decode_message(hello_r_bytes)
    if hi.get("t") != "HELLO" or hr.get("t") != "HELLO":
        raise XFError("E_UNEXPECTED", "check_select needs two HELLO records")
    if hi["role"] != "initiator" or hr["role"] != "responder":
        raise XFError("E_DOMAIN", f"roles {hi['role']}/{hr['role']}, expected initiator/responder")
    tr = select_msg["transcript"]
    tr = tr.lower() if isinstance(tr, str) else bytes(tr).hex()
    if tr != transcript_hash(hello_i_bytes, hello_r_bytes):
        raise XFError("E_DOWNGRADE", "transcript does not match the HELLOs")
    want = _triples(select(hi, hr))
    got = _triples(select_msg["choices"])
    if got != want:
        raise XFError("E_DOWNGRADE", f"selection {got} != {want}")


def check_select_echo(select_r: dict, select_i: dict) -> None:
    """The responder's check of SELECT_I (SPEC 8.3 step 4)."""
    if (select_i["transcript"] != select_r["transcript"]
            or _triples(select_i["choices"]) != _triples(select_r["choices"])):
        raise XFError("E_DOWNGRADE", "SELECT_I differs from SELECT_R")


# ============================================================ value layer ==
def _ex(ex: dict, key: str) -> list:
    return list(ex.get(key, ()))


def _listed_ok(items, t: int, what: str) -> list:
    """NOTE (or EVIDENCE) list items: text that is encodable as UTF-8
    (E_UTF8 otherwise, here rather than only when the text is serialized, so
    canonical_value refuses what encode_value refuses), or a retained record
    of that type."""
    out = list(items)
    for i in out:
        if isinstance(i, str):
            _utf8(i)
        elif (i.t if isinstance(i, Skipped) else int(i["t"])) != t:
            raise XFError("E_ORDER", f"{what} item of another record type: {i!r}")
    return out


def _put(node: dict, notes, unknown) -> dict:
    if notes:
        node["notes"] = _listed_ok(notes, T_NOTE, "notes")
    if unknown:
        keyed = []
        for u in unknown:
            t = u.t if isinstance(u, Skipped) else int(u["t"])
            if not t & 1:
                raise XFError("E_UNKNOWN_CRITICAL", f"retained child type {t} is not safe-to-ignore")
            keyed.append((t, u))
        # wire order: children sorted by type, stable for repeats (SPEC 3), so
        # the diagnostic form and a decoded Value list them as a reader would
        keyed.sort(key=_first)
        node["unknown"] = [u for _, u in keyed]
    return node


def _repr_node(r: Repr, ex: dict) -> dict:
    et = r.etype
    if et not in ETYPE_CODES:
        raise XFError("E_DOMAIN", f"etype {et!r}")
    dims = [int(x) for x in r.dims]
    if any(x < 0 for x in dims):
        raise XFError("E_DOMAIN", "negative dimension")
    if len(dims) > LIMIT_RANK or math.prod(dims) > LIMIT_ELEMENTS:
        raise XFError("E_LIMIT", "beyond rank 32 or 2**48 elements (outside conformance)")
    node = {"t": "REPR", "etype": et, "dims": dims}
    a = r.affine
    if a is not None:
        if et in FLOAT_ETYPES:
            raise XFError("E_DOMAIN", "AFFINE on a float etype")
        if a.stype not in STYPE_CODES:
            raise XFError("E_DOMAIN", f"AFFINE stype {a.stype!r}")
        if a.gran not in ("tensor", "block"):
            raise XFError("E_DOMAIN", f"AFFINE granularity {a.gran!r}")
        an = {"stype": a.stype, "gran": a.gran}
        if a.gran == "block":
            blk = [int(x) for x in (a.block or ())]
            if any(x < 1 for x in blk):
                raise XFError("E_DOMAIN", "AFFINE block dimension < 1")
            if len(blk) != len(dims):
                raise XFError("E_SHAPE", "AFFINE block rank != tensor rank")
            an["block"] = blk
        s = np.array(a.scales, dtype=np.float64).reshape(-1)
        if s.size and not np.isfinite(s).all():
            raise XFError("E_DOMAIN", "AFFINE scale not finite")
        if not np.array_equal(s.astype(_FDT[STYPE_CODES[a.stype]]).astype(np.float64), s):
            raise XFError("E_DOMAIN", f"AFFINE scale not exactly representable in {a.stype} "
                          "(the denoted value uses the stored scale; round it and account in the bound)")
        if len(s) != _granules(a.gran, dims, an.get("block")):
            raise XFError("E_SHAPE", "AFFINE scale count != granules")
        an["scales"] = s
        node["affine"] = _put(an, _ex(ex, "affine.notes"), _ex(ex, "affine.unknown"))
    _put(node, r.notes, _ex(ex, "repr.unknown"))
    node["_canon"] = _e_repr(node, critical=True)
    return node


def _bound_node(b: Bound, ex: dict) -> dict:
    kind = b.kind
    if kind not in KINDS or b.sense not in SENSES or b.derivation not in DERIVATIONS:
        raise XFError("E_DOMAIN", f"bound kind/sense/derivation {kind!r}/{b.sense!r}/{b.derivation!r}")
    node = {"kind": kind, "sense": b.sense, "derivation": b.derivation}
    if kind not in _NO_MAGS:
        if b.norm not in NORMS or b.gran not in GRANS or b.mtype not in MTYPE_CODES:
            raise XFError("E_DOMAIN", f"bound norm/gran/mtype {b.norm!r}/{b.gran!r}/{b.mtype!r}")
        node["norm"] = b.norm
        node["gran"] = b.gran
        if b.gran == "block":
            blk = [int(x) for x in (b.block or ())]
            if any(x < 1 for x in blk):
                raise XFError("E_DOMAIN", "bound block dimension < 1")
            node["block"] = blk
        node["mtype"] = b.mtype
        mt = MTYPE_CODES[b.mtype]
        mags = np.zeros(0) if b.eps is None else b.eps
        mraw = _mag_encode(mags, mt)
        rounded = _mag_decode(mraw, mt, None)
        if kind in _PROB:
            if b.delta is None or b.scope not in SCOPES:
                raise XFError("E_DOMAIN", "probabilistic bound needs delta and scope")
            delta = float(b.delta)
            if not (0.0 <= delta <= 1.0) or math.copysign(1.0, delta) < 0:
                raise XFError("E_DOMAIN", f"delta {delta}")
            node["eps"], node["_mraw"] = rounded, mraw
            node["delta"], node["scope"] = delta, b.scope
        elif kind == "dist.moments":
            if b.norm != "max":
                raise XFError("E_DOMAIN", "dist.moments needs norm max")
            if b.family not in FAMILIES or b.corr not in CORRS:
                raise XFError("E_DOMAIN", f"dist.moments family/corr {b.family!r}/{b.corr!r}")
            sig = np.zeros(0) if b.sigma is None else b.sigma
            if len(sig) != len(rounded):
                raise XFError("E_SHAPE", "dist.moments: sigma count != mu count")
            sraw = _mag_encode(sig, mt)
            node["family"], node["corr"] = b.family, b.corr
            node["mu"], node["_mraw"] = rounded, mraw
            node["sigma"], node["_sraw"] = _mag_decode(sraw, mt, None), sraw
        else:
            node["eps"], node["_mraw"] = rounded, mraw
    if b.sense == "backward" and kind not in ("abs", "prob.abs"):
        raise XFError("E_DOMAIN", "backward sense needs kind abs or prob.abs")
    if b.evidence:
        node["evidence"] = _listed_ok(b.evidence, T_EVIDENCE, "evidence")
    return _put(node, b.notes, _ex(ex, "bound.unknown"))


def _hexid(x, rx, what: str) -> str:
    if not isinstance(x, str) or rx.fullmatch(x.lower()) is None:
        raise XFError("E_DOMAIN", f"{what} must be lowercase hex of the right length, got {x!r}")
    return x.lower()


def _prov_node(p: Prov, ex: dict) -> dict:
    if p.origin not in ORIGINS:
        raise XFError("E_DOMAIN", f"origin {p.origin!r}")
    node = {"t": "PROV", "origin": p.origin, "producer": _hexid(p.producer, _HEX32, "PROV.producer"), "op": p.op}
    _utf8(p.op)
    if p.inputs is not None:
        node["inputs"] = _put({"digests": [_hexid(x, _HEX64, "input digest") for x in p.inputs]},
                              _ex(ex, "inputs.notes"), _ex(ex, "inputs.unknown"))
    if p.seed is not None:
        if not isinstance(p.seed, (bytes, bytearray, memoryview)):
            raise XFError("E_DOMAIN", "PROV.seed must be bytes")
        node["seed"] = bytes(p.seed).hex()
    if p.verified is not None:
        vid, verdict = p.verified
        if verdict not in VERDICTS:
            raise XFError("E_DOMAIN", f"verdict {verdict!r}")
        node["verified"] = _put({"verifier": _hexid(vid, _HEX32, "verifier id"), "verdict": verdict},
                                _ex(ex, "verified.notes"), _ex(ex, "verified.unknown"))
    return _put(node, p.notes, _ex(ex, "prov.unknown"))


def _data_buf(etype: str, arr: np.ndarray):
    """DATA bytes, row-major, little-endian: a flat uint8 view (no copy when
    the array is already C-contiguous in wire order), or packed trit5."""
    if etype == "trit5":
        return trit5_pack(arr)
    a = np.ascontiguousarray(arr, dtype=WIRE_DTYPE[etype])
    return a.reshape(-1).view(np.uint8)


def _check_data(v: Value) -> None:
    st = TRIT5_STORAGE if v.repr.etype == "trit5" else WIRE_DTYPE[v.repr.etype]
    arr = v.data
    if not isinstance(arr, np.ndarray) or arr.dtype != st or tuple(arr.shape) != tuple(v.repr.dims):
        raise XFError("E_LENGTH", f"data must be {st} of shape {tuple(v.repr.dims)}")


def _value_node(v: Value, *, digest: bool = False, repr_ref: int | None = None,
                prov_ref: int | None = None, ctx: _Ctx | None = None, with_data: bool = True) -> dict:
    if not isinstance(v, Value):
        raise TypeError(f"expected eca.core.value.Value, got {type(v).__name__}")
    ex = v.extras or {}
    rn = _repr_node(v.repr, ex)
    pn = _prov_node(v.prov, ex)
    bn = _bound_node(v.bound, ex)
    node = {"t": "VALUE"}
    if repr_ref is None:
        node["repr"] = rn
    else:
        if ctx is None or not 0 <= repr_ref < len(ctx.reprs):
            raise XFError("E_REF", f"REPR_REF {repr_ref} not defined in this stream")
        if _e_repr(ctx.reprs[repr_ref]) != _e_repr(rn):
            raise XFError("E_REF", f"the value's REPR differs from definition {repr_ref}")
        node["repr_ref"] = _put({"index": int(repr_ref)}, _ex(ex, "repr_ref.notes"), _ex(ex, "repr_ref.unknown"))
    if prov_ref is None:
        node["prov"] = pn
    else:
        if ctx is None or not 0 <= prov_ref < len(ctx.provs):
            raise XFError("E_REF", f"PROV_REF {prov_ref} not defined in this stream")
        if _e_prov(ctx.provs[prov_ref]) != _e_prov(pn):
            raise XFError("E_REF", f"the value's PROV differs from definition {prov_ref}")
        node["prov_ref"] = _put({"index": int(prov_ref)}, _ex(ex, "prov_ref.notes"), _ex(ex, "prov_ref.unknown"))
    node["bound"] = bn
    _check_data(v)
    _check_bound_shape(bn, rn["dims"], pn["op"], None)
    if with_data:
        data = _data_buf(v.repr.etype, v.data)
        node["data"] = data
    elif v.repr.etype == "trit5":
        a = v.data
        if a.size and (a.min() < -1 or a.max() > 1):
            raise XFError("E_DOMAIN", "trit5 element not in {-1, 0, +1}")
    node["_array"] = v.data
    if digest:
        buf = node["data"] if with_data else _data_buf(v.repr.etype, v.data)
        node["digest"] = _digest_node(v, rn, buf, ex)
    _put(node, v.notes, _ex(ex, "unknown"))
    node["_repr"] = rn
    node["_prov"] = pn
    return node


def _digest_node(v: Value, rn: dict, data, ex: dict) -> dict:
    """The DIGEST node, computed from `data` (the DATA bytes being emitted or
    delivered), never taken from the cache. A cached digest that disagrees
    means DATA (or REPR) changed after `v.digest()`: E_DIGEST, rather than a
    record that every reader rejects (review X-XF-1)."""
    hx = _digest_hex(rn["_canon"], data)
    if v._digest is not None and v._digest != hx:
        raise XFError("E_DIGEST", "the value's cached digest does not match its REPR and DATA "
                      "(DATA changed in place after digest()?)")
    return _put({"alg": "sha256", "hex": hx}, _ex(ex, "digest.notes"), _ex(ex, "digest.unknown"))


# ---- node -> Value
def _repr_obj(rn: dict, ex: dict) -> Repr:
    a = rn.get("affine")
    aff = None
    if a is not None:
        aff = Affine(a["stype"], a["gran"], tuple(int(x) for x in a["block"]) if "block" in a else None,
                     np.array(a["scales"], dtype=np.float64))
        if a.get("notes"):
            ex["affine.notes"] = tuple(a["notes"])
        if a.get("unknown"):
            ex["affine.unknown"] = tuple(a["unknown"])
    if rn.get("unknown"):
        ex["repr.unknown"] = tuple(rn["unknown"])
    return Repr(rn["etype"], tuple(rn["dims"]), aff, tuple(rn.get("notes", ())))


def _bound_obj(bn: dict, ex: dict) -> Bound:
    kind = bn["kind"]
    kw: dict[str, Any] = {}
    if kind not in _NO_MAGS:
        kw.update(norm=bn["norm"], gran=bn["gran"], mtype=bn["mtype"])
        if "block" in bn:
            kw["block"] = tuple(int(x) for x in bn["block"])
        if kind == "dist.moments":
            kw.update(eps=_mag_list(bn["mu"]), sigma=_mag_list(bn["sigma"]), family=bn["family"], corr=bn["corr"])
        else:
            kw["eps"] = _mag_list(bn["eps"])
        if kind in _PROB:
            kw.update(delta=float(bn["delta"]), scope=bn["scope"])
    if bn.get("unknown"):
        ex["bound.unknown"] = tuple(bn["unknown"])
    return Bound(kind, sense=bn["sense"], derivation=bn["derivation"],
                 evidence=tuple(bn.get("evidence", ())), notes=tuple(bn.get("notes", ())), **kw)


def _prov_obj(pn: dict, ex: dict) -> Prov:
    inputs = seed = verified = None
    inp = pn.get("inputs")
    if inp is not None:
        inputs = tuple(inp["digests"])
        if inp.get("notes"):
            ex["inputs.notes"] = tuple(inp["notes"])
        if inp.get("unknown"):
            ex["inputs.unknown"] = tuple(inp["unknown"])
    if pn.get("seed") is not None:
        seed = bytes.fromhex(pn["seed"])
    ver = pn.get("verified")
    if ver is not None:
        verified = (ver["verifier"], ver["verdict"])
        if ver.get("notes"):
            ex["verified.notes"] = tuple(ver["notes"])
        if ver.get("unknown"):
            ex["verified.unknown"] = tuple(ver["unknown"])
    if pn.get("unknown"):
        ex["prov.unknown"] = tuple(pn["unknown"])
    return Prov(pn["origin"], pn["producer"], pn["op"], inputs, seed, verified, tuple(pn.get("notes", ())))


def _array_from(rn: dict, data, copy: bool) -> np.ndarray:
    et = rn["etype"]
    dims = tuple(int(x) for x in rn["dims"])
    try:
        if et == "trit5":
            arr = trit5_unpack(data, math.prod(dims)).reshape(dims)
        else:
            if isinstance(data, str):
                data = bytes.fromhex(data)
            arr = np.frombuffer(data, dtype=WIRE_DTYPE[et]).reshape(dims)
    except (ValueError, OverflowError):
        raise XFError("E_LIMIT", f"shape {dims} cannot be a NumPy array (prototype limit)") from None
    if copy:
        return arr.copy()
    arr.flags.writeable = False      # decoded data is read-only (trit5 too, though unpacked)
    return arr


def _node_to_value(node: dict, copy: bool = False) -> Value:
    ex: dict[str, Any] = {}
    rep = _repr_obj(node["_repr"], ex)
    prov = _prov_obj(node["_prov"], ex)
    bound = _bound_obj(node["bound"], ex)
    for key in ("repr_ref", "prov_ref"):
        ref = node.get(key)
        if ref is not None:
            ex[key + ".index"] = int(ref["index"])
            if ref.get("notes"):
                ex[key + ".notes"] = tuple(ref["notes"])
            if ref.get("unknown"):
                ex[key + ".unknown"] = tuple(ref["unknown"])
    dg = node.get("digest")
    if dg is not None:
        ex["digest"] = True
        if dg.get("notes"):
            ex["digest.notes"] = tuple(dg["notes"])
        if dg.get("unknown"):
            ex["digest.unknown"] = tuple(dg["unknown"])
    if node.get("unknown"):
        ex["unknown"] = tuple(node["unknown"])
    arr = node.get("_array")
    if arr is None:
        arr = _array_from(node["_repr"], node["data"], copy)
    v = Value(rep, arr, bound, prov, tuple(node.get("notes", ())), ex)
    if dg is not None:
        v._digest = dg["hex"]
    return v


# ---- public value API
def value_to_msg(v: Value, *, digest: bool = False) -> dict:
    """Diagnostic form of `v` as one VALUE with inline REPR and PROV. Bound
    magnitudes appear as the wire carries them (rounded up to mtype)."""
    return _diag(_value_node(v, digest=digest))


def encode_value(v: Value, *, digest: bool = False) -> bytes:
    """One VALUE record (inline REPR and PROV), canonical. Validates the value
    first (domains, shapes, counts, UTF-8 text) and raises XFError rather than
    emit an invalid record. With `digest`, DIGEST is computed from the DATA
    bytes written; a cached `v.digest()` that disagrees is E_DIGEST."""
    return b"".join(_e_value(_value_node(v, digest=digest)))


def value_digest(v: Value) -> str:
    """SPEC 6.6 digest (hex), always computed (never the cache).
    Accidental-corruption detection only (unkeyed)."""
    rn = _repr_node(v.repr, {})
    return _digest_hex(rn["_canon"], _data_buf(v.repr.etype, v.data))


def checked_digest(v: Value) -> str:
    """`value_digest(v)`, checked against the cached `v.digest()` if there is
    one: a disagreement (DATA changed in place after its digest was taken,
    so anything that recorded the old digest names other content) is
    E_DIGEST. Fills the cache when it is empty. For trust points (eca.boundary)."""
    hx = value_digest(v)
    if v._digest is None:
        v._digest = hx
    elif v._digest != hx:
        raise XFError("E_DIGEST", "the value's cached digest does not match its REPR and DATA "
                      "(DATA changed in place after digest()?)")
    return hx


def canonical_value(v: Value, *, digest: bool = False, snapshot: bool = False) -> Value:
    """The Value a reader would decode from `encode_value(v, digest=digest)`:
    validated, bound magnitudes rounded up to their mtype, fields normalized,
    text checked as UTF-8, and with `digest` the DIGEST node built as the
    writer builds it (computed from DATA, a stale cache is E_DIGEST, its
    NOTE and unknown children kept: Rule 5.2). The result's digest is never
    copied from `v`: it is the DIGEST computed here, or computed on demand.

    `snapshot=False`: DATA is not serialized; the array is shared with `v`.
    `snapshot=True`: DATA is copied once into immutable bytes and delivered
    as a read-only array over them, as `StreamReader` delivers it, so later
    writes to `v.data` (or to a buffer it views) cannot reach the result. The
    in-process transport uses this so that it delivers what the wire would
    (review X-XF-2)."""
    node = _value_node(v, with_data=snapshot)
    data = node.pop("data", None)
    if snapshot:
        data = bytes(data)                                   # the one copy
        node["_array"] = _array_from(node["_repr"], data, copy=False)
    if digest:
        if data is None:
            data = _data_buf(v.repr.etype, v.data)
        node["digest"] = _digest_node(v, node["_repr"], data, v.extras or {})
    return _node_to_value(node)


def _defs_list(defs) -> list:
    if defs is None:
        return []
    if isinstance(defs, dict):
        return ([dict(d, t="REPR") for d in defs.get("reprs", ())]
                + [dict(d, t="PROV") for d in defs.get("provs", ())])
    out = []
    for m in defs:
        if m.get("t") == "DEFS":
            out.extend(m["defs"])
        elif m.get("t") in ("REPR", "PROV"):
            out.append(m)
    return out


def msg_to_value(msg: dict, defs=None) -> Value:
    """Value from a diagnostic VALUE. `defs` resolves references: None, a dict
    {'reprs': [...], 'provs': [...]} of diagnostic REPR/PROV, or a list of
    decoded messages (their DEFS in stream order). The message is encoded and
    decoded by this codec, so every check of SPEC 4 applies."""
    ctx = _Ctx()
    for dn in _defs_list(defs):
        rb = _e_repr(dn) if dn.get("t") == "REPR" else _e_prov(dn)
        d = _Dec(_view(rb), ctx)
        t, _, bs, be, _ = d.header(0, len(rb))
        (ctx.reprs if t == T_REPR else ctx.provs).append(_PARSE[t](d, bs, be))
    b = b"".join(_e_value(msg, [r["_canon"] for r in ctx.reprs]))
    d = _Dec(_view(b), ctx)
    t, _, bs, be, _ = d.header(0, len(b))
    return _node_to_value(_p_value(d, bs, be))


def _drop(items) -> tuple:
    """Rule 5.3: keep copy-safe records only (NOTE text is copy-safe: 0x3F)."""
    return tuple(i for i in items if isinstance(i, str) or is_copy_safe(
        i.t if isinstance(i, Skipped) else int(i["t"])))


_CHANGED = frozenset({"repr", "data", "bound", "prov"})


def drop_not_copy_safe(v: Value, *, changed: Iterable[str] | None = None) -> Value:
    """Rule 5.3 for a component that changes `v`'s must-understand content:
    drop every safe-to-ignore child whose copy-safe bit is 0 (known or
    unknown) of each changed record and of its ancestors (the VALUE always
    is one), keep the copy-safe ones. `changed` names the changed parts
    ('repr', 'data', 'bound', 'prov'); default: all (the conservative case).
    Known not-copy-safe children dropped: EVIDENCE (bound), SEED and VERIFIED
    (prov); the caller may re-derive them for the new content."""
    ch = _CHANGED if changed is None else frozenset(changed)
    if not ch <= _CHANGED:
        raise ValueError(f"unknown parts {sorted(ch - _CHANGED)}")
    ex = dict(v.extras or {})

    def filt(key):
        if key in ex:
            kept = _drop(ex[key])
            if kept:
                ex[key] = kept
            else:
                del ex[key]

    filt("unknown")
    if ch & {"repr", "data"}:
        filt("digest.unknown")
    if "repr" in ch:
        for k in ("repr.unknown", "affine.unknown", "repr_ref.unknown"):
            filt(k)
    bound = v.bound
    if "bound" in ch:
        filt("bound.unknown")
        bound = Bound(**{**vars(v.bound), "evidence": ()})
    prov = v.prov
    if "prov" in ch:
        for k in ("prov.unknown", "inputs.unknown", "prov_ref.unknown"):
            filt(k)
        ex.pop("verified.notes", None)      # VERIFIED itself is dropped, with its children
        ex.pop("verified.unknown", None)
        prov = Prov(**{**vars(v.prov), "seed": None, "verified": None})
    out = Value(v.repr, v.data, bound, prov, _drop(v.notes), ex)
    out._digest = v._digest
    return out


# ================================================================ streams ==
def _record_end(buf, pos: int, end: int) -> int | None:
    """End of the record starting at pos, or None if it is not complete yet.
    Invalid header uvarints raise at once (as a one-shot decode would)."""
    try:
        _, p = _rd_uv(buf, pos, end)
        _, p = _rd_uv(buf, p, end)
        n, p = _rd_uv(buf, p, end)
    except XFError as e:
        if e.code == "E_TRUNCATED":
            return None
        raise
    return p + n if n <= end - p else None


class StreamWriter:
    """Writes one stream ('file', or one direction of a 'session'), enforcing
    the SPEC 7 rules a reader will apply, so that misuse fails here (XFError)
    instead of at the peer. Writes only eca.xf 1 draft.2.

    Every method returns the bytes of the record it wrote; `take()` returns
    (and forgets) what was written since the last `take()`; `getvalue()`
    returns everything (only with keep=True, the default; a long session
    should use keep=False and take())."""

    def __init__(self, kind: str = "file", *, keep: bool = True):
        if kind not in ("file", "session"):
            raise ValueError(f"stream kind {kind!r}")
        self.kind = kind
        self.keep = keep
        self._st = _State(kind)
        self._all: list[bytes] = []
        self._pending: list[bytes] = []
        self.bytes_written = 0

    @property
    def xf_version(self):
        return self._st.xf

    @property
    def hello_bytes(self) -> bytes | None:
        return self._st.hello_bytes

    def _emit(self, rec: bytes) -> bytes:
        self._pending.append(rec)
        if self.keep:
            self._all.append(rec)
        self.bytes_written += len(rec)
        return rec

    def message(self, msg: dict) -> bytes:
        """Write any diagnostic-form top-level message (also forwarded skipped
        records). It is encoded, then decoded with this stream's state, so
        every reader check applies before the bytes are emitted."""
        rec = b"".join(_e_message(msg, [r["_canon"] for r in self._st.ctx.reprs]))
        snap = self._st.snapshot()
        try:
            node, _ = self._st.record(_Dec(_view(rec), self._st.ctx), 0, len(rec))
            if isinstance(node, dict) and node.get("t") in ("HELLO", "SELECT") and self._st.xf is not None \
                    and self._st.xf != (1, "draft.2"):
                raise XFError("E_NO_COMMON", "this writer writes only eca.xf 1 draft.2 (SPEC 7.5)")
        except BaseException:
            self._st.restore(snap)
            raise
        return self._emit(rec)

    def hello(self, role: str, nonce: bytes, offers: list[dict]) -> bytes:
        return self.message({"t": "HELLO", "role": role, "nonce": _hexb(nonce, 16, "nonce").hex(),
                             "offers": [dict(o) for o in offers]})

    def select(self, transcript, choices: list[dict]) -> bytes:
        tr = transcript if isinstance(transcript, str) else bytes(transcript).hex()
        return self.message({"t": "SELECT", "transcript": tr,
                             "choices": [{k: c[k] for k in ("contract", "major", "label")} for c in choices]})

    def defs(self, reprs: Iterable = (), provs: Iterable = ()) -> bytes:
        """DEFS with Repr / Prov objects (or diagnostic REPR / PROV dicts).
        Definitions are numbered in stream order (SPEC 6.7)."""
        items = []
        for r in reprs:
            items.append(r if isinstance(r, dict) else _repr_node(r, {}))
        for p in provs:
            items.append(p if isinstance(p, dict) else _prov_node(p, {}))
        return self.message({"t": "DEFS", "defs": [dict(i, t=i.get("t") or ("REPR" if "etype" in i else "PROV"))
                                                   for i in items]})

    def value(self, v: Value, *, digest: bool = False, repr_ref: int | None = None,
              prov_ref: int | None = None) -> bytes:
        """One VALUE record. The value is validated (no reader re-parse: DATA
        is never decoded here); references must match their definitions; a
        DIGEST is computed from the DATA bytes written (a stale cached
        digest is E_DIGEST, and nothing is written)."""
        st = self._st
        if st.records == 0:
            raise XFError("E_FIRST", "write HELLO first")
        st.position(T_VALUE, None)
        node = _value_node(v, digest=digest, repr_ref=repr_ref, prov_ref=prov_ref, ctx=st.ctx)
        rec = b"".join(_e_value(node))
        st.records += 1
        return self._emit(rec)

    def error(self, code, detail: str = "") -> bytes:
        num = code if isinstance(code, int) else ERROR_CODES[code]
        return self.message({"t": "ERROR", "code": num, "detail": detail})

    def grease(self, body: bytes = b"", *, k: int = 0, copy_safe: bool = True) -> bytes:
        """A GREASE record (type id 31 + 64k, always safe-to-ignore; SPEC 2)."""
        t = (31 + 64 * k) * 4 + (3 if copy_safe else 1)
        return self.message({"t": t, "v": 1, "body": bytes(body).hex()})

    def take(self) -> bytes:
        out = b"".join(self._pending)
        self._pending = []
        return out

    def getvalue(self) -> bytes:
        if not self.keep:
            raise ValueError("StreamWriter(keep=False) keeps nothing; use take()")
        return b"".join(self._all)


class StreamReader:
    """Reads one stream incrementally: `feed(bytes)` returns the messages
    completed by those bytes (VALUE as `Value`, everything else in diagnostic
    form) and keeps the stream state (definitions, version, HELLO/SELECT
    positions) across calls; a session continues over many feeds.

    `kind` ('file' | 'session') and `role` (the HELLO role expected) are
    local inputs, never taken from received bytes; a HELLO that disagrees is
    E_DOMAIN. A record is checked only once it is complete, so any chunking
    gives the same messages and errors as one-shot `decode_stream` over the
    same bytes; `close()` reports what an end of stream implies (E_FIRST for
    nothing, E_TRUNCATED for a partial record). After an error the reader
    stays failed. `copy=True` returns writable, aligned arrays."""

    def __init__(self, kind: str = "file", *, role: str | None = None, copy: bool = False):
        if kind not in ("file", "session"):
            raise ValueError(f"stream kind {kind!r}")
        self.kind = kind
        self._st = _State(kind, role)
        self._copy = copy
        self._acc = bytearray()
        self._base = 0
        self._failed: XFError | None = None
        self.bytes_read = 0

    @property
    def hello(self) -> dict | None:
        return None if self._st.hello is None else _diag(self._st.hello)

    @property
    def hello_bytes(self) -> bytes | None:
        return self._st.hello_bytes

    @property
    def select(self) -> dict | None:
        return None if self._st.select is None else _diag(self._st.select)

    @property
    def xf_version(self):
        return self._st.xf

    def _fail(self, e: XFError, base: int, done: list):
        err = XFError(e.code, e.detail, None if e.offset is None else e.offset + base)
        err.messages = done
        self._failed = err
        raise err from e

    def _out(self, node):
        if isinstance(node, Skipped):
            return node.diag()
        if node.get("t") == "VALUE":
            return _node_to_value(node, self._copy)
        return _diag(node)

    def feed(self, data) -> list:
        if self._failed is not None:
            raise self._failed
        if not data:
            return []
        self.bytes_read += len(data)
        if self._acc:
            self._acc += data
            try:
                if _record_end(self._acc, 0, len(self._acc)) is None:
                    return []
            except XFError as e:
                self._fail(e, self._base, [])
            buf = bytes(self._acc)
            self._acc = bytearray()
        else:
            buf = data if type(data) is bytes else bytes(data)
        mv = memoryview(buf)
        end = len(mv)
        pos = 0
        out: list = []
        d = _Dec(mv, self._st.ctx)
        try:
            while pos < end:
                rend = _record_end(mv, pos, end)
                if rend is None:
                    break
                node, pos = self._st.record(d, pos, rend)
                out.append(self._out(node))
        except XFError as e:
            self._fail(e, self._base, out)
        if pos < end:
            self._acc = bytearray(mv[pos:])
        self._base += pos
        return out

    def close(self) -> None:
        if self._failed is not None:
            raise self._failed
        if self._acc:
            self._fail(XFError("E_TRUNCATED", "stream ends inside a record", 0), self._base, [])
        if self._st.records == 0:
            self._fail(XFError("E_FIRST", "empty stream", 0), 0, [])
