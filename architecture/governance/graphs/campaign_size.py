"""Sample sizes for the cross-session seeded-defect campaign (self-approval.md, proposal P1).

    python3 -I architecture/governance/graphs/campaign_size.py

Two questions, each answered with exact binomial calculations (standard library only):
1. Catch rate: how many seeded defects per reviewer give a two-sided 95% Wilson interval
   no wider than +/- h, for catch rates from 0.5 to 0.9?
2. Excess co-miss: with two reviewers, how many defects (each judged by both) give 80% power,
   one-sided alpha 0.05, to detect a co-miss rate p1 above the rate p0 = m1*m2 that
   independence predicts? Exact binomial test against p0, treated as known. Estimating the
   marginals from the same data widens this; the numbers are a lower bound.
"""
from __future__ import annotations

import math


def wilson_halfwidth(p, n, z=1.959963984540054):
    denom = 1 + z * z / n
    return z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom


def n_for_halfwidth(p, h):
    n = 2
    while wilson_halfwidth(p, n) > h:
        n += 1
    return n


def binom_sf(k, n, p):
    """P(X >= k) for X ~ Binomial(n, p)."""
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def power_exact(n, p0, p1, alpha=0.05):
    k = 0
    while binom_sf(k, n, p0) > alpha:
        k += 1                                   # smallest critical value with size <= alpha
    return binom_sf(k, n, p1), k


def n_for_power(p0, p1, power=0.8, alpha=0.05, nmax=2000):
    for n in range(5, nmax):
        pw, k = power_exact(n, p0, p1, alpha)
        if pw >= power:
            # exact power is not monotone in n; require it to hold for the next 10 n as well
            if all(power_exact(m, p0, p1, alpha)[0] >= power for m in range(n + 1, n + 11)):
                return n, k, pw
    return None


if __name__ == "__main__":
    print("1. Seeded defects per reviewer for a 95% Wilson interval of half-width h")
    print("   catch rate | h=0.10 | h=0.15")
    for p in (0.5, 0.6, 0.7, 0.8, 0.9):
        print(f"   {p:.1f}        | {n_for_halfwidth(p, 0.10):6d} | {n_for_halfwidth(p, 0.15):6d}")
    print("2. Defects judged by both reviewers, for 80% power (one-sided alpha 0.05) to detect excess co-miss")
    print("   miss rates m1=m2 | p0 = m1*m2 | p1 (co-miss) | n   | critical k | exact power")
    for m, p1 in ((0.2, 0.10), (0.2, 0.15), (0.3, 0.15), (0.3, 0.20), (0.4, 0.25)):
        p0 = m * m
        n, k, pw = n_for_power(p0, p1)
        print(f"   {m:.1f}              | {p0:.2f}       | {p1:.2f}         | {n:3d} | {k:10d} | {pw:.3f}")
