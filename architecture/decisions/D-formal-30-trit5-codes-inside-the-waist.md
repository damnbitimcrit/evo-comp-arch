# D-formal-30: trit5 control codes stay inside the waist (F-D8)

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** formal (on `ws/formal`)
- **Formerly:** D-formal-30 on ws/formal (renamed under D-wp1-30, collision-free identifiers)
- **Background:** formal review triage §7, F-D8; review finding RC-4; wp1 uncertainty proposal §3.7

## Decision

The doc's in-band trit5 control codes stay inside the waist as per-slot value states of a trit5 element type (`trit5c`) in the exchange format, rather than moving supervisor streams outside it.

## Owner's words

"Correction: Approve F-D6 through F-D8, subject to the following refinements: Unknown noncritical elements may be forwarded opaquely. Unknown critical elements must prevent dependent operations from committing. Cryptographic algorithm agility must include authenticated negotiation and downgrade protection. Distinct noise-source sets are necessary under the proposed independence rules but are not sufficient evidence of independence. Require a justified statistical model."

## Consequences

- formal: `eca.xf` draft.3 `trit5c`; `eca.spec.uncertainty` per-slot states. Code 243 is subject to D-formal-32.
- The owner also said: "Propagate these decisions, including G-2 and G-3, into the shared decision register and active workstreams. Independently verify the resulting implementations before marking findings mitigated." Under D24, no finding this decision addresses is mitigated until an independently verified implementation removes it.
