#!/usr/bin/env python3
"""Executable checks for WP1-L36 (checker equivalence).

Run: python3 -I l36_checker_equivalence.py   (standard library only; exits non-zero on failure)

Part A  Theorem 36.1(c): clocked checkers.  For a two-counter machine M, the
        checker D_M accepts x iff M halts within |x| steps.  D_M is total and
        runs at most |x| steps.  D_M is equivalent to the reject-all checker iff
        M never halts; if M halts after t steps, the shortest input on which
        the two disagree has length exactly t.  Checked on every machine with
        at most 4 instructions.
Part B  Theorem 36.2: a finite input domain is not enough without totality.
        On the one-input domain, C_M accepts iff M halts.  Exhaustive
        comparison with a step budget b is wrong for every M halting after b.
Part C  Theorem 36.3: deterministic finite automata over {0,1}.  Equivalence is
        decidable by the product construction, and two inequivalent DFAs with
        m and n states differ on a string of length at most m + n - 2.
        Checked over every language recognised with at most 3 states, and the
        product decision cross-checked by brute force on all pairs of DFAs
        with at most 2 states.  Tightness is reported.
Part D  Arithmetic for the input domains in EP's test T1.
"""
import itertools
import sys
from collections import deque

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((": " + detail) if detail else ""))
    if not cond:
        FAILS.append(name)


# --------------------------------------------------------------------------
# Two-counter machines (same encoding as l30_repair_adequacy.py)
# --------------------------------------------------------------------------

def programs(L):
    choices = []
    for r in (0, 1):
        for j in range(L):
            choices.append(("INC", r, j))
    for r in (0, 1):
        for j in range(L):
            for k in range(L):
                choices.append(("DEC", r, j, k))
    choices.append(("HALT",))
    return itertools.product(choices, repeat=L)


def classify(prog, B=400):
    """('halt', t) or ('loop', None), with certificates; ('unknown', None)."""
    reach, stack = {0}, [0]
    while stack:
        u = stack.pop()
        ins = prog[u]
        nxt = () if ins[0] == "HALT" else ((ins[2],) if ins[0] == "INC" else (ins[2], ins[3]))
        for v in nxt:
            if v not in reach:
                reach.add(v)
                stack.append(v)
    if not any(prog[u][0] == "HALT" for u in reach):
        return ("loop", None)
    pc, r = 0, [0, 0]
    seen, hist, ztaken, by_pc = set(), [], [], {}
    for step in range(B + 1):
        ins = prog[pc]
        if ins[0] == "HALT":
            return ("halt", step)
        cfg = (pc, r[0], r[1])
        if cfg in seen:
            return ("loop", None)
        for s in by_pc.get(pc, ()):
            x0, x1 = hist[s][1], hist[s][2]
            if x0 <= r[0] and x1 <= r[1]:
                grown = {i for i, (a, b) in enumerate(((x0, r[0]), (x1, r[1]))) if b > a}
                if not any(ztaken[u] in grown for u in range(s, step)):
                    return ("loop", None)
        seen.add(cfg)
        by_pc.setdefault(pc, []).append(step)
        hist.append(cfg)
        if ins[0] == "INC":
            r[ins[1]] += 1
            pc = ins[2]
            ztaken.append(None)
        elif r[ins[1]] > 0:
            r[ins[1]] -= 1
            pc = ins[2]
            ztaken.append(None)
        else:
            pc = ins[3]
            ztaken.append(ins[1])
    return ("unknown", None)


def halts_within(prog, s):
    """Plain simulator, independent of classify(): does M halt within s steps?"""
    pc, r = 0, [0, 0]
    for _ in range(s + 1):
        ins = prog[pc]
        if ins[0] == "HALT":
            return True
        if ins[0] == "INC":
            r[ins[1]] += 1
            pc = ins[2]
        elif r[ins[1]] > 0:
            r[ins[1]] -= 1
            pc = ins[2]
        else:
            pc = ins[3]
    return False


def D(prog, x):
    """The clocked checker D_M: total, at most |x| simulation steps."""
    return halts_within(prog, len(x))


def REJECT_ALL(x):
    return False


def part_a():
    print("== Part A: clocked checkers against the reject-all checker ==")
    MAXLEN = 12
    ok = True
    n = 0
    unknown = 0
    by_t = {}
    for L in (1, 2, 3, 4):
        for M in programs(L):
            n += 1
            kind, t = classify(M)
            if kind == "unknown":
                unknown += 1
                continue
            # D_M depends only on |x|; test one input per length (all-zero
            # strings) and, for lengths <= 3, every binary string
            first = None
            for ln in range(MAXLEN + 1):
                xs = (itertools.product("01", repeat=ln) if ln <= 3 else [("0",) * ln])
                for x in xs:
                    if D(M, x) != REJECT_ALL(x):
                        first = ln
                        break
                if first is not None:
                    break
            if kind == "halt":
                by_t[t] = by_t.get(t, 0) + 1
                if first != t:
                    ok = False
            else:
                if first is not None:
                    ok = False
    check("A1 D_M differs from reject-all first at input length t (M halts at t), "
          "and nowhere up to length %d when M provably never halts" % MAXLEN, ok,
          "%d machines (1 to 4 instructions), %d uncertified" % (n, unknown))
    print("  inequivalent pairs (D_M, reject-all) by length of the shortest "
          "distinguishing input: " + ", ".join("%d: %d" % (t, by_t[t]) for t in sorted(by_t)))
    for k in range(1, max(by_t) + 1):
        missed = sum(c for t, c in by_t.items() if t >= k)
        print("  a test suite of every input shorter than %d misses %d inequivalent pairs" % (k, missed))
    check("A2 every inequivalent pair is refuted by some finite input (differential "
          "testing refutes; it never confirms the equivalent ones)", unknown == 0 and ok)
    return by_t


def part_b(by_t):
    print("== Part B: finite domain {eps} without totality ==")
    tmax = max(by_t)
    ok = True
    for b in range(0, tmax + 1):
        wrong = 0
        for L in (1, 2, 3, 4):
            for M in programs(L):
                kind, t = classify(M)
                truth_equiv = (kind == "loop")       # C_M rejects eps iff M never halts
                verdict_equiv = not halts_within(M, b)
                if truth_equiv != verdict_equiv:
                    wrong += 1
                    if not (kind == "halt" and t > b):
                        ok = False
        print("  step budget %d: %d wrong verdicts" % (b, wrong))
    check("B1 a budgeted exhaustive comparison errs exactly on machines halting "
          "after the budget", ok)


# --------------------------------------------------------------------------
# DFAs over {0, 1}
# --------------------------------------------------------------------------

def all_dfas(k):
    for delta in itertools.product(range(k), repeat=2 * k):
        for acc in range(1 << k):
            yield (k, delta, acc)


def accepts(d, w):
    k, delta, acc = d
    q = 0
    for a in w:
        q = delta[2 * q + a]
    return bool(acc >> q & 1)


def minimize(d):
    k, delta, acc = d
    reach, stack = {0}, [0]
    while stack:
        q = stack.pop()
        for a in (0, 1):
            v = delta[2 * q + a]
            if v not in reach:
                reach.add(v)
                stack.append(v)
    states = sorted(reach)
    block = {q: (acc >> q & 1) for q in states}
    while True:
        sig = {q: (block[q], block[delta[2 * q]], block[delta[2 * q + 1]]) for q in states}
        ids = {}
        new = {q: ids.setdefault(sig[q], len(ids)) for q in states}
        if len(set(new.values())) == len(set(block.values())):
            break
        block = new
    # canonical numbering by BFS from the start block
    order, seen, dq = [], {block[0]}, deque([0])
    rep = {}
    for q in states:
        rep.setdefault(block[q], q)
    while dq:
        q = dq.popleft()
        order.append(block[q])
        for a in (0, 1):
            v = delta[2 * q + a]
            if block[v] not in seen:
                seen.add(block[v])
                dq.append(rep[block[v]])
    num = {b: i for i, b in enumerate(order)}
    s = len(order)
    nd = [0] * (2 * s)
    nacc = 0
    for b in order:
        q = rep[b]
        nd[2 * num[b]] = num[block[delta[2 * q]]]
        nd[2 * num[b] + 1] = num[block[delta[2 * q + 1]]]
        if acc >> q & 1:
            nacc |= 1 << num[b]
    return (s, tuple(nd), nacc)


def shortest_diff(d1, d2):
    """Product construction: length of the shortest string on which d1 and d2
    differ, or None if they are equivalent."""
    start = (0, 0)
    dist = {start: 0}
    dq = deque([start])
    while dq:
        p, q = dq.popleft()
        if bool(d1[2] >> p & 1) != bool(d2[2] >> q & 1):
            return dist[(p, q)]
        for a in (0, 1):
            nxt = (d1[1][2 * p + a], d2[1][2 * q + a])
            if nxt not in dist:
                dist[nxt] = dist[(p, q)] + 1
                dq.append(nxt)
    return None


def part_c():
    print("== Part C: DFA equivalence ==")
    langs = {}
    counts = {}
    for k in (1, 2, 3):
        c = 0
        for d in all_dfas(k):
            c += 1
            md = minimize(d)
            langs.setdefault(md, md[0])
        counts[k] = c
    by_size = {}
    for md, s in langs.items():
        by_size[s] = by_size.get(s, 0) + 1
    print("  DFAs enumerated: %s; distinct languages by minimal size: %s" % (
        counts, dict(sorted(by_size.items()))))
    L = list(langs)
    ok = True
    worst = {}
    pairs = 0
    for i in range(len(L)):
        for j in range(i + 1, len(L)):
            d1, d2 = L[i], L[j]
            dl = shortest_diff(d1, d2)
            pairs += 1
            if dl is None:
                ok = False      # distinct canonical minimal DFAs must differ
                continue
            s1, s2 = d1[0], d2[0]
            key = tuple(sorted((s1, s2)))
            worst[key] = max(worst.get(key, 0), dl)
            if dl > s1 + s2 - 2:
                ok = False
    check("C1 distinct languages (<= 3 states) differ on a string of length <= m + n - 2",
          ok, "%d language pairs" % pairs)
    tight = all(worst[k] == k[0] + k[1] - 2 for k in worst)
    print("  longest shortest-distinguishing string by (m, n): " + ", ".join(
        "%s: %d (bound %d)" % (k, worst[k], k[0] + k[1] - 2) for k in sorted(worst)))
    check("C2 the bound m + n - 2 is attained for every (m, n) with m, n <= 3", tight)
    # cross-check the product decision against brute force, all pairs <= 2 states
    small = [d for k in (1, 2) for d in all_dfas(k)]
    ok3 = True
    for d1 in small:
        for d2 in small:
            m, n = d1[0], d2[0]
            prod_equiv = shortest_diff(d1, d2) is None
            for bound in (m + n - 2, m + n + 3):
                brute = all(accepts(d1, w) == accepts(d2, w)
                            for ln in range(bound + 1)
                            for w in itertools.product((0, 1), repeat=ln))
                if brute != prod_equiv:
                    ok3 = False
    check("C3 product decision equals brute-force comparison up to length m + n - 2 "
          "(and up to m + n + 3) on all %d pairs of DFAs with <= 2 states" % (len(small) ** 2), ok3)


def part_d():
    print("== Part D: EP T1 input domains ==")
    two, four = 2 ** 16, 2 ** 32
    pairs2, pairs4 = 2 ** 32, 2 ** 64
    years = pairs4 / 1e9 / (3600 * 24 * 365.25)
    print("  replacement patterns: 2-byte %d, 4-byte %d" % (two, four))
    print("  equal-length (fault, patch) pairs: 2-byte %d, 4-byte %d" % (pairs2, pairs4))
    print("  at an assumed 1e9 comparisons per second, 2^64 pairs take %.1f years" % years)
    check("D1 arithmetic", two == 65536 and four == 4294967296 and pairs4 == 18446744073709551616)


if __name__ == "__main__":
    by_t = part_a()
    part_b(by_t)
    part_c()
    part_d()
    print("== %s ==" % ("ALL PASS" if not FAILS else "FAILURES: " + ", ".join(FAILS)))
    sys.exit(1 if FAILS else 0)
