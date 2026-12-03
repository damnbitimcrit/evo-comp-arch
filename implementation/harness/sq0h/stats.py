"""Interval estimates and host-noise checks for the runner and the Gate 1 harness.

Every interval names its method and its assumptions, so the log can say what
coverage rests on (owner's reporting rule: intervals and justified sample
sizes, not bare percentages). Sample sizes here are fixed in advance; nothing
in this module stops early. Sequential (anytime-valid) methods come from
formal's adaptive-validity study (D34) and are not implemented yet.
"""
from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass, field

import numpy as np


# ----------------------------------------------------------------------------
# Summaries
# ----------------------------------------------------------------------------

def summarize(x) -> dict:
    a = np.asarray(x, dtype=np.float64)
    n = int(a.size)
    if n == 0:
        return {"n": 0}
    q1, med, q3 = np.quantile(a, [0.25, 0.5, 0.75], method="linear")
    mean = float(a.mean())
    sd = float(a.std(ddof=1)) if n > 1 else 0.0
    return {"n": n, "mean": mean, "median": float(med), "sd": sd, "min": float(a.min()), "max": float(a.max()),
            "q1": float(q1), "q3": float(q3), "cv": (sd / abs(mean)) if mean else float("inf")}


# ----------------------------------------------------------------------------
# Confidence intervals
# ----------------------------------------------------------------------------

@dataclass
class CI:
    estimand: str
    lo: float
    hi: float
    level: float            # nominal level requested
    achieved: float         # exact coverage the method guarantees (>= level when exact), or nominal
    method: str
    n: int
    sides: str = "two"
    assumptions: str = ""
    derivation: str = "measured"

    def uncertainty(self, stopping: str = "n fixed in advance by the experiment spec") -> dict:
        u = {"kind": "ci", "estimand": self.estimand, "lo": self.lo, "hi": self.hi, "level": self.level,
             "sides": self.sides, "method": self.method, "n": self.n, "stopping": stopping,
             "assumptions": self.assumptions + (f"; exact coverage {self.achieved:.4f}" if self.achieved != self.level else ""),
             "derivation": self.derivation}
        return u


def _binom_cdf(k: int, n: int, p: float = 0.5) -> float:
    from scipy.stats import binom
    return float(binom.cdf(k, n, p))


def median_ci(x, level: float = 0.95) -> CI | None:
    """Distribution-free CI for the median from order statistics.

    [x_(k), x_(n-k+1)] covers the population median with probability
    >= 1 - 2 P(Bin(n, 1/2) <= k-1) for i.i.d. continuous samples. k is the
    largest index meeting the level. Returns None if n is too small (n < 6
    at 95%). Assumption: runs are i.i.d. (the noise checks test the most
    common violation, drift).
    """
    a = np.sort(np.asarray(x, dtype=np.float64))
    n = a.size
    alpha = 1.0 - level
    best = None
    for k in range(1, n // 2 + 1):
        cov = 1.0 - 2.0 * _binom_cdf(k - 1, n)
        if cov >= level:
            best = (k, cov)
        else:
            break
    if best is None:
        return None
    k, cov = best
    return CI("median", float(a[k - 1]), float(a[n - k]), level, cov,
              "order-statistic (binomial) interval for the median", n,
              assumptions="i.i.d. runs, continuous distribution", derivation="measured")


def quantile_ci(x, q: float, level: float = 0.95) -> CI | None:
    """Distribution-free two-sided CI for the q-quantile (order statistics)."""
    from scipy.stats import binom
    a = np.sort(np.asarray(x, dtype=np.float64))
    n = a.size
    best = None
    # search symmetric-in-probability pairs (l, u), 1-based, l < u
    for l in range(1, n + 1):
        for u in range(n, l, -1):
            cov = float(binom.cdf(u - 1, n, q) - binom.cdf(l - 1, n, q))
            if cov >= level:
                if best is None or (u - l) < (best[1] - best[0]):
                    best = (l, u, cov)
                break
    if best is None:
        return None
    l, u, cov = best
    return CI("quantile", float(a[l - 1]), float(a[u - 1]), level, cov,
              f"order-statistic interval for the {q} quantile", n,
              assumptions="i.i.d. runs, continuous distribution")


def mean_t_ci(x, level: float = 0.95) -> CI | None:
    from scipy.stats import t
    a = np.asarray(x, dtype=np.float64)
    n = a.size
    if n < 2:
        return None
    m = float(a.mean())
    se = float(a.std(ddof=1)) / math.sqrt(n)
    h = float(t.ppf(0.5 + level / 2, n - 1)) * se
    return CI("mean", m - h, m + h, level, level, "Student t interval for the mean", n,
              assumptions="i.i.d. runs, approximately normal mean (not checked)", derivation="modelled")


def proportion_ci(k: int, n: int, level: float = 0.95, sides: str = "two") -> CI:
    """Clopper-Pearson (exact) interval for a binomial proportion.

    Coverage >= level for every true p, for n Bernoulli trials fixed in advance.
    `sides='upper'` gives [0, U] (an upper confidence bound on a failure rate);
    `sides='lower'` gives [L, 1].
    """
    from scipy.stats import beta
    if not 0 <= k <= n or n < 1:
        raise ValueError("need 0 <= k <= n, n >= 1")
    if sides == "two":
        a = (1.0 - level) / 2
        lo = 0.0 if k == 0 else float(beta.ppf(a, k, n - k + 1))
        hi = 1.0 if k == n else float(beta.ppf(1 - a, k + 1, n - k))
    elif sides == "upper":
        a = 1.0 - level
        lo = 0.0
        hi = 1.0 if k == n else float(beta.ppf(1 - a, k + 1, n - k))
    elif sides == "lower":
        a = 1.0 - level
        lo = 0.0 if k == 0 else float(beta.ppf(a, k, n - k + 1))
        hi = 1.0
    else:
        raise ValueError(sides)
    return CI("proportion", lo, hi, level, level, "Clopper-Pearson exact binomial interval", n, sides=sides,
              assumptions="n fixed in advance; independent trials with a common success probability",
              derivation="measured")


def zero_failure_sample_size(p_max: float, level: float = 0.95) -> int:
    """Smallest n with a one-sided Clopper-Pearson upper bound <= p_max when all n
    trials succeed: 1 - (1 - level)^(1/n) <= p_max  <=>  n >= ln(1-level)/ln(1-p_max)."""
    if not 0 < p_max < 1:
        raise ValueError("p_max in (0, 1)")
    return int(math.ceil(math.log(1.0 - level) / math.log(1.0 - p_max)))


# ----------------------------------------------------------------------------
# Host noise
# ----------------------------------------------------------------------------

def _proc_stat_cpu() -> list[int] | None:
    try:
        with open("/proc/stat") as f:
            parts = f.readline().split()
        return [int(v) for v in parts[1:]]
    except (OSError, ValueError):
        return None


def calibration_kernel_ns(reps: int = 15, size: int = 200_000) -> list[int]:
    """A fixed single-threaded workload whose time should not change unless the
    host does: a canonical-order dot product of `size` elements, in numpy."""
    rng = np.random.default_rng(12345)
    a = rng.standard_normal(size)
    b = rng.standard_normal(size)
    out = []
    for _ in range(reps):
        t0 = time.perf_counter_ns()
        s = 0.0
        for chunk in range(0, size, 4096):
            s += float(np.dot(a[chunk:chunk + 4096], b[chunk:chunk + 4096]))
        out.append(time.perf_counter_ns() - t0)
    return out


@dataclass
class NoiseMonitor:
    """Start before a measurement block and stop after it.

    Checks: CPU steal fraction during the block (time the hypervisor gave to
    other tenants), load average against the vCPU count, drift of a fixed
    calibration kernel before vs after, and (given the block's samples) a rank
    trend of time against repetition index. The verdict is 'noisy' if any
    check trips; every check's numbers are kept.
    """
    steal_threshold: float = 0.02
    drift_threshold: float = 0.10
    trend_rho: float = 0.4
    trend_p: float = 0.01
    load_frac: float = 0.75
    checks: dict = field(default_factory=dict)
    _stat0: list | None = None
    _cal0: list | None = None

    def start(self, calibrate: bool = True):
        self._cal0 = calibration_kernel_ns() if calibrate else None
        self._stat0 = _proc_stat_cpu()
        return self

    def stop(self, samples=None) -> dict:
        stat1 = _proc_stat_cpu()
        checks: dict = {}
        if self._stat0 and stat1 and len(stat1) >= 8:
            d = [b - a for a, b in zip(self._stat0, stat1)]
            total = sum(d[:8]) or 1
            steal = d[7] / total
            checks["steal_fraction"] = round(steal, 5)
            checks["steal_trip"] = steal > self.steal_threshold
        la = os.getloadavg()[0]
        ncpu = os.cpu_count() or 1
        checks["loadavg_1min"] = la
        checks["vcpus"] = ncpu
        checks["load_trip"] = la > self.load_frac * ncpu
        if self._cal0 is not None:
            cal1 = calibration_kernel_ns()
            m0, m1 = float(np.median(self._cal0)), float(np.median(cal1))
            drift = (m1 - m0) / m0
            checks["calibration_median_ns_before"] = m0
            checks["calibration_median_ns_after"] = m1
            checks["calibration_drift"] = round(drift, 4)
            checks["drift_trip"] = abs(drift) > self.drift_threshold
        if samples is not None and len(samples) >= 8:
            from scipy.stats import spearmanr
            res = spearmanr(np.arange(len(samples)), np.asarray(samples, dtype=np.float64))
            rho, p = float(res.statistic), float(res.pvalue)
            checks["trend_spearman_rho"] = round(rho, 4)
            checks["trend_p"] = p
            checks["trend_trip"] = abs(rho) > self.trend_rho and p < self.trend_p
        trips = [k for k, v in checks.items() if k.endswith("_trip") and v]
        self.checks = checks
        return {"verdict": "noisy" if trips else "quiet", "checks": checks}
