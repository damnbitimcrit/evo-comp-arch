# D-exp-framework-02: QEMU debugger-based fault injection is accepted for Gate 1

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** exp-framework
- **Background:** Gate 1 harness proposal, question Q2; D04(c); audit H3

## Decision

For Gate 1, faults may be injected through QEMU's gdbstub. The shared-emulator dependency and the limits of the independence it gives must be documented explicitly.

## Owner's words

"Accept QEMU debugger-based fault injection for Gate 1, explicitly documenting the shared-emulator dependency and limits of independence."

## Consequences

- **exp-framework:** every Gate 1 report carries a section "Independence of the injector". Following D-ref-impl-01, independence is derived, not declared. The section states:
  - the fault model;
  - what injector and system under test share: the QEMU binary and version, the TCG translator, device models, the host;
  - which fault classes that sharing can hide, for example a QEMU defect that corrupts both the injection and the hypervisor's view of it, or a fault in a device QEMU emulates;
  - which classes it cannot hide: hypervisor logic errors, and guest-visible state the injector reads back itself.
- **Phase 2:** a hardware debug-module or JTAG injector removes the shared emulator. Until then, the dependency is a prototype limit.
