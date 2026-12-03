"""Workloads for the economy investigation, in rich form (semantics.RichValue).

Deterministic (fixed seeds). Each models a traffic pattern ECA expects:
  W1 scalar results from one engine, certified per-value bounds, no lineage
  W2 scalar results with lineage: each value cites two earlier values by digest
  W3 supervisor decisions: tiny i8 values from Tier 1, identical modelled prob.abs bound
  W4 mixed scalars: 4 engines x 3 ops interleaved, bounds of 4 kinds
  W5 vectors f32[1000] with a uniform per-element relative bound (rich per-element semantics)
  W6 analog outputs f32[1000] with per-element bounds that vary (noise model), e8 magnitudes
  W7 iterative refinement trace: 50 iterates f64[1000], shrinking tensor bound, lineage to the previous iterate and the inputs
  W8 one f64[1000,1000] matrix with a tensor bound (control: overhead already ~0)
  W9 the strict rich form (2026-11-30): NOTE and unknown safe-to-ignore children at every level
     (VALUE, REPR, AFFINE, BOUND, PROV, INPUTS, VERIFIED, DIGEST), skipped NOTE and EVIDENCE records,
     known safe-to-ignore types where their parent does not allow them, explicit empty lineage
     (inputs: []), a -0.0 AFFINE scale. Five families of 'templated' metadata, so an encoder that
     shares templates must carry their children through expansion, plus per-value children.
  W10 heterogeneous adversarial mix gathered from the four panel reviewers' review_test.py corpora
     (ported here, deterministic, standard library + ref/xf.py only), with the harness gaps they
     reported: every etype, dims 0, rank 0 and 32, all kinds/granularities/mtypes, backward sense,
     NaN payloads, -0.0 data, subnormals, inf magnitudes, AFFINE -0.0 scales, trit5 padding, 100 kB
     and odd op names, thousands of producers, external/forward/self/cyclic/duplicate/empty lineage,
     seeds, attestations, value DIGESTs, and the NOTE/unknown children of ICX D1/D2, scoped F1 and
     shared-descriptors B3.

Every workload is valid eca.xf draft.2: baselines.validate(values) encodes it inline, decodes it
with the reference reader and gets the same values back (bench.py checks this before measuring).
"""
from __future__ import annotations

import copy
import hashlib
import math
import random
import struct

import semantics as S
from semantics import xf

ENGINES = ["11" * 16, "22" * 16, "33" * 16, "44" * 16]


def f64(x):
    return struct.pack("<d", x)


def up_pow2(x):
    """Round x >= 0 up to a power of two (so e8 encodes it exactly)."""
    if x == 0:
        return 0.0
    m, e = math.frexp(x)
    return math.ldexp(1.0, e if m != 0.5 else e - 1)


def b_abs(eps, der="certified", gran="tensor", mtype="f64", norm="max", block=None):
    b = {"kind": "abs", "sense": "forward", "derivation": der, "norm": norm, "gran": gran, "mtype": mtype, "eps": list(eps)}
    if block is not None:
        b["block"] = block
    return b


def scalar(x, bound, producer, op, inputs=None, etype="f64"):
    p = {"origin": "engine-output", "producer": producer, "op": op}
    if inputs:
        p["inputs"] = inputs
    return {"repr": {"etype": etype, "dims": []}, "bound": bound, "prov": p, "data": f64(x)}


def W1(n=10000):
    rng = random.Random(1)
    out = []
    for i in range(n):
        x = rng.uniform(-1e3, 1e3)
        out.append(scalar(x, b_abs([abs(x) * 2.0**-53]), ENGINES[0], "arith.add"))
    return out


def W2(n=10000):
    rng = random.Random(2)
    out, digs = [], []
    for i in range(n):
        x = rng.uniform(-1, 1)
        ins = [digs[rng.randrange(len(digs))], digs[rng.randrange(len(digs))]] if len(digs) >= 2 else None
        v = scalar(x, b_abs([abs(x) * 2.0**-52]), ENGINES[0], "arith.mul", inputs=ins)
        out.append(v)
        digs.append(S.digest(v))
    return out


def W3(n=10000):
    rng = random.Random(3)
    out = []
    for i in range(n):
        q = rng.choice([0, 0, 0, 1, 2, 3, 4])  # action code
        b = {"kind": "prob.abs", "sense": "forward", "derivation": "modelled", "norm": "max", "gran": "tensor",
             "mtype": "e8", "eps": [0.0], "delta": 0.01, "scope": "joint"}
        out.append({"repr": {"etype": "i8", "dims": []}, "bound": b,
                    "prov": {"origin": "engine-output", "producer": ENGINES[3], "op": "x-sq0.tier1.route"},
                    "data": struct.pack("<b", q)})
    return out


def W4(n=10000):
    rng = random.Random(4)
    ops = ["arith.add", "arith.mul", "linalg.matvec"]
    out = []
    for i in range(n):
        x = rng.uniform(-10, 10)
        e = rng.randrange(4)
        k = rng.randrange(4)
        if k == 0:
            b = b_abs([abs(x) * 2.0**-52])
        elif k == 1:
            b = {"kind": "rel", "sense": "forward", "derivation": "modelled", "norm": "max", "gran": "tensor", "mtype": "f32", "eps": [2.0**-20]}
        elif k == 2:
            b = {"kind": "prob.abs", "sense": "forward", "derivation": "measured", "norm": "max", "gran": "tensor", "mtype": "e8",
                 "eps": [up_pow2(abs(x) * 1e-3)], "delta": 1e-6, "scope": "joint"}
        else:
            b = {"kind": "exact", "sense": "forward", "derivation": "certified"}
        out.append(scalar(x, b, ENGINES[e], ops[rng.randrange(3)]))
    return out


def W5(n=1000, m=1000):
    rng = random.Random(5)
    out = []
    for i in range(n):
        data = struct.pack(f"<{m}f", *[rng.uniform(-1, 1) for _ in range(m)])
        b = {"kind": "rel", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "element", "mtype": "f32", "eps": [2.0**-22] * m}
        out.append({"repr": {"etype": "f32", "dims": [m]}, "bound": b,
                    "prov": {"origin": "engine-output", "producer": ENGINES[1], "op": "linalg.matvec"}, "data": data})
    return out


def W6(n=100, m=1000):
    rng = random.Random(6)
    out = []
    for i in range(n):
        xs = [rng.uniform(-1, 1) for _ in range(m)]
        data = struct.pack(f"<{m}f", *xs)
        eps = [up_pow2(abs(x) * 0.02 + 1e-4) for x in xs]  # noise model: 2% relative + floor
        b = {"kind": "abs", "sense": "forward", "derivation": "modelled", "norm": "max", "gran": "element", "mtype": "e8", "eps": eps}
        out.append({"repr": {"etype": "f32", "dims": [m]}, "bound": b,
                    "prov": {"origin": "engine-output", "producer": ENGINES[2], "op": "linalg.matvec", "seed": f"{i:016x}"}, "data": data})
    return out


def W7(n=50, m=1000):
    rng = random.Random(7)
    A = {"repr": {"etype": "f64", "dims": [m, m]}, "data": b"\x00" * 16}  # stand-in: only its digest matters
    dA = "aa" * 32
    db = "bb" * 32
    out, prev = [], None
    x = [rng.uniform(-1, 1) for _ in range(m)]
    for i in range(n):
        x = [xi + rng.uniform(-1, 1) * 2.0**-(i + 4) for xi in x]
        v = {"repr": {"etype": "f64", "dims": [m]}, "bound": b_abs([2.0**-(i + 2)], der="certified", norm="max"),
             "prov": {"origin": "engine-output" if i else "fallback-output", "producer": ENGINES[0], "op": "linalg.solve",
                      "inputs": [dA, db] + ([prev] if prev else [])},
             "data": struct.pack(f"<{m}d", *x)}
        out.append(v)
        prev = S.digest(v)
    return out


def W8():
    rng = random.Random(8)
    m = 1000
    data = struct.pack(f"<{m * m}d", *[i / 7.0 for i in range(m * m)])
    return [{"repr": {"etype": "f64", "dims": [m, m]}, "bound": b_abs([1e-12]),
             "prov": {"origin": "engine-output", "producer": ENGINES[0], "op": "linalg.matmul"}, "data": data}]


# ------------------------------------------------------------------ strict-form helpers --
# Child records in the rich form (semantics.py): a NOTE is a str (decoded) or a REC; "unknown" lists
# RECs. A REC is {"t": type, "v": version, "body": hex}, the Appendix A form of a skipped record.

U_PLAIN = 0x7D   # id 31, safe-to-ignore, not copy-safe; no registered or candidate type uses id 31
U_COPY = 0x7F    # id 31, safe-to-ignore, copy-safe
U_COPY2 = 0x103  # id 64, safe-to-ignore, copy-safe
U_WIDE = 0x4001  # id 4096, safe-to-ignore: a type number that needs a 2-byte uvarint
U_ICX = 0x17D    # the unknown BOUND child of the implicit-context review (D1)
T_EVIDENCE, T_SEED, T_VERIFIED, T_NOTE = 0x4D, 0x51, 0x55, 0x3F


def rec(t, body=b"", v=1):
    """A skipped safe-to-ignore record, kept byte for byte."""
    return {"t": t, "v": v, "body": bytes(body).hex()}


SKIP_NOTE_V2 = rec(T_NOTE, "a NOTE of a later version".encode(), v=2)
SKIP_NOTE_UTF8 = rec(T_NOTE, b"\xff\xfe not UTF-8")          # malformed: skipped under SPEC 3 rule 8
SKIP_EV_UTF8 = rec(T_EVIDENCE, b"\xc3")                       # a lone UTF-8 lead byte
SKIP_EV_V3 = rec(T_EVIDENCE, b"M-future-evidence", v=3)
SKIP_SEED_V2 = rec(T_SEED, b"\xab\xcd", v=2)                  # in PROV: known type, unknown version
SKIP_VERIFIED = rec(T_VERIFIED, bytes.fromhex("99" * 16) + b"\x05")  # verdict 5 is outside the domain
P0 = "00" * 16


def mag(x, mt):
    """x rounded up into mtype mt (uncertainty Rule 7.2), in diagnostic form, so the rich value is exact."""
    if x == "inf" or x == math.inf:
        return "inf"
    return xf._diag(xf.dec_mag(xf.enc_mag(float(x), xf.MTYPE_CODE[mt]), xf.MTYPE_CODE[mt], 0))


def bound(kind, gran="tensor", mt="f64", eps=(), norm="max", block=None, der="certified", sense="forward", **kw):
    b = {"kind": kind, "sense": sense, "derivation": der}
    if kind not in ("exact", "unknown"):
        b.update(norm=norm, gran=gran, mtype=mt)
        if block is not None:
            b["block"] = list(block)
        if kind == "dist.moments":
            b["mu"], b["sigma"] = list(kw.pop("mu")), list(kw.pop("sigma"))
            b["family"], b["corr"] = kw.pop("family", "gaussian"), kw.pop("corr", "independent")
        else:
            b["eps"] = list(eps)
    b.update(kw)
    return b


def value(etype, dims, data, bnd, op="arith.add", producer=ENGINES[0], origin="engine-output", **prov):
    return {"repr": {"etype": etype, "dims": list(dims)}, "bound": bnd,
            "prov": {"origin": origin, "producer": producer, "op": op, **prov}, "data": bytes(data)}


def trit5(trits):
    """trit5 packing: 5 trits per byte, first trit most significant, padding trits are 0 (digit 1)."""
    out = bytearray()
    ts = list(trits) + [0] * (-len(trits) % 5)
    for i in range(0, len(ts), 5):
        out.append(sum((t + 1) * 3 ** (4 - k) for k, t in enumerate(ts[i:i + 5])))
    return bytes(out)


def floats(rng, et, n, special=0.0):
    """n elements of a float etype; with probability `special` a NaN, inf, -0.0, subnormal or huge value."""
    sp = [math.nan, math.inf, -math.inf, -0.0, 0.0, 5e-324, -1e-310, 2.2250738585072014e-308, 1e300, -1e-40]
    out = b""
    for _ in range(n):
        x = rng.choice(sp) if rng.random() < special else rng.uniform(-1, 1) * 10.0 ** rng.randint(-6, 6)
        if et == "f64":
            out += struct.pack("<d", x)
            continue
        fmt = "<e" if et == "f16" else "<f"
        try:
            b = struct.pack(fmt, x)
        except OverflowError:
            b = struct.pack(fmt, math.copysign(math.inf, x))
        out += b[2:] if et == "bf16" else b  # bf16: the high half of binary32
    return out


ETYPES = ["f64", "f32", "f16", "bf16", "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64", "trit5"]
FLOATS = ("f64", "f32", "f16", "bf16")


def data_for(rng, et, dims, special=0.0):
    n = xf.elem_count(dims)
    if et in FLOATS:
        return floats(rng, et, n, special)
    if et == "trit5":
        return trit5([rng.choice([-1, 0, 1]) for _ in range(n)])
    return rng.randbytes(xf.data_size(xf.ETYPE_CODE[et], dims))


def affine(rng, dims, scales=(-0.0, 0.0, 0.5, 1.0, -2.25, 3.0)):
    gran = rng.choice(["tensor", "block"]) if dims else "tensor"
    a = {"stype": rng.choice(["f64", "f32", "f16"]), "gran": gran}
    if gran == "block":
        a["block"] = [rng.randint(1, 3) for _ in dims]
    fmt = {"f64": "<d", "f32": "<f", "f16": "<e"}[a["stype"]]
    a["scales"] = [struct.unpack(fmt, struct.pack(fmt, rng.choice(scales)))[0]
                   for _ in range(xf.granule_count(gran, dims, a.get("block")))]
    return a


def rnd_bound(rng, dims, op, kind=None):
    """Any valid bound for this shape: every kind, granularity and mtype; backward sense for linalg.solve."""
    kind = kind or rng.choice(xf.KINDS)
    b = {"kind": kind, "sense": "forward", "derivation": rng.choice(xf.DERIVS)}
    if rng.random() < 0.2:
        b["evidence"] = [rng.choice(["", "log:42", "zażółć ✓", "x" * rng.randint(1, 300)]) for _ in range(rng.randint(1, 3))]
    if kind in ("exact", "unknown"):
        return b
    mt = rng.choice(["f64", "f32", "f16", "e8"])
    gran = rng.choice(["tensor", "element", "block"])
    b.update(norm="max" if kind == "dist.moments" else rng.choice(xf.NORMS), gran=gran, mtype=mt)
    if gran == "block":
        b["block"] = [rng.randint(1, 4) for _ in dims]
    g = xf.granule_count(gran, dims, b.get("block"))
    if op == "linalg.solve" and kind in ("abs", "prob.abs") and rng.random() < 0.5:
        b["sense"], b["gran"], g = "backward", "tensor", 2
        b.pop("block", None)

    def m():
        r = rng.random()
        return "inf" if r < 0.08 else 0.0 if r < 0.15 else mag(abs(rng.choice([rng.uniform(0, 10), 5e-324,
                                                                             math.ldexp(rng.random(), rng.randint(-1074, 1023))])), mt)
    if kind == "dist.moments":
        b["mu"], b["sigma"] = [m() for _ in range(g)], [m() for _ in range(g)]
        b["family"], b["corr"] = rng.choice(xf.FAMILIES), rng.choice(xf.CORRS)
    else:
        b["eps"] = [m() for _ in range(g)]
    if kind in ("prob.abs", "prob.rel"):
        b["delta"] = rng.choice([0.0, 1.0, 5e-324, 1e-300, 0.5, rng.random()])
        b["scope"] = rng.choice(xf.SCOPES)
    return b


# ----------------------------------------------------------------------------------- W9 --

def W9(n=3000):
    rng = random.Random(9)
    out, digs = [], []
    for i in range(n):
        f = i % 5
        if f == 0:  # scalars whose shared REPR, BOUND and PROV all carry children (template NOTE/unknown)
            x = rng.uniform(-1e3, 1e3)
            v = value("f64", [], f64(x), b_abs([abs(x) * 2.0**-53]))
            v["repr"].update(notes=["unit: m/s"], unknown=[rec(U_COPY2, b"\x01si")])
            v["bound"].update(notes=["gamma_1 model, engine descriptor 4.2", SKIP_NOTE_V2], unknown=[rec(U_COPY, b"bound-ext")])
            v["prov"].update(notes=["batch 7"], unknown=[rec(U_PLAIN)])  # an unknown child with an empty body
            if i % 7 == 0:
                v["prov"]["notes"].append(f"retry {i}")  # a per-value child inside a templated field
        elif f == 1:  # quantized i8[4,4]: AFFINE with -0.0 scale and its own children; INPUTS and VERIFIED children
            q = [rng.randint(-128, 127) for _ in range(16)]
            sc = [0.5, -0.0, 2.0**-7, 3.0]
            eps = [mag(abs(qq) * 2.0**-8, "e8") if qq else 0.0 for qq in q]
            v = value("i8", [4, 4], struct.pack("<16b", *q), bound("abs", "element", "e8", eps), op="q.matvec", producer=ENGINES[1])
            v["repr"]["affine"] = {"stype": "f64", "gran": "block", "block": [2, 2], "scales": sc,
                                   "notes": ["per-tile scale"], "unknown": [rec(U_PLAIN, b"\x00\x01")]}
            v["repr"]["notes"] = ["int8 weights"]
            v["bound"].update(notes=["q8 rounding"], unknown=[rec(T_SEED, b"\x12\x34")])  # SEED where BOUND does not allow it
            v["prov"]["inputs"] = [digs[-1], digs[-2]] if len(digs) >= 2 else ["aa" * 32, "bb" * 32]
            v["prov"]["inputs_children"] = {"notes": ["operands: W, x"], "unknown": [rec(U_COPY, b"in")]}
            v["prov"]["verified"] = {"verifier": "77" * 16, "verdict": "pass", "notes": ["checked by V1"], "unknown": [rec(U_PLAIN, b"att")]}
        elif f == 2:  # probabilistic bound, skipped EVIDENCE and NOTE records, explicit empty lineage, a DIGEST with children
            xs = [rng.uniform(-1, 1) for _ in range(8)]
            d = struct.pack("<8f", *xs)
            eps = [mag(abs(x) * 2.0**-20, "f32") for x in struct.unpack("<8f", d)]
            v = value("f32", [8], d, bound("prob.abs", "element", "f32", eps, delta=0.01, scope="each", der="measured",
                                           evidence=["M-formal-0045", SKIP_EV_UTF8, "évidence ✓", SKIP_EV_V3],
                                           notes=[SKIP_NOTE_UTF8, "two-sided"]),
                      op="", producer=P0, origin="program-input", inputs=[], seed=f"{i:08x}")
            v["prov"]["inputs_children"] = {"notes": ["no inputs: program input"]}
            v["digest"] = {"hex": "auto", "notes": ["digest by writer"], "unknown": [rec(U_COPY, b"d")]}
            v["notes"] = ["value-level note", f"seq {i}"]
            v["unknown"] = [rec(U_PLAIN, bytes([i % 256])), rec(U_WIDE, b"wide")]
            if i % 3 == 0:
                v["unknown"].append(rec(T_EVIDENCE, b"evidence where VALUE does not allow it"))
        elif f == 3:  # dist.moments over trit5 with AFFINE; skipped known children in PROV
            ts = [rng.choice([-1, 0, 1]) for _ in range(7)]
            mu = [2.0**-3 if t else 0.0 for t in ts]
            sg = ["inf" if k == i % 7 else 2.0**-6 for k in range(7)]
            v = value("trit5", [7], trit5(ts), bound("dist.moments", "element", "e8", mu=mu, sigma=sg, der="modelled",
                                                      notes=["sigma from calibration"]),
                      op="q.ternary", producer=ENGINES[2], origin="conversion")
            v["repr"]["affine"] = {"stype": "f32", "gran": "tensor", "scales": [0.75], "notes": [SKIP_NOTE_V2]}
            v["prov"]["unknown"] = [rec(T_EVIDENCE, b"evidence where PROV does not allow it"), SKIP_SEED_V2, SKIP_VERIFIED]
        else:  # exact / unknown kinds, all-skipped evidence, odd note texts, zero and inf magnitudes
            if i % 2:
                v = value("f64", [3], f64(1.0) + f64(-0.0) + f64(i), bound("abs", "element", "e8", [0.0, "inf", 2.0**-10],
                                                                         unknown=[rec(U_ICX)]))
            else:
                v = value("f64", [3], f64(i) + f64(math.nan) + f64(math.inf), bound("exact", evidence=[SKIP_EV_UTF8]))
            v["repr"]["unknown"] = [rec(T_VERIFIED, b"verified where REPR does not allow it")]
            v["prov"]["notes"] = ["a\x00b", "zażółć ✓ \U0001F600", ""]
            v["notes"] = [""]
        out.append(v)
        digs.append(S.digest(v))
    return out


# ---------------------------------------------------------------------------------- W10 --
# Ported from the panel reviewers' corpora (candidates/*/review_test.py). Each part names its origin;
# os.urandom is replaced by a seeded generator, candidate-specific rule magnitudes by mag().

def _sg_hetero(rng, n=150):  # scoped-groups hetero(): every value distinct, defeats sharing
    out, digs = [], []
    for _ in range(n):
        et = rng.choice(ETYPES)
        dims = [rng.randint(0, 4) for _ in range(rng.randint(0, 3))]
        op = rng.choice(["linalg.solve", "arith.add", "", "x-" + "o" * rng.randint(0, 50), "ö∂ƒ.op"])
        p = {"origin": rng.choice(xf.ORIGINS), "producer": rng.randbytes(16).hex(), "op": op}
        r = rng.random()
        if r < 0.15:
            p["inputs"] = []
        elif r < 0.6:
            p["inputs"] = [rng.choice(digs) if digs and rng.random() < 0.6 else rng.randbytes(32).hex() for _ in range(rng.randint(1, 4))]
        if rng.random() < 0.3:
            p["seed"] = rng.randbytes(rng.choice([0, 1, 8, 33])).hex()
        if rng.random() < 0.2:
            p["verified"] = {"verifier": rng.randbytes(16).hex(), "verdict": rng.choice(xf.VERDICTS)}
        v = {"repr": {"etype": et, "dims": dims}, "bound": rnd_bound(rng, dims, op), "prov": p, "data": data_for(rng, et, dims, 0.3)}
        if et not in FLOATS and rng.random() < 0.3:
            v["repr"]["affine"] = affine(rng, dims)
        out.append(v)
        digs.append(S.digest(v))
    return out


def _sg_edge_shapes(rng):  # scoped-groups edge_shapes(): dims 0, rank 0, blocks larger than the tensor
    out = []
    for dims in ([], [0], [0, 3], [3, 0], [1], [1, 1, 1], [5, 7], [2, 0, 2]):
        for gran, blk in (("tensor", None), ("element", None), ("block", [1] * len(dims)), ("block", [7] * len(dims)), ("block", [2] * len(dims))):
            for et in ("f64", "f32", "i32", "u8", "trit5"):
                g = xf.granule_count(gran, dims, blk)
                out.append(value(et, dims, data_for(rng, et, dims, 0.3),
                                 bound("abs", gran, "f64", [mag(rng.uniform(0, 4), "f64") for _ in range(g)], norm="l2", block=blk)))
    return out


def _sg_moments_prob_backward(rng, n=60):
    out = []
    for i in range(n):
        k, dims = i % 4, [rng.randint(0, 5)]
        if k == 0:
            b = rnd_bound(rng, dims, "x", "dist.moments")
        elif k == 1:
            b = rnd_bound(rng, dims, "x", rng.choice(["prob.abs", "prob.rel"]))
        elif k == 2:
            mt = rng.choice(["f64", "e8"])
            b = bound(rng.choice(["abs", "prob.abs"]), "tensor", mt, [mag(rng.random(), mt), mag(1e-12, mt)], norm=rng.choice(xf.NORMS), sense="backward")
            if b["kind"] == "prob.abs":
                b["delta"], b["scope"] = rng.random(), rng.choice(xf.SCOPES)
        else:
            b = bound("rel", "element", "e8", ["inf"] * dims[0], norm="l1", der="claimed")
        out.append(value("f64", dims, data_for(rng, "f64", dims, 0.3), b, op="linalg.solve" if k == 2 else "stat.mean", producer="33" * 16))
    return out


def _sg_affine_trit(rng, n=60):
    out = []
    for _ in range(n):
        et = rng.choice(["trit5", "i8", "u16", "i64"])
        dims = [rng.randint(0, 7), rng.randint(1, 3)]
        v = value(et, dims, data_for(rng, et, dims), bound("abs", "element", "e8", [mag(math.ldexp(1.0, rng.randint(-126, 127)), "e8")
                                                                                   for _ in range(xf.elem_count(dims))]),
                  op="q.ternary", producer="44" * 16, origin="conversion")
        v["repr"]["affine"] = affine(rng, dims)
        out.append(v)
    return out


def _sg_lineage_tricks(rng, n=120):  # self, forward, 2-cycle, empty, repeated external, 60 inputs, none
    base = [value("f64", [], f64(float(i % 25)), b_abs([(i % 25) * 2.0**-53]), producer="55" * 16) for i in range(n)]
    digs = [S.digest(v) for v in base]
    ext = [rng.randbytes(32).hex() for _ in range(20)]
    for i, v in enumerate(base):
        k = i % 8
        ins = ([digs[i]], [digs[min(n - 1, i + 1 + rng.randrange(20))]], [digs[i ^ 1]], [], [ext[rng.randrange(20)]] * 3,
               [rng.choice(digs[:i + 1]) for _ in range(60)], None, [digs[rng.randrange(max(1, i))], ext[0]])[k]
        if ins is not None:
            v["prov"]["inputs"] = ins
    return base


def _sg_seeds(rng):  # empty seeds, long seeds, a counter that wraps
    out = []
    for i in range(60):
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
        out.append(value("u8", [], bytes([i]), bound("exact", der="claimed"), op="rng.draw", producer="66" * 16, **p))
    return out + [value("u8", [], bytes([i]), bound("exact", der="claimed"), op="rng.draw", producer="66" * 16,
                        seed=((2**16 - 3 + i) % 2**16).to_bytes(2, "big").hex()) for i in range(10)]


def _sg_zero_elem_column():
    v = lambda dims, eps: value("i64", dims, b"\x01" * (8 * xf.elem_count(dims)), bound("abs", "element", "f64", eps, der="measured"),
                                op="count", producer="77" * 16)
    return [v([0], []) for _ in range(5)] + [v([2], [1.0, 2.0]), v([2], [3.0, 4.0]), v([3], [5.0, 6.0, 7.0])]


def _sg_template_children():  # scoped-groups F1: PROV template NOTE + unknown copy-safe child, BOUND template NOTE
    out = []
    for i in range(30):
        v = value("f64", [], f64(i / 3), b_abs([2.0**-40]), notes=["kept?"], unknown=[rec(U_COPY, b"\x01")])
        v["bound"]["notes"] = ["bound template note"]
        out.append(v)
    return out


def _cb_rnd_values(rng, n=200):  # columnar-batches rnd_values(het=True, lineage=True, digests=True)
    ops = ["arith.add", "arith.mul", "linalg.solve", "linalg.matvec", ""]
    prods = [rng.randbytes(16).hex() for _ in range(4)]
    vals = []
    for _ in range(n):
        et = rng.choice(ETYPES)
        rank = rng.choice([0, 0, 1, 1, 2, 3])
        dims = [rng.choice([0, 1, 2, 3, 5]) for _ in range(rank)]
        op = rng.choice(ops)
        p = {"origin": rng.choice(xf.ORIGINS), "producer": rng.choice(prods), "op": op}
        if rng.random() < 0.3:
            p["seed"] = rng.randbytes(rng.randrange(0, 12)).hex()
        if rng.random() < 0.1:
            p["verified"] = {"verifier": "77" * 16, "verdict": rng.choice(xf.VERDICTS)}
        v = {"repr": {"etype": et, "dims": dims}, "bound": rnd_bound(rng, dims, op), "prov": p, "data": data_for(rng, et, dims, 0.15)}
        if et not in FLOATS and rng.random() < 0.5:
            v["repr"]["affine"] = affine(rng, dims, (0.5, -0.0, 1e-5, 3.0, -2.25))
        if rng.random() < 0.5:
            v["digest"] = True
        vals.append(v)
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
            ins.append(ins[0])  # duplicate input
        v["prov"]["inputs"] = ins
    vals[0]["prov"]["inputs"], vals[1]["prov"]["inputs"] = [digs[1]], [digs[0]]  # a lineage cycle
    return vals


def _empty_lineage_alone():
    """columnar-batches A-empty-inputs and shared-descriptors A23: explicit empty lineage in a part where no
    value has inputs or a DIGEST (in a mix, another value's lineage can hide an encoder that drops it)."""
    return ([value("f64", [], f64(k), bound("exact"), inputs=[]) for k in range(2)] +
            [value("f64", [], f64(k), bound("exact"), origin="program-input", op="", producer=P0, inputs=[]) for k in range(5)])


def _nan(bits):
    return struct.pack("<Q", bits)


def _ic_cases(rng):  # implicit-context cases()
    out = []
    out += [value("f64", [0], b"", bound("abs", "tensor", "f64", [0.5])), value("f32", [3, 0], b"", bound("rel", "element", "f32", [])),
            value("i8", [0, 5], b"", bound("abs", "block", "e8", [], block=[2, 2])), value("trit5", [0], b"", bound("abs", "tensor", "e8", ["inf"])),
            value("u16", [0], b"", bound("dist.moments", "element", "f16", mu=[], sigma=[])),
            value("f64", [0], b"", bound("prob.abs", "tensor", "e8", [0.0], delta=0.5, scope="each"))] * 2
    out += [value("f64", [], f64(x), bound("abs", "block", "f64", [abs(x) * 2.0**-52], block=[])) for x in (3.0, -0.0, 1e300, 5e-324)] * 3
    for i in range(20):  # non-finite data with NaN payloads; a finite bound on a non-finite element
        xs = [f64(rng.uniform(-8, 8)) for _ in range(8)]
        xs[i % 8] = [f64(math.nan), f64(math.inf), f64(-math.inf), _nan(0x7FF8000000000123), _nan(0xFFF0000000000001)][i % 5]
        eps = [mag(abs(struct.unpack("<d", x)[0]) * 2.0**-20, "e8") if math.isfinite(struct.unpack("<d", x)[0]) else "inf" for x in xs]
        if i % 7 == 0:
            eps[i % 8] = 1.0
        out.append(value("f64", [8], b"".join(xs), bound("abs", "element", "e8", eps)))
    out += [value("f64", [3], f64(1) + f64(2) + f64(3), bound("abs", "element", m, ["inf"] * 3)) for m in ("f64", "f32", "f16", "e8")]
    out += [value("f64", [2], f64(-0.0) + f64(0.0), bound("abs", "element", "f64", [2.0**-60] * 2)),
            value("f32", [1], struct.pack("<f", -0.0), bound("rel", "tensor", "f32", [0.0])),
            value("f16", [1], struct.pack("<e", -0.0), bound("abs", "element", "f16", [0.0])),
            value("bf16", [1], struct.pack("<f", -0.0)[2:], bound("abs", "element", "e8", [0.0]))]
    for _ in range(10):  # uneven tiles, a block larger than the tensor, block == element
        d = struct.pack("<35f", *[rng.uniform(-2, 2) for _ in range(35)])
        for bb in ([3, 2], [7, 5], [10, 10], [1, 1]):
            g = xf.granule_count("block", [7, 5], bb)
            out.append(value("f32", [7, 5], d, bound("abs", "block", "f32", [mag(rng.uniform(0, 2) * 2.0**-23, "f32") for _ in range(g)], block=bb)))
    for i in range(10):
        d = b"".join(f64(rng.uniform(-1, 1)) for _ in range(6))
        out += [value("f64", [6], d, bound("dist.moments", "element", "f64", mu=[rng.random() * 2.0**-40 for _ in range(6)],
                                           sigma=[rng.random() * 2.0**-45 + 2.0**-60 for _ in range(6)])),
                value("f64", [6], d, bound("dist.moments", "block", "e8", mu=[2.0**-30] * 2, sigma=["inf", 0.0], block=[3], family="any", corr="any")),
                value("f64", [6], d, bound("dist.moments", "tensor", "f16", mu=[mag(0.1, "f16")], sigma=[0.0]))]
    for i in range(20):
        x = rng.uniform(-3, 3)
        out += [value("f64", [], f64(x), bound("prob.abs", "tensor", "e8", [mag(abs(x) * 1e-3, "e8")], delta=[0.0, 1.0, 5e-324, 0.01, rng.random()][i % 5],
                                                scope=["joint", "each"][i % 2], der="measured")),
                value("f32", [4], struct.pack("<4f", *[x] * 4), bound("prob.rel", "element", "f16", [mag(0.001, "f16")] * 4, delta=0.05, scope="each"))]
    for _ in range(10):
        u = [2**64 - 1, 2**53 + 1, 0, rng.randrange(2**64)]
        out += [value("u64", [4], struct.pack("<4Q", *u), bound("abs", "element", "f64", [float(x) * 2.0**-60 for x in u])),
                value("i64", [4], struct.pack("<4q", -(2**63), 2**63 - 1, -1, 0), bound("abs", "tensor", "e8", [mag(2.0**53, "e8")]))]
    out += [value("f32", [1] * 32, struct.pack("<f", 0.5 * i), bound("abs", "element", "f32", [0.5])) for i in range(3)]
    for _ in range(20):  # e8 and f16 rounding boundaries
        k = rng.randint(-20, 20)
        xs = [2.0**k, 2.0**k * (1 + 2.0**-52), 1.5 * 2.0**k, 0.0]
        d = b"".join(f64(x) for x in xs)
        out += [value("f64", [4], d, bound("abs", "element", "e8", [mag(x * 2.0**-10, "e8") for x in xs])),
                value("f64", [4], d, bound("rel", "element", "f16", [mag(x * 2.0**-12 + 2.0**-20, "f16") for x in xs]))]
    acc = 0.0
    for _ in range(100):  # composed (propagated) bounds that no rule fits
        x = rng.uniform(-1e3, 1e3)
        acc = acc * 0.9 + abs(x) * 2.0**-53 * rng.randint(1, 9)
        out.append(value("f64", [], f64(x), b_abs([acc])))
    out += [value("f64", [], f64(i), bound("exact"), op=op) for i, op in enumerate(["x." + "k" * 100000, "linalg.solvé\U0001F600", "", "a\x00b"])]
    out += [value("f64", [], f64(i), bound("abs", eps=[1e-9], der="measured", evidence=[f"M-run-{i:05d}", "é", ""][:1 + i % 3]),
                  seed=["", "00", "ff" * 64][i % 3], verified={"verifier": "99" * 16, "verdict": xf.VERDICTS[i % 2]}) for i in range(30)]
    out += [value("f64", [], f64(i), bound("abs", eps=[1e-9]), producer=f"{i:032x}", op=f"op.{i}") for i in range(300)]
    # D1: BOUND NOTE, PROV NOTE and an unknown BOUND child on one value; D1b: a shared bound with an unknown child; D2: skipped EVIDENCE
    out += [value("f64", [], f64(7 + i), bound("abs", eps=[2.0**-50], notes=["bound note"], unknown=[rec(U_ICX)]), notes=["prov note"]) for i in range(5)]
    out += [value("f64", [], f64(i), bound("rel", mt="f32", eps=[2.0**-20], der="modelled", unknown=[rec(U_PLAIN, b"btpl")])) for i in range(20)]
    out += [value("f64", [], f64(i), bound("abs", eps=[1e-6], der="measured", evidence=["ok", SKIP_EV_UTF8])) for i in range(5)]
    return out


def _sd_section_a(rng):  # shared-descriptors section_a(), the cases not already covered above
    out = []
    sp = [math.nan, math.inf, -math.inf, -0.0, 1e-45, -3e-39]
    for i in range(10):  # A05: f32 specials, element f32 bounds, inf or finite on NaN/inf elements
        xs = [rng.uniform(-2, 2) for _ in range(16)]
        for j, s in enumerate(sp):
            if (i + j) % 3 == 0:
                xs[(i * 7 + j * 3) % 16] = s
        d = struct.pack("<16f", *xs)
        eps = [("inf" if i % 2 == 0 else mag(2.0**-10, "f32")) if x - x != 0 else mag(abs(x) * 2.0**-24, "f32") for x in struct.unpack("<16f", d)]
        out.append(value("f32", [16], d, bound("abs", "element", "f32", eps), op="linalg.matvec"))
    for i in range(10):  # A07: ragged tiles
        d = struct.pack("<35f", *[rng.uniform(-4, 4) for _ in range(35)])
        out.append(value("f32", [7, 5], d, bound("abs", "block", "f32", [mag(rng.random() * 2.0**-20, "f32") for _ in range(8)], block=[2, 3]), op="x.tile"))
    for i in range(10):  # A10: AFFINE -0.0 scales, trit5 block AFFINE
        v = value("i8", [6], rng.randbytes(6), bound("exact"), op="x.quant")
        v["repr"]["affine"] = {"stype": "f32", "gran": "tensor", "scales": [-0.0]}
        w = value("trit5", [7], trit5([rng.choice([-1, 0, 1]) for _ in range(7)]), bound("abs", mt="e8", eps=[0.25]), op="x.ternary")
        w["repr"]["affine"] = {"stype": "f64", "gran": "block", "block": [5], "scales": [0.5, -0.0]}
        out += [v, w]
    digs = []
    for i in range(100):  # A14: a unique external input first, then an in-stream one
        x = rng.uniform(-1, 1)
        v = value("f64", [], f64(x), b_abs([abs(x) * 2.0**-52]), op="arith.mul",
                  inputs=[hashlib.sha256(f"ext:{i}".encode()).hexdigest()] + ([digs[rng.randrange(len(digs))]] if digs else []))
        out.append(v)
        digs.append(S.digest(v))
    datas = [f64(float(k)) for k in (1, 2, 3, 1, 4, 2)]  # A15: cycles, self, forward, duplicate digests
    dg = [S.digest({"repr": {"etype": "f64", "dims": []}, "data": d}) for d in datas]
    ins = [[dg[1]], [dg[0]], [dg[2]], [dg[0], dg[0]], [dg[5], dg[3]], [dg[4], dg[1], "ff" * 32]]
    out += [value("f64", [], d, bound("exact"), op="x.cyc", inputs=list(k)) for d, k in zip(datas, ins)] * 3
    for i in range(10):  # A16: backward sense with inputs
        e = [2.0**-40, 2.0**-45] if i % 2 else [2.0**-(30 + i)] * 2
        out.append(value("f64", [4], b"".join(f64(rng.uniform(-1, 1)) for _ in range(4)), bound("abs", eps=e, sense="backward"),
                         op="linalg.solve", inputs=["aa" * 32, "bb" * 32]))
    for i in range(5):  # A17: f16 and bf16 data
        d16 = floats(rng, "f16", 32, 0.1)
        out.append(value("f16", [32], d16, bound("abs", "element", "f16", [mag(abs(x) * 2.0**-11, "f16") if math.isfinite(x) else "inf"
                                                                          for x in struct.unpack("<32e", d16)]), op="x.h"))
        out.append(value("bf16", [32], floats(rng, "bf16", 32, 0.1), bound("abs", "element", "e8", [mag(2.0**-8, "e8")] * 32), op="x.bf"))
    out += [value("f64", [], f64(i), bound("exact"), seed="0123456789abcdef") for i in range(50)]  # A21
    out += [value("f64", [], f64(i), bound("abs", mt="e8", eps=[0.5], der="measured", evidence=["log:M-1", "évidence 2"]),  # A22
                  verified={"verifier": "cc" * 16, "verdict": xf.VERDICTS[i % 2]}, seed="" if i % 3 == 0 else "ab") for i in range(20)]
    for i in range(8):  # A24: magnitudes near overflow and from subnormal data
        x = [1.7e308, 5e-324, 2.2250738585072014e-308, -1e308][i % 4] * (1 + i * 1e-3)
        out.append(value("f64", [], f64(x), b_abs(["inf" if abs(x) * 4.0 == math.inf else abs(x) * 4.0]), op="x.edge"))
    for i in range(10):  # A27: l1 / l2 norms
        xs = [rng.uniform(-1, 1) for _ in range(4)]
        d = b"".join(f64(x) for x in xs)
        out += [value("f64", [4], d, bound("abs", "element", eps=[abs(x) * 2.0**-52 for x in xs], norm="l2"), op="x.l2"),
                value("f64", [4], d, bound("abs", eps=[sum(map(abs, xs)) * 2.0**-52], norm="l1"), op="x.l1")]
    for i in range(3):  # A30: W5 with NaN elements
        xs = [rng.uniform(-1, 1) for _ in range(1000)]
        for _ in range(i + 1):
            xs[rng.randrange(1000)] = math.nan
        d = struct.pack("<1000f", *xs)
        out.append(value("f32", [1000], d, bound("rel", "element", "f32", ["inf" if x != x else 2.0**-22 for x in struct.unpack("<1000f", d)]),
                         op="linalg.matvec", producer=ENGINES[1]))
    for i in range(10):  # B3: NOTE on INPUTS (shared lineage prefix) and on the value's PROV
        v = value("f64", [], f64(i), b_abs([2.0**-52]), op="arith.mul", inputs=["aa" * 32, digs[i]], notes=["prov template note"])
        v["prov"]["inputs_children"] = {"notes": ["inputs note"]}
        out.append(v)
    return out


def W10_parts():
    """W10 by origin: {name: [values]} (deterministic)."""
    rng = random.Random(10)
    return {"scoped-groups/hetero": _sg_hetero(rng), "scoped-groups/edge_shapes": _sg_edge_shapes(rng),
            "scoped-groups/moments_prob_backward": _sg_moments_prob_backward(rng), "scoped-groups/affine_trit": _sg_affine_trit(rng),
            "scoped-groups/lineage_tricks": _sg_lineage_tricks(rng), "scoped-groups/seeds": _sg_seeds(rng),
            "scoped-groups/zero_elem_column": _sg_zero_elem_column(), "scoped-groups/F1 template children": _sg_template_children(),
            "columnar-batches/rnd_values": _cb_rnd_values(rng), "empty lineage alone (columnar A, shared A23)": _empty_lineage_alone(),
            "implicit-context/cases": _ic_cases(rng),
            "shared-descriptors/section_a": _sd_section_a(rng)}


def W10_labeled():
    """[(label, value)] in W10 order: the parts interleaved by a fixed shuffle."""
    # deep copies: a part may repeat one dict (list * k), and no value may alias another
    items = [(f"{name}#{i}", copy.deepcopy(v)) for name, vals in W10_parts().items() for i, v in enumerate(vals)]
    random.Random(1010).shuffle(items)
    return items


def W10():
    return [v for _, v in W10_labeled()]


W9_FAMILIES = ["scalar, templated children", "i8 AFFINE + INPUTS/VERIFIED children", "prob bound, skipped EVIDENCE/NOTE, inputs [], DIGEST",
               "trit5 dist.moments, skipped PROV children", "exact/unknown, odd notes, 0 and inf magnitudes"]


def W9_parts():
    """W9 by family: {family: [values]} (a family's INPUTS then cite values outside its part: still valid)."""
    vals = W9()
    return {f"family {k} ({W9_FAMILIES[k]})": vals[k::5] for k in range(5)}


PARTS = {"W9": W9_parts, "W10": W10_parts}  # optional: bench.py --parts reruns a failing encoding on each part
# optional: names the first differing value in bench.py reports
LABELS = {"W9": lambda n=3000: [f"family {i % 5} ({W9_FAMILIES[i % 5]})" for i in range(n)],
          "W10": lambda: [k for k, _ in W10_labeled()]}

ALL = {"W1": W1, "W2": W2, "W3": W3, "W4": W4, "W5": W5, "W6": W6, "W7": W7, "W8": W8, "W9": W9, "W10": W10}
