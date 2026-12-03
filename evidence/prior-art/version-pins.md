# Version pins

- **Workstream:** prior-art · **Date:** 2026-11-30 (all sources accessed 2026-11-30)
- **Method:** git clones of the upstream repositories into a scratch directory; every statement below cites a commit and a `path:line` at that commit. No QEMU binary was available in this container, so nothing here was booted by this session; boot evidence is cited from wp1's measurement log.
- **Reproduce:** `evidence/prior-art/tools/pins.sh` re-derives every hash and line quoted here.

## 1. llama.cpp: the commit that defines TQ1_0's stored encoding (audit B2)  [source]

| Item | Value |
|---|---|
| Defining commit | `9bc6db28d011d47a5f318dc4aebbe7927fac4629`, 2024-09-05, author compilade, "ggml-quants : ternary packing for TriLMs and BitNet b1.58 (#8151)", the squash-merge of PR 8151 |
| Encoding line | `ggml/src/ggml-quants.c:3338 @ 9bc6db28`: `q = ((uint16_t)q * 256 + (243 - 1)) / 243;` with the comment `// ceiling division (243 == pow(3, 5))`. The same line appears at 3353 and 3370 (the 16-byte tail and the `qh` part) |
| Uniqueness | `git log -S'(243 - 1)' -- ggml/src/ggml-quants.c ggml-quants.c` returns only `9bc6db28`: no other commit in history added or removed that expression |
| Still current | HEAD `9a278b02b83d476d7c9758c8c91e32392f896e66` (2026-11-30 02:31 +01:00): the body of `quantize_row_tq1_0_ref` (`ggml/src/ggml-quants.c:2332-2397`) is identical to `9bc6db28` apart from `restrict` → `GGML_RESTRICT`; the encoding line is now at 2359, 2374 and 2391. Re-checked at the later HEAD `2f94007cc16c6f9ae07909949c0061aafe77e0d0` (2026-11-30 07:08 +01:00): still identical, same lines |
| Block layout | `ggml/src/ggml-common.h:275-280 @ 9a278b02`: "1.6875 bpw"; `qs[(QK_K - 4*QK_K/64)/5]` = 48 bytes, "5 elements per byte (3^5 = 243 < 256)"; `qh[QK_K/64]` = 4 bytes, "4 elements per byte"; one `ggml_half d`. 54 bytes per 256 weights |

What the encoding is, read from `quantize_row_tq1_0_ref` and `dequantize_row_tq1_0` at `9a278b02`:
- Each weight maps to a trit `xi = lroundf(x * id) + 1`, so stored trit = weight + 1 and weight = trit − 1. The doc's "stored as trit − 1" means this mapping.
- `d` is the block's absolute maximum (`amax`), not a learned scale.
- Five trits form a base-3 value v ∈ 0–242, first trit most significant. The trits in one byte are **not** five consecutive weights: byte `m` takes weights `m, m+32, m+64, m+96, m+128` (stride 32; stride 16 in the tail).
- The stored byte is `ceil(v · 256 / 243)`, which spreads the 243 values over 0–255. Decoding multiplies by 3^n modulo 256 and takes `(q · 3) >> 8`, with no division.
- The `qh` bytes hold 4 trits, shifted up one trit position (`q *= 3`) before the same scaling.

**Consequence.** This confirms audit B2: TQ1_0 bytes take values in 243–255, so the doc's control codes can't ride in TQ1_0 bytes, and "Reuse; only the control codes are new" is refuted (ledger `PA-EXIST-05`).

## 2. CVA6: status of the H-extension in the default branch

Pinned by the F10 research agent and re-checked by a second agent (same model family and tools: independence not established, D-ref-impl-01) (ledger `F10`, `PA-EXIST-08`). Raw output is in `raw/ledger-priority.json`. Gate 2 consequences are in `architecture/proposals/2026-11-30-prior-art-gate2-cva6-h.md`.

| Item | Value |
|---|---|
| Default branch | `main` (since `742dc82a`, 2026-10-23; `master` is now read-only). HEAD `90790e9061b359875a286ff2d7198b08e5f61819`, 2026-11-27 |
| H upstreamed | PR #1938, merge `86e1408666eb62b5380f31edfb4354d887a81087`, 2024-03-21 ("a starting point for the hypervisor integration"). Contained in v5.1.0, v5.2.0, v5.3.0 and cv32a60x-v6.0.0 |
| H-enabled targets on `main` | `profile_rva23s64` and six `summit_*`, added by `3f3e52cb` (merged 2026-10-14). **All have `FpgaEn=0`**; `summit_*` carry "do not build a product on them" (`config/README.md:50`) |
| FPGA Linux target | `fpga_linux_cv64a6`: `RVH: bit'(0)` (`config/target/fpga_linux_cv64a6/rtl_cfg_pkg.sv:48`), for Genesys 2 and Agilex 7 |
| Status | **Upstream, simulation-only.** No FPGA target has H. Linux under a hypervisor on an FPGA is shown only in forks (minho-pulp: TVLSI 2023, Bao; PULP/Cheshire: CVA6-VMRT 2025, Xvisor). About 47 open keyword-matched issues, about 28 H-specific; #3427, #3775 and #3688 are confirmed open (D24) |
| Trap delegation | The `medeleg` write mask omits causes 18 and 19 (`core/csr_regfile.sv:1751-1767`). `hedeleg[18,19]` were made writable by `40e2efcb` (2026-11-16); issue #3732 is still open |

## 3. Xvisor and Bao: RISC-V H on QEMU 8.2, and which QEMU versions they need  [source; Xvisor boot measured by wp1]

### QEMU 8.2 itself

- **H is on by default** for QEMU 8.2's generic RISC-V CPUs under TCG: `target/riscv/tcg/tcg-cpu.c:790 @ v8.2.0` has `MISA_CFG(RVH, true)`. H also requires privileged spec ≥ 1.12 (`tcg-cpu.c:145`).
- **8.2 accepts `priv_spec` values `v1.10.0`, `v1.11.0` and `v1.12.0` only.** Anything else is rejected with "Unsupported privilege spec version" (`target/riscv/tcg/tcg-cpu.c:178-194 @ v8.2.0`). `v1.13.0` first appears in `target/riscv/cpu.h:99 @ v9.1.0`.
- The lead session measured QEMU 8.2.2 reporting `rv64imafdch` under OpenSBI 1.7 (`M-lead-0003`).

### Xvisor

| Item | Value |
|---|---|
| HEAD | `ddbfcd6aee19ba3e2687f18f1d246744edad3495`, 2026-10-01 |
| Latest release | `v0.3.2`, 2023-01-01 (`0ff13149`); 59 commits since |
| QEMU needed | `docs/riscv/riscv64-qemu.txt:8 @ ddbfcd6a`: "QEMU virt machine (v8 or higher)". Commit `9cd344d0` (2023-10-28, Anup Patel) raised it from "v5.1 or higher" and dropped `-cpu rv64,x-h=true`, because "The H-extension is always enabled by default for latest QEMU". The `v0.3.2` release's copy of that file still says v5.1 with `x-h=true` |
| On 8.2 | **Works, measured by wp1.** Unmodified Linux 6.12.119 under Xvisor `ddbfcd6` on QEMU 8.2.2 TCG with `-cpu rv64,h=true`: 20 of 20 boots reached the guest shell (`M-wp1-0022`), and 16 of 16 in an independent re-run (`M-wp1-0037`). Details in `implementation/supervisor/bringup/README.md` |

### Bao

| Item | Value |
|---|---|
| Hypervisor HEAD | `bao-project/bao-hypervisor` `30ee0a023aba8a61baa7a9cd5393ca261b785ae4`, 2026-11-28 |
| Latest release | `v2.0.0` = `0af4a1ab`, 2026-03-04 |
| Platform claim | `README.md` "RISC-V RV64: [x] QEMU virt" (also SpacemiT K3 and Milk-V Megrez boards); README line 22: "IO is pass-through only" |
| Demos HEAD | `bao-project/bao-demos` `f4d55d8044e1e17e6e54261e1da7db7e18d34725`, 2026-05-20 |
| QEMU needed | `platforms/qemu-riscv64-virt/README.md:11`: use "version 7.2.0 or higher" if QEMU is already installed. The build-from-source path and `platforms/qemu.mk` pin `v10.0.2` (commit `fea47fa`, committed 2026-03-04) |
| Run line | `platforms/qemu-riscv64-virt/make.mk:16 @ f4d55d80`: `-cpu rv$(RISCV_XLEN),priv_spec=v1.13.0,sstc=true`. The `priv_spec=v1.13.0,sstc=true` options arrived in commit `a9d2b0b` (authored 2025-07-19) |
| On 8.2 | **Not supported as written.** QEMU 8.2 rejects `priv_spec=v1.13.0` (see above), so the demo's run line fails there. Sstc is on by default in 8.2 (`target/riscv/cpu.c @ v8.2.0`: `MULTI_EXT_CFG_BOOL("sstc", ext_sstc, true)`). Whether Bao boots on 8.2 with the `priv_spec` option removed is **untested** [unverified]. The demos also build OpenSBI from Bao's fork, branch `bao/demo-next` |
| Sstc | Bao checks `henvcfg.STCE` when configured for Sstc and stops if it's missing (`src/arch/riscv/vmm.c:35-47 @ 30ee0a02`) |

**Reading.** Xvisor needs QEMU ≥ 8 and is measured working on 8.2.2. Bao's own docs say ≥ 7.2.0, but its current demo needs a QEMU that accepts privileged spec 1.13, which means ≥ 9.1. Its pinned and tested QEMU is 10.0.2. That supports D05 (Xvisor) for the current QEMU 8.2.2 host. Bao's "IO is pass-through only" (audit C6) remains the decisive reason.

## 4. QEMU's RISC-V IOMMU: not in 8.2  [source]

| Release | `hw/riscv/` IOMMU files |
|---|---|
| v8.2.0, v8.2.2, v9.0.0, v9.1.0 | none |
| v9.2.0 | `riscv-iommu.c`, `riscv-iommu-pci.c`, `riscv-iommu.h`, `riscv-iommu-bits.h` |
| v10.0.0 | also `riscv-iommu-sys.c`, `riscv-iommu-hpm.c` |

- First added by `0c54acb8243dfc51a021d108ffef794c89c84f72` (2024-10-31), "hw/riscv: add RISC-V IOMMU base emulation"; `git describe --contains` gives `v9.2.0-rc0~28^2~12`; first release `v9.2.0`.
- The platform device came in `5b128435dcf1e6545b544e3e402470ecf5b45ac7` (2024-12-20), "hw/riscv: add riscv-iommu-sys platform device"; the virt machine wires it (`hw/riscv/virt.c:904 @ v10.0.0`).
- `docs/specs/riscv-iommu.rst @ v10.0.0` documents `-device riscv-iommu-pci` on `virt`.
- QEMU HEAD is `9cda597a1a3903d090e8e55e23f5b8a859da88ab` (2026-11-29).

**Consequence for the audit (C5).** An IOMMU-mediated DMA path can't be prototyped on the current QEMU 8.2.2 host. It needs QEMU ≥ 9.2 for the PCI device, or ≥ 10.0 for the platform device. This is a prototype limit, not an architectural one.
