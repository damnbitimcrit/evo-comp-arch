"""Experiment 6: what the models assume about costs.

A. Engine-step cost variance: the guard S + c + R <= B uses the declared cost c; the models spend exactly c.
   Here a step may really spend c + 1 (overrun=1), e.g. an engine whose cost model is `expected`, or that
   cannot be preempted at c. The protocol text names no cost-model kind for engine steps and no preemption.
B. A fallback whose `upper` cost model is wrong by one unit (fb_overrun=1): eca.engine allows
   `kind: upper` with `provenance: claimed` (the engine's own assertion); I1's proof takes TrueCost <= F.
C. Termination: both models prove acyclicity; every engine step costs >= 1 unit. With a step of cost 0 (a cost
   below the quantum, e.g. a cache hit, or a cost rounded down) is the graph still acyclic?

    python3 evidence/scripts/formal_truth_audit/model-checking/exp6_cost_assumptions.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gexplore as g  # noqa: E402

ALL = ("I1", "I1b", "I2", "I3", "I4", "I5", "I6", "I7", "I8")
for name, extra in (("A. engine step overrun by 1", dict(overrun=1)),
                    ("B. fallback overrun of its upper model by 1", dict(fb_overrun=1))):
    sets = 0
    first = {}
    for kw in g.default_params():
        r = g.explore(g.P(**extra, **kw), which=ALL)
        if r["viol"]:
            sets += 1
            for v, s in r["viol"]:
                if v not in first:
                    first[v] = (kw, g.trace(r, s))
    print(f"{name}: some invariant violated in {sets} of 720 parameter sets; invariants hit: {sorted(first)}")
    for v in sorted(first)[:3]:
        print(f"    {v}: {first[v][0]}: {' -> '.join(first[v][1])}")

cyc_sets = 0
ex = None
for kw in g.default_params():
    r = g.explore(g.P(zero_cost=True, **kw), which=ALL)
    assert not r["viol"]
    if r["cycle"] is not None:
        cyc_sets += 1
        ex = ex or (kw, r["cycle"])
print(f"C. engine steps of cost 0 allowed: a cycle (non-termination) in {cyc_sets} of 720 parameter sets; "
      f"invariants I1-I8 still hold in all")
print(f"    e.g. {ex[0]}: state on a cycle {ex[1][:7]} (engine(c=0) -> discard -> engine(c=0) ...)")
