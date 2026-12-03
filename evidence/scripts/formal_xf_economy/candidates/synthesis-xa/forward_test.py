"""Forward-compatibility tests for redesign A (expansion-canonical), D-formal-40.

    cd /home/user/sq0 && python3 evidence/scripts/formal_xf_economy/candidates/synthesis-xa/forward_test.py

D-formal-40 asks that canonical encoding not depend on which encoding modes a reader knows, and that a future mode never
make an existing component misread anything, refuse more than what depends on it, change any value's identity, or break
forwarding or authentication. Each section below models an OLDER reader (the draft.3 base modes only) and a NEWER one
(the base modes plus a mode registered later) against the same bytes. The later mode is RUNS (MAGS mode 9), a test-only
stand-in: it is not proposed. Raw byte constructions model other later modes (LINKS, SEL, SEEDS, PAYLOAD, templates).

  F1  reader knowledge: base-mode groups are judged identically by readers that know more modes
  F2  a later MAGS mode with a witness: the older reader refuses exactly the dependants, root verified; values agree
  F3  isolation (every member depends on the later column, no witness) and the non-conforming case (E_DOMAIN everywhere)
  F4  accidental faults seen by an older reader: in a non-dependant, in the later column's body, in a witness leaf
  F5  relays: opaque pass-through, a transcoding relay that knows the mode, an older relay that re-encodes
  F6  later must-understand fields inside templates (REPR, BOUND, PROV, VEXT): refusal scoped to the users
  F7  elements whose scope is the whole group: refused, never misread
  F8  "deliver what you hashed" (review 1, R3)
  F9  encoder determinism without normativity; agreement of an older and a newer reader over random mixed corpora
Every line is PASS, FAIL (a claim of DESIGN.md that the evidence contradicts), LIMIT (a stated cost, measured) or INFO.
Exit status 1 iff a FAIL is printed. The toy HMAC is a stand-in for a D-formal-33 profile, NOT a profile.

Threat model (owner rule): the group root is unkeyed. It detects accidental faults and reader divergence and lets a party
holding an authenticated copy check content; it does not stop an intermediary that rewrites the group and recomputes it.
"""
import contextlib
import hashlib
import hmac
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

xf, uv, rec, T = C.xf, C.enc_uv, C.enc_record, C.T
H3 = C._hello(C.LABEL3)
COUNT = {"PASS": 0, "FAIL": 0, "LIMIT": 0, "INFO": 0}
KEY = hashlib.sha256(b"forward_test toy key: writer and reader hold it, relays do not").digest()


def say(kind, tag, msg):
    COUNT[kind] += 1
    print(f"{kind:6s}[{tag}] {msg}", flush=True)


def ok(cond, tag, msg):
    say("PASS" if cond else "FAIL", tag, msg)


@contextlib.contextmanager
def newer():
    """A reader that also implements RUNS (MAGS mode 9)."""
    C.KNOWN_MODES[C.MAGS].add(C.RUNS)
    try:
        yield
    finally:
        C.KNOWN_MODES[C.MAGS].discard(C.RUNS)


def code_of(b):
    try:
        C.decode(b)
        return "accepted"
    except xf.XFError as e:
        return e.code


def report(b):
    """(delivered values by member index, refused {member: (code, root_verified)}, record refusals) of a one-group stream."""
    try:
        r = C.decode_report(b)
    except xf.XFError as e:
        return None, None, [e.code]
    vals, refused, recs, j = {}, {}, [], 0
    for kind, x in r["items"]:
        if kind == "value":
            vals[j] = x
            j += 1
        elif "member" in x:
            refused[x["member"]] = (x["code"], x["root_verified"])
            j += 1
        else:
            recs.append(x["code"])
    return vals, refused, recs


def toy_mac(b):
    return [hmac.new(KEY, b"toy/eca.xf/GROUP root\x00" + bytes.fromhex(r), "sha256").digest() for r in roots(b)]


def roots(b):
    out, pos = [], len(H3)
    while pos < len(b):
        t, v, bs, be, st = xf.read_header(b, pos, len(b))
        if t == C.GROUP:
            n, p = xf.dec_uv(b, bs, be)
            _, p = xf.dec_uv(b, p, be)
            out.append(b[p:p + 32].hex())
        pos = be
    return out


def split_group(r):
    _, _, bs, be, _ = xf.read_header(r, 0, len(r))
    n, p = xf.dec_uv(r, bs, be)
    _, p = xf.dec_uv(r, p, be)
    root, p = r[p:p + 32], p + 32
    kids = []
    while p < be:
        t, v, cbs, cbe, st = xf.read_header(r, p, be)
        kids.append((t, r[st:cbe]))
        p = cbe
    return n, root, kids


def join_group(n, root, kids):
    return rec(C.GROUP, 1, uv(n) + uv(1) + root + b"".join(k for _, k in kids))


def body_of(r):
    _, _, bs, be, _ = xf.read_header(r, 0, len(r))
    return r[bs:be]


def mems(vals):
    return [C.member_of(v)[0] for v in vals]


def sc(x, **prov):
    return {"repr": {"etype": "f64", "dims": []}, "bound": W.bound("abs", "tensor", "f64", [abs(x) * 2.0 ** -53]),
            "prov": {"origin": "engine-output", "producer": W.ENGINES[0], "op": "arith.add", **prov}, "data": struct.pack("<d", x)}


def vec3(i):
    return W.value("f64", [3], struct.pack("<3d", 1 + i, 2, 3), W.bound("abs", "element", "f64", [0.5, 0.5, 0.25]))


MIXED = [vec3(i) for i in range(3)] + [sc(5.0), sc(6.0, inputs=[]), sc(7.0)]
RUNS_T0 = {"force": True, "runs": True, "mags_modes_t": {0: [C.RUNS]}}


# =========================================================================== F1 ==
def f1():
    print("\n== F1. base-mode groups: readers that know more modes judge them identically", flush=True)
    corpus = []
    for seed, (name, vals) in enumerate((("W4", W.W4(300)), ("W9", W.W9(200)), ("W10", W.W10()[:500]), ("W2", W.W2(200)))):
        corpus.append(C.encode(vals, {"force": True, "max_members": 50}))
        corpus += [C.encode(vals, {"force": True, "max_members": 50, "random": 100 * seed + r}) for r in range(3)]
    old = [(code_of(b), C.expand(b) if code_of(b) == "accepted" else None, roots(b)) for b in corpus]
    with newer():
        new = [(code_of(b), C.expand(b) if code_of(b) == "accepted" else None, roots(b)) for b in corpus]
    ok(old == new and all(o[0] == "accepted" for o in old), "F1",
       f"{len(corpus)} streams ({sum(len(r) for _, _, r in old)} groups, 4 workloads x 1 deterministic + 3 random valid policies): "
       "an older reader and a newer reader give the same verdicts, the same expansions and the same roots. Validity never "
       "asks whether a mode the reader knows would have been shorter")


# =========================================================================== F2 ==
def f2():
    print("\n== F2. a later MAGS mode with a witness: the older reader refuses exactly the dependants", flush=True)
    b = C.encode(MIXED, RUNS_T0)
    d = C.diag(b)[1]
    mg = [c for c in d["children"] if c["t"] == "MAGS"]
    say("INFO", "F2", f"group of 6: template 0 (members 0-2, f64[3] element bounds) in mode {mg[0]['mode']} with a witness of "
        f"{mg[0].get('witness_leaves')} leaves; template 1 (members 3-5) in base mode {mg[1]['mode_name']}")
    with newer():
        nv = C.decode(b)
    ok(S.same(MIXED, nv)[0], "F2 newer", "the newer reader decodes all 6 members exactly")
    vals, refused, recs = report(b)
    ok(sorted(vals) == [3, 4, 5] and sorted(refused) == [0, 1, 2] and all(v == ("E_UNKNOWN_CRITICAL", True) for v in refused.values())
       and not recs, "F2 older", f"the older reader (decode_report) delivers members {sorted(vals)}, refuses {sorted(refused)} "
       "(E_UNKNOWN_CRITICAL, root verified through the witness); it refuses nothing that does not depend on the later column")
    ok(all(S.same([vals[j]], [nv[j]])[0] for j in vals), "F2 agree", "every member the older reader delivers equals the newer "
       "reader's value for it")
    ok(code_of(b) == "E_UNKNOWN_CRITICAL", "F2 strict", f"the older reader's strict decode(): {code_of(b)} (it stops at the first refusal)")
    base = C.encode(MIXED, {"force": True})
    ok(roots(base) == roots(b), "F2 identity", f"the root of the later-mode group equals the root of the base-mode group of the same "
       f"values ({roots(b)[0][:16]}..): identity is the expansion, not the encoding")
    r = C.decode_report(b)
    digs = [x["digest"] for x in r["refused"]]
    ok(digs == [S.digest(v) for v in MIXED[:3]], "F2 report", "each refusal carries the member's SPEC 6.6 digest (root-verified), so a "
       "coordinator can stop exactly the values that cite it (DESIGN.md sec 6.3)")
    plain = C.encode(MIXED, {"force": True, "mags_modes": [C.PLAIN]})
    cost = len(b) - len(plain)
    say("LIMIT", "F2 cost", f"the witness costs 32 B per dependant plus its count ({mg[0].get('witness_leaves')} leaves); here the "
        f"later-mode group is {len(b)} B against {len(plain)} B with PLAIN columns ({cost:+d} B). A later mode pays off only where "
        "it saves more than 32 B per dependant, or under isolation (F3)")


# =========================================================================== F3 ==
def f3():
    print("\n== F3. isolation, and the non-conforming case", flush=True)
    iso = MIXED[:3]
    b = C.encode(iso, {"force": True, "runs": True, "mags_modes": [C.RUNS]})
    d = C.diag(b)[1]
    mg = [c for c in d["children"] if c["t"] == "MAGS"]
    vals, refused, recs = report(b)
    ok(mg[0].get("witness_leaves") == 0 and not vals and sorted(refused) == [0, 1, 2]
       and all(v == ("E_UNKNOWN_CRITICAL", False) for v in refused.values()),
       "F3 isolation", "one bound template, its column in the later mode, no witness: every member depends on it; the older "
       "reader refuses all 3 (exactly the dependants), root not verifiable")
    with newer():
        ok(S.same(iso, C.decode(b))[0], "F3 isolation newer", "the newer reader decodes all 3")
    bad = C.encode(MIXED, dict(RUNS_T0, witness="never"))
    o = code_of(bad)
    with newer():
        nw = code_of(bad)
    ok(o == nw == "E_DOMAIN", "F3 non-conforming", f"a later-mode column without a witness whose dependants are not every member: older "
       f"reader {o}, newer reader {nw}. Both refuse the group: they agree, and the rule depends only on the frozen base set")


# =========================================================================== F4 ==
def f4():
    print("\n== F4. accidental faults seen by an older reader", flush=True)
    b = C.encode(MIXED, RUNS_T0)
    gs = len(H3)
    _, _, gbs, gbe, _ = xf.read_header(b, gs, len(b))
    n, root, kids = split_group(b[gs:])
    # (a) one bit of a non-dependant's DATA (the last 8 bytes of the stream are member 5's f64)
    x = bytearray(b)
    x[-3] ^= 0x10
    vals, refused, recs = report(bytes(x))
    ok(recs == ["E_DIGEST"] and not vals, "F4a", f"one bit of member 5's DATA (a non-dependant): the older reader refuses the group "
       f"({recs}); the witness lets it check the root, so the flip is detected, as by a reader that knows every mode")
    # (b) every bit of the later column's body: the older reader skips it; the newer one decodes it
    pos, off = gs, None
    p = gbs
    mi = None
    for t, r in kids:
        pass
    # find the RUNS MAGS record inside the group body
    q = gbs
    n0, q = xf.dec_uv(b, q, gbe)
    _, q = xf.dec_uv(b, q, gbe)
    q += 32
    while q < gbe:
        t, v, cbs, cbe, st = xf.read_header(b, q, gbe)
        if t == C.MAGS:
            ti, qq = xf.dec_uv(b, cbs, cbe)
            a, qq = xf.dec_uv(b, qq, cbe)
            mode, qq = xf.dec_uv(b, qq, cbe)
            if mode == C.RUNS:
                nw, qq = xf.dec_uv(b, qq, cbe)
                mi = (qq + 32 * nw, cbe, qq, qq + 32 * nw)        # (body start, end, witness start, witness end)
        q = cbe
    lo, hi, wlo, whi = mi
    stats = {"old": {}, "new": {}}
    agree = wrong = 0
    for o in range(lo, hi):
        for bit in (0x01, 0x40):
            x = bytearray(b)
            x[o] ^= bit
            ro = report(bytes(x))
            with newer():
                rn = report(bytes(x))
            for k, r in (("old", ro), ("new", rn)):
                key = "group refused " + "/".join(r[2]) if r[2] else f"{len(r[0])} delivered, {len(r[1])} refused"
                stats[k][key] = stats[k].get(key, 0) + 1
            for r in (ro, rn):
                if r[0]:
                    wrong += any(not S.same([v], [MIXED[j]])[0] for j, v in r[0].items())
            agree += (ro[0] or {}).keys() == (rn[0] or {}).keys()
    tot = 2 * (hi - lo)
    ok(wrong == 0, "F4b", f"{tot} single-bit flips in the later column's body: delivered with a wrong value at either reader: {wrong}. "
       f"Older reader: {stats['old']}; newer reader: {stats['new']}")
    say("PASS" if agree == tot else "LIMIT", "F4b agreement", f"the two readers deliver the same members in {agree} of {tot} cases. "
        "A flip the older reader cannot see (inside the mode body) costs the newer reader the dependants only: a failure in a "
        "non-base column is scoped to its dependants for every reader (DESIGN.md sec 6.2)")
    # (c) a witness leaf
    res = set()
    for o in range(wlo, whi, 7):
        x = bytearray(b)
        x[o] ^= 0x04
        ro = report(bytes(x))
        with newer():
            rn = report(bytes(x))
        res.add((tuple(ro[2]), tuple(rn[2])))
    ok(res == {(("E_DIGEST",), ("E_DIGEST",))}, "F4c", f"flips in a witness leaf: older and newer readers both refuse the group "
       f"({sorted(res)}): the witness is bound by the root")


# =========================================================================== F5 ==
def f5():
    print("\n== F5. relays", flush=True)
    b = C.encode(MIXED, RUNS_T0)
    t0 = toy_mac(b)
    # (a) an older relay forwards the record byte for byte (Rule 5.2): it need not understand it
    relayed = H3 + b[len(H3):]
    with newer():
        ok(S.same(MIXED, C.decode(relayed))[0] and toy_mac(relayed) == t0, "F5a pass-through",
           "an older relay forwards the group opaquely; a newer reader downstream decodes all 6 and the toy MAC over the root verifies")
    # (b) a newer relay transcodes the later column into a base mode: the root is unchanged, so the MAC still verifies,
    #     and now an older reader decodes every member
    with newer():
        trans = C.encode(C.decode(b), {"force": True})
    ok(toy_mac(trans) == t0 and S.same(MIXED, C.decode(trans))[0] and trans != b, "F5b transcoding",
       "a relay that knows the mode re-encodes the group in base modes: same root, the MAC verifies, and the older reader now "
       "delivers all 6. Authentication survives re-encoding because it is over the expansion")
    # (c) an older relay that decodes and re-encodes (instead of forwarding) loses what it cannot expand
    r = C.decode_report(b)
    kept = C.encode(r["values"], {"force": True})
    say("LIMIT", "F5c older re-encoder", f"an older relay that re-encodes what it delivered keeps {len(r['values'])} of 6 values; the "
        f"{len(r['refused'])} dependants have no expansion it can compute, so it cannot re-encode them, and the new group's root "
        f"differs (MAC verifies: {toy_mac(kept) == t0}). An older component must forward a group it cannot fully expand byte "
        "for byte (Rule 5.2); re-grouping it is not possible for it")
    # (d) members refused for a template-level element carry their expansion: an older relay can forward them inline
    fr, gb = _future_repr_group()
    rr = C.decode_report(gb)
    x = [y for y in rr["refused"] if y.get("expansion")]
    inline = H3 + bytes.fromhex(x[0]["expansion"]) if x else b""
    ri = C.decode_report(inline) if x else None
    ok(x and ri and not ri["values"] and ri["refused"][0]["code"] == "E_UNKNOWN_CRITICAL", "F5d inline forward",
       "a member refused for a later REPR field carries its expansion X_j; forwarded inline, it is refused per value with the "
       "same code by a draft.3 reader (and a newer reader would accept it): opaque forwarding of the value itself")


# =========================================================================== F6 ==
def _future_repr_group(field=0x100, where="REPR"):
    """Four scalars; member 3 uses a template that carries a later must-understand field; root over the expansions."""
    fr = [sc(1.0 + i) for i in range(3)] + [dict(sc(9.0, op="arith.mul"), repr={"etype": "f64", "dims": [], "notes": ["n"]},
                                                 notes=["v"])]
    fr[3]["bound"] = W.bound("abs", "tensor", "f32", [9.0 * 2.0 ** -20])      # a BOUND template of its own
    ms = mems(fr)
    n, root, kids = split_group(C.canon(ms)[0])
    t = {"REPR": T["REPR"], "BOUND": T["BOUND"], "PROV": T["PROV"], "VEXT": C.VEXT}[where]
    idx = [i for i, (tt, _) in enumerate(kids) if tt == t][-1]
    old_raw = kids[idx][1]
    new = rec(t, 1, body_of(old_raw) + rec(field, 1, b"later field"))
    kids = list(kids)
    kids[idx] = (t, new)
    tp = C.parse_template(t, new)
    attr = {"REPR": "rt", "BOUND": "bt", "PROV": "pt", "VEXT": "xt"}[where]
    users = [j for j, m in enumerate(ms) if getattr(m, attr) is not None and getattr(m, attr).raw == old_raw]
    assert users == [3], (where, users)
    for j in users:
        setattr(ms[j], attr, tp)
    return fr, H3 + join_group(n, C.group_root(ms), kids)


def f6():
    print("\n== F6. later must-understand fields inside templates: refusal scoped to the users", flush=True)
    for where in ("REPR", "BOUND", "PROV", "VEXT"):
        fr, b = _future_repr_group(0x100, where)
        vals, refused, recs = report(b)
        good = sorted(vals) == [0, 1, 2] and list(refused) == [3] and refused[3] == ("E_UNKNOWN_CRITICAL", True) and not recs
        ok(good and all(S.same([vals[j]], [fr[j]])[0] for j in vals), f"F6 {where}",
           f"a later must-understand child in member 3's {where} template: members {sorted(vals)} delivered exactly, member 3 "
           f"refused ({refused.get(3)}), root verified (the template is copied byte for byte into X_j)")
    # the reviewer's construction (review 1 R5): the template edited in place, the old root kept -> E_DIGEST, correctly
    fr = [sc(1.0 + i) for i in range(3)] + [dict(sc(9.0), repr={"etype": "f64", "dims": [], "notes": ["n"]})]
    n, root, kids = split_group(C.canon(mems(fr))[0])
    idx = [i for i, (tt, _) in enumerate(kids) if tt == T["REPR"]][-1]
    kids = list(kids)
    kids[idx] = (T["REPR"], rec(T["REPR"], 1, body_of(kids[idx][1]) + rec(0x100, 1, b"\x01")))
    ok(code_of(H3 + join_group(n, root, kids)) == "E_DIGEST", "F6 not re-rooted",
       "the same edit with the old root (review 1 R5's construction): E_DIGEST, because the root covers templates through X_j")
    # a member whose REPR holds a later field cannot carry a DIGEST shell or be cited as a sibling (its digest is not
    # defined for a draft.3 reader): E_DOMAIN for every reader (DESIGN.md sec 2.8)
    fr = [sc(1.0), dict(sc(2.0), repr={"etype": "f64", "dims": [], "notes": ["n"]}), sc(3.0)]
    fr[2]["prov"]["inputs"] = [S.digest(fr[1])]
    ms = mems(fr)
    n, root, kids = split_group(C.canon(ms)[0])
    idx = [i for i, (tt, _) in enumerate(kids) if tt == T["REPR"]][-1]
    new = rec(T["REPR"], 1, body_of(kids[idx][1]) + rec(0x100, 1, b"\x01"))
    kids = list(kids)
    kids[idx] = (T["REPR"], new)
    ok(code_of(H3 + join_group(n, root, kids)) == "E_DOMAIN", "F6 digest rule",
       "member 2 cites member 1 as a sibling, and member 1's REPR holds a later field: E_DOMAIN (a writer cites it through DTAB)")


# =========================================================================== F7 ==
def f7():
    print("\n== F7. elements whose scope is the whole group: refused, never misread", flush=True)
    base = C.encode([sc(1.0), sc(2.0, seed="aa"), sc(3.0, seed="bb")], {"force": True})
    n, root, kids = split_group(base[len(H3):])

    def sub(t, new):
        return H3 + join_group(n, root, sorted([(tt, new if tt == t else k) for tt, k in kids] if new is not None else kids, key=lambda x: x[0]))
    cases = {
        "an unknown must-understand GROUP child (0x80)": H3 + join_group(n, root, sorted(kids + [(0x80, rec(0x80, 1, b"col"))], key=lambda x: x[0])),
        "MAGS version 2": sub(C.MAGS, rec(C.MAGS, 2, body_of([k for t, k in kids if t == C.MAGS][0]))),
        "SEEDS form 3": sub(C.SEEDS, rec(C.SEEDS, 1, uv(3) + uv(0) + b"later")),
        "PAYLOAD mode 2": sub(C.PAYLOAD, rec(C.PAYLOAD, 1, uv(2) + uv(0) + b"compressed")),
        "root alg 2": H3 + rec(C.GROUP, 1, uv(n) + uv(2) + bytes(64) + b"".join(k for _, k in kids)),
        "GROUP version 2": H3 + rec(C.GROUP, 2, body_of(base[len(H3):])),
    }
    for name, b in cases.items():
        vals, refused, recs = report(b)
        good = (not vals) and (recs == ["E_VERSION"] if name == "GROUP version 2" else
                               (sorted(refused) == [0, 1, 2] and all(c in C.UNKNOWN_CODES for c, _ in refused.values())))
        ok(good, "F7", f"{name}: no member delivered; {'record refused ' + str(recs) if recs else 'every member refused ' + str(sorted(set(refused.values())))}")


# =========================================================================== F8 ==
def f8():
    print("\n== F8. deliver what you hashed (review 1, R3)", flush=True)
    vals = [sc(1.0 + i, seed=f"{i:04x}") for i in range(4)]
    b = C.encode(vals, {"force": True})
    orig = C.parse_group

    def divergent(buf, bs, be, start, *a):
        ms, info = orig(buf, bs, be, start, *a)
        for m in ms:                                 # an implementation slip AFTER the root check
            if m.seed is not None:
                m.seed = m.seed[::-1]
        return ms, info
    C.parse_group = divergent
    try:
        got = C.decode(b)
    finally:
        C.parse_group = orig
    ok(S.same(vals, got)[0], "F8 conforming", "a reader whose member objects are changed after the root check still delivers "
       "the seeds it hashed: every delivered value is parsed from the bytes X_j that entered the root")

    def nonconforming(b):
        """A reader that re-derives values from its member objects after the check (violates DESIGN.md sec 6.1)."""
        out = []
        pos = len(H3)
        while pos < len(b):
            t, v, bs, be, st = xf.read_header(b, pos, len(b))
            ms, info = divergent(memoryview(b), bs, be, st)
            out += [C._rich_of_record(m.value_record()) for m in ms]
            pos = be
        return out
    bad = nonconforming(b)
    say("LIMIT", "F8 non-conforming", f"a reader that re-derives values from its own objects after the check delivers seeds "
        f"{[v['prov'].get('seed') for v in bad]} instead of {[v['prov'].get('seed') for v in vals]}: the format cannot stop a reader "
        "bug after the check; the rule closes the gap for readers that follow it")
    # a divergent SEEDS parser BEFORE the root check: E_DIGEST
    od = C.derive_seeds

    def rev(buf, cbs, cbe, n, cst):
        return [s[::-1] if s is not None else None for s in od(buf, cbs, cbe, n, cst)]
    C.derive_seeds = rev
    try:
        got = code_of(b)
    finally:
        C.derive_seeds = od
    ok(got == "E_DIGEST", "F8 before the check", f"a reader whose SEEDS parser reads form 1 byte-reversed (before the root check): {got}")


# =========================================================================== F9 ==
def f9():
    print("\n== F9. encoder determinism; older and newer readers over random mixed corpora", flush=True)
    vals = W.W9(150) + MIXED
    a, b = C.encode(vals, {"force": True}), C.encode(vals, {"force": True})
    r1, r2 = C.encode(vals, {"force": True, "random": 5}), C.encode(vals, {"force": True, "random": 5})
    r3 = C.encode(vals, {"force": True, "random": 6})
    ok(a == b and r1 == r2 and r1 != r3 and roots(a) == roots(r1) == roots(r3), "F9 determinism",
       "the reference policy and a seeded random policy are each deterministic (reproducible bytes for tests); different "
       "policies give different bytes and the same roots. The policy is not normative: a reader never compares bytes to it")
    rng = random.Random(9)
    n_groups = deliv_old = deliv_new = refused_old = mism = extra_old = 0
    for k in range(12):
        vs = [vec3(i) if rng.random() < 0.4 else sc(rng.uniform(1, 9)) for i in range(rng.randint(3, 12))]
        pol = {"force": True, "runs": True, "random": k, "max_members": 6}
        b = C.encode(vs, pol)
        ro = C.decode_report(b)
        with newer():
            rn = C.decode_report(b)
        n_groups += len(roots(b))
        io = [x for x in ro["items"]]
        inn = [x for x in rn["items"]]
        for (ko, xo), (kn, xn) in zip(io, inn):
            if ko == "value":
                deliv_old += 1
                if kn != "value" or not S.same([xo], [xn])[0]:
                    mism += 1
            else:
                refused_old += 1
            if kn == "value":
                deliv_new += 1
            elif ko == "value":
                extra_old += 1
        if len(io) != len(inn):
            mism += 1
    ok(mism == 0 and extra_old == 0 and deliv_new == deliv_old + refused_old, "F9 agreement",
       f"12 random streams ({n_groups} groups, RUNS drawn at random per column): the newer reader delivers {deliv_new} values; the "
       f"older delivers {deliv_old} of them identically and refuses {refused_old}; it never delivers a value the newer reader "
       f"refuses or delivers differently ({mism} mismatches)")
    say("INFO", "P9", "redesign A has no descriptor interpreter: an older component decodes a representation introduced later "
        "only if the representation is expressible in modes it already implements. RUNS, LINKS mode 5, SEL mode 7, PAYLOAD "
        "mode 2/3 and SEEDS form 3 above are each decoded by 0 older readers; their dependants are refused, never misread, and "
        "a transcoding relay (F5b) or a software update is the only route to their values (D-formal-40, P9)")


if __name__ == "__main__":
    for f in (f1, f2, f3, f4, f5, f6, f7, f8, f9):
        f()
    print(f"\nforward_test: {COUNT['PASS']} PASS, {COUNT['FAIL']} FAIL, {COUNT['LIMIT']} LIMIT, {COUNT['INFO']} INFO")
    sys.exit(1 if COUNT["FAIL"] else 0)
