"""Breakdown and side measurements for scoped-groups (not part of the codec).

    python3 measure.py [--only W1,W4]        (honours the SG_* policy variables of codec.py)

Per workload: metadata bytes per value by record type, random-access unit (bytes a
reader must hold to decode one value), and generic compression applied ON TOP of the
encoding, reported separately (the design does not rely on it).
"""
import argparse
import collections
import importlib.util
import lzma
import os
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("sg_codec", os.path.join(HERE, "codec.py"))
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402

xf = C.xf
NAMES = {C.DTAB: "DTAB", C.GROUP: "GROUP", C.MEMBERS: "MEMBERS", C.SEL: "SEL", C.MAGCOL: "MAGCOL", C.MAGX: "MAGX",
         C.LINKS: "LINKS", C.PAYLOAD: "PAYLOAD", C.SEEDS: "SEEDS", **{v: k for k, v in xf.T.items()}}


def walk(buf, pos, end, depth, acc, units):
    """Attribute every byte to the innermost record type; PAYLOAD/DATA bodies count as payload."""
    while pos < end:
        t, v, bs, be, start = xf.read_header(buf, pos, end)
        name = NAMES.get(t, f"t{t}")
        if t in (C.GROUP, C.MEMBERS):
            _, p = xf.dec_uv(buf, bs, be)
            acc[name] += p - start
            if t == C.GROUP and depth == 0:
                units.append(be - start)
            walk(buf, p, be, depth + 1, acc, units)
        elif t in (C.PAYLOAD, xf.T["DATA"]):
            acc[name + " hdr"] += bs - start
            acc["(payload)"] += be - bs
        elif t == xf.T["VALUE"] and depth == 0:
            acc["VALUE hdr"] += bs - start
            units.append(be - start)
            walk(buf, bs, be, depth + 1, acc, units)
        else:
            acc[name] += be - start
        pos = be


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    a = ap.parse_args()
    print(f"policy: {C.NAME}")
    for wname, gen in W.ALL.items():
        if a.only and wname not in a.only.split(","):
            continue
        vals = gen()
        b = C.encode(vals)
        ok, why = S.same(vals, C.decode(b))
        acc, units = collections.Counter(), []
        walk(memoryview(b), 0, len(b), 0, acc, units)
        n, pay = len(vals), S.payload_bytes(vals)
        assert acc.pop("(payload)") == pay
        meta = len(b) - pay
        parts = ", ".join(f"{k} {v / n:.3g}" for k, v in sorted(acc.items(), key=lambda kv: -kv[1]) if v)
        raw = b"".join(bytes(v["data"]) for v in vals)
        z = len(zlib.compress(b, 9)) - len(zlib.compress(raw, 9))
        x = len(lzma.compress(b, preset=9)) - len(lzma.compress(raw, preset=9))
        print(f"{wname}: {'ok' if ok else 'LOSSY ' + why} meta/value {meta / n:.3f}  [{parts}]")
        print(f"      random-access unit: largest top-level record {max(units)} B for {n} values in {len(units)} records;"
              f" on top: zlib9 meta/value {z / n:.3f}, lzma meta/value {x / n:.3f}")


if __name__ == "__main__":
    main()
