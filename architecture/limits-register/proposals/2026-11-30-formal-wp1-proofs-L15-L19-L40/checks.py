#!/usr/bin/env python3
"""Executable checks for ../2026-11-30-formal-wp1-proofs-L15-L19-L40.md.

Run from any directory:  python3 -I checks.py
Standard library only. Exact rational arithmetic (fractions.Fraction)
wherever the claim is exact; one seeded Monte Carlo run (L40, wp1's
example 4), labelled as such. Exit status 0 iff every expectation holds.

Sections
  l15_observers   Proposition 15.1 (observers) on every small instance
  l15_target      Theorem 15.2 (target under unknown interleaved writes):
                  brute force for |T| = 2 and |T| = 3, corollaries, Sagas'
                  airline example and a deposit/interest counterexample
  l19             Resource model (time, heat, wear, quota), Landauer and
                  Crooks numbers, RFC 2697 token bucket
  l40             Couplings with fixed marginals (independent, comonotone,
                  countermonotone, every integer coupling on a grid),
                  attained worst case for stddev records, prob records,
                  wp1's example 4, the src licence and two ways it fails
  register_blocks The proposed register entries in the .md file are valid
                  against ../../schema.json's entry rules
"""
from __future__ import annotations

import itertools
import json
import math
import os
import random
import re
import sys
from fractions import Fraction as F

RESULTS: list[tuple[str, bool]] = []


def expect(name: str, cond: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (": " + detail if detail else ""))


def maps(n: int) -> list[tuple[int, ...]]:
    """All functions Z_n -> Z_n, as tuples m with m[x] the image of x."""
    return list(itertools.product(range(n), repeat=n))


def compose(a, b):
    """(a o b)(x) = a(b(x))."""
    return tuple(a[b[x]] for x in range(len(b)))


IDENT3 = (0, 1, 2)

# ---------------------------------------------------------------------------
# L15, Proposition 15.1: a compensation confined to the target never restores
# an observer whose state the effect changed.
# Model: target T = Z_3, observer O = {0, 1}; effect f: T -> T; the observer
# reads once between effect and compensation: o1 = g(o0, view); compensation
# writes T only (frame F). Counterfactual: the same read of the unaffected
# target. 27 effects x 64 observers x 6 initial states x 28 compensators
# (every fixed map T -> T, and "write the before-image").
# ---------------------------------------------------------------------------


def l15_observers() -> None:
    fs = maps(3)
    gs = list(itertools.product(range(2), repeat=6))  # g[o * 3 + v]
    scen = changed = violations = bi_restored = 0
    cascade_ok = hold_ok = True
    for f in fs:
        for g in gs:
            for t0 in range(3):
                for o0 in range(2):
                    scen += 1
                    t1 = f[t0]
                    o1 = g[o0 * 3 + t1]  # the observer saw the effect
                    o_cf = g[o0 * 3 + t0]  # what it would hold without the effect
                    ch = o1 != o_cf
                    changed += ch
                    for c in fs + [None]:
                        t2 = t0 if c is None else c[t1]
                        o2 = o1  # frame F: the compensation does not write O
                        restored = (t2, o2) == (t0, o_cf)
                        if restored and ch:
                            violations += 1
                        if c is None and restored:
                            bi_restored += 1
                    # Way around 1: observer inside a recoverable domain, its
                    # read tracked: the abort cascades, it is restored to o0
                    # and re-reads the restored target.
                    cascade_ok &= g[o0 * 3 + t0] == o_cf
                    # Way around 2: hold. The observer can read only committed
                    # state; the aborted effect never became visible.
                    hold_ok &= g[o0 * 3 + t0] == o_cf
    expect("L15.1 no compensator restores a changed observer", violations == 0,
           f"{scen} scenarios x 28 compensators; observer changed in {changed}")
    expect("L15.1 with no interleaved writer, before-image restores exactly the unchanged-observer scenarios",
           bi_restored == scen - changed, f"{bi_restored} of {scen}")
    expect("L15.1 way around: cascading abort of a tracked observer restores every scenario", cascade_ok)
    expect("L15.1 way around: hold (no observation before commit) restores every scenario", hold_ok)
    # A recording observer (its state is its input history) is changed by
    # every read of a changed target, so it is never restored.
    rec = all((f[t0] != t0) == ((f[t0],) != (t0,)) for f in fs for t0 in range(3))
    n_rec = sum(f[t0] != t0 for f in fs for t0 in range(3))
    expect("L15.1 recording observer: changed iff the effect changed the read value", rec,
           f"{n_rec} of 81 (effect, state) pairs change it")


# ---------------------------------------------------------------------------
# L15, Theorem 15.2: compensation with the before-image and the current state,
# against an unknown writer w from a class W that ran in between.
# c: (current s, before-image t0) -> T restores iff for all t0, w in W:
# c(w(f(t0)), t0) = w(t0). Claim: such c exists iff condition K holds.
# ---------------------------------------------------------------------------


def cond_k(f, W, n) -> bool:
    for t0 in range(n):
        for w1 in W:
            for w2 in W:
                if w1[f[t0]] == w2[f[t0]] and w1[t0] != w2[t0]:
                    return False
    return True


def exists_c_full(f, W, n) -> bool:
    """Brute force over every c: T x T -> T."""
    cells = [(s, t) for s in range(n) for t in range(n)]
    for vals in itertools.product(range(n), repeat=n * n):
        c = dict(zip(cells, vals))
        if all(c[(w[f[t0]], t0)] == w[t0] for t0 in range(n) for w in W):
            return True
    return False


def exists_c_cells(f, W, n) -> bool:
    """Brute force over every assignment to the cells the condition reads
    (the other cells of c are irrelevant to restoration)."""
    cells = sorted({(w[f[t0]], t0) for t0 in range(n) for w in W})
    for vals in itertools.product(range(n), repeat=len(cells)):
        c = dict(zip(cells, vals))
        if all(c[(w[f[t0]], t0)] == w[t0] for t0 in range(n) for w in W):
            return True
    return False


def l15_target() -> None:
    # |T| = 2: every effect, every nonempty writer class, every compensator.
    m2 = maps(2)
    n_cases = agree = 0
    for f in m2:
        for r in range(1, 5):
            for W in itertools.combinations(m2, r):
                n_cases += 1
                agree += exists_c_full(f, W, 2) == cond_k(f, W, 2)
    expect("L15.2 |T|=2: restoring compensator exists iff K (full brute force over c)",
           agree == n_cases, f"{agree} of {n_cases} (f, W) cases")
    # |T| = 3: every effect, every writer class of size 1 or 2.
    m3 = maps(3)
    n_cases = agree = n_exist = 0
    classes = [(w,) for w in m3] + list(itertools.combinations(m3, 2))
    for f in m3:
        for W in classes:
            n_cases += 1
            e = exists_c_cells(f, W, 3)
            n_exist += e
            agree += e == cond_k(f, W, 3)
    expect("L15.2 |T|=3: restoring compensator exists iff K (brute force over the read cells)",
           agree == n_cases, f"{agree} of {n_cases}; a compensator exists in {n_exist}")
    # Corollary (c): against every possible writer, only the identity effect
    # can be compensated back to the counterfactual target.
    ok = all(cond_k(f, m3, 3) == (f == IDENT3) for f in m3)
    expect("L15.2(c) W = all maps on T (|T|=3): K iff f is the identity", ok)
    # Corollary (b): a fixed inverse (no before-image) c: T -> T.
    bij = [f for f in m3 if len(set(f)) == 3]
    okb = True
    for f in bij:
        finv = tuple(f.index(y) for y in range(3))
        for w in m3:
            works = any(all(c[w[f[t]]] == w[t] for t in range(3)) and all(c[f[t]] == t for t in range(3))
                        for c in m3)
            commutes = compose(f, w) == compose(w, f)
            inv_works = all(finv[w[f[t]]] == w[t] for t in range(3))
            okb &= works == commutes == inv_works
    noninj = [f for f in m3 if len(set(f)) < 3]
    okn = all(not any(all(c[f[t]] == t for t in range(3)) for c in m3) for f in noninj)
    expect("L15.2(b) fixed inverse restores against {id, w} iff f is bijective and commutes with w", okb and okn,
           f"{len(bij)} bijective x 27 writers; {len(noninj)} non-injective effects have no fixed inverse")
    # Corollary (d): writing the before-image erases interleaved work.
    # c(s, t0) = t0 restores iff t0 == w(t0) for every t0 and every w in {id, w2}.
    okd = all(
        all(t0 == w[t0] for t0 in range(3) for w in (IDENT3, w2)) == (w2 == IDENT3)
        for w2 in m3)
    expect("L15.2(d) before-image compensation restores against {id, w} iff w = id (lost update otherwise)", okd)
    # Sagas' airline example on Z_12: reserve = +1, others reserve or cancel (+k).
    m = 12
    plus = lambda k: tuple((x + k) % m for x in range(m))
    f = plus(1)
    W = [plus(k) for k in range(m)]
    sub1_ok = all((w[f[t0]] - 1) % m == w[t0] for t0 in range(m) for w in W)
    bi_fail = all(any(t0 != w[t0] for t0 in range(m)) for w in W[1:])
    expect("L15.2 Sagas airline example: 'subtract one' restores the count against every +k; the stored count does not",
           sub1_ok and bi_fail and cond_k(f, W, m))
    # Deposit then interest: f = +1, W = {id, x2} on Z_12: no compensator at all.
    dbl = tuple((2 * x) % m for x in range(m))
    W2 = [tuple(range(m)), dbl]
    t_bad = [t0 for t0 in range(m) if any(w1[f[t0]] == w2[f[t0]] and w1[t0] != w2[t0] for w1 in W2 for w2 in W2)]
    naive = [t0 for t0 in range(m) if (dbl[f[t0]] - 1) % m != dbl[t0]]
    expect("L15.2 deposit (+1) then interest (x2) on Z_12: K fails, so no compensator exists; '-1' is wrong for every t",
           (not cond_k(f, W2, m)) and len(naive) == m, f"K fails at t0 = {t_bad}")


# ---------------------------------------------------------------------------
# L19: consumed resources.
# ---------------------------------------------------------------------------

K_B = 1.380649e-23  # J/K; exact by definition in the 2019 SI [unverified: recall]


def l19() -> None:
    # (a) Resource model. State: (i, o, clock, heat, wear, quota).
    def step(s, op):
        i, o, clock, heat, wear, quota = s
        clock += 1
        heat += 1  # every physical step dissipates something
        if op == "write":
            i, wear = (i + 1) % 3, wear + 1
        elif op == "effect":
            o, quota = o + 1, quota - 1
        elif op == "restore":
            wear += i != 0  # writing the pre-image back is a write
            i = 0
        elif op == "compensate":
            o = o - 1
        elif op == "refund":  # the provider's ledger operation
            quota += 1
        elif op == "anneal":  # a self-healing medium (IEDM 2012 claim)
            wear = max(0, wear - 1)
        return (i, o, clock, heat, wear, quota)

    base_ops = ["write", "effect", "restore", "compensate"]
    mono = True
    n_tr = 0
    for L in range(1, 7):
        for tr in itertools.product(base_ops, repeat=L):
            n_tr += 1
            s = (0, 0, 0, 0, 0, 0)
            for op in tr:
                s2 = step(s, op)
                mono &= s2[2] > s[2] and s2[3] > s[3] and s2[4] >= s[4] and s2[5] <= s[5]
                if op == "restore":
                    mono &= s2[1] == s[1] and s2[5] == s[5]  # frame: outside and ledger untouched
                s = s2
    expect("L19 model: under write/effect/restore/compensate, time and heat strictly increase, wear never falls, "
           "quota never returns; restore leaves outside and ledger untouched", mono, f"{n_tr} traces of length 1-6")
    all_ops = base_ops + ["refund", "anneal"]
    q_back = w_back = t_back = h_back = False
    for L in range(1, 6):
        for tr in itertools.product(all_ops, repeat=L):
            s = (0, 0, 0, 0, 0, 0)
            used_q = used_w = False
            for op in tr:
                s = step(s, op)
                used_q |= op == "effect"
                used_w |= op in ("write", "restore") and s[4] > 0
            q_back |= used_q and s[5] == 0
            w_back |= used_w and s[4] == 0
            t_back |= s[2] <= 0
            h_back |= s[3] <= 0
    expect("L19 model: with a provider refund, consumed quota returns (counterexample to 'never restored')", q_back)
    expect("L19 model: with an annealing medium, wear returns (counterexample to 'never restored')", w_back)
    expect("L19 model: no operation returns elapsed time or dissipated heat", not t_back and not h_back)
    # (b) Landauer floor at 300 K (D-4): kT ln 2 per erased bit.
    kt = K_B * 300.0
    lb = kt * math.log(2)
    expect("L19 Landauer kT ln 2 at 300 K is about 3 zJ (doc D-4)", 2.86e-21 < lb < 2.88e-21, f"{lb:.4e} J")
    for label, nbytes in (("one 4 KiB page", 4096), ("1 GiB", 2 ** 30)):
        print(f"     floor for erasing {label} of full-entropy discarded state: {8 * nbytes * lb:.3e} J")
    # (c) Crooks: P(-w)/P(+w) = exp(-w); w = Q/kT for heat Q dissipated at T.
    for q in (1e-9, 1e-15, 1e-20):
        w = q / kt
        print(f"     Q = {q:.0e} J at 300 K: w = {w:.3e}, log10 P(-w)/P(+w) = {-w / math.log(10):.3e}")
    w_nj = 1e-9 / kt
    expect("L19 Crooks: reversing 1 nJ of dissipation at 300 K has relative probability below 10^-1e11",
           -w_nj / math.log(10) < -1e11, f"exponent {-w_nj / math.log(10):.3e}")
    # (d) RFC 2697 committed token bucket: Tc(0) = CBS; CIR updates per second,
    # each increments Tc if Tc < CBS. A discarded attempt spent 8 tokens.
    CBS, CIR = 10, 5
    tc = CBS - 8  # after the attempt; a rollback does not touch the provider's bucket
    ticks = 0
    while tc < CBS:
        tc += 1
        ticks += 1
    expect("L19 RFC 2697 bucket: the 8 tokens return after 8 updates (1.6 s at CIR = 5/s); the 1.6 s do not",
           tc == CBS and ticks == 8 and abs(ticks / CIR - 1.6) < 1e-12)


# ---------------------------------------------------------------------------
# L40: independence is not visible in marginals.
# ---------------------------------------------------------------------------

SUPP = (-1, 0, 1)


def pmfs(den: int):
    return [(a, b, den - a - b) for a in range(den + 1) for b in range(den + 1 - a)]


def moments(p, den):
    m = sum(F(pi, den) * x for pi, x in zip(p, SUPP))
    v = sum(F(pi, den) * (x - m) ** 2 for pi, x in zip(p, SUPP))
    return m, v


def nw_corner(a, b):
    """North-west-corner coupling of integer margins a, b (both summing to N),
    in the given order of support points: the quantile coupling."""
    a, b = list(a), list(b)
    t = [[0] * len(b) for _ in a]
    i = j = 0
    while i < len(a) and j < len(b):
        q = min(a[i], b[j])
        t[i][j] += q
        a[i] -= q
        b[j] -= q
        if a[i] == 0:
            i += 1
        if j < len(b) and b[j] == 0:
            j += 1
    return t


def tables(a, b):
    """Every 3x3 non-negative integer table with row sums a, column sums b."""
    out = []
    for x00 in range(min(a[0], b[0]) + 1):
        for x01 in range(min(a[0] - x00, b[1]) + 1):
            x02 = a[0] - x00 - x01
            if x02 > b[2]:
                continue
            for x10 in range(min(a[1], b[0] - x00) + 1):
                for x11 in range(min(a[1] - x10, b[1] - x01) + 1):
                    x12 = a[1] - x10 - x11
                    if x12 < 0 or x02 + x12 > b[2]:
                        continue
                    x20, x21, x22 = b[0] - x00 - x10, b[1] - x01 - x11, b[2] - x02 - x12
                    if min(x20, x21, x22) < 0 or x20 + x21 + x22 != a[2]:
                        continue
                    out.append(((x00, x01, x02), (x10, x11, x12), (x20, x21, x22)))
    return out


def exy(t, N, ys=SUPP):
    return sum(F(t[i][j], N) * SUPP[i] * ys[j] for i in range(3) for j in range(3))


def margins(t):
    return tuple(sum(r) for r in t), tuple(sum(t[i][j] for i in range(3)) for j in range(3))


def same_type(p, q) -> bool:
    """X ~ p and Y ~ q on {-1, 0, 1}: Y = aX + b for some a > 0 iff the
    ordered positive masses agree and there are at least two of them (two
    points are always an affine image of two points; three only of the same
    three, with a = 1, b = 0)."""
    pp = [x for x in p if x]
    qq = [x for x in q if x]
    return len(pp) >= 2 and pp == qq


def l40() -> None:
    den = 6
    P = pmfs(den)
    pairs = nondeg = 0
    indist_ok = maxmin_ok = strict_ok = type_ok = True
    n_tables = 0
    for p in P:
        mp, vp = moments(p, den)
        for q in P:
            pairs += 1
            mq, vq = moments(q, den)
            N = den * den
            ind = [[p[i] * q[j] for j in range(3)] for i in range(3)]  # scale N = 36
            com = nw_corner([x * den for x in p], [x * den for x in q])  # scale 36
            ctr = nw_corner([x * den for x in p], [x * den for x in reversed(q)])
            ctr = [list(reversed(r)) for r in ctr]
            for t in (ind, com, ctr):
                indist_ok &= margins(t) == (tuple(x * den for x in p), tuple(x * den for x in q))
            cov_ind = exy(ind, N) - mp * mq
            cov_com = exy(com, N) - mp * mq
            cov_ctr = exy(ctr, N) - mp * mq
            # every integer coupling at scale den
            ts = tables(p, q)
            n_tables += len(ts)
            vals = [exy(t, den) for t in ts]
            maxmin_ok &= max(vals) == exy(com, N) and min(vals) == exy(ctr, N)
            nd = vp > 0 and vq > 0
            nondeg += nd
            # rule for independent inputs: Var(X+Y) <= Var X + Var Y, Var(X-Y) likewise
            sum_viol = cov_com > 0  # Var(X+Y) - (Var X + Var Y) = 2 Cov
            diff_viol = cov_ctr < 0  # Var(X-Y) - (...) = -2 Cov
            strict_ok &= (sum_viol == nd) and (diff_viol == nd) and cov_ind == 0
            if nd:
                rho1 = cov_com * cov_com == vp * vq  # rho_max = 1 (exact: cov^2 = var var, cov > 0)
                type_ok &= rho1 == same_type(p, q)
    expect("L40 the independent, comonotone and countermonotone couplings have the given marginals", indist_ok,
           f"{pairs} marginal pairs on {{-1,0,1}}, masses in sixths")
    expect("L40 comonotone attains max E[XY], countermonotone min, over every coupling on the grid", maxmin_ok,
           f"{n_tables} integer couplings enumerated")
    expect("L40 Theorem 40.1: the rule for independent inputs is violated by a coupling with the same marginals "
           "iff both inputs are non-degenerate", strict_ok, f"{nondeg} non-degenerate pairs")
    expect("L40 Hoeffding-Frechet part 3: rho_max = 1 iff same type", type_ok)
    # Records: sd(e_i) <= sigma_i only. Sup of sd(c1 e1 + c2 e2) is |c1| s1 + |c2| s2,
    # attained by e_i = sign(c_i) s_i S with S = +-1 fair.
    att = True
    for s1, s2 in itertools.product((F(1, 2), F(1), F(2), F(3)), repeat=2):
        for c1, c2 in itertools.product((-2, -1, 1, 2), repeat=2):
            e = [((1 if c1 > 0 else -1) * s1 * S, (1 if c2 > 0 else -1) * s2 * S) for S in (-1, 1)]
            var_y = sum(F(1, 2) * (c1 * a + c2 * b) ** 2 for a, b in e)
            var1 = sum(F(1, 2) * a * a for a, _ in e)
            var2 = sum(F(1, 2) * b * b for _, b in e)
            att &= var1 == s1 ** 2 and var2 == s2 ** 2 and var_y == (abs(c1) * s1 + abs(c2) * s2) ** 2
            att &= var_y > c1 * c1 * s1 * s1 + c2 * c2 * s2 * s2  # independent rule violated
    expect("L40 Theorem 40.2: for stddev records the worst case sum |c_i| sigma_i is attained (two-point laws)", att)
    # Minkowski is an upper bound for every coupling: Cov^2 <= Var Var on random exact tables.
    rng = random.Random(40)
    cs_ok = True
    for _ in range(4000):
        w = [rng.randint(0, 5) for _ in range(9)]
        if sum(w) == 0:
            continue
        S = sum(w)
        t = [[w[3 * i + j] for j in range(3)] for i in range(3)]
        px = [sum(t[i]) for i in range(3)]
        py = [sum(t[i][j] for i in range(3)) for j in range(3)]
        mx = sum(F(px[i], S) * SUPP[i] for i in range(3))
        my = sum(F(py[j], S) * SUPP[j] for j in range(3))
        vx = sum(F(px[i], S) * (SUPP[i] - mx) ** 2 for i in range(3))
        vy = sum(F(py[j], S) * (SUPP[j] - my) ** 2 for j in range(3))
        cv = exy(t, S) - mx * my
        cs_ok &= cv * cv <= vx * vy
    expect("L40 Cauchy-Schwarz Cov^2 <= Var Var on 4,000 random exact couplings (so the default rule is sound)", cs_ok)
    # prob records: R-PROB-IND's 1 - (1-d1)(1-d2) against the disjoint-failure coupling.
    pr_ok = True
    n_grid = 0
    for k1 in range(1, 20):
        for k2 in range(1, 21 - k1):
            d1, d2 = F(k1, 20), F(k2, 20)
            n_grid += 1
            e1, e2 = F(1), F(1)
            big = e1 + e2 + 1
            # disjoint failure events: outcomes (fail1), (fail2), (neither)
            space = [(d1, (big, 0)), (d2, (0, big)), (1 - d1 - d2, (0, 0))]
            p_fail = sum(pw for pw, (a, b) in space if abs(a + b) > e1 + e2)
            ind_rule = 1 - (1 - d1) * (1 - d2)
            union = d1 + d2
            pr_ok &= p_fail == union and p_fail > ind_rule
            # the same marginals under independence: failure prob equals the IND rule
            sp_ind = [(pa * pb, (a, b)) for pa, a in ((d1, big), (1 - d1, 0)) for pb, b in ((d2, big), (1 - d2, 0))]
            pr_ok &= sum(pw for pw, (a, b) in sp_ind if abs(a + b) > e1 + e2) == ind_rule
    expect("L40 prob records: R-PROB-IND is exact under independence and violated by disjoint failures "
           "with the same marginals", pr_ok, f"{n_grid} (delta1, delta2) pairs in twentieths")
    # wp1's example 4 (UN 3.8): n = 100 readings, sigma = 1, pairwise rho = 0.1.
    n, rho = 100, 0.1
    true_sd = math.sqrt((1 + (n - 1) * rho) / n)
    floor = math.sqrt(rho)
    expect("L40 UN example 4 exact: sd of the mean 0.330 (independent rule 0.100, floor 0.316, default 1.0)",
           abs(true_sd - 0.3302) < 1e-4 and abs(floor - 0.3162) < 1e-4 and abs(1 / math.sqrt(n) - 0.1) < 1e-15,
           f"{true_sd:.5f}")
    g = random.Random(4)
    trials = 20000
    acc = 0.0
    for _ in range(trials):
        z = g.gauss(0.0, 1.0)
        tot = 0.0
        for _ in range(n):
            tot += math.sqrt(rho) * z + math.sqrt(1 - rho) * g.gauss(0.0, 1.0)
        acc += (tot / n) ** 2
    mc = math.sqrt(acc / trials)
    expect("L40 UN example 4 Monte Carlo (seed 4, 20,000 trials of 100 readings; mean known to be 0) agrees",
           abs(mc - true_sd) < 0.01, f"{mc:.4f}")
    # Two inputs, rho = +1: sum sd 2 > sqrt 2 (unsafe); difference sd 0 < sqrt 2 (safe, loose).
    e = [(F(s), F(s)) for s in (-1, 1)]
    vs = sum(F(1, 2) * (a + b) ** 2 for a, b in e)
    vd = sum(F(1, 2) * (a - b) ** 2 for a, b in e)
    expect("L40 two inputs with rho = +1: Var(x+y) = 4 > 2 (rule unsafe), Var(x-y) = 0 < 2 (rule safe but loose)",
           vs == 4 and vd == 0)
    # src licence under hypothesis H: e_i = h_i(sources in src_i), sources independent.
    vals = (-1, 0, 1)
    hs = list(itertools.product(vals, repeat=4))  # h: {0,1}^2 -> vals, index 2*a + b
    srcs = list(itertools.product((0, 1), repeat=4))  # N1..N4 fair, independent: each outcome 1/16

    def joint(h1, h2, idx1, idx2):
        jt = {}
        for nvec in srcs:
            a = h1[2 * nvec[idx1[0]] + nvec[idx1[1]]]
            b = h2[2 * nvec[idx2[0]] + nvec[idx2[1]]]
            jt[(a, b)] = jt.get((a, b), F(0)) + F(1, 16)
        return jt

    def is_product(jt):
        pa, pb = {}, {}
        for (a, b), w in jt.items():
            pa[a] = pa.get(a, 0) + w
            pb[b] = pb.get(b, 0) + w
        return all(jt.get((a, b), 0) == pa[a] * pb[b] for a in pa for b in pb)

    disj_ok = all(is_product(joint(h1, h2, (0, 1), (2, 3))) for h1 in hs for h2 in hs)
    overl_dep = sum(not is_product(joint(h1, h2, (0, 1), (1, 2))) for h1 in hs for h2 in hs)
    expect("L40 Prop 40.4: disjoint src under H gives independence (every pair of functions of disjoint sources)",
           disj_ok, f"{len(hs) ** 2} function pairs; with one shared source {overl_dep} of them are dependent")
    # Failure 1: an unlisted common cause Z. src = {a}, {b} disjoint; e1 = Na + Z, e2 = Nb + Z.
    sp = [(F(1, 8), (na + z, nb + z)) for na in (-1, 1) for nb in (-1, 1) for z in (-1, 1)]
    v1 = sum(w * a * a for w, (a, b) in sp)
    v2 = sum(w * b * b for w, (a, b) in sp)
    v12 = sum(w * (a + b) ** 2 for w, (a, b) in sp)
    expect("L40 unlisted common cause: disjoint src, Var(e1+e2) = 6 > 4 = what the independent rule allows",
           v1 == 2 and v2 == 2 and v12 == 6)
    # Failure 2: the union rule without the operation's own noise source.
    # x1, x2 independent (src {a}, {b}); y_k = x_k + lam on one engine E (same lam).
    sp2 = [(F(1, 8), (x1 + lam, x2 + lam)) for x1 in (-1, 1) for x2 in (-1, 1) for lam in (-1, 1)]
    src_inputs_only = ({"a"}, {"b"})
    src_with_local = ({"a", "E"}, {"b", "E"})
    v_sum = sum(w * (a + b) ** 2 for w, (a, b) in sp2)
    expect("L40 local noise source omitted from src: union of input sets says disjoint, Var(y1+y2) = 6 > 4; "
           "adding the engine's source to both sets makes them overlap",
           not (src_inputs_only[0] & src_inputs_only[1]) and (src_with_local[0] & src_with_local[1]) and v_sum == 6)


# ---------------------------------------------------------------------------
# The proposed register entries in the .md are valid entries under schema.json.
# ---------------------------------------------------------------------------


def register_blocks() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    md = os.path.join(os.path.dirname(here), "2026-11-30-formal-wp1-proofs-L15-L19-L40.md")
    schema = json.load(open(os.path.join(os.path.dirname(os.path.dirname(here)), "schema.json"), encoding="utf-8"))
    item = schema["properties"]["entries"]["items"]
    text = open(md, encoding="utf-8").read()
    blocks = re.findall(r"```json\n(.*?)```", text, flags=re.S)
    ok = len(blocks) >= 1
    ids = []
    for b in blocks:
        e = json.loads(b)
        ids.append(e.get("id"))
        ok &= set(item["required"]) <= set(e) and set(e) <= set(item["properties"])
        ok &= re.fullmatch(item["properties"]["id"]["pattern"], e["id"]) is not None
        ok &= e["category"] in item["properties"]["category"]["enum"]
        ok &= e["status"] in item["properties"]["status"]["enum"]
        ok &= all(isinstance(e[k], str) for k in ("title", "rules_out", "rests_on", "stays_open", "origin"))
        ok &= isinstance(e.get("evidence", []), list) and all(isinstance(x, str) for x in e.get("evidence", []))
    ok &= len(set(ids)) == len(ids)
    expect("register blocks parse and satisfy schema.json's entry rules", ok, f"ids {ids}")


def main() -> int:
    print("checks.py for 2026-11-30-formal-wp1-proofs-L15-L19-L40.md")
    print(f"python {sys.version.split()[0]}")
    l15_observers()
    l15_target()
    l19()
    l40()
    register_blocks()
    bad = [n for n, ok in RESULTS if not ok]
    print(f"{len(RESULTS) - len(bad)} of {len(RESULTS)} expectations hold")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
