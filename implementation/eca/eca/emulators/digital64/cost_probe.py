"""Informal cost probe for the digital64 engine: observed wall time and
tracemalloc peak of Engine.execute against the descriptor's cost-model
upper bounds (BA64 evaluation, eca.engine 6). Run from implementation/eca:

    OPENBLAS_NUM_THREADS=1 python3 -m eca.emulators.digital64.cost_probe

Prints one line per case: model/observed ratios (time from a run without
tracemalloc, memory from a run with it). A ratio below 1 is a cost-model
violation. This is NOT a calibration and writes nothing to the measurement
log; README.md "Cost models" quotes one run of it as an informal observation.
PROTOTYPE LIMIT: Python + NumPy times on one host."""
from __future__ import annotations

import os
import time
import tracemalloc

import numpy as np

from eca.contracts import descriptors as D
from eca.core.value import f64_value
from eca.engines import loader
from eca.engines.api import Call

MANIFEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "digital64.plugin.json")


def probe(eng, op, inputs, params, sizes, fresh_cache=False):
    if fresh_cache:
        eng._lu_cache.clear()
    tracemalloc.start()
    eng.execute(Call(op, inputs, params))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    if fresh_cache:
        eng._lu_cache.clear()
    t = time.perf_counter_ns()
    eng.execute(Call(op, inputs, params))
    dt = time.perf_counter_ns() - t
    b = D.cost_bound(eng.op_entry(op)["cost_model"], sizes)
    return dt, peak, b["time_ns"] / dt, b["memory_bytes"] / max(peak, 1)


def main():
    eng = loader.load_manifest(MANIFEST).instance
    rng = np.random.default_rng(1)
    rows = []
    for n in (16, 4096, 1 << 20):
        a, b = f64_value(rng.standard_normal(n)), f64_value(rng.standard_normal(n))
        rows += [(op, {"n": n}, probe(eng, op, [a, b], {}, {"n": n})) for op in ("arith.add", "arith.mul")]
        rows.append(("convert->bf16", {"n": n}, probe(eng, "convert", [a], {"to": "bf16"}, {"n": n})))
    for m, n in ((16, 16), (1024, 1024), (64, 4096), (2048, 2048)):
        A, x = f64_value(rng.standard_normal((m, n))), f64_value(rng.standard_normal(n))
        rows.append(("linalg.matvec", {"m": m, "n": n}, probe(eng, "linalg.matvec", [A, x], {}, {"m": m, "n": n})))
    for m, k, n in ((16, 16, 16), (256, 256, 256), (512, 512, 512), (8, 4096, 8)):
        A, B = f64_value(rng.standard_normal((m, k))), f64_value(rng.standard_normal((k, n)))
        rows.append(("linalg.matmul", {"m": m, "k": k, "n": n},
                     probe(eng, "linalg.matmul", [A, B], {}, {"m": m, "k": k, "n": n})))
    for n in (16, 256, 1024):
        A = f64_value(rng.standard_normal((n, n)) + n * np.eye(n))
        b = f64_value(rng.standard_normal(n))
        rows.append(("linalg.solve(miss)", {"n": n},
                     probe(eng, "linalg.solve", [A, b], {"export_factors": True}, {"n": n}, fresh_cache=True)))
    print(f"{'op':20s} {'sizes':28s} {'time ms':>10s} {'peak MB':>9s} {'model/obs t':>12s} {'model/obs mem':>14s}")
    for op, sizes, (dt, pk, rt, rm) in rows:
        print(f"{op:20s} {str(sizes):28s} {dt / 1e6:10.2f} {pk / 1e6:9.2f} {rt:12.1f} {rm:14.1f}")


if __name__ == "__main__":
    main()
