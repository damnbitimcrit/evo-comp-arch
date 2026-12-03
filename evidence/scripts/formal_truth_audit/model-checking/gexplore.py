"""Generalized scratch copy of architecture/spec/coordinator/explore.py (draft.4) for the
formal truth audit (D-formal-41), target "model-checking".

With default options it is meant to reproduce explore.py's protocol (no mutants) state for
state; validate.py checks that. Options open the abstractions the original fixes:

  compute   fallback computation cost from a verified seed of error e (original: e + 1)
  FB        fallback result error from a seed of error e (original: 0, an exact fallback)
  dls       delta units an engine's probabilistic bound may carry (original: (1,))
  maxfail   injected probabilistic-bound failures per run under FI (original: 1)
  release   "normal" | "none" | "det-only" (release only against a deterministic best)
  overrun   an engine step may really cost up to `overrun` units more than declared
  fb_overrun the fallback may really cost up to this much more than its "upper" model F
  corrupt_extra  extra fallback cost from a corrupt seed (original: 2)
  rollback  a supervisor rollback may restore the coordinator's state to its admission checkpoint
            (real elapsed time and the ghost G are not rolled back)
  zero_cost engine steps of cost 0 are allowed (a cost below one quantum)
  keep_guard (a candidate fix, not in the protocol) keep a better candidate only if F(cand) <= R

Extra intent-level checks (not in the original):
  DL      real elapsed budget never exceeds B (the hard deadline), also under faults
  BEST    a commit never returns a result with a worse bound than the verified best it held
          (eca.req on_unmet = best_effort_with_bounds: "commits the best result it reached")
  JK      J generalised to several failures: a wrong commit is paid for by some failure at a
          position <= the reported selection part, or by a defective lineage
"""
from __future__ import annotations

from collections import deque

CORRUPT = 99
INIT, RUN, MET, UNMET, REJ = range(5)
NOOUT = (None, None, None, None, None, None)


class P:
    def __init__(self, B, E0=3, EREQ=1, costs=(1, 2), cv=1, A=0, CERT=0, DDEF=0, FI=0,
                 compute=None, FB=None, dls=(1,), maxfail=1, release="normal", overrun=0,
                 fb_overrun=0, corrupt_extra=2, rollback=False, zero_cost=False, keep_guard=False,
                 rollback_trigger="any"):
        self.B, self.E0, self.EREQ, self.costs, self.cv = B, E0, EREQ, tuple(costs), cv
        self.A, self.CERT, self.DDEF, self.FI = A, CERT, DDEF, FI
        self.compute = compute or (lambda e: e + 1)
        self.FB = FB or (lambda e: 0)
        self.dls, self.maxfail, self.release = tuple(dls), maxfail, release
        self.overrun, self.fb_overrun, self.corrupt_extra = overrun, fb_overrun, corrupt_extra
        self.rollback, self.zero_cost = rollback, zero_cost
        self.keep_guard = keep_guard   # fix candidate: keep a better candidate only if F(cand) <= R
        self.rollback_trigger = rollback_trigger   # "any" or "after-reject" (only right after a detected fault)

    def F(self, e):
        return self.compute(e) + self.CERT


def rec(claim, true, d, f=False):
    # (claim, true, d, v, gk, gv, f) exactly as explore.py
    return (claim, true, d, False, d, False, f)


def initials(p):
    best = rec(p.E0, p.E0, 0)
    out = []
    for df in ((False, True) if p.FI and p.DDEF >= 1 else (False,)):
        fk = 0 if p.maxfail == 1 else ()
        s = (INIT, 0, 0, None, best, 0, 0) + NOOUT + (fk, df)
        if p.rollback:
            s = s + (0, None, False)   # real elapsed T, checkpoint, rolled-back-already flag
        out.append(s)
    return out


def true_compute(p, t):
    return p.compute(t) if t != CORRUPT else p.compute(p.E0) + p.corrupt_extra


def nfails(p, fk):
    return (1 if fk else 0) if p.maxfail == 1 else len(fk)


def add_fail(p, fk, pos):
    return pos if p.maxfail == 1 else tuple(sorted(fk + (pos,)))


def successors(s, p):
    ph, R, S, cand, best, D, G = s[:7]
    fk, defect = s[13], s[14]
    if p.rollback:
        T, ckpt, rolled = s[15], s[16], s[17]
    out = []

    def mk(ph2, R=R, S=S, cand=cand, best=best, D=D, G=G, outs=NOOUT, fk=fk, dT=None):
        t = (ph2, R, S, cand, best, D, G) + outs + (fk, defect)
        if p.rollback:
            # real time advances by what was really spent in this step
            nT = T + (S - s[2] if dT is None else dT)
            t = t + (nT, ckpt, True if rolled is True else False)
        return t

    def run(**kw):
        return mk(RUN, **kw)

    dd = p.DDEF

    def own(c):
        return D if c[2] else 0

    if ph == INIT:
        F0 = p.F(p.E0)
        if F0 <= p.B:
            t = run(R=F0)
            if p.rollback:   # checkpoint taken at admission
                t = t[:16] + ((F0, 0, None, best, 0),) + t[17:]
            out.append(("admit", t))
        else:
            out.append(("reject", mk(REJ, R=0)))
        return out
    if ph != RUN:
        return out
    costs = p.costs + ((0,) if p.zero_cost else ())
    if cand is None:
        for c in costs:
            if S + c + R <= p.B:
                for d in (0,) + p.dls:
                    if d and not (D + d + dd <= p.A):
                        continue
                    pr = f",prob{d}" if d else ""
                    for o in range(0, p.overrun + 1):   # really spent: c + o (declared: c)
                        sp = S + c + o
                        ol = f",overrun{o}" if o else ""
                        for e in range(0, p.E0 + 1):
                            out.append((f"engine(c={c},claim={e}{pr}{ol})", run(S=sp, cand=rec(e, e, d), D=D + d, G=G + d)))
                            out.append((f"engine(c={c},claim={e}{pr}{ol},corrupt)",
                                        run(S=sp, cand=rec(e, CORRUPT, d), D=D + d, G=G + d)))
                            if d and p.FI and nfails(p, fk) < p.maxfail and not defect:
                                out.append((f"engine(c={c},claim={e}{pr}{ol},FAILS)",
                                            run(S=sp, cand=rec(e, CORRUPT, d, True), D=D + d, G=G + d,
                                                fk=add_fail(p, fk, G + d))))
    else:
        if S + p.cv + R <= p.B:
            claimed, true, d, v, gk, gv, f = cand
            if true == CORRUPT:
                t = run(S=S + p.cv, cand=None)
                if p.rollback and t[17] is False:
                    t = t[:17] + ("armed",)   # a detected fault: the supervisor may now roll back
                out.append(("check:reject", t))
            if true != CORRUPT or f or defect:
                keep = not best[0] <= claimed
                if p.keep_guard and p.F(claimed) > R:
                    keep = False
                nb = (claimed, true, d, True, gk, True, f) if keep else best
                out.append(("check:accept", run(S=S + p.cv, cand=None, best=nb)))
        out.append(("discard", run(cand=None)))
    # release
    rel_ok = p.release == "normal" or (p.release == "det-only" and best[2] == 0)
    if rel_ok:
        newR = p.F(best[0])
        if newR < R:
            out.append(("release", run(R=newR)))
    # commit (met)
    if best[0] <= p.EREQ and own(best) + dd <= p.A:
        out.append(("commit:met", mk(MET, R=0, cand=None,
                                     outs=(best[1], best[0], own(best) + dd, (G if best[4] else 0) + p.DDEF, True, dd))))
    # fallback seeded by best
    seed = best
    for ofb in range(0, p.fb_overrun + 1):
        comp = true_compute(p, seed[1]) + ofb
        cert_ok = p.CERT == 0 or S + comp + p.CERT <= p.B
        certified = cert_ok and p.CERT > 0
        res_true = p.FB(seed[1]) if seed[1] != CORRUPT else CORRUPT
        if certified:
            res_rep = CORRUPT if (res_true == CORRUPT and not defect) else p.FB(seed[0])
            o_dd, od, og = dd, dd, p.DDEF
        else:
            res_rep = p.FB(seed[0])
            o_dd = dd if seed[3] else 0
            od = own(seed) + o_dd
            og = (G if seed[4] else 0) + (p.DDEF if seed[5] else 0)
        ph2 = MET if (res_rep <= p.EREQ and cert_ok and od <= p.A) else UNMET
        out.append((f"fallback(seed={seed[0]}{',overrun' + str(ofb) if ofb else ''})",
                    mk(ph2, R=0, S=S + comp + (p.CERT if certified else 0), cand=None,
                       outs=(res_true, res_rep, od, og, cert_ok, o_dd))))
    # supervisor rollback of the coordinator's state to the admission checkpoint (at most once)
    if p.rollback and rolled is not True and ckpt is not None and (p.rollback_trigger == "any" or rolled == "armed"):
        R0, S0, c0, b0, D0 = ckpt
        t = (RUN, R0, S0, c0, b0, D0, G) + NOOUT + (fk, defect) + (T, ckpt, True)
        out.append(("ROLLBACK", t))
    return out


def invariants(s, p, which):
    ph, R, S, cand, best, D, G, ot, orp, od, og, oc, odd, fk, defect = s[:15]
    bad = []
    if "I2" in which and S > p.B:
        bad.append("I2")
    if ph == RUN:
        if "I1" in which and R < true_compute(p, best[1]) + p.CERT:
            bad.append("I1")
        if "I1b" in which and S + R > p.B:
            bad.append("I1b")
        if "I3" in which and best[1] != best[0]:
            bad.append("I3")
    if ph in (MET, UNMET):
        if "I4" in which and ot > orp:
            bad.append("I4")
        if "I5" in which and ph == MET and ot > p.EREQ:
            bad.append("I5")
        if "I7" in which and (od != og or (ph == MET and og > p.A)):
            bad.append("I7")
        if "I8" in which and (oc is not True or S > p.B):
            bad.append("I8")
        if "J" in which and ot > orp:
            fks = (fk,) if p.maxfail == 1 else fk
            fks = [x for x in fks if x]
            if not (any(x <= od - odd for x in fks) or (defect and odd >= p.DDEF)):
                bad.append("J")
    if "I6" in which and ph == REJ and S != 0:
        bad.append("I6")
    if "DL" in which:
        spent = s[15] if p.rollback else S
        if spent > p.B:
            bad.append("DL")
    return bad


def explore(p, which=("I1", "I1b", "I2", "I3", "I4", "I5", "I6", "I7", "I8"), best_check=False, keep_states=False):
    starts = initials(p)
    seen = {x: None for x in starts}
    q = deque(starts)
    viol, dead, edges = [], [], {}
    while q:
        s = q.popleft()
        for v in invariants(s, p, which):
            viol.append((v, s))
        succ = successors(s, p)
        if best_check:
            # BEST: a commit (UNMET or MET) never returns a worse bound than the verified best held
            for lab, t in succ:
                if t[0] in (MET, UNMET) and s[0] == RUN and t[8] is not None and t[8] > s[4][0]:
                    viol.append(("BEST", t))
        edges[s] = [t for _, t in succ]
        if not succ and s[0] in (INIT, RUN):
            dead.append(s)
        for lab, t in succ:
            if t not in seen:
                seen[t] = (s, lab)
                q.append(t)
    return {"states": len(seen), "viol": viol, "dead": dead, "cycle": find_cycle(edges), "parents": seen}


def find_cycle(edges):
    color = {}
    for root in edges:
        if color.get(root):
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
                return nxt
            if c == 0:
                color[nxt] = 1
                stack.append((nxt, iter(edges.get(nxt, []))))
    return None


def trace(res, s):
    path = []
    while res["parents"].get(s) is not None:
        prev, lab = res["parents"][s]
        path.append(lab)
        s = prev
    path.reverse()
    if s[14]:
        path.insert(0, "(defective lineage)")
    return path


def default_params():
    """explore.py's default sweep (720 parameter sets)."""
    nd = [dict(A=a, CERT=ce, DDEF=dd) for a in (0, 1, 2) for ce in (0, 1) for dd in (0, 1)]
    return [dict(B=b, costs=c, cv=cv, **x) for b in range(0, 10) for c in [(1,), (1, 2), (2, 3)] for cv in (1, 2)
            for x in nd]
