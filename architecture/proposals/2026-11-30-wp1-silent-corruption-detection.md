# Proposal: continuous integrity monitoring and silent-corruption detection

- **Date:** 2026-11-30 · **Session:** wp1 (supervisor) · **Design doc:** export read in full; it carries no revision number, the Step 0 report says revision 63
- **Evidence tags:** [source] opened this session (citation given), [computed], [measured], [reasoned], [unverified] (recall; listed for the Prior-art session in section 11)

## 1. Status

Proposal. Owner decision pending. Nothing here is adopted, and nothing here changes a contract, a gate or the build plan. This proposal adds nothing to Gate 1, which stands as the owner refined it in D04. [source: `architecture/decisions/D04-gate1-refinements.md`] The owner asked for the write-up and for the work package 1 parts to be built as switchable prototypes; adoption stays the owner's call.

## 2. Problem and the finding it comes from

- The doc's recovery starts from a trap: "Faults trap to the supervisor before the OS can panic". ROLLBACK restores "from the last snapshot" and is rated "Low" risk. [source: doc, Recovery hypervisor → Traps, action menu]
- The doc's only non-trap detectors are ECC raising a machine check, and hash-named immutable slabs in the fabric, where "every fetched slab checks itself". [source: doc, Data encoding → Where control codes belong; Unified memory fabric] The fabric is outside work package 1. [source: doc, First work package]
- Audit C4: a fault that does not trap never starts ROLLBACK, and corruption older than the oldest retained checkpoint is restored, not repaired. It proposes K ≥ 2 checkpoint generations "sized from the measured detection latency" and gives no sizing rule. [source: audit C4]
- Audit H3 proposes injecting non-trapping faults and reporting detection coverage. [source: audit H3] With only trap detection, that coverage is whatever part of the injected faults happens to trap later; no mechanism is aimed at the rest. [reasoned]
- Audit A10 shows that which events trap depends on the ISA: RISC-V integer divide by zero returns a defined value and raises no exception. [source: audit A10, measured there as `M-lead-0004`; not re-run by me] This proposal uses the wording of the A10 correction proposal (itself a proposal; the lead session owns the audit): an architecturally defined result, no trap; a hazard only if the application consumes it unchecked.
- So the doc has no statement of which faults are detected by what, how late, and what follows when detection comes too late to roll back. This proposal supplies that statement and two detectors. [reasoned]

## 3. Proposal

### 3.1 Classify by observability

Observability is a property of a fault **together with** the ISA and the detectors deployed, not of the fault alone. [reasoned; audit A10 is the example]

| Class | Definition | Enters recovery through |
|---|---|---|
| O1 trapping | The architecture raises an exception at or near the faulty event | The doc's trap path |
| O2 detected-by-check | No trap; a deployed check compares state against redundant information and finds a mismatch, after latency L | A detection event (3.5) |
| O3 silent | No deployed mechanism observes it. Either masked (no effect on output) or silent data corruption (wrong output committed) | Nothing |

### 3.2 Which mechanism covers what

| Mechanism | Redundancy it uses | Covers | Does not cover | Latency L | Status |
|---|---|---|---|---|---|
| ECC + machine check | Stored check bits | Memory errors within the code's detection strength | Errors beyond that strength; logic, bus and register errors | At read | In the doc; needs hardware, so no Phase 1 prototype |
| Hash-named immutable slabs | Content hash in the name | Any change to an immutable slab | Mutable slabs | At fetch | In the doc; fabric, after Gate 1 |
| **Clean-page digest scrub** (3.3) | Digest taken at a checkpoint | A change, not made by a tracked guest write, to a page with a valid digest, if it is still present at the page's next first write or next scrub | Pages while dirty; corruption already present when the digest was taken; register and computation errors | ≤ m checkpoint intervals (3.6) | **wp1 prototype** |
| **Re-run and compare** (3.4) | A second execution | Transient errors in computation, registers or dirty pages that change the end-of-epoch state | Faults every replica shares (software bugs, shared design defects, defined-but-unintended results such as divide by zero); corruption already in the epoch's starting state or in clean pages both runs read; masked errors | One epoch plus the re-run | **wp1 prototype** |
| Control-flow and invariant checks | Structure known in advance (legal branch targets, stack bounds, data-structure invariants) | Errors that break a stated invariant | Errors that keep every stated invariant | Per check | Named; not built in wp1 |
| Workload output verifiers | Structure of the problem (a residual, a checksum against a fault-free run) | Wrong outputs the verifier can distinguish, including an unchecked divide-by-zero result | Wrong outputs inside the verifier's tolerance | At output | Contract layer's verifier interface; exp-framework |

[reasoned for every row; ECC detection strength and the prior systems behind each row are unverified, section 11]

### 3.3 Clean-page digest scrub

The doc already write-protects all guest memory at each checkpoint and takes the first write to each page as a second-stage fault. [source: doc, Making rollback cheap] So the supervisor already knows, per page, whether the guest wrote it since the checkpoint. That gives an invariant at no extra tracking cost:

- **S-1 Clean-page invariant.** A page whose digest was recorded at checkpoint *c* and which has taken no guest write through the second-stage tables since *c* must still hash to that digest. A mismatch is a corruption that did not come from a guest write: a memory fault, a device or host-side write, or a supervisor defect. [reasoned]
- **S-1a Check on first write.** The first-write fault handler verifies the page's digest *before* it copies the page and lets the write through. Without this, a corrupted clean page that the guest then writes becomes dirty, its corrupt content is what the checkpoint preserves, and the boundary scrub never sees it. Cost: one page hash per first write of a covered page. [reasoned]
- **Per-page lifecycle.** `UNTRACKED → BASELINED(c)` when a boundary records the digest; `BASELINED → DIRTY` on a first write that passes S-1a (the digest is then void); `DIRTY → BASELINED(c′)` at the next boundary, which re-digests. A corruption that lands while the page is `DIRTY` is baked into the next digest; that is the stated blind spot, not a defect. The declared-immutable set is baselined at the first boundary after the owner's policy activates it, since a kernel legitimately writes its own text and read-only data while it boots. [reasoned]
- **S-2 Declared-immutable set.** The owner's policy names regions that must not change at all (kernel text, read-only data). A guest write to such a region is itself an event, reported even though S-1 does not fire. A guest hint may add regions and may never remove one.
- **S-3 Verify before seal.** At a checkpoint boundary the scrub runs with the guest quiesced, before the new checkpoint is sealed and before held I/O is released. A mismatch blocks both.
- **S-4 Digests live with the supervisor**, in memory the guest cannot map. A corrupted digest produces a false alarm, which is the safe direction. [reasoned]
- **S-6 Stored copies are checked too.** Preserved checkpoint pages and the reference copy carry digests, verified when they are restored from; otherwise a rollback can restore corruption. [source: audit E, "Corruption inside a snapshot", proposes this]
- **S-5 A copy-on-write checkpoint holds no second copy of a clean page.** The snapshot and the live guest share it. So ROLLBACK alone cannot repair a clean-page mismatch. Repair needs a reference copy of the region (memory cost: the size of the covered set), or the action falls to RESTART or HALT. With a reference copy, the repair is: restore the page onto a different physical frame, roll back to the last sealed checkpoint (the corrupt content may have been executed since), and propose quarantine of the old frame. [reasoned; the doc already asks for different physical memory on re-run, Safety gates → Retry once, elsewhere]

Coverage can rotate: scrub the whole set every boundary (m = 1) or one m-th of it each boundary. The digest function is named by an algorithm id in each record; a short checksum suffices against random faults, a collision-resistant hash is needed if tampering is in scope. A b-bit digest misses a random corruption with probability about 2^-b. [reasoned]

**Manifest record** (type, version, length first, as the contract layer requires [source: doc, The contract layer]): `region_id`, guest-physical range, `class` (`declared-immutable` | `clean-since-checkpoint`), `declared_by` (`owner-policy` | `guest-hint` | `derived`), `alg`, `digest`, `checkpoint_seq`, `guest_writes_seen`, `reference_copy` (present or not).

### 3.4 Re-run and compare

For a sampled epoch (the interval between two checkpoints), the supervisor computes a state digest D1 at the end, re-executes the epoch from its starting checkpoint on a different core, computes D2, and compares before sealing.

- **State digest.** D = H(`alg` ‖ `mask_id` ‖ R ‖ n ‖ (g₁, d₁) … (gₙ, dₙ) ‖ q ‖ O), with fixed-width little-endian integers, where R is the architectural register record of each vCPU in the order the ISA binding fixes, with masked fields zeroed; (gᵢ, dᵢ) are the guest-physical page number and page digest of the n pages dirtied in the epoch, ascending by gᵢ; O is the q held output records (device id, length, bytes) in issue order. `mask_id` names the list of excluded non-deterministic fields (time and performance counters); two digests compare only under the same `alg` and `mask_id`. The page digests dᵢ are the ones the lifecycle in 3.3 needs anyway.
- **R-1 Same end point.** Both runs must stop at the same architectural point, defined by something deterministic such as a retired-instruction count, not by wall time.
- **R-2 Same inputs.** Every input that entered during the first run (interrupts, device data, time reads) is recorded and delivered at the same point in the second, or the epoch is run with input delivery deferred to its boundary. Without this, D1 ≠ D2 on fault-free runs and the comparison says nothing. [source: audit C5 for the divergence; reasoned for the consequence]
- **R-3 Two runs detect, they do not decide.** On D1 ≠ D2 neither run is known good. A third run breaks the tie, or the floor action applies.
- **R-4 Tolerance.** An exact compare suits deterministic engines only. Where a requirement allows uncertainty, the compare is "within the stated bound", which belongs to the uncertainty proposal.
- **R-5 Cost runs against principle 5.** The doc says "Verification must cost less than the computation it checks"; a re-run costs at least the computation. The doc also lists "redundant runs" among verifier options (open decision 10) and "Verification and redundancy" as a machine-chosen parameter. So re-run and compare is offered as a sampled or requirement-driven check, never a default, and whether it is admissible at all under principle 5 is an owner decision. [source: doc, Design principles; Adaptive execution; Open decisions]

State machine at a boundary: `RUNNING → QUIESCED → SCRUBBED → DIGESTED → [RERUN → COMPARED] → SEALED → OUTPUT_RELEASED → RUNNING`. A scrub or compare mismatch leaves the path at that state as `DETECTED`, emits a detection event, and seals and releases nothing.

### 3.5 Detection event

A detector observes and proposes; it never writes. Fields: `hdr` (type, version, length); `event_id` (monotonic per boot); `detector` (id; kind: `scrub-boundary` | `scrub-first-write` | `immutable-written` | `rerun-compare` | other); `class` (O1 | O2); `target` (kind: `page` with a guest-physical page number, or `epoch` with its starting checkpoint sequence number); `alg`; `expected`, `observed` (digests; for `rerun-compare`, D1 and D2); `last_passed_seq`, `detected_seq` (checkpoint sequence numbers of the last check this target passed and of the epoch in which it failed; they bracket the fault in time); `clean_generation_retained` (yes | no | not known: whether a checkpoint with sequence ≤ `last_passed_seq` is still held); `outputs_released_since_last_pass` (yes | no); `tolerance` (`exact`, or a bound reference from the uncertainty proposal); `reference_copy` (present | absent). Recovery code chooses the action from these fields under whatever authorization rule is in force.

### 3.6 Detection latency, checkpoint interval and K

Let checkpoints be sealed every T (at least T_min if the cadence varies), let K be the number of sealed generations retained, and let L be the time from corruption to detection. Rollback helps only if a retained checkpoint was sealed before the corruption, that is, if at most K − 1 checkpoints were sealed between corruption and detection.

- An interval of length L contains either ⌊L/T⌋ or ⌈L/T⌉ sealing instants. [computed]
- **Guaranteed recoverable:** ⌈L/T⌉ ≤ K − 1, that is **L ≤ (K − 1) · T_min**. Equivalently **K ≥ ⌈L_max / T_min⌉ + 1**. [computed]
- **Certainly not recoverable by rollback:** L ≥ K · T (L ≥ K · T_max if the cadence varies). [computed]
- **In between,** with the fault time uniform within an interval, P(recoverable) = (K·T − L) / T. [computed]
- K = 1, which is how the doc's "last snapshot" reads, guarantees recovery only for L = 0: a fault just before a checkpoint is sealed into it. K = 2 covers L ≤ T. [computed]
- **Boundary-aligned detectors under S-3 do better.** If every covered page is scrubbed at least every m-th boundary before sealing, then K ≥ m suffices, and for m = 1 the corruption never enters a sealed checkpoint. [computed]
- **Shortening the interval shrinks the window.** An adaptive or forced-early checkpoint (open decision 4; audit E, dirty-page explosion) lowers T_min. So retention is better stated in time: *keep the newest checkpoint sealed at or before now − W, and every newer one*, where W is the largest detection latency the owner wants covered. K then follows and is bounded by ⌈W/T_min⌉ + 1. [reasoned]
- **Memory:** each retained generation costs at most the pages dirtied in its interval, plus one register record. The doc's Snapshot register class holds one "shadow copy of architectural state at the last checkpoint", so K > 1 needs older register records kept elsewhere. [reasoned; source: doc, Register map]
- **Output commit bounds useful depth.** The doc releases held I/O at the next checkpoint. [source: doc, Making rollback cheap] Rolling back past a checkpoint whose outputs were released rewinds the guest behind what the outside world has seen. So only detectors with L inside one interval and S-3 ordering give *transparent* recovery. Deeper rollback recovers state but cannot recall output, and must be reported as such. [reasoned]

### 3.7 What cannot be detected without redundancy

A corruption that turns one valid state into another valid state is indistinguishable from a correct run to any observer holding no second source of information about what the state should be. Every detector in 3.2 works by comparing against redundancy: stored (ECC, digests), temporal or spatial (re-run), or analytical (invariants, verifiers). Coverage is bounded by the redundancy paid for. Specifically, with the two prototypes on: a flip in a legitimately written data page in a non-sampled epoch, a transient computation error in a non-sampled epoch, and any fault all replicas share remain O3. [reasoned]

**Coverage against overhead.** Scrub time per boundary ≈ (covered bytes / m) / hash throughput; as a fraction of the interval, divide by T. Illustration with assumed inputs, not measurements: 32 MiB at 500 MiB/s is 64 ms, 6.4% of a 1 s interval. [computed] Re-run on a fraction p of epochs costs at least p extra epochs of compute, one extra copy of the dirty set, and one epoch of added output delay on sampled epochs, for an expected coverage of at most about p of the transient computation faults that are not masked. [reasoned] Verify-before-seal also lengthens the time output is held, which counts against the I/O delay budget of open decision 4. [reasoned] All of these are to be measured; none has been.

## 4. Work package 1 prototype, and what is out of scope

| Switch (supervisor boot parameter) | Values | Default |
|---|---|---|
| `SQ0_SCRUB` | `doc` (no scrub) · `report` (scrub and log, never block) · `enforce` (S-3) | `doc` |
| `SQ0_SCRUB_ROTATE` | m ≥ 1 | 1 |
| `SQ0_RERUN_COMPARE` | `doc` (re-run only after a trapped fault, no digest) · `report` · `enforce` | `doc` |
| `SQ0_RERUN_PERIOD` | N ≥ 1: every N-th epoch is compared (read only when the compare is on) | 1 |
| `SQ0_CKPT_GENERATIONS` | K ≥ 1 | 1, the doc's "last snapshot" |

wp1 builds under `implementation/supervisor/`: the manifest and detection-event records, the scrub over the guest kernel's text and read-only data at checkpoint boundaries, the state digest and compare, K-generation retention, and per-stage timing. In `enforce`, until the owner sets a policy, the prototype's fixed response is: scrub mismatch with a reference copy → the S-5 repair; without one → HALT; compare mismatch → one third run, then HALT if no two digests agree. With all four switches at their defaults the supervisor behaves as the doc writes it, apart from fault routing, which is a separate switch whose approved default is rollback first (D10). Every run logs to the wp1 measurement log: covered bytes, scrub time, digest time, re-run time, mismatches, guest writes into the declared set.

Prototype shortcuts, each a prototype limit and not part of the proposed contract:
- The covered set is found from one guest kernel build's symbols. Legitimate runtime rewriting of kernel text (jump labels, tracing, alternatives) is expected [unverified, section 11]; the prototype counts such writes and re-digests, and disables the features it can in the guest config.
- One vCPU; during compared epochs external and timer interrupts are deferred to the boundary, and the epoch ends at a marker the test workload issues. R-1 and R-2 in general need instruction counting and input recording, which wp1 does not build.
- "A different hart" under an emulator is another host thread running the same emulated design, so the compare exercises the mechanism and says nothing about real per-core defects. [source: audit A6]
- No ECC and no machine checks exist in the prototype. Timing is taken without hardware acceleration [source: Step 0 report §2], so absolute overheads are not representative; ratios and instruction counts are reported beside wall time.
- The reference copy is a second in-memory copy of the covered set.

Out of wp1 scope:

| Item | Owner |
|---|---|
| Observability classes, S-1 to S-5, R-1 to R-4, the records and the retention rule as a specification with test vectors; whether any of it enters a contract | Formal architecture (`architecture/spec`, `architecture/contracts`) |
| The independent injector for non-trapping faults (flips in clean pages, dirty pages and registers, made from outside the supervisor); workload output verifiers; coverage and overhead analysis; held-out fault sets | Experimental framework |
| State digests and verifier hooks for the emulated engines; compare-within-bound for non-exact engines | Reference implementation (`implementation/eca`) |
| Who may change the declared-immutable set, the covered latency W and the sampling rate; trust in a detector found defective | Recursive evolution (`architecture/governance`) |
| Control-flow and invariant checks; record/replay of inputs; multi-vCPU compare | Named here; no wp1 prototype |

## 5. How it would be tested, and what would falsify it

1. **Scrub detection.** The independent injector flips bits in clean covered pages, bypassing the second-stage tables. Any flip still present at a boundary and not reported falsifies S-1 as implemented; so does a flip followed by a guest write to the same page that is not reported at that write (S-1a).
2. **Scrub false positives.** Fault-free runs must report zero mismatches. Any mismatch means writes reach guest memory unseen by the second-stage tables (audit C5 names emulator-side device writes as one such path [source: audit C5]) or the covered set is wrong.
3. **Stated blind spots.** Flips in dirty data pages must *not* be caught by the scrub. If the report shows otherwise, the coverage accounting is wrong.
4. **Compare detection and divergence.** Inject register and dirty-page flips mid-epoch; report the detected fraction and the masked fraction separately. On fault-free runs, the D1 ≠ D2 rate must be zero; a non-zero rate falsifies the prototype's determinism assumptions.
5. **Common mode.** A divide by zero and a deterministic software bug must produce D1 = D2. This confirms the stated limit; an output verifier must be what catches them.
6. **Latency relation.** Delay detection by a controlled L and sweep K and T. Observed recoverability must match 3.6: always for L ≤ (K − 1)T, never for L ≥ KT, and the stated fraction in between; and for the rotating scrub, always with K = m. A mismatch falsifies the derivation or the retention code.
7. **No second copy.** With the reference copy disabled, a clean-page mismatch must not be reported as repaired by ROLLBACK.
8. **Overhead.** Scrub and compare cost against a budget the owner sets. Exceeding it is evidence against that setting on that path.

## 6. Costs and risks

- **Checkpoint pause grows** by the scrub time, with the guest quiesced. To be measured. [unverified until measured]
- **Re-run at least doubles compute** on sampled epochs and delays their output by about one epoch. To be measured.
- **Memory:** K generations of dirty pages, a reference copy of the covered set, and digests.
- **False alarms** from legitimate kernel text rewriting or missed write tracking could turn a healthy system into rollbacks or halts. `report` mode exists to measure this before anything is enforced.
- **False assurance.** A passing scrub says nothing about mutable data or computation. Coverage must be reported per fault location, never as one number.
- **A detector is new trusted code**, and a defective one can deny service. Its size and its fault-free alarm rate are to be reported.

**The hardest objection.** These two detectors may be aimed at the wrong place. On the hardware the doc targets, ECC already watches the memory the scrub covers, and at read time, not at a boundary; kernel text and read-only data are a small part of the state, and most of what can go silently wrong is in mutable data and computation. For those the only general detector offered here is re-run and compare, which costs at least the computation it checks (R-5), and which needs determinism that an unmodified multi-core guest with real devices does not have without input recording, which wp1 does not build. So the prototype could end as a scrub that duplicates ECC and a compare that works only on a one-vCPU toy. What can be said for it: the scrub also sees writes that bypass write tracking (host-side, device, supervisor defects), which ECC accepts as valid data, and errors beyond the code's strength; and the classification, the latency relation and the per-location coverage table are needed whichever detectors are chosen. This does not answer the objection. If injection shows the residual silent class is dominated by mutable data and computation, the evidence would favour spending on output verifiers and invariant checks and stopping at `report` mode here. [reasoned]

## 7. Interaction with the other wp1 proposals

| Proposal | Interaction |
|---|---|
| Authorization framework | Detectors are observation sources and proposers. A detection event opens the event an action request must name; repair, rollback depth and quarantine go through the monitor. A fault no detector sees never reaches it |
| ISA-independent repair language | Unaffected by detection, with one constraint: an applied PATCH is a legitimate change to a declared-immutable region, so the patch path must re-baseline the digest and reference copy in the same step |
| Uncertainty framework | Supplies the bound kinds for R-4 and for reporting coverage as a probability with its derivation (`measured` from injection, not `claimed`) |
| Transactional framework | Scrub, digest, compare, seal and output release are one commit sequence. That proposal should own the sequence; this one supplies two of its checks and the retention rule |
| Test and production parity | The same detector code and covered-set definition in evaluation and live. Injection-measured coverage holds only for the configuration that was measured |
| A10 divide-by-zero correction | Uses that wording: a defined result, no trap, a hazard only if consumed unchecked. In this taxonomy it is not a hardware fault and re-run will not flag it; only invariant checks or output verifiers can |

## 8. Limits it runs into (candidate limits-register entries)

Candidates only. The first three refine the audit's proposed L1 to L3 and should be merged with them, not filed beside them.

| Entry | Category | What it rules out | What it rests on, and what stays open |
|---|---|---|---|
| Detection needs redundancy | Mathematical result (argument in 3.7; formal statement owed by Formal architecture) | Detecting a corruption that maps one valid state to another with no redundant information about the intended state | Indistinguishability. Sidestepped only by paying for redundancy: stored, repeated or analytical |
| Detection latency against retention and output commit | Engineering constraint (current) | Guaranteed rollback recovery when L > (K − 1)·T_min, and any rollback recovery when L ≥ K·T_max; transparent recovery once the affected output has been released | Finite retention; never recalling released output. Open: time-based retention, verify-before-seal detectors, compensating actions |
| Common-mode faults under replication | Engineering constraint (current) | Detecting by re-execution a fault every replica shares | Identical code and design on every replica. Open: diverse implementations or engines, output verifiers |
| Comparison needs determinism | Engineering constraint (current) | Exact state comparison across runs with unrecorded inputs | Non-deterministic inputs. Open: record/replay, input deferral, compare-within-bound |
| Copy-on-write holds one copy of clean pages | Engineering constraint (current) | Repairing a corrupted unmodified page from the checkpoint that shares it | Sharing is what makes the checkpoint cheap. Open: reference copies, hash-named refetch from the fabric |
| Baseline scrubbing is blind to mutable data | Engineering constraint (current) | Detecting corruption of legitimately written memory by digest against a baseline | No expected value exists for data the guest may change. Open: ECC, application checksums, re-run |

## 9. Doc edits proposed

Departures from the doc, each an owner decision and none taken here: detection by check beside detection by trap (Edit 2); more than one retained checkpoint, against "the last snapshot" and the single Snapshot register copy (Edit 1, question 3); a verification step before held I/O is released, which lengthens the hold (Edit 3, open decision 4); a check that costs as much as the computation, against principle 5 (R-5, question 6); "every fault" narrowed to "every detected fault" (Edit 4).

**Edit 1.** Recovery hypervisor → action menu, ROLLBACK row. Current: "Restore registers and memory from the last snapshot and re-run" · "The fault may be transient: a bit flip, a peer timeout" · "Low".
Replacement: "Restore registers and memory from a retained checkpoint sealed before the fault, and re-run" · "The fault may be transient and was detected within the retained window" · "Low when the fault is detected inside the retained window; no help for a fault that is never detected". This overlaps the audit's proposed J6; the owner would pick one wording.

**Edit 2.** Recovery hypervisor → Traps. Current first sentence of the section: "Faults trap to the supervisor before the OS can panic, and the supervisor picks from six actions ranked from safest to riskiest."
Replacement: "Faults reach the supervisor by a trap or by an integrity check that finds a mismatch, and the supervisor picks from six actions ranked from safest to riskiest. Which faults trap depends on the instruction set; a fault that neither traps nor fails a check is silent, and the coverage of each check is measured and reported."

**Edit 3.** Recovery hypervisor → Making rollback cheap. Current: "At each checkpoint the hypervisor copies the registers into the snapshot CSRs and write-protects guest memory in the nested page tables."
Replacement: the same sentence, followed by: "Before sealing a checkpoint and releasing held I/O, it verifies that pages the guest has not written still match their recorded digests. It keeps enough checkpoint generations to cover the longest detection latency the owner chooses."

**Edit 4.** Design principle 7. Current: "Every fault has a defined recovery path at every scale." Replacement: "Every detected fault has a defined recovery path at every scale, and what each layer can and cannot detect is stated."

## 10. Open questions for the owner

1. **Build both detectors beside the default?** Recommend yes, `report` mode first, so false-alarm and overhead numbers exist before anything blocks a checkpoint.
2. **Keep a reference copy of the covered set in Phase 1?** Recommend yes; it is the only repair source before the fabric exists, and its memory cost is expected to be small next to guest memory [unverified; to be measured].
3. **State retention as a count K or as a covered latency W?** Recommend W, with K derived, so adaptive cadence cannot silently shrink the window.
4. **What happens on a detection too late for transparent rollback?** Recommend no automatic deep rollback: report it with the event's evidence and apply the doc's floor, HALT, until the owner sets a policy.
5. **How should Gate 1 evidence report non-trapping faults, now that D04(c) has adopted audit H3?** Recommend a per-location coverage table (clean page, dirty page, register, common mode) with the switches stated, never one percentage. This adds a reporting format only; Gate 1 stands as refined by D04.
6. **Is re-run and compare admissible given principle 5, and at what sampling rate?** Recommend building it as a measured, off-by-default prototype and deciding from the overhead and coverage curves; no rate is recommended before they exist.
7. **Guest kernel features that rewrite text.** Recommend disabling them in the Phase 1 guest config and labelling that a prototype limit; handling them properly is a later design item.

## 11. Prior art to verify (for the Prior-art session)

All [unverified], from recall; none was opened this session, and no novelty is claimed.

- Output commit and epoch checkpointing: Remus (NSDI 2008); COLO (output comparison between replicas).
- Silent data corruption from defective cores: "Cores that don't count" (HotOS 2021); "Silent Data Corruptions at Scale" (Meta, 2021).
- Redundant execution: lockstep and dual or triple modular redundancy; software schemes such as EDDI and SWIFT; redundant multithreading.
- Memory patrol scrubbing with ECC; SECDED detection strength (corrects one bit, detects two, may miss more).
- Kernel integrity monitoring from below the OS: Copilot, SecVisor, HyperSafe.
- Control-flow integrity (Abadi et al., 2005); algorithm-based fault tolerance (Huang and Abraham, 1984).
- Deterministic record and replay: ReVirt; rr.
- Masked-fault fractions: architectural vulnerability factor (Mukherjee et al., 2003).
- Linux runtime text patching on RISC-V (jump labels, ftrace, alternatives) and what stays writable after boot.
- RISC-V M-extension divide-by-zero results (the specification table; the audit measured the behaviour).
