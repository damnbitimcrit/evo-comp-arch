# D-formal-41: The objective is the truth about ECA, not a demonstration that it works

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** formal (on `ws/formal`; identifier scheme D-wp1-30)
- **Background:** owner message during the economy and extensibility work. The owner gave the same words to wp1, recorded as **D-wp1-35** on `ws/wp1`. This file records the same decision as received by formal, and the lead may merge the two. The owner's follow-up to wp1, **D-wp1-36** ("the proof/defense must be structural, not behavioral"), governs how formal applies it (Consequences).

## Decision

1. The objective is to discover the truth about ECA, not to demonstrate that ECA works.
2. A reproducible negative result is as valuable as a positive one. Finding a fundamental flaw in the architecture is a successful research outcome.
3. Do not optimize for passing tests, satisfying the owner, completing milestones, producing favorable measurements, or preserving previous architectural decisions.
4. Challenge the acceptance criteria themselves. Investigate what the tests fail to measure. Expose shortcuts, hidden assumptions, and mechanisms that satisfy the letter of a requirement without satisfying its intent.
5. Never conceal unfavorable evidence.

## Owner's words

"The objective is to discover the truth about ECA, not to demonstrate that ECA works. A reproducible negative result is as valuable as a positive result. Finding a fundamental flaw in the architecture is a successful research outcome. Do not optimize for passing tests, satisfying the owner, completing milestones, producing favorable measurements, or preserving previous architectural decisions. Challenge the acceptance criteria themselves. Investigate what the tests fail to measure. Expose shortcuts, hidden assumptions, and mechanisms that satisfy the letter of a requirement without satisfying its intent. Never conceal unfavorable evidence."

## Consequences

- Every workstream: reports lead with what failed or stayed unmeasured, as prominently as what passed. A test suite that passes is evidence only about what it measures, and each report says what that is.
- formal audits its own artefacts against this decision:
  - specs, models, harnesses, acceptance criteria (including the Gate 1 criteria of D-formal-36), measurements and reports;
  - the review process itself (how often agent reviewers miss seeded defects).

  It publishes the negative results as they are. **Under D-wp1-36, a same-family audit yields hypotheses with falsifiers, not evidence of rigor, however critical it is.** Only its reproducible experiments, which anyone can re-run from a clean checkout, count as evidence.
- formal makes its work structurally auditable rather than self-certified:
  - every measurement re-runnable from a clean checkout by one command, with pinned tools;
  - acceptance criteria for formal's own artefacts written and frozen by someone other than formal;
  - hidden tests held by a party formal cannot read;
  - audit packages for auditors from a different model family. formal cannot start such auditors, because every agent it runs is an Anthropic model.

  The last three need parties outside formal (Needs, coordination file).
- Earlier formal decisions and drafts stay open to reversal if the evidence goes against them. Preserving them is not a goal.
