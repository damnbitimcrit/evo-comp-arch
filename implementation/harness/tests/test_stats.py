from __future__ import annotations

import math

import numpy as np

from sq0h import stats


def test_median_ci_coverage_skewed():
    # Distribution-free: coverage must hold for a skewed distribution too.
    rng = np.random.default_rng(7)
    true_median = math.log(2.0)  # Exp(1)
    trials, hits = 4000, 0
    for _ in range(trials):
        ci = stats.median_ci(rng.exponential(1.0, 21), 0.95)
        hits += ci.lo <= true_median <= ci.hi
    # exact coverage for n=21 is >= 0.95; allow Monte Carlo error (3 sd ~ 0.010)
    assert hits / trials >= 0.95 - 0.010


def test_median_ci_too_small():
    assert stats.median_ci([1.0, 2.0, 3.0, 4.0, 5.0], 0.95) is None
    assert stats.median_ci(list(range(6)), 0.95) is not None


def test_clopper_pearson_known_values():
    ci = stats.proportion_ci(0, 300, 0.95, sides="upper")
    assert abs(ci.hi - (1 - 0.05 ** (1 / 300))) < 1e-12
    ci2 = stats.proportion_ci(300, 300, 0.95, sides="lower")
    assert abs(ci2.lo - 0.05 ** (1 / 300)) < 1e-12
    two = stats.proportion_ci(5, 10, 0.95)
    assert abs(two.lo - 0.18708602) < 1e-6 and abs(two.hi - 0.81291398) < 1e-6


def test_zero_failure_sample_size():
    assert stats.zero_failure_sample_size(0.01, 0.95) == 299
    assert stats.zero_failure_sample_size(0.001, 0.95) == 2995


def test_noise_monitor_reports_checks():
    mon = stats.NoiseMonitor().start(calibrate=False)
    out = mon.stop(list(np.arange(20.0)))  # a perfect upward trend
    assert out["verdict"] == "noisy" and out["checks"]["trend_trip"]
