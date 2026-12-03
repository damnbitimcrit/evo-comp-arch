# D-formal-31: Waivers accept residual risk; they do not create certainty (F-D9, modified)

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** formal (on `ws/formal`)
- **Formerly:** D-formal-31 on ws/formal (renamed under D-wp1-30, collision-free identifiers)
- **Background:** formal review triage §7, F-D9; review finding RC-18

## Decision

1. An owner waiver permits accepting residual risk. It cannot convert an uncertain reliability claim into certainty.
2. Outcomes distinguish `REQUIREMENT_MET`, `WAIVED` and `UNMET`.
3. Verifier defect allowances must have documented justification, and must not default to zero without evidence.

This replaces formal's recommendation that ρ = 1 be satisfiable with a named waiver.

## Owner's words

"Modify F-D9: an owner waiver permits accepting residual risk but cannot convert an uncertain reliability claim into certainty. Distinguish REQUIREMENT_MET, WAIVED and UNMET. Verifier defect allowances must have documented justification and must not default to zero without evidence."

The owner's first message said "Accept F-D6 through F-D9"; the correction supersedes it for F-D9.

## Consequences

- formal:
  - `eca.req`: a waiver names the owner's decision, records the residual risk it accepts, and yields `WAIVED`, never `REQUIREMENT_MET`;
  - `eca.verifier`: δ_defect has no zero default; a value of zero needs cited evidence;
  - coordinator protocol: a third terminal outcome;
  - `eca.spec.uncertainty` Definition 8.5.
- exp-framework: mutation-testing evidence is the proposed justification for δ_defect.
- The owner also said: "Propagate these decisions, including G-2 and G-3, into the shared decision register and active workstreams. Independently verify the resulting implementations before marking findings mitigated." Under D24, no finding this decision addresses is mitigated until an independently verified implementation removes it.
