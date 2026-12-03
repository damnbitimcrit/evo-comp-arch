"""python3 -m pytest -q architecture/spec/coordinator/test_explore.py"""
import explore
import explore_multi

# TLC's distinct-state count for CoordinatorProtocol.tla with MaxB = 12, MaxA = 2, MaxCert = 1, MaxDdef = 1
# (python3 architecture/spec/tla/run_tlc.py, draft.4 after its adversarial review). The Python explorer
# must find exactly as many. Faults = FALSE, then Faults = TRUE (one injected failure per run).
TLC_COORD_DRAFT4 = 1759381
TLC_COORD_DRAFT4_FAULTS = 4137921
TLC_TWO_DRAFT4 = 5664          # TwoRequests.tla, MaxC = 8, MaxB = 5, MaxCert = 1
# draft.3 counts (M-formal-0041/0044/0074/0073): the draft.4 model with A = CERT = DDEF = 0 must reproduce them
D3_PARAMS, D3_EXT, D3_TLC, D3_TWO = 3682, 587812, 67762, 3566

DRAFT4_MUTANTS = ["per-attempt-delta", "forget-rejected-delta", "forget-discarded-delta", "reset-after-recovery",
                  "reserve-without-certification", "no-defect-allowance",
                  "forget-unkept-delta", "reset-on-improvement", "launder-on-check", "release-drops-cert", "no-guards",
                  "fallback-ignores-seed-delta"]
SELECTION_MUTANTS = ["per-attempt-delta", "forget-rejected-delta", "forget-discarded-delta", "reset-after-recovery",
                     "forget-unkept-delta", "reset-on-improvement", "launder-on-check"]


def test_protocol_holds_and_every_mutant_is_caught():
    rep = explore.run_all()
    assert rep["protocol_ok"]
    assert rep["protocol_states_total"] > 1000
    assert not rep.get("not_applicable"), "the default sweep must exercise every mutant"
    assert set(rep["mutants"]) == set(explore.MUTANTS)
    for m, found in rep["mutants"].items():
        assert found, f"mutant {m} not caught: the invariants would be toothless"
    assert set(DRAFT4_MUTANTS) <= set(rep["mutants"])
    # fault injection: J holds for the protocol, and each FI mutant breaks J checked alone
    assert rep["faults_ok"] and rep["faults_states_total"] > rep["protocol_states_total"]
    assert set(rep["fi_mutants"]) == set(explore.FI_MUTANTS)
    for m, found in rep["fi_mutants"].items():
        assert found and found["invariant"].startswith("J "), (m, found)


def test_two_requests_share_capacity_and_mutants_caught():
    total, ok, caught = explore_multi.run()
    assert ok and total > 1000
    assert all(caught.values()), caught


def test_draft4_is_a_conservative_extension_of_draft3():
    zero = dict(A=0, CERT=0, DDEF=0)
    d3 = [dict(B=b, costs=c, cv=cv, **zero) for b in range(0, 10) for c in [(1,), (1, 2), (2, 3)] for cv in (1, 2)]
    assert explore.count_states(d3) == D3_PARAMS
    ext = [kw for kw in explore.PARAMS_EXT if kw["A"] == kw["CERT"] == kw["DDEF"] == 0]
    assert explore.count_states(ext) == D3_EXT
    assert explore.count_states(explore.params_tlc(12, 0, 0, 0)) == D3_TLC
    assert explore_multi.count_states(explore_multi.params_tlc(8, 5, 0)) == D3_TWO


def test_python_state_counts_equal_tlc():
    assert explore.count_states(explore.params_tlc(12, 2, 1, 1)) == TLC_COORD_DRAFT4
    assert explore.count_states(explore.params_tlc(12, 2, 1, 1, 1)) == TLC_COORD_DRAFT4_FAULTS
    assert explore_multi.count_states(explore_multi.params_tlc(8, 5, 1)) == TLC_TWO_DRAFT4


def _caught(m):
    return explore.run_all(mutants=[m])["mutants"][m]


def test_selection_mutants_break_I7_with_short_traces():
    for m in SELECTION_MUTANTS:
        f = _caught(m)
        assert f and f["invariant"].startswith("I7 "), (m, f)
        assert f["trace"][-1] == "commit:met" and len(f["trace"]) <= 7, (m, f["trace"])
        assert sum("prob" in step for step in f["trace"]) >= 1, (m, f["trace"])
    assert "check:reject" in _caught("forget-rejected-delta")["trace"]
    assert "discard" in _caught("forget-discarded-delta")["trace"]
    tr = _caught("reset-after-recovery")["trace"]
    assert tr.index("check:reject") > tr.index("check:accept")  # delta examined before the fault is dropped


def test_reserve_without_certification_breaks_I1_and_I8():
    f = _caught("reserve-without-certification")
    assert f["invariant"].startswith("I1 ") and f["trace"] == ["admit"]
    assert f["params"]["CERT"] == 1
    # the consequence on its own: the fallback cannot certify within budget
    assert f["by_invariant"]["I8"] == ["admit", f"fallback(seed={f['params'].get('E0', 3)})"]


def test_no_defect_allowance_breaks_I7():
    f = _caught("no-defect-allowance")
    assert f["invariant"].startswith("I7 ") and f["params"]["DDEF"] == 1


def _terminal_states(**kw):
    p = explore.Params(**kw)
    r = explore.explore(p)
    assert not r["violations"] and not r["deadlocks"] and r["cycle"] is None
    return p, list(r["parents"])


def test_allowance_is_spent_like_budget():
    # A = 0: no probabilistic candidate is ever received; only deterministic steps remain
    _, states = _terminal_states(B=12, A=0)
    assert all(s[5] == 0 for s in states)
    # A = 2: at most two probabilistic candidates, and every MET reports the accumulated delta within A
    p, states = _terminal_states(B=12, A=2, costs=(1,))
    assert max(s[5] for s in states) == 2
    met = [s for s in states if s[0] == explore.MET]
    assert any(s[9] == 2 for s in met)                     # a MET that rests on two probabilistic candidates
    assert all(s[9] == s[10] <= p.A for s in met)


def test_defect_allowance_above_A_rules_out_a_verified_MET():
    # rho = 1 with a verifier lineage that may be defective (RC-18): no commit relying on it can be MET
    _, states = _terminal_states(B=12, A=0, CERT=1, DDEF=1)
    met = [s for s in states if s[0] == explore.MET]
    unmet = [s for s in states if s[0] == explore.UNMET]
    assert not met and unmet
    assert all(s[11] is True and s[9] == 1 for s in unmet)  # certified, honest delta, reported UNMET


def test_fallback_commit_is_always_certified_within_budget():
    for ce in (0, 1):
        p, states = _terminal_states(B=9, CERT=ce, A=1, DDEF=0)
        done = [s for s in states if s[0] in (explore.MET, explore.UNMET)]
        assert done and all(s[11] is True and s[2] <= p.B for s in done)


def test_launder_on_check_is_caught_by_the_ghost_kind():
    # the review's surviving mutant: a kept probabilistic candidate is relabelled deterministic by the check.
    # I7's ghost reads the kind the engine gave the record (gk), which no check writes.
    f = _caught("launder-on-check")
    assert f["invariant"].startswith("I7 ") and f["trace"] == ["admit", "engine(c=1,claim=0,prob)",
                                                                "check:accept", "commit:met"]


def _commits(states):
    return [s for s in states if s[0] in (explore.MET, explore.UNMET)]


def test_uncertified_fallback_is_charged_for_its_seed():
    # review strategy S1: A = 1, CERT = 0. A fallback seeded by a probabilistic best reports D, not 0
    p, states = _terminal_states(B=12, A=1, CERT=0, DDEF=0)
    fb = [s for s in _commits(states) if s[4][2] == 1 and s[4][0] > p.EREQ]  # commit (met) impossible: fallbacks
    assert fb and all(s[9] == s[10] == s[5] == 1 for s in fb)
    assert all(s[9] >= 1 for s in _commits(states) if s[4][2] == 1)
    # review strategy S2: A = 0, CERT = 0, DDEF = 1. commit (met) is disabled, and a fallback seeded by a
    # checked best rests on the lineage: it is UNMET with delta 1. The only MET is the fallback from the inputs.
    p, states = _terminal_states(B=12, A=0, CERT=0, DDEF=1)
    met = [s for s in states if s[0] == explore.MET]
    assert met and all(not s[4][3] and s[9] == 0 for s in met)            # seeded by the inputs: rests on nothing
    unmet_checked = [s for s in states if s[0] == explore.UNMET and s[4][3]]
    assert unmet_checked and all(s[9] == s[12] == 1 for s in unmet_checked)
    # the pre-review rule is the mutant fallback-ignores-seed-delta, caught by I7
    assert _caught("fallback-ignores-seed-delta")["invariant"].startswith("I7 ")


def test_fault_injection_every_wrong_commit_is_paid_for():
    # the review's concrete strategies, now with one injected failure per run: wrong commits exist,
    # each reports a delta that pays for its failure (J), and none is MET beyond the allowance
    for kw in [dict(A=1, CERT=0, DDEF=0), dict(A=0, CERT=0, DDEF=1), dict(A=1, CERT=1, DDEF=0),
               dict(A=0, CERT=1, DDEF=1)]:
        p = explore.Params(B=7, E0=2, EREQ=0, costs=(1,), cv=1, FI=1, **kw)
        r = explore.explore(p)
        assert not r["violations"] and not r["deadlocks"] and r["cycle"] is None, kw
        wrong = [s for s in _commits(r["parents"]) if s[7] > s[8]]
        assert wrong and all(s[9] >= 1 for s in wrong), kw
        if p.A == 0:
            assert not any(s[0] == explore.MET for s in wrong), kw   # rho = 1: no wrong result is MET
    # a deadline-cut certification (the seed's bound failed, so the fallback is slow) is UNMET and pays
    p = explore.Params(B=7, E0=2, EREQ=0, costs=(1,), cv=1, A=1, CERT=1, DDEF=0, FI=1)
    cut = [s for s in _commits(explore.explore(p)["parents"]) if s[11] is False]
    assert cut and all(s[0] == explore.UNMET and s[9] >= s[13] >= 1 for s in cut)


def test_fault_injection_mutants_break_J_alone():
    fparams = explore.with_fi(explore.PARAMS)
    for m in explore.FI_MUTANTS:
        f = explore.find(m, fparams, only=("J",))
        assert f and f["invariant"].startswith("J "), (m, f)
        assert f["trace"][-1] in ("commit:met",) or f["trace"][-1].startswith("fallback"), (m, f["trace"])
