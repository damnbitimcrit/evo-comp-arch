---------------------------- MODULE TFront ----------------------------
(***************************************************************************)
(* Profile T across a TLS-terminating front end F that holds B's           *)
(* certificate and serves any authenticated client, as load balancers and  *)
(* service-mesh proxies do. F is honest and forwards eca.xf bytes          *)
(* verbatim, but it is not an eca.xf endpoint: it never sends a HELLO of   *)
(* its own. For each client connection it terminates, F opens its own     *)
(* connection to B, under its own identity F.                             *)
(*                                                                         *)
(* BOUNDED SYMBOLIC CHECK over an ideal-channel abstraction of TLS 1.3.   *)
(* Each connection has a unique exporter value (RFC 9846 App. F.1, which  *)
(* the ProVerif model tls_base checks as T-uniq) and authenticated         *)
(* endpoint identities. The attacker chooses where A's connection to "B"   *)
(* lands, at B itself or at F, and schedules everything. It also connects  *)
(* to F under its own identity M (AM-3) and sends any HELLO built from     *)
(* what it knows: the exporter value of its own connection and every       *)
(* public identity. It does not know the exporter value of a connection   *)
(* it is not an endpoint of.                                              *)
(*                                                                         *)
(* Connections: 1 = A to "B" (lands at B or at F); 2 = F to B, carrying   *)
(* what arrives on 1; 3 = M to F; 4 = F to B, carrying what arrives on 3.  *)
(*                                                                         *)
(* Profile T checks on a received HELLO (profile-transport.md 4.2):       *)
(*   CB   BIND.cb equals the receiver's own exporter value;               *)
(*   ID   BIND.self equals the TLS-authenticated peer, and BIND.peer       *)
(*        equals the receiver.                                            *)
(* Mutants: NoCB, NoID, or both.                                          *)
(*                                                                         *)
(* Fix round 2026-12-02: the attacker-as-client-of-F action (MConnect,    *)
(* FUp(3)) and the responder-side property AgreementB were added after   *)
(* review found that the earlier model, without them, let NoCB "hold".     *)
(***************************************************************************)
EXTENDS Naturals, Sequences

CONSTANTS NoCB, NoID

Ids == {"A", "B", "F", "M"}
Conns == {1, 2, 3, 4}
CB(c) == c                              \* the exporter value of connection c (unique per connection)
MKnowsCB == {3}                          \* M is an endpoint of connection 3 only
Hello(cb, self, peer) == [cb |-> cb, self |-> self, peer |-> peer]

VARIABLES land,      \* where connection 1 lands: "none", "B", "F"
          mconn,     \* M has opened connection 3
          q,         \* q[c][dir]: FIFO of HELLOs; dir "up" = toward the responder side
          aState,    \* A's initiator state
          bState,    \* bState[c]: B's responder state on connection c (1, 2 or 4)
          events
vars == <<land, mconn, q, aState, bState, events>>

Init == /\ land = "none" /\ mconn = FALSE
        /\ q = [c \in Conns |-> [d \in {"up", "down"} |-> <<>>]]
        /\ aState = "start" /\ bState = [c \in {1, 2, 4} |-> "idle"]
        /\ events = {}

\* A connects to "B"; the attacker decides where the connection lands. A's TLS stack
\* reports the server identity "B" in both cases (F holds B's certificate).
AConnect(where) == /\ land = "none" /\ land' = where
                   /\ q' = [q EXCEPT ![1]["up"] = Append(@, Hello(CB(1), "A", "B"))]
                   /\ aState' = "sent" /\ events' = events \cup {<<"HelloSent", "A", "B">>}
                   /\ UNCHANGED <<mconn, bState>>

\* M connects to F: F authenticates M as M and presents B's certificate. M sends any HELLO
\* it can build.
MConnect == /\ ~mconn /\ mconn' = TRUE
            /\ \E cb \in MKnowsCB, s \in Ids, p \in Ids :
                 q' = [q EXCEPT ![3]["up"] = Append(@, Hello(cb, s, p))]
            /\ UNCHANGED <<land, aState, bState, events>>

\* B's TLS peer on each connection that reaches it
TlsPeerAtB(c) == IF c = 1 THEN "A" ELSE "F"

Accepts(h, mycb, tlspeer, me) ==
  /\ (NoCB \/ h.cb = mycb)
  /\ (NoID \/ (h.self = tlspeer /\ h.peer = me))

\* B handles a HELLO_I on connection c (c = 1 if connection 1 landed at B; 2 or 4 via F)
BRecv(c) == /\ bState[c] = "idle" /\ q[c]["up"] # <<>>
            /\ (c = 1 => land = "B")
            /\ LET h == Head(q[c]["up"]) IN
               IF Accepts(h, CB(c), TlsPeerAtB(c), "B")
               THEN /\ bState' = [bState EXCEPT ![c] = "running"]
                    /\ events' = events \cup {<<"Running", "B", TlsPeerAtB(c)>>}
                    /\ q' = [q EXCEPT ![c]["up"] = Tail(@),
                                      ![c]["down"] = Append(@, Hello(CB(c), "B", TlsPeerAtB(c)))]
               ELSE /\ bState' = [bState EXCEPT ![c] = "refused"] /\ q' = [q EXCEPT ![c]["up"] = Tail(@)]
                    /\ UNCHANGED events
            /\ UNCHANGED <<land, mconn, aState>>

\* F forwards verbatim between a client connection (1 or 3) and its own connection to B (2 or 4)
Up(src) == IF src = 1 THEN 2 ELSE 4
FUp(src) == /\ (src = 1 => land = "F") /\ (src = 3 => mconn)
            /\ q[src]["up"] # <<>>
            /\ q' = [q EXCEPT ![src]["up"] = Tail(@), ![Up(src)]["up"] = Append(@, Head(q[src]["up"]))]
            /\ UNCHANGED <<land, mconn, aState, bState, events>>
FDown(src) == /\ (src = 1 => land = "F") /\ (src = 3 => mconn)
              /\ q[Up(src)]["down"] # <<>>
              /\ q' = [q EXCEPT ![Up(src)]["down"] = Tail(@), ![src]["down"] = Append(@, Head(q[Up(src)]["down"]))]
              /\ UNCHANGED <<land, mconn, aState, bState, events>>

\* A handles HELLO_R on connection 1; A's TLS stack says the server is "B"
ARecv == /\ aState = "sent" /\ q[1]["down"] # <<>>
         /\ LET h == Head(q[1]["down"]) IN
            IF Accepts(h, CB(1), "B", "A")
            THEN /\ aState' = "accepted"
                 /\ events' = events \cup {<<"Accept", "A", "B">>}
            ELSE /\ aState' = "refused" /\ UNCHANGED events
         /\ q' = [q EXCEPT ![1]["down"] = Tail(@)]
         /\ UNCHANGED <<land, mconn, bState>>

Next == \/ AConnect("B") \/ AConnect("F") \/ MConnect
        \/ BRecv(1) \/ BRecv(2) \/ BRecv(4)
        \/ FUp(1) \/ FUp(3) \/ FDown(1) \/ FDown(3) \/ ARecv
Spec == Init /\ [][Next]_vars

\* SG-1, initiator side: if A accepts with B, then B ran with A
AgreementA == (<<"Accept", "A", "B">> \in events) => (<<"Running", "B", "A">> \in events)
\* SG-1, responder side: B runs with an honest peer p only if p sent B a HELLO. F is honest
\* and never sends a HELLO of its own, so B must never run with F.
AgreementB == \A p \in {"A", "F"} : (<<"Running", "B", p>> \in events) => (<<"HelloSent", p, "B">> \in events)
Agreement == AgreementA /\ AgreementB

\* E-3(i) witnesses (TLC must report them VIOLATED in the base)
NotAccepted == <<"Accept", "A", "B">> \notin events
NotFrontRefused == ~(land = "F" /\ (aState = "refused" \/ bState[2] = "refused"))
NotMForwardRefused == bState[4] # "refused"   \* M's HELLO reaches B through F and is refused
=============================================================================
