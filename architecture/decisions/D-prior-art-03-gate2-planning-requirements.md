# D-prior-art-03: Gate 2 planning requirements G2-R1 to G2-R7

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** prior-art
- **Background:** `architecture/proposals/2026-11-30-prior-art-gate2-cva6-h.md` (prior-art, commit `a69d48e`), from the CVA6 H-extension findings. Upstream CVA6 has H only in simulation targets. The FPGA Linux target has H off. There are open H defects in isolation and in G-stage fences and TLBs. The `medeleg` mask can't delegate cause 19. CV-X-IF is unprivileged and stateless only.

## Decision

G2-R1 to G2-R7 are adopted as Gate 2 planning requirements:

| # | Requirement (short form; full text in the proposal) |
|---|---|
| G2-R1 | Create and pin an H-enabled FPGA target from upstream CVA6 `main`; record fit, frequency and resource change |
| G2-R2 | Bring-up criterion: firmware, Xvisor and an unmodified Linux guest boot on that bitstream before the suite runs |
| G2-R3 | Triage the H defects (#3427, #3775, #3688) with directed tests before ROLLBACK, isolation or attribution results count |
| G2-R4 | State the trap-delegation configuration (`medeleg`, `hedeleg`) Gate 2 runs at as part of the shipped configuration (D19); handle the M-mode-only hardware-error path |
| G2-R5 | Snapshot and fault state go in core CSRs or memory-mapped devices; the NPU queue is memory-mapped; CV-X-IF carries only stateless, unprivileged instructions |
| G2-R6 | Define "same suite" across QEMU and CVA6 with a per-implementation fault-class table |
| G2-R7 | Name a fallback core if G2-R1 to G2-R3 stall (contingency only) |

## Owner's words

"Adopt G2-R1 through G2-R7 as Gate 2 planning requirements."

## Consequences

- These are planning requirements. The Gate 2 criterion itself ("same suite passes on the board, no x86 anywhere; Tier 1 model beats rules") is unchanged.
- The doc edits listed in the proposal's section 5 go in as tracked suggestions (D08).
- Proposed owners of the work, from the proposal: wp1 (R1–R5), exp-framework (R6; independent verification for R3), formal (contract fields for R4 and R5), the owner (R7, when needed).
