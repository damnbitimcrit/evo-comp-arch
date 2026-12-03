--------------------------- MODULE LifecycleAudit ---------------------------
(* AUDIT COPY (formal truth audit, D-formal-41): Lifecycle.tla verbatim, plus mutant unread-rejected   *)
(* and three intent-level properties. Not part of the spec.                                              *)
(***************************************************************************)
(* Contract lifecycle (architecture/spec/meta-architecture.md, draft.2;    *)
(* lifecycle/explore_lifecycle.py). One contract, versions 1 and 2 (2 is   *)
(* the successor). Allowed = the transitions in force (all of them, or     *)
(* only those the doc's diagram draws). Mut names broken variants.         *)
(***************************************************************************)
EXTENDS Naturals

CONSTANTS Allowed, Mut

V == {1, 2}
States == {"Proposed", "Experimental", "Adopted", "Deprecated", "Retired", "Rejected"}
Other(i) == IF i = 1 THEN 2 ELSE 1

VARIABLES st, ran, rev, dep, default,  \* default = 0 means none
          rolled                        \* ghost: rolled[i] = version i's adoption was reversed
vars == <<st, ran, rev, dep, default, rolled>>

Init == /\ st = [i \in V |-> "Proposed"] /\ ran = [i \in V |-> FALSE]
        /\ rev = [i \in V |-> FALSE] /\ dep = [i \in V |-> 0] /\ default = 0
        /\ rolled = [i \in V |-> FALSE]

Move(i, lab, from) == lab \in Allowed /\ st[i] = from

VerifyPass(i) == /\ Move(i, "verify-pass", "Proposed")
                 /\ st' = [st EXCEPT ![i] = "Experimental"] /\ ran' = [ran EXCEPT ![i] = TRUE]
                 /\ UNCHANGED <<rev, dep, default, rolled>>
VerifyFail(i) == /\ Move(i, "verify-fail", "Proposed")
                 /\ st' = [st EXCEPT ![i] = "Rejected"] /\ UNCHANGED <<ran, rev, dep, default, rolled>>
Abandon(i) == /\ Move(i, "abandon", "Experimental")
              /\ st' = [st EXCEPT ![i] = "Rejected"]
              /\ ran' = IF "unread-rejected" \in Mut THEN [ran EXCEPT ![i] = FALSE] ELSE ran
              /\ UNCHANGED <<rev, dep, default, rolled>>
Adopt(i) == /\ Move(i, "adopt", "Experimental")
            /\ st' = [st EXCEPT ![i] = "Adopted"] /\ default' = i
            /\ UNCHANGED <<ran, rev, dep, rolled>>
Rollback(i) == /\ Move(i, "rollback", "Adopted")
               /\ LET undep == st[Other(i)] = "Deprecated" /\ "no-atomic-undeprecate" \notin Mut
                  IN /\ st' = [j \in V |-> IF j = i THEN "Experimental"
                                            ELSE IF undep THEN "Adopted" ELSE st[j]]
                     /\ default' = IF default = i
                                     THEN (IF st'[Other(i)] \in {"Adopted", "Deprecated"} THEN Other(i) ELSE 0)
                                     ELSE default
               /\ rolled' = [rolled EXCEPT ![i] = TRUE]
               /\ UNCHANGED <<ran, rev, dep>>
Deprecate(i) == /\ Move(i, "deprecate", "Adopted")
                /\ i = 1 /\ st[2] = "Adopted"
                /\ st' = [st EXCEPT ![i] = "Deprecated"]
                /\ default' = IF default = i THEN Other(i) ELSE default
                /\ UNCHANGED <<ran, rev, dep, rolled>>
Undeprecate(i) == /\ Move(i, "undeprecate", "Deprecated")
                  /\ st[Other(i)] # "Adopted"
                  /\ st' = [st EXCEPT ![i] = "Adopted"] /\ default' = i
                  /\ UNCHANGED <<ran, rev, dep, rolled>>
Retire(i) == /\ Move(i, "retire", "Deprecated")
             /\ (dep[i] = 0 \/ "retire-with-dependents" \in Mut)
             /\ (st[Other(i)] = "Adopted" \/ "retire-without-successor" \in Mut)
             /\ st' = [st EXCEPT ![i] = "Retired"]
             /\ ran' = IF "unread-retired" \in Mut THEN [ran EXCEPT ![i] = FALSE] ELSE ran
             /\ UNCHANGED <<rev, dep, default, rolled>>
Revoke(i) == /\ "revoke" \in Allowed /\ st[i] \in {"Adopted", "Deprecated"} /\ ~rev[i]
             /\ rev' = [rev EXCEPT ![i] = TRUE] /\ UNCHANGED <<st, ran, dep, default, rolled>>
Depend(i) == /\ st[i] \in {"Experimental", "Adopted", "Deprecated"} /\ dep[i] < 2
             /\ dep' = [dep EXCEPT ![i] = dep[i] + 1] /\ UNCHANGED <<st, ran, rev, default, rolled>>
Undepend(i) == /\ dep[i] > 0
               /\ dep' = [dep EXCEPT ![i] = dep[i] - 1] /\ UNCHANGED <<st, ran, rev, default, rolled>>

Next == \E i \in V : \/ VerifyPass(i) \/ VerifyFail(i) \/ Abandon(i) \/ Adopt(i) \/ Rollback(i)
                     \/ Deprecate(i) \/ Undeprecate(i) \/ Retire(i) \/ Revoke(i)
                     \/ Depend(i) \/ Undepend(i)
Spec == Init /\ [][Next]_vars

(* Rules M2, M4, M5, M6 of meta-architecture.md sec 3 *)
M2 == \A i \in V : st[i] \in {"Experimental", "Adopted", "Deprecated", "Retired"} => ran[i]
M4 == \A i \in V : st[i] = "Retired" => dep[i] = 0
M5 == /\ (default # 0 => st[default] = "Adopted")
      /\ ((\E i \in V : st[i] = "Adopted") => default # 0)
M6 == \A i \in V : st[i] = "Deprecated" => st[Other(i)] = "Adopted"
Inv == M2 /\ M4 /\ M5 /\ M6

(* Situations the doc's text requires to be expressible. Each "No..." is   *)
(* checked as an invariant: a violation is a witness that the situation    *)
(* is reachable.                                                           *)
NoRevokeWithoutSuccessor == ~(st[1] = "Adopted" /\ rev[1] /\ st[2] \in {"Proposed", "Rejected"})
NoProposalRejected       == ~(st[1] = "Rejected" /\ ~ran[1])
NoRollback               == ~(rolled[1] \/ rolled[2])
NoV1DefaultAfterV2Rollback == ~(rolled[2] /\ st[2] = "Experimental" /\ st[1] = "Adopted" /\ default = 1)
(* Audit: intent-level properties                                          *)
\* Audit ghost: everx[i] = version i has ever reached Experimental (written by NextA only)
VARIABLE everx
InitA == Init /\ everx = [i \in V |-> FALSE]
NextA == Next /\ everx' = [i \in V |-> everx[i] \/ st'[i] = "Experimental"]
SpecA == InitA /\ [][NextA]_<<vars, everx>>
\* M2 as the text states it: "A version that has ever reached Experimental stays decodable forever,
\* whatever its later state, including Retired and Rejected" (the model's M2 omits Rejected)
M2Text == \A i \in V : everx[i] => ran[i]
\* sec 3: the M6 trace "ends with no usable version at all"; M6 is meant to prevent that end state
NoRetiredWithoutAdopted == \A i \in V : st[i] = "Retired" => \E j \in V : st[j] = "Adopted"
\* M5's purpose: the default for new work is a version new work may use, whenever one exists
DefaultUsableIfAny == (\E j \in V : st[j] = "Adopted" /\ ~rev[j]) => (default # 0 /\ ~rev[default])
=============================================================================
