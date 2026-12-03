---------------------------- MODULE TCont ----------------------------
(***************************************************************************)
(* Profile T: one logical eca.xf stream from A to B that outlives a TLS    *)
(* connection.  It continues on new connections, each a new eca.xf        *)
(* session whose HELLO carries CONTINUES{lsid, delivered}.                 *)
(*                                                                         *)
(* BOUNDED SYMBOLIC CHECK over an ideal-channel abstraction of TLS 1.3.   *)
(* Each connection is an authenticated, ordered, integrity-protected FIFO  *)
(* between its two TLS-authenticated endpoints. The ProVerif models        *)
(* tls_*.pv and xf_rec_*.pv check those properties for one connection.     *)
(* The network attacker can, at any time:                                  *)
(*   - cut a connection (TCP reset): records in flight are lost;           *)
(*   - open its own connections to B under its own identity M (AM-3), and  *)
(*     send any record built from its knowledge: the stream id, its own    *)
(*     value, and every value A has sent (A's records are readable: no     *)
(*     integrity property here may rest on secrecy), closed under the      *)
(*     record constructors VRec and EndRec.                                *)
(* It cannot alter A's connections (TLS). One direction (A to B) is        *)
(* modelled; the rules are per direction and symmetric (profile §6.1).     *)
(*                                                                         *)
(* Content. A's logical stream is the fixed sequence Content: two DEFS     *)
(* records defining scales 1 and 2, then a VALUE whose REPR_REF is 0.      *)
(* B's decoder state is a definition table; it resolves a reference        *)
(* against it (an undefined index is refused, E_REF). Each session has    *)
(* its own negotiated version Pi.ver = Sel(A's offer, B's offer); honest   *)
(* B may upgrade its offer between connections (BUpgrade).                 *)
(*                                                                         *)
(* Profile rules modelled (profile-transport.md section 6.1):              *)
(*   C-1  B accepts a continuation only from the stream's original         *)
(*        TLS-authenticated peer, and only for a stream it has not         *)
(*        completed.                                                       *)
(*   C-2  B reports its delivered count d in HELLO_R and, at that moment,  *)
(*        stops delivering from every earlier connection of the stream     *)
(*        (Abandon "hello"). A resumes from d + 1. The continuation's       *)
(*        first content record carries its start index (RESUME), and B     *)
(*        checks it equals its delivered count + 1 (CheckMode "start").    *)
(*        Design alternative: every VALUE carries its index (CheckMode     *)
(*        "record").                                                       *)
(*   C-4  Decoder state (definition tables) belongs to the logical stream  *)
(*        and persists across continuations; a continuation must           *)
(*        negotiate the original Pi.ver, or it is refused.                 *)
(*   C-3  Only END{total} completes the logical stream, once. A            *)
(*        connection end, clean (close_notify) or not, never does.         *)
(* Mutants: MutNoIdCheck (C-1 identity removed); MutContAfterComplete      *)
(* (C-1 completed-stream rule removed); MutResumeOwn (A resumes from its  *)
(* own sent count, a sender fault); CheckMode "none" (no RESUME check);    *)
(* Abandon "accept" (earlier connections stop only at Accept, after        *)
(* HELLO_R) or "none"; MutCloseIsEnd (C-3 removed); MutDefsPerConn (B      *)
(* resets its definition table per connection); MutNoPiCheck (Pi.ver of    *)
(* a continuation not compared).                                           *)
(*                                                                         *)
(* Fix round 2026-12-02: HELLO_R and Accept were one atomic step before,   *)
(* which hid the duplicate delivery that review found when they are       *)
(* split as the profile orders them. Decoder state, Pi per session, the    *)
(* completed-stream rule and the growing attacker knowledge were added.    *)
(***************************************************************************)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS N, MaxConn, MutNoIdCheck, MutResumeOwn, CheckMode, Abandon, MutCloseIsEnd,
          MutDefsPerConn, MutNoPiCheck, MutContAfterComplete

ASSUME N \in 1..3 /\ MaxConn \in 2..4 /\ CheckMode \in {"record", "start", "none"}
       /\ Abandon \in {"hello", "accept", "none"}

\* ---------------- content and decoding ----------------
Def(s) == [k |-> "D", s |-> s, r |-> 0]
Val(r) == [k |-> "V", s |-> 0, r |-> r]
Content == <<Def(1), Def(2), Val(0)>>        \* A's logical stream (first N records)
AVal(i) == <<"a", i>>                         \* A's i-th content record, as an atom
Body(v) == IF v[1] = "a" THEN Content[v[2]] ELSE Val(0)   \* M's own value: a VALUE with REPR_REF 0
IsDef(b) == b.k = "D"
\* the scale A meant for its j-th record (a VALUE): the definition its reference names in
\* A's own logical stream
IntendedScale(j) == LET defs == SelectSeq(SubSeq(Content, 1, j - 1), IsDef)
                    IN IF Content[j].r < Len(defs) THEN defs[Content[j].r + 1].s ELSE 0

OA == {1, 2}                                  \* A's offer of contract versions
Max(S) == CHOOSE v \in S : \A w \in S : w <= v
Sel(oi, orr) == IF oi \cap orr = {} THEN 0 ELSE Max(oi \cap orr)

Conns == 1..MaxConn

VARIABLES conn,      \* conn[k]: owner, state, hello sent, accepted, ack, FIFO to B, started, ver
          aCur,      \* A's current connection (0 = none yet)
          aNext,     \* index of the next record A sends
          aSent,     \* number of records A has ever sent (its own counter)
          aEnd,      \* A has sent END on its current connection
          aEnded,    \* history: A has sent END at least once
          aAck,      \* A has received HELLO_R (with B's count) on its current connection
          bDel,      \* B's delivered sequence for the logical stream
          bTable,    \* B's definition table (decoder state)
          bInterp,   \* the interpretations B made: <<value, scale, version, connection>>
          bCompletes,\* how many times B completed the logical stream
          bOffer,    \* B's current offer of contract versions
          bVerRefused, \* history: B refused a continuation of A for its Pi.ver
          know       \* attacker knowledge (atoms)

vars == <<conn, aCur, aNext, aSent, aEnd, aEnded, aAck, bDel, bTable, bInterp, bCompletes, bOffer, bVerRefused, know>>

\* record constructors; the attacker can apply them to atoms it knows
VRec(i, v) == [kind |-> "V", idx |-> i, val |-> v, total |-> 0]
EndRec(t) == [kind |-> "END", idx |-> 0, val |-> <<"none", 0>>, total |-> t]
AttRecs == {VRec(i, v) : i \in 1..N, v \in {x \in know : x[1] # "lsid"}} \cup {EndRec(t) : t \in 0..N}

bComplete == bCompletes > 0
StreamVer == conn[1].ver                      \* the logical stream's Pi.ver (first session)

Init ==
  /\ conn = [k \in Conns |-> [owner |-> "none", st |-> "none", hello |-> FALSE, acc |-> FALSE, ack |-> 0,
                               q |-> <<>>, started |-> FALSE, ver |-> 0]]
  /\ aCur = 0 /\ aNext = 1 /\ aSent = 0 /\ aEnd = FALSE /\ aEnded = FALSE /\ aAck = FALSE
  /\ bDel = <<>> /\ bTable = <<>> /\ bInterp = {} /\ bCompletes = 0 /\ bOffer = {1} /\ bVerRefused = FALSE
  /\ know = {<<"lsid", 0>>, <<"m", 0>>}  \* the stream id is not secret; <<"m", 0>> is the attacker's own value

Unused(k) == conn[k].st = "none" /\ \A j \in 1..(k-1) : conn[j].st # "none"
Dead(k) == conn[k].st \in {"fin", "cut", "closed", "aborted"}

\* ---------------- A, the stream's writer ----------------
\* A opens the first connection, or a continuation once its current connection is dead.
\* After END, A does not learn whether B completed: if the connection dies, A reconnects
\* and resumes from B's count (the lost-acknowledgement case).
AOpen(k) ==
  /\ Unused(k) /\ (IF aCur = 0 THEN TRUE ELSE Dead(aCur))
  /\ (k = 1) = (aCur = 0)
  /\ (k > 1 => conn[1].hello)               \* a continuation needs an established first session (lsid)
  /\ conn' = [conn EXCEPT ![k].owner = "A", ![k].st = "open"]
  /\ aCur' = k /\ aAck' = FALSE /\ aEnd' = FALSE
  /\ UNCHANGED <<aNext, aSent, bDel, bTable, bInterp, bCompletes, bOffer, know, aEnded, bVerRefused>>

\* A receives HELLO_R with B's delivered count, inside its TLS connection (authenticated)
AGetAck ==
  /\ aCur # 0 /\ conn[aCur].hello /\ ~aAck /\ conn[aCur].st = "open"
  /\ aAck' = TRUE
  /\ aNext' = IF MutResumeOwn THEN aSent + 1 ELSE conn[aCur].ack + 1
  /\ UNCHANGED <<conn, aCur, aSent, aEnd, bDel, bTable, bInterp, bCompletes, bOffer, know, aEnded, bVerRefused>>

ASend ==
  /\ aCur # 0 /\ aAck /\ conn[aCur].st = "open" /\ aNext <= N
  /\ conn' = [conn EXCEPT ![aCur].q = Append(@, VRec(aNext, AVal(aNext)))]
  /\ aNext' = aNext + 1 /\ aSent' = IF aNext > aSent THEN aNext ELSE aSent
  /\ know' = know \cup {AVal(aNext)}
  /\ UNCHANGED <<aCur, aEnd, aAck, bDel, bTable, bInterp, bCompletes, bOffer, aEnded, bVerRefused>>

ASendEnd ==
  /\ aCur # 0 /\ aAck /\ conn[aCur].st = "open" /\ aNext = N + 1 /\ ~aEnd
  /\ conn' = [conn EXCEPT ![aCur].q = Append(@, EndRec(N))]
  /\ aEnd' = TRUE /\ aEnded' = TRUE
  /\ UNCHANGED <<aCur, aNext, aSent, aAck, bDel, bTable, bInterp, bCompletes, bOffer, know, bVerRefused>>

\* A rotates the connection: close_notify before the stream is finished
ARotate ==
  /\ aCur # 0 /\ conn[aCur].st = "open" /\ ~aEnd
  /\ conn' = [conn EXCEPT ![aCur].st = "fin"]
  /\ UNCHANGED <<aCur, aNext, aSent, aEnd, aAck, bDel, bTable, bInterp, bCompletes, bOffer, know, aEnded, bVerRefused>>

\* ---------------- the attacker ----------------
Cut(k) ==
  /\ conn[k].st \in {"open", "fin"}
  /\ conn' = [conn EXCEPT ![k].st = "cut", ![k].q = <<>>]
  /\ UNCHANGED <<aCur, aNext, aSent, aEnd, aAck, bDel, bTable, bInterp, bCompletes, bOffer, know, aEnded, bVerRefused>>

MOpen(k) ==
  /\ Unused(k) /\ k > 1 /\ <<"lsid", 0>> \in know
  /\ conn' = [conn EXCEPT ![k].owner = "M", ![k].st = "open"]
  /\ UNCHANGED <<aCur, aNext, aSent, aEnd, aAck, bDel, bTable, bInterp, bCompletes, bOffer, know, aEnded, bVerRefused>>

MSend(k) ==
  /\ conn[k].owner = "M" /\ conn[k].acc /\ conn[k].st = "open" /\ Len(conn[k].q) < 2
  /\ \E r \in AttRecs : conn' = [conn EXCEPT ![k].q = Append(@, r)]
  /\ UNCHANGED <<aCur, aNext, aSent, aEnd, aAck, bDel, bTable, bInterp, bCompletes, bOffer, know, aEnded, bVerRefused>>

\* ---------------- B, the stream's reader ----------------
\* Honest B may change its offer between connections (a restart with new software)
BUpgrade ==
  /\ bOffer = {1} /\ bOffer' = {1, 2}
  /\ UNCHANGED <<conn, aCur, aNext, aSent, aEnd, aAck, bDel, bTable, bInterp, bCompletes, know, aEnded, bVerRefused>>

Older(k) == {j \in Conns : j < k /\ conn[j].owner = "A" /\ conn[j].st \in {"open", "fin"}}
AbandonOlder(c, k) == [j \in Conns |-> IF j \in Older(k) THEN [c[j] EXCEPT !.st = "aborted", !.q = <<>>]
                                       ELSE c[j]]

\* B receives HELLO_I on k and answers with HELLO_R.  k = 1 starts the stream (A's).  A later
\* session carries CONTINUES{lsid}.  C-1: only from the stream's original TLS peer A, and not
\* for a completed stream.  C-4: its Pi.ver must be the stream's.  C-2: HELLO_R reports B's
\* delivered count, and with Abandon "hello" B stops every earlier connection at that moment.
BHello(k) ==
  /\ conn[k].st = "open" /\ ~conn[k].hello
  /\ IF k = 1 THEN conn[k].owner = "A" ELSE (MutNoIdCheck \/ conn[k].owner = "A")
  /\ LET v == Sel(OA, bOffer)
         verBad == v # StreamVer /\ ~MutNoPiCheck
         refuse == k > 1 /\ (~conn[1].acc \/ (bComplete /\ ~MutContAfterComplete) \/ verBad)
         c1 == IF refuse THEN [conn EXCEPT ![k].st = "aborted", ![k].q = <<>>]
               ELSE [conn EXCEPT ![k].hello = TRUE, ![k].ack = Len(bDel), ![k].ver = v]
     IN /\ conn' = IF ~refuse /\ Abandon = "hello" /\ k > 1 THEN AbandonOlder(c1, k) ELSE c1
        /\ bTable' = IF MutDefsPerConn /\ k > 1 /\ ~refuse THEN <<>> ELSE bTable
        /\ bVerRefused' = (bVerRefused \/ (k > 1 /\ conn[k].owner = "A" /\ conn[1].acc /\ ~bComplete /\ verBad))
  /\ UNCHANGED <<aCur, aNext, aSent, aEnd, aAck, bDel, bInterp, bCompletes, bOffer, know, aEnded>>

\* B accepts the session on k after SELECT_I.  A sends SELECT_I only after HELLO_R; M sends
\* its own whenever it likes.  With Abandon "accept", earlier connections stop only now.
BAccept(k) ==
  /\ conn[k].st = "open" /\ conn[k].hello /\ ~conn[k].acc
  /\ (conn[k].owner = "A" => (aAck \/ aCur # k))
  /\ LET c1 == [conn EXCEPT ![k].acc = TRUE]
     IN conn' = IF Abandon = "accept" /\ k > 1 THEN AbandonOlder(c1, k) ELSE c1
  /\ UNCHANGED <<aCur, aNext, aSent, aEnd, aAck, bDel, bTable, bInterp, bCompletes, bOffer, know, aEnded, bVerRefused>>

\* B decodes a delivered content record: a definition extends the table; a value is
\* interpreted with the definition its reference names, under this session's Pi.ver, or
\* refused (E_REF) if the reference is undefined.  Either way the record is delivered.
Decode(r, k) ==
  LET b == Body(r.val) IN
  IF IsDef(b) THEN /\ bTable' = Append(bTable, b.s) /\ UNCHANGED bInterp
  ELSE IF b.r < Len(bTable)
       THEN /\ bInterp' = bInterp \cup {<<r.val, bTable[b.r + 1], conn[k].ver, k>>} /\ UNCHANGED bTable
       ELSE UNCHANGED <<bTable, bInterp>>

BRecv(k) ==
  /\ conn[k].acc /\ conn[k].st \in {"open", "fin"} /\ conn[k].q # <<>>
  /\ LET r == Head(conn[k].q) IN
     IF r.kind = "V" THEN
        IF CASE CheckMode = "record" -> r.idx = Len(bDel) + 1
             [] CheckMode = "start"  -> (conn[k].started \/ r.idx = Len(bDel) + 1)
             [] CheckMode = "none"   -> TRUE
        THEN /\ bDel' = Append(bDel, r.val)
             /\ conn' = [conn EXCEPT ![k].q = Tail(@), ![k].started = TRUE]
             /\ Decode(r, k)
             /\ UNCHANGED bCompletes
        ELSE /\ conn' = [conn EXCEPT ![k].q = <<>>, ![k].st = "aborted"]   \* refuse, fail closed
             /\ UNCHANGED <<bDel, bTable, bInterp, bCompletes, aEnded, bVerRefused>>
     ELSE \* END{total}: completes only if the total matches what B delivered (C-3); else E_DOMAIN
        IF r.total = Len(bDel)
        THEN /\ conn' = [conn EXCEPT ![k].q = Tail(@)]
             /\ bCompletes' = bCompletes + 1
             /\ UNCHANGED <<bDel, bTable, bInterp, aEnded, bVerRefused>>
        ELSE /\ conn' = [conn EXCEPT ![k].q = <<>>, ![k].st = "aborted"]
             /\ UNCHANGED <<bDel, bTable, bInterp, bCompletes, aEnded, bVerRefused>>
  /\ UNCHANGED <<aCur, aNext, aSent, aEnd, aAck, bOffer, know, aEnded, bVerRefused>>

\* B observes the end of a connection (after the queue drained)
BSeeClose(k) ==
  /\ conn[k].st \in {"fin", "cut"} /\ conn[k].q = <<>> /\ conn[k].acc
  /\ conn' = [conn EXCEPT ![k].st = "closed"]
  /\ bCompletes' = IF MutCloseIsEnd THEN bCompletes + 1 ELSE bCompletes
  /\ UNCHANGED <<aCur, aNext, aSent, aEnd, aAck, bDel, bTable, bInterp, bOffer, know, aEnded, bVerRefused>>

Next ==
  \/ \E k \in Conns : AOpen(k) \/ Cut(k) \/ MOpen(k) \/ MSend(k) \/ BHello(k) \/ BAccept(k)
                      \/ BRecv(k) \/ BSeeClose(k)
  \/ AGetAck \/ ASend \/ ASendEnd \/ ARotate \/ BUpgrade

Spec == Init /\ [][Next]_vars

\* ---------------- properties ----------------
\* SG-3 and SG-4 across connections: B's delivered stream is a prefix of what A sent,
\* in order, with no gap, duplicate or foreign record
Prefix == \A j \in 1..Len(bDel) : bDel[j] = AVal(j)
\* SG-5 across connections: complete only when everything A sent was delivered, and once
CompleteOK == bComplete => (Len(bDel) = N /\ Prefix /\ aEnded)
CompleteOnce == bCompletes <= 1
\* SG-3 for meaning (RS-12(1)) and SG-2(c) across connections: every value of A that B
\* interprets gets the definition A meant and the stream's contract version
MeaningOK == \A x \in bInterp : x[1][1] = "a" => (x[2] = IntendedScale(x[1][2]) /\ x[3] = StreamVer)
Safety == Prefix /\ CompleteOK /\ CompleteOnce /\ MeaningOK

\* E-3(i) non-vacuity witnesses: TLC must report these as VIOLATED in the base
NotCompleteMulti == ~(bComplete /\ Cardinality({k \in Conns : conn[k].owner = "A"}) >= 2)
NotCompleteAfterCut == ~(bComplete /\ \E k \in Conns : conn[k].owner = "A" /\ conn[k].st \in {"cut", "closed"})
NotMOpened == ~(\E k \in Conns : conn[k].owner = "M")
\* A's value interpreted on a continuation, with a definition delivered on an earlier connection
NotInterpretedAcross == ~(\E x \in bInterp : x[1] = AVal(3) /\ x[4] > 1 /\ conn[x[4]].ack >= 1)
\* a continuation of A refused because its Pi.ver differs from the stream's (B upgraded)
NotVerRefused == ~bVerRefused
\* A reconnects after END (lost acknowledgement) and B, having completed, refuses it
NotRefusedAfterComplete == ~(bComplete /\ \E k \in 2..MaxConn : conn[k].owner = "A" /\ conn[k].st = "aborted" /\ ~conn[k].hello /\ aEnded)
=============================================================================
