"""Ablations for columnar-batches (DESIGN.md sec 9). Every row is checked lossless.

    python3 evidence/scripts/formal_xf_economy/candidates/columnar-batches/ablation.py
"""
import lzma
import os
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
import codec as C  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402
from xf import T, dec_uv, read_header  # noqa: E402

NAMES = {**{v: k for k, v in T.items()}, **C.NEW_NAMES}


def meta(vals, b):
    ok, why = S.same(vals, C.decode(b))
    assert ok, why
    return (len(b) - S.payload_bytes(vals)) / len(vals)


def breakdown(b):
    """Bytes per component: HELLO, BATCH headers + n, templates, each column, PAYLOAD header, inline VALUEs."""
    out, pos = {}, 0
    batches = []
    while pos < len(b):
        t, v, bs, be, start = read_header(b, pos, len(b))
        pos = be
        if t != C.BATCH:
            k = NAMES.get(t, t)
            out[k] = out.get(k, 0) + be - start
            continue
        batches.append(be - start)
        n, p = dec_uv(b, bs, be)
        out["BATCH hdr+n"] = out.get("BATCH hdr+n", 0) + p - start
        while p < be:
            ct, cv, cbs, cbe, cst = read_header(b, p, be)
            k = {T["REPR"]: "templates", T["BOUND"]: "templates", T["PROV"]: "templates"}.get(ct, NAMES.get(ct, ct))
            size = (cbs - cst) if ct == C.PAYLOAD else (cbe - cst)
            out[k] = out.get(k, 0) + size
            p = cbe
    return out, batches


def main():
    wl = {k: f() for k, f in W.ALL.items()}

    print("## Batch size (max_values) sweep: metadata bytes per value")
    sizes = [16, 64, 256, 1024, 4096, 1 << 20]
    print("| workload | " + " | ".join("unbounded" if s == 1 << 20 else str(s) for s in sizes) + " |")
    print("|---|" + "---|" * len(sizes))
    for w in ("W1", "W2", "W3", "W4", "W5", "W7"):
        row = [meta(wl[w], C.encode(wl[w], {"max_values": s, "max_payload": 1 << 40 if s == 1 << 20 else 1 << 20})) for s in sizes]
        print(f"| {w} | " + " | ".join(f"{x:.2f}" for x in row) + " |")

    print("\n## Lineage: back-references across batches (default) vs self-contained batches")
    print("| workload | max_values | cross-batch | self-contained |")
    print("|---|---|---|---|")
    for w in ("W2", "W7"):
        for s in (64, 1024, 4096):
            a = meta(wl[w], C.encode(wl[w], {"max_values": s}))
            c = meta(wl[w], C.encode(wl[w], {"max_values": s, "cross_batch": False}))
            print(f"| {w} | {s} | {a:.2f} | {c:.2f} |")

    print("\n## W6 with the producer's declared noise model as the magnitude rule (hint a=0.02, b=1e-4)")
    for hint in (None, (0.02, 1e-4)):
        b = C.encode(wl["W6"], {"hint": hint})
        print(f"- hint={hint}: meta/value = {meta(wl['W6'], b):.2f} B")

    print("\n## Metadata breakdown (bytes, whole stream, default policy)")
    keys = ["HELLO", "BATCH hdr+n", "templates", "SEL", "MAGS", "LINKS", "SEEDS", "PAYLOAD", "VALUE"]
    print("| workload | batches | largest BATCH (B) | " + " | ".join(keys) + " |")
    print("|---|---|---|" + "---|" * len(keys))
    for w, vals in wl.items():
        b = C.encode(vals)
        meta(vals, b)
        bd, bat = breakdown(b)
        print(f"| {w} | {len(bat)} | {max(bat) if bat else 0} | " + " | ".join(str(bd.get(k, 0)) for k in keys) + " |")

    print("\n## Generic compression applied to this candidate's stream (reported separately; the design does not rely on it)")
    print("| workload | columnar | +zlib9 | +lzma9 |")
    print("|---|---|---|---|")
    for w, vals in wl.items():
        b = C.encode(vals)
        raw = b"".join(bytes(v["data"]) for v in vals)
        z = (len(zlib.compress(b, 9)) - len(zlib.compress(raw, 9))) / len(vals)
        x = (len(lzma.compress(b, preset=9)) - len(lzma.compress(raw, preset=9))) / len(vals)
        print(f"| {w} | {meta(vals, b):.2f} | {z:.2f} | {x:.2f} |")


if __name__ == "__main__":
    main()
