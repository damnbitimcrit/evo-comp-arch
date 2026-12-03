# D-formal-32: Control codes 243 and 246 (wp1 Q5)

- **Status:** approved; the treatment of dependent results under 246 is an investigation
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** formal (on `ws/formal`)
- **Formerly:** D-formal-32 on ws/formal (renamed under D-wp1-30, collision-free identifiers)
- **Background:** wp1 uncertainty proposal Q5 (`ws/wp1`); formal review triage RC-4

## Decision

1. Code 243 applies only to streams that explicitly declare compatible control-code semantics.
2. Code 246 suspends or invalidates the affected calibration epoch until it is revalidated.
3. The scope and treatment of results that depend on that epoch are to be investigated, without imposing a system-wide interruption.

## Owner's words

"Resolve Q5: Code 243 applies only to streams explicitly declaring compatible control-code semantics. Code 246 suspends or invalidates the affected calibration epoch pending revalidation. Investigate the scope and treatment of dependent results without imposing a system-wide interruption."

## Consequences

- formal: a stream profile (or `trit5c` parameter) that declares control-code semantics, so that 243 means nothing on a stream without that declaration.
- formal investigates dependency-scoped invalidation: which values and commitments depend on an epoch (through provenance, `src` and lineage), what happens to them (suspended, downgraded to `unknown`, re-verified), and how revalidation restores them. It shares a mechanism with D-formal-28 refinement 2.
- wp1 owns the trit5 library's 246 handling and Tier 1 behaviour.
