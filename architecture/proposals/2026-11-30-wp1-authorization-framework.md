# Proposal: one independently enforced authorization path for every state-changing action

- **Date:** 2026-11-30 · **Session:** wp1 (supervisor) · **Design doc:** export read in full; it carries no revision number, the Step 0 report says revision 63
- **Evidence tags:** [source] opened this session (citation given), [computed], [measured], [reasoned], [unverified] (recall; listed for the Prior-art session in section 11)

## 1. Status

Proposal. Owner decision pending. Nothing here is adopted, and nothing here changes a contract, a gate or the build plan. This proposal adds nothing to Gate 1, which stands as the owner refined it in D04. [source: `architecture/decisions/D04-gate1-refinements.md`] The owner asked for the write-up and for the work package 1 parts to be built as switchable prototypes; adoption stays the owner's call.

## 2. Problem and the finding it comes from

- The doc says Square 0 keeps phase 04's five safety gates, limits the supervisor to a six-action menu, checks every patch before the write, and logs every action with the state before and after. [source: doc, Recovery hypervisor → Safety gates; Supervisor NPU → Bounded authority]
- [Details of an unresolved upstream issues (audit A1, A2) are kept in the project's private repository.]
- The doc names several other state-changing actions, each with its own stated safeguard and no common enforcement point: Tier 1 weight swaps (owner-signed, previous generation kept), contract rollout (staged, reversible), quarantine (reversible). [source: doc, Bounded authority; Toward self-improving contracts; Safety gates]
- So the property "a learned or guest-influenced component cannot cause a write the owner's policy forbids" currently rests on each proposer behaving. Principle 8 asks for the opposite split: mechanisms that act and check are exact and deterministic, policies learn. [source: doc, Design principles 8] [reasoned]

## 3. Proposal

### 3.1 Rule

Every action that changes machine state goes through one **authorization monitor**. A proposer (Tier 1 rules, Tier 1 model, Tier 2, the coordinator, an owner console) never writes. It emits a request. The monitor re-derives every precondition from state it observes itself, checks the request against an owner-signed policy, logs its intent, performs the write, and logs the outcome. Anything not explicitly allowed is denied.

Action classes covered: the recovery menu (PASS, ROLLBACK, RESTART, JMP, PATCH, HALT), Tier 1 weight swap, contract-version rollout stage changes, quarantine and its reversal, and changes to the monitor's own policy (3.6).

### 3.2 Invariants

- **I-1 Complete mediation.** No write to a protected object happens outside the monitor. Protected objects: guest memory, vCPU state, partition lifecycle, loaded weights, active contract versions, the quarantine set, the policy.
- **I-2 Deny by default.** A request with no matching policy rule, a malformed or unknown-version request, or a request the monitor cannot fully evaluate is denied.
- **I-3 Own observations.** The decision uses only predicate values the monitor derived. Claimed preconditions in the request are compared and logged, never used to permit. The same holds for who is asking: the proposer class the policy is matched against is the one the monitor bound to the submission channel when it created that channel, not the `proposer` field of the request; a mismatch is a denial.
- **I-4 Unknown is unsafe.** A predicate the monitor cannot derive counts as a present hazard.
- **I-5 Monotone hints.** A hint can remove actions from the allowed set. It can never add one. The floor action (I-9) is not in the allowed set: a hint can therefore cause the floor, and that is the one state change a hint can bring about (the denial-of-service cost in section 6).
- **I-6 Log before write.** The intent record is appended before the write. "Appended" means stored in monitor-owned memory that no proposer and no guest can write and that survives failure of every guest; whether it must also survive loss of the supervisor itself is a policy parameter (`log_durability`), because that choice sets the latency cost. If the append fails, the request is denied. The floor action is the one exception: it is performed even when it cannot be logged, since otherwise a full log would leave a pending fault with no permitted outcome.
- **I-7 Atomic check and write.** Derivation and write happen with the target quiesced (for guest memory and vCPU state: all vCPUs of that guest stopped), so the checked state is the written state. [reasoned; audit A6 gives the SMP requirement]
- **I-8 Bound requests.** A request names an event the monitor itself issued (a fault event or an epoch). Requests for a closed or unknown event are denied, so a stale or replayed request cannot act.
- **I-9 Defined floor.** In the fault path a denial cannot mean "do nothing", because a fault is pending. When no requested action is allowed, the monitor performs the policy's floor action itself and logs it as monitor-initiated. "Floor" is this proposal's term; the doc's nearest equivalent is HALT, whose "Use when" reads "Any safety gate fails". [source: doc, action menu] Outside the fault path, denial means no state change.

### 3.3 Records

Both records follow the doc's contract-layer rule: type, version and length first, unknown safe-to-ignore fields skipped. [source: doc, The contract layer → Self-describing and versioned] Any field that affects the decision is must-understand. [reasoned; audit C10 proposes this rule for the contracts, it is not in the doc] No field is free text.

**Action request**

| Field | Content |
|---|---|
| `hdr` | record type, version, length |
| `req_id`, `event_id` | proposer's request number; the monitor-issued event it answers |
| `proposer` | id, class (`rules`, `tier1-model`, `tier2`, `coordinator`, `owner`), generation of its weights or code; advisory, checked against the channel binding (I-3) |
| `action` | action code and typed parameters (for PATCH: template id and operands if the repair-language proposal is adopted, otherwise the replacement bytes) |
| `target` | partition, vCPU, object or address range |
| `claimed` | list of (predicate id, claimed value); advisory |
| `deadline` | latest decision time useful to the proposer; advisory. The deadline that triggers the floor is the event's, set by policy (3.7) |

**Decision record**

| Field | Content |
|---|---|
| `hdr`, `req_id`, `event_id`, `seq`, `prev_hash` | header, links, log sequence number, hash of the previous record |
| `decision` | `ALLOW`, `DENY` or `FLOOR`, with a reason code |
| `policy` | policy id, version, hash, index of the matching rule (or none) |
| `derived` | per predicate: value, source class, derivation |
| `hints` | per predicate: raised or not, and by whom |
| `effective` | per predicate: the value used |
| `disagree` | predicates where `claimed` differs from `derived`; `hint_decisive` when a hint alone changed the outcome |
| `independence` | the level from 3.5 that held for this decision |
| `before`, `after` | digests of the target state; `after` absent on `DENY` |
| `outcome` | `COMMITTED`, `ABORTED` (write or read-back failed) or `NOT_ATTEMPTED` |

### 3.4 Precondition lattice and hint composition

Every precondition is written as a **hazard predicate** whose safe value is `ABSENT`. Positive conditions are restated as hazards (for example "target is not marked patch-tolerant", "signature does not verify").

- Derived value `d ∈ {ABSENT, UNKNOWN, PRESENT}`, ordered `ABSENT < UNKNOWN < PRESENT`.
- Hint value `h ∈ {NONE, RAISE}`. A hint has no way to say "absent".
- Effective value `e = PRESENT` if `h = RAISE`, else `d`.
- Decision projection: `unsafe(e)` is true unless `e = ABSENT`. `UNKNOWN` and `PRESENT` decide alike and are logged apart.
- A policy rule may only require hazards to be `ABSENT`. It may not require a hazard to be present. Then, for hazard vectors `e ≤ e'` (componentwise), `Allowed(e') ⊆ Allowed(e)`, and since a hint only moves `e` upward, I-5 holds by construction. [reasoned]
- Consequence: phase 04's `extable` hint, which leads to PASS, cannot be honoured as a hint. [source: audit A7 says `extable` reaches the model as a hint field] The monitor must find the exception-table entry itself, or the predicate is `UNKNOWN`. [reasoned]

Each derived value carries a **source class**, because not every observation is equally hard to forge:

| Source class | Example | Who can falsify it |
|---|---|---|
| `arch` | trapped privilege mode, cause, decoded instruction class | nobody below the monitor can make it misstate the machine; the guest may still have chosen the value, and instruction bytes in unsealed pages are guest-written (follow-up, section 6) |
| `guest-memory` | guest kernel data the monitor reads (preemption count, stack bounds, exception table) | a buggy or hostile guest kernel |
| `hardware-context` | the doc's fault-context registers, "lock and interrupt state" filled by hardware [source: doc, Register map] | hardware faults; for lock state it depends on how hardware learns that a lock is held, which the doc does not say [reasoned] |
| `hint` | guest-supplied, typed, bound to one event, expires with it | any guest code that can issue it |

The policy states, per predicate, the weakest source class it accepts as `ABSENT`. Starting predicates: the doc's five gates (lock held, interrupt context, instruction side effects, stack invalid, incomplete view), the doc's proposed patch-tolerance mark, patch-policy violation, signature invalid, previous generation not retained, snapshot integrity failure. [source: doc, Safety gates, Bounded authority; audit A3, E]

### 3.5 What "independent" means

The claim must not be stronger than the isolation that backs it. Four levels, recorded in every decision:

| Level | Holds when | Defends against |
|---|---|---|
| I0 | the proposer performs its own write | nothing |
| I1 logical | separate code unit; sole holder of the write primitives, checked at build time; reads only the request record and its own observations | a proposer that is wrong |
| I2 isolated | the proposer runs in a domain that cannot map the monitor's code, state, policy or log; requests cross a queue | a proposer that is compromised |
| I3 separate authority | I2, and the monitor's code and policy change only through a higher-authority path than any proposer's update path (foundational rule 12) | a proposer that can update itself |

[reasoned] A monitor sharing a privilege domain with its proposer reaches I1 at most. Rules compiled into the hypervisor are I1. Tier 2 reaches I2 only if it is deprivileged behind a queue as audit C15 proposes. [source: audit C15]

### 3.6 Policy

An allowlist the owner signs. Each rule: action code, target class, proposer classes allowed, hazards that must be `ABSENT` with minimum source class, parameter constraints, rate limit, scope. The policy also carries, per event class, the floor action and the decision deadline. A request is allowed if and only if at least one rule matches it with every condition true; rules are tried in file order and the first such rule is the one recorded. There are no deny rules and no rule priorities, so adding a rule can only widen and removing one can only narrow. The monitor verifies the signature at load and refuses an unsigned or unverifiable policy, falling back to a built-in policy that allows only PASS-as-the-doc-defines-it and the floor. Replacing the policy is itself an action whose rule requires the owner's signature, so no proposer can widen its own authority. [reasoned; follows the doc's foundational rule 12 and Bounded authority]

### 3.7 Interface and monitor state machine

Three entry points; the first and third are callable only by the monitor's own trap and timer code.

| Call | Semantics |
|---|---|
| `open(event_class, target) → event_id` | Issued by the monitor when it takes a fault or starts an epoch. Quiesces the target (I-7), starts the policy's deadline for that event class, and fixes the set of channels allowed to answer |
| `submit(channel, request) → decision record` | Synchronous. One request is in flight per event; a proposer may submit again after a `DENY` until the event closes |
| `close(event_id)` | On the first `COMMITTED`, or at the deadline. At the deadline in the fault path the monitor performs the floor. Releases the target |

Each predicate is registered with one derivation function `derive(pred_id, event) → (value, source_class)`. It must be total, bounded in time by a figure stated in the policy, and free of writes to protected objects. A read error, a timeout or an out-of-range result yields `UNKNOWN`. Only the predicates named by rules that otherwise match the request are derived.

Per request: `RECEIVED → PARSED → MATCHED → DERIVED → DECIDED → INTENT_LOGGED → WRITTEN → READ_BACK → COMMIT_LOGGED`

- Any failure before `DECIDED` gives `DENY`. A failed intent log gives `DENY`. Denials are logged when the log accepts them.
- A failed write or read-back gives `ABORTED`, restores the `before` state where a copy exists, then applies the floor.
- In the fault path, an event that reaches its deadline with nothing committed goes to `FLOOR`.

## 4. Work package 1 prototype, and what is out of scope

**Switch:** `SQ0_AUTHZ`, a boot parameter of the supervisor.

| Value | Behaviour |
|---|---|
| `doc` (default) | The doc's fault path as written: the chosen action passes the patch verifier and is applied by the fault-path code; actions are logged. Where the default takes its gate flags from is settled by the owner's decision on the audit's A1 doc edit, not by this proposal. Fault routing order is a separate switch whose approved default is rollback first (D10); `SQ0_AUTHZ` does not change it |
| `shadow` | As `doc`, and the monitor evaluates every action and writes decision records without enforcing. Gives disagreement and overhead data at no behavioural risk |
| `enforce` | This proposal: the monitor is the only caller of the guest-memory and vCPU-state write primitives in the fault path |

wp1 builds, under `implementation/supervisor/`: the monitor for the actions wp1's build plan contains (PASS, PATCH, HALT, ROLLBACK), the request and decision records, the lattice, a policy file with signature check, the hash-chained log, and a build-time check that no other code references the write primitives.

Prototype shortcuts, each a prototype limit and not part of the proposed contract:
- The monitor runs in the same privilege mode as the Tier 1 rules, so decisions record I1.
- The owner key is a file. [source: audit S3]
- `guest-memory` sources depend on one guest kernel build's layout. `hardware-context` sources do not exist in Phase 1.
- Timing is taken under an emulator without hardware acceleration [source: Step 0 report §2], so absolute latencies are not representative.

Out of wp1 scope:

| Item | Owner |
|---|---|
| Record schemas, lattice and invariants as a specification with test vectors; whether this becomes part of a contract | Formal architecture (`architecture/spec`, `architecture/contracts`) |
| Independent before/after state checker, property tests, injectors that make a source underivable or lie in a hint, overhead measurement | Experimental framework (`implementation/harness`) |
| Coordinator emitting requests for commit and rollout actions | Reference implementation (`implementation/eca`) |
| Who may sign policy, how the policy and monitor evolve, the regress in section 8 | Recursive evolution (`architecture/governance`) |
| Weight-swap, contract-rollout, RESTART, JMP and quarantine enforcement | Records defined here; no wp1 prototype until wp1 builds those actions |

## 5. How it would be tested, and what would falsify it

1. **Mediation.** An observer outside the supervisor (the harness, from the emulator side) diffs guest memory and vCPU state across every fault and matches each change to a `COMMITTED` record. One unmatched change falsifies I-1.
2. **Monotonicity.** Exhaustive over five three-valued gates and five hint bits: 3^5 × 2^5 = 7,776 cases per action. [computed] Any case where a hint enlarges the allowed set falsifies I-5. Over all ten starting predicates it is 3^10 × 2^10 = 60,466,176 cases per action [computed], still exhaustive.
3. **Lying proposer.** A test proposer requests every action claiming all hazards absent, under every hazard state. Any `ALLOW` the policy forbids falsifies I-3.
4. **Lying hint.** The hint record has no encoding for "absent", so a hint that declares a hazard absent must be rejected as malformed and change nothing. Related but distinct: the audit's no-hint variant of each trigger (H2), where the verdict must be reached with no hint at all; D04(b) made those variants part of Gate 1. [source: audit H2; D04]
5. **Fail-closed.** Make each source unreadable in turn; the predicate must become `UNKNOWN` and PATCH must be denied.
6. **Log failure and stale request.** Fill or break the log; replay an old request. Both must deny.
7. **Usefulness.** Count how often each predicate is `UNKNOWN` on the fault suite. If the suite's patchable cases can never be allowed because required hazards are never derivable, the proposal as specified blocks the repairs Gate 1 counts on, and that is evidence against it or for better sources.
8. **Overhead.** Section 6. A budget the owner sets; exceeding it is evidence against putting the monitor on that path.

## 6. Costs and risks

- **Hardest objection.** For the gates that matter most (lock held, stack valid), the only Phase 1 source is guest memory written by the kernel that just faulted. "Own observations" then means the monitor reads the guest's claim itself, not that the claim is independent of the guest. If the policy accepts that source, a corrupted kernel can still present a hazard as absent; if it does not, those predicates are always `UNKNOWN` and no PATCH or JMP rule that requires them can match, leaving PASS, ROLLBACK and HALT. (An earlier version said "PASS-or-HALT with no repairs"; ROLLBACK needs none of these predicates, and a repair can instead rest on an owner-signed marking. See the follow-up below.) The monitor also cannot judge whether an allowed PATCH is semantically right (the limits register's Rice entry); it bounds who may write what, not whether the write was wise. So the proposal relocates trust into the policy and the derivation code. It removes trust in the proposer; it does not remove trust in the guest's data. Test 7 measures how much is left. [reasoned]
- **Follow-up to the hardest objection.** `2026-11-30-wp1-authorization-guest-trust.md` takes this objection on. Its findings that bear on this file: (a) guest memory is not only forgeable, it is the wrong datum: on the example guest a held mutex leaves the preemption count unchanged, so "lock absent" is not derivable even from an honest kernel; (b) I-5 should cover all guest-derived data, not only hints: guest data may raise a hazard and never establish `ABSENT` (its invariant G-1); (c) PATCH and JMP are then granted only on an owner-signed, hypervisor-sealed marking, inside a transaction; (d) each derived value carries a trust level TL0-TL4, which refines the source classes of 3.4. It changes the recommendation in question 3. A review of that file adds three points that touch this one: (e) 3.4's single rule-condition form ("require `ABSENT`") cannot express a guest veto on a hazard the monitor can never derive as `ABSENT`; it proposes a second form, "not raised", and the monotonicity argument and test 2 then run over both; (f) I-7's "all vCPUs stopped" does not make the checked state the written state while device writes are in flight or the hart's cached translation differs from the page tables (its section 3.5); (g) I-6's "failed append is a denial" plus I-9's floor lets guest-driven log volume force the floor, across partitions if the log is shared (its R-8). [reasoned; proposal, nothing adopted]
- **PASS volume.** Every fault the supervisor takes and hands back becomes a mediated, logged action under `enforce`. How many that is depends on which exceptions are delegated to the guest; to be measured.
- **Latency on the fast path.** The doc targets Tier 1 under 10 µs. [source: doc, Supervisor NPU] Derivation reads guest memory and the log write must be durable first. To be measured per stage (parse, derive, decide, log, write, read-back), in `shadow` and `enforce`, with instruction counts beside wall time because of the emulator. [unverified until measured]
- **Stop-the-world cost** of I-7 on multi-vCPU guests. To be measured.
- The remaining bullets are [reasoned] unless tagged.
- **More HALTs.** Fail-closed turns every underivable predicate into a denial. The UNKNOWN rate is the main risk to usefulness.
- **Denial of service through hints.** A raised hint can force the floor. [source: audit C14] Mitigations in the record and policy: hints bound to one event, per-source rate limits, `hint_decisive` logged. The trade-off stays open (question 5).
- **A second place to be wrong.** The monitor and policy are new trusted code. Its size is to be reported.
- **False assurance.** I1 does not stop a compromised proposer. The `independence` field exists so logs do not overclaim.
- **Forged guest state.** `guest-memory` sources can be corrupted by the kernel being repaired.

## 7. Interaction with the other wp1 proposals

| Proposal | Interaction |
|---|---|
| ISA-independent repair language | The request's PATCH parameters become template id plus operands; the monitor checks parameters, deterministic code emits bytes. Without it the monitor checks bytes against the patch policy |
| Silent-corruption detection | Detectors are observation sources and proposers of quarantine. The monitor's read-back is itself a small detector. A fault that never produces an event never reaches the monitor: authorization bounds actions, not detection |
| Uncertainty framework | `UNKNOWN` and the source classes should map onto its bound kinds and derivations (audit B5 proposes `unknown` and `claimed`/`measured`) so one vocabulary serves both |
| Transactional framework | Intent log, write, read-back and commit log are one transaction. That proposal should own the mechanism; this one owns who may open a transaction |
| Test and production parity | One policy artifact and one monitor binary in evaluation and live. Audit A3 is the case this prevents |
| A10 divide-by-zero correction | No trap means no event and no request. The per-ISA fault-class table that correction proposes determines which events can exist; this proposal is unaffected by the wording |

## 8. Limits it runs into (candidate limits-register entries)

Candidates only; filing them is a separate step under `architecture/limits-register/proposals/`.

| Entry | Category | What it rules out | What it rests on, and what stays open |
|---|---|---|---|
| Guest-semantic observation | Engineering constraint (current) | Deriving guest-level facts such as "a lock is held" from outside the guest, for an arbitrary guest, without guest cooperation or layout knowledge | The observer sees bytes, not meaning. Open: hardware fault-context registers, attested typed hints, guests built to expose the facts |
| Same-domain independence | Engineering constraint (current) | Protecting a monitor from a compromised proposer that shares its privilege domain | Shared address space and privilege. Open: deprivileged proposers, a lower privilege level for the monitor, hardware enforcement |
| Check-to-write atomicity | Engineering constraint (current) | Authorizing a write to a running target without quiescing it | Concurrent mutation between check and write. Open: versioned or transactional targets |
| Authorization regress | Mathematical impossibility, as an instance of the audit's proposed L6 (not yet filed) | A monitor that authorizes changes to itself with no outside authority | Self-certification. Sidestepped by a smaller or external trust base and owner approval |

All four rows are [reasoned]. The existing entries "Rice's theorem and the halting problem" and "Per-operation decision overhead" already bound what the policy can check and what mediation may cost. [source: doc, Limits register]

## 9. Doc edits proposed

**Edit 1.** Supervisor NPU → Bounded authority. Current: "It can only issue actions from the menu under Recovery hypervisor, and every patch passes a static verifier before it is written."
Replacement: "It can only request actions from the menu under Recovery hypervisor. A separate authorization monitor re-derives every precondition from state it observes itself, checks the request against a policy the owner signed, and performs the write. Anything the policy does not allow is denied. Every patch still passes a static verifier before it is written."

**Edit 2.** Same list. Current: "Every action is logged to the core guest (see Operating system) with the state before and after."
Replacement: "Every request and decision is logged to the core guest (see Operating system): the intent before the write, the outcome after it, with the state before and after and the preconditions the monitor derived."

**Edit 3.** Recovery hypervisor → Safety gates. Current: "Square 0 keeps all five and adds two rules:"
Replacement: "Square 0 keeps all five as hazard checks the authorization monitor derives itself. A hazard it cannot derive counts as present. A guest hint can raise a hazard and can never lower one. Square 0 adds two rules:"
This overlaps the audit's proposed edit J4; the owner would pick one wording.

**Edit 4.** Recovery hypervisor → action menu, HALT row, "Use when". Current: "Any safety gate fails". Replacement: "Any safety gate fails, or no requested action is authorized".

## 10. Open questions for the owner

1. **Build `enforce` and `shadow` beside the default?** Recommend yes; run `shadow` first to get disagreement and overhead numbers before any enforcement result is reported.
2. **Where does this live in the architecture: a seventh contract, part of the coordinator protocol, or a specification beneath them?** Recommend a specification at Proposed status, owned by Formal architecture, with no new contract until a second user (the coordinator's commit step) exists.
3. **Minimum source class per gate.** Revised recommendation (see the guest-trust follow-up, its section 6 and question 1): no guest-derived source is accepted as `ABSENT` by default; grants need an owner-signed sealed source or better, and a policy that accepts `guest-memory` is an explicit owner choice, logged per decision and run only for comparison. The earlier recommendation here was "`guest-memory` accepted for Phase 1 with the forgeability stated, and `hardware-context` named as the target"; `hardware-context` stays the named target, with the caveat that a register written by guest software is still a guest claim.
4. **Is HALT the floor, or the smallest safe action per policy rule?** Recommend keeping HALT as the doc writes it; the audit's partition-scoped HALT (C13) is a separate decision.
5. **Should hints be accepted at all in Phase 1?** Recommend accepted, raise-only, bound to one event and rate-limited, with `hint_decisive` reported, so the denial-of-service cost is measured, not assumed.
6. **Who signs the policy in Phase 1?** Recommend the owner's key as a file, labelled a prototype limit; open decision 6 stands.
7. **How are `enforce` results reported against Gate 1?** Gate 1, as refined by D04, is defined on the doc's behaviour, so recommend: the Gate 1 result is the one measured under `doc`; `shadow` and `enforce` results are reported beside it, each stating its independence level, and count toward Gate 1 only if the owner says so. I2 for Tier 2 waits on the owner's decision on audit C15.

## 11. Prior art to verify (for the Prior-art session)

All [unverified], from recall; none was opened this session, and no novelty is claimed.

- Reference monitor concept: always invoked, tamper-proof, small enough to verify (Anderson, 1972).
- Complete mediation and fail-safe defaults (Saltzer and Schroeder, 1975).
- Integrity lattices where low-integrity input cannot raise trust (Biba, 1977; Denning's lattice model, 1976).
- Simplex architecture: an unverified controller behind a verified decision module (Sha, 2001).
- The "semantic gap" in virtual-machine introspection (Chen and Noble, 2001; Garfinkel and Rosenblum, 2003).
- Check-to-use races (TOCTOU) in mediation layers.
- Write-ahead logging as the basis for I-6.
