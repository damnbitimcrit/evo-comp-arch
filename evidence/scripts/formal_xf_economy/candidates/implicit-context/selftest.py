"""Self-test of the implicit-context candidate.

    python3 evidence/scripts/formal_xf_economy/candidates/implicit-context/selftest.py

1. losslessness over randomized rich values covering every etype, AFFINE, every bound kind,
   backward sense, all granularities and mtypes, NaN/inf data, evidence, seeds, attestations,
   lineage (explicit, back-reference, digest table, empty list), mixed draft.2 VALUEs;
   under several encoder policies (tag bytes, batch, window, rules on/off);
2. determinism: encode(decode(encode(x))) == encode(x);
3. superset: draft.2 inline and DEFS streams decode unchanged; a draft.2 reader refuses ICX;
4. rejections: one fault per case, the expected error code (context hazards included);
5. why the rule arithmetic must forbid fused multiply-add.
"""
import math
import os
import random
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import codec as C  # noqa: E402
import semantics as S  # noqa: E402
import baselines  # noqa: E402
import workloads as W  # noqa: E402
from xf import T, XFError, enc_record, enc_uv, read_header  # noqa: E402

xf = C.xf
FAILS = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def recs(b):
    pos, out = 0, []
    while pos < len(b):
        t, v, bs, be, st = read_header(memoryview(b), pos, len(b))
        out.append((t, b[st:be]))
        pos = be
    return out


def err(b):
    try:
        C.decode(b)
        return "ok"
    except XFError as e:
        return e.code


# ------------------------------------------------------------ random values --

def rmag(rng, mt):
    if mt == 4:
        return C.E8[rng.choice([0, 1, 100, 120, 127, 130, 200, 255])]
    if mt == 1:
        return rng.choice([0.0, 2.0 ** -52, 1e-7, 3.5, math.inf, rng.random()])
    fmt = "<f" if mt == 2 else "<e"
    return struct.unpack(fmt, struct.pack(fmt, rng.choice([0.0, 2.0 ** -10, 0.5, 1.0, rng.random()])))[0]


def rdata(rng, etype, n, nonfinite):
    name, size, fmt, kind = xf.ETYPES[xf.ETYPE_CODE[etype]]
    if name == "trit5":
        ts = [rng.choice([-1, 0, 1]) for _ in range(n)] + [0] * (-n % 5)
        return bytes(sum((ts[i + k] + 1) * 3 ** (4 - k) for k in range(5)) for i in range(0, len(ts), 5))
    if kind == "int":
        lo, hi = (-(1 << (8 * size - 1)), (1 << (8 * size - 1)) - 1) if name[0] == "i" else (0, (1 << (8 * size)) - 1)
        return struct.pack(f"<{n}{fmt[1]}", *[rng.randint(lo, hi) for _ in range(n)])
    xs = [rng.uniform(-4, 4) for _ in range(n)]
    if nonfinite and n:
        xs[rng.randrange(n)] = rng.choice([math.nan, math.inf, -math.inf])
    if name == "bf16":
        return b"".join(struct.pack("<f", x)[2:] for x in xs)
    return struct.pack(f"<{n}{fmt[1]}", *xs)


def rvalue(rng, i, digs, style):
    etype = rng.choice(["f64", "f32", "f16", "bf16", "i8", "i16", "u32", "i64", "trit5"]) if style["mix"] else "f32"
    rank = rng.choice([0, 1, 1, 2]) if style["mix"] else 1
    dims = [rng.choice([0, 1, 3, 5, 7]) if style["mix"] else 6 for _ in range(rank)]
    n = xf.elem_count(dims)
    rep = {"etype": etype, "dims": dims}
    if etype in ("i8", "i16", "u32", "i64", "trit5") and rng.random() < 0.4:
        g = rng.choice(["tensor", "block"])
        blk = [rng.choice([1, 2, 4]) for _ in dims] if g == "block" else None
        cnt = xf.granule_count(g, dims, blk)
        rep["affine"] = {"stype": rng.choice(["f64", "f32", "f16"]), "gran": g, "scales": [0.5] * cnt}
        if blk is not None:
            rep["affine"]["block"] = blk
    data = rdata(rng, etype, n, rng.random() < 0.15)
    op = rng.choice(["arith.add", "linalg.solve", "x.sample"])
    kind = rng.choice(style["kinds"])
    sense = "forward"
    bd = {"kind": kind, "sense": sense, "derivation": rng.choice(["claimed", "modelled", "measured", "certified"])}
    if kind not in C.NOMAG:
        gran = rng.choice(["tensor", "element", "block"])
        if kind in ("abs", "prob.abs") and op == "linalg.solve" and rng.random() < 0.3:
            sense, gran = "backward", "tensor"
        blk = [rng.choice([1, 2, 3]) for _ in dims] if gran == "block" else None
        mt = rng.choice([1, 2, 3, 4])
        G = 2 if sense == "backward" else xf.granule_count(gran, dims, blk)
        mode = rng.choice(style["mags"])
        if mode == "const":
            mus = [style["c"][mt]] * G
        elif mode == "rule" and sense == "forward":
            ss = C.granule_s(xf.ETYPE_CODE[etype], dims, gran, blk, data)
            mus = C.mdec(C.rule_bytes(style["a"], style["b"], ss, mt), mt)
        else:
            mus = [rmag(rng, mt) for _ in range(G)]
        bd.update(sense=sense, norm="max" if kind == "dist.moments" else rng.choice(["max", "l1", "l2"]), gran=gran,
                  mtype=xf.MTYPES[mt][0])
        if blk is not None:
            bd["block"] = blk
        if kind == "dist.moments":
            bd.update(mu=C.diag(mus), sigma=C.diag([rmag(rng, mt) for _ in range(G)]), family="gaussian", corr="any")
        else:
            bd["eps"] = C.diag(mus)
        if kind in C.PROB:
            bd.update(delta=rng.choice([0.01, 1e-6, rng.random()]), scope=rng.choice(["joint", "each"]))
    if rng.random() < 0.1:
        bd["evidence"] = ["M-formal-0001"]
    prov = {"origin": rng.choice(["engine-output", "program-input"]), "producer": rng.choice(["ab" * 16, "cd" * 16]),
            "op": op}
    r = rng.random()
    if r < 0.15:
        prov["inputs"] = []
    elif r < 0.6:
        pool = digs[-50:] + ["ee" * 32, "ff" * 32]
        prov["inputs"] = [rng.choice(pool) for _ in range(rng.randint(1, 3))]
    if rng.random() < 0.2:
        prov["seed"] = f"{i:08x}"
    if rng.random() < 0.1:
        prov["verified"] = {"verifier": "99" * 16, "verdict": rng.choice(["pass", "fail"])}
    return {"repr": rep, "bound": bd, "prov": prov, "data": data}


def corpus(seed, n, style):
    rng = random.Random(seed)
    out, digs = [], []
    for i in range(n):
        v = rvalue(rng, i, digs, style)
        out.append(v)
        digs.append(S.digest(v))
    return out


STYLES = {
    "mixed": {"mix": True, "kinds": ["exact", "unknown", "abs", "rel", "prob.abs", "prob.rel", "dist.moments"],
              "mags": ["const", "rule", "random"], "c": {1: 1e-9, 2: 0.25, 3: 0.5, 4: 2.0 ** -20}, "a": 2.0 ** -20, "b": 0.0},
    "uniform": {"mix": False, "kinds": ["abs", "prob.rel"], "mags": ["rule", "rule", "const"],
                "c": {1: 1e-9, 2: 0.25, 3: 0.5, 4: 2.0 ** -20}, "a": 0.01, "b": 1e-4},
}


def test_lossless():
    for sname, style in STYLES.items():
        vals = corpus(7 if sname == "mixed" else 8, 600, style)
        for kw in [{}, {"tag": 0}, {"tag": 4, "batch": 7}, {"window": 5, "batch": 64}, {"rules": False},
                   {"batch": 40, "reset_every": 3}, {"ref_max": 64, "nonce": "17" * 16},
                   {"backrefs": False}, {"inline": set(range(0, 600, 13)), "batch": 50}]:
            b = C.encode(vals, **kw)
            ok, why = S.same(vals, C.decode(b))
            check(ok, f"lossless {sname} {kw if 'inline' not in kw else 'inline=every 13th, batch=50'} ({why[:120]})")
            if kw == {}:
                check(C.encode(C.decode(b)) == b, f"re-encoding the decoded {sname} corpus reproduces the stream")


def test_superset():
    for name in ("W1", "W4", "W7"):
        vals = W.ALL[name](200) if name != "W7" else W.ALL[name](10, 50)
        for base in (baselines.Inline, baselines.Defs):
            ok, why = S.same(vals, C.decode(base.encode(vals)))
            check(ok, f"draft.2 {base.NAME} stream of {name} decodes unchanged under ICX ({why[:80]})")
    b = C.encode(W.W1(20))
    try:
        xf.decode_stream(b)
        check(False, "a draft.2 reader refuses an ICX stream")
    except XFError as e:
        check(e.code == "E_UNKNOWN_CRITICAL", f"a draft.2 reader refuses an ICX stream ({e.code}), never misreads it")


def splice(rs):
    return b"".join(r for _, r in rs)


def cvalue_body(rs, k):
    """Body of the k-th CVALUE record."""
    r = [r for t, r in rs if t == C.CVALUE][k]
    _, _, bs, be, _ = read_header(memoryview(r), 0, len(r))
    return r[bs:be]


def test_rejections():
    vals = W.W1(40)
    for tag in (0, 1, 2):
        rs = recs(C.encode(vals, tag=tag, batch=16))
        cv = [i for i, (t, _) in enumerate(rs) if t == C.CVALUE]
        sw = list(rs)
        sw[cv[3]], sw[cv[4]] = sw[cv[4]], sw[cv[3]]
        check(err(splice(sw)) == ("E_DIGEST" if tag == 0 else "E_CONTEXT"),
              f"tag={tag}: two values swapped -> {err(splice(sw))}")
        dr = rs[:cv[5]] + rs[cv[5] + 1:]
        check(err(splice(dr)) == ("E_DIGEST" if tag == 0 else "E_CONTEXT"), f"tag={tag}: a value dropped -> {err(splice(dr))}")
        check(err(splice(rs[:-1])) == "E_TRUNCATED", f"tag={tag}: final SEAL cut off -> {err(splice(rs[:-1]))}")
        check(err(splice(rs[:cv[7] + 1])) == "E_TRUNCATED", f"tag={tag}: stream cut after a value -> E_TRUNCATED")
        other = recs(C.encode(W.W3(40), tag=tag, batch=16))
        ov = [r for t, r in other if t == C.CVALUE][2]
        sp = rs[:cv[2]] + [(C.CVALUE, ov)] + rs[cv[2] + 1:]
        check(err(splice(sp)) != "ok", f"tag={tag}: a W3 value spliced into a W1 stream -> {err(splice(sp))}")
        # another W1 stream: same layout, and with a zero nonce a byte-identical HELLO and CONTEXT, so the
        # same context id and the same tags. Only the SEAL sees the splice. Distinct nonces: the tag sees it.
        same = [r for t, r in recs(C.encode(W.W1(40)[::-1], tag=tag, batch=16)) if t == C.CVALUE][2]
        sp = rs[:cv[2]] + [(C.CVALUE, same)] + rs[cv[2] + 1:]
        check(err(splice(sp)) == "E_DIGEST",
              f"tag={tag}: value from a W1 stream with identical HELLO and CONTEXT -> {err(splice(sp))} (seal only)")
        rn = recs(C.encode(vals, tag=tag, batch=16, nonce="5a" * 16))
        cvn = [i for i, (t, _) in enumerate(rn) if t == C.CVALUE]
        other = [r for t, r in recs(C.encode(W.W1(40)[::-1], tag=tag, batch=16, nonce="a5" * 16)) if t == C.CVALUE][2]
        sp = rn[:cvn[2]] + [(C.CVALUE, other)] + rn[cvn[2] + 1:]
        check(err(splice(sp)) == ("E_DIGEST" if tag == 0 else "E_CONTEXT"),
              f"tag={tag}: same splice between streams with distinct nonces -> {err(splice(sp))}")
    # a value copied into a stream with a byte-identical context at the same position: undetectable (residual)
    a, b2 = W.W1(30), W.W1(30)
    b2[5] = dict(b2[5], data=struct.pack("<d", 0.0), bound=W.b_abs([0.0]))
    ra, rb = recs(C.encode(a)), recs(C.encode(b2))
    same_ctx = [r for t, r in ra if t == C.CONTEXT] == [r for t, r in rb if t == C.CONTEXT]
    cva = [i for i, (t, _) in enumerate(ra) if t == C.CVALUE]
    cvb = [r for t, r in rb if t == C.CVALUE]
    mixed = list(ra)
    mixed[cva[5]] = (C.CVALUE, cvb[5])
    check(same_ctx and err(splice(mixed)) == "E_DIGEST",
          f"identical context, same position: tag cannot see the swap, the SEAL does -> {err(splice(mixed))}")
    # structural faults, built by hand on a tag-0 stream (seal faults come after the record's own)
    base = C.encode(W.W4(40), tag=0)
    rs = recs(base)
    cv = [i for i, (t, _) in enumerate(rs) if t == C.CVALUE]
    body = cvalue_body(rs, 0)

    def with_body(k, nb):
        out = list(rs)
        out[cv[k]] = (C.CVALUE, enc_record(C.CVALUE, 1, nb))
        return splice(out)
    check(err(with_body(0, bytes([body[0] | 0x40]) + body[1:])) == "E_DOMAIN", "unknown CVALUE flag bit -> E_DOMAIN")
    check(err(with_body(0, bytes([body[0] | C.F_R]) + b"\x00" + body[1:])) == "E_DOMAIN",
          "explicit default index (R=0) -> E_DOMAIN")
    check(err(with_body(0, bytes([body[0] | C.F_R]) + b"\x09" + body[1:])) == "E_REF", "REPR index past the table -> E_REF")
    check(err(with_body(0, body[:-1])) == "E_TRUNCATED", "CVALUE body one byte short -> E_TRUNCATED")
    ctx_i = [i for i, (t, _) in enumerate(rs) if t == C.CONTEXT][0]
    noicx = recs(baselines.Inline.encode([]))[0]
    check(err(splice([noicx] + rs[1:])) == "E_UNEXPECTED", "CONTEXT in a stream whose HELLO does not offer eca.xf.icx")
    # lineage: back-reference outside the horizon; small window
    lv = W.W2(30)
    rs2 = recs(C.encode(lv, tag=0, window=4))
    i2 = [i for i, (t, _) in enumerate(rs2) if t == C.CVALUE][10]
    r = rs2[i2][1]
    _, _, bs, be, _ = read_header(memoryview(r), 0, len(r))
    bd = r[bs:be]
    # flags, n, spec... rewrite the first spec as a back-reference of distance 5 (> window 4)
    assert bd[0] & C.F_I
    pos = 1
    n, pos = xf.dec_uv(bd, pos, len(bd))
    s, p2 = xf.dec_uv(bd, pos, len(bd))
    rest = bd[p2 + (32 if s == 0 else 0):]
    nb = bd[:pos] + enc_uv(9) + rest
    out = list(rs2)
    out[i2] = (C.CVALUE, enc_record(C.CVALUE, 1, nb))
    check(err(splice(out)) == "E_REF", "back-reference beyond the declared window -> E_REF")
    # a back-reference may not cross a FRESH context (reset)
    rs6 = recs(C.encode(W.W2(60), tag=0, batch=20, reset_every=1))
    ctx6 = [i for i, (t, _) in enumerate(rs6) if t == C.CONTEXT]
    i6 = ctx6[1] + 1
    r = rs6[i6][1]
    _, _, bs, be, _ = read_header(memoryview(r), 0, len(r))
    bd = r[bs:be]
    pos = 1
    n, pos = xf.dec_uv(bd, pos, len(bd))
    s0, p2 = xf.dec_uv(bd, pos, len(bd))
    nb = bd[:pos] + enc_uv(1) + bd[p2 + (32 if s0 == 0 else 0):]
    out = list(rs6)
    out[i6] = (C.CVALUE, enc_record(C.CVALUE, 1, nb))
    check(bd[0] & C.F_I and err(splice(out)) == "E_REF", "back-reference across a FRESH context -> E_REF")
    # exception equal to the rule's own magnitude
    rs3 = recs(C.encode(W.W1(5), tag=0))
    k3 = [i for i, (t, _) in enumerate(rs3) if t == C.CVALUE][0]
    b3 = cvalue_body(rs3, 0)
    data = b3[1:9]
    m = C.rule_bytes(2.0 ** -53, 0.0, [abs(struct.unpack("<d", data)[0])], 1)
    out = list(rs3)
    out[k3] = (C.CVALUE, enc_record(C.CVALUE, 1, bytes([C.F_X]) + b"\x01\x00" + m + data))
    check(err(splice(out)) == "E_DOMAIN", "exception equal to the rule's magnitude -> E_DOMAIN (one encoding only)")
    out[k3] = (C.CVALUE, enc_record(C.CVALUE, 1, bytes([C.F_X]) + b"\x01\x00" + struct.pack("<d", 1.0) + data))
    check(err(splice(out)) == "E_DIGEST", "a genuine exception decodes, then the seal catches the changed record")
    # context-level faults
    ctx = rs[ctx_i][1]
    _, _, cbs, cbe, _ = read_header(memoryview(ctx), 0, len(ctx))
    cb = ctx[cbs:cbe]
    fp = 0
    for _ in range(4):  # epoch, mode, window, tagbytes
        _, fp = xf.dec_uv(cb, fp, len(cb))

    def with_ctx(nb):
        out = list(rs)
        out[ctx_i] = (C.CONTEXT, enc_record(C.CONTEXT, 1, nb))
        return splice(out)
    check(err(with_ctx(b"\x01" + cb[1:])) == "E_ORDER", "first CONTEXT with epoch 1 -> E_ORDER")
    check(err(with_ctx(cb[:1] + b"\x01" + cb[2:])) == "E_REF", "EXTEND without a previous context -> E_REF")
    rep = xf.enc_repr({"t": "REPR", "etype": "f64", "dims": []})
    check(cb[fp:fp + len(rep)] == rep, "the W4 context's first table entry is the f64 scalar REPR")
    check(err(with_ctx(cb[:fp] + rep + cb[fp:])) == "E_DUPLICATE", "duplicate REPR table entry -> E_DUPLICATE")
    pin = xf.enc_prov({"t": "PROV", "origin": "engine-output", "producer": "11" * 16, "op": "x",
                       "inputs": {"digests": ["aa" * 32]}})
    check(err(with_ctx(cb[:fp] + rep + pin)) == "E_UNEXPECTED", "PROV template carrying INPUTS -> E_UNEXPECTED")
    # a CONTEXT while values are unsealed, and two-epoch streams
    rs4 = recs(C.encode(W.W4(300), tag=1, batch=16))
    ctxs = [i for i, (t, _) in enumerate(rs4) if t == C.CONTEXT]
    if len(ctxs) > 1:
        out = rs4[:ctxs[1] - 1] + rs4[ctxs[1]:]
        check(err(splice(out)) == "E_MISSING", "SEAL before an EXTEND context removed -> E_MISSING")
        out = list(rs4)
        out[ctxs[0]], out[ctxs[1]] = out[ctxs[1]], out[ctxs[0]]
        check(err(splice(out)) == "E_ORDER", "two CONTEXT records swapped -> E_ORDER")
    else:
        check(False, "W4 with batch 16 should need an EXTEND context")
    # GREASE between values is skipped and not part of the seal: a relay may drop or keep it
    g = enc_record(0x7D, 1, b"grease")
    rs5 = recs(C.encode(W.W1(10)))
    cv5 = [i for i, (t, _) in enumerate(rs5) if t == C.CVALUE]
    withg = rs5[:cv5[3]] + [(0x7D, g)] + rs5[cv5[3]:]
    ok, _ = S.same(W.W1(10), C.decode(splice(withg)))
    check(ok, "a GREASE record between values is skipped and outside the seal")


def test_fma():
    """The rule is RN(RN(a*s) + b). A reader that contracts it to fma(a, s, b) expands different magnitudes."""
    if not hasattr(math, "fma"):
        print("skip fma demonstration (no math.fma)")
        return
    rng = random.Random(1)
    for _ in range(100000):
        a, s, b = rng.random(), rng.random(), rng.random() * 1e-3
        two = C.menc([a * s + b], 1)
        fused = C.menc([math.fma(a, s, b)], 1)
        if two != fused:
            check(True, f"fused vs unfused differ for a={a!r}, s={s!r}, b={b!r}: the spec forbids contraction")
            return
    check(False, "no fma difference found")


if __name__ == "__main__":
    test_lossless()
    test_superset()
    test_rejections()
    test_fma()
    print(f"\n{len(FAILS)} failure(s)")
    sys.exit(1 if FAILS else 0)
