"""Self-test for scoped-groups: round trips, canonical re-encoding, expansion, nesting, rejections.

    python3 selftest.py
"""
import importlib.util
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("sg_codec", os.path.join(HERE, "codec.py"))
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import baselines as B  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402

xf, uv, rec = C.xf, C.enc_uv, C.rec
FAILS = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def rejects(b, code, what):
    try:
        C.decode(b)
        got = "accepted"
    except C.XFError as e:
        got = e.code
    check(got == code, f"reject {what}: want {code}, got {got}")


SMALL = {"W1": (300,), "W2": (300,), "W3": (300,), "W4": (600,), "W5": (12, 50), "W6": (8, 300), "W7": (12, 60)}
POLICIES = [dict(), dict(MAGS_LEVEL=0), dict(MAGS_LEVEL=1), dict(SIBLINGS=False), dict(MAX_GROUP=37), dict(SUBGROUP=25),
            dict(SUBGROUP=7, MAX_GROUP=100)]
DEFAULT = {k: getattr(C, k) for k in ("MAGS_LEVEL", "SIBLINGS", "MAX_GROUP", "SUBGROUP")}

# 1. round trips, canonical re-encoding and expansion, under every policy
for pol in POLICIES:
    for k, v in {**DEFAULT, **pol}.items():
        setattr(C, k, v)
    for name, args in SMALL.items():
        vals = W.ALL[name](*args)
        b = C.encode(vals)
        dec = C.decode(b)
        ok, why = S.same(vals, dec)
        inline = [xf.enc_message(C.inline(v), []) for v in vals]
        check(ok and C.encode(dec) == b and C.expand(b) == inline,
              f"{name} {pol or 'default'}: lossless, re-encodes to the same bytes, expands to the draft.2 inline records")
for k, v in DEFAULT.items():
    setattr(C, k, v)

# 2. draft.2 streams stay valid (superset)
vals = W.W4(200)
check(S.same(vals, C.decode(B.Inline.encode(vals)))[0], "draft.2 inline stream decodes")
check(S.same(vals, C.decode(B.Defs.encode(vals)))[0], "draft.2 DEFS stream decodes")

# 3. context: groups are context-free (copy, reorder), nested groups inherit
a, b2 = W.W2(40), W.W7(5, 20)
ga, gb = C.encode(a), C.encode(b2)
h = xf.enc_message(C.HELLO3, [])
check(S.same(b2 + a, C.decode(h + gb[len(h):] + ga[len(h):]))[0], "two GROUPs reordered: each expands the same (no stream state)")
check(S.same(a + a, C.decode(h + ga[len(h):] + ga[len(h):]))[0], "a GROUP copied twice into one stream expands the same both times")
C.SUBGROUP = 9
check(S.same(a, C.decode(C.encode(a)))[0], "lineage across nested subgroups (sibling references span the root GROUP)")
C.SUBGROUP = 0

# hand-built groups
R8 = xf.enc_repr({"t": "REPR", "etype": "f64", "dims": []})
RI64 = xf.enc_repr({"t": "REPR", "etype": "i64", "dims": []})
P0 = C.enc_prov_tpl({"origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}, None, None)
P1 = C.enc_prov_tpl({"origin": "engine-output", "producer": "22" * 16, "op": "arith.mul"}, None, None)
PIN = C.enc_prov_tpl({"origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}, ["aa" * 32], None)
PSEED = C.enc_prov_tpl({"origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}, None, "0102")
ABS = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "tensor", "mtype": "f64", "eps": []}
BEX = xf.enc_bound({"kind": "exact", "sense": "forward", "derivation": "certified"})
BRULE = C.enc_bound_tpl(ABS, C.Rule(0, 2.0**-53, 0.0, 1).body())
BCOL = C.enc_bound_tpl(ABS, uv(C.COLUMN))


def stream(*recs):
    return h + b"".join(recs)


def G(nv, *ch):
    return rec(C.GROUP, uv(nv) + b"".join(ch))


def M(n, *ch):
    return rec(C.MEMBERS, uv(n) + b"".join(ch))


def PAY(*xs):
    return rec(C.PAYLOAD, struct.pack(f"<{len(xs)}d", *xs))


good = stream(G(2, R8, BRULE, P0, M(2, PAY(3.0, -5.0))))
d = C.decode(good)
check(d[1]["bound"]["eps"] == [5.0 * 2.0**-53] and d[0]["prov"]["op"] == "arith.add", "hand-built GROUP with RULE expands")
# nested group: the inner group's own template is the default for its members, the outer one is still selectable
nest = stream(G(3, R8, BEX, P0, G(2, P1, M(2, rec(C.SEL, uv(2) + uv(1) + bytes([0b01])), PAY(1.0, 2.0))), M(1, PAY(3.0))))
d = C.decode(nest)
check([v["prov"]["op"] for v in d] == ["arith.mul", "arith.add", "arith.add"], "nested GROUP: inner template overrides, outer selectable, scope ends")
check(len(C.decode(stream(G(1, R8, BEX, P0, M(1, PAY(1.0), rec(0x7D, b"y")), rec(0x7D, b"x"))))) == 1, "GREASE children in GROUP and MEMBERS are skipped")
rejects(stream(G(1, R8, BEX, P0, rec(0x7D, b"x"), M(1, PAY(1.0)))), "E_ORDER", "GREASE child out of type order")
d = C.decode(stream(G(1, R8, BEX, PSEED, M(1, PAY(1.0), rec(C.SEEDS, uv(0) + uv(2) + b"\x09")))))
check(d[0]["prov"]["seed"] == "0102", "malformed SEEDS (seed also in template) is skipped, rule 8")
d = C.decode(stream(G(2, R8, BEX, P0, M(2, rec(C.LINKS, uv(0) + uv(2) + uv(0)), PAY(1.0, 2.0)))))
check(d[1]["prov"]["inputs"] == [S.digest(d[0])], "sibling reference expands to the sibling's eca.xf DIGEST")

# 4. rejections (one fault each)
rejects(b"".join([xf.enc_message({**C.HELLO3, "offers": [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.2"}]}]}, []),
                  G(2, R8, BRULE, P0, M(2, PAY(3.0, -5.0)))]), "E_UNKNOWN_CRITICAL", "GROUP in a draft.2 stream")
rejects(good[:-1], "E_TRUNCATED", "truncated GROUP")
rejects(stream(G(3, R8, BRULE, P0, M(2, PAY(3.0, -5.0)))), "E_SHAPE", "nvalues mismatch")
rejects(stream(G(1, R8, BEX, P0, P1, M(1, rec(C.SEL, uv(2) + uv(1) + b"\x00"), PAY(1.0)))), "E_NONCANONICAL", "unused template (selected away)")
rejects(stream(G(1, R8, BEX, P0, P1, M(1, PAY(1.0)))), "E_NONCANONICAL", "unused template (default is the last entry)")
rejects(stream(G(1, R8, BEX, P0, P0, M(1, PAY(1.0)))), "E_DUPLICATE", "duplicate template in scope")
P2 = C.enc_prov_tpl({"origin": "engine-output", "producer": "33" * 16, "op": "arith.add"}, None, None)
rejects(stream(G(1, R8, BEX, P0, P1, P2, M(1, rec(C.SEL, uv(2) + uv(2) + b"\x03"), PAY(1.0)))), "E_REF", "SEL index out of range")
rejects(stream(G(2, R8, BEX, P0, P1, M(2, rec(C.SEL, uv(2) + uv(1) + b"\x03"), PAY(1.0, 2.0)))), "E_NONCANONICAL", "SEL equal to the default")
rejects(stream(G(2, R8, BEX, P0, P1, M(2, rec(C.SEL, uv(2) + uv(1) + b"\x05"), PAY(1.0, 2.0)))), "E_DOMAIN", "SEL padding bit set")
rejects(stream(G(2, R8, BEX, P0, P1, M(2, rec(C.SEL, uv(2) + uv(2) + b"\x01"), PAY(1.0, 2.0)))), "E_NONCANONICAL", "SEL width not minimal")
rejects(stream(G(1, R8, BEX, P0, M(1, rec(C.LINKS, uv(2) + uv(0)), PAY(1.0)))), "E_REF", "sibling reference before the root GROUP")
rejects(stream(G(1, R8, BEX, PIN, M(1, rec(C.LINKS, uv(1)), PAY(1.0)))), "E_NONCANONICAL", "empty LINKS entry under template INPUTS")
rejects(stream(G(1, R8, BEX, P0, M(1, rec(C.LINKS, uv(2) + uv(1)), PAY(1.0)))), "E_REF", "DTAB index without DTAB")
rejects(stream(G(1, R8, BRULE, P0, M(1, rec(C.MAGX, uv(1) + uv(0) + struct.pack("<d", 3.0 * 2.0**-53)), PAY(3.0)))),
        "E_NONCANONICAL", "MAGX entry equal to the RULE value")
rejects(stream(G(1, R8, BRULE, P0, M(1, rec(C.MAGX, uv(1) + uv(1) + struct.pack("<d", 1.0)), PAY(3.0)))), "E_SHAPE", "MAGX position out of range")
rejects(stream(G(1, R8, C.enc_bound_tpl(ABS, uv(C.CONST) + struct.pack("<d", 1.0)), P0, M(1, PAY(1.0)))), "E_NONCANONICAL", "CONST on a tensor bound")
rejects(stream(G(1, R8, bytes(xf.enc_record(xf.T["BOUND"], 1, bytes([1, 0, 3, 0, 0, 1, 1]) + struct.pack("<d", 1.0) +
                                              rec(C.MAGS, C.Rule(0, 1.0, 0.0, 1).body()))), P0, M(1, PAY(1.0)))),
        "E_DOMAIN", "template BOUND with both magnitudes and MAGS")
rejects(stream(G(1, RI64, BRULE, P0, M(1, rec(C.PAYLOAD, struct.pack("<q", 5))))), "E_DOMAIN", "RULE on i64 elements")
rejects(stream(G(2, R8, BRULE, P0, M(2, PAY(1.0)))), "E_LENGTH", "PAYLOAD length")
rejects(stream(G(1, R8, BEX, P0, M(1, PAY(1.0), rec(0x7C, b"")))), "E_UNKNOWN_CRITICAL", "unknown must-understand child in MEMBERS")
rejects(stream(G(0, R8, BEX, P0)), "E_MISSING", "GROUP without values")
rejects(stream(G(0, R8, BEX, P0, M(0, PAY()))), "E_DOMAIN", "MEMBERS n = 0")
rejects(stream(G(1, R8, BCOL, P0, M(1, PAY(1.0)))), "E_MISSING", "COLUMN bound without MAGCOL")
rejects(stream(G(1, R8, BEX, P0, M(1, rec(C.MAGCOL, uv(0)), PAY(1.0)))), "E_NONCANONICAL", "MAGCOL without COLUMN members")
rejects(stream(G(1, R8, BEX, P0, rec(C.DTAB, uv(1) + b"\xaa" * 32), M(1, PAY(1.0)))), "E_NONCANONICAL", "unused DTAB digest")
rejects(stream(G(1, R8, BEX, rec(xf.T["PROV_REF"], uv(0)), M(1, PAY(1.0)))), "E_UNEXPECTED", "DEFS reference inside a GROUP")

# 5. RULE arithmetic: the exact mode equals RU of the exact real value (Fraction reference), BA64 equals Rule 7.1
import math, random  # noqa: E402
from fractions import Fraction  # noqa: E402


def ref(x, a, b_, mt):
    if not math.isfinite(x):
        return math.inf
    y = abs(Fraction(x)) * Fraction(a) + Fraction(b_)
    if y == 0:
        return 0.0
    try:
        c = float(y)
    except OverflowError:
        return math.inf
    return C.q_up(math.nextafter(c, math.inf) if Fraction(c) < y else c, mt)


rng, bad, bad7 = random.Random(9), 0, 0
for _ in range(8000):
    x = rng.choice([rng.uniform(-1e3, 1e3), math.ldexp(rng.random(), rng.randint(-1074, 1023)), 0.0, -0.0, 5e-324, 1.7976931348623157e308, math.inf, math.nan])
    a = rng.choice([math.ldexp(1.0, rng.randint(-1074, 60)), rng.random() * 10.0 ** rng.randint(-300, 300), 0.0])
    b_ = rng.choice([0.0, rng.random() * 10.0 ** rng.randint(-320, 300), 5e-324])
    mt = rng.choice([1, 2, 3, 4])
    bad += struct.pack("<d", C.Rule(0, a, b_, mt).mag(x)) != struct.pack("<d", ref(x, a, b_, mt))
    if math.isfinite(x) and abs(x) < 1e300 and a < 1e300 and b_ < 1e300:
        bad7 += C.Rule(1, a, b_, mt).mag(x) != C.q_up(math.nextafter(math.nextafter(abs(x) * a, math.inf) + b_, math.inf), mt)
check(bad == 0, f"RULE exact mode equals RU(exact real) on 8000 random cases incl. subnormal/overflow/non-finite ({bad} mismatches)")
check(bad7 == 0, f"RULE BA64 mode equals uncertainty.md Rule 7.1 ({bad7} mismatches)")

print(f"\n{len(FAILS)} failure(s)")
sys.exit(1 if FAILS else 0)
