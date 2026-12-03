# D-formal-34: Statistically valid guarantees under adaptive execution

- **Status:** investigation approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** formal (on `ws/formal`)
- **Formerly:** D-formal-34 on ws/formal (renamed under D-wp1-30, collision-free identifiers)
- **Background:** formal review triage RM-1, RC-7 (Proposition 8.6 fails under selection)

## Decision

Formal investigates statistically valid uncertainty guarantees under adaptive execution, repeated attempts, result selection and optional stopping, as a foundation of the architecture.

## Owner's words

"Investigate statistically valid uncertainty guarantees under adaptive execution, repeated attempts, result selection and optional stopping. This is foundational to ECA, not merely a specification correction."

## Consequences

- formal: `architecture/spec/adaptive-validity.md`, covering:
  - which guarantees survive selection and stopping;
  - union-bound and δ-spending accounting;
  - fresh-randomness verification;
  - anytime-valid confidence sequences;
  - composition across a pipeline.

  It also supplies the Gate 1 sampling plan (D-formal-26). Consequences reach the requirement contract, the coordinator, the verifier interface and the measurement log.

## See also

D-formal-41 (2026-12-02): the objective is the truth about ECA, not a demonstration that it works. Negative results are successful outcomes. Challenge the acceptance criteria and expose what the tests fail to measure. It governs all work under this decision.
