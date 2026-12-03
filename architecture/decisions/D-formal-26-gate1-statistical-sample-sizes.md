# D-formal-26: Gate 1: statistically justified sample sizes and confidence intervals

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** formal (on `ws/formal`)
- **Formerly:** D-formal-26 on ws/formal (renamed under D-wp1-30, collision-free identifiers)
- **Background:** formal Gate 1 text proposal, choice G-2

## Decision

The number of runs per Gate 1 case is set by a statistical justification from the fault's severity, the variability of its outcome and the confidence required. Results are recorded as confidence intervals, not only as pass percentages.

## Owner's words

"For G-2, establish statistically justified sample sizes based on fault severity, variability and confidence requirements. Record confidence intervals rather than relying solely on pass percentages."

## Consequences

- formal: the sampling plan comes from its study of statistically valid guarantees under adaptive execution (D-formal-34), because a gate run "until it looks good" is optional stopping. It covers, per severity class, the rate to exclude, the confidence, the number of runs, the variability model, the interval method and the stopping rule. It goes into the Gate 1 text proposal.
- exp-framework: evidence records carry the counts and intervals.
- Open: the severity classes and their targets are proposed by formal for the owner to confirm. These words do not fix them.
