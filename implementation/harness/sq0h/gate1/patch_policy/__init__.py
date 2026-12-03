"""Conformance harness for work package 1's single patch-policy library (audit A3).

What it is: exp-framework's independent test of `sq0_pp_check()` as wp1 ships it
(ws/wp1 `implementation/supervisor/core/patch_policy.c`, entry point and byte layouts
in `include/sq0_pp.h`). Proposal: architecture/proposals/
2026-11-30-exp-framework-gate1-harness-interface.md, section 5.

Modules:
  layout   request / policy / verdict byte layouts, written from the header text
  rv       this harness's own RV64GC length rule, classifier and encoder (no wp1 code)
  oracle   the header's accept/reject semantics as an executable model
  build    compiles wp1's sources (read only) into a scratch directory; provenance
  ffi      ctypes binding of the host shared object
  fuzz     seeded request/policy fuzzing and the stream driver runs (ASan, riscv64)

Fixed: the header text at the recorded commit is the specification; the reading of
"exactly one 2- or 4-byte instruction" is the ISA manual's length rule (DESIGN.md
section 4 and patch_policy.c's own comment point to it) and "no-op" means exactly
`addi x0,x0,0` (13 00 00 00) or `c.nop` (01 00) (DESIGN.md section 4, "the two no-ops").
Free: source and build directories (env SQ0_PP_SRC, SQ0_PP_BUILD_DIR), seeds, sample sizes.

Prototype limits: the library is exercised as a host x86-64 shared object (parity
level S1 relative to the hypervisor's object) and, through `pp_driver`, as a riscv64
object under qemu-riscv64 user mode (also S1: wp1's library flags, not Xvisor's). Nothing
here touches the hypervisor or the live `target_class` derivation.
"""
