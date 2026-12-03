"""E1/E2: certified bounds through long sums and dot products, against the
exact error.

For each engine format, data distribution and n, the engine sums (or takes a
dot product) sequentially in its format. Three certified bounds are built with
the spec's rules (uncertainty.md section 6.2, reference.py, BA64):

  per-op : every partial sum crosses the waist. R-MUL for each product,
           R-ADD for each addition, local error from the section 6.2 table.
  one-op : the whole sum or dot product is one operation crossing the waist
           once, local error Lambda = gamma_n |a||b| + n eta (1 + gamma_n)
           (the "any summation order" row of the section 6.2 table).
  pairwise (not in the spec; an engine-declared model for comparison): an
           engine that sums pairwise may declare gamma_{ceil(log2 n)} sum|t|.

The true error is exact (Python integers). Reported per checkpoint n:
bound / |value| (relative bound; >= 1 means the bound says nothing about the
value's leading digit), bound / |true error|, and the per-op "half-life":
the first k at which the per-op bound reaches |s_k|.

Run: python3 exp_sums.py [--quick]
"""
from __future__ import annotations

import json
import math
import sys
import time
from itertools import accumulate

import numpy as np

import common as C

R = C.R
nextup = lambda x: math.nextafter(x, math.inf)  # noqa: E731


def gen(dist, n, eng, rng, dot):
    if dist == "pos":
        a = rng.uniform(0, 1, n)
        b = rng.uniform(0, 1, n)
    elif dist == "sym":
        a = rng.uniform(-1, 1, n)
        b = rng.uniform(-1, 1, n)
    else:
        raise ValueError(dist)
    return eng.rnd(a), eng.rnd(b)


def exact_prefix_at(terms_ints, checkpoints):
    acc = list(accumulate(terms_ints))
    return {k: acc[k - 1] for k in checkpoints}


def run_case(fmt_name, dist, nmax, checkpoints, seed, dot):
    eng = C.Engine(fmt_name)
    fmt = eng.fmt
    rng = np.random.default_rng(seed)
    a, b = gen(dist, nmax, eng, rng, dot)
    u_up = R.const_up(fmt.u)
    eta = R.const_up(fmt.eta)

    t0 = time.perf_counter()
    if dot:
        p = eng.mul(a, b)                      # engine products
        s = eng.cumsum_seq(p)                  # engine sequential sum of products
    else:
        p = a
        s = eng.cumsum_seq(a)
    t_engine = time.perf_counter() - t0

    # exact reference: terms a_i*b_i (dot) or a_i, as integers at one exponent
    t0 = time.perf_counter()
    if dot:
        ai, Ea = C.to_dyadic(a)
        bi, Eb = C.to_dyadic(b)
        terms = [int(x) * int(y) for x, y in zip(ai, bi)]
        E = Ea + Eb
    else:
        ai, E = C.to_dyadic(a)
        terms = [int(x) for x in ai]
    exact = exact_prefix_at(terms, checkpoints)
    t_exact = time.perf_counter() - t0

    # per-op chain (BA64, reference functions, canonical order)
    t0 = time.perf_counter()
    beta = 0.0
    half_life = None
    half_life_scale = None  # first k with bound >= max_{j<=k} |s_j| (robust to zero crossings)
    runmax = 0.0
    per_op = {}
    sabs = np.abs(s)
    pabs = np.abs(p)
    cps = set(checkpoints)
    for k in range(nmax):
        if dot:
            # product: R-MUL with exact inputs: ((lam + |a|0) + |b|0) + 0*0, lam = u|p| + eta
            lam_p = R.add_up(R.mul_up(u_up, float(pabs[k])), eta)
            bp = R.r_mul(lam_p, float(a[k]), float(b[k]), 0.0, 0.0)
        else:
            bp = 0.0  # an exact input
        if k == 0:
            beta = bp  # s_1 = p_1 (no addition)
        else:
            lam = R.mul_up(u_up, float(sabs[k]))  # local_add, gradual underflow
            beta = R.r_add(lam, beta, bp)
        runmax = max(runmax, float(sabs[k]))
        if half_life is None and beta >= sabs[k] and k > 0:
            half_life = k + 1
        if half_life_scale is None and beta >= runmax and k > 0:
            half_life_scale = k + 1
        if (k + 1) in cps:
            per_op[k + 1] = beta
    t_perop = time.perf_counter() - t0

    rows = []
    for n in checkpoints:
        yhat = float(s[n - 1])
        err = C.exact_minus_float(np.array([exact[n]], dtype=object), E, np.array([yhat]))[0]
        abs_terms = pabs[:n]
        # one-op: gamma_n * sum|a||b| + n eta (1 + gamma_n)  (reference.local_matvec, 1 x n)
        try:
            g = R.gamma_up(n, u_up)
        except R.Inapplicable:
            g = math.inf  # n*u >= 1: the one-op rule is inapplicable (bound unknown)
        if dot:
            mags = C.mul_up(np.abs(a[:n]), np.abs(b[:n]))
        else:
            mags = np.abs(a[:n])
        ssum = mags[0]
        for v in mags[1:].tolist():
            ssum = nextup(ssum + v)
        tail = R.mul_up(R.mul_up(float(n), eta if dot else R.const_up(fmt.eta)), R.add_up(1.0, g))
        one_op = R.add_up(R.mul_up(g, float(ssum)), tail)
        L = max(1, math.ceil(math.log2(n)))
        try:
            gL = R.gamma_up(L, u_up)
        except R.Inapplicable:
            gL = math.inf
        tail_pw = R.mul_up(R.mul_up(float(n), eta if dot else R.const_up(fmt.eta)), R.add_up(1.0, gL))
        pairwise = R.add_up(R.mul_up(gL, float(ssum)), tail_pw)
        cond = float(ssum) / abs(C.dyadic_to_float(exact[n], E)) if exact[n] != 0 else math.inf
        rows.append({
            "n": n, "value": yhat, "true_err": abs(err),
            "true_rel_err": abs(err) / abs(yhat) if yhat else math.inf,
            "cond_sum": cond,
            "per_op_bound": per_op[n], "one_op_bound": one_op, "pairwise_model_bound": pairwise,
            "per_op_rel": per_op[n] / abs(yhat) if yhat else math.inf,
            "one_op_rel": one_op / abs(yhat) if yhat else math.inf,
            "per_op_over_true": per_op[n] / abs(err) if err else math.inf,
            "one_op_over_true": one_op / abs(err) if err else math.inf,
            "sound_per_op": per_op[n] >= abs(err), "sound_one_op": one_op >= abs(err),
        })
    return {"format": fmt_name, "dist": dist, "dot": dot, "seed": seed, "nmax": nmax,
            "half_life_per_op": half_life, "half_life_per_op_scale": half_life_scale, "rows": rows,
            "seconds": {"engine": t_engine, "exact": t_exact, "per_op_bounds": t_perop}}


def main():
    quick = "--quick" in sys.argv
    out = []
    plans = [
        ("binary64", [10**2, 10**3, 10**4, 10**5, 10**6]),
        ("binary32", [10**2, 10**3, 10**4, 10**5, 10**6]),
        ("binary16", [10**2, 10**3, 10**4, 10**5]),
        ("bfloat16", [10**2, 10**3, 10**4, 10**5]),
    ]
    seeds = [11, 12, 13] if not quick else [11]
    for fmt_name, cps in plans:
        if quick:
            cps = [c for c in cps if c <= 10**4]
        for dot in (False, True):
            for dist in ("pos", "sym"):
                for seed in seeds:
                    r = run_case(fmt_name, dist, cps[-1], cps, seed, dot)
                    out.append(r)
                    print(f"{fmt_name:9s} {'dot' if dot else 'sum'} {dist:3s} seed={seed} "
                          f"half-life(per-op): first k with bound>=|s_k|: {r['half_life_per_op']}; "
                          f"first k with bound>=max_j<=k |s_j|: {r['half_life_per_op_scale']}", flush=True)
                    for row in r["rows"]:
                        print(f"   n={row['n']:>8d} rel_err={row['true_rel_err']:.2e} "
                              f"per-op rel={row['per_op_rel']:.2e} (x{row['per_op_over_true']:.1e} true) "
                              f"one-op rel={row['one_op_rel']:.2e} (x{row['one_op_over_true']:.1e}) "
                              f"pairwise-model rel={row['pairwise_model_bound']/abs(row['value']):.2e} "
                              f"sound={row['sound_per_op'] and row['sound_one_op']}", flush=True)
    name = "results/sums_quick.json" if quick else "results/sums.json"
    with open(name, "w") as f:
        json.dump(out, f, indent=1, default=float)
    unsound = [(r["format"], r["dist"], row["n"]) for r in out for row in r["rows"]
               if not (row["sound_per_op"] and row["sound_one_op"])]
    print("unsound cases:", unsound)


if __name__ == "__main__":
    main()
