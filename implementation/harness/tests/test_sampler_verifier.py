"""Sampler verifier: level, power, sample-size planning, adaptive guards, descriptor.

Only the public dev set `sampler-dev-v1` and synthetic draws are used; no
held-out data. Seeds are fixed, so every assertion is deterministic. The
statistical assertions compare a stated rate with a 99% Clopper-Pearson
interval over a sample size fixed here (2000 runs, 1000 runs, or 400
subjects). Over the choice of seeds, a correct implementation fails one such
assertion with probability at most 1%; slightly more (about 1.4%) for the
power comparisons, whose stated value carries its own simulation error from
20000 replicates [reasoned: the difference of the two estimates has 1.05
times the observed one's standard deviation]. The 23 such assertions together
fail with probability at most about 0.26 (15 x 1% + 8 x 1.4%) by the union
bound, a loose bound; with the fixed seeds here they either pass or not,
every run. The draws come from `sq0h.workloads.sampler` (numpy generators);
the stated power comes from the verifier's own simulation (scipy `ppf`), so
agreement is evidence that both are right, not an echo of one code path.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from fractions import Fraction

import numpy as np
import pytest

from sq0h.stats import proportion_ci
from sq0h.verifiers import sampler as S
from sq0h.workloads import sampler as W
from sq0h.workloads import sets

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = 2000
LEVEL = 0.99


def _target(name):
    return S.target_from_spec(W.TARGETS[name])


def _rejections(p, inst, runs=RUNS, tag=""):
    k = 0
    for r in range(runs):
        res = S.check(p, W.draw(inst, r), subject=f"{tag}{inst.id}/{p.digest[:12]}/{r}")
        assert res.bound["kind"] == "unknown"
        k += res.decision == "reject"
    return k


# ----------------------------------------------------------------------------
# Descriptor and names
# ----------------------------------------------------------------------------

def test_descriptor_valid_against_formal_schema():
    from jsonschema import Draft202012Validator
    with open(os.path.join(HERE, "vectors", "verifier-interface-schema.json")) as f:
        schema = json.load(f)
    d = S.descriptor()
    errs = list(Draft202012Validator(schema).iter_errors(d))
    assert not errs, [e.message for e in errs]
    assert {c["method"] for c in d["checks"]} == {S.M_CHI2, S.M_EXACT, S.M_KS, S.M_AD}
    for c in d["checks"]:
        assert re.fullmatch(r"x-sq0h\.[a-z0-9.-]+", c["method"])
        assert c["op"].startswith("x-sq0h.sample.") and c["op"] not in S.REGISTRY_V1_OPS
        assert c["certifies"]["kind"] == "unknown" and c["derivation"] == "claimed"
        assert "seed" in c["needs"]
    assert d["id"] == hashlib.sha256(b"sq0-harness-verifiers/sq0h-sampler-gof").hexdigest()[:32]


def test_registry_has_no_sampler_op():
    """eca.engine section 4 (ws/formal @ 09f4922) lists no sampler op, so the
    ops are x-sq0h.*. Read from the formal worktree when it is present."""
    spec = "/home/user/wt/formal/architecture/contracts/engine-descriptor/SPEC.md"
    if not os.path.exists(spec):
        pytest.skip("formal worktree not present")
    text = open(spec).read()
    sec = text.split("## 4. Operation registry (v1)", 1)[1].split("## 5.", 1)[0]
    ops = [o for o in re.findall(r"^\| `([a-z0-9.]+)` \|", sec, flags=re.M) if o != "op"]   # minus the header
    assert tuple(ops) == S.REGISTRY_V1_OPS
    assert not any("sampl" in o for o in ops)


# ----------------------------------------------------------------------------
# Type-I error under the null: 2000 runs per case
# ----------------------------------------------------------------------------

NULL_CASES = [
    ("normal-std", S.M_KS, 100),
    ("normal-std", S.M_KS, 1000),               # Pelz-Good branch of scipy's kstwo
    ("normal-shifted", S.M_AD, 100),
    ("uniform-wide", S.M_KS, 30),
    ("exponential-2.5", S.M_AD, 30),
    ("cat-skewed-5", S.M_CHI2, 100),
    ("ternary-balanced", S.M_CHI2, 100),
    ("cat-uniform-6", S.M_EXACT, 30),
    ("ternary-sparse", S.M_EXACT, 30),
]


@pytest.mark.parametrize("name,method,n", NULL_CASES, ids=lambda v: str(v).split(".")[-1])
def test_type_one_error_within_clopper_pearson(name, method, n):
    p = S.plan(_target(name), method, n, 0.05, [])
    k = _rejections(p, W.instance(name, n, "none"), tag="null/")
    ci = proportion_ci(k, RUNS, LEVEL)
    sz = p.size
    if method == S.M_KS:
        assert sz["null_algorithm"] == ("exact (Pomeranz)" if n <= 140 else "asymptotic (Pelz-Good series)")
    if sz["kind"] == "exact":                       # KS
        assert ci.lo <= sz["alpha"] <= ci.hi, (k, ci)
    elif sz["kind"] == "exact-conservative":         # exact multinomial: stated exact size <= alpha
        assert sz["size"] <= sz["alpha"]
        assert ci.lo <= sz["size"] <= ci.hi, (k, ci, sz)
    elif sz["kind"] == "monte-carlo-calibrated":     # AD: stated interval over the table's draw
        a, b = sz["ci99_over_table"]
        assert b >= ci.lo and a <= ci.hi, (k, ci, sz)
    else:                                            # chi-square: finite-n size, exact or simulated
        if "ci95" in sz:
            assert sz["ci95"][1] >= ci.lo and sz["ci95"][0] <= ci.hi, (k, ci, sz)
        else:
            assert ci.lo <= sz["finite_n_size"] <= ci.hi, (k, ci, sz)


# ----------------------------------------------------------------------------
# Power against planted defects: stated vs observed on workload draws
# ----------------------------------------------------------------------------

POWER_CASES = [
    ("normal-std", S.M_KS, 100, "location-shift"),
    ("normal-shifted", S.M_AD, 100, "scale-change"),
    ("uniform-unit", S.M_AD, 100, "contamination"),
    ("exponential-1", S.M_KS, 100, "contamination"),
    ("cat-skewed-5", S.M_CHI2, 200, "category-bias"),
    ("cat-skewed-5", S.M_CHI2, 200, "uniform-contamination"),
    ("ternary-sparse", S.M_EXACT, 30, "category-bias"),
    ("ternary-balanced", S.M_EXACT, 60, "uniform-contamination"),
]


@pytest.mark.parametrize("name,method,n,defect", POWER_CASES, ids=lambda v: str(v).split(".")[-1])
def test_power_matches_planted_defect(name, method, n, defect):
    inst = W.instance(name, n, defect)
    a = S.alt(defect, **inst.params)
    p = S.plan(_target(name), method, n, 0.05, [a], replicates=20000)
    row = p.power_table[0]
    k = _rejections(p, inst, tag="power/")
    ci = proportion_ci(k, RUNS, LEVEL)
    assert ci.lo <= row["power"] <= ci.hi, (k / RUNS, ci, row)
    assert row["ci95"][1] >= ci.lo and row["ci95"][0] <= ci.hi
    assert row["power"] > p.alpha                 # the planted defect is visible at all


def test_noncentral_chi2_approximation_is_close():
    t = _target("ternary-balanced")
    p = S.plan(t, S.M_CHI2, 400, 0.05, [S.alt("category-bias", category=2, delta=0.05)], replicates=20000)
    row = p.power_table[0]
    assert abs(row["power"] - row["noncentral_chi2_approx"]) < 0.03, row


# ----------------------------------------------------------------------------
# Exactness checks of the machinery
# ----------------------------------------------------------------------------

def test_exact_multinomial_pvalues_match_rational_enumeration():
    probs = [Fraction(1, 2), Fraction(1, 3), Fraction(1, 6)]
    n = 7
    t = S.categorical([float(v) for v in probs])
    p = S.plan(t, S.M_EXACT, n, 0.05, [])
    en = p._cache["enum"]

    def prob(x):
        c = Fraction(math.factorial(n))
        for xi, pi in zip(x, probs):
            c = c / math.factorial(xi) * pi ** xi
        return c
    outs = [tuple(int(v) for v in row) for row in en.X]
    P = {x: prob(x) for x in outs}
    assert sum(P.values()) == 1
    rej_rational = set()
    for x in outs:
        pv = sum(v for v in P.values() if v <= P[x])
        got = float(en.pvalue_of_logprob(en.logprob(np.array([x]), en.logp))[0])
        assert abs(got - float(pv)) <= 1e-12, (x, got, pv)
        if pv <= Fraction(1, 20):
            rej_rational.add(x)
    rej = {x for x, r in zip(outs, en.rejection_region(0.05)) if r}
    assert rej == rej_rational
    assert abs(p.size["size"] - float(sum(P[x] for x in rej))) <= 1e-15


def test_ad_null_table_matches_asymptotic_series():
    """Cross-check of the Monte Carlo table against A^2 = sum_j Z_j^2/(j(j+1))
    (Anderson-Darling's limit, recalled [unverified]) and the tabulated 5%
    point 2.492 (recalled [unverified]). Two independent derivations agree."""
    rng = np.random.default_rng(20261202)
    J, R = 400, 100000
    w = 1.0 / (np.arange(1, J + 1) * np.arange(2, J + 2))
    a = np.concatenate([(z * z) @ w for z in (rng.standard_normal((10000, J)) for _ in range(R // 10000))])
    a += 1.0 / (J + 1)                      # mean of the truncated tail
    series95 = float(np.quantile(a, 0.95))
    table, _ = S.ad_null_table(200)
    mc95 = float(np.quantile(table, 0.95))
    assert abs(mc95 / series95 - 1) < 0.02
    assert abs(series95 / 2.492 - 1) < 0.02 and abs(mc95 / 2.492 - 1) < 0.02


def test_cdfs_match_mpmath():
    """The statistics use scipy's cdf/logcdf/logsf; mpmath is an independent
    implementation (reduces the scipy common-cause mode)."""
    import mpmath as mp
    mp.mp.dps = 50
    m = mp.mpf

    def nrm(mu, sd):
        return (lambda x: mp.ncdf((m(x) - mu) / m(sd)), lambda x: mp.ncdf((m(mu) - m(x)) / m(sd)))
    cases = [(S.normal(0.0, 1.0), *nrm(0, 1)),
             (S.normal(2.0, 0.5), *nrm(2, 0.5)),
             (S.exponential(0.4), lambda x: -mp.expm1(-m(x) * m(0.4)) if x > 0 else m(0),
              lambda x: mp.exp(-m(x) * m(0.4)) if x > 0 else m(1)),
             (S.uniform(-3.0, 5.0), lambda x: min(max((m(x) + 3) / 8, 0), 1),
              lambda x: min(max((5 - m(x)) / 8, 0), 1))]
    worst = 0.0
    for t, cdf, sf in cases:
        F = t.dist()
        for x in (-35.0, -8.0, -1.5, -0.25, 0.0, 0.3, 1.0, 2.0, 4.5, 8.0, 35.0):
            c, s_ = cdf(x), sf(x)
            assert abs(F.cdf(x) - float(c)) <= 1e-15 + 1e-13 * float(c)
            for got, ref in ((F.logcdf(x), c), (F.logsf(x), s_)):
                if ref > 0:
                    r = float(mp.log(ref))
                    err = abs(got - r) / max(1.0, abs(r))
                    worst = max(worst, err)
                    assert err <= 1e-13, (t, x, got, r)
                else:
                    assert got == -np.inf
    assert worst < 1e-13


# ----------------------------------------------------------------------------
# Sample-size planning
# ----------------------------------------------------------------------------

def test_required_n_meets_target_on_fresh_workload_draws():
    t = _target("normal-std")
    a = S.alt("location-shift", delta=0.25)
    r = S.required_n(t, S.M_KS, a, power=0.8)
    n = r["n"]
    assert r["at_n"]["lower"] >= 0.8 and (r["below"] is None or r["below"]["lower"] < 0.8)
    for nn, expect_reach in ((n, True), (n // 2, False)):
        inst = W.instance("normal-std", nn, "location-shift")
        p = S.plan(t, S.M_KS, nn, 0.05, [])
        ci = proportion_ci(_rejections(p, inst, tag="plan/"), RUNS, LEVEL)
        assert (ci.hi >= 0.8) == expect_reach, (nn, ci)


def test_required_n_chi_square_and_exact():
    t = _target("ternary-sparse")
    a = S.alt("category-bias", category=2, delta=0.15)
    rc = S.required_n(t, S.M_CHI2, a, power=0.8)
    assert rc["n"] is not None and abs(rc["n"] / rc["noncentral_chi2_n"] - 1) < 0.25, rc
    re_ = S.required_n(t, S.M_EXACT, a, power=0.8, n_max=200)
    assert re_["n"] is not None and re_["at_n"]["power"] >= 0.8
    for m in range(max(1, re_["n"] - 5), re_["n"]):          # the scan returned the first n reaching it
        assert S.plan(t, S.M_EXACT, m, 0.05, [a]).power_table[0]["power"] < 0.8


# ----------------------------------------------------------------------------
# Adaptive validity: fixed n, one attempt per subject
# ----------------------------------------------------------------------------

def test_fixed_n_only():
    p = S.plan(S.normal(), S.M_KS, 50, 0.05, [])
    res = S.check(p, np.zeros(49), subject="fixed-n/1")
    assert res.decision == "not-run" and res.verdict == "fail" and "Rule A-4" in res.reason


def test_second_check_of_a_subject_is_refused():
    p = S.plan(S.normal(), S.M_KS, 50, 0.05, [])
    x = W.draw(W.instance("normal-std", 50, "none"), 0)
    S.check(p, x, subject="retry/1")
    with pytest.raises(S.RetryNotAllowed):
        S.check(p, x, subject="retry/1")
    S.check(p, x, subject="retry/2")


def test_retry_until_pass_collapses_detection():
    """The forbidden procedure, run by renaming subjects (the in-process ledger
    is a guard, not the accounting): retry a defective sampler up to K = 5 times
    until it passes. P(pass) = 1 - power^K, not 1 - power."""
    inst = W.instance("normal-std", 100, "location-shift")
    p = S.plan(_target("normal-std"), S.M_KS, 100, 0.05, [S.alt("location-shift", **inst.params)],
               replicates=20000)
    pw = p.power_table[0]["power"]
    subjects, K, passed, r = 400, 5, 0, 0
    for s in range(subjects):
        for j in range(K):
            res = S.check(p, W.draw(inst, 10_000 + r), subject=f"grind/{s}/{j}")
            r += 1
            if res.verdict == "pass":
                passed += 1
                break
    ci = proportion_ci(passed, subjects, LEVEL)
    expect = S.retry_until_pass_miss(pw, K)
    assert ci.lo <= expect <= ci.hi, (passed, ci, expect)
    assert ci.lo > 1 - pw                   # far above the single-attempt miss rate


# ----------------------------------------------------------------------------
# Randomness records
# ----------------------------------------------------------------------------

def test_randomness_statuses():
    p = S.plan(S.normal(), S.M_KS, 40, 0.05, [])
    x = W.draw(W.instance("normal-std", 40, "none"), 7)

    def rec(seed, **kw):
        d = {"seed": seed, "commitment": hashlib.sha256(bytes.fromhex(seed)).hexdigest(),
             "drawn_by": "coordinator", "committed_before_run": True}
        d.update(kw)
        return d
    r0 = S.check(p, x, subject="rnd/0")
    assert r0.randomness["status"] == "unrecorded" and r0.randomness["fresh"] is None
    r1 = S.check(p, x, subject="rnd/1", randomness=rec("00aa"))
    assert r1.randomness["status"] == "committed" and r1.randomness["fresh"] is True
    assert "not tampering" in r1.randomness["commitment_check"]
    r2 = S.check(p, x, subject="rnd/2", randomness=rec("00bb", drawn_by="producer"))
    assert r2.randomness["status"] == "producer-drawn" and r2.randomness["fresh"] is False
    r3 = S.check(p, x, subject="rnd/3", randomness=rec("00cc", commitment="00" * 32))
    assert r3.randomness["status"] == "commitment-mismatch" and r3.verdict == "fail"
    assert r3.decision == r1.decision                  # same data: only admissibility differs
    r4 = S.check(p, x, subject="rnd/4", randomness=rec("00aa"))
    assert r4.randomness["status"] == "replay" and r4.verdict == "fail"
    r5 = S.check(p, x, subject="rnd/5", randomness={"seed": "00dd"})
    assert r5.randomness["status"] == "uncommitted" and r5.randomness["fresh"] is False
    r6 = S.check(p, x, subject="rnd/6", randomness=rec("00ee", committed_before_run=False))
    assert r6.randomness["status"] == "uncommitted"
    assert set(S.RANDOMNESS_STATUSES) >= {r.randomness["status"] for r in (r0, r1, r2, r3, r4, r5, r6)}


# ----------------------------------------------------------------------------
# Support, inputs, claims, plans
# ----------------------------------------------------------------------------

def test_support_violations_reject_outright():
    def one(t, m, x, subj):
        p = S.plan(t, m, len(x), 0.05, [])
        return S.check(p, np.asarray(x), subject=subj)
    assert one(S.normal(), S.M_KS, [0.0, float("nan"), 1.0, 2.0, -1.0], "sup/1").decision == "reject"
    assert one(S.uniform(), S.M_AD, [0.1, 0.2, 1.5, 0.4, 0.5], "sup/2").decision == "reject"
    assert one(S.exponential(), S.M_KS, [0.1, 0.2, -0.1, 0.4, 0.5], "sup/3").decision == "reject"
    assert one(S.ternary(0.25, 0.5, 0.25), S.M_EXACT, [0, 1, -1, 2, 0], "sup/4").decision == "reject"
    zero = S.categorical([0.5, 0.5, 0.0])
    assert one(zero, S.M_EXACT, [0, 1, 0, 1, 2], "sup/5").decision == "reject"
    assert one(zero, S.M_EXACT, [0, 1, 0, 1, 1], "sup/6").decision != "reject"
    r = one(S.normal(), S.M_KS, np.array([0, 1, 2, 3, 4], dtype=complex), "sup/7")
    assert r.decision == "not-run" and r.verdict == "fail"
    r = one(S.uniform(), S.M_KS, [0.1, 0.2, 1.5, 0.4, 0.5], "sup/8")
    assert json.loads(json.dumps(r.as_dict(), allow_nan=False))["statistic"] == "+inf"


def test_claim_verdict_and_bound():
    p = S.plan(S.normal(), S.M_AD, 30, 0.05, [])
    x = W.draw(W.instance("normal-std", 30, "none"), 1)
    r = S.check(p, x, subject="claim/1", claim={"kind": "dist.tv", "eps": 0.01})
    assert r.bound["kind"] == "unknown" and r.claim_verdict == "fail"
    assert r.claim_test["level"] == pytest.approx(S.size_upper(p) + 0.01)
    assert (r.claim_test["refuted_at_level"] is not None) == (r.decision == "reject")
    r2 = S.check(p, x, subject="claim/2")
    assert r2.claim_verdict is None and r2.claim_test is None
    bad = W.draw(W.instance("normal-std", 30, "location-shift"), 0) + 5.0       # far off: rejected
    r3 = S.check(p, bad, subject="claim/3", claim={"kind": "dist.tv", "eps": [0.02]})
    assert r3.decision == "reject" and r3.claim_test["refuted_at_level"] == pytest.approx(S.size_upper(p) + 0.02)


def test_claim_refutation_level_holds_for_a_sampler_within_its_claim():
    """R-SAMPLE-POST in action, exactly: a biased ternary sampler, n = 30 draws.
    Its joint TV to the target (the counts are sufficient, so the TV of the
    count laws equals that of the draw laws) is computed by enumeration, and
    the exact rejection probability is <= size + TV_joint."""
    t = _target("ternary-sparse")
    a = S.alt("category-bias", category=2, delta=0.02)
    p = S.plan(t, S.M_EXACT, 30, 0.05, [a])
    q = S.alternative_probs(t, a)
    en = p._cache["enum"]
    Lq = en.logprob(en.X, np.log(q))
    tv_joint = 0.5 * float(np.sum(np.abs(np.exp(Lq) - np.exp(en.L))))
    assert p.power_table[0]["power"] <= S.size_upper(p) + tv_joint + 1e-12


def test_chi_square_refuses_small_expected_counts():
    with pytest.raises(S.Inapplicable):
        S.plan(_target("cat-skewed-5"), S.M_CHI2, 30, 0.05, [])
    S.plan(_target("cat-skewed-5"), S.M_EXACT, 30, 0.05, [])


def test_plan_digest_is_deterministic():
    t = _target("normal-std")
    a = S.plan(t, S.M_KS, 64, 0.05, None, replicates=500)
    b = S.plan(t, S.M_KS, 64, 0.05, None, replicates=500)
    c = S.plan(t, S.M_KS, 64, 0.01, None, replicates=500)
    d = S.plan(t, S.M_KS, 64, 0.05, None, replicates=500, seed=b"coordinator nonce")
    assert a.digest == b.digest and a.power_table == b.power_table
    assert len({a.digest, c.digest, d.digest}) == 3
    assert d.seeds["caller_seed_sha256"] == hashlib.sha256(b"coordinator nonce").hexdigest()
    json.dumps(a.as_dict(), allow_nan=False)


# ----------------------------------------------------------------------------
# Fault-model probes: dependence that keeps the marginal
# ----------------------------------------------------------------------------

def test_blind_spot_stratified():
    """A stratified sample fits 'too well': every test here passes it more
    often than an i.i.d. one (rejection rate well below alpha)."""
    for name, m, n in (("normal-std", S.M_KS, 100), ("cat-skewed-5", S.M_CHI2, 200)):
        p = S.plan(_target(name), m, n, 0.05, [])
        k = _rejections(p, W.instance(name, n, "stratified"), runs=1000, tag="strat/")
        assert proportion_ci(k, 1000, LEVEL, sides="upper").hi < p.alpha, (name, k)


def test_duplicated_stream_detected_weakly():
    p = S.plan(_target("normal-std"), S.M_KS, 100, 0.05, [])
    k = _rejections(p, W.instance("normal-std", 100, "duplicated-stream"), runs=1000, tag="dup/")
    ci = proportion_ci(k, 1000, LEVEL)
    assert ci.lo > p.alpha and ci.hi < 0.5, ci


# ----------------------------------------------------------------------------
# Workload generator
# ----------------------------------------------------------------------------

def test_workload_determinism_and_layout():
    insts = list(W.instances())
    n_cont = sum(W.TARGETS[t]["type"] == "continuous" for t in W.TARGETS)
    expect = len(W.SAMPLER_DEV_V1["n"]) * (n_cont * len(W.CONT_DEFECTS) + (len(W.TARGETS) - n_cont) * len(W.CAT_DEFECTS))
    assert len(insts) == expect == len({i.id for i in insts})
    i0 = W.instance("normal-shifted", 1000, "location-shift")
    assert i0.id == "sampler/sampler-dev-v1/normal-shifted/n=1000/defect=location-shift"
    h = hashlib.sha256(b"sq0h-sampler-instance/v1\x00" + sets.public_seed("sampler-dev-v1") + b"\x00" + i0.id.encode())
    assert i0.seed_hex == h.hexdigest()
    a, b, c = W.draw(i0, 3), W.draw(i0, 3), W.draw(i0, 4)
    assert np.array_equal(a, b) and not np.array_equal(a, c) and a.shape == (1000,)
    base = W.draw(W.instance("normal-shifted", 1000, "none"), 3)
    assert abs((a.mean() - base.mean()) - 0.25 * 0.5) < 0.1
    tern = W.draw(W.instance("ternary-sparse", 1000, "none"), 0)
    assert set(np.unique(tern).tolist()) <= {-1, 0, 1}
    strat = W.draw(W.instance("cat-skewed-5", 1000, "stratified"), 0)
    assert np.array_equal(np.bincount(strat, minlength=5), [400, 250, 150, 120, 80])
