"""Exact inputs, one right-hand side: is a cheap deterministic certified forward
bound tight for triangular systems?

Challenge `check-cheaply-vs-accuracy` (exp-framework, 2026-12-02). Not part of
the harness API; not logged to the measurement log.

The reduction in ddm_reduction.py gets its hardness from input uncertainty
(eps_b > 0 forces the verifier to bound ||T^-1||). With exact inputs and one
candidate x_hat, the error is x* - x_hat = T^-1 r, r = b - T x_hat: a single
triangular solve, not a norm. This script tests the obvious deterministic
route for that case:

    z_0 = fl(T^-1 r_0),  r_0 = b - T x_hat
    z_{k} = z_{k-1} + fl(T^-1 (r_0 - T z_{k-1}))        (k corrections)
    bound_k = ||z_k||_inf + ||<T>^-1||_inf * ||r_0 - T z_k||_inf

which is sound for every triangular T because ||T^-1|| <= ||<T>^-1|| (the
comparison matrix, an O(N^2) certified bound) and
x* - x_hat = z_k + T^-1 (r_0 - T z_k). The residuals are computed EXACTLY here
(Python Fractions), as a stand-in for a Dot2 / BA64 residual; norms are exact.
So the bound is a mathematical upper bound. Exact residuals are NOT a
conservative stand-in for an implementation: a true residual of 0 has radius 0
here, while a binary64 enclosure has a nonzero radius that gets multiplied by
||<T>^-1||. The second half of main() therefore repeats the route with the
harness's Dot2 residual bound (sq0h.verifiers.residual_dot2, Theorem D1) on
the stacked system [T ... T][x_hat; z_0; ...] (run_dot2).

The question measured: how tight is bound_k against the exact error, on the
reduction families and on matrices where the comparison bound is
exponentially loose?

Usage (from implementation/harness):
    PYTHONPATH=. python3 docs/challenges/check-cheaply-vs-accuracy/single_rhs_exact.py [--per-family 30]
"""
from __future__ import annotations

import argparse
import math
import os
import sys
from fractions import Fraction

import numpy as np
from scipy.linalg import solve_triangular

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ddm_reduction as d  # noqa: E402

MASTER_SEED = 20261203
KMAX = 6


def exact_solve_upper(T, b):
    N = len(T)
    x = [Fraction(0)] * N
    for i in range(N - 1, -1, -1):
        acc = Fraction(b[i])
        for j in range(i + 1, N):
            if T[i][j]:
                acc -= Fraction(T[i][j]) * x[j]
        x[i] = acc / Fraction(T[i][i])
    return x


def exact_residual(T, b, x):
    N = len(T)
    return [Fraction(b[i]) - sum((Fraction(T[i][j]) * Fraction(x[j]) for j in range(N) if T[i][j]), Fraction(0))
            for i in range(N)]


def norm_inf(v):
    return max(abs(Fraction(t)) for t in v)


def comparison_bound_frac(T):
    """||<T>^-1||_inf for upper triangular T with nonzero (not nec. unit) diagonal."""
    N = len(T)
    y = [Fraction(0)] * N
    for i in range(N - 1, -1, -1):
        acc = Fraction(1)
        for j in range(i + 1, N):
            if T[i][j]:
                acc += abs(Fraction(T[i][j])) * y[j]
        y[i] = acc / abs(Fraction(T[i][i]))
    return max(y)


def run(T_rows, b, kmax=3, perturb=None):
    """T_rows: list of lists of binary64-representable numbers (upper triangular).

    perturb: None, or (rng, rel): the candidate is the binary64 solve plus a
    random relative perturbation of size rel, rounded to binary64, so that
    its residual has full-length significands (a plain binary64 solve leaves
    residuals with few significant bits, for which the correction equation is
    often solved exactly)."""
    Tf = np.array(T_rows, dtype=np.float64)
    N = len(T_rows)
    xh = solve_triangular(Tf, np.array(b, dtype=np.float64), lower=False)
    if perturb is not None:
        prng, rel = perturb
        xh = xh * (1.0 + rel * prng.standard_normal(N))
    xstar = exact_solve_upper(T_rows, b)
    err = norm_inf([xs - Fraction(float(xv)) for xs, xv in zip(xstar, xh)])
    r0 = exact_residual(T_rows, b, [float(v) for v in xh])
    C = comparison_bound_frac(T_rows)
    out = {"N": N, "actual_error": err, "comparison_bound": C}
    # (a) "wp": the correction z is accumulated in binary64 (classical
    #     refinement storage); (b) "stag": the corrections are kept as separate
    #     binary64 vectors and summed exactly (staggered / multi-word storage).
    for mode in ("wp", "stag"):
        z = np.zeros(N)
        zx = [Fraction(0)] * N
        rk = r0
        for k in range(kmax + 1):
            dz = solve_triangular(Tf, np.array([float(t) for t in rk]), lower=False)
            if mode == "wp":
                z = z + dz
                zx = [Fraction(float(t)) for t in z]
            else:
                zx = [zx[i] + Fraction(float(dz[i])) for i in range(N)]
            # residual of the correction equation T z = r0, exactly
            Tz = [sum((Fraction(T_rows[i][j]) * zx[j] for j in range(N) if T_rows[i][j]), Fraction(0))
                  for i in range(N)]
            rk = [r0[i] - Tz[i] for i in range(N)]
            bound = norm_inf(zx) + C * norm_inf(rk)
            key = "" if mode == "wp" else "s"
            out[f"bound{key}_{k}"] = bound
            out[f"ratio{key}_{k}"] = (float(bound / err) if err else (math.inf if bound else 1.0))
    return out


def run_dot2(T_rows, b, kmax=1, perturb=None):
    """The same route with the residuals bounded by the harness's Dot2 residual
    (sq0h.verifiers.residual_dot2, Theorem D1) instead of exact arithmetic:
    the Corollary R2 form, with the stacked system [T ... T] [x_hat; z_0; ...].
    The enclosure radius is nonzero even when the true residual is 0, and it
    is multiplied by ||<T>^-1||. Returns ratios bound/exact error for k = 0..kmax,
    or the reason the residual route was inapplicable."""
    from sq0h import ba64
    from sq0h.verifiers import residual_dot2 as rd
    Tf = np.array(T_rows, dtype=np.float64)
    N = len(T_rows)
    bf = np.array(b, dtype=np.float64)
    xh = solve_triangular(Tf, bf, lower=False)
    if perturb is not None:
        prng, rel = perturb
        xh = xh * (1.0 + rel * prng.standard_normal(N))
    xstar = exact_solve_upper(T_rows, b)
    err = norm_inf([xs - Fraction(float(xv)) for xs, xv in zip(xstar, xh)])
    C = comparison_bound_frac(T_rows)
    out = {"N": N, "actual_error": err, "comparison_bound": C}
    try:
        r = rd.residual_dot2(Tf, bf, xh)
        zs = []
        for k in range(kmax + 1):
            zs.append(solve_triangular(Tf, r.rhat, lower=False))
            A_st = np.hstack([Tf] * (k + 2))
            x_st = np.concatenate([xh] + zs)
            r = rd.residual_dot2(A_st, bf, x_st)
            zsum = [sum((Fraction(float(z[i])) for z in zs), Fraction(0)) for i in range(N)]
            bound = norm_inf(zsum) + C * Fraction(r.norm_bound_inf)
            out[f"bound_{k}"] = bound
            out[f"ratio_{k}"] = float(bound / err) if err else (math.inf if bound else 1.0)
            out[f"rho_{k}"] = r.norm_bound_inf
    except ba64.Inapplicable as e:
        out["inapplicable"] = str(e)
    return out


def fam_reduction(fam, rng, n):
    A, B = d.FAMILIES[fam](rng, n)
    m = max(d.inf_norm(A), d.inf_norm(B))
    s = 1 << math.ceil(math.log2((8 if fam in d.LOW_SCALE else d.F_TIGHT) * (m + 1) + 2))
    return d.T_int(A, B, s)


def fam_upper_ones(N):
    return [[1 if j >= i else 0 for j in range(N)] for i in range(N)]


def fam_near_ones(rng, N):
    """Unit upper triangular, off-diagonal entries 1 + 2^-20 g (g ~ N(0,1)):
    ||T^-1||_inf stays near 2 while ||<T>^-1||_inf is about 2^(N-1), and the
    entries have full-length significands, so the correction equation is not
    solved exactly in binary64."""
    return [[1.0 if j == i else (float(1.0 + 2.0 ** -20 * rng.standard_normal()) if j > i else 0.0)
             for j in range(N)] for i in range(N)]


def fam_rand_tri(rng, N):
    """Random upper triangular, diagonal in [1, 2), off-diagonal N(0, 1)."""
    T = [[0.0] * N for _ in range(N)]
    for i in range(N):
        T[i][i] = float(1 + rng.random())
        for j in range(i + 1, N):
            T[i][j] = float(rng.standard_normal())
    return T


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-family", type=int, default=30)
    ap.add_argument("--n", type=int, default=20)
    args = ap.parse_args(argv)
    n = args.n
    N = 3 * n
    cases = []
    for tag, pert in (("", None), ("+pert", 1e-6)):
        for fam in ("zero", "plain", "hidden", "hidden_lo"):
            rng = np.random.default_rng([MASTER_SEED, ["zero", "plain", "hidden", "hidden_lo"].index(fam)])
            for _ in range(args.per_family):
                T = fam_reduction(fam, rng, n)
                b = [float(v) for v in rng.standard_normal(N)]
                cases.append((fam + tag, run(T, b, perturb=None if pert is None else (rng, pert))))
        rng = np.random.default_rng([MASTER_SEED, 9])
        for NN in (60, 120, 240):
            for _ in range(max(3, args.per_family // 10)):
                b = [float(v) for v in rng.standard_normal(NN)]
                cases.append((f"upper_ones_N{NN}" + tag,
                              run(fam_upper_ones(NN), b, perturb=None if pert is None else (rng, pert))))
        for _ in range(args.per_family):
            T = fam_rand_tri(rng, N)
            b = [float(v) for v in rng.standard_normal(N)]
            cases.append(("rand_tri" + tag, run(T, b, perturb=None if pert is None else (rng, pert))))
        for NN in (60, 120, 240):
            for _ in range(3):
                b = [float(v) for v in rng.standard_normal(NN)]
                cases.append((f"near_ones_N{NN}" + tag, run(fam_near_ones(rng, NN), b, kmax=KMAX,
                                                             perturb=None if pert is None else (rng, pert))))

    print("bound_k / exact error (k corrections; bound_k sound by construction); all residuals exact")
    fams = []
    for f, _ in cases:
        if f not in fams:
            fams.append(f)
    for f in fams:
        rs = [c for ff, c in cases if ff == f]
        errs = [float(c["actual_error"]) for c in rs]
        Cs = [float(c["comparison_bound"]) for c in rs]
        line = (f"{f:16s} cases {len(rs):3d}  N {rs[0]['N']:3d}  median error {np.median(errs):.3g}  "
                f"median ||<T>^-1|| {np.median(Cs):.3g}")
        ks = sorted(int(key.split("_")[1]) for key in rs[0] if key.startswith("ratio_"))
        print(line)
        for key, label in (("", "binary64-stored z"), ("s", "staggered z     ")):
            l2 = f"    {label}"
            for k in ks:
                ratios = [c[f"ratio{key}_{k}"] for c in rs]
                l2 += f" | k={k}: med {np.median(ratios):.3g} max {max(ratios):.3g}"
            print(l2)
            assert all(c[f"bound{key}_{k}"] >= c["actual_error"] for c in rs for k in ks), "unsound?!"
    print("\nall bounds >= exact error (asserted)")

    # Dot2 residual instead of exact residuals (BA64 enclosure), k = 0, 1.
    from sq0h import ba64
    from sq0h.verifiers import residual_dot2 as rd
    ba64.check_fp_mode()
    rd.check_eft()
    print("\nSame route with the harness's Dot2 residual bound (Theorem D1) on the stacked system; "
          "bound_k / exact error")
    dcases = []
    for tag, pert in (("", None), ("+pert", 1e-6)):
        for fam in ("zero", "plain", "hidden", "hidden_lo"):
            rng = np.random.default_rng([MASTER_SEED, ["zero", "plain", "hidden", "hidden_lo"].index(fam)])
            for _ in range(args.per_family):
                T = fam_reduction(fam, rng, n)
                b = [float(v) for v in rng.standard_normal(N)]
                dcases.append((fam + tag, run_dot2(T, b, perturb=None if pert is None else (rng, pert))))
        rng = np.random.default_rng([MASTER_SEED, 9])
        for NN in (60, 120):
            for _ in range(3):
                b = [float(v) for v in rng.standard_normal(NN)]
                dcases.append((f"upper_ones_N{NN}" + tag,
                               run_dot2(fam_upper_ones(NN), b, perturb=None if pert is None else (rng, pert))))
        for _ in range(args.per_family):
            T = fam_rand_tri(rng, N)
            b = [float(v) for v in rng.standard_normal(N)]
            dcases.append(("rand_tri" + tag, run_dot2(T, b, perturb=None if pert is None else (rng, pert))))
        for NN in (60, 120):
            for _ in range(3):
                b = [float(v) for v in rng.standard_normal(NN)]
                dcases.append((f"near_ones_N{NN}" + tag,
                               run_dot2(fam_near_ones(rng, NN), b, perturb=None if pert is None else (rng, pert))))
    dfams = []
    for f, _ in dcases:
        if f not in dfams:
            dfams.append(f)
    for f in dfams:
        rs = [c for ff, c in dcases if ff == f]
        app = [c for c in rs if "inapplicable" not in c]
        line = f"{f:22s} cases {len(rs):3d} applicable {len(app):3d}  N {rs[0]['N']:3d}"
        for k in (0, 1):
            ratios = [c[f"ratio_{k}"] for c in app]
            if ratios:
                line += f"  | k={k}: min {min(ratios):.3g} med {np.median(ratios):.3g} max {max(ratios):.3g}"
        print(line)
        assert all(c[f"bound_{k}"] >= c["actual_error"] for c in app for k in (0, 1)), "unsound?!"
        for c in rs:
            if "inapplicable" in c:
                print(f"    inapplicable: {c['inapplicable'][:120]}")
                break
    print("all Dot2-route bounds >= exact error (asserted)")


if __name__ == "__main__":
    main()
