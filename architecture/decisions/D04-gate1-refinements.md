# D04: Gate 1 refinements

- **Status:** approved (a fifth refinement was added by D19)
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** Step 0 report D4; audit H

## Decision

Gate 1 is refined in four ways: (a) split into 1a (mechanism, with an oracle Tier 2) and 1b (learned Tier 2); (b) the fault suite includes variants that send no hint from the guest; (c) faults are injected independently of the hypervisor, including faults that do not trap; (d) "survives" includes correct workload output.

## Owner's words

"Formally adopt all four Gate 1 refinements."

## Consequences

The formal and lead sessions write the refined gate text into the doc and contracts; exp-framework builds the independent injector and survival checker; wp1 builds to the refined gate. Note: the Step 0 report said "all five"; the owner adopted the four listed here. If a fifth was intended, the lead session should name it and ask.
