# D-formal-36: Gate 1 severity classes and targets are prototype acceptance criteria

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** formal (on `ws/formal`; identifier scheme D-wp1-30)
- **Background:** Gate 1 text proposal §7 (revision 3); `eca.spec.adaptive` §4.1; D-formal-26 left the classes open

## Decision

The proposed Gate 1 severity classes and statistical targets are approved as **prototype acceptance criteria**, not permanent architectural guarantees:

| Class | Failure | p_max | Confidence |
|---|---|---|---|
| A, critical | Corrupted output externalized, or a safety gate bypassed | 0.01 | 99% |
| B, contained | Failed recovery that is contained | 0.05 | 95% |
| C, degraded | Recovered, but outside the performance envelope; not gated | 0.10 | 90% |

## Owner's words

"Approve the proposed Gate 1 severity classes and statistical targets as prototype acceptance criteria, not permanent architectural guarantees."

## Consequences

- formal: the Gate 1 text proposal records the classes as approved prototype criteria. Nothing in a contract or spec may cite them as a guarantee of the architecture; they are the acceptance rule for this prototype gate.
- exp-framework: the sampling plan and evidence records use these targets.
- Later gates set their own targets.
