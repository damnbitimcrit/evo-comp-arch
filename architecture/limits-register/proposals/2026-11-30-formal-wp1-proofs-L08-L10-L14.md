# Proofs owed for wp1's limits WP1-L08, WP1-L10 and WP1-L14

- **Date:** 2026-11-30 · **Session:** `formal` (Formal architecture workstream, branch `ws/formal`)
- **Status:** proposals only. Nothing here is in the register, and the owner decides on adoption. The three JSON blocks are entries proposed for `../register.json`. They are not written there.
- **Inputs read in full:** wp1's limits file `architecture/limits-register/proposals/2026-11-30-wp1-limits.md` on `origin/ws/wp1` (entries L08, L10, L14). Its sources: `architecture/proposals/2026-11-30-wp1-effect-commitment.md` (**EC**; §3.2–3.7, §9 rows 1, 3, 8, §12) and `…-transactional-framework.md` (**TX**; §3.1 glossary, §3.2 fault model, §12). Also the design doc export (**doc**), lines 28–29 and 67–84 (rules 2–3, the limits register) and line 375 (holding I/O). The register's `README.md` and `schema.json`. Formal's L1–L11.
- **Executable checks:** [`2026-11-30-formal-wp1-proofs-L08-L10-L14/checks.py`](2026-11-30-formal-wp1-proofs-L08-L10-L14/checks.py), run with `python3 -I checks.py` (standard library only, under 1 s). Output: [`checks.out`](2026-11-30-formal-wp1-proofs-L08-L10-L14/checks.out). All 43 expectations pass. sha256 of `checks.py` at the time of the run: `aadbb2d898a662bd663df0c26112663715d0f1b2a4e04d7fe0cf6005fb26d230`. The verifier's own checks are [`verify.py`](2026-11-30-formal-wp1-proofs-L08-L10-L14/verify.py) and [`verify.out`](2026-11-30-formal-wp1-proofs-L08-L10-L14/verify.out) (section 6).
- **Evidence tags:** **[source]** a text opened in this pass and quoted or cited at a location. **[computed]** a result of `checks.py`. **[reasoned]** an argument; a complete proof in this file carries this tag too. **[unverified]** recall, or a citation that was not opened.

## 0. Summary

| wp1 id | wp1's category | Verdict here | Category proposed | Placeholder register id |
|---|---|---|---|---|
| L08 Released effects are outside the snapshot | undecided: "physical limit for physical actions, engineering constraint for the rest" | **Categorised.** True by definition (one-line proof). It is neither a physical limit nor an engineering constraint as stated. No physical law makes "physical actions" as a class unrecoverable. | **Mathematical impossibility (definitional)** | `L108` |
| L10 In-doubt act | claimed "mathematical result under stated failure assumptions" | **Proved in a corrected form.** A complete proof for the crash model (TX F2) and a second one for the lossy channel (TX F4). Two caveats for EC: a status query alone is not enough under F4, and deduplication needs ids that survive F2. | **Mathematical impossibility** (within the model) | `L110` |
| L14 Blocking atomic commit | claimed "mathematical result" | **False as stated, proved in a corrected form.** Three-phase commit is nonblocking under synchrony, reliable links and crash-stop failures short of a total failure, and Paxos Commit (with F ≥ 1) never waits on a single failed coordinator. The limit rests on a permanent partition, on asynchrony, or on a total failure, not on two-phase commit. Under TX's own F4 the corrected limit holds for every protocol. | **Mathematical impossibility** (within the model) | `L114` |

The placeholder ids are 100 plus wp1's local number, chosen so they fit `schema.json`'s pattern and do not collide with L1–L11. The curator renumbers them at filing.

None of the three is a **mathematical result** in the sense of the proposed fifth category (owner decision F-D5). Each *forbids* a goal under stated assumptions rather than bounding it. So the F-D5 decision does not change any category here. [reasoned]

### Sources opened in this pass

| Short | Work | Retrieved from | sha256 (prefix) |
|---|---|---|---|
| FLP | Fischer, Lynch, Paterson, "Impossibility of Distributed Consensus with One Faulty Process", *J. ACM* 32(2):374–382, 1985 | groups.csail.mit.edu/tds/papers/Lynch/jacm85.pdf | `80e1c33be45362d6` |
| Skeen81 | Skeen, "Nonblocking Commit Protocols", *Proc. ACM SIGMOD 1981*, 133–142 | web.eecs.umich.edu/~manosk/assets/papers/Ske81.pdf. A two-column scan; quotes are reconstructed from the OCR text | `62e2c997193d2ae6` |
| SS83 | Skeen, Stonebraker, "A Formal Model of Crash Recovery in a Distributed System", *IEEE TSE* SE-9(3), May 1983 | andrew.cmu.edu/course/15-440-sp15/assets/READINGS/skeen1983.pdf | `99eefcf0c6940be2` |
| BHG7 | Bernstein, Hadzilacos, Goodman, *Concurrency Control and Recovery in Database Systems* (Addison-Wesley 1987), ch. 7 "Distributed Recovery" | microsoft.com/en-us/research/wp-content/uploads/2016/05/chapter7.pdf (the authors' free edition) | `178594b1d62c0335` |
| GL | Gray, Lamport, "Consensus on Transaction Commit", MSR-TR-2003-96 (rev. 8 Sep 2005; "accepted by ACM Transactions on Database Systems") | microsoft.com/en-us/research/wp-content/uploads/2016/02/tr-2003-96.pdf | `7dc9ddb4ea656cb4` |
| Survey | Elnozahy, Alvisi, Wang, Johnson, "A Survey of Rollback-Recovery Protocols in Message-Passing Systems". The copy opened has no journal header; the published version is *ACM Comput. Surv.* 34(3), 2002, per EC | dpss.inesc-id.pt/~ler/docencia/tfd0405/bib/RollbackRecovery.pdf | `d79b15a00c200e48` |
| VJ | Varghese, Jayaram, "The Fault Span of Crash Failures", *J. ACM* 47(2):244–293, 2000 | courses.csail.mit.edu/6.895/fall02/papers/Varghese/jacm00.pdf | `82c0e700220a2b7b` |
| IK | IETF `draft-ietf-httpapi-idempotency-key-header-07` (15 Oct 2025; an Internet-Draft, not a standard). EC cites -09, which was not opened | ietf.org/archive/id/draft-ietf-httpapi-idempotency-key-header-07.txt | `956a446923d6b6cd` |

**Not opened, [unverified] wherever mentioned:**
- Gray, "Notes on Data Base Operating Systems" (1978): the generals paradox. No official full text was found.
- Lynch, *Distributed Algorithms* (1996), ch. 5 (coordinated attack, deterministic and randomized).
- Fekete, Lynch, Mansour, Spinelli, *J. ACM* 40(5), 1993. Only VJ's description of it was read.
- Guerraoui's papers on nonblocking atomic commit and failure detectors.
- Halpern and Moses (1990).
- Dwork and Skeen (1983).

---

## 1. WP1-L08 · Released effects are outside the snapshot

### 1.1 What wp1 states

- **Rules out:** "undoing, by restoring internal state, an effect that has left the machine's control".
- **Rests on:** "the outside world is not in the write set that a checkpoint captures".
- **Category:** undecided. EC §9 row 1 proposes "physical limit for physical actions, engineering constraint for the rest; Formal to settle". wp1's file adds that a physical-limit label "needs a named physical basis per effect class, which the proposal does not give".

### 1.2 Model

[reasoned] The model follows TX §3.1 and EC §3.1–3.2:

- **State.** The world's state is a pair (i, o) ∈ I × O. I is the recoverable domain R(t): everything a restore writes, which is guest memory and volumes under the checkpoint's copy-on-write. Held effects that have not been released are discarded by the abort, so for this model they count as inside. O is everything else: devices, peers, people.
- **The machine's operations.**
  - Internal steps change i only.
  - An *effect* e maps (i, o) to (i′, f_e(i, o)). It is the machine's only way to change O. That is EC E-8 (mediation). An unmediated path is WP1-L11 and lies outside this model.
  - A *restore* ρ_g, for a retained generation g ∈ I, maps (i, o) to (g, o).
- **The outside** changes O by its own transitions, which may include other agents' actions.
- **Undo.** "Undoing e by restore" means a restore after e that leaves the outside in a state consistent with the restored g. Write C(g) for the set of outside states that some execution from g without e could produce, together with the outside's own transitions.

### 1.3 Statement and proof

**Proposition 8.1.** [reasoned] A restore never changes the outside. Hence a restore never undoes a released effect whose change is not already in C(g).
*Proof.* ρ_g(i, o) = (g, o) by definition, so O after the restore equals O before it. ∎

**Proposition 8.2 (what can make the outside consistent again).** [reasoned] After an abort following e, the outside state o lies in C(g) only through one of four routes. They correspond to EC §3.2's five classes, with INTERNAL and HELD as the two variants of route (H). The correspondence is not exact for (P) and (V); see the note after the proof:

- **(H)** e never changed O. Either e is still held (`HELD`), or its target is in I (`INTERNAL`).
- **(P)** e's change already lies in C(g): it is harmless to repeat, to leave orphaned and to disclose (`REPLAYABLE`).
- **(C)** A later effect of the machine maps o back into C(g) (`COMPENSABLE`). This is a new forward effect, not a restore.
- **(V)** A transition of the outside maps o back into C(g) (`REVOCABLE`): the receiver discards.

*Proof.* After the abort, O changes only by machine effects or by the outside's own transitions, by the model. The restore contributes nothing (8.1). Either o ∈ C(g) at the abort, or o ∉ C(g). In the first case e never changed O (H), or its change lies in C(g) (P), or a machine effect (C) or an outside transition (V) already put O back before the abort. In the second case some later transition puts it back: one by the machine is (C), one by the outside is (V). ∎

**How exact the correspondence is** (added by the verifier, section 6). [reasoned]
- (P) is a condition on the outside state at the abort, so it captures `REPLAYABLE`'s *orphan-harmless* condition. It captures *disclosure-harmless* only if what observers know counts as part of O. It does not capture *repeat-harmless*, which constrains the re-run's later re-issue of e. That happens after the abort and is outside 8.2's criterion.
- (V) is any transition of the outside, including a third party that happens to overwrite the target. Only a cooperating receiver's discard (`REVOCABLE`, EC §3.7) is a route the machine can rely on.

The case split itself is exhaustive, but trivially so: every change to O comes from the machine or from the outside. The substance is in the mapping to the classes, and that mapping is an interpretation, not a theorem.

This confirms EC §3.2's "Exhaustive?" paragraph within the model, subject to the two qualifications just given. The model's assumptions are the paragraph's own exclusions: unmediated paths (WP1-L11), and resources consumed, such as time, energy and wear (WP1-L19). [reasoned]

### 1.4 Assumptions, and the ways around

Each way around drops exactly one assumption. [reasoned]

| Assumption | Dropped by | Cost or bound |
|---|---|---|
| A8.1 The target lies outside what the restore writes | Bring the target inside: a copy-on-write volume, an overlay, or a peer that restores with you (a coordinated distributed checkpoint, the survey's consistent global state) | Engineering: what can be mediated and captured. Physically bounded for unknown quantum state, which cannot be copied into a snapshot (D-3; TX IN-4) |
| A8.2 The effect has been released | Hold until the covering commit (E-1) | Output-commit latency: formal L2 / WP1-L09, WP1-L13 |
| A8.3 Recovery is by restore alone | Compensation by the sender, or revocation by a cooperating receiver | Compensation reaches the target, not observers (WP1-L15; the [computed] check below shows it). Revocation is bounded by D-5, see below |
| A8.4 The change matters | Declare the effect `REPLAYABLE`, with its three conditions | A declaration is a claim (EC §3.6) |

**Where physics enters, and where it does not.** [reasoned]

- **Speed of light (D-5, in the doc).** Let a recall or revoke r be issued from the place of the release event e, at any time after it. Then the causal future of r is strictly inside that of e. Every event in the difference (for a receiver at distance d, anything it does in [t_e + d/c, t_r + d/c)) *can* depend on the effect, and no recall can influence it. So, with no lower bound on how long the effect takes to arrive, no recall is *guaranteed* to arrive first. `REVOCABLE` then works only because the receiver *promises* not to act on a tentative effect (EC §3.7, promise 1). In effect the receiver joins the recoverable domain.
  - *Corrected by the verifier* (section 6). The earlier text said "revocation is never a physical recall that overtakes the effect". That is false as a universal statement. An effect that propagates at speed v < c, or waits in a queue, is overtaken by a recall issued within d(1/v − 1/c) of the release. Over 1000 km of fibre (v ≈ 2c/3) that window is 1.67 ms [computed: verify.py V7]. Physics forbids overtaking only an effect that travels at c or has already arrived. A sender that relies on overtaking needs a known lower bound on the effect's delay. That amounts to the channel holding the effect, which is A8.2, not A8.3.
  - This bounds the A8.3 sidestep; it does not make L08 a physical limit.
- **No-cloning (D-3, in the doc)** bounds the A8.1 sidestep for quantum state.
- **No physical law** makes "physical actions" as a class unrecoverable.
  - A valve can be closed, which is compensation. A dispensed banknote can be offset by a debit to the account, which again acts on the target and not on the cash in the customer's hand.
  - A network packet read by a person cannot be unread.
  - The survey's own examples are a printer and an ATM, and its "outside world process" is a *modelling choice*: "This special process cannot fail, and it cannot maintain state or participate in the recovery protocol. Furthermore, since this special process models irreversible effects in the outside world, it cannot roll back." [source: Survey §2.3 "Interactions with the Outside World"]
  - EC itself says "A sent packet is no more recallable than an actuation" (EC §3.2).
  - The real line runs between effects that have a recovery route (H, P, C, V) and those that have none, which can only be held. It does not run between physical and digital effects.
  - A thermodynamic argument would bound the *cost* of compensating a dissipative act (work, exported entropy). It would not forbid the compensation. It is not developed here, and no source was opened. [reasoned]

### 1.5 Category, with justification

The doc defines the categories by what can revise them. "Physical limits can be revised by new evidence. Mathematical results cannot be overturned, only sidestepped by changing their assumptions" (doc:67), and engineering limits are "research objectives, not permanent architectural restrictions" (doc:29). [source: doc]

- **Not a physical limit.** No experiment could revise 8.1, because it is not a claim about nature. It holds wherever "restore" means writing the domain only. No physical law is named, and none applies to "physical actions" as a class (§1.4).
- **Not an engineering constraint *as stated*.** No engineering progress makes a restore change state outside the domain while that state stays outside. What engineering changes is how much lies outside (A8.1), how cheap holding is (A8.2), and which non-restore recoveries exist (A8.3). Those are WP1-L09, L11 and L13, and D12's investigation.
- **Not an open question.** Nothing is unresolved.
- **Mathematical impossibility, of the definitional kind.** It is proved from the model's definitions in one line and can only be sidestepped by changing its assumptions. Formal's own L10 ("a logical consequence") is the precedent. The label must not suggest depth; the title says "definitional".

Why file it at all: the doc's rollback sentence ("so a rollback never has to un-send a packet", doc:375) and D12 need an entry that names the four sidesteps and keeps "physical limit" off it. If the owner prefers the register not to carry definitional entries, the content can be kept as a note under WP1-L15 and WP1-L11 instead. [reasoned]

### 1.6 Executable check [computed]

`checks.py: l08()` enumerates all 3,905 traces of length 1 to 5 over {internal write, issue effect, observer reads, abort, compensate}. The effect is a non-idempotent increment mod 3. Each trace runs in the modes RELEASED, HELD and INTERNAL.

- The abort never changes the outside (3,905 × 2 runs).
- In the 111 traces with one effect before one abort and no compensation, a released effect survives the abort, while HELD and INTERNAL leave no trace. The HELD line is vacuous (verifier, section 6). The toy has no commit or release operation, so a held effect reaches the outside in no trace at all, abort or not. It shows that an unreleased effect leaves no trace, not that hold-until-commit is correct.
- In the 6 traces with effect, observation, abort and compensation, compensation restores the target and not the observer (the WP1-L15 boundary).

This checks the model's encoding and shows the sidestep routes. It is not independent evidence for a statement that is true by definition.

### 1.7 Proposed register entry

```json
{
  "id": "L108",
  "title": "Restoring internal state cannot undo a released effect (definitional)",
  "category": "mathematical-impossibility",
  "rules_out": "Undoing, by restoring the recoverable domain (a snapshot or retained checkpoint generation), any change an effect made outside that domain. A restore writes only the domain, so the outside after a restore is exactly the outside before it",
  "rests_on": "Four assumptions, each a way around: the effect's target is outside what the restore writes; the effect has been released; recovery is by restore alone; the change matters (it is not harmless to repeat, to leave orphaned and to disclose). Also that every path from the machine to the outside is an effect the gate sees (unmediated paths are WP1-L11). It rests on no physical law: no law makes 'physical actions' as a class unrecoverable",
  "stays_open": "Hold until the covering commit (cost: L2 / WP1-L09, WP1-L13). Bring the target inside the domain (copy-on-write volumes, overlays, a peer that restores with you in a coordinated checkpoint). Declare the effect harmless (REPLAYABLE). Recover by something other than restore: a compensating effect by the sender, which does not reach observers (WP1-L15), or a discard by a cooperating receiver (REVOCABLE). Physics bounds only the sidesteps. A recall issued after release cannot reach anything the effect caused at light speed, and is guaranteed to overtake the effect only given a known lower bound on the effect's delay (D-5). So revocation works by the receiver's promise not to act, not by recall. An unknown quantum state cannot be brought inside (D-3)",
  "evidence": [
    "Proposition 8.1 (one-line proof) and 8.2 (case split; confirms EC 3.2 'Exhaustive?' within the model) [reasoned: architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L08-L10-L14.md section 1]",
    "The rollback-recovery survey models the outside world as a process that 'cannot fail, and it cannot maintain state or participate in the recovery protocol' and so 'cannot roll back': a modelling assumption, not a physical law [source: Elnozahy, Alvisi, Wang, Johnson, survey, section 2.3]",
    "Exhaustive trace check: restore never changes the outside; HELD and INTERNAL leave no trace; compensation restores the target and not an observer [computed: 2026-11-30-formal-wp1-proofs-L08-L10-L14/checks.py, l08()]",
    "Category: physical-limit rejected (no law named; EC 3.2 itself: 'A sent packet is no more recallable than an actuation'); engineering-constraint rejected as stated (engineering moves the boundary, not the statement) [reasoned]"
  ],
  "status": "proposed",
  "origin": "WP1-L08 (origin/ws/wp1:architecture/limits-register/proposals/2026-11-30-wp1-limits.md; EC section 9 row 1); proof and category in architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L08-L10-L14.md. Placeholder id"
}
```

---

## 2. WP1-L10 · In-doubt act

### 2.1 What wp1 states

- **Rules out:** "performing a non-idempotent external act exactly once across a fault that falls between the act and the record of it".
- **Rests on:** "act and record are two events; a sender that can crash between them cannot tell 'done' from 'not done' without the receiver's help".
- **Open:** "sidestepped by receivers that deduplicate request ids".
- **Owed:** "a precise statement under the fault model of TX §3.2 and a proof or verified citation".
- **Context:** EC §3.3: "No ordering of the two steps closes that window; it can only be reported, or removed by a device that deduplicates a request id". EC §3.4 lets an `IN_DOUBT` effect go to `RELEASING` when the device answers "not done".

### 2.2 Model M10-crash (TX F2)

[reasoned]

- **Sender S** (the supervisor) has stable storage σ, which survives a crash (TX D1), and volatile state, which a crash destroys. S's atomic steps are: local computation; a write to σ; *issuing the act* (one command `do` to the device); receiving a message.
- **Device D** performs the act once for every `do` it receives. It is non-idempotent: k commands give k acts.
- **"No help":** no message that S receives after its restart depends on whether, or how often, D acted. An acknowledgement still in flight at the crash, or an answer to a query, would be help. The simplest case is that D sends nothing.
- **Channel S→D:** reliable and immediate, which is the strongest case for the sender.
- **Faults:** S may crash at most once, between any two of its steps (F2, fail-stop). After restart S runs a recovery procedure whose only inputs are σ and D's uninformative messages. One crash is enough for the impossibility.
- **Success:** in every execution, for every crash point and for no crash, D performs the act exactly once.

### 2.3 Theorem and proof

**Theorem 10.1.** [reasoned] No sender protocol succeeds.
- For every deterministic protocol there is a crash point after which the act is performed 0 times or at least 2 times.
- For every randomized protocol, a crash adversary that watches the run fails it with probability at least 1/2.

*Proof (deterministic).* Let E be the crash-free execution. If E does not perform exactly one act, we are done. Otherwise E has exactly one issuing step s.
- Let σ* be the content of σ just before s. Issuing a command is not a write to σ, so σ* is also the content just after s.
- Let E⁻ crash immediately before s, and E⁺ immediately after it.
- Both recoveries start from σ* with the same (uninformative) input, so they are the same execution and issue the same number k of further commands.
- E⁻ performs k acts and E⁺ performs 1 + k. Both cannot equal 1. ∎

*Proof (randomized).* The adversary watches the run and crashes S at its first issuing step, just before or just after it.
- Condition on the run's prefix up to that step. The stable content is the same in both cases, so the number K of commands the recovery issues has the same distribution in both.
- P(success | crash before) = P(K = 1) and P(success | crash after) = P(K = 0), and these sum to at most 1.
- So for each prefix one of the two choices fails with probability at least 1/2. The adversary takes that one. A run with no issuing step performs zero acts and fails anyway. ∎

*Verifier's notes on the randomized proof* (section 6). [reasoned unless tagged]
- The adversary must know, before step s runs, that s will issue. The model allows this: a coin flip is a local-computation step, so the next step's kind is fixed before it runs.
- If one atomic step could both flip a coin and issue, the bound still holds. Before each step that might issue, the adversary crashes if P(K = 1) ≤ 1/2 from the current stable state. Otherwise it lets the step run and crashes just after it if it issued, where success is P(K = 0) < 1/2. If the step did not issue, the adversary repeats this at the next step.
- The bound 1/2 is tight. "Issue once; on recovery issue 0 or 1 command, each with probability 1/2" has worst-case failure exactly 1/2 [computed: verify.py V2].

**Notes on the proof.** [reasoned]
- It does not depend on the order of record and act. With "intent, then act" the bad pair is still the crash before and after s. That confirms EC §3.3's sentence.
- It does not depend on how short the window is: the adversary needs only the two adjacent crash points.
- It covers acknowledgements: an ack that S loses in the crash, and that D does not resend, is uninformative.

### 2.4 Model M10-loss (TX F4) and theorem

[reasoned]

- **The model.** S never crashes. The channel may lose messages in both directions. D acts once per `do` it receives and acks each one.
- **Theorem 10.2.** If the adversary may lose even one message, no deterministic sender strategy guarantees exactly one act.
- **Proof.** If the loss-free run issues no `do`, it performs zero acts. Otherwise let the first `do` be issued.
  - In X, that `do` is lost.
  - In Y, it is delivered, the act happens, and its ack is lost.
  - Each run uses one loss, and in each S receives nothing in reply, so S's view is identical up to its next send. In that view S either never sends again, and X performs 0 acts, or sends a second `do`, and in Y it is delivered and the act happens twice. ∎
- **Duplication.** F4 also allows duplication. Then the adversary can duplicate the first `do`, and a non-deduplicating D fails trivially.
- **Randomized senders** (verifier, section 6). [reasoned] The same pair X, Y gives failure probability at least 1/2. S's view is the same in both up to its next send, so the probability q that S sends again before any reply is the same in both. X succeeds only if S sends again and Y only if it does not, so P(success in X) + P(success in Y) ≤ q + (1 − q) = 1. This supports the JSON's "the same holds" for the lossy channel.

### 2.5 Assumptions, and the ways around

Each row drops exactly one assumption of 10.1 or 10.2, in a model where the receiver does not crash. The toy-model column is [computed].

**Qualification (verifier, section 6).** TX F4 also says "a peer may crash". A receiver that can crash between its own act and its own record faces Theorem 10.1 itself. So under F4 the A10.2 and A10.3 rows work only with A10.1 dropped *at the receiver*: its act and its record of the id (or of "done") must be one failure-atomic step, and that record must survive the receiver's crash. With act-then-record, some run acts twice. With record-then-act, some run acts zero times. With the two atomic, every run acts once [computed: verify.py V3].

| Assumption | Dropped by | In the toy model |
|---|---|---|
| A10.1 The act and the record of it are separate atomic steps | Act and record in one failure-atomic step: the record kept where the act happens, or a transactional receiver whose commit is the act | 22 protocols of length ≤ 2 succeed once an atomic "act and record" step is allowed |
| A10.2 The receiver tells the recovering sender nothing | A truthful status query ("did you perform id r?"). **Under F4 this is not enough on its own**: a copy of the original `do`, delayed without bound, can arrive after D answered "not done", and the re-issued command then makes a second act. The receiver must also *fence*, refusing any later copy of a request it has answered "not done" for [reasoned]. Fencing brings back what A10.3 needs [computed: verify.py V4]. The receiver must recognize copies, so requests need ids. The re-issue needs a fresh id, because re-issuing under the fenced id acts zero times. The fence must be kept as long as a copy can arrive, because a fence purged before a late copy arrives acts twice | 928 (program, query-recovery) pairs succeed in the crash model |
| A10.3 The receiver performs every request (no request ids) | Deduplication by a request id. Under F4 this needs: (i) the id written to stable storage before the first send, at a durability that survives F2 (at D0, as wp1 builds, a supervisor crash can lose the counter and re-use ids; EC §3.8's `effect_id` must therefore be D1); and (ii) the receiver keeps the id at least as long as any copy can still arrive, which F4's unbounded delay makes unbounded. A per-sender monotone sequence number (keep only the high-water mark) or a bounded message lifetime makes this finite [reasoned]. The high-water mark works only if the receiver accepts requests in sequence order, for example with one outstanding request per sender. Under F4 reordering, a receiver that accepts out of order would treat a late lower id as a duplicate and never perform it (verifier, [reasoned]). The Idempotency-Key draft lets the receiver ("MAY") purge keys after an expiry it "SHOULD" publish, and answer a retry that arrives before the original completes with a conflict error [source: IK §2.3, §2.6], so it is exactly-once only within that expiry | 3,224 pairs succeed in the crash model; with one possible loss, a deduplicating device admits 2, 64 and 22,528 successful strategies for R = 2, 3, 4 |
| A10.4 The sender can crash between steps (F2), or the channel can lose or duplicate (F4) | No crash during release. TX's D0 claim covers guest faults (F1) only, which do not interrupt the supervisor, so an act the supervisor performs is not in doubt under F1 alone | Solvable with no loss, for each R = 1 to 4 |
| A10.5 The goal is exactly-once | Weaken it: at most once (`retry = ONCE` with the in-doubt report) or at least once (`RESEND`) | Both are achievable |

**Not ways around:**
- Reordering record and act.
- Randomization (failure probability stays at least 1/2).
- Faster stable storage.
- **Changing the adversary does turn this into an engineering quantity.** If crash times are independent of the protocol, the probability of an in-doubt act is about the crash rate times the window's length. That is measurable, but it is a different model, not a sidestep of 10.1. [reasoned]

**Relation to classical results.**
- wp1 and TX §12 name the Two Generals problem and "exactly-once delivery arguments" from recall. L10 does not reduce to Two Generals. That problem is agreement over a lossy channel with no crash, which is Theorem 14.1 below. Theorem 10.1 is a local indistinguishability argument and needs no channel failure at all. [reasoned]
- The nearest classical result found is Fekete, Lynch, Mansour and Spinelli (1993). VJ describes it as showing "that no Data Link protocol could work correctly under these assumptions", meaning nodes without nonvolatile memory and links that lose messages [source: VJ §1; FLMS itself unverified]. Theorem 10.1 differs: it allows stable storage, and the act happens outside it.

### 2.6 Category, with justification

**Mathematical impossibility (within the model).** [reasoned]
- 10.1 and 10.2 forbid exactly-once outright under the stated assumptions, with complete proofs. They are sidestepped only by changing those assumptions (§2.5).
- They are not a "mathematical result" in the F-D5 sense, which would bound without forbidding.
- They are not physical: no experiment bears on them.
- They are not engineering: no engineering progress removes them while A10.1 to A10.5 hold.
- wp1's wording is right in substance. The correction makes the assumptions precise and adds the F4 version, which yields the two caveats on the status query and on id durability.

### 2.7 Executable checks [computed]

`checks.py: l10_crash()`:
- **Base enumeration.** The stable cell takes 3 values. Programs have length ≤ 4 over {write(v), issue}, which is 341 programs, crossed with 27 recovery maps (stable value → 0, 1 or 2 further commands). Of the 9,207 pairs, **none** achieves exactly-once.
- **Location of the failure.** In every pair whose crash-free run is correct, the failure is at the crash just before or just after the first issuing step.
- **Sidesteps.** Atomic act and record, a deduplicating device and a truthful status query each admit solutions. At-most-once and at-least-once are each achievable.

`checks.py: l10_loss()`:
- **Enumeration.** All deterministic strategies over R = 1 to 4 synchronous rounds: maps from the history of ack bits to send or not send, 32,768 strategies at R = 4.
- **Adversary.** It may lose one message, the `do` or its ack.
- **Results.** No strategy achieves exactly-once with a non-deduplicating device. All R are solvable with no loss, and R ≥ 2 is solvable with a deduplicating device.

### 2.8 Proposed register entry

```json
{
  "id": "L110",
  "title": "In-doubt act: exactly-once needs a record at the receiver",
  "category": "mathematical-impossibility",
  "rules_out": "Performing a non-idempotent external act exactly once, by any sender protocol, deterministic or randomized, when the sender can crash and lose volatile state between any two steps (TX F2) and the receiver neither deduplicates requests nor tells the recovering sender whether it acted. Every protocol has two adjacent crash points, just before and just after the step that issues the act, from which recovery cannot tell 'done' from 'not done'; a randomized protocol fails with probability at least 1/2 against a crash adversary that watches the run. The same holds with no crash when the channel can lose one message (TX F4)",
  "rests_on": "(1) the act and the sender's record of it are separate atomic steps; (2) after a crash the sender learns nothing from the receiver about whether the act happened; (3) the receiver performs every request it receives; (4) the sender can crash between steps, or the channel can lose or duplicate messages; (5) the goal is exactly-once, not at-most-once or at-least-once",
  "stays_open": "Dropping any one assumption gives exactly-once, in a model where the receiver does not crash: act and record in one failure-atomic step (the record kept where the act happens); a truthful status query, which under F4's unbounded delay must also fence (refuse a late copy of a request answered 'not done'), which needs request ids, a fresh id for the re-issue and a fence kept as long as any copy can arrive; a receiver that deduplicates by a request id that the sender persisted before the first send, at a level that survives F2 (D1), and that the receiver keeps as long as any copy can arrive (a per-sender monotone sequence number with in-order acceptance, or a bounded message lifetime, makes that finite). If the receiver can crash (F4: 'a peer may crash'), the status-query and deduplication routes also need the receiver's act and its record to be one failure-atomic step that survives its crash; no sender crash during release (at D0 the claim covers guest faults only). Or weaken the goal: retry=ONCE with the in-doubt report, or RESEND. Reordering record and act, randomization and faster storage do not help. With crash times independent of the protocol, the in-doubt probability is about crash rate times window length, a measurable engineering quantity",
  "evidence": [
    "Theorem 10.1 (crash model, deterministic and randomized) and Theorem 10.2 (lossy channel), complete proofs [reasoned: architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L08-L10-L14.md section 2]",
    "Exhaustive check: 9,207 sender programs x recovery maps, none exactly-once; each dropped assumption admits solutions; all 32,768 strategies over 4 rounds fail with one possible loss, deduplication fixes it [computed: 2026-11-30-formal-wp1-proofs-L08-L10-L14/checks.py, l10_crash(), l10_loss()]",
    "Not a reduction to Two Generals, which is agreement under loss (see L114); nearest classical result: Fekete, Lynch, Mansour, Spinelli 1993, no correct data link protocol with crashing nodes without nonvolatile memory over lossy links [source: Varghese and Jayaram, J. ACM 47(2), 2000, section 1, describing it; FLMS itself unverified]",
    "Idempotency-Key draft: keys may expire under a published policy; a retry before the original completes gets a conflict error [source: draft-ietf-httpapi-idempotency-key-header-07, sections 2.3 and 2.6]",
    "Verifier: the randomized bound 1/2 is tight; with a receiver that can crash, deduplication without an atomic act and record acts twice or zero times; a status query with fencing needs ids, a fresh id for the re-issue and a fence that outlives every late copy [computed: 2026-11-30-formal-wp1-proofs-L08-L10-L14/verify.py, V2-V4]"
  ],
  "status": "proposed",
  "origin": "WP1-L10 (origin/ws/wp1:architecture/limits-register/proposals/2026-11-30-wp1-limits.md; EC section 9 row 3, section 3.3); proof in architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L08-L10-L14.md. Placeholder id"
}
```

---

## 3. WP1-L14 · Blocking atomic commit

### 3.1 What wp1 states

- **Rules out:** "all-or-nothing effects across machines with no participant ever waiting on a failed coordinator".
- **Rests on:** "the in-doubt state of two-phase commit".
- **Open:** "sidestepped where tentative-then-confirm is enough".
- **Evidence:** [unverified]. EC §3.7 quotes only a tertiary source, and EC §12 says "a proof that blocking is unavoidable" was not confirmed.

### 3.2 Verdict on the statement as given

**It is false as a universal claim, and it rests on the wrong thing.** [source + computed]

- **Synchronous, crash-only systems.** Skeen's model assumes "(1) point-to-point communication is possible between two operational sites (i.e. the network never fails), (2) the network can detect the failure of a site (e.g. by a 'timeout') and can reliably report this to an operational site" [source: Skeen81 §1]. In that model, three-phase commit is nonblocking: "A protocol that never requires operational sites to block until a failed site has recovered is called a nonblocking protocol" [source: Skeen81 §1], and his three-phase protocols satisfy the necessary and sufficient conditions (§3.4 below). BHG: "For systems built to tolerate only site failures, the first variation of 3PC has the advantage over 2PC that it completely eliminates blocking (except, unavoidably, in the event of total failures)" [source: BHG7 §7.5, p. 240].
- **No single failed coordinator.** GL: "Paxos Commit … uses 2F + 1 coordinators and makes progress if at least F + 1 of them are working properly" [source: GL abstract]. No participant then waits on *a* failed coordinator, provided F ≥ 1: "The classic Two-Phase Commit algorithm is obtained as the special F = 0 case of the Paxos Commit algorithm" [source: GL abstract].
- **Two-phase commit is a protocol, not the limit.** It blocks even where nonblocking protocols exist: "2PC may cause blocking even if only non-total site failures take place" [source: BHG7 §7.5, p. 240]. So "the in-doubt state of two-phase commit" is a property of one protocol.

**What is true, and is the strongest version.** Theorems 14.1 to 14.3 below. Under TX's own fault model, F4 ("lost, duplicated, reordered or delayed without bound; a peer may crash"), 14.2 applies: it needs only unbounded delay and one crash. 14.1 applies too if F4's losses include a permanent partition, which F4's wording does not settle. F2 on every machine (a site-wide power loss) is a total failure, so 14.3 applies as well. So in ECA's setting the corrected limit holds for *every* atomic commit protocol, not only for 2PC. [reasoned]

**Where wp1's sentence is true as written** (verifier, section 6). Read literally ("no participant *ever* waiting on a failed coordinator"), wp1's sentence is true in any model where a total failure is possible, even with synchrony and reliable links. BHG: "If communication failures or total failures are possible, then every ACP may cause processes to become blocked" [source: BHG7 §7.3, p. 226]. Skeen's protocols are nonblocking only "as long as one of those k sites remains operational" [source: Skeen81 §4, the Corollary]. What is false is the reason wp1 gives, 2PC's in-doubt state, and the claim's reach into models that exclude loss, asynchrony and total failure. [reasoned]

### 3.3 Model

These are BHG's conditions [source: BHG7 §7.3, p. 224].

- **Participants and decisions.** There are n ≥ 2 participants (one may serve as coordinator). Each has a vote in {Yes, No} and may reach one decision in {Commit, Abort}.
- **AC1** "All processes that reach a decision reach the same one."
- **AC2** "A process cannot reverse its decision after it has reached one."
- **AC3** "The Commit decision can only be reached if all processes voted Yes."
- **AC4** "If there are no failures and all processes voted Yes, then the decision will be to Commit."
- **NB (nonblocking termination).** Every participant that does not fail eventually decides. Skeen and Stonebraker: "protocols in which operational sites never suspend because of a failure" [source: SS83 §II].
  - *Verifier's note* (section 6). BHG call a process blocked when it "must await the repair of failures before proceeding" [source: BHG7 §7.3, p. 225]. NB as defined here coincides with that only when failures may be permanent. That is true of the runs the proofs use: 14.1's run that loses every message forever, and 14.2's process that never starts. If every failure is eventually repaired, "eventually decides" can be met by waiting for the repair, which BHG and SS83 call blocking [computed: verify.py V5]. NB should be read as "decides in every run, including runs in which failures persist".
- **Failure modes considered.** Crash-stop of participants (TX F3) and crash-recovery from stable storage (TX F2; Theorem 14.3). Message loss or partition, and unbounded delay (TX F4).

### 3.4 Theorems and proofs

**Theorem 14.1 (unbounded loss; synchronous rounds; no crash).** [reasoned] No deterministic protocol satisfies AC1, AC3, AC4 and NB when any set of messages may be lost. This holds for n = 2, and so for every n ≥ 2: group the participants into two sides and lose every message between them.

*Proof.*
- **A uniform deadline.** NB requires both processes to decide in every run, including the run that loses everything. The tree of run prefixes is finitely branching (inputs, and 4 loss choices per round for n = 2). If every infinite path has a finite decision point, the tree of undecided prefixes is finite by König's lemma. So there is a uniform round R by which both processes have decided.
- **The chain.** Let α₀ be the run with both votes Yes and no loss; by AC4 both decide Commit. Order the 2R messages from the last round backward, and let α_{k+1} be α_k with the next message m also lost.
- **Each step preserves the decision.** Every message of a later round is already lost in both runs. So the sender of m receives the same messages in α_k and α_{k+1}, has the same view at round R, and decides the same. By AC1 the receiver decides the same as the sender in each run.
- **Conclusion of the chain.** By induction both decide Commit in α_{2R}: all votes Yes, every message lost.
- **The contradiction.** Change q's vote to No. p's view is unchanged, since it receives nothing, so p decides Commit. AC3 forbids that. ∎

*Verifier's notes on 14.1* (section 6).
- **What it rests on.** The uniform deadline needs NB in the run that loses *every* message forever, a permanent partition. An unbounded number of losses is not enough. With finitely many losses in each run, the protocol "send your vote every round; decide once you hold every vote" knows no bound, yet decides in every such run with AC1, AC3 and AC4 [computed: verify.py V5, n = 2 for at most 4 losses, n = 3 for at most 2]. It never decides in the all-lost run, so it waits for the repair, which is blocking in BHG's and SS83's sense. SS83 call a protocol resilient to a partition only if "each isolated group of sites can reach a commit decision consistent with the remaining groups" [source: SS83 §V]. So the assumption of 14.1 is a permanent partition, or equivalently the requirement to decide without awaiting repair. [reasoned]
- **Randomized protocols.** [reasoned] Randomization alone does not escape 14.1. Suppose AC1 and AC3 must hold with probability 1, NB holds with probability 1, and losses are fixed in advance.
  - Couple the coins across runs. Choose R so that both processes decide by round R with probability at least 1/2 in the loss-free all-Yes run. Lose everything after round R; the decisions made by R are unchanged.
  - Run the chain over rounds ≤ R. At each step the sender of m has the same view, pathwise, for all time. So by AC1 the probability that both commit is unchanged along the chain.
  - In the all-lost run, then, p commits with probability at least 1/2. That is unchanged when q votes No, which violates AC3 with probability at least 1/2.
  - The randomized coordinated-attack escape works only by allowing disagreement with positive probability.

**What the sources say.**
- This is the coordinated-attack (Two Generals) argument [unverified: Gray 1978 and Lynch ch. 5 not opened].
- Skeen and Stonebraker state it for commit: "Theorem 4: There exists no protocol resilient to a network partitioning when messages are lost". In their model, partitioning "erases all outstanding messages", and they conclude "Any time that a partitioning results in lost messages or there is the possibility of lost messages, a blocking protocol must be used" [source: SS83 §V.A, Theorem 4; proof outline in its Appendix, opened].
- BHG: "Proposition 7.1: If communication failures or total failures are possible, then every ACP may cause processes to become blocked". BHG add that "we lack a precise enough model of distributed computation to carry out rigorous proofs" [source: BHG7 §7.3, p. 226]. So BHG is a source for the statement, not for a proof.

**Theorem 14.2 (asynchrony and one crash; reliable channels).** [reasoned]
- **The setting.** Messages are asynchronous: every message to a non-crashed process is eventually delivered, with no bound on delay and no clocks or failure detectors.
- **The claim.** If one participant may crash, even before its first step, then no protocol, deterministic or randomized, satisfies AC1, AC3, AC4 and NB (NB with probability 1).

*Proof.*
- **Run A.** Participant p has vote No and crashes before its first step; the others vote Yes. They are correct, so by NB they decide at a finite (possibly random) time T. By AC3 they decide Abort, since p did not vote Yes.
- **Run B_D.** The same, except that p votes Yes, is correct, and every message p sends is delayed past time D. The others are scheduled exactly as in A, with the same coin outcomes.
- **Indistinguishability.** Up to time D the others' views in B_D equal those in A: in neither do they receive anything from p. So on the event {T < D} they decide Abort in B_D.
- **The violation.** B_D has no failures (p is correct and every message is eventually delivered) and all votes Yes, so AC4 requires Commit. Hence P(violation in B_D) ≥ P(T < D), which tends to 1 as D → ∞. ∎

**How 14.2 relates to FLP.**
- **The deterministic case follows directly from FLP.** A nonblocking atomic commitment protocol (NBAC) is a "consensus protocol" in FLP's sense:
  - the input register is the vote, and the write-once output is the decision;
  - FLP's partial correctness holds: condition (1) is AC1, and (2) "for each v ∈ {0, 1}, some accessible configuration has decision value v" holds by AC4, and by AC3 with NB;
  - NB makes every admissible run a deciding run, because with N ≥ 2 and at most one faulty process some nonfaulty process decides.

  FLP Theorem 1, "No consensus protocol is totally correct in spite of one fault", then applies [source: FLP §2 definitions, §3 Theorem 1].
- **FLP anticipates it.** FLP says: "It follows from our impossibility result that every commit protocol has such a 'window'" [source: FLP p. 376]. GL: "the classic theorem of Fischer, Lynch, and Paterson implies that a deterministic, purely asynchronous algorithm cannot satisfy the stability and consistency conditions and still guarantee progress in the presence of even a single fault" [source: GL §2].
- **14.2 is stronger in two ways.** It covers randomized protocols, and a process that is merely initially dead. Contrast FLP §4, which gives a consensus protocol that tolerates initially dead processes when a majority is alive [source: FLP §4, Theorem 2]. NBAC is harder because AC3 and AC4 make the outcome depend on every participant's vote. [reasoned]
- **The theorem rests on what counts as a failure.** In BHG's model a slow message *is* a failure ("communication and site failures manifest themselves in the same manner, namely, as the inability to exchange messages within a pre-determined timeout period" [source: BHG7 §7.5, p. 240]). That is why 3PC escapes 14.2 there. [reasoned]

**Theorem 14.3 (no independent recovery).** [reasoned]
- **The claim.** *Independent recovery* means that a failed participant, on recovering, decides from its own stable state alone. Assume n ≥ 2 and that two participants can fail at once. Then no protocol satisfying AC1, AC3 and AC4 lets every participant recover independently. So some recovering participant must wait for another; after a total failure the others are down.
- **Proof.** This follows the proof of SS83's Theorem 3 in its Appendix.
  - Let G₀, …, G_m be the global states of a failure-free all-Yes execution. By AC4 it ends with every participant decided Commit. Each step changes one participant's local state.
  - For a local state s, let f(s) be the decision a participant reaches if it fails in s and recovers independently. f(s) depends on s only, and on a decided state it is that decision (AC2).
  - At G₀, f is Abort for every participant. A participant that fails before voting cannot recover to Commit: its initial state is the same in a run where another participant votes No (AC3). At G_m, f is Commit for every participant.
  - Let k be the first index at which some participant i has f = Commit. The step G_{k−1} → G_k changed only i's state, so every other participant j still has f = Abort.
  - If i and j both fail at G_k, i recovers to Commit and j to Abort, which violates AC1. ∎
- **What the sources say.** BHG: "Proposition 7.2: No ACP can guarantee independent recovery of failed processes" [source: BHG7 §7.3, p. 226]. Skeen and Stonebraker: "Theorem 3: There exists no protocol using independent recovery that is resilient to arbitrary failures by two sites" [source: SS83 §IV.D "Two Site Failures"; independent recovery is defined in §IV.B; proof in the Appendix].
- **The two-failure hypothesis is needed** (verifier, section 6). BHG state Proposition 7.2 with no condition on the number of failures and without proof. SS83 show the opposite for one failure: "Theorem 2: Rules 1 and 2 are sufficient for designing protocols resilient to a single site failure" under independent recovery, in their model where the network delivers within a time T or reports a timeout [source: SS83 §III.A, §IV.C]. So 14.3 rests on two participants being able to fail at once, and dropping that is a way around (§3.5).
- **Why it matters for ECA.** A power loss across all machines (F2 everywhere) is a total failure.

**Proposition 14.4 (two-phase commit blocks where three-phase commit does not).** [source + computed]
- **Skeen's Theorem 1** (the fundamental nonblocking theorem): "A protocol is nonblocking if and only if it satisfies both of the following conditions (for every participating site): (1) there exists no local state such that its concurrency set contains both an abort and a commit state, and (2) there exist no noncommittable state whose concurrency set contains a commit state" [source: Skeen81 §4]. This holds under his two network assumptions quoted above. His concurrency sets come from the failure-free global state graph.
- **Computed conditions.** `checks.py: l14_skeen()` builds the reachable failure-free global state graphs of central-site 2PC and 3PC (coordinator and 2 slaves, asynchronous interleaving): 23 and 27 states, with no inconsistent state in either.
  - In 2PC each slave's wait state `w` violates both conditions. Its concurrency set contains `c` (the other slave committed) and `a` (the other slave voted No), and `w` is noncommittable.
  - 3PC satisfies both conditions.
- **Skeen's own example** of the blocking execution: "if both the coordinator and the second site crash after the third site has voted on the transaction, but before the third has received a commit message … execution of the transaction must be blocked at site three until one of the failed sites has recovered" [source: Skeen81 §1].
- **Gray and Lamport:** "The classic Two-Phase Commit protocol blocks if the coordinator fails" [source: GL abstract].

### 3.5 Assumptions, and the ways around

Each way around drops a named assumption. [reasoned unless tagged]

| Assumption (of 14.1 / 14.2 / 14.3) | Dropped by | What it costs or keeps |
|---|---|---|
| A permanent partition: some run loses every message between two groups from some point on (14.1) | A known bound B on lost messages: full-information protocols decide by round B + 1 [computed: B = 1, R = 2; B = 2, R = 3; unsolvable at R = 1]. Finitely many losses in each run, with no known bound: waiting for every vote decides in every such run [computed: verify.py V5] | A loss bound is a synchrony assumption on the network. Without a known bound the protocol waits for the repair, which is blocking in BHG's sense; it removes waiting on a failed *participant*, not waiting on the network |
| Asynchrony: a slow message is not a failure (14.2) | Synchrony with reliable failure detection (Skeen's assumptions): 3PC is nonblocking [source: Skeen81 §4 and its three-phase protocol figures; BHG7 §7.5]. Synchronous crash-stop full-information protocols decide by round f + 1 and not before [computed: n = 3, f = 1 solvable at R = 2, not at R = 1; n = 4, f = 2 solvable at R = 3, not at R = 2; with f = n − 1 the instance n = 3, f = 2 is solvable at R = 2. The general f + 1 bound is [unverified]: no source was opened for it] | If the timing assumption fails in operation, 3PC "may cause inconsistent decisions to be reached in the event of communication failures" [source: BHG7 §7.5]. The guarantee moves from liveness to safety |
| A single coordinator | Replicate it: Paxos Commit progresses while F + 1 of 2F + 1 coordinators work [source: GL abstract]. It requires "progress only if timeliness hypotheses are satisfied" [source: GL §2] | 14.2 still applies: the progress needs timeliness. What is removed is waiting on *one* failed coordinator |
| Every participant has a veto, and acceptance is irrevocable (AC3, AC2 at the receivers) | Tentative-then-confirm (EC §3.7). A receiver can discard until confirm, so it never votes Yes irrevocably and is never uncertain in BHG's sense. The sender decides alone | All-or-nothing becomes *eventual* and rests on the sender's record surviving (WP1-L17): a sender lost after commit and before re-send leaves the effect undelivered. It also rests on every receiver eventually being reachable. Under a permanent partition or a lost receiver, EC §3.4 ends the effect `UNDELIVERED` after bounded retry, which is a split outcome. So this sidestep gives up atomicity under exactly the failures of 14.1 rather than escaping them (verifier, section 6). A receiver that must be able to refuse brings back atomic commitment and this limit |
| All-or-nothing by atomic decision | Compensation (sagas): the outcome is repaired forward | Not atomic; observers are not restored (WP1-L15) |
| Agreement with probability 1 (AC1 in every run) | Randomized coordinated attack with a bounded probability of disagreement under loss [unverified: Lynch ch. 5 not opened]. Randomization alone does not help against 14.1 when AC1 and AC3 must hold with probability 1 (verifier's note under 14.1, [reasoned]). It does **not** help against 14.2: the proof above covers randomized protocols | Agreement only with probability 1 − ε |
| Two participants can fail at once, up to total failure (14.3) | At most one participant fails at a time: independent recovery then exists, in SS83's timeout model [source: SS83 §IV.C, Theorem 2]. Otherwise keep enough participants up for a recovering one to ask, or store the decision at an independent failure domain (TX D2) that a recovering participant can read | Cost of replication; the recovering participant still waits for that domain |

**Safety is never at stake.** Blocking is a liveness limit. In EC's design a blocked participant keeps its held effects held: "latency grows, nothing escapes, and E-5 reports the requirement unmet" (EC §3.7). That stays correct. [reasoned]

### 3.6 Category, with justification

**Mathematical impossibility (within the model).** [reasoned]
- 14.1, 14.2 and 14.3 are theorems that forbid a guarantee (NB, or independent recovery) under stated assumptions. They have complete proofs here and are stated in opened sources (SS83 Theorems 3 and 4, in §IV.D and §V.A; FLP Theorem 1 for the deterministic case of 14.2). They are sidestepped only by changing assumptions (§3.5).
- They are not a "mathematical result" (F-D5), since they forbid rather than bound.
- They are not physical. They are not engineering, because no engineering removes them while their assumptions hold.
- What engineering *does* change is how often the assumptions are violated in practice. BHG: "the circumstances under which 2PC causes blocking are sufficiently rare that blocking is usually not considered a big problem" [source: BHG7 §7.5, p. 241]. A blocking rate is therefore a measurable engineering quantity beside this entry, not a substitute for it.
- Proposition 14.4 (2PC blocks) is a property of a protocol and is not filed as a limit.

### 3.7 Executable checks [computed]

`checks.py: l14_skeen()` computes Skeen's two conditions on 2PC and 3PC, as in §3.4.

`checks.py: l14_solvability()` decides exact solvability of AC1, AC3 and AC4, with every live process deciding by round R, over all full-information protocols.
- **Why full information is enough.** Any deterministic protocol's view is a function of the full-information view, so this covers every protocol. [reasoned]
- **How the check decides.** The constraints are equalities between decisions in the same run, plus forced values from AC3 and AC4. They are satisfiable iff no union-find class of (process, view) nodes is forced to both values. So the check is exact.
- **Synchronous crash-stop.** n = 3, f = 1: unsolvable at R = 1, solvable at R = 2. n = 4, f = 2: unsolvable at R = 2, solvable at R = 3. n = 3, f = 2: solvable at R = 2.
- **Unbounded loss, n = 2.** Unsolvable for each R = 1 to 5.
- **At most B losses.** B = 1: unsolvable at R = 1, solvable at R = 2. B = 2: solvable at R = 3.

These confirm the dividing line of §3.5 on small instances. They test decision *by round R*, the uniform deadline that König's lemma gives once the all-lost run is admissible. So the assumption 14.1 rests on is that losses can be permanent, not merely unbounded in number (verify.py V5 shows the difference).

### 3.8 Proposed register entry

```json
{
  "id": "L114",
  "title": "Nonblocking atomic commit is impossible under a permanent partition or asynchrony",
  "category": "mathematical-impossibility",
  "rules_out": "An atomic commitment protocol across machines (agreement; commit only if every participant voted yes; commit when nothing fails and all voted yes) that guarantees every participant that does not fail eventually decides, without awaiting the repair of a failure, (a) when every message between two groups can be lost from some point on (a permanent partition), even with synchronous rounds and no crash, or (b) when message delay is unbounded and one participant can crash, even before its first step and even for randomized protocols. Also (c) independent recovery: no such protocol lets every failed participant decide from its own stable state alone when two participants can fail at once, so after a total failure a recovering participant may have to wait for others. TX's fault model F4 has (b), and (a) if its losses include a permanent partition; F2 on every machine is a total failure, so (c) applies",
  "rests_on": "(a) a permanent partition (an unbounded but finite number of losses per run is not enough: waiting for every vote then decides, at the price of awaiting the repair); (b) asynchrony, i.e. a slow message is not a failure and there is no failure detector, with at least one crash; (c) two participants failing at once, up to total failure; and the requirements themselves: a veto per participant, irrevocable decisions, and commit when nothing fails. It does not rest on two-phase commit: 2PC blocks even in synchronous crash-only systems where nonblocking protocols exist, which is a property of that protocol, not a limit",
  "stays_open": "Synchrony with reliable links and crash-stop failures detected by timeout: three-phase commit is nonblocking except under total failure, at the risk of inconsistent decisions if the timing assumption fails. A known bound B on losses: B+1 rounds suffice. A replicated coordinator: Paxos Commit progresses while F+1 of 2F+1 coordinators work, under timeliness, so nobody waits on a single failed coordinator. Drop the receivers' veto or irrevocability: tentative-then-confirm never blocks a receiver, and all-or-nothing becomes eventual and rests on the sender's record (WP1-L17) and on every receiver eventually being reachable; under a permanent partition or a lost receiver it ends UNDELIVERED, a split outcome. Compensation (sagas) repairs forward. Against (c): at most one failure at a time admits independent recovery (Skeen and Stonebraker, Theorem 2); otherwise keep enough participants up for a recovering one to ask, or store the decision at an independent failure domain (D2) that it can read. Randomization helps only by accepting disagreement with positive probability. Blocking costs liveness only; held effects stay held",
  "evidence": [
    "Theorems 14.1 (loss, chain argument), 14.2 (asynchrony and one initially dead process, covers randomized protocols) and 14.3 (no independent recovery), complete proofs [reasoned: architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L08-L10-L14.md section 3]",
    "'Theorem 4: There exists no protocol resilient to a network partitioning when messages are lost'; 'Theorem 3: There exists no protocol using independent recovery that is resilient to arbitrary failures by two sites' [source: Skeen and Stonebraker, IEEE TSE SE-9(3), 1983, sections IV.D, V.A and Appendix]",
    "'Theorem 2: Rules 1 and 2 are sufficient for designing protocols resilient to a single site failure' under independent recovery, so (c) needs two simultaneous failures [source: Skeen and Stonebraker 1983, section IV.C]",
    "Verifier: with finitely many losses per run, a bound-oblivious protocol decides with AC1, AC3, AC4 in every run, and never in the all-lost run; a 3PC mutant that commits without acks violates both Skeen conditions [computed: 2026-11-30-formal-wp1-proofs-L08-L10-L14/verify.py, V5, V6]",
    "Deterministic case of (b): an NBAC protocol is a consensus protocol in FLP's sense, so 'No consensus protocol is totally correct in spite of one fault' applies; FLP: 'every commit protocol has such a window' [source: Fischer, Lynch, Paterson, J. ACM 32(2), 1985, Theorem 1, p. 376]",
    "AC1-AC5; 'Proposition 7.1: If communication failures or total failures are possible, then every ACP may cause processes to become blocked' (stated without proof); 3PC 'completely eliminates blocking (except, unavoidably, in the event of total failures)' under site failures only [source: Bernstein, Hadzilacos, Goodman 1987, ch. 7, pp. 224-226, 240]",
    "Fundamental nonblocking theorem and 3PC, under 'the network never fails' and reliable failure detection [source: Skeen, SIGMOD 1981, sections 1 and 4]; computed: 2PC violates both conditions at the slave wait state, 3PC satisfies both [computed: checks.py, l14_skeen()]",
    "Paxos Commit: 2F+1 coordinators, progress with F+1 working, progress only under timeliness [source: Gray and Lamport, MSR-TR-2003-96, abstract and section 2]",
    "Exact solvability over all full-information protocols: synchronous crash-stop solvable by round f+1 (n=3,f=1; n=4,f=2) and not before; unbounded loss unsolvable for R=1..5; bounded loss B solvable by round B+1 [computed: checks.py, l14_solvability()]",
    "Two Generals in Gray 1978 and randomized coordinated attack in Lynch 1996 [unverified: not opened]"
  ],
  "status": "proposed",
  "origin": "WP1-L14 (origin/ws/wp1:architecture/limits-register/proposals/2026-11-30-wp1-limits.md; EC section 9 row 8, section 3.7); proof and correction in architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L08-L10-L14.md. Placeholder id"
}
```

---

## 4. Consequences for the wp1 proposals

Only wp1 and the owner can change EC and TX; this file changes neither. [reasoned]

1. **EC §3.4, `IN_DOUBT → RELEASING` on the device's "not done".** This is safe under F4 only if the device also refuses any later copy of that request (fencing). Otherwise a delayed original causes a duplicate (§2.5, A10.2). The re-issue in `RELEASING` must carry a fresh id, or the fence refuses it too. The device must keep the fence as long as a copy can arrive, and answer from a record that is atomic with its act [computed: verify.py V3, V4].
2. **EC §3.8, `effect_id` "also the idempotency key".** Deduplication after a supervisor crash needs the id's source, the transaction id and sequence number, at D1. At D0 a crash may lead to ids being reused (§2.5, A10.3).
3. **EC §3.7, "When several peers must all take effect or none".** The blocking here is unavoidable for *any* protocol under F4, not only for 2PC (Theorems 14.1, 14.2). The claim "Non-blocking. … No participant waits on another to decide" for tentative-then-confirm is consistent with that. Receivers there have no veto; the price is that all-or-nothing becomes eventual and depends on the sender's record (WP1-L17) and on every receiver eventually being reachable (otherwise `UNDELIVERED`, EC §3.4).
4. **EC §9 row 1.** The category of "Released effects are outside the snapshot" is settled here as definitional. It is not a physical limit for physical actions; §1.5 gives the reasons.

## 5. Not done

- Gray 1978, Lynch 1996, FLMS 1993 and the failure-detector literature on nonblocking atomic commit (for example Guerraoui) were not opened. Where they are mentioned, they carry [unverified], and nothing here depends on them.
- No measurement. Nothing in this file needs one: all three entries are mathematical, and their engineering companions (hold time, blocking rate, in-doubt rate) belong to wp1's measurement plan.

## 6. Verification

- **Date:** 2026-11-30 · **By:** an adversarial verifier in the `formal` session, a separate pass from the author's.
- **Remit:** try to break each proof; open every cited source; run every check. Errors I was certain of are fixed in place above, each marked "verifier" and listed below. Everything else is listed as an open problem, not edited.
- **Verifier's checks:** [`verify.py`](2026-11-30-formal-wp1-proofs-L08-L10-L14/verify.py), run with `python3 -I verify.py` (standard library only, about 2 s, exit 0). Output: [`verify.out`](2026-11-30-formal-wp1-proofs-L08-L10-L14/verify.out). All 31 expectations pass. sha256 of `verify.py`: `2f16fc6fff0d72742c0b3532f42eed868c12a469b4ccf9c974f2a10a0d5b08a5`. `checks.py` is not modified.

### 6.1 What was checked, and the result

| Item | How it was checked | Result |
|---|---|---|
| `checks.py` and `checks.out` | Re-run with `python3 -I`, compared byte for byte, sha256 recomputed (verify.py V0) | Reproduces exactly: 43 of 43 pass, sha256 as in the header [computed]. Each expectation does test what its label says, with one exception: the L08 HELD line is vacuous (fixed in §1.6) |
| The eight sources in the §0 table | Fresh downloads from the URLs given, into a new directory | All eight sha256 prefixes match the table [computed] |
| Quotes from FLP | Text of the fresh copy | Definitions (§2), Theorem 1, the "window" remark on p. 376, and Theorem 2 (§4) all verified [source] |
| Quotes from Skeen81 (OCR) | Text of the fresh copy | §1 network assumptions, the blocking example, the nonblocking definition, the concurrency-set and committable definitions, and Theorem 1 all verified. The theorem's necessity is argued from "the single operational site case". Its Corollary makes protocols nonblocking "as long as one of those k sites remains operational", which is the total-failure caveat [source] |
| Quotes from SS83 | Text of the fresh copy | §II, Theorem 4 with "erases all outstanding messages" and "a blocking protocol must be used" (§V.A), and the Appendix proof all verified. **Theorem 3 is in §IV.D, not §IV.B** (fixed). Theorem 2 (§IV.C), that single-failure independent recovery is possible, was not cited (added) [source] |
| Quotes from BHG7 | Text of the fresh copy | AC1–AC5 (p. 224), Propositions 7.1 and 7.2 with "we lack a precise enough model" (p. 226), and the §7.5 quotes (pp. 240–241) all verified. Proposition 7.2 is stated with no failure-count condition and without proof, and SS83 Theorem 2 qualifies it (added) [source] |
| Quotes from GL | Text of the fresh copy | Abstract and §2 FLP sentence (which spans a figure in the PDF) verified; "progress only if timeliness hypotheses are satisfied" verified [source] |
| Quotes from the Survey | Text of the fresh copy | §2.3: the printer and ATM examples, the outside-world process "cannot fail, and it cannot maintain state or participate in the recovery protocol … it cannot roll back", and output commit credited to Strom and Yemini, all verified [source] |
| Quotes from VJ | Text of the fresh copy | §1: "no Data Link protocol could work correctly under these assumptions" (nodes without nonvolatile memory, lossy links) verified [source] |
| Quotes from IK (-07) | Text of the fresh copy | §2.3 purge is "MAY", and publishing the policy is "SHOULD"; §2.6 conflict error for a concurrent retry. The paraphrase "has the receiver purge" overstated the MAY (fixed) [source] |
| Doc lines 28, 29, 67, 73, 75, 375; wp1 entries L08, L10, L14; EC §3.2–3.7, §9, §12; TX §3.1–3.2 | Read directly | All quotations match [source] |
| JSON blocks | Parsed and checked against `../schema.json` after the edits | All three are valid; every evidence item carries a tag [computed] |

### 6.2 Per entry

**WP1-L08 (L108).** The statement is sound and definitional; Proposition 8.1 needs nothing more. Problems found:
1. **Fixed: "exactly EC §3.2's five classes" overstated.** Route (P) captures only orphan-harmlessness, plus disclosure-harmlessness if observers' knowledge is part of O. It cannot capture repeat-harmlessness, which concerns the re-run after the abort. Route (V) is any outside transition, not only a cooperating receiver's discard.
2. **Fixed: the proof's case split missed a case.** "o ∈ C(g) at the abort" was labelled "(H) or (P)", but it also covers a compensation or discard that happened before the abort.
3. **Fixed, and false as written: "Revocation is never a physical recall that overtakes the effect" and the JSON's "a recall issued after release never overtakes consequences already in flight (D-5)".** A recall at c overtakes any slower effect if issued within d(1/v − 1/c) of the release: 1.67 ms over 1000 km of fibre [computed: V7]. The strongest true version is now in §1.4 and in the JSON: no recall can reach what the effect caused at light speed, and none is guaranteed to overtake without a known lower bound on the effect's delay.
4. **Fixed: the HELD check is vacuous.** The toy has no commit or release operation (§1.6).
5. **Not changed: the category.** "Mathematical impossibility (definitional)" follows the doc's definitions. It cannot be revised by evidence or by engineering, only sidestepped by changing assumptions, and Formal's L10 is the precedent. The risk is the one the file names: every practical way around is an engineering matter (A8.1, A8.2). The owner's alternative, filing the content as a note under WP1-L11 and WP1-L15 rather than as a limit, is the more modest choice. [reasoned]

**WP1-L10 (L110).** Theorems 10.1 and 10.2 are correct as proved; an independent re-encoding agrees [computed: V1]. Problems found:
1. **Fixed: hidden assumption that the receiver never crashes.** TX F4 says "a peer may crash". A deduplicating or status-answering receiver whose act and record are separate steps has Theorem 10.1's window itself: act-then-record acts twice, and record-then-act acts zero times [computed: V3]. Under F4 the A10.2 and A10.3 routes also need A10.1 at the receiver, so "each row drops exactly one assumption" holds only in the model where the receiver does not crash. Section §2.5 and the JSON are qualified.
2. **Fixed: fencing was under-specified.** It needs request ids, a fresh id for the re-issue, and a fence that outlives every late copy, which is A10.3's retention problem again [computed: V4]. §4 item 1 now says so for EC §3.4.
3. **Fixed: the high-water-mark sidestep fails under reordering** unless requests are accepted in sequence order. [reasoned]
4. **Added, not an error: the randomized proof's adversary must know that the next step issues.** The model's step kinds allow this, and the bound survives composite steps. The 1/2 bound is tight [computed: V2]. Theorem 10.2 extends to randomized senders, which the JSON's "the same holds" needed. [reasoned]
5. **Not changed: the category, mathematical impossibility within the model.** It follows the doc: the result forbids exactly-once and is revisable by nothing. wp1's "mathematical result" is correctly rejected under F-D5's meaning.

**WP1-L14 (L114).** Theorems 14.1, 14.2 and 14.3 are correct as stated. The FLP reduction for the deterministic case is correct against FLP's own definitions. Proposition 14.4's computation is not vacuous: a 3PC mutant that commits before the acks violates both conditions in an independent re-implementation [computed: V6]. Problems found:
1. **Fixed: 14.1 rests on a permanent partition, not on "unbounded loss".** With finitely many losses per run, a protocol that knows no bound decides in every run [computed: V5]. It does so by awaiting repair, which BHG and SS83 call blocking. The file's NB ("eventually decides") is equivalent to BHG's notion only when failures may persist; §3.3 now says so. §3.5 row 1, §3.7, and the JSON's title, rules_out and rests_on are corrected.
2. **Fixed: wp1's sentence is true wherever a total failure is possible** (BHG Prop. 7.1; Skeen's Corollary), even in synchrony. The verdict "false as stated" stands for the reason wp1 gives (2PC's in-doubt state) and for models without loss, asynchrony and total failure. §0 and §3.2 now say so. The claim "under F4 both 14.1 and 14.2 apply" now reads "14.2, and 14.1 if F4's losses include a permanent partition", plus 14.3 from F2 on every machine.
3. **Fixed: the tentative-then-confirm sidestep understated its cost.** Under a permanent partition or a lost receiver it ends `UNDELIVERED` (EC §3.4), a split outcome. It gives up atomicity under 14.1's failures rather than escaping them.
4. **Fixed: a missing way around for 14.3.** With at most one failure at a time, independent recovery exists (SS83 Theorem 2).
5. **Fixed: the citation location.** SS83 Theorem 3 is in §IV.D.
6. **Fixed: "Deterministic agreement" mislabelled the assumption.** The assumption is agreement with probability 1. Randomization alone does not escape 14.1 when AC1 and AC3 must hold surely (proof sketch added under 14.1, [reasoned]).
7. **Fixed: "crash-stop (TX F2, F3)".** F2 is crash-recovery from stable storage.
8. **Fixed: Paxos Commit avoids waiting on one failed coordinator only for F ≥ 1.** F = 0 is 2PC (GL abstract).
9. **Tagged: the general "f + 1 rounds and not before" claim.** Only instances are [computed]; the general bound is now [unverified].
10. **Not changed: the category, mathematical impossibility within the model.** It follows the doc's definitions. Classing Proposition 14.4 as a protocol property rather than a limit is right.

### 6.3 Open problems not fixed (for the author or the owner)

- **The register gains three entries whose practical content sits in their assumptions** (L108 wholly, L110 and L114 largely). Rule 3 ("research objectives") is served only if the curator files them with their `rests_on` and `stays_open` intact; a one-line summary loses the point. [reasoned]
- **TX F4 should say whether losses can be permanent** (a partition that never heals). The applicability of 14.1 to ECA depends on it, though the conclusion does not, since 14.2 suffices.
- **Not opened by the verifier either:** Gray 1978, Lynch 1996 ch. 5, FLMS 1993, Guerraoui on NBAC with failure detectors, and a source for the general f + 1 round bound. All stay [unverified].
- **The randomized extensions of 10.2 and 14.1 are proof sketches** ([reasoned]), written by the verifier and not independently checked.
