"""Write measurement-log v1 records for the first hybrid's results.

One record per sweep cell (family, kappa, variant, format, sigma_prog): the
primary metric is the convergence proportion over the cell's 7 problems
(Clopper-Pearson 95%); `detail` carries the medians, each with its
distribution-free order-statistic interval ([x(1), x(7)], coverage 0.984 for
n = 7), of iterations, backward error, forward error, energy PROXY and its
parts, conversions, the kappa estimate ratio and wall time. Plus summaries of
the post-hoc sensitivity run (labelled post hoc), the coordinated sweep (parts
A, B, C) and the amortization analysis.

The grid, the number of problems and the intervals were fixed before the runs
(sweep.py, coordinated_sweep.py); nothing here selects cells by outcome.

Every sweep record carries the configuration its cell holds under
(`detail.configuration`: the method, among it the GMRES cap gmres_maxit = 30
and gmres_rtol = 1e-6, the analog datasheet and the output-ranging rule;
review H-F4, H-F5), from the results' meta or, for results written before
the meta recorded it, the kernel's defaults at the sweep's commit
(experiments/hybrid/evidence.py). Runs whose final backward error is not
finite but were recorded as anything other than 'diverged' are relabelled
'diverged' here, and the record says the label was corrected in analysis
(analyze.relabel; review H-F9). Medians drop non-finite values and say how
many (`dropped`).

Usage: python3 -m experiments.hybrid.log_results --sweep RES.json [--sweep RES2.json]
       [--sensitivity S.json] [--coordinated C.json] [--amortize A.json]
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict

import numpy as np

from eca import mlog

from .analyze import relabel

PROTO = ("emulated engines on a Python 3.13 + NumPy vehicle; analog results are findings of this emulator under "
         "the tested noise configurations (D-ref-impl-02), energy is a PROXY with [unverified] constants, times are "
         "vehicle wall times")
OS = "order-statistic interval [x(1), x(n)] for the median (distribution-free)"


def _mci(xs):
    xs = list(xs)
    fin = sorted(float(x) for x in xs if x is not None and math.isfinite(float(x)))
    dropped = len(xs) - len(fin)
    if not fin:
        return None if not dropped else {"median": None, "n": 0, "dropped": dropped}
    xs = fin
    if len(xs) >= 6:
        u = mlog.median_ci(xs)
        return {"median": float(np.median(xs)), "lo": u["lo"], "hi": u["hi"], "n": len(xs), "method": u["method"],
                "dropped": dropped}
    return {"median": float(np.median(xs)), "lo": xs[0], "hi": xs[-1], "n": len(xs),
            "method": "range only (n < 6: no 95% order-statistic interval)", "dropped": dropped}


def _configuration(meta: dict, rs: list) -> dict:
    """What the cell's runs held fixed (review H-F4, H-F5)."""
    from .evidence import conditions_of
    c = conditions_of(rs[0], meta)
    out = {"method": c["method"], "engine_params": c["engine_params"], "emulated": c["emulated"],
           "source": "results meta" if meta.get("config") else
                     "kernel defaults at the sweep's commit (experiments/hybrid/evidence.py)"}
    return out


def log_sweep(path, command, log_path=None):
    data = json.load(open(path))
    runs, meta = relabel(data["runs"]), data["meta"]
    fam = meta["grid"].get("family", "general")
    cells = defaultdict(list)
    for r in runs:
        fmt = "none" if r["variant"] == "analog-ir" else r["fmt"]
        cells[(r["kappa_target"], r["variant"], fmt, r.get("sigma_prog"))].append(r)
    ids = []
    for (kappa, v, f, s), rs in sorted(cells.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], -1 if kv[0][3] is None else kv[0][3])):
        conv = [r for r in rs if r["converged"]]
        name = f"{v}" + ("" if v == "fp64" else f"/{f}") + ("" if s is None else f" sigma_prog={s:g}")
        detail = {
            "family": fam, "n": rs[0]["n"], "kappa_target": kappa, "variant": v, "format": f, "sigma_prog": s,
            "analog_noise": None if s is None else {"sigma_prog": s, "p_stuck": 0.0, "other": "engine defaults"},
            "problems": len(rs), "converged": len(conv),
            "stop_reasons": dict(sorted(defaultdict(int, {k: sum(1 for r in rs if r["stop_reason"] == k)
                                                          for k in {r["stop_reason"] for r in rs}}).items())),
            "iterations_converged": _mci([r["iterations"] for r in conv]),
            "inner_iterations_converged": _mci([r["inner_iterations"] for r in conv]),
            "backward_error_final": _mci([r["final_eta"] for r in rs]),
            "forward_error": _mci([r["forward_error"] for r in rs]),
            "seed_forward_error": _mci([r["seed_forward_error"] for r in rs]),
            "kappa2": _mci([r["kappa2"] for r in rs]),
            "kappa1_estimate_over_true": _mci([r["kappa1_estimate"] / r["kappa1"] for r in rs
                                               if r.get("kappa1_estimate") and r.get("kappa1")]),
            "energy_proxy_total_j": _mci([r["energy"]["total_j"] for r in rs]),
            "energy_proxy_digital_j": _mci([r["energy"]["digital_j"] for r in rs]),
            "energy_proxy_conversion_j": _mci([r["energy"]["conversion_j"] for r in rs]),
            "energy_proxy_analog_j": _mci([r["energy"]["analog_j"] for r in rs]),
            "conversions_fmt": _mci([r["counts"]["conversions_fmt"] for r in rs]),
            "dac_adc": _mci([r["counts"]["dac"] + r["counts"]["adc"] for r in rs]),
            "analog_solves": _mci([r["counts"]["analog_solves"] for r in rs]),
            "wall_time_s": _mci([r["times_s"]["total"] for r in rs]),
            "intervals": OS + " on each median; seeds are problem seeds 0..6",
            "tolerance": meta["grid"].get("tol"),
            "configuration": _configuration(meta, rs),
        }
        fixed = [r for r in rs if r.get("stop_reason_corrected_in_analysis")]
        if fixed:
            detail["stop_reason_corrections"] = [
                {"seed": r["seed"], "recorded": r["stop_reason_recorded"], "corrected": r["stop_reason"],
                 "why": "label corrected in analysis: final eta is not finite (review H-F9: the kernel tested "
                        "its stagnation rule before finiteness)"} for r in fixed]
        ids.append(mlog.append_v1(
            f"hybrid sweep ({fam}, n={rs[0]['n']}, kappa={kappa:.0e}): {name}: converged to the backward-error target",
            "proportion", len(conv) / len(rs), "fraction", mlog.ci_proportion(len(conv), len(rs)), "measured",
            meta.get("command", command),
            seeds={"problem_seeds": sorted({r["seed"] for r in rs}),
                   **({} if s is None else {"analog_seed": "1000 + problem seed"})},
            cost={"mix": name, "workload": f"linalg.solve n={rs[0]['n']} kappa={kappa:.0e} {fam}",
                  "workload_set": "synthetic", "quantity": "rate", "component": "total",
                  "size": {"n": rs[0]["n"], "kappa": kappa}},
            prototype_limit=PROTO, detail=detail,
            env_extra={"OPENBLAS_NUM_THREADS": meta.get("OPENBLAS_NUM_THREADS", "unset"),
                       "concurrency": "run alongside 3 other single-threaded experiment processes on 4 vCPUs"},
            path=log_path))
    return ids


def log_sensitivity(path, command):
    data = json.load(open(path))
    cells = defaultdict(list)
    for r in data["runs"]:
        cells[(r["kappa_target"], r["variant"], r["fmt"], str(r["stagnation"]), r["maxit"])].append(r)
    ids = []
    for (kappa, v, f, stag, maxit), rs in sorted(cells.items()):
        conv = [r for r in rs if r["converged"]]
        ids.append(mlog.append_v1(
            f"POST-HOC sensitivity (stopping rule): {v}/{f} kappa={kappa:.0e} stagnation={stag} maxit={maxit}: converged",
            "proportion", len(conv) / len(rs), "fraction", mlog.ci_proportion(len(conv), len(rs)), "measured",
            command, seeds={"problem_seeds": sorted({r["seed"] for r in rs})}, prototype_limit=PROTO,
            notes="post hoc: chosen after the preliminary sweep showed the stagnation rule stopping slow fp32 runs; "
                  "reported beside the sweep, never merged into it",
            detail={"iterations_converged": _mci([r["iterations"] for r in conv]),
                    "backward_error_final": _mci([r["final_eta"] for r in rs]),
                    "stop_reasons": {k: sum(1 for r in rs if r["stop_reason"] == k) for k in {r["stop_reason"] for r in rs}}}))
    return ids


def log_coordinated(path, command):
    data = json.load(open(path))
    rows = data["runs"]
    ids = []
    groups = defaultdict(list)
    for r in rows:
        groups[(r["part"], r["variant"], r["kappa"], r.get("sigma_prog"), r.get("drift"))].append(r)
    for (part, v, kappa, sigma, drift), rs in sorted(groups.items(), key=lambda kv: tuple(str(x) for x in kv[0])):
        met = [r for r in rs if r["status"] == "met"]
        by_rung = defaultdict(int)
        for r in rs:
            by_rung[r["committed_by"]] += 1
        detail = {"part": part, "variant": v, "kappa": kappa, "sigma_prog": sigma, "drift": drift,
                  "committed_by": dict(by_rung),
                  "forward_error": _mci([r["forward_error"] for r in rs]),
                  "wall_s": _mci([r["wall_s"] for r in rs]),
                  "boundary_total_s": _mci([r["boundaries"]["total_ns"] * 1e-9 for r in rs]),
                  "boundary_encode_decode_s": _mci([(r["boundaries"]["encode_ns"] + r["boundaries"]["decode_ns"]) * 1e-9 for r in rs]),
                  "boundary_calls": _mci([r["boundaries"]["calls"] for r in rs]),
                  "verifier_checks": _mci([r["boundaries"]["checks"] for r in rs]),
                  "bytes": _mci([r["boundaries"]["bytes"] for r in rs])}
        comp = [r for r in rs if "bit_identical" in r]
        if comp:
            detail["bit_identical_to_bare"] = f"{sum(r['bit_identical'] for r in comp)}/{len(comp)}"
            detail["coordinated_over_bare_wall"] = _mci([r["wall_s"] / r["bare_wall_s"] for r in comp if r["bare_wall_s"] > 0])
        ids.append(mlog.append_v1(
            f"hybrid through the coordinator, part {part}: {v} kappa={kappa:.0e}"
            + ("" if sigma is None else f" sigma_prog={sigma:g}") + ("" if drift is None else f" drift={drift}")
            + ": status met", "proportion", len(met) / len(rs), "fraction", mlog.ci_proportion(len(met), len(rs)),
            "measured", command, seeds={"problem_seeds": sorted({r["seed"] for r in rs}),
                                        "analog_seed": "1000 + problem seed"}, prototype_limit=PROTO, detail=detail,
            notes={"A": "coordinated subset of the sweep; bit-identity compares the committed iterate with the bare kernel",
                   "B": "unmodelled fault (stuck cells 1e-3, program-verify off): does any committed result fail?",
                   "C": "drift on vs off (engine defaults), finding of this noise model only"}[part]))
    return ids


def log_amortize(path, command):
    rows = json.load(open(path))
    ids = []
    groups = defaultdict(list)
    for r in rows:
        groups[(r["kappa"], r["sigma_prog"])].append(r)
    for (kappa, sigma), rs in sorted(groups.items()):
        detail = {r["vs"]: {"paired": f"{r['paired_problems']}/{r['of']}", "analog_setup_j": r["analog_setup_j"],
                            "analog_per_rhs_j": r["analog_per_rhs_j"], "digital_setup_j": r["digital_setup_j"],
                            "digital_per_rhs_j": r["digital_per_rhs_j"],
                            "breakeven_k_per_problem": r["breakeven_k_per_problem"]} for r in rs}
        wins = [r["vs"] for r in rs if r["never"] == 0]
        ids.append(mlog.append_v1(
            f"matrix-reuse amortization (energy PROXY): analog-ir sigma_prog={sigma:g} kappa={kappa:.0e}: digital "
            f"variants analog-ir overtakes at some k in every paired problem", "count", len(wins), "variants",
            {"kind": "exact"}, "computed", command, prototype_limit=PROTO,
            notes="assumes the per-RHS work repeats identically and no reprogramming between right-hand sides; "
                  "medians over paired problems; see experiments/hybrid/amortize.py",
            detail={"overtakes": wins, "per_variant": detail}))
    return ids


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sweep", action="append", default=[])
    ap.add_argument("--sensitivity")
    ap.add_argument("--coordinated")
    ap.add_argument("--amortize", action="append", default=[])
    a = ap.parse_args(argv)
    ids = []
    for p in a.sweep:
        ids += log_sweep(p, f"python3 -m experiments.hybrid.sweep (results {p})")
    if a.sensitivity:
        ids += log_sensitivity(a.sensitivity, "OPENBLAS_NUM_THREADS=1 python3 -m experiments.hybrid.sensitivity")
    if a.coordinated:
        ids += log_coordinated(a.coordinated, "OPENBLAS_NUM_THREADS=1 python3 -m experiments.hybrid.coordinated_sweep")
    for p in a.amortize:
        ids += log_amortize(p, f"python3 -m experiments.hybrid.amortize (output {p})")
    print(f"{len(ids)} records: {ids[0] if ids else '-'} .. {ids[-1] if ids else '-'}")


if __name__ == "__main__":
    main()
