#!/usr/bin/env python3
"""Executable checks for WP1-L01 "Detection needs redundancy".

Companion to ../2026-11-30-formal-wp1-proofs-L01-L20-L24.md, section L01.
Standard library only; exact arithmetic (fractions). Run: python3 -I l01_redundancy.py

Checks (numbering follows the proof file):
  A  Theorem 1 (characterization). A corruption (x, z) -> y is detected by some
     zero-false-alarm detector iff (y, z) is not an observation of any correct
     world; the detector D*(y, z) = [(y, z) not in Obs] detects all of them.
     Exhaustive over every world set Obs on small state and side-information
     alphabets, and every deterministic detector.
  B  Theorem 2 (false alarms allowed). For every test, detection rate minus
     false-alarm rate <= TV(P1, P0), with equality for the likelihood-ratio
     test; with no side information the advantage is 0.
  C  Theorem 3 (r protected bits, uniform valid-to-valid corruption). The
     undetected fraction of an r-bit digest g is sum_b n_b (n_b - 1) / (N (N - 1)),
     minimised by a balanced g, and >= (N - 2^r) / (2^r (N - 1)).
  D  Theorem 4 (fault-model coverage). Full zero-false-alarm coverage of a fault
     model F with protected side information needs chi(G_F) values. Computed for
     flips of up to t bits of a dense n-bit state.
  E  Sparse encoding with unprotected check bits: Hamming(7,4) undetected error
     patterns by weight.
"""
from fractions import Fraction
from itertools import combinations, product
from math import comb
import random

FAIL = []


def check(cond, msg):
    if not cond:
        FAIL.append(msg)
        print("FAIL:", msg)


# ---------------------------------------------------------------- A
def part_a():
    print("A. Characterization (Theorem 1), exhaustive")
    total_obs = total_det = total_corr = 0
    for nS, nZ in [(2, 1), (3, 1), (4, 1), (2, 2), (3, 2), (4, 2)]:
        cells = list(product(range(nS), range(nZ)))
        idx = {c: i for i, c in enumerate(cells)}
        detectors = list(product((0, 1), repeat=len(cells)))
        for mask in range(1, 1 << len(cells)):
            obs = {c for c in cells if mask >> idx[c] & 1}
            corruptions = [(x, z, y) for (x, z) in obs for y in range(nS) if y != x]
            # zero-false-alarm detectors
            zfa = [d for d in detectors if all(d[idx[o]] == 0 for o in obs)]
            detectable = {(x, z, y) for (x, z, y) in corruptions
                          if any(d[idx[(y, z)]] == 1 for d in zfa)}
            predicted = {(x, z, y) for (x, z, y) in corruptions if (y, z) not in obs}
            check(detectable == predicted, f"A: nS={nS} nZ={nZ} obs={sorted(obs)}")
            dstar = tuple(0 if c in obs else 1 for c in cells)
            check(dstar in zfa, "A: D* not zero-false-alarm")
            check({c for c in corruptions if dstar[idx[(c[2], c[1])]] == 1} == predicted,
                  "A: D* misses a detectable corruption")
            # L01 as wp1 states it: no side information (nZ = 1) and y valid
            if nZ == 1:
                for (x, z, y) in corruptions:
                    if (y, 0) in obs:
                        check((x, z, y) not in detectable, "A: valid-to-valid detected without side info")
            total_obs += 1
            total_det += len(detectors)
            total_corr += len(corruptions)
    print(f"   world sets checked: {total_obs}; detectors per set up to 256; corruptions: {total_corr}")
    print("   result: detectable == {(x,z,y): (y,z) not in Obs} in every case; D* attains it")


# ---------------------------------------------------------------- B
def tv(p, q):
    return sum(abs(a - b) for a, b in zip(p, q)) / 2


def part_b():
    print("B. Advantage <= total variation (Theorem 2)")
    rng = random.Random(20261130)
    worst_gap = None
    for trial in range(400):
        k = rng.randint(1, 5)
        w0 = [rng.randint(0, 9) for _ in range(k)]
        w1 = [rng.randint(0, 9) for _ in range(k)]
        if sum(w0) == 0:
            w0[0] = 1
        if sum(w1) == 0:
            w1[0] = 1
        p0 = [Fraction(a, sum(w0)) for a in w0]
        p1 = [Fraction(a, sum(w1)) for a in w1]
        best = max(sum(p1[i] - p0[i] for i in range(k) if t[i])
                   for t in product((0, 1), repeat=k))
        # randomized tests are convex combinations of deterministic ones, so the
        # deterministic maximum is the maximum over all tests
        check(best == tv(p0, p1), f"B: trial {trial} best={best} tv={tv(p0, p1)}")
        lr = sum(p1[i] - p0[i] for i in range(k) if p1[i] > p0[i])
        check(lr == best, "B: likelihood-ratio test not optimal")
        if k == 1:
            check(best == 0, "B: advantage without side information is not 0")
    print("   400 random cases: max over tests of (detection - false alarm) == TV exactly;")
    print("   likelihood-ratio test attains it; |Z| = 1 (no side information) gives 0")
    # The alphabet above may be the joint observation (Y, Z). With no side information it is
    # Y alone, and the advantage is TV(law of Y | corrupted, law of Y | correct): positive when
    # faults land on valid but atypical states (anomaly detection), zero when the corrupted
    # state is distributed like a correct one.
    q0 = [Fraction(99, 100), Fraction(1, 100)]   # correct runs: state a 99%, state b 1% (both valid)
    q1 = [Fraction(0), Fraction(1)]              # the fault maps a -> b
    adv = q1[1] - q0[1]                          # test "alarm on b"
    check(adv == tv(q0, q1) == Fraction(99, 100), "B: anomaly example")
    check(tv(q0, q0) == 0, "B: mimicry example")
    print("   no side information, valid-to-valid fault a -> b onto a state seen in 1% of correct runs:")
    print(f"   'alarm on b' detects 100% at 1% false alarms (advantage {adv} = TV); a fault whose output")
    print("   is distributed like a correct state (adversarial mimicry) gives advantage 0")


# ---------------------------------------------------------------- C
def balanced_pairs(N, m):
    q, s = divmod(N, m)
    return s * (q + 1) * q + (m - s) * q * (q - 1)


def part_c():
    print("C. r protected bits against uniform valid-to-valid corruption (Theorem 3)")
    print("   N  r  min undetected fraction  bound (N-2^r)/(2^r(N-1))  equal?")
    for N in range(2, 8):
        for r in (0, 1, 2):
            m = 1 << r
            best = None
            for g in product(range(m), repeat=N):
                counts = [g.count(b) for b in range(m)]
                und = sum(c * (c - 1) for c in counts)
                best = und if best is None else min(best, und)
            frac = Fraction(best, N * (N - 1))
            bound = max(Fraction(0), Fraction(N - m, m * (N - 1)))
            check(best == balanced_pairs(N, m), f"C: N={N} r={r} min != balanced")
            check(frac >= bound, f"C: N={N} r={r} below bound")
            check((frac == bound) == (N % m == 0 or N < m), f"C: N={N} r={r} equality case")
            if N > m:
                check(best > 0, f"C: N={N} r={r} pigeonhole")
            print(f"   {N}  {r}  {str(frac):>10} = {float(frac):.4f}      {str(bound):>8} = {float(bound):.4f}   {frac == bound}")
    # large-N illustration of SC 3.3's "about 2^-b" (exact formula, balanced digest)
    N = 1 << 64  # every 64-bit pattern a valid state (dense representation)
    for b in (8, 16, 32):
        m = 1 << b
        f = Fraction(balanced_pairs(N, m), N * (N - 1))
        lower = Fraction(N - m, m * (N - 1))
        check(f == lower, "C: 64-bit illustration")
        print(f"   N=2^64, b={b}: minimum miss fraction over all b-bit digests = {float(f):.6e}  (2^-b = {2.0**-b:.6e})")


# ---------------------------------------------------------------- D
def chromatic_number(nv, adj, lo):
    order = sorted(range(nv), key=lambda v: -len(adj[v]))

    def colorable(k):
        col = [-1] * nv

        def bt(i, used):
            if i == nv:
                return True
            v = order[i]
            forbidden = {col[u] for u in adj[v] if col[u] >= 0}
            for c in range(min(k, used + 1)):
                if c not in forbidden:
                    col[v] = c
                    if bt(i + 1, max(used, c + 1)):
                        return True
                    col[v] = -1
            return False

        return bt(0, 0)

    k = lo
    while not colorable(k):
        k += 1
    return k


def part_d():
    print("D. Protected side information needed for full coverage of a fault model (Theorem 4)")
    print("   dense n-bit state, F_t = flips of 1..t bits; chi = chromatic number of G_F; bits = ceil(log2 chi)")
    for n in range(1, 6):
        for t in sorted({1, min(2, n), n}):
            nv = 1 << n
            adj = [[u for u in range(nv) if 1 <= bin(u ^ v).count("1") <= t] for v in range(nv)]
            # lower bound: clique {0, e_1, ..., e_n} has size n+1 when t >= 2; 2 when t = 1
            lo = 2 if t == 1 else n + 1
            chi = chromatic_number(nv, adj, lo)
            bits = (chi - 1).bit_length()
            print(f"   n={n} t={t}: chi={chi:2d}  bits={bits}")
            if t == 1:
                check(chi == 2, "D: hypercube not bipartite?")
            if t == n:
                check(chi == nv, "D: arbitrary corruption should need a full copy")


# ---------------------------------------------------------------- E
def part_e():
    print("E. Sparse encoding with unprotected check bits: Hamming(7,4)")
    # parity-check matrix columns are the binary numbers 1..7
    code = [c for c in product((0, 1), repeat=7)
            if all(sum(c[j] for j in range(7) if (j + 1) >> bit & 1) % 2 == 0 for bit in range(3))]
    check(len(code) == 16, "E: code size")
    A = [sum(1 for c in code if sum(c) == w) for w in range(8)]
    dmin = min(sum(c) for c in code if any(c))
    print(f"   codewords: {len(code)} of 128 states; minimum distance {dmin}; weight distribution {A}")
    # an error pattern e is undetected iff c + e is a codeword for the sent c, i.e. e is a nonzero codeword
    for w in range(1, 8):
        f = Fraction(A[w], comb(7, w))
        print(f"   error weight {w}: undetected {A[w]}/{comb(7, w)} = {float(f):.3f}")
    check(dmin == 3 and A[1] == A[2] == 0 and A[3] == 7, "E: Hamming(7,4) weights")


if __name__ == "__main__":
    part_a()
    part_b()
    part_c()
    part_d()
    part_e()
    print("ALL CHECKS PASSED" if not FAIL else f"{len(FAIL)} CHECK(S) FAILED")
    raise SystemExit(1 if FAIL else 0)
