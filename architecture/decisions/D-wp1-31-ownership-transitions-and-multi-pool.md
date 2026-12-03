# D-wp1-31: Transitions between ownership models; devices in several pools; single-owner experience first

- **Status:** approved (requirements); design to be proposed
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** owner reply confirming the three ownership models of D-wp1-29

## Decision

1. **Transitions without redesign.** The architecture preserves the ability to move between the three ownership models (single owner, trusted group, independent owners) without architectural redesign.
2. **Membership of several pools.** A device can participate in more than one authorized pool at once, subject to resource allocation, isolation and permissions the device's owner defines.
3. **Priority.** The single-owner consumer experience comes first; extensibility toward the other two models is preserved, not traded against it.

## Owner's words

"Confirmed. Those are exactly the three ownership models I intended."

"Preserve the ability to transition between them without architectural redesign. A device should also be able to participate in multiple authorized pools, subject to resource allocation, isolation and owner-defined permissions."

"Prioritize the single-owner consumer experience while preserving extensibility toward the other models."

## Consequences

- With D-wp1-29's criterion (the simpler model pays nothing for the more complex ones), this sets the test for every ownership mechanism: a single-owner installation pays nothing extra, and it can still become, or join, a trusted group or an independent-owner pool later by adding layers, not by changing its core.
- Because a device may belong to several pools, a pool is not the same thing as an owner. Each device keeps one owner, who decides which pools it joins, how its resources are divided among them, and how each pool's work is isolated from the others and from the owner's own work.
- wp1 works this out in the accumulation proposals (`architecture/proposals/2026-11-30-wp1-computational-accumulation.md` and `…-accumulation-unification.md`). Nothing is built in Phase 1.
