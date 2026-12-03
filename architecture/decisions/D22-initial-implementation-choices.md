# D22: Status of the initial effect classes and trit5 conventions

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** wp1 report 1, decisions 6 and 7

## Decision

The initial effect classes (internal, held, replayable) and the trit5 stream conventions (padding trit 0, control codes only on 5-trit boundaries, framing left to the formal workstream) are approved as implementation choices. They are not permanent architectural boundaries.

## Owner's words

"The initial effect classes and trit5 conventions are implementation choices, not permanent architectural boundaries."

## Consequences

Contracts and specs must not hard-code these choices; the code keeps them in one place each so they can change.
