"""columnar-batches: eca.xf BATCH records (struct of arrays), a candidate for the economy investigation.

A BATCH carries n values as columns. Its expansion is exactly n draft.2 VALUE records
(DESIGN.md sec 3); every check, digest, requirement and verifier operates on that
expansion. Inline VALUE and DEFS records stay valid in the same stream (superset).

    NAME                         candidate name
    encode(values, policy=None)  RichValues -> bytes (policy: see POLICY)
    decode(b)                    bytes -> RichValues

Standard library only. Prototype: file streams only (session streams follow the same
rules once SELECT fixes the version).
"""
from __future__ import annotations

import hashlib
import itertools
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
_REF = os.path.normpath(os.path.join(_ROOT, "..", "..", "..", "architecture", "contracts", "exchange-format", "ref"))
for _p in (_REF, _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import xf  # noqa: E402
import semantics as S  # noqa: E402
from xf import XFError, T, enc_uv, dec_uv, enc_record, read_header, enc_mag, dec_mag  # noqa: E402

NAME = "columnar-batches"

# ------------------------------------------------------------ registry additions --
# Provisional ids 33-39 (type = id*4 + flags). Ids 22-30 and 32 are used by other
# candidates; 31 is GREASE.
BATCH, SEL, MAGS, LINKS, SEEDS, DIGESTS, PAYLOAD = 0x84, 0x88, 0x8C, 0x90, 0x95, 0x98, 0x9C
NEW_NAMES = {BATCH: "BATCH", SEL: "SEL", MAGS: "MAGS", LINKS: "LINKS", SEEDS: "SEEDS", DIGESTS: "DIGESTS", PAYLOAD: "PAYLOAD"}
KNOWN = {**xf.KNOWN_VERSIONS, **{t: {1} for t in NEW_NAMES}}
LABEL = "draft.3"            # the hypothetical revision that adds these records
READS = {"draft.1", "draft.2", "draft.3"}
MAX_N = 1 << 20              # values per BATCH (E_DOMAIN above)
PLAIN, CONST, DICT, DERIVED = 0, 1, 2, 3
MSIZE = {1: 8, 2: 4, 3: 2, 4: 1}
FIELDS = (T["REPR"], T["BOUND"], T["PROV"])
FLOAT_FMT = {"f64": "d", "f32": "f", "f16": "e"}

# Reference encoder policy. Every choice it makes is visible in the bytes and is
# accepted by any reader; the decoder only rejects what has no information content.
POLICY = {
    "max_values": 4096,      # values per batch
    "max_payload": 1 << 20,  # DATA bytes per batch (a value larger than this goes inline)
    "cross_batch": True,     # lineage back-references may leave the batch (then LINKS carries xchk)
    "hint": None,            # (a, b): producer-declared magnitude rule m = RU(a*max|x| + b), tried first
}


def _err(code, what):
    raise XFError(code, what)


def _num(x):
    return math.inf if x == "inf" else float(x)


def _diag(raw, mt, cache):
    v = cache.get(raw)
    if v is None:
        v = cache[raw] = xf._diag(dec_mag(raw, mt, 0))
    return v


# -------------------------------------------------------------- bit packing --


def _pack(idx, w):
    out, acc, nb = bytearray(), 0, 0
    for x in idx:
        acc |= x << nb
        nb += w
        while nb >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            nb -= 8
    if nb:
        out.append(acc)
    return bytes(out)


def _unpack(buf, pos, end, n, w, what):
    nbytes = (n * w + 7) // 8
    if pos + nbytes > end:
        _err("E_TRUNCATED", what)
    out, acc, nb, mask = [], 0, 0, (1 << w) - 1
    for byte in buf[pos:pos + nbytes]:
        acc |= byte << nb
        nb += 8
        while nb >= w and len(out) < n:
            out.append(acc & mask)
            acc >>= w
            nb -= w
    if acc:
        _err("E_DOMAIN", f"{what}: padding bits not zero")
    return out, pos + nbytes


# ------------------------------------------------------ shared value helpers --


def _bound_template(b):
    t = {k: x for k, x in b.items() if k not in ("eps", "mu", "sigma")}
    if b["kind"] not in ("exact", "unknown"):
        if b["kind"] == "dist.moments":
            t["mu"], t["sigma"] = [], []
        else:
            t["eps"] = []
    return t


def _carries(bt):
    return bt["kind"] not in ("exact", "unknown")


def _flat_mags(b):
    if b["kind"] == "dist.moments":
        return list(b["mu"]) + list(b["sigma"])
    return list(b.get("eps", []))


def _granules(rep, bt):
    """Magnitudes one value takes from its template's MAGS column."""
    if bt["sense"] == "backward":
        return 2
    g = xf.granule_count(bt["gran"], rep["dims"], bt.get("block"))
    return 2 * g if bt["kind"] == "dist.moments" else g


def _derivable(bt, rep):
    return (bt["kind"] in ("abs", "rel", "prob.abs", "prob.rel") and bt["sense"] == "forward"
            and bt["norm"] == "max" and (rep["etype"] in FLOAT_FMT or rep["etype"] == "bf16") and "affine" not in rep)


def _floats(rep, data):
    n = xf.elem_count(rep["dims"])
    if rep["etype"] == "bf16":
        return [struct.unpack("<f", struct.pack("<I", u << 16))[0] for u in struct.unpack(f"<{n}H", data)]
    return struct.unpack(f"<{n}{FLOAT_FMT[rep['etype']]}", data)


def _nus(rep, bt, data):
    """Granule norms max|x| (binary64, exact), None for a granule holding a NaN or an infinity."""
    a = [abs(x) if x - x == 0 else None for x in _floats(rep, data)]

    def mx(zs):
        return None if None in zs else max(zs, default=0.0)

    if bt["gran"] == "element":
        return a
    if bt["gran"] == "tensor":
        return [mx(a)]
    dims, bl = [int(d) for d in rep["dims"]], [int(b) for b in bt["block"]]
    tiles = [-(-d // b) for d, b in zip(dims, bl)]
    acc = [[] for _ in range(math.prod(tiles))]
    for flat, ix in enumerate(itertools.product(*[range(d) for d in dims])):
        g = 0
        for k, i in enumerate(ix):
            g = g * tiles[k] + i // bl[k]
        acc[g].append(a[flat])
    return [mx(z) for z in acc]


def _derive(a, b, nu, mt):
    """DERIVED rule: RU_mtype(fl(fl(a*nu) + b)), two separately rounded binary64 operations
    (no fused multiply-add); +inf for a granule with a non-finite element (uncertainty Rule 1.4)."""
    return enc_mag(math.inf if nu is None else a * nu + b, mt)


def _digest(canon_repr, data):
    return hashlib.sha256(canon_repr + enc_record(T["DATA"], 1, data)).digest()


def _hello(label):
    return xf.enc_message({"t": "HELLO", "role": "file", "nonce": "00" * 16, "offers": [
        {"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": label}]}]}, [])


# ------------------------------------------------------------------ encoder --


def _enc_mags(ti, bt, members, P):
    """members: [(rep, data, flat magnitudes)] of the values using bound template ti."""
    mt = xf.MTYPE_CODE[bt["mtype"]]
    ms = MSIZE[mt]
    cache = {}
    mb = []
    for _, _, mags in members:
        for x in mags:
            r = cache.get(x)
            if r is None:
                r = cache[x] = enc_mag(_num(x), mt)
            mb.append(r)
    M = len(mb)
    head = enc_uv(ti) + enc_uv(mt) + enc_uv(M)
    if M == 0:
        return head + enc_uv(PLAIN)
    distinct = sorted(set(mb), key=lambda r: int.from_bytes(r, "little"))
    if len(distinct) == 1:
        return head + enc_uv(CONST) + mb[0]
    best = (M * ms, PLAIN, b"".join(mb))
    k = len(distinct)
    w = (k - 1).bit_length()
    dsize = len(enc_uv(k)) + k * ms + (M * w + 7) // 8
    if dsize < best[0]:
        pos = {r: i for i, r in enumerate(distinct)}
        body = enc_uv(k) + b"".join(distinct) + _pack([pos[r] for r in mb], w)
        best = (len(body), DICT, body)
    if all(_derivable(bt, rep) for rep, _, _ in members):
        nus = [nu for rep, data, _ in members for nu in _nus(rep, bt, data)]
        cands = [P["hint"]] if P.get("hint") else []
        for nu, r in zip(nus, mb):
            m = _num(xf._diag(dec_mag(r, mt, 0)))
            if nu and m and math.isfinite(m) and math.isfinite(m / nu) and (m / nu, 0.0) not in cands:
                cands.append((m / nu, 0.0))
            if len(cands) >= 4:
                break
        for a, b in cands:
            body, last, nx, budget = bytearray(struct.pack("<dd", a, b)), -1, 0, best[0]
            exc = bytearray()
            for j, (nu, r) in enumerate(zip(nus, mb)):
                if _derive(a, b, nu, mt) != r:
                    exc += enc_uv(j - last - 1) + r
                    last, nx = j, nx + 1
                    if len(exc) + 17 >= budget:
                        break
            else:
                body += enc_uv(nx) + exc
                if len(body) < best[0]:
                    best = (len(body), DERIVED, bytes(body))
    return head + enc_uv(best[1]) + best[2]


def _rle(cs):
    runs = []
    for c in cs:
        if runs and runs[-1][1] == c:
            runs[-1][0] += 1
        else:
            runs.append([1, c])
    return enc_uv(len(runs)) + b"".join(enc_uv(a) + enc_uv(b) for a, b in runs)


def _enc_links(vals, o_B, P, digs, last):
    counts, entries, table, tpos, ext = [], bytearray(), [], {}, []
    for i, v in enumerate(vals):
        o = o_B + i
        ins = v["prov"].get("inputs")
        counts.append(0 if ins is None else len(ins) + 1)
        for d in ins or []:
            j = last.get(d)
            if j is not None and (P["cross_batch"] or j >= o_B):
                entries += enc_uv(o - j)
                if j < o_B:
                    ext.append(bytes.fromhex(d))
            else:
                if d not in tpos:
                    tpos[d] = len(table)
                    table.append(bytes.fromhex(d))
                entries += enc_uv(0) + enc_uv(tpos[d])
        last[digs[o]] = o
    if not any(counts):
        return None
    body = enc_uv(len(table)) + b"".join(table) + _rle(counts) + bytes(entries)
    if ext:
        body += hashlib.sha256(b"".join(ext)).digest()
    return enc_record(LINKS, 1, body)


def _enc_seeds(vals):
    seeds = [bytes.fromhex(v["prov"]["seed"]) if "seed" in v["prov"] else None for v in vals]
    if all(s is None for s in seeds):
        return None
    w = len(seeds[0]) if seeds[0] is not None else 0
    if 1 <= w <= 64 and all(s is not None and len(s) == w for s in seeds):
        s0 = int.from_bytes(seeds[0], "big")
        if all(int.from_bytes(s, "big") == s0 + i for i, s in enumerate(seeds)):
            return enc_record(SEEDS, 1, enc_uv(1) + enc_uv(w) + seeds[0])
    body = enc_uv(0) + b"".join(enc_uv(0) if s is None else enc_uv(len(s) + 1) + s for s in seeds)
    return enc_record(SEEDS, 1, body)


def _enc_batch(vals, o_B, P, digs, last):
    n = len(vals)
    tabs, keys, sel, objs = ([], [], []), ({}, {}, {}), ([], [], []), ([], [], [])
    for v in vals:
        bt = _bound_template(v["bound"])
        pt = {k: v["prov"][k] for k in ("origin", "producer", "op")}
        if "verified" in v["prov"]:
            pt["verified"] = v["prov"]["verified"]
        for f, (obj, raw) in enumerate(((v["repr"], xf.enc_repr(v["repr"])), (bt, xf.enc_bound(bt)), (pt, xf.enc_prov(pt)))):
            k = keys[f].get(raw)
            if k is None:
                k = keys[f][raw] = len(tabs[f])
                tabs[f].append(raw)
                objs[f].append(obj)
            sel[f].append(k)
    parts = [raw for f in range(3) for raw in tabs[f]]
    for f in range(3):
        if len(tabs[f]) > 1:
            w = (len(tabs[f]) - 1).bit_length()
            parts.append(enc_record(SEL, 1, enc_uv(f) + enc_uv(w) + _pack(sel[f], w)))
    for ti, bt in enumerate(objs[1]):
        if _carries(bt):
            mem = [(v["repr"], bytes(v["data"]), _flat_mags(v["bound"])) for i, v in enumerate(vals) if sel[1][i] == ti]
            parts.append(enc_record(MAGS, 1, _enc_mags(ti, bt, mem, P)))
    if digs is not None:
        lk = _enc_links(vals, o_B, P, digs, last)
        if lk:
            parts.append(lk)
    sd = _enc_seeds(vals)
    if sd:
        parts.append(sd)
    if vals[0].get("digest"):
        root = hashlib.sha256(b"".join(bytes.fromhex(digs[o_B + i]) for i in range(n))).digest()
        parts.append(enc_record(DIGESTS, 1, enc_uv(1) + root))
    parts.append(enc_record(PAYLOAD, 1, b"".join(bytes(v["data"]) for v in vals)))
    return enc_record(BATCH, 1, enc_uv(n) + b"".join(parts))


def _partition(values, P):
    out, cur, pay = [], [], 0
    for v in values:
        size, dflag = len(v["data"]), bool(v.get("digest"))
        if cur and (len(cur) >= P["max_values"] or pay + size > P["max_payload"] or dflag != bool(cur[0].get("digest"))):
            out.append(cur)
            cur, pay = [], 0
        cur.append(v)
        pay += size
    if cur:
        out.append(cur)
    return out


def encode(values, policy=None):
    P = {**POLICY, **(policy or {})}
    batches = _partition(values, P)
    canon_memo = {}

    def canon(rep):
        key = repr(sorted(rep.items()))
        c = canon_memo.get(key)
        if c is None:
            c = canon_memo[key] = xf.canonical_repr_bytes({"t": "REPR", **rep})
        return c

    need_digs = any(v["prov"].get("inputs") or v.get("digest") for v in values)
    digs = [_digest(canon(v["repr"]), bytes(v["data"])).hex() for v in values] if need_digs else None
    last = {}  # hex digest -> latest stream ordinal holding it
    out, o = [], 0
    for b in batches:
        if len(b) == 1:  # a one-value batch saves nothing: the value goes inline (draft.2 VALUE)
            xv = S.to_xf_value(b[0])
            if b[0].get("digest"):
                xv["digest"] = {"alg": "sha256", "hex": "auto"}
            out.append(xf.enc_message(xv, []))
            if digs:
                last[digs[o]] = o
        else:
            out.append(_enc_batch(b, o, P, digs, last))
        o += len(b)
    label = LABEL if any(len(b) > 1 for b in batches) else "draft.2"
    return _hello(label) + b"".join(out)


# ------------------------------------------------------------------ decoder --


def _children(buf, pos, end, allowed, repeat, required, parse):
    """eca.xf sec 3 rules 1-8 for a child sequence of a new record type."""
    out, last = [], -1
    while pos < end:
        t, v, bs, be, start = read_header(buf, pos, end)
        raw = bytes(buf[start:be])
        if t < last:
            _err("E_ORDER", f"type {t} after {last}")
        if t == last and t in allowed and t not in repeat:
            _err("E_DUPLICATE", f"type {t}")
        last, pos = t, be
        if t not in KNOWN or t not in allowed or v not in KNOWN[t]:
            if t & 1:
                out.append((t, None, raw))
                continue
            _err("E_UNKNOWN_CRITICAL" if t not in KNOWN else ("E_UNEXPECTED" if t not in allowed else "E_VERSION"), f"type {t}")
        if t & 1:
            try:
                obj = parse(t, buf, bs, be)
            except XFError:
                out.append((t, None, raw))  # rule 3.8: a malformed safe-to-ignore record is skipped
                continue
        else:
            obj = parse(t, buf, bs, be)
        out.append((t, obj, raw))
    present = [t for t, o, _ in out if o is not None]
    for group in required:
        c = sum(1 for t in present if t in group)
        if c == 0:
            _err("E_MISSING", str(sorted(group)))
        if c > 1 and not group <= repeat:
            _err("E_DUPLICATE", str(sorted(group)))
    return out


def _notes_only(buf, pos, end):
    _children(buf, pos, end, {T["NOTE"]}, {T["NOTE"]}, [], lambda t, b, s, e: xf.parse_body(t, b, s, e, None, 3))


def _take(buf, pos, end, k, what):
    if pos + k > end:
        _err("E_TRUNCATED", what)
    return bytes(buf[pos:pos + k]), pos + k


def _mag_raw(buf, pos, end, mt, what):
    r, pos = _take(buf, pos, end, MSIZE[mt], what)
    dec_mag(r, mt, pos)  # NaN / negative -> E_DOMAIN
    return r, pos


def _p_sel(buf, pos, end, n):
    f, pos = dec_uv(buf, pos, end)
    if f > 2:
        _err("E_DOMAIN", "SEL field")
    w, pos = dec_uv(buf, pos, end)
    if not 1 <= w <= 20:
        _err("E_DOMAIN", "SEL width")
    idx, pos = _unpack(buf, pos, end, n, w, "SEL")
    _notes_only(buf, pos, end)
    return {"field": f, "w": w, "idx": idx}


def _p_mags(buf, pos, end):
    ti, pos = dec_uv(buf, pos, end)
    mt, pos = dec_uv(buf, pos, end)
    if mt not in MSIZE:
        _err("E_DOMAIN", "MAGS mtype")
    ms = MSIZE[mt]
    M, pos = dec_uv(buf, pos, end)
    mode, pos = dec_uv(buf, pos, end)
    col = {"tmpl": ti, "mt": mt, "M": M, "mode": mode}
    if mode > DERIVED or (M == 0 and mode != PLAIN):
        _err("E_DOMAIN", "MAGS mode")
    if mode == PLAIN:
        xf.need(M, ms, pos, end, "MAGS")
        col["raw"] = []
        for _ in range(M):
            r, pos = _mag_raw(buf, pos, end, mt, "MAGS")
            col["raw"].append(r)
    elif mode == CONST:
        col["const"], pos = _mag_raw(buf, pos, end, mt, "MAGS const")  # materialized after the count check
    elif mode == DICT:
        k, pos = dec_uv(buf, pos, end)
        if k < 2:
            _err("E_DOMAIN", "MAGS dict size")
        xf.need(k, ms, pos, end, "MAGS dict")
        tab = []
        for _ in range(k):
            r, pos = _mag_raw(buf, pos, end, mt, "MAGS dict")
            if tab and int.from_bytes(r, "little") <= int.from_bytes(tab[-1], "little"):
                _err("E_ORDER", "MAGS dict not strictly increasing")
            tab.append(r)
        idx, pos = _unpack(buf, pos, end, M, (k - 1).bit_length(), "MAGS dict indices")
        if max(idx) >= k:
            _err("E_REF", "MAGS dict index")
        if len(set(idx)) != k:
            _err("E_DOMAIN", "MAGS dict entry unused")
        col["raw"] = [tab[i] for i in idx]
    else:
        ab, pos = _take(buf, pos, end, 16, "MAGS rule")
        a, b = struct.unpack("<dd", ab)
        for x in (a, b):
            if not math.isfinite(x) or math.copysign(1.0, x) < 0:
                _err("E_DOMAIN", "MAGS rule coefficient")
        nx, pos = dec_uv(buf, pos, end)
        xf.need(nx, 1 + ms, pos, end, "MAGS exceptions")
        exc, j = {}, -1
        for _ in range(nx):
            gap, pos = dec_uv(buf, pos, end)
            j += gap + 1
            if j >= M:
                _err("E_DOMAIN", "MAGS exception position")
            exc[j], pos = _mag_raw(buf, pos, end, mt, "MAGS exception")
        col.update(a=a, b=b, exc=exc)
    _notes_only(buf, pos, end)
    return col


def _p_links(buf, pos, end, n, o_B):
    L, pos = dec_uv(buf, pos, end)
    xf.need(L, 32, pos, end, "LINKS table")
    table = []
    for _ in range(L):
        d, pos = _take(buf, pos, end, 32, "LINKS table")
        table.append(d)
    if len(set(table)) != L:
        _err("E_DOMAIN", "LINKS table repeats a digest")
    R, pos = dec_uv(buf, pos, end)
    xf.need(R, 2, pos, end, "LINKS runs")
    counts = []
    for _ in range(R):
        ln, pos = dec_uv(buf, pos, end)
        c, pos = dec_uv(buf, pos, end)
        if ln == 0 or (counts and counts[-1] == c) or len(counts) + ln > n:
            _err("E_DOMAIN", "LINKS run")
        counts.extend([c] * ln)
    if len(counts) != n:
        _err("E_SHAPE", "LINKS runs do not cover the batch")
    if not any(counts):
        _err("E_DOMAIN", "LINKS without inputs")
    ins, used, external = [], -1, False
    for i, c in enumerate(counts):
        if c == 0:
            ins.append(None)
            continue
        xf.need(c - 1, 1, pos, end, "LINKS entries")
        row = []
        for _ in range(c - 1):
            e, pos = dec_uv(buf, pos, end)
            if e == 0:
                x, pos = dec_uv(buf, pos, end)
                if x >= L:
                    _err("E_REF", "LINKS literal index")
                if x > used + 1:
                    _err("E_ORDER", "LINKS table not in first-use order")
                used = max(used, x)
                row.append(("lit", x))
            else:
                tgt = o_B + i - e
                if tgt < 0:
                    _err("E_REF", "LINKS back-reference before the stream's first value")
                external |= tgt < o_B
                row.append(("ref", tgt))
        ins.append(row)
    if used + 1 != L:
        _err("E_DOMAIN", "LINKS table entry unused")
    xchk = None
    if external:
        xchk, pos = _take(buf, pos, end, 32, "LINKS xchk")
    _notes_only(buf, pos, end)
    return {"table": table, "ins": ins, "xchk": xchk}


def _p_seeds(buf, pos, end, n):
    form, pos = dec_uv(buf, pos, end)
    if form == 1:
        w, pos = dec_uv(buf, pos, end)
        if not 1 <= w <= 64:
            _err("E_DOMAIN", "SEEDS width")
        s0, pos = _take(buf, pos, end, w, "SEEDS start")
        base = int.from_bytes(s0, "big")
        if base + n - 1 >= 1 << (8 * w):
            _err("E_DOMAIN", "SEEDS counter overflow")
        seeds = [(base + i).to_bytes(w, "big") for i in range(n)]
    elif form == 0:
        xf.need(n, 1, pos, end, "SEEDS")
        seeds = []
        for _ in range(n):
            c, pos = dec_uv(buf, pos, end)
            s = None
            if c:
                s, pos = _take(buf, pos, end, c - 1, "SEEDS")
            seeds.append(s)
        if all(s is None for s in seeds):
            _err("E_DOMAIN", "SEEDS without seeds")
    else:
        _err("E_DOMAIN", "SEEDS form")
    _notes_only(buf, pos, end)
    return seeds


class _Stream:
    def __init__(self):
        self.xctx = xf.Ctx()
        self.canon = []   # per stream value ordinal: canonical critical-only REPR bytes
        self.data = []    # per ordinal: DATA body
        self.memo = {}    # ordinal -> digest

    def digest(self, o):
        d = self.memo.get(o)
        if d is None:
            d = self.memo[o] = _digest(self.canon[o], self.data[o])
        return d


def _p_batch(buf, bs, be, st):
    n, pos = dec_uv(buf, bs, be)
    if not 1 <= n <= MAX_N:
        _err("E_DOMAIN", "BATCH n")
    o_B = len(st.canon)
    tm = ([], [], [])
    cols = {"sel": {}, "mags": [], "links": None, "seeds": None, "dig": None, "pay": None}

    def parse(t, b, s, e):
        if t in FIELDS:
            o = xf.parse_body(t, b, s, e, st.xctx, 2)
            tm[FIELDS.index(t)].append((o, bytes(b[s:e])))
            return o
        if t == T["NOTE"]:
            return xf.parse_body(t, b, s, e, st.xctx, 2)
        if t == SEL:
            c = _p_sel(b, s, e, n)
            if c["field"] in cols["sel"]:
                _err("E_DUPLICATE", "SEL field repeated")
            if cols["sel"] and c["field"] < max(cols["sel"]):
                _err("E_ORDER", "SEL fields not increasing")
            cols["sel"][c["field"]] = c
        elif t == MAGS:
            c = _p_mags(b, s, e)
            if cols["mags"] and c["tmpl"] <= cols["mags"][-1]["tmpl"]:
                _err("E_ORDER", "MAGS templates not strictly increasing")
            cols["mags"].append(c)
        elif t == LINKS:
            cols["links"] = _p_links(b, s, e, n, o_B)
        elif t == SEEDS:
            cols["seeds"] = _p_seeds(b, s, e, n)
        elif t == DIGESTS:
            alg, p = dec_uv(b, s, e)
            if alg != 1:
                _err("E_DOMAIN", "DIGESTS alg")
            cols["dig"], p = _take(b, p, e, 32, "DIGESTS root")
            _notes_only(b, p, e)
        elif t == PAYLOAD:
            cols["pay"] = bytes(b[s:e])
        return True

    allowed = {*FIELDS, T["NOTE"], SEL, MAGS, LINKS, SEEDS, DIGESTS, PAYLOAD}
    _children(buf, pos, be, allowed, {*FIELDS, T["NOTE"], SEL, MAGS},
              [{T["REPR"]}, {T["BOUND"]}, {T["PROV"]}, {PAYLOAD}], parse)

    # C1 templates
    for f in range(3):
        if len({raw for _, raw in tm[f]}) != len(tm[f]):
            _err("E_DOMAIN", "BATCH repeats a template")
    for bt, _ in tm[1]:
        if _carries(bt) and (bt.get("eps") or bt.get("mu")):
            _err("E_SHAPE", "BOUND template carries magnitudes")
    for pt, _ in tm[2]:
        if "inputs" in pt or "seed" in pt:
            _err("E_DOMAIN", "PROV template carries INPUTS or SEED")
    # C2 selectors
    sel = []
    for f in range(3):
        k = len(tm[f])
        c = cols["sel"].get(f)
        if k == 1:
            if c:
                _err("E_UNEXPECTED", "SEL for a single template")
            sel.append([0] * n)
            continue
        if not c:
            _err("E_MISSING", "SEL")
        if c["w"] != (k - 1).bit_length():
            _err("E_DOMAIN", "SEL width")
        top = -1
        for x in c["idx"]:
            if x >= k:
                _err("E_REF", "SEL index")
            if x > top + 1:
                _err("E_ORDER", "templates not in first-use order")
            top = max(top, x)
        if top + 1 != k:
            _err("E_DOMAIN", "template unused")
        sel.append(c["idx"])
    reps = [tm[0][i][0] for i in sel[0]]
    bts = [tm[1][i][0] for i in sel[1]]
    pvs = [tm[2][i][0] for i in sel[2]]
    # C3 payload
    sizes = [xf.data_size(xf.ETYPE_CODE[r["etype"]], r["dims"]) for r in reps]
    pay = cols["pay"]
    if len(pay) != sum(sizes):
        _err("E_LENGTH", "PAYLOAD length")
    datas, off = [], 0
    for r, sz in zip(reps, sizes):
        d = pay[off:off + sz]
        off += sz
        if r["etype"] == "trit5":
            ne = xf.elem_count(r["dims"])
            if any(x >= 243 for x in d) or (ne % 5 and any(g != 1 for g in xf.trit_digits(d[-1])[ne % 5:])):
                _err("E_DOMAIN", "trit5")
        datas.append(d)
    # C4 bound against representation and provenance
    for r, bt, pv in zip(reps, bts, pvs):
        if not _carries(bt):
            continue
        if bt["sense"] == "backward":
            if pv["op"] != "linalg.solve" or bt["gran"] != "tensor":
                _err("E_DOMAIN", "backward sense only for linalg.solve, tensor")
        elif bt["gran"] == "block" and len(bt["block"]) != len(r["dims"]):
            _err("E_SHAPE", "bound block rank")
    # C5 magnitude columns
    want = [i for i, (bt, _) in enumerate(tm[1]) if _carries(bt)]
    have = [c["tmpl"] for c in cols["mags"]]
    if have != want:
        _err("E_MISSING" if set(have) < set(want) else "E_REF", "MAGS columns do not match the magnitude-carrying templates")
    mags = [None] * n
    for c in cols["mags"]:
        bt = tm[1][c["tmpl"]][0]
        if c["mt"] != xf.MTYPE_CODE[bt["mtype"]]:
            _err("E_DOMAIN", "MAGS mtype differs from its template")
        mem = [i for i in range(n) if sel[1][i] == c["tmpl"]]
        if c["M"] != sum(_granules(reps[i], bt) for i in mem):
            _err("E_SHAPE", "MAGS count against granules")
        if c["mode"] == CONST:
            c["raw"] = [c["const"]] * c["M"]
        if c["mode"] == DERIVED:
            if not all(_derivable(bt, reps[i]) for i in mem):
                _err("E_DOMAIN", "MAGS rule not applicable")
            raw, j = [], 0
            for i in mem:
                for nu in _nus(reps[i], bt, datas[i]):
                    r = _derive(c["a"], c["b"], nu, c["mt"])
                    x = c["exc"].get(j)
                    if x is not None:
                        if x == r:
                            _err("E_DOMAIN", "MAGS exception equals the rule")
                        r = x
                    raw.append(r)
                    j += 1
            c["raw"] = raw
        cache, j = {}, 0
        for i in mem:
            g = _granules(reps[i], bt)
            mags[i] = [_diag(r, c["mt"], cache) for r in c["raw"][j:j + g]]
            j += g
    # register ordinals before resolving intra-batch references
    canon_t = [xf.canonical_repr_bytes(o) for o, _ in tm[0]]
    for i in range(n):
        st.canon.append(canon_t[sel[0][i]])
        st.data.append(datas[i])
    # C6 lineage
    lk = cols["links"]
    inputs = [None] * n
    if lk:
        ext = []
        for i, row in enumerate(lk["ins"]):
            if row is None:
                continue
            ds = []
            for kind, x in row:
                if kind == "lit":
                    ds.append(lk["table"][x])
                else:
                    d = st.digest(x)
                    ds.append(d)
                    if x < o_B:
                        ext.append(d)
            inputs[i] = [d.hex() for d in ds]
        if lk["xchk"] is not None and hashlib.sha256(b"".join(ext)).digest() != lk["xchk"]:
            _err("E_REF", "LINKS xchk: back-references resolve to other values (context confusion)")
    # C7 digests
    if cols["dig"] is not None:
        if hashlib.sha256(b"".join(st.digest(o_B + i) for i in range(n))).digest() != cols["dig"]:
            _err("E_DIGEST", "BATCH digest root")
    # expansion
    seeds = cols["seeds"]
    out = []
    for i in range(n):
        r, bt, pv = reps[i], bts[i], pvs[i]
        b = {k: x for k, x in bt.items() if k not in ("notes", "unknown")}
        if _carries(bt):
            if bt["kind"] == "dist.moments":
                g = len(mags[i]) // 2
                b["mu"], b["sigma"] = mags[i][:g], mags[i][g:]
            else:
                b["eps"] = mags[i]
        p = {k: pv[k] for k in ("origin", "producer", "op")}
        if inputs[i] is not None:
            p["inputs"] = inputs[i]
        if seeds is not None and seeds[i] is not None:
            p["seed"] = seeds[i].hex()
        if "verified" in pv:
            p["verified"] = {k: pv["verified"][k] for k in ("verifier", "verdict")}
        v = {"repr": {k: r[k] for k in r if k not in ("t", "notes", "unknown")}, "bound": b, "prov": p, "data": datas[i]}
        if cols["dig"] is not None:
            v["digest"] = st.digest(o_B + i).hex()
        out.append(v)
    return out


def decode(b):
    buf, pos, end = memoryview(b), 0, len(b)
    if end == 0:
        _err("E_FIRST", "empty stream")
    st, out, label = _Stream(), [], None
    while pos < end:
        t, v, bs, be, start = read_header(buf, pos, end)
        pos = be
        if label is None:
            if t != T["HELLO"]:
                _err("E_FIRST", "stream must start with HELLO")
            if v != 1:
                _err("E_VERSION", "HELLO")
            h = xf.parse_body(t, buf, bs, be, st.xctx, 1)
            offers = [o for o in h["offers"] if o["contract"] == "eca.xf"]
            if h["role"] != "file" or len(offers) != 1:
                _err("E_NO_COMMON", "prototype reads file streams with one eca.xf offer")
            vers = offers[0]["versions"]
            if len(vers) != 1:
                _err("E_DOMAIN", "a file stream declares exactly one eca.xf version")
            if int(vers[0]["major"]) != 1 or vers[0]["label"] not in READS:
                _err("E_NO_COMMON", "eca.xf version")
            label = vers[0]["label"]
            continue
        if t == BATCH and label == LABEL:
            if v != 1:
                _err("E_VERSION", "BATCH")
            out.extend(_p_batch(buf, bs, be, st))
            continue
        if t in (T["VALUE"], T["DEFS"], T["ERROR"]):
            if v != 1:
                _err("E_VERSION", xf.NAME[t])
            m = xf.parse_body(t, buf, bs, be, st.xctx, 1)
            if t == T["VALUE"]:
                rv = S.from_xf_value(m, st.xctx.reprs, st.xctx.provs)
                st.canon.append(st.xctx.repr_raw[int(m["repr_ref"]["index"])] if "repr_ref" in m
                                else xf.canonical_repr_bytes(m["repr"]))
                st.data.append(bytes(rv["data"]))
                if "digest" in m:
                    rv["digest"] = m["digest"]["hex"]
                out.append(rv)
            continue
        if t & 1:
            continue  # unknown or misplaced safe-to-ignore top-level record: skipped
        _err("E_UNEXPECTED" if t in xf.KNOWN_VERSIONS else "E_UNKNOWN_CRITICAL", f"top-level type {t}")
    if label is None:
        _err("E_FIRST", "no HELLO")
    return out
