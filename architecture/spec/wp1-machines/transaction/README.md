# Transaction and per-effect machines: model check

| | |
|---|---|
| **What** | The transaction state machine of wp1's transactional proposal (TX 4.1-4.6, invariant numbering TX 3.3, fault routing TX 4.6 under D10), composed with the per-effect machine of the effect-commitment proposal (EC 3.3-3.6). The two proposals were consolidated into one pair with one invariant numbering, so they are checked as one system |
| **Asked by** | wp1, `architecture/coordination/wp1.md` (Needs): "a model check of the state machines before wp1 builds on them: the transaction and per-effect machines (transactional proposal 4.2, effect-commitment 3.4) [...] Their invariants are [reasoned] only." |
| **Sources** | Branch `origin/ws/wp1` at `6951f6d`: `architecture/proposals/2026-11-30-wp1-transactional-framework.md` (TX), `architecture/proposals/2026-11-30-wp1-effect-commitment.md` (EC), `architecture/decisions/D10`, `D12`, `D13`, `D16`, `D19`, `D20`, `D21`, `D23`. None of these files changed since `4380b28`, the commit the first version of this model read (`git diff 4380b28 origin/ws/wp1` on them is empty). Read with `git show`; nothing on that branch was changed |
| **Checked with** | TLA+/TLC ([`TxEffects.tla`](TxEffects.tla), TLC 2026.11.28, `-noGenerateSpecTE`) **and** a second encoding of the same transition relation in Python ([`explore_tx.py`](explore_tx.py)). Both run the same list of 108 runs; for every run that searches the whole space the two find **exactly equal distinct-state counts**, and for every run that stops at a violation or a deadlock, the same invariant or property and a step-for-step identical trace ([`run_tlc.py`](run_tlc.py) compares them and fails on any difference). [`test_explore_tx.py`](test_explore_tx.py) re-runs the Python side against TLC's recorded results. The two encodings share their author, state layout, readings and abstractions, so their agreement is evidence against transcription errors between them, not against a misreading both share (section 1) |
| **Revision** | Second version, after the adversarial review of the first (section 8). The review's own runs were in a scratch copy; nothing of the reviewer's was copied in. Every point is either fixed here, with the evidence, or disputed, with the evidence |
| **Status** | Formal workstream evidence for wp1. Not adopted; nothing here changes either proposal (D13, D16). Every defect below is **confirmed, not mitigated** in D24's sense: the proposals are unchanged, and a fix checked in this model is a proposal, not a built mechanism |

Evidence tags: **[source]** quotes a proposal or decision with its section; **[computed]** names the script and run that produced it (commands in section 9); **[reasoned]** is argument only; **[unverified]** is not checked.

## 0. Result in brief

- **What holds** [computed: all `pass` runs, section 5, both tools]. With the readings and fixes stated below, in every reachable state and on every step of every configuration:
  - rollback restores exactly the state at `begin`, top level and child (T-2);
  - the commit event reaches only records of a transaction the transaction machine sealed, never after a failed check (T-7: `T7`, `T7Seal`), and the abort event reaches exactly the records of transactions it aborted (`AbortEv`); a child's abort leaves the parent's records alone and nothing is sealed with a child open (T-8);
  - committed held output is never discarded (`NoCommittedDiscard`), and once its assurance is reached it is always released (`CommittedReleased`, a leads-to);
  - every record moves only along an edge of EC 3.4 **and under that edge's label** (`EdgesOK`): `HELD → DISCARDED` only on an abort of its transaction, `HELD → REFUSED` only after commit with the assurance not reached, `RELEASED_EARLY → ORPHANED` only for a declared `REPLAYABLE`, and so on;
  - no held effect is visible before its covering top-level commit at the assurance level its **declared** class requires, with A1 and A2 needing that generation's checks to have passed (E-1); an unknown class is handled `HELD`, at the highest assurance, `ONCE`, and leaves only by a forced commit (E-2); no early-release effect leaves without its obligation (E-4); release order per channel equals issue order among held effects, "block" reading (E-7);
  - with no child open, an exhausted reserve leads only to an early commit: no abort, no refusal, no record of the open transaction changed, except by a guest fault or a deadline (T-4, as an action property `T4Act`);
  - inputs are re-injected and responses dropped as IN-1 says, at top-level and child aborts (with D5's "drop" reading); entropy is never replayed and time never goes backwards (IN-2, IN-3).
- **Liveness, and what it assumes** [computed]. Every run terminates with every record in one of EC 3.4's nine terminal states, and every held effect ends `RELEASED`, `DISCARDED` or `REFUSED` (`Termination`, `HeldResolved`), **provided** either environment failures are finite (TX 3.2 F4 does not grant this: "delayed without bound") or the success steps are strongly fair: a send eventually gets through, the device or owner eventually answers an `IN_DOUBT`, a compensation eventually succeeds (runs `*-envinf-service`). With neither, unbounded failures do not terminate (runs `*-envinf-weak`, both tools). This is the assumption made explicit, not a property the proposals state.
- **Conditional results** [computed]. "No wrong release with pre-commit checks" holds only for checks that detect every corruption: with checks that can miss, a held effect computed from corrupt state is released at A0 in 6 steps. "No wrong release at A2" holds, even with checks that miss, only for a vote that never agrees on corrupt state: with a common-mode vote it is reached in 8 steps.
- **Non-vacuous** [computed]: 34 deliberately broken variants (mutants), each caught by both tools with an identical trace of 1 to 8 steps, plus one caught as non-termination and one caught only by the `CommittedReleased` leads-to; one further variant is shown to be *equivalent* (its transition relation equals the model's), so no property can catch it (section 7). 12 runs reach a situation the proposals say is reachable; 4 show a situation unreachable, each only under a stated assumption (checks that miss nothing, a vote that never agrees on corrupt state, A14's fail-closed reading) or by construction of the routing (section 6).
- **Defects in the proposals' text** [computed, each with its shortest trace and a proposed fix checked in the model; severities revised after the review], section 6:
  - **D1** (low-medium) EC 3.4 gives an `INTERNAL` effect no terminal state; its record stays `CLASSIFIED` for ever.
  - **D2** (medium) "Per channel, in issue order (E-7), each held effect whose assurance is met" is compliant only as head-of-line ("block"); then a forced commit's stopped vCPU waits, with no bound of its own, behind an earlier effect's vote or `IN_DOUBT` (3 steps).
  - **D3** (medium) E-7 read as written fails when held and early-release effects share a channel (2 steps), and `REPLAYABLE`'s three declared conditions do not include order.
  - **D4** (medium, Tier-2-first only) HALT's effect on an open transaction is unstated; "freeze" strands held effects (4 steps).
  - **D5** (medium-low, ambiguity) a response arriving after its transaction aborted reaches the re-run under the log-then-deliver reading (3 steps); the standing-rule reading drops it.
  - **D6** (low-medium) with a child open, T-4 is met only by merging the child early, which forces a speculation's result into its parent without its compare (4 steps); `refuse` drops output (7 steps); EC 3.3's `NO_RESERVE` clause cannot apply inside a child.
  - **D7** (low, wording) T-6's "abort [...] is transparent" is false for `COMPENSABLE` and `REVOCABLE` effects (3 steps).
  - **D8** (medium, new) "a failed `prepare` may return to `OPEN` if the caller keeps running" has no bound: a persistent check failure cycles `OPEN ↔ PREPARING` for ever (both tools).
- **Not checked here** (section 3): supervisor crash F2/F3 (EC §6 still asks Formal for "a model check of 3.4 with a crash at every transition"), restore behind the release horizon (T-6 second half, E-6), E-3, E-8, E-9, IN-4 to IN-6, A3 (owner confirmation), time-bounded holds (E-5's clock), several vCPUs, more than one child level.

## 1. The model

One partition, one vCPU, durability D0 (the prototype's limits, TX §5 [source]). A guest runs a small fixed program of operations in back-to-back `EPOCH` transactions; the supervisor may end the interval (prepare, then commit) at any point after the guest has made progress. Everything else is nondeterministic: where faults fall, whether they are detected, whether the checks catch them, how devices, receivers, voters and the owner answer, when a child's deadline expires, and how supervisor steps interleave.

**State** (one record `x` in TLA+, one named tuple in Python, field for field the same):

| Part | Fields | Meaning |
|---|---|---|
| Guest state R(t) | `mem` (units, 0/1), `pc`, `bad` | the units of the write set, the vCPU's position, and whether the state is silently corrupt |
| Transaction machine | `mode`, `depth` (0-2), `pre1`, `pre2`, `pcAt`, `badAt`, `rerun` | open levels; pre-images captured on first write per level (TX 4.3); the vCPU checkpoint of the base generation; whether this attempt is a re-run |
| Transaction machine's view of the records | `n1`, `n2`, `ab` | the open top-level transaction's records are those after `n1`, the open child's those after `n2` (TX 4.1 `effects_ref`: records are appended, never removed); `ab` is the set of records whose transaction the transaction machine aborted. From these alone `FateOf` derives the transaction machine's view of each record: aborted, committed, open child, open top level |
| Checks | `chk` | outcome of the current `prepare`'s pre-commit checks: none ran, passed, failed (integers, so TLC enumerates them in the same order as Python) |
| Effect records | `effs`: per record `t` (issuing op), `st` (one of EC 3.4's twenty states), `own`, `obl`, `aok`, `bad`, `resp`, `gchk`, `rs` | the per-effect record (EC 3.8), outside every write set, never removed. `own` is the **effect machine's** view of its transaction; `aok` its assurance (none needed, pending, reached, unreachable); `gchk` the check outcome of the generation that sealed it, written by the transaction machine at the seal; `rs` a re-send toggle, used only with unbounded environment failures |
| Inputs (IN-1) | `got`, `gotAt`, `got2At`, `ilog`, `ilog2`, `uns` | delivered inputs (guest state), their value at the top and child `begin`, the input logs of the open top-level transaction and child (TX 4.1 `input_log_ref`) |
| Entropy, clock (IN-2, IN-3) | `eid`, `clk` | generation identifier and supervisor clock, both outside R(t) |
| Budgets | `fl`, `envl` | guest faults left (F1; also the retry budget of TX 4.6 and of a failed prepare); environment failures left, or unbounded |
| Ghosts (checking only) | `snap1`, `snap2`, `gh`, `drawn`, `burnt`, `tmax`, `clkAt` | the state at each `begin`; sticky violation marks; the IN-2 ghost `burnt` is marked by every abort, separately from the reseed it checks |

**The two views of a record.** The first version kept a ghost `fate` that the same operator updated together with `own`, so a mutant that changed that operator changed both and went unseen (review, section 8). Now the transaction machine's view is derived from `n1`, `n2` and `ab`, which only the transaction machine's own steps change (`begin`, seal, abort by range), and `own` is changed only by the effect machine's commit and abort events. `T7`, `AbortEv` and `NoCommittedDiscard` compare the two. The ranges are real transaction-machine state, not a ghost: with a child's deadline, two states can differ only in where the open transaction's records begin when every record between is already aborted (section 5 reconciles this with the review's counts).

**Programs** (`Prog` in TLA+, `PROGRAMS` in Python): `held` (two held effects on one channel, the second urgent), `early` (one `REPLAYABLE`, `COMPENSABLE`, `REVOCABLE`), `intunk` (`INTERNAL` and unknown class), `nest-commit` and `nest-abort` (a child that commits, one that is discarded), `nest-both` (both, then an urgent effect), `nest-abort-held` (a held effect in a discarded child), `parent-held` (a held effect of the parent, then a discarded child), `assure` (an A2 effect ahead of an urgent A0 one on one channel), `doubt` (`ONCE` ahead of `RESEND` on one channel), `mixed` (held and early-release on one channel), `latent` (A0 and A2 effects under undetected faults), `a1` (an A1 effect ahead of an A0 one), `inputs` and `inputs-nest` (requests whose responses may arrive late, at top level and around a child), `combo` (every class, an A2 and an urgent effect sharing a channel), `enttime` (draws and clock reads in and around a child), `write`, and single effects `once`, `resend`, `com`, `tent` for the environment-failure liveness runs.

**Transitions**, with the text each encodes:

| Step | Encodes |
|---|---|
| `Write` | first write in transaction X copies the unit into X's pre-image set; "at every `begin`, top level or child, all units are write-protected again" [source: TX 4.3] |
| `Issue` | `effect()` in the innermost open transaction, atomic: `HELD` queued, guest continues; `REPLAYABLE`/`COMPENSABLE` record the obligation (E-4) and go `RELEASED_EARLY`; `REVOCABLE` goes `RELEASED_TENTATIVE`; `INTERNAL` stays `CLASSIFIED`; unknown is `HELD` at the highest assurance, `ONCE`, forced (E-2); a forced commit inside a child is `REFUSED`; a forced commit prepares at once, with its checks [source: EC 3.3, 3.4, E-2] |
| `BeginChild`, `CommitChild`, `AbortChildOp` | "A child's abort restores from the child's set only. A child's commit hands the parent those pre-images the parent does not already hold and drops the rest" [source: TX 4.3]; a child's commit "merges write set, effect records and input log into the parent" [source: TX 4.2] |
| `ChildDeadline` | "`deadline` [...] on expiry a child aborts" [source: TX 4.1]: while a child runs, it may abort at any moment and the parent goes on after the child's end |
| `Prepare` | quiesce and run the pre-commit checks [source: TX 4.2, T-7]; the checks run at every prepare, at none, or at some (per generation), and report pass or fail (or may pass a corrupt state, `CheckMiss`) |
| `Commit`, `PrepFail`, `PrepReopen` | "`prepare` [...], then `commit` (seal), then the commit event, on which EC releases. A failed check seals nothing and raises no event" [source: TX T-7]; the commit event takes `RELEASED_EARLY → FINAL`, `RELEASED_TENTATIVE → CONFIRMING` [source: EC 3.4] and records whether A1/A2 can still be reached; a failed check is a detected fault, routed as in TX 4.6 (under Tier-2-first the transaction "stays `OPEN` and stopped"); "a failed `prepare` may return to `OPEN` if the caller keeps running" [source: TX 4.2], bounded by the retry budget (D8) |
| `Release`, `Perform`, `Interrupt`, `ResolveDone`, `ResolveNotDone`, `OwnerRefuse`, `Vote`, `Timeout` | "Per channel, in issue order (E-7), each held effect whose assurance is met goes `RELEASING → RELEASED`" [source: EC 3.3]; the `RELEASING`, `IN_DOUBT` and `HELD → REFUSED` edges of EC 3.4; the A2 vote (`VoteMiss`: it may agree on corrupt state) |
| `CompOK`, `CompFail`, `CompRetry`, `ConfirmOK`, `ConfirmResend`, `ConfirmUndelivered`, `RevokeOK` | the compensation and tentative branches of EC 3.4 and its bullets ("`CONFIRMING` retries until acknowledged [...] ends as `UNDELIVERED` after a bounded retry") |
| forced commit: `Issue` → `PREPF` → `Commit` → `FC` → `Release`/`Perform` → `FCFinish` | "the supervisor stops the issuing vCPU, commits the current top-level transaction [...], releases what was held before it on that channel, writes the record as `RELEASING`, performs the effect, marks it `RELEASED`, delivers the response inside the successor transaction and commits that one too" [source: EC 3.3] |
| `Fault` (rollback first) | "Rollback first = `abort(EPOCH)` at once, re-run; on a reproduced fault, a second `abort`, then the Tier 2 decision with the guest stopped at a sealed generation and **no transaction open**" [source: TX 4.6; D10] |
| `Fault` (Tier-2-first), `Tier2Rollback`, `Tier2Patch`, `Halt` | "Under Tier-2-first the faulting transaction stays `OPEN` and stopped while Tier 2 decides" [source: TX 4.6]; "the doc's Tier-2-first order stays available as the other setting of the same switch" [source: D10] |
| `LatentFault` | "F1 guest fault: Detected or not" [source: TX 3.2]: sets `bad` |
| abort (inside `Fault`, `PrepFail`, `Tier2Rollback`, `Halt`, `AbortChildOp`, `ChildDeadline`, `EarlyChild`) | "Open children abort first. Restores every unit in the write set, raises the abort event (EC: discard held effects, run obligations), drops `RESPONSE` inputs to effects the aborted transaction issued, re-injects the other logged inputs (IN-1), reseeds entropy" [source: TX 4.2], at top level and for a child |
| `EarlyChild` | reserve exhausted with a child open (T-4; section 4, A6) |
| `UnsArrive`, `RespArrive`, `Draw`, `ReadClock`, `Tick` | IN-1 to IN-3 [source: TX 4.4]; an input is logged in the innermost open transaction's log |

**Two encodings, one author.** Equal counts and identical traces show that the TLA+ and the Python implement the same relation; they are evidence against transcription errors between the two. They are not independent: one author wrote both, with the same state record, readings, abstractions and operator decomposition, so a misreading of the proposals would be in both, and every surviving mutant of the review survived identically in both tools. Independence is derived from evidence, never declared (D-ref-impl-01 on `ws/ref-impl` [source]); none is claimed here. The review (section 8) is the independent check this model has had.

## 2. Invariants: source, encoding, outcome

| # | Source | Encoded as | Outcome |
|---|---|---|---|
| **T-2** | "After `abort`, every unit of R(t) equals its value at the base generation." [source: TX 4.5]. For a child, test 2: "the page must hold the parent's value, not the base generation's" [source: TX §6] | sticky ghost: every abort compares the restored `mem` (and, at top level, `pc`) with the ghost snapshot taken at that level's `begin` | **holds** [computed]; 8 mutants caught |
| **T-4** | "Pre-image, effect-queue and log space are reserved at `begin`. On exhaustion the transaction commits early; it does not abort and does not drop output." [source: TX 4.5] | action property `T4Act`: while the open transaction's reserve is exhausted, a step that is not a guest fault or a deadline expiry adds no record (no refusal), aborts nothing (`ab` unchanged), restores nothing (`mem` unchanged) and changes no record of an open transaction; so the only way on is `Prepare`. Under the amended T-4 (D6) a child may abort | **holds with no child open**; with a child open, only the `merge-child` reading meets it (D6) [computed]; mutants `exhaust-refuse` and `exhaust-abort-free` caught in 2 steps; one variant equivalent (section 7) |
| **T-6** | "The horizon is the newest generation any of whose covered effects has begun release. Abort, and restore to the horizon, are transparent to the outside. [...]" [source: TX 4.5] | "abort is transparent" for held effects is E-1 (a); for `COMPENSABLE` and `REVOCABLE`, the situation `AbortTransparent` | **holds for held effects; false as worded for `COMPENSABLE` and `REVOCABLE`** (D7) [computed]; restore behind the horizon not modelled |
| **T-7** | "`prepare` (quiesce every vCPU [...], pre-commit checks), then `commit` (seal), then the commit event, on which EC releases. A failed check seals nothing and raises no event." [source: TX 4.5] | `T7`: a record the effect machine sees committed belongs to a transaction the transaction machine sealed, by a generation whose check did not fail; `T7Seal`: no `Commit` step after a failed check | **holds** [computed]; mutants `release-on-child-commit`, `event-on-failed-check`, `commit-ignores-check` caught |
| (abort event) | `abort` "raises the abort event (EC: discard held effects, run obligations)" [source: TX 4.2]; "A child's abort leaves the parent open with the child's writes removed" [source: TX T-8] | `AbortEv`: a record sees the abort event if and only if the transaction machine aborted its transaction | **holds** [computed]; mutants `abort-keeps-held`, `child-abort-keeps-held`, `child-abort-hits-parent` caught in 3 or 4 steps |
| **T-8** | "A child's abort leaves the parent open with the child's writes removed. A child's commit is visible only inside the parent and makes nothing final. Only a top-level commit moves the release horizon. A child cannot force a top-level commit; an effect that needs one is `REFUSED` inside a child" [source: TX 4.5] | T-2 at child abort; `AbortEv`; `FINAL`, `CONFIRMING`, `CONFIRMED`, `UNDELIVERED` only for a committed transaction; no `PREPARING` while a child is open; release only after the top-level commit (E-1) | **holds** [computed]; mutant `force-in-child` and T-4's `seal-as-is` reading caught |
| **E-1** | "An effect becomes visible outside R(t) only when (a) every transaction it depends on has committed, up to the outermost one whose domain the effect leaves, at the assurance level the effect requires, or (b) its class provides a recovery and the obligation for it is recorded first (E-4)." [source: EC 3.5]; A1 "committed and that generation passed the [...] pre-commit checks", A2 "A1 plus agreement of a redundant run or vote" [source: EC 3.2] | every record in a visible state: (a) `RELEASING`/`RELEASED`/`IN_DOUBT`, committed per the transaction machine, and the **declared** class's assurance reached: A1 needs `gchk` passed, A2 also the vote; or (b) declared `REPLAYABLE`/`COMPENSABLE`/`REVOCABLE`, obligation recorded, state in that class's own branch. `COMPENSATION_FAILED` counts as the reported breach the proposal names ("while an effect sits there E-1 is breached for it and it is reported as escaped" [source: EC 3.4]) | **holds** [computed]; 4 mutants caught. A3 not modelled |
| **E-2** | "An effect with no declared class [...] is `HELD` at the policy's highest assurance, `ONCE`, released by a forced commit (3.3). A requirement, hint or proposer can raise a class or parameter and never lower one." [source: EC 3.5] | a declared-unknown record is handled with exactly (`HELD`, A2, `max_hold` short, `ONCE`); it is pending only while a forced commit is under way (`PREPF`, `FC`); it is visible only under E-1 (a) | **holds** [computed]; mutants `unk-lowered` and `unk-long-resend` caught in 3 steps |
| **E-3** | "Whoever consumes a tentative effect depends on its transaction." [source: EC 3.5] | not encoded: needs a second domain that consumes tentative effects | not checked |
| **E-4** | "The effect record, with its inverse, key or window, is recorded [...] before the effect leaves." [source: EC 3.5] | every record in an early or tentative state has `obl` | **holds** [computed]; mutant `no-obligation` caught in 1 step. Durability level not modelled (D0) |
| **E-5** | "When a held effect's `max_hold` would be exceeded the supervisor commits early if it can; if it cannot [...], it reports the requirement as unmet. It never releases uncommitted." [source: EC 3.5] | "never releases uncommitted" is E-1 (a); `max_hold` is two-valued (short: forced commit at issue; long: waits for an interval end, which the supervisor may take at any time) | **last sentence holds** [computed]; the time bound is not modelled; D2's witness shows a case E-5 does not cover |
| **E-6** | "Effects released as `COMPENSABLE` or `REVOCABLE` are the only ones such a restore can still reach, and only by running their obligations." [source: EC 3.5] | not encoded (no restore behind the horizon) | not checked; see A12 |
| **E-7** | "Per channel, release order equals issue order across transactions." [source: EC 3.5] | for held records i < j on one channel: j in `RELEASING`/`RELEASED`/`IN_DOUBT` only if i is `RELEASED`, `DISCARDED` or `REFUSED`. Literal all-class reading: the situation `E7Literal` | **holds under "block"** (D2); **literal reading fails** (D3) [computed]; mutants `fc-skip-earlier`, `block-ignores-indoubt` caught |
| **E-8** | "An effect that does not pass through `effect()` is outside the framework." [source: EC 3.5] | definitional: the model has no unmediated path | not checked |
| **E-9** | "A read from a channel returns what the guest's own held writes to it would produce, as if released." [source: EC 3.5] | not encoded (no device read model) | not checked |
| **IN-1** | "An input arriving during an open transaction is logged before delivery. On abort, `UNSOLICITED` inputs are re-injected in order. A `RESPONSE` is dropped only if its effect was issued inside the aborted transaction [...]; a response [...] for an effect issued in an already committed transaction is re-injected" [source: TX 4.4], for a child too: `abort` "drops `RESPONSE` inputs to effects the aborted transaction issued" [source: TX 4.2] | IN1a: every arrived unsolicited input, and every response to an effect not aborted, is in the guest's delivered set; IN1b: no response to an effect of an aborted transaction is. Inputs are logged in the innermost open transaction; a child's log merges into the parent's on commit and is re-injected into it on abort | **IN1a holds; IN1b fails under the log-then-deliver reading, holds under the standing-rule reading** (D5) [computed], at top level and around a child; 3 mutants caught |
| **IN-2** | "After every abort the supervisor supplies fresh entropy and changes a generation identifier the guest can read." [source: TX 4.4] | sticky ghost: a draw from a generation that was current at an abort after a draw from it; the ghost is marked by every abort, separately from the reseed it checks | **holds** [computed]; mutants `no-reseed` (3 steps) and `child-abort-no-reseed` (6 steps) caught |
| **IN-3** | "Clocks are outside the write set. Every time the guest reads after an abort is at or after every time read before it, the aborted run included." [source: TX 4.4] | sticky ghost: a read below the latest read of any attempt | **holds** [computed]; mutant `clock-restored` caught in 6 steps |
| **IN-4, IN-5** | "Its operations are never `INTERNAL`"; "A read that changes its source [...] is never `STABLE`" [source: TX 4.4] | static classification rules, no dynamic content in this model | not checked |
| **IN-6** | "A logged input that arrived tentative from a peer [...] and was later revoked is removed from the log" [source: TX 4.4] | not encoded: needs a peer that sends tentative inputs | not checked |
| **Committed output** | "`HELD -> DISCARDED` abort of any enclosing transaction"; "`HELD -> RELEASING` final commit, assurance reached"; "`HELD -> REFUSED` max_hold passed after commit, assurance not reached" [source: EC 3.4]; T-4 "does not drop output" [source: TX 4.5] | `NoCommittedDiscard`: a `DISCARDED` record's transaction was aborted. `CommittedReleased` (leads-to, per record): a `HELD` record that the transaction machine sees committed and whose declared assurance is reached is eventually `RELEASING`, `RELEASED` or `IN_DOUBT` | **holds** [computed]; mutant `commit-drops-held` caught in 3 steps; `refuse-a0` caught by `EdgesOK` in 5 steps and, with `EdgesOK` left out, by `CommittedReleased` |
| **Termination, held effects resolve** | the task's "every held effect is eventually released or discarded"; "Every state has an exit under supervisor, peer or device failure" [source: EC 3.4] | TLC: `<>Terminated`, `HeldResolved` (`HELD ~> RELEASED ∨ DISCARDED ∨ REFUSED`) and `CommittedReleased` under `Spec` (weak fairness of Next), or `<>Terminated` under `SpecService` (also strong fairness of each success step: `Perform`, `ResolveDone ∨ OwnerRefuse`, `CompOK`, `ConfirmOK ∨ ConfirmUndelivered`, `RevokeOK`). Strong fairness per action equals strong fairness per record here, because each of these steps takes its record to a terminal state and so happens at most once per record [reasoned]; Python checks both forms on the five service programs and gets the same verdict [computed]. Python: no deadlock, no fair cycle (Emerson-Lei pruning of strongly connected components for the strong-fairness constraints), and the two leads-to properties by a pass over the acyclic graph | **holds with finite environment failures, or with service fairness; fails with unbounded failures and weak fairness only** [computed]; with D1's and D4's fixes and the retry budget; the faithful 3.4 never terminates its `INTERNAL` record (D1); without the retry budget, abort and re-run cycle (C6) |
| **3.4 conformance** | "Twenty states [computed]. Terminal: `REFUSED`, `DISCARDED`, `RELEASED`, `FINAL`, `ORPHANED`, `COMPENSATED`, `CONFIRMED`, `UNDELIVERED`, `REVOKED`" and the label on each edge [source: EC 3.4] | action property `EdgesOK`: every record changes state only along an edge of the 3.4 diagram (plus D1's edge in the fixed variant) **under the condition the edge is labelled with**, judged from the transaction machine's view, the declared class and the record's assurance; a new record is `REFUSED` only inside a child or with no reserve. Twenty states and nine terminals re-counted by the test | **holds** [computed]; every edge of 3.4 is exercised by a pass run except the three from `PROPOSED`, which an atomic `effect()` never shows (`explore_tx.py --coverage`). Not checked: that `RELEASING → RELEASING` is taken only for `RESEND` (the step leaves the state unchanged under a bounded budget) |

## 3. Abstractions: what the model leaves out

- **One partition, one vCPU, durability D0.** The prototype's own limits (TX §5: "One vCPU. Durability D0 only" [source]). Multi-vCPU quiesce (I-7 of the authorization proposal, audit A6) is assumed by making `prepare` and `effect()` atomic. Sound for D0 claims only. [reasoned]
- **No supervisor crash (F2) or machine loss (F3).** At D0 the proposal itself says "output commit holds against guest faults only" [source: TX 3.2]. EC §6's request, "a model check of 3.4 with a crash at every transition", is **still owed**; it needs `effect()` split into its sub-steps.
- **`effect()` is one atomic step.** `PROPOSED` and the sub-steps inside the call are never visible. Sound because the issuing vCPU is stopped and nothing else runs on it (one vCPU). [reasoned]
- **Units are 0/1 and a write toggles.** Enough to tell the base value, the parent's value and the child's value apart. Corruption is one bit of guest state; a child's abort does not restore it (the corrupt bit has no unit).
- **Detection is a parameter, not a property.** The checks detect every corruption, or (`CheckMiss`) may pass one; the A2 vote never agrees on corrupt state, or (`VoteMiss`) may. Results that depend on this are stated as conditional (section 0, C1).
- **A0, A1 and A2 only.** A3 (owner confirmation) is not modelled. "The policy's highest assurance" (E-2) is A2 here.
- **No clock for holds.** `max_hold` is short (forced commit at issue) or long (waits for an interval end, taken nondeterministically); an A2 vote or its timeout comes nondeterministically; a child's deadline may expire at any moment while it runs (not while it is stopped). E-5's "would be exceeded" and test 18 are therefore not checked; only "never releases uncommitted".
- **Generations are not numbered.** Each attempt has one base generation; K-generation retention, the horizon's position and restores behind it (T-6 second half, E-6, Q2) are not modelled.
- **One child level**, and one reserve counted for parent and child together (the child's reserve set aside from the parent's). Under separate reserves a child's merge could exceed the parent's; not modelled.
- **Inputs:** one unsolicited input; responses for `REPLAYABLE` and `COMPENSABLE` effects; inputs arrive only while the guest runs (TX 4.6 queues the others for the next `begin`, not modelled). Re-injection order is not checked (at most one unsolicited input).
- **Routing:** a fault in a re-run attempt is treated as reproduced; a check failure during a forced commit is routed rollback first in both settings (what Tier-2-first does there is unstated: Tier 2's PATCH would have to resume a stopped `effect()` call); Tier 2's PATCH clears the corrupt bit and is otherwise not modelled.
- **Liveness assumptions.** Guest faults come from a finite budget (the audit's retry budget, which also bounds a failed prepare's retries); the guest program is finite; the interval ends only after progress. Environment failures come from a finite budget, or are unbounded with service fairness (section 2). A re-send under unbounded failures changes the record's `rs` toggle, so that both tools see a re-send loop as a cycle: TLA+ treats a step that leaves the state unchanged as stuttering, and the Python explorer ignores such self-loops in the same way. No run has a self-loop [computed: `self_loops` = 0 in every run].

## 4. Readings of ambiguous text

Where two readings differ in outcome, both were checked; each has a constant, so one model holds them all.

| # | Text | Readings checked | Outcome |
|---|---|---|---|
| A1 | EC 3.4 gives `INTERNAL` no edge out of `CLASSIFIED` | `InternalPolicy = faithful` (as written) / `fixed` (D1) | faithful never terminates the record (D1) |
| A2 | "Per channel, in issue order (E-7), each held effect whose assurance is met goes `RELEASING → RELEASED`" [source: EC 3.3] | `block`: only the channel's first unfinished held effect may start / `skip`: one waiting for assurance, or in doubt, is passed over | skip violates E-7, the invariant the sentence points to, so only block is compliant (D2); block holds (default) |
| A3 | E-7: "release order equals issue order" — held effects only, or every class | held only (`E7`) / all classes (`E7Literal`) | all classes fails on a shared channel (D3) |
| A4 | what HALT does to an open transaction (not stated in TX or EC) | `HaltPolicy = abort` / `freeze` | freeze fails under Tier-2-first only (D4) |
| A5 | IN-1 for a `RESPONSE` arriving after its transaction aborted | `LateResp = deliver` ("An input arriving during an open transaction is logged before delivery") / `drop` ("A `RESPONSE` is dropped only if its effect was issued inside the aborted transaction", read as a standing rule on any response, whenever it arrives) | deliver violates IN1b (D5) |
| A6 | T-4 with a child open (also the record's `deadline`: "on expiry a child aborts and a top-level transaction commits early" [source: TX 4.1]) | `EarlyPolicy`: `abort-child` then commit / `merge-child` (the child's own early commit) then commit / `seal-as-is` / `refuse` (an effect is `REFUSED`, a write waits) / `amended` (D6's fix) | only merge-child meets T-4 and T-8 (D6) |
| A7 | T-2's "base generation" for a child | the state at the child's `begin` (TX test 2) | holds |
| A8 | T-6's "transparent to the outside" | for held effects / for every class / for every class but `REPLAYABLE`, which is declared orphan-harmless | D7 |
| A9 | `COMPENSATION_FAILED` and E-1 | reported breach, as EC 3.4 says, not a violation | witness C3 |
| A10 | E-1 "at the assurance level the effect requires" for a handled-as class above or below the declared one | judged against the declared class (so an upcast passes, a lowering fails) | mutants `held-as-replayable`, `unk-lowered` caught |
| A11 | release of committed held effects after a fault, in STOP, in Tier-2-first T2, after HALT | always allowed ("A ROLLBACK aborts the open transaction only; effects of a `COMMITTED` one are still released" [source: TX 4.2]) | holds |
| A12 | E-6 against 3.4: "the discarding of an inverse or before-image wait[s] for the final commit" [source: EC 3.4], and `FINAL`/`CONFIRMED` are terminal | not modelled | [reasoned] after the final commit no edge leaves `FINAL` or `CONFIRMED`, so a restore behind the horizon cannot "run their obligations" unless inverses and windows are kept for every retained generation. E-6 should say so, or name only effects still `RELEASED_EARLY`/`RELEASED_TENTATIVE`. The review agreed [reasoned] |
| A13 | "a failed `prepare` may return to `OPEN` if the caller keeps running" [source: TX 4.2] | `Reopen = bounded` (each return spends the retry budget; default) / `unbounded` / `none` (the first version's model) | unbounded cycles (D8); bounded and none pass |
| A14 | A1 "that generation passed the [...] pre-commit checks" [source: EC 3.2] when no checks are registered | `A1Reading = ran` (fail-closed: no checks ran means not passed; default) / `vacuous` (no checks counts as passed) | ran: A1 and A2 effects are never released without checks; they end `REFUSED` (`no-wrong-release-A1-ran`); vacuous: A1 is A0, and a wrong-but-committed A1 effect is released in 6 steps (`witness-wrong-release-A1-vacuous`). The first version's model was the vacuous reading for A2. EC 3.2 should say which [reasoned] |
| A15 | a failed pre-commit check under Tier-2-first | the transaction "stays `OPEN` and stopped while Tier 2 decides" [source: TX 4.6] for an interval-end commit (default) / rollback first for a forced commit (section 3) | holds (`latent-checks-t2f`) |
| A16 | T-4's "does not drop output" against EC 3.3's "`REFUSED` is also returned when no reserve is left after an early commit was tried", inside a child | a refusal without an early-commit attempt drops output (`T4Act`) | refuse violates T-4 in 7 steps; a child cannot try an early commit (T-8), so EC 3.3's clause never applies there (D6) |

## 5. Results

Defaults: `Faults = 2`, `Env = 1`, `Checks = all` (the checks run at every prepare and detect every corruption), `A1Reading = ran`, `Routing = RF`, `HaltPolicy = abort`, `ReleasePolicy = block`, `InternalPolicy = fixed`, `LateResp = drop`, `EarlyPolicy = amended`, `Reopen = bounded`, `Deadline = TRUE`, weak fairness, `Res = 0`, `MaxUns = 0`, `Clock = 0`, no latent faults, no mutant; the parameters column lists only what differs (a mutant is named by its run; `env=unbounded` is TLC's `EnvInf = TRUE`). **Inv** is T2, T7, AbortEv, NoCommittedDiscard, T8, E2, E4, E1, E7, IN1a, IN1b, IN2, IN3, checked in that order on every new state (IN1a and IN1b are vacuous without inputs, IN2 and IN3 without the clock), then the action properties T4Act, T7Seal and EdgesOK on every step (unless the parameters column names other ones); a pass run also checks `RecBound` (TLC's per-record properties cover every record), `Termination`, and, under weak fairness, `HeldResolved` and `CommittedReleased`. Distinct states are exact for `pass`, `equivalent`, `leadsto` and `liveness` runs (both tools search everything) and must be equal; `violation` and `witness` runs stop at the first violation, so the comparison there is the property and the trace, step for step. For a stopped run both tools report the states generated so far; since both check each new state when it is generated, in the same order, these agree too, in every stopped run [computed]. TLC times include the liveness checks. Machine: 4 cores shared with other jobs (load 10 to 15 during the run), TLC `-workers auto`; violation runs one worker, for a shortest trace. Six runs were re-run after the suite and their results replace the suite's (`rerun` in `results.json`): the five `*-envinf-service` runs, after `ServiceFair` was changed from per-record to per-action strong fairness (per record, TLC's normal form has 2^(5 × records) terms; it ran out of memory on `doubt` and refused `early`), and `faithful-prep-reopen`, where TLC had stopped at the liveness violation after 1,967 states, before the search was complete (the review saw the same); `run_tlc.py` now counts the states of such a run with a second, safety-only search. The other runs do not use `ServiceFair`; the test file's TLC sample re-ran eight of them on the final files (section 9).

| Run | Program | Parameters | Checked | Expect | TLC distinct | Python distinct | Outcome (both tools) | TLC s | Python s |
|---|---|---|---|---|---|---|---|---|---|
| `held` | `held` | defaults | Inv | pass | 500 | 500 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 5.0 | 0.08 |
| `held-t2f` | `held` | routing=T2F | Inv | pass | 615 | 615 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 6.0 | 0.11 |
| `early` | `early` | defaults | Inv | pass | 6,984 | 6,984 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 32.7 | 2.13 |
| `intunk` | `intunk` | defaults | Inv | pass | 190 | 190 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 4.9 | 0.02 |
| `nest-commit` | `nest-commit` | defaults | Inv | pass | 2,451 | 2,451 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 14.5 | 0.56 |
| `nest-abort` | `nest-abort` | defaults | Inv | pass | 1,529 | 1,529 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 11.5 | 0.15 |
| `nest-abort-held` | `nest-abort-held` | defaults | Inv | pass | 283 | 283 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 4.0 | 0.01 |
| `parent-held` | `parent-held` | defaults | Inv | pass | 560 | 560 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 6.3 | 0.08 |
| `assure` | `assure` | defaults | Inv | pass | 320 | 320 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 4.9 | 0.04 |
| `doubt` | `doubt` | defaults | Inv | pass | 760 | 760 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 6.8 | 0.17 |
| `latent-checks` | `latent` | latent=True | Inv | pass | 3,860 | 3,860 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 11.4 | 0.54 |
| `latent-nochecks` | `latent` | latent=True, checks=none | Inv | pass | 1,591 | 1,591 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 7.8 | 0.26 |
| `latent-checks-t2f` | `latent` | latent=True, routing=T2F | Inv | pass | 5,170 | 5,170 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 14.7 | 0.76 |
| `latent-checkmiss` | `latent` | latent=True, checkmiss=True | Inv | pass | 15,572 | 15,572 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 31.1 | 3.24 |
| `latent-noreopen` | `latent` | latent=True, reopen=none | Inv | pass | 3,848 | 3,848 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 9.0 | 0.38 |
| `a1-some` | `a1` | latent=True, checks=some | Inv | pass | 18,878 | 18,878 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 39.4 | 4.03 |
| `a1-some-checkmiss` | `a1` | latent=True, checks=some, checkmiss=True | Inv | pass | 32,053 | 32,053 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 69.2 | 5.62 |
| `inputs` | `inputs` | uns=1 | Inv | pass | 94,655 | 94,655 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 224.6 | 24.23 |
| `inputs-nest` | `inputs-nest` | faults=1, uns=1 | Inv | pass | 20,432 | 20,432 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 30.0 | 3.81 |
| `reserve-nest-commit` | `nest-commit` | res=2 | Inv | pass | 58 | 58 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 2.6 | 0.0 |
| `reserve-nest-commit-3` | `nest-commit` | res=3 | Inv | pass | 1,177 | 1,177 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 6.1 | 0.17 |
| `reserve-nest-abort` | `nest-abort` | res=2 | Inv | pass | 704 | 704 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 5.5 | 0.12 |
| `reserve-held` | `held` | res=1 | Inv | pass | 373 | 373 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 5.2 | 0.04 |
| `combo` | `combo` | defaults | Inv | pass | 124,726 | 124,726 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 801.1 | 47.74 |
| `nest-both` | `nest-both` | faults=1 | Inv | pass | 32,102 | 32,102 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 93.0 | 7.75 |
| `nest-both-t2f` | `nest-both` | faults=1, routing=T2F | Inv | pass | 32,818 | 32,818 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 78.5 | 7.65 |
| `nest-both-nodeadline` | `nest-both` | deadline=False | Inv | pass | 57,975 | 57,975 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 254.8 | 18.09 |
| `held-f3-e2` | `held` | faults=3, env=2 | Inv | pass | 1,190 | 1,190 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 3.1 | 0.15 |
| `early-e2` | `early` | env=2 | Inv | pass | 11,946 | 11,946 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 14.7 | 2.21 |
| `inputs-e2` | `inputs` | env=2, uns=1 | Inv | pass | 159,305 | 159,305 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 326.2 | 35.38 |
| `enttime` | `enttime` | clock=2 | Inv | pass | 19,140 | 19,140 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 9.2 | 0.82 |
| `combo-latent-checks` | `combo` | faults=1, latent=True | Inv | pass | 39,206 | 39,206 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 165.3 | 9.51 |
| `nest-both-latent-checks` | `nest-both` | faults=1, latent=True, deadline=False | Inv | pass | 16,336 | 16,336 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 63.1 | 4.78 |
| `once-envinf-service` | `once` | env=unbounded, fair=service | Inv | pass | 54 | 54 | holds; no deadlock; terminates under service fairness | 2.0 | 0.0 |
| `doubt-envinf-service` | `doubt` | env=unbounded, fair=service | Inv | pass | 622 | 622 | holds; no deadlock; terminates under service fairness | 2.9 | 0.06 |
| `com-envinf-service` | `com` | env=unbounded, fair=service | Inv | pass | 98 | 98 | holds; no deadlock; terminates under service fairness | 2.1 | 0.01 |
| `tent-envinf-service` | `tent` | env=unbounded, fair=service | Inv | pass | 113 | 113 | holds; no deadlock; terminates under service fairness | 1.7 | 0.01 |
| `early-envinf-service` | `early` | env=unbounded, fair=service | Inv | pass | 6,235 | 6,235 | holds; no deadlock; terminates under service fairness | 7.0 | 1.13 |
| `witness-wrong-release-A0` | `latent` | latent=True, checks=none | NoWrongRelease | witness | (158, stopped) | (158, stopped) | NoWrongRelease violated in 6 steps | 1.9 | 0.0 |
| `no-wrong-release-with-checks` | `latent` | latent=True | NoWrongRelease | pass | 3,860 | 3,860 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 11.4 | 0.22 |
| `witness-wrong-release-checkmiss` | `latent` | latent=True, checkmiss=True | NoWrongRelease | witness | (189, stopped) | (189, stopped) | NoWrongRelease violated in 6 steps | 2.0 | 0.0 |
| `no-wrong-release-A2-checkmiss` | `latent` | latent=True, checkmiss=True | NoWrongReleaseA2 | pass | 15,572 | 15,572 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 44.9 | 0.95 |
| `witness-wrong-release-A2-votemiss` | `latent` | latent=True, checkmiss=True, votemiss=True | NoWrongReleaseA2 | witness | (521, stopped) | (521, stopped) | NoWrongReleaseA2 violated in 8 steps | 2.6 | 0.02 |
| `no-wrong-release-A1-ran` | `a1` | latent=True, checks=none | NoWrongReleaseA1 | pass | 1,132 | 1,132 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 8.9 | 0.21 |
| `witness-wrong-release-A1-vacuous` | `a1` | latent=True, checks=none, a1=vacuous | NoWrongReleaseA1 | witness | (158, stopped) | (158, stopped) | NoWrongReleaseA1 violated in 6 steps | 3.3 | 0.0 |
| `witness-wrong-release-A1-checkmiss` | `a1` | latent=True, checks=some, checkmiss=True | NoWrongReleaseA1 | witness | (252, stopped) | (252, stopped) | NoWrongReleaseA1 violated in 6 steps | 2.9 | 0.0 |
| `witness-e7-literal-mixed` | `mixed` | defaults | E7Literal | witness | (4, stopped) | (4, stopped) | E7Literal violated in 2 steps | 2.1 | 0.0 |
| `witness-urgent-blocked` | `assure` | defaults | NoUrgentBlocked | witness | (9, stopped) | (9, stopped) | NoUrgentBlocked violated in 3 steps | 2.5 | 0.0 |
| `witness-abort-visible` | `early` | defaults | AbortTransparent | witness | (11, stopped) | (11, stopped) | AbortTransparent violated in 3 steps | 3.1 | 0.0 |
| `witness-e1-breach-reported` | `early` | defaults | NoE1Breach | witness | (24, stopped) | (24, stopped) | NoE1Breach violated in 4 steps | 2.3 | 0.0 |
| `witness-in-doubt` | `held` | defaults | NoInDoubt | witness | (206, stopped) | (206, stopped) | NoInDoubt violated in 9 steps | 2.8 | 0.0 |
| `witness-forced-merge` | `nest-commit` | res=2, early=merge-child | NoForcedMerge | witness | (15, stopped) | (15, stopped) | NoForcedMerge violated in 4 steps | 2.6 | 0.0 |
| `witness-stalled-hold-t2f` | `held` | routing=T2F | NoStalledHold | witness | (12, stopped) | (12, stopped) | NoStalledHold violated in 3 steps | 2.6 | 0.0 |
| `no-stalled-hold-rf` | `held` | defaults | NoStalledHold | pass | 500 | 500 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 8.6 | 0.03 |
| `faithful-internal` | `intunk` | internal=faithful | Inv | liveness | 190 | 190 | deadlock after 5 steps; `<>Terminated` violated | 3.1 | 0.04 |
| `reading-release-skip-assure` | `assure` | release=skip | Inv | violation | (17, stopped) | (17, stopped) | E7 violated in 4 steps | 2.8 | 0.0 |
| `reading-release-skip-doubt` | `doubt` | release=skip | Inv | violation | (101, stopped) | (101, stopped) | E7 violated in 7 steps | 3.0 | 0.01 |
| `reading-halt-freeze-t2f` | `held` | routing=T2F, halt=freeze | Inv | liveness | 666 | 666 | deadlock after 4 steps; `<>Terminated` violated | 4.6 | 0.08 |
| `reading-halt-freeze-rf` | `held` | halt=freeze | Inv | pass | 500 | 500 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 8.0 | 0.13 |
| `faithful-late-response` | `inputs` | uns=1, late=deliver | Inv | violation | (21, stopped) | (21, stopped) | IN1b violated in 3 steps | 2.7 | 0.0 |
| `reading-early-abort-child` | `nest-commit` | res=2, early=abort-child | Inv | violation | (15, stopped) | (15, stopped) | T4Act violated in 4 steps | 2.3 | 0.0 |
| `reading-early-merge-child` | `nest-commit` | res=2, early=merge-child | Inv | pass | 72 | 72 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 3.1 | 0.0 |
| `reading-early-seal-as-is` | `nest-abort` | res=2, early=seal-as-is | Inv | violation | (15, stopped) | (15, stopped) | T8 violated in 4 steps | 2.3 | 0.0 |
| `reading-early-seal-as-is-T2` | `nest-abort` | res=2, early=seal-as-is | T2 | violation | (37, stopped) | (37, stopped) | T2 violated in 6 steps | 3.2 | 0.0 |
| `reading-early-refuse` | `nest-commit` | res=2, early=refuse | Inv | violation | (44, stopped) | (44, stopped) | T4Act violated in 7 steps | 2.2 | 0.0 |
| `reading-early-refuse-noT4` | `nest-commit` | res=2, early=refuse, props=T7Seal+EdgesOK | Inv | pass | 1,086 | 1,086 | holds; no deadlock; terminates; HeldResolved, CommittedReleased | 10.7 | 0.24 |
| `reading-early-refuse-noT4-nodeadline` | `nest-commit` | res=2, early=refuse, deadline=False, props=T7Seal+EdgesOK | Inv | liveness | 483 | 483 | deadlock after 6 steps; `<>Terminated` violated | 4.5 | 0.14 |
| `faithful-prep-reopen` | `latent` | latent=True, reopen=unbounded | Inv | liveness | 3,848 | 3,848 | cycle; `<>Terminated` violated | 4.4 | 0.37 |
| `once-envinf-weak` | `once` | env=unbounded | Inv | liveness | 54 | 54 | cycle; `<>Terminated` violated | 3.0 | 0.0 |
| `resend-envinf-weak` | `resend` | env=unbounded | Inv | liveness | 54 | 54 | cycle; `<>Terminated` violated | 3.9 | 0.0 |
| `com-envinf-weak` | `com` | env=unbounded | Inv | liveness | 98 | 98 | cycle; `<>Terminated` violated | 3.4 | 0.01 |
| `mutant-capture-every-write` | `held` | defaults | Inv | violation | (18, stopped) | (18, stopped) | T2 violated in 4 steps | 2.8 | 0.0 |
| `mutant-no-reprotect-child` | `nest-abort` | defaults | Inv | violation | (16, stopped) | (16, stopped) | T2 violated in 4 steps | 2.3 | 0.0 |
| `mutant-merge-overwrite` | `nest-commit` | defaults | Inv | violation | (70, stopped) | (70, stopped) | T2 violated in 8 steps | 3.0 | 0.0 |
| `mutant-merge-drop` | `nest-commit` | defaults | Inv | violation | (70, stopped) | (70, stopped) | T2 violated in 8 steps | 2.7 | 0.0 |
| `mutant-abort-child-not-first` | `nest-commit` | defaults | Inv | violation | (24, stopped) | (24, stopped) | T2 violated in 5 steps | 2.4 | 0.0 |
| `mutant-child-abort-to-base` | `nest-abort` | defaults | Inv | violation | (9, stopped) | (9, stopped) | T2 violated in 3 steps | 2.2 | 0.0 |
| `mutant-rerun-no-pc-restore` | `held` | defaults | Inv | violation | (6, stopped) | (6, stopped) | T2 violated in 2 steps | 2.5 | 0.0 |
| `mutant-commit-keeps-pre` | `held` | defaults | Inv | violation | (22, stopped) | (22, stopped) | T2 violated in 4 steps | 3.0 | 0.0 |
| `mutant-release-before-commit` | `held` | defaults | Inv | violation | (19, stopped) | (19, stopped) | E1 violated in 4 steps | 2.8 | 0.0 |
| `mutant-release-on-child-commit` | `nest-commit` | defaults | Inv | violation | (51, stopped) | (51, stopped) | T7 violated in 7 steps | 3.2 | 0.0 |
| `mutant-event-on-failed-check` | `latent` | latent=True | Inv | violation | (68, stopped) | (68, stopped) | T7 violated in 5 steps | 3.2 | 0.0 |
| `mutant-commit-ignores-check` | `latent` | latent=True | Inv | violation | (41, stopped) | (41, stopped) | T7Seal violated in 4 steps | 3.0 | 0.0 |
| `mutant-abort-keeps-held` | `held` | defaults | Inv | violation | (10, stopped) | (10, stopped) | AbortEv violated in 3 steps | 2.7 | 0.0 |
| `mutant-child-abort-keeps-held` | `nest-abort-held` | defaults | Inv | violation | (16, stopped) | (16, stopped) | AbortEv violated in 4 steps | 3.0 | 0.0 |
| `mutant-child-abort-hits-parent` | `parent-held` | defaults | Inv | violation | (10, stopped) | (10, stopped) | AbortEv violated in 3 steps | 3.3 | 0.0 |
| `mutant-commit-drops-held` | `doubt` | defaults | Inv | violation | (11, stopped) | (11, stopped) | NoCommittedDiscard violated in 3 steps | 3.0 | 0.0 |
| `mutant-refuse-a0` | `held` | defaults | Inv | violation | (31, stopped) | (31, stopped) | EdgesOK violated in 5 steps | 3.0 | 0.0 |
| `mutant-no-obligation` | `early` | defaults | Inv | violation | (2, stopped) | (2, stopped) | E4 violated in 1 step | 2.7 | 0.0 |
| `mutant-held-as-replayable` | `held` | defaults | Inv | violation | (4, stopped) | (4, stopped) | E1 violated in 2 steps | 2.2 | 0.0 |
| `mutant-unk-lowered` | `intunk` | defaults | Inv | violation | (8, stopped) | (8, stopped) | E2 violated in 3 steps | 1.7 | 0.0 |
| `mutant-unk-long-resend` | `intunk` | defaults | Inv | violation | (8, stopped) | (8, stopped) | E2 violated in 3 steps | 1.8 | 0.0 |
| `mutant-no-compensate` | `early` | defaults | Inv | violation | (11, stopped) | (11, stopped) | E1 violated in 3 steps | 1.6 | 0.0 |
| `mutant-force-in-child` | `nest-abort` | defaults | Inv | violation | (35, stopped) | (35, stopped) | T8 violated in 6 steps | 1.6 | 0.0 |
| `mutant-fc-skip-earlier` | `held` | defaults | Inv | violation | (49, stopped) | (49, stopped) | E7 violated in 6 steps | 1.8 | 0.0 |
| `mutant-block-ignores-indoubt` | `doubt` | defaults | Inv | violation | (101, stopped) | (101, stopped) | E7 violated in 7 steps | 1.9 | 0.01 |
| `mutant-ignore-assurance` | `assure` | defaults | Inv | violation | (17, stopped) | (17, stopped) | E1 violated in 4 steps | 1.4 | 0.0 |
| `mutant-exhaust-refuse` | `held` | res=1 | Inv | violation | (5, stopped) | (5, stopped) | T4Act violated in 2 steps | 1.7 | 0.0 |
| `mutant-exhaust-abort-free` | `held` | res=1 | Inv | violation | (5, stopped) | (5, stopped) | T4Act violated in 2 steps | 1.7 | 0.0 |
| `mutant-no-reinject` | `inputs` | uns=1 | Inv | violation | (13, stopped) | (13, stopped) | IN1a violated in 2 steps | 2.0 | 0.0 |
| `mutant-keep-responses` | `inputs` | uns=1 | Inv | violation | (25, stopped) | (25, stopped) | IN1b violated in 3 steps | 1.7 | 0.0 |
| `mutant-child-keep-responses` | `inputs-nest` | uns=1 | Inv | violation | (98, stopped) | (98, stopped) | IN1b violated in 5 steps | 1.9 | 0.0 |
| `mutant-no-reseed` | `enttime` | clock=2 | Inv | violation | (22, stopped) | (22, stopped) | IN2 violated in 3 steps | 1.7 | 0.0 |
| `mutant-child-abort-no-reseed` | `enttime` | clock=2 | Inv | violation | (218, stopped) | (218, stopped) | IN2 violated in 6 steps | 1.9 | 0.0 |
| `mutant-clock-restored` | `enttime` | clock=2 | Inv | violation | (255, stopped) | (255, stopped) | IN3 violated in 6 steps | 1.9 | 0.0 |
| `mutant-no-retry-budget` | `write` | defaults | Inv | liveness | 9 | 9 | cycle; `<>Terminated` violated | 1.9 | 0.0 |
| `mutant-refuse-a0-leadsto` | `held` | props=T4Act+T7Seal | Inv | leadsto | 678 | 678 | CommittedReleased violated; terminates | 4.2 | 0.05 |
| `equivalent-exhaust-abort` | `held` | res=1 | Inv | equivalent | 373 | 373 | holds; no deadlock; terminates; HeldResolved, CommittedReleased; = baseline (373) | 3.8 | 0.03 |

108 runs; 55 complete searches with equal distinct-state counts in both tools (743,604 states in all); 53 runs that stop at a violation, and the deadlock traces of the liveness runs that deadlock: 56 traces compared, 56 identical step for step; every outcome as expected [computed: `run_tlc.py`, `results.json`].

**Counts against the first version and the review.** With `Deadline = FALSE` or no child, the counts equal the first version's (e.g. `nest-both-nodeadline` 57,975, `nest-both-latent-checks` 16,336, `latent-noreopen` 3,848, `combo` 124,726, `inputs-e2` 159,305) [computed]. With the deadline, `nest-commit` has 2,451 states, `nest-abort` 1,529 and `reading-early-refuse-noT4` 1,086, where the review's patched copy of the first version found 2,241, 1,385 and 1,004. Projected onto the first version's fields (dropping `n1`, `n2`, `ab`, `chk`, `gchk`, `rs` and the child's input fields, and deriving the old `fate` from the ranges), the states number exactly 2,241, 1,385 and 1,004 [computed: a projection script over `explore_tx.explore`, not committed]: the difference is states that differ only in where the open transaction's records begin when every record between is already aborted. Other review counts reproduced: `latent-checks-t2f` 5,170 (the review's faithful Tier-2-first routing), `mutant-refuse-a0-leadsto` 678, `faithful-prep-reopen` 3,848, `once-envinf-weak` 54, `com-envinf-weak` 98. `resend-envinf-weak` has 54 states where the review had 42, because a re-send now changes the record's toggle.

## 6. Defects found, with traces

Each trace below is both TLC's and the Python explorer's: they are identical step for step (`trace_identical` in `results.json`), and the step names are TLA+'s action names. `#k` is the k-th effect record. Severity is revised after the review (section 8). **Status of every defect: confirmed, not mitigated** (D24): the text of the proposals is unchanged; each fix is checked only in this model.

**D1. `INTERNAL` has no terminal state in EC 3.4.** (low-medium) [computed: run `faithful-internal`]
Trace (5 steps, then deadlock): `Write → Issue(#1 INTERNAL: CLASSIFIED) → Fault (abort; #1 stays CLASSIFIED) → Fault (reproduced: STOP) → Halt`. Every later state has a non-terminal record; with `-deadlock`, `<>Terminated` is violated after the full search (190 states, equal in both tools). The commit path ends the same way.
Cause: the diagram lists `CLASSIFIED → REFUSED | HELD | RELEASED_EARLY | RELEASED_TENTATIVE` and the crash edge, none of which fits `INTERNAL` ("Never leaves R(t)" [source: EC 3.2]); `effect()`'s status has no value for it either ("`HELD` [...] `LEFT` [...] `RELEASED` [...] `REFUSED`" [source: EC 3.3]).
Severity, revised: the "deadlock" is this model's `Terminated`, which asks every record to be terminal; nothing waits on an `INTERNAL` record and the guest is not blocked, and EC 3.4 lets `IN_DOUBT` and `COMPENSATION_FAILED` persist ("reported for as long as they last"). What remains is a completeness gap: the record never reaches a terminal state, so "a transaction's effects are all released when each is" [source: TX 4.2] never holds for a transaction with an `INTERNAL` effect [reasoned].
**Fix:** add `CLASSIFIED → FINAL` on final commit and use `CLASSIFIED → DISCARDED` on abort of any enclosing transaction (the edge exists, labelled "supervisor crash"); give `effect()` a status for `INTERNAL`. Checked: every pass run, with `EdgesOK` against the amended edge set. The state count stays twenty.

**D2. "In issue order, each held effect whose assurance is met" is compliant only as head-of-line, and then a forced commit can wait on another effect.** (medium) [computed: runs `reading-release-skip-assure`, `reading-release-skip-doubt`, `witness-urgent-blocked`]
- The sentence points to E-7, so a reading that breaks E-7 is not compliant. The "skip" reading does: `Issue(#1 HELD A2) → Issue(#2 HELD A0, max_hold short) → Commit → Release(#2)` (4 steps), and `Issue(#1 ONCE) → Issue(#2 RESEND) → Prepare → Commit → Release(#1) → Interrupt(#1: IN_DOUBT) → Release(#2)` (7 steps). A third reading, "the forced commit releases what was held before it regardless of assurance", breaks E-1 (mutant `ignore-assurance`). So "block" is the only compliant reading, as the review said.
- Under "block", `Issue(#1 HELD A2) → Issue(#2 urgent) → Commit` (3 steps) reaches a state where the forced commit has sealed, #2's assurance is met, and #2 cannot leave until #1's vote or #1's `HELD → REFUSED` at its own `max_hold`; with #1 `ONCE` and in doubt, until the device or owner answers. The stopped vCPU waits that long, with no bound of its own; E-5's remedy (commit early) does not help because the commit is done. An untimed model shows that the wait is reachable, not that it is unbounded; how long it can be is an E-5 question [reasoned].
**Fix (proposed):** say in EC 3.3 that release is head-of-line per channel ("an effect starts only after every earlier held effect of its channel is `RELEASED`, `DISCARDED` or `REFUSED`"), and bound the wait: an urgent effect waits for earlier effects of its channel no longer than its `max_hold`, then is `REFUSED` (`ASSURANCE_TIMEOUT`); or effects sharing a channel declare one assurance level (upcast to the highest); and give an `IN_DOUBT` effect a bounded wait per channel before the owner is asked (the review's suggestion). Checked: the block reading in every pass run; the time bounds are not modelled.

**D3. E-7, read as written, fails on a channel shared by held and early-release effects.** (medium) [computed: run `witness-e7-literal-mixed`]
Trace (2 steps): `Issue(#1 HELD, channel 1) → Issue(#2 REPLAYABLE, channel 1)`: #2 has left, #1 has not. EC §5 puts both on one device path: "virtio-blk write | `INTERNAL` if [...] else `HELD` with read-back overlay"; "virtio-blk read | `REPLAYABLE` out" [source: EC §5]. The review sharpened it: `REPLAYABLE`'s three declared conditions are "Repeat-harmless [...], orphan-harmless, disclosure-harmless" [source: EC 3.2]; none is order-harmless, yet early release puts the effect ahead of earlier held effects on its channel.
**Fix (proposed):** state E-7 for held effects ("Per channel, held effects are released in issue order"), and either add "order-harmless with respect to earlier held effects on its channel" to the declared conditions of the early classes, or upcast an early effect that shares a channel with held ones to `HELD` (for a read, E-9's overlay answers it). Checked: `E7` (held reading) in every pass run.

**D4. What HALT does to an open transaction is unstated; "freeze" strands held effects.** (medium, Tier-2-first only) [computed: runs `reading-halt-freeze-t2f`, `held-t2f`]
Trace under Tier-2-first (4 steps, then deadlock): `Write → Issue(#1 HELD) → Fault (transaction stays OPEN, stopped) → Halt (freeze)`. #1 is `HELD` for ever. Under rollback first (D10) Tier 2 is consulted only with no transaction open (TX 4.6), so HALT never meets one: `reading-halt-freeze-rf` passes **by construction of the routing**, not as evidence for D10 (the review's point). D20 is redesigning HALT.
**Fix (proposed):** TX 4.2 should define HALT as `abort` of the open transaction without re-run (discard held effects, run obligations), the guest then frozen at a sealed generation. Checked: `held-t2f`, `latent-checks-t2f`, `nest-both-t2f` pass with it.

**D5. A response that arrives after its transaction aborted: two readings.** (medium-low, ambiguity) [computed: run `faithful-late-response`]
Trace (3 steps): `Issue(#1 REPLAYABLE: left) → Fault (abort: #1 ORPHANED; re-run) → RespArrive(#1)`. Under the log-then-deliver reading ("An input arriving during an open transaction is logged before delivery" [source: TX 4.4]) the response is logged and delivered to the re-run, which has not issued the request and will issue it again. Under the standing-rule reading ("A `RESPONSE` is dropped only if its effect was issued inside the aborted transaction", applied to any response whenever it arrives), it is dropped; the review proposed this reading, and with it IN1b holds (`inputs`, `inputs-e2`, `inputs-nest`). The text does not say which.
**Fix (proposed):** one line in IN-1: "a `RESPONSE` (or failure notice) whose effect's transaction has aborted is dropped whenever it arrives".

**D6. T-4 with a child open.** (low-medium) [computed: runs `reading-early-*`, `witness-forced-merge`, `reserve-*`]
With `Res = 2` and `nest-commit`/`nest-abort` the child exhausts the reserve. By reading:
- `merge-child`: T-4 read against the per-transaction reserve of `begin(kind, parent, reserve)` [source: TX 4.2] means the exhausted child "commits early", i.e. merges, then the top level commits. This meets T-4, T-8 and every encoded property (72 states, both tools), as the review said. It forces the child's result into its parent without its own decision (witness, 4 steps: `Write → BeginChild → Write → EarlyChild`): for a `SPECULATION`, "A child whose result is compared, then discarded or merged" [source: TX 4.6] loses its compare [reasoned].
- `abort-child`, then commit: violates T-4 ("does not abort"; `T4Act`, 4 steps).
- `seal-as-is`: violates T-8 (4 steps) and T-2 (6 steps: `Write → BeginChild → Write → EarlyChild → Commit → Fault`).
- `refuse` (an effect `REFUSED`, a write waits): drops output (`T4Act`, 7 steps: `Write → Prepare → Commit → BeginChild → Write → Write → EarlyChild`). EC 3.3 allows `REFUSED` for `NO_RESERVE` only "after an early commit was tried", which a child cannot try (T-8). With T-4 not checked, `refuse` terminates through the child's deadline (1,086 states, both tools); without the deadline it deadlocks (483 states, the first version's outcome). The first version's "deadlock" was therefore an artefact of the missing deadline, as the review said.
So "no literal reading works" was too strong: merge-child works, at the price of a forced merge.
**Fix (proposed):** amend T-4: "On exhaustion, a top-level transaction with no open child commits early. A child that exhausts its reserve aborts, as at its deadline, and its held effects are discarded." This matches the deadline rule of TX 4.1. Checked: `reserve-nest-commit`, `reserve-nest-commit-3`, `reserve-nest-abort`, `reserve-held` pass.

**D7. T-6's "abort [...] is transparent" is false for `COMPENSABLE` and `REVOCABLE` effects.** (low, wording) [computed: run `witness-abort-visible`]
Trace (3 steps): `Issue(#1 REPLAYABLE) → Issue(#2 COMPENSABLE: left) → Fault`: #2 is `COMPENSATING`; the outside saw the forward act and will see the inverse. The first version's witness was a `REPLAYABLE` effect left `ORPHANED`; EC 3.2 declares that class orphan-harmless ("the change is acceptable as it stands" [source: EC 3.2]), so in the declared sense it is transparent, and it no longer counts (the review's point). For held effects transparency is E-1 (a), which holds.
**Fix (proposed, wording):** "Abort, and restore to the horizon, are transparent to the outside for held effects and for `REPLAYABLE` ones as declared; `COMPENSABLE` and `REVOCABLE` effects of the aborted transaction are visibly compensated or revoked (EC 3.2)."

**D8. A failed prepare's return to `OPEN` has no bound.** (medium; new, from the review) [computed: run `faithful-prep-reopen`]
"States: `OPEN → PREPARING → COMMITTED` on success, `OPEN | PREPARING → ABORTED` otherwise; a failed `prepare` may return to `OPEN` if the caller keeps running" [source: TX 4.2]. With a corruption the checks keep detecting, `Prepare → PrepReopen → Prepare → ...` never ends: both tools report non-termination after a complete search of 3,848 states. TX 4.6 bounds re-runs by "the audit's retry budget"; nothing bounds this loop.
**Fix (proposed):** each return to `OPEN` spends the retry budget; when it is spent, the failed prepare aborts. Checked: the default model (`latent-checks`, 3,860 states, and every run with checks).

**Confirmations: situations the proposals say are reachable, reached; and where they say they are not** [computed]:

| # | Situation | Run | Trace | Source |
|---|---|---|---|---|
| C1 | Wrong but committed: corrupt state commits and a held effect computed from it is released | `witness-wrong-release-A0` (no checks), `witness-wrong-release-checkmiss` (checks that miss), `witness-wrong-release-A1-checkmiss`, `witness-wrong-release-A1-vacuous` | 6 steps each: `Write → LatentFault → Issue → Prepare → Commit → Release` | E-1 trace 1 [source: EC 3.5]; "the pre-commit checks are then the only guard" [source: EC 3.3]. **Conditional:** unreachable with checks that detect every corruption (`no-wrong-release-with-checks`, pass: a consequence of that assumption, not a finding); at A2, unreachable even with checks that miss, given a vote that never agrees on corrupt state (`no-wrong-release-A2-checkmiss`, pass); with a common-mode vote it is reached (`witness-wrong-release-A2-votemiss`, 8 steps, ending `Vote → Release`); A1 without checks is never released under A14's fail-closed reading (`no-wrong-release-A1-ran`, pass) |
| C2 | An urgent effect waits on another's assurance | `witness-urgent-blocked` | 3 steps | D2 |
| C3 | E-1 breach reported: a compensation failed | `witness-e1-breach-reported` | 4 steps: `Issue → Issue → Fault → CompFail` | EC 3.4 |
| C4 | In doubt: a `ONCE` release interrupted | `witness-in-doubt` | 9 steps, ending `Release → Interrupt` on the forced effect | EC 3.3, 3.4; limit L10 |
| C5 | Tier-2-first leaves a transaction open and stopped with held effects aging | `witness-stalled-hold-t2f` | 3 steps: `Write → Issue → Fault` | TX 4.6: "Rollback first avoids that state". `no-stalled-hold-rf` passes **by construction** (mode T2 is set only by a Tier-2-first fault), so it is not evidence for D10 |
| C6 | A reproducing fault without the retry budget never terminates | `mutant-no-retry-budget` | a cycle (9 states; TLC: `<>Terminated` violated) | TX 4.6: "A reproducing fault needs the audit's retry budget [...] or the pair abort/re-run does not terminate" |
| C7 | A forced merge of a child (D6, `merge-child`) | `witness-forced-merge` | 4 steps | D6 |
| C8 | Unbounded environment failures and no fairness: no termination | `once-envinf-weak` (`RELEASING ↔ IN_DOUBT`), `resend-envinf-weak` (re-send loop), `com-envinf-weak` (`COMPENSATING ↔ COMPENSATION_FAILED`) | cycles; TLC: `<>Terminated` violated. A `REVOCABLE` effect terminates even then, because EC 3.4 bounds the confirm retry (`tent`: no cycle without any fairness [computed]) | "Messages lost, duplicated, reordered or delayed without bound" [source: TX 3.2 F4]; `IN_DOUBT` and `COMPENSATION_FAILED` "are reported for as long as they last" [source: EC 3.4] |

## 7. Mutants

Each is a deliberately broken variant of one rule; both tools catch each with the trace below, step for step the same. They show that every encoded property can fail. Mutants marked [review] are the review's, re-implemented in both encodings of this model.

| Mutant | What it breaks | Program | Caught by | Trace (steps) | TLC s | Python s |
|---|---|---|---|---|---|---|
| `capture-every-write` | pre-image re-captured on every write, not the first (TX 4.3) | `held` | T2 | Write → Issue → Write → Fault (4) | 2.8 | 0.0 |
| `no-reprotect-child` | units not write-protected again at a child's begin (TX 4.3) | `nest-abort` | T2 | Write → BeginChild → Write → ChildDeadline (4) | 2.3 | 0.0 |
| `merge-overwrite` | child commit overwrites the parent's pre-images (TX 4.3) | `nest-commit` | T2 | Write → BeginChild → Write → Write → Issue → Issue → CommitChild → Fault (8) | 3.0 | 0.0 |
| `merge-drop` | child commit drops its pre-images (TX 4.3) | `nest-commit` | T2 | Write → BeginChild → Write → Write → Issue → Issue → CommitChild → Fault (8) | 2.7 | 0.0 |
| `abort-child-not-first` | top-level abort ignores the open child's pre-images (TX 4.2) | `nest-commit` | T2 | Write → BeginChild → Write → Write → Fault (5) | 2.4 | 0.0 |
| `child-abort-to-base` | child abort restores the parent's base values (TX test 2) | `nest-abort` | T2 | Write → BeginChild → ChildDeadline (3) | 2.2 | 0.0 |
| `rerun-no-pc-restore` | abort does not restore the vCPU (TX 4.2) | `held` | T2 | Write → Fault (2) | 2.5 | 0.0 |
| `commit-keeps-pre` | the successor `EPOCH` keeps the sealed transaction's pre-images (TX 4.3) [review] | `held` | T2 | Write → Prepare → Commit → Fault (4) | 3.0 | 0.0 |
| `release-before-commit` | held effects released at prepare (TX T-7) | `held` | E1 | Write → Issue → Prepare → Release (4) | 2.8 | 0.0 |
| `release-on-child-commit` | child commit raises the commit event (TX T-8) | `nest-commit` | T7 | Write → BeginChild → Write → Write → Issue → Issue → CommitChild (7) | 3.2 | 0.0 |
| `event-on-failed-check` | failed check raises the commit event (TX T-7) | `latent` | T7 | Write → Issue → LatentFault → Prepare → PrepFail (5) | 3.2 | 0.0 |
| `commit-ignores-check` | a generation is sealed after its check failed (TX T-7) [review, as a mutant] | `latent` | T7Seal | Write → LatentFault → Prepare → Commit (4) | 3.0 | 0.0 |
| `abort-keeps-held` | abort does not discard held effects (EC 3.4) | `held` | AbortEv | Write → Issue → Fault (3) | 2.7 | 0.0 |
| `child-abort-keeps-held` | a child's abort moves its held effects to the parent (EC 3.4, TX 4.6) [review] | `nest-abort-held` | AbortEv | Write → BeginChild → Issue → ChildDeadline (4) | 3.0 | 0.0 |
| `child-abort-hits-parent` | a child's abort also aborts the parent's records (TX T-8) [review] | `parent-held` | AbortEv | Issue → BeginChild → ChildDeadline (3) | 3.3 | 0.0 |
| `commit-drops-held` | the commit event discards committed held effects (EC 3.4; T-4 "does not drop output") [review] | `doubt` | NoCommittedDiscard | Issue → Prepare → Commit (3) | 3.0 | 0.0 |
| `refuse-a0` | a committed A0 effect may be `REFUSED` without an assurance wait (EC 3.4) [review] | `held` | EdgesOK | Write → Issue → Prepare → Commit → Timeout (5) | 3.0 | 0.0 |
| `no-obligation` | early release without recording the obligation (E-4) | `early` | E4 | Issue (1) | 2.7 | 0.0 |
| `held-as-replayable` | a `HELD` effect handled as `REPLAYABLE` (lowering, EC 3.2) | `held` | E1 | Write → Issue (2) | 2.2 | 0.0 |
| `unk-lowered` | an unknown class handled as `REPLAYABLE` (E-2) | `intunk` | E2 | Write → Issue → Issue (3) | 1.7 | 0.0 |
| `unk-long-resend` | an unknown class handled `HELD` A2 but `RESEND`, long `max_hold` (E-2) [review] | `intunk` | E2 | Write → Issue → Issue (3) | 1.8 | 0.0 |
| `no-compensate` | abort orphans a `COMPENSABLE` effect (EC 3.4) | `early` | E1 | Issue → Issue → Fault (3) | 1.6 | 0.0 |
| `force-in-child` | forced commit allowed inside a child (TX T-8) | `nest-abort` | T8 | Write → BeginChild → Write → Write → Issue → Issue (6) | 1.6 | 0.0 |
| `fc-skip-earlier` | forced commit sends the urgent effect before earlier held ones (EC 3.3) | `held` | E7 | Write → Issue → Write → Issue → Commit → Release (6) | 1.8 | 0.0 |
| `block-ignores-indoubt` | under "block", an earlier `IN_DOUBT` effect does not hold its channel (E-7) [review] | `doubt` | E7 | Issue → Issue → Prepare → Commit → Release → Interrupt → Release (7) | 1.9 | 0.01 |
| `ignore-assurance` | A2 effect released without its vote (EC 3.2) | `assure` | E1 | Issue → Issue → Commit → Release (4) | 1.4 | 0.0 |
| `exhaust-refuse` | on exhaustion, no child open, the effect is `REFUSED` without an early commit (T-4, EC 3.3) [review] | `held` | T4Act | Write → ExhaustRefuse (2) | 1.7 | 0.0 |
| `exhaust-abort-free` | on exhaustion, no child open, the transaction aborts and re-runs (T-4) [review, without spending a fault] | `held` | T4Act | Write → ExhaustAbort (2) | 1.7 | 0.0 |
| `no-reinject` | abort does not re-inject logged inputs (IN-1) | `inputs` | IN1a | UnsArrive → Fault (2) | 2.0 | 0.0 |
| `keep-responses` | abort re-injects responses to aborted effects (IN-1) | `inputs` | IN1b | Issue → RespArrive → Fault (3) | 1.7 | 0.0 |
| `child-keep-responses` | a child's abort re-injects responses to the child's own effects (IN-1, TX 4.2) [review] | `inputs-nest` | IN1b | Issue → BeginChild → Issue → RespArrive → AbortChildOp (5) | 1.9 | 0.0 |
| `no-reseed` | abort does not reseed entropy (IN-2) | `enttime` | IN2 | Draw → Fault → Draw (3) | 1.7 | 0.0 |
| `child-abort-no-reseed` | a child's abort does not reseed entropy (IN-2) [review] | `enttime` | IN2 | Draw → ReadClock → Write → BeginChild → ChildDeadline → Draw (6) | 1.9 | 0.0 |
| `clock-restored` | the clock is restored by abort (IN-3) | `enttime` | IN3 | Draw → Tick → ReadClock → Fault → Draw → ReadClock (6) | 1.9 | 0.0 |
| `no-retry-budget` | a fault does not consume the retry budget (TX 4.6) | `write` | termination | cycle (9 states) | 1.9 | 0.0 |
| `refuse-a0` | a committed A0 effect may be `REFUSED` without an assurance wait (EC 3.4) [review] | `held` | CommittedReleased (EdgesOK left out) | complete search; a committed A0 record ends `REFUSED` | 4.2 | 0.05 |

**An equivalent variant** (`equivalent-exhaust-abort`, [review]): "on exhaustion, abort and re-run, spending a guest-fault slot". Its step from any exhausted state is exactly `Fault`'s step from that state (same successor: abort, re-run, one fault fewer), so its transition relation equals the model's and no property of behaviours can tell them apart: TLC and Python both find 373 states, equal to `reserve-held` [computed]. A guest fault may happen while the reserve is exhausted, and T-4 does not forbid that. The variant that aborts *without* a fault (`exhaust-abort-free`) is a different relation, and `T4Act` catches it in 2 steps.

## 8. Response to the review

The review (adversarial, of the first version at `d09497d`) reproduced every count and trace of that version, then found the weak points below. Each is fixed or disputed here; evidence in sections 5 to 7.

| Review point (severity) | Verdict | What changed | Evidence [computed] |
|---|---|---|---|
| Nothing requires committed held output to be released; `EdgesOK` checked edges, not their labels (high) | **fixed** | `NoCommittedDiscard`; `EdgesOK` checks each edge's label; `CommittedReleased` leads-to | `commit-drops-held` caught by `NoCommittedDiscard` in 3 steps; `refuse-a0` by `EdgesOK` in 5, and by `CommittedReleased` with `EdgesOK` left out (678 states); every pass run holds all three |
| T-4 is a marker set inside one reading's action (high) | **fixed**, one variant **disputed** | `T4Act`, an action property that no checked action sets | `exhaust-refuse` and `exhaust-abort-free` caught in 2 steps. `x-exhaust-abort` as written is an equivalent variant (section 7): 373 = `reserve-held` 373 in both tools. Its step coincides with a guest fault, as the review itself observed, so it is not a weakness of any encoding |
| `fate` and `burnt` ghosts are updated in the operators they check (medium) | **fixed** | the transaction machine's view is derived from `n1`, `n2`, `ab`; `AbortEv` compares it with the effect machine's; `burnt` is marked by every abort, outside the reseed | `child-abort-hits-parent` caught by `AbortEv` in 3 steps, `child-abort-keeps-held` in 4, `child-abort-no-reseed` by IN2 in 6; `abort-keeps-held` now in 3 (was 6, by T7) |
| Checks and vote are perfect by construction (medium) | **fixed** | `CheckMiss`, `VoteMiss`; results stated as conditional; `T7Seal` and the `gchk` part of `T7` | witnesses with checks that miss (6 steps) and a common-mode vote (8 steps); `commit-ignores-check` caught by `T7Seal` in 4 steps |
| E-2 encoded weaker than its source (medium) | **fixed** | E2 checks the handled-as parameters and that the record waits only in a forced commit | `unk-long-resend` caught by E2 in 3 steps |
| Missing transitions: failed prepare back to `OPEN`, Tier-2-first check routing, child deadline, IN-1 at a child abort (medium) | **fixed** | `PrepReopen` (bounded; unbounded is D8), Tier-2-first routing of a failed check, `ChildDeadline`, child input logs | `faithful-prep-reopen` non-terminating; `latent-checks-t2f` 5,170; nesting runs with the deadline; `inputs-nest` 20,432 and `child-keep-responses` caught by IN1b in 5 steps |
| Liveness rests on finite failures and on `IN_DOUBT` being resolved (medium) | **fixed** (stated as conditional, and checked both ways) | `EnvInf` (unbounded failures), `SpecService` (strong fairness of each success step) | 3 runs fail to terminate without the fairness, 5 terminate with it (C8; section 5) |
| Python and TLC judge self-loops differently (low) | **fixed** | Python ignores self-loops (stuttering); a re-send under unbounded failures changes the state | `resend-envinf-weak`: both tools report non-termination (54 = 54); no run has a self-loop |
| Equal counts do not show independence (low) | **fixed** (wording) | section 1, "Two encodings, one author" | D-ref-impl-01 |
| C5 and D4's rollback-first runs pass by construction (low) | **fixed** (wording) | labelled as consequences of the routing definition | C5, D4 |
| Only A0 and A2; checks a global switch (low) | **fixed** | `Checks = some` (per generation), program `a1`, A2 = A1 + vote, A3 stated as not modelled, reading A14 | `a1-some` 18,878, `a1-some-checkmiss` 32,053; witnesses at A1 |

On the review's disputes of the first version's defects:

| Defect | Review | Verdict here |
|---|---|---|
| D1 | severity overstated: nothing waits on an `INTERNAL` record | **accepted**: low-medium, a completeness gap; fix unchanged |
| D2 | "skip" is not compliant; the residual is latency (E-5) | **accepted**: "block" is the only compliant reading; medium, E-5/latency gap |
| D3 | confirmed and stronger: no order-harmlessness in `REPLAYABLE` | **accepted**, added to D3 and its fix |
| D4 | confirmed under Tier-2-first only | **agreed** |
| D5 | a second reading exists (standing rule) | **accepted**: an ambiguity needing one line |
| D6 | partly an artefact: merge-child meets T-4; refuse deadlocks only without the deadline | **accepted** and computed: merge-child 72 states pass; refuse with the deadline terminates (1,086) but drops output (`T4Act`, 7 steps), which the review's model could not see |
| D7 | `REPLAYABLE` is orphan-harmless; the stronger witness is `COMPENSABLE` | **accepted**: witness changed (3 steps) |
| failed-prepare cycle | now computed | **accepted**: D8 |
| E-6 | agreed, [reasoned] | A12 |

## 9. How to run

```bash
# Python explorer, every run (about 5 minutes)
python3 architecture/spec/wp1-machines/transaction/explore_tx.py
python3 architecture/spec/wp1-machines/transaction/explore_tx.py --coverage      # 3.4 edges exercised
python3 -m pytest -q architecture/spec/wp1-machines/transaction/test_explore_tx.py

# TLC and Python together, compared (44 minutes of TLC time on a loaded 4-core machine)
python3 architecture/spec/wp1-machines/transaction/run_tlc.py /path/to/tla2tools.jar --json results.json
```

`--extended` adds two larger configurations (`nest-both` and `combo` with undetected faults, both with `Faults = 2`), not run for this version.

The jar is not committed; it was `tla2tools.jar` with SHA-256 `df7cef5d37bcca879817424c001696e07fd094d68a72690449af3045fd972469`, reporting "TLC2 Version 2026.11.28.004411". [`results.json`](results.json) is the record of the run reported in section 5. `TLA2TOOLS_JAR=/path/to/tla2tools.jar` makes the test file also run TLC on a sample of runs.

## 10. What this does not show

- That the proposals' prose is the only reading: section 4 lists the readings checked; others may exist. [reasoned]
- That the two encodings are independent of each other (section 1).
- Anything about the implementation: this checks the proposals' transition relation, not wp1's code. Tests 1 to 22 of TX §6 and EC §7 are still the implementation's check.
- Anything above D0, with more than one vCPU, more than one child level, A3, or real time (section 3).
- Prior-art claims of either proposal: [unverified] here.
