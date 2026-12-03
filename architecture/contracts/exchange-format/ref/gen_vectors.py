"""Generate the eca.xf conformance vectors (SPEC.md sec 10).

    python3 architecture/contracts/exchange-format/ref/gen_vectors.py > \
        architecture/contracts/exchange-format/vectors/vectors.json

Every expected result is produced by the reference codec and then checked
here against an expectation written by hand (expected error code, or
round-trip identity), so the generator fails loudly if the codec and the
author disagree.
"""
from __future__ import annotations

import copy
import hashlib
import json
import struct
import sys

import xf
from xf import T, enc_record as rec, enc_uv as uv, enc_str as st

NONCE0 = "00" * 16
XF1 = [{"major": 1, "label": "draft.2"}]
HELLO_FILE = {"t": "HELLO", "role": "file", "nonce": NONCE0,
              "offers": [{"contract": "eca.xf", "min": 1, "versions": XF1}]}
HB = xf.encode_stream([HELLO_FILE])
P1 = "11" * 16  # an engine id
P0 = "00" * 16  # program input


def f64(*xs):
    return b"".join(struct.pack("<d", x) for x in xs).hex()


def f32(*xs):
    return b"".join(struct.pack("<f", x) for x in xs).hex()


def bound(kind, der="certified", **kw):
    b = {"kind": kind, "sense": kw.pop("sense", "forward"), "derivation": der}
    b.update(kw)
    return b


def value(repr_, bound_, data, prov=None, **extra):
    v = {"t": "VALUE", "repr": repr_, "bound": bound_,
         "prov": prov or {"t": "PROV", "origin": "engine-output", "producer": P1, "op": "arith.add"},
         "data": data}
    v.update(extra)
    return v


def R(etype, dims, **kw):
    r = {"t": "REPR", "etype": etype, "dims": dims}
    r.update(kw)
    return r


VECTORS = []


def add_valid(vid, desc, msgs):
    b = xf.encode_stream(msgs)
    dec = xf.decode_stream(b)
    assert xf.encode_stream(dec) == b, vid
    VECTORS.append({"id": vid, "category": "valid", "description": desc, "hex": b.hex(),
                    "expect": {"ok": True, "decoded": dec, "reencode_identical": True}})


def add_bytes(vid, cat, desc, b, code=None):
    try:
        dec = xf.decode_stream(b)
        got = None
    except xf.XFError as e:
        got, dec = e.code, None
    if got != code:
        sys.exit(f"{vid}: expected {code}, codec says {got}")
    if code is None:
        assert xf.encode_stream(dec) == b, vid
        VECTORS.append({"id": vid, "category": cat, "description": desc, "hex": b.hex(),
                        "expect": {"ok": True, "decoded": dec, "reencode_identical": True}})
    else:
        VECTORS.append({"id": vid, "category": cat, "description": desc, "hex": b.hex(),
                        "expect": {"ok": False, "error": code}})


# ------------------------------------------------------------------ valid --
add_valid("V01", "Minimal file stream: HELLO only", [HELLO_FILE])
add_valid("V02", "Scalar f64 program input with an exact bound",
          [HELLO_FILE, value(R("f64", []), bound("exact"), f64(0.1),
                             prov={"t": "PROV", "origin": "program-input", "producer": P0, "op": ""})])
add_valid("V03", "Scalar f64 engine output, certified abs bound, with digest",
          [HELLO_FILE, value(R("f64", []), bound("abs", norm="max", gran="tensor", mtype="f64", eps=[2.0**-53]),
                             f64(0.30000000000000004), digest={"alg": "sha256", "hex": "auto"})])
add_valid("V04", "f32 vector[5], element rel bound in f32 magnitudes, modelled",
          [HELLO_FILE, value(R("f32", [5]), bound("rel", "modelled", norm="max", gran="element", mtype="f32",
                                                  eps=[2.0**-20] * 5), f32(1, 2, 3, 4, 5))])
add_valid("V05", "f64 matrix[3,4], abs bound per 2x2 block in l2 norm, e8 magnitudes (4 granules)",
          [HELLO_FILE, value(R("f64", [3, 4]), bound("abs", "measured", norm="l2", gran="block", block=[2, 2],
                                                     mtype="e8", eps=[2.0**-40, 2.0**-39, 2.0**-38, 2.0**-37],
                                                     evidence=["M-formal-0001"]),
                             f64(*range(12)))])
add_valid("V06", "prob.abs, joint scope, tensor l2, delta 1e-9",
          [HELLO_FILE, value(R("f64", [4]), bound("prob.abs", "modelled", norm="l2", gran="tensor", mtype="f64",
                                                  eps=[1e-6], delta=1e-9, scope="joint"), f64(1, 2, 3, 4))])
add_valid("V07", "prob.rel, each scope, element granularity",
          [HELLO_FILE, value(R("f32", [2]), bound("prob.rel", "measured", norm="max", gran="element", mtype="f32",
                                                  eps=[0.001, 0.002], delta=0.01, scope="each"), f32(5, 6))])
add_valid("V08", "dist.moments, gaussian, independent elements, f16 magnitudes",
          [HELLO_FILE, value(R("f32", [3]), bound("dist.moments", "modelled", norm="max", gran="element",
                                                  mtype="f16", mu=[0.0, 0.0, 0.0], sigma=[0.0625, 0.125, 0.25],
                                                  family="gaussian", corr="independent"), f32(1, 1, 1))])
add_valid("V09", "unknown bound", [HELLO_FILE, value(R("f64", []), bound("unknown", "claimed"), f64(42))])
dA = hashlib.sha256(b"A").hexdigest()
db = hashlib.sha256(b"b").hexdigest()
add_valid("V10", "Backward-sense bound on a linalg.solve output: [eps_A, eps_b], tensor, induced inf-norm",
          [HELLO_FILE, value(R("f64", [2]), bound("abs", sense="backward", norm="max", gran="tensor", mtype="f64",
                                                  eps=[1e-15, 2e-15]), f64(1, -1),
                             prov={"t": "PROV", "origin": "verifier-output", "producer": P1, "op": "linalg.solve",
                                   "inputs": {"digests": [dA, db]}})])
add_valid("V11", "DEFS then two VALUEs by reference (REPR_REF, PROV_REF)",
          [HELLO_FILE,
           {"t": "DEFS", "defs": [R("f64", []), {"t": "PROV", "origin": "engine-output", "producer": P1, "op": "arith.mul"}]},
           {"t": "VALUE", "repr_ref": {"index": 0}, "bound": bound("abs", norm="max", gran="tensor", mtype="e8", eps=[2.0**-50]),
            "prov_ref": {"index": 0}, "data": f64(6.0)},
           {"t": "VALUE", "repr_ref": {"index": 0}, "bound": bound("exact"), "prov_ref": {"index": 0}, "data": f64(7.0),
            "digest": {"alg": "sha256", "hex": "auto"}}])
# trit5: 7 trits [-1,0,1,1,0 | 1,-1] -> bytes; padding with zero trits
def trit5(trits):
    out = []
    for i in range(0, len(trits), 5):
        g = list(trits[i:i + 5]) + [0] * (5 - len(trits[i:i + 5]))
        v = 0
        for t in g:
            v = v * 3 + (t + 1)
        out.append(v)
    return bytes(out).hex()
add_valid("V12", "trit5 vector[7] with a tensor f32 affine scale",
          [HELLO_FILE, value(R("trit5", [7], affine={"stype": "f32", "gran": "tensor", "scales": [0.5]}),
                             bound("exact"), trit5([-1, 0, 1, 1, 0, 1, -1]))])
add_valid("V13", "i8 matrix[2,3] with per-row f16 affine scales (block 1x3)",
          [HELLO_FILE, value(R("i8", [2, 3], affine={"stype": "f16", "gran": "block", "block": [1, 3], "scales": [0.25, 0.5]}),
                             bound("abs", "certified", norm="max", gran="element", mtype="f16", eps=[0.125] * 3 + [0.25] * 3),
                             bytes([1, 2, 3, 0xFF, 0xFE, 0xFD]).hex())])
add_valid("V14", "Empty tensor dims [0]: no data, zero element granules",
          [HELLO_FILE, value(R("f64", [0]), bound("abs", norm="max", gran="element", mtype="f64", eps=[]), "")])
add_valid("V15", "PROV with SEED and VERIFIED, BOUND with EVIDENCE, NOTE children",
          [HELLO_FILE, value(R("f64", [], notes=["repr note"]),
                             bound("abs", "measured", norm="max", gran="tensor", mtype="f64", eps=[1e-9],
                                   evidence=["M-formal-0002", "M-exp-framework-0001"]),
                             f64(3.14159),
                             prov={"t": "PROV", "origin": "engine-output", "producer": P1, "op": "sample.mean",
                                   "seed": "0102030405060708", "verified": {"verifier": "22" * 16, "verdict": "pass"}},
                             notes=["hello", "world"])])
add_valid("V16", "Element bound with a +inf magnitude (no statement about that element)",
          [HELLO_FILE, value(R("f64", [2]), bound("abs", norm="max", gran="element", mtype="f64", eps=[1e-12, "inf"]),
                             f64(1.0, float("inf")))])
add_valid("V17", "100-element vector: multi-byte length varints",
          [HELLO_FILE, value(R("f64", [100]), bound("abs", norm="max", gran="block", block=[10], mtype="e8",
                                                    eps=[2.0**-45] * 10), f64(*[i / 7 for i in range(100)]))])
add_valid("V18", "ERROR message after HELLO",
          [HELLO_FILE, {"t": "ERROR", "code": 4, "detail": "unknown critical record"}])
add_valid("V19", "Session stream (initiator): HELLO, SELECT echo, VALUE",
          [{"t": "HELLO", "role": "initiator", "nonce": "ab" * 16,
            "offers": [{"contract": "eca.req", "min": 1, "versions": XF1},
                       {"contract": "eca.xf", "min": 1, "versions": XF1}]},
           {"t": "SELECT", "transcript": "cd" * 32,
            "choices": [{"contract": "eca.req", "major": 1, "label": "draft.1"},
                        {"contract": "eca.xf", "major": 1, "label": "draft.2"}]},
           value(R("f64", []), bound("exact"), f64(1.0))])

# ------------------------------------------------------- unknown-field --
base = value(R("f64", []), bound("abs", norm="max", gran="tensor", mtype="f64", eps=[1e-16]), f64(2.0))


def with_unknown(v, where, t, ver=1, body=b"\x2a"):
    v = copy.deepcopy(v)
    tgt = v if where == "VALUE" else v[where]
    tgt.setdefault("unknown", []).append({"t": t, "v": ver, "body": body.hex()})
    return v


add_valid("U01", "Unknown safe-to-ignore, copy-safe child (type 0x7F) in VALUE: skipped and preserved",
          [HELLO_FILE, with_unknown(base, "VALUE", 0x7F)])
VECTORS[-1]["category"] = "unknown-field"
add_valid("U02", "Unknown safe-to-ignore, not copy-safe child (type 0x7D) in BOUND",
          [HELLO_FILE, with_unknown(base, "bound", 0x7D)])
VECTORS[-1]["category"] = "unknown-field"
add_valid("U03", "Same unknown ignorable type twice (repeats are allowed for unknown types)",
          [HELLO_FILE, with_unknown(with_unknown(base, "VALUE", 0x7F, body=b"a"), "VALUE", 0x7F, body=b"b")])
VECTORS[-1]["category"] = "unknown-field"
add_valid("U04", "Unknown ignorable child with a two-byte type number (0x2001), last in order",
          [HELLO_FILE, with_unknown(base, "VALUE", 0x2001)])
VECTORS[-1]["category"] = "unknown-field"
VB = xf.encode_stream([base])
inner = VB[3:]  # VALUE body (header is 3 bytes: 0c 01 len)
assert VB[0] == 0x0C and VB[2] == len(inner)
add_bytes("U05", "unknown-field", "Unknown must-understand child (type 0x7C) in VALUE",
          HB + rec(T["VALUE"], 1, inner + rec(0x7C, 1, b"\x01")), "E_UNKNOWN_CRITICAL")
add_bytes("U06", "unknown-field", "Unknown must-understand top-level message (type 0x80)",
          HB + rec(0x80, 1, b""), "E_UNKNOWN_CRITICAL")
add_bytes("U07", "unknown-field", "Unknown safe-to-ignore top-level message (type 0x81): skipped",
          HB + rec(0x81, 1, b"\x00\x01"))
# REPR with an unknown critical child (a future field that changes what the bytes mean)
rbody = uv(1) + uv(0) + rec(0x78, 1, b"\x01")
add_bytes("U08", "unknown-field", "Unknown must-understand child in REPR (e.g. a future scale field)",
          HB + rec(T["VALUE"], 1, rec(T["REPR"], 1, rbody) + xf.enc_bound(base["bound"]) +
                   xf.enc_prov(base["prov"]) + rec(T["DATA"], 1, struct.pack("<d", 2.0))), "E_UNKNOWN_CRITICAL")
# known ignorable type in an unexpected parent: EVIDENCE directly in VALUE
add_bytes("U09", "unknown-field", "Known safe-to-ignore type in an unexpected place (EVIDENCE in VALUE): ignored",
          HB + rec(T["VALUE"], 1, inner + rec(T["EVIDENCE"], 1, b"x")))
# known critical type in an unexpected parent: DATA inside BOUND
bb = xf.enc_bound(base["bound"])
bbody = bb[3:] + rec(T["DATA"], 1, b"\x00")
add_bytes("U10", "unknown-field", "Known must-understand type in an unexpected place (DATA inside BOUND)",
          HB + rec(T["VALUE"], 1, rec(T["REPR"], 1, uv(1) + uv(0)) + rec(T["BOUND"], 1, bbody) +
                   xf.enc_prov(base["prov"]) + rec(T["DATA"], 1, struct.pack("<d", 2.0))), "E_UNEXPECTED")

# ------------------------------------------------------ version-mismatch --
add_bytes("M01", "version-mismatch", "VALUE record version 2 (must-understand): reject",
          HB + rec(T["VALUE"], 2, inner), "E_VERSION")
bvals = xf.enc_bound(base["bound"])[3:]
add_bytes("M02", "version-mismatch", "BOUND record version 2: reject",
          HB + rec(T["VALUE"], 1, rec(T["REPR"], 1, uv(1) + uv(0)) + rec(T["BOUND"], 2, bvals) +
                   xf.enc_prov(base["prov"]) + rec(T["DATA"], 1, struct.pack("<d", 2.0))), "E_VERSION")
add_bytes("M03", "version-mismatch", "NOTE record version 2 (safe-to-ignore): skipped and preserved",
          HB + rec(T["VALUE"], 1, inner + rec(T["NOTE"], 2, b"future")))
hello_v2 = {"t": "HELLO", "role": "file", "nonce": NONCE0,
            "offers": [{"contract": "eca.xf", "min": 2, "versions": [{"major": 2, "label": ""}]}]}
add_bytes("M04", "version-mismatch", "File stream declares eca.xf 2: a 1-draft.2 reader cannot read it",
          xf.encode_stream([hello_v2]), "E_NO_COMMON")
hello_d2 = {"t": "HELLO", "role": "file", "nonce": NONCE0,
            "offers": [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.3"}]}]}
add_bytes("M05", "version-mismatch", "File stream declares eca.xf 1-draft.3, a draft this reader does not know",
          xf.encode_stream([hello_d2]), "E_NO_COMMON")
# label syntax
hb = bytearray(xf.encode_stream([HELLO_FILE]))
bad = xf.encode_stream([{"t": "HELLO", "role": "file", "nonce": NONCE0,
                         "offers": [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.2"}]}]}])
bad = bad.replace(b"draft.2", b"beta.02")
add_bytes("M06", "version-mismatch", "Version label not of the form draft.N", bad, "E_DOMAIN")


# Negotiation vectors: selection function and SELECT check (SPEC sec 8)
def hello(role, offers, nonce):
    return {"t": "HELLO", "role": role, "nonce": nonce, "offers": offers}


def off(contract, mn, *vers):
    return {"contract": contract, "min": mn,
            "versions": [{"major": m, "label": l} for m, l in vers]}


def add_neg(vid, desc, hi, hr, expect_error=None, select_override=None, select_error=None):
    bi, br = xf.encode_stream([hi]), xf.encode_stream([hr])
    v = {"id": vid, "category": "negotiation", "description": desc, "hello_i": bi.hex(), "hello_r": br.hex()}
    try:
        choices = xf.negotiate(xf.decode_message(bi), xf.decode_message(br))
        got = None
    except xf.XFError as e:
        got, choices = e.code, None
    if got != expect_error:
        sys.exit(f"{vid}: expected {expect_error}, got {got}")
    if choices is None:
        v["expect"] = {"ok": False, "error": got}
    else:
        tr = xf.transcript_hash(bi, br)
        v["expect"] = {"ok": True, "choices": choices, "transcript": tr}
        sel = select_override(choices, tr) if select_override else {"t": "SELECT", "transcript": tr, "choices": choices}
        sb = xf.encode_stream([hello("initiator", hi["offers"], hi["nonce"]), sel])[len(bi):]
        try:
            xf.check_select(bi, br, xf.decode_message(sb))
            sgot = None
        except xf.XFError as e:
            sgot = e.code
        if sgot != select_error:
            sys.exit(f"{vid}: select check expected {select_error}, got {sgot}")
        v["select"] = sb.hex()
        v["expect"]["select_check"] = select_error or "ok"
    VECTORS.append(v)


NI, NR = "a1" * 16, "b2" * 16
add_neg("N01", "Common versions {1, 2}: select 2",
        hello("initiator", [off("eca.xf", 1, (1, ""), (2, ""))], NI), hello("responder", [off("eca.xf", 1, (1, ""), (2, ""))], NR))
add_neg("N02", "Initiator offers {1, 2}, responder {1}: select 1",
        hello("initiator", [off("eca.xf", 1, (1, ""), (2, ""))], NI), hello("responder", [off("eca.xf", 1, (1, ""))], NR))
add_neg("N03", "No common version: initiator {2}, responder {1}",
        hello("initiator", [off("eca.xf", 1, (2, ""))], NI), hello("responder", [off("eca.xf", 1, (1, ""))], NR),
        expect_error="E_NO_COMMON")
add_neg("N04", "Floor: initiator requires min 2 (from a requirement), responder only has 1",
        hello("initiator", [off("eca.xf", 2, (1, ""), (2, ""))], NI), hello("responder", [off("eca.xf", 1, (1, ""))], NR),
        expect_error="E_NO_COMMON")
add_neg("N05", "Adopted version beats a draft of the same major",
        hello("initiator", [off("eca.xf", 1, (1, "draft.1"), (1, ""))], NI),
        hello("responder", [off("eca.xf", 1, (1, "draft.1"), (1, ""))], NR))
add_neg("N06", "Different drafts never match",
        hello("initiator", [off("eca.xf", 1, (1, "draft.1"))], NI), hello("responder", [off("eca.xf", 1, (1, "draft.2"))], NR),
        expect_error="E_NO_COMMON")
add_neg("N07", "Drafts ordered numerically: draft.10 beats draft.9",
        hello("initiator", [off("eca.xf", 1, (1, "draft.9"), (1, "draft.10"))], NI),
        hello("responder", [off("eca.xf", 1, (1, "draft.9"), (1, "draft.10"))], NR))
add_neg("N08", "Two contracts negotiated independently",
        hello("initiator", [off("eca.req", 1, (1, "draft.1")), off("eca.xf", 1, (1, ""), (2, ""))], NI),
        hello("responder", [off("eca.req", 1, (1, "draft.1")), off("eca.xf", 1, (2, ""))], NR))
add_neg("N11", "One of two contracts has no common version: the whole negotiation fails",
        hello("initiator", [off("eca.req", 1, (2, "")), off("eca.xf", 1, (1, ""))], NI),
        hello("responder", [off("eca.req", 1, (1, "")), off("eca.xf", 1, (1, ""))], NR), expect_error="E_NO_COMMON")
add_neg("N09", "Downgrade: responder's SELECT picks 1 although 2 is common",
        hello("initiator", [off("eca.xf", 1, (1, ""), (2, ""))], NI), hello("responder", [off("eca.xf", 1, (1, ""), (2, ""))], NR),
        select_override=lambda ch, tr: {"t": "SELECT", "transcript": tr, "choices": [{"contract": "eca.xf", "major": 1, "label": ""}]},
        select_error="E_DOWNGRADE")
add_neg("N10", "Transcript mismatch (initiator's HELLO altered in transit)",
        hello("initiator", [off("eca.xf", 1, (1, ""), (2, ""))], NI), hello("responder", [off("eca.xf", 1, (1, ""), (2, ""))], NR),
        select_override=lambda ch, tr: {"t": "SELECT", "transcript": hashlib.sha256(b"other").hexdigest(), "choices": ch},
        select_error="E_DOWNGRADE")

# ---------------------------------------------------------------- invalid --
add_bytes("X01", "invalid", "Record length runs past the end of the stream", HB + uv(T["VALUE"]) + uv(1) + uv(200) + b"\x00", "E_TRUNCATED")
add_bytes("X02", "invalid", "Stream ends inside a uvarint", HB + b"\x8c", "E_TRUNCATED")
add_bytes("X03", "invalid", "Non-minimal uvarint in a type (0x8C 0x00)", HB + b"\x8c\x00\x01\x00", "E_NONCANONICAL_VARINT")
add_bytes("X04", "invalid", "Non-minimal uvarint in a length (0 encoded as 0x80 0x00)", HB + b"\x81\x01\x01\x80\x00", "E_NONCANONICAL_VARINT")
add_bytes("X05", "invalid", "uvarint longer than 10 bytes", HB + b"\xff" * 10 + b"\x01", "E_VARINT_OVERFLOW")
add_bytes("X06", "invalid", "uvarint of 10 bytes exceeding 2^64-1", HB + b"\xff" * 9 + b"\x02", "E_VARINT_OVERFLOW")
pr = xf.enc_prov(base["prov"])
dr = rec(T["DATA"], 1, struct.pack("<d", 2.0))
rr = rec(T["REPR"], 1, uv(1) + uv(0))
add_bytes("X07", "invalid", "Children out of order (BOUND before REPR)",
          HB + rec(T["VALUE"], 1, bb + rr + pr + dr), "E_ORDER")
add_bytes("X08", "invalid", "Duplicate BOUND", HB + rec(T["VALUE"], 1, rr + bb + bb + pr + dr), "E_DUPLICATE")
add_bytes("X09", "invalid", "Missing BOUND", HB + rec(T["VALUE"], 1, rr + pr + dr), "E_MISSING")
add_bytes("X10", "invalid", "Both REPR and REPR_REF",
          HB + xf.encode_stream([{"t": "DEFS", "defs": [R("f64", [])]}]) +
          rec(T["VALUE"], 1, rr + rec(T["REPR_REF"], 1, uv(0)) + bb + pr + dr), "E_DUPLICATE")
add_bytes("X11", "invalid", "DATA length does not match REPR (f64 scalar with 4 bytes)",
          HB + rec(T["VALUE"], 1, rr + bb + pr + rec(T["DATA"], 1, b"\x00" * 4)), "E_LENGTH")
add_bytes("X12", "invalid", "Bound magnitude count does not match element granularity (3 for 4 elements)",
          HB + xf.encode_stream([value(R("f64", [4]), bound("abs", norm="max", gran="element", mtype="f64", eps=[1e-9] * 3), f64(1, 2, 3, 4))]), "E_SHAPE")


def bound_bytes(kind, sense, der, rest):
    return rec(T["BOUND"], 1, uv(kind) + uv(sense) + uv(der) + rest)


abs_tensor = uv(0) + uv(0) + uv(1) + uv(1)  # norm max, gran tensor, mtype f64, count 1
add_bytes("X13", "invalid", "Negative magnitude",
          HB + rec(T["VALUE"], 1, rr + bound_bytes(1, 0, 3, abs_tensor + struct.pack("<d", -1e-9)) + pr + dr), "E_DOMAIN")
add_bytes("X14", "invalid", "NaN magnitude",
          HB + rec(T["VALUE"], 1, rr + bound_bytes(1, 0, 3, abs_tensor + struct.pack("<d", float("nan"))) + pr + dr), "E_DOMAIN")
add_bytes("X15", "invalid", "Negative zero magnitude",
          HB + rec(T["VALUE"], 1, rr + bound_bytes(1, 0, 3, abs_tensor + struct.pack("<d", -0.0)) + pr + dr), "E_DOMAIN")
add_bytes("X16", "invalid", "delta greater than 1",
          HB + rec(T["VALUE"], 1, rr + bound_bytes(3, 0, 1, abs_tensor + struct.pack("<d", 1e-9) + struct.pack("<d", 1.5) + uv(0)) + pr + dr), "E_DOMAIN")
add_bytes("X17", "invalid", "Unknown bound kind code 7",
          HB + rec(T["VALUE"], 1, rr + bound_bytes(7, 0, 3, b"") + pr + dr), "E_DOMAIN")
add_bytes("X18", "invalid", "trit5 data byte 243 (a control code, not data)",
          HB + rec(T["VALUE"], 1, rec(T["REPR"], 1, uv(13) + uv(1) + uv(5)) + bound_bytes(0, 0, 3, b"") + pr + rec(T["DATA"], 1, bytes([243]))), "E_DOMAIN")
add_bytes("X19", "invalid", "trit5 padding trits not zero (2 trits, last byte pads with -1)",
          HB + rec(T["VALUE"], 1, rec(T["REPR"], 1, uv(13) + uv(1) + uv(2)) + bound_bytes(0, 0, 3, b"") + pr + rec(T["DATA"], 1, bytes([0]))), "E_DOMAIN")
add_bytes("X20", "invalid", "REPR_REF index out of range",
          HB + rec(T["VALUE"], 1, rec(T["REPR_REF"], 1, uv(0)) + bb + pr + dr), "E_REF")
good = xf.encode_stream([value(R("f64", []), bound("exact"), f64(1.0), digest={"alg": "sha256", "hex": "auto"})])
bad = bytearray(good)
bad[-1] ^= 0x01
add_bytes("X21", "invalid", "Digest does not match REPR and DATA", HB + bytes(bad), "E_DIGEST")
add_bytes("X22", "invalid", "Stream starts with VALUE, not HELLO", VB, "E_FIRST")
add_bytes("X23", "invalid", "Invalid UTF-8 in PROV op",
          HB + rec(T["VALUE"], 1, rr + bb + rec(T["PROV"], 1, uv(1) + bytes.fromhex(P1) + uv(2) + b"\xc3\x28") + dr), "E_UTF8")
add_bytes("X24", "invalid", "Backward sense on an operation other than linalg.solve",
          HB + xf.encode_stream([value(R("f64", [2]), bound("abs", sense="backward", norm="max", gran="tensor", mtype="f64", eps=[1e-15, 1e-15]), f64(1, 2))]), "E_DOMAIN")
add_bytes("X25", "invalid", "AFFINE on a float element type",
          HB + rec(T["VALUE"], 1, rec(T["REPR"], 1, uv(1) + uv(0) + rec(T["AFFINE"], 1, uv(2) + uv(0) + uv(1) + struct.pack("<f", 0.5))) + bb + pr + dr), "E_DOMAIN")
add_bytes("X26", "invalid", "Block dimension 0",
          HB + rec(T["VALUE"], 1, rec(T["REPR"], 1, uv(1) + uv(1) + uv(4)) + bound_bytes(1, 0, 3, uv(0) + uv(2) + uv(1) + uv(0) + uv(1) + uv(1) + struct.pack("<d", 1.0)) + pr + rec(T["DATA"], 1, b"\x00" * 32)), "E_DOMAIN")
add_bytes("X27", "invalid", "Second HELLO in a file stream", HB + HB, "E_UNEXPECTED")
add_bytes("X28", "invalid", "Trailing byte after BOUND's fixed part does not form a record",
          HB + rec(T["VALUE"], 1, rr + rec(T["BOUND"], 1, bb[3:] + b"\x05") + pr + dr), "E_TRUNCATED")
sess = xf.encode_stream([{"t": "HELLO", "role": "initiator", "nonce": NI, "offers": [off("eca.xf", 1, (1, "draft.2"))]}])
add_bytes("X29", "invalid", "Session stream: VALUE before SELECT fixes the version", sess + VB, "E_UNEXPECTED")
add_bytes("X30", "invalid", "Session stream: SELECT chooses an eca.xf version this decoder does not read",
          sess + xf.encode_stream([HELLO_FILE, {"t": "SELECT", "transcript": "00" * 32,
                                                "choices": [{"contract": "eca.xf", "major": 2, "label": ""}]}])[len(HB):],
          "E_NO_COMMON")
ob = st("eca.xf") + uv(1) + uv(2) + uv(1) + st("draft.2") + uv(1) + st("draft.1")
add_bytes("X31", "invalid", "OFFER versions not in increasing order (initiator HELLO, so no file rule applies)",
          rec(T["HELLO"], 1, uv(0) + bytes(16) + rec(T["OFFER"], 1, ob)), "E_ORDER")
add_bytes("X32", "invalid", "Unknown element type code 99",
          HB + rec(T["VALUE"], 1, rec(T["REPR"], 1, uv(99) + uv(0)) + bb + pr + dr), "E_DOMAIN")


# ------------------------------------------------------------ draft.2 additions --
# From the blind implementations (Go A1-A23) and reviews; each pins a rule that
# draft.1 left open.
add_bytes("X33", "invalid", "Empty stream (draft.2 sec 7: E_FIRST)", b"", "E_FIRST")
add_bytes("X34", "invalid", "Second HELLO in a session stream (draft.2: one HELLO per stream)",
          sess + xf.encode_stream([{"t": "HELLO", "role": "initiator", "nonce": NI, "offers": [off("eca.xf", 1, (1, "draft.2"))]}]), "E_UNEXPECTED")
sel_ok = xf.encode_stream([HELLO_FILE, {"t": "SELECT", "transcript": "00" * 32,
                                         "choices": [{"contract": "eca.xf", "major": 1, "label": "draft.2"}]}])[len(HB):]
add_bytes("X35", "invalid", "SELECT in a file stream", HB + sel_ok, "E_UNEXPECTED")
add_bytes("X36", "invalid", "Second SELECT in a session stream", sess + sel_ok + sel_ok, "E_UNEXPECTED")
# count larger than what remains: E_TRUNCATED before any element is read (rule 4.2),
# even though the one magnitude present is negative
add_bytes("X37", "invalid", "Bound count 1000 with one (negative) magnitude present: count pre-check gives E_TRUNCATED",
          HB + rec(T["VALUE"], 1, rr + rec(T["BOUND"], 1, uv(1) + uv(0) + uv(3) + uv(0) + uv(0) + uv(1) + uv(1000) + struct.pack("<d", -1.0)) + pr + dr), "E_TRUNCATED")
# order fault and unknown critical in the same child: order is checked first (rule 3.1 before 3.3)
add_bytes("X38", "invalid", "Child out of order that is also unknown must-understand: E_ORDER wins",
          HB + rec(T["VALUE"], 1, inner + rec(0x7F, 1, b"") + rec(0x4C, 1, b"")), "E_ORDER")
add_bytes("X39", "invalid", "Backward sense with block granularity of the wrong rank: the backward checks come first (E_DOMAIN)",
          HB + rec(T["VALUE"], 1, rec(T["REPR"], 1, uv(1) + uv(1) + uv(2)) +
                   rec(T["BOUND"], 1, uv(1) + uv(1) + uv(3) + uv(0) + uv(2) + uv(2) + uv(1) + uv(1) + uv(1) + uv(2) + struct.pack("<d", 1e-15) * 2) +
                   rec(T["PROV"], 1, uv(2) + bytes.fromhex(P1) + st("linalg.solve")) + rec(T["DATA"], 1, struct.pack("<dd", 1, 2))), "E_DOMAIN")
add_bytes("X40", "invalid", "AFFINE with element granularity: E_DOMAIN as the field is read",
          HB + rec(T["VALUE"], 1, rec(T["REPR"], 1, uv(5) + uv(1) + uv(2) + rec(T["AFFINE"], 1, uv(2) + uv(1) + uv(2) + struct.pack("<ff", 1, 1))) +
                   bound_bytes(0, 0, 3, b"") + pr + rec(T["DATA"], 1, b"\x01\x02")), "E_DOMAIN")
add_bytes("X41", "invalid", "CHOICE label not of the form draft.N",
          sess + rec(T["SELECT"], 1, bytes(32) + rec(T["CHOICE"], 1, st("eca.xf") + uv(1) + st("beta"))), "E_DOMAIN")
add_bytes("X42", "invalid", "CHOICEs not in increasing contract order",
          sess + rec(T["SELECT"], 1, bytes(32) + rec(T["CHOICE"], 1, st("eca.xf") + uv(1) + st("draft.2")) +
                     rec(T["CHOICE"], 1, st("eca.req") + uv(1) + st("draft.1"))), "E_ORDER")
# A1: a recognised NOTE and a newer-version NOTE keep their wire order through decode/encode
add_bytes("U11", "unknown-field", "NOTE v2 before NOTE v1 in one VALUE: both kept, in wire order",
          HB + rec(T["VALUE"], 1, inner + rec(T["NOTE"], 2, b"x") + rec(T["NOTE"], 1, b"a")))
# A12: a malformed known safe-to-ignore record is skipped, never an error
add_bytes("U12", "unknown-field", "NOTE with invalid UTF-8: skipped like an unknown record (readers that know NOTE and readers that do not agree)",
          HB + rec(T["VALUE"], 1, inner + rec(T["NOTE"], 1, b"\xc3\x28")))
add_bytes("U13", "unknown-field", "VERIFIED with an unknown verdict code inside PROV: skipped, not an error",
          HB + rec(T["VALUE"], 1, rr + bb + rec(T["PROV"], 1, uv(1) + bytes.fromhex(P1) + st("arith.add") +
                                                  rec(T["VERIFIED"], 1, bytes.fromhex("22" * 16) + uv(9))) + dr))
# GREASE (draft.2 sec 2.1): reserved never-assigned ignorable types must be skipped
add_bytes("U14", "unknown-field", "GREASE record (type id 31+64k, safe-to-ignore) inside VALUE and at top level: skipped",
          HB + rec(T["VALUE"], 1, inner + rec(31 * 4 + 3, 1, bytes.fromhex("9e1f"))) + rec((31 + 64) * 4 + 1, 1, b""))
# A17: the digest strips safe-to-ignore descendants of REPR, recursively
dg_val = value(R("i8", [2], notes=["repr note"], affine={"stype": "f32", "gran": "tensor", "scales": [0.5], "notes": ["affine note"]}),
               bound("exact"), bytes([1, 2]).hex(), digest={"alg": "sha256", "hex": "auto"})
add_valid("V20", "DIGEST over a REPR with NOTE children at two depths: the notes are excluded from the digest", [HELLO_FILE, dg_val])
plain = xf.decode_stream(xf.encode_stream([HELLO_FILE, value(R("i8", [2], affine={"stype": "f32", "gran": "tensor", "scales": [0.5]}),
                                                             bound("exact"), bytes([1, 2]).hex(), digest={"alg": "sha256", "hex": "auto"})]))[1]
assert plain["digest"]["hex"] == VECTORS[-1]["expect"]["decoded"][1]["digest"]["hex"], "digest must ignore notes"

add_valid("V21", "A draft.1 file stream stays readable by a draft.2 reader (archival readability, meta-architecture M2)",
          [{"t": "HELLO", "role": "file", "nonce": NONCE0, "offers": [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.1"}]}]},
           value(R("f64", []), bound("abs", norm="max", gran="tensor", mtype="f64", eps=[1e-16]), f64(2.0))])

# JS J2: integers above 2^53-1 travel as decimal strings in the diagnostic form
add_bytes("U15", "unknown-field", "Unknown safe-to-ignore top-level record with type 2^61+1: its type appears as a decimal string",
          HB + rec(2**61 + 1, 1, b"") )
add_bytes("V22", "valid", "ERROR code 2^60+1: integers above 2^53-1 appear as decimal strings",
          HB + rec(T["ERROR"], 1, uv(2**60 + 1) + st("future error")))
# JS J25: draft numbers are bounded
add_bytes("X43", "invalid", "Draft number above 2^32-1",
          rec(T["HELLO"], 1, uv(0) + bytes(16) + rec(T["OFFER"], 1, st("eca.xf") + uv(1) + uv(1) + uv(1) + st("draft.4294967296"))), "E_DOMAIN")
# JS J29: degenerate shapes
add_valid("V23", "Block granularity on a scalar: block rank 0, one granule",
          [HELLO_FILE, value(R("f64", []), bound("abs", norm="max", gran="block", block=[], mtype="f64", eps=[1e-9]), f64(1.0))])
add_valid("V24", "Tensor granularity on an empty tensor: one granule",
          [HELLO_FILE, value(R("f64", [0, 3]), bound("abs", norm="l2", gran="tensor", mtype="f64", eps=[0.0]), "")])

# ------------------------------------------------------------------ relay --
# SPEC sec 5.4: a component that changes a value drops unknown children that
# are not copy-safe and keeps the copy-safe ones.
VECTORS.append({"id": "R01", "category": "relay",
                "description": "After transforming a VALUE (e.g. re-encoding f64 as f32), keep unknown copy-safe "
                               "children (0x7F) and drop unknown not-copy-safe ones (0x7D, 0x79)",
                "unknown_types": [0x79, 0x7D, 0x7F], "expect": {"keep": [0x7F]}})

out = {"contract": "eca.xf", "revision": xf.REVISION,
       "generated_by": "architecture/contracts/exchange-format/ref/gen_vectors.py",
       "comparison": "Decoded forms compare as JSON with numbers compared as IEEE binary64 values; "
                     "the string \"inf\" denotes +infinity. Error vectors compare only the error code.",
       "vectors": VECTORS}
json.dump(out, sys.stdout, indent=1, sort_keys=False, allow_nan=False)
sys.stdout.write("\n")
