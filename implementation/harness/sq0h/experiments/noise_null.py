"""How often does the host-noise detector trip when nothing is wrong? (null calibration)

`sq0h.stats.NoiseMonitor` flags a measurement block as noisy when the
calibration kernel's median time drifts by more than 10% between before and
after. On 2026-11-30 two memory-heavy cost points (n = 1024 and 4096) were
flagged by the drift check alone (`M-exp-framework-0037`, `0053`). The
suspicion: the kernel's time depends on cache state that the block itself
changed, not on the host.

Each repetition runs one monitor cycle around a block, on a host with nothing
else scheduled:
- `idle`: nothing between the two calibration runs (the pure null);
- `memory`: touch a 256 MiB array (evicts the caches, like a large solve);
- `cpu`: a single-threaded 512 x 512 matmul loop of about the same duration.

Outputs: the trip rate of the drift check (a proportion with a Clopper-Pearson
interval: its false-positive rate under that block) and the absolute drift
(median with an order-statistic interval). The 95th percentile of |drift| is in
the summary, for setting an evidence-based threshold.

Prototype limit: one VM, one time of day; the null distribution of a shared
cloud host can change. The run itself must be alone on the host: the record's
noise block says whether it was.
"""
from __future__ import annotations

import time

import numpy as np

from sq0h import stats

BLOCKS = ("idle", "memory", "cpu")


def setup(point, seed_seq):
    st = {"block": point["block"], "drifts": []}
    if point["block"] == "memory":
        st["buf"] = np.ones(256 * 1024 * 1024 // 8)
    if point["block"] == "cpu":
        rng = np.random.default_rng(seed_seq)
        st["M"] = rng.standard_normal((512, 512))
    return st


def _block(st):
    if st["block"] == "memory":
        st["buf"] += 1.0
    elif st["block"] == "cpu":
        t0 = time.perf_counter()
        M = st["M"]
        while time.perf_counter() - t0 < 0.15:
            M = (M @ st["M"]) * 1e-3


def measure(state, rep, rng):
    mon = stats.NoiseMonitor().start(calibrate=True)
    _block(state)
    out = mon.stop(None)
    d = abs(out["checks"]["calibration_drift"])
    state["drifts"].append(d)
    return {"drift_abs": d, "drift_trip": 1.0 if out["checks"]["drift_trip"] else 0.0}


def summarize_point(state):
    d = np.asarray(state["drifts"])
    q = stats.quantile_ci(d, 0.95, 0.95) if d.size >= 20 else None
    return {"abs_drift_q95_point": float(np.quantile(d, 0.95)) if d.size else None,
            "abs_drift_q95_ci": None if q is None else [q.lo, q.hi],
            "current_threshold": stats.NoiseMonitor().drift_threshold}


def describe(point, name, spec):
    b = point["block"]
    pl = "one VM; the null distribution of a shared cloud host may change with time and neighbours"
    if name == "drift_trip":
        return {"estimand": "proportion", "sides": "two",
                "subject": f"false-positive rate of the noise detector's calibration-drift check (threshold 10%) "
                           f"around a '{b}' block, on a host with nothing else scheduled",
                "metric": f"drift-check trip rate, {b} block", "unit": "fraction", "prototype_limit": pl}
    if name == "drift_abs":
        return {"subject": f"absolute calibration-kernel drift (after vs before, median of 15 kernel runs each) "
                           f"around a '{b}' block, on a host with nothing else scheduled",
                "metric": f"|calibration drift|, {b} block", "unit": "fraction", "prototype_limit": pl}
    return None
