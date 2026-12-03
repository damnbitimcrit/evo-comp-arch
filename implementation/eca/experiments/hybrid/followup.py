"""POST-HOC FOLLOW-UP to the first hybrid's sweep. NOT part of the
pre-registered sweep, never merged into it, and analysed and reported as a
separate, labelled result.

Why it exists (chosen AFTER the sweep's results and an independent review
were seen; review findings H-F4 and H-F5):
  - H-F5: in the sweep the analog solve's output ADC range started at the
    engine's solve_out_range = 16 and was only ever widened, so at low noise
    the seed's error was set by an over-ranged ADC, not by the programming
    noise; bf16 was never seeded. Here the analog solves fit their range
    (kernel.RANGE_FIT_RULE: one narrowing to the next power of two above
    1.1 x the output peak, every attempt a real, charged solve), and bf16
    is seeded;
  - H-F4: the sweep capped inner GMRES at 30 iterations with rtol 1e-6, so
    its large-kappa GMRES rows say nothing about GMRES-IR with a full Krylov
    space. Here GMRES-IR and seeded GMRES-IR also run with gmres_maxit = n
    and gmres_rtol = 1e-10, and their inner iterations are reported.

Grid (fixed in this file before any follow-up run):
  - n = 128, kappa = 1e1 ... 1e8 (targets; measured kappa2 recorded),
    problem seeds 0..6, family 'general' or 'spd' (--family);
  - analog-ir with range fitting at sigma_prog in {0, 0.005, 0.02, 0.05};
  - seed-ir in bf16, f16, f32 and seed-gmres-ir in bf16, f16, with range
    fitting, at sigma_prog in {0, 0.02};
  - gmres-ir and seed-gmres-ir (range fitting, sigma_prog in {0, 0.02}) in
    f16 and bf16 with gmres_maxit = n, gmres_rtol = 1e-10 ('+uncapped');
  - for PAIRING inside this file (so no comparison reaches into the sweep's
    results): the unseeded baselines fp64, ir (bf16, f16, f32) and gmres-ir
    (bf16, f16) at the sweep's cap, and every fitted analog variant also
    without fitting;
  - every other setting as in the sweep (sweep.config_meta; analog
    p_stuck = 0, other analog parameters at the engine's defaults, recorded
    in full in the meta).
Labels: the kernel variant, plus '+fit' (range fitting) and '+uncapped'
(GMRES at maxit = n, rtol 1e-10). analyze.py pairs '+fit' with the same
label without it, and seeded labels with their unseeded baseline.

Sample size: as in the sweep, 7 problems per cell (sweep.design_resolution:
a 0/7 cell has the Clopper-Pearson 95% interval [0, 0.41]); the follow-up
inherits that resolution and the clustering (the same problems in every
cell of a kappa).

Usage:
  OPENBLAS_NUM_THREADS=1 python3 -m experiments.hybrid.followup --family general \\
      --out experiments/results/hybrid-followup-general.json
  ... --limit 5   (smoke test: only the first 5 grid points)
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time

import numpy as np

from .kernel import run
from .problems import make
from .sweep import KAPPAS, SEEDS, config_meta, design_resolution, provenance

N = 128
FIT_NOISE = [0.0, 0.005, 0.02, 0.05]
SEED_NOISE = [0.0, 0.02]
SEED_FMTS = ("bf16", "f16", "f32")
GMRES_FMTS = ("bf16", "f16")
UNCAPPED_RTOL = 1e-10
POST_HOC = ("POST-HOC follow-up (review H-F4, H-F5), chosen after the sweep's results were seen; reported beside "
            "the pre-registered sweep, never merged into it")


def grid():
    """Grid points: (kappa, seed, variant, fmt, sigma, range_fit, uncapped)."""
    for kappa in KAPPAS:
        for seed in SEEDS:
            yield (kappa, seed, "fp64", "f64", None, False, False)
            for fmt in SEED_FMTS:
                yield (kappa, seed, "ir", fmt, None, False, False)
            for fmt in GMRES_FMTS:
                yield (kappa, seed, "gmres-ir", fmt, None, False, False)
                yield (kappa, seed, "gmres-ir", fmt, None, False, True)
            for sigma in FIT_NOISE:
                for fit in (True, False):
                    yield (kappa, seed, "analog-ir", "none", sigma, fit, False)
            for sigma in SEED_NOISE:
                for fit in (True, False):
                    for fmt in SEED_FMTS:
                        yield (kappa, seed, "seed-ir", fmt, sigma, fit, False)
                    for fmt in GMRES_FMTS:
                        yield (kappa, seed, "seed-gmres-ir", fmt, sigma, fit, False)
                for fmt in GMRES_FMTS:
                    yield (kappa, seed, "seed-gmres-ir", fmt, sigma, True, True)


def _config(n: int, noise: list) -> dict:
    cfg = config_meta(n, noise, {"p_stuck": 0.0}, range_fit=True)
    cfg["method"]["range_fit"] = "labels with '+fit' only (each run records its own config)"
    cfg["uncapped"] = {"gmres_maxit": "n", "gmres_rtol": UNCAPPED_RTOL, "applies_to": "labels with '+uncapped'"}
    return cfg


def label_of(variant: str, range_fit: bool, uncapped: bool) -> str:
    return variant + ("+fit" if range_fit else "") + ("+uncapped" if uncapped else "")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=N)
    ap.add_argument("--family", default="general", choices=["general", "spd"])
    ap.add_argument("--limit", type=int, default=0, help="run only the first N grid points (smoke test)")
    a = ap.parse_args(argv)
    rows, t0 = [], time.time()
    cache = {}
    pts = list(grid())
    if a.limit:
        pts = pts[:a.limit]
    for i, (kappa, seed, variant, fmt, sigma, fit, uncapped) in enumerate(pts):
        key = (kappa, seed)
        if key not in cache:
            cache.clear()
            cache[key] = make(a.n, kappa, seed, family=a.family)
        p = cache[key]
        cfg = None if sigma is None else {"sigma_prog": sigma, "p_stuck": 0.0}
        kw = {"gmres_maxit": a.n, "gmres_rtol": UNCAPPED_RTOL} if uncapped else {}
        r = run(p, variant, fmt=fmt if fmt != "none" else "f16", analog_config=cfg, analog_seed=1000 + seed,
                range_fit=fit, **kw)
        d = r.as_dict()
        d.update({"sigma_prog": sigma, "family": a.family, "label": label_of(variant, fit, uncapped),
                  "range_fit": fit, "uncapped": uncapped, "post_hoc": True})
        if variant == "analog-ir":
            d["fmt"] = "none"   # no digital factorization
        rows.append(d)
        if (i + 1) % 50 == 0:
            print(f"{i + 1}/{len(pts)} {time.time() - t0:.0f}s", flush=True)
    noise = sorted(set(FIT_NOISE) | set(SEED_NOISE))
    meta = {"post_hoc": POST_HOC,
            "grid": {"family": a.family, "n": a.n, "kappas": KAPPAS, "seeds": SEEDS,
                     "analog_ir_fit_sigma_prog": FIT_NOISE, "seeded_sigma_prog": SEED_NOISE,
                     "seeded_formats": list(SEED_FMTS), "gmres_formats": list(GMRES_FMTS),
                     "analog_seed": "1000 + problem seed", "tol": f"16*n*2^-53 = {16 * a.n * 2.0 ** -53:.3e}",
                     "points": len(list(grid())), "limit": a.limit or None},
            "config": _config(a.n, noise),
            "design": design_resolution(),
            "kernel": provenance(),
            "command": " ".join(["python3", "-m", "experiments.hybrid.followup"] + (argv or sys.argv[1:])),
            "python": platform.python_version(), "numpy": np.__version__,
            "OPENBLAS_NUM_THREADS": os.environ.get("OPENBLAS_NUM_THREADS", "unset"),
            "wall_s": time.time() - t0}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump({"meta": meta, "runs": rows}, f)
    print(f"wrote {len(rows)} runs to {a.out} in {meta['wall_s']:.0f}s")


if __name__ == "__main__":
    main()
