"""Candidate 'synthesis-xa' (redesign A, "expansion-canonical"): context-free compact GROUPs for eca.xf whose identity,
digests, roots, signatures and attestations are defined on each value's EXPANSION, never on the compact bytes.
A draft.3 proposal; nothing here is adopted.

    NAME                              "synthesis-xa"
    encode(values, policy=None)       -> bytes   (a file stream; draft.2 label when no GROUP is emitted)
    encode_group(values, retained=(), policy=None) -> bytes   (a stream with exactly one GROUP, carrying retained children)
    decode(b)                         -> values  (RichValues, semantics.py; the strict reader: the first refusal stops it)
    decode_report(b)                  -> dict    (the salvaging reader, DESIGN.md sec 6: refusals per member or per record)
    expand(b)                         -> [bytes] the expanded draft.2 VALUE record of every value, in order
    groups(b)                         -> [dict]  per GROUP: n, root, expansion size, length, retained children
    diag(b)                           -> [dict]  a diagnostic form of every record (S-O1, DESIGN.md sec 12)

DESIGN.md (same directory) is the normative text; where this code and DESIGN.md disagree, DESIGN.md wins and the
disagreement is a bug. Standard library only; primitives from the eca.xf reference codec (ref/xf.py).

What differs from 'synthesis' (DESIGN.md sec 0):
  - No canonical compact form. A reader checks each column only for validity in its declared mode; it never asks
    whether another mode, parameter or form would have been shorter. canon() below is the reference ENCODER POLICY
    (deterministic, so tests reproduce), not a reader rule.
  - No GROUP version per mode set. Every column carries a registered mode id. The draft.3 base modes (BASE_MODES) are
    frozen with draft.3 and known to every draft.3 reader; any other mode id is an extension whose must-understand scope
    is the column's dependants (the members whose expansion needs it). A column in a non-base mode carries a witness
    (the leaf hashes of its dependants) unless every member depends on it, so every reader can verify the root.
  - Every delivered value is parsed from the exact expansion bytes X_j that entered the root ("deliver what you hashed").
Writer profile for the ablation: SYN_POW2=all|e8|off (default all) is a WRITER policy only (where the encoder uses POW2).
Reader model: KNOWN_MODES (module variable) is the set of modes this reader implements; tests add RUNS to model a
newer reader, or remove modes to model a reader that lacks them.
"""
from __future__ import annotations

import hashlib
import os
import random
import struct
import sys
from collections import Counter, OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(_REPO, "architecture", "contracts", "exchange-format", "ref"))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import xf  # noqa: E402
from xf import XFError, T, enc_uv, dec_uv, enc_record, read_header  # noqa: E402
import semantics as S  # noqa: E402  (only to convert to and from the harness RichValue form; never for wire decisions)

NAME = "synthesis-xa"
POW2 = os.environ.get("SYN_POW2", "all")          # WRITER policy: where the reference encoder uses POW2
assert POW2 in ("all", "e8", "off"), POW2
READ_VERSIONS = {1}                               # GROUP versions this reader implements (only 1 exists)

# ------------------------------------------------------------------ registry (proposed, provisional) --
GROUP, VEXT, DTAB, SEL, MAGS, LINKS, SEEDS, PAYLOAD = 0x58, 0x5C, 0x60, 0x64, 0x68, 0x6C, 0x71, 0x74
NEW = {GROUP: "GROUP", VEXT: "VEXT", DTAB: "DTAB", SEL: "SEL", MAGS: "MAGS", LINKS: "LINKS", SEEDS: "SEEDS",
       PAYLOAD: "PAYLOAD"}
KNOWN3 = set(xf.KNOWN_VERSIONS) | set(NEW)
TEMPLATES = (T["REPR"], T["BOUND"], T["PROV"], VEXT)
G_ALLOWED = {T["REPR"], T["BOUND"], T["PROV"], VEXT, DTAB, SEL, MAGS, LINKS, SEEDS, PAYLOAD}
G_REPEAT = {T["REPR"], T["BOUND"], T["PROV"], VEXT, SEL, MAGS}
V_ALLOWED = {T["DIGEST"], T["NOTE"]}
V_REPEAT = {T["NOTE"]}
ERROR_CODES = dict(xf.ERROR_CODES)   # no E_NONCANONICAL: the compact layer is not canonical (DESIGN.md sec 4)
UNKNOWN_CODES = ("E_UNKNOWN_CRITICAL", "E_VERSION")   # what a reader reports for an element it does not implement

LABEL3 = "draft.3"
READS = [{"major": 1, "label": "draft.1"}, {"major": 1, "label": "draft.2"}, {"major": 1, "label": LABEL3}]

# Column modes (DESIGN.md sec 4.1). BASE_MODES is the draft.3 registry, frozen with draft.3: every draft.3 reader knows
# these, and whether a column carries a witness depends only on membership in this set, never on a reader's knowledge.
PLAIN, CONST, DICT, E8PACK, POW2M = 0, 1, 2, 3, 4
RUNS = 9                      # EXPERIMENTAL, test only, not proposed: a non-base MAGS mode (run lengths)
MODE_NAME = {PLAIN: "PLAIN", CONST: "CONST", DICT: "DICT", E8PACK: "E8PACK", POW2M: "POW2", RUNS: "RUNS(test)"}
BASE_MODES = {SEL: frozenset({0}), MAGS: frozenset({PLAIN, CONST, DICT, E8PACK, POW2M}), LINKS: frozenset({0}),
              SEEDS: frozenset({0, 1, 2}), PAYLOAD: frozenset({0})}
KNOWN_MODES = {t: set(s) for t, s in BASE_MODES.items()}     # this reader's modes (tests change it)

# limits (DESIGN.md sec 7)
MAX_N = 1 << 20              # members per GROUP
MAX_GROUP_LEN = 1 << 26      # GROUP body bytes
EXP_RATIO, EXP_MAX = 128, 1 << 28   # E <= 128*L and E <= 2^28
MAX_C = 4096                 # |c| of a POW2 rule
MAX_DICT = 1 << 16           # DICT entries
POW2_PROBE = 16              # ENCODER policy only: c* from the first 16 eligible granules
DOMAIN = b"eca.xf/GROUP/1\x00"
# Safe-to-ignore twins of GROUP and VALUE: never assigned in draft.3; E_UNEXPECTED at the top level of a draft.3 stream.
RESERVED_TWINS = {GROUP | 1, GROUP | 3, 0x0C | 1, 0x0C | 3}

MSIZE = {1: 8, 2: 4, 3: 2, 4: 1}
MUFMT = {1: "Q", 2: "I", 3: "H", 4: "B"}
MT_FMT = {1: (11, 1023, 52), 2: (8, 127, 23), 3: (5, 15, 10)}          # (exponent bits, bias, mantissa bits)
E_FMT = {"f64": (11, 1023, 52), "f32": (8, 127, 23), "f16": (5, 15, 10), "bf16": (8, 127, 7)}
E_UFMT = {"f64": "Q", "f32": "I", "f16": "H", "bf16": "H"}
MAG_KINDS = ("abs", "rel", "prob.abs", "prob.rel", "dist.moments")
FLOAT_ET = ("f64", "f32", "f16", "bf16")

DEFAULT_POLICY = {"max_members": 65536, "max_payload": 1 << 20, "inline_bytes": 1 << 16, "force": False,
                  "random": None, "runs": False, "witness": "auto", "mags_modes": None, "mags_modes_t": None}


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
    """Run a draft.2 parser inside a draft.3 structure: a draft.3 record type that the draft.2 reader reports as
    unknown is known in draft.3, so the error is E_UNEXPECTED (SPEC sec 3 rule 4)."""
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


def children(buf, pos, end, allowed, repeatable, on_body):
    """A draft.3 child sequence of a draft.2-style record (VEXT): SPEC sec 3 rules 1-5 and 8 with the draft.3 registry.
    A known safe-to-ignore child that is not allowed, of another version, or whose body fails, is skipped and retained.
    Returns [(t, raw, skipped_rec|None)]."""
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
            if not ign:
                raise XFError("E_UNEXPECTED", f"{NEW.get(t) or xf.NAME.get(t)} not allowed here", st)
            skip = _rec(t, v, buf[bs:be])
        elif v != 1:
            if not ign:
                raise XFError("E_VERSION", f"type {t} v{v}", st)
            skip = _rec(t, v, buf[bs:be])
        if skip is None:
            if ign:
                try:
                    on_body(t, bs, be, st)
                except XFError:
                    skip = _rec(t, v, buf[bs:be])
            else:
                on_body(t, bs, be, st)
        out.append((t, raw, skip))
    return out


def _unpack_k(b, k, w):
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
    """A bit-packed field read field by field: `count` values of w bits, LSB-first, each checked in order as it is
    read (value >= limit is `code`); a value that runs past `end` is E_TRUNCATED; then non-zero padding bits are
    E_DOMAIN. Returns (values, position after the field). Linear time."""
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
    The normative shift-free evaluation (DESIGN.md sec 2.4): every shift count is below 64 and every intermediate fits
    in 64 bits (mant < 2^53)."""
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
    if s >= L:                                      # 0 < value < one quantum: the least subnormal; tested BEFORE any
        return 1                                    # shift by s, which can reach 5,146 (review 2, R2)
    if s > 0:
        q = mant >> s
        if mant & ((1 << s) - 1):
            q += 1
    else:
        q = mant << -s
    return q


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
    """ENCODER only. The granule's POW2 candidate c: for finite non-zero M and finite non-zero magnitude u, the smaller
    of d-1, d (d = floor(log2 u) - floor(log2 M)) with RU(2^c*M) = u; None if neither matches."""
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
        if a[0] == b[0]:
            c = b[1] - a[1]
            return c if -MAX_C <= c <= MAX_C else None
        p = MT_FMT[mt][2]
        if a[0].bit_length() <= p + 1 and (u >> p) >= 2:
            return None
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
        groups_ = [absb]
    else:
        dims, blk = [int(d) for d in rt.dims], [int(b) for b in bt.block]
        gdims = [-(-d // b) if d else 0 for d, b in zip(dims, blk)]
        ng = 1
        for g in gdims:
            ng *= g
        groups_ = [[] for _ in range(ng)]
        if ng:
            idx = [0] * len(dims)
            for a in absb:
                gi = 0
                for k in range(len(dims)):
                    gi = gi * gdims[k] + idx[k] // blk[k]
                groups_[gi].append(a)
                for k in range(len(dims) - 1, -1, -1):
                    idx[k] += 1
                    if idx[k] < dims[k]:
                        break
                    idx[k] = 0
    out = []
    for gr in groups_:
        if any((a & top) == top for a in gr):
            out.append(None)
        else:
            out.append(split_abs(max(gr), E_FMT[et]) if gr else (0, 0))
    return out


def pow2_valid(bt, rts):
    """POW2 (mode 4) is defined for a column iff the bound has forward sense and every user's etype is a float etype
    (DESIGN.md sec 2.4). Frozen with the mode id; the same for every reader."""
    return bt.sense == "forward" and all(rt.etype in FLOAT_ET for rt in rts)


def iter_maxima(users, bt):
    """Granule maxima of a column, member by member, computed on demand and memoised on the member."""
    for m in users:
        mx = m._mx
        if mx is None:
            mx = m._mx = granule_maxima(m.rt, bt, m.data)
        yield from mx


# ------------------------------------------------------------------------ encoder: MAGS bodies (policy) --

def _exc_size(pos_vals, ms):
    s, nxt = uvlen(len(pos_vals)), 0
    for pos, _ in pos_vals:
        s += uvlen(pos - nxt) + ms
        nxt = pos + 1
    return s


def _enc_exc(pos_vals, ms, mt=None):
    out, nxt = [enc_uv(len(pos_vals))], 0
    for pos, u in pos_vals:
        out.append(enc_uv(pos - nxt) + u.to_bytes(ms, "little"))
        nxt = pos + 1
    return b"".join(out)


def pow2_cstar(col, mt, Ms):
    """ENCODER policy: the most frequent candidate among the first POW2_PROBE eligible granules (ties to the smallest),
    or None. Readers never compute it: any c with |c| <= 4096 is valid (DESIGN.md sec 4.2)."""
    inf = mag_inf(mt)
    votes, eligible, sp = Counter(), 0, {}
    for u, M in zip(col, Ms):
        if eligible >= POW2_PROBE:
            break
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
    return min(c for c, f in votes.items() if f == top)


def pow2_body_c(col, mt, Ms, c, budget=None):
    """The POW2 body for offset c: exceptions exactly at the granules where RU(2^c M) != u (none redundant).
    None if it would not be strictly shorter than `budget`."""
    ms = MSIZE[mt]
    size = uvlen(zz(c)) + 1
    if budget is not None and size >= budget:
        return None
    pexc, nxt = [], 0
    for i, (u, M) in enumerate(zip(col, Ms)):
        if ru_scaled(M, c, mt) == u:
            continue
        pexc.append((i, u))
        size += uvlen(i - nxt) + ms + (uvlen(len(pexc)) - uvlen(len(pexc) - 1))
        nxt = i + 1
        if budget is not None and size >= budget:
            return None
    body = enc_uv(zz(c)) + _enc_exc(pexc, ms)
    assert len(body) == size, (len(body), size)
    return body


def pow2_body(col, mt, Ms, budget):
    """ENCODER policy (deterministic): the POW2 body with c* (pow2_cstar's rule) if it is strictly shorter than
    `budget`, else None. Ms is consumed lazily and only as far as needed, so a column where POW2 cannot win is not
    scanned to the end."""
    ms = MSIZE[mt]
    inf = mag_inf(mt)
    it = iter(Ms)
    seen, votes, eligible, sp = [], Counter(), 0, {}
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
    body = enc_uv(zz(cstar)) + _enc_exc(pexc, ms)
    assert len(body) == size, (len(body), size)
    return body


def _enc_dict(col, cnt, ms, w):
    keys = sorted(cnt)
    ix = {u: i for i, u in enumerate(keys)}
    return enc_uv(len(keys)) + b"".join(u.to_bytes(ms, "little") for u in keys) + pack_bits([ix[u] for u in col], w)


def _enc_runs(col, ms):
    runs = []
    for u in col:
        if runs and runs[-1][1] == u:
            runs[-1][0] += 1
        else:
            runs.append([1, u])
    return enc_uv(len(runs)) + b"".join(enc_uv(k) + u.to_bytes(ms, "little") for k, u in runs)


def mags_bodies(col, mt, G, Ms, modes, rng=None):
    """ENCODER policy. Candidate (mode, size, body-builder) for every mode in `modes` that can encode this column.
    rng: None for the deterministic parameters; a random.Random for random valid parameters."""
    ms = MSIZE[mt]
    out = [(PLAIN, G * ms, lambda: b"".join(u.to_bytes(ms, "little") for u in col))]
    cnt = Counter(col)
    if CONST in modes:
        if rng is None:
            top = max(cnt.values())
            base = min(u for u, k in cnt.items() if k == top)
        else:
            base = rng.choice(sorted(cnt))
        exc = [(i, u) for i, u in enumerate(col) if u != base]
        out.append((CONST, ms + _exc_size(exc, ms), lambda base=base, exc=exc: base.to_bytes(ms, "little") + _enc_exc(exc, ms)))
    k = len(cnt)
    if DICT in modes and 2 <= k <= MAX_DICT:
        w = (k - 1).bit_length()
        out.append((DICT, uvlen(k) + k * ms + (G * w + 7) // 8, lambda w=w: _enc_dict(col, cnt, ms, w)))
    if E8PACK in modes and mt == 4:
        lo, hi = min(col), max(col)
        w = (hi - lo).bit_length()
        if rng is not None:
            lo = rng.randint(max(0, hi - 255), lo)
            w = rng.randint(max(1, (hi - lo).bit_length()), 8)
        if 1 <= w <= 8:
            out.append((E8PACK, 1 + uvlen(w) + (G * w + 7) // 8,
                        lambda w=w, lo=lo: bytes([lo]) + enc_uv(w) + pack_bits([u - lo for u in col], w)))
    if POW2M in modes and Ms is not None:
        Ms = list(Ms)
        c = pow2_cstar(col, mt, Ms)
        if c is not None or rng is not None:
            if rng is not None:
                c = max(-MAX_C, min(MAX_C, (c if c is not None else 0) + rng.choice([0, 0, 1, -1, 2, -3, 40])))
            body = pow2_body_c(col, mt, Ms, c)
            out.append((POW2M, len(body), lambda body=body: body))
    if RUNS in modes:
        body = _enc_runs(col, ms)
        out.append((RUNS, len(body), lambda body=body: body))
    return out


# ------------------------------------------------------------------------ templates --

class RT:
    """REPR template. lenient: (code, detail) when it holds a must-understand record outside the draft.3 registry;
    its layout (etype, dims) is still known, its SPEC 6.6 digest is not (DESIGN.md sec 2.8)."""
    __slots__ = ("raw", "diag", "etype", "dims", "nelem", "dsize", "canon", "rank", "lenient")

    def __init__(self, raw, diag, lenient=None):
        self.raw, self.diag, self.lenient = raw, diag, lenient
        self.etype, self.dims = diag["etype"], [int(d) for d in diag["dims"]]
        self.rank = len(self.dims)
        self.nelem = xf.elem_count(self.dims)
        self.dsize = xf.data_size(xf.ETYPE_CODE[self.etype], self.dims)
        self.canon = None if lenient else xf.canonical_repr_bytes(diag)


class BT:
    """BOUND template: magnitude kinds have count 0; magnitudes come from MAGS."""
    __slots__ = ("raw", "diag", "kind", "sense", "gran", "block", "mt", "arrays", "pre", "tail", "kids", "body_len",
                 "lenient")

    def __init__(self, raw, diag, body, lenient=None):
        self.raw, self.diag, self.body_len, self.lenient = raw, diag, len(body), lenient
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
    """PROV template: an INPUTS shell (v1, n = 0) marks a lineage slot; no version-1 SEED."""
    __slots__ = ("raw", "diag", "op", "fixed", "kids", "shell_kids", "has_inputs", "has_seed_type", "body_len",
                 "shell_len", "lenient", "shell_idx")

    def __init__(self, raw, diag, body, lenient=None):
        self.raw, self.diag, self.op, self.body_len, self.lenient = raw, diag, diag["op"], len(body), lenient
        self.fixed = enc_uv(xf.ORIGINS.index(diag["origin"])) + bytes.fromhex(diag["producer"]) + xf.enc_str(diag["op"])
        assert body[:len(self.fixed)] == self.fixed, "template layout"
        self.kids, pos, self.shell_kids, self.shell_len = [], len(self.fixed), None, 0
        self.has_inputs, self.shell_idx = False, None
        while pos < len(body):
            t, v, bs, be, st = read_header(body, pos, len(body))
            self.kids.append((t, body[st:be]))
            if t == T["INPUTS"] and v == 1 and not self.has_inputs:
                self.has_inputs, self.shell_idx = True, len(self.kids) - 1
                _, p2 = dec_uv(body, bs, be)
                self.shell_kids, self.shell_len = body[p2:be], be - st
            pos = be
        self.has_seed_type = any(t == T["SEED"] for t, _ in self.kids)

    def expanded(self, inputs, seed):
        if inputs is None and seed is None:
            return self.raw
        kids = []
        for i, (t, r) in enumerate(self.kids):
            if i == self.shell_idx and inputs is not None:
                kids.append((t, enc_record(t, 1, enc_uv(len(inputs)) + b"".join(inputs) + self.shell_kids)))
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
    __slots__ = ("raw", "dg_kids", "kids", "lenient")

    def __init__(self, raw, dg_kids, kids, lenient=None):
        self.raw, self.dg_kids, self.kids, self.lenient = raw, dg_kids, kids, lenient

    def digest_rec(self, hexd):
        return enc_record(T["DIGEST"], 1, enc_uv(1) + hexd + self.dg_kids)


# Parsed templates: a prototype optimisation, not part of the format. Staged per call; committed only for accepted
# groups, in an LRU bounded by an estimate of its bytes (review 2, R7d).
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


def _fixed_end(t, buf, bs, be):
    """End of a template's fixed part (before its child sequence), read with the draft.2 field rules."""
    p = bs
    if t == T["REPR"]:
        _, p = dec_uv(buf, p, be)
        rank, p = dec_uv(buf, p, be)
        xf.need(rank, 1, p, be, "dims")
        for _ in range(rank):
            _, p = dec_uv(buf, p, be)
        return p
    if t == T["BOUND"]:
        k, p = dec_uv(buf, p, be)
        kind = xf._code(k, xf.KINDS, "kind", bs)
        _, p = dec_uv(buf, p, be)
        _, p = dec_uv(buf, p, be)
        if kind in MAG_KINDS:
            _, p = dec_uv(buf, p, be)
            _, _, p = xf.parse_gran(buf, p, be, bs)
            _, p = dec_uv(buf, p, be)
            cnt, p = dec_uv(buf, p, be)
            if cnt:
                raise XFError("E_DOMAIN", "template BOUND carries magnitudes (count must be 0)", bs)
            if kind in ("prob.abs", "prob.rel"):
                _, p = xf.take(buf, p, be, 8, "delta")
                _, p = dec_uv(buf, p, be)
            if kind == "dist.moments":
                _, p = dec_uv(buf, p, be)
                _, p = dec_uv(buf, p, be)
        return p
    if t == T["PROV"]:
        _, p = dec_uv(buf, p, be)
        _, p = xf.take(buf, p, be, 16, "producer")
        _, p = xf.dec_str(buf, p, be)
        return p
    return bs


def _scan_children(buf, p, be):
    """Top-level child headers of a template, with SPEC sec 3 rule 1 (order); bodies are not interpreted."""
    out, last = [], -1
    while p < be:
        t, v, cbs, cbe, st = read_header(buf, p, be)
        if t < last:
            raise XFError("E_ORDER", f"type {t} after {last}", st)
        last = t
        out.append((t, v, cbs, cbe, st))
        p = cbe
    return out


def _lenient_template(t, raw, err):
    """A template that the draft.3 registry cannot fully parse (a must-understand record of an unknown type, or of a
    known type at an unknown version, somewhere inside it). Its layout fields are read from its fixed part, so the
    member's expansion X_j is still computable (the template is copied byte for byte); whether the member is delivered
    is decided by parsing X_j (DESIGN.md sec 6.2)."""
    buf = memoryview(raw)
    _, _, bs, be, _ = read_header(buf, 0, len(raw))
    lenient = (err.code, err.detail)
    if t == VEXT:
        kids, dg = [], None
        for ct, cv, cbs, cbe, st in _scan_children(buf, bs, be):
            if ct == T["DIGEST"] and cv == 1:
                alg, p = dec_uv(buf, cbs, cbe)
                hexd, p = xf.take(buf, p, cbe, 32, "digest")
                if alg != 1 or hexd != bytes(32):
                    raise XFError("E_DOMAIN", "VEXT DIGEST shell must be alg 1 with 32 zero bytes", st)
                dg = bytes(buf[p:cbe])
            else:
                kids.append((ct, bytes(buf[st:cbe])))
        if dg is None and not kids:
            raise XFError("E_DOMAIN", "empty VEXT (use selector 0)", bs)
        return XT(raw, dg, kids, lenient)
    fe = _fixed_end(t, buf, bs, be)
    stripped = enc_record(t, 1, bytes(buf[bs:fe]))
    sb = memoryview(stripped)
    _, _, sbs, sbe, _ = read_header(sb, 0, len(stripped))
    diag = _d3(xf.parse_body, t, sb, sbs, sbe, xf.Ctx(), 2)     # the fixed part alone, strictly
    kids = _scan_children(buf, fe, be)
    body = bytes(buf[bs:be])
    if t == T["REPR"]:
        return RT(raw, diag, lenient)
    if t == T["BOUND"]:
        return BT(raw, diag, body, lenient)
    for ct, cv, cbs, cbe, st in kids:
        if ct == T["SEED"] and cv == 1:
            raise XFError("E_DOMAIN", "PROV template holds a version-1 SEED (seeds come from SEEDS)", st)
        if ct == T["INPUTS"] and cv == 1:
            k, _ = dec_uv(buf, cbs, cbe)
            if k:
                raise XFError("E_DOMAIN", "PROV template INPUTS must be empty (digests come from LINKS)", st)
    return PT(raw, diag, body, lenient)


def parse_template(t, raw, staged=None):
    """Parse one template record (bytes of a complete record) into RT/BT/PT/XT. A must-understand record outside the
    draft.3 registry inside it (E_UNKNOWN_CRITICAL or E_VERSION from the draft.2 rules) does not refuse the group: the
    template is parsed leniently and only its users are refused, when their expansion is parsed (DESIGN.md sec 6.2).
    Any other error is a group error."""
    key = (t, raw)
    hit = _TCACHE.get(key)
    if hit is not None:
        _TCACHE.move_to_end(key)
        return hit
    if staged is not None:
        hit = staged.get(key)
        if hit is not None:
            return hit
    try:
        o = _parse_template_strict(t, raw)
    except XFError as e:
        if e.code not in UNKNOWN_CODES:
            raise
        o = _lenient_template(t, raw, e)
    if staged is not None:
        staged[key] = o
    return o


def _parse_template_strict(t, raw):
    buf = memoryview(raw)
    _, _, bs, be, _ = read_header(buf, 0, len(raw))
    body = raw[bs:be]
    if t == T["REPR"]:
        return RT(raw, _d3(xf.parse_body, t, buf, bs, be, xf.Ctx(), 2))
    if t == T["BOUND"]:
        d = _d3(xf.parse_body, t, buf, bs, be, xf.Ctx(), 2)
        if d["kind"] in MAG_KINDS and (d.get("eps") or d.get("mu")):
            raise XFError("E_DOMAIN", "template BOUND carries magnitudes (count must be 0)", 0)
        return BT(raw, d, body)
    if t == T["PROV"]:
        d = _d3(xf.parse_body, t, buf, bs, be, xf.Ctx(), 2)
        if "seed" in d:
            raise XFError("E_DOMAIN", "PROV template holds a version-1 SEED (seeds come from SEEDS)", 0)
        if "inputs" in d and d["inputs"]["digests"]:
            raise XFError("E_DOMAIN", "PROV template INPUTS must be empty (digests come from LINKS)", 0)
        return PT(raw, d, body)
    return parse_vext(buf, bs, be, raw)


def parse_vext(buf, bs, be, raw):
    got = {}

    def on_body(t, cbs, cbe, st):
        if t == T["DIGEST"]:
            d = _d3(xf.parse_body, t, buf, cbs, cbe, xf.Ctx(), 3)
            if d["hex"] != "00" * 32:
                raise XFError("E_DOMAIN", "VEXT DIGEST shell must hold 32 zero bytes", st)
            got["dg"] = bytes(buf[cbs + 33:cbe])
        else:
            xf.parse_body(t, buf, cbs, cbe, xf.Ctx(), 3)

    ch = children(buf, bs, be, V_ALLOWED, V_REPEAT, on_body)
    if not ch:
        raise XFError("E_DOMAIN", "empty VEXT (use selector 0)", bs)
    kids = [(t, r) for t, r, skip in ch if not (t == T["DIGEST"] and skip is None)]
    return XT(raw, got.get("dg"), kids)


# ------------------------------------------------------------------------ members --

class Mem:
    """One member: its templates, data, magnitudes (raw bytes per array), inputs (32-byte digests) and seed.
    bad_digest: the source value carried a DIGEST that does not match its REPR + DATA (SPEC 6.6); such a value is
    never a group member (inside a group DIGEST is derived), see encode()."""
    __slots__ = ("rt", "bt", "pt", "xt", "data", "mags", "inputs", "seed", "_dig", "g", "_mx", "bad_digest", "_x", "rich")

    def __init__(self, rt, bt, pt, xt, data, mags, inputs, seed):
        self.rt, self.bt, self.pt, self.xt, self.data = rt, bt, pt, xt, data
        self.mags, self.inputs, self.seed, self._dig = mags, inputs, seed, None
        self.g = bt.granules(rt) if bt.arrays else 0
        self._mx, self.bad_digest, self._x = None, False, None
        self.rich = None          # reader: the RichValue parsed from X_j, the exact bytes that entered the root

    def digest(self):
        """SPEC 6.6 digest of the member; None when its REPR holds a record outside the draft.3 registry."""
        if self._dig is None and self.rt.canon is not None:
            self._dig = sha(self.rt.canon, enc_record(T["DATA"], 1, self.data))
        return self._dig

    def value_record(self, with_seed=True):
        """The member's expansion X_j as a draft.2 VALUE record (DESIGN.md sec 2.2)."""
        kids = [(T["REPR"], self.rt.raw), (T["BOUND"], self.bt.expanded(self.g, self.mags)),
                (T["PROV"], self.pt.expanded(self.inputs, self.seed if with_seed else None)),
                (T["DATA"], enc_record(T["DATA"], 1, self.data))]
        if self.xt is not None:
            if self.xt.dg_kids is not None:
                kids.append((T["DIGEST"], self.xt.digest_rec(self.digest())))
            kids.extend(self.xt.kids)
        kids.sort(key=lambda x: x[0])
        return enc_record(T["VALUE"], 1, b"".join(r for _, r in kids))

    def leaf(self):
        """SHA-256(0x00 || X_j). A reader sets _x to the exact bytes it parsed (deliver what you hashed)."""
        return sha(b"\x00", self._x if self._x is not None else self.value_record())

    def value_len(self):
        n = len(self.rt.raw) + self.bt.expanded_len(self.g) + rec_len(T["DATA"], len(self.data))
        n += self.pt.expanded_len(len(self.inputs) if self.inputs is not None else None, self.seed)
        if self.xt is not None:
            if self.xt.dg_kids is not None:
                n += rec_len(T["DIGEST"], 33 + len(self.xt.dg_kids))
            n += sum(len(r) for _, r in self.xt.kids)
        return rec_len(T["VALUE"], n)


# ------------------------------------------------------------------------ the root (identity on the expansion) --

def mth(leaf_hashes):
    """RFC 6962 Merkle Tree Hash over leaf hashes (each already SHA-256(0x00 || leaf))."""
    n = len(leaf_hashes)
    if n == 1:
        return leaf_hashes[0]
    k = 1 << ((n - 1).bit_length() - 1)
    return sha(b"\x01", mth(leaf_hashes[:k]), mth(leaf_hashes[k:]))


def root_of_leaves(leaves):
    return sha(DOMAIN, enc_uv(len(leaves)), mth(leaves))


def group_root(mems, _retained=()):
    """The group digest (DESIGN.md sec 5.1): SHA-256 over DOMAIN, n and the Merkle root of the ordered expansions X_j.
    A function of the expansions only: it does not depend on modes, parameters, template order or any other choice
    of the compact encoding, nor on unknown safe-to-ignore GROUP children (the second argument is ignored).
    Unkeyed: it detects accidental corruption and reader divergence, and lets a party that already holds an
    authenticated copy check content against it. It does NOT detect deliberate modification by anyone who can rewrite
    the group and recompute it; that needs a signature, a MAC under a key the intermediary lacks, an authenticated
    channel or a digest from a trusted source (D-formal-33)."""
    return root_of_leaves([m.leaf() for m in mems])


def audit_path(leaves, i):
    """RFC 6962 audit path for leaf i (list of sibling hashes, bottom-up)."""
    n = len(leaves)
    if n == 1:
        return []
    k = 1 << ((n - 1).bit_length() - 1)
    if i < k:
        return audit_path(leaves[:k], i) + [mth(leaves[k:])]
    return audit_path(leaves[k:], i - k) + [mth(leaves[:k])]


def verify_inclusion(x_record, i, n, path, root):
    """Check one expanded value X_i (its draft.2 inline VALUE record) against a group root: index, n, audit path."""
    h = sha(b"\x00", x_record)
    if i >= n:
        return False
    fn, sn, path = i, n - 1, list(path)
    for p in path:
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            h = sha(b"\x01", p, h)
            while not fn & 1 and fn:
                fn >>= 1
                sn >>= 1
        else:
            h = sha(b"\x01", h, p)
        fn >>= 1
        sn >>= 1
    return sn == 0 and sha(DOMAIN, enc_uv(n), h) == root


# ------------------------------------------------------------------------ the reference encoder policy --

def seeds_body(seeds, rng=None):
    """ENCODER policy: a SEEDS body for the members' seeds (None = no seed), or None when no member has a seed.
    Deterministic default: constant form if every member has one seed, else the counter form if it applies, else
    explicit. rng: a random choice among the forms that apply. Every form is valid; readers accept any of them."""
    if all(s is None for s in seeds):
        return None
    forms = [0]
    if all(s is not None for s in seeds):
        if all(s == seeds[0] for s in seeds):
            forms.append(2)
        w = len(seeds[0])
        if 1 <= w <= 32 and all(len(s) == w for s in seeds):
            mod, s0 = 1 << (8 * w), int.from_bytes(seeds[0], "big")
            if all(int.from_bytes(s, "big") == (s0 + j) % mod for j, s in enumerate(seeds)):
                forms.append(1)
    f = rng.choice(forms) if rng is not None else (2 if 2 in forms else 1 if 1 in forms and len(seeds) >= 2 else 0)
    if f == 2:
        return enc_uv(2) + enc_uv(len(seeds[0])) + seeds[0]
    if f == 1:
        return enc_uv(1) + enc_uv(len(seeds[0])) + seeds[0]
    return enc_uv(0) + b"".join(enc_uv(0) if s is None else enc_uv(len(s) + 1) + s for s in seeds)


def _witness(mode, t, K, n, mems, pol):
    """The witness field of a column in a non-base mode (DESIGN.md sec 4.3): the leaves of its dependants K, unless
    every member depends on it (then 0 leaves, 'isolation'). pol['witness']: 'auto' | 'always' | 'never' (tests only)."""
    if mode in BASE_MODES[t]:
        return b""
    w = pol.get("witness", "auto")
    if w == "never" or (w == "auto" and len(K) == n):
        return enc_uv(0)
    return enc_uv(len(K)) + b"".join(mems[j].leaf() for j in K)


def writer_mags_modes(pol, mt):
    """ENCODER policy: the MAGS modes the writer may use for a column of mtype mt (PLAIN is the fallback)."""
    modes = set(pol.get("mags_modes") or (PLAIN, CONST, DICT, E8PACK, POW2M))
    if POW2 == "off" or (POW2 == "e8" and mt != 4):
        modes.discard(POW2M)
    if pol.get("runs"):
        modes.add(RUNS)
    return modes


def canon(mems, retained=(), root=None, gv=None, policy=None):
    """The reference ENCODER POLICY -> (one GROUP record, root). Not a reader rule (DESIGN.md sec 4).
    Deterministic by default (templates in first-use order, the shortest MAGS body among the writer's modes, the
    shortest SEEDS form, sibling references to the lowest identical member). policy['random'] = seed picks every free
    choice at random among the valid ones instead; every such group has the same expansion and the same root.
    gv is accepted for compatibility and must be 1 (or None)."""
    pol = dict(DEFAULT_POLICY, **(policy or {}))
    if gv not in (None, 1):
        raise ValueError("synthesis-xa has one GROUP version (1); mode sets are not versions")
    rng = random.Random(pol["random"]) if pol["random"] is not None else None
    if any(m.bad_digest for m in mems):
        raise ValueError("a value whose DIGEST does not match its content cannot be a group member (DESIGN.md sec 2.2)")
    n = len(mems)
    lists, index, sels = [[], [], [], []], [{}, {}, {}, {}], [[], [], [], []]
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
    # lineage: a digest equal to a member's digest may be a sibling reference (to any such member) or a DTAB entry
    holders = {}
    for i, m in enumerate(mems):
        d = m.digest()
        if d is not None:
            holders.setdefault(d, []).append(i)
    dtab, dix, links, lineage = [], {}, [], []
    for j, m in enumerate(mems):
        if m.inputs is None:
            continue
        lineage.append(j)
        links.append(enc_uv(len(m.inputs)))
        for d in m.inputs:
            hs = holders.get(d)
            if hs and (rng is None or rng.random() < 0.7):
                links.append(enc_uv(2 * (hs[0] if rng is None else rng.choice(hs))))
            else:
                k = dix.get(d)
                if k is None:
                    k = dix[d] = len(dtab)
                    dtab.append(d)
                links.append(("dtab", k))
    if rng is not None and dtab:
        perm = list(range(len(dtab)))
        rng.shuffle(perm)
        inv = {old: new for new, old in enumerate(perm)}
        dtab = [dtab[o] for o in perm]
        links = [enc_uv(2 * inv[x[1]] + 1) if isinstance(x, tuple) else x for x in links]
        if rng.random() < 0.3:
            dtab.append(sha(b"unused DTAB entry", bytes([rng.randrange(256)])))   # allowed: DTAB use is LINKS-mode content
    else:
        links = [enc_uv(2 * x[1] + 1) if isinstance(x, tuple) else x for x in links]
    if dtab:
        kids.append((DTAB, enc_record(DTAB, 1, b"".join(dtab))))
    for f in range(4):
        L = len(lists[f]) + (1 if f == 3 else 0)
        if L >= 2:
            kids.append((SEL, enc_record(SEL, 1, enc_uv(f) + enc_uv(0) + pack_bits(sels[f], (L - 1).bit_length()))))
    users_of = [[] for _ in lists[1]]
    for j in range(n):
        users_of[sels[1][j]].append(j)
    for ti, bt in enumerate(lists[1]):
        if not bt.arrays:
            continue
        K = users_of[ti]
        users = [mems[j] for j in K]
        G = sum(m.g for m in users)
        if G == 0:
            continue
        modes = writer_mags_modes(dict(pol, mags_modes=(pol.get("mags_modes_t") or {}).get(ti, pol.get("mags_modes"))), bt.mt)
        if not pow2_valid(bt, [m.rt for m in users]):
            modes.discard(POW2M)
        for a in range(bt.arrays):
            colb = b"".join(m.mags[a] for m in users)
            col = list(struct.unpack(f"<{G}{MUFMT[bt.mt]}", colb))
            if rng is None:      # deterministic: the shortest body; POW2 last, and only if strictly shorter
                cands = mags_bodies(col, bt.mt, G, None, modes - {POW2M}, None)
            else:
                cands = mags_bodies(col, bt.mt, G, list(iter_maxima(users, bt)) if POW2M in modes else None, modes, rng)
            sized = []
            for mode, size, build in cands:
                if mode in modes or len(cands) == 1:          # PLAIN is the fallback when no allowed mode applies
                    wit = _witness(mode, MAGS, K, n, mems, pol)
                    sized.append((size + len(wit), mode, build, wit))
            if not sized:
                sized = [(cands[0][1], PLAIN, cands[0][2], b"")]
            if rng is None:
                size, mode, build, wit = min(sized, key=lambda c: (c[0], c[1]))
                if POW2M in modes:
                    body = pow2_body(col, bt.mt, iter_maxima(users, bt), size)
                    if body is not None:
                        mode, build, wit = POW2M, (lambda body=body: body), b""
            else:
                size, mode, build, wit = rng.choice(sized)
            kids.append((MAGS, enc_record(MAGS, 1, enc_uv(ti) + enc_uv(a) + enc_uv(mode) + wit + build())))
    if links:
        kids.append((LINKS, enc_record(LINKS, 1, enc_uv(0) + b"".join(links))))
    sb = seeds_body([m.seed for m in mems]) if rng is None else seeds_body([m.seed for m in mems], rng)
    if sb is not None:
        kids.append((SEEDS, enc_record(SEEDS, 1, sb)))
    kids.append((PAYLOAD, enc_record(PAYLOAD, 1, enc_uv(0) + b"".join(m.data for m in mems))))
    kids.extend((t, r) for t, r in retained)
    kids.sort(key=lambda x: x[0])
    if root is None:
        root = group_root(mems)
    return enc_record(GROUP, 1, enc_uv(n) + enc_uv(1) + root + b"".join(r for _, r in kids)), root


def expansion_size(mems):
    return sum(m.value_len() for m in mems)


def exp_limit(body_len):
    return min(EXP_RATIO * body_len, EXP_MAX)


# ------------------------------------------------------------------------ GROUP reader --

def read_mode(buf, p, end, t, K, n, cst):
    """The generic column framing (DESIGN.md sec 4.3): mode:uv; for a mode outside the draft.3 base set, the witness
    nw:uv (0 or |K|; 0 only if every member is a dependant) and nw leaf hashes. Returns (mode, {j: leaf} | None, p).
    Every reader parses this the same way whether or not it implements the mode."""
    mode, p = dec_uv(buf, p, end)
    if mode in BASE_MODES[t]:
        return mode, None, p
    nw, p = dec_uv(buf, p, end)
    xf.need(nw, 32, p, end, "witness")
    if nw not in (0, len(K)):
        raise XFError("E_DOMAIN", f"{NEW[t]} mode {mode}: witness of {nw} leaves for {len(K)} dependants", cst)
    if nw == 0 and len(K) != n:
        raise XFError("E_DOMAIN", f"{NEW[t]} mode {mode} is not a draft.3 base mode: it needs a witness unless every "
                      "member depends on it", cst)
    wit = {j: bytes(buf[p + 32 * i:p + 32 * i + 32]) for i, j in enumerate(K)} if nw else {}
    return mode, wit, p + 32 * nw


class _AllUnknown(Exception):
    """An element whose scope is the whole group (DESIGN.md sec 6.2): the reader stops judging the group there."""

    def __init__(self, code, detail):
        super().__init__(code, detail)
        self.code, self.detail = code, detail


class _Col:
    """A column whose mode this reader does not implement, or a non-base column whose body failed: its dependants are
    refused (scoped), and their leaves come from its witness."""
    __slots__ = ("key", "K", "wit", "code", "detail")

    def __init__(self, key, K, wit, code, detail):
        self.key, self.K, self.wit, self.code, self.detail = key, K, wit, code, detail


def parse_group(buf, bs, be, start, gv=1):
    """Decode one GROUP record body; returns (members, info). Faults raise XFError (DESIGN.md sec 3). Elements this
    reader does not implement are refusals, scoped to the members that depend on them (info['refused']).
    info['values'][j] is member j's RichValue, parsed from the exact bytes X_j that entered the root, or None if
    refused. Templates parsed here are staged in info['_staged']."""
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
    local, retained = {}, []
    info = {"n": n, "version": gv, "root": None, "length": be - start, "body": L, "retained": [], "_staged": local}
    if alg != 1:                       # another root algorithm: even the root field's size is unknown to this reader
        return _all_refused(n, info, ("E_UNKNOWN_CRITICAL", f"group digest alg {alg}"), False)
    root, pos = xf.take(buf, pos, be, 32, "group digest")
    info["root"] = root.hex()
    st = {"lists": [[], [], [], []], "keys": [set(), set(), set(), set()], "dtab": [], "sels": {}, "last_sel": -1,
          "mags": {}, "last_mag": (-1, -1), "links": None, "seeds": None, "payload": None, "resolved": False,
          "cols": {}, "links_col": None}

    def unknown_all(code, detail):
        raise _AllUnknown(code, detail)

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
        # templates: every one used, in first-use order (mode-independent: decided from the decoded selectors)
        for f in range(4):
            seen, nxt = set(), (1 if f == 3 else 0)
            for j in range(n):
                s = sel[f][j]
                if f == 3 and s == 0:
                    continue
                if s not in seen:
                    if s != nxt:
                        raise XFError("E_ORDER", f"field {f}: templates not in first-use order", be)
                    seen.add(s)
                    nxt += 1
            if nxt != Ls[f]:
                raise XFError("E_DOMAIN", f"field {f}: an unused template", be)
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
        st["lineage"] = [j for j in range(n) if P[sel[2][j]].has_inputs]

    def before_body(t):
        if not st["resolved"] and t > SEL:
            resolve()

    def on_body(t, cbs, cbe, cst):
        if t in TEMPLATES:
            f = TEMPLATES.index(t)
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
            parse_sel(cbs, cbe, cst)
        elif t == MAGS:
            parse_mags(cbs, cbe, cst)
        elif t == LINKS:
            parse_links(cbs, cbe, cst)
        elif t == SEEDS:
            parse_seeds(cbs, cbe, cst)
        elif t == PAYLOAD:
            parse_payload(cbs, cbe, cst)

    def parse_sel(cbs, cbe, cst):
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
        mode, wit, p = read_mode(buf, p, cbe, SEL, range(n), n, cst)
        if mode not in KNOWN_MODES[SEL]:
            unknown_all("E_UNKNOWN_CRITICAL", f"SEL mode {mode} (field {f})")
        ix, p = read_packed(buf, p, cbe, n, (Lf - 1).bit_length(), Lf, "E_REF", "selector index", cst)
        if p != cbe:
            raise XFError("E_LENGTH", "SEL trailing bytes", cst)
        st["sels"][f] = ix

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
        K = st["users"][ti]
        mode, wit, p = read_mode(buf, p, cbe, MAGS, K, n, cst)
        if mode not in KNOWN_MODES[MAGS]:
            st["cols"][("MAGS", ti, a)] = _Col(("MAGS", ti, a), K, wit, "E_UNKNOWN_CRITICAL", f"MAGS mode {mode} (template {ti})")
            st["mags"][(ti, a)] = None
            return
        try:
            st["mags"][(ti, a)] = mags_body(buf, p, cbe, cst, mode, bt, G, K)
        except XFError as e:
            if mode in BASE_MODES[MAGS]:
                raise                                        # a draft.3 base mode: every reader knows it; a fault
            # a non-base column is an extension: a failure to decode it is scoped to its dependants for every reader,
            # exactly as for a reader that does not implement the mode (DESIGN.md sec 6.2)
            st["cols"][("MAGS", ti, a)] = _Col(("MAGS", ti, a), K, wit, e.code, f"MAGS mode {mode}: {e.detail}")
            st["mags"][(ti, a)] = None
            return
        if wit is not None:
            st["cols"][("MAGS", ti, a, "known")] = _Col(("MAGS", ti, a), K, wit, None, f"MAGS mode {mode}")

    def mags_body(buf, p, cbe, cst, mode, bt, G, K):
        mt, ms = bt.mt, MSIZE[bt.mt]
        if mode == E8PACK and mt != 4:
            raise XFError("E_DOMAIN", "E8PACK on a non-e8 mtype", cst)
        if mode == POW2M:
            R = st["lists"][0]
            if not pow2_valid(bt, [R[st["sel"][0][j]] for j in K]):
                raise XFError("E_DOMAIN", "POW2 is not defined for this column (sense or etype)", cst)

        def magv(p):
            raw, p = xf.take(buf, p, cbe, ms, "magnitude")
            u = int.from_bytes(raw, "little")
            if not mag_ok(u, mt):
                raise XFError("E_DOMAIN", "magnitude NaN or negative", cst)
            return u, p

        def exceptions(p, base=None):
            k, p = dec_uv(buf, p, cbe)
            xf.need(k, 1 + ms, p, cbe, "exceptions")
            out, nxt = [], 0
            for _ in range(k):
                gap, p = dec_uv(buf, p, cbe)
                if gap >= G - nxt:
                    raise XFError("E_SHAPE", "exception position out of range", cst)
                u, p = magv(p)
                if base is not None and u == base:
                    raise XFError("E_DOMAIN", "redundant exception (equal to the base)", cst)
                out.append((nxt + gap, u))
                nxt = nxt + gap + 1
            return out, p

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
            exc, p = exceptions(p, u)
            spec = (CONST, u, exc)
        elif mode == DICT:
            k, p = dec_uv(buf, p, cbe)
            if k < 2 or k > MAX_DICT:
                raise XFError("E_DOMAIN", "DICT size", cst)
            xf.need(k, ms, p, cbe, "dictionary")
            keys = []
            for _ in range(k):
                u, p = magv(p)
                if keys and u <= keys[-1]:
                    raise XFError("E_ORDER", "DICT entries not ascending", cst)
                keys.append(u)
            ix, p = read_packed(buf, p, cbe, G, (k - 1).bit_length(), k, "E_REF", "DICT index", cst)
            if len(set(ix)) != k:
                raise XFError("E_DOMAIN", "an unused DICT entry", cst)
            spec = (PLAIN, [keys[i] for i in ix])
        elif mode == E8PACK:
            base, p = xf.take(buf, p, cbe, 1, "base")
            w, p = dec_uv(buf, p, cbe)
            if not 1 <= w <= 8:
                raise XFError("E_DOMAIN", "E8PACK width", cst)
            offs, p = read_packed(buf, p, cbe, G, w, 256 - base[0], "E_DOMAIN", "E8PACK code above 255", cst)
            spec = (PLAIN, [base[0] + o for o in offs])
        elif mode == POW2M:
            u, p = dec_uv(buf, p, cbe)
            c = unzz(u)
            if not -MAX_C <= c <= MAX_C:
                raise XFError("E_DOMAIN", "POW2 exponent offset", cst)
            exc, p = exceptions(p)
            spec = (POW2M, c, exc)             # redundant exceptions are checked when the column is expanded
        elif mode == RUNS:
            k, p = dec_uv(buf, p, cbe)
            xf.need(k, 1 + ms, p, cbe, "runs")
            col = []
            for _ in range(k):
                ln, p = dec_uv(buf, p, cbe)
                if ln == 0 or ln > G - len(col):
                    raise XFError("E_SHAPE", "run length", cst)
                u, p = magv(p)
                col.extend([u] * ln)
            if len(col) != G:
                raise XFError("E_SHAPE", "runs do not cover the column", cst)
            spec = (PLAIN, col)
        else:
            raise AssertionError(mode)
        if p != cbe:
            raise XFError("E_LENGTH", "MAGS trailing bytes", cst)
        return spec

    def parse_links(cbs, cbe, cst):
        js = st["lineage"]
        if not js:
            raise XFError("E_DOMAIN", "LINKS with no lineage slot", cst)
        mode, wit, p = read_mode(buf, cbs, cbe, LINKS, js, n, cst)
        if mode not in KNOWN_MODES[LINKS]:
            st["links_col"] = _Col(("LINKS",), js, wit, "E_UNKNOWN_CRITICAL", f"LINKS mode {mode}")
            st["links"] = {}
            return
        out, nd = {}, len(st["dtab"])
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
        form, p = dec_uv(buf, cbs, cbe)
        if form not in KNOWN_MODES[SEEDS]:
            read_mode(buf, cbs, cbe, SEEDS, range(n), n, cst)     # framing (witness) still checked
            unknown_all("E_UNKNOWN_CRITICAL", f"SEEDS form {form}")
        seeds = derive_seeds(buf, cbs, cbe, n, cst)
        P_ = st["lists"][2]
        if all(s is None for s in seeds):
            raise XFError("E_DOMAIN", "SEEDS gives no member a seed", cst)
        for j, s in enumerate(seeds):
            if s is not None and P_[st["sel"][2][j]].has_seed_type:
                raise XFError("E_DUPLICATE", "seed for a PROV template that holds a SEED-type record", cst)
        st["seeds"] = seeds

    def parse_payload(cbs, cbe, cst):
        mode, wit, p = read_mode(buf, cbs, cbe, PAYLOAD, range(n), n, cst)
        if mode not in KNOWN_MODES[PAYLOAD]:
            unknown_all("E_UNKNOWN_CRITICAL", f"PAYLOAD mode {mode}")
        if cbe - p != st["P"]:
            raise XFError("E_LENGTH", "PAYLOAD length", cst)
        st["payload"] = (p, cbe)

    try:
        return _parse_group_body(buf, be, pos, n, L, root, st, info, local, retained, resolve, before_body, on_body,
                                 unknown_all)
    except _AllUnknown as e:
        # every member may depend on this element: refuse all, unverified (the reader cannot know the writer's X_j)
        return _all_refused(n, info, (e.code, e.detail), False)


def _parse_group_body(buf, be, pos, n, L, root, st, info, local, retained, resolve, before_body, on_body, unknown_all):
    # ---- the child sequence (DESIGN.md sec 3, step 3)
    last, cpos = -1, pos
    while cpos < be:
        t, v, cbs, cbe, cst = read_header(buf, cpos, be)
        if t < last:
            raise XFError("E_ORDER", f"type {t} after {last}", cst)
        if t == last and t in G_ALLOWED and t not in G_REPEAT:
            raise XFError("E_DUPLICATE", f"type {t}", cst)
        last, cpos = t, cbe
        if t not in KNOWN3:
            if not xf.is_ignorable(t):
                unknown_all("E_UNKNOWN_CRITICAL", f"GROUP child type {t}")
            before_body(t)
            retained.append((t, bytes(buf[cst:cbe])))
            continue
        if t not in G_ALLOWED:
            raise XFError("E_UNEXPECTED", f"{NEW.get(t) or xf.NAME.get(t)} not allowed in a GROUP", cst)
        if v != 1:
            unknown_all("E_VERSION", f"{NEW.get(t) or xf.NAME.get(t)} v{v}")
        before_body(t)
        on_body(t, cbs, cbe, cst)
    if not st["resolved"]:
        resolve()
    info["retained"] = [r.hex() for _, r in retained]
    R, B, P_, X = st["lists"]
    sel = st["sel"]
    # ---- after the child sequence (step 5)
    if st["payload"] is None:
        raise XFError("E_MISSING", "PAYLOAD", be)
    for ti, bt in enumerate(B):
        for a in range(bt.arrays):
            if st["G"].get(ti, 0) and (ti, a) not in st["mags"]:
                raise XFError("E_MISSING", f"MAGS for template {ti} array {a}", be)
    if st["links"] is None and st["lineage"]:
        raise XFError("E_MISSING", "LINKS", be)
    if st["dtab"] and not st["lineage"]:
        raise XFError("E_DOMAIN", "DTAB in a group without lineage members", be)
    mems, off = [], st["payload"][0]
    for j in range(n):
        rt, bt, pt = R[sel[0][j]], B[sel[1][j]], P_[sel[2][j]]
        xt = X[sel[3][j] - 1] if sel[3][j] else None
        data = bytes(buf[off:off + rt.dsize])
        off += rt.dsize
        if rt.etype == "trit5":
            _check_trit5(data, rt.nelem, be)
        seed = st["seeds"][j] if st["seeds"] is not None else None
        mems.append(Mem(rt, bt, pt, xt, data, None, None, seed))
    # a member whose REPR holds a record outside the draft.3 registry has no SPEC 6.6 digest a draft.3 reader can
    # compute: it may not carry a DIGEST shell or be cited as a sibling (sec 2.8); writers send it inline or use DTAB
    for j, m in enumerate(mems):
        if m.rt.lenient and m.xt is not None and m.xt.dg_kids is not None:
            raise XFError("E_DOMAIN", f"member {j}: DIGEST shell on a REPR outside the draft.3 registry", be)
    for j, items in (st["links"] or {}).items():
        for code in items:
            if not code & 1 and mems[code >> 1].rt.lenient:
                raise XFError("E_DOMAIN", f"member {j} cites sibling {code >> 1}, whose REPR is outside the draft.3 "
                              "registry (its digest is not defined for a draft.3 reader)", be)
    # ---- dependants of columns this reader cannot decode (scoped refusal)
    cols = st["cols"]
    if st["links_col"] is not None:
        cols[("LINKS",)] = st["links_col"]
    blocked_by = {}                                # member -> (code, detail) of a column it cannot be expanded without
    for c in cols.values():
        if c.code is not None:
            for j in c.K:
                blocked_by.setdefault(j, (c.code, c.detail))
    # ---- the expansion limit (step 6): every size this reader can compute, before anything is materialised
    lk = st["links_col"] is not None
    for j, m in enumerate(mems):
        if m.pt.has_inputs and not lk:
            m.inputs = [b""] * len(st["links"][j])
    E = sum(m.value_len() for j, m in enumerate(mems) if not (lk and m.pt.has_inputs))
    info["expansion"] = E
    if E > exp_limit(L):
        raise XFError("E_LIMIT", f"expansion {E} B exceeds {exp_limit(L)} B for a {L} B group", be)
    # ---- materialise magnitudes and inputs of the columns this reader decoded
    for ti, bt in enumerate(B):
        if not bt.arrays or not st["G"].get(ti):
            continue
        users = [mems[j] for j in st["users"][ti]]
        G = st["G"][ti]
        for a in range(bt.arrays):
            spec = st["mags"][(ti, a)]
            if spec is None:
                continue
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
                    if col[i] == u:
                        raise XFError("E_DOMAIN", "redundant POW2 exception (equal to the rule's value)", be)
                    col[i] = u
            colb = struct.pack(f"<{G}{MUFMT[bt.mt]}", *col)
            ms, q = MSIZE[bt.mt], 0
            for m in users:
                if m.mags is None:
                    m.mags = [None] * bt.arrays
                m.mags[a] = colb[q:q + m.g * ms]
                q += m.g * ms
    for j, m in enumerate(mems):
        if m.mags is None:
            m.mags = [b""] * m.bt.arrays
        if m.pt.has_inputs and not lk:
            m.inputs = [st["dtab"][c >> 1] if c & 1 else mems[c >> 1].digest() for c in st["links"][j]]
    # ---- leaves (step 7): computed from X_j, or taken from the witness of the column a member cannot be expanded
    #      without; a known non-base column whose witness disagrees with the computed leaf is scoped like a failure
    expandable = [j not in blocked_by and None not in m.mags for j, m in enumerate(mems)]
    leaves = [None] * n
    xs = [None] * n
    for j, m in enumerate(mems):
        if expandable[j]:
            xs[j] = m.value_record()
            leaves[j] = sha(b"\x00", xs[j])
    for key, c in list(cols.items()):
        if c.code is None and c.wit:
            if any(leaves[j] is not None and leaves[j] != c.wit[j] for j in c.K):
                c.code, c.detail = "E_DIGEST", f"{c.detail}: a witness leaf differs from the expansion"
                for j in c.K:
                    blocked_by.setdefault(j, (c.code, c.detail))
                    expandable[j] = False
                    xs[j], leaves[j] = None, None
    for c in cols.values():
        if c.code is not None and c.wit:
            for j in c.K:
                if leaves[j] is None:
                    leaves[j] = c.wit[j]
                elif not expandable[j] and leaves[j] != c.wit[j]:
                    raise XFError("E_DIGEST", f"member {j}: two witnesses disagree", be)
    root_ok = None
    if all(lf is not None for lf in leaves):
        for j in range(n):
            if expandable[j]:
                mems[j]._x = xs[j]
        got = group_root(mems, retained) if all(expandable) else root_of_leaves(leaves)    # step 8
        if got != root:
            raise XFError("E_DIGEST", "group digest does not match the expansion", be)
        root_ok = True
    info["root_verified"] = bool(root_ok)
    if not root_ok:
        # some member's leaf is unknown: only possible when every member depends on a column this reader cannot
        # decode (a non-base column without a witness); the root cannot be verified, nothing is delivered
        code, detail = next(iter(blocked_by.values()))
        return _all_refused(n, info, (code, detail + "; root not verifiable"), False, mems, xs)
    # ---- deliver what was hashed (step 9): each value is parsed from the bytes X_j that entered the root
    values, refused = [None] * n, {}
    for j in range(n):
        if not expandable[j]:
            code, detail = blocked_by[j]
            refused[j] = _member_refusal(j, mems[j], code, detail, True, None)
            continue
        try:
            values[j] = mems[j].rich = _rich_of_record(xs[j])
        except XFError as e:
            if e.code not in UNKNOWN_CODES:
                raise XFError("E_DOMAIN", f"member {j}: expansion is not a valid VALUE ({e.code} {e.detail})", be) from None
            refused[j] = _member_refusal(j, mems[j], e.code, e.detail, True, xs[j])
    info["values"], info["refused"], info["expansions"] = values, refused, xs
    return mems, info


def _member_refusal(j, m, code, detail, verified, x):
    d = m.digest()
    return {"member": j, "code": code, "detail": detail, "digest": d.hex() if d else None, "root_verified": verified,
            "expansion": x.hex() if x is not None else None}


def _all_refused(n, info, why, verified, mems=None, xs=None):
    code, detail = why
    info["values"] = [None] * n
    info["refused"] = {j: (_member_refusal(j, mems[j], code, detail, verified, xs[j] if xs else None) if mems else
                           {"member": j, "code": code, "detail": detail, "digest": None, "root_verified": False,
                            "expansion": None}) for j in range(n)}
    info["expansions"] = xs or [None] * n
    info.setdefault("root_verified", verified)
    info.setdefault("expansion", None)
    return mems or [], info


def _rich_of_record(x):
    """The RichValue of an expanded VALUE record, by the draft.2 reader (with draft.3 types known)."""
    mv = memoryview(x)
    _, _, bs, be, _ = read_header(mv, 0, len(x))
    obj = _d3(xf.parse_body, T["VALUE"], mv, bs, be, xf.Ctx(), 1)
    return S.from_xf_value(obj, [], [])


def derive_seeds(buf, cbs, cbe, n, cst):
    """The members' seeds from a SEEDS body in a base form (DESIGN.md sec 2.6), field by field. Module-level so that a
    test can model a reader whose SEEDS parser diverges (it runs before the root check: such a reader gets E_DIGEST)."""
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


def _check_trit5(data, ne, off):
    for i, b in enumerate(data):
        if b >= 243:
            raise XFError("E_DOMAIN", "trit5 byte >= 243", off)
        if i == len(data) - 1 and ne % 5:
            if any(dg != 1 for dg in xf.trit_digits(b)[ne % 5:]):
                raise XFError("E_DOMAIN", "trit5 padding not zero trits", off)


# ------------------------------------------------------------------------ stream reader --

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
    """Yield, in stream order: ('value', Mem-or-RichValue, expanded-or-raw record), ('group', info, None) and
    ('refused', report, None). A group member is yielded as its Mem; its delivered value is Mem.rich, parsed from X_j.
    salvage=False: the strict reader. The first refusal of any kind raises (a fault, or an element it does not
    implement), as the draft.2 reference reader stops at the first error.
    salvage=True: the reader of DESIGN.md sec 6. An element it does not implement refuses only the members that depend
    on it (one report per member); a fault inside a framed GROUP or VALUE refuses that record (one report). Framing
    errors, HELLO/SELECT/DEFS errors and positional errors stop the stream."""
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
        d3 = label in (None, LABEL3)
        known = t in xf.KNOWN_VERSIONS or (d3 and t in NEW)
        top = t in (T["HELLO"], T["SELECT"], T["VALUE"], T["DEFS"], T["ERROR"]) or (d3 and t == GROUP)
        if not known or not top:
            if xf.is_ignorable(t):
                first = False
                continue
            raise XFError("E_UNKNOWN_CRITICAL" if not known else "E_UNEXPECTED", f"type {t}", start)
        if t in (T["VALUE"], T["DEFS"], GROUP) and label is None:
            raise XFError("E_UNEXPECTED", "value before the eca.xf version is fixed", start)
        if t == GROUP:
            first = False
            if v not in READ_VERSIONS:
                e = XFError("E_VERSION", f"GROUP v{v}", start)
                if not salvage:
                    raise e
                yield "refused", {"offset": start, "length": be - start, "type": t, "version": v, "code": e.code,
                                  "detail": e.detail, "n": _group_n(buf, bs, be)}, None
                continue
            try:
                mems, info = parse_group(buf, bs, be, start)          # v == 1 here (READ_VERSIONS)
            except XFError as e:
                if not salvage:
                    raise
                yield "refused", {"offset": start, "length": be - start, "type": t, "version": v, "code": e.code,
                                  "detail": e.detail, "n": _group_n(buf, bs, be)}, None
                continue
            refused = info["refused"]
            if refused and not salvage:
                r = refused[min(refused)]
                raise XFError(r["code"], f"member {r['member']}: {r['detail']}", start)
            _tcache_commit(info.pop("_staged", {}) if not refused else {})
            info.pop("_staged", None)
            yield "group", info, None
            for j in range(info["n"]):
                if j in refused:
                    yield "refused", dict(refused[j], offset=start, length=be - start, type=t, n=info["n"]), None
                else:
                    yield "value", mems[j], info["expansions"][j]       # mems[j].rich: parsed from X_j at the root check
            continue
        if v != 1:
            if xf.is_ignorable(t):
                continue
            raise XFError("E_VERSION", f"type {t} v{v}", start)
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
            yield "value", S.from_xf_value(obj, list(ctx.reprs), list(ctx.provs)), bytes(buf[start:be])
        first = False


def _rich(x):
    """The delivered value: for a group member, the RichValue parsed from X_j when its root was checked (never
    re-derived from the member's fields afterwards: DESIGN.md sec 6.1, deliver what you hashed)."""
    return x.rich if isinstance(x, Mem) else x


def decode(b):
    """The strict reader: every value in stream order; the first refusal raises."""
    return [_rich(x) for kind, x, _ in walk(b) if kind == "value"]


def decode_report(b):
    """The salvaging reader (DESIGN.md sec 6). Returns {"items": [("value", RichValue) | ("refused", report)] in stream
    order, "values": [...], "refused": [...]}. A member refusal gives the group's offset, the member index, the code,
    the member's SPEC 6.6 digest when this reader can compute it, whether the group root was verified, and the member's
    expansion when computable (for opaque forwarding). A record refusal gives offset, length, type, code and n (None
    when unreadable). See DESIGN.md sec 6.3 for what a coordinator must not commit."""
    items = []
    for kind, x, _ in walk(b, salvage=True):
        if kind == "value":
            items.append((kind, _rich(x)))
        elif kind == "refused":
            items.append((kind, x))
    return {"items": items, "values": [x for k, x in items if k == "value"],
            "refused": [x for k, x in items if k == "refused"]}


def expand(b):
    """Every value's expanded draft.2 VALUE record, in order: a GROUP member gives X_j (the bytes its root covers);
    an inline VALUE gives its own record byte for byte (references unresolved)."""
    return [raw for kind, x, raw in walk(b) if kind == "value"]


def groups(b):
    """Per accepted GROUP: n, version, root, expansion, length, body, retained unknown safe-to-ignore children (hex)."""
    return [{k: v for k, v in x.items() if k not in ("values", "expansions", "refused")}
            for kind, x, _ in walk(b) if kind == "group"]


def diag(b):
    """A diagnostic form (S-O1): every top-level record; for a GROUP, its fixed part and each child with its generic
    column framing (target, mode, witness size, body length) or its template diagnostic. Reads framing only."""
    out, buf, pos = [], memoryview(b), 0
    while pos < len(b):
        t, v, bs, be, st = read_header(buf, pos, len(b))
        pos = be
        if t != GROUP:
            out.append({"t": NEW.get(t) or xf.NAME.get(t, t), "v": v, "len": be - st})
            continue
        n, p = dec_uv(buf, bs, be)
        alg, p = dec_uv(buf, p, be)
        g = {"t": "GROUP", "v": v, "len": be - st, "n": n, "alg": alg, "root": bytes(buf[p:p + 32]).hex(), "children": []}
        p += 32
        while p < be:
            ct, cv, cbs, cbe, cst = read_header(buf, p, be)
            p = cbe
            c = {"t": NEW.get(ct) or xf.NAME.get(ct, ct), "v": cv, "len": cbe - cst}
            try:
                q = cbs
                if ct in (SEL, MAGS):
                    tgt, q = dec_uv(buf, q, cbe)
                    c["target"] = tgt
                    if ct == MAGS:
                        arr, q = dec_uv(buf, q, cbe)
                        c["array"] = arr
                if ct in (SEL, MAGS, LINKS, SEEDS, PAYLOAD):
                    md, q = dec_uv(buf, q, cbe)
                    c["mode"] = md
                    c["mode_name"] = MODE_NAME.get(md, "?") if ct == MAGS else md
                    c["base"] = md in BASE_MODES[ct]
                    if md not in BASE_MODES[ct]:
                        nw, q = dec_uv(buf, q, cbe)
                        c["witness_leaves"] = nw
                        q += 32 * nw
                    c["mode_body_len"] = cbe - q
                elif ct in (T["REPR"], T["BOUND"], T["PROV"]):
                    c["diag"] = _d3(xf.parse_body, ct, buf, cbs, cbe, xf.Ctx(), 2)
            except XFError as e:
                c["error"] = f"{e.code} {e.detail}"
            g["children"].append(c)
        out.append(g)
    return out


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
    """Every limit a reader enforces on a GROUP (DESIGN.md sec 7). The encoder checks all of them before it emits a
    group, so it never writes a group its own reader rejects."""
    return body_len <= MAX_GROUP_LEN and n <= MAX_N and n <= body_len - uvlen(n) and expansion <= exp_limit(body_len)


def _emit(mems, xvs, pol, out):
    """Encode a run of members: a GROUP if it is within every reader limit and (unless forced) is smaller than inline.
    Otherwise halve the run (F1, partition); one member that still does not fit goes inline."""
    if not mems:
        return
    rec, _ = canon(mems, (), None, None, pol)
    _, _, bs, be, _ = read_header(rec, 0, len(rec))
    if not group_fits(len(mems), be - bs, expansion_size(mems)):
        if len(mems) == 1:
            out.append(("v", xf.enc_value(xvs[0], [])))
            return
        h = len(mems) // 2
        _emit(mems[:h], xvs[:h], pol, out)
        _emit(mems[h:], xvs[h:], pol, out)
        return
    if not pol["force"]:
        inl = [xf.enc_value(x, []) for x in xvs]
        if sum(map(len, inl)) <= len(rec):
            out.extend(("v", r) for r in inl)
            return
    out.append(("g", rec))


def encode(values, policy=None):
    """Values -> a file stream. The encoder never changes a value. A value whose DIGEST does not match its content
    (SPEC 6.6) is sent inline, unchanged, so every reader refuses it with E_DIGEST as in draft.2 (review 1, R8).
    policy: DEFAULT_POLICY keys; 'random': seed makes every free choice at random among the valid ones."""
    pol = dict(DEFAULT_POLICY, **(policy or {}))
    staged = {}
    out, run, xvs, pay = [], [], [], 0
    for v in values:
        m, xv = member_of(v, staged)
        if m.bad_digest or (len(m.data) > pol["inline_bytes"] and not pol["force"]):
            _emit(run, xvs, pol, out)
            run, xvs, pay = [], [], 0
            out.append(("v", xf.enc_value(xv, [])))
            continue
        if run and (len(run) >= min(pol["max_members"], MAX_N) or pay + len(m.data) > pol["max_payload"]):
            _emit(run, xvs, pol, out)
            run, xvs, pay = [], [], 0
        run.append(m)
        xvs.append(xv)
        pay += len(m.data)
    _emit(run, xvs, pol, out)
    label = LABEL3 if any(k == "g" for k, _ in out) else "draft.2"
    return _hello(label) + b"".join(r for _, r in out)


def encode_group(values, retained=(), gv=None, policy=None):
    """Exactly one GROUP holding `values`, with `retained` unknown safe-to-ignore GROUP children (raw records, or hex as
    groups() reports them) carried verbatim. Raises ValueError if the group would break a reader limit or a value cannot
    be a member. The root does not cover retained children, so it is the root of the same members without them."""
    staged = {}
    ms = [member_of(v, staged)[0] for v in values]
    kids = []
    for r in retained:
        r = bytes.fromhex(r) if isinstance(r, str) else bytes(r)
        t, _, _, _, _ = read_header(r, 0, len(r))
        if t in KNOWN3 or not xf.is_ignorable(t):
            raise ValueError(f"type {t} is not an unknown safe-to-ignore GROUP child")
        kids.append((t, r))
    rec, _ = canon(ms, kids, None, gv, policy)
    _, _, bs, be, _ = read_header(rec, 0, len(rec))
    if not group_fits(len(ms), be - bs, expansion_size(ms)):
        raise ValueError("the group would break a reader limit (DESIGN.md sec 7); partition it (F1)")
    return _hello(LABEL3) + rec
