"""Ablations and analyses for the implicit-context candidate (numbers quoted in DESIGN.md).

    python3 evidence/scripts/formal_xf_economy/candidates/implicit-context/ablation.py [--json OUT]

  A. metadata bytes per value under encoder-policy variants (all lossless, checked)
  B. where the bytes go in the default stream (per field class, per value)
  C. generic compression on top (reported separately; the design does not rely on it)
  D. random access: bytes a reader must hold to decode one value in isolation
  E. counterfactual: index bytes if defaults were inherited from the previous value
"""
import argparse
import json
import lzma
import os
import sys
import zlib
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import codec as C  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402
import baselines  # noqa: E402
from xf import T, dec_uv, enc_uv, read_header  # noqa: E402

xf = C.xf


def recs(b):
    pos, out = 0, []
    mv = memoryview(b)
    while pos < len(b):
        t, v, bs, be, st = read_header(mv, pos, len(b))
        out.append((t, st, bs, be))
        pos = be
    return out


def meta(b, vals):
    return (len(b) - S.payload_bytes(vals)) / len(vals)


def variants(vals, name):
    out = {}
    cases = {"default (tag 1)": {}, "tag 0": {"tag": 0}, "tag 2": {"tag": 2}, "rules off": {"rules": False},
             "back-refs off": {"backrefs": False}, "batch 64": {"batch": 64}, "batch 8192": {"batch": 8192},
             "back-refs only to records <= 1 KiB": {"ref_max": 1024},
             "archival profile (tag 2, ref_max 1 KiB, reset every 4 batches)": {"tag": 2, "ref_max": 1024, "reset_every": 4}}
    for label, kw in cases.items():
        b = C.encode(vals, **kw)
        ok, why = S.same(vals, C.decode(b))
        out[label] = round(meta(b, vals), 2) if ok else f"LOSSY {why}"
    if name == "W6":  # the producer declares its noise model instead of the encoder fitting it
        orig = C.fit_affine
        C.fit_affine = lambda samples: (0.02, 1e-4)
        b = C.encode(vals)
        C.fit_affine = orig
        ok, _ = S.same(vals, C.decode(b))
        out["declared model (0.02, 1e-4)"] = round(meta(b, vals), 2) if ok else "LOSSY"
    return out


def breakdown(b, vals):
    d = C.Dec()
    d.run(b)
    cats, n = Counter(), len(vals)
    mv = memoryview(b)
    for t, st, bs, be in recs(b):
        if t != C.CVALUE:
            cats[{T["HELLO"]: "HELLO", C.CONTEXT: "CONTEXT", C.SEAL: "SEAL"}.get(t, "other")] += be - st
            continue
        cats["framing (type, version, length)"] += bs - st
        pos = bs + d.tagbytes
        cats["tag"] += d.tagbytes
        flags, p = dec_uv(mv, pos, be)
        cats["flags"] += p - pos
        pos, ix = p, [0, 0, 0]
        for k, bit in enumerate((C.F_R, C.F_B, C.F_P)):
            if flags & bit:
                ix[k], p = dec_uv(mv, pos, be)
                cats["table indices"] += p - pos
                pos = p
        if flags & C.F_I:
            q, p = dec_uv(mv, pos, be)
            for _ in range(q):
                s, p = dec_uv(mv, p, be)
                p += 32 if s == 0 else 0
            cats["lineage (inputs)"] += p - pos
            pos = p
        rep, tp = d.R[ix[0]], d.B[ix[1]]
        if tp.mags():
            ms = C.MSIZE[tp.mt] * (2 if tp.kind == C.DIST else 1)
            G = 2 if tp.sense == "backward" else xf.granule_count(tp.gran, rep["dims"], tp.block)
            if tp.msrc == C.PERVAL:
                cats["per-value magnitudes"] += G * ms
                pos += G * ms
            if tp.kind in C.PROB and tp.dsrc == 1:
                cats["per-value delta"] += 8
                pos += 8
            if flags & C.F_X:
                q, p = dec_uv(mv, pos, be)
                for _ in range(q):
                    _, p = dec_uv(mv, p, be)
                    p += ms
                cats["rule exceptions"] += p - pos
                pos = p
        ds = xf.data_size(xf.ETYPE_CODE[rep["etype"]], rep["dims"])
        pos += ds
        cats["children (SEED, VERIFIED, ...)"] += be - pos
    return {k: round(v / n, 3) for k, v in cats.items()}


def compressed(vals):
    b = C.encode(vals)
    raw = b"".join(bytes(v["data"]) for v in vals)
    return {"icx+zlib9": round((len(zlib.compress(b, 9)) - len(zlib.compress(raw, 9))) / len(vals), 2),
            "icx+lzma": round((len(lzma.compress(b, preset=9)) - len(lzma.compress(raw, preset=9))) / len(vals), 2)}


def random_access(b, vals):
    """Bytes needed besides the value's own record: HELLO, every CONTEXT since the last FRESH one up to the value's
    epoch, the SEAL that anchors that epoch's context id (when tags are used), and the records of values it
    back-references (to hash their REPR and DATA). An index of record offsets is assumed."""
    rs = recs(b)
    hello = rs[0][3] - rs[0][1]
    chain, last_seal, cost, vals_rec, dist = 0, 0, [], [], []
    d = C.Dec()
    d.run(b)
    mv = memoryview(b)
    for t, st, bs, be in rs:
        if t == C.CONTEXT:
            mode = dec_uv(mv, dec_uv(mv, bs, be)[1], be)[0]
            chain = (0 if mode == C.FRESH else chain) + (be - st)
            anchor = last_seal
        elif t == C.SEAL:
            last_seal = be - st
        elif t in (C.CVALUE, T["VALUE"]):
            refs = 0
            if t == C.CVALUE:
                pos = bs + d.tagbytes
                flags, pos = dec_uv(mv, pos, be)
                for bit in (C.F_R, C.F_B, C.F_P):
                    if flags & bit:
                        _, pos = dec_uv(mv, pos, be)
                if flags & C.F_I:
                    q, pos = dec_uv(mv, pos, be)
                    for _ in range(q):
                        s, pos = dec_uv(mv, pos, be)
                        if s & 1:
                            k = len(vals_rec) - (s + 1) // 2
                            refs += vals_rec[k]
                            dist.append((s + 1) // 2)
                        pos += 32 if s == 0 else 0
            vals_rec.append(be - st)
            cost.append(hello + chain + (anchor if d.tagbytes else 0) + refs)
    return {"mean": round(sum(cost) / len(cost), 1), "max": max(cost),
            "max back-ref distance": max(dist) if dist else 0}


def defs_random_access(vals):
    b = baselines.Defs.encode(vals)
    rs, tot, cost = recs(b), 0, []
    for t, st, bs, be in rs:
        if t in (T["HELLO"], T["DEFS"]):
            tot += be - st
        elif t == T["VALUE"]:
            cost.append(tot)
    return {"mean": round(sum(cost) / len(cost), 1), "max": max(cost)}


def from_previous(b):
    """Index bytes paid under 'default = table entry 0' (the design) vs 'default = previous value's index'."""
    d = C.Dec()
    d.run(b)
    mv = memoryview(b)
    ctx_cost = prev_cost = 0
    prev = [0, 0, 0]
    for t, st, bs, be in recs(b):
        if t != C.CVALUE:
            continue
        pos = bs + d.tagbytes
        flags, pos = dec_uv(mv, pos, be)
        ix = [0, 0, 0]
        for k, bit in enumerate((C.F_R, C.F_B, C.F_P)):
            if flags & bit:
                ix[k], pos = dec_uv(mv, pos, be)
        ctx_cost += sum(len(enc_uv(i)) for i in ix if i)
        prev_cost += sum(len(enc_uv(i)) for i, p in zip(ix, prev) if i != p)
        prev = ix
    return ctx_cost, prev_cost


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    a = ap.parse_args()
    res = {}
    for name, gen in W.ALL.items():
        vals = gen()
        b = C.encode(vals)
        r = {"variants": variants(vals, name), "breakdown": breakdown(b, vals), "compressed": compressed(vals),
             "random_access_icx": random_access(b, vals), "random_access_defs": defs_random_access(vals),
             "random_access_icx_refmax1k": random_access(C.encode(vals, ref_max=1024), vals),
             "index_bytes_ctx_vs_prev": from_previous(b)}
        res[name] = r
        print(f"== {name}")
        for k, v in r.items():
            print(f"   {k}: {v}")
        sys.stdout.flush()
    if a.json:
        json.dump(res, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
