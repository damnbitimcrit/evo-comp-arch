"""Experiment 2: the doc's "fall back to the best guaranteed method, not always an exact one ... returns its
best result with honest bounds" and eca.req on_unmet = best_effort_with_bounds ("commits the best result it
reached within the limits") against the protocol, whose only UNMET path is the fallback, and whose models
fix an exact fallback (FB = 0).

Part A: in explore.py's default sweep without faults, why is each UNMET terminal state UNMET?
Part B: with an inexact fallback (FB(e) = 1 for every seed: a guaranteed method that reaches level 1 only,
        e.g. a fixed-ratio approximation algorithm), EREQ = 0, does the protocol ever commit a result whose
        bound is worse than the verified best it held? (check BEST; no faults)
Part C: is that forced? With A = 0 and DDEF = 1 commit (met) is disabled for every checked best (F-D9), so the
        fallback is the only way to terminate.

    python3 evidence/scripts/formal_truth_audit/model-checking/exp2_inexact_fallback.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gexplore as g  # noqa: E402

# Part A
cause = {"delta > A only": 0, "bound > EREQ": 0, "certification cut": 0}
unmet_total = met_total = 0
for kw in g.default_params():
    p = g.P(**kw)
    r = g.explore(p)
    for s in r["parents"]:
        if s[0] == g.MET:
            met_total += 1
        if s[0] != g.UNMET:
            continue
        unmet_total += 1
        ot, orp, od, og, oc = s[7:12]
        if oc is not True:
            cause["certification cut"] += 1
        elif orp > p.EREQ:
            cause["bound > EREQ"] += 1
        else:
            cause["delta > A only"] += 1
print(f"A. default sweep, no faults: {met_total} MET states, {unmet_total} UNMET states; causes: {cause}")

# Part B
FB1 = lambda e: 1  # noqa: E731
nviol = nsets = 0
ex = None
for kw in g.default_params():
    p = g.P(EREQ=0, FB=FB1, **kw)
    r = g.explore(p, best_check=True)
    v = [x for x in r["viol"] if x[0] == "BEST"]
    other = [x for x in r["viol"] if x[0] != "BEST"]
    assert not other, (kw, other[0])
    if v:
        nsets += 1
        nviol += len(v)
        if ex is None:
            ex = (kw, g.trace(r, v[0][1]), v[0][1])
print(f"B. FB = 1, EREQ = 0: I1-I8 hold in all 720 sets; BEST violated in {nsets} of 720 parameter sets "
      f"({nviol} violating commit transitions)")
kw, tr, s = ex
print(f"   example {kw}: {' -> '.join(tr)}  committed bound {s[8]} ({['INIT','RUN','MET','UNMET','REJ'][s[0]]})")

# Part C: forced
kw = dict(B=9, costs=(1,), cv=1, A=0, CERT=0, DDEF=1)
p = g.P(EREQ=0, FB=FB1, **kw)
r = g.explore(p, best_check=True)
forced = 0
for s in r["parents"]:
    if s[0] != g.RUN or s[4][0] != 0 or not s[4][3]:   # verified best at level 0, established by a check
        continue
    succ = g.successors(s, p)
    terminal = [(lab, t) for lab, t in succ if t[0] in (g.MET, g.UNMET)]
    if all(t[8] > s[4][0] for _, t in terminal):
        forced += 1
        if forced == 1:
            print(f"C. {kw}, FB = 1, EREQ = 0: state with verified best level 0; terminal moves: "
                  f"{[(lab, ['MET','UNMET'][t[0]-2], 'bound', t[8], 'delta', t[9]) for lab, t in terminal]}")
            print("   reached by", " -> ".join(g.trace(r, s)))
print(f"   RUN states holding a checked level-0 best in which every terminal move commits a worse bound: {forced}")
