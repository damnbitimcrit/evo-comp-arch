"""Adversarial review of candidate 'scoped-groups' (reviewer's test, not the designer's).

    python3 review_test.py            (about 1-2 minutes, pure Python)

Sections
  A  adversarial rich-form workloads x 7 encoder policies: lossless (semantics.same),
     canonical re-encode, expansion == draft.2 inline records; workloads validated by xf.decode_stream
  B  ambiguity: distinct byte strings the decoder accepts for identical values
  C  context confusion: reordering members, splicing nested groups, truncation, corruption blast radius
  D  error-precedence / reader differentials
  E  resource exhaustion: nesting depth, zero-cost members, quadratic template check, RULE bignum cost
  F  DESIGN.md claims the code does not meet
  G  economy realism: bounds that are not RU(|x|*a+b), heterogeneous traffic, external lineage
Each check prints PASS (the candidate behaves as claimed) or FINDING (evidence of a defect / a cost).
"""
import importlib.util
import json
import lzma
import math
import os
import random
import struct
import sys
import time
import tracemalloc
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("sg_codec_review", os.path.join(HERE, "codec.py"))
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import baselines as B  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402

xf, uv, rec = C.xf, C.enc_uv, C.rec
FIND, PASSED = [], []
DEFAULT = {k: getattr(C, k) for k in ("MAGS_LEVEL", "SIBLINGS", "MAX_GROUP", "SUBGROUP")}
POLICIES = [dict(), dict(MAGS_LEVEL=0), dict(MAGS_LEVEL=1), dict(SIBLINGS=False), dict(MAX_GROUP=7),
            dict(SUBGROUP=5), dict(SUBGROUP=3, MAX_GROUP=11)]


def policy(p):
    for k, v in {**DEFAULT, **p}.items():
        setattr(C, k, v)


def finding(tag, msg):
    FIND.append((tag, msg))
    print(f"FINDING [{tag}] {msg}")


def ok(tag, msg):
    PASSED.append((tag, msg))
    print(f"PASS    [{tag}] {msg}")


def code_of(b):
    try:
        C.decode(b)
        return "accepted"
    except C.XFError as e:
        return e.code
    except RecursionError:
        return "RecursionError"


# ------------------------------------------------------------------ generators --
ETYPES = ["f64", "f32", "f16", "bf16", "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64", "trit5"]
SIZE = {"f64": 8, "f32": 4, "f16": 2, "bf16": 2, "i8": 1, "i16": 2, "i32": 4, "i64": 8, "u8": 1, "u16": 2, "u32": 4, "u64": 8}
SPECIAL = [math.nan, math.inf, -math.inf, -0.0, 0.0, 5e-324, 2.2250738585072014e-308, 1.7976931348623157e308, -1.0]


def nelem(dims):
    n = 1
    for d in dims:
        n *= d
    return n


def trit5(trits):
    out = bytearray()
    for i in range(0, len(trits), 5):
        g = list(trits[i:i + 5]) + [0] * (5 - len(trits[i:i + 5]))
        out.append(sum((t + 1) * 3 ** (4 - k) for k, t in enumerate(g)))
    return bytes(out)


def gen_data(rng, et, n, special=0.3):
    if et == "trit5":
        return trit5([rng.choice([-1, 0, 1]) for _ in range(n)])
    if et in ("f64", "f32", "f16"):
        f = {"f64": "<d", "f32": "<f", "f16": "<e"}[et]
        out = b""
        for _ in range(n):
            x = rng.choice(SPECIAL) if rng.random() < special else rng.uniform(-100, 100)
            if et == "f16" and math.isfinite(x) and abs(x) > 65504:
                x = 65504.0
            if et == "f32" and math.isfinite(x) and abs(x) > 3e38:
                x = 3e38
            out += struct.pack(f, x)
        return out
    return bytes(rng.randrange(256) for _ in range(n * SIZE[et]))  # ints and bf16: any bit pattern (bf16 NaNs too)


def gen_mag(rng, mt):
    r = rng.random()
    if r < 0.08:
        return "inf"
    if r < 0.14:
        return 0.0
    if mt == "e8":
        return math.ldexp(1.0, rng.randint(1, 254) - 127)
    x = abs(rng.choice([rng.uniform(0, 10), math.ldexp(rng.random(), rng.randint(-1074, 1023)), 5e-324]))
    if mt == "f32":
        x = min(x, 3e38)
        return struct.unpack("<f", struct.pack("<f", x))[0]
    if mt == "f16":
        x = min(x, 65504.0)
        return struct.unpack("<e", struct.pack("<e", x))[0]
    return x


def gran_count(gran, dims, block):
    return xf.granule_count(gran, dims, block)


def gen_bound(rng, dims, op, kind=None):
    kind = kind or rng.choice(xf.KINDS)
    der = rng.choice(xf.DERIVS)
    b = {"kind": kind, "sense": "forward", "derivation": der}
    if rng.random() < 0.2:
        b["evidence"] = [rng.choice(["", "log:42", "zażółć ✓", "x" * rng.randint(1, 300)]) for _ in range(rng.randint(1, 3))]
    if kind in ("exact", "unknown"):
        return b
    gran = rng.choice(["tensor", "element", "block"])
    b.update(norm="max" if kind == "dist.moments" else rng.choice(xf.NORMS), gran=gran, mtype=rng.choice(["f64", "f32", "f16", "e8"]))
    if gran == "block":
        b["block"] = [rng.randint(1, 4) for _ in dims]
    g = gran_count(gran, dims, b.get("block"))
    if op == "linalg.solve" and kind in ("abs", "prob.abs") and rng.random() < 0.5:
        b["sense"], b["gran"] = "backward", "tensor"
        b.pop("block", None)
        g = 2
    if kind == "dist.moments":
        b["mu"] = [gen_mag(rng, b["mtype"]) for _ in range(g)]
        b["sigma"] = [gen_mag(rng, b["mtype"]) for _ in range(g)]
        b["family"], b["corr"] = rng.choice(xf.FAMILIES), rng.choice(xf.CORRS)
    else:
        b["eps"] = [gen_mag(rng, b["mtype"]) for _ in range(g)]
    if kind in ("prob.abs", "prob.rel"):
        b["delta"] = rng.choice([0.0, 1.0, 1e-300, 0.5, rng.random()])
        b["scope"] = rng.choice(xf.SCOPES)
    return b


def gen_prov(rng, digs=(), producers=None):
    op = rng.choice(["linalg.solve", "arith.add", "", "x-" + "o" * rng.randint(0, 50), "ö∂ƒ.op"])
    p = {"origin": rng.choice(xf.ORIGINS), "producer": rng.choice(producers) if producers else os.urandom(16).hex(), "op": op}
    r = rng.random()
    if r < 0.15:
        p["inputs"] = []
    elif r < 0.6:
        p["inputs"] = [rng.choice(list(digs)) if digs and rng.random() < 0.6 else os.urandom(32).hex() for _ in range(rng.randint(1, 4))]
    if rng.random() < 0.3:
        p["seed"] = os.urandom(rng.choice([0, 1, 8, 33])).hex()
    if rng.random() < 0.2:
        p["verified"] = {"verifier": os.urandom(16).hex(), "verdict": rng.choice(xf.VERDICTS)}
    return p


def gen_affine(rng, dims):
    gran = rng.choice(["tensor", "block"])
    a = {"stype": rng.choice(["f64", "f32", "f16"]), "gran": gran}
    if gran == "block":
        a["block"] = [rng.randint(1, 3) for _ in dims]
    g = gran_count(gran, dims, a.get("block"))
    fmt = {"f64": "<d", "f32": "<f", "f16": "<e"}[a["stype"]]
    a["scales"] = [struct.unpack(fmt, struct.pack(fmt, rng.choice([-0.0, 0.0, 1.0, -2.5, rng.uniform(-3, 3)])))[0] for _ in range(g)]
    return a


def hetero(n=400, seed=11):
    """Every value distinct in etype, shape, bound kind/gran/mtype, provenance: defeats sharing."""
    rng = random.Random(seed)
    out, digs = [], []
    for _ in range(n):
        et = rng.choice(ETYPES)
        dims = [rng.randint(0, 4) for _ in range(rng.randint(0, 3))]
        rep = {"etype": et, "dims": dims}
        if et not in ("f64", "f32", "f16", "bf16") and rng.random() < 0.3:
            rep["affine"] = gen_affine(rng, dims)
        prov = gen_prov(rng, digs)
        v = {"repr": rep, "bound": gen_bound(rng, dims, prov["op"]), "prov": prov, "data": gen_data(rng, et, nelem(dims))}
        out.append(v)
        digs.append(S.digest(v))
    return out


def edge_shapes():
    """Empty tensors, rank 0, dims 0, block larger than dims, element/block/tensor granularity, RULE-eligible etypes."""
    rng = random.Random(12)
    out = []
    for dims in ([], [0], [0, 3], [3, 0], [1], [1, 1, 1], [5, 7], [2, 0, 2]):
        for gran, block in (("tensor", None), ("element", None), ("block", [1] * len(dims)), ("block", [7] * len(dims)), ("block", [2] * len(dims))):
            for et in ("f64", "f32", "i32", "u8", "trit5"):
                for _ in range(2):
                    b = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "l2", "gran": gran, "mtype": "f64"}
                    if block is not None:
                        b["block"] = block
                    b["eps"] = [gen_mag(rng, "f64") for _ in range(gran_count(gran, dims, block))]
                    out.append({"repr": {"etype": et, "dims": dims}, "bound": b,
                                "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}, "data": gen_data(rng, et, nelem(dims))})
    return out


def rule_baits():
    """Element bounds that RULE nearly fits, with non-finite data, -0.0, subnormals, ints at their limits,
    and Rule-1.4 violations (finite magnitude on a NaN element): forces RULE + MAGX exceptions."""
    rng = random.Random(13)
    out = []
    xs_pool = [math.nan, math.inf, -math.inf, -0.0, 0.0, 5e-324, 1e-310, 1.7976931348623157e308, -3.0, 0.1, 1e300]
    for i in range(40):
        for et, mt, a, b0 in (("f64", "f64", 2.0**-53, 0.0), ("f64", "e8", 0.02, 1e-4), ("f32", "f32", 2.0**-24, 1e-30),
                              ("f16", "f16", 2.0**-11, 0.0), ("bf16", "e8", 2.0**-8, 0.0), ("u32", "f64", 0.5, 3.0), ("i32", "f32", 1e-9, 0.0)):
            m = 6
            if et in ("u32", "i32"):
                f = "<I" if et == "u32" else "<i"
                lim = [0, 1, 2**32 - 1, 2**31 - 1] if et == "u32" else [-2**31, 2**31 - 1, -1, 0]
                vals = [rng.choice(lim) if rng.random() < 0.5 else rng.randrange(-2**31 if et == "i32" else 0, 2**31) for _ in range(m)]
                data, els = struct.pack(f"<{m}{f[1]}", *vals), vals
            elif et == "bf16":
                hs = [rng.randrange(65536) for _ in range(m)]
                data = struct.pack(f"<{m}H", *hs)
                els = C.elements({"etype": "bf16"}, data)
            else:
                f = {"f64": "d", "f32": "f", "f16": "e"}[et]
                xs = []
                for _ in range(m):
                    x = rng.choice(xs_pool) if rng.random() < 0.5 else rng.uniform(-5, 5)
                    if et != "f64" and math.isfinite(x):
                        x = max(-6e4, min(6e4, x)) if et == "f16" else max(-3e38, min(3e38, x))
                    xs.append(x)
                data = struct.pack(f"<{m}{f}", *xs)
                els = list(struct.unpack(f"<{m}{f}", data))
            rule = C.Rule(C.EXACT, a, b0, xf.MTYPE_CODE[mt])
            eps = [rule.mag(x) for x in els]
            for k in range(m):  # perturb: exceptions, including a finite bound on a non-finite element
                if rng.random() < 0.15:
                    eps[k] = gen_mag(rng, mt)
            eps = ["inf" if e == math.inf else e for e in eps]
            out.append({"repr": {"etype": et, "dims": [m]},
                        "bound": {"kind": rng.choice(["abs", "rel", "prob.abs"]), "sense": "forward", "derivation": "measured", "norm": "max",
                                  "gran": "element", "mtype": mt, "eps": eps},
                        "prov": {"origin": "engine-output", "producer": "22" * 16, "op": "linalg.matvec"}, "data": data})
    for v in out:  # prob.abs needs delta/scope
        if v["bound"]["kind"] == "prob.abs":
            v["bound"]["delta"], v["bound"]["scope"] = 0.25, "joint"
    return out


def moments_prob_backward():
    rng = random.Random(14)
    out = []
    for i in range(120):
        k = i % 4
        dims = [rng.randint(0, 5)]
        if k == 0:
            b = gen_bound(rng, dims, "x", kind="dist.moments")
        elif k == 1:
            b = gen_bound(rng, dims, "x", kind=rng.choice(["prob.abs", "prob.rel"]))
        elif k == 2:
            b = {"kind": rng.choice(["abs", "prob.abs"]), "sense": "backward", "derivation": "certified", "norm": rng.choice(xf.NORMS),
                 "gran": "tensor", "mtype": rng.choice(["f64", "e8"])}
            b["eps"] = [gen_mag(rng, b["mtype"]) for _ in range(2)]
            if b["kind"] == "prob.abs":
                b["delta"], b["scope"] = rng.random(), rng.choice(xf.SCOPES)
        else:
            b = {"kind": "rel", "sense": "forward", "derivation": "claimed", "norm": "l1", "gran": "element", "mtype": "e8", "eps": ["inf"] * nelem(dims)}
        out.append({"repr": {"etype": "f64", "dims": dims}, "bound": b,
                    "prov": {"origin": "engine-output", "producer": "33" * 16, "op": "linalg.solve" if k == 2 else "stat.mean"},
                    "data": gen_data(rng, "f64", nelem(dims))})
    return out


def affine_trit():
    rng = random.Random(15)
    out = []
    for i in range(150):
        et = rng.choice(["trit5", "i8", "u16", "i64"])
        dims = [rng.randint(0, 7), rng.randint(1, 3)]
        rep = {"etype": et, "dims": dims, "affine": gen_affine(rng, dims)}
        b = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "element", "mtype": "e8",
             "eps": [gen_mag(rng, "e8") for _ in range(nelem(dims))]}
        out.append({"repr": rep, "bound": b, "prov": {"origin": "conversion", "producer": "44" * 16, "op": "q.ternary"},
                    "data": gen_data(rng, et, nelem(dims))})
    return out


def long_ops_many_producers():
    rng = random.Random(16)
    prods = [os.urandom(16).hex() for _ in range(1500)]
    out = []
    for i in range(1600):
        op = "x-" + "λ" * 35000 if i % 400 == 0 else f"op.{i % 37}"
        out.append({"repr": {"etype": "f64", "dims": []}, "bound": {"kind": "exact", "sense": "forward", "derivation": "certified"},
                    "prov": {"origin": "engine-output", "producer": prods[i % len(prods)], "op": op}, "data": struct.pack("<d", rng.random())})
    return out


def lineage_tricks():
    """External digests, forward references, self references, 2-cycles, duplicate-content values,
    empty INPUTS, repeated digest, 60-input lists. Digests exclude PROV, so all of these are valid draft.2."""
    rng = random.Random(17)
    base = []
    for i in range(300):
        x = float(i % 50)  # duplicate content: values 0..49 repeat 6 times
        base.append({"repr": {"etype": "f64", "dims": []}, "bound": {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max",
                                                                     "gran": "tensor", "mtype": "f64", "eps": [abs(x) * 2.0**-53]},
                     "prov": {"origin": "engine-output", "producer": "55" * 16, "op": "arith.add"}, "data": struct.pack("<d", x)})
    digs = [S.digest(v) for v in base]
    ext = [os.urandom(32).hex() for _ in range(20)]
    for i, v in enumerate(base):
        k = i % 8
        if k == 0:
            ins = [digs[i]]                                   # self reference
        elif k == 1:
            ins = [digs[min(len(digs) - 1, i + 1 + rng.randrange(20))]]  # forward reference
        elif k == 2:
            ins = [digs[i ^ 1]]                               # 2-cycle with the neighbour
        elif k == 3:
            ins = []                                          # INPUTS present, empty
        elif k == 4:
            ins = [ext[rng.randrange(20)]] * 3                # repeated external digest
        elif k == 5:
            ins = [rng.choice(digs[:i + 1]) for _ in range(60)]
        elif k == 6:
            continue                                          # no INPUTS
        else:
            ins = [digs[rng.randrange(max(1, i))], ext[0]]
        v["prov"]["inputs"] = ins
    return base


def seeds_trick():
    rng = random.Random(18)
    out = []
    for i in range(200):
        k = i % 5
        p = {"origin": "engine-output", "producer": "66" * 16, "op": "rng.draw"}
        if k == 0:
            p["seed"] = ""
        elif k == 1:
            p["seed"] = os.urandom(rng.randint(1, 40)).hex()
        elif k == 2:
            p["seed"] = "ff" * 3
        elif k == 3:
            p["seed"] = (0xfffffe + i).to_bytes(4, "big").hex()
        out.append({"repr": {"etype": "u8", "dims": []}, "bound": {"kind": "exact", "sense": "forward", "derivation": "claimed"}, "prov": p, "data": bytes([i % 256])})
    counter = [{"repr": {"etype": "u8", "dims": []}, "bound": {"kind": "exact", "sense": "forward", "derivation": "claimed"},
                "prov": {"origin": "engine-output", "producer": "66" * 16, "op": "rng.draw", "seed": ((2**16 - 3 + i) % 2**16).to_bytes(2, "big").hex()},
                "data": bytes([i])} for i in range(10)]  # counter that wraps
    return out + counter


def zero_elem_column():
    """COLUMN-mode class (i64: RULE not allowed) whose first members have zero elements."""
    def v(dims, eps):
        return {"repr": {"etype": "i64", "dims": dims}, "bound": {"kind": "abs", "sense": "forward", "derivation": "measured", "norm": "max",
                                                                  "gran": "element", "mtype": "f64", "eps": eps},
                "prov": {"origin": "engine-output", "producer": "77" * 16, "op": "count"}, "data": b"\x01" * (8 * nelem(dims))}
    return [v([0], []) for _ in range(5)] + [v([2], [1.0, 2.0]), v([2], [3.0, 4.0]), v([3], [5.0, 6.0, 7.0])]


ADV = {"hetero": hetero, "edge_shapes": edge_shapes, "rule_baits": rule_baits, "moments_prob_backward": moments_prob_backward,
       "affine_trit": affine_trit, "long_ops_many_producers": long_ops_many_producers, "lineage_tricks": lineage_tricks,
       "seeds_trick": seeds_trick, "zero_elem_column": zero_elem_column, "zero_values": lambda: [], "one_value": lambda: hetero(1, 3),
       "one_tensor": lambda: [W.W5(1, 7)[0]]}


def valid_draft2(vals):
    """The workload is valid eca.xf draft.2: its inline stream decodes under the reference codec."""
    s = xf.encode_stream([B.HELLO] + [C.inline(v) for v in vals])
    xf.decode_stream(s)
    return s


# ======================================================================= A ==
print("\n== A. adversarial rich-form workloads x encoder policies")
A_RES = {}
for name, gen in ADV.items():
    vals = gen()
    try:
        valid_draft2(vals)
    except xf.XFError as e:
        print(f"   (workload {name} is not valid draft.2: {e}; skipped)")
        continue
    for pol in POLICIES:
        policy(pol)
        tag = f"{name} {pol or 'default'}"
        try:
            b = C.encode(vals)
            dec = C.decode(b)
            same, why = S.same(vals, dec)
            reenc = C.encode(dec) == b
            exp = C.expand(b) == [xf.enc_message(C.inline(v), []) for v in vals]
            res = (same and reenc and exp, f"lossless={same} re-encode={reenc} expand={exp} {'' if same else why}")
        except Exception as ex:  # an encoder whose output its own decoder rejects counts as LOSSY in bench.py
            res = (False, f"crash {type(ex).__name__}: {str(ex)[:120]}")
        A_RES[tag] = res
        if not res[0]:
            finding("A", f"{tag}: {res[1]}")
    policy({})
bad = [k for k, (g, _) in A_RES.items() if not g]
if bad and all("E_MISSING: MAGCOL" in A_RES[k][1] for k in bad):
    finding("A", f"all {len(bad)} failures are one encoder bug: codec.py members() emits MAGCOL only if `col` is non-empty (lines 452-462), "
                 "so a MEMBERS block whose COLUMN members all have zero granules (zero-element tensors, element/block granularity) "
                 "gets no MAGCOL and its own decoder rejects it (E_MISSING). Reachable only when a COLUMN class is split across "
                 "blocks, i.e. under SG_SUBGROUP, a policy DESIGN sec 6 recommends for random access; bench.py would report LOSSY")
ok("A", f"{len(A_RES) - len(bad)}/{len(A_RES)} (workload, policy) pairs lossless, canonical and expand-exact")

# RULE integer path: not covered by selftest (its random x are all floats). Fraction reference.
rng, mism = random.Random(19), 0
for _ in range(3000):
    x = rng.choice([0, 1, -1, 2**31 - 1, -2**31, 2**32 - 1, 255, -128, rng.randrange(-2**31, 2**32)])
    a = rng.choice([math.ldexp(1.0, rng.randint(-1074, 60)), rng.random() * 10.0 ** rng.randint(-300, 300), 0.0, 5e-324])
    b_ = rng.choice([0.0, rng.random() * 10.0 ** rng.randint(-320, 300), 5e-324, 1.7976931348623157e308])
    mt = rng.choice([1, 2, 3, 4])
    y = abs(Fraction(x)) * Fraction(a) + Fraction(b_)
    if y == 0:
        want = 0.0
    else:
        try:
            c = float(y)
            want = C.q_up(math.nextafter(c, math.inf) if Fraction(c) < y else c, mt)
        except OverflowError:
            want = math.inf
    mism += struct.pack("<d", C.Rule(0, a, b_, mt).mag(x)) != struct.pack("<d", want)
(ok if mism == 0 else finding)("A", f"RULE exact mode on integer elements vs Fraction reference: {mism} mismatches in 3000")


# ======================================================================= B ==
print("\n== B. ambiguity: two accepted byte strings, identical values")
h = xf.enc_message(C.HELLO3, [])
R8 = xf.enc_repr({"t": "REPR", "etype": "f64", "dims": []})
R8V2 = xf.enc_repr({"t": "REPR", "etype": "f64", "dims": [2]})
BEX = xf.enc_bound({"kind": "exact", "sense": "forward", "derivation": "certified"})
P0 = C.enc_prov_tpl({"origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}, None, None)
P1 = C.enc_prov_tpl({"origin": "engine-output", "producer": "22" * 16, "op": "arith.mul"}, None, None)
ABS = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "tensor", "mtype": "f64", "eps": []}
EL8 = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "element", "mtype": "e8", "eps": []}


def G(nv, *ch):
    return rec(C.GROUP, uv(nv) + b"".join(ch))


def M(n, *ch):
    return rec(C.MEMBERS, uv(n) + b"".join(ch))


def PAY(*xs):
    return rec(C.PAYLOAD, struct.pack(f"<{len(xs)}d", *xs))


def pair(tag, a, b, listed):
    da, db = C.decode(h + a), C.decode(h + b)
    if a != b and S.same(da, db)[0]:
        note = "listed in DESIGN.md sec 4 as encoder policy" if listed else "NOT listed in DESIGN.md sec 4's policy freedoms"
        (ok if listed else finding)("B", f"{tag}: {len(a)} B vs {len(b)} B, both accepted, same values ({note})")
    else:
        print(f"   {tag}: no ambiguity")


BCOL8 = C.enc_bound_tpl(EL8, uv(C.COLUMN))
codes = bytes([127, 128, 127, 128])  # e8 1.0, 2.0, 1.0, 2.0
pair("B1 e8 MAGCOL form 0 (raw) vs form 1 (packed)",
     G(2, R8V2, BCOL8, P0, M(2, rec(C.MAGCOL, uv(0) + codes), PAY(1, 2, 3, 4))),
     G(2, R8V2, BCOL8, P0, M(2, rec(C.MAGCOL, uv(1) + uv(127) + uv(1) + C.pack_bits([0, 1, 0, 1], 1)), PAY(1, 2, 3, 4))), False)
ELS = {**EL8, "mtype": "f64"}
pair("B2 CONST vs explicit magnitude on a one-granule element bound (only tensor CONST is rejected)",
     G(2, R8, C.enc_bound_tpl(ELS, uv(C.CONST) + struct.pack("<d", 0.5)), P0, M(2, PAY(1, 2))),
     G(2, R8, xf.enc_bound({**ELS, "eps": [0.5]}), P0, M(2, PAY(1, 2))), False)
PS = C.enc_prov_tpl({"origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}, None, "0a0b")
pair("B3 shared seed in the template vs in a SEEDS column",
     G(2, R8, BEX, PS, M(2, PAY(1, 2))),
     G(2, R8, BEX, P0, M(2, PAY(1, 2), rec(C.SEEDS, uv(0) + (uv(3) + b"\x0a\x0b") * 2))), False)
pair("B4 sibling reference to either of two identical-content members",
     G(3, R8, BEX, P0, M(3, rec(C.LINKS, uv(0) + uv(0) + uv(2) + uv(0)), PAY(7, 7, 1))),
     G(3, R8, BEX, P0, M(3, rec(C.LINKS, uv(0) + uv(0) + uv(2) + uv(2)), PAY(7, 7, 1))), False)
dX = "ab" * 32
PIN = C.enc_prov_tpl({"origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}, [dX], None)
pair("B5 common INPUTS in the template vs per member through DTAB",
     G(2, R8, BEX, PIN, M(2, PAY(1, 2))),
     G(2, R8, BEX, P0, rec(C.DTAB, uv(1) + bytes.fromhex(dX)), M(2, rec(C.LINKS, (uv(2) + uv(1)) * 2), PAY(1, 2))), False)
one = {"repr": {"etype": "f64", "dims": []}, "bound": {"kind": "exact", "sense": "forward", "derivation": "certified"},
       "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}, "data": struct.pack("<d", 1.0)}
pair("B6 plain VALUE vs singleton GROUP", xf.enc_message(C.inline(one), []), G(1, R8, BEX, P0, M(1, PAY(1.0))), True)
BR = C.enc_bound_tpl(ABS, C.Rule(0, 2.0**-53, 0.0, 1).body())
BC = C.enc_bound_tpl(ABS, uv(C.COLUMN))
pair("B7 RULE with MAGX on every member vs COLUMN",
     G(2, R8, BR, P0, M(2, rec(C.MAGX, uv(2) + uv(0) + struct.pack("<d", 9.0) + uv(0) + struct.pack("<d", 8.0)), PAY(1, 2))),
     G(2, R8, BC, P0, M(2, rec(C.MAGCOL, uv(0) + struct.pack("<2d", 9.0, 8.0)), PAY(1, 2))), True)
pair("B8 SEEDS form 0 vs form 1 for a counter",
     G(2, R8, BEX, P0, M(2, PAY(1, 2), rec(C.SEEDS, uv(0) + uv(2) + b"\x05" + uv(2) + b"\x06"))),
     G(2, R8, BEX, P0, M(2, PAY(1, 2), rec(C.SEEDS, uv(1) + uv(1) + b"\x05"))), False)
pair("B9 template placed in the root vs in the nested group that alone uses it",
     G(2, R8, BEX, P0, P1, G(1, M(1, rec(C.SEL, uv(2) + uv(1) + b"\x00"), PAY(1.0))), M(1, PAY(2.0))),
     G(2, R8, BEX, P1, G(1, P0, M(1, PAY(1.0))), M(1, PAY(2.0))), False)
a1 = 2.0**-53
a2 = math.nextafter(a1, 1.0)
x0 = 1.0
pair("B10 RULE coefficient freedom (a vs nextUp(a))",
     G(1, R8, C.enc_bound_tpl(ABS, C.Rule(0, a1, 0.0, 1).body()), P0, M(1, rec(C.MAGX, uv(1) + uv(0) + struct.pack("<d", 1.0)), PAY(x0))),
     G(1, R8, C.enc_bound_tpl(ABS, C.Rule(0, a2, 0.0, 1).body()), P0, M(1, rec(C.MAGX, uv(1) + uv(0) + struct.pack("<d", 1.0)), PAY(x0))), True)
pair("B11 CONST vs packed MAGCOL of width 0 (all codes equal)",
     G(2, R8V2, C.enc_bound_tpl(EL8, uv(C.CONST) + bytes([127])), P0, M(2, PAY(1, 2, 3, 4))),
     G(2, R8V2, BCOL8, P0, M(2, rec(C.MAGCOL, uv(1) + uv(127) + uv(0)), PAY(1, 2, 3, 4))), False)


# ======================================================================= C ==
print("\n== C. context confusion")
s = h + G(2, R8, BEX, P0, M(2, rec(C.LINKS, uv(0) + uv(2) + uv(0)), PAY(1.0, 2.0)))
t = h + G(2, R8, BEX, P0, M(2, rec(C.LINKS, uv(0) + uv(2) + uv(0)), PAY(2.0, 1.0)))
ds, dt = C.decode(s), C.decode(t)
if ds[1]["prov"]["inputs"] != dt[1]["prov"]["inputs"]:
    finding("C", "C1 swapping two members' PAYLOAD slices is accepted and silently re-targets the other member's lineage "
                 f"(inputs {ds[1]['prov']['inputs'][0][:12]}... -> {dt[1]['prov']['inputs'][0][:12]}...); inline draft.2 values carry their digests")
inner_a = G(1, M(1, PAY(1.0)))
sa = h + G(2, R8, BEX, P0, inner_a, M(1, PAY(5.0)))
sb = h + G(2, R8, BEX, P1, inner_a, M(1, PAY(5.0)))
if C.decode(sa)[0]["prov"]["op"] != C.decode(sb)[0]["prov"]["op"]:
    finding("C", f"C2 the same nested GROUP bytes ({inner_a.hex()}) spliced under two parents decode with different provenance "
                 f"({C.decode(sa)[0]['prov']['op']} vs {C.decode(sb)[0]['prov']['op']}); no check can detect it")
vals = W.W1(10000)
g = C.encode(vals)
inl = B.Inline.encode(vals)
lost_g = "all 10000" if code_of(g[:-1]) != "accepted" else "none"
finding("C", f"C3 cutting the last byte: scoped-groups loses {lost_g} values ({code_of(g[:-1])}); draft.2 inline loses 1 "
             "(the cut VALUE; every earlier record is complete). DESIGN acknowledges; default policy is ONE root group for the whole stream")
tv = [{"repr": {"etype": "trit5", "dims": [3]}, "bound": {"kind": "exact", "sense": "forward", "derivation": "certified"},
       "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "t"}, "data": trit5([1, 0, -1])} for _ in range(5000)]
gb = bytearray(C.encode(tv))
gb[-1] = 243  # corrupt the LAST member's trit5 byte
finding("C", f"C5 one corrupt byte in member 4999 makes members 0..4998 undecodable by a validating reader ({code_of(bytes(gb))}); "
             "validity is a property of the whole root group (also nvalues, unused templates, MAGX canonicality), so "
             "'decode one value in isolation' (DESIGN sec 6) is decode WITHOUT validation")


# ======================================================================= D ==
print("\n== D. error precedence and reader differentials")
no_bound = h + G(1, R8, P0, M(1, rec(0x6A, b""), PAY(1.0)))  # no BOUND template in scope; 0x6A is an unknown must-understand type
got = code_of(no_bound)
finding("D", f"D1 'resolution runs just before the first child whose type exceeds SEL's' (DESIGN sec 3): bytes {no_bound[len(h):].hex()} "
             f"give {got} in the prototype (resolution after that child's header and rules 1-5), but E_MISSING under the other "
             "reading (resolve before reading the child)")
for nm, t_ in (("MEMBERS", C.MEMBERS), ("PAYLOAD", C.PAYLOAD), ("DTAB", C.DTAB), ("SEL", C.SEL)):
    c = code_of(h + rec(t_, uv(1)))
    if c != "E_UNEXPECTED":
        finding("D", f"D2 a known draft.3 record {nm} at top level gives {c}; eca.xf sec 3 rule 4 requires E_UNEXPECTED for a known "
                     "must-understand type not allowed in its parent")
        break
c = code_of(h + xf.enc_record(xf.T["VALUE"], 1, R8 + rec(xf.T["BOUND"], bytes([1, 0, 3, 0, 0, 1, 0]) + rec(C.MAGS, uv(2))) + P0 + xf.enc_record(xf.T["DATA"], 1, b"\0" * 8)))
print(f"   D3 MAGS in a plain VALUE's BOUND: {c} (DESIGN lists this as a prototype limit; should be E_UNEXPECTED)")


# ======================================================================= E ==
print("\n== E. resource exhaustion")
leaf = G(1, R8, BEX, P0, M(1, PAY(1.0)))
for depth in (300, 400, 5000):
    gg = leaf
    for _ in range(depth):
        gg = rec(C.GROUP, uv(1) + gg)
    c = code_of(h + gg)
    if c == "RecursionError":
        finding("E", f"E1 nested GROUPs of depth {depth} ({len(gg)} B stream) crash the decoder with RecursionError, not an XFError. "
                     "eca.xf sec 3 says 'nesting depth needs no limit, because the registry bounds it'; GROUP-in-GROUP breaks that "
                     "and DESIGN sets no depth limit (a C reader overflows its stack)")
        break
    print(f"   depth {depth}: {c}")

R0 = xf.enc_repr({"t": "REPR", "etype": "f64", "dims": [0]})
bigin = C.enc_prov_tpl({"origin": "engine-output", "producer": "11" * 16, "op": "a"}, [os.urandom(32).hex() for _ in range(1000)], None)
for n in (1_000_000,):
    st = h + G(n, R0, BEX, P0, M(n, rec(C.PAYLOAD, b"")))
    tracemalloc.start()
    t0 = time.perf_counter()
    dec = C.decode(st)
    dt = time.perf_counter() - t0
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    per = len(xf.enc_message(C.inline(dec[0]), []))
    finding("E", f"E2 a {len(st)} B stream decodes to {len(dec)} values ({n * per / len(st):.0f}x expansion to inline bytes) in {dt:.1f} s, "
                 f"peak {peak / 2**20:.0f} MiB; the same 4-byte change of n to 2^32 means ~{dt * 4295:.0f} s and ~{peak * 4295 / 2**30:.0f} GiB. "
                 "The prototype enforces no budget (DESIGN weakness 10)")
    del dec
n = 2000
st = h + G(n, R0, BEX, bigin, M(n, rec(C.PAYLOAD, b"")))
per = len(xf.enc_message(C.inline(C.decode(h + G(1, R0, BEX, bigin, M(1, rec(C.PAYLOAD, b""))))[0]), []))
finding("E", f"E2b one 1000-digest INPUTS template + n={n} zero-cost members: {len(st)} B stream -> {n * per / 1e6:.0f} MB of inline VALUEs "
             f"({n * per / len(st):.0f}x); with n = 2^32 from the same {len(st) + 4} B: {2**32 * per / 1e12:.0f} TB")

times = {}
for L in (1500, 3000, 6000):
    provs = [C.enc_prov_tpl({"origin": "engine-output", "producer": f"{i:032x}", "op": "a"}, None, None) for i in range(L)]
    w = (L - 1).bit_length()
    sel = list(range(L))
    st = h + G(L, R8, BEX, *provs, M(L, rec(C.SEL, uv(2) + uv(w) + C.pack_bits(sel, w)), PAY(*[1.0] * L)))
    t0 = time.perf_counter()
    assert len(C.decode(st)) == L
    times[L] = (time.perf_counter() - t0, len(st))
r = times[6000][0] / times[1500][0]
(finding if r > 8 else ok)("E", f"E3 duplicate-template check is quadratic in the prototype: {', '.join(f'L={L}: {t:.2f}s ({b} B)' for L, (t, b) in times.items())} "
                                f"(x{r:.1f} for 4x templates); a hash set fixes it, but the spec text ('byte-identical to one in scope') should say so")

# RULE exact-mode cost: fast path (a=2^k, b=0) vs adversarial coefficients and subnormal elements
m = 40000
xs_fast = [random.Random(1).uniform(-1, 1) for _ in range(m)]
xs_slow = [math.ldexp(random.Random(2).random(), -1070) for _ in range(m)]
a_slow, b_slow = math.ldexp(0.7853981633974483, -1060), 1.2345678901234567e307
res = {}
for tag, xs_, a_, b__ in (("fast a=2^-53,b=0", xs_fast, 2.0**-53, 0.0), ("adversarial subnormal x, tiny odd a, huge b", xs_slow, a_slow, b_slow)):
    rule = C.Rule(0, a_, b__, 1)
    data = struct.pack(f"<{m}d", *xs_)
    eps = [rule.mag(x) for x in xs_]
    v = {"repr": {"etype": "f64", "dims": [m]}, "bound": {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "element", "mtype": "f64", "eps": eps},
         "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}, "data": data}
    st = h + G(1, xf.enc_repr({"t": "REPR", "etype": "f64", "dims": [m]}), C.enc_bound_tpl({**v["bound"], "eps": []}, rule.body()), P0, M(1, rec(C.PAYLOAD, data)))
    t0 = time.perf_counter()
    d = C.decode(st)
    res[tag] = (time.perf_counter() - t0) / m * 1e6
    assert S.same([v], d)[0]
    x, an, ad, bn, bd = xs_[0], *a_.as_integer_ratio(), *b__.as_integer_ratio()
    xn, xd = abs(x).as_integer_ratio()
    res[tag + " bits"] = max((xn * an * bd + bn * xd * ad).bit_length(), (xd * ad * bd).bit_length())
t0 = time.perf_counter()
xf.decode_stream(xf.encode_stream([B.HELLO, C.inline(v)]))
inline_us = (time.perf_counter() - t0) / m * 1e6
finding("E", f"E4 RULE exact mode costs {res['fast a=2^-53,b=0']:.2f} us/element on the fast path and "
             f"{res['adversarial subnormal x, tiny odd a, huge b']:.2f} us/element with adversarial coefficients "
             f"(integers of {res['adversarial subnormal x, tiny odd a, huge b bits']} bits, DESIGN sec 7 says 'at most about 2,300'); "
             f"decoding the same value inline with explicit f64 magnitudes: {inline_us:.2f} us/element. Every reader that checks a bound "
             "or MAGX canonicality pays it; the draft.2 'zero-copy decode' property is lost for RULE members")


# sibling references move hashing from the one encoder to every decoder that expands lineage
vals = W.W7(30, 60000)
sg, il = C.encode(vals), B.Inline.encode(vals)
t0 = time.perf_counter(); C.decode(sg); t_sg = time.perf_counter() - t0
t0 = time.perf_counter(); B.Inline.decode(il); t_il = time.perf_counter() - t0
hashed = sum(len(v['data']) for v in vals[:-1]) / 1e6
print(f"   E5 (estimate) W7(30 x f64[60000]) chain: this Python decode is {t_sg:.3f} s scoped-groups vs {t_il:.3f} s inline (inline pays hex "
      f"conversion), but expansion SHA-256s {hashed:.1f} MB of sibling data on every decode where inline carries 32-byte digests. With SPEC "
      f"sec 11's Go figures (SHA-256 ~4.5 ms per 8 MB, zero-copy decode ~1 us) that is ~{hashed / 8 * 4.5:.0f} ms vs microseconds in a "
      "compiled reader that needs lineage; memoised (DESIGN sec 7), so bounded by the payload")


# ======================================================================= F ==
print("\n== F. DESIGN.md claims vs code")
Pn = xf.enc_prov({"t": "PROV", "origin": "engine-output", "producer": "11" * 16, "op": "a", "notes": ["kept?"],
                  "unknown": [{"t": 0x7F, "v": 1, "body": "c0ffee"}]})
Bn = xf.enc_bound({"kind": "exact", "sense": "forward", "derivation": "certified", "notes": ["bound note"]})
st = h + G(1, R8, Bn, Pn, M(1, PAY(1.0)))
ex = C.expand(st)[0]
d2 = xf.decode_message(ex)
if b"kept?" not in ex or b"\xc0\xff\xee" not in ex or b"bound note" not in ex:
    finding("F", "F1 DESIGN sec 1-2: templates 'byte-for-byte the records a draft.2 VALUE would carry, children included (... NOTE, unknown "
                 "safe-to-ignore children)' and the expanded REPR/BOUND/PROV is 'the selected template, unchanged'. The prototype drops template "
                 f"NOTE and unknown copy-safe children on decode/expand (expanded VALUE prov = {json.dumps({k: d2['prov'][k] for k in d2['prov'] if k != 't'})[:90]}). "
                 "Rule 5.2/5.3 require copy-safe unknown children (0x7F here) to survive; the RichValue harness cannot see this")
z = h + G(1, xf.enc_repr({"t": "REPR", "etype": "f64", "dims": [0]}), C.enc_bound_tpl(ELS, uv(C.COLUMN)), P0, M(1, rec(C.MAGCOL, uv(0)), rec(C.PAYLOAD, b"")))
z_missing = h + G(1, xf.enc_repr({"t": "REPR", "etype": "f64", "dims": [0]}), C.enc_bound_tpl(ELS, uv(C.COLUMN)), P0, M(1, rec(C.PAYLOAD, b"")))
finding("F", f"F2 an EMPTY MAGCOL (form 0, zero magnitudes) is required for COLUMN members with zero granules: with it {code_of(z)}, "
             f"without it {code_of(z_missing)}; packed form 1 is {code_of(h + G(1, xf.enc_repr({'t': 'REPR', 'etype': 'f64', 'dims': [0]}), C.enc_bound_tpl(EL8, uv(C.COLUMN)), P0, M(1, rec(C.MAGCOL, uv(1) + uv(0) + uv(0)), rec(C.PAYLOAD, b''))))}. "
             "The summary lists 'empty column' under E_NONCANONICAL, and the encoder never emits one (sec A zero_elem_column under SUBGROUP)")


# ======================================================================= G ==
print("\n== G. economy realism (metadata bytes per value; not a losslessness issue)")


def meta(enc, vals):
    b = enc(vals)
    return (len(b) - S.payload_bytes(vals)) / len(vals)


def lz(vals):
    raw = b"".join(bytes(v["data"]) for v in vals)
    return (len(lzma.compress(B.Inline.encode(vals), preset=9)) - len(lzma.compress(raw, preset=9))) / len(vals)


rng = random.Random(21)
half_ulp, gamma = [], []
for i in range(5000):
    x = rng.uniform(-1e3, 1e3)
    half_ulp.append(W.scalar(x, W.b_abs([math.ulp(x) / 2]), W.ENGINES[0], "arith.add"))
    k = rng.randint(1, 1000)
    g_ = math.nextafter(math.nextafter(k * 2.0**-53, math.inf) * abs(x), math.inf)  # gamma-style per-value coefficient, BA64
    gamma.append(W.scalar(x, W.b_abs([g_]), W.ENGINES[0], "linalg.dot"))
ext = []
for i in range(5000):
    v = W.scalar(rng.uniform(-1, 1), W.b_abs([0.0]), W.ENGINES[0], "arith.mul", inputs=[os.urandom(32).hex(), os.urandom(32).hex()])
    ext.append(v)
het = hetero(1500, 22)
rows = []
for tag, vals in (("W1 with half-ulp bounds", half_ulp), ("W1 with per-value gamma_k*|x| (BA64)", gamma), ("lineage to 2 external digests", ext),
                  ("heterogeneous (hetero, 1500)", het), ("W1 as published (RU(|x|*2^-53))", W.W1(5000))):
    sg = meta(C.encode, vals)
    il = meta(B.Inline.encode, vals)
    df = meta(B.Defs.encode, vals)
    rows.append((tag, sg, il, df, lz(vals)))
    print(f"   {tag:42s} scoped-groups {sg:8.2f}   xf-inline {il:8.2f}   xf-defs {df:8.2f}   inline+lzma {rows[-1][4]:8.2f}")
finding("G", "G1 the sub-byte scalar figures need either an exact RU(|x|*a+b) fit or few distinct magnitudes: "
        + "; ".join(f"{t}: {s_:.2f} B/value (inline {il_:.2f}, lzma {z:.2f})" for t, s_, il_, _, z in rows[:4])
        + f"; vs {rows[4][1]:.3f} on the published W1. Per-value coefficients put the floor at the magnitude (8 B, = lzma); external "
          "lineage keeps the 32-byte digest; heterogeneous traffic is within 5% of inline and worse than lzma")

print(f"\n{len(FIND)} finding(s), {len(PASSED)} pass(es)")
