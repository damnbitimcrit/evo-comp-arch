#!/usr/bin/env python3
"""Executable checks for WP1-L30 (repair adequacy).

Run: python3 -I l30_repair_adequacy.py   (standard library only; exits non-zero on failure)

Toy guest machine: a two-counter Minsky machine (Turing-complete in the
unbounded idealization) extended with three guest instructions:
  ('FAULT',)    traps; the supervisor applies a repair op, here SKIP (pc += 1)
  ('BAD',)      the safety specification's bad event (e.g. a write outside the
                region, a second fault, a wrong output)
  ('RECOVER',)  the declared recovery point is reached (liveness success)
Machine instructions: ('INC', r, j), ('DEC', r, j, k) (if r > 0: r -= 1, goto j;
else goto k), ('HALT',).  Registers start at 0.

Part A  Theorem 30.1: every compiled guest has the same fault context, while
        adequacy takes both values, so no rule on the fault context is exact.
Part B  Theorem 30.2: the reduction M -> G_M is implemented and checked on
        every machine with at most 3 instructions whose halting status this
        script can certify (halts, exact configuration repeat, or a pumping
        certificate whose soundness is proved in the companion text).
Part C  Theorem 30.3(a,b): bounded checks.  For each horizon h a guest passes
        an h-step check with an inadequate repair; halting times of the
        enumerated machines are reported.
Part D  Theorem 30.3(c): finite-state guests (registers modulo m).  Adequacy is
        decided exactly by cycle detection and agrees with an N-step check,
        N = (#instructions) * m^2 configurations; the largest first-violation
        time observed is reported.
"""
import itertools
import sys

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((": " + detail) if detail else ""))
    if not cond:
        FAILS.append(name)


def programs(L, extra=()):
    choices = []
    for r in (0, 1):
        for j in range(L):
            choices.append(("INC", r, j))
    for r in (0, 1):
        for j in range(L):
            for k in range(L):
                choices.append(("DEC", r, j, k))
    choices.append(("HALT",))
    choices.extend(extra)
    return itertools.product(choices, repeat=L)


def run(prog, start_pc, B, stop_ops=("HALT", "BAD", "RECOVER")):
    """Run from (start_pc, 0, 0) for at most B steps.
    Returns (kind, steps, op): kind 'stop' with the stop op executed after
    `steps` other instructions; 'loop' (certified never to stop); 'unknown'."""
    # static certificate: no stop instruction reachable in the control-flow
    # graph from start_pc
    reach, stack = {start_pc}, [start_pc]
    while stack:
        u = stack.pop()
        ins = prog[u]
        nxt = () if ins[0] in stop_ops else ((ins[2],) if ins[0] == "INC" else (ins[2], ins[3]))
        for v in nxt:
            if v not in reach:
                reach.add(v)
                stack.append(v)
    if not any(prog[u][0] in stop_ops for u in reach):
        return ("loop", 0, None)
    pc, r = start_pc, [0, 0]
    seen = {}
    hist = []          # (pc, r0, r1) at each step
    ztaken = []        # register whose zero-branch was taken at each step, or None
    by_pc = {}
    for step in range(B + 1):
        ins = prog[pc]
        if ins[0] in stop_ops:
            return ("stop", step, ins[0])
        cfg = (pc, r[0], r[1])
        if cfg in seen:
            return ("loop", step, None)
        # pumping certificate: an earlier config at this pc with registers <=
        # the current ones, where no register that grew was zero-tested
        for s in by_pc.get(pc, ()):
            x0, x1 = hist[s][1], hist[s][2]
            if x0 <= r[0] and x1 <= r[1]:
                grown = {i for i, (a, b) in enumerate(((x0, r[0]), (x1, r[1]))) if b > a}
                if not any(ztaken[u] in grown for u in range(s, step)):
                    return ("loop", step, None)
        seen[cfg] = step
        by_pc.setdefault(pc, []).append(step)
        hist.append(cfg)
        if ins[0] == "INC":
            r[ins[1]] += 1
            pc = ins[2]
            ztaken.append(None)
        elif ins[0] == "DEC":
            if r[ins[1]] > 0:
                r[ins[1]] -= 1
                pc = ins[2]
                ztaken.append(None)
            else:
                pc = ins[3]
                ztaken.append(ins[1])
        else:
            raise ValueError(ins)
    return ("unknown", B, None)


def shift(ins, d):
    if ins[0] == "INC":
        return ("INC", ins[1], ins[2] + d)
    if ins[0] == "DEC":
        return ("DEC", ins[1], ins[2] + d, ins[3] + d)
    return ins


def compile_guest(M, halt_becomes):
    """G_M: a trap at address 0, then M relocated by one; M's HALT becomes
    BAD (safety spec) or RECOVER (liveness spec)."""
    body = [halt_becomes if ins[0] == "HALT" else shift(ins, 1) for ins in M]
    return (("FAULT",),) + tuple(body)


def fault_context(G):
    """The toy analogue of RL's FC v0: fault class, trap pc, registers at the
    trap, region flags.  Like FC v0 it carries no code bytes."""
    assert G[0] == ("FAULT",)
    return ("FAULT", 0, (0, 0), ("patch-tolerant",))


def adequate_safe(G, B):
    # repair SKIP: resume at pc 1 with the trap-time registers (0, 0)
    kind, t, op = run(G, 1, B)
    if kind == "stop":
        return op != "BAD", t
    if kind == "loop":
        return True, t
    return None, t


def adequate_live(G, B):
    kind, t, op = run(G, 1, B)
    if kind == "stop":
        return op == "RECOVER", t
    if kind == "loop":
        return False, t
    return None, t


B = 400


def part_ab():
    print("== Parts A and B: fault-context indistinguishability; the reduction ==")
    counts = {"halt": 0, "loop": 0, "unknown": 0}
    tmax = {}
    bad = []
    fcs = set()
    adeq_values = set()
    total = 0
    for L in (1, 2, 3, 4):
        for M in programs(L):
            total += 1
            kind, t, op = run(M, 0, B)
            status = "halt" if kind == "stop" else kind
            counts[status] += 1
            if status == "halt":
                tmax[L] = max(tmax.get(L, 0), t)
            Gs = compile_guest(M, ("BAD",))
            Gl = compile_guest(M, ("RECOVER",))
            fcs.add(fault_context(Gs))
            fcs.add(fault_context(Gl))
            a_s, _ = adequate_safe(Gs, B)
            a_l, _ = adequate_live(Gl, B)
            if status == "unknown":
                continue
            adeq_values.add(a_s)
            halts = status == "halt"
            if a_s != (not halts):
                bad.append(("safe", M))
            if a_l != halts:
                bad.append(("live", M))
    print("  machines enumerated: %d (1 to 4 instructions); halting %d, certified "
          "non-halting %d, uncertified %d (step bound %d)"
          % (total, counts["halt"], counts["loop"], counts["unknown"], B))
    check("A1 all compiled guests share one fault context", len(fcs) == 1,
          "distinct fault contexts: %d" % len(fcs))
    check("A2 adequacy takes both values on that one fault context", adeq_values == {True, False})
    # every deterministic rule on the fault context is wrong somewhere
    wrong = 0
    for rule_accepts in (True, False):
        if any(v != rule_accepts for v in adeq_values):
            wrong += 1
    check("A3 both fault-context rules (accept / reject) misjudge some guest", wrong == 2)
    check("B1 safety reduction: SKIP adequate for G_M iff M does not halt, and "
          "liveness reduction: adequate iff M halts", not bad,
          "violations %d over %d certified machines" % (len(bad), total - counts["unknown"]))
    check("B2 every enumerated machine certified (no unknowns)", counts["unknown"] == 0)
    print("  longest halting time by size: %s" % ", ".join(
        "%d instr: %d steps" % (L, tmax[L]) for L in sorted(tmax)))
    return tmax


def part_c(tmax):
    print("== Part C: bounded checks ==")
    ok = True
    for h in range(0, 65):
        # trap; h+1 idle steps on register 1; BAD.  An h-step check executes
        # steps 0..h and inspects the instruction due at step h.
        G = (("FAULT",),) + tuple(("INC", 1, i + 2) for i in range(h + 1)) + (("BAD",),)
        kind, t, op = run(G, 1, h)          # the horizon-h check
        passes_check = not (kind == "stop" and op == "BAD")
        a, t_full = adequate_safe(G, h + 10)
        if not (passes_check and a is False and t_full == h + 1):
            ok = False
    check("C1 for every horizon h in 0..64 a guest passes the h-step check with an "
          "inadequate repair (violation at step h+1)", ok)
    # Among the enumerated guests, a check with horizon tmax-1 misses the
    # slowest halting machine's violation.
    L = max(tmax)
    misses = 0
    for M in programs(L):
        kind, t, op = run(M, 0, B)
        if kind == "stop" and t == tmax[L]:
            G = compile_guest(M, ("BAD",))
            k2, t2, op2 = run(G, 1, tmax[L] - 1)
            if not (k2 == "stop" and op2 == "BAD"):
                misses += 1
    check("C2 a horizon of %d steps misses the slowest %d-instruction machine's "
          "violation" % (tmax[L] - 1, L), misses > 0, "machines missed: %d" % misses)


def run_mod(prog, m, cap):
    """Finite-state variant: registers modulo m.  Exact: returns
    ('stop', t, op) or ('loop', t, None).  cap is a safety bound only."""
    pc, r = 0, [0, 0]
    seen = set()
    for step in range(cap + 1):
        ins = prog[pc]
        if ins[0] in ("HALT", "BAD"):
            return ("stop", step, ins[0])
        cfg = (pc, r[0], r[1])
        if cfg in seen:
            return ("loop", step, None)
        seen.add(cfg)
        if ins[0] == "INC":
            r[ins[1]] = (r[ins[1]] + 1) % m
            pc = ins[2]
        else:
            if r[ins[1]] > 0:
                r[ins[1]] -= 1
                pc = ins[2]
            else:
                pc = ins[3]
    raise AssertionError("configuration bound exceeded")


def part_d():
    print("== Part D: finite-state guests (registers modulo m) ==")
    for m in (2, 3):
        agree = True
        worst = 0
        n_prog = 0
        for L in (1, 2, 3):
            N = L * m * m
            for P in programs(L, extra=(("BAD",),)):
                n_prog += 1
                kind, t, op = run_mod(P, m, N + 1)
                exact_adequate = not (kind == "stop" and op == "BAD")
                # an N-step check: violation observed within N steps?
                bounded_adequate = not (kind == "stop" and op == "BAD" and t <= N)
                if exact_adequate != bounded_adequate:
                    agree = False
                if kind == "stop" and op == "BAD":
                    worst = max(worst, t)
                if kind == "loop" and t > N:
                    agree = False
        check("D1 m=%d: exact decision equals the check with horizon N = L*m^2 on "
              "all %d programs" % (m, n_prog), agree,
              "latest first violation observed: step %d (N = %d for 3 instructions)"
              % (worst, 3 * m * m))


def odometer(m):
    """7 instructions, registers modulo m: an odometer over (r0, r1) that
    executes BAD once both registers have wrapped.  Its first violation comes
    after a number of steps that grows with m^2, the size of the state space."""
    return (
        ("INC", 0, 1),      # 0: r0 += 1 (mod m)
        ("DEC", 0, 2, 3),   # 1: r0 > 0 ? (r0 -= 1; goto 2) : goto 3   (r0 wrapped)
        ("INC", 0, 0),      # 2: restore r0; next tick
        ("INC", 1, 4),      # 3: carry into r1
        ("DEC", 1, 5, 6),   # 4: r1 > 0 ? (r1 -= 1; goto 5) : goto 6   (r1 wrapped)
        ("INC", 1, 0),      # 5: restore r1; next tick
        ("BAD",),           # 6
    )


def part_d2():
    print("== Part D2: the horizon a finite-state check needs grows with the state space ==")
    ok = True
    rows = []
    for m in range(2, 9):
        P = odometer(m)
        N = len(P) * m * m
        kind, t, op = run_mod(P, m, N + 1)
        # an independent bounded simulator: does an h-step check see BAD?
        def sees_bad(h):
            pc, r = 0, [0, 0]
            for _ in range(h + 1):
                ins = P[pc]
                if ins[0] == "BAD":
                    return True
                if ins[0] == "INC":
                    r[ins[1]] = (r[ins[1]] + 1) % m
                    pc = ins[2]
                elif r[ins[1]] > 0:
                    r[ins[1]] -= 1
                    pc = ins[2]
                else:
                    pc = ins[3]
            return False
        if not (kind == "stop" and op == "BAD" and t <= N
                and not sees_bad(t - 1) and sees_bad(t) and sees_bad(N)):
            ok = False
        rows.append("m=%d: first violation at step %d of N=%d" % (m, t, N))
    print("  " + "; ".join(rows))
    check("D2 the odometer guests violate within N steps; a check with horizon t-1 "
          "misses the violation, horizons t and N see it", ok)


if __name__ == "__main__":
    tmax = part_ab()
    part_c(tmax)
    part_d()
    part_d2()
    print("== %s ==" % ("ALL PASS" if not FAILS else "FAILURES: " + ", ".join(FAILS)))
    sys.exit(1 if FAILS else 0)
