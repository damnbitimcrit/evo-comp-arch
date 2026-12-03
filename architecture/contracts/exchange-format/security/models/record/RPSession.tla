----------------------------- MODULE RPSession -----------------------------
(***************************************************************************)
(* eca.xf Profile R, session mode: BOUNDED SYMBOLIC CHECK (not a proof).   *)
(*                                                                         *)
(* A Dolev-Yao model of the Profile R session: a Noise XX handshake whose  *)
(* payloads carry the complete eca.xf negotiation, per-direction record    *)
(* keys, per-record AEAD with implicit sequence numbers, an authenticated  *)
(* END with a count, key update, suite agility with a stateless retry.     *)
(* The mapping to bytes and code is in profile-record.md section 9 (E-4).  *)
(*                                                                         *)
(* Attacker (AM-1 + AM-3): it is the network. Every honest message goes to *)
(* the sets in `net`; the attacker can deliver any of them to any run, any *)
(* number of times, in any order, and can drop anything. It can also send  *)
(* any message it can construct: knowledge is the set of terms derivable   *)
(* from what it saw plus its own secrets (identity E, ephemeral eE) plus   *)
(* revealed keys (AM-4a). Derivation is intensional:                       *)
(*   - every public value (public keys, offers, ids, suites) is known;     *)
(*   - DH(x, Y) is derivable iff x or y is in AttPriv (DHD);               *)
(*   - a key is derivable iff its suite is broken or all its DH inputs     *)
(*     are derivable (Der);                                                *)
(*   - an AEAD term is constructible iff its key is derivable; otherwise   *)
(*     the attacker can only replay terms honest parties produced;         *)
(*   - an AEAD payload is learned iff the record mode is integrity-only    *)
(*     or the key is derivable (secrecy, SG-13).                           *)
(* Attacker-chosen plaintext fields range over the finite universes P1U,   *)
(* P2U, PUSet, AttCont (stated bounds). Messages are typed records         *)
(* (no type confusion; see E-4 for why canonical TLV makes this sound).    *)
(*                                                                         *)
(* Scope selects runs and record counts; Mut selects one weakening (a      *)
(* mutant); Mut = "none" is the profile as specified.                      *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets, Sequences, TLC

CONSTANTS Scope, Mut

\* ------------------------------------------------------------- universe --
Hon    == {"A", "B"}
Prin   == {"A", "B", "E"}
Suites == {"S1", "S2"}             \* S1 preferred to S2
Vers   == {"V2", "V3"}             \* V3 preferred to V2 (eca.xf draft.2/3)
NE(S)  == (SUBSET S) \ {{}}
FullO  == [v |-> Vers, s |-> Suites]
HsScopes == {"hs1", "hsR", "hs2", "hs3", "hsE", "hsX", "brk", "brk2", "kci", "kciR"}

Broken == IF Scope \in {"brk", "brk2"} THEN {"S2"} ELSE {}

BestS(S) == IF "S1" \in S THEN "S1" ELSE "S2"
BestV(S) == IF "V3" \in S THEN "V3" ELSE "V2"
\* The deterministic selection function Sel, per dimension.
SelS(oi, orr) == IF oi.s \cap orr.s = {} THEN "none" ELSE BestS(oi.s \cap orr.s)
SelV(oi, orr) == IF oi.v \cap orr.v = {} THEN "none" ELSE BestV(oi.v \cap orr.v)

\* ----------------------------------------------------------------- runs --
IR(o, p, of) == [o |-> o, ro |-> "I", pe |-> p, of |-> of]
RR(o, of)    == [o |-> o, ro |-> "R", pe |-> "-", of |-> of]
OS2 == [v |-> Vers, s |-> {"S2"}]
OV3 == [v |-> {"V3"}, s |-> {"S1"}]
OS1 == [v |-> Vers, s |-> {"S1"}]

Tab ==
  CASE Scope = "hs1"   -> ("r1" :> IR("A","B",FullO) @@ "r2" :> RR("B",FullO))
    [] Scope = "hsR"   -> ("r1" :> IR("A","B",FullO) @@ "r2" :> RR("B",OS2) @@ "r3" :> RR("B",OS2))
    [] Scope = "hs2"   -> ("r1" :> IR("A","B",FullO) @@ "r2" :> RR("B",FullO) @@ "r3" :> RR("B",FullO))
    [] Scope = "hs3"   -> ("r1" :> IR("A","B",FullO) @@ "r2" :> RR("B",FullO) @@ "r3" :> IR("A","B",FullO))
    [] Scope = "hsE"   -> ("r1" :> IR("A","E",OV3) @@ "r2" :> RR("B",FullO))
    [] Scope = "hsX"   -> ("r1" :> IR("A","B",FullO) @@ "r2" :> RR("B",FullO)
                           @@ "r3" :> IR("B","A",FullO) @@ "r4" :> RR("A",FullO))
    [] Scope = "brk"   -> ("r1" :> IR("A","B",OS1) @@ "r2" :> RR("B",FullO))
    [] Scope = "brk2"  -> ("r1" :> IR("A","B",FullO) @@ "r2" :> RR("B",FullO))
    [] Scope = "rec1"  -> ("r1" :> IR("A","B",FullO) @@ "r2" :> RR("B",FullO))
    [] Scope = "recku" -> ("r1" :> IR("A","B",FullO) @@ "r2" :> RR("B",FullO))
    [] Scope = "rec2"  -> ("r1" :> IR("A","B",FullO) @@ "r2" :> RR("B",FullO)
                           @@ "r3" :> IR("A","B",FullO) @@ "r4" :> RR("B",FullO))
    [] Scope = "self"  -> ("r1" :> IR("A","A",FullO) @@ "r2" :> RR("A",FullO))
    [] Scope = "conf"  -> ("r1" :> IR("A","B",FullO) @@ "r2" :> RR("B",FullO))
    [] Scope = "kci"   -> ("r1" :> IR("A","B",FullO) @@ "r2" :> RR("B",FullO))
    [] Scope = "kciR"  -> ("r1" :> IR("A","B",FullO) @@ "r2" :> RR("B",FullO))
Runs   == DOMAIN Tab
MaxAtt == IF Scope \in {"hs1", "hsR", "brk", "brk2"} THEN 2 ELSE 1
NData  == CASE Scope = "rec1" -> 3 [] Scope = "recku" -> 2
            [] Scope \in {"rec2", "self", "conf"} -> 1 [] OTHER -> 0
HasRec == NData > 0
Mode   == IF Scope = "conf" /\ Mut # "M13a" THEN "enc" ELSE "auth"

\* ------------------------------------------------------- record contents --
Cnt(k, o, i, n, s) == [k |-> k, o |-> o, i |-> i, n |-> n, s |-> s]
NoC     == Cnt("-", "-", 0, 0, FALSE)
D(x, j) == Cnt("d", x, j, 0, Scope = "conf" /\ x = "r1" /\ j = 0)
KU(x)   == Cnt("ku", x, 0, 0, FALSE)
\* An unknown safe-to-ignore control record of a later rp1.x sender (profile-record.md 6.3).
XS(x)   == Cnt("xs", x, 0, 0, FALSE)
END(x)  == Cnt("end", x, 0, NData, FALSE)
MARK(x, n) == Cnt("mark", x, 0, n, FALSE)
SendSeq(x) == IF Scope = "recku" THEN <<D(x,0), KU(x), XS(x), D(x,1), MARK(x, 2), END(x)>>
              ELSE [p \in 1..(NData + 1) |-> IF p <= NData THEN D(x, p - 1) ELSE END(x)]
DataOf(s) == SelectSeq(s, LAMBDA c : c.k = "d")
CF    == {"k", "o", "i", "n", "s"}
CAuth == IF Mut = "MR1" THEN CF \ {"k"} ELSE CF        \* MR1: inner type unauthenticated
AttCont == {Cnt("d", "E", 0, 0, FALSE)} \cup {Cnt("end", "E", 0, nn, FALSE) : nn \in 0..NData}

\* ---------------------------------------------------------- key material --
St(p)    == <<"s", p>>
Eph(r, k) == <<"e", r, k>>
AttEph   == <<"e", "E", 1>>
NoEph    == <<"e", "-", 0>>
NoSt     == <<"s", "-">>

VARIABLES run, net, rev, ev
vars == <<run, net, rev, ev>>

AttPriv  == {St("E"), AttEph} \cup rev
DHD(dd)  == dd \cap AttPriv # {}
Der(key) == key.g \in Broken \/ \A dd \in key.d : DHD(dd)

KeyR(u, g, d, dir, gen) == [u |-> u, g |-> IF Mut = "M8bs" THEN "-" ELSE g, d |-> d, dir |-> dir, gen |-> gen]
\* Noise XX: msg2 keys from ee, es; msg3 adds se; Split() keys from all three.
\* M6a: nothing depends on the responder's ephemeral; M6b: nothing on the initiator's.
\* MKCI: message 2 authenticated by static-static DH (ss) instead of es; MKCIR: message 3
\* authenticated by ss instead of se (KCI-vulnerable on the responder side).
DH2(eI, eR, sR, sIc) == CASE Mut = "M6a" -> {{eI, sR}}
                          [] Mut = "M6b" -> {{sIc, sR}}
                          [] Mut = "MKCI" -> {{eI, eR}, {sIc, sR}}
                          [] OTHER       -> {{eI, eR}, {eI, sR}}
DH3(eI, eR, sR, sI) == CASE Mut = "M6a" -> {{eI, sR}, {sI, sR}}
                         [] Mut = "M6b" -> {{sI, sR}, {sI, eR}}
                         [] Mut = "MKCI" -> {{eI, eR}, {sI, sR}, {sI, eR}}
                         [] Mut = "MKCIR" -> {{eI, eR}, {eI, sR}, {sI, sR}}
                         [] OTHER       -> {{eI, eR}, {eI, sR}, {sI, eR}}
DHT(eI, eR, sR, sI) == IF Mut = "M13b" THEN {{sI, sR}} ELSE DH3(eI, eR, sR, sI)
K2(g, eI, eR, sR, sIc) == KeyR("k2", g, DH2(eI, eR, sR, sIc), "-", 0)
K3(g, eI, eR, sR, sI)  == KeyR("k3", g, DH3(eI, eR, sR, sI), "-", 0)
\* Record keys: HKDF-Expand of Split() outputs with a direction label (M7a: one key, no label);
\* gen counts key updates (REKEY is a one-way function of the key: same derivability).
TK(g, eI, eR, sR, sI, dir, gen) ==
  KeyR("tk", g, DHT(eI, eR, sR, sI), IF Mut = "M7a" THEN "both" ELSE dir, gen)

\* --------------------------------------------------------- transcripts --
F1 == {"v", "s", "id"}
F2 == {"v", "s", "id", "ch", "x"}
Unauth1 == (IF Mut = "M2a" THEN {"v"} ELSE {}) \cup (IF Mut = "M8a" THEN {"s"} ELSE {})
Auth1   == F1 \ Unauth1
Auth2   == F2 \ (Unauth1 \cup (IF Mut = "M1a" THEN {"x"} ELSE {}))
Proj(r, F) == [f \in F |-> r[f]]
PUOf(p2) == [f \in (F2 \ Auth2) \cup {"z"} |-> IF f = "z" THEN "-" ELSE p2[f]]
PUSet == CASE Mut = "M1a" -> {[x |-> xx, z |-> "-"] : xx \in {"none", "x1"}}
           [] Mut = "M2a" -> {[v |-> vv, z |-> "-"] : vv \in NE(Vers)}
           [] Mut = "M8a" -> {[s |-> ss, z |-> "-"] : ss \in NE(Suites)}
           [] OTHER       -> {[z |-> "-"]}
Merge(a, pu) == [f \in F2 |-> IF f \in Auth2 THEN a[f] ELSE pu[f]]

\* The handshake hash h, abstracted as the record of everything mixed into it.
AD2(g, eI, p1, eR, sR) == [g |-> IF Mut = "M8bs" THEN "-" ELSE g, eI |-> IF Mut = "M6b" THEN NoEph ELSE eI,
                           p1 |-> Proj(p1, Auth1),
                           eR |-> IF Mut = "M6a" THEN NoEph ELSE eR, sR |-> sR]
AD3(ad2, p2, sI) == [a |-> ad2, p2 |-> Proj(p2, Auth2), sI |-> sI]
AE(k, ad, m) == [k |-> k, ad |-> ad, m |-> m]

NoP1 == [v |-> {}, s |-> {}, id |-> "-"]
NoCh == [ver |-> "-", suite |-> "-"]
NoP2 == [v |-> {}, s |-> {}, id |-> "-", ch |-> NoCh, x |-> "-"]
NoPi == [ver |-> "-", suite |-> "-", ini |-> "-", res |-> "-", p1 |-> NoP1, p2 |-> NoP2]
NoK  == KeyR("-", "-", {}, "-", 0)
NoAE2 == AE(NoK, AD2("-", NoEph, NoP1, NoEph, NoSt), Proj(NoP2, Auth2))

\* Attacker universes (bounds). Handshake scopes: every offer and identity;
\* record scopes: honest offers with any claimed identity.
P1U == IF Scope \in HsScopes THEN [v : NE(Vers), s : NE(Suites), id : Prin]
       ELSE {[v |-> Vers, s |-> Suites, id |-> p] : p \in Prin}
P2U == IF Scope \in HsScopes
       THEN [v : NE(Vers), s : NE(Suites), id : Prin, ch : [ver : Vers, suite : Suites], x : {"none", "x1"}]
       ELSE {[v |-> Vers, s |-> Suites, id |-> p, ch |-> [ver |-> "V3", suite |-> "S1"], x |-> "none"] : p \in Prin}

\* --------------------------------------------------------------- events --
Ev(ty, r, a, b, ro, pi, sid, d, j, m, n) ==
  [ty |-> ty, r |-> r, a |-> a, b |-> b, ro |-> ro, pi |-> pi, sid |-> sid, d |-> d, j |-> j, m |-> m, n |-> n]
Sid(eI, eR) == CASE Mut = "M6a" -> <<eI, NoEph>> [] Mut = "M6b" -> <<NoEph, eR>> [] OTHER -> <<eI, eR>>
SndDir(x) == IF Tab[x].ro = "I" THEN "IR" ELSE "RI"
RcvDir(x) == IF Tab[x].ro = "I" THEN "RI" ELSE "IR"
Peer(x)   == IF Tab[x].ro = "I" THEN run[x].pi.res ELSE run[x].pi.ini

Init0 == [st |-> "idle", att |-> 0, e |-> NoEph, g |-> "-", o1 |-> [v |-> {}, s |-> {}],
          p1 |-> NoP1, p2 |-> NoP2, re |-> NoEph, rs |-> NoSt, pi |-> NoPi,
          sid |-> <<NoEph, NoEph>>, c2 |-> NoAE2, sn |-> <<>>, dl |-> <<>>,
          pos |-> 0, rgen |-> 0, sgen |-> 0, cmp |-> FALSE]

Init == /\ run = [r \in Runs |-> Init0]
        /\ net = [m1 |-> {}, m2 |-> {}, m3 |-> {}, rec |-> {}]
        /\ rev = CASE Scope = "kci"  -> {St("A")}      \* kci: A's own key compromised
                  [] Scope = "kciR" -> {St("B")}      \* kciR: B's own key compromised
                  [] OTHER          -> {}
        /\ ev  = {}

\* ------------------------------------------------------------- handshake --
\* Initiator sends RP_HS1: suite guess (its preferred suite), e, payload HELLO_I.
IStart(x) ==
  /\ Tab[x].ro = "I" /\ run[x].st = "idle"
  /\ LET o == Tab[x].of
         m == [g |-> BestS(o.s), eI |-> Eph(x, 1), p1 |-> [v |-> o.v, s |-> o.s, id |-> Tab[x].o]]
     IN /\ run' = [run EXCEPT ![x].st = "w2", ![x].att = 1, ![x].e = Eph(x, 1),
                              ![x].g = m.g, ![x].o1 = o, ![x].p1 = m.p1]
        /\ net' = [net EXCEPT !.m1 = @ \cup {m}]
  /\ UNCHANGED <<rev, ev>>

M1Cands == {[g |-> g, eI |-> e, p1 |-> p] :
              g \in Suites, e \in {m.eI : m \in net.m1} \cup {AttEph}, p \in P1U}

\* Responder (stateless across attempts): Sel; RETRY if the guess is not Sel's suite;
\* otherwise Running and RP_HS2 (e, ee, s, es, payload HELLO_R + SELECT_R).
RRecvM1(y) ==
  /\ Tab[y].ro = "R" /\ run[y].st = "idle"
  /\ \E m \in M1Cands :
       LET o  == Tab[y].of
           me == Tab[y].o
           cv == SelV(m.p1, o)
           cs == SelS(m.p1, o)
       IN \/ /\ (cv = "none" \/ cs = "none")
             /\ run' = [run EXCEPT ![y].st = "abort"]
             /\ UNCHANGED <<net, rev, ev>>
          \/ /\ cv # "none" /\ cs # "none" /\ cs # m.g
             /\ run' = [run EXCEPT ![y].st = "done"]      \* sent RP_RETRY(cs): unauthenticated
             /\ UNCHANGED <<net, rev, ev>>
          \/ /\ cv # "none" /\ cs # "none" /\ cs = m.g
             /\ LET eR  == Eph(y, 1)
                    sR  == St(me)
                    sIc == St(m.p1.id)
                    p2  == [v |-> o.v, s |-> o.s, id |-> me, ch |-> [ver |-> cv, suite |-> cs], x |-> "none"]
                    ad2 == AD2(m.g, m.eI, m.p1, eR, sR)
                    c   == AE(K2(m.g, m.eI, eR, sR, sIc), ad2, Proj(p2, Auth2))
                    pi  == [ver |-> cv, suite |-> cs, ini |-> m.p1.id, res |-> me, p1 |-> m.p1, p2 |-> p2]
                    sid == Sid(m.eI, eR)
                IN /\ run' = [run EXCEPT ![y].st = "w3", ![y].e = eR, ![y].g = m.g, ![y].p1 = m.p1,
                                         ![y].p2 = p2, ![y].re = m.eI, ![y].rs = sIc, ![y].pi = pi,
                                         ![y].sid = sid, ![y].c2 = c]
                   /\ net' = [net EXCEPT !.m2 = @ \cup {[eR |-> eR, sR |-> sR, pu |-> PUOf(p2), c |-> c]}]
                   /\ ev' = ev \cup {Ev("Running", y, me, m.p1.id, "R", pi, sid, "-", 0, NoC, 0)}
                   /\ UNCHANGED rev

\* Initiator receives RP_HS2, checks identity and Sel, then Accept, Running, RP_HS3.
IRecvM2(x) ==
  /\ Tab[x].ro = "I" /\ run[x].st = "w2"
  /\ LET r  == run[x]
         me == Tab[x].o
         sI == St(me)
     IN \E eR \in {m.eR : m \in net.m2} \cup {AttEph}, sR \in {St(p) : p \in Prin} :
        LET key   == K2(r.g, r.e, eR, sR, sI)
            ad    == AD2(r.g, r.e, r.p1, eR, sR)
            Terms == {mm.c : mm \in {m \in net.m2 : m.c.k = key /\ m.c.ad = ad}}
                     \cup (IF Der(key) THEN {AE(key, ad, Proj(p, Auth2)) : p \in P2U} ELSE {})
        IN \E c \in Terms, pu \in PUSet :
           LET p2 == Merge(c.m, pu) IN
           /\ p2.id = Tab[x].pe                      \* the peer it intended
           /\ (Mut = "M1bI" \/ sR = St(p2.id))       \* static key pinned for that id (M1bI: not checked)
           /\ (Mut = "M8bs" \/ p2.ch.suite = r.g)    \* the suite in use is the one chosen
           /\ (Mut = "M2b" \/ (p2.ch.ver = SelV(r.o1, p2) /\ p2.ch.suite = SelS(r.o1, p2)))
           /\ LET pi  == [ver |-> p2.ch.ver, suite |-> r.g, ini |-> me, res |-> p2.id, p1 |-> r.p1, p2 |-> p2]
                  sid == Sid(r.e, eR)
                  c3  == IF Mut = "M7c" THEN c
                         ELSE AE(K3(r.g, r.e, eR, sR, sI), AD3(ad, p2, sI), Proj(p2, Auth2))
              IN /\ run' = [run EXCEPT ![x].st = "acc", ![x].p2 = p2, ![x].re = eR, ![x].rs = sR,
                                       ![x].pi = pi, ![x].sid = sid]
                 /\ net' = [net EXCEPT !.m3 = @ \cup {[sI |-> sI, c |-> c3]}]
                 /\ ev' = ev \cup {Ev("Accept", x, me, p2.id, "I", pi, sid, "-", 0, NoC, 0),
                                   Ev("Running", x, me, p2.id, "I", pi, sid, "-", 0, NoC, 0)}
  /\ UNCHANGED rev

\* RP_RETRY is unauthenticated and advisory: it only changes the guess. The full offer
\* is sent again (M9: the retried offer is reduced to the suggested suite).
IRecvRetry(x) ==
  /\ Tab[x].ro = "I" /\ run[x].st = "w2" /\ run[x].att < MaxAtt
  /\ \E s \in Suites :
       /\ s \in Tab[x].of.s /\ s # run[x].g
       /\ LET k  == run[x].att + 1
              o  == Tab[x].of
              o1 == IF Mut = "M9" THEN [v |-> o.v, s |-> {s}] ELSE o
              m  == [g |-> s, eI |-> Eph(x, k), p1 |-> [v |-> o1.v, s |-> o1.s, id |-> Tab[x].o]]
          IN /\ run' = [run EXCEPT ![x].att = k, ![x].e = Eph(x, k), ![x].g = s, ![x].o1 = o1, ![x].p1 = m.p1]
             /\ net' = [net EXCEPT !.m1 = @ \cup {m}]
  /\ UNCHANGED <<rev, ev>>

\* Responder receives RP_HS3 (s, se, payload SELECT_I): checks it and the identity; Accept.
RRecvM3(y) ==
  /\ Tab[y].ro = "R" /\ run[y].st = "w3"
  /\ LET r == run[y] IN
     \E sI \in {St(p) : p \in Prin} :
       LET sR  == St(Tab[y].o)
           key == K3(r.g, r.re, r.e, sR, sI)
           ad3 == AD3(r.c2.ad, r.p2, sI)
           ok  == IF Mut = "M7c"
                  THEN \E c \in {m.c : m \in net.m2} \cup {m.c : m \in net.m3} : c = r.c2
                  ELSE \/ \E m \in net.m3 : m.c.k = key /\ m.c.ad = ad3 /\ m.c.m = Proj(r.p2, Auth2)
                       \/ Der(key)
       IN /\ ok
          /\ (Mut = "M1b" \/ sI = St(r.p1.id))
          /\ run' = [run EXCEPT ![y].st = "acc", ![y].rs = sI]
          /\ ev' = ev \cup {Ev("Accept", y, Tab[y].o, r.p1.id, "R", r.pi, r.sid, "-", 0, NoC, 0)}
  /\ UNCHANGED <<net, rev>>

\* MP1: the profile is chosen after a failure instead of from configuration. On an
\* unauthenticated failure (a forged RP_ABORT or E_VERSION, or a dropped message: the
\* attacker can always cause one) the initiator falls back to another profile, here one
\* whose peer authentication the attacker can complete: an unprotected session, or
\* draft.2's AUTH over the HELLOs only (RS-1, RS-3). In the profile this action does not
\* exist: the profile and its version are local configuration (profile-record.md 5.8).
IFallback(x) ==
  /\ Mut = "MP1" /\ Tab[x].ro = "I" /\ run[x].st = "w2"
  /\ LET pe  == Tab[x].pe
         pi  == [ver |-> "V2", suite |-> "P0", ini |-> Tab[x].o, res |-> pe, p1 |-> run[x].p1, p2 |-> NoP2]
         sid == <<Eph(x, 9), AttEph>>
     IN /\ run' = [run EXCEPT ![x].st = "acc", ![x].pi = pi, ![x].sid = sid]
        /\ ev' = ev \cup {Ev("Accept", x, Tab[x].o, pe, "I", pi, sid, "-", 0, NoC, 0)}
  /\ UNCHANGED <<net, rev>>

\* M7b: the stream kind is read from the bytes (HELLO role=file) and an unprotected
\* stream is delivered to a session endpoint. In the profile the kind is local (AP-11),
\* so this action does not exist.
InjectFile(y) ==
  /\ Mut = "M7b" /\ Tab[y].ro = "R" /\ run[y].st = "idle"
  /\ run' = [run EXCEPT ![y].st = "file", ![y].dl = <<Cnt("d", "E", 0, 0, FALSE)>>]
  /\ ev' = ev \cup {Ev("Deliver", y, Tab[y].o, "E", "R", NoPi, <<NoEph, NoEph>>, "IR", 0, Cnt("d", "E", 0, 0, FALSE), 0)}
  /\ UNCHANGED <<net, rev>>

\* -------------------------------------------------------------- records --
TKOf(x, dir, gen) ==
  LET r == run[x] IN
  IF Tab[x].ro = "I" THEN TK(r.g, r.e, r.re, r.rs, St(Tab[x].o), dir, gen)
  ELSE TK(r.g, r.re, r.e, St(Tab[x].o), r.rs, dir, gen)

SendRec(x) ==
  /\ HasRec /\ run[x].st = "acc"
  /\ Len(run[x].sn) < Len(SendSeq(x))
  /\ LET r   == run[x]
         p   == Len(r.sn)
         m   == SendSeq(x)[p + 1]
         c   == AE(TKOf(x, SndDir(x), r.sgen), p, Proj(m, CAuth))
         nd  == Len(DataOf(r.sn))
     IN /\ net' = [net EXCEPT !.rec = @ \cup {[kd |-> m.k, c |-> c]}]
        /\ run' = [run EXCEPT ![x].sn = Append(@, m), ![x].sgen = IF m.k = "ku" THEN @ + 1 ELSE @]
        /\ ev' = ev \cup (CASE m.k = "d"   -> {Ev("Send", x, Tab[x].o, Peer(x), Tab[x].ro, r.pi, r.sid, SndDir(x), nd, m, 0)}
                            [] m.k = "end" -> {Ev("SendEnd", x, Tab[x].o, Peer(x), Tab[x].ro, r.pi, r.sid, SndDir(x), 0, NoC, m.n)}
                            [] m.k = "mark" -> {Ev("Mark", x, Tab[x].o, Peer(x), Tab[x].ro, r.pi, r.sid, SndDir(x), 0, NoC, m.n)}
                            [] OTHER       -> {})
  /\ UNCHANGED rev

RecCands(y) ==
  LET r   == run[y]
      key == TKOf(y, RcvDir(y), r.rgen)
      H   == IF Mut = "M3" THEN net.rec ELSE {m \in net.rec : m.c.k = key}
      C   == IF Der(key) \/ Mut = "M3"
             THEN {[kd |-> cc.k, c |-> AE(key, r.pos, Proj(cc, CAuth))] : cc \in AttCont} ELSE {}
      F   == IF Mut = "MR1" THEN {[m EXCEPT !.kd = kk] : m \in H, kk \in {"d", "ku", "mark", "end"}} ELSE {}
  IN H \cup C \cup F

\* Bound: a receiver processes at most Len(SendSeq) record positions per direction
\* (what an honest sender sends), also when the peer is the attacker.
RecvRec(y) ==
  /\ HasRec /\ run[y].st = "acc" /\ ~run[y].cmp
  /\ run[y].pos < Len(SendSeq(y))
  /\ LET r == run[y] IN
     \E msg \in RecCands(y) :
       /\ CASE Mut = "M4a" -> TRUE                  \* sequence number not authenticated
            [] Mut = "M4b" -> msg.c.ad >= r.pos     \* gaps accepted
            [] OTHER       -> msg.c.ad = r.pos      \* implicit nonce = expected position
       /\ LET cnt == [f \in CF |-> IF f \in CAuth THEN msg.c.m[f] ELSE msg.kd]
              np  == IF Mut = "M4b" THEN msg.c.ad + 1 ELSE r.pos + 1
          IN CASE cnt.k = "d" ->
                    /\ run' = [run EXCEPT ![y].dl = Append(@, cnt), ![y].pos = np]
                    /\ ev' = ev \cup {Ev("Deliver", y, Tab[y].o, Peer(y), Tab[y].ro, r.pi, r.sid, RcvDir(y), Len(r.dl), cnt, 0)}
               [] cnt.k = "ku" ->
                    /\ run' = [run EXCEPT ![y].rgen = @ + 1, ![y].pos = np]
                    /\ UNCHANGED ev
               [] cnt.k = "xs" ->                   \* unknown safe-to-ignore control record:
                    IF Mut = "MR2"                     \* skipped, never delivered (MR2: delivered)
                    THEN /\ run' = [run EXCEPT ![y].dl = Append(@, cnt), ![y].pos = np]
                         /\ ev' = ev \cup {Ev("Deliver", y, Tab[y].o, Peer(y), Tab[y].ro, r.pi, r.sid, RcvDir(y), Len(r.dl), cnt, 0)}
                    ELSE /\ run' = [run EXCEPT ![y].pos = np]
                         /\ UNCHANGED ev
               [] cnt.k = "mark" ->                 \* checkpoint: count must equal delivered
                    IF cnt.n = Len(r.dl)
                    THEN /\ run' = [run EXCEPT ![y].pos = np]
                         /\ ev' = ev \cup {Ev("Checkpoint", y, Tab[y].o, Peer(y), Tab[y].ro, r.pi, r.sid, RcvDir(y), 0, NoC, cnt.n)}
                    ELSE /\ run' = [run EXCEPT ![y].st = "abort"]
                         /\ UNCHANGED ev
               [] OTHER ->                          \* END: count must equal delivered
                    IF cnt.n = Len(r.dl)
                    THEN /\ run' = [run EXCEPT ![y].cmp = TRUE, ![y].pos = np]
                         /\ ev' = ev \cup {Ev("Complete", y, Tab[y].o, Peer(y), Tab[y].ro, r.pi, r.sid, RcvDir(y), 0, NoC, cnt.n)}
                    ELSE /\ run' = [run EXCEPT ![y].st = "abort"]
                         /\ UNCHANGED ev
  /\ UNCHANGED <<net, rev>>

\* The attacker closes the transport. M5: a close is taken as the end of the stream.
Close(y) ==
  /\ HasRec /\ run[y].st = "acc" /\ ~run[y].cmp
  /\ IF Mut = "M5"
     THEN /\ run' = [run EXCEPT ![y].cmp = TRUE]
          /\ ev' = ev \cup {Ev("Complete", y, Tab[y].o, Peer(y), Tab[y].ro, run[y].pi, run[y].sid, RcvDir(y), 0, NoC, Len(run[y].dl))}
     ELSE /\ run' = [run EXCEPT ![y].st = "closed"]
          /\ UNCHANGED ev
  /\ UNCHANGED <<net, rev>>

\* AM-4a: long-term keys revealed after every session has ended in both directions.
\* Ephemerals and session keys are erased (A-4) and never revealed.
Reveal ==
  /\ Scope = "conf" /\ rev = {}
  /\ \A r \in Runs : run[r].st = "acc" /\ run[r].cmp /\ Len(run[r].sn) = Len(SendSeq(r))
  /\ rev' = {St("A"), St("B")}
  /\ UNCHANGED <<run, net, ev>>

Next == \/ \E r \in Runs : \/ IStart(r) \/ RRecvM1(r) \/ IRecvM2(r) \/ IRecvRetry(r)
                           \/ RRecvM3(r) \/ InjectFile(r) \/ IFallback(r)
                           \/ SendRec(r) \/ RecvRec(r) \/ Close(r)
        \/ Reveal

Spec == Init /\ [][Next]_vars

\* ============================================================ properties ==
HonEv(e)  == e.a \in Hon /\ e.b \in Hon
Unbr(e)   == Tab[e.r].of.s \cap Broken = {}      \* SG-8(e): own offer has no broken suite
CoRole(ro) == IF ro = "I" THEN "R" ELSE "I"
EphRun(eph) == eph[2]
HonSid(sid) == /\ EphRun(sid[1]) \in Runs /\ EphRun(sid[2]) \in Runs
               /\ \E m \in net.m1 : m.eI = sid[1]
SentOffer(eph) == LET m == CHOOSE mm \in net.m1 : mm.eI = eph IN [v |-> m.p1.v, s |-> m.p1.s]
IsPrefix(a, b) == Len(a) <= Len(b) /\ \A i \in 1..Len(a) : a[i] = b[i]

NAcc(e)  == Cardinality({f \in ev : f.ty = "Accept" /\ f.a = e.a /\ f.b = e.b /\ f.ro = e.ro
                                     /\ f.pi = e.pi /\ f.sid = e.sid})
NRun(e)  == Cardinality({f \in ev : f.ty = "Running" /\ f.a = e.b /\ f.b = e.a /\ f.ro = CoRole(e.ro)
                                     /\ f.pi = e.pi /\ f.sid = e.sid})

\* SG-1 (a)+(b): injective agreement on (peer, roles, Pi incl. the transcript, sid).
SG1  == \A e \in ev : (e.ty = "Accept" /\ HonEv(e) /\ Unbr(e)) => NAcc(e) <= NRun(e)
\* The same without the SG-8(e) condition: expected to FAIL in brk2 (limit L-S10).
SG1u == \A e \in ev : (e.ty = "Accept" /\ HonEv(e)) => NAcc(e) <= NRun(e)
\* SG-2(a): Pi = Sel of the offers as sent, between honest parties.
SG2a == \A e \in ev : (e.ty = "Accept" /\ HonEv(e) /\ Unbr(e) /\ HonSid(e.sid)) =>
          LET oi == SentOffer(e.sid[1]) orr == Tab[EphRun(e.sid[2])].of IN
          e.pi.ver = SelV(oi, orr) /\ e.pi.suite = SelS(oi, orr)
\* SG-8(a): the algorithm part of SG-2(a), reported separately.
SG8a == \A e \in ev : (e.ty = "Accept" /\ HonEv(e) /\ Unbr(e) /\ HonSid(e.sid)) =>
          e.pi.suite = SelS(SentOffer(e.sid[1]), Tab[EphRun(e.sid[2])].of)
\* SG-2(b): local, against any peer: Pi is within the endpoint's own offer/policy.
SG2b == \A e \in ev : e.ty = "Accept" => e.pi.ver \in Tab[e.r].of.v /\ e.pi.suite \in Tab[e.r].of.s
\* SG-6(a): two honest Accepts with the same sid are partner runs.
SG6a == \A e, f \in ev : (e.ty = "Accept" /\ f.ty = "Accept" /\ e.r # f.r /\ HonEv(e) /\ HonEv(f)
                          /\ Unbr(e) /\ Unbr(f) /\ e.sid = f.sid)
                         => (e.ro # f.ro /\ e.a = f.b /\ e.b = f.a)
\* SG-9: Pi = Sel of the initiator's FULL (first-attempt) offer and the responder's offer.
SG9  == \A e \in ev : (e.ty = "Accept" /\ HonEv(e) /\ Unbr(e) /\ HonSid(e.sid)) =>
          LET oi == Tab[EphRun(e.sid[1])].of orr == Tab[EphRun(e.sid[2])].of IN
          e.pi.ver = SelV(oi, orr) /\ e.pi.suite = SelS(oi, orr)
\* SG-3: every Deliver has the receiver's own Accept (SG-7(b)), and, between honest
\* parties, an earlier Send by the peer in the same session, Pi, direction and index.
SG3  == \A e \in ev : e.ty = "Deliver" =>
          /\ \E f \in ev : f.ty = "Accept" /\ f.r = e.r /\ f.pi = e.pi /\ f.sid = e.sid
          /\ (HonEv(e) /\ Unbr(e)) =>
               \E f \in ev : f.ty = "Send" /\ f.a = e.b /\ f.b = e.a /\ f.sid = e.sid /\ f.pi = e.pi
                             /\ f.d = e.d /\ f.j = e.j /\ f.m = e.m
\* SG-4: delivered data is always a prefix of what the partner run sent.
SG4  == \A y \in Runs : (run[y].dl # <<>> /\ run[y].st # "file" /\ Peer(y) \in Hon) =>
          \E x \in Runs : x # y /\ run[x].sid = run[y].sid /\ Tab[x].ro # Tab[y].ro
                          /\ IsPrefix(run[y].dl, DataOf(run[x].sn))
\* SG-5: Complete implies an authenticated SendEnd with that count and delivered = sent.
SG5  == \A e \in ev : (e.ty = "Complete" /\ HonEv(e)) =>
          /\ \E f \in ev : f.ty = "SendEnd" /\ f.a = e.b /\ f.b = e.a /\ f.sid = e.sid /\ f.pi = e.pi
                           /\ f.d = e.d /\ f.n = e.n
          /\ \E x \in Runs : run[x].sid = e.sid /\ Tab[x].ro # Tab[e.r].ro
                             /\ run[e.r].dl = DataOf(run[x].sn) /\ Len(run[e.r].dl) = e.n
\* SG-5 checkpoints: Checkpoint implies an authenticated Mark with that count, and the
\* first n delivered records are the partner's first n sent.
SG5m == \A e \in ev : (e.ty = "Checkpoint" /\ HonEv(e)) =>
          /\ \E f \in ev : f.ty = "Mark" /\ f.a = e.b /\ f.b = e.a /\ f.sid = e.sid /\ f.pi = e.pi
                           /\ f.d = e.d /\ f.n = e.n
          /\ \E x \in Runs : run[x].sid = e.sid /\ Tab[x].ro # Tab[e.r].ro /\ Len(DataOf(run[x].sn)) >= e.n
                             /\ SubSeq(run[e.r].dl, 1, e.n) = SubSeq(DataOf(run[x].sn), 1, e.n)
\* KCI resistance (optional claim): with A's own static key compromised, nobody can
\* make A accept B without B's participation (Noise XX source property 2).
SG1kci == \A e \in ev : (e.ty = "Accept" /\ e.a = "A" /\ e.b = "B") => NAcc(e) <= NRun(e)
\* KCI on the responder side: with B's own static key compromised, nobody can make B, as
\* responder, accept A without A's participation (scope kciR).
SG1kciR == \A e \in ev : (e.ty = "Accept" /\ e.a = "B" /\ e.b = "A" /\ e.ro = "R") => NAcc(e) <= NRun(e)
\* SG-7(a): no record is delivered in a direction other than the one it was sent in
\* (content carries its sending run; same role = reflection, including Selfie).
SG7a == \A e \in ev : (e.ty = "Deliver" /\ e.m.o \in Runs) => Tab[e.m.o].ro # Tab[e.r].ro
\* SG-13(a)/(b): the secret record content is never learned (also after Reveal).
Leak == \E m \in net.rec : m.c.m.s /\ (Mode = "auth" \/ Der(m.c.k))
SG13 == ~Leak

\* --------------------------------------------- non-vacuity witnesses (E-3) --
\* Each W_* is an invariant that must be VIOLATED in the unmutated model: TLC then
\* prints a trace reaching the premise of the guarantees.
W_AccI  == ~(\E e \in ev : e.ty = "Accept" /\ e.ro = "I" /\ HonEv(e))
W_AccR  == ~(\E e \in ev : e.ty = "Accept" /\ e.ro = "R" /\ HonEv(e))
W_AccE  == ~(\E e \in ev : e.ty = "Accept" /\ e.b = "E")
W_Retry == ~(\E e \in ev : e.ty = "Accept" /\ e.ro = "I" /\ HonEv(e) /\ run[e.r].att = 2)
W_Del   == ~(\E e \in ev : e.ty = "Deliver" /\ HonEv(e))
W_Cmp   == ~(\E e \in ev : e.ty = "Complete" /\ HonEv(e))
W_Both  == ~(\A r \in Runs : run[r].cmp)
W_KU    == ~(\E r \in Runs : run[r].rgen > 0 /\ run[r].cmp)
W_Mark  == ~(\E e \in ev : e.ty = "Checkpoint" /\ HonEv(e))
W_Rev   == ~(rev # {} /\ \E m \in net.rec : m.c.m.s)
=============================================================================
