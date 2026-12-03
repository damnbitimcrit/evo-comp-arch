"""Experiment 7: do the invariants distinguish a useful coordinator from a useless one?

Every checked property is a safety property (I1-I8, J, MI1-MI3) plus no-deadlock and termination. Safety
properties are preserved when behaviours are removed, so a coordinator that does less passes. Five
"useless" variants of explore.py's successors, applied by wrapping the original function (explore.py itself
is not edited):
  reject-always     every request is rejected at INIT (even when the fallback fits)
  never-commit-met  commit (met) is never taken; every request ends in the fallback
  never-engine      no engine step and no check: admit, then fallback
  false-unmet       every fallback commit is reported UNMET, even when the requirement holds
  never-release     the reserve is never released (spendable budget never grows)
Each is run (1) through explore.py's own checks over its default sweep, with and without fault injection,
and (2) through the committed pytest functions of architecture/spec/coordinator/test_explore.py.

    python3 evidence/scripts/formal_truth_audit/model-checking/exp7_vacuity.py
"""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "architecture", "spec", "coordinator"))
import explore  # noqa: E402
import test_explore  # noqa: E402

ORIG = explore.successors


def wrap(kind):
    def succ(s, p, mut):
        out = ORIG(s, p, mut)
        if kind == "reject-always" and s[0] == explore.INIT:
            return [("reject", (explore.REJ, 0) + s[2:])]
        if kind == "never-commit-met":
            return [x for x in out if x[0] != "commit:met"]
        if kind == "never-engine":
            return [x for x in out if not (x[0].startswith("engine") or x[0].startswith("check"))]
        if kind == "false-unmet":
            return [(lab, (explore.UNMET,) + t[1:]) if lab.startswith("fallback") and t[0] == explore.MET else (lab, t)
                    for lab, t in out]
        if kind == "never-release":
            return [x for x in out if x[0] != "release"]
        return out
    return succ


TESTS = [n for n in dir(test_explore) if n.startswith("test_")]
for kind in ["reject-always", "never-commit-met", "never-engine", "false-unmet", "never-release"]:
    explore.successors = wrap(kind)
    try:
        bad = 0
        states = 0
        for fi in (0, 1):
            for kw in explore.PARAMS:
                r = explore.explore(explore.Params(FI=fi, **kw))
                states += r["states"]
                bad += bool(r["violations"] or r["deadlocks"] or r["cycle"])
        failed = []
        for t in TESTS:
            try:
                getattr(test_explore, t)()
            except Exception:
                failed.append(t)
        print(f"{kind:17s}: explore.py checks fail in {bad} of 1440 runs ({states} states); "
              f"pytest functions failing: {len(failed)} of {len(TESTS)} {failed}")
    finally:
        explore.successors = ORIG
