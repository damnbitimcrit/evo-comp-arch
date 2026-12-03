---------------------------- MODULE TwoRequests ----------------------------
(***************************************************************************)
(* Two requests sharing machine capacity C (coordinator-protocol.md sec 5; *)
(* coordinator/explore_multi.py). Each step lowers a request's verified    *)
(* error by one at cost 1; the fallback from verified error e costs        *)
(* F(e) = e + 1 + CERT: computing its result, then certifying its bound    *)
(* (draft.4, RC-19; CERT = 0 is the draft.3 model).                        *)
(* Parameters are chosen in Init. Mut: "overbook" (admit with an unbacked  *)
(* reserve), "borrow-reserve" (spend capacity held as another's reserve).  *)
(***************************************************************************)
EXTENDS Naturals

CONSTANTS MaxC, MaxB, MaxCert, Mut

Req  == {1, 2}
E0   == 2

VARIABLES C, B, CERT, ph, R, S, best, backed
params == <<C, B, CERT>>
vars   == <<C, B, CERT, ph, R, S, best, backed>>

F(e) == e + 1 + CERT   \* compute the fallback's result, then certify its bound

Used == S[1] + S[2] + (IF backed[1] THEN R[1] ELSE 0) + (IF backed[2] THEN R[2] ELSE 0)
Free == C - Used
Other(i) == IF i = 1 THEN 2 ELSE 1

Init == /\ C \in 0..MaxC
        /\ B \in [Req -> 0..MaxB]
        /\ CERT \in 0..MaxCert
        /\ ph = [i \in Req |-> "INIT"] /\ R = [i \in Req |-> 0] /\ S = [i \in Req |-> 0]
        /\ best = [i \in Req |-> E0] /\ backed = [i \in Req |-> TRUE]

Admit(i) == /\ ph[i] = "INIT" /\ F(E0) <= B[i] /\ F(E0) <= Free
            /\ ph' = [ph EXCEPT ![i] = "RUN"] /\ R' = [R EXCEPT ![i] = F(E0)]
            /\ UNCHANGED <<params, S, best, backed>>
AdmitOverbooked(i) ==
            /\ "overbook" \in Mut
            /\ ph[i] = "INIT" /\ F(E0) <= B[i] /\ ~(F(E0) <= Free)
            /\ ph' = [ph EXCEPT ![i] = "RUN"] /\ R' = [R EXCEPT ![i] = F(E0)]
            /\ backed' = [backed EXCEPT ![i] = FALSE]
            /\ UNCHANGED <<params, S, best>>
Reject(i) == /\ ph[i] = "INIT"
             /\ ~(F(E0) <= B[i] /\ F(E0) <= Free)
             /\ ~("overbook" \in Mut /\ F(E0) <= B[i])
             /\ ph' = [ph EXCEPT ![i] = "REJ"]
             /\ UNCHANGED <<params, R, S, best, backed>>
CapOK(i) == 1 <= Free \/ ("borrow-reserve" \in Mut /\ 1 <= Free + R[Other(i)])
Step(i) == /\ ph[i] = "RUN" /\ best[i] > 0 /\ S[i] + 1 + R[i] <= B[i] /\ CapOK(i)
           /\ S' = [S EXCEPT ![i] = S[i] + 1] /\ best' = [best EXCEPT ![i] = best[i] - 1]
           /\ UNCHANGED <<params, ph, R, backed>>
Release(i) == /\ ph[i] = "RUN" /\ F(best[i]) < R[i]
              /\ R' = [R EXCEPT ![i] = F(best[i])]
              /\ UNCHANGED <<params, ph, S, best, backed>>
Commit(i) == /\ ph[i] = "RUN" /\ best[i] = 0
             /\ ph' = [ph EXCEPT ![i] = "DONE"] /\ R' = [R EXCEPT ![i] = 0]
             /\ backed' = [backed EXCEPT ![i] = TRUE]
             /\ UNCHANGED <<params, S, best>>
Fallback(i) == /\ ph[i] = "RUN"
               /\ ph' = [ph EXCEPT ![i] = "DONE"] /\ R' = [R EXCEPT ![i] = 0]
               /\ S' = [S EXCEPT ![i] = S[i] + F(best[i])] /\ best' = [best EXCEPT ![i] = 0]
               /\ backed' = [backed EXCEPT ![i] = TRUE]
               /\ UNCHANGED params

Terminated == \A i \in Req : ph[i] \in {"DONE", "REJ"}
Done == Terminated /\ UNCHANGED vars

Next == \/ \E i \in Req : Admit(i) \/ AdmitOverbooked(i) \/ Reject(i) \/ Step(i)
                          \/ Release(i) \/ Commit(i) \/ Fallback(i)
        \/ Done
Spec == Init /\ [][Next]_vars /\ WF_vars(Next)

MI1 == Used <= C
MI2 == \A i \in Req : ph[i] = "RUN" => R[i] >= F(best[i])
MI3 == \A i \in Req : S[i] <= B[i]
Inv == MI1 /\ MI2 /\ MI3
Termination == <>Terminated
=============================================================================
