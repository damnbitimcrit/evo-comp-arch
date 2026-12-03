# D-prior-art-04: Instruction page faults in the fault-coverage investigation

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** prior-art
- **Background:** wp1's fault-path port clears `hedeleg` bits 2, 13 and 15 for the supervised guest, but bit 12 (instruction page fault) stays delegated (`architecture/coordination/wp1.md`, Offers, on `ws/wp1` @ `2dbb607`). On RISC-V a kernel jump through a null function pointer raises cause 12; on x86 phase 04 sees it as a `#PF` with `CR2 < 0x1000` [reasoned]. Raised in `architecture/coordination/prior-art.md`.

## Decision

Instruction page faults are included in the fault-coverage investigation.

## Owner's words

"Include instruction page faults in the fault-coverage investigation."

## Consequences

- wp1 decides how: intercept cause 12 for the supervised guest, or measure what bypasses the supervisor. The suite (D04) and the per-implementation fault-class table (D-prior-art-03, G2-R6) cover cause 12.
- The delegation choice is recorded in the shipped configuration (D19).
