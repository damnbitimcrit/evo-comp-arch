# `eca.xf` security guarantees

| | |
|---|---|
| **Applies to** | `eca.xf` 1.x from draft.3 on: sessions, stored streams, relays and value attestations |
| **Status** | Proposal. The guarantees are **defined**. No profile has been modelled or demonstrated, so no profile is admitted. The draft.3 synthesis integrates this text into `SPEC.md` |
| **Decided by** | Owner, D-formal-33 (authentication states guarantees, not one mechanism) and D-formal-28 (refinements 1 to 3) |
| **Findings it answers** | Security review RS-1 to RS-5, RS-7, RS-9, RS-10, RS-12 to RS-16, all or in part (§10). **None is mitigated.** Under D24 and the owner's instruction, a finding is mitigated only after an independently verified implementation removes it |
| **Draft.2 today** | `AUTH` in draft.2 covers the handshake only. Treat it that way (D-formal-33, consequences) |
| **Evidence tags** | `[source: …]` means the cited text was opened for this document, and §12 gives each URL and the sections read. `[computed]` means a command was run and its output read. `[reasoned]` means the argument is given here. `[unverified]` means not checked |

The keywords MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119 and RFC 8174.

## 0. What this document is

The owner decided: "For authentication, specify end-to-end security guarantees rather than mandating one implementation. Permit authenticated transport or record-level protection where each demonstrably satisfies those guarantees." He also said: "Ensure exchange authentication covers subsequent messages, replay protection and negotiated contract versions, not just the initial handshake." `[source: architecture/decisions/D-formal-33-exchange-authentication-guarantees.md]`

This document therefore fixes four things:
- **The system and attacker models** that the guarantees are stated against (§1, §2).
- **The guarantees.** Each is a property of traces, stated as a correspondence (agreement), ordering or secrecy property over the events of §3. The guarantees are SG-1 to SG-13 in §4.
- **What "demonstrably satisfies" means**: the evidence a profile must supply (§7).
- **The requirements an admissible profile must meet** (§8).

It does not choose a mechanism. A *profile* is a concrete mechanism together with its evidence. Examples are TLS 1.3 with a channel binding, a Noise handshake, record-level protection keyed from an authenticated key exchange, and COSE-signed stored streams. §9 sketches the classes it expects, as orientation only.

Names: the security guarantees are SG-1 to SG-13. They are unrelated to Gate 1's G-1 to G-3 (D-formal-25 to D-formal-27).

## 1. System model

### 1.1 Parties and roles

- **Endpoint.** Any component that reads or writes `eca.xf` streams: an engine (producer or consumer of values), the coordinator, a verifier, a recorder or archive, or a relay. Its identity is its 128-bit component identifier. This is the engine descriptor's `id`, which also appears in `PROV.producer` `[source: architecture/contracts/engine-descriptor/SPEC.md §2; exchange-format/SPEC.md §6.5]`.
- **Session roles.** *Initiator* (I) and *responder* (R).
- **Stored-stream roles.** *Writer* (W) and *reader* (Rd).
- **Owner.** Holds the trust root (§1.4) and sets local policy: floors, required contracts, allowed profiles and algorithms, and which peer identities are acceptable.
- **Honest.** An endpoint is honest if it follows this specification and its long-term keys are not known to the attacker. Under AM-4 (§2), "honest at time t" means uncompromised up to time t.

An endpoint's role and the kind of stream it expects are **local inputs** to that endpoint, taken from its configuration or its caller. They are never read from received bytes (SG-7(b)). Draft.2 took the stream kind from `HELLO.role`, and that allowed the handshake to be stripped (RS-3) `[source: review RS-3; computed: attacks.py §4 re-run on HEAD bd2b273, output unchanged]`.

### 1.2 Sessions, stored streams and recordings

- **Session.** An interactive exchange between two live endpoints. It has a negotiation (draft.2: `HELLO`/`OFFER`/`SELECT`/`CHOICE`, SPEC §8) followed by one stream in each direction. Both endpoints can contribute fresh randomness, so freshness and replay protection are achievable (SG-4, SG-6).
- **Stored stream.** One direction, written once and read later, possibly many times and possibly years later (archival readability, SPEC §9). The readers may be unknown at write time. A reader cannot contribute freshness, so some properties are impossible without reader state (SG-10(e), L-S2).
- **Recording.** A copy of a session stream kept for audit. Session protection (keys known to both peers) is not evidence to a third party. A recording therefore carries origin guarantees only as a stored stream written by the recorder (SG-10(f)).

### 1.3 Relays and adapters

- **Transport relay.** Forwards protected bytes and is not an `eca.xf` endpoint (a router, a proxy, a message queue). For the guarantees it is part of the network (AM-1).
- **Pass-through relay.** An `eca.xf` endpoint that ends a session on each side and forwards records unchanged (Rule 5.2).
- **Converting relay or adapter.** An `eca.xf` endpoint that changes a value: it re-encodes into another representation (R-CONVERT), re-bounds or re-derives it (Rule 5.3). It is the origin of the value it emits.

`[source: SPEC.md §5]`

### 1.4 Keys and trust

| Key | Holders | What it can support |
|---|---|---|
| **Owner trust root** | The owner, offline | Certifies per-engine identity keys and their validity epochs. If it is compromised, every identity guarantee fails (L-S8) |
| **Per-engine identity key** (signature or static Diffie-Hellman) | One engine | Origin authentication to that engine. Key-compromise-impersonation (KCI) resistance where the profile provides it. Third-party-verifiable origin for stored streams and attestations (signatures only) |
| **Pairwise pre-shared key** (owner-provisioned) | Exactly two engines | Origin authentication between the pair. Not KCI-resistant, because either holder can act as the other. Not forward secret unless the profile combines it with an ephemeral key exchange `[source: RFC 9846 App. F.1, "Forward secret…", psk_ke]` |
| **Group pre-shared key** | More than two engines | Origin only to the group. "A compromised group member can impersonate any other member", and a non-member "can reroute handshakes between honest group members" `[source: RFC 9846 App. F.8]`. It cannot support SG-3 at engine granularity (AP-5) |
| **Session keys** | The two endpoints of one session | Record protection. Derived per session and erased at its end |
| **Stream-signing key** | One writer, delegated by its identity key | Stored-stream origin within the epoch it is certified for |

An engine's identity key must be bound to its `id` by the trust root, not self-declared. The engine descriptor currently places `attestation_key` under `advisory`, which is safe-to-ignore `[source: engine-descriptor/SPEC.md §2 (advisory row), §8 (attestation)]`. A field that integrity depends on cannot be safe-to-ignore (Rule 5.1). That is an open question for `eca.engine` (§11, OQ-3) `[reasoned]`.

### 1.5 What is on the wire

**In draft.2.** Self-delimiting TLV records `type version length body` with canonical encoding, so that every valid stream has exactly one encoding. Then `HELLO{role, nonce:bytes16, OFFER*}`, `SELECT{transcript:bytes32, CHOICE*, AUTH{alg, tag:bytes32}?}`, `VALUE`, `DEFS` and `ERROR`. `AUTH` is an HMAC-SHA-256 over a hash of the two `HELLO`s only. No other protection field exists: no record MAC, no sequence number, no end record. `DIGEST` is unkeyed and covers only `REPR` and `DATA`. `[source: SPEC.md §1–§3, §6.6, §7, §8.1; registry.json; review RS-1]`

**What any profile adds, abstractly.** These are the elements the guarantees need. Where they live (inside TLS records, as `eca.xf` wrapper records, or as COSE structures) is the profile's choice:
1. an authenticated binding of the **whole** negotiation (SG-1);
2. a per-record authenticator with a sequence position, explicit or implicit (SG-3, SG-4);
3. an authenticated end, and optionally checkpoints (SG-5);
4. an authenticated stored-stream context and seal (SG-10);
5. value-level attestations bound to the value's integrity tag (SG-11; RC-9 defines the tag over `REPR`, `DATA`, `BOUND` and `PROV`);
6. profile and algorithm identifiers in offers (SG-8).

### 1.6 Assumptions

- **A-1, perfect cryptography (symbolic).** Without the key, the attacker cannot forge a MAC, signature or AEAD ciphertext, cannot invert or collide hashes, and cannot guess fresh values. The computational assumptions behind this (collision-resistant hashes, unforgeable MACs and signatures, AEAD within its usage limits) are those of the standard constructions a profile builds on. Symbolic results "do not apply to the computational model, at least not directly" `[source: ProVerif manual 2.05 §4.2.5]`.
- **A-2, byte agreement is meaning agreement only for conforming decoders.** The guarantees are about bytes. Two conforming decoders agree on what a byte string means, because encoding is canonical (SPEC §3). A parser differential breaks this even when every guarantee holds. RS-11 (duplicate ignorable records) and RS-18 (`E_LIMIT` as MAY) are differentials, and they are fixed in the format, not here `[reasoned]`.
- **A-3, local policy integrity.** An endpoint's policy and configuration (trust root, floors, allowed algorithms, role) are not under the attacker's control.
- **A-4, randomness and erasure.** Honest endpoints have good randomness, and erase ephemeral and session secrets when a profile says so.
- **A-5, no global clock.** No guarantee assumes synchronised clocks. Where a property needs time (SG-10(e)), the profile states the clock assumption.

## 2. Attacker models

| Model | The attacker can | It cannot |
|---|---|---|
| **AM-1 Network (Dolev-Yao)** | Read every message. Drop, delay, reorder, replay and inject messages, and modify any of them. Run unboundedly many sessions in parallel, and run sessions with honest endpoints under its own legitimate identity. Compute any constructor or destructor on terms it knows: pairing and projection, hashing, MAC and signature computation with keys it holds, encryption and decryption with keys it holds, Diffie-Hellman with exponents it holds | Act beyond A-1 |
| **AM-2 Compromised relay** | AM-1, plus the credentials of one or more relays. It acts as those relays on their hops: it can change, drop, reorder or invent anything it forwards and authenticate it per hop | Forge what is protected end to end by keys it does not hold |
| **AM-3 Compromised peer** | AM-1, plus the long-term keys of some endpoints, chosen before the sessions in question (static corruption). It runs sessions as them and sends any content under their identity. It lies about its own capabilities | Break the guarantees of a session between two honest endpoints, or make an honest endpoint attribute content to a different honest endpoint |
| **AM-4 Later key compromise** | AM-1, plus, from a time t_c on, the long-term keys of an honest endpoint (AM-4a). Separately, the current session secrets of a running session (AM-4b) | Change anything that was accepted before t_c, since it has already happened |

The network model is the Internet threat model. The attacker "can read any PDU … and undetectably remove, change, or inject forged packets", and the end systems are assumed not to be compromised `[source: RFC 3552 §3]`. It is also the attacker of TLS 1.3's analysis: "an active network attacker, which means it has complete control over the network" `[source: RFC 9846 App. F.1]`. ProVerif calls it the "Dolev-Yao" attacker, which may "read, modify, delete, and inject messages", decrypt "if it has the necessary keys", and also "captures the behavior of dishonest participants" `[source: ProVerif manual 2.05, ch. 3 introduction]`. The original Dolev-Yao paper was not opened `[unverified]`. AM-2 and AM-3 are the dishonest-participant part, made explicit for relays and peers.

**Out of scope.** Availability: the attacker can always drop everything, so every guarantee is a safety property ("nothing wrong is accepted or committed"), never a liveness property. Traffic analysis of lengths and timing: TLS "is susceptible to a variety of traffic analysis attacks based on observing the length and timing" `[source: RFC 9846 App. F.3]`. Side channels. Compromise of the trust root (L-S8). Malicious implementations of the honest endpoint itself.

## 3. Events and notation

The guarantees are stated over the following events. A profile's model emits each one at the point named here (§7.2).

| Event | Emitted by | When |
|---|---|---|
| `Offer(A, ρ, O, r)` | A | A starts a handshake in role ρ ∈ {I, R} with its **complete** offer O (contract versions with major, minor and label; capabilities; profiles and algorithms; required flags; claimed identity) and fresh contribution r |
| `Running(A, B, ρ, Π, sid)` | A | A has computed parameters Π and session identifier sid with intended peer B, and is about to send its authenticator for them |
| `Accept(A, B, ρ, Π, sid)` | A | A has verified B's authenticator and will now deliver records of sid |
| `Send(A, B, sid, Π, d, i, m)` | A | A protects m as the i-th record (i = 0, 1, …) of direction d |
| `Deliver(B, A, sid, Π, d, i, m)` | B | B's protection layer releases m to the `eca.xf` decoder as the i-th record of d |
| `SendEnd(A, B, sid, Π, d, n)` / `Mark(A, B, sid, Π, d, k)` | A | A ends d after n records, or marks a checkpoint after k records |
| `Complete(B, A, sid, Π, d, n)` / `Checkpoint(B, A, sid, Π, d, k)` | B | B has verified the end of d with count n, or a checkpoint at k |
| `Abort(A, sid, e)` | A | A ends the attempt or session with error e |
| `Attempt(A, B, ch, k, O)` | A | A makes the k-th attempt of retry chain ch toward intended peer B, with offer O |
| `Write(W, ctx, i, m)`, `Seal(W, ctx, n)` | W | W writes the i-th record of the stored stream with context ctx, or seals it after n records |
| `Read(Rd, W, ctx, i, m)`, `ReadComplete(Rd, W, ctx, n)` | Rd | Rd accepts the i-th record as written by W with context ctx, or verifies the seal |
| `Attest(O, t, c)` | O | O attests integrity tag t with context c |
| `AcceptAttested(C, O, t, c)` | C | C verifies O's attestation and checks that t matches the value C holds |
| `Refuse(B, x)` | B | B refuses an element or value x: unknown critical element, failed check, decode error, or not valid under Π |
| `Commit(B, op, deps)` | B | An operation op commits. deps is the set of inputs and facts it depends on, as its declaration states (§4, SG-12) |
| `Reveal(k)` | attacker | The attacker learns key k (AM-4) |

Notation:
- **Π (negotiated parameters).** Π.ver, the chosen version (major, minor, label) per contract. Π.cap, the capabilities. Π.alg, the profile identifier and every algorithm and parameter it uses. Π.id, the identities and roles of both ends. Π.τ, a collision-resistant hash of the **complete** negotiation: every byte of every record from the first `HELLO` up to and including the choice, ignorable records and children included (RS-14).
- **Directions and sequences.** d ∈ {I→R, R→I}, and dir(A→B) is the direction in which A sends to B. Sent_A(sid, d) is the sequence of m in A's `Send` events, in index order. Delivered_B(sid, d) is the same for B's `Deliver` events. ⊑ means "is a prefix of".
- **Selection and policy.** Sel(O_I, O_R) is `eca.xf`'s deterministic selection function (draft.3's version), returning Π or ⊥. Pol_A is A's local policy: floors, required contracts, allowed algorithms, acceptable peers.
- **Dependencies.** deps⁺(op) is deps(op) closed under lineage (`INPUTS`, references).
- **Earlier.** "Earlier" means at an earlier position in the same trace.
- **Agreement and injectivity.** "Agreement" is Lowe's: "whenever A … completes a run of the protocol, apparently with responder B, then B has previously been running the protocol, apparently with A, … and the two agents agreed on the data values …, and each such run of A corresponds to a unique run of B" `[source: Lowe 1997, Definition 2.4]`. In ProVerif terms that is an injective correspondence: "for each occurrence of the event e … there is a distinct earlier occurrence of the event e′" `[source: ProVerif manual 2.05 §3.2.2]`.

## 4. Guarantees

Each guarantee gives the property, a reading of it, the attacker models it must hold under, what draft.2 does, and its canonical mutant: the weakening that the checker must catch (§7.3). Unless a guarantee says otherwise, A and B range over honest endpoints, and the property holds in the presence of AM-1 together with any number of AM-3-corrupted other endpoints.

### SG-1. Handshake agreement

**Property.** (a) `Accept(A, B, ρ, Π, sid)` ⇒ an earlier `Running(B, A, ρ̄, Π, sid)`, where ρ̄ is the complementary role. (b) Injectivity: distinct `Accept` events of A correspond to distinct `Running` events of B.

**Reading.** When A accepts, B really ran the handshake with A, in the other role, and with the same view of everything: identities, roles, every contract version including the minor, capabilities, algorithms, and the complete negotiation transcript Π.τ. Each of A's sessions has its own run of B. Agreement is with B's `Running`, not B's `Accept`: the side that authenticates last cannot know whether its peer accepted. TLS 1.3 says the same of a server that sends before the client's `Finished`: it has "no assurance of either the peer's identity or its liveness" `[source: RFC 9846 §4.5.3]`.

**Holds under.** AM-1, and AM-3 for sessions between honest endpoints.

**Precedent.** TLS 1.3 hashes every handshake message into the transcript and authenticates it with the `Finished` MAC `[source: RFC 9846 §4.1, §4.5.3]`. Noise binds earlier negotiation into the handshake hash as a prologue, "to ensure they share identical views of that negotiation" `[source: Noise rev. 34 §6]`.

**Draft.2.** Fails. The transcript covers only the two `HELLO`s, so ignorable children of `SELECT`/`CHOICE` and records between `HELLO` and `SELECT` are outside it (RS-14). The `AUTH` tag has no role label, so it is reflectable (RS-2) `[source: review RS-2, RS-14; computed: attacks.py §5, §6 re-run]`.

**Canonical mutants.** M1a: the authenticated transcript covers only the `HELLO`s. M1b: identities are not bound into the authenticator (unknown key share).

### SG-2. Downgrade resistance and local policy

**Property.**
- (a) **Network.** `Accept(A, B, ρ, Π, sid)` ⇒ Π = Sel(O_I, O_R), where O_I and O_R are the offers in the `Offer` events of the honest initiator and responder of sid, as sent rather than as received.
- (b) **Local; holds against a corrupt peer.** `Accept(A, X, ρ, Π, sid)` for any X ⇒ Π is permitted by Pol_A, and Π is drawn from A's own offer. Every chosen version, capability and algorithm appears in A's offer. Every contract that Pol_A marks required is present, so it cannot be bypassed by omission (RS-16). Every floor in Pol_A is met.
- (c) **Content under Π; local.** B treats a delivered record as valid only if it is valid under Π: record versions and required children are those that Π's contract version allows. Anything else is refused (SG-12). This closes per-record downgrade inside a negotiated session (RS-7).

**Reading.** No attacker can make two honest endpoints settle below the best common choice of what both actually offered. This is RFC 9846's downgrade property: "the same as if the peers had been communicating in the absence of an attack" `[source: RFC 9846 App. F.1]`. No peer, however hostile, can make an endpoint accept parameters its own policy forbids.

**Holds under.** (a): AM-1, with honest A and B. (b) and (c): every model, because they are local checks.

**Limit.** A peer that understates its own capabilities cannot be detected (limit L9 `[source: architecture/limits-register/register.json L9]`). Property (a) speaks of what the honest sides offered.

**Draft.2.** (a) fails on unprotected channels: the transcript is unauthenticated or reflectable (RS-1, RS-2). (b) fails for required contracts (RS-16). (c) is absent (RS-7) `[source: review RS-1, RS-2, RS-7, RS-16; computed: attacks.py §11 re-run]`.

**Canonical mutants.** M2a: the offers are not covered by the authenticator, so the attacker strips versions. M2b: the initiator does not recompute Sel.

### SG-3. Origin and integrity of every record, under the negotiated parameters

**Property.** `Deliver(B, A, sid, Π, d, i, m)` ⇒ an earlier `Send(A, B, sid, Π, d, i, m)`, with d = dir(A→B) and m byte-identical. In addition, `Deliver(B, A, sid, Π, …)` ⇒ an earlier `Accept(B, A, ρ_B, Π, sid)`.

**Reading.** Every record B accepts after the handshake was sent by A, in this session, under the parameters both agreed. This covers `VALUE`, `DEFS`, `ERROR`, the end record, and every unknown or future top-level record, each with all its children, unknown safe-to-ignore children included. Because `DEFS` records are covered and delivered in order (SG-4), nobody can remap `REPR_REF` or `PROV_REF` (RS-12(1)). Unknown non-critical elements that a receiver skips are still authenticated as bytes. They can be neither injected nor stripped, and a pass-through relay forwards them opaquely (D-formal-28 refinement 1).

**Holds under.** AM-1, and AM-3 for sessions between honest endpoints.

**Precedent.** The TLS record layer's integrity property: "an attacker should not be able to craft a new record which is different from an existing record which will be accepted by the receiver" `[source: RFC 9846 App. F.2]`.

**Draft.2.** Fails. Nothing after `SELECT` is bound to a key (RS-1). A relay's `DEFS` swap changed a scale from 0.5 to 1000 with no error `[source: review RS-1, RS-12; computed: attacks.py §7 re-run]`.

**Canonical mutant.** M3: records after the handshake are not authenticated (draft.2's design).

### SG-4. In-order, exactly-once delivery within a session direction

**Property.** At every point of every trace, Delivered_B(sid, d) ⊑ Sent_A(sid, d), for d = dir(A→B). B's `Deliver` events for (sid, d) carry the indices 0, 1, 2, … in that order, each at most once.

**Reading.** No replay, no reordering, no insertion, and no deletion except of a suffix, which is truncation (SG-5). Equivalently, as an injective correspondence: each `Deliver` has its own distinct `Send` with the same arguments, and a `Deliver` with index i+1 is preceded by the one with index i. These are TLS's "order protection/non-replayability": the attacker should not be able "to cause the receiver to accept a record which it has already accepted or cause the receiver to accept record N+1 without having first processed record N" `[source: RFC 9846 App. F.2]`.

**Holds under.** AM-1, and AM-3 for sessions between honest endpoints.

**Draft.2.** Fails (RS-1): it has no sequence binding.

**Canonical mutants.** M4a: the sequence number is not covered by the authenticator. M4b: the receiver accepts any index greater than the last one, so gaps (deletion) go undetected.

### SG-5. Completeness: authenticated end and checkpoints

**Property.** `Complete(B, A, sid, Π, d, n)` ⇒ an earlier `SendEnd(A, B, sid, Π, d, n)`. At that point Delivered_B(sid, d) = Sent_A(sid, d), of length n, and after `Complete`, B delivers nothing more on (sid, d). If the profile offers checkpoints: `Checkpoint(B, A, sid, Π, d, k)` ⇒ an earlier `Mark(A, B, sid, Π, d, k)`, and B's first k delivered records equal A's first k sent records.

**Reading.** A stream is complete only when an authenticated end says so. A transport close, a timeout, or an `ERROR` that arrived before authentication never produces `Complete`. TLS says: "If a transport-level close is received prior to a 'close_notify', the receiver cannot know that all the data that was sent has been received" `[source: RFC 9846 §6.1]`. Noise makes truncation "an application responsibility" `[source: Noise rev. 34 §13, §14]`. Checkpoints let a long session commit completeness-dependent work in batches (SG-12(d)) without waiting for the session to end. The end record is the last checkpoint `[reasoned]`.

**Holds under.** AM-1, and AM-3 for sessions between honest endpoints.

**Draft.2.** Fails. A cut at a record boundary decodes as a valid stream (RS-12(2)) `[source: review RS-12; computed: attacks.py §7 re-run]`.

**Canonical mutant.** M5: the end record is unauthenticated, or a transport close is accepted as the end.

### SG-6. Session uniqueness: no cross-session replay or splicing

**Property.**
- (a) If two `Accept` events of honest endpoints carry the same sid, they belong to the two partner runs of one session: one initiator run and one responder run.
- (b) With SG-3, a record sent in sid is delivered only in sid.
- (c) No honest endpoint accepts a negotiation assembled from messages of two different runs. This follows from SG-1, because Π.τ is agreed and the agreement is injective.

**Reading.** Replaying a whole recorded session, or any of its messages, to an honest endpoint starts a new run with a new sid. That run cannot complete without the original peer taking part live. This is TLS's "uniqueness of the session keys": "Any two distinct handshakes should produce distinct, unrelated session keys" `[source: RFC 9846 App. F.1]`. It requires a fresh contribution from both sides (AP-7).

**Not covered.** A sender that itself sends the same content in two sessions, for example after a retry, gets both copies delivered. That is not a replay. TLS states that this class "cannot be prevented at the TLS layer and MUST be dealt with by any application" `[source: RFC 9846 §8]`. Idempotence of operations belongs to the coordinator and transaction layer (L-S6).

**Holds under.** AM-1, and AM-3 for sessions between honest endpoints.

**Draft.2.** Fails. Nonces are only "SHOULD be random", and nothing after the handshake is bound to the session (RS-1, RS-2) `[source: SPEC.md §8.1; review RS-2]`.

**Canonical mutants.** M6a: the session key or sid omits the responder's fresh contribution. M6b: it omits the initiator's.

### SG-7. Direction and role separation (no reflection)

**Property.**
- (a) `Deliver(B, A, sid, Π, d, i, m)` ⇒ d ≠ dir(B→A). No record that B sent is ever delivered back to B. This holds even when A and B share a key, and even when they have the same identity, as when an engine talks to itself (the "Selfie" rerouting, `[source: RFC 9846 App. F.8]`).
- (b) Roles and stream kinds are local. `Accept(A, B, ρ, Π, sid)` implies that Π.id records ρ for A and ρ̄ for B. A never delivers session records from a stream that did not complete a session handshake with A. A never accepts a stored-stream protection as a session protection, nor the reverse.
- (c) An authenticator produced by an honest endpoint in role ρ is never accepted as one produced in role ρ̄.

**Reading.** Echoing an endpoint's own messages back to it gains nothing. Declaring "this is a file" does not strip the handshake. TLS keeps the two directions apart with separate sequence numbers and with nonces built from "either the static client_write_iv or server_write_iv (depending on the role)" `[source: RFC 9846 §5.3]`.

**Holds under.** AM-1, AM-3.

**Draft.2.** Fails. `SELECT_I` is byte-identical to `SELECT_R`, so echoing it passes the responder's check (RS-2). A peer stream declaring `role=file` is accepted with no `SELECT` (RS-3) `[source: review RS-2, RS-3; computed: attacks.py §4, §5 re-run]`.

**Canonical mutants.** M7a: one key for both directions and no role label (RS-2). M7b: the stream kind is taken from the received bytes (RS-3).

### SG-8. Algorithm agility with authenticated negotiation (D-formal-28 refinement 3)

The owner's words are: "Cryptographic algorithm agility must include authenticated negotiation and downgrade protection." `[source: architecture/decisions/D-formal-28-evolvable-codes.md]`

**Property.**
- (a) **Negotiated and agreed.** Π.alg is part of Π, so SG-1 and SG-2 apply to it. `Accept(A, B, ρ, Π, sid)` ⇒ Π.alg is the algorithm selection from the honest offers, under the condition in (e).
- (b) **Key-to-algorithm binding.** Every key is used under exactly one profile, one algorithm and one purpose. A receiver never verifies under an algorithm other than the one bound to the key. COSE recommends "that keys be restricted to a single algorithm" `[source: RFC 9052 §12]`. Noise requires that a protocol name "uniquely identify the combination of handshake pattern and crypto functions for every key it's used with" `[source: Noise rev. 34 §14]`.
- (c) **Identifiers are authenticated.** Changing the algorithm identifier of a protected record, stored stream or attestation makes verification fail. Where COSE lets an application leave the algorithm implicit, it asks that "the receipt of an explicit algorithm identifier … will lead to the message being rejected", so that the algorithm is never ambiguous `[source: RFC 9052 App. A]`. HPKE leaves downgrade prevention to the application: "it may be possible for an intermediary to force the two parties to use suboptimal algorithms" `[source: RFC 9180 §9.7.2]`.
- (d) **Unknown identifiers.** An unknown profile or algorithm identifier in a received offer never matches and never fails the handshake. In TLS, "the responding side must ignore unknown values", and GREASE keeps that working for cipher suites, signature algorithms and versions `[source: RFC 8701 §1, §3]`. Content protected under an algorithm the receiver does not implement is a critical unknown. It is refused: never delivered, and no dependent operation commits (D-formal-28 refinement 2, SG-12).
- (e) **Weakest link.** A's guarantees hold whenever every algorithm in A's own offer is unbroken at the time of the session. Algorithms that only the peer offers cannot hurt A, because by SG-2(b) A accepts only algorithms from its own offer `[reasoned]`. Conversely, offering an algorithm that the attacker can break at session time exposes the offerer's sessions. QUIC's version negotiation says the same: it "will have the security of the weakest common version" `[source: RFC 9368 §9]`. An algorithm is therefore deprecated by removing it from offers. By SG-2(b) that takes effect immediately, with no coordination.

**Holds under.** AM-1. Also AM-1 extended with a "broken algorithm" capability, under which the attacker can forge for one chosen algorithm (§7.2).

**Draft.2.** Not applicable. It has one algorithm (HMAC-SHA-256), no algorithm negotiation and no key establishment (SPEC §8.4, X-O1).

**Canonical mutants.** M8a: the algorithm lists are outside the authenticated transcript. M8b: the algorithm identifier in protected content is not authenticated. M8c: one key is used under two algorithms.

### SG-9. Retry-after-failure downgrade resistance

**Property.** Let ch be a retry chain of honest initiator A toward intended peer B, with attempts k = 1, 2, …. Let O^full_A be A's full offer, the one its policy permits, used in attempt 1. Then `Accept(A, B, I, Π, sid_k)` in any attempt k ⇒ Π = Sel(O^full_A, O_B^k), where O_B^k is B's honest offer in that attempt. Likewise `Accept(B, A, R, Π, sid_k)` ⇒ Π = Sel(O^full_A, O_B^k).

**Reading.** A failure, whether an injected `ERROR`, a reset or a timeout, can end an attempt. It can never lead to a session with less than the first attempt would have produced against the same responder. There are two known ways to meet this:
- Never reduce an offer. Draft.3 makes unknown offer entries non-matching instead of fatal (RS-4 fix (a)), which removes the reason to reduce.
- Let a reduced attempt carry an authenticated indication of the original offer, and have the responder refuse if Sel would differ.

The precedents for the second way are these. TLS_FALLBACK_SCSV, which exists because "active attackers could exploit the downgrade strategy" `[source: RFC 7507 §1]`. QUIC's check that "the client would have selected the same version" `[source: RFC 9368 §4]`. TLS 1.3, which replaces the first `ClientHello` with its hash in the transcript after a `HelloRetryRequest` `[source: RFC 9846 §4.1]`.

**Holds under.** AM-1.

**Draft.2.** Fails. `ERROR` is unauthenticated, and the closed version joint pushes implementers toward reduced retries (RS-4) `[source: review RS-4; computed: attacks.py §10 re-run]`.

**Canonical mutant.** M9: the initiator retries with a reduced offer after an unauthenticated `ERROR`, with no binding to the original offer.

### SG-10. Stored streams

A stored stream's context is ctx = (W, Aud, ssid, e, Π_s, purpose):
- W is the writer's identity;
- Aud is the intended audience: a set of reader identities, or a class of readers certified by the trust root;
- ssid is a stream identifier, unique for W;
- e is the epoch of W's key (§11, OQ-1, asks whether calibration epochs belong here too);
- Π_s is the contract versions, capabilities and algorithms the stream uses;
- purpose separates stored-stream protection from session protection and from attestations.

**Property.**
- (a) **Origin and integrity.** If W is honest when it writes, `Read(Rd, W, ctx, i, m)` ⇒ an earlier `Write(W, ctx, i, m)`.
- (b) **Order, and no splicing across streams.** For each reading, the records Rd accepts from ctx form a prefix of what W wrote for ctx, in order. Records of one stream are never accepted as part of another stream, because ctx is an argument of both events.
- (c) **Completeness.** `ReadComplete(Rd, W, ctx, n)` ⇒ an earlier `Seal(W, ctx, n)`, and the records Rd read equal the n records written.
- (d) **Context binding.** Rd accepts only if ctx matches what Rd expects in every component it checks. In particular Rd ∈ ctx.Aud, ctx.Π_s is acceptable under Pol_Rd, and ctx.purpose is "stored stream". With (a), a stream written for X cannot be presented to Y as written for Y. A stream of epoch e cannot be presented as one of epoch e′. A stored stream cannot pass as a session stream, nor the reverse (SG-7(b)).
- (e) **Freshness: a limit and an optional stateful guarantee.**
  - **Limit L-S2.** Without reader state, no profile can stop a stored stream being accepted more than once, or stop an older stream of the same writer being presented in place of a newer one (rollback).
  - **Optional SG-10e(i), at most once.** If Rd keeps a record of every accepted (W, ssid) for the stream's validity window, Rd accepts each stream at most once per state instance. TLS asks the same of 0-RTT: "at most once per server instance", by "locally recording data from recently received ClientHellos" `[source: RFC 9846 §8]`.
  - **Optional SG-10e(ii), no rollback.** If W numbers its streams to an audience monotonically and Rd keeps the highest number it has accepted, Rd never accepts an older stream.
  - **What "accepts" means in (i) and (ii).** Rd accepts a record when it emits `Read` for it (§3), including records released at a checkpoint before the seal. So (i) is: Rd emits `Read(Rd, W, ctx, i, ·)` at most once for each (W, ssid, i), and `ReadComplete` at most once for each (W, ssid), per state instance. (ii) is: after Rd has released any record of W's stream numbered k, it releases no record of a stream of W numbered below k. State recorded only at the seal does not give either property: a prefix cut after a checkpoint can be presented again and again (clarification added after the Profile R review of 2026-12-02).
  - **Recency.** "Written within the last t" also needs a clock both sides trust, and it is a claim about the writer's clock (A-5).
- (f) **Recordings.** Session protection uses keys both peers hold, so either peer could have produced any record, and a third party can verify nothing. A recorded session gives origin guarantees only as a stored stream whose writer is the recorder. HPKE notes the same effect for its authenticated mode: key-compromise impersonation "enables repudiability" `[source: RFC 9180 §9.1.1]`.

**Holds under.** (a) to (d): AM-1, AM-2 (relays and storage are part of the network for stored streams), and AM-3 for honest W. Under AM-4a, (a) holds only for streams whose existence before t_c is established independently (L-S3).

**Precedent.** COSE authenticates "externally supplied data" that is not carried in the object, and warns that its encoding must be unambiguous, ordered and identical on both sides. Its example: "An intermediate node could insert or remove an option, changing how the relative numbering is done" `[source: RFC 9052 §4.3]`. That is the same hazard as `eca.xf`'s positional `DEFS` numbering (RS-12) `[reasoned]`.

**Draft.2.** Fails. File streams have no protection, no seal and no context (RS-12, RS-15).

**Canonical mutants.** M10a: Aud is not authenticated (redirection). M10b: ssid is not bound per record (splicing across streams). M10c: no seal (truncation).

### SG-11. Relays: per-hop guarantees and end-to-end attestations

**Property.**
- (a) **Transport relays** are part of AM-1. Every session guarantee holds end to end through them.
- (b) **Relays that are `eca.xf` endpoints, pass-through or converting, give per-hop guarantees only.** SG-1 to SG-9 hold on each hop separately, between that hop's two endpoints. Nothing in the session guarantees tells the downstream endpoint what the relay received upstream, which versions it negotiated upstream (RS-12(4)), or whether it received everything. A relay MUST NOT send an end downstream for forwarded content unless it received an authenticated end for that content upstream. Otherwise it MUST signal the stream as incomplete. A relay that sends an end it never received can make a truncated stream look complete `[reasoned]`.
- (c) **End-to-end value attestation.** For an honest origin O: `AcceptAttested(C, O, t, c)` ⇒ an earlier `Attest(O, t, c)`. Here t is the value's integrity tag, over `REPR`, `DATA`, `BOUND` and `PROV` (RC-9). c is the attestation context: O's identity; the kind of statement (produced, verified with its verdict, converted); the contract version and encoding under which t was computed; and the tags of the value's inputs. C has checked that t is the tag of the value it holds. Any number of pass-through hops, honest or compromised, then cannot change what C attributes to O.
- (d) **Attribution.** C attributes to O only elements that O's attestation covers. An element it does not cover is attributed to the last hop that authenticated it, never to O. Examples are an ignorable child excluded from t, and a `NOTE`. This keeps D-formal-28 refinement 1 (opaque forwarding) safe.
- (e) **Converting relays.** A relay X that changes a value produces a new tag t′ ≠ t, and O's attestation cannot verify on t′. The most C can get is a chain: "O attested t", and "X attested t′ with context naming t as its input, origin = conversion". That tells C that X claims t′ derives from t. It does not tell C that the conversion is correct. Cryptographically this is trusting X for the conversion. The exceptions are when C recomputes t′ from the original value (a deterministic conversion whose input is available) or an independent verifier attests t′ (`eca.verifier` independence). No mechanism can make O's attestation cover a value O never saw `[reasoned]`.
- (f) **Positive-only reliance.** A hop can always drop a separate record, including a negative attestation or a revocation. A decision that requires an attestation is therefore taken only on a present, verified, positive attestation bound to t. The absence of a negative attestation is never evidence of anything. Negative verdicts that do travel are must-understand and bound to t (RS-9). This matches SPEC §6.5, where a coordinator that requires lineage treats a value without `INPUTS` as "unverifiable lineage" `[source: SPEC.md §6.5]` `[reasoned]`.

**Holds under.** (a): AM-1. (b): AM-1 per hop, and nothing beyond the hop under AM-2. (c), (d) and (f): AM-1 and AM-2, for honest O. (e) is a statement of what cannot be had.

**Draft.2.** Fails. `VERIFIED` is safe-to-ignore and bound to nothing (RS-9). Rule 5.3 keeps a sibling `PROV`'s attestations across a conversion (RS-10). `DIGEST` is unkeyed and excludes `BOUND` and `PROV`, so `PROV` definitions were swapped undetected (RS-12(3)) `[source: review RS-9, RS-10, RS-12; computed: attacks.py §3, §7 re-run]`.

**Canonical mutants.** M11a: the attestation is not bound to t, so it moves between values. M11b: the attestation covers `DIGEST` only, so `BOUND` and `PROV` can be swapped. M11c: the consumer attributes uncovered children to O. M11d: a relay sends an end it did not receive.

### SG-12. Behaviour on failure, and commit discipline (D-formal-28 refinement 2)

The owner's words are: "Unknown critical elements must prevent dependent operations from committing." `[source: D-formal-28]`

**Property.**
- (a) **Authenticated inputs only.** `Commit(B, op, deps)` ⇒ every x ∈ deps(op) is local to B, or was delivered (SG-3), read (SG-10(a)) or accepted as attested (SG-11(c)) before the commit, as op's declaration requires.
- (b) **Refused content never commits.** `Refuse(B, x)` ⇒ no `Commit(B, op, deps)` with x ∈ deps⁺(op), at any time. The exception is x received again and accepted anew, which is a new event. Refusal covers unknown critical elements (D-formal-28 refinement 2), failed checks, decode errors, content invalid under Π (SG-2(c)) and content under an unimplemented algorithm (SG-8(d)).
- (c) **Scope.** `Refuse(B, x)` does not by itself disable the commit of any op with x ∉ deps⁺(op). Dependents stop; the system does not. This follows D-formal-28's consequences and D-formal-32 (3), "without imposing a system-wide interruption" `[source: D-formal-28; architecture/decisions/D-formal-32-control-codes-243-246.md]`. It is checked as a reachability property (§7.3).
- (d) **Completeness-dependent operations.** If op's declaration makes it depend on the completeness of (sid, d), then `Commit(B, op, ·)` ⇒ an earlier `Complete(B, ·, sid, ·, d, ·)`. If it depends on a checkpoint k, the commit needs an earlier `Checkpoint` at k or later.
- (e) **Before the authenticated end.** A receiver MAY parse, buffer, compute provisionally and forward delivered records, as a pass-through relay does. It MUST NOT commit completeness-dependent operations. It MUST be able to discard provisional results if the stream ends without `Complete`.
- (f) **Before `Accept`.** A receiver MAY parse what it receives and compute the selection. Because of anything received, it MUST NOT deliver, commit, change persistent state or policy, or reduce later offers (SG-9). An `ERROR` received before authentication MAY end the attempt. Its code is advisory, since it may be forged.
- (g) **After an authentication failure.** The receiver fails closed. The session is aborted, and no later record is delivered (this follows from SG-4). Records delivered earlier stay authenticated. The stream is incomplete, so (d) applies.
- (h) **Responder's early sending.** A responder that sends before it has accepted the initiator is sending to an unauthenticated peer `[source: RFC 9846 §4.5.3]`. It MUST send nothing then that it would not send to any party.

**Reading.** Nothing that matters happens on unauthenticated or refused content. Whether a given operation is completeness-dependent, and what its dependency set is, is declared by the operation's contract. The coordinator commits (`architecture/spec/coordinator-protocol.md §1`), so the declarations come from the D-formal-28 dependency-scope work with wp1 and ref-impl (§11, OQ-2). Later records can qualify earlier ones. Examples are a 246 control code that suspends a calibration epoch (D-formal-32) and a must-understand commit-state record (RC-23). Any operation whose correctness depends on "nothing later qualifies this" is completeness-dependent `[reasoned]`.

**Holds under.** All models. (a), (c), (d), (f), (g) and (h) are local, and (b) is local given that B refuses correctly.

**Draft.2.** Partial. SPEC §8.3 step 5 forbids acting on values before `SELECT` is checked, but the check guarantees nothing after the handshake (RS-1). No commit rule exists.

**Canonical mutants.** M12a: a commit on content that has not been authenticated. M12b: a completeness-dependent commit before the end. M12c: a commit whose deps⁺ contains a refused value. M12d (scope): a refusal blocks an independent commit.

### SG-13. Confidentiality (optional, declared, separate)

**Property.**
- (a) **Payload secrecy.** Under a profile that claims it, for a session between honest A and B, the attacker learns no record content beyond length and timing. Symbolically: for a fresh secret s placed in a record, the attacker never derives s. This is ProVerif's `query attacker(M)` reachability form `[source: ProVerif manual 2.05 §3.2.1]`.
- (b) **Forward secrecy (optional).** (a) continues to hold, after a later compromise of long-term keys (AM-4a), for sessions that ended before it. This needs an ephemeral key exchange and erasure. TLS 1.3 does not have it with a PSK in `psk_ke` mode `[source: RFC 9846 App. F.1]`.
- (c) **Stored streams.** Confidentiality to the audience by HPKE is "not forward secret with respect to recipient compromise in any mode" `[source: RFC 9180 §9.7.4]`.
- (d) **Independence.** No other guarantee relies on confidentiality, and an integrity-only profile is admissible. If `eca.req`'s `confidentiality` requires secrecy on a link, negotiation fails rather than proceeding without it: a floor on Π.cap `[reasoned; source: architecture/contracts/requirement/SPEC.md §2.8]`.

**Holds under.** (a): AM-1, and AM-2 for transport relays only. An `eca.xf` relay sees plaintext by construction. (b): AM-4a.

**Canonical mutants.** M13a: the payload is sent unencrypted. M13b (forward secrecy): the session key derives from long-term keys only.

### 4.14 Summary

| Guarantee | Session profiles | Stored-stream profiles | Value-attestation profiles |
|---|---|---|---|
| SG-1 Handshake agreement | mandatory | — | — |
| SG-2 Downgrade resistance, local policy | mandatory | (b), (c) mandatory, on Π_s | — |
| SG-3 Record origin and integrity under Π | mandatory | see SG-10(a) | — |
| SG-4 In order, exactly once | mandatory | see SG-10(b) | — |
| SG-5 Completeness | mandatory; checkpoints optional | see SG-10(c) | — |
| SG-6 Session uniqueness | mandatory | — | — |
| SG-7 Direction and role separation | mandatory | (b) mandatory | — |
| SG-8 Algorithm agility | mandatory | mandatory | mandatory |
| SG-9 Retry downgrade resistance | mandatory | — | — |
| SG-10 Stored streams | — | (a)–(d), (f) mandatory; (e) stateful parts optional | — |
| SG-11 Relays and attestations | (a), (b) mandatory | — | (c), (d), (f) mandatory |
| SG-12 Failure and commit discipline | mandatory | mandatory | mandatory |
| SG-13 Confidentiality | optional | optional | — |

## 5. What survives compromise

| | AM-3 corrupt peer or relay | AM-4a long-term key revealed after the session (PSK only) | AM-4a (ephemeral key exchange with signatures) | AM-4b session secrets revealed | A's own key revealed (KCI) |
|---|---|---|---|---|---|
| SG-1, SG-2(a), SG-6, SG-7 | for sessions between honest endpoints | past sessions: hold, since their events already happened; new sessions: none | past: hold; new: none with the compromised party | that session: none from then on | PSK: the attacker can impersonate to A every peer that shares a revealed PSK with A. Signatures: hold `[source: RFC 9846 App. F.1, KCI]` |
| SG-2(b), (c), SG-12 | hold (local) | hold | hold | hold | hold |
| SG-3, SG-4, SG-5 for a running session | for honest pairs | lost if session keys derive from the PSK and public values | hold, because the session keys come from ephemeral secrets that are erased | lost: TLS "does not provide security for data … after a traffic secret … is compromised" `[source: RFC 9846 App. F.2]` | as KCI |
| SG-10(a) stored-stream origin | for honest W | MAC-based: forgeable | Signature-based: forgeable for any claimed epoch ≤ t_c unless existence before t_c is shown independently (L-S3) | — | — |
| SG-11(c) attestations | hold for honest O | as SG-10(a) | as SG-10(a) | — | — |
| SG-13(a) | for honest pairs | lost for past sessions | holds for past sessions (SG-13(b)) | that session: lost | — |

Cells about PSK and ephemeral variants restate RFC 9846 App. F.1 and F.2 for this setting `[reasoned]`. Neither TLS nor these guarantees give post-compromise security `[source: RFC 9846 App. F.1.5]`.

The KCI column is about impersonating *another* party to A. A session of A with itself is excepted: whoever holds A's key can be A to A `[reasoned]`. A query that includes self-sessions fails for that reason (Profile T's TLS model, `profile-transport.md` §11; added 2026-12-02).

## 6. Limits

No profile can provide the following. Each is a statement of impossibility under the models above, not a deferral.

| # | Limit | Why |
|---|---|---|
| L-S1 | Detecting a peer that understates its capabilities | Its offer is its own claim (L9) `[source: limits register L9]` |
| L-S2 | Freshness of a stored stream for a stateless reader: no at-most-once, no rollback detection, no recency without a trusted clock | The reader contributes nothing to the stream. TLS 0-RTT has the same limit and needs "potentially undue amounts of state" `[source: RFC 9846 App. F.1.3, §8]` |
| L-S3 | Origin of a stored stream after the writer's key is compromised, without an independent record of when it existed | The attacker can sign any backdated context `[reasoned]` |
| L-S4 | Availability | The attacker can drop everything |
| L-S5 | Hiding lengths and timing, unless the profile pads and the claim is stated | `[source: RFC 9846 App. F.3; RFC 9180 §9.7.6]` |
| L-S6 | Suppressing duplicates the sender itself sends across sessions | Not a replay. Idempotence belongs to the application `[source: RFC 9846 §8]` |
| L-S7 | End-to-end assurance that a converting relay converted correctly, from cryptography alone | SG-11(e) |
| L-S8 | Any identity guarantee after compromise of the owner trust root | Every certification flows from it |
| L-S9 | Third-party-verifiable origin from session protection | MAC keys are shared by both peers (SG-10(f)) |
| L-S10 | Downgrade resistance when an endpoint offers an algorithm the attacker can break at session time | SG-8(e); `[source: RFC 9368 §9]` |
| L-S11 | Evidence that something was *not* sent, through relays the consumer does not trust | A hop can drop any record (SG-11(f)) |

## 7. What "demonstrably satisfies" means

A profile **demonstrably satisfies** a guarantee when its evidence package contains every item E-1 to E-7 for that guarantee, and an independent party has re-run E-2 to E-5 and passed them (E-7).

### 7.1 The evidence package

- **E-1, profile text.** The exact mechanism and wire format. The cryptographic constructions it uses, each cited (AP-1). Its key types and holder sets (§1.4). The guarantees it claims, each with the attacker models of §2. Every assumption, bound and usage limit.
- **E-2, symbolic model.** A model of the profile composed with `eca.xf`'s negotiation, against at least AM-1 and AM-3, plus AM-2 and AM-4 for the guarantees whose rows in §4 name them. Each claimed guarantee appears as a query. The events of §3 are emitted at exactly the points §3 defines.
  - The preferred tools are ProVerif or Tamarin, which handle unboundedly many sessions.
  - A bounded model checked by TLC is admissible only if it is labelled **bounded symbolic check**. It states its bounds: principals, sessions, records, retries and term depth. It meets at least the scope in §7.2. It claims nothing beyond its bounds.
  - In a bounded model, attacker knowledge is an explicit set of terms. It is closed under the constructors and destructors of §2, AM-1, up to the stated depth.
- **E-3, non-vacuity.** Every claimed guarantee has two things. (i) A reachability check showing that its premise happens in an honest run: an honest `Accept`, `Deliver`, `Complete`, `ReadComplete`, `AcceptAttested` and `Commit` are reachable. (ii) At least its canonical mutant from §4, with the checker producing a counterexample trace. ProVerif's manual warns that a correspondence can hold because its event "is unreachable", and that "writing code with unreachable points is a common source of errors" `[source: ProVerif manual 2.05, end of ch. 2; §4.3.1]`. A guarantee with no caught mutant is not demonstrated.
- **E-4, faithfulness.** A written mapping from each model message to the wire format, and from each model event to code. Every simplification is listed with the reason it does not hide an attack. Examples: a free-constructor pairing in place of the canonical TLV encoding, or an abstract Diffie-Hellman group.
- **E-5, conformance vectors** (§7.4), passed by the reference implementation.
- **E-6, computational basis.** The standard construction's own analysis, cited, for each primitive and each standard composition used (A-1). Where the profile composes standard constructions in a way they did not analyse, the symbolic model of E-2 covers the composition. Its computational security is then stated as `[reasoned]`, not claimed as proved.
- **E-7, independent verification.** A party that did not write the profile re-runs E-2 to E-5. An independent implementation written from E-1 alone passes E-5. Only then are the findings the profile answers marked mitigated (D24; the owner, 2026-11-30: "Independently verify the resulting implementations before marking findings mitigated" `[source: D-formal-28, consequences]`).

### 7.2 Minimum model scope

A bounded check smaller than this cannot exhibit the guarantee's canonical attack `[reasoned]`.

| Guarantee | Minimum scope |
|---|---|
| SG-1, SG-2 | Two honest principals, each able to take both roles, plus the attacker with its own credentials (AM-3). At least two sessions. Offers with at least two versions of one contract and at least two algorithms |
| SG-3, SG-4 | At least three records in each direction: two show reordering and replay, three show deletion in the middle. Both directions |
| SG-5 | At least two records and an end. A transport close that the attacker can trigger |
| SG-6 | Two sessions between the same pair under the same long-term keys, one completed before the other starts |
| SG-7 | A principal in session with itself (the same identity in both roles). For PSK profiles, also two principals sharing the key |
| SG-8 | At least two suites, one marked broken: the attacker has a forging destructor for its MAC or signature, or knows its keys. Offers both with and without the broken suite |
| SG-9 | A retry chain of length at least two, with an attacker-injectable failure |
| SG-10 | Two streams from one writer, two audiences, two epochs, at least two records and a seal |
| SG-11 | Two hops, one relay compromised, one converting relay, two values |
| SG-12 | One operation that depends on a refused value, one independent operation, one completeness-dependent operation |
| SG-13 | A fresh secret in a record. For forward secrecy, `Reveal` of long-term keys after the session ends |

### 7.3 Canonical mutants

| Mutant | Weakening | Expected counterexample | Draft.2 finding it reproduces |
|---|---|---|---|
| M1a | Transcript covers the `HELLO`s only | An injected ignorable child in `SELECT` or `CHOICE` is accepted on one side only | RS-14 |
| M1b | Identities not bound | A accepts with B while B ran with C | — |
| M2a | Offers outside the authenticator | A version is stripped, and both accept a lower Π | RS-1 with RS-14 |
| M2b | No recomputation of Sel | A hostile choice is accepted | — |
| M3 | No per-record authentication | A modified `VALUE` or swapped `DEFS` is delivered | RS-1, RS-12(1) |
| M4a, M4b | Sequence not authenticated; gaps accepted | Replay, reordering, deletion in the middle | RS-1 |
| M5 | End unauthenticated, or transport close as end | `Complete` on a truncated stream | RS-12(2) |
| M6a, M6b | sid omits one side's fresh value | A replayed session completes | RS-2 (nonce only SHOULD) |
| M7a | One key, no role label | Reflection accepted | RS-2 |
| M7b | Stream kind from bytes | Session delivered with no handshake | RS-3 |
| M8a–c | Algorithms unauthenticated; identifier unauthenticated; key reused across algorithms | Downgrade to the broken suite | — (draft.2 has one algorithm) |
| M9 | Reduced retry after unauthenticated `ERROR` | A retry accepts a lower Π | RS-4 |
| M10a–c | Audience, stream id or seal not authenticated | Redirection, splicing, truncation | RS-12, RS-15 |
| M11a–d | Attestation unbound, `DIGEST`-only, over-attributed; relay invents an end | A moved or forged attestation is accepted; truncation laundered | RS-9, RS-10, RS-12(3) |
| M12a–d | Commit gating removed, or over-broad refusal | A commit on unauthenticated, incomplete or refused input; an independent commit blocked | — |
| M13a, b | Plaintext payload; static-only key | The attacker derives the secret | — |

A profile adds mutants specific to its mechanism, such as a missing exporter context or a wrong HKDF label. Where a draft.2 attack exists, it is replayed as a negative vector.

### 7.4 Conformance vectors

- **Positive.** Complete sessions and stored streams with fixed test keys and fixed randomness. Every derived key, tag and record is byte-exact. Where the profile uses a standard construction that publishes test vectors, the profile's vectors include a check against them, for example RFC 5869 App. A for HKDF and RFC 9180 App. A for HPKE `[source: RFC 5869 App. A; RFC 9180 App. A, headings checked]`.
- **Negative.** One vector per mutant whose attack can be written as bytes: a replayed, reordered or deleted record; a truncated stream; a reflected authenticator; a stripped offer entry; an injected ignorable handshake child; a substituted algorithm identifier; a wrong audience; a moved attestation. Each gives the expected refusal, the record at which it happens, the error code, and the fact that no `Deliver` or `Commit` follows.
- **Behavioural.** For properties that bytes alone cannot show, such as retry policy (SG-9) and commit gating (SG-12): a sequence of inputs to the endpoint and the outputs it must produce.

### 7.5 Status of a guarantee for a profile

defined → modelled (E-1, E-2) → checked (every query passes, bounded or unbounded as stated) → non-vacuous (E-3) → vectors (E-5) → independently verified (E-7) → admitted. Admission is part of the `eca.xf` revision that includes the profile, and only the owner adopts a revision. Every guarantee in this document is at **defined**.

## 8. Admissible-profile requirements

A profile is admissible only if it meets every requirement below that applies to its kind, and its evidence package (§7) is complete.

- **AP-1, analysed constructions only.** Build on TLS 1.3 (RFC 9846, which obsoletes RFC 8446 `[source: RFC 9846 header]`), its exporters (RFC 9846 §7.5, RFC 5705) and channel bindings (RFC 9266), the Noise Protocol Framework, HPKE (RFC 9180), COSE (RFC 9052) and HKDF (RFC 5869). Use them only through their defined interfaces: exporter label and context, Noise prologue, HKDF `info`, HPKE `info` and `aad`, COSE `external_aad` and protected headers. No new primitive, and no change to a standard construction's internals.
- **AP-2, declared claims.** The profile states its kind and its guarantees per §4.14, every mandatory one included. It states which optional ones it claims (checkpoints, SG-10(e), SG-13, forward secrecy, KCI resistance) and fills in §5 for itself.
- **AP-3, the whole negotiation is bound.** Π.τ covers every byte of the negotiation (SG-1). It is bound by the profile's authenticated handshake: carried inside the already-authenticated channel and confirmed through a channel binding, or used as a Noise prologue, or bound as HKDF `info`, HPKE `info` or COSE `external_aad`. Noise warns that negotiation not included in the prologue invites rollback `[source: Noise rev. 34 §14]`.
- **AP-4, identities through the trust root.** Peer identities are verified against the owner trust root, or against keys pinned by owner configuration, and map to engine `id`s. Unauthenticated modes are not admissible. TLS 1.3 says raw public keys or unvalidated certificates are "vulnerable to man-in-the-middle attacks" when used alone `[source: RFC 9846 App. C.5]`, and that misbinding is possible without a useful identity `[source: RFC 9846 App. F.9]`.
- **AP-5, key holder sets.** Per-engine origin (SG-3) needs per-engine or pairwise keys. Group keys may be used only by a profile that claims group-granularity origin and states the rerouting risk `[source: RFC 9846 App. F.8]`.
- **AP-6, key separation.** One key per profile, algorithm, purpose and direction. Keys are derived with distinct labels, for example in HKDF `info`, which "may contain a protocol number, algorithm identifiers, user identities" and prevents "the derivation of the same keying material for different contexts" `[source: RFC 5869 §3.2]`. A static key is never used outside its profile `[source: Noise rev. 34 §14, "Static key reuse"]`.
- **AP-7, fresh contributions.** Both sides contribute at least 128 bits of fresh randomness, or a fresh ephemeral key, per session. sid and the session keys depend on both contributions and on Π.τ.
- **AP-8, per-record sequence binding.** Each direction has a sequence position covered by the authenticator. It never wraps: the profile rekeys or closes before that point, and respects the AEAD usage limits `[source: RFC 9846 §5.3, §5.5; Noise rev. 34 §14, "Incrementing nonces"; RFC 9180 §5.2]`. If records can arrive out of order, the receiver tracks the positions it has seen and rejects repeats `[source: Noise rev. 34 §11.4]`. SG-4 still requires delivery in order.
- **AP-9, authenticated end.** Each direction has an authenticated end carrying the record count, distinct from transport close and from `ERROR`. Checkpoints, if offered, carry the count too. A relay forwards an end only as SG-11(b) allows.
- **AP-10, direction and role separation.** Per-direction keys, or per-direction labels, in every authenticator. Handshake authenticators are role-specific, and the initiator's covers the responder's. TLS derives the server's and the client's `Finished` keys from different base keys, and the client's handshake context runs through the server `Finished` `[source: RFC 9846 §4.5 Table 2, §4.5.3]`.
- **AP-11, local stream kind.** The endpoint decides from configuration whether it runs a session or reads a stored stream, and its role. Bytes that claim otherwise are refused as soon as the claim is decoded (RS-3).
- **AP-12, agility rules.** Every algorithm and parameter is in the offers and in Π.τ. Unknown identifiers never match and never fail. The profile sends GREASE identifiers, so the joint stays exercised `[source: RFC 8701 §1, §3]`. Identifiers inside protected content are authenticated. Deprecation is removal from offers. Each profile has a registry identifier, and each registered algorithm has a status the owner can change.
- **AP-13, retry rules.** A profile either never reduces an offer after a failure, or carries an authenticated indication of the original offer and refuses when Sel would differ (SG-9). Unauthenticated failure signals change no persistent state except a bounded back-off.
- **AP-14, no early data.** `eca.xf` records are not sent as TLS 0-RTT or any comparable replayable early data. TLS "does not provide inherent replay protections for 0-RTT data" `[source: RFC 9846 §8, App. F.5]`.
- **AP-15, channel bindings for authenticated-transport profiles.**
  - The binding uses an exporter with an `eca.xf`-specific label and a context that includes Π.τ. Exporters "computed with different labels and contexts are computationally independent", and the value "MUST be large enough to provide collision resistance" `[source: RFC 9846 App. F.1, §7.5; RFC 5705 §4]`.
  - The generic `tls-exporter` binding gives only the weaker uniqueness, and "MUST NOT" be used for more than one authentication instance per connection `[source: RFC 9266 §2, §4.1]`. One `eca.xf` session per binding is the simplest way to comply.
  - The profile shows that the transport's endpoints are the `eca.xf` endpoints. A terminating proxy in between is an `eca.xf` relay (SG-11(b)), and the binding must fail across it `[reasoned]`.
- **AP-16, bounded work before authentication.** Offers have stated caps: entries per offer, offers per `HELLO`, total `HELLO` size. Selection runs in O(n log n) or better. The profile states the most work an unauthenticated peer can cause (RS-13). This is not a trace property, so it is shown by the cap values and a measurement.
- **AP-17, unambiguous authenticated inputs.** Every authenticated input is an unambiguous encoding, such as canonical `eca.xf` records or length-prefixed fields. Nothing authenticated depends on numbering a relay could change `[source: RFC 9052 §4.3]`. References are checked against the digest of their definition (RS-12).
- **AP-18, stored-stream profiles.** ctx (SG-10) is in the authenticated data. Signatures are used wherever third-party or archival origin is claimed, and MACs only for an audience that holds the key. The stream has a seal with its count, and every record is bound to ssid and its position. The profile states the freshness limit L-S2, and which of SG-10(e)(i) and (ii) it supports and with what state.
- **AP-19, value-attestation profiles.** The attestation signs the integrity tag t together with its context c (SG-11(c)). Its record is must-understand. Negative verdicts are must-understand. The profile states how a converting relay chains attestations (SG-11(e)).
- **AP-20, failure semantics.** The profile follows SG-12 (b), (f) and (g): it fails closed, and treats an `ERROR` before authentication as advisory. Its error reports tell the peer no more than the error code.
- **AP-21, evidence.** The evidence package of §7 is complete and independently verified before the profile is admitted.

## 9. Anticipated profile classes (orientation only)

Each class below would have to be specified and demonstrated as §7 and §8 require. The table separates what the construction provides natively from what the `eca.xf` profile must add.

| Class | Native | `eca.xf` must add |
|---|---|---|
| TLS 1.3 transport, with an exporter channel binding | Handshake agreement and downgrade protection by `Finished`. Record integrity, order and non-replayability, with per-direction sequence numbers. Unique session keys. Exporters `[source: RFC 9846 §4.5.3, §5.3, §7.5, App. F.1, F.2]` | Binding of `eca.xf`'s negotiation (AP-3, AP-15), so that the transport's endpoints are the `eca.xf` endpoints. An `eca.xf` end record (AP-9): `close_notify` protects TLS, but an API may report plain EOF `[source: RFC 9846 §6.1]`. No 0-RTT (AP-14). Identity mapping (AP-4). Retry rules (AP-13) |
| Noise handshake and transport | Handshake hash for channel binding; prologue for negotiation. 64-bit nonces that never wrap. Per-direction cipher states `[source: Noise rev. 34 §6, §11.2, §14]` | The end record ("Session termination" is the application's job, §13). Negotiation as prologue (AP-3). Identity acceptance ("up to the application", §14). Retry rules |
| Record-level protection keyed from an authenticated key exchange | Nothing beyond its parts | Per-direction keys from HKDF with distinct labels (AP-6). Sequence-bound per-record authentication (AP-8). The end record. The whole composition modelled (E-2, E-6) |
| Stored streams: COSE signatures or MACs, HPKE for confidentiality | Authenticated external data and protected headers. `crit` for parameters a reader must understand `[source: RFC 9052 §3.1, §4.3]`. HPKE gives sender authentication in its authenticated modes, with stated KCI and no ordering, loss, replay or downgrade protection beyond in-order use of one context `[source: RFC 9180 §9.1, §9.1.1, §9.7.1–§9.7.3]` | ctx and seal (AP-18). Per-record position. Algorithm agility (AP-12). Stateful freshness, if claimed |
| Value attestations: COSE signature over the integrity tag | Origin and integrity of the signed bytes | Tag t and context c (AP-19). Attribution rules (SG-11(d)) |

## 10. Finding coverage

| Finding | Guarantee that removes it | Status |
|---|---|---|
| RS-1 AUTH covers the handshake only | SG-3, SG-4, SG-5, SG-6 | not mitigated |
| RS-2 Reflection | SG-7(a), (c); SG-1 | not mitigated |
| RS-3 Stripping by `role=file` | SG-7(b), AP-11 | not mitigated |
| RS-4 Retry downgrade | SG-9, AP-13 | not mitigated |
| RS-5 Minor version absent from the wire | SG-1, SG-2: Π.ver includes the minor. The wire layout is draft.3's | not mitigated |
| RS-7 Per-record downgrade | SG-2(c) | not mitigated |
| RS-9 `VERIFIED` unbound and safe-to-ignore | SG-11(c), (f), AP-19 | not mitigated |
| RS-10 Attestations survive a conversion | SG-11(d), (e) | not mitigated |
| RS-12 `DEFS` remap, truncation, unkeyed digest, per-hop negotiation | SG-3, SG-5, SG-11(b), (c), AP-17 | not mitigated |
| RS-13 Quadratic negotiation before authentication | AP-16 (a requirement, not a guarantee) | not mitigated |
| RS-14 Transcript covers the `HELLO`s only | SG-1 (Π.τ), AP-3 | not mitigated |
| RS-15 Recorded streams unchecked | SG-10, SG-2(b) applied to a stream's own offer | not mitigated |
| RS-16 Required contracts bypassed by omission | SG-2(b) | not mitigated |
| RS-6, RS-8, RS-11, RS-17, RS-18 | Format and consistency findings, outside this document (A-2 for RS-11 and RS-18) | not mitigated |

## 11. Open questions

- **OQ-1, epochs.** Should ctx bind only the writer's key epoch, or also the calibration epochs that a value depends on? Binding them would let a D-formal-32 246 invalidation be scoped by stream. That is the D-formal-32 investigation.
- **OQ-2, dependency declarations.** Who declares deps(op) and completeness-dependence (SG-12), and in what format? This is the D-formal-28 dependency-scope work with wp1 and ref-impl, where the coordinator's commit lives.
- **OQ-3, engine attestation key.** `eca.engine` puts `attestation_key` under `advisory`, which is safe-to-ignore. Identity keys should come from the trust root (§1.4). That needs an `eca.engine` change.
- **OQ-4, checkpoints.** Are SG-5 checkpoints needed in draft.3, or are long sessions out of scope for now?
- **OQ-5, group keys.** Is a group-PSK deployment ever wanted? If so, a profile can claim SG-3 at group granularity only.
- **OQ-6, relays and ends.** Should SG-11(b)'s rule on forwarding ends become a normative relay rule in SPEC §5?
- **OQ-7, tooling.** Whether ProVerif or Tamarin can be installed through the package manager here was not established for this document. `apt-cache policy proverif tamarin-prover` printed no entry, and the package index was not refreshed. The modelling step settles this.

## 12. Sources opened for this document

| Source | URL | Sections read |
|---|---|---|
| RFC 9846, TLS 1.3 (July 2026; obsoletes RFC 8446) | https://www.rfc-editor.org/rfc/rfc9846.txt | header; §4.1; §4.2.3; §4.5 (Table 2); §4.5.3; §5.3; §5.5; §6.1; §7.5; §8; App. C.5; App. F.1 (incl. F.1.1, F.1.3, F.1.5); F.2; F.3; F.5; F.7; F.8; F.9 |
| RFC 8446 | https://www.rfc-editor.org/rfc/rfc8446.txt | section numbering only: its App. E is RFC 9846's App. F; §5.3, §6.1, §7.5 and §8 have the same numbers |
| RFC 9266, channel bindings for TLS 1.3 | https://www.rfc-editor.org/rfc/rfc9266.txt | §1, §2, §4, §4.1, §4.2 |
| RFC 5705, TLS exporters | https://www.rfc-editor.org/rfc/rfc5705.txt | §4 |
| RFC 5869, HKDF | https://www.rfc-editor.org/rfc/rfc5869.txt | §2.3 (`info` input), §3.2, App. A heading |
| RFC 9180, HPKE | https://www.rfc-editor.org/rfc/rfc9180.txt | §5.2, §9.1, §9.1.1, §9.7.1–§9.7.6, App. A heading |
| RFC 9052, COSE structures | https://www.rfc-editor.org/rfc/rfc9052.txt | §3 (`crit`, `unprotected`), §4.3, §12, App. A |
| Noise Protocol Framework, revision 34 (2018-07-11) | https://noiseprotocol.org/noise.html (text read from https://raw.githubusercontent.com/noiseprotocol/noise_spec/master/noise.md) | §6, §7.7, §9, §11.2, §11.3, §11.4, §11.5, §13, §14 |
| RFC 7507, TLS fallback SCSV | https://www.rfc-editor.org/rfc/rfc7507.txt | §1 |
| RFC 9368, QUIC compatible version negotiation | https://www.rfc-editor.org/rfc/rfc9368.txt | §4, §9 |
| RFC 8701, GREASE | https://www.rfc-editor.org/rfc/rfc8701.txt | §1; §3 (list of extension points) |
| RFC 3552, security considerations guidelines | https://www.rfc-editor.org/rfc/rfc3552.txt | §3 |
| G. Lowe, "A Hierarchy of Authentication Specifications", CSFW 1997 | https://www.cs.ox.ac.uk/people/gavin.lowe/Security/Papers/authentication.ps (text extracted from the PostScript) | abstract, §1, §2, Definitions 2.1–2.4 |
| ProVerif 2.05 manual (Blanchet, Smyth, Cheval, Sylvestre) | https://bblanche.gitlabpages.inria.fr/proverif/manual.pdf | end of ch. 2, ch. 3 introduction, §3.2.1, §3.2.2, §4.2.5, §4.3.1 |
| Repository: `SPEC.md` (draft.2), `registry.json` | `architecture/contracts/exchange-format/` | SPEC §0–§3, §5, §6.1, §6.5–§6.7, §7, §8, §9, §12, §13 |
| Repository: decisions | `architecture/decisions/` | D-formal-28, D-formal-32, D-formal-33 |
| Repository: sibling contracts and specs | `architecture/contracts/engine-descriptor/SPEC.md`, `architecture/contracts/requirement/SPEC.md`, `architecture/spec/coordinator-protocol.md`, `architecture/limits-register/register.json` | eca.engine §2, §8; eca.req §2.7, §2.8, §2.13; coordinator §1; L9 |
| Review and triage | security review findings RS-1 to RS-18 (workflow scratch, `reviews.txt`); `evidence/reports/2026-11-30-formal-1-review-triage.md` | review RS-1 to RS-18; triage §3, §8 |

`[computed]`: the review's probe script `attacks.py` was re-run on HEAD `bd2b273` with `python3 attacks.py`. Its output matched the review's recorded output line for line, except for the Go-only lines, which that script does not produce. The output is kept with the workflow's scratch files.
