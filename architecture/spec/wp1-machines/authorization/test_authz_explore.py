"""python3 -m pytest -q architecture/spec/wp1-machines/authorization/test_authz_explore.py

Runs the Python explorer (authz_explore.py) and checks it against TLC's results as
recorded by run_tlc.py in tlc_results.json: equal distinct-state counts for every full
search, equal shortest-trace lengths for every violation run (mutants, literal
readings, witnesses), and equal verdicts and counts for the liveness runs. Also checks
the explorer's own expectations directly, so the test still has teeth if the JSON is
regenerated.
"""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import authz_explore as ax  # noqa: E402

with open(os.path.join(HERE, "tlc_results.json")) as _f:
    TLC = {r["name"]: r for r in json.load(_f)["results"]}

# Revision 1's main configuration, recorded from TLC 2026.11.28 before revision 2; revision 2
# must reproduce it exactly (runs legacy and legacy-n1), so the added switches and ghosts
# leave revision 1's relation unchanged.
TLC_REV1_N2 = 195146
TLC_REV1_N1 = 37183


def test_legacy_reproduces_revision_1():
    for name, expected in [("legacy", TLC_REV1_N2), ("legacy-n1", TLC_REV1_N1)]:
        over = dict(ax.LEGACY) | ({} if name == "legacy" else ax.SMALL)
        r = ax.explore(ax.Cfg(**over), ax.LEGACY_INV, (), stop=False)
        assert r["complete"] and not r["violations"], r["violations"]
        assert r["deadlocks"] == 0 and r["rank_errors"] == 0
        assert r["states"] == expected == TLC[name]["tlc"]["distinct_states"]


@pytest.mark.parametrize("entry", ax.RUNS, ids=[e[0] for e in ax.RUNS])
def test_run_matches_tlc(entry):
    name, over, muts, invs, props, expect = entry
    r = ax.explore(ax.cfg_of(over, muts), invs, props, stop=(expect == "violation"))
    t = TLC[name]
    if expect == "pass":
        assert r["complete"] and not r["violations"] and r["deadlocks"] == 0 and r["rank_errors"] == 0
        assert r["states"] == t["tlc"]["distinct_states"], (r["states"], t["tlc"]["distinct_states"])
    else:
        target = (list(invs) + list(props))[0]
        assert target in r["violations"], f"{name}: {target} not violated; the check is toothless"
        assert t["tlc"]["violated"] == target
        assert len(r["violations"][target]) == len(t["tlc"]["trace"]) - 1


@pytest.mark.parametrize("entry", ax.LIVE_RUNS, ids=[e[0] for e in ax.LIVE_RUNS])
def test_liveness_matches_tlc(entry):
    name, over, muts, tf, expect = entry
    r = ax.liveness(ax.cfg_of(over, muts), tf)
    t = TLC[name]
    assert r["holds"] == (expect == "holds")
    assert t["tlc"]["completed"] == r["holds"]
    if r["holds"]:   # a failing TLC liveness run stops early, so its count is partial
        assert r["states"] == t["tlc"]["distinct_states"]


@pytest.mark.parametrize("over,muts", ax.COUNT_RUNS, ids=[ax.count_name(o, m) for o, m in ax.COUNT_RUNS])
def test_count_equals_tlc(over, muts):
    r = ax.explore(ax.cfg_of(dict(over), muts, small=True), ["TypeOK"], (), stop=False)
    assert r["complete"] and r["deadlocks"] == 0 and r["rank_errors"] == 0 and not r["violations"]
    assert r["states"] == TLC[ax.count_name(over, muts)]["tlc"]["distinct_states"]


def test_every_invariant_has_a_mutant_or_reading_that_breaks_it():
    broken = {(list(i) + list(p))[0] for _, _, _, i, p, e in ax.RUNS if e == "violation"}
    for inv in ax.ALL_INV:
        if inv != "TypeOK":
            assert inv in broken, inv


def test_lattice_monotone_for_every_policy_reading():
    for pol in ["two-form", "two-form-n", "af-single", "af-single-lock", "guest-ok"]:
        assert ax.lattice_ok(ax.Cfg(Pol=pol))
    for m in ["present-rule", "present-as-absent"]:
        assert not ax.lattice_ok(ax.Cfg(mut=[m]))
