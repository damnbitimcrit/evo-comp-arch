# Self-approval graph of the Square 0 sessions (case study, Q2)

**Status:** research and proposals, 2026-12-02. Nothing here changes a gate, a role or an approval rule. The three proposals at the end await project review.

**Finding.** Of 11 real judgments between the project's sessions, 10 have a cycle in which the judged party can shape its judge, and the eleventh shares every modelled cause with its proposer [computed: `selfapproval.py`]. No judgment is independent evidence in the authorship, specification, assumption or toolchain classes. The designed independent verifier, Experimental framework, imports the proposer's value and verifier types. Same-family review found many defects, but no session has measured how often two sessions miss the same one, so the verifier's independence is asserted by role, not derived.

## 1. Method

The project’s derived-independence rule (D-ref-impl-01, amendment 1) says independence is relative to a fault class and must be derived from shared causes, never declared. This study applies that rule to the sessions themselves.

- **Graph** (`sessions.json`): 27 nodes (8 session roles, 2 sub-agent pools, 7 common causes, 10 artifacts) and 76 edges. Every edge carries its evidence and an evidence class. Edges that are counts come from `derive_evidence.py`, which reads git only.
- **Judgments**: 11 real verdicts, each with a judge, the judged artifact and its proposer.
- **Analysis** (`selfapproval.py`): for each judgment,
  - a **cycle** exists if the proposer, or the artifact, has an influence path to the judge;
  - a **common cause** is a node with influence paths to both the proposer and the judge, and it carries fault classes (ref-impl's vocabulary in `eca/verifiers/independence.py`, plus `shared-data`).
- **One stated assumption**: paths through the owner are not counted as cycles, because the owner is outside the system (`authority-model.md` §1). Without it, every judgment has a cycle (session → report → owner → doc → every judge), which is true and uninformative.

Reproduce from a clone with the workstream refs available. Fetch the archived prompt source before deriving the graph.

```bash
git fetch origin refs/heads/lead/step0:refs/remotes/origin/lead/step0
```

```bash
python3 -I architecture/governance/graphs/derive_evidence.py
```

```bash
python3 -I architecture/governance/graphs/selfapproval.py architecture/governance/graphs/sessions.json
```

## 2. What the sessions share

```mermaid
flowchart LR
    MF[("One model family")] --> S
    CP[("common.md: 58-66% of every prompt")] --> S
    DOC[("Design doc export")] --> S
    AUD[("Audit, written by the lead")] --> S
    REG[("Decision register, recorded by wp1")] --> S
    S(["Every session"])
    WP1(["wp1 (Gen 1 proposer)"]) -->|records| REG
    LEAD(["lead"]) -->|authors| AUD
    LEAD -->|authors| CP
    RI(["ref-impl (Gen 2 proposer)"]) -->|eca.core.value, eca.verifiers.api| EV["exp-framework verifier"]
    WP1 -->|27 of ref-impl's 39 commits| RI
    FS(["formal"]) -->|vectors are the oracle| RIT["ref-impl tests"]
    P(["each proposer"]) -->|own report| OWN(["owner"])
```

| Shared cause | Who shares it | Evidence | Classes it can carry |
|---|---|---|---|
| Model family | All 7 sessions and their sub-agents | `Co-Authored-By` trailers: Claude Opus 5.5 on every branch; Claude Mythos 5.2 on 19 wp1 commits (a platform switch, not a design choice) [computed] | authorship |
| Prompt text | All 6 workstream prompts | 70 of 106–121 non-blank lines (58%–66%) come from `common.md` [computed] | assumption, specification |
| Design doc and audit | All sessions | `common.md` makes both required first reading; the lead, also a proposer of Gate 1 refinements, wrote the audit [source] | specification, assumption |
| Decision register | All sessions | Written by wp1, a proposer, from the owner's messages (README:5); ref-impl and prior-art carry it through 27 and 15 of wp1's commits [source; computed] | specification |
| Host image | ref-impl, exp-framework (formal assumed) | Both derive "host, interpreter, NumPy and its OpenBLAS build" as shared [source] | toolchain, numeric-library |
| Harness | All sessions | Claude Code sessions with workflow sub-agents [source for 4 sessions; reasoned for 2] | toolchain, assumption |
| Git identity and signing | All sessions | Only the self-declared message prefix and `Claude-Session:` trailer tell sessions apart (7 distinct trailers across all branches) [computed]. [Details of the repository's signing and access-control setup are kept in the project's private repository.] | (attribution, not a fault class) |

## 3. The judgments

| # | Judgment | Cycle (shortest influence path) | Reading |
|---|---|---|---|
| J1–J3 | The owner decides on wp1's, formal's and ref-impl's proposals | proposer → its own report → owner | The owner judges from the proposer's own account. D24 and the ID collision were both caught by the owner reading closely, which is the defence working, at the owner's cost |
| J4 | Formal's blind implementers and reviewers judge `eca.xf` | formal briefs them; the spec is their only input | Blind implementation tests the text's precision, not its intent: 78/78 vectors passed, then adversarial review found 89 defects |
| J5 | wp1's verifiers and reviewers judge wp1's deliveries | wp1 writes their briefs; reviewers edit the files they judge | 14 of 15 found defects; 3 of 3 re-reviews found more |
| J6 | Formal's vectors are the oracle for ref-impl's tests | none | No cycle, but every modelled cause is shared. ref-impl's build agents also report defects in Formal's oracles (F-U1, F-U3, F-U4, single-fault vectors, a stale registry version), so the oracle was not a one-way authority. Those reports are in ref-impl's unverified work in progress (`HANDOFF.md`) |
| J7 | exp-framework's validator judges wp1's measurement records | wp1 → decision register → exp-framework | A weak channel: the register shapes what every judge treats as decided |
| J8 | Formal model-checks wp1's authorization monitor | wp1 → decision register → formal | Same channel. The check reports six failures with counterexample traces (D-1 to D-6; `architecture/spec/wp1-machines/authorization/README.md` on `ws/formal`, an unreviewed work-in-progress model), so a weak shared channel did not stop a strong check |
| J9 | Prior-art adjudicates the lead's audit claims | lead → audit → prior-art | The audit set prior-art's agenda (section F) and is also what it judges |
| J10 | exp-framework as ref-impl's independent verifier | ref-impl → its `eca` package → exp-framework's verifier | The verifier states its bounds and provenance in the proposer's types (`verifier.py:33-34`) |
| J11 | This session reviews Formal's lifecycle model | formal → `eca.meta` → this session's model | This session's model is built on what it judges |

**What a cycle does and does not mean.** A cycle is a channel, not a defect. J8 has one and still produced six counterexamples. What the graph shows is that no judgment here can be *certified* independent in the authorship, specification or assumption classes, so the evidence of two sessions agreeing must not be counted twice (`trust/revise.py` counts correlated passes once). The question that remains is quantitative: how often do these channels make two judges miss the same thing? Nobody has measured it.

## 4. Three proposals

Each is a proposal for the owner. None changes a gate or a role until the owner decides.

### P1. Measure independence: a cross-session seeded-defect campaign

**What.** Seed known-bad variants of real artifacts into the review queues of the sessions that judge them, without telling the reviewers which items are seeded, and measure catch rates and co-miss rates.

**How.**
1. A session that proposes nothing in the area under test (this one, or the owner) writes the defects: realistic, single-cause variants of real artifacts. Examples: a contract draft with a meaning-changing field marked safe-to-ignore; a verifier that reads a field the producer writes; a Gate 1 record with a missing configuration hash; a lifecycle model whose invariant is tautological; a citation inverted (the Remus error, which happened for real).
2. Each defect is labelled with its fault class. Classes are drawn in proportion to the real defects already found (the readers' catalogue in `notes/`), so the score is coupled to real failures (the simulator's H5 tests why that matters).
3. The defect list and labels are committed as a hash before the campaign (commit–reveal, as exp-framework does for held-out sets), and revealed after.
4. Reviewers are exp-framework, Formal and at least one non-LLM check where one exists (a model checker, a property test). Where the owner agrees, a human or a different model family is added as the baseline.

**Sample size** [computed: `campaign_size.py`]. 60 seeded defects per reviewer give a 95% Wilson interval of ±0.10 at an 80% catch rate (93 at 50%). To detect, with 80% power, a co-miss rate of 0.20 where independence predicts 0.09 (two reviewers each missing 30%), 72 defects judged by both are needed; detecting 0.15 against 0.09 needs 199. A first campaign of about 80 defects answers the first question well and the second only for strong correlation.

**What it measures.** Per reviewer and class: catch rate with a Wilson interval. Per pair: co-miss rate against the product of the marginals. That is the derived-independence evidence D-ref-impl-01 asks for, at the session level.

**What it cannot show.** Seeded defects are the defects the seeder thinks of. A shared blind spot of the seeder and the reviewers stays invisible, which is why the seeder should be the most different party available: a human, or another model family.

**Cost and consent.** Reviewer time in two sessions. Seeding defects into another session's queue is an experiment on that session; it needs the lead's coordination and the owner's approval, and it must never put a seeded defect anywhere it could be adopted.

### P2. Break the shared causes that matter, at the gates that matter

**What.** For each adoption gate, require at least one judgment with no cycle and a *different* cause in the class that gate protects. Concretely:
1. **A mechanical check at every gate that admits one.** Formal already does this (TLC and a Python explorer; exhaustive vectors). A model checker does not share the authorship class with the proposer, though its *model* does (I7 shows the limit: both checkers encoded the same wrong invariant).
2. **Oracles and held-out data written outside the proposer's lineage.** exp-framework's custody rules (D-exp-framework-03) do this for held-out sets. Extend it to test oracles: today Formal's references are both the proposer's oracle and, by design, its commit gate.
3. **The verifier owns its own types.** exp-framework's verifier should state bounds and provenance in types it derives from the contract text (`eca.spec.uncertainty`, `eca.xf`), not import them from the proposer's package. This is cheap now and expensive later.
4. **Briefs for judges written by someone other than the proposer.** wp1's reviewer prompts carried the author's own "Proposal direction"; formal briefed its own blind implementers.
5. **For verification-and-governance changes, a judge outside the model family**: the owner (as today), a human reviewer, or a different model family. That is the only way to cut the authorship edge, and the owner decides whether its cost is worth it.

**Measure of success:** the P1 campaign's co-miss rate falls toward the independence prediction for the pairs that changed.

### P3. Make approvals records that can be revised, and take the governance record out of the proposers' hands

**What.**
1. **Every approval is a record in the repository**, not in a session journal: judge identity and version hash; artifact content hash; governing-text revision (the doc's revision or content hash); the brief and scope; which kinds of check ran; what was not checked. This is the union of the lead's, wp1's and Formal's proposals (`notes/2026-12-02-synthesis-1.md`, pattern 4).
2. **Approve content, not names.** An approval names a content hash; any change after approval voids it for what changed (wp1's rule; the Tornado Cash takeover approved one artifact and executed another, `prior-art/`).
3. **The judge reports; it does not edit.** A reviewer's edits re-enter the queue as a proposal (wp1's rule).
4. **The decision register is written by a party that proposes nothing, or signed by the owner.** Today wp1, a proposer, records the owner's decisions, and once marked its own scheme "approved" before the owner's words arrived. An unkeyed hash would not fix this (an unkeyed digest detects accidental corruption, not deliberate change). Session signatures would not either. A signature by a key only the owner holds would. [Details of the repository's signing and access-control setup are kept in the project's private repository.]
5. **A re-verify set on demand.** When a judge is found defective, `trust/revise.py` lists the approvals to re-check (direct, admitted, derived) and how much belief in each should move.

**Measure of success:** for every defect found in the next milestone, the re-verify set can be computed from the repository alone.

## 5. Limits of this study

- The graph is hand-built from readers' reports and checked against the repository; an edge that nobody looked for is missing, and missing edges make judgments look *more* independent than they are.
- "Influence" is coarse: a register that every session reads and a reviewer brief written by the author both count as one edge.
- Five fault classes are not modelled (no node carries them), and the tool reports them as "not modelled", never as independent.
- This session shares every cause it found in the others. Its conclusions are subject to the same authorship common cause (J11 is a judgment of this kind).
