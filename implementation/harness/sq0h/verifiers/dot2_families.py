"""Case generator of the dot2 soundness test, and the per-family tightness
numbers that docs/residual-dot2.md section 7.1 cites.

Why this file exists: review dot2-proof F7 (docs/reviews/dot2-proof.md,
2026-12-02) found that the per-family medians in section 7.1 were tagged
`[computed]` but no committed script produced them. This module holds the case
generator itself. `tests/test_residual_dot2.py::test_residual_bound_sound_random`
imports `make_case`, `SEED` and `N_CASES` from here, so the soundness test and
the numbers printed below draw the same cases by construction, not by copy.

What it prints, per family and in total, for cases 0..N-1 of seed SEED:
- cases, applicable cases (H1-H3 hold, so `residual_dot2` returns a bound),
  inapplicable cases (H2 or H3 fails), and cases with flagged products (H4);
- the ratio binary64-route residual bound / dot2-route residual bound
  (`ba64.residual_norm_bound_inf` over `residual_dot2(...).norm_bound_inf`),
  over the applicable cases where the binary64 bound is finite and the dot2
  bound is positive: count, min, median, max. This is the ratio the soundness
  test records as `ratio_b64_over_dot2`;
- the number of cases where the dot2 bound exceeds the binary64 bound by more
  than 4u (binary64 bound >= 2^-1000), and the ratio over the cases with a
  binary64 bound below 2^-1000 (reported, not asserted, as in the test).

It does not compute the exact residual: soundness (|r - r_hat| <= err against
fractions.Fraction) and the ORO cross-checks are the test's job.

Command (about 7 s on the shared 4 vCPU host; the time is the vehicle's):
    cd implementation/harness && PYTHONPATH=. python3 -m sq0h.verifiers.dot2_families
Options: --cases N, --seed S, --json.

The ratios are deterministic per case. Medians over a family describe this
generator's distribution only. No interval is given: the families are fixed
constructions, not a sample from a population of interest, and some medians
move with a few more cases (docs/residual-dot2.md section 7.1).
"""
from __future__ import annotations

import math
from collections import Counter
from fractions import Fraction
from typing import Any

import numpy as np

from sq0h import ba64

#: Seed of the soundness test's generator (numpy.random.default_rng).
SEED = 20261202

#: Number of cases the soundness test draws. Chosen so that the number of
#: *applicable* cases is at least stats.zero_failure_sample_size(1e-3) = 2,995
#: (review dot2-proof F2: with 3,000 cases only 2,942 were applicable, and an
#: inapplicable case cannot violate the bound, so it is not a trial). Whether a
#: case is applicable depends on H2/H3 only, never on whether the bound holds,
#: so choosing N on the applicable count does not bias the violation count
#: [reasoned]. Cases 0..2,999 are the same as before (the stream is consumed in
#: order), so the reviewed cases are a prefix of these.
N_CASES = 3060

FAMILIES = ("solve", "random", "scaled", "subnormal", "deep-subnormal", "mixed-range",
            "near-overflow", "cancellation", "cancel-zero-rhs", "integer-exact", "zeros", "rect")


def _F(v) -> Fraction:
    return Fraction(float(v))


def _rand_signed(rng, shape):
    return (2.0 * rng.random(shape) - 1.0)


def _cancel_rows(rng, n, zero_rhs=False):
    """GenDot-style rows (ORO Algorithm 6.1) sharing one x: half of each row
    random with exponents up to c/2, the other half chosen so that the exact
    running dot product falls geometrically to about 2^0. b_i is the exact
    dot product rounded to nearest (or 0)."""
    c_bits = int(rng.integers(20, 220))
    x = _rand_signed(rng, n) * 2.0 ** rng.integers(0, c_bits // 2 + 1, n)
    x[x == 0.0] = 1.0
    A = np.zeros((n, n))
    b = np.zeros(n)
    xs = [_F(v) for v in x]
    for i in range(n):
        perm = rng.permutation(n)
        n2 = max(1, n // 2)
        first, second = perm[:n2], perm[n2:]
        A[i, first] = _rand_signed(rng, n2) * 2.0 ** rng.integers(0, c_bits // 2 + 1, n2)
        acc = sum((_F(A[i, j]) * xs[j] for j in first), Fraction(0))
        es = np.round(np.linspace(c_bits / 2, 0, len(second))) if len(second) else []
        for k, j in enumerate(second):
            target = _F(_rand_signed(rng, 1)[0] * 2.0 ** es[k])
            A[i, j] = float((target - acc) / xs[j])
            acc += _F(A[i, j]) * xs[j]
        b[i] = 0.0 if zero_rhs else float(acc)
    return A, b, x


def make_case(rng, k):
    """Case k: family FAMILIES[k % 12], size n in 1..40 (rect: m x n, m in 1..40).
    Returns (family, A, b, x), all float64."""
    fam = FAMILIES[k % len(FAMILIES)]
    n = int(rng.integers(1, 41))
    m = n
    if fam == "solve":
        A = rng.standard_normal((n, n)) * 2.0 ** int(rng.integers(-20, 21))
        b = rng.standard_normal(n)
        try:
            x = np.linalg.solve(A, b)
        except np.linalg.LinAlgError:
            x = rng.standard_normal(n)
    elif fam == "random":
        A = rng.standard_normal((n, n)) * 2.0 ** rng.integers(-30, 31, (n, n))
        x = rng.standard_normal(n) * 2.0 ** rng.integers(-30, 31, n)
        b = rng.standard_normal(n)
    elif fam == "scaled":
        A = rng.standard_normal((n, n))
        b = rng.standard_normal(n)
        x = np.linalg.solve(A, b) if abs(np.linalg.det(A)) > 1e-12 else rng.standard_normal(n)
        ka = int(rng.integers(-600, 601))
        kx = int(np.clip(rng.integers(-600, 601), -1000 - ka, 1000 - ka))
        A, x, b = A * 2.0 ** ka, x * 2.0 ** kx, b * 2.0 ** (ka + kx)
    elif fam == "subnormal":
        # products near and below the least normal: many flagged products
        A = rng.standard_normal((n, n)) * 2.0 ** -537
        x = rng.standard_normal(n) * 2.0 ** -537
        b = rng.standard_normal(n) * 2.0 ** int(rng.integers(-1074, -1060))
    elif fam == "deep-subnormal":
        # subnormal a_ij times x_j with |x_j| from 2^0 to 2^70: some exact, some flagged
        A = rng.integers(-(2 ** 52), 2 ** 52, (n, n)).astype(np.float64) * 2.0 ** -1074
        x = rng.standard_normal(n) * 2.0 ** rng.integers(0, 71, n)
        b = rng.standard_normal(n) * 2.0 ** -1030
    elif fam == "mixed-range":
        # products from deep underflow (flagged) up to about 2^c; H3 fails when c is large
        c = int(rng.integers(960, 1061))
        A = rng.standard_normal((n, n)) * 2.0 ** rng.integers(-1074, c // 2 + 1, (n, n))
        x = rng.standard_normal(n) * 2.0 ** rng.integers(-1074, c // 2 + 1, n)
        b = rng.standard_normal(n) * 2.0 ** int(rng.integers(-1074, 1000))
    elif fam == "near-overflow":
        A = rng.standard_normal((n, n)) * 2.0 ** int(rng.integers(985, 995))
        A = np.clip(A, -(2.0 ** 995), 2.0 ** 995)
        x = rng.standard_normal(n) * 2.0 ** int(rng.integers(-30, 31))
        b = rng.standard_normal(n) * 2.0 ** int(rng.integers(900, 1017))
    elif fam == "cancellation":
        A, b, x = _cancel_rows(rng, n)
    elif fam == "cancel-zero-rhs":
        A, b, x = _cancel_rows(rng, n, zero_rhs=True)
    elif fam == "integer-exact":
        A = rng.integers(-1000, 1001, (n, n)).astype(np.float64)
        x = rng.integers(-1000, 1001, n).astype(np.float64)
        b = A @ x            # integers below 2^53: exact, r = 0
    elif fam == "zeros":
        A = rng.standard_normal((n, n)) * (rng.random((n, n)) < 0.3)
        A[rng.random((n, n)) < 0.1] = -0.0
        x = rng.standard_normal(n) * (rng.random(n) < 0.5)
        b = rng.standard_normal(n) * (rng.random(n) < 0.5)
    else:  # rect
        m = int(rng.integers(1, 41))
        A = rng.standard_normal((m, n)) * 2.0 ** rng.integers(-40, 41, (m, n))
        x = rng.standard_normal(n)
        b = A @ x
    return fam, np.asarray(A, dtype=np.float64), np.asarray(b, dtype=np.float64).reshape(m), \
        np.asarray(x, dtype=np.float64).reshape(n)


def _summary(v: list[float]) -> dict[str, Any] | None:
    if not v:
        return None
    return {"count": len(v), "min": min(v), "median": float(np.median(v)), "max": max(v)}


def family_tightness(n_cases: int = N_CASES, seed: int = SEED) -> dict[str, Any]:
    """Per-family and total tightness of the dot2 residual bound against the
    binary64 bound, on cases 0..n_cases-1 of the soundness test's generator.

    H0 is the caller's requirement for `residual_dot2`; this function probes it
    first (`ba64.check_fp_mode`, `residual_dot2.check_eft`)."""
    from sq0h.verifiers import residual_dot2 as D

    ba64.check_fp_mode()
    D.check_eft()
    rng = np.random.default_rng(seed)
    cases, inapplicable, flagged = Counter(), Counter(), Counter()
    ratios: dict[str, list[float]] = {f: [] for f in FAMILIES}
    tiny: list[float] = []
    dot2_over_b64 = 0
    for k in range(n_cases):
        fam, A, b, x = make_case(rng, k)
        cases[fam] += 1
        try:
            res = D.residual_dot2(A, b, x)
        except ba64.Inapplicable:
            inapplicable[fam] += 1
            continue
        if res.flagged_products:
            flagged[fam] += 1
        b64 = ba64.residual_norm_bound_inf(A, b, x)
        if math.isfinite(b64) and res.norm_bound_inf > 0:
            ratios[fam].append(b64 / res.norm_bound_inf)
            if b64 >= 2.0 ** -1000:
                if res.norm_bound_inf > b64 * (1 + 4 * D.U):
                    dot2_over_b64 += 1
            else:
                tiny.append(b64 / res.norm_bound_inf)
    per_family = {f: {"cases": cases[f], "applicable": cases[f] - inapplicable[f],
                      "inapplicable": inapplicable[f], "cases_with_flagged_products": flagged[f],
                      "ratio_b64_over_dot2": _summary(ratios[f])} for f in FAMILIES}
    allr = [r for f in FAMILIES for r in ratios[f]]
    return {
        "generator": "sq0h.verifiers.dot2_families.make_case", "seed": seed, "cases": n_cases,
        "applicable": n_cases - sum(inapplicable.values()),
        "inapplicable": sum(inapplicable.values()),
        "cases_with_flagged_products": sum(flagged.values()),
        "ratio_definition": "ba64.residual_norm_bound_inf / residual_dot2(...).norm_bound_inf, "
                            "applicable cases with a finite binary64 bound and a positive dot2 bound",
        "ratio_b64_over_dot2": _summary(allr),
        "dot2_bound_above_b64_by_more_than_4u": dot2_over_b64,
        "ratio_b64_over_dot2_below_2^-1000": _summary(tiny),
        "per_family": per_family,
    }


def _fmt(v) -> str:
    return "-" if v is None else f"{v:.3g}"


if __name__ == "__main__":   # pragma: no cover - command-line entry
    import argparse
    import json

    ap = argparse.ArgumentParser(description="dot2 vs binary64 residual bound, per family of the soundness "
                                             "test's generator (docs/residual-dot2.md section 7.1)")
    ap.add_argument("--cases", type=int, default=N_CASES)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    a = ap.parse_args()
    out = family_tightness(a.cases, a.seed)
    if a.json:
        print(json.dumps(out, indent=1, default=float))
    else:
        print(f"seed {out['seed']}, {out['cases']} cases, {out['applicable']} applicable, "
              f"{out['inapplicable']} inapplicable, {out['cases_with_flagged_products']} with flagged products")
        print(f"{'family':<16}{'cases':>6}{'appl':>6}{'flag':>6}{'count':>7}{'min':>11}{'median':>11}{'max':>11}")
        for f, d in out["per_family"].items():
            s = d["ratio_b64_over_dot2"] or {}
            print(f"{f:<16}{d['cases']:>6}{d['applicable']:>6}{d['cases_with_flagged_products']:>6}"
                  f"{s.get('count', 0):>7}{_fmt(s.get('min')):>11}{_fmt(s.get('median')):>11}{_fmt(s.get('max')):>11}")
        s = out["ratio_b64_over_dot2"]
        print(f"{'all':<16}{out['cases']:>6}{out['applicable']:>6}{out['cases_with_flagged_products']:>6}"
              f"{s['count']:>7}{_fmt(s['min']):>11}{_fmt(s['median']):>11}{_fmt(s['max']):>11}")
        t = out["ratio_b64_over_dot2_below_2^-1000"]
        print(f"dot2 bound above binary64 bound by more than 4u (binary64 >= 2^-1000): "
              f"{out['dot2_bound_above_b64_by_more_than_4u']}")
        if t:
            print(f"binary64 bound below 2^-1000: {t['count']} cases, ratio min {t['min']!r}, median {t['median']:.4g}")
