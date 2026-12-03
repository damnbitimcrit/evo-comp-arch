# `eca.xf` Profile T: authenticated transport (`t1`)

| | |
|---|---|
| **Applies to** | `eca.xf` 1.x from draft.3 on. A **session profile** in the sense of [GUARANTEES.md](GUARANTEES.md) §4.14. It is not a stored-stream profile and not a value-attestation profile (§10, SG-10 and SG-11) |
| **Status** | Proposal, unreleased, revised once after an adversarial review (fix round of 2026-12-02, §18). Against GUARANTEES §7.5 it has reached: defined → modelled (E-1, E-2) → checked (ProVerif, unbounded sessions, for one connection; **bounded** TLC checks for the multi-connection parts) → non-vacuous (E-3, with the exceptions listed in §14). E-5 is partial: only the channel binding has a reference check. **Not independently verified (E-7). Not admitted. No finding is mitigated** (D24, D-formal-28 consequences). The review's own re-run is not E-7: it reviewed the evidence before this revision |
| **Decided by** | Owner, D-formal-33 ("Permit authenticated transport or record-level protection where each demonstrably satisfies those guarantees") and D-formal-28 refinements 1 to 3 `[source: architecture/decisions/D-formal-33-exchange-authentication-guarantees.md; D-formal-28-evolvable-codes.md]` |
| **Transport** | TLS 1.3 (RFC 9846, which obsoletes RFC 8446) over a reliable byte stream, with mutual authentication. QUIC is **not** shown equivalent (§13) |
| **Files** | This text (E-1, E-4, E-6). [`models/transport/pv/`](models/transport/pv/): ProVerif model generators (`gen_tls.py`, `gen_psk.py`, `gen_xf.py`), the generated models, the runner `run.py` with every expectation, `results.json`, and `traces/` with every derivation and attack trace (E-2, E-3). [`models/transport/tla/`](models/transport/tla/): bounded TLC models, configurations, runner `run_tlc.py`, `results.json`, and `logs/` with every counterexample. [`models/transport/ref/check_binding.py`](models/transport/ref/check_binding.py): reference computation of the binding, checked against OpenSSL (E-5, partial) |
| **Not edited** | `SPEC.md`, `registry.json`, `ref/` and `vectors/` of `eca.xf`. The draft.3 synthesis integrates §3 and §4 |
| **Evidence tags** | As in GUARANTEES.md: `[source: …]` means the text was opened for this document (§17 lists them), `[computed]` means a command was run and its output read (§16), `[reasoned]` means the argument is given here, and `[unverified]` means not checked |

The keywords MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119 and RFC 8174.

## 0. Summary

Profile T runs an `eca.xf` session inside one mutually authenticated TLS 1.3 connection. TLS authenticates both ends and protects every byte after its handshake. What `eca.xf` adds is small but necessary:
1. **A channel binding in `HELLO`.** `BIND{cb, self, peer}`, with cb an `eca.xf`-specific TLS exporter value of the connection. It proves that the TLS endpoints are the `eca.xf` endpoints, so that a TLS-terminating proxy in between is detected, and it ties sid and Π to the connection (§4.2).
2. **The negotiation inside the channel**, after the TLS handshake. Π (identities, roles, offers, required flags, every contract version, cb) is computed by both sides. The initiator recomputes the selection (§4.3).
3. **An `END{count}` record** in each direction. `close_notify` ends a TLS connection, not an `eca.xf` stream, and an API may report a plain EOF (§5).
4. **Continuation rules** for a logical stream that outlives one connection: who may continue it, where it resumes, and that its decoder state and contract versions carry over unchanged (§6.1). The **relay end rule** (§6.2).
5. **Local rules**: profile and stream kind from configuration, the profile version in ALPN, no 0-RTT, no 0.5-RTT, no post-handshake authentication or tickets, no reduction of any negotiable parameter after a failure, and the commit gate (§3).

How each guarantee is met:

| Guarantee | Verdict for Profile T | Demonstration (mutant caught) |
|---|---|---|
| SG-1 Handshake agreement | **satisfied** (certificate mode); in PSK mode on the complete Π as well (PSK flavour of the model) | ProVerif, unbounded. Caught: cb check removed (attacker as a client of a terminating front end), M1b (both checks removed; also TLC), identity taken from bytes, reflected `SELECT`, profile from bytes, identity echo removed in PSK mode (Selfie). M1a is not representable over TLS (F-T2) |
| SG-2 Downgrade and local policy | **satisfied** | ProVerif. Caught: M2a (offers outside TLS), M2b, required contract on either side (RS-16), stream kind, record version (RS-7); TLC: a continuation under another contract version |
| SG-3 Record origin and integrity | **satisfied** | ProVerif. Caught: M3 (records outside TLS), M4a, M7a, identity from bytes, cb check removed, ungated delivery; TLC: definitions remapped across a continuation (RS-12(1)) |
| SG-4 In order, exactly once | **satisfied** | ProVerif within a connection (M4a); TLC across connections (gap, foreign continuation, stale connection, late freeze without `RESUME`) |
| SG-5 Completeness | **satisfied** | ProVerif (M5 as EOF and as `close_notify`); TLC across connections (connection end as end, second completion of a completed stream) and through a relay |
| SG-6 Session uniqueness | **satisfied** | ProVerif. Caught: M6a (sid without the responder's or the connection's contribution); 0-RTT replay in PSK mode |
| SG-7 Direction and role | **satisfied** | ProVerif. Caught: M7a (three forms), M7b, Selfie in PSK mode (two models) |
| SG-8 Algorithm agility | **satisfied in part**: (a), (c) and (e) checked; (b) and (d) are TLS-native and `[source]` only | ProVerif TLS model: suite offer outside the signed transcript (M8a), chosen suite's identifier outside it (M8b, which also uses one traffic key under two suites); profile from bytes; weak-offer limit witness |
| SG-9 Retry downgrade | **satisfied** by rule T-12, for every negotiable parameter | TLC, bounded. Caught: fallback of contract versions (M9), TLS suites, profile version and authentication mode, and a persisted downgrade |
| SG-10 Stored streams | **out of scope** | Profile T requires a stored-stream profile for recordings and files (§10) |
| SG-11 Relays and attestations | (a), (b) **satisfied**; (c), (d), (f) **out of scope** | TLC: terminating front end detected in both roles, the attacker being one of its clients; relay inventing an end (M11d) and relay silent on a bad end caught |
| SG-12 Failure and commit discipline | **satisfied** | ProVerif. Caught: M12a, M12b, M12c, M12d |
| SG-13 Confidentiality | **claimed**, with forward secrecy | ProVerif. Caught: M13a, M13b; `psk_ke` shown not forward secret, hence excluded |

Findings of the modelling work, each explained where it arises. F-T1 and F-T2 were rewritten and F-T3 withdrawn in the fix round (§18):
- **F-T1.** In certificate mode the **cb check is necessary** against a TLS-terminating front end. With the identity echo alone, an attacker that connects to the front end under its own certificate sends a `HELLO_I` claiming `self` = the front end; the front end's own connection to B makes the echo pass, and B accepts a session with the front end that the front end never ran (`hs_mut_cb`: SG1-R and SG3 false; TLC `front_mut_nocb`). The identity echo is redundant in certificate mode (`hs_mut_idchk` holds) and necessary in PSK mode (F-T5). Both checks are required.
- **F-T2.** Over TLS, a transcript that covers only the `HELLO`s (M1a) gives an attacker nothing to exploit, because every negotiation byte is inside the authenticated channel `[reasoned]`. The models contain no safe-to-ignore records, so M1a's canonical attack cannot even be represented in them, and `hs_mut_tr_hellos` passing is no evidence either way. The transcript check stays: it costs one hash and detects accidental alteration of negotiation bytes between an endpoint's TLS stack and its `eca.xf` codec. It detects no deliberate change by any party that can recompute it, an `eca.xf` relay included (§4.3).
- **F-T3.** Withdrawn. It said that ProVerif cannot reconstruct M1b. It can, with the option `preciseActions`, which ProVerif itself suggested; the earlier runs lacked it.
- **F-T4.** The TLS exporter does not cover the client certificate `[source: RFC 9846 App. F.1]`. cb alone therefore identifies the connection but not the client. Identities come from the TLS stack's authenticated peer, never from `HELLO` bytes (mutant `hs_mut_idbytes` is caught).
- **F-T5.** A pairwise PSK whose holders can both act as server admits the Selfie reflection unless the identity echo is checked. Caught twice: `psk/mut_noid` (TLS PSK model) and `xf/hs_psk_mut_idchk` (the `eca.xf` negotiation over a functionality that tells a PSK server only "the other holder").
- **F-T6.** A logical stream that continues on a new connection must keep its decoder state and its contract versions. Otherwise an attacker-forced cut makes two conformant decoders resolve the same `REPR_REF` differently, the RS-12(1) remap again (`cont_mut_defsperconn`), or interpret later records under another contract version (`cont_mut_nopicheck`). Rule C-4 (§6.1).
- **F-T7.** Where B stops delivering from older connections matters. If it stops only at `Accept`, after it has reported its count in `HELLO_R`, a draining old connection can deliver a record that A then resends, and only the `RESUME` check prevents a duplicate (`cont_mut_late_noidx` caught, `cont_alt_lateabandon` holds). Profile T stops older connections when `HELLO_R` is sent, which makes the count exact, and still requires `RESUME`, which is necessary against a sender that resumes from the wrong point (`cont_mut_gap`).

## 1. Kind, claims and assumptions (AP-2)

**Kind.** Session profile, registry identifier `t1` (proposed; the draft.3 synthesis assigns the number).

**Claims.** Every mandatory session guarantee of GUARANTEES §4.14: SG-1 to SG-9, SG-11(a) and (b), SG-12. Optional claims:

| Optional | Claimed? |
|---|---|
| SG-5 checkpoints | No. Long sessions use continuation (§6.1) or `RP_MARK`-like checkpoints later (OQ-T4) |
| SG-13(a) payload secrecy | Yes: every TLS 1.3 cipher suite is an AEAD that encrypts |
| SG-13(b) forward secrecy | Yes: (EC)DHE in certificate mode, `psk_dhe_ke` in PSK mode. `psk_ke` is not permitted (T-2) |
| KCI resistance | Certificate mode: yes, for sessions with another engine `[source: RFC 9846 App. F.1]`, checked on both sides (`tls/kci_client`, `tls/kci_server`, §11), with a caught KCI mutant (`tls/kci_mut_ownkey`). A session of an engine with itself is excepted: whoever holds A's key is A. PSK mode: no (`psk/lim_kci`) |
| SG-10, SG-11(c), (d), (f) | Not claimed: Profile T is not a stored-stream or attestation profile |

**Attacker models.** AM-1 (network), AM-3 (corrupt peers under their own credentials), AM-4a (forward secrecy: long-term keys revealed after the session), and AM-2 for relays (§6.2).

**Assumptions**, in addition to GUARANTEES §1.6:
- **T-A1, TLS stack.** The TLS 1.3 implementation is correct, reports the authenticated peer identity of the connection and its exporter, and delivers application data in order or fails. This is the ideal functionality that the `eca.xf` models assume (§8.2). The TLS model `tls_*.pv` checks the parts of it that the composition relies on, on a simplified handshake.
- **T-A2, identity mapping.** The owner's trust root maps each accepted certificate, or each pairwise PSK identity, to exactly one engine `id` (AP-4). An implementation's mapping is configuration under A-3.
- **T-A3, one session per connection.** Nothing else runs over a Profile T connection.

## 2. Constructions used (AP-1, E-6)

| Construction | Used through | Reference |
|---|---|---|
| TLS 1.3 full handshake, mutual certificate authentication | the server sends `CertificateRequest`; both sides verify the peer chain against the owner trust root | RFC 9846 §4.4.2, App. C.5 |
| TLS 1.3 with an external pairwise PSK, `psk_dhe_ke` | `psk_key_exchange_modes` | RFC 9846 §4.3.9 |
| TLS 1.3 exporter | `TLS-Exporter(label, context_value, key_length)` from `exporter_secret` | RFC 9846 §7.5 (RFC 8446 §7.5) |
| Exporter label rules | private-use prefix `EXPERIMENTAL`; registered labels SHOULD begin with `EXPORTER` | RFC 5705 §4 |
| Channel-binding practice | one upper-layer authentication instance per connection | RFC 9266 §2, §4.1 |
| ALPN | protocol identifier for `eca.xf` that names the Profile T version (T-7) | RFC 7301 §3.2; RFC 9846 §4.1 (`EncryptedExtensions` in the transcript) |
| SHA-256 | Π.τ and sid, as in draft.2 | SPEC §8.3 |

No new primitive is introduced, and no TLS internal is changed. Profile T reads two values out of the TLS stack, the peer identity and one exporter value, and writes nothing into it except the ALPN identifier.

**Why not the generic `tls-exporter` binding.** RFC 9266 defines the label `EXPORTER-Channel-Binding` with an empty context, and says it gives "only the weaker type of uniqueness": it identifies the TLS connection, not the upper-layer protocol instance `[source: RFC 9266 §2, §4.1]`. A label of `eca.xf`'s own gives the stronger form for free, since "Exporters computed with different labels and contexts are computationally independent" `[source: RFC 9846 App. F.1]`. Profile T still runs one session per connection (T-6), which also satisfies RFC 9266's rule that applications "MUST NOT use the channel binding for more than one authentication mechanism instance on a given TLS connection" `[source: RFC 9266 §4.1]`.

## 3. Profile rules

These are normative for an endpoint that runs Profile T. Each names the guarantee it serves.

| Rule | Text | Serves |
|---|---|---|
| T-1 | TLS 1.3 only (RFC 9846). No earlier version, no DTLS | all |
| T-2 | Mutual authentication, in exactly one of two modes. **Certificate mode**: both sides present certificates that chain to the owner trust root, and each certificate maps to one engine `id`. **PSK mode**: an external PSK held by exactly two engines, with `psk_dhe_ke`. `psk_ke` MUST NOT be offered. External PSKs MUST NOT be combined with certificates: RFC 9846 says "implementations MUST NOT combine external PSKs with certificate-based authentication of either the client or server" `[source: RFC 9846 App. F.1]`. Group PSKs are not permitted (AP-5). Server-only authentication, raw public keys and unvalidated certificates are not permitted (AP-4, `[source: RFC 9846 App. C.5, F.9]`). The mode is configured per peer, and nothing received or any failure changes it (T-12). **Identity fixed at handshake completion.** The client authenticates in the main handshake only: it MUST NOT send the `post_handshake_auth` extension, so a server "MUST NOT send a post-handshake CertificateRequest" and a client that receives one sends a fatal `unexpected_message` alert `[source: RFC 9846 §4.3.6, §4.7.2]`. The peer identity used for checks 3 and 5 of §4.2, for C-1 and for attributing every record is the one the TLS stack reported when the handshake completed, read once. Post-handshake authentication would identify "the client that participated in the original handshake or one to whom the original client delegated the traffic key", and later authentications "do not include each other" `[source: RFC 9846 App. F.1.2, §4.1 note]`; the models fix the identity at the handshake and do not cover a change | SG-1, SG-3, SG-13(b) |
| T-3 | No 0-RTT: an endpoint MUST NOT send or accept `eca.xf` bytes as early data and MUST NOT use the early exporter. TLS "does not provide inherent replay protections for 0-RTT data" `[source: RFC 9846 §8]`, and replays of a ClientHello "produce the same early exporter" `[source: RFC 9846 App. F.5.1]` (AP-14) | SG-4, SG-6 |
| T-4 | No 0.5-RTT: the responder sends no `eca.xf` byte before the TLS handshake has completed, that is, before it has verified the client's `Finished`. A server that sends earlier has "no assurance of either the peer's identity or its liveness" `[source: RFC 9846 §4.5.3, as cited in GUARANTEES SG-1]`. Together with T-17 this means that no offer or other `eca.xf` byte ever goes to an unauthenticated peer | SG-12(h) |
| T-5 | No resumption in `t1`: every connection runs a full handshake with certificates or with the external PSK. Resumption ties a connection to the original one `[source: RFC 9846 §2.2]`, but the models do not cover it (OQ-T2). A server MUST NOT send `NewSessionTicket`, which TLS allows whenever the client's hello carried `psk_key_exchange_modes` `[source: RFC 9846 §4.7.1]`, as it does in PSK mode. A client that receives one discards it, as RFC 9846 requires of clients that "do not support resumption" `[source: RFC 9846 §4.7.1]`, and never offers a ticket | SG-1, SG-6 |
| T-6 | One `eca.xf` session per TLS connection. It begins with the first application-data byte in each direction and ends with `END`. After `END` in both directions the endpoints close the connection with `close_notify` | SG-6, AP-15 |
| T-7 | **ALPN carries the profile version.** The client offers one ALPN identifier per Profile T version it is configured to run with this peer, best first: `eca.xf/t1` for this version (proposed; to be registered), a later version its own identifier. The server selects one or fails with `no_application_protocol`, and the selection "SHALL be definitive for the connection" `[source: RFC 7301 §3.2]`. In TLS 1.3 the selection travels in `EncryptedExtensions`, which is in the transcript that both `Finished` messages authenticate `[source: RFC 9846 §4.1, transcript message list]`, so the choice is authenticated within the handshake. A client aborts if the server selects none, or one it did not offer. Across handshakes, T-12 keeps the offered list from shrinking | SG-7(b), SG-8, SG-9 |
| T-7a | **The exporter label is specific to the profile version.** `t1` uses `EXPERIMENTAL eca.xf T1 binding` (§4.2); every later version MUST use a different label. Two ends that disagree on the version then compute different cb values, and check 2 of §4.2 fails (`check_binding.py` (e), §12) | SG-1, SG-8 |
| T-8 | Profile and stream kind are local. An endpoint decides from configuration that it runs Profile T with this peer, and in which role. A peer's bytes can neither select another profile (mutant `hs_mut_strip`) nor declare the stream a file (mutant `hs_mut_kind`). A received `HELLO.role` that differs from the expected one is refused (AP-11, RS-3) | SG-2, SG-7(b), SG-8 |
| T-9 | Binding: §4.2 | SG-1, SG-3, SG-6, SG-11(a) |
| T-10 | Negotiation inside the channel, with recomputation, required contracts, and record versions valid under Π: §4.3 | SG-2 |
| T-11 | `END{count}` closes each direction; nothing else does: §5 | SG-5 |
| T-12 | Retry: after a failure an endpoint never reduces, drops or replaces anything it offers or accepts, in any negotiable parameter: TLS cipher suites, groups and signature algorithms, the authentication mode (T-2), the ALPN list and so the profile versions (T-7), and the `eca.xf` offers. A failure before `Accept` changes no persistent state except a bounded back-off (AP-13). TLS 1.3 authenticates its negotiation within one handshake only `[source: RFC 9846 §4.1, §4.5.3]`, and fallback retries are what "active attackers could exploit" `[source: RFC 7507 §1]`. For the `eca.xf` offers alone, the alternative design with an authenticated indication of the original offer is admissible too, and is checked (§10 SG-9, `retry_indicator`); it does not cover the TLS-level parameters (`retry_indicator_suite`) | SG-9 |
| T-13 | Commit gate: §5.3 | SG-12 |
| T-14 | Fail closed. A TLS alert, a record that fails AEAD verification, or a refused `BIND` ends the session. No later record is delivered. Records delivered before stay delivered, and the stream is incomplete (SG-12(g)) | SG-4, SG-12 |
| T-15 | Key usage limits are TLS's: implementations "MUST either close the connection or do a key update … prior to reaching these limits" `[source: RFC 9846 §5.5]` | SG-3 (A-1) |
| T-16 | Continuation and relays: §6 | SG-4, SG-5, SG-11(b) |
| T-17 | The `eca.xf` initiator MUST be the TLS client, and the responder the TLS server. A TLS server never sends `HELLO_I` | SG-12(h), AP-16 |
| T-18 | **Key usage.** The private key of a Profile T certificate, and a Profile T external PSK, are used for Profile T only: not as a Profile R static key, not to sign attestations or stored streams, not for any other TLS application (AP-6) `[reasoned]` | SG-8(b), AP-6 |
| T-19 | **Validity.** Profile T certificates are short-lived or checked for revocation, with lifetimes no longer than the trust root's epoch for that engine (GUARANTEES §1.4). After an AM-4 compromise of an engine key, impersonation lasts until the certificate expires or is revoked `[reasoned]` | SG-1 under AM-4 |
| T-20 | **Bounded work before authentication.** A server bounds the client certificate chain it parses and validates, in total size and depth (values are draft.3's, AP-16). TLS itself allows a `certificate_list` of up to 2^24 − 1 bytes `[source: RFC 9846 §4.5.1]` | AP-16 |

## 4. Session handshake

### 4.1 Flow

```
I                                   R
|------ TLS 1.3 handshake, mutual authentication ------|   (T-1 to T-5)
| HELLO_I{role=I, nonce, OFFER*, BIND}  ->             |   first app-data bytes
|            <- HELLO_R{role=R, nonce, OFFER*, BIND}    |
|            <- (safe-to-ignore records)*              |
|            <- SELECT_R{transcript=τ_R, CHOICE*}      |
| SELECT_I{transcript=τ_I, CHOICE*}  ->                |
| content records ... END{n}  ->                       |
|            <- content records ... END{n'}            |
| close_notify <-> close_notify                        |
```

Every message above the TLS handshake travels inside TLS application-data records. There is no `AUTH` child in a Profile T `SELECT`; one that carries `AUTH` is refused (`E_UNEXPECTED`), as in Profile R `[source: profile-record.md §3.1]`.

The two directions carry exactly these negotiation records, as in Profile R `[source: profile-record.md §3.1]`:
- I→R: `HELLO_I SELECT_I`, then content records. I sends nothing between `HELLO_I` and `SELECT_I` (`E_UNEXPECTED`).
- R→I: `HELLO_R (safe-to-ignore top-level records)* SELECT_R`, then content records.

So each direction's negotiation bytes are a fixed sequence, and the transcript order of §4.3 does not depend on how the two directions interleave in time.

### 4.2 The binding: `BIND`

`BIND` is a child of `HELLO` with the layout `cb:bytes32  self:bytes16  peer:bytes16`:
- `cb = TLS-Exporter("EXPERIMENTAL eca.xf T1 binding", "", 32)`, computed from the connection's `exporter_secret` `[source: RFC 9846 §7.5]`. The context is provided and empty, as RFC 9846 recommends for new uses: "New uses of exporters SHOULD provide a context in all exporter computations, though the value could be empty" `[source: RFC 9846 §7.5]`. The label uses RFC 5705's private-use prefix: "Label values beginning with 'EXPERIMENTAL' MAY be used for private use without registration" `[source: RFC 5705 §4]`. On adoption the label to register is `EXPORTER-eca.xf-T1-binding`. 32 bytes meet RFC 9846's rule that an exporter used as a channel binding "MUST be large enough to provide collision resistance" `[source: RFC 9846 App. F.1]`.
- `self` is the sender's engine `id`.
- `peer` is the engine `id` of the intended peer.

A receiver checks, in order, as soon as the `HELLO` is decoded:
1. `BIND` is present exactly once (`E_PEER` if absent; `E_DUPLICATE` if repeated).
2. `cb` equals its own exporter value for this connection (`E_AUTH`).
3. `self` equals the engine `id` that its TLS stack authenticated for the peer: the mapped certificate in certificate mode, or the other holder of the PSK in PSK mode (`E_PEER`).
4. `peer` equals its own engine `id` (`E_PEER`).
5. In certificate mode, the initiator also checks that the authenticated server identity is the peer it intended to reach (`E_PEER`).

Error codes `E_AUTH` (20) and `E_PEER` (22) are Profile R's proposed codes, shared so that the two profiles report the same conditions alike `[source: profile-record.md §3.2]`.

**Why both cb and the identity echo.** They close different gaps:
- **cb is necessary in certificate mode.** A TLS-terminating front end that holds the server's certificate and serves any authenticated client, as load balancers and service-mesh proxies do, has two connections, and their exporter values differ: checked against OpenSSL in `check_binding.py` (c) `[computed: §16 R5]`, and modelled as T-uniq in the TLS model. Without the cb check, an attacker M connects to the front end F under its own certificate, F opens its own connection to B as F and forwards verbatim, and M sends `HELLO_I{BIND{cb = anything, self = F, peer = B}}`. B's TLS peer is F, so the identity echo passes, and B accepts a session with F that F never ran, delivering M's values as F's. ProVerif reconstructs this attack (`hs_mut_cb`: SG1-R and SG3 false) and TLC exhibits it (`front_mut_nocb`) `[computed: §15]` (F-T1). With cb, M would need the exporter value of F's connection to B, which it does not have.
- **The identity echo is necessary in PSK mode, and redundant in certificate mode.** The exporter does not depend on the client's certificate: the exporters "do not include the client's certificate; future applications which wish to bind to the client's certificate may need to define a new exporter that includes the full handshake transcript" `[source: RFC 9846 App. F.1]` (F-T4). In PSK mode a TLS server knows only that its peer holds the PSK, and the echo is what stops the Selfie reflection, where an engine's own handshake is rerouted back to it `[source: RFC 9846 App. F.8]` (F-T5: `psk/mut_noid`, `xf/hs_psk_mut_idchk`). In certificate mode the TLS stack reports the client's identity and cb ties the session to the connection, so the echo adds nothing that the models can detect (`hs_mut_idchk` and `front_mut_noid` hold).
- Removing both checks (M1b) is caught too: `hs_mut_cbid` (SG1-I, SG1-R, SG2a and SG3 false) and `front_mut_cbid`. Both checks are required in both modes, so that one rule serves both.

**`BIND` is safe-to-ignore and not copy-safe** (proposed type `0x141`, id 80). Ignoring it lets a reader believe nothing more than without it (Rule 5.1): a reader that does not run Profile T gets no authentication from it either way. A Profile T endpoint always understands it, and refuses a `HELLO` without it (check 1). A draft.2 reader skips it, so a Profile T `HELLO` remains a valid `HELLO`. This is the same argument as Profile R's `RP_OFFER` `[source: profile-record.md §3.1]` `[reasoned]`.

**Relation to AP-15.** AP-15 asks for an exporter "with an `eca.xf`-specific label and a context that includes Π.τ". cb is carried in `HELLO`, before Π.τ exists, so its context cannot include Π.τ. Π.τ is bound in the way AP-3 allows: "carried inside the already-authenticated channel and confirmed through a channel binding". The channel is TLS, and cb confirms that the channel's endpoints are the `eca.xf` endpoints. The models check that this composition gives SG-1 with the complete Π (§9). AP-15's wording should allow this form; that is OQ-T1 for the draft.3 synthesis.

### 4.3 Negotiation, Π and sid

- **Transcript.** τ_R = SHA-256 of the concatenation, in this fixed order, of `HELLO_I`, then `HELLO_R`, then every safe-to-ignore record R sent after `HELLO_R`, each as a complete record (§4.1 fixes what each direction carries, so the order does not depend on timing). τ_I = SHA-256 of the same bytes followed by `SELECT_R`. So the two `SELECT`s differ, and each side's covers what it saw last (AP-10). R checks `SELECT_I.transcript` against its own τ_I (`E_DOWNGRADE`).
- **What the transcript check does and does not do.** τ is an unkeyed hash computed inside each hop's TLS connection. It detects accidental alteration of negotiation bytes between an endpoint's TLS stack and its `eca.xf` codec. It detects no deliberate change by anyone who can recompute it. An `eca.xf` relay is an endpoint of both its hops, so it can rewrite `HELLO` and `SELECT` and recompute τ, and the downstream end never sees the upstream τ: against a relay, τ gives nothing, and the guarantees are per hop (SG-11(b), §6.2). What authenticates the negotiation is the TLS channel, tied to the `eca.xf` endpoints by `BIND` (F-T2).
- **`SELECT_I`'s own children.** No transcript covers them: `SELECT_I` is the last negotiation record. Their bytes are authenticated by the channel, like any record (SG-3), so R receives what I sent `[reasoned from T-rec and SG3]`, and a safe-to-ignore child of `SELECT_I` stays forwardable opaquely (D-formal-28 refinement 1). They are not part of Π.τ.
- **Selection.** R computes Sel(O_I, O_R) with draft.3's function and policy. I recomputes it from the offers as sent and received, and refuses any other choice (`E_DOWNGRADE`, M2b).
- **Required contracts.** A contract that the local policy marks required must be offered by the peer and chosen (`E_NO_COMMON`, RS-16).
- **Π.** Π = (the two engine ids and their roles; both complete offers, `min` values, required flags and minors included; every choice; the TLS profile `t1` with the connection's cipher suite; cb). Π.τ is τ_I.
- **sid** = SHA-256("eca.xf t1 sid" ‖ cb ‖ τ_R). It depends on the connection (cb, unique per connection, T-uniq), on both nonces and both offers through τ_R.
- **Content under Π.** Every content record's version and required children must be those that Π's contract versions allow, or the record is refused (SG-2(c), RS-7).

`Accept` happens at I after it sends `SELECT_I`, and at R after it has checked `SELECT_I`. Before `Accept` nothing is delivered or committed (SG-12(f)).

## 5. Records after the handshake

### 5.1 What TLS gives, and what `eca.xf` adds

| Property | TLS 1.3 gives | `eca.xf` adds in Profile T |
|---|---|---|
| Record integrity and origin | AEAD per record under per-direction traffic keys: an attacker should not be able "to craft a new record which is different from an existing record which will be accepted by the receiver" `[source: RFC 9846 App. F.2]` | Nothing, once `BIND` has shown that the TLS endpoints are the `eca.xf` endpoints. Every `eca.xf` record, `DEFS` and unknown ignorable children included, is inside TLS (SG-3) |
| Order, no replay, no deletion inside a connection | Implicit 64-bit sequence number in the per-record nonce, per direction `[source: RFC 9846 §5.3]` | Nothing inside a connection. Across connections: the continuation rules of §6.1 |
| Direction separation | `client_write_iv` and `server_write_iv`, separate keys `[source: RFC 9846 §5.3]` | Role-specific τ in `SELECT` (§4.3) |
| Truncation | `close_notify`: "If a transport-level close is received prior to a 'close_notify', the receiver cannot know that all the data that was sent has been received" `[source: RFC 9846 §6.1]` | `END{count}`. `close_notify` ends the connection, not the stream: a stream may continue on another connection (§6.1), and APIs often report `close_notify` and a TCP close alike as end of file `[reasoned]` |
| Binding of the negotiated contract versions and capabilities | None: TLS knows nothing of `eca.xf`'s negotiation | The negotiation runs inside the channel, `BIND` ties it to the connection, and sid and Π include cb (§4) |
| Completeness through relays | None beyond the hop | The relay end rule R-1 (§6.2) |
| Stored streams, recordings | None: TLS protection is between the two endpoints and ends with the connection | Out of scope: a stored-stream profile is required (§10) |
| Unique session identity | "Any two distinct handshakes should produce distinct, unrelated session keys" `[source: RFC 9846 App. F.1]`, so exporter values differ | sid includes cb |
| Confidentiality and forward secrecy | AEAD encryption; (EC)DHE `[source: RFC 9846 App. F.1]` | Nothing; `psk_ke` is excluded (T-2) |

### 5.2 `END`

**Definitions.**
- A **content record** is every top-level record of a direction after its `SELECT`, except Profile T's own control records `END`, `RESUME` and `INCOMPLETE`: `VALUE`, `DEFS`, `ERROR`, and every other top-level record, known or unknown, must-understand or safe-to-ignore.
- A content record is **delivered** when the receiver's TLS layer passes it to the `eca.xf` decoder, whatever the decoder then does with it. A record the decoder refuses (unknown critical element, failed check, invalid under Π, undefined reference) is still delivered and still counted. This is GUARANTEES §3's `Deliver`: "B's protection layer releases m to the `eca.xf` decoder".

`END{count:uvarint}` is a top-level, must-understand record (proposed type `0x148`, id 82, unless draft.3's own end trailer from RS-12 takes its place with the same meaning). It is the last record of a direction, and `count` is the number of content records the sender sent in that direction of the logical stream (§6.1).
- B produces `Complete(count)` only when `count` equals the number of content records it delivered, refused ones included (`E_DOMAIN` otherwise). So a refusal never makes `Complete` unreachable; what a refusal blocks is decided by SG-12(c), per operation, through deps⁺ (§5.3).
- A `close_notify` without a preceding `END`, a TCP close, a timeout and a TLS alert each produce `Abort(E_INCOMPLETE)` of the session (code 21, shared with Profile R), never `Complete`. The logical stream may still continue on a new connection (C-5).
- After `END`, any further record in that direction is `E_UNEXPECTED`.

### 5.3 Events and the commit gate (SG-12)

An implementation emits the §3 events of GUARANTEES at these points: `Accept` as in §4.3; `Deliver(i, m)` when the decoder receives the i-th content record of a direction from the TLS stack after `Accept`, before it decides whether to refuse anything in it; `Complete(n)` on a valid `END{n}`; `Refuse(x)` when the decoder refuses an element. The `rec` models emit `Deliver` for every received record, refused ones too (§9). The commit gate is:
- a commit depends only on delivered content (SG-12(a));
- a refused element (unknown critical, failed check, invalid under Π) never enters deps⁺ of a commit (SG-12(b));
- a refusal blocks only operations that depend on the refused element (SG-12(c)): in the model, a later record whose operation depends only on itself still commits after an earlier record is refused;
- a completeness-dependent operation commits only after `Complete` (SG-12(d)).

## 6. Streams that outlive a connection, and relays

### 6.1 Continuation (bounded model `TCont`)

A logical stream may need more than one connection: a connection is cut, a key-usage limit is reached (T-15), or a peer restarts. Each connection carries its own session (T-6). The logical stream is identified by `lsid`, the sid of its first session.

The rules are per direction and symmetric: in each direction the sender is "A" and the receiver "B" below, and both directions of a logical stream continue on the same new connection. The model `TCont` checks one direction (§8.3).

- **C-1, who may continue.** A continuing session's `HELLO`s carry `CONTINUES{lsid:bytes32, delivered:uvarint}` (must-understand child of `HELLO`, proposed type `0x144`, id 81). `delivered` is the number of content records (§5.2) of lsid that the sender has delivered from its peer. B accepts a continuation only if the session's TLS-authenticated peer is the original peer of lsid, in the same roles (`E_PEER`), and only if lsid is open: B refuses `CONTINUES` for a logical stream it has completed (`E_UNEXPECTED`), so that a reconnect after a lost acknowledgement cannot complete it twice (`cont_mut_aftercomplete`).
- **C-2, where it resumes.** When B sends `HELLO_R` with `CONTINUES{delivered = d}`, it first stops delivering from every earlier connection of lsid and aborts them, so that d is final; records still in flight on them are discarded. A resumes from d + 1, as B reported it inside the authenticated channel. A refuses a reported d larger than the number of content records it has sent (`E_DOMAIN`). A continuation's first content record is `RESUME{start:uvarint}` (must-understand, proposed type `0x150`, id 84), and B checks that `start` = its own delivered count + 1 (`E_DOMAIN`). After that, TLS order gives the positions. `RESUME` is mandatory. The initiator applies the same rule to its own receiving direction when it sends `HELLO_I`.
- **C-3, how it ends.** Only `END{total}` completes the logical stream, with `total` counted over the whole logical stream, and only once. A connection end, clean or not, never does.
- **C-4, decoder state and contract versions.** The decoder state of a direction belongs to the logical stream, not to a connection. `DEFS` records are content records: they are counted by `delivered`, `RESUME` and `END`, and the definitions of SPEC §6.7 are numbered from 0 across the whole logical stream, as if its content records were one stream after the first session's `HELLO` and `SELECT`. A resends exactly the content records from d + 1, byte for byte as first encoded; it never re-encodes them. A continuation MUST negotiate the same contract versions (major, minor, label) and capabilities as the logical stream's first session; both ends check this after selection and abort the continuation otherwise (`E_DOWNGRADE`). The stream is then incomplete, and a new logical stream starts afresh. The Profile T layer consumes a continuation's `HELLO` and `SELECT`; the decoder sees one `eca.xf` stream per direction.
- **C-5, lifecycle.** A connection that ends without `END` aborts its session (`E_INCOMPLETE`), not its logical stream. The logical stream stays open, with nothing completeness-dependent committed, until it completes on a continuation or a local policy timeout abandons it. Only then are its provisional results discarded (SG-12(e)).

**Why C-4.** Without it, an attacker-forced cut makes two conformant implementations disagree. A defines `REPR`#0 with scale 0.5 and #1 with scale 1000 on the first connection; the attacker resets it after #0 was delivered; on the continuation A resends `DEFS{scale 1000}` and a `VALUE{REPR_REF 0}`. A decoder that starts a fresh table on the new connection resolves `REPR_REF 0` to 1000, where A meant 0.5: the RS-12(1) remap again, with every TLS and Profile T check passing (`cont_mut_defsperconn`, F-T6). Likewise, a continuation negotiated after B was upgraded would have the records encoded under the first session's versions interpreted under the new ones (`cont_mut_nopicheck`).

**Why `HELLO_R` is the freeze point.** If B stopped older connections only at `Accept`, after `SELECT_I`, a draining old connection could deliver record d + 1 after B reported d, and A would send d + 1 again; only the `RESUME` check would refuse the duplicate (`cont_mut_late_noidx` caught; `cont_alt_lateabandon` holds). Freezing at `HELLO_R` makes the reported count exact, so an honest sender resumes at the right point even without `RESUME` (`cont_mut_noidx` holds). `RESUME` is kept because it is necessary against a sender that resumes from the wrong point (`cont_mut_gap`), and because it keeps the guarantee if an implementation freezes late (F-T7).

The design alternative, an explicit index in every content record (`CheckMode "record"`), is also checked and also holds. `RESUME` costs one record per connection instead of one field per record.

### 6.2 Relays (bounded model `TRelay`)

A **transport relay** (router, TCP proxy, message queue) that forwards TLS bytes is part of the network, and every guarantee holds end to end through it (SG-11(a)). A **TLS-terminating proxy**, such as a load balancer holding the server's certificate, is not a transport relay: it has two connections, and `BIND` fails across it (§4.2, `TFront`). It must either be removed from the path or become an `eca.xf` relay that ends a Profile T session on each side.

An **`eca.xf` relay** gives per-hop guarantees only (SG-11(b)). Rule **R-1**, per logical stream: a relay sends `END{count}` downstream only after it has received a valid `END` upstream for the same content. If the upstream logical stream ends without a valid `END`, because it is abandoned (C-5) or because its `END` fails the count check, the relay sends `INCOMPLETE{forwarded:uvarint}` (top-level, must-understand, proposed type `0x14C`, id 83) downstream and closes. An upstream connection that ends without `END` is not yet the end of the upstream logical stream (C-5): the relay keeps its downstream logical stream open meanwhile, and may itself continue it on a new downstream connection. A downstream endpoint that receives `INCOMPLETE` aborts with `E_INCOMPLETE`. The downstream endpoint learns nothing about what the relay received or negotiated upstream (RS-12(4)); end-to-end statements about values need attestations (SG-11(c)), which Profile T does not provide. `TRelay` checks R-1 for one connection per hop; continuation through a relay is not modelled (§8.3).

## 7. Error codes

| Code | Name | Where |
|---|---|---|
| 20 | `E_AUTH` | cb mismatch; a TLS record that fails verification (reported by the TLS stack as an alert) |
| 21 | `E_INCOMPLETE` | `close_notify`, TCP close or timeout before `END`; `INCOMPLETE` from a relay |
| 22 | `E_PEER` | `BIND` absent; `self` or `peer` not as expected; a continuation from another peer; server identity not the intended one |

The numbers are Profile R's proposals `[source: profile-record.md §3.2]`. Other conditions reuse draft.2 codes: `E_DOWNGRADE` (18: transcript mismatch, recomputed selection differs, a continuation whose contract versions differ from its logical stream's), `E_NO_COMMON` (17), `E_UNEXPECTED` (9: `AUTH` in `SELECT`, a record between `HELLO_I` and `SELECT_I`, a record after `END`, `CONTINUES` for a completed logical stream), `E_DOMAIN` (12: `END` count, `RESUME` start, a reported `delivered` above what was sent), `E_REF` (an undefined `REPR_REF`/`PROV_REF`, a per-value refusal), `E_DUPLICATE`.

## 8. Symbolic models (E-2, E-3)

### 8.1 Tool and its provenance

- `apt-get install -y proverif` and `apt-get install -y tamarin-prover`, after `apt-get update`, both printed `Unable to locate package` (exit 100) `[computed: §16 R1]`.
- The host has the Nix package manager installed, configured with `require-sigs = true`, the single substituter `https://cache.nixos.org/` and the single trusted key `cache.nixos.org-1:6NCHdD59X431o0gWypbMrAURkbJ16ZPMQFGspcDShjY=` `[computed: §16 R2]`. ProVerif 2.05 was installed through it from nixpkgs. Its store path `/nix/store/1yq9s2jllc2d93mgxb941sxj7dl1h7gx-proverif-2.05` carries the signature `cache.nixos.org-1:MVJQ…ZBw==`, which Nix verified on download under `require-sigs` `[computed: §16 R2]`. No unsigned binary was downloaded.
- TLC is `tla2tools.jar` version 2026.11.28, the same jar as Profile R's checks.

ProVerif handles unboundedly many sessions. Its answers are "true" (proved), "false" (an attack trace was reconstructed), or "cannot be proved", which "is a 'don't know' answer" `[source: ProVerif manual 2.05 §3.3.1]`. A mutant counts as caught only on "false".

**The `preciseActions` setting.** The `hs` models set `preciseActions = true`, which makes ProVerif consider only derivations in which each input of the process "has been uniquely instantiated for each execution of the considered input", "possibly at the cost of performance and termination" `[source: ProVerif manual 2.05 §6.6.2; §6.2, the [precise] option]`. Before the fix round they did not, and two mutants (`hs_mut_cb`, `hs_mut_cbid`) gave "cannot be proved" while ProVerif's own log suggested "adding a [precise] option"; the evidence read the first as "no attack" and the second as "not reconstructible". Both are real attacks that ProVerif reconstructs with the setting (§18). Settings of this kind "never sacrifice soundness … when ProVerif says that a property is satisfied, then the model really does guarantee that property, regardless of how ProVerif has been configured" `[source: ProVerif manual 2.05 §6.6.2]`, so the `rec`, `tls` and `psk` models, which give no "cannot be proved" on any targeted query, keep the default. No variant now expects "cannot be proved"; `run.py`'s `INCONCLUSIVE` table is empty.

### 8.2 Modules

| Module | Tool | What it covers | Scope |
|---|---|---|---|
| `pv/gen_tls.py` → `tls_*.pv` | ProVerif | The TLS interface the `eca.xf` models assume: injective agreement of each side with its peer's run on the suite offer, suite, randoms and key shares (T-auth-C, T-auth-S); exporter uniqueness per connection (T-uniq, T-uniq-C); record integrity and order per direction (T-rec); secrecy (T-secret) and forward secrecy (T-fs). KCI on each side (K-auth-C, K-auth-S), with a KCI mutant (a client that also accepts a server signature under its own key) | Unbounded sessions. hA and hB each as client and as server; attacker with certificate hM. Two suites, one "broken": its traffic keys are published. Phase 1 reveals all long-term keys. The KCI variants reveal hA's (client side) or hB's (server side) key at the start |
| `pv/gen_psk.py` → `psk_*.pv` | ProVerif | PSK mode with the `eca.xf` `BIND`: agreement, record origin, cb uniqueness, secrecy; Selfie; 0-RTT; `psk_ke`; KCI witness | Unbounded sessions. Pairwise PSK hA–hB, each able to be client and server; attacker PSK with hA; honest PSK revealed in phase 1 (in `lim_kci`, at the start) |
| `pv/gen_xf.py`, scope `hs` → `xf_hs_*.pv` | ProVerif, `preciseActions` | The `eca.xf` layer over an ideal TLS functionality: `BIND`, negotiation, Π, sid, local policy on both sides, delivery gate, one `VALUE` each way. A TLS-terminating front end hF that holds hB's certificate and serves any client, the attacker included. PSK flavour (`hs_psk_*`): the functionality tells a server only "the other holder of the PSK" | Unbounded sessions. Certificate flavour: hA and hB each in both roles, self-sessions included; attacker connects as hM to both and to the front end. PSK flavour: pairwise PSK hA–hB, each in both roles; attacker PSK with hA; no self-sessions and no front end |
| `pv/gen_xf.py`, scope `rec` → `xf_rec_*.pv` | ProVerif | Three `VALUE`s and `END` in each direction, record versions, critical unknowns, commits, connection rotation by `close_notify`, a secret in a record | Unbounded sessions. hA initiates to hB; attacker connects to hB as hM |
| `tla/TCont.tla` | TLC, bounded | Continuation across connections (§6.1): C-1 to C-4, with a definition table as decoder state, Π.ver per session and an honest B that may upgrade between connections | One direction; 3 content records (two `DEFS`, one `VALUE`); 3 or 4 connections; attacker connections under M with records built from its knowledge, which grows with every record A sends |
| `tla/TFront.tla` | TLC, bounded | A TLS-terminating front end F between A and B, which also serves the attacker M | A's connection lands at B or at F; M's connection to F; F's connection to B for each |
| `tla/TRelay.tla` | TLC, bounded | Relay rule R-1 | 2 values; both hops cuttable; an upstream peer that may send a wrong `END` count |
| `tla/TRetry.tla` | TLC, bounded | Retry chains (T-12) over every negotiable parameter | 2 chains of up to 3 attempts; 4 parameters (contract versions, TLS suites, profile version, authentication mode), 2 options each; B's offer may differ between attempts |

**The ideal TLS functionality in `xf_*.pv`.** A connection request is addressed to an identity over a private channel `kx(X)`. The connection gets fresh per-direction keys and a fresh exporter secret, each combined with the server's fresh value (as TLS 1.3 keys depend on the server's random and key share). The client knows the server's identity it addressed; in certificate mode the server learns the client's identity from the functionality, in the PSK flavour only "the other holder" of the PSK the connection used (`kxp(P)`), and either holder's server may answer, the client's own included. The identity is fixed when the connection is set up (T-2). When the peer is the attacker's identity hM, the attacker receives the keys. The attacker cannot choose its own TLS randomness or key shares inside the functionality; that rests on T-uniq in `tls_*.pv`, and the composition is `[reasoned]` (OQ-T3). Records are concrete: AEAD with the record sequence number as nonce, on the public channel, so the attacker can drop, cut, reorder, replay and inject records. `tls_*.pv` checks, on a concrete simplified handshake, the properties that this functionality provides: agreement on identities (T-auth), per-connection exporter uniqueness (T-uniq), record integrity and order (T-rec). The composition step from `tls_*.pv` to the functionality is `[reasoned]`, not machine-checked (§9).

### 8.3 Bounds, compared with GUARANTEES §7.2

| Guarantee | §7.2 minimum | Here |
|---|---|---|
| SG-1, SG-2 | 2 honest principals in both roles, attacker credentials, ≥ 2 sessions, 2 versions, 2 algorithms | Unbounded sessions; hA, hB in both roles plus hM, hF (`hs`, `tls`); versions v1 < v2 (and v0 that no honest offer contains); 2 TLS suites (`tls_*`); 2 profiles (`hs_mut_strip`); TLC retry over 4 parameters |
| SG-3, SG-4 | ≥ 3 records each way, both directions | 3 `VALUE`s + `END` each way (`rec`); across connections 3 content records, **one direction only** (TLC) |
| SG-5 | ≥ 2 records and an end; attacker-triggered close | Yes: attacker-scheduled `close_notify` rotation and `tcpFin`; TLC cuts |
| SG-6 | 2 sessions, same pair, same keys | Unbounded |
| SG-7 | Self-session; PSK shared by 2 | Self-sessions reachable (R-acc-self, certificate flavour); PSK shared by hA and hB, each in both roles, in `psk_*` and in the PSK flavour of `hs` |
| SG-8 | 2 suites, one broken | `tls_*`: sStrong, sWeak (traffic keys of sWeak sessions published) |
| SG-9 | Chain ≥ 2, injectable failure | 3 attempts, 2 chains (TLC) |
| SG-11 | 2 hops, one relay compromised, one converting relay, 2 values | `TRelay`: 2 hops, relay honest, upstream peer possibly faulty; `TFront`: terminating front end with the attacker as a client. **Short of §7.2**: no compromised relay, which is AM-2 and gets no end-to-end guarantee by definition (SG-11(b)), so a model of it could only confirm that nothing holds; no converting relay, whose output a channel cannot attest (SG-11(e)); no continuation through a relay |
| SG-12 | refused dependency, independent op, completeness-dependent op | Yes (`rec`) |
| SG-13 | fresh secret in a record; reveal after the session | Yes (`rec` secret; `tls`/`psk` phase 1) |

**Other shortfalls, stated so that nothing is claimed beyond them.** The `rec` scope has hA only as initiator and hB only as responder, no front end, and no initiator policy check (two-role principals, the front end and policy on both sides are in `hs`; §9 item 10). `TCont` checks one direction; the rules are per direction and the two directions share only the connection, so the other direction is the same model with the roles renamed `[reasoned]`. The `xf` models contain no safe-to-ignore records and map each `eca.xf` record to one TLS record at a fixed sequence number, so ignorable children, the transcript order and a `close_notify` in the middle of a record are argued, not checked (§4.3, F-T2). No model covers post-handshake authentication, tickets or resumption; T-2 and T-5 exclude them.

## 9. Faithfulness (E-4)

**Model message to wire.**

| Model | Wire |
|---|---|
| `(tHELLO, role, nonce, offer, req, cb, self, peer)` | `HELLO{role, nonce, OFFER*}` with `BIND{cb, self, peer}`; `req` stands for the required flags of the draft.3 `OFFER` (RS-16) |
| `(tSELECT, tau, ch)` | `SELECT{transcript, CHOICE*}` |
| `(tVALUE, rv, crit, m)` | a `VALUE` whose record version is `rv`, and which contains an unknown must-understand child iff `crit = cUnk` |
| `(tEND, n)` | `END{n}` |
| `closeNotify`, `tcpFin` | TLS `close_notify` alert, TCP FIN without `close_notify` |
| `aenc(k, i, m)` with i the record's position | a TLS 1.3 record under the direction's traffic key, nonce from sequence number i `[source: RFC 9846 §5.3]` |
| `expo(exs, lbCB)` | `TLS-Exporter("EXPERIMENTAL eca.xf T1 binding", "", 32)` |
| `h((lbSid, cb, tau1))` | sid (§4.3) |
| `TCont`: `BHello(k)`, which sets `conn[k].ack` and, with `Abandon = "hello"`, aborts older connections; `BAccept(k)`, a separate later step | `HELLO_R` with `CONTINUES.delivered`, and the freeze of C-2; B's `Accept` after `SELECT_I` |
| `TCont`: `VRec(i, v)` with `CheckMode = "start"`, B checking i only on the first record of a connection | `RESUME{start = i}` followed by positional content records |
| `TCont`: `Content` = two `Def(s)` then `Val(0)`; `bTable` | two `DEFS` records and a `VALUE` with `REPR_REF 0`; the decoder's definition table (SPEC §6.7) |
| `TCont`: `conn[k].ver` = Sel(A's offer, B's offer at `BHello`) | the contract versions of the session on connection k (C-4) |
| `TCont`, `TRelay`: `EndRec(t)` | `END{t}` |
| `TRelay`: `IncRec` | `INCOMPLETE{forwarded}` |
| `TFront`: `Hello(cb, self, peer)` with `cb` the connection number | `HELLO` with `BIND`; distinct connections have distinct exporter values (T-uniq) |
| `TRetry`: dimensions `ver`, `suite`, `alpn`, `mode` | `eca.xf` offers; TLS `cipher_suites`, `supported_groups`, `signature_algorithms`; ALPN list (T-7); authentication mode (T-2) |

**Model event to code.** `OfferSent` when `HELLO` is sent; `Running` just before `SELECT` is sent; `Accept` as in §4.3; `Send` per content record; `Deliver` when a content record leaves the TLS layer for the decoder, refused records included (§5.3); the `rec` models emit it in whichever branch of the decoder's verdict runs, and no query depends on the order of `Deliver` and the verdict; `SendEnd`/`Complete` at `END`; `Refuse` and `Commit` at the decoder and the commit gate (§5.3). `AcceptPol(self, peer, role, version, inOwn, polReq, peerReq)` and `DeliverV` are auxiliary events: the first records at `Accept` whether the chosen version is in the endpoint's own offer and whether its policy's required contract was offered by the peer, for SG-2(b) on both sides; the second records a record accepted as valid under Π, for SG-2(c).

**Simplifications, and why each hides no attack** `[reasoned]`:
1. **Free pairing instead of TLV encoding.** Canonical TLV encoding is injective and self-delimiting (SPEC §2, §3), so distinct records never collide, as distinct tuples never do. Typed messages (`set ignoreTypes = false`) rely on the same property (AP-17).
2. **Ideal TLS in `xf_*.pv`.** Checked separately in `tls_*.pv` on a simplified handshake. The composition (that the concrete handshake realises the functionality) is reasoned, not proved; that is the main gap of this evidence (OQ-T3). TLS 1.3's own analyses are not reproduced here.
3. **Simplified TLS handshake.** One key-schedule extraction instead of RFC 9846 §7.1's chain; no handshake encryption, which protects identities, not authentication; no HelloRetryRequest, which the TLS transcript covers by hashing the first `ClientHello` `[source: RFC 9846 §4.1, as cited in GUARANTEES SG-9]`.
4. **Offers as constants** o1 = {v1}, o12 = {v1, v2}, and a selection function over them. The selection function's correctness over real offers is the draft.3 codec's matter and its vectors' (N-series). Only "is the computed selection the one both used" is a security property, and that is what the models check.
5. **One `VALUE` per direction in `hs`, three in `rec`.** §7.2's three-record minimum is met where order matters (`rec`).
6. **The front end is honest and forwards verbatim**, for any authenticated client, the attacker included. A dishonest one is an attacker that holds hB's certificate, which is a compromised hB (AM-3), outside SG-1's honest-pair premise.
7. **TLC models abstract TLS as authenticated FIFOs** and are labelled bounded symbolic checks. They state their bounds (§8.3) and claim nothing beyond them. `TCont`'s attacker knowledge is a set of atoms closed under the record constructors, and it grows with every record A sends, so that no integrity result rests on secrecy.
8. **No safe-to-ignore records in the `xf` models.** M1a's canonical counterexample, an injected ignorable child accepted on one side only, needs them; inside TLS no attacker can inject one, so leaving them out hides an attack only if TLS integrity fails, which `tls_*.pv` checks (T-rec) `[reasoned]`. The transcript order (§4.3) is fixed by the text, not by a model.
9. **The `xf` functionality fixes the peer identity at connection set-up.** Post-handshake authentication, tickets and resumption are excluded by T-2 and T-5, so the models need not represent an identity that changes.
10. **Memory, and what the `rec` scope leaves out.** A first draft of this round emitted `Deliver` on the `rec` models' main path, before the verdict, and gave the `rec` initiator the required-contract policy check too. Four `rec` variants then exceeded a 5.5 GB cap and `xf/rec_base` was killed by the host at 6.8 GB `[computed: §16 R3]`. The `rec` models therefore emit `Deliver` in the verdict's branch and leave out the initiator's policy check and `AcceptPol`, which only the `hs` queries use and the `hs` scope models.
11. **`Deliver` in the `hs` scope.** The `hs` models emit `Deliver` for their one `VALUE` per direction only when the record is valid, not for every received record as §5.3 and the `rec` models do. No `hs` query can tell the two apart: an honest sender's record is always valid, and a refused record could only come from a party that can produce records under the connection's keys, which is the attacker as a peer (covered by the `Corrupt` disjunct) or a failure SG3 would already report on valid records `[reasoned]`.

## 10. Guarantee by guarantee

Query names refer to `pv/run.py` (`QIDS`); results are in `pv/results.json` and `tla/results.json` and in §15. "Holds" for a ProVerif query means "is true" for unboundedly many sessions; "caught" means ProVerif or TLC reported an attack trace.

### SG-1. Handshake agreement — satisfied

- **Property checked.** SG1-I: `inj-event(Accept(a, b, rInit, Π, sid)) ==> inj-event(Running(b, a, rResp, Π, sid)) || event(Corrupt(b))`, and SG1-R the same for the responder. Π contains both identities, both complete offers, the required flags, the choice and cb. Both hold in `xf/hs_base` (certificate mode) and in `xf/hs_psk_base` (PSK mode, so SG-1 on the complete Π is checked in both modes). The TLS layer's agreement holds too (T-auth-C, T-auth-S in `tls/base`; P-auth-I, P-auth-R in `psk/base`).
- **Non-vacuity.** R-acc-AB, R-acc-BA and, in certificate mode, R-acc-self (an engine in session with itself) are reachable.
- **Mutants caught.** `hs_mut_cb` (cb check removed: the attacker, a client of the front end, makes B accept a session with the front end; SG1-R and SG3 false, F-T1); `hs_mut_cbid` (M1b, both checks removed: SG1-I, SG1-R, SG2a and SG3 false; also TLC `front_mut_cbid`); `hs_mut_idbytes` (peer identity read from `HELLO` bytes, cb check kept: SG1-I, SG1-R, SG2a and SG3 false); `hs_psk_mut_idchk` (identity echo removed in PSK mode, Selfie: SG1-I, SG1-R and SG3 false); `hs_mut_dir_nochain` (M7a with draft.2's identical `SELECT`s: SG1-R false); `hs_mut_strip` (profile from bytes: SG1-I false); `tls/mut_suites` and `tls/mut_peercheck` at the TLS layer; `psk/mut_noid` in PSK mode.
- **Not caught, by design.** `hs_mut_idchk`: the identity echo is redundant in certificate mode (F-T1). `hs_mut_tr_hellos` (M1a): the models contain no safe-to-ignore records, so its canonical attack cannot be represented, and over TLS no attacker can inject a negotiation byte anyway `[reasoned]` (F-T2). The full transcript is kept as a check against accidental alteration only (§4.3).

### SG-2. Downgrade resistance and local policy — satisfied

- **(a)** SG2a: an initiator's `Accept` implies that both offers in Π are those the honest sides sent (`OfferSent`). Holds. Caught by `hs_mut_strip` (M2a: offers outside the protected channel) and `hs_mut_idbytes`.
- **(b)** SG2b-ver (no `Accept`, in either role, with a version outside the endpoint's own offer: `AcceptPol` records membership in that offer), SG2b-req (no `Accept`, in either role, without the contract the endpoint's policy requires), SG2b-file (no delivery under a version that no offer allowed). All hold. Caught respectively by `hs_mut_nosel` (M2b), `hs_mut_req` (responder side, RS-16) and `hs_mut_req_i` (initiator side: a hostile responder omits the contract the initiator requires), and `hs_mut_kind` (RS-3).
- **(c)** SG2c-v2, SG2c-v1: no record of the other layout version is accepted as valid under Π. Hold. Caught by `rec_mut_rv` (RS-7). Across connections, C-4 keeps Π.ver for the whole logical stream: TLC `MeaningOK` holds, and `cont_mut_nopicheck` (a continuation under a newer version) is caught.

### SG-3. Origin and integrity of every record — satisfied

- **Property.** SG3: `inj-event(Deliver(b, a, sid, Π, d, i, m)) ==> inj-event(Send(a, b, sid, Π, d, i, m)) || event(Corrupt(a))`, with direction d and index i as arguments; SG3-acc: every `Deliver` has an earlier `Accept` of the same Π and sid. Both hold in `hs` and `rec`.
- **Mutants caught.** M3 in Profile T terms is "records outside the protected channel": `hs_mut_strip` (SG3 false). Also `rec_mut_seq` (M4a), `rec_mut_dir` and `hs_mut_dir_chain` (M7a), `hs_mut_idbytes`, `hs_mut_cb` and `hs_mut_cbid` (B delivers the attacker's value as the front end's), `hs_psk_mut_idchk` (Selfie), and `hs_mut_gate` and `hs_mut_kind` for SG3-acc.
- `DEFS` and unknown safe-to-ignore children are bytes inside TLS records, so they are covered with the record (RS-12(1), D-formal-28 refinement 1) `[reasoned]`; the model's `m` is an opaque record body. Across connections, what a `REPR_REF` means depends on the decoder state too: TLC `MeaningOK` (every value of A that B interprets gets the definition A meant) holds under C-4, and `cont_mut_defsperconn` (a fresh table per connection) is caught (F-T6).

### SG-4. In order, exactly once — satisfied

- **Within a connection.** SG3 is injective and carries the index, and the receiver delivers indices 0, 1, 2 consecutively. So Delivered ⊑ Sent `[reasoned from the checked query]`. Caught: `rec_mut_seq` (M4a, the record nonce without the sequence number). M4b (gaps accepted) cannot be expressed within one TLS connection: the receiver's sequence number is implicit and advances by one per record, so a deleted record makes the next one fail verification `[source: RFC 9846 §5.3]` `[reasoned]`.
- **Across connections** (`TCont`, bounded, one direction): `Prefix` (B's delivered sequence equals A's records 1..k, with no gap, duplicate or foreign record), `CompleteOK`, `CompleteOnce` and `MeaningOK` hold with 3 and with 4 connections, with the per-record index alternative, and with a late freeze (at `Accept`) as long as `RESUME` is checked. `HELLO_R` and `Accept` are separate steps, as the profile orders them. Caught: `cont_mut_noid` (C-1 removed: M's continuation inserts its record), `cont_mut_noabandon` (an old connection keeps delivering: duplicate), `cont_mut_late_noidx` (freeze at `Accept` and no `RESUME` check: a draining connection delivers a record that A resends, duplicate; the review's counterexample), `cont_mut_gap` (A resumes from its own count and B checks no index: gap). Not caught: `cont_mut_noidx` (no `RESUME` check, freeze at `HELLO_R`): the exact count protects an honest sender; `cont_mut_resumeown` (a faulty sender, `RESUME` checked): B refuses. So against the network the freeze at `HELLO_R` and the `RESUME` check each suffice, and against a sender fault only `RESUME` does; both are required (F-T7).

### SG-5. Completeness — satisfied

- **Property.** SG5: `event(Complete(b, a, sid, Π, d, n)) ==> event(SendEnd(a, b, sid, Π, d, n)) || event(Corrupt(a))`. Holds. Non-vacuity: R-cmp-RI and R-cmp-IR (`Complete` with n = 3) are reachable.
- **Mutants caught.** `rec_mut_eof` (TCP FIN accepted as the end) and `rec_mut_cn` (`close_notify` accepted as the `eca.xf` end, after the sender rotated connections). In TLC: `cont_mut_closeend` (a connection end completes the logical stream), `cont_mut_aftercomplete` (a continuation accepted for a completed stream: A reconnects after a lost acknowledgement and the stream completes twice), `relay_mut_invent` (M11d) and `relay_mut_silent` (a relay that drops a mismatching upstream `END` leaves B neither complete nor told otherwise).
- **Counting.** `END{n}` is compared with the number of content records delivered, refused ones included (§5.2). The `rec` models emit `Deliver` for every received record, so `n = 3` is that count.
- Checkpoints: not claimed (OQ-T4).

### SG-6. Session uniqueness — satisfied

- **Property.** SG6a: an initiator `Accept` and a responder `Accept` with the same sid are partners with the same Π. SG6b: no two `Accept`s in the same role share a sid. Both hold. At the TLS layer, T-uniq and T-uniq-C (two endpoints that derive the same exporter are the partners of one connection; no two client runs share one) hold, and P-uniq holds in PSK mode.
- **Mutants caught.** `hs_mut_sid`: sid from the initiator's nonce only, which omits the responder's and the connection's contributions (GUARANTEES' M6a): SG6a false, and SG6b false as collateral. `psk/mut_0rtt`: `eca.xf` bytes as 0-RTT data, so a replayed flight gives a second `Accept` with the same cb (P-uniq false) — the reason for T-3. M6b (omitting the initiator's contribution) is not separately modelled: sid contains cb, and the TLS model's uniqueness rests on both sides' randoms and key shares.
- **Limit L-S6.** A sender's own duplicates across sessions are not replays.

### SG-7. Direction and role separation — satisfied

- **(a)** SG3 carries the direction. Caught: `rec_mut_dir` and `hs_mut_dir_chain` (M7a, one traffic key for both directions: a record is reflected to its sender; in `rec_mut_dir` the reflected `END` also gives a false `Complete`, SG5 false as collateral), `hs_mut_dir_nochain` (also draft.2's identical `SELECT`s, RS-2), `psk/mut_noid` and `hs_psk_mut_idchk` (Selfie, F-T5). An engine in session with itself is reachable and safe in certificate mode (R-acc-self with SG3 holding).
- **(b)** Caught: `hs_mut_kind` (stream kind from `HELLO.role = file`, RS-3: SG2b-file and SG3-acc false). Profile choice from bytes: `hs_mut_strip`.
- **(c)** Role-specific τ (§4.3) and TLS's separate `Finished` keys. `hs_mut_dir_nochain` shows the reflection when `SELECT_I` equals `SELECT_R` and keys are shared.

### SG-8. Algorithm agility with authenticated negotiation — satisfied in part

- **(a), (c)** The TLS cipher suite is negotiated inside the TLS transcript, which the server's `CertificateVerify` and both `Finished` cover. Checked: T-auth-C and T-auth-S cover the suite offer and choice. Caught: `tls/mut_suites` (suite offer outside the signed transcript, M8a) and `tls/mut_suiteid` (the chosen suite's identifier outside it, M8b): in both the attacker forces the broken suite on the client and learns the traffic (T-auth-C and T-secret false). The `eca.xf` profile identifier is local (T-8); `hs_mut_strip` shows the downgrade when it is taken from bytes.
- **(e) Weakest link.** In `tls/base` the honest client may offer both suites, one broken, and every query still holds, because the choice is authenticated. `tls/lim_weakoffer` is the limit witness: an honest client that offers only the broken suite loses secrecy (L-S10). The model's "broken suite" publishes traffic keys, that is, a broken AEAD. A broken signature or hash would also defeat the authentication of the choice; that is L-S10 and is not modelled.
- **(b)** Key-to-algorithm binding, **(d)** unknown identifiers: TLS-native and not modelled. In TLS 1.3 the traffic keys and the exporter come from a key schedule driven by the transcript, which contains the chosen suite `[source: RFC 9846 §7.5, App. F.1]`; "the responding side must ignore unknown values" `[source: RFC 8701 §1]`. M8c (one key under two algorithms) appears in its symbolic form in `tls/mut_suiteid`: with the chosen suite's identifier outside the signed transcript, the client uses the traffic key under the broken suite and the server under the strong one, and the attacker learns the traffic (T-auth-C and T-secret false). What a symbolic model with perfect primitives cannot show is a computational cross-algorithm attack on one key; that part is `[reasoned]` from the key schedule above. Rule T-18 keeps Profile T's long-term keys out of every other use.

### SG-9. Retry-after-failure downgrade resistance — satisfied by rule T-12

- **Property** (`TRetry`, bounded): `NoDowngrade`, every accepted parameter set equals Sel(full offer of A, offer of B in that attempt), in each of four parameters: contract versions, TLS suites (with groups and signature algorithms), profile version (ALPN) and authentication mode. B's honest offer may differ between attempts. Holds. Non-vacuity: `NotAcceptedAfterFailure` is violated, so an `Accept` after a failure is reachable.
- **Mutants caught.** `retry_mut_reduce` (M9: A drops its best contract version after an unauthenticated failure), `retry_mut_suite` (A falls back to a weaker TLS suite), `retry_mut_alpn` (A falls back to an older profile version), `retry_mut_mode` (A falls back from certificates to PSK, losing KCI resistance), and `retry_mut_persist` (A also remembers a reduction for later chains). Each attempt's own negotiation is authenticated, so nothing within an attempt detects these; only T-12 prevents them.
- **Alternative design, for the `eca.xf` offers only.** `retry_indicator`: a reduced retry carries its original offer inside the authenticated negotiation and B refuses if Sel would differ. It holds even with the reducing client. It does not cover the TLS-level parameters: `retry_indicator_suite` is caught. Profile T's rule is the simpler one, never reduce anything; the indicator is admissible for the `eca.xf` offers in addition.
- The model abstracts the negotiation inside an established connection to "offers arrive intact", which the ProVerif `hs` and `tls` models check for one handshake.

### SG-10. Stored streams — out of scope

TLS protection exists only between the two endpoints of a live connection, with keys both hold, and ends with it. It gives nothing to a later reader. Recordings of Profile T sessions carry no origin evidence (L-S9, SG-10(f)). Profile T therefore **requires instead**:
- recordings, files and archives are written under a stored-stream profile (Profile R's stored mode, or a COSE profile) by the recorder, as SG-10(f) says;
- an endpoint never reads a stored stream as a Profile T session or the reverse (T-8; `hs_mut_kind`).

### SG-11. Relays and attestations — (a), (b) satisfied; (c), (d), (f) out of scope

- **(a)** Transport relays are the network: in every ProVerif model the attacker carries all traffic, so every result above holds through them. A TLS-terminating front end is detected, also when the attacker is one of its clients (`TFront`: `front_base` holds, with agreement checked for both A and B; non-vacuity `NotFrontRefused`, `NotMForwardRefused` and `NotAccepted` violated; `front_mut_nocb` and `front_mut_cbid` caught; ProVerif `hs_mut_cb`, `hs_mut_cbid`).
- **(b)** `TRelay` (bounded): `Prefix` and `CompleteOK` downstream hold under R-1, and so does `RelaySignals` (once the relay is done, B has completed or received `INCOMPLETE`), with an upstream peer that may send a wrong `END` count. Non-vacuity: complete and incomplete outcomes both reachable. Caught: `relay_mut_invent` (M11d, a relay sends `END` after an upstream cut) and `relay_mut_silent` (a relay that sends nothing on a mismatching upstream `END`).
- **(c), (d), (f)** End-to-end value attestation is not something a channel can give: TLS authenticates the last hop only, with symmetric keys. Profile T **requires instead** a value-attestation profile (AP-19) wherever a consumer relies on a value's origin beyond the last hop. L-S11 applies.

### SG-12. Failure behaviour and commit discipline — satisfied

- **(a)** SG12a: every `Commit` has an earlier `Deliver` of the same record. Holds in `hs` and `rec`. Caught: `hs_mut_gate` (M12a, a value delivered and committed before the responder's `Accept`; SG3-acc false).
- **(b)** SG12b, SG12b-all: no commit on a record that should have been refused, alone or as part of the whole stream. Hold. Caught: `rec_mut_crit` (M12c: an unknown critical child ignored, D-formal-28 refinement 2) and `rec_mut_rv`.
- **(c)** R-SG12c: after a refused record, a later independent record still commits. Reachable in the base. Caught: `rec_mut_broad` (M12d: a refusal stops the rest of the stream, so the independent commit becomes unreachable).
- **(d)** SG12d: a whole-stream commit only after `Complete`. Holds. Caught: `rec_mut_earlyc` (M12b).
- **(e)–(h)** (e): in `rec` each record's own operation commits on delivery, before `END`, while the whole-stream operation waits for `Complete` (SG12d); across connections, C-5 keeps provisional results until the logical stream completes or is abandoned. (g) is T-14; the models stop a process at the first record that fails to decrypt, so nothing after it is delivered. (f) and (h) are T-4, T-17 and the `Accept` gate: no `eca.xf` byte before the TLS handshake completes, no delivery before `Accept` (SG3-acc). An `ERROR` before `Accept` arrives inside TLS from an authenticated peer, but it is still treated as advisory (AP-20).

### SG-13. Confidentiality — claimed, with forward secrecy

- **(a)** SG13a (`attacker(secretV)` in `rec`): holds. Caught: `rec_mut_plain` (M13a, integrity-only protection). T-secret and P-secret hold at the TLS layer.
- **(b)** T-fs: secrecy after all long-term keys are revealed in phase 1. Holds. Caught: `tls/mut_static` (M13b, the server's key share is long-term). `psk/lim_pskke` shows that `psk_ke` loses secrecy after the PSK is revealed, which is why T-2 forbids it.
- **(c)** Not applicable. **(d)** Nothing above depends on secrecy: the integrity queries hold in `rec_mut_plain` too (no collateral in §15).

## 11. What survives compromise

| | AM-3 corrupt peer | AM-4a, after the session | AM-4b, session keys revealed | Own key revealed (KCI) |
|---|---|---|---|---|
| SG-1, SG-2(a), SG-6, SG-7 | hold for sessions between honest endpoints (Corrupt disjuncts in every query) | past sessions hold; new ones with the compromised party do not | that session: none from then on | certificate mode: hold for sessions with another engine, on both sides (`tls/kci_client`, `tls/kci_server`); not for a session of A with itself, since whoever holds A's key is A. PSK mode: the attacker can impersonate the other holder to A (`psk/lim_kci`) |
| SG-2(b), (c), SG-12 | hold (local) | hold | hold | hold |
| SG-3, SG-4, SG-5 | hold for honest pairs | past sessions hold: their keys came from erased (EC)DHE secrets | lost for that session `[source: RFC 9846 App. F.2]` | as KCI |
| SG-13(a) | holds for honest pairs | holds for past sessions (T-fs, P-secret with `psk_dhe_ke`) | lost for that session | — |

Rows restate RFC 9846 App. F.1 and F.2 as GUARANTEES §5 does. Checked here (`[computed]`, §15): the AM-3 and AM-4a cells for SG-13, the AM-3 cells for SG-1 to SG-7, and the KCI cell for SG-1 at the TLS layer. The KCI variants reveal the victim's key at the start and ask whether the attacker can then be the other honest engine to it: K-auth-C (hA's key known; can the attacker be hB to client hA?) and K-auth-S (hB's key known; can it be hA to server hB?) both hold and both premises are reachable. **Mutant:** `tls/kci_mut_ownkey`, a client that also accepts a server signature made with its own key. Without a key reveal that weakening changes nothing (`tls/mut_ownkey`: every T-query as in the base), because hA's own server signs only its own identity; with hA's key revealed, the attacker signs as hB with it and K-auth-C is false. The PSK model's `psk/lim_kci` is the mode-level contrast: revealing the PSK lets the attacker be hB to hA (P-auth-I false). The KCI result is for the TLS layer; the `eca.xf` layer adds no long-term key, so it inherits it `[reasoned]`. A query that includes self-sessions fails, as it must (the review's probe, §16 R9). The rest is `[reasoned]`.

## 12. Vectors and reference check (E-5)

`models/transport/ref/check_binding.py`, run with `python3 -I`:
1. checks its HKDF (RFC 5869 §2, through the `cryptography` package) against RFC 5869 App. A.1, extract and expand;
2. implements HKDF-Expand-Label, Derive-Secret and TLS-Exporter (RFC 9846 §7.1, §7.5) and from them cb;
3. runs real TLS 1.3 connections between `openssl s_server` and `openssl s_client` with mutual certificate authentication, for `TLS_AES_128_GCM_SHA256` and `TLS_AES_256_GCM_SHA384`, and checks (a) both endpoints export the same cb, (b) the reference computation from the key log's `EXPORTER_SECRET` equals OpenSSL's export, (c) a second connection between the same certificates gives a different cb, and (d) a server that requires a client certificate refuses a client without one and exports nothing;
4. checks (e): on the same connection, the label of another profile version (`EXPERIMENTAL eca.xf T2 binding`) gives a different value, so ends that disagree on the version fail check 2 (T-7a). Added in the fix round.

All checks pass `[computed: §16 R5]`. Fixed vector: for `exporter_secret` = 32 zero bytes and SHA-256, cb = `bb047481a2ac2c20eb323a65b96e4754c6c9d0e4007bef28683a75bceb232fbf`.

**Not done (E-5 incomplete).** Byte-exact session vectors for `BIND`, `CONTINUES`, `RESUME`, `END` and `INCOMPLETE`; negative vectors (cb mismatch, identity mismatch, `close_notify` before `END`, a foreign continuation, a record between `HELLO_I` and `SELECT_I`); behavioural vectors for T-12 (one per `TRetry` dimension) and the commit gate. Behavioural vectors owed by the fix round: `DEFS` resent after `RESUME` must resolve against the logical stream's table (C-4, the `cont_mut_defsperconn` trace); a continuation whose selection differs from the stream's is refused with `E_DOWNGRADE`; `CONTINUES` for a completed stream is refused with `E_UNEXPECTED`; `END{n}` after a refused record counts it. They wait for draft.3's type numbers.

## 13. QUIC: not shown equivalent

The task asked whether QUIC can carry Profile T unchanged. This document does not show it, for three reasons `[reasoned]`:
- **The exporter is not specified for QUIC.** RFC 9001 mentions no TLS exporter (`grep -i exporter` on its text finds nothing) `[computed: §16 R6]`. A QUIC stack may expose one from its TLS stack, but that is an implementation property, not a standard one.
- **A stream is not a connection.** QUIC streams are "an ordered byte-stream abstraction" `[source: RFC 9000 §2.2]`, many per connection, and a sender can "reset the stream (abrupt termination)" `[source: RFC 9000 §2.4 list]`. T-6 (one session per connection) and the end semantics would need restating per stream, with `RESET_STREAM` as an incomplete end.
- **0-RTT** must be excluded as in TLS `[source: RFC 9001 §4.6, heading]`.

QUIC itself requires ALPN: "endpoints MUST use ALPN for this purpose" `[source: RFC 9001 §8.1]`, which fits T-7. A Profile Q would need its own model of the stream mapping. OQ-T5.

## 14. Status, findings and open questions

**Status against GUARANTEES §7.5.** Modelled and checked, with ProVerif (unbounded) for one connection and bounded TLC for multi-connection behaviour. Non-vacuous for every satisfied guarantee: each has a reachable premise and at least one caught mutant, and since the fix round every binding check of §4.2 that is required has a caught mutant of its own (cb: `hs_mut_cb`, `front_mut_nocb`; identity echo: `hs_psk_mut_idchk`, `psk/mut_noid`). **Gaps in E-3**: M1a cannot be represented in the models and is argued benign (F-T2); M4b is inexpressible inside one TLS connection (and caught across connections, `cont_mut_gap`); M6b is not separately modelled; M8c appears only in its symbolic form (`tls/mut_suiteid`); SG-8(b) and (d) rest on sources; the §8.3 shortfalls (one direction in `TCont`, no compromised or converting relay, no ignorable records). E-5 is partial (§12). E-7 not done. **Not admitted.**

**Findings answered, none mitigated.** RS-1 (SG-3 to SG-6), RS-2 (SG-7), RS-3 (SG-7(b), T-8), RS-4 (SG-9, T-12), RS-5 (Π includes the minor; the wire layout is draft.3's), RS-7 (SG-2(c)), RS-12(1) and (2) (SG-3, SG-5), RS-12(4) (per hop only, §6.2), RS-14 (Π.τ), RS-16 (SG-2(b)). Each is **confirmed, not mitigated**: under D24 a finding is mitigated only after an independently verified implementation removes it. RS-9, RS-10 and RS-12(3) need an attestation profile; RS-13 and RS-15 are not addressed here (AP-16 cap values and a measurement; stored streams).

**AP-16, work before authentication.** In Profile T no `eca.xf` byte is processed before TLS has authenticated the peer (T-4, T-17 and the TLS handshake). An unauthenticated party can cause only TLS handshake work, which includes parsing and validating its certificate chain; T-20 bounds that. The `eca.xf` caps still matter against authenticated hostile peers (AM-3); their values are draft.3's and are not measured here.

**Open questions.**
- **OQ-T1.** AP-15 asks for an exporter context that includes Π.τ. Profile T binds Π.τ through the channel instead (§4.2, AP-3). Should AP-15 be amended to allow this, or should Profile T add a second exporter value over Π.τ in `SELECT`? The models show the channel form sufficient; the second value would be redundant defence.
- **OQ-T2.** Resumption (T-5): allow it with a model of the resumed identity?
- **OQ-T3.** The composition of the concrete TLS model with the ideal functionality is reasoned, not proved. A single ProVerif model of both is the obvious next step if memory allows.
- **OQ-T4.** Checkpoints for long sessions (GUARANTEES OQ-4). Continuation (§6.1) covers connection loss but not batch commits.
- **OQ-T5.** A QUIC profile (§13).
- **OQ-T6.** The proposed type ids (`BIND` 80, `CONTINUES` 81, `END` 82, `INCOMPLETE` 83, `RESUME` 84) and the ALPN identifiers (`eca.xf/t1`) are placeholders for the draft.3 synthesis, which may merge `END` with draft.3's end trailer.
- **OQ-T7.** C-4 makes a logical stream one `eca.xf` stream for decoding. SPEC §7 says every stream "has exactly one `HELLO`, and it comes first"; the draft.3 synthesis should say that a profile layer may consume a continuation's handshake records, as Profile R's protection layer consumes its frames.
- **OQ-T8.** The policy timeout of C-5, after which an open logical stream is abandoned and its provisional results discarded, is a local value; does draft.3 want a default?

## 15. Results

`[computed: §16 R3, R4]`. ProVerif: 34 of 44 variants ran and gave exactly their expected result; 10 were not re-run in this round (`xf/rec_base`, `xf/rec_mut_broad`, `xf/rec_mut_cn`, `xf/rec_mut_crit`, `xf/rec_mut_dir`, `xf/rec_mut_earlyc`, `xf/rec_mut_eof`, `xf/rec_mut_plain`, `xf/rec_mut_rv`, `xf/rec_mut_seq`), and their earlier results, which were for the previous model, are not used as evidence. TLC: 42 of 42 checks gave exactly their expected result. The machine-readable results, with each query's text and the command, are `models/transport/pv/results.json` and `models/transport/tla/results.json`. ProVerif's derivations and attack traces for every query that is false or not proved, for the runs of this round, are in `pv/traces/` (gzip, one file per model, listed in `pv/traces/index.json`); TLC's counterexamples are in `tla/logs/`.

How to read the ProVerif table. A base variant is OK when every safety query is true and every reachability query (`R-…`) is false, that is, its premise is reachable (E-3(i)). A mutant is OK when its targeted queries give the expected result; "caught by" lists them: a safety query reported false with a reconstructed trace, or a reachability query that the base reaches and the mutant does not (`R-SG12c`, `R-P-acc`). A variant with nothing in "caught by" is one expected not to be caught (a redundancy or by-design result, explained in §10), and every query of it gave the base result. "Collateral" lists the other queries that differ from the base; "cannot be proved" appears there only, never as an expectation. Seconds are wall-clock on a loaded shared host.

Notes:
- `xf/rec_mut_dir` declares only its first six queries (`gen_xf.VARIANTS`); M7a is also caught with the full query set in `xf/hs_mut_dir_chain`.
- `psk/mut_0rtt` makes the initiator stop after its early data, so its own `Accept` is unreachable (`R-P-acc` true). That is the mutant's construction, not a finding.
- The `rec` variants ran under higher memory caps than the others (§16 R3).

ProVerif: `Proverif 2.05. Cryptographic protocol verifier, by Bruno Blanchet, Vincent Cheval, and Marc Sylvestre`. 44 variants.

| Variant | Status | Seconds | Caught by (query → false, or reachability lost) | Collateral |
|---|---|---|---|---|
| `psk/base` | OK | 3.7 | — | — |
| `psk/lim_kci` | OK | 4.3 | P-auth-I | P-auth-R: false, P-rec: false, P-secret: false |
| `psk/lim_pskke` | OK | 0.8 | P-secret | — |
| `psk/mut_0rtt` | OK | 0.5 | P-rec, P-uniq, P-secret, R-P-acc | P-auth-R: false |
| `psk/mut_noid` | OK | 4.7 | P-auth-I, P-auth-R, P-rec | P-uniq: cannot be proved |
| `tls/base` | OK | 79.1 | — | — |
| `tls/kci_client` | OK | 18.4 | — | — |
| `tls/kci_mut_ownkey` | OK | 45.2 | K-auth-C | — |
| `tls/kci_server` | OK | 17.1 | — | — |
| `tls/lim_weakoffer` | OK | 172.2 | T-secret, T-fs | T-rec: false |
| `tls/mut_noseq` | OK | 146.3 | T-rec | — |
| `tls/mut_onekey` | OK | 150.6 | T-rec | — |
| `tls/mut_ownkey` | OK | 225.2 | — | — |
| `tls/mut_peercheck` | OK | 145.0 | T-auth-C, T-secret, T-fs | T-auth-S: false, T-uniq: false, T-rec: false |
| `tls/mut_static` | OK | 103.8 | T-fs | — |
| `tls/mut_suiteid` | OK | 80.2 | T-auth-C, T-secret | T-auth-S: false, T-uniq: false, T-uniq-C: cannot be proved, T-rec: false, T-fs: false |
| `tls/mut_suites` | OK | 139.1 | T-auth-C, T-secret, T-fs | T-auth-S: false, T-uniq: false, T-rec: false |
| `xf/hs_base` | OK | 120.6 | — | — |
| `xf/hs_mut_cb` | OK | 147.3 | SG1-R, SG3 | — |
| `xf/hs_mut_cbid` | OK | 475.9 | SG1-I, SG1-R, SG2a, SG3 | — |
| `xf/hs_mut_dir_chain` | OK | 180.7 | SG3 | — |
| `xf/hs_mut_dir_nochain` | OK | 145.7 | SG1-R, SG3 | — |
| `xf/hs_mut_gate` | OK | 194.9 | SG3-acc | — |
| `xf/hs_mut_idbytes` | OK | 147.6 | SG1-I, SG1-R, SG2a, SG3 | — |
| `xf/hs_mut_idchk` | OK | 132.1 | — | — |
| `xf/hs_mut_kind` | OK | 218.3 | SG2b-file, SG3-acc | — |
| `xf/hs_mut_nosel` | OK | 122.1 | SG2b-ver | — |
| `xf/hs_mut_req` | OK | 35.2 | SG2b-req | — |
| `xf/hs_mut_req_i` | OK | 48.9 | SG2b-req | — |
| `xf/hs_mut_sid` | OK | 159.8 | SG6a | SG6b: false |
| `xf/hs_mut_strip` | OK | 256.4 | SG1-I, SG2a, SG3 | — |
| `xf/hs_mut_tr_hellos` | OK | 115.3 | — | — |
| `xf/hs_psk_base` | OK | 34.3 | — | — |
| `xf/hs_psk_mut_idchk` | OK | 59.6 | SG1-I, SG1-R, SG3 | SG2a: false, SG6a: false |
| `xf/rec_base` | not re-run | — | — | — |
| `xf/rec_mut_broad` | not re-run | — | — | — |
| `xf/rec_mut_cn` | not re-run | — | — | — |
| `xf/rec_mut_crit` | not re-run | — | — | — |
| `xf/rec_mut_dir` | not re-run | — | — | — |
| `xf/rec_mut_earlyc` | not re-run | — | — | — |
| `xf/rec_mut_eof` | not re-run | — | — | — |
| `xf/rec_mut_plain` | not re-run | — | — | — |
| `xf/rec_mut_rv` | not re-run | — | — | — |
| `xf/rec_mut_seq` | not re-run | — | — | — |

TLC: `TLC - provides model checking and simulation of TLA+ specifications - Version 2026.11.28.004411`. 42 runs.

| Check | Spec | Invariant | Expected | Got | Status | Distinct states | Depth | Seconds |
|---|---|---|---|---|---|---|---|---|
| `front_base` | TFront | Agreement | holds | holds | OK | 238 | 7 | 1.4 |
| `front_reach_accept` | TFront | NotAccepted | violated:NotAccepted | violated:NotAccepted | OK | 138 | 5 | 1.8 |
| `front_reach_refused` | TFront | NotFrontRefused | violated:NotFrontRefused | violated:NotFrontRefused | OK | 162 | 5 | 1.9 |
| `front_reach_mrefused` | TFront | NotMForwardRefused | violated:NotMForwardRefused | violated:NotMForwardRefused | OK | 139 | 5 | 1.8 |
| `front_mut_nocb` | TFront | Agreement | violated:Agreement | violated:Agreement | OK | 190 | 5 | 1.5 |
| `front_mut_noid` | TFront | Agreement | holds | holds | OK | 238 | 7 | 1.4 |
| `front_mut_cbid` | TFront | Agreement | violated:Agreement | violated:Agreement | OK | 136 | 4 | 1.4 |
| `cont_base` | TCont | Safety | holds | holds | OK | 63280 | 30 | 7.2 |
| `cont_base_4conn` | TCont | Safety | holds | holds | OK | 784835 | 36 | 32.3 |
| `cont_alt_record` | TCont | Safety | holds | holds | OK | 268403 | 33 | 12.0 |
| `cont_alt_lateabandon` | TCont | Safety | holds | holds | OK | 149357 | 33 | 8.6 |
| `cont_reach_multi` | TCont | NotCompleteMulti | violated:NotCompleteMulti | violated:NotCompleteMulti | OK | 9751 | 15 | 2.6 |
| `cont_reach_cut` | TCont | NotCompleteAfterCut | violated:NotCompleteAfterCut | violated:NotCompleteAfterCut | OK | 6656 | 14 | 2.4 |
| `cont_reach_m` | TCont | NotMOpened | violated:NotMOpened | violated:NotMOpened | OK | 10 | 4 | 1.3 |
| `cont_reach_across` | TCont | NotInterpretedAcross | violated:NotInterpretedAcross | violated:NotInterpretedAcross | OK | 12740 | 16 | 3.1 |
| `cont_reach_verrefused` | TCont | NotVerRefused | violated:NotVerRefused | violated:NotVerRefused | OK | 647 | 9 | 1.7 |
| `cont_reach_aftercomplete` | TCont | NotRefusedAfterComplete | violated:NotRefusedAfterComplete | violated:NotRefusedAfterComplete | OK | 11455 | 17 | 2.6 |
| `cont_mut_noid` | TCont | Safety | violated:Safety | violated:Safety | OK | 1556 | 11 | 2.0 |
| `cont_mut_noabandon` | TCont | Safety | violated:Safety | violated:Safety | OK | 17253 | 16 | 3.5 |
| `cont_mut_late_noidx` | TCont | Safety | violated:Safety | violated:Safety | OK | 9561 | 15 | 3.0 |
| `cont_mut_noidx` | TCont | Safety | holds | holds | OK | 63280 | 30 | 5.1 |
| `cont_mut_resumeown` | TCont | Safety | holds | holds | OK | 46690 | 28 | 4.9 |
| `cont_mut_gap` | TCont | Safety | violated:Safety | violated:Safety | OK | 4065 | 13 | 2.4 |
| `cont_mut_closeend` | TCont | Safety | violated:Safety | violated:Safety | OK | 217 | 7 | 1.6 |
| `cont_mut_defsperconn` | TCont | Safety | violated:Safety | violated:Safety | OK | 13238 | 16 | 2.7 |
| `cont_mut_nopicheck` | TCont | Safety | violated:Safety | violated:Safety | OK | 21176 | 17 | 3.5 |
| `cont_mut_aftercomplete` | TCont | Safety | violated:Safety | violated:Safety | OK | 40333 | 20 | 4.0 |
| `relay_base` | TRelay | SafetyR | holds | holds | OK | 156 | 12 | 1.4 |
| `relay_reach_complete` | TRelay | NotComplete | violated:NotComplete | violated:NotComplete | OK | 152 | 11 | 1.4 |
| `relay_reach_incomplete` | TRelay | NotIncompleteSignalled | violated:NotIncompleteSignalled | violated:NotIncompleteSignalled | OK | 36 | 5 | 1.1 |
| `relay_mut_invent` | TRelay | SafetyR | violated:SafetyR | violated:SafetyR | OK | 48 | 6 | 1.3 |
| `relay_mut_silent` | TRelay | SafetyR | violated:SafetyR | violated:SafetyR | OK | 148 | 10 | 1.2 |
| `retry_base` | TRetry | NoDowngrade | holds | holds | OK | 43 | 10 | 1.2 |
| `retry_reach` | TRetry | NotAcceptedAfterFailure | violated:NotAcceptedAfterFailure | violated:NotAcceptedAfterFailure | OK | 23 | 7 | 1.2 |
| `retry_mut_reduce` | TRetry | NoDowngrade | violated:NoDowngrade | violated:NoDowngrade | OK | 22 | 7 | 1.4 |
| `retry_mut_suite` | TRetry | NoDowngrade | violated:NoDowngrade | violated:NoDowngrade | OK | 22 | 7 | 1.3 |
| `retry_mut_alpn` | TRetry | NoDowngrade | violated:NoDowngrade | violated:NoDowngrade | OK | 26 | 7 | 1.3 |
| `retry_mut_mode` | TRetry | NoDowngrade | violated:NoDowngrade | violated:NoDowngrade | OK | 19 | 7 | 1.2 |
| `retry_mut_persist` | TRetry | NoDowngrade | violated:NoDowngrade | violated:NoDowngrade | OK | 32 | 8 | 1.4 |
| `retry_indicator` | TRetry | NoDowngrade | holds | holds | OK | 41 | 12 | 1.5 |
| `retry_indicator_suite` | TRetry | NoDowngrade | violated:NoDowngrade | violated:NoDowngrade | OK | 22 | 7 | 1.3 |
| `retry_indicator_reach` | TRetry | NotAccepted | violated:NotAccepted | violated:NotAccepted | OK | 8 | 5 | 1.1 |

## 16. Runs

The runs of the fix round were made on 2026-12-02 on the shared workflow host (4 cores, 16 GB, shared with other workstreams). They replace the earlier runs R3 to R5 and R8 of the first version; R1, R2 and R6 are kept, and R2 was repeated. Paths are relative to `architecture/contracts/exchange-format/security/models/transport/` unless absolute; `$S` is the workflow scratch directory, and `$W` is `$S/auth-fix-transport`.

| # | What | Command | Outcome |
|---|---|---|---|
| R1 | Package manager: ProVerif, Tamarin | `apt-get install -y proverif`; `apt-get install -y tamarin-prover` | Both print `E: Unable to locate package` (the attempt on 2026-11-30, after `apt-get update`, recorded exit 100). The Ubuntu 24.04 index has neither |
| R2 | Nix provenance of ProVerif, repeated in the fix round | `nix config show` (filtered to `require-sigs`, `substituters`, `trusted-public-keys`); `nix path-info --sigs /nix/store/1yq9…-proverif-2.05`; `nix store verify --sigs-needed 1 /nix/store/1yq9…-proverif-2.05` | `require-sigs = true`, one substituter `https://cache.nixos.org/`, one trusted key `cache.nixos.org-1:6NCH…jY=`. The path carries a `cache.nixos.org-1` signature. `verify` exits 0. `proverif -help` prints `Proverif 2.05` (`$W/nix-verify.out`) |
| R3 | ProVerif, every variant | `PROVERIF=…/proverif-2.05/bin/proverif python3 pv/run.py --logs $W/pv-logs --out $W/pv-gen --results <batch>.json <variants>`, in four batches: the `hs` scope (`--jobs 2 --mem-kb 5000000`); `tls` and `psk` (`--jobs 1 --mem-kb 5000000`); the `rec` scope without its two largest mutants (`--jobs 2 --mem-kb 5500000`); `xf/rec_mut_seq` and `xf/rec_mut_dir` (`--jobs 1 --mem-kb 12000000`). The batch results were merged into `pv/results.json` | See §15 |
| R4 | TLC, every check | `JAVA_TOOL_OPTIONS="-Xmx2g" python3 tla/run_tlc.py --jar $S/tools/tla2tools.jar --logs $W/tlc-logs`, which runs `java -cp tla2tools.jar tlc2.TLC -noGenerateSpecTE -deadlock -workers 2 -metadir … -config cfg/<check>.cfg <Spec>.tla` per check | 42 of 42 as expected (§15). Exit 0. Logs with every counterexample copied to `tla/logs/` |
| R5 | Binding reference check | `python3 -I ref/check_binding.py --workdir $W/cb-work` | `ALL PASS`, exit 0, against OpenSSL 3.0.13, including the new check (e) |
| R6 | QUIC-TLS exporter | `grep -n -i exporter rfc9001.txt` | No match |
| R7 | Generator determinism | `python3 pv/gen_xf.py`, `gen_tls.py`, `gen_psk.py` into a fresh directory, then `diff -rq` against `pv/generated/` | No difference |
| R8 | Trace extraction | `python3 pv/extract_traces.py $W/pv-logs pv/traces` | One gzip file per model with every query that is false or not proved: derivation and, for false, the reconstructed trace; `pv/traces/index.json` lists them |
| R9 | The review's probes (run by the reviewer, read for this round, not part of this evidence) | `$S/auth-review-transport/probe-pv/` (the `hs` models with `preciseActions`; `tls_kci*.pv`; `idbytes_cbkept.pv`), `probe-front/TFrontM.tla`, `probe-cont/TContSplit.tla` | Their results are reproduced by this round's own models: `hs_mut_cb`, `hs_mut_cbid`, `hs_mut_idbytes`, `tls/kci_client`, `front_mut_nocb`, `cont_mut_late_noidx` (§15) |

## 17. Sources opened for this document

The RFC texts are the plain-text copies fetched from rfc-editor.org for GUARANTEES.md and for this profile, kept in the workflow's scratch directories; each passage cited was opened and read for this document.

| Source | URL | Sections read |
|---|---|---|
| RFC 9846, TLS 1.3 (July 2026; obsoletes RFC 8446) | https://www.rfc-editor.org/rfc/rfc9846.txt | header; §2.2; §4.1 (transcript message list; note on post-handshake authentications); §4.3.6; §4.3.9; §4.4.2; §4.5.1; §4.5.3; §4.7.1; §4.7.2; §5.3; §5.5; §6.1; §7.5; §8; App. C.5; App. F.1 (with F.1.2, F.1.4); F.2; F.5.1; F.8; F.9 |
| RFC 7507, TLS fallback SCSV | https://www.rfc-editor.org/rfc/rfc7507.txt | §1 (fallback retries and downgrade) |
| RFC 9266, channel bindings for TLS 1.3 | https://www.rfc-editor.org/rfc/rfc9266.txt | §2, §4, §4.1 |
| RFC 5705, TLS keying material exporters | https://www.rfc-editor.org/rfc/rfc5705.txt | §4 (labels, `EXPERIMENTAL` prefix) |
| RFC 7301, ALPN | https://www.rfc-editor.org/rfc/rfc7301.txt | §3.2 |
| RFC 8701, GREASE | https://www.rfc-editor.org/rfc/rfc8701.txt | §1 ("must ignore unknown values") |
| RFC 9000, QUIC transport | https://www.rfc-editor.org/rfc/rfc9000.txt | §2, §2.2, §2.4 |
| RFC 9001, QUIC-TLS | https://www.rfc-editor.org/rfc/rfc9001.txt | table of contents (§4.6), §8.1; whole text searched for "exporter" |
| RFC 5869, HKDF | https://www.rfc-editor.org/rfc/rfc5869.txt | used by `check_binding.py`: §2, App. A.1 test case |
| ProVerif 2.05 manual | https://bblanche.gitlabpages.inria.fr/proverif/manual.pdf | §3.3.1 (results, "cannot be proved"); §6.2 (the `[precise]` option and `preciseActions`); §6.6.2 (the `preciseActions` setting; "Precision, performance, and termination settings … never sacrifice soundness") |
| Repository | `GUARANTEES.md`, `profile-record.md`, `SPEC.md` (draft.2), D-formal-28, D-formal-33, the review triage | GUARANTEES §1–§9; profile-record §3.1, §3.2, §6.3, §8.1; SPEC §2, §5, §6.7, §7, §8, §12; triage rows RS-1 to RS-18 |
| Adversarial review of Profile T (2026-12-02) | the workflow's review output and its probes in `$S/auth-review-transport/` | every finding and model gap (§18); the probes `probe-pv/`, `probe-front/TFrontM.tla`, `probe-cont/TContSplit.tla` |

## 18. Changelog

### Fix round of 2026-12-02 (unreleased)

An adversarial review of this profile and its models re-ran the evidence, reported four major and nine minor findings and fourteen model gaps, and left its probes in `$S/auth-review-transport/` (§16 R9). Every finding below is **confirmed, not mitigated**: the text and the models changed, no implementation exists, and nothing is independently verified (D24). "Disputed" means that the evidence shows the review's conclusion to need qualifying; the evidence is given.

| # | Review finding | Verdict | What changed | Evidence after the change |
|---|---|---|---|---|
| 1 | **Major.** F-T1 and F-T3 wrong: with the identity echo alone, an attacker that is a client of a TLS-terminating front end makes B accept a session with the front end; ProVerif reconstructs it with `preciseActions`; `TFront` lacked the attacker as a client | Confirmed | `gen_xf.py`: `set preciseActions = true` in the `hs` scope. `run.py`: `hs_mut_cb` expects SG1-R and SG3 false, `hs_mut_cbid` SG1-I, SG1-R, SG2a and SG3 false; `INCONCLUSIVE` table emptied. `TFront.tla`: the attacker connects to F (`MConnect`, `FUp(3)`), F forwards over its own connection, `AgreementB` added; `front_mut_nocb` now expected violated. F-T1 rewritten, F-T3 withdrawn, §4.2 rationale rewritten. Normative rules T-9 and §4.2 unchanged | `hs_mut_cb`, `hs_mut_cbid`, `front_mut_nocb`, `front_mut_cbid` caught; `hs_base`, `hs_mut_idchk`, `front_base`, `front_mut_noid` hold (§15) |
| 2 | **Major.** `DEFS` numbering and Π unspecified across continuations: an attacker-forced cut gives a silent `REPR_REF` remap between conformant decoders | Confirmed | New rule C-4 (the review's option (i) together with its Π-equality clause): decoder state belongs to the logical stream, `DEFS` are content records, A resends records byte for byte, a continuation must negotiate the stream's contract versions and capabilities (`E_DOWNGRADE`). "Content record" and "delivered" defined (§5.2). `TCont.tla`: definition table, Π.ver per session, an honest B that may upgrade, property `MeaningOK`. F-T6 | `cont_mut_defsperconn` and `cont_mut_nopicheck` caught; `cont_reach_across` and `cont_reach_verrefused` reached; behavioural vectors listed as owed (§12) |
| 3 | **Major.** T-12 and `TRetry` cover contract versions only: no rule against falling back on TLS suites, authentication mode or profile, and the profile id is not on the wire | Confirmed | T-12 covers every negotiable parameter. T-7: one ALPN identifier per profile version (`eca.xf/t1`), selected inside the `Finished`-authenticated handshake. T-7a: a distinct exporter label per profile version. T-2: mode per peer, never changed by a failure. `TRetry.tla`: four parameters, B's offer may vary per attempt. `check_binding.py` (e) | `retry_mut_suite`, `retry_mut_alpn`, `retry_mut_mode`, `retry_indicator_suite` caught; `retry_base` holds; check (e) passes |
| 4 | **Major.** `TCont` made B's `HELLO_R` count and its `Accept` one step; split as specified, removing `RESUME` gives a duplicate, so `RESUME` is necessary, not half of a "redundant pair" | Confirmed as a modelling error; conclusion qualified | `TCont.tla`: `BHello` and `BAccept` are separate; `Abandon` ∈ {`hello`, `accept`, `none`}. C-2 now freezes older connections when `HELLO_R` is sent (the review's alternative) and keeps `RESUME` mandatory. Under the freeze at `HELLO_R` an honest sender needs no `RESUME` (`cont_mut_noidx` holds). So `RESUME` is necessary under a late freeze, the order the text specified before this round, as the review showed, and against a sender fault; against the network under the revised C-2 the freeze alone suffices. F-T7 states which check is needed against what | `cont_mut_late_noidx` (the review's counterexample) and `cont_mut_gap` caught; `cont_base`, `cont_base_4conn`, `cont_alt_lateabandon`, `cont_mut_noidx`, `cont_mut_resumeown` hold |
| 5 | Minor. τ claimed to help against an `eca.xf` relay; τ order ambiguous; `SELECT_I`'s ignorable children uncovered; `hs_mut_tr_hellos` cannot represent M1a | Confirmed | §4.3: τ gives nothing against a relay (unkeyed, recomputable); canonical order with the per-direction negotiation records fixed in §4.1; `SELECT_I`'s children authenticated by the channel and outside Π.τ. F-T2 tagged `[reasoned]`, with M1a stated as not representable (§9 item 8) | Text only; `hs_mut_tr_hellos` still not caught, and no longer offered as evidence |
| 6 | Minor. KCI claimed without a model; self-sessions must be excepted | Confirmed | `gen_tls.py`: `kci_client`, `kci_server` (one honest key revealed at the start), and the KCI mutant `kci_mut_ownkey` with its no-reveal control `mut_ownkey`; `gen_psk.py`: `lim_kci` as the mode-level contrast. §1 and §11 state the self-session exception; GUARANTEES §5 gained one additive paragraph saying the same | K-auth-C, K-auth-S hold, premises reachable; `kci_mut_ownkey` caught (K-auth-C false), `mut_ownkey` as the base; `psk/lim_kci` P-auth-I false |
| 7 | Minor. Post-handshake client authentication and `NewSessionTicket` not excluded | Confirmed | T-2: no `post_handshake_auth`, identity read once at handshake completion. T-5: no `NewSessionTicket` | Text; `[source: RFC 9846 §4.3.6, §4.7.1, §4.7.2, App. F.1.2]` |
| 8 | Minor. Initiator's required-contract policy not modelled; SG2b-ver detects only v0 | Confirmed | `gen_xf.py`: the client takes a policy input and checks it; `AcceptPol` records whether the chosen version is in the endpoint's own offer; SG2b-req and SG2b-ver over both roles | `hs_mut_req_i` caught; `hs_mut_nosel` caught under the general query |
| 9 | Minor. `END` count against refused records; `Deliver` placed differently in model and text | Confirmed | §5.2 counts refused records; the `rec` models emit `Deliver` for every received record, refused ones included, in the branch of the decoder's verdict; the `hs` scope keeps the old placement, which no `hs` query can distinguish (§9 item 11) | `rec_*` re-run (§15) |
| 10 | Minor. Continuation and relay lifecycle: (a) continuation of a completed stream; (b) when provisional results are discarded; (c) R-1 versus continuation; (d) `TRelay` silent on a bad upstream `END`; (e) a reported count above what was sent | Confirmed | (a) C-1; (b) C-5; (c) R-1 per logical stream; (d) `TRelay`: `INCOMPLETE` on a mismatching `END`, an upstream peer that may send a wrong count, invariant `RelaySignals`; (e) C-2, `E_DOMAIN` (text only: an honest B cannot produce it in the model) | `cont_mut_aftercomplete`, `relay_mut_silent` caught; `relay_base` holds |
| 11 | Minor. SG-1 on the complete Π in PSK mode only argued: the functionality told the server the true client | Confirmed | `gen_xf.py` PSK flavour: the server learns only "the other holder", either holder's server may answer | `hs_psk_base` holds; `hs_psk_mut_idchk` caught (Selfie) |
| 12 | Minor. Mutant precision and §7.2 scope: (a) `hs_mut_idbytes` changed two things; (b) M6a/M6b label; (c) M8c overstated; (d) `TCont` attacker knowledge constant, one direction; (e) TLS principals in one role each; no compromised or converting relay | (a)–(c), (e) for TLS confirmed; (d) and the relay part partly disputed | (a) the cb check is kept under `ID_FROM_BYTES`; (b) label corrected; (c) §10 SG-8 reworded; (d) knowledge grows with A's records; the second direction is not modelled, because the rules are per direction and symmetric `[reasoned]` (§8.3); (e) `tls_*.pv` has hA and hB in both roles; a compromised relay gets no end-to-end guarantee by definition and a converting relay's output cannot be attested by a channel, so both are stated as shortfalls rather than modelled (§8.3) | `hs_mut_idbytes` still caught on SG1-I, SG1-R, SG2a, SG3; `tls_*` re-run |
| 13 | Minor. Normative gaps: initiator role versus TLS role; key usage; certificate validity; certificate chain cap | Confirmed | T-17, T-18, T-19, T-20 | Text |

Model gaps listed by the review and not covered above: the composition of `tls_*.pv` with the functionality remains `[reasoned]` (OQ-T3); the `rec` scope still has one-role principals and no front end (§8.3); `xf_rec_mut_seq` and `xf_rec_mut_dir` were re-run in this round (§16 R3).
