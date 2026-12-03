"""What each mechanism of the shared-descriptors candidate buys, and what generic compression adds on top.

    python3 ablation.py [--only W1,W2]

Columns: metadata bytes per value (total - payload), as in bench.py; every variant is checked lossless.
  inline / defs     eca.xf draft.2 baselines
  tmpl              descriptors and templates; magnitudes only by const/broadcast/explicit rules
  +param            + scaled rules (magnitudes computed from the value)
  +refs             + lineage by back-reference
  full              + SEAL (the benchmarked candidate)
  full+zlib/lzma    the full stream under a generic compressor, against the compressor on the payload alone
  ctx               bytes of HELLO + DEFS: the context needed to expand any one value in isolation
"""
import argparse
import lzma
import os
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import codec as C  # noqa: E402
import baselines  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402

VARIANTS = [("tmpl", dict(parametric=False, backrefs=False, seal=False)),
            ("+param", dict(parametric=True, backrefs=False, seal=False)),
            ("+refs", dict(parametric=True, backrefs=True, seal=False)),
            ("full", dict(parametric=True, backrefs=True, seal=True))]


def ctx_bytes(b):
    buf, pos, n = memoryview(b), 0, 0
    while pos < len(b):
        t, _, _, be, st = C.xf.read_header(buf, pos, len(b))
        if t in (C.T["HELLO"], C.T["DEFS"]):
            n += be - st
        pos = be
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    a = ap.parse_args()
    cols = ["inline", "defs"] + [v for v, _ in VARIANTS] + ["full+zlib", "full+lzma", "ctx B"]
    print("| Workload | " + " | ".join(cols) + " |")
    print("|---" * (len(cols) + 1) + "|")
    for wn, gen in W.ALL.items():
        if a.only and wn not in a.only.split(","):
            continue
        vals = gen()
        n, pay = len(vals), S.payload_bytes(vals)
        raw = b"".join(bytes(v["data"]) for v in vals)
        row = [(len(baselines.Inline.encode(vals)) - pay) / n, (len(baselines.Defs.encode(vals)) - pay) / n]
        full = None
        for name, kw in VARIANTS:
            b = C.encode(vals, **kw)
            ok, why = S.same(vals, C.decode(b))
            assert ok, (wn, name, why)
            row.append((len(b) - pay) / n)
            full = b
        row.append((len(zlib.compress(full, 9)) - len(zlib.compress(raw, 9))) / n)
        row.append((len(lzma.compress(full, preset=9)) - len(lzma.compress(raw, preset=9))) / n)
        print(f"| {wn} | " + " | ".join(f"{x:.2f}" for x in row) + f" | {ctx_bytes(full)} |", flush=True)


if __name__ == "__main__":
    main()
