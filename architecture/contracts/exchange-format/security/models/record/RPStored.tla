----------------------------- MODULE RPStored ------------------------------
(***************************************************************************)
(* eca.xf Profile R, stored-stream mode: BOUNDED SYMBOLIC CHECK.          *)
(*                                                                         *)
(* A writer signs (COSE_Sign1, detached payload) the running hash of its   *)
(* stream at checkpoints and at the seal. The running hash starts from the *)
(* RP_SHDR header, which carries ctx = (writer, audience, ssid, epoch,     *)
(* suite, purpose, stream number). Symbolically the signed payload is the  *)
(* record [h: signed header fields, r: records so far, kind, n]: the hash  *)
(* chain is injective (A-1), so it is represented by its preimage.         *)
(*                                                                         *)
(* Attacker: storage and every relay are the network (AM-1, AM-2). It can  *)
(* present any header and record sequence with any signature it has seen,  *)
(* or one it can make: with its own key (identity E, AM-3), with a key     *)
(* recovered from a broken suite, or with a forging destructor of a broken *)
(* suite. Header fields that are not signed (mutants) range over a finite  *)
(* universe.                                                               *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets, Sequences, TLC

CONSTANTS Scope, Mut

Readers == {"R1", "R2"}
Suites  == {"SS1", "SS2"}
\* A reader is configured, per reading, for a stored stream or for a recording (SG-10(f)).
\* In scope stP, R1 reads both kinds; otherwise readers expect stored streams only.
Purp(rd) == IF Scope = "stP" /\ rd = "R1" THEN {"stored", "recording"} ELSE {"stored"}
\* Broken suite capabilities (section 7.2 of GUARANTEES.md): forging, key recovery.
BrokenF == IF Scope = "stbrk" THEN {"SS2"} ELSE {}
BrokenK == IF Scope = "stbrk" THEN {"SS2"} ELSE {}
Pol(rd) == IF Scope = "stbrk" /\ rd = "R1" THEN Suites ELSE {"SS1"}   \* R1 accepts SS2 in stbrk
Stateful == Scope = "stS"

CtxP(w, aud, ssid, ep, s, no, p) == [w |-> w, aud |-> aud, ssid |-> ssid, ep |-> ep, s |-> s, purp |-> p, no |-> no]
Ctx(w, aud, ssid, ep, s, no) == CtxP(w, aud, ssid, ep, s, no, "stored")
\* The writer's streams: two to R1 in epoch 1 (stream numbers 1, 2), one to R2 in epoch 2,
\* and one stream by the attacker's own identity E (st, stS); in stP a stored stream to R1
\* in epoch 1, one to R2 in epoch 2 and a recording (purpose "recording") to R1; in stbrk
\* one SS1 and one SS2 stream.
WS == CASE Scope \in {"st", "stS"} ->
             << [c |-> Ctx("W", {"R1"}, "x1", 1, "SS1", 1), r |-> <<"a1", "a2">>],
                [c |-> Ctx("W", {"R1"}, "x2", 1, "SS1", 2), r |-> <<"b1", "b2">>],
                [c |-> Ctx("W", {"R2"}, "x3", 2, "SS1", 1), r |-> <<"c1", "c2">>],
                [c |-> Ctx("E", {"R1"}, "xe", 1, "SS1", 1), r |-> <<"e1", "e2">>] >>
          [] Scope = "stP" ->
             << [c |-> Ctx("W", {"R1"}, "x1", 1, "SS1", 1), r |-> <<"a1", "a2">>],
                [c |-> Ctx("W", {"R2"}, "x3", 2, "SS1", 1), r |-> <<"c1", "c2">>],
                [c |-> CtxP("W", {"R1"}, "x5", 1, "SS1", 2, "recording"), r |-> <<"g1", "g2">>] >>
NS == Len(WS)

\* Keys: one per (writer, epoch, suite). M8c: one key per (writer, epoch) for both suites.
\* M10e and M10e-key: one key per (writer, suite) for every epoch.
Key(w, ep, s) == CASE Mut = "M8c" -> <<w, ep, "any">>
                   [] Mut \in {"M10e", "M10e-key"} -> <<w, "anyep", s>>
                   [] OTHER -> <<w, ep, s>>
\* Trust store (owner-pinned): the key and THE suite it is bound to, per writer/epoch/suite.
Bound(w, ep, s) == Key(w, ep, s)

\* Signed header fields; mutants drop one.
HF   == {"w", "aud", "ssid", "ep", "s", "purp", "no"}
HSig == CASE Mut = "M10a" -> HF \ {"aud"}
          [] Mut = "M10b" -> HF \ {"ssid"}
          [] Mut = "M10d" -> HF \ {"purp"}
          [] Mut \in {"M10e", "M10e-sig"} -> HF \ {"ep"}
          [] OTHER        -> HF
HUns == (HF \ HSig) \cup {"z"}
Proj(r, F) == [f \in F |-> r[f]]
\* Values the attacker may put in an unsigned header field.
HUnsU == CASE Mut = "M10a" -> {[aud |-> a, z |-> "-"] : a \in {{"R1"}, {"R2"}}}
           [] Mut = "M10b" -> {[ssid |-> x, z |-> "-"] : x \in {"x1", "x2", "x3"}}
           [] Mut = "M10d" -> {[purp |-> p, z |-> "-"] : p \in {"stored", "recording"}}
           [] Mut \in {"M10e", "M10e-sig"} -> {[ep |-> e, z |-> "-"] : e \in {1, 2}}
           [] OTHER        -> {[z |-> "-"]}
MergeH(sg, un) == [f \in HF |-> IF f \in HSig THEN sg[f] ELSE un[f]]

\* Signature term. M10c: the kind (checkpoint or seal) is not in the signed data.
SigData(c, recs, kind) == [h |-> Proj(c, HSig), r |-> recs, kind |-> IF Mut = "M10c" THEN "-" ELSE kind, n |-> Len(recs)]
Sig(k, alg, d) == [k |-> k, alg |-> alg, d |-> d]

VARIABLES written, net, rkeys, ev
vars == <<written, net, rkeys, ev>>

Init == /\ written = {}
        /\ net = {}                  \* signatures (RP_SSIG) ever stored
        /\ rkeys = {}                \* keys the attacker recovered (broken suite)
        /\ ev = {}

\* pp: the purpose the reader expected. For Read and ReadComplete, dup and phi are ghost
\* fields computed from earlier events (not reader state): dup, this reader already
\* released this record (or verified this seal) of this context; phi, the highest stream
\* number of this writer from which this reader released any record.
Ev(ty, rd, c, i, m, n, rs, dup, phi, pp) ==
  [ty |-> ty, rd |-> rd, c |-> c, i |-> i, m |-> m, n |-> n, rs |-> rs, dup |-> dup, phi |-> phi, pp |-> pp]
Max(S) == IF S = {} THEN 0 ELSE CHOOSE x \in S : \A y \in S : x >= y

\* The writer writes stream k: a checkpoint after the first record, and the seal.
Write(k) ==
  /\ k \notin written
  /\ LET s == WS[k] c == s.c key == Key(c.w, c.ep, c.s)
         cp == Sig(key, c.s, SigData(c, SubSeq(s.r, 1, 1), "cp"))
         sl == Sig(key, c.s, SigData(c, s.r, "seal"))
     IN /\ written' = written \cup {k}
        /\ net' = net \cup {cp, sl}
        /\ rkeys' = rkeys \cup (IF c.s \in BrokenK THEN {key} ELSE {})
        /\ ev' = ev \cup {Ev("Write", "-", c, i, s.r[i], 0, <<>>, FALSE, 0, "-") : i \in 1..Len(s.r)}
                    \cup {Ev("Seal", "-", c, 0, "-", Len(s.r), <<>>, FALSE, 0, "-")}

AttKeys == {Key("E", ep, s) : ep \in {1, 2}, s \in Suites} \cup rkeys
AllKeys == {Key(w, ep, s) : w \in {"W", "E"}, ep \in {1, 2}, s \in Suites}
\* What the attacker can sign itself: a stream containing a record "f" the writer never
\* wrote, under any honest header (bounded universe).
FData == UNION {{SigData(WS[k].c, rr, kd) : rr \in {<<"f">>, <<WS[k].r[1], "f">>}, kd \in {"cp", "seal"}} : k \in 1..NS}
Forged == {Sig(k, a, d) : k \in AttKeys, a \in Suites, d \in FData}
          \cup {Sig(k, a, d) : k \in AllKeys, a \in BrokenF, d \in FData}

\* The state of a stateful reader (SG-10(e), profile-record.md 7.2 step 7), as a function of
\* what the reader has done: every verified signature, checkpoint or seal, records the
\* position reached in (w, ssid) and the stream number. MS2 (the profile before the review
\* fix): only a verified seal records anything, and freshness is tested only at the seal.
Recorded(rd) == {f \in ev : f.rd = rd /\ f.ty = (IF Mut = "MS2" THEN "ReadComplete" ELSE "ReadSeq")}
PosOf(rd, w, x) == Max({f.n : f \in {g \in Recorded(rd) : g.c.w = w /\ g.c.ssid = x}})
HiOf(rd, w)     == Max({f.c.no : f \in {g \in Recorded(rd) : g.c.w = w}})
SealedOf(rd, w, x) == \E f \in ev : f.ty = "ReadComplete" /\ f.rd = rd /\ f.c.w = w /\ f.c.ssid = x
\* Ghost values for the properties, from Read events only.
Released(rd, c, i) == \E f \in ev : f.ty = "Read" /\ f.rd = rd /\ f.c = c /\ f.i = i
PhiOf(rd, w) == Max({f.c.no : f \in {g \in ev : g.ty = "Read" /\ g.rd = rd /\ g.c.w = w}})

\* A reader verifies a presented stream (header, records, signature).
\* Profile: verify with the key the trust store binds to (writer, epoch, header suite),
\* under that suite; the header suite must be in the reader's policy; rd must be in the
\* audience; the purpose must be the one this reading expects (pp). A stateful reader
\* refuses a (w, ssid) whose seal it verified and a stream number below the highest it
\* recorded, and releases only records beyond the position it recorded (resumption).
\* M8b: verify under the algorithm named in the unauthenticated RP_SSIG frame, not the
\* one bound to the key. MS1: no audience check. MS3: no purpose check.
Read(rd) ==
  /\ \E sg \in net \cup Forged, un \in HUnsU, pp \in Purp(rd) :
       LET c    == MergeH(sg.d.h, un)
           recs == sg.d.r
           kind == sg.d.kind
       IN /\ (Mut = "MS3" \/ c.purp = pp)
          /\ c.s \in Pol(rd)
          /\ (Mut = "MS1" \/ rd \in c.aud)
          /\ sg.k = Bound(c.w, c.ep, c.s)
          /\ (Mut = "M8b" \/ sg.alg = c.s)
          /\ sg.d.n = Len(recs)
          /\ LET complete == kind \in {"seal", "-"}
                 stale == SealedOf(rd, c.w, c.ssid) \/ c.no < HiOf(rd, c.w)
                 fresh == ~Stateful \/ ~stale \/ (Mut = "MS2" /\ ~complete)
                 from  == IF Stateful /\ Mut # "MS2" THEN PosOf(rd, c.w, c.ssid) ELSE 0
                 phi   == PhiOf(rd, c.w)
             IN /\ fresh
                /\ ev' = ev \cup {Ev("Read", rd, c, i, recs[i], 0, <<>>, Released(rd, c, i), phi, pp) :
                                    i \in (from + 1)..Len(recs)}
                            \cup {Ev("ReadSeq", rd, c, 0, "-", Len(recs), recs, FALSE, 0, pp)}
                            \cup (IF complete
                                  THEN {Ev("ReadComplete", rd, c, from, "-", Len(recs), recs,
                                           \E f \in ev : f.ty = "ReadComplete" /\ f.rd = rd /\ f.c = c, phi, pp)}
                                  ELSE {})
  /\ UNCHANGED <<written, net, rkeys>>

Next == \/ \E k \in 1..NS : Write(k)
        \/ \E rd \in Readers : Read(rd)
Spec == Init /\ [][Next]_vars

\* ============================================================ properties ==
HonW(e) == e.c.w = "W"
Unbr(e) == Pol(e.rd) \cap (BrokenF \cup BrokenK) = {}
IsPrefix(a, b) == Len(a) <= Len(b) /\ \A i \in 1..Len(a) : a[i] = b[i]
Wrote(c) == {k \in 1..NS : WS[k].c = c /\ k \in written}

\* SG-10(a): origin and integrity, with ctx an argument of both events.
SG10a == \A e \in ev : (e.ty = "Read" /\ HonW(e) /\ Unbr(e)) =>
           \E f \in ev : f.ty = "Write" /\ f.c = e.c /\ f.i = e.i /\ f.m = e.m
\* SG-10(b): what one reading accepts is a prefix of what was written for that ctx.
SG10b == \A e \in ev : (e.ty = "ReadSeq" /\ HonW(e) /\ Unbr(e)) =>
           \E k \in Wrote(e.c) : IsPrefix(e.rs, WS[k].r)
\* SG-10(c): completeness via the seal.
SG10c == \A e \in ev : (e.ty = "ReadComplete" /\ HonW(e) /\ Unbr(e)) =>
           /\ \E f \in ev : f.ty = "Seal" /\ f.c = e.c /\ f.n = e.n
           /\ \E k \in Wrote(e.c) : WS[k].r = e.rs
\* SG-10(d): context binding checked by the reader (local); the purpose is the one this
\* reading expected (SG-10(f): a recording never passes as a stored stream, nor the reverse).
SG10d == \A e \in ev : e.ty = "Read" => (e.rd \in e.c.aud /\ e.c.s \in Pol(e.rd) /\ e.c.purp = e.pp)
\* SG-10(e)(i) at most once and (ii) no rollback, over released records (Read events,
\* checkpoints included) and over verified seals: expected to hold for the stateful
\* reader (scope stS) and to FAIL for the stateless one (scope st: limit L-S2).
SG10e1 == \A e \in ev : (e.ty \in {"Read", "ReadComplete"} /\ HonW(e)) => ~e.dup
SG10e2 == \A e \in ev : (e.ty \in {"Read", "ReadComplete"} /\ HonW(e)) => e.c.no >= e.phi
\* SG-10(a) without the SG-8(e) condition: expected to FAIL in stbrk (limit L-S10).
SG10au == \A e \in ev : (e.ty = "Read" /\ HonW(e)) =>
           \E f \in ev : f.ty = "Write" /\ f.c = e.c /\ f.i = e.i /\ f.m = e.m

\* ------------------------------------------------------------ witnesses --
W_Read  == ~(\E e \in ev : e.ty = "ReadComplete" /\ HonW(e))
W_ReadE == ~(\E e \in ev : e.ty = "ReadComplete" /\ e.c.w = "E")
W_CpOnly == ~(\E e \in ev : e.ty = "ReadSeq" /\ HonW(e) /\ ~(\E f \in ev : f.ty = "ReadComplete" /\ f.c = e.c /\ f.rd = e.rd))
\* A stateful reader resumes: it completes an honest stream whose first records it had
\* already released at a checkpoint in an earlier reading (ReadComplete with i = from > 0).
W_Resume == ~(\E e \in ev : e.ty = "ReadComplete" /\ HonW(e) /\ e.i > 0)
\* A recording is read as a recording.
W_ReadRec == ~(\E e \in ev : e.ty = "ReadComplete" /\ HonW(e) /\ e.c.purp = "recording")
=============================================================================
