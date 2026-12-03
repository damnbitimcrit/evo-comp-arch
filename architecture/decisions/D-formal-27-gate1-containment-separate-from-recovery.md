# D-formal-27: Gate 1: a clean HALT is containment, reported separately from recovery

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** formal (on `ws/formal`)
- **Formerly:** D-formal-27 on ws/formal (renamed under D-wp1-30, collision-free identifiers)
- **Background:** formal Gate 1 text proposal, choice G-3

## Decision

A run of a case whose expected verdict is HALT passes when it halts cleanly, and counts as successful fault containment. Containment is reported separately from successful recovery, and never added to it.

## Owner's words

"For G-3, an expected clean HALT passes as successful fault containment, but must be reported separately from successful recovery."

## Consequences

- formal: the Gate 1 text proposal, sections 3.2 and 3.3: two report lines, each with its own interval.
- exp-framework: the survival checker classifies each run as recovery or containment.
