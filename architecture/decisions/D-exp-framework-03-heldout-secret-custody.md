# D-exp-framework-03: Custody of held-out secrets

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** exp-framework
- **Background:** commit–reveal for held-out workloads (audit C12); `evidence/workloads/README.md`

## Decision

The held-out seed is preserved privately and separately from the repository.

## Owner's words

"Preserve the held-out seed privately and separately."

## How it is kept (`linsys-heldout-v1`)

[Custody details for held-out material are kept in the project's private repository.]

## Consequences

- **exp-framework:** future held-out sets use the same two-copy custody. A set whose bundle is lost is recorded as void and never silently replaced.
