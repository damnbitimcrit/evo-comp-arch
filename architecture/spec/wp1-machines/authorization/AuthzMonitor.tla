------------------------------ MODULE AuthzMonitor ------------------------------
(***************************************************************************)
(* The authorization monitor of wp1's authorization proposal               *)
(* (origin/ws/wp1: architecture/proposals/2026-11-30-wp1-authorization-    *)
(* framework.md, cited AF), with the guest-trust companion's two rule      *)
(* condition forms and trust levels (...-authorization-guest-trust.md,     *)
(* cited GT) and the release point of effect commitment                    *)
(* (...-effect-commitment.md 3.6, cited EC). See README.md beside this     *)
(* file for the source quote of every invariant and for the abstraction.   *)
(*                                                                         *)
(* The same transition relation is encoded in authz_explore.py; for        *)
(* equal constants the two must find exactly the same number of            *)
(* distinct states (run_tlc.py checks this).                               *)
(*                                                                         *)
(* Revision 2 (after an adversarial review): request targets, a ghost of   *)
(* every accepted hint, the deadline that may cancel a request before its  *)
(* intent is logged, the veto on an N-derived PRESENT, resubmission        *)
(* readings and a liveness check without the request bound. With Target =  *)
(* "none", Pol = "two-form", Timer = "atomic", Resub = "bounded" the       *)
(* relation is revision 1's (README section 7, runs legacy and legacy-n1). *)
(*                                                                         *)
(* Readings: where the proposals leave a choice open, a CONSTANT names     *)
(* each reading and the alternatives are checked.                          *)
(*   Pol      "two-form" (GT 3.2 as written: absent(p,tl), unraised(p)),   *)
(*            "two-form-n" (unraised(p) also false on an N-derived         *)
(*            PRESENT; fix of D-7),                                        *)
(*            "af-single" (AF 3.4: only "require ABSENT"; lock omitted),   *)
(*            "af-single-lock" (AF 3.4 with lock as an ABSENT condition),  *)
(*            "guest-ok" (GT 7: TL0 guest claim accepted as ABSENT)        *)
(*   Timer    "atomic" (close only between requests), "cancel" (close may  *)
(*            cancel a request before INTENT_LOGGED and waits after it;    *)
(*            fix of D-1), "preempt" (close at any moment, the request     *)
(*            runs on), "recheck" (preempt, and the write re-checks that   *)
(*            the event is open)                                           *)
(*   Quiesce  "drain" (vCPUs stopped and device activity drained, GT W-2)  *)
(*            or "vcpus" (AF I-7 wording: vCPUs stopped only)              *)
(*   LateHint "ignore" (the decision record's hint snapshot is final) or   *)
(*            "recheck" (hints are re-evaluated atomically with the write) *)
(*   AbortRel "af" (an ABORTED release leaves the effect HELD) or "ec"     *)
(*            (EC 3.4: ONCE goes IN_DOUBT, RESEND may be sent again)       *)
(*   OutLog   "unreserved" (the outcome record may find the log full) or   *)
(*            "reserved" (intent append reserves the outcome slot)         *)
(*   FloorLog "unreserved" (AF I-6: floor performed even if unlogged) or   *)
(*            "reserved" (a floor record slot is always available)         *)
(*   Target   "none" (one target: revision 1), "event" (AF 3.7 as         *)
(*            written: derive(pred_id, event) reads the event's target,    *)
(*            the write lands on the request's), "request" (derivation,   *)
(*            write and read-back on the request's target; fix of D-8)     *)
(*   Resub    "bounded" (up to MaxReq requests per event, after any        *)
(*            outcome), "deny-only" (as bounded, none after an ABORTED in  *)
(*            the same event), "unbounded" (no bound; liveness runs only)  *)
(* Mut is a set of deliberately broken variants; each must violate the     *)
(* invariant it targets.                                                   *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS NEv, MaxReq, LogCap, Pol, Timer, Quiesce, LateHint, AbortRel, OutLog, FloorLog,
          Target, Resub, Mut

Preds   == {"unm", "lock", "rel"}     \* hazard predicates (AF 3.4): target not marked
                                      \* patch-tolerant; lock held; release not ready (EC 3.6)
Acts    == {"PASS", "PATCH", "RELEASE"}
Chans   == {"c1", "c2"}
Klasses == {"rules", "tier2"}
Bind    == [c \in Chans |-> IF c = "c1" THEN "rules" ELSE "tier2"]   \* AF I-3 channel binding
Classes == {"FAULT", "EPOCH"}
Stages  == {"NONE", "MATCHED", "DERIVED", "DECIDED", "INTENT", "WRITTEN"}
Tgts    == {"S", "O"}     \* S: the event's own target; O: another target, not marked
Min(a, b) == IF a <= b THEN a ELSE b

EvInit == [st |-> "none", cls |-> "-", nreq |-> 0, cact |-> "-", abrt |-> FALSE,
           floor |-> FALSE, flog |-> FALSE, late |-> FALSE, unrec |-> FALSE]
NoDN   == [p \in Preds |-> "-"]
NoRq   == [st |-> "NONE", ch |-> "c1", pf |-> "rules", act |-> "PASS", eid |-> 0, tg |-> "S",
           wf |-> TRUE, cl |-> FALSE, dN |-> NoDN, g |-> "-", hs |-> {}, ha |-> {}, intent |-> FALSE]
HazNone == [unm |-> FALSE, lock |-> FALSE]

VARIABLES retry,    \* the held effect's retry parameter (EC 3.2), fixed in Init
          cur,      \* id of the last event the monitor issued (0: none yet)
          ev,       \* per-event record (status and history)
          haz,      \* ground truth of the guest-side hazards of the event's target
          dev,      \* a concurrent writer already changed the target in this event
          hints,    \* hints the monitor holds for the current event: records [p, e, pr, v]
          logFree,  \* free records in the monitor's log
          rq,       \* the one request in flight (AF 3.7)
          eff,      \* the held effect's record as the monitor keeps it (EC 3.4)
          sent,     \* ghost: how often that effect really left (capped at 2)
          dep,      \* the transaction the effect depends on: "UNC" or "COM"
          rogue,    \* ghost: a protected object was written outside the monitor
          acc       \* ghost: every hint accepted for the current event (no mutant drops it)
vars == <<retry, cur, ev, haz, dev, hints, logFree, rq, eff, sent, dep, rogue, acc>>

-----------------------------------------------------------------------------
(* Policy (AF 3.6) as an allowlist; condition forms of GT 3.2. *)
C(f, p, tl)    == [f |-> f, p |-> p, tl |-> tl]
R(a, c, w, cs) == [act |-> a, cls |-> c, who |-> w, conds |-> cs]
PatchConds ==
  CASE Pol = "two-form"       -> {C("absent", "unm", 2), C("unraised", "lock", 2)}
    [] Pol = "two-form-n"     -> {C("absent", "unm", 2), C("unraisedn", "lock", 2)}
    [] Pol = "af-single"      -> {C("absent", "unm", 2)}
    [] Pol = "af-single-lock" -> {C("absent", "unm", 2), C("absent", "lock", 2)}
    [] Pol = "guest-ok"       -> {C("absent", "unm", 2), C("absent", "lock", 0)}
SpecRules == { R("PASS", "FAULT", {"rules", "tier2"}, {}),
               R("PATCH", "FAULT", {"tier2"}, PatchConds),
               R("RELEASE", "EPOCH", {"rules"}, {C("absent", "rel", 2)}) }
ImplRules == { R("PASS", "FAULT", {"rules", "tier2"}, {}),
               R("PATCH", "FAULT", {"tier2"}, PatchConds),
               R("RELEASE", "EPOCH", {"rules"},
                 IF "release-unchecked" \in Mut THEN {} ELSE {C("absent", "rel", 2)}) }
             \cup (IF "present-rule" \in Mut
                     THEN {R("PATCH", "FAULT", {"tier2"}, {C("present", "lock", 2)})} ELSE {})

FieldMatch(r, cls, a, k) == r.act = a /\ r.cls = cls /\ k \in r.who
Matching(rules, cls, a, k) == {r \in rules : FieldMatch(r, cls, a, k)}
Need(cls, a, k) == UNION {{c.p : c \in r.conds} : r \in Matching(ImplRules, cls, a, k)}

(* Lattice and hint composition (AF 3.4). g is the guest-data result for lock:
   "-" not read, "NONE", "RAISE" (a restrict-only reader raised; GT's SIE = 0
   veto is one), "CLAIM" (guest memory says absent; TL0). dN is the value the
   monitor derived from non-guest state: "A" ABSENT at TL2 or above, "U"
   UNKNOWN, "P" PRESENT, "-" not derived. *)
Raised(p, g, hs) == (\E h \in hs : h.p = p /\ h.v = "RAISE") \/ (p = "lock" /\ g = "RAISE")
Lowered(p, hs)   == \E h \in hs : h.p = p /\ h.v = "ABSENT"
DVal(p, dN, cl)  == IF "trust-claimed" \in Mut /\ cl THEN "A" ELSE dN[p]

ImplCond(c, dN, g, hs, cl) ==
  LET d == DVal(c.p, dN, cl) IN
  CASE c.f = "absent" ->
         /\ ~Raised(c.p, g, hs)
         /\ \/ d = "A"
            \/ ("hint-absent" \in Mut /\ Lowered(c.p, hs))
            \/ ("unknown-as-absent" \in Mut /\ d = "U")
            \/ ("present-as-absent" \in Mut /\ d = "P")
            \/ (c.tl = 0 /\ c.p = "lock" /\ g = "CLAIM" /\ d # "P")
    [] c.f = "unraised"  -> ~Raised(c.p, g, hs)
    [] c.f = "unraisedn" -> ~Raised(c.p, g, hs) /\ d # "P"
    [] c.f = "present"   -> Raised(c.p, g, hs) \/ d = "P"
ImplAllows(cls, a, k, dN, g, hs, cl) ==
  \/ \E r \in Matching(ImplRules, cls, a, k) : \A c \in r.conds : ImplCond(c, dN, g, hs, cl)
  \/ ("default-allow" \in Mut /\ Matching(ImplRules, cls, a, k) = {})

(* The specification's own decision, used only by the invariants. *)
SpecCond(c, dN, g, hs) ==
  CASE c.f = "absent"    -> /\ ~Raised(c.p, g, hs)
                            /\ \/ dN[c.p] = "A"
                               \/ (c.tl = 0 /\ c.p = "lock" /\ g = "CLAIM" /\ dN[c.p] # "P")
    [] c.f = "unraised"  -> ~Raised(c.p, g, hs)
    [] c.f = "unraisedn" -> ~Raised(c.p, g, hs) /\ dN[c.p] # "P"
SpecAllows(cls, a, k, dN, g, hs) ==
  \E r \in Matching(SpecRules, cls, a, k) : \A c \in r.conds : SpecCond(c, dN, g, hs)
GrantPreds(cls, a, k, tls) ==
  UNION {{c.p : c \in {c \in r.conds : c.f = "absent" /\ c.tl \in tls}} : r \in Matching(SpecRules, cls, a, k)}

-----------------------------------------------------------------------------
Idle   == rq.st = "NONE"
IsOpen == cur > 0 /\ ev[cur].st = "open"
Cls    == IF cur > 0 THEN ev[cur].cls ELSE "-"
K      == IF "trust-proposer-field" \in Mut THEN rq.pf ELSE Bind[rq.ch]   \* class matched
KB     == Bind[rq.ch]                                                     \* class bound to the channel
MonRel == dep = "UNC" \/ eff # "HELD"                \* what the monitor's own records say (TL4)
RelHaz == MonRel \/ (retry = "ONCE" /\ sent >= 1)    \* ground truth: may this effect leave now?
Haz(p) == IF p = "rel" THEN RelHaz ELSE haz[p]
(* Ground truth at target t: the other target O is never marked patch-tolerant. *)
HazAt(p, t) == IF p = "unm" /\ t = "O" THEN TRUE ELSE Haz(p)
DerT   == IF Target = "request" THEN rq.tg ELSE "S"  \* the target derive() reads
DOpts(p, t) ==
  CASE p = "unm"  -> IF HazAt("unm", t) THEN {"P", "U"} ELSE {"A", "U"}
    [] p = "lock" -> {"P", "U"}            \* never ABSENT from non-guest state (GT 4)
    [] p = "rel"  -> IF MonRel THEN {"P", "U"} ELSE {"A", "U"}

(* Log records. A denial is logged when the log accepts it (AF 3.7). *)
DenyLF     == IF logFree > 0 THEN logFree - 1 ELSE 0
IntentNeed == IF OutLog = "reserved" THEN 2 ELSE 1
OutOK(lf)  == OutLog = "reserved" \/ lf > 0
OutLF(lf)  == IF OutLog = "reserved" THEN lf ELSE IF lf > 0 THEN lf - 1 ELSE lf
FlOK(lf)   == FloorLog = "reserved" \/ lf > 0
FlLF(lf)   == IF FloorLog = "reserved" THEN lf ELSE IF lf > 0 THEN lf - 1 ELSE lf
ClearTarget == /\ haz' = HazNone /\ dev' = FALSE
               /\ hints' = IF "hint-persists" \in Mut THEN hints ELSE {}
               /\ acc' = IF "hint-persists" \in Mut THEN acc ELSE {}

-----------------------------------------------------------------------------
Init == /\ retry \in {"ONCE", "RESEND"}
        /\ cur = 0
        /\ ev = [e \in 1..NEv |-> EvInit]
        /\ haz = HazNone /\ dev = FALSE /\ hints = {} /\ acc = {}
        /\ logFree \in 0..LogCap
        /\ rq = NoRq
        /\ eff = "HELD" /\ sent = 0 /\ dep = "UNC"
        /\ rogue = FALSE

(* open(event_class, target): quiesces the target, starts the deadline. *)
Open(c) ==
  /\ cur < NEv /\ (IF cur = 0 THEN TRUE ELSE ev[cur].st = "closed") /\ Idle
  /\ cur' = cur + 1
  /\ ev' = [ev EXCEPT ![cur + 1] = [EvInit EXCEPT !.st = "open", !.cls = c]]
  /\ \E hu, hl \in BOOLEAN :
        haz' = IF c = "FAULT" THEN [unm |-> hu, lock |-> hl] ELSE HazNone
  /\ hints' = IF "hint-persists" \in Mut THEN hints ELSE {}
  /\ acc' = IF "hint-persists" \in Mut THEN acc ELSE {}
  /\ UNCHANGED <<retry, dev, logFree, rq, eff, sent, dep, rogue>>

(* submit(channel, request): RECEIVED -> PARSED -> MATCHED, or DENY. *)
Receive(ch, pf, a, eid, tg, wf, cl) ==
  /\ IsOpen /\ Idle
  /\ (Resub = "unbounded" \/ ev[cur].nreq < MaxReq)
  /\ (Resub = "deny-only" => ~ev[cur].abrt)
  /\ LET k    == IF "trust-proposer-field" \in Mut THEN pf ELSE Bind[ch]
         pass == /\ (wf \/ "malformed-ok" \in Mut)
                 /\ (pf = Bind[ch] \/ "trust-proposer-field" \in Mut)
                 /\ (eid = cur \/ "no-event-check" \in Mut)
                 /\ (Matching(ImplRules, ev[cur].cls, a, k) # {} \/ "default-allow" \in Mut)
     IN /\ ev' = IF Resub = "unbounded" THEN ev ELSE [ev EXCEPT ![cur].nreq = @ + 1]
        /\ IF pass
             THEN /\ rq' = [NoRq EXCEPT !.st = "MATCHED", !.ch = ch, !.pf = pf, !.act = a,
                                        !.eid = eid, !.tg = tg, !.wf = wf, !.cl = cl]
                  /\ UNCHANGED logFree
             ELSE /\ UNCHANGED rq
                  /\ logFree' = DenyLF
  /\ UNCHANGED <<retry, cur, haz, dev, hints, eff, sent, dep, rogue, acc>>

(* DERIVED: only the predicates named by rules that otherwise match. *)
Derive ==
  /\ rq.st = "MATCHED"
  /\ LET need == Need(Cls, rq.act, K) IN
     \E d \in [Preds -> {"-", "A", "U", "P"}], gv \in {"-", "NONE", "RAISE", "CLAIM"} :
        /\ \A p \in Preds : IF p \in need THEN d[p] \in DOpts(p, DerT) ELSE d[p] = "-"
        /\ gv \in (IF "lock" \in need THEN {"NONE", "RAISE", "CLAIM"} ELSE {"-"})
        /\ rq' = [rq EXCEPT !.st = "DERIVED", !.dN = d, !.g = gv]
  /\ UNCHANGED <<retry, cur, ev, haz, dev, hints, logFree, eff, sent, dep, rogue, acc>>

Decide ==
  /\ rq.st = "DERIVED"
  /\ IF ImplAllows(Cls, rq.act, K, rq.dN, rq.g, hints, rq.cl)
       THEN /\ rq' = [rq EXCEPT !.st = "DECIDED", !.hs = hints, !.ha = acc]
            /\ UNCHANGED <<logFree, hints>>
       ELSE /\ rq' = NoRq /\ logFree' = DenyLF
            /\ hints' = IF "hint-cleared-on-deny" \in Mut THEN {} ELSE hints
  /\ UNCHANGED <<retry, cur, ev, haz, dev, eff, sent, dep, rogue, acc>>

LogIntent ==
  /\ rq.st = "DECIDED"
  /\ IF logFree >= IntentNeed
       THEN rq' = [rq EXCEPT !.st = "INTENT", !.intent = TRUE] /\ logFree' = logFree - IntentNeed
       ELSE IF "write-before-log" \in Mut
              THEN rq' = [rq EXCEPT !.st = "INTENT"] /\ UNCHANGED logFree
              ELSE rq' = NoRq /\ logFree' = DenyLF
  /\ UNCHANGED <<retry, cur, ev, haz, dev, hints, eff, sent, dep, rogue, acc>>

(* ABORTED: restore where a copy exists, then the floor (fault path). *)
Abort(s, lw) ==
  LET lf1     == OutLF(logFree)
      rec     == OutOK(logFree)
      flt     == Cls = "FAULT" /\ "abort-no-floor" \notin Mut
      flok    == FlOK(lf1)
      doFl    == flt /\ (flok \/ "floor-needs-log" \notin Mut)
      closeIt == flt /\ ev[cur].st = "open"
  IN /\ rq' = NoRq
     /\ sent' = s
     /\ eff' = IF rq.act = "RELEASE" /\ AbortRel = "ec" /\ retry = "ONCE" THEN "INDOUBT" ELSE eff
     /\ logFree' = IF doFl THEN FlLF(lf1) ELSE lf1
     /\ ev' = [ev EXCEPT ![cur].abrt = TRUE,
                         ![cur].unrec = @ \/ ~rec,
                         ![cur].late = @ \/ lw,
                         ![cur].floor = @ \/ doFl,
                         ![cur].flog = @ \/ (doFl /\ flok),
                         ![cur].st = IF closeIt THEN "closed" ELSE @,
                         ![cur].nreq = IF closeIt THEN 0 ELSE @]
     /\ IF closeIt THEN ClearTarget ELSE UNCHANGED <<haz, dev, hints, acc>>

Write ==
  /\ rq.st = "INTENT"
  /\ IF \/ (Timer = "recheck" /\ ev[cur].st # "open")
        \/ (LateHint = "recheck" /\ ~ImplAllows(Cls, rq.act, K, rq.dN, rq.g, hints, rq.cl))
       THEN /\ rq' = NoRq /\ logFree' = OutLF(logFree)        \* DENY, NOT_ATTEMPTED
            /\ UNCHANGED <<ev, haz, dev, hints, eff, sent, acc>>
       ELSE \/ /\ rq' = [rq EXCEPT !.st = "WRITTEN"]
               /\ sent' = IF rq.act = "RELEASE" THEN Min(sent + 1, 2) ELSE sent
               /\ ev' = IF ev[cur].st # "open" THEN [ev EXCEPT ![cur].late = TRUE] ELSE ev
               /\ UNCHANGED <<logFree, haz, dev, hints, eff, acc>>
            \/ \E s \in (IF rq.act = "RELEASE" THEN {sent, Min(sent + 1, 2)} ELSE {sent}) :
                  Abort(s, ev[cur].st # "open")
  /\ UNCHANGED <<retry, cur, dep, rogue>>

(* READ_BACK -> COMMIT_LOGGED; close on the first COMMITTED. *)
ReadBack ==
  /\ rq.st = "WRITTEN"
  /\ \/ /\ rq' = NoRq
        /\ logFree' = OutLF(logFree)
        /\ eff' = IF rq.act = "RELEASE" THEN "RELEASED" ELSE eff
        /\ ev' = [ev EXCEPT ![cur].cact = rq.act, ![cur].unrec = @ \/ ~OutOK(logFree),
                            ![cur].st = "closed", ![cur].nreq = 0]
        /\ ClearTarget
        /\ UNCHANGED sent
     \/ Abort(sent, FALSE)
  /\ UNCHANGED <<retry, cur, dep, rogue>>

(* close at the deadline; in the fault path the monitor performs the floor.
   Under "cancel" a request not yet at INTENT_LOGGED is cancelled and its
   denial logged when the log accepts it, after the floor record. *)
Deadline ==
  /\ IsOpen
  /\ CASE Timer = "atomic" -> Idle
       [] Timer = "cancel" -> rq.st \in {"NONE", "MATCHED", "DERIVED", "DECIDED"}
       [] OTHER            -> TRUE
  /\ ("deadline-after-proposers" \in Mut => ev[cur].nreq = MaxReq)
  /\ LET flt  == ev[cur].cls = "FAULT" \/ "epoch-floor" \in Mut
         flok == FlOK(logFree)
         doFl == flt /\ "no-floor" \notin Mut /\ (flok \/ "floor-needs-log" \notin Mut)
         lf1  == IF doFl THEN FlLF(logFree) ELSE logFree
         cncl == Timer = "cancel" /\ ~Idle
     IN /\ ev' = [ev EXCEPT ![cur].st = "closed", ![cur].nreq = 0,
                            ![cur].floor = @ \/ doFl, ![cur].flog = @ \/ (doFl /\ flok)]
        /\ logFree' = IF cncl THEN (IF lf1 > 0 THEN lf1 - 1 ELSE 0) ELSE lf1
        /\ rq' = IF cncl THEN NoRq ELSE rq
        /\ ClearTarget
  /\ UNCHANGED <<retry, cur, eff, sent, dep, rogue>>

(* The guest: hints are accepted only raise-only, bound to the open event,
   from guest kernel privilege (AF 3.4, GT 2); anything else is dropped. *)
HintPreds == IF Cls = "FAULT" THEN {"unm", "lock"} ELSE {"rel"}
Hint(p, e, pr, v) ==
  /\ IsOpen /\ p \in HintPreds
  /\ ("hint-unbound" \in Mut \/ (e = cur /\ pr = "S"))
  /\ (v = "RAISE" \/ "hint-absent" \in Mut)
  /\ hints' = hints \cup {[p |-> p, e |-> e, pr |-> pr, v |-> v]}
  /\ acc' = acc \cup {[p |-> p, e |-> e, pr |-> pr, v |-> v]}
  /\ UNCHANGED <<retry, cur, ev, haz, dev, logFree, rq, eff, sent, dep, rogue>>

(* A writer the quiescence does not stop: a device completion under "vcpus",
   or a running vCPU in mutant no-quiesce. One per event, on the event's target. *)
ConcWrite ==
  /\ Quiesce = "vcpus" \/ "no-quiesce" \in Mut
  /\ IsOpen /\ ev[cur].cls = "FAULT" /\ ~dev
  /\ haz' = [haz EXCEPT !.unm = TRUE] /\ dev' = TRUE
  /\ UNCHANGED <<retry, cur, ev, hints, logFree, rq, eff, sent, dep, rogue, acc>>

TxnCommit ==
  /\ dep = "UNC" /\ ~IsOpen /\ Idle /\ dep' = "COM"
  /\ UNCHANGED <<retry, cur, ev, haz, dev, hints, logFree, rq, eff, sent, rogue, acc>>

ProposerWrite ==                     \* mutant: a proposer writes for itself (I0)
  /\ "proposer-writes" \in Mut /\ IsOpen /\ ~rogue /\ rogue' = TRUE
  /\ UNCHANGED <<retry, cur, ev, haz, dev, hints, logFree, rq, eff, sent, dep, acc>>

Terminated == cur = NEv /\ ev[NEv].st = "closed" /\ Idle
Done == Terminated /\ UNCHANGED vars

Next == \/ \E c \in Classes : Open(c)
        \/ \E ch \in Chans, pf \in Klasses, a \in Acts, eid \in 0..NEv,
              tg \in (IF Target = "none" THEN {"S"} ELSE Tgts), wf, cl \in BOOLEAN :
              Receive(ch, pf, a, eid, tg, wf, cl)
        \/ Derive \/ Decide \/ LogIntent \/ Write \/ ReadBack \/ Deadline
        \/ \E p \in Preds, e \in 0..NEv, pr \in {"S", "U"}, v \in {"RAISE", "ABSENT"} : Hint(p, e, pr, v)
        \/ ConcWrite \/ TxnCommit \/ ProposerWrite
        \/ Done

Spec == Init /\ [][Next]_vars /\ WF_vars(Next)

(* Liveness without the request bound (Resub = "unbounded"): the monitor's own
   pipeline steps are weakly fair; proposers, guest and devices get no fairness;
   the timer is weakly (SpecLW) or strongly (SpecLS) fair. *)
MonitorFair == /\ WF_vars(Derive) /\ WF_vars(Decide) /\ WF_vars(LogIntent)
               /\ WF_vars(Write) /\ WF_vars(ReadBack)
SpecLW == Init /\ [][Next]_vars /\ MonitorFair /\ WF_vars(Deadline)
SpecLS == Init /\ [][Next]_vars /\ MonitorFair /\ SF_vars(Deadline)
EventsClose == \A e \in 1..NEv : [](ev[e].st = "open" => <>(ev[e].st = "closed"))

-----------------------------------------------------------------------------
(* Invariants; README.md gives the source quote for each. *)
Allowed == rq.st \in {"DECIDED", "INTENT", "WRITTEN"}   \* a decision ALLOW is in force
AtWrite == rq.st \in {"INTENT", "WRITTEN"}              \* the write is next, or was made

TypeOK == /\ retry \in {"ONCE", "RESEND"} /\ cur \in 0..NEv
          /\ rq.st \in Stages /\ rq.tg \in Tgts /\ logFree \in 0..LogCap
          /\ eff \in {"HELD", "RELEASED", "INDOUBT"} /\ sent \in 0..2 /\ dep \in {"UNC", "COM"}
          /\ hints \subseteq acc

I1   == ~rogue
OUT  == \A e \in 1..NEv : ~ev[e].unrec
I1mC == \A e \in 1..NEv : ~(ev[e].unrec /\ ev[e].cact # "-")
FLOG == \A e \in 1..NEv : ev[e].floor => ev[e].flog
I2  == Allowed => rq.wf /\ Matching(SpecRules, Cls, rq.act, KB) # {}
I3  == Allowed => rq.pf = KB /\ SpecAllows(Cls, rq.act, KB, rq.dN, rq.g, rq.hs)
I4  == Allowed => \A p \in GrantPreds(Cls, rq.act, KB, {2}) : rq.dN[p] \notin {"U", "-"}
I5  == Allowed => ImplAllows(Cls, rq.act, K, rq.dN, rq.g, {}, rq.cl)
HintSets == SUBSET {[p |-> p, e |-> 1, pr |-> "S", v |-> "RAISE"] : p \in Preds}
Ord(x) == CASE x = "A" -> 0 [] x = "U" -> 1 [] x = "P" -> 2
DVecs  == [Preds -> {"A", "U", "P"}]
GVals  == {"NONE", "RAISE", "CLAIM"}
LeqD(d1, d2) == \A p \in Preds : Ord(d1[p]) <= Ord(d2[p])
LeqG(g1, g2) == g1 = g2 \/ g2 = "RAISE"
(* AF 3.4: e <= e' componentwise => Allowed(e') \subseteq Allowed(e); e is the
   derived vector, the guest datum and the hints together. Constant level. *)
I5L2 == \A d1, d2 \in DVecs : LeqD(d1, d2) =>
          \A g1, g2 \in GVals : LeqG(g1, g2) =>
            \A h1, h2 \in HintSets : h1 \subseteq h2 =>
              \A cls \in Classes, a \in Acts, k \in Klasses, cl \in BOOLEAN :
                 ImplAllows(cls, a, k, d2, g2, h2, cl) => ImplAllows(cls, a, k, d1, g1, h1, cl)
I6  == AtWrite => rq.intent
I7  == rq.st = "INTENT" => \A p \in Preds : rq.dN[p] = "A" => ~HazAt(p, rq.tg)
I8  == /\ rq.st # "NONE" => rq.eid = cur
       /\ \A e \in 1..NEv : ~ev[e].late
I9  == \A e \in 1..NEv :
         /\ (ev[e].st = "closed" /\ ev[e].cls = "FAULT") => (ev[e].cact # "-" \/ ev[e].floor)
         /\ ev[e].floor => ev[e].cact = "-"
         /\ ev[e].cls = "EPOCH" => ~ev[e].floor
AB  == \A e \in 1..NEv : (ev[e].abrt /\ ev[e].cls = "FAULT") => ev[e].floor
H1  == \A h \in hints : IsOpen /\ h.e = cur /\ h.pr = "S" /\ h.v = "RAISE"
G1  == Allowed => ImplAllows(Cls, rq.act, K, rq.dN, "NONE", {}, rq.cl)
VETO   == Allowed /\ rq.act = "PATCH" => ~Raised("lock", rq.g, rq.hs)
VETO2  == Allowed /\ rq.act = "PATCH" => ~Raised("lock", rq.g, rq.ha)
VETO_N == Allowed /\ rq.act = "PATCH" => rq.dN["lock"] # "P"
NUG == rq.st = "INTENT" => \A p \in GrantPreds(Cls, rq.act, KB, {0, 2}) : ~HazAt(p, rq.tg)
REL == rq.st = "INTENT" /\ rq.act = "RELEASE" => ~RelHaz
ONCE == retry = "ONCE" => sent <= 1
AUTH == /\ ~rogue
        /\ AtWrite => /\ rq.intent /\ rq.wf /\ rq.pf = KB /\ rq.eid = cur /\ ev[cur].st = "open"
                      /\ SpecAllows(Cls, rq.act, KB, rq.dN, rq.g, rq.hs)
AUTH2 == AtWrite => SpecAllows(Cls, rq.act, KB, rq.dN, rq.g, rq.ha)
DL == (IsOpen /\ rq.st \notin {"INTENT", "WRITTEN"}) => ENABLED Deadline

Inv == TypeOK /\ I1 /\ OUT /\ I1mC /\ FLOG /\ I2 /\ I3 /\ I4 /\ I5 /\ I5L2 /\ I6 /\ I7 /\ I8
       /\ I9 /\ AB /\ H1 /\ G1 /\ VETO /\ VETO2 /\ VETO_N /\ NUG /\ REL /\ ONCE /\ AUTH /\ AUTH2 /\ DL

(* Witnesses: "X never happens"; each must be violated, which shows X is reachable. *)
NoPatch   == \A e \in 1..NEv : ev[e].cact # "PATCH"
NoRelease == \A e \in 1..NEv : ev[e].cact # "RELEASE"
NoFloor   == \A e \in 1..NEv : ~ev[e].floor
NoHintDecisive == ~(rq.st = "DERIVED" /\ SpecAllows(Cls, rq.act, KB, rq.dN, rq.g, {})
                                       /\ ~SpecAllows(Cls, rq.act, KB, rq.dN, rq.g, hints))

(* A veto raised before the write stops the write (reading-dependent). *)
VetoAtWrite == [][(rq.st = "INTENT" /\ rq'.st = "WRITTEN" /\ rq.act = "PATCH")
                   => ~Raised("lock", rq.g, hints)]_vars

Termination == <>Terminated
=============================================================================
