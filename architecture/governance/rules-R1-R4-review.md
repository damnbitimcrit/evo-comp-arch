# Rules R1–R4, set out for the owner's review

**Status:** for review, 2026-12-02. The owner asked for the first four change rules of `who-may-change-what.md` to be presented separately. Nothing here is adopted. Each rule is given as written, then tested: what it gets right, where it fails or can be satisfied in letter but not in intent, and what it leaves unsettled. Amendments are offered; they are this session's proposals, not conclusions.

Evidence tags: [source] read in a file or primary source; [computed] produced by a script in this repository; [reasoned] argument only, not tested.

**Summary of the review.**
- **R1** (proposing carries no authority) is right, but it holds today only by convention. [Details of the repository's signing and access-control setup are kept in the project's private repository.] A proposer also keeps three powers the rule does not mention: setting the agenda, briefing the judges, and writing the approval record.
- **R2** (direction decides the approver) is sound for soundness and weak for liveness. A judge in force may approve its own tightenings, and a tightening can make it reject the proposals that would replace or correct it. It also assumes rejection is the safe default, which is false for a repair system. And it delegates almost nothing in practice, because code changes cannot be shown to be tightenings.
- **R3** (a judge's inputs are part of the judge) has no boundary. Read literally, every change becomes a verification-layer change. It also does not say what happens when an input changes without anyone proposing it: a model behind a name, or a live document.
- **R4** (approve content, install content) covers four of the six ways an adopted change can differ from a verified one (`notes/partial-adoption.md`). It misses context shift and stale base. It also depends on two things this repository does not have: an enforcer the changed component cannot modify, and an authenticated approval record.

---

## R1. Proposing carries no authority

**As written.** "Proposing carries no authority. Anyone, including the system, may propose a change to any layer."

**What it gets right.** It separates the right to ask from the right to decide. That is what lets the system propose changes to its own judges without being able to adopt them (`authority-model.md`, property S1).

**Where it fails or can be satisfied in letter only.**

| # | Problem | Evidence |
|---|---|---|
| R1-a | **Unenforced here.** [Details of the repository's signing and access-control setup are kept in the project's private repository.] The two adoptions of this workstream's own lifecycle text (`a81963a`, `efc5f2c`) are unsigned commits under the owner's author identity; from the repository alone, nobody can tell who made them | [source] the project's private access-control investigation |
| R1-b | **Agenda power.** The proposer decides what reaches the owner, when, how it is bundled and how often. 43 of 66 catalogued proposals target the verification and governance layers, which only the owner approves. Volume and bundling are authority over the owner's attention, and bundling decides which partial adoptions are possible | [computed] `notes/reader-reports-2026-12-02/`; [computed] `models/partial_adoption.py`: 16 of 64 subsets of one bundle break an invariant the whole keeps |
| R1-c | **The proposer briefs the judge.** wp1's reviewer prompts carried the author's "Proposal direction"; Formal briefed its own blind implementers. That is the proposer changing a judge input (see R3) without approval | [source] `graphs/self-approval.md` §4, P2 item 4 |
| R1-d | **The proposer records the approval.** wp1, a proposer, writes the owner's decision register, and once marked its own scheme "approved" before the owner's words arrived. This session writes its own decision records too (`architecture/decisions/D-recursive-evolution-01..05`) | [source] `graphs/self-approval.md` P3 item 4 |
| R1-e | **A proposal can act.** A proposed test, script or CI change runs when it is evaluated; evaluating a proposal is not side-effect-free | [reasoned] |

**What it leaves unsettled.** Who briefs judges; who writes the approval record; whether the owner can limit the volume of proposals.

**Amendment offered (R1′).** "Proposing carries no authority. The proposer does not (a) install, (b) write the brief or the inputs its judges use, or (c) record the approval. Evaluating a proposal runs it only in a sandbox." Parts (a) and (c) cannot be enforced until an owner-held signing key or an equivalent repository control exists. Until then R1′ is a norm with an audit trail, not a control.

---

## R2. Direction decides the approver

**As written.** "*Tighten* = the changed judge accepts a subset of what it accepted: the judge in force may approve it, if the subset relation is checked mechanically and the check is recorded. *Relax* = accepts something new: the owner approves. *Reshape* = neither: treated as relax."

**What it gets right.** For soundness it is correct. A sound judge narrowed to a subset stays sound (Formal L23.5(2)), and a successor that accepts nothing the current judge rejects can be admitted without proving its soundness. That is Milawa's route around Löb (`notes/godel-lob.md` §3).

**Where it fails or can be satisfied in letter only.**

| # | Problem | Evidence |
|---|---|---|
| R2-a | **Self-entrenchment by tightening.** A judge that also screens proposals about itself can approve a tightening under which it rejects every successor, every relaxation and every fix to itself. Each step is a valid subset. The result is the frozen layer that Q1 asks how to avoid, reached through steps R2 allows. Only an outside path breaks it, and that path is the owner | [reasoned]; `authority-model.md` §8 notes that tightening-only cycles "can still freeze the system by rejecting everything"; configuration C4 shows the upper layers freeze without the outside authority [computed] |
| R2-b | **Rejection is not always the safe side.** R2 treats a false rejection as harmless. In ECA, a verifier that rejects a correct repair leaves a corrupted state in place; a gate that rejects a valid patch prolongs a fault. For a repair system, tightening a judge can lower safety | [reasoned] |
| R2-c | **Direction is relative to one judge, not to the system.** Tightening judge A sends more work to whatever handles A's rejections: a fallback engine, a retry, a human override, a less-checked path. The system as a whole can accept more after a tightening | [reasoned]. Not modelled: `authority-model.md` has one verifier per layer and no fallback |
| R2-d | **Multi-valued verdicts.** Many judges output more than pass/fail: pass, fail, unknown, a bound, a confidence. "Subset of what it accepted" is undefined when a change moves cases from fail to unknown, or tightens a bound while widening its applicability | [source] exp-framework's campaign counted "unknown" as a detection (exp-framework reader, `notes/reader-reports-2026-12-02/exp-framework.json`) |
| R2-e | **The mechanical subset check is a judge.** It carries all of R2's weight: the judge in force adds nothing once the subset check passes. The checker is itself a verification-layer artifact (R3), written by someone, and its correctness is assumed. R2 moves the regress; it does not remove it | [reasoned]; Formal's Theorem 23.1 |
| R2-f | **It delegates almost nothing today.** For allowlists and op sets the subset check is syntactic. For code it needs a refinement proof, which is usually unavailable, so every code change to a judge is a reshape and goes to the owner. R2 does not reduce the owner's load for the 43 of 66 proposals at the top layers | [source] `who-may-change-what.md` §3 |

**What it leaves unsettled.** Who writes and checks the subset checker; how to classify multi-valued verdicts; whether a tightening must preserve the ability to accept known-good inputs.

**Amendment offered (R2′).**
1. A tightening the judge in force approves must still accept a **known-good regression set**, held by a non-proposer. Otherwise it is a reshape.
2. A tightening that changes how the judge treats **proposals about itself** is a reshape.
3. Direction is assessed at the **system's** accepted set, including the paths that handle rejections.
4. The subset checker is named in the approval record by hash.

Items 1 and 2 put a floor on liveness. Item 3 has no mechanical check yet.

---

## R3. A judge's inputs are part of the judge

**As written.** "Oracles, test vectors, held-out sets, calibration data, schemas, thresholds, floors and seeded mutants are verification-layer artifacts, and R2 applies to them."

**What it gets right.** It closes the channel the real defects most often used. A verifier with its code unchanged can be made to pass anything by changing its oracle, threshold or data. Several of the 47 verifier defects catalogued from four sessions are of this kind: a stripped schema, a threshold that made a criterion uninformative, an equivalent mutant counted as power.

**Where it fails or can be satisfied in letter only.**

| # | Problem | Evidence |
|---|---|---|
| R3-a | **No boundary.** The artifact under judgment is also an input to the judge. So are the brief, the context sheet, the prompt, the model, the hardware, the date. Read literally, R3 makes every change a verification-layer change, so everything goes to the owner. Read loosely, the boundary is wherever the proposer draws it | [reasoned] |
| R3-b | **Inputs that change with no proposal.** An LLM judge's model can change behind its name. The design doc changes in place: this workstream cannot read its revision number (D-recursive-evolution-02). Web sources change. R3 says changes need approval, but nobody proposes these changes, so R3 never fires | [source] D-recursive-evolution-02; [reasoned] |
| R3-c | **Hidden inputs cannot be reviewed by those they judge.** A held-out set must stay hidden from proposers, so its approval needs a reviewer who is not a proposer. With every session a proposer somewhere, R3 plus R1 leaves only the owner, or exp-framework under D-exp-framework-03 | [source] D-exp-framework-03; D-wp1-37 |
| R3-d | **Prompts are inputs.** If briefs are part of the judge, a proposer writing its reviewer's brief changes the judge (R1-c). Enforced literally, every review needs an owner-approved brief | [reasoned] |

**What it leaves unsettled.** The boundary; how to pin inputs that change on their own; who approves hidden inputs.

**Amendment offered (R3′).**
- The judge is its code, configuration, data inputs, prompts and briefs, and model identity. The artifact under judgment is excluded.
- Every judgment records the hash or version of each of these. A judgment that cannot name one is **unpinned**, and an unpinned judgment is evidence of lower class.
- Inputs that change with no proposal (model, live document) are detected by recording them, not governed by approving them.

---

## R4. Approve content, install content

**As written.** "An approval names a content hash; the enforcer installs only that hash; the enforcer is a component the changed one cannot modify. Owner approval is bypassed if a component installs its own update."

**What it gets right.** It is the rule that partial adoption showed was missing ("the version adopted is the version verified"). It has close precedent: SLSA's "final revision approved", Gerrit's copyCondition, GitHub's dismissal of stale reviews (`notes/partial-adoption.md` §6). The Tornado Cash takeover (May 2023) is the failure it prevents: one artifact approved, another executed. That account rests partly on a secondary write-up (`notes/partial-adoption.md`, item partial-09).

**Tested against the six divergence modes** (`notes/partial-adoption.md`):

| Mode | Covered by R4 as written? |
|---|---|
| Subset (part of the approved bundle installed) | Yes: the hash differs |
| Superset (extra content installed) | Yes |
| Modification after approval | Yes |
| Substitution (a different artifact) | Yes |
| **Context shift** (same bytes, used in another configuration) | **No.** The hash is equal and the meaning differs. D19's shipped-configuration rule is the fix, and R4 does not include it |
| **Stale base** (a change approved against base X, applied to base Y) | **No**, if the approval names the patch's hash rather than the resulting artifact's. The installed result was never reviewed. This workstream's Codex prompt checked the base by hash, but that is in a prompt, not in R4 |

**Other problems.**

| # | Problem | Evidence |
|---|---|---|
| R4-a | **No such enforcer exists here.** [Details of the repository's signing and access-control setup are kept in the project's private repository.] The only installation-time check of this workstream's lifecycle text was a checker and a prompt written by the proposer (this session) and run by the installer (Codex) because the prompt said to | [source] `lifecycle-correction/README.md` |
| R4-b | **A hash proves equality only if the record carrying it is authentic.** An unkeyed hash in an unsigned commit detects accidental change, not deliberate change | [source] review finding M-5; owner's rule on unkeyed digests |
| R4-c | **Bytes versus what the reviewer saw.** A reviewer reads a rendered page; the hash covers bytes. Hidden content such as HTML comments, diagram comments and zero-width characters passes review and matches the hash. Checker v1 of this workstream was fooled by 14 such texts, one even with the hash pin | [computed] review finding M-6 |
| R4-d | **Nothing about removal.** R4 says how content enters, not how a revoked version leaves | [reasoned] |

**What it leaves unsettled.** What authenticates the approval record (P3); what the enforcer is; how revocation is installed.

**Amendment offered (R4′).**
- An approval names three hashes: the result's content hash, the base it was checked against, and the configuration it was checked in. The enforcer refuses to install unless all three match.
- Until an owner-held key signs approval records (P3 stage 1) and something other than the proposer enforces them, R4 is **not met** in this repository, and records should say so.

---

## What the four rules together do not do

- **They do not remove the owner from the loop.** They decide which changes need the owner. R2's tightening route is the only delegation, and R2-f shows it covers little today. Whether that is acceptable is a decision about the owner's time (`who-may-change-what.md` §3), not about soundness.
- **They rely on an outside authority to break the regress**, as Formal's Theorem 23.1 says any finite rule set must: a frozen rule, a cycle, or an outside authority. The rules choose the outside authority, the owner, and that authority is not yet authenticated in this repository (P3).
- **None of them has been tested in operation.** `authority-model.md` encodes R1, R2 and R4 in a model whose results (C2–C4) follow largely from its definitions (`models/REVIEW.md`). The model's draft 2 and the simulator (`sim/DESIGN.md`) are the next tests.

## Options for the owner

For each of R1–R4: **adopt as written**, **adopt with the amendment** (R1′–R4′), or **reject**. This session recommends:
- adopting R1′, R3′ and R4′, recording now that R1′(a, c) and R4′ are not enforced until P3 stage 1;
- holding R2 until the authority model's draft 2 checks R2′'s liveness floor.
