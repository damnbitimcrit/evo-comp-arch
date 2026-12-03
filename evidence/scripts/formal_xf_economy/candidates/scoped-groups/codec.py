"""Candidate 'scoped-groups' for the eca.xf economy investigation (see DESIGN.md).

A top-level GROUP record carries representation, bound and provenance
TEMPLATES (ordinary eca.xf REPR/BOUND/PROV records, a BOUND optionally with a
MAGS child that says how its magnitudes are expressed), an optional digest
table, nested GROUPs and one columnar MEMBERS block. Every member EXPANDS to
exactly one eca.xf draft.2 inline VALUE; digests, requirement checks and
verifiers see only that expanded form. All context ends with the root GROUP:
there is no stream state, so a GROUP can be copied, reordered or archived
alone.

    encode(values) -> bytes        decode(bytes) -> values      (semantics.RichValue lists)
    expand(bytes) -> [bytes]       the draft.2 inline VALUE record of every value

Encoder policy knobs (environment variables, for the ablations in DESIGN.md):
    SG_MAGS=explicit|compact|rule  magnitude forms the encoder may use (default rule)
    SG_SIBLINGS=0                  lineage via the digest table only, no sibling references
    SG_MAX_GROUP=N                 at most N values per root GROUP (default: one GROUP)
    SG_SUBGROUP=N                  split each root GROUP into nested GROUPs of N members
Standard library only. Prototype limits are listed in DESIGN.md section 10.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_HARNESS = os.path.normpath(os.path.join(HERE, "..", ".."))
if _HARNESS not in sys.path:
    sys.path.insert(0, _HARNESS)
import semantics as S  # noqa: E402
from semantics import xf  # noqa: E402

XFError = xf.XFError
enc_uv, dec_uv, enc_record, read_header, take, need = xf.enc_uv, xf.dec_uv, xf.enc_record, xf.read_header, xf.take, xf.need
T = xf.T
NOTE, EVIDENCE, REPR, BOUND, PROV, DATA = T["NOTE"], T["EVIDENCE"], T["REPR"], T["BOUND"], T["PROV"], T["DATA"]

# ---------------------------------------------------------------- registry --
# type = id*4 + flags (eca.xf sec 2). Ids 22-30 and 32; 31 is GREASE.
DTAB, GROUP, MEMBERS, MAGS, SEL, MAGCOL, MAGX, LINKS, PAYLOAD = (i * 4 for i in range(22, 31))
SEEDS = 32 * 4 + 1  # safe-to-ignore, not copy-safe, like SEED
MINE = {DTAB, GROUP, MEMBERS, MAGS, SEL, MAGCOL, MAGX, LINKS, PAYLOAD, SEEDS}
NEW_ERROR = {"E_NONCANONICAL": 20}  # proposed: valid content in a redundant (non-canonical) form
LIMIT_MEMBERS = 2**32
CONST, RULE, COLUMN = 0, 1, 2
EXACT, BA64 = 0, 1
RULE_ETYPES = {"f64": "d", "f32": "f", "f16": "e", "bf16": None,
               "i8": "b", "i16": "h", "i32": "i", "u8": "B", "u16": "H", "u32": "I"}
LABELS = ("draft.1", "draft.2", "draft.3")

MAGS_LEVEL = {"explicit": 0, "compact": 1, "rule": 2}[os.environ.get("SG_MAGS", "rule")]
SIBLINGS = os.environ.get("SG_SIBLINGS", "1") != "0"
MAX_GROUP = int(os.environ.get("SG_MAX_GROUP", "0") or 0)
SUBGROUP = int(os.environ.get("SG_SUBGROUP", "0") or 0)
_tags = [t for t, on in (("mags=" + os.environ.get("SG_MAGS", ""), MAGS_LEVEL != 2), ("nosib", not SIBLINGS),
                         (f"max={MAX_GROUP}", MAX_GROUP), (f"sub={SUBGROUP}", SUBGROUP)) if on]
NAME = "scoped-groups" + (f"[{','.join(_tags)}]" if _tags else "")

HELLO3 = {"t": "HELLO", "role": "file", "nonce": "00" * 16,
          "offers": [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.3"}]}]}
INF = math.inf
TINY = 2.2250738585072014e-308  # least positive normal binary64


# --------------------------------------------------------------- helpers --
def rec(t: int, body: bytes) -> bytes:
    return enc_record(t, 1, body)


def msize(mt: int) -> int:
    return xf.MTYPES[mt][1]


def q_up(x: float, mt: int) -> float:
    """RU to the magnitude type (eca.xf sec 6.4), as the decoded float."""
    if mt == 1:
        return x
    return xf.dec_mag(xf.enc_mag(x, mt), mt, 0)


def ru64(n: int, d: int) -> float:
    """Least binary64 >= n/d (n >= 0, d > 0 integers). Python's int/int is correctly rounded."""
    if n == 0:
        return 0.0
    try:
        c = n / d
    except OverflowError:
        return INF
    if c == INF:
        return c
    cn, cd = c.as_integer_ratio()
    if cn * d < n * cd:
        c = math.nextafter(c, INF)
    return c


def pack_bits(vals, w: int) -> bytes:
    out, acc, nb = bytearray(), 0, 0
    if w == 0:
        return b""
    for v in vals:
        acc |= v << nb
        nb += w
        while nb >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            nb -= 8
    if nb:
        out.append(acc & 0xFF)
    return bytes(out)


def unpack_bits(raw: bytes, n: int, w: int, off: int) -> list:
    if w == 0:
        return [0] * n
    out, acc, nb, mask, it = [], 0, 0, (1 << w) - 1, iter(raw)
    for _ in range(n):
        while nb < w:
            acc |= next(it) << nb
            nb += 8
        out.append(acc & mask)
        acc >>= w
        nb -= w
    if acc:
        raise XFError("E_DOMAIN", "nonzero padding bits", off)
    return out


class Rule:
    """MAGS RULE: eps_g = RU_mtype(|x_g| * a + b), x_g the granule's single element.
    arith EXACT: the exact real value, rounded up once. arith BA64: uncertainty.md Rule 7.1,
    up(up(|x| * a) + b) with up(z) = nextUp(RN(z)), then RU_mtype. Non-finite x gives +inf."""

    def __init__(self, arith, a, b, mt):
        self.arith, self.a, self.b, self.mt = arith, a, b, mt
        self.an, self.ad = a.as_integer_ratio()
        self.bn, self.bd = b.as_integer_ratio()
        m, e = math.frexp(a)
        self.k = e - 1 if (arith == EXACT and b == 0.0 and m == 0.5) else None  # a = 2^k: exact scaling

    def mag(self, x) -> float:
        if isinstance(x, float) and not math.isfinite(x):
            return INF
        if self.arith == BA64:
            return q_up(math.nextafter(math.nextafter(abs(float(x)) * self.a, INF) + self.b, INF), self.mt)
        if self.k is not None and isinstance(x, float):
            try:
                r = math.ldexp(abs(x), self.k)
            except OverflowError:  # the exact product exceeds binary64: RU is +inf
                return INF
            if (r >= TINY and r != INF) or x == 0.0:
                return q_up(r, self.mt)
        xn, xd = (abs(x), 1) if isinstance(x, int) else abs(x).as_integer_ratio()
        return q_up(ru64(xn * self.an * self.bd + self.bn * xd * self.ad, xd * self.ad * self.bd), self.mt)

    def body(self) -> bytes:
        return enc_uv(RULE) + enc_uv(self.arith) + struct.pack("<dd", self.a, self.b)


def elements(rep: dict, data: bytes):
    """Denoted element values for RULE (float or int etypes up to 32 bits, no AFFINE), else None."""
    et = rep["etype"]
    if "affine" in rep or et not in RULE_ETYPES:
        return None
    if et == "bf16":
        hs = struct.unpack(f"<{len(data) // 2}H", data)
        return [struct.unpack("<f", struct.pack("<I", h << 16))[0] for h in hs]
    f = RULE_ETYPES[et]
    return list(struct.unpack(f"<{len(data) // struct.calcsize(f)}{f}", data))


def inline(v: dict) -> dict:
    """RichValue -> eca.xf draft.2 diagnostic VALUE, keeping INPUTS presence exactly."""
    p = v["prov"]
    pr = {"t": "PROV", "origin": p["origin"], "producer": p["producer"], "op": p["op"]}
    if "inputs" in p:
        pr["inputs"] = {"digests": list(p["inputs"])}
    if "seed" in p:
        pr["seed"] = p["seed"]
    if "verified" in p:
        pr["verified"] = p["verified"]
    return {"t": "VALUE", "repr": {"t": "REPR", **v["repr"]}, "bound": v["bound"], "prov": pr, "data": bytes(v["data"]).hex()}


# ================================================================ encoder ==
def encode(values: list) -> bytes:
    out = [xf.enc_message(HELLO3, [])]
    step = MAX_GROUP or max(1, len(values))
    for i in range(0, len(values), step):
        chunk = values[i:i + step]
        g = enc_group(chunk)
        if len(chunk) == 1:  # a lone value: whichever of GROUP and plain VALUE is smaller
            plain = xf.enc_message(inline(chunk[0]), [])
            g = plain if len(plain) <= len(g) else g
        out.append(g)
    return b"".join(out)


def _bkey(b: dict, drop=("eps",)) -> str:
    return json.dumps({k: b[k] for k in b if k not in drop}, sort_keys=True)


def _mags(b: dict) -> list:
    return [xf._num(x) for x in b["eps"]]


def enc_bound_tpl(bd: dict, mags_body: bytes | None) -> bytes:
    """A template BOUND: as eca.xf sec 6.4, but with count 0 and a MAGS child when mags_body is given."""
    if mags_body is None:
        return xf.enc_bound(bd)
    body = enc_uv(xf.KINDS.index(bd["kind"])) + enc_uv(xf.SENSES.index(bd["sense"])) + enc_uv(xf.DERIVS.index(bd["derivation"]))
    body += enc_uv(xf.NORMS.index(bd["norm"])) + xf.enc_gran(bd) + enc_uv(xf.MTYPE_CODE[bd["mtype"]]) + enc_uv(0)
    if bd["kind"] in ("prob.abs", "prob.rel"):
        body += struct.pack("<d", bd["delta"]) + enc_uv(xf.SCOPES.index(bd["scope"]))
    parts = [(EVIDENCE, xf._enc_listed(e, EVIDENCE)) for e in bd.get("evidence", [])]
    parts.append((MAGS, rec(MAGS, mags_body)))
    return rec(BOUND, body + xf.enc_children(parts, bd))


def enc_prov_tpl(base: dict, inputs, seed) -> bytes:
    pv = {"t": "PROV", "origin": base["origin"], "producer": base["producer"], "op": base["op"]}
    if inputs is not None:
        pv["inputs"] = {"digests": list(inputs)}
    if seed is not None:
        pv["seed"] = seed
    if "verified" in base:
        pv["verified"] = base["verified"]
    return xf.enc_prov(pv)


def _lo(E: float, mt: int) -> float:
    """Largest magnitude of type mt below E (E > 0 finite): RU_mt(y) = E iff lo < y <= E."""
    if mt == 4:
        k = xf.enc_mag(E, 4)[0]
        return 0.0 if k <= 1 else math.ldexp(1.0, k - 128)
    if mt == 1:
        return math.nextafter(E, 0.0)
    f, u = ("<f", "<I") if mt == 2 else ("<e", "<H")
    bits = struct.unpack(u, struct.pack(f, E))[0]
    return struct.unpack(f, struct.pack(u, bits - 1))[0] if bits else 0.0


def fit_rule(xs: list, es: list, mt: int):
    """Encoder policy, not part of the format: find (arith, a, b) so that Rule reproduces most
    magnitudes. Candidates: the ratio of the first point (b = 0), then an interior point of
    the 2-variable LP  lo_E < a*x + b <= E  (a, b >= 0), reduced to the extreme x per magnitude."""
    cands = []
    for x, E in zip(xs, es):
        if 0 < x < INF and 0 < E < INF:
            cands.append((EXACT, E / x, 0.0))
            break
    cls = {}
    for x, E in zip(xs, es):
        if 0 < E < INF and 0 <= x < INF:
            c = cls.get(E)
            if c is None:
                cls[E] = [x, x]
            elif x < c[0]:
                c[0] = x
            elif x > c[1]:
                c[1] = x
    items = sorted(cls.items())
    if len(items) > 512:
        step = len(items) / 512
        items = [items[int(i * step)] for i in range(512)] + [items[-1]]
    hi = [(E, c[1]) for E, c in items]
    lo = [(_lo(E, mt), c[0]) for E, c in items]
    pos = [E / xm for E, xm in hi if xm > 0]
    if pos:
        amax = min(pos)

        def F(a):
            return min(E - a * xm for E, xm in hi) - max(0.0, max(L - a * xn for L, xn in lo))

        l, r = 0.0, amax
        for _ in range(200):
            m1, m2 = l + (r - l) / 3, r - (r - l) / 3
            if F(m1) < F(m2):
                l = m1
            else:
                r = m2
        a = (l + r) / 2
        if F(a) > 0:
            blo = max(0.0, max(L - a * xn for L, xn in lo))
            bhi = min(E - a * xm for E, xm in hi)
            if blo == 0.0:
                cands.append((EXACT, a, 0.0))
            cands += [(EXACT, a, (blo + bhi) / 2), (BA64, a, (blo + bhi) / 2)]
    cands = [c for c in cands if math.isfinite(c[1]) and math.isfinite(c[2]) and c[1] >= 0 and c[2] >= 0]
    if not cands:
        return None
    idx = range(0, len(xs), max(1, len(xs) // 256))
    best = min(cands, key=lambda c: sum(Rule(c[0], c[1], c[2], mt).mag(xs[i]) != es[i] for i in idx))
    return Rule(best[0], best[1] + 0.0, best[2] + 0.0, mt)


def choose_bound(vals, js, data):
    """Encoder policy for one bound shape class: returns (per-member template record, per-member mode)."""
    b0 = vals[js[0]]["bound"]
    mt = xf.MTYPE_CODE[b0["mtype"]]
    sz = msize(mt)
    fl = [_mags(vals[j]["bound"]) for j in js]
    keys = [struct.pack(f"<{len(m)}d", *m) for m in fl]
    distinct = list(dict.fromkeys(keys))
    forward = b0["sense"] == "forward"
    total = sum(len(m) for m in fl)
    allv = {x for m in fl for x in m}
    opts = []  # (cost, preference, name)
    if len(distinct) == 1:
        opts.append((len(fl[0]) * sz, 0, "explicit"))
    elif len(distinct) <= 64:
        d = len(distinct)
        one = {k: len(xf.enc_bound({**b0, "eps": m})) for k, m in zip(keys, fl)}
        opts.append((sum(one.values()) + len(js) * max(1, (d - 1).bit_length()) / 8, 2, "split"))
    if MAGS_LEVEL >= 1 and forward and b0["gran"] != "tensor" and len(allv) == 1:
        opts.append((sz + 4, 1, "const"))
    rule = None
    if len(distinct) > 1:
        col = total * sz
        if MAGS_LEVEL >= 1 and mt == 4 and total:
            codes = [xf.enc_mag(x, 4)[0] for m in fl for x in m]
            col = min(col, 3 + (total * (max(codes) - min(codes)).bit_length() + 7) // 8)
        opts.append((col, 4, "column"))
        els = {}
        if MAGS_LEVEL >= 2 and forward and all(len(m) == xf.elem_count(vals[j]["repr"]["dims"]) for j, m in zip(js, fl)):
            els = {j: elements(vals[j]["repr"], data[j]) for j in js}
        if els and all(x is not None for x in els.values()):
            xs = [abs(float(x)) if isinstance(x, int) else abs(x) for j in js for x in els[j]]
            es = [x for m in fl for x in m]
            rule = fit_rule(xs, es, mt)
            if rule is not None:
                exc = sum(rule.mag(x) != E for x, E in zip(xs, es))
                opts.append((22 + exc * (2 + sz), 3, "rule"))
    _, _, how = min(opts)
    if how in ("explicit", "split"):
        return [xf.enc_bound(vals[j]["bound"]) for j in js], [None] * len(js)
    if how == "const":
        r = enc_bound_tpl(b0, enc_uv(CONST) + xf.enc_mag(next(iter(allv)), mt))
        return [r] * len(js), [None] * len(js)
    if how == "column":
        r = enc_bound_tpl(b0, enc_uv(COLUMN))
        return [r] * len(js), [("col", m, mt) for m in fl]
    r = enc_bound_tpl(b0, rule.body())
    modes = []
    for j, m in zip(js, fl):
        exc = [(i, E) for i, (x, E) in enumerate(zip(els[j], m)) if rule.mag(x) != E]
        modes.append(("rule", exc, mt, len(m)))
    return [r] * len(js), modes


def _index(recs):
    lst, idx, pos = [], [], {}
    for r in recs:
        k = pos.get(r)
        if k is None:
            k = pos[r] = len(lst)
            lst.append(r)
        idx.append(k)
    return lst, idx


def enc_group(vals: list) -> bytes:
    n = len(vals)
    rrec = [xf.enc_repr({"t": "REPR", **v["repr"]}) for v in vals]
    data = [bytes(v["data"]) for v in vals]
    digs = None
    if any("inputs" in v["prov"] for v in vals):
        canon = {}
        for r, v in zip(rrec, vals):
            if r not in canon:
                canon[r] = xf.canonical_repr_bytes({"t": "REPR", **v["repr"]})
        digs = [hashlib.sha256(canon[r] + enc_record(DATA, 1, d)).hexdigest() for r, d in zip(rrec, data)]

    # provenance templates: one per (PROV minus INPUTS and SEED); shared INPUTS prefix and SEED in the template
    ptpl, links, seeds = [None] * n, [None] * n, [None] * n
    classes = {}
    for j, v in enumerate(vals):
        base = {k: v["prov"][k] for k in v["prov"] if k not in ("inputs", "seed")}
        classes.setdefault(json.dumps(base, sort_keys=True), (base, []))[1].append(j)
    for base, js in classes.values():
        ins = [vals[j]["prov"].get("inputs") for j in js]
        prefix = None
        if all(i is not None for i in ins):
            prefix = list(ins[0])
            for i in ins[1:]:
                k = 0
                while k < len(prefix) and k < len(i) and prefix[k] == i[k]:
                    k += 1
                del prefix[k:]
        sd = [vals[j]["prov"].get("seed") for j in js]
        same = all(s == sd[0] for s in sd)
        r = enc_prov_tpl(base, prefix, sd[0] if same else None)
        for j, i, s in zip(js, ins, sd):
            ptpl[j] = r
            links[j] = (list(i[len(prefix):]) or None) if prefix is not None else (None if i is None else list(i))
            seeds[j] = None if same else s

    # bound templates, by shape (everything but the magnitudes)
    btpl, bmode = [None] * n, [None] * n
    bcls = {}
    for j, v in enumerate(vals):
        b = v["bound"]
        full = b["kind"] in ("exact", "unknown", "dist.moments")
        bcls.setdefault((full, _bkey(b, () if full else ("eps",))), []).append(j)
    for (full, _), js in bcls.items():
        if full:
            r = xf.enc_bound(vals[js[0]]["bound"])
            for j in js:
                btpl[j] = r
            continue
        recs, modes = choose_bound(vals, js, data)
        for j, r, m in zip(js, recs, modes):
            btpl[j], bmode[j] = r, m

    R, ri = _index(rrec)
    B, bi = _index(btpl)
    P, pi = _index(ptpl)

    # lineage: an input that is an earlier member of this root group becomes a sibling reference
    dtab, dpos, codes, seen = [], {}, [None] * n, {}
    for j in range(n):
        if links[j] is not None:
            cs = []
            for d in links[j]:
                k = seen.get(d) if SIBLINGS else None
                if k is not None:
                    cs.append(2 * (j - k - 1))
                else:
                    t = dpos.get(d)
                    if t is None:
                        t = dpos[d] = len(dtab)
                        dtab.append(d)
                    cs.append(2 * t + 1)
            codes[j] = cs
        if digs is not None:
            seen[digs[j]] = j

    def members(J):
        parts = []
        for field, lst, idx in ((0, R, ri), (1, B, bi), (2, P, pi)):
            L = len(lst)
            sel = [idx[j] for j in J]
            if L >= 2 and any(s != L - 1 for s in sel):
                w = (L - 1).bit_length()
                parts.append((SEL, rec(SEL, enc_uv(field) + enc_uv(w) + pack_bits(sel, w))))
        col = [(x, bmode[j][2]) for j in J if bmode[j] and bmode[j][0] == "col" for x in bmode[j][1]]
        if col:
            raw = b"".join(xf.enc_mag(x, mt) for x, mt in col)
            body = enc_uv(0) + raw
            if MAGS_LEVEL >= 1 and all(mt == 4 for _, mt in col):
                cs = list(raw)
                base = min(cs)
                w = (max(cs) - base).bit_length()
                packed = enc_uv(1) + enc_uv(base) + enc_uv(w) + pack_bits([c - base for c in cs], w)
                body = packed if len(packed) < len(body) else body
            parts.append((MAGCOL, rec(MAGCOL, body)))
        exc, off = [], 0
        for j in J:
            if bmode[j] and bmode[j][0] == "rule":
                exc += [(off + i, E, bmode[j][2]) for i, E in bmode[j][1]]
                off += bmode[j][3]
        if exc:
            body, prev = enc_uv(len(exc)), -1
            for q, E, mt in exc:
                body += enc_uv(q - prev - 1) + xf.enc_mag(E, mt)
                prev = q
            parts.append((MAGX, rec(MAGX, body)))
        if any(codes[j] is not None for j in J):
            body = b"".join(enc_uv(0) if codes[j] is None else enc_uv(len(codes[j]) + 1) + b"".join(map(enc_uv, codes[j])) for j in J)
            parts.append((LINKS, rec(LINKS, body)))
        parts.append((PAYLOAD, rec(PAYLOAD, b"".join(data[j] for j in J))))
        sd = [seeds[j] for j in J]
        if any(s is not None for s in sd):
            body = enc_uv(0) + b"".join(enc_uv(0) if s is None else enc_uv(len(s) // 2 + 1) + bytes.fromhex(s) for s in sd)
            if MAGS_LEVEL >= 1 and all(s is not None and len(s) == len(sd[0]) and len(s) for s in sd):
                w = len(sd[0]) // 2
                ints = [int(s, 16) for s in sd]
                if w <= 32 and all((ints[0] + i) % (1 << (8 * w)) == x for i, x in enumerate(ints)):
                    body = enc_uv(1) + enc_uv(w) + bytes.fromhex(sd[0])
            parts.append((SEEDS, rec(SEEDS, body)))
        return rec(MEMBERS, enc_uv(len(J)) + xf.enc_children(parts, {}))

    parts = [(REPR, r) for r in R] + [(BOUND, b) for b in B] + [(PROV, p) for p in P]
    if dtab:
        parts.append((DTAB, rec(DTAB, enc_uv(len(dtab)) + b"".join(bytes.fromhex(d) for d in dtab))))
    if SUBGROUP and n > SUBGROUP:
        for s in range(0, n, SUBGROUP):
            J = range(s, min(n, s + SUBGROUP))
            parts.append((GROUP, rec(GROUP, enc_uv(len(J)) + members(J))))
    else:
        parts.append((MEMBERS, members(range(n))))
    return rec(GROUP, enc_uv(n) + xf.enc_children(parts, {}))


# ================================================================ decoder ==
XCTX = xf.Ctx()


def _std(t):
    return lambda b, s, e, st: xf.parse_body(t, b, s, e, XCTX, 3)


P_NOTE = _std(NOTE)


def kids(buf, pos, end, allowed: dict, repeatable: set):
    """A child sequence under eca.xf sec 3 rules 1-5 and 8. Returns (type, obj, None, known) tuples."""
    out, last = [], -1
    while pos < end:
        t, v, bs, be, start = read_header(buf, pos, end)
        if t < last:
            raise XFError("E_ORDER", f"type {t} after {last}", start)
        if t == last and t in allowed and t not in repeatable:
            raise XFError("E_DUPLICATE", f"type {t}", start)
        last, pos = t, be
        known = t in xf.KNOWN_VERSIONS or t in MINE

        def skipped():
            return (t, {"t": xf._I(t), "v": xf._I(v), "body": bytes(buf[bs:be]).hex()}, None, False)
        if not known or t not in allowed:
            if t & 1:
                out.append(skipped())
                continue
            raise XFError("E_UNKNOWN_CRITICAL" if not known else "E_UNEXPECTED", f"type {t}", start)
        if v != 1:
            if t & 1:
                out.append(skipped())
                continue
            raise XFError("E_VERSION", f"type {t} v{v}", start)
        if t & 1:
            try:
                obj = allowed[t](buf, bs, be, start)
            except XFError:  # rule 8: a malformed known safe-to-ignore record is skipped
                out.append(skipped())
                continue
        else:
            obj = allowed[t](buf, bs, be, start)
        out.append((t, obj, None, True))
    return out


def notes_only(buf, pos, end):
    return kids(buf, pos, end, {NOTE: P_NOTE}, {NOTE})


class Root:
    """Flat value list of one root GROUP: the scope of sibling references."""

    def __init__(self):
        self.vals, self.canon, self.data, self.dig = [], [], [], []

    def digest(self, k: int) -> str:  # memoised: each member is hashed at most once
        if self.dig[k] is None:
            self.dig[k] = hashlib.sha256(self.canon[k] + enc_record(DATA, 1, self.data[k])).hexdigest()
        return self.dig[k]


class Scope:
    """In-scope template lists, appended by each GROUP and truncated when it ends."""

    def __init__(self):
        self.R, self.B, self.P, self.D = [], [], [], []


def parse_bound_tpl(buf, bs, be):
    pos = bs
    k, pos = dec_uv(buf, pos, be)
    kind = xf._code(k, xf.KINDS, "kind", bs)
    s, pos = dec_uv(buf, pos, be)
    sense = xf._code(s, xf.SENSES, "sense", bs)
    d, pos = dec_uv(buf, pos, be)
    obj = {"kind": kind, "sense": sense, "derivation": xf._code(d, xf.DERIVS, "derivation", bs)}
    mt, msz, cnt = None, 0, 0
    if kind not in ("exact", "unknown"):
        nm, pos = dec_uv(buf, pos, be)
        obj["norm"] = xf._code(nm, xf.NORMS, "norm", bs)
        gran, bdims, pos = xf.parse_gran(buf, pos, be, bs)
        obj["gran"] = gran
        if bdims is not None:
            obj["block"] = bdims
        mt, pos = dec_uv(buf, pos, be)
        obj["mtype"], msz = xf._code(mt, xf.MTYPES, "mtype", bs)
        cnt, pos = dec_uv(buf, pos, be)
        need(cnt, msz * (2 if kind == "dist.moments" else 1), pos, be, "magnitudes")
        mags = []
        for _ in range(cnt):
            raw, pos = take(buf, pos, be, msz, "magnitudes")
            mags.append(xf._diag(xf.dec_mag(raw, mt, pos)))
        obj["eps"] = mags
        if kind in ("prob.abs", "prob.rel"):
            raw, pos = take(buf, pos, be, 8, "delta")
            delta = struct.unpack("<d", raw)[0]
            if not (0.0 <= delta <= 1.0) or math.copysign(1.0, delta) < 0:
                raise XFError("E_DOMAIN", "delta", bs)
            obj["delta"] = delta
            sc, pos = dec_uv(buf, pos, be)
            obj["scope"] = xf._code(sc, xf.SCOPES, "scope", bs)
        if kind == "dist.moments":
            if obj["norm"] != "max":
                raise XFError("E_DOMAIN", "dist.moments norm", bs)
            fa, pos = dec_uv(buf, pos, be)
            obj["family"] = xf._code(fa, xf.FAMILIES, "family", bs)
            co, pos = dec_uv(buf, pos, be)
            obj["corr"] = xf._code(co, xf.CORRS, "corr", bs)
            sig = []
            for _ in range(cnt):
                raw, pos = take(buf, pos, be, msz, "sigmas")
                sig.append(xf._diag(xf.dec_mag(raw, mt, pos)))
            obj["mu"] = obj.pop("eps")
            obj["sigma"] = sig
    if sense == "backward" and kind not in ("abs", "prob.abs"):
        raise XFError("E_DOMAIN", "backward sense needs abs or prob.abs", bs)
    box = {}

    def p_mags(b, s, e, start):
        if kind in ("exact", "unknown", "dist.moments"):
            raise XFError("E_DOMAIN", "MAGS on a kind without (single) magnitudes", s)
        mode, p = dec_uv(b, s, e)
        if mode == CONST:
            raw, p = take(b, p, e, msz, "MAGS constant")
            box["m"] = (CONST, xf.dec_mag(raw, mt, p))
        elif mode == RULE:
            ar, p = dec_uv(b, p, e)
            if ar > BA64:
                raise XFError("E_DOMAIN", "MAGS arith", s)
            raw, p = take(b, p, e, 16, "MAGS rule")
            a, c = struct.unpack("<dd", raw)
            for z in (a, c):
                if not math.isfinite(z) or z < 0 or math.copysign(1.0, z) < 0:
                    raise XFError("E_DOMAIN", "MAGS rule coefficient", s)
            box["m"] = (RULE, Rule(ar, a, c, mt))
        elif mode == COLUMN:
            box["m"] = (COLUMN, None)
        else:
            raise XFError("E_DOMAIN", "MAGS mode", s)
        notes_only(b, p, e)
        return {"mode": mode}

    ch = kids(buf, pos, be, {NOTE: P_NOTE, EVIDENCE: _std(EVIDENCE), MAGS: p_mags}, {NOTE, EVIDENCE})
    ev = xf._listed(ch, EVIDENCE)
    if ev:
        obj["evidence"] = ev
    xf._attach(obj, ch, listed=(NOTE, EVIDENCE))
    m = box.get("m")
    if m is not None:
        if cnt != 0:
            raise XFError("E_DOMAIN", "template BOUND with MAGS carries magnitudes", bs)
        if m[0] in (CONST, RULE) and sense == "backward":
            raise XFError("E_DOMAIN", "CONST/RULE need sense forward", bs)
        if m[0] == CONST and obj["gran"] == "tensor":
            raise XFError("E_NONCANONICAL", "CONST on a tensor bound: write the magnitude", bs)
    return obj, m, mt


def parse_group(buf, bs, be, sc: Scope, root: Root) -> None:
    nv, pos = dec_uv(buf, bs, be)
    marks = (len(sc.R), len(sc.B), len(sc.P), len(sc.D))
    first = len(root.vals)

    def add(lst, entry, raw, start):
        if any(e["raw"] == raw for e in lst):
            raise XFError("E_DUPLICATE", "template identical to one in scope", start)
        entry.update(raw=raw, used=0)
        lst.append(entry)

    def p_repr(b, s, e, start):
        o = xf.parse_body(REPR, b, s, e, XCTX, 3)
        dims = [int(x) for x in o["dims"]]
        et = xf.ETYPE_CODE[o["etype"]]
        add(sc.R, {"obj": o, "canon": xf.canonical_repr_bytes(o), "dims": dims, "n": xf.elem_count(dims),
                   "size": xf.data_size(et, dims)}, bytes(b[start:e]), start)
        return o

    def p_bound(b, s, e, start):
        o, m, mt = parse_bound_tpl(b, s, e)
        add(sc.B, {"obj": o, "mags": m, "mt": mt}, bytes(b[start:e]), start)
        return o

    def p_prov(b, s, e, start):
        o = xf.parse_body(PROV, b, s, e, XCTX, 3)
        add(sc.P, {"obj": o}, bytes(b[start:e]), start)
        return o

    def p_dtab(b, s, e, start):
        c, p = dec_uv(b, s, e)
        if c == 0:
            raise XFError("E_NONCANONICAL", "empty DTAB", s)
        need(c, 32, p, e, "DTAB")
        have = {x["hex"] for x in sc.D}
        for _ in range(c):
            raw, p = take(b, p, e, 32, "DTAB digest")
            if raw.hex() in have:
                raise XFError("E_DUPLICATE", "DTAB digest", s)
            have.add(raw.hex())
            sc.D.append({"hex": raw.hex(), "used": 0})
        notes_only(b, p, e)
        return {}

    allowed = {REPR: p_repr, BOUND: p_bound, PROV: p_prov, NOTE: P_NOTE, DTAB: p_dtab,
               GROUP: lambda b, s, e, st: parse_group(b, s, e, sc, root),
               MEMBERS: lambda b, s, e, st: parse_members(b, s, e, sc, root)}
    ch = kids(buf, pos, be, allowed, {REPR, BOUND, PROV, NOTE, GROUP})
    if not any(k and t in (GROUP, MEMBERS) for t, _, _, k in ch):
        raise XFError("E_MISSING", "GROUP without values", bs)
    if len(root.vals) - first != nv:
        raise XFError("E_SHAPE", f"GROUP declares {nv} values, holds {len(root.vals) - first}", bs)
    for lst, m in zip((sc.R, sc.B, sc.P, sc.D), marks):
        if any(not x["used"] for x in lst[m:]):
            raise XFError("E_NONCANONICAL", "template or digest defined but never used", bs)
        del lst[m:]


def parse_members(buf, bs, be, sc: Scope, root: Root) -> None:
    n, pos = dec_uv(buf, bs, be)
    if n == 0:
        raise XFError("E_DOMAIN", "MEMBERS n = 0", bs)
    if n > LIMIT_MEMBERS:
        raise XFError("E_LIMIT", "MEMBERS n", bs)
    lists = (sc.R, sc.B, sc.P)
    sel = [None, None, None]
    st = {"field": -1, "res": None, "col": None, "exc": [], "links": None, "pay": None, "seeds": None}

    def p_sel(b, s, e, start):
        if st["res"] is not None:
            raise AssertionError("SEL after resolution")
        f, p = dec_uv(b, s, e)
        if f > 2:
            raise XFError("E_DOMAIN", "SEL field", s)
        if f <= st["field"]:
            raise XFError("E_ORDER" if f < st["field"] else "E_DUPLICATE", "SEL field order", s)
        st["field"] = f
        w, p = dec_uv(b, p, e)
        L = len(lists[f])
        if L < 2 or w != (L - 1).bit_length():
            raise XFError("E_NONCANONICAL", "SEL over a one-entry list, or width not minimal", s)
        raw, p = take(b, p, e, (n * w + 7) // 8, "SEL bits")
        idx = unpack_bits(raw, n, w, s)
        if any(i >= L for i in idx):
            raise XFError("E_REF", "SEL index", s)
        if all(i == L - 1 for i in idx):
            raise XFError("E_NONCANONICAL", "SEL equal to the default", s)
        notes_only(b, p, e)
        sel[f] = idx
        return {}

    def resolve():
        """Selection, run before the first child after the SEL children (or after the sequence)."""
        if st["res"] is None:
            for lst in lists:
                if not lst:
                    raise XFError("E_MISSING", "no template in scope", bs)
            res = []
            cols = [sel[f] or [len(lists[f]) - 1] * n for f in range(3)]
            for j in range(n):
                r, b_, p = sc.R[cols[0][j]], sc.B[cols[1][j]], sc.P[cols[2][j]]
                r["used"] = b_["used"] = p["used"] = 1
                bo, g = b_["obj"], 0
                if bo["kind"] not in ("exact", "unknown"):
                    if bo["sense"] == "backward":
                        g = 2 if b_["mags"] else len(bo["eps"])
                    else:
                        if bo["gran"] == "block" and len(bo["block"]) != len(r["dims"]):
                            raise XFError("E_SHAPE", "bound block rank", bs)
                        g = xf.granule_count(bo["gran"], r["dims"], bo.get("block"))
                res.append((r, b_, p, g))
            st["res"] = res
        return st["res"]

    def p_magcol(b, s, e, start):
        res = resolve()
        cols = [(j, bt["mt"], g) for j, (_, bt, _, g) in enumerate(res) if bt["mags"] and bt["mags"][0] == COLUMN]
        if not cols:
            raise XFError("E_NONCANONICAL", "MAGCOL without COLUMN members", s)
        form, p = dec_uv(b, s, e)
        out = {}
        if form == 0:
            for j, mt, g in cols:
                sz = msize(mt)
                raw, p = take(b, p, e, g * sz, "MAGCOL")
                out[j] = [xf._diag(xf.dec_mag(raw[i * sz:(i + 1) * sz], mt, p)) for i in range(g)]
        elif form == 1:
            if any(mt != 4 for _, mt, _ in cols):
                raise XFError("E_DOMAIN", "packed MAGCOL needs e8", s)
            base, p = dec_uv(b, p, e)
            w, p = dec_uv(b, p, e)
            tot = sum(g for _, _, g in cols)
            if base > 255 or w > 8:
                raise XFError("E_DOMAIN", "MAGCOL base/width", s)
            raw, p = take(b, p, e, (tot * w + 7) // 8, "MAGCOL bits")
            offs = unpack_bits(raw, tot, w, s)
            if not tot or min(offs) != 0 or max(offs).bit_length() != w:
                raise XFError("E_NONCANONICAL", "MAGCOL base not the minimum, or width not minimal", s)
            if base + max(offs) > 255:
                raise XFError("E_DOMAIN", "MAGCOL code > 255", s)
            k = 0
            for j, _, g in cols:
                out[j] = [xf._diag(xf.dec_mag(bytes([base + o]), 4, p)) for o in offs[k:k + g]]
                k += g
        else:
            raise XFError("E_DOMAIN", "MAGCOL form", s)
        notes_only(b, p, e)
        st["col"] = out
        return {}

    def p_magx(b, s, e, start):
        res = resolve()
        rmem = [(j, bt["mt"], g) for j, (_, bt, _, g) in enumerate(res) if bt["mags"] and bt["mags"][0] == RULE]
        cum, tot = [], 0
        for _, _, g in rmem:
            cum.append(tot)
            tot += g
        c, p = dec_uv(b, s, e)
        if c == 0:
            raise XFError("E_NONCANONICAL", "empty MAGX", s)
        need(c, 2, p, e, "MAGX")
        prev, out = -1, []
        for _ in range(c):
            gap, p = dec_uv(b, p, e)
            q = prev + 1 + gap
            if q >= tot:
                raise XFError("E_SHAPE", "MAGX position beyond the RULE granules", s)
            i = bisect.bisect_right(cum, q) - 1
            j, mt, _ = rmem[i]
            raw, p = take(b, p, e, msize(mt), "MAGX magnitude")
            out.append((j, q - cum[i], xf._diag(xf.dec_mag(raw, mt, p))))
            prev = q
        notes_only(b, p, e)
        st["exc"] = out
        return {}

    def p_links(b, s, e, start):
        res = resolve()
        flat0, ent, p = len(root.vals), [], s
        for j in range(n):
            c, p = dec_uv(b, p, e)
            if c == 0:
                ent.append(None)
                continue
            need(c - 1, 1, p, e, "LINKS items")
            if c == 1 and "inputs" in res[j][2]["obj"]:
                raise XFError("E_NONCANONICAL", "empty LINKS entry under a template INPUTS", s)
            items = []
            for _ in range(c - 1):
                code, p = dec_uv(b, p, e)
                k = code >> 1
                if code & 1:
                    if k >= len(sc.D):
                        raise XFError("E_REF", "DTAB index", s)
                    sc.D[k]["used"] = 1
                    items.append(sc.D[k]["hex"])
                else:
                    tgt = flat0 + j - (k + 1)
                    if tgt < 0:
                        raise XFError("E_REF", "sibling reference before the root GROUP", s)
                    items.append(tgt)
            ent.append(items)
        if all(x is None for x in ent):
            raise XFError("E_NONCANONICAL", "LINKS with only empty entries", s)
        notes_only(b, p, e)
        st["links"] = ent
        return {}

    def p_payload(b, s, e, start):
        res = resolve()
        if e - s != sum(r["size"] for r, _, _, _ in res):
            raise XFError("E_LENGTH", "PAYLOAD length", s)
        st["pay"] = bytes(b[s:e])
        return {}

    def p_seeds(b, s, e, start):
        res = resolve()
        form, p = dec_uv(b, s, e)
        out = []
        if form == 0:
            for j in range(n):
                c, p = dec_uv(b, p, e)
                if c == 0:
                    out.append(None)
                    continue
                raw, p = take(b, p, e, c - 1, "seed")
                out.append(raw.hex())
            if all(x is None for x in out):
                raise XFError("E_NONCANONICAL", "SEEDS all empty", s)
        elif form == 1:
            w, p = dec_uv(b, p, e)
            if not 1 <= w <= 32:
                raise XFError("E_DOMAIN", "SEEDS width", s)
            raw, p = take(b, p, e, w, "SEEDS start")
            s0 = int.from_bytes(raw, "big")
            out = [((s0 + j) % (1 << (8 * w))).to_bytes(w, "big").hex() for j in range(n)]
        else:
            raise XFError("E_DOMAIN", "SEEDS form", s)
        for j, x in enumerate(out):
            if x is not None and "seed" in res[j][2]["obj"]:
                raise XFError("E_DUPLICATE", "seed in both template and SEEDS", s)
        notes_only(b, p, e)
        st["seeds"] = out
        return {}

    allowed = {NOTE: P_NOTE, SEL: p_sel, MAGCOL: p_magcol, MAGX: p_magx, LINKS: p_links, PAYLOAD: p_payload, SEEDS: p_seeds}
    ch = kids(buf, pos, be, allowed, {NOTE, SEL})
    if not any(k and t == PAYLOAD for t, _, _, k in ch):
        raise XFError("E_MISSING", "PAYLOAD", bs)
    res = resolve()
    if st["col"] is None and any(bt["mags"] and bt["mags"][0] == COLUMN for _, bt, _, _ in res):
        raise XFError("E_MISSING", "MAGCOL", bs)

    # per-member cross-checks (eca.xf sec 4 rule 3 order), then expansion
    pay, off, ex = st["pay"], 0, 0
    exc = st["exc"]
    for j, (r, bt, pt, g) in enumerate(res):
        d = pay[off:off + r["size"]]
        off += r["size"]
        ro, bo, po = r["obj"], bt["obj"], pt["obj"]
        if ro["etype"] == "trit5":
            for i, byte in enumerate(d):
                if byte >= 243:
                    raise XFError("E_DOMAIN", "trit5 byte >= 243", bs)
                if i == len(d) - 1 and r["n"] % 5 and any(dg != 1 for dg in xf.trit_digits(byte)[r["n"] % 5:]):
                    raise XFError("E_DOMAIN", "trit5 padding", bs)
        mode = bt["mags"][0] if bt["mags"] else None
        eps = None
        if bo["kind"] not in ("exact", "unknown"):
            if bo["sense"] == "backward":
                if po["op"] != "linalg.solve" or bo["gran"] != "tensor":
                    raise XFError("E_DOMAIN", "backward sense only for linalg.solve, tensor", bs)
                if g != 2:
                    raise XFError("E_SHAPE", "backward solve bound needs 2 magnitudes", bs)
            elif mode is None and len(bo["eps"] if "eps" in bo else bo["mu"]) != g:
                raise XFError("E_SHAPE", "bound magnitude count", bs)
            elif mode == RULE and g != r["n"]:
                raise XFError("E_SHAPE", "RULE needs one element per granule", bs)
            if mode == CONST:
                eps = [xf._diag(bt["mags"][1])] * g
            elif mode == COLUMN:
                eps = st["col"][j]
            elif mode == RULE:
                xs = elements(ro, d)
                if xs is None:
                    raise XFError("E_DOMAIN", "RULE on an etype without exact binary64 elements", bs)
                rule = bt["mags"][1]
                eps = [xf._diag(rule.mag(x)) for x in xs]
                while ex < len(exc) and exc[ex][0] == j:
                    _, i, m = exc[ex]
                    if eps[i] == m:
                        raise XFError("E_NONCANONICAL", "MAGX entry equal to the RULE value", bs)
                    eps[i] = m
                    ex += 1
        # expansion: the draft.2 inline VALUE of this member
        root.canon.append(r["canon"])
        root.data.append(d)
        root.dig.append(None)
        rep = {x: ro[x] for x in ro if x not in ("t", "notes", "unknown")}
        rep["dims"] = list(rep["dims"])
        bound = {x: bo[x] for x in bo if x not in ("notes", "unknown")}
        if eps is not None:
            bound["eps"] = eps
        elif "eps" in bound:
            bound["eps"] = list(bound["eps"])
        prov = {x: po[x] for x in ("origin", "producer", "op")}
        tin = po["inputs"]["digests"] if "inputs" in po else None
        li = st["links"][j] if st["links"] else None
        if li is not None:
            prov["inputs"] = list(tin or []) + [root.digest(x) if isinstance(x, int) else x for x in li]
        elif tin is not None:
            prov["inputs"] = list(tin)
        sd = st["seeds"][j] if st["seeds"] else None
        if sd is not None:
            prov["seed"] = sd
        elif "seed" in po:
            prov["seed"] = po["seed"]
        if "verified" in po:
            prov["verified"] = {x: po["verified"][x] for x in ("verifier", "verdict")}
        root.vals.append({"repr": rep, "bound": bound, "prov": prov, "data": d})


def decode(b: bytes) -> list:
    buf, pos, end = memoryview(b), 0, len(b)
    if end == 0:
        raise XFError("E_FIRST", "empty stream", 0)
    ctx, out, first, label = xf.Ctx(), [], True, None
    while pos < end:
        t, v, bs, be, start = read_header(buf, pos, end)
        pos = be
        if first and t != T["HELLO"]:
            raise XFError("E_FIRST", "stream must start with HELLO", start)
        if t == T["HELLO"] and v == 1:
            if not first:
                raise XFError("E_UNEXPECTED", "second HELLO", start)
            h = xf.parse_body(t, buf, bs, be, ctx, 1)
            offers = [o for o in h["offers"] if o["contract"] == "eca.xf"]
            if h["role"] != "file" or len(offers) != 1 or len(offers[0]["versions"]) != 1:
                raise XFError("E_NO_COMMON", "prototype reads file streams with one eca.xf version", start)
            vv = offers[0]["versions"][0]
            if int(vv["major"]) != 1 or vv["label"] not in LABELS:
                raise XFError("E_NO_COMMON", f"eca.xf {vv}", start)
            label = vv["label"]
        elif t in (T["VALUE"], T["DEFS"]) and v == 1:
            m = xf.parse_body(t, buf, bs, be, ctx, 1)
            if t == T["VALUE"]:
                out.append(S.from_xf_value(m, ctx.reprs, ctx.provs))
        elif t == GROUP and v == 1 and label == "draft.3":
            root = Root()
            parse_group(buf, bs, be, Scope(), root)
            out.extend(root.vals)
        elif t & 1:
            pass  # unknown or other-version safe-to-ignore top-level record: skipped
        elif t in xf.KNOWN_VERSIONS or (t == GROUP and label == "draft.3"):
            if v != 1:
                raise XFError("E_VERSION", f"type {t} v{v}", start)
            if t != T["ERROR"]:
                raise XFError("E_UNEXPECTED", f"type {t} at top level of a file stream", start)
            xf.parse_body(t, buf, bs, be, ctx, 1)
        else:  # includes GROUP in a draft.1/draft.2 stream, as a draft.2 reader would see it
            raise XFError("E_UNKNOWN_CRITICAL", f"type {t}", start)
        first = False
    return out


def expand(b: bytes) -> list:
    """What a digest, a requirement check or a verifier sees: each value as its draft.2 inline VALUE record."""
    return [xf.enc_message(inline(v), []) for v in decode(b)]
