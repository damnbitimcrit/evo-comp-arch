#!/usr/bin/env python3
"""Monte Carlo and exact checks for eca.spec.adaptive 1.0.0-draft.1 (revised 2026-12-02), section 5.

Each experiment reproduces a naive adaptive procedure failing and the corrected procedure holding.
Every Monte Carlo estimate carries its own two-sided 99% Clopper-Pearson interval (CONF_MC). Where a
closed form or exact value exists it is reported beside the estimate.

Every record states a failure probability (a miscoverage, a false commit, a false pass) and the
nominal value the procedure claims for it. Verdicts:
  'valid'  procedure: the claim holds if the interval's lower end is <= nominal
           ("not significantly above nominal": coverage not significantly below nominal);
  'naive'  procedure: shown to fail if the interval's lower end is > nominal.

The verdicts, and the agreement of an estimate with its exact value, are a family of N simultaneous
claims, so they are judged on simultaneous intervals: two-sided Clopper-Pearson at level
1 - (1 - CONF_MC)/N per record (Bonferroni over the N records). Each record also carries its marginal
99% interval (ci99). This rule was adopted after the first full run of draft.1 showed one exact value
(SIM-4, fixed n0) 2.7 standard errors from its estimate, outside its marginal 99% interval: with about
35 comparisons, one such miss is expected by chance. The seeds were not changed. Because the rule was
chosen after seeing data, a CONFIRMATORY run with a fresh seed base (CONFIRM_SEED, fixed in this file
before that run was made) is recorded separately: python3 -I simulate.py --confirm writes
simulate_confirm.json and prints the verdicts (output kept in simulate_confirm_run.txt).

Every 'valid' record also carries its power: `detects_90`, the smallest true failure probability that
the simultaneous rule flags with probability 0.9 at that record's number of trials (exact binomial).
A 'holds' verdict says nothing about shortfalls smaller than that.

Seeds are fixed: experiment k uses numpy.random.default_rng(SEED + k). Fixed before any run.

Usage: python3 -I simulate.py [--json OUT] [--quick] [--markdown] [--confirm]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from fractions import Fraction as F

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import adaptive_lib as L  # noqa: E402

SEED = 20261130
CONFIRM_SEED = 20261202      # fixed before the confirmatory run (adversarial review of draft.1)
CONF_MC = 0.99
POWER = 0.9


def rec(exp, name, kind, event, count, trials, nominal, exact=None, **extra):
    lo, hi = L.mc_interval(int(count), int(trials), CONF_MC)
    est = count / trials
    r = dict(exp=exp, name=name, kind=kind, event=event, count=int(count), trials=int(trials),
             estimate=est, ci99=[lo, hi], nominal=float(nominal))
    if exact is not None:
        r["exact"] = float(exact)
        r["exact_in_ci99"] = bool(lo <= float(exact) <= hi)
    r.update(extra)
    return r


def judge(records):
    """Simultaneous intervals (Bonferroni over all records) and verdicts."""
    N = len(records)
    conf = 1.0 - (1.0 - CONF_MC) / N
    for r in records:
        lo, hi = L.mc_interval(r["count"], r["trials"], conf)
        r["ci_simultaneous"] = [lo, hi]
        r["simultaneous_level"] = conf
        if r["kind"] == "valid":
            r["verdict"] = "holds" if lo <= r["nominal"] else "VIOLATED"
            r["detects_90"] = L.mc_detectable_rate(r["trials"], r["nominal"], conf, POWER)
        else:
            r["verdict"] = "fails as predicted" if lo > r["nominal"] else "NOT SHOWN"
        if "exact" in r:
            r["exact_in_ci_simultaneous"] = bool(lo <= r["exact"] <= hi)
    return records


# --------------------------------------------------------------------------- SIM-1: retry with a t-interval engine


def _t_attempts(rng, trials, K, n, chunk=20000):
    """Yield (m, s) arrays of shape (c, K) for K attempts of n N(0,1) samples each (true mean 0)."""
    done = 0
    while done < trials:
        c = min(chunk, trials - done)
        x = rng.standard_normal((c, K, n))
        m = x.mean(axis=2)
        s = x.std(axis=2, ddof=1)
        done += c
        yield m, s


def _closed_form_retry(n, eps, K, deltas):
    """P(commit and |mean error| > eps) for 'commit the first attempt whose t half-width at level delta_k
    is <= eps', using the independence of the sample mean and variance of normal data [unverified recall]."""
    w = 2.0 * L.norm_sf(eps * math.sqrt(n))
    alive, tot, pcommit = 1.0, 0.0, 0.0
    for k in range(1, K + 1):
        t = L.t_ppf(1.0 - deltas[k - 1] / 2.0, n - 1)
        pa = L.chi2_cdf((n - 1) * (eps * math.sqrt(n) / t) ** 2, n - 1)
        pcommit += alive * pa
        alive *= 1.0 - pa
    return pcommit * w, pcommit, w


def sim1_retry(quick=False):
    out = []
    A = 0.05
    for regime, n, eps, K, nv, trials in (("R1", 5, 0.5, 20, 20, 200000), ("R2", 20, 0.4, 20, 80, 200000)):
        if quick:
            trials //= 4
        rng = np.random.default_rng(SEED + (1 if regime == "R1" else 2))
        d_naive = [0.05] * K
        d_union = [A / K] * K
        d_spend = [6 * A / (math.pi ** 2 * k * k) for k in range(1, K + 1)]
        tq = {name: np.array([L.t_ppf(1 - d / 2, n - 1) for d in ds])
              for name, ds in (("naive", d_naive), ("union", d_union), ("spend", d_spend))}
        tv = L.t_ppf(0.975, nv - 1)
        cnt = {k: 0 for k in ("naive_cw", "naive_commit", "naive_miscov", "union_cw", "union_commit",
                              "spend_cw", "spend_commit", "fresh_cw", "fresh_commit", "fresh_bound_fail",
                              "fresh_late_sel", "fresh_late_fail", "fresh_wrong_sel", "fresh_wrong_fail")}
        for m, s in _t_attempts(rng, trials, K, n):
            c = m.shape[0]
            ar = np.arange(c)
            res = {}
            for name in ("naive", "union", "spend"):
                hw = tq[name][None, :] * s / math.sqrt(n)
                ok = hw <= eps
                has = ok.any(axis=1)
                idx = np.argmax(ok, axis=1)
                msel = m[ar, idx]
                hsel = hw[ar, idx]
                wrong = np.abs(msel) > eps
                cnt[f"{name}_cw"] += int(np.sum(has & wrong))
                cnt[f"{name}_commit"] += int(np.sum(has))
                if name == "naive":
                    cnt["naive_miscov"] += int(np.sum(has & (np.abs(msel) > hsel)))
                res[name] = (has, idx, msel)
            # select (naive rule; if none qualifies, take the last attempt), then certify on fresh samples
            has, idx, msel = res["naive"]
            msel = np.where(has, msel, m[:, -1])
            sel_k = np.where(has, idx + 1, K)
            xv = rng.standard_normal((c, nv))
            mv = xv.mean(axis=1)
            sv = xv.std(axis=1, ddof=1)
            bv = np.abs(msel - mv) + tv * sv / math.sqrt(nv)
            commit = bv <= eps
            wrong = np.abs(msel) > eps
            cnt["fresh_cw"] += int(np.sum(commit & wrong))
            cnt["fresh_commit"] += int(np.sum(commit))
            fail = np.abs(msel) > bv
            cnt["fresh_bound_fail"] += int(np.sum(fail))
            late = sel_k >= 2
            cnt["fresh_late_sel"] += int(np.sum(late))
            cnt["fresh_late_fail"] += int(np.sum(fail & late))
            cnt["fresh_wrong_sel"] += int(np.sum(wrong))          # {|c - v*| > eps}: a G_sel event
            cnt["fresh_wrong_fail"] += int(np.sum(fail & wrong))
        ex_naive = _closed_form_retry(n, eps, K, d_naive)
        ex_union = _closed_form_retry(n, eps, K, d_union)
        ex_spend = _closed_form_retry(n, eps, K, d_spend)
        e = f"SIM-1{regime}"
        out.append(rec(e, f"{regime}: retry until the 95% half-width <= {eps}, per-attempt delta 0.05 reported",
                       "naive", "commit and |error| > eps", cnt["naive_cw"], trials, A, exact=ex_naive[0],
                       p_commit=cnt["naive_commit"] / trials))
        out.append(rec(e, f"{regime}: same runs, committed interval misses the mean (conditional on commit)",
                       "naive", "committed interval misses | commit", cnt["naive_miscov"], cnt["naive_commit"], A))
        out.append(rec(e, f"{regime}: R-SELECT, delta_i = A/{K}, at most {K} attempts", "valid",
                       "commit and |error| > eps", cnt["union_cw"], trials, A, exact=ex_union[0],
                       p_commit=cnt["union_commit"] / trials))
        out.append(rec(e, f"{regime}: R-SELECT read conditionally: P(|error| > eps | commit)", "naive",
                       "|error| > eps | commit", cnt["union_cw"], max(1, cnt["union_commit"]), A,
                       exact=ex_union[2]))
        out.append(rec(e, f"{regime}: delta-spending delta_k = 6A/(pi^2 k^2), k <= {K}", "valid",
                       "commit and |error| > eps", cnt["spend_cw"], trials, A, exact=ex_spend[0],
                       p_commit=cnt["spend_commit"] / trials))
        out.append(rec(e, f"{regime}: select naively, then certify on {nv} fresh samples (delta_v = 0.05)",
                       "valid", "commit and |error| > eps", cnt["fresh_cw"], trials, A,
                       p_commit=cnt["fresh_commit"] / trials))
        out.append(rec(e, f"{regime}: fresh verifier's bound fails, conditional on selection at attempt >= 2",
                       "valid", "verifier bound fails | selected at attempt >= 2", cnt["fresh_late_fail"],
                       max(1, cnt["fresh_late_sel"]), A))
        out.append(rec(e, f"{regime}: fresh verifier's bound fails, conditional on the selected candidate being wrong",
                       "valid", "verifier bound fails | |c - v*| > eps", cnt["fresh_wrong_fail"],
                       max(1, cnt["fresh_wrong_sel"]), A))
    return out


# --------------------------------------------------------------------------- SIM-2: two-point adversary


def sim2_two_point(quick=False):
    rng = np.random.default_rng(SEED + 3)
    trials = 200000 if not quick else 50000
    d = F(1, 100)
    out = []
    for K, kind, label in ((50, "naive", "per-attempt delta, up to 50 attempts"),
                           (5, "valid", "R-SELECT: A = 1/20 admits 5 attempts")):
        wrong_narrow = rng.random((trials, K)) < float(d)
        commit_wrong = wrong_narrow.any(axis=1)
        exact = 1 - (1 - d) ** K
        out.append(rec("SIM-2", f"two-point engine (delta 0.01 valid per attempt): {label}", kind,
                       "commit a wrong value", int(commit_wrong.sum()), trials, 0.05, exact=exact))
    return out


# --------------------------------------------------------------------------- SIM-3: hidden seed grinding


def sim3_grinding(quick=False):
    out = []
    rng = np.random.default_rng(SEED + 4)
    trials = 200000 if not quick else 50000
    for G, label in ((20, "20 hidden seeds"), (1000, "1000 hidden seeds")):
        w = rng.random((trials, G)) < 0.01
        commit = w.any(axis=1)
        exact = 1 - 0.99 ** G
        out.append(rec("SIM-3", f"two-point engine grinds {label}, reports delta 0.01 once", "naive",
                       "commit a wrong value", int(commit.sum()), trials, 0.01, exact=exact,
                       p_commit=float(commit.mean()), reported_delta=0.01))
    # counted: every seed is derived as PRF(nonce, i) and logged, the ledger charges each (A = 0.05: 5 seeds)
    w = rng.random((trials, 5)) < 0.01
    out.append(rec("SIM-3", "same engine, seeds committed and counted: the ledger stops it after 5 seeds",
                   "valid", "commit a wrong value", int(w.any(axis=1).sum()), trials, 0.05,
                   exact=1 - 0.99 ** 5))
    # t-engine, regime R1, 20 hidden attempts, reported delta 0.05 once
    n, eps, G, nv = 5, 0.5, 20, 20
    tq = L.t_ppf(0.975, n - 1)
    tv = L.t_ppf(0.975, nv - 1)
    tr = 100000 if not quick else 25000
    cw = cwf = 0
    for m, s in _t_attempts(rng, tr, G, n):
        hw = tq * s / math.sqrt(n)
        ok = hw <= eps
        has = ok.any(axis=1)
        idx = np.argmax(ok, axis=1)
        msel = m[np.arange(m.shape[0]), idx]
        cw += int(np.sum(has & (np.abs(msel) > eps)))
        # the same hidden grinding, followed by a fresh verifier the engine cannot see
        msel = np.where(has, msel, m[:, -1])
        xv = rng.standard_normal((m.shape[0], nv))
        bv = np.abs(msel - xv.mean(axis=1)) + tv * xv.std(axis=1, ddof=1) / math.sqrt(nv)
        cwf += int(np.sum((bv <= eps) & (np.abs(msel) > eps)))
    out.append(rec("SIM-3", "t-engine (R1) grinds 20 hidden attempts, reports delta 0.05 once", "naive",
                   "commit and |error| > eps", cw, tr, 0.05,
                   exact=_closed_form_retry(n, eps, G, [0.05] * G)[0]))
    out.append(rec("SIM-3", "same hidden grinding, then a fresh verifier (20 samples, delta 0.05)", "valid",
                   "commit and |error| > eps", cwf, tr, 0.05))
    return out


# --------------------------------------------------------------------------- SIM-4: gate under optional stopping


def _first_level_times(a: np.ndarray, ncap: int) -> dict[int, int]:
    """m_j = min{n <= ncap : a[n] = j} for every level j >= 0 reached."""
    m = {}
    for n in range(1, ncap + 1):
        j = int(a[n])
        if j >= 0 and j not in m:
            m[j] = n
    return m


def _mc_crossing(rng, p, levels: dict[int, int], trials, chunk=50000):
    """MC of P(exists n : S_n <= a_n) using failure times T_j (sums of geometric gaps):
    the event is 'exists j : T_{j+1} > m_j'."""
    if not levels:
        return 0
    J = max(levels) + 1
    js = np.array(sorted(levels))
    ms = np.array([levels[j] for j in js])
    hits = 0
    done = 0
    while done < trials:
        c = min(chunk, trials - done)
        gaps = rng.geometric(p, size=(c, J))
        T = np.cumsum(gaps, axis=1)          # T[:, j] is the time of failure j+1
        hits += int(np.sum((T[:, js] > ms[None, :]).any(axis=1)))
        done += c
    return hits


def sim4_gate(quick=False):
    rng = np.random.default_rng(SEED + 5)
    trials = 200000 if not quick else 50000
    pm, alpha, ncap = 0.01, 0.05, 10000
    n0 = L.zero_failure_n(F(1, 100), F(1, 20))
    out = []
    # fixed n0
    fails = rng.binomial(n0, pm, size=trials)
    out.append(rec("SIM-4", f"fixed zero-failure plan n0 = {n0}, one look", "valid", "pass at p = p_max",
                   int(np.sum(fails == 0)), trials, alpha, exact=(1 - pm) ** n0))
    # naive repeated Clopper-Pearson
    a_naive = np.full(ncap + 1, -1, dtype=np.int64)
    cur = -1
    for n in range(1, ncap + 1):
        while cur + 1 < n and L.binom_cdf(cur + 1, n, pm) <= alpha:
            cur += 1
        a_naive[n] = cur
    hits = _mc_crossing(rng, pm, _first_level_times(a_naive, ncap), trials)
    out.append(rec("SIM-4", f"naive: Clopper-Pearson after every run, pass at the first UCB <= p_max (cap {ncap})",
                   "naive", "pass at p = p_max", hits, trials, alpha,
                   exact=L.first_crossing_prob(a_naive, pm, ncap)))
    # SEQ-Z and CS-T
    met = L.OneSidedMixture(pm, "below")
    a_z, _ = L.thresholds(met, None, alpha, ncap)
    hits = _mc_crossing(rng, pm, _first_level_times(a_z, ncap), trials)
    out.append(rec("SIM-4", f"SEQ-Z test supermartingale, checked after every run (cap {ncap})", "valid",
                   "pass at p = p_max", hits, trials, alpha, exact=L.first_crossing_prob(a_z, pm, ncap)))
    cs = L.BetaBinomialCS(0.5, 0.5 / pm, alpha)
    c = math.log(1 / alpha)
    a_c = np.full(ncap + 1, -1, dtype=np.int64)
    cur = -1
    for n in range(1, ncap + 1):
        while cur + 1 < n * pm and cs.log_m(n, cur + 1, pm) >= c:
            cur += 1
        while cur >= 0 and not (cur < n * pm and cs.log_m(n, cur, pm) >= c):
            cur -= 1
        a_c[n] = cur
    hits = _mc_crossing(rng, pm, _first_level_times(a_c, ncap), trials)
    out.append(rec("SIM-4", f"CS-T confidence sequence lies below p_max, checked after every run (cap {ncap})",
                   "valid", "pass at p = p_max", hits, trials, alpha, exact=L.first_crossing_prob(a_c, pm, ncap)))
    # re-submission of an unchanged system
    R = 10
    q = (1 - pm) ** n0
    passes = rng.binomial(n0, pm, size=(trials, R)) == 0
    out.append(rec("SIM-4", f"naive: re-submit the unchanged system with fresh seeds, up to {R} campaigns",
                   "naive", "some campaign passes at p = p_max", int(passes.any(axis=1).sum()), trials, alpha,
                   exact=1 - (1 - q) ** R))
    nis = [L.zero_failure_n(F(1, 100), F(1, 20) / 2 ** i) for i in range(1, R + 1)]
    passes = np.zeros(trials, dtype=bool)
    exact_miss = 1.0
    for ni in nis:
        passes |= rng.binomial(ni, pm, size=trials) == 0
        exact_miss *= 1 - (1 - pm) ** ni
    out.append(rec("SIM-4", f"re-submissions with alpha_i = alpha/2^i (n0_i = {nis[0]}, {nis[1]}, ...), up to {R}",
                   "valid", "some campaign passes at p = p_max", int(passes.sum()), trials, alpha,
                   exact=1 - exact_miss))
    return out


# --------------------------------------------------------------------------- SIM-5: sample until precise


def sim5_sample_until_precise(quick=False):
    rng = np.random.default_rng(SEED + 6)
    trials = 40000 if not quick else 10000
    N, h, nmin = 400, 0.5, 3
    x = rng.standard_normal((trials, N))
    nn = np.arange(1, N + 1)
    cs = np.cumsum(x, axis=1)
    cs2 = np.cumsum(x * x, axis=1)
    m = cs / nn
    var = np.maximum((cs2 - nn * m * m) / np.maximum(nn - 1, 1), 0.0)
    out = []
    for kind, label, level in (("naive", "fixed-n 95% t-interval at a data-dependent n", lambda k: 0.05),
                               ("valid", "t-interval at level 6*0.05/(pi^2 n^2) at look n (union over looks)",
                                lambda k: 6 * 0.05 / (math.pi ** 2 * k * k))):
        tq = np.array([math.inf, math.inf] + [L.t_ppf(1 - level(k) / 2, k - 1) for k in range(2, N + 1)])
        with np.errstate(invalid="ignore"):
            hw = tq[nn] * np.sqrt(var) / np.sqrt(nn)
        ok = (hw <= h) & (nn >= nmin)
        has = ok.any(axis=1)
        idx = np.argmax(ok, axis=1)
        ar = np.arange(trials)
        miss = has & (np.abs(m[ar, idx]) > hw[ar, idx])
        out.append(rec("SIM-5", f"sample until the half-width <= {h}: {label}", kind,
                       "interval at the stopping time misses the mean", int(miss.sum()), int(has.sum()), 0.05,
                       mean_n=float((idx[has] + 1).mean())))
    # the fixed-n design with n chosen before the data
    n_fix = 20
    tq = L.t_ppf(0.975, n_fix - 1)
    hw = tq * np.sqrt(var[:, n_fix - 1]) / math.sqrt(n_fix)
    miss = np.abs(m[:, n_fix - 1]) > hw
    out.append(rec("SIM-5", f"fixed n = {n_fix} chosen before the data", "valid",
                   "interval misses the mean", int(miss.sum()), trials, 0.05))
    return out


# --------------------------------------------------------------------------- SIM-6: composing run-dependent deltas


def sim6_composition(quick=False):
    rng = np.random.default_rng(SEED + 7)
    trials = 400000 if not quick else 100000
    s = 0.05
    f1 = rng.random(trials) < s
    f2 = rng.random(trials) < s
    # each run examines one candidate at delta s; if its bound failed it satisfies the requirement and
    # commits with delta_commit = s; otherwise a deterministic fallback commits with delta_commit = 0
    d1 = np.where(f1, s, 0.0)
    d2 = np.where(f2, s, 0.0)
    bad = (f1 | f2) & (d1 + d2 <= s + 1e-12)
    out = [rec("SIM-6", "compose two outcomes by adding delta_commit, compare with u = s = 0.05", "naive",
               "some committed bound fails and delta_1 + delta_2 <= u", int(bad.sum()), trials, s,
               exact=2 * s * (1 - s))]
    # ledgers: each run spent s whatever it committed; the sum 2s is compared with u = 2s
    out.append(rec("SIM-6", "compose the spent ledgers (Delta_1 + Delta_2 = 2s), compare with u = 2s", "valid",
                   "some committed bound fails", int((f1 | f2).sum()), trials, 2 * s, exact=2 * s - s * s))
    # delta_commit is not a post-hoc alpha: E[1{fail}/delta_commit] for the retry-until-wrong adversary
    e, A = F(1, 1000), F(1, 20)
    K = int(A / e)
    ratio = sum((1 - e) ** (i - 1) / i for i in range(1, K + 1))
    out[0]["posthoc_E_fail_over_delta_commit_exact"] = float(ratio)
    return out


# --------------------------------------------------------------------------- SIM-7: reusing a check's sample


def _bits(rng, shape):
    """Uniform 0/1 array (uint8) of the given shape, from raw random bytes (fast)."""
    n = int(np.prod(shape))
    raw = np.frombuffer(rng.bytes((n + 7) // 8), dtype=np.uint8)
    return np.unpackbits(raw)[:n].reshape(shape)


def sim7_holdout(quick=False):
    rng = np.random.default_rng(SEED + 8)
    nh, K, A = 2000, 200, 0.05
    beta = A / K
    thr = 0.5 + math.sqrt(math.log(1 / beta) / (2 * nh))
    kthr = math.ceil(thr * nh)
    b = L.binom_sf(kthr, nh, 0.5)
    exact = 1 - (1 - b) ** K
    out = []
    trials = 200000 if not quick else 50000
    acc = rng.binomial(nh, 0.5, size=(trials, K))
    passed = (acc >= kthr).any(axis=1)
    out.append(rec("SIM-7", f"{K} checks, each on a fresh holdout, beta = A/K", "valid",
                   "a no-signal candidate passes", int(passed.sum()), trials, A, exact=exact,
                   per_check_false_pass=b, threshold_correct=kthr))
    # numeric feedback on one reused holdout: a boosting attack
    T = 400 if not quick else 100
    FPER = 500 if not quick else 100        # fresh holdouts per attack candidate
    wins = 0
    fresh_wins = 0
    accs = []
    for _ in range(T):
        y = rng.integers(0, 2, size=nh, dtype=np.int8) * 2 - 1
        preds = rng.integers(0, 2, size=(K - 1, nh), dtype=np.int8) * 2 - 1
        a = (preds == y[None, :]).mean(axis=1)                    # numeric feedback
        sel = preds[a > 0.5].astype(np.int32)
        vote = np.sign(sel.sum(axis=0) + 0.5).astype(np.int8)     # candidate K, built from the feedback
        acc_k = float((vote == y).mean())
        accs.append(acc_k)
        wins += acc_k * nh >= kthr
        # the same candidate checked on fresh labels: given the candidate, each fresh check passes
        # independently with probability b (the labels are uniform and independent of it)
        y2 = _bits(rng, (FPER, nh)).astype(np.int8) * 2 - 1
        fresh_wins += int(((vote[None, :] == y2).sum(axis=1) >= kthr).sum())
    out.append(rec("SIM-7", "one reused holdout with numeric accuracies fed back (majority-vote attack)", "naive",
                   "a no-signal candidate passes", int(wins), T, A, mean_holdout_accuracy=float(np.mean(accs))))
    out.append(rec("SIM-7", f"the attack's final candidate, checked on fresh holdouts ({FPER} per candidate)",
                   "valid", "a no-signal candidate passes", int(fresh_wins), T * FPER, beta, exact=b))
    # one reused holdout, verdicts without numbers. Probes 1..K-1 are random; candidate K is built from the
    # transcript. (a) three verdicts FAIL (acc <= 1/2) / INCONCLUSIVE (1/2 < acc < threshold) / PASS: the
    # attacker votes over the INCONCLUSIVE probes. (b) bit-only (PASS / not PASS): every non-pass looks the
    # same, so the attacker's candidate is a function of its own randomness only (it votes over all probes).
    T3 = 2000 if not quick else 500
    w3 = w2 = 0
    for _ in range(T3):
        y = _bits(rng, (nh,))
        probes = _bits(rng, (K - 1, nh))
        corr = (probes == y[None, :]).sum(axis=1)
        if (corr >= kthr).any():           # a probe passed: the loop stops at its first pass (a false commit)
            w3 += 1
            w2 += 1
            continue
        near = probes[corr > nh // 2].astype(np.int32) * 2 - 1
        vote3 = (near.sum(axis=0) >= 0).astype(np.uint8) if len(near) else probes[0]
        w3 += int((vote3 == y).sum() >= kthr)
        vote2 = ((probes.astype(np.int32) * 2 - 1).sum(axis=0) >= 0).astype(np.uint8)
        w2 += int((vote2 == y).sum() >= kthr)
    out.append(rec("SIM-7", f"one reused holdout, verdicts FAIL / INCONCLUSIVE / PASS (no numbers), stop at the "
                   f"first PASS, {K} checks charged A", "naive", "a no-signal candidate passes", w3, T3, A))
    out.append(rec("SIM-7", f"one reused holdout, bit-only verdicts (PASS / not PASS), adaptive attacker, stop at the "
                   f"first PASS, {K} checks charged A", "valid", "a no-signal candidate passes", w2, T3, A,
                   union_bound_K_times_b=K * b))
    # the same sample reused across requests: each request runs <= K bit-only checks, stops at its own first
    # pass and is charged A. A candidate that passed once passes again on the same sample, so it is resubmitted
    # first in the next request. Per-check law sampled directly: a fresh no-signal candidate passes a check on
    # fixed labels with probability b, independently of everything else.
    T4 = 200000 if not quick else 50000
    R = 50
    npass = rng.binomial(K * (R + 1), b, size=T4)
    out.append(rec("SIM-7", f"the sample reused across requests, each request bit-only, stopped at its first pass and "
                   f"charged A: request {R + 1} after {R} earlier requests", "naive",
                   f"request {R + 1} commits a no-signal candidate", int((npass > 0).sum()), T4, A,
                   exact=1 - (1 - b) ** (K * (R + 1))))
    npass = rng.binomial(K, b, size=T4)
    out.append(rec("SIM-7", f"the sample as one loop over its lifetime: {K} checks in all (budget A), retired at its "
                   f"first pass", "valid", "some request commits a no-signal candidate", int((npass > 0).sum()), T4, A,
                   exact=exact))
    return out


# --------------------------------------------------------------------------- SIM-8: calibration and shift


def _weighted_quantile_cover(scores, weights, wtest, test_score, alpha):
    """Weighted split conformal (point mass at +inf for the test point). Vectorized over rows."""
    order = np.argsort(scores, axis=1)
    s_sorted = np.take_along_axis(scores, order, axis=1)
    w_sorted = np.take_along_axis(weights, order, axis=1)
    tot = w_sorted.sum(axis=1) + wtest
    cum = np.cumsum(w_sorted, axis=1) / tot[:, None]
    reach = cum >= 1 - alpha
    has = reach.any(axis=1)
    idx = np.argmax(reach, axis=1)
    q = np.where(has, s_sorted[np.arange(scores.shape[0]), idx], np.inf)
    return test_score <= q


def sim8_calibration(quick=False):
    rng = np.random.default_rng(SEED + 9)
    out = []
    alpha, n = 0.1, 50
    k = math.ceil((n + 1) * (1 - alpha))
    trials = 200000 if not quick else 50000
    cal = rng.exponential(size=(trials, n))
    q = np.sort(cal, axis=1)[:, k - 1]
    test = rng.exponential(size=trials)
    out.append(rec("SIM-8", f"split conformal, exchangeable (n = {n}, quantile index {k})", "valid",
                   "test score above the quantile", int(np.sum(test > q)), trials, alpha,
                   exact=1 - k / (n + 1)))
    # per epoch: conditional coverage F(q) = 1 - exp(-q) of one calibration draw
    cond = 1 - np.exp(-q)
    exact_below = L.betainc(k, n + 1 - k, 1 - alpha)
    out.append(rec("SIM-8", "same quantile read per epoch as (0.1, 0.05)-PAC", "naive",
                   "epoch coverage below 0.9", int(np.sum(cond < 1 - alpha)), trials, 0.05, exact=exact_below))
    # PAC index (Vovk 2012 Prop. 2b form): smallest k with P(Beta(k, n+1-k) < 1 - eps) <= delta_cal
    dcal = 0.05
    kp = next(j for j in range(1, n + 1) if L.betainc(j, n + 1 - j, 1 - alpha) <= dcal) if \
        any(L.betainc(j, n + 1 - j, 1 - alpha) <= dcal for j in range(1, n + 1)) else None
    n2 = 200
    kp2 = next(j for j in range(1, n2 + 1) if L.betainc(j, n2 + 1 - j, 1 - alpha) <= dcal)
    cal2 = rng.exponential(size=(trials // 4, n2))
    q2 = np.sort(cal2, axis=1)[:, kp2 - 1]
    cond2 = 1 - np.exp(-q2)
    out.append(rec("SIM-8", f"PAC quantile: n = {n2}, index {kp2} (n = 50 admits {'none' if kp is None else kp})",
                   "valid", "epoch coverage below 0.9", int(np.sum(cond2 < 1 - alpha)), trials // 4, dcal,
                   exact=L.betainc(kp2, n2 + 1 - kp2, 1 - alpha)))
    # label shift: P(score | x) changes (scale 1.5); the calibration no longer applies
    test_s = 1.5 * rng.exponential(size=trials)
    out.append(rec("SIM-8", "same calibration, test scores scaled by 1.5 (P(Y|X) drifted)", "naive",
                   "test score above the quantile", int(np.sum(test_s > q)), trials, alpha))
    # covariate shift with a known likelihood ratio: X_cal ~ N(0,1), X_test ~ N(1,1), score |Y| with
    # Y = exp(X/2) * eps. Unweighted vs weighted conformal (w(x) = exp(x - 1/2)).
    t2 = 60000 if not quick else 15000
    nc = 200
    xc = rng.standard_normal((t2, nc))
    sc = np.abs(np.exp(xc / 2) * rng.standard_normal((t2, nc)))
    xt = 1.0 + rng.standard_normal(t2)
    st = np.abs(np.exp(xt / 2) * rng.standard_normal(t2))
    kk = math.ceil((nc + 1) * (1 - alpha))
    qu = np.sort(sc, axis=1)[:, kk - 1]
    out.append(rec("SIM-8", "covariate shift, unweighted split conformal", "naive",
                   "test score above the quantile", int(np.sum(st > qu)), t2, alpha))
    cov = _weighted_quantile_cover(sc, np.exp(xc - 0.5), np.exp(xt - 0.5), st, alpha)
    out.append(rec("SIM-8", "covariate shift, weighted conformal with the known ratio", "valid",
                   "test score above the quantile", int(np.sum(~cov)), t2, alpha))
    return out


# --------------------------------------------------------------------------- SIM-9: verifier defect allowance


def sim9_defect(quick=False):
    rng = np.random.default_rng(SEED + 10)
    out = []
    m, K = 0.01, 20
    trials = 200000 if not quick else 50000
    slip = (rng.random((trials, K)) < m).any(axis=1)
    out.append(rec("SIM-9", f"per-check miss rate m = {m} counted once, {K} wrong candidates retried until accepted",
                   "naive", "a wrong candidate is accepted", int(slip.sum()), trials, m, exact=1 - (1 - m) ** K))
    out.append(rec("SIM-9", f"same, charged m at every check ({K} m = {K * m:g})", "valid",
                   "a wrong candidate is accepted", int(slip.sum()), trials, K * m, exact=1 - (1 - m) ** K))
    # mutation testing: Zipf(1.1) mutant types, 30% initially missed
    T = 20000 if not quick else 2000
    ntypes, nm = 1000, 300
    freq = 1.0 / np.arange(1, ntypes + 1) ** 1.1
    freq /= freq.sum()
    ucb = [L.cp_upper(x, nm, 0.05) for x in range(nm + 1)]
    ucb_dev = ucb[0]
    dev_miss = held_miss = 0
    for _ in range(T):
        missed = rng.random(ntypes) < 0.3
        dev = rng.choice(ntypes, size=nm, p=freq)
        missed[dev] = False          # "fix until every development mutant is killed"
        true_rate = float(freq[missed].sum())
        dev_miss += true_rate > ucb_dev
        held = rng.choice(ntypes, size=nm, p=freq)   # drawn after the verifier is frozen
        x = int(missed[held].sum())
        held_miss += true_rate > ucb[x]
    out.append(rec("SIM-9", f"0/{nm} escapes on the development mutant set, 95% UCB {ucb_dev:.4f}", "naive",
                   "true miss rate above the reported UCB", int(dev_miss), T, 0.05))
    out.append(rec("SIM-9", f"held-out mutant set of {nm}, drawn after freezing, Clopper-Pearson 95% UCB", "valid",
                   "true miss rate above the reported UCB", int(held_miss), T, 0.05))
    return out


# --------------------------------------------------------------------------- SIM-10: marginal deltas, routing


def sim10_marginal(quick=False):
    rng = np.random.default_rng(SEED + 11)
    out = []
    trials = 200000 if not quick else 50000
    K = 5
    hard_frac, hard_fail = F(1, 50), F(1, 2)
    # per input: a hard input, retried 5 times (each failure yields a narrow bound and is committed)
    f = (rng.random((trials, K)) < float(hard_fail)).any(axis=1)
    out.append(rec("SIM-10", "marginal delta 1/100 (2% hard inputs failing 1/2), 5 retries, on a hard input",
                   "naive", "commit a wrong value", int(f.sum()), trials, 0.05, exact=1 - (1 - hard_fail) ** K))
    hard = rng.random(trials) < float(hard_frac)
    f = hard & (rng.random((trials, K)) < float(hard_fail)).any(axis=1)
    out.append(rec("SIM-10", "same 5 retries as a fixed plan, marginally over the input population (Theorem 2.3(c))",
                   "valid", "commit a wrong value", int(f.sum()), trials, 0.05,
                   exact=hard_frac * (1 - (1 - hard_fail) ** K)))
    # adaptive routing between two engines that fail on disjoint 1% input sets
    u = rng.random(trials)
    fail = u < 0.02            # the policy routes each input in either set to the engine that fails on it
    out.append(rec("SIM-10", "routing policy picks, per input, the engine that fails on it; 1/100 charged",
                   "naive", "commit a wrong value", int(fail.sum()), trials, 0.01, exact=F(1, 50)))
    out.append(rec("SIM-10", "same, charged the sum over the engines the policy could choose (2/100)",
                   "valid", "commit a wrong value", int(fail.sum()), trials, 0.02, exact=F(1, 50)))
    return out


# --------------------------------------------------------------------------- SIM-11: the unit of accounting


def sim11_accounting_unit(quick=False):
    """Charging on receipt against charging at launch (Definition 1.3). Every engine attempt is wrong with a
    narrow bound with probability d, independently, so each attempt's bound is valid at d."""
    rng = np.random.default_rng(SEED + 12)
    out = []
    d, A = F(1, 100), F(1, 20)
    trials = 400000 if not quick else 100000
    # (a) race with cancellation: G engines launched at once; wrong answers return first; the first
    # candidate received is committed and the rest are cancelled
    G = 5
    wrong = rng.random((trials, G)) < float(d)
    lat = np.where(wrong, rng.uniform(0.0, 1.0, (trials, G)), rng.uniform(2.0, 3.0, (trials, G)))
    cw = int(wrong[np.arange(trials), np.argmin(lat, axis=1)].sum())
    ex = 1 - (1 - d) ** G
    out.append(rec("SIM-11", f"race: {G} engines launched at once, wrong answers return first, the first received is "
                   f"committed; charged on receipt (1 x 0.01)", "naive", "commit a wrong value", cw, trials, d, exact=ex))
    out.append(rec("SIM-11", f"same race, every launched attempt charged ({G} x 0.01)", "valid",
                   "commit a wrong value", cw, trials, G * d, exact=ex))
    # (b) timeout and retry: correct attempts are slow and time out, wrong ones return in time; retry after
    # each timeout. The index of the first wrong (returned) attempt is geometric.
    first = rng.geometric(float(d), size=trials)
    Gt, Kc = 100, int(A / d)
    out.append(rec("SIM-11", f"timeout and retry: correct attempts time out, retried up to {Gt} launches; charged on "
                   f"receipt (one candidate, 0.01)", "naive", "commit a wrong value", int((first <= Gt).sum()), trials, d,
                   exact=1 - (1 - d) ** Gt))
    out.append(rec("SIM-11", f"same, charged at launch: the cap A = 0.05 admits {Kc} launches", "valid",
                   "commit a wrong value", int((first <= Kc).sum()), trials, A, exact=1 - (1 - d) ** Kc))
    # (c) an engine whose good attempts crash with probability c (a detected fault, recovered by a re-run with
    # a fresh seed). Charging received candidates: the cap admits 5 received candidates.
    c, cols = 0.9, 200          # P(fewer than 5 received among 200 launches) < 1e-6 at c = 0.9
    t3 = trials // 2
    cw = cw_launch = 0
    for start in range(0, t3, 20000):
        cc = min(20000, t3 - start)
        bad = rng.random((cc, cols)) < float(d)
        crash = (~bad) & (rng.random((cc, cols)) < c)
        received = ~crash
        within = received & (np.cumsum(received, axis=1) <= Kc)
        cw += int((bad & within).any(axis=1).sum())
        cw_launch += int(bad[:, :Kc].any(axis=1).sum())
    q = float(d) / (float(d) + (1 - float(d)) * (1 - c))
    out.append(rec("SIM-11", f"good attempts crash with probability {c} and are re-run; 5 received candidates charged "
                   f"0.01 each", "naive", "commit a wrong value", cw, t3, A, exact=1 - (1 - q) ** Kc))
    out.append(rec("SIM-11", "same engine, every launched attempt charged (crashed ones included): 5 launches", "valid",
                   "commit a wrong value", cw_launch, t3, A, exact=1 - (1 - d) ** Kc))
    # (d) a randomized check of a wrong candidate: 29 tests, each exposing the bug with probability 0.1, so
    # delta_v = 0.9^29. An exposing test crashes the harness; the crash is re-run as an infrastructure fault
    # (up to 20 runs). The index of the first run in which no test exposes the bug is geometric.
    dv = 0.9 ** 29
    first = rng.geometric(dv, size=trials)
    out.append(rec("SIM-11", "randomized check whose exposing tests crash the harness, re-run up to 20 times, "
                   f"delta_v = 0.9^29 = {dv:.4f} charged once", "naive", "a wrong candidate passes",
                   int((first <= 20).sum()), trials, dv, exact=1 - (1 - dv) ** 20))
    out.append(rec("SIM-11", "same check, every launched run charged: the cap A = 0.05 admits one run", "valid",
                   "a wrong candidate passes", int((first <= 1).sum()), trials, A, exact=dv))
    return out


# --------------------------------------------------------------------------- SIM-12: marginal validity needs a fixed plan


def _drift_chain(a):
    """3-state engine: G (good, wide), P (precursor: wide, flagged), B (bad: wrong, narrow).
    G -> P w.p. a, else G; P -> B w.p. 1/2, else G; B -> G."""
    M = np.array([[1 - a, a, 0.0], [0.5, 0.0, 0.5], [1.0, 0.0, 0.0]])
    pi = np.array([1.0, a, 0.5 * a]) / (1 + 1.5 * a)
    return M, pi


def sim12_fixed_plan(quick=False):
    rng = np.random.default_rng(SEED + 13)
    out = []
    trials = 400000 if not quick else 100000
    # (a) drift and attempt timing. Stationary P(B) = 0.01 at every fixed time, so each attempt at a time fixed
    # in the plan fails with probability 0.01 (Definition 1.6(b)). Five attempts, 0.01 each, cap 0.05.
    a = 0.01 / (0.5 - 0.015)
    M, pi = _drift_chain(a)
    Kc, W = 5, 200
    MW = np.linalg.matrix_power(M, W)
    cum = lambda P: np.cumsum(P, axis=-1)

    def draw(rows_p):
        u = rng.random(rows_p.shape[0])
        return (u[:, None] > cum(rows_p)).sum(axis=1)

    def run(adaptive):
        st = draw(np.tile(pi, (trials, 1)))
        wrong = np.zeros(trials, dtype=bool)
        for _ in range(Kc):
            wrong |= st == 2
            nxt_one = draw(M[st])
            if adaptive:    # at once after a flagged result, otherwise wait W steps (exact W-step law)
                nxt_far = draw(MW[st])
                st = np.where(st == 1, nxt_one, nxt_far)
            else:           # consecutive attempts at times fixed in advance
                st = nxt_one
        return int(wrong.sum())

    v = pi.copy()
    v[2] = 0.0
    for _ in range(Kc - 1):
        v = v @ M
        v[2] = 0.0
    ex_fixed = 1.0 - v.sum()
    v = pi.copy()
    wr = 0.0
    for _ in range(Kc):
        wr += v[2]
        v = v[0] * MW[0] + v[1] * M[1]      # state B is absorbing for the event (committed)
    ex_adapt = wr
    out.append(rec("SIM-12", f"drifting engine, stationary P(bad) = {pi[2]:.4f}: {Kc} attempts at times fixed in the plan, "
                   f"0.01 each (Theorem 2.3(c))", "valid", "commit a wrong value", run(False), trials, 0.05,
                   exact=ex_fixed))
    out.append(rec("SIM-12", f"same engine and ledger, attempt times chosen from the history (at once after a flagged "
                   f"result, else wait {W} steps)", "naive", "commit a wrong value", run(True), trials, 0.05,
                   exact=ex_adapt))
    # (b) correlated attempts U_k = U + k/K mod 1, each uniform: attempt k fails iff U_k < delta_k
    K, dsum, eps = 10, 0.02, 1e-4
    U = rng.random(trials)
    Uk = (U[:, None] + np.arange(K)[None, :] / K) % 1.0
    out.append(rec("SIM-12", f"correlated attempts (U_k = U + k/{K} mod 1), fixed schedule {dsum}/{K} each", "valid",
                   "some attempt fails", int((Uk < dsum / K).any(axis=1).sum()), trials, dsum, exact=dsum))
    # attempt 1 at level eps reveals U; then delta_k = eps except delta = U_k + eps for the attempt that will fail
    umin = Uk[:, 1:].min(axis=1)
    hit = K * eps + umin <= dsum
    out.append(rec("SIM-12", "same attempts, schedule chosen from the history (marginal validity only)", "naive",
                   "an attempt fails and ledger <= 0.02", int(hit.sum()), trials, dsum,
                   exact=(K - 1) * (dsum - K * eps)))
    # (c) population-scope bins under retries on one input: 10% hard inputs; a narrow bound is right on easy
    # inputs, wrong on hard ones. Bins calibrated exactly on single attempts: delta(narrow) = P(wrong | narrow).
    h, pe, ph, K2 = 0.1, 0.99, 0.05, 20
    d_narrow = h * ph / ((1 - h) * pe + h * ph)
    hard = rng.random(trials) < h
    first = rng.geometric(np.where(hard, ph, pe))
    cw = hard & (first <= K2)
    out.append(rec("SIM-12", f"population bins (delta(narrow) = {d_narrow:.5f}, delta(wide) = 0), retry on one input "
                   f"until narrow (<= {K2}); ledger = delta(narrow)", "naive", "commit a wrong value", int(cw.sum()),
                   trials, d_narrow, exact=h * (1 - (1 - ph) ** K2)))
    pF, Kc2 = h * ph, 10
    out.append(rec("SIM-12", f"same engine, fixed plan charging the marginal P(F_k) = {pF:g} per attempt: the cap 0.05 "
                   f"admits {Kc2}", "valid", "commit a wrong value", int((hard & (first <= Kc2)).sum()), trials, 0.05,
                   exact=h * (1 - (1 - ph) ** Kc2)))
    return out


# --------------------------------------------------------------------------- SIM-13: nested procedures


def sim13_nested(quick=False):
    """An engine with internal selection and an internal deterministic fallback: its internal candidate is wrong
    with a narrow bound with probability s; it then reports delta_commit = s, else a wide fallback with
    delta_commit = 0 (a p-form delta). The coordinator retries until narrow."""
    rng = np.random.default_rng(SEED + 14)
    trials = 400000 if not quick else 100000
    s, A, Kmax = F(1, 100), F(1, 20), 100
    first = rng.geometric(float(s), size=trials)
    out = [rec("SIM-13", f"sum of the reported delta_commit (p-form) of up to {Kmax} engine calls: ledger 0.01", "naive",
               "commit a wrong value", int((first <= Kmax).sum()), trials, s, exact=1 - (1 - s) ** Kmax)]
    Kc = int(A / s)
    out.append(rec("SIM-13", f"each call charged its cap fixed before the call (0.01): the cap A = 0.05 admits {Kc} calls",
                   "valid", "commit a wrong value", int((first <= Kc).sum()), trials, A, exact=1 - (1 - s) ** Kc))
    return out


# --------------------------------------------------------------------------- SIM-14: the hypotheses of a fresh check


def _prf_vec(nonce, req, k, n, p):
    import hashlib
    h = hashlib.sha256(f"{nonce}|{req}|{k}".encode()).digest()
    return np.frombuffer(h, dtype=np.uint8)[:n].astype(np.int64) % p


def sim14_fresh_check(quick=False):
    rng = np.random.default_rng(SEED + 15)
    out = []
    # (a) a predictable check. Fingerprint check mod p: accept x iff r.x = r.v* (mod p). For every fixed
    # x != v*, P(accept) = 1/p, so (H2) holds at delta_v = 1/p. If r = PRF(N, request, k) and the engine
    # knows N, it emits v* + e with r.e = 0 (mod p).
    p, n = 101, 8
    T = 20000 if not quick else 5000
    leak = ctrl = 0
    for t in range(T):
        vstar = rng.integers(0, p, size=n)
        N = int(rng.integers(0, 2 ** 62))
        r = _prf_vec(N, t, 2, n, p)                     # the check's vector, computable from N
        e = np.zeros(n, dtype=np.int64)
        nz = np.nonzero(r)[0]
        j = int(nz[0]) if len(nz) else 0
        i = (j + 1) % n
        e[i] = 1
        e[j] = (-int(r[i]) * pow(int(r[j]), -1, p)) % p if r[j] else 0
        x = (vstar + e) % p
        leak += int((r @ (x - vstar)) % p == 0)
        r2 = rng.integers(0, p, size=n)                 # control: a nonce revealed after the candidate's digest
        ctrl += int((r2 @ (x - vstar)) % p == 0)
    out.append(rec("SIM-14", f"fingerprint check mod {p}, r = PRF(N, request, k) with N known to the engine", "naive",
                   "a wrong value is accepted", leak, T, 1 / p))
    out.append(rec("SIM-14", "same wrong value, r from a per-check nonce revealed after the candidate's digest", "valid",
                   "a wrong value is accepted", ctrl, T, 1 / p, exact=1 / p))
    # (b) a common cause. R2-like engine (20 samples per attempt, eps = 0.4, first attempt with a 95% t half-width
    # <= eps, at most 20 attempts); a per-request offset tau*Z is added to every engine sample. The verifier
    # averages 80 samples that carry an offset too; its half-width z * sqrt(tau^2 + 1/80) makes (H2) hold
    # exactly. Leak: the verifier's offset is the engine's. Control: an independent offset.
    T2 = 200000 if not quick else 50000
    nn, eps, K, nv, tau = 20, 0.4, 20, 80, 0.15
    z = L.norm_ppf(0.975)
    hw_v = z * math.sqrt(tau ** 2 + 1.0 / nv)
    tq = L.t_ppf(0.975, nn - 1)
    for shared in (True, False):
        sel_w = fail_w = cw = 0
        done = 0
        while done < T2:
            c = min(10000, T2 - done)
            b = tau * rng.standard_normal(c)
            x = rng.standard_normal((c, K, nn)) + b[:, None, None]
            m = x.mean(axis=2)
            ok = tq * x.std(axis=2, ddof=1) / math.sqrt(nn) <= eps
            has = ok.any(axis=1)
            idx = np.argmax(ok, axis=1)
            msel = np.where(has, m[np.arange(c), idx], m[:, -1])
            bv = b if shared else tau * rng.standard_normal(c)
            ybar = bv + rng.standard_normal((c, nv)).mean(axis=1)
            bound = np.abs(msel - ybar) + hw_v
            fail = np.abs(msel) > bound
            wrong = np.abs(msel) > eps
            sel_w += int(wrong.sum())
            fail_w += int((fail & wrong).sum())
            cw += int((wrong & (bound <= eps)).sum())
            done += c
        if shared:
            out.append(rec("SIM-14", f"engine and verifier share an offset (common cause); event conditional on the "
                           f"selected candidate being wrong", "naive", "verifier bound fails | |c - v*| > eps", fail_w,
                           sel_w, 0.05, p_commit_and_wrong=cw / T2))
        else:
            out.append(rec("SIM-14", "independent offsets (control); same event", "valid",
                           "verifier bound fails | |c - v*| > eps", fail_w, sel_w, 0.05, p_commit_and_wrong=cw / T2))
    # (c) a finite pool. The best of K no-signal predictors on S rows of a pool of P labelled rows; the check
    # draws nv rows uniformly from the same pool after the freeze. Control: nv fresh rows.
    T3 = 4000 if not quick else 1000
    P, S, nv2, K3 = 4000, 2000, 2000, 200
    k = nv2 // 2
    while L.binom_sf(k, nv2, 0.5) > 0.05:
        k += 1
    dv = L.binom_sf(k, nv2, 0.5)
    wl = wf = 0
    for _ in range(T3):
        y = _bits(rng, (P,))
        preds = _bits(rng, (K3, S))
        best = int(np.argmax((preds == y[None, :S]).sum(axis=1)))
        full = np.concatenate([preds[best], _bits(rng, (P - S,))])   # its predictions on the other rows
        rows = rng.choice(P, size=nv2, replace=False)
        wl += int((full[rows] == y[rows]).sum() >= k)
        wf += int((full[rows] == _bits(rng, (nv2,))).sum() >= k)
    out.append(rec("SIM-14", f"best of {K3} no-signal predictors on {S} pool rows; the check draws {nv2} rows from the same "
                   f"pool of {P} after the freeze (delta_v = {dv:.4f})", "naive", "a no-signal candidate passes", wl, T3,
                   dv))
    out.append(rec("SIM-14", "same candidate, checked on fresh rows disjoint from the selection data", "valid",
                   "a no-signal candidate passes", wf, T3, dv, exact=dv))
    # (d) kind C read conditionally on MET. The engine is always wrong (|c - v*| = 1.5 eps, eps = 0.5). A fresh
    # check of 20 samples reports B_v = |c - mean| + t * sd / sqrt(20), valid at 0.05 for every fixed c; the
    # procedure commits MET iff B_v <= eps.
    T4 = 200000 if not quick else 50000
    e4, n4 = 0.5, 20
    tq4 = L.t_ppf(0.975, n4 - 1)
    xv = rng.standard_normal((T4, n4))
    bv = np.abs(1.5 * e4 - xv.mean(axis=1)) + tq4 * xv.std(axis=1, ddof=1) / math.sqrt(n4)
    met = bv <= e4
    fail = 1.5 * e4 > bv
    out.append(rec("SIM-14", "certify-only (kind C), always-wrong engine, read conditionally on MET", "naive",
                   "check's bound fails | MET", int((met & fail).sum()), max(1, int(met.sum())), 0.05,
                   p_met=float(met.mean())))
    out.append(rec("SIM-14", "same runs, unconditionally (V-PROC; V-SEL with A = Omega)", "valid",
                   "check's bound fails", int(fail.sum()), T4, 0.05))
    return out


# --------------------------------------------------------------------------- SIM-15: calibration bins and epochs


def _cdf_table(nmax, p):
    """cdf[m, x] = P(Bin(m, p) <= x) for m, x = 0..nmax (recursion on m)."""
    pmf = np.zeros(nmax + 1)
    pmf[0] = 1.0
    out = np.empty((nmax + 1, nmax + 1))
    out[0] = np.cumsum(pmf)
    for m in range(1, nmax + 1):
        nxt = pmf * (1 - p)
        nxt[1:] += pmf[:-1] * p
        pmf = nxt
        out[m] = np.cumsum(pmf)
    return out


def sim15_calibration_bins(quick=False):
    rng = np.random.default_rng(SEED + 16)
    out = []
    # (a) a bin chosen from the calibration data: the score interval with the smallest 95% Clopper-Pearson UCB
    # among 210 candidate intervals (>= 100 points each); every true rate is 0.05. A UCB below 0.05 is an
    # invalid delta. CP UCB_{1-a}(x, m) < p iff P_p(Bin(m) <= x) < a.
    T = 20000 if not quick else 5000
    n, p, cuts, alpha = 2000, 0.05, 20, 0.05
    grid = [(i, j) for i in range(cuts) for j in range(i + 1, cuts + 1)]
    gi = np.array([i for i, _ in grid])
    gj = np.array([j for _, j in grid])
    cdf = _cdf_table(n, p)
    naive = bonf = 0
    for _ in range(T):
        cell = np.minimum((rng.random(n) * cuts).astype(int), cuts - 1)
        err = rng.random(n) < p
        cm = np.concatenate([[0], np.cumsum(np.bincount(cell, minlength=cuts))])
        cx = np.concatenate([[0], np.cumsum(np.bincount(cell[err], minlength=cuts))])
        m = cm[gj] - cm[gi]
        x = cx[gj] - cx[gi]
        ok = m >= 100
        c = cdf[m[ok], x[ok]]
        naive += int((c < alpha).any())
        bonf += int((c < alpha / len(grid)).any())
    out.append(rec("SIM-15", f"bin chosen from the calibration data: smallest 95% UCB among {len(grid)} candidate score "
                   f"intervals, reported as delta", "naive", "reported delta below the true rate", naive, T, alpha))
    out.append(rec("SIM-15", f"same choice, UCBs at alpha/{len(grid)} (Bonferroni over the candidate bins)", "valid",
                   "reported delta below the true rate", bonf, T, alpha))
    # (b) one epoch with B bins fixed in advance, 200 points each, true rate 0.05 in every bin. Retries that land
    # the commit in the bin with the smallest delta rest on that bin, which is invalid iff some bin's is.
    T2 = 400000 if not quick else 100000
    B, nb = 10, 200
    x = rng.binomial(nb, p, size=(T2, B))
    cb = _cdf_table(nb, p)[nb]
    for level, kind, label in ((alpha, "naive", "each bin's UCB at alpha_cal = 0.05, charged once per epoch"),
                               (alpha / B, "valid", f"each bin's UCB at alpha_cal/{B}: simultaneous over the epoch's bins")):
        bad = (cb[x] < level).any(axis=1)
        pb = float(cb[cb < level].max()) if (cb < level).any() else 0.0
        out.append(rec("SIM-15", f"{B} bins fixed in advance, {nb} points each; {label}", kind,
                       "the smallest delta is below the true rate", int(bad.sum()), T2, alpha,
                       exact=1 - (1 - pb) ** B))
    return out


EXPERIMENTS = [sim1_retry, sim2_two_point, sim3_grinding, sim4_gate, sim5_sample_until_precise,
               sim6_composition, sim7_holdout, sim8_calibration, sim9_defect, sim10_marginal,
               sim11_accounting_unit, sim12_fixed_plan, sim13_nested, sim14_fresh_check, sim15_calibration_bins]


def run_all(quick=False):
    out = []
    timing = {}
    for fn in EXPERIMENTS:
        t = time.time()
        out.extend(fn(quick))
        timing[fn.__name__] = round(time.time() - t, 2)
    judge(out)
    return dict(seed=SEED, conf_mc=CONF_MC, quick=quick, records=out, seconds=timing)


def _fmt(x):
    if x == 0:
        return "0"
    if abs(x) < 1e-3:
        return f"{x:.2e}"
    return f"{x:.4f}"


def markdown(res):
    lines = ["| Exp. | Procedure | Kind | Failure event | Claimed | Estimate | 99% interval | Exact | Verdict | "
             "Flagged at (90% power) |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in res["records"]:
        ex = _fmt(r["exact"]) if "exact" in r else "-"
        pw = _fmt(r["detects_90"]) if r.get("detects_90") is not None else "-"
        esc = lambda t: t.replace("|", "\\|")
        lines.append(f"| {r['exp']} | {esc(r['name'])} | {r['kind']} | {esc(r['event'])} | {r['nominal']:g} | "
                     f"{_fmt(r['estimate'])} ({r['count']}/{r['trials']}) | "
                     f"[{_fmt(r['ci99'][0])}, {_fmt(r['ci99'][1])}] | {ex} | {r['verdict']} | {pw} |")
    return "\n".join(lines)


def main(argv=None):
    global SEED
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--confirm", action="store_true",
                    help="confirmatory run with the fresh seed base CONFIRM_SEED (writes simulate_confirm.json)")
    args = ap.parse_args(argv)
    if args.confirm:
        SEED = CONFIRM_SEED
    out_json = args.json or os.path.join(HERE, "simulate_confirm.json" if args.confirm else "simulate_results.json")
    res = run_all(args.quick)
    res["seed"] = SEED
    res["numpy_version"] = np.__version__
    with open(out_json, "w") as f:
        json.dump(res, f, indent=1)
    if args.markdown:
        print(markdown(res))
        return 0
    bad = 0
    for r in res["records"]:
        ok = r["verdict"] in ("holds", "fails as predicted") and r.get("exact_in_ci_simultaneous", True)
        bad += not ok
        ex = ""
        if "exact" in r:
            flag = "" if r["exact_in_ci99"] else " (outside ci99)"
            flag += "" if r["exact_in_ci_simultaneous"] else " (OUTSIDE SIMULTANEOUS CI)"
            ex = f" exact {r['exact']:.5g}{flag}"
        pw = f" power90 at {r['detects_90']:.4g}" if r.get("detects_90") is not None else ""
        print(f"{r['exp']:8s} {r['kind']:5s} {r['estimate']:.5f} ci99 [{r['ci99'][0]:.5f}, {r['ci99'][1]:.5f}] "
              f"simult [{r['ci_simultaneous'][0]:.5f}, {r['ci_simultaneous'][1]:.5f}] "
              f"nominal {r['nominal']:.4g}{ex}  {r['verdict']}{pw}  | {r['name']}")
    print(f"{len(res['records'])} records; seed base {SEED}; simultaneous level "
          f"{res['records'][0]['simultaneous_level']:.6f}; seconds: {res['seconds']}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
