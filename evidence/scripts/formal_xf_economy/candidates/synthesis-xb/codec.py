"""Candidate 'synthesis': context-free compact GROUPs for eca.xf (a draft.3 proposal; nothing here is adopted).

    NAME                              "synthesis"
    encode(values, policy=None)       -> bytes   (a file stream; draft.2 label when no GROUP is emitted)
    encode_group(values, retained=()) -> bytes   (a stream with exactly one GROUP, carrying retained GROUP children)
    decode(b)                         -> values  (RichValues, semantics.py; the strict reader: the first error stops it)
    decode_report(b)                  -> dict    (the salvaging reader of DESIGN.md sec 6.1: refusals are per record)
    expand(b)                         -> [bytes] the expanded draft.2 VALUE record of every value, in order
    groups(b)                         -> [dict]  per GROUP: n, version, root, expansion size, length, retained children

DESIGN.md (same directory) is the normative text; where this code and DESIGN.md disagree, DESIGN.md wins
and the disagreement is a bug. Standard library only; primitives from the eca.xf reference codec (ref/xf.py).

GROUP versions (DESIGN.md sec 4.4). A GROUP version freezes every encoding alternative CANON chooses between (MAGS
modes and their admissibility, the POW2 parameter rule, SEEDS forms, the bit coding of SEL and DICT, the classification
of GROUP children). A reader keeps one CANON per version and checks a group against the CANON of the version on its
wire, so adding a mode in a later version never makes an archived group non-canonical.
    version 1    the proposal: POW2 admissible for every mtype
    version 232  ablation only, NOT proposed: POW2 for e8 columns only (the rule exactly as first proposed)
    version 240  ablation only, NOT proposed: no POW2 mode (mode 4 is E_DOMAIN)
Profile switch for the ablation: SYN_POW2=all|e8|off (default all) selects the version the WRITER emits; every reader
reads all three. SYN_READ=1,232 (or the module variable READ_VERSIONS) restricts the versions a reader knows, to model
an older reader: a group of another version is E_VERSION, never misread.
"""
from __future__ import annotations

import copy
import hashlib
import os
import struct
import sys
from collections import Counter, OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(_REPO, "architecture", "contracts", "exchange-format", "ref"))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import xf  # noqa: E402
from xf import XFError, T, enc_uv, dec_uv, enc_record, read_header  # noqa: E402
import semantics as S  # noqa: E402  (only to convert the harness RichValue form; never for wire decisions)

NAME = "synthesis-xb"
POW2 = os.environ.get("SYN_POW2", "all")          # the writer's profile; read at call time (ablation.py sets it)
assert POW2 in ("all", "e8", "off"), POW2

# GROUP version -> POW2 admissibility it freezes (DESIGN.md sec 4.4)
GROUP_VERSIONS = {1: "all", 232: "e8", 240: "off"}
PROFILE_VERSION = {p: v for v, p in GROUP_VERSIONS.items()}
_RV = os.environ.get("SYN_READ")
READ_VERSIONS = set(GROUP_VERSIONS) if not _RV else {PROFILE_VERSION.get(x) or int(x) for x in _RV.split(",")}


def writer_version():
    return PROFILE_VERSION[POW2]

# ------------------------------------------------------------------ registry (proposed, provisional) --
GROUP, VEXT, DTAB, SEL, MAGS, LINKS, SEEDS, PAYLOAD = 0x58, 0x5C, 0x60, 0x64, 0x68, 0x6C, 0x71, 0x74
NEW = {GROUP: "GROUP", VEXT: "VEXT", DTAB: "DTAB", SEL: "SEL", MAGS: "MAGS", LINKS: "LINKS", SEEDS: "SEEDS",
       PAYLOAD: "PAYLOAD"}
KNOWN3 = set(xf.KNOWN_VERSIONS) | set(NEW)
G_ALLOWED = {T["REPR"], T["BOUND"], T["PROV"], VEXT, DTAB, SEL, MAGS, LINKS, SEEDS, PAYLOAD}
G_REPEAT = {T["REPR"], T["BOUND"], T["PROV"], VEXT, SEL, MAGS}
V_ALLOWED = {T["DIGEST"], T["NOTE"]}
V_REPEAT = {T["NOTE"]}
ERROR_CODES = dict(xf.ERROR_CODES, E_NONCANONICAL=24)   # 20-23 are proposed by security/profile-record.md sec 3.2

LABEL3 = "draft.3"
READS = [{"major": 1, "label": "draft.1"}, {"major": 1, "label": "draft.2"}, {"major": 1, "label": LABEL3}]

# limits (DESIGN.md sec 7)
MAX_N = 1 << 20              # members per GROUP
MAX_GROUP_LEN = 1 << 26      # GROUP body bytes
EXP_RATIO, EXP_MAX = 128, 1 << 28   # E <= 128*L and E <= 2^28 (no additive allowance: review 2, R7a)
MAX_C = 4096                 # |c| of a POW2 rule
MAX_DICT = 1 << 16           # DICT entries
POW2_PROBE = 16              # c* is chosen from the first 16 eligible granules (DESIGN.md sec 4.2 step 4)
DOMAIN = b"eca.xf/GROUP/1\x00"
# Safe-to-ignore twins of GROUP and VALUE (one bit flip of the type away). Never assigned in draft.3; at the top level of
# a draft.3 stream they are E_UNEXPECTED, so a damaged GROUP or VALUE header is loud, not a silent skip (DESIGN.md sec 5.3).
RESERVED_TWINS = {GROUP | 1, GROUP | 3, 0x0C | 1, 0x0C | 3}

PLAIN, CONST, DICT, E8PACK, POW2M = 0, 1, 2, 3, 4
MODE_NAME = {PLAIN: "PLAIN", CONST: "CONST", DICT: "DICT", E8PACK: "E8PACK", POW2M: "POW2"}

MSIZE = {1: 8, 2: 4, 3: 2, 4: 1}
MUFMT = {1: "Q", 2: "I", 3: "H", 4: "B"}
MT_FMT = {1: (11, 1023, 52), 2: (8, 127, 23), 3: (5, 15, 10)}          # (exponent bits, bias, mantissa bits)
E_FMT = {"f64": (11, 1023, 52), "f32": (8, 127, 23), "f16": (5, 15, 10), "bf16": (8, 127, 7)}
E_UFMT = {"f64": "Q", "f32": "I", "f16": "H", "bf16": "H"}
MAG_KINDS = ("abs", "rel", "prob.abs", "prob.rel", "dist.moments")
FLOAT_ET = ("f64", "f32", "f16", "bf16")

DEFAULT_POLICY = {"max_members": 65536, "max_payload": 1 << 20, "inline_bytes": 1 << 16, "force": False}


def uvlen(x):
    return len(enc_uv(x))


def rec_len(t, body_len):
    return uvlen(t) + 1 + uvlen(body_len) + body_len


def zz(c):
    return (c << 1) if c >= 0 else ((-c << 1) - 1)


def unzz(u):
    return (u >> 1) if not u & 1 else -((u + 1) >> 1)


def sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(p)
    return h.digest()


def pack_bits(vals, w):
    """LSB-first, w bits per value, zero padding; linear time."""
    out, acc, nb = bytearray(), 0, 0
    for v in vals:
        acc |= v << nb
        nb += w
        while nb >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            nb -= 8
    if nb:
        out.append(acc)
    return bytes(out)


def unpack_bits(b, n, w, off):
    """Inverse of pack_bits; E_DOMAIN on non-zero padding; linear time."""
    out, acc, nb, mask, it = [], 0, 0, (1 << w) - 1, iter(b)
    for _ in range(n):
        while nb < w:
            acc |= next(it) << nb
            nb += 8
        out.append(acc & mask)
        acc >>= w
        nb -= w
    if acc:
        raise XFError("E_DOMAIN", "non-zero padding bits", off)
    return out


def _d3(fn, *a):
    """Run a draft.2 parser inside a draft.3 structure: a draft.3 record type that the draft.2 reader
    reports as unknown is known in draft.3, so the error is E_UNEXPECTED (SPEC sec 3 rule 4)."""
    try:
        return fn(*a)
    except XFError as e:
        if e.code == "E_UNKNOWN_CRITICAL" and e.detail.startswith("type "):
            try:
                t = int(e.detail[5:].split()[0])
            except ValueError:
                raise e from None
            if t in NEW:
                raise XFError("E_UNEXPECTED", f"{NEW[t]} not allowed here", e.offset) from None
        raise


def _rec(t, v, body):
    return {"t": xf._I(t), "v": xf._I(v), "body": bytes(body).hex()}


def children(buf, pos, end, allowed, repeatable, on_body, before_body=None, strict=False):
    """A draft.3 child sequence (SPEC sec 3 rules 1-5 with the draft.3 registry). on_body(t, bs, be, start) parses a
    known, allowed, version-1 child. before_body(t) runs after rules 1-5 of every child, skipped or not, and before its
    body. Returns [(t, raw, skipped_rec|None)].
    strict=False (draft.2 records and VEXT): a known safe-to-ignore child that is not allowed, of another version, or
    whose body fails, is skipped and retained (SPEC sec 3 rules 4, 5, 8).
    strict=True (the children of a GROUP, DESIGN.md sec 1): classified against the draft.3 registry, frozen with GROUP v1.
    A known type that is not allowed is E_UNEXPECTED, an allowed type of another version is E_VERSION, and a failing
    body is an error, whether or not the type is safe-to-ignore. Only types the draft.3 registry does not know are
    skipped (safe-to-ignore) or E_UNKNOWN_CRITICAL (must-understand)."""
    out, last = [], -1
    while pos < end:
        t, v, bs, be, st = read_header(buf, pos, end)
        raw = bytes(buf[st:be])
        if t < last:
            raise XFError("E_ORDER", f"type {t} after {last}", st)
        if t == last and t in allowed and t not in repeatable:
            raise XFError("E_DUPLICATE", f"type {t}", st)
        last, pos = t, be
        ign = xf.is_ignorable(t)
        skip = None
        if t not in KNOWN3:
            if not ign:
                raise XFError("E_UNKNOWN_CRITICAL", f"type {t}", st)
            skip = _rec(t, v, buf[bs:be])
        elif t not in allowed:
            if not ign or strict:
                raise XFError("E_UNEXPECTED", f"{NEW.get(t) or xf.NAME.get(t)} not allowed here", st)
            skip = _rec(t, v, buf[bs:be])
        elif v != 1:
            if not ign or strict:
                raise XFError("E_VERSION", f"type {t} v{v}", st)
            skip = _rec(t, v, buf[bs:be])
        if before_body:
            before_body(t)
        if skip is None:
            if ign and not strict:
                try:
                    on_body(t, bs, be, st)
                except XFError:
                    skip = _rec(t, v, buf[bs:be])
            else:
                on_body(t, bs, be, st)
        out.append((t, raw, skip))
    return out


def _unpack_k(b, k, w):
    """The first k values of w bits, LSB-first, from bytes b (which hold at least k*w bits); linear time."""
    out, acc, nb, mask, it = [], 0, 0, (1 << w) - 1, iter(b)
    for _ in range(k):
        while nb < w:
            acc |= next(it) << nb
            nb += 8
        out.append(acc & mask)
        acc >>= w
        nb -= w
    return out


def read_packed(buf, p, end, count, w, limit, code, what, off):
    """A bit-packed field read field by field (DESIGN.md sec 3): `count` values of w bits, LSB-first, each checked in
    order as it is read (value >= limit is `code`); a value that runs past `end` is E_TRUNCATED; then non-zero padding
    bits are E_DOMAIN. Returns (values, position after the field). Linear time, no big-integer shifts."""
    nbytes = (count * w + 7) // 8
    avail = end - p
    k = count if avail >= nbytes else (avail * 8) // w
    vals = _unpack_k(bytes(buf[p:p + min(avail, nbytes)]), k, w)
    for v in vals:
        if v >= limit:
            raise XFError(code, what, off)
    if k < count:
        raise XFError("E_TRUNCATED", f"{what}: field runs past the record", off)
    r = (count * w) % 8
    if r and buf[p + nbytes - 1] >> r:
        raise XFError("E_DOMAIN", f"{what}: non-zero padding bits", off)
    return vals, p + nbytes


# ------------------------------------------------------------------------ magnitudes and POW2 --

def mag_ok(u, mt):
    """A raw magnitude (unsigned int of the mtype's bits) is valid: not NaN, sign bit clear (SPEC 6.4)."""
    if mt == 4:
        return True
    w, _, p = MT_FMT[mt]
    if u >> (w + p):
        return False
    return not ((u >> p) == (1 << w) - 1 and u & ((1 << p) - 1))


def mag_inf(mt):
    if mt == 4:
        return 255
    w, _, p = MT_FMT[mt]
    return ((1 << w) - 1) << p


_E8DIAG = [0.0] + [2.0 ** (k - 127) for k in range(1, 255)] + ["inf"]


def mags_diag(raw, mt, g):
    if mt == 4:
        return [_E8DIAG[k] for k in raw]
    return [xf._diag(x) for x in struct.unpack(f"<{g}{'dfe'[mt - 1]}", raw)]


def split_abs(u, fmt):
    """Exact dyadic value of an element's absolute value from its bit pattern: (mant, exp), value = mant*2^exp.
    None for inf/NaN. Integer operations only (DESIGN.md sec 2.4)."""
    w, bias, p = fmt
    e, m = (u >> p) & ((1 << w) - 1), u & ((1 << p) - 1)
    if e == (1 << w) - 1:
        return None
    if e == 0:
        return (m, 1 - bias - p)
    return (m | (1 << p), e - bias - p)


def ru_scaled(M, c, mt):
    """RU_mtype(2^c * M) as raw magnitude bits, M = None (non-finite: +inf) | (mant, exp). Integer only.
    The normative pseudo-code (DESIGN.md sec 2.4): every shift count is below 64 and every intermediate fits in 64 bits
    (mant < 2^53), so a 64-bit implementation needs no wider integers and no shift by a count >= its width."""
    if M is None:
        return mag_inf(mt)
    mant, ex = M
    if mant == 0:
        return 0
    e = ex + c
    L = mant.bit_length()
    E = L - 1 + e                                   # floor(log2 value)
    if mt == 4:
        k = E + (0 if mant & (mant - 1) == 0 else 1) + 127   # ceil(log2 value) + 127
        return 1 if k < 1 else 255 if k > 254 else k
    w, bias, p = MT_FMT[mt]
    emax, emin = (1 << w) - 2 - bias, 1 - bias
    if E > emax:
        return mag_inf(mt)
    if E >= emin:
        s = L - (p + 1)
        if s > 0:
            q = mant >> s
            if mant & ((1 << s) - 1):
                q += 1
            if q == 1 << (p + 1):
                q >>= 1
                E += 1
                if E > emax:
                    return mag_inf(mt)
        else:
            q = mant << -s
        return ((E + bias) << p) | (q - (1 << p))
    s = (emin - p) - e                              # value / 2^(emin - p): subnormal quantum
    if s >= L:                                      # 0 < value < one quantum: the least subnormal. Tested BEFORE any
        return 1                                    # shift by s, which can reach 5,146 (review 2, R2)
    if s > 0:                                       # 0 < s < L <= 53
        q = mant >> s
        if mant & ((1 << s) - 1):
            q += 1
    else:                                           # 0 <= -s < p - L + 1
        q = mant << -s
    return q                                         # q == 2^p is the least normal, encoded correctly


def mag_split(u, mt):
    """(mant, exp) of a finite non-zero raw magnitude; None for 0 or inf."""
    if mt == 4:
        return None if u in (0, 255) else (1, u - 127)
    w, bias, p = MT_FMT[mt]
    e, m = u >> p, u & ((1 << p) - 1)
    if u == 0 or e == (1 << w) - 1:
        return None
    return (m, 1 - bias - p) if e == 0 else (m | (1 << p), e - bias - p)


def flog2(M):
    return M[0].bit_length() - 1 + M[1]


def _odd(M):
    m, e = M
    tz = (m & -m).bit_length() - 1
    return m >> tz, e + tz


def candidate(M, u, mt, mm=False, oddm=None):
    """The granule's POW2 candidate c (DESIGN.md sec 2.4): for finite non-zero M and finite non-zero magnitude u,
    the smaller of d-1, d (d = floor(log2 u) - floor(log2 M)) with RU(2^c*M) = u; None if neither matches.
    mm, oddm: mag_split(u) and its odd part, if the caller has them."""
    if M is None or M[0] == 0:
        return None
    if mm is False:
        mm = mag_split(u, mt)
    if mm is None:
        return None
    if mt == 4:
        if 2 <= u <= 254:
            m0, e0 = M
            c = u - 127 - (m0.bit_length() - 1 + e0 + (0 if m0 & (m0 - 1) == 0 else 1))
            return c if -MAX_C <= c <= MAX_C else None
    elif u != 1:
        a, b = _odd(M), (oddm or _odd(mm))
        if a[0] == b[0]:                              # exact: m = 2^c * M, and then d-1 cannot match
            c = b[1] - a[1]
            return c if -MAX_C <= c <= MAX_C else None
        p = MT_FMT[mt][2]
        if a[0].bit_length() <= p + 1 and (u >> p) >= 2:
            return None   # m normal above the least normal binade: 2^c*M is exact for c in {d-1, d}, and differs
    d = flog2(mm) - flog2(M)
    for c in (d - 1, d):
        if -MAX_C <= c <= MAX_C and ru_scaled(M, c, mt) == u:
            return c
    return None


def granule_maxima(rt, bt, data):
    """Per granule of a float-etype member: None (contains inf/NaN) or (mant, exp) of max |x| ((0, 0) if all zero or
    empty). Integer operations on the element bit patterns only."""
    et = rt.etype
    w, bias, p = E_FMT[et]
    n = rt.nelem
    us = struct.unpack(f"<{n}{E_UFMT[et]}", data) if n else ()
    amask = (1 << (w + p)) - 1
    top = ((1 << w) - 1) << p
    absb = [u & amask for u in us]
    gran = bt.gran
    if gran == "element":
        return [None if (a & top) == top else split_abs(a, E_FMT[et]) for a in absb]
    if gran == "tensor":
        groups = [absb]
    else:
        dims, blk = [int(d) for d in rt.dims], [int(b) for b in bt.block]
        gdims = [-(-d // b) if d else 0 for d, b in zip(dims, blk)]
        ng = 1
        for g in gdims:
            ng *= g
        groups = [[] for _ in range(ng)]
        if ng:
            idx = [0] * len(dims)
            for a in absb:
                gi = 0
                for k in range(len(dims)):
                    gi = gi * gdims[k] + idx[k] // blk[k]
                groups[gi].append(a)
                for k in range(len(dims) - 1, -1, -1):
                    idx[k] += 1
                    if idx[k] < dims[k]:
                        break
                    idx[k] = 0
    out = []
    for gr in groups:
        if any((a & top) == top for a in gr):
            out.append(None)
        else:
            out.append(split_abs(max(gr), E_FMT[et]) if gr else (0, 0))
    return out


# ------------------------------------------------------------------------ mode choice (canonical) --

def _exc_size(pos_vals, ms):
    s, nxt = uvlen(len(pos_vals)), 0
    for pos, _ in pos_vals:
        s += uvlen(pos - nxt) + ms
        nxt = pos + 1
    return s


def _enc_exc(pos_vals, ms, mt):
    out, nxt = [enc_uv(len(pos_vals))], 0
    for pos, u in pos_vals:
        out.append(enc_uv(pos - nxt) + u.to_bytes(ms, "little"))
        nxt = pos + 1
    return b"".join(out)


def pow2_admissible(mt, bt, members, gv=None):
    """POW2 admissibility, frozen per GROUP version gv (default: the writer's profile)."""
    rule = GROUP_VERSIONS[writer_version() if gv is None else gv]
    if rule == "off" or (rule == "e8" and mt != 4):
        return False
    if bt.sense != "forward":
        return False
    return all(m.rt.etype in FLOAT_ET for m in members)


def iter_maxima(users, bt):
    """Granule maxima of a column, member by member, computed on demand and memoised on the member (its bound
    template is fixed), so a reader that stops early (POW2 not shorter) scans only the members it reached."""
    for m in users:
        mx = m._mx
        if mx is None:
            mx = m._mx = granule_maxima(m.rt, bt, m.data)
        yield from mx


def pow2_body(col, mt, Ms, budget):
    """The canonical POW2 body (DESIGN.md sec 4.2 step 4) if it is strictly shorter than `budget`, else None.
    Ms: an iterable of the granule maxima, consumed lazily and only as far as needed:
      c* is the most frequent candidate among the first POW2_PROBE eligible granules (finite non-zero max|x| and finite
      non-zero magnitude), ties to the smallest; if none of them has a candidate, POW2 does not apply;
      the exceptions are the granules where RU(2^c* M) != u; the scan stops as soon as the body would reach `budget`."""
    ms = MSIZE[mt]
    inf = mag_inf(mt)
    it = iter(Ms)
    seen, votes, eligible = [], Counter(), 0
    sp = {}
    for u in col:
        if eligible >= POW2_PROBE:
            break
        M = next(it)
        seen.append(M)
        if M is None or M[0] == 0 or u == 0 or u == inf:
            continue
        eligible += 1
        if u not in sp:
            x = mag_split(u, mt)
            sp[u] = (x, _odd(x) if x is not None else None)
        c = candidate(M, u, mt, sp[u][0], sp[u][1])
        if c is not None:
            votes[c] += 1
    if not votes:
        return None
    top = max(votes.values())
    cstar = min(c for c, f in votes.items() if f == top)
    size = uvlen(zz(cstar)) + 1
    if size >= budget:
        return None
    pexc, nxt, ns = [], 0, len(seen)
    for i, u in enumerate(col):
        M = seen[i] if i < ns else next(it)
        if ru_scaled(M, cstar, mt) == u:
            continue
        pexc.append((i, u))
        size += uvlen(i - nxt) + ms + (uvlen(len(pexc)) - uvlen(len(pexc) - 1))
        nxt = i + 1
        if size >= budget:
            return None
    body = enc_uv(zz(cstar)) + _enc_exc(pexc, ms, mt)
    assert len(body) == size, (len(body), size)
    return body


def choose_mode(col, mt, G, Ms):
    """Canonical MAGS body (DESIGN.md sec 4.2): the admissible mode with the shortest body, ties to the lower mode
    number. col: G raw magnitudes; Ms: an iterable of the per-granule maxima if POW2 is admissible, else None."""
    ms = MSIZE[mt]
    cands = []                                   # (size, mode, body builder)
    cands.append((G * ms, PLAIN, lambda: b"".join(u.to_bytes(ms, "little") for u in col)))
    cnt = Counter(col)
    top = max(cnt.values())
    base = min(u for u, k in cnt.items() if k == top)
    exc = [(i, u) for i, u in enumerate(col) if u != base]
    cands.append((ms + _exc_size(exc, ms), CONST, lambda base=base, exc=exc: base.to_bytes(ms, "little") + _enc_exc(exc, ms, mt)))
    k = len(cnt)
    if 2 <= k <= MAX_DICT:
        w = (k - 1).bit_length()
        cands.append((uvlen(k) + k * ms + (G * w + 7) // 8, DICT, lambda w=w: _enc_dict(col, cnt, ms, w)))
    if mt == 4:
        lo, hi = min(col), max(col)
        w = (hi - lo).bit_length()
        if 1 <= w <= 8:
            cands.append((1 + uvlen(w) + (G * w + 7) // 8, E8PACK,
                          lambda w=w, lo=lo: bytes([lo]) + enc_uv(w) + pack_bits([u - lo for u in col], w)))
    best = min(cands, key=lambda c: (c[0], c[1]))
    if Ms is not None:
        body = pow2_body(col, mt, Ms, best[0])    # POW2 (mode 4) must be strictly shorter to win
        if body is not None:
            return POW2M, body
    return best[1], best[2]()


def _enc_dict(col, cnt, ms, w):
    keys = sorted(cnt)
    ix = {u: i for i, u in enumerate(keys)}
    return enc_uv(len(keys)) + b"".join(u.to_bytes(ms, "little") for u in keys) + pack_bits([ix[u] for u in col], w)


# ------------------------------------------------------------------------ templates --

class RT:
    """REPR template."""
    __slots__ = ("raw", "diag", "etype", "dims", "nelem", "dsize", "canon", "rank")

    def __init__(self, raw, diag):
        self.raw, self.diag = raw, diag
        self.etype, self.dims = diag["etype"], [int(d) for d in diag["dims"]]
        self.rank = len(self.dims)
        self.nelem = xf.elem_count(self.dims)
        self.dsize = xf.data_size(xf.ETYPE_CODE[self.etype], self.dims)
        self.canon = xf.canonical_repr_bytes(diag)


class BT:
    """BOUND template: magnitude kinds have count 0; magnitudes come from MAGS."""
    __slots__ = ("raw", "diag", "kind", "sense", "gran", "block", "mt", "arrays", "pre", "tail", "kids", "body_len")

    def __init__(self, raw, diag, body):
        self.raw, self.diag, self.body_len = raw, diag, len(body)
        self.kind, self.sense = diag["kind"], diag["sense"]
        self.gran, self.block, self.mt, self.arrays = None, None, None, 0
        pre = enc_uv(xf.KINDS.index(self.kind)) + enc_uv(xf.SENSES.index(self.sense)) + enc_uv(xf.DERIVS.index(diag["derivation"]))
        self.tail = b""
        if self.kind in MAG_KINDS:
            self.gran, self.block = diag["gran"], diag.get("block")
            self.mt = xf.MTYPE_CODE[diag["mtype"]]
            self.arrays = 2 if self.kind == "dist.moments" else 1
            pre += enc_uv(xf.NORMS.index(diag["norm"])) + xf.enc_gran(diag) + enc_uv(self.mt)
            if self.kind in ("prob.abs", "prob.rel"):
                self.tail = struct.pack("<d", diag["delta"]) + enc_uv(xf.SCOPES.index(diag["scope"]))
            if self.kind == "dist.moments":
                self.tail = enc_uv(xf.FAMILIES.index(diag["family"])) + enc_uv(xf.CORRS.index(diag["corr"]))
            fixed = len(pre) + 1 + len(self.tail)
            assert body[:len(pre)] == pre and body[len(pre)] == 0 and body[len(pre) + 1:fixed] == self.tail, "template layout"
        else:
            fixed = len(pre)
            assert body[:fixed] == pre, "template layout"
        self.pre, self.kids = pre, body[fixed:]

    def granules(self, rt):
        return 2 if self.sense == "backward" else xf.granule_count(self.gran, rt.dims, self.block)

    def expanded(self, g, arrs):
        if not self.arrays:
            return self.raw
        body = self.pre + enc_uv(g) + arrs[0] + self.tail + (arrs[1] if self.arrays == 2 else b"") + self.kids
        return enc_record(T["BOUND"], 1, body)

    def expanded_len(self, g):
        if not self.arrays:
            return len(self.raw)
        return rec_len(T["BOUND"], self.body_len - 1 + uvlen(g) + g * MSIZE[self.mt] * self.arrays)


class PT:
    """PROV template: an INPUTS shell (n = 0) marks a lineage slot; no version-1 SEED."""
    __slots__ = ("raw", "diag", "op", "fixed", "kids", "shell_kids", "has_inputs", "has_seed_type", "body_len", "shell_len")

    def __init__(self, raw, diag, body):
        self.raw, self.diag, self.op, self.body_len = raw, diag, diag["op"], len(body)
        self.fixed = enc_uv(xf.ORIGINS.index(diag["origin"])) + bytes.fromhex(diag["producer"]) + xf.enc_str(diag["op"])
        assert body[:len(self.fixed)] == self.fixed, "template layout"
        self.kids, pos, self.shell_kids, self.shell_len = [], len(self.fixed), None, 0
        while pos < len(body):
            t, v, bs, be, st = read_header(body, pos, len(body))
            self.kids.append((t, body[st:be]))
            if t == T["INPUTS"] and v == 1 and "inputs" in diag:
                self.shell_kids, self.shell_len = body[bs + 1:be], be - st
            pos = be
        self.has_inputs = "inputs" in diag
        self.has_seed_type = any(t == T["SEED"] for t, _ in self.kids)

    def expanded(self, inputs, seed):
        if inputs is None and seed is None:
            return self.raw
        kids = []
        for t, r in self.kids:
            if t == T["INPUTS"] and inputs is not None:
                kids.append((t, enc_record(t, 1, enc_uv(len(inputs)) + b"".join(inputs) + self.shell_kids)))
                inputs = None
            else:
                kids.append((t, r))
        if seed is not None:
            kids.append((T["SEED"], enc_record(T["SEED"], 1, seed)))
        kids.sort(key=lambda x: x[0])
        return enc_record(T["PROV"], 1, self.fixed + b"".join(r for _, r in kids))

    def expanded_len(self, k, seed):
        body = self.body_len
        if k is not None:
            body += rec_len(T["INPUTS"], uvlen(k) + 32 * k + len(self.shell_kids)) - self.shell_len
        if seed is not None:
            body += rec_len(T["SEED"], len(seed))
        return rec_len(T["PROV"], body)


class XT:
    """VEXT template: the value-level children (a DIGEST shell with a zero digest, NOTEs, unknown ones)."""
    __slots__ = ("raw", "dg_kids", "dg_diag", "kids", "notes", "unknown")

    def __init__(self, raw, dg_kids, dg_diag, kids, notes, unknown):
        self.raw, self.dg_kids, self.dg_diag, self.kids, self.notes, self.unknown = raw, dg_kids, dg_diag, kids, notes, unknown

    def digest_rec(self, hexd):
        return enc_record(T["DIGEST"], 1, enc_uv(1) + hexd + self.dg_kids)


# Parsed templates. A prototype optimisation, not part of the format. Templates parsed while decoding a group are
# staged in that call's own dict and committed here only once the group is accepted; this store is an LRU bounded by an
# estimate of its bytes, so a long-running reader fed refused groups retains nothing of them (review 2, R7d).
_TCACHE = OrderedDict()
_TCACHE_SIZE = [0]
TCACHE_MAX = 8 << 20


def _tc_size(key):
    return 3 * len(key[1]) + 512


def _tcache_commit(staged):
    for key, o in staged.items():
        if key in _TCACHE or _tc_size(key) > TCACHE_MAX // 8:
            continue
        _TCACHE[key] = o
        _TCACHE_SIZE[0] += _tc_size(key)
    while _TCACHE_SIZE[0] > TCACHE_MAX:
        k, _ = _TCACHE.popitem(last=False)
        _TCACHE_SIZE[0] -= _tc_size(k)


def parse_template(t, raw, staged=None):
    """Parse one template record (bytes of a complete record) into RT/BT/PT/XT; E_* as a reader would report.
    staged: the caller's own cache (one decode or encode call); new entries go there, never straight into _TCACHE."""
    key = (t, raw)
    hit = _TCACHE.get(key)
    if hit is not None:
        _TCACHE.move_to_end(key)
        return hit
    if staged is not None:
        hit = staged.get(key)
        if hit is not None:
            return hit
    buf = memoryview(raw)
    _, _, bs, be, _ = read_header(buf, 0, len(raw))
    body = raw[bs:be]
    if t == T["REPR"]:
        o = RT(raw, _d3(xf.parse_body, t, buf, bs, be, xf.Ctx(), 2))
    elif t == T["BOUND"]:
        d = _d3(xf.parse_body, t, buf, bs, be, xf.Ctx(), 2)
        if d["kind"] in MAG_KINDS and (d.get("eps") or d.get("mu")):
            raise XFError("E_DOMAIN", "template BOUND carries magnitudes (count must be 0)", 0)
        o = BT(raw, d, body)
    elif t == T["PROV"]:
        d = _d3(xf.parse_body, t, buf, bs, be, xf.Ctx(), 2)
        if "seed" in d:
            raise XFError("E_DOMAIN", "PROV template holds a version-1 SEED (seeds come from SEEDS)", 0)
        if "inputs" in d and d["inputs"]["digests"]:
            raise XFError("E_DOMAIN", "PROV template INPUTS must be empty (digests come from LINKS)", 0)
        o = PT(raw, d, body)
    else:
        o = parse_vext(buf, bs, be, raw)
    if staged is not None:
        staged[key] = o
    return o


def parse_vext(buf, bs, be, raw):
    got = {}

    def on_body(t, cbs, cbe, st):
        if t == T["DIGEST"]:
            d = _d3(xf.parse_body, t, buf, cbs, cbe, xf.Ctx(), 3)
            if d["hex"] != "00" * 32:
                raise XFError("E_DOMAIN", "VEXT DIGEST shell must hold 32 zero bytes", st)
            got["dg"] = (bytes(buf[cbs + 33:cbe]), d)
        else:
            got.setdefault("txt", {})[st] = xf.parse_body(t, buf, cbs, cbe, xf.Ctx(), 3)["text"]

    ch = children(buf, bs, be, V_ALLOWED, V_REPEAT, on_body)
    if not ch:
        raise XFError("E_DOMAIN", "empty VEXT (use selector 0)", bs)
    kids, notes, unknown, pos = [], [], [], bs
    for t, r, skip in ch:
        if t == T["DIGEST"] and skip is None:
            pos += len(r)
            continue
        kids.append((t, r))
        if t == T["NOTE"]:
            notes.append(skip if skip is not None else got["txt"][pos])
        else:
            unknown.append(skip)
        pos += len(r)
    dg = got.get("dg")
    return XT(raw, dg[0] if dg else None, dg[1] if dg else None, kids, notes, unknown)


# ------------------------------------------------------------------------ members --

class Mem:
    """One member: its templates, data, magnitudes (raw bytes per array), inputs (32-byte digests) and seed.
    bad_digest: the source value carried a DIGEST that does not match its REPR + DATA (SPEC 6.6); such a value is
    never a group member (inside a group DIGEST is derived), see encode()."""
    __slots__ = ("rt", "bt", "pt", "xt", "data", "mags", "inputs", "seed", "_dig", "g", "_mx", "bad_digest")

    def __init__(self, rt, bt, pt, xt, data, mags, inputs, seed):
        self.rt, self.bt, self.pt, self.xt, self.data = rt, bt, pt, xt, data
        self.mags, self.inputs, self.seed, self._dig = mags, inputs, seed, None
        self.g = bt.granules(rt) if bt.arrays else 0
        self._mx, self.bad_digest = None, False

    def digest(self):
        if self._dig is None:
            self._dig = sha(self.rt.canon, enc_record(T["DATA"], 1, self.data))
        return self._dig

    def value_record(self, with_seed=True):
        """The member's expansion X_j as a draft.2 VALUE record (DESIGN.md sec 2.2). with_seed=False is a diagnostic
        only: the group root covers X_j with its seed (sec 5.1)."""
        kids = [(T["REPR"], self.rt.raw), (T["BOUND"], self.bt.expanded(self.g, self.mags)),
                (T["PROV"], self.pt.expanded(self.inputs, self.seed if with_seed else None)),
                (T["DATA"], enc_record(T["DATA"], 1, self.data))]
        if self.xt is not None:
            if self.xt.dg_kids is not None:
                kids.append((T["DIGEST"], self.xt.digest_rec(self.digest())))
            kids.extend(self.xt.kids)
        kids.sort(key=lambda x: x[0])
        return enc_record(T["VALUE"], 1, b"".join(r for _, r in kids))

    def value_len(self):
        n = len(self.rt.raw) + self.bt.expanded_len(self.g) + rec_len(T["DATA"], len(self.data))
        n += self.pt.expanded_len(len(self.inputs) if self.inputs is not None else None, self.seed)
        if self.xt is not None:
            if self.xt.dg_kids is not None:
                n += rec_len(T["DIGEST"], 33 + len(self.xt.dg_kids))
            n += sum(len(r) for _, r in self.xt.kids)
        return rec_len(T["VALUE"], n)

    def rich(self):
        rep = {k: copy.deepcopy(v) for k, v in self.rt.diag.items() if k != "t"}
        bd = copy.deepcopy(self.bt.diag)
        if self.bt.arrays:
            a0 = mags_diag(self.mags[0], self.bt.mt, self.g)
            if self.bt.kind == "dist.moments":
                bd["mu"], bd["sigma"] = a0, mags_diag(self.mags[1], self.bt.mt, self.g)
            else:
                bd["eps"] = a0
        pd = self.pt.diag
        p = {k: pd[k] for k in ("origin", "producer", "op")}
        if self.pt.has_inputs:
            p["inputs"] = [d.hex() for d in self.inputs]
            ich = {c: copy.deepcopy(pd["inputs"][c]) for c in ("notes", "unknown") if pd["inputs"].get(c)}
            if ich:
                p["inputs_children"] = ich
        if self.seed is not None:
            p["seed"] = self.seed.hex()
        if "verified" in pd:
            p["verified"] = copy.deepcopy(pd["verified"])
        for c in ("notes", "unknown"):
            if pd.get(c):
                p[c] = copy.deepcopy(pd[c])
        out = {"repr": rep, "bound": bd, "prov": p, "data": self.data}
        if self.xt is not None:
            if self.xt.dg_kids is not None:
                dg = {"hex": self.digest().hex()}
                for c in ("notes", "unknown"):
                    if self.xt.dg_diag.get(c):
                        dg[c] = copy.deepcopy(self.xt.dg_diag[c])
                out["digest"] = dg
            if self.xt.notes:
                out["notes"] = copy.deepcopy(self.xt.notes)
            if self.xt.unknown:
                out["unknown"] = copy.deepcopy(self.xt.unknown)
        return out


# ------------------------------------------------------------------------ the canonical GROUP (CANON) --

def mth(leaf_hashes):
    """RFC 6962 Merkle Tree Hash over leaf hashes (each already SHA-256(0x00 || leaf))."""
    n = len(leaf_hashes)
    if n == 1:
        return leaf_hashes[0]
    k = 1 << ((n - 1).bit_length() - 1)
    return sha(b"\x01", mth(leaf_hashes[:k]), mth(leaf_hashes[k:]))


def group_root(mems, _retained=()):
    """The group digest (DESIGN.md sec 5.1): SHA-256 over DOMAIN, n and the Merkle root of the ordered expansions X_j,
    seeds included. Safe-to-ignore GROUP children that a v1 reader does not know are outside it (as SPEC 6.6 leaves
    safe-to-ignore records out of DIGEST); the second argument is accepted and ignored.
    Unkeyed: it detects accidental corruption and reader divergence, and lets a party that already holds an authenticated
    copy check content against it. It does NOT detect deliberate modification by anyone who can rewrite the group and
    recompute it; that needs a signature, a MAC under a key the intermediary lacks, or an authenticated channel."""
    leaves = [sha(b"\x00", m.value_record()) for m in mems]
    return sha(DOMAIN, enc_uv(len(mems)), mth(leaves))


def seeds_body(seeds):
    """Canonical SEEDS body for the members' seeds (None = no seed), or None when no member has a seed.
    Form 1's counter is arbitrary-width big-endian addition modulo 2^(8w) (DESIGN.md sec 2.6)."""
    if all(s is None for s in seeds):
        return None
    if all(s is not None for s in seeds):
        if all(s == seeds[0] for s in seeds):
            return enc_uv(2) + enc_uv(len(seeds[0])) + seeds[0]
        w = len(seeds[0])
        if len(seeds) >= 2 and 1 <= w <= 32 and all(len(s) == w for s in seeds):
            mod, s0 = 1 << (8 * w), int.from_bytes(seeds[0], "big")
            if all(int.from_bytes(s, "big") == (s0 + j) % mod for j, s in enumerate(seeds)):
                return enc_uv(1) + enc_uv(w) + seeds[0]
    return enc_uv(0) + b"".join(enc_uv(0) if s is None else enc_uv(len(s) + 1) + s for s in seeds)


def canon(mems, retained=(), root=None, gv=None):
    """CANON_gv(expansion, retained unknown safe-to-ignore children) -> (the one GROUP record, root) (DESIGN.md sec 4).
    gv: the GROUP version, whose frozen encoding alternatives CANON uses (default: the writer's profile)."""
    gv = writer_version() if gv is None else gv
    if any(m.bad_digest for m in mems):
        raise ValueError("a value whose DIGEST does not match its content cannot be a group member (DESIGN.md sec 2.2)")
    n = len(mems)
    lists = [[], [], [], []]
    index = [{}, {}, {}, {}]
    sels = [[], [], [], []]
    for m in mems:
        for f, tp in enumerate((m.rt, m.bt, m.pt, m.xt)):
            if f == 3 and tp is None:
                sels[3].append(0)
                continue
            i = index[f].get(tp.raw)
            if i is None:
                i = index[f][tp.raw] = len(lists[f])
                lists[f].append(tp)
            sels[f].append(i + (1 if f == 3 else 0))
    kids = [(T["REPR"], t.raw) for t in lists[0]] + [(T["BOUND"], t.raw) for t in lists[1]]
    kids += [(T["PROV"], t.raw) for t in lists[2]] + [(VEXT, t.raw) for t in lists[3]]
    first = {}
    for i, m in enumerate(mems):
        first.setdefault(m.digest(), i)
    dtab, dix, links = [], {}, []
    for m in mems:
        if m.inputs is None:
            continue
        links.append(enc_uv(len(m.inputs)))
        for d in m.inputs:
            i = first.get(d)
            if i is not None:
                links.append(enc_uv(2 * i))
            else:
                k = dix.get(d)
                if k is None:
                    k = dix[d] = len(dtab)
                    dtab.append(d)
                links.append(enc_uv(2 * k + 1))
    if dtab:
        kids.append((DTAB, enc_record(DTAB, 1, b"".join(dtab))))
    for f in range(4):
        L = len(lists[f]) + (1 if f == 3 else 0)
        if L >= 2:
            kids.append((SEL, enc_record(SEL, 1, enc_uv(f) + pack_bits(sels[f], (L - 1).bit_length()))))
    users_of = [[] for _ in lists[1]]
    for j, m in enumerate(mems):
        users_of[sels[1][j]].append(m)
    for ti, bt in enumerate(lists[1]):
        if not bt.arrays:
            continue
        users = users_of[ti]
        G = sum(m.g for m in users)
        if G == 0:
            continue
        adm = pow2_admissible(bt.mt, bt, users, gv)
        for a in range(bt.arrays):
            colb = b"".join(m.mags[a] for m in users)
            col = list(struct.unpack(f"<{G}{MUFMT[bt.mt]}", colb))
            mode, body = choose_mode(col, bt.mt, G, iter_maxima(users, bt) if adm else None)
            kids.append((MAGS, enc_record(MAGS, 1, enc_uv(ti) + enc_uv(a) + enc_uv(mode) + body)))
    if links:
        kids.append((LINKS, enc_record(LINKS, 1, b"".join(links))))
    sb = seeds_body([m.seed for m in mems])
    if sb is not None:
        kids.append((SEEDS, enc_record(SEEDS, 1, sb)))
    kids.append((PAYLOAD, enc_record(PAYLOAD, 1, b"".join(m.data for m in mems))))
    kids.extend((t, r) for t, r in retained)
    kids.sort(key=lambda x: x[0])
    if root is None:
        root = group_root(mems)
    return enc_record(GROUP, gv, enc_uv(n) + enc_uv(1) + root + b"".join(r for _, r in kids)), root


def expansion_size(mems):
    return sum(m.value_len() for m in mems)


def exp_limit(body_len):
    return min(EXP_RATIO * body_len, EXP_MAX)


# ------------------------------------------------------------------------ GROUP decoder --

def parse_group(buf, bs, be, start, gv=1):
    """Decode one GROUP record body of version gv; returns (members, info). Error precedence: DESIGN.md sec 3.
    Templates parsed here are staged in info["_staged"]; the caller commits them to _TCACHE only if it accepts the group."""
    L = be - bs
    if L > MAX_GROUP_LEN:
        raise XFError("E_LIMIT", "GROUP longer than 2^26 bytes", start)
    pos = bs
    n, pos = dec_uv(buf, pos, be)
    if n == 0:
        raise XFError("E_DOMAIN", "GROUP with no members", bs)
    if n > MAX_N:
        raise XFError("E_LIMIT", "more than 2^20 members", bs)
    if n > be - pos:
        raise XFError("E_LIMIT", "member count exceeds the bytes present", bs)
    alg, pos = dec_uv(buf, pos, be)
    if alg != 1:
        raise XFError("E_DOMAIN", "group digest alg", bs)
    root, pos = xf.take(buf, pos, be, 32, "group digest")
    st = {"lists": [[], [], [], []], "keys": [set(), set(), set(), set()], "dtab": [], "sels": {}, "last_sel": -1,
          "mags": {}, "last_mag": (-1, -1), "links": None, "seeds": None, "payload": None, "resolved": False}
    local = {}

    def resolve():
        st["resolved"] = True
        R, B, P, X = st["lists"]
        for nm, lst in (("REPR", R), ("BOUND", B), ("PROV", P)):
            if not lst:
                raise XFError("E_MISSING", f"no {nm} template", be)
        Ls = [len(R), len(B), len(P), len(X) + 1]
        for f in range(4):
            if Ls[f] >= 2 and f not in st["sels"]:
                raise XFError("E_MISSING", f"SEL for field {f}", be)
        sel = [st["sels"].get(f, [0] * n) for f in range(4)]
        st["sel"] = sel
        total = 0
        for j in range(n):
            rt, bt, pt = R[sel[0][j]], B[sel[1][j]], P[sel[2][j]]
            if bt.arrays:
                if bt.sense == "backward":
                    if pt.op != "linalg.solve" or bt.gran != "tensor":
                        raise XFError("E_DOMAIN", f"member {j}: backward sense only for linalg.solve, tensor", be)
                elif bt.gran == "block" and len(bt.block) != rt.rank:
                    raise XFError("E_SHAPE", f"member {j}: bound block rank", be)
            total += rt.dsize
            if total > L:
                raise XFError("E_TRUNCATED", "members' data exceed the GROUP body", be)
        G, users = {}, [[] for _ in B]
        for j in range(n):
            ti = sel[1][j]
            users[ti].append(j)
            if B[ti].arrays:
                G[ti] = G.get(ti, 0) + B[ti].granules(R[sel[0][j]])
        st["G"], st["P"], st["users"] = G, total, users

    def before_body(t):
        if not st["resolved"] and t > SEL:
            resolve()

    def on_body(t, cbs, cbe, cst):
        if t in (T["REPR"], T["BOUND"], T["PROV"], VEXT):
            f = {T["REPR"]: 0, T["BOUND"]: 1, T["PROV"]: 2, VEXT: 3}[t]
            raw = bytes(buf[cst:cbe])
            tp = parse_template(t, raw, local)
            if raw in st["keys"][f]:
                raise XFError("E_DUPLICATE", f"identical {NEW.get(t) or xf.NAME[t]} template", cst)
            st["keys"][f].add(raw)
            st["lists"][f].append(tp)
        elif t == DTAB:
            k = cbe - cbs
            if k == 0:
                raise XFError("E_DOMAIN", "empty DTAB", cst)
            if k % 32:
                raise XFError("E_LENGTH", "DTAB length not a multiple of 32", cst)
            ds = [bytes(buf[p:p + 32]) for p in range(cbs, cbe, 32)]
            if len(set(ds)) != len(ds):
                raise XFError("E_DUPLICATE", "DTAB entries repeat", cst)
            st["dtab"] = ds
        elif t == SEL:
            f, p = dec_uv(buf, cbs, cbe)
            if f > 3:
                raise XFError("E_DOMAIN", "SEL field", cst)
            if f < st["last_sel"]:
                raise XFError("E_ORDER", "SEL fields out of order", cst)
            if f == st["last_sel"]:
                raise XFError("E_DUPLICATE", "SEL field repeated", cst)
            st["last_sel"] = f
            Lf = len(st["lists"][f]) + (1 if f == 3 else 0)
            if Lf < 2:
                raise XFError("E_DOMAIN", "SEL for a field with one choice", cst)
            ix, p = read_packed(buf, p, cbe, n, (Lf - 1).bit_length(), Lf, "E_REF", "selector index", cst)
            if p != cbe:
                raise XFError("E_LENGTH", "SEL trailing bytes", cst)
            st["sels"][f] = ix
        elif t == MAGS:
            parse_mags(cbs, cbe, cst)
        elif t == LINKS:
            parse_links(cbs, cbe, cst)
        elif t == SEEDS:
            parse_seeds(cbs, cbe, cst)
        elif t == PAYLOAD:
            if cbe - cbs != st["P"]:
                raise XFError("E_LENGTH", "PAYLOAD length", cst)
            st["payload"] = (cbs, cbe)

    def parse_mags(cbs, cbe, cst):
        B = st["lists"][1]
        ti, p = dec_uv(buf, cbs, cbe)
        if ti >= len(B):
            raise XFError("E_REF", "MAGS template index", cst)
        bt = B[ti]
        if not bt.arrays:
            raise XFError("E_DOMAIN", "MAGS for a bound kind without magnitudes", cst)
        a, p = dec_uv(buf, p, cbe)
        if a >= bt.arrays:
            raise XFError("E_DOMAIN", "MAGS array", cst)
        if (ti, a) < st["last_mag"]:
            raise XFError("E_ORDER", "MAGS out of order", cst)
        if (ti, a) == st["last_mag"]:
            raise XFError("E_DUPLICATE", "MAGS repeated", cst)
        st["last_mag"] = (ti, a)
        G = st["G"].get(ti, 0)
        if G == 0:
            raise XFError("E_DOMAIN", "MAGS for a template with no granules", cst)
        mode, p = dec_uv(buf, p, cbe)
        mt, ms = bt.mt, MSIZE[bt.mt]
        if mode > POW2M or (mode == E8PACK and mt != 4):
            raise XFError("E_DOMAIN", "MAGS mode", cst)
        if mode == POW2M:
            users = st["users"][ti]
            R = st["lists"][0]
            rule = GROUP_VERSIONS[gv]
            if rule == "off" or (rule == "e8" and mt != 4) or bt.sense != "forward" or \
                    any(R[st["sel"][0][j]].etype not in FLOAT_ET for j in users):
                raise XFError("E_DOMAIN", "POW2 not admissible for this column", cst)

        def magv(p):
            raw, p = xf.take(buf, p, cbe, ms, "magnitude")
            u = int.from_bytes(raw, "little")
            if not mag_ok(u, mt):
                raise XFError("E_DOMAIN", "magnitude NaN or negative", cst)
            return u, p

        def exceptions(p):
            k, p = dec_uv(buf, p, cbe)
            xf.need(k, 1 + ms, p, cbe, "exceptions")
            out, nxt = [], 0
            for _ in range(k):
                gap, p = dec_uv(buf, p, cbe)
                if gap >= G - nxt:
                    raise XFError("E_SHAPE", "exception position out of range", cst)
                u, p = magv(p)
                out.append((nxt + gap, u))
                nxt = nxt + gap + 1
            return out, p

        # Every mode body is read field by field (DESIGN.md sec 3): a field's domain is checked as it is read, a field
        # that runs past the record is E_TRUNCATED, padding bits are checked after the last packed value, and bytes
        # after the last field are E_LENGTH (below, for every mode).
        if mode == PLAIN:
            k = min(G, (cbe - p) // ms)
            col = list(struct.unpack(f"<{k}{MUFMT[mt]}", bytes(buf[p:p + k * ms])))
            for u in col:
                if not mag_ok(u, mt):
                    raise XFError("E_DOMAIN", "magnitude NaN or negative", cst)
            if k < G:
                raise XFError("E_TRUNCATED", "PLAIN magnitudes run past the record", cst)
            spec, p = (PLAIN, col), p + G * ms
        elif mode == CONST:
            u, p = magv(p)
            exc, p = exceptions(p)
            spec = (CONST, u, exc)
        elif mode == DICT:
            k, p = dec_uv(buf, p, cbe)
            if k < 2 or k > min(G, MAX_DICT):
                raise XFError("E_DOMAIN", "DICT size", cst)
            xf.need(k, ms, p, cbe, "dictionary")
            keys = []
            for _ in range(k):
                u, p = magv(p)
                if keys and u <= keys[-1]:
                    raise XFError("E_ORDER", "DICT entries not ascending", cst)
                keys.append(u)
            ix, p = read_packed(buf, p, cbe, G, (k - 1).bit_length(), k, "E_REF", "DICT index", cst)
            spec = (PLAIN, [keys[i] for i in ix])
        elif mode == E8PACK:
            base, p = xf.take(buf, p, cbe, 1, "base")
            w, p = dec_uv(buf, p, cbe)
            if not 1 <= w <= 8:
                raise XFError("E_DOMAIN", "E8PACK width", cst)
            offs, p = read_packed(buf, p, cbe, G, w, 256 - base[0], "E_DOMAIN", "E8PACK code above 255", cst)
            spec = (PLAIN, [base[0] + o for o in offs])
        else:
            u, p = dec_uv(buf, p, cbe)
            c = unzz(u)
            if not -MAX_C <= c <= MAX_C:
                raise XFError("E_DOMAIN", "POW2 exponent offset", cst)
            exc, p = exceptions(p)
            spec = (POW2M, c, exc)
        if p != cbe:
            raise XFError("E_LENGTH", "MAGS trailing bytes", cst)
        st["mags"][(ti, a)] = spec

    def parse_links(cbs, cbe, cst):
        P_ = st["lists"][2]
        js = [j for j in range(n) if P_[st["sel"][2][j]].has_inputs]
        if not js:
            raise XFError("E_DOMAIN", "LINKS with no lineage slot", cst)
        p, out, nd = cbs, {}, len(st["dtab"])
        for j in js:
            k, p = dec_uv(buf, p, cbe)
            xf.need(k, 1, p, cbe, "inputs")
            items = []
            for _ in range(k):
                code, p = dec_uv(buf, p, cbe)
                if code & 1:
                    if code >> 1 >= nd:
                        raise XFError("E_REF", "DTAB index", cst)
                elif code >> 1 >= n:
                    raise XFError("E_REF", "sibling index", cst)
                items.append(code)
            out[j] = items
        if p != cbe:
            raise XFError("E_LENGTH", "LINKS trailing bytes", cst)
        st["links"] = out

    def parse_seeds(cbs, cbe, cst):
        """SEEDS v1 is understood by every GROUP v1 reader, so a failing SEEDS is a group error, never a rule-8 skip
        (DESIGN.md sec 2.6). Its canonical form is checked with the rest of CANON (sec 3 step 8)."""
        seeds = derive_seeds(buf, cbs, cbe, n, cst)
        P_ = st["lists"][2]
        for j, s in enumerate(seeds):
            if s is not None and P_[st["sel"][2][j]].has_seed_type:
                raise XFError("E_DUPLICATE", "seed for a PROV template that holds a SEED-type record", cst)
        st["seeds"] = seeds

    ch = children(buf, pos, be, G_ALLOWED, G_REPEAT, on_body, before_body, strict=True)
    if not st["resolved"]:
        resolve()
    R, B, P_, X = st["lists"]
    sel = st["sel"]
    # after the child sequence (DESIGN.md sec 3, step 5)
    if st["payload"] is None:
        raise XFError("E_MISSING", "PAYLOAD", be)
    for ti, bt in enumerate(B):
        for a in range(bt.arrays):
            if st["G"].get(ti, 0) and (ti, a) not in st["mags"]:
                raise XFError("E_MISSING", f"MAGS for template {ti} array {a}", be)
    if st["links"] is None and any(P_[sel[2][j]].has_inputs for j in range(n)):
        raise XFError("E_MISSING", "LINKS", be)
    # members, data checks
    mems, off = [], st["payload"][0]
    for j in range(n):
        rt, bt, pt = R[sel[0][j]], B[sel[1][j]], P_[sel[2][j]]
        xt = X[sel[3][j] - 1] if sel[3][j] else None
        data = bytes(buf[off:off + rt.dsize])
        off += rt.dsize
        if rt.etype == "trit5":
            _check_trit5(data, rt.nelem, be)
        seed = st["seeds"][j] if st["seeds"] is not None else None
        m = Mem(rt, bt, pt, xt, data, None, None, seed)
        mems.append(m)
    # inputs counts known now: the expansion limit (step 6), before anything is materialised
    for j, m in enumerate(mems):
        if m.pt.has_inputs:
            m.inputs = st["links"][j]               # codes for now
    E = sum(m.value_len() if m.inputs is None else _value_len_codes(m) for m in mems)
    if E > exp_limit(L):
        raise XFError("E_LIMIT", f"expansion {E} B exceeds {exp_limit(L)} B for a {L} B group", be)
    # materialise magnitudes and inputs
    for ti, bt in enumerate(B):
        if not bt.arrays or not st["G"].get(ti):
            continue
        users = [mems[j] for j in st["users"][ti]]
        G = st["G"][ti]
        for a in range(bt.arrays):
            spec = st["mags"][(ti, a)]
            if spec[0] == PLAIN:
                col = spec[1]
            elif spec[0] == CONST:
                col = [spec[1]] * G
                for i, u in spec[2]:
                    col[i] = u
            else:
                c = spec[1]
                col = [ru_scaled(M, c, bt.mt) for M in iter_maxima(users, bt)]
                for i, u in spec[2]:
                    col[i] = u
            colb = struct.pack(f"<{G}{MUFMT[bt.mt]}", *col)
            ms, q = MSIZE[bt.mt], 0
            for m in users:
                if m.mags is None:
                    m.mags = [None] * bt.arrays
                m.mags[a] = colb[q:q + m.g * ms]
                q += m.g * ms
    for m in mems:
        if m.mags is None:
            m.mags = [b""] * m.bt.arrays
        if m.inputs is not None:
            m.inputs = [st["dtab"][c >> 1] if c & 1 else mems[c >> 1].digest() for c in m.inputs]
    retained = [(t, r) for t, r, skip in ch if skip is not None]
    got = group_root(mems, [r for _, r in retained])             # step 7 (the retained children do not enter the root)
    if got != root:
        raise XFError("E_DIGEST", "group digest does not match the expansion", be)
    rec, _ = canon(mems, retained, root, gv)                     # step 8
    if rec != bytes(buf[start:be]):
        raise XFError("E_NONCANONICAL", "GROUP is not the canonical encoding of its expansion", be)
    return mems, {"n": n, "version": gv, "root": root.hex(), "expansion": E, "length": be - start, "body": L,
                  "retained": [r.hex() for _, r in retained], "_staged": local}


def derive_seeds(buf, cbs, cbe, n, cst):
    """The members' seeds from a SEEDS v1 body (DESIGN.md sec 2.6), field by field. Module-level so that a test can
    model a reader whose SEEDS parser diverges: it runs before the root check, so such a reader reports E_DIGEST."""
    form, p = dec_uv(buf, cbs, cbe)
    if form == 0:
        xf.need(n, 1, p, cbe, "seeds")
        seeds = []
        for _ in range(n):
            k, p = dec_uv(buf, p, cbe)
            if k:
                s, p = xf.take(buf, p, cbe, k - 1, "seed")
                seeds.append(s)
            else:
                seeds.append(None)
    elif form == 1:
        w, p = dec_uv(buf, p, cbe)
        if not 1 <= w <= 32:
            raise XFError("E_DOMAIN", "SEEDS width", cst)
        s0, p = xf.take(buf, p, cbe, w, "seed")
        v0, mod = int.from_bytes(s0, "big"), 1 << (8 * w)            # arbitrary-width big-endian counter
        seeds = [((v0 + j) % mod).to_bytes(w, "big") for j in range(n)]
    elif form == 2:
        k, p = dec_uv(buf, p, cbe)
        s0, p = xf.take(buf, p, cbe, k, "seed")
        seeds = [s0] * n
    else:
        raise XFError("E_DOMAIN", "SEEDS form", cst)
    if p != cbe:
        raise XFError("E_LENGTH", "SEEDS trailing bytes", cst)
    return seeds


def _value_len_codes(m):
    codes = m.inputs
    m.inputs = [b""] * len(codes)
    try:
        return m.value_len()
    finally:
        m.inputs = codes


def _check_trit5(data, ne, off):
    for i, b in enumerate(data):
        if b >= 243:
            raise XFError("E_DOMAIN", "trit5 byte >= 243", off)
        if i == len(data) - 1 and ne % 5:
            if any(dg != 1 for dg in xf.trit_digits(b)[ne % 5:]):
                raise XFError("E_DOMAIN", "trit5 padding not zero trits", off)


# ------------------------------------------------------------------------ stream decoder --

def _check_supported(entries, where, off):
    if len(entries) != 1:
        raise XFError("E_NO_COMMON", f"{where}: no eca.xf entry", off)
    e = entries[0]
    vers = e["versions"] if where == "file" else [{"major": e["major"], "label": e["label"]}]
    if len(vers) != 1:
        raise XFError("E_DOMAIN", "a file stream declares exactly one eca.xf version", off)
    if vers[0] not in READS:
        raise XFError("E_NO_COMMON", f"{where}: eca.xf {vers[0]} not supported", off)
    return vers[0]["label"]


def _group_n(buf, bs, be):
    try:
        n, _ = dec_uv(buf, bs, be)
        return n if 1 <= n <= min(MAX_N, be - bs) else None
    except XFError:
        return None


def walk(b, salvage=False):
    """Yield ('value', RichValue-or-Mem, raw_record|None), ('group', info, None) and, with salvage=True,
    ('refused', report, None) in stream order (file and session streams).
    salvage=False: the strict reader; the first error stops the stream (as the draft.2 reference reader does).
    salvage=True: the per-record refusal of DESIGN.md sec 6.1. Once a GROUP or VALUE record is framed (its header read
    and the stream rules for its position passed), an error in its body, or an unknown GROUP version, refuses that
    record only; the reader reports it and continues with the next record. Framing errors, HELLO/SELECT/DEFS errors and
    positional errors stop the stream."""
    buf, pos, end = memoryview(b), 0, len(b)
    if end == 0:
        raise XFError("E_FIRST", "empty stream", 0)
    ctx, first, mode, label, seen_select = xf.Ctx(), True, None, None, False
    while pos < end:
        t, v, bs, be, start = read_header(buf, pos, end)
        pos = be
        if first and t != T["HELLO"]:
            raise XFError("E_FIRST", "stream must start with HELLO", start)
        if label == LABEL3 and t in RESERVED_TWINS:
            e = XFError("E_UNEXPECTED", f"type {t}: reserved (the safe-to-ignore twin of GROUP or VALUE)", start)
            if not salvage:
                raise e
            yield "refused", {"offset": start, "length": be - start, "type": t, "code": e.code, "detail": e.detail,
                              "n": None}, None
            continue
        d3 = label in (None, LABEL3)  # before the version is fixed a draft.3 reader knows its own types
        known = t in xf.KNOWN_VERSIONS or (d3 and t in NEW)
        top = t in (T["HELLO"], T["SELECT"], T["VALUE"], T["DEFS"], T["ERROR"]) or (d3 and t == GROUP)
        if not known or not top:
            if xf.is_ignorable(t):
                first = False
                continue
            raise XFError("E_UNKNOWN_CRITICAL" if not known else "E_UNEXPECTED", f"type {t}", start)
        if t == GROUP:
            if v not in READ_VERSIONS:                  # a GROUP version this reader does not know: refused, not misread
                e = XFError("E_VERSION", f"GROUP v{v}", start)
                if not salvage:
                    raise e
                first = False
                yield "refused", {"offset": start, "length": be - start, "type": t, "version": v, "code": e.code,
                                  "detail": e.detail, "n": _group_n(buf, bs, be)}, None
                continue
        elif v != 1:
            if xf.is_ignorable(t):
                continue
            raise XFError("E_VERSION", f"type {t} v{v}", start)
        if t in (T["VALUE"], T["DEFS"], GROUP) and label is None:
            raise XFError("E_UNEXPECTED", "value before the eca.xf version is fixed", start)
        if t == GROUP:
            first = False
            try:
                mems, info = parse_group(buf, bs, be, start) if v == 1 else parse_group(buf, bs, be, start, v)
            except XFError as e:
                if not salvage:
                    raise
                yield "refused", {"offset": start, "length": be - start, "type": t, "version": v, "code": e.code,
                                  "detail": e.detail, "n": _group_n(buf, bs, be)}, None
                continue
            _tcache_commit(info.pop("_staged", {}))          # an accepted group's templates only
            yield "group", info, None
            for m in mems:
                yield "value", m, None
            continue
        if t == T["HELLO"] and not first:
            raise XFError("E_UNEXPECTED", "second HELLO", start)
        if t == T["SELECT"] and (mode == "file" or seen_select):
            raise XFError("E_UNEXPECTED", "SELECT in a file stream, or a second SELECT", start)
        try:
            obj = _d3(xf.parse_body, t, buf, bs, be, ctx, 1) if label == LABEL3 else xf.parse_body(t, buf, bs, be, ctx, 1)
        except XFError as e:
            if not (salvage and t == T["VALUE"]):
                raise
            yield "refused", {"offset": start, "length": be - start, "type": t, "code": e.code, "detail": e.detail,
                              "n": 1}, None
            first = False
            continue
        if t == T["HELLO"]:
            mode = obj["role"]
            if mode == "file":
                label = _check_supported([o for o in obj["offers"] if o["contract"] == "eca.xf"], "file", start)
        elif t == T["SELECT"]:
            seen_select = True
            label = _check_supported([c for c in obj["choices"] if c["contract"] == "eca.xf"], "select", start)
        elif t == T["VALUE"]:
            yield "value", (obj, list(ctx.reprs), list(ctx.provs)), bytes(buf[start:be])
        first = False


def _rich(x):
    return x.rich() if isinstance(x, Mem) else S.from_xf_value(*x)


def decode(b):
    """The strict reader: every value in stream order; the first error (of any record) raises. A list of RichValues
    cannot carry a refusal, so a reader that salvages uses decode_report()."""
    return [_rich(x) for kind, x, _ in walk(b) if kind == "value"]


def decode_report(b):
    """The salvaging reader (DESIGN.md sec 6.1). Returns {"items": [("value", RichValue) | ("refused", report)] in
    stream order, "values": [...], "refused": [...]}. A report gives the record's stream offset, length, type, error code
    and member count n (None when n itself is unreadable). Values in refused records are not delivered; a coordinator
    MUST NOT commit a delivered value whose INPUTS cite a digest it cannot resolve to a delivered or otherwise
    accepted value while any refusal is outstanding (sec 6.1): such a value may depend on a refused one."""
    items = []
    for kind, x, _ in walk(b, salvage=True):
        if kind == "value":
            items.append(("value", _rich(x)))
        elif kind == "refused":
            items.append(("refused", x))
    return {"items": items, "values": [x for k, x in items if k == "value"],
            "refused": [x for k, x in items if k == "refused"]}


def expand(b):
    """Every value's expanded draft.2 VALUE record, in order. A GROUP member gives its expansion X_j (seeds included).
    An inline draft.2 VALUE gives its own record, byte for byte: a value that uses REPR_REF or PROV_REF keeps its
    references (resolve them against the stream's DEFS, as in draft.2), so the reference records' children survive."""
    return [x.value_record() if isinstance(x, Mem) else raw for kind, x, raw in walk(b) if kind == "value"]


def groups(b):
    """Per GROUP: n, version, root, expansion, length, body, and its retained unknown safe-to-ignore children (hex), which
    belong to no value: a relay applies Rule 5.2/5.3 to them knowingly (encode_group carries them)."""
    return [x for kind, x, _ in walk(b) if kind == "group"]


# ------------------------------------------------------------------------ encoder --

def _mag_raw(xs, mt):
    """Raw bytes of magnitudes (diagnostic floats / 'inf'), rounded up into mt as draft.2 enc_mag does."""
    if mt == 4:
        return b"".join(xf.enc_mag(xf._num(x), 4) for x in xs)
    fl = [xf._num(x) for x in xs]
    for x in fl:
        if not x >= 0 or (x == 0 and struct.pack("<d", x)[7] & 0x80):
            raise ValueError("magnitude must be >= 0, not NaN, not -0")
    if mt == 1:
        return struct.pack(f"<{len(fl)}d", *fl)
    ch = "f" if mt == 2 else "e"
    try:
        b = struct.pack(f"<{len(fl)}{ch}", *fl)
        if list(struct.unpack(f"<{len(fl)}{ch}", b)) == fl:
            return b
    except OverflowError:
        pass
    return b"".join(xf.enc_mag(x, mt) for x in fl)


def member_of(v, staged=None):
    """RichValue -> (Mem, draft.2 diagnostic VALUE). staged: the encode call's template cache.
    The member's bad_digest is set when the value carries a DIGEST that does not match its REPR + DATA (SPEC 6.6)."""
    xv = S.to_xf_value(v)
    rt = parse_template(T["REPR"], xf.enc_repr(xv["repr"]), staged)
    bd = xv["bound"]
    arrs = []
    if bd["kind"] in MAG_KINDS:
        mt = xf.MTYPE_CODE[bd["mtype"]]
        shell = dict(bd)
        if bd["kind"] == "dist.moments":
            arrs = [_mag_raw(bd["mu"], mt), _mag_raw(bd["sigma"], mt)]
            shell["mu"], shell["sigma"] = [], []
        else:
            arrs = [_mag_raw(bd["eps"], mt)]
            shell["eps"] = []
    else:
        shell = bd
    bt = parse_template(T["BOUND"], xf.enc_bound(shell), staged)
    pv = dict(xv["prov"])
    inputs = seed = None
    if "inputs" in pv:
        inputs = [bytes.fromhex(d) for d in pv["inputs"]["digests"]]
        pv["inputs"] = dict(pv["inputs"], digests=[])
    if "seed" in pv:
        seed = bytes.fromhex(pv.pop("seed"))
    pt = parse_template(T["PROV"], xf.enc_prov(pv), staged)
    xt = None
    if "digest" in xv or xv.get("notes") or xv.get("unknown"):
        parts = []
        if "digest" in xv:
            dg = xv["digest"]
            parts.append((T["DIGEST"], enc_record(T["DIGEST"], 1, enc_uv(1) + bytes(32) + xf.enc_children([], dg))))
        xt = parse_template(VEXT, enc_record(VEXT, 1, xf.enc_children(parts, xv)), staged)
    m = Mem(rt, bt, pt, xt, bytes(v["data"]), arrs, inputs, seed)
    if bt.arrays and len(arrs[0]) != m.g * MSIZE[bt.mt]:
        raise ValueError("magnitude count does not match the granules (invalid draft.2 value)")
    if pt.has_seed_type and seed is not None:
        raise ValueError("two SEED records (invalid draft.2 value)")
    if "digest" in xv and xv["digest"]["hex"] != m.digest().hex():
        m.bad_digest = True
    return m, xv


def _hello(label):
    return xf.enc_message({"t": "HELLO", "role": "file", "nonce": "00" * 16,
                           "offers": [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": label}]}]}, [])


def group_fits(n, body_len, expansion):
    """Every limit a reader enforces on a GROUP (DESIGN.md sec 3 steps 1, 2 and 6; sec 7). The encoder checks all of
    them before it emits a group, so it never writes a group its own reader rejects."""
    return body_len <= MAX_GROUP_LEN and n <= MAX_N and n <= body_len - uvlen(n) and expansion <= exp_limit(body_len)


def _emit(mems, xvs, pol, out, gv):
    """Encode a run of members: a GROUP if it is within every reader limit and (unless forced) is smaller than inline.
    Otherwise halve the run (F1, partition); one member that still does not fit goes inline."""
    if not mems:
        return
    rec, _ = canon(mems, (), None, gv)
    _, _, bs, be, _ = read_header(rec, 0, len(rec))
    if not group_fits(len(mems), be - bs, expansion_size(mems)):
        if len(mems) == 1:
            out.append(("v", xf.enc_value(xvs[0], [])))
            return
        h = len(mems) // 2
        _emit(mems[:h], xvs[:h], pol, out, gv)
        _emit(mems[h:], xvs[h:], pol, out, gv)
        return
    if not pol["force"]:
        inl = [xf.enc_value(x, []) for x in xvs]
        if sum(map(len, inl)) <= len(rec):
            out.extend(("v", r) for r in inl)
            return
    out.append(("g", rec))


def encode(values, policy=None):
    """Values -> a file stream. The encoder never changes a value. A value whose DIGEST does not match its content
    (SPEC 6.6) is sent inline, unchanged, so every reader refuses it with E_DIGEST as in draft.2: inside a group DIGEST
    is derived from REPR and DATA, so grouping it would hide the mismatch (review 1, R8)."""
    pol = dict(DEFAULT_POLICY, **(policy or {}))
    gv = writer_version()
    staged = {}
    out, run, xvs, pay = [], [], [], 0
    for v in values:
        m, xv = member_of(v, staged)
        if m.bad_digest or (len(m.data) > pol["inline_bytes"] and not pol["force"]):
            _emit(run, xvs, pol, out, gv)
            run, xvs, pay = [], [], 0
            out.append(("v", xf.enc_value(xv, [])))
            continue
        if run and (len(run) >= min(pol["max_members"], MAX_N) or pay + len(m.data) > pol["max_payload"]):
            _emit(run, xvs, pol, out, gv)
            run, xvs, pay = [], [], 0
        run.append(m)
        xvs.append(xv)
        pay += len(m.data)
    _emit(run, xvs, pol, out, gv)
    label = LABEL3 if any(k == "g" for k, _ in out) else "draft.2"
    return _hello(label) + b"".join(r for _, r in out)


def encode_group(values, retained=(), gv=None):
    """Exactly one GROUP holding `values`, with `retained` unknown safe-to-ignore GROUP children (raw records, or hex as
    groups() reports them) carried verbatim: for a relay that re-encodes a group without changing its members and keeps
    its unknown children (Rule 5.2). Raises ValueError if the group would break a reader limit or a value cannot be a
    member. The root does not cover retained children, so it is the root of the same members without them."""
    gv = writer_version() if gv is None else gv
    staged = {}
    ms = [member_of(v, staged)[0] for v in values]
    kids = []
    for r in retained:
        r = bytes.fromhex(r) if isinstance(r, str) else bytes(r)
        t, _, _, _, _ = read_header(r, 0, len(r))
        if t in KNOWN3 or not xf.is_ignorable(t):
            raise ValueError(f"type {t} is not an unknown safe-to-ignore GROUP child")
        kids.append((t, r))
    rec, _ = canon(ms, kids, None, gv)
    _, _, bs, be, _ = read_header(rec, 0, len(rec))
    if not group_fits(len(ms), be - bs, expansion_size(ms)):
        raise ValueError("the group would break a reader limit (DESIGN.md sec 7); partition it (F1)")
    return _hello(LABEL3) + rec
