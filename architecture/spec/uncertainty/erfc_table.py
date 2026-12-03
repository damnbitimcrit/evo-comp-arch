"""Certified upper bounds on erfc(k/sqrt(2)) for k = 1, ..., 8.

eca.spec.uncertainty 1.0.0-draft.3, section 5 row C9b and Rule 7.1. C9b
needs delta = erfc(k/sqrt 2). erfc is not a correctly rounded IEEE 754
operation, so BA64 cannot compute it. The spec instead fixes this table:
for each k, the least binary64 number that is >= erfc(k/sqrt 2).

Every bound below is computed in exact rational arithmetic
(fractions.Fraction). No floating-point value enters a bound; floats appear
only in the final rounding up, which is itself checked exactly.

Method.
  erf(k/sqrt 2) = k * sqrt(2/pi) * S,   S = sum_{n>=0} (-1)^n t_n,
  t_n = (k^2/2)^n / (n! (2n+1)).
  This is the Maclaurin series of erf with x = k/sqrt(2) substituted:
  erf(x) = (2/sqrt(pi)) sum (-1)^n x^(2n+1) / (n! (2n+1)), and
  2x/sqrt(pi) = k sqrt(2/pi), x^2 = k^2/2.
  1. Tail of S. t_{n+1}/t_n = x^2 (2n+1) / ((n+1)(2n+3)) < x^2/(n+1), so the
     terms decrease from every n >= x^2 on and tend to 0. For such N the
     alternating-series bound puts S between the partial sums S_N and S_{N+1}.
  2. pi. Machin: pi = 16 atan(1/5) - 4 atan(1/239). Each atan(1/m) series is
     alternating with decreasing terms, so consecutive partial sums bracket it.
  3. sqrt(2/pi). From the bracket on pi, a bracket on 2/pi; then integer
     square roots (math.isqrt) of the bracket ends scaled by 4^B give a lower
     and an upper bound on the square root.
  4. erfc = 1 - erf, with each end taken in the safe direction (all factors
     are positive).
  5. RU: the least binary64 >= the upper end, found from float() and checked
     with exact comparisons in both directions.

Run:  python3 architecture/spec/uncertainty/erfc_table.py
"""
from __future__ import annotations

import math
from fractions import Fraction

KS = tuple(range(1, 9))
BITS = 400  # working precision of the irrational factors, in bits


def atan_inv_bracket(m: int, bits: int = BITS) -> tuple[Fraction, Fraction]:
    """[lo, hi] containing atan(1/m), m >= 2."""
    s = Fraction(0)
    n = 0
    eps = Fraction(1, 2 ** bits)
    while True:
        t = Fraction(1, (2 * n + 1) * m ** (2 * n + 1))
        s_next = s + t if n % 2 == 0 else s - t
        nt = Fraction(1, (2 * n + 3) * m ** (2 * n + 3))
        if nt < eps:
            # terms decrease (m >= 2), so the true value lies between
            # consecutive partial sums
            s2 = s_next + nt if (n + 1) % 2 == 0 else s_next - nt
            return (min(s_next, s2), max(s_next, s2))
        s = s_next
        n += 1


def pi_bracket(bits: int = BITS) -> tuple[Fraction, Fraction]:
    a_lo, a_hi = atan_inv_bracket(5, bits)
    b_lo, b_hi = atan_inv_bracket(239, bits)
    return (16 * a_lo - 4 * b_hi, 16 * a_hi - 4 * b_lo)


def sqrt_bracket(q_lo: Fraction, q_hi: Fraction, bits: int = BITS) -> tuple[Fraction, Fraction]:
    """[lo, hi] containing sqrt(q) for every q in [q_lo, q_hi], q_lo >= 0."""
    scale = 4 ** bits
    lo_int = math.isqrt((q_lo.numerator * scale) // q_lo.denominator)
    lo = Fraction(lo_int, 2 ** bits)
    hi_int = math.isqrt(-(-(q_hi.numerator * scale) // q_hi.denominator))
    hi = Fraction(hi_int, 2 ** bits)
    while hi * hi < q_hi:
        hi += Fraction(1, 2 ** bits)
    assert lo * lo <= q_lo and hi * hi >= q_hi
    return lo, hi


def series_bracket(k: int, bits: int = BITS) -> tuple[Fraction, Fraction]:
    """[lo, hi] containing S(k) = sum (-1)^n (k^2/2)^n / (n! (2n+1))."""
    x2 = Fraction(k * k, 2)
    eps = Fraction(1, 2 ** bits)
    s = Fraction(0)
    pw = Fraction(1)  # (x^2)^n / n!
    n = 0
    while True:
        t = pw / (2 * n + 1)
        s = s + t if n % 2 == 0 else s - t
        pw_next = pw * x2 / (n + 1)
        nt = pw_next / (2 * n + 3)
        if n >= x2 and nt < eps:
            s2 = s + nt if (n + 1) % 2 == 0 else s - nt
            return (min(s, s2), max(s, s2))
        pw = pw_next
        n += 1


def erfc_bracket(k: int, bits: int = BITS) -> tuple[Fraction, Fraction]:
    """[lo, hi] containing erfc(k/sqrt 2), exactly."""
    p_lo, p_hi = pi_bracket(bits)
    c_lo, c_hi = sqrt_bracket(2 / p_hi, 2 / p_lo, bits)  # sqrt(2/pi)
    s_lo, s_hi = series_bracket(k, bits)
    assert s_lo > 0 and c_lo > 0
    erf_lo, erf_hi = k * c_lo * s_lo, k * c_hi * s_hi
    return (1 - erf_hi, 1 - erf_lo)


def ru(q: Fraction) -> float:
    """Least binary64 >= q (q > 0 and in range)."""
    f = float(q)
    while Fraction(f) < q:
        f = math.nextafter(f, math.inf)
    while Fraction(math.nextafter(f, -math.inf)) >= q:
        f = math.nextafter(f, -math.inf)
    return f


def table(bits: int = BITS) -> dict[int, float]:
    """{k: RU(upper end of the erfc(k/sqrt 2) bracket)}."""
    return {k: ru(erfc_bracket(k, bits)[1]) for k in KS}


def main() -> None:
    for k in KS:
        lo, hi = erfc_bracket(k)
        up = ru(hi)
        tight = ru(lo) == up  # then up == RU(erfc(k/sqrt 2)) exactly
        width = float((hi - lo) / hi)
        print(f"k={k}  RU={up.hex():24s} {up:.17g}  bracket rel. width {width:.1e}  "
              f"tightest={tight}  math.erfc={math.erfc(k / math.sqrt(2)):.17g}")


if __name__ == "__main__":
    main()
