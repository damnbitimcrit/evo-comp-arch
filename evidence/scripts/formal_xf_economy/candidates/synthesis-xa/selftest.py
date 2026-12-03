"""Designer's self-test of the 'synthesis-xa' candidate (redesign A, expansion-canonical; DESIGN.md is normative).

    cd /home/user/sq0 && python3 evidence/scripts/formal_xf_economy/candidates/synthesis-xa/selftest.py [--quick]

Sections
  1  round trips: lossless, decode->encode identity under the deterministic policy, expansion byte-identical to
     draft.2 inline; RANDOM VALID POLICIES (every free choice drawn at random): lossless, same expansion, same roots
  2  the reference encoder policy (not normative): its MAGS choice is the shortest among the writer's modes, re-derived
     independently
  3  POW2 arithmetic (integer-only) against an independent reference; the encoder's candidate function vs brute force
  4  archival readability: every draft.2 conformance vector gets the same verdict and code as the reference reader
  5  single-fault table: one fault per case, the code DESIGN.md sec 3 gives; the alternatives synthesis called
     E_NONCANONICAL are now accepted with the same expansion and root, except the retained structural rules
  6  the group digest: single-byte changes of a GROUP (accepted-different must be 0; accepted-same is the measured
     malleability); context-free groups; reserved twins
  7  children of a GROUP: SEEDS failures, strict classification of known types, unknown safe-to-ignore children
     retained outside the root; the expansion limit
  8  no mode-set versions: every writer profile is read by every reader with the same values and roots; mode ids are
     scoped (an unknown mode refuses its dependants only); GROUP v2 is refused, never misread
  9  SEEDS: counter carries at w = 8, 9, 32; every valid form accepted; the SEED-type conflict; divergent readers
 10  the normative RU in 64-bit integers (no shift >= 64); the encoder's POW2 probe; POW2 reader cost when unused
 11  the salvaging reader (per-member and per-record refusal); the encoder's DIGEST check; reference annotations;
     template cache
 12  conformance vectors (vectors.json, written by vectors.py): every vector gets its stated verdict and expansion
Exit status 1 on any failure.
"""
import hashlib
import math
import os
import random
import struct
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import codec as C  # noqa: E402
import baselines as B  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402

xf, uv, rec, T = C.xf, C.enc_uv, C.enc_record, C.T
QUICK = "--quick" in sys.argv
FAIL, NOK = [], [0]
H3 = C._hello(C.LABEL3)
H2 = C._hello("draft.2")


def check(cond, what):
    if cond:
        NOK[0] += 1
    else:
        FAIL.append(what)
        print("   FAIL", what, flush=True)


def code_of(b):
    try:
        C.decode(b)
        return "accepted"
    except xf.XFError as e:
        return e.code


def inline_records(vals):
    return [xf.enc_value(S.to_xf_value(v), []) for v in vals]


def split_group(r):
    _, _, bs, be, _ = xf.read_header(r, 0, len(r))
    n, p = xf.dec_uv(r, bs, be)
    alg, p = xf.dec_uv(r, p, be)
    root, p = r[p:p + 32], p + 32
    kids = []
    while p < be:
        t, v, cbs, cbe, st = xf.read_header(r, p, be)
        kids.append((t, r[st:cbe]))
        p = cbe
    return n, alg, root, kids


def join_group(n, alg, root, kids):
    return rec(C.GROUP, 1, uv(n) + uv(alg) + root + b"".join(k for _, k in kids))


def body_of(r):
    _, _, bs, be, _ = xf.read_header(r, 0, len(r))
    return r[bs:be]


def mems(vals):
    return [C.member_of(v)[0] for v in vals]


def group(vals):
    return C.canon(mems(vals))[0]


def reroot(vals_or_mems, kids, n=None):
    """A GROUP with these children and the root of these members (so only the intended fault remains)."""
    ms = vals_or_mems if vals_or_mems and isinstance(vals_or_mems[0], C.Mem) else mems(vals_or_mems)
    root = C.group_root(ms, [k for t, k in kids if t & 1])
    return join_group(n if n is not None else len(ms), 1, root, kids)


def records_type(r):
    return xf.dec_uv(r, 0, len(r))[0]


def sc(x, eps=None, mt="f64", op="arith.add", prod=W.ENGINES[0], **prov):
    eps = [abs(x) * 2.0 ** -53] if eps is None else eps
    return {"repr": {"etype": "f64", "dims": []}, "bound": W.bound("abs", "tensor", mt, eps),
            "prov": {"origin": "engine-output", "producer": prod, "op": op, **prov}, "data": struct.pack("<d", x)}


# =========================================================================== 1 ==
def sec1():
    print("== 1. round trips: lossless, decode->encode identity, expansion = draft.2 inline records")
    wl = {"W1": W.W1(2000 if QUICK else 10000), "W2": W.W2(2000), "W3": W.W3(3000), "W4": W.W4(3000), "W5": W.W5(20, 1000),
          "W6": W.W6(20), "W7": W.W7(20, 300), "W8": W.W8(), "W9": W.W9(600 if QUICK else 3000), "W10": W.W10(), "empty": []}
    pols = [{}, {"force": True, "max_members": 7}, {"max_payload": 100}, {"force": True, "max_members": 1}]
    for name, vals in wl.items():
        for pol in (pols if len(vals) <= 3000 or not QUICK else pols[:1]):
            b = C.encode(vals, pol)
            dec = C.decode(b)
            ok, why = S.same(vals, dec)
            check(ok, f"{name} {pol}: lossless ({why})")
            check(C.encode(dec, pol) == b, f"{name} {pol}: decode->encode identity")
            check(C.expand(b) == inline_records(vals), f"{name} {pol}: expansion byte-identical to the draft.2 inline records")
            if not C.groups(b):
                check(b[:len(H2)] == H2 and S.same(vals, B.Inline.decode(b))[0], f"{name} {pol}: no GROUP -> a draft.2 stream")
        print(f"   {name:6s} {len(vals):6d} values x {len(pols)} policies", flush=True)
    print("   random valid policies (modes, parameters, SEEDS forms, sibling or DTAB references, DTAB order, unused DTAB "
          "entries drawn at random)")
    nb = 0
    for name, vals in wl.items():
        if not vals:
            continue
        vs = vals[:1500] if QUICK else vals[:4000]
        b0 = C.encode(vs, {"force": True, "max_members": 300})
        e0, r0 = C.expand(b0), [g["root"] for g in C.groups(b0)]
        for seed in range(2 if QUICK else 4):
            b = C.encode(vs, {"force": True, "max_members": 300, "random": 1000 * seed + len(name)})
            nb += b != b0
            check(S.same(vs, C.decode(b))[0], f"{name} random policy {seed}: lossless")
            check(C.expand(b) == e0, f"{name} random policy {seed}: the same expansion as the deterministic policy")
            check([g["root"] for g in C.groups(b)] == r0, f"{name} random policy {seed}: the same group roots")
    print(f"   {nb} random encodings differ in bytes from the deterministic one; all have its expansion and roots")


# =========================================================================== 2 ==
def ref_sizes(col, mt, Ms):
    """Independent re-derivation of DESIGN.md sec 4.2: {mode: body size} for the admissible modes."""
    ms, G = C.MSIZE[mt], len(col)

    def exc_size(pos):
        s, prev = len(uv(len(pos))), -1
        for p in pos:
            s += len(uv(p - prev - 1)) + ms
            prev = p
        return s
    out = {0: G * ms}
    freq = {}
    for u in col:
        freq[u] = freq.get(u, 0) + 1
    base = sorted(freq, key=lambda u: (-freq[u], u))[0]
    out[1] = ms + exc_size([i for i, u in enumerate(col) if u != base])
    if 2 <= len(freq) <= C.MAX_DICT:
        out[2] = len(uv(len(freq))) + len(freq) * ms + (G * (len(freq) - 1).bit_length() + 7) // 8
    if mt == 4 and 1 <= (max(col) - min(col)).bit_length() <= 8:
        w = (max(col) - min(col)).bit_length()
        out[3] = 1 + len(uv(w)) + (G * w + 7) // 8
    if Ms is not None:
        cand, elig = {}, 0                  # c* from the first 16 eligible granules (finite non-zero M and magnitude)
        for M, u in zip(Ms, col):
            if elig >= 16:
                break
            if M is None or M[0] == 0 or u == 0 or u == C.mag_inf(mt):
                continue
            elig += 1
            c = C.candidate(M, u, mt)
            if c is not None:
                cand[c] = cand.get(c, 0) + 1
        if cand:
            cstar = sorted(cand, key=lambda c: (-cand[c], c))[0]
            pos = [i for i, (M, u) in enumerate(zip(Ms, col)) if C.ru_scaled(M, cstar, mt) != u]
            out[4] = len(uv(C.zz(cstar))) + exc_size(pos)
    return out


def sec2():
    print("== 2. the reference encoder policy (NOT normative) writes the shortest MAGS body among the writer's modes")
    rng = random.Random(2)
    pools = [W.W1(500), W.W4(800), W.W5(5, 300), W.W6(5), W.W9(300), W.W10()[:800]]
    extra = []
    for i in range(300):   # columns built to make modes compete: few distinct values, near-rules, ties
        xs = [rng.uniform(-4, 4) for _ in range(rng.randint(1, 9))]
        mt = rng.choice(["e8", "f64", "f32", "f16"])
        k = rng.choice([-53, -24, -11, -3, 0, 5])
        eps = []
        for x in xs:
            r = rng.random()
            e = W.mag(abs(x) * 2.0 ** k, mt) if r < 0.6 else rng.choice([0.0, "inf", W.mag(2.0 ** -10, mt), W.mag(rng.random(), mt)])
            eps.append(e)
        extra.append({"repr": {"etype": rng.choice(["f64", "f32"]), "dims": [len(xs)]},
                      "bound": W.bound("abs", "element", mt, eps), "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "o"},
                      "data": b""})
        et = extra[-1]["repr"]["etype"]
        extra[-1]["data"] = struct.pack(f"<{len(xs)}{'d' if et == 'f64' else 'f'}", *xs)
        if et == "f32":
            xs32 = struct.unpack(f"<{len(xs)}f", extra[-1]["data"])
            extra[-1]["bound"]["eps"] = [W.mag(abs(x) * 2.0 ** k, mt) if isinstance(e, float) and e and rng.random() < 0.6 else e
                                         for x, e in zip(xs32, eps)]
    pools.append(extra)
    nmags = 0
    for vals in pools:
        b = C.encode(vals, {"force": True, "max_members": 64})
        for kind, x, _ in C.walk(b):
            pass
        pos = len(H3) if b.startswith(H3) else len(H2)
        while pos < len(b):
            t, v, bs, be, st = xf.read_header(b, pos, len(b))
            pos = be
            if t != C.GROUP:
                continue
            ms_, _ = C.parse_group(memoryview(b), bs, be, st)
            n, alg, root, kids = split_group(b[st:be])
            blist = [C.parse_template(tt, k) for tt, k in kids if tt == T["BOUND"]]
            sels = {}
            for tt, k in kids:
                if tt == C.SEL:
                    f, p = xf.dec_uv(k, len(k) - len(body_of(k)), len(k))
                    _, p = xf.dec_uv(k, p, len(k))                 # the SEL mode (0)
                    L = [len([1 for t2, _ in kids if t2 == T["REPR"]]), len(blist), len([1 for t2, _ in kids if t2 == T["PROV"]]),
                         1 + len([1 for t2, _ in kids if t2 == C.VEXT])][f]
                    sels[f] = C.unpack_bits(k[p:], n, (L - 1).bit_length(), 0)
            bsel = sels.get(1, [0] * n)
            for tt, k in kids:
                if tt != C.MAGS:
                    continue
                bd = body_of(k)
                ti, p = xf.dec_uv(bd, 0, len(bd))
                a, p = xf.dec_uv(bd, p, len(bd))
                mode, p = xf.dec_uv(bd, p, len(bd))
                bt = blist[ti]
                users = [ms_[j] for j in range(n) if bsel[j] == ti]
                colb = b"".join(m.mags[a] for m in users)
                G = len(colb) // C.MSIZE[bt.mt]
                col = list(struct.unpack(f"<{G}{C.MUFMT[bt.mt]}", colb))
                Ms = None
                if C.POW2M in C.writer_mags_modes({}, bt.mt) and C.pow2_valid(bt, [m.rt for m in users]):
                    Ms = []
                    for m in users:
                        Ms.extend(C.granule_maxima(m.rt, bt, m.data))
                sizes = ref_sizes(col, bt.mt, Ms)
                want = min(sizes, key=lambda md: (sizes[md], md))
                check(mode == want and len(bd) - p == sizes[mode],
                      f"MAGS tmpl {ti} arr {a}: policy mode {mode} body {len(bd) - p} B, independent minimum mode {want} ({sizes})")
                nmags += 1
    print(f"   {nmags} MAGS records checked")


# =========================================================================== 3 ==
def ref_value(u, fmt):
    w, bias, p = fmt
    e, m = (u >> p) & ((1 << w) - 1), u & ((1 << p) - 1)
    if e == (1 << w) - 1:
        return None
    return Fraction(m, 1 << (bias + p - 1)) if e == 0 else Fraction((1 << p) | m) * Fraction(2) ** (e - bias - p)


def ref_ru(x, mt):
    """Least mtype value >= x (x a non-negative Fraction or None for non-finite), by binary search over bit patterns."""
    if x is None:
        return C.mag_inf(mt)
    if x == 0:
        return 0
    if mt == 4:
        for k in range(1, 255):
            if Fraction(2) ** (k - 127) >= x:
                return k
        return 255
    fmt = C.MT_FMT[mt]
    lo, hi = 0, C.mag_inf(mt)          # value(hi) = inf >= x
    while lo < hi:
        mid = (lo + hi) // 2
        v = ref_value(mid, fmt)
        if v is not None and v >= x:
            hi = mid
        else:
            lo = mid + 1
    return lo


def sec3():
    print("== 3. POW2: integer arithmetic vs an independent reference; candidates vs brute force")
    rng = random.Random(3)
    nbad = ncase = 0
    for _ in range(4000 if QUICK else 20000):
        et = rng.choice(C.FLOAT_ET)
        w, bias, p = C.E_FMT[et]
        nb = w + p + 1
        r = rng.random()
        if r < 0.15:
            u = rng.randrange(1 << p)                                   # subnormal or zero
        elif r < 0.2:
            u = ((1 << w) - 1) << p | rng.choice([0, 1, rng.randrange(1 << p)])  # inf / NaN
        elif r < 0.3:
            u = rng.choice([1, (1 << p), (1 << p) - 1, ((1 << w) - 2) << p | ((1 << p) - 1)])   # edges
        else:
            u = rng.randrange(1 << (nb - 1))
        u |= rng.choice([0, 1]) << (nb - 1)                            # sign bit is ignored
        M = C.split_abs(u & ((1 << (nb - 1)) - 1), C.E_FMT[et])
        mt = rng.choice([1, 2, 3, 4])
        c = rng.choice([0, 1, -1, -53, -24, -11, 10, 127, -127, rng.randint(-1200, 1200), rng.randint(-60, 60)])
        x = None if M is None else Fraction(M[0]) * Fraction(2) ** (M[1] + c)
        want, got = ref_ru(x, mt), C.ru_scaled(M, c, mt)
        ncase += 1
        if want != got:
            nbad += 1
            if nbad < 5:
                print(f"   mismatch et={et} u={u:#x} c={c} mt={mt}: ref {want:#x} got {got:#x}")
    check(nbad == 0, f"ru_scaled vs reference: {nbad} mismatches in {ncase}")
    # candidate(): smallest of {d-1, d} that matches, never anything else unless clamped at the least positive value
    nbad = 0
    for _ in range(3000 if QUICK else 10000):
        et = rng.choice(C.FLOAT_ET)
        w, bias, p = C.E_FMT[et]
        u = rng.randrange(1, ((1 << w) - 1) << p)
        M = C.split_abs(u, C.E_FMT[et])
        mt = rng.choice([1, 2, 3, 4])
        c0 = rng.choice([0, -53, -24, -11, -3, 7, rng.randint(-300, 300)])
        m = C.ru_scaled(M, c0, mt) if rng.random() < 0.8 else rng.randrange(1, C.mag_inf(mt))
        mm = C.mag_split(m, mt)
        if mm is None:
            continue
        d = C.flog2(mm) - C.flog2(M)
        brute = [c for c in (d - 1, d) if abs(c) <= C.MAX_C and C.ru_scaled(M, c, mt) == m]
        want = brute[0] if brute else None
        got = C.candidate(M, m, mt)
        wider = [c for c in range(d - 4, d + 5) if C.ru_scaled(M, c, mt) == m and c not in (d - 1, d)]
        least = m == 1
        if got != want or (wider and not least):
            nbad += 1
            if nbad < 5:
                print(f"   candidate et={et} M={M} m={m:#x} mt={mt}: got {got} want {want} other matches {wider}")
    check(nbad == 0, f"candidate vs brute force: {nbad} mismatches")
    # e8 case is exactly the proposed rule m = 2^(ceil-exponent(max|x|) + c), clamped to codes 1..254, 255
    for x, c, k in ((1.0, 0, 127), (1.5, 0, 128), (2.0, -1, 127), (5e-324, 0, 1), (1e308, 200, 255), (0.75, -53, 74)):
        got = C.ru_scaled(C.split_abs(struct.unpack("<Q", struct.pack("<d", x))[0], C.E_FMT["f64"]), c, 4)
        check(got == k, f"e8 rule on x={x}, c={c}: code {got}, expected {k}")


# =========================================================================== 4 ==
def sec4():
    print("== 4. archival readability: draft.2 conformance vectors under the draft.3 reader")
    import json
    vf = os.path.join(C._REPO, "architecture", "contracts", "exchange-format", "vectors", "vectors.json")
    vs = json.load(open(vf))["vectors"]
    n = 0
    for v in vs:
        if "hex" not in v:
            continue
        b = bytes.fromhex(v["hex"])
        try:
            xf.decode_stream(b)
            ref = "accepted"
        except xf.XFError as e:
            ref = e.code
        got = code_of(b)
        if v["id"] == "M05":   # 'a draft this reader does not know' is draft.3 itself: the one expected difference
            check(ref == "E_NO_COMMON" and got == "accepted", "M05: a draft.3 label is refused by draft.2, read by draft.3")
        else:
            check(got == ref, f"vector {v['id']}: reference {ref}, synthesis {got}")
        n += 1
    print(f"   {n} vectors (M05, a draft.3 label, is the one expected difference)")


# =========================================================================== 5 ==
def sec5():
    print("== 5. single-fault table (DESIGN.md sec 3)")
    base = [sc(1.5), sc(2.5), sc(3.5, op="arith.mul")]
    g = group(base)
    n, alg, root, kids = split_group(g)

    def k_of(t):
        return [i for i, (tt, _) in enumerate(kids) if tt == t]

    def with_kids(ks, nn=None, rr=None):
        return H3 + join_group(nn or n, 1, rr or root, ks)

    def sub(i, new):
        ks = list(kids)
        ks[i] = (ks[i][0], new)
        return ks

    def rec_body(t, body):
        return rec(t, 1, body)
    cases = []
    cases.append(("n = 0", H3 + join_group(0, 1, root, kids), "E_DOMAIN"))
    cases.append(("n = 40 for 3 members (the SEL field runs past its record)", H3 + rec(C.GROUP, 1, uv(40) + uv(1) + root + b"".join(k for _, k in kids)), "E_TRUNCATED"))
    cases.append(("n beyond the body", H3 + rec(C.GROUP, 1, uv(10 ** 6) + uv(1) + root), "E_LIMIT"))
    cases.append(("alg 2 (an unknown root algorithm: every member depends on it)", H3 + rec(C.GROUP, 1, uv(3) + uv(2) + root + b"".join(k for _, k in kids)), "E_UNKNOWN_CRITICAL"))
    cases.append(("root cut", H3 + rec(C.GROUP, 1, uv(3) + uv(1) + root[:20]), "E_TRUNCATED"))
    cases.append(("children out of order", with_kids(kids[1:2] + kids[:1] + kids[2:]), "E_ORDER"))
    cases.append(("two PAYLOADs", with_kids(kids + [kids[-1]]), "E_DUPLICATE"))
    cases.append(("unknown critical child", with_kids(kids + [(0xA0, rec(0xA0, 1, b""))]), "E_UNKNOWN_CRITICAL"))
    cases.append(("REPR_REF in a GROUP", with_kids([(T["REPR_REF"], rec(T["REPR_REF"], 1, uv(0)))] + kids), "E_UNEXPECTED"))
    cases.append(("GROUP in a GROUP", with_kids(sorted(kids + [(C.GROUP, g)], key=lambda x: x[0])), "E_UNEXPECTED"))
    i = k_of(T["REPR"])[0]
    cases.append(("identical REPR twice", with_kids(kids[:i + 1] + [kids[i]] + kids[i + 1:]), "E_DUPLICATE"))
    ib = k_of(T["BOUND"])[0]
    cases.append(("template BOUND with magnitudes", with_kids(sub(ib, xf.enc_bound(W.b_abs([1.0])))), "E_DOMAIN"))
    ip = k_of(T["PROV"])[0]
    pv = {"t": "PROV", "origin": "engine-output", "producer": W.ENGINES[0], "op": "arith.add"}
    cases.append(("PROV template with a SEED", with_kids(sub(ip, xf.enc_prov(dict(pv, seed="01")))), "E_DOMAIN"))
    cases.append(("PROV template with INPUTS digests", with_kids(sub(ip, xf.enc_prov(dict(pv, inputs={"digests": ["aa" * 32]})))), "E_DOMAIN"))
    vx = C.VEXT
    iv = k_of(C.SEL)[0]
    cases.append(("empty VEXT", with_kids(kids[:iv] + [(vx, rec(vx, 1, b""))] + kids[iv:]), "E_DOMAIN"))
    dg_bad = rec(T["DIGEST"], 1, uv(1) + b"\x01" * 32)
    cases.append(("VEXT DIGEST not zero", with_kids(kids[:iv] + [(vx, rec(vx, 1, dg_bad))] + kids[iv:]), "E_DOMAIN"))
    cases.append(("DTAB 33 bytes", with_kids(kids[:iv] + [(C.DTAB, rec(C.DTAB, 1, b"\x00" * 33))] + kids[iv:]), "E_LENGTH"))
    cases.append(("DTAB empty", with_kids(kids[:iv] + [(C.DTAB, rec(C.DTAB, 1, b""))] + kids[iv:]), "E_DOMAIN"))
    cases.append(("DTAB repeats", with_kids(kids[:iv] + [(C.DTAB, rec(C.DTAB, 1, b"\x01" * 64))] + kids[iv:]), "E_DUPLICATE"))
    sel = kids[iv][1]
    sb = body_of(sel)
    cases.append(("SEL field 4", with_kids(sub(iv, rec(C.SEL, 1, uv(4) + sb[1:]))), "E_DOMAIN"))
    cases.append(("SEL for a one-choice field", with_kids(sub(iv, rec(C.SEL, 1, uv(0) + sb[1:]))), "E_DOMAIN"))
    cases.append(("SEL trailing byte", with_kids(sub(iv, rec(C.SEL, 1, sb + b"\x00"))), "E_LENGTH"))
    cases.append(("SEL short", with_kids(sub(iv, rec(C.SEL, 1, sb[:1]))), "E_TRUNCATED"))
    cases.append(("SEL padding", with_kids(sub(iv, rec(C.SEL, 1, sb[:2] + bytes([sb[2] | 0x80])))), "E_DOMAIN"))
    cases.append(("SEL in an unknown mode 7 (every member depends on it)", with_kids(sub(iv, rec(C.SEL, 1, sb[:1] + uv(7) + uv(0) + b"??"))),
                  "E_UNKNOWN_CRITICAL"))
    cases.append(("SEL repeated field", with_kids(kids[:iv + 1] + [kids[iv]] + kids[iv + 1:]), "E_DUPLICATE"))
    cases.append(("SEL missing", with_kids(kids[:iv] + kids[iv + 1:]), "E_MISSING"))
    cases.append(("no BOUND template", with_kids(kids[:ib] + kids[ib + 1:]), "E_MISSING"))
    three = [sc(1.5), sc(2.5, op="arith.mul"), sc(3.5, op="linalg.dot")]
    n3, _, r3, k3 = split_group(group(three))
    s3 = [i for i, (t, _) in enumerate(k3) if t == C.SEL][0]
    cases.append(("SEL index >= L", H3 + join_group(n3, 1, r3, k3[:s3] + [(C.SEL, rec(C.SEL, 1, uv(2) + uv(0) + bytes([0b111111])))] + k3[s3 + 1:]), "E_REF"))
    bw = {"repr": {"etype": "f64", "dims": [2]}, "bound": W.bound("abs", eps=[1.0, 2.0], sense="backward"),
          "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}, "data": b"\x00" * 16}
    gb = C.canon([C.Mem(*(lambda m: (m.rt, m.bt, m.pt, m.xt, m.data, m.mags, m.inputs, m.seed))(C.member_of(dict(bw, prov=dict(bw["prov"], op="linalg.solve")))[0]))])[0]
    nb, _, rb, kb = split_group(gb)
    kb = [(t, xf.enc_prov({"t": "PROV", "origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}) if t == T["PROV"] else k) for t, k in kb]
    cases.append(("backward sense, op not linalg.solve", H3 + join_group(nb, 1, rb, kb), "E_DOMAIN"))
    blk = {"repr": {"etype": "f64", "dims": [2, 2]}, "bound": W.bound("abs", "block", "f64", [1.0], block=[2, 2]),
           "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "o"}, "data": b"\x00" * 32}
    nk, _, rk, kk = split_group(group([blk]))
    kk = [(t, xf.enc_bound(dict(W.bound("abs", "block", "f64", [], block=[2])))) if t == T["BOUND"] else (t, k) for t, k in kk]
    cases.append(("block rank != tensor rank", H3 + join_group(nk, 1, rk, kk), "E_SHAPE"))
    ipl = k_of(C.PAYLOAD)[0]
    big = xf.enc_repr({"t": "REPR", "etype": "f64", "dims": [1000]})
    cases.append(("data larger than the body", with_kids(sub(k_of(T["REPR"])[0], big)), "E_TRUNCATED"))
    im = k_of(C.MAGS)[0]
    mb = body_of(kids[im][1])

    def mags(body):
        return with_kids(sub(im, rec(C.MAGS, 1, body)))
    cases.append(("MAGS template index", mags(uv(9) + mb[1:]), "E_REF"))
    cases.append(("MAGS array 1 on abs", mags(mb[:1] + uv(1) + mb[2:]), "E_DOMAIN"))
    cases.append(("MAGS mode 5 (not a base mode; every member depends on it; no witness)", mags(mb[:2] + uv(5) + uv(0) + b"\x00"), "E_UNKNOWN_CRITICAL"))
    cases.append(("MAGS mode 5 with a witness of 2 leaves for 3 dependants", mags(mb[:2] + uv(5) + uv(2) + bytes(64) + b"\x00"), "E_DOMAIN"))
    cases.append(("E8PACK on f64", mags(mb[:2] + uv(3) + b"\x00\x01\x00"), "E_DOMAIN"))
    cases.append(("PLAIN short (a magnitude runs past the record)", mags(mb[:2] + uv(0) + b"\x00" * 23), "E_TRUNCATED"))
    cases.append(("PLAIN long (a trailing byte)", mags(mb[:2] + uv(0) + b"\x00" * 25), "E_LENGTH"))
    nan = struct.pack("<d", math.nan)
    cases.append(("PLAIN NaN magnitude", mags(mb[:2] + uv(0) + nan * 3), "E_DOMAIN"))
    cases.append(("PLAIN -0.0 magnitude", mags(mb[:2] + uv(0) + struct.pack("<d", -0.0) * 3), "E_DOMAIN"))
    cases.append(("CONST -0.0", mags(mb[:2] + uv(1) + struct.pack("<d", -0.0) + uv(0)), "E_DOMAIN"))
    cases.append(("exception count too large", mags(mb[:2] + uv(1) + struct.pack("<d", 1.0) + uv(99)), "E_TRUNCATED"))
    cases.append(("exception gap 2^64-3 (overflow-safe)", mags(mb[:2] + uv(1) + struct.pack("<d", 1.0) + uv(2) + uv(0) + struct.pack("<d", 2.0)
                                                             + uv(2 ** 64 - 3) + struct.pack("<d", 2.0)), "E_SHAPE"))
    cases.append(("exception past the column", mags(mb[:2] + uv(1) + struct.pack("<d", 1.0) + uv(1) + uv(3) + struct.pack("<d", 2.0)), "E_SHAPE"))
    cases.append(("DICT size 1", mags(mb[:2] + uv(2) + uv(1) + struct.pack("<d", 1.0) + b"\x00"), "E_DOMAIN"))
    cases.append(("DICT not ascending", mags(mb[:2] + uv(2) + uv(2) + struct.pack("<2d", 2.0, 1.0) + b"\x00"), "E_ORDER"))
    cases.append(("DICT index >= k", mags(mb[:2] + uv(2) + uv(3) + struct.pack("<3d", 1.0, 2.0, 3.0) + bytes([0b111111])), "E_REF"))
    cases.append(("POW2 |c| > 4096", mags(mb[:2] + uv(4) + uv(C.zz(5000)) + uv(0)), "E_DOMAIN"))
    cases.append(("MAGS trailing bytes", mags(mb + b"\x00"), "E_LENGTH"))
    m3 = [struct.pack("<d", x * 2.0 ** -53) for x in (1.5, 2.5, 3.5)]
    cases.append(("CONST: a redundant exception (equal to the base)", mags(mb[:2] + uv(1) + m3[0] + uv(2) + uv(0) + m3[0] + uv(0) + m3[1]), "E_DOMAIN"))
    cases.append(("POW2: a redundant exception (equal to the rule's value)", mags(mb[:2] + uv(4) + uv(C.zz(-53)) + uv(1) + uv(1) + m3[1]), "E_DOMAIN"))
    cases.append(("DICT: an unused entry", mags(mb[:2] + uv(2) + uv(4) + b"".join(sorted(m3 + [struct.pack("<d", 9.0)], key=lambda x: struct.unpack("<Q", x)[0]))
                                                 + C.pack_bits([0, 1, 2], 2)), "E_DOMAIN"))
    cases.append(("MAGS missing", with_kids(kids[:im] + kids[im + 1:]), "E_MISSING"))
    cases.append(("MAGS repeated", with_kids(kids[:im + 1] + [kids[im]] + kids[im + 1:]), "E_DUPLICATE"))
    ex = [sc(1.0), sc(2.0)]
    ex[0]["bound"] = W.bound("exact")
    ex[1]["bound"] = W.bound("exact")
    ne, _, re_, ke = split_group(group(ex))
    pe = [i for i, (t, _) in enumerate(ke) if t == C.PAYLOAD][0]
    cases.append(("MAGS for an exact template", H3 + join_group(ne, 1, re_, ke[:pe] + [(C.MAGS, rec(C.MAGS, 1, uv(0) + uv(0) + uv(0)))] + ke[pe:]), "E_DOMAIN"))
    cases.append(("LINKS with no lineage slot", H3 + join_group(ne, 1, re_, ke[:pe] + [(C.LINKS, rec(C.LINKS, 1, b"\x00\x00"))] + ke[pe:]), "E_DOMAIN"))
    z = {"repr": {"etype": "f64", "dims": [0]}, "bound": W.bound("abs", "element", "f64", []), "prov": dict(base[0]["prov"]), "data": b""}
    nz, _, rz, kz = split_group(group([z, sc(1.0)]))
    kz2 = sorted(kz + [(C.MAGS, rec(C.MAGS, 1, uv(0) + uv(0) + uv(0)))], key=lambda x: (x[0], x[1] if x[0] == C.MAGS else b""))
    cases.append(("MAGS for a template with no granules", H3 + join_group(nz, 1, rz, kz2), "E_DOMAIN"))
    lin = [sc(1.0, inputs=[]), sc(2.0, inputs=["ab" * 32])]
    nl, _, rl, kl = split_group(group(lin))
    il = [i for i, (t, _) in enumerate(kl) if t == C.LINKS][0]

    def links(body, mode=uv(0)):
        return H3 + join_group(nl, 1, rl, kl[:il] + [(C.LINKS, rec(C.LINKS, 1, mode + body))] + kl[il + 1:])
    cases.append(("LINKS count beyond bytes", links(uv(0) + uv(50)), "E_TRUNCATED"))
    cases.append(("LINKS sibling index >= n", links(uv(0) + uv(1) + uv(4)), "E_REF"))
    cases.append(("LINKS DTAB index >= size", links(uv(0) + uv(1) + uv(3)), "E_REF"))
    cases.append(("LINKS trailing", links(body_of(kl[il][1]) + b"\x00", b""), "E_LENGTH"))
    l2 = [sc(1.0), sc(2.0, inputs=["ab" * 32])]
    n2, _, r2, k2 = split_group(group(l2))
    k2 = [(t, rec(C.LINKS, 1, uv(5) + uv(0) + b"??") if t == C.LINKS else k) for t, k in k2]
    cases.append(("LINKS in mode 5 without a witness, 1 of 2 members a dependant", H3 + join_group(n2, 1, r2, k2), "E_DOMAIN"))
    k2 = [(t, rec(C.LINKS, 1, uv(5) + uv(1) + bytes(32) + b"??") if t == C.LINKS else k) for t, k in k2]
    cases.append(("LINKS in mode 5 with a wrong witness leaf (member 0 delivered, root checked)", H3 + join_group(n2, 1, r2, k2), "E_DIGEST"))
    lin_ok = C.member_of(l2[1])[0].value_record()
    k2 = [(t, rec(C.LINKS, 1, uv(5) + uv(1) + C.sha(b"\x00", lin_ok) + b"??") if t == C.LINKS else k) for t, k in k2]
    cases.append(("LINKS in mode 5 with a correct witness (member 1 refused, scoped)", H3 + join_group(n2, 1, r2, k2), "E_UNKNOWN_CRITICAL"))
    cases.append(("DTAB in a group without lineage members", with_kids(kids[:iv] + [(C.DTAB, rec(C.DTAB, 1, b"\x01" * 32))] + kids[iv:]), "E_DOMAIN"))
    cases.append(("LINKS missing", H3 + join_group(nl, 1, rl, kl[:il] + kl[il + 1:]), "E_MISSING"))
    cases.append(("PAYLOAD length", with_kids(sub(ipl, rec(C.PAYLOAD, 1, body_of(kids[ipl][1])[:-1]))), "E_LENGTH"))
    cases.append(("PAYLOAD missing", with_kids(kids[:ipl]), "E_MISSING"))
    tv = [{"repr": {"etype": "trit5", "dims": [3]}, "bound": W.bound("exact"), "prov": dict(base[0]["prov"]), "data": W.trit5([1, 0, -1])}]
    nt, _, rt, kt = split_group(group(tv))
    pt = [i for i, (t, _) in enumerate(kt) if t == C.PAYLOAD][0]
    cases.append(("trit5 byte 243", H3 + join_group(nt, 1, rt, kt[:pt] + [(C.PAYLOAD, rec(C.PAYLOAD, 1, uv(0) + b"\xf3"))]), "E_DOMAIN"))
    cases.append(("trit5 padding", H3 + join_group(nt, 1, rt, kt[:pt] + [(C.PAYLOAD, rec(C.PAYLOAD, 1, uv(0) + bytes([W.trit5([1, 0, -1])[0] + 1])))]), "E_DOMAIN"))
    cases.append(("PAYLOAD in an unknown mode 3", with_kids(sub(ipl, rec(C.PAYLOAD, 1, uv(3) + uv(0) + b"zz"))), "E_UNKNOWN_CRITICAL"))
    cases.append(("group digest wrong", H3 + join_group(n, 1, bytes(32), kids), "E_DIGEST"))
    cases.append(("GROUP in a draft.2 stream", H2 + g, "E_UNKNOWN_CRITICAL"))
    cases.append(("SEL at top level", H3 + sel, "E_UNEXPECTED"))
    v = S.to_xf_value(sc(1.0))
    bnd = xf.enc_bound(v["bound"])
    bnd2 = rec(T["BOUND"], 1, body_of(bnd) + rec(C.MAGS, 1, b"\x00"))
    val = rec(T["VALUE"], 1, xf.enc_repr(v["repr"]) + bnd2 + xf.enc_prov(v["prov"]) + rec(T["DATA"], 1, bytes.fromhex(v["data"])))
    cases.append(("MAGS inside a VALUE's BOUND", H3 + val, "E_UNEXPECTED"))
    cases.append(("same MAGS inside a draft.2 VALUE", H2 + val, "E_UNKNOWN_CRITICAL"))
    sess = xf.enc_message({"t": "HELLO", "role": "initiator", "nonce": "00" * 16,
                           "offers": [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.3"}]}]}, [])
    cases.append(("GROUP before SELECT (session)", sess + g, "E_UNEXPECTED"))
    # Alternatives that synthesis rejected as E_NONCANONICAL. Under expansion-canonical identity every valid encoding
    # of the same expansion is accepted, with the same expansion and the same root; only the retained structural
    # rules (DESIGN.md sec 4.2: every template used, first-use order) still reject.
    alts = []
    alt = list(kids)
    alt[im] = (C.MAGS, rec(C.MAGS, 1, mb[:2] + uv(1) + struct.pack("<d", 1.5 * 2.0 ** -53) + uv(2) + uv(1) + struct.pack("<d", 2.5 * 2.0 ** -53)
                           + uv(0) + struct.pack("<d", 3.5 * 2.0 ** -53)))
    alts.append(("CONST+exceptions where POW2 is shorter", alt, base))
    alt = list(kids)
    alt[im] = (C.MAGS, rec(C.MAGS, 1, mb[:2] + uv(0) + struct.pack("<3d", 1.5 * 2.0 ** -53, 2.5 * 2.0 ** -53, 3.5 * 2.0 ** -53)))
    alts.append(("PLAIN where POW2 is shorter", alt, base))
    alt = list(kids)
    alt[im] = (C.MAGS, rec(C.MAGS, 1, mb[:2] + uv(4) + uv(C.zz(-52)) + uv(3) + uv(0) + struct.pack("<d", 1.5 * 2.0 ** -53)
                           + uv(0) + struct.pack("<d", 2.5 * 2.0 ** -53) + uv(0) + struct.pack("<d", 3.5 * 2.0 ** -53)))
    alts.append(("POW2 with c = c* + 1 and every granule an exception", alt, base))
    pv2 = xf.enc_prov({"t": "PROV", "origin": "engine-output", "producer": "99" * 16, "op": "unused"})
    un = kids[:ip + 2] + [(T["PROV"], pv2)] + kids[ip + 2:]
    un = [(t, rec(C.SEL, 1, uv(2) + uv(0) + C.pack_bits([0, 0, 1], 2))) if t == C.SEL else (t, k) for t, k in un]
    cases.append(("an unused PROV template, last (selectors re-packed)", H3 + join_group(n, 1, root, un), "E_DOMAIN"))
    un = kids[:ip + 1] + [(T["PROV"], pv2)] + kids[ip + 1:]
    un = [(t, rec(C.SEL, 1, uv(2) + uv(0) + C.pack_bits([0, 0, 2], 2))) if t == C.SEL else (t, k) for t, k in un]
    cases.append(("an unused PROV template, between used ones", H3 + join_group(n, 1, root, un), "E_ORDER"))
    ps = [i for i, (t, _) in enumerate(kids) if t == T["PROV"]]
    sw = list(kids)
    sw[ps[0]], sw[ps[1]] = kids[ps[1]], kids[ps[0]]
    sw[iv] = (C.SEL, rec(C.SEL, 1, uv(2) + uv(0) + bytes([0b011])))
    cases.append(("templates not in first-use order (selectors adjusted)", H3 + join_group(n, 1, root, sw), "E_ORDER"))
    dup = [sc(7.0), sc(7.0), sc(1.0, inputs=[S.digest(sc(7.0))])]
    nd, _, rd, kd = split_group(group(dup))
    idl = [i for i, (t, _) in enumerate(kd) if t == C.LINKS][0]
    alt = kd[:idl] + [(C.LINKS, rec(C.LINKS, 1, uv(0) + uv(1) + uv(2)))] + kd[idl + 1:]
    alts.append(("sibling reference to the second identical member", alt, dup))
    alt = kd[:idl] + [(C.DTAB, rec(C.DTAB, 1, bytes.fromhex(S.digest(sc(7.0)))))] + [(C.LINKS, rec(C.LINKS, 1, uv(0) + uv(1) + uv(1)))] + kd[idl + 1:]
    alt.sort(key=lambda x: x[0])
    alts.append(("a member's digest written into DTAB", alt, dup))
    for name, ks, vals in alts:
        nn, _, rr, _ = split_group(group(vals))
        b = H3 + join_group(nn, 1, rr, ks)
        got = code_of(b)
        ok = got == "accepted" and C.expand(b) == C.expand(H3 + group(vals)) and C.groups(b)[0]["root"] == rr.hex()
        check(ok, f"{name}: {got}; accepted with the same expansion and root (synthesis: E_NONCANONICAL)")
    for name, b, want in cases:
        got = code_of(b)
        if want.endswith("?"):
            print(f"   note {name}: {got}")
            continue
        check(got == want, f"{name}: {got}, expected {want}")
    print(f"   {len(cases)} cases")


# =========================================================================== 6 ==
def sec6():
    print("== 6. the group digest; context-free groups")
    vals = [sc(1.0 + i, **({"inputs": []} if i % 3 == 0 else {})) for i in range(6)] + W.W9(10)
    vals[2]["prov"]["seed"] = "abcd"
    b = C.encode(vals, {"force": True})
    gs = C.groups(b)
    check(len(gs) == 1, "one GROUP")
    _, _, gbs, _, _ = xf.read_header(b, len(H3), len(b))
    start = gbs                     # the GROUP body; its header is checked separately below
    nrej = nsame = ndiff = 0
    for off in range(start, len(b)):
        for delta in (1, 0x80):
            t = bytearray(b)
            t[off] = (t[off] + delta) % 256 if delta == 1 else t[off] ^ delta
            try:
                d = C.decode(bytes(t))
                if S.same(vals, d)[0]:
                    nsame += 1
                else:
                    ndiff += 1
            except xf.XFError:
                nrej += 1
    # accepted-different must be 0 (the root covers every expansion); accepted-same is a second encoding of the same
    # expansion, which expansion-canonical identity allows: it is the measured malleability, a transport-level channel
    check(ndiff == 0, f"single-byte changes of a GROUP: {nrej} rejected, {nsame} accepted-same, {ndiff} accepted-different")
    print(f"   {nrej + nsame + ndiff} single-byte mutations of the GROUP body: {nrej} rejected, {ndiff} accepted with different "
          f"values, {nsame} accepted with the same values (malleability of the compact bytes, not of the values)")
    # The record header decides whether the record is parsed at all. Flipping bit 0 of the type makes it the
    # safe-to-ignore twin (0x58 -> 0x59). draft.3 reserves the twins of GROUP and VALUE (0x59, 0x5B, 0x0D, 0x0F): at the
    # top level of a draft.3 stream they are E_UNEXPECTED, so the flip is loud. In a draft.2 stream a draft.3 reader must
    # agree with draft.2 readers, which skip 0x0D (archival readability). No digest inside a record can see header
    # damage; a stream-level count or per-record authentication (D-formal-33 profiles: SG-3/SG-5) can.
    for flip in (1, 3):
        t = bytearray(b)
        t[len(H3)] ^= flip
        check(code_of(bytes(t)) == "E_UNEXPECTED",
              f"GROUP type 0x58 -> {0x58 ^ flip:#x} in a draft.3 stream: {code_of(bytes(t))} (loud, not a silent skip)")
    t = bytearray(b)
    t[len(H3)] ^= 2
    check(code_of(bytes(t)) == "E_UNKNOWN_CRITICAL", "GROUP type 0x58 -> 0x5A (must-understand, unknown): E_UNKNOWN_CRITICAL")
    g3 = C.encode(vals[:3], {"force": True}) + xf.enc_value(S.to_xf_value(vals[0]), [])
    p3 = len(g3) - len(xf.enc_value(S.to_xf_value(vals[0]), []))
    t = bytearray(g3)
    t[p3] ^= 1
    check(code_of(bytes(t)) == "E_UNEXPECTED", "draft.3 stream: VALUE type 0x0C -> 0x0D is E_UNEXPECTED")
    vb = B.Inline.encode(vals[:1])
    hl = len(xf.enc_message(B.HELLO, []))
    t = bytearray(vb)
    t[hl] ^= 1
    check(code_of(bytes(t)) == "accepted" and C.decode(bytes(t)) == [] and len(xf.decode_stream(bytes(t))) == 2,
          "draft.2 stream: VALUE type 0x0C -> 0x0D is skipped by the draft.3 reader exactly as by the draft.2 reader")
    # the root is a function of the expansion only: it equals the root over the draft.2 inline records, seeds included
    leaves = [hashlib.sha256(b"\x00" + xf.enc_value(S.to_xf_value(v), [])).digest() for v in vals]
    _, _, root, kids = split_group(b[len(H3):])
    want = hashlib.sha256(C.DOMAIN + uv(len(vals)) + C.mth(leaves)).digest()
    check(root == want, "root = H(DOMAIN, n, MTH(draft.2 inline records of the values, seeds included))")
    # context freedom: groups reorder, repeat and move into another stream with the same expansion
    a = C.encode(W.W4(300), {"max_members": 100})
    recs = []
    p = len(H3)
    while p < len(a):
        t, v, bs, be, st = xf.read_header(a, p, len(a))
        recs.append(a[st:be])
        p = be
    perm = H3 + recs[2] + recs[0] + recs[1] + recs[0]
    exp = C.expand(a)
    got = C.expand(perm)
    check(got == exp[200:300] + exp[0:100] + exp[100:200] + exp[0:100], "groups reordered and repeated keep their expansion")
    other = C.encode(W.W1(50), {"force": True})
    check(C.expand(other + recs[1])[50:] == exp[100:200], "a group copied into another stream keeps its expansion")
    defs = xf.enc_message({"t": "DEFS", "defs": [{"t": "REPR", "etype": "i8", "dims": []}]}, [])
    check(C.expand(H3 + defs + recs[1]) == exp[100:200], "a DEFS before a group changes nothing (no stream state)")


# =========================================================================== 7 ==
def sec7():
    print("== 7. children of a GROUP; the expansion limit")
    vals = [sc(1.0 + i, seed=f"{i:04x}") for i in range(4)]
    ms = mems(vals)
    g = C.canon(ms)[0]
    n, alg, root, kids = split_group(g)
    k0 = [(t, k) for t, k in kids if t != C.SEEDS]
    # SEEDS is known to every draft.3 reader: a malformed SEEDS is a group fault (no rule-8 skip, no silent loss); an unknown
    # form or version refuses every member (each one may receive a seed from it); any valid form is accepted
    for name, extra, want in (("SEEDS of version 2 (every member depends on it)", rec(C.SEEDS, 2, b"\x00"), "E_VERSION"),
                              ("SEEDS with an unknown form 9 (every member depends on it)", rec(C.SEEDS, 1, uv(9) + uv(0)), "E_UNKNOWN_CRITICAL"),
                              ("SEEDS form 1 of width 33", rec(C.SEEDS, 1, uv(1) + uv(33) + bytes(33)), "E_DOMAIN"),
                              ("SEEDS with a trailing byte", rec(C.SEEDS, 1, body_of([k for t, k in kids if t == C.SEEDS][0]) + b"\x00"), "E_LENGTH"),
                              ("SEEDS form 2 cut short", rec(C.SEEDS, 1, uv(2) + uv(5) + b"ab"), "E_TRUNCATED"),
                              ("SEEDS giving no member a seed", rec(C.SEEDS, 1, uv(0) + uv(0) * 4), "E_DOMAIN"),
                              ("SEEDS in the explicit form where the counter form applies (valid: forms are modes)",
                               rec(C.SEEDS, 1, uv(0) + b"".join(uv(3) + bytes.fromhex(f"{i:04x}") for i in range(4))), "accepted")):
        ks = sorted(k0 + [(C.SEEDS, extra)], key=lambda x: x[0])
        got = code_of(H3 + join_group(n, 1, C.group_root(ms), ks))
        check(got == want, f"{name}: {got}, expected {want} (the root is that of the seeded members)")
    # known draft.3 types that a GROUP does not allow are E_UNEXPECTED even when safe-to-ignore (strict classification)
    for name, extra in (("NOTE in GROUP", rec(T["NOTE"], 1, b"group note")), ("SEED in GROUP", rec(T["SEED"], 1, b"\x01")),
                        ("VERIFIED in GROUP", rec(T["VERIFIED"], 1, bytes(16) + uv(0)))):
        ks = sorted(kids + [(records_type(extra), extra)], key=lambda x: x[0])
        got = code_of(H3 + join_group(n, 1, root, ks))
        check(got == "E_UNEXPECTED", f"{name}: {got}, expected E_UNEXPECTED")
    # unknown safe-to-ignore children: retained, outside the root, exposed by groups(), carried by encode_group()
    for name, extra in (("GREASE child", rec(0x7D, 1, b"grease")), ("copy-safe unknown child", rec(0x103, 1, b"\x01")),
                        ("reserved twin 0x59 inside a GROUP", rec(0x59, 1, b"x"))):
        ks = sorted(kids + [(records_type(extra), extra)], key=lambda x: x[0])
        b = H3 + join_group(n, 1, root, ks)
        try:
            d = C.decode(b)
            gi = C.groups(b)[0]
            ok = S.same(vals, d)[0] and gi["retained"] == [extra.hex()] and gi["root"] == root.hex()
        except xf.XFError as e:
            ok = False
            print("   ", name, e.code)
        check(ok, f"{name}: retained, values unchanged, the root is the root without it (as SPEC 6.6 for DIGEST)")
        relay = C.encode_group(d, gi["retained"])
        check(relay == b, f"{name}: encode_group(decode, retained) reproduces the group byte for byte (Rule 5.2 relay)")
        check(C.groups(C.encode(d, {"force": True}))[0]["root"] == root.hex(),
              f"{name}: a re-encoding relay that drops it keeps the same root (an authenticated root survives)")
    # E_LIMIT: zero-size members beyond the bytes present, and an expansion bomb through a big shared template
    z = {"repr": {"etype": "f32", "dims": [0]}, "bound": W.bound("exact"), "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "x"},
         "data": b""}
    zm = mems([z])
    nz, _, rz, kz = split_group(C.canon(zm)[0])
    check(code_of(H3 + join_group(65536, 1, rz, kz)) == "E_LIMIT", "65536 zero-size members in a 60-byte group: E_LIMIT (n > bytes present)")
    for nzm in (100, 3000):
        zs = [z] * nzm
        enc = C.encode(zs)
        gs = C.groups(enc)
        check(S.same(zs, C.decode(enc))[0] and gs and all(g["n"] <= g["body"] - len(uv(g["n"])) for g in gs),
              f"{nzm} zero-size members: the encoder partitions so that n <= bytes present in every group ({len(gs)} groups)")
    big = {"repr": {"etype": "u8", "dims": []}, "bound": W.bound("exact"),
           "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "x" * 5000}, "data": b"\x01"}
    vs = [dict(big, data=bytes([i % 256])) for i in range(3000)]
    try:
        C.canon(mems(vs))
        bomb = H3 + C.canon(mems(vs))[0]
        got = code_of(bomb)
    except Exception as e:  # noqa: BLE001
        got = repr(e)
    check(got == "E_LIMIT", f"3000 one-byte members sharing a 5 kB PROV template (expansion 15 MB from 8 kB): {got}")
    enc = C.encode(vs)
    check(S.same(vs, C.decode(enc))[0] and all(gr["expansion"] <= C.exp_limit(gr["body"]) for gr in C.groups(enc)),
          "the encoder splits or inlines instead of writing a group beyond the limit")


def _rich_counts(b):
    r = C.decode_report(b)
    return len(r["values"]), [(x["code"], x["n"]) for x in r["refused"]]


# =========================================================================== 8 ==
def sec8():
    print("== 8. no mode-set versions: validity, values and roots do not depend on the modes a reader or writer knows")
    vals = W.W1(200) + W.W4(200)
    saved = C.POW2
    encs = {}
    try:
        for prof in ("all", "e8", "off"):
            C.POW2 = prof
            encs[prof] = C.encode(vals)
    finally:
        C.POW2 = saved
    for prof, b in encs.items():
        gv = {g["version"] for g in C.groups(b)}
        check(gv == {1}, f"writer profile {prof} writes GROUP version 1 ({gv}): a mode set is not a version")
        check(S.same(vals, C.decode(b))[0], f"written under profile {prof}: accepted by the one reader, same values")
    roots = {p: [g["root"] for g in C.groups(b)] for p, b in encs.items()}
    check(roots["all"] == roots["e8"] == roots["off"], "the roots do not depend on the writer's modes (same members, same roots)")
    check(len(encs["off"]) > len(encs["all"]), f"POW2 off costs bytes, not validity ({len(encs['off'])} vs {len(encs['all'])} B)")
    # a reader that knows MORE modes judges every base-mode group exactly as one that knows only the base modes
    corpus = [C.encode(W.W9(120), {"force": True, "max_members": 40, "random": r}) for r in range(3)] + list(encs.values())
    saved_k = {t: set(m) for t, m in C.KNOWN_MODES.items()}
    try:
        base = [(code_of(b), C.expand(b) if code_of(b) == "accepted" else None) for b in corpus]
        C.KNOWN_MODES[C.MAGS].add(C.RUNS)
        more = [(code_of(b), C.expand(b) if code_of(b) == "accepted" else None) for b in corpus]
    finally:
        for t, m in saved_k.items():
            C.KNOWN_MODES[t] = m
    check(base == more, f"{len(corpus)} streams of base-mode groups: a reader with one more mode gives the same verdicts and expansions")
    # a future mode (RUNS, test only): an older reader refuses exactly its dependants, with the root verified
    fut = [W.value("f64", [3], struct.pack("<3d", 1, 2, 3), W.bound("abs", "element", "f64", [0.5, 0.5, 0.25])) for _ in range(3)]
    fut += [sc(5.0), sc(6.0)]
    b = C.encode(fut, {"force": True, "runs": True, "mags_modes_t": {0: [C.RUNS]}})
    rep = C.decode_report(b)
    check(S.same(fut[3:], rep["values"])[0] and [r["member"] for r in rep["refused"]] == [0, 1, 2]
          and all(r["root_verified"] and r["code"] == "E_UNKNOWN_CRITICAL" for r in rep["refused"]),
          "a group with one column in a future mode: an older reader delivers the 2 members that do not depend on it "
          "(root verified through the witness) and refuses the 3 that do")
    try:
        C.KNOWN_MODES[C.MAGS].add(C.RUNS)
        check(S.same(fut, C.decode(b))[0], "a newer reader that implements the mode decodes all 5")
    finally:
        C.KNOWN_MODES[C.MAGS].discard(C.RUNS)
    rb = C.groups(C.encode(fut, {"force": True}))[0]["root"]
    _, _, rf, _ = split_group(b[len(H3):])
    check(rf.hex() == rb, "the future-mode group and the base-mode group of the same values have the same root")
    # GROUP version 2 (a future framing change) is refused, never misread; salvaging, the rest is delivered
    v2 = H3 + rec(C.GROUP, 2, body_of(C.encode(vals[:5], {"force": True})[len(H3):]))
    check(code_of(v2) == "E_VERSION", "GROUP v2: E_VERSION")
    nv, ref = _rich_counts(encs["off"] + v2[len(H3):])
    check(nv == len(vals) and ref == [("E_VERSION", 5)], f"salvaging: {nv} values delivered, the v2 record refused alone ({ref})")


# =========================================================================== 9 ==
def sec9():
    print("== 9. SEEDS: arbitrary-width counter, every valid form accepted, conflicts; divergent readers get E_DIGEST")
    for w, start in ((8, "ff" * 8), (9, "00" + "ff" * 8), (32, "7f" + "ff" * 31), (1, "fe")):
        s0 = int(start, 16)
        seeds = [((s0 + j) % (1 << (8 * w))).to_bytes(w, "big").hex() for j in range(4)]
        vals = [sc(1.0 + i, seed=s) for i, s in enumerate(seeds)]
        b = C.encode(vals, {"force": True})
        sk = [body_of(k) for t, k in split_group(b[len(H3):])[3] if t == C.SEEDS][0]
        check(sk == uv(1) + uv(w) + bytes.fromhex(start) and S.same(vals, C.decode(b))[0],
              f"form 1, w = {w}, start {start[:8]}..: canonical counter form, seeds decoded with carries ({seeds[1][-6:]}, {seeds[2][-6:]})")
        # a reader that keeps the counter in a uint64 (low 8 bytes) derives other seeds; its expansion differs, so its root
        # differs from the one on the wire: E_DIGEST in that reader (the root covers seeds, review 2 R3b)
        lo = [bytes.fromhex(start)[:max(0, w - 8)] + ((int(start[-16:], 16) + j) % (1 << (8 * min(w, 8)))).to_bytes(min(w, 8), "big")
              for j in range(4)]
        ms = mems(vals)
        ms64 = [C.Mem(m.rt, m.bt, m.pt, m.xt, m.data, m.mags, m.inputs, s) for m, s in zip(ms, lo)]
        diverges = [s.hex() for s in lo] != seeds
        check(not diverges or C.group_root(ms64) != C.group_root(ms),
              f"w = {w}: a uint64-counter reader's expansion {'differs' if diverges else 'agrees'}; its root differs, so it reports E_DIGEST")
    # review 1 R3: a reader that reads form 1 byte-reversed, BEFORE the root check (where a reader's SEEDS parser runs)
    vals = [sc(1.0 + i, seed=f"{i:04x}") for i in range(4)]
    ms = mems(vals)
    rev = [C.Mem(m.rt, m.bt, m.pt, m.xt, m.data, m.mags, m.inputs, m.seed[::-1]) for m in ms]
    check(C.group_root(rev) != C.group_root(ms), "a reader that reads SEEDS byte-reversed computes another root: E_DIGEST, not a silent seed")
    # n = 1: the reference policy writes the constant form; the counter form is equally valid
    one = C.canon(mems([sc(1.0, seed="05")]))[0]
    check([body_of(k) for t, k in split_group(one)[3] if t == C.SEEDS] == [uv(2) + uv(1) + b"\x05"], "n = 1: the policy writes form 2 (constant)")
    n, _, root, kids = split_group(one)
    alt = [(t, rec(C.SEEDS, 1, uv(1) + uv(1) + b"\x05") if t == C.SEEDS else k) for t, k in kids]
    b1 = H3 + join_group(n, 1, root, alt)
    check(code_of(b1) == "accepted" and C.decode(b1)[0]["prov"].get("seed") == "05" and C.expand(b1) == C.expand(H3 + one),
          "n = 1 written in the counter form (review 2 R3a's writer): accepted, seed 05 kept, same expansion and root "
          "(synthesis: E_NONCANONICAL; its first draft lost the seed silently)")
    # the seed is inside the leaf, so an inclusion proof covers it (weakness 9 of the first draft, closed)
    leaf = hashlib.sha256(b"\x00" + xf.enc_value(S.to_xf_value(vals[2]), [])).digest()
    check(leaf == C.sha(b"\x00", ms[2].value_record()) and b"\x00\x02" in ms[2].value_record(), "member 2's leaf is its inline record with its seed")


# =========================================================================== 10 ==
def ru_port64(M, c, mt):
    """DESIGN.md sec 2.4's normative RU written as a 64-bit implementation would: every shift count is asserted < 64
    and every intermediate < 2^64. Independent of codec.ru_scaled's code (same specification)."""
    U64 = 1 << 64

    def shl(x, s):
        assert 0 <= s < 64 and x < U64
        r = x << s
        assert r < U64
        return r

    def shr(x, s):
        assert 0 <= s < 64 and x < U64
        return x >> s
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
            q = shr(mant, s) + (1 if mant & (shl(1, s) - 1) else 0)
            if q == shl(1, p + 1):
                q, E = shr(q, 1), E + 1
                if E > emax:
                    return C.mag_inf(mt)
        else:
            q = shl(mant, -s)
        return shl(E + bias, p) | (q - shl(1, p))
    s = (emin - p) - e
    if s >= L:
        return 1
    if s > 0:
        return shr(mant, s) + (1 if mant & (shl(1, s) - 1) else 0)
    return shl(mant, -s)


def sec10():
    print("== 10. the normative RU in 64-bit integers; the POW2 probe rule and its cost")
    rng = random.Random(10)
    bad = wide = 0
    cases = []
    for _ in range(20000 if QUICK else 100000):
        et = rng.choice(C.FLOAT_ET)
        w, bias, p = C.E_FMT[et]
        u = rng.getrandbits(w + p)
        if (u >> p) == (1 << w) - 1:
            continue
        cases.append((et, u, rng.choice([1, 2, 3, 4]), rng.randint(-C.MAX_C, C.MAX_C) if rng.random() < 0.5 else rng.randint(-1200, 40)))
    for mt in (1, 2, 3):                                  # the subnormal branch at s = 63, 64, 65, 1000 and the maximum
        _, mb, mp = C.MT_FMT[mt]
        for et in C.FLOAT_ET:
            for u in (1, 3, 1 << C.E_FMT[et][2] | 1):
                M = C.split_abs(u, C.E_FMT[et])
                for s in (52, 53, 54, 63, 64, 65, 1000):
                    c = (1 - mb - mp) - s - M[1]
                    if abs(c) <= C.MAX_C:
                        cases.append((et, u, mt, c))
    cases.append(("f64", 1, 3, -4096))
    for et, u, mt, c in cases:
        M = C.split_abs(u, C.E_FMT[et])
        if M[0] and mt != 4:
            _, mb, mp = C.MT_FMT[mt]
            wide += (1 - mb - mp) - (M[1] + c) >= 64 and M[0].bit_length() - 1 + M[1] + c < 1 - mb
        try:
            if ru_port64(M, c, mt) != C.ru_scaled(M, c, mt):
                bad += 1
        except AssertionError:
            bad += 1
    check(bad == 0, f"64-bit port of the normative RU (every shift < 64 asserted) = codec.ru_scaled on {len(cases):,} cases, "
          f"{wide:,} of them in the subnormal branch with s >= 64: {bad} differ")
    # review 2 R2 end to end: 14 ordinary f64 elements and 2 near 1e-100, f32 element bounds RU(2^-24|x|)
    xs = [rng.uniform(0.5, 4.0) for _ in range(14)] + [2.5e-100, 7e-101]
    eps = [struct.unpack("<f", C.ru_scaled(C.split_abs(struct.unpack("<Q", struct.pack("<d", x))[0], C.E_FMT["f64"]), -24, 2).to_bytes(4, "little"))[0]
           for x in xs]
    v = {"repr": {"etype": "f64", "dims": [16]}, "bound": W.bound("abs", "element", "f32", eps),
         "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "o"}, "data": struct.pack("<16d", *xs)}
    b = C.encode([v], {"force": True})
    modes = [body_of(k)[2] for t, k in split_group(b[len(H3):])[3] if t == C.MAGS]
    check(modes == [C.POW2M] and S.same([v], C.decode(b))[0], f"tiny and ordinary elements under one c*: POW2, accepted ({modes})")
    # the probe rule: c* comes from the first 16 eligible granules
    xs = [1.0 + i / 64 for i in range(40)]
    eps_rule = [x * 2.0 ** -53 for x in xs]
    for k_bad, want_pow2 in ((15, True), (16, False)):
        eps = [x * 0.75 for x in xs[:k_bad]] + eps_rule[k_bad:]      # the first k_bad granules do not fit any c
        v = {"repr": {"etype": "f64", "dims": [40]}, "bound": W.bound("abs", "element", "f64", eps),
             "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "o"}, "data": struct.pack("<40d", *xs)}
        b = C.encode([v], {"force": True})
        modes = [body_of(k)[2] for t, k in split_group(b[len(H3):])[3] if t == C.MAGS]
        check((C.POW2M in modes) == want_pow2 and S.same([v], C.decode(b))[0],
              f"first {k_bad} eligible granules without a candidate: POW2 {'used' if want_pow2 else 'not applicable'} ({modes})")
    # POW2's reader cost where it is not used (review 2 R7f): no reader computes c* or checks that another mode would be
    # shorter, so a reader pays for POW2 only in a column that uses it
    import time
    vals = W.W5(20 if QUICK else 100, 1000)
    t = {}
    for prof in ("all", "off"):
        C.POW2 = prof
        bb = C.encode(vals)
        C.POW2 = "all"
        best = min((lambda t0: (C.decode(bb), time.perf_counter() - t0)[1])(time.perf_counter()) for _ in range(3))
        t[prof] = (best, len(bb))
    print(f"   W5({len(vals)} x 1000 f32), CONST column: decode {t['all'][0]:.3f} s written under writer profile all vs "
          f"{t['off'][0]:.3f} s under off: x{t['all'][0] / t['off'][0]:.2f} (vehicle times; the reader never evaluates POW2 here)")
    check(t["all"][1] == t["off"][1], "W5: the same bytes under writer profiles all and off (POW2 buys nothing there)")


# =========================================================================== 11 ==
def sec11():
    print("== 11. per-record refusal; the encoder's DIGEST check; reference annotations; the template cache")
    a = C.encode(W.W1(50), {"force": True})
    gb = C.encode([sc(1.0 + i) for i in range(49)] + [dict(sc(99.0), repr={"etype": "f64", "dims": [], "notes": ["r"]})], {"force": True})
    c = C.encode(W.W4(50), {"force": True})
    tail = C.encode(W.W1(1))[len(H2):]
    n, alg, root, kids = split_group(gb[len(H3):])
    ri = [i for i, (t, _) in enumerate(kids) if t == T["REPR"]][-1]
    ks = list(kids)
    new_repr = rec(T["REPR"], 1, body_of(kids[ri][1]) + rec(0x100, 1, b"\x01"))   # a future must-understand REPR field
    ks[ri] = (T["REPR"], new_repr)
    # (a) the template edited in place, root kept (review 1 R5's construction): the root covers every X_j, so this is
    #     a corrupt group to every reader
    s = a + join_group(n, 1, root, ks) + c[len(H3):] + tail
    check(code_of(s) == "E_DIGEST", f"a template edited without re-rooting: {code_of(s)} (the root covers the template through X_j)")
    nv, ref = _rich_counts(s)
    check(nv == 101 and ref == [("E_DIGEST", 50)], f"decode_report(): that group refused as a record, the rest delivered ({nv}, {ref})")
    # (b) the same group as a future writer emits it: the root over the expansions that hold the new field
    msb = mems([sc(1.0 + i) for i in range(49)] + [dict(sc(99.0), repr={"etype": "f64", "dims": [], "notes": ["r"]})])
    msb[49].rt = C.parse_template(T["REPR"], new_repr)
    s = a + join_group(n, 1, C.group_root(msb), ks) + c[len(H3):] + tail
    check(code_of(s) == "E_UNKNOWN_CRITICAL", "strict decode(): the refusal stops the stream (as the draft.2 reader)")
    nv, ref = _rich_counts(s)
    rep = C.decode_report(s)
    kinds = [k for k, _ in rep["items"]]
    r49 = [x for k, x in rep["items"] if k == "refused"]
    check(nv == 150 and ref == [("E_UNKNOWN_CRITICAL", 50)] and kinds[99] == "refused" and kinds.count("value") == 150
          and r49[0]["member"] == 49 and r49[0]["root_verified"] and r49[0]["expansion"] is not None,
          f"decode_report(): only the member that depends on the unknown field is refused ({nv} of 151 delivered, {ref}; "
          "root verified; its expansion is given for opaque forwarding)")
    bad_inline = H3 + gb[len(H3):] + rec(T["VALUE"], 1, b"\x00")
    nv, ref = _rich_counts(bad_inline)
    check(nv == 50 and len(ref) == 1 and ref[0][1] == 1, f"a malformed inline VALUE is refused alone: {nv} values, {ref}")
    trunc = s[:len(a) + 10]
    try:
        C.decode_report(trunc)
        got = "accepted"
    except xf.XFError as e:
        got = e.code
    check(got == "E_TRUNCATED", f"a framing error (record cut) still stops the stream: {got}")
    # the producer's DIGEST: the encoder never hides a mismatch
    stale = dict(sc(1.0), digest={"hex": S.digest(sc(2.0))})
    for name, vs, pol in (("alone", [stale], {}), ("alone, force", [stale], {"force": True}),
                          ("with 50 others", [stale] + [sc(3.0 + i) for i in range(50)], {}),
                          ("with 50 others, force", [stale] + [sc(3.0 + i) for i in range(50)], {"force": True}),
                          ("with 50 others, max_members 1", [stale] + [sc(3.0 + i) for i in range(50)], {"max_members": 1})):
        b = C.encode(vs, pol)
        check(code_of(b) == "E_DIGEST", f"stale DIGEST, {name}: the value goes inline unchanged; the reader reports E_DIGEST")
    try:
        C.canon(mems([stale, sc(3.0)]))
        got = "grouped"
    except ValueError:
        got = "refused"
    check(got == "refused", "canon() refuses a member whose DIGEST does not match (no laundering through the API either)")
    good = dict(sc(1.0), digest={"hex": S.digest(sc(1.0))})
    b = C.encode([good] + [sc(3.0 + i) for i in range(50)], {"force": True})
    check(len(C.groups(b)) == 1 and S.same([good] + [sc(3.0 + i) for i in range(50)], C.decode(b))[0], "a matching DIGEST is grouped and derived")
    # reference annotations: expand() keeps an inline VALUE's own record; decode() follows the harness (they are not value content)
    note = rec(T["NOTE"], 1, "ref note".encode())
    grease = rec(0x7D, 1, b"grease")
    defs = xf.enc_message({"t": "DEFS", "defs": [{"t": "REPR", "etype": "f64", "dims": []},
                                                 {"t": "PROV", "origin": "engine-output", "producer": "11" * 16, "op": "x"}]}, [])
    val = rec(T["VALUE"], 1, rec(T["REPR_REF"], 1, uv(0) + note + grease) + rec(T["BOUND"], 1, uv(0) + uv(0) + uv(0)) +
              rec(T["PROV_REF"], 1, uv(0) + note) + rec(T["DATA"], 1, struct.pack("<d", 1.0)))
    st = H2 + defs + val
    check(C.expand(st) == [val], "expand(): an inline VALUE with REPR_REF/PROV_REF is returned byte for byte, its references' children included")
    # the template cache: refused groups leave nothing behind
    C._tcache_commit({})
    before = (len(C._TCACHE), C._TCACHE_SIZE[0])
    for i in range(12):
        big = {"repr": {"etype": "f64", "dims": []}, "bound": W.bound("exact"),
               "prov": {"origin": "engine-output", "producer": "11" * 16, "op": "x", "notes": [f"{i:04d}" + "y" * (1 << 16)]},
               "data": struct.pack("<d", 1.0)}
        g, _ = C.canon(mems([big]))
        nn, _, _, kk = split_group(g)
        code_of(H3 + join_group(nn, 1, bytes(32), kk))
    check((len(C._TCACHE), C._TCACHE_SIZE[0]) == before, f"12 refused groups with distinct 64 KiB templates: template cache unchanged {before}")
    b = C.encode(W.W9(300))
    C.decode(b)
    check(0 < C._TCACHE_SIZE[0] <= C.TCACHE_MAX, f"an accepted stream's templates are cached, bounded by bytes ({C._TCACHE_SIZE[0]:,} <= {C.TCACHE_MAX:,})")


# =========================================================================== 12 ==
def sec12():
    print("== 12. conformance vectors (vectors.json)")
    import vectors as VEC
    import json
    vec = json.load(open(VEC.OUT))
    bad = VEC.check(vec)
    for x in bad:
        print("   FAIL", x)
    check(not bad, f"{len(vec['ru'])} ru and {len(vec['stream'])} stream vectors: {len(bad)} failed")
    for v in vec["ru"]:
        w, _, p = VEC.FMT[v["etype"]]
        M = C.split_abs(int(v["bits"], 16) & ((1 << (w + p)) - 1), C.E_FMT[v["etype"]])
        check(f"{ru_port64(M, v['c'], VEC.MT[v['mtype']]):x}" == v["expect"], f"64-bit port on ru vector {v}")
    print(f"   {len(vec['ru'])} ru vectors also pass the 64-bit port")
    by = {v["id"]: v for v in vec["stream"]}
    same = [by[i]["expansion_sha256"] for i in ("G01", "G02", "G03", "G05", "X02")]
    check(len(set(same)) == 1, "G01, G02 (PLAIN), G03 (POW2 c* + 1), G05 (CONST) and X02 (GREASE): one expansion, whatever the encoding")


if __name__ == "__main__":
    for f in (sec1, sec2, sec3, sec4, sec5, sec6, sec7, sec8, sec9, sec10, sec11, sec12):
        f()
    print(f"\nselftest: {NOK[0]} checks passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
