# D-wp1-33: Instruction page-fault interception is selected on fault coverage and overhead together

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** wp1
- **Background:** refines how wp1 carries out D-prior-art-04 ("Include instruction page faults in the fault-coverage investigation", recorded by prior-art on `ws/prior-art`). wp1's first brief chose the default for intercepting cause 12 by measured overhead alone.

## Decision

Whether the supervisor intercepts instruction page faults (RISC-V cause 12) is selected on both fault coverage and performance overhead, not on overhead alone.

## Owner's words

"instruction page-fault interception should be selected based on both fault coverage and performance overhead, not overhead alone"

## Consequences

- The selection reports two measured quantities side by side, each with its uncertainty: what interception adds to fault coverage (which fault classes and how many fault instances become visible to the supervisor and open to its actions, for example a kernel instruction-fetch fault through a corrupted function pointer, which is invisible while cause 12 stays delegated) and what it costs (trap counts and time overhead, labelled as a vehicle cost under QEMU TCG).
- The default is chosen by a rule that weighs both and is stated in the design document, with the coverage that would be lost by not intercepting named explicitly. wp1 sets the rule; the owner can override it.
- Overhead measured under TCG does not transfer to hardware, so the choice is re-made per target (compare G2-R6, recorded as D-prior-art-03 on `ws/prior-art`).
