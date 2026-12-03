#!/usr/bin/env python3
"""Adversarial verification of ../2026-11-30-formal-wp1-proofs-L15-L19-L40.md.

Independent of checks.py (shares no code with it). Standard library only;
exact rational arithmetic except where floating point is labelled.
Run from any directory:  python3 -I verify_adversarial.py
Exit status 0 iff every expectation below holds. Each expectation states
what it shows; several are counterexamples to the file as first written.

  V1  L15 corollary (b) on an infinite target: a fixed compensation can
      work although the effect is not surjective and does not commute
      with the writer. On finite targets (|T| = 4 exhaustively) the
      corollary holds.
  V2  L15 cascading abort: returning an aborted reader to its pre-read
      state equals the counterfactual only sometimes; the "restores every
      scenario" result needs re-execution of the reader.
  V3  L15 Sagas' airline example with a capacity check: the writers do
      not commute with the booking, K fails, 'subtract one' is wrong.
  V4  L15 Theorem 15.2 resampled on writer classes of size 3 and 4.
  V5  L19 RFC 2697 srTCM: the refill restores the pre-attempt balance,
      but against the counterfactual run the deficit persists unless the
      counterfactual would have saturated; with E not full it moves to E.
  V6  L19 heat rejected above the coldest reservoir is partly recoverable
      (Carnot), so "no later action recovers dissipated work" needs the
      bath to be the coldest reservoir.
  V7  L19 Landauer's floor scales with the entropy of the discarded state,
      not its bit count.
  V8  L19 Crooks on an exact toy: eq. (2) and eq. (4) hold for a process
      that starts in equilibrium; the Markov bound P(w <= -z) <= e^-z
      follows for any such protocol; without the equilibrium start the
      bound fails (stored free energy is extracted: 19.3c).
  V9  L40 R-PROB-IND on prob records: a violating coupling exists iff at
      least two failure probabilities lie in (0, 1) and none equals 1,
      which is not the non-degeneracy condition of Theorem 40.1.
"""
from __future__ import annotations

import itertools
import math
import random
import sys
from fractions import Fraction as F

RES: list[tuple[str, bool]] = []


def expect(name: str, ok: bool, detail: str = "") -> None:
    RES.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (": " + detail if detail else ""))


# --------------------------------------------------------------------- V1
def v1() -> None:
    # T = Z (checked on |t| <= 10^4), f(t) = 2t (injective, not surjective),
    # W = {id, +1}, fixed compensation c(n) = ceil(n / 2).
    f = lambda t: 2 * t
    w = lambda t: t + 1
    c = lambda n: -((-n) // 2)
    rng = range(-10_000, 10_001)
    restores = all(c(f(t)) == t and c(w(f(t))) == w(t) for t in rng)
    commutes = all(f(w(t)) == w(f(t)) for t in rng)
    surjective_on_window = all(any(f(t) == n for t in (n // 2,)) for n in (1, 3, 5))
    expect("V1 infinite T: fixed c(n)=ceil(n/2) restores f(t)=2t against {id,+1}; f not surjective, f and +1 do not commute",
           restores and not commutes and not surjective_on_window, "t in [-10^4, 10^4]")
    # Finite T, |T| = 4, exhaustive: for bijective f, a fixed c restores
    # against {id, w} iff f o w = w o f; non-injective f has no fixed c.
    n = 4
    maps = list(itertools.product(range(n), repeat=n))
    ok = True
    for fm in maps:
        inj = len(set(fm)) == n
        cs = [cm for cm in maps if all(cm[fm[t]] == t for t in range(n))]
        if not inj:
            ok &= not cs
            continue
        for wm in maps:
            works = any(all(cm[wm[fm[t]]] == wm[t] for t in range(n)) for cm in cs)
            comm = all(fm[wm[t]] == wm[fm[t]] for t in range(n))
            ok &= works == comm
    expect("V1 finite T (|T|=4, exhaustive): fixed compensation works iff f bijective and commutes with w", ok,
           f"{len(maps)} effects x {len(maps)} writers")


# --------------------------------------------------------------------- V2
def v2() -> None:
    # The model of checks.py l15_observers: T = Z_3, O = {0,1}, observer
    # update g(o, v). Abort alone returns the reader to o0 (BHG: "restoring
    # y to 1", its initial value). The counterfactual reader state is g(o0, t0).
    tot = eq = 0
    for g in itertools.product(range(2), repeat=6):
        for t0 in range(3):
            for o0 in range(2):
                tot += 1
                eq += o0 == g[o0 * 3 + t0]
    expect("V2 abort without re-execution matches the counterfactual reader only sometimes",
           0 < eq < tot, f"{eq} of {tot} (g, t0, o0) cases; re-execution is needed for the rest")


# --------------------------------------------------------------------- V3
def v3() -> None:
    # Seats booked t in {0..C}; the saga books one (t0 < C). Interleaved
    # customers book only if a seat is free (Sagas: 'performing some other
    # checks'). Effect f(t) = t + 1. Writers: id, or book_if_free.
    C = 5
    T = range(C + 1)
    f = lambda t: min(t + 1, C)
    book = lambda t: t + 1 if t < C else t
    W = [lambda t: t, book]
    sub1 = lambda s: s - 1
    wrong = [t0 for t0 in range(C) if sub1(book(f(t0))) != book(t0)]
    k_fail = [t0 for t0 in range(C) for w1 in W for w2 in W
              if w1(f(t0)) == w2(f(t0)) and w1(t0) != w2(t0)]
    expect("V3 Sagas airline with a capacity check: 'subtract one' is wrong and K fails at the last free seat",
           wrong == [C - 1] and sorted(set(k_fail)) == [C - 1],
           f"C = {C}: wrong at t0 = {wrong}, K fails at t0 = {sorted(set(k_fail))}")


# --------------------------------------------------------------------- V4
def v4() -> None:
    n = 3
    maps = list(itertools.product(range(n), repeat=n))
    rnd = random.Random(1515)
    agree = cases = 0
    for _ in range(300):
        fm = rnd.choice(maps)
        W = rnd.sample(maps, rnd.choice((3, 4)))
        k = all(not (w1[fm[t]] == w2[fm[t]] and w1[t] != w2[t]) for t in range(n) for w1 in W for w2 in W)
        cells = sorted({(w[fm[t]], t) for t in range(n) for w in W})
        ex = False
        for vals in itertools.product(range(n), repeat=len(cells)):
            cm = dict(zip(cells, vals))
            if all(cm[(w[fm[t]], t)] == w[t] for t in range(n) for w in W):
                ex = True
                break
        cases += 1
        agree += ex == k
    expect("V4 Theorem 15.2 on 300 random (f, W) with |W| in {3, 4}, |T| = 3: brute-force existence equals K",
           agree == cases, f"{agree} of {cases}")


# --------------------------------------------------------------------- V5
def srtcm(tc, te, cbs, ebs, events):
    """RFC 2697 section 3, colour-blind. events: list of ('tick',) or
    ('pkt', B). Returns final (Tc, Te) and the colours."""
    cols = []
    for ev in events:
        if ev[0] == "tick":
            if tc < cbs:
                tc += 1
            elif te < ebs:
                te += 1
        else:
            b = ev[1]
            if tc - b >= 0:
                tc -= b
                cols.append("G")
            elif te - b >= 0:
                te -= b
                cols.append("Y")
            else:
                cols.append("R")
    return tc, te, cols


def v5() -> None:
    CBS = EBS = 10
    ticks = [("tick",)] * 8
    # A: both buckets full; the attempt spends 8 green tokens.
    a_act = srtcm(CBS, EBS, CBS, EBS, [("pkt", 8)] + ticks)[:2]
    a_cf = srtcm(CBS, EBS, CBS, EBS, ticks)[:2]
    # B: E not full (Te = 2).
    b_act = srtcm(CBS, 2, CBS, EBS, [("pkt", 8)] + ticks)[:2]
    b_cf = srtcm(CBS, 2, CBS, EBS, ticks)[:2]
    # C: sustained demand: after the attempt, one 1-byte packet before each
    # update, so the counterfactual bucket never sits at its cap at an update.
    dem = [ev for _ in range(40) for ev in (("pkt", 1), ("tick",))]
    c_act = srtcm(CBS, EBS, CBS, EBS, [("pkt", 8)] + dem)
    c_cf = srtcm(CBS, EBS, CBS, EBS, dem)
    expect("V5 RFC 2697, both buckets full: after 8 updates actual equals the counterfactual", a_act == a_cf,
           f"actual {a_act}, counterfactual {a_cf}")
    expect("V5 RFC 2697, Te < EBS: Tc returns to its pre-attempt value but the 8-token deficit moves to E",
           b_act == (10, 2) and b_cf == (10, 10), f"actual {b_act}, counterfactual {b_cf}")
    expect("V5 RFC 2697, sustained demand: the deficit never closes over 40 updates",
           (c_cf[0] - c_act[0]) == 8 and c_act[2][1:] == c_cf[2],
           f"actual Tc {c_act[0]}, counterfactual Tc {c_cf[0]}")


# --------------------------------------------------------------------- V6
def v6() -> None:
    # Clausius: a cyclic engine taking Q at T0 and rejecting Qc at Tc needs
    # Qc/Tc >= Q/T0, so W = Q - Qc <= Q (1 - Tc/T0). Lost part: Tc * Q / T0.
    cases = [(F(350), F(300)), (F(300), F(300)), (F(330), F(290))]
    fr = [1 - tc / t0 for t0, tc in cases]
    expect("V6 heat rejected at T0 above the coldest reservoir Tc: up to 1 - Tc/T0 of it is recoverable as work",
           fr[0] > 0 and fr[1] == 0 and fr[2] > 0,
           ", ".join(f"T0={t0} K, Tc={tc} K: {float(x):.3f}" for (t0, tc), x in zip(cases, fr)))


# --------------------------------------------------------------------- V7
def v7() -> None:
    kB = 1.380649e-23
    kt2 = kB * 300 * math.log(2)
    h = lambda p: 0.0 if p in (0, 1) else -(p * math.log2(p) + (1 - p) * math.log2(1 - p))
    bits = 8 * 4096
    full = bits * kt2
    biased = bits * h(0.01) * kt2
    expect("V7 Landauer floor for a 4 KiB page: full-entropy 9.4e-17 J; i.i.d. bits with P(1)=0.01 only 7.6e-18 J",
           abs(full - 9.408e-17) < 1e-19 and abs(biased - 7.60e-18) < 5e-20,
           f"H(0.01) = {h(0.01):.4f} bit per bit; {full:.3e} J vs {biased:.3e} J")


# --------------------------------------------------------------------- V8
def v8() -> None:
    # Two-level system, E_lam(x) = lam * x, beta = 1. Step: lam jumps, then a
    # heat-bath (Glauber) resampling at the new lam, which satisfies detailed
    # balance. Work = energy change at jumps; heat = energy change at moves.
    def eq(lam):
        z = 1 + math.exp(-lam)
        return [1 / z, math.exp(-lam) / z], -math.log(z)

    def paths(lams, rho0, order):
        """Exact enumeration. order 'jump-move' (forward) or 'move-jump'
        (time reverse). Returns list of (prob, work)."""
        out = []
        steps = len(lams) - 1
        for x0 in (0, 1):
            for moves in itertools.product((0, 1), repeat=steps):
                p, wk, x, lam = rho0[x0], 0.0, x0, lams[0]
                for s in range(steps):
                    nxt = lams[s + 1]
                    if order == "jump-move":
                        wk += (nxt - lam) * x
                        lam = nxt
                        p *= eq(lam)[0][moves[s]]
                        x = moves[s]
                    else:
                        p *= eq(lam)[0][moves[s]]
                        x = moves[s]
                        wk += (nxt - lam) * x
                        lam = nxt
                out.append((p, wk))
        return out

    lams = [0.0, 1.5, 3.0, 4.0]
    (r0, f0), (rN, fN) = eq(lams[0]), eq(lams[-1])
    dF = fN - f0
    fwd = [(p, wk - dF) for p, wk in paths(lams, r0, "jump-move")]  # omega = W - dF
    rev = [(p, wk + dF) for p, wk in paths(lams[::-1], rN, "move-jump")]  # omega_R = W_R - (F0 - FN)

    def dist(ps):
        d = {}
        for p, om in ps:
            k = round(om, 9)
            d[k] = d.get(k, 0.0) + p
        return d

    dF_, dR_ = dist(fwd), dist(rev)
    crooks = all(abs(dF_[om] / dR_[round(-om, 9)] / math.exp(om) - 1) < 1e-6 for om in dF_ if dF_[om] > 0)
    ift = abs(sum(p * math.exp(-om) for p, om in fwd) - 1) < 1e-12
    markov = all(sum(p for p, om in fwd if om <= -z) <= math.exp(-z) + 1e-15 for z in (0.1, 0.5, 1.0, 2.0))
    # Another protocol (not the reverse of anything above), same hypotheses.
    lams2 = [2.0, 0.5, 0.0, 1.0, 2.5]
    (s0, g0), (sN, gN) = eq(lams2[0]), eq(lams2[-1])
    fwd2 = [(p, wk - (gN - g0)) for p, wk in paths(lams2, s0, "jump-move")]
    ift2 = abs(sum(p * math.exp(-om) for p, om in fwd2) - 1) < 1e-12
    markov2 = all(sum(p for p, om in fwd2 if om <= -z) <= math.exp(-z) + 1e-15 for z in (0.1, 0.5, 1.0, 2.0))
    expect("V8 Crooks toy, equilibrium start: eq. (2) P_F(w)/P_R(-w) = e^w, eq. (4) <e^-w> = 1, and P(w <= -z) <= e^-z",
           crooks and ift and markov and ift2 and markov2, f"{len(fwd)} forward paths; second protocol {len(fwd2)} paths")
    # Without the equilibrium start: x = 1 with certainty at lam = 6, then lam -> 0.
    lams3 = [6.0, 0.0]
    (_, h0), (_, hN) = eq(lams3[0]), eq(lams3[-1])
    fwd3 = [(p, wk - (hN - h0)) for p, wk in paths(lams3, [0.0, 1.0], "jump-move")]
    z = 5.0
    p_neg = sum(p for p, om in fwd3 if om <= -z)
    expect("V8 non-equilibrium start (stored energy): P(w <= -5) = 1 > e^-5, so the bound needs the theorem's hypothesis",
           abs(p_neg - 1) < 1e-12 and p_neg > math.exp(-z), f"P = {p_neg:.3f}")


# --------------------------------------------------------------------- V9
def v9() -> None:
    grid = [F(0), F(1, 4), F(1, 2), F(3, 4), F(1)]
    ok = True
    n = 0
    for k in (2, 3):
        for ds in itertools.product(grid, repeat=k):
            n += 1
            ind = 1 - math.prod((1 - d for d in ds), start=F(1))
            # Adversary: failure events laid end to end on [0,1) (wrapping
            # when the sum exceeds 1), each failure a huge same-sign value,
            # so the output fails exactly on the union.
            cuts, pos, cover = [], F(0), set()
            atoms = sorted({F(0), F(1)} | {(sum(ds[:i + 1], F(0))) % 1 for i in range(k)} |
                           {sum(ds[:i], F(0)) % 1 for i in range(k)})
            for lo, hi in zip(atoms, atoms[1:]):
                mid = (lo + hi) / 2
                for i in range(k):
                    a = sum(ds[:i], F(0))
                    b = a + ds[i]
                    if any(a <= mid + m < b for m in (0, 1, 2, 3)):
                        cover.add((lo, hi))
            p_fail = sum((hi - lo for lo, hi in cover), F(0))
            marg_ok = True
            for i in range(k):  # each marginal failure probability is exactly delta_i
                a = sum(ds[:i], F(0))
                mass = sum((hi - lo for lo, hi in zip(atoms, atoms[1:])
                            if any(a <= (lo + hi) / 2 + m < a + ds[i] for m in (0, 1, 2, 3))), F(0))
                marg_ok &= mass == ds[i]
            viol = p_fail > ind
            pred = sum(1 for d in ds if 0 < d < 1) >= 2 and all(d < 1 for d in ds)
            ok &= marg_ok and p_fail == min(F(1), sum(ds, F(0))) and viol == pred
    expect("V9 R-PROB-IND on prob records: violated iff >= 2 deltas in (0,1) and none = 1 (union attained by a coupling)",
           ok, f"{n} delta vectors, k = 2 and 3, nonzero coefficients")
    # delta = (0, 1/2): non-degenerate laws are admissible for both records,
    # yet the rule is sound for every coupling (it equals the union bound).
    d1, d2 = F(0), F(1, 2)
    expect("V9 so 'two non-degenerate terms' is not the R-PROB-IND condition: delta = (0, 1/2) admits no violation",
           1 - (1 - d1) * (1 - d2) == d1 + d2)


def main() -> int:
    print("verify_adversarial.py for 2026-11-30-formal-wp1-proofs-L15-L19-L40.md")
    print(f"python {sys.version.split()[0]}")
    for fn in (v1, v2, v3, v4, v5, v6, v7, v8, v9):
        fn()
    bad = [n for n, ok in RES if not ok]
    print(f"{len(RES) - len(bad)} of {len(RES)} expectations hold")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
