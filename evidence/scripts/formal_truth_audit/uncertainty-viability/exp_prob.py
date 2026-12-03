"""E7: a probabilistic pipeline under R-SELECT and the launch-time ledger
(eca.spec.adaptive draft.2, Rules A-1, A-2, A-6), and the cost of D-formal-29.

Part A  The delta budget. A requirement rho leaves A = 1 - rho - delta_fault -
        delta_defect for selection. With S stages, at most K_max launched
        attempts per stage and the uniform spending schedule
        (adaptive_lib.spending_uniform), each launched attempt is charged
        A/(S K_max). An n-element output needs a joint bound (Definition 8.5),
        so with per-element bounds (scope each) C7b leaves A/(n S K_max) per
        element. The epsilon multiplier k (eps = mu + k sigma) is then:
          C9a Chebyshev (family any; keeps the input's derivation, e.g. measured):
              k = 1/sqrt(delta_elem)
          C9b Gaussian (capped at modelled by Rule 4.1): least k in 1..8 with
              E_k <= delta_elem; inapplicable below E_8 = 1.24e-15.
        delta_fault = delta_defect = 0 is used, the best case for the pipeline
        (both need cited evidence, and a positive value only shrinks A).
Part B  Monte Carlo of the pipeline with adaptive_lib.Ledger charged at launch:
        analog stages y_s = W_s y_{s-1} + noise, detected faults (crash/reject)
        with probability p_f per attempt, retries until a clean return or the
        ledger is exhausted. Bound per stage: R-MATVEC on the inherited eps
        (|W| eps, W exact) plus the noise term k sigma (R-PROB adds deltas).
        Reported: actual P(commit and final error > eps) with a Clopper-Pearson
        bound, the ledger at commit, the final relative eps, P(no commit).
Part C  D-formal-29 and the moments route:
        C1 averaging r readings across values: Minkowski (no licence) vs RSS
           (licensed, capped modelled/measured), and the truth.
        C2 deep analog chain: the exact covariance of the error vs R-MOMENTS,
           with and without every licence. R-MOMENTS outputs corr = any, so
           after the first linear map only Minkowski applies, licence or not.
        C3 R-PROB-IND vs the union bound (R-PROB): the second-order gain.
        C4 wp1's example 4 packaged as ONE value with corr = independent
           (within-value; no licence, no cap) vs as separate values (the
           licence refuses): the same physical readings, a different verdict.

Run: python3 exp_prob.py
"""
from __future__ import annotations

import json
import math
from fractions import Fraction

import numpy as np

import common as C

R = C.R
AL = C.AL


def k_cheb(delta_elem):
    return 1.0 / math.sqrt(delta_elem)


def k_gauss(delta_elem):
    for k in range(1, 9):
        if R.ERFC_K_SQRT2_UP[k] <= delta_elem:
            return k
    return math.inf  # below E_8: C9b's table ends, the rule is inapplicable


def part_a():
    rows = []
    for A in (1e-2, 1e-3, 1e-6):
        for n in (1, 64, 1024, 10**6):
            for S in (1, 10, 100):
                for K in (1, 5, 20):
                    sched = AL.spending_uniform(A, S * K)
                    d_att = sched(1)
                    d_elem = d_att / n
                    kc, kg = k_cheb(d_elem), k_gauss(d_elem)
                    rows.append({"A": A, "n": n, "S": S, "K_max": K, "delta_attempt": d_att, "delta_elem": d_elem,
                                 "k_chebyshev": kc, "k_gauss": kg, "ratio": kc / kg if math.isfinite(kg) else math.inf,
                                 "max_sigma_rel_informative_cheb": 1.0 / kc,
                                 "max_sigma_rel_informative_gauss": 1.0 / kg if math.isfinite(kg) else 0.0,
                                 "rule_of_three_samples_for_measured_delta_elem": 3.0 / d_elem})
    return rows


def part_b(trials=20000, seed=71):
    rng = np.random.default_rng(seed)
    n = 16
    out = []
    for S in (1, 3, 10):
        Ws = [C.Engine("binary64").rnd(np.linalg.qr(rng.standard_normal((n, n)))[0]) for _ in range(S)]
        absW = [np.abs(W) for W in Ws]
        for route in ("cheb", "gauss"):
            for sigma in (1e-3,):
                for p_f in (0.0, 0.3):
                    K_max, A = 5, Fraction(1, 1000)
                    d_att = A / (S * K_max)
                    k = k_cheb(float(d_att) / n) if route == "cheb" else k_gauss(float(d_att) / n)
                    # deterministic eps after the pipeline (same for every trial): R-MATVEC with exact W
                    eps = np.zeros(n)
                    for s in range(S):
                        eps = C.add_up(C.matvec_up(absW[s], eps), C.mul_up(k, sigma))
                    fails = commits = aborts = 0
                    spent_at_commit = []
                    x0 = rng.standard_normal(n)
                    ytrue = x0.copy()
                    for W in Ws:
                        ytrue = W @ ytrue
                    for t in range(trials):
                        led = AL.Ledger(cap=A)
                        y = x0.copy()
                        ok = True
                        for s in range(S):
                            done = False
                            while not done:
                                if not led.fits(d_att):
                                    ok = False
                                    break
                                led.charge(d_att, label=f"stage{s}", form="conditional")  # at launch
                                if rng.random() < p_f:   # detected fault: crash, timeout or check reject
                                    continue
                                y = Ws[s] @ y + sigma * rng.standard_normal(n)
                                done = True
                            if not ok:
                                break
                        if not ok:
                            aborts += 1
                            continue
                        commits += 1
                        spent_at_commit.append(float(led.spent))
                        if np.any(np.abs(y - ytrue) > eps):
                            fails += 1
                    # exact law of the final error given a commit: Gaussian, covariance sigma^2 sum_s P P^T
                    cov = np.zeros((n, n))
                    for W in Ws:
                        cov = W @ cov @ W.T + sigma ** 2 * np.eye(n)
                    sd = np.sqrt(np.diag(cov))
                    p_wrong_union = float(sum(math.erfc(float(e) / (float(v) * math.sqrt(2))) for e, v in zip(eps, sd)))
                    out.append({"S": S, "route": route, "sigma": sigma, "p_fault": p_f, "K_max": K_max, "A": float(A),
                                "P_wrong_given_commit_exact_union_upper": p_wrong_union,
                                "k": k, "final_eps_rel": float(eps.max() / np.abs(ytrue).max()),
                                "true_sd_rel": sigma * math.sqrt(S) / float(np.abs(ytrue).max()),
                                "trials": trials, "commits": commits, "aborts": aborts,
                                "P_commit_and_wrong": fails / trials,
                                "P_commit_and_wrong_CP95_upper": C.cp_upper(fails, trials),
                                "ledger_at_commit_median": float(np.median(spent_at_commit)) if spent_at_commit else None,
                                "ledger_cap": float(A)})
    return out


def part_c():
    res = {}
    # C1: averaging r readings, each sd sigma = 1, mean 0
    c1 = []
    for r in (1, 4, 16, 100, 10**4):
        c = [1.0 / r] * r
        mink = R.r_moments(c, [0.0] * r, [1.0] * r)["sigma"]
        srcs = [frozenset({f"bank-{i}"}) for i in range(r)]
        lic = R.independence_licence(srcs, R.NoiseModel("separate banks, measured jointly", "measured", ("log-1",)))
        rss = R.r_moments(c, [0.0] * r, [1.0] * r, uncorrelated="disjoint-src", licence=lic)
        c1.append({"r": r, "minkowski_sd_no_licence": mink, "rss_sd_licensed": rss["sigma"],
                   "licensed_cap": rss["derivation_cap"], "true_sd_if_independent": 1 / math.sqrt(r),
                   "true_sd_if_common_mode_rho_0.1": math.sqrt(1 / r + 0.1 * (1 - 1 / r)),
                   "cost_of_no_licence": mink / rss["sigma"]})
    res["C1_averaging"] = c1

    # C2: deep analog chain, exact covariance vs R-MOMENTS
    rng = np.random.default_rng(72)
    c2 = []
    for n in (16, 64):
        Ws = [np.linalg.qr(rng.standard_normal((n, n)))[0] for _ in range(20)]
        sigma = 1.0
        Sig = np.zeros((n, n))
        mink = np.zeros(n)          # no licence anywhere: Minkowski everywhere
        lic = np.zeros(n)           # every licence granted: RSS where R-MOMENTS allows it
        for l, W in enumerate(Ws, start=1):
            Sig = W @ Sig @ W.T + sigma ** 2 * np.eye(n)
            mink = np.abs(W) @ mink + sigma
            if l == 1:
                lic = np.full(n, sigma)  # the first layer's noise: corr = independent within the value
            elif l == 2:
                # inputs corr = independent (layer-1 noise only): within-value RSS; local noise RSS (modelled)
                lic = np.sqrt((W ** 2) @ (lic ** 2) + sigma ** 2)
            else:
                # inputs carry corr = any (R-MOMENTS output): Minkowski for the inherited part; RSS with local
                lic = np.sqrt((np.abs(W) @ lic) ** 2 + sigma ** 2)
            true_sd = np.sqrt(np.diag(Sig))
            if l in (1, 2, 3, 5, 10, 20):
                c2.append({"n": n, "layer": l, "true_sd_median": float(np.median(true_sd)),
                           "minkowski_sd_median": float(np.median(mink)), "licensed_sd_median": float(np.median(lic)),
                           "minkowski_over_true": float(np.median(mink / true_sd)),
                           "licensed_over_true": float(np.median(lic / true_sd))})
    res["C2_deep_analog_chain"] = c2

    # C3: R-PROB-IND vs R-PROB
    c3 = []
    for m, d in ((2, 0.01), (50, 2e-5), (1000, 1e-6), (20, 0.0025)):
        u = R.r_prob_delta([d] * m)
        ind = R.r_prob_ind_delta([d] * m)
        c3.append({"m": m, "delta_each": d, "union": u, "independent": ind, "relative_gain": (u - ind) / u})
    res["C3_prob_ind_gain"] = c3

    # C4: example 4 packaged two ways (wp1 proposal 3.8; spec Rule 6.4 paragraph)
    r = 100
    rho = Fraction(1, 10)
    true_var = Fraction(1, r) + rho * (1 - Fraction(1, r))   # Var(mean) with unit variances, pairwise corr rho
    one_value = R.r_moments([1.0 / r] * r, [0.0] * r, [1.0] * r, uncorrelated="within-value")
    try:
        R.independence_licence([frozenset({"bank-7"})] * r,
                               R.NoiseModel("readings of one bank, measured", "measured", ("log-1",)))
        separate = "licensed"
    except R.Inapplicable as e:
        separate = f"refused: {e}"
    res["C4_example4_packaging"] = {
        "true_sd_exact": f"sqrt({true_var}) = {math.sqrt(true_var):.6f}",
        "as_one_value_corr_independent": {"sigma": one_value["sigma"], "derivation_cap": one_value["derivation_cap"],
                                          "understates_truth_by": math.sqrt(true_var) / one_value["sigma"]},
        "as_separate_values": separate,
        "minkowski_default": R.r_moments([1.0 / r] * r, [0.0] * r, [1.0] * r)["sigma"],
    }
    # the exact check on a finite probability space: 4 readings, common-mode +-1 shared with prob,
    # independent +-1 each; packaged as one value with corr=independent the rule's sd is below the truth
    return res


def main():
    a = part_a()
    print("Part A: epsilon multiplier k (eps = k sigma) per stage, uniform schedule, C7b over n elements")
    print(f"{'A':>6s} {'n':>8s} {'S':>4s} {'K':>3s} {'delta/elem':>10s} {'k_cheb':>9s} {'k_gauss':>7s} {'ratio':>6s} "
          f"{'sigma_rel max (cheb)':>20s} {'samples to measure delta_elem':>28s}")
    for r in a:
        if r["K_max"] in (1, 5) and r["S"] in (1, 10):
            print(f"{r['A']:6.0e} {r['n']:8d} {r['S']:4d} {r['K_max']:3d} {r['delta_elem']:10.1e} {r['k_chebyshev']:9.1f} "
                  f"{r['k_gauss']:7} {r['ratio']:6.1f} {r['max_sigma_rel_informative_cheb']:20.1e} "
                  f"{r['rule_of_three_samples_for_measured_delta_elem']:28.1e}")
    b = part_b()
    print("\nPart B: Monte Carlo pipeline (n = 16, orthogonal stages, sigma = 1e-3, K_max = 5, A = 1e-3, ledger charged at launch)")
    for r in b:
        print(f"  S={r['S']:3d} route={r['route']:5s} p_fault={r['p_fault']:.1f} k={r['k']:.1f} final eps rel={r['final_eps_rel']:.2e} "
              f"(true sd rel {r['true_sd_rel']:.1e}) commits={r['commits']} aborts={r['aborts']} "
              f"P(commit & wrong)={r['P_commit_and_wrong']:.4f} (CP95 upper {r['P_commit_and_wrong_CP95_upper']:.1e}) "
              f"ledger at commit median={r['ledger_at_commit_median']} exact P(wrong|commit) <= {r['P_wrong_given_commit_exact_union_upper']:.1e}")
    c = part_c()
    print("\nPart C1: averaging r readings (sd 1 each)")
    for r in c["C1_averaging"]:
        print(f"  r={r['r']:6d} Minkowski (no licence)={r['minkowski_sd_no_licence']:.4f} licensed RSS={r['rss_sd_licensed']:.4f} "
              f"(cap {r['licensed_cap']}) truth if independent={r['true_sd_if_independent']:.4f} "
              f"truth if common-mode 0.1={r['true_sd_if_common_mode_rho_0.1']:.4f} cost of no licence x{r['cost_of_no_licence']:.1f}")
    print("Part C2: deep analog chain, orthogonal W, fresh noise sd 1 per layer (median over elements);"
          " 'Minkowski' = no independence used anywhere (derivation kept); 'all licences' = every independence"
          " the spec allows (within-value RSS, licensed cross-value and local RSS; capped modelled)")
    for r in c["C2_deep_analog_chain"]:
        print(f"  n={r['n']:3d} layer={r['layer']:3d} true sd={r['true_sd_median']:.2f} Minkowski={r['minkowski_sd_median']:.3e} "
              f"(x{r['minkowski_over_true']:.1e}) all licences={r['licensed_sd_median']:.3e} (x{r['licensed_over_true']:.1e})")
    print("Part C3: R-PROB-IND vs union bound")
    for r in c["C3_prob_ind_gain"]:
        print(f"  m={r['m']} delta={r['delta_each']} union={r['union']:.6e} independent={r['independent']:.6e} relative gain={r['relative_gain']:.2e}")
    print("Part C4: wp1 example 4 (100 readings of one bank, pairwise corr 1/10)")
    print("  ", json.dumps(c["C4_example4_packaging"], default=str))
    with open("results/prob.json", "w") as f:
        json.dump({"A": a, "B": b, "C": c}, f, indent=1, default=str)


if __name__ == "__main__":
    main()
