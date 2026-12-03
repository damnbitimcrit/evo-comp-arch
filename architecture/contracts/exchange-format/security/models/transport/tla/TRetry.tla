---------------------------- MODULE TRetry ----------------------------
(***************************************************************************)
(* Profile T: retry chains of initiator A toward responder B (SG-9).      *)
(* Each attempt is a new TLS connection and a new eca.xf session.        *)
(*                                                                         *)
(* BOUNDED SYMBOLIC CHECK over an ideal-channel abstraction of TLS 1.3.   *)
(* Inside an established connection the offers arrive intact (the         *)
(* ProVerif models xf_hs_* and tls_* check this for one handshake). Before *)
(* the eca.xf Accept the network attacker can end any attempt with an     *)
(* unauthenticated failure: a TCP reset, a forged TLS alert during the    *)
(* handshake, a timeout, or a forged pre-authentication ERROR.            *)
(*                                                                         *)
(* Every negotiable parameter is a dimension with options 1 (weaker) and  *)
(* 2 (stronger); within one attempt the choice is Sel = the strongest      *)
(* common option of each dimension (TLS authenticates the choice within    *)
(* its handshake, eca.xf within the session):                              *)
(*   "ver"    eca.xf contract versions (OFFER/CHOICE)                      *)
(*   "suite"  TLS cipher suites, groups and signature algorithms           *)
(*   "alpn"   the Profile T version, carried as the ALPN identifier        *)
(*   "mode"   the authentication mode: 2 = certificates, 1 = PSK           *)
(* A's full offer is OA (one mode, certificates, as T-2 configures it);    *)
(* honest B's offer may differ between attempts (OBs).                     *)
(*                                                                         *)
(* Profile rule T-12 / AP-13: A never reduces or replaces any dimension   *)
(* of its offer after an unauthenticated failure, and such a failure      *)
(* changes no persistent state except a bounded back-off.                 *)
(*   ReduceDims   the dimensions A falls back on after a failure (to its  *)
(*                weakest option), as RS-4 and RFC 7507 describe;          *)
(*   PersistDims  the dimensions A also remembers as reduced for later     *)
(*                chains;                                                  *)
(*   Indicator    the second admissible design for "ver" only: a reduced  *)
(*                retry carries its original eca.xf offer inside the      *)
(*                authenticated negotiation, and B refuses if Sel would    *)
(*                differ (RFC 7507, RFC 9368 section 4). It does not cover *)
(*                the TLS-level dimensions.                                *)
(*                                                                         *)
(* Fix round 2026-12-02: the dimensions suite, alpn and mode, and B's      *)
(* varying offer, were added; before, only contract versions were modelled.*)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS MaxAttempts, MaxChains, ReduceDims, PersistDims, Indicator

Dims == {"ver", "suite", "alpn", "mode"}
ASSUME ReduceDims \subseteq Dims /\ PersistDims \subseteq Dims

OA == [d \in Dims |-> IF d = "mode" THEN {2} ELSE {1, 2}]    \* A's full offer, as its policy permits
OBfull == [d \in Dims |-> {1, 2}]
OBlow  == [d \in Dims |-> IF d = "mode" THEN {1, 2} ELSE {1}]  \* an honest B with less to offer
OBs == {OBfull, OBlow}

Max(S) == CHOOSE v \in S : \A w \in S : w <= v
SelD(oi, orr) == IF oi \cap orr = {} THEN 0 ELSE Max(oi \cap orr)
Sel(oi, orr) == [d \in Dims |-> SelD(oi[d], orr[d])]
NoCommon(p) == \E d \in Dims : p[d] = 0

Fallback(o, ds) == [d \in Dims |-> IF d \in ds THEN {1} ELSE o[d]]

VARIABLES chain, attempt, st, offer, cache, accepted
vars == <<chain, attempt, st, offer, cache, accepted>>

Init == /\ chain = 1 /\ attempt = 0 /\ st = "idle" /\ offer = OA /\ cache = OA
        /\ accepted = {}

\* A starts the next attempt of the current chain
Start == /\ st \in {"idle", "failed"} /\ attempt < MaxAttempts
         /\ attempt' = attempt + 1 /\ st' = "offered"
         /\ offer' = IF st = "idle" THEN cache ELSE Fallback(offer, ReduceDims)
         /\ UNCHANGED <<chain, cache, accepted>>

\* the attacker ends the attempt before Accept
Fail == /\ st = "offered" /\ st' = "failed"
        /\ cache' = Fallback(cache, PersistDims)
        /\ UNCHANGED <<chain, attempt, offer, accepted>>

\* the attempt completes against honest B with offer ob: both sides compute Sel over the
\* offers as sent (TLS and eca.xf integrity within the attempt).  With Indicator, B
\* refuses a reduced eca.xf offer whose selection differs from the original's.
Complete == /\ st = "offered"
            /\ \E ob \in OBs :
                 LET p == Sel(offer, ob) IN
                 IF NoCommon(p) \/ (Indicator /\ SelD(offer["ver"], ob["ver"]) # SelD(OA["ver"], ob["ver"]))
                 THEN /\ st' = "failed" /\ UNCHANGED accepted
                 ELSE /\ st' = "done" /\ accepted' = accepted \cup {<<p, ob>>}
            /\ UNCHANGED <<chain, attempt, offer, cache>>

\* a later, independent retry chain starts from A's cached offer
NewChain == /\ st \in {"done", "failed"} /\ chain < MaxChains
            /\ chain' = chain + 1 /\ attempt' = 0 /\ st' = "idle"
            /\ UNCHANGED <<offer, cache, accepted>>

Next == Start \/ Fail \/ Complete \/ NewChain
Spec == Init /\ [][Next]_vars

\* SG-9: whatever attempt of whatever chain is accepted, Pi = Sel(full offer, B's offer then)
NoDowngrade == \A x \in accepted : x[1] = Sel(OA, x[2])
\* E-3(i) witnesses (TLC must report them VIOLATED in the base)
NotAcceptedAfterFailure == ~(accepted # {} /\ attempt >= 2)
NotAccepted == accepted = {}
=============================================================================
