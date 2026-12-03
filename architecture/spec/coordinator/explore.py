"""Exhaustive state-space explorer for the ECA coordinator protocol
(architecture/spec/coordinator-protocol.md, draft.4).

An explicit-state breadth-first search over every reachable state for small
parameters, checking safety invariants in every state, absence of deadlock,
and termination (acyclicity). It was the fallback before TLC was available;
since draft.3 it is kept as the second, independently written checker of the
same protocol (tla/CoordinatorProtocol.tla): the two must find the same
number of distinct states for the same parameter ranges.

    python3 architecture/spec/coordinator/explore.py              # protocol + all mutants, then fault injection
    python3 architecture/spec/coordinator/explore.py --extended   # larger sweep
    python3 architecture/spec/coordinator/explore.py --tlc 12,2,1,1   # TLC's ranges (MaxB,MaxA,MaxCert,MaxDdef)
    python3 architecture/spec/coordinator/explore.py --json OUT

Abstraction (see coordinator-protocol.md sec 3):
- one resource (time units); budgets and costs are small integers;
- an error level e in 0..E0 (E0 = no result yet); the requirement is e <= EREQ;
- the fallback, started from a verified state of error e, computes its result
  at cost at most compute(e) = e + 1 and returns error FB(e) = 0 (exact);
  from a seed whose bound has failed (true error unbounded) it is slower and
  its result is wrong (FB(CORRUPT) = CORRUPT): its a-priori bound rests on
  the seed's. Establishing the result's bound at the requirement's minimum
  derivation, a posteriori, costs CERT more (0 when the requirement needs no
  separate certification). The reserve bound is F(e) = compute(e) + CERT
  (draft.4, RC-19);
- an engine step produces a candidate claiming error e', which may be
  corrupt: its true error is then unbounded (CORRUPT). Its bound is
  deterministic (d = 0) or probabilistic with a failure allowance of d = 1
  unit (draft.4, RM-1 / RC-7(b));
- a verifier step reveals a candidate's true error (sound unless the
  'unsound-verifier' mutant is enabled). The verifier is one lineage with a
  defect allowance of DDEF units (draft.4, RC-18); a sound lineage's
  certification of a wrong result gives an honest (unbounded) bound;
- the requirement grants a failure allowance of A units.

Delta accounting (draft.4, R-SELECT of eca.spec.uncertainty 1.0.0-draft.3):
D is the coordinator's account of the units of every probabilistic candidate
it has received for the request. Invariant I7 compares the reported delta with
one computed from ghosts only: G (the units received), and on each record gk
(the kind its engine gave it) and gv (a check of the lineage established it).
The engine step and the check write them; no other transition and no mutant does.

Fault injection (FI = 1, draft.4 review): one failure per run, chosen
nondeterministically: a probabilistic candidate's bound fails (its value is
wrong; a check may or may not notice), or, when DDEF >= 1, the verifier
lineage is defective (it may accept corrupt candidates, and its certification
passes a wrong result). Invariant J: every committed bound that is wrong is
paid for by the reported delta. Under faults I1-I5 and I8 are conditional
(they assume no bound fails) and are not checked; I1b, I6, I7, J are.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import deque

CORRUPT = 99  # "true error unbounded"


class Params:
    def __init__(self, B, E0=3, EREQ=1, costs=(1, 2), cv=1, A=0, CERT=0, DDEF=0, FI=0,
                 compute=None, FB=None, frelease=True):
        self.B, self.E0, self.EREQ, self.costs, self.cv = B, E0, EREQ, costs, cv
        self.A, self.CERT, self.DDEF, self.FI = A, CERT, DDEF, FI
        self.compute = compute or (lambda e: e + 1)  # fallback's computation bound from verified error e
        self.FB = FB or (lambda e: 0)                  # fallback result error (0: exact fallback)
        self.frelease = frelease

    def F(self, e):
        """Reserve bound: compute the fallback's result and certify its bound (RC-19)."""
        return self.compute(e) + self.CERT


# record: (claim, true, d, v, gk, gv, f)
#  claim: the claimed error; true: the true error (CORRUPT = unbounded)
#  d: the coordinator's delta units for the record's bound (0: deterministic); v: the coordinator
#     knows a check of the lineage established the record's bound
#  gk, gv: ghosts of the same two facts, written only by the engine step and by the check
#  f: (fault injection) the record's probabilistic bound failed, so a check need not detect it
def rec(claim, true, d, f=False):
    return (claim, true, d, False, d, False, f)


# state: (ph, R, S, cand, best, D, G, out_true, out_rep, out_delta, out_ghost, out_cert, out_dd, failk, defect)
#  ph: 0 INIT, 1 RUN, 2 MET, 3 UNMET, 4 REJECTED
#  cand: None or the latest unverified candidate's record
#  best: the record of the best state the coordinator believes verified; initially the inputs
#  D: the coordinator's accumulated delta; G: ghost accumulated delta
#  out_*: committed result's true error, reported bound, reported delta, the delta computed from
#        ghosts (I7), whether its bound is at the minimum derivation, and the reported delta's
#        verifier-defect part (the rest is its selection part)
#  failk: (fault injection) 0, or the ghost running sum G at the candidate whose bound failed
#  defect: (fault injection) the verifier lineage is defective in this run
INIT, RUN, MET, UNMET, REJ = range(5)
PH = ["INIT", "RUN", "MET", "UNMET", "REJECTED"]
NOOUT = (None, None, None, None, None, None)


def initials(p):
    best = rec(p.E0, p.E0, 0)
    return [(INIT, 0, 0, None, best, 0, 0) + NOOUT + (0, df)
            for df in ((False, True) if p.FI and p.DDEF >= 1 else (False,))]


def true_compute(p, true_e):
    """What computing the fallback really costs from a seed whose true error is true_e.
    A corrupt seed makes an iterative fallback slower than starting from scratch."""
    return p.compute(true_e) if true_e != CORRUPT else p.compute(p.E0) + 2


def true_cost(p, true_e):
    return true_compute(p, true_e) + p.CERT


def successors(s, p, mut):
    ph, R, S, cand, best, D, G = s[:7]
    failk, defect = s[13], s[14]
    out = []

    def mk(ph2, R=R, S=S, cand=cand, best=best, D=D, G=G, outs=NOOUT, failk=failk):
        return (ph2, R, S, cand, best, D, G) + outs + (failk, defect)

    def run(**kw):
        return mk(RUN, **kw)

    # the reserve bound the coordinator uses (the mutant leaves certification out)
    rbound = p.compute if "reserve-without-certification" in mut else p.F
    # the coordinator's view of the verifier lineage's defect allowance
    dd = 0 if "no-defect-allowance" in mut else p.DDEF

    def own(c):  # the selection part of the delta the coordinator reports for a bound resting on record c
        return c[2] if "per-attempt-delta" in mut else (D if c[2] else 0)

    def commit_delta(c):  # commit (met): the bound rests on c and on the lineage that checked it
        return own(c) + dd

    def ghost_delta(c):   # the same, from ghosts: every probabilistic candidate received
        return (G if c[4] else 0) + p.DDEF

    if ph == INIT:
        F0 = rbound(p.E0)
        reserve = 0 if "no-reserve" in mut else F0
        if F0 <= p.B or "no-reserve" in mut:
            out.append(("admit", run(R=reserve)))
        else:
            out.append(("reject", mk(REJ, R=0)))
        return out
    if ph != RUN:
        return out
    if cand is None:  # engine step, paid from the spendable budget B - R - S
        if "no-guards" in mut:
            room = True
        elif "per-attempt-delta" in mut:
            room = 1 + dd <= p.A
        else:
            room = D + 1 + dd <= p.A
        for c in p.costs:
            if S + c + R <= p.B:
                for d in (0, 1):
                    if d and not room:
                        continue
                    pr = ",prob" if d else ""
                    for e in range(0, p.E0 + 1):
                        out.append((f"engine(c={c},claim={e}{pr})",
                                    run(S=S + c, cand=rec(e, e, d), D=D + d, G=G + d)))
                        out.append((f"engine(c={c},claim={e}{pr},corrupt)",
                                    run(S=S + c, cand=rec(e, CORRUPT, d), D=D + d, G=G + d)))
                        if d and p.FI and failk == 0 and not defect:  # inject: this bound fails
                            out.append((f"engine(c={c},claim={e}{pr},FAILS)",
                                        run(S=S + c, cand=rec(e, CORRUPT, d, True), D=D + d, G=G + d,
                                            failk=G + d)))
    else:  # verifier step on the candidate, also paid from the spendable budget
        guard = (S + p.cv <= p.B) if "unbudgeted-check" in mut else (S + p.cv + R <= p.B)
        if guard:
            claimed, true, d, v, gk, gv, f = cand
            sound = "unsound-verifier" not in mut
            if true == CORRUPT and sound:  # the verifier refutes the candidate
                D2 = D
                if "forget-rejected-delta" in mut:
                    D2 = D - d
                if "reset-after-recovery" in mut:
                    D2 = 0
                out.append(("check:reject", run(S=S + p.cv, cand=None, D=D2)))
            if true != CORRUPT or not sound or f or defect:  # the verifier establishes the candidate's bound
                keep = not best[0] <= claimed
                D2 = D
                if keep:
                    nb = (claimed, true, 0 if "launder-on-check" in mut else d, True, gk, True, f)
                    if "reset-on-improvement" in mut:
                        D2 = d
                else:
                    nb = best
                    if "forget-unkept-delta" in mut:
                        D2 = D - d
                out.append(("check:accept", run(S=S + p.cv, cand=None, best=nb, D=D2)))
        out.append(("discard", run(cand=None, D=D - cand[2] if "forget-discarded-delta" in mut else D)))
    if p.frelease:  # release reserve down to the fallback bound from the verified best
        basis = best[0]
        if "release-unverified" in mut and cand is not None:
            basis = min(basis, cand[0])
        newR = p.compute(basis) if "release-drops-cert" in mut else rbound(basis)
        if newR < R:
            out.append(("release", run(R=newR)))
    # commit a verified state that meets the requirement, within the failure allowance
    if best[0] <= p.EREQ and (commit_delta(best) <= p.A or "no-guards" in mut):
        out.append(("commit:met", mk(MET, R=0, cand=None,
                                     outs=(best[1], best[0], commit_delta(best), ghost_delta(best), True, dd))))
    if ("commit-unverified" in mut and cand is not None and cand[0] <= p.EREQ
            and commit_delta(cand) <= p.A):
        out.append(("commit:unverified", mk(MET, R=0, cand=None,
                                            outs=(cand[1], cand[0], commit_delta(cand), ghost_delta(cand), True, dd))))
    # fallback on the reserve, seeded by the verified best state: compute, then certify
    seed = best
    if "fallback-from-unverified" in mut and cand is not None:
        seed = cand
    comp = true_compute(p, seed[1])
    cert_ok = p.CERT == 0 or S + comp + p.CERT <= p.B  # a hard deadline cuts certification
    certified = cert_ok and p.CERT > 0                  # the result's bound is established a posteriori
    res_true = p.FB(seed[1]) if seed[1] != CORRUPT else CORRUPT
    if certified:
        # rests on the certifying lineage only; a sound one certifies a wrong result honestly
        sound = not defect and "unsound-verifier" not in mut
        res_rep = CORRUPT if (res_true == CORRUPT and sound) else p.FB(seed[0])
        o_dd, od, og = dd, dd, p.DDEF
    else:
        # the a-priori bound is derived from the seed's, so it rests on whatever the seed's rests on
        res_rep = p.FB(seed[0])
        if "fallback-ignores-seed-delta" in mut:
            o_dd, od = 0, 0
        else:
            o_dd = dd if seed[3] else 0
            od = own(seed) + o_dd
        og = (G if seed[4] else 0) + (p.DDEF if seed[5] else 0)
    ph2 = MET if (res_rep <= p.EREQ and cert_ok and od <= p.A) else UNMET
    out.append((f"fallback(seed={seed[0]})",
                mk(ph2, R=0, S=S + comp + (p.CERT if certified else 0), cand=None,
                   outs=(res_true, res_rep, od, og, cert_ok, o_dd))))
    return out


INV_ORDER = ["I2", "I1", "I1b", "I3", "I4", "I5", "I7", "I8", "I6", "J"]
# Under fault injection only these are claimed; the others assume that no bound fails
FI_INVS = ("I1b", "I7", "J", "I6")


def invariants(s, p, mut, only=None):
    """Return the list of violated invariant names in state s (in INV_ORDER)."""
    ph, R, S, cand, best, D, G, ot, orp, od, og, oc, odd, failk, defect = s
    bad = []
    if S > p.B:
        bad.append("I2 never overspend: S <= B")
    if ph == RUN:
        if R < true_cost(p, best[1]):
            bad.append("I1 reserve covers the fallback's true cost (compute and certify) from the seed")
        if S + R > p.B:
            bad.append("I1b reserve is unspent budget: S + R <= B")
        if best[1] != best[0]:
            bad.append("I3 the seed for re-planning and fallback is verified")
    if ph in (MET, UNMET):
        if ot is None or orp is None or ot > orp:
            bad.append("I4 committed bound is honest: true error <= reported bound")
        if ph == MET and (ot is None or ot > p.EREQ):
            bad.append("I5 MET only if the requirement holds")
        if od != og or (ph == MET and og > p.A):
            bad.append("I7 reported delta is the accumulated delta (R-SELECT), within the allowance in MET")
        if oc is not True or S > p.B:
            bad.append("I8 committed bound is at the minimum derivation, within budget")
        if ot > orp and not ((failk > 0 and failk <= od - odd) or (defect and odd >= p.DDEF)):
            bad.append("J every wrong committed bound is paid for by the reported delta")
    if ph == REJ and S != 0:
        bad.append("I6 reject before spending")
    if only is None:  # without faults J is I4 (no bound fails), so it is checked only under fault injection
        only = FI_INVS if p.FI else tuple(i for i in INV_ORDER if i != "J")
    if only is not None:
        bad = [b for b in bad if b.split()[0] in only]
    return bad


def explore(p, mut=frozenset(), only=None):
    starts = initials(p)
    seen = {s: None for s in starts}
    q = deque(starts)
    edges = {}
    violations = []
    deadlocks = []
    while q:
        s = q.popleft()
        for inv in invariants(s, p, mut, only):
            violations.append((inv, s))
        succ = successors(s, p, mut)
        edges[s] = [t for _, t in succ]
        if not succ and s[0] in (INIT, RUN):
            deadlocks.append(s)
        for label, t in succ:
            if t not in seen:
                seen[t] = (s, label)
                q.append(t)
    # termination: the graph must be acyclic (every path reaches a terminal state)
    cyc = find_cycle(edges)
    return {"states": len(seen), "violations": violations, "deadlocks": deadlocks, "cycle": cyc, "parents": seen}


def find_cycle(edges):
    WHITE, GREY, BLACK = 0, 1, 2
    color = {}
    for root in edges:
        if color.get(root):
            continue
        stack = [(root, iter(edges.get(root, [])))]
        color[root] = GREY
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                color[node] = BLACK
                stack.pop()
                continue
            c = color.get(nxt, WHITE)
            if c == GREY:
                return nxt
            if c == WHITE:
                color[nxt] = GREY
                stack.append((nxt, iter(edges.get(nxt, []))))
    return None


def trace(res, s):
    path = []
    while res["parents"].get(s) is not None:
        prev, label = res["parents"][s]
        path.append(label)
        s = prev
    path.reverse()
    if s[14]:  # the initial state chose a defective verifier lineage (fault injection)
        path.insert(0, "(defective lineage)")
    return path


MUTANTS = ["no-reserve", "unbudgeted-check", "release-unverified", "commit-unverified",
           "fallback-from-unverified", "unsound-verifier",
           # draft.4
           "per-attempt-delta", "forget-rejected-delta", "forget-discarded-delta", "reset-after-recovery",
           "reserve-without-certification", "no-defect-allowance",
           # draft.4, after the adversarial review (the review's own five, and the defect it found)
           "forget-unkept-delta", "reset-on-improvement", "launder-on-check", "release-drops-cert", "no-guards",
           "fallback-ignores-seed-delta"]
# A draft.4 mutant differs from the protocol only when its dimension is non-zero somewhere in the sweep.
NEEDS = {"per-attempt-delta": "A", "forget-rejected-delta": "A", "forget-discarded-delta": "A",
         "reset-after-recovery": "A", "reserve-without-certification": "CERT", "no-defect-allowance": "DDEF",
         "forget-unkept-delta": "A", "reset-on-improvement": "A", "launder-on-check": "A",
         "release-drops-cert": "CERT", "no-guards": "A", "fallback-ignores-seed-delta": "A"}
# Under fault injection each of these must break J on its own (J alone is checked)
FI_MUTANTS = ["per-attempt-delta", "forget-rejected-delta", "forget-discarded-delta", "reset-after-recovery",
              "no-defect-allowance", "forget-unkept-delta", "reset-on-improvement", "launder-on-check",
              "fallback-ignores-seed-delta"]


def applicable(m, params):
    return m not in NEEDS or any(kw.get(NEEDS[m], 0) > 0 for kw in params)


# the draft.4 dimensions: failure allowance A, certification cost CERT, verifier defect allowance DDEF.
# With A = CERT = DDEF = 0 the model is exactly the draft.3 model.
NEW_DIMS = [dict(A=a, CERT=ce, DDEF=dd) for a in (0, 1, 2) for ce in (0, 1) for dd in (0, 1)]
PARAMS = [dict(B=b, costs=c, cv=cv, **nd) for b in range(0, 10) for c in [(1,), (1, 2), (2, 3)] for cv in (1, 2)
          for nd in NEW_DIMS]
# --extended: larger budgets, more error levels and requirement thresholds
PARAMS_EXT = [dict(B=b, costs=c, cv=cv, E0=e0, EREQ=er, **nd) for b in range(0, 17)
              for c in [(1,), (1, 2), (1, 3), (2, 3)]
              for cv in (1, 2) for e0 in (2, 3, 4, 5) for er in (0, 1, 2) if er < e0 for nd in NEW_DIMS]


def params_tlc(maxb, maxa, maxcert, maxddef, fi=0):
    """Exactly the parameter ranges CoordinatorProtocol.tla's Init chooses from (fi: the constant Faults)."""
    return [dict(B=b, E0=e0, EREQ=er, costs=c, cv=cv, A=a, CERT=ce, DDEF=dd, FI=fi)
            for b in range(0, maxb + 1) for e0 in (2, 3, 4) for er in (0, 1)
            for c in [(1,), (1, 2), (2, 3)] for cv in (1, 2)
            for a in range(0, maxa + 1) for ce in range(0, maxcert + 1) for dd in range(0, maxddef + 1)]


def count_states(params, mut=frozenset()):
    """Total distinct states over a parameter list (TLC's count when params are state variables)."""
    return sum(explore(Params(**kw), mut)["states"] for kw in params)


def with_fi(params):
    return [dict(kw, FI=1) for kw in params]


def find(m, params, only=None):
    """The first parameter set in which mutant m breaks a checked invariant, with its shortest trace."""
    for kw in params:
        p = Params(**kw)
        r = explore(p, frozenset([m]), only)
        if r["violations"] or r["deadlocks"] or r["cycle"]:
            if r["violations"]:
                inv, s = r["violations"][0]
                found = {"params": kw, "invariant": inv, "trace": trace(r, s), "state": PH[s[0]]}
                # the first (shortest) violation of each invariant in this parameter set
                first = {}
                for name, st in r["violations"]:
                    first.setdefault(name.split()[0], st)
                found["by_invariant"] = {k: trace(r, st) for k, st in first.items()}
            elif r["deadlocks"]:
                s = r["deadlocks"][0]
                found = {"params": kw, "invariant": "no deadlock", "trace": trace(r, s), "state": PH[s[0]]}
            else:
                found = {"params": kw, "invariant": "termination", "trace": [], "state": "cycle"}
            return found
    return None


def run_all(params=None, mutants=None, fi_mutants=None):
    params = params or PARAMS
    report = {"protocol": [], "mutants": {}}
    total = 0
    ok = True
    for kw in params:
        p = Params(**kw)
        r = explore(p)
        total += r["states"]
        entry = {"params": kw, "states": r["states"], "violations": len(r["violations"]),
                 "deadlocks": len(r["deadlocks"]), "cycle": r["cycle"] is not None}
        report["protocol"].append(entry)
        if r["violations"] or r["deadlocks"] or r["cycle"]:
            ok = False
            v = r["violations"][0] if r["violations"] else None
            print("PROTOCOL FAILS", kw, v[0] if v else "", trace(r, v[1]) if v else r["deadlocks"][:1], file=sys.stderr)
    report["protocol_states_total"] = total
    report["protocol_ok"] = ok
    for m in (MUTANTS if mutants is None else mutants):
        if not applicable(m, params):
            report.setdefault("not_applicable", []).append(m)
            continue
        report["mutants"][m] = find(m, params)
    # fault injection: J must hold for the protocol, and each FI mutant must break J alone
    fparams = with_fi(params)
    ftotal, fok = 0, True
    for kw in fparams:
        r = explore(Params(**kw))
        ftotal += r["states"]
        if r["violations"] or r["deadlocks"] or r["cycle"]:
            fok = False
            v = r["violations"][0] if r["violations"] else None
            print("PROTOCOL FAILS UNDER FAULTS", kw, v[0] if v else "", trace(r, v[1]) if v else r["deadlocks"][:1],
                  file=sys.stderr)
    report["faults_states_total"] = ftotal
    report["faults_ok"] = fok
    report["fi_mutants"] = {}
    for m in (FI_MUTANTS if fi_mutants is None else fi_mutants):
        if not applicable(m, params):
            continue
        report["fi_mutants"][m] = find(m, fparams, only=("J",))
    return report


def all_caught(rep):
    return all(rep["mutants"].values()) and all(rep["fi_mutants"].values())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--extended", action="store_true")
    ap.add_argument("--tlc", metavar="MAXB,MAXA,MAXCERT,MAXDDEF",
                    help="explore exactly CoordinatorProtocol.tla's ranges for these constants")
    a = ap.parse_args()
    t0 = time.time()
    if a.tlc:
        consts = [int(x) for x in a.tlc.split(",")]
        prm = params_tlc(*consts)
        rep = run_all(prm)
    else:
        rep = run_all(PARAMS_EXT if a.extended else PARAMS)
    rep["seconds"] = round(time.time() - t0, 1)
    print(f"protocol: {len(rep['protocol'])} parameter sets, {rep['protocol_states_total']} states, "
          f"all invariants hold: {rep['protocol_ok']}  ({rep['seconds']}s incl. mutants and fault injection)")
    print(f"fault injection: {rep['faults_states_total']} states, I1b, I7, J, I6 hold, no deadlock, acyclic: "
          f"{rep['faults_ok']}")

    def show(m, f, tag=""):
        if f:
            print(f"mutant {m:30s}{tag} caught: {f['invariant']}  via {' -> '.join(f['trace'])}  params {f['params']}")
            for k, tr in f.get("by_invariant", {}).items():
                if not f["invariant"].startswith(k + " "):
                    print(f"{'':38s} also {k}: {' -> '.join(tr)}")
        else:
            print(f"mutant {m:30s}{tag} NOT CAUGHT")
    for m, f in rep["mutants"].items():
        show(m, f)
    for m, f in rep["fi_mutants"].items():
        show(m, f, " [faults, J alone]")
    for m in rep.get("not_applicable", []):
        print(f"mutant {m:30s} not applicable: {NEEDS[m]} = 0 throughout, so it coincides with the protocol")
    if a.json:
        json.dump(rep, open(a.json, "w"), indent=1, default=str)
    sys.exit(0 if rep["protocol_ok"] and rep["faults_ok"] and all_caught(rep) else 1)
