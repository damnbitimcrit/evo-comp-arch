"""Blind spot B2: the mutation campaign's resolution, and where the dev set sits.

A defect that shrinks a sound bound by a factor f > 1 shows up as an unsound
bound only on an input whose slack (bound / true error) is below f. So the
smallest slack any trial reaches is the smallest multiplicative defect the
campaign can see at all. This script replays the logged campaign's trials
(same seed scheme and draws as clustering.py; current verifier code) and
computes, per method:
- slack = eps / err (forward) or eta_est / eta (backward), for the producer's
  results and the mutants;
- for mutants whose model claim is false: err / claim, i.e. how far past the
  claim the "bad" results are;
- on every dev instance: rcond, n u kappa_hat, theta (verifier R), i.e. how
  many instances sit where the verifier's assumptions are stressed.

    cd implementation/harness && PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python3 \
        docs/challenges/harness-blind-spots/resolution.py [trials] [n]

Unlogged. Ground truth as in linsolve_mutation (mpmath reference, exact eta).
"""
from __future__ import annotations

import json
import math
import sys
from collections import defaultdict

import numpy as np

from sq0h import ba64
from sq0h.experiments import linsolve_mutation as C
from sq0h.verifiers import linsolve as L
from sq0h.verifiers import residual_dot2 as D
from sq0h.workloads import linsys

MASTER = 20261130
METHODS = [("rg", L.check, "residual-rigal-gaches"), ("ai", L.check, "residual-approx-inverse"),
           ("ce", L.check, "residual-condition-estimate"), ("rg2", D.check, D.M_RG),
           ("ai2", D.check, D.M_AI), ("ce2", D.check, D.M_CE)]


def slack(fn, meth, A, b, x, err, eta):
    e = fn(A, b, x, meth, fp_checked=True)
    if e.kind == "unknown":
        return None
    if e.sense == "forward":
        return math.inf if err == 0 else e.eps / err
    return math.inf if eta == 0 else e.evidence["eta_backward_rel"] / eta


def q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))] if v else None


def main(trials: int, n: int):
    idx = {8: 0, 32: 1}[n]
    D.check_eft()
    st = C.setup({"n": n}, None)
    cases = st["cases"]
    good = defaultdict(list)
    bad = defaultdict(list)
    bad_by_kind = defaultdict(lambda: defaultdict(list))
    err_over_claim = []
    for case in cases:
        inst = case["inst"]
        for s, fn, m in METHODS:
            v = slack(fn, m, inst.A, inst.b, case["xg"], case["err_g"], case["eta_g"])
            if v is not None:
                good[s].append(v)
    for r in range(trials):
        rng = np.random.default_rng(np.random.SeedSequence(MASTER, spawn_key=(idx, r)))
        case = cases[int(rng.integers(len(cases)))]
        kind = C.MUTATIONS[int(rng.integers(len(C.MUTATIONS)))]
        inst = case["inst"]
        A, b = inst.A, inst.b
        xb = C.mutate(kind, A, b, case["xg"], rng)
        if not np.all(np.isfinite(xb)):
            continue
        err = linsys.forward_error_inf(xb, case["x_ref"])
        eta = linsys.backward_error_true_inf(A, b, xb)
        eps_claim = 2 * n * C.U * case["kappa_inf"] * float(np.max(np.abs(case["xg"])))
        if err > eps_claim + case["ref_unc"]:
            err_over_claim.append(err / eps_claim)
        for s, fn, m in METHODS:
            v = slack(fn, m, A, b, xb, err, eta)
            if v is not None:
                bad[s].append(v)
                bad_by_kind[s][kind].append(v)
    thresholds = (1 + 1e-12, 1.01, 1.1, 2.0, 10.0)
    res = {"n": n, "trials": trials, "verifier_version": __import__("sq0h").__version__}
    for s, _, _ in METHODS:
        row = {}
        for arm, d in (("producer", good[s]), ("mutant", bad[s])):
            v = [x for x in d if math.isfinite(x)]
            row[arm] = {"count": len(v), "min": min(v) if v else None, "q01": q(v, 0.01), "median": q(v, 0.5),
                        "frac_below": {f"{t:g}": sum(x < t for x in v) / max(1, len(v)) for t in thresholds}}
        row["mutant_min_by_kind"] = {k: (min(v) if v else None) for k, v in sorted(bad_by_kind[s].items())}
        res[s] = row
    eo = sorted(err_over_claim)
    res["bad_mutants_err_over_claim"] = {
        "count": len(eo), "median": q(eo, 0.5), "q10": q(eo, 0.1),
        "frac_in_(1,2]": sum(1 < x <= 2 for x in eo) / max(1, len(eo)),
        "frac_in_(1,10]": sum(1 < x <= 10 for x in eo) / max(1, len(eo)),
        "frac_above_1e6": sum(x > 1e6 for x in eo) / max(1, len(eo))}
    # where the dev instances sit
    from scipy.linalg import lapack, lu_factor
    dz = {"instances": len(cases), "rcond_below_1e-13": 0, "nu_kappahat_ge_2^-7": 0, "theta_gt_1e-6": 0,
          "theta_gt_0.5": 0, "theta_max": 0.0, "kappa_inf_max": 0.0}
    for case in cases:
        A = case["inst"].A
        lu_, piv = lu_factor(A, check_finite=False)
        anorm = float(np.max(np.sum(np.abs(A), axis=1)))
        rcond, _ = lapack.dgecon(lu_, anorm, norm="I")
        kh = 1.0 / rcond
        th = ba64.theta_inf_up(A, np.linalg.inv(A))
        dz["rcond_below_1e-13"] += rcond < 1e-13
        dz["nu_kappahat_ge_2^-7"] += n * ba64.U64 * kh >= L.SINGULARITY_LIMIT
        dz["theta_gt_1e-6"] += th > 1e-6
        dz["theta_gt_0.5"] += th > 0.5
        dz["theta_max"] = max(dz["theta_max"], th)
        dz["kappa_inf_max"] = max(dz["kappa_inf_max"], case["kappa_inf"])
    res["dev_instances"] = dz
    print(json.dumps(res, indent=1, default=float))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 1000, int(sys.argv[2]) if len(sys.argv) > 2 else 8)
