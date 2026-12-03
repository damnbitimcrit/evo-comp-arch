"""What the integer-only POW2 rule buys, and what group size costs (metadata bytes per value; all lossless).

    cd /home/user/sq0 && python3 evidence/scripts/formal_xf_economy/candidates/synthesis/ablation.py [--quick]

Profiles (DESIGN.md sec 2.4, sec 4.4): off (no POW2), e8 (POW2 for e8 columns only: the rule as first proposed), all
(every mtype). Each profile is a GROUP version with its own frozen CANON (all = v1, the proposal; e8 = v232 and off = v240,
measurement-only counterfactuals whose two-byte version number adds one byte per group). The profile selects the version
the writer emits; the reader reads all three. Variant workloads put POW2-shaped bounds where the benchmark has other
shapes, to show what the rule does when it applies.
"""
import os
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import codec as C  # noqa: E402
import baselines as B  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402

QUICK = "--quick" in sys.argv


def e8(x):
    return W.mag(x, "e8")


def W1e8(n=10000):
    """W1 with its certified bound written as e8: RU_e8(2^-53 |x|)."""
    return [dict(v, bound=W.b_abs([e8(abs(struct.unpack("<d", v["data"])[0]) * 2.0 ** -53)], mtype="e8")) for v in W.W1(n)]


def W5abs(n=1000, m=1000):
    """W5 with a per-element absolute conversion bound RU_e8(2^-24 |x|) instead of the uniform relative one."""
    out = []
    for v in W.W5(n, m):
        xs = struct.unpack(f"<{m}f", v["data"])
        out.append(dict(v, bound=W.bound("abs", "element", "e8", [e8(abs(x) * 2.0 ** -24) if x else 0.0 for x in xs])))
    return out


def W6p2(n=100, m=1000):
    """W6 with a pure power-of-two noise model RU_e8(2^-6 |x|) instead of RU_e8(0.02|x| + 1e-4)."""
    out = []
    for v in W.W6(n, m):
        xs = struct.unpack(f"<{m}f", v["data"])
        out.append(dict(v, bound=dict(v["bound"], eps=[e8(abs(x) * 2.0 ** -6) if x else 0.0 for x in xs])))
    return out


def rp_framing(rec_len, chunk=65519):
    """Profile R cost of one record: RP_REC frames (type 0x78, version 1, uvarint length, AEAD tag of 16 bytes) per chunk."""
    out, left = 0, rec_len
    while True:
        c = min(left, chunk)
        out += 2 + C.uvlen(c + 16) + 16
        left -= c
        if left <= 0:
            return out


def records(b, pos):
    out = []
    while pos < len(b):
        _, _, bs, be, st = C.read_header(b, pos, len(b))
        out.append(b[st:be])
        pos = be
    return out


def run(vals, pol=None):
    b = C.encode(vals, pol)
    assert S.same(vals, C.decode(b))[0]
    return (len(b) - S.payload_bytes(vals)) / max(1, len(vals))


def main():
    wl = dict(W.ALL)
    if QUICK:
        wl = {k: (lambda f=f, k=k: f() if k not in ("W5", "W8") else []) for k, f in wl.items()}
    wl.update({"W1e8": W1e8, "W5abs": (lambda: W5abs(100)) if QUICK else W5abs, "W6p2": W6p2})
    print("== POW2 contribution: metadata B/value by profile")
    print(f"   {'workload':8s} {'off':>9s} {'e8':>9s} {'all':>9s}   {'e8 buys':>9s} {'all buys':>9s}")
    for name, gen in wl.items():
        vals = gen()
        if not vals:
            continue
        r = {}
        for prof in ("off", "e8", "all"):
            C.POW2 = prof
            r[prof] = run(vals)
        C.POW2 = "all"
        print(f"   {name:8s} {r['off']:9.2f} {r['e8']:9.2f} {r['all']:9.2f}   {r['off'] - r['e8']:9.2f} {r['off'] - r['all']:9.2f}", flush=True)
    print("\n== group size (profile all): metadata B/value, and the unit a reader must hold and validate to read one value")
    print(f"   {'workload':8s} " + " ".join(f"{h:>16s}" for h in ("default", "max 4096", "max 256", "max 16")))
    for name in ("W1", "W2", "W3", "W4", "W9"):
        vals = W.ALL[name]()
        cells = []
        for pol in ({}, {"max_members": 4096}, {"max_members": 256}, {"max_members": 16}):
            b = C.encode(vals, pol)
            gs = C.groups(b)
            unit = max((g["length"] for g in gs), default=0)
            cells.append(f"{run(vals, pol):7.2f} ({unit / 1024:5.1f}K)")
        print(f"   {name:8s} " + " ".join(f"{c:>16s}" for c in cells), flush=True)
    print("\n== under record protection: Profile R framing (security/profile-record.md sec 3-4) added to each record")
    print("   per record: one RP_REC frame per chunk of at most 65519 bytes, each frame = type, version, length, 16-byte tag")
    print("   (HELLO excluded: it travels in the handshake). Bytes per value: metadata + framing, and framing alone")
    print(f"   {'workload':8s} {'inline':>16s} {'synthesis':>16s}")
    for name in ("W1", "W2", "W3", "W4", "W5", "W6", "W7", "W9", "W10"):
        vals = W.ALL[name]()
        cells = []
        for enc in (B.Inline.encode, C.encode):
            b = enc(vals)
            recs = records(b, 0)
            h = len(recs[0])
            fr = sum(rp_framing(len(r)) for r in recs[1:])
            meta = (len(b) - h - S.payload_bytes(vals)) / len(vals)
            cells.append(f"{meta + fr / len(vals):8.2f} ({fr / len(vals):5.2f})")
        print(f"   {name:8s} " + " ".join(f"{c:>16s}" for c in cells), flush=True)
    print("\n== decode time, pure Python (s): synthesis decode includes the root and the canonical re-check")
    for name in ("W1", "W2", "W5", "W9"):
        vals = W.ALL[name]()
        b = C.encode(vals)
        t0 = time.perf_counter()
        C.decode(b)
        print(f"   {name}: {time.perf_counter() - t0:.2f}")


if __name__ == "__main__":
    main()
