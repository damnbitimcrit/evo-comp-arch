"""Experiment 3: the hard deadline (I2, S <= B) under the fault-injection model, where the spec does not
claim it, and open question 1's claim that 'A rule "release only against a deterministic bound" would keep
deadlines hard at the cost of slower release.'

Runs explore.py's default sweep (720 sets) with FI = 1 (one injected failure per run) under three release
rules: the protocol's ("normal"), release only against a deterministic best ("det-only", open question 1's
proposal), and no release at all ("none"). DL = real spend S never exceeds B.

    python3 evidence/scripts/formal_truth_audit/model-checking/exp3_deadline_under_faults.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gexplore as g  # noqa: E402

for rel in ("normal", "det-only", "none"):
    sets = sets_a0 = states = 0
    ex = ex_a0 = None
    total = 0
    for kw in g.default_params():
        p = g.P(FI=1, release=rel, **kw)
        r = g.explore(p, which=("I1b", "I6", "I7", "J", "DL"))
        total += r["states"]
        other = [v for v in r["viol"] if v[0] != "DL"]
        assert not other, (rel, kw, other[0][0], g.trace(r, other[0][1]))
        dl = [v for v in r["viol"] if v[0] == "DL"]
        if dl:
            sets += 1
            states += len(dl)
            if ex is None:
                ex = (kw, g.trace(r, dl[0][1]), dl[0][1])
            if kw["A"] == 0 and ex_a0 is None:
                ex_a0 = (kw, g.trace(r, dl[0][1]), dl[0][1])
            if kw["A"] == 0:
                sets_a0 += 1
    print(f"release={rel:8s}: {total} states; I1b, I6, I7, J hold; DL (S <= B) violated in {sets} of 720 "
          f"parameter sets ({states} states), {sets_a0} of them with A = 0 (no probabilistic candidate at all)")
    for name, e in (("first", ex), ("first with A = 0", ex_a0)):
        if e:
            kw, tr, s = e
            print(f"    {name}: {kw}: {' -> '.join(tr)}  S = {s[2]} > B = {kw['B']}, committed "
                  f"{['INIT','RUN','MET','UNMET','REJ'][s[0]]}")

# Breakdown: with DDEF = 0 the only injected failure is a probabilistic bound (no defective lineage)
for rel in ("normal", "det-only", "none"):
    n = 0
    ex = None
    for kw in g.default_params():
        if kw["DDEF"] != 0:
            continue
        p = g.P(FI=1, release=rel, **kw)
        r = g.explore(p, which=("DL",))
        if r["viol"]:
            n += 1
            ex = ex or (kw, g.trace(r, r["viol"][0][1]))
    print(f"release={rel:8s}, DDEF = 0 only: DL violated in {n} of 360 parameter sets; e.g. {ex[0]}: {' -> '.join(ex[1])}")
