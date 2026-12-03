"""POST-HOC sensitivity run (labelled as such; it does not replace the sweep).

The sweep's stagnation rule (stop when eta_k > 0.9 * eta_{k-3}, fixed in
advance in kernel.py) stopped slow-but-contracting fp32 refinement at high
kappa in the preliminary sweep. This run asks only: how much of the sweep's
non-convergence at kappa >= 1e5 is the stopping rule rather than the
numerics? It reruns the digital variants with the rule off
(stagnation = inf) and a larger iteration cap (maxit = 200). Nothing in the
sweep's grid or its analysis is changed by it, and its result is reported
next to the sweep's, never merged into it.

Usage:
  OPENBLAS_NUM_THREADS=1 python3 -m experiments.hybrid.sensitivity --out experiments/results/hybrid-sensitivity.json
"""
from __future__ import annotations

import argparse
import json
import os
import time

from .kernel import run
from .problems import make

KAPPAS = [1e5, 1e6, 1e7, 1e8]
SEEDS = list(range(7))
VARIANTS = [("ir", "f32"), ("gmres-ir", "f32"), ("ir", "f16"), ("gmres-ir", "f16")]
# Added after the final sweep (also post hoc): seeded f32/f16 at kappa >= 1e5,
# where the sweep's seed-ir/f32 at sigma_prog = 0, kappa = 1e8 stopped 7/7 on a
# plateau after a seed worse than x = 0 (forward error ~1e4).
SEEDED = [("seed-ir", "f32"), ("seed-gmres-ir", "f16")]
SEEDED_SIGMAS = [0.0, 0.005]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=128)
    ap.add_argument("--family", default="general", choices=["general", "spd"])
    ap.add_argument("--maxit", type=int, default=200)
    ap.add_argument("--seeded", action="store_true", help="only the seeded variants (second post-hoc addition)")
    a = ap.parse_args(argv)
    rows, t0 = [], time.time()
    for kappa in KAPPAS:
        for seed in SEEDS:
            p = make(a.n, kappa, seed, family=a.family)
            plan = ([(v, f, s) for v, f in SEEDED for s in SEEDED_SIGMAS] if a.seeded
                    else [(v, f, None) for v, f in VARIANTS])
            for variant, fmt, sigma in plan:
                cfg = None if sigma is None else {"sigma_prog": sigma, "p_stuck": 0.0}
                for stag, maxit in ((0.9, 50), (float("inf"), a.maxit)):
                    d = run(p, variant, fmt=fmt, stagnation=stag, maxit=maxit, analog_config=cfg,
                            analog_seed=1000 + seed).as_dict()
                    d.update(family=a.family, stagnation=stag if stag != float("inf") else "off", maxit=maxit,
                             sigma_prog=sigma)
                    rows.append(d)
        print(f"kappa={kappa:g} done {time.time() - t0:.0f}s", flush=True)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump({"meta": {"post_hoc": True, "purpose": __doc__.split("\n\n")[1], "n": a.n, "family": a.family,
                            "kappas": KAPPAS, "seeds": SEEDS,
                            "variants": [(v, f, s) for v, f in SEEDED for s in SEEDED_SIGMAS] if a.seeded else VARIANTS,
                            "OPENBLAS_NUM_THREADS": os.environ.get("OPENBLAS_NUM_THREADS", "unset"),
                            "wall_s": time.time() - t0}, "runs": rows}, f, default=float)
    print(f"wrote {len(rows)} rows in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
