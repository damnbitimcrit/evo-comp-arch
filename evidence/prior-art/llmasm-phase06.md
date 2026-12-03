# llm.asm Phase 06 and the new weights: licences, lineage, provenance, duplication watch

- **Workstream:** prior-art · **Date:** 2026-12-02 (all sources accessed that day)
- **Owner's request:** compatibility with our Tier 2, differences from Phase 04, reuse, licensing, and whether the weights could reduce our training needs (D02). Coordinated with wp1. Existing verification requirements are preserved.
- **Split agreed with wp1:**
  - **prior-art (this file):** licences, lineage, training-data provenance, the announcement's claims, the duplication watch, a reuse-map entry.
  - **wp1** (`evidence/reports/2026-12-02-wp1-llm-asm-phase06-assessment.md` on `ws/wp1`): Tier 2 interface fit, Phase 06 against Phase 04 in code and model, an empirical test through the unchanged patch verifier, the D02 training assessment, and effects on A1/A2/N1.
- **Evidence:** 33 ledger records, `NEW-LLMASM06-LIC-01..14` and `NEW-LLMASM06-DUP-01..19`. Raw output in `raw/llmasm-phase06-full.json`.
  - One adversarial re-check by an agent of the same model family, so independence is not established (D-ref-impl-01). It downgraded five "confirmed" verdicts where "not found" had been written as "doesn't exist".
  - The two research agents produced some overlapping records: LIC-02 = DUP-01, LIC-06 ≈ DUP-05, LIC-08 ≈ DUP-10, LIC-14 = DUP-11. Their verdicts are reconciled to the stricter one.
- **Not legal advice.** Licence conclusions are [reasoned]; the counsel flags are narrow.

## 1. Pins

| Artefact | Pin |
|---|---|
| llm.asm main | `346f1d104b8a3612391af4eaf4a1fb86052488a9` (2026-12-02 20:00 +0300). 108 commits since `677cd6c`; Phase 06 directory `06-zero-app-os` added by `02ac969` (2026-11-30) |
| Hugging Face weights | `alesha-pro/I-Deleted-Linux-ZeroApp-2B` @ `e3dd18c9f97bda59264b8b9010fb4e5d3d2e6ede` (2 commits, 2026-11-30 13:25 and 13:32 UTC) |
| Base model | `openbmb/MiniCPM5-2B` @ `42433e90dad95123ab87729fd7011e7110629556` |
| Announcement | X status 2127470598016409981 (2026-11-30 18:31 UTC), read through X's official oEmbed endpoint |

The large files carry LFS sha256 digests (e.g. `model.safetensors` `776d8119…c9be`). These are **unkeyed digests served by the same host**. They detect accidental corruption in transit; they don't authenticate the files against the host or anyone who controls the repository. No publisher signature is offered.

## 2. What Phase 06 is (as far as prior-art's scope needs; wp1 owns the technical comparison)

- A bare-metal x86-64 NASM operating system ("Zero-App Ephemeral OS", about 113 KB kernel, no Linux). A MiniCPM5-2B Q8_0 fine-tune runs **inside the Ring-0 kernel** and generates programs that run in a Ring-3 W^X sandbox.
- When a **generated program** faults (`#PF`, `#UD`, `#DE`), the trap handler gives the faulting source line and CR2 to the model, which emits a short line-level PATCH to the **program's source**; the program is re-assembled (`DUP-04`, partly).
- Faults in Ring 0 itself go to `.kernel_panic` (`sandbox.asm:456-459`).
- **No hypervisor, no rollback of system state, no eBPF tier, no hint channel.** Phase 04 and Phase 05 are byte-unchanged since `677cd6c`.
- The author's quality and speed figures are claims with no raw logs (`DUP-06`, `DUP-07`: unverifiable). The headline validation figure is the best of five checkpoints chosen on the same set.

## 3. Licences and provenance

| Artefact | Licence | Where stated | Fit with D17 (MIT) and GPL-2.0-only code | Open and owned (principle 9, D-wp1-28) |
|---|---|---|---|---|
| llm.asm source, Phase 06 included | **MIT**, unchanged since `86cca09` | `LICENSE`; no per-directory notices; Phase 06 has no SPDX or licence text, and no eBPF | Same licence | Source public |
| Fine-tuned weights | **Apache-2.0** per the model card, which says it inherits the base's licence. **The repository ships no LICENSE or NOTICE file** | Card front matter and card text | MIT code can load the weights as a separate data file. Counsel only if weights are embedded in a distributed GPL-2.0-only binary. Redistribution needs the Apache-2.0 text (§4(a)) and kept notices (§4(c)); §4(b) change notices only for files Square 0 modifies. The fine-tune author's missing licence text doesn't cut off rights to OpenBMB's parts, which Apache-2.0 §2 grants directly [reasoned] | **Partly.** The weights are public. The training data is not (next rows) |
| Base `openbmb/MiniCPM5-2B` | **Apache-2.0**, not the custom "MiniCPM Model License" earlier MiniCPM releases used (removed in `2ec3e1d`) | HF card and `LICENSE` | Compatible | Good for a third-party base: training data named and published as eight openbmb datasets. One is gated, and some carry layered upstream terms (e.g. CC BY-SA 4.0; one dataset forbids mirroring) |
| Fine-tune training data | **Unknown: not found** in llm.asm's history (any commit, no tags), the HF model repository, or the author's HF datasets, as of 2026-12-02 | Only local paths in `train/*.yaml` | — | **Fails principle 9 and audit C3's proposed rule.** Not found public, not regenerable from published scripts, and the validator's docstring says it was used for "DeepSeek API dataset generation" (`qemu_validator.py:6`). The generator itself is absent |
| OS image on HF (`zero-app-os.iso`, `.elf`) | Repository-wide Apache-2.0 tag. The ISO is built by `grub-mkrescue` (`mkiso.sh:63`), so it almost certainly contains GRUB 2 (GPL-3.0-or-later), which the tag doesn't reflect [reasoned; ISO not opened] | HF metadata | Don't redistribute it; build from the MIT source with a known GRUB if ever needed | The binaries predate the source commit by about five hours and don't match the current source |

**Phase 04's weights are still unpublished.** The new release is a different fine-tune for a different task, so audit A5 and C3 stand: confirmed, not mitigated (D24).

**Open questions, not blockers:**
- Whether CC BY-SA 4.0 terms on some of the base model's training data reach the weights through share-alike is unsettled [reasoned]. It goes to counsel only if Square 0 redistributes MiniCPM5-derived weights commercially and the owner wants certainty.
- The DeepSeek API terms (output rights assigned to the user, training use allowed) fit phase 04's generator, which calls `api.deepseek.com` directly. For phase 06 they apply only by inference, because its generator is absent.

## 4. Duplication watch (doc "Duplication watch"; ledger `PA-EXIST-15`, `D11`)

Each "none" below means **none found** in llm.asm main, the Phase 06 source, and PR and issue titles and bodies (62 PRs, 31 issues), as of 2026-12-02. Comments weren't readable, and the 741 forks aren't searchable.

| Question | Answer |
|---|---|
| RISC-V | llm.asm main is still x86-only; `CONTRIBUTING.md`'s port scope is unchanged. Its Ecosystem list now links `sidx04/llm.asm` (riscv branch, PR #85, merged 2026-12-02): an RV64GC Linux user-space port of the **phase 01** engine that **has begun**. At `8417e67` it has a syscall layer, constants and tests (7 files), no inference code yet. No RISC-V port of phases 04, 05 or 06 was found |
| ARM64 | `jpr5/llm.asm` and `sapotero/llm.asm-macos` port phase 01 only. `awdemos/llm-asm-aarch64` phase 06 (the arm64 EL2 kernel surgeon) remains the only non-x86 phase 04 derivative (`f1-gap-search.md`) |
| Rollback or checkpointing | None found. Every "checkpoint" hit is a model or training checkpoint |
| Combining phases 04 and 05 | Not done. The author went a third way, a single-model bare-metal OS. The doc's forecast stays its own reasoning and now has less support |
| Hypervisor or Ring −1 fault path | None in Phase 06 |
| Overlap with Square 0's plan | (a) WP1's "port the inference engine to scalar RISC-V, then RVV": sidx04's port could become an MIT reference, for a different engine (phase 01 NASM, Qwen3). (b) Phase 06 adds a pure-NASM x86 MiniCPM5-2B engine (`zapp_llm.asm`) as a second engine candidate, which is wp1's call. **The joint** (a RISC-V supervisor below the OS with rollback state, hardware-fault handling and a reserved NPU queue) is **not duplicated** in llm.asm or its Ecosystem list, relative to what was searched |
| Activity | 108 commits on main since `677cd6c` (43 merges, 18 author names; 35 PRs merged), most on 30 Nov and 2 Dec |

## 5. Reuse-map entry (technical fit left to wp1)

- **Component:** Tier 2 model reference, experimental and oracle-side only.
- **Decision:** don't admit to the trusted foundation. Principle 9 and D-wp1-28 aren't met: the training data isn't public and was partly generated through an external model API.
- **Other notes:**
  - It doesn't unblock audit A5, or the phase 04 baseline reproduction, which needs phase 04's own unpublished weights.
  - Its use in experiments is allowed (D-prior-art-01): load the weights as a separate Apache-2.0 data file, keep the licence text alongside, never redistribute the ISO.
  - Whether it reduces RISC-V Tier 2 training needs under D02 is wp1's empirical question. Lineage alone suggests a different task (source-level patching of model-generated x86 programs, not kernel fault triage) [reasoned].

## 6. Duplication watch re-run at `2a1ebaa` (2026-12-02, flagged by wp1)

wp1's checker found llm.asm main had moved to `2a1ebaa5405a` (2026-12-02 20:45 +0300): 62 commits after `346f1d1`, all by the author, adding `00-engine/` and `tests/` (252 files, +112,031 lines). Ledger `NEW-LLMASM-WATCH-01..10`; the raw file is `raw/ledger-llmasm-watch.json`. These records were made directly by this session from a clone. No second agent re-checked them.

| Question | Answer at `2a1ebaa` |
|---|---|
| What's new | `00-engine/`: a UEFI x86-64 OS that drives an NVIDIA Ampere GPU without Linux; hand-assembled SM86 SASS kernels; a CPU-side paged-KV scheduler with speculative-decoding verification; a SASS assembler and hazard auditor; an e1000 NIC with TCP/IPv4 and an OpenAI-style HTTP server. `tests/qa-v2/`: differential, fuzz and boot tests |
| RISC-V | **Still no port in main.** All 6 files that mention RISC-V concern the GPU's own RISC-V firmware core (GSP). The Ecosystem entry for sidx04's phase 01 port is unchanged (`-WATCH-02`) |
| Rollback or checkpointing | **None of machine state.** The new "rollback" is a speculative-decoding KV-cache transaction (stage, then commit or roll back) and a chat-history reset in the TUI. "Checkpoint" hits are video frames and model files (`-WATCH-03`) |
| Hypervisor, fault path, NPU | **None in 00-engine.** "Hypervisor" hits are a field the driver reports to NVIDIA's firmware. The only fault-related hit is a UEFI watchdog call. No NPU terms (`-WATCH-04`) |
| Phases 04, 05, 06; LICENSE; CONTRIBUTING.md; scope sentence | **Unchanged** (empty diff). Everything in §§1–5, and wp1's assessment at `346f1d1`, carries over (`-WATCH-05`) |
| Licences | Code still MIT. One new third-party licence: two bitmap font atlases derived from DejaVu Sans Mono 2.37 (Bitstream Vera licence; keep the notice, rename modified fonts, don't sell the fonts alone). No NVIDIA source, firmware or weights vendored (`-WATCH-06`) |
| The joint Square 0 claims | **Still not duplicated** in llm.asm main (verdict partly, as `DUP-17`). 00-engine is a third bare-metal x86 path, not a RISC-V supervisor (`-WATCH-10`) |

**Patterns worth noting** (patterns only; MIT; reuse-map row 27 and the row after it):
- **The GPU driver contract** (`00-engine/baremetal/hal/gpu_ops.inc`, `-WATCH-07`): eight function pointers, namely probe, init, alloc, DMA copy, submit, wait with timeout, launch setup and telemetry, plus per-target build manifests and a porting checklist. It's a compact reference for WP2's engine descriptor. Note what it lacks: it has no slot for fault reporting beyond init failure and a wait timeout, no reset or quiesce, and no accuracy or uncertainty description. Those are exactly the parts Square 0 adds.
- **The scheduler** (`00-engine/runtime/scheduler/`, `-WATCH-08`): a paged KV cache with copy-on-write and radix prefix sharing, in NASM. It's a possible reference if WP1's RISC-V engine port needs a KV allocator. Its "verification" means accepting draft tokens, so it doesn't overlap with Square 0's verifier despite the name.

**Don't cite as measured:** the headline "204–234 tok/s bare-metal RTX 3090, +44–46% vs llama.cpp CUDA" (`-WATCH-09`, unverifiable):
- The repository's own `baremetal/README.md`, from the same commit as the M3 driver, says "The physical GPU, its ROM, DMA engines and firmware processors were outside the test setup".
- The committed evidence covers only QEMU/OVMF boots.
- Nothing in Square 0 depends on the figure.
