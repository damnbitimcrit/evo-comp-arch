"""Adversarial review of the shared-descriptors candidate (reviewer's script, not the designer's).

    cd /home/user/sq0 && python3 evidence/scripts/formal_xf_economy/candidates/shared-descriptors/review_test.py [--quick]

Sections
  A  lossless round trip on adversarial rich-form workloads (semantics.same, digests, bit-level checks)
     and the metadata cost there against xf-inline
  B  ambiguity: distinct byte strings the decoder accepts for one value list; one byte string two readers read differently
  C  context confusion: concatenation, truncation, dropping and duplicating values
  D  resource exhaustion
  E  DESIGN.md statements the code does not implement as written

Every line is tagged:
  ok       the candidate behaves as it claims
  FINDING  a defect demonstrated by the input shown
  NOTE     a measurement, or a limitation of the harness (semantics.py) rather than the candidate
Exit status 1 iff a section A workload is LOSSY or crashes (the owner's hard constraint), else 0.
"""
import math
import os
import random
import struct
import sys
import time
import tracemalloc
import hashlib
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import codec as C  # noqa: E402
import baselines  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402

xf, T, uv, rec = C.xf, C.T, C.uv, C.rec
QUICK = "--quick" in sys.argv
LOSSY, FINDINGS = [], []
ENG = W.ENGINES
HELLO = xf.enc_message(C.HELLO, [])


def say(tag, name, detail=""):
    print(f"{tag:8s} {name}{(' - ' + detail) if detail else ''}", flush=True)
    if tag == "FINDING":
        FINDINGS.append(name)


def err_of(fn, *a):
    try:
        fn(*a)
        return None
    except xf.XFError as e:
        return e.code


def records(b):
    buf, pos, out = memoryview(b), 0, []
    while pos < len(b):
        _, _, _, be, st = xf.read_header(buf, pos, len(b))
        out.append(bytes(buf[st:be]))
        pos = be
    return out


def defs(reprs, bdescs, provs, tmpls):
    parts = [(T["REPR"], xf.enc_repr(r)) for r in reprs] + [(T["PROV"], xf.enc_prov(p)) for p in provs]
    parts += [(C.BDESC, C._enc_bdesc(sh, rules)) for sh, rules in bdescs]
    parts += [(C.VTMPL, rec(C.VTMPL, 1, uv(r) + uv(b) + uv(p))) for r, b, p in tmpls]
    return rec(T["DEFS"], 1, xf.enc_children(parts, {}, False))


def tv(t, data):
    return rec(C.TV, 1, uv(t) + data)


def tvx(t, data, children):
    return rec(C.TVX, 1, uv(t) + uv(len(data)) + data + b"".join(children))


def note(text):
    return rec(T["NOTE"], 1, text.encode())


def with_note(record, text):
    """Append a NOTE child to a struct record (its body ends with its child sequence)."""
    buf = memoryview(record)
    t, v, bs, be, _ = xf.read_header(buf, 0, len(record))
    return rec(t, v, bytes(buf[bs:be]) + note(text))


# ------------------------------------------------------------ helpers: rich form --
RU32, RU16, RUE8 = C.RU[2], C.RU[3], C._ru_e8
P = lambda prod=ENG[0], op="arith.add", origin="engine-output", **kw: dict({"origin": origin, "producer": prod, "op": op}, **kw)


def bnd(kind="abs", gran="tensor", mtype="f64", eps=None, der="certified", norm="max", sense="forward", **kw):
    b = {"kind": kind, "sense": sense, "derivation": der}
    if kind not in ("exact", "unknown"):
        b.update(norm=norm, gran=gran, mtype=mtype)
        if kind == "dist.moments":
            b["mu"], b["sigma"] = kw.pop("mu"), kw.pop("sigma")
        else:
            b["eps"] = list(eps)
    b.update(kw)
    return b


def val(etype, dims, data, bound, prov):
    return {"repr": {"etype": etype, "dims": list(dims)}, "bound": bound, "prov": prov, "data": bytes(data)}


def pack(fmt, xs):
    return struct.pack(f"<{len(xs)}{fmt}", *xs)


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def trit5(ts):
    out = bytearray()
    ts = list(ts) + [0] * (-len(ts) % 5)
    for i in range(0, len(ts), 5):
        out.append(sum((t + 1) * 3 ** (4 - k) for k, t in enumerate(ts[i:i + 5])))
    return bytes(out)


def rid(tag, i, n=32):
    """A random-looking identifier (producer id or digest): generic compressors get no help from it."""
    return hashlib.sha256(f"{tag}:{i}".encode()).hexdigest()[:n]


def bits(x):
    return struct.pack("<d", x).hex()


# =================================================================== section A ==
def check_lossless(name, vals, note_txt=""):
    """Encode, decode, compare with semantics.same, digests and bit patterns; report cost against xf-inline."""
    t0 = time.perf_counter()
    try:
        b = C.encode(vals)
        dec = C.decode(b)
    except Exception as ex:  # a crash on a valid rich form is LOSSY
        LOSSY.append(name)
        say("FINDING", f"A {name}: crash", repr(ex)[:300])
        return None
    ok, why = S.same(vals, dec)
    base_ok = S.same(vals, baselines.Inline.decode(baselines.Inline.encode(vals)))[0]
    dg = [S.digest(v) for v in vals] == [S.digest(v) for v in dec]
    # bit-level checks the harness does not make: affine scales and data are compared by value / bytes
    aff = all(struct.pack("<d", float(a)) == struct.pack("<d", float(b2))
              for x, y in zip(vals, dec) if "affine" in x["repr"]
              for a, b2 in zip(x["repr"]["affine"]["scales"], y["repr"]["affine"]["scales"]))
    n = max(len(vals), 1)
    inl = len(baselines.Inline.encode(vals))
    if not name.startswith("A99"):
        lzma_meta(name, vals)
    meta, meta_inl = (len(b) - S.payload_bytes(vals)) / n, (inl - S.payload_bytes(vals)) / n
    kinds = sorted({xf.NAME.get(r[0], hex(r[0])) if r[0] in xf.NAME else C.NEW.get(r[0], hex(r[0])) for r in records(b)})
    detail = (f"{len(vals)} values, meta/value {meta:.2f} B (xf-inline {meta_inl:.2f}), records {kinds}, "
              f"{time.perf_counter() - t0:.2f}s{(', ' + note_txt) if note_txt else ''}")
    if ok and dg and aff:
        say("ok", f"A {name}: lossless", detail)
    elif not base_ok:
        say("NOTE", f"A {name}: not expressible losslessly by xf-inline either (harness limitation)", why)
    else:
        LOSSY.append(name)
        say("FINDING", f"A {name}: LOSSY", f"{why}; digests {dg}; affine bits {aff}")
    return meta, meta_inl, b


def section_a():
    print("\n== A. adversarial workloads: lossless round trip and cost")
    rng = random.Random(1234)
    out = {}
    out["A01 zero values"] = check_lossless("A01 zero values", [])
    out["A02 one value"] = check_lossless("A02 one value", W.W1(1))

    # A03 empty tensors: dims 0 in various positions, element, tensor and block granularity
    v = []
    for i in range(4):
        v.append(val("f32", [0], b"", bnd(gran="element", mtype="e8", eps=[]), P()))
        v.append(val("f64", [3, 0], b"", bnd(gran="tensor", mtype="f64", eps=[2.0 ** -30]), P(op="linalg.matmul")))
        v.append(val("i16", [0, 4], b"", bnd(gran="block", mtype="f16", eps=[], block=[2, 2]), P(op="x.empty")))
        v.append(val("f32", [0], b"", bnd(gran="tensor", mtype="f32", eps=[0.0]), P(op="x.zero")))
    out["A03 empty tensors"] = check_lossless("A03 empty tensors", v)

    # A04 rank 0 with block granularity and block rank 0 (V23), scaled-rule eligible
    v = []
    for i in range(50):
        x = rng.uniform(-1, 1)
        v.append(val("f64", [], struct.pack("<d", x), bnd(gran="block", block=[], eps=[abs(x) * 2.0 ** -53]), P()))
    out["A04 rank 0, block []"] = check_lossless("A04 rank 0, block []", v)

    # A05 non-finite data, -0.0, subnormals; element bound f32 = RU_f32(|x| 2^-24); NaN/inf granules
    #     sometimes 'inf' (Rule 1.4, what the rule predicts) and sometimes finite (forces exceptions)
    v = []
    specials = [float("nan"), float("inf"), float("-inf"), -0.0, 1e-45, -3e-39]
    for i in range(30):
        xs = [f32(rng.uniform(-2, 2)) for _ in range(16)]
        for j, s in enumerate(specials):
            if (i + j) % 3 == 0:
                xs[(i * 7 + j * 3) % 16] = s
        data = pack("f", xs)
        xs = struct.unpack("<16f", data)
        eps = []
        for x in xs:
            if x - x != 0:
                eps.append("inf" if i % 2 == 0 else RU32(2.0 ** -10))
            else:
                eps.append(RU32(abs(x) * 2.0 ** -24))
        v.append(val("f32", [16], data, bnd(gran="element", mtype="f32", eps=eps), P(op="linalg.matvec")))
    out["A05 non-finite data, -0.0, subnormal"] = check_lossless("A05 non-finite data, -0.0, subnormal", v)

    # A06 +inf magnitudes: tensor bound always inf, element bound mixing inf and finite e8
    v = []
    for i in range(40):
        v.append(val("f64", [], struct.pack("<d", i), bnd(eps=["inf"]), P(op="x.unbounded")))
        eps = ["inf" if (i + j) % 5 == 0 else 2.0 ** -(j + 3) for j in range(8)]
        v.append(val("f32", [8], pack("f", [float(j) for j in range(8)]), bnd(gran="element", mtype="e8", eps=eps), P(op="x.mixed")))
    out["A06 inf magnitudes"] = check_lossless("A06 inf magnitudes", v)

    # A07 block granularity f32[7,5], block [2,3]: 8 ragged tiles; f32 magnitudes from max|x| per tile
    v = []
    for i in range(20):
        xs = [f32(rng.uniform(-4, 4)) for _ in range(35)]
        tiles = [0.0] * 8
        for flat, x in enumerate(xs):
            r, c = divmod(flat, 5)
            k = (r // 2) * 2 + c // 3
            tiles[k] = max(tiles[k], abs(x))
        eps = [RU32(t * 2.0 ** -20) for t in tiles]
        if i % 4 == 0:
            eps[3] = RU32(1.0)  # an outlier tile
        v.append(val("f32", [7, 5], pack("f", xs), bnd(gran="block", block=[2, 3], mtype="f32", eps=eps), P(op="x.tile")))
    out["A07 block granularity, ragged tiles"] = check_lossless("A07 block granularity, ragged tiles", v)

    # A08 dist.moments: per-element mu from data, constant sigma; and tensor moments that vary
    v = []
    for i in range(20):
        xs = [f32(rng.uniform(-1, 1)) for _ in range(16)]
        mu = [RU32(abs(x) * 2.0 ** -20) for x in xs]
        sg = [2.0 ** -24] * 16
        v.append(val("f32", [16], pack("f", xs), bnd(kind="dist.moments", gran="element", mtype="f32", mu=mu, sigma=sg,
                                                      family="gaussian", corr="independent", der="modelled"), P(op="x.analog")))
        v.append(val("f64", [], struct.pack("<d", xs[0]), bnd(kind="dist.moments", mtype="e8", mu=[2.0 ** -(i % 7)],
                                                              sigma=[2.0 ** -(i % 3)], family="any", corr="any", der="measured"),
                      P(op="x.moments")))
    out["A08 dist.moments mu/sigma"] = check_lossless("A08 dist.moments mu/sigma", v)

    # A09 probabilistic kinds: delta 0 and 1, scope each and joint, element and tensor
    v = []
    for i in range(30):
        x = rng.uniform(-1, 1)
        v.append(val("f64", [], struct.pack("<d", x), bnd(kind="prob.rel", mtype="f32", eps=[2.0 ** -20], delta=0.0, scope="each",
                                                          der="measured"), P(op="x.p0")))
        v.append(val("f32", [4], pack("f", [x] * 4), bnd(kind="prob.abs", gran="element", mtype="e8",
                                                         eps=[RUE8(abs(f32(x)) * 1e-3)] * 4, delta=1.0, scope="joint"), P(op="x.p1")))
        v.append(val("f64", [], struct.pack("<d", x), bnd(kind="prob.abs", mtype="f64", eps=[abs(x)], delta=1e-300, scope="each"), P(op="x.p2")))
    out["A09 prob kinds, delta 0/1/tiny"] = check_lossless("A09 prob kinds, delta 0/1/tiny", v)

    # A10 affine scales, including -0.0 and block affine on trit5 (scales compared bitwise here)
    v = []
    for i in range(10):
        q = [rng.randrange(-128, 128) for _ in range(6)]
        v.append({"repr": {"etype": "i8", "dims": [6], "affine": {"stype": "f32", "gran": "tensor", "scales": [-0.0]}},
                  "bound": bnd(kind="exact"), "prov": P(op="x.quant"), "data": pack("b", q)})
        ts = [rng.choice([-1, 0, 1]) for _ in range(7)]
        v.append({"repr": {"etype": "trit5", "dims": [7], "affine": {"stype": "f64", "gran": "block", "block": [5], "scales": [0.5, -0.0]}},
                  "bound": bnd(mtype="e8", eps=[0.25]), "prov": P(op="x.ternary"), "data": trit5(ts)})
    out["A10 affine scales incl. -0.0, trit5 block affine"] = check_lossless("A10 affine scales incl. -0.0, trit5 block affine", v)

    # A11 trit5 with padding, element bounds (scaled not applicable: must fall back)
    v = []
    for i in range(10):
        ts = [rng.choice([-1, 0, 1]) for _ in range(13)]
        v.append(val("trit5", [13], trit5(ts), bnd(gran="element", mtype="e8", eps=[0.0] * 13), P(op="x.t5")))
    out["A11 trit5 with padding"] = check_lossless("A11 trit5 with padding", v)

    # A12 very long and non-ASCII op names
    longop = "x-" + "a" * 20000 + "∂\U0001F600"
    v = [val("f64", [], struct.pack("<d", i), bnd(kind="exact"), P(op=longop)) for i in range(5)]
    out["A12 20 kB non-ASCII op"] = check_lossless("A12 20 kB non-ASCII op", v)

    # A13 many distinct producers: 300 producers x 2 values (template index > 127)
    v = []
    for i in range(600):
        x = rng.uniform(-1, 1)
        v.append(val("f64", [], struct.pack("<d", x), bnd(eps=[abs(x) * 2.0 ** -53]), P(prod=rid("p", i % 300))))
    out["A13 300 producers x 2"] = check_lossless("A13 300 producers x 2", v)

    # A14 lineage to values not in the stream: each value cites one unique external digest, then an in-stream one
    v, digs = [], []
    for i in range(400):
        x = rng.uniform(-1, 1)
        ext = rid("ext", i, 64)
        ins = [ext] + ([digs[rng.randrange(len(digs))]] if digs else [])
        vv = val("f64", [], struct.pack("<d", x), bnd(eps=[abs(x) * 2.0 ** -52]), P(op="arith.mul", inputs=ins))
        v.append(vv)
        digs.append(S.digest(vv))
    out["A14 unique external input first"] = check_lossless("A14 unique external input first", v)
    v2 = [dict(x, prov=dict(x["prov"], inputs=x["prov"]["inputs"][::-1])) for x in v]
    out["A14b same inputs, external last"] = check_lossless("A14b same inputs, external last", v2)

    # A15 lineage cycles, self-reference, forward references, duplicate digests (digests ignore PROV, so all are constructible)
    datas = [struct.pack("<d", float(k)) for k in (1, 2, 3, 1, 4, 2)]  # values 0/3 and 1/5 share content
    dg = [S.digest({"repr": {"etype": "f64", "dims": []}, "data": d}) for d in datas]
    ins = [[dg[1]], [dg[0]], [dg[2]], [dg[0], dg[0]], [dg[5], dg[3]], [dg[4], dg[1], "ff" * 32]]
    v = [val("f64", [], d, bnd(kind="exact"), P(op="x.cyc", inputs=i)) for d, i in zip(datas, ins)] * 3
    out["A15 cycles, self, forward, duplicate digests"] = check_lossless("A15 cycles, self, forward, duplicate digests", v)

    # A16 backward sense (linalg.solve, count 2), constant and varying
    v = []
    for i in range(20):
        xs = [rng.uniform(-1, 1) for _ in range(4)]
        e = [2.0 ** -40, 2.0 ** -45] if i % 2 else [2.0 ** -(30 + i), 2.0 ** -(30 + i)]
        v.append(val("f64", [4], pack("d", xs), bnd(sense="backward", eps=e), P(op="linalg.solve", inputs=["aa" * 32, "bb" * 32])))
    out["A16 backward sense"] = check_lossless("A16 backward sense", v)

    # A17 f16 and bf16 data, f16 magnitudes from the data (scaled rule with RU_f16)
    v = []
    for i in range(20):
        xs = [rng.uniform(-60000, 60000) if j % 7 else rng.uniform(-1e-6, 1e-6) for j in range(32)]
        d16 = pack("e", xs)
        x16 = struct.unpack("<32e", d16)
        v.append(val("f16", [32], d16, bnd(gran="element", mtype="f16", eps=[RU16(abs(x) * 2.0 ** -11) for x in x16]), P(op="x.h")))
        hs = [struct.unpack("<I", struct.pack("<f", x))[0] >> 16 for x in xs]
        bf = struct.pack("<32H", *hs)
        xb = struct.unpack("<32f", struct.pack("<32I", *[h << 16 for h in hs]))
        v.append(val("bf16", [32], bf, bnd(gran="element", mtype="e8", eps=[RUE8(abs(x) * 2.0 ** -8) for x in xb]), P(op="x.bf")))
    out["A17 f16 / bf16, f16 magnitudes"] = check_lossless("A17 f16 / bf16, f16 magnitudes", v)

    # A18 heterogeneous: every value unique (producer, op, bound kind) - defeats sharing
    kinds = ["abs", "rel", "exact", "unknown", "prob.abs"]
    v = []
    for i in range(200):
        k = kinds[i % 5]
        extra = {"delta": 0.5, "scope": "each"} if k == "prob.abs" else {}
        v.append(val("f64", [], struct.pack("<d", i), bnd(kind=k, mtype="e8", eps=[2.0 ** -(i % 60)], **extra),
                      P(prod=rid("p", i), op=f"op.{i}")))
    r = check_lossless("A18 fully heterogeneous", v)
    out["A18 fully heterogeneous"] = r
    if r:
        b = r[2]
        code = err_of(xf.decode_stream, b)
        new = [x for x in records(b) if x[0] in C.NEW]
        if code and not new:
            say("FINDING", "A18 stream uses no draft.3 record but is labelled draft.3",
                f"the encoder writes HELLO draft.3 although every record is draft.2; a draft.2 reader rejects it ({code})")

    # A19 W6 with noise models the scaled rule cannot express: sqrt law, and multiplicative jitter
    for label, model in (("sqrt", lambda x, r: W.up_pow2(math.sqrt(abs(x)) * 0.01 + 1e-4)),
                         ("jitter", lambda x, r: W.up_pow2(abs(x) * 0.02 * (1 + 0.5 * r.random()) + 1e-4))):
        v = []
        r2 = random.Random(66)
        for i in range(20 if QUICK else 40):
            xs = [r2.uniform(-1, 1) for _ in range(1000)]
            v.append(val("f32", [1000], pack("f", xs), bnd(gran="element", mtype="e8", eps=[model(x, r2) for x in xs], der="modelled"),
                         P(prod=ENG[2], op="linalg.matvec", seed=f"{i:016x}")))
        out[f"A19 W6 noise {label}"] = check_lossless(f"A19 W6 noise model {label}", v)

    # A20 W1 with a realistic per-value certified bound k*u*|x|, k in 1..8 (an error count per value)
    v = []
    for i in range(2000):
        x = rng.uniform(-1e3, 1e3)
        v.append(val("f64", [], struct.pack("<d", x), bnd(eps=[abs(x) * 2.0 ** -53 * rng.randint(1, 8)]), P()))
    out["A20 W1 with k*u*|x|"] = check_lossless("A20 W1 with k*u*|x|, k in 1..8", v)

    # A21 one constant seed on every value
    v = [val("f64", [], struct.pack("<d", i), bnd(kind="exact"), P(seed="0123456789abcdef")) for i in range(2000)]
    out["A21 constant seed"] = check_lossless("A21 constant seed", v)

    # A22 verified, evidence, measured, empty seed, verdict fail
    v = []
    for i in range(30):
        v.append(val("f64", [], struct.pack("<d", i), bnd(der="measured", mtype="e8", eps=[0.5], evidence=["log:M-1", "évidence 2"]),
                     P(verified={"verifier": "cc" * 16, "verdict": "fail" if i % 2 else "pass"}, seed="" if i % 3 == 0 else "ab")))
    out["A22 verified, evidence, empty seed"] = check_lossless("A22 verified, evidence, empty seed", v)

    # A23 inputs = [] (draft.2 INPUTS with n = 0 differs from no INPUTS: "unverifiable lineage", SPEC 6.5)
    v = [val("f64", [], struct.pack("<d", i), bnd(kind="exact"), P(origin="program-input", op="", prod="00" * 16, inputs=[])) for i in range(5)]
    out["A23 empty inputs list"] = check_lossless("A23 empty inputs list", v)

    # A24 overflow and underflow in the rule: |x| near DBL_MAX (c*nu overflows) and subnormal data
    v = []
    for i in range(30):
        x = [1.7e308, 5e-324, 2.2250738585072014e-308, -1e308][i % 4] * (1 + i * 1e-3)
        e = abs(x) * 4.0
        v.append(val("f64", [], struct.pack("<d", x), bnd(eps=["inf" if e == math.inf else e]), P(op="x.edge")))
    out["A24 overflow / subnormal"] = check_lossless("A24 overflow / subnormal in the rule", v)

    # A26 exact and unknown mixed with abs on one REPR
    v = [val("f64", [], struct.pack("<d", i), bnd(kind=["exact", "unknown"][i % 2], der="claimed"), P()) for i in range(40)]
    out["A26 exact / unknown"] = check_lossless("A26 exact / unknown", v)

    # A27 l1/l2 norms: element granularity (scaled eligible) and tensor of 4 elements (not eligible)
    v = []
    for i in range(20):
        xs = [rng.uniform(-1, 1) for _ in range(4)]
        v.append(val("f64", [4], pack("d", xs), bnd(gran="element", norm="l2", eps=[abs(x) * 2.0 ** -52 for x in xs]), P(op="x.l2")))
        v.append(val("f64", [4], pack("d", xs), bnd(gran="tensor", norm="l1", eps=[sum(abs(x) for x in xs) * 2.0 ** -52]), P(op="x.l1")))
    out["A27 l1 / l2 norms"] = check_lossless("A27 l1 / l2 norms", v)

    # A28 two producers, each with its own constant bound, same REPR and bound shape (one family)
    v = []
    for i in range(2000):
        e = 2.0 ** -20 if i % 2 else 2.0 ** -30
        v.append(val("f64", [], struct.pack("<d", i), bnd(kind="rel", mtype="f32", eps=[e], der="modelled"), P(prod=ENG[i % 2])))
    out["A28 two producers, two constants"] = check_lossless("A28 two producers, two constants, one family", v)

    # A30 W5 with occasional NaN elements: rel bound 2^-22, 'inf' on the NaN elements
    v = []
    for i in range(50):
        xs = [rng.uniform(-1, 1) for _ in range(1000)]
        for j in range(i % 4):
            xs[rng.randrange(1000)] = float("nan")
        d = pack("f", xs)
        v.append(val("f32", [1000], d, bnd(kind="rel", gran="element", mtype="f32",
                                           eps=["inf" if x != x else 2.0 ** -22 for x in struct.unpack("<1000f", d)]), P(prod=ENG[1], op="linalg.matvec")))
    out["A30 W5 with NaN elements"] = check_lossless("A30 W5 with NaN elements", v)

    # A99 randomized valid rich forms drawn from a few configurations per stream (so that templates form)
    nfz = 0
    for seed in range(8 if QUICK else 30):
        vs = fuzz_stream(random.Random(1000 + seed), 60 if QUICK else 150)
        r = check_lossless(f"A99 fuzz seed {1000 + seed}", vs)
        nfz += r is not None
    out["A99"] = nfz

    # cost summary for the policy-sensitive cases, with generic compression of xf-inline for scale
    print("\n   cost where the workload departs from the benchmark's shape (meta B/value):")
    print(f"     {'workload':36s} {'candidate':>10s} {'xf-inline':>10s} {'inline+lzma':>12s}")
    for k in ("A13 300 producers x 2", "A14 unique external input first", "A14b same inputs, external last", "A18 fully heterogeneous",
              "A19 W6 noise sqrt", "A19 W6 noise jitter", "A20 W1 with k*u*|x|", "A21 constant seed", "A28 two producers, two constants"):
        if out.get(k):
            m, mi, _ = out[k]
            lz = next((x for nm, x in LZ.items() if nm.replace(" model", "").startswith(k)), float("nan"))
            print(f"     {k:36s} {m:10.2f} {mi:10.2f} {lz:12.2f}")
    return out


LZ = {}


def lzma_meta(name, vals):
    import lzma
    raw = b"".join(bytes(v["data"]) for v in vals)
    LZ[name] = (len(lzma.compress(baselines.Inline.encode(vals), preset=9)) - len(lzma.compress(raw, preset=9))) / max(len(vals), 1)


def fuzz_stream(r, n):
    """Random valid rich values: every etype, rank 0-3 with zero dims, affine, all kinds/grans/mtypes, backward,
    non-finite data, inf magnitudes, lineage (in-stream, external, self, duplicate), seeds, verified, evidence."""
    ets = ["f64", "f32", "f16", "bf16", "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64", "trit5"]
    size = {"f64": 8, "f32": 4, "f16": 2, "bf16": 2, "i8": 1, "i16": 2, "i32": 4, "i64": 8, "u8": 1, "u16": 2, "u32": 4, "u64": 8}
    pows = [0.0, "inf"] + [2.0 ** k for k in range(-20, 11)]  # representable in every mtype

    def config():
        et = r.choice(ets)
        dims = [r.choice([0, 1, 2, 3, 5]) for _ in range(r.choice([0, 0, 1, 1, 2, 3]))]
        rep = {"etype": et, "dims": dims}
        if et not in ("f64", "f32", "f16", "bf16") and r.random() < 0.4:
            if r.random() < 0.5 or not dims:
                rep["affine"] = {"stype": r.choice(["f64", "f32", "f16"]), "gran": "tensor", "scales": [r.choice([0.5, -0.0, 3.0])]}
            else:
                blk = [r.choice([1, 2, 3]) for _ in dims]
                g = xf.granule_count("block", dims, blk)
                rep["affine"] = {"stype": "f32", "gran": "block", "block": blk, "scales": [r.choice([0.25, -0.0, 2.0]) for _ in range(g)]}
        back = r.random() < 0.08
        kind = r.choice(["abs", "prob.abs"]) if back else r.choice(["exact", "unknown", "abs", "rel", "prob.abs", "prob.rel", "dist.moments"])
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
        pv = {"origin": r.choice(xf.ORIGINS), "producer": r.choice(ENG), "op": "linalg.solve" if back else r.choice(["a", "b", "linalg.solve", ""])}
        if r.random() < 0.2:
            pv["verified"] = {"verifier": "dd" * 16, "verdict": r.choice(xf.VERDICTS)}
        mode = r.choice(["const", "data", "random"])
        return rep, sh, pv, mode, r.random() < 0.3, r.random() < 0.4

    cfgs = [config() for _ in range(r.randint(1, 6))]
    out, digs = [], []
    for i in range(n):
        rep, sh, pv, mode, seeded, lineage = r.choice(cfgs)
        et, dims = rep["etype"], rep["dims"]
        ne = xf.elem_count(dims)
        if et == "trit5":
            data = trit5([r.choice([-1, 0, 1]) for _ in range(ne)])
        else:
            data = bytes(r.randrange(256) for _ in range(ne * size[et]))
            if et in ("f64", "f32", "f16") and ne and r.random() < 0.5:  # mostly ordinary floats, raw bytes give NaN/inf/subnormal
                fmt = {"f64": "d", "f32": "f", "f16": "e"}[et]
                data = pack(fmt, [r.uniform(-100, 100) for _ in range(ne)])
        b = {k: (list(x) if isinstance(x, list) else x) for k, x in sh.items()}
        if sh["kind"] not in ("exact", "unknown"):
            g = 2 if sh["sense"] == "backward" else xf.granule_count(sh["gran"], dims, sh.get("block"))
            mt = xf.MTYPE_CODE[sh["mtype"]]

            def mags():
                if mode == "const":
                    return [pows[(i * 0) + 5]] * g
                if mode == "data" and et in ("f64", "f32", "f16", "bf16") and sh["sense"] == "forward" and C._scaled_ok(rep, sh):
                    nus = C._granule_nus(rep, sh, data)
                    return ["inf" if x == math.inf else x for x in C._eval(nus, 0, 2.0 ** -10, 0.0, mt)]
                return [r.choice(pows) for _ in range(g)]
            if sh["kind"] == "dist.moments":
                b["mu"], b["sigma"] = mags(), mags()
            else:
                b["eps"] = mags()
        p = dict(pv)
        if lineage:
            ins = []
            for _ in range(r.randint(0, 3)):
                ins.append(r.choice(digs) if digs and r.random() < 0.7 else r.choice(["ee" * 32, f"{i:064x}"]))
            if ins:
                p["inputs"] = ins
        if seeded:
            p["seed"] = r.choice(["", "01", f"{i:08x}"])
        v = {"repr": {k: (dict(x) if isinstance(x, dict) else list(x) if isinstance(x, list) else x) for k, x in rep.items()},
             "bound": b, "prov": p, "data": data}
        out.append(v)
        digs.append(S.digest(v))
    return out


# =================================================================== section B ==
F64 = {"t": "REPR", "etype": "f64", "dims": []}
PROV = {"t": "PROV", "origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}
ABS = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "tensor", "mtype": "f64"}
SCALED = ("scaled", 0, 2.0 ** -53, 0.0)


def section_b():
    print("\n== B. ambiguity")
    D1 = defs([F64], [(ABS, [SCALED])], [PROV], [(1, 1, 1)])
    x = struct.pack("<d", 3.0)
    pred = 3.0 * 2.0 ** -53

    # B1 a MAGS override equal to the rule's prediction is accepted: TV and TVX+MAGS denote the same value
    s_tv = HELLO + D1 + tv(0, x)
    s_mags = HELLO + D1 + tvx(0, x, [C._enc_mags(0, 1, [pred])])
    s_mexc = HELLO + D1 + tvx(0, x, [C._enc_mexc(0, 1, [0], [pred])])
    a, b = C.decode(s_tv), err_of(C.decode, s_mags)
    same = b is None and S.same(a, C.decode(s_mags))[0]
    say("FINDING" if same else "ok", "B1 redundant MAGS (equal to the rule) is accepted, redundant MEXC is not",
        f"TV {s_tv[-11:].hex()} and TVX+MAGS {s_mags[-26:].hex()} decode identically ({same}); the same override as MEXC gives "
        f"{err_of(C.decode, s_mexc)}. DESIGN 7 calls redundant overrides a malleability channel; codec.py _expand_bound never "
        f"compares MAGS with the rule")

    # B2 how many accepted byte strings denote this one value (with one HELLO+DEFS)
    variants = {"TV": s_tv, "TVX+MAGS(=rule)": s_mags,
                "TVX+NOTE-less GREASE": HELLO + D1 + tvx(0, x, [rec(0x7D, 1, b"")]),
                "inline VALUE": HELLO + D1 + xf.enc_value(S.to_xf_value(C.decode(s_tv)[0]), [])}
    acc = [k for k, s in variants.items() if err_of(C.decode, s) is None and S.same(C.decode(s_tv), C.decode(s))[0]]
    say("NOTE", "B2 accepted encodings of one scalar under one DEFS", f"{acc} (the GREASE one differs only by a skipped child)")

    # B3 NOTE children of VTMPL, MAGS, MEXC, LINKS and SEAL are parsed and dropped: not in any decoded object
    D2 = defs([F64], [(ABS, [SCALED])], [PROV], [])
    vt = with_note(rec(C.VTMPL, 1, uv(1) + uv(1) + uv(1)), "template note")
    body = memoryview(D2)
    _, _, bs, be, _ = xf.read_header(body, 0, len(D2))
    D2n = rec(T["DEFS"], 1, bytes(body[bs:be]) + vt)  # DEFS whose VTMPL carries a NOTE
    mx = with_note(C._enc_mexc(0, 1, [0], [1.0]), "per-value magnitude note")
    ln = with_note(C._enc_links(["ee" * 32]), "lineage note")
    s_notes = HELLO + D2n + tv(0, x) + tvx(0, x, [mx, ln])
    got = C.decode(s_notes)
    import json
    blob = json.dumps([S.normalize(g) for g in got]) + repr(got)
    lost = [t for t in ("template note", "per-value magnitude note", "lineage note") if t not in blob]
    # draft.2 comparison: a NOTE inside INPUTS survives decoding (Appendix A, vector U11)
    d2 = baselines.HELLO.copy()
    d2val = S.to_xf_value(val("f64", [], x, bnd(kind="exact"), P(inputs=["ee" * 32])))
    d2val["prov"]["inputs"]["notes"] = ["lineage note"]
    kept = "lineage note" in json.dumps(xf.decode_stream(xf.encode_stream([baselines.HELLO, d2val])))
    say("FINDING" if lost else "ok", "B3 NOTEs on VTMPL / MEXC / LINKS are silently discarded",
        f"lost {lost}; the same NOTE on draft.2 INPUTS is kept by the reference decoder ({kept}). codec.py discards the result of "
        f"_children(...) in _parse_mags/_parse_mexc/_parse_links/VTMPL/SEAL, so a stream with and without these NOTEs decodes "
        f"identically and Rule 5.2 pass-through of unknown safe-to-ignore children cannot hold for them")

    # B4 FMA differential: a valid stream whose bound magnitude is 2.0 under the normative evaluation
    #    (RN(RN(c*nu)+a)) and 1.0 under a fused multiply-add (Go may fuse x*y+z; GCC defaults to -ffp-contract=fast)
    q = math.nextafter(1.0, 0.0)
    a_ = 2.0 ** -52 + 2.0 ** -104
    r = random.Random(5)
    found = None
    for _ in range(20000):
        nu = 1.0 + r.random()
        c = (Fraction(q) / Fraction(nu))
        cf = float(c)
        for cand in (cf, math.nextafter(cf, 0), math.nextafter(cf, 1)):
            p = Fraction(cand) * Fraction(nu)
            if Fraction(q) - Fraction(2) ** -54 < p <= Fraction(q) - Fraction(2) ** -104:
                found = (cand, nu)
                break
        if found:
            break
    if found:
        c, nu = found
        sh = dict(ABS, mtype="e8")
        D3 = defs([F64], [(sh, [("scaled", 0, c, a_)])], [PROV], [(1, 1, 1)])
        s = HELLO + D3 + tv(0, struct.pack("<d", nu))
        ref = C.decode(s)[0]["bound"]["eps"]
        fused = C._ru_e8(math.fma(c, nu, a_))
        say("FINDING" if ref != [fused] else "ok", "B4 one byte string, two magnitudes: scaled rule under FMA contraction",
            f"stream {s.hex()} : reference decoder eps={ref}; a reader that fuses c*nu+a gets eps=[{fused}] - a bound twice as tight as "
            f"the writer asserted (c={c!r}, nu={nu!r}, a={a_!r}). DESIGN 7 forbids FMA in prose only; no vector pins it")
    # how often fused and unfused differ on f64 magnitudes with a > 0 (W6-like constants)
    c6, a6 = 0.020004, 9.92e-5
    diff = sum(1 for _ in range(100000) if (lambda nu: (c6 * nu) + a6 != math.fma(c6, nu, a6))(abs(f32(r.uniform(-1, 1)))))
    say("NOTE", "B4b fused vs unfused c*nu+a on 100000 f32 |x| (mtype f64, W6-like c, a)", f"{diff} differ ({diff / 1000:.1f}%)")

    # B4c consequence for a sealed stream: a producer passes its model scaled(rn, 0.02, 1e-4) with f64 magnitudes
    #     (DESIGN 9: 'a producer that knows its error model passes the rule directly'); an FMA reader then
    #     rejects the valid sealed stream, and reads different bounds from the unsealed one
    shf = {"kind": "abs", "sense": "forward", "derivation": "modelled", "norm": "max", "gran": "element", "mtype": "f64"}
    D8 = defs([{"t": "REPR", "etype": "f32", "dims": [1000]}], [(shf, [("scaled", 0, 0.02, 1e-4)])], [PROV], [(1, 1, 1)])
    rr = random.Random(9)
    body = HELLO + D8 + b"".join(tv(0, pack("f", [rr.uniform(-1, 1) for _ in range(1000)])) for _ in range(5))
    ref_vals = C.decode(body)
    seal = C._seal_rec(hashlib.sha256(HELLO).digest(), [C._leaf(S.to_xf_value(v)) for v in ref_vals])[1]
    orig = C._eval

    def fused(nus, mode, c, a, mt):
        out = []
        for nu in nus:
            if nu == math.inf:
                out.append(math.inf)
                continue
            z = math.fma(c, nu, a) if a else c * nu
            out.append(C.RU[mt](math.nextafter(z, math.inf) if mode else z))
        return out
    C._eval = fused
    try:
        sealed_code = err_of(C.decode, body + seal)
        fv = C.decode(body)
        w6 = C.encode(W.W6())
        w6_diff = sum(1 for x, y in zip(W.W6(), C.decode(w6)) for p, q in zip(x["bound"]["eps"], y["bound"]["eps"]) if p != q)
    finally:
        C._eval = orig
    nd = sum(1 for x, y in zip(ref_vals, fv) for p, q in zip(x["bound"]["eps"], y["bound"]["eps"]) if p != q)
    say("FINDING" if sealed_code and nd else "ok", "B4c FMA reader on a producer-supplied f64 rule",
        f"sealed stream: {err_of(C.decode, body + seal)} for the reference reader, {sealed_code} for the FMA reader (a valid stream "
        f"rejected); unsealed: {nd}/5000 magnitudes differ, silently. The benchmark's own W6 stream (e8) under FMA: {w6_diff}/100000 differ")

    # B5 MEXC gap coding overflows a 64-bit accumulator: Python rejects, a uint64 reader applies an exception at index 1
    sh = dict(ABS, gran="element", mtype="f32")
    D4 = defs([{"t": "REPR", "etype": "f32", "dims": [8]}], [(sh, [("const", [2.0 ** -20])])], [PROV], [(1, 1, 1)])
    gaps = [3, 2 ** 64 - 3]
    body = uv(0) + uv(2) + uv(2) + b"".join(uv(g) for g in gaps) + struct.pack("<ff", 1.0, 0.5)
    s = HELLO + D4 + tvx(0, b"\x00" * 32, [rec(C.MEXC, 1, body)])
    py = err_of(C.decode, s)
    idx, i = [], -1
    for g in gaps:
        i = (i + 1 + g) % 2 ** 64
        idx.append(i)
    say("FINDING" if py and idx[1] < 8 else "ok", "B5 MEXC index arithmetic is unbounded; a 64-bit reader wraps",
        f"MEXC gaps {gaps}: this reader {py}; uint64 accumulation gives indices {idx} (in range, not increasing), so a C/Go "
        f"reader applies eps[1]=0.5 instead of rejecting. Stream {s.hex()}")

    # B6 error precedence differs from DESIGN 3 (draft.2 4 makes precedence normative)
    D5 = defs([F64], [(ABS, [SCALED])], [PROV], [(0, 1, 1)])  # REPR open, PROV filled
    s = HELLO + D5 + tvx(0, x, [rec(T["REPR_REF"], 1, uv(9)), xf.enc_prov(PROV)])
    got = err_of(C.decode, s)
    say("FINDING" if got != "E_DUPLICATE" else "ok", "B6a slots before reference indices (DESIGN 3 steps 2, 3)",
        f"REPR_REF 9 (undefined) + PROV in a template that fills PROV: code {got}, DESIGN order gives E_DUPLICATE")
    D6 = defs([F64], [(ABS, [SCALED])], [PROV], [(1, 0, 1)])  # bound open
    s = HELLO + D6 + tvx(0, x, [xf.enc_bound(dict(ABS, eps=[1.0])), C._enc_mags(1, 1, [1.0]), C._enc_mags(0, 1, [1.0])])
    got = err_of(C.decode, s)
    say("FINDING" if got != "E_DOMAIN" else "ok", "B6b MAGS with an open bound slot, arrays out of order",
        f"code {got}, DESIGN 3 step 7 lists 'present with an open bound slot' (E_DOMAIN) first")
    BL = dict(ABS, gran="block", block=[2], mtype="f32")
    D7 = defs([{"t": "REPR", "etype": "f32", "dims": [4, 4]}], [(BL, [("explicit",)])], [PROV], [(1, 1, 1)])
    s = HELLO + D7 + tvx(0, b"\x00" * 64, [C._enc_mags(0, 4, [1.0, 2.0])])
    got = err_of(C.decode, s)
    say("FINDING" if got != "E_DOMAIN" else "ok", "B6c MAGS mtype differs and block rank is wrong",
        f"code {got}, DESIGN 3 step 7 checks mtype (E_DOMAIN) before block rank (E_SHAPE)")
    s = HELLO + D1 + tvx(5, x, [C._enc_mags(7, 1, [1.0])])
    got = err_of(C.decode, s)
    say("FINDING" if got != "E_DOMAIN" else "ok", "B6d MAGS arr > 1 is not a parse-time check",
        f"undefined template 5 + MAGS arr 7: code {got}; DESIGN 3 table lists 'arr > 1' among MAGS body checks (E_DOMAIN), "
        f"which run before the TVX cross-checks")

    # B7 empty SEALs can be inserted anywhere
    b = C.encode(W.W1(20))
    rs = records(b)
    h0 = __import__("hashlib").sha256(rs[0]).digest()
    empty = C._seal_rec(h0, [])[1]
    s = rs[0] + empty + b"".join(rs[1:-1])
    say("NOTE", "B7 a SEAL with n = 0 is accepted", f"{err_of(C.decode, s)} (another byte string for the same values; harmless)")


# =================================================================== section C ==
def section_c():
    print("\n== C. context confusion")
    hl = len(HELLO)
    a_vals, b_vals = W.W1(50), W.W4(50)
    # C1 concatenation of two files (second HELLO dropped): draft.2 inline concatenates cleanly
    inl = baselines.Inline.encode(a_vals) + baselines.Inline.encode(b_vals)[len(xf.enc_message(baselines.HELLO, [])):]
    ok_inl = S.same(a_vals + b_vals, baselines.Inline.decode(inl))[0]
    cat = C.encode(a_vals, seal=False) + C.encode(b_vals, seal=False)[hl:]
    try:
        got = C.decode(cat)
        bad = sum(1 for x, y in zip(b_vals, got[50:]) if S.normalize(x) != S.normalize(y))
        res = f"accepted, {bad}/50 of the second file's values decode with the first file's metadata"
    except xf.XFError as e:
        bad, res = None, f"rejected {e.code}"
    say("FINDING" if bad else "NOTE", "C1 cat a.xf b.xf (minus second HELLO), unsealed",
        f"{res}; xf-inline concatenation is exact ({ok_inl}). Templates now carry the bound too, so the failure is silent")
    cat_s = C.encode(a_vals) + C.encode(b_vals)[hl:]
    say("ok" if err_of(C.decode, cat_s) else "FINDING", "C1b same, both sealed", f"{err_of(C.decode, cat_s)}")

    # C2 truncation at the record boundary before the only SEAL: decode() cannot tell
    b = C.encode(a_vals)
    rs = records(b)
    pre = b"".join(rs[:-1])
    v, sealed = C.decode_info(pre)
    say("NOTE", "C2 cut before the final SEAL", f"decode() returns {len(v)} values with no signal; decode_info sealed={sealed}. "
        f"With one SEAL per stream (the encoder's only policy) every value is unconfirmed until the last byte")

    # C3 drop one value from a W2 stream (no SEAL): count later values whose lineage silently changes
    vals = W.W2(1000)
    b = C.encode(vals, seal=False)
    rs = records(b)
    k = 2 + 100  # records: HELLO, DEFS, then one per value
    code = err_of(C.decode, b"".join(rs[:k] + rs[k + 1:]))
    say("NOTE", "C3a one value removed from W2 (relay filter), no SEAL",
        f"{code}: caught only because some later value cites position 0, which now lies before the stream start")
    tr = W.W7(30, 50)
    bt = C.encode(tr, seal=False)
    rt = records(bt)
    j = next(i for i, r in enumerate(rt) if r[0] in (C.TV, C.TVX)) + 10  # the 11th templated iterate
    pos = sum(1 for r in rt[:j] if r[0] in (C.TV, C.TVX, T["VALUE"]))
    got = C.decode(b"".join(rt[:j] + rt[j + 1:]))
    exp = tr[:pos] + tr[pos + 1:]
    changed = sum(1 for x, y in zip(exp, got) if x["prov"].get("inputs") != y["prov"].get("inputs"))
    say("FINDING" if changed else "ok", "C3b one iterate removed from a W7 trace, no SEAL",
        f"accepted; {changed}/{len(exp)} iterates silently cite a different predecessor (the iterate after the gap now cites "
        f"the digest of the one before the gap, as if it had been computed from it). With digest INPUTS (draft.2) no other "
        f"value changes")

    # C4 a duplicated record (retransmission) shifts every later back-reference
    got = C.decode(b"".join(rs[:k] + [rs[k]] + rs[k:]))
    exp = vals[:101] + vals[100:]
    changed = sum(1 for x, y in zip(exp, got) if x["prov"].get("inputs") != y["prov"].get("inputs"))
    say("FINDING" if changed else "ok", "C4 one record duplicated (at-least-once transport), no SEAL",
        f"{changed}/{len(exp)} values cite different inputs, silently")

    # C5 the SEAL is optional: stripping it leaves a valid stream
    b = C.encode(W.W2(200))
    rs = records(b)
    say("NOTE", "C5 SEAL stripped", f"{err_of(C.decode, b''.join(rs[:-1]))} (None = accepted); nothing in the stream says a seal was due")


# =================================================================== section D ==
def section_d():
    print("\n== D. resource exhaustion")
    sh = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "element", "mtype": "e8"}
    D = defs([{"t": "REPR", "etype": "f32", "dims": [2]}], [(sh, [("explicit",)])], [PROV], [(1, 1, 1)])
    # D1 MAGS pack decoding is quadratic, and runs before the count is compared with the granules
    times = []
    for nb in ((4000, 8000, 16000) if QUICK else (8000, 16000, 32000)):
        n = nb * 8
        payload = bytes([1]) * nb  # width 1: fields 1,0,0,0,0,0,0,0 ... no: 0x01 sets field 0 only -> fields alternate
        payload = bytes([0b10101010]) * nb
        mags = rec(C.MAGS, 1, uv(0) + uv(4) + uv(n) + uv(2) + bytes([100, 1]) + payload)
        s = HELLO + D + tvx(0, b"\x00" * 8, [mags])
        t0 = time.perf_counter()
        code = err_of(C.decode, s)
        times.append((len(s), time.perf_counter() - t0, code))
    rate = [t / l * 1e6 for l, t, _ in times]
    say("FINDING" if times[-1][1] > 3 * times[-2][1] else "NOTE", "D1 MAGS pack: decode time vs stream size (rejected E_SHAPE at the end)",
        "; ".join(f"{l} B -> {t:.2f}s {c}" for l, t, c in times) + f"; us per byte {[round(x, 1) for x in rate]} "
        f"(quadratic: _parse_mags shifts a len-n big integer n times; DESIGN 7 says expansion is linear)")

    # D2 amplification: dist.moments on trit5, element granularity, f64 const rules: 10 magnitudes (80 B) per data byte
    nbytes = 4000 if QUICK else 20000
    n = nbytes * 5
    shd = {"kind": "dist.moments", "sense": "forward", "derivation": "modelled", "norm": "max", "gran": "element", "mtype": "f64",
           "family": "gaussian", "corr": "independent"}
    D2 = defs([{"t": "REPR", "etype": "trit5", "dims": [n]}], [(shd, [("const", [0.125]), ("const", [0.25])])], [PROV], [(1, 1, 1)])
    s = HELLO + D2 + tv(0, bytes([121]) * nbytes)  # 121 = five zero trits
    tracemalloc.start()
    t0 = time.perf_counter()
    got = C.decode(s)
    dt = time.perf_counter() - t0
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    expanded = len(xf.enc_value(S.to_xf_value(got[0]), []))
    say("FINDING", "D2 expansion ratio: one TV of trit5 data with dist.moments const rules",
        f"stream {len(s)} B -> canonical expanded VALUE {expanded} B ({expanded / len(s):.0f}x), decode {dt:.2f}s, peak {peak / 1e6:.0f} MB "
        f"({peak / len(s):.0f} B of memory per stream byte). DESIGN 7 bounds it at '5 magnitudes, 40 B as binary64, per data byte'; "
        f"dist.moments has two arrays: {2 * n // nbytes} magnitudes, {16 * n // nbytes} B per data byte. SEAL and DIGEST checks hash the expanded form")

    # D3 the decoder hashes every expanded value for SEAL leaves even when the stream has no SEAL
    vals = W.W8()
    b = C.encode(vals, seal=False)
    t0 = time.perf_counter(); C.decode(b); t1 = time.perf_counter() - t0
    t0 = time.perf_counter(); baselines.Inline.decode(baselines.Inline.encode(vals)); t2 = time.perf_counter() - t0
    say("NOTE", "D3 W8 unsealed: decode time candidate vs xf-inline", f"{t1:.3f}s vs {t2:.3f}s (re-encode + parse + SHA-256 leaf per value)")


# =================================================================== section E ==
def section_e(a_out):
    print("\n== E. claims checked against the code")
    # E1 'every reference points backward, so a prefix ending at a record boundary is a valid stream'
    b = C.encode(W.W2(300))
    rs = records(b)
    bad = [k for k in range(1, len(rs) + 1) if err_of(C.decode, b"".join(rs[:k]))]
    say("ok" if not bad else "FINDING", "E1 every record-boundary prefix of a W2 stream decodes", f"failures at {bad[:5]}")
    # E2 'TVX is rejected if it has no children' holds, but a TVX whose only child is a redundant MAGS is accepted (see B1)
    # E3 W6 '19.5 B': depends on the noise model being exactly c*|x|+a rounded to e8 (A19 shows the cost otherwise)
    for k in ("A19 W6 noise sqrt", "A19 W6 noise jitter"):
        if a_out.get(k):
            say("NOTE", f"E3 {k}", f"{a_out[k][0]:.1f} B/value vs 19.5 on W6 (xf-inline {a_out[k][1]:.1f})")


def main():
    a = section_a()
    section_b()
    section_c()
    section_d()
    section_e(a)
    print(f"\n{len(LOSSY)} lossy workload(s): {LOSSY}")
    print(f"{len(FINDINGS)} finding line(s)")
    sys.exit(1 if LOSSY else 0)


if __name__ == "__main__":
    main()
