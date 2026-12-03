"""Designer's evidence on the six review-test lines that 'synthesis' disputed, re-examined under redesign A
(synthesis-xa, expansion-canonical), and on the lines that redesign A newly makes print FINDING.

    cd /home/user/sq0 && python3 evidence/scripts/formal_xf_economy/candidates/synthesis-xa/review_fixes_test.py

It imports the reviewers' own test modules (review1_test.py, review2_test.py, copied unchanged from synthesis/) and
re-runs their probes. Every line is PASS (a behaviour DESIGN.md claims holds), DISPUTE (a review-test line that prints
FINDING, with the measurement that contradicts it; for the reviewer to accept or reject), STATUS (what the redesign did to
a disputed line) or INFO. Exit status 1 iff a PASS-type check fails (printed as FAIL). Nothing here is independently
verified: under D24 no finding is 'resolved' by this file.

Threat model (owner rule): the group root is an unkeyed SHA-256 Merkle root. It detects accidental faults and reader
divergence, and lets a party that already holds an authenticated copy of it check content. It does not detect
deliberate modification by an intermediary who can rewrite the group and recompute the root.
"""
import hashlib
import os
import random
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import codec as C  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402
import review1_test as R1  # noqa: E402
import review2_test as R2  # noqa: E402

xf, uv, rec, T = C.xf, C.enc_uv, C.enc_record, C.T
H3, H2 = C._hello(C.LABEL3), C._hello("draft.2")
COUNT = {"PASS": 0, "FAIL": 0, "DISPUTE": 0, "STATUS": 0, "INFO": 0}


def say(kind, tag, msg):
    COUNT[kind] += 1
    print(f"{kind:8s}[{tag}] {msg}", flush=True)


def ok(cond, tag, msg):
    say("PASS" if cond else "FAIL", tag, msg)


def code_of(b):
    try:
        C.decode(b)
        return "accepted"
    except xf.XFError as e:
        return e.code


# ---------------------------------------------------------------- review 1, R1 REPR_REF children --
def r1_ref_children():
    note, grease = R1.NOTE_OK, R1.GREASE
    defs = xf.enc_message({"t": "DEFS", "defs": [{"t": "REPR", "etype": "f64", "dims": []},
                                                 {"t": "PROV", "origin": "engine-output", "producer": "11" * 16, "op": "x"}]}, [])
    val = rec(T["VALUE"], 1, rec(T["REPR_REF"], 1, uv(0) + note + grease) + rec(T["BOUND"], 1, uv(0) + uv(0) + uv(0)) +
              rec(T["PROV_REF"], 1, uv(0) + note) + rec(T["DATA"], 1, struct.pack("<d", 1.0)))
    s = H2 + defs + val
    ok(C.expand(s) == [val], "R1 REPR_REF fixed", "expand() returns the inline VALUE byte for byte, the reference records' NOTE and "
       "GREASE children included (the reviewer's fix: no resolution in expand)")
    # what every re-encoding through the value model does: the harness RichValue, by its own definition, has no slot for them
    harness = S.from_xf_value(xf.decode_stream(s)[-1], *_defs(s))
    inline = xf.enc_value(S.to_xf_value(harness), [])
    say("DISPUTE", "R1 REPR_REF children", "review1 still prints FINDING for 'decode->encode into a GROUP keeps them = False'. "
        "decode() returns the harness RichValue, whose definition (semantics.py docstring: 'Not part of a value ... children of "
        "REPR_REF and PROV_REF (they belong to the reference, not the referent)') has no slot for them, so no encoder fed by "
        f"decode() can keep them: re-encoding the same value as a draft.2 inline VALUE also drops them (NOTE kept: "
        f"{note in inline}, GREASE kept: {grease in inline}). DESIGN.md sec 4.1 F2 now states the rule (a re-encoding drops "
        "reference annotations; a pass-through relay keeps the draft.2 records, Rule 5.2), as the reviewer's fix allows. "
        "Redesign A does not change this line: it is a harness-definition question (S-O8), proposal in DESIGN.md sec 12")


def _defs(s):
    ctx = xf.Ctx()
    buf = memoryview(s)
    pos = 0
    while pos < len(s):
        t, v, bs, be, st = xf.read_header(buf, pos, len(s))
        if t == T["DEFS"]:
            xf.parse_body(t, buf, bs, be, ctx, 1)
        pos = be
    return list(ctx.reprs), list(ctx.provs)


# ---------------------------------------------------------------- review 1, R3 seeds-outside-root --
def r1_seeds():
    vals = [R1.sc(1.0 + i, seed=f"{i:04x}") for i in range(4)]
    s = C.encode(vals, {"force": True})
    # (a) the reviewer's model: parse_group's OUTPUT is changed after parse_group returned, i.e. after the root check
    orig = C.parse_group

    def post(field):
        def f(buf, bs, be, start, *a):
            ms, info = orig(buf, bs, be, start, *a)
            for m in ms:
                if field == "seed" and m.seed is not None:
                    m.seed = m.seed[::-1]
                if field == "data":
                    m.data = m.data[::-1]
            return ms, info
        return f
    res = {}
    for field in ("seed", "data"):
        C.parse_group = post(field)
        try:
            d = C.decode(s)
            res[field] = "accepted, " + ("seeds " + str([v["prov"].get("seed") for v in d]) if field == "seed" else
                                         "DATA " + d[1]["data"].hex())
        except xf.XFError as e:
            res[field] = e.code
        finally:
            C.parse_group = orig
    # (b) a reader whose SEEDS parser reads form 1 byte-reversed, where a reader's SEEDS parser runs: before the root
    od = C.derive_seeds

    def rev(buf, cbs, cbe, n, cst):
        return [x[::-1] if x is not None else None for x in od(buf, cbs, cbe, n, cst)]
    C.derive_seeds = rev
    try:
        got = code_of(s)
    finally:
        C.derive_seeds = od
    ok(got == "E_DIGEST", "R3 seeds fixed", f"a reader whose SEEDS parser reads form 1 byte-reversed: {got} (the root covers X_j, "
       "seeds included: DESIGN.md sec 5.1)")
    ok(res["seed"].startswith("accepted, seeds ['0000', '0001', '0002', '0003']") and res["data"].startswith("accepted, DATA " +
                                                                                                         struct.pack("<d", 2.0).hex()),
       "R3 seeds-outside-root", f"the reviewer's divergent reader (members changed after parse_group returned, i.e. after the root "
       f"check): seed patch -> {res['seed']}; DATA patch -> {res['data'][:40]}..: the delivered values are those that were hashed")
    say("STATUS", "R3 seeds-outside-root", "review1's line now prints PASS. Cause: DESIGN.md sec 6.1 'deliver what you hashed': every "
        "delivered value is parsed from the bytes X_j that entered the root, never re-derived from the reader's member objects. "
        "The format cannot stop a reader that breaks this rule (forward_test.py F8 models one); it makes the rule checkable")


# ---------------------------------------------------------------- review 1, R5 refusal scope --
def r1_refusal():
    a = C.encode(W.W1(50), {"force": True})
    vb = [R1.sc(1.0 + i) for i in range(49)] + [dict(R1.sc(99.0), repr={"etype": "f64", "dims": [], "notes": ["r"]})]
    gb = C.encode(vb, {"force": True})
    c = C.encode(W.W4(50), {"force": True})
    tail = C.encode(W.W1(1))[len(H2):]
    n, _, root, kids = R1.split_group(gb[len(H3):])
    reprs = [i for i, (t, _) in enumerate(kids) if t == T["REPR"]]
    ks = list(kids)
    i = reprs[-1]
    new_repr = rec(T["REPR"], 1, R1.body_of(kids[i][1]) + rec(0x100, 1, b"\x01"))
    ks[i] = (T["REPR"], new_repr)
    s_rev = a + R1.join_group(n, root, ks) + c[len(H3):] + tail                 # the reviewer's construction: old root
    rep = C.decode_report(s_rev)
    ok([r["code"] for r in rep["refused"]] == ["E_DIGEST"] and len(rep["values"]) == 101, "R5 reviewer's stream",
       f"the reviewer's stream: decode() {code_of(s_rev)}; decode_report() delivers {len(rep['values'])} of 151 and refuses group B "
       f"as a record ({[(r['code'], r['n']) for r in rep['refused']]}): its template changed under its old root")
    ms = [C.member_of(v)[0] for v in vb]
    ms[49].rt = C.parse_template(T["REPR"], new_repr)
    s_fut = a + R1.join_group(n, C.group_root(ms), ks) + c[len(H3):] + tail     # the same group as a future writer emits it
    rep = C.decode_report(s_fut)
    ok(len(rep["values"]) == 150 and [(r.get("member"), r["code"], r.get("root_verified")) for r in rep["refused"]] ==
       [(49, "E_UNKNOWN_CRITICAL", True)], "R5 scope", f"the same group re-rooted as a future writer emits it: decode_report() "
       f"delivers {len(rep['values'])} of 151; refused: member 49 only (E_UNKNOWN_CRITICAL, root verified). decode(): {code_of(s_fut)}")
    say("DISPUTE", "R5 refusal scope", f"review1 still prints FINDING, now with {code_of(s_rev)}: its group appends a must-understand "
        "child to a template but keeps the old root, and in redesign A the root covers templates through X_j and is checked "
        "before any member is interpreted, so that byte string is corrupt to every reader. The substance of the finding (only "
        "the dependant stops) holds for a correctly rooted group, member by member, in decode_report(). decode() stays the "
        "strict reader that stops at the first refusal; a D-formal-28 reader is the salvaging one (DESIGN.md sec 6)")


def r1_future_critical():
    """Redesign A makes two more review-1 lines print FINDING: R4 'future-critical' (its PROV-template case) and R4
    'future-critical-in-VEXT'. Same cause as R5: a template edited under its old root is E_DIGEST."""
    vals = [dict(R1.sc(1.0), notes=["x"]), R1.sc(2.0)]
    ms = [C.member_of(v)[0] for v in vals]
    n, _, root, kids = R1.split_group(C.canon(ms)[0])
    out = {}
    for name, t in (("PROV", T["PROV"]), ("VEXT", C.VEXT)):
        raw = [k for tt, k in kids if tt == t][0]
        new = rec(t, 1, R1.body_of(raw) + rec(0x100, 1, b"ctx"))
        ks = sorted([(tt, new if tt == t else k) for tt, k in kids], key=lambda x: x[0])
        old_root = code_of(H3 + R1.join_group(n, root, ks))
        tp = C.parse_template(t, new)
        ms2 = [C.member_of(v)[0] for v in vals]
        for m in ms2:
            if (m.pt if t == T["PROV"] else m.xt) is not None and (m.pt if t == T["PROV"] else m.xt).raw == raw:
                setattr(m, "pt" if t == T["PROV"] else "xt", tp)
        rep = C.decode_report(H3 + R1.join_group(n, C.group_root(ms2), ks))
        out[name] = (old_root, len(rep["values"]), [(r.get("member"), r["code"], r.get("root_verified")) for r in rep["refused"]])
    ok(all(v[0] == "E_DIGEST" for v in out.values()) and out["VEXT"][1] == 1 and out["PROV"][1] == 0,
       "R4 future-critical", f"a later must-understand child in a template: with the old root {[v[0] for v in out.values()]}; re-rooted, "
       f"decode_report() -> PROV (used by both members): {out['PROV'][1]} delivered, {out['PROV'][2]}; VEXT (used by member 0): "
       f"{out['VEXT'][1]} delivered, {out['VEXT'][2]}")
    say("DISPUTE", "R4 future-critical / R4 future-critical-in-VEXT", "review1 now prints FINDING for these two lines (synthesis: "
        "PASS), because the expected codes (E_DOMAIN, E_UNKNOWN_CRITICAL, E_VERSION) do not include E_DIGEST. The cause is the "
        "precedence change: integrity first (the root, over X_j), interpretation after. The reviewer's byte strings are not "
        "groups a future writer emits; re-rooted, the older reader refuses exactly the users and never misreads")


# ---------------------------------------------------------------- review 2, R2 shift width --
def ru_u64_new(M, c, mt, shift_semantics="x86"):
    """review2_test.ru_u64 (the reviewer's line-by-line 64-bit port, masked shifts) with the one line the normative
    pseudo-code now has: 'if s >= bitlen(mant): q = 1' before any shift by s (DESIGN.md sec 2.4)."""
    MASK = (1 << 64) - 1

    def shr(x, s):
        return x >> (s & 63)

    def shl(x, s):
        return (x << (s & 63)) & MASK
    if M is None:
        return C.mag_inf(mt)
    mant, ex = M
    if mant == 0:
        return 0
    e = ex + c
    L = mant.bit_length()
    E = L - 1 + e
    if mt == 4:
        k = E + (0 if mant & (mant - 1) == 0 else 1) + 127
        return 1 if k < 1 else 255 if k > 254 else k
    w, bias, p = C.MT_FMT[mt]
    emax, emin = (1 << w) - 2 - bias, 1 - bias
    if E > emax:
        return C.mag_inf(mt)
    if E >= emin:
        s = L - (p + 1)
        if s > 0:
            q = shr(mant, s)
            if mant & ((shl(1, s) - 1) & MASK):
                q += 1
            if q == 1 << (p + 1):
                q >>= 1
                E += 1
                if E > emax:
                    return C.mag_inf(mt)
        else:
            q = shl(mant, -s)
        return (((E + bias) << p) | (q - (1 << p))) & ((1 << (8 * C.MSIZE[mt])) - 1)
    s = (emin - p) - e
    if s >= L:                                     # the normative guard
        return 1
    if s > 0:
        q = shr(mant, s)
        if mant & ((shl(1, s) - 1) & MASK):
            q += 1
    else:
        q = shl(mant, -s)
    return q & ((1 << (8 * C.MSIZE[mt])) - 1)


def r2_shift():
    rng = random.Random(7)                         # the reviewer's seed and case distribution (review2_test.section_R2)
    bad_old = bad_new = cases = 0
    FMT = R2.FMT
    for _ in range(100000):
        et = rng.choice(["f64", "f32", "f16", "bf16"])
        bits = {"f64": 64, "f32": 32, "f16": 16, "bf16": 16}[et]
        u = rng.getrandbits(bits - 1)
        M = C.split_abs(u, C.E_FMT[et]) if (u >> FMT[et][2]) != (1 << FMT[et][0]) - 1 else None
        mt = rng.choice([1, 2, 3])
        c = rng.randint(-C.MAX_C, C.MAX_C) if rng.random() < 0.5 else rng.randint(-1200, 40)
        ref = C.ru_scaled(M, c, mt)
        cases += 1
        bad_old += R2.ru_u64(M, c, mt) != ref
        bad_new += ru_u64_new(M, c, mt) != ref
    ok(bad_new == 0, "R2 shift fixed", f"the reviewer's masked-shift 64-bit port plus the normative guard 'if s >= bitlen(mant): q = 1' "
       f"agrees with codec.ru_scaled on {cases:,} of the reviewer's cases ({bad_new} differ)")
    # end to end, the reviewer's case
    rr = random.Random(11)
    xs = [rr.uniform(0.5, 4.0) for _ in range(14)] + [2.5e-100, 7e-101]
    vals = [R2.V("f64", [16], R2.f64b(*xs), R2.Bd("abs", "element", "f32", [float(R2.pat_value(R2.my_ru(R2.my_E(
        struct.unpack("<Q", struct.pack("<d", x))[0], "f64"), -24, 2), 2)) for x in xs]))]
    good = C.encode(vals, {"force": True})
    port = R2.load_codec("all")
    port.ru_scaled = lambda M, c, mt: ru_u64_new(M, c, mt)
    w = port.encode(vals, {"force": True})
    ok(R2.code_of(good, port) == "accepted" and w == good, "R2 end to end fixed",
       f"the reviewer's end-to-end case with the guarded port: port reader {R2.code_of(good, port)}, port writer byte-identical {w == good}")
    port0 = R2.load_codec("all")
    port0.ru_scaled = lambda M, c, mt: R2.ru_u64(M, c, mt)
    try:
        w0 = code_of(port0.encode(vals, {"force": True}))
    except Exception as e:  # noqa: BLE001
        w0 = f"crash {type(e).__name__}"
    say("DISPUTE", "R2 shift width / R2 end to end", f"review2 still prints FINDING because its ru_u64 ports the pre-fix "
        f"pseudo-code ({bad_old:,} of {cases:,} differ). The fix is in the specification: DESIGN.md sec 2.4 gives the "
        "shift-free branch normatively, and selftest.py sec 10 checks a 64-bit port that asserts every shift < 64. Redesign A "
        f"changes one detail: a writer with the unguarded port now gets {w0} (it writes exceptions equal to the rule's value, "
        "which the retained no-dead-content rule refuses; synthesis said E_NONCANONICAL). Without that rule this writer's "
        "group would be accepted with the correct values; the rule trades that robustness for a smaller channel (DESIGN.md sec 4.2)")


# ---------------------------------------------------------------- review 2, R3 SEEDS --
def r2_seeds():
    # R3a: the counter-first writer, one value with seed 05
    vals = [R2.sc(1.0, seed="05")]
    C.seeds_body = R2.seeds_body_counter_first
    try:
        b = C.encode(vals, {"force": True})
    finally:
        C.seeds_body = R2._SEEDS_BODY
    got = code_of(b)
    seed = C.decode(b)[0]["prov"].get("seed") if got == "accepted" else None
    ok(got == "accepted" and seed == "05", "R3a", f"the counter-first writer's group: the conforming reader {got}, seed {seed}. "
       "Every valid SEEDS form is read, so the writer's choice of form cannot lose a seed (synthesis: E_NONCANONICAL; its first "
       "draft lost the seed silently). review2_test.py section R3 now runs to the end and prints PASS for R3a and R3b")
    # R3b: form 1, w = 9, carry across the 64-bit boundary; a uint64-counter reader
    vals2 = [R2.sc(1.0, seed="00" + "ff" * 8), R2.sc(2.0, seed="01" + "00" * 8)]
    b2 = C.encode(vals2, {"force": True})
    ms = [m for k, m, _ in C.walk(b2) if k == "value"]
    conf = [m.seed.hex() for m in ms]
    u64 = R2.counter_u64(bytes.fromhex(conf[0]), 2)
    ms_u64 = [C.Mem(m.rt, m.bt, m.pt, m.xt, m.data, m.mags, m.inputs, s) for m, s in zip(ms, u64)]
    same = C.group_root(ms_u64) == C.group_root(ms)
    od = C.derive_seeds
    C.derive_seeds = lambda buf, cbs, cbe, n, cst: R2.counter_u64(od(buf, cbs, cbe, n, cst)[0], n)
    try:
        got = code_of(b2)
    finally:
        C.derive_seeds = od
    ok(not same and got == "E_DIGEST", "R3b fixed", f"form 1, w = 9: conforming seeds {conf}, a uint64-counter reader derives "
       f"{[s.hex() for s in u64]}; roots equal: {same}; that reader, run end to end: {got}")


# ---------------------------------------------------------------- review 2, R5 group-level free bytes --
def r2_free_bytes():
    vals = [R2.sc(1.0), R2.sc(2.0), R2.sc(3.0, op="arith.mul")]
    ms = [C.member_of(v)[0] for v in vals]
    n, _, root, kids = R2.split_group(C.canon(ms)[0])
    g = H3 + R2.join_group(n, root, sorted(kids + [(0x7D, rec(0x7D, 1, b"covert payload 0123456789"))], key=lambda x: x[0]))
    gi = C.groups(g)[0]
    relay = C.encode_group(C.decode(g), gi["retained"])
    ok(gi["retained"] and relay == g, "R5 exposure fixed", "the unknown child is reported by groups() ('retained') and carried by "
       "encode_group(), so a relay applies Rule 5.2/5.3 to it knowingly")
    d2 = H2 + rec(0x7D, 1, b"covert payload 0123456789") + xf.enc_value(S.to_xf_value(vals[0]), [])
    alt = C.encode(vals, {"force": True, "mags_modes": [C.PLAIN]})
    ok(alt != g and C.expand(alt) == C.expand(g) and C.groups(alt)[0]["root"] == gi["root"], "R5 second encodings",
       "a PLAIN encoding of the same three values is accepted with the same expansion and root (one of many: adversarial_test.py B)")
    say("STATUS", "R5 group-level free bytes", "review2 still prints FINDING for 1 of its 5 alternatives (the GREASE child, F4: "
        "refusing it would break D-formal-28 refinement 1 and SPEC sec 2 GREASE; draft.2 accepts the same bytes at the top "
        f"level: {[m.get('t') for m in xf.decode_stream(d2)]}). Redesign A supersedes the finding's premise: it no longer claims "
        "one encoding per group. Every valid encoding of the same expansion is accepted, so the review's set UNDERSTATES "
        "redesign A's malleability: adversarial_test.py B accepts 8 of the reviewers' pairs, and a POW2 column alone admits "
        "every c with |c| <= 4096. The channel is in the compact bytes only; value identity, the root and any signature over "
        "it are unaffected (DESIGN.md sec 4.4, sec 8)")


def main():
    for f in (r1_ref_children, r1_seeds, r1_refusal, r1_future_critical, r2_shift, r2_seeds, r2_free_bytes):
        f()
    print(f"\nreview_fixes_test: {COUNT}")
    return 1 if COUNT["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
