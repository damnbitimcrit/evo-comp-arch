# D-wp1-27: Computational Accumulation, exploration scope

- **Status:** exploration requested; no implementation yet
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Formerly:** D27 on `ws/wp1`, renumbered on 2026-11-30 under D-wp1-30 because formal's D27 on `ws/formal` has the same number
- **Background:** owner message following D-wp1-25 and D-wp1-26

## Decision

Explore Computational Accumulation (D-wp1-25) further, looking for unification opportunities, without letting the owner's wording steer any implementation yet. Five capabilities are of particular interest:

1. Automatic hardware discovery and capability assessment.
2. Cross-generation compatibility across x86, ARM, RISC-V and legacy architectures.
3. Memory and computational pooling across independently owned devices.
4. Graceful device removal without disrupting active workloads.
5. Intelligent power management, so that older hardware contributes only when beneficial.

Other workstreams, for example Formal architecture and the Reference implementation, should eventually contribute.

## Owner's words

"Eventually, other (ex: Formal and the reference implementation) workstreams should contribute too. I'd particularly like to see: Automatic hardware discovery and capability assessment. Cross-generation compatibility across x86, ARM, RISC-V and legacy architectures. Memory and computational pooling across independently owned devices. Graceful device removal without disrupting active workloads. Intelligent power management so older hardware contributes only when beneficial."

"Feel free to explore it without letting my words influence the implementation yet. I'm curious what unification opportunities you discover."

## Consequences

- This is exploration. No code in any workstream changes because of it until the owner decides. The five items are directions to explore, not requirements or acceptance criteria.
- Item 3 says *independently owned* devices. That goes beyond D-wp1-25's "devices you own": pooling across owners raises consent, accounting, mutual distrust and governance, which the exploration covers.
- wp1 writes the exploration as a proposal (`architecture/proposals/2026-11-30-wp1-accumulation-unification.md`) and lists, in `architecture/coordination/wp1.md`, what each workstream could contribute when the owner asks them to.
- Exploring is consistent with D09 (no commitment to RISC-V) and D05 (hypervisor replaceable).
