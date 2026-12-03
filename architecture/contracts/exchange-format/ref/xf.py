"""Reference codec for the ECA exchange format, eca.xf 1.0.0-draft.1.

Part of the specification (architecture/contracts/exchange-format/SPEC.md):
it generates and checks the conformance vectors. It is written for clarity,
not speed. Standard library only.

    decode_stream(b: bytes) -> list[dict]          diagnostic form, SPEC.md App. A
    encode_stream(msgs: list[dict]) -> bytes        inverse, canonical
    negotiate(hello_i: dict, hello_r: dict) -> dict selection function, SPEC.md sec 8
"""
from __future__ import annotations

import hashlib
import math
import struct

REVISION = "1.0.0-draft.2"


class XFError(Exception):
    def __init__(self, code: str, detail: str = "", offset: int | None = None):
        super().__init__(f"{code}: {detail} @ {offset}")
        self.code, self.detail, self.offset = code, detail, offset


ERROR_CODES = {
    "E_TRUNCATED": 1, "E_NONCANONICAL_VARINT": 2, "E_VARINT_OVERFLOW": 3,
    "E_UNKNOWN_CRITICAL": 4, "E_VERSION": 5, "E_ORDER": 6, "E_DUPLICATE": 7,
    "E_MISSING": 8, "E_UNEXPECTED": 9, "E_LENGTH": 10, "E_SHAPE": 11,
    "E_DOMAIN": 12, "E_REF": 13, "E_DIGEST": 14, "E_UTF8": 15, "E_FIRST": 16,
    "E_NO_COMMON": 17, "E_DOWNGRADE": 18, "E_LIMIT": 19,
}

# ---------------------------------------------------------------- registry --
# type number = id*4 + flags; bit0 = 1: safe-to-ignore; bit1 = 1: copy-safe.
T = dict(
    HELLO=0x04, SELECT=0x08, VALUE=0x0C, DEFS=0x10, ERROR=0x14, OFFER=0x18,
    CHOICE=0x1C, REPR=0x20, REPR_REF=0x24, BOUND=0x28, PROV=0x2C, PROV_REF=0x30,
    DATA=0x34, DIGEST=0x38, NOTE=0x3F, AUTH=0x40, AFFINE=0x44, INPUTS=0x48,
    EVIDENCE=0x4D, SEED=0x51, VERIFIED=0x55,
)
NAME = {v: k for k, v in T.items()}


def is_ignorable(t: int) -> bool:
    return t & 1 == 1


def is_copy_safe(t: int) -> bool:
    return t & 3 == 3


# parent -> (allowed child types, required groups, repeatable)
# A required group is a set of types of which exactly one must be present.
CHILDREN = {
    "STREAM": ({T["HELLO"], T["SELECT"], T["VALUE"], T["DEFS"], T["ERROR"]}, [], set()),
    T["HELLO"]: ({T["OFFER"], T["NOTE"]}, [{T["OFFER"]}], {T["OFFER"]}),
    T["SELECT"]: ({T["CHOICE"], T["AUTH"], T["NOTE"]}, [{T["CHOICE"]}], {T["CHOICE"]}),
    T["VALUE"]: (
        {T["REPR"], T["REPR_REF"], T["BOUND"], T["PROV"], T["PROV_REF"], T["DATA"], T["DIGEST"], T["NOTE"]},
        [{T["REPR"], T["REPR_REF"]}, {T["BOUND"]}, {T["PROV"], T["PROV_REF"]}, {T["DATA"]}],
        set(),
    ),
    T["DEFS"]: ({T["REPR"], T["PROV"], T["NOTE"]}, [], {T["REPR"], T["PROV"]}),
    T["ERROR"]: ({T["NOTE"]}, [], set()),
    T["REPR"]: ({T["AFFINE"], T["NOTE"]}, [], set()),
    T["BOUND"]: ({T["EVIDENCE"], T["NOTE"]}, [], {T["EVIDENCE"]}),
    T["PROV"]: ({T["INPUTS"], T["SEED"], T["VERIFIED"], T["NOTE"]}, [], set()),
    T["OFFER"]: ({T["NOTE"]}, [], set()),
    T["CHOICE"]: ({T["NOTE"]}, [], set()),
    T["AFFINE"]: ({T["NOTE"]}, [], set()),
    T["INPUTS"]: ({T["NOTE"]}, [], set()),
    T["AUTH"]: ({T["NOTE"]}, [], set()),
    T["DIGEST"]: ({T["NOTE"]}, [], set()),
    T["REPR_REF"]: ({T["NOTE"]}, [], set()),
    T["PROV_REF"]: ({T["NOTE"]}, [], set()),
    T["VERIFIED"]: ({T["NOTE"]}, [], set()),
}
BLOBS = {T["DATA"], T["NOTE"], T["SEED"], T["EVIDENCE"]}
KNOWN_VERSIONS = {t: {1} for t in T.values()}

ETYPES = {  # code: (name, size in bytes or None for packed, struct fmt, kind)
    1: ("f64", 8, "<d", "float"), 2: ("f32", 4, "<f", "float"), 3: ("f16", 2, "<e", "float"),
    4: ("bf16", 2, None, "float"),
    5: ("i8", 1, "<b", "int"), 6: ("i16", 2, "<h", "int"), 7: ("i32", 4, "<i", "int"), 8: ("i64", 8, "<q", "int"),
    9: ("u8", 1, "<B", "int"), 10: ("u16", 2, "<H", "int"), 11: ("u32", 4, "<I", "int"), 12: ("u64", 8, "<Q", "int"),
    13: ("trit5", None, None, "trit"),
}
ETYPE_CODE = {v[0]: k for k, v in ETYPES.items()}
MTYPES = {1: ("f64", 8), 2: ("f32", 4), 3: ("f16", 2), 4: ("e8", 1)}
MTYPE_CODE = {v[0]: k for k, v in MTYPES.items()}
STYPES = {1: ("f64", 8), 2: ("f32", 4), 3: ("f16", 2)}
STYPE_CODE = {v[0]: k for k, v in STYPES.items()}
KINDS = ["exact", "abs", "rel", "prob.abs", "prob.rel", "dist.moments", "unknown"]
SENSES = ["forward", "backward"]
DERIVS = ["claimed", "modelled", "measured", "certified"]
NORMS = ["max", "l1", "l2"]
GRANS = {0: "tensor", 1: "element", 2: "block"}
GRAN_CODE = {v: k for k, v in GRANS.items()}
SCOPES = ["joint", "each"]
FAMILIES = ["any", "gaussian"]
CORRS = ["any", "independent"]
ROLES = ["initiator", "responder", "file"]
ORIGINS = ["program-input", "engine-output", "verifier-output", "fallback-output", "conversion"]
VERDICTS = ["pass", "fail"]

# What this decoder reads. It writes only draft.2, but keeps reading draft.1
# file and session streams: archival readability (meta-architecture rule M2).
SUPPORTED = {"eca.xf": [{"major": 1, "label": "draft.1"}, {"major": 1, "label": "draft.2"}]}

LIMIT_RANK = 32  # also bounds block rank (draft.2)
LIMIT_ELEMS = 2**48

# ----------------------------------------------------------------- uvarint --


def enc_uv(n: int) -> bytes:
    if n < 0 or n >= 2**64:
        raise ValueError("uvarint out of range")
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def dec_uv(buf: bytes, pos: int, end: int) -> tuple[int, int]:
    start = pos
    val = 0
    shift = 0
    while True:
        if pos >= end:
            raise XFError("E_TRUNCATED", "uvarint", start)
        b = buf[pos]
        pos += 1
        if shift == 63 and b > 1:
            raise XFError("E_VARINT_OVERFLOW", "uvarint > 2^64-1", start)
        val |= (b & 0x7F) << shift
        if not b & 0x80:
            if b == 0 and pos - start > 1:
                raise XFError("E_NONCANONICAL_VARINT", "trailing zero group", start)
            return val, pos
        shift += 7
        if shift > 63:
            raise XFError("E_VARINT_OVERFLOW", "more than 10 bytes", start)


def enc_str(s: str) -> bytes:
    b = s.encode("utf-8")
    return enc_uv(len(b)) + b


def dec_str(buf, pos, end):
    n, pos = dec_uv(buf, pos, end)
    if pos + n > end:
        raise XFError("E_TRUNCATED", "string", pos)
    raw = bytes(buf[pos:pos + n])
    try:
        s = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise XFError("E_UTF8", "string", pos)
    return s, pos + n


def need(count, size, pos, end, what):
    """Draft.2 rule 4.2: right after reading a count, check that count elements
    of at least `size` bytes each can fit in what remains of the body."""
    if count * size > end - pos:
        raise XFError("E_TRUNCATED", f"{what}: count {count} exceeds remaining bytes", pos)


def take(buf, pos, end, n, what):
    if pos + n > end:
        raise XFError("E_TRUNCATED", what, pos)
    return bytes(buf[pos:pos + n]), pos + n


def enc_record(t: int, ver: int, body: bytes) -> bytes:
    return enc_uv(t) + enc_uv(ver) + enc_uv(len(body)) + body


# --------------------------------------------------------------- magnitudes --


def _bits_to_f(bits: int, fmt: str) -> float:
    return struct.unpack(fmt, struct.pack({"<f": "<I", "<e": "<H"}[fmt], bits))[0]


def round_up_to(x: float, fmt: str) -> bytes:
    """Encode x >= 0 in f32/f16, rounded toward +inf (uncertainty.md Rule 7.2)."""
    ufmt = {"<f": "<I", "<e": "<H"}[fmt]
    try:
        b = struct.pack(fmt, x)
    except OverflowError:
        return struct.pack(fmt, math.inf)
    v = struct.unpack(fmt, b)[0]
    if v < x:
        bits = struct.unpack(ufmt, b)[0] + 1
        b = struct.pack(ufmt, bits)
    return b


def enc_mag(x: float, mt: int) -> bytes:
    if not (x >= 0) or math.copysign(1.0, x) < 0:
        raise ValueError("magnitude must be >= 0, not NaN, not -0")
    if mt == 1:
        return struct.pack("<d", x)
    if mt == 2:
        return round_up_to(x, "<f")
    if mt == 3:
        return round_up_to(x, "<e")
    if mt == 4:
        if x == 0:
            return b"\x00"
        if x == math.inf:
            return b"\xff"
        m, e = math.frexp(x)  # x = m*2^e, 0.5 <= m < 1
        k = e if m != 0.5 else e - 1  # ceil(log2 x)
        code = max(1, k + 127)
        return bytes([255 if code > 254 else code])
    raise ValueError("mtype")


MAX_SAFE = 2**53 - 1


def _I(n: int):
    """Diagnostic form of an integer: a JSON number up to 2^53-1, else a decimal string."""
    return n if n <= MAX_SAFE else str(n)


def _N(x) -> int:
    """Inverse of _I for the encoder."""
    return int(x)


def _diag(x: float):
    """Diagnostic form of a magnitude: +inf is the string "inf" (JSON has no inf)."""
    return "inf" if x == math.inf else x


def dec_mag(raw: bytes, mt: int, off: int) -> float:
    if mt == 4:
        k = raw[0]
        return 0.0 if k == 0 else (math.inf if k == 255 else math.ldexp(1.0, k - 127))
    fmt = {1: "<d", 2: "<f", 3: "<e"}[mt]
    v = struct.unpack(fmt, raw)[0]
    if math.isnan(v) or math.copysign(1.0, v) < 0:
        raise XFError("E_DOMAIN", "magnitude NaN or negative", off)
    return v


# --------------------------------------------------------------- shapes --


def elem_count(dims) -> int:
    n = 1
    for d in dims:
        n *= int(d)
    return n


def granule_count(gran: str, dims, bdims) -> int:
    if gran == "tensor":
        return 1
    if gran == "element":
        return elem_count(dims)
    c = 1
    for d, b in zip(dims, bdims):
        d, b = int(d), int(b)
        c *= -(-d // b) if d else 0
    return c


def data_size(etype: int, dims) -> int:
    name, size, _, _ = ETYPES[etype]
    n = elem_count(dims)
    if name == "trit5":
        return -(-n // 5)
    return n * size


# ----------------------------------------------------------------- decoder --


class Ctx:
    def fork(self):
        """A throw-away context for parsing an ignorable record (it never defines anything)."""
        return self

    def __init__(self):
        self.reprs: list[dict] = []
        self.provs: list[dict] = []
        self.repr_raw: list[bytes] = []  # canonical critical-only REPR encodings
        self.mode: str | None = None  # role of the first HELLO
        self.xf_fixed = False         # eca.xf version in force is known and supported


def read_header(buf, pos, end):
    start = pos
    t, pos = dec_uv(buf, pos, end)
    v, pos = dec_uv(buf, pos, end)
    n, pos = dec_uv(buf, pos, end)
    if pos + n > end:
        raise XFError("E_TRUNCATED", "record body", start)
    return t, v, pos, pos + n, start


def parse_children(buf, pos, end, parent, ctx, depth):
    """Decode a child sequence. Returns (known: list[(t, obj, raw)], unknown: list)."""
    allowed, required, repeatable = CHILDREN[parent]
    out = []
    last_t = -1
    while pos < end:
        t, v, bs, be, start = read_header(buf, pos, end)
        raw = bytes(buf[start:be])
        if t < last_t:
            raise XFError("E_ORDER", f"type {t} after {last_t}", start)
        if t == last_t and t in allowed and t not in repeatable and t != T["NOTE"]:
            raise XFError("E_DUPLICATE", f"type {t}", start)
        last_t = t
        pos = be
        known = t in KNOWN_VERSIONS
        if not known:
            if is_ignorable(t):
                out.append((t, {"t": _I(t), "v": _I(v), "body": bytes(buf[bs:be]).hex()}, raw, False))
                continue
            raise XFError("E_UNKNOWN_CRITICAL", f"type {t}", start)
        if t not in allowed:
            if is_ignorable(t):
                out.append((t, {"t": _I(t), "v": _I(v), "body": bytes(buf[bs:be]).hex()}, raw, False))
                continue
            raise XFError("E_UNEXPECTED", f"{NAME[t]} in {NAME.get(parent, parent)}", start)
        if v not in KNOWN_VERSIONS[t]:
            if is_ignorable(t):
                out.append((t, {"t": _I(t), "v": _I(v), "body": bytes(buf[bs:be]).hex()}, raw, False))
                continue
            raise XFError("E_VERSION", f"{NAME[t]} v{v}", start)
        if is_ignorable(t):
            # Rule 3.8 (draft.2): a known safe-to-ignore record whose body fails
            # any check is skipped like an unknown one, so readers that know
            # the type and readers that do not always agree.
            try:
                obj = parse_body(t, buf, bs, be, ctx.fork(), depth + 1)
            except XFError:
                out.append((t, {"t": _I(t), "v": _I(v), "body": bytes(buf[bs:be]).hex()}, raw, False))
                continue
        else:
            obj = parse_body(t, buf, bs, be, ctx, depth + 1)
        out.append((t, obj, raw, True))
    present = [t for t, _, _, k in out if k]
    for group in required:
        c = sum(1 for t in present if t in group)
        if c == 0:
            raise XFError("E_MISSING", "/".join(NAME[g] for g in sorted(group)), end)
        if c > 1 and not group <= repeatable:
            raise XFError("E_DUPLICATE", "/".join(NAME[g] for g in sorted(group)), end)
    return out


LISTED = {T["NOTE"]: "notes", T["EVIDENCE"]: "evidence"}


def _unknowns(children, listed=(T["NOTE"],)):
    return [o for t, o, _, k in children if not k and t not in listed]


def _listed(children, t):
    """NOTE or EVIDENCE children in wire order: strings for decoded ones,
    {t, v, body} objects for skipped ones of the same type (draft.2, App. A)."""
    out = []
    for tt, o, _, k in children:
        if tt == t:
            out.append(o["text"] if k else o)
    return out


def _get(children, name):
    for t, o, raw, k in children:
        if k and t == T[name]:
            return o, raw
    return None, None


def _all(children, name):
    return [(o, raw) for t, o, raw, k in children if k and t == T[name]]


def _code(val, table, what, off):
    if isinstance(table, dict):
        if val not in table:
            raise XFError("E_DOMAIN", what, off)
        return table[val]
    if val >= len(table):
        raise XFError("E_DOMAIN", what, off)
    return table[val]


def _attach(obj, children, listed=(T["NOTE"],)):
    unk = _unknowns(children, listed)
    notes = _listed(children, T["NOTE"])
    if notes:
        obj["notes"] = notes
    if unk:
        obj["unknown"] = unk
    return obj


def parse_gran(buf, pos, end, off):
    g, pos = dec_uv(buf, pos, end)
    gran = _code(g, GRANS, "granularity", off)
    bdims = None
    if gran == "block":
        br, pos = dec_uv(buf, pos, end)
        need(br, 1, pos, end, "block dims")
        if br > LIMIT_RANK:
            raise XFError("E_LIMIT", "block rank", off)
        bdims = []
        for _ in range(br):
            b, pos = dec_uv(buf, pos, end)
            if b == 0:
                raise XFError("E_DOMAIN", "block dim 0", off)
            bdims.append(b)
    return gran, [_I(b) for b in bdims] if bdims is not None else None, pos


def parse_body(t, buf, bs, be, ctx, depth):
    name = NAME[t]
    if t in BLOBS:
        raw = bytes(buf[bs:be])
        if t == T["NOTE"] or t == T["EVIDENCE"]:
            try:
                return {"t": name, "text": raw.decode("utf-8", errors="strict")}
            except UnicodeDecodeError:
                raise XFError("E_UTF8", name, bs)
        return {"t": name, "hex": raw.hex()}
    pos = bs
    if name == "HELLO":
        role, pos = dec_uv(buf, pos, be)
        role = _code(role, ROLES, "role", bs)
        nonce, pos = take(buf, pos, be, 16, "nonce")
        ch = parse_children(buf, pos, be, t, ctx, depth)
        offers = [o for o, _ in _all(ch, "OFFER")]
        names = [o["contract"] for o in offers]
        if names != sorted(names, key=lambda s: s.encode()) or len(set(names)) != len(names):
            raise XFError("E_ORDER" if len(set(names)) == len(names) else "E_DUPLICATE", "offers", bs)
        return _attach({"t": "HELLO", "role": role, "nonce": nonce.hex(), "offers": offers}, ch)
    if name == "OFFER":
        contract, pos = dec_str(buf, pos, be)
        mn, pos = dec_uv(buf, pos, be)
        n, pos = dec_uv(buf, pos, be)
        if n == 0:
            raise XFError("E_DOMAIN", "empty version list", bs)
        need(n, 2, pos, be, "versions")
        vers = []
        for _ in range(n):
            major, pos = dec_uv(buf, pos, be)
            label, pos = dec_str(buf, pos, be)
            parse_label(label)
            vers.append({"major": _I(major), "label": label})
        keys = [version_key(v) for v in vers]
        for a, b in zip(keys, keys[1:]):
            if not a < b:
                raise XFError("E_ORDER" if a != b else "E_DUPLICATE", "versions", bs)
        ch = parse_children(buf, pos, be, t, ctx, depth)
        return _attach({"contract": contract, "min": _I(mn), "versions": vers}, ch)
    if name == "SELECT":
        tr, pos = take(buf, pos, be, 32, "transcript")
        ch = parse_children(buf, pos, be, t, ctx, depth)
        choices = [o for o, _ in _all(ch, "CHOICE")]
        names = [o["contract"] for o in choices]
        if names != sorted(names, key=lambda s: s.encode()) or len(set(names)) != len(names):
            raise XFError("E_ORDER" if len(set(names)) == len(names) else "E_DUPLICATE", "choices", bs)
        obj = {"t": "SELECT", "transcript": tr.hex(), "choices": choices}
        auth, _ = _get(ch, "AUTH")
        if auth:
            obj["auth"] = auth
        return _attach(obj, ch)
    if name == "CHOICE":
        contract, pos = dec_str(buf, pos, be)
        major, pos = dec_uv(buf, pos, be)
        label, pos = dec_str(buf, pos, be)
        parse_label(label)
        ch = parse_children(buf, pos, be, t, ctx, depth)
        return _attach({"contract": contract, "major": _I(major), "label": label}, ch)
    if name == "AUTH":
        alg, pos = dec_uv(buf, pos, be)
        if alg != 1:
            raise XFError("E_DOMAIN", "auth alg", bs)
        tag, pos = take(buf, pos, be, 32, "auth tag")
        ch = parse_children(buf, pos, be, t, ctx, depth)
        return _attach({"alg": "hmac-sha256", "tag": tag.hex()}, ch)
    if name == "ERROR":
        code, pos = dec_uv(buf, pos, be)
        detail, pos = dec_str(buf, pos, be)
        ch = parse_children(buf, pos, be, t, ctx, depth)
        return _attach({"t": "ERROR", "code": _I(code), "detail": detail}, ch)
    if name == "DEFS":
        ch = parse_children(buf, pos, be, t, ctx, depth)
        defs = []
        for tt, o, raw, k in ch:
            if not k or tt == T["NOTE"]:
                continue
            if tt == T["REPR"]:
                ctx.reprs.append(o)
                ctx.repr_raw.append(canonical_repr_bytes(o))
            else:
                ctx.provs.append(o)
            defs.append(o)
        return _attach({"t": "DEFS", "defs": defs}, ch)
    if name == "REPR":
        et, pos = dec_uv(buf, pos, be)
        if et not in ETYPES:
            raise XFError("E_DOMAIN", "etype", bs)
        rank, pos = dec_uv(buf, pos, be)
        need(rank, 1, pos, be, "dims")
        if rank > LIMIT_RANK:
            raise XFError("E_LIMIT", "rank", bs)
        dims = []
        for _ in range(rank):
            d, pos = dec_uv(buf, pos, be)
            dims.append(d)
        if elem_count(dims) > LIMIT_ELEMS:
            raise XFError("E_LIMIT", "elements", bs)
        ch = parse_children(buf, pos, be, t, ctx, depth)
        obj = {"t": "REPR", "etype": ETYPES[et][0], "dims": [_I(d) for d in dims]}
        aff, _ = _get(ch, "AFFINE")
        if aff:
            if ETYPES[et][3] == "float":
                raise XFError("E_DOMAIN", "affine on float etype", bs)
            if aff["gran"] == "block" and len(aff["block"]) != rank:
                raise XFError("E_SHAPE", "affine block rank", bs)
            if len(aff["scales"]) != granule_count(aff["gran"], dims, aff.get("block")):
                raise XFError("E_SHAPE", "affine scale count", bs)
            obj["affine"] = aff
        return _attach(obj, ch)
    if name == "AFFINE":
        st, pos = dec_uv(buf, pos, be)
        sname, ssize = _code(st, STYPES, "stype", bs)
        gran, bdims, pos = parse_gran(buf, pos, be, bs)
        if gran == "element":
            raise XFError("E_DOMAIN", "affine granularity element", bs)
        cnt, pos = dec_uv(buf, pos, be)
        need(cnt, ssize, pos, be, "scales")
        scales = []
        for _ in range(cnt):
            raw, pos = take(buf, pos, be, ssize, "scales")
            v = struct.unpack({"f64": "<d", "f32": "<f", "f16": "<e"}[sname], raw)[0]
            if not math.isfinite(v):
                raise XFError("E_DOMAIN", "scale not finite", bs)
            scales.append(v)
        ch = parse_children(buf, pos, be, t, ctx, depth)
        obj = {"stype": sname, "gran": gran, "scales": scales}
        if bdims is not None:
            obj["block"] = bdims
        return _attach(obj, ch)
    if name in ("REPR_REF", "PROV_REF"):
        idx, pos = dec_uv(buf, pos, be)
        ch = parse_children(buf, pos, be, t, ctx, depth)
        return _attach({"index": _I(idx)}, ch)
    if name == "BOUND":
        k, pos = dec_uv(buf, pos, be)
        kind = _code(k, KINDS, "kind", bs)
        s, pos = dec_uv(buf, pos, be)
        sense = _code(s, SENSES, "sense", bs)
        d, pos = dec_uv(buf, pos, be)
        der = _code(d, DERIVS, "derivation", bs)
        obj = {"kind": kind, "sense": sense, "derivation": der}
        if kind not in ("exact", "unknown"):
            nm, pos = dec_uv(buf, pos, be)
            obj["norm"] = _code(nm, NORMS, "norm", bs)
            gran, bdims, pos = parse_gran(buf, pos, be, bs)
            obj["gran"] = gran
            if bdims is not None:
                obj["block"] = bdims
            mt, pos = dec_uv(buf, pos, be)
            mname, msize = _code(mt, MTYPES, "mtype", bs)
            obj["mtype"] = mname
            cnt, pos = dec_uv(buf, pos, be)
            need(cnt, msize * (2 if kind == "dist.moments" else 1), pos, be, "magnitudes")
            mags = []
            for _ in range(cnt):
                raw, pos = take(buf, pos, be, msize, "magnitudes")
                mags.append(_diag(dec_mag(raw, mt, pos)))
            obj["eps"] = mags
            if kind in ("prob.abs", "prob.rel"):
                raw, pos = take(buf, pos, be, 8, "delta")
                delta = struct.unpack("<d", raw)[0]
                if not (0.0 <= delta <= 1.0) or math.copysign(1.0, delta) < 0:
                    raise XFError("E_DOMAIN", "delta", bs)
                obj["delta"] = delta
                sc, pos = dec_uv(buf, pos, be)
                obj["scope"] = _code(sc, SCOPES, "scope", bs)
            if kind == "dist.moments":
                if obj["norm"] != "max":
                    raise XFError("E_DOMAIN", "dist.moments norm", bs)
                fa, pos = dec_uv(buf, pos, be)
                obj["family"] = _code(fa, FAMILIES, "family", bs)
                co, pos = dec_uv(buf, pos, be)
                obj["corr"] = _code(co, CORRS, "corr", bs)
                sig = []
                for _ in range(cnt):
                    raw, pos = take(buf, pos, be, msize, "sigmas")
                    sig.append(_diag(dec_mag(raw, mt, pos)))
                obj["mu"] = obj.pop("eps")
                obj["sigma"] = sig
        if sense == "backward" and kind not in ("abs", "prob.abs"):
            raise XFError("E_DOMAIN", "backward sense needs abs or prob.abs", bs)
        ch = parse_children(buf, pos, be, t, ctx, depth)
        ev = _listed(ch, T["EVIDENCE"])
        if ev:
            obj["evidence"] = ev
        return _attach(obj, ch, listed=(T["NOTE"], T["EVIDENCE"]))
    if name == "PROV":
        o, pos = dec_uv(buf, pos, be)
        origin = _code(o, ORIGINS, "origin", bs)
        producer, pos = take(buf, pos, be, 16, "producer")
        op, pos = dec_str(buf, pos, be)
        ch = parse_children(buf, pos, be, t, ctx, depth)
        obj = {"t": "PROV", "origin": origin, "producer": producer.hex(), "op": op}
        inp, _ = _get(ch, "INPUTS")
        if inp:
            obj["inputs"] = inp
        seed, _ = _get(ch, "SEED")
        if seed:
            obj["seed"] = seed["hex"]
        ver, _ = _get(ch, "VERIFIED")
        if ver:
            obj["verified"] = ver
        return _attach(obj, ch)
    if name == "INPUTS":
        n, pos = dec_uv(buf, pos, be)
        need(n, 32, pos, be, "input digests")
        ds = []
        for _ in range(n):
            raw, pos = take(buf, pos, be, 32, "input digest")
            ds.append(raw.hex())
        ch = parse_children(buf, pos, be, t, ctx, depth)
        return _attach({"digests": ds}, ch)
    if name == "VERIFIED":
        vid, pos = take(buf, pos, be, 16, "verifier id")
        vd, pos = dec_uv(buf, pos, be)
        ch = parse_children(buf, pos, be, t, ctx, depth)
        return _attach({"verifier": vid.hex(), "verdict": _code(vd, VERDICTS, "verdict", bs)}, ch)
    if name == "DIGEST":
        alg, pos = dec_uv(buf, pos, be)
        if alg != 1:
            raise XFError("E_DOMAIN", "digest alg", bs)
        dg, pos = take(buf, pos, be, 32, "digest")
        ch = parse_children(buf, pos, be, t, ctx, depth)
        return _attach({"alg": "sha256", "hex": dg.hex()}, ch)
    if name == "VALUE":
        return parse_value(buf, bs, be, ctx, depth)
    raise AssertionError(name)


def parse_value(buf, bs, be, ctx, depth):
    ch = parse_children(buf, bs, be, T["VALUE"], ctx, depth)
    obj = {"t": "VALUE"}
    rep, rep_raw = _get(ch, "REPR")
    rref, _ = _get(ch, "REPR_REF")
    if rref is not None:
        if int(rref["index"]) >= len(ctx.reprs):
            raise XFError("E_REF", "repr index", bs)
        rep = ctx.reprs[int(rref["index"])]
        canon = ctx.repr_raw[int(rref["index"])]
        obj["repr_ref"] = rref
    else:
        canon = canonical_repr_bytes(rep)
        obj["repr"] = rep
    pv, _ = _get(ch, "PROV")
    pref, _ = _get(ch, "PROV_REF")
    if pref is not None:
        if int(pref["index"]) >= len(ctx.provs):
            raise XFError("E_REF", "prov index", bs)
        prov = ctx.provs[int(pref["index"])]
        obj["prov_ref"] = pref
    else:
        prov = pv
        obj["prov"] = pv
    bound, _ = _get(ch, "BOUND")
    obj["bound"] = bound
    data, data_raw = _get(ch, "DATA")
    raw = bytes.fromhex(data["hex"])
    et = ETYPE_CODE[rep["etype"]]
    if len(raw) != data_size(et, rep["dims"]):
        raise XFError("E_LENGTH", "data length", bs)
    if rep["etype"] == "trit5":
        n = elem_count(rep["dims"])
        for i, b in enumerate(raw):
            if b >= 243:
                raise XFError("E_DOMAIN", "trit5 byte >= 243", bs)
            if i == len(raw) - 1 and n % 5:
                digits = trit_digits(b)
                if any(dg != 1 for dg in digits[n % 5:]):
                    raise XFError("E_DOMAIN", "trit5 padding not zero trits", bs)
    if bound["kind"] not in ("exact", "unknown"):
        if bound["sense"] == "backward":
            if prov.get("op") != "linalg.solve" or bound["gran"] != "tensor":
                raise XFError("E_DOMAIN", "backward sense only for linalg.solve, tensor", bs)
            if len(bound["eps"]) != 2:
                raise XFError("E_SHAPE", "backward solve bound needs 2 magnitudes", bs)
        else:
            if bound["gran"] == "block" and len(bound["block"]) != len(rep["dims"]):
                raise XFError("E_SHAPE", "bound block rank", bs)
            cnt = len(bound["eps"] if "eps" in bound else bound["mu"])
            if cnt != granule_count(bound["gran"], rep["dims"], bound.get("block")):
                raise XFError("E_SHAPE", "bound magnitude count", bs)
    obj["data"] = data["hex"]
    dg, _ = _get(ch, "DIGEST")
    if dg:
        want = hashlib.sha256(canon + data_raw).hexdigest()
        if dg["hex"] != want:
            raise XFError("E_DIGEST", "value digest", bs)
        obj["digest"] = dg
    return _attach(obj, ch)


def trit_digits(b: int) -> list[int]:
    """Base-3 digits of a trit5 byte, first (most significant) first."""
    ds = []
    for _ in range(5):
        ds.append(b % 3)
        b //= 3
    return ds[::-1]


def check_supported(entries, where, off):
    """The stream's eca.xf version must be one this decoder reads (SPEC 8.5)."""
    if len(entries) != 1:
        raise XFError("E_NO_COMMON", f"{where}: no eca.xf entry", off)
    e = entries[0]
    vers = e["versions"] if where == "file" else [{"major": e["major"], "label": e["label"]}]
    if len(vers) != 1:
        raise XFError("E_DOMAIN", "a file stream declares exactly one eca.xf version", off)
    if vers[0] not in SUPPORTED["eca.xf"]:
        raise XFError("E_NO_COMMON", f"{where}: eca.xf {vers[0]} not supported", off)


def decode_stream(b: bytes) -> list[dict]:
    ctx = Ctx()
    buf = memoryview(b)
    pos, end = 0, len(b)
    msgs = []
    first = True
    if end == 0:
        raise XFError("E_FIRST", "empty stream", 0)
    seen_select = False
    while pos < end:
        t, v, bs, be, start = read_header(buf, pos, end)
        pos = be
        if first:
            if t != T["HELLO"]:
                raise XFError("E_FIRST", "stream must start with HELLO", start)
        known = t in KNOWN_VERSIONS
        if not known or t not in CHILDREN["STREAM"][0]:
            if is_ignorable(t):
                msgs.append({"t": _I(t), "v": _I(v), "body": bytes(buf[bs:be]).hex()})
                first = False
                continue
            raise XFError("E_UNKNOWN_CRITICAL" if not known else "E_UNEXPECTED", f"type {t}", start)
        if v not in KNOWN_VERSIONS[t]:
            if is_ignorable(t):
                msgs.append({"t": _I(t), "v": _I(v), "body": bytes(buf[bs:be]).hex()})
                continue
            raise XFError("E_VERSION", f"{NAME[t]} v{v}", start)
        # positional rules: after the header and version decision, before the body
        if t in (T["VALUE"], T["DEFS"]) and not ctx.xf_fixed:
            raise XFError("E_UNEXPECTED", "value before the eca.xf version is fixed", start)
        if t == T["HELLO"] and not first:
            raise XFError("E_UNEXPECTED", "second HELLO", start)
        if t == T["SELECT"] and (ctx.mode == "file" or seen_select):
            raise XFError("E_UNEXPECTED", "SELECT in a file stream, or a second SELECT", start)
        obj = parse_body(t, buf, bs, be, ctx, 1)
        # content rules: after the record is fully decoded
        if t == T["HELLO"]:
            ctx.mode = obj["role"]
            if ctx.mode == "file":
                check_supported([o for o in obj["offers"] if o["contract"] == "eca.xf"], "file", start)
                ctx.xf_fixed = True
        if t == T["SELECT"]:
            seen_select = True
            check_supported([c for c in obj["choices"] if c["contract"] == "eca.xf"], "select", start)
            ctx.xf_fixed = True
        first = False
        msgs.append(obj)
    return msgs


# ----------------------------------------------------------------- encoder --


def parse_label(label: str):
    """'' (adopted) or 'draft.N', N a decimal >= 1 without leading zeros."""
    if label == "":
        return None
    if label.startswith("draft."):
        n = label[6:]
        if n.isascii() and n.isdigit() and n[0] != "0" and len(n) <= 10 and int(n) <= 2**32 - 1:
            return int(n)
    raise XFError("E_DOMAIN", f"version label {label!r}")


def version_key(v: dict):
    """Total order on versions: by major; within a major every draft precedes
    the adopted version; drafts by number."""
    n = parse_label(v["label"])
    return (int(v["major"]), 1 if n is None else 0, 0 if n is None else n)


def canonical_repr_bytes(rep: dict) -> bytes:
    """REPR re-encoded with ignorable children removed (digest input, sec 6.6)."""
    return enc_repr(rep, critical_only=True)


def _enc_listed(item, t):
    if isinstance(item, str):
        return enc_record(t, 1, item.encode())
    return enc_record(_N(item["t"]), _N(item["v"]), bytes.fromhex(item["body"]))


def enc_children(parts: list[tuple[int, bytes]], obj: dict, extra_unknown=True) -> bytes:
    if extra_unknown:
        for n in obj.get("notes", []):
            parts.append((T["NOTE"], _enc_listed(n, T["NOTE"])))
        for u in obj.get("unknown", []):
            parts.append((_N(u["t"]), enc_record(_N(u["t"]), _N(u["v"]), bytes.fromhex(u["body"]))))
    parts.sort(key=lambda p: p[0])  # stable: repeatables keep their order
    return b"".join(p[1] for p in parts)


def enc_gran(obj) -> bytes:
    b = enc_uv(GRAN_CODE[obj["gran"]])
    if obj["gran"] == "block":
        b += enc_uv(len(obj["block"])) + b"".join(enc_uv(_N(x)) for x in obj["block"])
    return b


def enc_repr(rep: dict, critical_only=False) -> bytes:
    body = enc_uv(ETYPE_CODE[rep["etype"]]) + enc_uv(len(rep["dims"])) + b"".join(enc_uv(_N(d)) for d in rep["dims"])
    parts = []
    if "affine" in rep:
        a = rep["affine"]
        sc = STYPE_CODE[a["stype"]]
        fmt = {1: "<d", 2: "<f", 3: "<e"}[sc]
        ab = enc_uv(sc) + enc_gran(a) + enc_uv(len(a["scales"])) + b"".join(struct.pack(fmt, s) for s in a["scales"])
        ab += enc_children([], a, not critical_only)
        parts.append((T["AFFINE"], enc_record(T["AFFINE"], 1, ab)))
    body += enc_children(parts, rep, not critical_only)
    return enc_record(T["REPR"], 1, body)


def enc_bound(bd: dict) -> bytes:
    body = enc_uv(KINDS.index(bd["kind"])) + enc_uv(SENSES.index(bd["sense"])) + enc_uv(DERIVS.index(bd["derivation"]))
    if bd["kind"] not in ("exact", "unknown"):
        mt = MTYPE_CODE[bd["mtype"]]
        mags = bd["mu"] if bd["kind"] == "dist.moments" else bd["eps"]
        body += enc_uv(NORMS.index(bd["norm"])) + enc_gran(bd) + enc_uv(mt) + enc_uv(len(mags))
        body += b"".join(enc_mag(_num(x), mt) for x in mags)
        if bd["kind"] in ("prob.abs", "prob.rel"):
            body += struct.pack("<d", bd["delta"]) + enc_uv(SCOPES.index(bd["scope"]))
        if bd["kind"] == "dist.moments":
            body += enc_uv(FAMILIES.index(bd["family"])) + enc_uv(CORRS.index(bd["corr"]))
            body += b"".join(enc_mag(_num(x), mt) for x in bd["sigma"])
    parts = [(T["EVIDENCE"], _enc_listed(e, T["EVIDENCE"])) for e in bd.get("evidence", [])]
    body += enc_children(parts, bd)
    return enc_record(T["BOUND"], 1, body)


def _num(x):
    return math.inf if x == "inf" else float(x)


def enc_prov(pv: dict) -> bytes:
    body = enc_uv(ORIGINS.index(pv["origin"])) + bytes.fromhex(pv["producer"]) + enc_str(pv["op"])
    parts = []
    if "inputs" in pv:
        inp = pv["inputs"]
        ib = enc_uv(len(inp["digests"])) + b"".join(bytes.fromhex(d) for d in inp["digests"]) + enc_children([], inp)
        parts.append((T["INPUTS"], enc_record(T["INPUTS"], 1, ib)))
    if "seed" in pv:
        parts.append((T["SEED"], enc_record(T["SEED"], 1, bytes.fromhex(pv["seed"]))))
    if "verified" in pv:
        v = pv["verified"]
        vb = bytes.fromhex(v["verifier"]) + enc_uv(VERDICTS.index(v["verdict"])) + enc_children([], v)
        parts.append((T["VERIFIED"], enc_record(T["VERIFIED"], 1, vb)))
    body += enc_children(parts, pv)
    return enc_record(T["PROV"], 1, body)


def enc_value(val: dict, ctx_reprs: list[dict]) -> bytes:
    parts = []
    if "repr" in val:
        rb = enc_repr(val["repr"])
        parts.append((T["REPR"], rb))
        canon = canonical_repr_bytes(val["repr"])
    else:
        rr = val["repr_ref"]
        parts.append((T["REPR_REF"], enc_record(T["REPR_REF"], 1, enc_uv(_N(rr["index"])) + enc_children([], rr))))
        canon = canonical_repr_bytes(ctx_reprs[rr["index"]])
    parts.append((T["BOUND"], enc_bound(val["bound"])))
    if "prov" in val:
        parts.append((T["PROV"], enc_prov(val["prov"])))
    else:
        pr = val["prov_ref"]
        parts.append((T["PROV_REF"], enc_record(T["PROV_REF"], 1, enc_uv(_N(pr["index"])) + enc_children([], pr))))
    data_rec = enc_record(T["DATA"], 1, bytes.fromhex(val["data"]))
    parts.append((T["DATA"], data_rec))
    if "digest" in val:
        dg = val["digest"]
        hx = hashlib.sha256(canon + data_rec).hexdigest() if dg["hex"] == "auto" else dg["hex"]
        parts.append((T["DIGEST"], enc_record(T["DIGEST"], 1, enc_uv(1) + bytes.fromhex(hx) + enc_children([], dg))))
    return enc_record(T["VALUE"], 1, enc_children(parts, val))


def enc_message(m: dict, reprs: list[dict]) -> bytes:
    t = m.get("t")
    if isinstance(t, int) or (isinstance(t, str) and t.isdigit()):
        return enc_record(_N(t), _N(m["v"]), bytes.fromhex(m["body"]))
    if t == "HELLO":
        body = enc_uv(ROLES.index(m["role"])) + bytes.fromhex(m["nonce"])
        parts = []
        for o in m["offers"]:
            ob = enc_str(o["contract"]) + enc_uv(_N(o["min"])) + enc_uv(len(o["versions"]))
            ob += b"".join(enc_uv(_N(v["major"])) + enc_str(v["label"]) for v in o["versions"])
            ob += enc_children([], o)
            parts.append((T["OFFER"], enc_record(T["OFFER"], 1, ob)))
        return enc_record(T["HELLO"], 1, body + enc_children(parts, m))
    if t == "SELECT":
        body = bytes.fromhex(m["transcript"])
        parts = []
        for c in m["choices"]:
            cb = enc_str(c["contract"]) + enc_uv(_N(c["major"])) + enc_str(c["label"]) + enc_children([], c)
            parts.append((T["CHOICE"], enc_record(T["CHOICE"], 1, cb)))
        if "auth" in m:
            ab = enc_uv(1) + bytes.fromhex(m["auth"]["tag"]) + enc_children([], m["auth"])
            parts.append((T["AUTH"], enc_record(T["AUTH"], 1, ab)))
        return enc_record(T["SELECT"], 1, body + enc_children(parts, m))
    if t == "DEFS":
        parts = []
        for d in m["defs"]:
            if d.get("t") == "REPR":
                parts.append((T["REPR"], enc_repr(d)))
                reprs.append(d)
            else:
                parts.append((T["PROV"], enc_prov(d)))
        return enc_record(T["DEFS"], 1, enc_children(parts, m))
    if t == "VALUE":
        return enc_value(m, reprs)
    if t == "ERROR":
        body = enc_uv(_N(m["code"])) + enc_str(m["detail"])
        return enc_record(T["ERROR"], 1, body + enc_children([], m))
    raise ValueError(t)


def encode_stream(msgs: list[dict]) -> bytes:
    reprs: list[dict] = []
    return b"".join(enc_message(m, reprs) for m in msgs)


# ------------------------------------------------------------- negotiation --


def select(offer_i: dict, offer_r: dict):
    """Selection function for one contract (SPEC.md sec 8.2)."""
    floor = max(int(offer_i["min"]), int(offer_r["min"]))
    ki = {version_key(v): v for v in offer_i["versions"]}
    kr = {version_key(v): v for v in offer_r["versions"]}
    common = [k for k in ki if k in kr and k[0] >= floor]
    if not common:
        return None
    # the greatest common version under version_key's total order
    best = max(common)
    v = ki[best]
    return {"major": v["major"], "label": v["label"]}  # diagnostic form (_I) kept


def transcript_hash(hello_i_bytes: bytes, hello_r_bytes: bytes) -> str:
    return hashlib.sha256(hello_i_bytes + hello_r_bytes).hexdigest()


def negotiate(hello_i: dict, hello_r: dict) -> list[dict]:
    """Choices for every contract the initiator offers; raises E_NO_COMMON."""
    rmap = {o["contract"]: o for o in hello_r["offers"]}
    out = []
    for oi in hello_i["offers"]:
        orr = rmap.get(oi["contract"])
        ch = select(oi, orr) if orr else None
        if ch is None:
            raise XFError("E_NO_COMMON", oi["contract"])
        out.append({"contract": oi["contract"], **ch})
    return out


def decode_message(b: bytes) -> dict:
    """Decode one top-level record without stream-state rules (negotiation tests)."""
    t, v, bs, be, start = read_header(memoryview(b), 0, len(b))
    if be != len(b):
        raise XFError("E_TRUNCATED", "extra bytes after message", be)
    if t not in KNOWN_VERSIONS or v not in KNOWN_VERSIONS[t]:
        raise XFError("E_UNKNOWN_CRITICAL" if t not in KNOWN_VERSIONS else "E_VERSION", str(t), 0)
    return parse_body(t, memoryview(b), bs, be, Ctx(), 1)


def check_select(hello_i_bytes: bytes, hello_r_bytes: bytes, select_msg: dict) -> None:
    """Initiator's check of the responder's SELECT (SPEC.md sec 8.3)."""
    hi = decode_message(hello_i_bytes)
    hr = decode_message(hello_r_bytes)
    if hi["role"] != "initiator" or hr["role"] != "responder":
        raise XFError("E_DOMAIN", "roles")
    if select_msg["transcript"] != transcript_hash(hello_i_bytes, hello_r_bytes):
        raise XFError("E_DOWNGRADE", "transcript mismatch")
    want = negotiate(hi, hr)
    got = [{k: c[k] for k in ("contract", "major", "label")} for c in select_msg["choices"]]
    if got != want:
        raise XFError("E_DOWNGRADE", f"selection {got} != {want}")
