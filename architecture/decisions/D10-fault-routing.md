# D10: Fault routing order

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** Step 0 report D10; audit C7

## Decision

Rollback first, as the initial and configurable policy: a fault not covered by a PASS rule goes to ROLLBACK and a re-run; Tier 2 (code 243) is consulted for a fault that reproduces.

## Owner's words

"Rollback first as the initial, configurable policy."

## Consequences

This departs from the doc's third fault trace, which the lead should update as a tracked suggestion. wp1 keeps the doc's Tier-2-first order available as the alternative setting of the same switch.
