"""Experiment 3b: sensitivity of experiment 3 to the models' assumption that a fallback seeded with a corrupt
state costs compute(E0) + 2 (corrupt_extra = 2; coordinator-protocol.md sec 2 rule 3: "a corrupt seed can make
an iterative fallback slower than starting from scratch"). For corrupt_extra in {0, 1, 2}, release rule in
{normal, det-only, none}, and the two fault sources separately (DDEF = 0: only a probabilistic bound fails;
DDEF = 1: the lineage may be defective), count default-sweep parameter sets (FI = 1) where S > B is reachable.

    python3 evidence/scripts/formal_truth_audit/model-checking/exp3b_deadline_sensitivity.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gexplore as g  # noqa: E402

print("corrupt_extra release   | sets with S > B: DDEF=0 (of 360)  DDEF=1 (of 360)")
for ce in (0, 1, 2):
    for rel in ("normal", "det-only", "none"):
        n = {0: 0, 1: 0}
        for kw in g.default_params():
            r = g.explore(g.P(FI=1, release=rel, corrupt_extra=ce, **kw), which=("DL",))
            n[kw["DDEF"]] += bool(r["viol"])
        print(f"{ce:13d} {rel:9s} | {n[0]:31d}  {n[1]:15d}")
