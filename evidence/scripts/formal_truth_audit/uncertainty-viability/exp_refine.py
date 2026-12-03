"""E4: iterative refinement over a condition-number sweep.

A = U diag(sigma) V^T (Haar U, V; sigma log-spaced from 1 to 1/kappa), rounded
to binary64; b = fl(A x_true). A and b are exact inputs, so the reference is
x* = A^{-1} b, computed exactly (fraction-free Bareiss on integers).

Engine (the doc's first hybrid, in software): LU with partial pivoting in
binary32, triangular solves in binary32, residual b - A x in binary64, update
x <- x + d in binary64. 10 refinement steps.

Three bounds on each iterate x_k:
  PV  per-value propagation with the spec's rules, every intermediate crossing
      the waist: Theorem 6.1 for each solve (with the certified inverse-norm
      bound ||R||/(1 - theta), section 6.3), the residual as an operation
      (local error gamma_{n+1}(|b| + |A||x|) + (n+1) eta (1 + gamma), propagated
      error |A| beta_x), R-ADD for the update. The reference of the residual and
      of the correction is 0 (Definition 1.2: x_k* = x*), so the correction's
      bound must cover the whole correction.
  VER an a posteriori verifier on x_k alone: Theorem 6.1 with the same
      certified inverse-norm bound and the computed residual (section 6.3).
  The true error, exact.

Claim checked: ||beta_{k+1}||_inf >= 2 ||beta_k||_inf for PV at every step
(proof in README: the correction's bound is at least ||A^-1|| || |A| beta_k ||
>= ||beta_k||, and R-ADD adds it to every element).

Run: python3 exp_refine.py [--quick]
"""
from __future__ import annotations

import json
import math
import sys
import time
from fractions import Fraction

import numpy as np

import common as C

R = C.R


def haar(n, rng):
    Q, Rr = np.linalg.qr(rng.standard_normal((n, n)))
    return Q * np.sign(np.diag(Rr))[None, :]


def make_problem(n, kappa, rng):
    U, V = haar(n, rng), haar(n, rng)
    s = kappa ** (-np.arange(n) / (n - 1))
    A = (U * s[None, :]) @ V.T
    xt = rng.standard_normal(n)
    b = A @ xt
    return A, b


def bareiss_solve(A, b):
    """Exact x = A^{-1} b for float64 A, b, as Fractions (fraction-free Bareiss)."""
    n = len(b)
    Ai, Ea = C.to_dyadic(A)
    bi, Eb = C.to_dyadic(b)
    M = [[int(Ai[i, j]) for j in range(n)] + [int(bi[i])] for i in range(n)]
    prev = 1
    for k in range(n - 1):
        p = max(range(k, n), key=lambda r: abs(M[r][k]))
        if M[p][k] == 0:
            raise ZeroDivisionError("singular")
        M[k], M[p] = M[p], M[k]
        mk = M[k]
        for i in range(k + 1, n):
            mi = M[i]
            a, c = mk[k], mi[k]
            for j in range(k + 1, n + 1):
                mi[j] = (a * mi[j] - c * mk[j]) // prev
            mi[k] = 0
        prev = mk[k]
    # back substitution on the integer upper-triangular system, exact rationals
    x = [Fraction(0)] * n
    for i in reversed(range(n)):
        s = Fraction(M[i][n]) - sum(Fraction(M[i][j]) * x[j] for j in range(i + 1, n))
        x[i] = s / M[i][i]
    scale = Fraction(2) ** (Eb - Ea)
    return [xi * scale for xi in x]


def lu32(A):
    """LU with partial pivoting in binary32 (no FMA): returns (LU, perm)."""
    M = A.astype(np.float32).copy()
    n = M.shape[0]
    perm = np.arange(n)
    for k in range(n - 1):
        p = k + int(np.argmax(np.abs(M[k:, k])))
        if p != k:
            M[[k, p]] = M[[p, k]]
            perm[[k, p]] = perm[[p, k]]
        if M[k, k] == 0:
            continue
        l = (M[k + 1:, k] / M[k, k]).astype(np.float32)
        M[k + 1:, k] = l
        M[k + 1:, k + 1:] = (M[k + 1:, k + 1:] - (l[:, None] * M[k, k + 1:][None, :]).astype(np.float32)).astype(np.float32)
    return M, perm


def solve32(LU, perm, rhs):
    n = LU.shape[0]
    y = rhs.astype(np.float32)[perm].copy()
    for i in range(n):
        y[i] = np.float32(y[i] - np.float32(np.dot(LU[i, :i].astype(np.float64), y[:i].astype(np.float64))).astype(np.float32)) if i else y[i]
    x = y.copy()
    for i in reversed(range(n)):
        s = np.float32(np.dot(LU[i, i + 1:].astype(np.float64), x[i + 1:].astype(np.float64))) if i < n - 1 else np.float32(0)
        x[i] = np.float32(np.float32(x[i] - s) / LU[i, i])
    return x.astype(np.float64)


def residual_local(A, b, x):
    """Componentwise |r_hat - r| <= gamma_{n+1}(|b| + |A||x|) + (n+1) eta (1 + gamma) (section 6.3)."""
    n = len(x)
    g = R.gamma_up(n + 1)
    tail = R.mul_up(R.mul_up(float(n + 1), R.ETA64_UP), R.add_up(1.0, g))
    mags = C.add_up(np.abs(b), C.matvec_up(np.abs(A), np.abs(x)))
    return C.add_up(C.mul_up(g, mags), tail)


def run(n, kappa, seed, iters=10):
    rng = np.random.default_rng(seed)
    A, b = make_problem(n, kappa, rng)
    t0 = time.perf_counter()
    xstar = bareiss_solve(A, b)
    t_exact = time.perf_counter() - t0
    xs_norm = float(max(abs(v) for v in xstar))

    def true_err(x):
        return max(abs(float(Fraction(float(xi)) - xs)) for xi, xs in zip(x, xstar))

    # certified ||A^-1||_inf bound (section 6.3, first route): R carried in the evidence
    t0 = time.perf_counter()
    Rinv = np.linalg.inv(A)
    try:
        K = R.inv_norm_bound_certified_inf(A.tolist(), Rinv.tolist())
    except R.Inapplicable:
        K = math.inf
    t_K = time.perf_counter() - t0
    kappa_inf = float(np.abs(A).sum(1).max() * np.abs(Rinv).sum(1).max())

    t0 = time.perf_counter()
    LU, perm = lu32(A)
    x = solve32(LU, perm, b)
    t_lu = time.perf_counter() - t0
    u = R.U64

    def ver_bound(xv):
        if not math.isfinite(K):
            return math.inf
        r = R.residual_bound_inf(A.tolist(), b.tolist(), xv.tolist())
        return R.solve_forward_bound_inf(K, r, 0.0, 0.0, xv.tolist())

    rows = []
    beta = np.full(n, ver_bound(x))  # x_0 from a solve: Theorem 6.1 (C4a: each element gets the normwise bound)
    t_pv = 0.0
    t_ver = 0.0
    for k in range(iters + 1):
        t1 = time.perf_counter()
        vb = ver_bound(x)
        t_ver += time.perf_counter() - t1
        te = true_err(x)
        rows.append({"k": k, "true_rel": te / xs_norm, "PV_rel": float(beta.max()) / xs_norm,
                     "VER_rel": vb / xs_norm, "PV_over_true": float(beta.max()) / te if te else math.inf,
                     "VER_over_true": vb / te if te else math.inf,
                     "sound_PV": float(beta.max()) >= te, "sound_VER": vb >= te})
        if k == iters:
            break
        t1 = time.perf_counter()
        # engine step
        r_hat = b - A @ x                       # binary64 residual (engine; any order)
        d = solve32(LU, perm, r_hat)            # binary32 correction solve
        x_new = x + d                           # binary64 update
        # PV: residual bound (reference r* = 0): local + |A| beta
        beta_r = C.add_up(residual_local(A, b, x), C.matvec_up(np.abs(A), beta))
        eps_b = float(beta_r.max())
        if math.isfinite(K):
            rd = R.residual_bound_inf(A.tolist(), r_hat.tolist(), d.tolist())
            beta_d = R.solve_forward_bound_inf(K, rd, 0.0, eps_b, d.tolist())
        else:
            beta_d = math.inf
        lam = C.mul_up(u, np.abs(x_new))       # R-ADD local error u|y|
        beta = C.add_up(C.add_up(lam, beta), beta_d)
        x = x_new
        t_pv += time.perf_counter() - t1
    doubling = all(rows[k + 1]["PV_rel"] >= 2 * rows[k]["PV_rel"] * (1 - 1e-12) for k in range(iters)
                   if math.isfinite(rows[k + 1]["PV_rel"]))
    return {"n": n, "kappa_target": kappa, "kappa_inf": kappa_inf, "seed": seed, "K_certified": K,
            "rows": rows, "PV_at_least_doubles_each_step": doubling,
            "seconds": {"exact_solve": t_exact, "certified_inverse_norm": t_K, "lu32_and_first_solve": t_lu,
                        "refinement_steps_with_PV": t_pv, "verifier_residual_bounds_total": t_ver}}


def main():
    quick = "--quick" in sys.argv
    n = 50 if not quick else 20
    kappas = [1e1, 1e2, 1e4, 1e6, 1e8, 1e10, 1e12, 1e14, 1e16]
    seeds = (31, 32, 33) if not quick else (31,)
    out = []
    for kappa in kappas:
        for seed in seeds:
            r = run(n, kappa, seed)
            out.append(r)
            print(f"n={n} kappa~{kappa:.0e} (kappa_inf={r['kappa_inf']:.1e}) seed={seed} "
                  f"K={r['K_certified']:.2e} PV doubles every step: {r['PV_at_least_doubles_each_step']} "
                  f"t={ {k: round(v, 3) for k, v in r['seconds'].items()} }", flush=True)
            for row in r["rows"]:
                if row["k"] in (0, 1, 2, 3, 5, 10):
                    print(f"   k={row['k']:2d} true_rel={row['true_rel']:.2e} PV_rel={row['PV_rel']:.2e} "
                          f"(x{row['PV_over_true']:.1e} true) VER_rel={row['VER_rel']:.2e} "
                          f"(x{row['VER_over_true']:.1e}) sound={row['sound_PV'] and row['sound_VER']}", flush=True)
    name = "results/refine_quick.json" if quick else "results/refine.json"
    with open(name, "w") as f:
        json.dump(out, f, indent=1, default=float)
    print("unsound:", [(r["kappa_target"], r["seed"], row["k"]) for r in out for row in r["rows"]
                       if not (row["sound_PV"] and row["sound_VER"])])


if __name__ == "__main__":
    main()
