"""Zero-testing a matrix product through a certified forward-error bound.

Challenge `check-cheaply-vs-accuracy` (exp-framework, 2026-12-02). Not part of
the harness API; not logged to the measurement log.

What it checks
--------------
For integer n x n matrices A, B and a scale s, the 3n x 3n unit upper
triangular matrix

    T(s) = [[I, sA, 0], [0, I, sB], [0, 0, I]]

has the exact inverse

    T(s)^-1 = [[I, -sA, s^2 AB], [0, I, -sB], [0, 0, I]].

So ||T^-1||_inf >= s^2 if AB != 0 (an integer entry of AB is >= 1 in
magnitude), and ||T^-1||_inf <= 1 + s*m if AB = 0, with
m = max(||A||_inf, ||B||_inf). With s > F*(m + 1) + 1 the two cases are
separated by more than the factor F.

In ECA terms (uncertainty section 6.3, Theorem 6.1 with eps_A = 0): take the
problem T x = b with b_hat = 0 carrying an `abs` bound eps_b, and the
candidate x_hat = 0, which is the exact solution for the data used (r = 0).
The worst case of ||x_hat - x*||_inf over all references b* in the ball is
exactly eps_b * ||T^-1||_inf. So any verifier that returns a sound forward
bound for this value, loose by at most a factor F, decides whether AB = 0.

This script runs the harness's own verifiers on such instances:
  - residual-condition-estimate (LAPACK dgecon, O(N^2) given the factors; modelled)
  - residual-approx-inverse     (certified, O(N^3))
  - x-sq0h.residual-cauchy-invnorm (randomized, prob.abs, O(r N^2) given factors; modelled)
and one deterministic O(N^2) certified bound that is not in the harness:
  - the comparison-matrix bound ||<T>^-1 e||_inf >= ||T^-1||_inf (exact here,
    in Python integers), valid for every triangular T.

Usage (from implementation/harness):
    PYTHONPATH=. python3 docs/challenges/check-cheaply-vs-accuracy/ddm_reduction.py [--per-family 100] [--json out.json]

Every random choice comes from numpy's PCG64 with the printed seed; the
randomized verifier's bits come from a SHAKE-256 stream whose seed is fixed
before any instance is generated (so it is independent of A in the sense of
uncertainty Rule 3.1 item 1 for this experiment).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from fractions import Fraction

import numpy as np
from scipy.stats import beta

from sq0h.verifiers import linsolve, prob_invnorm

MASTER_SEED = 20261202
F_TIGHT = 64          # the tightness factor the decision rule assumes
DELTA = 1e-6          # randomized verifier's failure probability
R_PROBES = 16


# ---------------------------------------------------------------------------
# Exact algebra
# ---------------------------------------------------------------------------

def int_matmul(A, B):
    n, k = len(A), len(B[0])
    return [[sum(A[i][t] * B[t][j] for t in range(len(B))) for j in range(k)] for i in range(n)]


def T_int(A, B, s):
    n = len(A)
    N = 3 * n
    T = [[int(i == j) for j in range(N)] for i in range(N)]
    for i in range(n):
        for j in range(n):
            T[i][n + j] = s * A[i][j]
            T[n + i][2 * n + j] = s * B[i][j]
    return T


def Tinv_closed_form(A, B, s):
    n = len(A)
    N = 3 * n
    AB = int_matmul(A, B)
    M = [[int(i == j) for j in range(N)] for i in range(N)]
    for i in range(n):
        for j in range(n):
            M[i][n + j] = -s * A[i][j]
            M[n + i][2 * n + j] = -s * B[i][j]
            M[i][2 * n + j] = s * s * AB[i][j]
    return M


def Tinv_by_back_substitution(T):
    """Exact inverse of a unit upper triangular integer matrix (Fractions)."""
    N = len(T)
    X = [[Fraction(0)] * N for _ in range(N)]
    for col in range(N):
        for i in range(N - 1, -1, -1):
            acc = Fraction(int(i == col))
            for j in range(i + 1, N):
                acc -= T[i][j] * X[j][col]
            X[i][col] = acc / T[i][i]
    return X


def inf_norm(M):
    return max(sum(abs(v) for v in row) for row in M)


def comparison_bound(T):
    """||<T>^-1||_inf for upper triangular T with nonzero diagonal.

    <T> has |t_ii| on the diagonal and -|t_ij| off it; it is a triangular
    M-matrix, so <T>^-1 >= 0, |T^-1| <= <T>^-1 elementwise (Ostrowski), and
    ||<T>^-1||_inf = ||<T>^-1 e||_inf. One back substitution with only
    additions of nonnegative terms: O(N^2) operations, no cancellation. Here
    exact (Python integers; T has unit diagonal); in binary64 rounding every
    operation upward gives a rigorous upper bound with no further analysis.
    """
    N = len(T)
    y = [0] * N
    for i in range(N - 1, -1, -1):
        acc = 1
        for j in range(i + 1, N):
            acc += abs(T[i][j]) * y[j]
        assert abs(T[i][i]) == 1
        y[i] = acc
    return max(y)


# ---------------------------------------------------------------------------
# Instance families
# ---------------------------------------------------------------------------

def fam_zero(rng, n):
    """AB = 0 but |A||B| != 0: A = c (e0 - e1)^T, rows 0 and 1 of B equal."""
    c = rng.integers(-2, 3, size=n)
    c[0] = 1
    w = rng.integers(-2, 3, size=n)
    w[0] = 1
    A = [[0] * n for _ in range(n)]
    for i in range(n):
        A[i][0] = int(c[i])
        A[i][1] = -int(c[i])
    B = [[int(v) for v in rng.integers(-1, 2, size=n)] for _ in range(n)]
    B[0] = [int(v) for v in w]
    B[1] = [int(v) for v in w]
    return A, B


def fam_plain(rng, n):
    """Random entries in {-1, 0, 1}; AB != 0 is checked by the caller."""
    A = [[int(v) for v in rng.integers(-1, 2, size=n)] for _ in range(n)]
    B = [[int(v) for v in rng.integers(-1, 2, size=n)] for _ in range(n)]
    return A, B


def fam_hidden(rng, n, K=2):
    """AB = c w^T != 0 placed where the deterministic probes of a Hager-Higham
    estimator see nothing (reasoned design, then measured):
      - c = e0 - 2 e2 + e4 is orthogonal to e and to the first entries of
        Higham's alternating vector (global indices 1, 3, 5 are equally
        spaced), so (AB)^T e = (AB)^T x_alt = 0;
      - w has two entries +1, -1, so w^T e = 0;
      - row 1 of B is a large positive vector v (A's column 1 is zero, so v
        does not enter AB); it fixes the signs that the -sB^T block induces,
        so that w is orthogonal to the sign probe too, and it pulls the
        estimator's argmax towards block 2.
    Rows 2.. of B carry small random noise (A ignores them)."""
    c = [0] * n
    c[0], c[2], c[4] = 1, -2, 1
    w = [0] * n
    j1, j2 = rng.choice(n, size=2, replace=False)
    w[int(j1)], w[int(j2)] = 1, -1
    v = [K + int(t) for t in rng.integers(0, 2, size=n)]
    A = [[0] * n for _ in range(n)]
    for i in range(n):
        A[i][0] = c[i]
    B = [[0] * n for _ in range(n)]
    B[0] = w
    B[1] = v
    for i in range(2, n):
        B[i] = [int(t) for t in rng.integers(-1, 2, size=n)]
    return A, B


FAMILIES = {"zero": fam_zero, "plain": fam_plain, "hidden": fam_hidden, "hidden_lo": fam_hidden}
#: Families whose scale is NOT chosen to separate AB = 0 from AB != 0 by the
#: factor F: s is only large enough (8 (m + 1)) for the estimator's
#: underestimate to exceed its safety factor. No decision is evaluated.
LOW_SCALE = {"hidden_lo"}


# ---------------------------------------------------------------------------
# Verifiers on one instance
# ---------------------------------------------------------------------------

def run_instance(A, B, s, shake_seed: bytes, separated: bool = True):
    n = len(A)
    N = 3 * n
    Ti = T_int(A, B, s)
    M = Tinv_closed_form(A, B, s)
    true_norm = inf_norm(M)
    AB = int_matmul(A, B)
    ab_zero = all(v == 0 for row in AB for v in row)
    m = max(inf_norm(A), inf_norm(B))
    thresh = F_TIGHT * (1 + s * m)
    assert (s > F_TIGHT * (m + 1) + 1) == separated
    T = np.array(Ti, dtype=np.float64)
    assert all(float(Ti[i][j]) == T[i, j] for i in range(N) for j in range(N))
    zero = np.zeros(N)
    lu = (T.copy(), np.arange(N, dtype=np.int32))   # T is its own LU factor
    out = {"n": n, "N": N, "s": s, "m": m, "AB_zero": ab_zero, "true_inv_norm_inf": true_norm,
           "decision_threshold": thresh}

    # Exact inputs: every route gives eps = 0, because r = 0 and eps_b = 0.
    e0 = linsolve.check(T, zero, zero, "residual-condition-estimate", eps_b=0.0, lu=lu)
    out["exact_inputs_eps_condest"] = e0.eps if e0.kind != "unknown" else None

    eps_b = 1.0
    worst = eps_b * true_norm      # attained by b* = eps_b * sign(row i* of T^-1)
    res = {}
    ce = linsolve.check(T, zero, zero, "residual-condition-estimate", eps_b=eps_b, lu=lu)
    res["condest_dgecon_x10"] = (ce.kind, ce.derivation, ce.eps, ce.evidence.get("inv_norm_estimate_inf"))
    out["condest_refusal"] = ce.reason if ce.kind == "unknown" else ""
    est = ce.evidence.get("inv_norm_estimate_inf")
    out["condest_underestimate_factor"] = (true_norm / est) if est else None
    # n u kappa as the 0.2.0 guard would compute it with the TRUE inverse norm
    out["true_n_u_kappa"] = N * 2.0 ** -53 * true_norm * inf_norm(Ti)
    ai = linsolve.check(T, zero, zero, "residual-approx-inverse", eps_b=eps_b)
    res["approx_inverse"] = (ai.kind, ai.derivation, ai.eps, ai.evidence.get("inv_norm_bound_inf"))
    pr = prob_invnorm.check(T, zero, zero, delta=DELTA, r=R_PROBES, eps_b=eps_b, lu=lu,
                            entropy=prob_invnorm.ShakeStream(shake_seed))
    res["randomized_cauchy"] = (pr.kind, pr.derivation, pr.eps, None)
    cb = comparison_bound(Ti)
    res["comparison_matrix"] = ("abs", "certified", float(cb) * eps_b, cb)

    # Exact inputs, one right-hand side, a wrong candidate. b_hat = 0 (so
    # x* = 0) and x_hat = -T^-1 e_j for a column j where AB e_j != 0: the
    # residual b_hat - T x_hat is exactly e_j and the actual error is
    # ||T^-1 e_j||_inf. No input uncertainty is involved.
    j = next((jj for jj in range(n) if any(AB[i][jj] != 0 for i in range(n))), None)
    if j is not None:
        col = [M[i][2 * n + j] for i in range(N)]
        xh = np.array([-float(v) for v in col])
        assert all(-float(v) == -v for v in col)
        actual = max(abs(v) for v in col)
        single = {}
        c1 = linsolve.check(T, zero, xh, "residual-condition-estimate", lu=lu)
        single["condest_dgecon_x10"] = c1.eps if c1.kind != "unknown" else None
        c2 = linsolve.check(T, zero, xh, "residual-approx-inverse")
        single["approx_inverse"] = c2.eps if c2.kind != "unknown" else None
        c3 = prob_invnorm.check(T, zero, xh, delta=DELTA, r=R_PROBES, lu=lu,
                                entropy=prob_invnorm.ShakeStream(shake_seed + b"/single"))
        single["randomized_cauchy"] = c3.eps if c3.kind != "unknown" else None
        out["single_rhs_exact_inputs"] = {"actual_error": actual, "eps": single,
                                          "sound": {k: (v >= actual) if v is not None else None
                                                    for k, v in single.items()}}

    for k, (kind, der, eps, _) in res.items():
        ok = kind != "unknown" and eps is not None and math.isfinite(eps)
        sound = (eps >= worst) if ok else None
        decided_zero = (eps <= thresh) if (ok and separated) else None
        correct = (decided_zero == ab_zero) if (ok and separated) else None
        out[k] = {"kind": kind, "derivation": der, "eps": eps,
                  "ratio_eps_over_worst": (eps / worst) if ok else None,
                  "sound": sound, "decides_AB_zero": decided_zero, "decision_correct": correct}
    return out


def cp_interval(k, n, level=0.95):
    a = 1 - level
    lo = 0.0 if k == 0 else beta.ppf(a / 2, k, n - k + 1)
    hi = 1.0 if k == n else beta.ppf(1 - a / 2, k + 1, n - k)
    return lo, hi


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-family", type=int, default=100)
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)

    # The closed form, checked against exact back substitution on small cases.
    rng = np.random.default_rng(MASTER_SEED)
    for _ in range(5):
        A, B = fam_plain(rng, 4)
        s = 7
        X = Tinv_by_back_substitution(T_int(A, B, s))
        assert X == [[Fraction(v) for v in row] for row in Tinv_closed_form(A, B, s)]
    print("closed form of T(s)^-1 checked by exact back substitution on 5 random 12x12 cases")

    # The O(N^2) comparison-matrix bound is certified for every triangular T
    # but can be exponentially loose: T = I + (strictly upper ones) has
    # T^-1 = I - (superdiagonal ones), ||T^-1||_inf = 2, while
    # ||<T>^-1||_inf = 2^(N-1).
    for Nn in (10, 30, 60):
        Tu = [[1 if j >= i else 0 for j in range(Nn)] for i in range(Nn)]
        Xu = Tinv_by_back_substitution(Tu)
        print(f"comparison bound on I + strict-upper-ones, N = {Nn}: ||T^-1||_inf = {inf_norm(Xu)}, "
              f"bound = {comparison_bound(Tu)} (= 2^{Nn - 1}: {comparison_bound(Tu) == 2 ** (Nn - 1)})")

    n = args.n
    shake_master = hashlib.sha256(b"ddm-reduction/" + str(MASTER_SEED).encode()).digest()
    rows = []
    for fam, gen in FAMILIES.items():
        rng = np.random.default_rng([MASTER_SEED, list(FAMILIES).index(fam)])
        made = 0
        while made < args.per_family:
            A, B = gen(rng, n)
            AB = int_matmul(A, B)
            ab_zero = all(v == 0 for row in AB for v in row)
            if fam == "zero":
                assert ab_zero
            elif ab_zero:
                continue
            m = max(inf_norm(A), inf_norm(B))
            if fam in LOW_SCALE:
                s = 1 << math.ceil(math.log2(8 * (m + 1)))
            else:
                s = 1 << math.ceil(math.log2(F_TIGHT * (m + 1) + 2))
            seed = shake_master + fam.encode() + made.to_bytes(4, "little")
            r = run_instance(A, B, s, seed, separated=fam not in LOW_SCALE)
            r["family"] = fam
            rows.append(r)
            made += 1

    methods = ["condest_dgecon_x10", "comparison_matrix", "randomized_cauchy", "approx_inverse"]
    summary = {}
    print(f"\nN = 3n = {3 * n}, F = {F_TIGHT}, delta = {DELTA}, r = {R_PROBES}, eps_b = 1, "
          f"x_hat = 0 exact for b_hat = 0; {args.per_family} instances per family")
    ex = [r["exact_inputs_eps_condest"] for r in rows if r["exact_inputs_eps_condest"] is not None]
    print(f"exact inputs (eps_b = 0), condest route: applicable {len(ex)}/{len(rows)}, max eps = {max(ex) if ex else None}")
    for fam in FAMILIES:
        fr = [r for r in rows if r["family"] == fam]
        print(f"\nfamily {fam}: AB = 0 in {sum(r['AB_zero'] for r in fr)}/{len(fr)}; "
              f"s in {sorted(set(r['s'] for r in fr))}; median ||T^-1||_inf = "
              f"{float(np.median([r['true_inv_norm_inf'] for r in fr])):.4g}")
        sr = [r["single_rhs_exact_inputs"] for r in fr if "single_rhs_exact_inputs" in r]
        if sr:
            parts = []
            for meth in ("condest_dgecon_x10", "randomized_cauchy", "approx_inverse"):
                vals = [x["sound"][meth] for x in sr if x["sound"][meth] is not None]
                parts.append(f"{meth} unsound {sum(1 for v in vals if not v)}/{len(vals)} applicable")
            print("  exact inputs, one rhs, wrong candidate in a hidden direction: " + "; ".join(parts))
        uf = [r["condest_underestimate_factor"] for r in fr if r["condest_underestimate_factor"]]
        byp = sum(1 for r in fr if r["condest_refusal"] == "" and r["true_n_u_kappa"] >= 2.0 ** -7)
        if uf:
            print(f"  dgecon underestimate factor ||T^-1|| / estimate: min {min(uf):.3g} med {np.median(uf):.3g} "
                  f"max {max(uf):.3g}; refused {sum(1 for r in fr if r['condest_refusal'])}/{len(fr)}; "
                  f"guard n u kappa >= 2^-7 bypassed (true kappa over the limit, not refused) {byp}/{len(fr)}")
        for meth in methods:
            app = [r[meth] for r in fr if r[meth]["sound"] is not None]
            k_uns = sum(1 for x in app if not x["sound"])
            k_wrong = sum(1 for x in app if x["decision_correct"] is False)
            ratios = [x["ratio_eps_over_worst"] for x in app]
            lo, hi = cp_interval(k_uns, len(app)) if app else (None, None)
            wlo, whi = cp_interval(k_wrong, len(app)) if app else (None, None)
            summary[(fam, meth)] = dict(applicable=len(app), unsound=k_uns, unsound_ci=(lo, hi),
                                        wrong_decision=k_wrong, wrong_ci=(wlo, whi),
                                        ratio_min=min(ratios) if ratios else None,
                                        ratio_median=float(np.median(ratios)) if ratios else None,
                                        ratio_max=max(ratios) if ratios else None)
            if app:
                dec = ("AB=0 decision n/a (scale not separating)" if fam in LOW_SCALE else
                       f"wrong AB=0 decision {k_wrong:3d} [CP95 {wlo:.3f}, {whi:.3f}]")
                print(f"  {meth:22s} applicable {len(app):3d}/{len(fr)}  unsound {k_uns:3d} "
                      f"[CP95 {lo:.3f}, {hi:.3f}]  {dec}  "
                      f"eps/worst min {min(ratios):.3g} med {np.median(ratios):.3g} max {max(ratios):.3g}")
            else:
                print(f"  {meth:22s} applicable 0/{len(fr)}")
    if args.json:
        with open(args.json, "w") as fh:
            json.dump({"rows": rows, "summary": {f"{k[0]}/{k[1]}": v for k, v in summary.items()},
                       "params": {"n": n, "F": F_TIGHT, "delta": DELTA, "r": R_PROBES,
                                  "master_seed": MASTER_SEED}}, fh, indent=1, default=str)
    return summary


if __name__ == "__main__":
    main()
