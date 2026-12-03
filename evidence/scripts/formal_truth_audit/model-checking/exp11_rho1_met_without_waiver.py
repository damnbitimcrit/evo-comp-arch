"""Experiment 11: reliability 1 (A = 0) with a verifier lineage that may be defective (DDEF >= 1).

coordinator-protocol.md sec 1.3 says this is F-D9 "in protocol form" and that the only MET left is "an
uncertified fallback seeded by the inputs, whose bound rests on no verifier". Owner decision D-formal-31
(approved 2026-11-30) modified F-D9: a waiver "cannot convert an uncertain reliability claim into certainty",
outcomes distinguish REQUIREMENT_MET, WAIVED and UNMET, and defect allowances "must not default to zero
without evidence". Count, in explore.py's default sweep, MET outcomes with A = 0 that report delta = 0, and
check whether any of them can be wrong under fault injection: the model's fallback has no defect of its own, so
whatever its implementation rests on is outside the model.

    python3 evidence/scripts/formal_truth_audit/model-checking/exp11_rho1_met_without_waiver.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gexplore as g  # noqa: E402

met0 = wrong = sets = 0
ddef0_sets = sum(1 for kw in g.default_params() if kw["DDEF"] == 0)
for fi in (0, 1):
    for kw in g.default_params():
        if kw["A"] != 0 or kw["DDEF"] < 1:
            continue
        r = g.explore(g.P(FI=fi, **kw))
        ms = [s for s in r["parents"] if s[0] == g.MET and s[9] == 0]
        if fi == 0:
            met0 += len(ms)
            sets += bool(ms)
        else:
            wrong += sum(1 for s in ms if s[7] > s[8])
print(f"A = 0, DDEF = 1 (rho = 1, lineage may be defective): {met0} MET states reporting delta = 0, in {sets} of "
      f"{sum(1 for kw in g.default_params() if kw['A'] == 0 and kw['DDEF'] >= 1)} parameter sets; under fault "
      f"injection, wrong ones among them: {wrong}")
print(f"parameter sets of the default sweep with DDEF = 0 (a verifier defect allowance of zero): {ddef0_sets} of 720")
