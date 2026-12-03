"""Self-test for columnar-batches: rich round trips, the draft.2 superset, and every decoder
rejection DESIGN.md claims (each test changes one thing in a valid stream).

    python3 evidence/scripts/formal_xf_economy/candidates/columnar-batches/selftest.py
"""
import math
import os
import random
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import codec as C  # noqa: E402
import baselines  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402
from xf import XFError, T, enc_uv, dec_uv, enc_record, read_header  # noqa: E402
import xf  # noqa: E402

P1 = "11" * 16


def V(etype, dims, data, bound, op="arith.add", **prov):
    p = {"origin": "engine-output", "producer": P1, "op": op, **prov}
    return {"repr": {"etype": etype, "dims": dims}, "bound": bound, "prov": p, "data": data}


def derived_mags(rep, bound, data, a):
    bt = C._bound_template(bound)
    return [xf._diag(xf.dec_mag(C._derive(a, 0.0, nu, xf.MTYPE_CODE[bound["mtype"]]), xf.MTYPE_CODE[bound["mtype"]], 0))
            for nu in C._nus(rep, bt, data)]


def exotic():
    rng = random.Random(9)
    out = []
    # block bounds over f32[3,3] with a NaN, magnitudes on the DERIVED rule (NaN granule -> +inf)
    for i in range(20):
        xs = [rng.uniform(-4, 4) for _ in range(9)]
        if i == 3:
            xs[4] = math.nan
        data = struct.pack("<9f", *xs)
        b = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "block", "block": [2, 2], "mtype": "f32"}
        b["eps"] = derived_mags({"etype": "f32", "dims": [3, 3]}, b, data, 2.0**-20)
        out.append(V("f32", [3, 3], data, b, op="linalg.matvec"))
    # f16 and bf16 element bounds on the rule, e8 magnitudes
    for et, fmt in (("f16", "<4e"), ("bf16", None)):
        for i in range(6):
            xs = [rng.uniform(-2, 2) for _ in range(4)]
            data = struct.pack(fmt, *xs) if fmt else b"".join(struct.pack("<f", x)[2:] for x in xs)
            b = {"kind": "rel", "sense": "forward", "derivation": "modelled", "norm": "max", "gran": "element", "mtype": "e8"}
            b["eps"] = derived_mags({"etype": et, "dims": [4]}, b, data, 2.0**-9)
            out.append(V(et, [4], data, b))
    # dist.moments, backward solve, prob.rel each, unknown, exact with AFFINE, trit5, zero-element tensors
    out.append(V("f32", [3], struct.pack("<3f", 1, 2, 3), {"kind": "dist.moments", "sense": "forward", "derivation": "modelled",
             "norm": "max", "gran": "element", "mtype": "f32", "mu": [0.0, 0.5, 0.25], "sigma": [1.0, 2.0, "inf"],
             "family": "gaussian", "corr": "independent"}))
    out.append(V("f64", [4], struct.pack("<4d", 1, 2, 3, 4), {"kind": "abs", "sense": "backward", "derivation": "certified",
             "norm": "l2", "gran": "tensor", "mtype": "f64", "eps": [1e-10, 2e-12]}, op="linalg.solve",
             inputs=["aa" * 32, "bb" * 32]))
    out.append(V("f64", [2], struct.pack("<2d", 1, 2), {"kind": "prob.rel", "sense": "forward", "derivation": "measured",
             "norm": "l1", "gran": "element", "mtype": "f16", "eps": [0.5, 0.25], "delta": 1e-3, "scope": "each",
             "evidence": ["M-formal-0001", "M-formal-0002"]}, verified={"verifier": "77" * 16, "verdict": "pass"}))
    out.append(V("u64", [2], struct.pack("<2Q", 2**64 - 1, 7), {"kind": "unknown", "sense": "forward", "derivation": "claimed"}))
    aff = {"etype": "i8", "dims": [4], "affine": {"stype": "f32", "gran": "tensor", "scales": [0.5]}}
    out.append({"repr": aff, "bound": {"kind": "exact", "sense": "forward", "derivation": "certified"},
                "prov": {"origin": "program-input", "producer": "00" * 16, "op": ""}, "data": bytes([1, 2, 255, 0])})
    out.append(V("trit5", [7], bytes([121, 2 * 81 + 1 * 27 + 9 + 3 + 1]), {"kind": "exact", "sense": "forward", "derivation": "certified"},
             seed="0badc0de"))
    out.append(V("f32", [0], b"", {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "tensor",
             "mtype": "f64", "eps": [0.0]}, seed="01"))
    out.append(V("f32", [0], b"", {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "element",
             "mtype": "f64", "eps": []}))
    # lineage: references to earlier values (intra-batch and, with small batches, across batches) and literals
    digs = [S.digest(v) for v in out]
    for i in range(12):
        x = rng.uniform(-1, 1)
        extra = {"inputs": [digs[rng.randrange(len(digs))], "cc" * 32]} if i % 3 else {}
        v = V("f64", [], struct.pack("<d", x), W.b_abs([abs(x) * 2.0**-53]), **extra)
        out.append(v)
        digs.append(S.digest(v))
    return out


# ---------------------------------------------------------------- record surgery --


def mags_head(body):
    out, p = [], 0
    for _ in range(4):
        x, p = dec_uv(body, p, len(body))
        out.append(x)
    return out + [p]


def records(buf, pos=0, end=None):
    end = len(buf) if end is None else end
    out = []
    while pos < end:
        t, v, bs, be, start = read_header(buf, pos, end)
        out.append((t, v, bytes(buf[bs:be])))
        pos = be
    return out


def join(recs):
    return b"".join(enc_record(t, v, body) for t, v, body in recs)


def edit_batch(stream, fn, which=0):
    """Apply fn(n, children) -> (n, children) to the which-th BATCH; children are (t, v, body)."""
    recs, k = records(stream), 0
    for i, (t, v, body) in enumerate(recs):
        if t == C.BATCH:
            if k == which:
                n, pos = dec_uv(body, 0, len(body))
                n, ch = fn(n, records(body, pos))
                recs[i] = (t, v, enc_uv(n) + join(ch))
                return join(recs)
            k += 1
    raise AssertionError("no such BATCH")


def child(ch, t, k=0):
    return [i for i, c in enumerate(ch) if c[0] == t][k]


def expect(code, stream, what):
    try:
        C.decode(stream)
    except XFError as e:
        assert e.code == code, f"{what}: got {e.code} ({e}), want {code}"
        return
    raise AssertionError(f"{what}: accepted, want {code}")


def main():
    n = 0
    ex = exotic()
    # inline draft.2 accepts every exotic value (they are valid values)
    assert S.same(ex, baselines.Inline.decode(baselines.Inline.encode(ex)))[0]
    # rich round trips under several encoder policies; same values, different bytes
    seen = set()
    for pol in ({}, {"max_values": 2}, {"max_values": 7}, {"max_values": 5, "cross_batch": False}, {"max_payload": 64}):
        b = C.encode(ex, pol)
        ok, why = S.same(ex, C.decode(b))
        assert ok, (pol, why)
        assert C.encode(C.decode(b), pol) == b, f"re-encoding is not the identity under {pol}"
        seen.add(b)
        n += 1
    assert len(seen) == 5
    b = C.encode(ex)
    nb, p0 = dec_uv(records(b)[1][2], 0, 9)
    modes = sorted({mags_head(body)[3] for t, _, body in records(records(b)[1][2], p0) if t == C.MAGS})
    assert C.DERIVED in modes, modes
    # expanded values are valid draft.2 VALUEs: re-encode inline and decode with the draft.2 reference reader
    for w in ("W1", "W2", "W4", "W6", "W7"):
        vals = W.ALL[w]()
        dec = C.decode(C.encode(vals))
        assert S.same(vals, baselines.Inline.decode(baselines.Inline.encode(dec)))[0], w
        n += 1
    # superset: draft.2 streams (inline and DEFS) decode unchanged
    for enc in (baselines.Inline, baselines.Defs):
        assert S.same(ex, C.decode(enc.encode(ex)))[0], enc.NAME
        n += 1
    # a writer that emits no BATCH labels the stream draft.2
    assert C.encode(ex[:1]) == baselines.Inline.encode(ex[:1])
    # DIGESTS: digests come out of the expansion and the root guards every value
    dv = [dict(v, digest=True) for v in ex[:5]]
    bd = C.encode(dv)
    got = C.decode(bd)
    assert [g["digest"] for g in got] == [S.digest(v) for v in ex[:5]]
    tam = bytearray(bd)
    tam[len(bd) - 3] ^= 1
    expect("E_DIGEST", bytes(tam), "payload byte flipped under DIGESTS")
    n += 2

    w4 = C.encode(W.W4(300))
    w2 = W.W2(300)
    small = C.encode(w2, {"max_values": 100})
    # (stream rules)
    recs = records(b)
    expect("E_UNKNOWN_CRITICAL", join([records(baselines.Inline.encode([]))[0]] + recs[1:]), "BATCH in a draft.2 stream")
    expect("E_TRUNCATED", b[:-5], "truncated batch")
    # context confusion: a batch whose lineage leaves the batch, moved to another stream or reordered
    sr = records(small)
    other = records(C.encode(W.W1(100), {"max_values": 100}))[1]
    expect("E_REF", join([sr[0], other, sr[2]]), "batch with external back-references copied after another prefix (xchk)")
    expect("E_REF", join([sr[0], sr[2]]), "batch with external back-references copied to the front of a stream")
    expect("E_REF", join([sr[0], sr[1], sr[3], sr[2]]), "batches reordered")
    selfc = C.encode(w2, {"max_values": 100, "cross_batch": False})
    scr = records(selfc)
    assert S.same(w2[100:200], C.decode(join([scr[0], scr[2]])))[0], "self-contained batch decodes anywhere"
    n += 5

    # (templates and selectors)
    def swap_prov(nn, ch):  # same meaning (selector remapped), templates no longer in first-use order
        a, c = child(ch, T["PROV"], 0), child(ch, T["PROV"], 1)
        ch[a], ch[c] = ch[c], ch[a]
        for k, (t, v, body) in enumerate(ch):
            f, p = dec_uv(body, 0, len(body)) if t == C.SEL else (None, 0)
            if f == 2:
                w, p = dec_uv(body, p, len(body))
                idx, q = C._unpack(body, p, len(body), nn, w, "SEL")
                idx = [{0: 1, 1: 0}.get(x, x) for x in idx]
                ch[k] = (t, v, body[:p] + C._pack(idx, w) + body[q:])
        return nn, ch
    swapped = edit_batch(w4, swap_prov)
    expect("E_ORDER", swapped, "templates not in first-use order")
    expect("E_DOMAIN", edit_batch(w4, lambda nn, ch: (nn, ch[:child(ch, T["PROV"])] + [ch[child(ch, T["PROV"])]] + ch[child(ch, T["PROV"]):])),
           "repeated template")

    def add_unused(nn, ch):  # 12 PROV templates -> 13 keeps SEL width 4
        k = child(ch, T["PROV"], 11)
        extra = xf.enc_prov({"origin": "conversion", "producer": "99" * 16, "op": "x"})
        t, v, bs, be, _ = read_header(extra, 0, len(extra))
        return nn, ch[:k + 1] + [(t, v, extra[bs:be])] + ch[k + 1:]
    expect("E_DOMAIN", edit_batch(w4, add_unused), "unused template")

    def eps_in_template(nn, ch):
        k = child(ch, T["BOUND"])
        rb = xf.enc_bound(W.b_abs([1.0]))
        t, v, bs, be, _ = read_header(rb, 0, len(rb))
        ch[k] = (t, v, rb[bs:be])
        return nn, ch
    expect("E_SHAPE", edit_batch(w4, eps_in_template), "BOUND template carrying magnitudes")
    expect("E_MISSING", edit_batch(w4, lambda nn, ch: (nn, [c for c in ch if c[0] != C.SEL])), "SEL missing")

    w3 = C.encode(W.W4(3))  # 3 values: 2-bit bound selector = 6 bits, padding 2 bits
    def flip_pad(nn, ch):
        k = child(ch, C.SEL)
        t, v, body = ch[k]
        body = body[:-1] + bytes([body[-1] | 0x80])
        ch[k] = (t, v, body)
        return nn, ch
    expect("E_DOMAIN", edit_batch(w3, flip_pad), "SEL padding bits not zero")
    n += 6

    # (magnitude columns)
    def mags_count(nn, ch):
        k = child(ch, C.MAGS)
        t, v, body = ch[k]
        ti, mt, M, mode, p = mags_head(body)
        ch[k] = (t, v, enc_uv(ti) + enc_uv(mt) + enc_uv(M + 1) + enc_uv(mode) + body[p:])
        return nn, ch
    expect("E_SHAPE", edit_batch(C.encode(W.W3(50)), mags_count), "MAGS count against granules")

    def exc_equal(nn, ch):  # add an exception equal to what the rule gives at position 0
        k = child(ch, C.MAGS)
        t, v, body = ch[k]
        ti, mt, M, mode, p = mags_head(body)
        assert mode == C.DERIVED
        a, bb = struct.unpack("<dd", body[p:p + 16])
        nx, q = dec_uv(body, p + 16, len(body))
        assert nx == 0
        x0 = struct.unpack("<d", W.W1(1)[0]["data"])[0]
        ch[k] = (t, v, body[:p + 16] + enc_uv(1) + enc_uv(0) + xf.enc_mag(abs(x0) * a + bb, mt) + body[q:])
        return nn, ch
    expect("E_DOMAIN", edit_batch(C.encode(W.W1(50)), exc_equal), "DERIVED exception equal to the rule")

    def const_bomb(nn, ch):  # 2^40 magnitudes declared in a CONST column: rejected before anything is allocated
        k = child(ch, C.MAGS)
        t, v, body = ch[k]
        ti, mt, M, mode, p = mags_head(body)
        ch[k] = (t, v, enc_uv(ti) + enc_uv(mt) + enc_uv(1 << 40) + enc_uv(mode) + body[p:])
        return nn, ch
    expect("E_SHAPE", edit_batch(C.encode(W.W3(50)), const_bomb), "CONST column declaring 2^40 magnitudes")
    expect("E_MISSING", edit_batch(C.encode(W.W1(50)), lambda nn, ch: (nn, [c for c in ch if c[0] != C.MAGS])), "MAGS column missing")

    def payload_short(nn, ch):
        k = child(ch, C.PAYLOAD)
        t, v, body = ch[k]
        ch[k] = (t, v, body[:-1])
        return nn, ch
    expect("E_LENGTH", edit_batch(C.encode(W.W1(50)), payload_short), "PAYLOAD length")
    n += 5

    # (more selector, template, column and per-value checks)
    def sel_range(nn, ch):
        k = [i for i, c in enumerate(ch) if c[0] == C.SEL and c[2][0] == 2][0]
        t, v, body = ch[k]
        f, p = dec_uv(body, 0, len(body))
        w, p = dec_uv(body, p, len(body))
        idx, q = C._unpack(body, p, len(body), nn, w, "SEL")
        idx[0] = (1 << w) - 1
        ch[k] = (t, v, body[:p] + C._pack(idx, w) + body[q:])
        return nn, ch
    expect("E_REF", edit_batch(w4, sel_range), "SEL index beyond the template table")

    def sel_single(nn, ch):
        ch.append((C.SEL, 1, enc_uv(0) + enc_uv(1) + bytes((nn + 7) // 8)))
        ch.sort(key=lambda c: c[0])
        return nn, ch
    expect("E_UNEXPECTED", edit_batch(C.encode(W.W1(50)), sel_single), "SEL for a field with one template")

    def prov_inputs(nn, ch):
        k = child(ch, T["PROV"])
        rb = xf.enc_prov({"origin": "engine-output", "producer": P1, "op": "arith.add", "inputs": {"digests": ["aa" * 32]}})
        t, v, bs, be, _ = read_header(rb, 0, len(rb))
        ch[k] = (t, v, rb[bs:be])
        return nn, ch
    expect("E_DOMAIN", edit_batch(C.encode(W.W1(50)), prov_inputs), "PROV template carrying INPUTS")

    def mags_mtype(nn, ch):
        k = child(ch, C.MAGS)
        t, v, body = ch[k]
        ti, mt, M, mode, p = mags_head(body)
        assert mt == 4 and mode == C.CONST
        ch[k] = (t, v, enc_uv(ti) + enc_uv(2) + enc_uv(M) + enc_uv(mode) + struct.pack("<f", 0.0))
        return nn, ch
    expect("E_DOMAIN", edit_batch(C.encode(W.W3(50)), mags_mtype), "MAGS mtype differs from its template")

    def dict_order(nn, ch):
        k = child(ch, C.MAGS)
        t, v, body = ch[k]
        ti, mt, M, mode, p = mags_head(body)
        assert mode == C.DICT and mt == 4
        kk, q = dec_uv(body, p, len(body))
        e = bytearray(body[q:q + kk])
        e[0], e[1] = e[1], e[0]
        ch[k] = (t, v, body[:q] + bytes(e) + body[q + kk:])
        return nn, ch
    expect("E_ORDER", edit_batch(C.encode(W.W6(5)), dict_order), "DICT entries not increasing")

    bad_bw = V("f64", [4], struct.pack("<4d", 1, 2, 3, 4), {"kind": "abs", "sense": "backward", "derivation": "certified",
               "norm": "max", "gran": "tensor", "mtype": "f64", "eps": [1e-10, 2e-12]}, op="arith.add")
    expect("E_DOMAIN", C.encode([bad_bw, dict(bad_bw, data=struct.pack("<4d", 5, 6, 7, 8))]), "backward bound outside linalg.solve")

    def dig_alg(nn, ch):
        k = child(ch, C.DIGESTS)
        t, v, body = ch[k]
        ch[k] = (t, v, enc_uv(2) + body[1:])
        return nn, ch
    expect("E_DOMAIN", edit_batch(bd, dig_alg), "DIGESTS alg")

    def lit_unused(nn, ch):  # a second, unused literal digest in the LINKS table
        k = child(ch, C.LINKS)
        t, v, body = ch[k]
        L, p = dec_uv(body, 0, len(body))
        ch[k] = (t, v, enc_uv(L + 1) + body[p:p + 32 * L] + b"\xee" * 32 + body[p + 32 * L:])
        return nn, ch
    expect("E_DOMAIN", edit_batch(C.encode(W.W7(5)), lit_unused), "LINKS table entry unused")
    n += 8

    # (unknown children and the safe-to-ignore SEEDS)
    def add_child(t):
        def f(nn, ch):
            ch.append((t, 1, b"\x00"))
            ch.sort(key=lambda c: c[0])
            return nn, ch
        return f
    assert S.same(W.W1(50), C.decode(edit_batch(C.encode(W.W1(50)), add_child(0x7D))))[0], "GREASE child skipped"
    expect("E_UNKNOWN_CRITICAL", edit_batch(C.encode(W.W1(50)), add_child(0xA0)), "unknown must-understand column")
    w6 = W.W6(5)
    bad = edit_batch(C.encode(w6), lambda nn, ch: (nn, [(t, v, b"\x07" if t == C.SEEDS else body) for t, v, body in ch]))
    got = C.decode(bad)
    assert all("seed" not in g["prov"] for g in got), "malformed SEEDS is skipped (rule 3.8)"
    stripped = [dict(v, prov={k: x for k, x in v["prov"].items() if k != "seed"}) for v in w6]
    assert S.same(stripped, got)[0]
    n += 3
    print(f"selftest: {n} groups of checks passed")


if __name__ == "__main__":
    main()
