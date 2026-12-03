# D-formal-33: Exchange authentication: guarantees, not one mechanism

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** formal (on `ws/formal`)
- **Formerly:** D-formal-33 on ws/formal (renamed under D-wp1-30, collision-free identifiers)
- **Background:** formal review triage RS-1 (blocker), RS-2, RS-4, RS-5, RS-12, RS-14

## Decision

Exchange authentication covers the messages that follow the handshake, replay protection and the negotiated contract versions, not only the initial handshake. The specification states end-to-end security guarantees rather than mandating one implementation. It permits authenticated transport or record-level protection wherever each demonstrably satisfies those guarantees.

## Owner's words

"Ensure exchange authentication covers subsequent messages, replay protection and negotiated contract versions, not just the initial handshake."

"For authentication, specify end-to-end security guarantees rather than mandating one implementation. Permit authenticated transport or record-level protection where each demonstrably satisfies those guarantees."

## Consequences

- formal: `eca.xf` draft.3 states the guarantees as properties. Each admitted profile (for example TLS 1.3 with channel binding, or record-level protection) carries a demonstration that it satisfies them, as a symbolic protocol model. Algorithm agility is negotiated under the same protection (D-formal-28, refinement 3).
- Consumers of `eca.xf` draft.2 should treat its `AUTH` as handshake-only (finding RS-1, confirmed, not mitigated).

## See also

D-formal-41 (2026-12-02): the objective is the truth about ECA, not a demonstration that it works. Negative results are successful outcomes. Challenge the acceptance criteria and expose what the tests fail to measure. It governs all work under this decision.
