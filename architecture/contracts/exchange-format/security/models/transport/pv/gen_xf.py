#!/usr/bin/env python3
"""Generate the ProVerif models of the eca.xf layer of Profile T (certificate mode).

The eca.xf layer runs over an ideal mutually authenticated TLS 1.3 connection. The
functionality gives each connection fresh traffic keys (one per direction) and a
fresh exporter secret, known to the two endpoints only. Its authenticated peer
identities are what the endpoints' TLS stacks report. When the attacker is the
legitimate peer under its own identity hM, it learns the keys. The record layer is
kept concrete: AEAD with the record sequence number as nonce, on the public channel.
So the attacker can drop, cut, reorder, replay and inject records, and the checks
decide what is accepted. tls.pv checks the interface properties that this
functionality assumes, on a concrete simplified TLS 1.3 handshake
(profile-transport.md section 8, E-4).

One generator produces the base model and every mutant, so a mutant differs from
the base only in the lines its flag controls. There are two scopes, so that each
ProVerif run stays within memory:

  hs   negotiation: the honest front end, one VALUE per direction
                                   (SG-1, SG-2(a)(b), SG-3, SG-6, SG-7, SG-8 profile choice, SG-12(a))
  rec  records: three VALUEs and END per direction, connection rotation, commits
                                   (SG-2(c), SG-3, SG-4, SG-5, SG-7(a), SG-12, SG-13(a))

The hs scope also has a PSK flavour (flag PSK_FN): the functionality then tells a TLS
server only that its peer is "the other holder of the PSK", as TLS with an external
pairwise PSK does, and a client's connection can land at either holder's server.

The hs scope sets ProVerif's 'preciseActions'.  Without it, ProVerif answered "cannot be
proved" for hs_mut_cb and hs_mut_cbid and suggested the option itself; with it, both
attacks are reconstructed (profile-transport.md section 18, changelog).  The rec scope
does not set it: every rec answer is already 'true' or 'false', and 'true' is sound
without it.

Usage:  python3 gen_xf.py OUTDIR [variant ...]      (writes OUTDIR/xf_<variant>.pv)
"""
import os
import re
import sys

# the queries of the hs scope that a PSK-flavour model keeps: an engine shares no PSK with
# itself, so a self-session (R-acc-self) does not exist in PSK mode
_PSK_KEEP = ("SG1-I", "SG1-R", "SG2a", "SG2b-ver", "SG2b-req", "SG2b-file", "SG3", "SG3-acc",
             "SG6a", "SG6b", "SG12a", "R-acc-AB", "R-acc-BA", "R-del-IR", "R-del-RI")

# variant name -> (scope, set of flags)
VARIANTS = {
    "hs_base": ("hs", set()),
    "rec_base": ("rec", set()),
    # binding of the eca.xf negotiation to the connection (SG-1, AP-15)
    "hs_mut_cb": ("hs", {"NO_CB_CHECK"}),                   # cb not compared; identity echo still checked
    "hs_mut_idchk": ("hs", {"NO_ID_CHECK"}),                # identity echo not compared; cb still checked
    "hs_mut_cbid": ("hs", {"NO_CB_CHECK", "NO_ID_CHECK"}),  # neither: M1b, unknown key share via a front end
    "hs_mut_idbytes": ("hs", {"ID_FROM_BYTES"}),            # peer identity from HELLO bytes, not from TLS (cb kept)
    "hs_mut_tr_hellos": ("hs", {"TAU_HELLOS_ONLY"}),        # M1a: SELECT_I covers the HELLOs only
    # PSK flavour of the functionality (Selfie setting, RFC 9846 App. F.8)
    "hs_psk_base": ("hs", {"PSK_FN"}, _PSK_KEEP),
    "hs_psk_mut_idchk": ("hs", {"PSK_FN", "NO_ID_CHECK"}, _PSK_KEEP),  # identity echo removed in PSK mode
    # negotiation and local policy (SG-2)
    "hs_mut_nosel": ("hs", {"NO_SEL"}),                     # M2b: initiator does not recompute Sel
    "hs_mut_req": ("hs", {"NO_REQ"}),                       # RS-16: responder's required contract not enforced
    "hs_mut_req_i": ("hs", {"NO_REQ_I"}),                   # RS-16: initiator's required contract not enforced
    "rec_mut_rv": ("rec", {"NO_RV"}),                       # RS-7: record version not checked against Pi
    # records, order, end (SG-3, SG-4, SG-5)
    "rec_mut_seq": ("rec", {"AEAD_NO_SEQ"}),                # M4a: record nonce without sequence number
    "rec_mut_eof": ("rec", {"EOF_IS_END"}),                 # M5: transport close accepted as the end
    "rec_mut_cn": ("rec", {"CN_IS_END"}),                   # M5: close_notify accepted as the eca.xf end
    # session uniqueness (SG-6)
    "hs_mut_sid": ("hs", {"SID_NONCE_I"}),                  # M6a: sid from the initiator's nonce only
    # direction and role (SG-7)
    # M7a: one traffic key for both directions.  Run with the queries up to SG12a only: with all
    # of them, ProVerif needed more memory than the shared host had and was killed (rc -9)
    # after SG3 and SG5 had both been reported false with traces (profile-transport.md 15).
    "rec_mut_dir": ("rec", {"ONE_KEY"}, ("SG2c-v2", "SG2c-v1", "SG3", "SG3-acc", "SG5", "SG12a")),
    "hs_mut_dir_chain": ("hs", {"ONE_KEY"}),                # M7a at the handshake, SELECT chaining kept
    "hs_mut_dir_nochain": ("hs", {"ONE_KEY", "NO_CHAIN"}),  # M7a and draft.2 SELECT_I == SELECT_R (RS-2)
    "hs_mut_kind": ("hs", {"KIND_FROM_BYTES"}),             # M7b: stream kind from HELLO.role (RS-3)
    # algorithm agility (SG-8): profile choice
    "hs_mut_strip": ("hs", {"PROFILE_FROM_BYTES"}),         # STARTTLS-style: profile from unauthenticated bytes
    # failure and commit discipline (SG-12)
    "hs_mut_gate": ("hs", {"COMMIT_BEFORE_ACCEPT"}),        # M12a
    "rec_mut_earlyc": ("rec", {"EARLY_COMPLETE_COMMIT"}),   # M12b
    "rec_mut_crit": ("rec", {"IGNORE_CRITICAL"}),           # M12c, D-formal-28 refinement 2
    "rec_mut_broad": ("rec", {"BROAD_REFUSAL"}),            # M12d
    # confidentiality (SG-13)
    "rec_mut_plain": ("rec", {"PLAINTEXT"}),                # M13a
}


def header(scope, F):
    o = ["(* eca.xf layer of Profile T over ideal TLS 1.3, scope %s.  Generated by gen_xf.py.  Flags: %s *)"
         % (scope, " ".join(sorted(F)) or "none (base)")]
    o.append("""
set ignoreTypes = false.  (* typed messages: every eca.xf record and TLS message is self-describing (AP-17) *)""")
    if scope == "hs":
        o.append("set preciseActions = true.  (* needed to reconstruct the front-end attacks (hs_mut_cb, hs_mut_cbid) *)")
    o.append("""
free c: channel.

type host. type key. type nonce.
type ver. type offer. type rver. type crit. type role.
type flag. type dir. type prof.

(* the ideal TLS functionality: connection requests addressed to an identity.  kx(X) is
   what a client reaches when it connects to X (X itself, or a front end holding X's
   certificate); kxd(X) is the direct path that the front end uses to reach X. *)
fun kx(host): channel [private].
fun kxd(host): channel [private].
(* PSK flavour: kxp(P) is reached by a client that connects with the pairwise PSK P; either
   holder of P can be the server that answers *)
type pskid.
const pAB, pAM: pskid.
fun kxp(pskid): channel [private].

fun h(bitstring): bitstring.
fun kdf2(key, nonce): key.            (* the server's fresh contribution enters every connection key *)
fun expo(key, bitstring): bitstring.  (* TLS-Exporter(label, context) from exporter_secret *)

fun aenc(key, nat, bitstring): bitstring.
reduc forall k: key, i: nat, m: bitstring; adec(k, i, aenc(k, i, m)) = m.
fun penc(key, nat, bitstring): bitstring.  (* integrity-only protection, for rec_mut_plain *)
reduc forall k: key, i: nat, m: bitstring; pdec(k, i, penc(k, i, m)) = m.
reduc forall k: key, i: nat, m: bitstring; pread(penc(k, i, m)) = m.

const hA, hB, hF, hM: host.
const rInit, rResp, rFile: role.
const v0, v1, v2: ver.
const o0, o1, o12: offer.
const rv1, rv2: rver.
const cOK, cUnk: crit.
const yes, no: flag.
const dIR, dRI: dir.
const pT, pNone: prof.
const tHELLO, tSELECT, tVALUE, tEND, closeNotify, tcpFin, nilv: bitstring.
const lbCB, lbSid: bitstring.

(* eca.xf selection function, draft.2 section 8.2, over the versions v1 < v2 *)
fun sel(offer, offer): ver
  reduc sel(o12, o12) = v2
  otherwise sel(o12, o1) = v1
  otherwise sel(o1, o12) = v1
  otherwise sel(o1, o1) = v1.
(* is a version in an offer (SG-2(b): an endpoint accepts only versions of its own offer) *)
fun inOff(ver, offer): bool
  reduc inOff(v1, o1) = true
  otherwise inOff(v1, o12) = true
  otherwise inOff(v2, o12) = true
  otherwise forall v: ver, o: offer; inOff(v, o) = false.
(* a file stream declares one version *)
fun fileVer(offer): ver
  reduc fileVer(o0) = v0 otherwise fileVer(o1) = v1 otherwise fileVer(o12) = v2.
(* record layout version required under each contract version (draft.3 rule against RS-7) *)
fun rvOf(ver): rver reduc rvOf(v1) = rv1 otherwise rvOf(v2) = rv2.
fun validRV(ver, rver): bool
  reduc validRV(v1, rv1) = true
  otherwise validRV(v2, rv2) = true
  otherwise forall v: ver, r: rver; validRV(v, r) = false.

free secretV: bitstring [private].

event Corrupt(host).
event OfferSent(host, role, offer, bitstring).
event Running(host, host, role, bitstring, bitstring).
event Accept(host, host, role, bitstring, bitstring).
event AcceptPol(host, host, role, ver, bool, flag, flag).  (* chosen version, in own offer?, own policy requires C?, peer offered C? *)
event Send(host, host, bitstring, bitstring, dir, nat, bitstring).
event Deliver(host, host, bitstring, bitstring, dir, nat, bitstring).
event DeliverV(host, host, ver, rver).
event SendEnd(host, host, bitstring, bitstring, dir, nat).
event Complete(host, host, bitstring, bitstring, dir, nat).
event Refuse(host, bitstring, nat, bitstring).
event Commit(host, bitstring, nat, bitstring, bool).   (* last argument: the record is refusal-worthy *)
event CommitAll(host, bitstring, bool).                (* last argument: some record of the stream is refusal-worthy *)
event CommitIndepAfterRefuse(host, bitstring).
""")
    if "PLAINTEXT" in F:
        enc, dec = "penc(k, i, m)", "pdec(k, i, x)"
    elif "AEAD_NO_SEQ" in F:
        enc, dec = "aenc(k, 0, m)", "adec(k, 0, x)"
    else:
        enc, dec = "aenc(k, i, m)", "adec(k, i, x)"
    o.append("letfun enc(k: key, i: nat, m: bitstring) = %s." % enc)
    o.append("letfun dec(k: key, i: nat, x: bitstring) = %s." % dec)
    return "\n".join(o)


Q_HS = r"""
(* SG-1 handshake agreement, injective, both roles *)
query a: host, b: host, p: bitstring, s: bitstring;
  inj-event(Accept(a, b, rInit, p, s)) ==> inj-event(Running(b, a, rResp, p, s)) || event(Corrupt(b)).
query a: host, b: host, p: bitstring, s: bitstring;
  inj-event(Accept(b, a, rResp, p, s)) ==> inj-event(Running(a, b, rInit, p, s)) || event(Corrupt(a)).
(* SG-2(a): Pi is computed from the offers as the honest sides sent them *)
query a: host, b: host, i: host, r: host, oi: offer, orr: offer, rq: flag, ch: ver, cb: bitstring, s: bitstring;
  event(Accept(a, b, rInit, (i, r, oi, orr, rq, ch, cb), s)) ==>
    (event(OfferSent(a, rInit, oi, cb)) && event(OfferSent(b, rResp, orr, cb))) || event(Corrupt(b)).
(* SG-2(b): nothing outside the endpoint's own offer; required contracts present, both roles *)
query x: host, y: host, r: role, v: ver, f1: flag, f2: flag; event(AcceptPol(x, y, r, v, false, f1, f2)).
query x: host, y: host, r: role, v: ver, b: bool; event(AcceptPol(x, y, r, v, b, yes, no)).
query x: host, y: host, r: rver; event(DeliverV(x, y, v0, r)).
(* SG-3 (one record per direction in this scope) and SG-7(a) *)
query a: host, b: host, s: bitstring, p: bitstring, d: dir, i: nat, m: bitstring;
  inj-event(Deliver(b, a, s, p, d, i, m)) ==> inj-event(Send(a, b, s, p, d, i, m)) || event(Corrupt(a)).
(* SG-3 second clause, SG-7(b): delivery only inside an accepted session, under its Pi *)
query a: host, b: host, s: bitstring, p: bitstring, d: dir, i: nat, m: bitstring, r: role;
  event(Deliver(b, a, s, p, d, i, m)) ==> event(Accept(b, a, r, p, s)).
(* SG-6 session uniqueness *)
query a: host, b: host, a2: host, b2: host, p: bitstring, p2: bitstring, s: bitstring;
  event(Accept(a, b, rInit, p, s)) && event(Accept(a2, b2, rResp, p2, s)) ==> a2 = b && b2 = a && p = p2.
query a: host, b: host, a2: host, b2: host, r: role, p: bitstring, p2: bitstring, s: bitstring, t1: time, t2: time;
  event(Accept(a, b, r, p, s))@t1 && event(Accept(a2, b2, r, p2, s))@t2 ==> t1 = t2.
(* SG-12(a) *)
query x: host, y: host, s: bitstring, p: bitstring, d: dir, i: nat, m: bitstring, b: bool;
  event(Commit(x, s, i, m, b)) ==> event(Deliver(x, y, s, p, d, i, m)).
(* E-3(i) non-vacuity *)
query p: bitstring, s: bitstring; event(Accept(hA, hB, rInit, p, s)).
query p: bitstring, s: bitstring; event(Accept(hB, hA, rResp, p, s)).
query p: bitstring, s: bitstring; event(Accept(hA, hA, rResp, p, s)).
query s: bitstring, p: bitstring, i: nat, m: bitstring; event(Deliver(hB, hA, s, p, dIR, i, m)).
query s: bitstring, p: bitstring, i: nat, m: bitstring; event(Deliver(hA, hB, s, p, dRI, i, m)).
"""

Q_REC = r"""
(* SG-2(c): content valid under Pi only (RS-7) *)
query x: host, y: host; event(DeliverV(x, y, v2, rv1)).
query x: host, y: host; event(DeliverV(x, y, v1, rv2)).
(* SG-3 origin and integrity, SG-4 index agreement, SG-7(a) direction: injective *)
query a: host, b: host, s: bitstring, p: bitstring, d: dir, i: nat, m: bitstring;
  inj-event(Deliver(b, a, s, p, d, i, m)) ==> inj-event(Send(a, b, s, p, d, i, m)) || event(Corrupt(a)).
query a: host, b: host, s: bitstring, p: bitstring, d: dir, i: nat, m: bitstring, r: role;
  event(Deliver(b, a, s, p, d, i, m)) ==> event(Accept(b, a, r, p, s)).
(* SG-5 completeness *)
query a: host, b: host, s: bitstring, p: bitstring, d: dir, n: nat;
  event(Complete(b, a, s, p, d, n)) ==> event(SendEnd(a, b, s, p, d, n)) || event(Corrupt(a)).
(* SG-12 commit discipline *)
query x: host, y: host, s: bitstring, p: bitstring, d: dir, i: nat, m: bitstring, b: bool;
  event(Commit(x, s, i, m, b)) ==> event(Deliver(x, y, s, p, d, i, m)).
query x: host, s: bitstring, i: nat, m: bitstring; event(Commit(x, s, i, m, true)).
query x: host, s: bitstring; event(CommitAll(x, s, true)).
query x: host, s: bitstring; event(CommitIndepAfterRefuse(x, s)).
query x: host, y: host, s: bitstring, p: bitstring, d: dir, n: nat, b: bool;
  event(CommitAll(x, s, b)) ==> event(Complete(x, y, s, p, d, n)).
(* SG-13(a) payload secrecy between honest endpoints *)
query attacker(secretV).
(* E-3(i) non-vacuity *)
query s: bitstring, p: bitstring; event(Complete(hA, hB, s, p, dRI, 3)).
query s: bitstring, p: bitstring; event(Complete(hB, hA, s, p, dIR, 3)).
query s: bitstring; event(CommitAll(hB, s, false)).
query s: bitstring; event(CommitAll(hA, s, false)).
"""


def send_data(scope, F, k, d):
    if scope == "hs":
        return (f"new w0: bitstring; event Send(self, pid, sid, pi, {d}, 0, w0); "
                f"out(c, enc({k}, 2, (tVALUE, rvOf(ch), cOK, w0)))")
    # rec: three values and END at record sequence numbers 2..5.  The attacker schedules
    # whether the sender rotates the connection after the first value (close_notify and
    # no END), which a sender does before it continues on a new connection.
    # The third value is the secret when the peer is honest (SG-13(a)).
    return f"""new w0: bitstring; new w1: bitstring; new w2: bitstring;
    event Send(self, pid, sid, pi, {d}, 0, w0); out(c, enc({k}, 2, (tVALUE, rvOf(ch), cOK, w0)));
    in(c, rot: bool); if rot = true then out(c, enc({k}, 3, closeNotify)) else
    event Send(self, pid, sid, pi, {d}, 1, w1); out(c, enc({k}, 3, (tVALUE, rvOf(ch), cOK, w1)));
    let w2s = (if pid = hA || pid = hB then secretV else w2) in
    event Send(self, pid, sid, pi, {d}, 2, w2s); out(c, enc({k}, 4, (tVALUE, rvOf(ch), cOK, w2s)));
    event SendEnd(self, pid, sid, pi, {d}, 3); out(c, enc({k}, 5, (tEND, 3)))"""


def recv_one(F, k, d, i):
    """Receive VALUE i at record sequence 2+i.  Every received record is delivered: Deliver is
    emitted for an accepted record and for a refused one alike, as profile-transport.md 5.2
    and 5.3 and GUARANTEES 3 define it, and END's count counts both.  ok{i} carries the
    decoder's verdict, so the refusal branch does not duplicate the continuation; the
    Deliver, Commit and Refuse events are emitted by side branches, one of which runs per
    record (their order with respect to the continuation is immaterial to the queries,
    each of which relates events of one record or the end).  An earlier draft of the fix
    round emitted Deliver on the main path, before the verdict, and also had the
    initiator's policy check in the rec scope; four rec variants then exceeded a 5.5 GB cap
    and rec_base was killed by the host at 6.8 GB.  DeliverV records that the decoder
    accepted the record as valid under Pi (SG-2(c))."""
    conds = []
    if "IGNORE_CRITICAL" not in F:
        conds.append(f"cr{i} = cOK")
    if "NO_RV" not in F:
        conds.append(f"validRV(ch, rv{i}) = true")
    cond = " && ".join(conds) if conds else "true"
    s = f"  let z{i} = dec({k}, {2 + i}, y{i}) in\n"
    s += f"  let (=tVALUE, rv{i}: rver, cr{i}: crit, m{i}: bitstring) = z{i} in\n"
    s += f"  let ok{i} = (if {cond} then true else false) in\n"
    s += f"  let bad{i} = (if cr{i} = cUnk || validRV(ch, rv{i}) = false then true else false) in\n"
    # SG-12(c) witness: record i's operation depends on record i only, so it is independent
    # of record 0.  If record 0 was refused and record i (i >= 1) still commits, the refusal
    # has blocked only its dependents.  BROAD_REFUSAL (M12d) makes this unreachable.
    indep = (f"if ok0 = false then event CommitIndepAfterRefuse(self, sid); ") if i >= 1 else ""
    s += (f"  (if ok{i} = true then event DeliverV(self, pid, ch, rv{i}); "
          f"event Deliver(self, pid, sid, pi, {d}, {i}, m{i}); event Commit(self, sid, {i}, m{i}, bad{i}); "
          f"{indep}0) |\n")
    s += (f"  (if ok{i} = false then event Deliver(self, pid, sid, pi, {d}, {i}, m{i}); "
          f"event Refuse(self, sid, {i}, m{i})) |\n")
    return s


def recv_data(scope, F, k, d):
    if scope == "hs":
        # hs emits Deliver for a valid record only; no hs query distinguishes this from
        # emitting it before the verdict (profile-transport.md section 9, item 11)
        return (f"in(c, y0: bitstring); let (=tVALUE, rv0: rver, cr0: crit, m0: bitstring) = dec({k}, 2, y0) in "
                f"if cr0 = cOK && validRV(ch, rv0) = true then event DeliverV(self, pid, ch, rv0); "
                f"event Deliver(self, pid, sid, pi, {d}, 0, m0); event Commit(self, sid, 0, m0, false)")
    gate = (lambda j: f"if ok{j} = true then\n") if "BROAD_REFUSAL" in F else (lambda j: "")
    s = "in(c, y0: bitstring);\n" + recv_one(F, k, d, 0)
    s += "  (" + gate(0)
    s += "  in(c, y1: bitstring);\n"
    if "EOF_IS_END" in F:
        s += f"  if y1 = tcpFin then event Complete(self, pid, sid, pi, {d}, 1) else\n"
    if "CN_IS_END" in F:
        s += f"  if dec({k}, 3, y1) = closeNotify then event Complete(self, pid, sid, pi, {d}, 1) else\n"
    s += recv_one(F, k, d, 1)
    s += "  (" + gate(1)
    s += "  in(c, y2: bitstring);\n" + recv_one(F, k, d, 2)
    s += "  (" + gate(2)
    if "EARLY_COMPLETE_COMMIT" in F:
        s += "  (if ok0 = true && ok1 = true && ok2 = true then event CommitAll(self, sid, bad0 || bad1 || bad2)) |\n  ("
    # END{n} completes only if n equals the number of content records delivered in this
    # direction: three, refused ones included (5.2)
    s += "  in(c, y3: bitstring);\n"
    s += f"  let (=tEND, n: nat) = dec({k}, 5, y3) in if n = 3 then\n"
    s += f"  event Complete(self, pid, sid, pi, {d}, 3)"
    if "EARLY_COMPLETE_COMMIT" not in F:
        s += ";\n  if ok0 = true && ok1 = true && ok2 = true then event CommitAll(self, sid, bad0 || bad1 || bad2)"
    else:
        s += ")"
    s += ")))"
    return s


def xf_initiator(scope, F):
    """Initiator over a connection with keys kc0 (send), ks0 (receive), exporter secret exs0,
    and TLS-authenticated server identity idS0."""
    sid = "h((lbSid, nI))" if "SID_NONCE_I" in F else "h((lbSid, cb, tau1))"
    tau2 = "tau1" if ("NO_CHAIN" in F or "TAU_HELLOS_ONLY" in F) else "h((hI, hRb, sRb))"
    if "ID_FROM_BYTES" in F:
        idline = "let pid = selfR in"
    elif "NO_ID_CHECK" in F:
        idline = "let pid = idS0 in"
    else:
        idline = "if selfR = idS0 && peerR = self then let pid = idS0 in"
    # the cb check is kept under ID_FROM_BYTES, so that mutant differs from the base in one place
    cbline = "" if "NO_CB_CHECK" in F else "if cbR = cb then"
    # the initiator's required-contract policy (SG-2(b)) is modelled in the hs scope, which
    # queries it; the rec scope leaves it out, because its disjunction doubles the clauses
    # after it and the rec models then exceeded the host's memory (profile-transport.md 16)
    reqline = "" if ("NO_REQ_I" in F or scope != "hs") else "if polReqI = no || reqR = yes then"
    polI = ("let inOwn = inOff(ch, offI) in\n  event AcceptPol(self, pid, rInit, ch, inOwn, polReqI, reqR);"
            if scope == "hs" else "")
    selline = "let ch = chR in" if "NO_SEL" in F else "let ch = sel(offI, offR) in if chR = ch then"
    kind = ""
    if "KIND_FROM_BYTES" in F:
        kind = """if rR = rFile then (
    in(c, yf: bitstring); let (=tVALUE, rvf: rver, crf: crit, mf: bitstring) = dec(ks0, 1, yf) in
    let pid = idS0 in
    event DeliverV(self, pid, fileVer(offR), rvf); event Deliver(self, pid, nilv, nilv, dRI, 0, mf)) else
  """
    return f"""
  let cb = expo(exs0, lbCB) in
  new nI: nonce;
  let hI = (tHELLO, rInit, nI, offI, reqI, cb, self, peer) in
  event OfferSent(self, rInit, offI, cb);
  out(c, enc(kc0, 0, hI));
  in(c, x0: bitstring);
  let hRb = dec(ks0, 0, x0) in
  let (=tHELLO, rR: role, nR: nonce, offR: offer, reqR: flag, cbR: bitstring, selfR: host, peerR: host) = hRb in
  {kind}if rR = rResp then
  {cbline}
  {idline}
  {reqline}
  in(c, x1: bitstring);
  let sRb = dec(ks0, 1, x1) in
  let (=tSELECT, tau1: bitstring, chR: ver) = sRb in
  if tau1 = h((hI, hRb)) then
  {selline}
  let sid = {sid} in
  let pi = (self, pid, offI, offR, reqI, ch, cb) in
  event Running(self, pid, rInit, pi, sid);
  out(c, enc(kc0, 1, (tSELECT, {tau2}, ch)));
  event Accept(self, pid, rInit, pi, sid);
  {polI}
  (( {send_data(scope, F, "kc0", "dIR")} ) | ( {recv_data(scope, F, "ks0", "dRI")} ))"""


def xf_responder(scope, F):
    """Responder over a connection with keys kc1 (receive), ks1 (send), exporter secret
    exs1, and TLS-authenticated client identity idC1."""
    sid = "h((lbSid, nI))" if "SID_NONCE_I" in F else "h((lbSid, cb, tau1))"
    tau2exp = "tau1" if ("NO_CHAIN" in F or "TAU_HELLOS_ONLY" in F) else "h((hIb, hRb, sRb))"
    if "ID_FROM_BYTES" in F:
        idline = "let pid = selfI in"
    elif "NO_ID_CHECK" in F:
        idline = "let pid = idC1 in"
    else:
        idline = "if selfI = idC1 && peerI = self then let pid = idC1 in"
    cbline = "" if "NO_CB_CHECK" in F else "if cbI = cb then"
    reqline = "" if "NO_REQ" in F else "if polReq = no || reqI = yes then"
    polR = ("let inOwn = inOff(ch, offR) in\n  event AcceptPol(self, pid, rResp, ch, inOwn, polReq, reqI);"
            if scope == "hs" else "")
    gate_else = ""
    if "COMMIT_BEFORE_ACCEPT" in F:
        gate_else = """
  else (
    let (=tVALUE, rvg: rver, crg: crit, mg: bitstring) = z1 in
    event Deliver(self, pid, sid, pi, dIR, 0, mg); event Commit(self, sid, 0, mg, false))"""
    return f"""
  let cb = expo(exs1, lbCB) in
  in(c, x0: bitstring);
  let hIb = dec(kc1, 0, x0) in
  let (=tHELLO, rI: role, nI: nonce, offI: offer, reqI: flag, cbI: bitstring, selfI: host, peerI: host) = hIb in
  if rI = rInit then
  {cbline}
  {idline}
  {reqline}
  let ch = sel(offI, offR) in
  new nR: nonce;
  let hRb = (tHELLO, rResp, nR, offR, reqR, cb, self, pid) in
  event OfferSent(self, rResp, offR, cb);
  let tau1 = h((hIb, hRb)) in
  let sRb = (tSELECT, tau1, ch) in
  let sid = {sid} in
  let pi = (pid, self, offI, offR, reqI, ch, cb) in
  event Running(self, pid, rResp, pi, sid);
  out(c, enc(ks1, 0, hRb));
  out(c, enc(ks1, 1, sRb));
  in(c, x1: bitstring);
  let z1 = dec(kc1, 1, x1) in
  let (=tSELECT, tau2: bitstring, chI: ver) = z1 in
  (if tau2 = {tau2exp} && chI = ch then
  event Accept(self, pid, rResp, pi, sid);
  {polR}
  (( {send_data(scope, F, "ks1", "dRI")} ) | ( {recv_data(scope, F, "kc1", "dIR")} ))){gate_else}"""


def plaintext_initiator():
    """hs_mut_strip: the profile comes from unauthenticated bytes; 'none' runs draft.2 in clear."""
    return """
  new nI: nonce;
  let hI = (tHELLO, rInit, nI, offI, reqI, nilv, self, peer) in
  event OfferSent(self, rInit, offI, nilv);
  out(c, hI);
  in(c, hRb: bitstring);
  let (=tHELLO, rR: role, nR: nonce, offR: offer, reqR: flag, cbR: bitstring, selfR: host, peerR: host) = hRb in
  if rR = rResp && selfR = peer then
  let pid = selfR in
  in(c, sRb: bitstring);
  let (=tSELECT, tau1: bitstring, chR: ver) = sRb in
  if tau1 = h((hI, hRb)) then
  let ch = sel(offI, offR) in if chR = ch then
  let sid = h((lbSid, nilv, tau1)) in
  let pi = (self, pid, offI, offR, reqI, ch, nilv) in
  event Running(self, pid, rInit, pi, sid);
  event Accept(self, pid, rInit, pi, sid);
  in(c, y0: bitstring);
  let (=tVALUE, rv0: rver, cr0: crit, m0: bitstring) = y0 in
  event Deliver(self, pid, sid, pi, dRI, 0, m0)"""


def keys(F, kc, ks, ex):
    """Fresh client-side connection secrets (the functionality's input from the client)."""
    if "ONE_KEY" in F:
        return f"new {kc}r: key; let {ks}r = {kc}r in new {ex}r: key;"
    return f"new {kc}r: key; new {ks}r: key; new {ex}r: key;"


def derive(kc, ks, ex, ns):
    """Connection keys: each depends on the server's fresh value, as TLS 1.3 keys depend on
    ServerHello.random and the server key share.  Without it, ProVerif's over-approximation
    of private channels lets two server sessions share one connection (a false attack)."""
    return (f"let {kc} = kdf2({kc}r, {ns}) in let {ks} = kdf2({ks}r, {ns}) in "
            f"let {ex} = kdf2({ex}r, {ns}) in")


def client(scope, F):
    """Honest client: connects to the intended peer.  With the corrupt identity hM as peer,
    the attacker is the legitimate TLS server and learns the connection's keys.

    Certificate mode: the connection request goes to kx(peer), and the functionality tells
    the server the client's true identity.  PSK flavour (PSK_FN): the client connects with
    the pairwise PSK it shares with peer, through kxp(P); either holder of P may answer,
    the client itself included (the Selfie setting), and the server learns only "the
    other holder of P"."""
    if "PSK_FN" in F:
        conn = "(if peer = hM then out(c, (kc0r, ks0r, exs0r)) else out(kxp(pk), (kc0r, ks0r, exs0r)))"
    else:
        conn = "(if peer = hM then out(c, (kc0r, ks0r, exs0r)) else out(kx(peer), (self, kc0r, ks0r, exs0r)))"
    body = f"""
  {keys(F, "kc0", "ks0", "exs0")}
  let idS0 = peer in
  {conn} |
  (in(c, ns0: nonce); {derive("kc0", "ks0", "exs0", "ns0")}
  {xf_initiator(scope, F)})"""
    if "PROFILE_FROM_BYTES" in F:
        body = f"""
  in(c, pf: prof);
  if pf = pNone then ({plaintext_initiator()})
  else ({body})"""
    pol_in = ", polReqI: flag" if scope == "hs" else ""
    if "PSK_FN" in F:
        return f"""
let Client(self: host, peer: host, pk: pskid) =
  in(c, (offI: offer, reqI: flag, polReqI: flag));
  if offI = o1 || offI = o12 then
  {body}.
"""
    return f"""
let Client(self: host) =
  in(c, (peer: host, offI: offer, reqI: flag{pol_in}));
  if offI = o1 || offI = o12 then
  {body}.
"""


def server(scope, F):
    if "PSK_FN" in F:
        # the TLS server knows only that its peer holds the PSK of ch: "the other holder"
        return f"""
let Server(self: host, other: host, ch: channel) =
  in(c, (offR: offer, reqR: flag, polReq: flag));
  if offR = o1 || offR = o12 then
  in(ch, (kc1r: key, ks1r: key, exs1r: key));
  let idC1 = other in
  new ns1: nonce; out(c, ns1); {derive("kc1", "ks1", "exs1", "ns1")}
  {xf_responder(scope, F)}.
"""
    return f"""
let Server(self: host, ch: channel) =
  in(c, (offR: offer, reqR: flag, polReq: flag));
  if offR = o1 || offR = o12 then
  in(ch, (idC1: host, kc1r: key, ks1r: key, exs1r: key));
  new ns1: nonce; out(c, ns1); {derive("kc1", "ks1", "exs1", "ns1")}
  {xf_responder(scope, F)}.
"""


def attacker_connect(F):
    """The attacker opens TLS connections to honest servers under its own identity hM; the
    functionality gives that connection fresh keys and hands them to the attacker.  In the
    PSK flavour it connects with the PSK it shares with hA (pAM)."""
    if "PSK_FN" in F:
        return f"""
let AttConnect(x: host) =
  {keys(F, "k1", "k2", "e")}
  out(c, (k1r, k2r, er)); out(kxp(pAM), (k1r, k2r, er)).
"""
    return f"""
let AttConnect(x: host) =
  {keys(F, "k1", "k2", "e")}
  out(c, (k1r, k2r, er)); out(kx(x), (hM, k1r, k2r, er)).
"""


def frontend(F):
    """An honest TLS-terminating front end that holds B's certificate (as load balancers and
    service-mesh proxies do).  It terminates a client's connection addressed to hB, opens its
    own connection to hB as hF (direct path kxd), and forwards the eca.xf records (HELLO,
    SELECT, one VALUE) verbatim in both directions."""
    n = 3
    up = " ".join(f"in(c, u{i}: bitstring); out(c, enc(kc4, {i}, dec(kc3, {i}, u{i})));" for i in range(n))
    dn = " ".join(f"in(c, e{i}: bitstring); out(c, enc(ks3, {i}, dec(ks4, {i}, e{i})));" for i in range(n))
    return f"""
let FrontEnd =
  in(kx(hB), (idC3: host, kc3r: key, ks3r: key, exs3r: key));
  new ns3: nonce; out(c, ns3); {derive("kc3", "ks3", "exs3", "ns3")}
  {keys(F, "kc4", "ks4", "exs4")}
  out(kxd(hB), (hF, kc4r, ks4r, exs4r));
  in(c, ns4: nonce); {derive("kc4", "ks4", "exs4", "ns4")}
  (({up} 0) | ({dn} 0)).
"""


def main(scope, F):
    if scope == "hs" and "PSK_FN" in F:
        # pairwise PSKs: pAB held by hA and hB, each as client and as server; pAM held by hA
        # and the attacker.  No front end: a front end holding pAB would be a third holder
        # of a pairwise key (T-2).  No self-sessions: no engine shares a PSK with itself.
        procs = ("!Client(hA, hB, pAB) | !Client(hB, hA, pAB) | !Client(hA, hM, pAM) "
                 "| !Server(hA, hB, kxp(pAB)) | !Server(hB, hA, kxp(pAB)) | !Server(hA, hM, kxp(pAM)) "
                 "| !AttConnect(hA)")
    elif scope == "hs":
        procs = ("!Client(hA) | !Client(hB) | !Server(hA, kx(hA)) | !Server(hB, kx(hB)) "
                 "| !FrontEnd | !Server(hB, kxd(hB)) | !AttConnect(hA) | !AttConnect(hB)")
    else:
        # rec: hA initiates, hB responds; the attacker connects to hB as hM and serves hA as hM.
        # Both directions carry three values and END.  (Two-role principals and the front
        # end are exercised in the hs scope.)
        procs = "!Client(hA) | !Server(hB, kx(hB)) | !AttConnect(hB)"
    return f"""
process
  event Corrupt(hM);
  ( {procs} )
"""


# query ids, in the order in which each scope declares its queries (run.py compares by position)
QIDS = {
    "hs": ["SG1-I", "SG1-R", "SG2a", "SG2b-ver", "SG2b-req", "SG2b-file", "SG3", "SG3-acc",
           "SG6a", "SG6b", "SG12a", "R-acc-AB", "R-acc-BA", "R-acc-self", "R-del-IR", "R-del-RI"],
    "rec": ["SG2c-v2", "SG2c-v1", "SG3", "SG3-acc", "SG5", "SG12a", "SG12b", "SG12b-all", "R-SG12c",
            "SG12d", "SG13a", "R-cmp-RI", "R-cmp-IR", "R-all-B", "R-all-A"],
}


def spec(name):
    """(scope, flags, kept query ids) of a variant; by default every query of its scope."""
    v = VARIANTS[name]
    return v[0], v[1], (tuple(v[2]) if len(v) > 2 else tuple(QIDS[v[0]]))


def select_queries(text, scope, keep):
    """Keep only the query statements whose id is in keep (comments are dropped with them)."""
    stmts = re.findall(r"^query .*?\.$", text, flags=re.S | re.M)
    assert len(stmts) == len(QIDS[scope]), (scope, len(stmts))
    if tuple(keep) == tuple(QIDS[scope]):
        return text
    return "\n" + "\n".join(s for s, q in zip(stmts, QIDS[scope]) if q in keep) + "\n"


def model(scope, F, keep=None):
    q = {"hs": Q_HS, "rec": Q_REC}[scope]
    q = select_queries(q, scope, keep or QIDS[scope])
    parts = [header(scope, F), q, client(scope, F), server(scope, F), attacker_connect(F)]
    if scope == "hs" and "PSK_FN" not in F:
        parts.append(frontend(F))
    parts.append(main(scope, F))
    return "\n".join(parts)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "generated"
    os.makedirs(out, exist_ok=True)
    only = sys.argv[2:] or list(VARIANTS)
    for name in only:
        scope, flags, keep = spec(name)
        with open(os.path.join(out, f"xf_{name}.pv"), "w") as fh:
            fh.write(model(scope, flags, keep))
    print("wrote", len(only), "models to", out)
