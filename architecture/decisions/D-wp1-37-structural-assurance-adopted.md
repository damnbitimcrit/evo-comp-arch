# D-wp1-37: Structural assurance adopted: custody, auditors, criteria, pre-registration, preservation

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** wp1
- **Background:** the owner's answers to the four questions in `architecture/proposals/2026-12-02-wp1-structural-assurance.md` (D-wp1-36), plus two further requirements.

## Decision

1. **Hidden tests:** the Experimental Framework workstream holds the hidden tests outside the implementation agents' accessible environment, and includes externally sourced faults where feasible.
2. **Auditors:** consequential claims get non-Anthropic auditors. Human review is required before a gate is declared passed.
3. **Acceptance criteria:** Formal and Experimental Framework define them; the owner approves and freezes them; implementation agents may challenge them through proposals.
4. **Evidence for gate-critical claims:** pre-registration, and evidence that can be reproduced externally.
5. **Real separation:** hidden-test custody involves actual access separation, not merely instructions telling agents not to read the tests.
6. **Preservation:** negative results, failed campaigns and superseded acceptance criteria are preserved.

## Owner's words

"Approved.

1. Experimental Framework holds the hidden tests outside the implementation agents' accessible environment. Include externally sourced faults where feasible.
2. Use non-Anthropic auditors for consequential claims and require human review before declaring a gate passed.
3. Formal and Experimental Framework define acceptance criteria. The owner approves and freezes them. Implementation agents may challenge them through proposals.
4. Require pre-registration and externally reproducible evidence for gate-critical claims.

Ensure hidden-test custody involves actual access separation, not merely instructions telling agents not to read the tests.
Preserve negative results, failed campaigns and superseded acceptance criteria.
Continue existing workflows without interruption."

## Consequences

- wp1 is an implementation workstream: it may not hold, read or run the hidden tests, and it cannot set up their separation either, because the separation must not depend on wp1's cooperation. The setup that makes separation real is in the proposal (section 2.1a): what the owner configures, what exp-framework does, and a pre-announced probe showing that an implementation session is refused.
- "Consequential claims" and "gate-critical claims" still need a list. wp1 marks candidates in its claims registry; the owner, Formal and Experimental Framework settle it.
- Preservation applies to wp1's own record: `evidence/reports/wp1-campaigns.md` lists every wp1 campaign, including failed, stopped and superseded ones, and is append-only. Superseded criteria and decisions stay in place with a `Superseded by:` line; nothing is deleted.
- Existing workflows continue without interruption.
