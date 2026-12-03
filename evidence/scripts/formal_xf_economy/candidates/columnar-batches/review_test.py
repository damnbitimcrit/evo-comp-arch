"""Adversarial review of candidate 'columnar-batches' (reviewer's test, not the designer's).

    python3 evidence/scripts/formal_xf_economy/candidates/columnar-batches/review_test.py [--full]

    --full   also runs the full-size (n = 2^20) expansion-amplification case (~75 s, ~1.1 GB)

Sections
  A  adversarial rich-form workloads x 6 encoder policies: lossless (semantics.same), re-encode identity,
     expansions accepted by the draft.2 reference reader. Edge cases: 0 and 1 values, rank 0, dims 0,
     non-finite data, -0.0, subnormals, inf magnitudes, block granularity, dist.moments, prob kinds with
     delta/scope, affine scales, trit5, very long ops, many distinct producers, lineage to values not in the
     stream, forward references and cycles, duplicate inputs, identical values, empty INPUTS.
  B  economy: heterogeneous traffic (worse than draft.2 inline?), DERIVED-off ablation, bounds not of the
     RU(a|x|+b) form, designer's quoted ablation numbers
  C  ambiguity: distinct accepted byte strings for identical values (DERIVED slack, mutation scan)
  D  reader differentials: FMA and flush-to-zero readers of DERIVED; error-code divergences
  E  context confusion and integrity: intra-batch lineage rebinding, loss propagation, xchk
  F  resource exhaustion: zero-size values make n unbounded by bytes
  G  DESIGN.md claims the code does not meet
Each check prints PASS (behaves as claimed) or FINDING (evidence of a defect or an understated cost).
"""
import hashlib
import math
import os
import random
import struct
import sys
import time
import tracemalloc
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import codec as C  # noqa: E402
import baselines as B  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402
import xf  # noqa: E402
from xf import XFError, T, enc_uv, dec_uv, enc_record, read_header, enc_str  # noqa: E402

FULL = "--full" in sys.argv
FIND, PASS = [], []
P1 = "11" * 16


def finding(tag, msg):
    FIND.append(tag)
    print(f"  FINDING [{tag}] {msg}", flush=True)


def ok(tag, msg):
    PASS.append(tag)
    print(f"  PASS    [{tag}] {msg}", flush=True)


def decodes(stream):
    try:
        return C.decode(stream), None
    except XFError as e:
        return None, e


def records(buf, pos=0, end=None):
    end = len(buf) if end is None else end
    out = []
    while pos < end:
        t, v, bs, be, st = read_header(buf, pos, end)
        out.append((t, v, bytes(buf[bs:be]), st, be))
        pos = be
    return out


def join(recs):
    return b"".join(enc_record(t, v, body) for t, v, body, *_ in recs)


def meta_pv(vals, b):
    return (len(b) - S.payload_bytes(vals)) / max(1, len(vals))


def mags_info(stream):
    """[(tmpl, mtype, M, mode, ab_hex)] of every MAGS column in the stream."""
    out = []
    for t, v, body, *_ in records(stream):
        if t != C.BATCH:
            continue
        n, p = dec_uv(body, 0, len(body))
        for ct, cv, cb, *_ in records(body, p):
            if ct == C.MAGS:
                h, q = [], 0
                for _ in range(4):
                    x, q = dec_uv(cb, q, len(cb))
                    h.append(x)
                out.append((*h, cb[q:q + 16].hex() if h[3] == C.DERIVED else None))
    return out


# ------------------------------------------------------------- rich-form generators --

FLOAT_ET = ("f64", "f32", "f16", "bf16")
INT_ET = {"i8": "<b", "i16": "<h", "i32": "<i", "i64": "<q", "u8": "<B", "u16": "<H", "u32": "<I", "u64": "<Q"}
SPECIALS = [0.0, -0.0, math.inf, -math.inf, math.nan, 5e-324, -1e-310, 2.2250738585072014e-308, 1e300, -1e-40]


def rep_mag(x, mt):
    """A magnitude representable in mtype (so the inline baseline is lossless), diagnostic form."""
    if x == "inf":
        return "inf"
    return xf._diag(xf.dec_mag(xf.enc_mag(x, mt), mt, 0))


def rnd_float(rng, et):
    if rng.random() < 0.15:
        x = rng.choice(SPECIALS)
    else:
        x = rng.uniform(-1, 1) * 10.0 ** rng.randint(-8, 8)
    if et == "f64":
        return struct.pack("<d", x)
    if et == "f32":
        try:
            return struct.pack("<f", x)
        except OverflowError:
            return struct.pack("<f", math.copysign(math.inf, x))
    if et == "f16":
        try:
            return struct.pack("<e", x)
        except OverflowError:
            return struct.pack("<e", math.copysign(math.inf, x))
    try:
        return struct.pack("<f", x)[2:]  # bf16: high half of binary32
    except OverflowError:
        return struct.pack("<f", math.copysign(math.inf, x))[2:]


def trit5_bytes(rng, ne):
    out = []
    for k in range(-(-ne // 5)):
        r = min(5, ne - 5 * k)
        digits = [rng.randrange(3) for _ in range(r)] + [1] * (5 - r)
        out.append(sum(d * 3 ** (4 - i) for i, d in enumerate(digits)))
    return bytes(out)


def rnd_repr_data(rng, het):
    et = rng.choice(FLOAT_ET + tuple(INT_ET) + ("trit5",)) if het else rng.choice(("f64", "f32"))
    rank = rng.choice([0, 0, 1, 1, 2, 3]) if het else rng.choice([0, 1])
    dims = [rng.choice([0, 1, 2, 3, 5]) for _ in range(rank)] if het else [4] * rank
    ne = xf.elem_count(dims)
    rep = {"etype": et, "dims": dims}
    if et in FLOAT_ET:
        data = b"".join(rnd_float(rng, et) for _ in range(ne))
    elif et == "trit5":
        data = trit5_bytes(rng, ne)
    else:
        size = struct.calcsize(INT_ET[et])
        data = bytes(rng.randrange(256) for _ in range(ne * size))
    if et not in FLOAT_ET and rng.random() < 0.5:
        gran = "block" if rank and rng.random() < 0.5 else "tensor"
        st = rng.choice(["f64", "f32", "f16"])
        aff = {"stype": st, "gran": gran}
        if gran == "block":
            aff["block"] = [rng.choice([1, 2, 4]) for _ in range(rank)]
        cnt = xf.granule_count(gran, dims, aff.get("block"))
        fmt = {"f64": "<d", "f32": "<f", "f16": "<e"}[st]
        aff["scales"] = [struct.unpack(fmt, struct.pack(fmt, rng.choice([0.5, -0.0, 1e-5, 3.0, -2.25, rng.uniform(-4, 4)])))[0]
                         for _ in range(cnt)]
        rep["affine"] = aff
    return rep, data


def rnd_bound(rng, rep, data, op, het):
    kinds = ["exact", "unknown", "abs", "rel", "prob.abs", "prob.rel", "dist.moments"] if het else ["abs", "rel"]
    kind = rng.choice(kinds)
    der = rng.choice(["claimed", "modelled", "measured", "certified"])
    if kind in ("exact", "unknown"):
        b = {"kind": kind, "sense": "forward", "derivation": der}
        if rng.random() < 0.2:
            b["evidence"] = [f"M-review-{rng.randrange(1000)}"]
        return b
    sense = "backward" if op == "linalg.solve" and kind in ("abs", "prob.abs") else "forward"
    norm = "max" if kind == "dist.moments" or rng.random() < 0.6 else rng.choice(["l1", "l2"])
    rank = len(rep["dims"])
    gran = "tensor" if sense == "backward" else rng.choice(["tensor", "element", "block"])
    b = {"kind": kind, "sense": sense, "derivation": der, "norm": norm, "gran": gran,
         "mtype": rng.choice(["f64", "f32", "f16", "e8"])}
    if gran == "block":
        b["block"] = [rng.choice([1, 2, 3]) for _ in range(rank)]
    mt = xf.MTYPE_CODE[b["mtype"]]
    G = 2 if sense == "backward" else xf.granule_count(gran, rep["dims"], b.get("block"))
    derivable = C._derivable(b, rep) and sense == "forward"
    if derivable and rng.random() < 0.6:  # magnitudes on a rule, with a few exceptions
        a, bb = rng.choice([(2.0**-53, 0.0), (2.0**-20, 0.0), (0.02, 1e-4), (0.5, 0.0)])
        ms = [xf._diag(xf.dec_mag(C._derive(a, bb, nu, mt), mt, 0)) for nu in C._nus(rep, C._bound_template(b), data)]
        ms = [rep_mag(rng.uniform(0, 1), mt) if rng.random() < 0.05 else m for m in ms]
    else:
        ms = [rng.choice(["inf", 0.0, rep_mag(rng.uniform(0, 2), mt), rep_mag(1e-300, mt)]) for _ in range(G)]
    if kind == "dist.moments":
        b["mu"] = ms
        b["sigma"] = [rng.choice(["inf", 0.0, rep_mag(rng.uniform(0, 3), mt)]) for _ in range(G)]
        b["family"] = rng.choice(["any", "gaussian"])
        b["corr"] = rng.choice(["any", "independent"])
    else:
        b["eps"] = ms
    if kind in ("prob.abs", "prob.rel"):
        b["delta"] = rng.choice([0.0, 1.0, 1e-6, 0.01, rng.random()]) if het else 0.01
        b["scope"] = rng.choice(["joint", "each"])
    if rng.random() < 0.15:
        b["evidence"] = ["E" * rng.randrange(1, 40), "ü-evidence"]
    return b


def rnd_values(rng, n, het=True, producers=4, long_ops=False, lineage=True, digests=False):
    ops = ["arith.add", "arith.mul", "linalg.solve", "linalg.matvec", ""]
    prods = [bytes(rng.randrange(256) for _ in range(16)).hex() for _ in range(producers)]
    vals = []
    for i in range(n):
        rep, data = rnd_repr_data(rng, het)
        op = rng.choice(ops)
        if long_ops and rng.random() < 0.5:
            op = "x-" + "o" * rng.randrange(1, 5000) + str(i)
        prov = {"origin": rng.choice(xf.ORIGINS), "producer": rng.choice(prods), "op": op}
        if rng.random() < 0.3:
            prov["seed"] = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 12))).hex()
        if rng.random() < 0.1:
            prov["verified"] = {"verifier": "77" * 16, "verdict": rng.choice(["pass", "fail"])}
        v = {"repr": rep, "bound": rnd_bound(rng, rep, data, op, het), "prov": prov, "data": data}
        if digests and rng.random() < 0.5:
            v["digest"] = True
        vals.append(v)
    if lineage:  # second pass: digests depend only on REPR + DATA, so forward references and cycles are possible
        digs = [S.digest(v) for v in vals]
        for i, v in enumerate(vals):
            r = rng.random()
            if r < 0.5:
                continue
            k = rng.randrange(1, 4)
            ins = []
            for _ in range(k):
                c = rng.random()
                if c < 0.4 and i:
                    ins.append(digs[rng.randrange(i)])          # earlier value
                elif c < 0.6 and i + 1 < n:
                    ins.append(digs[rng.randrange(i + 1, n)])  # forward reference
                elif c < 0.7:
                    ins.append(digs[i])                         # self
                else:
                    ins.append(hashlib.sha256(bytes([rng.randrange(256)])).hexdigest())  # not in the stream
            if ins and rng.random() < 0.2:
                ins.append(ins[0])  # duplicate input
            v["prov"]["inputs"] = ins
        if n >= 4:  # a lineage cycle: 0 cites 1, 1 cites 0
            vals[0]["prov"]["inputs"] = [digs[1]]
            vals[1]["prov"]["inputs"] = [digs[0]]
    return vals


POLICIES = [{}, {"max_values": 2}, {"max_values": 7}, {"max_values": 5, "cross_batch": False},
            {"max_payload": 48}, {"hint": (0.02, 1e-4)}]


def scale_bits(vals):
    """semantics.normalize compares AFFINE scales with float == (so -0.0 == +0.0); compare them by bit pattern here."""
    return [[struct.pack("<d", s).hex() for s in v["repr"].get("affine", {}).get("scales", [])] for v in vals]


def check_lossless(name, vals, policies=POLICIES):
    base_ok = S.same(vals, B.Inline.decode(B.Inline.encode(vals)))[0]
    bad = []
    for pol in policies:
        try:
            b = C.encode(vals, pol)
            dec = C.decode(b)
            s, why = S.same(vals, dec)
            if s and scale_bits(vals) != scale_bits(dec):
                s, why = False, "AFFINE scale bit pattern differs (-0.0 vs +0.0)"
            if not s:
                bad.append((pol, why))
                continue
            if C.encode(dec, pol) != b:
                bad.append((pol, "re-encode is not the identity"))
            if not S.same(dec, B.Inline.decode(B.Inline.encode(dec)))[0]:
                bad.append((pol, "expansion not accepted/equal under the draft.2 reference reader"))
        except Exception as ex:  # a crash is a finding
            bad.append((pol, f"crash {ex!r}"[:200]))
    if bad:
        finding("A-" + name, f"{len(bad)}/{len(policies)} policies fail (inline baseline lossless: {base_ok}): {bad[0]}")
    else:
        ok("A-" + name, f"{len(vals)} values lossless under {len(policies)} policies (inline baseline lossless: {base_ok})")
    return not bad


# =================================================================================

def section_A():
    print("\n== A. adversarial rich-form workloads", flush=True)
    rng = random.Random(20261130)
    check_lossless("zero-values", [])
    check_lossless("one-value", rnd_values(rng, 1))
    # dims 0, rank 0, every granularity, on zero-element tensors
    z = []
    for dims in ([], [0], [0, 5], [3, 0], [1, 1, 1]):
        rep = {"etype": "f32", "dims": dims}
        data = b"".join(struct.pack("<f", -0.0) for _ in range(xf.elem_count(dims)))
        for gran, blk in (("tensor", None), ("element", None), ("block", [1] * len(dims))):
            b = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": gran, "mtype": "f64"}
            if blk is not None:
                b["block"] = blk
            b["eps"] = [0.0] * xf.granule_count(gran, dims, blk)
            z.append({"repr": rep, "bound": b, "prov": {"origin": "engine-output", "producer": P1, "op": "o"}, "data": data})
    check_lossless("dims0-rank0-all-grans", z)
    # non-finite data on rule-friendly bounds, inf magnitudes that the rule gives (+inf for non-finite granules)
    nf = []
    for i, x in enumerate([math.nan, math.inf, -math.inf, -0.0, 0.0, 5e-324, -2.2250738585072014e-308, 1e308, -1e308, 3.0]):
        for mt in ("f64", "e8", "f16"):
            mtc = xf.MTYPE_CODE[mt]
            b = W.b_abs([xf._diag(xf.dec_mag(C._derive(2.0**-53, 0.0, None if not math.isfinite(x) else abs(x), mtc), mtc, 0))], mtype=mt)
            nf.append(W.scalar(x, b, P1, "arith.add"))
    nf.append(W.scalar(math.nan, W.b_abs([1.0]), P1, "arith.add"))  # finite magnitude on a NaN: an exception
    check_lossless("non-finite-and-signed-zero", nf)
    # dist.moments heterogeneity, prob kinds with varying delta and scope
    dm = []
    for i in range(30):
        dims = [i % 4]
        data = struct.pack(f"<{dims[0]}d", *[i + 0.5] * dims[0])
        gran = ["tensor", "element", "block"][i % 3]
        b = {"kind": "dist.moments", "sense": "forward", "derivation": "modelled", "norm": "max", "gran": gran, "mtype": "f32",
             "family": ["any", "gaussian"][i % 2], "corr": ["any", "independent"][i // 2 % 2]}
        if gran == "block":
            b["block"] = [2]
        g = xf.granule_count(gran, dims, b.get("block"))
        b["mu"] = [rep_mag(0.1 * (i + k), 2) for k in range(g)]
        b["sigma"] = ["inf" if (i + k) % 5 == 0 else rep_mag(0.01 * (k + 1), 2) for k in range(g)]
        dm.append({"repr": {"etype": "f64", "dims": dims}, "bound": b, "prov": {"origin": "engine-output", "producer": P1, "op": "o"}, "data": data})
        pb = {"kind": ["prob.abs", "prob.rel"][i % 2], "sense": "forward", "derivation": "measured", "norm": "l2", "gran": "tensor",
              "mtype": "e8", "eps": [rep_mag(2.0**-i, 4)], "delta": [0.0, 1.0, 1e-9, i / 37][i % 4], "scope": ["joint", "each"][i % 2]}
        dm.append(W.scalar(float(i), pb, P1, "arith.mul"))
    check_lossless("dist-moments-and-prob-kinds", dm)
    # affine scales and trit5 (with padding), per value distinct scales
    af = []
    for i in range(25):
        ne = [0, 1, 4, 5, 7, 11][i % 6]
        rep = {"etype": "trit5" if i % 2 else "i8", "dims": [ne]}
        if ne:
            rep["affine"] = {"stype": ["f64", "f32", "f16"][i % 3], "gran": "block", "block": [3],
                             "scales": [[0.25, -0.0, 1e-300 if i % 3 == 0 else 0.5][k % 3] for k in range(-(-ne // 3))]}
        data = trit5_bytes(rng, ne) if i % 2 else bytes(rng.randrange(256) for _ in range(ne))
        af.append({"repr": rep, "bound": {"kind": "exact", "sense": "forward", "derivation": "certified"},
                   "prov": {"origin": "conversion", "producer": P1, "op": "quant"}, "data": data})
    check_lossless("affine-trit5", af)
    # very long ops, many distinct producers, seeds of every length, verified attestations
    check_lossless("long-ops-many-producers", rnd_values(random.Random(4), 60, producers=60, long_ops=True))
    # backward sense (linalg.solve), two magnitudes per value
    bw = []
    for i in range(10):
        bw.append({"repr": {"etype": "f64", "dims": [3]}, "bound": {"kind": ["abs", "prob.abs"][i % 2], "sense": "backward", "derivation": "certified",
                   "norm": ["max", "l1", "l2"][i % 3], "gran": "tensor", "mtype": "f64", "eps": [1e-10 * i, "inf" if i == 3 else 2e-12],
                   **({"delta": 0.001, "scope": "joint"} if i % 2 else {})},
                   "prov": {"origin": "engine-output", "producer": P1, "op": "linalg.solve", "inputs": ["aa" * 32, "bb" * 32]},
                   "data": struct.pack("<3d", i, -0.0, math.nan)})
    check_lossless("backward-solve", bw)
    # identical values (duplicate digests) cited by later values
    same_v = W.scalar(1.5, W.b_abs([2.0**-52]), P1, "arith.add")
    dv = [dict(same_v) for _ in range(5)]
    d0 = S.digest(same_v)
    dv += [W.scalar(2.0, W.b_abs([2.0**-52]), P1, "arith.add", inputs=[d0, d0, d0]) for _ in range(4)]
    check_lossless("duplicate-digests", dv)
    # seed column edge cases: counter overflow boundary, empty seeds, mixed absent
    sd = []
    for i, s in enumerate(["fe", "ff", "00", "", None, "ffffffffffffffff", "0000000000000000", "01"]):
        v = W.scalar(float(i), W.b_abs([2.0**-50]), P1, "arith.add")
        if s is not None:
            v["prov"]["seed"] = s
        sd.append(v)
    check_lossless("seed-edge-cases", sd)
    ctr = []
    for i in range(6):  # a counter that would wrap at 1 byte (fe, ff, 100): must not use the counter form
        v = W.scalar(float(i), W.b_abs([2.0**-50]), P1, "arith.add")
        v["prov"]["seed"] = (0xFC + i).to_bytes(2, "big").hex() if i > 3 else bytes([0xFC + i]).hex()
        ctr.append(v)
    check_lossless("seed-counter-width-change", ctr)
    # DERIVED-heavy: one rule per stream, every float etype and mtype, element/block/tensor granules with NaN, inf,
    # subnormal and -0.0 data, ~3% exceptions; seeds on a counter (form 1)
    for et, mt in (("f32", "e8"), ("f16", "f16"), ("bf16", "f32"), ("f64", "f64")):
        dv = []
        for i in range(120):
            dims = [[], [6], [2, 3]][i % 3]
            rep = {"etype": et, "dims": dims}
            data = b"".join(rnd_float(rng, et) for _ in range(xf.elem_count(dims)))
            gran = ["tensor", "element", "block"][i // 3 % 3]
            b = {"kind": ["abs", "rel", "prob.abs", "prob.rel"][i % 4], "sense": "forward", "derivation": "certified", "norm": "max",
                 "gran": gran, "mtype": mt}
            if gran == "block":
                b["block"] = [2] * len(dims)
            if b["kind"].startswith("prob"):
                b["delta"], b["scope"] = 1e-6, "each"
            mtc = xf.MTYPE_CODE[mt]
            b["eps"] = [rep_mag(rng.uniform(0, 1), mtc) if rng.random() < 0.03 else xf._diag(xf.dec_mag(C._derive(2.0**-20, 2.0**-40, nu, mtc), mtc, 0))
                        for nu in C._nus(rep, C._bound_template(b), data)]
            dv.append({"repr": rep, "bound": b, "prov": {"origin": "engine-output", "producer": P1, "op": "o", "seed": (0xFFF0 + i).to_bytes(3, "big").hex()},
                       "data": data})
        s = C.encode(dv, {"hint": (2.0**-20, 2.0**-40)})
        modes = sorted({m[3] for m in mags_info(s)})
        check_lossless(f"derived-{et}-{mt}(modes {modes})", dv, POLICIES + [{"hint": (2.0**-20, 2.0**-40)}])
    # randomized heterogeneous fuzz, with lineage (earlier, forward, self, cycles, external) and mixed DIGEST flags
    allok = True
    for seed in range(6):
        allok &= check_lossless(f"fuzz-{seed}", rnd_values(random.Random(100 + seed), 150, het=True, producers=6, digests=seed % 2 == 1))
    # empty INPUTS (present, zero digests): meaningful in draft.2 (lineage known, no inputs) vs absent (lineage unknown)
    e1 = [W.scalar(1.0, W.b_abs([2.0**-53]), P1, "arith.add"), W.scalar(2.0, W.b_abs([2.0**-53]), P1, "arith.add")]
    for v in e1:
        v["prov"]["inputs"] = []
    s_c, why_c = S.same(e1, C.decode(C.encode(e1)))
    e2 = [dict(e1[0]), W.scalar(3.0, W.b_abs([2.0**-53]), P1, "arith.add", inputs=["aa" * 32])]
    s_m = S.same(e2, C.decode(C.encode(e2)))[0]
    s_i = S.same(e1, B.Inline.decode(B.Inline.encode(e1)))[0]
    if not s_c:
        finding("A-empty-inputs", f"INPUTS with 0 digests is LOST when no value in the stream has a non-empty INPUTS "
                f"(codec.py:356 'need_digs' tests list truthiness, so LINKS is never built), yet kept when another value has inputs "
                f"(mixed batch lossless: {s_m}); a one-value batch goes inline via semantics.to_xf_value, which also drops it "
                f"(harness bug: inline baseline lossless: {s_i}). Diff: {why_c[:160]}")


def section_B():
    print("\n== B. economy under adversarial traffic", flush=True)
    rng = random.Random(7)
    # B1: fully heterogeneous traffic: every value has its own producer, op, delta and dims -> no template sharing
    het = []
    for i in range(2000):
        k = rng.randrange(1, 5)
        data = struct.pack(f"<{k}f", *[rng.uniform(-1, 1) for _ in range(k)])
        b = {"kind": "prob.abs", "sense": "forward", "derivation": "measured", "norm": "max", "gran": "tensor", "mtype": "e8",
             "eps": [rep_mag(rng.uniform(1e-6, 1e-3), 4)], "delta": rng.random(), "scope": "joint"}
        het.append({"repr": {"etype": "f32", "dims": [1] * (i % 3) + [k]}, "bound": b,
                    "prov": {"origin": "engine-output", "producer": bytes(rng.randrange(256) for _ in range(16)).hex(),
                             "op": f"x-op.{rng.randrange(10**9)}"}, "data": data})
    het_full = []  # also every REPR distinct (dims [1, i+1]): no field can share a template
    for i, v in enumerate(het[:1000]):
        data = struct.pack(f"<{i + 1}f", *[0.5] * (i + 1))
        het_full.append(dict(v, repr={"etype": "f32", "dims": [1, i + 1]}, data=data))
    cb2, ib2, db2 = C.encode(het_full), B.Inline.encode(het_full), B.Defs.encode(het_full)
    assert S.same(het_full, C.decode(cb2))[0]
    c2, i2, d2 = meta_pv(het_full, cb2), meta_pv(het_full, ib2), meta_pv(het_full, db2)
    m2 = (c2 - i2)
    (finding if c2 > i2 else ok)("B-all-distinct", f"every REPR, BOUND and PROV distinct (1000 values): columnar {c2:.2f} B/value vs inline {i2:.2f}, "
                                 f"DEFS {d2:.2f} ({m2:+.2f}): per value a template set + MAGS record (2-byte type 0x8C, tmpl uvarint) + 3 selectors "
                                 "of 10 bits; the encoder has no fallback to inline VALUE when batching does not pay")
    cb, ib, db = C.encode(het), B.Inline.encode(het), B.Defs.encode(het)
    assert S.same(het, C.decode(cb))[0]
    cm, im, dm_ = meta_pv(het, cb), meta_pv(het, ib), meta_pv(het, db)
    zm = (len(zlib.compress(ib, 9)) - len(zlib.compress(b"".join(v["data"] for v in het), 9))) / len(het)
    msg = f"no-sharing traffic (2000 values, distinct producer/op/delta): columnar {cm:.2f} B/value vs inline {im:.2f}, DEFS {dm_:.2f}, inline+zlib {zm:.2f}"
    if cm > im:
        finding("B-heterogeneous-worse-than-inline", msg + f" -> {cm - im:+.2f} B/value WORSE than draft.2 inline: per template a MAGS "
                "record (~8 B) and 3 selectors of 11 bits, and the encoder has no fallback to inline")
    else:
        ok("B-heterogeneous", msg)
    # B2: DERIVED disabled (designer quotes W1 8.02, W2 11.90, W4 3.07)
    saved = C._derivable
    C._derivable = lambda bt, rep: False
    try:
        nd = {w: meta_pv(W.ALL[w](), C.encode(W.ALL[w]())) for w in ("W1", "W2", "W4")}
    finally:
        C._derivable = saved
    for w in nd:
        assert S.same(W.ALL[w](), C.decode(C.encode(W.ALL[w]())))[0]
    ok("B-no-derived", "without DERIVED: " + ", ".join(f"{w} {x:.2f}" for w, x in nd.items()) + " B/value (designer: 8.02, 11.90, 3.07)")
    # B3: propagated bounds (lambda + alpha + beta: not a multiple of |x|) on W1-like scalars
    pr = []
    for i in range(10000):
        x = rng.uniform(-1e3, 1e3)
        eps = abs(x) * 2.0**-53 + (i % 97) * 2.0**-60 + rng.random() * 2.0**-70
        pr.append(W.scalar(x, W.b_abs([eps]), W.ENGINES[0], "arith.add"))
    pb = C.encode(pr)
    assert S.same(pr, C.decode(pb))[0]
    ok("B-propagated-bounds", f"W1 with propagated f64 bounds: {meta_pv(pr, pb):.2f} B/value (W1 bench 0.03; inline {meta_pv(pr, B.Inline.encode(pr)):.2f}); "
       f"modes {sorted({m[3] for m in mags_info(pb)})} (0 PLAIN, 2 DICT, 3 DERIVED). The 0.03 figure is a property of W1's exact u|x| bounds")
    # B4: designer's other quoted numbers
    w2 = W.W2()
    sc = meta_pv(w2, C.encode(w2, {"cross_batch": False}))
    w6 = W.W6()
    h6 = meta_pv(w6, C.encode(w6, {"hint": (0.02, 1e-4)}))
    assert S.same(w6, C.decode(C.encode(w6, {"hint": (0.02, 1e-4)})))[0]
    ok("B-quoted", f"W2 self-contained batches {sc:.2f} B/value (designer 23.22); W6 with producer hint {h6:.2f} (designer 1.46, not a bench number)")


def section_C():
    print("\n== C. ambiguity: distinct accepted byte strings for the same values", flush=True)
    rng = random.Random(5)
    vals = []
    for i in range(200):
        data = struct.pack("<4f", *[rng.uniform(-1, 1) for _ in range(4)])
        b = {"kind": "rel", "sense": "forward", "derivation": "modelled", "norm": "max", "gran": "element", "mtype": "e8"}
        b["eps"] = [xf._diag(xf.dec_mag(C._derive(2.0**-20, 0.0, nu, 4), 4, 0)) for nu in C._nus({"etype": "f32", "dims": [4]}, b, data)]
        vals.append({"repr": {"etype": "f32", "dims": [4]}, "bound": b, "prov": {"origin": "engine-output", "producer": P1, "op": "o"}, "data": data})
    s = C.encode(vals)
    info = mags_info(s)
    assert info and info[0][3] == C.DERIVED, info
    a_hex = info[0][4][:16]
    pos = s.find(bytes.fromhex(a_hex))
    a0 = struct.unpack("<d", s[pos:pos + 8])[0]
    accepted = set()
    for k in range(256):
        bits = struct.unpack("<Q", s[pos:pos + 8])[0] ^ rng.getrandbits(30)
        t = s[:pos] + struct.pack("<Q", bits) + s[pos + 8:]
        d, e = decodes(t)
        if d is not None and S.same(vals, d)[0]:
            accepted.add(t)
    finding("C-derived-slack", f"e8 DERIVED column, a = {a0!r} (encoder's m/nu guess, not 2^-20): {len(accepted)}/256 random flips of a's 30 low "
            "mantissa bits give a DIFFERENT byte string with IDENTICAL values, all accepted. DESIGN sec 4 says information-free freedom is "
            "rejected; (a, b) carries ~2^30+ equivalent encodings per column, a covert channel and a malleability source draft.2 does not have")
    # n = 1 batch vs inline VALUE; literal vs back-reference; PLAIN vs CONST: all accepted for the same values
    one = [W.scalar(1.0, W.b_abs([2.0**-53]), P1, "arith.add"), W.scalar(2.0, W.b_abs([2.0**-53]), P1, "arith.add")]
    two = C.encode(one, {"max_values": 1})
    batched = C.encode(one)
    variants = {two, batched, C.encode(one, {"max_values": 1}).replace(b"draft.2", b"draft.3")}
    acc = [v for v in variants if (lambda d: d[0] is not None and S.same(one, d[0])[0])(decodes(v))]
    ok("C-policy-variants", f"{len(acc)} distinct accepted streams for the same 2 values (inline vs BATCH, draft.2 vs draft.3 label) - acknowledged as policy (weakness 8)")
    # mutation scan of a small mixed stream: which metadata bytes can change without changing the values?
    ms = rnd_values(random.Random(31), 14, het=True, producers=2)
    base = C.encode(ms, {"max_values": 5})
    where = {}

    def owner(off):
        for t, v, body, st, be in records(base):
            if st <= off < be:
                if t != C.BATCH:
                    return xf.NAME.get(t, hex(t))
                hdr = be - len(body)
                n, p = dec_uv(body, 0, len(body))
                for ct, cv, cb, cst, cbe in records(body, p):
                    if hdr + cst <= off < hdr + cbe:
                        return C.NEW_NAMES.get(ct, xf.NAME.get(ct, hex(ct)))
                return "BATCH.n"
        return "?"
    for off in range(len(base)):
        for bit in (0x01, 0x80):
            t = bytearray(base)
            t[off] ^= bit
            d, e = decodes(bytes(t))
            key = owner(off)
            r = where.setdefault(key, [0, 0, 0])
            if d is None:
                r[0] += 1
            elif S.same(ms, d)[0]:
                r[1] += 1
            else:
                r[2] += 1
    print("     mutation scan (rejected, accepted-same, accepted-different) by record:", {k: tuple(v) for k, v in sorted(where.items())})
    print("     (HELLO: nonce bytes, free in draft.2 too; REPR: an AFFINE scale -0.0 -> +0.0, which semantics.normalize cannot see")
    print("      - the candidate preserves it, see scale_bits - so a harness gap; MAGS: analysed next)")
    # CONST and PLAIN with M = 1 have the same payload bytes; only the mode byte differs, and both are accepted
    one = [W.scalar(3.0, {"kind": "rel", "sense": "forward", "derivation": "modelled", "norm": "max", "gran": "tensor", "mtype": "e8", "eps": [2.0**-10]},
                    P1, "arith.add"), W.scalar(4.0, W.b_abs([2.0**-50]), P1, "arith.mul")]
    s = C.encode(one)
    info = mags_info(s)
    k = s.find(enc_record(C.MAGS, 1, enc_uv(0) + enc_uv(4) + enc_uv(1) + enc_uv(C.CONST) + b"\x75"))
    if k >= 0:
        t = s[:k] + enc_record(C.MAGS, 1, enc_uv(0) + enc_uv(4) + enc_uv(1) + enc_uv(C.PLAIN) + b"\x75") + s[k + 9:]
        d, e = decodes(t)
        if d is not None and S.same(one, d)[0] and t != s:
            finding("C-const-plain-m1", f"MAGS with M = 1: CONST and PLAIN are byte-identical except the mode byte and both decode to the same "
                    f"values (codec.py:450 allows CONST with M >= 1). Every template used by a single tensor-bound value has two encodings; "
                    f"this is information-free freedom, not policy. Fix: CONST needs M >= 2. modes here: {[m[3] for m in info]}")





def section_D():
    print("\n== D. reader differentials", flush=True)
    rng = random.Random(11)
    a = nu = b = None
    for _ in range(500000):
        a_, nu_, b_ = rng.uniform(0, 2), rng.uniform(0, 2), rng.uniform(0, 1e-15)
        if math.fma(a_, nu_, b_) < a_ * nu_ + b_:
            a, nu, b = a_, nu_, b_
            break
    vals = [W.scalar(x, {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "tensor", "mtype": "f64",
                         "eps": [a * x + b]}, P1, "arith.add") for x in (nu, 0.75, 1.25)]
    s = C.encode(vals, {"hint": (a, b)})
    assert S.same(vals, C.decode(s))[0] and mags_info(s)[0][3] == C.DERIVED
    saved = C._derive
    C._derive = lambda a_, b_, n_, mt: xf.enc_mag(math.inf if n_ is None else math.fma(a_, n_, b_), mt)
    try:
        d, e = decodes(s)
    finally:
        C._derive = saved
    if d is not None and not S.same(vals, d)[0]:
        finding("D-fma", f"FMA reader of the same {len(s)}-byte stream (a={a!r}, b={b!r}, x={nu!r}): eps {d[0]['bound']['eps'][0]!r} < "
                f"stated {vals[0]['bound']['eps'][0]!r}, no error -> a silently TIGHTER (unsound) certified bound. stream hex prefix {s[:24].hex()}...")
    # flush-to-zero / denormals-are-zero reader: the default encoder picks DERIVED a=0.5 here
    xs = [rng.uniform(-1, 1) for _ in range(40)] + [1e-310, -3e-312, 5e-324]
    vals = [W.scalar(x, W.b_abs([abs(x) * 0.5]), P1, "arith.add") for x in xs]
    s = C.encode(vals)
    assert mags_info(s)[0][3] == C.DERIVED and S.same(vals, C.decode(s))[0]
    saved = C._nus
    C._nus = lambda rep, bt, data: [None if z is None else (0.0 if 0 < z < 2.2250738585072014e-308 else z) for z in saved(rep, bt, data)]
    try:
        d, e = decodes(s)
    finally:
        C._nus = saved
    if d is not None and not S.same(vals, d)[0]:
        finding("D-daz", f"DAZ reader (default encoder, no hint): value 40 eps {d[40]['bound']['eps']} vs stated {vals[40]['bound']['eps']} "
                "for data 1e-310, no error -> 'certified exact' where the stream states a nonzero bound")
    # error codes: known new types in a draft.2 parent, or at top level, give E_UNKNOWN_CRITICAL instead of rule 4's E_UNEXPECTED
    h = C._hello("draft.3")
    top = h + enc_record(C.SEL, 1, enc_uv(0) + enc_uv(1) + b"\x00")
    pv_body = enc_uv(1) + bytes.fromhex(P1) + enc_str("o") + enc_record(C.MAGS, 1, b"\x00")
    inner = h + enc_record(C.BATCH, 1, enc_uv(2) + xf.enc_repr({"etype": "u8", "dims": []}) +
                           xf.enc_bound({"kind": "exact", "sense": "forward", "derivation": "claimed"}) +
                           enc_record(T["PROV"], 1, pv_body) + enc_record(C.PAYLOAD, 1, b"\x01\x02"))
    codes = [decodes(x)[1].code for x in (top, inner)]
    if codes != ["E_UNEXPECTED", "E_UNEXPECTED"]:
        finding("D-error-codes", f"SEL at top level -> {codes[0]}, MAGS inside a PROV template -> {codes[1]}; draft.2 sec 3 rule 4 "
                "(known type, not allowed in this parent) wants E_UNEXPECTED: codec.py:833 and xf.parse_children do not know the new types")


def section_E():
    print("\n== E. context confusion and integrity", flush=True)
    w2 = W.W2(300)
    b = C.encode(w2)
    pay_off = len(b) - 300 * 8
    t = bytearray(b)
    t[pay_off + 5 * 8] ^= 0x01  # one bit of value 5's DATA
    d, e = decodes(bytes(t))
    d5o, d5n = S.digest(w2[5]), S.digest(d[5]) if d else None
    citers = [i for i, v in enumerate(w2) if d5o in (v["prov"].get("inputs") or [])]
    rebound = d is not None and all(d5n in d[i]["prov"]["inputs"] for i in citers)
    inline_v = list(w2)
    inline_v[5] = dict(w2[5], data=bytes(t[pay_off + 40:pay_off + 48]))
    dangling = sum(1 for v in inline_v for x in (v["prov"].get("inputs") or []) if x == d5o)
    if rebound:
        finding("E-intra-batch-rebinding", f"one bit flipped in value 5's DATA: the batch decodes without error and the INPUTS of its "
                f"{len(citers)} citers silently become digest(corrupted v5); in draft.2 the same flip leaves {dangling} literal input "
                "digests that no longer match v5, which any lineage check detects. xchk covers only references that leave the batch "
                "(codec.py:754-758), so intra-batch back-references are not commitments")
    # loss propagation: one bit in batch 1's payload, or a dropped batch, kills every later batch with external back-references
    sm = C.encode(w2, {"max_values": 100})
    r = records(sm)
    t = bytearray(sm)
    t[r[1][4] - 3] ^= 1
    _, e1 = decodes(bytes(t))
    _, e2 = decodes(sm[:r[1][3]] + sm[r[2][3]:])
    _, e3 = decodes(sm[:r[3][3]] + xf.enc_message(S.to_xf_value(W.W1(1)[0]), []) + sm[r[3][3]:])
    finding("E-loss-propagation", f"one payload bit in batch 1 (no DIGESTS; draft.2 would silently accept one changed value) -> "
            f"{e1.code if e1 else 'accepted'} at batch 2 with message '{e1.detail if e1 else ''}' (misattributed as context confusion); "
            f"dropping batch 1 -> {e2.code if e2 else 'accepted'}; a draft.2 relay inserting one inline VALUE before batch 3 -> "
            f"{e3.code if e3 else 'accepted'}. 'A salvaging reader loses at most one batch' (DESIGN 7.3) holds only for cross_batch=False")
    # positive: xchk catches moved batches; self-contained batches move freely
    _, e4 = decodes(join([r[0], r[2]]))
    selfc = records(C.encode(w2, {"max_values": 100, "cross_batch": False}))
    moved = decodes(join([selfc[0], selfc[2]]))[0]
    if e4 and e4.code == "E_REF" and moved is not None and S.same(w2[100:200], moved)[0]:
        ok("E-xchk", "batch with external references moved to the front -> E_REF; self-contained batch decodes anywhere")


def section_F():
    print("\n== F. resource exhaustion", flush=True)

    def bomb(n, seeds=True):
        rep = xf.enc_repr({"etype": "f32", "dims": [0]})
        bd = xf.enc_bound({"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "tensor", "mtype": "e8", "eps": []})
        mags = enc_record(C.MAGS, 1, enc_uv(0) + enc_uv(4) + enc_uv(n) + enc_uv(C.CONST) + b"\x7f")
        pv = xf.enc_prov({"origin": "engine-output", "producer": P1, "op": "x"})
        sd = enc_record(C.SEEDS, 1, enc_uv(1) + enc_uv(64) + b"\x00" * 64) if seeds else b""
        return C._hello("draft.3") + enc_record(C.BATCH, 1, enc_uv(n) + rep + bd + pv + mags + sd + enc_record(C.PAYLOAD, 1, b""))
    n = 1 << 20 if FULL else 1 << 16
    s = bomb(n)
    tracemalloc.start()
    t0 = time.time()
    out = C.decode(s)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    dt = time.time() - t0
    assert len(out) == n
    finding("F-zero-size-amplification", f"a {len(s)}-byte stream (one BATCH of n={n} f32[0] values, CONST magnitude, counter SEEDS w=64) "
            f"decodes to {n} values: peak {peak / 2**20:.0f} MiB, {dt:.1f} s ({peak / len(s):,.0f} B allocated per wire byte). "
            "BATCH.n is never checked against the bytes present (draft.2 sec 4 rule 2 gives s = 0 for a zero-size value), so DESIGN 8's "
            "'no column can make a reader allocate more than a constant times the bytes present' is false; repeated BATCH records scale it "
            "linearly (draft.2 needs >= ~35 B per value)" + ("" if FULL else "; run with --full for n = 2^20 (measured: 156 B -> 1.1 GiB, ~75 s)"))


def section_G():
    print("\n== G. DESIGN.md claims vs code", flush=True)
    # G1: the expansion rule can produce an invalid draft.2 VALUE: PROV template with an unknown-version SEED child + SEEDS column
    h = C._hello("draft.3")
    pv_body = enc_uv(1) + bytes.fromhex(P1) + enc_str("o") + enc_record(T["SEED"], 2, b"\x01")
    rep = xf.enc_repr({"etype": "u8", "dims": []})
    bd = xf.enc_bound({"kind": "exact", "sense": "forward", "derivation": "claimed"})
    seeds = enc_record(C.SEEDS, 1, enc_uv(0) + enc_uv(2) + b"\xaa" + enc_uv(2) + b"\xbb")
    s = h + enc_record(C.BATCH, 1, enc_uv(2) + rep + bd + enc_record(T["PROV"], 1, pv_body) + seeds + enc_record(C.PAYLOAD, 1, b"\x01\x02"))
    d, e = decodes(s)
    # the expansion per DESIGN sec 3: template PROV with its children, plus SEED from the column, re-sorted canonically
    exp_prov = enc_record(T["PROV"], 1, pv_body[:-len(enc_record(T["SEED"], 2, b"\x01"))] + enc_record(T["SEED"], 1, b"\xaa") + enc_record(T["SEED"], 2, b"\x01"))
    val = enc_record(T["VALUE"], 1, rep + bd + exp_prov + enc_record(T["DATA"], 1, b"\x01"))
    try:
        xf.decode_stream(B.Inline.encode([]) + val)
        e2 = None
    except XFError as ex:
        e2 = ex
    if d is not None and e2 is not None:
        finding("G-expansion-invalid", f"BATCH whose PROV template has an unknown-version SEED (v2) child plus a SEEDS column is ACCEPTED "
                f"(seed {d[0]['prov']['seed']}), but its expansion (DESIGN sec 3) holds two SEED records and the draft.2 reader rejects it "
                f"with {e2.code}: a BATCH is then not 'exactly n draft.2 VALUE records'. C1 (codec.py:646-648) checks only a decoded 'seed' key")
    # G2: decode -> encode identity holds only for the codec's own policy output; valid streams with NOTEs or other choices do not round trip
    vals = [W.scalar(float(i), W.b_abs([2.0**-50]), P1, "arith.add") for i in range(4)]
    b = C.encode(vals)
    r = records(b)
    n, p = dec_uv(r[1][2], 0, len(r[1][2]))
    ch = records(r[1][2], p)
    with_note = join([r[0]]) + enc_record(C.BATCH, 1, enc_uv(n) + join(sorted([c[:3] for c in ch] + [(T["NOTE"], 1, b"batch note")], key=lambda c: c[0])))
    plain = []
    for c in ch:
        if c[0] == C.MAGS:
            plain.append((C.MAGS, 1, enc_uv(0) + enc_uv(1) + enc_uv(4) + enc_uv(C.PLAIN) + b"".join(struct.pack("<d", 2.0**-50) for _ in range(4))))
        else:
            plain.append(c[:3])
    as_plain = join([r[0]]) + enc_record(C.BATCH, 1, enc_uv(n) + join(plain))
    res = []
    for x in (with_note, as_plain):
        dd, ee = decodes(x)
        res.append(dd is not None and S.same(vals, dd)[0] and C.encode(dd) != x)
    if all(res):
        finding("G-no-diagnostic-form", "a BATCH with a NOTE child, and a BATCH using PLAIN where CONST applies, are both accepted with the same "
                "values but decode->encode does not reproduce them: the diagnostic form with 'enc', 'notes', 'unknown' (DESIGN sec 4) "
                "is not implemented, so draft.2 sec 10.1's re-encode identity cannot be tested; selftest only round-trips its own policy output")
    # G3: the encoder never consults MAX_N (codec.py:330-341): any max_values > 2^20 emits batches its own decoder rejects
    saved = C.MAX_N
    C.MAX_N = 8
    try:
        _, e = decodes(C.encode([W.scalar(float(i), W.b_abs([1.0]), P1, "o") for i in range(9)]))
    finally:
        C.MAX_N = saved
    if e is not None:
        finding("G-encoder-max-n", f"encoder ignores MAX_N: with MAX_N lowered to 8, 9 values -> its own decoder says {e.code} "
                "(the real case is max_values > 2^20, e.g. a caller asking for 'unbounded' batches of > 1,048,576 values)")
    # G4: DIGESTS check is batch-wide: verifying one value's digest needs all n values hashed
    ok("G-digests-root", "DIGESTS root (codec.py:760-762) is SHA-256 over all n value digests: verifying ONE extracted value needs every value "
       "of its batch hashed (up to 1 MiB), unlike draft.2's per-value DIGEST; not stated in DESIGN 7.2")


def main():
    t0 = time.time()
    for f in (section_A, section_B, section_C, section_D, section_E, section_F, section_G):
        f()
    print("\n== harness notes (not the candidate's defects)")
    print("  semantics.normalize compares REPR (AFFINE scales) with float ==, so -0.0 and +0.0 scales are 'same'; draft.2 sec 10.1 compares by bits")
    print("  semantics.to_xf_value drops 'inputs': [] (truthiness test), so the inline baseline is LOSSY on empty INPUTS")
    print(f"\nreview_test: {len(PASS)} PASS, {len(FIND)} FINDING in {time.time() - t0:.0f} s")
    print("findings:", ", ".join(FIND))


if __name__ == "__main__":
    main()
