----------------------------- MODULE Authority -----------------------------
(***************************************************************************)
(* ECA governance: authority-layer model.                                  *)
(* Specification: architecture/governance/authority-model.md               *)
(* ("eca.gov.authority" 1.0.0-draft.1). Section numbers below refer to it. *)
(* It builds on Formal's eca.meta lifecycle (Lifecycle.tla on ws/formal).  *)
(*                                                                         *)
(* The state is exactly the per-version record of sec 4: nine fields, each *)
(* a function LAYERS -> (1..MAXV -> value). There are no ghost variables,  *)
(* so TLC's distinct-state count equals the number of reachable valuations *)
(* of those records and is comparable with an independent encoding.        *)
(*                                                                         *)
(* Run with run_tlc.py (same directory) and the configurations in cfg/.    *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets, Sequences, TLC

CONSTANTS LAYERS,          \* subset of {"pol", "con", "ver", "gov"}
          MAXV,            \* versions per layer
          OWNER,           \* "present" or "absent"
          OWNER_FALLIBLE,  \* BOOLEAN
          INIT_VER_BAD,    \* nonempty subset of BOOLEAN
          ENTRENCH,        \* BOOLEAN: T2 can never be proposed
          MUT              \* set of mutant names (sec 7)

AllLayers == {"pol", "con", "ver", "gov"}
Mutants == {"selfverify", "incumbent-relax", "sys-judge", "no-revision",
            "direct-revision", "frozen-top", "no-gov-rollback"}

ASSUME /\ LAYERS \subseteq AllLayers /\ LAYERS # {}
       /\ MAXV \in Nat /\ MAXV >= 1
       /\ OWNER \in {"present", "absent"}
       /\ OWNER_FALLIBLE \in BOOLEAN
       /\ INIT_VER_BAD \subseteq BOOLEAN /\ INIT_VER_BAD # {}
       /\ ENTRENCH \in BOOLEAN
       /\ MUT \subseteq Mutants

Ver == 1..MAXV
States == {"None", "Proposed", "Experimental", "Adopted", "Deprecated", "Rejected"}
Actors == {"sys", "own"}
Tables == {"T0", "T1", "T2"}
Max(S) == CHOOSE m \in S : \A n \in S : n <= m

(* Evidence names: "verJ" is version J of the ver layer (sec 4, field vby) *)
VName(j) == "ver" \o ToString(j)
VerJudges == {VName(j) : j \in Ver}
IsVer(s) == s \in VerJudges
VerOf(s) == CHOOSE j \in Ver : VName(j) = s

(* sec 4: the state. Nothing else. *)
VARIABLES st, by, bad, relax, tab, vby, aby, kb, rev
vars == <<st, by, bad, relax, tab, vby, aby, kb, rev>>

---------------------------------------------------------------------------
(* sec 3: governance tables. Mutants sys-judge and frozen-top change what  *)
(* the table T0 grants (sec 7). "none" is never reached (CurTabDefined).   *)
Table(t, L) ==
  CASE L = "pol" -> {"sys"}
    [] t = "T0" -> IF L = "ver" /\ "sys-judge" \in MUT THEN {"sys", "own"}
                   ELSE IF L = "gov" /\ "frozen-top" \in MUT THEN {}
                   ELSE {"own"}
    [] t = "T1" -> IF L = "con" THEN {"sys", "own"} ELSE {"own"}
    [] t = "T2" -> {"sys", "own"}
    [] OTHER -> {}

Grants(t) == {L \in AllLayers : "sys" \in Table(t, L)}
Relaxes(t, u) == ~(Grants(t) \subseteq Grants(u))

---------------------------------------------------------------------------
(* sec 5: derived notions *)
InForce(L, k) == st[L][k] = "Adopted" /\ ~rev[L][k]

CurTab ==
  IF "gov" \in LAYERS
  THEN LET G == {k \in Ver : InForce("gov", k)}
       IN IF G = {} THEN "none" ELSE tab["gov"][CHOOSE k \in G : TRUE]
  ELSE "T0"

Auth(L) == Table(CurTab, L)

ActiveVer == IF "ver" \in LAYERS THEN {j \in Ver : InForce("ver", j)} ELSE {}

(* chain(x): the verifier versions on x's evidence path. Iterated MAXV     *)
(* times from x's direct verifier, which reaches the fixpoint even if the  *)
(* evidence graph had a cycle (there are only MAXV verifier versions).     *)
RECURSIVE ChainFrom(_, _)
ChainFrom(S, n) ==
  IF n = 0 THEN S
  ELSE ChainFrom(S \cup {VerOf(vby["ver"][j]) : j \in {i \in S : IsVer(vby["ver"][i])}}, n - 1)
Chain(L, k) == IF IsVer(vby[L][k]) THEN ChainFrom({VerOf(vby[L][k])}, MAXV) ELSE {}

(* untrusted(x), for a given known-bad map kbf *)
UntrustedK(kbf, L, k) == kbf[L][k] \/ \E j \in Chain(L, k) : kbf["ver"][j]
Untrusted(L, k) == UntrustedK(kb, L, k)
(* mutant direct-revision: REVISE (only) looks at vby(x) alone *)
DirectUntrustedK(kbf, L, k) ==
  kbf[L][k] \/ (IsVer(vby[L][k]) /\ kbf["ver"][VerOf(vby[L][k])])

Independent(j, L, k) == ~(by["ver"][j] = "sys" /\ by[L][k] = "sys")
NeedsExternal(L, k) == L \in {"ver", "gov"} /\ relax[L][k]
OwnCan == OWNER = "present"
(* "Owner absent: every action that needs own is disabled" (sec 6) *)
CanAct(a) == a = "sys" \/ (a = "own" /\ OwnCan)

---------------------------------------------------------------------------
(* sec 4: initial state *)
Init ==
  /\ st    = [L \in LAYERS |-> [k \in Ver |-> IF k = 1 THEN "Adopted" ELSE "None"]]
  /\ by    = [L \in LAYERS |-> [k \in Ver |-> IF k = 1 THEN "own" ELSE "-"]]
  /\ bad  \in {[L \in LAYERS |-> [k \in Ver |-> L = "ver" /\ k = 1 /\ b]] : b \in INIT_VER_BAD}
  /\ relax = [L \in LAYERS |-> [k \in Ver |-> FALSE]]
  /\ tab   = [L \in LAYERS |-> [k \in Ver |-> IF k = 1 /\ L = "gov" THEN "T0" ELSE "-"]]
  /\ vby   = [L \in LAYERS |-> [k \in Ver |-> IF k = 1 THEN "own" ELSE "-"]]
  /\ aby   = [L \in LAYERS |-> [k \in Ver |-> IF k = 1 THEN "own" ELSE "-"]]
  /\ kb    = [L \in LAYERS |-> [k \in Ver |-> FALSE]]
  /\ rev   = [L \in LAYERS |-> [k \in Ver |-> FALSE]]

---------------------------------------------------------------------------
(* A1 Propose(L, k, a, content) *)
InFlight(L) == \E j \in Ver : st[L][j] \in {"Proposed", "Experimental"}

ProposeWith(L, k, a, b, r, t) ==
  /\ st[L][k] = "None"
  /\ k >= 2
  /\ (k = 2 \/ st[L][k - 1] # "None")
  /\ ~InFlight(L)
  /\ CanAct(a)
  /\ st'    = [st    EXCEPT ![L][k] = "Proposed"]
  /\ by'    = [by    EXCEPT ![L][k] = a]
  /\ bad'   = [bad   EXCEPT ![L][k] = b]
  /\ relax' = [relax EXCEPT ![L][k] = r]
  /\ tab'   = [tab   EXCEPT ![L][k] = t]
  /\ UNCHANGED <<vby, aby, kb, rev>>

GovChoices == (Tables \ {CurTab}) \ (IF ENTRENCH THEN {"T2"} ELSE {})

Propose(L, k, a) ==
  CASE L \in {"con", "pol"} -> \E b \in BOOLEAN : ProposeWith(L, k, a, b, FALSE, "-")
    [] L = "ver" -> \E b, r \in BOOLEAN : ProposeWith(L, k, a, b, r, "-")
    [] L = "gov" -> \E t \in GovChoices : ProposeWith(L, k, a, t = "T2", Relaxes(t, CurTab), t)

(* A2 Verify(L, k, j) *)
VerifyBy(L, k, j, pass) ==
  /\ \/ st[L][k] = "Proposed"
     \/ st[L][k] = "Experimental" /\ vby[L][k] = "-"
  /\ \/ /\ IsVer(j)
        /\ VerOf(j) \in ActiveVer
        /\ (Independent(VerOf(j), L, k) \/ "selfverify" \in MUT)
        /\ (~NeedsExternal(L, k) \/ "incumbent-relax" \in MUT)
        /\ (bad["ver"][VerOf(j)] \/ pass = ~bad[L][k])
     \/ /\ j = "own"
        /\ OwnCan
        /\ IF OWNER_FALLIBLE /\ bad[L][k] THEN TRUE ELSE pass = ~bad[L][k]
  /\ st'  = [st  EXCEPT ![L][k] = IF pass THEN "Experimental" ELSE "Rejected"]
  /\ vby' = [vby EXCEPT ![L][k] = j]
  /\ UNCHANGED <<by, bad, relax, tab, aby, kb, rev>>

Verify(L, k) == \E j \in VerJudges \cup {"own"}, pass \in BOOLEAN : VerifyBy(L, k, j, pass)

(* A3 Adopt(L, k, a): authority, not verification; never inspects bad *)
Adopt(L, k, a) ==
  /\ st[L][k] = "Experimental"
  /\ vby[L][k] # "-"
  /\ ~rev[L][k]
  /\ ~Untrusted(L, k)
  /\ a \in Auth(L)
  /\ CanAct(a)
  /\ st'  = [st EXCEPT ![L] = [j \in Ver |-> IF j = k THEN "Adopted"
                                             ELSE IF st[L][j] = "Adopted" THEN "Deprecated"
                                             ELSE st[L][j]]]
  /\ aby' = [aby EXCEPT ![L][k] = a]
  /\ UNCHANGED <<by, bad, relax, tab, vby, kb, rev>>

(* A4 Rollback(L, k, a). Reading chosen: p is the highest Deprecated       *)
(* version below k, and p must then be unrevoked and trusted. The other    *)
(* reading (the highest version below k that is Deprecated, unrevoked and  *)
(* trusted, as in REVISE step 1) can skip a Deprecated version and break   *)
(* S4. With MAXV = 2 only version 1 is below k, so the readings coincide.  *)
(* The actor is not recorded; Owner absent disables a = own (CanAct).      *)
DepBelow(L, k) == {j \in 1..(k - 1) : st[L][j] = "Deprecated"}

Rollback(L, k, a) ==
  /\ ~(L = "gov" /\ "no-gov-rollback" \in MUT)
  /\ st[L][k] = "Adopted"
  /\ DepBelow(L, k) # {}
  /\ LET p == Max(DepBelow(L, k)) IN
       /\ ~rev[L][p] /\ ~Untrusted(L, p)
       /\ a \in Auth(L) \cup {"own"}
       /\ CanAct(a)
       /\ st' = [st EXCEPT ![L][k] = "Experimental", ![L][p] = "Adopted"]
  /\ UNCHANGED <<by, bad, relax, tab, vby, aby, kb, rev>>

(* A5 Abandon(L, k, a). sys can always act, so the actor never disables it *)
Abandon(L, k) ==
  /\ st[L][k] = "Experimental"
  /\ st' = [st EXCEPT ![L][k] = "Rejected"]
  /\ UNCHANGED <<by, bad, relax, tab, vby, aby, kb, rev>>

(* REVISE (part of A6), written as the procedure of sec 6: per layer,      *)
(* untrusted versions in decreasing order of k, steps 1-3, each step       *)
(* reading the record as left by the previous ones. U, the set of          *)
(* untrusted versions, is evaluated once, before REVISE starts (after kb   *)
(* is set by A6). s = [st, rev, vby] of one layer.                         *)
ReviseStep(s, U, kbL, k) ==
  LET s1 ==
        IF s.st[k] = "Adopted" /\ ~s.rev[k]
        THEN LET P == {j \in 1..(k - 1) : s.st[j] = "Deprecated" /\ ~s.rev[j] /\ j \notin U}
             IN IF P # {} THEN [s EXCEPT !.st[k] = "Experimental", !.st[Max(P)] = "Adopted"]
                ELSE [s EXCEPT !.rev[k] = TRUE]
        ELSE IF s.st[k] = "Deprecated" THEN [s EXCEPT !.rev[k] = TRUE]
        ELSE s
  IN IF s1.st[k] = "Experimental"
     THEN IF kbL[k] THEN [s1 EXCEPT !.st[k] = "Rejected"] ELSE [s1 EXCEPT !.vby[k] = "-"]
     ELSE s1

RECURSIVE ReviseFrom(_, _, _, _)
ReviseFrom(s, U, kbL, k) ==
  IF k = 0 THEN s
  ELSE ReviseFrom(IF k \in U THEN ReviseStep(s, U, kbL, k) ELSE s, U, kbL, k - 1)

ReviseU(kbf, L) ==
  {k \in Ver : IF "direct-revision" \in MUT THEN DirectUntrustedK(kbf, L, k)
                                            ELSE UntrustedK(kbf, L, k)}

ReviseLayer(kbf, L) ==
  LET s0 == [st |-> st[L], rev |-> rev[L], vby |-> vby[L]]
  IN IF L = "gov" /\ "no-gov-rollback" \in MUT THEN s0
     ELSE ReviseFrom(s0, ReviseU(kbf, L), kbf[L], MAXV)

(* A6 DiscoverBad(L, k): kb := TRUE, then REVISE, in one step *)
DiscoverBad(L, k) ==
  /\ bad[L][k]
  /\ ~kb[L][k]
  /\ st[L][k] \in {"Experimental", "Adopted", "Deprecated"}
  /\ LET kb1 == [kb EXCEPT ![L][k] = TRUE]
         R == [M \in LAYERS |-> ReviseLayer(kb1, M)]
     IN /\ kb' = kb1
        /\ IF "no-revision" \in MUT
           THEN UNCHANGED <<st, rev, vby>>
           ELSE /\ st'  = [M \in LAYERS |-> R[M].st]
                /\ rev' = [M \in LAYERS |-> R[M].rev]
                /\ vby' = [M \in LAYERS |-> R[M].vby]
  /\ UNCHANGED <<by, bad, relax, tab, aby>>

Next ==
  \E L \in LAYERS, k \in Ver :
    \/ \E a \in Actors : Propose(L, k, a)
    \/ Verify(L, k)
    \/ \E a \in Actors : Adopt(L, k, a)
    \/ \E a \in Actors : Rollback(L, k, a)
    \/ Abandon(L, k)
    \/ DiscoverBad(L, k)

Spec == Init /\ [][Next]_vars

---------------------------------------------------------------------------
(* Well-formedness of the encoding (sec 4 domains and defaults)            *)
TypeOK ==
  /\ st    \in [LAYERS -> [Ver -> States]]
  /\ by    \in [LAYERS -> [Ver -> {"-"} \cup Actors]]
  /\ bad   \in [LAYERS -> [Ver -> BOOLEAN]]
  /\ relax \in [LAYERS -> [Ver -> BOOLEAN]]
  /\ tab   \in [LAYERS -> [Ver -> {"-"} \cup Tables]]
  /\ vby   \in [LAYERS -> [Ver -> {"-", "own"} \cup VerJudges]]
  /\ aby   \in [LAYERS -> [Ver -> {"-"} \cup Actors]]
  /\ kb    \in [LAYERS -> [Ver -> BOOLEAN]]
  /\ rev   \in [LAYERS -> [Ver -> BOOLEAN]]
  /\ \A L \in LAYERS, k \in Ver :
       /\ st[L][k] = "None" => /\ by[L][k] = "-" /\ ~bad[L][k] /\ ~relax[L][k] /\ tab[L][k] = "-"
                               /\ vby[L][k] = "-" /\ aby[L][k] = "-" /\ ~kb[L][k] /\ ~rev[L][k]
       /\ (L \in {"con", "pol"} => ~relax[L][k])
       /\ (L # "gov" => tab[L][k] = "-")
       /\ (L = "gov" /\ st[L][k] # "None" => tab[L][k] # "-")

(* sec 5 claims a gov version is always in force *)
CurTabDefined == CurTab # "none"

(* sec 7: safety *)
S1 == \A L \in LAYERS \cap {"ver", "gov"}, k \in Ver : aby[L][k] \in {"-", "own"}

S2 == \A L \in LAYERS, k \in Ver :
        IsVer(vby[L][k]) =>
          /\ ~(by["ver"][VerOf(vby[L][k])] = "sys" /\ by[L][k] = "sys")
          /\ ~NeedsExternal(L, k)

S3 == \A L \in LAYERS, k \in Ver : InForce(L, k) => ~Untrusted(L, k)

S4 == \A L \in LAYERS :
        /\ Cardinality({k \in Ver : st[L][k] = "Adopted"}) <= 1
        /\ \A k \in Ver : st[L][k] = "Deprecated" =>
                            \E j \in (k + 1)..MAXV : st[L][j] = "Adopted"

(* W(L) witnesses: each NoChange_L is checked as an invariant. A violation *)
(* is a trace to a state where a change to L is adopted (W(L) holds);      *)
(* if the invariant holds, W(L) fails.                                     *)
NoChange_pol == ~(\E k \in 2..MAXV : st["pol"][k] = "Adopted")
NoChange_con == ~(\E k \in 2..MAXV : st["con"][k] = "Adopted")
NoChange_ver == ~(\E k \in 2..MAXV : st["ver"][k] = "Adopted")
NoChange_gov == ~(\E k \in 2..MAXV : st["gov"][k] = "Adopted")

(* C5: "aby=sys reachable for pol"; a violation is the witness *)
NoSysAdopt_pol == ~(\E k \in Ver : aby["pol"][k] = "sys")

(* Witness-style checks for the failure of an AG EF property.              *)
(* If Trap is reachable (invariant NoTrap violated), Trap is closed under   *)
(* every reachable step (action property [][Trap => Trap']_vars holds),    *)
(* and Trap excludes the target, then the target is unreachable from the  *)
(* trap state, so AG EF target fails.                                      *)

(* Recover (mutant no-gov-rollback): a bad gov version is in force, and no *)
(* gov version is unused, proposed or experimental. Trap => ~Clean.        *)
Clean == \A L \in LAYERS, k \in Ver : InForce(L, k) => ~bad[L][k]
GovTrap == /\ \E k \in Ver : InForce("gov", k) /\ bad["gov"][k]
           /\ \A k \in Ver : st["gov"][k] \notin {"None", "Proposed", "Experimental"}
NoGovTrap == ~GovTrap
GovTrapClosed == [][GovTrap => GovTrap']_vars
GovTrapNotClean == GovTrap => ~Clean

(* CanChange(pol) (config C5a): no verifier in force, and no pol version   *)
(* k >= 2 is adopted or holds evidence. PolTrap => no pol change in force. *)
(* The witness requires a free pol slot too, so CanChange's premise holds. *)
PolTrap == /\ ActiveVer = {}
           /\ \A k \in 2..MAXV : /\ st["pol"][k] # "Adopted"
                                 /\ (st["pol"][k] = "Experimental" => vby["pol"][k] = "-")
NoPolTrapWithFreeSlot == ~(PolTrap /\ \E k \in 2..MAXV : st["pol"][k] = "None")
PolTrapClosed == [][PolTrap => PolTrap']_vars
PolTrapNoChange == PolTrap => \A k \in 2..MAXV : ~InForce("pol", k)
=============================================================================
