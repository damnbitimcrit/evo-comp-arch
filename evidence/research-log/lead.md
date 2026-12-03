# Research log: recursive evolution (lead session)

Each session keeps its own append-only file in this folder, `<tag>.md`, and the Recursive evolution session curates them. Each entry is dated and names the question it bears on:
- **Q1.** How do verification and governance evolve through a separate, higher-authority process without becoming a new frozen layer?
- **Q2.** What prevents circular self-approval when proposer, verifier and governance share code, data or training?
- **Q3.** How should trust be revised when a verifier is found defective after it has approved changes?

Don't edit past entries. To correct one, append a new entry that references it.

---

### 2026-11-30 · lead · Q2, Q3: one verifier name, two implementations

[Details of an unresolved upstream issue are kept in the project's private repository.]

**Lesson for Q2.** "The verifier" is not one thing. Proposer and governance can agree on a verifier's *name* while depending on different implementations. Proposed rule: one verifier artifact, with its hash recorded in every approval.

**Lesson for Q3.** When a verifier defect is found, the re-verify set is every approval whose evidence names that verifier's hash.

### 2026-11-30 · lead · Q2: inputs to a judgment

[Details of an unresolved upstream issue are kept in the project's private repository.]

**Proposed rule.** Inputs to a judgment must come from outside the thing being judged, or be able only to make the judgment more conservative (monotone hints).

### 2026-11-30 · lead · Q2: this project's own structure

The five workstream sessions are a proposer (Reference implementation), an independent verifier (Experimental framework) and governance (the owner, with Formal architecture). All run on the same model family, read the same doc and the same audit, and share most of their prompt text (`workstreams/src/common.md`). Their independence is procedural (separate directories, commit–reveal held-out sets), not epistemic.

**Open question.** How do we measure verifier independence? Candidate: mutation testing, where known-bad proposals are injected and the catch rate is measured.

### 2026-11-30 · lead · Q1: the evaluation set is its own small governance layer

Phase 04's labels are a function of hint flags its authors chose (`scenarios_600.jsonl`). The dataset defines what "dangerous" means, and no process exists for revising that definition.

**Observation.** Evaluation sets are governance artifacts. They need the same lifecycle (versioned, deprecated, reviewed) as contracts.
