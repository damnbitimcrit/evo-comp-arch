"""The first hybrid's sweep (bare numerics; see kernel.py and README.md).

Grid (fixed in advance; nothing is added or dropped after seeing results):
- n = 128;
- kappa = 1e1, 1e2, ..., 1e8 (target 2-norm condition number);
- problem seeds 0..6 (7 problems per kappa). Sample size [computed:
  `design_resolution()`, recorded in the results' meta; review H-F7]:
  the distribution-free order-statistic 95% interval on a median needs at
  least n = 6 ([x(1), x(6)] has coverage 1 - 2^-5 = 0.969); n = 7 gives
  [x(1), x(7)] with coverage 1 - 2^-6 = 0.984. The main estimand is the
  convergence proportion per cell, and there 7 problems are a coarse
  resolution: a 0/7 cell has the Clopper-Pearson 95% interval [0, 0.41] and a
  7/7 cell [0.59, 1], so a cell cannot tell a rate below 0.41 from zero. The
  same 7 problems are reused in every sigma and format cell of a kappa
  (clustered), so cells are not independent samples;
- analog noise levels (conductance programming variation sigma_prog):
  0 (converter-limited: 8-bit DAC/ADC and read noise only), 0.005, 0.02, 0.05;
  stuck cells off (p_stuck = 0; a separate fault scenario covers them); every
  other analog parameter at the engine's defaults, recorded in full in the
  results' meta (`config.analog_datasheet`): among them 8-bit DAC and ADC,
  program-verify on, drift nu_mean 0.05 / nu_std 0.01 with compensation
  (inactive here: every bare solve is at device time 0), and the solve's
  output range solve_out_range = 16, widened 8x on clipping and never
  narrowed (kernel.RANGING_RULE; review H-F5);
- method: kernel.METHOD_DEFAULTS, in particular GMRES-IR's inner GMRES is
  capped at gmres_maxit = 30 iterations with gmres_rtol = 1e-6 (review H-F4:
  the large-kappa GMRES rows are findings under that cap);
- factorization formats: f16, bf16, f32 for the no-seed baseline; f16, f32 for
  the seeded variants;
- baselines always alongside: 'fp64' (pure binary64) and the no-seed
  refinement ('ir', 'gmres-ir') in the same format.

Usage:
  OPENBLAS_NUM_THREADS=1 python3 -m experiments.hybrid.sweep --out experiments/results/hybrid-sweep.json
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time

import numpy as np

from eca import mlog

from .bridge import analog_engine
from .kernel import METHOD_DEFAULTS, RANGE_FIT_RULE, RANGING_RULE, run
from .problems import make

KAPPAS = [10.0 ** k for k in range(1, 9)]
SEEDS = list(range(7))
NOISE = [0.0, 0.005, 0.02, 0.05]
N = 128


def grid():
    for kappa in KAPPAS:
        for seed in SEEDS:
            yield (kappa, seed, "fp64", "f64", None)
            for fmt in ("f16", "bf16", "f32"):
                yield (kappa, seed, "ir", fmt, None)
                yield (kappa, seed, "gmres-ir", fmt, None)
            for sigma in NOISE:
                for fmt in ("f16", "f32"):
                    yield (kappa, seed, "seed-ir", fmt, sigma)
                    yield (kappa, seed, "seed-gmres-ir", fmt, sigma)
                yield (kappa, seed, "analog-ir", "none", sigma)


def design_resolution(n_problems: int = len(SEEDS)) -> dict:
    """What `n_problems` problems per cell can resolve [computed with
    eca.mlog]: the smallest n with a 95% order-statistic median interval,
    the coverage achieved at n_problems, and the Clopper-Pearson 95%
    intervals of the extreme convergence counts."""
    n_min = next(k for k in range(1, 64) if 1 - 2 * 0.5 ** k >= 0.95)
    zero, full = mlog.proportion_ci(0, n_problems), mlog.proportion_ci(n_problems, n_problems)
    return {"n_problems": n_problems, "median_interval_min_n": n_min,
            "median_interval_coverage": 1 - 2 * 0.5 ** n_problems,
            "proportion_ci_zero": [zero["lo"], zero["hi"]], "proportion_ci_all": [full["lo"], full["hi"]],
            "clustering": "the same problems are reused in every sigma and format cell of a kappa"}


def analog_datasheet(config: dict | None) -> dict:
    """The analog engine's full datasheet for this configuration, as its
    plug-in derives it (the conditions an analog result holds under)."""
    return dict(analog_engine(dict(config or {}), 0).handle.descriptor["advisory"]["datasheet"])


def provenance(path_rel: str = "experiments/hybrid/kernel.py") -> dict:
    """Git commit of the last change to `path_rel` (relative to
    implementation/eca), whether the working copy differs from it, and the
    file's SHA-256. The digest is unkeyed: it detects an accidental
    difference between the code that ran and the code at that commit, not
    tampering."""
    import hashlib
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    full = os.path.join(root, path_rel)
    out = {"path": path_rel, "sha256": hashlib.sha256(open(full, "rb").read()).hexdigest()}
    try:
        out["commit"] = subprocess.run(["git", "log", "-n", "1", "--format=%H", "--", full], cwd=root,
                                       capture_output=True, text=True, timeout=30).stdout.strip() or None
        out["working_copy_differs"] = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", full], cwd=root,
                                                     capture_output=True, timeout=30).returncode != 0
    except (OSError, subprocess.SubprocessError) as e:
        out["commit"], out["error"] = None, str(e)
    return out


def config_meta(n: int, noise: list, base_analog: dict, *, range_fit: bool = False) -> dict:
    """The configuration every result of a sweep holds under."""
    return {"method": dict(METHOD_DEFAULTS, tol=f"16*n*2^-53 = {16 * n * 2.0 ** -53:.3e}", range_fit=range_fit),
            "analog_overrides": dict(base_analog),
            "analog_datasheet": {f"{s:g}": analog_datasheet(dict(base_analog, sigma_prog=s)) for s in noise},
            "analog_ranging": RANGING_RULE,
            **({"analog_range_fit": RANGE_FIT_RULE} if range_fit else {}),
            "analog_device_time": "every bare analog solve runs at device time 0 (drift factor 1)"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=N)
    ap.add_argument("--limit", type=int, default=0, help="run only the first N grid points (smoke test)")
    ap.add_argument("--family", default="general", choices=["general", "spd"])
    a = ap.parse_args(argv)
    rows, t0 = [], time.time()
    cache = {}
    pts = list(grid())
    if a.limit:
        pts = pts[:a.limit]
    for i, (kappa, seed, variant, fmt, sigma) in enumerate(pts):
        key = (kappa, seed)
        if key not in cache:
            cache.clear()
            cache[key] = make(a.n, kappa, seed, family=a.family)
        p = cache[key]
        cfg = None if sigma is None else {"sigma_prog": sigma, "p_stuck": 0.0}
        r = run(p, variant, fmt=fmt if fmt != "none" else "f16", analog_config=cfg, analog_seed=1000 + seed)
        d = r.as_dict()
        d["sigma_prog"] = sigma
        d["family"] = a.family
        if variant == "analog-ir":
            d["fmt"] = "none"   # no digital factorization
        rows.append(d)
        if (i + 1) % 50 == 0:
            print(f"{i + 1}/{len(pts)} {time.time() - t0:.0f}s", flush=True)
    meta = {"grid": {"family": a.family, "n": a.n, "kappas": KAPPAS, "seeds": SEEDS, "noise_sigma_prog": NOISE,
                     "analog_seed": "1000 + problem seed", "tol": f"16*n*2^-53 = {16 * a.n * 2.0 ** -53:.3e}"},
            "config": config_meta(a.n, NOISE, {"p_stuck": 0.0}),
            "design": design_resolution(),
            "kernel": provenance(),
            "command": " ".join(["python3", "-m", "experiments.hybrid.sweep"] + (argv or sys.argv[1:])),
            "python": platform.python_version(), "numpy": np.__version__,
            "OPENBLAS_NUM_THREADS": os.environ.get("OPENBLAS_NUM_THREADS", "unset"),
            "wall_s": time.time() - t0}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump({"meta": meta, "runs": rows}, f)
    print(f"wrote {len(rows)} runs to {a.out} in {meta['wall_s']:.0f}s")


if __name__ == "__main__":
    main()
