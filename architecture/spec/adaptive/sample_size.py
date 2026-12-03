#!/usr/bin/env python3
"""Gate 1 sampling-plan tables for eca.spec.adaptive 1.0.0-draft.1 (revised 2026-12-02), section 4 (D-formal-26, D-formal-27, D-formal-25).

Everything is computed exactly (rational arithmetic) or by exact dynamic programming over (n, S);
nothing here is a simulation. Severity classes are PROPOSED (D-formal-26 open point: the owner confirms).

Usage:
  python3 -I sample_size.py                    # writes sample_size.json next to this file
  python3 -I sample_size.py --markdown         # also prints the tables quoted in the spec
  python3 -I sample_size.py --json OUT.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from fractions import Fraction as F

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import adaptive_lib as L  # noqa: E402

# PROPOSED severity classes (section 4.1). The owner confirms or replaces them (D-formal-26).
CLASSES = [
    dict(id="A", name="critical: corrupted output externalized, or a safety gate bypassed",
         p_max=F(1, 100), conf=F(99, 100)),
    dict(id="B", name="major: failed recovery, contained (clean HALT, reboot, stronger verdict than expected)",
         p_max=F(1, 20), conf=F(95, 100)),
    dict(id="C", name="minor: recovered, outside the performance envelope",
         p_max=F(1, 10), conf=F(90, 100)),
]
CAP_FACTOR = 10          # sequential plans: N_max = CAP_FACTOR * n0 of the class
POWER = 0.9


def frac_str(x: F) -> str:
    return f"{float(x):g}"


def t1_zero_failure_grid():
    rows = []
    for pm in [F(1, 1000), F(1, 500), F(1, 200), F(1, 100), F(1, 50), F(1, 20), F(1, 10)]:
        row = {"p_max": float(pm)}
        for conf in [F(90, 100), F(95, 100), F(99, 100)]:
            row[f"conf_{float(conf):g}"] = L.zero_failure_n(pm, 1 - conf)
        rows.append(row)
    return rows


def t2_f_failure_plans(cls):
    pm, alpha = cls["p_max"], 1 - cls["conf"]
    rows = []
    for f in range(0, 6):
        n = L.f_failure_n(f, pm, alpha)
        oc = {f"pass_at_{r}": L.binom_cdf(f, n, float(pm) * r) for r in (0.1, 0.25, 0.5, 1.0)}
        rows.append(dict(f=f, n=n, ucb_if_f_failures=L.cp_upper(f, n, float(alpha)), **oc))
    return rows


def t3_power_plans(cls):
    pm, alpha = cls["p_max"], 1 - cls["conf"]
    rows = []
    for r in (0.1, 0.2, 1.0 / 3.0):
        n, f, pw = L.power_plan(float(pm) * r, pm, alpha, POWER)
        rows.append(dict(p_true=float(pm) * r, n=n, f=f, power=pw))
    return rows


def seq_designs(cls, ncap):
    pm, alpha = float(cls["p_max"]), float(1 - cls["conf"])
    met = L.OneSidedMixture(pm, "below")
    un = L.OneSidedMixture(pm, "above")
    a_z, b_z = L.thresholds(met, un, alpha, ncap)
    # CS-T design: beta-binomial prior Beta(1/2, 1/(2 p_max)); MET when the CS lies below p_max,
    # UNMET when it lies above. Thresholds from log M_n(p_max) >= log(1/alpha).
    cs = L.BetaBinomialCS(0.5, 0.5 / pm, alpha)
    c = math.log(1.0 / alpha)
    a_c = np.full(ncap + 1, -1, dtype=np.int64)
    b_c = np.full(ncap + 1, 0, dtype=np.int64)
    cur_a = -1
    cur_b = 1
    for n in range(0, ncap + 1):
        if n == 0:
            b_c[0] = 1
            continue
        while cur_a + 1 < n * pm and cs.log_m(n, cur_a + 1, pm) >= c:
            cur_a += 1
        while cur_a >= 0 and not (cur_a < n * pm and cs.log_m(n, cur_a, pm) >= c):
            cur_a -= 1
        a_c[n] = cur_a
        cur_b = max(cur_b, cur_a + 1, int(math.floor(n * pm)) + 1)
        while cur_b - 1 > max(cur_a, n * pm) and cs.log_m(n, cur_b - 1, pm) >= c:
            cur_b -= 1
        while cur_b <= n and cs.log_m(n, cur_b, pm) < c:
            cur_b += 1
        b_c[n] = cur_b
    return {"SEQ-Z": (a_z, b_z), "CS-T": (a_c, b_c)}


def naive_thresholds(cls, ncap):
    """Naive repeated Clopper-Pearson: MET at the first n with CP upper(S_n, n) <= p_max,
    i.e. P_{p_max}(X <= S_n) <= alpha (largest such S_n is the acceptance number at n)."""
    pm, alpha = float(cls["p_max"]), float(1 - cls["conf"])
    a = np.full(ncap + 1, -1, dtype=np.int64)
    cur = -1
    for n in range(1, ncap + 1):
        while cur + 1 < n and L.binom_cdf(cur + 1, n, pm) <= alpha:
            cur += 1
        a[n] = cur
    return a


def t4_sequential(cls):
    pm = float(cls["p_max"])
    n0 = L.zero_failure_n(cls["p_max"], 1 - cls["conf"])
    ncap = CAP_FACTOR * n0
    designs = seq_designs(cls, ncap)
    out = {"n0": n0, "N_max": ncap, "designs": {}}
    for name, (a, b) in designs.items():
        first = int(np.argmax(a >= 0)) if (a >= 0).any() else None
        rows = []
        for r in (0.0, 0.1, 1.0 / 3.0, 1.0, 2.0):
            res = L.sequential_dp(a, b, pm * r, ncap)
            rows.append(res.as_dict())
        out["designs"][name] = {"first_possible_MET_n": first, "rows": rows,
                                "false_MET_ignoring_UNMET_stop": L.first_crossing_prob(a, pm, ncap)}
    a_n = naive_thresholds(cls, ncap)
    out["naive_repeated_CP_false_MET_at_p_max"] = {
        str(k): L.first_crossing_prob(a_n, pm, k) for k in sorted({n0, 2 * n0, 4 * n0, ncap})}
    return out


def t5_cs_vs_cp(cls):
    pm, alpha = cls["p_max"], 1 - cls["conf"]
    n0 = L.zero_failure_n(pm, alpha)
    cst = L.BetaBinomialCS(0.5, 0.5 / float(pm), float(alpha))
    csu = L.BetaBinomialCS(1.0, 1.0, float(alpha))
    return dict(n0=n0, cp_upper_one_sided=L.cp_upper(0, n0, float(alpha)),
                cs_t_upper=cst.interval(n0, 0)[1], cs_u_upper=csu.interval(n0, 0)[1])


RESUBMISSION_RULES = [("R=1", F(1)), ("alpha/2^i, i=1", F(1, 2))]   # (rule, share of alpha on submission 1)


def t6_case_plan():
    """Proposed per-case plan: n(c) = n0 of class A at the first submission's alpha; classes B and C judged at the
    same n. Two re-submission rules, one of which the pre-registered record fixes (section 4.5):
    R = 1 (no re-submission ever: the full alpha), or alpha_i = alpha/2^i (submission 1 at alpha/2)."""
    A = CLASSES[0]
    rows = []
    for rule, share in RESUBMISSION_RULES:
        n = L.zero_failure_n(A["p_max"], (1 - A["conf"]) * share)
        for cls in CLASSES:
            pm, alpha = cls["p_max"], (1 - cls["conf"]) * share
            f = L.acceptance_number(n, pm, alpha)
            rows.append(dict(rule=rule, alpha=float(alpha), cls=cls["id"], p_max=float(pm), conf=float(cls["conf"]),
                             n=n, f=f,
                             exact_false_pass_at_p_max=float(L.binom_cdf_exact(f, n, pm)) if f >= 0 else 0.0,
                             pass_at_p_max_over_10=L.binom_cdf(f, n, float(pm) / 10) if f >= 0 else 0.0,
                             pass_at_p_max_over_4=L.binom_cdf(f, n, float(pm) / 4) if f >= 0 else 0.0,
                             pass_at_p_max_over_2=L.binom_cdf(f, n, float(pm) / 2) if f >= 0 else 0.0))
    return rows


def t7_resubmission():
    A = CLASSES[0]
    pm, alpha = A["p_max"], 1 - A["conf"]
    n0 = L.zero_failure_n(pm, alpha)
    q = float((1 - pm) ** n0)  # pass probability of one campaign at p = p_max
    naive = {str(r): 1 - (1 - q) ** r for r in (1, 2, 3, 5, 10)}
    spend = []
    total = F(0)
    for i in range(1, 5):
        ai = alpha / 2 ** i
        total += ai
        spend.append(dict(submission=i, alpha_i=float(ai), n0_i=L.zero_failure_n(pm, ai),
                          alpha_spent_so_far=float(total)))
    return dict(cls="A", n0=n0, single_campaign_false_pass=q, naive_resubmission_false_pass=naive,
                spending_alpha_i_eq_alpha_over_2_pow_i=spend)


def t8_design_effect():
    """Correlated runs. Exact plan: n0 independent clusters (host, day, batch), ONE run in each, judged by the
    zero-failure rule; valid under any dependence within clusters, provided clusters are independent, for the
    run-level rate averaged over the cluster population. Modelled plan (planning only): n0 * DEFF runs."""
    rows = []
    for cls in CLASSES:
        n0 = L.zero_failure_n(cls["p_max"], 1 - cls["conf"])
        pm = float(cls["p_max"])
        for m in (5, 20):
            for rho in (0.0, 0.01, 0.05, 0.2):
                deff = 1 + (m - 1) * rho
                rows.append(dict(cls=cls["id"], n0=n0, m=m, icc=rho, deff=deff,
                                 n_runs_modelled=math.ceil(n0 * deff),
                                 clusters_exact=n0, runs_exact=n0,
                                 exact_pass_at_p_max_over_10=(1 - pm / 10) ** n0,
                                 exact_pass_at_p_max_over_4=(1 - pm / 4) ** n0))
    return rows


def t8b_all_runs_clean():
    """Why the exact plan takes one run per cluster: requiring all n0*m runs clean (n0 clusters of m) is valid but
    has almost no power. P(pass) with independent runs (rho = 0) at a true rate p."""
    rows = []
    for cls in CLASSES:
        n0 = L.zero_failure_n(cls["p_max"], 1 - cls["conf"])
        pm = float(cls["p_max"])
        for m in (1, 5, 20):
            rows.append(dict(cls=cls["id"], n0=n0, m=m, runs=n0 * m,
                             pass_at_p_max_over_10=(1 - pm / 10) ** (n0 * m),
                             pass_at_p_max_over_4=(1 - pm / 4) ** (n0 * m)))
    return rows


def max_half_width(n, conf):
    return max((lambda lo_hi: (lo_hi[1] - lo_hi[0]) / 2)(L.cp_interval(x, n, conf)) for x in range(n + 1))


def t9_detection_campaign():
    rows = []
    for h in (0.10, 0.05, 0.03):
        # max half-width is attained near x = n/2; search n by doubling then bisection
        lo, hi = 1, 2
        while max_half_width_near_half(hi) > h:
            lo, hi = hi, hi * 2
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if max_half_width_near_half(mid) > h:
                lo = mid
            else:
                hi = mid
        n = hi
        rows.append(dict(target_half_width=h, n_N=n, worst_half_width=max_half_width_near_half(n),
                         one_sided_lcb95_all_detected=L.cp_lower(n, n, 0.05),
                         two_sided95_half_detected=L.cp_interval(n // 2, n, 0.95)))
    return rows


def max_half_width_near_half(n, conf=0.95):
    xs = range(max(0, n // 2 - 2), min(n, n // 2 + 2) + 1)
    return max((L.cp_interval(x, n, conf)[1] - L.cp_interval(x, n, conf)[0]) / 2 for x in xs)


def t10_flakiness():
    rows = []
    for f in (0.01, 0.05, 0.10, 0.20):
        k = math.ceil(math.log(0.05) / math.log1p(-f))
        rows.append(dict(flaky_rate=f, replays_for_95pct_detection=k))
    return rows


def compute():
    out = dict(classes=[dict(id=c["id"], name=c["name"], p_max=float(c["p_max"]), conf=float(c["conf"]),
                             n0=L.zero_failure_n(c["p_max"], 1 - c["conf"])) for c in CLASSES],
               cap_factor=CAP_FACTOR, power=POWER)
    out["T1_zero_failure"] = t1_zero_failure_grid()
    out["T2_f_failure"] = {c["id"]: t2_f_failure_plans(c) for c in CLASSES}
    out["T3_power"] = {c["id"]: t3_power_plans(c) for c in CLASSES}
    out["T4_sequential"] = {c["id"]: t4_sequential(c) for c in CLASSES}
    out["T5_cs_vs_cp"] = {c["id"]: t5_cs_vs_cp(c) for c in CLASSES}
    out["T6_case_plan"] = t6_case_plan()
    out["T7_resubmission"] = t7_resubmission()
    out["T8_design_effect"] = t8_design_effect()
    out["T8b_all_runs_clean"] = t8b_all_runs_clean()
    out["T9_detection"] = t9_detection_campaign()
    out["T10_flakiness"] = t10_flakiness()
    return out


def g(x, d=4):
    if x is None:
        return "-"
    if isinstance(x, (int, np.integer)):
        return str(int(x))
    if x != 0 and abs(x) < 10 ** -d:
        return f"{x:.2e}"
    return f"{x:.{d}f}".rstrip("0").rstrip(".") if isinstance(x, float) else str(x)


def markdown(out):
    lines = []
    lines.append("**T1. Zero-failure runs n0 = ⌈ln α / ln(1 − p_max)⌉ (exact)**\n")
    lines.append("| p_max | 90% | 95% | 99% |\n|---|---|---|---|")
    for r in out["T1_zero_failure"]:
        lines.append(f"| {g(r['p_max'])} | {r['conf_0.9']} | {r['conf_0.95']} | {r['conf_0.99']} |")
    for c in out["classes"]:
        cid = c["id"]
        lines.append(f"\n**T2-{cid}. f-failure plans, class {cid} (p_max = {g(c['p_max'])}, confidence {g(c['conf'])}):"
                     " n is the smallest with P(Bin(n, p_max) ≤ f) ≤ α; pass iff at most f failures**\n")
        lines.append("| f | n | P(pass) at p_max/10 | at p_max/4 | at p_max/2 | at p_max |\n|---|---|---|---|---|---|")
        for r in out["T2_f_failure"][cid]:
            lines.append(f"| {r['f']} | {r['n']} | {g(r['pass_at_0.1'])} | {g(r['pass_at_0.25'])} | "
                         f"{g(r['pass_at_0.5'])} | {g(r['pass_at_1.0'])} |")
    lines.append(f"\n**T3. Smallest fixed n (and acceptance number f) with P(pass) ≥ {out['power']} at a true rate p**\n")
    lines.append("| class | p | n | f | P(pass) |\n|---|---|---|---|---|")
    for c in out["classes"]:
        for r in out["T3_power"][c["id"]]:
            lines.append(f"| {c['id']} | {g(r['p_true'], 5)} | {r['n']} | {r['f']} | {g(r['power'])} |")
    lines.append(f"\n**T4. Sequential plans, checked after every run, cap N_max = {out['cap_factor']}·n0 (exact DP)**\n")
    lines.append("| class | design | first possible MET | p | P(MET) | P(UNMET) | P(INCONCLUSIVE) | E[runs] | median | 90th pct |\n"
                 "|---|---|---|---|---|---|---|---|---|---|")
    for c in out["classes"]:
        s = out["T4_sequential"][c["id"]]
        for name, d in s["designs"].items():
            for r in d["rows"]:
                lines.append(f"| {c['id']} | {name} | {d['first_possible_MET_n']} | {g(r['p'], 5)} | {g(r['p_met'])} | "
                             f"{g(r['p_unmet'])} | {g(r['p_undecided'])} | {g(r['e_tau_capped'], 1)} | "
                             f"{r['median'] if r['median'] else '>N_max'} | {r['q90'] if r['q90'] else '>N_max'} |")
    lines.append("\n**T4b. False-MET probability at p = p_max: valid sequential tests against naive repeated Clopper–Pearson (exact DP)**\n")
    lines.append("| class | α | SEQ-Z by N_max | CS-T by N_max | naive CP, looks up to n0 | 2·n0 | 4·n0 | N_max |\n|---|---|---|---|---|---|---|---|")
    for c in out["classes"]:
        s = out["T4_sequential"][c["id"]]
        nv = s["naive_repeated_CP_false_MET_at_p_max"]
        ks = sorted(nv, key=int)
        lines.append(f"| {c['id']} | {g(1 - c['conf'])} | {g(s['designs']['SEQ-Z']['false_MET_ignoring_UNMET_stop'])} | "
                     f"{g(s['designs']['CS-T']['false_MET_ignoring_UNMET_stop'])} | " + " | ".join(g(nv[k]) for k in ks) + " |")
    lines.append("\n**T5. Upper bound after n0 failure-free runs**\n")
    lines.append("| class | n0 | Clopper–Pearson (fixed n) | CS-T, Beta(1/2, 1/(2 p_max)) | CS-U, Beta(1, 1) |\n|---|---|---|---|---|")
    for c in out["classes"]:
        r = out["T5_cs_vs_cp"][c["id"]]
        lines.append(f"| {c['id']} | {r['n0']} | {g(r['cp_upper_one_sided'])} | {g(r['cs_t_upper'])} | {g(r['cs_u_upper'])} |")
    lines.append("\n**T6. Proposed per-case plan: n(c) = n0 of class A at the first submission's α, every class judged on the same runs. "
                 "The pre-registered record fixes the re-submission rule (§4.5): R = 1 (never re-submitted) tests at α; "
                 "α_i = α/2^i tests submission 1 at α/2**\n")
    lines.append("| re-submission rule | class | p_max | α of submission 1 | n | pass iff failures ≤ f | exact P(pass) at p_max | P(pass) at p_max/10 | at p_max/4 | at p_max/2 |\n|---|---|---|---|---|---|---|---|---|---|")
    for r in out["T6_case_plan"]:
        lines.append(f"| {r['rule']} | {r['cls']} | {g(r['p_max'])} | {g(r['alpha'], 5)} | {r['n']} | {r['f']} | {g(r['exact_false_pass_at_p_max'])} | "
                     f"{g(r['pass_at_p_max_over_10'])} | {g(r['pass_at_p_max_over_4'])} | {g(r['pass_at_p_max_over_2'])} |")
    r7 = out["T7_resubmission"]
    lines.append(f"\n**T7. Re-submission, class A (n0 = {r7['n0']}): one campaign passes a system at p = p_max with probability "
                 f"{g(r7['single_campaign_false_pass'])}**\n")
    lines.append("| re-submissions r of an unchanged system | 1 | 2 | 3 | 5 | 10 |\n|---|---|---|---|---|---|")
    lines.append("| P(some campaign passes) at p = p_max | " + " | ".join(g(r7['naive_resubmission_false_pass'][k]) for k in ("1", "2", "3", "5", "10")) + " |")
    lines.append("\n| submission i | α_i = α/2^i | n0 at α_i | α spent so far |\n|---|---|---|---|")
    for r in r7["spending_alpha_i_eq_alpha_over_2_pow_i"]:
        lines.append(f"| {r['submission']} | {g(r['alpha_i'], 5)} | {r['n0_i']} | {g(r['alpha_spent_so_far'], 5)} |")
    lines.append("\n**T8. Correlated runs: clusters (host, day, batch) of m runs with intra-cluster correlation ρ. Exact plan: n0 independent clusters, one run in each**\n")
    lines.append("| class | n0 | m | ρ | design effect 1+(m−1)ρ | runs, modelled (n0·DEFF) | exact plan: clusters (one run each) | exact plan P(pass) at p_max/10 | at p_max/4 |\n|---|---|---|---|---|---|---|---|---|")
    for r in out["T8_design_effect"]:
        lines.append(f"| {r['cls']} | {r['n0']} | {r['m']} | {g(r['icc'])} | {g(r['deff'])} | {r['n_runs_modelled']} | {r['clusters_exact']} | "
                     f"{g(r['exact_pass_at_p_max_over_10'])} | {g(r['exact_pass_at_p_max_over_4'])} |")
    lines.append("\n**T8b. Not used: n0 clusters of m runs, every run required clean. Valid, but P(pass) with independent runs (ρ = 0) collapses**\n")
    lines.append("| class | n0 | m | runs | P(pass) at p_max/10 | at p_max/4 |\n|---|---|---|---|---|---|")
    for r in out["T8b_all_runs_clean"]:
        lines.append(f"| {r['cls']} | {r['n0']} | {r['m']} | {r['runs']} | {g(r['pass_at_p_max_over_10'])} | {g(r['pass_at_p_max_over_4'])} |")
    lines.append("\n**T9. Non-trapping detection campaign (D-formal-25, reported not gated): n_N for a two-sided 95% Clopper–Pearson half-width**\n")
    lines.append("| target half-width | n_N | worst half-width | one-sided 95% lower bound if all detected | 95% interval if half detected |\n|---|---|---|---|---|")
    for r in out["T9_detection"]:
        lo, hi = r["two_sided95_half_detected"]
        lines.append(f"| {g(r['target_half_width'])} | {r['n_N']} | {g(r['worst_half_width'])} | {g(r['one_sided_lcb95_all_detected'])} | [{g(lo)}, {g(hi)}] |")
    lines.append("\n**T10. Replays of one seed needed to see a flaky outcome with probability 0.95**\n")
    lines.append("| flaky rate | replays |\n|---|---|")
    for r in out["T10_flakiness"]:
        lines.append(f"| {g(r['flaky_rate'])} | {r['replays_for_95pct_detection']} |")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=os.path.join(HERE, "sample_size.json"))
    ap.add_argument("--markdown", action="store_true")
    args = ap.parse_args(argv)
    out = compute()
    with open(args.json, "w") as f:
        json.dump(out, f, indent=1, default=float)
    if args.markdown:
        print(markdown(out))
    else:
        print(json.dumps(out["classes"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
