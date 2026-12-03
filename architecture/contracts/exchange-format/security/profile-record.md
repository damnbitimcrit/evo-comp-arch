# `eca.xf` Profile R: record-level protection (`rp1`)

| | |
|---|---|
| **Applies to** | `eca.xf` 1.x from draft.3 on. A **session profile** and a **stored-stream profile** in the sense of [GUARANTEES.md](GUARANTEES.md) §4.14. It is not a value-attestation profile |
| **Status** | Proposal, unreleased, revised after an adversarial review (changes in §17). Against GUARANTEES §7.5 it has reached: defined → modelled (E-1, E-2) → checked (**bounded**, TLC; the session mode also with unboundedly many sessions in ProVerif, partly compositional, §8.5) → non-vacuous (E-3) → vectors (E-5, passed by the reference implementation). **Not independently verified (E-7). Not admitted. No finding is mitigated** (D24, D-formal-28 consequences) |
| **Decided by** | Owner, D-formal-33 ("Permit authenticated transport or record-level protection where each demonstrably satisfies those guarantees") and D-formal-28 refinements 1 to 3 `[source: architecture/decisions/D-formal-33-exchange-authentication-guarantees.md; D-formal-28-evolvable-codes.md]` |
| **Transport** | Independent of the transport. It needs only an ordered byte channel or a file. TLS is not required |
| **Files** | This text (E-1, E-4, E-6). [`ref/record_protection.py`](ref/record_protection.py), the reference implementation. [`ref/gen_record_vectors.py`](ref/gen_record_vectors.py) and [`vectors/record_protection.json`](vectors/record_protection.json), the vectors (E-5). [`ref/test_record_protection.py`](ref/test_record_protection.py), the tests. [`models/record/`](models/record/), the TLC models with every configuration, result and counterexample (E-2, E-3), and [`models/record/pv/`](models/record/pv/), the ProVerif generator, runner and results |
| **Not edited** | `SPEC.md`, `registry.json`, `ref/` and `vectors/` of `eca.xf`. The draft.3 synthesis integrates §3 |
| **Evidence tags** | As in GUARANTEES.md: `[source: …]` means the text was opened for this document (§16 lists them), `[computed]` means a command was run and its output read (§15), `[reasoned]` means the argument is given here, and `[unverified]` means not checked |

The keywords MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119 and RFC 8174.

## 0. Summary

Profile R protects `eca.xf` itself, so it works over any byte transport and in files.

- **Handshake.** A Noise XX handshake, `Noise_XX_25519_{ChaChaPoly|AESGCM}_SHA256` `[source: Noise rev. 34 §7.5, §8]`. Its three payloads carry the **complete** `eca.xf` negotiation:
  - message 1: `HELLO_I`;
  - message 2: `HELLO_R`, any ignorable records, then `SELECT_R`;
  - message 3: `SELECT_I`.

  Noise hashes every payload into its handshake hash `h` and authenticates `h` with every later AEAD operation `[source: Noise rev. 34 §5.2 EncryptAndHash, §5.3]`. Both sides therefore agree on every byte of the negotiation, ignorable children included (RS-14). Identities are engine ids bound to owner-pinned static keys.
- **Records.** Each direction has its own key, derived from Noise `Split()` with a labelled HKDF-Expand. Every `eca.xf` record, or every chunk of a large one, travels in one `RP_REC` frame of at most 65535 bytes. The frame is an AEAD output whose nonce is the implicit sequence number.
  - Every frame's type, version and declared length are checked on its header, before its body is read (§3.4). Session mode has no safe-to-ignore outer frames: an unexpected frame type is refused.
  - Integrity-only suites put the record in the associated data, with an empty plaintext. "When the length of P is zero, the AEAD algorithm acts as a Message Authentication Code on the input A" `[source: RFC 5116 §2.1]`.
  - Encrypted suites encrypt it.
  - Inside the protected stream, authenticated control records give the end (`RP_END`, with the record count), checkpoints (`RP_MARK`) and key update (`RP_KU`, Noise `REKEY`).
- **Agility.** Suites are offered in `HELLO` (`RP_OFFER`), so the offer is inside `h`. The profile and its version are local configuration, never chosen from bytes or after a failure (§5.8).
  - The initiator guesses its preferred suite. A responder that would choose another one answers with an unauthenticated, advisory `RP_RETRY`.
  - The retried attempt resends the **full** offer, and the responder accepts a guess only if it equals `Sel` of the full offers. That gives downgrade resistance across retries (SG-9).
  - Unknown and GREASE suite ids never match and never fail.
- **Stored streams.** An `RP_SHDR` header carries ctx = (writer, audience, stream id, epoch, suite, purpose, stream number). The records are chained into a running SHA-256 hash that starts from the header.
  - `RP_SSIG` frames carry COSE_Sign1 signatures with a detached payload (the running hash), as checkpoints or as the seal `[source: RFC 9052 §4.2, §4.4]`. The suites are EdDSA (Ed25519) or ES256 (low-s form) `[source: RFC 9053 §2.1, §2.2]`.
  - Each signing key is bound by owner configuration to one writer, epoch and suite.
  - A stateful reader records, at every verified signature, how far it has released each stream and the newest stream number. It releases no record twice and nothing from an older stream, checkpoint reads included (§7.2).

**Claims.** Every guarantee is addressed in §10. In short:

| Guarantee | Profile R | How it is demonstrated |
|---|---|---|
| SG-1 Handshake agreement | **satisfied** | TLC: `SG1` in 10 scopes; mutants M1a, M1b, M1bI, M7c, M6a, M8bs, MP1 caught. PV: `SG1-I` (with retry), `SG1-R`; M1a, M1b, M1bI, M6a, M7c caught |
| SG-2 Downgrade resistance, local policy | **satisfied** ((c) as a decoder rule that Profile R feeds with Π) | TLC: `SG2a`, `SG2b`, `SG2c`; mutants M2a, M2b, M2c caught. PV: `SG2a-*`; M2a, M8a caught |
| SG-3 Record origin and integrity | **satisfied** | TLC: `SG3`; mutants M3, M7b, M13b (splicing), MR2 (unknown control record delivered) caught. PV: `SG3`, `SG3-acc`, `KS` (compositional, §8.5); M3, M7a caught |
| SG-4 In order, exactly once | **satisfied** | TLC: `SG4`; mutants M4a, M4b caught. PV: `SG3` with a sequential receiver; M4a, M4b caught |
| SG-5 Completeness (checkpoints claimed) | **satisfied** | TLC: `SG5`, `SG5m`; mutants M5, MR1 caught. PV: `SG5`; M5 caught |
| SG-6 Session uniqueness | **satisfied** | TLC: `SG6a`, and `SG3` across two sessions; mutants M6a, M6b, M13b caught. PV: `SG6a-II`, `-RR`, `-IR`; M6a caught |
| SG-7 Direction and role separation | **satisfied** | TLC: `SG7a`, `SG3`, `SG1`; mutants M7a, M7b, M7c caught. PV: `SG3` with Selfie sessions; M7a, M7c caught |
| SG-8 Algorithm agility | **satisfied** for sessions and stored streams; the profile identifier is local (§5.8) | TLC: `SG8a`, `SG10a`; mutants M8a, M8b, M8c, M8bs, MP1 (profile fallback) caught; limit L-S10 exhibited. PV: `SG2a-I-F`, `-I-S2`; M8a caught |
| SG-9 Retry downgrade resistance | **satisfied** | TLC: `SG9`; mutant M9 caught. PV: `SG2a-I-F` across a retry chain; M9 caught |
| SG-10 Stored streams | **satisfied** for (a) to (d) and (f). (e)(i) and (ii) are supported with reader state, over released records (checkpoints included) | TLC: `SG10a`–`SG10e2`, (e) over `Read` events; mutants M10a, M10b, M10c, M10d, M10e, MS1, MS2, MS3 caught; limit L-S2 exhibited |
| SG-11 Relays and attestations | (a) and (b) **satisfied**. (c) to (f) **out of scope**: a value-attestation profile is required (§10) | TLC: `SG11b`; mutant M11d caught. (a) is by the attacker model (§10) |
| SG-12 Failure and commit discipline | **satisfied** as local rules over the profile's events, per stream and per checkpoint position | TLC: `SG12a`, `SG12b`, `SG12d` (two sessions, a checkpoint), `SG12g`, reachability `W_Indep`, `W_Cp`; mutants M12a, M12b, M12c, M12d, M12e, M12g, M12k caught |
| SG-13 Confidentiality (optional) | **claimed for suites 2 and 4 only**, with forward secrecy. Not claimed for 1 and 3 or for stored streams | TLC: `SG13` with long-term keys revealed afterwards; mutants M13a, M13b caught. PV: `SG13a`, `KS-FS`; M13a, M13b caught |

KCI resistance is also claimed, as an optional property, in both roles: TLC checks `S-kci` (initiator) and `S-kciR` (responder) pass and mutants MKCI and MKCIR are caught; ProVerif `SG1kci-I` and `SG1kci-R` are true and `kci_MKCI` and `kciR_MKCIR` are caught.

"Satisfied" means that the profile is designed to provide the guarantee and that the evidence in the third column shows it: TLC within the bounds of §8.3, ProVerif (PV) for unboundedly many sessions as §8.5 qualifies it. It does not mean admitted. E-7 has not been done, so no finding is mitigated (§14).

**What "checked" means here.** ProVerif and Tamarin are not in the Ubuntu 24.04 package index, even after `apt-get update` `[computed: §15 R1]`. So, as the task allows, the primary models are **bounded symbolic checks** in TLA+, run with TLC. They claim nothing beyond the bounds stated in §8.3, and they are not proofs. The run executed 102 TLC checks (§8.4), every one with the expected outcome:
- every claimed property holds within its bounds;
- every non-vacuity witness is reached;
- every mutant is caught, with its counterexample trace kept in `models/record/traces/`;
- every stated limit is exhibited.

**Cross-check with unboundedly many sessions.** The session mode is also modelled in ProVerif 2.05, which was found already installed from nixpkgs with a verified package signature, not from the OS package manager (§8.1, OQ-R7). In those models SG-1, SG-2(a), SG-3 to SG-6, SG-7(a) and (c), SG-8(a), SG-9, SG-13(a) and (b), and KCI in both roles hold for unboundedly many sessions and honest principals, and every ProVerif mutant is caught (§8.5, §8.6). Checkpoints, key update, broken suites, SG-2(b) and the stored-stream and local rules are checked in TLC only. Two parts are compositional `[reasoned]`: the record layer is checked over an ideal key exchange, and record-key secrecy and agreement are checked over the full handshake, because the two together exhausted this VM's memory. The stored-stream and local models have no ProVerif counterpart.

## 1. Kind, claims and assumptions (AP-2)

- **Kind.** Session profile (§4 to §6) and stored-stream profile (§7). Recordings are stored streams whose writer is the recorder (SG-10(f)).
- **Mandatory guarantees claimed.**
  - Sessions: SG-1 to SG-9, SG-11(a) and (b), SG-12.
  - Stored streams: SG-2(b) and (c) on Π_s, SG-7(b), SG-8, SG-10(a) to (d) and (f), SG-12.
- **Optional claims.**
  - SG-5 checkpoints.
  - SG-10(e)(i) and (ii), for a reader that keeps state.
  - SG-13(a) and (b), for suites 2 and 4.
  - KCI resistance for sessions, in both roles: Noise XX gives source property 2, "Sender authentication *resistant* to key-compromise impersonation", for messages 2 and 3 and for transport `[source: Noise rev. 34 §7.7]`.
- **Not claimed.**
  - Identity hiding for the initiator: `HELLO_I` is cleartext in XX message 1.
  - Post-compromise security.
  - Hiding of lengths and timing: there is no padding (L-S5).
  - Confidentiality of stored streams.
  - Group keys.
- **Attacker models.** AM-1 and AM-3 for every claim. AM-2 for stored streams. AM-4a for SG-13(b), in the conf scope, and for KCI, in the kci and kciR scopes.
- **Assumptions.**
  - A-1 to A-5 of GUARANTEES §1.6.
  - Owner-pinned keys (AP-4): the endpoint has a map from engine id to the X25519 static public key (sessions), and from (writer, epoch) to the suite and public key (stored streams). The session map MUST be injective: one engine id per static key (§4.3). A certificate format issued by the trust root is open question OQ-R4.
  - The profile, its version and the stream kind are local configuration (A-3, AP-11, §5.8).

## 2. Constructions used (AP-1, E-6)

| Construction | Used as | Interface used | Source |
|---|---|---|---|
| Noise Protocol Framework rev. 34, pattern XX | Authenticated key exchange and transcript binding | `Initialize` with a prologue, `WriteMessage` and `ReadMessage` with payloads, `Split`, `GetHandshakeHash` | `[source: Noise rev. 34 §5, §6, §7.5, §11.2]` |
| 25519 DH; ChaChaPoly and AESGCM cipher functions; SHA256 | Noise suites | As Noise defines them, including its nonce encodings and `REKEY` | `[source: Noise rev. 34 §4.2, §12.1, §12.3, §12.4, §12.5]` |
| HKDF (RFC 5869) | Noise's HKDF. HKDF-Expand with a label, applied to the `Split()` outputs | `info` | `[source: RFC 5869 §2.3, §3.2; Noise rev. 34 §4.3]` |
| AEAD_CHACHA20_POLY1305 and AES-256-GCM | Per-record protection | `ENCRYPT(k, n, ad, plaintext)`. Integrity only: empty plaintext with the record in `ad` | `[source: RFC 8439 §2.8; RFC 5116 §2.1]` |
| COSE_Sign1 with a detached payload | Stored-stream checkpoints and seal | Protected header `{1: alg}`, `external_aad`, `Sig_structure`, deterministic encoding | `[source: RFC 9052 §3.1, §4.1, §4.2, §4.3, §4.4, §9]` |
| EdDSA (pure Ed25519) and ES256 (r‖s, with deterministic nonces) | Stored-stream signature suites | COSE algorithm values −8 and −7 | `[source: RFC 9053 §2.1, §2.2]` |
| CBOR | Encoding of `Sig_structure` | Core deterministic encoding (shortest arguments) | `[source: RFC 8949 §4.2.1]` |

**Two departures from plain Noise use, and why they are not changes to a construction's internals.**

1. **Records are not Noise transport messages.** Noise says transport messages use `EncryptWithAd()` "with zero-length associated data" `[source: Noise rev. 34 §5]`. Profile R records instead use the cipher functions directly, under keys derived from the `Split()` outputs:
   - the associated data is the frame's type and version (encrypted suites), or those followed by the record (integrity-only suites);
   - the nonce is the record's position.

   That is the AEAD interface as Noise defines it ("an 'AEAD' encryption mode with the associated data `ad`" `[source: Noise rev. 34 §4.2]`) and as RFC 5116 defines it. What Noise leaves to the application, the end of a session, is added as an authenticated record. Noise asks applications to "include explicit length fields or termination signals inside of transport payloads" `[source: Noise rev. 34 §13]`.
2. **Record keys are HKDF-Expand(`Split()` output, label).** The label names the direction and the suite. HKDF's `info` "may contain a protocol number, algorithm identifiers, user identities" and prevents "the derivation of the same keying material for different contexts" `[source: RFC 5869 §3.2]` (AP-6). A `Split()` output is 32 bytes, which is HashLen, as HKDF-Expand needs for its PRK `[source: RFC 5869 §2.3]`.

These compositions, and the way `eca.xf` uses them, are covered only by the symbolic model of §8. Their computational security is `[reasoned]`, not proved (E-6, §13).

## 3. Wire format: proposed records

### 3.1 Records

Type numbers are `id·4 + flags` as in `eca.xf` (SPEC §2). The ids are proposals, and the draft.3 synthesis assigns the final ones (OQ-R2):
- `RP_REC` is sent once per record, so it gets a one-byte type number (id 30);
- the other ids are taken from 64 upward, to stay clear of other draft.3 proposals;
- **ids 64 to 90 are reserved for Profile R**: its outer frames, `RP_OFFER`, and its inner control records, present and future. Inside `RP_REC`, a record in this range is never content (§6.3);
- none is a GREASE id (31 + 64k).

All are version 1. A frame has no child records: its body is exactly its layout, and anything else is `E_LENGTH`. `bytes(rest)` means the rest of the body.

| Type | Name | Flags | Where | Layout |
|---|---|---|---|---|
| 0x78 | `RP_REC` | must-understand | session frame | `aead:bytes(rest)`, at least 16 and at most 65535 bytes (checked on the header, §3.4). Integrity-only suites: `chunk ‖ tag:bytes16`. Encrypted suites: `ciphertext ‖ tag:bytes16` |
| 0x100 | `RP_HS1` | must-understand | session frame, I→R | `suite:uvarint  noise:bytes(rest)`. `noise` is Noise XX message 1: `e` (32 bytes) followed by a cleartext payload of exactly one record, `HELLO_I` |
| 0x104 | `RP_HS2` | must-understand | session frame, R→I | `noise:bytes(rest)`: XX message 2, `e`, encrypted `s` (48 bytes), encrypted payload. The payload is `HELLO_R`, then zero or more safe-to-ignore top-level records, then `SELECT_R` |
| 0x108 | `RP_HS3` | must-understand | session frame, I→R | `noise:bytes(rest)`: XX message 3, encrypted `s`, encrypted payload of exactly `SELECT_I` |
| 0x10C | `RP_RETRY` | must-understand | session frame, R→I, **unauthenticated** | `suite:uvarint`, the suite the responder's `Sel` chose |
| 0x110 | `RP_ABORT` | must-understand | session frame, either direction, **unauthenticated** | `code:uvarint` (§10.2 of SPEC, and §3.2 here) |
| 0x114 | `RP_SHDR` | must-understand | stored stream, first frame | `profile:uvarint  suite:uvarint  writer:bytes16  ssid:bytes16  epoch:uvarint  stream_no:uvarint  purpose:uvarint  naud:uvarint  aud:bytes16×naud`. `naud ≥ 1`, and `aud` is strictly increasing (`E_ORDER`) |
| 0x118 | `RP_SSIG` | must-understand | stored stream | `kind:uvarint` (0 checkpoint, 1 seal), `count:uvarint`, `sig:bytes64` |
| 0x11C | `RP_END` | must-understand | inner control record, inside `RP_REC` | `count:uvarint`, the content records sent in this direction |
| 0x120 | `RP_KU` | must-understand | inner control record | empty |
| 0x124 | `RP_MARK` | must-understand | inner control record | `count:uvarint`, the content records sent so far |
| 0x129 | `RP_OFFER` | safe-to-ignore, not copy-safe | child of `HELLO` | `profile:uvarint  n:uvarint  suite:uvarint×n  sender:bytes16  peer:bytes16`. `profile` is 1 for `rp1`; an `RP_OFFER` with another profile or version never matches and is skipped (SG-8(d), §5.8). `1 ≤ n ≤ 16` (`E_LIMIT`), no repeats (`E_DUPLICATE`). `sender` is the sender's engine id. `peer` is the intended peer, or all zeros (in `HELLO_I` only; `HELLO_R` names the initiator) |

**Why `RP_OFFER` is safe-to-ignore.** Ignoring an offer of suites lets a reader believe nothing more than what was offered (Rule 5.1). Unknown suite ids never match (SG-8(d)). Inside Profile R the record is always understood, and it lies inside `h` either way. A draft.2 reader skips it, so a Profile R `HELLO` is still a valid draft.2 `HELLO` (checked: `test_decoder_sees_a_valid_eca_xf_session_stream`) `[computed: §15 R6]`.

**What the `eca.xf` decoder sees.** The frames are consumed by the protection layer. The decoder receives the plaintext streams:
- I→R: `HELLO_I SELECT_I (content records)*`;
- R→I: `HELLO_R (ignorable)* SELECT_R (content records)*`.

These are ordinary `eca.xf` session streams. Control records never reach the decoder. A Profile R `SELECT` carries no `AUTH`, and one that does is refused (`E_UNEXPECTED`). `SELECT.transcript` keeps its draft.2 definition, but nothing in this profile depends on it (OQ-R8).

### 3.2 Error codes (proposed: 20 to 23)

| Code | Name | Meaning |
|---|---|---|
| 20 | `E_AUTH` | A handshake message, record tag or signature did not verify, including a replay, reordering or deletion detected through the implicit sequence number. The receiver fails closed (SG-12(g)) |
| 21 | `E_INCOMPLETE` | The stream ended (transport close, end of file) without an authenticated `RP_END` or seal (SG-5, SG-10(c)) |
| 22 | `E_PEER` | The peer's identity or key is not acceptable: not the intended or allowed peer, a static key that is not the pinned one, a key not bound to this writer, epoch and suite, or a reader not in the audience |
| 23 | `E_STALE` | A stateful reader refuses a stored stream whose seal it already verified, or one numbered below the newest stream from which it has released records (SG-10(e), §7.2 step 7) |

Other conditions reuse draft.2 codes: `E_DOWNGRADE` (18), `E_NO_COMMON` (17), `E_UNEXPECTED` (9), `E_DOMAIN` (12), `E_LENGTH` (10), `E_LIMIT` (19), `E_TRUNCATED` (1), `E_VERSION` (5), `E_UNKNOWN_CRITICAL` (4), `E_FIRST` (16) and `E_ORDER` (6).

### 3.3 Suites

| Id | Session suite | Noise protocol name | Records |
|---|---|---|---|
| 1 | `rp1` XX, 25519, ChaChaPoly, SHA256, integrity only | `Noise_XX_25519_ChaChaPoly_SHA256` | record in clear, AEAD tag over it |
| 2 | the same, encrypted | `Noise_XX_25519_ChaChaPoly_SHA256` | encrypted |
| 3 | `rp1` XX, 25519, AESGCM, SHA256, integrity only | `Noise_XX_25519_AESGCM_SHA256` | record in clear |
| 4 | the same, encrypted | `Noise_XX_25519_AESGCM_SHA256` | encrypted |
| 31 + 64k | GREASE: never assigned | — | — |

| Id | Stored suite | COSE `alg` | Signature |
|---|---|---|---|
| 1 | EdDSA (pure Ed25519), SHA-256 running hash | −8 | 64 bytes `[source: RFC 9053 §2.2]` |
| 2 | ES256, SHA-256 running hash | −7 | `I2OSP(R, 32) ‖ I2OSP(S, 32)` `[source: RFC 9053 §2.1]`. The reference uses RFC 6979 deterministic nonces so that its vectors are reproducible |

Suites 1 and 2, and 3 and 4, share a Noise protocol name. They differ only in record mode, and the suite id is bound by the prologue (§4.2). One static X25519 key serves all four suites. That follows Noise: "It is acceptable to use the static key pair with different Noise protocols, provided the same hash algorithm is used in all of them" `[source: Noise rev. 34 §14]`. A future suite with another DH or hash function needs its own static key (§5.3, OQ-R1).

### 3.4 Frame header check (session mode)

A session endpoint reads each frame's header (type, version, body length: three uvarints, at most 30 bytes) and checks it **before it reads or buffers the body**. The first failing check gives the error, and the endpoint fails closed.

1. **Type.** The type is one this endpoint expects in its state: `RP_HS1` (responder, before message 1), `RP_HS3` (responder, after message 2), `RP_HS2`, `RP_RETRY` or `RP_ABORT` (initiator, after message 1), `RP_REC` (after Accept). Anything else is refused: `E_UNKNOWN_CRITICAL` for an unknown must-understand type, `E_UNEXPECTED` for every other type, known or not, **safe-to-ignore types included**. Session mode has no safe-to-ignore outer frames. Outer frames carry no authentication of their own, so skipping one would let an attacker insert bytes into a protected session. Extensions go inside `RP_REC` (authenticated inner records, §6.3) or into a new profile version (§5.8).
2. **Version** 1 (`E_VERSION`).
3. **Length cap** (`E_LENGTH`):

| Frame | Body at most |
|---|---|
| `RP_HS1` | 10 + 65535 bytes (a uvarint suite, then a Noise message) |
| `RP_HS2`, `RP_HS3` | 65535 bytes, the Noise maximum `[source: Noise rev. 34 §3]` |
| `RP_REC` | 65535 bytes |
| `RP_RETRY`, `RP_ABORT` | 10 bytes |

An unauthenticated peer can therefore make an endpoint read at most 30 + 65545 bytes before a frame is processed or refused. The reference implements the check in `Session.feed()` (bytes as the transport delivers them) and in `Session.recv()` (one frame). Vectors RN19 to RN21.

## 4. Session handshake

### 4.1 Flow

```
I                                                     R
RP_HS1  suite=g, XX msg1: e, payload HELLO_I{OFFER*, RP_OFFER{suites, sender=I, peer=R}}  -->
        (R: Sel_suite(I's list, R's list) != g  -->  <-- RP_RETRY{Sel}; R forgets the attempt)
                                     <--  RP_HS2  XX msg2: e, ee, s, es, payload HELLO_R{.., RP_OFFER} [ignorable]* SELECT_R
I: Accept; Running
RP_HS3  XX msg3: s, se, payload SELECT_I  -->
                                                      R: Accept
RP_REC* (I->R key)  <-->  RP_REC* (R->I key)
```

- **Prologue** = `"eca.xf/rp1 session" ‖ uvarint(g)`, and the protocol name is that of suite g. Both are hashed into `h` before message 1 `[source: Noise rev. 34 §5.3 Initialize, §6]`. Noise warns: "If parties decide on a Noise protocol based on some previous negotiation that is not included as prologue, then a rollback attack might be possible" `[source: Noise rev. 34 §14]`. In Profile R the negotiation is not earlier: it is in the payloads, which are mixed into `h` (`EncryptAndHash` `[source: Noise rev. 34 §5.2]`). The suite guess is in the prologue.
- **Randomness.** Each attempt draws a fresh ephemeral key pair and a 16-byte random `HELLO` nonce. Noise requires "Ephemeral keys must never be reused" `[source: Noise rev. 34 §14]`. AP-7 asks for both contributions.
- **Session parameters** Π = (the `eca.xf` choices, suite g, the initiator's engine id, the responder's engine id, τ), where `τ = SHA-256("eca.xf/rp1 tau" ‖ uvarint(len p1) ‖ p1 ‖ uvarint(len p2) ‖ p2)` over the payloads of messages 1 and 2. τ is informative. The binding is `h`, which covers p1, p2 and more.
- **τ covers every negotiation byte.** GUARANTEES defines Π.τ over every byte "up to and including the choice". The third payload, `SELECT_I`, MUST be byte-identical to `SELECT_R`, and the responder compares bytes (§4.2, responder step 3). So `SELECT_I` is a function of p2, and τ determines every negotiation byte, `SELECT_I` included `[reasoned]`. The final `h`, which is sid, also covers `SELECT_I`'s bytes. Copying `SELECT_R` is safe here although draft.2's identical `SELECT`s were reflectable (RS-2): in Profile R each authenticator is a Noise AEAD under role-specific keys and `h`, not the `SELECT` bytes (§10, SG-7(c)).
- **Session id** sid = the final handshake hash `h`, the value Noise exposes for channel binding. It "uniquely identifies the Noise session", and Noise recommends `h`, not `ck`, for that `[source: Noise rev. 34 §11.2, §14 "Channel binding"]`.

### 4.2 Checks, in order

The first failing check gives the error. Before Accept, an error ends the attempt with `RP_ABORT` or silently, and it changes no persistent state (SG-12(f)).

**Responder, on `RP_HS1`.**
1. The frame header check of §3.4: type, version, and a body of at most 10 + 65535 bytes, before the body is read.
2. The `suite` uvarint. The Noise message is at least 32 bytes (`E_TRUNCATED`) and at most 65535 (`E_LIMIT`).
3. The cleartext payload is exactly one `HELLO` (`E_UNEXPECTED`). The kind of stream is local, never read from bytes: a `HELLO(role=file)`, or any plaintext `eca.xf` record, sent to a session endpoint is refused with `E_UNEXPECTED` (AP-11, RS-3).
4. **Caps, before decoding** (AP-16). A scan of the `HELLO`'s child headers, which decodes no child, refuses more than 64 children, more than 16 `OFFER`s, or an `OFFER` announcing more than 64 versions (`E_LIMIT`). The scan reads at most 65 headers, and three uvarints of each `OFFER`.
5. The `HELLO` decodes under `eca.xf` (its errors), and its role is `initiator` (`E_DOMAIN`).
6. Exactly one `RP_OFFER` of version 1 with profile 1 (`E_NO_COMMON`), with a valid layout. `RP_OFFER` records of another profile or version are skipped: they never match (SG-8(d)), and the profile is never chosen from them (§5.8).
7. `peer` is the responder's own id or all zeros (`E_PEER`).
8. `Sel_suite` = the first suite in the initiator's list that the responder lists, with unknown and GREASE ids never matching.
   - If there is none: `RP_ABORT(E_NO_COMMON)`.
   - If it is not g: `RP_RETRY(Sel_suite)`, and the responder keeps no state. XX message 1 is cleartext, so this works even for a g the responder does not implement `[source: Noise rev. 34 §3]`.
9. Noise `ReadMessage` under suite g.
10. The `eca.xf` selection function of the negotiated contract version (draft.2 §8.2, or draft.3's). On failure: `RP_ABORT(code)`.
11. Write message 2 and emit `Running`. Its `HELLO_R` carries an `RP_OFFER` whose `peer` is the initiator's claimed id. An invalid initiator ephemeral key gives `E_AUTH` here, at the `ee` and `es` operations: an all-zero DH output is signalled as an error, which Noise allows `[source: Noise rev. 34 §12.1]`.

**Initiator, on `RP_HS2`.**
1. The frame header check of §3.4, then Noise `ReadMessage` (`E_AUTH`). This fails unless the responder holds the private static key it sent, and has the same `h`: the same suite, prologue, `HELLO_I` and `e`.
2. The static key received is the one pinned for the intended peer (`E_PEER`). This comes before anything in the payload is decoded, so a responder that is not the intended peer causes no decoding work.
3. The payload is `HELLO_R`, then only safe-to-ignore records, then `SELECT_R` (`E_UNEXPECTED`). The caps of responder step 4 (`E_LIMIT`). It decodes. The role is `responder` (`E_DOMAIN`). There is no `AUTH` (`E_UNEXPECTED`).
4. `HELLO_R` has exactly one `rp1` `RP_OFFER` (`E_NO_COMMON`). Its `sender` is the intended peer, and its `peer` is the initiator's own id (`E_PEER`).
5. `Sel_suite(own list, responder's list)` equals g (`E_DOWNGRADE`).
6. The draft.2 §8.3 step 3 check of `SELECT_R` against both `HELLO`s, recomputing `Sel` (`E_DOWNGRADE`, `E_NO_COMMON`).
7. Write message 3, whose payload `SELECT_I` is the bytes of `SELECT_R`. Derive the record keys. Emit `Accept` and `Running`.

**Responder, on `RP_HS3`.**
1. The frame header check of §3.4, then Noise `ReadMessage` (`E_AUTH`).
2. The static key received is the one pinned for `HELLO_I`'s `RP_OFFER.sender`, and that id is allowed by policy (`E_PEER`).
3. The payload is exactly one `SELECT` record (`E_UNEXPECTED`), byte-identical to `SELECT_R` (`E_DOWNGRADE`). Byte equality also excludes an `AUTH` and any ignorable child that `SELECT_R` lacks.
4. Derive the record keys. Emit `Accept`.

The initiator agrees with the responder's `Running`, which the responder emits before message 2. That is the agreement SG-1 asks for, since "the side that authenticates last cannot know whether its peer accepted" (GUARANTEES SG-1). The responder sends nothing before its Accept except `HELLO_R` and `SELECT_R`, which it would send to anyone (SG-12(h)).

### 4.3 Identities

Noise verifies possession of the static private keys, "but it's up to the application to determine whether the remote party's static public key is acceptable" `[source: Noise rev. 34 §14]`. Profile R binds the key to an `eca.xf` engine id through owner pinning (AP-4).
- **The pin map MUST be injective.** One static key is pinned for exactly one engine id. An endpoint refuses, at configuration time, a map that pins one key for two ids (`E_PEER`). Otherwise the holder of the shared key could claim either id, and SG-1's agreement on Π.id would hold only up to that ambiguity. Engines that share a host key need one engine id, or certified (id, key) pairs (OQ-R4).
- The initiator states its id in `HELLO_I`, in cleartext. The responder therefore knows the claimed initiator when it emits `Running`, and checks the key at message 3.
- The responder's id is in `HELLO_R`, inside the encrypted payload of message 2.

## 5. Negotiation, agility and retry (SG-2, SG-8, SG-9)

1. **Offers in `h`.** The contract versions (`OFFER`) and suites (`RP_OFFER`) of both sides are payload bytes, so they are in `h` (AP-3, AP-12).
2. **Never reduce an offer** (SG-9, way 1).
   - `RP_RETRY` and `RP_ABORT` are unauthenticated and advisory. They may end an attempt and nothing else (SG-12(f)).
   - On `RP_RETRY(s)`, the initiator starts a new attempt only if all of these hold: it has attempts left (two attempts in total by default), s is a known suite in its own offer, and s is not its current guess. Otherwise it stops with `E_NO_COMMON`.
   - The new attempt resends the **same full offer** with guess s, a fresh ephemeral and a fresh nonce. The responder accepts the guess only if it is `Sel_suite` of the full offers, and the initiator rechecks that at message 2. A forged `RP_RETRY` therefore cannot produce a session with a suite other than `Sel(full offers)` (vectors RN08, RN16; model M9, M8a). The precedents are TLS's `HelloRetryRequest`, with the first `ClientHello` in the transcript, and QUIC's check of the authenticated version information `[source: RFC 9846 §4.1; RFC 9368 §4]`.
3. **Key-to-algorithm binding** (SG-8(b)).
   - Session keys are per session and per suite: the protocol name and `ck` come from the suite, and the record keys are labelled with it.
   - The static key is bound to one DH function and one hash, per Noise §14 (§3.3).
   - A stored-stream signing key is bound by the trust map to exactly one (writer, epoch, suite). The reader verifies only under that suite, and requires the header's suite to equal it (`E_PEER`). COSE asks "that keys be restricted to a single algorithm" `[source: RFC 9052 §12, as cited in GUARANTEES SG-8(b)]`.
4. **Identifiers authenticated** (SG-8(c)). The session suite is bound twice: by the prologue and the protocol name, and by the `Sel_suite` checks on the authenticated offers. Mutant M8bs, which removes both, is caught. Removing only one would not be caught, because the other still protects the suite `[reasoned]`. In stored streams the suite is in the signed header, and COSE's `alg` is in the protected header, which "MUST be authenticated where the ability to do so exists" `[source: RFC 9052 §3.1]`.
5. **Unknown ids and GREASE** (SG-8(d), AP-12). Unknown or GREASE ids in an offer are skipped. Senders SHOULD include a GREASE id (31 + 64k) in `RP_OFFER` (vector RS01 has 31 and 95). A stored stream under an unknown suite is refused (`E_DOMAIN`). No session record is ever protected under a suite that was not negotiated.
6. **Deprecation** is removal from offers and policies. It takes effect at once for the endpoint that removes the suite (SG-8(e)). The model shows both sides: an endpoint whose offer excludes the broken suite keeps every guarantee (`S-brk`), and one that offers it is impersonated (`L-brk2`, limit L-S10).
7. **Bounded work before authentication** (AP-16). GUARANTEES asks for stated caps and "the most work an unauthenticated peer can cause", shown "by the cap values and a measurement".
   - **Caps.** Frame bodies are capped on the header, before they are read (§3.4). In a `HELLO` inside a handshake: at most 64 children, 16 `OFFER`s and 64 versions per `OFFER`, checked by a header scan before decoding (§4.2, responder step 4). At most 16 suites per `RP_OFFER`.
   - **Worst case per `RP_HS1`, in operations, at the caps** `[reasoned, from §3.4 and §4.2]`:
     - at most 30 header bytes, then at most 65545 body bytes read and buffered; a frame whose header exceeds the cap costs only the header;
     - one scan of at most 65 child headers; one `eca.xf` decode of at most 65535 bytes, which is linear in its length;
     - `Sel_suite`: at most 16 × 16 comparisons. The draft.2 selection function: at most 16 `OFFER`s, each compared with the responder's own offer for that contract, over at most 64 versions;
     - Noise: one SHA-256 over at most 65535 payload bytes and a constant number of hashes; one key-pair generation; two X25519 operations; HKDF; one AEAD encryption of the responder's own message 2.
     - So the work is linear in the capped frame length plus a constant, not quadratic in anything the peer chooses. On the initiator side, `RP_RETRY` and `RP_ABORT` are at most 10 bytes, and message 2 is decoded only after its static key passed the pin check (§4.2, initiator step 2).
   - **Measurement** `[computed: §15 R14]`, 200 runs per case, median with a distribution-free 95% confidence interval for the median, and the 95th percentile. The R9 case, one `OFFER` and 16 suites: 0.348 ms [0.340, 0.359], p95 0.430. The largest in-cap shapes: 16 `OFFER`s of 64 versions filling 65539 bytes, 2.095 ms [1.920, 2.344], p95 3.512; one `OFFER` and 62 `NOTE`s filling 65484 bytes, 0.572 ms [0.558, 0.584]. Refused by the child scan (17 `OFFER`s, 65531 bytes): 0.036 ms. Refused on the header (2,200,000 bytes declared): 0.003 ms. Before this revision the same shapes cost up to a 25 ms median inside the 65535-byte cap and 1044 ms for a 2.6 MB frame, which was decoded before any cap applied `[computed by the reviewer, §17]`.
   - These figures are costs of the Python reference on one shared 4-core VM under other load, not limits of the method. They show the order of magnitude and that the caps bind. The bound AP-16 relies on is the operation count above. The intervals describe this VM and these inputs only.
   - The format-wide `OFFER` caps and an O(n log n) selection function are draft.3's (RS-13). Profile R's own caps meet AP-16 for every `HELLO` that reaches a Profile R endpoint; draft.3 may set tighter or format-wide ones (OQ-R6).
8. **The profile and its version are local** (SG-8(a), (c), AP-11, AP-12). An endpoint runs `rp1` with a peer because its configuration says so, in a role its configuration gives. It never chooses a profile, or a version of one, from received bytes, and never after a failure.
   - `RP_OFFER.profile` must be 1; an `RP_OFFER` for another profile is skipped and never matches (§4.2, responder step 6; initiator step 4).
   - An `RP_HS1` of a version other than 1 is refused with `E_VERSION` (§3.4).
   - After any failure, whether a forged `RP_ABORT` (including `E_VERSION`), a dropped message, a timeout or an `E_NO_COMMON`, an endpoint MUST NOT fall back to another profile, to another version of this one, or to an unprotected or draft.2-`AUTH` session. Changing the profile for a peer is a configuration change (A-3).
   - Mutant MP1, in which the initiator falls back after an unauthenticated failure to a profile whose peer authentication the attacker can complete, is caught by `SG1` (§10). Vectors RN17 and RN18. Profile T has the same rule (its T-8).
   - A later profile version that wants authenticated negotiation between profiles can build on the `RP_OFFER` records of other profiles, which `rp1` skips but which lie inside `h`: a fallback attempt that lists its full set of profiles lets a peer that shares a newer one refuse, as TLS_FALLBACK_SCSV and QUIC's version information do `[source: RFC 7507 §1 and RFC 9368 §4, as quoted in GUARANTEES SG-9]`. That is not specified here (OQ-R9).

## 6. Record layer

### 6.1 Keys

`(k1, k2) = Split()` `[source: Noise rev. 34 §5.2]`. Then:
- `k_I→R = HKDF-Expand(k1, "eca.xf/rp1 record i2r" ‖ uvarint(suite), 32)`;
- `k_R→I = HKDF-Expand(k2, "eca.xf/rp1 record r2i" ‖ uvarint(suite), 32)`.

There is one key per direction, as in TLS 1.3, whose per-record nonce uses "either the static client_write_iv or server_write_iv (depending on the role)" `[source: RFC 9846 §5.3]`. The handshake state is then deleted (A-4).

### 6.2 `RP_REC`

For the n-th frame of a direction (n = 0, 1, …, never sent on the wire), with `ad0 = uvarint(0x78) ‖ uvarint(1)`:
- **integrity-only suites:** `body = chunk ‖ ENCRYPT(k, n, ad0 ‖ chunk, "")`;
- **encrypted suites:** `body = ENCRYPT(k, n, ad0, chunk)`.

The nonce encoding is that of the cipher function `[source: Noise rev. 34 §12.3, §12.4]`.

- **Chunks.** A chunk is a piece of the inner byte stream: the concatenation of complete `eca.xf` records and control records. The sender emits each record as one chunk, or several when the record is longer than the chunk limit, which is at most 65519 bytes, so that a frame is at most 65535 bytes. A configured limit above 65519 is refused (`E_LIMIT`), and the receiver refuses a longer `RP_REC` on its header (`E_LENGTH`, §3.4, vector RN21). Each chunk is bound to its position. The receiver delivers a record only when all its bytes have been verified.
- **Receiver.** It verifies the frame at the expected n. On failure it reports `E_AUTH`, deletes the session and delivers nothing more: it fails closed. Noise allows continuing after a decryption error `[source: Noise rev. 34 §5]`, but Profile R does not, so that SG-12(g) holds. With implicit sequence numbers a replay, a reordering or a deletion is a verification failure (vectors RN01 to RN03).
- **Content.** VALUE, DEFS and ERROR records, and any unknown or ignorable record, are authenticated as bytes. `DEFS` cannot be reordered (RS-12(1)). A pass-through relay forwards unknown non-critical records byte for byte (D-formal-28 refinement 1).

### 6.3 Control records: end, checkpoint, key update

A control record MUST be the last record of its chunk (`E_UNEXPECTED`).

**The reserved range** (ids 64 to 90, §3.1). Inside `RP_REC`, an inner record whose type is in the range is a control record and never content:
- `RP_END`, `RP_KU` and `RP_MARK` are processed as below;
- a Profile R outer frame type (`RP_HS1` to `RP_SSIG`, `RP_OFFER`) or `RP_REC` is refused (`E_UNEXPECTED`);
- an unknown must-understand control record is refused at the layer (`E_UNKNOWN_CRITICAL`, vector RN23): never delivered to the `eca.xf` decoder, so it cannot be mistaken for content;
- an unknown safe-to-ignore control record is skipped: authenticated like every inner record, never delivered, and not counted by `RP_END` or `RP_MARK` (vector RS06). This lets a later `rp1.x` add control records that older receivers may ignore (D-formal-28 refinements 1 and 2).

A sender never sends a record in the range as content.

- **`RP_END{count}`.**
  - `count` MUST equal the number of content records delivered in that direction (`E_DOMAIN`).
  - It produces `Complete(count)`. After it, any frame in that direction is `E_UNEXPECTED` (vector RN12).
  - A transport close, an end of input or a timeout never produces `Complete`. It produces `Abort(E_INCOMPLETE)` (vector RN04). TLS says the same: "If a transport-level close is received prior to a 'close_notify', the receiver cannot know that all the data that was sent has been received" `[source: RFC 9846 §6.1, as cited in GUARANTEES SG-5]`.
  - The count is redundant with the implicit position, so it is defence in depth.
- **`RP_MARK{count}`.** A checkpoint, `Checkpoint(count)`, under the same rule, so that a long session can commit completeness-dependent work in batches (SG-12(d)).
- **`RP_KU`.** After the chunk that ends with it, that direction's key becomes `REKEY(k)`, the first 32 bytes of `ENCRYPT(k, 2^64−1, "", 0^32)`, and n continues `[source: Noise rev. 34 §4.2, §11.3: "rekey only updates the cipherstate's k value, it doesn't reset the cipherstate's n value"]`. The TLS precedent is `KeyUpdate`: "the sender SHALL send all its traffic using the next generation of keys" `[source: RFC 9846 §4.7.3]`.

### 6.4 Limits

- **Sequence numbers.** n never reaches 2^64 − 1, which Noise reserves. A sender with no nonces left ends the session `[source: Noise rev. 34 §5.1, §14 "Incrementing nonces"]`.
- **AESGCM suites (3, 4).** No key protects more than 2^22 frames, counting the `RP_KU` that retires it: when a key has protected 2^22 − 1 frames, the sender's next frame is `RP_KU`. The limit assumes frames of at most 64 KiB, which both ends enforce (§3.4, §6.2). The reference does this for content, `RP_MARK` and `RP_END` alike (`Session._seal`; test `test_aesgcm_sender_rekeys_before_the_usage_limit`, which the earlier version of the reference failed, §15 R12). TLS allows "up to 2^24.5 full-size records" of 2^14 bytes for AES-GCM `[source: RFC 9846 §5.5]`. A Profile R frame can be four times that size, which gives 2^22.5, rounded down to 2^22 `[reasoned]`. Noise's limit of 2^56 bytes per AESGCM key is then also met `[source: Noise rev. 34 §14 "Data volumes"]`.
- **ChaChaPoly suites (1, 2).** No limit below the nonce space: "the record sequence number would wrap before the safety limit is reached" `[source: RFC 9846 §5.5]`.
- **Receivers do not enforce usage limits**, as TLS advises: "Receiving implementations SHOULD NOT enforce these limits" `[source: RFC 9846 §5.5]`.

### 6.5 No early data

Nothing is sent as handshake payload except the negotiation records. In particular, no `VALUE` travels in message 1 or 2 (AP-14).

### 6.6 Events and the commit gate (SG-12)

The layer reports these events:
- `Attempt(k, g)` and `Running(Π)`;
- `Accept(peer, Π, sid)`;
- `Deliver(i, record)`, authenticated and in order;
- `Checkpoint(n)` and `Complete(n)`;
- `KeyUpdate`;
- `Abort(code)`.

**Completeness is per stream.** A stream is one direction of one session, (sid, d), or one stored stream, (writer, ssid). `Checkpoint`, `Complete` and `Abort` are facts about that stream only. A consumer that runs several sessions, or reads both directions, MUST NOT let one stream's `Complete` stand for another's.

A consumer commits by the rule of `CommitGate` (reference §6.6). A commit needs three things:
- every dependency delivered;
- no refused value in the closure of its lineage (`INPUTS`);
- each completeness requirement that the operation's contract declares (GUARANTEES OQ-2): `Complete` of a named stream, or a `Checkpoint` at k or later (or `Complete`) of a named stream for an operation that depends only on the first k records.

Refusal is per value: an unknown critical element, content not valid under Π, a failed check, or an unimplemented algorithm. A refusal stops only the operations that depend on the refused value (D-formal-28 refinement 2, D-formal-32 scope). Before `Complete`, a consumer may parse, compute provisionally and forward. When a stream ends without `Complete` (`Abort` of any kind), the gate records it as aborted: nothing that needs that stream's `Complete` ever commits, and the consumer discards provisional results that needed it (SG-12(e)). Checkpoints verified before the abort stay valid, since the records they cover were authenticated (SG-12(g)).

The reference gate takes the stream with every event (`deliver(x, inputs, stream, i)`, `checkpoint(stream, k)`, `complete(stream, n)`, `abort(stream)`, or `feed(stream, events)` with a `Session` or `StreamReader` event list). Vectors B01 and B02; model `RPLocal` with two sessions and a checkpoint (§8).

## 7. Stored-stream mode (SG-10)

### 7.1 Writing

```
RP_SHDR{ctx}   r_1   r_2   RP_SSIG{kind=0, count=2, sig}   r_3   …   r_n   RP_SSIG{kind=1, count=n, sig}
```

- **The records** r_i are plain `eca.xf` records forming a file stream: `HELLO(role=file)` first.
- **ctx** = (writer, audience, ssid, epoch, suite, purpose, stream_no), all in `RP_SHDR`. `purpose` is 1 for a stored stream and 2 for a recording (SG-10(f)). `stream_no` increases per writer, so that a reader can detect rollback.
- **Running hash.** `h_0 = SHA-256("eca.xf/rp1 stored h0" ‖ RP_SHDR)`, then `h_i = SHA-256(h_{i−1} ‖ r_i)`, over complete records, which delimit themselves.
- **Signature.** `sig = Sign(key(writer, epoch, suite), ToBeSigned)`, where `ToBeSigned` is the COSE `Sig_structure` `["Signature1", protected, external_aad, payload]` `[source: RFC 9052 §4.4]`:
  - `protected` is `{1: alg}`, which is `h'A10127'` for EdDSA and `h'A10126'` for ES256;
  - `external_aad` is `"eca.xf/rp1 stored" ‖ uvarint(kind) ‖ uvarint(count)` `[source: RFC 9052 §4.3]`;
  - `payload` is `h_count`.

  The encoding is CBOR's core deterministic encoding `[source: RFC 9052 §9; RFC 8949 §4.2.1]`.
- **The equivalent COSE object.** `RP_SSIG` corresponds to the COSE_Sign1 `[protected, {}, nil, sig]`, with a detached payload. "If the payload is transported separately ('detached content'), then a nil CBOR object is placed in this location" `[source: RFC 9052 §4.1]`. COSE suggests exactly this for large content: "defining the content of the message as a hash value and transporting the COSE object (with the hash value) and the content as separate items" `[source: RFC 9053 §2.2]`.
- **Binding.** ctx enters `h_0` and so every signature: every record is bound to ssid and to its position (AP-18). `kind` is signed, so a checkpoint cannot pass as the seal.
- **One byte string per stream.** An ES256 signature is written in low-s form (s ≤ n/2), and a reader refuses s > n/2 (`E_AUTH`). ECDSA verification accepts (r, n − s) whenever it accepts (r, s) `[reasoned: negating s negates u1 and u2, so the point computed is negated and keeps its x-coordinate]`, so without this rule anyone could make a second valid byte string of a sealed stream. For EdDSA, the `cryptography` library refuses S ≥ L (`[computed: §15 R18]`). Nothing may follow the seal (§7.2 step 8). An archive or an at-most-once store keyed on a stream's bytes or digest then sees one stream, not two. This is about uniqueness of bytes, not origin: the content cannot change either way (vectors SN13, SN14).

### 7.2 Reading, in order

1. The first frame is `RP_SHDR` (`E_FIRST`).
2. Its profile and suite are known (`E_DOMAIN`).
3. The suite is in the reader's policy (`E_DOWNGRADE`).
4. The trust map has a key for (writer, epoch), bound to this suite (`E_PEER`).
5. The reader is in the audience (`E_PEER`).
6. `purpose` is the expected one (`E_DOMAIN`).
7. **Optional reader state** (SG-10(e)(i) and (ii)). A stateful reader keeps, per (writer, ssid), the number of records it has released and whether it verified the seal, and per writer the highest `stream_no` for which it verified a signature. It refuses (`E_STALE`) a (writer, ssid) whose seal it verified, and a `stream_no` below the highest for that writer. Accepting a record means releasing it as `Read`, at a checkpoint as much as at the seal (GUARANTEES §3 and SG-10(e)). So:
   - the state is updated at **every** verified `RP_SSIG`, before the records it covers are released;
   - a record at a position the reader already released is verified again but not released again. A reader can therefore resume a stream: it reads the prefix up to a checkpoint, and later the whole stream, which releases only the rest (vector SS03);
   - a prefix presented again releases nothing (vector SN11), and once any record of stream k was released, an older stream of that writer is refused (vector SN12).

   A reader that records state only at the seal gives neither property: mutant MS2 is caught by `SG10e1` and `SG10e2` (§10). Without state, limit L-S2 applies.
8. Records are hashed. At each `RP_SSIG`:
   - its `count` is the position, otherwise `E_AUTH`;
   - the signature verifies, otherwise `E_AUTH`;
   - for a seal, nothing follows it in the input: a further frame is `E_UNEXPECTED`, a partial frame `E_TRUNCATED`, checked before the records the seal covers are released;
   - the reader state of step 7 is updated;
   - then the pending records not released before are released as `Read` events;
   - a checkpoint gives `Checkpoint(count)`, and a seal gives `ReadComplete(count)`.
9. If the input ends without a seal: `E_INCOMPLETE`. Records after the last checkpoint are never released (vector SN04).

COSE requires that "the application performs the appropriate checks to ensure that the key is correctly paired with the signing identity and that the signing identity is authorized" `[source: RFC 9052 §4.4]`. Steps 4 and 5 are those checks.

## 8. Symbolic models (E-2, E-3)

### 8.1 Tool

The task's order was ProVerif or Tamarin from a package manager, and otherwise a bounded TLA+ check.
- **2026-11-30.** `apt-get install -y proverif` printed `Unable to locate package proverif`. After `apt-get update`, `apt-cache policy proverif tamarin-prover` and `apt-cache search` found neither in Ubuntu 24.04's main, universe, restricted or multiverse components `[computed: §15 R1]`. No unsigned binaries were downloaded. The **primary models are therefore bounded symbolic checks** in TLA+, run with TLC (`tla2tools.jar`, version 2026.11.28): §8.2 to §8.4.
- **2026-12-02.** ProVerif 2.05 was found already installed in this container's Nix store (`/nix/store/1yq9s2jllc2d93mgxb941sxj7dl1h7gx-proverif-2.05`), from nixpkgs. The sibling transport-profile step installed it on 2026-11-30 (the formal handoff note of that day says "ProVerif appears to be in use"). Its store path carries a `cache.nixos.org-1` signature, the Nix configuration has `require-sigs = true` with that key as the only trusted key, and `nix store verify --sigs-needed 1` on the path passes `[computed: §15 R10]`. Nothing was downloaded for this document.

  Nix is a package manager, but not the OS package manager that the task names for ProVerif. ProVerif is therefore used here only as a **supplementary cross-check of the session mode with unboundedly many sessions** (§8.5). Every claim in §10 is demonstrated by the TLC checks on their own; where ProVerif agrees, it adds that the property holds beyond the TLC bounds. Whether the owner accepts a Nix-sourced ProVerif as E-2 evidence is OQ-R7.

### 8.2 Modules

| Module | Checks | Attacker |
|---|---|---|
| [`RPSession.tla`](models/record/RPSession.tla) | Handshake, negotiation, retry, records, END, MARK, key update, an unknown safe-to-ignore control record, confidentiality and KCI in both roles. That is SG-1 to SG-9, SG-11(a), SG-13 and KCI | Dolev-Yao, AM-1 with AM-3: it is the network and has its own identity E with a legitimate key. AM-4a: Reveal of the long-term keys after the sessions end (conf), or of A's own key (kci) or B's own key (kciR) from the start. A broken suite: the attacker can derive any key under S2 (brk, brk2) |
| [`RPStored.tla`](models/record/RPStored.tla) | Stored streams, and SG-8 for signatures. That is SG-10, SG-8(b), (c) and (e). Reader state over released records; purpose and epoch (stP) | AM-1 and AM-2: storage and relays are the network. AM-3: its own writer identity. A broken suite SS2, with both a forging destructor and key recovery |
| [`RPLocal.tla`](models/record/RPLocal.tla) | The local rules above the layer: SG-12, SG-2(c), SG-11(b). Two sessions, one of them with a checkpoint | An adversarial environment that chooses truncation, abort, authentication failure and the content, including a corrupt peer's content, in either session |
| [`pv/gen_pv.py`](models/record/pv/gen_pv.py) (ProVerif, §8.5) | The session mode with unboundedly many sessions: the handshake (SG-1, SG-2(a), SG-6, SG-8(a), SG-9, KCI in both roles), record-key secrecy with and without a later Reveal, and the record layer over an ideal key exchange (SG-3, SG-4, SG-5, SG-7(a), SG-13(a)) | AM-1 and AM-3, with unboundedly many honest principals. AM-4a in phase 1 of the key models. In the KCI models, `hA`'s own key from the start, with `hA` as initiator (`kci_*`) or as responder (`kciR_*`) |

**Attacker knowledge** is the set of terms on the network (`net`), the attacker's own secrets and the revealed keys. It is closed under destructors and constructors intensionally. That is Paulson-style analz and synth, written as predicates rather than as an enumerated infinite set:
- a DH value is derivable iff one of its two private keys is known (`DHD`);
- a key is derivable iff all its DH inputs are, or its suite is broken (`Der`);
- an AEAD term or signature is constructible iff its key is derivable, or it was seen on the network;
- a payload is learned iff its key is derivable, or the record mode is integrity only.

Every honest check compares the whole received term with the term the receiver computes. A message therefore passes if, and only if, the attacker replays an honest term with exactly the matching key and associated data, or constructs one with a derivable key. Fields in cleartext range over the finite universes `P1U`, `P2U`, `PUSet`, `HUnsU` and `AttCont`, which are among the bounds.

### 8.3 Bounds, compared with GUARANTEES §7.2

| Scope | Runs and records | Covers the §7.2 minimum for |
|---|---|---|
| `hs1` | A as initiator → B (2 attempts, retry), B as responder. Attacker identity E. Offers: 2 versions × 2 suites, attacker universes = every non-empty sub-offer × every identity | SG-1, SG-2, SG-8(a), SG-9: a retry chain of length 2 with an injectable failure |
| `hsR` | as `hs1`, and B offers only S2, so an honest retry happens | SG-9 (honest retry) |
| `hs2`, `hs3` | 1 initiator with 2 responder runs, or 2 initiator runs with 1 responder, between the same pair | SG-6: two sessions under the same long-term keys, completed one before the other or interleaved |
| `hsX` | A→B and B→A concurrently: **each honest principal in both roles**, with attacker E | SG-1, SG-2 (the §7.2 minimum: two principals each in both roles, two sessions, two versions, two algorithms) |
| `hsE` | A → E (corrupt peer), with A's offer {V3}, {S1} | SG-2(b) against AM-3 |
| `brk`, `brk2` | S2 broken. A offers {S1} (`brk`) or {S1, S2} (`brk2`) | SG-8: two suites, one broken, offers with and without it |
| `kci`, `kciR` | A's own static key (kci), or B's (kciR), known to the attacker from the start; A → B | KCI resistance, initiator side (A accepts B) and responder side (B accepts A) |
| `rec1` | one session, **3 records + END in each direction**, attacker-triggered close | SG-3, SG-4, SG-5 |
| `rec2` | **two sessions** between A and B, 1 record + END in each direction | SG-6(b) (cross-session splicing) |
| `recku` | d0, KU, an unknown safe-to-ignore control record, d1, MARK, END in each direction | key update, checkpoints, unknown control records (§6.3) |
| `self` | **A in session with itself** (same identity, both roles) | SG-7 (Selfie) |
| `conf` | encrypted suite, a secret in one record, Reveal of every long-term key after both sessions end | SG-13(a), (b) |
| `st`, `stS`, `stbrk` | one writer: two streams to R1 (stream numbers 1 and 2), one stream to R2 in another epoch, a checkpoint and a seal, 2 records each, plus the attacker's own stream; `stS` adds reader state, kept over released records; `stbrk` breaks SS2 | SG-10: two streams, two audiences, two epochs, records and a seal. SG-8 for signatures |
| `stP` | a stored stream to R1 in epoch 1, one to R2 in epoch 2, and a recording to R1; R1 reads each presented stream as a stored stream or as a recording | SG-10(d) and (f): purpose and epoch |
| local | session s1: 5 delivered values (one with an unknown critical element, one invalid under Π, one whose lineage names the refused value, independent values) and a pre-authentication value; session s2: 2 values, a checkpoint at 1 and an END, each of which can be cut; 9 operations, needing nothing, `Complete` of s1, a checkpoint of s2 at 1 or 2, or `Complete` of s2; a relay hop | SG-12: a refused dependency, an independent operation and completeness-dependent ones, per stream and per position. SG-11(b) |

Where the bounds fall short of the §7.2 minimum, it is stated here:
- SG-11's minimum (two hops, a converting relay, two values) targets attestations, which are out of scope (§10). Only the relay end rule is checked.
- Record scopes with two sessions carry 1 record per direction, and the 3-record scope has one session. The two attack classes (splicing; replay, reordering and deletion) are each checked at their minimum, but not together `[reasoned]`.
- The models do not include invalid DH public keys, type confusion or chunking (§9).
- Work before authentication (AP-16) and the uniqueness of a stored stream's bytes are not trace properties and are not modelled. They are shown by the cap values and a measurement (§5.7), and by vectors and tests (§7.1, §12).

### 8.4 Results

`python3 run_checks.py --tla2tools tla2tools.jar --work <scratch>` ran 84 TLC checks, and every outcome was as expected (`models/record/results.md`, with each check's command). The largest state spaces were 78,184 distinct states (`S-rec2`) and 61,236 (`S-st`). The 84 checks took 914 s of TLC time in all, with 2 workers on a 4-core VM shared with other workflows `[computed: §15 R5]`.

| Category | Checks | Outcome |
|---|---|---|
| The profile as specified: every claimed property as an invariant in its scope | 19 (`S-*`) | all pass |
| Non-vacuity witnesses: an honest `Accept` in both roles, `Accept` after a retry, with E, while S2 is broken and while A's or B's key is compromised; `Deliver`; `Checkpoint`; `Complete` in both directions; `Complete` after a key update; Reveal after the secret was sent; `ReadComplete` of honest and attacker streams and of a recording; a checkpoint-only read; a resumed read; an independent commit while a value is refused; completeness-dependent commits, after an END and after a checkpoint; a relay end; both refusal kinds | 31 (`W-*`) | all reached (TLC prints the trace) |
| Stated limits exhibited | 4 (`L-*`): L-S10 for sessions and stored streams, L-S2 at most once and no rollback for a stateless reader | all exhibited |
| Mutants | 48 checks of 43 distinct weakenings (M6a, M7a, MR1, M13b and MS2 are each run twice) | all caught. The one reachability mutant, M12d, is caught by its witness becoming unreachable |

### 8.5 Cross-check with unboundedly many sessions (ProVerif)

[`pv/gen_pv.py`](models/record/pv/gen_pv.py) generates the ProVerif models of the session mode, and [`pv/run_pv.py`](models/record/pv/run_pv.py) runs them and writes [`pv/results.md`](models/record/pv/results.md) and `pv/results.json`. ProVerif's provenance is in §8.1. There are three families.

1. **Handshake** (`hsI_*`, `hsR_*`, `kci_*`, `kciR_*`). Noise XX message by message, at the level of Noise's `SymmetricState` `[source: Noise rev. 34 §5.1–§5.3, §7.5]`:
   - the `h` and `ck` chains, `MixHash`, and `MixKey` with HKDF's two outputs as free functions;
   - the static keys encrypted under the handshake keys, and the payloads, each with `h` as associated data and the cipher state's nonce (0, then 1);
   - `Split()`, and record keys `HKDF-Expand(Split() output, label ‖ suite)`;
   - DH as exponentiation with `exp(exp(g, x), y) = exp(exp(g, y), x)`.

   The payloads carry the negotiation: `HELLO_I` (offers, sender, intended peer) in clear in message 1; `HELLO_R`, the ignorable records and `SELECT_R` in message 2; `SELECT_I` in message 3. The suite guess is in the protocol name and the prologue. In `hsI_*` the attacker can forge `RP_RETRY`, and the initiator retries once with its full offer. Both sides recompute Sel.
2. **Record-key secrecy** (`key_*`). The same handshake. Each honest-peer session publishes a test secret encrypted under each of its two record keys. The queries ask whether the attacker learns it, during the sessions and after every static key is revealed (phase 1, AM-4a).
3. **Records** (`rec_*`, `conf_*`). The record layer of §6.2 and §6.3 over an ideal key exchange: each session between honest hosts a and b (a = b allowed) has a fresh sid and fresh per-direction keys. Honest hosts also run sessions with `hE`, whose keys the attacker is given. Three content records and `RP_END{3}` go in each direction, each frame an AEAD tag over `ad0 ‖ chunk` (or an encryption of the chunk) with the position as nonce. The receiver is sequential and fails closed.

   The premises of this abstraction are what families 1 and 2 show: agreement on sid and Π (SG1, SG6a) and secrecy of honest record keys (KS, KS-FS). That the two compose is `[reasoned]`, as follows. Record keys are separate function symbols (`hkexp` of `Split()` outputs), no handshake check accepts a term built with them, and distinct sessions have distinct `ck`. The full composition, the handshake and the records in one ProVerif model, ran out of memory on this VM (§15 R11).

**Attacker and bounds.** The attacker is the network (AM-1) and holds `hE`'s static key (AM-3). Every host other than `hE` is an honest principal with its own static key. The attacker starts any number of initiator and responder runs of any honest host, with any intended peer, the host itself included (Selfie). There is **no bound on sessions or principals**. What is bounded: three records and an end per direction, two attempts per retry chain, and two honest offer configurations (§9).

**Queries**, over the events of GUARANTEES §3:

| Query | Guarantee | Statement |
|---|---|---|
| `SG1-I`, `SG1-R` | SG-1(a), (b) | `inj-event(AcceptI(a, b, true, Π, h2, sid, rid)) ==> inj-event(RunningR(b, a, true, Π, h2))`, and the converse for the responder with sid. Π = (suite, `HELLO_I`, the whole message 2 payload as each side sees it) |
| `SG2a-I`, `SG2a-I-F`, `SG2a-I-S2`, `SG2a-R`, `SG2a-R-F` | SG-2(a), SG-8(a), SG-9 | The accepted peer ephemeral belongs to an honest run of the peer, and the accepted (suite, version) is Sel of the honest offers: (S1, V3) against a responder offering {V2, V3} × {S1, S2}, and (S2, V3) against one offering {V2, V3} × {S2}. In `hsI_*` this is across a retry chain, so it is SG-9 |
| `SG6a-II`, `SG6a-RR`, `SG6a-IR` | SG-6(a) | Two honest Accepts with the same sid are the same initiator run, the same responder run, or partners that agree on the peers and Π |
| `SG1kci-I`, `SG1kci-R` | KCI (optional) | `SG1-I` for A, as initiator, accepting B while A's own static key is public; and `SG1-R` for A, as responder, accepting B while A's own static key is public |
| `KS`, `KS-FS` | premise of SG-3 to SG-5; SG-13(b) | The attacker never learns a secret encrypted under an honest session's record key, during the sessions or after every static key is revealed |
| `SG3` | SG-3, SG-4, SG-7(a) | `inj-event(Deliver(b, a, true, sid, d, i, m)) ==> inj-event(Send(a, b, sid, d, i, m))`, with the direction d and the position i on both sides |
| `SG3-acc` | SG-3, SG-7(b) | Every `Deliver` follows the receiver's own Accept of that sid |
| `SG5` | SG-5 | `Complete(b, a, true, sid, d, n, l) ==> SendEnd(a, b, sid, d, n, l)`, where l is the list of delivered records |
| `SG13a` | SG-13(a) | `attacker(sec)` for a secret sent in an honest session's first record |
| `W-*` | E-3(i) | Reachability. "false" means ProVerif found a trace that reaches the event |

SG-4 follows from `SG3` here `[reasoned]`. The receiver delivers position i only after position i − 1, and `SG3` matches every delivery injectively with the send of the same direction, position and content. So what is delivered is always a prefix of what was sent.

### 8.6 ProVerif results

`python3 run_pv.py --proverif <nix store path>/bin/proverif --work <scratch>` ran 22 models, and every outcome was as expected (`22 models, 0 not as expected: []`), in 1,937 s of ProVerif time in all `[computed: §15 R11]`. Each model's full output, with its attack traces, is in the scratch directory, and `pv/results.md` has every query's result.

| Family | Profile (every property true, every witness reached) | Mutants, each caught by an attack trace on the named query |
|---|---|---|
| Handshake, initiator side, with retry | `hsI_base`: `SG1-I`, `SG2a-I`, `SG2a-I-F`, `SG2a-I-S2`, `SG6a-II`; witnesses `W-AccI`, `W-AccE`, `W-Retry` | M1a (`SG1-I`), M2a (`SG2a-I-F`), M8a (`SG2a-I-F`), M9 (`SG2a-I-F`) |
| Handshake, responder side | `hsR_base`: `SG1-R`, `SG2a-R`, `SG2a-R-F`, `SG6a-RR`, `SG6a-IR`; witnesses `W-AccR`, `W-AccR-self` | M1b (`SG1-R`), M6a (`SG1-R`, `SG6a-RR`), M7c (`SG1-R`) |
| KCI | `kci_base`: `SG1kci-I`; witness `W-kci-AccI` | MKCI (`SG1kci-I`) |
| Record-key secrecy | `key_base`: `KS`, `KS-FS`; witness `W-Keys` | M13b (`KS-FS`), M6a (`KS-FS`). Both keep `KS`: the keys are secret during the sessions, but not after a later Reveal |
| Records | `rec_base`: `SG3`, `SG3-acc`, `SG5`; witnesses `W-Del`, `W-Cmp-IR`, `W-Cmp-RI`, `W-Cmp-self` | M3, M4a, M4b, M7a (`SG3`), M5 (`SG5`) |
| Record confidentiality | `conf_base`: `SG13a`; witness `W-Sec` | M13a (`SG13a`) |

The mutants' attack traces were spot-checked against their intent. For example, in `hsI_M1a` the initiator accepts a message 2 whose clear ignorable field the attacker set, while the responder's `Running` has `xNone`.

## 9. Faithfulness (E-4)

| Model | Wire and code (`ref/record_protection.py`) |
|---|---|
| `m1 = [g, eI, p1]`, with `p1 = [v, s, id]` | `RP_HS1`: `suite` = g. Noise message 1: `e` = eI. The payload is `HELLO_I`: `OFFER` versions = v, `RP_OFFER.suites` = s, `RP_OFFER.sender` = id (`Session._start_attempt`, `_recv_hs1`) |
| `AD2 = [g, eI, p1, eR, sR]` | Noise `h` when message 2's payload is encrypted: protocol name and prologue (g), `e_I`, message 1 payload, `e_R`, encrypted `s_R` |
| `K2 = {ee, es}`; `K3 = K2 ∪ {se}` | Noise `k` after `MixKey(ee)` and `MixKey(es)`; after `MixKey(se)` (`HandshakeState`) |
| `m2 = [eR, sR, pu, c]`, `c = AE(K2, AD2, P2)` | `RP_HS2`. `c` is the encrypted payload `HELLO_R … SELECT_R`. `pu` exists only in mutants that leave a field outside `h` |
| `P2.ch` | `SELECT_R`'s choices (versions), and the suite under which the responder processed message 1 and wrote message 2. That suite is bound by the prologue and the protocol name, and by the responder's check that it equals `Sel` |
| `m3 = [sI, c]`, `c = AE(K3, AD3, ch)` | `RP_HS3`: encrypted `s_I`, then `SELECT_I` |
| `Running`, `Accept` events | `Session` events `Running` (responder, message 2), `Accept` (initiator, message 2; responder, message 3) |
| `TK(dir, gen)` | `HKDF-Expand(Split() output, label)`, then `REKEY` gen times (`Session._keys`, `Direction.rekey`) |
| record term `[k, ad = pos, m]` | `RP_REC`: AEAD with nonce n = pos, which is implicit, and associated data `0x78 0x01` (followed by the chunk in integrity-only suites) (`Direction.seal`, `open`) |
| content kinds `d`, `ku`, `mark`, `end`, `xs` | an `eca.xf` content record; `RP_KU`; `RP_MARK{count}`; `RP_END{count}`; an unknown safe-to-ignore control record in the reserved range (`Session._recv_rec`, §6.3) |
| `Close` | transport close or end of input (`Session.close`): `Abort(E_INCOMPLETE)` |
| stored `SigData = [h, r, kind, n]` | `ToBeSigned` with `h_n` over `RP_SHDR` and r, `external_aad` holding kind and n (`StreamWriter`, `StreamReader`) |
| stored reader state `Recorded`, `PosOf`, `HiOf`, `SealedOf` | `ReaderState.released`, `.highest`, `.sealed`, updated at each verified `RP_SSIG` (§7.2 step 7) |
| stored `Read(rd, pp)`, purpose `pp` | `StreamReader(…, purpose=…)`: the purpose this reading expects |
| local `Deliver`, `Refuse`, `Complete`, `Commit`; s2's `Deliver2`, `Mark2`, `Complete2`, `Abort2`; `Needs(op)` | `Session` events, and `CommitGate.deliver(x, inputs, stream, i)`, `refuse`, `checkpoint(stream, k)`, `complete(stream, n)`, `abort(stream)`, `may_commit(deps, needs_complete, needs)` |
| `IFallback` (mutant MP1 only) | none: the reference never changes profile (§5.8). An `RP_ABORT` ends the attempt (`Session._recv_retry_abort`) |
| (no model counterpart) | the frame header check and `Session.feed()` (§3.4), and the `HELLO` caps (§4.2): not trace properties (§8.3) |

**Simplifications, and why none of them hides an attack** `[reasoned]`:
1. **Typed messages, no type confusion.**
   - Frames have distinct type numbers and fixed layouts, and `eca.xf` encoding is canonical.
   - The models have only the defined frame types. In session mode the profile refuses every other outer frame, safe-to-ignore types included (§3.4), so this matches what an endpoint does. It was an assumption before this revision, when the reference skipped unknown safe-to-ignore frames (§17).
   - Noise messages have a fixed token structure, and each AEAD key and `h` is specific to its message.
   - A term of one kind can therefore never be read as another, except by a bug outside the model. Mutants M7c and MR1 exhibit exactly those bugs.
2. **Hashes as free constructors** (records of their inputs). This is A-1, collision resistance. Noise names transcript collisions as the risk that a weak hash brings `[source: Noise rev. 34 §14 "Hash collisions"]`.
3. **DH as an unordered pair of private keys, with no invalid points.** The implementation signals an all-zero DH output as an error (`cryptography` raises `ValueError` `[computed: §15 R2]`), and sid is `h`, not `ck`. Noise names invalid keys as the reason for both `[source: Noise rev. 34 §12.1; §14 "Channel binding", "Misusing public keys as secrets"]`.
4. **Static keys sent in clear but bound in `h`.** Encrypting `s` under `ee` only adds identity hiding, which is not claimed.
5. **One record per chunk.** Chunks fragment an authenticated byte stream. Each is bound to its position, and parsing is deterministic, so splitting changes neither what is authenticated nor its order.
6. **Bounded universes.** Honest checks compare for equality or compute `Sel` over sets. The universes contain every value an honest run uses, every sub-offer, and every identity in the handshake scopes. Any other value behaves like one already present that differs from every honest value. In the record scopes the offers are fixed and only identities vary, because negotiation tampering is covered by the handshake scopes.
7. **Pinned keys rather than certificates** (AP-4 allows either). **A stateless responder:** a retry consumes the responder's run.
8. **Selection over two dimensions** (versions, suites), each "greatest common". `min` floors are redundant with the offer lists `[source: review RS-6]`. Required contracts (RS-16) are draft.3's change to `Sel`, which Profile R recomputes whatever it is.
9. **Stored streams read whole.** A read verifies one signature over a prefix, as `StreamReader` does at each `RP_SSIG`. A stateful read releases only the records after the position recorded for that stream, which is how `StreamReader` resumes.
10. **Local model.** The protection layer's guarantees are inputs to it; they are checked in `RPSession`. Session s2's handshake is not modelled; its records come from an honest peer, which is what the layer guarantees after Accept.
11. **Unknown control records.** Only the safe-to-ignore kind is modelled (`xs`, in `recku`). The must-understand kind ends the session with `E_UNKNOWN_CRITICAL` and delivers nothing (vector RN23), so it adds no behaviour a model would need beyond a fail-closed abort, which `RPLocal`'s `AuthFail` already covers.
12. **The profile identifier.** `RP_OFFER.profile` is not a model field. Every honest offer has profile 1, and an offer of another profile is skipped as if absent (§4.2). Choosing a profile is local configuration, so the models fix it; MP1 is the weakening that chooses it after a failure.
13. **One key per principal.** Both models give each principal one static key (`St(p)`, `sk(host)`), so a key shared by two engine ids is outside them. The injectivity rule of §4.3, enforced when an endpoint is configured, makes that assumption hold.

**The ProVerif models (§8.5)** use the same mapping, one level lower: `h`, `ck`, the handshake cipher states and their nonces are those of Noise's `SymmetricState` and `CipherState` (`HandshakeState` in the reference), and the record frame is `recA(chunk, tag)` with `tag = aead(k, n, (ad0, chunk), empty)` (integrity-only) or `aead(k, n, ad0, chunk)` (encrypted). Their simplifications, and why none of them hides an attack `[reasoned]`:
1. **Honest offers are fixed configurations.** Every honest initiator offers {V2, V3} × {S1, S2}. A responder offers the same (`cF`) or {V2, V3} × {S2} (`cS2`, so that an honest retry happens). The attacker's own offers are arbitrary terms. SG-2(a) is about Sel of what honest parties offered, and these two configurations cover both a common best suite and the honest-retry case. Every non-empty sub-offer is covered by the TLC handshake scopes (`P1U`, `P2U`). An earlier version in which the attacker chose each honest offer ran out of memory (§15 R11).
2. **Every host other than `hE` is honest**, with its own static key `sk(x)`, so there is no bound on honest principals.
3. **Identity checks come right after the static key is decrypted.** The reference now does the same on the initiator side (§4.2, initiator step 2). On the responder side it checks after the next DH operation; no output lies between the two points, so the same traces are accepted, and the clause set stays small.
4. **Records**: three content records and `RP_END{3}` per direction, with fresh content. No chunking, key update or checkpoint (`RPSession.tla` covers them). The conf models check the first record only.
5. **Model split.** The initiator-side handshake queries run on models with the retry (`hsI_*`). The responder-side, KCI and key-secrecy queries run on models without it (`hsR_*`, `kci_*`, `key_*`). The record queries run over an ideal key exchange (`rec_*`, `conf_*`, §8.5). The reason is memory: the full model ran out of it (§15 R11).
   - Removing the retry removes only honest initiator runs whose guess is S2. The responder is stateless across attempts, and its processing does not depend on the guessed suite except through `hname(g)` and the prologue. So such runs give the attacker nothing that a run with guess S1 does not.
   - Removing the records from the handshake models removes only terms under the record keys. Those are separate function symbols (`hkexp`) that no handshake check accepts.
   - The composition argument for the record family is in §8.5.
6. **The intended peer.** The initiator requires `HELLO_R`'s peer to be its own id, as §4.2 initiator step 4 now says; before this revision only the model had that check (§17). The responder requires `HELLO_I`'s peer to be its own id; the all-zeros wildcard of §4.2 responder step 7 is not modelled. That is safe for the queries `[reasoned]`: a responder that accepts **any** peer has every trace of the wildcard responder, and the reviewer's variant with such a responder (`v_no_peer`) proved `SG1-I`, `SG1-R`, `SG2a-R`, `SG2a-R-F`, `SG6a-RR` and `SG6a-IR` true and reached its witnesses `[computed by the reviewer, §17]`; correspondence queries that hold on a larger set of traces hold on a subset. Models with the wildcard were tried for this revision and given up: `kciR_MKCIR` grew past 51,800 rules and was killed by the out-of-memory killer at about 5 GB resident, while other runs shared the VM, and `hsI_base` had not finished after 10 minutes and was stopped (§15 R16).
7. **`SELECT_I`.** The model's `selectI(ch)` stands for the bytes of `SELECT_R`, which §4.2 now requires. A constructor distinct from `selectR` hides nothing `[reasoned]`: the payload of message 3 is only ever opened under message 3's key and `h`, so its equality with part of message 2's plaintext gives the attacker no term it could use elsewhere. The TLC model has message 3 carry the same choices as message 2 (`Proj(p2, Auth2)`).
8. **Events.** The responder's `Running` carries `h` as it is when message 2 is sent. Every other event carries the final `h`, which is sid. Π is (suite, `HELLO_I` as sent or received, the whole message 2 payload as seen), and τ is a function of these.

## 10. Guarantee by guarantee

Each entry gives whether Profile R satisfies the guarantee, how, the model property and scopes, the mutant the checker catches, and the vectors. Check ids refer to `models/record/results.md`, and counterexamples are in `models/record/traces/<id>.txt`.

**SG-1, handshake agreement. Satisfied.**
- How: Noise XX with the complete negotiation as payloads (§4); engine ids bound to pinned static keys (§4.3).
- Property: `SG1`, injective agreement written as a count. For each honest Accept, the Accepts with the same (peers, role, Π including τ, sid) are no more than the partner's matching Runnings. It holds in `hs1`, `hsR`, `hs2`, `hs3`, `hsX`, `hsE`, `brk`, `rec1`, `rec2` and `self`.
- Mutants caught:
  - M1a: an ignorable negotiation record outside `h`;
  - M1b: the initiator's static key not checked against its claimed id (by the responder);
  - M1bI: the responder's static key not checked against its claimed id (by the initiator);
  - M7c: an initiator authenticator identical to the responder's;
  - M6a (`M6a-SG1`): no responder freshness, which breaks injectivity;
  - M8bs: the suite bound nowhere;
  - MP1: the profile chosen after a failure (§5.8): the initiator falls back to a profile whose peer authentication the attacker can complete, and accepts B without B.
- Vectors: RN06, RN07 (a stripped or injected element makes `RP_HS2` fail with `E_AUTH`), RN10 (impersonation, `E_PEER`), RN13, RN14, RN17 and RN18 (another profile or profile version: refused, no fallback).
- Π.id is agreed only if the pin map is injective (§4.3); a configuration that pins one key for two ids is refused.
- ProVerif, unboundedly many sessions (§8.5): `SG1-I` (with the retry) and `SG1-R` are true. M1a and M1bI (`hsI_*`), M1b, M6a and M7c (`hsR_*`) are caught with attack traces.

**SG-2, downgrade resistance and local policy. Satisfied.**
- (a) `SG2a`: Π = `Sel` of the offers as sent, between honest parties. M2a (version lists outside `h`) is caught, and vector RN06 shows the attack refused.
- (b) `SG2b`: Π lies within the endpoint's own offer, against any peer, in every scope. M2b (no recomputation of `Sel`, with a corrupt responder) is caught. For stored streams, the suite is checked against the reader's policy (vector SN10).
- (c) Profile R hands the authenticated Π to the decoder. Refusing record versions that Π does not allow is the decoder's rule, and it is draft.3's fix for RS-7. `RPLocal`'s `SG2c` checks that rule, and M2c, a decoder that does not check, is caught.
- ProVerif (§8.5): `SG2a-I`, `SG2a-I-F`, `SG2a-I-S2` (across the retry chain), `SG2a-R` and `SG2a-R-F` are true. M2a and M8a are caught.

**SG-3, origin and integrity of every record. Satisfied.**
- How: per-record AEAD under per-direction, per-session keys (§6).
- Property: `SG3`. Every `Deliver` has the receiver's own `Accept`, and, between honest parties, an earlier `Send` by the peer with the same sid, Π, direction, index and content. It holds in `rec1`, `rec2`, `recku`, `self` and `conf`.
- Mutants caught: M3 (no per-record authentication), M7b (an unprotected file stream delivered), M13b in `rec2` (keys from static keys only: a record spliced across sessions), MR2 in `recku` (an unknown control record of a later sender delivered to the decoder as content).
- Unknown non-critical elements can be neither injected nor stripped. Inside `RP_REC` they are authenticated bytes. Outside it, session mode accepts no unknown frame at all (§3.4), so nothing unauthenticated enters a protected session's byte stream.
- Vectors: RN11 (one byte changed: `E_AUTH`), RN09, RN19 (an injected safe-to-ignore outer frame: `E_UNEXPECTED`), RN23 (an unknown must-understand control record: `E_UNKNOWN_CRITICAL`, nothing delivered), RS06 (an unknown safe-to-ignore control record: skipped, not delivered).
- ProVerif (§8.5): `SG3` and `SG3-acc` are true over the ideal key exchange, for unboundedly many sessions between any honest hosts and with `hE`, and `KS` (record keys stay secret) is true over the full handshake. M3 and M7a are caught.

**SG-4, in order and exactly once. Satisfied.**
- How: the nonce is the implicit position, and the receiver fails closed.
- Property: `SG4`, delivered data is always a prefix of what the partner sent.
- Mutants caught: M4a (sequence number not authenticated), M4b (gaps accepted).
- Vectors: RN01 (replay), RN02 (reordering), RN03 (deletion).
- ProVerif (§8.5): `SG3` with the sequential receiver. M4a and M4b are caught.

**SG-5, completeness. Satisfied, checkpoints included.**
- How: `RP_END` and `RP_MARK` inside the authenticated sequence (§6.3).
- Properties: `SG5` (`Complete` ⇒ an earlier authenticated `SendEnd` with that count, and delivered = sent) and `SG5m` (`Checkpoint` ⇒ `Mark`, and the first n records equal). In `recku` they hold with an unknown safe-to-ignore control record in the stream, which is not counted (§6.3).
- Mutants caught: M5 (a transport close accepted as the end), MR1 (the inner record type outside the authenticator: a data record becomes an `END` or a `MARK`), `MR1-mark`.
- Vectors: RN04, RN12, and RS01 (a checkpoint).
- ProVerif (§8.5): `SG5` is true and M5 is caught. Checkpoints and key update are in the TLC model only.

**SG-6, session uniqueness. Satisfied.**
- (a) `SG6a`: two honest Accepts with the same sid are partner runs. M6a and M6b (keys and sid omit one side's ephemeral) are caught, in `hs2` and `hs3`.
- (b) `SG3` in `rec2` (two sessions); `M13b-rec2` is caught.
- (c) Follows from SG-1, since τ is part of Π.
- Vector: RN13 (a session's `RP_HS1` and `RP_HS3` replayed to a fresh responder run: `E_AUTH`).
- ProVerif (§8.5): `SG6a-II`, `SG6a-RR` and `SG6a-IR` are true. M6a is caught three ways: `SG1-R` and `SG6a-RR` (`hsR_M6a`), and `KS-FS` (`key_M6a`).
- Not covered: a sender's own duplicates (L-S6).

**SG-7, direction and role separation. Satisfied.**
- (a) `SG7a` in `self` (Selfie) and `rec1`. M7a (one key for both directions) is caught. Vector RN05.
- (b) The kind of stream and the profile are local (§4.2, §5.8, AP-11). M7b is caught, and vector RN09 is refused with `E_UNEXPECTED`. Stored-stream protection (signatures, `RP_SHDR`) and session protection (`RP_REC` under session keys) have disjoint frame types, keys and purposes. Neither can be accepted as the other `[reasoned]`. Between stored streams and recordings the purpose is signed and checked: MS3 (no purpose check) and M10d (purpose unsigned) are caught in `stP` (SG-10).
- (c) Handshake authenticators are role-specific: messages 2 and 3 use different keys and `h`. M7c is caught. Vector RN14 (`RP_HS2` echoed as `RP_HS3`: `E_AUTH`).
- ProVerif (§8.5): (a) `SG3`, with sessions where a = b (Selfie), and M7a caught (`rec_M7a`); (c) M7c caught (`hsR_M7c`).

**SG-8, algorithm agility with authenticated negotiation. Satisfied.**
- (a) `SG8a`. M8a (suite lists outside `h`, so the attacker strips S1 from both lists and forges a retry, and both sides accept S2) is caught. Vector RN08. The profile identifier, part of Π.alg in GUARANTEES' notation, is not negotiated: it is local configuration on both sides, never taken from bytes or chosen after a failure (§5.8). MP1, the fallback, is caught by `SG1`; vectors RN17 and RN18. An authenticated choice between profiles is OQ-R9.
- (b) Keys are bound to one suite (§5.3). M8c (one stored-stream key under two signature algorithms, with key recovery for the broken one) is caught. For sessions see §3.3, and OQ-R1 on GUARANTEES' wording.
- (c) Identifiers are authenticated. M8b (the verifying algorithm taken from an unauthenticated field) and M8bs (the session suite bound nowhere) are caught. Vector SN06.
- (d) Unknown and GREASE ids never match (vector RS01, `test_unknown_and_grease_suites_never_match`).
- (e) The weakest link: `S-brk` and `S-stbrk` pass, and the limit L-S10 is exhibited by `L-brk2` and `L-stbrk`.
- ProVerif (§8.5): (a) `SG2a-I-F` and `SG2a-I-S2` across the retry chain, with M8a caught. Broken suites are modelled in TLC only.

**SG-9, retry-after-failure downgrade resistance. Satisfied.**
- How: offers are never reduced, and both sides check `Sel` of the full offers (§5.2).
- Property: `SG9` in `hs1`, `hsR`, `brk` and `hsX`.
- Mutant caught: M9 (the retried offer is reduced to the suite an unauthenticated `RP_RETRY` suggests).
- ProVerif (§8.5): `SG2a-I-F` holds across a retry chain with a forgeable `RP_RETRY`, and the honest retry is reachable (`W-Retry`). M9 is caught.
- Vectors: RS04 (honest retry), RN16 (forged retry, then no session under the weaker suite), RN08.

**SG-10, stored streams.** Satisfied for (a) to (d) and (f). (e)(i) and (ii) are optional and supported with reader state, over released records.
- Properties: `SG10a` (origin and integrity, with ctx an argument of both events), `SG10b` (a prefix of what was written for that ctx), `SG10c` (`ReadComplete` ⇒ `Seal`, and the records are equal), `SG10d` (audience, policy, and the purpose this reading expected). They hold in `st`, `stS`, `stP` and `stbrk`.
- Mutants caught: M10a (audience not signed: redirection), M10b (ssid not signed: splicing), M10c (checkpoint and seal indistinguishable: truncation), MS1 (no audience check), in `st`; MS3 (no purpose check: a recording read as a stored stream) and M10d (purpose not signed) for (d) and (f), and M10e (epoch neither signed nor bound by the key: a stream of epoch 2 read as epoch 1), in `stP`. The epoch is bound twice, in the signed header and by the per-epoch key. Removing only one binding is not caught, because the other still holds `[reasoned]`, as for the session suite (§5.4).
- (e): `SG10e1` (no record released twice, no seal verified twice) and `SG10e2` (no record of an older stream released after one of a newer stream) are stated over `Read` events, checkpoints included, as GUARANTEES SG-10(e) now spells out. They hold for the stateful reader (`S-stS`), and the reader still completes and resumes (`W-stS-read`, `W-stS-resume`). MS2, a reader that records state only at the seal (this profile before the review), is caught by both. For a stateless reader they fail (`L-st-e1`, `L-st-e2`): that is limit L-S2, as GUARANTEES says.
- (f): a recording is a stored stream with purpose 2, written by the recorder (`W-stP-rec` reads one). No session record is evidence to a third party (L-S9).
- One byte string per stream (§7.1): an ES256 high-s twin and bytes after the seal are refused. This is not a trace property; vectors SN13 and SN14.
- Vectors: SS01 to SS03, SN01 to SN14.

**SG-11, relays and attestations.**
- **(a) Satisfied.** A transport relay is part of the network, and in every `RPSession` scope the network is the attacker. Every session check therefore holds end to end through transport relays `[reasoned]`.
- **(b) Satisfied.** An `eca.xf` relay ends a Profile R session on each side, so SG-1 to SG-9 hold per hop. The relay rule (send an `RP_END` downstream only for an authenticated upstream end with the same count, and otherwise signal the stream as incomplete) is `SG11b` in `RPLocal`. M11d (a relay that sends an end it did not receive) is caught.
- **(c) to (f) Out of scope.** Profile R is a session and stored-stream profile. A stored-stream signature attests that a writer wrote a stream, not that an origin attests a value's integrity tag t over `REPR`, `DATA`, `BOUND` and `PROV` (RC-9). A converting relay or an archive that re-encodes breaks a stream signature. So Profile R cannot provide end-to-end value attestation, and does not try to.

  **What it requires instead:** a value-attestation profile meeting AP-19, for example a COSE_Sign1 by the origin over (t, c), carried in a must-understand record. Profile R carries such attestation records as ordinary content, authenticated per hop and forwarded opaquely. Profile R needs no change for that, and the positive-only reliance rule (f) is unaffected. RS-9, RS-10 and RS-12(3) are therefore not addressed here.

**SG-12, failure behaviour and commit discipline. Satisfied, as local rules over the layer's events, per stream.**
- Properties: `SG12a` (authenticated inputs only), `SG12b` (no refused value in deps⁺), `SG12d` (each declared completeness requirement met: `Complete` of the named stream, or a `Checkpoint` of it at the required position or later), `SG12g` (nothing delivered after an authentication failure), and the reachability witnesses `W_Indep` (an independent commit happens while a value is refused) and `W_Cp` (a checkpoint lets work commit before the END). `RPLocal` has two sessions, one of them with a checkpoint, each of which the environment can cut.
- Mutants caught:
  - M12a: a commit on input received before Accept;
  - M12b: a completeness-dependent commit before the END;
  - M12c: lineage ignored;
  - M12d: an over-broad refusal, caught by `W_Indep` becoming unreachable;
  - M12e: completeness taken from another stream, one flag for all, which was the reference gate before the review: an operation on s2 commits because s1 completed;
  - M12k: a checkpoint taken to cover every position of its stream;
  - M12g: delivery continues after an authentication failure.
- (e): once a stream ends without `Complete`, `SG12d` forbids every commit that needs its `Complete`, and the reference gate records the abort so that a later event cannot lift it (vector B02). Discarding provisional results is the consumer's action (§6.6). (f) is §5.2, and (h) is §4.2. Vector RN15 refuses a record before the handshake completes, and RN16 shows that a pre-authentication `RP_RETRY` reduces no offer.
- The commit gate vectors are B01 (one session) and B02 (two sessions, a checkpoint and an abort).
- Who declares dependencies and completeness requirements is GUARANTEES OQ-2.

**SG-13, confidentiality.**
- **Claimed for suites 2 and 4: (a) payload secrecy and (b) forward secrecy.**
  - How: the record keys come from `ee`, `es` and `se`, and the ephemerals are erased. Noise gives XX transport destination property 5, "strong forward secrecy" `[source: Noise rev. 34 §7.7]`.
  - Property: `SG13`, the attacker never learns the secret, even after Reveal of every long-term key once the sessions end (`conf`).
  - Mutants caught: M13a (integrity-only records where confidentiality is claimed) and M13b (record keys from static keys only).
  - ProVerif (§8.5): `SG13a` is true over the ideal key exchange (M13a caught), and `KS-FS` is true over the full handshake after every static key is revealed (M13b caught).
- Suites 1 and 3 claim nothing: they are M13a by design.
- (c) Stored-stream confidentiality is not offered. It would need an HPKE stored-stream profile (GUARANTEES §9), which is out of scope.
- (d) Nothing else depends on confidentiality. An `eca.req` confidentiality requirement becomes a policy that lists only suites 2 and 4 `[reasoned]`.

## 11. What survives compromise

| | AM-3 corrupt peer or relay | AM-4a long-term key revealed after the session | AM-4b session key revealed | own static key revealed (KCI) |
|---|---|---|---|---|
| SG-1, SG-2(a), SG-6, SG-7 | hold between honest endpoints (`hsE`, attacker E throughout) | past sessions hold. New sessions: the attacker can act as the compromised party | that direction: nothing from then on `[reasoned]` | hold in both roles: `S-kci` and `S-kciR` pass, and MKCI and MKCIR, static-static authenticators, are caught; ProVerif `SG1kci-I` and `SG1kci-R` are true |
| SG-2(b), (c), SG-12 | hold (local) | hold | hold | hold |
| SG-3 to SG-5, running session | hold between honest pairs | hold, because the record keys need `ee` | lost for that direction from that key on. An `RP_KU` does not restore them: the attacker who holds a key can compute `REKEY` of it `[reasoned]` | hold for the peer's records to A (XX source property 2) `[source: Noise rev. 34 §7.7]`. Not modelled for records: it follows from KCI of the handshake. A accepts only a genuine run of the peer, and then the record keys need `ee`, a DH of two honest ephemerals `[reasoned]` |
| SG-13 (suites 2, 4) | hold between honest pairs | hold for past sessions (`S-conf` with Reveal) | records under that key and later keys are lost. Keys before an `RP_KU` remain safe, because `REKEY` is one-way `[reasoned; source: Noise rev. 34 §11.3]` | — |
| SG-10(a) | hold for an honest writer | forgeable for any claimed epoch ≤ the compromise, unless existence before it is shown independently (L-S3) | — | — |

## 12. Vectors and tests (E-5)

[`vectors/record_protection.json`](vectors/record_protection.json) has 51 vectors. `gen_record_vectors.py --check` confirms that the file is exactly what the generator produces `[computed: §15 R17]`. The 14 vectors added by this revision (§17) leave every earlier vector byte for byte as it was.
- **External (3).**
  - RFC 5869 A.3, checked through Noise's HKDF, which "is simply HKDF from [RFC 5869] with the chaining_key as HKDF salt, and zero-length HKDF info" `[source: Noise rev. 34 §4.3]`.
  - Two cacophony Noise vectors (`Noise_XX_25519_ChaChaPoly_SHA256` and `Noise_XX_25519_AESGCM_SHA256`), with prologue, payloads and transport messages, copied unchanged with their URL and the file's SHA-256 into [`vectors/noise_xx_cacophony.json`](vectors/noise_xx_cacophony.json).

  The reference reproduces every handshake message, the handshake hash and the transport messages byte for byte `[computed: §15 R3]`.
- **Session (29).**
  - RS01 to RS06: every suite, GREASE ids, chunking, a key update, a checkpoint, an honest retry, negotiation choosing draft.3, and an unknown safe-to-ignore control record skipped.
  - RN01 to RN23: one per byte-level attack. Each gives the expected refusal, the step it happens at, the code, and the fact that nothing is delivered after it (`test_negative_session_vectors_never_deliver_after_refusal`). RN17 to RN23 are this revision's: another profile in `RP_OFFER`, a profile version rollback with a forged `RP_ABORT`, an injected safe-to-ignore outer frame, an oversized `RP_HS1` and `RP_REC` refused on the header, too many `OFFER`s, and an unknown must-understand control record.

  A session vector is a script of steps: `start`, `recv` a frame, `feed` bytes as they arrive, `send` a record, `key_update`, `mark`, `end`, `close`, and `seal_raw`, a test hook that seals an inner record the way a later `rp1.x` sender would. It lists the exact output frames and the events each step must report. Every private key and every random value is listed in order of use. An independent implementation can therefore reproduce each byte from the vector alone (E-7), and the tests rebuild every endpoint from that data only, not from the generator's seeds.
- **Stored (17).** SS01 (EdDSA, checkpoint and seal), SS02 (ES256 with deterministic nonces, two readers), SS03 (a stateful reader resumes after a checkpoint), SN01 to SN14. SN11 and SN12 replay a checkpoint prefix and roll back after one to a stateful reader; SN13 and SN14 are a high-s twin and bytes after the seal. A reader entry lists the streams it read before, with the events each must produce.
- **Behavioural (2).** B01, the commit gate on one session. B02, two sessions with a checkpoint and an abort.

`python3 -m pytest -q test_record_protection.py` passes 78 tests `[computed: §15 R17]`. They are: the vectors above, the Noise and HKDF checks, agreement and key separation, the decoder seeing a valid draft.2 session stream, visibility in each record mode, GREASE, policy refusal, caps, unknown frames, the retry limit, the AES-GCM rekey threshold, the checkpoint and end counts, the commit gate, and the stored writer and reader. This revision added tests for the header check and `feed()`, the `HELLO` caps, the profile identifier, the injective pin map, `HELLO_R`'s peer, `SELECT_I`'s bytes, unknown control records, the per-stream gate, the stateful reader, and stored-stream byte uniqueness.

**Overhead** `[computed: §15 R8]`. `RP_HS1` is 119 bytes, `RP_HS2` 237 and `RP_HS3` 122, with one `OFFER`. Each record costs 19 bytes when the record is shorter than 112 bytes: a 1-byte type, version and length, plus the 16-byte tag. It costs up to 21 bytes for longer chunks. A 46-byte `VALUE` becomes a 65-byte frame. That is about the same as `eca.xf`'s own per-value metadata for scalars (SPEC §11), so scalars should be batched or sent as tensors, as before.

## 13. Computational basis (E-6)

- **Per primitive**, the standard analyses apply:
  - Noise's payload security properties for XX `[source: Noise rev. 34 §7.7]`;
  - ChaCha20-Poly1305 and AES-GCM as AEADs within the usage limits of §6.4. The constructions are defined in `[source: RFC 8439 §2.8]` and the limits come from `[source: RFC 9846 §5.5]`. Their security analyses were not opened `[unverified]`;
  - AEAD with an empty plaintext as a MAC `[source: RFC 5116 §2.1]`;
  - HKDF `[source: RFC 5869]`;
  - EdDSA and ECDSA as profiled for COSE `[source: RFC 9053 §2.1, §2.2]`.
- **Not opened.** No computational proof of Noise XX itself was opened for this document `[unverified]`.
- **The composition is covered only by the bounded symbolic model**: the payloads carrying `eca.xf`'s negotiation, the labelled expansion of `Split()`, records with associated data and implicit positions, control records inside the protected stream, and signatures over a context-bound running hash. Its computational security is `[reasoned]`, not proved.

## 14. Status, findings and open questions

**Status (GUARANTEES §7.5).**
- Every claim in §10 is modelled, checked (bounded, TLC) and non-vacuous, and has vectors that the reference implementation passes. The session-mode claims are also checked for unboundedly many sessions in ProVerif, partly compositionally (§8.5), with a binary whose provenance needs the owner's acceptance (OQ-R7).
- **E-7 is not done.** Nobody independent of this text has re-run E-2 to E-5, and no independent implementation exists. The adversarial review of 2026-12-02 re-ran part of E-2 to E-5 and found the problems §17 lists; it was not an E-7 verification, and the fixes in §17 have not been reviewed by anyone independent.
- The profile is therefore **not admitted**, and **no finding is mitigated** (D24; D-formal-28 consequences: "Independently verify the resulting implementations before marking findings mitigated").

**Findings this profile would answer once E-7 passes and draft.3 integrates it.**
- RS-1: SG-3 to SG-6.
- RS-2: SG-7, and role-specific authenticators.
- RS-3: a local stream kind.
- RS-4: SG-9.
- RS-12(1) and (2): DEFS remapping and truncation.
- RS-14: the whole negotiation in `h`.
- RS-15: stored mode and the Π_s policy.

Not answered here:
- RS-5, RS-7 and RS-16 are format and selection changes, in draft.3. Profile R binds and recomputes whatever draft.3 defines.
- RS-13: Profile R's own caps bound the work an unauthenticated peer causes at a Profile R endpoint (§5.7). The format-wide caps and selection function remain draft.3's (OQ-R6).
- RS-9, RS-10 and RS-12(3) need a value-attestation profile.
- RS-6, RS-8, RS-11, RS-17 and RS-18 are outside this document.

**Open questions.**
- **OQ-R1, SG-8(b) wording.** GUARANTEES says "every key is used under exactly one … algorithm". Noise allows one static key across protocols that share the DH and hash functions `[source: Noise rev. 34 §14]`, and Profile R uses one X25519 static key for its four suites. Should SG-8(b) be read, for static DH keys, as one DH function and one hash?
- **OQ-R2, numbers.** Type numbers (§3.1) and error codes 20 to 23 (§3.2) are proposals. The draft.3 synthesis assigns them, together with the other draft.3 records.
- **OQ-R3, initiator identity hiding.** It is lost because `HELLO_I` names the initiator in cleartext. Moving the id into message 3 would hide it, at the cost of the responder's `Running` no longer naming its peer. That trade-off is the owner's to decide.
- **OQ-R4, certificates.** Owner-certified keys (an `RP_CERT` record) instead of pinned keys. This depends on GUARANTEES OQ-3 (`eca.engine`'s `attestation_key`).
- **OQ-R5, PSK mode.** Noise `psk` modifiers for owner-provisioned pairwise keys are not specified. Group keys remain GUARANTEES OQ-5.
- **OQ-R6, AP-16.** Profile R now caps frames on their headers and `HELLO`s before decoding (§3.4, §4.2), which bounds the work at a Profile R endpoint (§5.7). Draft.3 decides the format-wide `OFFER` caps and an O(n log n) selection function. Are Profile R's values (64 children, 16 `OFFER`s, 64 versions per `OFFER`) acceptable to the owner, or should draft.3's replace them?
- **OQ-R7, tool provenance.** The unbounded cross-check (§8.5) uses ProVerif 2.05 from nixpkgs, signature-verified, which the sibling transport step installed. The task asked for ProVerif from the OS package manager, and Ubuntu 24.04 does not carry it. Does the owner accept a Nix-sourced, signature-verified ProVerif as E-2 evidence? If not, §8.5 is advisory and the TLC checks stand alone. Tamarin, also in nixpkgs, was not tried. The compositional step of §8.5 (records over an ideal key exchange) could be removed by a full model on a machine with more memory than the roughly 9 GB available to this step.
- **OQ-R8, `SELECT.transcript`.** Draft.3 decides whether `SELECT.transcript` stays in Profile R streams, where `h` already covers more.
- **OQ-R9, choosing between profiles.** `rp1` makes the profile and its version local configuration (§5.8), as Profile T does. Migrating a deployment to a later profile version then needs coordinated configuration per peer. A later version could carry each endpoint's full set of profiles in its `RP_OFFER` records, which are inside `h`, and refuse a fallback when a newer common profile exists, as TLS_FALLBACK_SCSV and QUIC's version information do. Does the owner want that before a second profile version exists?
- **GUARANTEES OQ-1 still stands.** Binding calibration epochs into the stored-stream ctx would scope a D-formal-32 code-246 invalidation per stream. `RP_SHDR` has no child records, so adding calibration epochs to it needs a new `RP_SHDR` version.

## 15. Runs

The scratch directories are under the workflow scratchpad, `auth-record-*` and, for the review fixes, `auth-fix-record/`. R1 to R4, R8 and R9 were run on 2026-11-30 by the first run of this step. R5 to R7 and R10 to R12 were run on 2026-12-02, when the step was resumed after the owner-requested stop. R13 to R18 were run on 2026-12-02 for the review fixes (§17); R15, R16 and R17 supersede R5, R11, R6 and R7 as the evidence for the current text.

| # | What | Command | Outcome |
|---|---|---|---|
| R1 | Symbolic tools from the OS package manager | `apt-get install -y proverif`; `apt-get update`; `apt-cache policy proverif tamarin-prover`; `apt-cache search proverif`; `apt-cache search tamarin` | `E: Unable to locate package proverif`. After the update, no entry and no search result for either, in Ubuntu 24.04 noble main, universe, restricted and multiverse. Nothing installed |
| R2 | Library behaviour the design relies on | `python3 -I -c '…'`: deterministic ECDSA twice; X25519 with an all-zero public key | `cryptography` 50.0.1. Deterministic ECDSA signatures are equal. The low-order point is rejected: `ValueError: Error computing shared key` |
| R3 | Sources and the Noise check | `curl` of RFC 9053, 8949, 5116 and 8439 and of `cacophony.txt`; `python3 noise_check.py cacophony.txt` | All fetched. Both XX vectors OK |
| R4 | TLC calibration | `java -cp tla2tools.jar tlc2.TLC -noGenerateSpecTE -deadlock -workers 4 …` on `hs1` and `rec1` | `hs1`: 197 distinct states. `rec1` showed a depth of 1225 with an unbounded receive position (a corrupt peer's records), so a bound was added (§8.2). After that, `rec1` has 1,044 states and `rec2` 78,184. `hsX`: 18,990 states in 70 s |
| R5 | Every TLC check, re-run in full on 2026-12-02 | `cd models/record && python3 run_checks.py --tla2tools <scratch>/tools/tla2tools.jar --work <scratch>/auth-record-work/tlc-r2 --workers 2` | 84 checks, 84 as expected (`84 checks, 0 not as expected: []`); 914 s of TLC time in all, on a 4-core VM shared with other workflows. Each check's exact command is in `models/record/results.md` and `results.json`, and each counterexample in `traces/`. The run of 2026-11-30 (`tlcfinal`) that the earlier text of this section cited had been interrupted by the owner-requested stop after 55 of the 84 checks (its log is in the scratch directory), and its `results.*` files were not saved, so this re-run replaces it as the evidence |
| R6 | Tests (2026-12-02, after the R12 fix) | `cd ref && PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider test_record_protection.py` | 52 passed |
| R7 | Vectors (re-checked 2026-12-02, after the R12 fix) | `python3 gen_record_vectors.py`; `python3 gen_record_vectors.py --check` | 37 vectors. "vectors up to date": the fix changes no vector, since no vector reaches the AES-GCM limit |
| R8 | Frame sizes | a Python read of the vector file | `RP_HS1` 119 B, `RP_HS2` 237 B, `RP_HS3` 122 B. A 46-byte record becomes a 65-byte frame |
| R9 | Work before authentication (AP-16) | `python3`: 300 responder runs on one `RP_HS1` offering 16 suites | median 0.198 ms, 95th percentile 0.284 ms, on a shared 4-core VM |
| R10 | Provenance of the ProVerif binary (2026-12-02) | `nix --version`; `nix store verify --sigs-needed 1 /nix/store/1yq9s2jllc2d93mgxb941sxj7dl1h7gx-proverif-2.05`; `nix path-info --sigs <same path>`; `nix config show` | Nix 2.34.6. Verify: exit 0, no error. Signature `cache.nixos.org-1:MVJQ…ZBw==`. `require-sigs = true`, `substituters = https://cache.nixos.org/`, `trusted-public-keys = cache.nixos.org-1:6NCH…hjY=`. `proverif -help` prints "Proverif 2.05" |
| R11 | ProVerif models (2026-12-02) | `cd models/record/pv && python3 gen_pv.py`; then, with a 9.5 GB virtual-memory limit, `python3 run_pv.py --proverif /nix/store/1yq9s2jllc2d93mgxb941sxj7dl1h7gx-proverif-2.05/bin/proverif --work <scratch>/auth-record-work/pv`; the key models re-run with `--only key_base key_M13b key_M6a` after the fix below | `22 models, 0 not as expected: []`, 1,937 s in all. Earlier attempts, kept as a record. (1) One model with every query, fixed honest hosts and attacker-chosen honest offers: `SG1-I` true, then `Fatal error: allocation failure during minor GC` on `SG1-R` at about 90,000 rules. (2) Unbounded honest hosts (§9 item 2) made `SG1-R` provable. (3) The handshake and the records in one model stopped with an allocation failure at about 28,000 rules (twice: injective and non-injective `SG3`), and with one sending direction it was stopped without a result at about 100,000 rules. That led to the compositional record family of §8.5. (4) `query attacker(ktest)` in a model with phases asks about the last phase, so `KS` first duplicated `KS-FS`. It is now `attacker(ktest) phase 0` |
| R12 | The AES-GCM rekey rule (2026-12-02) | the strengthened `test_aesgcm_sender_rekeys_before_the_usage_limit`, run against this reference and, in a scratch copy, against the reference as committed before this step | This reference passes. The earlier one fails with frames per key `[4, 2, 2, 2, 2, 2, 2, 2]`: four frames under the first key against a limit of three, then an `RP_KU` after every record, because it compared the never-reset nonce counter with the limit |
| R13 | The reviewer's probes against the fixed reference | `PYTHONDONTWRITEBYTECODE=1 python3 probes_after.py <security>/ref` (the reviewer's `probes.py`, adapted only where the API changed: P5 builds the oversized frame by hand, P6 uses the per-stream gate, P8 expects the configuration to be refused); `python3 probe10_reviewer.py <security>/ref` | P1 `E_NO_COMMON`, no frame out. P2 `E_UNEXPECTED`, session failed. P3a: the prefix releases 2 records the first time and 0 the second; the whole stream then releases 1 and completes; a later prefix is `E_STALE`. P3b: stream 1 after stream 2's prefix is `E_STALE`. P4: `E_LIMIT` (100 and 1,800 `OFFER`s) and `E_LENGTH` (440 kB and 2.2 MB frames). P5: `E_LIMIT` at configuration, `E_LENGTH` for a 150,016-byte `RP_REC`. P6 `False`. P7a `E_AUTH`. P7b `E_TRUNCATED`. P8 configuration refused, `E_PEER`. P10 `E_UNKNOWN_CRITICAL`, nothing delivered. P9 unchanged (fail closed) |
| R14 | Work before authentication at the new caps (AP-16) | `PYTHONDONTWRITEBYTECODE=1 python3 measure_ap16.py <security>/ref 200`: 200 fresh responders per case on the same frame; median with a distribution-free 95% CI from order statistics (coverage 0.960), and p95 | See §5.7. Load average about 8 on the 4-core VM during the run. Vehicle costs, not limits |
| R17 | Tests and vectors after the fixes | `python3 gen_record_vectors.py`; `python3 gen_record_vectors.py --check`; `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider test_record_protection.py`; a script comparing every earlier vector with the regenerated file | 51 vectors (29 session, 17 stored, 2 behavioural, 3 external), "vectors up to date"; 78 passed. No earlier vector changed in any byte or event |
| R18 | EdDSA signatures with a non-canonical S | `python3 -I -c '…'`: an Ed25519 signature with S replaced by S + L, verified with `cryptography` 50.0.1 | `InvalidSignature`: S ≥ L is refused |

## 16. Sources opened for this document

| Source | URL | Sections read |
|---|---|---|
| Noise Protocol Framework, revision 34 (2018-07-11) | https://noiseprotocol.org/noise.html (text read from https://raw.githubusercontent.com/noiseprotocol/noise_spec/master/noise.md) | §3, §4.1–§4.3, §5 (introduction), §5.1–§5.3, §6, §7.5, §7.7 (definitions, XX row), §8, §11.2–§11.5, §12.1, §12.3–§12.5, §13, §14 |
| Cacophony Noise test vectors | https://raw.githubusercontent.com/haskell-cryptography/cacophony/master/vectors/cacophony.txt | the two XX vectors used (the file's SHA-256 is recorded in `vectors/noise_xx_cacophony.json`) |
| RFC 5116, AEAD interface | https://www.rfc-editor.org/rfc/rfc5116.txt | §2.1 |
| RFC 5869, HKDF | https://www.rfc-editor.org/rfc/rfc5869.txt | §2.3, §3.2, App. A.3 |
| RFC 8439, ChaCha20 and Poly1305 | https://www.rfc-editor.org/rfc/rfc8439.txt | §2.8 heading only (the construction's name and location) |
| RFC 8949, CBOR | https://www.rfc-editor.org/rfc/rfc8949.txt | §4.2.1 |
| RFC 9052, COSE structures | https://www.rfc-editor.org/rfc/rfc9052.txt | §3.1, §4.1 (detached content), §4.2, §4.3, §4.4, §9 |
| RFC 9053, COSE algorithms | https://www.rfc-editor.org/rfc/rfc9053.txt | §2.1, §2.2 |
| RFC 9846, TLS 1.3 | https://www.rfc-editor.org/rfc/rfc9846.txt | §4.7.3, §5.3, §5.5 read for this document. §4.1 and §6.1 are quoted from GUARANTEES.md, not re-read |
| RFC 9368, QUIC compatible version negotiation | https://www.rfc-editor.org/rfc/rfc9368.txt | §4, quoted from GUARANTEES.md, not re-read |
| RFC 9052 §12 | https://www.rfc-editor.org/rfc/rfc9052.txt | quoted from GUARANTEES.md SG-8(b), not re-read |
| RFC 8701, GREASE | https://www.rfc-editor.org/rfc/rfc8701.txt | abstract, §1 |
| ProVerif 2.05 manual (Blanchet, Smyth, Cheval, Sylvestre), text extracted from the PDF fetched for GUARANTEES.md | https://bblanche.gitlabpages.inria.fr/proverif/manual.pdf | §4.3.1 (equalities after `==>`, `attacker(M) phase n`), §4.1.2 (`[data]` and `typeConverter` declarations). Used for the model syntax of §8.5 only |
| Repository | `security/GUARANTEES.md`; `exchange-format/SPEC.md` §2, §3, §5, §6.1, §6.5–§6.7, §7, §8, §12; `registry.json`; `ref/xf.py`; decisions D-formal-28, D-formal-33; security review RS-1 to RS-18 (workflow scratch `reviews.txt`) | as listed |

## 17. Changelog

### Unreleased: fixes after the adversarial review of 2026-12-02

The review re-ran the TLC checks, the reference tests and vectors and 15 of the ProVerif models, and probed the reference (its scratch evidence is in the workflow scratchpad, `auth-review-record/`). It found no attack on a mandatory session guarantee between two honest endpoints. It found 4 major and 6 minor problems and 9 gaps between the models and the specified bytes.

**Status of every item: confirmed, and fixed in this text, the reference, the models and the vectors. None is mitigated** (D24): no one independent has verified the fixes (E-7). None is disputed. The reviewer's probes, re-run against the fixed reference, now end in refusals `[computed: §15 R13]`.

| # | Finding (severity) | What changed | Evidence after the fix |
|---|---|---|---|
| 1 | SG-10(e): records released at a checkpoint were not counted, so a stateful reader released a checkpoint prefix again and again, and accepted an older stream after a checkpoint-only read of a newer one (major; probes P3a, P3b) | §7.2 step 7: reader state per (writer, ssid) and per writer, updated at every verified signature before release; positions already released are not released again, which allows resumption. GUARANTEES SG-10(e) now says that "accepts" means `Read`, checkpoints included (an additive clarification) | `RPStored`: `SG10e1`, `SG10e2` over `Read` events hold in `stS`; MS2 (state only at the seal) caught by both; `W-stS-resume` reached. Vectors SS03, SN11, SN12 |
| 2 | AP-16: `HELLO_I` decoded before the 65535-byte cap; no frame-length caps; the worst case inside the cap was not the measured one (major; P4) | §3.4: type, version and length checked on the header, before the body is read; §4.2: `HELLO` child caps checked by a header scan before decoding; §5.7: worst case stated as an operation count, and measured with intervals as a vehicle cost | Vectors RN20, RN22; `test_frame_caps_are_checked_on_the_header`, `test_hello_caps_before_decoding`; §15 R14 |
| 3 | Profile rollback: `RP_OFFER.profile` parsed but not checked; nothing forbade falling back to another profile or version after a failure (major; P1) | §5.8: the profile and its version are local configuration, never taken from bytes or chosen after a failure; `RP_OFFER` records of another profile are skipped and never match; `E_VERSION` leads to no fallback. Option (b) of the review, an authenticated list of profiles, is left to a later version (OQ-R9) | TLC mutant MP1 caught by `SG1`; vectors RN17, RN18 |
| 4 | SG-12: the reference gate had one completeness flag for everything, no checkpoints and no abort (major; P6) | §6.6: completeness per stream; requirements name a stream and either its END or a checkpoint position; aborts recorded; the gate takes `Session` and `StreamReader` events | `RPLocal` with two sessions and a checkpoint: `SG12d` holds; M12e (completeness from another stream) and M12k (checkpoint position ignored) caught; `W_Cp` reached. Vector B02 |
| 5 | AP-8: `RP_REC` frames above 65535 bytes were produced and accepted, which voids the AES-GCM frame limit (minor; P5) | §6.2: a chunk limit above 65519 is refused; both ends enforce 65535; the receiver checks it on the header | Vector RN21; probe P5 now `E_LIMIT` and `E_LENGTH` |
| 6 | SG-3: unauthenticated safe-to-ignore outer frames were skipped inside a session (minor; P2) | §3.4: session mode has no safe-to-ignore outer frames; every unexpected frame type is refused | Vector RN19; the models' "only defined frame types" is now what the reference does (§9 item 1) |
| 7 | Unknown inner control records were delivered as content and counted, which broke `RP_END` (minor; P10) | §3.1, §6.3: ids 64 to 90 reserved; inside `RP_REC` an unknown must-understand record in the range is `E_UNKNOWN_CRITICAL`, an unknown safe-to-ignore one is skipped and not counted | TLC mutant MR2 caught by `SG3` in `recku`; vectors RS06, RN23 |
| 8 | A second byte string verified as the same sealed stream: an ES256 high-s twin, or bytes after the seal (minor; P7) | §7.1: ES256 in low-s form, high-s refused; §7.2 step 8: nothing may follow the seal, checked before release | Vectors SN13, SN14; `test_stored_stream_bytes_are_unique`; Ed25519 S ≥ L refused by the library (§15 R18) |
| 9 | The pin map was not required to be injective (minor; P8) | §4.3: one engine id per static key, refused at configuration | `test_pin_map_must_be_injective`; §9 item 13 |
| 10 | E-3 gaps: KCI only for the initiator role; no initiator-side M1b; no purpose or epoch mutant; §11 cells untagged (minor) | Responder-side KCI scope and queries; M1bI; scope `stP` with a recording; §11 tags | TLC `S-kciR`, MKCIR, M1bI, MS3, M10d, M10e, `W-stP-rec`; ProVerif `kciR_base`, `kciR_MKCIR`, `hsI_M1bI` |

**Model gaps the review listed, and what changed.**
- `RPStored` freshness over `ReadComplete` only: item 1.
- `RPLocal` with one session and no checkpoints: item 4.
- Not modelled anywhere: `RP_OFFER.profile` and profile choice (item 3, MP1, §9 item 12); unknown outer frames (item 6, now refused, §9 item 1); unknown inner control records (item 7, `xs` in `recku`, §9 item 11); frame caps and work before authentication, and the uniqueness of stored-stream bytes, which are not trace properties and are shown by caps, measurements, vectors and tests (§8.3).
- The ProVerif initiator checked `HELLO_R`'s `peer`, which the text and the reference did not, and the ProVerif responder had no wildcard. The text (§4.2, initiator step 4) and the reference now check `HELLO_R`'s `peer`, so the model matches them. The wildcard is still not modelled; §9 (ProVerif item 6) now argues why that is safe, from the reviewer's variant that accepts any peer, by trace inclusion. Modelling it directly ran out of memory here (§15 R16).
- One key per principal in both models: item 9 and §9 item 13.
- KCI for the initiator role only: item 10.
- Π.τ covered only the payloads of messages 1 and 2, and `SELECT_I` was compared after stripping children: `SELECT_I` must now be byte-identical to `SELECT_R`, so τ determines every negotiation byte (§4.1, §4.2, responder step 3; `test_select_i_must_be_byte_identical_to_select_r`).
- TLC state counts of violating runs are not reproducible with 2 workers: `results.md` and §8.4 now say so, and only passing runs' counts are given as stable.
- The ProVerif record family over an ideal key exchange is still a compositional `[reasoned]` step. This revision did not attempt the full composition (OQ-R7).

**Also changed.** §10 SG-2 listed (c) twice; the duplicate is removed. The reviewer's probe P9 (a forged `RP_REC` after the peer's `RP_END` ends the whole session) is fail-closed behaviour, and availability is out of scope (GUARANTEES §2), so nothing changed for it.
