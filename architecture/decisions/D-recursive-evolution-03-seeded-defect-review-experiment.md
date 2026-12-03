# D-recursive-evolution-03: Run the 80-proposal seeded-defect review experiment

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** recursive-evolution
- **Provenance:** owner's words as quoted by the recording session; **not owner-signed**.

## Decision

Run the cross-session seeded-defect review experiment (P1 of `architecture/governance/graphs/self-approval.md`) with 80 seeded proposals. Defect locations stay hidden from reviewers. Measure correlated misses, not only individual detection rates.

## Owner's words

"Proceed with the 80-proposal review experiment. Keep defect locations hidden from reviewers and measure correlated misses, not just individual detection rates."

## Consequences

- Resolves report 1, RE-3. RE-3 recommended "a pilot of about 80 seeded defects, with the lead's coordination; seeds written by this session and, if possible, by a person or another model family; never anywhere they could be adopted".
- The design, the analysis plan and how reviewers are kept from the defect key are preregistered before the first review, in `architecture/governance/experiments/p1/`.
- D-wp1-37 (recorded by wp1) requires actual access separation for hidden material, not instructions; the preregistration says how this experiment meets it or where it does not.

## This session's reading (not the owner's words)

- P1 as written (`architecture/governance/graphs/self-approval.md`) seeds items into the review queues of the real sessions (exp-framework, Formal) with the lead's coordination. The arm this session can run alone uses fresh model instances as reviewers. That arm measures correlation between instances of models and prompts, not the session-level channels in the self-approval graph; the preregistration names it as a substitute and keeps the session arm as a separate step that needs the lead.
- Every reviewer available to this session is an Anthropic model, and so is the seeder. Under D-wp1-36 and D-wp1-37 this cannot be a cross-family audit; it measures same-family correlation.
