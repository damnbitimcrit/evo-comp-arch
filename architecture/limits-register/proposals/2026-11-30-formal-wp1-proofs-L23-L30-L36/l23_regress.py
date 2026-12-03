#!/usr/bin/env python3
"""Executable checks for WP1-L23 (authorization regress).

Run: python3 -I l23_regress.py   (standard library only; exits non-zero on failure)

Part A  Theorem 23.1 (regress), exhaustive over approval structures.
        A structure on components V = {0..n-1} gives each target i an approver
        set A[i] (a subset of V; empty means frozen: no change is possible) and,
        in part A2, an enforcer e[i] (the component that executes the change).
        Fault semantics: a faulty approver approves anything, a sound one never
        approves a bad change; a faulty enforcer executes any change, bypassing
        the approvers; a sound enforcer executes a change only if every approver
        approved it.
Part B  The authorization framework (AF sections 3.5 and 3.6, independence level I3) as such a structure,
        and the variant L23 rules out (the monitor approves and enforces its own
        changes).
Part C  Theorem 23.2's modal shadow in the provability logic GL, checked on all
        finite strict partial orders with up to 4 worlds (GL is sound and
        complete for finite transitive irreflexive frames: SEP, Provability
        Logic, sections 3.1-3.2), plus the frame-correspondence negative side.
"""
import itertools
import sys

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((": " + detail) if detail else ""))
    if not cond:
        FAILS.append(name)


def bits(mask, n):
    return [i for i in range(n) if mask >> i & 1]


# ----------------------------------------------------------------------------
# Part A
# ----------------------------------------------------------------------------

def preds(n, A, E):
    """Edges j -> i when j can take part in changing i (approver or enforcer)."""
    P = []
    for i in range(n):
        m = A[i]
        if E is not None and E[i] is not None:
            m |= 1 << E[i]
        P.append(m)
    return P


def reach(n, P):
    # R[j] = set of nodes reachable from j (reflexive), as a bitmask
    succ = [0] * n
    for i in range(n):
        for j in bits(P[i], n):
            succ[j] |= 1 << i
    R = []
    for s in range(n):
        seen, stack = 1 << s, [s]
        while stack:
            u = stack.pop()
            for v in bits(succ[u], n):
                if not seen >> v & 1:
                    seen |= 1 << v
                    stack.append(v)
        R.append(seen)
    return R


def sccs(n, R):
    comp, out = [None] * n, []
    for i in range(n):
        if comp[i] is None:
            c = 0
            for j in range(n):
                if R[i] >> j & 1 and R[j] >> i & 1:
                    c |= 1 << j
            for j in bits(c, n):
                comp[j] = c
            out.append(c)
    return out


def source_sccs(n, P, comps):
    # no edge from outside C into C
    return [C for C in comps if all((P[i] & ~C) == 0 for i in bits(C, n))]


def closed(n, P, Z):
    return Z != 0 and all((P[i] & ~Z) == 0 for i in bits(Z, n))


def adoptable_bruteforce(n, A, E, i, S):
    """Is a bad change to i adoptable under fault set S?  Enumerates every
    behaviour of the faulty parties instead of using the closed form."""
    if A[i] == 0 and (E is None or E[i] is None):
        return False  # frozen
    faulty_appr = [j for j in bits(A[i], n) if S >> j & 1]
    enf_faulty = E is not None and E[i] is not None and (S >> E[i] & 1)
    for votes in itertools.product([0, 1], repeat=len(faulty_appr)):
        if enf_faulty:
            return True  # a faulty enforcer executes regardless of votes
        approved = all(
            (S >> j & 1) and votes[faulty_appr.index(j)] for j in bits(A[i], n)
        )
        if A[i] != 0 and approved:
            return True
    return False


def closure(n, A, E, S):
    cl = S
    changed = True
    while changed:
        changed = False
        for i in range(n):
            if cl >> i & 1:
                continue
            frozen = A[i] == 0 and (E is None or E[i] is None)
            if frozen:
                continue
            by_enf = E is not None and E[i] is not None and (cl >> E[i] & 1)
            by_appr = A[i] != 0 and (A[i] & ~cl) == 0
            if by_enf or by_appr:
                cl |= 1 << i
                changed = True
    return cl


def defeats(n, A, E, i, S):
    """S is in D(i): under fault set S a bad change to i can be adopted in one
    step (closed form, checked against adoptable_bruteforce in part A)."""
    if A[i] == 0 and (E is None or E[i] is None):
        return False
    return bool((E is not None and E[i] is not None and S >> E[i] & 1)
                or (A[i] != 0 and (A[i] & ~S) == 0))


def self_sustaining(n, A, E, S):
    return S != 0 and all(defeats(n, A, E, i, S) for i in bits(S, n))


def minimal_corrupting_sets(n, A, E, i):
    """Minimal initial fault sets from which a bad change to i is eventually
    adoptable, allowing corruption to spread (closure)."""
    full = (1 << n) - 1
    sets = [S for S in range(1, full + 1) if defeats(n, A, E, i, closure(n, A, E, S))]
    return [S for S in sets if not any(T != S and (T & ~S) == 0 for T in sets)]


def part_a():
    print("== Part A: Theorem 23.1, exhaustive over approval structures ==")
    # A1: approvers only (conjunction), n <= 4
    for n in range(1, 5):
        full = (1 << n) - 1
        n_struct = n_nofrozen = n_selfroot = 0
        bad = []
        for A in itertools.product(range(1 << n), repeat=n):
            n_struct += 1
            P = preds(n, list(A), None)
            R = reach(n, P)
            comps = sccs(n, R)
            srcs = source_sccs(n, P, comps)
            # (i) minimal nonempty closed sets == source SCCs
            closed_sets = [Z for Z in range(1, full + 1) if closed(n, P, Z)]
            minimal = [Z for Z in closed_sets
                       if not any(W != Z and (W & ~Z) == 0 for W in closed_sets)]
            if sorted(minimal) != sorted(srcs):
                bad.append(("minimal!=source", A))
            # (iii) single-step adoptability closed form vs brute force
            for i in range(n):
                for S in range(full + 1):
                    cf = A[i] != 0 and (A[i] & ~S) == 0
                    if cf != adoptable_bruteforce(n, A, None, i, S):
                        bad.append(("adopt", A, i, S))
            # (ii) no frozen component -> every source SCC is self-approving,
            #      cannot be reached from outside, and every node lies
            #      downstream of some source SCC
            if all(a != 0 for a in A):
                n_nofrozen += 1
                if not srcs:
                    bad.append(("no source", A))
                ss = [Z for Z in range(1, full + 1) if self_sustaining(n, list(A), None, Z)]
                ss_min = [Z for Z in ss if not any(W != Z and (W & ~Z) == 0 for W in ss)]
                if sorted(ss_min) != sorted(srcs):
                    bad.append(("min self-sustaining != source", A))
                for Z in srcs:
                    members = bits(Z, n)
                    if not all(A[i] != 0 and (A[i] & ~Z) == 0 for i in members):
                        bad.append(("not self-approving", A, Z))
                    # contains a cycle: size >= 2, or a self-loop
                    if len(members) == 1 and not (A[members[0]] >> members[0] & 1):
                        bad.append(("no cycle", A, Z))
                    # joint fault of Z corrupts every member of Z
                    if (closure(n, A, None, Z) & Z) != Z:
                        bad.append(("Z not self-corruptible", A, Z))
                    # (iv) Z cannot be corrupted unless one of its members is
                    #      initially faulty
                    for S in range(full + 1):
                        if S & Z == 0 and closure(n, A, None, S) & Z:
                            bad.append(("Z reached from outside", A, Z, S))
                down = 0
                for Z in srcs:
                    for i in bits(Z, n):
                        down |= R[i]
                if down != full:
                    bad.append(("not downstream", A))
                if any(len(bits(Z, n)) == 1 for Z in srcs):
                    n_selfroot += 1
        check("A1 n=%d" % n, not bad,
              "%d structures, %d without a frozen component, %d of those with a "
              "single self-approving root; violations %d"
              % (n_struct, n_nofrozen, n_selfroot, len(bad)))
    # A2: approvers plus an enforcer per target, n <= 3
    for n in range(1, 4):
        full = (1 << n) - 1
        bad = []
        count = 0
        for A in itertools.product(range(1 << n), repeat=n):
            for E in itertools.product(list(range(n)) + [None], repeat=n):
                count += 1
                P = preds(n, list(A), list(E))
                R = reach(n, P)
                srcs = source_sccs(n, P, sccs(n, R))
                for i in range(n):
                    for S in range(full + 1):
                        frozen = A[i] == 0 and E[i] is None
                        cf = (not frozen) and (
                            (E[i] is not None and S >> E[i] & 1)
                            or (A[i] != 0 and (A[i] & ~S) == 0))
                        if bool(cf) != adoptable_bruteforce(n, A, E, i, S):
                            bad.append(("adopt", A, E, i, S))
                nofrozen = all(not (A[i] == 0 and E[i] is None) for i in range(n))
                # (d) a component that enforces its own changes is a
                #     self-sustaining singleton whatever its approvers are
                for i in range(n):
                    if E[i] == i and not self_sustaining(n, list(A), list(E), 1 << i):
                        bad.append(("self-enforcer", A, E, i))
                # (f) every source SCC is a frozen singleton or self-sustaining,
                #     and every component is downstream of a source SCC
                down = 0
                for Z in srcs:
                    mem = bits(Z, n)
                    frozen_single = len(mem) == 1 and A[mem[0]] == 0 and E[mem[0]] is None
                    if not (frozen_single or self_sustaining(n, list(A), list(E), Z)):
                        bad.append(("source neither frozen nor self-sustaining", A, E, Z))
                    for i in mem:
                        down |= R[i]
                if down != full:
                    bad.append(("not downstream", A, E))
                if nofrozen:
                    for Z in srcs:
                        if (closure(n, A, E, Z) & Z) != Z:
                            bad.append(("Z", A, E, Z))
                        for S in range(full + 1):
                            if S & Z == 0 and closure(n, A, E, S) & Z:
                                bad.append(("reach", A, E, Z, S))
        check("A2 n=%d (with enforcers)" % n, not bad,
              "%d structures; violations %d" % (count, len(bad)))


# ----------------------------------------------------------------------------
# Part B: the authorization framework as an approval structure
# ----------------------------------------------------------------------------



def part_b():
    print("== Part B: AF's structure (sections 3.5 and 3.6, level I3) ==")
    names = ["owner", "loader", "monitor", "policy", "tier1"]
    O, L, M, P, T = range(5)
    n = 5

    def show(A, E, label):
        Pd = preds(n, A, E)
        srcs = source_sccs(n, Pd, sccs(n, reach(n, Pd)))
        print("  %s: roots (source SCCs) = %s" % (
            label, [[names[i] for i in bits(Z, n)] for Z in srcs]))
        for tgt in (M, P, T):
            ms = minimal_corrupting_sets(n, A, E, tgt)
            print("    %-8s corrupted by any of %s" % (
                names[tgt], [[names[i] for i in bits(S, n)] for S in ms]))
        return srcs

    def m(*xs):
        r = 0
        for x in xs:
            r |= 1 << x
        return r

    # AF as specified: the owner signs policy and weight swaps; the monitor
    # verifies and installs them (it is their enforcer); the monitor's code
    # changes only through a higher-authority path, modelled as a loader that
    # checks the owner's signature.  The loader is ROM (frozen) in variant 1
    # and owner-updatable, self-installed, in variant 2.  The owner rotates
    # its own key.
    A1 = [m(O), 0, m(O), m(O), m(O)]
    E1 = [O, None, L, M, M]
    s1 = show(A1, E1, "AF, ROM loader")
    check("B1 AF with ROM loader: roots are the owner and the frozen loader",
          sorted(s1) == sorted([m(O), m(L)]))
    A2 = [m(O), m(O), m(O), m(O), m(O)]
    E2 = [O, L, L, M, M]
    s2 = show(A2, E2, "AF, updatable loader")
    check("B2 AF with updatable loader: the owner is the only root",
          s2 == [m(O)])
    check("B3 a faulty monitor alone can replace the policy (it enforces it)",
          m(M) in minimal_corrupting_sets(n, A2, E2, P))
    # The case L23 rules out: the monitor approves and installs its own code
    # and policy, no outside authority.
    A3 = [m(O), m(O), m(M), m(M), m(O)]
    E3 = [O, L, M, M, M]
    s3 = show(A3, E3, "monitor self-authorizing")
    check("B4 self-authorizing monitor is a self-approving root of its own",
          m(M) in s3 and A3[M] == m(M))
    check("B5 its own fault suffices to change it arbitrarily",
          minimal_corrupting_sets(n, A3, E3, M) == [m(M)] and self_sustaining(n, A3, E3, m(M)))
    # Owner approval with the monitor as enforcer of its own update does not
    # remove the monitor as a single point: it bypasses the owner when faulty.
    A4 = [m(O), m(O), m(O), m(O), m(O)]
    E4 = [O, L, M, M, M]
    show(A4, E4, "owner-approved, monitor-installed")
    check("B6 owner approval is bypassed when the monitor enforces its own update",
          m(M) in minimal_corrupting_sets(n, A4, E4, M) and self_sustaining(n, A4, E4, m(M))
          and m(M) not in source_sccs(n, preds(n, A4, E4), sccs(n, reach(n, preds(n, A4, E4)))))
    check("B7 with the loader as enforcer (AF level I3), the monitor alone cannot change itself",
          not self_sustaining(n, A2, E2, m(M)) and m(M) not in minimal_corrupting_sets(n, A2, E2, M))


# ----------------------------------------------------------------------------
# Part C: GL on finite frames
# ----------------------------------------------------------------------------

BOT = ("bot",)


def Var(p):
    return ("var", p)


def Imp(a, b):
    return ("imp", a, b)


def Not(a):
    return Imp(a, BOT)


def And(a, b):
    return Not(Imp(a, Not(b)))


def Box(a):
    return ("box", a)


def ev(f, w, R, val):
    t = f[0]
    if t == "bot":
        return False
    if t == "var":
        return w in val[f[1]]
    if t == "imp":
        return (not ev(f[1], w, R, val)) or ev(f[2], w, R, val)
    if t == "box":
        return all(ev(f[1], v, R, val) for v in R[w])
    raise ValueError(t)


def relations(n, irreflexive_only):
    pairs = [(a, b) for a in range(n) for b in range(n) if (a != b or not irreflexive_only)]
    for mask in range(1 << len(pairs)):
        rel = {(pairs[k][0], pairs[k][1]) for k in range(len(pairs)) if mask >> k & 1}
        if all((a, c) in rel for (a, b) in rel for (b2, c) in rel if b == b2):
            R = {w: [v for v in range(n) if (w, v) in rel] for w in range(n)}
            yield rel, R


def valid_on(f, n, R, varnames):
    for bitsv in itertools.product(range(1 << n), repeat=len(varnames)):
        val = {p: {w for w in range(n) if bitsv[k] >> w & 1} for k, p in enumerate(varnames)}
        for w in range(n):
            if not ev(f, w, R, val):
                return False
    return True


def part_c():
    print("== Part C: GL on finite strict partial orders (n <= 4) ==")
    p, a = Var("p"), Var("a")
    lob = Imp(Box(Imp(Box(p), p)), Box(p))
    trust_and_bad = Imp(And(Box(Imp(Box(a), a)), Box(Not(a))), Box(BOT))
    refl = Imp(Box(p), p)
    con = Not(Box(BOT))
    total_frames = 0
    ok_lob = ok_tb = True
    refl_counter = con_counter = None
    for n in range(1, 5):
        for rel, R in relations(n, True):
            total_frames += 1
            ok_lob &= valid_on(lob, n, R, ["p"])
            ok_tb &= valid_on(trust_and_bad, n, R, ["a"])
            if refl_counter is None and not valid_on(refl, n, R, ["p"]):
                refl_counter = (n, sorted(rel))
            if con_counter is None and not valid_on(con, n, R, []):
                con_counter = (n, sorted(rel))
    check("C1 Loeb axiom [](([]p)->p)->[]p valid on all %d frames" % total_frames, ok_lob)
    check("C2 [](([]a)->a) & []~a -> []bot valid on all frames "
          "(self-trust plus a provably bad action proves own inconsistency)", ok_tb)
    check("C3 reflection []p->p refuted on a finite GL frame", refl_counter is not None,
          "countermodel frame %s" % (refl_counter,))
    check("C4 consistency ~[]bot refuted on a finite GL frame", con_counter is not None,
          "countermodel frame %s (by Solovay's theorem: PA does not prove Con(PA))" % (con_counter,))
    # Frame correspondence, negative side: every finite transitive frame that
    # is not irreflexive refutes the Loeb axiom for some valuation.
    nonirr = 0
    all_refuted = True
    for n in range(1, 4):
        for rel, R in relations(n, False):
            if any((w, w) in rel for w in range(n)):
                nonirr += 1
                if valid_on(lob, n, R, ["p"]):
                    all_refuted = False
    check("C5 Loeb axiom fails on every finite transitive frame with a reflexive "
          "world (%d frames, n <= 3)" % nonirr, all_refuted)


if __name__ == "__main__":
    part_a()
    part_b()
    part_c()
    print("== %s ==" % ("ALL PASS" if not FAILS else "FAILURES: " + ", ".join(FAILS)))
    sys.exit(1 if FAILS else 0)
