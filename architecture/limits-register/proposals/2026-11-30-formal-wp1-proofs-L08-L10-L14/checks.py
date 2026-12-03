#!/usr/bin/env python3
"""Executable checks for 2026-11-30-formal-wp1-proofs-L08-L10-L14.md.

Run:  python3 -I checks.py        (exit status 0 iff every expectation holds)

Each check is an exhaustive enumeration of a small finite model. A check
confirms the stated theorem on that model only; the proofs in the .md file
cover the general case. Standard library only; deterministic; no I/O.

  L08  toy rollback model: restore never changes the outside; the sidesteps
       (hold, internal target, compensation) do; compensation does not
       reach an observer.
  L10  (a) crash model: every sender program x recovery map, exactly-once
       never achieved; achieved once any one assumption is dropped.
       (b) lossy-channel model: every sender strategy over R rounds,
       exactly-once never achieved with one possible loss; achieved with
       a deduplicating receiver.
  L14  (a) Skeen's two conditions computed on the failure-free global state
       graphs of central-site 2PC and 3PC (coordinator + 2 slaves).
       (b) exact satisfiability of atomic commitment (AC1, AC3, AC4 plus
       decision by round R) over all full-information protocols:
       synchronous crash-stop (solvable at R = f+1), unbounded message
       loss (unsolvable for every R tried), bounded loss (solvable).
"""

from itertools import combinations, product

FAIL = []


def expect(name, cond, detail=""):
    tag = "ok  " if cond else "FAIL"
    print(f"[{tag}] {name}" + (f"  ({detail})" if detail else ""))
    if not cond:
        FAIL.append(name)


# ---------------------------------------------------------------------------
# L08: released effects are outside the snapshot
# ---------------------------------------------------------------------------

def l08():
    """State: m (internal, in the snapshot), o (outside target), obs (an
    outside observer's copy of o), q (held effects), g (checkpoint of m, and
    of o when the target is INTERNAL). Effect = non-idempotent o += 1 mod 3.
    Ops: w (internal write), e (issue effect), v (observer reads o),
    a (abort: restore), k (compensate: o -= 1, only after an abort that
    left a released effect). Modes: RELEASED, HELD, INTERNAL."""
    ops = "wevak"

    def run(trace, mode):
        m, o, obs, q = 0, 0, None, 0
        g_m, g_o = 0, 0
        released = 0
        hist = []
        for op in trace:
            if op == "w":
                m = 1 - m
            elif op == "e":
                if mode == "HELD":
                    q += 1
                else:
                    o = (o + 1) % 3
                    released += 1
            elif op == "v":
                obs = o
            elif op == "a":
                before = o
                m = g_m
                if mode == "INTERNAL":
                    o = g_o
                q = 0
                hist.append(("abort", before, o))
            elif op == "k":
                if mode == "RELEASED" and released:
                    o = (o - 1) % 3
                    released -= 1
        return m, o, obs, hist

    traces = [t for n in range(1, 6) for t in product(ops, repeat=n)]
    # (1) restore never changes the outside (RELEASED and HELD modes).
    ok1 = all(b == a for mode in ("RELEASED", "HELD")
              for t in traces for (_, b, a) in run(t, mode)[3])
    expect("L08 restore leaves the outside unchanged in every trace", ok1,
           f"{len(traces)} traces x 2 modes")
    # (2) one released effect, then abort, no compensation: outside differs
    #     from the checkpoint value; with HELD or INTERNAL it does not.
    sel = [t for t in traces if t.count("e") == 1 and t.count("a") == 1
           and t.index("e") < t.index("a") and "k" not in t]
    r_rel = all(run(t, "RELEASED")[1] != 0 for t in sel)
    r_held = all(run(t, "HELD")[1] == 0 for t in sel)
    r_int = all(run(t, "INTERNAL")[1] == 0 for t in sel)
    expect("L08 released effect survives abort", r_rel, f"{len(sel)} traces")
    expect("L08 sidestep HELD: abort leaves no trace outside", r_held)
    expect("L08 sidestep INTERNAL: restore undoes the target", r_int)
    # (3) compensation restores the target but not an observer who read it
    #     (the boundary with L15).
    sel2 = [t for t in traces if t.count("e") == 1 and t.count("a") == 1
            and t.count("k") == 1 and t.count("v") == 1
            and t.index("e") < t.index("v") < t.index("a") < t.index("k")]
    comp_target = all(run(t, "RELEASED")[1] == 0 for t in sel2)
    comp_obs = all(run(t, "RELEASED")[2] == 1 for t in sel2)
    expect("L08 sidestep COMPENSABLE restores the target", comp_target,
           f"{len(sel2)} traces")
    expect("L08 compensation does not restore the observer (L15)", comp_obs)


# ---------------------------------------------------------------------------
# L10 (a): in-doubt act, crash model
# ---------------------------------------------------------------------------

def l10_crash(V=3, L=4):
    """Sender: stable cell in range(V), initially 0; volatile state lost on
    crash. Normal program: a sequence over {W(x)} u {S} (S = command the
    device). At most one crash, before any step or after the last. Recovery
    reads the stable cell x and issues R[x] in {0,1,2} commands. Device acts
    once per command (non-idempotent) and sends nothing back.
    Requirement: exactly one act for every crash point and for no crash."""
    alpha = [("W", x) for x in range(V)] + [("S",)]
    progs = [p for n in range(0, L + 1) for p in product(alpha, repeat=n)]
    recs = list(product(range(3), repeat=V))

    def outcomes(prog, rec, atomic_sw=False, dedup=False, query=None):
        res = []
        for crash in list(range(len(prog) + 1)) + [None]:
            steps = prog if crash is None else prog[:crash]
            x, sends = 0, 0
            for op in steps:
                if op[0] == "W":
                    x = op[1]
                elif op[0] == "S":
                    sends += 1
                elif op[0] == "SW":          # act and record in one step
                    sends += 1
                    x = op[1]
            if crash is not None:
                if query is not None:          # receiver answers "done?"
                    sends += query[(x, 1 if sends else 0)]
                else:
                    sends += rec[x]
            acts = min(sends, 1) if dedup else sends
            res.append(acts)
        return res

    n_pairs = len(progs) * len(recs)
    good = [(p, r) for p in progs for r in recs
            if all(a == 1 for a in outcomes(p, r))]
    expect("L10 crash: no (program, recovery) achieves exactly-once",
           not good, f"{n_pairs} pairs, V={V}, L<={L}")

    # Every failing protocol fails at the crash points adjacent to its first
    # command, or already without a crash.
    adj = True
    for p in progs:
        for r in recs:
            out = outcomes(p, r)
            if out[-1] != 1:
                continue
            i = next(k for k, op in enumerate(p) if op[0] == "S")
            if out[i] == 1 and out[i + 1] == 1:
                adj = False
    expect("L10 crash: the failure is always at the crash just before or "
           "just after the first command", adj)

    # Drop "act and record are separate steps": add SW(x).
    alpha2 = alpha + [("SW", x) for x in range(V)]
    progs2 = [p for n in range(0, 3) for p in product(alpha2, repeat=n)]
    good2 = sum(1 for p in progs2 for r in recs
                if all(a == 1 for a in outcomes(p, r)))
    expect("L10 crash: atomic act+record admits exactly-once", good2 > 0,
           f"{good2} solutions with L<=2")
    # Drop "receiver keeps no request ids": deduplicating device.
    good3 = sum(1 for p in progs for r in recs
                if all(a == 1 for a in outcomes(p, r, dedup=True)))
    expect("L10 crash: deduplicating receiver admits exactly-once",
           good3 > 0, f"{good3} solutions")
    # Drop "receiver gives no information": truthful status query.
    qmaps = [dict(zip(product(range(V), (0, 1)), ks))
             for ks in product(range(2), repeat=2 * V)]
    good4 = sum(1 for p in progs for q in qmaps
                if all(a == 1 for a in outcomes(p, None, query=q)))
    expect("L10 crash: truthful status query admits exactly-once",
           good4 > 0, f"{good4} solutions")
    # Relaxations: at-most-once and at-least-once are each achievable.
    amo = any(all(a <= 1 for a in outcomes(p, r)) and outcomes(p, r)[-1] == 1
              for p in progs for r in recs)
    alo = any(all(a >= 1 for a in outcomes(p, r)) and outcomes(p, r)[-1] == 1
              for p in progs for r in recs)
    expect("L10 crash: at-most-once (ONCE) achievable", amo)
    expect("L10 crash: at-least-once (RESEND) achievable", alo)


# ---------------------------------------------------------------------------
# L10 (b): in-doubt act, lossy channel, no crash
# ---------------------------------------------------------------------------

def l10_loss(Rmax=4):
    """Synchronous rounds 0..R-1. In round r the sender may send 'do'; if
    delivered the device acts (once per 'do', or once per id when it
    deduplicates) and sends an ack, seen by the sender at round r+1 if
    delivered. The adversary may lose at most B messages in total. A
    deterministic sender strategy maps the history of ack bits to send/no.
    Exactly-once: every adversary leaves exactly one act."""

    def acts_set(strat, R, B, dedup):
        out = set()

        def go(r, hist, lost, acts):
            if r == R:
                out.add(acts)
                return
            if not strat[hist]:
                go(r + 1, hist + (0,), lost, acts)
                return
            if lost < B:                      # 'do' lost
                go(r + 1, hist + (0,), lost + 1, acts)
            a2 = (1 if acts == 0 else acts) if dedup else acts + 1
            if lost < B:                      # delivered, ack lost
                go(r + 1, hist + (0,), lost + 1, a2)
            go(r + 1, hist + (1,), lost, a2)  # delivered, ack delivered

        go(0, (), 0, 0)
        return out

    for R in range(1, Rmax + 1):
        hists = [h for n in range(R) for h in product((0, 1), repeat=n)]
        strats = [dict(zip(hists, bits))
                  for bits in product((False, True), repeat=len(hists))]
        res = {}
        for B, dedup in ((0, False), (1, False), (1, True)):
            res[(B, dedup)] = sum(1 for s in strats
                                  if acts_set(s, R, B, dedup) == {1})
        expect(f"L10 loss R={R}: no strategy achieves exactly-once with one "
               "possible loss (non-deduplicating device)",
               res[(1, False)] == 0, f"{len(strats)} strategies")
        expect(f"L10 loss R={R}: solvable with no loss", res[(0, False)] > 0)
        if R >= 2:
            expect(f"L10 loss R={R}: solvable with a deduplicating device",
                   res[(1, True)] > 0, f"{res[(1, True)]} strategies")


# ---------------------------------------------------------------------------
# L14 (a): Skeen's fundamental nonblocking theorem, conditions computed
# ---------------------------------------------------------------------------

def skeen(proto, nslaves=2):
    """Failure-free reachable global state graph of a central-site protocol.
    Global state: (coord, slaves tuple, votes tuple, frozenset(messages)).
    Messages are distinct per (kind, slave), so a set suffices."""
    S = range(nslaves)
    init = ("q", ("q",) * nslaves, (None,) * nslaves, frozenset())

    def succ(g):
        c, sl, vo, msgs = g
        out = []
        if c == "q":
            out.append(("w", sl, vo, msgs | {("xact", i) for i in S}))
        if c == "w":
            if any(("no", i) in msgs for i in S):
                out.append(("a", sl, vo,
                            (msgs - {("no", i) for i in S})
                            | {("abort", i) for i in S}))
            if all(("yes", i) in msgs for i in S):
                kind, nxt = ("commit", "c") if proto == "2PC" else ("prepare", "p")
                out.append((nxt, sl, vo, (msgs - {("yes", i) for i in S})
                            | {(kind, i) for i in S}))
        if proto == "3PC" and c == "p" and all(("ack", i) in msgs for i in S):
            out.append(("c", sl, vo, (msgs - {("ack", i) for i in S})
                        | {("commit", i) for i in S}))
        for i in S:
            s = sl[i]

            def put(ns, rm, add, vote=None):
                sl2 = sl[:i] + (ns,) + sl[i + 1:]
                vo2 = vo if vote is None else vo[:i] + (vote,) + vo[i + 1:]
                out.append((c, sl2, vo2, (msgs - rm) | add))

            if s == "q" and ("xact", i) in msgs:
                put("w", {("xact", i)}, {("yes", i)}, "yes")
                put("a", {("xact", i)}, {("no", i)}, "no")
            if s == "w" and ("abort", i) in msgs:
                put("a", {("abort", i)}, set())
            if proto == "2PC" and s == "w" and ("commit", i) in msgs:
                put("c", {("commit", i)}, set())
            if proto == "3PC" and s == "w" and ("prepare", i) in msgs:
                put("p", {("prepare", i)}, {("ack", i)})
            if proto == "3PC" and s == "p" and ("commit", i) in msgs:
                put("c", {("commit", i)}, set())
        return out

    seen, stack = {init}, [init]
    while stack:
        g = stack.pop()
        for h in succ(g):
            if h not in seen:
                seen.add(h)
                stack.append(h)

    conc, committable = {}, {}
    for (c, sl, vo, _) in seen:
        locs = [("coord", c)] + [(f"slave{i}", sl[i]) for i in S]
        allyes = all(v == "yes" for v in vo)
        for k, (site, st) in enumerate(locs):
            key = (site, st)
            others = {s2 for j, (_, s2) in enumerate(locs) if j != k}
            conc.setdefault(key, set()).update(others)
            committable[key] = committable.get(key, True) and allyes
    inconsistent = any(("c" in {c, *sl}) and ("a" in {c, *sl})
                       for (c, sl, _, _) in seen)
    v1 = sorted(k for k, cs in conc.items() if "c" in cs and "a" in cs)
    v2 = sorted(k for k, cs in conc.items()
                if not committable[k] and "c" in cs)
    return len(seen), inconsistent, v1, v2


def l14_skeen():
    for proto in ("2PC", "3PC"):
        n, inc, v1, v2 = skeen(proto)
        expect(f"L14 {proto}: no inconsistent global state", not inc,
               f"{n} reachable global states")
        if proto == "2PC":
            expect("L14 2PC violates Skeen condition (1)", bool(v1), str(v1))
            expect("L14 2PC violates Skeen condition (2)", bool(v2), str(v2))
        else:
            expect("L14 3PC satisfies Skeen condition (1)", not v1, str(v1))
            expect("L14 3PC satisfies Skeen condition (2)", not v2, str(v2))


# ---------------------------------------------------------------------------
# L14 (b): exact solvability of atomic commitment, full-information protocols
# ---------------------------------------------------------------------------

class DSU:
    def __init__(self):
        self.p, self.forced = {}, {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb
            self.forced.setdefault(rb, set()).update(
                self.forced.pop(ra, set()))

    def force(self, a, v):
        self.forced.setdefault(self.find(a), set()).add(v)

    def conflict(self):
        return any(len(v) > 1 for v in self.forced.values())


def ac_solvable(n, R, runs):
    """runs: iterable of (inputs, deliver(r, j, i) -> bool, crash dict).
    Full-information protocol: a message is the sender's whole view. Every
    process alive at the end decides by a function of its view at round R.
    Constraints: AC1 agreement; AC3 (some input 0 -> 0); AC4 (no failure,
    all inputs 1 -> 1). Equality plus unary constraints, so satisfiable iff
    no union-find class is forced to both values."""
    intern = {}

    def vid(t):
        return intern.setdefault(t, len(intern))

    d = DSU()
    for inputs, deliver, crash, failure_free in runs:
        view = [vid(("in", inputs[i])) for i in range(n)]
        for r in range(1, R + 1):
            new = []
            for i in range(n):
                rec = []
                for j in range(n):
                    if j == i:
                        continue
                    alive_j = j not in crash or crash[j][0] > r
                    in_crash_round = j in crash and crash[j][0] == r
                    ok = (alive_j and deliver(r, j, i)) or \
                         (in_crash_round and i in crash[j][1])
                    rec.append(view[j] if ok else -1)
                new.append(vid((view[i], tuple(rec))))
            view = new
        alive = [i for i in range(n) if i not in crash]
        nodes = [(i, view[i]) for i in alive]
        for a in nodes[1:]:
            d.union(nodes[0], a)
        if nodes:
            if 0 in inputs:
                d.force(nodes[0], 0)
            elif failure_free:
                d.force(nodes[0], 1)
    return not d.conflict()


def runs_crash(n, R, f):
    procs = range(n)
    specs = [{}]
    single = [(j, r, frozenset(S))
              for j in procs for r in range(1, R + 1)
              for k in range(n) for S in combinations(
                  [i for i in procs if i != j], k)]
    if f >= 1:
        specs += [{j: (r, S)} for (j, r, S) in single]
    if f >= 2:
        specs += [{j1: (r1, S1), j2: (r2, S2)}
                  for (j1, r1, S1) in single for (j2, r2, S2) in single
                  if j1 < j2]
    for inputs in product((0, 1), repeat=n):
        for c in specs:
            yield inputs, (lambda r, j, i: True), c, not c


def runs_loss(n, R, B=None):
    links = [(r, j, i) for r in range(1, R + 1)
             for j in range(n) for i in range(n) if i != j]
    for inputs in product((0, 1), repeat=n):
        for pat in product((True, False), repeat=len(links)):
            if B is not None and pat.count(False) > B:
                continue
            dl = dict(zip(links, pat))
            yield inputs, (lambda r, j, i, dl=dl: dl[(r, j, i)]), {}, all(pat)


def l14_solvability():
    expect("L14 sync crash-stop n=3 f=1: unsolvable by round 1",
           not ac_solvable(3, 1, runs_crash(3, 1, 1)))
    expect("L14 sync crash-stop n=3 f=1: solvable by round 2 (= f+1)",
           ac_solvable(3, 2, runs_crash(3, 2, 1)))
    expect("L14 sync crash-stop n=4 f=2: unsolvable by round 2",
           not ac_solvable(4, 2, runs_crash(4, 2, 2)))
    expect("L14 sync crash-stop n=4 f=2: solvable by round 3 (= f+1)",
           ac_solvable(4, 3, runs_crash(4, 3, 2)))
    # With f = n-1 one round fewer suffices (n=3, f=2: round 2). Recorded,
    # not asserted as a bound: the f+1 pattern above is for n >= f+2.
    expect("L14 sync crash-stop n=3 f=2: solvable by round 2 (f = n-1)",
           ac_solvable(3, 2, runs_crash(3, 2, 2)))
    for R in range(1, 6):
        expect(f"L14 unbounded loss n=2: unsolvable by round {R}",
               not ac_solvable(2, R, runs_loss(2, R)))
    expect("L14 at most 1 loss n=2: unsolvable by round 1",
           not ac_solvable(2, 1, runs_loss(2, 1, B=1)))
    expect("L14 at most 1 loss n=2: solvable by round 2",
           ac_solvable(2, 2, runs_loss(2, 2, B=1)))
    expect("L14 at most 2 losses n=2: solvable by round 3",
           ac_solvable(2, 3, runs_loss(2, 3, B=2)))


if __name__ == "__main__":
    l08()
    l10_crash()
    l10_loss()
    l14_skeen()
    l14_solvability()
    print(f"\n{len(FAIL)} failed")
    raise SystemExit(1 if FAIL else 0)
