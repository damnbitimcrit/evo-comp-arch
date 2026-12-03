# D-wp1-36: Assurance must be structural, not behavioral

- **Status:** approved (principle); mechanisms proposed in `architecture/proposals/2026-12-02-wp1-structural-assurance.md`
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** wp1
- **Background:** follows D-wp1-35. wp1 answered D-wp1-35 by starting an adversarial review run by agents of the same model family; the owner pointed out that self-criticism can itself be a way of satisfying a perceived expectation.

## Decision

The proof and defense of ECA's claims must be structural, not behavioral: hidden tests, independently defined acceptance criteria, reproducible experiments, and auditors from different model families.

## Owner's words

"Simply put: self-criticism can be satisfying a perceived expectation.

Ultimately, the proof/defense must be structural, not behavioral: hidden tests, independently defined acceptance criteria, reproducible experiments and auditors from different model families."

## Consequences

- No claim counts as established because its producer, or a checker of the same model family, says so, however critical that checker is. A same-family review yields hypotheses with falsifiers, not evidence of rigor. This includes wp1's red-team review (`evidence/reports/2026-12-02-wp1-red-team.md`).
- The four mechanisms need parties outside wp1: hidden tests held by someone wp1 cannot read; acceptance criteria written and frozen by someone other than the builder; experiments any third party can re-run from a clean checkout; auditors from a different model family, which wp1 cannot start, because every agent it can run is an Anthropic model. wp1's part is to make its work auditable, not to audit itself.
- No Gate 1 result is claimed until hidden tests and independently defined criteria exist for it.
