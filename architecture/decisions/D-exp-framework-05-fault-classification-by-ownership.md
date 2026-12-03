# D-exp-framework-05: Injected faults are classified by ownership of the affected architectural state

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** exp-framework
- **Refines:** D-exp-framework-01 (hypervisor-state faults are a separate resilience investigation)
- **Background:** the Gate 1 injector prototype classified injections by the hart's privilege mode at the stop. exp-framework proposed classifying memory faults by target ownership and register faults by mode (`architecture/proposals/2026-11-30-exp-framework-gate1-harness-interface.md` §7).

## Decision

1. An injected fault is classified by **who owns the architectural state it affects**, not by the privilege mode at injection time.
2. **Guest-owned state** remains within Gate 1's recovery scope, **even when the hypervisor is accessing it**.
3. **Hypervisor-owned state** remains a separate resilience investigation (D-exp-framework-01).
4. **Ambiguous or shared state** is classified explicitly, and the classification is justified.

## Owner's words

"Agreed. Classify injected faults by ownership of the affected architectural state rather than the privilege mode at injection time. Guest-owned state remains within Gate 1's recovery scope, even when accessed by the hypervisor. Hypervisor-owned state remains a separate resilience investigation. Ambiguous or shared state should be explicitly classified and justified."

## Consequences

- **exp-framework:**
  - the ownership table and its justifications are `implementation/harness/sq0h/gate1/ownership.py`, summarized in the Gate 1 proposal §2;
  - every injection record carries `owner`, `ownership_basis` (the table entry, or the rule that decided it) and the hart mode at the stop, kept as context;
  - mode is no longer a classifier;
  - the injector is changed to classify through the table.
- **wp1:** the ownership of Xvisor's memory needs a map: hypervisor text, data and stacks; the per-vCPU saved register areas; G-stage page tables; device-emulation state; shared rings. This is added to the A1 ask (`sut.json`).
- **formal:** the Gate 1 text's `injection` and `fault_model` fields gain `owner` and `ownership_basis`.

## Amendment 1 (2026-12-02): gaps stay visible

**Owner's words:** "distinction for reporting: excluded, shared and unclassified state must remain visible as coverage gaps, rather than disappearing from the results."

**Decision:** an injection whose state is shared or unclassified, or that is excluded from a rate for any other reason, is never dropped. Examples of other reasons: the injection could not be read back, or the outcome was `late` or `other`. Every Gate 1 report carries a **coverage table**:
- each owner class (guest, hypervisor, firmware, shared, unclassified), with its injection count, outcome counts and intervals;
- the exclusions, each with its reason and count;
- the fraction of all injections that the Gate 1 recovery claim does *not* cover, with its interval.

The recovery and containment lines keep their meaning. The gaps sit next to them and are not folded into them.

**Not a directive (owner, same message):** "the ownership map could also become useful beyond fault injection, potentially supporting recovery boundaries, resource isolation and fault attribution. Future unification opportunity, not a new directive." It is recorded under Unification opportunities in `architecture/coordination/exp-framework.md`.
