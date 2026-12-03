# D05: Hypervisor base

- **Status:** approved (provisional)
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** Step 0 report D5; audit C6

## Decision

Use Xvisor, and keep the hypervisor implementation replaceable.

## Owner's words

"provisionally: Use Xvisor, but keep the hypervisor implementation replaceable."

## Consequences

Supervisor logic (fault routing, authorization, rollback, patch policy) sits behind a narrow hypervisor interface; nothing Xvisor-specific goes into a contract.
