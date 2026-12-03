"""Tests of the simulations (eca.spec.adaptive 1.0.0-draft.1, revised 2026-12-02, section 5).

Valid procedures: the failure probability is not significantly above its claimed value (coverage not
significantly below nominal). Naive procedures: it is significantly above. Both judged on simultaneous
two-sided Clopper-Pearson intervals over all records (Bonferroni at total level 0.99), with fixed seeds.
"""
from __future__ import annotations

import json
import math
import os
import re

import numpy as np
import pytest

import simulate as S

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(HERE, "..", "adaptive-validity.md")


@pytest.fixture(scope="module")
def res():
    r = S.run_all(quick=False)
    r["numpy_version"] = np.__version__
    return r


def test_adaptive_valid_procedures_hold(res):
    bad = [(r["exp"], r["name"], r["ci_simultaneous"], r["nominal"]) for r in res["records"]
           if r["kind"] == "valid" and r["ci_simultaneous"][0] > r["nominal"]]
    assert not bad


def test_adaptive_naive_procedures_fail(res):
    bad = [(r["exp"], r["name"], r["ci_simultaneous"], r["nominal"]) for r in res["records"]
           if r["kind"] == "naive" and not r["ci_simultaneous"][0] > r["nominal"]]
    assert not bad


def test_adaptive_exact_values_agree(res):
    bad = [(r["exp"], r["name"], r["exact"], r["ci_simultaneous"]) for r in res["records"]
           if "exact" in r and not r["exact_in_ci_simultaneous"]]
    assert not bad


def test_adaptive_every_experiment_has_both_kinds(res):
    exps = {}
    for r in res["records"]:
        exps.setdefault(r["exp"], set()).add(r["kind"])
    for e, kinds in exps.items():
        assert kinds == {"valid", "naive"}, e


def test_adaptive_grinding_far_above_reported_delta(res):
    """Theorem 2.16(a): uncounted grinding commits a wrong value with probability far above the reported delta
    (P(commit and wrong) against the reported 0.01; coverage among committed results is not the measure,
    Rule A-7)."""
    r = next(r for r in res["records"] if r["exp"] == "SIM-3" and "1000 hidden" in r["name"])
    assert r["reported_delta"] == 0.01
    assert r["ci_simultaneous"][0] > 0.999 and abs(r["exact"] - (1 - 0.99 ** 1000)) < 1e-12


def test_adaptive_valid_records_report_power(res):
    """Every 'valid' record states the smallest true failure probability its verdict rule flags with
    probability 0.9 (a 'holds' says nothing about smaller shortfalls)."""
    for r in res["records"]:
        if r["kind"] == "valid":
            assert r["detects_90"] is not None and r["detects_90"] > r["nominal"], (r["exp"], r["name"])


def test_adaptive_confirmatory_run_recorded(res):
    """The verdict rule was adopted after seeing data (section 5), so a confirmatory run with a fresh seed base,
    fixed in simulate.py before it ran, is committed: same records, every verdict as predicted, every exact
    value inside its simultaneous interval."""
    with open(os.path.join(HERE, "simulate_confirm.json")) as f:
        conf = json.load(f)
    assert conf["seed"] == S.CONFIRM_SEED != S.SEED
    assert [(r["exp"], r["name"]) for r in conf["records"]] == [(r["exp"], r["name"]) for r in res["records"]]
    for r in conf["records"]:
        assert r["verdict"] in ("holds", "fails as predicted"), (r["exp"], r["name"])
        assert r.get("exact_in_ci_simultaneous", True), (r["exp"], r["name"])


def test_adaptive_numpy_binomial_unbiased():
    """SIM-4's fixed-plan record fell outside its marginal 99% interval in both the main and the confirmatory
    run (z about +2.6 each). The sampler itself is unbiased at P(X = 0) for Bin(299, 0.01): over 50 fixed
    seeds of 200,000 draws each, the z-scores have mean within 3 standard errors of 0 and sd near 1."""
    ex = 0.99 ** 299
    se = math.sqrt(ex * (1 - ex) / 200000)
    zs = []
    for seed in range(50):
        rng = np.random.default_rng(seed)
        zs.append(((rng.binomial(299, 0.01, size=200000) == 0).mean() - ex) / se)
    zs = np.array(zs)
    assert abs(zs.mean()) < 3 / math.sqrt(50)
    assert 0.7 < zs.std() < 1.3


def test_adaptive_committed_results_are_current(res):
    with open(os.path.join(HERE, "simulate_results.json")) as f:
        committed = json.load(f)
    if committed.get("numpy_version") != np.__version__:
        pytest.skip("numpy version differs from the committed run; random streams may differ")
    strip = lambda d: [{k: v for k, v in r.items()} for r in d["records"]]
    assert strip(committed) == strip(json.loads(json.dumps(res))), \
        "simulate_results.json is stale: run python3 -I simulate.py"


def test_adaptive_spec_table_is_current(res):
    with open(SPEC) as f:
        text = f.read()
    m = re.search(r"<!-- BEGIN simulate.py --markdown -->\n(.*?)\n<!-- END simulate.py --markdown -->", text, re.S)
    assert m, "markers for the simulation table are missing in adaptive-validity.md"
    assert m.group(1).strip() == S.markdown(res).strip(), \
        "section 5 table is stale: paste the output of python3 -I simulate.py --markdown"
