"""Review oro-source-check: the documented order of the dot2 residual's rounding term is wrong.

Defect (severity: overclaim). Three places state that the residual's rounding term, beyond
u |r_hat_i|, is of order n u^2 N_i, with N_i = |b_i| + sum_j |a_ij||x_j|:
- `sq0h/verifiers/residual_dot2.py` lines 122-123, the comment on RESIDUAL_U_EFFECTIVE,
  "O(n u^2) || |b| + |A||x| || plus u |r_hat|";
- the `descriptor` docstring, lines 425-427, "O(n u^2) times || |b| + |A||x| ||";
- docs/residual-dot2.md section 1, line 16, "terms of order n u^2".

Two other places say O(n^2 u^2) instead:
- the module docstring, lines 13-14;
- docs/residual-dot2.md section 5, line 143.

O(n^2 u^2) is right. The Theorem D1 bound contains u * sum_{j>=2} |s_j|. Each |s_j| can be of size
j u N_i, so the sum can be of size n^2 u N_i / 2. ORO's a-priori bound for Dot2 has the same order:
gamma_n^2 in Prop. 5.5 [source: Ogita, Rump, Oishi 2005, Prop. 5.5, (5.6), p. 20 of the author copy].

The descriptor reports precision.u = 2^-106 (RESIDUAL_U_EFFECTIVE) and says why with the O(n u^2)
reading. Read as a unit roundoff in a gamma_{n+1} model, it understates the worst-case rounding term
by a factor of about n/8.

This is not a soundness defect. The certified bound is computed a posteriori and holds. In the
construction below the true error is 0. The defect is in the stated order, which the descriptor
publishes as metadata.

Construction (deterministic): one row with b = 1, a_1j = 1, x_j = 0.75 * 2^-53.
- Every product is exact, so e_j = 0.
- Every TwoSum p_{j-1} - h_j rounds down by one ulp, so q_j = t_j = +2^-55.
- The partial sums are exact: s_j = j * 2^-55.
- So sum_j |s_j| = n(n+1)/8 * u, and err - u|r_hat| is about n(n+1)/8 * u^2 * N.

If the term were O(n u^2) N, then c(n) = (err - u|r_hat|) / (n u^2 N) would stay bounded. Measured
[computed: this test]: c(40) = 5.45, c(400) = 50.4, c(4000) = 500.4, which grows like n/8.
"""
from __future__ import annotations

import pytest

from fractions import Fraction

import numpy as np

from sq0h.verifiers import residual_dot2 as D

U = Fraction(2) ** -53


def _c(n: int) -> Fraction:
    A = np.ones((1, n))
    x = np.full(n, 0.75 * 2.0 ** -53)
    b = np.array([1.0])
    res = D.residual_dot2(A, b, x)
    N = 1 + n * Fraction(0.75 * 2.0 ** -53)
    term = Fraction(float(res.err[0])) - U * abs(Fraction(float(res.rhat[0])))
    return term / (n * U * U * N)


@pytest.mark.xfail(strict=True, reason=(
    "RETIRED by the parent, 2026-12-02. This test asserts the documentation's old claim (O(n u^2)) against the "
    "code's numbers. The code is right and the claim was wrong (the term is O(n^2 u^2)), and the documentation "
    "has been corrected, so no documentation fix can make it pass. The true behaviour is asserted by "
    "tests/test_residual_dot2.py::test_rounding_term_order_is_n2_u2. strict: if the code ever behaves as "
    "O(n u^2), this starts passing and must be looked at."))
def test_documented_order_n_u2_of_rounding_term():
    """The documented claim: the rounding term beyond u|r_hat| is O(n u^2) N, so c(n) is bounded.

    The test allows a factor of 10 between n = 40 and n = 4000. The measured factor is about 92,
    because the term is O(n^2 u^2) N. The test fails until the three statements listed in the
    module docstring are corrected and RESIDUAL_U_EFFECTIVE's meaning is restated.
    """
    c40, c4000 = _c(40), _c(4000)
    assert c4000 <= 10 * c40, (
        f"rounding term / (n u^2 N): {float(c40):.3g} at n = 40, {float(c4000):.3g} at n = 4000; "
        "it grows like n/8, so the term is O(n^2 u^2) N, not O(n u^2) N as documented")
