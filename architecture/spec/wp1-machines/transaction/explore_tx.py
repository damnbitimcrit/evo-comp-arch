"""Exhaustive explicit-state explorer for the wp1 transaction machine
(transactional proposal TX 4.1-4.6, invariant numbering 3.3) composed with the
per-effect machine (effect-commitment proposal EC 3.3-3.6).

    python3 architecture/spec/wp1-machines/transaction/explore_tx.py            # every run of RUNS
    python3 architecture/spec/wp1-machines/transaction/explore_tx.py --json OUT
    python3 architecture/spec/wp1-machines/transaction/explore_tx.py --only held early
    python3 architecture/spec/wp1-machines/transaction/explore_tx.py --coverage   # 3.4 edges exercised

This is the second encoding of the transition relation in TxEffects.tla. The two
must find exactly the same number of distinct states for the same constants, and
the same first violation with the same trace: run_tlc.py runs TLC on RUNS (this
list is the single list of runs both use) and compares. The two encodings share
their author, state layout, readings and abstractions, so their agreement is
evidence against transcription errors between them, not against a misreading
they share (README, section 1).

Successors are generated in the order of the disjuncts of Next in TxEffects.tla
(and, inside an action, by increasing record index or check outcome), and
invariants are checked on each new state when it is generated, then action
properties on each transition: the order in which TLC (one worker) checks them.
So both report the same first violation.

Abstraction (README.md, "Abstractions"):
- one partition, one vCPU, durability D0: no supervisor crash (F2, F3 out);
- a guest program of a few ops (write a unit, issue an effect, begin / commit /
  abort a child) runs in back-to-back EPOCH transactions; the supervisor may end
  an interval at any point after progress;
- state units hold 0/1 and a write toggles; pc and a "corrupt" bit are the rest
  of the guest state R(t);
- effect() is one atomic supervisor step (the issuing vCPU is stopped);
- faults: a detected guest fault (F1) wherever the guest runs, an undetected one
  (sets the corrupt bit), detection by the pre-commit checks (perfect, or able
  to miss); environment failures from their own budget, or unbounded;
- "visible outside" is the set of record states EC 3.4 reaches only after the
  effect has left.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import deque, namedtuple

# ---------------------------------------------------------------- EC 3.4 states and edges
PROPOSED, CLASSIFIED, REFUSED, HELD, DISCARDED = "PROPOSED", "CLASSIFIED", "REFUSED", "HELD", "DISCARDED"
RELEASING, RELEASED, IN_DOUBT = "RELEASING", "RELEASED", "IN_DOUBT"
RELEASED_EARLY, FINAL, ORPHANED = "RELEASED_EARLY", "FINAL", "ORPHANED"
COMPENSATING, COMPENSATED, COMPENSATION_FAILED = "COMPENSATING", "COMPENSATED", "COMPENSATION_FAILED"
RELEASED_TENTATIVE, CONFIRMING, CONFIRMED, UNDELIVERED = "RELEASED_TENTATIVE", "CONFIRMING", "CONFIRMED", "UNDELIVERED"
REVOKING, REVOKED = "REVOKING", "REVOKED"
STATES = [PROPOSED, CLASSIFIED, REFUSED, HELD, DISCARDED, RELEASING, RELEASED, IN_DOUBT, RELEASED_EARLY, FINAL,
          ORPHANED, COMPENSATING, COMPENSATED, COMPENSATION_FAILED, RELEASED_TENTATIVE, CONFIRMING, CONFIRMED,
          UNDELIVERED, REVOKING, REVOKED]
TERMINAL = frozenset([REFUSED, DISCARDED, RELEASED, FINAL, ORPHANED, COMPENSATED, CONFIRMED, UNDELIVERED, REVOKED])
# EC 3.4, the diagram, edge by edge (the bullet "CONFIRMING retries" is the self-edge)
EDGES_34 = frozenset([
    (PROPOSED, CLASSIFIED), (CLASSIFIED, REFUSED), (CLASSIFIED, HELD), (HELD, DISCARDED), (HELD, RELEASING),
    (HELD, REFUSED), (RELEASING, RELEASED), (RELEASING, RELEASING), (RELEASING, IN_DOUBT), (IN_DOUBT, RELEASED),
    (IN_DOUBT, RELEASING), (IN_DOUBT, REFUSED), (CLASSIFIED, RELEASED_EARLY), (RELEASED_EARLY, FINAL),
    (RELEASED_EARLY, ORPHANED), (RELEASED_EARLY, COMPENSATING), (COMPENSATING, COMPENSATED),
    (COMPENSATING, COMPENSATION_FAILED), (COMPENSATION_FAILED, COMPENSATING), (CLASSIFIED, RELEASED_TENTATIVE),
    (RELEASED_TENTATIVE, CONFIRMING), (CONFIRMING, CONFIRMED), (CONFIRMING, UNDELIVERED), (CONFIRMING, CONFIRMING),
    (RELEASED_TENTATIVE, REVOKING), (REVOKING, REVOKED), (PROPOSED, DISCARDED), (CLASSIFIED, DISCARDED)])
# the proposed fix for defect D1 adds one edge (CLASSIFIED -> DISCARDED is in 3.4 already, for a crash)
EDGES_FIX = EDGES_34 | {(CLASSIFIED, FINAL)}
# states one atomic effect() call can leave a new record in (PROPOSED -> CLASSIFIED -> x)
ISSUE_STATES = frozenset([CLASSIFIED, REFUSED, HELD, RELEASED_EARLY, RELEASED_TENTATIVE])

HELD_VIS = frozenset([RELEASING, RELEASED, IN_DOUBT])
EARLY_REP = frozenset([RELEASED_EARLY, FINAL, ORPHANED])
EARLY_COM = frozenset([RELEASED_EARLY, FINAL, COMPENSATING, COMPENSATED, COMPENSATION_FAILED])
TENT = frozenset([RELEASED_TENTATIVE, CONFIRMING, CONFIRMED, UNDELIVERED, REVOKING, REVOKED])
VISIBLE = HELD_VIS | EARLY_REP | EARLY_COM | TENT
PENDING_HELD = frozenset([HELD, RELEASING, IN_DOUBT])
# what the outside sees of an abort: a compensation or a revocation (an ORPHANED REPLAYABLE effect is
# declared orphan-harmless, EC 3.2, so it is not counted; defect D7)
ABORT_SEEN = frozenset([COMPENSATING, COMPENSATED, COMPENSATION_FAILED, REVOKING, REVOKED])

NONE = -1  # "no pre-image captured"
# outcome of the pre-commit checks run by prepare (integers, so TLC enumerates them in this order)
CK_NA, CK_FAIL, CK_NONE, CK_PASS = 0, 1, 2, 3   # not preparing / failed / no checks ran / passed
TOP_A = 2   # the highest assurance modelled (A3, owner confirmation, is not modelled)

# ---------------------------------------------------------------- programs
Op = namedtuple("Op", "k u c ch a mh r")


def W(u):
    return Op("W", u, "-", 0, 0, "-", "-")


def E(c, ch, a=0, mh="L", r="RESEND"):
    return Op("E", 0, c, ch, a, mh, r)


BC, CC, AC = Op("BC", 0, "-", 0, 0, "-", "-"), Op("CC", 0, "-", 0, 0, "-", "-"), Op("AC", 0, "-", 0, 0, "-", "-")
RND, TIM = Op("RND", 0, "-", 0, 0, "-", "-"), Op("TIM", 0, "-", 0, 0, "-", "-")   # draw entropy, read the clock

# name -> (number of state units, ops). Must equal Prog in TxEffects.tla.
PROGRAMS = {
    # two held effects on one channel; the second needs a forced commit (max_hold short, ONCE)
    "held": (1, [W(1), E("HLD", 1), W(1), E("HLD", 1, 0, "S", "ONCE")]),
    # one effect of each early-release class, each on its own channel
    "early": (1, [E("REP", 2), E("COM", 3), E("REV", 4)]),
    # an INTERNAL effect and one of unknown class (E-2)
    "intunk": (1, [W(1), E("INT", 5), E("UNK", 6)]),
    # nesting: the parent writes u1; a child rewrites u1, first-writes u2, holds and compensates, commits
    "nest-commit": (2, [W(1), BC, W(1), W(2), E("HLD", 1), E("COM", 3), CC]),
    # nesting: a child issues a revocable effect and one that needs a forced commit, and is discarded
    "nest-abort": (2, [W(1), BC, W(1), W(2), E("REV", 4), E("HLD", 1, 0, "S", "ONCE"), AC]),
    # A2 ahead of an urgent A0 effect on the same channel (E-7 against the forced commit)
    "assure": (1, [E("HLD", 1, 2, "L", "RESEND"), E("HLD", 1, 0, "S", "ONCE")]),
    # a held ONCE effect ahead of a held RESEND one on the same channel (in doubt, then a later release)
    "doubt": (1, [E("HLD", 1, 0, "L", "ONCE"), E("HLD", 1, 0, "L", "RESEND")]),
    # one channel shared by a held write and an early-release read (E-7 read literally)
    "mixed": (1, [E("HLD", 1), E("REP", 1)]),
    # undetected faults: a write, a held effect at A0 and one at A2
    "latent": (1, [W(1), E("HLD", 1, 0, "L", "RESEND"), E("HLD", 2, 2, "L", "RESEND")]),
    # inputs: an early-release request (its response may arrive after an abort) and a compensable one
    "inputs": (1, [E("REP", 2), W(1), E("COM", 3)]),
    # one write and nothing else (the retry-budget liveness check)
    "write": (1, [W(1)]),
    # every class at once: early classes, an A2 held effect and an urgent one sharing channel 1
    "combo": (1, [W(1), E("REP", 2), E("HLD", 1, 2, "L", "RESEND"), E("COM", 3), E("REV", 4),
                  E("HLD", 1, 0, "S", "ONCE")]),
    # a committed child, then a discarded one, then an urgent effect at top level
    "nest-both": (2, [W(1), BC, W(1), E("HLD", 1), E("COM", 3), CC, BC, W(2), E("REV", 4),
                      E("HLD", 1, 0, "S", "ONCE"), AC, E("HLD", 1, 0, "S", "ONCE")]),
    # IN-2 and IN-3: draws and clock reads before and after a write, in a child and at top level
    "enttime": (1, [RND, TIM, W(1), BC, RND, TIM, AC, RND, TIM]),
    # a held effect inside a child that is discarded (T-8, EC 3.4 HELD -> DISCARDED)
    "nest-abort-held": (1, [W(1), BC, E("HLD", 1), W(1), AC, W(1)]),
    # a held effect of the parent, then a child that is discarded (T-8: the parent's records stay)
    "parent-held": (1, [E("HLD", 1), BC, W(1), AC, W(1)]),
    # inputs around a child: a parent request whose response may arrive during the child, a child request
    "inputs-nest": (1, [E("REP", 2), BC, E("COM", 3), AC, W(1)]),
    # A1 (checks passed for that generation) ahead of A0 on another channel, under undetected faults
    "a1": (1, [W(1), E("HLD", 1, 1, "L", "RESEND"), E("HLD", 2, 0, "L", "RESEND")]),
    # single effects, for the environment-failure liveness runs
    "once": (1, [E("HLD", 1, 0, "L", "ONCE")]),
    "resend": (1, [E("HLD", 1)]),
    "com": (1, [E("COM", 3)]),
    "tent": (1, [E("REV", 4)]),
}

# ---------------------------------------------------------------- configuration
# faults: F1 budget (detected and undetected guest faults, and the retry budget of a failed prepare);
# env: environment-failure budget, -1 = unbounded (TX 3.2 F4); latent: undetected faults possible;
# checks: pre-commit checks run at every prepare ("all"), at none ("none"), or at some ("some"; the
# generation's check status is per generation); checkmiss: the checks may pass a corrupt state;
# votemiss: the A2 vote may agree on an effect computed from corrupt state (common mode);
# a1: "ran" (A1 needs checks that ran and passed) / "vacuous" (no checks counts as passed);
# routing: RF rollback first (D10 default) / T2F Tier-2 first; halt: what HALT does to an open
# transaction (abort / freeze); release: E-7 reading (block / skip); internal: faithful (3.4 as
# written) / fixed (defect D1's fix); uns: unsolicited inputs that may arrive (0/1); late: a response
# arriving after its transaction aborted is delivered (log-then-deliver) or dropped (standing rule);
# res: reserve size per top-level transaction (0: not modelled); early: what exhaustion does with a
# child open (T-4); clock: ticks the supervisor clock may take (IN-2, IN-3 modelled only if > 0);
# reopen: a failed prepare returns to OPEN: "bounded" (consumes the retry budget), "unbounded",
# "none"; deadline: a child's deadline may expire while it runs (TX 4.1); fair: "weak" (WF on Next)
# or "service" (also strong fairness of every record's success step: README, liveness).
DEFAULTS = dict(prog="held", faults=2, env=1, latent=False, checks="all", checkmiss=False, votemiss=False,
                a1="ran", routing="RF", halt="abort", release="block", internal="fixed", uns=0, late="drop",
                res=0, early="amended", clock=0, reopen="bounded", deadline=True, fair="weak", mut=frozenset())


class Cfg:
    def __init__(self, **kw):
        d = dict(DEFAULTS)
        d.update(kw)
        d["mut"] = frozenset(d["mut"])
        self.__dict__.update(d)
        self.NU, self.P = PROGRAMS[self.prog]
        self.n = len(self.P)

    def as_dict(self):
        d = {k: self.__dict__[k] for k in DEFAULTS}
        d["mut"] = sorted(d["mut"])
        return d


def effective(cfg, o):
    """(class, assurance, max_hold, retry) the supervisor handles op o with (E-2 for unknown)."""
    if o.c == "UNK":
        if "unk-lowered" in cfg.mut:
            return ("REP", 0, "-", "-")
        if "unk-long-resend" in cfg.mut:
            return ("HLD", TOP_A, "L", "RESEND")
        return ("HLD", TOP_A, "S", "ONCE")      # E-2: highest assurance, ONCE, forced commit
    if o.c == "HLD" and "held-as-replayable" in cfg.mut:
        return ("REP", 0, "-", "-")
    return (o.c, o.a, o.mh, o.r)


def required_assurance(o):
    """What the declared class requires (E-1 a), independent of how a mutant handles it."""
    return TOP_A if o.c == "UNK" else (o.a if o.c == "HLD" else 0)


# ---------------------------------------------------------------- state
# mode: RUN (top-level transaction open, guest running); PREPI / PREPF (top level PREPARING for an
# interval-end or early commit / for a forced commit); FC (forced commit sealed, urgent effect being
# released, no transaction open); T2 (Tier-2-first: the faulting transaction OPEN and stopped);
# STOP (rollback-first after a reproduced fault: no transaction open while Tier 2 decides);
# DONE (program finished, final commit made); HALT.
# Transaction machine: n1 = number of effect records when the open top-level transaction began (its
# records are those after n1: TX 4.1 effects_ref); n2 = the same for the open child (0 if none);
# ab = indices of records whose transaction the transaction machine aborted; chk = outcome of the
# current prepare's checks (CK_*). From these alone the transaction machine's view of each record
# (fate) is derived; the effect machine keeps its own (own), and invariants compare the two.
# Inputs: got / gotAt / got2At: delivered inputs and their value at the top and child begin; ilog /
# ilog2: the input logs of the open top-level transaction and child (TX 4.1 input_log_ref).
# eid: entropy generation the guest can read; drawn: generations a draw used (ghost); burnt: those
# current at an abort after a draw from them (ghost, marked by the abort, not by the reseed);
# clk: supervisor clock, outside R(t); clkAt: its value at begin (kept only for the mutant that puts
# the clock in the write set, else 0); tmax: the latest time any attempt read (ghost)
S = namedtuple("S", "mode depth mem pc bad pre1 pre2 snap1 snap2 pcAt badAt rerun effs fl envl gh got gotAt got2At "
                    "ilog ilog2 uns eid drawn burnt clk clkAt tmax n1 n2 ab chk")
# record: t = index of the issuing op; own = the effect machine's view of its transaction (L1 top,
# L2 child, C committed, X aborted); obl = obligation recorded; aok = assurance ("-" none needed,
# P pending, Y reached, N cannot be reached: the generation's checks did not pass); bad = issued from
# corrupt state; resp = its response has arrived; gchk = the check outcome of the generation that
# sealed it, written by the transaction machine at the seal; rs = re-send toggle (only with
# unbounded environment failures, so that a re-send changes the state)
R = namedtuple("R", "t st own obl aok bad resp gchk rs")


def none_t(cfg):
    return tuple(NONE for _ in range(cfg.NU))


def initial(cfg):
    m = tuple(0 for _ in range(cfg.NU))
    e = frozenset()
    return S("RUN", 1, m, 1, False, none_t(cfg), none_t(cfg), m, none_t(cfg), 1, False, False, (),
             cfg.faults, cfg.env, e, e, e, e, e, e, 0, 0, e, e, 0, 0, 0, 0, 0, e, CK_NA)


def fate(s, k):
    """The transaction machine's view of record k (1-based): X aborted, C committed, L2 in the open
    child, L1 in the open top-level transaction. Derived from n1, n2, depth and ab only."""
    if k in s.ab:
        return "X"
    if s.depth == 2 and k > s.n2:
        return "L2"
    if k > s.n1:
        return "L1"
    return "C"


def clk_at(s, cfg):
    return s.clk if "clock-restored" in cfg.mut else 0


def burn(s, cfg):
    """IN-2 ghost, at every abort: the current generation is burnt if a draw used it."""
    if cfg.clock == 0:
        return s
    return s._replace(burnt=s.burnt | ({s.eid} & s.drawn))


def reseed(s, cfg):
    """IN-2 at an abort: fresh entropy and a new generation identifier (when modelled)."""
    if cfg.clock == 0:
        return s
    return s._replace(eid=s.eid if "no-reseed" in cfg.mut else s.eid + 1)


def begin_top(s, cfg, keep_child=False):
    """Open a top-level EPOCH on the newest sealed generation (the current state)."""
    nt = none_t(cfg)
    if keep_child:   # reading "seal-as-is" of T-4 only: the open child survives the seal
        return s._replace(mode="RUN", depth=2, pre1=nt, snap1=s.mem, pcAt=s.pc, badAt=s.bad, rerun=False,
                          gotAt=s.got, clkAt=clk_at(s, cfg), n1=s.n2, chk=CK_NA)
    e = frozenset()
    return s._replace(mode="RUN", depth=1, pre1=nt if "commit-keeps-pre" not in cfg.mut else s.pre1, pre2=nt,
                      snap1=s.mem, snap2=nt, pcAt=s.pc, badAt=s.bad, rerun=False, gotAt=s.got, got2At=e,
                      ilog2=e, clkAt=clk_at(s, cfg), n1=len(s.effs), n2=0, chk=CK_NA)


def no_txn(s, cfg, mode):
    nt, e = none_t(cfg), frozenset()
    return s._replace(mode=mode, depth=0, pre1=nt, pre2=nt, snap1=nt, snap2=nt, pcAt=0, badAt=False,
                      rerun=False, gotAt=e, got2At=e, ilog2=e, clkAt=0, n1=len(s.effs), n2=0, chk=CK_NA)


def set_rec(effs, i, **kw):
    return effs[:i] + (effs[i]._replace(**kw),) + effs[i + 1:]


def commit_edge(cfg, st):
    if st == RELEASED_EARLY:
        return FINAL
    if st == RELEASED_TENTATIVE:
        return CONFIRMING
    if st == CLASSIFIED and cfg.internal == "fixed":
        return FINAL
    return st


def checks_ok(cfg, ck):
    return ck == CK_PASS or (ck == CK_NONE and cfg.a1 == "vacuous")


def abort_edge(cfg, r):
    st = r.st
    c = effective(cfg, cfg.P[r.t - 1])[0]
    if st == HELD:
        return HELD if "abort-keeps-held" in cfg.mut else DISCARDED
    if st == RELEASED_EARLY:
        return ORPHANED if (c == "REP" or "no-compensate" in cfg.mut) else COMPENSATING
    if st == RELEASED_TENTATIVE:
        return REVOKING
    if st == CLASSIFIED and cfg.internal == "fixed":
        return DISCARDED
    return st


def abort_records(cfg, effs, levels):
    """Abort event for the transactions at `levels`: the effect machine's side (own, st)."""
    out = []
    for r in effs:
        if r.own in levels:
            st = abort_edge(cfg, r)
            r = r._replace(st=st, own="L1" if (st == HELD and "abort-keeps-held" in cfg.mut) else "X")
        out.append(r)
    return tuple(out)


def commit_event(cfg, s):
    """Commit event of the top level, effect machine's side: own L1 -> C, the 3.4 commit edges, and
    the assurance a committed held effect can still reach given its generation's checks."""
    ok = checks_ok(cfg, s.chk)
    out = []
    for r in s.effs:
        if r.own == "L1":
            c, a = effective(cfg, cfg.P[r.t - 1])[:2]
            aok = r.aok
            if c == "HLD" and a >= 1:
                aok = ("Y" if a == 1 else "P") if ok else "N"
            st = DISCARDED if ("commit-drops-held" in cfg.mut and r.st == HELD) else commit_edge(cfg, r.st)
            r = r._replace(own="C", st=st, aok=aok)
        out.append(r)
    return tuple(out)


def seal(s):
    """The seal, transaction machine's side: every record of the sealed range keeps the outcome of
    the generation's checks (with a child open under "seal-as-is", the child's records stay open)."""
    hi = s.n2 if s.depth == 2 else len(s.effs)
    return tuple(r._replace(gchk=s.chk) if (s.n1 < k <= hi and k not in s.ab) else r
                 for k, r in enumerate(s.effs, 1))


def merge_child(s, cfg):
    """commit of a child: merge pre-images (those the parent lacks), records and input log."""
    mut = cfg.mut
    if "merge-overwrite" in mut:
        p1 = tuple(s.pre2[u] if s.pre2[u] != NONE else s.pre1[u] for u in range(cfg.NU))
    elif "merge-drop" in mut:
        p1 = s.pre1
    else:
        p1 = tuple(s.pre1[u] if s.pre1[u] != NONE else s.pre2[u] for u in range(cfg.NU))
    effs = []
    for r in s.effs:
        if r.own == "L2":
            if "release-on-child-commit" in mut:
                r = r._replace(own="C", st=commit_edge(cfg, r.st))
            else:
                r = r._replace(own="L1")
        effs.append(r)
    e = frozenset()
    return s._replace(depth=1, pre1=p1, pre2=none_t(cfg), snap2=none_t(cfg), effs=tuple(effs), n2=0,
                      ilog=s.ilog | s.ilog2, ilog2=e, got2At=e)


def reinject(cfg, log, lo):
    """IN-1 at an abort: re-inject unsolicited inputs (0) and responses to effects not issued inside
    the aborted transaction (records up to lo); drop responses to its own effects."""
    if "no-reinject" in cfg.mut:
        return frozenset()
    if "keep-responses" in cfg.mut:
        return log
    return frozenset(y for y in log if y == 0 or y <= lo)


def abort_child(s, cfg):
    """abort of a child: restore from the child's pre-images only; abort event for its records; IN-1
    on its input log; IN-2; sticky T-2 check against the child's begin."""
    mem = list(s.mem)
    for u in range(cfg.NU):
        if "child-abort-to-base" in cfg.mut and s.pre1[u] != NONE:
            mem[u] = s.pre1[u]
        elif s.pre2[u] != NONE:
            mem[u] = s.pre2[u]
    mem = tuple(mem)
    gh = s.gh if mem == s.snap2 else s.gh | {"T2"}
    effs = abort_records(cfg, s.effs, ("L1", "L2") if "child-abort-hits-parent" in cfg.mut else ("L2",))
    if "child-abort-keeps-held" in cfg.mut:     # the child's held effects move to the parent
        effs = tuple(r._replace(st=HELD, own="L1") if (q.own == "L2" and q.st == HELD) else r
                     for q, r in zip(s.effs, effs))
    ab = s.ab | frozenset(range(s.n2 + 1, len(s.effs) + 1))
    re = reinject(cfg, s.ilog2, s.n2)
    if "child-keep-responses" in cfg.mut:
        re = s.ilog2
    e = frozenset()
    a = s._replace(depth=1, mem=mem, pre2=none_t(cfg), snap2=none_t(cfg), effs=effs, gh=gh, ab=ab, n2=0,
                   got=s.got2At | re, ilog=s.ilog | re, ilog2=e, got2At=e)
    a = burn(a, cfg)
    return a if "child-abort-no-reseed" in cfg.mut else reseed(a, cfg)


def abort_top(s, cfg):
    """abort(EPOCH): open children first, restore the write set, abort event, inputs (IN-1), IN-2,
    sticky T-2 check against the base generation. The caller sets mode and the level fields."""
    mem = list(s.mem)
    if s.depth == 2 and "abort-child-not-first" not in cfg.mut:
        for u in range(cfg.NU):
            if s.pre2[u] != NONE:
                mem[u] = s.pre2[u]
    for u in range(cfg.NU):
        if s.pre1[u] != NONE:
            mem[u] = s.pre1[u]
    mem = tuple(mem)
    effs = abort_records(cfg, s.effs, ("L1", "L2"))
    ab = s.ab | frozenset(range(s.n1 + 1, len(s.effs) + 1))
    pc = s.pc if "rerun-no-pc-restore" in cfg.mut else s.pcAt
    gh = s.gh if (mem == s.snap1 and pc == s.pcAt) else s.gh | {"T2"}
    re = reinject(cfg, s.ilog | s.ilog2, s.n1)
    clk = s.clkAt if "clock-restored" in cfg.mut else s.clk
    a = s._replace(mem=mem, pc=pc, bad=s.badAt, effs=effs, gh=gh, ab=ab, got=s.gotAt | re, ilog=re,
                   ilog2=frozenset(), clk=clk)
    return reseed(burn(a, cfg), cfg)


def rerun_after_abort(a, s, cfg):
    """After abort_top: re-run on the same base generation (snap1, pcAt, badAt, gotAt unchanged)."""
    nt, e = none_t(cfg), frozenset()
    return a._replace(mode="RUN", depth=1, pre1=nt, pre2=nt, snap1=s.snap1, snap2=nt, pcAt=s.pcAt,
                      badAt=s.badAt, rerun=True, gotAt=s.gotAt, got2At=e, clkAt=s.clkAt, n1=len(a.effs), n2=0,
                      chk=CK_NA)


def route_abort(s, cfg):
    """Rollback first (D10, TX 4.6): abort at once and re-run; a fault in a re-run attempt counts as
    reproduced: the second abort leaves no transaction open while Tier 2 decides."""
    a = abort_top(s, cfg)
    if s.rerun:
        return no_txn(a, cfg, "STOP")
    return rerun_after_abort(a, s, cfg)


def assured(cfg, r):
    """The assurance the DECLARED class requires is reached (E-1 a): A1 needs the generation's checks
    to have passed (gchk, written by the transaction machine), A2 also the vote."""
    q = required_assurance(cfg.P[r.t - 1])
    return q == 0 or (checks_ok(cfg, r.gchk) and (q == 1 or r.aok == "Y"))


def eligible(cfg, r):
    """A held record whose transaction has committed and whose assurance is reached (EC 3.3 release),
    as the effect machine sees it (own, aok)."""
    a = effective(cfg, cfg.P[r.t - 1])[1]
    return r.st == HELD and r.own == "C" and (a == 0 or r.aok == "Y" or "ignore-assurance" in cfg.mut)


def release_order_ok(s, cfg, i):
    """The release step's reading of "per channel, in issue order". block: only the first unfinished
    held effect of the channel may start. skip: "each held effect whose assurance is met" in issue
    order: an earlier one in flight or eligible goes first; one waiting for assurance, or in doubt,
    is passed over."""
    ch = cfg.P[s.effs[i].t - 1].ch
    if "fc-skip-earlier" in cfg.mut and s.mode == "FC" and i == len(s.effs) - 1:
        return True
    pend = frozenset([HELD, RELEASING]) if "block-ignores-indoubt" in cfg.mut else PENDING_HELD
    for j in range(i):
        q = s.effs[j]
        if cfg.P[q.t - 1].ch != ch or effective(cfg, cfg.P[q.t - 1])[0] != "HLD":
            continue
        if cfg.release == "block" and q.st in pend:
            return False
        if cfg.release == "skip" and (q.st == RELEASING or eligible(cfg, q)):
            return False
    return True


def chk_outcomes(s, cfg):
    """What prepare's checks can report: none run, passed, or failed (perfect detection fails every
    corrupt state; with checkmiss a corrupt state may also pass)."""
    runs = {"none": (False,), "all": (True,), "some": (True, False)}[cfg.checks]
    out = set()
    for rn in runs:
        if not rn:
            out.add(CK_NONE)
        elif not s.bad:
            out.add(CK_PASS)
        else:
            out.add(CK_FAIL)
            if cfg.checkmiss:
                out.add(CK_PASS)
    return sorted(out)


# ---------------------------------------------------------------- reserve (T-4)
def capture_needed(s, cfg, u):
    pre = s.pre1 if s.depth == 1 else s.pre2
    capture = pre[u] == NONE or "capture-every-write" in cfg.mut
    if s.depth == 2 and "no-reprotect-child" in cfg.mut and s.pre1[u] != NONE:
        capture = False
    return capture


def needs_reserve(s, cfg, o):
    """1 if op o takes one unit of the transaction's reserve (a pre-image, or a queue slot)."""
    if o.k == "W":
        return 1 if capture_needed(s, cfg, o.u - 1) else 0
    if o.k == "E":
        c, a, mh, rt = effective(cfg, o)
        if c != "HLD" or (mh == "S" and s.depth == 2 and "force-in-child" not in cfg.mut):
            return 0
        return 1
    return 0


def usage(s):
    return (sum(1 for v in s.pre1 if v != NONE) + sum(1 for v in s.pre2 if v != NONE)
            + sum(1 for r in s.effs if r.own in ("L1", "L2") and r.st == HELD))


def exhausted(s, cfg):
    return (cfg.res > 0 and s.mode == "RUN" and s.pc <= cfg.n
            and needs_reserve(s, cfg, cfg.P[s.pc - 1]) == 1 and usage(s) >= cfg.res)


def close_of(cfg, pc):
    """Index of the op that ends the child block containing pc."""
    k = pc
    while cfg.P[k - 1].k not in ("CC", "AC"):
        k += 1
    return k


# ---------------------------------------------------------------- transitions
def successors(s, cfg):
    """(label, successor, record index or 0), in the order of Next's disjuncts in TxEffects.tla."""
    P, n, mut = cfg.P, cfg.n, cfg.mut
    out = []
    running = s.mode == "RUN"
    ex = exhausted(s, cfg)
    guest = running and s.pc <= n and not ex
    o = P[s.pc - 1] if (s.pc >= 1 and s.pc <= n) else None
    unb = cfg.env < 0

    # ---- Write
    if guest and o.k == "W":
        u = o.u - 1
        pre = s.pre1 if s.depth == 1 else s.pre2
        capture = capture_needed(s, cfg, u)
        npre = tuple(s.mem[u] if (v == u and capture) else pre[v] for v in range(cfg.NU))
        mem = tuple(1 - s.mem[v] if v == u else s.mem[v] for v in range(cfg.NU))
        t = s._replace(mem=mem, pc=s.pc + 1, **({"pre1": npre} if s.depth == 1 else {"pre2": npre}))
        out.append(("Write", t, 0))
    # ---- Issue: effect() (EC 3.3), atomic
    if guest and o.k == "E":
        c, a, mh, rt = effective(cfg, o)
        lvl = "L%d" % s.depth
        rec = R(s.pc, CLASSIFIED, lvl, False, "-", s.bad, False, CK_NA, False)
        mode, pc, chks = "RUN", s.pc + 1, [s.chk]
        if c == "HLD":
            rec = rec._replace(st=HELD, aok="P" if a >= 1 else "-")
            if mh == "S":
                if s.depth == 2 and "force-in-child" not in mut:
                    rec = rec._replace(st=REFUSED)      # a forced commit is needed inside a child
                else:
                    mode, pc, chks = "PREPF", s.pc, chk_outcomes(s, cfg)   # vCPU stopped: forced commit
        elif c in ("REP", "COM"):
            rec = rec._replace(st=RELEASED_EARLY, obl="no-obligation" not in mut)
        elif c == "REV":
            rec = rec._replace(st=RELEASED_TENTATIVE, obl="no-obligation" not in mut)
        # c == "INT": stays CLASSIFIED (EC 3.4 has no further edge for it)
        for ck in chks:
            out.append(("Issue", s._replace(mode=mode, pc=pc, effs=s.effs + (rec,), chk=ck), 0))
    if guest and o.k == "BC" and s.depth == 1:
        out.append(("BeginChild", s._replace(depth=2, pre2=none_t(cfg), snap2=s.mem, pc=s.pc + 1, n2=len(s.effs),
                                             got2At=s.got), 0))
    if guest and o.k == "CC" and s.depth == 2:
        out.append(("CommitChild", merge_child(s, cfg)._replace(pc=s.pc + 1), 0))
    if guest and o.k == "AC" and s.depth == 2:
        out.append(("AbortChildOp", abort_child(s, cfg)._replace(pc=s.pc + 1), 0))

    # ---- EarlyChild: reserve exhausted with a child open (T-4; at depth 1 the only way on is Prepare)
    if ex and s.depth == 2:
        k = close_of(cfg, s.pc)
        if cfg.early == "amended":      # fix: the child aborts, as at its deadline; the parent goes on
            out.append(("EarlyChild", abort_child(s, cfg)._replace(pc=k + 1), 0))
        elif cfg.early == "abort-child":       # then prepare an early commit (with its checks)
            t = abort_child(s, cfg)
            for ck in chk_outcomes(s, cfg):
                out.append(("EarlyChild", t._replace(pc=k + 1, mode="PREPI", chk=ck), 0))
        elif cfg.early == "merge-child":
            t = merge_child(s, cfg)
            for ck in chk_outcomes(s, cfg):
                out.append(("EarlyChild", t._replace(pc=k + 1, mode="PREPI", gh=t.gh | {"FM"}, chk=ck), 0))
        elif cfg.early == "seal-as-is":
            for ck in chk_outcomes(s, cfg):
                out.append(("EarlyChild", s._replace(mode="PREPI", chk=ck), 0))
        # "refuse": an effect is REFUSED (NO_RESERVE), a write cannot proceed
        elif cfg.early == "refuse" and P[s.pc - 1].k == "E":
            rec = R(s.pc, REFUSED, "L2", False, "-", s.bad, False, CK_NA, False)
            out.append(("EarlyChild", s._replace(pc=s.pc + 1, effs=s.effs + (rec,)), 0))
    # ---- ChildDeadline: "on expiry a child aborts" (TX 4.1); the parent goes on after the child's end
    if cfg.deadline and running and s.depth == 2 and s.pc <= n:
        out.append(("ChildDeadline", abort_child(s, cfg)._replace(pc=close_of(cfg, s.pc) + 1), 0))

    # ---- interval end: prepare (quiesce, pre-commit checks), then commit (seal, commit event)
    if running and s.depth == 1 and s.pc > s.pcAt:
        for ck in chk_outcomes(s, cfg):
            out.append(("Prepare", s._replace(mode="PREPI", chk=ck), 0))
    if s.mode in ("PREPI", "PREPF"):
        if s.chk in (CK_PASS, CK_NONE) or "commit-ignores-check" in mut:
            t = s._replace(effs=commit_event(cfg, s), ilog=frozenset())
            t = t._replace(effs=seal(t))
            if s.mode == "PREPF":
                t = no_txn(t, cfg, "FC")
            elif s.pc <= n:
                t = begin_top(t, cfg, keep_child=(s.depth == 2))
            else:
                t = no_txn(t, cfg, "DONE")
            out.append(("Commit", t, 0))
        if s.chk == CK_FAIL:
            # a failed check seals nothing and raises no event (T-7); the detected fault is routed
            t = s
            if "event-on-failed-check" in mut:
                t = t._replace(effs=tuple(r._replace(own="C", st=commit_edge(cfg, r.st)) if r.own == "L1" else r
                                          for r in t.effs))
            if cfg.routing == "T2F" and s.mode == "PREPI":
                out.append(("PrepFail", t._replace(mode="T2", chk=CK_NA), 0))   # stays OPEN, stopped (TX 4.6)
            else:
                out.append(("PrepFail", route_abort(t, cfg), 0))
        # "a failed prepare may return to OPEN if the caller keeps running" (TX 4.2)
        if (cfg.reopen != "none" and s.mode == "PREPI" and s.chk == CK_FAIL
                and (cfg.reopen == "unbounded" or s.fl > 0)):
            out.append(("PrepReopen", s._replace(mode="RUN", chk=CK_NA,
                                                 fl=s.fl if cfg.reopen == "unbounded" else s.fl - 1), 0))

    # ---- FCFinish: forced commit completes; the response is delivered in the successor, which commits too
    if s.mode == "FC" and s.effs[-1].st in (RELEASED, REFUSED):
        t = s._replace(pc=s.pc + 1)
        out.append(("FCFinish", begin_top(t, cfg) if t.pc <= n else no_txn(t, cfg, "DONE"), 0))

    # ---- per-effect supervisor, device, receiver and owner steps, one action at a time (as in Next)
    effs = s.effs
    envl = s.envl
    dec = 0 if unb else 1
    env_ok = envl != 0
    for i, r in enumerate(effs):          # Release
        c, a = effective(cfg, P[r.t - 1])[:2]
        if r.st == HELD and c == "HLD":
            early = "release-before-commit" in mut and s.mode in ("PREPI", "PREPF") and r.own == "L1"
            if (eligible(cfg, r) or (early and (a == 0 or r.aok == "Y"))) and release_order_ok(s, cfg, i):
                out.append(("Release", s._replace(effs=set_rec(effs, i, st=RELEASING)), i + 1))
    for i, r in enumerate(effs):          # Vote (A2: a redundant run or vote agrees)
        c, a = effective(cfg, P[r.t - 1])[:2]
        if r.st == HELD and c == "HLD" and a == 2 and r.own == "C" and r.aok == "P" and (not r.bad or cfg.votemiss):
            out.append(("Vote", s._replace(effs=set_rec(effs, i, aok="Y")), i + 1))
    for i, r in enumerate(effs):          # Timeout: max_hold passed after commit, assurance not reached
        c = effective(cfg, P[r.t - 1])[0]
        if r.st == HELD and c == "HLD" and r.own == "C" and (r.aok in ("P", "N") or "refuse-a0" in mut):
            out.append(("Timeout", s._replace(effs=set_rec(effs, i, st=REFUSED)), i + 1))
    for i, r in enumerate(effs):
        if r.st == RELEASING:
            out.append(("Perform", s._replace(effs=set_rec(effs, i, st=RELEASED)), i + 1))
    for i, r in enumerate(effs):
        if r.st == RELEASING and env_ok:
            rt = effective(cfg, P[r.t - 1])[3]
            if rt == "RESEND":
                nr = effs[i]._replace(rs=(not r.rs) if unb else r.rs)
                out.append(("Interrupt", s._replace(effs=effs[:i] + (nr,) + effs[i + 1:], envl=envl - dec), i + 1))
            else:
                out.append(("Interrupt", s._replace(effs=set_rec(effs, i, st=IN_DOUBT), envl=envl - dec), i + 1))
    for i, r in enumerate(effs):
        if r.st == IN_DOUBT:
            out.append(("ResolveDone", s._replace(effs=set_rec(effs, i, st=RELEASED)), i + 1))
    for i, r in enumerate(effs):
        if r.st == IN_DOUBT:
            out.append(("ResolveNotDone", s._replace(effs=set_rec(effs, i, st=RELEASING)), i + 1))
    for i, r in enumerate(effs):
        if r.st == IN_DOUBT:
            out.append(("OwnerRefuse", s._replace(effs=set_rec(effs, i, st=REFUSED)), i + 1))
    for i, r in enumerate(effs):
        if r.st == COMPENSATING:
            out.append(("CompOK", s._replace(effs=set_rec(effs, i, st=COMPENSATED)), i + 1))
    for i, r in enumerate(effs):
        if r.st == COMPENSATING and env_ok:
            out.append(("CompFail", s._replace(effs=set_rec(effs, i, st=COMPENSATION_FAILED), envl=envl - dec), i + 1))
    for i, r in enumerate(effs):
        if r.st == COMPENSATION_FAILED:
            out.append(("CompRetry", s._replace(effs=set_rec(effs, i, st=COMPENSATING)), i + 1))
    for i, r in enumerate(effs):
        if r.st == CONFIRMING:
            out.append(("ConfirmOK", s._replace(effs=set_rec(effs, i, st=CONFIRMED)), i + 1))
    for i, r in enumerate(effs):
        # "CONFIRMING retries until acknowledged [...] ends as UNDELIVERED after a bounded retry" (EC 3.4):
        # with a bounded environment the budget bounds it; unbounded, one re-send per record
        if r.st == CONFIRMING and env_ok and (not unb or not r.rs):
            if unb:
                out.append(("ConfirmResend", s._replace(effs=set_rec(effs, i, rs=True)), i + 1))
            else:
                out.append(("ConfirmResend", s._replace(envl=envl - 1), i + 1))
    for i, r in enumerate(effs):
        if r.st == CONFIRMING and env_ok:
            out.append(("ConfirmUndelivered", s._replace(effs=set_rec(effs, i, st=UNDELIVERED), envl=envl - dec), i + 1))
    for i, r in enumerate(effs):
        if r.st == REVOKING:
            out.append(("RevokeOK", s._replace(effs=set_rec(effs, i, st=REVOKED)), i + 1))

    # ---- guest faults (F1), only while the guest runs
    if running and s.fl > 0:
        fl = s.fl if "no-retry-budget" in mut else s.fl - 1
        if cfg.routing == "RF":
            out.append(("Fault", route_abort(s._replace(fl=fl), cfg), 0))
        else:
            out.append(("Fault", s._replace(mode="T2", fl=fl), 0))
    if running and s.fl > 0 and cfg.latent and not s.bad:
        out.append(("LatentFault", s._replace(bad=True, fl=s.fl - 1), 0))

    # ---- Tier 2 decisions
    if s.mode == "T2":
        out.append(("Tier2Rollback", rerun_after_abort(abort_top(s, cfg), s, cfg), 0))
    if s.mode == "T2":
        out.append(("Tier2Patch", s._replace(mode="RUN", bad=False), 0))
    if s.mode == "STOP":
        out.append(("Tier2Patch", begin_top(s, cfg)._replace(bad=False), 0))
    if s.mode == "T2":
        out.append(("Halt", no_txn(abort_top(s, cfg), cfg, "HALT") if cfg.halt == "abort" else s._replace(mode="HALT"), 0))
    if s.mode == "STOP":
        out.append(("Halt", s._replace(mode="HALT"), 0))

    # ---- inputs (IN-1), delivered only while the guest runs; logged in the innermost open transaction
    if running and s.uns < cfg.uns:
        if s.depth == 2:
            out.append(("UnsArrive", s._replace(uns=s.uns + 1, got=s.got | {0}, ilog2=s.ilog2 | {0}), 0))
        else:
            out.append(("UnsArrive", s._replace(uns=s.uns + 1, got=s.got | {0}, ilog=s.ilog | {0}), 0))
    if running and cfg.uns:
        for i, r in enumerate(effs):
            c = effective(cfg, P[r.t - 1])[0]
            if c in ("REP", "COM") and r.st in VISIBLE and not r.resp:
                e2 = set_rec(effs, i, resp=True)
                if (i + 1) in s.ab and cfg.late == "drop":
                    out.append(("RespArrive", s._replace(effs=e2), i + 1))
                elif s.depth == 2:
                    out.append(("RespArrive", s._replace(effs=e2, got=s.got | {i + 1}, ilog2=s.ilog2 | {i + 1}), i + 1))
                else:
                    out.append(("RespArrive", s._replace(effs=e2, got=s.got | {i + 1}, ilog=s.ilog | {i + 1}), i + 1))

    # ---- IN-2 and IN-3 guest steps, and the supervisor clock (bounded)
    if guest and o.k == "RND":   # IN-2: a value from a generation an aborted run already drew is a replay
        out.append(("Draw", s._replace(pc=s.pc + 1, drawn=s.drawn | {s.eid},
                                       gh=s.gh | ({"IN2"} if s.eid in s.burnt else set())), 0))
    if guest and o.k == "TIM":   # IN-3: no read earlier than any read before it, aborted runs included
        out.append(("ReadClock", s._replace(pc=s.pc + 1, tmax=max(s.tmax, s.clk),
                                            gh=s.gh | ({"IN3"} if s.clk < s.tmax else set())), 0))
    if running and s.clk < cfg.clock:
        out.append(("Tick", s._replace(clk=s.clk + 1), 0))

    # ---- deliberately broken variants that add a step (reviewer's T-4 probes)
    if ex and s.depth == 1 and "exhaust-refuse" in mut and P[s.pc - 1].k == "E":
        rec = R(s.pc, REFUSED, "L1", False, "-", s.bad, False, CK_NA, False)
        out.append(("ExhaustRefuse", s._replace(pc=s.pc + 1, effs=s.effs + (rec,)), 0))
    if ex and s.depth == 1 and "exhaust-abort" in mut and s.fl > 0:     # spends the fault budget
        out.append(("ExhaustAbort", route_abort(s._replace(fl=s.fl - 1), cfg), 0))
    if ex and s.depth == 1 and "exhaust-abort-free" in mut:             # does not
        out.append(("ExhaustAbort", route_abort(s, cfg), 0))
    return out


# ---------------------------------------------------------------- invariants
def terminated(s):
    return s.mode in ("DONE", "HALT") and all(r.st in TERMINAL for r in s.effs)


def visible(cfg, r):
    """The effect has left: the outside can observe it (INTERNAL's FINAL never left)."""
    return r.st in VISIBLE and not (r.st == FINAL and effective(cfg, cfg.P[r.t - 1])[0] == "INT")


# Inv, in the order TLC checks them (the first violated one is reported)
INVARIANTS = ["T2", "T7", "AbortEv", "NoCommittedDiscard", "T8", "E2", "E4", "E1", "E7", "IN1a", "IN1b",
              "IN2", "IN3"]
# action properties, checked on every transition after the invariants of a new state, in this order
ACTION_PROPS = ["T4Act", "T7Seal", "EdgesOK"]
# situations: "X never happens", checked one at a time; a violation is a witness that X is reachable
SITUATIONS = ["E7Literal", "NoWrongRelease", "NoWrongReleaseA1", "NoWrongReleaseA2", "NoUrgentBlocked",
              "NoForcedMerge", "AbortTransparent", "NoE1Breach", "NoInDoubt", "NoStalledHold"]
E2_PARAMS = ("HLD", TOP_A, "S", "ONCE")


def violated(s, cfg):
    """Names (from INVARIANTS and SITUATIONS) false in state s."""
    P = cfg.P
    v = set()
    if "T2" in s.gh:
        v.add("T2")
    if "FM" in s.gh:
        v.add("NoForcedMerge")
    for g in ("IN2", "IN3"):
        if g in s.gh:
            v.add(g)
    if s.mode in ("PREPI", "PREPF") and s.depth != 1:
        v.add("T8")
    for k, r in enumerate(s.effs, 1):
        o = P[r.t - 1]
        d, e = o.c, effective(cfg, o)
        c = e[0]
        f = fate(s, k)
        vis = visible(cfg, r)
        case_a = r.st in HELD_VIS and f == "C" and assured(cfg, r)
        if vis:
            case_b = r.obl and ((d == "REP" and r.st in EARLY_REP) or (d == "COM" and r.st in EARLY_COM)
                                or (d == "REV" and r.st in TENT))
            if not (case_a or case_b):
                v.add("E1")
        if d == "UNK" and (e != E2_PARAMS or (r.st in PENDING_HELD and s.mode not in ("PREPF", "FC"))
                           or (vis and not case_a)):
            v.add("E2")
        if r.st in (EARLY_REP | EARLY_COM | TENT) and c != "INT" and not r.obl:
            v.add("E4")
        if r.own == "C" and (f != "C" or r.gchk == CK_FAIL):
            v.add("T7")
        if (r.own == "X") != (f == "X"):
            v.add("AbortEv")
        if r.st == DISCARDED and f != "X":
            v.add("NoCommittedDiscard")
        if r.st in (FINAL, CONFIRMING, CONFIRMED, UNDELIVERED) and f != "C":
            v.add("T8")
        if r.bad and c == "HLD" and r.st in HELD_VIS:
            v.add("NoWrongRelease")
            if required_assurance(o) >= 1:
                v.add("NoWrongReleaseA1")
            if required_assurance(o) == 2:
                v.add("NoWrongReleaseA2")
        if s.mode == "T2" and r.st == HELD and r.own in ("L1", "L2"):
            v.add("NoStalledHold")
        if r.st in ABORT_SEEN:
            v.add("AbortTransparent")
        if r.st == COMPENSATION_FAILED:
            v.add("NoE1Breach")
        if r.st == IN_DOUBT:
            v.add("NoInDoubt")
        for j in range(k, len(s.effs)):
            q = s.effs[j]
            if P[q.t - 1].ch != o.ch or r.st not in PENDING_HELD or not visible(cfg, q):
                continue
            v.add("E7Literal")
            if c == "HLD" and effective(cfg, P[q.t - 1])[0] == "HLD" and q.st in HELD_VIS:
                v.add("E7")
    if s.mode == "FC" and eligible(cfg, s.effs[-1]) and not release_order_ok(s, cfg, len(s.effs) - 1):
        v.add("NoUrgentBlocked")
    if cfg.uns:
        if (s.uns >= 1 and 0 not in s.got) or any(r.resp and fate(s, k) != "X" and k not in s.got
                                                  for k, r in enumerate(s.effs, 1)):
            v.add("IN1a")
        if any(fate(s, k) == "X" and k in s.got for k in range(1, len(s.effs) + 1)):
            v.add("IN1b")
    return v


def edge_cond(cfg, s, t, k, a, b):
    """The condition EC 3.4 labels each edge with, judged from the transaction machine (fate), the
    declared class and the record's assurance: not only that the edge exists."""
    r = s.effs[k - 1]
    o = cfg.P[r.t - 1]
    if (a, b) in ((HELD, DISCARDED), (CLASSIFIED, DISCARDED), (RELEASED_TENTATIVE, REVOKING)):
        return fate(t, k) == "X"                          # abort of an enclosing transaction
    if (a, b) == (HELD, RELEASING):
        return fate(t, k) == "C" and assured(cfg, r)      # final commit, assurance reached
    if (a, b) == (HELD, REFUSED):
        return fate(t, k) == "C" and not assured(cfg, r)  # max_hold passed after commit, assurance not reached
    if (a, b) in ((RELEASED_EARLY, FINAL), (RELEASED_TENTATIVE, CONFIRMING), (CLASSIFIED, FINAL)):
        return fate(t, k) == "C"                          # final commit
    if (a, b) == (RELEASED_EARLY, ORPHANED):
        return fate(t, k) == "X" and o.c == "REP"         # abort, REPLAYABLE
    if (a, b) == (RELEASED_EARLY, COMPENSATING):
        return fate(t, k) == "X" and o.c == "COM"         # abort, COMPENSABLE
    if (a, b) == (RELEASING, IN_DOUBT):
        return effective(cfg, o)[3] == "ONCE"             # interrupted, retry = ONCE
    return True


def edges_ok(s, t, cfg):
    """Every record changes state only along an edge of EC 3.4 (EDGES_FIX with the D1 fix), under the
    edge's condition; a new record is REFUSED only inside a child or with no reserve."""
    edges = EDGES_FIX if cfg.internal == "fixed" else EDGES_34
    if len(t.effs) < len(s.effs):
        return False
    for k, r in enumerate(t.effs, 1):
        if k <= len(s.effs):
            a, b = s.effs[k - 1].st, r.st
            if a == b:
                continue
            if (a, b) not in edges or not edge_cond(cfg, s, t, k, a, b):
                return False
        elif r.st not in ISSUE_STATES or (r.st == REFUSED and not (s.depth == 2 or exhausted(s, cfg))):
            return False
    return True


CAUSES = ("Fault", "LatentFault", "ChildDeadline")


def t4_ok(s, t, cfg, succ):
    """T-4 as an action: while the open transaction's reserve is exhausted, a step that is not a guest
    fault or a deadline expiry neither issues nor refuses, aborts, restores, nor changes a record of
    an open transaction: the way on is an early commit. Under the amended T-4 (D6) a child may abort."""
    if not exhausted(s, cfg) or (cfg.early == "amended" and s.depth == 2):
        return True
    if any(lab in CAUSES and u == t for lab, u, _ in succ):
        return True
    return (len(t.effs) == len(s.effs) and t.ab == s.ab and t.mem == s.mem
            and all(t.effs[k - 1].st == r.st for k, r in enumerate(s.effs, 1) if fate(s, k) in ("L1", "L2")))


def action_violations(s, t, cfg, succ, props):
    v = []
    for p in props:
        if p == "T4Act" and not t4_ok(s, t, cfg, succ):
            v.append(p)
        elif p == "T7Seal" and s.chk == CK_FAIL and any(lab == "Commit" and u == t for lab, u, _ in succ):
            v.append(p)       # a failed check seals nothing (TX T-7)
        elif p == "EdgesOK" and not edges_ok(s, t, cfg):
            v.append(p)
    return v


# ---------------------------------------------------------------- search
def explore(cfg, check=None, props=None, coverage=False):
    """BFS over every reachable state; stops at the first violation. `check`: state invariants or
    situations, in order (default INVARIANTS); `props`: action properties (default ACTION_PROPS)."""
    check = list(INVARIANTS if check is None else check)
    props = list(ACTION_PROPS if props is None else props)
    start = initial(cfg)
    parent = {start: None}
    q = deque([start])
    adj = {}
    violation = None
    deadlocks = []
    cov = set()
    self_loops = 0
    names = [x for x in check if x in violated(start, cfg)]
    if names:
        violation = (names[0], start, None)
    while q and violation is None:
        s = q.popleft()
        succ = successors(s, cfg)
        adj[s] = [(t, (lab, i)) for lab, t, i in succ]
        if not succ and not terminated(s):
            deadlocks.append(s)
        for label, t, i in succ:
            if t == s:
                self_loops += 1
            if coverage:
                for k, r in enumerate(t.effs):
                    a = s.effs[k].st if k < len(s.effs) else "new"
                    if a != r.st or (label == "Interrupt" and a == RELEASING) or \
                            (label == "ConfirmResend" and a == CONFIRMING):
                        cov.add((a, r.st))
            if t not in parent:
                parent[t] = (s, label)
                q.append(t)
                names = [x for x in check if x in violated(t, cfg)]
                if names:
                    violation = (names[0], t, None)
                    break
            a = action_violations(s, t, cfg, succ, props)
            if a:
                violation = (a[0], s, label)
                break
    cyc = None
    if violation is None:
        cyc = fair_cycle(adj, service_constraints(cfg, max((len(x.effs) for x in parent), default=0)))
    return {"states": len(parent), "violation": violation, "deadlocks": deadlocks, "cycle": cyc,
            "parent": parent, "adj": adj, "coverage": cov, "self_loops": self_loops}


def service_constraints(cfg, nrec):
    """Strong fairness of each success step (fair = "service"), as ServiceFair in TxEffects.tla: a send
    eventually gets through, the device or owner eventually answers, a compensation eventually
    succeeds, a confirm eventually ends, a revoke is eventually acknowledged or its window passes.
    One constraint per action over all records: each step takes its record to a terminal state, so
    per action and per record are the same here."""
    if cfg.fair != "service":
        return []
    groups = [("Perform",), ("ResolveDone", "OwnerRefuse"), ("CompOK",), ("ConfirmOK", "ConfirmUndelivered"),
              ("RevokeOK",)]
    return [frozenset((lab, i) for lab in g for i in range(1, nrec + 1)) for g in groups]


def sccs(nodes, succ):
    """Tarjan's strongly connected components of the subgraph on `nodes` (iterative)."""
    index, low, onstack, stack, out = {}, {}, set(), [], []
    counter = 0
    for root in nodes:
        if root in index:
            continue
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        onstack.add(root)
        work = [(root, iter(succ(root)))]
        while work:
            v, it = work[-1]
            pushed = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    onstack.add(w)
                    work.append((w, iter(succ(w))))
                    pushed = True
                    break
                if w in onstack and index[w] < low[v]:
                    low[v] = index[w]
            if pushed:
                continue
            work.pop()
            if work:
                u = work[-1][0]
                if low[v] < low[u]:
                    low[u] = low[v]
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    onstack.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                out.append(comp)
    return out


def fair_cycle(adj, constraints):
    """A reachable non-terminating behaviour that is fair: a cycle (self-loops are stuttering, as in
    TLA+, and do not count) satisfying weak fairness of Next (any cycle does) and, per constraint (a
    set of (action, record) keys), strong fairness: enabled infinitely often => taken infinitely
    often. Emerson-Lei: an SCC that enables a constraint it never takes inside is pruned of the
    states that enable it, and searched again. A non-terminated state whose only steps are
    self-loops is a stuck behaviour. Returns a state on such a behaviour, or None."""
    for v, es in adj.items():
        if es and all(t == v for t, _ in es) and not terminated(v):
            return v
    work = [set(adj)]
    while work:
        S = work.pop()
        for comp in sccs(S, lambda v: [t for t, _ in adj.get(v, ()) if t in S and t != v]):
            C = set(comp)
            if len(C) == 1:
                continue
            inside = {key for v in C for t, key in adj.get(v, ()) if t in C and t != v}
            bad = [A for A in constraints
                   if any(key in A for v in C for t, key in adj.get(v, ()) if t != v) and not (inside & A)]
            if not bad:
                return comp[0]
            C2 = {v for v in C if not any(key in A for A in bad for t, key in adj.get(v, ()) if t != v)}
            if C2:
                work.append(C2)
    return None


def leads_to(res, cfg, nrec):
    """On an acyclic, deadlock-free graph (pass runs): for each record k, HeldResolved
    (HELD ~> RELEASED | DISCARDED | REFUSED) and CommittedReleased (HELD, committed by the transaction
    machine, assurance reached ~> RELEASING | RELEASED | IN_DOUBT). good_k(s): every path from s
    reaches Q_k. Returns the names that fail."""
    adj = res["adj"]
    order, seen = [], set()
    for root in adj:
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(adj.get(root, ())))]
        while stack:
            v, it = stack[-1]
            for t, _ in it:
                if t not in seen and t != v:
                    seen.add(t)
                    stack.append((t, iter(adj.get(t, ()))))
                    break
            else:
                stack.pop()
                order.append(v)

    def bits(pred, s):
        m = 0
        for k, r in enumerate(s.effs, 1):
            if pred(s, k, r):
                m |= 1 << k
        return m

    props = {
        "HeldResolved": (lambda s, k, r: r.st == HELD,
                         lambda s, k, r: r.st in (RELEASED, DISCARDED, REFUSED)),
        "CommittedReleased": (lambda s, k, r: r.st == HELD and fate(s, k) == "C" and assured(cfg, r),
                              lambda s, k, r: r.st in HELD_VIS),
    }
    failed = []
    for name, (P, Q) in props.items():
        good = {}
        full = (1 << (nrec + 1)) - 1
        for v in order:
            succ = [t for t, _ in adj.get(v, ()) if t != v]
            g = full
            for t in succ:
                g &= good[t]
            if not succ:
                g = 0
            good[v] = g | bits(Q, v)
            if bits(P, v) & ~good[v]:
                failed.append(name)
                break
    return failed


def trace(res, s):
    path = []
    while res["parent"].get(s) is not None:
        prev, label = res["parent"][s]
        path.append(label)
        s = prev
    return list(reversed(path))


# ---------------------------------------------------------------- the runs (shared with run_tlc.py)
# (name, config overrides, expect, checked names)
#   pass       every checked name holds, every action property holds, no deadlock, terminates (no fair
#              cycle), HeldResolved and CommittedReleased hold
#   violation  a checked invariant or action property is violated (mutants; faithful readings that fail)
#   liveness   no invariant or action property is violated but the encoding deadlocks or does not terminate
#   witness    a "never happens" situation is violated: the trace reaches it
#   equivalent a deliberately broken variant whose transition relation equals the model's: a pass whose
#              distinct-state count must equal its baseline's (the run named in kw["baseline"])
#   leadsto    a complete search with no invariant or action property violated, no deadlock, terminating,
#              where the leads-to property named in kw["leadsto"] fails
def M(*m):
    return frozenset(m)


NO_T4 = ["T7Seal", "EdgesOK"]


def _runs():
    runs = []
    for name, kw in [
        ("held", dict(prog="held")),
        ("held-t2f", dict(prog="held", routing="T2F")),
        ("early", dict(prog="early")),
        ("intunk", dict(prog="intunk")),
        ("nest-commit", dict(prog="nest-commit")),
        ("nest-abort", dict(prog="nest-abort")),
        ("nest-abort-held", dict(prog="nest-abort-held")),
        ("parent-held", dict(prog="parent-held")),
        ("assure", dict(prog="assure")),
        ("doubt", dict(prog="doubt")),
        ("latent-checks", dict(prog="latent", latent=True)),
        ("latent-nochecks", dict(prog="latent", latent=True, checks="none")),
        ("latent-checks-t2f", dict(prog="latent", latent=True, routing="T2F")),
        ("latent-checkmiss", dict(prog="latent", latent=True, checkmiss=True)),
        ("latent-noreopen", dict(prog="latent", latent=True, reopen="none")),
        ("a1-some", dict(prog="a1", latent=True, checks="some")),
        ("a1-some-checkmiss", dict(prog="a1", latent=True, checks="some", checkmiss=True)),
        ("inputs", dict(prog="inputs", uns=1)),
        ("inputs-nest", dict(prog="inputs-nest", uns=1, faults=1)),
        ("reserve-nest-commit", dict(prog="nest-commit", res=2)),
        ("reserve-nest-commit-3", dict(prog="nest-commit", res=3)),
        ("reserve-nest-abort", dict(prog="nest-abort", res=2)),
        ("reserve-held", dict(prog="held", res=1)),
        ("combo", dict(prog="combo")),
        ("nest-both", dict(prog="nest-both", faults=1)),
        ("nest-both-t2f", dict(prog="nest-both", faults=1, routing="T2F")),
        ("nest-both-nodeadline", dict(prog="nest-both", deadline=False)),
        ("held-f3-e2", dict(prog="held", faults=3, env=2)),
        ("early-e2", dict(prog="early", env=2)),
        ("inputs-e2", dict(prog="inputs", uns=1, env=2)),
        ("enttime", dict(prog="enttime", clock=2)),
        ("combo-latent-checks", dict(prog="combo", latent=True, faults=1)),
        ("nest-both-latent-checks", dict(prog="nest-both", latent=True, faults=1, deadline=False)),
        # unbounded environment failures (TX 3.2 F4), with the service fairness that liveness needs
        ("once-envinf-service", dict(prog="once", env=-1, fair="service")),
        ("doubt-envinf-service", dict(prog="doubt", env=-1, fair="service")),
        ("com-envinf-service", dict(prog="com", env=-1, fair="service")),
        ("tent-envinf-service", dict(prog="tent", env=-1, fair="service")),
        ("early-envinf-service", dict(prog="early", env=-1, fair="service")),
    ]:
        runs.append((name, kw, "pass", INVARIANTS))
    # situations the proposal says are reachable (witness), and where they are not (pass)
    for name, kw, sit, expect in [
        ("witness-wrong-release-A0", dict(prog="latent", latent=True, checks="none"), "NoWrongRelease", "witness"),
        ("no-wrong-release-with-checks", dict(prog="latent", latent=True), "NoWrongRelease", "pass"),
        ("witness-wrong-release-checkmiss", dict(prog="latent", latent=True, checkmiss=True), "NoWrongRelease",
         "witness"),
        ("no-wrong-release-A2-checkmiss", dict(prog="latent", latent=True, checkmiss=True), "NoWrongReleaseA2",
         "pass"),
        ("witness-wrong-release-A2-votemiss", dict(prog="latent", latent=True, checkmiss=True, votemiss=True),
         "NoWrongReleaseA2", "witness"),
        ("no-wrong-release-A1-ran", dict(prog="a1", latent=True, checks="none"), "NoWrongReleaseA1", "pass"),
        ("witness-wrong-release-A1-vacuous", dict(prog="a1", latent=True, checks="none", a1="vacuous"),
         "NoWrongReleaseA1", "witness"),
        ("witness-wrong-release-A1-checkmiss", dict(prog="a1", latent=True, checks="some", checkmiss=True),
         "NoWrongReleaseA1", "witness"),
        ("witness-e7-literal-mixed", dict(prog="mixed"), "E7Literal", "witness"),
        ("witness-urgent-blocked", dict(prog="assure"), "NoUrgentBlocked", "witness"),
        ("witness-abort-visible", dict(prog="early"), "AbortTransparent", "witness"),
        ("witness-e1-breach-reported", dict(prog="early"), "NoE1Breach", "witness"),
        ("witness-in-doubt", dict(prog="held"), "NoInDoubt", "witness"),
        ("witness-forced-merge", dict(prog="nest-commit", res=2, early="merge-child"), "NoForcedMerge", "witness"),
        ("witness-stalled-hold-t2f", dict(prog="held", routing="T2F"), "NoStalledHold", "witness"),
        ("no-stalled-hold-rf", dict(prog="held", routing="RF"), "NoStalledHold", "pass"),
    ]:
        runs.append((name, kw, expect, [sit]))
    # faithful readings that fail (defects); their fixed variants are pass runs above
    runs += [
        ("faithful-internal", dict(prog="intunk", internal="faithful"), "liveness", INVARIANTS),
        ("reading-release-skip-assure", dict(prog="assure", release="skip"), "violation", INVARIANTS),
        ("reading-release-skip-doubt", dict(prog="doubt", release="skip"), "violation", INVARIANTS),
        ("reading-halt-freeze-t2f", dict(prog="held", routing="T2F", halt="freeze"), "liveness", INVARIANTS),
        ("reading-halt-freeze-rf", dict(prog="held", routing="RF", halt="freeze"), "pass", INVARIANTS),
        ("faithful-late-response", dict(prog="inputs", uns=1, late="deliver"), "violation", INVARIANTS),
        ("reading-early-abort-child", dict(prog="nest-commit", res=2, early="abort-child"), "violation", INVARIANTS),
        ("reading-early-merge-child", dict(prog="nest-commit", res=2, early="merge-child"), "pass", INVARIANTS),
        ("reading-early-seal-as-is", dict(prog="nest-abort", res=2, early="seal-as-is"), "violation", INVARIANTS),
        ("reading-early-seal-as-is-T2", dict(prog="nest-abort", res=2, early="seal-as-is"), "violation", ["T2"]),
        ("reading-early-refuse", dict(prog="nest-commit", res=2, early="refuse"), "violation", INVARIANTS),
        # the same reading with T-4 not checked: it terminates through the child's deadline, and without
        # the deadline it deadlocks (the outcome the earlier model reported)
        ("reading-early-refuse-noT4", dict(prog="nest-commit", res=2, early="refuse", props=NO_T4), "pass",
         INVARIANTS),
        ("reading-early-refuse-noT4-nodeadline", dict(prog="nest-commit", res=2, early="refuse", deadline=False,
                                                     props=NO_T4), "liveness", INVARIANTS),
        ("faithful-prep-reopen", dict(prog="latent", latent=True, reopen="unbounded"), "liveness", INVARIANTS),
        ("once-envinf-weak", dict(prog="once", env=-1), "liveness", INVARIANTS),
        ("resend-envinf-weak", dict(prog="resend", env=-1), "liveness", INVARIANTS),
        ("com-envinf-weak", dict(prog="com", env=-1), "liveness", INVARIANTS),
    ]
    for m, prog, extra in [
        ("capture-every-write", "held", {}),
        ("no-reprotect-child", "nest-abort", {}),
        ("merge-overwrite", "nest-commit", {}),
        ("merge-drop", "nest-commit", {}),
        ("abort-child-not-first", "nest-commit", {}),
        ("child-abort-to-base", "nest-abort", {}),
        ("rerun-no-pc-restore", "held", {}),
        ("commit-keeps-pre", "held", {}),
        ("release-before-commit", "held", {}),
        ("release-on-child-commit", "nest-commit", {}),
        ("event-on-failed-check", "latent", dict(latent=True)),
        ("commit-ignores-check", "latent", dict(latent=True)),
        ("abort-keeps-held", "held", {}),
        ("child-abort-keeps-held", "nest-abort-held", {}),
        ("child-abort-hits-parent", "parent-held", {}),
        ("commit-drops-held", "doubt", {}),
        ("refuse-a0", "held", {}),
        ("no-obligation", "early", {}),
        ("held-as-replayable", "held", {}),
        ("unk-lowered", "intunk", {}),
        ("unk-long-resend", "intunk", {}),
        ("no-compensate", "early", {}),
        ("force-in-child", "nest-abort", {}),
        ("fc-skip-earlier", "held", {}),
        ("block-ignores-indoubt", "doubt", {}),
        ("ignore-assurance", "assure", {}),
        ("exhaust-refuse", "held", dict(res=1)),
        ("exhaust-abort-free", "held", dict(res=1)),
        ("no-reinject", "inputs", dict(uns=1)),
        ("keep-responses", "inputs", dict(uns=1)),
        ("child-keep-responses", "inputs-nest", dict(uns=1)),
        ("no-reseed", "enttime", dict(clock=2)),
        ("child-abort-no-reseed", "enttime", dict(clock=2)),
        ("clock-restored", "enttime", dict(clock=2)),
    ]:
        kw = dict(prog=prog, mut=M(m))
        kw.update(extra)
        runs.append(("mutant-" + m, kw, "violation", INVARIANTS))
    runs.append(("mutant-no-retry-budget", dict(prog="write", mut=M("no-retry-budget")), "liveness", INVARIANTS))
    # leads-to non-vacuity: a committed A0 effect refused, with EdgesOK (which catches it first) left out
    runs.append(("mutant-refuse-a0-leadsto", dict(prog="held", mut=M("refuse-a0"), props=["T4Act", "T7Seal"],
                                                  leadsto="CommittedReleased"), "leadsto", INVARIANTS))
    # an equivalent mutant: exhaustion aborts by spending a guest-fault slot, which is a guest fault at
    # that moment; its graph must equal reserve-held's (README, T-4)
    runs.append(("equivalent-exhaust-abort", dict(prog="held", res=1, mut=M("exhaust-abort"), baseline="reserve-held"),
                 "equivalent", INVARIANTS))
    return runs


RUNS = _runs()
EXTENDED = [
    ("nest-both-f2", dict(prog="nest-both"), "pass", INVARIANTS),
    ("combo-latent-checks-f2", dict(prog="combo", latent=True, faults=2), "pass", INVARIANTS),
]


RUN_ONLY_KEYS = ("baseline", "props", "leadsto")


def cfg_of(kw):
    return Cfg(**{k: v for k, v in kw.items() if k not in RUN_ONLY_KEYS})


def props_of(kw, check):
    """Action properties checked with a run: all of them with the invariants, none with a situation,
    or the list kw["props"] names."""
    if "props" in kw:
        return list(kw["props"])
    return list(ACTION_PROPS) if list(check) == INVARIANTS else []


def run_one(name, kw, expect, check):
    cfg = cfg_of(kw)
    t0 = time.time()
    props = props_of(kw, check)
    res = explore(cfg, check=check, props=props)
    v = res["violation"]
    nrec = max(len(x.effs) for x in res["parent"])
    out = {"name": name, "config": cfg.as_dict(), "expect": expect, "check": check, "props": props,
           "states": res["states"], "violated": v[0] if v else None,
           "trace": (trace(res, v[1]) + ([v[2]] if v[2] else [])) if v else None,
           "deadlock": bool(res["deadlocks"]),
           "deadlock_trace": trace(res, res["deadlocks"][0]) if res["deadlocks"] else None,
           "cycle": res["cycle"] is not None, "self_loops": res["self_loops"], "max_records": nrec,
           "leads_to_failed": None}
    if expect in ("pass", "equivalent", "leadsto") and not v and not res["deadlocks"] and res["cycle"] is None:
        out["leads_to_failed"] = leads_to(res, cfg, nrec) if cfg.fair == "weak" else []
    out["seconds"] = round(time.time() - t0, 2)
    if expect in ("pass", "equivalent"):
        ok = not v and not res["deadlocks"] and res["cycle"] is None and out["leads_to_failed"] == []
    elif expect in ("violation", "witness"):
        ok = v is not None
    elif expect == "leadsto":
        ok = (not v and not res["deadlocks"] and res["cycle"] is None
              and kw["leadsto"] in (out["leads_to_failed"] or []))
    else:  # liveness: the encoding gets stuck (deadlock) or has a (fair) cycle (no termination)
        ok = not v and (bool(res["deadlocks"]) or res["cycle"] is not None)
    out["ok"] = ok
    return out


def coverage_report():
    """Which EC 3.4 edges the pass runs exercise (the D1-fixed edge set)."""
    seen = set()
    for name, kw, expect, check in RUNS:
        if expect != "pass":
            continue
        seen |= explore(cfg_of(kw), check=check, props=props_of(kw, check), coverage=True)["coverage"]
    issued = {b for a, b in seen if a == "new"}
    moved = {(a, b) for a, b in seen if a != "new"}
    return {"issue_states": sorted(issued), "edges_seen": sorted(moved),
            "edges_not_seen": sorted(e for e in EDGES_FIX if e not in moved and e[0] != PROPOSED
                                     and not (e[0] == CLASSIFIED and e[1] in issued))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--coverage", action="store_true")
    ap.add_argument("--extended", action="store_true")
    a = ap.parse_args()
    if a.coverage:
        print(json.dumps(coverage_report(), indent=1))
        return
    results = []
    runs = RUNS + (EXTENDED if a.extended else [])
    for name, kw, expect, check in runs:
        if a.only and name not in a.only:
            continue
        r = run_one(name, kw, expect, check)
        results.append(r)
        extra = ""
        if r["violated"]:
            extra = f"violated={r['violated']} trace: {' -> '.join(r['trace'])}"
        elif r["deadlock"]:
            extra = f"deadlock after: {' -> '.join(r['deadlock_trace'])}"
        elif r["cycle"]:
            extra = "cycle (does not terminate)"
        if r["leads_to_failed"]:
            extra += f" leads-to failed: {r['leads_to_failed']}"
        print(f"{'OK ' if r['ok'] else 'BAD'} {name:36s} expect={expect:10s} states={r['states']:>8} "
              f"{r['seconds']:>6}s {extra}", flush=True)
    if a.json:
        json.dump(results, open(a.json, "w"), indent=1)
    sys.exit(0 if all(r["ok"] for r in results) else 1)


if __name__ == "__main__":
    main()
