"""Tests of the Gate 1 sampling-plan tables (eca.spec.adaptive 1.0.0-draft.1, revised 2026-12-02, section 4).

The committed sample_size.json and the tables in adaptive-validity.md must equal what sample_size.py
computes now (staleness checks), and each plan must be valid and minimal in exact arithmetic.
"""
from __future__ import annotations

import json
import os
import re
from fractions import Fraction as F

import pytest

import adaptive_lib as L
import sample_size as SS

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(HERE, "..", "adaptive-validity.md")


@pytest.fixture(scope="module")
def out():
    return json.loads(json.dumps(SS.compute(), default=float))


def test_adaptive_committed_json_is_current(out):
    with open(os.path.join(HERE, "sample_size.json")) as f:
        committed = json.load(f)
    assert committed == out, "sample_size.json is stale: run python3 -I sample_size.py"


def test_adaptive_spec_tables_are_current(out):
    with open(SPEC) as f:
        text = f.read()
    m = re.search(r"<!-- BEGIN sample_size.py --markdown -->\n(.*?)\n<!-- END sample_size.py --markdown -->",
                  text, re.S)
    assert m, "markers for the generated tables are missing in adaptive-validity.md"
    assert m.group(1).strip() == SS.markdown(SS.compute()).strip(), \
        "section 4 tables are stale: paste the output of python3 -I sample_size.py --markdown"


def test_adaptive_classes_are_marked_proposed():
    with open(SPEC) as f:
        text = f.read()
    sec = text[text.index("### 4.1"):text.index("### 4.2")]
    assert "PROPOSED" in sec and "owner" in sec


def test_adaptive_class_n0_exact():
    for c in SS.CLASSES:
        n0 = L.zero_failure_n(c["p_max"], 1 - c["conf"])
        assert (1 - c["p_max"]) ** n0 <= 1 - c["conf"] < (1 - c["p_max"]) ** (n0 - 1)


def test_adaptive_case_plan_acceptance_numbers_exact(out):
    for r in out["T6_case_plan"]:
        c = next(c for c in SS.CLASSES if c["id"] == r["cls"])
        share = dict(SS.RESUBMISSION_RULES)[r["rule"]]
        alpha = (1 - c["conf"]) * share
        f, n = r["f"], r["n"]
        assert L.binom_cdf_exact(f, n, c["p_max"]) <= alpha < L.binom_cdf_exact(f + 1, n, c["p_max"])


def test_adaptive_case_plan_follows_the_resubmission_rule(out):
    """Section 4.3 and 4.5: n = 459 only if the plan fixes R = 1 (no re-submission ever); under
    alpha_i = alpha/2^i the first submission is tested at alpha/2 and needs n = 528."""
    by = {(r["rule"], r["cls"]): r for r in out["T6_case_plan"]}
    assert by[("R=1", "A")]["n"] == 459 and (by[("R=1", "B")]["f"], by[("R=1", "C")]["f"]) == (15, 37)
    assert by[("alpha/2^i, i=1", "A")]["n"] == 528
    assert (by[("alpha/2^i, i=1", "B")]["f"], by[("alpha/2^i, i=1", "C")]["f"]) == (16, 41)
    assert out["T7_resubmission"]["spending_alpha_i_eq_alpha_over_2_pow_i"][0]["n0_i"] == 528


def test_adaptive_sequential_plans_valid_at_p_max(out):
    for c in out["classes"]:
        s = out["T4_sequential"][c["id"]]
        alpha = 1 - c["conf"]
        for name, d in s["designs"].items():
            assert d["false_MET_ignoring_UNMET_stop"] <= alpha, (c["id"], name)
            row = next(r for r in d["rows"] if abs(r["p"] - c["p_max"]) < 1e-15)
            assert row["p_met"] <= alpha
        # the naive design exceeds alpha once it may look beyond n0
        nv = s["naive_repeated_CP_false_MET_at_p_max"]
        assert nv[str(s["N_max"])] > alpha


def test_adaptive_resubmission_spending_sums_below_alpha(out):
    r = out["T7_resubmission"]
    assert r["spending_alpha_i_eq_alpha_over_2_pow_i"][-1]["alpha_spent_so_far"] < 0.01
    assert r["naive_resubmission_false_pass"]["10"] > 0.01


def test_adaptive_detection_campaign_half_width(out):
    for r in out["T9_detection"]:
        n = r["n_N"]
        # the claimed n meets the target for every possible outcome, and n - 1 does not
        worst = max((L.cp_interval(x, n, 0.95)[1] - L.cp_interval(x, n, 0.95)[0]) / 2 for x in range(n + 1))
        assert worst <= r["target_half_width"] + 1e-12
        worst_m1 = max((L.cp_interval(x, n - 1, 0.95)[1] - L.cp_interval(x, n - 1, 0.95)[0]) / 2
                       for x in range(n))
        assert worst_m1 > r["target_half_width"]


def test_adaptive_limits_entries_follow_schema():
    """Section 6.1's candidate entries follow architecture/limits-register/schema.json."""
    with open(SPEC) as f:
        text = f.read()
    sec = text[text.index("### 6.1"):text.index("### 6.2")]
    entries = json.loads(re.search(r"```json\n(.*?)\n```", sec, re.S).group(1))
    with open(os.path.join(HERE, "..", "..", "limits-register", "schema.json")) as f:
        schema = json.load(f)
    item = schema["properties"]["entries"]["items"]
    assert len(entries) >= 6
    for e in entries:
        assert set(e) <= set(item["properties"]), e["id"]
        assert all(k in e for k in item["required"]), e["id"]
        assert re.match(item["properties"]["id"]["pattern"], e["id"])
        assert e["category"] in item["properties"]["category"]["enum"]
        assert e["status"] == "proposed"
        assert all(any(t in ev for t in ("[source", "[computed", "[reasoned", "[unverified")) for ev in e["evidence"])


def test_adaptive_cluster_plan_is_exact_with_one_run_per_cluster(out):
    """Section 4.2 item 3: n0 independent clusters, one run in each. With cluster-specific rates p_c, the runs
    are independent Bernoulli(p_c), and P(no failure) = prod (1 - p_c) <= (1 - mean p_c)^n0 (log-concavity),
    so the zero-failure plan has false-pass probability <= alpha whenever the average rate is >= p_max.
    Exact rational check on random heterogeneous clusters; and the plan's power does not depend on m or rho."""
    import random
    rng = random.Random(3)
    for _ in range(200):
        n = rng.randint(1, 30)
        pcs = [F(rng.randint(0, 100), 1000) for _ in range(n)]
        pbar = sum(pcs) / n
        prod = F(1)
        for pc in pcs:
            prod *= 1 - pc
        assert prod <= (1 - pbar) ** n
    for r in out["T8_design_effect"]:
        c = next(c for c in SS.CLASSES if c["id"] == r["cls"])
        assert r["clusters_exact"] == r["runs_exact"] == r["n0"]
        assert (1 - c["p_max"]) ** r["n0"] <= 1 - c["conf"]
    # requiring every one of n0*m runs clean collapses power (T8b)
    for r in out["T8b_all_runs_clean"]:
        if r["m"] == 20 and r["cls"] == "A":
            assert r["pass_at_p_max_over_10"] < 1e-3
