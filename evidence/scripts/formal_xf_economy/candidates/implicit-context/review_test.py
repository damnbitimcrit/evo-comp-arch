"""Adversarial review of the implicit-context (ICX) candidate.

    python3 evidence/scripts/formal_xf_economy/candidates/implicit-context/review_test.py [--quick]

Written by the reviewer, not the designer. Sections:
  A  losslessness (semantics.same) on adversarial rich values, under several encoder policies,
     with draft.2 inline as the control (a case the control also fails is a harness/baseline issue)
  B  heterogeneous workloads that defeat sharing: metadata bytes against inline and DEFS
  C  stream attacks: truncation at a SEAL, trailing CONTEXT, SEAL malleability, DEFS inside an
     epoch, drop + re-seal, an EXTEND that adds nothing, explicit digest vs back-reference
  D  richness outside the harness RichValue: per-value NOTE / unknown children, skipped EVIDENCE,
     -0.0 magnitudes, AFFINE scale sign
  E  resources: extend-context and template-scan cost, rule expansion ratio, random-access seal cost
Each line is PASS (behaves as the design claims), FINDING (deviates, with the evidence) or INFO.
"""
from __future__ import annotations

import hashlib
import math
import os
import random
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import codec as C  # noqa: E402
import semantics as S  # noqa: E402
import baselines  # noqa: E402
import workloads as W  # noqa: E402
from xf import T, XFError, enc_record, enc_uv, read_header, dec_uv  # noqa: E402

xf = C.xf
QUICK = "--quick" in sys.argv
COUNTS = {"PASS": 0, "FINDING": 0, "INFO": 0}


def say(kind, what):
    COUNTS[kind] += 1
    print(f"{kind:8s}{what}", flush=True)


def recs(b):
    pos, out = 0, []
    while pos < len(b):
        t, v, bs, be, st = read_header(memoryview(b), pos, len(b))
        out.append((t, bytes(b[st:be])))
        pos = be
    return out


def join(rs):
    return b"".join(r for _, r in rs)


def body(r):
    _, _, bs, be, _ = read_header(memoryview(r), 0, len(r))
    return r[bs:be]


def dec(b):
    try:
        return "ok", C.decode(b)
    except XFError as e:
        return e.code, None
    except Exception as e:  # noqa: BLE001  a crash is a finding, not hidden
        return f"CRASH {type(e).__name__}: {e}"[:160], None


def rechain(rs):
    """Recompute every tag, SEAL and context id after a structural edit (all unkeyed, so any
    relay or attacker can do this). Returns the new record list."""
    out, anchor, cid, tb, j, h = [], None, None, 0, 0, None
    for t, r in rs:
        if t == T["HELLO"]:
            anchor = C.sha(C.DH, r)
        elif t == C.CONTEXT:
            b = body(r)
            p = 0
            for _ in range(3):
                _, p = dec_uv(b, p, len(b))
            tb, _ = dec_uv(b, p, len(b))
            cid = C.sha(C.DC, anchor, r)
            h, j = hashlib.sha256(C.DS + cid), 0
        elif t == C.CVALUE:
            b = body(r)
            if tb:
                b = C.sha(C.DT, cid, enc_uv(j))[:tb] + b[tb:]
            r = enc_record(C.CVALUE, 1, b)
        elif t == C.SEAL:
            d = h.copy().digest()
            r = enc_record(C.SEAL, 1, enc_uv(1) + enc_uv(j) + d)
            anchor = d
        if t in (C.CVALUE, T["VALUE"]) and cid is not None:
            h.update(r)
            j += 1
        out.append((t, r))
    return out


# ------------------------------------------------------------ rich values --

def f64b(*xs):
    return struct.pack(f"<{len(xs)}d", *xs)


def nan_payload(bits):
    return struct.unpack("<d", struct.pack("<Q", bits))[0]


def V(etype, dims, data, bound, op="arith.add", producer="ab" * 16, origin="engine-output", inputs=None,
      seed=None, verified=None, affine=None):
    rep = {"etype": etype, "dims": list(dims)}
    if affine is not None:
        rep["affine"] = affine
    p = {"origin": origin, "producer": producer, "op": op}
    if inputs is not None:
        p["inputs"] = list(inputs)
    if seed is not None:
        p["seed"] = seed
    if verified is not None:
        p["verified"] = verified
    return {"repr": rep, "bound": bound, "prov": p, "data": data}


def B(kind, gran="tensor", mt="f64", eps=(), norm="max", block=None, der="certified", sense="forward", **kw):
    b = {"kind": kind, "sense": sense, "derivation": der}
    if kind in ("exact", "unknown"):
        b.update(kw)
        return b
    b.update(norm=norm, gran=gran, mtype=mt)
    if block is not None:
        b["block"] = list(block)
    if kind == "dist.moments":
        b["mu"], b["sigma"] = list(kw.pop("mu")), list(kw.pop("sigma"))
        b.setdefault("family", kw.pop("family", "gaussian"))
        b.setdefault("corr", kw.pop("corr", "independent"))
    else:
        b["eps"] = list(eps)
    b.update(kw)
    return b


def rnd_mt(x, mt):
    """x rounded up into mtype mt, as a float (or 'inf'), so the rich value is exactly representable."""
    y = xf.dec_mag(xf.enc_mag(x, xf.MTYPE_CODE[mt]), xf.MTYPE_CODE[mt], 0)
    return "inf" if y == math.inf else y


def gs(etype, dims, gran, block, data):
    return C.granule_s(xf.ETYPE_CODE[etype], dims, gran, block, data)


def trit_bytes(ts):
    ts = list(ts) + [0] * (-len(ts) % 5)
    return bytes(sum((ts[i + k] + 1) * 3 ** (4 - k) for k in range(5)) for i in range(0, len(ts), 5))


def cases():
    rng = random.Random(20261130)
    out = {}
    out["zero values"] = []
    out["one scalar"] = [V("f64", [], f64b(1.5), B("abs", eps=[2.0 ** -53]))]
    # empty tensors, every granularity
    out["empty tensors"] = [
        V("f64", [0], b"", B("abs", "tensor", "f64", [0.5])),
        V("f32", [3, 0], b"", B("rel", "element", "f32", [])),
        V("i8", [0, 5], b"", B("abs", "block", "e8", [], block=[2, 2])),
        V("trit5", [0], b"", B("abs", "tensor", "e8", ["inf"])),
        V("u16", [0], b"", B("dist.moments", "element", "f16", mu=[], sigma=[])),
        V("f64", [0], b"", B("prob.abs", "tensor", "e8", [0.0], delta=0.5, scope="each")),
    ] * 3
    # rank 0 with block granularity (block rank 0, one granule)
    out["rank0 block"] = [V("f64", [], f64b(x), B("abs", "block", "f64", [abs(x) * 2.0 ** -52], block=[]))
                          for x in (3.0, -0.0, 1e300, 5e-324)] * 10
    # non-finite data: rule-derivable element bounds with +inf on non-finite elements, plus exceptions
    nf = []
    specials = [math.nan, math.inf, -math.inf, nan_payload(0x7FF8000000000123), nan_payload(0xFFF0000000000001)]
    for i in range(80):
        xs = [rng.uniform(-8, 8) for _ in range(8)]
        xs[i % 8] = specials[i % len(specials)]
        eps = [C.E8[C.e8code(abs(x) * 2.0 ** -20)] if math.isfinite(x) else math.inf for x in xs]
        if i % 7 == 0:
            eps[i % 8] = 1.0  # a finite bound on a non-finite element: an exception to the rule
        nf.append(V("f64", [8], f64b(*xs), B("abs", "element", "e8", ["inf" if e == math.inf else e for e in eps])))
    nf.append(V("f64", [3], f64b(math.nan, 1.0, 2.0), B("abs", "tensor", "f64", [0.25])))  # finite tensor eps on NaN data
    nf.append(V("f64", [2, 2], f64b(math.inf, 1, 2, 3), B("abs", "block", "f64", [0.5, 0.25], block=[1, 2])))
    out["non-finite data"] = nf
    # inf magnitudes on finite data
    out["inf magnitudes"] = [V("f64", [3], f64b(1, 2, 3), B("abs", "element", m, ["inf", "inf", "inf"]))
                             for m in ("f64", "f32", "f16", "e8")] * 5
    # -0.0 data, all float etypes
    out["-0.0 data"] = [
        V("f64", [2], f64b(-0.0, 0.0), B("abs", "element", "f64", [2.0 ** -60, 2.0 ** -60])),
        V("f32", [1], struct.pack("<f", -0.0), B("rel", "tensor", "f32", [0.0])),
        V("f16", [1], struct.pack("<e", -0.0), B("abs", "element", "f16", [0.0])),
        V("bf16", [1], struct.pack("<f", -0.0)[2:], B("abs", "element", "e8", [0.0])),
    ] * 20
    # block granularity, uneven tiles, a block larger than the tensor, block == element
    blk = []
    for i in range(60):
        xs = [rng.uniform(-2, 2) for _ in range(35)]
        d = struct.pack("<35f", *xs)
        for bb in ([3, 2], [7, 5], [10, 10], [1, 1]):
            ss = gs("f32", [7, 5], "block", bb, d)
            blk.append(V("f32", [7, 5], d, B("abs", "block", "f32", [rnd_mt(s * 2.0 ** -23, "f32") for s in ss], block=bb)))
    out["block granularity"] = blk
    # dist.moments: rule-able mu and sigma, const mu, random sigma, block, tensor, e8
    dm = []
    for i in range(50):
        xs = [rng.uniform(-1, 1) for _ in range(6)]
        d = f64b(*xs)
        ss = gs("f64", [6], "element", None, d)
        dm.append(V("f64", [6], d, B("dist.moments", "element", "f64", mu=[s * 2.0 ** -40 for s in ss],
                                      sigma=[s * 2.0 ** -45 + 2.0 ** -60 for s in ss])))
        dm.append(V("f64", [6], d, B("dist.moments", "element", "f64", mu=[1e-9] * 6,
                                      sigma=[rng.random() for _ in range(6)], family="any", corr="any")))
        dm.append(V("f64", [6], d, B("dist.moments", "block", "e8", mu=[2.0 ** -30] * 2, sigma=["inf", 0.0], block=[3])))
        dm.append(V("f64", [6], d, B("dist.moments", "tensor", "f16", mu=[rnd_mt(0.1, "f16")], sigma=[0.0])))
    out["dist.moments"] = dm
    # probabilistic kinds: per-value delta, edge deltas, both scopes, prob.rel f16
    pr = []
    for i in range(60):
        x = rng.uniform(-3, 3)
        dl = [0.0, 1.0, 5e-324, 0.01, rng.random()][i % 5]
        pr.append(V("f64", [], f64b(x), B("prob.abs", "tensor", "e8", [C.E8[C.e8code(abs(x) * 1e-3)]],
                                           delta=dl, scope=["joint", "each"][i % 2], der="measured")))
        pr.append(V("f32", [4], struct.pack("<4f", *[x] * 4), B("prob.rel", "element", "f16", [rnd_mt(0.001, "f16")] * 4,
                                                               delta=0.05, scope="each")))
    out["prob kinds"] = pr
    # AFFINE: tensor, block, f16 scales, -0.0 scale, trit5 with affine, rule over stored integers
    af = []
    for i in range(40):
        q = [rng.randint(-128, 127) for _ in range(16)]
        d = struct.pack("<16b", *q)
        aff = {"stype": "f64", "gran": "block", "block": [2, 2], "scales": [0.5, -0.0, 2.0 ** -7, 3.0]}
        ss = gs("i8", [4, 4], "element", None, d)
        af.append(V("i8", [4, 4], d, B("abs", "element", "e8", [C.E8[C.e8code(s * 2.0 ** -8)] for s in ss]), affine=aff))
        af.append(V("u16", [3], struct.pack("<3H", 1, 65535, 0), B("exact"),
                    affine={"stype": "f16", "gran": "tensor", "scales": [rnd_mt(0.3, "f16")]}))
        ts = [rng.choice([-1, 0, 1]) for _ in range(7)]
        af.append(V("trit5", [7], trit_bytes(ts), B("abs", "element", "f64", [abs(t) * 0.125 for t in ts]),
                    affine={"stype": "f32", "gran": "tensor", "scales": [0.75]}))
    out["affine"] = af
    # trit5 with padding, several lengths, rule-able and per-value bounds
    tr = []
    for n in (1, 4, 5, 6, 11, 23):
        for k in range(8):
            ts = [rng.choice([-1, 0, 1]) for _ in range(n)]
            tr.append(V("trit5", [n], trit_bytes(ts), B("abs", "element", "e8", [2.0 ** -3 if t else 0.0 for t in ts])))
            tr.append(V("trit5", [n], trit_bytes(ts), B("abs", "tensor", "f64", [0.5])))
    out["trit5"] = tr
    # ops: very long, unicode, empty, NUL
    longop = "x." + "k" * 100000
    out["long and odd ops"] = [V("f64", [], f64b(i), B("exact"), op=op) for i, op in
                               enumerate([longop, "linalg.solvé\U0001F600", "", "a\x00b", longop] * 4)]
    # many distinct producers and ops
    out["many producers"] = [V("f64", [], f64b(i), B("abs", eps=[1e-9]), producer=f"{i:032x}", op=f"op.{i}")
                             for i in range(1500 if QUICK else 3000)]
    # lineage edge cases: not in stream, forward, self, duplicates, cycles, many inputs, window edges
    vals = [V("f64", [], f64b(1000 + i), B("abs", eps=[1e-12])) for i in range(40)]
    digs = [S.digest(v) for v in vals]
    ext = [hashlib.sha256(b"ext%d" % i).hexdigest() for i in range(5)]
    for i, v in enumerate(vals):
        ins = []
        if i % 5 == 0:
            ins = [ext[i % 5], ext[(i + 1) % 5]]                     # not in the stream
        elif i % 5 == 1 and i + 3 < len(vals):
            ins = [digs[i + 3]]                                         # forward reference
        elif i % 5 == 2:
            ins = [digs[i], digs[i], digs[i - 1]]                       # self reference, duplicates
        elif i % 5 == 3:
            ins = []                                                    # explicit empty lineage
        else:
            ins = [digs[j] for j in range(i)] + ext                     # many inputs
        v["prov"]["inputs"] = ins
    vals[10]["prov"]["inputs"], vals[11]["prov"]["inputs"] = [digs[11]], [digs[10]]  # a cycle
    dup = V("f64", [], f64b(1000 + 7), B("abs", eps=[1e-12]), inputs=[digs[7]])  # same digest as value 7
    out["lineage edge cases"] = vals + [dup] + [V("f64", [], f64b(2000 + i), B("abs", eps=[1e-12]),
                                                  inputs=[digs[i % 40], digs[(i + 1) % 40]]) for i in range(40)]
    # backward sense (linalg.solve), f64 and e8
    bw = [V("f64", [4], f64b(1, 2, 3, 4), B(k, "tensor", m, [rnd_mt(1e-9 * (i + 1), m), rnd_mt(1e-12, m)], sense="backward",
                                            norm=["max", "l1", "l2"][i % 3], **({"delta": 0.01, "scope": "joint"} if k == "prob.abs" else {})),
            op="linalg.solve") for i in range(30) for k, m in (("abs", "f64"), ("prob.abs", "e8"))]
    out["backward sense"] = bw
    # evidence: unique per value, unicode, empty string; seeds; attestations
    out["evidence seed verified"] = [V("f64", [], f64b(i), B("abs", eps=[1e-9], der="measured",
                                                             evidence=[f"M-run-{i:05d}", "é", ""][: 1 + i % 3]),
                                       seed=["", "00", "ff" * 64][i % 3],
                                       verified={"verifier": "99" * 16, "verdict": ["pass", "fail"][i % 2]})
                                     for i in range(200)]
    # integers beyond 2^53, extremes, with rule-able bounds
    ints = []
    for i in range(40):
        u = [2 ** 64 - 1, 2 ** 53 + 1, 0, rng.randrange(2 ** 64)]
        d = struct.pack("<4Q", *u)
        ints.append(V("u64", [4], d, B("abs", "element", "f64", [float(x) * 2.0 ** -60 for x in u])))
        q = [-(2 ** 63), 2 ** 63 - 1, -1, 0]
        ints.append(V("i64", [4], struct.pack("<4q", *q), B("abs", "tensor", "e8", [C.E8[C.e8code(2.0 ** 63 * 2.0 ** -10)]])))
    out["big integers"] = ints
    # rank 32 of ones, element granularity
    out["rank 32"] = [V("f32", [1] * 32, struct.pack("<f", 0.5 * i), B("abs", "element", "f32", [0.5])) for i in range(10)]
    # e8 rule at power-of-two boundaries and f16 rounding: a*s exactly 2^k, and just above
    eb = []
    for i in range(100):
        k = rng.randint(-20, 20)
        xs = [2.0 ** k, 2.0 ** k * (1 + 2.0 ** -52), 1.5 * 2.0 ** k, 0.0]
        d = f64b(*xs)
        eb.append(V("f64", [4], d, B("abs", "element", "e8", [C.E8[C.e8code(abs(x) * 2.0 ** -10)] for x in xs])))
        eb.append(V("f64", [4], d, B("rel", "element", "f16", [rnd_mt(abs(x) * 2.0 ** -12 + 2.0 ** -20, "f16") for x in xs])))
    out["e8 and f16 boundaries"] = eb
    # composed bounds that no rule fits (propagated error)
    cb = []
    acc = 0.0
    for i in range(500):
        x = rng.uniform(-1e3, 1e3)
        acc = acc * 0.9 + abs(x) * 2.0 ** -53 * rng.randint(1, 9)
        cb.append(V("f64", [], f64b(x), B("abs", eps=[acc])))
    out["composed bounds"] = cb
    # everything at once, interleaved
    mix = []
    for name in list(out):
        mix.extend(out[name][:15])
    rng.shuffle(mix)
    out["shuffled mix"] = mix
    return out


POLICIES = [{}, {"tag": 0}, {"tag": 2, "batch": 3}, {"tag": 4, "batch": 7}, {"rules": False}, {"window": 1},
            {"window": 5, "batch": 16}, {"batch": 2, "reset_every": 1}, {"ref_max": 64}, {"backrefs": False},
            {"nonce": "c3" * 16, "batch": 64}]


def test_A():
    print("\n== A. losslessness on adversarial rich values")
    allc = cases()
    for name, vals in allc.items():
        try:
            ok_inline, why_i = S.same(vals, baselines.Inline.decode(baselines.Inline.encode(vals)))
        except Exception as e:  # noqa: BLE001
            ok_inline, why_i = False, f"crash {e!r}"[:100]
        bad = []
        for pol in (POLICIES if not QUICK or len(vals) < 500 else POLICIES[:3]):
            try:
                b = C.encode(vals, **pol)
                code, got = dec(b)
                ok, why = (S.same(vals, got) if got is not None else (False, code))
            except Exception as e:  # noqa: BLE001
                ok, why = False, f"encoder crash {type(e).__name__}: {e}"[:160]
            if not ok:
                bad.append(f"{pol}: {why}")
        b0 = C.encode(vals)
        try:
            det = C.encode(C.decode(b0)) == b0
        except Exception:  # noqa: BLE001
            det = False
        if bad:
            say("FINDING", f"[{name}] LOSSY under {len(bad)} policies, first: {bad[0][:200]} (draft.2 inline control: {'ok' if ok_inline else why_i[:80]})")
        else:
            say("PASS", f"[{name}] {len(vals)} values lossless under {len(POLICIES)} policies; deterministic re-encode={det}; "
                        f"ICX {len(b0)} B vs inline {len(baselines.Inline.encode(vals))} B"
                        + ("" if ok_inline else f"  (control draft.2 inline is LOSSY here: {why_i[:90]})"))
        if not det:
            say("FINDING", f"[{name}] encode(decode(encode(x))) != encode(x)")
    # the AFFINE -0.0 scale: semantics.same compares scales as floats, so check the bits directly
    v = allc["affine"][0]
    got = C.decode(C.encode([v]))[0]
    s_in = [struct.pack("<d", s).hex() for s in v["repr"]["affine"]["scales"]]
    s_out = [struct.pack("<d", s).hex() for s in got["repr"]["affine"]["scales"]]
    say("PASS" if s_in == s_out else "FINDING", f"AFFINE scale -0.0 keeps its sign bit through ICX ({s_out[1]}); "
        "note semantics.same compares AFFINE scales as floats (-0.0 == 0.0), a harness gap")


# --------------------------------------------------------- B heterogeneity --

def meta(enc, vals):
    b = enc(vals)
    return (len(b) - S.payload_bytes(vals)) / max(1, len(vals)), len(b)


def hetero():
    rng = random.Random(77)
    n = 1500 if QUICK else 3000
    H = {}
    H["H1 unique producer+op per scalar"] = [V("f64", [], f64b(rng.uniform(-1, 1)), B("abs", eps=[2.0 ** -53]),
                                               producer=os.urandom(16).hex(), op=f"engine{i}.op") for i in range(n)]
    H["H2 unique evidence id per value (measured bounds)"] = [
        V("f64", [], f64b(x := rng.uniform(-1, 1)), B("abs", eps=[abs(x) * 2.0 ** -40], der="measured", evidence=[f"M-run-{i:06d}"]))
        for i in range(n)]
    H3 = []
    for i in range(n):
        et = rng.choice(["f64", "f32", "i16", "u8", "trit5", "bf16"])
        dims = [rng.randint(1, 6) for _ in range(rng.randint(0, 3))]
        cnt = xf.elem_count(dims)
        if et == "trit5":
            d = trit_bytes([rng.choice([-1, 0, 1]) for _ in range(cnt)])
        else:
            d = os.urandom(xf.data_size(xf.ETYPE_CODE[et], dims))
            if et in ("f64", "f32", "bf16"):
                d = bytes(len(d))  # avoid NaN patterns in random float bytes; zeros are fine
        g = rng.choice(["tensor", "element", "block"])
        blk = [rng.randint(1, 3) for _ in dims] if g == "block" else None
        G = xf.granule_count(g, dims, blk)
        mt = rng.choice(["f64", "f32", "e8"])
        H3.append(V(et, dims, d, B(rng.choice(["abs", "rel"]), g, mt, [rnd_mt(rng.random(), mt) for _ in range(G)], block=blk,
                                   der=rng.choice(["claimed", "modelled", "measured"])), producer=rng.choice(W.ENGINES)))
    H["H3 random shapes/etypes/granularities, random magnitudes"] = H3
    acc, H4 = 0.0, []
    for i in range(n):
        x = rng.uniform(-1e3, 1e3)
        acc = acc * 0.9 + abs(x) * 2.0 ** -53 * rng.randint(1, 9)
        H4.append(V("f64", [], f64b(x), B("abs", eps=[acc])))
    H["H4 W1 with propagated (composed) bounds"] = H4
    return H


def test_B():
    print("\n== B. heterogeneous workloads (metadata bytes per value)")
    for name, vals in hetero().items():
        t0 = time.perf_counter()
        mi, _ = meta(C.encode, vals)
        te = time.perf_counter() - t0
        ok, why = S.same(vals, C.decode(C.encode(vals)))
        ml, _ = meta(baselines.Inline.encode, vals)
        md, _ = meta(baselines.Defs.encode, vals)
        kind = "INFO" if ok else "FINDING"
        say(kind, f"[{name}] lossless={ok} ICX {mi:.2f} B/value, inline {ml:.2f}, DEFS {md:.2f}  (ICX encode {te:.2f}s)")
    # single-value messages (a one-scalar session message): ICX vs inline
    v = [W.W1(1)[0]]
    say("INFO", f"[one-scalar stream] ICX {len(C.encode(v))} B vs draft.2 inline {len(baselines.Inline.encode(v))} B "
                "(the encoder has no automatic fallback to VALUE)")


# ------------------------------------------------------------- C attacks --

def test_C():
    print("\n== C. stream attacks")
    # C1 truncation exactly after an intermediate (checkpoint) SEAL
    vals = W.W1(3000)
    rs = recs(C.encode(vals))
    seals = [i for i, (t, _) in enumerate(rs) if t == C.SEAL]
    cut = join(rs[:seals[0] + 1])
    code, got = dec(cut)
    say("FINDING" if code == "ok" else "PASS",
        f"C1 stream cut right after the first of {len(seals)} SEALs: decode -> {code}, "
        f"{len(got) if got else 0} of {len(vals)} values delivered, no error (DESIGN 5.3 claims a cut at a record boundary is E_TRUNCATED); "
        f"a cut after any of the {len(seals) - 1} checkpoint SEALs is silent")
    # C2 trailing CONTEXT with no values
    rs4 = recs(C.encode(W.W4(300), batch=16))
    ctxs = [i for i, (t, _) in enumerate(rs4) if t == C.CONTEXT]
    code, got = dec(join(rs4[:ctxs[1] + 1]))
    say("FINDING" if code == "ok" else "PASS", f"C2 stream ending in an EXTEND CONTEXT with no values: decode -> {code} "
        "(an empty trailing epoch is accepted; mid-stream the same is E_UNEXPECTED)")
    # C3 a checkpoint SEAL can be removed: two byte strings, same values, both accepted
    rm = rs[:seals[0]] + rs[seals[0] + 1:]
    code, got = dec(join(rm))
    same = got is not None and S.same(vals, got)[0]
    say("FINDING" if code == "ok" and same else "PASS",
        f"C3 checkpoint SEAL #{seals[0]} deleted (not followed by CONTEXT): decode -> {code}, same values={same}; "
        f"stream {len(join(rs))} B vs {len(join(rm))} B (SEAL placement is free, and so is its removal)")
    # C4 DEFS inside an ICX epoch are not covered by the seal: swap two DEFS, the value changes silently
    hello = C.hello_bytes()
    ctx = enc_record(C.CONTEXT, 1, enc_uv(0) + enc_uv(0) + enc_uv(16) + enc_uv(0))
    d64 = xf.enc_message({"t": "DEFS", "defs": [{"t": "REPR", "etype": "f64", "dims": []}]}, [])
    di64 = xf.enc_message({"t": "DEFS", "defs": [{"t": "REPR", "etype": "i64", "dims": []}]}, [])
    pv = {"t": "PROV", "origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}
    val = xf.enc_message({"t": "VALUE", "repr_ref": {"index": 0}, "bound": {"kind": "exact", "sense": "forward",
                          "derivation": "certified"}, "prov": pv, "data": f64b(1.0).hex()}, [{"t": "REPR", "etype": "f64", "dims": []}])
    a = [(T["HELLO"], hello), (C.CONTEXT, ctx), (T["DEFS"], d64), (T["DEFS"], di64), (T["VALUE"], val), (C.SEAL, b"")]
    a = rechain(a)
    b2 = list(a)
    b2[2], b2[3] = a[3], a[2]          # swap the DEFS, keep the SEAL computed for the original
    ca, ga = dec(join(a))
    cb, gb = dec(join(b2))
    say("FINDING" if cb == "ok" and ga and gb and ga[0]["repr"] != gb[0]["repr"] else "PASS",
        f"C4 two DEFS swapped inside a sealed epoch: original -> {ca} {ga[0]['repr'] if ga else ''}, swapped -> {cb} "
        f"{gb[0]['repr'] if gb else ''} with the same SEAL (DEFS/ERROR records are outside the seal and the context chain)")
    # C5 drop one value and re-seal (any relay can): later values' lineage silently changes meaning
    lv = W.W2(300)
    r2 = recs(C.encode(lv, tag=0))
    cvs = [i for i, (t, _) in enumerate(r2) if t == C.CVALUE]
    tried = []
    for k in range(290, 100, -7):  # a drop decodes only if no later value back-references value 0
        dropped = rechain(r2[:cvs[k]] + r2[cvs[k] + 1:])
        code, got = dec(join(dropped))
        tried.append((k, code))
        if code == "ok":
            break
    exp = lv[:k] + lv[k + 1:]
    changed = sum(1 for x, y in zip(exp, got or []) if x["prov"].get("inputs") != y["prov"].get("inputs"))
    say("FINDING" if code == "ok" and changed else "PASS",
        f"C5 W2: value {k} dropped and the epoch re-sealed (unkeyed, so a filtering relay can): decode -> {code}; "
        f"{changed} of {len(exp) - k} later values now decode with different INPUTS than their sources "
        f"(back-references are neighbour-relative state; draft.2 DEFS has no such dependence). Other drop points: "
        f"{[c for _, c in tried[:-1]][:4]}")
    r2t = recs(C.encode(lv, tag=1))
    cvt = [i for i, (t, _) in enumerate(r2t) if t == C.CVALUE]
    code, _ = dec(join(r2t[:cvt[k]] + r2t[cvt[k] + 1:]))
    say("PASS" if code in ("E_CONTEXT", "E_DIGEST") else "FINDING", f"C5b same drop without re-sealing, tag 1 -> {code}")
    # C6 an EXTEND context whose only child is an empty INPUTS is accepted ("adds nothing" is E_DOMAIN in DESIGN 4.2)
    r1 = recs(C.encode(W.W1(2000), tag=1))
    s1 = [i for i, (t, _) in enumerate(r1) if t == C.SEAL][0]
    ext = enc_record(C.CONTEXT, 1, enc_uv(1) + enc_uv(1) + enc_uv(65535) + enc_uv(1) + enc_record(T["INPUTS"], 1, enc_uv(0)))
    e6 = rechain(r1[:s1 + 1] + [(C.CONTEXT, ext)] + r1[s1 + 1:])
    code, got = dec(join(e6))
    say("FINDING" if code == "ok" else "PASS", f"C6 EXTEND CONTEXT adding only INPUTS(n=0) -> {code} (DESIGN 4.2: an extend that adds nothing is E_DOMAIN)")
    # C7 the same lineage as back-reference or explicit digest: two encodings of one expansion
    r3 = recs(C.encode(W.W2(20), tag=0))
    c3 = [i for i, (t, _) in enumerate(r3) if t == C.CVALUE]
    bd = body(r3[c3[5]][1])
    p = 1
    n, p = dec_uv(bd, p, len(bd))
    s, p2 = dec_uv(bd, p, len(bd))
    if s & 1:
        d = C.decode(join(r3))[5]["prov"]["inputs"][0]
        nb = bd[:p] + b"\x00" + bytes.fromhex(d) + bd[p2:]
        alt = rechain(r3[:c3[5]] + [(C.CVALUE, enc_record(C.CVALUE, 1, nb))] + r3[c3[5] + 1:])
        ok, _ = S.same(W.W2(20), C.decode(join(alt)))
        say("INFO", f"C7 back-reference rewritten as an explicit digest: decodes to the same values={ok}, "
                    f"{len(join(alt)) - len(join(r3))} B longer (encoder policy, as DESIGN 4.1 says; canonical only w.r.t. an unwritten diagnostic form)")
    # C8 known-good behaviours
    try:
        xf.decode_stream(C.encode(W.W1(5)))
        say("FINDING", "C8 a draft.2 reader accepted an ICX stream")
    except XFError as e:
        say("PASS" if e.code == "E_UNKNOWN_CRITICAL" else "FINDING", f"C8 draft.2 reader on an ICX stream -> {e.code}")
    code, _ = dec(join(rs[:seals[0] + 5]))
    say("PASS" if code == "E_TRUNCATED" else "FINDING", f"C9 cut inside an epoch (unsealed values) -> {code}")
    # C10 a value copied into another zero-nonce stream with an identical context at the same position
    a1, a2 = W.W1(30), W.W1(30)
    a2[5] = dict(a2[5], data=f64b(0.0), bound=W.b_abs([0.0]))
    ra, rb = recs(C.encode(a1)), recs(C.encode(a2))
    ia = [i for i, (t, _) in enumerate(ra) if t == C.CVALUE]
    ib = [i for i, (t, _) in enumerate(rb) if t == C.CVALUE]
    mixed = list(ra)
    mixed[ia[5]] = rb[ib[5]]
    # a streaming consumer that acts per value (draft.2 semantics) sees the foreign value; only the SEAL objects later
    dd = C.Dec()
    buf = join(mixed)
    try:
        dd.run(buf)
    except XFError as e:
        say("INFO", f"C10 foreign value at the same position in an identical-context stream: tag passes, "
                    f"{len(dd.out)} values were already emitted before {e.code} at the SEAL (values in an open epoch are unchecked)")


# ------------------------------------------------- D richness outside harness --

def test_D():
    print("\n== D. contract richness the harness RichValue does not cover")
    base = W.W1(3)
    # D1 per-value BOUND / PROV / INPUTS notes and unknown safe-to-ignore children: draft.2 carries them
    v = dict(base[0])
    v["bound"] = dict(v["bound"], notes=["calibrated on rig 3"])
    xv = S.to_xf_value(v)
    xv["prov"]["notes"] = ["run 2026-11-30"]
    xv["bound"]["unknown"] = [{"t": 0x17D, "v": 1, "body": "c0ffee"}]  # a future safe-to-ignore BOUND child
    wire2 = xf.encode_stream([baselines.HELLO, xv])
    d2 = xf.decode_stream(wire2)[1]
    kept2 = ("notes" in d2["bound"], "notes" in d2["prov"], "unknown" in d2["bound"])
    rich = {"repr": v["repr"], "bound": dict(v["bound"], unknown=xv["bound"]["unknown"]),
            "prov": dict(v["prov"], notes=xv["prov"]["notes"]), "data": v["data"]}
    try:
        bi = C.encode([rich])
        r = recs(bi)
        raw = join(r)
        kept = (b"calibrated on rig 3" in raw, b"run 2026-11-30" in raw, bytes.fromhex("c0ffee") in raw)
        say("FINDING" if not all(kept) else "PASS",
            f"D1 draft.2 wire keeps (BOUND NOTE, PROV NOTE, unknown BOUND child) = {kept2}; ICX encoder output keeps {kept}, "
            "silently, no error: a CVALUE has no slot for per-value BOUND/PROV children (Rule 5.2 pass-through breaks on conversion)")
    except Exception as e:  # noqa: BLE001
        say("FINDING", f"D1 ICX encoder crashed on a value with notes/unknown children: {e!r}"[:200])
    # D1b BTPL with an unknown safe-to-ignore child: the expansion drops it (draft.2 BOUND keeps it in 'unknown')
    rs = recs(C.encode(W.W1(4), tag=0))
    ci = [i for i, (t, _) in enumerate(rs) if t == C.CONTEXT][0]
    cb = body(rs[ci][1])
    bt = [i for i in range(len(cb))]  # find the BTPL child and append an unknown ignorable child into it
    p = 0
    for _ in range(4):
        _, p = dec_uv(cb, p, len(cb))
    kids, q = [], p
    while q < len(cb):
        t, vv, bs, be, st = read_header(memoryview(cb), q, len(cb))
        kids.append((t, cb[st:be]))
        q = be
    newk = []
    for t, r in kids:
        if t == C.BTPL:
            r = enc_record(C.BTPL, 1, body(r) + enc_record(0x17D, 1, b"\xc0\xff\xee"))
        newk.append(r)
    nctx = enc_record(C.CONTEXT, 1, cb[:p] + b"".join(newk))
    mod = rechain(rs[:ci] + [(C.CONTEXT, nctx)] + rs[ci + 1:])
    code, got = dec(join(mod))
    say("FINDING" if code == "ok" and "unknown" not in got[0]["bound"] else "PASS",
        f"D1b unknown safe-to-ignore child inside a BTPL: decode -> {code}, expansion carries it: "
        f"{got is not None and 'unknown' in got[0]['bound']} (draft.2 retains it as bound['unknown'] for relays)")
    del bt
    # D2 a skipped EVIDENCE record (Appendix A form {t, v, body}) in a bound: draft.2 encodes it, ICX crashes
    v2 = dict(base[0], bound=dict(base[0]["bound"], evidence=["ok", {"t": 0x4D, "v": 1, "body": "ff"}]))
    try:
        xf.encode_stream([baselines.HELLO, S.to_xf_value(v2)])
        d_ok = "ok"
    except Exception as e:  # noqa: BLE001
        d_ok = repr(e)
    try:
        C.encode([v2])
        c_ok = "ok"
    except Exception as e:  # noqa: BLE001
        c_ok = f"{type(e).__name__}: {e}"
    say("FINDING" if c_ok != "ok" and d_ok == "ok" else "INFO",
        f"D2 bound evidence containing a skipped EVIDENCE record: draft.2 encoder -> {d_ok}; ICX encoder -> {c_ok[:90]}")
    # D3 -0.0 magnitudes (invalid in draft.2: E_DOMAIN). draft.2 refuses to encode; ICX does not
    for mt in ("e8", "f64", "f32"):
        v3 = dict(base[0], bound=W.b_abs([-0.0], mtype=mt))
        try:
            xf.encode_stream([baselines.HELLO, S.to_xf_value(v3)])
            d_res = "encodes"
        except Exception as e:  # noqa: BLE001
            d_res = f"refuses ({type(e).__name__})"
        try:
            b = C.encode([v3])
            code, got = dec(b)
            c_res = f"encodes; own decoder -> {code}" + (f", eps bits {S.normalize(got[0])['bound']['eps']} vs source "
                                                          f"{S.normalize(v3)['bound']['eps']}" if got else "")
        except Exception as e:  # noqa: BLE001
            c_res = f"refuses ({type(e).__name__})"
        bad = c_res.startswith("encodes")
        say("FINDING" if bad else "PASS", f"D3 eps [-0.0] mtype {mt}: draft.2 {d_res}; ICX {c_res}")
    # D4 inputs: [] (explicit empty lineage) vs absent
    v4 = dict(base[0], prov=dict(base[0]["prov"], inputs=[]))
    okc, _ = S.same([v4], C.decode(C.encode([v4])))
    oki, whyi = S.same([v4], baselines.Inline.decode(baselines.Inline.encode([v4])))
    say("INFO", f"D4 prov.inputs == [] : ICX lossless={okc}; baseline xf-inline lossless={oki} ({whyi[:70]}) "
                "(the baseline's to_xf_value drops an empty INPUTS: a harness bug, not the candidate's)")


# ------------------------------------------------------------- E resources --

def test_E():
    print("\n== E. resources and random access")
    # E1 one EXTEND per value (each value adds a PROV entry): decoder copies every table per extend
    ts = []
    sizes = (1000, 2000, 4000) if QUICK else (2000, 4000, 8000)
    for n in sizes:
        vals = [V("f64", [], f64b(i), B("exact"), producer=f"{i:032x}") for i in range(n)]
        b = C.encode(vals, batch=1)
        t0 = time.perf_counter()
        C.decode(b)
        ts.append(time.perf_counter() - t0)
    say("FINDING" if ts[2] / ts[1] > 3.0 else "INFO",
        f"E1 decode time with one EXTEND context per value, n={sizes}: {[round(t, 3) for t in ts]} s "
        f"(x{ts[1] / ts[0]:.1f}, x{ts[2] / ts[1]:.1f} per doubling: quadratic; Dec.context copies R/P/B/D and their sets on every EXTEND)")
    # E1b encoder scans every template for every value: unique evidence ids make one template per value
    te = []
    for n in sizes:
        vals = [V("f64", [], f64b(i), B("abs", eps=[1e-9], der="measured", evidence=[f"M-{i}"])) for i in range(n)]
        t0 = time.perf_counter()
        C.encode(vals, batch=n)
        te.append(time.perf_counter() - t0)
    say("FINDING" if te[2] / te[1] > 3.0 else "INFO",
        f"E1b encode time, one BTPL per value (unique evidence), n={sizes}: {[round(t, 2) for t in te]} s "
        f"(x{te[1] / te[0]:.1f}, x{te[2] / te[1]:.1f} per doubling: Enc.cvalue/plan evaluate cost() against every template)")
    # E2 rule expansion ratio: trit5 data, dist.moments, element granularity, f64 magnitudes
    n = 100000
    rng = random.Random(3)
    tsv = [rng.choice([-1, 1]) for _ in range(n)]
    d = trit_bytes(tsv)
    v = V("trit5", [n], d, B("dist.moments", "element", "f64", mu=[2.0 ** -10] * n, sigma=[2.0 ** -12] * n))
    # make the bounds a rule over |t| (all |t| = 1 here, so a uniform rule)
    b = C.encode([v])
    r = [r for t, r in recs(b) if t == C.CVALUE][0]
    expanded = 2 * n * 8
    say("FINDING" if expanded / len(r) > 8 else "INFO",
        f"E2 one CVALUE of {len(r)} B (trit5[{n}] data {len(d)} B) expands to {expanded} B of mu/sigma magnitudes: "
        f"x{expanded / len(r):.0f} (DESIGN 8 says G <= 8x data bytes with <= 8 B per magnitude; actual bound is 5 x 2 x 8 = 80x; "
        "SPEC 12 'bound allocation by the bytes present' no longer holds 1:1)")
    # E3 random access: bytes a reader must hash to verify the SEAL covering value i (not counted in DESIGN 5.4)
    for wname, gen in (("W1", W.W1), ("W4", W.W4), ("W5", W.W5)):
        vals = gen()
        rs = recs(C.encode(vals))
        pos_ctx, pref, cum, need_b, hdrs = None, [], 0, [], []
        idx = []
        for i, (t, r) in enumerate(rs):
            if t == C.CONTEXT:
                pos_ctx, cum, cnt = i, 0, 0
            elif t == C.CVALUE:
                cum += len(r)
                idx.append((cum, pos_ctx))
            elif t == C.SEAL:
                # every value since the epoch's CONTEXT up to this seal must be hashed
                for k in range(len(need_b), len(idx)):
                    need_b.append(cum)
        mean = sum(need_b) / len(need_b)
        say("INFO", f"E3 {wname}: verifying the SEAL that covers a random value means hashing on average {mean:,.0f} B "
                    f"(max {max(need_b):,} B) of value records from the epoch's CONTEXT, against the {'136' if wname == 'W1' else '540' if wname == 'W4' else '142'} B "
                    "DESIGN 5.4 counts for decoding; checkpoint SEALs do not restart the hash")
    # E4 the tag formula is only in codec.py; DESIGN 3.1 defines anchor as 'the hash of the last SEAL'
    say("INFO", "E4 the tag is sha256('eca.xf.icx/tag' || cid || uvarint(j))[:tagbytes], j 0-based (codec.py:520, 1024); "
                "DESIGN.md states no formula. 'anchor = the hash of the last SEAL' (DESIGN 3.1) reads two ways: the SEAL's "
                "hash field (codec.py:506) or H(SEAL record); they differ, so two readers disagree on every later tag")
    # demonstrate the second reading gives E_CONTEXT on a valid stream
    rs = recs(C.encode(W.W4(300), batch=16, tag=1))
    alt = C.Dec()
    orig_seal = C.Dec.seal

    def seal_as_record_hash(self, buf, bs, be, start):
        orig_seal(self, buf, bs, be, start)
        self.anchor = hashlib.sha256(bytes(buf[start:be])).digest()
    C.Dec.seal = seal_as_record_hash
    try:
        alt.run(join(rs))
        res = "ok"
    except XFError as e:
        res = e.code
    finally:
        C.Dec.seal = orig_seal
    say("FINDING" if res != "ok" else "INFO", f"E4b a reader taking 'hash of the last SEAL' as H(SEAL record) on a valid W4 stream -> {res}")
    # E5 rules move RU narrowing from writers to readers: a reader narrowing binary64 -> f16 via f32
    # (the F16C / float32 path) double-rounds and expands a magnitude BELOW a*s+b (unsound), not just different
    a, b0, s = 1.0, 2.0 ** -30, 1.0
    exact = C.rule_bytes(a, b0, [s], 3)
    via32 = C.menc([struct.unpack("<f", struct.pack("<f", a * s + b0))[0]], 3)
    vx, v2 = struct.unpack("<e", exact)[0], struct.unpack("<e", via32)[0]
    say("FINDING" if exact != via32 else "INFO",
        f"E5 rule (a={a}, b=2^-30) mtype f16 at s=1: normative RU16(RN(a*s+b)) = {vx!r} (0x{exact[::-1].hex()}); "
        f"a reader narrowing via float32 gets {v2!r} (0x{via32[::-1].hex()}) < a*s+b = {a * s + b0!r}. In draft.2 readers never "
        "narrow (they read stored bytes); with rules every reader needs exact RU to f32/f16/e8 and exact int->binary64")


# ------------------------------------------------------------------ F fuzz --

def test_F():
    print("\n== F. mutation fuzz (decoder must raise XFError, never crash; seal must catch every unchained edit)")
    rng = random.Random(99)
    srcs = {"W4/batch16/tag0": (W.W4(200), {"batch": 16, "tag": 0}),
            "mixed/tag0": (cases()["shuffled mix"], {"tag": 0, "batch": 32}),
            "W2/tag1": (W.W2(150), {"tag": 1, "batch": 40})}
    n_iter = 600 if QUICK else 2500
    for name, (vals, pol) in srcs.items():
        rs = recs(C.encode(vals, **pol))
        crashes, ok_chained, ok_unchained_diff, ok_unchained_same = [], 0, [], 0
        for it in range(n_iter):
            i = rng.randrange(1, len(rs))
            t, r = rs[i]
            bd = bytearray(body(r))
            if not bd:
                continue
            op = rng.randrange(4)
            if op == 0:
                bd[rng.randrange(len(bd))] ^= 1 << rng.randrange(8)
            elif op == 1:
                p = rng.randrange(len(bd))
                bd[p] = (bd[p] + 1 + rng.randrange(255)) % 256  # never a no-op
            elif op == 2:
                del bd[rng.randrange(len(bd))]
            else:
                bd.insert(rng.randrange(len(bd) + 1), rng.randrange(256))
            mut = rs[:i] + [(t, enc_record(t, 1, bytes(bd)))] + rs[i + 1:]
            for chained in (True, False):
                m = rechain(mut) if chained else mut
                code, got = dec(join(m))
                if code.startswith("CRASH"):
                    crashes.append((name, i, NAME_OF(t), op, code))
                elif code == "ok":
                    if chained:
                        ok_chained += 1
                    elif S.same(vals, got)[0]:
                        ok_unchained_same += 1
                    else:
                        ok_unchained_diff.append((i, NAME_OF(t)))
        say("FINDING" if crashes else "PASS", f"F [{name}] {n_iter} mutations x (re-chained, raw): {len(crashes)} non-XFError crashes"
            + (f", first {crashes[0]}" if crashes else ""))
        say("FINDING" if ok_unchained_diff else "PASS",
            f"F [{name}] raw (not re-chained) mutations accepted with DIFFERENT values: {len(ok_unchained_diff)} "
            f"{ok_unchained_diff[:3]}; accepted with the same values: {ok_unchained_same}; re-chained and accepted: {ok_chained}")


def NAME_OF(t):
    return C.NEWT.get(t) or xf.NAME.get(t, str(t))


if __name__ == "__main__":
    test_A()
    test_B()
    test_C()
    test_D()
    test_E()
    test_F()
    print(f"\n{COUNTS['PASS']} pass, {COUNTS['FINDING']} findings, {COUNTS['INFO']} info")
