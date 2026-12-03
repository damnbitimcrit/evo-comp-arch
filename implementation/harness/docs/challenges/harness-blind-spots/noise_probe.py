"""Blind spot B6: the host-noise monitor's false-trip rate, and what it cannot see.

Two parts, both with sq0h.stats.NoiseMonitor exactly as the runner uses it
(start(calibrate=True) before a block, stop(samples) after):

1. null: `--null` monitor cycles around an empty block; the trip rate of each
   check (Clopper-Pearson 95%).
2. power: a measured block of `--reps` timed solves (n = 256, one thread),
   pinned to CPU 0, under three conditions, `--blocks` blocks each, interleaved:
   - none: nothing added;
   - same-core: a busy-loop process pinned to CPU 0 for the whole block,
     started 1 s before the monitor starts and stopped after it stops;
   - late-start: the same process started halfway through the block.
   Reports the median solve time against `none` and the monitor's verdict.

The co-runner is constant across the monitor's before- and after-calibration
in `same-core`, so the drift check compares two equally slowed kernels.

    cd implementation/harness && PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python3 \
        docs/challenges/harness-blind-spots/noise_probe.py [--null 200] [--blocks 6] [--reps 40]

Unlogged. Other sessions share this host, so the null part is the null of a
shared host, not of an idle one; the record of what else ran is the load
average printed with the result.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import time

import numpy as np

from sq0h import stats


def _spin(stop_at):
    os.sched_setaffinity(0, {0})
    x = 0
    while time.time() < stop_at:
        x += 1


def timed_block(A, b, reps, late_start=None):
    out = []
    for r in range(reps):
        if late_start is not None and r == reps // 2:
            late_start()
        t0 = time.perf_counter_ns()
        np.linalg.solve(A, b)
        out.append(time.perf_counter_ns() - t0)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--null", type=int, default=200)
    ap.add_argument("--blocks", type=int, default=6)
    ap.add_argument("--reps", type=int, default=40)
    a = ap.parse_args()
    os.sched_setaffinity(0, {0})
    res = {"loadavg_at_start": os.getloadavg()}
    trips = {"drift_trip": 0, "steal_trip": 0, "load_trip": 0, "any": 0}
    drifts = []
    for _ in range(a.null):
        m = stats.NoiseMonitor().start(calibrate=True)
        o = m.stop(None)
        for k in ("drift_trip", "steal_trip", "load_trip"):
            trips[k] += bool(o["checks"].get(k))
        trips["any"] += o["verdict"] == "noisy"
        drifts.append(abs(o["checks"]["calibration_drift"]))
    res["null"] = {"cycles": a.null,
                   **{k: {"trips": v, "ci95": [stats.proportion_ci(v, a.null).lo, stats.proportion_ci(v, a.null).hi]}
                      for k, v in trips.items()},
                   "abs_drift_q50_q95": [float(np.quantile(drifts, 0.5)), float(np.quantile(drifts, 0.95))]}
    rng = np.random.default_rng(1)
    A = rng.standard_normal((256, 256))
    b = rng.standard_normal(256)
    cond = {"none": [], "same-core": [], "late-start": []}
    for blk in range(a.blocks):
        for c in cond:
            procs = []
            est_dur = 3.0
            if c == "same-core":
                p = mp.Process(target=_spin, args=(time.time() + 1.0 + est_dur + 2.0,))
                p.start()
                procs.append(p)
                time.sleep(1.0)
            m = stats.NoiseMonitor().start(calibrate=True)

            def late():
                p = mp.Process(target=_spin, args=(time.time() + est_dur,))
                p.start()
                procs.append(p)
            s = timed_block(A, b, a.reps, late if c == "late-start" else None)
            o = m.stop(s)
            for p in procs:
                p.terminate()
                p.join()
            cond[c].append({"median_ns": float(np.median(s)), "verdict": o["verdict"],
                            "tripped": [k for k, v in o["checks"].items() if k.endswith("_trip") and v],
                            "drift": o["checks"].get("calibration_drift"),
                            "trend_rho": o["checks"].get("trend_spearman_rho")})
    base = float(np.median([x["median_ns"] for x in cond["none"]]))
    res["power"] = {c: {"blocks": len(v), "median_time_vs_none": float(np.median([x["median_ns"] for x in v])) / base,
                        "noisy_blocks": sum(x["verdict"] == "noisy" for x in v),
                        "tripped": [x["tripped"] for x in v], "drift": [x["drift"] for x in v],
                        "trend_rho": [x["trend_rho"] for x in v]}
                    for c, v in cond.items()}
    res["loadavg_at_end"] = os.getloadavg()
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
