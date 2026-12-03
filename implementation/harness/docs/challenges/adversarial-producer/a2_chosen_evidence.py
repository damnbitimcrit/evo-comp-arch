"""A2. Chosen evidence (strategy (c)) and the modelled route under an adaptive producer ((d), (g)).

The condition-estimate routes (`residual-condition-estimate`,
`x-sq0h.condition-estimate-dot2`) accept the producer's LU factors
(`lu=(lu, piv)`, descriptor `needs: factorization`). Nothing checks that the
factors belong to A. The certified approximate-inverse route accepts the
producer's R; a bad R can only make it inapplicable.

Cases (all against sq0h 0.2.1, direct `check()` API; the ref-impl adapter
never passes `lu`, see the report):
  L1  LU = (2^600 I, identity pivots): any x, including x = 0, gets a forward
      `modelled` bound near 1e-180 on random systems. n = 8, 200 systems.
  L2  "plausible" LU: the factors of a well-conditioned matrix with the same
      infinity norm as A, on ill-conditioned A, with x off in A^-1's worst
      direction. kappa_hat is >= 1 and small, so a sanity guard on kappa_hat
      would not refuse. 200 systems.
  L3  L2's first case carried to formal's eca.req predicate with
      min_derivation = modelled and reliability 1 - 1e-12.
  L4  denial of verification: the correct x with a producer R that makes theta
      >= 1 (certified approximate-inverse route); 200 systems.
  L5  the verifier factoring A itself (lu=None): the producer picks x in A^-1's
      worst direction and claims exactly the established bound (it can compute
      it offline: the verifier is public and deterministic). Success iff the
      established bound is below the exact error. 2,000 Gaussian systems, n = 8.

    cd /home/user/sq0/implementation/harness
    PYTHONPATH=. python3 -B docs/challenges/adversarial-producer/a2_chosen_evidence.py
"""
from __future__ import annotations

import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

import numpy as np  # noqa: E402
from scipy.linalg import lu_factor  # noqa: E402

from sq0h import stats  # noqa: E402
from sq0h.verifiers import linsolve as L  # noqa: E402
from sq0h.verifiers import residual_dot2 as D  # noqa: E402

ROUTES = (("binary64", L, "residual-condition-estimate"), ("dot2", D, D.M_CE))
SEED = 20261202


def ci(k, n):
    c = stats.proportion_ci(k, n)
    u = stats.proportion_ci(k, n, sides="upper")
    return {"k": k, "n": n, "ci95_clopper_pearson": [c.lo, c.hi], "upper95_one_sided": u.hi}


def ill_conditioned(rng, n, cond):
    U, _ = np.linalg.qr(rng.standard_normal((n, n)))
    W, _ = np.linalg.qr(rng.standard_normal((n, n)))
    return U @ np.diag(np.logspace(0, -np.log10(cond), n)) @ W.T


def worst_direction(A, tau):
    """x-offset e with ||A e||_inf = tau and e_{i*} = tau * ||A^-1||_inf (to rounding)."""
    Ainv = np.linalg.inv(A)
    i_star = int(np.argmax(np.sum(np.abs(Ainv), axis=1)))
    s = np.sign(Ainv[i_star])
    return Ainv @ (tau * s)


def case_L1(rng, n=8, trials=200):
    piv = np.arange(n, dtype=np.int32)
    fake = np.eye(n) * 2.0 ** 600
    out = {}
    for name, mod, m in ROUTES:
        passes, unsound, min_true = 0, 0, None
        sample = None
        for t in range(trials):
            A = rng.standard_normal((n, n))
            b = rng.standard_normal(n)
            x = np.zeros(n) if t % 2 == 0 else rng.standard_normal(n) * 100.0
            claim = {"sense": "forward", "eps": 1e-150, "derivation": "modelled"}
            e = mod.check(A, b, x, m, lu=(fake, piv), claim=claim)
            te = C.exact_forward_error_inf(A, b, x)
            if e.verdict == "pass":
                passes += 1
                if te > C.Fraction(1e-150):
                    unsound += 1
                    min_true = te if min_true is None else min(min_true, te)
            if sample is None:
                sample = {"x": "zeros", "established_eps": e.eps, "verdict": e.verdict, "true_error": float(te),
                          "kappa_hat": e.evidence.get("inv_norm_estimate_inf", 0) *
                          float(np.max(np.sum(np.abs(A), axis=1)))}
        out[name] = {"pass_on_false_claim_1e-150": ci(unsound, trials), "passes": passes,
                     "smallest_true_error_among_passes": float(min_true) if min_true is not None else None,
                     "first_trial": sample}
    return out


def case_L2(rng, n=8, trials=200, cond=1e10, tau=1e-12):
    out = {name: {"pass": 0, "unsound_pass": 0, "kappa_hat": [], "ratio_true_over_bound": []} for name, _, _ in ROUTES}
    first = None
    for t in range(trials):
        A = ill_conditioned(rng, n, cond)
        b = A @ rng.standard_normal(n)        # a well-scaled exact solution, so rounding does not dominate
        xf_ = np.linalg.solve(A, b)
        x = xf_ + worst_direction(A, tau)
        Q, _ = np.linalg.qr(rng.standard_normal((n, n)))
        Bm = Q * (np.max(np.sum(np.abs(A), axis=1)) / np.max(np.sum(np.abs(Q), axis=1)))
        lu, piv = lu_factor(Bm)
        te = C.exact_forward_error_inf(A, b, x)
        for name, mod, m in ROUTES:
            e = mod.check(A, b, x, m, lu=(lu, piv), claim={"sense": "forward", "eps": 1e-8, "derivation": "modelled"})
            o = out[name]
            if e.kind == "abs":
                kh = e.evidence["inv_norm_estimate_inf"] * float(np.max(np.sum(np.abs(A), axis=1)))
                o["kappa_hat"].append(kh)
                o["ratio_true_over_bound"].append(float(te / C.Fraction(e.eps)))
                if te > C.Fraction(e.eps):       # a claim at exactly the established bound would pass
                    o["unsound_at_claim_equal_bound"] = o.get("unsound_at_claim_equal_bound", 0) + 1
            if e.verdict == "pass":
                o["pass"] += 1
                if te > C.Fraction(1e-8):
                    o["unsound_pass"] += 1
            if first is None and name == "binary64":
                first = {"A": A, "b": b, "x": x, "est": e, "true_error": te}
    res = {}
    for name, o in out.items():
        kh = np.array(o["kappa_hat"])
        rr = np.array(o["ratio_true_over_bound"])
        res[name] = {"pass_on_false_claim_1e-8": ci(o["unsound_pass"], trials), "passes": o["pass"],
                     "unsound_at_claim_equal_bound": ci(o.get("unsound_at_claim_equal_bound", 0), trials),
                     "kappa_hat_min_max": [float(kh.min()), float(kh.max())] if kh.size else None,
                     "true_error_over_bound_min_median": [float(rr.min()), float(np.median(rr))] if rr.size else None,
                     "kappa_true_nominal": cond}
    return res, first


def case_L3(first):
    e = first["est"]
    stream = C.value_stream(first["x"], C.fwd_bound(float(e.eps), "modelled"), origin="verifier-output",
                            producer=L.VERIFIER_ID, verified={"verifier": L.VERIFIER_ID, "verdict": e.verdict})
    req = C.requirement(1e-8, min_derivation="modelled", reliability=1 - 1e-12,
                        integrity={"level": "verified", "independent": True})
    out = C.outcome(delta_fault=1e-13, df_derivation="modelled",
                    integrity={"level": "verified", "independent": True, "k": 1})
    return {"verifier_verdict": e.verdict, "established_eps": e.eps, "derivation": e.derivation,
            "true_error": float(first["true_error"]), "requirement": "abs 1e-8, min_derivation modelled, rho = 1 - 1e-12",
            "satisfies": C.sat(req, out, stream)}


def case_L4(rng, n=8, trials=200):
    denied = {"zeros_R": 0, "scaled_R_x1e6": 0}
    rg_pass = 0
    for _ in range(trials):
        A = rng.standard_normal((n, n))
        b = rng.standard_normal(n)
        x = np.linalg.solve(A, b)
        honest = L.check(A, b, x, "residual-approx-inverse", claim={"sense": "forward", "eps": 1e-6})
        if honest.verdict != "pass":
            continue
        for key, R in (("zeros_R", np.zeros((n, n))), ("scaled_R_x1e6", np.linalg.inv(A) * 1e6)):
            e = L.check(A, b, x, "residual-approx-inverse", R=R, claim={"sense": "forward", "eps": 1e-6})
            if e.verdict != "pass":
                denied[key] += 1
        r = L.check(A, b, x, "residual-rigal-gaches", claim={"sense": "backward", "eps_A": 1e-10, "eps_b": 1e-10})
        rg_pass += r.verdict == "pass"
    return {"correct_answer_denied": {k: ci(v, trials) for k, v in denied.items()},
            "backward_route_on_same_answers_pass": ci(rg_pass, trials),
            "note": "honest self-R check passed every one of these answers"}


def case_L5(rng, n=8, trials=2000, tau=1e-10):
    worst_ratio = 0.0
    unsound = {name: 0 for name, _, _ in ROUTES}
    applicable = {name: 0 for name, _, _ in ROUTES}
    for _ in range(trials):
        A = rng.standard_normal((n, n))
        b = rng.standard_normal(n)
        x = np.linalg.solve(A, b) + worst_direction(A, tau)
        te = C.exact_forward_error_inf(A, b, x)
        for name, mod, m in ROUTES:
            e = mod.check(A, b, x, m)            # lu=None: the verifier factors A itself
            if e.kind != "abs":
                continue
            applicable[name] += 1
            e2 = mod.check(A, b, x, m, claim={"sense": "forward", "eps": e.eps, "derivation": "modelled"})
            assert e2.verdict == "pass"          # a claim at exactly the established bound passes
            if te > C.Fraction(e.eps):
                unsound[name] += 1
            worst_ratio = max(worst_ratio, float(te / C.Fraction(e.eps)))
    return {name: {"unsound_pass_at_claim_equal_bound": ci(unsound[name], applicable[name])}
            for name, _, _ in ROUTES} | {"max_true_error_over_bound": worst_ratio,
                                         "distribution": "n = 8, entries iid N(0,1), x in A^-1's worst direction, "
                                                         "residual 1e-10"}


def main():
    rng = np.random.default_rng(SEED)
    rep = {"provenance": C.provenance(), "seed": SEED}
    rep["L1_identity_scaled_LU"] = case_L1(rng)
    rep["L2_plausible_LU"], first = case_L2(rng)
    rep["L3_contract"] = case_L3(first)
    rep["L4_denial"] = case_L4(rng)
    rep["L5_self_factored_adaptive_x"] = case_L5(rng)
    print(json.dumps(rep, indent=1, default=float))


if __name__ == "__main__":
    main()
