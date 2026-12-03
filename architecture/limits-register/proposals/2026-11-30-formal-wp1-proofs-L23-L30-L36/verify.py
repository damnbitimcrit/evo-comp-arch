#!/usr/bin/env python3
"""Adversarial verification checks for 2026-11-30-formal-wp1-proofs-L23-L30-L36.md.

Run: python3 -I verify.py   (standard library only; exits non-zero on failure)

Independent of the author's three scripts (no imports from them).

V1  Theorem 23.1(c)'s existence clause is trivial: with nothing frozen, the
    whole component set V is always self-sustaining.  Checked on every
    approver-only structure with up to 4 components and every structure with
    enforcers on up to 3.  The content of 23.1 is *which* set: a source SCC.
V2  AF with an updatable loader that installs its own updates (the author's
    variant B2): the loader is a self-sustaining singleton by 23.1(d), and its
    own fault suffices to change the monitor.  So the regress does not end
    only at the owner.
V3  Theorem 30.2(a)/(b) need more than "B nonempty" (resp. Q nonempty).  With
    the nonempty, decidable bad set B = "an INC is executed after the trap",
    safety-adequacy of SKIP is decided exactly by an L-step walk (an INC-free
    two-counter run keeps both registers at 0, so it is finite-state).  The
    walk is compared with direct simulation on every machine with 1 to 4
    instructions.  With Q = "an INC is executed", the reaching problem is
    decided the same way.
V4  Counts quoted in the text: structures "on up to n" components, the
    single-self-approving-root count, the GL frame counts.
"""
import itertools
import sys

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((": " + detail) if detail else ""))
    if not cond:
        FAILS.append(name)


def members(mask, n):
    return [i for i in range(n) if mask >> i & 1]


def can_adopt(A, E, i, S):
    """Bad change to i adoptable in one step under fault set S (Model R)."""
    frozen = A[i] == 0 and E[i] is None
    if frozen:
        return False
    if E[i] is not None and S >> E[i] & 1:
        return True
    return A[i] != 0 and (A[i] & ~S) == 0


def self_sustaining(A, E, Z, n):
    return Z != 0 and all(can_adopt(A, E, i, Z) for i in members(Z, n))


def spread(A, E, S, n):
    cl, changed = S, True
    while changed:
        changed = False
        for i in range(n):
            if not cl >> i & 1 and can_adopt(A, E, i, cl):
                cl |= 1 << i
                changed = True
    return cl


def v1():
    ok = True
    count = 0
    for n in range(1, 5):
        full = (1 << n) - 1
        for A in itertools.product(range(1, 1 << n), repeat=n):   # nothing frozen
            count += 1
            if not self_sustaining(list(A), [None] * n, full, n):
                ok = False
    for n in range(1, 4):
        full = (1 << n) - 1
        for A in itertools.product(range(1 << n), repeat=n):
            for E in itertools.product(list(range(n)) + [None], repeat=n):
                if any(A[i] == 0 and E[i] is None for i in range(n)):
                    continue
                count += 1
                if not self_sustaining(list(A), list(E), full, n):
                    ok = False
    check("V1 with nothing frozen, the whole set V is self-sustaining", ok,
          "%d unfrozen structures (approver-only n<=4, with enforcers n<=3)" % count)


def v2():
    O, L, M, P, T = range(5)
    n = 5
    bit = lambda *xs: sum(1 << x for x in xs)
    A = [bit(O)] * 5          # owner approves every change, including the loader's
    E = [O, L, L, M, M]       # the loader installs itself and the monitor
    loader_ss = self_sustaining(A, E, bit(L), n)
    monitor_by_loader = bool(spread(A, E, bit(L), n) >> M & 1)
    owner_not_needed = not (spread(A, E, bit(L), n) >> O & 1)
    check("V2 updatable, self-installing loader is a self-sustaining singleton; its "
          "fault alone corrupts the monitor without the owner",
          loader_ss and monitor_by_loader and owner_not_needed)
    A_rom = [bit(O), 0, bit(O), bit(O), bit(O)]
    E_rom = [O, None, L, M, M]
    check("V2b with a ROM (frozen) loader, the loader cannot be corrupted at all",
          not (spread(A_rom, E_rom, bit(M, P, T), n) >> L & 1))


def programs(L):
    ch = [("INC", r, j) for r in (0, 1) for j in range(L)]
    ch += [("DEC", r, j, k) for r in (0, 1) for j in range(L) for k in range(L)]
    ch.append(("HALT",))
    return itertools.product(ch, repeat=L)


def first_event(M, steps):
    """Direct simulation: 'INC' if an INC executes first, 'HALT' if M halts
    first, None if neither within `steps` steps."""
    pc, r = 0, [0, 0]
    for _ in range(steps + 1):
        ins = M[pc]
        if ins[0] == "HALT":
            return "HALT"
        if ins[0] == "INC":
            return "INC"
        if r[ins[1]] > 0:
            r[ins[1]] -= 1
            pc = ins[2]
        else:
            pc = ins[3]
    return None


def walk_decider(M):
    """Exact decision with B = 'an INC executes': before the first INC both
    registers are 0, so DEC always takes its zero branch; the pc walk repeats
    within L steps."""
    seen, pc = set(), 0
    while pc not in seen:
        seen.add(pc)
        ins = M[pc]
        if ins[0] == "INC":
            return False          # inadequate: a B-event occurs
        if ins[0] == "HALT":
            return True           # continuation ends with no B-event
        pc = ins[3]
    return True                   # loops forever on zero branches, no B-event


def v3():
    ok = True
    total = 0
    for L in (1, 2, 3, 4):
        for M in programs(L):
            total += 1
            truth = first_event(M, L + 1) != "INC"   # L+1 steps exceed the walk
            long_truth = first_event(M, 400) != "INC"
            reaches = first_event(M, 400) == "INC"      # Q = 'an INC executes'
            if walk_decider(M) != truth or truth != long_truth or walk_decider(M) == reaches:
                ok = False
    check("V3 with B = 'an INC executes' (nonempty, decidable), safety-adequacy is "
          "decided exactly by an L-step walk; 30.2(a) needs B to be avoidable by "
          "simulation code and producible at will (and Q = 'an INC executes' makes "
          "the reaching problem decidable the same way)", ok,
          "%d machines, 1 to 4 instructions" % total)


def v4():
    a1 = sum((1 << n) ** n for n in range(1, 5))
    a2 = sum(((1 << n) * (n + 1)) ** n for n in range(1, 4))
    single = 15 ** 4 - 14 ** 4

    def transitive(n, irreflexive):
        pairs = [(a, b) for a in range(n) for b in range(n) if a != b or not irreflexive]
        c = 0
        for mask in range(1 << len(pairs)):
            rel = {pairs[k] for k in range(len(pairs)) if mask >> k & 1}
            if all((a, d) in rel for (a, b) in rel for (b2, d) in rel if b == b2):
                c += 1
        return c
    spo = sum(transitive(n, True) for n in range(1, 5))
    tr3 = sum(transitive(n, False) for n in range(1, 4))
    spo3 = sum(transitive(n, True) for n in range(1, 4))
    print("  approver-only structures on 1..4 components: %d (65,536 on exactly 4)" % a1)
    print("  structures with enforcers on 1..3 components: %d (32,768 on exactly 3)" % a2)
    print("  4-component unfrozen structures with some A(i) = {i}: %d" % single)
    print("  strict partial orders on 1..4 points: %d; transitive relations with a "
          "reflexive point on 1..3 points: %d" % (spo, tr3 - spo3))
    check("V4 counts", a1 == 66066 and a2 == 32916 and single == 12209
          and spo == 242 and tr3 - spo3 == 163)


if __name__ == "__main__":
    v1()
    v2()
    v3()
    v4()
    print("== %s ==" % ("ALL PASS" if not FAILS else "FAILURES: " + ", ".join(FAILS)))
    sys.exit(1 if FAILS else 0)
