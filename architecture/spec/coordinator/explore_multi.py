"""Exhaustive explorer: several requests sharing one machine (coordinator-protocol.md sec 5).

Python explicit-state search, not TLA+ (same reason as explore.py).

Two requests share a machine capacity C (one resource). Each request i has its
own budget B_i, a fallback whose cost bound from verified error e is
F(e) = e + 1 + CERT (computing its result, then certifying its bound; draft.4,
RC-19; CERT = 0 is the draft.3 model), and steps that cost 1 and lower its verified error by one (verification folded
into the step; explore.py covers unverified candidates). Requests interleave
arbitrarily.

Invariants:
  MI1  machine:  sum_i (S_i + R_i) <= C           (reserves are real capacity)
  MI2  request:  RUN_i  =>  R_i >= F(best_i)        (each fallback stays payable)
  MI3  request:  S_i <= B_i
  MI4  no deadlock; termination (acyclic)

Admission under guarantee 'reserved' needs F0 <= B_i and F0 <= free capacity.
Mutants: 'overbook' (admit without capacity for the reserve, i.e. statistical
admission the program did not ask for) and 'borrow-reserve' (a step may spend
capacity held as another request's reserve).

    python3 architecture/spec/coordinator/explore_multi.py
    python3 architecture/spec/coordinator/explore_multi.py --tlc 8,5,1   # TLC's ranges (MaxC,MaxB,MaxCert)
"""
from __future__ import annotations

import sys
import time
from collections import deque

INIT, RUN, DONE, REJ = range(4)


def explore(C, B, E0=2, mut=frozenset(), cert=0):
    def F(e):
        return e + 1 + cert

    n = len(B)
    start = tuple((INIT, 0, 0, E0, True) for _ in range(n))  # (phase, R, S, best, backed)
    seen = {start: None}
    q = deque([start])
    viol, dead, edges = [], [], {}

    def used(st):
        # capacity really in use: everything spent plus every reserve that is backed
        return sum(r[2] + (r[1] if r[4] else 0) for r in st)

    while q:
        st = q.popleft()
        if used(st) > C:
            viol.append(("MI1 sum of spent and reserved <= capacity", st))
        for i, (ph, R, S, best, backed) in enumerate(st):
            if ph == RUN and R < F(best):
                viol.append((f"MI2 request {i} reserve covers its fallback", st))
            if S > B[i]:
                viol.append((f"MI3 request {i} within its budget", st))
        succ = []
        for i, (ph, R, S, best, backed) in enumerate(st):
            def put(t):
                l = list(st)
                l[i] = t
                return tuple(l)
            free = C - used(st)
            if ph == INIT:
                F0 = F(E0)
                if F0 <= B[i] and F0 <= free:
                    succ.append((f"admit{i}", put((RUN, F0, 0, best, True))))
                elif F0 <= B[i] and "overbook" in mut:
                    # the reserve is promised but no capacity backs it
                    succ.append((f"admit-overbooked{i}", put((RUN, F0, 0, best, False))))
                else:
                    succ.append((f"reject{i}", put((REJ, 0, 0, best, True))))
            elif ph == RUN:
                cap_ok = (1 <= free) or ("borrow-reserve" in mut and 1 <= free + sum(r[1] for j, r in enumerate(st) if j != i))
                if best > 0 and S + 1 + R <= B[i] and cap_ok:
                    succ.append((f"step{i}", put((RUN, R, S + 1, best - 1, backed))))
                if F(best) < R:
                    succ.append((f"release{i}", put((RUN, F(best), S, best, backed))))
                if best == 0:
                    succ.append((f"commit{i}", put((DONE, 0, S, best, True))))
                succ.append((f"fallback{i}", put((DONE, 0, S + F(best), 0, True))))
        edges[st] = [t for _, t in succ]
        if not succ and any(r[0] in (INIT, RUN) for r in st):
            dead.append(st)
        for lab, t in succ:
            if t not in seen:
                seen[t] = (st, lab)
                q.append(t)
    return seen, viol, dead, edges


def acyclic(edges):
    color = {}
    for root in edges:
        if root in color:
            continue
        stack = [(root, iter(edges.get(root, [])))]
        color[root] = 1
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                color[node] = 2
                stack.pop()
                continue
            c = color.get(nxt, 0)
            if c == 1:
                return False
            if c == 0:
                color[nxt] = 1
                stack.append((nxt, iter(edges.get(nxt, []))))
    return True


def trace(seen, s):
    path = []
    while seen.get(s) is not None:
        prev, lab = seen[s]
        path.append(lab)
        s = prev
    return list(reversed(path))


def params_tlc(maxc, maxb, maxcert):
    """Exactly the parameter ranges TwoRequests.tla's Init chooses from."""
    return [(C, (b1, b2), ce) for C in range(0, maxc + 1) for b1 in range(0, maxb + 1)
            for b2 in range(0, maxb + 1) for ce in range(0, maxcert + 1)]


PARAMS = params_tlc(8, 5, 1)  # C 0..8, budgets 0..5, certification cost 0..1


def count_states(params):
    return sum(len(explore(C, B, cert=ce)[0]) for C, B, ce in params)


def run(params=None):
    params = params or PARAMS
    total, ok = 0, True
    for C, B, ce in params:
        seen, viol, dead, edges = explore(C, B, cert=ce)
        total += len(seen)
        if viol or dead or not acyclic(edges):
            ok = False
            print("PROTOCOL FAILS", C, B, ce, viol[:1], dead[:1])
    caught = {}
    for m in ["overbook", "borrow-reserve"]:
        caught[m] = None
        for C, B, ce in params:
            seen, viol, dead, edges = explore(C, B, mut=frozenset([m]), cert=ce)
            if viol:
                caught[m] = (C, B, viol[0][0], trace(seen, viol[0][1]), ce)
                break
    return total, ok, caught


if __name__ == "__main__":
    t0 = time.time()
    prm = PARAMS
    if "--tlc" in sys.argv:
        prm = params_tlc(*[int(x) for x in sys.argv[sys.argv.index("--tlc") + 1].split(",")])
    total, ok, caught = run(prm)
    print(f"two requests, {len(prm)} parameter sets: {total} states, all invariants hold: {ok}  "
          f"({time.time() - t0:.1f}s incl. mutants)")
    for m, c in caught.items():
        print(f"mutant {m:15s} " + (f"caught: {c[2]} via {' -> '.join(c[3])} (C={c[0]}, B={c[1]}, CERT={c[4]})"
                                    if c else "NOT CAUGHT"))
    sys.exit(0 if ok and all(caught.values()) else 1)
