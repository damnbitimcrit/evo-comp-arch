#!/usr/bin/env python3
"""Generate the TLS interface model: a concrete, simplified TLS 1.3 handshake in
certificate mode (both sides authenticated) and its record layer.

Principals: hA and hB each run both the client and the server role (GUARANTEES 7.2), and
the attacker holds the certificate of hM (AM-3).  Two records go from client to server,
one back (enough for reordering and for reflection).  It checks the properties that
gen_xf.py's ideal TLS functionality assumes:
  T-auth-C, T-auth-S  each side's view of the peer identity and of the negotiated
                      parameters (suite offer and choice, randoms, key shares) agrees
                      with the peer's run, injectively            [RFC 9846 App. F.1]
  T-uniq, T-uniq-C    the exporter value identifies the connection: two endpoints that
                      derive the same exporter value are the two partners of one
                      connection, and no two client runs share one [RFC 9266 section 2]
  T-rec               record integrity and order per direction, injectively [App. F.2]
  T-secret, T-fs      traffic secrecy between honest endpoints; forward secrecy when
                      every long-term key is revealed in phase 1 [App. F.1]
The handshake follows RFC 9846 section 4 in structure: ClientHello (random, key share,
suite offer), ServerHello (random, key share, suite), server CertificateVerify over the
transcript hash, server Finished, then client Certificate, CertificateVerify and Finished.
The key schedule is reduced to one extraction over the DHE secret and the hello transcript,
followed by labelled expansions bound to the transcript through server Finished
(section 7.1).  Handshake encryption is omitted: it protects identities, not authentication.

KCI variants (kci_client, kci_server) reveal one honest engine's long-term signing key at
the start, with no Corrupt event, and ask whether the attacker can then impersonate the
other honest engine to it (K-auth-C, K-auth-S) [RFC 9846 App. F.1, "Key Compromise
Impersonation (KCI)"].  Self-sessions are excluded by the query's fixed peer: whoever holds
A's key can be A to A.  The PSK model's lim_kci is the contrasting witness (gen_psk.py).
"""

VARIANTS = {
    "base": set(),
    "mut_suites": {"SUITES_UNSIGNED"},     # M8a: suite offer outside the signed transcript
    "mut_suiteid": {"SUITE_ID_UNSIGNED"},  # M8b: the chosen suite's identifier outside the signed transcript
    "mut_peercheck": {"NO_PEER_CHECK"},    # AP-4: client does not compare the certificate with the intended peer
    "mut_noseq": {"AEAD_NO_SEQ"},          # M4a at the TLS record layer
    "mut_onekey": {"ONE_KEY"},             # M7a at the TLS record layer
    "mut_static": {"STATIC_DH"},           # M13b: the server key share is a long-term secret
    "lim_weakoffer": {"HONEST_WEAK_OFFER"},  # SG-8(e), L-S10 witness: an honest client offers only the broken suite
    "kci_client": {"REVEAL_A"},            # KCI, client side: hA's key revealed; can the attacker be hB to hA?
    "kci_server": {"REVEAL_B"},            # KCI, server side: hB's key revealed; can the attacker be hA to hB?
    # KCI mutant: the client also accepts a server signature made with its OWN key.  Without
    # a key reveal this changes nothing (hA's own server signs only its own identity); once
    # hA's key is known, the attacker signs as hB with it.
    "mut_ownkey": {"OWN_KEY_SIG"},
    "kci_mut_ownkey": {"OWN_KEY_SIG", "REVEAL_A"},
}

# query ids, in declaration order (run.py compares by position)
QIDS = {
    "tls": ["T-auth-C", "T-auth-S", "T-uniq", "T-uniq-C", "T-rec", "T-secret", "T-fs",
            "R-T-acc-C", "R-T-acc-S", "R-T-del"],
    "kci_c": ["K-auth-C", "R-K-acc-C"],
    "kci_s": ["K-auth-S", "R-K-acc-S"],
}


def qkind(F):
    return "kci_c" if "REVEAL_A" in F else "kci_s" if "REVEAL_B" in F else "tls"


def qids(name):
    return QIDS[qkind(VARIANTS[name])]

EXPECT = {
    "tls/base": {},
    "tls/mut_suites": {"T-auth-C": "false", "T-secret": "false", "T-fs": "false"},
    "tls/mut_suiteid": {"T-auth-C": "false", "T-secret": "false"},
    "tls/mut_peercheck": {"T-auth-C": "false", "T-secret": "false", "T-fs": "false"},
    "tls/mut_noseq": {"T-rec": "false"},
    "tls/mut_onekey": {"T-rec": "false"},
    "tls/mut_static": {"T-fs": "false"},
    "tls/lim_weakoffer": {"T-secret": "false", "T-fs": "false"},
    "tls/kci_client": {},                  # both K-auth queries hold, both reachable
    "tls/kci_server": {},
    "tls/mut_ownkey": {},                  # not caught without a reveal: the weakening matters only under KCI
    "tls/kci_mut_ownkey": {"K-auth-C": "false"},
}


QUERIES_TLS = """query a: host, b: host, t: bitstring, x: bitstring;
  inj-event(ClientAccept(a, b, t, x)) ==> inj-event(ServerRunning(b, t)) || event(Corrupt(b)).
query a: host, b: host, t: bitstring, x: bitstring;
  inj-event(ServerAccept(b, a, t, x)) ==> inj-event(ClientRunning(a, b, t)) || event(Corrupt(a)).
query a: host, b: host, a2: host, b2: host, t: bitstring, t2: bitstring, x: bitstring;
  event(ClientAccept(a, b, t, x)) && event(ServerAccept(b2, a2, t2, x)) ==> a2 = a && b2 = b && t2 = t.
query a: host, b: host, a2: host, b2: host, t: bitstring, t2: bitstring, x: bitstring, t1: time, t3: time;
  event(ClientAccept(a, b, t, x))@t1 && event(ClientAccept(a2, b2, t2, x))@t3 ==> t1 = t3.
query a: host, b: host, x: bitstring, d: dir, i: nat, m: bitstring;
  inj-event(Deliver(b, a, x, d, i, m)) ==> inj-event(Send(a, b, x, d, i, m)) || event(Corrupt(a)).
query attacker(secretV) phase 0.
query attacker(secretV).
query t: bitstring, x: bitstring; event(ClientAccept(hA, hB, t, x)).
query t: bitstring, x: bitstring; event(ServerAccept(hB, hA, t, x)).
query x: bitstring, i: nat, m: bitstring; event(Deliver(hB, hA, x, dCS, i, m))."""

# KCI: the revealed key's owner is the victim; its peer is fixed to the other honest engine,
# which excludes self-sessions.  Client side: hA's key known, hA as client, the attacker
# tries to be hB.  Server side: hB's key known, hB as server, the attacker tries to be hA.
QUERIES = {
    "tls": QUERIES_TLS,
    "kci_c": """query t: bitstring, x: bitstring;
  inj-event(ClientAccept(hA, hB, t, x)) ==> inj-event(ServerRunning(hB, t)).
query t: bitstring, x: bitstring; event(ClientAccept(hA, hB, t, x)).""",
    "kci_s": """query t: bitstring, x: bitstring;
  inj-event(ServerAccept(hB, hA, t, x)) ==> inj-event(ClientRunning(hA, hB, t)).
query t: bitstring, x: bitstring; event(ServerAccept(hB, hA, t, x)).""",
}


def model(F):
    queries = QUERIES[qkind(F)]
    enc = "aenc(k, 0, m)" if "AEAD_NO_SEQ" in F else "aenc(k, i, m)"
    dec = "adec(k, 0, x)" if "AEAD_NO_SEQ" in F else "adec(k, i, x)"
    thC = ("h((ra, dh(g, x), rb, gy, s))" if "SUITES_UNSIGNED" in F
           else "h((ra, dh(g, x), so, rb, gy))" if "SUITE_ID_UNSIGNED" in F
           else "h((ra, dh(g, x), so, rb, gy, s))")
    thS = ("h((ra, gx, rb, dh(g, y), s))" if "SUITES_UNSIGNED" in F
           else "h((ra, gx, so, rb, dh(g, y)))" if "SUITE_ID_UNSIGNED" in F
           else "h((ra, gx, so, rb, dh(g, y), s))")
    peercheck = "" if "NO_PEER_CHECK" in F else "if idS = peer then"
    if "OWN_KEY_SIG" in F:
        sigcheck = ("if vsig(sigS, (ctxS, th, idS, pkS), pkS) = true || "
                    "vsig(sigS, (ctxS, th, idS, pkS), pk(sk)) = true then")
        vsigdecl = ("\nfun vsig(bitstring, bitstring, pkey): bool\n"
                    "  reduc forall k: skey, m: bitstring; vsig(sign(k, m), m, pk(k)) = true\n"
                    "  otherwise forall s: bitstring, m: bitstring, p: pkey; vsig(s, m, p) = false.")
    else:
        sigcheck = "if checksig(sigS, (ctxS, th, idS, pkS), pkS) = true then"
        vsigdecl = ""
    ks = "let ks = kc in" if "ONE_KEY" in F else "let ks = kdf(hs, (lbSap, th2)) in"
    newy = "let y = ys in" if "STATIC_DH" in F else "new y: Z;"
    sparams = "self: host, sk: skey, ys: Z" if "STATIC_DH" in F else "self: host, sk: skey"
    news = "new skA: skey; new skB: skey; new skM: skey;" + (" new ysA: Z; new ysB: Z;" if "STATIC_DH" in F else "")
    servers = ("!Server(hA, skA, ysA) | !Server(hB, skB, ysB)" if "STATIC_DH" in F
               else "!Server(hA, skA) | !Server(hB, skB)")
    early = ("out(c, skA);" if "REVEAL_A" in F else "") + ("out(c, skB);" if "REVEAL_B" in F else "")
    reveal = "(skA, skB, ysA, ysB)" if "STATIC_DH" in F else "(skA, skB)"
    return f"""(* TLS 1.3 interface model (certificate mode).  Generated by gen_tls.py.  Flags: {" ".join(sorted(F)) or "none (base)"} *)
set ignoreTypes = false.
free c: channel.
type host. type skey. type pkey. type key. type nonce. type Z. type G. type suite. type soffer. type dir.
const g: G [data].
fun dh(G, Z): G.
equation forall x: Z, y: Z; dh(dh(g, x), y) = dh(dh(g, y), x).
fun pk(skey): pkey.
fun sign(skey, bitstring): bitstring.
reduc forall k: skey, m: bitstring; checksig(sign(k, m), m, pk(k)) = true.{vsigdecl}
fun h(bitstring): bitstring.
fun hsk(G, bitstring): key.
fun kdf(key, bitstring): key.
fun mac(key, bitstring): bitstring.
fun expo(key, bitstring): bitstring.
fun aenc(key, nat, bitstring): bitstring.
reduc forall k: key, i: nat, m: bitstring; adec(k, i, aenc(k, i, m)) = m.
const hA, hB, hM: host.
const sStrong, sWeak: suite.
const soS, soB, soW: soffer.
const dCS, dSC: dir.
const lbSfin, lbCfin, lbCap, lbSap, lbExp, lbCB, ctxS, ctxC: bitstring.
fun pick(soffer): suite reduc pick(soS) = sStrong otherwise pick(soB) = sStrong otherwise pick(soW) = sWeak.
fun inSO(suite, soffer): bool
  reduc inSO(sStrong, soS) = true otherwise inSO(sStrong, soB) = true
  otherwise inSO(sWeak, soB) = true otherwise inSO(sWeak, soW) = true
  otherwise forall s: suite, o: soffer; inSO(s, o) = false.
table certs(host, pkey).
free secretV: bitstring [private].
letfun enc(k: key, i: nat, m: bitstring) = {enc}.
letfun dec(k: key, i: nat, x: bitstring) = {dec}.

event Corrupt(host).
event ServerRunning(host, bitstring).
event ClientRunning(host, host, bitstring).
event ClientAccept(host, host, bitstring, bitstring).
event ServerAccept(host, host, bitstring, bitstring).
event Send(host, host, bitstring, dir, nat, bitstring).
event Deliver(host, host, bitstring, dir, nat, bitstring).

{queries}
let Client(self: host, sk: skey) =
  in(c, (peer: host, so: soffer));
  if so = soS || so = soB{" || so = soW" if "HONEST_WEAK_OFFER" in F else ""} then
  new ra: nonce; new x: Z;
  out(c, (ra, dh(g, x), so));
  in(c, (rb: nonce, gy: G, s: suite, idS: host, pkS: pkey, sigS: bitstring, finS: bitstring));
  {peercheck}
  get certs(=idS, =pkS) in
  let th = {thC} in
  {sigcheck}
  let hs = hsk(dh(gy, x), th) in
  if finS = mac(kdf(hs, lbSfin), h((th, idS, pkS, sigS))) then
  if inSO(s, so) = true then
  let tr = (ra, dh(g, x), so, rb, gy, s) in
  let th2 = h((th, idS, pkS, sigS, finS)) in
  event ClientRunning(self, peer, tr);
  let sigC = sign(sk, (ctxC, th2, self, pk(sk))) in
  out(c, (self, pk(sk), sigC, mac(kdf(hs, lbCfin), h((th2, self, pk(sk), sigC)))));
  let kc = kdf(hs, (lbCap, th2)) in {ks}
  let cb = expo(kdf(hs, (lbExp, th2)), lbCB) in
  event ClientAccept(self, peer, tr, cb);
  (if s = sWeak then out(c, (kc, ks))) |
  (new m0: bitstring; event Send(self, peer, cb, dCS, 0, m0); out(c, enc(kc, 0, m0));
   let m1 = (if peer = hA || peer = hB then secretV else m0) in
   event Send(self, peer, cb, dCS, 1, m1); out(c, enc(kc, 1, m1))) |
  (in(c, z0: bitstring); let n0 = dec(ks, 0, z0) in event Deliver(self, peer, cb, dSC, 0, n0)).

let Server({sparams}) =
  in(c, (ra: nonce, gx: G, so: soffer));
  let s = pick(so) in
  new rb: nonce; {newy}
  let th = {thS} in
  let hs = hsk(dh(gx, y), th) in
  let sigS = sign(sk, (ctxS, th, self, pk(sk))) in
  let finS = mac(kdf(hs, lbSfin), h((th, self, pk(sk), sigS))) in
  let tr = (ra, gx, so, rb, dh(g, y), s) in
  event ServerRunning(self, tr);
  out(c, (rb, dh(g, y), s, self, pk(sk), sigS, finS));
  in(c, (idC: host, pkC: pkey, sigC: bitstring, finC: bitstring));
  get certs(=idC, =pkC) in
  let th2 = h((th, self, pk(sk), sigS, finS)) in
  if checksig(sigC, (ctxC, th2, idC, pkC), pkC) = true then
  if finC = mac(kdf(hs, lbCfin), h((th2, idC, pkC, sigC))) then
  let kc = kdf(hs, (lbCap, th2)) in {ks}
  let cb = expo(kdf(hs, (lbExp, th2)), lbCB) in
  event ServerAccept(self, idC, tr, cb);
  (if s = sWeak then out(c, (kc, ks))) |
  (new m0: bitstring; event Send(self, idC, cb, dSC, 0, m0); out(c, enc(ks, 0, m0))) |
  (in(c, z0: bitstring); let n0 = dec(kc, 0, z0) in event Deliver(self, idC, cb, dCS, 0, n0);
   in(c, z1: bitstring); let n1 = dec(kc, 1, z1) in event Deliver(self, idC, cb, dCS, 1, n1)).

process
  {news}
  insert certs(hA, pk(skA)); insert certs(hB, pk(skB)); insert certs(hM, pk(skM));
  out(c, (pk(skA), pk(skB)));
  event Corrupt(hM); out(c, skM); {early}
  ( !Client(hA, skA) | !Client(hB, skB) | {servers} | (phase 1; out(c, {reveal})) )
"""


if __name__ == "__main__":
    import os
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "generated"
    os.makedirs(out, exist_ok=True)
    for name, flags in VARIANTS.items():
        with open(os.path.join(out, f"tls_{name}.pv"), "w") as fh:
            fh.write(model(flags))
