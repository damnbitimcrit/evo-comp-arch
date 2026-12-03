"""Matrix-reuse amortization under the energy PROXY (analysis of sweep results;
no new runs).

Question: the analog engine pays a one-time programming cost (n^2 cells);
LU-based refinement pays a one-time factorization (O(n^3) in its format).
With k right-hand sides for the same matrix, setup is paid once and the
per-right-hand-side work k times. For which k, if any, does analog-ir use
less PROXY energy than a digital variant?

Split of each run's PROXY energy [reasoned, from the counters kernel.py
records]:
- analog-ir: setup = analog_programs * n^2 * energy.ANALOG_PROGRAM_CELL;
  per-RHS = total - setup;
- ir / gmres-ir in format f: setup = LU in f (lowfloat.solve_counts minus the
  cached solve) + n^2 conversions (one f16 add-equivalent each, as kernel.py
  counts them); per-RHS = total - setup;
- fp64: setup = LU in f64; per-RHS = total - setup.

Assumptions (stated, not measured): every further right-hand side costs what
the first one's refinement cost (same iteration count); the analog array is
not reprogrammed between right-hand sides (drift over the reuse window is
ignored); the PROXY constants are [unverified]. Results are findings under
this proxy and these tested configurations only (D-ref-impl-02), not limits
of analog computing.

Usage: python3 -m experiments.hybrid.amortize RESULTS.json [--md OUT.md]
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict

import numpy as np

from eca import energy
from eca.emulators.lowfloat.engine import solve_counts

DIGITAL = [("ir", "f16"), ("gmres-ir", "f16"), ("ir", "f32"), ("gmres-ir", "f32"), ("fp64", "f64")]
EFMT = {"f16": "f16", "bf16": "bf16", "f32": "f32", "f64": "f64"}


def lu_setup_j(n: int, fmt: str) -> float:
    m, a, _ = solve_counts(n, cached=False)
    tm, ta, _ = solve_counts(n, cached=True)
    lu = energy.digital(EFMT[fmt], m - tm, a - ta)
    conv = 0.0 if fmt == "f64" else energy.digital("f16", 0, n * n)
    return lu + conv


def split(r: dict) -> tuple[float, float]:
    n, tot = r["n"], float(r["energy"]["total_j"])
    if r["variant"] == "analog-ir":
        setup = r["counts"]["analog_programs"] * n * n * energy.ANALOG_PROGRAM_CELL
    else:
        setup = lu_setup_j(n, r["fmt"])
    return setup, tot - setup


def breakeven(sa, pa, sd, pd):
    """Smallest k >= 1 with sa + k pa <= sd + k pd, or None."""
    if sa + pa <= sd + pd:
        return 1
    if pa >= pd:
        return None
    return int(math.ceil((sa - sd) / (pd - pa)))


def analyse(runs):
    by = defaultdict(dict)
    for r in runs:
        fmt = "none" if r["variant"] == "analog-ir" else r["fmt"]     # older results label it f16
        by[(r["kappa_target"], r["seed"])][(r["variant"], fmt, r.get("sigma_prog"))] = r
    rows = []
    kappas = sorted({k for k, _ in by})
    sigmas = sorted({r.get("sigma_prog") for r in runs if r["variant"] == "analog-ir"})
    for kappa in kappas:
        for sigma in sigmas:
            for dv, df in DIGITAL:
                ks, sa_l, pa_l, sd_l, pd_l, used = [], [], [], [], [], 0
                seeds = sorted(s for k, s in by if k == kappa)
                for s in seeds:
                    cell = by[(kappa, s)]
                    a = cell.get(("analog-ir", "none", sigma))
                    d = cell.get((dv, df, None))
                    if a is None or d is None or not (a["converged"] and d["converged"]):
                        continue
                    used += 1
                    sa, pa = split(a)
                    sd, pd = split(d)
                    sa_l.append(sa); pa_l.append(pa); sd_l.append(sd); pd_l.append(pd)
                    ks.append(breakeven(sa, pa, sd, pd))
                if not used:
                    continue
                finite = [k for k in ks if k is not None]
                rows.append({"kappa": kappa, "sigma_prog": sigma, "vs": f"{dv}/{df}", "paired_problems": used,
                             "of": len(seeds),
                             "analog_setup_j": float(np.median(sa_l)), "analog_per_rhs_j": float(np.median(pa_l)),
                             "digital_setup_j": float(np.median(sd_l)), "digital_per_rhs_j": float(np.median(pd_l)),
                             "breakeven_k_per_problem": ks,
                             "never": sum(k is None for k in ks),
                             "breakeven_k_median": None if len(finite) < len(ks) else float(np.median(finite))})
    return rows


def to_md(rows) -> str:
    out = ["| kappa | sigma_prog | vs | paired | analog setup J | analog per-RHS J | digital setup J | "
           "digital per-RHS J | break-even k (per problem) |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        ks = ", ".join("never" if k is None else str(k) for k in r["breakeven_k_per_problem"])
        out.append(f"| {r['kappa']:.0e} | {r['sigma_prog']} | {r['vs']} | {r['paired_problems']}/{r['of']} | "
                   f"{r['analog_setup_j']:.3g} | {r['analog_per_rhs_j']:.3g} | {r['digital_setup_j']:.3g} | "
                   f"{r['digital_per_rhs_j']:.3g} | {ks} |")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("results")
    ap.add_argument("--md")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    runs = json.load(open(a.results))["runs"]
    rows = analyse(runs)
    md = to_md(rows)
    if a.md:
        open(a.md, "w").write("# Matrix-reuse amortization (energy PROXY, [unverified] constants)\n\n"
                              + __doc__.split("\n\n", 1)[1].split("Usage:")[0] + "\n" + md + "\n")
    if a.json:
        json.dump(rows, open(a.json, "w"), indent=1)
    print(md)


if __name__ == "__main__":
    main()
