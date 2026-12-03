------------------------------ MODULE RPLocal ------------------------------
(***************************************************************************)
(* eca.xf Profile R: local rules above the protection layer. BOUNDED CHECK.*)
(*                                                                         *)
(* The protection layer of RPSession hands the consumer: Accept, Deliver   *)
(* (authenticated, in order), Complete (after a verified END), Abort, and  *)
(* AuthFail. Unauthenticated input before Accept (PreAuth) is parsed only. *)
(* The environment is adversarial: it chooses when to truncate, abort or   *)
(* fail authentication, and a corrupt peer chooses the content (here the   *)
(* fixed sequence Content, which contains one value with an unknown        *)
(* critical element, one value invalid under Pi, one value whose lineage   *)
(* contains the refused value, and independent values).                    *)
(*                                                                         *)
(* A second session s2 runs beside it, with two records, a checkpoint at  *)
(* 1 and an END, any of which the environment may cut: completeness is    *)
(* per stream and per checkpoint position (SG-12(d)).                      *)
(*                                                                         *)
(* Checked: SG-12 (commit discipline, D-formal-28 refinement 2, D-formal-32 scope), SG-2(c) *)
(* (content valid under Pi), SG-11(b) (a relay never invents an end).     *)
(***************************************************************************)
EXTENDS Integers, FiniteSets, Sequences, TLC

CONSTANTS Mut

PiVer == "V3"
\* x1: carries an unknown critical element (refused); x2, x3: fine; y1: valid, but its
\* INPUTS name x1; w2: a record layout valid only under V2 (refused under Pi = V3);
\* p1: an unauthenticated VALUE received before Accept.
Content == <<"x1", "x2", "y1", "w2", "x3">>
UnknownCritical == {"x1"}
ValidUnder(x) == IF x = "w2" THEN {"V2"} ELSE {"V2", "V3"}
Lin(x) == IF x = "y1" THEN {"x1"} ELSE {}
DepsPlus(S) == S \cup UNION {Lin(x) : x \in S}

\* Session s2 (accepted; its records come from an honest peer): z1, z2, with a checkpoint
\* (RP_MARK) after z1 and the END after z2.
Content2 == <<"z1", "z2">>

Ops == {"op1", "op2", "op3", "op4", "op5", "op6", "op7", "op8", "op9"}
Deps(op) == CASE op = "op1" -> {"x1"} [] op = "op2" -> {"x2"} [] op = "op3" -> {"x3"}
              [] op = "op4" -> {"y1"} [] op = "op5" -> {"p1"} [] op = "op6" -> {"w2"}
              [] op = "op7" -> {"z1"} [] op = "op8" -> {"z2"} [] op = "op9" -> {"z2"}
\* Completeness requirements, declared by the operation's contract (SG-12(d)):
\* <<s, "end", 0>> needs Complete of stream s; <<s, "cp", k>> needs a Checkpoint at k or
\* later (or Complete).
Needs(op) == CASE op = "op3" -> {<<"s1", "end", 0>>}
               [] op = "op7" -> {<<"s2", "cp", 1>>}
               [] op = "op8" -> {<<"s2", "cp", 2>>}
               [] op = "op9" -> {<<"s2", "end", 0>>}
               [] OTHER      -> {}

VARIABLES st, pre, dl, refused, cmp, failed, committed, ev,
          dl2, cp2, cmp2, ab2,                  \* session s2
          up, upn, upc, dn, dnend               \* relay: upstream/downstream
vars == <<st, pre, dl, refused, cmp, failed, committed, ev, dl2, cp2, cmp2, ab2, up, upn, upc, dn, dnend>>
S2 == <<dl2, cp2, cmp2, ab2>>

Init == /\ st = "hs"  /\ pre = {} /\ dl = <<>> /\ refused = {} /\ cmp = FALSE
        /\ failed = FALSE /\ committed = {} /\ ev = <<>>
        /\ dl2 = <<>> /\ cp2 = 0 /\ cmp2 = FALSE /\ ab2 = FALSE
        /\ up = "open" /\ upn = 0 /\ upc = FALSE /\ dn = 0 /\ dnend = -1

Delivered == {dl[i] : i \in DOMAIN dl} \cup {dl2[i] : i \in DOMAIN dl2}
Evt(e) == ev' = Append(ev, e)

\* ---------------------------------------------------- the protection layer --
PreAuth == /\ st = "hs" /\ "p1" \notin pre /\ pre' = pre \cup {"p1"} /\ Evt([ty |-> "PreAuth", x |-> "p1"])
           /\ UNCHANGED <<st, dl, refused, cmp, failed, committed, up, upn, upc, dn, dnend>> /\ UNCHANGED S2
Accept  == /\ st = "hs" /\ st' = "acc" /\ Evt([ty |-> "Accept", x |-> "-"])
           /\ UNCHANGED <<pre, dl, refused, cmp, failed, committed, up, upn, upc, dn, dnend>> /\ UNCHANGED S2
\* Deliver the next record, then decode it. Refusal (D-formal-28 r2, SG-2(c), SG-8(d)) is per value.
Deliver ==
  /\ st = "acc" /\ ~cmp /\ Len(dl) < Len(Content)
  /\ (~failed \/ Mut = "M12g")              \* fail closed after an authentication failure
  /\ LET x == Content[Len(dl) + 1]
         bad == x \in UnknownCritical \/ (Mut # "M2c" /\ PiVer \notin ValidUnder(x))
     IN /\ dl' = Append(dl, x)
        /\ refused' = IF bad THEN refused \cup {x} ELSE refused
        /\ Evt([ty |-> "Deliver", x |-> x])
  /\ UNCHANGED <<st, pre, cmp, failed, committed, up, upn, upc, dn, dnend>> /\ UNCHANGED S2
Complete == /\ st = "acc" /\ ~cmp /\ ~failed /\ Len(dl) = Len(Content)
            /\ cmp' = TRUE /\ Evt([ty |-> "Complete", x |-> "-"])
            /\ UNCHANGED <<st, pre, dl, refused, failed, committed, up, upn, upc, dn, dnend>> /\ UNCHANGED S2
AuthFail == /\ st = "acc" /\ ~failed /\ ~cmp /\ failed' = TRUE /\ Evt([ty |-> "AuthFail", x |-> "-"])
            /\ UNCHANGED <<st, pre, dl, refused, cmp, committed, up, upn, upc, dn, dnend>> /\ UNCHANGED S2

\* Session s2: records, a checkpoint at 1, the END, or a cut (Abort) at any point.
Deliver2 == /\ ~ab2 /\ ~cmp2 /\ Len(dl2) < Len(Content2)
            /\ dl2' = Append(dl2, Content2[Len(dl2) + 1])
            /\ UNCHANGED <<st, pre, dl, refused, cmp, failed, committed, ev, cp2, cmp2, ab2, up, upn, upc, dn, dnend>>
Mark2     == /\ ~ab2 /\ ~cmp2 /\ Len(dl2) = 1 /\ cp2 = 0
            /\ cp2' = 1
            /\ UNCHANGED <<st, pre, dl, refused, cmp, failed, committed, ev, dl2, cmp2, ab2, up, upn, upc, dn, dnend>>
Complete2 == /\ ~ab2 /\ ~cmp2 /\ Len(dl2) = Len(Content2)
            /\ cmp2' = TRUE /\ cp2' = Len(Content2)
            /\ UNCHANGED <<st, pre, dl, refused, cmp, failed, committed, ev, dl2, ab2, up, upn, upc, dn, dnend>>
Abort2    == /\ ~ab2 /\ ~cmp2 /\ ab2' = TRUE
            /\ UNCHANGED <<st, pre, dl, refused, cmp, failed, committed, ev, dl2, cp2, cmp2, up, upn, upc, dn, dnend>>

\* What each stream's verified events establish: Complete, and the position covered.
Cov(sx)  == IF sx = "s1" THEN (IF cmp THEN Len(Content) ELSE 0) ELSE cp2
Cmp(sx)  == IF sx = "s1" THEN cmp ELSE cmp2
Met(n)   == IF n[2] = "end" THEN Cmp(n[1]) ELSE Cov(n[1]) >= n[3]

\* ----------------------------------------------------------- the consumer --
Avail(op) == IF Mut = "M12a" THEN Deps(op) \subseteq (Delivered \cup pre) ELSE Deps(op) \subseteq Delivered
Clean(op) == CASE Mut = "M12c" -> Deps(op) \cap refused = {}            \* lineage ignored
               [] Mut = "M12d" -> refused = {}                           \* over-broad refusal
               [] OTHER        -> DepsPlus(Deps(op)) \cap refused = {}
\* The gate's view of a requirement. M12e: completeness taken from any stream (one flag
\* for everything, the reference CommitGate before the review fix). M12k: a checkpoint
\* covers every position of its stream (position not compared).
GateMet(n) == CASE Mut = "M12b" -> TRUE
                [] Mut = "M12e" -> IF n[2] = "end" THEN cmp \/ cmp2 ELSE Cov("s1") >= n[3] \/ Cov("s2") >= n[3]
                [] Mut = "M12k" -> IF n[2] = "end" THEN Cmp(n[1]) ELSE Cov(n[1]) > 0
                [] OTHER        -> Met(n)
CompleteOk(op) == \A n \in Needs(op) : GateMet(n)
Commit(op) ==
  /\ op \notin committed /\ Avail(op) /\ Clean(op) /\ CompleteOk(op)
  /\ committed' = committed \cup {op}          \* the set suffices; ev keeps the layer's events
  /\ UNCHANGED <<st, pre, dl, refused, cmp, failed, ev, up, upn, upc, dn, dnend>> /\ UNCHANGED S2

\* --------------------------------------------------------- the relay hop --
\* A pass-through relay receives an upstream session (records, END or abort chosen by
\* the environment) and forwards downstream. SG-11(b): it sends END downstream only for
\* an authenticated upstream END (Complete). M11d: it sends END when upstream just stops.
UpRecv  == /\ up = "open" /\ upn < 2 /\ upn' = upn + 1
           /\ UNCHANGED <<st, pre, dl, refused, cmp, failed, committed, ev, up, upc, dn, dnend>> /\ UNCHANGED S2
UpEnd   == /\ up = "open" /\ up' = "done" /\ upc' = TRUE
           /\ UNCHANGED <<st, pre, dl, refused, cmp, failed, committed, ev, upn, dn, dnend>> /\ UNCHANGED S2
UpStop  == /\ up = "open" /\ up' = "stopped"
           /\ UNCHANGED <<st, pre, dl, refused, cmp, failed, committed, ev, upn, upc, dn, dnend>> /\ UNCHANGED S2
Fwd     == /\ dn < upn /\ dnend = -1 /\ dn' = dn + 1
           /\ UNCHANGED <<st, pre, dl, refused, cmp, failed, committed, ev, up, upn, upc, dnend>> /\ UNCHANGED S2
FwdEnd  == /\ dnend = -1 /\ dn = upn
           /\ (upc \/ (Mut = "M11d" /\ up = "stopped"))
           /\ dnend' = dn
           /\ UNCHANGED <<st, pre, dl, refused, cmp, failed, committed, ev, up, upn, upc, dn>> /\ UNCHANGED S2

Next == \/ PreAuth \/ Accept \/ Deliver \/ Complete \/ AuthFail
        \/ Deliver2 \/ Mark2 \/ Complete2 \/ Abort2
        \/ \E op \in Ops : Commit(op)
        \/ UpRecv \/ UpEnd \/ UpStop \/ Fwd \/ FwdEnd
Spec == Init /\ [][Next]_vars

\* ============================================================ properties ==
Committed(op) == op \in committed
\* SG-12(a): commits depend only on authenticated (delivered) inputs.
SG12a == \A op \in committed : Deps(op) \subseteq Delivered
\* SG-12(b): refused content never enters deps+ of a commit (D-formal-28 refinement 2).
SG12b == \A op \in committed : DepsPlus(Deps(op)) \cap refused = {}
\* SG-12(d): a completeness-dependent commit needs Complete of the stream it names, and
\* one that depends on a checkpoint needs a Checkpoint at that position or later. With
\* Abort2, this is also SG-12(e) for the gate: nothing that needs s2's END commits once s2
\* is cut.
SG12d == \A op \in committed : \A n \in Needs(op) : Met(n)
\* SG-12(g): nothing is delivered after an authentication failure.
SG12g == \A i \in DOMAIN ev : ev[i].ty = "AuthFail" =>
           \A j \in DOMAIN ev : j > i => ev[j].ty # "Deliver"
\* SG-2(c): content accepted (delivered and not refused) is valid under Pi.
SG2c  == \A x \in Delivered \ refused : PiVer \in ValidUnder(x)
\* SG-11(b): a downstream END implies an authenticated upstream END with the same count.
SG11b == dnend # -1 => (upc /\ dnend = upn)

\* SG-12(c) is a reachability property: an independent operation still commits while a
\* refused value exists. W_Indep must be VIOLATED (trace found) in the profile model,
\* and must HOLD (no trace) under M12d, which is how that mutant is caught.
W_Indep  == ~(Committed("op2") /\ "x1" \in refused)
W_Commit3 == ~Committed("op3")
\* A checkpoint lets work commit before the END: op7 commits while s2 is not complete.
W_Cp == ~(Committed("op7") /\ ~cmp2)
W_Commit9 == ~Committed("op9")
W_RelayEnd == ~(dnend # -1)
W_Refuse == ~("x1" \in refused /\ "w2" \in refused)
=============================================================================
