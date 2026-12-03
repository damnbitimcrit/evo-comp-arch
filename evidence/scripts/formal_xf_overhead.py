"""Measure the eca.xf waist's own cost: bytes per value and encode/decode time.

    python3 evidence/scripts/formal_xf_overhead.py [--reps-small N] [--reps-large N] [--json OUT]

Cases follow the Formal architecture report (2026-11-30-formal-1): scalar,
1,000-element vector and 1,000 x 1,000 matrix; tensor, block and element
bounds; inline metadata vs DEFS references; with and without DIGEST.

Bytes are a property of the format (any conforming encoder produces the same
bytes). Times are for the *reference* codec, architecture/contracts/
exchange-format/ref/xf.py, which is pure Python written for clarity: they are a
prototype limit, not the format's cost. Compiled independent implementations
report their own times (evidence/scripts/formal-xf-independent/).
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import struct
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "architecture", "contracts", "exchange-format", "ref"))
import xf  # noqa: E402

V1 = {"major": 1, "label": "draft.1"}
HELLO = {"t": "HELLO", "role": "file", "nonce": "00" * 16, "offers": [{"contract": "eca.xf", "min": 1, "versions": [V1]}]}
PROV = {"t": "PROV", "origin": "engine-output", "producer": "11" * 16, "op": "arith.add"}


def data_hex(n: int) -> str:
    # i/7.0 as binary64; built with struct for speed
    return struct.pack(f"<{n}d", *[i / 7.0 for i in range(n)]).hex()


def bound(gran, n_granules, mtype="f64", block=None):
    b = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": gran,
         "mtype": mtype, "eps": [2.0**-40] * n_granules}
    if block:
        b["block"] = block
    return b


def cases():
    one = data_hex(1)
    k = data_hex(1000)
    m = data_hex(1000 * 1000)
    yield "S1 scalar, inline REPR+PROV, tensor bound f64", [], {"t": "VALUE", "repr": {"t": "REPR", "etype": "f64", "dims": []}, "bound": bound("tensor", 1), "prov": PROV, "data": one}, 8
    defs = {"t": "DEFS", "defs": [{"t": "REPR", "etype": "f64", "dims": []}, PROV]}
    yield "S2 scalar, DEFS refs, tensor bound e8", [defs], {"t": "VALUE", "repr_ref": {"index": 0}, "bound": bound("tensor", 1, "e8"), "prov_ref": {"index": 0}, "data": one}, 8
    yield "S3 scalar, inline, tensor bound f64, DIGEST", [], {"t": "VALUE", "repr": {"t": "REPR", "etype": "f64", "dims": []}, "bound": bound("tensor", 1), "prov": PROV, "data": one, "digest": {"alg": "sha256", "hex": "auto"}}, 8
    yield "S4 scalar, DEFS refs, exact bound", [defs], {"t": "VALUE", "repr_ref": {"index": 0}, "bound": {"kind": "exact", "sense": "forward", "derivation": "certified"}, "prov_ref": {"index": 0}, "data": one}, 8
    r1k = {"t": "REPR", "etype": "f64", "dims": [1000]}
    yield "V1 f64[1000], tensor bound f64", [], {"t": "VALUE", "repr": r1k, "bound": bound("tensor", 1), "prov": PROV, "data": k}, 8000
    yield "V2 f64[1000], element bound f64", [], {"t": "VALUE", "repr": r1k, "bound": bound("element", 1000), "prov": PROV, "data": k}, 8000
    yield "V3 f64[1000], element bound e8", [], {"t": "VALUE", "repr": r1k, "bound": bound("element", 1000, "e8"), "prov": PROV, "data": k}, 8000
    yield "V4 f64[1000], block[64] bound f64", [], {"t": "VALUE", "repr": r1k, "bound": bound("block", 16, block=[64]), "prov": PROV, "data": k}, 8000
    r1m = {"t": "REPR", "etype": "f64", "dims": [1000, 1000]}
    yield "M1 f64[1000,1000], tensor bound f64", [], {"t": "VALUE", "repr": r1m, "bound": bound("tensor", 1), "prov": PROV, "data": m}, 8_000_000
    yield "M2 f64[1000,1000], block[32,32] bound f64", [], {"t": "VALUE", "repr": r1m, "bound": bound("block", 32 * 32, block=[32, 32]), "prov": PROV, "data": m}, 8_000_000
    yield "M3 f64[1000,1000], element bound f64", [], {"t": "VALUE", "repr": r1m, "bound": bound("element", 1000 * 1000), "prov": PROV, "data": m}, 8_000_000
    yield "M4 f64[1000,1000], element bound e8", [], {"t": "VALUE", "repr": r1m, "bound": bound("element", 1000 * 1000, "e8"), "prov": PROV, "data": m}, 8_000_000
    yield "M5 f64[1000,1000], tensor bound f64, DIGEST", [], {"t": "VALUE", "repr": r1m, "bound": bound("tensor", 1), "prov": PROV, "data": m, "digest": {"alg": "sha256", "hex": "auto"}}, 8_000_000


def timeit(fn, reps):
    ts = []
    for _ in range(reps):
        t0 = time.perf_counter_ns()
        fn()
        ts.append(time.perf_counter_ns() - t0)
    ts.sort()
    q = statistics.quantiles(ts, n=4) if len(ts) >= 4 else [ts[0], ts[len(ts) // 2], ts[-1]]
    return {"median_ns": statistics.median(ts), "p25_ns": q[0], "p75_ns": q[2], "reps": reps}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps-small", type=int, default=300)
    ap.add_argument("--reps-large", type=int, default=5)
    ap.add_argument("--json")
    a = ap.parse_args()
    head = xf.encode_stream([HELLO])
    rows = []
    for name, pre, val, payload in cases():
        pre_b = xf.encode_stream([HELLO] + pre)
        reprs = [d for p in pre for d in p.get("defs", []) if d.get("t") == "REPR"]
        msg = xf.enc_message(val, list(reprs))
        stream = pre_b + msg
        xf.decode_stream(stream)  # validates; raises on any error
        large = payload >= 1_000_000
        reps = a.reps_large if large else a.reps_small
        enc = timeit(lambda: xf.enc_message(val, list(reprs)), reps)
        dec = timeit(lambda: xf.decode_stream(stream), reps)
        rows.append({"case": name, "payload_bytes": payload, "value_bytes": len(msg),
                     "overhead_bytes": len(msg) - payload, "overhead_ratio": (len(msg) - payload) / payload,
                     "encode": enc, "decode_incl_hello_and_defs": dec})
        print(f"{name:48s} bytes={len(msg):>9d} overhead={len(msg) - payload:>8d} ({(len(msg) - payload) / payload:8.4%})"
              f"  enc={enc['median_ns'] / 1e3:10.1f}us  dec={dec['median_ns'] / 1e3:10.1f}us", flush=True)
    raw = bytes(8_000_000)
    base = timeit(lambda: bytearray(raw), 50)
    print(f"{'R0 baseline: copy of 8,000,000 bytes':48s} {base['median_ns'] / 1e3:10.1f}us")
    try:
        commit = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    except Exception:
        commit = "unknown"
    cpu = next((l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), platform.processor())
    env = {"cpu": cpu, "nproc": os.cpu_count(), "python": platform.python_version(), "repo_commit": commit,
           "codec": "architecture/contracts/exchange-format/ref/xf.py (eca.xf 1.0.0-draft.1)"}
    out = {"rows": rows, "baseline_copy_8MB": base, "environment": env, "hello_bytes": len(head)}
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
