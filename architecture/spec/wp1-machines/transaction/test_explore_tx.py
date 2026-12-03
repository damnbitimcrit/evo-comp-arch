"""python3 -m pytest -q architecture/spec/wp1-machines/transaction/test_explore_tx.py

Runs the Python explorer on every run of explore_tx.RUNS and checks it against what TLC found for
the same constants (run_tlc.py, TLC 2026.11.28, recorded in results.json): equal distinct-state
counts for every complete search, the same invariant or property and the same trace for every
violation. With TLA2TOOLS_JAR set, it also runs TLC itself on a sample of runs.
"""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import explore_tx as X  # noqa: E402

# From TLC (run_tlc.py --json results.json). states: distinct states of a complete search;
# violated/trace: the invariant or property TLC reported and its trace (step for step Python's).
TLC_EXPECTED = {'a1-some': {'states': 18878},
 'a1-some-checkmiss': {'states': 32053},
 'assure': {'states': 320},
 'com-envinf-service': {'states': 98},
 'com-envinf-weak': {'states': 98},
 'combo': {'states': 124726},
 'combo-latent-checks': {'states': 39206},
 'doubt': {'states': 760},
 'doubt-envinf-service': {'states': 622},
 'early': {'states': 6984},
 'early-e2': {'states': 11946},
 'early-envinf-service': {'states': 6235},
 'enttime': {'states': 19140},
 'equivalent-exhaust-abort': {'states': 373},
 'faithful-internal': {'states': 190},
 'faithful-late-response': {'trace': ['Issue', 'Fault', 'RespArrive'], 'violated': 'IN1b'},
 'faithful-prep-reopen': {'states': 3848},
 'held': {'states': 500},
 'held-f3-e2': {'states': 1190},
 'held-t2f': {'states': 615},
 'inputs': {'states': 94655},
 'inputs-e2': {'states': 159305},
 'inputs-nest': {'states': 20432},
 'intunk': {'states': 190},
 'latent-checkmiss': {'states': 15572},
 'latent-checks': {'states': 3860},
 'latent-checks-t2f': {'states': 5170},
 'latent-nochecks': {'states': 1591},
 'latent-noreopen': {'states': 3848},
 'mutant-abort-child-not-first': {'trace': ['Write', 'BeginChild', 'Write', 'Write', 'Fault'],
                                  'violated': 'T2'},
 'mutant-abort-keeps-held': {'trace': ['Write', 'Issue', 'Fault'], 'violated': 'AbortEv'},
 'mutant-block-ignores-indoubt': {'trace': ['Issue',
                                            'Issue',
                                            'Prepare',
                                            'Commit',
                                            'Release',
                                            'Interrupt',
                                            'Release'],
                                  'violated': 'E7'},
 'mutant-capture-every-write': {'trace': ['Write', 'Issue', 'Write', 'Fault'], 'violated': 'T2'},
 'mutant-child-abort-hits-parent': {'trace': ['Issue', 'BeginChild', 'ChildDeadline'], 'violated': 'AbortEv'},
 'mutant-child-abort-keeps-held': {'trace': ['Write', 'BeginChild', 'Issue', 'ChildDeadline'],
                                   'violated': 'AbortEv'},
 'mutant-child-abort-no-reseed': {'trace': ['Draw',
                                            'ReadClock',
                                            'Write',
                                            'BeginChild',
                                            'ChildDeadline',
                                            'Draw'],
                                  'violated': 'IN2'},
 'mutant-child-abort-to-base': {'trace': ['Write', 'BeginChild', 'ChildDeadline'], 'violated': 'T2'},
 'mutant-child-keep-responses': {'trace': ['Issue', 'BeginChild', 'Issue', 'RespArrive', 'AbortChildOp'],
                                 'violated': 'IN1b'},
 'mutant-clock-restored': {'trace': ['Draw', 'Tick', 'ReadClock', 'Fault', 'Draw', 'ReadClock'],
                           'violated': 'IN3'},
 'mutant-commit-drops-held': {'trace': ['Issue', 'Prepare', 'Commit'], 'violated': 'NoCommittedDiscard'},
 'mutant-commit-ignores-check': {'trace': ['Write', 'LatentFault', 'Prepare', 'Commit'],
                                 'violated': 'T7Seal'},
 'mutant-commit-keeps-pre': {'trace': ['Write', 'Prepare', 'Commit', 'Fault'], 'violated': 'T2'},
 'mutant-event-on-failed-check': {'trace': ['Write', 'Issue', 'LatentFault', 'Prepare', 'PrepFail'],
                                  'violated': 'T7'},
 'mutant-exhaust-abort-free': {'trace': ['Write', 'ExhaustAbort'], 'violated': 'T4Act'},
 'mutant-exhaust-refuse': {'trace': ['Write', 'ExhaustRefuse'], 'violated': 'T4Act'},
 'mutant-fc-skip-earlier': {'trace': ['Write', 'Issue', 'Write', 'Issue', 'Commit', 'Release'],
                            'violated': 'E7'},
 'mutant-force-in-child': {'trace': ['Write', 'BeginChild', 'Write', 'Write', 'Issue', 'Issue'],
                           'violated': 'T8'},
 'mutant-held-as-replayable': {'trace': ['Write', 'Issue'], 'violated': 'E1'},
 'mutant-ignore-assurance': {'trace': ['Issue', 'Issue', 'Commit', 'Release'], 'violated': 'E1'},
 'mutant-keep-responses': {'trace': ['Issue', 'RespArrive', 'Fault'], 'violated': 'IN1b'},
 'mutant-merge-drop': {'trace': ['Write',
                                 'BeginChild',
                                 'Write',
                                 'Write',
                                 'Issue',
                                 'Issue',
                                 'CommitChild',
                                 'Fault'],
                       'violated': 'T2'},
 'mutant-merge-overwrite': {'trace': ['Write',
                                      'BeginChild',
                                      'Write',
                                      'Write',
                                      'Issue',
                                      'Issue',
                                      'CommitChild',
                                      'Fault'],
                            'violated': 'T2'},
 'mutant-no-compensate': {'trace': ['Issue', 'Issue', 'Fault'], 'violated': 'E1'},
 'mutant-no-obligation': {'trace': ['Issue'], 'violated': 'E4'},
 'mutant-no-reinject': {'trace': ['UnsArrive', 'Fault'], 'violated': 'IN1a'},
 'mutant-no-reprotect-child': {'trace': ['Write', 'BeginChild', 'Write', 'ChildDeadline'], 'violated': 'T2'},
 'mutant-no-reseed': {'trace': ['Draw', 'Fault', 'Draw'], 'violated': 'IN2'},
 'mutant-no-retry-budget': {'states': 9},
 'mutant-refuse-a0': {'trace': ['Write', 'Issue', 'Prepare', 'Commit', 'Timeout'], 'violated': 'EdgesOK'},
 'mutant-refuse-a0-leadsto': {'states': 678},
 'mutant-release-before-commit': {'trace': ['Write', 'Issue', 'Prepare', 'Release'], 'violated': 'E1'},
 'mutant-release-on-child-commit': {'trace': ['Write',
                                              'BeginChild',
                                              'Write',
                                              'Write',
                                              'Issue',
                                              'Issue',
                                              'CommitChild'],
                                    'violated': 'T7'},
 'mutant-rerun-no-pc-restore': {'trace': ['Write', 'Fault'], 'violated': 'T2'},
 'mutant-unk-long-resend': {'trace': ['Write', 'Issue', 'Issue'], 'violated': 'E2'},
 'mutant-unk-lowered': {'trace': ['Write', 'Issue', 'Issue'], 'violated': 'E2'},
 'nest-abort': {'states': 1529},
 'nest-abort-held': {'states': 283},
 'nest-both': {'states': 32102},
 'nest-both-latent-checks': {'states': 16336},
 'nest-both-nodeadline': {'states': 57975},
 'nest-both-t2f': {'states': 32818},
 'nest-commit': {'states': 2451},
 'no-stalled-hold-rf': {'states': 500},
 'no-wrong-release-A1-ran': {'states': 1132},
 'no-wrong-release-A2-checkmiss': {'states': 15572},
 'no-wrong-release-with-checks': {'states': 3860},
 'once-envinf-service': {'states': 54},
 'once-envinf-weak': {'states': 54},
 'parent-held': {'states': 560},
 'reading-early-abort-child': {'trace': ['Write', 'BeginChild', 'Write', 'EarlyChild'], 'violated': 'T4Act'},
 'reading-early-merge-child': {'states': 72},
 'reading-early-refuse': {'trace': ['Write',
                                    'Prepare',
                                    'Commit',
                                    'BeginChild',
                                    'Write',
                                    'Write',
                                    'EarlyChild'],
                          'violated': 'T4Act'},
 'reading-early-refuse-noT4': {'states': 1086},
 'reading-early-refuse-noT4-nodeadline': {'states': 483},
 'reading-early-seal-as-is': {'trace': ['Write', 'BeginChild', 'Write', 'EarlyChild'], 'violated': 'T8'},
 'reading-early-seal-as-is-T2': {'trace': ['Write', 'BeginChild', 'Write', 'EarlyChild', 'Commit', 'Fault'],
                                 'violated': 'T2'},
 'reading-halt-freeze-rf': {'states': 500},
 'reading-halt-freeze-t2f': {'states': 666},
 'reading-release-skip-assure': {'trace': ['Issue', 'Issue', 'Commit', 'Release'], 'violated': 'E7'},
 'reading-release-skip-doubt': {'trace': ['Issue',
                                          'Issue',
                                          'Prepare',
                                          'Commit',
                                          'Release',
                                          'Interrupt',
                                          'Release'],
                                'violated': 'E7'},
 'resend-envinf-weak': {'states': 54},
 'reserve-held': {'states': 373},
 'reserve-nest-abort': {'states': 704},
 'reserve-nest-commit': {'states': 58},
 'reserve-nest-commit-3': {'states': 1177},
 'tent-envinf-service': {'states': 113},
 'witness-abort-visible': {'trace': ['Issue', 'Issue', 'Fault'], 'violated': 'AbortTransparent'},
 'witness-e1-breach-reported': {'trace': ['Issue', 'Issue', 'Fault', 'CompFail'], 'violated': 'NoE1Breach'},
 'witness-e7-literal-mixed': {'trace': ['Issue', 'Issue'], 'violated': 'E7Literal'},
 'witness-forced-merge': {'trace': ['Write', 'BeginChild', 'Write', 'EarlyChild'],
                          'violated': 'NoForcedMerge'},
 'witness-in-doubt': {'trace': ['Write',
                                'Issue',
                                'Write',
                                'Issue',
                                'Commit',
                                'Release',
                                'Perform',
                                'Release',
                                'Interrupt'],
                      'violated': 'NoInDoubt'},
 'witness-stalled-hold-t2f': {'trace': ['Write', 'Issue', 'Fault'], 'violated': 'NoStalledHold'},
 'witness-urgent-blocked': {'trace': ['Issue', 'Issue', 'Commit'], 'violated': 'NoUrgentBlocked'},
 'witness-wrong-release-A0': {'trace': ['Write', 'LatentFault', 'Issue', 'Prepare', 'Commit', 'Release'],
                              'violated': 'NoWrongRelease'},
 'witness-wrong-release-A1-checkmiss': {'trace': ['Write',
                                                  'LatentFault',
                                                  'Issue',
                                                  'Prepare',
                                                  'Commit',
                                                  'Release'],
                                        'violated': 'NoWrongReleaseA1'},
 'witness-wrong-release-A1-vacuous': {'trace': ['Write',
                                                'LatentFault',
                                                'Issue',
                                                'Prepare',
                                                'Commit',
                                                'Release'],
                                      'violated': 'NoWrongReleaseA1'},
 'witness-wrong-release-A2-votemiss': {'trace': ['Write',
                                                 'Issue',
                                                 'LatentFault',
                                                 'Issue',
                                                 'Prepare',
                                                 'Commit',
                                                 'Vote',
                                                 'Release'],
                                       'violated': 'NoWrongReleaseA2'},
 'witness-wrong-release-checkmiss': {'trace': ['Write',
                                               'LatentFault',
                                               'Issue',
                                               'Prepare',
                                               'Commit',
                                               'Release'],
                                     'violated': 'NoWrongRelease'}}


@pytest.mark.parametrize("entry", X.RUNS, ids=[r[0] for r in X.RUNS])
def test_run_matches_tlc(entry):
    name, kw, expect, check = entry
    r = X.run_one(name, kw, expect, check)
    assert r["ok"], r
    assert r["self_loops"] == 0, name
    e = TLC_EXPECTED[name]
    if "states" in e:
        assert r["states"] == e["states"], f"{name}: Python {r['states']} states, TLC {e['states']}"
    else:
        assert r["violated"] == e["violated"] and r["trace"] == e["trace"], (name, r["violated"], r["trace"])


def test_every_mutant_is_caught():
    mutants = [r for r in X.RUNS if r[0].startswith("mutant-")]
    assert len(mutants) == 36
    for name, kw, expect, check in mutants:
        assert X.run_one(name, kw, expect, check)["ok"], name


def test_equivalent_variant_has_the_models_graph():
    runs = {r[0]: r for r in X.RUNS}
    eq = X.run_one(*runs["equivalent-exhaust-abort"])
    base = X.run_one(*runs["reserve-held"])
    assert eq["ok"] and eq["states"] == base["states"] == 373


def test_ec34_counts():
    # EC 3.4: "Twenty states [computed]. Terminal: REFUSED, DISCARDED, RELEASED, FINAL, ORPHANED,
    # COMPENSATED, CONFIRMED, UNDELIVERED, REVOKED"; every non-terminal state has an exit
    assert len(X.STATES) == 20 and len(set(X.STATES)) == 20
    assert len(X.TERMINAL) == 9
    assert len(X.EDGES_34) == 28
    sources = {a for a, _ in X.EDGES_34}
    assert sources == set(X.STATES) - X.TERMINAL
    assert not any(a in X.TERMINAL for a, _ in X.EDGES_FIX)


def test_every_34_edge_is_exercised():
    cov = X.coverage_report()
    assert cov["edges_not_seen"] == []
    assert set(cov["issue_states"]) == set(X.ISSUE_STATES)


def test_fair_cycle_semantics():
    # a 2-cycle where "Perform" is enabled but never taken: a cycle under weak fairness, none once
    # Perform is strongly fair; a self-loop alone is stuttering, unless it is the only step (stuck)
    a, b, c = (X.initial(X.Cfg())._replace(pc=k) for k in (101, 102, 103))
    adj = {a: [(b, ("Interrupt", 1)), (c, ("Perform", 1))], b: [(a, ("ResolveNotDone", 1))], c: []}
    assert X.fair_cycle(adj, []) is not None
    assert X.fair_cycle(adj, [frozenset([("Perform", 1)])]) is None
    assert X.fair_cycle({a: [(a, ("Tick", 0)), (c, ("Perform", 1))], c: []}, []) is None
    assert X.fair_cycle({a: [(a, ("Tick", 0))]}, []) == a


@pytest.mark.skipif(not os.environ.get("TLA2TOOLS_JAR"), reason="set TLA2TOOLS_JAR to run TLC too")
def test_tlc_agrees_on_a_sample():
    sample = ["held", "nest-abort", "faithful-internal", "mutant-merge-overwrite", "reading-release-skip-doubt",
              "mutant-commit-drops-held", "once-envinf-service", "mutant-refuse-a0-leadsto"]
    p = subprocess.run([sys.executable, os.path.join(HERE, "run_tlc.py"), os.environ["TLA2TOOLS_JAR"],
                        "--only"] + sample, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
