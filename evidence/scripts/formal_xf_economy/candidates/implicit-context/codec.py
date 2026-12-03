"""eca.xf economy candidate "implicit-context" (ICX): stream-scoped contexts.

A CONTEXT record establishes, once per epoch, tables of representations,
provenance templates, bound templates and external digests. A CVALUE then
carries only what differs from table entry 0 of each table (the defaults),
its per-value residue (magnitudes the template does not fix, lineage as
back-references, seed, attestations) and its data. SEALs close the epoch
with a hash chain. Every CVALUE expands to exactly one draft.2 VALUE; digests,
requirement checks and verifiers operate on that expansion. DESIGN.md is the
normative text; this file is its executable form.

Records added (ids unassigned in draft.2; none is GREASE 31+64k):
  0x58 CONTEXT id 22 must-understand top level
  0x5C CVALUE  id 23 must-understand top level
  0x60 BTPL    id 24 must-understand child of CONTEXT
  0x64 SEAL    id 25 must-understand top level
Standard library only.
"""
from __future__ import annotations

import hashlib
import math
import os
import struct
import sys
from collections import deque

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(_HERE, *[".."] * 5, "architecture", "contracts", "exchange-format", "ref")))
import xf  # noqa: E402
from xf import T, XFError, dec_uv, enc_record, enc_uv, need, read_header, take  # noqa: E402

NAME = "implicit-context"

CONTEXT, CVALUE, BTPL, SEAL = 0x58, 0x5C, 0x60, 0x64
NEWT = {CONTEXT: "CONTEXT", CVALUE: "CVALUE", BTPL: "BTPL", SEAL: "SEAL"}
KNOWN = set(xf.KNOWN_VERSIONS) | set(NEWT)
TOP = {T["HELLO"], T["SELECT"], T["VALUE"], T["DEFS"], T["ERROR"], CONTEXT, CVALUE, SEAL}
ICX = "eca.xf.icx"
ICX_V = {"major": 1, "label": "draft.1"}
ERROR_CODES = {**xf.ERROR_CODES, "E_CONTEXT": 20}
F_R, F_B, F_P, F_I, F_X = 1, 2, 4, 8, 16
CONST, PERVAL, RULE = 0, 1, 2
FRESH, EXTEND = 0, 1
TAGBYTES = (0, 1, 2, 4)
MAX_WINDOW = 1 << 20          # reader limit (E_LIMIT beyond)
SEAL_SHA256 = 1
DH, DC, DT, DS = b"eca.xf.icx/hello", b"eca.xf.icx/cid", b"eca.xf.icx/tag", b"eca.xf.icx/seal"
INF = math.inf
MSIZE = {1: 8, 2: 4, 3: 2, 4: 1}
MFMT = {1: "d", 2: "f", 3: "e"}
E8 = [0.0] + [math.ldexp(1.0, k - 127) for k in range(1, 255)] + [INF]
NOMAG = ("exact", "unknown")
PROB = ("prob.abs", "prob.rel")
DIST = "dist.moments"

# encoder policy defaults (the canonical policy of DESIGN.md sec 6)
TAG, BATCH, WINDOW, FIT_SAMPLES, FIT_MIN = 1, 1024, 65535, 4096, 32



def hello_bytes(nonce="00" * 16):
    """File-stream HELLO offering eca.xf draft.2 and eca.xf.icx draft.1. A random nonce makes the
    context chain, and so every tag, specific to this stream (DESIGN.md sec 5)."""
    return xf.enc_message({"t": "HELLO", "role": "file", "nonce": nonce, "offers": [
        {"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.2"}]},
        {"contract": ICX, "min": 1, "versions": [ICX_V]}]}, [])


def ign(t):
    return t & 1 == 1


def sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(p)
    return h.digest()


def num(x):
    return INF if x == "inf" else float(x)


def diag(xs):
    return ["inf" if x == INF else x for x in xs]


# ------------------------------------------------------------ magnitudes --

def e8code(y):
    if y == 0:
        return 0
    if y == INF:
        return 255
    m, e = math.frexp(y)
    c = (e if m != 0.5 else e - 1) + 127
    return 1 if c < 1 else (255 if c > 254 else c)


def menc(ys, mt):
    """Magnitudes (floats >= 0) -> canonical bytes of mtype mt, rounded up (SPEC 6.4)."""
    n = len(ys)
    if mt == 4:
        return bytes(map(e8code, ys))
    if mt == 1:
        return struct.pack(f"<{n}d", *ys)
    f = MFMT[mt]
    try:
        b = struct.pack(f"<{n}{f}", *ys)
        if list(struct.unpack(f"<{n}{f}", b)) == list(ys):
            return b
    except OverflowError:
        pass
    return b"".join(xf.enc_mag(y, mt) for y in ys)


def mdec(b, mt, check=True):
    if mt == 4:
        return [E8[k] for k in b]
    xs = list(struct.unpack(f"<{len(b) // MSIZE[mt]}{MFMT[mt]}", b))
    if check:
        for x in xs:
            if x != x or math.copysign(1.0, x) < 0:
                raise XFError("E_DOMAIN", "magnitude NaN or negative")
    return xs


def elems(et, dims, data):
    """Stored elements as binary64 (integers converted round-to-nearest-even; AFFINE not applied)."""
    name, _, fmt, kind = xf.ETYPES[et]
    n = xf.elem_count(dims)
    if name == "trit5":
        out = []
        for b in data:
            out.extend(d - 1.0 for d in xf.trit_digits(b))
        return out[:n]
    if name == "bf16":
        return [struct.unpack("<f", struct.pack("<I", h << 16))[0] for h in struct.unpack(f"<{n}H", data)]
    xs = struct.unpack(f"<{n}{fmt[1]}", data)
    return [float(x) for x in xs] if kind == "int" else list(xs)


def granule_s(et, dims, gran, block, data):
    """Rule input per granule: max |x| over the granule; +inf if any element is NaN or infinite."""
    xs = elems(et, dims, data)
    if math.isfinite(sum(xs)):
        ss = [abs(x) for x in xs]
    else:
        ss = [abs(x) if math.isfinite(x) else INF for x in xs]
    if gran == "element":
        return ss
    if gran == "tensor":
        return [max(ss, default=0.0)]
    dims = [int(d) for d in dims]
    block = [int(b) for b in block]
    tiles = [-(-d // b) for d, b in zip(dims, block)]
    out = [0.0] * xf.elem_count(tiles)
    idx = [0] * len(dims)
    for s in ss:
        t = 0
        for k in range(len(dims)):
            t = t * tiles[k] + idx[k] // block[k]
        if s > out[t]:
            out[t] = s
        k = len(dims) - 1
        while k >= 0:
            idx[k] += 1
            if idx[k] < dims[k]:
                break
            idx[k] = 0
            k -= 1
    return out


def rule_bytes(a, b, ss, mt):
    """m_g = RU_mt(RN(RN(a * s_g) + b)), +inf for a non-finite granule. Binary64, no FMA."""
    if a == 0.0:
        cf, ci = menc([b], mt), menc([INF], mt)
        return b"".join(ci if s == INF else cf for s in ss)
    return menc([INF if s == INF else a * s + b for s in ss], mt)


# ------------------------------------------------------------ templates --

class Tpl:
    """A bound template (BTPL). key: everything a value inherits besides magnitudes and delta."""

    def __init__(self, kind, sense, der, norm=None, gran=None, block=None, mt=None, scope=None,
                 family=None, corr=None, evidence=()):
        self.kind, self.sense, self.der, self.norm, self.gran = kind, sense, der, norm, gran
        self.block, self.mt, self.scope, self.family, self.corr = block, mt, scope, family, corr
        self.evidence = tuple(evidence)
        self.msrc, self.mu_b, self.sg_b, self.rule, self.dsrc, self.delta_b = None, b"", b"", None, 0, None
        self.key = (kind, sense, der, norm, gran, tuple(block or ()), mt, scope, family, corr, self.evidence)
        self.enc = None

    @staticmethod
    def of(bd):
        k = bd["kind"]
        if k in NOMAG:
            return Tpl(k, bd["sense"], bd["derivation"], evidence=bd.get("evidence", ()))
        return Tpl(k, bd["sense"], bd["derivation"], bd["norm"], bd["gran"], bd.get("block"), xf.MTYPE_CODE[bd["mtype"]],
                   bd.get("scope"), bd.get("family"), bd.get("corr"), bd.get("evidence", ()))

    def mags(self):
        return self.kind not in NOMAG

    def encode(self):
        b = enc_uv(xf.KINDS.index(self.kind)) + enc_uv(xf.SENSES.index(self.sense)) + enc_uv(xf.DERIVS.index(self.der))
        if self.mags():
            b += enc_uv(xf.NORMS.index(self.norm)) + xf.enc_gran({"gran": self.gran, "block": self.block})
            b += enc_uv(self.mt) + enc_uv(self.msrc)
            if self.msrc == CONST:
                b += enc_uv(len(self.mu_b) // MSIZE[self.mt]) + self.mu_b + self.sg_b
            elif self.msrc == RULE:
                b += struct.pack("<dd", *self.rule[:2]) + (struct.pack("<dd", *self.rule[2:]) if self.kind == DIST else b"")
            if self.kind in PROB:
                b += enc_uv(self.dsrc) + (self.delta_b if self.dsrc == 0 else b"") + enc_uv(xf.SCOPES.index(self.scope))
            if self.kind == DIST:
                b += enc_uv(xf.FAMILIES.index(self.family)) + enc_uv(xf.CORRS.index(self.corr))
        kids = b"".join(xf._enc_listed(e, T["EVIDENCE"]) for e in self.evidence)
        self.enc = enc_record(BTPL, 1, b + kids)
        return self.enc


def parse_btpl(buf, bs, be, xctx, depth):
    pos = bs
    k, pos = dec_uv(buf, pos, be)
    kind = xf._code(k, xf.KINDS, "kind", bs)
    s, pos = dec_uv(buf, pos, be)
    sense = xf._code(s, xf.SENSES, "sense", bs)
    d, pos = dec_uv(buf, pos, be)
    t = Tpl(kind, sense, xf._code(d, xf.DERIVS, "derivation", bs))
    if kind not in NOMAG:
        nm, pos = dec_uv(buf, pos, be)
        t.norm = xf._code(nm, xf.NORMS, "norm", bs)
        t.gran, t.block, pos = xf.parse_gran(buf, pos, be, bs)
        mt, pos = dec_uv(buf, pos, be)
        xf._code(mt, xf.MTYPES, "mtype", bs)
        t.mt, ms = mt, MSIZE[mt] * (2 if kind == DIST else 1)
        t.msrc, pos = dec_uv(buf, pos, be)
        if t.msrc not in (CONST, PERVAL, RULE):
            raise XFError("E_DOMAIN", "msrc", bs)
        if t.msrc == CONST:
            cnt, pos = dec_uv(buf, pos, be)
            need(cnt, ms, pos, be, "magnitudes")
            t.mu_b, pos = take(buf, pos, be, cnt * MSIZE[mt], "magnitudes")
            mdec(t.mu_b, mt)
            if kind == DIST:
                t.sg_b, pos = take(buf, pos, be, cnt * MSIZE[mt], "sigmas")
                mdec(t.sg_b, mt)
        elif t.msrc == RULE:
            if sense == "backward":
                raise XFError("E_DOMAIN", "rule with backward sense", bs)
            raw, pos = take(buf, pos, be, 32 if kind == DIST else 16, "rule")
            t.rule = struct.unpack(f"<{len(raw) // 8}d", raw)
            if any(not math.isfinite(x) or math.copysign(1.0, x) < 0 for x in t.rule):
                raise XFError("E_DOMAIN", "rule coefficient", bs)
        if kind in PROB:
            t.dsrc, pos = dec_uv(buf, pos, be)
            if t.dsrc not in (0, 1):
                raise XFError("E_DOMAIN", "dsrc", bs)
            if t.dsrc == 0:
                t.delta_b, pos = take(buf, pos, be, 8, "delta")
                check_delta(t.delta_b, bs)
            sc, pos = dec_uv(buf, pos, be)
            t.scope = xf._code(sc, xf.SCOPES, "scope", bs)
        if kind == DIST:
            if t.norm != "max":
                raise XFError("E_DOMAIN", "dist.moments norm", bs)
            fa, pos = dec_uv(buf, pos, be)
            t.family = xf._code(fa, xf.FAMILIES, "family", bs)
            co, pos = dec_uv(buf, pos, be)
            t.corr = xf._code(co, xf.CORRS, "corr", bs)
    if sense == "backward" and kind not in ("abs", "prob.abs"):
        raise XFError("E_DOMAIN", "backward sense needs abs or prob.abs", bs)
    ch = kids(buf, pos, be, {T["EVIDENCE"], T["NOTE"]}, {T["EVIDENCE"]}, [], xctx, depth)
    t.evidence = tuple(o["text"] for tt, o, ok, _ in ch if ok and tt == T["EVIDENCE"])
    return t


def check_delta(raw, off):
    dl = struct.unpack("<d", raw)[0]
    if not (0.0 <= dl <= 1.0) or math.copysign(1.0, dl) < 0:
        raise XFError("E_DOMAIN", "delta", off)
    return dl


# ------------------------------------------------------- child sequences --

def kids(buf, pos, end, allowed, repeatable, required, xctx, depth):
    """SPEC sec 3 rules 1-8 for a child sequence of a new record type. Returns [(t, obj, decoded, raw)]."""
    out, last = [], -1
    while pos < end:
        t, v, bs, be, start = read_header(buf, pos, end)
        raw = bytes(buf[start:be])
        if t < last:
            raise XFError("E_ORDER", f"type {t} after {last}", start)
        if t == last and t in allowed and t not in repeatable and t != T["NOTE"]:
            raise XFError("E_DUPLICATE", f"type {t}", start)
        last, pos = t, be
        if t not in KNOWN or t not in allowed or v != 1:
            if ign(t):
                out.append((t, None, False, raw))
                continue
            code = "E_UNKNOWN_CRITICAL" if t not in KNOWN else ("E_UNEXPECTED" if t not in allowed else "E_VERSION")
            raise XFError(code, f"type {t}", start)
        parse = (lambda: parse_btpl(buf, bs, be, xctx, depth + 1)) if t == BTPL else \
            (lambda: xf.parse_body(t, buf, bs, be, xctx, depth + 1))
        if ign(t):
            try:
                obj = parse()
            except XFError:
                out.append((t, None, False, raw))
                continue
        else:
            obj = parse()
        out.append((t, obj, True, raw))
    present = [t for t, _, ok, _ in out if ok]
    for group in required:
        c = sum(1 for t in present if t in group)
        if c == 0:
            raise XFError("E_MISSING", str(sorted(group)), end)
        if c > 1 and not group <= repeatable:
            raise XFError("E_DUPLICATE", str(sorted(group)), end)
    return out


# ------------------------------------------------------------- decoder --

class Dec:
    def __init__(self):
        self.xctx = xf.Ctx()
        self.icx = False
        self.anchor = None        # chain value the next CONTEXT binds to
        self.epoch = None
        self.cid = None
        self.window = self.tagbytes = 0
        self.R, self.Rc, self.P, self.B, self.D = [], [], [], [], []
        self.Rs, self.Ps, self.Bs, self.Ds = set(), set(), set(), set()
        self.hz = deque(maxlen=0)  # horizon: [canonical REPR, data, digest or None]
        self.hcount = 0
        self.j = 0                 # values since this epoch's CONTEXT
        self.unsealed = 0
        self.sealh = None
        self.out = []

    # -- stream -------------------------------------------------------
    def run(self, b):
        buf, pos, end, first = memoryview(b), 0, len(b), True
        if end == 0:
            raise XFError("E_FIRST", "empty stream", 0)
        while pos < end:
            t, v, bs, be, start = read_header(buf, pos, end)
            raw, pos = buf[start:be], be
            if first and t != T["HELLO"]:
                raise XFError("E_FIRST", "stream must start with HELLO", start)
            if t not in KNOWN or t not in TOP or v != 1:
                if ign(t):
                    first = False
                    continue
                code = "E_UNKNOWN_CRITICAL" if t not in KNOWN else ("E_UNEXPECTED" if t not in TOP else "E_VERSION")
                raise XFError(code, f"type {t}", start)
            if t == T["HELLO"]:
                if not first:
                    raise XFError("E_UNEXPECTED", "second HELLO", start)
                self.hello(buf, bs, be, raw, start)
            elif t == T["SELECT"]:
                raise XFError("E_UNEXPECTED", "SELECT in a file stream (prototype reads file streams)", start)
            elif t == T["ERROR"]:
                xf.parse_body(t, buf, bs, be, self.xctx, 1)
            elif t in (CONTEXT, CVALUE, SEAL) and not self.icx:
                raise XFError("E_UNEXPECTED", f"{NEWT[t]} without {ICX} in HELLO", start)
            elif t == T["DEFS"]:
                xf.parse_body(t, buf, bs, be, self.xctx, 1)
            elif t == T["VALUE"]:
                self.value(buf, bs, be, raw)
            elif t == CONTEXT:
                self.context(buf, bs, be, raw, start)
            elif t == CVALUE:
                if self.cid is None:
                    raise XFError("E_UNEXPECTED", "CVALUE before any CONTEXT", start)
                self.cvalue(buf, bs, be, raw)
            elif t == SEAL:
                self.seal(buf, bs, be, start)
            first = False
        if self.unsealed:
            raise XFError("E_TRUNCATED", f"{self.unsealed} values after the last SEAL", end)
        return self.out

    def hello(self, buf, bs, be, raw, start):
        obj = xf.parse_body(T["HELLO"], buf, bs, be, self.xctx, 1)
        if obj["role"] != "file":
            raise XFError("E_UNEXPECTED", "prototype reads file streams only", start)
        xf.check_supported([o for o in obj["offers"] if o["contract"] == "eca.xf"], "file", start)
        ic = [o for o in obj["offers"] if o["contract"] == ICX]
        if ic:
            if len(ic[0]["versions"]) != 1:
                raise XFError("E_DOMAIN", "a file stream declares exactly one eca.xf.icx version", start)
            if ic[0]["versions"][0] != ICX_V:
                raise XFError("E_NO_COMMON", "eca.xf.icx version", start)
            self.icx = True
        self.anchor = sha(DH, raw)

    def admit(self, canon, data, raw, digest=None):
        """A decoded value enters the epoch (seal hash, position) and the back-reference horizon."""
        if self.cid is not None:
            self.sealh.update(raw)
            self.j += 1
            self.unsealed += 1
            self.hz.append([canon, data, digest])
            self.hcount += 1

    def value(self, buf, bs, be, raw):
        m = xf.parse_body(T["VALUE"], buf, bs, be, self.xctx, 1)
        rep = m["repr"] if "repr" in m else self.xctx.reprs[int(m["repr_ref"]["index"])]
        pv = m["prov"] if "prov" in m else self.xctx.provs[int(m["prov_ref"]["index"])]
        p = {k: pv[k] for k in ("origin", "producer", "op")}
        if "inputs" in pv:
            p["inputs"] = pv["inputs"]["digests"]
        if "seed" in pv:
            p["seed"] = pv["seed"]
        if "verified" in pv:
            p["verified"] = {k: pv["verified"][k] for k in ("verifier", "verdict")}
        data = bytes.fromhex(m["data"])
        self.out.append({"repr": strip(rep), "bound": {k: m["bound"][k] for k in m["bound"] if k not in ("notes", "unknown")},
                         "prov": p, "data": data})
        self.admit(xf.canonical_repr_bytes(rep), data, raw)

    def context(self, buf, bs, be, raw, start):
        if self.unsealed:
            raise XFError("E_MISSING", "SEAL before a new CONTEXT", start)
        if self.cid is not None and self.j == 0:
            raise XFError("E_UNEXPECTED", "CONTEXT closing an empty epoch", start)
        pos = bs
        ep, pos = dec_uv(buf, pos, be)
        if ep != (0 if self.epoch is None else self.epoch + 1):
            raise XFError("E_ORDER", "epoch", bs)
        mode, pos = dec_uv(buf, pos, be)
        if mode not in (FRESH, EXTEND):
            raise XFError("E_DOMAIN", "context mode", bs)
        if mode == EXTEND and self.cid is None:
            raise XFError("E_REF", "extend without a previous context", bs)
        window, pos = dec_uv(buf, pos, be)
        if window > MAX_WINDOW:
            raise XFError("E_LIMIT", "window", bs)
        tb, pos = dec_uv(buf, pos, be)
        if tb not in TAGBYTES:
            raise XFError("E_DOMAIN", "tagbytes", bs)
        if mode == EXTEND and (window, tb) != (self.window, self.tagbytes):
            raise XFError("E_DOMAIN", "extend changes window or tagbytes", bs)
        ch = kids(buf, pos, be, {T["REPR"], T["PROV"], T["NOTE"], T["INPUTS"], BTPL}, {T["REPR"], T["PROV"], BTPL}, [],
                  self.xctx, 1)
        if mode == FRESH:
            R, Rc, P, B, D, Rs, Ps, Bs, Ds = [], [], [], [], [], set(), set(), set(), set()
        else:
            R, Rc, P, B, D = list(self.R), list(self.Rc), list(self.P), list(self.B), list(self.D)
            Rs, Ps, Bs, Ds = set(self.Rs), set(self.Ps), set(self.Bs), set(self.Ds)
        added = 0
        for t, o, ok, rb in ch:
            if not ok or t == T["NOTE"]:
                continue
            added += 1
            if t == T["REPR"]:
                if rb in Rs:
                    raise XFError("E_DUPLICATE", "REPR table entry", bs)
                Rs.add(rb), R.append(o), Rc.append(xf.canonical_repr_bytes(o))
            elif t == T["PROV"]:
                if any(k in o for k in ("inputs", "seed", "verified")):
                    raise XFError("E_UNEXPECTED", "INPUTS, SEED or VERIFIED in a PROV template", bs)
                if rb in Ps:
                    raise XFError("E_DUPLICATE", "PROV table entry", bs)
                Ps.add(rb), P.append(o)
            elif t == T["INPUTS"]:
                for d in o["digests"]:
                    if d in Ds:
                        raise XFError("E_DUPLICATE", "digest table entry", bs)
                    Ds.add(d), D.append(d)
            else:
                if rb in Bs:
                    raise XFError("E_DUPLICATE", "BTPL table entry", bs)
                Bs.add(rb), B.append(o)
        if mode == EXTEND and not added:
            raise XFError("E_DOMAIN", "extend adds nothing", bs)
        self.R, self.Rc, self.P, self.B, self.D, self.Rs, self.Ps, self.Bs, self.Ds = R, Rc, P, B, D, Rs, Ps, Bs, Ds
        if mode == FRESH:
            self.hz, self.hcount = deque(maxlen=window), 0
        self.epoch, self.window, self.tagbytes = ep, window, tb
        self.cid = sha(DC, self.anchor, raw)
        self.sealh = hashlib.sha256(DS + self.cid)
        self.j = 0

    def seal(self, buf, bs, be, start):
        if self.cid is None or not self.unsealed:
            raise XFError("E_UNEXPECTED", "SEAL with nothing to seal", start)
        pos = bs
        alg, pos = dec_uv(buf, pos, be)
        if alg != SEAL_SHA256:
            raise XFError("E_DOMAIN", "seal alg", bs)
        cnt, pos = dec_uv(buf, pos, be)
        h, pos = take(buf, pos, be, 32, "seal hash")
        kids(buf, pos, be, {T["NOTE"]}, set(), [], self.xctx, 1)
        if cnt != self.j or h != self.sealh.copy().digest():
            raise XFError("E_DIGEST", "seal does not match the epoch", bs)
        self.anchor, self.unsealed = h, 0

    def ref_digest(self, d, off):
        if d > min(self.window, self.hcount):
            raise XFError("E_REF", f"back-reference {d} outside the horizon", off)
        e = self.hz[-d]
        if e[2] is None:
            e[2] = sha(e[0], enc_record(T["DATA"], 1, e[1]))
        return e[2]

    def cvalue(self, buf, bs, be, raw):
        pos = bs
        if self.tagbytes:
            tag, pos = take(buf, pos, be, self.tagbytes, "tag")
            if tag != sha(DT, self.cid, enc_uv(self.j))[:self.tagbytes]:
                raise XFError("E_CONTEXT", "value tag does not match its context and position", bs)
        flags, pos = dec_uv(buf, pos, be)
        if flags >> 5:
            raise XFError("E_DOMAIN", "CVALUE flags", bs)
        ix = []
        for bit, tab in ((F_R, self.R), (F_B, self.B), (F_P, self.P)):
            i = 0
            if flags & bit:
                i, pos = dec_uv(buf, pos, be)
                if i == 0:
                    raise XFError("E_DOMAIN", "explicit default index", bs)
            if i >= len(tab):
                raise XFError("E_REF", "table index", bs)
            ix.append(i)
        rep, canon, tp, pt = self.R[ix[0]], self.Rc[ix[0]], self.B[ix[1]], self.P[ix[2]]
        dims = [int(d) for d in rep["dims"]]
        et = xf.ETYPE_CODE[rep["etype"]]
        inputs = None
        if flags & F_I:
            n, pos = dec_uv(buf, pos, be)
            need(n, 1, pos, be, "input specs")
            inputs = []
            for _ in range(n):
                s, pos = dec_uv(buf, pos, be)
                if s == 0:
                    d, pos = take(buf, pos, be, 32, "input digest")
                elif s & 1:
                    d = self.ref_digest((s + 1) // 2, bs)
                else:
                    if (s - 2) // 2 >= len(self.D):
                        raise XFError("E_REF", "digest table index", bs)
                    d = bytes.fromhex(self.D[(s - 2) // 2])
                inputs.append(d.hex())
        bound = {"kind": tp.kind, "sense": tp.sense, "derivation": tp.der}
        mu_b = sg_b = b""
        exc = []
        if tp.mags():
            mt, ms, dist = tp.mt, MSIZE[tp.mt], tp.kind == DIST
            if tp.sense == "backward":
                G = 2
            else:
                if tp.gran == "block" and len(tp.block) != len(dims):
                    raise XFError("E_SHAPE", "bound block rank", bs)
                G = xf.granule_count(tp.gran, dims, tp.block)
            if tp.msrc == PERVAL:
                need(G, ms * (2 if dist else 1), pos, be, "magnitudes")
                mu_b, pos = take(buf, pos, be, G * ms, "magnitudes")
                mdec(mu_b, mt)
                if dist:
                    sg_b, pos = take(buf, pos, be, G * ms, "sigmas")
                    mdec(sg_b, mt)
            delta_b = tp.delta_b
            if tp.kind in PROB and tp.dsrc == 1:
                delta_b, pos = take(buf, pos, be, 8, "delta")
                check_delta(delta_b, bs)
            if flags & F_X:
                if tp.msrc != RULE:
                    raise XFError("E_DOMAIN", "exceptions without a rule", bs)
                n, pos = dec_uv(buf, pos, be)
                if n == 0:
                    raise XFError("E_DOMAIN", "empty exception list", bs)
                need(n, 1 + ms * (2 if dist else 1), pos, be, "exceptions")
                g = -1
                for _ in range(n):
                    gap, pos = dec_uv(buf, pos, be)
                    g += gap + 1
                    if g >= G:
                        raise XFError("E_SHAPE", "exception index", bs)
                    m, pos = take(buf, pos, be, ms, "exception")
                    mdec(m, mt)
                    s = b""
                    if dist:
                        s, pos = take(buf, pos, be, ms, "exception sigma")
                        mdec(s, mt)
                    exc.append((g, m, s))
        elif flags & F_X:
            raise XFError("E_DOMAIN", "exceptions on a bound without magnitudes", bs)
        data, pos = take(buf, pos, be, xf.data_size(et, dims), "data")
        ch = kids(buf, pos, be, {T["DIGEST"], T["NOTE"], T["EVIDENCE"], T["SEED"], T["VERIFIED"]}, {T["EVIDENCE"]}, [],
                  self.xctx, 1)
        prov = {k: pt[k] for k in ("origin", "producer", "op")}
        if inputs is not None:
            prov["inputs"] = inputs
        dg = None
        ev = list(tp.evidence)
        for t, o, ok, _ in ch:
            if ok and t == T["SEED"]:
                prov["seed"] = o["hex"]
            elif ok and t == T["VERIFIED"]:
                prov["verified"] = {"verifier": o["verifier"], "verdict": o["verdict"]}
            elif ok and t == T["EVIDENCE"]:
                ev.append(o["text"])
            elif ok and t == T["DIGEST"]:
                dg = o
        # cross-checks on the expansion, in draft.2 VALUE order (SPEC sec 4 rule 3)
        if rep["etype"] == "trit5":
            check_trit5(data, xf.elem_count(dims), bs)
        if tp.mags():
            if tp.sense == "backward":
                if prov["op"] != "linalg.solve" or tp.gran != "tensor":
                    raise XFError("E_DOMAIN", "backward sense only for linalg.solve, tensor", bs)
            if tp.msrc == CONST:
                mu_b, sg_b = tp.mu_b, tp.sg_b
                if len(mu_b) != G * ms:
                    raise XFError("E_SHAPE", "bound magnitude count", bs)
            elif tp.msrc == RULE:
                ss = granule_s(et, dims, tp.gran, tp.block, data)
                mu_b = rule_bytes(tp.rule[0], tp.rule[1], ss, mt)
                sg_b = rule_bytes(tp.rule[2], tp.rule[3], ss, mt) if dist else b""
                if exc:
                    mu_b, sg_b = bytearray(mu_b), bytearray(sg_b)
                    for g, m, s in exc:
                        sl = slice(g * ms, (g + 1) * ms)
                        if mu_b[sl] == m and (not dist or sg_b[sl] == s):
                            raise XFError("E_DOMAIN", "exception equals the rule's magnitude", bs)
                        mu_b[sl] = m
                        if dist:
                            sg_b[sl] = s
            bound.update(norm=tp.norm, gran=tp.gran, mtype=xf.MTYPES[mt][0])
            if tp.gran == "block":
                bound["block"] = tp.block
            mus = diag(mdec(bytes(mu_b), mt, check=False))
            if dist:
                bound.update(mu=mus, sigma=diag(mdec(bytes(sg_b), mt, check=False)), family=tp.family, corr=tp.corr)
            else:
                bound["eps"] = mus
            if tp.kind in PROB:
                bound.update(delta=struct.unpack("<d", delta_b)[0], scope=tp.scope)
        if ev:
            bound["evidence"] = ev
        digest = None
        if dg is not None:
            digest = sha(canon, enc_record(T["DATA"], 1, data))
            if digest.hex() != dg["hex"]:
                raise XFError("E_DIGEST", "value digest", bs)
        self.out.append({"repr": strip(rep), "bound": bound, "prov": prov, "data": data})
        self.admit(canon, data, raw, digest)


def strip(rep):
    return {k: rep[k] for k in rep if k not in ("t", "notes", "unknown")}


def check_trit5(raw, n, off):
    for i, b in enumerate(raw):
        if b >= 243:
            raise XFError("E_DOMAIN", "trit5 byte >= 243", off)
        if i == len(raw) - 1 and n % 5 and any(dg != 1 for dg in xf.trit_digits(b)[n % 5:]):
            raise XFError("E_DOMAIN", "trit5 padding not zero trits", off)


def decode(b):
    return Dec().run(b)


# ------------------------------------------------------------- encoder --

class PV:
    """A rich value prepared for encoding."""

    def __init__(self, v, need_dig):
        self.src = v
        rep = {"t": "REPR", **v["repr"]}
        self.rb, self.canon = xf.enc_repr(rep), xf.canonical_repr_bytes(rep)
        self.et, self.dims = xf.ETYPE_CODE[rep["etype"]], [int(d) for d in rep["dims"]]
        p = v["prov"]
        self.pk = (p["origin"], p["producer"], p["op"])
        self.pb = xf.enc_prov({"t": "PROV", "origin": p["origin"], "producer": p["producer"], "op": p["op"]})
        ins = p.get("inputs") or []
        self.inputs = [bytes.fromhex(d) for d in (ins["digests"] if isinstance(ins, dict) else ins)]
        self.has_inputs = "inputs" in p
        self.seed, self.verified = p.get("seed"), p.get("verified")
        self.data = bytes(v["data"])
        self.bd = bd = v["bound"]
        self.tpl = Tpl.of(bd)
        self.key = self.tpl.key
        self.mu_b = self.sg_b = b""
        self.delta = None
        if self.tpl.mags():
            mt = self.tpl.mt
            mus = [num(x) for x in (bd["mu"] if bd["kind"] == DIST else bd["eps"])]
            sgs = [num(x) for x in bd.get("sigma", [])]
            if not all(x >= 0.0 for x in mus + sgs):
                raise ValueError("magnitude negative or NaN")
            self.mu_b, self.sg_b = menc(mus, mt), menc(sgs, mt) if bd["kind"] == DIST else b""
            self.G = len(mus)
            if bd["kind"] in PROB:
                self.delta = struct.pack("<d", bd["delta"])
        self.dig = sha(self.canon, enc_record(T["DATA"], 1, self.data)) if need_dig else None
        self._ss = None
        self.exc = {}

    def ss(self):
        if self._ss is None:
            t = self.tpl
            self._ss = granule_s(self.et, self.dims, t.gran, t.block, self.data)
        return self._ss


def exceptions(pv, rule, mt, dist, limit=None):
    """Granules where the rule does not reproduce pv's magnitudes (None if it cannot apply)."""
    ss = pv.ss()
    rb = rule_bytes(rule[0], rule[1], ss, mt)
    rs = rule_bytes(rule[2], rule[3], ss, mt) if dist else b""
    if len(rb) != len(pv.mu_b):
        return None
    if rb == pv.mu_b and rs == pv.sg_b:
        return []
    ms, out = MSIZE[mt], []
    for g in range(len(ss)):
        sl = slice(g * ms, (g + 1) * ms)
        if rb[sl] != pv.mu_b[sl] or (dist and rs[sl] != pv.sg_b[sl]):
            out.append(g)
            if limit is not None and len(out) >= limit:
                break
    return out


def exc_cost(ex, ms):
    c, prev = len(enc_uv(len(ex))), -1
    for g in ex:
        c += len(enc_uv(g - prev - 1)) + ms
        prev = g
    return c


def cost(pv, t):
    """Per-value bytes pv needs under template t, or None if t cannot express pv's bound."""
    if t.key != pv.key:
        return None
    if not t.mags():
        return 0
    c = 0
    if t.kind in PROB:
        if t.dsrc == 0 and t.delta_b != pv.delta:
            return None
        c += 8 * t.dsrc
    if t.msrc == CONST:
        return c if (t.mu_b, t.sg_b) == (pv.mu_b, pv.sg_b) else None
    if t.sense == "backward" and t.msrc == RULE:
        return None
    if t.msrc == PERVAL:
        return c + len(pv.mu_b) + len(pv.sg_b)
    if id(t) not in pv.exc:
        pv.exc[id(t)] = exceptions(pv, t.rule, t.mt, t.kind == DIST)
    ex = pv.exc[id(t)]
    if ex is None:
        return None
    return c + (exc_cost(ex, MSIZE[t.mt] * (2 if t.kind == DIST else 1)) if ex else 0)


def prop_coeff(ss, mags):
    for s, m in zip(ss, mags):
        if 0.0 < s < INF and 0.0 < m < INF:
            a = m / s
            return a if math.isfinite(a) else None
    return 0.0 if all(m == 0.0 for m in mags) else None


def valid_rule(rule):
    """BTPL accepts only finite coefficients with the sign bit clear."""
    return all(math.isfinite(x) and math.copysign(1.0, x) > 0 for x in rule)


def fit_affine(samples):
    """e8 magnitudes m = 2^k: find (a, b) >= 0 with m/2 < a*s + b <= m for every sample (s, m).
    The feasible width in a is concave in b; ternary search for its maximum, take the midpoint."""
    zs = [m for s, m in samples if s == 0.0]
    ps = [(s, m) for s, m in samples if s > 0.0]
    b_lo = max([m / 2 for m in zs], default=0.0)
    b_hi = min(m for _, m in samples)
    if b_lo >= b_hi or not ps:
        return None

    def width(b):
        lo = max(0.0, max((m / 2 - b) / s for s, m in ps))
        hi = min((m - b) / s for s, m in ps)
        return hi - lo, lo, hi
    x, y = b_lo, b_hi
    for _ in range(60):
        m1, m2 = x + (y - x) / 3, y - (y - x) / 3
        if width(m1)[0] < width(m2)[0]:
            x = m1
        else:
            y = m2
    b = (x + y) / 2
    w, lo, hi = width(b)
    return None if w <= 0 or b <= b_lo else ((lo + hi) / 2, b)


class Enc:
    def __init__(self, tag, window, rules, inline=(), hello=None, ref_max=None):
        self.tag, self.window, self.rules, self.inline, self.ref_max = tag, window, rules, set(inline), ref_max
        self.hello = hello or hello_bytes()
        self.Rk, self.Pk, self.Dk = {}, {}, {}
        self.B, self.Bset = [], set()
        self.epoch = -1
        self.anchor = sha(DH, self.hello)
        self.cid = self.sealh = None
        self.j = self.nval = 0
        self.hidx = {}
        self.vix = 0

    def plan(self, batch, fresh):
        def order(keys):
            cnt, first = {}, {}
            for i, k in enumerate(keys):
                cnt[k] = cnt.get(k, 0) + 1
                first.setdefault(k, i)
            ks = list(first)
            if fresh:
                ks.sort(key=lambda k: -cnt[k])
            return ks
        newR = [k for k in order([pv.rb for pv in batch]) if k not in self.Rk]
        pbs = {pv.pk: pv.pb for pv in batch}
        newP = [k for k in order([pv.pk for pv in batch]) if k not in self.Pk]
        bykey = {}
        for pv in batch:
            bykey.setdefault(pv.key, []).append(pv)
        keys = list(bykey)
        if fresh:
            keys.sort(key=lambda k: -len(bykey[k]))
        newB = []
        for k in keys:
            ex = [t for t in self.B if t.key == k]
            U = []
            for pv in bykey[k]:
                cs = [c for c in (cost(pv, t) for t in ex) if c is not None]
                best = min(cs) if cs else INF
                if best > 0:
                    U.append((pv, best))
            if not U:
                continue
            cand = self.derive([pv for pv, _ in U])
            if cand.encode() in self.Bset:
                continue
            if sum(best - cost(pv, cand) for pv, best in U) > len(cand.enc):
                newB.append(cand)
        # external digests used twice or more in this batch and not reachable by back-reference
        sim, n, cnt = dict(self.hidx), self.nval, {}
        for pv in batch:
            for d in pv.inputs:
                if not (d in sim and n - sim[d][0] <= self.window) and d not in self.Dk:
                    cnt[d] = cnt.get(d, 0) + 1
            if pv.dig is not None and (self.ref_max is None or len(pv.data) + 16 <= self.ref_max):
                sim[pv.dig] = (n, 0)
            n += 1
        newD = [d for d, c in cnt.items() if c >= 2]
        return [(k, None) for k in newR], [(k, pbs[k]) for k in newP], newB, newD

    def derive(self, U):
        pv0 = U[0]
        t = Tpl.of(pv0.bd)
        if not t.mags():
            return t
        mt, dist, back = t.mt, t.kind == DIST, t.sense == "backward"
        ms = MSIZE[mt]
        if t.kind in PROB:
            t.dsrc = 0 if len({pv.delta for pv in U}) == 1 else 1
            t.delta_b = pv0.delta if t.dsrc == 0 else None

        def ok(rule, pvs):
            return valid_rule(rule) and all(exceptions(pv, rule, mt, dist, limit=1) == [] for pv in pvs)
        if len({(pv.mu_b, pv.sg_b) for pv in U}) == 1:
            m0, s0 = pv0.mu_b[:ms], pv0.sg_b[:ms]
            if self.rules and not back and pv0.G >= 2 and pv0.mu_b == m0 * pv0.G and pv0.sg_b == s0 * pv0.G:
                rule = (0.0, mdec(m0, mt)[0]) + ((0.0, mdec(s0, mt)[0]) if dist else (0.0, 0.0))
                if ok(rule, U):
                    t.msrc, t.rule = RULE, rule
                    return t
            t.msrc, t.mu_b, t.sg_b = CONST, pv0.mu_b, pv0.sg_b
            return t
        t.msrc = PERVAL
        if not self.rules or back:
            return t
        a = prop_coeff(pv0.ss(), mdec(pv0.mu_b, mt))
        a_s = prop_coeff(pv0.ss(), mdec(pv0.sg_b, mt)) if dist else 0.0
        if a is not None and a_s is not None and ok((a, 0.0, a_s, 0.0), U):
            t.msrc, t.rule = RULE, (a, 0.0, a_s, 0.0)
            return t
        if mt == 4 and not dist:
            samples = []
            for pv in U:
                for s, m in zip(pv.ss(), mdec(pv.mu_b, mt)):
                    if s < INF and 0.0 < m < INF:
                        samples.append((s, m))
                if len(samples) >= FIT_SAMPLES:
                    break
            fit = fit_affine(samples[:FIT_SAMPLES]) if len(samples) >= FIT_MIN else None
            if fit and valid_rule(fit):
                r = Tpl.of(pv0.bd)
                r.dsrc, r.delta_b, r.msrc, r.rule = t.dsrc, t.delta_b, RULE, fit + (0.0, 0.0)
                cr = [cost(pv, r) for pv in U]
                cp = sum(cost(pv, t) for pv in U)
                if None not in cr and 4 * sum(cr) < cp:
                    return r
        return t

    def context(self, mode, newR, newP, newB, newD):
        self.epoch += 1
        body = enc_uv(self.epoch) + enc_uv(mode) + enc_uv(self.window) + enc_uv(self.tag)
        for rb, _ in newR:
            self.Rk[rb] = len(self.Rk)
        for pk, pb in newP:
            self.Pk[pk] = len(self.Pk)
        for d in newD:
            self.Dk[d] = len(self.Dk)
        for t in newB:
            self.Bset.add(t.enc)
            self.B.append(t)
        kid = b"".join(rb for rb, _ in newR) + b"".join(pb for _, pb in newP)
        if newD:
            kid += enc_record(T["INPUTS"], 1, enc_uv(len(newD)) + b"".join(newD))
        kid += b"".join(t.enc for t in newB)
        rec = enc_record(CONTEXT, 1, body + kid)
        self.cid = sha(DC, self.anchor, rec)
        self.sealh = hashlib.sha256(DS + self.cid)
        self.j = 0
        return rec

    def reset(self):
        """A FRESH context: empty tables, and back-references stop at it."""
        self.Rk, self.Pk, self.Dk, self.B, self.Bset, self.hidx, self.nval = {}, {}, {}, [], set(), {}, 0

    def seal(self):
        h = self.sealh.copy().digest()
        self.anchor = h
        return enc_record(SEAL, 1, enc_uv(SEAL_SHA256) + enc_uv(self.j) + h)

    def specs(self, pv):
        out = b""
        for d in pv.inputs:
            opts = []
            if d in self.Dk:
                opts.append(enc_uv(2 * self.Dk[d] + 2))
            if d in self.hidx and self.nval - self.hidx[d][0] <= self.window:
                opts.append(enc_uv(2 * (self.nval - self.hidx[d][0]) - 1))
            out += min(opts, key=len) if opts else b"\x00" + d
        return out

    def value(self, pv):
        if self.vix in self.inline:
            rec = self.inline_value(pv)
        else:
            rec = self.cvalue(pv)
        self.vix += 1
        self.sealh.update(rec)
        self.j += 1
        if pv.dig is not None and (self.ref_max is None or len(rec) <= self.ref_max):
            self.hidx[pv.dig] = (self.nval, len(rec))
        self.nval += 1
        return rec

    def inline_value(self, pv):
        """A self-contained draft.2 VALUE inside an epoch (used for outliers and by the selftest)."""
        v, p = pv.src, pv.src["prov"]
        prov = {"t": "PROV", "origin": p["origin"], "producer": p["producer"], "op": p["op"]}
        if pv.has_inputs:
            prov["inputs"] = {"digests": [d.hex() for d in pv.inputs]}
        if pv.seed is not None:
            prov["seed"] = pv.seed
        if pv.verified is not None:
            prov["verified"] = pv.verified
        return xf.enc_message({"t": "VALUE", "repr": {"t": "REPR", **v["repr"]}, "bound": v["bound"], "prov": prov,
                               "data": pv.data.hex()}, [])

    def cvalue(self, pv):
        flags, f = 0, b""
        r, p = self.Rk[pv.rb], self.Pk[pv.pk]
        best = None
        for i, t in enumerate(self.B):
            c = cost(pv, t)
            if c is not None:
                c += len(enc_uv(i)) if i else 0
                if best is None or c < best[0]:
                    best = (c, i)
        b = best[1]
        t = self.B[b]
        for bit, i in ((F_R, r), (F_B, b), (F_P, p)):
            if i:
                flags |= bit
                f += enc_uv(i)
        if pv.has_inputs:
            flags |= F_I
            f += enc_uv(len(pv.inputs)) + self.specs(pv)
        if t.mags():
            if t.msrc == PERVAL:
                f += pv.mu_b + pv.sg_b
            if t.kind in PROB and t.dsrc == 1:
                f += pv.delta
            if t.msrc == RULE and pv.exc.get(id(t)):
                flags |= F_X
                ms, prev = MSIZE[t.mt], -1
                f += enc_uv(len(pv.exc[id(t)]))
                for g in pv.exc[id(t)]:
                    f += enc_uv(g - prev - 1) + pv.mu_b[g * ms:(g + 1) * ms] + pv.sg_b[g * ms:(g + 1) * ms]
                    prev = g
        kid = b""
        if pv.seed is not None:
            kid += enc_record(T["SEED"], 1, bytes.fromhex(pv.seed))
        if pv.verified is not None:
            kid += enc_record(T["VERIFIED"], 1, bytes.fromhex(pv.verified["verifier"]) +
                              enc_uv(xf.VERDICTS.index(pv.verified["verdict"])))
        tag = sha(DT, self.cid, enc_uv(self.j))[:self.tag] if self.tag else b""
        return enc_record(CVALUE, 1, tag + enc_uv(flags) + f + pv.data + kid)


def encode(values, tag=TAG, batch=BATCH, window=WINDOW, rules=True, backrefs=True, inline=(), nonce="00" * 16,
           ref_max=None, reset_every=None):
    """Canonical encoder policy (DESIGN.md sec 6): a FRESH CONTEXT first (and every `reset_every`
    batches if set), then per batch of `batch` values an EXTEND context when new table entries are
    needed, the values, and a SEAL."""
    e = Enc(tag, window if backrefs else 0, rules, inline, hello_bytes(nonce), ref_max)
    need_dig = backrefs and any(v["prov"].get("inputs") for v in values)
    out = [e.hello]
    for k, i in enumerate(range(0, len(values), batch)):
        fresh = k % reset_every == 0 if reset_every else k == 0
        if fresh:
            e.reset()
        bv = [PV(v, need_dig) for v in values[i:i + batch]]
        newR, newP, newB, newD = e.plan(bv, fresh)
        if fresh or newR or newP or newB or newD:
            out.append(e.context(FRESH if fresh else EXTEND, newR, newP, newB, newD))
        out.extend(e.value(pv) for pv in bv)
        out.append(e.seal())
    return b"".join(out)
