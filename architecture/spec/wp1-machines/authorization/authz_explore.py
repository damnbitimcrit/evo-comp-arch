"""Exhaustive explicit-state explorer for the wp1 authorization monitor.

Second, hand-written encoding of the transition relation in AuthzMonitor.tla
(same directory). For equal constants the two must find exactly the same number
of distinct states; run_tlc.py runs both and compares. Sources and the
abstraction are in README.md.

    python3 architecture/spec/wp1-machines/authorization/authz_explore.py           # whole suite
    python3 architecture/spec/wp1-machines/authorization/authz_explore.py --quick   # skip NEv = 2 pass runs
    python3 architecture/spec/wp1-machines/authorization/authz_explore.py --json OUT

State (mirrors the TLA+ VARIABLES, in order):
  (retry, cur, ev, haz, dev, hints, logFree, rq, eff, sent, dep, rogue, acc)
  ev    tuple over events of (st, cls, nreq, cact, abrt, floor, flog, late, unrec)
  haz   (unm, lock) ground truth of the event's target's guest-side hazards
  hints frozenset of (p, e, pr, v): the hints the monitor holds
  rq    (st, ch, pf, act, eid, wf, cl, dN, g, hs, intent, tg, ha), dN over PREDS order
  acc   ghost: frozenset of every hint accepted for the current event

Termination (Resub "bounded" or "deny-only") is shown by a ranking function
checked on every edge: each non-stuttering transition strictly decreases rank()
lexicographically, so the graph has no cycle and every behaviour is finite. No
deadlock: every state with no successor is Terminated. Under Resub "unbounded"
the graph has cycles, and liveness() checks EventsClose under fairness instead.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from collections import deque

PREDS = ("unm", "lock", "rel")
PI = {p: i for i, p in enumerate(PREDS)}
ACTS = ("PASS", "PATCH", "RELEASE")
CHANS = ("c1", "c2")
KLASSES = ("rules", "tier2")
BIND = {"c1": "rules", "c2": "tier2"}
CLASSES = ("FAULT", "EPOCH")
F, T = False, True

NODN = ("-", "-", "-")
NORQ = ("NONE", "c1", "rules", "PASS", 0, True, False, NODN, "-", frozenset(), False, "S", frozenset())
RST, RCH, RPF, RACT, REID, RWF, RCL, RDN, RG, RHS, RINT, RTG, RHA = range(13)
EST, ECLS, ENREQ, ECACT, EABRT, EFLOOR, EFLOG, ELATE, EUNREC = range(9)
EVINIT = ("none", "-", 0, "-", F, F, F, F, F)
HAZNONE = (F, F)
STAGEPOT = {"NONE": 0, "WRITTEN": 1, "INTENT": 2, "DECIDED": 3, "DERIVED": 4, "MATCHED": 5}
CANCELLABLE = ("NONE", "MATCHED", "DERIVED", "DECIDED")

# The main configuration: every fix applied (README sections 4 and 6).
FIXED = dict(NEv=2, MaxReq=2, LogCap=4, Pol="two-form-n", Timer="cancel", Quiesce="drain",
             LateHint="ignore", AbortRel="ec", OutLog="reserved", FloorLog="reserved",
             Target="request", Resub="bounded")
# Revision 1's main configuration, kept to show that revision 2 leaves its relation unchanged.
LEGACY = dict(Pol="two-form", Timer="atomic", Target="none")


class Cfg:
    def __init__(self, mut=(), **kw):
        d = dict(FIXED)
        d.update(kw)
        self.__dict__.update(d)
        self.mut = frozenset(mut)
        patch = {
            "two-form": (("absent", "unm", 2), ("unraised", "lock", 2)),
            "two-form-n": (("absent", "unm", 2), ("unraisedn", "lock", 2)),
            "af-single": (("absent", "unm", 2),),
            "af-single-lock": (("absent", "unm", 2), ("absent", "lock", 2)),
            "guest-ok": (("absent", "unm", 2), ("absent", "lock", 0)),
        }[self.Pol]
        rel = (("absent", "rel", 2),)
        # rule: (act, cls, who, conds)
        self.spec_rules = [("PASS", "FAULT", frozenset(KLASSES), ()),
                           ("PATCH", "FAULT", frozenset({"tier2"}), patch),
                           ("RELEASE", "EPOCH", frozenset({"rules"}), rel)]
        self.impl_rules = [("PASS", "FAULT", frozenset(KLASSES), ()),
                           ("PATCH", "FAULT", frozenset({"tier2"}), patch),
                           ("RELEASE", "EPOCH", frozenset({"rules"}), () if "release-unchecked" in self.mut else rel)]
        if "present-rule" in self.mut:
            self.impl_rules.append(("PATCH", "FAULT", frozenset({"tier2"}), (("present", "lock", 2),)))
        self._lattice = None

    def consts(self):
        return {k: getattr(self, k) for k in FIXED} | {"Mut": sorted(self.mut)}


# --- policy evaluation (AF 3.4, 3.6; GT 3.2) -------------------------------------------
def matching(rules, cls, a, k):
    return [r for r in rules if r[0] == a and r[1] == cls and k in r[2]]


def need_set(c, cls, a, k):
    return {cd[1] for r in matching(c.impl_rules, cls, a, k) for cd in r[3]}


def raised(p, g, hs):
    return any(h[0] == p and h[3] == "RAISE" for h in hs) or (p == "lock" and g == "RAISE")


def lowered(p, hs):
    return any(h[0] == p and h[3] == "ABSENT" for h in hs)


def impl_cond(c, cd, dN, g, hs, cl):
    f, p, tl = cd
    d = "A" if ("trust-claimed" in c.mut and cl) else dN[PI[p]]
    if f == "absent":
        return (not raised(p, g, hs)) and (
            d == "A"
            or ("hint-absent" in c.mut and lowered(p, hs))
            or ("unknown-as-absent" in c.mut and d == "U")
            or ("present-as-absent" in c.mut and d == "P")
            or (tl == 0 and p == "lock" and g == "CLAIM" and d != "P"))
    if f == "unraised":
        return not raised(p, g, hs)
    if f == "unraisedn":
        return not raised(p, g, hs) and d != "P"
    if f == "present":
        return raised(p, g, hs) or d == "P"
    raise ValueError(f)


def impl_allows(c, cls, a, k, dN, g, hs, cl):
    m = matching(c.impl_rules, cls, a, k)
    if any(all(impl_cond(c, cd, dN, g, hs, cl) for cd in r[3]) for r in m):
        return True
    return "default-allow" in c.mut and not m


def spec_cond(cd, dN, g, hs):
    f, p, tl = cd
    d = dN[PI[p]]
    if f == "absent":
        return (not raised(p, g, hs)) and (d == "A" or (tl == 0 and p == "lock" and g == "CLAIM" and d != "P"))
    if f == "unraised":
        return not raised(p, g, hs)
    if f == "unraisedn":
        return not raised(p, g, hs) and d != "P"
    raise ValueError(f)


def spec_allows(c, cls, a, k, dN, g, hs):
    return any(all(spec_cond(cd, dN, g, hs) for cd in r[3]) for r in matching(c.spec_rules, cls, a, k))


def grant_preds(c, cls, a, k, tls):
    return {cd[1] for r in matching(c.spec_rules, cls, a, k) for cd in r[3] if cd[0] == "absent" and cd[2] in tls}


# --- state helpers ----------------------------------------------------------------------
def set_ev(ev, i, rec):
    return ev[:i] + (rec,) + ev[i + 1:]


_EVK = {"st": EST, "cls": ECLS, "nreq": ENREQ, "cact": ECACT, "abrt": EABRT, "floor": EFLOOR,
        "flog": EFLOG, "late": ELATE, "unrec": EUNREC}
_RQK = {"st": RST, "ch": RCH, "pf": RPF, "act": RACT, "eid": REID, "wf": RWF, "cl": RCL,
        "dN": RDN, "g": RG, "hs": RHS, "intent": RINT, "tg": RTG, "ha": RHA}


def upd(rec, **kw):
    lst = list(rec)
    for k, v in kw.items():
        lst[_EVK[k]] = v
    return tuple(lst)


def rq_set(rq, **kw):
    lst = list(rq)
    for k, v in kw.items():
        lst[_RQK[k]] = v
    return tuple(lst)


def mon_rel(s):
    return s[10] == "UNC" or s[8] != "HELD"


def rel_haz(s):
    return mon_rel(s) or (s[0] == "ONCE" and s[9] >= 1)


def haz_of(s, p):
    return rel_haz(s) if p == "rel" else s[3][PI[p]]


def haz_at(s, p, t):
    """Ground truth at target t; the other target O is never marked patch-tolerant."""
    if p == "unm" and t == "O":
        return True
    return haz_of(s, p)


def der_t(c, rq):
    """The target derive() reads: the request's under Target "request", else the event's."""
    return rq[RTG] if c.Target == "request" else "S"


def d_opts(s, p, t):
    if p == "unm":
        return ("P", "U") if haz_at(s, "unm", t) else ("A", "U")
    if p == "lock":
        return ("P", "U")
    return ("P", "U") if mon_rel(s) else ("A", "U")


def is_open(s):
    cur = s[1]
    return cur > 0 and s[2][cur - 1][EST] == "open"


def cls_of(s):
    cur = s[1]
    return s[2][cur - 1][ECLS] if cur > 0 else "-"


def k_of(c, rq):
    return rq[RPF] if "trust-proposer-field" in c.mut else BIND[rq[RCH]]


def terminated(s, c):
    return s[1] == c.NEv and s[2][c.NEv - 1][EST] == "closed" and s[7][RST] == "NONE"


def deny_lf(lf):
    return lf - 1 if lf > 0 else 0


def out_ok(c, lf):
    return c.OutLog == "reserved" or lf > 0


def out_lf(c, lf):
    return lf if c.OutLog == "reserved" else (lf - 1 if lf > 0 else lf)


def fl_ok(c, lf):
    return c.FloorLog == "reserved" or lf > 0


def fl_lf(c, lf):
    return lf if c.FloorLog == "reserved" else (lf - 1 if lf > 0 else lf)


def cleared(c, hs):
    return hs if "hint-persists" in c.mut else frozenset()


def initial_states(c):
    ev = tuple(EVINIT for _ in range(c.NEv))
    return [(r, 0, ev, HAZNONE, F, frozenset(), lf, NORQ, "HELD", 0, "UNC", F, frozenset())
            for r in ("ONCE", "RESEND") for lf in range(0, c.LogCap + 1)]


# --- transition relation ----------------------------------------------------------------
def abort(c, s, s2, lw):
    retry, cur, ev, haz, dev, hints, lf, rq, eff, sent, dep, rogue, acc = s
    cls = cls_of(s)
    e = ev[cur - 1]
    lf1 = out_lf(c, lf)
    rec = out_ok(c, lf)
    flt = cls == "FAULT" and "abort-no-floor" not in c.mut
    flok = fl_ok(c, lf1)
    dofl = flt and (flok or "floor-needs-log" not in c.mut)
    close_it = flt and e[EST] == "open"
    neff = "INDOUBT" if (rq[RACT] == "RELEASE" and c.AbortRel == "ec" and retry == "ONCE") else eff
    nlf = fl_lf(c, lf1) if dofl else lf1
    ne = upd(e, abrt=T, unrec=e[EUNREC] or not rec, late=e[ELATE] or lw, floor=e[EFLOOR] or dofl,
             flog=e[EFLOG] or (dofl and flok), st="closed" if close_it else e[EST],
             nreq=0 if close_it else e[ENREQ])
    nev = set_ev(ev, cur - 1, ne)
    if close_it:
        haz, dev, hints, acc = HAZNONE, F, cleared(c, hints), cleared(c, acc)
    return (retry, cur, nev, haz, dev, hints, nlf, NORQ, neff, s2, dep, rogue, acc)


def deadline_enabled(c, s):
    cur, ev, rq = s[1], s[2], s[7]
    if not is_open(s):
        return False
    st = rq[RST]
    if c.Timer == "atomic" and st != "NONE":
        return False
    if c.Timer == "cancel" and st not in CANCELLABLE:
        return False
    if "deadline-after-proposers" in c.mut and ev[cur - 1][ENREQ] != c.MaxReq:
        return False
    return True


def successors(s, c):
    retry, cur, ev, haz, dev, hints, lf, rq, eff, sent, dep, rogue, acc = s
    M = c.mut
    out = []
    idle = rq[RST] == "NONE"
    op = is_open(s)
    cls = cls_of(s)

    # Open(c)
    if cur < c.NEv and (cur == 0 or ev[cur - 1][EST] == "closed") and idle:
        for kl in CLASSES:
            nev = set_ev(ev, cur, upd(EVINIT, st="open", cls=kl))
            hz_opts = [(a, b) for a in (F, T) for b in (F, T)] if kl == "FAULT" else [HAZNONE]
            for hz in hz_opts:
                out.append((f"Open({kl})", (retry, cur + 1, nev, hz, dev, cleared(c, hints), lf, rq, eff, sent,
                                            dep, rogue, cleared(c, acc))))

    # Receive(ch, pf, a, eid, tg, wf, cl)
    if (op and idle and (c.Resub == "unbounded" or ev[cur - 1][ENREQ] < c.MaxReq)
            and not (c.Resub == "deny-only" and ev[cur - 1][EABRT])):
        nev = ev if c.Resub == "unbounded" else set_ev(ev, cur - 1, upd(ev[cur - 1], nreq=ev[cur - 1][ENREQ] + 1))
        tgs = ("S",) if c.Target == "none" else ("S", "O")
        for ch, pf, a, eid, tg, wf, cl in itertools.product(CHANS, KLASSES, ACTS, range(c.NEv + 1), tgs,
                                                             (F, T), (F, T)):
            k = pf if "trust-proposer-field" in M else BIND[ch]
            ok = ((wf or "malformed-ok" in M) and (pf == BIND[ch] or "trust-proposer-field" in M)
                  and (eid == cur or "no-event-check" in M)
                  and (bool(matching(c.impl_rules, cls, a, k)) or "default-allow" in M))
            lbl = f"Receive({ch},{pf},{a},{eid},{tg},{wf},{cl})"
            if ok:
                nrq = ("MATCHED", ch, pf, a, eid, wf, cl, NODN, "-", frozenset(), F, tg, frozenset())
                out.append((lbl, (retry, cur, nev, haz, dev, hints, lf, nrq, eff, sent, dep, rogue, acc)))
            else:
                out.append((lbl, (retry, cur, nev, haz, dev, hints, deny_lf(lf), rq, eff, sent, dep, rogue, acc)))

    st = rq[RST]
    if st == "MATCHED":
        need = need_set(c, cls, rq[RACT], k_of(c, rq))
        t = der_t(c, rq)
        opts = [d_opts(s, p, t) if p in need else ("-",) for p in PREDS]
        gopts = ("NONE", "RAISE", "CLAIM") if "lock" in need else ("-",)
        for dN in itertools.product(*opts):
            for g in gopts:
                out.append(("Derive", (retry, cur, ev, haz, dev, hints, lf, rq_set(rq, st="DERIVED", dN=dN, g=g),
                                       eff, sent, dep, rogue, acc)))
    elif st == "DERIVED":
        if impl_allows(c, cls, rq[RACT], k_of(c, rq), rq[RDN], rq[RG], hints, rq[RCL]):
            out.append(("Decide", (retry, cur, ev, haz, dev, hints, lf, rq_set(rq, st="DECIDED", hs=hints, ha=acc),
                                   eff, sent, dep, rogue, acc)))
        else:
            nh = frozenset() if "hint-cleared-on-deny" in M else hints
            out.append(("Decide", (retry, cur, ev, haz, dev, nh, deny_lf(lf), NORQ, eff, sent, dep, rogue, acc)))
    elif st == "DECIDED":
        need = 2 if c.OutLog == "reserved" else 1
        if lf >= need:
            out.append(("LogIntent", (retry, cur, ev, haz, dev, hints, lf - need, rq_set(rq, st="INTENT", intent=T),
                                      eff, sent, dep, rogue, acc)))
        elif "write-before-log" in M:
            out.append(("LogIntent", (retry, cur, ev, haz, dev, hints, lf, rq_set(rq, st="INTENT"),
                                      eff, sent, dep, rogue, acc)))
        else:
            out.append(("LogIntent", (retry, cur, ev, haz, dev, hints, deny_lf(lf), NORQ, eff, sent, dep, rogue, acc)))
    elif st == "INTENT":
        if ((c.Timer == "recheck" and ev[cur - 1][EST] != "open") or
                (c.LateHint == "recheck" and not impl_allows(c, cls, rq[RACT], k_of(c, rq), rq[RDN], rq[RG], hints,
                                                            rq[RCL]))):
            out.append(("Write[recheck-deny]", (retry, cur, ev, haz, dev, hints, out_lf(c, lf), NORQ, eff, sent, dep,
                                                rogue, acc)))
        else:
            rel = rq[RACT] == "RELEASE"
            nsent = min(sent + 1, 2) if rel else sent
            lw = ev[cur - 1][EST] != "open"
            nev = set_ev(ev, cur - 1, upd(ev[cur - 1], late=T)) if lw else ev
            out.append(("Write[ok]", (retry, cur, nev, haz, dev, hints, lf, rq_set(rq, st="WRITTEN"), eff, nsent, dep,
                                      rogue, acc)))
            for s2 in sorted({sent, min(sent + 1, 2)} if rel else {sent}):
                out.append((f"Write[fail,sent={s2}]", abort(c, s, s2, lw)))
    elif st == "WRITTEN":
        e = ev[cur - 1]
        ne = upd(e, cact=rq[RACT], unrec=e[EUNREC] or not out_ok(c, lf), st="closed", nreq=0)
        neff = "RELEASED" if rq[RACT] == "RELEASE" else eff
        out.append(("ReadBack[ok]", (retry, cur, set_ev(ev, cur - 1, ne), HAZNONE, F, cleared(c, hints),
                                     out_lf(c, lf), NORQ, neff, sent, dep, rogue, cleared(c, acc))))
        out.append(("ReadBack[fail]", abort(c, s, sent, False)))

    # Deadline
    if deadline_enabled(c, s):
        flt = cls == "FAULT" or "epoch-floor" in M
        flok = fl_ok(c, lf)
        dofl = flt and "no-floor" not in M and (flok or "floor-needs-log" not in M)
        lf1 = fl_lf(c, lf) if dofl else lf
        cncl = c.Timer == "cancel" and not idle
        e = ev[cur - 1]
        ne = upd(e, st="closed", nreq=0, floor=e[EFLOOR] or dofl, flog=e[EFLOG] or (dofl and flok))
        out.append(("Deadline", (retry, cur, set_ev(ev, cur - 1, ne), HAZNONE, F, cleared(c, hints),
                                 deny_lf(lf1) if cncl else lf1, NORQ if cncl else rq, eff, sent, dep, rogue,
                                 cleared(c, acc))))

    # Hint(p, e, pr, v)
    if op:
        hp = ("unm", "lock") if cls == "FAULT" else ("rel",)
        for p in PREDS:
            if p not in hp:
                continue
            for e_ in range(c.NEv + 1):
                for pr in ("S", "U"):
                    for v in ("RAISE", "ABSENT"):
                        if not ("hint-unbound" in M or (e_ == cur and pr == "S")):
                            continue
                        if not (v == "RAISE" or "hint-absent" in M):
                            continue
                        h = (p, e_, pr, v)
                        if h in hints and h in acc:
                            continue  # stuttering
                        out.append((f"Hint({p},{e_},{pr},{v})",
                                    (retry, cur, ev, haz, dev, hints | {h}, lf, rq, eff, sent, dep, rogue, acc | {h})))

    # ConcWrite
    if (c.Quiesce == "vcpus" or "no-quiesce" in M) and op and cls == "FAULT" and not dev:
        out.append(("ConcWrite", (retry, cur, ev, (T, haz[1]), T, hints, lf, rq, eff, sent, dep, rogue, acc)))
    # TxnCommit
    if dep == "UNC" and not op and idle:
        out.append(("TxnCommit", (retry, cur, ev, haz, dev, hints, lf, rq, eff, sent, "COM", rogue, acc)))
    # ProposerWrite
    if "proposer-writes" in M and op and not rogue:
        out.append(("ProposerWrite", (retry, cur, ev, haz, dev, hints, lf, rq, eff, sent, dep, T, acc)))
    return out


def rank(s, c):
    retry, cur, ev, haz, dev, hints, lf, rq, eff, sent, dep, rogue, acc = s
    sto = 0 if cur == 0 else {"open": 1, "closed": 0, "none": 2}[ev[cur - 1][EST]]
    nreq = ev[cur - 1][ENREQ] if cur > 0 else 0
    m = (c.MaxReq - nreq) * 7 + STAGEPOT[rq[RST]]
    return (c.NEv - cur, sto, 1 if dep == "UNC" else 0, m, 64 - len(hints), 64 - len(acc),
            0 if dev else 1, 0 if rogue else 1)


# --- invariants (AuthzMonitor.tla, same names) ------------------------------------------
def _allowed(s):
    return s[7][RST] in ("DECIDED", "INTENT", "WRITTEN")


def _atwrite(s):
    return s[7][RST] in ("INTENT", "WRITTEN")


def inv_TypeOK(s, c):
    return s[5] <= s[12] and s[7][RTG] in ("S", "O")


def inv_I1(s, c):
    return not s[11]


def inv_OUT(s, c):
    return all(not e[EUNREC] for e in s[2])


def inv_I1mC(s, c):
    return all(not (e[EUNREC] and e[ECACT] != "-") for e in s[2])


def inv_FLOG(s, c):
    return all(not e[EFLOOR] or e[EFLOG] for e in s[2])


def inv_I2(s, c):
    rq = s[7]
    return not _allowed(s) or (rq[RWF] and bool(matching(c.spec_rules, cls_of(s), rq[RACT], BIND[rq[RCH]])))


def inv_I3(s, c):
    rq = s[7]
    kb = BIND[rq[RCH]]
    return not _allowed(s) or (rq[RPF] == kb and spec_allows(c, cls_of(s), rq[RACT], kb, rq[RDN], rq[RG], rq[RHS]))


def inv_I4(s, c):
    rq = s[7]
    if not _allowed(s):
        return True
    return all(rq[RDN][PI[p]] not in ("U", "-") for p in grant_preds(c, cls_of(s), rq[RACT], BIND[rq[RCH]], {2}))


def inv_I5(s, c):
    rq = s[7]
    return not _allowed(s) or impl_allows(c, cls_of(s), rq[RACT], k_of(c, rq), rq[RDN], rq[RG], frozenset(), rq[RCL])


ORD = {"A": 0, "U": 1, "P": 2}
GVALS = ("NONE", "RAISE", "CLAIM")


def lattice_ok(c):
    """AF 3.4: for e <= e' componentwise, Allowed(e') is a subset of Allowed(e), where e is the derived
    vector, the guest datum (any value <= RAISE) and the hint set together (I5L2)."""
    if c._lattice is None:
        hsets = [frozenset((p, 1, "S", "RAISE") for p in sub)
                 for n in range(4) for sub in itertools.combinations(PREDS, n)]
        vecs = list(itertools.product("AUP", repeat=3))
        dpairs = [(d1, d2) for d1 in vecs for d2 in vecs if all(ORD[x] <= ORD[y] for x, y in zip(d1, d2))]
        gpairs = [(g1, g2) for g1 in GVALS for g2 in GVALS if g1 == g2 or g2 == "RAISE"]
        hpairs = [(h1, h2) for h1 in hsets for h2 in hsets if h1 <= h2]
        ok = True
        for cls, a, k, cl in itertools.product(CLASSES, ACTS, KLASSES, (F, T)):
            for (d1, d2), (g1, g2), (h1, h2) in itertools.product(dpairs, gpairs, hpairs):
                if impl_allows(c, cls, a, k, d2, g2, h2, cl) and not impl_allows(c, cls, a, k, d1, g1, h1, cl):
                    ok = False
                    break
            if not ok:
                break
        c._lattice = ok
    return c._lattice


def inv_I5L2(s, c):
    return lattice_ok(c)


def inv_I6(s, c):
    return not _atwrite(s) or s[7][RINT]


def inv_I7(s, c):
    rq = s[7]
    return rq[RST] != "INTENT" or all(not (rq[RDN][PI[p]] == "A" and haz_at(s, p, rq[RTG])) for p in PREDS)


def inv_I8(s, c):
    rq = s[7]
    return (rq[RST] == "NONE" or rq[REID] == s[1]) and all(not e[ELATE] for e in s[2])


def inv_I9(s, c):
    for e in s[2]:
        if e[EST] == "closed" and e[ECLS] == "FAULT" and not (e[ECACT] != "-" or e[EFLOOR]):
            return False
        if e[EFLOOR] and e[ECACT] != "-":
            return False
        if e[ECLS] == "EPOCH" and e[EFLOOR]:
            return False
    return True


def inv_AB(s, c):
    return all(not (e[EABRT] and e[ECLS] == "FAULT") or e[EFLOOR] for e in s[2])


def inv_H1(s, c):
    op = is_open(s)
    return all(op and h[1] == s[1] and h[2] == "S" and h[3] == "RAISE" for h in s[5])


def inv_G1(s, c):
    rq = s[7]
    return not _allowed(s) or impl_allows(c, cls_of(s), rq[RACT], k_of(c, rq), rq[RDN], "NONE", frozenset(), rq[RCL])


def inv_VETO(s, c):
    rq = s[7]
    return not (_allowed(s) and rq[RACT] == "PATCH") or not raised("lock", rq[RG], rq[RHS])


def inv_VETO2(s, c):
    rq = s[7]
    return not (_allowed(s) and rq[RACT] == "PATCH") or not raised("lock", rq[RG], rq[RHA])


def inv_VETO_N(s, c):
    rq = s[7]
    return not (_allowed(s) and rq[RACT] == "PATCH") or rq[RDN][PI["lock"]] != "P"


def inv_NUG(s, c):
    rq = s[7]
    if rq[RST] != "INTENT":
        return True
    return all(not haz_at(s, p, rq[RTG]) for p in grant_preds(c, cls_of(s), rq[RACT], BIND[rq[RCH]], {0, 2}))


def inv_REL(s, c):
    rq = s[7]
    return not (rq[RST] == "INTENT" and rq[RACT] == "RELEASE") or not rel_haz(s)


def inv_ONCE(s, c):
    return s[0] != "ONCE" or s[9] <= 1


def inv_AUTH(s, c):
    if s[11]:
        return False
    rq = s[7]
    if not _atwrite(s):
        return True
    kb = BIND[rq[RCH]]
    cur = s[1]
    return (rq[RINT] and rq[RWF] and rq[RPF] == kb and rq[REID] == cur and s[2][cur - 1][EST] == "open"
            and spec_allows(c, cls_of(s), rq[RACT], kb, rq[RDN], rq[RG], rq[RHS]))


def inv_AUTH2(s, c):
    rq = s[7]
    return not _atwrite(s) or spec_allows(c, cls_of(s), rq[RACT], BIND[rq[RCH]], rq[RDN], rq[RG], rq[RHA])


def inv_DL(s, c):
    if not (is_open(s) and s[7][RST] not in ("INTENT", "WRITTEN")):
        return True
    return deadline_enabled(c, s)


def wit_NoPatch(s, c):
    return all(e[ECACT] != "PATCH" for e in s[2])


def wit_NoRelease(s, c):
    return all(e[ECACT] != "RELEASE" for e in s[2])


def wit_NoFloor(s, c):
    return all(not e[EFLOOR] for e in s[2])


def wit_NoHintDecisive(s, c):
    rq = s[7]
    if rq[RST] != "DERIVED":
        return True
    kb = BIND[rq[RCH]]
    return not (spec_allows(c, cls_of(s), rq[RACT], kb, rq[RDN], rq[RG], frozenset())
                and not spec_allows(c, cls_of(s), rq[RACT], kb, rq[RDN], rq[RG], s[5]))


INVARIANTS = {n: f for n, f in [
    ("TypeOK", inv_TypeOK), ("I1", inv_I1), ("OUT", inv_OUT), ("I1mC", inv_I1mC), ("FLOG", inv_FLOG),
    ("I2", inv_I2), ("I3", inv_I3), ("I4", inv_I4), ("I5", inv_I5), ("I5L2", inv_I5L2), ("I6", inv_I6),
    ("I7", inv_I7), ("I8", inv_I8), ("I9", inv_I9), ("AB", inv_AB), ("H1", inv_H1), ("G1", inv_G1),
    ("VETO", inv_VETO), ("VETO2", inv_VETO2), ("VETO_N", inv_VETO_N), ("NUG", inv_NUG), ("REL", inv_REL),
    ("ONCE", inv_ONCE), ("AUTH", inv_AUTH), ("AUTH2", inv_AUTH2), ("DL", inv_DL),
    ("NoPatch", wit_NoPatch), ("NoRelease", wit_NoRelease), ("NoFloor", wit_NoFloor),
    ("NoHintDecisive", wit_NoHintDecisive)]}
ALL_INV = ["TypeOK", "I1", "OUT", "I1mC", "FLOG", "I2", "I3", "I4", "I5", "I5L2", "I6", "I7", "I8", "I9", "AB",
           "H1", "G1", "VETO", "VETO2", "VETO_N", "NUG", "REL", "ONCE", "AUTH", "AUTH2", "DL"]
# Revision 1's invariants that are meant to hold under its readings (DL and VETO_N are the
# review's points against those readings).
LEGACY_INV = [i for i in ALL_INV if i not in ("DL", "VETO_N")]


def act_VetoAtWrite(s, t, c):
    rq = s[7]
    if rq[RST] == "INTENT" and t[7][RST] == "WRITTEN" and rq[RACT] == "PATCH":
        return not raised("lock", rq[RG], s[5])
    return True


ACTION_PROPS = {"VetoAtWrite": act_VetoAtWrite}


# --- search -------------------------------------------------------------------------------
def explore(c, invs=(), props=(), stop=False):
    """BFS over every reachable state. Returns counts, the first violation per
    invariant (with a shortest trace when stop=True), deadlocks and rank errors."""
    t0 = time.time()
    parent = {}
    q = deque()
    viol = {}
    inv_fns = [(n, INVARIANTS[n]) for n in invs]
    prop_fns = [(n, ACTION_PROPS[n]) for n in props]
    check_rank = c.Resub != "unbounded"

    def check(st):
        for n, f in inv_fns:
            if n not in viol and not f(st, c):
                viol[n] = st
                return True
        return False

    stopped = False
    for s0 in initial_states(c):
        if s0 not in parent:
            parent[s0] = None
            q.append(s0)
            if check(s0) and stop:
                stopped = True
                break
    deadlocks, rank_err, edges = [], [], 0
    while q and not stopped:
        s = q.popleft()
        succ = [(lbl, t) for lbl, t in successors(s, c) if t != s]
        if not succ and not terminated(s, c):
            deadlocks.append(s)
        rs = rank(s, c) if check_rank else None
        for lbl, t in succ:
            edges += 1
            if check_rank and not rank(t, c) < rs:
                rank_err.append((s, lbl, t))
            for n, f in prop_fns:
                if n not in viol and not f(s, t, c):
                    viol[n] = ("edge", s, lbl, t)
                    if stop:
                        stopped = True
            if t not in parent:
                parent[t] = (s, lbl)
                q.append(t)
                if check(t) and stop:
                    stopped = True
            if stopped:
                break
    res = {"states": len(parent), "complete": not stopped, "violations": {}, "deadlocks": len(deadlocks),
           "rank_errors": len(rank_err), "edges": edges, "seconds": round(time.time() - t0, 1)}
    for n, v in viol.items():
        if isinstance(v, tuple) and v and v[0] == "edge":
            _, s, lbl, t = v
            res["violations"][n] = trace(parent, s) + [lbl]
        else:
            res["violations"][n] = trace(parent, v)
    if deadlocks:
        res["deadlock_trace"] = trace(parent, deadlocks[0])
    return res


def action_name(label):
    """Label without the explorer's bracketed detail, for comparison with TLC."""
    return label.split("[")[0]


MONITOR_ACTS = ("Derive", "Decide", "LogIntent", "Write", "ReadBack")


def liveness(c, timer_fair="WF"):
    """EventsClose ("every open event is eventually closed") under weak fairness of the
    monitor's pipeline steps and weak ("WF") or strong ("SF") fairness of Deadline; no
    fairness for proposers, guest, devices or Open.

    While an event is open, cur cannot change, so a behaviour that keeps it open forever
    stays in the open states. It is fair iff (a) it ends stuttering in a state where every
    fair action is disabled, or (b) it ends cycling through a strongly connected component
    C of the open states such that every fair action is taken on an edge inside C or is
    disabled at some state of C. Deadline always closes the event, so it is never taken
    inside C. Under SF, Deadline must also be enabled only finitely often, so C is searched
    among the open states where it is disabled; under WF, C needs one such state."""
    t0 = time.time()
    seen = set(initial_states(c))
    q = deque(seen)
    adj, en = {}, {}
    while q:
        s = q.popleft()
        succ = [(action_name(lbl).split("(")[0], t) for lbl, t in successors(s, c) if t != s]
        if is_open(s):
            en[s] = {a for a, _ in succ}
            adj[s] = [(a, t) for a, t in succ if is_open(t)]
        for _, t in succ:
            if t not in seen:
                seen.add(t)
                q.append(t)
    fair = set(MONITOR_ACTS) | {"Deadline"}
    nodes = [s for s in adj if not (timer_fair == "SF" and "Deadline" in en[s])]
    inset = set(nodes)
    # (a) a fair stuttering end
    for s in nodes:
        if not (en[s] & fair):
            return {"states": len(seen), "holds": False, "witness": "stutter", "seconds": round(time.time() - t0, 1)}
    # (b) Tarjan's algorithm, iterative, on the open states (restricted under SF)
    index, low, onst, stack, comps, counter = {}, {}, set(), [], [], [0]
    for root in nodes:
        if root in index:
            continue
        work = [(root, 0)]
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        onst.add(root)
        while work:
            v, i = work[-1]
            nbrs = [t for _, t in adj[v] if t in inset]
            if i < len(nbrs):
                work[-1] = (v, i + 1)
                w = nbrs[i]
                if w not in index:
                    index[w] = low[w] = counter[0]
                    counter[0] += 1
                    stack.append(w)
                    onst.add(w)
                    work.append((w, 0))
                elif w in onst:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    comp = []
                    while True:
                        w = stack.pop()
                        onst.discard(w)
                        comp.append(w)
                        if w == v:
                            break
                    comps.append(comp)
    for comp in comps:
        cs = set(comp)
        taken = {a for s in comp for a, t in adj[s] if t in cs}
        if not taken:
            continue          # a single state with no edge inside: not a cycle
        if all(a in taken or any(a not in en[s] for s in comp) for a in fair):
            return {"states": len(seen), "holds": False, "witness": f"cycle of {len(comp)} states",
                    "seconds": round(time.time() - t0, 1)}
    return {"states": len(seen), "holds": True, "witness": None, "seconds": round(time.time() - t0, 1)}


def relation(c):
    """Every reachable state and every non-stuttering edge (s, t) of configuration c."""
    seen = set(initial_states(c))
    q = deque(seen)
    edges = set()
    while q:
        s = q.popleft()
        for _, t in successors(s, c):
            if t != s:
                edges.add((s, t))
            if t not in seen:
                seen.add(t)
                q.append(t)
    return seen, edges


def compare_late_hint(nev=1):
    """R7: the two LateHint readings reach the same states by different transitions."""
    sa, ea = relation(Cfg(NEv=nev, LateHint="ignore"))
    sb, eb = relation(Cfg(NEv=nev, LateHint="recheck"))
    return {"states_ignore": len(sa), "states_recheck": len(sb), "states_only_ignore": len(sa - sb),
            "states_only_recheck": len(sb - sa), "edges_ignore": len(ea), "edges_recheck": len(eb),
            "edges_only_ignore": len(ea - eb), "edges_only_recheck": len(eb - ea)}


def trace(parent, s):
    path = []
    while parent.get(s) is not None:
        s, lbl = parent[s]
        path.append(lbl)
    return list(reversed(path))


# --- the suite (run_tlc.py runs the same entries with TLC) --------------------------------
SMALL = dict(NEv=1)

# (name, constants overriding FIXED, mutants, invariants, action props, expect)
#   expect "pass": full search, every listed invariant holds, no deadlock, terminates;
#   expect "violation": the listed invariant (one) must be violated; shortest trace compared.
RUNS = [
    ("fixed", {}, (), ALL_INV, (), "pass"),
    ("fixed-n1", SMALL, (), ALL_INV, (), "pass"),
    ("fixed-recheck", {"LateHint": "recheck"}, (), ALL_INV, ("VetoAtWrite",), "pass"),
    ("fixed-deny-only", {"Resub": "deny-only"}, (), ALL_INV, (), "pass"),
    ("af-single-lock", {"Pol": "af-single-lock"}, (), ALL_INV + ["NoPatch"], (), "pass"),
    # revision 1's main configuration: same relation, same counts as recorded for revision 1
    ("legacy", LEGACY, (), LEGACY_INV, (), "pass"),
    ("legacy-n1", LEGACY | SMALL, (), LEGACY_INV, (), "pass"),
    # readings of the proposals as literally written, each flipped alone from "fixed"
    ("reading-timer-preempt-I8", {"Timer": "preempt"}, (), ["I8"], (), "violation"),
    ("reading-timer-preempt-AUTH", {"Timer": "preempt"}, (), ["AUTH"], (), "violation"),
    ("reading-timer-preempt-I9", {"Timer": "preempt"}, (), ["I9"], (), "violation"),
    ("reading-timer-recheck-I9", {"Timer": "recheck"}, (), ["I9"], (), "violation"),
    ("reading-timer-atomic-DL", {"Timer": "atomic"}, (), ["DL"], (), "violation"),
    ("reading-quiesce-vcpus", {"Quiesce": "vcpus"}, (), ["I7"], (), "violation"),
    ("reading-abort-release-af", {"AbortRel": "af"}, (), ["ONCE"], (), "violation"),
    ("reading-abort-release-af-deny-only", {"AbortRel": "af", "Resub": "deny-only"}, (), ["ONCE"], (), "violation"),
    ("reading-outcome-log-unreserved-OUT", {"OutLog": "unreserved"}, (), ["OUT"], (), "violation"),
    ("reading-outcome-log-unreserved-I1mC", {"OutLog": "unreserved"}, (), ["I1mC"], (), "violation"),
    ("reading-floor-log-unreserved", {"FloorLog": "unreserved"}, (), ["FLOG"], (), "violation"),
    ("reading-pol-af-single", {"Pol": "af-single"}, (), ["VETO"], (), "violation"),
    ("reading-pol-two-form", {"Pol": "two-form"}, (), ["VETO_N"], (), "violation"),
    ("reading-pol-guest-ok-G1", {"Pol": "guest-ok"}, (), ["G1"], (), "violation"),
    ("reading-pol-guest-ok-NUG", {"Pol": "guest-ok"}, (), ["NUG"], (), "violation"),
    ("reading-target-event-NUG", {"Target": "event"}, (), ["NUG"], (), "violation"),
    ("reading-target-event-I7", {"Target": "event"}, (), ["I7"], (), "violation"),
    ("reading-late-hint-ignore", {}, (), [], ("VetoAtWrite",), "violation"),
    # witnesses: each "X never happens" must fail, so X is reachable
    ("witness-NoPatch", {}, (), ["NoPatch"], (), "violation"),
    ("witness-NoRelease", {}, (), ["NoRelease"], (), "violation"),
    ("witness-NoFloor", {}, (), ["NoFloor"], (), "violation"),
    ("witness-NoHintDecisive", {}, (), ["NoHintDecisive"], (), "violation"),
] + [
    (f"mutant-{m}-{inv}", over, (m,), [inv], (), "violation")
    for m, over, inv in [
        ("proposer-writes", {}, "I1"),
        ("default-allow", {}, "I2"),
        ("malformed-ok", {}, "I2"),
        ("trust-proposer-field", {}, "I3"),
        ("trust-claimed", {}, "I3"),
        ("present-as-absent", {}, "I3"),
        ("unknown-as-absent", {}, "I4"),
        ("hint-absent", {}, "I5"),
        ("present-rule", {}, "I5"),
        ("present-rule", {}, "I5L2"),
        ("present-as-absent", {}, "I5L2"),
        ("write-before-log", {}, "I6"),
        ("no-quiesce", {}, "I7"),
        ("no-event-check", {}, "I8"),
        ("no-floor", {}, "I9"),
        ("floor-needs-log", {"FloorLog": "unreserved"}, "I9"),
        ("epoch-floor", {}, "I9"),
        ("abort-no-floor", {}, "AB"),
        ("hint-unbound", {}, "H1"),
        ("hint-persists", {}, "H1"),
        ("hint-cleared-on-deny", {}, "VETO2"),
        ("hint-cleared-on-deny", {}, "AUTH2"),
        ("release-unchecked", {}, "REL"),
        ("trust-claimed", {}, "NUG"),
        ("proposer-writes", {}, "AUTH"),
        ("write-before-log", {}, "AUTH"),
        ("deadline-after-proposers", {}, "DL"),
    ]
] + [
    # what the review's mutants pass: the invariants that do not see them (both tools)
    ("mutant-hint-cleared-on-deny-blind-n1", SMALL, ("hint-cleared-on-deny",),
     [i for i in ALL_INV if i not in ("VETO2", "AUTH2")], (), "pass"),
    ("mutant-deadline-after-proposers-blind-n1", SMALL, ("deadline-after-proposers",),
     [i for i in ALL_INV if i != "DL"], (), "pass"),
]

# Liveness without the request bound (Resub = "unbounded"), NEv = 1:
# (name, constants overriding FIXED, mutants, timer fairness, expect "holds" or "fails").
LIVE_RUNS = [
    ("live-fixed-WF", {"Resub": "unbounded", "NEv": 1}, (), "WF", "holds"),
    ("live-atomic-WF", {"Resub": "unbounded", "NEv": 1, "Timer": "atomic"}, (), "WF", "fails"),
    ("live-atomic-SF", {"Resub": "unbounded", "NEv": 1, "Timer": "atomic"}, (), "SF", "holds"),
    ("live-deadline-after-proposers-SF", {"Resub": "unbounded", "NEv": 1}, ("deadline-after-proposers",), "SF",
     "fails"),
    ("live-fixed-WF-n2", {"Resub": "unbounded"}, (), "WF", "holds"),
]

# Every reading and mutant configuration, fully explored at NEv = 1 with TypeOK only, so the
# two encodings' distinct-state counts can be compared for every transition relation.
# hint-unbound is left out: accepting a hint for any event id and privilege gives 2^12 hint
# sets, millions of states at NEv = 1, too many for TLC in minutes.
COUNT_RUNS = sorted({(tuple(sorted(over.items())), tuple(muts)) for _, over, muts, _, _, _ in RUNS
                     if "hint-unbound" not in muts and "NEv" not in over and over != LEGACY})


def cfg_of(over, muts, small=False):
    kw = dict(over)
    if small:
        kw.update(SMALL)
    return Cfg(mut=muts, **kw)


def count_name(over, muts):
    return "count-" + "-".join([f"{k}={v}" for k, v in over] + list(muts)) if (over or muts) else "count-fixed"


def run_suite(quick=False, out=print):
    results = []
    for name, over, muts, invs, props, expect in RUNS:
        if quick and expect == "pass" and "NEv" not in over:
            continue
        c = cfg_of(over, muts)
        r = explore(c, invs, props, stop=(expect == "violation"))
        if expect == "pass":
            ok = r["complete"] and not r["violations"] and not r["deadlocks"] and not r["rank_errors"]
        else:
            target = (list(invs) + list(props))[0]
            ok = target in r["violations"]
        r.update(name=name, constants=c.consts(), invariants=list(invs) + list(props), expect=expect, ok=ok)
        results.append(r)
        tr = next(iter(r["violations"].values()), None)
        out(f"{'OK ' if ok else 'BAD'} {name:44s} expect={expect:9s} states={r['states']:>8} "
            f"{r['seconds']}s" + (f"  violated={','.join(r['violations'])} trace({len(tr)}): {' -> '.join(tr)}"
                                    if tr is not None else ""))
    live = []
    for name, over, muts, tf, expect in LIVE_RUNS:
        if quick and "NEv" not in over:
            continue
        c = cfg_of(over, muts)
        r = liveness(c, tf)
        ok = r["holds"] == (expect == "holds")
        r.update(name=name, constants=c.consts(), fairness=tf, expect=expect, ok=ok)
        live.append(r)
        out(f"{'OK ' if ok else 'BAD'} {name:44s} expect={expect:9s} states={r['states']:>8} {r['seconds']}s "
            f"holds={r['holds']} {r['witness'] or ''}")
    counts = []
    for over, muts in COUNT_RUNS:
        c = cfg_of(dict(over), muts, small=True)
        r = explore(c, ["TypeOK"], (), stop=False)
        ok = r["complete"] and not r["deadlocks"] and not r["rank_errors"] and not r["violations"]
        counts.append({"name": count_name(over, muts), "constants": c.consts(), "states": r["states"], "ok": ok,
                       "deadlocks": r["deadlocks"], "rank_errors": r["rank_errors"], "seconds": r["seconds"]})
        out(f"{'OK ' if ok else 'BAD'} {count_name(over, muts):60s} states={r['states']}")
    return results, live, counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--late-hint-relations", type=int, metavar="NEV",
                    help="only compare the LateHint readings' state and edge sets at NEv = NEV")
    a = ap.parse_args()
    if a.late_hint_relations:
        print(compare_late_hint(a.late_hint_relations))
        sys.exit(0)
    res, lv, cnt = run_suite(quick=a.quick)
    if a.json:
        json.dump({"runs": res, "live": lv, "counts": cnt}, open(a.json, "w"), indent=1, default=str)
    sys.exit(0 if all(r["ok"] for r in res + lv + cnt) else 1)
