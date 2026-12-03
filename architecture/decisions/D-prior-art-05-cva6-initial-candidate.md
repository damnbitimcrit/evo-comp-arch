# D-prior-art-05: CVA6 is the initial hardware candidate, not an architectural dependency

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** prior-art
- **Background:** prior-art's CVA6 H-extension findings and the Gate 2 proposal (D-prior-art-03).
- **Related:** D09 (RISC-V for Phase 1, without architectural commitment), doc open decision 1.

## Decision

CVA6 is maintained as the initial hardware candidate. It is not an architectural dependency.

## Owner's words

"Maintain CVA6 as the initial hardware candidate, not an architectural dependency."

## Consequences

- No contract, spec or limits-register entry may depend on a CVA6-specific behaviour. CVA6 limits found so far (the `medeleg` mask on cause 19, CV-X-IF's unprivileged and stateless scope, the open H defects) are recorded as prototype or implementation constraints, not architecture.
- G2-R7's fallback-core list stays current.
