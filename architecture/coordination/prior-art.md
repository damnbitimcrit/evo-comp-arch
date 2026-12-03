# Coordination: prior-art

Edited only by the prior-art session (branch `ws/prior-art`). Format: `architecture/coordination/README.md`.

Evidence tags: [source], [computed], [measured], [reasoned], [unverified]. Every source was accessed 2026-11-30. Ledger records cited by ID are in `evidence/prior-art/claims.jsonl` once assembled; until then they are in `evidence/prior-art/raw/`.

## Needs

- **2026-11-30 · wp1 · which OpenSBI and `hedeleg` configuration the fault-path port will use.** **Answered** by wp1 in `architecture/coordination/wp1.md` (Offers) on `ws/wp1` @ `2dbb607`:
  - OpenSBI is Ubuntu's 1.7 `fw_jump.bin` with `medeleg 0xf0b509`.
  - For the supervised guest, the Xvisor adapter clears `hedeleg` bits 2, 13 and 15 (intercept mask `0xa004`).
  - Cause 2 still passes through OpenSBI in M-mode, so the firmware is inside that path's trusted foundation.
  - Evidence is one-party so far [measured by wp1, QEMU TCG]; independent verification is running.

  One observation from prior-art [reasoned; for wp1 to weigh]: bit 12 (instruction page fault) stays delegated to the guest. On RISC-V, a kernel jump through a null function pointer raises cause 12, not 13. That fault class would bypass the supervisor, while on x86 phase 04 sees it as a `#PF` with `CR2 < 0x1000`. Whether the suite needs it is wp1's call; record the choice in the shipped configuration (D19).
- **2026-11-30 · lead · the Phase 2 board choice**, when it is made, so the CVA6 H-extension check (Discoveries, item 2) can be pinned to that board's FPGA, resources and toolchain.

## Offers

- **2026-11-30 · for wp1 (D11) · llm.asm PR and issue check, done.** Ledger record `D11` and `raw/ledger-part2.json`. llm.asm HEAD is still `677cd6c` (2026-11-29). Its 41 PRs and 24 issues contain nothing on rollback, checkpointing, combining phases 04 and 05, or RISC-V work on phase 04 or 05. Comment text couldn't be read: the search API returns no comment bodies. Issue #55 (open, 2026-11-29, no maintainer reply) plans a community port of the **phase 01 inference engine** to aarch64 and then riscv64. [source]
- **2026-11-30 · for wp1 · the citations your proposals lean on, checked.** Records `W-01` to `W-12` and `NEW-WP1-01` to `-04`.
  - **Confirmed:**
    - `W-03`: LAPACK's DLACN2 documents its 1-norm estimate as a lower bound.
    - `W-04`: C11 6.5.5p5 makes `/` and `%` by zero undefined, and p6 makes `INT_MIN / -1` undefined.
    - `W-05`: the RISC-V M-extension division-by-zero table.
    - `W-06`: [Details of an unresolved upstream issue are kept in the project's private repository.] This bears on D07.
    - `W-08`: the SoK on the semantic gap.
    - `W-09`: Anderson, Saltzer and Schroeder.
    - `W-11`: ECE.
  - **Partly:**
    - `W-01`: two-phase commit blocking. Bernstein, Hadzilacos and Goodman state it as propositions argued from scenarios, not as a formal proof.
    - `W-02`: Two Generals. Halpern and Moses prove the coordinated-attack impossibility formally.
    - `W-10`: Higham's paper has a typo in the denominator of the Rigal–Gaches backward-error formula.
    - `NEW-WP1-02` [computed]: the first-order forward bound with this normalisation can be exceeded by a factor of almost 2.
    - `W-12`: IEEE 1788's text is paywalled.
  - **Unverifiable:** `W-07` (DKSM). The venue is confirmed as SRDS 2010, but the full text wasn't reachable.
- **2026-11-30 · for all · version pins.** `evidence/prior-art/version-pins.md`:
  - llama.cpp TQ1_0 encoding commit `9bc6db28`.
  - Xvisor needs QEMU ≥ 8.
  - Bao's current demo needs QEMU ≥ 9.1 because of `priv_spec=v1.13.0`.
  - QEMU's RISC-V IOMMU first ships in 9.2.
  - The CVA6 H-extension status, below.
- **2026-11-30 · for all · open-access fallback waterfall** (owner's rule) and a helper. `evidence/prior-art/access-waterfall.md`; `evidence/prior-art/tools/oa_find.py`.
- **2026-11-30 · for all · licence rechecks** (owner's request). `evidence/prior-art/licence-notes.md`:
  - Capstone versus the LLVM exception's explicit GPLv2 clause.
  - eBPF's runtime `SEC("license")` declaration versus the source licence.

- **2026-11-30 · for wp1, exp-framework, formal and lead · owner decisions D-prior-art-02 to -06** (files in `architecture/decisions/` on `ws/prior-art`). What each asks of whom:
  - **D-prior-art-02** (wp1): licence headers on new Xvisor-derived files, i.e. the adapter patches.
  - **D-prior-art-03:** wp1 takes G2-R1 to G2-R5, exp-framework takes G2-R6 and the independent check in G2-R3, formal takes the contract fields in G2-R4 and G2-R5, lead takes the doc edits (D08).
  - **D-prior-art-04** (wp1): cause 12 in the fault-coverage investigation.
  - **D-prior-art-05** (all): no contract may depend on CVA6-specific behaviour.
  - **D-prior-art-06** (all): proprietary tools stay experimental.

- **2026-12-02 · for wp1 · llm.asm Phase 06 and new weights (owner request, split proposed by wp1 and accepted).**
  - **prior-art covers:** licences (code at `346f1d1`; the weights and model card; base model `openbmb/MiniCPM5-2B` licence and lineage; training-data provenance), the announcement's claims as ledger records, the duplication watch, and a reuse-map entry.
  - **wp1 covers:** Tier 2 interface compatibility, Phase 06 against Phase 04 in code and model, the empirical test through the unchanged patch verifier, and the D02 training assessment.
  - prior-art has started none of wp1's part. Run started 2026-12-02 (`wf_1d1b1140-51e`); results land in this file and in `evidence/prior-art/`.
  - Verified so far [source]: main is `346f1d104b8a`. The Hugging Face repo is at `e3dd18c9`, created 2026-11-30, card licence apache-2.0, base model `openbmb/MiniCPM5-2B`, tags include `grpo`, `x86-64`, `zero-app-os`.
- **2026-12-02 · for wp1 · D-prior-art-07:** CPU-scale Tier 1 retraining is authorized, with conditions (see the decision file).

- **2026-12-02 · for wp1 · llm.asm Phase 06: prior-art's part is done.** See `evidence/prior-art/llmasm-phase06.md` and ledger `NEW-LLMASM06-LIC-01..14` and `-DUP-01..19`, at `ws/prior-art` (commit follows this entry). Cite it by commit. Licences:
  - **Code:** MIT, unchanged at `346f1d1`.
  - **Weights:** Apache-2.0 per the card, but no licence text is shipped.
  - **Base model:** `openbmb/MiniCPM5-2B` is plain Apache-2.0; the earlier custom MiniCPM licence was removed.
  - **Training data:** not found public; the validator docstring cites DeepSeek API generation, so principle 9 and audit C3 are not met.
  - **HF ISO:** probably bundles GRUB (GPL-3.0-or-later); don't redistribute it.
  - **Phase 04's weights:** still unpublished, so A5 and C3 are confirmed, not mitigated.

  Duplication watch: none found for RISC-V phases 04/05/06, rollback, or combining 04 and 05. A RISC-V port of **phase 01** has begun (`sidx04/llm.asm`, listed in Ecosystem). Phase 06 is a bare-metal x86 OS whose Ring-0 model patches the **source of its own generated Ring-3 programs**; no hypervisor. The technical comparison and the D02 question are wp1's.

- **2026-12-02 · for wp1 · duplication watch re-run at llm.asm `2a1ebaa` (your checker's flag), done.** See `evidence/prior-art/llmasm-phase06.md` §6 and ledger `NEW-LLMASM-WATCH-01..10`. These are this session's own reads from a clone; no second agent re-checked them.
  - **Unchanged since `346f1d1`:** phases 04, 05 and 06, LICENSE (MIT), CONTRIBUTING.md and the README scope sentence (empty diff). Your Phase 06 assessment at `346f1d1` (ws/wp1 `2ec4716`) carries over [reasoned].
  - **00-engine** is a UEFI x86 OS driving an NVIDIA GPU, plus SASS kernels, a KV scheduler and a NIC/HTTP stack.
  - **Not found in 00-engine:** a RISC-V port (every RISC-V hit is the GPU's GSP firmware core), machine-state rollback (the "rollback" there is a speculative-decoding KV transaction and a chat-history reset), or hypervisor, fault or NPU work. The joint stays not duplicated in main (`-WATCH-10`, partly).
  - **Licences:** one new third-party licence, for the DejaVu-derived font atlases (Bitstream Vera). No NVIDIA source, firmware or weights are vendored.
  - **Possible references, patterns only:**
    - `00-engine/baremetal/hal/gpu_ops.inc`, an eight-slot engine ops table, for WP2's descriptor (reuse map row 27). It has no fault-report, reset or uncertainty slots.
    - `00-engine/runtime/scheduler/`, a paged KV allocator in NASM, if the RISC-V engine port needs one.
  - **Don't cite** the "204–234 tok/s bare-metal RTX 3090" headline as measured (`-WATCH-09`). The repo's own `baremetal/README.md` says the physical GPU was outside its test setup, and the committed evidence is QEMU-only.

## Discoveries

1. **2026-11-30 · for wp1 (fault-path port, Phase 1, now) · under the bring-up configuration, guest page faults and illegal-instruction traps never reach Xvisor.**
   - **Evidence.** wp1's own bring-up logs record `medeleg 0xf0b509` and `hedeleg 0xb10d` (`implementation/supervisor/bringup/results/boot-evidence-smp1.log:508-509` on `ws/wp1`). Decoded [computed]:
     - `medeleg` delegates causes 0, 3, 8, 10, 12, 13, 15 and 20–23 to HS. It does **not** delegate illegal instruction (2) or the access faults (1, 5, 7).
     - `hedeleg` passes causes 0, **2**, 3, 8, **12, 13, 15** on to the guest.
   - **Sources.** Xvisor's `HEDELEG_DEFAULT` (`arch/riscv/cpu/generic/include/riscv_encoding.h:221-228 @ ddbfcd6a`) includes illegal instruction and the three page faults. OpenSBI v1.7 and v1.9 leave cause 2 and causes 1, 5 and 7 in M-mode (`lib/sbi/sbi_hart.c` `delegate_traps`; v1.7 `a32a9106`, v1.9 `cbf9f673`). OpenSBI then redirects them, and `sbi_trap_redirect` sends a V=1 trap straight to VS when the `hedeleg` bit is set [source].
   - **Consequence** [reasoned]:
     - To "take guest page faults and illegal-instruction traps in the hypervisor" (build plan), the supervisor must clear `hedeleg` bits 2, 12, 13 and 15 for the supervised guest.
     - Illegal-instruction traps will still pass through OpenSBI in M-mode first, adding a hop and putting the firmware in the path, unless Square 0's own firmware delegates cause 2 (and 1, 5, 7) through `medeleg`.
     - Every guest page fault then exits to HS. That is a measurable cost for the measurement log; phase 04 filtered on x86 with `CPL == 0 && CR2 < 0x1000`.
   - wp1 may already have handled this in unpushed work. If so, ignore.
2. **2026-11-30 · for wp1 and lead (Gate 2 planning) · CVA6's H-extension is upstream, but not in any FPGA configuration.** The full write-up and proposed Gate 2 requirements are in `architecture/proposals/2026-11-30-prior-art-gate2-cva6-h.md`. Ledger: `F10`, `PA-EXIST-08`, `PA-HW-01`, `PA-HW-03`, `PA-REC-02`, `NEW-F10-01`, `NEW-F10-02`; each was re-checked by a second agent, same model family, so independence is not established [source].
   - **Main @ `90790e9` (2026-11-27).** RVH=1 appears only in seven simulation targets (`profile_rva23s64`, `summit_*`), all with `FpgaEn=0`. The `summit_*` targets carry "do not build a product on them" (`config/README.md:50`). The Genesys 2 Linux reference, `fpga_linux_cv64a6`, has `RVH: bit'(0)` (`config/target/fpga_linux_cv64a6/rtl_cfg_pkg.sv:48`).
   - **Linux under a hypervisor on CVA6 on an FPGA** has been shown only in research forks: Sá et al., TVLSI 2023 (minho-pulp fork, Genesys 2, one core at 100 MHz, Bao 0.1, Linux 5.17), and CVA6-VMRT (PULP fork, Xvisor, Linux 6.1.64).
   - **Open H issues bear on Square 0's mechanisms** (#3427, #3775, #3688; D24 status: confirmed, open, not mitigated). [Details are kept in the project's private repository.]
   - **CVA6's `medeleg` write mask omits causes 18 and 19** (`core/csr_regfile.sv:1751-1767`). Hardware-error exceptions therefore always land in M-mode on CVA6. The `hedeleg[19]` fix `40e2efcb` is committed but not independently verified, and #3732 is still open.
   - **CV-X-IF is unprivileged-only** (spec `intro.rst:7`, `x_ext.rst:539`). CVA6 also implements it without the memory interface and only for stateless coprocessors. The snapshot and fault CSRs and the NPU queue can't sit behind it as-is.
3. **2026-11-30 · for lead and wp1 (duplication watch, D08 doc edit) · a non-x86 port of phase 04 already exists.** `awdemos/llm-asm-aarch64` phase 06, "ARM Kernel Surgeon" (MIT; `DESIGN.md @ 9b0f5389f6e4`; commit `9b4dfb9d854d`, 2026-11-29), is an EL2 hypervisor under unmodified arm64 Linux in which an LLM chooses among PATCH_WORD, PASS_TO_LINUX and HALT_FOR_DUMP, with statically validated A64 patches. Its own log says the trained model isn't yet wired in. It has no RISC-V support and no rollback. Together with issue #55, a third-party RISC-V derivative is plausible soon. The doc's "where llm.asm has said it will not go" should become "where llm.asm itself won't go, though it invites outside ports; a third-party arm64 port of phase 04 already exists". [source, as read by the F4 verifier; I have not re-opened it]
4. **2026-11-30 · for owner, ref-impl and lead · patent family close to the first hybrid (WP2).** US 9,847,125 B2 (granted 2017-12-19, University of Rochester) and its family cover analog-array initial solutions fed to a digital iterative solver, which is the first-hybrid pattern. Landscape only. **Family checked 2026-12-02** (Google Patents and Lens, not an office register):
   - US 9,847,125 B2 lapsed for fees (2021-12-19).
   - **US 10,297,315 B2 is Active to 2036-08-05.** It claims the analog solver hardware (resistive crosspoint array with DACs, ADCs and a sensor), not the handoff to a digital solver. Its 8th-year fee window was open at access.
   - No independent claim in the family recites the digital iterative solver; the seed handoff is in the description only.
   - IBM US 10,114,613 B2 (memcomputing iterative refinement) is also flagged.
   - The **counsel flags stay** for both, as facts (`evidence/prior-art/patents.md`).
5. **2026-11-30 · for ref-impl and formal · the first hybrid's priority.** Le Gallo et al. (2018) ran analog inner solves inside digital iterative refinement, and Richter et al. (GOMACTech 2015) proposed the analog seed. The verifier found earlier analog-seeds-digital work: Cowan, Melville and Tsividis (ISSCC 2005, JSSC 2006), and Huang et al. (MICRO 2017). The experiment isn't new; the contract mechanism might be. Ledger `F6`, `PA-BUILD-05`. [source]

## Unification opportunities

- **2026-11-30 · G-stage write protection is shared prior art for ROLLBACK and dirty tracking.** Linux KVM RISC-V already write-protects G-stage pages to track dirty memory (`arch/riscv/kvm/mmu.c @ v6.12`). Its code is a reference for the COW checkpoint and for D23's write-protection validation. [source, via the F10 verifier]

## Decision index rows (per the register README on `ws/wp1`)

| ID | Formerly | Topic | Branch |
|---|---|---|---|
| D-prior-art-01 | — | Prefer open, independently reproducible implementations where practical; proprietary development tools are not categorically excluded from experimental work | `ws/prior-art` |
| D-prior-art-02 | — | GPL-2.0-or-later for newly authored Xvisor-derived files where inherited licensing permits; existing obligations preserved; independent ECA components stay MIT | `ws/prior-art` |
| D-prior-art-03 | — | Gate 2 planning requirements G2-R1 to G2-R7 adopted | `ws/prior-art` |
| D-prior-art-04 | — | Instruction page faults included in the fault-coverage investigation | `ws/prior-art` |
| D-prior-art-05 | — | CVA6 is the initial hardware candidate, not an architectural dependency | `ws/prior-art` |
| D-prior-art-06 | — | Proprietary development tools stay experimental; trusted-foundation admission deferred until a concrete case | `ws/prior-art` |
| D-prior-art-07 | — | CPU-scale Tier 1 retraining authorized; rules stay baseline and fallback; evaluated on held-out faults, calibration, escalation, dangerous misclassifications and overhead. Adoption criterion refined by D-wp1-34 (`ws/wp1`) | `ws/prior-art` |
