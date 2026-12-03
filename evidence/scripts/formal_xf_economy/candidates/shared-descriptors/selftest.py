"""Checks for the shared-descriptors candidate: superset, rejections, truncation, reordering,
context confusion. Run: python3 selftest.py   (exit status 0 iff every check passes)."""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import codec as C  # noqa: E402
import baselines  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402

xf, T, uv, rec = C.xf, C.T, C.uv, C.rec
FAIL = []


def check(name, cond, detail=""):
    print(f"{'ok  ' if cond else 'FAIL'} {name}{(' - ' + detail) if detail else ''}")
    if not cond:
        FAIL.append(name)


def rejects(name, b, code, dec=C.decode):
    try:
        dec(b)
        check(name, False, f"accepted, expected {code}")
    except xf.XFError as e:
        check(name, e.code == code, f"{e.code} (expected {code})")


def records(b):
    """Top-level records as byte strings."""
    buf, pos, out = memoryview(b), 0, []
    while pos < len(b):
        _, _, _, be, st = xf.read_header(buf, pos, len(b))
        out.append(bytes(buf[st:be]))
        pos = be
    return out


HELLO = xf.enc_message(C.HELLO, [])
F64 = {"t": "REPR", "etype": "f64", "dims": []}
I8 = {"t": "REPR", "etype": "i8", "dims": []}
PROV = {"t": "PROV", "origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}
ABS = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "tensor", "mtype": "f64"}
SCALED = ("scaled", 0, 2.0 ** -53, 0.0)


def defs(reprs, bdescs, provs, tmpls):
    parts = [(T["REPR"], xf.enc_repr(r)) for r in reprs] + [(T["PROV"], xf.enc_prov(p)) for p in provs]
    parts += [(C.BDESC, C._enc_bdesc(sh, rules)) for sh, rules in bdescs]
    parts += [(C.VTMPL, rec(C.VTMPL, 1, uv(r) + uv(b) + uv(p))) for r, b, p in tmpls]
    return rec(T["DEFS"], 1, xf.enc_children(parts, {}, False))


def tv(t, x):
    return rec(C.TV, 1, uv(t) + struct.pack("<d", x))


def tvx(t, data, children):
    return rec(C.TVX, 1, uv(t) + uv(len(data)) + data + b"".join(children))


D1 = defs([F64, I8], [(ABS, [SCALED])], [PROV], [(1, 1, 1), (2, 1, 1)])  # template 1 is scaled on i8: invalid when used

# 1. Superset: draft.2 streams (inline and DEFS) decode exactly as with the reference codec.
for wn, k in (("W2", 300), ("W4", 300), ("W6", 4), ("W7", 5)):
    vals = W.ALL[wn]()[:k]
    for enc in (baselines.Inline, baselines.Defs):
        check(f"superset: {enc.NAME} {wn} decodes unchanged", S.same(vals, C.decode(enc.encode(vals)))[0])
    b = C.encode(vals)
    check(f"round trip {wn} (sample)", S.same(vals, C.decode(b))[0])
    check(f"expanded digests equal source digests {wn}", [S.digest(v) for v in C.decode(b)] == [S.digest(v) for v in vals])

# 2. A draft.2 reader refuses a draft.3 stream before any value, and must-understand records protect a mislabelled one.
b = C.encode(W.W1(50))
rejects("draft.2 reader on a draft.3 stream", b, "E_NO_COMMON", xf.decode_stream)
mis = b.replace(b"draft.3", b"draft.2", 1)
rejects("mislabelled stream: draft.2 reader meets DEFS > BDESC", mis, "E_UNKNOWN_CRITICAL", xf.decode_stream)
rejects("mislabelled stream: this reader (legacy path) agrees", mis, "E_UNKNOWN_CRITICAL")

# 3. Truncation.
rs = records(b)
rejects("truncated inside the last record", b[:-5], "E_TRUNCATED")
vals, sealed = C.decode_info(b"".join(rs[:-1]))
check("cut at a record boundary before SEAL: prefix decodes, reported unsealed", len(vals) == 50 and sealed == 0)
vals, sealed = C.decode_info(b)
check("whole stream: every value sealed", sealed == 50)

# 4. Reordering two values: silently different without SEAL, caught by SEAL.
sw = rs[:2] + [rs[3], rs[2]] + rs[4:]
rejects("two values swapped, SEAL present", b"".join(sw), "E_DIGEST")
v2 = C.decode(b"".join(sw[:-1]))
check("two values swapped, SEAL removed: accepted in the wrong order (the hazard)", S.digest(v2[0]) == S.digest(W.W1(50)[1]))
b2 = C.encode(W.W2(300))
r2 = records(b2)
i = next(k for k in range(len(r2) - 1, 2, -1) if r2[k][0] == C.TVX)  # a value with back-references
sw2 = r2[:i - 1] + [r2[i], r2[i - 1]] + r2[i + 1:]
rejects("W2 values swapped: back-references shift, SEAL catches it", b"".join(sw2), "E_DIGEST")

# 5. Context confusion: raw TV bytes copied from another stream. Template index 0 exists in both
#    streams, so the copy parses and expands, to the wrong metadata.
a_vals, b_vals = W.W4(200), W.W1(50)
ra = records(C.encode(a_vals))
k = next(j for j, r in enumerate(ra) if r[0] == C.TV and r[3] == 0)  # a TV of template 0 (scalar f64)
target = a_vals[k - 2]  # records: HELLO, DEFS, then one per value
intended = b_vals + [target]
sb = records(C.encode(intended + [b_vals[0]]))  # the last value shares W1's template, so it is a TV
sb[-2] = ra[k]  # a buggy relay splices A's bytes in place of a TV, but seals what it meant to send
rejects("copied TV, SEAL over the intended values", b"".join(sb), "E_DIGEST")
got = C.decode(b"".join(sb[:-1]))[-1]
check("copied TV, no SEAL: accepted with another stream's metadata (the hazard)",
      got["data"] == target["data"] and S.normalize(got) != S.normalize(target),
      f"op {got['prov']['op']!r} vs intended {target['prov']['op']!r}, bound {got['bound']['kind']} vs {target['bound']['kind']}")

# 6. Decoder rejections (one fault each).
base = HELLO + D1
rejects("TV with an undefined template", base + tv(7, 1.0), "E_REF")
rejects("scaled rule on an i8 value", base + rec(C.TV, 1, uv(1) + b"\x05"), "E_DOMAIN")
rejects("TV data length differs from the template's REPR", base + rec(C.TV, 1, uv(0) + b"\x00" * 4), "E_LENGTH")
pred = 3.0 * 2.0 ** -53
rejects("MEXC entry equal to the rule's magnitude", base + tvx(0, struct.pack("<d", 3.0), [C._enc_mexc(0, 1, [0], [pred])]), "E_DOMAIN")
ok = base + tvx(0, struct.pack("<d", 3.0), [C._enc_mexc(0, 1, [0], [1.0])])
check("MEXC entry that differs is applied", C.decode(ok)[0]["bound"]["eps"] == [1.0])
rejects("MEXC index beyond the granules", base + tvx(0, struct.pack("<d", 3.0), [C._enc_mexc(0, 1, [1], [0.0, 1.0])]), "E_SHAPE")
rejects("LINKS back-reference before the first value", base + tvx(0, struct.pack("<d", 3.0), [C._enc_links([1])]), "E_REF")
raw_eq = rec(C.MAGS, 1, uv(0) + uv(4) + uv(3) + uv(0) + b"\x80\x80\x80")
EL = dict(ABS, gran="element", mtype="e8")
D2 = defs([{"t": "REPR", "etype": "f32", "dims": [3]}], [(EL, [("explicit",)])], [PROV], [(1, 1, 1)])
rejects("MAGS raw where bcast is canonical", HELLO + D2 + tvx(0, b"\x00" * 12, [raw_eq]), "E_DOMAIN")
huge = rec(C.MAGS, 1, uv(0) + uv(4) + uv(2 ** 40) + uv(1) + b"\x80")
rejects("MAGS bcast count 2^40 (checked before allocation)", HELLO + D2 + tvx(0, b"\x00" * 12, [huge]), "E_SHAPE")
rejects("explicit rule without MAGS", HELLO + D2 + rec(C.TV, 1, uv(0) + b"\x00" * 12), "E_MISSING")
rejects("MAGS mtype differs from the descriptor", HELLO + D2 + tvx(0, b"\x00" * 12, [C._enc_mags(0, 1, [1.0, 2.0, 3.0])]), "E_DOMAIN")
ok = HELLO + D2 + tvx(0, b"\x00" * 12, [C._enc_mags(0, 4, [2.0 ** -k for k in range(3)] )])
check("MAGS e8 accepted", C.decode(ok)[0]["bound"]["eps"] == [1.0, 0.5, 0.25])
bad_const = rec(C.BDESC, 1, uv(1) + uv(0) + uv(3) + uv(0) + uv(0) + uv(1) + uv(1) + uv(2) + struct.pack("<dd", 1.0, 1.0))
rejects("const rule listing equal magnitudes", HELLO + rec(T["DEFS"], 1, bad_const), "E_DOMAIN")
neg_c = rec(C.BDESC, 1, uv(1) + uv(0) + uv(3) + uv(0) + uv(0) + uv(1) + uv(2) + uv(0) + struct.pack("<dd", -1.0, 0.0))
rejects("scaled rule with c < 0", HELLO + rec(T["DEFS"], 1, neg_c), "E_DOMAIN")
grease = rec(0x7D, 1, b"anything")
ok = base + tvx(0, struct.pack("<d", 3.0), [grease])
check("unknown safe-to-ignore child (GREASE 0x7D) in TVX is skipped", C.decode(ok)[0]["bound"]["eps"] == [pred])
rejects("unknown must-understand child (0x78) in TVX", base + tvx(0, struct.pack("<d", 3.0), [rec(0x78, 1, b"")]), "E_UNKNOWN_CRITICAL")
rejects("children out of order (LINKS before MEXC)", HELLO + D1 + tv(0, 1.0) + tvx(0, struct.pack("<d", 3.0), [C._enc_links([1]), C._enc_mexc(0, 1, [0], [1.0])]), "E_ORDER")
dg = rec(T["DIGEST"], 1, uv(1) + b"\x00" * 32)
rejects("wrong DIGEST on a templated value (checked on the expanded form)", base + tvx(0, struct.pack("<d", 3.0), [dg]), "E_DIGEST")
good = xf.enc_record(T["DIGEST"], 1, uv(1) + bytes.fromhex(S.digest({"repr": {"etype": "f64", "dims": []}, "data": struct.pack("<d", 3.0)})))
check("right DIGEST on a templated value", len(C.decode(base + tvx(0, struct.pack("<d", 3.0), [good]))) == 1)
seed = rec(T["SEED"], 1, b"\x01\x02")
PS = dict(PROV, seed="ff")
D3 = defs([F64], [(ABS, [SCALED])], [PS], [(1, 1, 1)])
rejects("SEED in the template PROV and in the value", HELLO + D3 + tvx(0, struct.pack("<d", 3.0), [seed]), "E_DUPLICATE")
D4 = defs([F64], [(ABS, [SCALED])], [PROV], [(1, 1, 0)])
rejects("open PROV slot left empty", HELLO + D4 + tv(0, 1.0), "E_MISSING")
ok = HELLO + D4 + tvx(0, struct.pack("<d", 3.0), [xf.enc_prov(dict(PROV, op="arith.mul"))])
check("open PROV slot filled by the value", C.decode(ok)[0]["prov"]["op"] == "arith.mul")
rejects("PROV given by the template and the value", base + tvx(0, struct.pack("<d", 3.0), [xf.enc_prov(PROV)]), "E_DUPLICATE")
rejects("TVX with no children (canonical form is TV)", base + tvx(0, struct.pack("<d", 3.0), []), "E_DOMAIN")
nan = base + tv(0, float("nan"))
check("NaN data: scaled rule gives +inf (Rule 1.4)", C.decode(nan)[0]["bound"]["eps"] == ["inf"])

print(f"\n{len(FAIL)} failure(s)")
sys.exit(1 if FAIL else 0)
