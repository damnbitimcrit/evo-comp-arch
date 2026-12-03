"""Reproducer for review dot2-proof (docs/reviews/dot2-proof.md, finding F1).

Defect: the binary64 input domain is assumed but never checked.

Theorem D1 (docs/residual-dot2.md) is stated for binary64 data, and the module
docstring lists "binary64 inputs only" as a prototype limit. Its design rule is
that every hypothesis is checked at run time ("else ba64.Inapplicable, so kind
unknown, never a silent failure"). But `residual_dot2` and `check` start with
`np.asarray(..., dtype=np.float64)`, which silently rounds integers above 2^53
and silently drops the imaginary part of complex data (numpy only warns). The
bound is then a correct bound for *other* data: for the data the caller passed
it can be below the exact |r - r_hat|, and `check` can return `pass` on a false
claim.

Concrete inputs (exact arithmetic with fractions.Fraction):
- A = [[2^53 + 1]], b = [2^53], x = [1.0] (Python ints, as JSON decoding gives).
  Exact residual r = b - A x = -1. The code rounds A to 2^53 and returns
  r_hat = 0 with err = 2^-1074, so |r - r_hat| = 1 > err.
  With the backward claim eps_A = eps_b = 1/4 (false: perturbations that small
  change the residual by at most 1/2 < 1), `check` returns verdict `pass`.
- A = [[1 + 1j]], b = [0], x = [1.0]. |r| = sqrt(2), but the row bound is
  about 1 + 2^-53.

This is not a gap in the proof of Theorem D1: on binary64 inputs the bound
held in every case tried (docs/reviews/dot2-proof.md). It is an unchecked
domain hypothesis at the API boundary, shared with (pre-existing in)
`sq0h.verifiers.linsolve.check`, which converts the same way. Expected
behaviour after a fix: non-float64 dtypes (or values that change on
conversion) give `ba64.Inapplicable` / kind `unknown`.
"""
from __future__ import annotations

import warnings
from fractions import Fraction

import numpy as np

from sq0h import ba64
from sq0h.verifiers import residual_dot2 as D


def _exact_residual_int(A, b, x):
    return [Fraction(bi) - sum(Fraction(a) * Fraction(xj) for a, xj in zip(row, x)) for row, bi in zip(A, b)]


def test_integer_input_above_2_53_bound_below_exact_error():
    A = [[2 ** 53 + 1]]
    b = [2 ** 53]
    x = [1.0]
    r = _exact_residual_int(A, b, x)[0]
    assert r == -1
    try:
        res = D.residual_dot2(A, b, x)
    except ba64.Inapplicable:
        return  # the domain hypothesis was checked: acceptable
    err = Fraction(float(res.err[0]))
    gap = abs(r - Fraction(float(res.rhat[0])))
    assert gap <= err, (
        f"bound below the exact error for the data as passed: |r - r_hat| = {gap}, "
        f"err = {float(err)!r} (A was silently rounded from 2^53+1 to 2^53)")


def test_integer_input_false_backward_claim_passes():
    A = [[2 ** 53 + 1]]
    b = [2 ** 53]
    x = [1.0]
    # For the data as passed, any (dA, db) with |dA| <= 1/4, |db| <= 1/4 changes the
    # residual by at most |dA||x| + |db| = 1/2 < |r| = 1: the claim is false.
    claim = {"sense": "backward", "eps_A": 0.25, "eps_b": 0.25}
    est = D.check(A, b, x, D.M_RG, claim=claim)
    assert est.kind == "unknown" or est.verdict != "pass", (
        f"false backward claim passed: kind={est.kind}, eps_A={est.eps_A!r}, eps_b={est.eps_b!r}")


def test_complex_input_bound_below_exact_residual():
    A = [[1 + 1j]]
    b = [0.0]
    x = [1.0]
    r = complex(b[0] - A[0][0] * x[0])
    true_abs_sq = Fraction(r.real) ** 2 + Fraction(r.imag) ** 2      # = 2 exactly
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            res = D.residual_dot2(np.array(A), np.array(b), np.array(x))
    except (ba64.Inapplicable, TypeError):
        return
    bound = Fraction(float(res.row_bound[0]))
    assert true_abs_sq <= bound * bound, (
        f"|r| = sqrt(2) exceeds the row bound {float(bound)!r}: the imaginary part was dropped")
