---------------------------- MODULE TRelay ----------------------------
(***************************************************************************)
(* Profile T through an eca.xf pass-through relay R: A -> R -> B.         *)
(* There are two Profile T sessions, A-R on connection 1 and R-B on       *)
(* connection 2. R forwards each delivered record unchanged (Rule 5.2).    *)
(*                                                                         *)
(* BOUNDED SYMBOLIC CHECK over an ideal-channel abstraction of TLS 1.3.   *)
(* Each hop is an authenticated, ordered FIFO. The network attacker can    *)
(* cut either connection at any time, and records in flight are lost.     *)
(*                                                                         *)
(* Profile rule R-1 (SG-11(b), AP-9): R sends END downstream only after it *)
(* received a valid END upstream. If the upstream session ends without     *)
(* END, or with an END whose count does not match, R sends INCOMPLETE.     *)
(* AFaulty lets A (a faulty or corrupt upstream peer, AM-3) send END with  *)
(* any count. Mutants: MutRelayInventsEnd (on an upstream cut, R sends     *)
(* END{forwarded count}); MutRelaySilent (on a mismatching upstream END, R *)
(* sends nothing, the behaviour before the fix round of 2026-12-02).       *)
(* Not modelled: a compromised relay (AM-2, no end-to-end guarantee by     *)
(* definition), a converting relay, continuation through a relay.         *)
(***************************************************************************)
EXTENDS Naturals, Sequences

CONSTANTS N, MutRelayInventsEnd, AFaulty, MutRelaySilent

AVal(i) == <<"a", i>>
VRec(i) == [kind |-> "V", val |-> AVal(i), total |-> 0]
EndRec(t) == [kind |-> "END", val |-> <<"none", 0>>, total |-> t]
IncRec == [kind |-> "INCOMPLETE", val |-> <<"none", 0>>, total |-> 0]

VARIABLES q1, st1, q2, st2, aNext, aEnd, rDel, rDone, bDel, bComplete, bIncomplete
vars == <<q1, st1, q2, st2, aNext, aEnd, rDel, rDone, bDel, bComplete, bIncomplete>>

Init ==
  /\ q1 = <<>> /\ st1 = "open" /\ q2 = <<>> /\ st2 = "open"
  /\ aNext = 1 /\ aEnd = FALSE
  /\ rDel = 0 /\ rDone = FALSE
  /\ bDel = <<>> /\ bComplete = FALSE /\ bIncomplete = FALSE

ASend == /\ st1 = "open" /\ aNext <= N
         /\ q1' = Append(q1, VRec(aNext)) /\ aNext' = aNext + 1
         /\ UNCHANGED <<st1, q2, st2, aEnd, rDel, rDone, bDel, bComplete, bIncomplete>>
ASendEnd == /\ st1 = "open" /\ aNext = N + 1 /\ ~aEnd
            /\ \E t \in (IF AFaulty THEN 0..N ELSE {N}) : q1' = Append(q1, EndRec(t))
            /\ aEnd' = TRUE
            /\ UNCHANGED <<st1, q2, st2, aNext, rDel, rDone, bDel, bComplete, bIncomplete>>

Cut1 == /\ st1 = "open" /\ st1' = "cut" /\ q1' = <<>>
        /\ UNCHANGED <<q2, st2, aNext, aEnd, rDel, rDone, bDel, bComplete, bIncomplete>>
Cut2 == /\ st2 = "open" /\ st2' = "cut" /\ q2' = <<>>
        /\ UNCHANGED <<q1, st1, aNext, aEnd, rDel, rDone, bDel, bComplete, bIncomplete>>

\* R delivers a record of session A-R and forwards it unchanged into session R-B
RRecv == /\ st1 = "open" /\ q1 # <<>> /\ ~rDone
         /\ LET r == Head(q1) IN
            IF r.kind = "V"
            THEN /\ rDel' = rDel + 1 /\ UNCHANGED rDone
                 /\ q2' = IF st2 = "open" THEN Append(q2, r) ELSE q2
            ELSE \* END upstream: completes the A-R stream if the count matches, and R forwards
                 \* an END; otherwise R refuses it (E_DOMAIN) and signals INCOMPLETE downstream
                 /\ rDone' = TRUE /\ UNCHANGED rDel
                 /\ q2' = IF st2 # "open" THEN q2
                          ELSE IF r.total = rDel THEN Append(q2, EndRec(rDel))
                          ELSE IF MutRelaySilent THEN q2 ELSE Append(q2, IncRec)
         /\ q1' = Tail(q1)
         /\ UNCHANGED <<st1, st2, aNext, aEnd, bDel, bComplete, bIncomplete>>

\* R observes that the upstream session ended without END
RSeeCut == /\ st1 = "cut" /\ ~rDone /\ st2 = "open"
           /\ rDone' = TRUE
           /\ q2' = Append(q2, IF MutRelayInventsEnd THEN EndRec(rDel) ELSE IncRec)
           /\ UNCHANGED <<q1, st1, st2, aNext, aEnd, rDel, bDel, bComplete, bIncomplete>>

BRecv == /\ st2 = "open" /\ q2 # <<>>
         /\ LET r == Head(q2) IN
            /\ bDel' = IF r.kind = "V" THEN Append(bDel, r.val) ELSE bDel
            /\ bComplete' = (bComplete \/ (r.kind = "END" /\ r.total = Len(bDel)))
            /\ bIncomplete' = (bIncomplete \/ r.kind = "INCOMPLETE")
         /\ q2' = Tail(q2)
         /\ UNCHANGED <<q1, st1, st2, aNext, aEnd, rDel, rDone>>

Next == ASend \/ ASendEnd \/ Cut1 \/ Cut2 \/ RRecv \/ RSeeCut \/ BRecv
Spec == Init /\ [][Next]_vars

\* Per hop, B's view is R's stream. End to end (SG-11(b)): when B completes, A ended its
\* stream and B holds all of it.
Prefix == \A j \in 1..Len(bDel) : bDel[j] = AVal(j)
CompleteOK == bComplete => (aEnd /\ Len(bDel) = N /\ Prefix)
Safety == Prefix /\ CompleteOK

\* R-1 signals the downstream end: once R is done and has nothing left to forward on an
\* open downstream session, B has either completed or been told the stream is incomplete
RelaySignals == (rDone /\ st2 = "open" /\ q2 = <<>>) => (bComplete \/ bIncomplete)
SafetyR == Safety /\ RelaySignals

\* E-3(i) witnesses (TLC must report them VIOLATED in the base)
NotComplete == ~bComplete
NotIncompleteSignalled == ~bIncomplete
=============================================================================
