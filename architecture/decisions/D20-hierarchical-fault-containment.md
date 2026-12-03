# D20: Fault containment scope

- **Status:** approved (direction); design to be proposed
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** wp1 report 1, decision 4; audit C13

## Decision

Partition-scoped HALT is generalized into hierarchical fault containment: isolate the smallest affected failure domain and escalate only when necessary.

## Owner's words

"Generalize partition-scoped HALT into hierarchical fault containment: isolate the smallest affected failure domain and escalate only when necessary."

## Consequences

wp1 writes the design as a proposal (`architecture/proposals/2026-11-30-wp1-hierarchical-fault-containment.md`). No cross-partition or availability claim is made until containment below machine scope is built and tested.
