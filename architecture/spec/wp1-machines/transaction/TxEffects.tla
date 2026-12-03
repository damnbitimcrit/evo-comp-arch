------------------------------ MODULE TxEffects ------------------------------
(***************************************************************************)
(* wp1 transaction machine (transactional proposal TX 4.1-4.6, invariant   *)
(* numbering TX 3.3) composed with the per-effect machine                  *)
(* (effect-commitment proposal EC 3.3-3.6), branch origin/ws/wp1.          *)
(*                                                                         *)
(* Same abstraction as explore_tx.py (README.md, "Abstractions"): one      *)
(* partition, one vCPU, durability D0; a guest program of a few ops runs   *)
(* in back-to-back EPOCH transactions, the supervisor may end an interval  *)
(* at any point after progress; units hold 0/1 and a write toggles; pc and *)
(* a corrupt bit are the rest of R(t); effect() is one atomic supervisor   *)
(* step; F1 guest faults (detected anywhere the guest runs, or undetected) *)
(* come from a budget outside R(t); environment failures from a budget or  *)
(* unbounded (Env = -1).                                                   *)
(*                                                                         *)
(* The whole state is one record-valued variable x, so composite steps     *)
(* (abort children first, then the top level, then re-run) are written as  *)
(* operators on records. Constants select a program, the readings of       *)
(* ambiguous text, and deliberately broken variants (Mut). The disjuncts   *)
(* of Next are in the order explore_tx.py generates successors.            *)
(*                                                                         *)
(* The transaction machine and the effect machine each keep their own view *)
(* of every effect record: the effect machine its field own; the           *)
(* transaction machine the ranges n1, n2 (the records issued since the     *)
(* open top-level transaction and child began: TX 4.1 effects_ref) and the *)
(* set ab of records whose transaction it aborted, from which FateOf       *)
(* derives its view. Invariants compare the two.                           *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets

CONSTANTS ProgName,       \* which guest program (Prog below)
          Faults,         \* F1 budget: detected and undetected guest faults, and a failed prepare's retries
          Env,            \* environment failures (interrupted release, failed compensation, lost confirm)
          EnvInf,         \* environment failures unbounded (TX 3.2 F4); then Env is unused and envl stays -1
          Latent,         \* undetected faults possible
          Checks,         \* pre-commit checks run at every prepare "all", at none "none", or at some "some"
          CheckMiss,      \* the checks may pass a corrupt state
          VoteMiss,       \* the A2 vote may agree on an effect computed from corrupt state
          A1Reading,      \* "ran": A1 needs checks that ran and passed | "vacuous": no checks counts as passed
          Routing,        \* "RF" rollback first (D10) | "T2F" Tier 2 first
          HaltPolicy,     \* "abort" | "freeze": what HALT does to an open transaction
          ReleasePolicy,  \* "block" | "skip": reading of "per channel, in issue order"
          InternalPolicy, \* "faithful" (EC 3.4 as written) | "fixed" (defect D1's fix)
          MaxUns,         \* unsolicited inputs that may arrive (0 or 1)
          LateResp,       \* "deliver" (log-then-deliver) | "drop" (standing rule): a response after its abort
          Res,            \* reserve units per top-level transaction (0: not modelled)
          EarlyPolicy,    \* reserve exhausted with a child open (T-4): "amended" (fix) | "abort-child"
                          \*   | "merge-child" | "seal-as-is" | "refuse"
          Clock,          \* ticks the supervisor clock may take; IN-2 and IN-3 modelled only if > 0
          Reopen,         \* a failed prepare returns to OPEN: "bounded" (retry budget) | "unbounded" | "none"
          Deadline,       \* a child's deadline may expire while it runs (TX 4.1)
          MaxRecs,        \* bound on the number of records, for the per-record liveness properties
          Mut             \* set of mutant names

NONE == -1
CkNA == 0    CkFail == 1    CkNone == 2    CkPass == 3   \* outcome of prepare's checks
TopA == 2                                                \* highest assurance modelled (A3 is not)

Op(k, u, c, ch, a, mh, r) == [k |-> k, u |-> u, c |-> c, ch |-> ch, a |-> a, mh |-> mh, r |-> r]
Wr(u)                      == Op("W", u, "-", 0, 0, "-", "-")
Ef(c, ch, a, mh, r)        == Op("E", 0, c, ch, a, mh, r)
Hl(ch)                     == Ef("HLD", ch, 0, "L", "RESEND")
OpBC == Op("BC", 0, "-", 0, 0, "-", "-")
OpCC == Op("CC", 0, "-", 0, 0, "-", "-")
OpAC == Op("AC", 0, "-", 0, 0, "-", "-")
OpRND == Op("RND", 0, "-", 0, 0, "-", "-")   \* draw entropy
OpTIM == Op("TIM", 0, "-", 0, 0, "-", "-")   \* read the clock

Prog == CASE ProgName = "held"        -> <<Wr(1), Hl(1), Wr(1), Ef("HLD", 1, 0, "S", "ONCE")>>
          [] ProgName = "early"       -> <<Ef("REP", 2, 0, "L", "RESEND"), Ef("COM", 3, 0, "L", "RESEND"),
                                           Ef("REV", 4, 0, "L", "RESEND")>>
          [] ProgName = "intunk"      -> <<Wr(1), Ef("INT", 5, 0, "L", "RESEND"), Ef("UNK", 6, 0, "L", "RESEND")>>
          [] ProgName = "nest-commit" -> <<Wr(1), OpBC, Wr(1), Wr(2), Hl(1), Ef("COM", 3, 0, "L", "RESEND"), OpCC>>
          [] ProgName = "nest-abort"  -> <<Wr(1), OpBC, Wr(1), Wr(2), Ef("REV", 4, 0, "L", "RESEND"),
                                           Ef("HLD", 1, 0, "S", "ONCE"), OpAC>>
          [] ProgName = "assure"      -> <<Ef("HLD", 1, 2, "L", "RESEND"), Ef("HLD", 1, 0, "S", "ONCE")>>
          [] ProgName = "doubt"       -> <<Ef("HLD", 1, 0, "L", "ONCE"), Ef("HLD", 1, 0, "L", "RESEND")>>
          [] ProgName = "mixed"       -> <<Hl(1), Ef("REP", 1, 0, "L", "RESEND")>>
          [] ProgName = "latent"      -> <<Wr(1), Hl(1), Ef("HLD", 2, 2, "L", "RESEND")>>
          [] ProgName = "inputs"      -> <<Ef("REP", 2, 0, "L", "RESEND"), Wr(1), Ef("COM", 3, 0, "L", "RESEND")>>
          [] ProgName = "write"       -> <<Wr(1)>>
          [] ProgName = "combo"       -> <<Wr(1), Ef("REP", 2, 0, "L", "RESEND"), Ef("HLD", 1, 2, "L", "RESEND"),
                                           Ef("COM", 3, 0, "L", "RESEND"), Ef("REV", 4, 0, "L", "RESEND"),
                                           Ef("HLD", 1, 0, "S", "ONCE")>>
          [] ProgName = "nest-both"   -> <<Wr(1), OpBC, Wr(1), Hl(1), Ef("COM", 3, 0, "L", "RESEND"), OpCC,
                                           OpBC, Wr(2), Ef("REV", 4, 0, "L", "RESEND"),
                                           Ef("HLD", 1, 0, "S", "ONCE"), OpAC, Ef("HLD", 1, 0, "S", "ONCE")>>
          [] ProgName = "enttime"     -> <<OpRND, OpTIM, Wr(1), OpBC, OpRND, OpTIM, OpAC, OpRND, OpTIM>>
          [] ProgName = "nest-abort-held" -> <<Wr(1), OpBC, Hl(1), Wr(1), OpAC, Wr(1)>>
          [] ProgName = "parent-held" -> <<Hl(1), OpBC, Wr(1), OpAC, Wr(1)>>
          [] ProgName = "inputs-nest" -> <<Ef("REP", 2, 0, "L", "RESEND"), OpBC, Ef("COM", 3, 0, "L", "RESEND"),
                                           OpAC, Wr(1)>>
          [] ProgName = "a1"          -> <<Wr(1), Ef("HLD", 1, 1, "L", "RESEND"), Ef("HLD", 2, 0, "L", "RESEND")>>
          [] ProgName = "once"        -> <<Ef("HLD", 1, 0, "L", "ONCE")>>
          [] ProgName = "resend"      -> <<Hl(1)>>
          [] ProgName = "com"         -> <<Ef("COM", 3, 0, "L", "RESEND")>>
          [] ProgName = "tent"        -> <<Ef("REV", 4, 0, "L", "RESEND")>>
NU == IF ProgName \in {"nest-commit", "nest-abort", "nest-both"} THEN 2 ELSE 1
N  == Len(Prog)
NT == [u \in 1..NU |-> NONE]
Zero == [u \in 1..NU |-> 0]
Unb == EnvInf

(* ---------------------------------------------------------------- EC 3.4 *)
Terminal == {"REFUSED", "DISCARDED", "RELEASED", "FINAL", "ORPHANED", "COMPENSATED", "CONFIRMED",
             "UNDELIVERED", "REVOKED"}
Edges34 == {<<"PROPOSED", "CLASSIFIED">>, <<"CLASSIFIED", "REFUSED">>, <<"CLASSIFIED", "HELD">>,
            <<"HELD", "DISCARDED">>, <<"HELD", "RELEASING">>, <<"HELD", "REFUSED">>,
            <<"RELEASING", "RELEASED">>, <<"RELEASING", "RELEASING">>, <<"RELEASING", "IN_DOUBT">>,
            <<"IN_DOUBT", "RELEASED">>, <<"IN_DOUBT", "RELEASING">>, <<"IN_DOUBT", "REFUSED">>,
            <<"CLASSIFIED", "RELEASED_EARLY">>, <<"RELEASED_EARLY", "FINAL">>, <<"RELEASED_EARLY", "ORPHANED">>,
            <<"RELEASED_EARLY", "COMPENSATING">>, <<"COMPENSATING", "COMPENSATED">>,
            <<"COMPENSATING", "COMPENSATION_FAILED">>, <<"COMPENSATION_FAILED", "COMPENSATING">>,
            <<"CLASSIFIED", "RELEASED_TENTATIVE">>, <<"RELEASED_TENTATIVE", "CONFIRMING">>,
            <<"CONFIRMING", "CONFIRMED">>, <<"CONFIRMING", "UNDELIVERED">>, <<"CONFIRMING", "CONFIRMING">>,
            <<"RELEASED_TENTATIVE", "REVOKING">>, <<"REVOKING", "REVOKED">>, <<"PROPOSED", "DISCARDED">>,
            <<"CLASSIFIED", "DISCARDED">>}
Edges == IF InternalPolicy = "fixed" THEN Edges34 \cup {<<"CLASSIFIED", "FINAL">>} ELSE Edges34
IssueStates == {"CLASSIFIED", "REFUSED", "HELD", "RELEASED_EARLY", "RELEASED_TENTATIVE"}
HeldVis  == {"RELEASING", "RELEASED", "IN_DOUBT"}
EarlyRep == {"RELEASED_EARLY", "FINAL", "ORPHANED"}
EarlyCom == {"RELEASED_EARLY", "FINAL", "COMPENSATING", "COMPENSATED", "COMPENSATION_FAILED"}
Tent     == {"RELEASED_TENTATIVE", "CONFIRMING", "CONFIRMED", "UNDELIVERED", "REVOKING", "REVOKED"}
VisibleSt == HeldVis \cup EarlyRep \cup EarlyCom \cup Tent
PendingHeld == {"HELD", "RELEASING", "IN_DOUBT"}
(* what the outside sees of an abort: a compensation or a revocation (REPLAYABLE is orphan-harmless; D7) *)
AbortSeen == {"COMPENSATING", "COMPENSATED", "COMPENSATION_FAILED", "REVOKING", "REVOKED"}

(* the class, assurance, max_hold and retry the supervisor handles an op with (E-2 for unknown) *)
Eff(o) == IF o.c = "UNK"
            THEN IF "unk-lowered" \in Mut THEN [c |-> "REP", a |-> 0, mh |-> "-", r |-> "-"]
                 ELSE IF "unk-long-resend" \in Mut THEN [c |-> "HLD", a |-> TopA, mh |-> "L", r |-> "RESEND"]
                 ELSE [c |-> "HLD", a |-> TopA, mh |-> "S", r |-> "ONCE"]
          ELSE IF o.c = "HLD" /\ "held-as-replayable" \in Mut
            THEN [c |-> "REP", a |-> 0, mh |-> "-", r |-> "-"]
          ELSE [c |-> o.c, a |-> o.a, mh |-> o.mh, r |-> o.r]
EC(r)   == Eff(Prog[r.t])
ReqA(o) == IF o.c = "UNK" THEN TopA ELSE IF o.c = "HLD" THEN o.a ELSE 0
NewRec(t, st, own, obl, aok, bad) == [t |-> t, st |-> st, own |-> own, obl |-> obl, aok |-> aok, bad |-> bad,
                                      resp |-> FALSE, gchk |-> CkNA, rs |-> FALSE]

VARIABLE x

Init == x = [mode |-> "RUN", depth |-> 1, mem |-> Zero, pc |-> 1, bad |-> FALSE, pre1 |-> NT, pre2 |-> NT,
             snap1 |-> Zero, snap2 |-> NT, pcAt |-> 1, badAt |-> FALSE, rerun |-> FALSE, effs |-> <<>>,
             fl |-> Faults, envl |-> IF EnvInf THEN -1 ELSE Env, gh |-> {}, got |-> {}, gotAt |-> {}, got2At |-> {}, ilog |-> {},
             ilog2 |-> {}, uns |-> 0, eid |-> 0, drawn |-> {}, burnt |-> {}, clk |-> 0, clkAt |-> 0, tmax |-> 0,
             n1 |-> 0, n2 |-> 0, ab |-> {}, chk |-> CkNA]
(* eid: entropy generation the guest can read; drawn: generations a draw used (ghost); burnt: those
   current at an abort after a draw from them (ghost, marked by every abort, separately from the
   reseed); clk: supervisor clock, outside R(t); clkAt: its value at begin, kept only for the mutant
   "clock-restored" (else 0); tmax: the latest time any attempt read (ghost); got2At, ilog2: the
   delivered inputs at the child's begin and the child's input log *)

(* the transaction machine's view of record k: X aborted, C committed, L2 open child, L1 open top *)
FateOf(s, k) == IF k \in s.ab THEN "X"
                ELSE IF s.depth = 2 /\ k > s.n2 THEN "L2"
                ELSE IF k > s.n1 THEN "L1"
                ELSE "C"

ClkAt(s) == IF "clock-restored" \in Mut THEN s.clk ELSE 0
(* IN-2 ghost, at every abort: the current generation is burnt if a draw used it *)
Burn(s) == IF Clock = 0 THEN s ELSE [s EXCEPT !.burnt = s.burnt \cup ({s.eid} \cap s.drawn)]
(* IN-2 at every abort: fresh entropy and a new generation identifier *)
Reseed(s) == IF Clock = 0 THEN s ELSE [s EXCEPT !.eid = IF "no-reseed" \in Mut THEN s.eid ELSE s.eid + 1]

(* ---------------------------------------------------------------- transaction operators *)
BeginTop(s, keep) ==
  IF keep  \* only under EarlyPolicy "seal-as-is": the open child survives the seal
    THEN [s EXCEPT !.mode = "RUN", !.depth = 2, !.pre1 = NT, !.snap1 = s.mem, !.pcAt = s.pc,
                   !.badAt = s.bad, !.rerun = FALSE, !.gotAt = s.got, !.clkAt = ClkAt(s), !.n1 = s.n2,
                   !.chk = CkNA]
    ELSE [s EXCEPT !.mode = "RUN", !.depth = 1, !.pre1 = IF "commit-keeps-pre" \in Mut THEN s.pre1 ELSE NT,
                   !.pre2 = NT, !.snap1 = s.mem, !.snap2 = NT, !.pcAt = s.pc, !.badAt = s.bad, !.rerun = FALSE,
                   !.gotAt = s.got, !.got2At = {}, !.ilog2 = {}, !.clkAt = ClkAt(s), !.n1 = Len(s.effs),
                   !.n2 = 0, !.chk = CkNA]

NoTxn(s, m) == [s EXCEPT !.mode = m, !.depth = 0, !.pre1 = NT, !.pre2 = NT, !.snap1 = NT, !.snap2 = NT,
                         !.pcAt = 0, !.badAt = FALSE, !.rerun = FALSE, !.gotAt = {}, !.got2At = {}, !.ilog2 = {},
                         !.clkAt = 0, !.n1 = Len(s.effs), !.n2 = 0, !.chk = CkNA]

CommitEdge(st) == CASE st = "RELEASED_EARLY" -> "FINAL"
                    [] st = "RELEASED_TENTATIVE" -> "CONFIRMING"
                    [] st = "CLASSIFIED" /\ InternalPolicy = "fixed" -> "FINAL"
                    [] OTHER -> st
ChecksOK(ck) == ck = CkPass \/ (ck = CkNone /\ A1Reading = "vacuous")

AbortEdge(r) == CASE r.st = "HELD" -> IF "abort-keeps-held" \in Mut THEN "HELD" ELSE "DISCARDED"
                  [] r.st = "RELEASED_EARLY" ->
                       IF EC(r).c = "REP" \/ "no-compensate" \in Mut THEN "ORPHANED" ELSE "COMPENSATING"
                  [] r.st = "RELEASED_TENTATIVE" -> "REVOKING"
                  [] r.st = "CLASSIFIED" /\ InternalPolicy = "fixed" -> "DISCARDED"
                  [] OTHER -> r.st

(* abort event for the levels L: the effect machine's side (own, st) *)
AbortRec(r, L) ==
  IF r.own \in L
    THEN LET nst == AbortEdge(r)
         IN [r EXCEPT !.st = nst, !.own = IF nst = "HELD" /\ "abort-keeps-held" \in Mut THEN "L1" ELSE "X"]
    ELSE r
AbortRecs(es, L) == [i \in 1..Len(es) |-> AbortRec(es[i], L)]

(* commit event of the top level, effect machine's side: own, 3.4 edges, reachable assurance *)
CommitRec(r, ok) ==
  IF r.own = "L1"
    THEN LET e == EC(r)
         IN [r EXCEPT !.own = "C",
                      !.st = IF "commit-drops-held" \in Mut /\ r.st = "HELD" THEN "DISCARDED" ELSE CommitEdge(r.st),
                      !.aok = IF e.c = "HLD" /\ e.a >= 1 THEN (IF ok THEN (IF e.a = 1 THEN "Y" ELSE "P") ELSE "N")
                              ELSE r.aok]
    ELSE r
CommitEvent(s) == [i \in 1..Len(s.effs) |-> CommitRec(s.effs[i], ChecksOK(s.chk))]
(* the seal, transaction machine's side: the sealed range keeps its generation's check outcome *)
Seal(s) == LET hi == IF s.depth = 2 THEN s.n2 ELSE Len(s.effs)
           IN [k \in 1..Len(s.effs) |-> IF s.n1 < k /\ k <= hi /\ k \notin s.ab
                                          THEN [s.effs[k] EXCEPT !.gchk = s.chk] ELSE s.effs[k]]

MergePre(p1, p2) ==
  [u \in 1..NU |-> IF "merge-overwrite" \in Mut THEN (IF p2[u] # NONE THEN p2[u] ELSE p1[u])
                   ELSE IF "merge-drop" \in Mut THEN p1[u]
                   ELSE IF p1[u] # NONE THEN p1[u] ELSE p2[u]]
MergeRec(r) ==
  IF r.own = "L2"
    THEN IF "release-on-child-commit" \in Mut THEN [r EXCEPT !.own = "C", !.st = CommitEdge(r.st)]
         ELSE [r EXCEPT !.own = "L1"]
    ELSE r
MergeChild(s) == [s EXCEPT !.depth = 1, !.pre1 = MergePre(s.pre1, s.pre2), !.pre2 = NT, !.snap2 = NT,
                           !.effs = [i \in 1..Len(s.effs) |-> MergeRec(s.effs[i])], !.n2 = 0,
                           !.ilog = s.ilog \cup s.ilog2, !.ilog2 = {}, !.got2At = {}]

(* IN-1 at an abort: re-inject unsolicited inputs (0) and responses to effects not issued inside the
   aborted transaction (records up to lo); drop responses to its own effects *)
Reinject(log, lo) == IF "no-reinject" \in Mut THEN {}
                     ELSE IF "keep-responses" \in Mut THEN log
                     ELSE {y \in log : y = 0 \/ y <= lo}

ChildRestore(s) == [u \in 1..NU |-> IF "child-abort-to-base" \in Mut /\ s.pre1[u] # NONE THEN s.pre1[u]
                                    ELSE IF s.pre2[u] # NONE THEN s.pre2[u] ELSE s.mem[u]]
(* abort of a child; the sticky ghost "T2" records a restore that differs from the child's begin *)
AbortChild(s) ==
  LET m   == ChildRestore(s)
      es0 == AbortRecs(s.effs, IF "child-abort-hits-parent" \in Mut THEN {"L1", "L2"} ELSE {"L2"})
      es  == IF "child-abort-keeps-held" \in Mut
               THEN [i \in 1..Len(s.effs) |-> IF s.effs[i].own = "L2" /\ s.effs[i].st = "HELD"
                                                THEN [es0[i] EXCEPT !.st = "HELD", !.own = "L1"] ELSE es0[i]]
               ELSE es0
      re  == IF "child-keep-responses" \in Mut THEN s.ilog2 ELSE Reinject(s.ilog2, s.n2)
      a   == Burn([s EXCEPT !.depth = 1, !.mem = m, !.pre2 = NT, !.snap2 = NT, !.effs = es,
                            !.gh = IF m = s.snap2 THEN s.gh ELSE s.gh \cup {"T2"},
                            !.ab = s.ab \cup ((s.n2 + 1)..Len(s.effs)), !.n2 = 0,
                            !.got = s.got2At \cup re, !.ilog = s.ilog \cup re, !.ilog2 = {}, !.got2At = {}])
  IN IF "child-abort-no-reseed" \in Mut THEN a ELSE Reseed(a)

TopRestore(s) == [u \in 1..NU |-> IF s.pre1[u] # NONE THEN s.pre1[u]
                                  ELSE IF s.depth = 2 /\ "abort-child-not-first" \notin Mut /\ s.pre2[u] # NONE
                                       THEN s.pre2[u]
                                  ELSE s.mem[u]]
(* abort(EPOCH): children first, restore, abort event, IN-1 re-injection, IN-2; T-2 against the base *)
AbortTop(s) ==
  LET m  == TopRestore(s)
      pc == IF "rerun-no-pc-restore" \in Mut THEN s.pc ELSE s.pcAt
      re == Reinject(s.ilog \cup s.ilog2, s.n1)
  IN Reseed(Burn([s EXCEPT !.mem = m, !.pc = pc, !.bad = s.badAt, !.effs = AbortRecs(s.effs, {"L1", "L2"}),
                           !.gh = IF m = s.snap1 /\ pc = s.pcAt THEN s.gh ELSE s.gh \cup {"T2"},
                           !.ab = s.ab \cup ((s.n1 + 1)..Len(s.effs)),
                           !.got = s.gotAt \cup re, !.ilog = re, !.ilog2 = {},
                           !.clk = IF "clock-restored" \in Mut THEN s.clkAt ELSE s.clk]))

RerunAfter(a, s) == [a EXCEPT !.mode = "RUN", !.depth = 1, !.pre1 = NT, !.pre2 = NT, !.snap1 = s.snap1,
                              !.snap2 = NT, !.pcAt = s.pcAt, !.badAt = s.badAt, !.rerun = TRUE,
                              !.gotAt = s.gotAt, !.got2At = {}, !.clkAt = s.clkAt, !.n1 = Len(a.effs), !.n2 = 0,
                              !.chk = CkNA]
(* rollback first (D10): re-run; a fault in a re-run attempt is reproduced: STOP, no transaction open *)
RouteAbort(s) == IF s.rerun THEN NoTxn(AbortTop(s), "STOP") ELSE RerunAfter(AbortTop(s), s)

(* the assurance the DECLARED class requires is reached (E-1 a): A1 needs the generation's checks
   (gchk, written by the transaction machine), A2 also the vote *)
Assured(r) == LET q == ReqA(Prog[r.t]) IN q = 0 \/ (ChecksOK(r.gchk) /\ (q = 1 \/ r.aok = "Y"))
(* release eligibility as the effect machine sees it (own, aok) *)
Eligible(r) == r.st = "HELD" /\ r.own = "C" /\ (EC(r).a = 0 \/ r.aok = "Y" \/ "ignore-assurance" \in Mut)

OrderOK(s, i) ==
  \/ "fc-skip-earlier" \in Mut /\ s.mode = "FC" /\ i = Len(s.effs)
  \/ \A j \in 1..(i - 1) :
       (Prog[s.effs[j].t].ch = Prog[s.effs[i].t].ch /\ EC(s.effs[j]).c = "HLD") =>
         IF ReleasePolicy = "block"
           THEN s.effs[j].st \notin (IF "block-ignores-indoubt" \in Mut THEN {"HELD", "RELEASING"} ELSE PendingHeld)
           ELSE ~(s.effs[j].st = "RELEASING" \/ Eligible(s.effs[j]))

(* what prepare's checks can report: none ran, passed, failed (with CheckMiss a corrupt state may pass) *)
ChkOut(s) == LET runs == CASE Checks = "none" -> {FALSE} [] Checks = "all" -> {TRUE} [] OTHER -> {TRUE, FALSE}
                 res(rn) == IF ~rn THEN {CkNone} ELSE IF ~s.bad THEN {CkPass}
                            ELSE IF CheckMiss THEN {CkFail, CkPass} ELSE {CkFail}
             IN UNION {res(rn) : rn \in runs}

(* ---------------------------------------------------------------- reserve (T-4) *)
CaptureNeeded(s, u) ==
  LET pre == IF s.depth = 1 THEN s.pre1 ELSE s.pre2
  IN IF s.depth = 2 /\ "no-reprotect-child" \in Mut /\ s.pre1[u] # NONE THEN FALSE
     ELSE pre[u] = NONE \/ "capture-every-write" \in Mut
NeedsRes(s, o) ==
  CASE o.k = "W" -> IF CaptureNeeded(s, o.u) THEN 1 ELSE 0
    [] o.k = "E" -> IF Eff(o).c # "HLD" \/ (Eff(o).mh = "S" /\ s.depth = 2 /\ "force-in-child" \notin Mut)
                    THEN 0 ELSE 1
    [] OTHER -> 0
Usage(s) == Cardinality({u \in 1..NU : s.pre1[u] # NONE}) + Cardinality({u \in 1..NU : s.pre2[u] # NONE})
            + Cardinality({i \in 1..Len(s.effs) : s.effs[i].own \in {"L1", "L2"} /\ s.effs[i].st = "HELD"})
Exhausted(s) == Res > 0 /\ s.mode = "RUN" /\ s.pc <= N /\ NeedsRes(s, Prog[s.pc]) = 1 /\ Usage(s) >= Res
CloseOf(p) == CHOOSE k \in p..N : Prog[k].k \in {"CC", "AC"} /\ \A j \in p..(k - 1) : Prog[j].k \notin {"CC", "AC"}

(* ---------------------------------------------------------------- actions *)
GuestMay == x.mode = "RUN" /\ x.pc <= N /\ ~Exhausted(x)

Write == /\ GuestMay /\ Prog[x.pc].k = "W"
         /\ LET u   == Prog[x.pc].u
                pre == IF x.depth = 1 THEN x.pre1 ELSE x.pre2
                np  == [pre EXCEPT ![u] = IF CaptureNeeded(x, u) THEN x.mem[u] ELSE pre[u]]
                m   == [x.mem EXCEPT ![u] = 1 - x.mem[u]]
            IN x' = IF x.depth = 1 THEN [x EXCEPT !.mem = m, !.pc = x.pc + 1, !.pre1 = np]
                                   ELSE [x EXCEPT !.mem = m, !.pc = x.pc + 1, !.pre2 = np]

(* effect() (EC 3.3), atomic: classify, then hold, refuse, record the obligation and leave, or force *)
Issue == /\ GuestMay /\ Prog[x.pc].k = "E"
         /\ LET o   == Prog[x.pc]
                e   == Eff(o)
                lvl == IF x.depth = 1 THEN "L1" ELSE "L2"
                inChildRefuse == e.c = "HLD" /\ e.mh = "S" /\ x.depth = 2 /\ "force-in-child" \notin Mut
                forced == e.c = "HLD" /\ e.mh = "S" /\ ~inChildRefuse
                nst == CASE e.c = "HLD" -> IF inChildRefuse THEN "REFUSED" ELSE "HELD"
                         [] e.c \in {"REP", "COM"} -> "RELEASED_EARLY"
                         [] e.c = "REV" -> "RELEASED_TENTATIVE"
                         [] OTHER -> "CLASSIFIED"
                rec == NewRec(x.pc, nst, lvl, e.c \in {"REP", "COM", "REV"} /\ "no-obligation" \notin Mut,
                              IF e.c = "HLD" /\ e.a >= 1 THEN "P" ELSE "-", x.bad)
            IN \E ck \in (IF forced THEN ChkOut(x) ELSE {x.chk}) :
                 x' = [x EXCEPT !.mode = IF forced THEN "PREPF" ELSE "RUN",
                                !.pc = IF forced THEN x.pc ELSE x.pc + 1, !.effs = Append(x.effs, rec), !.chk = ck]

BeginChild  == /\ GuestMay /\ Prog[x.pc].k = "BC" /\ x.depth = 1
               /\ x' = [x EXCEPT !.depth = 2, !.pre2 = NT, !.snap2 = x.mem, !.pc = x.pc + 1, !.n2 = Len(x.effs),
                                 !.got2At = x.got]
CommitChild == /\ GuestMay /\ Prog[x.pc].k = "CC" /\ x.depth = 2
               /\ x' = [MergeChild(x) EXCEPT !.pc = x.pc + 1]
AbortChildOp == /\ GuestMay /\ Prog[x.pc].k = "AC" /\ x.depth = 2
                /\ x' = [AbortChild(x) EXCEPT !.pc = x.pc + 1]

(* reserve exhausted with a child open; at depth 1 the only way on is Prepare *)
EarlyChild ==
  /\ Exhausted(x) /\ x.depth = 2
  /\ LET k == CloseOf(x.pc) IN
     CASE EarlyPolicy = "amended" -> x' = [AbortChild(x) EXCEPT !.pc = k + 1]
       [] EarlyPolicy = "abort-child" ->      \* then prepare an early commit (with its checks)
            \E ck \in ChkOut(x) : x' = [AbortChild(x) EXCEPT !.pc = k + 1, !.mode = "PREPI", !.chk = ck]
       [] EarlyPolicy = "merge-child" ->
            LET t == MergeChild(x)
            IN \E ck \in ChkOut(x) : x' = [t EXCEPT !.pc = k + 1, !.mode = "PREPI", !.gh = t.gh \cup {"FM"}, !.chk = ck]
       [] EarlyPolicy = "seal-as-is" -> \E ck \in ChkOut(x) : x' = [x EXCEPT !.mode = "PREPI", !.chk = ck]
       [] EarlyPolicy = "refuse" ->
            /\ Prog[x.pc].k = "E"
            /\ x' = [x EXCEPT !.pc = x.pc + 1, !.effs = Append(x.effs, NewRec(x.pc, "REFUSED", "L2", FALSE, "-", x.bad))]

(* "deadline ... on expiry a child aborts" (TX 4.1); the parent goes on after the child's end *)
ChildDeadline == /\ Deadline /\ x.mode = "RUN" /\ x.depth = 2 /\ x.pc <= N
                 /\ x' = [AbortChild(x) EXCEPT !.pc = CloseOf(x.pc) + 1]

Prepare == /\ x.mode = "RUN" /\ x.depth = 1 /\ x.pc > x.pcAt
           /\ \E ck \in ChkOut(x) : x' = [x EXCEPT !.mode = "PREPI", !.chk = ck]

(* T-7: seal, then the commit event; the successor EPOCH opens before the guest resumes *)
Commit == /\ x.mode \in {"PREPI", "PREPF"} /\ (x.chk \in {CkPass, CkNone} \/ "commit-ignores-check" \in Mut)
          /\ LET t0 == [x EXCEPT !.effs = CommitEvent(x), !.ilog = {}]
                 t  == [t0 EXCEPT !.effs = Seal(t0)]
             IN x' = IF x.mode = "PREPF" THEN NoTxn(t, "FC")
                     ELSE IF x.pc <= N THEN BeginTop(t, x.depth = 2)
                     ELSE NoTxn(t, "DONE")

(* a failed check seals nothing and raises no event; the detected fault is routed (TX 4.6) *)
PrepFail == /\ x.mode \in {"PREPI", "PREPF"} /\ x.chk = CkFail
            /\ LET t == IF "event-on-failed-check" \in Mut
                          THEN [x EXCEPT !.effs = [i \in 1..Len(x.effs) |->
                                  IF x.effs[i].own = "L1"
                                    THEN [x.effs[i] EXCEPT !.own = "C", !.st = CommitEdge(x.effs[i].st)]
                                    ELSE x.effs[i]]]
                          ELSE x
               IN x' = IF Routing = "T2F" /\ x.mode = "PREPI" THEN [t EXCEPT !.mode = "T2", !.chk = CkNA]
                       ELSE RouteAbort(t)
(* "a failed prepare may return to OPEN if the caller keeps running" (TX 4.2) *)
PrepReopen == /\ Reopen # "none" /\ x.mode = "PREPI" /\ x.chk = CkFail /\ (Reopen = "unbounded" \/ x.fl > 0)
              /\ x' = [x EXCEPT !.mode = "RUN", !.chk = CkNA, !.fl = IF Reopen = "unbounded" THEN x.fl ELSE x.fl - 1]

(* the forced commit ends: response delivered in the successor, which is committed too *)
FCFinish == /\ x.mode = "FC" /\ x.effs[Len(x.effs)].st \in {"RELEASED", "REFUSED"}
            /\ LET t == [x EXCEPT !.pc = x.pc + 1]
               IN x' = IF t.pc <= N THEN BeginTop(t, FALSE) ELSE NoTxn(t, "DONE")

Dec(v) == IF Unb THEN v ELSE v - 1
SetSt(i, v) == x' = [x EXCEPT !.effs[i].st = v]
SetStEnv(i, v) == x' = [x EXCEPT !.effs[i].st = v, !.envl = Dec(x.envl)]

ReleaseAt(i) ==
  LET r == x.effs[i]
      early == "release-before-commit" \in Mut /\ x.mode \in {"PREPI", "PREPF"} /\ r.own = "L1"
  IN /\ r.st = "HELD" /\ EC(r).c = "HLD"
     /\ Eligible(r) \/ (early /\ (EC(r).a = 0 \/ r.aok = "Y"))
     /\ OrderOK(x, i)
     /\ SetSt(i, "RELEASING")
VoteAt(i) == LET r == x.effs[i] IN
             /\ r.st = "HELD" /\ EC(r).c = "HLD" /\ EC(r).a = 2 /\ r.own = "C" /\ r.aok = "P" /\ (~r.bad \/ VoteMiss)
             /\ x' = [x EXCEPT !.effs[i].aok = "Y"]
TimeoutAt(i) == LET r == x.effs[i] IN
                /\ r.st = "HELD" /\ EC(r).c = "HLD" /\ r.own = "C" /\ (r.aok \in {"P", "N"} \/ "refuse-a0" \in Mut)
                /\ SetSt(i, "REFUSED")
PerformAt(i)   == x.effs[i].st = "RELEASING" /\ SetSt(i, "RELEASED")
InterruptAt(i) == /\ x.effs[i].st = "RELEASING" /\ x.envl # 0
                  /\ IF EC(x.effs[i]).r = "RESEND"
                       THEN x' = [x EXCEPT !.effs[i].rs = IF Unb THEN ~x.effs[i].rs ELSE x.effs[i].rs,
                                           !.envl = Dec(x.envl)]
                       ELSE SetStEnv(i, "IN_DOUBT")
ResolveDoneAt(i)    == x.effs[i].st = "IN_DOUBT" /\ SetSt(i, "RELEASED")
ResolveNotDoneAt(i) == x.effs[i].st = "IN_DOUBT" /\ SetSt(i, "RELEASING")
OwnerRefuseAt(i)    == x.effs[i].st = "IN_DOUBT" /\ SetSt(i, "REFUSED")
CompOKAt(i)    == x.effs[i].st = "COMPENSATING" /\ SetSt(i, "COMPENSATED")
CompFailAt(i)  == x.effs[i].st = "COMPENSATING" /\ x.envl # 0 /\ SetStEnv(i, "COMPENSATION_FAILED")
CompRetryAt(i) == x.effs[i].st = "COMPENSATION_FAILED" /\ SetSt(i, "COMPENSATING")
ConfirmOKAt(i) == x.effs[i].st = "CONFIRMING" /\ SetSt(i, "CONFIRMED")
(* "ends as UNDELIVERED after a bounded retry" (EC 3.4): bounded by the budget, or once per record *)
ConfirmResendAt(i) == /\ x.effs[i].st = "CONFIRMING" /\ x.envl # 0 /\ (~Unb \/ ~x.effs[i].rs)
                      /\ x' = IF Unb THEN [x EXCEPT !.effs[i].rs = TRUE] ELSE [x EXCEPT !.envl = x.envl - 1]
ConfirmUndeliveredAt(i) == x.effs[i].st = "CONFIRMING" /\ x.envl # 0 /\ SetStEnv(i, "UNDELIVERED")
RevokeOKAt(i)  == x.effs[i].st = "REVOKING" /\ SetSt(i, "REVOKED")

(* one named action per record step, so TLC's traces carry the same step names as the explorer's *)
Release == \E i \in 1..Len(x.effs) : ReleaseAt(i)
Vote == \E i \in 1..Len(x.effs) : VoteAt(i)
Timeout == \E i \in 1..Len(x.effs) : TimeoutAt(i)
Perform == \E i \in 1..Len(x.effs) : PerformAt(i)
Interrupt == \E i \in 1..Len(x.effs) : InterruptAt(i)
ResolveDone == \E i \in 1..Len(x.effs) : ResolveDoneAt(i)
ResolveNotDone == \E i \in 1..Len(x.effs) : ResolveNotDoneAt(i)
OwnerRefuse == \E i \in 1..Len(x.effs) : OwnerRefuseAt(i)
CompOK == \E i \in 1..Len(x.effs) : CompOKAt(i)
CompFail == \E i \in 1..Len(x.effs) : CompFailAt(i)
CompRetry == \E i \in 1..Len(x.effs) : CompRetryAt(i)
ConfirmOK == \E i \in 1..Len(x.effs) : ConfirmOKAt(i)
ConfirmResend == \E i \in 1..Len(x.effs) : ConfirmResendAt(i)
ConfirmUndelivered == \E i \in 1..Len(x.effs) : ConfirmUndeliveredAt(i)
RevokeOK == \E i \in 1..Len(x.effs) : RevokeOKAt(i)

Fault == /\ x.mode = "RUN" /\ x.fl > 0
         /\ LET f == IF "no-retry-budget" \in Mut THEN x.fl ELSE x.fl - 1
            IN x' = IF Routing = "RF" THEN RouteAbort([x EXCEPT !.fl = f])
                    ELSE [x EXCEPT !.mode = "T2", !.fl = f]
LatentFault == /\ x.mode = "RUN" /\ x.fl > 0 /\ Latent /\ ~x.bad
               /\ x' = [x EXCEPT !.bad = TRUE, !.fl = x.fl - 1]

Tier2Rollback == x.mode = "T2" /\ x' = RerunAfter(AbortTop(x), x)
Tier2Patch == \/ x.mode = "T2" /\ x' = [x EXCEPT !.mode = "RUN", !.bad = FALSE]
              \/ x.mode = "STOP" /\ x' = [BeginTop(x, FALSE) EXCEPT !.bad = FALSE]
Halt == \/ x.mode = "T2" /\ x' = IF HaltPolicy = "abort" THEN NoTxn(AbortTop(x), "HALT")
                                 ELSE [x EXCEPT !.mode = "HALT"]
        \/ x.mode = "STOP" /\ x' = [x EXCEPT !.mode = "HALT"]

(* IN-1: an input is logged in the innermost open transaction's log before delivery *)
UnsArrive == /\ x.mode = "RUN" /\ x.uns < MaxUns
             /\ x' = IF x.depth = 2
                       THEN [x EXCEPT !.uns = x.uns + 1, !.got = x.got \cup {0}, !.ilog2 = x.ilog2 \cup {0}]
                       ELSE [x EXCEPT !.uns = x.uns + 1, !.got = x.got \cup {0}, !.ilog = x.ilog \cup {0}]
RespArrive == /\ x.mode = "RUN" /\ MaxUns > 0
              /\ \E i \in 1..Len(x.effs) :
                   LET r == x.effs[i] IN
                   /\ EC(r).c \in {"REP", "COM"} /\ r.st \in VisibleSt /\ ~r.resp
                   /\ x' = IF i \in x.ab /\ LateResp = "drop"
                             THEN [x EXCEPT !.effs[i].resp = TRUE]
                             ELSE IF x.depth = 2
                               THEN [x EXCEPT !.effs[i].resp = TRUE, !.got = x.got \cup {i}, !.ilog2 = x.ilog2 \cup {i}]
                               ELSE [x EXCEPT !.effs[i].resp = TRUE, !.got = x.got \cup {i}, !.ilog = x.ilog \cup {i}]

(* IN-2: drawing from a generation that was current when an aborted run drew from it is a replay *)
Draw == /\ GuestMay /\ Prog[x.pc].k = "RND"
        /\ x' = [x EXCEPT !.pc = x.pc + 1, !.drawn = x.drawn \cup {x.eid},
                          !.gh = IF x.eid \in x.burnt THEN x.gh \cup {"IN2"} ELSE x.gh]
(* IN-3: no read earlier than a read before it, aborted runs included *)
ReadClock == /\ GuestMay /\ Prog[x.pc].k = "TIM"
             /\ x' = [x EXCEPT !.pc = x.pc + 1, !.tmax = IF x.clk > x.tmax THEN x.clk ELSE x.tmax,
                               !.gh = IF x.clk < x.tmax THEN x.gh \cup {"IN3"} ELSE x.gh]
Tick == x.mode = "RUN" /\ x.clk < Clock /\ x' = [x EXCEPT !.clk = x.clk + 1]

(* deliberately broken variants that add a step (T-4 probes) *)
ExhaustRefuse == /\ "exhaust-refuse" \in Mut /\ Exhausted(x) /\ x.depth = 1 /\ Prog[x.pc].k = "E"
                 /\ x' = [x EXCEPT !.pc = x.pc + 1,
                                   !.effs = Append(x.effs, NewRec(x.pc, "REFUSED", "L1", FALSE, "-", x.bad))]
ExhaustAbort == /\ Exhausted(x) /\ x.depth = 1
                /\ \/ "exhaust-abort" \in Mut /\ x.fl > 0 /\ x' = RouteAbort([x EXCEPT !.fl = x.fl - 1])
                   \/ "exhaust-abort-free" \in Mut /\ x' = RouteAbort(x)

Terminated == x.mode \in {"DONE", "HALT"} /\ \A i \in 1..Len(x.effs) : x.effs[i].st \in Terminal
Done == Terminated /\ UNCHANGED x   \* terminal states stutter; not a deadlock

Next == \/ Write \/ Issue \/ BeginChild \/ CommitChild \/ AbortChildOp \/ EarlyChild \/ ChildDeadline
        \/ Prepare \/ Commit \/ PrepFail \/ PrepReopen \/ FCFinish
        \/ Release \/ Vote \/ Timeout \/ Perform \/ Interrupt \/ ResolveDone \/ ResolveNotDone
        \/ OwnerRefuse \/ CompOK \/ CompFail \/ CompRetry \/ ConfirmOK \/ ConfirmResend
        \/ ConfirmUndelivered \/ RevokeOK
        \/ Fault \/ LatentFault \/ Tier2Rollback \/ Tier2Patch \/ Halt
        \/ UnsArrive \/ RespArrive \/ Draw \/ ReadClock \/ Tick
        \/ ExhaustRefuse \/ ExhaustAbort \/ Done

Spec == Init /\ [][Next]_x /\ WF_x(Next)
(* the liveness assumption made explicit (README, liveness): the success steps are strongly fair: a
   send eventually gets through, the device or owner eventually answers, a compensation eventually
   succeeds, a confirm eventually ends, a revoke is eventually acknowledged. Each takes its record to a
   terminal state, so it happens at most once per record and finitely often in all; strong fairness of
   each action over all records is then the same as strong fairness per record, and keeps TLC's
   normal form small (per record it grows as 2^(5 x MaxRecs)) *)
ServiceFair == /\ SF_x(Perform)
               /\ SF_x(ResolveDone \/ OwnerRefuse)
               /\ SF_x(CompOK)
               /\ SF_x(ConfirmOK \/ ConfirmUndelivered)
               /\ SF_x(RevokeOK)
SpecService == Spec /\ ServiceFair

(* ---------------------------------------------------------------- invariants (README) *)
Rec(i) == x.effs[i]
Idx == 1..Len(x.effs)
Fate(i) == FateOf(x, i)
Visible(r) == r.st \in VisibleSt /\ ~(r.st = "FINAL" /\ EC(r).c = "INT")
CaseA(i) == Rec(i).st \in HeldVis /\ Fate(i) = "C" /\ Assured(Rec(i))
CaseB(r) == /\ r.obl
            /\ \/ Prog[r.t].c = "REP" /\ r.st \in EarlyRep
               \/ Prog[r.t].c = "COM" /\ r.st \in EarlyCom
               \/ Prog[r.t].c = "REV" /\ r.st \in Tent

T2 == "T2" \notin x.gh                                         \* abort restores the begin state
(* commit event only for a transaction the transaction machine sealed, never after a failed check *)
T7 == \A i \in Idx : Rec(i).own = "C" => (Fate(i) = "C" /\ Rec(i).gchk # CkFail)
(* the abort event reaches exactly the records of transactions the transaction machine aborted *)
AbortEv == \A i \in Idx : (Rec(i).own = "X") = (Fate(i) = "X")
(* HELD -> DISCARDED only on abort of an enclosing transaction: committed output is not dropped *)
NoCommittedDiscard == \A i \in Idx : Rec(i).st = "DISCARDED" => Fate(i) = "X"
T8 == /\ x.mode \in {"PREPI", "PREPF"} => x.depth = 1          \* no seal with a child open
      /\ \A i \in Idx : Rec(i).st \in {"FINAL", "CONFIRMING", "CONFIRMED", "UNDELIVERED"} => Fate(i) = "C"
E1 == \A i \in Idx : Visible(Rec(i)) => CaseA(i) \/ CaseB(Rec(i))
(* E-2: an unknown class is handled HELD at the highest assurance, ONCE, released by a forced commit *)
E2 == \A i \in Idx : Prog[Rec(i).t].c = "UNK" =>
        /\ EC(Rec(i)) = [c |-> "HLD", a |-> TopA, mh |-> "S", r |-> "ONCE"]
        /\ (Rec(i).st \in PendingHeld => x.mode \in {"PREPF", "FC"})
        /\ (Visible(Rec(i)) => CaseA(i))
E4 == \A i \in Idx : (Rec(i).st \in EarlyRep \cup EarlyCom \cup Tent /\ EC(Rec(i)).c # "INT") => Rec(i).obl
SameCh(i, j) == Prog[Rec(i).t].ch = Prog[Rec(j).t].ch
E7 == \A i, j \in Idx :
        ~(i < j /\ SameCh(i, j) /\ EC(Rec(i)).c = "HLD" /\ EC(Rec(j)).c = "HLD"
          /\ Rec(i).st \in PendingHeld /\ Rec(j).st \in HeldVis)
IN1a == MaxUns > 0 => /\ x.uns >= 1 => 0 \in x.got
                      /\ \A i \in Idx : (Rec(i).resp /\ Fate(i) # "X") => i \in x.got
IN1b == MaxUns > 0 => \A i \in Idx : Fate(i) = "X" => i \notin x.got
IN2 == "IN2" \notin x.gh
IN3 == "IN3" \notin x.gh
RecBound == Len(x.effs) <= MaxRecs

(* situations "X never happens"; a violation is a trace that reaches X *)
E7Literal == \A i, j \in Idx : ~(i < j /\ SameCh(i, j) /\ Rec(i).st \in PendingHeld /\ Visible(Rec(j)))
NoWrongRelease == \A i \in Idx : ~(Rec(i).bad /\ EC(Rec(i)).c = "HLD" /\ Rec(i).st \in HeldVis)
NoWrongReleaseA1 == \A i \in Idx : ~(Rec(i).bad /\ EC(Rec(i)).c = "HLD" /\ Rec(i).st \in HeldVis
                                     /\ ReqA(Prog[Rec(i).t]) >= 1)
NoWrongReleaseA2 == \A i \in Idx : ~(Rec(i).bad /\ EC(Rec(i)).c = "HLD" /\ Rec(i).st \in HeldVis
                                     /\ ReqA(Prog[Rec(i).t]) = 2)
NoStalledHold == \A i \in Idx : ~(x.mode = "T2" /\ Rec(i).st = "HELD" /\ Rec(i).own \in {"L1", "L2"})
NoUrgentBlocked == ~(x.mode = "FC" /\ Eligible(Rec(Len(x.effs))) /\ ~OrderOK(x, Len(x.effs)))
NoForcedMerge == "FM" \notin x.gh
AbortTransparent == \A i \in Idx : Rec(i).st \notin AbortSeen
NoE1Breach == \A i \in Idx : Rec(i).st # "COMPENSATION_FAILED"
NoInDoubt == \A i \in Idx : Rec(i).st # "IN_DOUBT"

(* ---------------------------------------------------------------- action properties *)
(* T-4: while the reserve is exhausted, a step that is not a guest fault or a deadline expiry neither
   issues nor refuses, aborts, restores, nor changes a record of an open transaction: the way on is an
   early commit. Under the amended T-4 (D6) a child may abort *)
T4Act == [][ (Exhausted(x) /\ ~(EarlyPolicy = "amended" /\ x.depth = 2) /\ ~(Fault \/ LatentFault \/ ChildDeadline))
             => /\ Len(x'.effs) = Len(x.effs)
                /\ x'.ab = x.ab
                /\ x'.mem = x.mem
                /\ \A i \in Idx : FateOf(x, i) \in {"L1", "L2"} => x'.effs[i].st = x.effs[i].st ]_x
(* T-7: a failed check seals nothing *)
T7Seal == [][Commit => x.chk # CkFail]_x
(* every record moves only along an edge of EC 3.4 (with the D1 fix, one more), under its condition *)
EdgeCond(i, a, b) ==
  LET r == x.effs[i]
      o == Prog[r.t]
      f == FateOf(x', i)
  IN CASE <<a, b>> \in {<<"HELD", "DISCARDED">>, <<"CLASSIFIED", "DISCARDED">>, <<"RELEASED_TENTATIVE", "REVOKING">>}
            -> f = "X"
       [] <<a, b>> = <<"HELD", "RELEASING">> -> f = "C" /\ Assured(r)
       [] <<a, b>> = <<"HELD", "REFUSED">> -> f = "C" /\ ~Assured(r)
       [] <<a, b>> \in {<<"RELEASED_EARLY", "FINAL">>, <<"RELEASED_TENTATIVE", "CONFIRMING">>, <<"CLASSIFIED", "FINAL">>}
            -> f = "C"
       [] <<a, b>> = <<"RELEASED_EARLY", "ORPHANED">> -> f = "X" /\ o.c = "REP"
       [] <<a, b>> = <<"RELEASED_EARLY", "COMPENSATING">> -> f = "X" /\ o.c = "COM"
       [] <<a, b>> = <<"RELEASING", "IN_DOUBT">> -> EC(r).r = "ONCE"
       [] OTHER -> TRUE
EdgesOK == [][ /\ Len(x'.effs) >= Len(x.effs)
               /\ \A i \in 1..Len(x'.effs) :
                    IF i <= Len(x.effs)
                      THEN x.effs[i].st = x'.effs[i].st
                           \/ (<<x.effs[i].st, x'.effs[i].st>> \in Edges /\ EdgeCond(i, x.effs[i].st, x'.effs[i].st))
                      ELSE /\ x'.effs[i].st \in IssueStates
                           /\ (x'.effs[i].st = "REFUSED" => (x.depth = 2 \/ Exhausted(x))) ]_x

(* ---------------------------------------------------------------- liveness *)
(* every run ends with the guest done or halted and every record terminal *)
Termination == <>Terminated
(* the task's statement for held effects; records are never removed, so 1..MaxRecs is a bound (RecBound) *)
HeldResolved == \A i \in 1..MaxRecs :
  (i <= Len(x.effs) /\ x.effs[i].st = "HELD") ~> (i <= Len(x.effs) /\ x.effs[i].st \in {"RELEASED", "DISCARDED", "REFUSED"})
(* committed output whose assurance is reached is released, not discarded or refused *)
CommittedReleased == \A i \in 1..MaxRecs :
  (i <= Len(x.effs) /\ x.effs[i].st = "HELD" /\ FateOf(x, i) = "C" /\ Assured(x.effs[i]))
    ~> (i <= Len(x.effs) /\ x.effs[i].st \in HeldVis)
=============================================================================
