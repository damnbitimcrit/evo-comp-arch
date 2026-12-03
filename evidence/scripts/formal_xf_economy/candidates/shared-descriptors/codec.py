"""eca.xf economy candidate 'shared-descriptors' (see DESIGN.md).

Bound descriptors with magnitude rules (const/broadcast, scaled from the value,
explicit with packed e8), value templates, templated values, lineage by
back-reference to earlier values, and a segment seal. Every templated value
expands to exactly one eca.xf draft.2 inline VALUE; digests, requirement
checks and verifiers see only that expanded VALUE. Standard library only.

    encode(values, *, parametric=True, backrefs=True, seal=True) -> bytes
    decode(b) -> list[RichValue]
    decode_info(b) -> (values, sealed)  # sealed: leading values covered by valid SEALs
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import struct
import sys
from collections import Counter, defaultdict

_ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
import semantics as S  # noqa: E402

xf = S.xf
XFError = xf.XFError
NAME = "shared-descriptors"
WIRE = {"major": 1, "label": "draft.3"}  # proposed revision that registers these records
T = xf.T
uv, rec, dec_uv = xf.enc_uv, xf.enc_record, xf.dec_uv
INF = math.inf

# ------------------------------------------------------------- registry --
# New ids 22..29 (all must-understand, flags 00; none is a GREASE id 31+64k).
TV, TVX, MAGS, MEXC, LINKS, BDESC, VTMPL, SEAL = 0x58, 0x5C, 0x60, 0x64, 0x68, 0x6C, 0x70, 0x74
NEW = {TV: "TV", TVX: "TVX", MAGS: "MAGS", MEXC: "MEXC", LINKS: "LINKS", BDESC: "BDESC", VTMPL: "VTMPL", SEAL: "SEAL"}
KNOWN = set(xf.KNOWN_VERSIONS) | set(NEW)
TOP = {T["HELLO"], T["SELECT"], T["VALUE"], T["DEFS"], T["ERROR"], TV, TVX, SEAL}
_NOTE = ({T["NOTE"]}, {T["NOTE"]})
RULES = {  # parent: (allowed children, repeatable children)
    T["DEFS"]: ({T["REPR"], T["PROV"], T["NOTE"], BDESC, VTMPL}, {T["REPR"], T["PROV"], T["NOTE"], BDESC, VTMPL}),
    TVX: ({T["REPR"], T["REPR_REF"], T["BOUND"], T["PROV"], T["PROV_REF"], T["DIGEST"], T["NOTE"], T["SEED"],
           T["VERIFIED"], MAGS, MEXC, LINKS}, {T["NOTE"], MAGS, MEXC}),
    BDESC: ({T["EVIDENCE"], T["NOTE"]}, {T["EVIDENCE"], T["NOTE"]}),
    VTMPL: _NOTE, MAGS: _NOTE, MEXC: _NOTE, LINKS: _NOTE, SEAL: _NOTE,
}
FLOATS = {"f64": "d", "f32": "f", "f16": "e", "bf16": None}
FORMS = ["explicit", "const", "scaled"]
MSIZE = {1: 8, 2: 4, 3: 2, 4: 1}


def _err(code, what, off=None):
    raise XFError(code, what, off)


def _num(x):
    return INF if x == "inf" else float(x)


# ------------------------------------------------------------ magnitudes --
def _ru_e8(z):
    if z == 0:
        return 0.0
    if z == INF:
        return INF
    m, e = math.frexp(z)
    code = max(1, (e if m != 0.5 else e - 1) + 127)
    return INF if code > 254 else math.ldexp(1.0, code - 127)


def _ru_fmt(fmt):
    return lambda z: struct.unpack(fmt, xf.round_up_to(z, fmt))[0]


RU = {1: lambda z: z, 2: _ru_fmt("<f"), 3: _ru_fmt("<e"), 4: _ru_e8}  # Rule 7.2 conversion to mtype


def _prev(m, mt):
    """Greatest mtype value below m (m > 0 finite): RU_mt(z) == m iff _prev(m) < z <= m."""
    if mt == 4:
        return 0.0 if m <= 2.0 ** -126 else m / 2
    if mt == 1:
        return math.nextafter(m, 0.0)
    fmt, ufmt = ("<f", "<I") if mt == 2 else ("<e", "<H")
    b = struct.unpack(ufmt, struct.pack(fmt, m))[0]
    return struct.unpack(fmt, struct.pack(ufmt, b - 1))[0] if b else 0.0


def _floats(etype, data):
    n = len(data) // (8 if etype == "f64" else 4 if etype == "f32" else 2)
    if etype == "bf16":
        hs = struct.unpack(f"<{n}H", data)
        return struct.unpack(f"<{n}f", struct.pack(f"<{n}I", *[h << 16 for h in hs]))
    return struct.unpack(f"<{n}{FLOATS[etype]}", data)


def _arrays(sh):
    k = sh["kind"]
    return [] if k in ("exact", "unknown") else ["mu", "sigma"] if k == "dist.moments" else ["eps"]


def _max_gran(rep, sh):
    dims = [int(d) for d in rep["dims"]]
    if sh["gran"] == "element":
        return 1
    if sh["gran"] == "tensor":
        return xf.elem_count(dims)
    return math.prod(min(int(b), n) for b, n in zip(sh["block"], dims))


def _scaled_ok(rep, sh):
    """A scaled rule needs a float etype, forward sense, and norm max or granules of <= 1 element."""
    return rep["etype"] in FLOATS and sh["sense"] == "forward" and (sh["norm"] == "max" or _max_gran(rep, sh) <= 1)


def _granule_nus(rep, sh, data):
    """nu(x_g) for every granule: max |x_i| (exact); +inf if the granule holds a NaN or infinity (Rule 1.4)."""
    a = [abs(x) if x - x == 0 else INF for x in _floats(rep["etype"], data)]
    if sh["gran"] == "element":
        return a
    if sh["gran"] == "tensor":
        return [max(a) if a else 0.0]
    dims, b = [int(d) for d in rep["dims"]], [int(x) for x in sh["block"]]
    tiles = [-(-n // bb) for n, bb in zip(dims, b)]
    out = [0.0] * math.prod(tiles)
    for flat, v in enumerate(a):
        rem, idx, stride = flat, 0, 1
        for k in reversed(range(len(dims))):
            idx += (rem % dims[k]) // b[k] * stride
            rem //= dims[k]
            stride *= tiles[k]
        if v > out[idx]:
            out[idx] = v
    return out


def _eval(nus, mode, c, a, mt):
    """Scaled rule: eps_g = RU_mt(z), z = c*nu [+ a] in binary64, each op RN (mode 0) or BA64 up (mode 1)."""
    nx, ru, out = math.nextafter, RU[mt], []
    for nu in nus:
        if nu == INF:
            out.append(INF)
            continue
        z = c * nu
        if mode:
            z = nx(z, INF)
        if a:
            z = z + a
            if mode:
                z = nx(z, INF)
        out.append(ru(z))
    return out


def _mags_form(mags, mt):
    """Canonical MAGS form for an array: 1 bcast if >= 2 and all equal; 2 pack (e8) if smaller than raw; else 0 raw."""
    n = len(mags)
    if n >= 2 and all(m == mags[0] for m in mags):
        return 1
    if mt == 4 and n:
        codes = [xf.enc_mag(m, 4)[0] for m in mags]
        w = (max(codes) - min(codes)).bit_length()
        if w <= 7 and 2 + (n * w + 7) // 8 < n:
            return 2
    return 0


# ---------------------------------------------------------------- encoder --
def _enc_rule(r, mt):
    if r[0] == "explicit":
        return uv(0)
    if r[0] == "const":
        return uv(1) + uv(len(r[1])) + b"".join(xf.enc_mag(m, mt) for m in r[1])
    return uv(2) + uv(r[1]) + struct.pack("<dd", r[2], r[3])


def _enc_bdesc(sh, rules):
    body = uv(xf.KINDS.index(sh["kind"])) + uv(xf.SENSES.index(sh["sense"])) + uv(xf.DERIVS.index(sh["derivation"]))
    if _arrays(sh):
        mt = xf.MTYPE_CODE[sh["mtype"]]
        body += uv(xf.NORMS.index(sh["norm"])) + xf.enc_gran(sh) + uv(mt) + _enc_rule(rules[0], mt)
        if sh["kind"] in ("prob.abs", "prob.rel"):
            body += struct.pack("<d", sh["delta"]) + uv(xf.SCOPES.index(sh["scope"]))
        if sh["kind"] == "dist.moments":
            body += uv(xf.FAMILIES.index(sh["family"])) + uv(xf.CORRS.index(sh["corr"])) + _enc_rule(rules[1], mt)
    parts = [(T["EVIDENCE"], xf._enc_listed(e, T["EVIDENCE"])) for e in sh.get("evidence", [])]
    return rec(BDESC, 1, body + xf.enc_children(parts, sh))


def _enc_mags(ai, mt, mags):
    f = _mags_form(mags, mt)
    body = uv(ai) + uv(mt) + uv(len(mags)) + uv(f)
    if f == 0:
        body += b"".join(xf.enc_mag(m, mt) for m in mags)
    elif f == 1:
        body += xf.enc_mag(mags[0], mt)
    else:
        codes = [xf.enc_mag(m, 4)[0] for m in mags]
        base = min(codes)
        w = (max(codes) - base).bit_length()
        acc = 0
        for j, k in enumerate(codes):
            acc |= (k - base) << (j * w)
        body += bytes([base, w]) + acc.to_bytes((len(codes) * w + 7) // 8, "little")
    return rec(MAGS, 1, body)


def _enc_mexc(ai, mt, diff, mags):
    body, prev = uv(ai) + uv(mt) + uv(len(diff)), -1
    for j in diff:
        body += uv(j - prev - 1)
        prev = j
    return rec(MEXC, 1, body + b"".join(xf.enc_mag(mags[j], mt) for j in diff))


def _enc_links(links):
    return rec(LINKS, 1, uv(len(links)) + b"".join(uv(e) if isinstance(e, int) else b"\x00" + bytes.fromhex(e) for e in links))


def _strip(o):
    """Critical-only form: drop every safe-to-ignore part (NOTE, EVIDENCE, SEED, VERIFIED, unknown)."""
    if isinstance(o, dict):
        return {k: _strip(x) for k, x in o.items() if k not in ("notes", "unknown", "evidence", "seed", "verified")}
    return o


def _leaf(val, full=None):
    """Seal leaf: SHA-256 of the critical-only canonical expanded VALUE record."""
    c = _strip(val)
    return hashlib.sha256(full if full is not None and c == val else xf.enc_value(c, [])).digest()


def _seal_rec(h, leaves):
    hh = hashlib.sha256(h + uv(len(leaves)))
    for d in leaves:
        hh.update(d)
    h = hh.digest()
    return h, rec(SEAL, 1, uv(len(leaves)) + h)


def _cost(acts, preds, mt, ai):
    tot = 0
    for i, act in acts.items():
        pr = preds[i]
        if act != pr:
            diff = [j for j, (x, y) in enumerate(zip(act, pr)) if x != y]
            tot += min(len(_enc_mexc(ai, mt, diff, act)), len(_enc_mags(ai, mt, act)))
    return tot


def _best_c(q, a, mt):
    """Max number of (nu, m) with RU(c*nu + a) == m in exact arithmetic, over c; returns (count, c)."""
    ev, base = [], 0
    for nu, m in q:
        lo, hi = _prev(m, mt) - a, m - a
        if nu == 0:
            base += lo < 0 <= hi
        elif hi > 0:
            ev.append((max(lo, 0.0) / nu, 1))
            ev.append((hi / nu, -1))
    ev.sort()
    best, bc, cur, i, n = -1, None, 0, 0, len(ev)
    while i < n:
        x = ev[i][0]
        while i < n and ev[i][0] == x:
            cur += ev[i][1]
            i += 1
        if i < n and cur > best:
            best, bc = cur, (x + ev[i][0]) / 2
    return best + base, bc


def _sample(acts, nus, idxs, extra=()):
    pairs = list(extra)
    for i in idxs:
        pairs += [(nu, m) for nu, m in zip(nus[i], acts[i]) if nu != INF and m != INF]
        if len(pairs) >= 3000:
            break
    return pairs


def _fit(pairs, mt):
    """Encoder policy: find (mode, c, a) reproducing most magnitudes. A producer that knows its
    error model would pass it instead; the decoder never fits anything."""
    cands = [(m / nu, 0.0) for nu, m in pairs[:64] if nu > 0 and m > 0][:4]
    q = [p for p in pairs if p[1] > 0]
    if mt != 1 and q:
        cands.append((_best_c(q, 0.0, mt)[1], 0.0))
        lo, hi, best = 0.0, min(q)[1], None
        for _ in range(4):  # grid refinement over the additive floor a
            step = (hi - lo) / 16
            for k in range(17):
                a = lo + k * step
                if a > 0:
                    cnt, c = _best_c(q, a, mt)
                    if c and (best is None or cnt > best[0]):
                        best = (cnt, a, c)
            if best is None or step <= 0:
                break
            lo, hi = max(best[1] - step, 0.0), best[1] + step
        if best:
            cands.append((best[2], best[1]))
    top, nl = None, [p[0] for p in pairs]
    for c, a in cands:
        if c is None or not (0 < c < INF and 0 <= a < INF):
            continue
        for mode in (0, 1):
            hits = sum(p[1] == y for p, y in zip(pairs, _eval(nl, mode, c, a, mt)))
            if top is None or hits > top[0]:
                top = (hits, mode, c, a)
    return top[1:] if top and top[0] else None


def _plan(vals, idxs, rep, sh, parametric):
    """Choose one magnitude rule per array for a (representation, bound shape) family; return
    (rules, predictions per value)."""
    mt = xf.MTYPE_CODE.get(sh.get("mtype"))
    rules, preds, nus = [], {i: [] for i in idxs}, None
    for ai, name in enumerate(_arrays(sh)):
        acts = {i: [_num(x) for x in vals[i]["bound"][name]] for i in idxs}
        top = Counter(tuple(acts[i]) for i in idxs).most_common(1)[0][0]
        cm = [top[0] if top else 0.0] if len(set(top)) <= 1 else list(top)
        pc = {i: (cm * len(acts[i]) if len(cm) == 1 else list(cm)) for i in idxs}
        cands = [(_cost(acts, pc, mt, ai), ("const", cm), pc)]
        if cands[0][0] and parametric and _scaled_ok(rep, sh):
            if nus is None:
                nus = {i: _granule_nus(rep, sh, bytes(vals[i]["data"])) for i in idxs}
            extra = []
            for _ in range(3):  # refit with the granules the previous fit missed
                r = _fit(_sample(acts, nus, idxs, extra), mt)
                if not r:
                    break
                ps = {i: _eval(nus[i], *r, mt) for i in idxs}
                cands.append((_cost(acts, ps, mt, ai), ("scaled",) + tuple(r), ps))
                miss = [(nu, m) for i in idxs for nu, m, y in zip(nus[i], acts[i], ps[i]) if m != y and nu != INF and m != INF]
                if not miss:
                    break
                extra += miss[:1000]
        if min(c[0] for c in cands):
            cands.append((sum(len(_enc_mags(ai, mt, acts[i])) for i in idxs), ("explicit",), None))
        _, rule, pr = min(cands, key=lambda c: c[0])
        rules.append(rule)
        for i in idxs:
            preds[i].append(pr[i] if pr else None)
    return rules, preds


HELLO = {"t": "HELLO", "role": "file", "nonce": "00" * 16,
         "offers": [{"contract": "eca.xf", "min": 1, "versions": [WIRE]}]}


def encode(values, *, parametric=True, backrefs=True, seal=True):
    vals = list(values)
    hello = xf.enc_message(HELLO, [])
    out = [hello]
    lineage = any(v["prov"].get("inputs") for v in vals)
    latest, an = {}, []
    for i, v in enumerate(vals):
        p, ins = v["prov"], list(v["prov"].get("inputs") or [])
        k = 0
        while k < len(ins) and ins[k] not in latest:
            k += 1  # leading inputs not produced in this stream: fixed in the template
        links = [i - latest[d] if backrefs and d in latest else d for d in ins[k:]]
        if lineage:
            latest[S.digest(v)] = i
        pt = {"t": "PROV", "origin": p["origin"], "producer": p["producer"], "op": p["op"]}
        if k:
            pt["inputs"] = {"digests": ins[:k]}
        if "verified" in p:
            pt["verified"] = dict(p["verified"])
        rep = {"t": "REPR", **v["repr"]}
        sh = {kk: x for kk, x in v["bound"].items() if kk not in ("eps", "mu", "sigma")}
        key = tuple(json.dumps(o, sort_keys=True) for o in (rep, sh, pt))
        an.append((key, rep, sh, pt, links, p.get("seed")))
    groups = defaultdict(list)
    for i, a in enumerate(an):
        groups[a[0]].append(i)
    fam = defaultdict(list)  # (repr, shape) -> values in non-singleton groups
    for key, idxs in groups.items():
        if len(idxs) > 1:
            fam[key[:2]] += idxs
    plans = {fk: _plan(vals, sorted(ix), an[ix[0]][1], an[ix[0]][2], parametric) for fk, ix in fam.items()}
    tabs, parts, tmpl = ({}, {}, {}), [], {}
    for key, idxs in groups.items():
        if len(idxs) < 2:
            continue
        _, rep, sh, pt, _, _ = an[idxs[0]]
        rules = plans[key[:2]][0]
        ids = []
        for tab, k2, t, mk in ((tabs[0], key[0], T["REPR"], lambda: xf.enc_repr(rep)),
                               (tabs[1], key[1] + json.dumps(rules), BDESC, lambda: _enc_bdesc(sh, rules)),
                               (tabs[2], key[2], T["PROV"], lambda: xf.enc_prov(pt))):
            if k2 not in tab:
                tab[k2] = len(tab)
                parts.append((t, mk()))
            ids.append(tab[k2])
        tmpl[key] = len(tmpl)
        parts.append((VTMPL, rec(VTMPL, 1, b"".join(uv(x + 1) for x in ids))))
    if parts:
        out.append(rec(T["DEFS"], 1, xf.enc_children(parts, {}, False)))
    for i, v in enumerate(vals):
        key, rep, sh, pt, links, seed = an[i]
        if key not in tmpl:
            out.append(xf.enc_value(S.to_xf_value(v), []))
            continue
        rules, preds = plans[key[:2]]
        mt, ch = xf.MTYPE_CODE.get(sh.get("mtype")), []
        for ai, name in enumerate(_arrays(sh)):
            act = [_num(x) for x in v["bound"][name]]
            if rules[ai][0] == "explicit":
                ch.append((MAGS, _enc_mags(ai, mt, act)))
                continue
            diff = [j for j, (x, y) in enumerate(zip(act, preds[i][ai])) if x != y]
            if diff:
                a, b = _enc_mexc(ai, mt, diff, act), _enc_mags(ai, mt, act)
                ch.append((MEXC, a) if len(a) <= len(b) else (MAGS, b))
        if links:
            ch.append((LINKS, _enc_links(links)))
        if seed is not None:
            ch.append((T["SEED"], rec(T["SEED"], 1, bytes.fromhex(seed))))
        data = bytes(v["data"])
        if ch:
            out.append(rec(TVX, 1, uv(tmpl[key]) + uv(len(data)) + data + xf.enc_children(ch, {}, False)))
        else:
            out.append(rec(TV, 1, uv(tmpl[key]) + data))
    if seal and tmpl:
        out.append(_seal_rec(hashlib.sha256(hello).digest(), [_leaf(S.to_xf_value(v)) for v in vals])[1])
    return b"".join(out)


# ---------------------------------------------------------------- decoder --
def _children(buf, pos, end, parent, parse):
    """eca.xf sec 3 rules 1-5 and 8 with this extension's registry. Returns [(type, obj, decoded)]."""
    allowed, repeatable = RULES[parent]
    out, last = [], -1
    while pos < end:
        t, v, bs, be, start = xf.read_header(buf, pos, end)
        if t < last:
            _err("E_ORDER", f"type {t} after {last}", start)
        if t == last and t in allowed and t not in repeatable:
            _err("E_DUPLICATE", f"type {t}", start)
        last, pos = t, be
        skip = {"t": xf._I(t), "v": xf._I(v), "body": bytes(buf[bs:be]).hex()}
        if t not in KNOWN or t not in allowed or v != 1:
            if t & 1:
                out.append((t, skip, False))
                continue
            _err("E_UNKNOWN_CRITICAL" if t not in KNOWN else "E_UNEXPECTED" if t not in allowed else "E_VERSION", str(t), start)
        if t & 1:
            try:
                out.append((t, parse(t, bs, be), True))
            except XFError:
                out.append((t, skip, False))  # rule 3.8
        else:
            out.append((t, parse(t, bs, be), True))
    return out


def _attach(obj, ch, listed=(T["NOTE"],)):
    notes = [o["text"] if k else o for t, o, k in ch if t == T["NOTE"]]
    unk = [o for t, o, k in ch if not k and t not in listed]
    if notes:
        obj["notes"] = notes
    if unk:
        obj["unknown"] = unk
    return obj


def _notes_only(buf):
    return lambda t, bs, be: xf.parse_body(t, buf, bs, be, xf.Ctx(), 3)


def _parse_rule(buf, pos, end, mt, sense, off):
    form, pos = dec_uv(buf, pos, end)
    if form == 0:
        return ("explicit",), pos
    if form == 1:
        n, pos = dec_uv(buf, pos, end)
        if n == 0:
            _err("E_DOMAIN", "const rule with no magnitude", off)
        xf.need(n, MSIZE[mt], pos, end, "const magnitudes")
        ms = []
        for _ in range(n):
            raw, pos = xf.take(buf, pos, end, MSIZE[mt], "magnitude")
            ms.append(xf.dec_mag(raw, mt, pos))
        if n >= 2 and len(set(ms)) == 1:
            _err("E_DOMAIN", "const list of equal magnitudes (use one, broadcast)", off)
        return ("const", ms), pos
    if form == 2:
        if sense == "backward":
            _err("E_DOMAIN", "scaled rule on a backward bound", off)
        mode, pos = dec_uv(buf, pos, end)
        if mode > 1:
            _err("E_DOMAIN", "scaled rule mode", off)
        raw, pos = xf.take(buf, pos, end, 16, "scaled rule constants")
        c, a = struct.unpack("<dd", raw)
        if not (0 < c < INF) or not (0 <= a < INF) or math.copysign(1.0, a) < 0:
            _err("E_DOMAIN", "scaled rule constants", off)
        return ("scaled", mode, c, a), pos
    _err("E_DOMAIN", "rule form", off)


def _parse_bdesc(buf, bs, be):
    pos = bs
    k, pos = dec_uv(buf, pos, be)
    kind = xf._code(k, xf.KINDS, "kind", bs)
    s, pos = dec_uv(buf, pos, be)
    sense = xf._code(s, xf.SENSES, "sense", bs)
    d, pos = dec_uv(buf, pos, be)
    sh, rules = {"kind": kind, "sense": sense, "derivation": xf._code(d, xf.DERIVS, "derivation", bs)}, []
    if _arrays(sh):
        nm, pos = dec_uv(buf, pos, be)
        sh["norm"] = xf._code(nm, xf.NORMS, "norm", bs)
        sh["gran"], bdims, pos = xf.parse_gran(buf, pos, be, bs)
        if bdims is not None:
            sh["block"] = bdims
        mt, pos = dec_uv(buf, pos, be)
        sh["mtype"] = xf._code(mt, xf.MTYPES, "mtype", bs)[0]
        r, pos = _parse_rule(buf, pos, be, mt, sense, bs)
        rules.append(r)
        if kind in ("prob.abs", "prob.rel"):
            raw, pos = xf.take(buf, pos, be, 8, "delta")
            sh["delta"] = struct.unpack("<d", raw)[0]
            if not (0.0 <= sh["delta"] <= 1.0) or math.copysign(1.0, sh["delta"]) < 0:
                _err("E_DOMAIN", "delta", bs)
            sc, pos = dec_uv(buf, pos, be)
            sh["scope"] = xf._code(sc, xf.SCOPES, "scope", bs)
        if kind == "dist.moments":
            if sh["norm"] != "max":
                _err("E_DOMAIN", "dist.moments norm", bs)
            fa, pos = dec_uv(buf, pos, be)
            sh["family"] = xf._code(fa, xf.FAMILIES, "family", bs)
            co, pos = dec_uv(buf, pos, be)
            sh["corr"] = xf._code(co, xf.CORRS, "corr", bs)
            r, pos = _parse_rule(buf, pos, be, mt, sense, bs)
            rules.append(r)
    if sense == "backward" and kind not in ("abs", "prob.abs"):
        _err("E_DOMAIN", "backward sense needs abs or prob.abs", bs)
    ch = _children(buf, pos, be, BDESC, _notes_only(buf))
    ev = [o["text"] if ok else o for t, o, ok in ch if t == T["EVIDENCE"]]
    if ev:
        sh["evidence"] = ev
    return {"shape": _attach(sh, ch, (T["NOTE"], T["EVIDENCE"])), "rules": rules}


def _parse_mags(buf, bs, be):
    pos = bs
    arr, pos = dec_uv(buf, pos, be)
    mt, pos = dec_uv(buf, pos, be)
    _, msz = xf._code(mt, xf.MTYPES, "mtype", bs)
    n, pos = dec_uv(buf, pos, be)
    form, pos = dec_uv(buf, pos, be)
    if form == 0:
        xf.need(n, msz, pos, be, "magnitudes")
        ms = []
        for _ in range(n):
            raw, pos = xf.take(buf, pos, be, msz, "magnitude")
            ms.append(xf.dec_mag(raw, mt, pos))
        if _mags_form(ms, mt) != 0:
            _err("E_DOMAIN", "MAGS raw where a shorter canonical form applies", bs)
        o = {"arr": arr, "mt": mt, "count": n, "mags": ms}
    elif form == 1:
        if n < 2:
            _err("E_DOMAIN", "MAGS bcast count < 2", bs)
        raw, pos = xf.take(buf, pos, be, msz, "magnitude")
        o = {"arr": arr, "mt": mt, "count": n, "bcast": xf.dec_mag(raw, mt, pos)}  # never materialized here
    elif form == 2:
        if mt != 4:
            _err("E_DOMAIN", "MAGS pack needs e8", bs)
        raw, pos = xf.take(buf, pos, be, 2, "pack header")
        base, w = raw
        if not 1 <= w <= 7:
            _err("E_DOMAIN", "pack width", bs)
        nb = (n * w + 7) // 8
        xf.need(nb, 1, pos, be, "packed magnitudes")
        raw, pos = xf.take(buf, pos, be, nb, "packed magnitudes")
        acc, mask = int.from_bytes(raw, "little"), (1 << w) - 1
        if acc >> (n * w):
            _err("E_DOMAIN", "pack padding bits", bs)
        fs = [(acc >> (j * w)) & mask for j in range(n)]
        if min(fs) != 0 or max(fs).bit_length() != w or base + max(fs) > 255 or 2 + nb >= n:
            _err("E_DOMAIN", "pack not canonical", bs)
        o = {"arr": arr, "mt": mt, "count": n, "mags": [xf.dec_mag(bytes([base + f]), 4, bs) for f in fs]}
    else:
        _err("E_DOMAIN", "MAGS form", bs)
    _children(buf, pos, be, MAGS, _notes_only(buf))
    return o


def _parse_mexc(buf, bs, be):
    pos = bs
    arr, pos = dec_uv(buf, pos, be)
    mt, pos = dec_uv(buf, pos, be)
    _, msz = xf._code(mt, xf.MTYPES, "mtype", bs)
    n, pos = dec_uv(buf, pos, be)
    if n == 0:
        _err("E_DOMAIN", "MEXC with no exception", bs)
    xf.need(n, 1 + msz, pos, be, "exceptions")
    idx, i = [], -1
    for _ in range(n):
        gap, pos = dec_uv(buf, pos, be)
        i += 1 + gap
        idx.append(i)
    ms = []
    for _ in range(n):
        raw, pos = xf.take(buf, pos, be, msz, "magnitude")
        ms.append(xf.dec_mag(raw, mt, pos))
    _children(buf, pos, be, MEXC, _notes_only(buf))
    return {"arr": arr, "mt": mt, "idx": idx, "mags": ms}


def _parse_links(buf, bs, be):
    n, pos = dec_uv(buf, bs, be)
    if n == 0:
        _err("E_DOMAIN", "LINKS with no entry", bs)
    xf.need(n, 1, pos, be, "links")
    es = []
    for _ in range(n):
        e, pos = dec_uv(buf, pos, be)
        if e == 0:
            raw, pos = xf.take(buf, pos, be, 32, "literal digest")
            e = raw.hex()
        es.append(e)
    _children(buf, pos, be, LINKS, _notes_only(buf))
    return es


class _St:
    def __init__(self, h):
        self.ctx = xf.Ctx()  # draft.2 REPR / PROV numbering
        self.bdescs, self.vtmpls = [], []
        self.vals, self.src, self.memo, self.leaves = [], [], {}, []
        self.h, self.sealed = h, 0

    def digest(self, i):  # eca.xf sec 6.6 digest of value i, computed on demand
        if i not in self.memo:
            canon, data = self.src[i]
            self.memo[i] = hashlib.sha256(canon + rec(T["DATA"], 1, data)).hexdigest()
        return self.memo[i]

    def push(self, rich, canon, data, val, full=None):
        self.vals.append(rich)
        self.src.append((canon, data))
        self.leaves.append(_leaf(val, full))


def _defs(st, buf, bs, be):
    def parse(t, b, e):
        if t == BDESC:
            st.bdescs.append(_parse_bdesc(buf, b, e))
            return st.bdescs[-1]
        if t == VTMPL:
            pos, refs = b, []
            for tab in (st.ctx.reprs, st.bdescs, st.ctx.provs):
                k, pos = dec_uv(buf, pos, e)
                if k > len(tab):
                    _err("E_REF", "VTMPL refers to an undefined definition", b)
                refs.append(k - 1 if k else None)
            _children(buf, pos, e, VTMPL, _notes_only(buf))
            st.vtmpls.append(dict(zip(("repr", "bdesc", "prov"), refs)))
            return st.vtmpls[-1]
        o = xf.parse_body(t, buf, b, e, st.ctx, 2)
        if t == T["REPR"]:
            st.ctx.reprs.append(o)
            st.ctx.repr_raw.append(xf.canonical_repr_bytes(o))
        elif t == T["PROV"]:
            st.ctx.provs.append(o)
        return o
    _children(buf, bs, be, T["DEFS"], parse)


def _expand_bound(bd, rep, data, mags, mexc):
    sh, rules = bd["shape"], bd["rules"]
    out, names = dict(sh), _arrays(sh)
    if any(a >= len(names) for a in list(mags) + list(mexc)):
        _err("E_DOMAIN", "MAGS/MEXC array index")
    if not names:
        return out
    if sh["sense"] == "backward":
        g = 2
    else:
        if sh["gran"] == "block" and len(sh["block"]) != len(rep["dims"]):
            _err("E_SHAPE", "bound block rank")
        g = xf.granule_count(sh["gran"], rep["dims"], sh.get("block"))
    mt, nus = xf.MTYPE_CODE[sh["mtype"]], None
    for ai, name in enumerate(names):
        r, M, X = rules[ai], mags.get(ai), mexc.get(ai)
        if any(o is not None and o["mt"] != mt for o in (M, X)):
            _err("E_DOMAIN", "MAGS/MEXC mtype differs from the descriptor")
        if M is not None and X is not None:
            _err("E_DUPLICATE", "MAGS and MEXC for one array")
        if r[0] == "explicit" and M is None:
            _err("E_MISSING", "explicit rule needs MAGS")
        if M is not None:
            if M["count"] != g:
                _err("E_SHAPE", "MAGS count")
            vals = [M["bcast"]] * g if "bcast" in M else M["mags"]
        else:
            if r[0] == "const":
                if len(r[1]) not in (1, g):
                    _err("E_SHAPE", "const rule length")
                vals = r[1] * g if len(r[1]) == 1 else list(r[1])
            else:
                if not _scaled_ok(rep, sh):
                    _err("E_DOMAIN", "scaled rule not applicable to this value")
                nus = nus if nus is not None else _granule_nus(rep, sh, data)
                vals = _eval(nus, r[1], r[2], r[3], mt)
            if X is not None:
                for j, m in zip(X["idx"], X["mags"]):
                    if j >= g:
                        _err("E_SHAPE", "MEXC index")
                    if vals[j] == m:
                        _err("E_DOMAIN", "MEXC entry equal to the rule's magnitude")
                    vals[j] = m
        out[name] = [xf._diag(x) for x in vals]
    return out


def _by_arr(ch, t):
    d = {}
    for tt, o, k in ch:
        if k and tt == t:
            if d and o["arr"] <= max(d):
                _err("E_DUPLICATE" if o["arr"] in d else "E_ORDER", "array index")
            d[o["arr"]] = o
    return d


def _expand(st, tmpl, data, ch, s):
    """Expansion rule (DESIGN.md sec 3): the one draft.2 VALUE that this templated value denotes."""
    if tmpl >= len(st.vtmpls):
        _err("E_REF", "template index")
    tp = st.vtmpls[tmpl]
    get = {t: o for t, o, k in ch if k and t not in (T["NOTE"], MAGS, MEXC)}

    def slot(idx, table, t_in, t_ref):
        has = [t for t in (t_in, t_ref) if t in get]
        if idx is not None:
            if has:
                _err("E_DUPLICATE", "slot filled by the template and the value")
            return table[idx], idx
        if not has:
            _err("E_MISSING", "slot left open by the template")
        if len(has) > 1:
            _err("E_DUPLICATE", "slot given twice")
        if has[0] == t_ref:
            i = int(get[t_ref]["index"])
            if i >= len(table):
                _err("E_REF", "reference index")
            return table[i], i
        return get[t_in], None

    rep, ri = slot(tp["repr"], st.ctx.reprs, T["REPR"], T["REPR_REF"])
    canon = st.ctx.repr_raw[ri] if ri is not None else xf.canonical_repr_bytes(rep)
    base, _ = slot(tp["prov"], st.ctx.provs, T["PROV"], T["PROV_REF"])
    prov = dict(base)
    if LINKS in get:
        res = []
        for e in get[LINKS]:
            if isinstance(e, int) and e > s:
                _err("E_REF", "back-reference before the stream's first value")
            res.append(e if isinstance(e, str) else st.digest(s - e))
        inp = dict(prov.get("inputs", {}))
        inp["digests"] = list(inp.get("digests", [])) + res
        prov["inputs"] = inp
    for name, t in (("seed", T["SEED"]), ("verified", T["VERIFIED"])):
        if t in get:
            if name in prov:
                _err("E_DUPLICATE", f"{name} in the template and the value")
            prov[name] = get[t]["hex"] if name == "seed" else get[t]
    if len(data) != xf.data_size(xf.ETYPE_CODE[rep["etype"]], rep["dims"]):
        _err("E_LENGTH", "data length")
    mags, mexc = _by_arr(ch, MAGS), _by_arr(ch, MEXC)
    if tp["bdesc"] is None:
        if T["BOUND"] not in get:
            _err("E_MISSING", "bound left open by the template")
        if mags or mexc:
            _err("E_DOMAIN", "MAGS/MEXC without a descriptor")
        bound = get[T["BOUND"]]
    else:
        if T["BOUND"] in get:
            _err("E_DUPLICATE", "bound given by the template and the value")
        bound = _expand_bound(st.bdescs[tp["bdesc"]], rep, data, mags, mexc)
    val = {"t": "VALUE", "repr": rep, "bound": bound, "prov": prov, "data": data.hex()}
    if T["DIGEST"] in get:
        val["digest"] = get[T["DIGEST"]]
    return _attach(val, ch), canon


def _templated(st, buf, bs, be, t):
    tmpl, pos = dec_uv(buf, bs, be)
    if t == TV:
        data, ch = bytes(buf[pos:be]), []
    else:
        dl, pos = dec_uv(buf, pos, be)
        xf.need(dl, 1, pos, be, "data")
        data, pos = xf.take(buf, pos, be, dl, "data")
        parse = {MAGS: _parse_mags, MEXC: _parse_mexc, LINKS: _parse_links}
        ch = _children(buf, pos, be, TVX, lambda tt, b, e: parse[tt](buf, b, e) if tt in parse
                       else xf.parse_body(tt, buf, b, e, st.ctx, 2))
        if not ch:
            _err("E_DOMAIN", "TVX without children (canonical form is TV)", bs)
    val, canon = _expand(st, tmpl, data, ch, len(st.vals))
    full = xf.enc_value(val, [])  # the expanded draft.2 VALUE, checked by the draft.2 rules (sec 4.3)
    mv = memoryview(full)
    _, _, vbs, vbe, _ = xf.read_header(mv, 0, len(full))
    st.push(S.from_xf_value(xf.parse_value(mv, vbs, vbe, xf.Ctx(), 1), [], []), canon, data, val, full)


def _inline(st, buf, bs, be):
    m = xf.parse_value(buf, bs, be, st.ctx, 1)
    if "repr" in m:
        rep, canon = m["repr"], xf.canonical_repr_bytes(m["repr"])
    else:
        i = int(m["repr_ref"]["index"])
        rep, canon = st.ctx.reprs[i], st.ctx.repr_raw[i]
    prov = m["prov"] if "prov" in m else st.ctx.provs[int(m["prov_ref"]["index"])]
    val = {"t": "VALUE", "repr": rep, "bound": m["bound"], "prov": prov, "data": m["data"]}
    if "digest" in m:
        val["digest"] = m["digest"]
    st.push(S.from_xf_value(m, st.ctx.reprs, st.ctx.provs), canon, bytes.fromhex(m["data"]), val)


def _legacy(b):
    reprs, provs, out = [], [], []
    for m in xf.decode_stream(b):
        if m.get("t") == "DEFS":
            for d in m["defs"]:
                (reprs if d.get("t") == "REPR" else provs).append(d)
        elif m.get("t") == "VALUE":
            out.append(S.from_xf_value(m, reprs, provs))
    return out


def decode_info(b):
    buf, end = memoryview(b), len(b)
    if end == 0:
        _err("E_FIRST", "empty stream", 0)
    t, v, bs, be, _ = xf.read_header(buf, 0, end)
    if t != T["HELLO"]:
        _err("E_FIRST", "stream must start with HELLO", 0)
    if v != 1:
        _err("E_VERSION", "HELLO", 0)
    hello = xf.parse_body(t, buf, bs, be, xf.Ctx(), 1)
    offers = [o for o in hello["offers"] if o["contract"] == "eca.xf"]
    if hello["role"] != "file":
        return _legacy(b), 0  # prototype: session streams are read by the draft.2 reference codec only
    if len(offers) != 1:
        _err("E_NO_COMMON", "no eca.xf offer", 0)
    if len(offers[0]["versions"]) != 1:
        _err("E_DOMAIN", "a file stream declares exactly one eca.xf version", 0)
    if offers[0]["versions"][0] in xf.SUPPORTED["eca.xf"]:
        return _legacy(b), 0  # superset: draft.1 / draft.2 streams decode exactly as before
    if offers[0]["versions"][0] != WIRE:
        _err("E_NO_COMMON", "eca.xf version not supported", 0)
    st, pos = _St(hashlib.sha256(bytes(buf[:be])).digest()), be
    while pos < end:
        t, v, bs, be, start = xf.read_header(buf, pos, end)
        pos = be
        if t not in KNOWN or t not in TOP or v != 1:
            if t & 1:
                continue
            _err("E_UNKNOWN_CRITICAL" if t not in KNOWN else "E_UNEXPECTED" if t not in TOP else "E_VERSION", str(t), start)
        if t in (T["HELLO"], T["SELECT"]):
            _err("E_UNEXPECTED", "second HELLO, or SELECT in a file stream", start)
        if t == T["ERROR"]:
            xf.parse_body(t, buf, bs, be, st.ctx, 1)
        elif t == T["DEFS"]:
            _defs(st, buf, bs, be)
        elif t == T["VALUE"]:
            _inline(st, buf, bs, be)
        elif t in (TV, TVX):
            _templated(st, buf, bs, be, t)
        else:  # SEAL
            n, p = dec_uv(buf, bs, be)
            h, p = xf.take(buf, p, be, 32, "seal hash")
            _children(buf, p, be, SEAL, _notes_only(buf))
            if n != len(st.leaves) - st.sealed or _seal_rec(st.h, st.leaves[st.sealed:])[0] != h:
                _err("E_DIGEST", "seal does not match the expanded values", start)
            st.h, st.sealed = h, len(st.leaves)
    return st.vals, st.sealed


def decode(b):
    return decode_info(b)[0]
