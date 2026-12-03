"""Experiment 10: the lifecycle model (meta-architecture.md draft.3, lifecycle/explore_lifecycle.py,
tla/Lifecycle.tla) against the text's intent.

A. Sec 3 says the explorer "found M6 missing": with the doc's gates alone, adopt(v1) -> adopt(v2) ->
   deprecate(v1) -> rollback(v2) -> retire(v1) "ends with no usable version at all". Is that end state (v1
   Retired, no Adopted version) still reachable in the full model, with M6 and the retire gate in force?
B. M2 in the text covers "Retired and Rejected"; the models' M2 lists Experimental, Adopted, Deprecated,
   Retired only. Does a mutant that makes an abandoned (Rejected) version unreadable survive?
C. M5's purpose is a default for new work. Can the default be a revoked version while another Adopted,
   unrevoked version exists?
D. Cross-check of the two encodings on the full model: the Python explorer reports 508 states and TLC 1,408,
   attributed to TLC's ghost `rolled`. Adding the same ghost to the Python states, are the counts equal?

    python3 evidence/scripts/formal_truth_audit/model-checking/exp10_lifecycle.py
"""
import os
import sys
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "architecture", "spec", "lifecycle"))
import explore_lifecycle as L  # noqa: E402

FULL = {t[0] for t in L.TRANSITIONS} | L.POLICY
seen, viol = L.explore(FULL)
print(f"full model: {len(seen)} states, invariant violations {len(viol)}")

# A
dead = [s for s in seen if any(v[0] == L.T for v in (s[0], s[1])) and not any(v[0] == L.A for v in (s[0], s[1]))]
s = min(dead, key=lambda x: len(L.trace(seen, x)))
print(f"A. states with a Retired version and no Adopted version: {len(dead)}; shortest: "
      f"{' -> '.join(L.trace(seen, s))}  => v1 {s[0][0]}, v2 {s[1][0]}, default {s[2]}")

# B
ORIG = L.successors


def unread_rejected(s, allowed, mut):
    out = []
    for lab, t in ORIG(s, allowed, mut):
        if lab.startswith("abandon("):
            i = int(lab[-2]) - 1
            v = [list(t[0]), list(t[1])]
            v[i][1] = False
            t = (tuple(v[0]), tuple(v[1]), t[2])
        out.append((lab, t))
    return out


L.successors = unread_rejected
try:
    s2, v2 = L.explore(FULL)
finally:
    L.successors = ORIG
gone = [x for x in s2 if any(v[0] == L.J and not v[1] for v in (x[0], x[1])) and
        L.trace(s2, x) and any(t.startswith("abandon") for t in L.trace(s2, x))]
print(f"B. mutant unread-rejected: {len(s2)} states, model invariant violations {len(v2)}; states holding an "
      f"abandoned (once Experimental) version that is no longer readable: {len(gone)}")

# C
bad = [s for s in seen if s[2] is not None and s[s[2]][2]
       and any(s[j][0] == L.A and not s[j][2] for j in (0, 1))]
s = min(bad, key=lambda x: len(L.trace(seen, x)))
print(f"C. states whose default is revoked while another Adopted version is not: {len(bad)}; shortest: "
      f"{' -> '.join(L.trace(seen, s))}  => {s}")

# D
start = (((L.P, False, False, 0), (L.P, False, False, 0), None), False, False)
seen_g = {start}
q = deque([start])
while q:
    st, r1, r2 = q.popleft()
    for lab, t in L.successors(st, FULL, frozenset()):
        nxt = (t, r1 or lab == "rollback(v1)", r2 or lab == "rollback(v2)")
        if nxt not in seen_g:
            seen_g.add(nxt)
            q.append(nxt)
print(f"D. Python full model with TLC's ghost `rolled` added: {len(seen_g)} states (TLC: 1,408)")
