# Proposal: Gate 2 planning requirements from the CVA6 H-extension findings

- **From:** prior-art · **Date:** 2026-11-30 · **For:** owner (build plan and gates), lead, wp1
- **Status:** **adopted by the owner, 2026-11-30, as Gate 2 planning requirements (D-prior-art-03).** The Gate 2 criterion itself is unchanged. Related decisions the same day: CVA6 is the initial hardware candidate, not an architectural dependency (D-prior-art-05); instruction page faults are in the fault-coverage investigation (D-prior-art-04). The section 5 doc edits go in as tracked suggestions (D08).
- **Why now:** the owner asked that the CVA6 H-extension findings be coordinated with wp1 "so Gate 2 planning reflects the actual FPGA configuration requirements".
- **Evidence:** ledger records `F10`, `PA-EXIST-08`, `PA-HW-01`, `PA-HW-03`, `PA-REC-02`, `NEW-F10-01` and `NEW-F10-02`. All seven were re-checked by a second agent (same model family and tools, so independence is not established; D-ref-impl-01); raw output is in `evidence/prior-art/raw/ledger-priority.json`. Everything was accessed 2026-11-30. Tags: [source], [computed], [reasoned].

## 1. What Gate 2 assumes

The doc's build plan diagram:
- **Phase 2** is "CVA6 with H-extension · Snapshot and fault CSRs · NPU queue, ternary MACs · Tier 1 model, if it wins".
- **Gate 2** is "Same suite passes on the board, no x86 anywhere; Tier 1 model beats rules".
- The "What already exists" row says CVA6 is an "open 64-bit RISC-V core that boots Linux on FPGA, with hardware virtualization".

## 2. What upstream CVA6 actually offers  [source]

| Fact | Evidence |
|---|---|
| H v1.0 is upstream, merged as "a starting point for the hypervisor integration" | PR #1938, merge `86e14086`, 2024-03-21 |
| On `main` @ `90790e9061b3` (2026-11-27), RVH=1 appears only in seven targets: `profile_rva23s64` and six `summit_*` | `config/target/*/rtl_cfg_pkg.sv`; `profile_rva23s64/rtl_cfg_pkg.sv:45` |
| None of those seven is an FPGA target: all have `FpgaEn=0`. The `summit_*` targets are labelled "do not build a product on them" | `config/README.md:50` |
| The only 64-bit FPGA Linux target has H **off** | `config/target/fpga_linux_cv64a6/rtl_cfg_pkg.sv:48`: `RVH: bit'(0)`. The FPGA tutorial and the regression's FPGA boot list only `fpga_linux_cv32a6` and `fpga_linux_cv64a6`, for Genesys 2 and Agilex 7 (`tutorials/fpga/README.md:15-16`; `flows/macros/full_regression.py:714-718`) |
| H is RV64-only (Sv39x4) | `Parameters_Configuration.rst:49-51` |
| Linux under a hypervisor on CVA6 on an FPGA exists only in forks | Sá et al., IEEE TVLSI 2023, arXiv:2302.02969v3 §IV: minho-pulp fork, Genesys 2, one core at 100 MHz, OpenSBI 1.0, Bao 0.1, Linux 5.17. CVA6-VMRT, CF '25, arXiv:2504.05718v1: PULP fork in Cheshire on Genesys II, Xvisor, Linux 6.1.64. OSYX/Infineon workshop 2026: CVA6 "SPMP-for-Hypervisor" fork with Bao, Zephyr and bare-metal guests, no Linux |
| Open H-extension issues that bear on Square 0 mechanisms (#3427, #3775, #3688, #3732). Under D24 these are **confirmed and open, not mitigated** | Details are kept in the project's private repository |
| CVA6's `medeleg` write mask omits causes 18 (software check) and 19 (hardware error), so hardware-error exceptions always land in M-mode | `core/csr_regfile.sv:1751-1767` @ `90790e9`, found by the verifier |
| CV-X-IF is unprivileged-only. CVA6 implements it without the memory or compressed interfaces, and only for stateless coprocessors | CORE-V-XIF v1.0.0 (`f08d951d`) `intro.rst:7`, `x_ext.rst:539`; CVA6 `CVX_Interface_Coprocessor.rst:179-192` |

**Reading** [reasoned]. "Build on CVA6 with H" is still a sound Phase 2 starting point. But Phase 2 begins with an **H-enabled FPGA bring-up from upstream**, which nobody has published, not with a board that already does what Gate 2 needs.

## 3. Proposed Gate 2 planning requirements

These are entry conditions for running the Gate 2 suite. They keep Gate 2's meaning and make it reachable and honest.

| # | Requirement | Why | Owner of the work (proposed) |
|---|---|---|---|
| G2-R1 | **Create and pin an H-enabled FPGA target from upstream `main`**: `fpga_linux_cv64a6` plus RVH=1 (Sv39x4) on the chosen board. Record synthesis fit, achieved frequency and the resource change against RVH=0. A vendor toolchain is acceptable for this experimental bring-up (D-prior-art-01); record its edition and version | No upstream FPGA target has H; the published H bitstreams are forks | wp1 (Phase 2), with exp-framework measuring |
| G2-R2 | **Bring-up criterion before the suite runs:** firmware, then Xvisor (D05), then the unmodified Linux guest, booting on that bitstream with the same guest configuration as Phase 1 where possible. Port Xvisor's platform description to the CVA6 SoC: interrupt controller, timer (Sstc or CLINT) and UART | Xvisor on CVA6 is shown only on the PULP fork (CVA6-VMRT). Xvisor's defconfig enables AIA (APLIC, IMSIC), which upstream CVA6's FPGA SoC may lack [reasoned; to check] | wp1 |
| G2-R3 | **Triage of H defects** before any ROLLBACK, isolation or attribution result counts. #3427, #3775 and #3688 each get a directed test in the Gate 2 suite, and each is recorded as confirmed-open, mitigated (with the mechanism) or fixed-and-verified. Add G-stage write-protect plus `HFENCE.GVMA` re-protect tests for copy-on-write; CVA6's `verif/tests/custom/hlvx_gstage/` is a starting point | ROLLBACK's copy-on-write depends on G-stage write protection and fences (#3775, #3688). Ring −1 isolation depends on #3427 | wp1, with exp-framework as independent verifier |
| G2-R4 | **State the trap-delegation configuration Gate 2 runs at**: `medeleg` and `hedeleg` values, recorded as part of the shipped configuration (D19). Either Square 0's firmware delegates causes 1, 2, 5 and 7 to HS, or the M-mode detour through OpenSBI is measured and accepted. The hardware-error path (cause 19, and NMIs) is M-mode-only on CVA6, so the firmware must forward it to the supervisor: that is where "machine checks" are handled on this core | Stock OpenSBI v1.7 and v1.9 keep causes 1, 2, 5, 7 in M-mode, and CVA6 can't delegate cause 19. Phase 1 has the same issue (see `architecture/coordination/prior-art.md`, Discoveries 1) | wp1; formal for the contract field |
| G2-R5 | **Place the Phase 2 units where the core allows.** Snapshot and fault-context state go in core-internal custom CSRs (a change to the CSR file) or in a memory-mapped device, not behind CV-X-IF. The NPU command queue is a memory-mapped device. CV-X-IF carries only stateless, unprivileged instructions, such as ternary MACs without architectural state | CV-X-IF is unprivileged and, in CVA6, stateless only | wp1 and formal |
| G2-R6 | **Define "same suite" across QEMU and CVA6.** Before Gate 2, record each fault class's behaviour on both: trap or not, which mode first, cause code. Differences become suite variants, not silent passes | Emulator-to-silicon differences (cause 19, delegation masks, TLB and fence behaviour) can make "passes" mean different things. This extends audit A10's per-ISA fault-class table to per-implementation | exp-framework |
| G2-R7 | **Name a fallback core if G2-R1 to R3 stall**, as a contingency only, without committing (D09: RISC-V without architectural commitment). Candidates with published H on FPGA: Rocket with H (Sá et al., arXiv:2103.14951, ZCU104), and the CVA6 forks above. Others to check: XiangShan (Mulan PSL v2 licence: counsel per the reuse map), Gauchola et al. (arXiv:2406.17796) | Upstream H maturity is the schedule risk | owner decision when needed |

## 4. What this asks of whom

- **Owner:** accept, change or reject G2-R1 to G2-R7 as Gate 2 entry conditions (D08 applies to any doc edit). Also pick the board when Phase 2 starts; Genesys 2 is the upstream and published reference.
- **wp1:** confirm whether G2-R4's delegation issue already shapes the Phase 1 fault-path port (it applies on QEMU today), and record what's already handled.
- **lead:** if accepted, carry G2-R1 to G2-R3 into the build-plan diagram's Phase 2 box as "H-enabled FPGA bring-up from main".

## 5. Proposed doc edits (tracked suggestions under D08)

- **What already exists, CVA6 row.** "Open 64-bit RISC-V core. The upstream FPGA reference (Genesys 2) boots Linux without H. H v1.0 is upstream (2024) but enabled only in simulation targets. Linux under a hypervisor on an FPGA has been shown only in research forks (Bao, 2023; Xvisor, 2025). Build on: Phase 2 core, after an H-enabled FPGA bring-up from main and triage of the open H defects."
- **Hardware → Core.** Add: "M-mode firmware sits beneath HS-mode and receives every trap first unless `medeleg` delegates it, so Square 0 owns or minimises that firmware. On CVA6, hardware-error exceptions can't be delegated and always reach M-mode."
- **Hardware → Modular interconnect.** "OpenHW Group's CORE-V-XIF defines this coprocessor interface for CVA6" becomes "CORE-V-XIF (v1.0.0) is a point-to-point, unprivileged coprocessor offload interface. CVA6 implements it for stateless coprocessors only. Privileged and stateful units (snapshot engine, fault context, NPU queue) need core CSRs or memory-mapped devices."
- **Build plan diagram, Phase 2 box.** Add "H-enabled FPGA bring-up from main" before "CVA6 with H-extension".
