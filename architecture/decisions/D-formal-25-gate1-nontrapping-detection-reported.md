# D-formal-25: Gate 1: detection of non-trapping faults is reported, not gated

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** formal (on `ws/formal`)
- **Formerly:** D-formal-25 on ws/formal (renamed under D-wp1-30, collision-free identifiers)
- **Background:** formal Gate 1 text proposal (`architecture/proposals/2026-11-30-formal-gate1-text.md`), choice G-1; D04(c)

## Decision

For Gate 1, the detection coverage of injected non-trapping faults is reported with its confidence interval, and no minimum is required (θ_N = 0). A threshold is to be decided for a later gate once numbers exist.

## Owner's words

"Approve G-1 as recommended."

## Consequences

- formal: the Gate 1 text proposal, revision 2, section 3.3.
- exp-framework: the survival checker reports `detection_N` with its interval.
- wp1: builds to it.
