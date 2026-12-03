"""Informal cost probe for STANDIN-recompute: observed wall time and
tracemalloc peak of check() on both paths (exact; interval, forced with
exact_max_terms = 0) against the descriptor's cost-model upper bounds.
Run from implementation/eca:

    OPENBLAS_NUM_THREADS=1 python3 standins/standin-recompute/cost_probe.py

A ratio below 1 is a cost-model violation. Not a calibration; nothing is
written to the measurement log. PROTOTYPE LIMIT: Python times on one host."""
from __future__ import annotations

import os
import sys
import time
import tracemalloc

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))        # implementation/eca, for `eca`

import numpy as np  # noqa: E402

from eca.contracts import descriptors as D  # noqa: E402
from eca.core.value import f64_value  # noqa: E402
from eca.engines import loader  # noqa: E402
from eca.engines.api import Call  # noqa: E402
from eca.verifiers.api import CheckRequest  # noqa: E402

D64 = os.path.join(os.path.dirname(os.path.dirname(HERE)), "eca", "emulators", "digital64", "digital64.plugin.json")


def probe(ver, op, cand, inputs, sizes):
    req = CheckRequest(op, cand, inputs, "exact-recompute")
    tracemalloc.start()
    ver.check(req)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    t = time.perf_counter_ns()
    r = ver.check(req)
    dt = time.perf_counter_ns() - t
    b = D.cost_bound(ver.check_entry(op)["cost_model"], sizes)
    return r.detail.get("path"), r.verdict, dt, peak, b["time_ns"] / dt, b["memory_bytes"] / max(peak, 1)


def main():
    eng = loader.load_manifest(D64).instance
    V = loader.load_manifest(os.path.join(HERE, "standin-recompute.plugin.json")).instance
    Vi = type(V)(V.descriptor, {"exact_max_terms": 0})
    rng = np.random.default_rng(2)
    rows = []
    for n in (1000, 100000):
        a, b = f64_value(rng.standard_normal(n)), f64_value(rng.standard_normal(n))
        for op in ("arith.add", "arith.mul"):
            y = eng.execute(Call(op, [a, b])).outputs[0]
            rows += [(op, {"n": n}, probe(v, op, y, [a, b], {"n": n})) for v in (V, Vi)]
        y = eng.execute(Call("convert", [a], {"to": "bf16"})).outputs[0]
        rows += [("convert", {"n": n}, probe(v, "convert", y, [a], {"n": n})) for v in (V, Vi)]
    for m, n in ((16, 16), (256, 256), (64, 4096), (1, 400000)):
        A, x = f64_value(rng.standard_normal((m, n))), f64_value(rng.standard_normal(n))
        y = eng.execute(Call("linalg.matvec", [A, x])).outputs[0]
        rows += [("linalg.matvec", {"m": m, "n": n}, probe(v, "linalg.matvec", y, [A, x], {"m": m, "n": n}))
                 for v in (V, Vi)]
    # widest exponent spread (big-integer terms of several thousand bits)
    A = f64_value(np.ldexp(rng.standard_normal((64, 4096)), rng.integers(-1070, 0, (64, 4096))))
    x = f64_value(np.ldexp(rng.standard_normal(4096), rng.integers(-1070, 1000, 4096)))
    y = eng.execute(Call("linalg.matvec", [A, x])).outputs[0]
    rows.append(("matvec (wide exps)", {"m": 64, "n": 4096}, probe(V, "linalg.matvec", y, [A, x], {"m": 64, "n": 4096})))
    for m, k, n in ((8, 8, 8), (64, 64, 64), (16, 2048, 16), (1, 100000, 1)):
        A, B = f64_value(rng.standard_normal((m, k))), f64_value(rng.standard_normal((k, n)))
        y = eng.execute(Call("linalg.matmul", [A, B])).outputs[0]
        rows += [("linalg.matmul", {"m": m, "k": k, "n": n}, probe(v, "linalg.matmul", y, [A, B], {"m": m, "k": k, "n": n}))
                 for v in (V, Vi)]
    print(f"{'op':20s} {'sizes':28s} {'path':9s} {'verdict':7s} {'time ms':>9s} {'peak MB':>8s} {'model/obs t':>11s} {'model/obs mem':>13s}")
    for op, sizes, (path, verdict, dt, pk, rt, rm) in rows:
        print(f"{op:20s} {str(sizes):28s} {path:9s} {verdict:7s} {dt / 1e6:9.2f} {pk / 1e6:8.2f} {rt:11.1f} {rm:13.1f}")


if __name__ == "__main__":
    main()
