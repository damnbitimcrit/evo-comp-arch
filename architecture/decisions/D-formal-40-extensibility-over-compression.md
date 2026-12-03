# D-formal-40: Extensibility before compression; canonical form must not depend on the modes a reader knows

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** formal (on `ws/formal`; identifier scheme D-wp1-30)
- **Background:** the economy synthesis candidate (`evidence/scripts/formal_xf_economy/candidates/synthesis/DESIGN.md` §4.4) defines canonical encoding as "the admissible mode with the shortest body" and freezes each mode set as a GROUP version. A new mode then costs a version that older readers refuse. Six reviewer findings are disputed and eight design questions (S-O1 to S-O8) are open.

## Decision

1. Extensibility is the primary concern, not compression.
2. Canonical encoding must not depend on which encoding modes a reader happens to know.
3. The six disputed findings and the eight open design questions are resolved before the format is adopted.
4. The governing principle: reduce overhead without sacrificing semantics, guarantees or future extensibility.

## Owner's words

"My biggest concern is extensibility, not compression. Canonical encoding should not become dependent on which encoding modes a reader happens to know. That could undermine ECA's ability to introduce future representations without breaking existing components."

"Continue resolving the six disputed findings and eight open design questions before adopting the format."

"The governing principle remains: reduce overhead without sacrificing semantics, guarantees or future extensibility."

## Consequences

- formal: the compact layer is redesigned so that every reader judges validity, identity, integrity and authentication the same way whatever modes it knows. A future mode must not make an existing component misread anything, nor refuse more than what depends on the unknown element (D-formal-28). It must not change the identity of any value, nor break forwarding or authentication.
- Nothing from the economy work enters `eca.xf` draft.3 until the disputes and open questions are resolved and an independent review confirms these properties with forward-compatibility tests.

## Owner's follow-up (2026-12-02)

"A hybrid may ultimately prove preferable, but let the experiments determine that."

"Approach B particularly aligns with 'foundational completeness'. Imagine a component built today interpreting a representation introduced decades later without requiring a software update, within the capabilities of its original descriptor interpreter..."

**Reading, recorded by formal.** This is not a choice between A and B; the experiments decide. It names what the comparison must measure. D-wp1-26 defines foundational completeness as "capable of standing indefinitely on its own … something that can evolve forever without requiring its owner to upgrade forever". For the exchange format, the test therefore adds one property, P9:
- **P9.** A component built today decodes **exactly**, with no software update, a representation introduced later whose decoding lies within the capabilities of the descriptor interpreter that component already has.
- For one whose decoding lies outside those capabilities, the component refuses only what depends on it and never misreads (P1, P2).

The judge scores what fraction of plausible future representations fall within a given interpreter's capabilities, and what that interpreter costs in complexity, resources and attack surface.

## See also

D-formal-41 (2026-12-02): the objective is the truth about ECA, not a demonstration that it works. Negative results are successful outcomes. Challenge the acceptance criteria and expose what the tests fail to measure. It governs all work under this decision.
