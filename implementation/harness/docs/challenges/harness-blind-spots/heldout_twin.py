"""Blind spot B4: what a held-out set drawn from the public distribution can test.

linsys-heldout-v1's secret bundle is not read here (and must not be). Instead
this draws a *twin* from the public description of its distribution
(sq0h.workloads.sets.LINSYS_HELDOUT_V1: the dev generator and classes,
n in {8, 32, 128}, 6 kappas log-uniform in [1e1, 1e13], badly-scaled s uniform
in [1, 4], 5 per cell) with a public seed, and counts where its instances fall
relative to the verifier's guards, next to linsys-dev-v1:
- refused by the modelled routes (n u kappa_hat >= 2^-7, 0.2.0);
- rcond < 1e-13 (the region of review dot2-adversarial F3's misses);
- kappa_inf * u >= 1e-3.
Only the matrices are counted: candidates, approximate inverses and input
bounds come from the campaigns, not from the workload sets.

    cd implementation/harness && PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python3 \
        docs/challenges/harness-blind-spots/heldout_twin.py

Unlogged. Runtime about 10 s.
"""
from __future__ import annotations

import hashlib
import json
import math

import numpy as np
from scipy.linalg import lapack, lu_factor

from sq0h import ba64
from sq0h.verifiers import linsolve as L
from sq0h.workloads import linsys, sets


def census(insts):
    c = {"instances": 0, "refused_by_modelled_guard": 0, "rcond_below_1e-13": 0, "kappa_u_ge_1e-3": 0}
    by_n = {}
    for inst in insts:
        A = inst.A
        n = A.shape[0]
        lu_, piv = lu_factor(A, check_finite=False)
        anorm = float(np.max(np.sum(np.abs(A), axis=1)))
        rcond, info = lapack.dgecon(lu_, anorm, norm="I")
        kh = math.inf if not rcond > 0 else 1.0 / rcond
        d = by_n.setdefault(n, {"instances": 0, "refused": 0})
        d["instances"] += 1
        c["instances"] += 1
        if n * ba64.U64 * kh >= L.SINGULARITY_LIMIT:
            c["refused_by_modelled_guard"] += 1
            d["refused"] += 1
        c["rcond_below_1e-13"] += (rcond < 1e-13)
        c["kappa_u_ge_1e-3"] += kh * ba64.U64 >= 1e-3
    c["by_n"] = by_n
    return c


def main():
    rng = np.random.default_rng(int.from_bytes(hashlib.sha256(b"harness-blind-spots twin").digest()[:8], "little"))
    kappas = sorted(float(10 ** rng.uniform(1, 13)) for _ in range(6))
    twin_bundle = {"seed_hex": hashlib.sha256(b"harness-blind-spots twin seed").hexdigest(), "kappas": kappas}
    res = {"dev": census(sets.instances(sets.LINSYS_DEV_V1)),
           "heldout_twin (public distribution, public seed)": census(sets.instances(sets.LINSYS_HELDOUT_V1,
                                                                                    bundle=twin_bundle)),
           "twin_kappas": kappas}
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
