# D-formal-29: One uncertainty representation for every engine (F-D7)

- **Status:** approved, conditional (the refinement below is a condition)
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** formal (on `ws/formal`)
- **Formerly:** D-formal-29 on ws/formal (renamed under D-wp1-30, collision-free identifiers)
- **Background:** formal review triage §7, F-D7; review finding RC-11; wp1's uncertainty proposal (`architecture/proposals/2026-11-30-wp1-uncertainty-framework.md` on `ws/wp1`, under D13(4))

## Decision

Formal's uncertainty kinds become the single contract and absorb wp1's mechanisms: its interval (as `abs.interval`), `invalid`, `absent`, noise-source sets `src`, and rule U-1 (an unknown kind reads as `unknown`). wp1's `stddev` satisfies no accuracy requirement until a named procedure converts it. Refinement: distinct noise-source sets are necessary under the proposed independence rules but are not sufficient evidence of independence; a justified statistical model is required.

## Owner's words

"Correction: Approve F-D6 through F-D8, subject to the following refinements: Unknown noncritical elements may be forwarded opaquely. Unknown critical elements must prevent dependent operations from committing. Cryptographic algorithm agility must include authenticated negotiation and downgrade protection. Distinct noise-source sets are necessary under the proposed independence rules but are not sufficient evidence of independence. Require a justified statistical model."

"F-D7 is particularly significant. Formal and WP1 are now consolidating independently developed uncertainty mechanisms into a single architectural contract. That's the unification we've been aiming for from the beginning."

## Consequences

- formal: `eca.spec.uncertainty` draft.3 or later. An independence rule (R-PROB-IND, an independent dist.moments rule) applies only when the inputs' `src` sets are disjoint **and** a statistical model of the joint noise justifies independence. That model is named, carries its own evidence and derivation, and is capped at `modelled` unless measured. Disjoint `src` alone licenses nothing.
- wp1: its prototype bound TLV and `SQ0_UNCERT` map onto the single contract. wp1 checks formal's reconciliation section.
- The owner also said: "Propagate these decisions, including G-2 and G-3, into the shared decision register and active workstreams. Independently verify the resulting implementations before marking findings mitigated." Under D24, no finding this decision addresses is mitigated until an independently verified implementation removes it.
