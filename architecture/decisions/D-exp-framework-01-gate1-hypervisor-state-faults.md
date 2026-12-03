# D-exp-framework-01: Gate 1 excludes hypervisor-state faults from its recovery criterion

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** exp-framework
- **Background:** `architecture/proposals/2026-11-30-exp-framework-gate1-harness-interface.md`, question Q1; audit C16 (who repairs the supervisor)

## Decision

Faults injected into the hypervisor's own state (harts stopped in HS mode, hypervisor memory) are excluded from Gate 1's recovery criterion. They are kept as a separate resilience investigation: injected, recorded and reported, but not counted in Gate 1's recovery or containment lines.

## Owner's words

"Exclude hypervisor-state faults from Gate 1's recovery criterion, but retain them as a separate resilience investigation."

## Consequences

- **exp-framework:**
  - the injector classifies every injection by the privilege mode it hit, using QEMU's `priv` and virtualization state;
  - HS-mode injections go to a third report line, "hypervisor resilience (investigation)", with its own interval;
  - the Gate 1 predicate ignores that line.
- **formal:** the Gate 1 text names the exclusion and the separate line.
- **wp1:** no change to the Gate 1 build. The investigation bears on audit C16 (an M-mode watchdog that micro-reboots the hypervisor).
