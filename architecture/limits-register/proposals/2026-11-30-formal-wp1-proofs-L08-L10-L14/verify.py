#!/usr/bin/env python3
"""Adversarial verification checks for 2026-11-30-formal-wp1-proofs-L08-L10-L14.md.

Run:  python3 -I verify.py      (exit status 0 iff every expectation holds)

Written by the verifier, independently of checks.py (which is re-run and
compared byte for byte with checks.out, but is not modified). Standard
library only; deterministic; reads only checks.py and checks.out next to it.

  V0   re-run checks.py; compare with checks.out; sha256 of checks.py.
  V1   L10: an independent re-encoding of the crash model (2 stable values,
       programs up to length 5, recovery up to 3 commands): no exactly-once.
  V2   L10: the randomized bound 1/2 of Theorem 10.1 is tight (exact
       rationals): a protocol whose worst-case success is exactly 1/2.
  V3   L10: deduplication and status queries need the act and the
       receiver's record to be failure-atomic AT THE RECEIVER when the
       receiver can crash (TX F4: "a peer may crash").
  V4   L10: under F4 a status query needs fencing, fencing needs request
       ids, the re-issue needs a fresh id, and the fence must outlive every
       late copy.
  V5   L14: with finitely many losses per run (links that eventually
       deliver), one protocol that does not know any bound decides, agrees
       and satisfies AC3/AC4 in every such run; in the run that loses every
       message it never decides. So Theorem 14.1 rests on a permanent
       partition, not on an unbounded number of losses.
  V6   L14: the Skeen-condition computation discriminates: a 3PC mutant
       whose coordinator commits without waiting for the acks violates both
       conditions (independent re-implementation).
  V7   L08 / D-5: a recall at speed c overtakes an effect that propagates
       slower than c (exact rationals), so "a recall never overtakes
       consequences already in flight" is false as a universal statement.
"""

import hashlib
import importlib.util
import os
import subprocess
import sys
from fractions import Fraction as Fr
from itertools import combinations, product

HERE = os.path.dirname(os.path.abspath(__file__))
FAIL = []


def expect(name, cond, detail=""):
    tag = "ok  " if cond else "FAIL"
    print(f"[{tag}] {name}" + (f"  ({detail})" if detail else ""))
    if not cond:
        FAIL.append(name)


# ---------------------------------------------------------------------------
# V0: checks.py reproduces checks.out
# ---------------------------------------------------------------------------

def v0():
    path = os.path.join(HERE, "checks.py")
    with open(path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    out = subprocess.run([sys.executable, "-I", path], capture_output=True,
                         text=True, cwd=HERE)
    with open(os.path.join(HERE, "checks.out")) as f:
        recorded = f.read()
    expect("V0 checks.py exits 0", out.returncode == 0)
    expect("V0 checks.py output equals checks.out byte for byte",
           out.stdout == recorded)
    n_ok = out.stdout.count("[ok  ]")
    expect("V0 checks.py has 43 passing expectations", n_ok == 43, str(n_ok))
    expect("V0 sha256(checks.py) matches the file's header",
           digest == "aadbb2d898a662bd663df0c26112663715d0f1b2a4e04d7fe0cf6005fb26d230",
           digest[:16])


# ---------------------------------------------------------------------------
# V1: L10 crash model, independent re-encoding
# ---------------------------------------------------------------------------

def v1(V=2, L=5, K=3):
    """Program over {('w',v), ('i',)}; one crash before any step or none;
    recovery issues rec[x] in 0..K commands from stable value x."""
    alpha = [("w", v) for v in range(V)] + [("i",)]
    progs = [p for n in range(L + 1) for p in product(alpha, repeat=n)]
    recs = list(product(range(K + 1), repeat=V))
    found = 0
    for p in progs:
        prefix_state = [(0, 0)]          # (stable value, commands) before step k
        x, c = 0, 0
        for op in p:
            if op[0] == "w":
                x = op[1]
            else:
                c += 1
            prefix_state.append((x, c))
        for r in recs:
            if c != 1:
                break                    # crash-free run already wrong
            if all(cc + r[xx] == 1 for (xx, cc) in prefix_state):
                found += 1
    expect("V1 L10 crash (independent encoding): no exactly-once protocol",
           found == 0, f"{len(progs)} programs x {len(recs)} recoveries, "
           f"V={V}, L<={L}, recovery<={K}")


# ---------------------------------------------------------------------------
# V2: L10 randomized bound is tight
# ---------------------------------------------------------------------------

def v2():
    """Single issuing step, stable state unchanged around it, so the
    recovery's command count K has one distribution (p0, p1, p2+).
    Success: no crash -> 1; crash before -> P(K=1); crash after -> P(K=0).
    The adversary takes the minimum. Grid over distributions in steps of
    1/24 plus the claimed optimum."""
    best = Fr(0)
    arg = None
    N = 24
    for a in range(N + 1):
        for b in range(N + 1 - a):
            p0, p1 = Fr(a, N), Fr(b, N)
            worst = min(Fr(1), p0, p1)
            if worst > best:
                best, arg = worst, (p0, p1)
    expect("V2 L10 randomized: best worst-case success over the grid is 1/2",
           best == Fr(1, 2), f"at P(K=0), P(K=1) = {arg}")
    p0 = p1 = Fr(1, 2)
    expect("V2 L10 randomized: the protocol 'issue once; recovery issues 0 or "
           "1 command with probability 1/2 each' has worst-case failure "
           "exactly 1/2, so the bound is tight", 1 - min(p0, p1) == Fr(1, 2))


# ---------------------------------------------------------------------------
# V3: L10 dedup / status query with a receiver that can crash
# ---------------------------------------------------------------------------

def v3():
    """Device with a stable id table T. Handling do(r): if r in T, ack only.
    Otherwise run its steps in the given order; it may crash once between
    any two steps (volatile progress and the ack are lost; T and the
    physical act persist). Sender resends do(r) until acked (at-least-once;
    reliable channel). Count physical acts."""
    orders = {"act-then-record": ["act", "rec"],
              "record-then-act": ["rec", "act"],
              "atomic": ["act+rec"]}
    res = {}
    for name, steps in orders.items():
        outcomes = set()
        for crash_at in [None] + list(range(len(steps) + 1)):
            T, acts = set(), 0
            crashed = False
            while True:                  # each loop: one delivery of do(r)
                if "r" in T:
                    break                # ack sent, sender stops
                done_ok = True
                for k, st in enumerate(steps):
                    if not crashed and crash_at == k:
                        crashed, done_ok = True, False
                        break
                    if st in ("act", "act+rec"):
                        acts += 1
                    if st in ("rec", "act+rec"):
                        T.add("r")
                if done_ok and not crashed and crash_at == len(steps):
                    crashed, done_ok = True, False   # crash before the ack
                if done_ok:
                    break
            outcomes.add(acts)
        res[name] = outcomes
    expect("V3 L10 dedup, device acts then records, device may crash: some "
           "run acts twice", 2 in res["act-then-record"],
           str(sorted(res["act-then-record"])))
    expect("V3 L10 dedup, device records then acts, device may crash: some "
           "run acts zero times", 0 in res["record-then-act"],
           str(sorted(res["record-then-act"])))
    expect("V3 L10 dedup with act and record atomic at the device: exactly "
           "once in every run", res["atomic"] == {1}, str(sorted(res["atomic"])))
    # The status query answers from T, so it inherits the same window:
    # act-then-record and a crash between them answers "not done" after the
    # act; the sender re-issues and the device acts again.


# ---------------------------------------------------------------------------
# V4: L10 status query under F4 (delayed copies): fencing needs ids
# ---------------------------------------------------------------------------

def v4():
    """Sender sent do(r1); it may be lost, or delivered before the query,
    or delivered late (after the re-issue), the F4 delay. The sender then
    queries 'done r1?'. On 'not done' it re-issues (same id r1 or fresh id
    r2). Device performs every do it accepts. Variants: fence (refuse later
    copies of an id answered 'not done'), and purge of the fence before the
    late copy. Count acts over every placement of the original copy."""
    def run(place, fence, reissue_id, purge_before_late):
        acts, done, fenced = 0, set(), set()

        def deliver(rid):
            nonlocal acts
            if rid in fenced:
                return
            acts += 1
            done.add(rid)
        if place == "early":
            deliver("r1")
        # query and answer
        answered_not_done = "r1" not in done
        if answered_not_done:
            if fence:
                fenced.add("r1")
            deliver(reissue_id)
        if place == "late":
            if purge_before_late:
                fenced.discard("r1")
            deliver("r1")
        return acts

    places = ("lost", "early", "late")
    variants = {
        "query only, no fence": (False, "r2", False),
        "query + fence, fresh id": (True, "r2", False),
        "query + fence, same id": (True, "r1", False),
        "query + fence purged before the late copy": (True, "r2", True),
    }
    res = {k: sorted({run(p, *v) for p in places}) for k, v in variants.items()}
    expect("V4 L10 F4: status query without fencing can act twice",
           2 in res["query only, no fence"], str(res["query only, no fence"]))
    expect("V4 L10 F4: query + fence + fresh id for the re-issue: exactly once",
           res["query + fence, fresh id"] == [1],
           str(res["query + fence, fresh id"]))
    expect("V4 L10 F4: query + fence re-issuing under the same id can act "
           "zero times", 0 in res["query + fence, same id"],
           str(res["query + fence, same id"]))
    expect("V4 L10 F4: a fence purged before the last late copy can act twice",
           2 in res["query + fence purged before the late copy"],
           str(res["query + fence purged before the late copy"]))


# ---------------------------------------------------------------------------
# V5: L14 Theorem 14.1 rests on a permanent partition
# ---------------------------------------------------------------------------

def v5():
    """n processes, synchronous rounds, every process sends its vote to
    every other each round. P*: a process decides at the end of the first
    round by which it holds every vote: commit iff all votes are yes. It
    does not know any loss bound. Check every loss pattern with at most B
    losses over B+1 rounds: all decide by round B+1, AC1, AC3, AC4."""
    def check(n, B):
        R = B + 1
        links = [(r, j, i) for r in range(R) for j in range(n)
                 for i in range(n) if i != j]
        nruns = 0
        for votes in product((0, 1), repeat=n):
            for lost in (s for k in range(B + 1)
                         for s in combinations(links, k)):
                lost = set(lost)
                nruns += 1
                known = [{i: votes[i]} for i in range(n)]
                dec = [None] * n
                for r in range(R):
                    for (rr, j, i) in links:
                        if rr == r and (rr, j, i) not in lost:
                            known[i][j] = votes[j]
                    for i in range(n):
                        if dec[i] is None and len(known[i]) == n:
                            dec[i] = int(all(known[i].values()))
                if None in dec:
                    return False, nruns
                if len(set(dec)) != 1:
                    return False, nruns            # AC1
                if 0 in votes and dec[0] == 1:
                    return False, nruns            # AC3
                if not lost and all(votes) and dec[0] != 1:
                    return False, nruns            # AC4
        return True, nruns
    for n, Bs in ((2, range(0, 5)), (3, range(0, 3))):
        for B in Bs:
            ok, nruns = check(n, B)
            expect(f"V5 L14 n={n}: one bound-oblivious protocol decides by "
                   f"round {B + 1} with AC1, AC3, AC4 under every pattern of "
                   f"at most {B} losses", ok, f"{nruns} runs")
    # In the run that loses every message, P* never decides (any length):
    # a process holds only its own vote. That run is exactly the one the
    # proof of Theorem 14.1 needs (Koenig's lemma over the all-lost path).
    undecided = True
    for n in (2, 3):
        for R in range(1, 51):
            for votes in product((0, 1), repeat=n):
                known = [{i: votes[i]} for i in range(n)]   # nothing arrives
                if any(len(k) == n for k in known):
                    undecided = False
    expect("V5 L14: in the all-lost run P* never decides, for n = 2, 3 and "
           "R = 1..50 (blocked in BHG's sense: it awaits the repair of the "
           "failure)", undecided)


# ---------------------------------------------------------------------------
# V6: L14 Skeen conditions discriminate (independent re-implementation)
# ---------------------------------------------------------------------------

def skeen_conditions(variant, nsl=2):
    """variant: '2PC', '3PC', or '3PC-noack' (coordinator commits as soon
    as it has sent prepare, without waiting for acks). Returns
    (inconsistent, viol1, viol2) over the failure-free reachable graph."""
    # global state: (coord, slaves, votes, msgs as sorted tuple)
    init = ("q", ("q",) * nsl, (None,) * nsl, ())
    seen, todo = {init}, [init]

    def nxt(g):
        c, sl, vo, ms = g
        ms = set(ms)
        res = []

        def emit(c2, sl2, vo2, ms2):
            res.append((c2, sl2, vo2, tuple(sorted(ms2))))
        if c == "q":
            emit("w", sl, vo, ms | {("x", i) for i in range(nsl)})
        if c == "w" and any(("n", i) in ms for i in range(nsl)):
            emit("a", sl, vo, ms | {("ab", i) for i in range(nsl)})
        if c == "w" and all(("y", i) in ms for i in range(nsl)):
            if variant == "2PC":
                emit("c", sl, vo, ms | {("cm", i) for i in range(nsl)})
            else:
                emit("p", sl, vo, ms | {("pr", i) for i in range(nsl)})
        if c == "p" and variant == "3PC" and all(("ak", i) in ms for i in range(nsl)):
            emit("c", sl, vo, ms | {("cm", i) for i in range(nsl)})
        if c == "p" and variant == "3PC-noack":
            emit("c", sl, vo, ms | {("cm", i) for i in range(nsl)})
        for i in range(nsl):
            s = sl[i]

            def mv(ns, add=(), vote=None):
                sl2 = sl[:i] + (ns,) + sl[i + 1:]
                vo2 = vo if vote is None else vo[:i] + (vote,) + vo[i + 1:]
                emit(c, sl2, vo2, ms | set(add))
            if s == "q" and ("x", i) in ms:
                mv("w", [("y", i)], 1)
                mv("a", [("n", i)], 0)
            if s == "w" and ("ab", i) in ms:
                mv("a")
            if s == "w" and variant == "2PC" and ("cm", i) in ms:
                mv("c")
            if s == "w" and variant != "2PC" and ("pr", i) in ms:
                mv("p", [("ak", i)])
            if s == "p" and ("cm", i) in ms:
                mv("c")
        return res
    while todo:
        g = todo.pop()
        for h in nxt(g):
            if h not in seen:
                seen.add(h)
                todo.append(h)
    conc, comm = {}, {}
    incons = False
    for (c, sl, vo, _) in seen:
        loc = [("C", c)] + [(f"S{i}", s) for i, s in enumerate(sl)]
        allyes = all(v == 1 for v in vo)
        states = {s for _, s in loc}
        incons |= ("c" in states and "a" in states)
        for k, key in enumerate(loc):
            conc.setdefault(key, set()).update(s for j, (_, s) in enumerate(loc) if j != k)
            comm[key] = comm.get(key, True) and allyes
    v1 = {k for k, cs in conc.items() if {"a", "c"} <= cs}
    v2 = {k for k, cs in conc.items() if not comm[k] and "c" in cs}
    return incons, v1, v2


def v6():
    for var, want_viol in (("2PC", True), ("3PC", False), ("3PC-noack", True)):
        inc, a, b = skeen_conditions(var)
        expect(f"V6 L14 {var}: no inconsistent global state", not inc)
        expect(f"V6 L14 {var}: Skeen conditions "
               f"{'violated' if want_viol else 'satisfied'}",
               (bool(a) and bool(b)) == want_viol and (bool(a) or bool(b)) == want_viol,
               f"cond1 {sorted(a)}, cond2 {sorted(b)}")


# ---------------------------------------------------------------------------
# V7: D-5, a recall can overtake a slow effect
# ---------------------------------------------------------------------------

def v7():
    c = Fr(299792458)                     # m/s, exact by definition of the metre
    d = Fr(1_000_000)                     # 1000 km
    v_fibre = c * Fr(2, 3)                # illustrative group velocity in fibre
    window = d / v_fibre - d / c          # recall at c issued within this delay overtakes
    expect("V7 D-5: a recall sent at c over 1000 km overtakes an effect in "
           "fibre (v = 2c/3) if issued within d(1/v - 1/c) of the release",
           window > 0, f"window = {float(window) * 1e3:.4f} ms")
    # A command queued for 50 ms behind other traffic on the same link: any
    # recall that reaches the queue's head first overtakes it. Physics only
    # forbids overtaking an effect that travels at c or has already arrived.
    v_c = c
    expect("V7 D-5: no overtaking window for an effect that travels at c",
           d / v_c - d / c == 0)


if __name__ == "__main__":
    v0()
    v1()
    v2()
    v3()
    v4()
    v5()
    v6()
    v7()
    print(f"\n{len(FAIL)} failed")
    raise SystemExit(1 if FAIL else 0)
