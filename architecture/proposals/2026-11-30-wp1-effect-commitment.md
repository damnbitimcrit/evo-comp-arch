# Proposal: a universal effect-commitment mechanism

> **Scope and sibling.** This file owns everything that crosses the edge of the recoverable domain: effect classes and their order, `effect()`/`release`, the per-effect state machine and record, the output-commit invariant, cross-machine commitment, and the pair's one limits table.
> The domain itself (generations, `begin`/`commit`/`abort`/`revert`, nesting, input log) and the shared glossary and fault model are owned by `2026-11-30-wp1-transactional-framework.md`, cited here as **TX §n**.

- **Date:** 2026-11-30 · **Session:** wp1 (supervisor) · **Authorised by:** D12 (investigation approved) [source: D12] · **Design doc:** export, no revision number
- **Evidence tags and citations:** as in TX's header. A [source] with a line number was opened in this consolidation pass; one naming a paper, or a sibling proposal without a line, is carried from the previous version (whose source check compared each quote with the raw text) and was not re-opened.
- **Consolidated 2026-11-30** with the transactional proposal. Terms: TX §3.1. Fault model and durability levels D0-D2: TX §3.2. Old invariant and class names: TX §3.3.

## 1. Status

Proposal. Owner decision pending. Nothing here is adopted, and nothing here changes a contract, a gate or the build plan. D12 asked for the investigation and for device-level holding to be built as one instance of it; that instance is the `HELD` class at its lowest setting (3.2). Updated for D04 and D10 (3.2, 5, 7, 8).

## 2. Problem

- The doc's treatment of external effects is one sentence: "I/O issued since the checkpoint is held back until the next one, so a rollback never has to un-send a packet." [source: doc:375]
- Owner: "Physical actuators, network transmissions, storage writes and other irreversible operations need different commitment and recovery guarantees; buffering alone cannot solve every case." [source: D12, Decision text; its "Owner's words" field holds only "Investigate a universal commitment mechanism rather than only device-level buffering."]
- What holding alone leaves open: [reasoned]
  - Compensation and revocation have no protocol, and no class exists for an effect a cooperating receiver can discard.
  - "Idempotent" is too weak a licence to act before commit (3.2).
  - Commit is treated as enough for an act that cannot be repeated. A commit says the state is restorable, not that it is right, and detection can lag by more than one interval. [source: silent-corruption proposal 3.6]
  - Nothing crosses machines. A peer is "external" to me and may itself be recoverable. The doc's coordinator protocol says work is "committed" with no stated meaning for effects. [source: doc:140]
  - Classes have no order, so no rule says which may stand in for which, or who may lower one.
- The doc already holds five local effect rules with no common mechanism: "Idempotent remote tasks" [source: doc:390], stages that "can roll back" [source: doc:174], a weight swap that keeps "the previous generation loaded" [source: doc:345], a suspect part that "leaves service reversibly" [source: doc:370], physical noise "logged only when [it reaches] committed state" [source: doc:242].

## 3. Proposal

### 3.1 The boundary

- An **effect** is any operation whose result crosses the edge of a transaction's recoverable domain R(t) (TX §3.1): outward (something outside can observe it or be changed by it) or inward (a value enters). Inward effects are inputs; their rules IN-1 to IN-6 are TX §4.4.
- The boundary belongs to the transaction, not to the machine. Domains nest: a guest epoch inside the supervisor, a machine inside a cluster transaction, a kernel inside a coordinator plan. An effect that leaves an inner domain and stays inside an enclosing transaction that is still open is internal to the outer one. [reasoned; TX T-8 is the single-machine case]
- The supervisor's log and effect records sit outside every guest domain on purpose: they must survive the abort (D0 at least). [reasoned]

### 3.2 Classes: by what recovery is possible

One question sorts every outward effect: *if the transaction that issued it aborts, what makes the outside consistent again?* [reasoned]

| Class | Recovery after abort | May leave | The declarer must supply |
|---|---|---|---|
| `INTERNAL` | Snapshot restore | Never leaves R(t) | Containment: the target is under the same generation and nothing outside R(t) can read it before commit |
| `REPLAYABLE` | None needed | At once | **Repeat-harmless** (naturally idempotent, or keyed and deduplicated by the receiver), **orphan-harmless**, **disclosure-harmless** |
| `COMPENSABLE` | A declared inverse runs | At once, after the inverse is recorded (E-4) | Inverse operation with its parameters or before-image. The inverse is replayable, keyed to the effect id so it is a no-op if the forward act never happened, and still valid after whatever others did to the target meanwhile (or the target is exclusively owned). **Disclosure-harmless** |
| `REVOCABLE` | The receiver discards it | At once, marked tentative | Receiver's promise (3.7), window, confirm and revoke messages |
| `HELD` | None once released, so it waits | After the covering commit, at its assurance level | `assurance` (A0-A3), `max_hold`, `retry` (`RESEND` or `ONCE`) |

**`HELD` parameters.** `assurance`: **A0** committed; **A1** committed and that generation passed the silent-corruption proposal's pre-commit checks; **A2** A1 plus agreement of a redundant run or vote; **A3** A2 plus owner confirmation. `max_hold`: the longest delay that does not change the effect's meaning; if the next commit is further away, the supervisor forces one (3.3). `retry`: what happens if release is interrupted. `RESEND` repeats it, so the receiver may see it twice and never zero times, and the declaration must include tolerance of duplicates. `ONCE` never repeats blind; the effect goes in doubt (3.4). [reasoned]

**Proposed resolution: `DEFERRABLE` and `IRREVERSIBLE` are one class with parameters** (the owner decides, Q9). The previous version had both and said they "share one protocol"; the transactional file had E1 and E3. On the merits: [reasoned]

- Every released effect is irreversible. A sent packet is no more recallable than an actuation, and the owner's sentence lists "network transmissions, storage writes" among "irreversible operations" (D12). `DEFERRABLE` suggested otherwise.
- The two differed in three independent things: how sure the state must be (`assurance`), how long the effect may wait (`max_hold`; the old "barrier" is a `max_hold` shorter than the time to the next commit), and whether an interrupted release may be repeated (`retry`). Two names cannot express the combinations. A payment message needs high assurance and tolerates duplicates by key; a slow valve is `ONCE` and tolerates delay. Each could be handled safely only as `IRREVERSIBLE`, paying for something it does not need: in doubt where a re-send would do, a forced commit where a hold would do.
- The old chain `DEFERRABLE ⊑ IRREVERSIBLE` was already an order on a parameter.
- Cost: no single word flags "cannot be repeated". `retry = ONCE` is that flag, and Edit 3 keeps the plain sentence.

"Irreversible" stays an ordinary word for any released `HELD` effect. The doc's rule is `HELD(A0, RESEND)` with `max_hold` of one interval, for all I/O.

**Resolution of the E2 disagreement.** The transactional file's first E2 was "idempotent: performed at once, may repeat after abort". This file disagreed; the transactional file then added a second condition. The class is now defined once, with three conditions, because each of three traces breaks something idempotency alone allows: [reasoned]

1. *Duplicate.* The effect leaves, the transaction aborts, the re-run issues it again. Idempotency covers this, and only this.
2. *Orphan.* The effect leaves, the transaction aborts, and the re-run takes another path and never issues it; a re-run is not a replay [source: audit:345]. A write of the same data to the same outside block is idempotent, and after the abort the block holds data no committed state produced. The same trace covers an idempotent write to a target others also write: whoever read or overwrote the aborted run's copy before the re-run repeated it saw an orphan. An idempotent effect that harms as an orphan is `COMPENSABLE` if it has an inverse, otherwise `HELD`.
3. *Disclosure.* A hash-named fetch changes nothing outside, but its hash and its moment were computed from uncommitted state that may be secret or faulty. Disclosure cannot be compensated or deduplicated.

So this file's objection stands, and D10 raises its weight: abort and re-run are now the default response to every uncovered fault [source: D10], so traces 2 and 3 are on the common path. One point goes the other way: this file required a key and a deduplicating receiver for every `REPLAYABLE` effect, and a content-addressed read is repeat-harmless without either, hence "naturally idempotent, or keyed". The doc's two examples (a hash-named refetch [source: doc:417], an idempotent remote task [source: doc:390]) are harmless as orphans; disclosure-harmless must be declared per use.

**Other rules.** [reasoned]

- **An effect's class is the highest any of its aspects requires.** Every class that leaves before commit discloses its payload and timing to whoever can observe the channel; a read's block address and a fetch's hash are payload. Not declared disclosure-harmless means not harmless (E-2).
- **Compensation is semantic, not a restore.** A compensating transaction "undoes, from a semantic point of view, any of the actions performed by T_i, but does not necessarily return the database to the state that existed", and "no effort is made to notify or abort transactions that might have seen the results". [source: Garcia-Molina and Salem, "Sagas", SIGMOD 1987, §1] It runs as its own transaction, is logged as compensation, and is never reported as rollback.
- **Delay tolerance is its own attribute.** A heartbeat, watchdog kick or lease renewal is the counterexample to holding: held, its absence is itself an effect (the peer fails over). Such an effect must be `REPLAYABLE`, or be issued by the supervisor from outside R(t); otherwise no class covers it.
- **Nothing in classification reads guest-supplied data.** The class comes from the device path and the owner-signed policy (3.6); the guest controls only the payload. The no-hint variants of D04(b) therefore need no special case. [source: D04]

**Storage writes** take their class from medium and semantics; "disk write" is not one class. [reasoned]

| Write | Class |
|---|---|
| To a volume under the checkpoint's own copy-on-write or journal, not readable from outside before commit (a shared or host-read image fails this) | `INTERNAL` |
| In-place overwrite, volume exclusively owned, before-image saved first | `COMPENSABLE` |
| In-place overwrite otherwise | `HELD`, in an overlay the guest can read back (E-9) |
| Read request | `REPLAYABLE` out, `STABLE` in (TX IN-5). Held under the doc's rule, each read would cost a checkpoint interval |
| Flush | Completes at commit; the commit must include it |
| TRIM, discard, secure erase, write-once media, firmware flash | `HELD`, `ONCE` |

Remus is not a precedent for the third row. It treats disk state as "not externally visible": guest writes "are immediately applied to the primary disk image" and only the copy sent to the backup is "buffered in RAM until the corresponding memory checkpoint has arrived". [source: Remus, NSDI 2008, overview and §2.5] That works because Remus recovers on the other host. A machine that rolls back in place must hold, overlay or keep a before-image for its own writes. [reasoned]

**Exhaustive?** After an abort, either nothing outside changed (`INTERNAL`), the change is acceptable as it stands (`REPLAYABLE`), someone can remove it (the sender: `COMPENSABLE`; the receiver: `REVOCABLE`), or nobody can (`HELD`). Effects no gate sees are outside the taxonomy (section 9). So is what every operation consumes whatever its class: time, energy, quota, media wear; an `INTERNAL` write still wears the medium. [reasoned]

**Ordering.** `x ⊑ y` when an effect truly of class x can be handled by y's protocol without breaking E-1:

`INTERNAL ⊑ HELD` and `{REPLAYABLE, COMPENSABLE, REVOCABLE} ⊑ HELD`; inside `HELD`, lower `assurance` ⊑ higher, and `RESEND ⊑ ONCE`.

- The three middle classes are incomparable: each needs something the others lack (orphan-harmlessness, an inverse, a cooperating receiver). [reasoned]
- `INTERNAL` is **not** below the middle classes. Handled as `COMPENSABLE`, an internal write is undone twice, by the restore and by the inverse; handled as `REVOCABLE`, it has no receiver to make the promise. Its only safe upcast is to `HELD` with read-back. [reasoned]
- Moving up never breaks E-1, but it costs latency, and for an effect that is not delay-tolerant the hold is itself an outside-visible change. An upcast that would exceed `max_hold` is reported under E-5, not applied silently. `max_hold` is not part of the order. `RESEND` handled as `ONCE` gives up delivery at least once for delivery at most once: an interrupted release goes in doubt where it could have been repeated.
- Nothing lowers a class or parameter below its declaration. The fail-closed default is lowered only by the owner-signed policy accepting a declaration (3.6).

### 3.3 `effect()`, `release`, and the forced commit

| Call | Meaning |
|---|---|
| `effect(txn, channel, op, payload) → {status, effect_id, response?}` | Every operation that crosses the edge goes through this call, in the innermost open transaction. `HELD`: queued; the guest gets its completion now, and that completion is internal state. `LEFT`: released early or tentative; any response is logged as a `RESPONSE` input (TX §4.4). `RELEASED`: a forced commit ran, `txn` is closed and the caller continues in its successor. `REFUSED(reason)`: nothing left |
| `release(generation)` | Runs on a top-level commit event (TX T-7). Per channel, in issue order (E-7), each held effect whose assurance is met goes `RELEASING → RELEASED` |

**Forced commit** (was "barrier"). When an effect's `max_hold` is shorter than the time to the next commit, the supervisor stops the issuing vCPU, commits the current top-level transaction so the decision to act is in sealed state, releases what was held before it on that channel, writes the record as `RELEASING`, performs the effect, marks it `RELEASED`, delivers the response inside the successor transaction and commits that one too, so a later abort leaves the act in the past of the restored state. Inside a child the effect is `REFUSED`: a child cannot seal a generation (TX T-8), so it commits up to top level first or does without. `REFUSED` is also returned when no reserve is left after an early commit was tried. [reasoned]

Where the required assurance is more than the commit itself gives (A2, A3), the vCPU stays stopped until it is reached or a bound set by the policy passes; then the effect is `REFUSED` at the issue point. A fault between performing and marking leaves a `ONCE` effect **in doubt**: possibly done outside, not recorded as done. No ordering of the two steps closes that window; it can only be reported, or removed by a device that deduplicates a request id, which is what makes an effect `RESEND`. At A0 a fault not yet detected at the commit is acted on: the pre-commit checks are then the only guard. [reasoned; relation to atomic-commit results unverified]

### 3.4 State machine per effect

```
PROPOSED -> CLASSIFIED
CLASSIFIED -> REFUSED                 forced commit needed inside a child; no reserve
CLASSIFIED -> HELD
    HELD -> DISCARDED                 abort of any enclosing transaction
    HELD -> RELEASING                 final commit, assurance reached
    HELD -> REFUSED                   max_hold passed after commit, assurance not reached
    RELEASING -> RELEASED
    RELEASING -> RELEASING            interrupted, retry = RESEND: sent again
    RELEASING -> IN_DOUBT             interrupted, retry = ONCE
    IN_DOUBT -> RELEASED | RELEASING  device answers "done" | "not done"
    IN_DOUBT -> RELEASED | REFUSED    owner resolution, recorded as such
CLASSIFIED -> RELEASED_EARLY          REPLAYABLE; COMPENSABLE after E-4
    RELEASED_EARLY -> FINAL           final commit
    RELEASED_EARLY -> ORPHANED        abort, REPLAYABLE
    RELEASED_EARLY -> COMPENSATING    abort, COMPENSABLE
    COMPENSATING -> COMPENSATED | COMPENSATION_FAILED
    COMPENSATION_FAILED -> COMPENSATING   retry; then raised to the owner
CLASSIFIED -> RELEASED_TENTATIVE      REVOCABLE
    RELEASED_TENTATIVE -> CONFIRMING  final commit
    CONFIRMING -> CONFIRMED | UNDELIVERED
    RELEASED_TENTATIVE -> REVOKING    abort
    REVOKING -> REVOKED               acknowledged, or the receiver's window passed
PROPOSED | CLASSIFIED -> DISCARDED    supervisor crash: by E-4 nothing left
```

Twenty states [computed]. Terminal: `REFUSED`, `DISCARDED`, `RELEASED`, `FINAL`, `ORPHANED`, `COMPENSATED`, `CONFIRMED`, `UNDELIVERED`, `REVOKED`. "Final commit" is the commit of every enclosing transaction whose domain the effect left. Every state has an exit under supervisor, peer or device failure: [reasoned]

- `CLASSIFIED` records the declared class, the effective class after any upcast, and where the class came from.
- `REFUSED` means the effect did not leave (with reason `OWNER_RESOLVED`, that the owner recorded it so), and the issuer is told through a logged input that is re-injected after an abort like an `UNSOLICITED` one (TX IN-1). From `HELD` after commit (an A2 vote fails, an A3 confirmation never comes) the guest has run on past the issue point, so this is a visible failure, not a rollback.
- `IN_DOUBT` is never retried blind. `COMPENSATION_FAILED` is never dropped; while an effect sits there E-1 is breached for it and it is reported as escaped. Both are reported for as long as they last.
- `CONFIRMING` retries until acknowledged; a receiver that answers "discarded" gets the effect again, as committed, under the same effect id. With an unreachable receiver it ends as `UNDELIVERED` after a bounded retry, reported like any failed send. `REVOKING` with an unreachable receiver ends as `REVOKED` when the published window has passed, by promise (2) of 3.7.
- **Supervisor crash** (F2). The transaction aborts on recovery. `RELEASED_EARLY` and `RELEASED_TENTATIVE` take their abort edges from the record, which must be D1 for that. A compensable effect whose record was written but whose act may not have happened is why the inverse must be a no-op without the forward act.
- **Nested commit is not final.** A child's commit moves its held effects to the parent's queue and its early-release obligations to the parent's record. `FINAL`, `CONFIRMING` and the discarding of an inverse or before-image wait for the final commit. Otherwise a child that commits inside an aborting parent leaves a compensable effect with no inverse.

### 3.5 Invariants

TX T-2, T-4, T-6, T-7, T-8 are assumed and not restated.

- **E-1 Output commit** (the pair's only statement of it). An effect becomes visible outside R(t) only when (a) every transaction it depends on has committed, up to the outermost one whose domain the effect leaves, at the assurance level the effect requires, or (b) its class provides a recovery and the obligation for it is recorded first (E-4). No effect escapes that the machine's recovery guarantees cannot cover. The doc's rule, and the old T-1, are case (a) at A0. The classical statement: "before sending a message (output) to OWP, the system must ensure that the state from which the message is sent will be recovered despite any future failure." [source: Elnozahy et al. survey, §2.3; it names this "the output commit problem" and credits Strom and Yemini 1985] "Any future failure" is bounded here by the durability level of the commit and the obligation (TX §3.2): at D0, guest faults only.
  **What E-1 does not imply** (in each trace E-1 holds and something still escapes): [reasoned]
  1. *Wrong but committed.* A silently corrupted state commits at A0; a held packet computed from it is released. E-1 covers faults detected before the commit at the required level, and nothing later (TX T-6).
  2. *Seen before undone.* A compensable effect is observed, a third party acts on it, the transaction aborts, the inverse runs. The target is restored; the observer is not: case (b) covers state at the target only.
  3. *Leak by request or timing.* An aborted epoch issues an early read or fetch whose address, hash or moment depends on uncommitted state. Nothing is changed outside, yet information left.
  4. *The hold is visible.* Release times follow commit times, and an abort shows as a gap followed by a re-run's outputs. An observer learns that a rollback happened and roughly when.
  5. *The record is lost.* The sender is destroyed (F3) after an early release. A D1 obligation goes with it: a compensable effect stays uncompensated for good. Only held effects and `REVOCABLE` ones (window expiry) remain covered.
  6. *The promise is broken.* A receiver externalizes a tentative effect as final; the sender cannot detect that alone.
  E-1 is therefore a statement about mediated state changes under the declared fault model and honest declarations. It is not an information-flow property.
- **E-2 Fail closed, and monotone.** An effect with no declared class, a malformed or unknown-version declaration, or an untagged path is `HELD` at the policy's highest assurance, `ONCE`, released by a forced commit (3.3). A requirement, hint or proposer can raise a class or parameter and never lower one.
- **E-3 Dependence spreads.** Whoever consumes a tentative effect depends on its transaction. Its own effects are held, or passed on tentative with the dependency attached, until confirm. Speculator states the rule: "a process should never view speculative state unless it is already speculatively dependent upon that state". [source: Nightingale, Chen and Flinn, SOSP 2005, §5.3] Two consequences: a revoke cascades to every dependent, with no bound on how far short of the window; and two domains that each consume the other's tentative effect depend on each other, so neither can commit first. A cycle is resolved by the atomic group commit of 3.7 or by aborting both. [reasoned]
- **E-4 Obligation before release.** The effect record, with its inverse, key or window, is recorded at the durability level the policy names before the effect leaves. This is the authorization proposal's I-6 applied to release. [source: authorization proposal:33]
- **E-5 Bounded hold.** When a held effect's `max_hold` would be exceeded the supervisor commits early if it can; if it cannot (a pending fault, a blocked group commit), it reports the requirement as unmet. It never releases uncommitted. [reasoned; doc:121]
- **E-6 Horizon by class.** A restore behind the release horizon is non-transparent (TX T-6). Effects released as `COMPENSABLE` or `REVOCABLE` are the only ones such a restore can still reach, and only by running their obligations. [reasoned]
- **E-7 Ordered release** (was T-3). Per channel, release order equals issue order across transactions.
- **E-8 Nothing unmediated** (was T-5). An effect that does not pass through `effect()` is outside the framework. A partition with such a device is reported as not covered for that device.
- **E-9 Read your held writes** (was T-9). A read from a channel returns what the guest's own held writes to it would produce, as if released. Without this a guest cannot read back a disk block it has just written. [reasoned]

### 3.6 Who declares, who decides, where release is enforced

- The **declarer** is the device model or engine: its descriptor states the class of each operation. A descriptor is a claim. [source: audit:377] A guest is never a declarer.
- The **owner-signed policy** accepts a declared class or raises it: the authorization proposal's monotone rule (its I-5) on a second lattice. [source: authorization proposal:32]
- The **release gate is the authorization monitor.** The outside world is a protected object; release is a state-changing action. Hazards: "a dependency is uncommitted", "assurance level not reached", "class unknown", "obligation not recorded". Unknown counts as present (its I-4 [source: authorization proposal:31]). Under the enforcement-parity proposal, classification and the commit sequence are enforcement roles: the same artefact in test and production. [source: enforcement-parity proposal 3.1] [reasoned]
- Two points where the proposals must not be misread together. In the fault path a denial there ends in the policy's floor action (its I-9 [source: authorization proposal:36]); a denied release is not a fault: the effect stays held and E-5 bounds the wait. And its decision record's `outcome = COMMITTED` means "the write happened", while in this pair "committed" is a transaction state. I suggest that field say `WRITTEN`; that is a change to the sibling, not made here.

### 3.7 Across machines

- **A peer that cannot cooperate** is the outside world. Hold.
- **A peer that can:** tentative, then confirm. The sender releases the effect marked tentative with its transaction id; on commit it sends confirm, on abort revoke.
- **The receiver's promise** for `REVOCABLE`: (1) nothing that depends on a tentative effect leaves its own domain except as tentative with the dependency; (2) on revoke or window expiry it discards the effect and everything derived from it; (3) it deduplicates by effect id; (4) it answers confirm truthfully, "kept" or "discarded"; (5) it publishes its window, measured on its own clock; (6) a discard takes with it every later effect from the same sender on the same channel, so that a re-send cannot reorder the stream (E-7). The promise is a descriptor claim and is tested like one.
- **Non-blocking.** The receiver may discard a tentative effect any time before it acknowledges confirm. The sender keeps the payload until then and re-sends on "discarded". No participant waits on another to decide. [reasoned]
- **Precedent for revoke.** Time Warp sends an antimessage for each message a rolled-back process had sent; a message and its antimessage "immediately annihilate one another" in the receiver's queue whichever arrives first, and physical output waits for the commitment horizon ("Output can only be physically performed when GVT exceeds the virtual receive time of the message containing the command"). [source: Jefferson, "Virtual Time", ACM TOPLAS 7(3), 1985, §4.2 and §4.3.4] Promise (2) is that discipline; the window and the explicit confirm are additions here. [reasoned]
- **When several peers must all take effect or none,** that is two-phase commit with the coordinator protocol's commit step as coordinator. Its known cost applies: it "is a blocking protocol"; participants that voted yes "will block until a commit or rollback is received". [source: Wikipedia, "Two-phase commit protocol", Disadvantages, raw wikitext; a tertiary source] Here a blocked participant means held effects stay held: latency grows, nothing escapes, and E-5 reports the requirement unmet. The coordinator's decision must be recorded (D1 at least) before the first confirm; if it fails after some confirms went out, the group stays split until it recovers. A participant that has voted yes has no exit of its own: it may neither abort nor release. If the coordinator never recovers, the only exit is its recorded decision read by another party, or an owner-signed resolution. [reasoned]

### 3.8 Record layout

One record per effect, referenced from the transaction record's `effects_ref` (TX §4.1); it is the only place an effect's status is kept. Type, version and length first. [source: doc:145] Every field affects a decision, so every one is must-understand. That is the audit's proposed rule [source: audit:398], not doc text: the doc says a component "skips fields it does not understand". [source: doc:145] No free text.

| Field | Content |
|---|---|
| `hdr` | record type, version, length |
| `effect_id` | domain id, `txn_id`, sequence number. Also the idempotency key |
| `depends_on` | transactions this effect depends on |
| `direction`, `channel`, `op` | outward or inward; device path or peer; operation |
| `class_declared`, `class_effective`, `class_source` | as declared; after upcast; `descriptor`, `requirement`, `policy` or `default` |
| `assurance`, `max_hold`, `retry` | `HELD` parameters: A0-A3; delay tolerance; `RESEND` or `ONCE` |
| `obligation`, `durability` | per class: key; inverse op and before-image reference; revoke window and receiver; none. D0-D2 |
| `payload` | digest and length; the bytes live in the hold queue or input log |
| `state` | u8, one of the twenty states of 3.4, with a timestamp per transition |
| `reason` | u8, set with `REFUSED`, `IN_DOUBT`, `UNDELIVERED`, `COMPENSATION_FAILED`, and with `RELEASED` or `REVOKED` when reached by owner resolution or window expiry: `IN_CHILD`, `NO_RESERVE`, `ASSURANCE_TIMEOUT`, `INTERRUPTED`, `RECEIVER_UNREACHABLE`, `INVERSE_FAILED`, `OWNER_RESOLVED`, `WINDOW_EXPIRED` |

On the wire, a value crossing between engines or machines would carry `commit_status`: `COMMITTED`, `TENTATIVE(transaction, window)` or `REVOKED`. A consumer that doesn't understand `TENTATIVE` must refuse the value, not ignore the field. Only `TENTATIVE` is new against the uncertainty proposal: its `invalid` kind already says "must not be consumed", which is what `REVOKED` means to a consumer, and its `absent` kind is what a consumer sees while a value is still held. [source: uncertainty proposal 3.1, 7] Whether commitment status is a separate field or a qualifier on the bound is for Formal to settle. [reasoned]

## 4. Unification map

| Existing part | Read as an effect |
|---|---|
| "I/O … held back until the next" checkpoint | `HELD(A0, RESEND)`: one row of 3.2, and the default switch position |
| PATCH | Inside the open epoch: `INTERNAL`. Kept past it: `COMPENSABLE` only with the original bytes retained, which is TX's overlay and ledger. Phase 04's patches are permanent writes [source: audit:174] |
| RESTART | `HELD`, `ONCE` for that component: it "loses unsaved state" [source: doc:361]. `INTERNAL` if the component lies wholly inside an open transaction's domain |
| Quarantine | `COMPENSABLE`: the issuer undoes it by readmitting the part [source: doc:370]. No receiver discards anything, so by 3.2's test it is not `REVOCABLE`, though the brief for this proposal called it that. Work refused during the quarantine is not recalled |
| Tier 1 weight swap | `COMPENSABLE`: the inverse restores the weights; decisions the new generation already made were separate effects and are not recalled |
| Contract rollout | Shadow: effects produced and all discarded ("compared but not committed" [source: doc:174]). Later stages: `COMPENSABLE`; released results are not recalled (TX Edit 2) |
| Engine descriptor, requirement contract | Where the class is declared, and where a program may raise it |
| Exchange format | `commit_status` beside the uncertainty bound (3.8): one says how accurate a value is, the other how permanent |
| Speculative execution; Tier 1 drafting for Tier 2 | Computing on uncommitted effects. Speculator works by "preventing speculative processes from externalizing output, e.g., sending a network message or writing to the screen" [source: Speculator, abstract] |
| Coordinator protocol "committed" | The commit event that drives release; the coordinator of 3.7 |
| Fabric: hash-named slabs, idempotent remote tasks, versioned mutable slabs | `STABLE` input; `REPLAYABLE`; the version number serves as effect id |
| "Log selectively" | Input logging at the boundary (TX §4.4) |
| Authorization monitor | The release gate (3.6) |

## 5. wp1 prototype and switch

`SQ0_TXN` (TX §5) builds transactions, the input log and one hold-everything queue. `SQ0_EFFECTS` adds everything class-specific, so no behaviour sits behind two switches. Like every `SQ0_*` switch it would be an entry in the enforcement-parity proposal's `switches[]`. [source: enforcement-parity proposal 4, 7]

| `SQ0_EFFECTS` | Behaviour |
|---|---|
| `doc` (default) | Nothing added: all guest I/O is `HELD(A0, RESEND)` until the next checkpoint. The doc's behaviour, and D12's "one instance" |
| `tag` | Every effect is also classified by 3.2 and logged with the hold its class *would* get. No behaviour change |
| `class` | Needs `SQ0_TXN=txn`. Per-class protocol, forced commit, assurance, bounded hold; unknown is handled by E-2 |

Tags for the Phase 1 paths. The device list is the audit's reading of Xvisor's emulator tree (virtio, serial, net, block "and others") [source: audit:359]; I did not open Xvisor.

| Path | Tag |
|---|---|
| virtio-net transmit / receive | `HELD`, `RESEND` / logged input |
| virtio-blk write | `INTERNAL` if the image is under the checkpoint's copy-on-write, else `HELD` with read-back overlay |
| virtio-blk read | `REPLAYABLE` out, `STABLE` in, if the image is private to the guest (no outside observer of the request); else `HELD` |
| virtio-blk discard, write-zeroes | `HELD`, `ONCE` |
| virtio-blk flush | completes at commit |
| console output / input | `HELD`, `RESEND` / logged input |
| RNG read; time read | never replayed (TX IN-2); `STABLE`, never earlier than before (TX IN-3) |
| synthetic actuator (an emulated device whose actuations an outside counter records; the emulated machine has no irreversible device) | `HELD`, `ONCE`, forced commit; A1 when `SQ0_SCRUB=enforce`, else A0 and labelled so (Q12) |
| any other device | E-2 default |

If Q7 is answered yes, wp1 would build under `implementation/supervisor/`: the effect record and state machine, the classifier and upcast rule, the three `REPLAYABLE` conditions as declared checks, class-by-medium for block writes, the forced commit, the A1 precondition, the timed hold bound, and release latency per effect and class.

Architecture and vehicle stay apart: the classifier and gate are supervisor logic behind the narrow hypervisor interface D05 requires, the only Xvisor-specific code is the tag at each emulator's backend call, and no record or class mentions Xvisor, QEMU or TCG. [source: D05]

Gate 1 as refined by D04 [source: D04]. (c) Independently injected faults that do not trap are trace 1 of E-1; at A0 their output is released. (d) "Survives" includes correct workload output, so a run that releases wrong-but-committed output, or whose output after an abort differs from a fault-free run's, fails whatever E-1 says. The A0 against A1 comparison (Q12) therefore bears on the refined gate, and test 13 is the check. wp1's own injector is not independent and supports no Gate 1 claim. [source: `architecture/coordination/wp1.md`, Needs] [reasoned]

Prototype limits, not part of the proposal:
- Devices driven by the emulator beneath the hypervisor are not mediated and are excluded. [source: audit:353]
- Durability D0 only: queues and records are in supervisor memory, so the re-send after a supervisor crash and every F2 or F3 case of 3.4 are specified, not built or tested.
- No physical actuator in Phase 1; the synthetic one tests the protocol only. Whether Xvisor has an RNG device emulator is [unverified]; the audit does not list one.
- No second machine: `REVOCABLE` and 3.7 are not prototyped in wp1. `COMPENSABLE` is prototyped for block writes only if before-image capture proves small; otherwise it is specified and left to the reference implementation.
- No hardware acceleration, so instruction counts are reported beside wall time. [source: Step 0 report §2, carried]

## 6. Other workstreams

| Item | Owner |
|---|---|
| Effect class as a contract field (descriptor per operation; requirement may raise). The order, state machine and E-1 to E-9 as a specification with test vectors; a model check of 3.4 with a crash at every transition | Formal architecture |
| `commit_status` in the exchange format; the coordinator's commit as release driver; tentative/confirm and two-phase commit between emulated engines; emulators that declare classes | Reference implementation |
| The independent external observer and actuation counter; injectors (fault after hold and before release, crash inside `RELEASING`, lost confirm, failed compensation); the latency harness. They are judges under the enforcement-parity proposal's J-1 to J-3 (no shared code with the gate, injection from outside, verdicts from outcomes), as D04(c) also requires | Experimental framework |
| Section 12's list | Prior art |
| Who may lower a class; what an A3 confirmation is | Recursive evolution / governance |

These belong in `architecture/coordination/wp1.md` as Needs entries (it already carries the contract-field one, conditional on adoption); this consolidation edits the two proposal files only.

## 7. Tests and falsifiers

Numbered once across both files; 1 to 9 are TX §6.

10. **No escape, per class and path.** For each device path, inject aborts at random points and a fault after hold and before release. An observer outside the supervisor (packet capture, disk image, console stream, actuator counter) must see nothing from an aborted transaction. It decides from its own capture, never from the supervisor's log. One escaped byte falsifies E-1.
11. **Early release and orphan.** Abort after a `REPLAYABLE` effect left, and steer the re-run down another path: the observer may see the effect and must see nothing that matters left behind. Abort after a `COMPENSABLE` one: the observer must see the inverse.
12. **Read-back.** Write a block and read it before commit (E-9).
13. **Output equivalence (D04 d).** With aborts and re-runs injected, the released output stream per channel must equal a fault-free run's, apart from timing and from duplicates on `RESEND` channels. A difference is a survival failure even when test 10 passes.
14. **Forced commit and in doubt.** Inject a fault at every edge around a `ONCE` effect. Outside count and inside count must agree, or the run must carry an in-doubt report. A silent duplicate or silent loss falsifies 3.3.
15. **Unknown is strictest.** An untagged device's output must not leave before commit at the highest assurance level.
16. **Upcast table.** All 5 × 5 = 25 ordered class pairs [computed], and the parameter orders inside `HELD`: handling x as y preserves E-1 exactly when x ⊑ y. `INTERNAL` as `COMPENSABLE` (double undo) and child-commit-then-parent-abort are named cases.
17. **Lowering is refused.** A requirement or hint that names a lower class or parameter changes nothing; nothing a guest sends changes a class.
18. **Bounded hold.** Stall commits. The supervisor must commit early or report; a release without a commit falsifies E-5.
19. **Assurance never reached.** Withhold the A2 vote: at `max_hold` the effect is `REFUSED`, nothing leaves, and the issuer sees a failure.
20. **Tentative and confirm** (reference implementation): kill the sender between release and confirm; drop the confirm. The receiver must externalize nothing as committed.
21. **Usefulness.** `tag` mode reports, per workload, the share of effects below `HELD` and the hold time `class` would save. A negligible share, or guests that fail at every workable interval whatever the class, is evidence that holding alone is enough for Phase 1, or that holding itself is the problem.
22. **Cost.** Hold-time distribution and request/response throughput, `doc` against `class`, over a sweep of T.

Evidence against the taxonomy: a common device operation that fits none of the five classes.

## 8. Costs and risks

- **Hold latency.** With checkpoint interval T and commit time C (quiesce, pre-commit checks, seal), an effect issued at time t after `begin` waits T − t + C: at most T + C, and T/2 + C on average if issue times are uniform. [computed] Remus benchmarks "up to forty times per second ... every 25 milliseconds"; at T = 25 ms the mean is 12.5 ms + C [computed]. Under its network-bound load the configured 40 per second reached 23.34, a mean interval of 43 ms, and SPECweb ran at "somewhat more than one quarter native speed", an overhead it says "is largely due to output-commit delay on the network interface". [source: Remus overview, §3, §3.3] That is one system committing to a remote host; it sets no expectation for Square 0. A1 adds check time to C.
- **Forced commits:** two per act; a device that acts often collapses the interval to per-operation commits. Also forced early commits per hour from E-5.
- **Misclassification:** an effect declared lower than it is breaks E-1 silently. E-2 limits this at a cost in speed.
- **Under D10** every uncovered fault aborts, so duplicates of `REPLAYABLE` effects, compensation runs and release gaps scale with the fault rate. [reasoned]
- Per-effect cost of classification and the record; read-back overlay and before-image cost for block writes; a full hold buffer pauses the guest and guest timeouts may fire [source: audit:472]; more trusted code on every I/O path, where a defect can lose or duplicate output.

All [unverified until measured].

## 9. Limits

No commitment mechanism undoes a released effect; it only decides when to allow one. The survey's outside-world process "models irreversible effects in the outside world, it cannot roll back". [source: Elnozahy et al. survey, §2.3] Commit is consistency, not correctness: a fault detected after release is too late for every effect already out, and higher assurance shrinks that window only by lengthening the hold. The six traces under E-1 are limits of the invariant itself. [reasoned]

Candidate limits-register entries for the whole pair, to be filed under `architecture/limits-register/proposals/`. Rows 1 to 5 came from the transactional file, 6 to 10 from this one; none overlapped.

| # | Entry | Category | What it rules out | What it rests on, and what stays open |
|---|---|---|---|---|
| 1 | Released effects are outside the snapshot | Proposed: physical limit for physical actions, engineering constraint for the rest; Formal to settle | Undoing, by restoring internal state, an effect that has left the machine's control | The outside is not part of the write set. Open: holding, idempotent devices, compensation, more of the outside under mediation |
| 2 | Output-commit latency (refines the audit's L2 [source: audit:570]; merge with it) | Engineering constraint (current) | External latency below the wait for the covering commit, for held effects | E-1. Open: shorter or adaptive intervals, per-effect budgets, early-release classes |
| 3 | In-doubt act | Proposed: mathematical result under stated failure assumptions; statement and proof owed [unverified] | Exactly-once performance of a non-idempotent external act across a fault between act and record | Act and record are two events a fault can separate; a sender that can crash between them cannot tell "done" from "not done" without the receiver. Sidestepped by devices that deduplicate request ids |
| 4 | Unmediated I/O | Engineering constraint (current) | Any guarantee for a device the supervisor does not mediate | Pass-through, DMA. Open: mediated or IOMMU-tracked paths |
| 5 | Leaks past the hold | Open question | Would decide whether a guest secret used before an abort can be assumed unseen | Shared memory, timing, power and other side channels are not `effect()` calls [source: audit:462]; a hold is itself observable as silence; and an early-released request carries uncommitted state out by design. Fresh entropy removes reuse, not the leak |
| 6 | Deadline below commit time | Engineering constraint (current) | Rollback protection for an effect whose deadline is shorter than checkpoint commit | Commit cost: the forced commit trades latency for safety, with a floor. Open: faster commit; masking by redundancy before the act |
| 7 | Verified release against detection latency (overlaps the silent-corruption proposal's "Detection latency against retention and output commit"; merge) | Engineering constraint (current) | Releasing an effect both promptly and after every detector has had time to fire | Detectors have latency. Open: faster detectors, redundancy before the act |
| 8 | Blocking atomic commit | Proposed: mathematical result. The blocking property is stated by a tertiary source only; statement and proof are [unverified] and owed before it is filed in that category | All-or-nothing effects across machines with no participant ever waiting on a failed coordinator | Two-phase commit's in-doubt state. Sidestepped where tentative-then-confirm suffices |
| 9 | Compensation is not restoration | Category for Formal to settle | Returning observers of a compensated effect to their earlier state | The inverse acts on the target, not on whoever saw it [source: Sagas §1]. Open: revocable effects with dependence tracking |
| 10 | Effect semantics above the gate | Engineering constraint (current) | Inferring an effect's true class from below its issuer | The gate sees bytes on a path; whether a packet is a harmless retry or a payment is application knowledge. The end-to-end argument says of communication functions that such a function "can completely and correctly be implemented only with the knowledge and help of the application standing at the end points" [source: Saltzer, Reed and Clark, ACM TOCS 2(4), 1984; applying it to effect classes is reasoned]. Open: declared classes. Sibling of the authorization proposal's "Guest-semantic observation" |

## 10. Doc edits proposed

Tracked suggestions under D08, for the lead to lay in only if the owner accepts them. [source: D08] Numbered once across both files: Edits 1 and 2 are TX §10. Each sentence below has one replacement; the two files' earlier rival wordings for Edits 3 and 5 are withdrawn. Current text was compared with the export in this pass.

Departures from the doc on this file's side, each an owner decision: effects that leave before the covering checkpoint commits, and checkpoints forced by an effect that cannot wait, both against doc:375 and both bearing on open decision 4. With every switch at its default the prototype does neither.

**Edit 3.** Recovery hypervisor → Making rollback cheap. Current: "I/O issued since the checkpoint is held back until the next one, so a rollback never has to un-send a packet." [source: doc:375]
Replacement: "Every operation that crosses the edge of the state a rollback restores is an effect with a declared class. By default an effect issued since the checkpoint is held until the checkpoint that covers it commits, so a rollback never has to un-send a packet. An effect that is harmless to repeat, to leave unrepeated and to disclose may leave at once; one that can be compensated or revoked may leave once that obligation is recorded. Every other effect, a physical action included, waits for the commit and for the level of verification its declaration states; once released it cannot be undone, and the supervisor says so. An effect of unknown class is held at the strictest setting. After a rollback the guest receives its pending inputs again, fresh entropy, and a clock that has not gone backwards."
(Merged from both files' earlier wordings.)

**Edit 4.** Same paragraph. Current: "How often to checkpoint, and how much I/O delay is acceptable, is open decision 4." [source: doc:375]
Replacement: "How often to checkpoint, and how long each kind of effect may be held, is open decision 4."

**Edit 5.** Open decisions, row 4, starting position. Current: "Adaptive, tuned against a stated I/O delay budget" [source: doc:495]
Replacement: "Adaptive, tuned against a hold budget stated per kind of effect, with the measured hold logged; an effect about to exceed its budget forces an early checkpoint"

The silent-corruption proposal's Edit 3 adds a sentence to the same paragraph and is compatible.

**Named, not proposed as edits now,** because each changes what a contract is stated to contain, which D16 reserves to the owner [source: D16]: the Exchange format row [source: doc:138] would gain "its commitment status"; the Engine descriptor row [source: doc:137] would gain "effect classes"; open decision 12's starting position [source: doc:503] would gain "and a must-understand commitment status". No build-plan text is touched.

## 11. Open questions for the owner

Numbered once across both files; Q1 to Q6 are TX §11.

7. **Build `tag` and `class` on top of `SQ0_TXN`?** Recommend yes, `tag` first, so the case for more than holding is measured before behaviour changes.
8. **May anything leave before its checkpoint commits, and which classes are built?** This is the one place the pair releases something earlier than the doc does. Recommend: build `INTERNAL`, `HELD` and `REPLAYABLE`, the last only for the two fabric operations the doc already calls idempotent and for private block reads, each declared and tested against all three conditions (test 11). `COMPENSABLE` and `REVOCABLE` stay specified extensions until a second machine or the coordinator needs them.
9. **One `HELD` class with parameters, in place of separate deferrable and irreversible classes?** Recommend yes (3.2). The alternative keeps two names and cannot express a duplicate-tolerant effect that needs high assurance.
10. **The default for an undeclared operation, and who may lower it.** Recommend the E-2 default (safe, slow), lowered only by the owner-signed policy, the same artifact the authorization proposal uses.
11. **Where does the class live?** Recommend: declared per operation in the engine descriptor, raisable by the requirement contract, specified by Formal at Proposed status. No contract change until the reference implementation is a second user.
12. **What must hold before a `ONCE` effect is released?** Recommend A1 for the synthetic actuator in Phase 1 when the integrity checks are switched on, A0 otherwise and labelled as such; decide A2/A3 before any real actuator exists. Under D04(c) and (d), measure A0 against A1 on the non-trapping faults.
13. **In-doubt effects: HALT, or continue with a report?** Recommend report and continue for the synthetic actuator in Phase 1, and no default for real devices until the owner sets one per device.
14. **Hold budget (open decision 4).** Recommend no number yet; choose after the T sweep is measured (test 22).
15. **Is the guest console held like other output?** Recommend yes. The supervisor's own log is outside the guest's domain and is never held, so diagnosis doesn't depend on the guest console.

## 12. Prior art status

No novelty is claimed. The works quoted in this pair were fetched by the earlier pass's source check and each quote compared with the raw text (HTML, wikitext or PDF text); none was re-opened in this consolidation. Quotes are inline where used. This list adds only what is not.

- **Remus** (Cully et al., NSDI 2008; https://www.usenix.org/legacy/event/nsdi08/tech/full_papers/cully/cully.pdf and the HTML beside it): "No output will be made externally visible until the associated system state has been committed to the replica" (§2.1, p. 163); outbound packets are held "until the checkpointed state of the epoch in which they were generated is committed to the backup" (§2.4, p. 166). Not there: rollback in place, or state that is committed but wrong. Remus covers fail-stop host failure and fails over.
- **Rollback-recovery survey** (Elnozahy et al., 2002): venue from Crossref. **Sagas** (1987): quotes read through OCR noise. **Speculator** (SOSP 2005): also undo logs; it cites Time Warp.
- **"Rethink the Sync"** (Nightingale, Veeraraghavan, Chen, Flinn, OSDI 2006): external synchrony "buffers all output that causally depends on the uncommitted modification", externalized "after the modification commits".
- **Virtual Time** (Jefferson, 1985): GVT is "a moving commitment horizon". Time Warp has no window or confirm message; the mapping in 3.7 is mine.
- **Two-phase commit:** Wikipedia wikitext, and Gray, "Notes on Data Base Operating Systems" (1978, PDF opened) for the protocol. Not confirmed: a proof that blocking is unavoidable; Lampson and Sturgis.
- **Idempotency-Key**, IETF Internet-Draft `draft-ietf-httpapi-idempotency-key-header-09`: a client-generated key that "MUST NOT be reused with another request with a different request payload"; a resource may fingerprint payloads and should publish an expiry policy. A draft that expires, not a standard.

For the Prior-art session, all [unverified] (TX §12 lists the rest): a proof of two-phase commit's blocking and the non-blocking alternatives; presumed-abort variants, which 3.7's window expiry resembles; try-confirm/cancel patterns; any published taxonomy of effects by recoverability, which would bear on 3.2; file hashes and page numbers for the works above.
