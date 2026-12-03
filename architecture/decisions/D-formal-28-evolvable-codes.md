# D-formal-28: Evolvable codes and algorithms in the exchange format (F-D6)

- **Status:** approved, conditional (the refinements below are conditions)
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** formal (on `ws/formal`)
- **Formerly:** D-formal-28 on ws/formal (renamed under D-wp1-30, collision-free identifiers)
- **Background:** formal review triage (`evidence/reports/2026-11-30-formal-1-review-triage.md`) §7, F-D6; review finding RC-1

## Decision

An unknown representation or code value is refused per value, not per stream, and capabilities are negotiated, with these refinements:
1. Unknown non-critical elements may be forwarded opaquely.
2. Unknown critical elements must prevent dependent operations from committing.
3. Cryptographic algorithm agility must include authenticated negotiation and downgrade protection.

Mapping: refinements 1 and 2 bear on how unknown elements are handled, and 3 on algorithm identifiers. The owner's message lists the refinements under "F-D6 through F-D8" without naming which applies to which; this is formal's reading.

## Owner's words

First message: "Accept F-D6 through F-D9".

Correction: "Correction: Approve F-D6 through F-D8, subject to the following refinements: Unknown noncritical elements may be forwarded opaquely. Unknown critical elements must prevent dependent operations from committing. Cryptographic algorithm agility must include authenticated negotiation and downgrade protection. Distinct noise-source sets are necessary under the proposed independence rules but are not sufficient evidence of independence. Require a justified statistical model."

## Consequences

- formal: `eca.xf` draft.3. Value-level refusal, an opaque element type and opaque forwarding of non-critical unknowns, a negotiated capability list, and algorithm identifiers whose negotiation is authenticated and downgrade-protected (D-formal-33).
- formal, and coordinator and transaction owners (wp1, ref-impl): a refused value's dependents cannot commit. The dependency scope is to be defined so that only dependents stop, not the whole system (as for D-formal-32).
- The owner also said: "Propagate these decisions, including G-2 and G-3, into the shared decision register and active workstreams. Independently verify the resulting implementations before marking findings mitigated." Under D24, no finding this decision addresses is mitigated until an independently verified implementation removes it.

## See also

D-formal-41 (2026-12-02): the objective is the truth about ECA, not a demonstration that it works. Negative results are successful outcomes. Challenge the acceptance criteria and expose what the tests fail to measure. It governs all work under this decision.
