"""Summaries of a hybrid sweep (results JSON from sweep.py or followup.py).

Every summary over problems is over the problem seeds of one (kappa,
variant, format, noise) cell, and every number carries its interval (review
H-F6; owner rule: intervals and sample sizes, not bare rates):
  - a count k/n carries its Clopper-Pearson 95% interval
    (eca.mlog.proportion_ci);
  - a median carries the distribution-free order-statistic 95% interval
    [lo, hi] and the number n of values it is over (eca.mlog.median_ci; for
    7 values that is [x(1), x(7)], coverage 0.984). With fewer than 6 values
    no 95% interval exists and the range is shown, labelled "range";
  - non-finite values are dropped from medians, and every cell says how many
    were dropped.
The same problems are reused in every sigma and format cell of a kappa, so
cells are not independent samples (clustering; intervals are per cell).

The seed's effect is a PAIRED comparison: for each problem, seeded minus
unseeded, on the same matrix, same format. Iteration and energy differences
are taken over pairs in which BOTH runs converged, so costs are compared at
equal outcomes (a failed run stops at an arbitrary point).

Data correction (review H-F9): kernel.py tested its stagnation rule before
finiteness until 2026-12-02, so a run whose backward error reached +inf
could be recorded as 'stagnated'. `relabel` corrects such runs to
'diverged' IN ANALYSIS (the results file is not edited) and the summary
lists them.

Usage: python3 -m experiments.hybrid.analyze RESULTS.json [--md OUT.md]
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict

import numpy as np

from eca import mlog


def _finite(x) -> bool:
    return x is not None and isinstance(x, (int, float)) and math.isfinite(x)


def relabel(runs: list[dict]) -> list[dict]:
    """Runs with a non-finite final backward error that are not labelled
    'diverged' get stop_reason 'diverged' (review H-F9); the recorded label is
    kept in `stop_reason_recorded`, and `stop_reason_corrected_in_analysis`
    is True."""
    out = []
    for r in runs:
        if not r.get("converged") and not _finite(r.get("final_eta")) and r.get("stop_reason") != "diverged":
            r = dict(r, stop_reason="diverged", stop_reason_recorded=r.get("stop_reason"),
                     stop_reason_corrected_in_analysis=True)
        out.append(r)
    return out


def label(r: dict) -> str:
    """The variant label (the follow-up adds '+fit', '+uncapped')."""
    return r.get("label") or r["variant"]


def base_label(lab: str) -> str | None:
    """The unseeded baseline of a seeded label: drop 'seed-' and '+fit'."""
    if not lab.startswith("seed-"):
        return None
    return lab[len("seed-"):].replace("+fit", "")


def med(xs) -> dict:
    """Median with its order-statistic 95% interval, n and dropped count."""
    xs = list(xs)
    fin = sorted(float(x) for x in xs if _finite(x))
    dropped = len(xs) - len(fin)
    if not fin:
        return {"median": None, "lo": None, "hi": None, "n": 0, "dropped": dropped, "range_only": True}
    if len(fin) >= 6:
        u = mlog.median_ci(fin)
        return {"median": float(np.median(fin)), "lo": u["lo"], "hi": u["hi"], "n": len(fin), "dropped": dropped,
                "range_only": False}
    return {"median": float(np.median(fin)), "lo": fin[0], "hi": fin[-1], "n": len(fin), "dropped": dropped,
            "range_only": True}


def fmt_med(m: dict, f: str = "{:.1e}", n: bool = True) -> str:
    if m["median"] is None:
        s = "—"
    else:
        s = f"{f.format(m['median'])} [{'range ' if m['range_only'] else ''}{f.format(m['lo'])}, {f.format(m['hi'])}]"
        if n:
            s += f" n={m['n']}"
    if m["dropped"]:
        s += f" ({m['dropped']} non-finite dropped)"
    return s


def fmt_prop(k: int, n: int) -> str:
    if n == 0:
        return "0/0"
    ci = mlog.proportion_ci(k, n)
    return f"{k}/{n} [{ci['lo']:.2f}, {ci['hi']:.2f}]"


def cells(runs):
    out = defaultdict(list)
    for r in runs:
        out[(label(r), r["fmt"], r.get("sigma_prog"), r["kappa_target"])].append(r)
    return out


def _keys(c):
    return sorted({k[:3] for k in c}, key=lambda k: (k[0], str(k[1]), -1 if k[2] is None else k[2]))


def _head(kappas):
    return ["| variant | format | σ_prog | " + " | ".join(f"κ=1e{int(round(math.log10(k)))}" for k in kappas) + " |",
            "|---|---|---|" + "---|" * len(kappas)]


def fmt_e(x):
    return "—" if x is None else f"{x:.1e}"


def table_convergence(runs) -> str:
    """k/n converged [CP 95%]; median outer iterations of the converged runs
    [order-statistic 95%] with their n."""
    c = cells(runs)
    kappas = sorted({r["kappa_target"] for r in runs})
    lines = _head(kappas)
    for v, f, s in _keys(c):
        row = []
        for k in kappas:
            rs = c.get((v, f, s, k), [])
            if not rs:
                row.append("")
                continue
            conv = [r for r in rs if r["converged"]]
            cell = fmt_prop(len(conv), len(rs))
            if v != "fp64" and conv:
                cell += "; it " + fmt_med(med([r["iterations"] for r in conv]), "{:.0f}")
            row.append(cell)
        lines.append(f"| {v} | {f} | {'—' if s is None else f'{s:g}'} | " + " | ".join(row) + " |")
    return "\n".join(lines)


def table_stat(runs, key: str) -> str:
    c = cells(runs)
    kappas = sorted({r["kappa_target"] for r in runs})
    lines = _head(kappas)
    for v, f, s in _keys(c):
        row = [fmt_med(med([r[key] for r in c.get((v, f, s, k), [])])) if c.get((v, f, s, k)) else ""
               for k in kappas]
        lines.append(f"| {v} | {f} | {'—' if s is None else f'{s:g}'} | " + " | ".join(row) + " |")
    return "\n".join(lines)


def table_forward(runs) -> str:
    return table_stat(runs, "forward_error")


def table_backward(runs) -> str:
    """Final normwise backward error eta = ||r||_inf / (||A|| ||x|| + ||b||) (the
    refinement's own last residual, binary64; the target is 16 n 2^-53)."""
    return table_stat(runs, "final_eta")


def paired_seed_effect(runs) -> list[dict]:
    """Seeded minus unseeded, per problem, same format: iterations, energy."""
    by = {}
    for r in runs:
        by[(label(r), r["fmt"], r.get("sigma_prog"), r["kappa_target"], r["seed"])] = r
    out = []
    for (v, f, s, k, seed), r in by.items():
        b = base_label(v)
        if b is None:
            continue
        base = by.get((b, f, None, k, seed))
        if base is None:
            continue
        both = r["converged"] and base["converged"]
        out.append({"pair": f"{v} vs {b}", "fmt": f, "sigma": s, "kappa": k, "seed": seed,
                    "both_converged": both, "seed_converged": r["converged"], "base_converged": base["converged"],
                    "d_iter": r["iterations"] - base["iterations"],
                    "d_energy": r["energy"]["total_j"] - base["energy"]["total_j"],
                    "seed_fe": r["seed_forward_error"]})
    return out


def table_seed(runs) -> str:
    pe = paired_seed_effect(runs)
    groups = defaultdict(list)
    for p in pe:
        groups[(p["pair"], p["fmt"], p["sigma"], p["kappa"])].append(p)
    lines = ["| pair | format | σ_prog | κ | seed fwd err, median [95%] n | both converged [CP 95%] | "
             "Δ iterations (both converged), median [95%] n | seed saved ≥1 iteration [CP 95%] | "
             "Δ energy proxy J (both converged), median [95%] n |",
             "|---|---|---|---|---|---|---|---|---|"]
    for key in sorted(groups, key=lambda k: (k[0], k[1], k[2], k[3])):
        g = groups[key]
        both = [p for p in g if p["both_converged"]]
        di = [p["d_iter"] for p in both]
        de = [p["d_energy"] for p in both]
        saved = sum(1 for d in di if d < 0)
        lines.append(f"| {key[0]} | {key[1]} | {key[2]:g} | 1e{int(round(math.log10(key[3])))} | "
                     f"{fmt_med(med([p['seed_fe'] for p in g]))} | {fmt_prop(len(both), len(g))} | "
                     f"{fmt_med(med(di), '{:+.0f}')} | {fmt_prop(saved, len(both))} | "
                     f"{fmt_med(med(de), '{:+.2e}')} |")
    return "\n".join(lines)


def table_fit(runs) -> str:
    """Effect of output-range fitting (follow-up only): '+fit' minus the same
    label without it, per problem, over pairs where both converged."""
    by = {}
    for r in runs:
        by[(label(r), r["fmt"], r.get("sigma_prog"), r["kappa_target"], r["seed"])] = r
    groups = defaultdict(list)
    for (v, f, s, k, seed), r in by.items():
        if "+fit" not in v:
            continue
        base = by.get((v.replace("+fit", ""), f, s, k, seed))
        if base is None:
            continue
        groups[(v, f, s, k)].append((r, base))
    if not groups:
        return ""
    lines = ["| variant | format | σ_prog | κ | converged with fit / without [CP 95%] | "
             "seed or first-solve fwd err with fit, median [95%] n | without | "
             "Δ iterations (both converged), median [95%] n | Δ analog solves (both converged), median [95%] n |",
             "|---|---|---|---|---|---|---|---|---|"]
    for key in sorted(groups, key=lambda k: (k[0], k[1], k[2], k[3])):
        g = groups[key]
        both = [(a, b) for a, b in g if a["converged"] and b["converged"]]
        lines.append(f"| {key[0]} | {key[1]} | {key[2]:g} | 1e{int(round(math.log10(key[3])))} | "
                     f"{fmt_prop(sum(a['converged'] for a, _ in g), len(g))} / "
                     f"{fmt_prop(sum(b['converged'] for _, b in g), len(g))} | "
                     f"{fmt_med(med([a['seed_forward_error'] for a, _ in g]))} | "
                     f"{fmt_med(med([b['seed_forward_error'] for _, b in g]))} | "
                     f"{fmt_med(med([a['iterations'] - b['iterations'] for a, b in both]), '{:+.0f}')} | "
                     f"{fmt_med(med([a['counts']['analog_solves'] - b['counts']['analog_solves'] for a, b in both]),
                                '{:+.0f}')} |")
    return "\n".join(lines)


def table_kappa_est(runs) -> str:
    rs = [r for r in runs if r["variant"] == "ir" and r["kappa1_estimate"] is not None]
    by = defaultdict(list)
    for r in rs:
        if "kappa1" in r and r["kappa1"]:
            by[(r["fmt"], r["kappa_target"])].append(r["kappa1_estimate"] / r["kappa1"])
    lines = ["| format | κ | estimate / true κ₁, median [95%] n |", "|---|---|---|"]
    for (f, k) in sorted(by):
        lines.append(f"| {f} | 1e{int(round(math.log10(k)))} | {fmt_med(med(by[(f, k)]), '{:.3f}')} |")
    return "\n".join(lines)


def table_cost(runs) -> str:
    """Medians over ALL runs of the cell (converged or not), each with its
    order-statistic 95% interval; n is the cell's run count."""
    c = cells(runs)
    lines = ["| variant | format | σ_prog | κ | n | energy proxy J | digital J | conversion J | analog J | "
             "demotions | DAC+ADC | analog solves | time s |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for (v, f, s, k), rs in sorted(c.items(), key=lambda kv: (kv[0][0], str(kv[0][1]), -1 if kv[0][2] is None else kv[0][2], kv[0][3])):
        if k not in (1e2, 1e4):
            continue
        e = lambda key: fmt_med(med([r["energy"][key] for r in rs]), "{:.2e}", n=False)  # noqa: E731
        q = lambda fn: fmt_med(med([fn(r) for r in rs]), "{:.0f}", n=False)  # noqa: E731
        lines.append(f"| {v} | {f} | {'—' if s is None else f'{s:g}'} | 1e{int(round(math.log10(k)))} | {len(rs)} | "
                     f"{e('total_j')} | {e('digital_j')} | {e('conversion_j')} | {e('analog_j')} | "
                     f"{q(lambda r: r['counts']['conversions_fmt'])} | {q(lambda r: r['counts']['dac'] + r['counts']['adc'])} | "
                     f"{q(lambda r: r['counts']['analog_solves'])} | "
                     f"{fmt_med(med([r['times_s']['total'] for r in rs]), '{:.3f}', n=False)} |")
    return "\n".join(lines)


def corrections(runs) -> str:
    fixed = [r for r in runs if r.get("stop_reason_corrected_in_analysis")]
    nonfin = sum(1 for r in runs for k in ("final_eta", "forward_error") if not _finite(r.get(k)))
    lines = [f"- Non-finite values in the results: {nonfin} (final η or forward error); medians drop them and "
             f"each cell says how many it dropped."]
    if fixed:
        lines.append(f"- Stop label corrected in analysis (review H-F9: the kernel tested stagnation before "
                     f"finiteness): {len(fixed)} run(s) with non-finite final η relabelled 'diverged':")
        for r in fixed:
            lines.append(f"  - {label(r)}/{r['fmt']} σ_prog={r.get('sigma_prog')} κ={r['kappa_target']:g} "
                         f"seed {r['seed']}: recorded '{r['stop_reason_recorded']}'")
    else:
        lines.append("- No stop label needed correction.")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("results")
    ap.add_argument("--md")
    a = ap.parse_args(argv)
    with open(a.results) as f:
        data = json.load(f)
    runs = relabel(data["runs"])
    meta = data["meta"]
    head = f"# Hybrid {'POST-HOC FOLLOW-UP' if meta.get('post_hoc') else 'sweep'} summary\n\n"
    if meta.get("post_hoc"):
        head += f"**{meta['post_hoc']}**\n\n"
    head += (f"Source: `{a.results}`; {len(runs)} runs; grid {json.dumps(meta['grid'])}.\n\n"
             "Intervals: k/n with its Clopper-Pearson 95% interval; medians with the order-statistic 95% interval "
             "and the number n of finite values (for n < 6 the range, labelled). The same problems recur in every "
             "σ and format cell of a κ (clustered), so cells are not independent.\n")
    cfg = meta.get("config")
    if cfg:
        head += (f"\nConfiguration: `{json.dumps(cfg.get('method', {}))}`; analog ranging: "
                 f"{cfg.get('analog_ranging', '—')}")
        if cfg.get("analog_range_fit"):
            head += f"; range fitting: {cfg['analog_range_fit']}"
        head += "\n"
    md = [head, "## Data corrections\n", corrections(runs),
          "\n## Converged / problems [CP 95%], and median outer iterations of the converged runs [95%] n\n",
          table_convergence(runs),
          "\n## Backward error η, median [95%] n (target 16·n·2⁻⁵³)\n", table_backward(runs),
          "\n## Forward error ‖x − x*‖∞/‖x*‖∞ against the double-double mpmath reference, median [95%] n\n",
          table_forward(runs),
          "\n## Effect of the analog seed (paired by problem, same format; Δ over both-converged pairs)\n",
          table_seed(runs)]
    fit = table_fit(runs)
    if fit:
        md += ["\n## Effect of output-range fitting (paired by problem; Δ over both-converged pairs)\n", fit]
    md += ["\n## Hager–Higham κ₁ estimate from the low-precision factors\n", table_kappa_est(runs),
           "\n## Cost at κ = 1e2 and 1e4, medians [95%] over all runs of the cell (energy is a PROXY, constants "
           "[unverified])\n", table_cost(runs)]
    out = "\n".join(md) + "\n"
    if a.md:
        with open(a.md, "w") as f:
            f.write(out)
    else:
        print(out)


if __name__ == "__main__":
    main()
