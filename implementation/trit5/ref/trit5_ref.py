#!/usr/bin/env python3
"""Independent Python reference for trit5.

Written from the format definition in README.md, not from src/trit5.c. Where
the C code computes with integer arithmetic, this file builds explicit tables
by enumeration and uses exact fractions, so that a shared arithmetic slip
would show up as a difference.

    trit5_ref.py selftest   run the reference's own checks
    trit5_ref.py dump       print the cross-check dump (compare with the C
                            dump tool's output)

Standard library only.
"""
import itertools
import math
import sys
from fractions import Fraction

# --- control-code name table: keep in step with TRIT5_CONTROL_CODES in
# --- include/trit5.h. Only 243..245 are known assignments (audit B2, G3).
ASSIGNED = {243: "UNCERTAIN", 244: "POISON", 245: "NOT_READY", 246: "BIAS_DRIFT"}
CONTROL_NAMES = {b: ASSIGNED.get(b, "RESERVED_%d" % b) for b in range(243, 256)}

STATUS = {
    0: "TRIT5_OK", 1: "TRIT5_END", -1: "TRIT5_ERR_ARG", -2: "TRIT5_ERR_TRIT",
    -3: "TRIT5_ERR_CONTROL", -4: "TRIT5_ERR_TQ1_INVALID",
    -5: "TRIT5_ERR_TQ1_TAIL", -6: "TRIT5_ERR_NOSPACE", -7: "TRIT5_ERR_LENGTH",
    -8: "TRIT5_ERR_PADDING", -9: "TRIT5_ERR_UNALIGNED",
    -10: "TRIT5_ERR_NOT_CONTROL",
}


class Trit5Error(Exception):
    def __init__(self, status, index=None):
        super().__init__(status)
        self.status = status
        self.index = index


# --- trit5-raw: the 243 tuples of five trits in lexicographic order, first
# --- trit most significant, -1 < 0 < +1. Byte value = position in that list.
TUPLES = list(itertools.product((-1, 0, 1), repeat=5))
RAW_OF_TUPLE = {t: i for i, t in enumerate(TUPLES)}

# --- TQ1_0: stored byte = ceil(value * 256 / 243), exact arithmetic.
TQ1_OF_RAW = [math.ceil(Fraction(v * 256, 243)) for v in range(243)]
RAW_OF_TQ1 = {q: v for v, q in enumerate(TQ1_OF_RAW)}


def pack5(trits):
    try:
        return RAW_OF_TUPLE[tuple(trits)]
    except KeyError:
        raise Trit5Error("TRIT5_ERR_TRIT")


def unpack5(byte):
    if byte >= len(TUPLES):
        raise Trit5Error("TRIT5_ERR_CONTROL")
    return TUPLES[byte]


def raw_to_tq1(byte):
    if byte > 242:
        raise Trit5Error("TRIT5_ERR_CONTROL")
    return TQ1_OF_RAW[byte]


def tq1_to_raw(byte):
    if byte not in RAW_OF_TQ1:
        raise Trit5Error("TRIT5_ERR_TQ1_INVALID")
    return RAW_OF_TQ1[byte]


def pack(trits):
    """Trit list -> bytes; last group completed with 0 trits."""
    trits = list(trits)
    for i, t in enumerate(trits):
        if t not in (-1, 0, 1):
            raise Trit5Error("TRIT5_ERR_TRIT", i)
    trits += [0] * (-len(trits) % 5)
    return bytes(pack5(trits[i:i + 5]) for i in range(0, len(trits), 5))


def unpack(data, n_trits):
    if len(data) != -(-n_trits // 5):
        raise Trit5Error("TRIT5_ERR_LENGTH")
    for i, b in enumerate(data):
        if b > 242:
            raise Trit5Error("TRIT5_ERR_CONTROL", i)
    flat = [t for b in data for t in unpack5(b)]
    if any(t != 0 for t in flat[n_trits:]):
        raise Trit5Error("TRIT5_ERR_PADDING", len(data) - 1)
    return flat[:n_trits]


def stream_encode(items):
    """items: list of ("trits", [..]) / ("pad",) / ("control", code).
    A final pad is implied."""
    out = bytearray()
    pending = []
    for item in items + [("pad",)]:
        if item[0] == "trits":
            pending += list(item[1])
            while len(pending) >= 5:
                out.append(pack5(pending[:5]))
                del pending[:5]
        elif item[0] == "pad":
            if pending:
                out += pack(pending)
                pending = []
        else:
            if item[1] < 243:
                raise Trit5Error("TRIT5_ERR_NOT_CONTROL")
            if pending:
                raise Trit5Error("TRIT5_ERR_UNALIGNED")
            out.append(item[1])
    return bytes(out)


def stream_decode(data, n_expected=None):
    """-> (trits, [(code, byte_pos, data_before), ...])"""
    data_bytes = [b for b in data if b <= 242]
    events = []
    seen = 0
    for pos, b in enumerate(data):
        if b <= 242:
            seen += 1
        else:
            events.append((b, pos, seen))
    if n_expected is None:
        n_expected = 5 * len(data_bytes)
    try:
        trits = unpack(bytes(data_bytes), n_expected)
    except Trit5Error as e:
        if e.status == "TRIT5_ERR_PADDING":
            last = max(i for i, b in enumerate(data) if b <= 242)
            raise Trit5Error(e.status, last)
        raise
    return trits, events


# --- TQ1_0 block (256 elements): which elements each stored byte holds,
# --- most significant digit first. Written from README "TQ1_0 block layout".
BLOCK_BYTES = (
    [[b + 32 * k for k in range(5)] for b in range(32)]             # qs[0..31]
    + [[160 + b + 16 * k for k in range(5)] for b in range(16)]     # qs[32..47]
    + [[240 + b + 4 * k for k in range(4)] for b in range(4)]       # qh[0..3]
)


def block_pack(trits):
    assert len(trits) == 256
    out = []
    for elems in BLOCK_BYTES:
        group = [trits[e] for e in elems]
        if len(group) == 4:
            group.append(-1)  # fifth digit 0 == trit -1
        out.append(raw_to_tq1(pack5(group)))
    return bytes(out[:48]), bytes(out[48:])


def block_unpack(qs, qh):
    trits = [None] * 256
    for i, (elems, q) in enumerate(zip(BLOCK_BYTES, bytes(qs) + bytes(qh))):
        try:
            group = unpack5(tq1_to_raw(q))
        except Trit5Error as e:
            raise Trit5Error(e.status, i)
        if len(elems) == 4 and group[4] != -1:
            raise Trit5Error("TRIT5_ERR_TQ1_TAIL", i)
        for e, t in zip(elems, group):
            trits[e] = t
    return trits


# --- test-vector generator (README "Test vectors")
class Lcg:
    def __init__(self, seed):
        self.x = seed

    def trit(self):
        self.x = (self.x * 1103515245 + 12345) % (1 << 31)
        return (self.x >> 16) % 3 - 1

    def trits(self, n):
        return [self.trit() for _ in range(n)]


def tstr(trits):
    return "".join("-0+"[t + 1] for t in trits)


def dump(out):
    w = lambda s: out.write(s + "\n")
    for s in range(-10, 2):
        w("STATUS %d %s" % (s, STATUS[s]))
    for b in range(256):
        if b in CONTROL_NAMES:
            w("RAW %d CONTROL %s %s" % (
                b, CONTROL_NAMES[b], "assigned" if b in ASSIGNED else "reserved"))
        else:
            w("RAW %d DATA %s TQ1 %d" % (b, tstr(unpack5(b)), raw_to_tq1(b)))
    for q in range(256):
        if q in RAW_OF_TQ1:
            t = unpack5(RAW_OF_TQ1[q])
            w("TQ1 %d VALID RAW %d TRITS %s QH %s" % (
                q, RAW_OF_TQ1[q], tstr(t), tstr(t[:4]) if t[4] == -1 else "-"))
        else:
            w("TQ1 %d INVALID" % q)
    for b in range(256):
        for n in range(1, 6):
            try:
                w("UNPACK %d %d TRIT5_OK %s" % (b, n, tstr(unpack(bytes([b]), n))))
            except Trit5Error as e:
                w("UNPACK %d %d %s" % (b, n, e.status))
    for n in range(41):
        t = Lcg(n + 1).trits(n)
        w("PACK %d %s %s" % (n, tstr(t), pack(t).hex()))
    for i in range(16):
        g = Lcg(100 + i)
        items = []
        for seg in range(4):
            items.append(("trits", g.trits((i + 2 * seg) % 11)))
            items.append(("pad",))
            items.append(("control", 243 + (5 * i + 3 * seg) % 13))
        items.append(("trits", g.trits(i % 7)))
        data = stream_encode(items)
        w("STREAM %d %s" % (i, data.hex()))
        trits, events = stream_decode(data)
        w("DECODE %d %d %s%s" % (i, len(trits), tstr(trits), "".join(
            " %s@%d/%d" % (CONTROL_NAMES[c], p, d) for c, p, d in events)))
    for seed in range(1, 9):
        qs, qh = block_pack(Lcg(seed * 7919).trits(256))
        w("BLOCK %d %s %s" % (seed, qs.hex(), qh.hex()))


def selftest():
    n = 0

    def check(cond, what):
        nonlocal n
        n += 1
        if not cond:
            raise AssertionError(what)

    audit_unused = [1, 20, 40, 60, 79, 99, 119, 138, 158, 178, 197, 217, 237]
    check(len(TUPLES) == 243, "243 data values")
    check(len(CONTROL_NAMES) == 13 and len(set(CONTROL_NAMES.values())) == 13,
          "13 distinct control names")
    check(sorted(set(range(256)) - set(TQ1_OF_RAW)) == audit_unused,
          "unused TQ1_0 bytes match audit B2")
    check(sum(q >= 243 for q in TQ1_OF_RAW) == 13, "13 images in 243..255")
    check(len(set(TQ1_OF_RAW)) == 243, "TQ1_0 map injective")
    for v in range(243):
        t = unpack5(v)
        check(pack5(t) == v, "raw round trip")
        check(v == sum((d + 1) * 3 ** (4 - i) for i, d in enumerate(t)),
              "base-3 value, first trit most significant")
        q = raw_to_tq1(v)
        check(q == (v * 256 + 242) // 243, "upstream integer formula")
        check(tq1_to_raw(q) == v, "tq1 round trip")
        # digits as llama.cpp dequantize_row_tq1_0 extracts them
        for k in range(5):
            check((((q * 3 ** k) & 0xFF) * 3) >> 8 == t[k] + 1, "upstream digit")
    for b in range(256):
        for fn, ok in ((unpack5, b <= 242), (raw_to_tq1, b <= 242),
                       (tq1_to_raw, b not in audit_unused)):
            try:
                fn(b)
                check(ok, "accepted")
            except Trit5Error:
                check(not ok, "rejected")
    for length in range(0, 33):
        t = Lcg(length + 1).trits(length)
        data = pack(t)
        check(len(data) == (length + 4) // 5, "packed size")
        check(unpack(data, length) == t, "array round trip")
    for seed in range(1, 9):
        t = Lcg(seed * 7919).trits(256)
        qs, qh = block_pack(t)
        check(len(qs) == 48 and len(qh) == 4, "block sizes")
        check(block_unpack(qs, qh) == t, "block round trip")
    check(sorted(e for g in BLOCK_BYTES for e in g) == list(range(256)),
          "block layout covers each element once")
    data = stream_encode([("trits", [1, -1, 1]), ("pad",), ("control", 244)])
    check(data == bytes([184, 244]), "stream example from README")
    check(stream_decode(data, 3) == ([1, -1, 1], [(244, 1, 1)]), "stream decode")
    print("python reference selftest: %d checks, 0 failed: PASS" % n)


if __name__ == "__main__":
    if sys.argv[1:] == ["dump"]:
        dump(sys.stdout)
    elif sys.argv[1:] == ["selftest"]:
        selftest()
    else:
        sys.exit(__doc__)
