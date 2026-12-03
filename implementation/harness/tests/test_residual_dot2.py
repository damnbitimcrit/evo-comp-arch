"""Doubled-precision residual verifier (sq0h.verifiers.residual_dot2).

Soundness of the residual bound (Theorem D1, docs/residual-dot2.md) against
the exact rational residual (fractions.Fraction), soundness of the forward and
backward statements on public dev instances, and tightness against the
binary64 route. Only public dev workloads and synthetic inputs are used; the
held-out set is never touched.

Sample size of the random soundness test. The trials are the *applicable*
cases (H1-H3 hold, so a bound is computed): an inapplicable case cannot violate
the bound. The target is a one-sided 95% Clopper-Pearson upper bound of 1e-3 on
the per-case violation rate, which needs stats.zero_failure_sample_size(1e-3)
= 2,995 applicable cases with zero violations. Review dot2-proof F2
(2026-12-02): the earlier N_CASES = 3,000 left 2,942 applicable cases, so its
bound was 1.02e-3, not the 1.0e-3 stated. N_CASES is now 3,060 (255 per
family), which gives 3,002 applicable cases; the test computes the bound on the
applicable count and asserts that it meets the target. The bound is on the
violation rate averaged over the twelve families, weighted by their applicable
counts, under this generator only. It supports the proof; it does not replace
it.

Power. The random test has almost no power against some planted defects in the
bound: in the review's mutant table (docs/reviews/dot2-proof.md section 3) it
detected a dropped u * sum|t_j| term in 8 of 2,942 cases and never detected a
flag threshold moved one binade in the unsound direction. Deterministic
regression tests below carry those classes (test_sigma_t_witness_row,
test_flag_threshold_boundary_pairs). Killing planted defects measures test
power for those defect classes only; it does not show the code is free of
defects.

The case generator lives in sq0h.verifiers.dot2_families, which also prints the
per-family tightness numbers that docs/residual-dot2.md section 7.1 cites
(review dot2-proof F7), so the test and those numbers draw the same cases.
"""
from __future__ import annotations

import json
import math
import os
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import numpy as np
import pytest

from sq0h import ba64, stats
from sq0h.verifiers import linsolve as L
from sq0h.verifiers import residual_dot2 as D
from sq0h.verifiers.dot2_families import FAMILIES, N_CASES, SEED, make_case
from sq0h.workloads import linsys, sets

HERE = os.path.dirname(os.path.abspath(__file__))
U = 2.0 ** -53
ETA = 2.0 ** -1074
#: Target of the soundness test: one-sided 95% CP upper bound on the per-case
#: violation rate, over the applicable cases.
P_MAX = 1e-3


# ----------------------------------------------------------------------------
# Exact references
# ----------------------------------------------------------------------------

def F(v) -> Fraction:
    return Fraction(float(v))


def exact_residual(A, b, x) -> list[Fraction]:
    xs = [F(v) for v in np.asarray(x).tolist()]
    out = []
    for i in range(A.shape[0]):
        acc = F(b[i])
        for a, xv in zip(A[i].tolist(), xs):
            if a != 0.0 and xv != 0:
                acc -= Fraction(a) * xv
        out.append(acc)
    return out


def exact_hypotheses(A, b, x):
    """H2 and the exact value of ||A||_inf ||x||_inf + ||b||_inf (H3 uses an
    upward-rounded copy of it)."""
    h2 = float(np.max(np.abs(A))) <= 2.0 ** 995 and float(np.max(np.abs(x))) <= 2.0 ** 995
    An = max(sum(abs(Fraction(v)) for v in row) for row in A.tolist())
    K = An * max(abs(F(v)) for v in x) + max(abs(F(v)) for v in b)
    return h2, K


def gamma_exact(k: int) -> Fraction:
    return Fraction(k) * Fraction(U) / (1 - Fraction(k) * Fraction(U))


# ----------------------------------------------------------------------------
# Literal transcriptions of ORO's algorithms (scalar Python floats, binary64 RN)
# ----------------------------------------------------------------------------

def _two_sum(a, b):
    x = a + b
    z = x - a
    return x, (a - (x - z)) + (b - z)


def _split(a):
    c = 134217729.0 * a
    x = c - (c - a)
    return x, a - x


def _two_prod(a, b):
    x = a * b
    a1, a2 = _split(a)
    b1, b2 = _split(b)
    return x, a2 * b2 - (((x - a1 * b1) - a2 * b1) - a1 * b2)


def oro_dot2err(xv, yv):
    """ORO Algorithm 5.8 (Dot2Err), transcribed: returns (res, err) with
    res - err <= x^T y <= res + err (Corollary 5.9), assuming no overflow."""
    n = len(xv)
    eps, eta = U, ETA
    assert 2 * n * eps < 1
    p, s = _two_prod(xv[0], yv[0])
    e = abs(s)
    for i in range(1, n):
        h, r = _two_prod(xv[i], yv[i])
        p, q = _two_sum(p, h)
        t = q + r
        s = s + t
        e = e + abs(t)
    res = p + s
    delta = (n * eps) / (1 - 2 * n * eps)
    alpha = eps * abs(res) + (delta * e + 3 * eta / eps)
    return res, alpha / (1 - 2 * eps)


def transcribe_row(a_row, x, b_i, flagged=frozenset()):
    """Scalar transcription of docs/residual-dot2.md section 3 for one row:
    the intermediates h_j, e_j (zeroed for j in `flagged`), t_j, s_j and r_hat_i.
    `flagged` is given by the caller, so a test can also evaluate a mutant that
    does not flag a product the module flags."""
    p = float(b_i)
    hs, ts, ss = [], [], []
    s = 0.0
    for j, (a, xv) in enumerate(zip(a_row, x)):
        h, e = _two_prod(float(a), float(xv))
        if j in flagged:
            e = 0.0
        p, q = _two_sum(p, -h)
        t = q - e
        s = t if j == 0 else s + t
        hs.append(h)
        ts.append(t)
        ss.append(s)
    return {"h": hs, "t": ts, "s": ss, "p": p, "rhat": p + s, "flagged": frozenset(flagged)}


def d1_bound_exact(row, drop=()) -> Fraction:
    """Theorem D1's bound for a transcribed row, in exact arithmetic (no BA64
    rounding, so no extra ulps can mask a missing term). `drop` names terms to
    leave out, to evaluate a planted defect: 'rhat', 't', 's', 'F', 'eta'."""
    u = Fraction(U)
    tot = Fraction(0)
    if "rhat" not in drop:
        tot += u * abs(F(row["rhat"]))
    if "t" not in drop:
        tot += u * sum((abs(F(t)) for t in row["t"]), Fraction(0))
    if "s" not in drop:
        tot += u * sum((abs(F(s)) for s in row["s"][1:]), Fraction(0))
    if "F" not in drop:
        tot += u * sum((abs(F(row["h"][j])) for j in row["flagged"]), Fraction(0))
    if "eta" not in drop:
        tot += len(row["flagged"]) * Fraction(ETA)
    return tot


def d1_err_ba64(row) -> float:
    """err_i evaluated in BA64 in the order of docs/residual-dot2.md section 5,
    'Evaluation in BA64', steps 1-4, with the scalar ba64 operations."""
    t, s = row["t"], row["s"]
    acc = abs(t[0])
    for j in range(1, len(t)):
        acc = ba64.add_up(ba64.add_up(acc, abs(t[j])), abs(s[j]))
    acc = ba64.add_up(acc, abs(row["rhat"]))
    err = ba64.mul_up(U, acc)
    fl = sorted(row["flagged"])
    if fl:
        S = abs(row["h"][fl[0]])
        for j in fl[1:]:
            S = ba64.add_up(S, abs(row["h"][j]))
        err = ba64.add_up(err, ba64.add_up(ba64.mul_up(U, S), len(fl) * ETA))
    return err


def d1_err_ba64_formula_order(row) -> float:
    """The same bound evaluated in Rule 7.1 item 3's canonical order of D1's
    formula as written: |r_hat|, then sum |t_j|, then sum_{j>=2} |s_j| (no
    flagged products). Sound too, but not the module's order (review dot2-proof
    F8)."""
    acc = abs(row["rhat"])
    for t in row["t"]:
        acc = ba64.add_up(acc, abs(t))
    for s in row["s"][1:]:
        acc = ba64.add_up(acc, abs(s))
    return ba64.mul_up(U, acc)


# ----------------------------------------------------------------------------
# Residual bound soundness
# ----------------------------------------------------------------------------

def test_zero_failure_sample_size_justification():
    """The target needs 2,995 applicable cases. N_CASES leaves room for the
    inapplicable ones; the applicable count itself is asserted in
    test_residual_bound_sound_random, which knows it."""
    need = stats.zero_failure_sample_size(P_MAX)
    assert need == 2995 and need <= N_CASES
    assert stats.proportion_ci(0, need, sides="upper").hi <= P_MAX
    # the denominator matters: the earlier 2,942 applicable cases missed the target (dot2-proof F2)
    assert stats.proportion_ci(0, 2942, sides="upper").hi > P_MAX


def test_eft_probes_and_fp_mode():
    ba64.check_fp_mode()
    rep = D.check_eft()
    assert rep and all(rep.values())


def test_two_product_exact_when_not_flagged():
    """Lemma D2: unflagged products are exact under gradual underflow."""
    rng = np.random.default_rng(11)
    k = 20000
    a = rng.standard_normal(k) * 2.0 ** rng.integers(-1074, 600, k)
    x = rng.standard_normal(k) * 2.0 ** rng.integers(-1074, 400, k)
    a[::97] = rng.integers(-(2 ** 52), 2 ** 52, a[::97].size) * 2.0 ** -1074   # subnormal factors
    keep = (np.abs(a) <= 2.0 ** 995) & (np.abs(x) <= 2.0 ** 995) & (np.abs(a * x) <= 2.0 ** 1016)
    a, x = a[keep], x[keep]
    with np.errstate(over="raise", invalid="raise"):
        h, e = D.two_product(a, x)
    flag = (a != 0) & (x != 0) & ((D.ulp_exponent(a) + D.ulp_exponent(x)) < -1074)
    exact_unflagged = inexact_flagged = 0
    for ai, xi, hi, ei, fl in zip(a.tolist(), x.tolist(), h.tolist(), e.tolist(), flag.tolist()):
        ok = Fraction(ai) * Fraction(xi) == Fraction(hi) + Fraction(ei)
        if not fl:
            assert ok, (ai.hex(), xi.hex())
            exact_unflagged += 1
        else:
            inexact_flagged += not ok
            # the term used for flagged products covers the product's rounding error
            assert abs(Fraction(ai) * Fraction(xi) - Fraction(hi)) <= Fraction(U) * abs(Fraction(hi)) + Fraction(ETA)
    assert exact_unflagged > 1000
    assert inexact_flagged > 0     # the flag is not vacuous: some flagged products are not exact


def test_flag_matrix_matches_scalar_rule():
    rng = np.random.default_rng(5)
    A = rng.standard_normal((7, 9)) * 2.0 ** rng.integers(-1074, 0, (7, 9))
    x = rng.standard_normal(9) * 2.0 ** rng.integers(-600, 0, 9)
    A[0, 0] = 0.0
    x[3] = -0.0
    Fm = D.underflow_flags(A, x)
    for i in range(7):
        for j in range(9):
            a, v = float(A[i, j]), float(x[j])
            if a == 0 or v == 0:
                assert not Fm[i, j]
                continue
            ga = max(math.frexp(a)[1] - 53, -1074)
            gx = max(math.frexp(v)[1] - 53, -1074)
            assert Fm[i, j] == (ga + gx < -1074)


def test_residual_bound_sound_random():
    """Theorem D1 against the exact rational residual on N_CASES random cases,
    sizes 1..40, twelve families (scalings, subnormal range, near overflow,
    adversarial cancellation). Records tightness against the binary64 bound.

    The Clopper-Pearson bound is computed over the applicable cases, the only
    ones that can violate the bound (review dot2-proof F2), and the test asserts
    that their number meets the sample-size target."""
    rng = np.random.default_rng(SEED)
    per_fam = Counter()
    inapplicable = Counter()
    flagged_cases = Counter()
    violations = []
    oro55_violations = []
    ratio_b64 = []          # binary64 bound / dot2 bound, square and rect cases with both finite
    dot2_over_b64 = 0       # cases where the dot2 bound exceeds the binary64 bound by more than 4u
    tiny_cmp = []           # binary64 / dot2 where the binary64 bound is below 2^-1000
    oro_cmp = []            # our err / ORO Dot2Err err, rows of a subset
    oro_rhat_mismatch = 0
    oro_enclosure_fail = 0
    for k in range(N_CASES):
        fam, A, b, x = make_case(rng, k)
        per_fam[fam] += 1
        h2, K = exact_hypotheses(A, b, x)
        try:
            res = D.residual_dot2(A, b, x)
        except ba64.Inapplicable:
            # inapplicable only when a hypothesis fails (up to the upward rounding of K)
            assert (not h2) or K > Fraction(2.0 ** 1016) * (1 - Fraction(1, 2 ** 40)), (fam, k)
            inapplicable[fam] += 1
            continue
        assert h2 and K <= Fraction(2.0 ** 1016), (fam, k)
        if res.flagged_products:
            flagged_cases[fam] += 1
        r = exact_residual(A, b, x)
        n = A.shape[1]
        rnorm = max(abs(v) for v in r)
        for i, ri in enumerate(r):
            if abs(ri - F(res.rhat[i])) > F(res.err[i]):
                violations.append((fam, k, i))
        if rnorm > F(res.norm_bound_inf):
            violations.append((fam, k, "norm"))
        # ORO Proposition 5.5 (with its underflow term), rows without flagged products
        Fl = D.underflow_flags(A, x)
        g2 = gamma_exact(n + 1) ** 2
        xs = [F(v) for v in x]
        for i, ri in enumerate(r):
            if Fl[i].any():
                continue
            Ni = abs(F(b[i])) + sum(abs(F(a)) * abs(xv) for a, xv in zip(A[i].tolist(), xs))
            if abs(ri - F(res.rhat[i])) > Fraction(U) * abs(ri) + g2 * Ni + 5 * (n + 1) * Fraction(ETA):
                oro55_violations.append((fam, k, i))
        # binary64 route on the same inputs. Below 2^-1000 both bounds are a few
        # hundred eta of upward roundings, and the comparison is reported, not asserted.
        b64 = ba64.residual_norm_bound_inf(A, b, x)
        if math.isfinite(b64) and res.norm_bound_inf > 0:
            ratio_b64.append(b64 / res.norm_bound_inf)
            if b64 >= 2.0 ** -1000:
                if res.norm_bound_inf > b64 * (1 + 4 * U):
                    dot2_over_b64 += 1
            else:
                tiny_cmp.append(b64 / res.norm_bound_inf)
        # literal ORO Dot2 / Dot2Err on (b_i, a_i) . (1, -x), every 6th case
        if k % 6 == 0 and float(np.max(np.abs(b))) <= 2.0 ** 995:
            for i in range(A.shape[0]):
                uv = [float(b[i])] + A[i].tolist()
                yv = [1.0] + [-v for v in x.tolist()]
                res_o, err_o = oro_dot2err(uv, yv)
                if not Fl[i].any() and res_o != float(res.rhat[i]):
                    oro_rhat_mismatch += 1
                if abs(r[i] - F(res_o)) > F(err_o):
                    oro_enclosure_fail += 1
                if err_o > 0:
                    oro_cmp.append(float(res.err[i]) / err_o)
    applicable = N_CASES - sum(inapplicable.values())
    violating_cases = len({(fam, k) for fam, k, _ in violations})
    cp_upper = stats.proportion_ci(violating_cases, applicable, sides="upper").hi
    summary = {
        "cases": N_CASES, "applicable": applicable, "per_family": dict(per_fam), "inapplicable": dict(inapplicable),
        "cases_with_flagged_products": dict(flagged_cases), "violations": len(violations),
        "violating_cases": violating_cases, "cp95_upper_per_applicable_case": cp_upper,
        "oro_prop55_violations": len(oro55_violations),
        "ratio_b64_over_dot2": {"count": len(ratio_b64), "min": min(ratio_b64), "median": float(np.median(ratio_b64)),
                                "max": max(ratio_b64)},
        "dot2_bound_above_b64_by_more_than_4u": dot2_over_b64,
        "ratio_b64_over_dot2_below_2^-1000": ({"count": len(tiny_cmp), "min": min(tiny_cmp),
                                               "median": float(np.median(tiny_cmp))} if tiny_cmp else None),
        "err_ours_over_oro_dot2err": {"count": len(oro_cmp), "median": float(np.median(oro_cmp)), "max": max(oro_cmp)},
        "oro_rhat_mismatch": oro_rhat_mismatch, "oro_enclosure_fail": oro_enclosure_fail,
    }
    print("\nresidual_dot2 soundness summary:", json.dumps(summary, default=float))
    assert not violations, violations[:10]
    assert not oro55_violations, oro55_violations[:10]
    assert oro_rhat_mismatch == 0 and oro_enclosure_fail == 0
    # the sample-size justification holds for the trials that count (dot2-proof F2)
    assert applicable >= stats.zero_failure_sample_size(P_MAX), applicable
    assert cp_upper <= P_MAX, cp_upper
    # the test is not vacuous: every family has applicable cases, flagged products occur,
    # and the hypotheses are exercised on both sides
    for fam in FAMILIES:
        assert per_fam[fam] - inapplicable[fam] >= 0.5 * per_fam[fam] or fam in ("mixed-range", "near-overflow"), fam
    assert per_fam["near-overflow"] - inapplicable["near-overflow"] > 0 and inapplicable["near-overflow"] > 0
    assert inapplicable["mixed-range"] > 0 and per_fam["mixed-range"] - inapplicable["mixed-range"] > 0
    assert flagged_cases["subnormal"] > 0 and flagged_cases["deep-subnormal"] > 0
    assert dot2_over_b64 == 0


def test_rhat_equals_oro_dot2():
    """Without flagged products, r_hat is ORO Algorithm 5.3 on (b_i, a_i).(1, -x)."""
    rng = np.random.default_rng(3)
    for _ in range(50):
        n = int(rng.integers(1, 30))
        A = rng.standard_normal((n, n)) * 2.0 ** rng.integers(-60, 61, (n, n))
        x = rng.standard_normal(n)
        b = A @ x
        res = D.residual_dot2(A, b, x)
        assert res.flagged_products == 0
        for i in range(n):
            ro, _ = oro_dot2err([float(b[i])] + A[i].tolist(), [1.0] + [-v for v in x.tolist()])
            assert ro == float(res.rhat[i])


def test_underflow_term_needed():
    """uncertainty.md 6.3's example: products that round to 0. r_hat = 0, r != 0;
    the flagged-product term is what covers it."""
    n = 8
    A = np.full((1, n), 2.0 ** -500)
    x = np.full(n, 2.0 ** -575 * (1 - 2.0 ** -52))
    b = np.zeros(1)
    res = D.residual_dot2(A, b, x)
    r = exact_residual(A, b, x)[0]
    assert r != 0 and float(res.rhat[0]) == 0.0
    assert res.flagged_products == n
    assert abs(r) <= F(res.err[0])
    # without the flagged term the bound would be u * 0: too small
    assert F(ba64.vmul_up(U, np.zeros(1))[0]) < abs(r)


# ----------------------------------------------------------------------------
# Deterministic regressions for defect classes the random test cannot see
# (review dot2-proof F3, docs/reviews/dot2-proof.md sections 1 and 3)
# ----------------------------------------------------------------------------

#: A 1 x 2 row with no flagged products that needs the u * sum_j |t_j| term
#: [source: docs/reviews/dot2-proof.md section 1, "Each term is needed"]. In it
#: p_2 = 0, and t_1 and t_2 nearly cancel in s_2.
SIGMA_T_WITNESS = {
    "b": float.fromhex("0x1.4036081c9cd9dp+0"),
    "a": (float.fromhex("0x1.f25e669ef9159p+0"), float.fromhex("0x1.937262b3b4543p-1")),
    "x": (float.fromhex("0x1.30774cfc107dcp-6"), float.fromhex("0x1.8a9d86c0790dep+0")),
}


def test_sigma_t_witness_row():
    """Dropping u * sum|t_j| from Theorem D1 makes the bound fall below the exact
    error on this row. The random test detected that planted defect in 8 of
    2,942 cases, and the review's adversarial families in none (dot2-proof
    section 3); this row detects it deterministically. The bound without the
    term is recomputed here in exact arithmetic, so no BA64 ulp can mask it."""
    w = SIGMA_T_WITNESS
    A, b, x = np.array([w["a"]]), np.array([w["b"]]), np.array(w["x"])
    res = D.residual_dot2(A, b, x)
    assert res.flagged_products == 0
    row = transcribe_row(w["a"], w["x"], w["b"])
    # the transcription is the module's algorithm and BA64 evaluation, bit for bit
    assert ba64.bits_of(row["rhat"]) == ba64.bits_of(float(res.rhat[0]))
    assert ba64.bits_of(d1_err_ba64(row)) == ba64.bits_of(float(res.err[0]))
    # the cancellation the witness relies on
    assert row["p"] == 0.0
    assert abs(row["s"][1]) < abs(row["t"][0]) / 8 and row["t"][0] * row["t"][1] < 0
    r = exact_residual(A, b, x)[0]
    gap = abs(r - F(row["rhat"]))
    full = d1_bound_exact(row)
    without_t = d1_bound_exact(row, drop=("t",))
    assert gap <= full <= F(res.err[0])        # Theorem D1, exactly and as evaluated
    assert gap > without_t, (float(gap), float(without_t))   # the planted defect is detected
    # the values the review reports
    assert (f"{float(gap):.3g}", f"{float(without_t):.3g}", f"{float(res.err[0]):.3g}") == \
        ("3.08e-33", "2.48e-33", "2.46e-32")


def _boundary_pairs(rng, g: int, k: int):
    """k pairs (a, x) with ulp(a) ulp(x) = 2^g exactly, g in {-1074, -1075}:
    half normal x normal, with exponents spread over the whole range allowed;
    a quarter subnormal a times x with ulp(x) = 2^(g + 1074); a quarter with
    extreme significands (1, 1 + 2^-52, 1.5, 2 - 2^-52). Random signs."""
    def sig(m):
        return 1.0 + rng.integers(0, 2 ** 52, m) * 2.0 ** -52
    s = g + 104                                  # (E_a - 52) + (E_x - 52) = g for normal factors
    lo, hi = max(-1022, s - 52), min(52, s + 1022)
    m1, m2 = k // 2, k // 4
    m3 = k - m1 - m2
    Ea = rng.integers(lo, hi + 1, m1)
    a1, x1 = sig(m1) * np.ldexp(1.0, Ea), sig(m1) * np.ldexp(1.0, s - Ea)
    a2 = rng.integers(1, 2 ** 52, m2) * 2.0 ** -1074           # subnormal: ulp 2^-1074
    x2 = sig(m2) * 2.0 ** (g + 1074 + 52)
    ext = np.array([1.0, 1.0 + 2.0 ** -52, 1.5, 2.0 - 2.0 ** -52])
    Ea = rng.integers(lo, hi + 1, m3)
    a3 = ext[rng.integers(0, 4, m3)] * np.ldexp(1.0, Ea)
    x3 = ext[rng.integers(0, 4, m3)] * np.ldexp(1.0, s - Ea)
    a, x = np.concatenate([a1, a2, a3]), np.concatenate([x1, x2, x3])
    sgn = rng.choice([-1.0, 1.0], (2, a.size))
    return a * sgn[0], x * sgn[1]


def test_flag_threshold_boundary_pairs():
    """The flag rule ulp(a) ulp(x) < 2^-1074 sits exactly at the boundary
    (Lemma D2). At 2^-1074 every product must be exact and unflagged; at 2^-1075
    every product must be flagged, and some are inexact. Moving the threshold
    one binade in the unsound direction was never detected by the random test
    or the review's adversarial families (dot2-proof section 3); here it is
    detected twice: by the flag assertion, and by the exact evaluation of that
    mutant (product left unflagged, its inexact low part kept, no flagged term)
    on rows b = fl(a x), which must violate.

    Zero inexact products among the 2,003 pairs at 2^-1074 checks the
    implementation on these pairs; Lemma D2 is the argument. Read as a rate it
    would only bound inexactness by about 1.5e-3 (one-sided 95% CP) for this
    pair generator."""
    rng = np.random.default_rng(1074)
    # hand-picked pairs first: the EFT probe's subnormal pair, and the extreme corners
    fixed = {-1074: [(3.0 * 2.0 ** -1074, 2.0 ** 52 + 1.0), (2.0 ** -1074, 2.0 ** 53 - 1.0),
                     ((2.0 - 2.0 ** -52) * 2.0 ** -1022, (2.0 - 2.0 ** -52) * 2.0 ** 52)],
             -1075: [(3.0 * 2.0 ** -1074, 2.0 ** 51 + 1.0), (2.0 ** -1074, 2.0 ** 52 - 1.0),
                     ((2.0 - 2.0 ** -52) * 2.0 ** -1022, (2.0 - 2.0 ** -52) * 2.0 ** 51)]}
    counts = {}
    for g in (-1074, -1075):
        a, x = _boundary_pairs(rng, g, 2000)
        a = np.concatenate([[p[0] for p in fixed[g]], a])
        x = np.concatenate([[p[1] for p in fixed[g]], x])
        assert np.all(D.ulp_exponent(a) + D.ulp_exponent(x) == g)
        flags = np.array([D.underflow_flags(np.array([[ai]]), np.array([xi]))[0, 0] for ai, xi in zip(a, x)])
        with np.errstate(over="raise", invalid="raise", under="ignore"):
            h, e = D.two_product(a, x)
        inexact = module_viol = mutant_viol = 0
        for ai, xi, hi, ei in zip(a.tolist(), x.tolist(), h.tolist(), e.tolist()):
            prod = F(ai) * F(xi)
            exact = prod == F(hi) + F(ei)
            inexact += not exact
            if g == -1075:
                # the term used for flagged products covers the product's rounding error
                assert abs(prod - F(hi)) <= Fraction(U) * abs(F(hi)) + Fraction(ETA)
            # row [a] x = [x], b = fl(a x): r = fl(a x) - a x is the product's own rounding error
            res = D.residual_dot2(np.array([[ai]]), np.array([hi]), np.array([xi]))
            r = F(hi) - prod
            module_viol += abs(r - F(res.rhat[0])) > F(res.err[0])
            assert res.flagged_products == (1 if g == -1075 else 0)
            # mutant: the product is not flagged (threshold one binade lower)
            mut = transcribe_row([ai], [xi], hi, flagged=frozenset())
            mutant_viol += abs(r - F(mut["rhat"])) > d1_bound_exact(mut)
        counts[g] = {"pairs": len(a), "flagged": int(flags.sum()), "inexact": inexact,
                     "module_violations": module_viol, "mutant_violations": mutant_viol}
    print("\nflag boundary:", counts)
    c74, c75 = counts[-1074], counts[-1075]
    assert c74["flagged"] == 0 and c74["inexact"] == 0          # exact and unflagged (Lemma D2)
    assert c74["module_violations"] == 0 and c74["mutant_violations"] == 0
    assert c75["flagged"] == c75["pairs"]                       # flagged
    assert c75["inexact"] > 0 and c75["mutant_violations"] > 0  # and the flag is needed
    assert c75["module_violations"] == 0


def test_flagged_products_are_below_2_969():
    """docs/residual-dot2.md section 4: a flagged product has |a x| < 2^-968.
    Over every pair of binary64 exponents E_a, E_x (2^E <= |v| < 2^(E+1)),
    ulp(a) ulp(x) < 2^-1074 implies E_a + E_x < -970, also for subnormal
    factors, because ulp(v) >= 2^(E_v - 52) for every nonzero v (review
    dot2-proof F5). So |a x| < 2^-969; with a subnormal factor, < 2^-970."""
    E = np.arange(-1074, 1024)
    ue = np.maximum(E - 52, -1074)
    Ea, Ex = np.meshgrid(E, E, indexing="ij")
    flagged = (ue[:, None] + ue[None, :]) < -1074
    assert np.all((Ea + Ex)[flagged] < -970)
    assert int((Ea + Ex + 2)[flagged].max()) == -969
    assert int((Ea + Ex + 2)[flagged & (Ea < -1022)].max()) == -970


def test_ba64_evaluation_order_is_documented_steps():
    """review dot2-proof F8: the module evaluates err_i in the order of
    docs/residual-dot2.md section 5, 'Evaluation in BA64', steps 1-4
    (interleaved |t_j| and |s_j|, then |r_hat_i|, then the flagged term), bit
    for bit. Rule 7.1's canonical order of D1's formula as written (|r_hat|,
    then sum|t|, then sum|s|) is also sound but gives different bits on some
    rows, so a profile must name the step order (section 9.1)."""
    rng = np.random.default_rng(20261203)
    rows = flagged_rows = differ = 0
    for k in range(240):
        _, A, b, x = make_case(rng, k)
        try:
            res = D.residual_dot2(A, b, x)
        except ba64.Inapplicable:
            continue
        Fl = D.underflow_flags(A, x)
        for i in range(A.shape[0]):
            fl = frozenset(np.flatnonzero(Fl[i]).tolist())
            row = transcribe_row(A[i].tolist(), x.tolist(), b[i], fl)
            assert ba64.bits_of(row["rhat"]) == ba64.bits_of(float(res.rhat[i])), (k, i)
            assert ba64.bits_of(d1_err_ba64(row)) == ba64.bits_of(float(res.err[i])), (k, i)
            rows += 1
            flagged_rows += bool(fl)
            if not fl and d1_err_ba64_formula_order(row) != float(res.err[i]):
                differ += 1
    print(f"\nBA64 order: {rows} rows bit-identical ({flagged_rows} with flagged products); "
          f"formula order differs on {differ}")
    assert rows > 1000 and flagged_rows > 50 and differ > 0


def _rounding_term_over_u2N(n: int) -> Fraction:
    """(err - u |r_hat|) / (u^2 N) on one row b = 1, a_1j = 1, x_j = 0.75 * 2^-53
    (the construction of tests/test_review_oro-source-check.py): t_j = 2^-55 and
    s_j = j 2^-55 exactly."""
    res = D.residual_dot2(np.ones((1, n)), np.array([1.0]), np.full(n, 0.75 * 2.0 ** -53))
    N = 1 + n * F(0.75 * 2.0 ** -53)
    term = F(res.err[0]) - Fraction(U) * abs(F(res.rhat[0]))
    return term / (Fraction(U) ** 2 * N)


def test_rounding_term_order_is_n2_u2():
    """Review oro-source-check R1 / dot2-proof F4: beyond u |r_hat_i|, the
    residual's rounding term is O(n^2 u^2) N_i in the worst case, not linear in
    n. On this row it is at least n(n+1)/8 u^2 N for n = 40, 400, 4000. The
    module docstring, the descriptor (docstring and precision_note) and the
    design note must say n^2; the wrong linear-in-n wording must not come back."""
    for n in (40, 400, 4000):
        c = _rounding_term_over_u2N(n)
        assert c >= Fraction(n * (n + 1), 8), (n, float(c))
        assert c <= Fraction(n * (n + 1), 8) + n + 8, (n, float(c))   # and not much more on this row
    assert "O(n^2 u^2)" in D.__doc__ and "O(n^2 u^2)" in D.descriptor.__doc__
    assert "n^2" in D.descriptor()["advisory"]["precision_note"]
    with open(D.__file__, encoding="utf-8") as f:
        src = f.read()
    with open(os.path.join(HERE, os.pardir, "docs", "residual-dot2.md"), encoding="utf-8") as f:
        doc = f.read()
    wrong = re.compile(r"O\(n u\^?2\)|O\(n u²\)|order `n u²`")
    assert not wrong.search(src) and not wrong.search(doc), (wrong.findall(src), wrong.findall(doc))


def test_hypotheses_inapplicable_give_unknown():
    A = np.eye(3)
    b = np.ones(3)
    x = np.ones(3)
    A2 = A.copy()
    A2[0, 0] = 2.0 ** 996                    # H2: split could overflow
    with pytest.raises(ba64.Inapplicable, match="H2"):
        D.residual_dot2(A2, b, x)
    e = D.check(A2, b, x, D.M_RG, claim={"sense": "backward", "eps_A": 1.0, "eps_b": 1.0})
    assert e.kind == "unknown" and e.verdict == "fail" and "H2" in e.reason
    A3 = np.full((3, 3), 2.0 ** 990)          # H3: ||A|| ||x|| too large
    x3 = np.full(3, 2.0 ** 30)
    with pytest.raises(ba64.Inapplicable, match="H3"):
        D.residual_dot2(A3, b, x3)
    bad = x.copy()
    bad[1] = np.inf
    e = D.check(A, b, bad, D.M_AI)
    assert e.kind == "unknown"
    # just inside the limits: applicable, finite, sound
    A4 = np.full((2, 2), 2.0 ** 995)
    x4 = np.array([2.0 ** 18, -(2.0 ** 18)])   # K = 2^1014 + 2^1015 < 2^1016
    b4 = np.array([2.0 ** 1015, 1.0])
    res = D.residual_dot2(A4, b4, x4)
    r = exact_residual(A4, b4, x4)
    assert all(abs(r[i] - F(res.rhat[i])) <= F(res.err[i]) for i in range(2))


# ----------------------------------------------------------------------------
# Determinism: layout and threads
# ----------------------------------------------------------------------------

def test_layout_bit_identity():
    rng = np.random.default_rng(8)
    for n in (1, 2, 7, 33):
        A = rng.standard_normal((n, n)) * 2.0 ** rng.integers(-40, 41, (n, n))
        b = rng.standard_normal(n)
        x = np.linalg.solve(A, b)
        ref = D.residual_dot2(A, b, x)
        big = np.zeros((2 * n, 2 * n))
        big[::2, ::2] = A
        for Aa in (np.ascontiguousarray(A), np.asfortranarray(A), big[::2, ::2], np.ascontiguousarray(A.T).T):
            r = D.residual_dot2(Aa, b, x)
            assert np.array_equal(r.rhat.view(np.uint64), ref.rhat.view(np.uint64))
            assert np.array_equal(r.err.view(np.uint64), ref.err.view(np.uint64))
            assert r.norm_bound_inf == ref.norm_bound_inf


def test_thread_independence():
    rng = np.random.default_rng(9)
    n = 40
    A = rng.standard_normal((n, n))
    b = rng.standard_normal(n)
    x = np.linalg.solve(A, b)
    ref = D.residual_dot2(A, b, x)
    with ThreadPoolExecutor(max_workers=4) as ex:
        outs = list(ex.map(lambda _: D.residual_dot2(A, b, x), range(8)))
    for o in outs:
        assert np.array_equal(o.rhat.view(np.uint64), ref.rhat.view(np.uint64))
        assert np.array_equal(o.err.view(np.uint64), ref.err.view(np.uint64))


# ----------------------------------------------------------------------------
# Contract
# ----------------------------------------------------------------------------

def test_descriptor_valid_against_formal_schema():
    from jsonschema import Draft202012Validator
    with open(os.path.join(HERE, "vectors", "verifier-interface-schema.json")) as f:
        schema = json.load(f)
    d = D.descriptor()
    errs = list(Draft202012Validator(schema).iter_errors(d))
    assert not errs, [e.message for e in errs]
    assert [c["method"] for c in d["checks"]] == list(D.METHODS)
    # same statement as the binary64 counterpart, except precision
    base = {c["method"]: c for c in L.descriptor()["checks"]}
    for c in d["checks"]:
        b = base[D.BINARY64_COUNTERPART[c["method"]]]
        assert c["certifies"] == b["certifies"] and c["derivation"] == b["derivation"]
        assert c["precision"]["u"] < b["precision"]["u"]


# ----------------------------------------------------------------------------
# Forward and backward statements on public dev instances (n = 8)
# ----------------------------------------------------------------------------

DEV8 = list(sets.instances(sets.LINSYS_DEV_V1, n_filter=[8]))
DEV8_SAMPLE = [inst for inst in DEV8 if inst.id.endswith(("i=0", "i=1"))]


def _flip(x, rng):
    y = x.copy()
    u = y.view(np.uint64)
    u[int(rng.integers(len(y)))] ^= np.uint64(1) << np.uint64(int(rng.integers(0, 52)))
    return y


@pytest.mark.parametrize("inst", DEV8_SAMPLE, ids=lambda i: i.id.split("/", 2)[2])
def test_sound_on_dev_n8(inst):
    """Every established bound covers the truth, for the producer's result and
    for a mutated one (bit flip in the significand)."""
    rng = np.random.default_rng(int(inst.seed_hex[:8], 16))
    x_ref, info = linsys.reference_solution(inst.A, inst.b)
    if not info["converged"]:
        pytest.skip("reference did not converge")
    xnorm = float(max(abs(v) for v in x_ref))
    unc = 4 * info["rel_correction"] * xnorm
    xg = np.linalg.solve(inst.A, inst.b)
    for x_hat in (xg, _flip(xg, rng)):
        err = linsys.forward_error_inf(x_hat, x_ref)
        eta_true = linsys.backward_error_true_inf(inst.A, inst.b, x_hat)
        for m in D.METHODS:
            e = D.check(inst.A, inst.b, x_hat, m)
            assert e.kind != "unknown", (m, e.reason)
            if e.sense == "forward":
                assert e.eps >= err - unc, (m, e.eps, err)
            else:
                assert e.evidence["eta_backward_rel"] >= eta_true, (m, e.evidence["eta_backward_rel"], eta_true)
                # the backward statement itself: x_hat solves (A + dA) x = b + db with
                # ||dA|| <= eps_A, ||db|| <= eps_b, by the Rigal-Gaches perturbation
                An = max(sum(abs(F(v)) for v in row) for row in inst.A.tolist())
                assert F(e.eps_A) >= Fraction(eta_true) * An * (1 - Fraction(1, 2 ** 50))


def test_tighter_than_binary64_on_dev_n8():
    """Same statement, same inputs: the dot2 bound is never looser than the
    binary64 bound and is much tighter on producer results (measured
    2026-12-02: median 20.2, min 6.5 at n = 8; docs/residual-dot2.md)."""
    ratios = {"rg": [], "ai": [], "ce": []}
    for inst in DEV8:
        x = np.linalg.solve(inst.A, inst.b)
        for m, key in ((D.M_RG, "rg"), (D.M_AI, "ai"), (D.M_CE, "ce")):
            e2 = D.check(inst.A, inst.b, x, m, fp_checked=True)
            e1 = L.check(inst.A, inst.b, x, D.BINARY64_COUNTERPART[m], fp_checked=True)
            assert e1.kind != "unknown" and e2.kind != "unknown"
            if e2.sense == "forward":
                ratios[key].append(e1.eps / e2.eps)
            else:
                ratios[key].append(e1.evidence["eta_backward_rel"] / e2.evidence["eta_backward_rel"])
    for key, v in ratios.items():
        assert min(v) > 2.0, (key, min(v))
        assert float(np.median(v)) > 8.0, (key, float(np.median(v)))


def test_model_claims_no_longer_false_alarm_on_dev_n8():
    """The a priori model claim of the mutation campaign (forward 2 n u
    kappa_inf ||x||): the binary64 condition-estimate route failed every true
    claim; with the dot2 residual it passes them (n = 8 dev set)."""
    n = 8
    passes = {"dot2": 0, "b64": 0}
    for inst in DEV8:
        x = np.linalg.solve(inst.A, inst.b)
        kappa = float(np.linalg.cond(inst.A, np.inf))
        claim = {"sense": "forward", "eps": 2 * n * U * kappa * float(np.max(np.abs(x)))}
        passes["dot2"] += D.check(inst.A, inst.b, x, D.M_CE, claim=claim, fp_checked=True).verdict == "pass"
        passes["b64"] += L.check(inst.A, inst.b, x, "residual-condition-estimate", claim=claim,
                                 fp_checked=True).verdict == "pass"
    assert passes["b64"] == 0
    assert passes["dot2"] >= 0.9 * len(DEV8)


# ----------------------------------------------------------------------------
# API behaviour mirrored from linsolve
# ----------------------------------------------------------------------------

def test_verdicts():
    inst = linsys.make("t", b"k", "gaussian", 16, None, 0)
    x = np.linalg.solve(inst.A, inst.b)
    e = D.check(inst.A, inst.b, x, D.M_AI, claim={"sense": "forward", "eps": 1e-3})
    assert e.verdict == "pass" and e.method == D.M_AI and e.derivation == "certified"
    e = D.check(inst.A, inst.b, x, D.M_AI, claim={"sense": "forward", "eps": 1e-300})
    assert e.verdict == "fail"
    e = D.check(inst.A, inst.b, x, D.M_CE, claim={"sense": "forward", "eps": 1e-3, "derivation": "certified"})
    assert e.verdict == "fail" and "derivation" in e.reason
    e = D.check(inst.A, inst.b, x, D.M_RG, claim={"sense": "forward", "eps": 1.0})
    assert e.verdict == "fail" and "comparable" in e.reason
    bad = x.copy()
    bad[0] = np.nan
    e = D.check(inst.A, inst.b, bad, D.M_AI, claim={"sense": "forward", "eps": 1.0})
    assert e.kind == "unknown" and e.verdict == "fail"
    with pytest.raises(ValueError):
        D.check(inst.A, inst.b, x, "residual-rigal-gaches")


def test_carried_R_and_input_bounds():
    inst = linsys.make("t", b"k", "gaussian", 12, None, 0)
    x = np.linalg.solve(inst.A, inst.b)
    R = np.linalg.inv(inst.A)
    e1 = D.check(inst.A, inst.b, x, D.M_AI, R=R)
    e2 = D.check(inst.A, inst.b, x, D.M_AI, R=R.copy())
    assert e1.eps == e2.eps and e1.evidence["R_digest_sha256"] == e2.evidence["R_digest_sha256"]
    e3 = D.check(inst.A, inst.b, x, D.M_AI, R=0.5 * R)
    assert e3.kind == "abs" and e3.eps >= e1.eps
    e4 = D.check(inst.A, inst.b, x, D.M_AI, eps_A=1e-10, eps_b=1e-10)
    assert e4.eps > e1.eps
    b0 = D.check(inst.A, inst.b, x, D.M_RG)
    b1 = D.check(inst.A, inst.b, x, D.M_RG, eps_A=1e-10, eps_b=1e-9)
    assert b1.eps_A >= b0.eps_A + 1e-10 * (1 - 1e-12) and b1.eps_b >= 1e-9
