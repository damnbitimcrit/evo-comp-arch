"""Experiment 5: does the two-request model's MI1-MI3 give each request its hard deadline when the shared
resource is time?

eca.req sec 2.4: the deadline means t_out - t_in <= D on the coordinator's monotonic clock, from the moment the
request is received. explore_multi.py (and TwoRequests.tla) charge request i only for its own steps (S_i) and
check MI3: S_i <= B_i. On one machine whose capacity C is shared, wall-clock time passes for request 1 while
request 2 runs. This copy of explore_multi.py's transitions (same guards, same admission) adds a global clock t
that advances by the cost of every action of either request (a serial machine; both requests received at t = 0)
and records, for each request, the clock when it commits. DLi: request i commits by t <= B_i.

    python3 evidence/scripts/formal_truth_audit/model-checking/exp5_shared_time_deadlines.py
"""
import os
import sys
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "architecture", "spec", "coordinator"))
import explore_multi as em  # noqa: E402

INIT, RUN, DONE, REJ = range(4)


def explore(C, B, E0=2, cert=0):
    def F(e):
        return e + 1 + cert
    n = len(B)
    start = (tuple((INIT, 0, 0, E0, True, None) for _ in range(n)), 0)   # (requests, global clock)
    seen = {start: None}
    q = deque([start])
    mi, dl = [], []
    while q:
        st = q.popleft()
        reqs, t = st
        used = sum(r[2] + (r[1] if r[4] else 0) for r in reqs)
        if used > C:
            mi.append(("MI1", st))
        for i, (ph, R, S, best, backed, tdone) in enumerate(reqs):
            if ph == RUN and R < F(best):
                mi.append(("MI2", st))
            if S > B[i]:
                mi.append(("MI3", st))
            if ph == DONE and tdone > B[i]:
                dl.append((f"DL{i}", st))
        free = C - used
        for i, (ph, R, S, best, backed, tdone) in enumerate(reqs):
            def put(r, dt):
                l = list(reqs)
                l[i] = r
                return (tuple(l), t + dt)
            if ph == INIT:
                F0 = F(E0)
                if F0 <= B[i] and F0 <= free:
                    succ = [(f"admit{i}", put((RUN, F0, 0, best, True, None), 0))]
                else:
                    succ = [(f"reject{i}", put((REJ, 0, 0, best, True, t), 0))]
            elif ph == RUN:
                succ = []
                if best > 0 and S + 1 + R <= B[i] and 1 <= free:
                    succ.append((f"step{i}", put((RUN, R, S + 1, best - 1, backed, None), 1)))
                if F(best) < R:
                    succ.append((f"release{i}", put((RUN, F(best), S, best, backed, None), 0)))
                if best == 0:
                    succ.append((f"commit{i}", put((DONE, 0, S, best, True, t), 0)))
                succ.append((f"fallback{i}", put((DONE, 0, S + F(best), 0, True, t + F(best)), F(best))))
            else:
                succ = []
            for lab, nxt in succ:
                if nxt not in seen:
                    seen[nxt] = (st, lab)
                    q.append(nxt)
    return seen, mi, dl


def trace(seen, s):
    path = []
    while seen.get(s) is not None:
        prev, lab = seen[s]
        path.append(lab)
        s = prev
    return list(reversed(path))


params = em.params_tlc(8, 5, 1)   # TwoRequests' ranges: C 0..8, budgets 0..5, CERT 0..1
mi_sets = dl_sets = 0
ex = None
for C, B, ce in params:
    seen, mi, dl = explore(C, B, cert=ce)
    mi_sets += bool(mi)
    if dl:
        dl_sets += 1
        if ex is None:
            ex = (C, B, ce, dl[0][0], trace(seen, dl[0][1]), dl[0][1])
print(f"{len(params)} parameter sets (TwoRequests' ranges): MI1-MI3 violated in {mi_sets}; "
      f"a request commits after its wall-clock deadline in {dl_sets}")
C, B, ce, which, tr, s = ex
print(f"e.g. C = {C}, B = {B}, CERT = {ce}: {which} via {' -> '.join(tr)}; commit times "
      f"{[r[5] for r in s[0]]}, own spend S = {[r[2] for r in s[0]]}")
# three requests (small scope): MI1-MI3 in the original explore_multi.explore with n = 3
bad3 = 0
n3 = 0
for C in range(0, 10):
    for b1 in range(0, 5):
        for b2 in range(0, 5):
            for b3 in range(0, 5):
                for ce in (0, 1):
                    seen, viol, dead, edges = em.explore(C, (b1, b2, b3), cert=ce)
                    n3 += 1
                    bad3 += bool(viol or dead or not em.acyclic(edges))
print(f"original explore_multi with three requests, {n3} parameter sets (C 0..9, budgets 0..4, CERT 0..1): "
      f"MI1-MI3, deadlock or cycle in {bad3}")

# Misses where both requests were admitted at t = 0, before anything ran (no queueing before admission)
sets = 0
ex = None
for C, B, ce in params:
    seen, mi, dl = explore(C, B, cert=ce)
    hit = [(w, s) for w, s in dl if trace(seen, s)[:2] in (["admit0", "admit1"], ["admit1", "admit0"])]
    if hit:
        sets += 1
        if ex is None:
            ex = (C, B, ce, hit[0][0], trace(seen, hit[0][1]), hit[0][1])
print(f"misses with both requests admitted at t = 0 (both reserves held): {sets} parameter sets")
C, B, ce, which, tr, s = ex
print(f"e.g. C = {C}, B = {B}, CERT = {ce}: {which} via {' -> '.join(tr)}; commit times "
      f"{[r[5] for r in s[0]]}, own spend S = {[r[2] for r in s[0]]}")
