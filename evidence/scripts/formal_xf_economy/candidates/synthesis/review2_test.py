"""Second adversarial review of candidate 'synthesis': canonical form, arithmetic and resources.

    cd /home/user/sq0 && python3 evidence/scripts/formal_xf_economy/candidates/synthesis/review2_test.py [--quick] [--only R1,R4]

Written by the reviewer, not by the designer. It imports codec.py only as the system under test; every oracle here
is independent of it (own bit-pattern decoding through the hardware float path and float.as_integer_ratio, own
integer rounding, a Fractions binary search over bit patterns, numpy RN-then-bump, own tile walk, own MAGS parser).

Sections
  R1  the integer-only magnitude rule (POW2): E() and RU on every f16 and bf16 bit pattern, random f32/f64 patterns,
      every mtype; codec.candidate() against its DESIGN.md sec 4.2 definition; granule maxima on mixed-exponent blocks;
      an independent POW2 column reader end to end
  R2  integer portability of the reference pseudo-code (codec.ru_scaled) in 64-bit integers
  R3  reader differentials the group root does not see (SEEDS)
  R4  canonical form against extensibility: the admissible mode set (the SYN_POW2 profiles stand in for a new mode)
  R5  second encodings of the same decoded values
  R6  error precedence: DESIGN.md sec 3 against codec.py
  R7  resources: amplification against the stated limit, allocation before validation, retention, overflow probes,
      the unconditional cost of the POW2 canonical check
Every line is PASS (behaves as DESIGN.md claims), FINDING (evidence of a defect or of a claim that does not hold),
LIMIT (a stated limit, measured) or INFO. Exit status 1 iff a FINDING is printed.

Threat model, stated once: the group root is an unkeyed SHA-256 Merkle root. It detects accidental faults and
implementation divergence that changes the core expansion, and lets a party that already holds an authenticated
copy of the root check content against it. It does not detect deliberate modification by anyone who can rewrite
the group and recompute the root.
"""
import gc
import importlib.util
import itertools
import math
import os
import random
import struct
import sys
import time
import tracemalloc
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import codec as C  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402

try:
    import numpy as np  # noqa: E402  (oracle 3 only)
except ImportError:  # pragma: no cover
    np = None

xf, uv, rec, T = C.xf, C.enc_uv, C.enc_record, C.T
QUICK = "--quick" in sys.argv
ONLY = None
if "--only" in sys.argv:
    ONLY = set(sys.argv[sys.argv.index("--only") + 1].split(","))
COUNT = {"PASS": 0, "FINDING": 0, "LIMIT": 0, "INFO": 0}
H3, H2 = C._hello(C.LABEL3), C._hello("draft.2")
P1 = "11" * 16


def say(kind, tag, msg):
    COUNT[kind] += 1
    print(f"{kind:8s}[{tag}] {msg}", flush=True)


def code_of(b, mod=None):
    mod = mod or C
    try:
        mod.decode(b)
        return "accepted"
    except xf.XFError as e:
        return e.code
    except RecursionError:
        return "RecursionError"
    except Exception as e:  # noqa: BLE001
        return f"CRASH {type(e).__name__}: {e}"[:160]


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
    root, p = r[p:p + 32], p + 32
    return n, alg, root, records(r[:be], p)


def join_group(n, root, kids):
    return rec(C.GROUP, 1, uv(n) + uv(1) + root + b"".join(k for _, k in kids))


def body_of(r):
    _, _, bs, be, _ = xf.read_header(r, 0, len(r))
    return r[bs:be]


def mems(vals):
    return [C.member_of(v)[0] for v in vals]


def V(etype, dims, data, bound, op="arith.add", producer="ab" * 16, origin="engine-output", **prov):
    return {"repr": {"etype": etype, "dims": list(dims)}, "bound": bound,
            "prov": {"origin": origin, "producer": producer, "op": op, **prov}, "data": bytes(data)}


def Bd(kind, gran="tensor", mt="f64", eps=(), norm="max", block=None, der="certified", sense="forward", **kw):
    return W.bound(kind, gran, mt, eps, norm, block, der, sense, **kw)


def f64b(*xs):
    return struct.pack(f"<{len(xs)}d", *xs)


def sc(x, eps=None, mt="f64", op="arith.add", prod=P1, **prov):
    return V("f64", [], f64b(x), Bd("abs", "tensor", mt, [abs(x) * 2.0 ** -53] if eps is None else eps), op=op, producer=prod, **prov)


def best_of(fn, k=3):
    ts = []
    for _ in range(k):
        t0 = time.perf_counter()
        fn()
        ts.append(time.perf_counter() - t0)
    return min(ts)


# ==================================================================================== independent oracles ==
# Element formats: (exponent bits, bias, fraction bits). Written from IEEE 754 and SPEC sec 5/6.4, not from codec.py.
FMT = {"f64": (11, 1023, 52), "f32": (8, 127, 23), "f16": (5, 15, 10), "bf16": (8, 127, 7)}
MT_NAME = {1: "f64", 2: "f32", 3: "f16", 4: "e8"}
INF_PAT = {mt: ((1 << FMT[MT_NAME[mt]][0]) - 1) << FMT[MT_NAME[mt]][2] for mt in (1, 2, 3)}
INF_PAT[4] = 255


def hw_value(u, et):
    """Element bit pattern -> Python float through the hardware conversion path (exact: every format widens exactly)."""
    if et == "f64":
        return struct.unpack("<d", struct.pack("<Q", u))[0]
    if et == "f32":
        return struct.unpack("<f", struct.pack("<I", u))[0]
    if et == "f16":
        return struct.unpack("<e", struct.pack("<H", u))[0]
    return struct.unpack("<f", struct.pack("<I", u << 16))[0]          # bf16 = the top half of binary32


def my_E(u, et):
    """|x| of one element as an exact dyadic (mant, exp), or None for inf/NaN: hardware float + as_integer_ratio."""
    x = hw_value(u, et)
    if math.isnan(x) or math.isinf(x):
        return None
    num, den = abs(x).as_integer_ratio()
    return (num, -(den.bit_length() - 1))


def my_ru(M, c, mt):
    """RU_mt(2^c * mant * 2^exp) as a bit pattern. One formula for normal and subnormal results: with quantum
    exponent Q = max(floor(log2 v), emin) - p and q = ceil(v / 2^Q), the pattern is q + ((Q - Qmin) << p), because
    IEEE patterns of non-negative numbers are consecutive integers. Not derived from codec.ru_scaled."""
    if M is None:
        return INF_PAT[mt]
    mant, ex = M
    if mant == 0:
        return 0
    e = ex + c
    E0 = mant.bit_length() - 1 + e                       # floor(log2 v)
    if mt == 4:                                          # SPEC sec 6.4: k = ceil(log2 v) + 127, clamped to 1..255
        k = E0 + (mant & (mant - 1) != 0) + 127
        return 1 if k < 1 else (255 if k > 254 else k)
    w, bias, p = FMT[MT_NAME[mt]]
    emin, emax = 1 - bias, (1 << w) - 2 - bias
    if E0 > emax:
        return INF_PAT[mt]
    Q = max(E0, emin) - p
    sh = e - Q
    q = mant << sh if sh >= 0 else -((-mant) >> -sh)     # exact ceiling division by 2^-sh
    pat = q + ((Q - (emin - p)) << p)
    return min(pat, INF_PAT[mt])


def pat_value(P, mt):
    """Exact value of a non-negative magnitude bit pattern (Fraction, or math.inf)."""
    if mt == 4:
        return Fraction(0) if P == 0 else (math.inf if P == 255 else Fraction(2) ** (P - 127))
    w, bias, p = FMT[MT_NAME[mt]]
    e, f = P >> p, P & ((1 << p) - 1)
    if e == (1 << w) - 1:
        return math.inf
    if e == 0:
        return Fraction(f) * Fraction(2) ** (1 - bias - p)
    return Fraction(f + (1 << p)) * Fraction(2) ** (e - bias - p)


def frac_ru(M, c, mt):
    """Oracle 2: the least bit pattern whose value is >= the exact real, by binary search over patterns (SPEC 6.4 RU)."""
    if M is None:
        return INF_PAT[mt]
    v = Fraction(M[0]) * Fraction(2) ** (M[1] + c)
    if v == 0:
        return 0
    lo, hi = 0, INF_PAT[mt]                              # value(hi) = +inf >= v
    while lo < hi:
        mid = (lo + hi) // 2
        pv = pat_value(mid, mt)
        if pv != math.inf and pv < v:
            lo = mid + 1
        else:
            hi = mid
    if mt == 4 and lo == 0:
        return 1                                          # SPEC: a positive magnitude <= 2^-126 is k = 1
    return lo


def np_ru_vec(mants, e, mt):
    """Oracle 3 (vectorised, hardware): RN into the mtype with numpy, then one step up if RN fell below. Valid only
    where mant*2^e is exact in binary64 (checked by the caller)."""
    v = np.ldexp(np.asarray(mants, dtype=np.float64), e)
    dt = {1: np.float64, 2: np.float32, 3: np.float16}[mt]
    with np.errstate(over="ignore"):
        r = v.astype(dt)
    back = r.astype(np.float64)
    with np.errstate(over="ignore"):
        r = np.where(back < v, np.nextafter(r, dt(np.inf)), r)
    ut = {1: np.uint64, 2: np.uint32, 3: np.uint16}[mt]
    return r.view(ut).astype(np.int64) if mt != 1 else r.view(np.uint64)


# ==================================================================================== R1 ==
def section_R1():
    print("\n== R1. the integer-only magnitude rule against independent oracles", flush=True)
    # (a) E(): every f16 and bf16 bit pattern, both signs, NaN payloads, infinities, subnormals, zeros
    for et in ("f16", "bf16"):
        w, bias, p = FMT[et]
        amask = (1 << (w + p)) - 1
        bad = 0
        for u in range(1 << 16):
            a = u & amask
            top = ((1 << w) - 1) << p
            theirs = None if (a & top) == top else C.split_abs(a, C.E_FMT[et])
            mine = my_E(u, et)
            if (theirs is None) != (mine is None) or (mine is not None and
                                                      Fraction(theirs[0]) * Fraction(2) ** theirs[1] != Fraction(mine[0]) * Fraction(2) ** mine[1]):
                bad += 1
        say("PASS" if bad == 0 else "FINDING", "R1a E() exhaustive",
            f"{et}: all 65,536 bit patterns (both signs, 2,046 NaN payloads, +-inf, 2,046 subnormals, +-0): {bad} disagreements "
            "between codec.split_abs and the hardware widening + as_integer_ratio")
    rng = random.Random(20261202)
    for et in ("f32", "f64"):
        bits = 32 if et == "f32" else 64
        w, bias, p = FMT[et]
        amask = (1 << (w + p)) - 1
        top = ((1 << w) - 1) << p
        N = 20000 if QUICK else 200000
        bad = 0
        for i in range(N):
            r = rng.random()
            if r < 0.1:
                u = rng.getrandbits(p) | (rng.getrandbits(1) << (bits - 1))                  # subnormal or zero
            elif r < 0.15:
                u = top | rng.getrandbits(p) | (rng.getrandbits(1) << (bits - 1))            # inf / NaN payloads
            else:
                u = rng.getrandbits(bits)
            a = u & amask
            theirs = None if (a & top) == top else C.split_abs(a, C.E_FMT[et])
            mine = my_E(u, et)
            if (theirs is None) != (mine is None) or (mine is not None and
                                                      Fraction(theirs[0]) * Fraction(2) ** theirs[1] != Fraction(mine[0]) * Fraction(2) ** mine[1]):
                bad += 1
        say("PASS" if bad == 0 else "FINDING", "R1a E() random", f"{et}: {N:,} random bit patterns (10% subnormal/zero, 5% inf/NaN): {bad} disagreements")

    # (b) RU: every f16 significand (1..2047: covers all 63,486 non-zero finite f16 patterns up to the exponent shift that
    # ru_scaled depends on) x every effective exponent e' = exp + c in the window where the result is not constant,
    # into every mtype. Outside the window the result is constant (+inf above, the least positive pattern below):
    # checked at 64 random points per side over the whole |c| <= 4096 range.
    win = {1: (-1074 - 14, 1025), 2: (-149 - 14, 129), 3: (-24 - 14, 17), 4: (-126 - 14, 129)}
    mants = list(range(1, 2048)) if not QUICK else list(range(1, 2048, 7))
    tot = bad = bad3 = n3 = 0
    first = None
    t0 = time.perf_counter()
    for mt in (4, 3, 2, 1):
        lo, hi = win[mt]
        for e in range(lo, hi + 1):
            theirs = [C.ru_scaled((m, e), 0, mt) for m in mants]
            mine = [my_ru((m, e), 0, mt) for m in mants]
            tot += len(mants)
            for m, a, b in zip(mants, theirs, mine):
                if a != b:
                    bad += 1
                    first = first or (m, e, mt, a, b)
            if np is not None and mt != 4 and -1022 <= e <= 1012:                              # m*2^e exact in binary64
                o3 = np_ru_vec(mants, e, mt)
                n3 += len(mants)
                bad3 += int(sum(1 for a, b in zip(theirs, o3.tolist()) if a != int(b)))
        for side in (-1, 1):
            for _ in range(64):
                e = rng.randint(-4096 - 1074, lo - 1) if side < 0 else rng.randint(hi + 1, 4096 + 1023)
                m = rng.choice(mants)
                a, b = C.ru_scaled((m, e), 0, mt), my_ru((m, e), 0, mt)
                want = (1 if side < 0 else INF_PAT[mt])
                tot += 1
                if not a == b == want:
                    bad += 1
                    first = first or (m, e, mt, a, b)
    say("PASS" if bad == 0 else "FINDING", "R1b RU exhaustive f16 significands",
        f"{tot:,} evaluations (every f16 significand x every non-constant effective exponent, 4 mtypes, plus 512 points of the "
        f"constant tails out to |c| = 4096): {bad} disagreements between codec.ru_scaled and the independent formula"
        + (f"; first {first}" if first else "") + f" ({time.perf_counter() - t0:.0f} s)")
    if np is not None:
        say("PASS" if bad3 == 0 else "FINDING", "R1b RU numpy oracle",
            f"{n3:,} of them exact in binary64, against numpy RN-then-bump (hardware rounding): {bad3} disagreements")
    # random f32/f64 element maxima, random c over the whole admissible range and near the transitions; Fractions oracle on a subset
    N = 20000 if QUICK else 120000
    bad = bad2 = n2 = 0
    first = None
    for i in range(N):
        et = rng.choice(["f32", "f64", "bf16", "f16"])
        bits = {"f64": 64, "f32": 32, "f16": 16, "bf16": 16}[et]
        u = rng.getrandbits(bits)
        if rng.random() < 0.15:
            u &= (1 << FMT[et][2]) - 1                                                        # subnormal
        M = my_E(u, et)
        mt = rng.choice([1, 2, 3, 4])
        if rng.random() < 0.5:
            c = rng.randint(-C.MAX_C, C.MAX_C)
        else:                                                                                 # aim at the mtype's edges
            w, bias, p = FMT[MT_NAME[mt]] if mt != 4 else (8, 127, 0)
            tgt = rng.choice([1 - bias - p, 1 - bias, (1 << w) - 2 - bias, 0])
            c = tgt - (M[0].bit_length() - 1 + M[1]) + rng.randint(-3, 3) if M and M[0] else rng.randint(-60, 60)
            c = max(-C.MAX_C, min(C.MAX_C, c))
        a = C.ru_scaled(C.split_abs(u & ((1 << (bits - 1)) - 1), C.E_FMT[et]) if M is not None else None, c, mt)
        b = my_ru(M, c, mt)
        if a != b:
            bad += 1
            first = first or (et, hex(u), c, mt, a, b)
        if i % 12 == 0:
            n2 += 1
            if frac_ru(M, c, mt) != b:
                bad2 += 1
    say("PASS" if bad == 0 else "FINDING", "R1b RU random f16/bf16/f32/f64",
        f"{N:,} random (element pattern, c, mtype), half aimed at the subnormal, least-normal and overflow edges: {bad} disagreements"
        + (f"; first {first}" if first else ""))
    say("PASS" if bad2 == 0 else "FINDING", "R1b RU Fractions oracle",
        f"{n2:,} of them against a Fractions binary search over bit patterns: {bad2} disagreements with the independent formula")

    # (c) candidate(): DESIGN.md sec 4.2 says c_g is the smaller of d-1 and d (d = floor log2 u - floor log2 M) with
    # RU(2^c M) = u, if either matches, and that these two are the only possible unclamped matches.
    N = 20000 if QUICK else 100000
    bad = other = clamped_other = 0
    first = None
    for i in range(N):
        et = rng.choice(["f32", "f64", "bf16", "f16"])
        bits = {"f64": 64, "f32": 32, "f16": 16, "bf16": 16}[et]
        u = rng.getrandbits(bits - 1)
        if rng.random() < 0.2:
            u &= (1 << FMT[et][2]) - 1
        M = my_E(u, et)
        if M is None or M[0] == 0:
            continue
        mt = rng.choice([1, 2, 3, 4])
        r = rng.random()
        if r < 0.6:
            mag = my_ru(M, rng.randint(-80, 20) if rng.random() < 0.8 else rng.randint(-1200, 1200), mt)
        elif r < 0.8:
            mag = max(1, my_ru(M, rng.randint(-60, 10), mt) + rng.choice([-1, 1]))
        else:
            mag = rng.randint(1, INF_PAT[mt] - 1)
        if mag == 0 or mag >= INF_PAT[mt]:
            continue
        mm = (1, mag - 127) if mt == 4 else my_E(mag, MT_NAME[mt])
        d = (mm[0].bit_length() - 1 + mm[1]) - (M[0].bit_length() - 1 + M[1])
        want = next((c for c in (d - 1, d) if my_ru(M, c, mt) == mag), None)
        got = C.candidate(C.split_abs(u, C.E_FMT[et]), mag, mt)
        if got != want:
            bad += 1
            first = first or (et, hex(u), mt, mag, got, want)
        for c in range(d - 6, d + 5):
            if c not in (d - 1, d) and my_ru(M, c, mt) == mag:
                least = 1
                if mag == least:
                    clamped_other += 1
                else:
                    other += 1
                break
    say("PASS" if bad == 0 else "FINDING", "R1c candidate() vs its definition",
        f"{N:,} random (M, u, mtype): {bad} disagreements" + (f"; first {first}" if first else ""))
    say("PASS" if other == 0 else "FINDING", "R1c only d-1 and d match",
        f"other matching offsets in [d-6, d+4]: {other} unclamped, {clamped_other} at the least positive pattern (clamped, as DESIGN says)")

    # (d) granule maxima on mixed-exponent blocks: own tile walk (nested ranges per tile), own E()
    N = 300 if QUICK else 1500
    bad = 0
    for i in range(N):
        et = rng.choice(["f16", "bf16", "f32", "f64"])
        rank = rng.randint(0, 3)
        dims = [rng.randint(0, 5) for _ in range(rank)]
        gran = rng.choice(["element", "tensor", "block"])
        blk = [rng.randint(1, 4) for _ in range(rank)]
        n = 1
        for d in dims:
            n *= d
        bits = {"f64": 64, "f32": 32, "f16": 16, "bf16": 16}[et]
        us = []
        for _ in range(n):
            r = rng.random()
            w, bias, p = FMT[et]
            if r < 0.25:
                us.append(rng.getrandbits(p) | (rng.getrandbits(1) << (bits - 1)))         # subnormal / zero, either sign
            elif r < 0.3:
                us.append((((1 << w) - 1) << p) | rng.getrandbits(p) | (rng.getrandbits(1) << (bits - 1)))
            elif r < 0.35:
                us.append(rng.getrandbits(1) << (bits - 1))                                   # +-0
            else:
                us.append(rng.getrandbits(bits))
        data = struct.pack(f"<{n}{ {'f64': 'Q', 'f32': 'I', 'f16': 'H', 'bf16': 'H'}[et]}", *us)
        rt = C.parse_template(T["REPR"], xf.enc_repr({"t": "REPR", "etype": et, "dims": dims}))
        bd = {"t": "BOUND", "kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": gran, "mtype": "e8", "eps": []}
        if gran == "block":
            bd["block"] = blk
        bt = C.parse_template(T["BOUND"], xf.enc_bound(bd))
        theirs = C.granule_maxima(rt, bt, data)
        # own walk
        if gran == "element":
            tiles = [[i] for i in range(n)]
        elif gran == "tensor":
            tiles = [list(range(n))]
        else:
            tg = [-(-d // b) if d else 0 for d, b in zip(dims, blk)]
            tiles = []
            strides = [1] * rank
            for k in range(rank - 2, -1, -1):
                strides[k] = strides[k + 1] * dims[k + 1]

            for ti in itertools.product(*[range(g) for g in tg]):
                els = []
                for idx in itertools.product(*[range(t * b, min((t + 1) * b, d)) for t, b, d in zip(ti, blk, dims)]):
                    els.append(sum(a * s for a, s in zip(idx, strides)))
                tiles.append(els)
        mine = []
        for tl in tiles:
            Es = [my_E(us[k], et) for k in tl]
            if any(x is None for x in Es):
                mine.append(None)
            elif not Es:
                mine.append(Fraction(0))
            else:
                mine.append(max(Fraction(m) * Fraction(2) ** e for m, e in Es))
        th = [None if x is None else Fraction(x[0]) * Fraction(2) ** x[1] for x in theirs]
        if th != mine:
            bad += 1
    say("PASS" if bad == 0 else "FINDING", "R1d granule maxima",
        f"{N:,} random tensors (rank 0-3, zero dims, element/tensor/block, 25% subnormal, 5% NaN/inf, signed zeros): "
        f"{bad} disagreements with a tile-by-tile walk (uncertainty.md sec 2: tiles row-major)")

    # (e) end to end: groups whose magnitudes have the POW2 shape (plus perturbations); an independent reader parses the
    # MAGS POW2 body and recomputes every magnitude with my_E / my_ru; it must reproduce the source magnitudes exactly.
    N = 40 if QUICK else 160
    bad = used = total_g = 0
    for i in range(N):
        et = rng.choice(["f16", "bf16", "f32", "f64"])
        mt = rng.choice([1, 2, 3, 4])
        gran = rng.choice(["element", "block", "tensor"])
        k = rng.choice([-53, -24, -11, -3, 0, 5, -150, -1100]) if mt != 4 else rng.choice([-24, -6, 0, -140, 100])
        vals = []
        for j in range(rng.randint(2, 6)):
            dims = [rng.randint(1, 6), rng.randint(1, 6)]
            n = dims[0] * dims[1]
            bits = {"f64": 64, "f32": 32, "f16": 16, "bf16": 16}[et]
            w, bias, p = FMT[et]
            us = []
            for _ in range(n):
                r = rng.random()
                if r < 0.25:
                    us.append(rng.getrandbits(p) | (rng.getrandbits(1) << (bits - 1)))
                elif r < 0.28:
                    us.append((((1 << w) - 1) << p) | rng.getrandbits(p))
                else:
                    us.append(rng.getrandbits(bits))
            data = struct.pack(f"<{n}{ {'f64': 'Q', 'f32': 'I', 'f16': 'H', 'bf16': 'H'}[et]}", *us)
            blk = [rng.randint(1, 3), rng.randint(1, 3)]
            rt = C.parse_template(T["REPR"], xf.enc_repr({"t": "REPR", "etype": et, "dims": dims}))
            bdd = {"t": "BOUND", "kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": gran,
                   "mtype": MT_NAME[mt], "eps": []}
            if gran == "block":
                bdd["block"] = blk
            bt = C.parse_template(T["BOUND"], xf.enc_bound(bdd))
            Ms = C.granule_maxima(rt, bt, data)
            pats = [my_ru(None if M is None else M, k, mt) for M in Ms]
            pats = [rng.randint(0, INF_PAT[mt] - 1) if rng.random() < 0.06 else x for x in pats]
            pats = [x if mt == 4 or C.mag_ok(x, mt) else 0 for x in pats]
            eps = [C.mags_diag(x.to_bytes(C.MSIZE[mt], "little"), mt, 1)[0] for x in pats]
            bound = Bd("abs", gran, MT_NAME[mt], eps, block=blk if gran == "block" else None)
            vals.append(V(et, dims, data, bound))
        try:
            enc = C.encode(vals, {"force": True})
        except Exception as e:  # noqa: BLE001
            bad += 1
            say("FINDING", "R1e encode", f"encoder crash {e!r}")
            continue
        if not S.same(vals, C.decode(enc))[0]:
            bad += 1
            continue
        for t, r in records(enc):
            if t != C.GROUP:
                continue
            n_, _, _, kids = split_group(r)
            bts = [C.parse_template(T["BOUND"], k) for tk, k in kids if tk == T["BOUND"]]
            for tk, k in kids:
                if tk != C.MAGS:
                    continue
                b = body_of(k)
                ti, p_ = xf.dec_uv(b, 0, len(b))
                a, p_ = xf.dec_uv(b, p_, len(b))
                mode, p_ = xf.dec_uv(b, p_, len(b))
                if mode != C.POW2M:
                    continue
                used += 1
                zc, p_ = xf.dec_uv(b, p_, len(b))
                c = (zc >> 1) if not zc & 1 else -((zc + 1) >> 1)
                kx, p_ = xf.dec_uv(b, p_, len(b))
                ms = C.MSIZE[bts[ti].mt]
                exc, nxt = {}, 0
                for _ in range(kx):
                    gap, p_ = xf.dec_uv(b, p_, len(b))
                    exc[nxt + gap] = int.from_bytes(b[p_:p_ + ms], "little")
                    p_ += ms
                    nxt = nxt + gap + 1
                # the members using template ti, in order, and their own maxima
                src = [v for v in vals if C.member_of(v)[0].bt.raw == bts[ti].raw]
                mine, want = [], []
                for v in src:
                    m = C.member_of(v)[0]
                    elsz = {"f64": 8, "f32": 4, "f16": 2, "bf16": 2}[et]
                    us = [int.from_bytes(m.data[q:q + elsz], "little") for q in range(0, len(m.data), elsz)]
                    # own tile walk again (row-major tiles), own E()
                    d0, d1 = v["repr"]["dims"]
                    if gran == "element":
                        tl = [[q] for q in range(d0 * d1)]
                    elif gran == "tensor":
                        tl = [list(range(d0 * d1))]
                    else:
                        b0, b1 = v["bound"]["block"]
                        tl = [[r0 * d1 + c0 for r0 in range(t0 * b0, min(t0 * b0 + b0, d0)) for c0 in range(t1 * b1, min(t1 * b1 + b1, d1))]
                              for t0 in range(-(-d0 // b0)) for t1 in range(-(-d1 // b1))]
                    for tt in tl:
                        Es = [my_E(us[q], et) for q in tt]
                        M = None if any(x is None for x in Es) else max(Es, key=lambda x: Fraction(x[0]) * Fraction(2) ** x[1])
                        mine.append(my_ru(M, c, bts[ti].mt))
                    want.extend(int.from_bytes(m.mags[0][q:q + ms], "little") for q in range(0, len(m.mags[0]), ms))
                for q, x in exc.items():
                    mine[q] = x
                total_g += len(want)
                if mine != want:
                    bad += 1
    say("PASS" if bad == 0 and used > 0 else "FINDING", "R1e independent POW2 reader",
        f"{N} random groups (f16/bf16/f32/f64 elements with subnormals, NaN payloads and inf; element/block/tensor; 4 mtypes; "
        f"6% perturbed magnitudes): {used} POW2 columns, {total_g:,} granules re-derived by an independent reader: {bad} groups differ")


# ==================================================================================== R2 ==
def ru_u64(M, c, mt, shift_semantics="x86"):
    """codec.ru_scaled ported line by line to 64-bit integers, as a C, Java or Rust (release) reader would write it.
    Shift counts are reduced modulo 64 (x86 SHL/SHR, Java long shifts, Rust release builds; in C the shift is
    undefined behaviour and x86 compilers emit the masking instruction). 'go' makes a shift by >= 64 give 0."""
    MASK = (1 << 64) - 1

    def shr(x, s):
        if shift_semantics == "go":
            return 0 if s >= 64 else x >> s
        return x >> (s & 63)

    def shl(x, s):
        if shift_semantics == "go":
            return 0 if s >= 64 else (x << s) & MASK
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
    if s > 0:
        q = shr(mant, s)
        if mant & ((shl(1, s) - 1) & MASK):
            q += 1
    else:
        q = shl(mant, -s)
    return q & ((1 << (8 * C.MSIZE[mt])) - 1)          # stored into the mtype's uint (uint32_t for f32, ...)


def section_R2():
    print("\n== R2. integer portability: the reference pseudo-code in 64-bit integers", flush=True)
    rng = random.Random(7)
    cases = bad = bad_go = wide = 0
    first = None
    for _ in range(20000 if QUICK else 100000):
        et = rng.choice(["f64", "f32", "f16", "bf16"])
        bits = {"f64": 64, "f32": 32, "f16": 16, "bf16": 16}[et]
        u = rng.getrandbits(bits - 1)
        M = C.split_abs(u, C.E_FMT[et]) if (u >> FMT[et][2]) != (1 << FMT[et][0]) - 1 else None
        mt = rng.choice([1, 2, 3])
        c = rng.randint(-C.MAX_C, C.MAX_C) if rng.random() < 0.5 else rng.randint(-1200, 40)
        ref = C.ru_scaled(M, c, mt)
        cases += 1
        if M and M[0]:
            w, bias, p = C.MT_FMT[mt]
            s = (1 - bias - p) - (M[1] + c)
            wide += s >= 64 and (M[0].bit_length() - 1 + M[1] + c) < 1 - bias
        x = ru_u64(M, c, mt)
        if x != ref:
            bad += 1
            first = first or (et, hex(u), c, mt, ref, x)
        if ru_u64(M, c, mt, "go") != ref:
            bad_go += 1
    # one concrete, realistic case: f64 element 1e-100, f32 magnitudes, c = -24 (a 2^-24 relative bound)
    u = struct.unpack("<Q", struct.pack("<d", 1e-100))[0]
    M = C.split_abs(u, C.E_FMT["f64"])
    ref, x86 = C.ru_scaled(M, -24, 2), ru_u64(M, -24, 2)
    say("FINDING" if bad else "PASS", "R2 shift width",
        f"{cases:,} random (element, c, f mtype): a 64-bit port with masked shifts (x86/Java/Rust-release; UB in C) differs from "
        f"codec.ru_scaled on {bad:,} ({wide:,} cases reach the subnormal branch with a shift >= 64). Example: f64 element 1e-100, "
        f"mtype f32, c = -24: reference pattern {ref} ({float(pat_value(ref, 2)):.3g}), 64-bit port {x86} "
        f"({'sign bit set, a negative magnitude' if x86 >> 31 else (f'{float(pat_value(x86, 2)):.3g}' if x86 < INF_PAT[2] else 'inf or NaN')}, "
        f"after truncation to the uint32 it is stored in). With Go semantics (shift >= 64 gives 0) it differs on {bad_go}. "
        "DESIGN.md sec 2.4 gives ru_scaled as the reference pseudo-code and does not bound the shift (s = emin - p - e reaches "
        "5,146: f64 subnormal element, c = -4096, f16 mtype). A conforming writer and such a reader then disagree: E_DIGEST (interoperability failure), and a writer with "
        "the same port emits groups every conforming reader refuses")
    # end to end: 14 ordinary f64 elements and 2 near 1e-100, f32 element bounds RU_f32(2^-24 |x|): c* = -24 is set by the
    # ordinary elements, and the tiny ones (whose bound is the least subnormal) are evaluated at c* with a shift of 260
    rr = random.Random(11)
    xs = [rr.uniform(0.5, 4.0) for _ in range(14)] + [2.5e-100, 7e-101]
    vals = [V("f64", [16], f64b(*xs), Bd("abs", "element", "f32", [float(pat_value(my_ru(my_E(struct.unpack("<Q", struct.pack("<d", x))[0], "f64"), -24, 2), 2)) for x in xs]))]
    good = C.encode(vals, {"force": True})
    port = load_codec("all")
    port.ru_scaled = lambda M, c, mt: ru_u64(M, c, mt)
    modes = [C.MODE_NAME[body_of(k)[2]] for t, r in records(good) if t == C.GROUP for tt, k in split_group(r)[3] if tt == C.MAGS]
    try:
        bad_enc = port.encode(vals, {"force": True})
        w2c = code_of(bad_enc)
    except Exception as e:  # noqa: BLE001
        w2c = f"port writer crashed: {type(e).__name__}"
    say("FINDING" if code_of(good) == "accepted" and code_of(good, port) != "accepted" else "PASS", "R2 end to end",
        f"14 ordinary f64 elements and 2 near 1e-100, f32 element bounds RU(2^-24|x|) (MAGS mode {modes}): conforming reader {code_of(good)}, "
        f"64-bit-port reader {code_of(good, port)}; a writer with the port, read by codec.py: {w2c}. The root turns the divergence "
        "into a refusal, not a wrong bound (the root's accidental-fault function; it is no defence against a writer that lies)")


# ==================================================================================== R3 ==
def _seeds_group(vals, seeds_body_bytes):
    """The canonical group of vals with its SEEDS record replaced by one of the given body, and the root recomputed the
    way every reader computes it (H_I covers the SEEDS bytes; the leaves exclude seeds)."""
    ms = mems(vals)
    n, _, _, kids = split_group(C.canon(ms)[0])
    kids = [k for k in kids if k[0] != C.SEEDS] + [(C.SEEDS, rec(C.SEEDS, 1, seeds_body_bytes))]
    kids.sort(key=lambda x: x[0])
    root = C.group_root(ms, [k for t, k in kids if t & 1])
    return H3 + join_group(n, root, kids), root


def load_codec(profile):
    """A separate instance of codec.py under SYN_POW2=profile (the switch is read at import)."""
    old = os.environ.get("SYN_POW2")
    os.environ["SYN_POW2"] = profile
    try:
        spec = importlib.util.spec_from_file_location(f"codec_{profile}", os.path.join(HERE, "codec.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        if old is None:
            del os.environ["SYN_POW2"]
        else:
            os.environ["SYN_POW2"] = old
    return mod


def seeds_body_counter_first(seeds):
    """A near-miss of DESIGN.md sec 4.2 step 5: the counter form is tested before the constant form. It differs from
    codec.seeds_body only for a group with one seeded member (a one-element sequence 'counts up')."""
    if all(s is None for s in seeds):
        return None
    if all(s is not None for s in seeds):
        w = len(seeds[0])
        if 1 <= w <= 32 and all(len(s) == w for s in seeds):
            mod, s0 = 1 << (8 * w), int.from_bytes(seeds[0], "big")
            if all(int.from_bytes(s, "big") == (s0 + j) % mod for j, s in enumerate(seeds)):
                return uv(1) + uv(w) + seeds[0]
        if all(s == seeds[0] for s in seeds):
            return uv(2) + uv(len(seeds[0])) + seeds[0]
    return uv(0) + b"".join(uv(0) if s is None else uv(len(s) + 1) + s for s in seeds)


def counter_u64(start, n):
    """Form-1 seeds as a reader computes them when it keeps the counter in a uint64 (low 8 bytes; high bytes copied)."""
    w = len(start)
    hi, lo = start[:max(0, w - 8)], int.from_bytes(start[-8:], "big")
    return [hi + ((lo + j) % (1 << 64)).to_bytes(min(w, 8), "big") for j in range(n)]


def seeds_body_u64(seeds):
    """codec.seeds_body with the counter test done the same uint64 way (so such a reader finds its own seeds canonical)."""
    if all(s is None for s in seeds) or not all(s is not None for s in seeds):
        return _SEEDS_BODY(seeds)
    if all(s == seeds[0] for s in seeds):
        return uv(2) + uv(len(seeds[0])) + seeds[0]
    w = len(seeds[0])
    if len(seeds) >= 2 and 1 <= w <= 32 and all(len(s) == w for s in seeds) and counter_u64(seeds[0], len(seeds)) == list(seeds):
        return uv(1) + uv(w) + seeds[0]
    return uv(0) + b"".join(uv(0) if s is None else uv(len(s) + 1) + s for s in seeds)


_SEEDS_BODY = C.seeds_body


def section_R3():
    print("\n== R3. reader differentials outside the root: SEEDS", flush=True)
    # (a) a writer whose canonical SEEDS form tests the counter form first (a one-seed sequence 'counts up')
    vals = [sc(1.0, seed="05")]
    try:
        C.seeds_body = seeds_body_counter_first
        b = C.encode(vals, {"force": True})
        alt_vals = C.decode(b)
        alt_root = C.groups(b)[0]["root"]
        alt_exp = C.expand(b)
    finally:
        C.seeds_body = _SEEDS_BODY
    conf_vals = C.decode(b)
    conf_root = C.groups(b)[0]["root"]
    conf_exp = C.expand(b)
    sk = [r for t, r in split_group(records(b)[1][1])[3] if t == C.SEEDS]
    lost = alt_vals[0]["prov"].get("seed") == "05" and "seed" not in conf_vals[0]["prov"]
    say("FINDING" if lost and alt_root == conf_root else "PASS", "R3a SEEDS form order",
        f"one value with seed 05, written by an implementation that tests the counter form before the constant form: GROUP bytes "
        f"{records(b)[1][1].hex()} (SEEDS record {sk[0].hex() if sk else None}). That implementation reads it back with seed "
        f"{alt_vals[0]['prov'].get('seed')}; codec.py (conforming) accepts it, skips SEEDS under rule 8 and returns no seed: "
        f"the producer's seed is lost with no error. Roots: {alt_root[:16]}... and {conf_root[:16]}... (equal: {alt_root == conf_root}); "
        f"expansions {len(alt_exp[0])} B vs {len(conf_exp[0])} B. The root covers SEEDS as bytes and K_j excludes seeds, so the "
        "divergence is silent. Contrast POW2, where the same kind of divergence is E_DIGEST (DESIGN.md sec 2.4); DESIGN.md sec 8 "
        "'any remaining divergence ... changes the root' does not hold for SEEDS")
    # (b) form 1, w = 9, start 00 ff..ff (8 bytes): the counter carries across the 64-bit boundary
    vals2 = [sc(1.0, seed="00" + "ff" * 8), sc(2.0, seed="01" + "00" * 8)]
    b2 = C.encode(vals2, {"force": True})
    g2 = records(b2)[1][1]
    sk2 = [r for t, r in split_group(g2)[3] if t == C.SEEDS][0]
    conf = [v["prov"].get("seed") for v in C.decode(b2)]
    ms = [m for k, m, _ in C.walk(b2) if k == "value"]
    u64 = counter_u64(bytes.fromhex(conf[0]), 2)
    ms_u64 = [C.Mem(m.rt, m.bt, m.pt, m.xt, m.data, m.mags, m.inputs, s) for m, s in zip(ms, u64)]
    retained = []
    try:
        C.seeds_body = seeds_body_u64
        re_enc, _ = C.canon(ms_u64, retained, bytes.fromhex(C.groups(b2)[0]["root"]))
    finally:
        C.seeds_body = _SEEDS_BODY
    same_root = C.group_root(ms_u64, [sk2]) == C.group_root(ms, [sk2])
    say("FINDING" if same_root and re_enc == g2 and [s.hex() for s in u64] != conf else "PASS", "R3b SEEDS counter width",
        f"SEEDS {sk2.hex()} (form 1, w = 9): conforming seeds {conf}; a reader that keeps the counter in a uint64 derives "
        f"{[s.hex() for s in u64]}, its own canonical re-encoding reproduces the GROUP byte for byte ({re_enc == g2}) and its root "
        f"equals the conforming one ({same_root}): accepted by both with different seeds. Counters are up to 256-bit (w <= 32); "
        "DESIGN.md sec 7 'overflow safety' does not cover this arithmetic and no vector pins it")
    say("INFO", "R3c fix", "make a v1 SEEDS that fails any check E_NONCANONICAL/E_DOMAIN for the group (every v1 reader knows it), "
        "or cover the seeds of known v1 columns inside the leaves and keep the by-bytes rule for future safe-to-ignore columns; "
        "add form-1 vectors at w = 8, 9 and 32 with carries, and an n = 1 vector")


# ==================================================================================== R4 ==
def section_R4():
    print("\n== R4. canonical form against extensibility: the admissible mode set", flush=True)
    mods = {p: load_codec(p) for p in ("all", "e8", "off")}
    vals = W.W1(200) + W.W4(200)
    enc = {p: m.encode(vals) for p, m in mods.items()}
    grid = {(w, r): code_of(enc[w], mods[r]) for w in mods for r in mods}
    cells = "; ".join(f"written {w} / read {r}: {grid[(w, r)]}" for w in mods for r in mods if w != r)
    broken = sum(1 for (w, r), g in grid.items() if w != r and g != "accepted")
    say("FINDING" if broken else "PASS", "R4 mode set",
        f"W1(200)+W4(200) written and read under each POW2 profile: {cells}. A reader whose admissible mode set is larger than "
        "the writer's rejects the writer's groups as E_NONCANONICAL (the shortest-mode rule now picks the new mode); a smaller set "
        "gives E_DOMAIN. So any change to the set of MAGS modes inside GROUP v1 (S-O3 restricting POW2, S-O6 an entropy-coded mode, "
        "or DESIGN.md sec 9's 'new ... modes ... are new ... codes') makes every archived v1 group that could have used the new mode "
        "unreadable by the new reader, against SPEC sec 9 archival readability. The profile switch is this hazard in miniature")


# ==================================================================================== R5 ==
def section_R5():
    print("\n== R5. second encodings of the same decoded values", flush=True)
    vals = [sc(1.0), sc(2.0), sc(3.0, op="arith.mul")]
    ms = mems(vals)
    n, _, root, kids = split_group(C.canon(ms)[0])
    base = H3 + join_group(n, root, kids)
    alts = {}
    # a GREASE-like unknown safe-to-ignore child (type 0x7D: id 31, ignorable, not copy-safe) with free bytes
    for name, extra in (("unknown safe-to-ignore child 0x7D", rec(0x7D, 1, b"covert payload 0123456789")),
                        ("SEEDS with an unknown form (skipped, rule 8)", rec(C.SEEDS, 1, uv(9) + b"covert payload")),
                        ("SEEDS non-canonical: form 0 of seeds 05, 06, 07 (counter form applies; skipped)",
                         rec(C.SEEDS, 1, uv(0) + uv(2) + b"\x05" + uv(2) + b"\x06" + uv(2) + b"\x07")),
                        ("a NOTE child of GROUP (known, not allowed there, safe-to-ignore)", rec(T["NOTE"], 1, b"covert")),
                        ("SEEDS version 2", rec(C.SEEDS, 2, b"anything at all"))):
        ks = sorted(kids + [(records(extra)[0][0], extra)], key=lambda x: x[0])
        r2 = C.group_root(ms, [k for t, k in ks if t & 1])
        alts[name] = H3 + join_group(n, r2, ks)
    d0 = C.decode(base)
    same = {k: (code_of(b), S.same(d0, C.decode(b))[0] if code_of(b) == "accepted" else None,
                S.same(d0, C.decode(C.encode(C.decode(b), {"force": True})))[0] if code_of(b) == "accepted" else None,
                C.encode(C.decode(b), {"force": True}) == C.encode(d0, {"force": True}) if code_of(b) == "accepted" else None)
            for k, b in alts.items()}
    lines = "; ".join(f"{k}: {v[0]}, same values {v[1]}, survives decode+encode {not v[3]}" for k, v in same.items())
    acc = sum(1 for v in same.values() if v[0] == "accepted" and v[1])
    say("FINDING" if acc else "PASS", "R5 group-level free bytes",
        f"{acc} of {len(alts)} alternatives with free bytes are accepted and decode to exactly the canonical group's values "
        f"({lines}). decode() exposes none of them (GROUP-level children belong to no value), and decode+encode drops them. "
        "DESIGN.md sec 8 says the only channel is F1 and 'CANON fixes every byte'; that holds only given the retained children, "
        "which a consumer of decode() cannot see. Draft.2's top-level skipped records are the same class, but a draft.2 VALUE's "
        "unknown children are part of the value; here a group-level child rides on n values invisibly")


# ==================================================================================== R6 ==
def section_R6():
    print("\n== R6. error precedence: DESIGN.md sec 3 against codec.py", flush=True)

    def build(vals, new_mags_body):
        ms = mems(vals)
        n, _, root, kids = split_group(C.canon(ms)[0])
        ks = [(t, rec(C.MAGS, 1, new_mags_body(body_of(k))) if t == C.MAGS else k) for t, k in kids]
        return H3 + join_group(n, root, ks)
    nan64 = struct.pack("<Q", 0x7FF8000000000001)
    # PLAIN f64, 2 granules: a NaN magnitude (E_DOMAIN, read first) and one trailing byte (E_LENGTH, 'exact length' last)
    v2 = [V("f64", [2], f64b(1.0, 2.0), Bd("abs", "element", "f64", [0.5, 0.25]))]
    cases = [
        ("PLAIN: NaN magnitude + 1 trailing byte", build(v2, lambda b: b[:2] + uv(0) + nan64 + struct.pack("<d", 0.25) + b"\x00"),
         "E_DOMAIN", "magnitudes (E_DOMAIN) are listed before exact length (E_LENGTH), 'field by field'"),
        ("PLAIN: NaN magnitude, body 1 byte short", build(v2, lambda b: b[:2] + uv(0) + nan64 + struct.pack("<d", 0.25)[:7]),
         "E_DOMAIN", "a field-by-field reader meets the NaN first; DESIGN does not say whether a short PLAIN is E_TRUNCATED or E_LENGTH"),
    ]
    e8v = [V("f64", [6], f64b(1, 2, 3, 4, 5, 6), Bd("abs", "element", "e8", [2.0 ** -40, 2.0 ** -38, 2.0 ** -39, 2.0 ** -36, 2.0 ** -37, 2.0 ** -40]))]
    # E8PACK base 250, w = 3, offsets 0..7 -> code 257 > 255 (E_DOMAIN), with one trailing byte (E_LENGTH)
    cases.append(("E8PACK: code > 255 + 1 trailing byte",
                  build(e8v, lambda b: b[:2] + uv(3) + bytes([250]) + uv(3) + C.pack_bits([0, 7, 1, 2, 3, 4], 3) + b"\x00"),
                  "E_DOMAIN", "code > 255 (E_DOMAIN) is listed before exact length"))
    cases.append(("E8PACK: code > 255 + non-zero padding",
                  build(e8v, lambda b: b[:2] + uv(3) + bytes([250]) + uv(3) + bytes(C.pack_bits([0, 7, 1, 2, 3, 4], 3)[:-1]) +
                        bytes([C.pack_bits([0, 7, 1, 2, 3, 4], 3)[-1] | 0x80])),
                  "E_DOMAIN (either)", "both E_DOMAIN: no observable ambiguity"))
    # DICT: k = 2 entries, 6 indices of 1 bit; index >= k impossible at w = 1, so use k = 3 (w = 2) with an index 3
    cases.append(("DICT: index >= k + 1 trailing byte",
                  build(e8v, lambda b: b[:2] + uv(2) + uv(3) + bytes([87, 88, 89]) + C.pack_bits([0, 3, 1, 2, 0, 1], 2) + b"\x00"),
                  "E_REF", "DICT index (E_REF) is listed before exact length"))
    cases.append(("DICT: index >= k + non-zero padding",
                  build(e8v, lambda b: b[:2] + uv(2) + uv(3) + bytes([87, 88, 89]) +
                        (lambda pb: pb[:-1] + bytes([pb[-1] | 0x80]))(C.pack_bits([0, 3, 1, 2, 0, 1], 2))),
                  "E_REF or E_DOMAIN", "DESIGN lists padding only for SEL (padding before index); for DICT it is unspecified"))
    # single faults: a short PLAIN body vs a short CONST body (PLAIN's G is an implied count; SPEC sec 4.2 makes a count that
    # exceeds the bytes remaining E_TRUNCATED, and CONST's short magnitude is E_TRUNCATED)
    short_plain = build(v2, lambda b: b[:2] + uv(0) + struct.pack("<2d", 0.5, 0.25)[:15])
    short_const = build(v2, lambda b: b[:2] + uv(1) + struct.pack("<d", 0.5) + uv(1) + uv(1) + struct.pack("<d", 0.25)[:7])
    a1, a2 = code_of(short_plain), code_of(short_const)
    say("FINDING" if a1 != a2 else "PASS", "R6 short mode body",
        f"one missing byte at the end of a MAGS body: PLAIN gives {a1}, CONST gives {a2} (codec.py). DESIGN.md sec 3 does not say "
        "which code a short PLAIN gets; a reader that reads PLAIN field by field, as SPEC sec 4 rule 1 says ('parse the fixed part "
        "field by field'), reports E_TRUNCATED. selftest.py sec 5 vector 'PLAIN length' pins codec.py's E_LENGTH")
    for name, b, want, why in cases:
        got = code_of(b)
        if "either" in want or " or " in want:
            say("INFO", "R6 precedence", f"{name}: codec {got}; DESIGN.md sec 3: {want} ({why})")
        else:
            say("PASS" if got == want else "FINDING", "R6 precedence",
                f"{name}: codec {got}, DESIGN.md sec 3 reads {want} ({why}). sec 3 is normative ('MUST check in this order')")


# ==================================================================================== R7 ==
def _note_group(note_len, n):
    """n zero-element f64 values with a shared PROV NOTE of note_len bytes, as one canonical group, if the encoder would emit
    it (group_fits) and the reader accepts it. Returns (stream, L, E) or None."""
    vals = [V("f64", [0], b"", Bd("exact"), notes=["x" * note_len]) for _ in range(n)]
    for v in vals:
        v["prov"]["notes"] = ["x" * note_len]
    ms = mems(vals)
    g, _ = C.canon(ms)
    _, _, bs, be, _ = xf.read_header(g, 0, len(g))
    L = be - bs
    E = C.expansion_size(ms)
    return H3 + g, L, E, C.group_fits(n, L, E)


def section_R7():
    print("\n== R7. resources", flush=True)
    # (a) amplification: DESIGN.md sec 7 says '128x is the most any conforming group can demand'. The limit is
    # E <= 128 L + 2^16, so a group of a few hundred bytes may expand 128 + 65536/L times its body.
    best = None
    for note_len in range(200, 520, 20):
        lo, hi = 1, 600
        while lo < hi:                                      # largest n that the encoder would still emit
            mid = (lo + hi + 1) // 2
            s, L, E, fits = _note_group(note_len, mid)
            if fits:
                lo = mid
            else:
                hi = mid - 1
        s, L, E, fits = _note_group(note_len, lo)
        r = E / L
        if best is None or r > best[0]:
            best = (r, note_len, lo, L, E, s)
    r, note_len, n, L, E, s = best
    got = code_of(s)
    actual = sum(len(x) for x in C.expand(s))
    vals = [V("f64", [0], b"", Bd("exact")) for _ in range(n)]
    for v in vals:
        v["prov"]["notes"] = ["x" * note_len]
    own = C.encode(vals)
    own_groups = [x for x in C.groups(own)]
    stream = H3 + b"".join([s[len(H3):]] * 50)
    t0 = time.perf_counter()
    tot = sum(len(x) for x in C.expand(stream))
    dt = time.perf_counter() - t0
    say("FINDING" if got == "accepted" and actual > 128 * L else "PASS", "R7a amplification",
        f"n = {n} zero-element values sharing a PROV NOTE of {note_len} B: codec.encode emits {len(own_groups)} group(s) "
        f"(first: n = {own_groups[0]['n']}, body {own_groups[0]['body']} B, expansion {own_groups[0]['expansion']:,} B); the "
        f"canonical group has body L = {L} B and expands to E = {actual:,} B (codec's pre-check E = {E:,}): {actual / L:.1f}x, "
        f"reader: {got}. Fifty copies in one stream ({len(stream):,} B) expand to {tot:,} B ({tot / len(stream):.1f}x) in {dt:.1f} s. "
        f"The limit formula holds (E <= 128 L + 2^16 = {128 * L + 65536:,}), but DESIGN.md sec 7's '128x is the most any conforming "
        "group can demand' does not: members cost no body bytes and the shared template is inside L, so E grows as L^2 until the "
        "additive 2^16 binds; the per-group bound is 128 + 2^16/L, about 320x near L = 330, and it repeats along a stream. "
        "The measured 69.2x maximum is the benchmark's, not the format's")
    # (b) value_len (the size used for the limit, before materialising) equals the materialised expansion, on odd shapes
    rng = random.Random(3)
    bad = cnt = 0
    for i in range(200 if QUICK else 600):
        k = rng.randint(0, 4)
        vals = []
        for j in range(rng.randint(1, 6)):
            prov = {}
            if rng.random() < 0.5:
                prov["inputs"] = [rng.randbytes(32).hex() for _ in range(rng.randint(0, 3))]
            if rng.random() < 0.4:
                prov["seed"] = rng.randbytes(rng.choice([0, 1, 9, 40])).hex()
            v = V("f32", [rng.randint(0, 3)], b"", Bd("abs", "tensor", rng.choice(["e8", "f64"]), [1.0]), **prov)
            v["data"] = bytes(4 * v["repr"]["dims"][0])
            if rng.random() < 0.3:
                v["notes"] = ["n" * rng.randint(0, 200)]
            if rng.random() < 0.3:
                v["digest"] = True
            if rng.random() < 0.3 and "inputs" in prov:
                v["prov"]["inputs_children"] = {"notes": ["i" * rng.randint(0, 130)]}
            vals.append(v)
        try:
            ms = mems(vals)
        except Exception:  # noqa: BLE001
            continue
        for m in ms:
            cnt += 1
            if m.value_len() != len(m.value_record()):
                bad += 1
    say("PASS" if bad == 0 else "FINDING", "R7b expansion size before materialising",
        f"{cnt} members (seeds of 0-40 B, INPUTS with children, DIGEST, NOTEs of 0-200 B): value_len != len(value_record) for {bad}")
    # (c) allocation before the expansion check: n zero-size members with bytes present (a large safe-to-ignore child pads L)
    for n in ((1 << 14, 1 << 16) if QUICK else (1 << 14, 1 << 16, 1 << 18)):
        vals = [V("f64", [0], b"", Bd("exact"))]
        g, _ = C.canon(mems(vals))
        _, _, root, kids = split_group(g)
        pad = rec(0x7D, 1, bytes(n))
        kids2 = sorted(kids + [(0x7D, pad)], key=lambda x: x[0])
        sb = H3 + join_group(n, bytes(32), kids2)
        gc.collect()
        tracemalloc.start()
        t0 = time.perf_counter()
        got = code_of(sb)
        dt = time.perf_counter() - t0
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        say("INFO", "R7c members before the E check",
            f"n = {n:,} zero-size members of one template, body padded to {len(sb):,} B by a skipped child, wrong root: {got} after "
            f"{dt:.2f} s, Python peak {peak / 2**20:.1f} MiB ({peak / len(sb):.0f} B per input byte). Linear in n <= L, as stated; "
            "the reader materialises every member, its expansion and the root before it can say E_DIGEST")
    # (d) retention across decode calls: codec._TCACHE keeps every template it has parsed (up to 200,000 entries, any size)
    C._TCACHE.clear()
    gc.collect()
    tracemalloc.start()
    base = tracemalloc.get_traced_memory()[0]
    K = 12 if QUICK else 40
    for i in range(K):
        big = V("f64", [], f64b(1.0), Bd("exact"), notes=[f"{i:04d}" + "y" * (1 << 18)])
        big["prov"]["notes"] = [f"{i:04d}" + "y" * (1 << 18)]
        g, _ = C.canon(mems([big]))
        n, _, root, kids = split_group(g)
        code_of(H3 + join_group(n, bytes(32), kids))           # wrong root: every one is refused (E_DIGEST)
    gc.collect()
    held = tracemalloc.get_traced_memory()[0] - base
    tracemalloc.stop()
    say("FINDING" if held > K * (1 << 18) else "PASS", "R7d template cache retention",
        f"{K} streams, each one refused (E_DIGEST) and each with a distinct 256 KiB PROV template: {held / 2**20:.1f} MiB still held "
        f"after the calls returned ({len(C._TCACHE)} cache entries). codec._TCACHE is bounded by count (200,000), not by bytes, so a "
        "long-running reader fed refused groups holds up to 200,000 x 64 MiB. A prototype defect, not a format one")
    C._TCACHE.clear()
    # (e) overflow probes: every count and index field at 2^64 - 1 and at 2^63
    v2 = [V("f64", [2], f64b(1.0, 2.0), Bd("abs", "element", "f64", [0.5, 0.25])), V("f64", [2], f64b(3.0, 4.0), Bd("abs", "element", "f64", [0.5, 1.0]))]
    ms = mems(v2)
    n, _, root, kids = split_group(C.canon(ms)[0])

    def with_mags(body):
        return H3 + join_group(n, root, [(t, rec(C.MAGS, 1, body) if t == C.MAGS else k) for t, k in kids])
    mb = [body_of(k) for t, k in kids if t == C.MAGS][0]
    big = (1 << 64) - 1
    probes = {
        "CONST exception count 2^64-1": with_mags(mb[:2] + uv(1) + struct.pack("<d", 0.5) + uv(big)),
        "CONST exception gap 2^64-1": with_mags(mb[:2] + uv(1) + struct.pack("<d", 0.5) + uv(1) + uv(big) + struct.pack("<d", 1.0)),
        "CONST two gaps summing past 2^64": with_mags(mb[:2] + uv(1) + struct.pack("<d", 0.5) + uv(2) + uv(1) + struct.pack("<d", 1.0) + uv(big - 1) + struct.pack("<d", 1.0)),
        "POW2 c zigzag 2^64-1": with_mags(mb[:2] + uv(4) + uv(big) + uv(0)),
        "DICT k 2^64-1": with_mags(mb[:2] + uv(2) + uv(big)),
        "MAGS template index 2^64-1": with_mags(uv(big) + mb[1:]),
        "MAGS array 2^63": with_mags(mb[:1] + uv(1 << 63) + mb[2:]),
        "GROUP n 2^64-1": H3 + rec(C.GROUP, 1, uv(big) + uv(1) + bytes(32)),
        "GROUP alg 2^64-1": H3 + rec(C.GROUP, 1, uv(1) + uv(big) + bytes(32) + b"\x00" * 8),
        "SEL field 2^64-1": H3 + join_group(n, root, sorted(kids + [(C.SEL, rec(C.SEL, 1, uv(big) + b"\x00"))], key=lambda x: x[0])),
    }
    lv = [sc(1.0, inputs=["ab" * 32]), sc(2.0, inputs=[])]
    ml = mems(lv)
    nl, _, rl, kl = split_group(C.canon(ml)[0])
    probes["LINKS k 2^64-1"] = H3 + join_group(nl, rl, [(t, rec(C.LINKS, 1, uv(big)) if t == C.LINKS else k) for t, k in kl])
    probes["LINKS code 2^64-1 (odd: DTAB index 2^63-1)"] = H3 + join_group(nl, rl, [(t, rec(C.LINKS, 1, uv(1) + uv(big) + uv(0)) if t == C.LINKS else k) for t, k in kl])
    probes["LINKS code 2^64-2 (even: sibling 2^63-1)"] = H3 + join_group(nl, rl, [(t, rec(C.LINKS, 1, uv(1) + uv(big - 1) + uv(0)) if t == C.LINKS else k) for t, k in kl])
    sv = [sc(1.0, seed="05"), sc(2.0, seed="07")]
    probes["SEEDS form 0 length 2^64-1 (skipped)"] = _seeds_group(sv, uv(0) + uv(big))[0]
    probes["SEEDS form 2 length 2^64-1 (skipped)"] = _seeds_group(sv, uv(2) + uv(big))[0]
    res = {k: code_of(b) for k, b in probes.items()}
    crash = [k for k, v in res.items() if v.startswith("CRASH") or v == "accepted" and "skipped" not in k]
    say("PASS" if not crash else "FINDING", "R7e overflow probes",
        "; ".join(f"{k}: {v}" for k, v in res.items()))
    # (f) the canonical check makes POW2's reader cost unconditional: a reader must evaluate every POW2 candidate of every
    # column where POW2 is admissible, to know that the chosen mode is the shortest, even when POW2 is not chosen.
    mods = {p: load_codec(p) for p in ("all", "off")}
    vals = W.W5(50 if QUICK else 200, 1000)
    res = {}
    for p, m in mods.items():
        b = m.encode(vals)
        modes = sorted({m.MODE_NAME[body_of(k)[2]] for t, r in records(b) if t == m.GROUP for tt, k in split_group(r)[3] if tt == m.MAGS})
        res[p] = (best_of(lambda: m.decode(b)), len(b), modes)
    (ta, la, ma), (to, lo_, mo) = res["all"], res["off"]
    say("FINDING" if la == lo_ and ta > 2 * to else "INFO", "R7f POW2 cost when unused",
        f"W5({50 if QUICK else 200} x 1000 f32): the same {la:,} B under SYN_POW2=all and =off (MAGS modes used: {ma} / {mo}); decode, "
        f"best of 3: {ta:.2f} s with POW2 admissible vs {to:.2f} s without ({ta / to:.1f}x). POW2 buys 0.00 B/value on W5, but the "
        "canonical check obliges every reader to scan every element and evaluate every granule's candidate to prove that CONST is "
        "the shortest mode. Python times are vehicle costs on a shared loaded VM; the O(elements) scan per bounded float tensor is a "
        "property of the rule. DESIGN.md sec 10 attributes W5's slower decode to hashing and the re-check, and weakness 5 prices "
        "POW2 per element only where it is used")


def _decode_time(vals_fn, sizes):
    out = []
    for k in sizes:
        b = C.encode(vals_fn(k), {"force": True, "max_members": 1 << 20, "max_payload": 1 << 26})
        assert any(t == C.GROUP for t, _ in records(b))
        out.append((k, len(b), best_of(lambda: C.decode(b))))
    return out


def section_R7g():
    print("\n== R7g. decode time per doubling on shapes the earlier tests did not time", flush=True)
    base = sc(1.0)
    dg = S.digest(base)
    sizes = (1000, 2000, 4000) if QUICK else (2000, 4000, 8000, 16000)
    shapes = {
        "one member with k sibling references (LINKS)": lambda k: [base, sc(2.0, inputs=[dg] * k)],
        "k members, each its own VEXT template (distinct NOTE)": lambda k: [dict(sc(float(i)), notes=[f"n{i}"]) for i in range(k)],
        "k members, SEEDS form 0 (seeds of varying length)": lambda k: [sc(float(i), seed=("%02x" % (i % 251)) * (1 + i % 3)) for i in range(k)],
        "k members, each with a distinct external input (DTAB)": lambda k: [sc(float(i), inputs=["%064x" % (i + 1)]) for i in range(k)],
        "k members sharing one f16 element-bound POW2 column": lambda k: [V("f16", [8], struct.pack("<8e", *[(i + j) * 0.125 for j in range(8)]),
                                                                            Bd("abs", "element", "f16", [((i + j) * 0.125) * 2.0 ** -11 for j in range(8)]))
                                                                         for i in range(k)],
    }
    scale = {"one member with k sibling references (LINKS)": 32}
    for name, fn in shapes.items():
        ts = _decode_time(fn, [k * scale.get(name, 1) for k in sizes])
        ratios = [b[2] / a[2] for a, b in zip(ts, ts[1:])]
        slope = math.log(ts[-1][2] / ts[0][2]) / math.log(ts[-1][1] / ts[0][1])
        say("PASS" if slope < 1.5 else "FINDING", "R7g linear",
            f"{name}: " + ", ".join(f"k={k:,} {n:,} B {t:.3f} s" for k, n, t in ts) +
            f"; per doubling x{', x'.join(f'{r:.2f}' for r in ratios)}; log-log slope of time on bytes {slope:.2f} "
            "(best of 3 per size; linear is 1, quadratic 2)")


# ==================================================================================== main ==
def main():
    t0 = time.perf_counter()
    for name, fn in (("R1", section_R1), ("R2", section_R2), ("R3", section_R3), ("R4", section_R4), ("R5", section_R5),
                     ("R6", section_R6), ("R7", section_R7), ("R7g", section_R7g)):
        if ONLY and name not in ONLY:
            continue
        fn()
    print(f"\n== totals: {COUNT} in {time.perf_counter() - t0:.0f} s", flush=True)
    sys.exit(1 if COUNT["FINDING"] else 0)


if __name__ == "__main__":
    main()
