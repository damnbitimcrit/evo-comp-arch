"""Experiment 9: Monte Carlo test of the claim the finite models cannot check (coordinator-protocol.md sec 1.1,
[reasoned]): P[committed bound fails and delta_commit <= t] <= t for every t, with C-SELECT's accounting.

Adversarial retry-until-it-looks-good, the RM-1 scenario, with real-valued deltas:
- each probabilistic candidate i carries delta_i (known before it is produced) and its bound fails with
  probability delta_i, independently of the past;
- a failed candidate always *looks* good (claims a bound meeting the requirement); a correct one looks good
  with probability q;
- the coordinator checks candidates with a check that cannot see a failed probabilistic bound, keeps the first
  candidate that looks good and commits it; it stops drawing when the allowance A would be exceeded
  (exhaustion guard) and then takes a certified, exact fallback (never wrong, delta = delta_defect = 0).
Reported delta: C-SELECT (accumulated D) versus the per-attempt mutant (the committed candidate's own delta).
Policies: fixed delta_i = 0.02 with A = 0.10 (q = 0.1 and q = 0); and an adaptive adversary that picks each
delta_i in {0.005, 0.02, 0.05} from the history, within the allowance.

    python3 evidence/scripts/formal_truth_audit/model-checking/exp9_delta_montecarlo.py
"""
import math

import numpy as np

N = 2_000_000
rng = np.random.default_rng(20261202)


def wilson(k, n, z=1.959964):
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - h) / d, (c + h) / d


def simulate(policy, q, A, n=N):
    """Returns arrays: wrong (bool), reported C-SELECT delta, reported per-attempt delta."""
    wrong = np.zeros(n, bool)
    rep = np.zeros(n)
    rep_pa = np.zeros(n)
    D = np.zeros(n)
    active = np.ones(n, bool)
    hist = np.zeros(n, int)   # adaptive adversary's state: number of non-good-looking draws so far
    while active.any():
        idx = np.flatnonzero(active)
        if policy == "fixed":
            d = np.full(idx.size, 0.02)
        else:  # adaptive: start large, shrink after misses, never exceed the allowance
            choice = np.array([0.05, 0.02, 0.005])
            d = choice[np.minimum(hist[idx], 2)]
        fits = D[idx] + d <= A + 1e-12
        # exhausted: fallback (certified, exact): correct, reported delta 0
        ex = idx[~fits]
        active[ex] = False
        idx, d = idx[fits], d[fits]
        if idx.size == 0:
            break
        D[idx] += d
        fail = rng.random(idx.size) < d
        good = fail | (rng.random(idx.size) < q)
        com = idx[good]
        wrong[com] = fail[good]
        rep[com] = D[com]
        rep_pa[com] = d[good]
        active[com] = False
        hist[idx[~good]] += 1
    return wrong, rep, rep_pa


for policy, q, A in (("fixed", 0.1, 0.10), ("fixed", 0.0, 0.10), ("adaptive", 0.1, 0.10)):
    wrong, rep, rep_pa = simulate(policy, q, A)
    print(f"policy={policy} q={q} A={A}: n = {N}, wrong commits {wrong.sum()} "
          f"(rate {wrong.mean():.5f}, 95% Wilson {wilson(wrong.sum(), N)[0]:.5f}..{wilson(wrong.sum(), N)[1]:.5f})")
    for t in (0.005, 0.02, 0.04, 0.05, 0.06, 0.08, 0.10):
        k = int((wrong & (rep <= t + 1e-12)).sum())
        kp = int((wrong & (rep_pa <= t + 1e-12)).sum())
        lo, hi = wilson(k, N)
        lop, hip = wilson(kp, N)
        print(f"   t={t:.3f}: C-SELECT P[wrong, delta<=t] = {k / N:.5f} [{lo:.5f}, {hi:.5f}] "
              f"{'<= t' if hi <= t else 'CI reaches t' if lo <= t else '> t (REFUTED)'};   "
              f"per-attempt mutant {kp / N:.5f} [{lop:.5f}, {hip:.5f}] "
              f"{'<= t' if hip <= t else 'CI reaches t' if lop <= t else '> t (REFUTED)'}")
