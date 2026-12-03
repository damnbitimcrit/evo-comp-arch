"""Experiment 1: is I1 ("reserve first") a property of the protocol text, or of the models' choice
compute(e) = e + 1, which is monotone in the same order the check uses to keep a candidate?

The text's check keeps a candidate whenever its bound is better than best's, with no condition on the
fallback's cost from it, and release sets R := F(best). Both models fix compute(e) = e + 1, so a better
best never costs the fallback more. Here every compute table over error levels 0..3 with values 1..4
(256 tables) is run over explore.py's default sweep (720 parameter sets), without faults.

    python3 evidence/scripts/formal_truth_audit/model-checking/exp1_nonmonotone_fallback_cost.py
"""
import itertools
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gexplore as g  # noqa: E402

E0 = 3
tables = list(itertools.product(range(1, 5), repeat=E0 + 1))
res = {}
example = None
for tab in tables:
    comp = (lambda t: (lambda e: t[e]))(tab)
    broken = None
    for kw in g.default_params():
        p = g.P(compute=comp, **kw)
        r = g.explore(p)
        if r["viol"]:
            broken = (kw, r["viol"][0][0], g.trace(r, r["viol"][0][1]))
            break
    res[tab] = broken
    if broken and example is None and tab[0] > tab[1]:
        example = (tab, broken)

monotone = [t for t in tables if all(t[i] <= t[i + 1] for i in range(E0))]
nonmono = [t for t in tables if t not in monotone]
print(f"compute tables: {len(tables)}; monotone non-decreasing: {len(monotone)}; not: {len(nonmono)}")
print(f"monotone tables that break an invariant: {sum(1 for t in monotone if res[t])}")
print(f"non-monotone tables that break an invariant: {sum(1 for t in nonmono if res[t])} of {len(nonmono)}")
inv = {}
for t in nonmono:
    if res[t]:
        inv[res[t][1]] = inv.get(res[t][1], 0) + 1
print("first invariant violated, by count of tables:", inv)
surv = [t for t in nonmono if not res[t]]
print("non-monotone tables with no violation:", surv[:10], "..." if len(surv) > 10 else "")
tab, (kw, v, tr) = example
print(f"example: compute = {dict(enumerate(tab))}, params {kw}: {v} via {' -> '.join(tr)}")
# the fix candidate: keep a better candidate only if the fallback from it fits in the reserve
fixed_bad = 0
for tab in nonmono:
    comp = (lambda t: (lambda e: t[e]))(tab)
    for kw in g.default_params():
        r = g.explore(g.P(compute=comp, keep_guard=True, **kw))
        if r["viol"]:
            fixed_bad += 1
            break
print(f"with keep_guard (keep only if F(cand) <= R): non-monotone tables that still break an invariant: {fixed_bad}")
