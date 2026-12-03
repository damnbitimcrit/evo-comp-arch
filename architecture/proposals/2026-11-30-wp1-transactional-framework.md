# Proposal: one transactional framework for checkpoint, speculation, repair, rollout and recovery

> **Scope and sibling.** This file owns the recoverable domain: generations, `begin`/`prepare`/`commit`/`abort`/`revert`, nesting, copy-on-write capture, the input log, and the glossary and fault model both files use.
> Everything that crosses the domain's edge (effect classes, `effect()`/`release`, the per-effect state machine, output commit, cross-machine commitment, the limits table) is owned by `2026-11-30-wp1-effect-commitment.md`, cited here as **EC §n**.

- **Date:** 2026-11-30 · **Session:** wp1 (supervisor) · **Authorised by:** D13 item 5 (proposal approved, adoption pending) [source: D13] · **Design doc:** export, no revision number; the Step 0 report says revision 63
- **Evidence tags:** [source], [computed], [measured], [reasoned], [unverified]. A [source] with a line number (`doc:N` = line of the export, `audit:N`, a decision file) was opened in this consolidation pass. A [source] naming a paper, or a sibling proposal without a line, is carried from the previous version of this pair, where the earlier pass and its reviewer opened it; it was not re-opened now.
- **Consolidated 2026-11-30** with the effect-commitment proposal: no concept is defined in both files. Section 3.3 maps the old invariant numbers.

## 1. Status

Proposal. Owner decision pending. Nothing here is adopted, and nothing here changes a contract, a gate or the build plan. Updated for the approved decisions D04, D10 and D12 (sections 4.6, 5, 6); those decisions are the owner's, the rest is not decided.

## 2. Problem

- The doc has three mechanisms that each keep an old state so a new one can be dropped: checkpoints ("write-protects guest memory in the nested page tables. The first write to each page copies it") [source: doc:375], the weight swap that keeps "the previous generation loaded for instant rollback" [source: doc:345], and staged adoption where "Every stage can roll back" [source: doc:174]. PATCH has none ("Replace the faulting bytes ... and continue" [source: doc:363]); in phase 04 it is a permanent write in place. [source: audit:174, heading A9; upstream code not re-opened]
- Audit G1: one second-stage copy-on-write mechanism can serve checkpoints, a reversible PATCH on an overlay page, and the shadow stage of contract rollout. [source: audit:502-509]
- **The owner's correction.** Restoring memory does not undo what has already left the machine. The doc covers only output that can be held (doc:375). It says nothing about effects that cannot be held, about inputs consumed before a rollback, or about what "roll back" means for a rollout stage whose results were already used. [reasoned] D12 approved investigating that as a general mechanism [source: D12]; it is EC. This file is the state side.
- Audit S1: rollback restores random-number state, so a re-run can reuse entropy. [source: audit:462] Audit C5: a re-run sees different interrupts and timing; "any valid execution will do while no output has left". [source: audit:345]
- Holding output until the covering state is committed has direct precedent in Remus, which commits to a second host; this proposal commits locally. Quotes, and what does not carry over, are in EC §3.2 and §12. No novelty is claimed.

## 3. Shared definitions (owned here, used by both files)

### 3.1 Glossary

| Term | Meaning | Owner |
|---|---|---|
| Recoverable domain R(t) | Exactly the state that aborting transaction t restores: its write set over its base generation | 4.1 |
| Generation | A sealed, immutable snapshot of a domain. K generations are retained | 4.1, T-6 |
| Transaction | A bounded piece of execution on one base generation, ended by commit or abort. *Top-level* has no parent; a *child* runs inside a parent | 4.1 |
| Write set, pre-image | The state units changed since `begin`; the copy of each taken on first write | 4.3 |
| Commit | A transaction state: the write set is sealed as a generation (top level) or merged into the parent (child). It says the state can be restored, not that it is right. Not the authorization proposal's decision outcome of the same name (EC §3.6) | 4.2 |
| Abort | Restores the write set of an *open* transaction from pre-images | 4.2, T-2 |
| Revert | A new transaction that writes a retained pre-image back *after* commit. Not an abort; none of T-2's guarantees | 4.2 |
| Re-run | Execution again after an abort. It is not a replay: inputs keep their order, not their timing, and it may take another path | IN-1 |
| Effect | Any operation whose result crosses the edge of R(t), outward or inward | EC §3.1 |
| Class | What makes the outside consistent if the issuing transaction aborts: `INTERNAL`, `REPLAYABLE`, `COMPENSABLE`, `REVOCABLE`, `HELD` | EC §3.2 |
| Held, release | A held effect waits in a per-channel queue; release lets it leave | EC §3.3 |
| Forced commit (was "barrier") | A commit made at once because an effect cannot wait for the interval's end | EC §3.3 |
| Assurance level A0-A3 | What must be true of the committed state before a held effect is released | EC §3.2 |
| Obligation | What must be recorded before an effect leaves early: key, inverse, or revoke window | EC §3.5, E-4 |
| Compensation, revocation | A declared inverse run by the sender; a discard by a cooperating receiver. Neither is rollback | EC §3.2 |
| Orphan | An effect that left, whose transaction aborted, and that the re-run never issues again | EC §3.2 |
| In doubt | An effect that may have been performed outside and is not recorded as performed | EC §3.4 |
| Release horizon | The newest generation any of whose covered effects has begun release | T-6 |
| Durable (D0, D1, D2) | Survives a stated set of failures; never used without a level | 3.2 |

### 3.2 Fault model, and what "durable" means

Both files use "durable" and "committed". Neither means anything until the failures are named. Proposed model, all [reasoned]:

| Failure | Assumed behaviour |
|---|---|
| F1 guest fault | Detected or not; if detected, the open transaction aborts. The supervisor keeps running |
| F2 supervisor crash, machine reset, power loss | Fail-stop. Volatile memory is lost; stable storage that acknowledged a flush is intact |
| F3 permanent loss of the machine | Fail-stop. Its storage is lost with it |
| F4 peer or channel | Messages lost, duplicated, reordered or delayed without bound; a peer may crash. Messages are not forged (an authenticated channel is assumed) |

| Level | Survives | Means |
|---|---|---|
| D0 | F1 | Held in supervisor-owned memory outside every guest write set |
| D1 | F1, F2 | Written to stable storage and the flush acknowledged before the step that depends on it |
| D2 | F1 to F3 | D1 at an independent failure domain (another machine), acknowledged before the dependent step |

- Each sealed generation, commit record, hold queue, input log and obligation has a level. A guarantee holds against the failures that the weakest record it depends on survives, and the text states that level.
- **At D0, output commit holds against guest faults only.** A supervisor crash loses the sealed state from which already-released output was sent, which is exactly what the classical rule forbids (EC E-1). Re-sending held output after a supervisor crash needs the sealed generation, the commit record and the queue at D1. Compensating after the sender is lost needs the obligation at D2 (EC E-1, trace 5). Remus is D2 for state: its commit is the replica's acknowledgement.
- **Outside the model:** a supervisor that keeps running wrongly (audit C16 names hypervisor faults as uncovered [source: audit:441]); corruption of a record or pre-image itself (the audit proposes checksums on snapshot pages [source: audit:474]); storage that acknowledges a flush it did not perform; a declarer or receiver that lies (EC E-1, trace 6).
- **Time.** Safety never depends on synchronised clocks; a window is measured on the clock of the party that enforces it. Bounded hold (EC E-5) assumes a commit eventually succeeds; where it does not, the requirement is reported unmet.
- wp1 builds D0 only (section 5).

### 3.3 One invariant numbering

Old numbers that stay keep their meaning; moved ones are retired, not reused.

| Old | Now | Old | Now |
|---|---|---|---|
| T-1 output commit | EC E-1 (case a, A0) | T-9 read your held writes | EC E-9 |
| T-3 ordered release | EC E-7 | I-1 to I-4 (inputs) | IN-1 to IN-4, so they no longer collide with the authorization proposal's I-1 to I-9 |
| T-5 nothing unmediated | EC E-8 | EC's two input notes | IN-5, IN-6 |
| T-2, T-4, T-6, T-7, T-8 | unchanged, here | E-1 to E-6 | unchanged, EC §3.5 |
| E0, E1, E2, E3 | retired: EC §3.2 classes | | |

## 4. Proposal

### 4.1 Transaction and record

A transaction is a bounded piece of execution whose changes to its domain become real together or not at all.

| Part | Content |
|---|---|
| Base generation | The sealed snapshot the transaction started from |
| Write set | Every state unit changed since `begin`, captured on first write at the second-stage (nested) translation, pre-image kept |
| Effect records | The effects issued inside it (EC §3.8); this file treats them as opaque |
| Input log | Inputs delivered since `begin`, and markers for inputs that must never be replayed |

**Record** (type, version, length first [source: doc:145]): `txn_id` (u64, never reused), `parent_id` (u64, 0 at top level), `kind` (u8: `EPOCH` | `PATCH` | `SPECULATION` | `ROLLOUT`), `state` (u8, 4.2), `base_generation` (u64), `write_set_ref`, `effects_ref`, `input_log_ref` (handles into supervisor-owned memory), `reserve` (three u64: pre-image units, effect-queue bytes, log bytes), `durability` (u8: D0-D2), `opened_by` (the authorization that opened it), `deadline` (u64, supervisor monotonic time; on expiry a child aborts and a top-level transaction commits early). The earlier `effects_performed` list is gone: the per-effect record (EC §3.8) is the only place an effect's status lives. Widths are a starting point for Formal architecture. Record and logs live outside every guest's write set, so they survive an abort. [reasoned]

### 4.2 Interface and state machine

| Call | Meaning |
|---|---|
| `begin(kind, parent, reserve)` | Opens a transaction on the current generation. Fails if the reserve cannot be set aside ("Reserve before you spend" [source: doc:121]) |
| `input(txn, source, kind, payload)` | Appends to the input log before delivery (4.4) |
| `prepare(txn) → pass | fail(check)` | Quiesces every vCPU of the partition and runs the registered pre-commit checks |
| `commit(txn) → generation` | Top level: seals the generation and raises the **commit event** that EC's `release` acts on; the successor `EPOCH` opens before the guest resumes. Child: merges write set, effect records and input log into the parent; nothing is sealed and nothing becomes final (EC §3.4) |
| `abort(txn, reason)` | Open children abort first. Restores every unit in the write set, raises the **abort event** (EC: discard held effects, run obligations), drops `RESPONSE` inputs to effects the aborted transaction issued, re-injects the other logged inputs (IN-1), reseeds entropy |
| `revert(ledger_id) → txn_id` | After commit: a new transaction that writes a retained pre-image back. Refused if a later ledger entry touches the same units and has not been reverted first |

`effect()` and `release()` are EC §3.3. States: `OPEN → PREPARING → COMMITTED` on success, `OPEN | PREPARING → ABORTED` otherwise; a failed `prepare` may return to `OPEN` if the caller keeps running. `RELEASED` is no longer a transaction state: release is tracked per effect (EC §3.4), and a transaction's effects are all released when each is. A ROLLBACK aborts the open transaction only; effects of a `COMMITTED` one are still released. [reasoned]

### 4.3 Write capture and nesting

At every `begin`, top level or child, all units are write-protected again; the first write inside transaction X copies the unit into X's own pre-image set. A child's abort restores from the child's set only. A child's commit hands the parent those pre-images the parent does not already hold and drops the rest. Cost: one protection pass per `begin` and at most one extra copy per unit per nesting level; to be measured. [reasoned]

### 4.4 Inputs

Inputs cross the boundary inward. They are owned here because the log is part of the transaction and re-injection is part of `abort`. `input()` kinds: `UNSOLICITED` (received packet, external interrupt, console input), `RESPONSE` (answer to an effect the guest issued), `NONREPLAY` (entropy) and `STABLE` (IN-5); for these two the entry is a marker only, and the value is never delivered twice from the log.

- **IN-1 Log, then deliver.** An input arriving during an open transaction is logged before delivery. On abort, `UNSOLICITED` inputs are re-injected in order. A `RESPONSE` is dropped only if its effect was issued inside the aborted transaction, because the re-run issues that request again; a response (or a failure notice, EC §3.4) for an effect issued in an already committed transaction is re-injected like an `UNSOLICITED` input, since nothing will ask for it again. Order is preserved, timing is not: recovery, not deterministic replay. [reasoned; audit:345] The general rule is in the rollback-recovery survey: inputs "may not be reproducible during recovery", so "recovery protocols must arrange to save these input messages". [source: Elnozahy, Alvisi, Wang, Johnson, ACM Computing Surveys 34(3), 2002, §2.3]
- **IN-2 Entropy is never replayed.** After every abort the supervisor supplies fresh entropy and changes a generation identifier the guest can read. [source: audit:462 for the need; rule reasoned] Under EC E-1 replaying logged entropy would be consistent, since no held output of the aborted run escaped; fresh entropy defends the channels E-1 does not cover (shared memory, side channels, early-released requests).
- **IN-3 Time is an input, not state.** Clocks are outside the write set. Every time the guest reads after an abort is at or after every time read before it, the aborted run included. Hiding elapsed time from the guest (the audit suggests it for slow decisions [source: audit:472]) is a per-clock choice and never applies to wall-clock time. [reasoned]
- **IN-4 An engine whose state cannot be copied is an external party.** The doc's no-cloning entry: rollback "re-prepares the state instead of restoring it". [source: doc:73] Its operations are never `INTERNAL`.
- **IN-5 Stable inputs need no log.** A `STABLE` input (time, a sensor, a hash-named slab) is read again by the re-run. A read that changes its source (a FIFO pop, a read-to-clear register, a dequeue) is never `STABLE`: it is logged and re-delivered, and its request is not `REPLAYABLE`. An input of unknown kind is logged and re-delivered. [reasoned]
- **IN-6 A revoked input is dropped.** A logged input that arrived tentative from a peer (EC §3.7) and was later revoked is removed from the log, not re-delivered. [reasoned]

### 4.5 Invariants

Per partition. Composition across machines is EC §3.7.

- **T-2 Abort restores.** After `abort`, every unit of R(t) equals its value at the base generation. (That no held effect of t is released afterwards is EC E-1.)
- **T-4 Reserve.** Pre-image, effect-queue and log space are reserved at `begin`. On exhaustion the transaction commits early; it does not abort and does not drop output. [source: audit:471 for the early checkpoint]
- **T-6 Release horizon.** The horizon is the newest generation any of whose covered effects has begun release. Abort, and restore to the horizon, are transparent to the outside. Restoring an older retained generation rewinds the guest behind what the outside has seen: a distinct, non-transparent action, reported as such and separately authorized. Keeping K ≥ 2 generations [source: audit:330-342] buys state recovery, not output recall. (The previous text said "oldest generation"; with G1 < G2 < G3 all released, only a restore to G3 is transparent, so "newest" is the correct word. [reasoned]) What such a restore can still reach is EC E-6.
- **T-7 Commit sequence.** `prepare` (quiesce every vCPU [source: audit:134, heading A6], pre-commit checks), then `commit` (seal), then the commit event, on which EC releases. A failed check seals nothing and raises no event.
- **T-8 Nesting.** A child's abort leaves the parent open with the child's writes removed. A child's commit is visible only inside the parent and makes nothing final. Only a top-level commit moves the release horizon. A child cannot force a top-level commit; an effect that needs one is `REFUSED` inside a child (EC §3.3).

### 4.6 The five uses, and fault routing under D10

| Use | Kind | Shape |
|---|---|---|
| Checkpointing | `EPOCH` | Back-to-back top-level transactions; `commit` is the checkpoint |
| Speculative execution | `SPECULATION` | A child whose result is compared, then discarded or merged; its held effects are never released unless merged; an early-release class issued inside it still leaves, under its own obligation (EC §3.2) |
| Repair | `PATCH` | A child that writes the patch to an overlay page. The pre-image goes to a patch ledger and stays after commit, outside the K-generation retention, so `revert` works later [source: audit:174, audit:502-509]. If the enclosing `EPOCH` aborts, the patch goes with it and the ledger entry is marked aborted, not deleted |
| Contract evolution | `ROLLOUT` | Not one long open transaction: a stage that serves real work must release output, and E-1 forbids that while open. Shadow stage = a `SPECULATION` child whose output is discarded. Each later stage = a committed step whose pre-image (the previous version) is kept in the ledger; "roll back a stage" is `revert`, and what the stage released stays released. `ROLLOUT` tags one rollout's ledger entries |
| Recovery | (none) | `abort` of the open `EPOCH`, then re-run on a different core and memory [source: doc:370] |

Two shapes carry the five uses: abort of an open transaction (checkpoint, speculation, recovery, an uncommitted patch) and `revert` from a retained pre-image (a committed patch, a rollout stage, the weight swap). Only the first has T-2 and E-1. [reasoned]

**Routing (D10).** The approved default is rollback first: a fault not covered by a PASS rule goes to ROLLBACK and a re-run, and Tier 2 is consulted for a fault that reproduces; the doc's Tier-2-first order stays available as the other setting of the same switch. [source: D10] On this interface: [reasoned]

- Rollback first = `abort(EPOCH)` at once, re-run; on a reproduced fault, a second `abort`, then the Tier 2 decision with the guest stopped at a sealed generation and **no transaction open**. A resulting PATCH is a `PATCH` child of the next attempt.
- So abort and re-run are the common path for every uncovered fault, not a rare one. Input re-injection, reseed, and the duplicate and orphan conditions on early-released effects (EC §3.2) are exercised on the default path, and the abort count per fault is at least one.
- Under Tier-2-first the faulting transaction stays `OPEN` and stopped while Tier 2 decides. Its held effects age toward their bound, and an early commit is not available because the state carries a pending fault; EC E-5 can then only report. Rollback first avoids that state. This supports D10 on the mechanism's own terms; it is not a reason the decision gave.
- Inputs that arrive while the guest is stopped are queued for the next `begin` within the log reserve; beyond it the source is back-pressured or the input dropped as the device's semantics allow, and logged as dropped. A reproducing fault needs the audit's retry budget [source: audit:470] or the pair abort/re-run does not terminate.

## 5. Work package 1 prototype, and what is out of scope

| Switch (supervisor boot parameter) | Values | Default |
|---|---|---|
| `SQ0_TXN` | `doc`: one checkpoint, all guest I/O held until the next checkpoint, no input log, no reseed · `txn`: section 4, with every guest I/O still held (class behaviour is EC's `SQ0_EFFECTS`) | `doc` |
| `SQ0_PATCH_TXN` | `doc`: PATCH writes guest memory in place · `overlay`: PATCH is a `PATCH` child with a ledger and `revert` | `doc` |
| `SQ0_CKPT_GENERATIONS` | K ≥ 1 (shared with the silent-corruption proposal) | 1 |

The previous version put effect classes and the barrier under `SQ0_TXN=txn`; they are now only under `SQ0_EFFECTS=class`, so no behaviour sits behind two switches. Fault routing (D10) is its own switch and is orthogonal to these.

wp1 would build under `implementation/supervisor/`: the record and state machine; `begin`/`prepare`/`commit`/`abort` with ROLLBACK implemented as `abort` in both switch positions (the switch selects behaviour, not a second code path); nested write capture; the input log, re-injection and reseed for hypervisor-emulated devices; the overlay PATCH with ledger. Each run logs per transaction: pages copied, commit time, aborts, inputs re-injected.

Gate 1 as refined by D04 [source: D04]: this mechanism belongs to gate 1a (mechanism, oracle Tier 2). Nothing in it reads a guest hint, so the no-hint variants need no special case. The test faults of section 6 come from wp1's own throwaway injector, which is not independent; no Gate 1 claim rests on them until the Experimental framework's independent injector, including faults that do not trap, repeats them. [source: `architecture/coordination/wp1.md`, Needs] "Survives" now includes correct workload output, which is tested at the boundary (EC §7, test 13).

Prototype limits, none part of the proposed contract:
- The second-stage tables are RISC-V G-stage tables. Devices the machine emulator itself drives write guest memory unseen by the hypervisor and are excluded. [source: audit:353]
- One vCPU. Durability D0 only: nothing in section 3.2 above D0 is built or tested. [source: audit:441 for hypervisor faults being uncovered]
- The write-set unit is a 4 KiB page. The proposal says "state unit" on purpose: an engine with other state takes another unit.
- How an unmodified RISC-V Linux guest is told to reseed is [unverified]; the prototype may need a guest-visible device specific to this vehicle.
- Timing is taken without hardware acceleration [source: Step 0 report §2, carried]; ratios and counts are reported beside wall time.

Out of wp1 scope:

| Item | Owner |
|---|---|
| The record, T- and IN- invariants, and the fault model of 3.2 as a specification with test vectors; whether any of it enters the coordinator protocol's "committed" | Formal architecture |
| Fault injection at each state-machine edge, independent of the supervisor (D04) | Experimental framework |
| `SPECULATION` and `ROLLOUT` for emulated engines and the coordinator; the weight swap as a transaction | Reference implementation |
| Who may `revert` a committed patch or restore past the horizon; what "roll back a stage" may promise | Recursive evolution |
| Deterministic replay, multi-vCPU quiesce, D1 and D2 durability, a real IOMMU path | Named here; no wp1 prototype |

## 6. Tests and falsifiers

Tests are numbered once across both files: 1 to 9 here, 10 to 22 in EC §7.

1. **Abort equality.** State digest after `abort` equals the digest at `begin`. A difference falsifies T-2 or exposes an unmediated write.
2. **Nesting.** Parent writes a page, child writes the same page, child aborts: the page must hold the parent's value, not the base generation's.
3. **Entropy.** The guest draws random values, a rollback follows, the guest draws again. Equal values falsify IN-2.
4. **Time.** Guest-read time across an abort must not go backwards.
5. **Inputs.** Packets delivered in an aborted transaction are delivered again, in order; a response to a request issued in the aborted transaction is not; a response to a request issued before it is.
6. **Patch.** Apply then abort; apply, commit, then `revert`. Both return the original bytes and digest; the ledger shows both.
7. **Reserve.** Dirty more pages, queue more held output and log more input than reserved. Expected: early commit, nothing dropped, no abort.
8. **Horizon.** A request to restore behind the release horizon is refused or flagged, never performed as an ordinary ROLLBACK.
9. **Routing (D10).** With rollback first, a transient fault ends in one abort and no Tier 2 call; a reproducing fault reaches Tier 2 with no transaction open; the Tier-2-first setting shows the open, stopped transaction and its hold time. Pages copied and commit time against `SQ0_TXN=doc`, over a sweep of the interval T.

Evidence against the proposal as a whole: one mechanism measurably costing more than the separate ones it replaces, or nested `PATCH` transactions needing so much special handling that the shared interface hides nothing.

## 7. Costs and risks

- **The hardest objection: the unification may be mostly a name.** The five uses differ in lifetime (one interval, against a patch kept for months), in unit (pages, against contract versions) and in reach (one partition, against several machines). Section 4.6 already splits them into two shapes, and the long-lived ones get `revert`, which has none of the abort guarantees. If the shared part turns out to be only the copy-on-write primitive of audit G1, the honest result is "one primitive, separate protocols", and the record and state machine here are overhead. Test 2 and the Reference implementation's attempt on emulated engines (Q4) would show it. [reasoned]
- **Commit is not correctness.** A commit seals state; it does not show the state is good. Consequences at the boundary are EC E-1 trace 1 and EC §9. [reasoned; audit:330-342 for undetected faults]
- **Abort is now routine (D10).** Its cost (restore, re-injection, re-run) is paid on every uncovered fault. To be measured.
- **Memory:** pre-images for K generations and per nesting level, the input log, and patch pre-images kept until the owner retires them. To be measured.
- **Guest-visible stalls:** quiescing pauses the guest; guest timeouts may fire. [source: audit:472 for the same hazard]
- **False comfort:** "transaction" suggests full atomicity. This file gives it for the domain only; what the boundary gives is stated per class in EC.
- **More trusted code** on the checkpoint and fault paths.

## 8. Interaction with the other wp1 proposals

| Proposal | Interaction |
|---|---|
| Effect commitment | The other half of this pair. It consumes this file's commit and abort events, T-6 and T-8, and the glossary and fault model of section 3 |
| Authorization framework | It decides who may `begin`, `revert` or cross the release horizon; its intent log, write, read-back and commit log run inside one transaction. This proposal owns the mechanism only |
| ISA-independent repair language | Its `PERSIST` is a `PATCH` transaction on the overlay; its `ONCE` is an `INTERNAL` edit inside the open `EPOCH` |
| Silent-corruption detection | Its scrub and compare are pre-commit checks of T-7 (its S-3 [source: silent-corruption proposal:52]); its retention rule sets how many generations exist. T-6 states what the extra generations can and cannot give |
| Uncertainty framework | A value's bound is checkpointed, rolled back and committed with it, and `absent` is the state of an output inside an open transaction [source: uncertainty proposal:202]. Suggested here, not agreed there: a `SPECULATION` result is merged only if it agrees within the stated bound, and an in-doubt effect (EC §3.4) is reported as an explicit status, not hidden |
| Test and production parity | The same commit sequence in evaluation and live. A harness that bypasses it tests a different system |
| A10 divide-by-zero correction | No direct dependency. A defined-but-unchecked result re-occurs after abort and re-run; the framework does not detect or repair it |

## 9. Limits

Every candidate limits-register entry of the previous version concerned the boundary. All are in the single table in EC §9, merged with that file's; none is lost and none is listed here.

## 10. Doc edits proposed

Doc edits are numbered once across both files and each sentence has one replacement: Edits 1 and 2 here, Edits 3 to 5 in EC §10 (the "Making rollback cheap" sentences and open decision 4, where the two files previously offered rival wordings). Proposed as tracked suggestions [source: D08]; none is taken here.

Departures from the doc on this file's side, each an owner decision: pre-commit checks before release, which lengthen the hold; inputs re-injected, entropy reseeded and clocks left unrestored after ROLLBACK, where the doc says only "Restore registers and memory from the last snapshot and re-run" [source: doc:360]; more than one retained generation, against "the last snapshot"; PATCH on a revertible overlay; "Every stage can roll back" narrowed to internal state. With every switch at its default the prototype does none of these. The routing departure is already decided (D10), and its doc edit is the lead's [source: D10].

**Edit 1.** Recovery hypervisor → action menu, PATCH row, first cell. Current: "Replace the faulting bytes (NOPs, an inverted branch, a safe value) and continue". Replacement: "Replace the faulting bytes (NOPs, an inverted branch, a safe value) on an overlay page that can be reverted, and continue".

**Edit 2.** Toward self-improving contracts, step 3. Current: "Every stage can roll back." Replacement: "Every stage can roll back its internal state. Results a stage has already released are not recalled, so shadow results are never released and each later stage states in advance which of its effects cannot be undone."

The silent-corruption proposal's Edit 1 (ROLLBACK row) is compatible and is not repeated.

## 11. Open questions for the owner

Numbered once across both files: Q1 to Q6 here, Q7 to Q15 in EC §11.

1. **Build ROLLBACK on the transaction interface, with `SQ0_TXN=doc` as default?** Recommend yes; the default reproduces the doc's behaviour and test 9 needs both.
2. **May the supervisor ever restore behind the release horizon on its own?** Recommend no; owner-authorized only, logged as non-transparent.
3. **How long is a patch pre-image kept?** Recommend until the owner retires the patch; never dropped by generation retention.
4. **Should the weight swap and contract rollout be re-expressed on this interface now?** Recommend not in wp1; let Reference implementation try it on emulated engines and report whether the interface fits.
5. **Fresh entropy against deterministic replay.** Audit C5 offers replay for attribution, which wants the same random values. Recommend fresh by default, and logged entropy only in an attribution run whose outputs are all discarded.
6. **Which durability level must the guarantees name?** Recommend: wp1 builds and claims D0 only, labelled as covering guest faults and not supervisor crashes; D1 is required before any claim about a supervisor crash, D2 before any claim about a lost machine.

## 12. Prior art

Works opened and quoted by the earlier pass are listed once, in EC §12. The following are [unverified], from recall, for the Prior-art session; no novelty is claimed.

- Strom and Yemini, optimistic recovery (1985). Replication with output handling: COLO; VMware FT.
- Rollback and re-execution: Rx (SOSP 2005); ReVirt (replay). Nested transactions: Moss (1981).
- Limits on agreement under failure: Two Generals; FLP (1985); exactly-once delivery arguments.
- Entropy after VM reset: Ristenpart and Yilek (NDSS 2010); VM Generation ID; its Linux and RISC-V support.
- Reversible live patching: Ksplice, kpatch, Linux livepatch.
- System transactions in an OS: TxOS (SOSP 2009); hardware and software transactional memory.
