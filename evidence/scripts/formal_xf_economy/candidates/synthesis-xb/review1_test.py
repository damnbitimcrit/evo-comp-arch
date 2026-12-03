"""Adversarial review 1 of the 'synthesis' candidate: the INTEGRITY AND EXTENSIBILITY lens.

    cd /home/user/sq0 && python3 evidence/scripts/formal_xf_economy/candidates/synthesis/review1_test.py

Written by an independent reviewer; it imports codec.py only as the system under test, and builds its inputs as raw
draft.2 bytes with the reference codec (architecture/contracts/exchange-format/ref/xf.py), not with codec.py.

Sections
  R1  bytes in = bytes out: raw draft.2 VALUEs carrying extension children at every level (unknown safe-to-ignore types
      below, between and above the known ones, known safe-to-ignore types in parents that do not allow them, skipped
      NOTE/EVIDENCE/VERIFIED/SEED, unknown versions, multi-byte type numbers, DIGEST/INPUTS children), self, forward
      and duplicate lineage. Each must expand byte for byte to the record it came from, under several policies.
  R2  integrity of the compact form against ACCIDENTAL faults (member reorder/drop/duplicate/splice, template edits,
      lineage retargeting) and the same edits made by an intermediary that recomputes the unkeyed root.
  R3  authentication interaction claims (DESIGN.md sec 5.4): canonical re-encoding relays, inclusion proofs, coverage.
  R4  extensibility: future must-understand and safe-to-ignore extensions, and the canonical-form coupling of new
      encoding alternatives (a later MAGS mode, a later SEEDS form) with archived groups.
  R5  D-formal-28 refinement 2: what an unknown critical element refuses.
  R6  accidental header damage: the silent-loss blast radius.
  R7  Rule 5.1 audit of the new record types.
  R8  the DIGEST field end to end through the encoder.
Every line is PASS (as DESIGN.md claims), FINDING (a defect, or a claim the evidence contradicts), LIMIT (a stated limit,
measured) or INFO. Exit status 1 iff a FINDING is printed.

Threat model used throughout (owner rule): an unkeyed digest detects ACCIDENTAL corruption and lets a party that already
holds an authenticated copy of it check content. It does not detect deliberate modification by an intermediary who can
rewrite the content and recompute the digest. The toy HMAC below is a stand-in for a D-formal-33 profile, not a profile.
"""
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
import baselines as B  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402

xf, uv, rec, T = C.xf, C.enc_uv, C.enc_record, C.T
COUNT = {"PASS": 0, "FINDING": 0, "LIMIT": 0, "INFO": 0}
H2, H3 = C._hello("draft.2"), C._hello(C.LABEL3)
KEY = hashlib.sha256(b"review1 toy key: writer and reader hold it, the intermediary does not").digest()


def say(kind, tag, msg):
    COUNT[kind] += 1
    print(f"{kind:8s}[{tag}] {msg}", flush=True)


def code_of(b):
    try:
        C.decode(b)
        return "accepted"
    except xf.XFError as e:
        return e.code
    except Exception as e:  # noqa: BLE001  a crash is reported, never hidden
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
    return n, alg, r[p:p + 32], records(r[:be], p + 32)


def join_group(n, root, kids, alg=1):
    return rec(C.GROUP, 1, uv(n) + uv(alg) + root + b"".join(k for _, k in kids))


def body_of(r):
    _, _, bs, be, _ = xf.read_header(r, 0, len(r))
    return r[bs:be]


def mems(vals):
    return [C.member_of(v)[0] for v in vals]


def toy_mac(stream):
    """A MAC over (alg, root) of every GROUP, under KEY. A stand-in for a D-formal-33 profile, NOT a profile."""
    return [hmac.new(KEY, b"toy/eca.xf/GROUP\x00" + uv(1) + bytes.fromhex(g["root"]), "sha256").digest() for g in C.groups(stream)]


def rich_of_stream(s):
    """Reference decode (xf.py), then the harness's RichValue form; also returns each VALUE's raw record."""
    msgs = xf.decode_stream(s)
    vals = [S.from_xf_value(m, [], []) for m in msgs if m.get("t") == "VALUE"]
    raws = [r for t, r in records(s) if t == T["VALUE"]]
    return vals, raws


# ------------------------------------------------------------------ raw draft.2 builders (reference codec only) --
NOTE_OK = rec(T["NOTE"], 1, "note ✓".encode())
NOTE_BAD = rec(T["NOTE"], 1, b"\xff\xfe")            # not UTF-8: skipped by rule 8, retained
NOTE_V2 = rec(T["NOTE"], 2, b"a v2 note")             # unknown version of a safe-to-ignore type: retained
GREASE = rec(0x7D, 1, b"grease")
GREASE_MB = rec(0x17F, 1, b"\x00\x01")               # multi-byte type number
EVID_OK = rec(T["EVIDENCE"], 1, b"log:42")
EVID_BAD = rec(T["EVIDENCE"], 1, b"\xc3")
VERIF_OK = rec(T["VERIFIED"], 1, bytes(range(16)) + uv(0) + NOTE_OK)
VERIF_BAD = rec(T["VERIFIED"], 1, bytes(16) + uv(7))   # unknown verdict: skipped, retained


def U(t, v=1, body=None):
    return rec(t, v, body if body is not None else b"u%x" % t)


def kids_sorted(parts):
    return b"".join(r for _, r in sorted(parts, key=lambda p: p[0]))


def tnum(r):
    return xf.dec_uv(r, 0, len(r))[0]


ETS = [("f64", [], 8), ("f32", [4], 4), ("f16", [2, 3], 2), ("bf16", [3], 2), ("i8", [5], 1), ("trit5", [7], None),
       ("u16", [], 2), ("f32", [0], 4), ("f64", [2, 2], 8)]


def rnd_data(rng, et, dims):
    n = 1
    for d in dims:
        n *= d
    if et == "trit5":
        tr = [rng.choice((-1, 0, 1)) for _ in range(n)] + [0] * (-n % 5)
        return bytes(sum((tr[i + k] + 1) * 3 ** (4 - k) for k in range(5)) for i in range(0, len(tr), 5))
    if et in ("f64", "f32", "f16", "bf16"):       # raw bit patterns: zeros, subnormals, normals, inf, NaN
        w = {"f64": 64, "f32": 32, "f16": 16, "bf16": 16}[et]
        eb, p = {"f64": (11, 52), "f32": (8, 23), "f16": (5, 10), "bf16": (8, 7)}[et]
        out = b""
        for _ in range(n):
            k = rng.random()
            if k < 0.1:
                u = rng.choice((0, 1 << (w - 1)))                              # +-0
            elif k < 0.2:
                u = rng.randrange(1, 1 << p)                                   # subnormal
            elif k < 0.25:
                u = ((1 << eb) - 1) << p | rng.choice((0, 1))                  # inf or NaN
            else:
                u = rng.randrange(1, (1 << eb) - 1) << p | rng.randrange(1 << p)
            u |= rng.choice((0, 1)) << (w - 1)
            out += u.to_bytes(w // 8, "little")
        return out
    size = {"i8": 1, "u16": 2}[et]
    return bytes(rng.randrange(256) for _ in range(size * n))


def repr_raw(rng, et, dims):
    body = uv(xf.ETYPE_CODE[et]) + uv(len(dims)) + b"".join(uv(d) for d in dims)
    parts = []
    if et == "i8":
        ab = uv(1) + uv(0) + uv(1) + struct.pack("<d", 0.25)
        ab += kids_sorted([(tnum(r), r) for r in rng.sample([NOTE_OK, U(0x45), GREASE], rng.randint(0, 3))])
        parts.append((T["AFFINE"], rec(T["AFFINE"], 1, ab)))
    pool = [NOTE_OK, NOTE_BAD, U(0x21), U(0x25), U(0x45), rec(T["SEED"], 1, b"\x09"), GREASE, GREASE_MB]
    parts += [(tnum(r), r) for r in rng.sample(pool, rng.randint(0, 3))]
    return rec(T["REPR"], 1, body + kids_sorted(parts))


def ngran(gran, dims, block):
    return xf.granule_count(gran, dims, block)


def mag_bytes(rng, mt, k):
    if mt == 4:
        return bytes(rng.choice((0, 1, 100, 127, 254, 255)) for _ in range(k))
    ch = {1: "d", 2: "f", 3: "e"}[mt]
    return struct.pack(f"<{k}{ch}", *[rng.choice((0.0, 1.0, 2.0 ** -40, 0.5, float("inf"))) for _ in range(k)])


def bound_raw(rng, et, dims, op):
    kind = rng.choice(["exact", "unknown", "abs", "rel", "prob.abs", "prob.rel", "dist.moments"])
    body = uv(xf.KINDS.index(kind)) + uv(0) + uv(rng.randrange(4))
    if kind not in ("exact", "unknown"):
        gran = rng.choice(["tensor", "element", "block"])
        block = [1] * len(dims) if gran == "block" else None
        mt = rng.choice([1, 2, 3, 4])
        norm = 0 if kind == "dist.moments" else rng.randrange(3)
        g = ngran(gran, dims, block)
        body += uv(norm) + uv(xf.GRAN_CODE[gran]) + (uv(len(block)) + b"".join(uv(b) for b in block) if block is not None else b"")
        body += uv(mt) + uv(g) + mag_bytes(rng, mt, g)
        if kind in ("prob.abs", "prob.rel"):
            body += struct.pack("<d", rng.choice((0.0, 1e-9, 1.0))) + uv(rng.randrange(2))
        if kind == "dist.moments":
            body += uv(rng.randrange(2)) + uv(rng.randrange(2)) + mag_bytes(rng, mt, g)
    pool = [EVID_OK, EVID_BAD, NOTE_OK, NOTE_BAD, U(0x29), rec(T["SEED"], 1, b"s"), GREASE]
    parts = [(tnum(r), r) for r in rng.sample(pool, rng.randint(0, 4))]
    return rec(T["BOUND"], 1, body + kids_sorted(parts))


def prov_raw(rng, op, inputs, seed_mode):
    body = uv(rng.randrange(5)) + bytes([rng.randrange(256)] * 16) + xf.enc_str(op)
    parts = []
    if inputs is not None:
        ik = [(tnum(r), r) for r in rng.sample([NOTE_OK, NOTE_BAD, U(0x49), GREASE], rng.randint(0, 3))]
        parts.append((T["INPUTS"], rec(T["INPUTS"], 1, uv(len(inputs)) + b"".join(inputs) + kids_sorted(ik))))
    if seed_mode == "v1":
        parts.append((T["SEED"], rec(T["SEED"], 1, bytes(rng.randrange(256) for _ in range(rng.randint(0, 5))))))
    elif seed_mode == "v2":
        parts.append((T["SEED"], rec(T["SEED"], 2, b"v2seed")))
    pool = [VERIF_OK, VERIF_BAD, EVID_OK, NOTE_OK, NOTE_V2, U(0x2D), U(0x59), GREASE]
    picks = rng.sample(pool, rng.randint(0, 3))
    if VERIF_OK in picks and VERIF_BAD in picks:
        picks.remove(VERIF_BAD)                       # one VERIFIED per PROV (rule 2 counts every occurrence)
    parts += [(tnum(r), r) for r in picks]
    return rec(T["PROV"], 1, body + kids_sorted(parts))


def value_raw(rng, rep, bnd, prv, data, with_digest):
    parts = [(T["REPR"], rep), (T["BOUND"], bnd), (T["PROV"], prv), (T["DATA"], rec(T["DATA"], 1, data))]
    if with_digest:
        d = repr_digest(rep, data)
        dk = [(tnum(r), r) for r in rng.sample([NOTE_OK, NOTE_BAD, U(0x39), GREASE], rng.randint(0, 3))]
        parts.append((T["DIGEST"], rec(T["DIGEST"], 1, uv(1) + d + kids_sorted(dk))))
    pool = [U(0x01), U(0x05), U(0x0D), U(0x21), U(0x29), U(0x35), U(0x39), NOTE_OK, NOTE_BAD, NOTE_V2, EVID_OK,
            rec(T["SEED"], 1, b"value-level seed"), VERIF_OK, U(0x59), U(0x5D), U(0x61), U(0x65), U(0x69), U(0x6D),
            U(0x71), U(0x75), U(0x79), GREASE, GREASE_MB, U(0x7D, 0, b""), U(0x7D, 7, b"v7")]
    parts += [(tnum(r), r) for r in rng.sample(pool, rng.randint(0, 6))]
    return rec(T["VALUE"], 1, kids_sorted(parts))


def repr_digest(rep_raw, data):
    m = xf.decode_stream(H2 + rec(T["VALUE"], 1, rep_raw + rec(T["BOUND"], 1, uv(0) + uv(0) + uv(0)) +
                                  rec(T["PROV"], 1, uv(0) + bytes(16) + xf.enc_str("")) + rec(T["DATA"], 1, data)))[-1]
    return hashlib.sha256(xf.canonical_repr_bytes(m["repr"]) + rec(T["DATA"], 1, data)).digest()


def adversarial_corpus(seed, n=90):
    rng = random.Random(seed)
    shells = []
    for i in range(n):
        et, dims, _ = rng.choice(ETS)
        op = rng.choice(["arith.add", "linalg.solve", ""])
        rep = repr_raw(rng, et, dims)
        data = rnd_data(rng, et, dims)
        if i % 9 == 4 and shells:                     # duplicate content: two members with one digest
            rep, data, et, dims = shells[-1][0], shells[-1][1], shells[-1][2], shells[-1][3]
        shells.append((rep, data, et, dims, op))
    digs = [repr_digest(r, d) for r, d, *_ in shells]
    ext = [hashlib.sha256(b"external %d" % k).digest() for k in range(5)]
    out = []
    for i, (rep, data, et, dims, op) in enumerate(shells):
        mode = rng.random()
        if mode < 0.25:
            inputs = None
        elif mode < 0.35:
            inputs = []                                # explicit empty lineage
        else:
            inputs = [rng.choice(digs + ext + [digs[i]]) for _ in range(rng.randint(1, 4))]   # incl. self, forward, repeats
        seed_mode = rng.choice([None, None, "v1", "v2"])
        bnd = bound_raw(rng, et, dims, op)
        prv = prov_raw(rng, op, inputs, seed_mode)
        out.append(value_raw(rng, rep, bnd, prv, data, rng.random() < 0.4))
    return out


# =========================================================================== R1 ==
POLICIES = [{"force": True}, {"force": True, "max_members": 7}, {"force": True, "max_members": 1}, {}]


def section_R1():
    print("\n== R1. bytes in = bytes out: extension children at every level", flush=True)
    total, bad_harness, bad = 0, 0, []
    for seed in range(12):
        raws_in = adversarial_corpus(seed)
        s = H2 + b"".join(raws_in)
        try:
            vals, raws = rich_of_stream(s)
        except xf.XFError as e:
            say("INFO", "R1 gen", f"seed {seed}: generator made an invalid draft.2 stream ({e.code} {e.detail}); skipped")
            continue
        harness = [xf.enc_value(S.to_xf_value(v), []) for v in vals]
        if harness != raws:
            bad_harness += 1
            say("INFO", "R1 harness", f"seed {seed}: the harness RichValue form does not reproduce the raw records; skipped")
            continue
        total += len(vals)
        for pol in POLICIES:
            try:
                b = C.encode(vals, pol)
                exp = C.expand(b)
                if exp != raws:
                    k = next(i for i, (a, c) in enumerate(zip(exp, raws)) if a != c) if len(exp) == len(raws) else -1
                    bad.append(f"seed {seed} {pol}: expansion differs from the source record (first at value {k})")
                    continue
                d = C.decode(b)
                if not S.same(vals, d)[0]:
                    bad.append(f"seed {seed} {pol}: decode differs: {S.same(vals, d)[1][:120]}")
                if C.encode(d, pol) != b:
                    bad.append(f"seed {seed} {pol}: decode->encode is not the identity")
                xf.decode_stream(H2 + b"".join(exp))
            except Exception as e:  # noqa: BLE001
                bad.append(f"seed {seed} {pol}: {type(e).__name__} {e}"[:200])
    if bad:
        say("FINDING", "R1", f"{len(bad)} failures; first: {bad[0]}")
    else:
        say("PASS", "R1", f"{total} raw draft.2 values (12 seeded corpora, 26 extension shapes at VALUE level, 8 in REPR, "
            f"7 in BOUND, 8 in PROV, 4 in INPUTS, 4 in DIGEST) expand byte for byte to their source records under "
            f"{len(POLICIES)} policies; decode->encode is the identity; expansions pass the draft.2 reference reader")

    # an inline VALUE whose only extension is GROUP-type-like bytes at value level: types 0x58..0x77 are draft.3 types
    # (must-understand ones would make the draft.2 VALUE invalid); only their ignorable twins can occur, and do (above).
    # known draft.3 ignorable SEEDS-type record inside a template: draft.2 reader skips it as unknown, draft.3 as
    # known-not-allowed; the expansion is the same
    v = {"repr": {"etype": "f64", "dims": [], "unknown": [{"t": 0x71, "v": 1, "body": "00"}]},
         "bound": {"kind": "exact", "sense": "forward", "derivation": "claimed"},
         "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "x"}, "data": struct.pack("<d", 1.0)}
    b = C.encode([v, v], {"force": True})
    ok = C.expand(b) == [xf.enc_value(S.to_xf_value(v), [])] * 2
    say("PASS" if ok else "FINDING", "R1 d3-type in template", "a SEEDS-type record (0x71) inside a REPR template is "
        "retained verbatim (known-not-allowed in draft.3, unknown in draft.2: same expansion)")
    # draft.2 inline values that use DEFS references: NOTE and unknown safe-to-ignore children of REPR_REF / PROV_REF
    defs = xf.enc_message({"t": "DEFS", "defs": [{"t": "REPR", "etype": "f64", "dims": []},
                                                 {"t": "PROV", "origin": "engine-output", "producer": "11" * 16, "op": "x"}]}, [])
    val = rec(T["VALUE"], 1, rec(T["REPR_REF"], 1, uv(0) + NOTE_OK + GREASE) + rec(T["BOUND"], 1, uv(0) + uv(0) + uv(0)) +
              rec(T["PROV_REF"], 1, uv(0) + NOTE_OK) + rec(T["DATA"], 1, struct.pack("<d", 1.0)))
    s = H2 + defs + val
    ref = xf.decode_stream(s)[-1]
    e = C.expand(s)[0]
    kept_e = NOTE_OK in e and GREASE in e
    enc = C.encode(C.decode(s), {"force": True})
    kept_g = NOTE_OK in enc and GREASE in enc
    say("PASS" if kept_e and kept_g else "FINDING", "R1 REPR_REF children",
        f"draft.2 VALUE whose REPR_REF carries a NOTE and a GREASE record and whose PROV_REF carries a NOTE (reference "
        f"reader keeps them: repr_ref={ref['repr_ref']}): codec.expand() keeps them = {kept_e}; decode->encode into a "
        f"GROUP keeps them = {kept_g}. expand() rebuilds the record through the harness form, which resolves the "
        "references and drops the reference records' children; a GROUP member has no slot for them")


# =========================================================================== R2 ==
def sc(x, op="arith.add", **prov):
    return {"repr": {"etype": "f64", "dims": []},
            "bound": {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "tensor",
                      "mtype": "f64", "eps": [abs(x) * 2.0 ** -53]},
            "prov": dict({"origin": "engine-output", "producer": "11" * 16, "op": op}, **prov), "data": struct.pack("<d", x)}


def section_R2():
    print("\n== R2. integrity of the compact form: accidental faults vs an intermediary that recomputes the root", flush=True)
    base = [sc(1.0), sc(2.0, notes=["n2"]), sc(3.0)]
    d0, d1 = S.digest(base[0]), S.digest(base[1])
    vals = base + [sc(4.0, inputs=[d0, d1]), sc(5.0, inputs=[d1]), sc(6.0, inputs=[])]
    g = C.canon(mems(vals))[0]
    n, alg, root, kids = split_group(g)

    def kid(t):
        return [i for i, (tt, _) in enumerate(kids) if tt == t]

    faults = {}
    # (a) payload slices of members 0 and 1 swapped (a relay that reorders fixed-size chunks)
    pi = kid(C.PAYLOAD)[0]
    pb = body_of(kids[pi][1])
    ks = list(kids)
    ks[pi] = (C.PAYLOAD, rec(C.PAYLOAD, 1, pb[8:16] + pb[0:8] + pb[16:]))
    faults["payload slices 0<->1 swapped"] = ks
    # (b) member dropped: n-1 and the last payload slice removed (truncation that a buggy framer re-lengths)
    ks = [(t, rec(C.PAYLOAD, 1, pb[:-8])) if t == C.PAYLOAD else (t, k) for t, k in kids]
    faults["last member dropped (n decremented, last payload slice removed)"] = ks
    # (c) LINKS code retargeted: sibling 0 -> sibling 2 (one bit of the uvarint)
    li = kid(C.LINKS)[0]
    lb = bytearray(body_of(kids[li][1]))
    lb[1] ^= 0x04                                   # code 0 (sibling 0) -> 4 (sibling 2)
    ks = list(kids)
    ks[li] = (C.LINKS, rec(C.LINKS, 1, bytes(lb)))
    faults["LINKS: sibling 0 -> sibling 2"] = ks
    # (d) template NOTE text edited (stays valid UTF-8): the expansion changes only in a safe-to-ignore child
    ks = [(t, k.replace(b"n2", b"n3")) for t, k in kids]
    faults["template NOTE edited 'n2' -> 'n3'"] = ks
    # (e) a REPR template replaced by one spliced from another group (f32 scalar with the same data size? no: same type)
    ks = [(t, k.replace(rec(T["REPR"], 1, uv(1) + uv(0)), rec(T["REPR"], 1, uv(1) + uv(0) + NOTE_OK))) for t, k in kids]
    faults["REPR template spliced from a group whose template carries a NOTE"] = ks
    res = {}
    for name, ks in faults.items():
        nn = n - 1 if "dropped" in name else n
        res[name] = (code_of(H3 + join_group(nn, root, ks)), None)
    ok = all(a not in ("accepted",) for a, _ in res.values())
    say("PASS" if ok else "FINDING", "R2 accidental", "accidental member reorder, drop, lineage retarget, template edit and "
        "template splice, root kept: " + "; ".join(f"{k}: {a}" for k, (a, _) in res.items()))
    # the deliberate versions: rebuild the forged group with the recomputed root
    accepted = 0
    for name, ks in faults.items():
        nn = n - 1 if "dropped" in name else n
        trial = join_group(nn, bytes(32), ks)
        try:
            # the intermediary computes the root it needs from the expansion the reader will compute
            mm_ = _expand_members(trial)
            r2 = C.group_root(mm_, [k for t, k in ks if t & 1])
            if code_of(H3 + join_group(nn, r2, ks)) == "accepted":
                accepted += 1
        except xf.XFError:
            pass
    say("LIMIT", "R2 deliberate", f"{accepted} of {len(faults)} of the same edits are accepted once the intermediary recomputes "
        "the unkeyed root (the others fail CANON or the schema, not the root). The root protects only against accidental "
        "faults, or for a reader that holds an authenticated root (DESIGN.md sec 5.3)")
    # a group whose columns do not depend on n (one template per field, POW2 with no exceptions): duplicating or dropping a
    # member is n +/- 1 and one payload slice; only the root sees it
    vals = [sc(1.0), sc(2.5), sc(-3.0)]
    g = C.canon(mems(vals))[0]
    n, _, root, kids = split_group(g)
    modes = [body_of(k)[2] for t, k in kids if t == C.MAGS]
    pb = body_of([k for t, k in kids if t == C.PAYLOAD][0])
    dup = [(t, rec(C.PAYLOAD, 1, pb + pb[-8:]) if t == C.PAYLOAD else k) for t, k in kids]
    drp = [(t, rec(C.PAYLOAD, 1, pb[:-8]) if t == C.PAYLOAD else k) for t, k in kids]
    acc = {"duplicate member 2": code_of(H3 + join_group(n + 1, root, dup)),
           "drop member 2": code_of(H3 + join_group(n - 1, root, drp))}
    forged = {}
    for name, (nn, ks) in {"duplicate member 2": (n + 1, dup), "drop member 2": (n - 1, drp)}.items():
        mm_ = _expand_members(join_group(nn, bytes(32), ks))
        forged[name] = code_of(H3 + join_group(nn, C.group_root(mm_, []), ks))
    say("PASS" if all(v == "E_DIGEST" for v in acc.values()) else "FINDING", "R2 dup/drop accidental",
        f"MAGS mode(s) {modes} (4 = POW2, no exceptions: independent of n); {acc}: only the root catches it")
    say("LIMIT", "R2 dup/drop deliberate", f"the same edits with the root recomputed: {forged}")
    # fuzz: random byte mutations of GROUP bodies (rich adversarial templates and workloads), re-rooted. Every group the
    # reader then accepts must still expand to valid draft.2 VALUEs (SPEC sec 4.3): no accepted group carries a value
    # that a draft.2 reader would refuse.
    rng = random.Random(7)
    srcs = {f"R1 corpus {k}": rich_of_stream(H2 + b"".join(adversarial_corpus(k, 40)))[0] for k in (0, 1, 2)}
    srcs.update({"W2(60)": W.W2(60), "W9(60)": W.W9(60), "W4(60)": W.W4(60)})
    acc = bad = crash = 0
    for name, vals in srcs.items():
        rs = records(C.encode(vals, {"force": True, "max_members": 20}))
        gi = [i for i, (t, _) in enumerate(rs) if t == C.GROUP]
        for _ in range(600):
            t, r = rs[rng.choice(gi)]
            bd = bytearray(body_of(r))
            op, p = rng.randrange(4), rng.randrange(len(bd))
            if op == 0:
                bd[p] ^= 1 << rng.randrange(8)
            elif op == 1:
                bd[p] = (bd[p] + 1 + rng.randrange(255)) % 256
            elif op == 2:
                del bd[p]
            else:
                bd.insert(p, rng.randrange(256))
            g = rec(t, 1, bytes(bd))
            try:
                nn, _, _, kids = split_group(g)
                mm_ = _expand_members(g)
            except Exception:  # noqa: BLE001  the mutation broke the framing: not a candidate for re-rooting
                continue
            forged_g = H3 + join_group(nn, C.group_root(mm_, [k for tt, k in kids if tt & 1]), kids)
            try:
                exp = C.expand(forged_g)
            except xf.XFError:
                continue
            except Exception:  # noqa: BLE001
                crash += 1
                continue
            acc += 1
            try:
                xf.decode_stream(H2 + b"".join(exp))
            except xf.XFError:
                bad += 1
    say("PASS" if bad == crash == 0 else "FINDING", "R2 fuzz re-rooted", f"3,600 random mutations of GROUP bodies, re-rooted "
        f"as an intermediary would: {acc} accepted, {bad} of them expand to a VALUE the draft.2 reader refuses, {crash} "
        "non-XFError crashes. Every accepted group, forged or not, still means valid draft.2 values")


def _expand_members(group_rec):
    """Members of a GROUP whose root field is wrong: run the reader up to the root check (what an intermediary does)."""
    orig = C.group_root
    box = {}

    def spy(mems_, ign):
        box["m"] = mems_
        return orig(mems_, ign)
    C.group_root = spy
    try:
        try:
            C.decode(H3 + group_rec)
        except xf.XFError:
            pass
    finally:
        C.group_root = orig
    if "m" not in box:
        raise xf.XFError("E_SCHEMA", "not reached", 0)
    return box["m"]


# =========================================================================== R3 ==
def section_R3():
    print("\n== R3. authentication interaction claims (DESIGN.md sec 5.4)", flush=True)
    vals = [sc(1.0 + i) for i in range(4)]
    ms = mems(vals)
    g = C.canon(ms)[0]
    n, alg, root, kids = split_group(g)
    # a GREASE child (SPEC sec 2: a sender SHOULD occasionally include one) in the GROUP
    ks = sorted(kids + [(0x7D, GREASE)], key=lambda x: x[0])
    gg = join_group(n, C.group_root(ms, [k for t, k in ks if t & 1]), ks)
    s = H3 + gg
    t0 = toy_mac(s)
    relay = C.encode(C.decode(s), {"force": True})          # decode, then canonical re-encode, same members, same group
    same_members = S.same(C.decode(relay), vals)[0]
    ok = toy_mac(relay) == t0
    say("PASS" if ok else "FINDING", "R3 auth-survives-reencode",
        f"DESIGN 5.4(b) says a MAC/signature over (alg, root) survives 'relays that decode and re-encode the same members in "
        f"the same group'. With one GREASE child in the GROUP: same members after the relay = {same_members}, MAC still "
        f"verifies = {ok}. The decode/encode API cannot carry retained GROUP children, so the root changes "
        f"({C.groups(s)[0]['root'][:16]}.. -> {C.groups(relay)[0]['root'][:16]}..)")
    # stripping a safe-to-ignore GROUP child (root kept) is E_DIGEST: a safe-to-ignore record's removal refuses the group
    strip = H3 + join_group(n, C.group_root(ms, [k for t, k in ks if t & 1]), kids)
    v2 = xf.enc_value(dict(S.to_xf_value(vals[0]), digest={"hex": "auto"}, unknown=[{"t": 0x7D, "v": 1, "body": "00"}]), [])
    v2_stripped = xf.enc_value(dict(S.to_xf_value(vals[0]), digest={"hex": "auto"}), [])
    d2_ok = len(xf.decode_stream(H2 + v2_stripped)) == 2 and len(xf.decode_stream(H2 + v2)) == 2
    say("INFO", "R3 ignorable-covered", f"GREASE stripped from the GROUP, root kept: {code_of(strip)} (all {n} members refused). "
        f"draft.2: GREASE stripped from a VALUE that carries a DIGEST: accepted = {d2_ok} (SPEC 6.6 removes safe-to-ignore "
        "records from the digest input). The root makes safe-to-ignore bytes integrity-relevant: stricter against accidents, "
        "but every relay must now forward GROUP-level safe-to-ignore children byte for byte or re-root")
    # inclusion proof: the audit path reaches the MTH; the signed object is the root = H(DOMAIN, n, MTH, H_I)
    vals = W.W4(37)
    ms = mems(vals)
    g = C.canon(ms)[0]
    _, _, root, kids = split_group(g)
    leaves = [C.sha(b"\x00", m.value_record(with_seed=False)) for m in ms]
    mth = C.mth(leaves)
    h_i = C.sha(b"".join(k for t, k in kids if t & 1))
    reach = C.sha(C.DOMAIN, uv(37), mth, h_i) == root
    say("INFO", "R3 inclusion proof", f"root == H(DOMAIN, n, MTH, H_I): {reach}. An extracted value is checked against a "
        "signed root with ceil(log2 n) sibling hashes PLUS n and H_I (one more hash); DESIGN 5.4(b) counts only the "
        "ceil(log2 n) (adversarial_test.py verifies against the MTH, not the root)")
    # SEEDS contributions are outside the leaves: a reader that expands SEEDS differently sees the same root
    vals = [sc(1.0 + i, seed=f"{i:04x}") for i in range(4)]
    s = C.encode(vals, {"force": True})
    good = C.decode(s)
    orig_parse = C.parse_group                  # a divergent reader: SEEDS form 1 read byte-reversed (an implementation slip)

    def divergent(buf, bs, be, start):
        mems_, info = orig_parse(buf, bs, be, start)
        for j, m in enumerate(mems_):
            if m.seed is not None:
                m.seed = m.seed[::-1]
        return mems_, info
    C.parse_group = divergent
    try:
        bad = C.decode(s)
        code = "accepted"
    except xf.XFError as e:
        bad, code = None, e.code
    finally:
        C.parse_group = orig_parse
    diff = bad is not None and [v["prov"].get("seed") for v in bad] != [v["prov"].get("seed") for v in good]
    say("FINDING" if diff else "PASS", "R3 seeds-outside-root",
        f"DESIGN sec 8 says any divergence in what two readers expand 'changes the root, so it is E_DIGEST ... never a "
        f"silently different value'. A reader that reads SEEDS form 1 byte-reversed (after the root check, which covers "
        f"SEEDS only by its bytes): {code}, seeds {[v['prov'].get('seed') for v in good]} -> "
        f"{[v['prov'].get('seed') for v in bad] if bad else None}. X_j differs silently; the claim holds only for K_j")
    # structural: the root is the same whatever seeds the members are given (K_j omits SEEDS contributions)
    ms = mems(vals)
    ms2 = mems([sc(1.0 + i, seed="ffff") for i in range(4)])
    say("INFO", "R3 seeds-root", f"group_root(members with seeds 0000..0003) == group_root(same members with seeds ffff): "
        f"{C.group_root(ms, []) == C.group_root(ms2, [])} (only the SEEDS record's bytes, through H_I, are covered)")


# =========================================================================== R4 ==
def section_R4():
    print("\n== R4. extensibility: future extensions and older readers", flush=True)
    vals = [dict(sc(1.0), notes=["x"]), sc(2.0)]
    ms = mems(vals)
    g = C.canon(ms)[0]
    n, alg, root, kids = split_group(g)

    def with_kid_replaced(t, new_raw, extra=()):
        ks = [(tt, new_raw if tt == t else k) for tt, k in kids] + list(extra)
        ks.sort(key=lambda x: x[0])
        return H3 + join_group(n, root, ks)
    # (a) future must-understand content inside templates / columns: older reader refuses, never misreads
    bt_raw = [k for t, k in kids if t == T["BOUND"]][0]
    b_body = body_of(bt_raw)
    cases = {
        "bound kind 7 (future kind) in a BOUND template": with_kid_replaced(T["BOUND"], rec(T["BOUND"], 1, uv(7) + b_body[1:])),
        "etype 14 (future etype) in a REPR template": with_kid_replaced(T["REPR"], rec(T["REPR"], 1, uv(14) + uv(0))),
        "unknown must-understand child 0x100 in a PROV template": with_kid_replaced(
            T["PROV"], rec(T["PROV"], 1, body_of([k for t, k in kids if t == T["PROV"]][0]) + rec(0x100, 1, b"ctx"))),
        "MAGS mode 5 (future mode)": with_kid_replaced(C.MAGS, rec(C.MAGS, 1, uv(0) + uv(0) + uv(5) + b"\x00")),
        "future must-understand GROUP column 0x100": with_kid_replaced(-1, b"", [(0x100, rec(0x100, 1, b"col"))]),
        "GROUP version 2": H3 + rec(C.GROUP, 2, body_of(g)),
        "MAGS version 2": with_kid_replaced(C.MAGS, rec(C.MAGS, 2, body_of([k for t, k in kids if t == C.MAGS][0]))),
    }
    got = {k: code_of(v) for k, v in cases.items()}
    ok = all(c in ("E_DOMAIN", "E_UNKNOWN_CRITICAL", "E_VERSION") for c in got.values())
    say("PASS" if ok else "FINDING", "R4 future-critical", "older reader refuses (never misreads): " +
        "; ".join(f"{k}: {c}" for k, c in got.items()))
    # (b) future safe-to-ignore content inside templates: retained verbatim, same root for every reader
    prov_t = [k for t, k in kids if t == T["PROV"]][0]
    prov_new = rec(T["PROV"], 1, body_of(prov_t) + rec(0x101, 1, b"future prov hint"))
    v3 = [dict(v, prov=dict(v["prov"], unknown=[{"t": 0x101, "v": 1, "body": b"future prov hint".hex()}])) for v in vals]
    b = C.encode(v3, {"force": True})
    ok = C.expand(b) == [xf.enc_value(S.to_xf_value(v), []) for v in v3] and prov_new in b
    say("PASS" if ok else "FINDING", "R4 future-ignorable-in-template", "an unknown safe-to-ignore PROV child (0x101) is "
        "inside the template and expands byte for byte")
    # (c) the canonical mode choice is relative to the reader's set of modes. The codec's own profile switch models an
    #     older writer (POW2 not yet defined, or e8 only: open issue S-O3) and a newer reader.
    w1 = W.W1(200)
    saved = C.POW2
    res = {}
    try:
        for wr, rd in (("off", "all"), ("e8", "all"), ("all", "off"), ("off", "off")):
            C.POW2 = wr
            s = C.encode(w1)
            C.POW2 = rd
            res[(wr, rd)] = code_of(s)
    finally:
        C.POW2 = saved
    bad = res[("off", "all")] != "accepted" or res[("e8", "all")] != "accepted"
    say("FINDING" if bad else "PASS", "R4 mode-set coupling",
        "a group written by a writer without a later MAGS mode, read by a reader that has it: "
        f"writer POW2=off -> reader all: {res[('off', 'all')]}; writer e8 -> reader all: {res[('e8', 'all')]}; "
        f"writer all -> reader off: {res[('all', 'off')]}; same profile: {res[('off', 'off')]}. CANON picks 'the admissible "
        "mode with the shortest body', so adding a mode as a new code (DESIGN sec 9) makes every archived group that "
        "could have used it E_NONCANONICAL to the newer reader: archival readability (SPEC sec 9) breaks unless the mode "
        "set is frozen per GROUP version")
    # (d) the same coupling for the safe-to-ignore SEEDS: a later form makes earlier canonical SEEDS non-canonical, and
    #     rule 8 then skips them SILENTLY. Model a draft.4 reader that adds form 3 'explicit, one shared length'.
    vals = [sc(1.0 + i, seed=s_) for i, s_ in enumerate(["aa01", "bb02", "cc03"])]
    s = C.encode(vals, {"force": True})
    orig = C.seeds_body

    def seeds_body_v4(seeds):
        if seeds and all(x is not None for x in seeds) and len({len(x) for x in seeds}) == 1 and len(set(seeds)) > 1:
            body0 = orig(seeds)
            if body0[:1] == uv(0):                     # a later, shorter form for equal-length distinct seeds
                return uv(3) + uv(len(seeds[0])) + b"".join(seeds)
        return orig(seeds)
    C.seeds_body = seeds_body_v4
    try:
        d = C.decode(s)
        code = "accepted"
    except xf.XFError as e:
        d, code = None, e.code
    finally:
        C.seeds_body = orig
    lost = d is not None and all("seed" not in v["prov"] for v in d)
    say("FINDING" if lost else "PASS", "R4 seeds-form coupling",
        f"draft.3 group with 3 distinct 2-byte seeds (form 0), read by a modelled newer reader with one more SEEDS form: "
        f"{code}, seeds after decode: {[v['prov'].get('seed') for v in d] if d else None}. Rule 8 skips the 'non-canonical' "
        "SEEDS with no error: an older writer's seeds vanish silently for a newer reader")
    # (e) a future per-member safe-to-ignore GROUP column (0x101: not copy-safe, e.g. per-member attestations):
    #     a relay that changes ONE member must drop it for EVERY member; the inline equivalent loses only that member's.
    vals = [sc(1.0 + i) for i in range(4)]
    ms = mems(vals)
    _, _, _, kids4 = split_group(C.canon(ms)[0])
    col = rec(0x101, 1, b"".join(uv(i) for i in range(4)))   # one entry per member (opaque to this reader)
    ks = sorted(kids4 + [(0x101, col)], key=lambda x: x[0])
    s = H3 + join_group(4, C.group_root(ms, [k for t, k in ks if t & 1]), ks)
    d = C.decode(s)
    d[0] = dict(d[0], bound=dict(d[0]["bound"], derivation="measured"))     # the relay re-bounds member 0 only
    relayed = C.encode(d, {"force": True})
    kept = col in relayed
    inline = [xf.enc_value(dict(S.to_xf_value(v), unknown=[{"t": 0x101, "v": 1, "body": uv(i).hex()}]), []) for i, v in enumerate(vals)]
    say("LIMIT" if not kept else "INFO", "R4 group-column durability",
        f"a future not-copy-safe per-member GROUP column survives a one-member change: {kept} (0 of 4 members keep their "
        f"entry; inline, Rule 5.3 drops only member 0's child and keeps {len(inline) - 1} of 4). Likewise any re-grouping "
        "or extraction (F1) drops copy-safe GROUP columns. D-formal-28 refinement 1 holds for pass-through only; "
        "DESIGN sec 9 states the rule but not this cost, and sec 11 does not list it")
    # (f) a future must-understand value-level child (new VALUE child type X): VEXT allows 'DIGEST, NOTE*, any
    #     safe-to-ignore'; an older reader refuses an unknown critical record inside VEXT (correct)
    xt = [k for t, k in kids if t == C.VEXT][0]
    vx = rec(C.VEXT, 1, body_of(xt) + rec(0x100, 1, b"units"))
    say("PASS" if code_of(with_kid_replaced(C.VEXT, vx)) == "E_UNKNOWN_CRITICAL" else "FINDING", "R4 future-critical-in-VEXT",
        f"unknown must-understand record in VEXT: {code_of(with_kid_replaced(C.VEXT, vx))}")


# =========================================================================== R5 ==
def section_R5():
    print("\n== R5. D-formal-28 refinement 2: what an unknown critical element refuses", flush=True)
    a = C.encode(W.W1(50), {"force": True})
    gb = C.encode([sc(1.0 + i) for i in range(49)] + [dict(sc(99.0), repr={"etype": "f64", "dims": [], "notes": ["r"]})],
                  {"force": True})
    c = C.encode(W.W4(50), {"force": True})
    tail = C.encode(W.W1(1))[len(H2):]
    n, _, root, kids = split_group(gb[len(H3):])
    # member 49's REPR template gets an unknown must-understand child (a future critical REPR field)
    reprs = [i for i, (t, _) in enumerate(kids) if t == T["REPR"]]
    ks = list(kids)
    i = reprs[-1] if len(reprs) > 1 else reprs[0]
    ks[i] = (T["REPR"], rec(T["REPR"], 1, body_of(kids[i][1]) + rec(0x100, 1, b"\x01")))
    bad = join_group(n, root, ks)
    s = a + bad + c[len(H3):] + tail
    code = code_of(s)
    users = "1 of 50" if len(reprs) > 1 else "50 of 50"
    # a salvaging reader that refuses per GROUP (what DESIGN sec 6/8 describe): values refused that do not depend on it
    per_group = []
    for t, r in records(s[len(H3):]):
        per_group.append((t, code_of(H3 + r)))
    refused = sum(50 for t, c in per_group if t == C.GROUP and c != "accepted")
    say("INFO", "R5 per-group", f"decoding each record alone: {per_group}; {refused} values refused, of which 1 depends on "
        "the unknown element (D-formal-28 refinement 2 asks that only dependants stop; DESIGN sec 8 states this over-refusal)")
    say("FINDING" if code != "accepted" else "PASS", "R5 refusal scope",
        f"stream = GROUP A (50) + GROUP B (50; an unknown critical child in a template used by {users} members) + GROUP C "
        f"(50) + 1 inline VALUE: {code}; codec.decode delivers 0 of 151 values. DESIGN sec 8 says 'values elsewhere are "
        "unaffected' and sec 6 'a reader that salvages keeps the others', but no normative text says how a reader "
        "continues after a refused GROUP (which errors are group-local, what is reported, what is committed), and the "
        "reference reader stops the stream")


# =========================================================================== R6 ==
def section_R6():
    print("\n== R6. accidental header damage: silent loss", flush=True)
    vals = W.W1(10000)
    s = C.encode(vals)
    gs = C.groups(s)
    hdr = len(H3)
    t = bytearray(s)
    t[hdr] ^= 1                                     # GROUP 0x58 -> 0x59 (its safe-to-ignore twin)
    try:
        got = len(C.decode(bytes(t)))
    except xf.XFError as e:
        got = e.code
    ib = B.Inline.encode(vals)
    nbits_g, nbits_i = 8 * len(s), 8 * len(ib)
    # per uniformly random single-bit flip: probability it hits a type bit 0 x values silently lost
    e_g = (len(gs) / nbits_g) * sum(g["n"] for g in gs) / max(1, len(gs))
    e_i = (len(vals) / nbits_i) * 1
    say("LIMIT", "R6 header flip", f"W1 (10,000 values, {len(gs)} GROUP of {len(s)} B): one bit flip of the GROUP type byte "
        f"decodes to {got} values with no error. Expected values silently lost per uniformly random single-bit flip: "
        f"{e_g:.2e} for synthesis vs {e_i:.2e} for draft.2 inline ({e_g / e_i:.1f}x), and all-or-nothing. DESIGN sec 5.3 "
        "says a draft.2 VALUE 'has the same exposure'; per record yes, per value it is n times larger")


# =========================================================================== R7 ==
def section_R7():
    print("\n== R7. Rule 5.1: every new record that can change a value is must-understand", flush=True)
    rows = {C.NEW[t]: ("safe-to-ignore" if xf.is_ignorable(t) else "must-understand") +
            (", copy-safe" if xf.is_ignorable(t) and xf.is_copy_safe(t) else "") for t in sorted(C.NEW)}
    ok = all(v.startswith("must") for k, v in rows.items() if k != "SEEDS") and rows["SEEDS"] == "safe-to-ignore"
    # SEEDS dropped: the must-understand part of every member is unchanged (conservative ignore)
    vals = [sc(1.0 + i, seed=f"{i:04x}") for i in range(3)]
    g = C.encode(vals, {"force": True})
    n, _, _, kids = split_group(g[len(H3):])
    ms = mems([dict(v, prov={k: x for k, x in v["prov"].items() if k != "seed"}) for v in vals])
    ks = [(t, k) for t, k in kids if t != C.SEEDS]
    nos = H3 + join_group(n, C.group_root(ms, []), ks)
    cons = [dict(v, prov={k: x for k, x in v["prov"].items() if k != "seed"}) for v in vals] == C.decode(nos)
    say("PASS" if ok and cons else "FINDING", "R7 Rule 5.1", f"flags: {rows}; without SEEDS every member keeps its "
        f"must-understand content and only loses its seed: {cons}")


# =========================================================================== R8 ==
def section_R8():
    print("\n== R8. the DIGEST field end to end: what the encoder does with a value whose DIGEST does not match", flush=True)
    a, b = sc(1.0), sc(2.0)
    stale = dict(a, digest={"hex": S.digest(b)})   # DATA of 1.0, DIGEST computed for 2.0: an accidental integrity failure
    ref = code_of_ref(stale)
    out = {}
    for name, vals, pol in (("alone, default policy", [stale], {}), ("alone, force", [stale], {"force": True}),
                            ("with 50 others, default", [stale] + [sc(3.0 + i) for i in range(50)], {}),
                            ("with 50 others, max_members=1", [stale] + [sc(3.0 + i) for i in range(50)], {"max_members": 1})):
        enc = C.encode(vals, pol)
        c = code_of(enc)
        if c == "accepted":
            got = C.decode(enc)[0]["digest"]["hex"]
            c = "accepted, DIGEST " + ("= the stale input" if got == stale["digest"]["hex"] else "recomputed from DATA (mismatch hidden)")
        out[name] = c
    laundered = any("hidden" in v for v in out.values())
    say("FINDING" if laundered else "PASS", "R8 digest laundering",
        f"input value with a DIGEST that does not match its DATA (draft.2 reference reader: {ref}). codec.encode: {out}. "
        "VEXT carries a zero DIGEST shell and the reader recomputes it, so a grouped value can never show a mismatch: the "
        "encoder turns an integrity failure into a valid value, and whether it does depends on the partition (F1)")


def code_of_ref(v):
    try:
        xf.decode_stream(H2 + xf.enc_value(S.to_xf_value(v), []))
        return "accepted"
    except xf.XFError as e:
        return e.code


def main():
    for f in (section_R1, section_R2, section_R3, section_R4, section_R5, section_R6, section_R7, section_R8):
        f()
    print(f"\nreview1: {COUNT}")
    return 1 if COUNT["FINDING"] else 0


if __name__ == "__main__":
    sys.exit(main())
