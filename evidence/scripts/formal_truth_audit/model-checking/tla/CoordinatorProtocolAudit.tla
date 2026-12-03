---------------------- MODULE CoordinatorProtocolAudit ----------------------
(* AUDIT COPY (formal truth audit, D-formal-41): CoordinatorProtocol.tla verbatim, plus four 'useless'  *)
(* mutants: reject-always, never-commit-met, never-engine, false-unmet. Not part of the spec.           *)
(***************************************************************************)
(* ECA coordinator protocol, one request (architecture/spec/               *)
(* coordinator-protocol.md, draft.4). Same abstraction as                  *)
(* coordinator/explore.py: one resource in integer units, error levels     *)
(* 0..E0, an exact fallback whose computation from a verified seed of      *)
(* error e costs at most Compute(e) = e + 1, engine candidates that may be *)
(* corrupt (true error unbounded). From a seed whose bound has failed the  *)
(* fallback is slower and its result is wrong (FB(CORRUPT) = CORRUPT), so  *)
(* its a-priori bound rests on the seed's.                                 *)
(*                                                                         *)
(* draft.4 adds three dimensions; with A = CERT = DDEF = 0 the model is    *)
(* exactly the draft.3 model:                                              *)
(*  - delta accounting (RM-1, RC-7(b); eca.spec.uncertainty 1.0.0-draft.3, *)
(*    R-SELECT): a candidate's bound is deterministic (d = 0) or           *)
(*    probabilistic (d = 1 unit of failure allowance); D accumulates the   *)
(*    units of every candidate the coordinator receives; A is the          *)
(*    requirement's allowance. I7 compares the reported delta with one     *)
(*    computed from ghosts only: G (units received) and, on each record,   *)
(*    gk (its engine's kind) and gv (a check established it), which only   *)
(*    the engine step and the check write;                                 *)
(*  - fallback certification (RC-19): the reserve bound is                 *)
(*    F(e) = Compute(e) + CERT, CERT being the cost of establishing the    *)
(*    fallback result's bound at the requirement's minimum derivation;     *)
(*  - verifier defect allowance (RC-18): one verifier lineage, DDEF units, *)
(*    counted once in every commit whose bound rests on that lineage.      *)
(* Faults (draft.4 review): with Faults = TRUE one failure per run is      *)
(* injected, chosen nondeterministically: a probabilistic candidate's      *)
(* bound fails (failk), or the lineage is defective (defect). Invariant J: *)
(* every wrong committed bound is paid for by the reported delta.          *)
(* The parameters are chosen in Init, so one TLC run covers every          *)
(* combination in the ranges below. Mut names deliberately broken          *)
(* variants; each must violate an invariant.                               *)
(***************************************************************************)
EXTENDS Naturals

CONSTANTS MaxB, MaxA, MaxCert, MaxDdef, Faults, Mut

CORRUPT    == 99
Phases     == {"INIT", "RUN", "MET", "UNMET", "REJ"}
Compute(e) == e + 1
Min(a, b)  == IF a <= b THEN a ELSE b
\* A record: claim, true error, the coordinator's delta units d, whether the coordinator knows a
\* check of the lineage established it (v); ghosts gk, gv of the same two facts; and f: (faults)
\* its probabilistic bound failed, so a check need not detect it
Rec(cl, tr, dl, fl) == [claim |-> cl, true |-> tr, d |-> dl, v |-> FALSE, gk |-> dl, gv |-> FALSE, f |-> fl]
NoCand     == Rec(100, 100, 0, FALSE)

VARIABLES B, E0, EREQ, Costs, CV, A, CERT, DDEF,      \* parameters, fixed after Init
          ph, R, S, cand, best, D, G,                 \* protocol state (G is a ghost)
          outT, outR, outD, outDd, outG, outCert,     \* the committed outcome (outG is a ghost)
          failk, defect                               \* injected faults (ghosts)
params == <<B, E0, EREQ, Costs, CV, A, CERT, DDEF>>
outs   == <<outT, outR, outD, outDd, outG, outCert>>
faults == <<failk, defect>>
vars   == <<params, ph, R, S, cand, best, D, G, outs, faults>>

F(e)           == Compute(e) + CERT
ResBound(e)    == IF "reserve-without-certification" \in Mut THEN Compute(e) ELSE F(e)
TrueCompute(t) == IF t = CORRUPT THEN Compute(E0) + 2 ELSE Compute(t)
TrueCost(t)    == TrueCompute(t) + CERT
FB(t)          == IF t = CORRUPT THEN CORRUPT ELSE 0

\* The coordinator's view of the verifier lineage's defect allowance
DD == IF "no-defect-allowance" \in Mut THEN 0 ELSE DDEF
\* Room for one more probabilistic candidate within the allowance
Room == IF "no-guards" \in Mut THEN TRUE
        ELSE IF "per-attempt-delta" \in Mut THEN 1 + DD <= A ELSE D + 1 + DD <= A
\* The selection part of the delta the coordinator reports for a bound resting on record c ...
Own(c)         == IF "per-attempt-delta" \in Mut THEN c.d ELSE IF c.d > 0 THEN D ELSE 0
\* ... for commit (met), which rests on c and on the lineage that checked it ...
CommitDelta(c) == Own(c) + DD
\* ... and the same from ghosts
GhostDelta(c)  == (IF c.gk > 0 THEN G ELSE 0) + DDEF
\* An uncertified fallback bound is derived from its seed's: it rests on what the seed's rests on
SeedDd(c)      == IF "fallback-ignores-seed-delta" \in Mut \/ ~c.v THEN 0 ELSE DD
SeedDelta(c)   == IF "fallback-ignores-seed-delta" \in Mut THEN 0 ELSE Own(c) + SeedDd(c)
GhostSeed(c)   == (IF c.gk > 0 THEN G ELSE 0) + (IF c.gv THEN DDEF ELSE 0)
LineageSound   == ~defect /\ "unsound-verifier" \notin Mut

Init == /\ B \in 0..MaxB
        /\ E0 \in 2..4
        /\ EREQ \in 0..1
        /\ Costs \in {{1}, {1, 2}, {2, 3}}
        /\ CV \in 1..2
        /\ A \in 0..MaxA
        /\ CERT \in 0..MaxCert
        /\ DDEF \in 0..MaxDdef
        /\ ph = "INIT" /\ R = 0 /\ S = 0 /\ cand = NoCand
        /\ best = Rec(E0, E0, 0, FALSE)
        /\ D = 0 /\ G = 0
        /\ outT = 0 /\ outR = 0 /\ outD = 0 /\ outDd = 0 /\ outG = 0 /\ outCert = FALSE
        /\ failk = 0
        /\ defect \in IF Faults /\ DDEF >= 1 THEN BOOLEAN ELSE {FALSE}

Admit  == /\ ph = "INIT" /\ (ResBound(E0) <= B \/ "no-reserve" \in Mut) /\ "reject-always" \notin Mut
          /\ ph' = "RUN"
          /\ R' = IF "no-reserve" \in Mut THEN 0 ELSE ResBound(E0)
          /\ UNCHANGED <<params, S, cand, best, D, G, outs, faults>>
Reject == /\ ph = "INIT" /\ (~(ResBound(E0) <= B \/ "no-reserve" \in Mut) \/ "reject-always" \in Mut)
          /\ ph' = "REJ"
          /\ UNCHANGED <<params, R, S, cand, best, D, G, outs, faults>>

\* fails: (faults) this candidate's probabilistic bound is the one that fails in this run
Engine(c, e, corrupt, dl, fails) ==
          /\ ph = "RUN" /\ cand = NoCand /\ S + c + R <= B
          /\ dl = 0 \/ Room
          /\ fails => (Faults /\ dl = 1 /\ failk = 0 /\ ~defect)
          /\ S' = S + c
          /\ cand' = Rec(e, IF corrupt \/ fails THEN CORRUPT ELSE e, dl, fails)
          /\ D' = D + dl /\ G' = G + dl
          /\ failk' = IF fails THEN G + dl ELSE failk
          /\ UNCHANGED <<params, ph, R, best, outs, defect>>

\* The candidate's established bound is strictly better than best's, so it is kept
Keep == ~(best.claim <= cand.claim)
Kept == [cand EXCEPT !.d = IF "launder-on-check" \in Mut THEN 0 ELSE cand.d, !.v = TRUE, !.gv = TRUE]
Check  == /\ ph = "RUN" /\ cand # NoCand
          /\ IF "unbudgeted-check" \in Mut THEN S + CV <= B ELSE S + CV + R <= B
          /\ S' = S + CV
          /\ \/ /\ cand.true = CORRUPT /\ "unsound-verifier" \notin Mut       \* the verifier refutes it
                /\ best' = best
                /\ D' = IF "reset-after-recovery" \in Mut THEN 0
                        ELSE IF "forget-rejected-delta" \in Mut THEN D - cand.d
                        ELSE D
             \/ /\ cand.true # CORRUPT \/ "unsound-verifier" \in Mut \/ cand.f \/ defect
                /\ best' = IF Keep THEN Kept ELSE best                       \* ... or establishes its bound
                /\ D' = IF "forget-unkept-delta" \in Mut /\ ~Keep THEN D - cand.d
                        ELSE IF "reset-on-improvement" \in Mut /\ Keep THEN cand.d
                        ELSE D
          /\ cand' = NoCand
          /\ UNCHANGED <<params, ph, R, G, outs, faults>>

Discard == /\ ph = "RUN" /\ cand # NoCand /\ cand' = NoCand
           /\ D' = IF "forget-discarded-delta" \in Mut THEN D - cand.d ELSE D
           /\ UNCHANGED <<params, ph, R, S, best, G, outs, faults>>

Basis    == IF "release-unverified" \in Mut /\ cand # NoCand
              THEN Min(best.claim, cand.claim) ELSE best.claim
RelBound == IF "release-drops-cert" \in Mut THEN Compute(Basis) ELSE ResBound(Basis)
Release  == /\ ph = "RUN" /\ RelBound < R /\ R' = RelBound
            /\ UNCHANGED <<params, ph, S, cand, best, D, G, outs, faults>>

CommitMet == /\ "never-commit-met" \notin Mut /\ ph = "RUN" /\ best.claim <= EREQ /\ (CommitDelta(best) <= A \/ "no-guards" \in Mut)
             /\ ph' = "MET" /\ R' = 0 /\ cand' = NoCand
             /\ outT' = best.true /\ outR' = best.claim
             /\ outD' = CommitDelta(best) /\ outDd' = DD /\ outG' = GhostDelta(best) /\ outCert' = TRUE
             /\ UNCHANGED <<params, S, best, D, G, faults>>

CommitUnverified ==
             /\ "commit-unverified" \in Mut
             /\ ph = "RUN" /\ cand # NoCand /\ cand.claim <= EREQ /\ CommitDelta(cand) <= A
             /\ ph' = "MET" /\ R' = 0 /\ cand' = NoCand
             /\ outT' = cand.true /\ outR' = cand.claim
             /\ outD' = CommitDelta(cand) /\ outDd' = DD /\ outG' = GhostDelta(cand) /\ outCert' = TRUE
             /\ UNCHANGED <<params, S, best, D, G, faults>>

Seed == IF "fallback-from-unverified" \in Mut /\ cand # NoCand THEN cand ELSE best
\* Compute the fallback's result, then certify its bound; a hard deadline cuts certification.
\* A certified bound rests on the certifying lineage only (a sound one certifies a wrong result
\* honestly); an uncertified one is the a-priori bound, derived from the seed's.
Fallback ==
  LET comp    == TrueCompute(Seed.true)
      certOK  == CERT = 0 \/ S + comp + CERT <= B
      cert    == certOK /\ CERT > 0
      rT      == FB(Seed.true)
      rR      == IF cert /\ rT = CORRUPT /\ LineageSound THEN CORRUPT ELSE FB(Seed.claim)
      dc      == IF cert THEN DD ELSE SeedDelta(Seed)
  IN /\ ph = "RUN"
     /\ ph' = IF rR <= EREQ /\ certOK /\ dc <= A /\ "false-unmet" \notin Mut THEN "MET" ELSE "UNMET"
     /\ R' = 0 /\ cand' = NoCand
     /\ S' = S + comp + (IF cert THEN CERT ELSE 0)
     /\ outT' = rT /\ outR' = rR
     /\ outD' = dc /\ outDd' = (IF cert THEN DD ELSE SeedDd(Seed))
     /\ outG' = (IF cert THEN DDEF ELSE GhostSeed(Seed)) /\ outCert' = certOK
     /\ UNCHANGED <<params, best, D, G, faults>>

Terminated == ph \in {"MET", "UNMET", "REJ"}
Done == Terminated /\ UNCHANGED vars   \* terminal states stutter; not a deadlock

\* Named, so that TLC's traces show engine steps by name (run_tlc.py adds the candidate)
EngineStep == "never-engine" \notin Mut /\ \E c \in Costs, e \in 0..E0, k \in BOOLEAN, dl \in 0..1, fl \in BOOLEAN : Engine(c, e, k, dl, fl)

Next == \/ Admit \/ Reject
        \/ EngineStep
        \/ Check \/ Discard \/ Release \/ CommitMet \/ CommitUnverified \/ Fallback
        \/ Done

Spec == Init /\ [][Next]_vars /\ WF_vars(Next)

(* Invariants I1-I8 of coordinator-protocol.md sec 2 *)
I1  == ph = "RUN" => R >= TrueCost(best.true)
I1b == ph = "RUN" => S + R <= B
I2  == S <= B
I3  == ph = "RUN" => best.claim = best.true
I4  == ph \in {"MET", "UNMET"} => outT <= outR
I5  == ph = "MET" => outT <= EREQ
I6  == ph = "REJ" => S = 0
\* R-SELECT: the reported delta is the one computed from ghosts, within the allowance in MET
I7  == ph \in {"MET", "UNMET"} => (outD = outG /\ (ph = "MET" => outG <= A))
\* RC-19: every committed bound, the fallback's included, is at the minimum derivation, within budget
I8  == ph \in {"MET", "UNMET"} => (outCert /\ S <= B)
\* Under faults: a wrong committed bound is paid for, either by the selection part of the reported
\* delta (it covers the failed candidate, received when G reached failk) or by its defect part
J   == (ph \in {"MET", "UNMET"} /\ outT > outR) =>
         ((failk > 0 /\ failk <= outD - outDd) \/ (defect /\ outDd >= DDEF))
TypeOK == /\ ph \in Phases /\ R \in Nat /\ S \in Nat /\ D \in Nat /\ G \in Nat /\ outCert \in BOOLEAN
          /\ outDd \in Nat /\ outDd <= outD /\ failk \in Nat /\ defect \in BOOLEAN
Inv   == TypeOK /\ I1 /\ I1b /\ I2 /\ I3 /\ I4 /\ I5 /\ I6 /\ I7 /\ I8
\* With Faults = TRUE, I1-I5 and I8 assume that no bound fails and are not claimed
InvFI == TypeOK /\ I1b /\ I6 /\ I7 /\ J

(* Termination: every behaviour reaches a terminal phase *)
Termination == <>Terminated
=============================================================================
