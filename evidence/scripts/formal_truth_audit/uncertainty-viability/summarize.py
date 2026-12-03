"""Summarize results/*.json into results/SUMMARY.txt: tables with ranges over
seeds, fitted growth rates, and soundness tallies with one-sided 95%
Clopper-Pearson bounds. Run after the experiments: python3 summarize.py"""
from __future__ import annotations

import glob
import json
import math
import os
from collections import defaultdict

import numpy as np

import common as C

OUT = []


def p(s=""):
    OUT.append(s)
    print(s)


def rng(vals, fmt="{:.1e}"):
    v = [x for x in vals if x is not None and not (isinstance(x, float) and math.isnan(x))]
    if not v:
        return "-"
    lo, hi = min(v), max(v)
    if lo == hi:
        return fmt.format(lo)
    return fmt.format(lo) + ".." + fmt.format(hi)


def irange(vals):
    v = [x for x in vals]
    if any(x is None for x in v):
        none = sum(x is None for x in v)
        v = [x for x in v if x is not None]
        return (f"{min(v)}..{max(v)}" if v else "") + (f" ({none} none)" if none else "")
    return f"{min(v)}" if min(v) == max(v) else f"{min(v)}..{max(v)}"


checks = defaultdict(lambda: [0, 0])  # experiment -> [checks, violations]


def sums():
    f = "results/sums.json"
    if not os.path.exists(f):
        return
    d = json.load(open(f))
    p("== E1/E2 sums and dot products (3 seeds; ranges are min..max over seeds) ==")
    p(f"{'format':9s} {'op':3s} {'dist':4s} {'n':>8s} | {'true rel err':>17s} | {'per-op rel bound':>17s} | "
      f"{'per-op/true':>17s} | {'one-op rel bound':>17s} | {'one-op/true':>17s}")
    g = defaultdict(list)
    hl = defaultdict(list)
    for r in d:
        key = (r["format"], "dot" if r["dot"] else "sum", r["dist"])
        hl[key].append((r["half_life_per_op"], r["half_life_per_op_scale"]))
        for row in r["rows"]:
            g[key + (row["n"],)].append(row)
            checks["sums"][0] += 2
            checks["sums"][1] += (not row["sound_per_op"]) + (not row["sound_one_op"])
    order = ["binary64", "binary32", "binary16", "bfloat16"]
    for k in sorted(g, key=lambda k: (order.index(k[0]), k[1], k[2], k[3])):
        rows = g[k]
        p(f"{k[0]:9s} {k[1]:3s} {k[2]:4s} {k[3]:>8d} | {rng([x['true_rel_err'] for x in rows]):>17s} | "
          f"{rng([x['per_op_rel'] for x in rows]):>17s} | {rng([x['per_op_over_true'] for x in rows]):>17s} | "
          f"{rng([x['one_op_rel'] for x in rows]):>17s} | {rng([x['one_op_over_true'] for x in rows]):>17s}")
    p("per-op half-life (first k with bound >= |s_k|; first k with bound >= max_{j<=k}|s_j|), per seed:")
    for k, v in hl.items():
        p(f"   {k}: {v}")
    p()


def deepnet():
    files = sorted(f for f in glob.glob("results/deepnet*.json") if "quick" not in f)
    if not files:
        return
    runs = {}
    for f in files:
        for r in json.load(open(f)):
            runs[(r["kind"], r["n"], r["engine"], r["seed"])] = r
    p("== E3 deep linear network (L = 100; ranges over seeds) ==")
    p("half-life = first layer at which the bound reaches |value| (P1: componentwise, normwise inf; P1e8: P1 with e8 at each")
    p("crossing; P2: normwise inf; P3: normwise 2/Frobenius). Growth = fitted per-layer factor of ||beta||_inf over the layers")
    p("before the bound passes 1e100, vs the Perron root of |W| and ||W||_2.")
    p(f"{'kind':5s} {'n':>4s} {'engine':9s} | {'P1':>7s} {'P1e8':>7s} {'P2':>7s} {'P3':>7s} | {'true rel L=100':>17s} | "
      f"{'P1/true @1':>17s} {'P1/true @5':>17s} {'P1/true @10':>17s} | {'growth':>11s} {'rho|W|':>11s} {'||W||2':>11s} | "
      f"{'pred. L*':>8s} | {'AFF rel @L=100 (diag.)':>22s}")
    groups = defaultdict(list)
    for (kind, n, eng, seed), r in runs.items():
        groups[(kind, n, eng)].append(r)
        for row in r["rows"]:
            for key in ("sound_P1", "sound_P1e8", "sound_P2", "sound_P3"):
                checks["deepnet (" + key + ")"][0] += n if key in ("sound_P1", "sound_P1e8") else 1
                checks["deepnet (" + key + ")"][1] += 0 if row[key] else 1
    order = ["binary64", "binary32", "binary16", "bfloat16", "bf16acc32"]
    for key in sorted(groups, key=lambda k: (k[0], k[1], order.index(k[2]))):
        rs = groups[key]
        hl = lambda name: irange([r["half_life"][name] for r in rs])  # noqa: E731
        growth = []
        pred = []
        for r in rs:
            b = [row["P1_rel_inf"] * row["norm_inf_value"] for row in r["rows"]]
            ok = [i for i, v in enumerate(b) if math.isfinite(v) and 0 < v < 1e100]
            if len(ok) > 6:
                i0, i1 = ok[2], ok[-1]
                growth.append((b[i1] / b[i0]) ** (1.0 / (i1 - i0)))
            rel1 = r["rows"][0]["P1_rel_inf"]
            if math.isfinite(rel1) and rel1 > 0 and r["perron_absW"] > 1:
                pred.append(1 + math.log(1 / rel1) / math.log(r["perron_absW"]) if rel1 < 1 else 1)
        last = [r["rows"][-1]["true_rel_inf"] for r in rs]
        at = lambda l: [r["rows"][l - 1]["P1_over_true_inf"] for r in rs if len(r["rows"]) >= l]  # noqa: E731
        aff = [r["rows"][-1].get("AFF_rel_inf") for r in rs]
        p(f"{key[0]:5s} {key[1]:>4d} {key[2]:9s} | {hl('P1_normwise'):>7s} {hl('P1e8_normwise'):>7s} {hl('P2'):>7s} {hl('P3'):>7s} | "
          f"{rng(last):>17s} | {rng(at(1)):>17s} {rng(at(5)):>17s} {rng(at(10)):>17s} | {rng(growth, '{:.2f}'):>11s} "
          f"{rng([r['perron_absW'] for r in rs], '{:.2f}'):>11s} {rng([r['norm2_W'] for r in rs], '{:.2f}'):>11s} | "
          f"{rng(pred, '{:.1f}'):>8s} | {rng(aff):>22s}")
    p()


def refine():
    f = "results/refine.json"
    if not os.path.exists(f):
        return
    d = json.load(open(f))
    p("== E4 iterative refinement (n = 50, fp32 LU, fp64 residual and update; 3 seeds) ==")
    p(f"{'kappa':>6s} {'k':>3s} | {'true rel err':>17s} | {'PV rel bound':>17s} | {'PV/true':>17s} | {'VER rel bound':>17s} | {'VER/true':>17s}")
    g = defaultdict(list)
    dbl = []
    for r in d:
        dbl.append(r["PV_at_least_doubles_each_step"])
        for row in r["rows"]:
            g[(r["kappa_target"], row["k"])].append(row)
            checks["refine"][0] += 2
            checks["refine"][1] += (not row["sound_PV"]) + (not row["sound_VER"])
    for (kap, k), rows in sorted(g.items()):
        if k in (0, 1, 2, 3, 5, 10):
            p(f"{kap:6.0e} {k:3d} | {rng([x['true_rel'] for x in rows]):>17s} | {rng([x['PV_rel'] for x in rows]):>17s} | "
              f"{rng([x['PV_over_true'] for x in rows]):>17s} | {rng([x['VER_rel'] for x in rows]):>17s} | {rng([x['VER_over_true'] for x in rows]):>17s}")
    p(f"PV bound at least doubled at every step in {sum(dbl)}/{len(dbl)} runs")
    costs = defaultdict(list)
    for r in d:
        for k, v in r["seconds"].items():
            costs[k].append(v)
    p("vehicle seconds (Python, this container), median over runs: " + ", ".join(f"{k}={np.median(v):.3f}" for k, v in costs.items()))
    p()


def newton():
    f = "results/newton.json"
    if not os.path.exists(f):
        return
    d = json.load(open(f))
    for r in d:
        for row in r["rows"]:
            checks["newton"][0] += 2
            checks["newton"][1] += 0 if row["sound"] else 1
    p("== E5 Newton: see results/newton.txt for the table ==")
    p()


def mlp():
    f = "results/mlp.json"
    if not os.path.exists(f):
        return
    d = json.load(open(f))
    p("== E6 quantized MLP (300 test inputs) ==")
    for k in ("engine_max", "engine_p99.9"):
        if k in d:
            p(f"{k}: {d[k]}")
    for key, v in d["variants"].items():
        checks["mlp"][0] += 10 * v.get("n_inputs", 300)
        checks["mlp"][1] += 0 if v["sound"] else 1
        p(f"{key:28s} finite {v['frac_inputs_bound_finite']:.3f} CP95 {tuple(round(c, 4) for c in v.get('finite_CP95', (0, 0)))} | "
          f"certified {v['frac_decisions_certified']:.3f} CP95 {tuple(round(c, 4) for c in v.get('certified_CP95', (0, 0)))} | "
          f"rel {v['median_normwise_rel_bound']:.2e} | bound/true {v['median_bound_over_true_err']:.1e} | "
          f"diag {v.get('diagnostics')}")
    p(f"verifier64: {d.get('verifier64')}")
    p(f"exactness checks: {d.get('exactness_checks')}")
    p()


def tally():
    p("== Soundness tally (every bound compared with the exact error) ==")
    tot = viol = 0
    for k, (n, v) in sorted(checks.items()):
        tot += n
        viol += v
        p(f"  {k:28s} checks={n:>9d} violations={v}  one-sided 95% CP upper bound on the per-check rate: {C.cp_upper(v, n):.1e}")
    p(f"  all: {tot} checks, {viol} violations, CP95 upper {C.cp_upper(viol, tot):.1e}. The checks are clustered (one instance")
    p("  gives many layers, steps and elements), so the number of independent instances, not the check count, limits what the")
    p("  interval covers: it holds only for the input distributions and engines simulated here. Soundness itself is a proof")
    p("  claim ([reasoned] in the spec), conditional on correct execution; the zero count does not establish it.")


def main():
    sums()
    deepnet()
    refine()
    newton()
    mlp()
    tally()
    with open("results/SUMMARY.txt", "w") as f:
        f.write("\n".join(OUT) + "\n")


if __name__ == "__main__":
    main()
