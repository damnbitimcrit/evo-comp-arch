"""The four panel reviewers' adversarial corpora and attacks, adapted to the 'synthesis-xa' candidate (redesign A,
expansion-canonical). Ported from the 'synthesis' version of this file; what changed is marked 'xa:'.

    cd /home/user/sq0 && python3 evidence/scripts/formal_xf_economy/candidates/synthesis-xa/adversarial_test.py [--quick]

Sources (each case names the reviewer test it comes from):
  [cb] candidates/columnar-batches/review_test.py     [sg] candidates/scoped-groups/review_test.py
  [ic] candidates/implicit-context/review_test.py     [sd] candidates/shared-descriptors/review_test.py
What changed in the port: every candidate-specific magnitude rule (DERIVED, RULE, scaled, ICX rules) is replaced by
the synthesis integer-only POW2 shape, RU_mtype(2^k * max|x|), computed here with float arithmetic plus the reference
encoder's RU (independent of codec.py); os.urandom is replaced by seeded generators; byte-level attacks are rebuilt
for the GROUP layout. xa: every 'is there a second encoding' pair is now classified against DESIGN.md sec 4: an
alternative that encodes the same expansion is ACCEPTED by design (reported LIMIT: a measured transport-level channel),
unless one of the retained structural rules rejects it (PASS); an alternative accepted with different values is a FINDING.

Sections
  A  losslessness on the reviewers' corpora x 7 encoder policies (2 of them random valid policies): semantics.same,
     decode->encode identity, expansion byte-identical to the draft.2 inline records, the same roots under every policy,
     and the expansion accepted by the draft.2 reference reader
  B  malleability: the reviewers' 'two accepted byte strings' pairs (accepted or rejected, as DESIGN.md sec 4 says);
     single-bit mutation scans (accepted-different must be 0); POW2 free bits
  C  context confusion and the threat model: what the unkeyed group digest detects (accidental faults) and what it
     does not (a malicious intermediary who re-encodes); a toy MAC over the root as a stand-in for a D-formal-33 profile
  D  reader differentials (FMA, DAZ, float narrowing) for the integer-only rule; error precedence; error codes
  E  resources: zero-size members, nesting, expansion bombs, quadratic paths, hash work
  F  mutation fuzz: no crash, no accepted change; the same mutations re-rooted by an attacker
  G  economy where the workload departs from the benchmark's shape (metadata B/value vs inline, DEFS, lzma)
Every line is PASS (behaves as DESIGN.md claims), FINDING (a defect or a cost DESIGN.md does not state), LIMIT (a
stated limit, measured) or INFO. Exit status 1 iff a section A corpus is LOSSY or any FINDING is printed.
"""
import hashlib
import hmac
import lzma
import math
import random
import os
import struct
import sys
import time
import tracemalloc

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import codec as C  # noqa: E402
import baselines as B  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402

xf, uv, rec, T = C.xf, C.enc_uv, C.enc_record, C.T
QUICK = "--quick" in sys.argv
COUNT = {"PASS": 0, "FINDING": 0, "LIMIT": 0, "INFO": 0}
LOSSY = []
H3, H2 = C._hello(C.LABEL3), C._hello("draft.2")
P1 = "11" * 16


def say(kind, tag, msg):
    COUNT[kind] += 1
    print(f"{kind:8s}[{tag}] {msg}", flush=True)


def code_of(b):
    try:
        C.decode(b)
        return "accepted"
    except xf.XFError as e:
        return e.code
    except RecursionError:
        return "RecursionError"
    except Exception as e:  # noqa: BLE001  a non-XFError is a crash, reported, never hidden
        return f"CRASH {type(e).__name__}: {e}"[:120]


def records(b, pos=0):
    out = []
    while pos < len(b):
        t, v, bs, be, st = xf.read_header(b, pos, len(b))
        out.append((t, b[st:be]))
        pos = be
    return out


def split_group(r):
    _, _, bs, be, _ = xf.read_header(r, 0, len(r))
    n, p = xf.dec_uv(r, bs, be)
    alg, p = xf.dec_uv(r, p, be)
    root, p = r[p:p + 32], p + 32
    return n, alg, root, records(r[:be], p)


def join_group(n, root, kids):
    return rec(C.GROUP, 1, uv(n) + uv(1) + root + b"".join(k for _, k in kids))


def mags_modes(b):
    """Every MAGS record of every GROUP in stream b: {tmpl, arr, mode} (mode as its DESIGN.md name)."""
    out = []
    for t, r in records(b):
        if t != C.GROUP:
            continue
        for tk, k in split_group(r)[3]:
            if tk == C.MAGS:
                bd = body_of(k)
                ti, p = xf.dec_uv(bd, 0, len(bd))
                a, p = xf.dec_uv(bd, p, len(bd))
                mo, p = xf.dec_uv(bd, p, len(bd))
                out.append({"tmpl": ti, "arr": a, "mode": C.MODE_NAME.get(mo, mo)})
    return out


def body_of(r):
    _, _, bs, be, _ = xf.read_header(r, 0, len(r))
    return r[bs:be]


def members_of(b):
    """The parsed members (codec.Mem) of every GROUP in stream b."""
    out = []
    for t, r in records(b, len(H3) if b.startswith(H3) else len(H2)):
        if t == C.GROUP:
            _, _, bs, be, _ = xf.read_header(r, 0, len(r))
            out.extend(C.parse_group(memoryview(r), bs, be, 0)[0])
    return out


def meta(enc, vals):
    return (len(enc(vals)) - S.payload_bytes(vals)) / max(1, len(vals))


def lz_meta(vals):
    raw = b"".join(bytes(v["data"]) for v in vals)
    return (len(lzma.compress(B.Inline.encode(vals), preset=9)) - len(lzma.compress(raw, preset=9))) / max(1, len(vals))


# --------------------------------------------------------------------------- generators --
ETYPES = ["f64", "f32", "f16", "bf16", "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64", "trit5"]
FLOAT_ET = ("f64", "f32", "f16", "bf16")
SIZE = {"f64": 8, "f32": 4, "f16": 2, "bf16": 2, "i8": 1, "i16": 2, "i32": 4, "i64": 8, "u8": 1, "u16": 2, "u32": 4, "u64": 8}
SPECIALS = [0.0, -0.0, math.inf, -math.inf, math.nan, 5e-324, -1e-310, 2.2250738585072014e-308, 1e300, -1e-40]


def rep_mag(x, mt):
    """x rounded up into mtype mt (name or code), diagnostic form, so the inline baseline is lossless."""
    if x == "inf" or x == math.inf:
        return "inf"
    mt = xf.MTYPE_CODE[mt] if isinstance(mt, str) else mt
    return xf._diag(xf.dec_mag(xf.enc_mag(float(x), mt), mt, 0))


def elems(et, data):
    """Element values as floats (bf16 widened); used only to build POW2-shaped magnitudes for the corpora."""
    n = len(data) // SIZE[et]
    if et == "bf16":
        return list(struct.unpack(f"<{n}f", b"".join(b"\x00\x00" + data[2 * i:2 * i + 2] for i in range(n))))
    return list(struct.unpack(f"<{n}{ {'f64': 'd', 'f32': 'f', 'f16': 'e'}[et]}", data))


def pow2_mags(et, dims, gran, block, data, k, mt):
    """RU_mt(2^k * max|x| per granule), +inf for a granule with inf/NaN, 0 for an all-zero granule: the POW2 shape.
    Built with float math + xf.enc_mag (exact when 2^k*|x| does not under- or overflow binary64): independent of codec.py."""
    xs = elems(et, data)
    if gran == "element":
        groups = [[x] for x in xs]
    elif gran == "tensor":
        groups = [xs]
    else:
        gd = [-(-d // b) if d else 0 for d, b in zip(dims, block)]
        ng = 1
        for g in gd:
            ng *= g
        groups = [[] for _ in range(ng)]
        idx = [0] * len(dims)
        for x in xs:
            gi = 0
            for a in range(len(dims)):
                gi = gi * gd[a] + idx[a] // block[a]
            groups[gi].append(x)
            for a in range(len(dims) - 1, -1, -1):
                idx[a] += 1
                if idx[a] < dims[a]:
                    break
                idx[a] = 0
    out = []
    for g in groups:
        if any(not math.isfinite(x) for x in g):
            out.append("inf")
            continue
        m = max([abs(x) for x in g] or [0.0])
        out.append(0.0 if m == 0 else rep_mag(math.ldexp(m, k) if math.ldexp(m, k) != math.inf else math.inf, mt))
    return out


def rnd_float(rng, et, special=0.15):
    x = rng.choice(SPECIALS) if rng.random() < special else rng.uniform(-1, 1) * 10.0 ** rng.randint(-8, 8)
    fmt = {"f64": "<d", "f32": "<f", "f16": "<e", "bf16": "<f"}[et]
    try:
        b = struct.pack(fmt, x)
    except OverflowError:
        b = struct.pack(fmt, math.copysign(math.inf, x))
    return b[2:] if et == "bf16" else b


def trit5(trits):
    out = bytearray()
    ts = list(trits) + [0] * (-len(trits) % 5)
    for i in range(0, len(ts), 5):
        out.append(sum((t + 1) * 3 ** (4 - k) for k, t in enumerate(ts[i:i + 5])))
    return bytes(out)


def gen_data(rng, et, n, special=0.3):
    if et == "trit5":
        return trit5([rng.choice([-1, 0, 1]) for _ in range(n)])
    if et in FLOAT_ET:
        return b"".join(rnd_float(rng, et, special) for _ in range(n))
    return rng.randbytes(n * SIZE[et])


def gen_mag(rng, mt):
    r = rng.random()
    if r < 0.08:
        return "inf"
    if r < 0.14:
        return 0.0
    if mt == "e8":
        return math.ldexp(1.0, rng.randint(1, 254) - 127)
    x = abs(rng.choice([rng.uniform(0, 10), math.ldexp(rng.random(), rng.randint(-1074, 1023)), 5e-324]))
    return rep_mag(min(x, {"f64": 1e308, "f32": 3e38, "f16": 65504.0}[mt]), mt)


def gen_bound(rng, dims, op, data=None, et=None, kind=None):
    kind = kind or rng.choice(xf.KINDS)
    b = {"kind": kind, "sense": "forward", "derivation": rng.choice(xf.DERIVS)}
    if rng.random() < 0.2:
        b["evidence"] = [rng.choice(["", "log:42", "zażółć ✓", "x" * rng.randint(1, 300)]) for _ in range(rng.randint(1, 3))]
    if kind in ("exact", "unknown"):
        return b
    gran = rng.choice(["tensor", "element", "block"])
    mt = rng.choice(["f64", "f32", "f16", "e8"])
    b.update(norm="max" if kind == "dist.moments" else rng.choice(xf.NORMS), gran=gran, mtype=mt)
    if gran == "block":
        b["block"] = [rng.randint(1, 4) for _ in dims]
    g = xf.granule_count(gran, dims, b.get("block"))
    if op == "linalg.solve" and kind in ("abs", "prob.abs") and rng.random() < 0.5:
        b["sense"], b["gran"], g = "backward", "tensor", 2
        b.pop("block", None)

    def arr():
        if data is not None and et in FLOAT_ET and b["sense"] == "forward" and rng.random() < 0.5:
            ms = pow2_mags(et, dims, b["gran"], b.get("block"), data, rng.choice([-53, -24, -11, -3, 0, 4]), mt)
            return [gen_mag(rng, mt) if rng.random() < 0.05 else m for m in ms]
        return [gen_mag(rng, mt) for _ in range(g)]
    if kind == "dist.moments":
        b["mu"], b["sigma"] = arr(), arr()
        b["family"], b["corr"] = rng.choice(xf.FAMILIES), rng.choice(xf.CORRS)
    else:
        b["eps"] = arr()
    if kind in ("prob.abs", "prob.rel"):
        b["delta"] = rng.choice([0.0, 1.0, 1e-300, 5e-324, 0.5, rng.random()])
        b["scope"] = rng.choice(xf.SCOPES)
    return b


def gen_prov(rng, digs=(), producers=None):
    op = rng.choice(["linalg.solve", "arith.add", "", "x-" + "o" * rng.randint(0, 50), "ö∂ƒ.op"])
    p = {"origin": rng.choice(xf.ORIGINS), "producer": rng.choice(producers) if producers else rng.randbytes(16).hex(), "op": op}
    r = rng.random()
    if r < 0.15:
        p["inputs"] = []
    elif r < 0.6:
        p["inputs"] = [rng.choice(list(digs)) if digs and rng.random() < 0.6 else rng.randbytes(32).hex() for _ in range(rng.randint(1, 4))]
    if rng.random() < 0.3:
        p["seed"] = rng.randbytes(rng.choice([0, 1, 8, 33])).hex()
    if rng.random() < 0.2:
        p["verified"] = {"verifier": rng.randbytes(16).hex(), "verdict": rng.choice(xf.VERDICTS)}
    return p


def gen_affine(rng, dims, scales=(-0.0, 0.0, 1.0, -2.5)):
    gran = rng.choice(["tensor", "block"]) if dims else "tensor"
    a = {"stype": rng.choice(["f64", "f32", "f16"]), "gran": gran}
    if gran == "block":
        a["block"] = [rng.randint(1, 3) for _ in dims]
    fmt = {"f64": "<d", "f32": "<f", "f16": "<e"}[a["stype"]]
    a["scales"] = [struct.unpack(fmt, struct.pack(fmt, rng.choice(list(scales) + [rng.uniform(-3, 3)])))[0]
                   for _ in range(xf.granule_count(gran, dims, a.get("block")))]
    return a


def V(etype, dims, data, bound, op="arith.add", producer="ab" * 16, origin="engine-output", **prov):
    return {"repr": {"etype": etype, "dims": list(dims)}, "bound": bound,
            "prov": {"origin": origin, "producer": producer, "op": op, **prov}, "data": bytes(data)}


def Bd(kind, gran="tensor", mt="f64", eps=(), norm="max", block=None, der="certified", sense="forward", **kw):
    return W.bound(kind, gran, mt, eps, norm, block, der, sense, **kw)


def f64b(*xs):
    return struct.pack(f"<{len(xs)}d", *xs)


# ---- [cb] columnar-batches corpora
def cb_rnd_values(rng, n, het=True, producers=4, long_ops=False, lineage=True, digests=False):
    ops = ["arith.add", "arith.mul", "linalg.solve", "linalg.matvec", ""]
    prods = [rng.randbytes(16).hex() for _ in range(producers)]
    vals = []
    for i in range(n):
        et = rng.choice(ETYPES) if het else rng.choice(("f64", "f32"))
        rank = rng.choice([0, 0, 1, 1, 2, 3]) if het else rng.choice([0, 1])
        dims = [rng.choice([0, 1, 2, 3, 5]) for _ in range(rank)] if het else [4] * rank
        data = gen_data(rng, et, xf.elem_count(dims), 0.15)
        op = rng.choice(ops)
        if long_ops and rng.random() < 0.5:
            op = "x-" + "o" * rng.randrange(1, 5000) + str(i)
        prov = {"origin": rng.choice(xf.ORIGINS), "producer": rng.choice(prods), "op": op}
        if rng.random() < 0.3:
            prov["seed"] = rng.randbytes(rng.randrange(0, 12)).hex()
        if rng.random() < 0.1:
            prov["verified"] = {"verifier": "77" * 16, "verdict": rng.choice(["pass", "fail"])}
        v = {"repr": {"etype": et, "dims": dims}, "bound": gen_bound(rng, dims, op, data, et) if het else
             gen_bound(rng, dims, op, data, et, rng.choice(["abs", "rel"])), "prov": prov, "data": data}
        if et not in FLOAT_ET and rng.random() < 0.5:
            v["repr"]["affine"] = gen_affine(rng, dims, (0.5, -0.0, 1e-5, 3.0, -2.25))
        if digests and rng.random() < 0.5:
            v["digest"] = True
        vals.append(v)
    if lineage:
        digs = [S.digest(v) for v in vals]
        for i, v in enumerate(vals):
            if rng.random() < 0.5:
                continue
            ins = []
            for _ in range(rng.randrange(1, 4)):
                c = rng.random()
                ins.append(digs[rng.randrange(i)] if c < 0.4 and i else digs[rng.randrange(i + 1, n)] if c < 0.6 and i + 1 < n
                           else digs[i] if c < 0.7 else hashlib.sha256(bytes([rng.randrange(256)])).hexdigest())
            if rng.random() < 0.2:
                ins.append(ins[0])
            v["prov"]["inputs"] = ins
        if n >= 4:
            vals[0]["prov"]["inputs"], vals[1]["prov"]["inputs"] = [digs[1]], [digs[0]]
    return vals


def cb_corpora():
    rng = random.Random(20261130)
    out = {"zero-values": [], "one-value": cb_rnd_values(rng, 1)}
    z = []
    for dims in ([], [0], [0, 5], [3, 0], [1, 1, 1]):
        data = struct.pack("<f", -0.0) * xf.elem_count(dims)
        for gran, blk in (("tensor", None), ("element", None), ("block", [1] * len(dims))):
            z.append(V("f32", dims, data, Bd("abs", gran, "f64", [0.0] * xf.granule_count(gran, dims, blk), block=blk), producer=P1, op="o"))
    out["dims0-rank0-all-grans"] = z
    nf = []
    for x in [math.nan, math.inf, -math.inf, -0.0, 0.0, 5e-324, -2.2250738585072014e-308, 1e308, -1e308, 3.0]:
        for mt in ("f64", "e8", "f16"):
            nf.append(V("f64", [], f64b(x), Bd("abs", "tensor", mt, pow2_mags("f64", [], "tensor", None, f64b(x), -53, mt)), producer=P1))
    nf.append(V("f64", [], f64b(math.nan), Bd("abs", eps=[1.0]), producer=P1))
    out["non-finite-and-signed-zero"] = nf
    dm = []
    for i in range(30):
        dims = [i % 4]
        data = struct.pack(f"<{dims[0]}d", *[i + 0.5] * dims[0])
        gran = ["tensor", "element", "block"][i % 3]
        blk = [2] if gran == "block" else None
        g = xf.granule_count(gran, dims, blk)
        dm.append(V("f64", dims, data, Bd("dist.moments", gran, "f32", mu=[rep_mag(0.1 * (i + k), 2) for k in range(g)],
                                          sigma=["inf" if (i + k) % 5 == 0 else rep_mag(0.01 * (k + 1), 2) for k in range(g)],
                                          block=blk, der="modelled", family=["any", "gaussian"][i % 2], corr=["any", "independent"][i // 2 % 2]),
                    producer=P1, op="o"))
        dm.append(V("f64", [], f64b(float(i)), Bd(["prob.abs", "prob.rel"][i % 2], "tensor", "e8", [rep_mag(2.0 ** -i, 4)], norm="l2",
                                                  der="measured", delta=[0.0, 1.0, 1e-9, i / 37][i % 4], scope=["joint", "each"][i % 2]),
                    producer=P1, op="arith.mul"))
    out["dist-moments-and-prob-kinds"] = dm
    af = []
    for i in range(25):
        ne = [0, 1, 4, 5, 7, 11][i % 6]
        v = V("trit5" if i % 2 else "i8", [ne], trit5([rng.choice([-1, 0, 1]) for _ in range(ne)]) if i % 2 else rng.randbytes(ne),
              Bd("exact"), producer=P1, origin="conversion", op="quant")
        if ne:
            v["repr"]["affine"] = {"stype": ["f64", "f32", "f16"][i % 3], "gran": "block", "block": [3],
                                   "scales": [[0.25, -0.0, 1e-300 if i % 3 == 0 else 0.5][k % 3] for k in range(-(-ne // 3))]}
            fmt = {"f64": "<d", "f32": "<f", "f16": "<e"}[v["repr"]["affine"]["stype"]]
            v["repr"]["affine"]["scales"] = [struct.unpack(fmt, struct.pack(fmt, s))[0] for s in v["repr"]["affine"]["scales"]]
        af.append(v)
    out["affine-trit5"] = af
    out["long-ops-many-producers"] = cb_rnd_values(random.Random(4), 60, producers=60, long_ops=True)
    out["backward-solve"] = [V("f64", [3], struct.pack("<3d", i, -0.0, math.nan),
                               Bd(["abs", "prob.abs"][i % 2], "tensor", "f64", [1e-10 * i, "inf" if i == 3 else 2e-12], norm=["max", "l1", "l2"][i % 3],
                                  sense="backward", **({"delta": 0.001, "scope": "joint"} if i % 2 else {})),
                               op="linalg.solve", producer=P1, inputs=["aa" * 32, "bb" * 32]) for i in range(10)]
    same_v = W.scalar(1.5, W.b_abs([2.0 ** -52]), P1, "arith.add")
    d0 = S.digest(same_v)
    out["duplicate-digests"] = [dict(same_v) for _ in range(5)] + [W.scalar(2.0, W.b_abs([2.0 ** -52]), P1, "arith.add", inputs=[d0, d0, d0]) for _ in range(4)]
    sd = []
    for i, s in enumerate(["fe", "ff", "00", "", None, "ffffffffffffffff", "0000000000000000", "01"]):
        v = W.scalar(float(i), W.b_abs([2.0 ** -50]), P1, "arith.add")
        if s is not None:
            v["prov"]["seed"] = s
        sd.append(v)
    out["seed-edge-cases"] = sd
    ctr = []
    for i in range(6):
        v = W.scalar(float(i), W.b_abs([2.0 ** -50]), P1, "arith.add")
        v["prov"]["seed"] = (0xFC + i).to_bytes(2, "big").hex() if i > 3 else bytes([0xFC + i]).hex()
        ctr.append(v)
    out["seed-counter-width-change"] = ctr
    for et, mt in (("f32", "e8"), ("f16", "f16"), ("bf16", "f32"), ("f64", "f64"), ("f64", "e8"), ("f32", "f16")):
        dv = []
        for i in range(120):
            dims = [[], [6], [2, 3]][i % 3]
            data = gen_data(rng, et, xf.elem_count(dims), 0.15)
            gran = ["tensor", "element", "block"][i // 3 % 3]
            blk = [2] * len(dims) if gran == "block" else None
            kind = ["abs", "rel", "prob.abs", "prob.rel"][i % 4]
            eps = [rep_mag(rng.uniform(0, 1), mt) if rng.random() < 0.03 else m for m in pow2_mags(et, dims, gran, blk, data, -20, mt)]
            kw = {"delta": 1e-6, "scope": "each"} if kind.startswith("prob") else {}
            dv.append(V(et, dims, data, Bd(kind, gran, mt, eps, block=blk, **kw), producer=P1, op="o", seed=(0xFFF0 + i).to_bytes(3, "big").hex()))
        out[f"pow2-heavy-{et}-{mt}"] = dv
    for seed in range(6):
        out[f"fuzz-{seed}"] = cb_rnd_values(random.Random(100 + seed), 150, het=True, producers=6, digests=seed % 2 == 1)
    e1 = [W.scalar(1.0, W.b_abs([2.0 ** -53]), P1, "arith.add"), W.scalar(2.0, W.b_abs([2.0 ** -53]), P1, "arith.add")]
    for v in e1:
        v["prov"]["inputs"] = []
    out["empty-inputs"] = e1
    return out


# ---- [sg] scoped-groups corpora
def sg_hetero(n=400, seed=11):
    rng = random.Random(seed)
    out, digs = [], []
    for _ in range(n):
        et = rng.choice(ETYPES)
        dims = [rng.randint(0, 4) for _ in range(rng.randint(0, 3))]
        prov = gen_prov(rng, digs)
        data = gen_data(rng, et, xf.elem_count(dims))
        v = {"repr": {"etype": et, "dims": dims}, "bound": gen_bound(rng, dims, prov["op"], data, et), "prov": prov, "data": data}
        if et not in FLOAT_ET and rng.random() < 0.3:
            v["repr"]["affine"] = gen_affine(rng, dims)
        out.append(v)
        digs.append(S.digest(v))
    return out


def sg_corpora():
    rng = random.Random(12)
    out = {"hetero": sg_hetero(), "zero_values": [], "one_value": sg_hetero(1, 3), "one_tensor": [W.W5(1, 7)[0]]}
    es = []
    for dims in ([], [0], [0, 3], [3, 0], [1], [1, 1, 1], [5, 7], [2, 0, 2]):
        for gran, blk in (("tensor", None), ("element", None), ("block", [1] * len(dims)), ("block", [7] * len(dims)), ("block", [2] * len(dims))):
            for et in ("f64", "f32", "i32", "u8", "trit5"):
                for _ in range(2):
                    es.append(V(et, dims, gen_data(rng, et, xf.elem_count(dims)),
                                Bd("abs", gran, "f64", [gen_mag(rng, "f64") for _ in range(xf.granule_count(gran, dims, blk))], norm="l2", block=blk),
                                producer=P1))
    out["edge_shapes"] = es
    rb = []
    rng = random.Random(13)
    for i in range(40):  # rule baits: POW2-shaped element bounds with 15% perturbations, non-finite data, -0.0, subnormals, ints
        for et, mt, k in (("f64", "f64", -53), ("f64", "e8", -6), ("f32", "f32", -24), ("f16", "f16", -11), ("bf16", "e8", -8),
                          ("f32", "f16", -10), ("f64", "f32", -30)):
            data = gen_data(rng, et, 6, 0.5)
            eps = pow2_mags(et, [6], "element", None, data, k, mt)
            eps = [gen_mag(rng, mt) if rng.random() < 0.15 else e for e in eps]
            kind = rng.choice(["abs", "rel", "prob.abs"])
            rb.append(V(et, [6], data, Bd(kind, "element", mt, eps, der="measured", **({"delta": 0.25, "scope": "joint"} if kind == "prob.abs" else {})),
                        producer="22" * 16, op="linalg.matvec"))
        for et in ("u32", "i32"):  # integer etypes: POW2 is not admissible, magnitudes fall back to the other modes
            data = rng.randbytes(24)
            rb.append(V(et, [6], data, Bd("abs", "element", "f64", [gen_mag(rng, "f64") for _ in range(6)]), producer="22" * 16, op="linalg.matvec"))
    out["rule_baits"] = rb
    mp = []
    rng = random.Random(14)
    for i in range(120):
        k, dims = i % 4, [rng.randint(0, 5)]
        data = gen_data(rng, "f64", dims[0])
        if k == 0:
            b = gen_bound(rng, dims, "x", data, "f64", "dist.moments")
        elif k == 1:
            b = gen_bound(rng, dims, "x", data, "f64", rng.choice(["prob.abs", "prob.rel"]))
        elif k == 2:
            mt = rng.choice(["f64", "e8"])
            b = Bd(rng.choice(["abs", "prob.abs"]), "tensor", mt, [gen_mag(rng, mt), gen_mag(rng, mt)], norm=rng.choice(xf.NORMS), sense="backward")
            if b["kind"] == "prob.abs":
                b["delta"], b["scope"] = rng.random(), rng.choice(xf.SCOPES)
        else:
            b = Bd("rel", "element", "e8", ["inf"] * dims[0], norm="l1", der="claimed")
        mp.append(V("f64", dims, data, b, op="linalg.solve" if k == 2 else "stat.mean", producer="33" * 16))
    out["moments_prob_backward"] = mp
    at = []
    rng = random.Random(15)
    for _ in range(150):
        et = rng.choice(["trit5", "i8", "u16", "i64"])
        dims = [rng.randint(0, 7), rng.randint(1, 3)]
        v = V(et, dims, gen_data(rng, et, xf.elem_count(dims)), Bd("abs", "element", "e8", [gen_mag(rng, "e8") for _ in range(xf.elem_count(dims))]),
              op="q.ternary", producer="44" * 16, origin="conversion")
        v["repr"]["affine"] = gen_affine(rng, dims)
        at.append(v)
    out["affine_trit"] = at
    rng = random.Random(16)
    prods = [rng.randbytes(16).hex() for _ in range(1500)]
    out["long_ops_many_producers"] = [V("f64", [], f64b(rng.random()), Bd("exact"), op="x-" + "λ" * 35000 if i % 400 == 0 else f"op.{i % 37}",
                                        producer=prods[i % 1500]) for i in range(1600 if not QUICK else 400)]
    rng = random.Random(17)
    base = [V("f64", [], f64b(float(i % 50)), Bd("abs", eps=[abs(float(i % 50)) * 2.0 ** -53]), producer="55" * 16) for i in range(300)]
    digs = [S.digest(v) for v in base]
    ext = [rng.randbytes(32).hex() for _ in range(20)]
    for i, v in enumerate(base):
        ins = ([digs[i]], [digs[min(299, i + 1 + rng.randrange(20))]], [digs[i ^ 1]], [], [ext[rng.randrange(20)]] * 3,
               [rng.choice(digs[:i + 1]) for _ in range(60)], None, [digs[rng.randrange(max(1, i))], ext[0]])[i % 8]
        if ins is not None:
            v["prov"]["inputs"] = ins
    out["lineage_tricks"] = base
    rng = random.Random(18)
    st = []
    for i in range(200):
        p = {}
        k = i % 5
        if k == 0:
            p["seed"] = ""
        elif k == 1:
            p["seed"] = rng.randbytes(rng.randint(1, 40)).hex()
        elif k == 2:
            p["seed"] = "ff" * 3
        elif k == 3:
            p["seed"] = (0xfffffe + i).to_bytes(4, "big").hex()
        st.append(V("u8", [], bytes([i % 256]), Bd("exact", der="claimed"), op="rng.draw", producer="66" * 16, **p))
    out["seeds_trick"] = st + [V("u8", [], bytes([i]), Bd("exact", der="claimed"), op="rng.draw", producer="66" * 16,
                                 seed=((2 ** 16 - 3 + i) % 2 ** 16).to_bytes(2, "big").hex()) for i in range(10)]
    zc = lambda dims, eps: V("i64", dims, b"\x01" * (8 * xf.elem_count(dims)), Bd("abs", "element", "f64", eps, der="measured"), op="count", producer="77" * 16)  # noqa: E731
    out["zero_elem_column"] = [zc([0], []) for _ in range(5)] + [zc([2], [1.0, 2.0]), zc([2], [3.0, 4.0]), zc([3], [5.0, 6.0, 7.0])]
    return out


# ---- [ic] implicit-context corpora (cases())
def ic_corpora():
    rng = random.Random(20261130)
    out = {"one scalar": [V("f64", [], f64b(1.5), Bd("abs", eps=[2.0 ** -53]))]}
    out["empty tensors"] = [V("f64", [0], b"", Bd("abs", "tensor", "f64", [0.5])), V("f32", [3, 0], b"", Bd("rel", "element", "f32", [])),
                            V("i8", [0, 5], b"", Bd("abs", "block", "e8", [], block=[2, 2])), V("trit5", [0], b"", Bd("abs", "tensor", "e8", ["inf"])),
                            V("u16", [0], b"", Bd("dist.moments", "element", "f16", mu=[], sigma=[])),
                            V("f64", [0], b"", Bd("prob.abs", "tensor", "e8", [0.0], delta=0.5, scope="each"))] * 3
    out["rank0 block"] = [V("f64", [], f64b(x), Bd("abs", "block", "f64", [abs(x) * 2.0 ** -52], block=[])) for x in (3.0, -0.0, 1e300, 5e-324)] * 10
    nf = []
    specials = [math.nan, math.inf, -math.inf, struct.unpack("<d", struct.pack("<Q", 0x7FF8000000000123))[0],
                struct.unpack("<d", struct.pack("<Q", 0xFFF0000000000001))[0]]
    for i in range(80):
        xs = [rng.uniform(-8, 8) for _ in range(8)]
        xs[i % 8] = specials[i % len(specials)]
        d = f64b(*xs)
        eps = pow2_mags("f64", [8], "element", None, d, -20, "e8")
        if i % 7 == 0:
            eps[i % 8] = 1.0
        nf.append(V("f64", [8], d, Bd("abs", "element", "e8", eps)))
    nf.append(V("f64", [3], f64b(math.nan, 1.0, 2.0), Bd("abs", "tensor", "f64", [0.25])))
    nf.append(V("f64", [2, 2], f64b(math.inf, 1, 2, 3), Bd("abs", "block", "f64", [0.5, 0.25], block=[1, 2])))
    out["non-finite data"] = nf
    out["inf magnitudes"] = [V("f64", [3], f64b(1, 2, 3), Bd("abs", "element", m, ["inf"] * 3)) for m in ("f64", "f32", "f16", "e8")] * 5
    out["-0.0 data"] = [V("f64", [2], f64b(-0.0, 0.0), Bd("abs", "element", "f64", [2.0 ** -60] * 2)),
                        V("f32", [1], struct.pack("<f", -0.0), Bd("rel", "tensor", "f32", [0.0])),
                        V("f16", [1], struct.pack("<e", -0.0), Bd("abs", "element", "f16", [0.0])),
                        V("bf16", [1], struct.pack("<f", -0.0)[2:], Bd("abs", "element", "e8", [0.0]))] * 20
    blk = []
    for i in range(60 if not QUICK else 20):
        d = struct.pack("<35f", *[rng.uniform(-2, 2) for _ in range(35)])
        for bb in ([3, 2], [7, 5], [10, 10], [1, 1]):
            blk.append(V("f32", [7, 5], d, Bd("abs", "block", "f32", pow2_mags("f32", [7, 5], "block", bb, d, -23, "f32"), block=bb)))
    out["block granularity"] = blk
    dm = []
    for i in range(50):
        d = f64b(*[rng.uniform(-1, 1) for _ in range(6)])
        dm.append(V("f64", [6], d, Bd("dist.moments", "element", "f64", mu=pow2_mags("f64", [6], "element", None, d, -40, "f64"),
                                      sigma=[rep_mag(abs(x) * 2.0 ** -45 + 2.0 ** -60, "f64") for x in struct.unpack("<6d", d)])))
        dm.append(V("f64", [6], d, Bd("dist.moments", "element", "f64", mu=[1e-9] * 6, sigma=[rng.random() for _ in range(6)], family="any", corr="any")))
        dm.append(V("f64", [6], d, Bd("dist.moments", "block", "e8", mu=[2.0 ** -30] * 2, sigma=["inf", 0.0], block=[3])))
        dm.append(V("f64", [6], d, Bd("dist.moments", "tensor", "f16", mu=[rep_mag(0.1, "f16")], sigma=[0.0])))
    out["dist.moments"] = dm
    pr = []
    for i in range(60):
        x = rng.uniform(-3, 3)
        pr.append(V("f64", [], f64b(x), Bd("prob.abs", "tensor", "e8", [rep_mag(abs(x) * 1e-3, "e8")], delta=[0.0, 1.0, 5e-324, 0.01, rng.random()][i % 5],
                                          scope=["joint", "each"][i % 2], der="measured")))
        pr.append(V("f32", [4], struct.pack("<4f", *[x] * 4), Bd("prob.rel", "element", "f16", [rep_mag(0.001, "f16")] * 4, delta=0.05, scope="each")))
    out["prob kinds"] = pr
    af = []
    for i in range(40):
        q = [rng.randint(-128, 127) for _ in range(16)]
        v = V("i8", [4, 4], struct.pack("<16b", *q), Bd("abs", "element", "e8", [rep_mag(abs(x) * 2.0 ** -8, "e8") if x else 0.0 for x in q]))
        v["repr"]["affine"] = {"stype": "f64", "gran": "block", "block": [2, 2], "scales": [0.5, -0.0, 2.0 ** -7, 3.0]}
        u = V("u16", [3], struct.pack("<3H", 1, 65535, 0), Bd("exact"))
        u["repr"]["affine"] = {"stype": "f16", "gran": "tensor", "scales": [rep_mag(0.3, "f16")]}
        ts = [rng.choice([-1, 0, 1]) for _ in range(7)]
        t = V("trit5", [7], trit5(ts), Bd("abs", "element", "f64", [abs(x) * 0.125 for x in ts]))
        t["repr"]["affine"] = {"stype": "f32", "gran": "tensor", "scales": [0.75]}
        af += [v, u, t]
    out["affine"] = af
    tr = []
    for n in (1, 4, 5, 6, 11, 23):
        for k in range(8):
            ts = [rng.choice([-1, 0, 1]) for _ in range(n)]
            tr += [V("trit5", [n], trit5(ts), Bd("abs", "element", "e8", [2.0 ** -3 if t else 0.0 for t in ts])),
                   V("trit5", [n], trit5(ts), Bd("abs", "tensor", "f64", [0.5]))]
    out["trit5"] = tr
    longop = "x." + "k" * 100000
    out["long and odd ops"] = [V("f64", [], f64b(i), Bd("exact"), op=op) for i, op in enumerate([longop, "linalg.solvé\U0001F600", "", "a\x00b", longop] * 4)]
    out["many producers"] = [V("f64", [], f64b(i), Bd("abs", eps=[1e-9]), producer=f"{i:032x}", op=f"op.{i}") for i in range(1500 if QUICK else 3000)]
    vals = [V("f64", [], f64b(1000 + i), Bd("abs", eps=[1e-12])) for i in range(40)]
    digs = [S.digest(v) for v in vals]
    ext = [hashlib.sha256(b"ext%d" % i).hexdigest() for i in range(5)]
    for i, v in enumerate(vals):
        v["prov"]["inputs"] = ([ext[i % 5], ext[(i + 1) % 5]] if i % 5 == 0 else [digs[i + 3]] if i % 5 == 1 and i + 3 < 40 else
                               [digs[i], digs[i], digs[i - 1]] if i % 5 == 2 else [] if i % 5 == 3 else [digs[j] for j in range(i)] + ext)
    vals[10]["prov"]["inputs"], vals[11]["prov"]["inputs"] = [digs[11]], [digs[10]]
    out["lineage edge cases"] = vals + [V("f64", [], f64b(1007), Bd("abs", eps=[1e-12]), inputs=[digs[7]])] + \
        [V("f64", [], f64b(2000 + i), Bd("abs", eps=[1e-12]), inputs=[digs[i % 40], digs[(i + 1) % 40]]) for i in range(40)]
    out["backward sense"] = [V("f64", [4], f64b(1, 2, 3, 4), Bd(k, "tensor", m, [rep_mag(1e-9 * (i + 1), m), rep_mag(1e-12, m)], sense="backward",
                                                                norm=["max", "l1", "l2"][i % 3], **({"delta": 0.01, "scope": "joint"} if k == "prob.abs" else {})),
                               op="linalg.solve") for i in range(30) for k, m in (("abs", "f64"), ("prob.abs", "e8"))]
    out["evidence seed verified"] = [V("f64", [], f64b(i), Bd("abs", eps=[1e-9], der="measured", evidence=[f"M-run-{i:05d}", "é", ""][:1 + i % 3]),
                                       seed=["", "00", "ff" * 64][i % 3], verified={"verifier": "99" * 16, "verdict": ["pass", "fail"][i % 2]})
                                     for i in range(200)]
    ints = []
    for i in range(40):
        u = [2 ** 64 - 1, 2 ** 53 + 1, 0, rng.randrange(2 ** 64)]
        ints += [V("u64", [4], struct.pack("<4Q", *u), Bd("abs", "element", "f64", [float(x) * 2.0 ** -60 for x in u])),
                 V("i64", [4], struct.pack("<4q", -(2 ** 63), 2 ** 63 - 1, -1, 0), Bd("abs", "tensor", "e8", [rep_mag(2.0 ** 53, "e8")]))]
    out["big integers"] = ints
    out["rank 32"] = [V("f32", [1] * 32, struct.pack("<f", 0.5 * i), Bd("abs", "element", "f32", [0.5])) for i in range(10)]
    eb = []
    for i in range(100):
        k = rng.randint(-20, 20)
        d = f64b(2.0 ** k, 2.0 ** k * (1 + 2.0 ** -52), 1.5 * 2.0 ** k, 0.0)
        eb += [V("f64", [4], d, Bd("abs", "element", "e8", pow2_mags("f64", [4], "element", None, d, -10, "e8"))),
               V("f64", [4], d, Bd("rel", "element", "f16", [rep_mag(abs(x) * 2.0 ** -12 + 2.0 ** -20, "f16") for x in struct.unpack("<4d", d)]))]
    out["e8 and f16 boundaries"] = eb
    acc, cb = 0.0, []
    for i in range(500):
        x = rng.uniform(-1e3, 1e3)
        acc = acc * 0.9 + abs(x) * 2.0 ** -53 * rng.randint(1, 9)
        cb.append(V("f64", [], f64b(x), Bd("abs", eps=[acc])))
    out["composed bounds"] = cb
    U = W.rec
    out["D1 per-value children"] = [V("f64", [], f64b(7 + i), Bd("abs", eps=[2.0 ** -50], notes=["calibrated on rig 3"], unknown=[U(0x17D, b"\xc0\xff\xee")]),
                                      notes=["run 2026-11-30"]) for i in range(5)]
    out["D2 skipped EVIDENCE"] = [V("f64", [], f64b(i), Bd("abs", eps=[1e-6], der="measured", evidence=["ok", U(0x4D, b"\xff")])) for i in range(5)]
    mix = []
    for name in list(out):
        mix.extend(out[name][:15])
    rng.shuffle(mix)
    out["shuffled mix"] = mix
    return out


# ---- [sd] shared-descriptors corpora (section_a), scaled-rule shapes replaced by POW2 shapes
def sd_fuzz_stream(r, n):
    ets = ETYPES
    pows = [0.0, "inf"] + [2.0 ** k for k in range(-20, 11)]

    def config():
        et = r.choice(ets)
        dims = [r.choice([0, 1, 2, 3, 5]) for _ in range(r.choice([0, 0, 1, 1, 2, 3]))]
        rep = {"etype": et, "dims": dims}
        if et not in FLOAT_ET and r.random() < 0.4:
            if r.random() < 0.5 or not dims:
                rep["affine"] = {"stype": r.choice(["f64", "f32", "f16"]), "gran": "tensor", "scales": [r.choice([0.5, -0.0, 3.0])]}
            else:
                blk = [r.choice([1, 2, 3]) for _ in dims]
                rep["affine"] = {"stype": "f32", "gran": "block", "block": blk, "scales": [r.choice([0.25, -0.0, 2.0]) for _ in range(xf.granule_count("block", dims, blk))]}
        back = r.random() < 0.08
        kind = r.choice(["abs", "prob.abs"]) if back else r.choice(xf.KINDS)
        sh = {"kind": kind, "sense": "backward" if back else "forward", "derivation": r.choice(xf.DERIVS)}
        if kind not in ("exact", "unknown"):
            sh["norm"] = "max" if kind == "dist.moments" else r.choice(xf.NORMS)
            sh["gran"] = "tensor" if back else r.choice(["tensor", "element", "block"])
            if sh["gran"] == "block":
                sh["block"] = [r.choice([1, 2, 4]) for _ in dims]
            sh["mtype"] = r.choice(["f64", "f32", "f16", "e8"])
            if kind in ("prob.abs", "prob.rel"):
                sh["delta"], sh["scope"] = r.choice([0.0, 1.0, 0.5, 1e-9]), r.choice(xf.SCOPES)
            if kind == "dist.moments":
                sh["family"], sh["corr"] = r.choice(xf.FAMILIES), r.choice(xf.CORRS)
            if r.random() < 0.2:
                sh["evidence"] = ["e:" + str(r.randrange(3))]
        pv = {"origin": r.choice(xf.ORIGINS), "producer": r.choice(W.ENGINES), "op": "linalg.solve" if back else r.choice(["a", "b", "linalg.solve", ""])}
        if r.random() < 0.2:
            pv["verified"] = {"verifier": "dd" * 16, "verdict": r.choice(xf.VERDICTS)}
        return rep, sh, pv, r.choice(["const", "data", "random"]), r.random() < 0.3, r.random() < 0.4

    cfgs = [config() for _ in range(r.randint(1, 6))]
    out, digs = [], []
    for i in range(n):
        rep, sh, pv, mode, seeded, lineage = r.choice(cfgs)
        et, dims = rep["etype"], rep["dims"]
        ne = xf.elem_count(dims)
        if et == "trit5":
            data = trit5([r.choice([-1, 0, 1]) for _ in range(ne)])
        else:
            data = r.randbytes(ne * SIZE[et])
            if et in ("f64", "f32", "f16") and ne and r.random() < 0.5:
                data = struct.pack(f"<{ne}{ {'f64': 'd', 'f32': 'f', 'f16': 'e'}[et]}", *[r.uniform(-100, 100) for _ in range(ne)])
        b = {k: (list(x) if isinstance(x, list) else x) for k, x in sh.items()}
        if sh["kind"] not in ("exact", "unknown"):
            g = 2 if sh["sense"] == "backward" else xf.granule_count(sh["gran"], dims, sh.get("block"))

            def mags():
                if mode == "const":
                    return [pows[5]] * g
                if mode == "data" and et in FLOAT_ET and sh["sense"] == "forward":
                    return pow2_mags(et, dims, sh["gran"], sh.get("block"), data, -10, sh["mtype"])
                return [rep_mag(r.choice(pows), sh["mtype"]) for _ in range(g)]
            if sh["kind"] == "dist.moments":
                b["mu"], b["sigma"] = mags(), mags()
            else:
                b["eps"] = mags()
        p = dict(pv)
        if lineage:
            ins = [r.choice(digs) if digs and r.random() < 0.7 else r.choice(["ee" * 32, f"{i:064x}"]) for _ in range(r.randint(0, 3))]
            if ins:
                p["inputs"] = ins
        if seeded:
            p["seed"] = r.choice(["", "01", f"{i:08x}"])
        v = {"repr": {k: (dict(x) if isinstance(x, dict) else list(x) if isinstance(x, list) else x) for k, x in rep.items()}, "bound": b, "prov": p, "data": data}
        out.append(v)
        digs.append(S.digest(v))
    return out


def sd_corpora():
    rng = random.Random(1234)
    P = lambda prod=W.ENGINES[0], op="arith.add", origin="engine-output", **kw: dict({"origin": origin, "producer": prod, "op": op}, **kw)  # noqa: E731

    def val(et, dims, data, bound, prov):
        return {"repr": {"etype": et, "dims": list(dims)}, "bound": bound, "prov": prov, "data": bytes(data)}

    def rid(tag, i, n=32):
        return hashlib.sha256(f"{tag}:{i}".encode()).hexdigest()[:n]
    out = {"A01 zero values": [], "A02 one value": W.W1(1)}
    v = []
    for i in range(4):
        v += [val("f32", [0], b"", Bd("abs", "element", "e8", []), P()), val("f64", [3, 0], b"", Bd("abs", "tensor", "f64", [2.0 ** -30]), P(op="linalg.matmul")),
              val("i16", [0, 4], b"", Bd("abs", "block", "f16", [], block=[2, 2]), P(op="x.empty")), val("f32", [0], b"", Bd("abs", "tensor", "f32", [0.0]), P(op="x.zero"))]
    out["A03 empty tensors"] = v
    out["A04 rank 0, block []"] = [val("f64", [], f64b(x), Bd("abs", "block", "f64", [abs(x) * 2.0 ** -53], block=[]), P()) for x in [rng.uniform(-1, 1) for _ in range(50)]]
    v = []
    for i in range(30):
        xs = [struct.unpack("<f", struct.pack("<f", rng.uniform(-2, 2)))[0] for _ in range(16)]
        for j, s in enumerate([math.nan, math.inf, -math.inf, -0.0, 1e-45, -3e-39]):
            if (i + j) % 3 == 0:
                xs[(i * 7 + j * 3) % 16] = s
        d = struct.pack("<16f", *xs)
        eps = pow2_mags("f32", [16], "element", None, d, -24, "f32")
        eps = [("inf" if i % 2 == 0 else rep_mag(2.0 ** -10, "f32")) if e == "inf" else e for e in eps]
        v.append(val("f32", [16], d, Bd("abs", "element", "f32", eps), P(op="linalg.matvec")))
    out["A05 non-finite data, -0.0, subnormal"] = v
    v = []
    for i in range(40):
        v += [val("f64", [], f64b(i), Bd("abs", eps=["inf"]), P(op="x.unbounded")),
              val("f32", [8], struct.pack("<8f", *[float(j) for j in range(8)]), Bd("abs", "element", "e8", ["inf" if (i + j) % 5 == 0 else 2.0 ** -(j + 3) for j in range(8)]), P(op="x.mixed"))]
    out["A06 inf magnitudes"] = v
    v = []
    for i in range(20):
        d = struct.pack("<35f", *[rng.uniform(-4, 4) for _ in range(35)])
        eps = pow2_mags("f32", [7, 5], "block", [2, 3], d, -20, "f32")
        if i % 4 == 0:
            eps[3] = 1.0
        v.append(val("f32", [7, 5], d, Bd("abs", "block", "f32", eps, block=[2, 3]), P(op="x.tile")))
    out["A07 block granularity, ragged tiles"] = v
    v = []
    for i in range(20):
        d = struct.pack("<16f", *[rng.uniform(-1, 1) for _ in range(16)])
        v += [val("f32", [16], d, Bd("dist.moments", "element", "f32", mu=pow2_mags("f32", [16], "element", None, d, -20, "f32"), sigma=[2.0 ** -24] * 16,
                                     der="modelled"), P(op="x.analog")),
              val("f64", [], d[:8], Bd("dist.moments", "tensor", "e8", mu=[2.0 ** -(i % 7)], sigma=[2.0 ** -(i % 3)], family="any", corr="any", der="measured"), P(op="x.moments"))]
    out["A08 dist.moments mu/sigma"] = v
    v = []
    for i in range(30):
        x = rng.uniform(-1, 1)
        x32 = struct.unpack("<f", struct.pack("<f", x))[0]
        v += [val("f64", [], f64b(x), Bd("prob.rel", "tensor", "f32", [2.0 ** -20], delta=0.0, scope="each", der="measured"), P(op="x.p0")),
              val("f32", [4], struct.pack("<4f", *[x] * 4), Bd("prob.abs", "element", "e8", [rep_mag(abs(x32) * 1e-3, "e8")] * 4, delta=1.0, scope="joint"), P(op="x.p1")),
              val("f64", [], f64b(x), Bd("prob.abs", "tensor", "f64", [abs(x)], delta=1e-300, scope="each"), P(op="x.p2"))]
    out["A09 prob kinds, delta 0/1/tiny"] = v
    v = []
    for i in range(10):
        a = val("i8", [6], rng.randbytes(6), Bd("exact"), P(op="x.quant"))
        a["repr"]["affine"] = {"stype": "f32", "gran": "tensor", "scales": [-0.0]}
        b = val("trit5", [7], trit5([rng.choice([-1, 0, 1]) for _ in range(7)]), Bd("abs", mt="e8", eps=[0.25]), P(op="x.ternary"))
        b["repr"]["affine"] = {"stype": "f64", "gran": "block", "block": [5], "scales": [0.5, -0.0]}
        v += [a, b]
    out["A10 affine scales incl. -0.0"] = v
    out["A11 trit5 with padding"] = [val("trit5", [13], trit5([rng.choice([-1, 0, 1]) for _ in range(13)]), Bd("abs", "element", "e8", [0.0] * 13), P(op="x.t5")) for _ in range(10)]
    out["A12 20 kB non-ASCII op"] = [val("f64", [], f64b(i), Bd("exact"), P(op="x-" + "a" * 20000 + "∂\U0001F600")) for i in range(5)]
    out["A13 300 producers x 2"] = [val("f64", [], f64b(x), Bd("abs", eps=[abs(x) * 2.0 ** -53]), P(prod=rid("p", i % 300))) for i, x in enumerate(rng.uniform(-1, 1) for _ in range(600))]
    v, digs = [], []
    for i in range(400):
        x = rng.uniform(-1, 1)
        vv = val("f64", [], f64b(x), Bd("abs", eps=[abs(x) * 2.0 ** -52]), P(op="arith.mul", inputs=[rid("ext", i, 64)] + ([digs[rng.randrange(len(digs))]] if digs else [])))
        v.append(vv)
        digs.append(S.digest(vv))
    out["A14 unique external input first"] = v
    out["A14b same inputs, external last"] = [dict(x, prov=dict(x["prov"], inputs=x["prov"]["inputs"][::-1])) for x in v]
    datas = [f64b(float(k)) for k in (1, 2, 3, 1, 4, 2)]
    dg = [S.digest({"repr": {"etype": "f64", "dims": []}, "data": d}) for d in datas]
    ins = [[dg[1]], [dg[0]], [dg[2]], [dg[0], dg[0]], [dg[5], dg[3]], [dg[4], dg[1], "ff" * 32]]
    out["A15 cycles, self, forward, duplicate digests"] = [val("f64", [], d, Bd("exact"), P(op="x.cyc", inputs=list(i))) for d, i in zip(datas, ins)] * 3
    out["A16 backward sense"] = [val("f64", [4], f64b(*[rng.uniform(-1, 1) for _ in range(4)]), Bd("abs", eps=[2.0 ** -40, 2.0 ** -45] if i % 2 else [2.0 ** -(30 + i)] * 2, sense="backward"),
                                     P(op="linalg.solve", inputs=["aa" * 32, "bb" * 32])) for i in range(20)]
    v = []
    for i in range(20):
        d16 = struct.pack("<32e", *[rng.uniform(-60000, 60000) if j % 7 else rng.uniform(-1e-6, 1e-6) for j in range(32)])
        v.append(val("f16", [32], d16, Bd("abs", "element", "f16", pow2_mags("f16", [32], "element", None, d16, -11, "f16")), P(op="x.h")))
        bf = gen_data(rng, "bf16", 32, 0.05)
        v.append(val("bf16", [32], bf, Bd("abs", "element", "e8", pow2_mags("bf16", [32], "element", None, bf, -8, "e8")), P(op="x.bf")))
    out["A17 f16 / bf16, POW2 magnitudes"] = v
    kinds = ["abs", "rel", "exact", "unknown", "prob.abs"]
    out["A18 fully heterogeneous"] = [val("f64", [], f64b(i), Bd(kinds[i % 5], mt="e8", eps=[2.0 ** -(i % 60)], **({"delta": 0.5, "scope": "each"} if i % 5 == 4 else {})),
                                          P(prod=rid("p", i), op=f"op.{i}")) for i in range(200)]
    for label, model in (("sqrt", lambda x, r: W.up_pow2(math.sqrt(abs(x)) * 0.01 + 1e-4)), ("jitter", lambda x, r: W.up_pow2(abs(x) * 0.02 * (1 + 0.5 * r.random()) + 1e-4))):
        r2, v = random.Random(66), []
        for i in range(10 if QUICK else 40):
            xs = [r2.uniform(-1, 1) for _ in range(1000)]
            v.append(val("f32", [1000], struct.pack("<1000f", *xs), Bd("abs", "element", "e8", [model(x, r2) for x in xs], der="modelled"),
                         P(prod=W.ENGINES[2], op="linalg.matvec", seed=f"{i:016x}")))
        out[f"A19 W6 noise {label}"] = v
    out["A20 W1 with k*u*|x|"] = [val("f64", [], f64b(x), Bd("abs", eps=[abs(x) * 2.0 ** -53 * rng.randint(1, 8)]), P()) for x in (rng.uniform(-1e3, 1e3) for _ in range(2000))]
    out["A21 constant seed"] = [val("f64", [], f64b(i), Bd("exact"), P(seed="0123456789abcdef")) for i in range(2000)]
    out["A22 verified, evidence, empty seed"] = [val("f64", [], f64b(i), Bd("abs", mt="e8", eps=[0.5], der="measured", evidence=["log:M-1", "évidence 2"]),
                                                     P(verified={"verifier": "cc" * 16, "verdict": "fail" if i % 2 else "pass"}, seed="" if i % 3 == 0 else "ab")) for i in range(30)]
    out["A23 empty inputs list"] = [val("f64", [], f64b(i), Bd("exact"), P(origin="program-input", op="", prod="00" * 16, inputs=[])) for i in range(5)]
    v = []
    for i in range(30):
        x = [1.7e308, 5e-324, 2.2250738585072014e-308, -1e308][i % 4] * (1 + i * 1e-3)
        v.append(val("f64", [], f64b(x), Bd("abs", eps=["inf" if abs(x) * 4.0 == math.inf else abs(x) * 4.0]), P(op="x.edge")))
    out["A24 overflow / subnormal"] = v
    out["A26 exact / unknown"] = [val("f64", [], f64b(i), Bd(["exact", "unknown"][i % 2], der="claimed"), P()) for i in range(40)]
    v = []
    for i in range(20):
        xs = [rng.uniform(-1, 1) for _ in range(4)]
        v += [val("f64", [4], f64b(*xs), Bd("abs", "element", eps=[abs(x) * 2.0 ** -52 for x in xs], norm="l2"), P(op="x.l2")),
              val("f64", [4], f64b(*xs), Bd("abs", "tensor", eps=[sum(abs(x) for x in xs) * 2.0 ** -52], norm="l1"), P(op="x.l1"))]
    out["A27 l1 / l2 norms"] = v
    out["A28 two producers, two constants"] = [val("f64", [], f64b(i), Bd("rel", mt="f32", eps=[2.0 ** -20 if i % 2 else 2.0 ** -30], der="modelled"), P(prod=W.ENGINES[i % 2])) for i in range(2000)]
    v = []
    for i in range(50 if not QUICK else 10):
        xs = [rng.uniform(-1, 1) for _ in range(1000)]
        for _ in range(i % 4):
            xs[rng.randrange(1000)] = math.nan
        d = struct.pack("<1000f", *xs)
        v.append(val("f32", [1000], d, Bd("rel", "element", "f32", ["inf" if x != x else 2.0 ** -22 for x in struct.unpack("<1000f", d)]), P(prod=W.ENGINES[1], op="linalg.matvec")))
    out["A30 W5 with NaN elements"] = v
    for seed in range(8 if QUICK else 30):
        out[f"A99 fuzz {1000 + seed}"] = sd_fuzz_stream(random.Random(1000 + seed), 60 if QUICK else 150)
    return out


# =========================================================================== A ==
POLICIES = [{}, {"force": True, "max_members": 7}, {"force": True, "max_members": 2}, {"max_payload": 48}, {"force": True, "max_members": 1},
            {"force": True, "max_members": 7, "random": 17}, {"force": True, "random": 23}]


def check_lossless(tag, name, vals):
    try:
        valid = B.validate(vals)
    except Exception as e:  # noqa: BLE001
        valid = (False, repr(e))
    if not valid[0]:
        say("INFO", tag, f"{name}: not valid draft.2 ({valid[1][:80]}); skipped")
        return
    want = [xf.enc_value(S.to_xf_value(v), []) for v in vals]
    bad = []
    roots = {}
    for pol in (POLICIES if len(vals) <= 2000 or not QUICK else POLICIES[:2]):
        try:
            b = C.encode(vals, pol)
            dec = C.decode(b)
            ok, why = S.same(vals, dec)
            if not ok:
                bad.append(f"{pol}: {why}")
                continue
            if C.encode(dec, pol) != b:
                bad.append(f"{pol}: decode->encode is not the identity")
            exp = C.expand(b)
            if exp != want:
                bad.append(f"{pol}: expansion differs from the draft.2 inline records")
            mm = pol.get("max_members")
            if pol.get("force") and mm in roots and roots[mm] != [g["root"] for g in C.groups(b)]:
                bad.append(f"{pol}: the roots differ from the deterministic policy's")
            if pol.get("force") and pol.get("random") is None:
                roots[mm] = [g["root"] for g in C.groups(b)]
            xf.decode_stream(B.Inline.encode([]) + b"".join(exp))
        except Exception as e:  # noqa: BLE001
            bad.append(f"{pol}: crash {type(e).__name__}: {e}"[:200])
    if bad:
        LOSSY.append(f"{tag} {name}")
        say("FINDING", tag, f"{name}: {len(bad)} of {len(POLICIES)} policies fail: {bad[0][:220]}")
    else:
        b = C.encode(vals)
        say("PASS", tag, f"{name}: {len(vals)} values lossless, expansion = inline records, same roots, under {len(POLICIES)} policies "
                         f"(meta {meta(C.encode, vals):.2f} B/value vs inline {meta(B.Inline.encode, vals):.2f}; {len(C.groups(b))} groups)")


def section_A():
    print("\n== A. losslessness on the reviewers' corpora", flush=True)
    for tag, gen in (("cb", cb_corpora), ("sg", sg_corpora), ("ic", ic_corpora), ("sd", sd_corpora)):
        for name, vals in gen().items():
            check_lossless(tag, name, vals)
    for name, vals in W.PARTS["W10"]().items():
        check_lossless("W10", name, vals)


# =========================================================================== B ==
def sc(x, eps=None, mt="f64", op="arith.add", prod=P1, **prov):
    return V("f64", [], f64b(x), Bd("abs", "tensor", mt, [abs(x) * 2.0 ** -53] if eps is None else eps), op=op, producer=prod, **prov)


def mems(vals):
    return [C.member_of(v)[0] for v in vals]


def alt_group(vals, edit):
    """The canonical GROUP of vals with its children edited by edit(kids) -> kids; the root is kept, so the alternative
    denotes the same values and only CANON can tell it apart."""
    n, _, root, kids = split_group(C.canon(mems(vals))[0])
    return H3 + join_group(n, root, sorted(edit(list(kids)), key=lambda x: x[0]))


def section_B():
    print("\n== B. malleability: second encodings of the same expansion (accepted by design) and the retained rules", flush=True)
    channel = []

    def pair(tag, vals, edit, expect, note=""):
        """expect 'accept': a second encoding of the same expansion, valid under DESIGN.md sec 4 (LIMIT: a measured
        channel, by design). expect 'reject': a retained structural rule refuses it (PASS)."""
        a = H3 + C.canon(mems(vals))[0]
        try:
            b = alt_group(vals, edit)
        except Exception as e:  # noqa: BLE001
            say("INFO", tag, f"could not build the alternative: {e!r}")
            return
        ca, cb_ = code_of(a), code_of(b)
        same = cb_ == "accepted" and C.expand(b) == C.expand(a) and C.groups(b)[0]["root"] == C.groups(a)[0]["root"]
        if cb_ == "E_DIGEST":
            say("FINDING", tag, "test construction: the alternative does not denote the same values (E_DIGEST)")
        elif cb_ == "accepted" and not same:
            say("FINDING", tag, f"the alternative is accepted with a different expansion or root{note}")
        elif expect == "accept" and same:
            channel.append(tag)
            say("LIMIT", tag, f"accepted with the same expansion and root (a second encoding: expansion-canonical identity "
                f"allows it; the bytes differ, the values cannot){note}")
        elif expect == "reject" and ca == "accepted" and cb_ != "accepted":
            say("PASS", tag, f"the policy's encoding is accepted, the alternative is {cb_} (a retained rule){note}")
        else:
            say("FINDING", tag, f"expected {expect}: policy encoding {ca}, alternative {cb_}{note}")

    def kid_sub(t, new):
        return lambda ks: [(tt, new if tt == t else k) for tt, k in ks]

    def mags_body(vals):
        n, _, _, kids = split_group(C.canon(mems(vals))[0])
        return [body_of(k) for t, k in kids if t == C.MAGS]
    # [sg] B1 e8 column raw vs packed
    e8v = [V("f64", [2], f64b(1, 2), Bd("abs", "element", "e8", [1.0, 2.0])), V("f64", [2], f64b(3, 4), Bd("abs", "element", "e8", [1.0, 2.0]))]
    mb = mags_body(e8v)[0]
    pair("sg-B1 e8 PLAIN vs the policy's mode", e8v, kid_sub(C.MAGS, rec(C.MAGS, 1, mb[:2] + uv(0) + bytes([127, 128, 127, 128]))), "accept")
    # [sg] B2 / [cb] C-const-plain-m1: CONST vs PLAIN with one granule
    one = [sc(3.0, eps=[2.0 ** -10], mt="e8")]
    mb = mags_body(one)[0]
    pair("sg-B2/cb-C CONST vs PLAIN on one granule", one, kid_sub(C.MAGS, rec(C.MAGS, 1, mb[:2] + uv(1) + bytes([117]) + uv(0))), "accept")
    # [sg] B3 shared seed in the template vs SEEDS
    sv = [sc(1.0, seed="0a0b"), sc(2.0, seed="0a0b")]
    pv = xf.enc_prov({"t": "PROV", "origin": "engine-output", "producer": P1, "op": "arith.add", "seed": "0a0b"})
    pair("sg-B3 shared seed in the PROV template vs SEEDS", sv, lambda ks: [(t, pv if t == T["PROV"] else k) for t, k in ks if t != C.SEEDS], "reject")
    # [sg] B4 sibling reference to either of two identical-content members
    dv = [sc(7.0), sc(7.0), sc(1.0, inputs=[S.digest(sc(7.0))])]
    pair("sg-B4 sibling ref to the second identical member", dv, kid_sub(C.LINKS, rec(C.LINKS, 1, uv(0) + uv(1) + uv(2))), "accept")
    # [sg] B5 common INPUTS in the template vs DTAB
    dX = "ab" * 32
    iv = [sc(1.0, inputs=[dX]), sc(2.0, inputs=[dX])]
    pin = xf.enc_prov({"t": "PROV", "origin": "engine-output", "producer": P1, "op": "arith.add", "inputs": {"digests": [dX]}})
    pair("sg-B5 INPUTS digest in the template vs DTAB", iv, lambda ks: [(t, pin if t == T["PROV"] else k) for t, k in ks if t not in (C.DTAB, C.LINKS)], "reject")
    # [sg] B6 plain VALUE vs singleton GROUP: F1, partition
    a, b = C.encode([sc(1.0)]), C.encode([sc(1.0)], {"force": True})
    ok = a != b and S.same(C.decode(a), C.decode(b))[0]
    say("PASS" if ok else "FINDING", "sg-B6", f"inline VALUE ({len(a)} B, draft.2 label) vs singleton GROUP ({len(b)} B): both accepted; "
        "encoder freedom F1 (partition), as in synthesis")
    # [sg] B7 / [cb] C-derived-slack / [sg] B10: POW2 with a different c, every granule an exception, or another mode
    w1 = [sc(x) for x in (1.5, 2.5, 3.5, 4.5)]
    mb = mags_body(w1)[0]
    raw = lambda x: struct.pack("<d", abs(x) * 2.0 ** -53)  # noqa: E731
    for dc in (1, -1, 7):
        body = mb[:2] + uv(4) + uv(C.zz(-53 + dc)) + uv(4) + b"".join(uv(0) + raw(x) for x in (1.5, 2.5, 3.5, 4.5))
        pair(f"cb-C/sg-B10 POW2 c* {dc:+d} with every granule as an exception", w1, kid_sub(C.MAGS, rec(C.MAGS, 1, body)), "accept")
    pair("sg-B7 PLAIN where POW2 applies", w1, kid_sub(C.MAGS, rec(C.MAGS, 1, mb[:2] + uv(0) + b"".join(raw(x) for x in (1.5, 2.5, 3.5, 4.5)))), "accept")
    # [sd] B1 a redundant exception (equal to what the rule gives): a retained rule (no dead content)
    body = mb[:2] + uv(4) + uv(C.zz(-53)) + uv(1) + uv(2) + raw(3.5)
    pair("sd-B1 redundant exception (value = rule)", w1, kid_sub(C.MAGS, rec(C.MAGS, 1, body)), "reject")
    # [sg] B8 SEEDS form 0 vs the counter form: both valid; the seeds are inside the leaves, so they cannot differ
    cv = [sc(1.0, seed="05"), sc(2.0, seed="06")]
    pair("sg-B8 SEEDS form 0 where the counter form applies", cv, kid_sub(C.SEEDS, rec(C.SEEDS, 1, uv(0) + uv(2) + b"\x05" + uv(2) + b"\x06")),
         "accept", " (synthesis: E_NONCANONICAL; its first draft skipped it silently)")
    # [sg] B9 nesting: impossible
    say("PASS" if code_of(H3 + rec(C.GROUP, 1, body_of(C.canon(mems([sc(1.0)]))[0]) + b"")) == "accepted" and
        code_of(alt_group([sc(1.0)], lambda ks: ks + [(C.GROUP, C.canon(mems([sc(2.0)]))[0])])) == "E_UNEXPECTED" else "FINDING",
        "sg-B9", "a template placed in a nested group: no nesting exists (GROUP inside GROUP is E_UNEXPECTED)")
    # [sg] B11 CONST vs a packed column of width 0
    pair("sg-B11 E8PACK of width 0", e8v[:1] + [V("f64", [2], f64b(3, 4), Bd("abs", "element", "e8", [1.0, 1.0]))],
         lambda ks: [(t, rec(C.MAGS, 1, body_of(k)[:2] + uv(3) + bytes([127]) + uv(0)) if t == C.MAGS else k) for t, k in ks], "reject")
    # template order and unused templates: retained rules (decided from the decoded selectors, independent of any mode)
    tv = [sc(1.0), sc(2.0, op="arith.mul")]

    def swap_prov(ks):
        ps = [i for i, (t, _) in enumerate(ks) if t == T["PROV"]]
        ks[ps[0]], ks[ps[1]] = ks[ps[1]], ks[ps[0]]
        return [(t, rec(C.SEL, 1, uv(2) + uv(0) + bytes([0b01])) if t == C.SEL else k) for t, k in ks]
    pair("order: templates not in first-use order", tv, swap_prov, "reject")

    def add_unused(ks):
        ks = [(t, rec(C.SEL, 1, uv(2) + uv(0) + C.pack_bits([0, 1], 2)) if t == C.SEL else k) for t, k in ks]
        return ks + [(T["PROV"], xf.enc_prov({"t": "PROV", "origin": "conversion", "producer": P1, "op": "zz"}))]
    pair("order: an unused template (selectors re-packed for 3 templates)", tv, add_unused, "reject")
    # [sd] B2 count the accepted byte strings for one value
    one_v = [sc(1.0)]
    variants = {C.encode(one_v), C.encode(one_v, {"force": True})} | {C.encode(one_v, {"force": True, "random": r}) for r in range(40)}
    say("LIMIT", "sd-B2", f"one value, one stream label: {len(variants)} distinct accepted encodings found by the policies alone (inline, "
        "and singleton groups that differ in mode and parameters); synthesis had exactly 2")
    # [cb] mutation scan of small mixed streams: no single-bit change of a GROUP body is accepted with different values
    rng = random.Random(31)
    for name, vals in (("cb rnd_values(14)", cb_rnd_values(rng, 14, het=True, producers=2)), ("W9(25)", W.W9(25)),
                       ("sd fuzz(20)", sd_fuzz_stream(random.Random(5), 20))):
        b = C.encode(vals, {"force": True, "max_members": 5})
        rej = same = diff = 0
        body_ranges = []
        pos = len(H3)
        while pos < len(b):
            t, v, bs, be, st = xf.read_header(b, pos, len(b))
            if t == C.GROUP:
                body_ranges.append((bs, be))
            pos = be
        for lo, hi in body_ranges:
            for off in range(lo, hi):
                for bit in (0x01, 0x80):
                    x = bytearray(b)
                    x[off] ^= bit
                    try:
                        d = C.decode(bytes(x))
                        if S.same(vals, d)[0]:
                            same += 1
                        else:
                            diff += 1
                    except xf.XFError:
                        rej += 1
        say("PASS" if diff == 0 else "FINDING", "cb-C mutation scan",
            f"{name}: {rej + same + diff} single-bit flips of GROUP bodies: {rej} rejected, {diff} accepted-different, "
            f"{same} accepted-same (a second encoding of the same expansion)")
    # POW2 free bits (covert channel): how many c values give an accepted group for a POW2 column?
    vals = [V("f32", [64], d, Bd("abs", "element", "e8", pow2_mags("f32", [64], "element", None, d, -20, "e8")))
            for d in [struct.pack("<64f", *[rng.uniform(-1, 1) for _ in range(64)]) for _ in range(4)]]
    ms_ = mems(vals)
    n, _, root, kids = split_group(C.canon(ms_)[0])
    mi = [i for i, (t, _) in enumerate(kids) if t == C.MAGS][0]
    mb = body_of(kids[mi][1])
    mode = mb[2]
    accepted = []
    G = 256
    Ms = []
    for m in ms_:
        Ms.extend(C.granule_maxima(m.rt, m.bt, m.data))
    col = list(b"".join(m.mags[0] for m in ms_))
    for c in range(-60, 21):
        exc = [(i, u) for i, (M, u) in enumerate(zip(Ms, col)) if C.ru_scaled(M, c, 4) != u]
        body = mb[:2] + uv(4) + uv(C.zz(c)) + C._enc_exc(exc, 1, 4)
        ks = list(kids)
        ks[mi] = (C.MAGS, rec(C.MAGS, 1, body))
        if code_of(H3 + join_group(n, root, ks)) == "accepted":
            accepted.append(c)
    say("LIMIT" if mode == C.POW2M and len(accepted) > 1 else "FINDING", "POW2 free bits",
        f"e8 POW2 column (G={G}): of 81 exponent offsets c, each with its exceptions recomputed so the values are the same, "
        f"{len(accepted)} are accepted (log2 = {math.log2(max(1, len(accepted))):.1f} bits per column, and up to log2(8193) = 13.0 "
        "over the whole range |c| <= 4096). synthesis accepted exactly 1 (c*); xa makes c an encoder choice")
    say("LIMIT", "B summary", f"{len(channel)} of the reviewers' 'second encoding' pairs are accepted with the same expansion and root "
        f"({', '.join(channel)}); the retained structural rules reject the others. The compact bytes are malleable; value identity, "
        "the group root and every signature over it are not affected (DESIGN.md sec 4.4, sec 8)")


# =========================================================================== C ==
def section_C():
    print("\n== C. context confusion, integrity and the threat model", flush=True)
    # [sg] C1 swap two members' PAYLOAD slices (a faulty relay; sibling lineage would silently retarget)
    s_vals = [sc(1.0), sc(2.0, inputs=[S.digest(sc(1.0))])]
    g = C.canon(mems(s_vals))[0]
    n, _, root, kids = split_group(g)
    pl = [i for i, (t, _) in enumerate(kids) if t == C.PAYLOAD][0]
    pb = body_of(kids[pl][1])
    ks = list(kids)
    ks[pl] = (C.PAYLOAD, rec(C.PAYLOAD, 1, pb[:1] + pb[9:] + pb[1:9]))      # xa: pb[0] is the PAYLOAD mode (0)
    acc = code_of(H3 + join_group(n, root, ks))
    say("PASS" if acc == "E_DIGEST" else "FINDING", "sg-C1 accidental",
        f"PAYLOAD slices of two members swapped by a faulty relay: {acc} (the root binds order and content; the sibling "
        "reference cannot silently retarget)")
    # the same change made deliberately: decode, swap, re-encode. The unkeyed root is recomputed and the group is accepted.
    d = C.decode(H3 + g)
    d[0]["data"], d[1]["data"] = d[1]["data"], d[0]["data"]
    d[1]["prov"]["inputs"] = [S.digest(d[0])]
    forged = C.encode(d, {"force": True})
    got = C.decode(forged)
    say("LIMIT" if got[1]["prov"]["inputs"] != s_vals[1]["prov"]["inputs"] else "FINDING", "sg-C1 malicious",
        "the same swap made by an intermediary that re-encodes: accepted, with value 1's lineage now naming the other value. "
        "The unkeyed group digest gives NO protection against an intermediary that can rewrite the group (DESIGN.md sec 5)")
    # what an authenticated root adds (toy MAC; a stand-in for a D-formal-33 profile, NOT a profile)
    key = hashlib.sha256(b"toy key, known to writer and reader, not to the intermediary").digest()

    def tag(stream):
        return [hmac.new(key, b"toy-profile/eca.xf/GROUP root\x00" + uv(1) + bytes.fromhex(gr["root"]), "sha256").digest()
                for gr in C.groups(stream)]
    # review 1 R3: with a GREASE child in the GROUP (SPEC sec 2: a sender SHOULD send one occasionally)
    gz = H3 + join_group(n, root, sorted(kids + [(0x7D, rec(0x7D, 1, b"grease"))], key=lambda x: x[0]))
    t0 = tag(gz)
    relayed = gz                                              # pass-through relay (Rule 5.2)
    reenc = C.encode(C.decode(gz), {"force": True})           # relay that decodes and re-encodes canonically, dropping GREASE
    keep = C.encode_group(C.decode(gz), C.groups(gz)[0]["retained"])   # relay that re-encodes and carries it
    v240 = (lambda: (setattr(C, "POW2", "off"), C.encode(C.decode(gz), {"force": True}), setattr(C, "POW2", "all"))[1])()
    rnd = [C.encode(C.decode(gz), {"force": True, "random": r}) for r in range(6)]
    ok = tag(relayed) == t0 and tag(reenc) == t0 and tag(keep) == t0 and keep == gz and tag(v240) == t0 and tag(forged) != t0
    ok = ok and all(tag(x) == t0 for x in rnd) and len(set(rnd) | {reenc}) > 1
    say("PASS" if ok else "FINDING", "auth target", "a MAC over (alg, root) under a key the intermediary lacks, on a group with a GREASE "
        "child: unchanged through a pass-through relay, a re-encoding relay that drops the GREASE child, one that carries it "
        f"(encode_group, byte-identical), one that re-encodes without POW2, and {len(rnd)} relays that re-encode under random valid "
        f"policies ({len(set(rnd) | {reenc})} distinct byte strings); the forged group's root fails it. The root covers the expansion only")
    # an extracted value can be shown to be in an authenticated root: RFC 6962 audit path
    vals = W.W4(37)
    for j in (5, 23, 30):
        vals[j] = dict(vals[j], prov=dict(vals[j]["prov"], seed=f"{j:02x}aa"))
    ms_ = mems(vals)
    leaves = [C.sha(b"\x00", xf.enc_value(S.to_xf_value(v), [])) for v in vals]     # the inline records, seeds included

    def path(i, hs):
        if len(hs) == 1:
            return []
        k = 1 << ((len(hs) - 1).bit_length() - 1)
        return path(i, hs[:k]) + [("R", C.mth(hs[k:]))] if i < k else path(i - k, hs[k:]) + [("L", C.mth(hs[:k]))]

    def verify(i, leaf, pth, n):
        h = leaf
        for side, s in pth:
            h = C.sha(b"\x01", s, h) if side == "L" else C.sha(b"\x01", h, s)
        return h
    i = 23
    pth = path(i, leaves)
    root37 = C.groups(H3 + C.canon(ms_)[0])[0]["root"]
    got = C.sha(C.DOMAIN, uv(len(leaves)), verify(i, leaves[i], pth, len(leaves))).hex()
    say("PASS" if got == root37 and len(pth) == 6 else "FINDING", "inclusion proof",
        f"value {i} (with its seed) of a 37-member group checks against the ROOT with its inline record, an audit path of "
        f"{len(pth)} hashes (ceil(log2 37) = 6) and n: root = H(DOMAIN, n, MTH). One signature over a group root can cover "
        "values extracted from it, seeds included")
    # [cb] E-intra-batch-rebinding: one bit of value 5's DATA
    w2 = W.W2(300)
    b = C.encode(w2)
    x = bytearray(b)
    x[len(b) - 300 * 8 + 5 * 8] ^= 1
    say("PASS" if code_of(bytes(x)) == "E_DIGEST" else "FINDING", "cb-E rebinding",
        f"W2(300), one bit flipped in value 5's DATA: {code_of(bytes(x))} (columnar-batches silently rebound 10 citers)")
    # [cb] E-loss-propagation / [sd] C3, C4: drop, duplicate, insert whole records: nothing else changes meaning
    sm = C.encode(w2, {"max_members": 100, "force": True})
    rs = records(sm)
    exp = C.expand(sm)
    dropped = C.expand(b"".join(r for _, r in rs[:2] + rs[3:]))
    dup = C.expand(b"".join(r for _, r in rs[:3] + rs[2:3] + rs[3:]))
    ins = C.expand(b"".join(r for _, r in rs[:2]) + B.Inline.encode(W.W1(1))[len(xf.enc_message(B.HELLO, [])):] + b"".join(r for _, r in rs[2:]))
    ok = dropped == exp[:100] + exp[200:] and dup == exp[:200] + exp[100:200] + exp[200:] and ins[:100] == exp[:100] and ins[101:] == exp[100:]
    say("PASS" if ok else "FINDING", "cb-E/sd-C3/C4", "dropping a GROUP, duplicating one (at-least-once delivery) or a draft.2 relay inserting a "
        "VALUE between groups changes no other value's meaning: no reference leaves a group. A dropped or duplicated group is "
        "itself not detected; that is stream completeness and replay (SG-4, SG-5, SG-10), the D-formal-33 profiles' job")
    # [sd] C1 concatenation of two files (second HELLO dropped)
    a_vals, b_vals = W.W1(50), W.W4(50)
    cat = C.encode(a_vals) + C.encode(b_vals)[len(H3):]
    say("PASS" if S.same(a_vals + b_vals, C.decode(cat))[0] else "FINDING", "sd-C1", "cat a.xf b.xf (minus the second HELLO) decodes exactly: groups are context-free")
    # [ic] C4 DEFS between records cannot change a group
    defs = xf.enc_message({"t": "DEFS", "defs": [{"t": "REPR", "etype": "i64", "dims": []}, {"t": "PROV", "origin": "conversion", "producer": "00" * 16, "op": "x"}]}, [])
    g1 = C.encode(W.W1(20), {"force": True})
    say("PASS" if C.expand(H3 + defs + g1[len(H3):]) == C.expand(g1) else "FINDING", "ic-C4", "a DEFS before a group changes nothing: no stream state")
    # review 1 R6: header damage. Every single-bit flip of the GROUP record header (type, version, length) of W1 and of the
    # first inline VALUE header of a draft.3 stream; draft.3 reserves the safe-to-ignore twins 0x59/0x5B/0x0D/0x0F
    w1h = W.W1(10000)
    bh = C.encode(w1h)
    _, _, gbs, gbe, gst = xf.read_header(bh, len(H3), len(bh))
    outcomes, silent = {}, 0
    for off in range(gst, gbs):
        for bit in range(8):
            x = bytearray(bh)
            x[off] ^= 1 << bit
            try:
                got = len(C.decode(bytes(x)))
                key = f"accepted with {got} values"
                silent += got != len(w1h)
            except xf.XFError as e:
                key = e.code
            outcomes[key] = outcomes.get(key, 0) + 1
    mixed = C.encode(W.W1(20), {"force": True}) + xf.enc_value(S.to_xf_value(w1h[0]), [])
    vst = len(mixed) - len(xf.enc_value(S.to_xf_value(w1h[0]), []))
    _, _, vbs, _, _ = xf.read_header(mixed, vst, len(mixed))
    vsilent = 0
    for off in range(vst, vbs):
        for bit in range(8):
            x = bytearray(mixed)
            x[off] ^= 1 << bit
            try:
                vsilent += len(C.decode(bytes(x))) != 21
            except xf.XFError:
                pass
    say("PASS" if silent == 0 and vsilent == 0 else "FINDING", "R6 header flips",
        f"every single-bit flip of W1's GROUP header ({8 * (gbs - gst)} bits; 10,000 values): {outcomes}; silent losses {silent}. "
        f"Every single-bit flip of an inline VALUE header in a draft.3 stream ({8 * (vbs - vst)} bits): silent losses {vsilent}. "
        "Before the fix, bit 0 of the GROUP type (0x58 -> 0x59) dropped all 10,000 values with no error (review 1 R6: 1.56e-2 values "
        "lost per random bit flip, 8.4x draft.2 inline). The reservation makes header damage loud in draft.3 streams only; in a "
        "draft.2 stream 0x0D is skipped as every draft.2 reader skips it. A dropped whole record or a cut at a record boundary is "
        "still silent (S-O4)")
    # [sg] C3 / [ic] C1 truncation
    w1 = W.W1(10000)
    b = C.encode(w1)
    say("LIMIT", "sg-C3", f"cutting the last byte of W1: {code_of(b[:-1])}: the cut group is lost whole ({len(C.groups(b))} group of "
        f"{C.groups(b)[0]['n']} values, {C.groups(b)[0]['length']} B; the default policy caps a group at 2^16 members and 1 MiB of data)")
    small = C.encode(w1, {"max_members": 256})
    rs = records(small)
    cut = b"".join(r for _, r in rs[:10])
    d = C.decode(cut)
    say("LIMIT", "ic-C1", f"a stream cut at a group boundary decodes as a shorter valid stream ({len(d)} of 10000 values, no error), as "
        "in draft.2: completeness needs an authenticated end with a count (SG-5, SG-10(c)), which the group digest does not give")
    # [sg] C5 corruption blast radius
    tv = [V("trit5", [3], trit5([1, 0, -1]), Bd("exact"), producer=P1, op="t") for _ in range(5000)]
    for pol in ({}, {"max_members": 256}):
        gb = bytearray(C.encode(tv, pol))
        gb[-1] = 243
        lost = 5000 - sum(len(C.decode(H3 + r)) for t, r in records(bytes(gb), len(H3)) if code_of(H3 + r) == "accepted")
        say("LIMIT", "sg-C5", f"one corrupt trit5 byte in member 4999, policy {pol or 'default'}: {lost} values refused (the group is the "
            "validation and refusal unit; groups are independent, so a salvaging reader keeps the others)")
    # [cb] G-expansion-invalid: PROV template with a SEED record of version 2 plus a SEEDS column
    v = sc(1.0)
    ms_ = mems([v, sc(2.0)])
    n, _, _, kids = split_group(C.canon(ms_)[0])
    pv_body = uv(1) + bytes.fromhex(P1) + xf.enc_str("arith.add") + rec(T["SEED"], 2, b"\x01")
    ks = [(t, rec(T["PROV"], 1, pv_body) if t == T["PROV"] else k) for t, k in kids] + [(C.SEEDS, rec(C.SEEDS, 1, uv(0) + uv(2) + b"\xaa" + uv(2) + b"\xbb"))]
    ks.sort(key=lambda x: x[0])
    tmpl = [C.Mem(m.rt, m.bt, C.parse_template(T["PROV"], rec(T["PROV"], 1, pv_body)), m.xt, m.data, m.mags, m.inputs, None) for m in ms_]
    s = H3 + join_group(n, C.group_root(tmpl, [k for t, k in ks if t & 1]), ks)
    try:
        d = C.decode(s)
        xf.decode_stream(B.Inline.encode([]) + b"".join(C.expand(s)))
        res = "accepted; SEEDS skipped" if all("seed" not in x["prov"] for x in d) else "accepted, seed applied"
    except xf.XFError as e:
        res = e.code
    say("PASS" if res == "E_DUPLICATE" else "FINDING", "cb-G1", f"PROV template with a SEED v2 record plus a SEEDS column: {res}: a "
        "group error, never a silent skip (SEEDS v1 is known to every GROUP v1 reader; DESIGN.md sec 2.6) "
        "(columnar-batches accepted it and expanded to two SEED records)")
    # group-level unknown copy-safe child and a pass-through relay (Rule 5.2)
    ms_ = mems([sc(1.0), sc(2.0)])
    n, _, _, kids = split_group(C.canon(ms_)[0])
    ks = sorted(kids + [(0x103, rec(0x103, 1, b"future column"))], key=lambda x: x[0])
    s = H3 + join_group(n, C.group_root(ms_, [k for t, k in ks if t & 1]), ks)
    gs = C.groups(s)
    ok = (gs and gs[0]["retained"] == [rec(0x103, 1, b"future column").hex()] and C.encode(C.decode(s), {"force": True}) != s
          and C.encode_group(C.decode(s), gs[0]["retained"]) == s and len(C.decode(s)) == 2
          and gs[0]["root"] == C.groups(C.encode(C.decode(s), {"force": True}))[0]["root"])
    say("PASS" if ok else "FINDING", "Rule 5.2/5.3",
        "an unknown safe-to-ignore GROUP child is retained outside the root and reported by groups(); a pass-through relay, or "
        "encode_group() with the retained children, keeps the GROUP byte for byte; expanding the group to inline values drops it "
        "(it belongs to the group, not to any member) and keeps the root")

    # review 1 R4 'group-column durability': a per-member safe-to-ignore extension that must survive relays lives in VEXT
    # (value-level children): a relay that changes one member keeps every other member's, exactly as inline (Rule 5.3)
    xv = [dict(sc(1.0 + i), unknown=[{"t": 0x101, "v": 1, "body": uv(i).hex()}]) for i in range(4)]
    d = C.decode(C.encode(xv, {"force": True}))
    d[0] = {k: x for k, x in d[0].items() if k != "unknown"}          # the relay re-bounds member 0 and drops its child
    d[0]["bound"] = dict(d[0]["bound"], derivation="measured")
    after = C.decode(C.encode(d, {"force": True}))
    kept = [v.get("unknown") == xv[i]["unknown"] for i, v in enumerate(after)]
    say("PASS" if kept == [False, True, True, True] else "FINDING", "R4 VEXT durability",
        f"a per-member not-copy-safe extension (0x101) carried in VEXT, member 0 changed by a relay: kept per member {kept}, "
        "as for inline values. A GROUP-level column would lose all 4 (review 1 R4, a stated cost: DESIGN.md sec 9, sec 11)")

# =========================================================================== D ==
def section_D():
    print("\n== D. reader differentials, error precedence, error codes", flush=True)
    # FMA, DAZ and float narrowing against the integer-only rule: what a NON-conforming float reader would get wrong
    rng = random.Random(11)
    cols = []
    for name, vals in list(cb_corpora().items()) + list(sd_corpora().items()):
        b = C.encode(vals, {"force": True})
        for x in members_of(b):        # xa: walk() yields RichValues parsed from X_j, so read the members directly
            if x.bt.arrays and x.rt.etype in FLOAT_ET and x.bt.sense == "forward":
                cols.append(x)
    n_el = 0
    cls = {"same width or widening, normal result": [0, 0], "narrowing to f32/f16": [0, 0], "binary64 or target underflow": [0, 0]}
    daz = [0, 0]
    for m in cols[:3000]:
        Ms = C.granule_maxima(m.rt, m.bt, m.data)
        fmt = C.E_FMT[m.rt.etype]
        pm = {1: 52, 2: 23, 3: 10, 4: 99}[m.bt.mt]             # e8 by frexp is exact on an exact binary64 product
        for M in Ms:
            if M is None or M[0] == 0:
                continue
            n_el += 1
            sub = (M[0] >> fmt[2]) == 0
            for c in (-53, -24, -11, -3, 4):
                exact = C.ru_scaled(M, c, m.bt.mt)
                x = math.ldexp(float(M[0]), M[1])
                try:
                    y = math.ldexp(x, c)                        # float reader: |x| * 2^c in binary64
                except OverflowError:
                    y = math.inf
                if m.bt.mt == 4:
                    rn = 0 if y == 0 else 255 if y == math.inf else min(255, max(1, (math.frexp(y)[1] - (1 if math.frexp(y)[0] == 0.5 else 0)) + 127))
                elif m.bt.mt == 1:
                    rn = struct.unpack("<Q", struct.pack("<d", y))[0] if y != math.inf else C.mag_inf(1)
                else:
                    try:
                        rn = int.from_bytes(struct.pack("<f" if m.bt.mt == 2 else "<e", y), "little")   # RN narrowing
                    except OverflowError:
                        rn = C.mag_inf(m.bt.mt)
                tmin = {1: 2.0 ** -1022, 2: 2.0 ** -126, 3: 2.0 ** -14, 4: 2.0 ** -126}[m.bt.mt]
                under = y < 2.0 ** -1022 or y < tmin
                k = "binary64 or target underflow" if under else ("narrowing to f32/f16" if fmt[2] > pm else "same width or widening, normal result")
                cls[k][0] += 1
                cls[k][1] += rn != exact
                if sub:
                    daz[0] += 1
                    daz[1] += C.ru_scaled((0, 0), c, m.bt.mt) != exact
    say("PASS", "D FMA", f"structural, not measured: the integer rule (codec.ru_scaled) has no floating-point multiply-add, so FMA contraction "
        f"has nothing to contract; {n_el * 5} granule evaluations below use it. The float rules the panel rejected differed on up to 30% of inputs")
    ok = cls["same width or widening, normal result"][1] == 0
    say("PASS" if ok else "FINDING", "D float reader", "a NON-conforming reader that evaluates the rule as binary64 |x|*2^c then RN into the "
        "mtype: differences / evaluations by class: " + "; ".join(f"{k} {v[1]}/{v[0]}" for k, v in cls.items())
        + ". Exact where the magnitude format is at least as wide as the element format and nothing underflows (the common W1/W2 case)")
    say("LIMIT", "D narrowing/DAZ", f"where it narrows or underflows the float path is wrong often, not only at edges; a DAZ reader is wrong on "
        f"{daz[1]} of {daz[0]} evaluations with subnormal elements. The spec therefore defines the rule on bit patterns and forbids the float "
        "path (DESIGN.md sec 2.4); vectors must cover narrowing, subnormal elements and underflowing results")
    # The same non-conforming float reader, end to end: the group root covers the expansion, so a reader whose POW2 evaluation
    # differs from the writer's computes a different root and refuses the group (E_DIGEST) instead of believing a different bound.
    # This is the root's accidental-fault function (an implementation divergence); it is not a defence against a malicious writer.
    def float_ru(M, c, mt):
        if M is None:
            return C.mag_inf(mt)
        y = math.ldexp(float(M[0]), M[1])
        try:
            y = math.ldexp(y, c)
        except OverflowError:
            y = math.inf
        if mt == 1:
            return struct.unpack("<Q", struct.pack("<d", y))[0] if y != math.inf else C.mag_inf(1)
        if mt == 4:
            if y == 0:
                return 0
            if y == math.inf:
                return 255
            fm, fe = math.frexp(y)
            return min(255, max(1, fe - (1 if fm == 0.5 else 0) + 127))
        try:
            return int.from_bytes(struct.pack("<f" if mt == 2 else "<e", y), "little")
        except OverflowError:
            return C.mag_inf(mt)
    rng = random.Random(5)
    out = {}
    def daz_split(u, fmt):                      # a DAZ reader: subnormal elements read as zero
        return (0, 0) if (u >> fmt[2]) & ((1 << fmt[0]) - 1) == 0 else real_split(u, fmt)
    real_ru, real_split = C.ru_scaled, C.split_abs
    for name, et, mt, k, how in (("f64 elements, f32 magnitudes (narrowing), float reader", "f64", "f32", -24, "float"),
                                 ("f64 elements, f16 magnitudes (narrowing), float reader", "f64", "f16", -11, "float"),
                                 ("f32 subnormal elements, e8 magnitudes, DAZ reader", "f32", "e8", 100, "daz"),
                                 ("f64 elements, f64 magnitudes (same width), float reader", "f64", "f64", -53, "float")):
        vs = []
        for i in range(40):
            xs = [rng.uniform(-4, 4) * (2.0 ** -140 if how == "daz" else 1.0) for _ in range(16)]
            data = struct.pack(f"<16{'d' if et == 'f64' else 'f'}", *xs)
            vs.append(V(et, [16], data, Bd("abs", "element", mt, pow2_mags(et, [16], "element", None, data, k, mt)), producer=P1, op="p"))
        b = C.encode(vs, {"force": True})
        modes = [x["mode"] for x in mags_modes(b)]
        if how == "float":
            C.ru_scaled = float_ru
        else:
            C.split_abs = daz_split
        try:
            got = code_of(b)
        finally:
            C.ru_scaled, C.split_abs = real_ru, real_split
        out[name] = (got, modes)
    differ = [n for n, (g, _) in out.items() if g != "accepted"]
    ok = all(g in ("accepted", "E_DIGEST") for g, _ in out.values()) and all(out[n][0] == "E_DIGEST" for n in differ)
    say("PASS" if ok else "FINDING", "D float reader + root", "non-conforming POW2 readers (float or DAZ) decoding conforming POW2 groups: "
        + "; ".join(f"{n}: {g} (modes {sorted(set(m))})" for n, (g, m) in out.items())
        + ". Where its arithmetic diverges, the root refuses the group (E_DIGEST, an interoperability failure); no divergent bound is accepted")
    # [sg] D1 resolution timing: an unknown must-understand child after SEL in a group with no BOUND template
    R8 = xf.enc_repr({"t": "REPR", "etype": "f64", "dims": []})
    P0 = xf.enc_prov({"t": "PROV", "origin": "engine-output", "producer": P1, "op": "a"})
    g = rec(C.GROUP, 1, uv(1) + uv(1) + bytes(32) + R8 + P0 + rec(0x6A, 1, b"") + rec(C.PAYLOAD, 1, f64b(1.0)))
    got = code_of(H3 + g)
    say("PASS" if got == "E_UNKNOWN_CRITICAL" else "FINDING", "sg-D1", f"no BOUND template, then an unknown must-understand child 0x6A: {got} "
        "(DESIGN.md sec 3: resolution runs after that child's header and rules 1-5, before its body)")
    g = rec(C.GROUP, 1, uv(1) + uv(1) + bytes(32) + R8 + P0 + rec(C.PAYLOAD, 1, f64b(1.0)))
    say("PASS" if code_of(H3 + g) == "E_MISSING" else "FINDING", "sg-D1b", f"the same without 0x6A: {code_of(H3 + g)} at resolution")
    # [sg] D2 / [cb] D-error-codes / [sg] D3
    cases = [("MEMBERS-like column at top level (SEL)", H3 + rec(C.SEL, 1, uv(0)), "E_UNEXPECTED"),
             ("PAYLOAD at top level", H3 + rec(C.PAYLOAD, 1, b""), "E_UNEXPECTED"),
             ("SEEDS at top level (safe-to-ignore)", H3 + rec(C.SEEDS, 1, b""), "accepted"),
             ("GROUP in a draft.2 stream", H2 + C.canon(mems([sc(1.0)]))[0], "E_UNKNOWN_CRITICAL")]
    pv = rec(T["PROV"], 1, uv(1) + bytes.fromhex(P1) + xf.enc_str("o") + rec(C.MAGS, 1, b"\x00"))
    cases.append(("MAGS inside a PROV template", H3 + rec(C.GROUP, 1, uv(1) + uv(1) + bytes(32) + R8 + xf.enc_bound({"kind": "exact", "sense": "forward", "derivation": "claimed"}) + pv), "E_UNEXPECTED"))
    for name, b, want in cases:
        got = code_of(b)
        say("PASS" if got == want else "FINDING", "sg-D2/cb-D", f"{name}: {got} (want {want})")
    # precedence pairs, two faults each: the earlier stage wins (DESIGN.md sec 3)
    base = [sc(1.5), sc(2.5), sc(3.5, op="arith.mul")]
    ms_ = mems(base)
    n, _, root, kids = split_group(C.canon(ms_)[0])
    im = [i for i, (t, _) in enumerate(kids) if t == C.MAGS][0]
    ip = [i for i, (t, _) in enumerate(kids) if t == C.PAYLOAD][0]
    mb = body_of(kids[im][1])

    def mk(edits, nn=None, rr=None):
        ks = list(kids)
        for i, new in edits:
            ks[i] = (ks[i][0], new)
        return H3 + join_group(nn or n, rr or root, ks)
    # xa: PAYLOAD has a mode field; mode 9 is a non-base MAGS mode, so its framing expects a witness count
    pairs = [("MAGS template index (E_REF) before mode (E_DOMAIN)", mk([(im, rec(C.MAGS, 1, uv(9) + uv(0) + uv(3)))]), "E_REF"),
             ("MAGS fault (wire order) before PAYLOAD length", mk([(im, rec(C.MAGS, 1, mb[:2] + uv(3))), (ip, rec(C.PAYLOAD, 1, uv(0)))]), "E_DOMAIN"),
             ("structural fault before E_DIGEST", mk([(ip, rec(C.PAYLOAD, 1, uv(0)))], rr=bytes(32)), "E_LENGTH"),
             ("E_DIGEST: other values in a valid PLAIN column and a zero root", mk([(im, rec(C.MAGS, 1, mb[:2] + uv(0) + struct.pack("<3d", 1.0, 1.0, 1.0)))], rr=bytes(32)), "E_DIGEST")]
    tv = [V("trit5", [3], trit5([1, 0, -1]), Bd("exact"), producer=P1, op="t") for _ in range(3)]
    nt, _, rt, kt = split_group(C.canon(mems(tv))[0])
    pt = [i for i, (t, _) in enumerate(kt) if t == C.PAYLOAD][0]
    kt2 = list(kt)
    kt2[pt] = (C.PAYLOAD, rec(C.PAYLOAD, 1, uv(0) + b"\xf3" + body_of(kt[pt][1])[2:]))
    pairs.append(("trit5 domain (E_DOMAIN) before E_DIGEST", H3 + join_group(nt, bytes(32), kt2), "E_DOMAIN"))
    for name, b, want in pairs:
        got = code_of(b)
        say("PASS" if got == want else "FINDING", "precedence", f"{name}: {got} (want {want})")


# =========================================================================== E ==
def section_E():
    print("\n== E. resources", flush=True)
    # [cb] F zero-size amplification
    z = V("f32", [0], b"", Bd("abs", "tensor", "e8", [127 and 1.0]), producer=P1, op="x", seed="00" * 64)
    n, _, root, kids = split_group(C.canon(mems([z]))[0])
    for nn in (1 << 16, 1 << 20):
        s = H3 + join_group(nn, root, kids)
        tracemalloc.start()
        t0 = time.perf_counter()
        got = code_of(s)
        dt = time.perf_counter() - t0
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        say("PASS" if got == "E_LIMIT" and dt < 0.5 else "FINDING", "cb-F", f"{len(s)}-byte stream declaring n={nn} zero-size members: {got} in "
            f"{dt * 1000:.1f} ms, peak {peak / 1024:.0f} KiB (columnar-batches: 1.1 GiB in 74 s)")
    # [cb] F / [sg] A blocker, encoder side: the encoder must never write a group its reader rejects. Runs of zero-size members
    # (zero-element tensors, no lineage) are the case where n > bytes present; the first build of this codec failed it with E_LIMIT
    # at 100 members (fixed: codec.group_fits checks every reader limit before a group is emitted).
    zs = {"f32[0] exact": lambda i: V("f32", [0], b"", Bd("exact"), producer=P1, op="z"),
          "f32[0,3] element e8 (g = 0)": lambda i: V("f32", [0, 3], b"", Bd("abs", "element", "e8", []), producer=P1, op="z"),
          "mixed f32[0] and f32 scalars": lambda i: (V("f32", [0], b"", Bd("exact"), producer=P1, op="z") if i % 3 else
                                                      V("f32", [], struct.pack("<f", i), Bd("exact"), producer=P1, op="z"))}
    for name, mk in zs.items():
        for nn in (100, 5000):
            vs = [mk(i) for i in range(nn)]
            for pol in ({}, {"force": True}):
                try:
                    b = C.encode(vs, pol)
                    dec = C.decode(b)
                    ok = S.same(vs, dec)[0] and C.encode(dec, pol) == b
                    gs = C.groups(b)
                    why = f"{len(gs)} groups, largest n = {max((g['n'] for g in gs), default=0)}, {len(b)} B"
                except xf.XFError as e:
                    ok, why = False, f"{e.code}: {e.detail}"
                say("PASS" if ok else "FINDING", "cb-F encoder", f"{nn} x {name}, policy {pol}: round trip {'ok' if ok else 'FAILS'} ({why})")
                if not ok:
                    LOSSY.append(f"cb-F encoder {name} {nn} {pol}")
    # [sg] E1 nesting depth
    leaf = C.canon(mems([sc(1.0)]))[0]
    gg = leaf
    for _ in range(5000):
        gg = rec(C.GROUP, 1, uv(1) + uv(1) + bytes(32) + gg)
    got = code_of(H3 + gg)
    say("PASS" if got in ("E_UNEXPECTED", "E_MISSING") else "FINDING", "sg-E1", f"5000 nested GROUPs ({len(gg)} B): {got}, no recursion "
        "(a GROUP never contains a GROUP; the registry bounds depth: GROUP > PROV > INPUTS > NOTE)")
    # [sg] E2 / E2b expansion bombs
    big = V("u8", [], b"\x01", Bd("exact"), op="x-" + "λ" * 17000, producer=P1)
    for nn in (100, 3000):
        vs = [dict(big, data=bytes([i % 256])) for i in range(nn)]
        g = C.canon(mems(vs))[0]
        E = C.expansion_size(mems(vs))
        t0 = time.perf_counter()
        got = code_of(H3 + g)
        dt = time.perf_counter() - t0
        lim = C.exp_limit(len(body_of(g)))
        say("PASS" if (got == "E_LIMIT") == (E > lim) else "FINDING", "sg-E2", f"{nn} one-byte members sharing a 34 kB PROV template: "
            f"group {len(g)} B, expansion {E / 1e6:.1f} MB, limit {lim / 1e6:.1f} MB: {got} in {dt:.2f} s (checked before materialising)")
    vs = [dict(big, data=bytes([i % 256])) for i in range(3000)]
    enc = C.encode(vs)
    say("PASS" if S.same(vs, C.decode(enc))[0] else "FINDING", "sg-E2 encoder", f"the encoder never writes a group over the limit: "
        f"{len(C.groups(enc))} groups, {len(records(enc)) - 1 - len(C.groups(enc))} inline values, all within {C.EXP_RATIO}*L + 2^16")
    dX = [hashlib.sha256(bytes([i])).digest().hex() for i in range(1)]
    lin = [sc(float(i), inputs=dX * 1000) for i in range(200)]
    g = C.canon(mems(lin))[0]
    E = C.expansion_size(mems(lin))
    say("INFO", "sg-E2b", f"200 members each citing one DTAB digest 1000 times: group {len(g)} B, expansion {E / 1e6:.1f} MB "
        f"(ratio {E / len(g):.0f}: each 1-byte code expands to 32 B); limit {C.exp_limit(len(body_of(g))) / 1e6:.1f} MB -> {code_of(H3 + g)}")
    # [sd] D2 trit5 dist.moments f64 element: 80 magnitude bytes per data byte
    nb = 4000
    t5 = V("trit5", [5 * nb], bytes([121]) * nb, Bd("dist.moments", "element", "f64", mu=[0.125] * (5 * nb), sigma=[0.25] * (5 * nb), der="modelled"), producer=P1)
    g = C.canon(mems([t5]))[0]
    E = C.expansion_size(mems([t5]))
    say("INFO", "sd-D2", f"trit5[{5 * nb}] with element dist.moments in f64: group {len(g)} B -> expansion {E} B (x{E / len(g):.0f}); "
        f"limit {C.exp_limit(len(body_of(g)))}: {code_of(H3 + g)} (within the 128x ratio; the encoder's inline fallback is 1:1)")
    # [sg] E3 quadratic template check; [ic] E1b encoder template scan (best of 3)
    times = {}
    for L in (1500, 3000, 6000, 12000):
        vs = [sc(1.0, prod=f"{i:032x}") for i in range(L)]
        b = C.encode(vs, {"force": True})
        td = te = math.inf
        for _ in range(3):
            t0 = time.perf_counter()
            C.decode(b)
            td = min(td, time.perf_counter() - t0)
            t0 = time.perf_counter()
            C.encode(vs, {"force": True})
            te = min(te, time.perf_counter() - t0)
        times[L] = (td, te)
    r_d, r_e = times[12000][0] / times[1500][0], times[12000][1] / times[1500][1]
    sl_d, sl_e = math.log(r_d) / math.log(8), math.log(r_e) / math.log(8)
    say("PASS" if sl_d < 1.5 and sl_e < 1.5 else "FINDING", "sg-E3/ic-E1b", "one PROV template per member, L = 1500/3000/6000/12000: "
        "decode " + ", ".join(f"{v[0]:.2f}s" for v in times.values()) + f" (x{r_d:.1f} for 8x, log-log slope {sl_d:.2f}), encode "
        + ", ".join(f"{v[1]:.2f}s" for v in times.values()) + f" (x{r_e:.1f}, slope {sl_e:.2f}): linear is 1, quadratic 2 "
        "(scoped-groups: x12.7 for 4x)")
    # [sd] D1 packed column decode is linear (best of 3 per size; per-doubling ratio, so one noisy run is not a finding)
    ts, sizes = [], (8000, 16000, 32000, 64000)
    for nb in sizes:
        xs = [2.0 ** -(i % 9 + 3) for i in range(nb)]
        v = V("f32", [nb], struct.pack(f"<{nb}f", *[1.0] * nb), Bd("abs", "element", "e8", xs), producer=P1)
        b = C.encode([v], {"force": True})
        best = math.inf
        for _ in range(3):
            t0 = time.perf_counter()
            C.decode(b)
            best = min(best, time.perf_counter() - t0)
        ts.append(best)
    worst = max(ts[i + 1] / ts[i] for i in range(len(ts) - 1))
    say("PASS" if worst < 3 else "FINDING", "sd-D1", f"packed e8 columns of {', '.join(f'{s // 1000}k' for s in sizes)} granules decode in "
        f"{[round(t, 3) for t in ts]} s (best of 3): at most x{worst:.1f} per doubling, linear (shared-descriptors: x3.8 per doubling)")
    # [sg] E4 POW2 cost per element vs inline magnitudes
    m = 40000
    rng = random.Random(1)
    data = struct.pack(f"<{m}d", *[rng.uniform(-1, 1) for _ in range(m)])
    v = V("f64", [m], data, Bd("abs", "element", "f64", pow2_mags("f64", [m], "element", None, data, -53, "f64")), producer=P1)
    b = C.encode([v], {"force": True})
    t0 = time.perf_counter()
    C.decode(b)
    tp = (time.perf_counter() - t0) / m * 1e6
    ib = B.Inline.encode([v])
    t0 = time.perf_counter()
    B.Inline.decode(ib)
    ti = (time.perf_counter() - t0) / m * 1e6
    say("INFO", "sg-E4", f"POW2 f64 column, {m} elements: decode {tp:.2f} us/element (integer ops; xa has no canonical re-check) vs "
        f"inline f64 magnitudes {ti:.2f} us/element; worst-case integers are about 2,200 bits (|c| <= 4096 over a 53-bit mantissa), "
        "never a 3,000-bit product as RULE needed")
    # [sg] E5 / [cb] streaming hash work
    w7 = W.W7(30, 6000)
    b = C.encode(w7)
    gs = C.groups(b)
    E = sum(g["expansion"] for g in gs)
    pay = S.payload_bytes(w7)
    say("INFO", "sg-E5/cb-hash", f"W7(30 x f64[6000]): a reader hashes each member's REPR+DATA once ({pay / 1e6:.1f} MB) for digests and "
        f"the expansion once ({E / 1e6:.1f} MB) for the root: about 2x the payload, bounded by the 128x expansion limit; no stream "
        "state, so a streaming reader keeps nothing between groups")


# =========================================================================== F ==
def section_F():
    print("\n== F. mutation fuzz", flush=True)
    rng = random.Random(99)
    srcs = {"W4(200)": W.W4(200), "ic shuffled mix": ic_corpora()["shuffled mix"], "W2(150)": W.W2(150), "W9(100)": W.W9(100)}
    n_iter = 300 if QUICK else 1500
    for name, vals in srcs.items():
        b = C.encode(vals, {"force": True, "max_members": 40})
        rs = records(b)
        gi = [i for i, (t, _) in enumerate(rs) if t == C.GROUP]
        crashes, acc_diff, acc_same, rerooted = [], 0, 0, 0
        for _ in range(n_iter):
            i = rng.choice(gi)
            t, r = rs[i]
            bd = bytearray(body_of(r))
            op = rng.randrange(4)
            p = rng.randrange(len(bd))
            if op == 0:
                bd[p] ^= 1 << rng.randrange(8)
            elif op == 1:
                bd[p] = (bd[p] + 1 + rng.randrange(255)) % 256
            elif op == 2:
                del bd[p]
            else:
                bd.insert(p, rng.randrange(256))
            mut = b"".join(rr for _, rr in rs[:i]) + rec(t, 1, bytes(bd)) + b"".join(rr for _, rr in rs[i + 1:])
            got = code_of(mut)
            if got.startswith("CRASH"):
                crashes.append(got)
            elif got == "accepted":
                if S.same(vals, C.decode(mut))[0]:
                    acc_same += 1
                else:
                    acc_diff += 1
            elif got == "E_DIGEST":
                # an attacker recomputes the unkeyed root: does the mutated group then decode to different values?
                try:
                    nn, _, _, kids = split_group(rec(t, 1, bytes(bd)))
                    orig = C.group_root
                    cap = {}
                    C.group_root = lambda ms, ign: cap.setdefault("r", orig(ms, ign))
                    try:
                        C.decode(H3 + rec(t, 1, bytes(bd)))
                    except xf.XFError:
                        pass
                    finally:
                        C.group_root = orig
                    if "r" in cap:
                        forged = H3 + join_group(nn, cap["r"], kids)
                        if code_of(forged) == "accepted":
                            rerooted += 1
                except Exception:  # noqa: BLE001
                    pass
        say("PASS" if not crashes else "FINDING", "ic-F", f"{name}: {n_iter} mutations of GROUP bodies: {len(crashes)} non-XFError crashes"
            + (f" (first {crashes[0]})" if crashes else ""))
        say("PASS" if acc_diff == 0 else "FINDING", "ic-F", f"{name}: accepted with different values {acc_diff}")
        say("LIMIT" if acc_same else "PASS", "ic-F malleability", f"{name}: accepted with the same values {acc_same} of {n_iter} "
            "(xa: a second encoding of the same expansion is valid; a transport-level channel, never a value change)")
        say("LIMIT", "ic-F re-rooted", f"{name}: {rerooted} of the E_DIGEST mutations are accepted once the attacker recomputes the root: "
            "the digest is unkeyed; only an authenticated root (signature, MAC, trusted copy) stops a deliberate edit")


# =========================================================================== G ==
def section_G():
    print("\n== G. economy where the workload departs from the benchmark's shape (metadata B/value)", flush=True)
    rng = random.Random(21)
    half_ulp, gamma, ext = [], [], []
    for i in range(5000):
        x = rng.uniform(-1e3, 1e3)
        half_ulp.append(W.scalar(x, W.b_abs([math.ulp(x) / 2]), W.ENGINES[0], "arith.add"))
        k = rng.randint(1, 1000)
        gamma.append(W.scalar(x, W.b_abs([math.nextafter(math.nextafter(k * 2.0 ** -53, math.inf) * abs(x), math.inf)]), W.ENGINES[0], "linalg.dot"))
        ext.append(W.scalar(rng.uniform(-1, 1), W.b_abs([0.0]), W.ENGINES[0], "arith.mul", inputs=[rng.randbytes(32).hex(), rng.randbytes(32).hex()]))
    w1e8 = [W.scalar(x, W.b_abs([rep_mag(abs(x) * 2.0 ** -53, "e8")], mtype="e8"), W.ENGINES[0], "arith.add") for x in (rng.uniform(-1e3, 1e3) for _ in range(10000))]
    w6p = []
    for i in range(100):
        xs = [rng.uniform(-1, 1) for _ in range(1000)]
        d = struct.pack("<1000f", *xs)
        w6p.append(V("f32", [1000], d, Bd("abs", "element", "e8", pow2_mags("f32", [1000], "element", None, d, -6, "e8"), der="modelled"),
                     op="linalg.matvec", producer=W.ENGINES[2], seed=f"{i:016x}"))
    het_full = []
    for i in range(1000):
        het_full.append(V("f32", [1, i + 1], struct.pack(f"<{i + 1}f", *[0.5] * (i + 1)), Bd("prob.abs", "tensor", "e8", [rep_mag(rng.uniform(1e-6, 1e-3), 4)],
                                                                                              der="measured", delta=rng.random(), scope="joint"),
                          producer=rng.randbytes(16).hex(), op=f"x-op.{rng.randrange(10 ** 9)}"))
    sd = sd_corpora()
    rows = [("sg W1 half-ulp bounds", half_ulp), ("sg W1 gamma_k|x| (BA64)", gamma), ("sg lineage to 2 external digests", ext),
            ("sg hetero(1500)", sg_hetero(1500, 22)), ("cb all distinct (1000)", het_full), ("sd A13 300 producers x 2", sd["A13 300 producers x 2"]),
            ("sd A14 unique external first", sd["A14 unique external input first"]), ("sd A18 fully heterogeneous", sd["A18 fully heterogeneous"]),
            ("sd A19 W6 sqrt noise", sd["A19 W6 noise sqrt"]), ("sd A19 W6 jitter", sd["A19 W6 noise jitter"]), ("sd A20 W1 k*u*|x|", sd["A20 W1 with k*u*|x|"]),
            ("sd A21 constant seed", sd["A21 constant seed"]), ("sd A28 two constants", sd["A28 two producers, two constants"]),
            ("POW2-e8 shape: W1 with e8 RU(2^-53|x|)", w1e8), ("POW2-e8 shape: W6 with RU(2^-6|x|)", w6p)]
    print(f"   {'workload':42s} {C.NAME:>12s} {'xf-inline':>10s} {'xf-defs':>10s} {'inline+lzma':>12s}")
    for name, vals in rows:
        assert S.same(vals, C.decode(C.encode(vals)))[0], name
        s, i, d, z = meta(C.encode, vals), meta(B.Inline.encode, vals), meta(B.Defs.encode, vals), lz_meta(vals)
        print(f"   {name:42s} {s:12.2f} {i:10.2f} {d:10.2f} {z:12.2f}", flush=True)
        if s > i + 41.0 / max(1, len(vals)) + 1e-9:
            say("FINDING", "G", f"{name}: synthesis {s:.2f} B/value is worse than inline {i:.2f} beyond the HELLO")
    say("INFO", "G", "where the bounds are not POW2-shaped or the values share nothing, synthesis falls to inline cost (never above it, "
        "the encoder compares) and lzma wins on repetitive scalars; its distinctive wins are lineage digests, uniform or POW2-shaped "
        "per-element bounds, and template sharing")


if __name__ == "__main__":
    t0 = time.time()
    only = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--only=")), "ABCDEFG")
    for k, f in zip("ABCDEFG", (section_A, section_B, section_C, section_D, section_E, section_F, section_G)):
        if k in only:
            f()
    print(f"\nadversarial_test: {COUNT['PASS']} PASS, {COUNT['FINDING']} FINDING, {COUNT['LIMIT']} LIMIT, {COUNT['INFO']} INFO "
          f"in {time.time() - t0:.0f} s; LOSSY corpora: {LOSSY or 'none'}")
    sys.exit(1 if LOSSY or COUNT["FINDING"] else 0)
