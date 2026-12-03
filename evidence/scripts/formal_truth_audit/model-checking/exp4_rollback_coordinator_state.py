"""Experiment 4: the coordinator's accounting (S, R, D, best) is assumed durable and monotone. ECA's own
supervisor restores checkpoints (doc: "rollback state"; coordinator-protocol sec 5 makes ROLLBACK a reserve).
What happens to C-SELECT rule 2 ("never resets D within a request") and to the hard deadline if a rollback
restores the coordinator's in-memory state to its admission checkpoint, while real time and real draws do
not roll back?

Model: gexplore with rollback=True: at most one ROLLBACK per run, any time in RUN, restoring (R, S, cand, best,
D) to the values right after admit. The ghosts G, failk and the real elapsed spend T are not restored.
Checked: J (fault injection, one failure) and DL (real elapsed T <= B).

    python3 evidence/scripts/formal_truth_audit/model-checking/exp4_rollback_coordinator_state.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gexplore as g  # noqa: E402

for which in (("J",), ("DL",)):
    sets = 0
    ex = None
    for kw in g.default_params():
        p = g.P(FI=1, rollback=True, **kw)
        r = g.explore(p, which=which)
        assert r["cycle"] is None and not r["dead"]
        if r["viol"]:
            sets += 1
            if ex is None:
                ex = (kw, g.trace(r, r["viol"][0][1]), r["viol"][0][1])
    kw, tr, s = ex
    print(f"{which[0]} with one coordinator rollback: violated in {sets} of 720 parameter sets")
    print(f"   e.g. {kw}: {' -> '.join(tr)}")
    print(f"   committed {['INIT','RUN','MET','UNMET','REJ'][s[0]]}, true error {s[7]}, reported bound {s[8]}, "
          f"reported delta {s[9]} (defect part {s[12]}), failed candidate at ghost position {s[13]}, "
          f"coordinator S = {s[2]}, real spend T = {s[15]}, B = {kw['B']}")
# Without rollback the same sweep has no violation (control)
bad = 0
for kw in g.default_params():
    r = g.explore(g.P(FI=1, **kw), which=("J",))
    bad += bool(r["viol"])
print(f"control, no rollback: J violated in {bad} of 720 parameter sets")

# Rollback triggered only by a detected fault (allowed only right after check:reject), the supervisor case
sets = 0
ex = None
for kw in g.default_params():
    p = g.P(FI=1, rollback=True, rollback_trigger="after-reject", **kw)
    r = g.explore(p, which=("J",))
    if r["viol"]:
        sets += 1
        ex = ex or (kw, g.trace(r, r["viol"][0][1]), r["viol"][0][1])
kw, tr, s = ex
print(f"J with one rollback allowed only right after check:reject: violated in {sets} of 720 parameter sets")
print(f"   e.g. {kw}: {' -> '.join(tr)}; committed {['INIT','RUN','MET','UNMET','REJ'][s[0]]}, true error {s[7]}, "
      f"reported delta {s[9]}, failed candidate at ghost position {s[13]}")
