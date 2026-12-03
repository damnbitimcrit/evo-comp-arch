#!/usr/bin/env python3
"""Adversarial verification of ../2026-11-30-formal-wp1-proofs-L01-L20-L24.md.

Written by the verifier, independently of l01_redundancy.py, l20_lock_observation.py
and l24_guest_claims.py. Standard library only; exact arithmetic.
Run: python3 -I verify_adversarial.py   (exits non-zero if a check fails)

  V1  L01: a fault-event indicator. Side information that is constant in every correct
      run carries no information about the intended state, yet detects a valid-to-valid
      corruption with zero false alarms if the fault changes it. So "no information
      correlated with the intended state" (rests_on (2)) plus "y valid" does not give
      undetectability; the exact condition is Theorem 1(a) on the post-fault pair (y, z').
  V2  L01 Theorem 4: chromatic numbers of the up-to-2-flip graphs by a different method
      (independence number by exhaustive search, giving chi >= 2^n / alpha, and an explicit
      colouring by a parity-check syndrome, giving chi <= 2^r).
  V3  L20: wp1's own interface ("machine state and trap history"), event form. With final
      memory plus the trap sequence and no instruction count, P* is the constant MAYBE
      (checked on every view of a trace shorter than the bound, so a store can always be
      inserted). With an instruction count it clears only all-trap runs. State form on the
      same interface: P* clears the views whose memory equals m0.
  V4  L20 / Corollary 6.2: for the union of the event and state classes (a hostile kernel
      may pick either), P* on the full view clears exactly the store-free runs; a run that
      ends at m0 after a store is not cleared.
  V5  L24 Theorem 6 with (D) imposed only on the hazardous fiber and an arbitrary
      non-hazardous part; and without (D) a sound rule can beat V_bot.
  V6  L24 G4 by enumeration, and the stale-claim case under F: a consistent but stale claim
      (fault between the lock store and the counter update) is accepted whatever b is.
  V7  L24 sealed sole writer: c = h_s holds only if the primitive is entered at its entry
      point and is atomic with respect to the decision; entry past the counter update (M-k)
      or a fault between the two steps (F) makes (h_s = 1, c = 0) reachable, and then no
      sound rule grants on the claim even for h_s.
  V8  The three proposed register entries validate against ../../schema.json.
"""
from fractions import Fraction
from itertools import combinations, product
import json
import os
import re

FAIL = []


def check(cond, msg):
    if not cond:
        FAIL.append(msg)
        print("FAIL:", msg)


# ---------------------------------------------------------------- V1
def v1():
    print("V1. L01: fault-event indicator (side information independent of the intended state)")
    # correct worlds: intended state a or b; indicator Z = 0 in every correct run
    obs = {("a", 0), ("b", 0)}
    z_values_by_state = {x: {z for (y, z) in obs if y == x} for x in "ab"}
    independent = z_values_by_state["a"] == z_values_by_state["b"]
    check(independent, "V1: Z should carry no information about X in correct runs")
    # fault: a -> b (valid-to-valid) and the indicator fires
    y, z_after = "b", 1
    valid = any(s == y for (s, _) in obs)
    dstar = lambda o: o not in obs   # Theorem 1(b)
    false_alarms = [o for o in obs if dstar(o)]
    check(valid and not false_alarms and dstar((y, z_after)),
          "V1: D* should detect the corruption with zero false alarms")
    print("   Z constant (=0) in every correct run, so it carries no information about the intended state;")
    print("   the corruption a -> b is valid-to-valid; the fault sets Z to 1; D* alarms on (b, 1) and on no")
    print("   correct observation. Undetectability needs (y, z') in Obs, not 'Z uninformative about X'.")
    # exhaustive: every correct-run support on 2 states x 2 indicator values in which Z is
    # independent of X (product support), every valid-to-valid corruption, every post-fault z'
    n_cases = n_detect = 0
    for zs in ({0}, {1}, {0, 1}):
        obs2 = {(x, z) for x in "ab" for z in zs}
        for (x, z) in obs2:
            for zp in (0, 1):
                y = "b" if x == "a" else "a"
                n_cases += 1
                det = (y, zp) not in obs2
                check(det == (zp not in zs), "V1: detectable iff the fault moves Z outside its correct support")
                n_detect += det
    print(f"   exhaustive (product supports, 2 states x 2 indicator values): {n_cases} corruptions, {n_detect} detectable,")
    print("   each exactly when the fault moves Z outside the values it takes in correct runs")


# ---------------------------------------------------------------- V2
def max_independent_set(nv, adj):
    best = 0
    order = list(range(nv))

    def rec(cands, size):
        nonlocal best
        if size + len(cands) <= best:
            return
        if not cands:
            best = max(best, size)
            return
        v = cands[0]
        rec([u for u in cands[1:] if u not in adj[v]], size + 1)
        rec(cands[1:], size)

    rec(order, 0)
    return best


def v2():
    print("V2. L01 Theorem 4: chi of the up-to-2-flip graph on n-bit states, by alpha and a syndrome colouring")
    expect = {2: 4, 3: 4, 4: 8, 5: 8}
    for n in range(2, 6):
        nv = 1 << n
        adj = [set(u for u in range(nv) if 1 <= bin(u ^ v).count("1") <= 2) for v in range(nv)]
        alpha = max_independent_set(nv, adj)
        lower = -(-nv // alpha)
        # syndrome colouring: n distinct nonzero columns in F_2^r give a code of min distance 3
        r = 1
        while (1 << r) - 1 < n:
            r += 1
        cols = list(range(1, 1 << r))[:n]

        def colour(x):
            s = 0
            for j in range(n):
                if x >> j & 1:
                    s ^= cols[j]
            return s

        proper = all(colour(u) != colour(v) for v in range(nv) for u in adj[v])
        upper = 1 << r
        check(proper, f"V2: syndrome colouring not proper for n={n}")
        chi = lower if lower == upper else None
        check(chi == expect[n], f"V2: n={n} chi bounds {lower}..{upper}, expected {expect[n]}")
        print(f"   n={n}: alpha={alpha} so chi >= {lower}; syndrome colouring with {upper} colours is proper; chi = {chi}")


# ---------------------------------------------------------------- V3, V4
def events(k, q):
    return [("st", w, v) for w in range(k) for v in range(q)] + [("ld", w) for w in range(k)] + [("trap",)]


def traces(k, q, T):
    ev = events(k, q)
    for n in range(T + 1):
        yield from product(ev, repeat=n)


def mem(tr, m0):
    m = list(m0)
    for e in tr:
        if e[0] == "st":
            m[e[1]] = e[2]
    return tuple(m)


def nonempty_subsets(xs):
    xs = list(xs)
    for r in range(1, len(xs) + 1):
        for c in combinations(xs, r):
            yield frozenset(c)


def held_E(acq, tr):
    for w, a in enumerate(acq):
        if a is None:
            continue
        last = None
        for e in tr:
            if e[0] == "st" and e[1] == w:
                last = e[2]
        if last is not None and last in a:
            return True
    return False


def class_E(k, q):
    return list(product([None] + list(nonempty_subsets(range(q))), repeat=k))


def class_S(k, q, m0):
    # every Boolean function of memory that is false at m0 (L = all words)
    cells = [c for c in product(range(q), repeat=k) if c != tuple(m0)]
    return list(nonempty_subsets(cells))


def v3_v4(k=2, q=3, T=4):
    m0 = (0,) * k
    trs = list(traces(k, q, T))
    CE = class_E(k, q)
    CS = class_S(k, q, m0)
    print(f"V3. L20: wp1's interface, k={k} words, q={q} values, traces up to length {T} ({len(trs)} traces)")
    print(f"    {len(CE)} event-form conventions; {len(CS)} state-form conventions (all functions of memory false at m0)")
    heldE = {tr: any(held_E(a, tr) for a in CE) for tr in trs}
    heldS = {tr: mem(tr, m0) != m0 for tr in trs}   # some H in CS contains mem(tr) iff mem(tr) != m0
    # sanity: the state-form shortcut equals the enumeration on a sample
    for tr in trs[:400]:
        check(heldS[tr] == any(mem(tr, m0) in H for H in CS), "V3: state-form shortcut")

    def pstar(view, heldmap):
        groups = {}
        for tr in trs:
            groups.setdefault(view(tr), []).append(tr)
        return {v: not any(heldmap[t] for t in ts) for v, ts in groups.items()}

    trap_seq = lambda tr: tuple(i for i, e in enumerate(tr) if e[0] == "trap")  # positions reveal the count
    trap_only = lambda tr: sum(1 for e in tr if e[0] == "trap")                 # trap history, no count
    v_nocount = lambda tr: (mem(tr, m0), trap_only(tr))
    v_count = lambda tr: (mem(tr, m0), trap_only(tr), len(tr))
    inner = [tr for tr in trs if len(tr) <= T - 1]   # views of these admit an inserted store within the bound
    pE_nc = pstar(v_nocount, heldE)
    cleared = [tr for tr in inner if pE_nc[v_nocount(tr)]]
    check(not cleared, "V3: event form without a count should clear nothing below the bound")
    print(f"   event form, view = (final memory, trap history), no instruction count: P* clears {len(cleared)} of the")
    print(f"   {len(inner)} traces shorter than the bound, i.e. P* is the constant MAYBE: wp1's literal wording holds here")
    pE_c = pstar(v_count, heldE)
    cl_c = [tr for tr in inner if pE_c[v_count(tr)]]
    check(all(all(e[0] == "trap" for e in tr) for tr in cl_c) and len(cl_c) == T,
          "V3: with a count, only all-trap runs should be cleared")
    print(f"   event form, same view plus an instruction count: P* clears {len(cl_c)} traces, all of them all-trap runs")
    pS_nc = pstar(v_nocount, heldS)
    cl_s = [tr for tr in inner if pS_nc[v_nocount(tr)]]
    check(cl_s and all(mem(tr, m0) == m0 for tr in cl_s), "V3: state form should clear exactly memory = m0 views")
    check(len(cl_s) == sum(1 for tr in inner if mem(tr, m0) == m0), "V3: state form clears all memory = m0 views")
    print(f"   state form, view = (final memory, trap history): P* clears {len(cl_s)} traces, exactly those ending at m0")

    print("V4. L20 / Cor. 6.2: union of event and state classes, full view")
    union = {tr: heldE[tr] or heldS[tr] for tr in trs}
    clr = [tr for tr in trs if not union[tr]]
    check(all(not any(e[0] == "st" for e in tr) for tr in clr), "V4: union class clears a store-carrying run")
    restoring = [tr for tr in trs if any(e[0] == "st" for e in tr) and mem(tr, m0) == m0]
    check(restoring and all(union[tr] for tr in restoring), "V4: a restoring store should not be cleared")
    print(f"   P* clears {len(clr)} traces, all store-free; none of the {len(restoring)} store-carrying runs that end at m0")


# ---------------------------------------------------------------- V5
def v5():
    print("V5. L24 Theorem 6, (D) only on the hazardous fiber, arbitrary non-hazardous part")
    A, B = 2, 2   # observation values, claim values
    cells3 = [(n, h, c) for n in range(A) for h in (0, 1) for c in range(B)]
    cells2 = [(n, c) for n in range(A) for c in range(B)]
    rules = list(product((0, 1), repeat=len(cells2)))
    n_rel = n_D = beat_without_D = 0
    for mask in range(1, 1 << len(cells3)):
        R = {cells3[i] for i in range(len(cells3)) if mask >> i & 1}
        n_rel += 1
        D = all((n, 1, cp) in R for (n, h, c) in R if h == 1 for cp in range(B))
        real_n = {n for (n, _, _) in R}
        cert = {n: all(h == 0 for (m, h, _) in R if m == n) for n in real_n}
        for V in rules:
            Vd = dict(zip(cells2, V))
            sound = all(Vd[(n, c)] == 0 for (n, h, c) in R if h == 1)
            pred = all(Vd[(n, c)] == 0 for n in real_n if not cert[n] for c in range(B))
            if D:
                check(sound == pred, f"V5: Theorem 6 iff fails R={sorted(R)} V={V}")
            elif sound and not pred:
                beat_without_D += 1
        n_D += D
    check(beat_without_D > 0, "V5: without (D) some sound rule should beat V_bot")
    print(f"   {n_rel} relations on 2 x 2 x 2 states, {n_D} satisfy (D); Theorem 6's iff holds on all of them for all 16 rules;")
    print(f"   on relations violating (D), {beat_without_D} (relation, sound rule) pairs grant where n alone does not certify")


# ---------------------------------------------------------------- V6
def v6():
    print("V6. L24 G4 by enumeration, and the stale-claim case under F")
    for b in range(1, 7):
        encs = list(range(1 << (1 + b)))
        absent, present = 0b0, (1 << (1 + b)) - 1   # any two distinct valid encodings
        others = [e for e in encs if e != present]
        accepted = sum(1 for e in others if e == absent)
        p = Fraction(accepted, len(others))
        check(p == Fraction(1, (1 << (1 + b)) - 1), f"V6: b={b}")
    print("   b = 1..6: uniform corruption of a PRESENT claim is accepted as ABSENT with probability exactly 1/(2^(1+b)-1)")
    # Stale claim (a statement, not a computation; the proof file tags it [reasoned]): honest code
    # stores the lock word, then updates the claim; a fault between the two steps leaves hazard = 1
    # with an uncorrupted, correctly encoded ABSENT claim, which every check of the encoding accepts.
    # V7 below computes the reachable states of that two-step primitive.
    print("   [reasoned, see V7] a fault between the lock store and the claim update leaves hazard = 1 and a valid")
    print("   ABSENT encoding, accepted for every b; 1/(2^(1+b)-1) covers corruption of the claim only")


# ---------------------------------------------------------------- V7
def v7():
    print("V7. L24 sealed sole writer: c = h_s needs entry-point-only, atomic execution of the primitive")
    # primitive: step 1 sets the lock (h_s = 1), step 2 sets the counter (c = 1). Release reverses.
    def reachable(entry_anywhere, fault_between):
        states = {(0, 0)}   # (h_s, c)
        frontier = [(0, 0)]
        while frontier:
            hs, c = frontier.pop()
            nxt = set()
            # full primitive calls (atomic w.r.t. the decision)
            nxt.add((1, 1))
            nxt.add((0, 0))
            if entry_anywhere:      # M-k jumps into the primitive: step 1 alone, or step 2 alone
                nxt |= {(1, c), (hs, 1), (0, c), (hs, 0)}
            if fault_between:       # F: the trap lands between step 1 and step 2
                nxt |= {(1, c), (0, c)}
            for s in nxt:
                if s not in states:
                    states.add(s)
                    frontier.append(s)
        return states

    for label, ea, fb in (("entry point only, atomic", False, False),
                          ("M-k enters past the counter update", True, False),
                          ("F: fault between lock and counter", False, True)):
        R = reachable(ea, fb)
        # a sound rule that reads only c may grant at c iff no reachable state has h_s = 1 with that c
        grantable = [c for c in (0, 1) if not any(hs == 1 and cc == c for (hs, cc) in R)]
        print(f"   {label}: reachable (h_s, c) = {sorted(R)}; claim values a sound rule may grant on: {grantable}")
        if not ea and not fb:
            check(grantable == [0], "V7: atomic sealed counter should ground a grant for h_s")
        else:
            check(grantable == [], "V7: non-atomic sealed counter should ground no grant")


# ---------------------------------------------------------------- V8
def v8():
    print("V8. Proposed register entries against schema.json")
    here = os.path.dirname(os.path.abspath(__file__))
    md = open(os.path.join(here, "..", "2026-11-30-formal-wp1-proofs-L01-L20-L24.md"), encoding="utf-8").read()
    schema = json.load(open(os.path.join(here, "..", "..", "schema.json"), encoding="utf-8"))
    item = schema["properties"]["entries"]["items"]
    props, req = item["properties"], item["required"]
    blocks = re.findall(r"```json\n(.*?)\n```", md, flags=re.S)
    check(len(blocks) == 3, "V8: expected three JSON blocks")
    for blk in blocks:
        e = json.loads(blk)
        ok = (all(k in e for k in req) and all(k in props for k in e)
              and re.fullmatch(props["id"]["pattern"], e["id"]) is not None
              and e["category"] in props["category"]["enum"] and e["status"] in props["status"]["enum"]
              and all(isinstance(x, str) for x in e.get("evidence", [])))
        check(ok, f"V8: {e.get('id')} fails the schema")
        print(f"   {e['id']}: valid ({e['category']}, {e['status']})")


if __name__ == "__main__":
    v1()
    v2()
    v3_v4()
    v5()
    v6()
    v7()
    v8()
    print("ALL CHECKS PASSED" if not FAIL else f"{len(FAIL)} CHECK(S) FAILED")
    raise SystemExit(1 if FAIL else 0)
