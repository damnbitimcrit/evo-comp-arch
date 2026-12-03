# D-wp1-38: Assurance sized for Gate 1, then back to engineering

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** wp1
- **Background:** the owner's answer to the access-separation design (`architecture/proposals/2026-12-02-wp1-structural-assurance.md` §2.1a to 2.1c) and preservation (§2.5) added under D-wp1-37.

## Decision

1. The access-separation design and the preservation rules are approved. The owner handles the setup.
2. The append-only campaign register is equally important: failed, interrupted and unfavorable experiments remain part of the project's history.
3. The assurance infrastructure must not become a project larger than ECA itself. Establish sufficient isolation for Gate 1, then return to engineering.

## Owner's words

"Approved. Will handle setup.

The append-only campaign register is equally important. Failed, interrupted and unfavorable experiments must remain part of the project's history.

Don't let the assurance infrastructure become a project larger than ECA itself. Establish sufficient isolation for Gate 1, then we return to engineering."

## Consequences

wp1's assurance work is cut to what Gate 1 needs:

- run the barrier probe (§2.1c) once the owner's setup exists;
- keep a frozen-candidate recipe that the custodian can build on a clean machine;
- list only Gate 1's gate-critical claims in a claims registry;
- keep the campaign register (`evidence/reports/wp1-campaigns.md`) current.

A container image, R2 scripts for every past result and a registry of all claims are dropped unless a Gate 1 claim needs them. wp1 returns to engineering, starting with ROLLBACK (task 6).
