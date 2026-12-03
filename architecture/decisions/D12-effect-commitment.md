# D12: External effects and rollback

- **Status:** investigation approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** owner message, 2026-11-30

## Decision

Investigate a universal commitment mechanism, not only device-level output buffering. Physical actuators, network transmissions, storage writes and other irreversible operations need different commitment and recovery guarantees; buffering alone cannot solve every case.

## Owner's words

"Investigate a universal commitment mechanism rather than only device-level buffering."

## Consequences

wp1 writes the proposal (`architecture/proposals/2026-11-30-wp1-effect-commitment.md`) and builds device-level holding as one instance of it. Adoption is a later owner decision.
