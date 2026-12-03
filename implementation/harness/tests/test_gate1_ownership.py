"""Ownership classification of injected faults (owner decision D-exp-framework-05).

Changed for review gate1-injector (G1b, G8, G11, G13). Three expectations of the
previous version of this file encoded the defects the review found and were
corrected, not weakened:
- "HS -> hypervisor" for a live GPR without a pc: false at trap entry and exit
  (G1b). Without the trap-path map the owner is undetermined: `unclassified`.
- "S -> hypervisor" and "M -> firmware" without context: no S-without-H context
  exists here; an M stop after a lower context started may hold its registers.
- "vsepc at a VS stop -> guest": through QEMU 8.2.2's gdbstub the vs* names at
  V=1 reach a stale shadow that the next V switch overwrites (measured for
  vstvec/vsscratch in test_gate1_proto.py::test_csr_names_reach_different_state_at_v1).
"""
import os
import shutil

import pytest

from sq0h.gate1 import ownership as O

HAVE_CC = shutil.which("riscv64-linux-gnu-gcc") is not None
needs_cc = pytest.mark.skipif(not HAVE_CC, reason="riscv64-linux-gnu-gcc absent")


# ----------------------------------------------------------------------------
# R1a / R1b without a trap-path map
# ----------------------------------------------------------------------------

@pytest.mark.parametrize("mode,owner", [("VS", O.GUEST), ("VU", O.GUEST), ("HS", O.HYPERVISOR), ("M", O.FIRMWARE)])
def test_pc_follows_the_executing_context(mode, owner):
    # R1a: a trap moves the interrupted pc into xepc atomically
    assert O.classify_register("pc", mode).owner == owner


@pytest.mark.parametrize("mode", ["VS", "VU"])
def test_live_gpr_in_guest_mode_is_the_guests(mode):
    for r in ("a0", "x5", "sp", "fp"):
        assert O.classify_register(r, mode).owner == O.GUEST


def test_hs_gpr_without_trap_path_is_unclassified_not_guessed():
    # G1b: R1 used to say "hypervisor" here, which is false inside the trap windows
    for r in ("a3", "x13", "ra", "sp"):
        o = O.classify_register(r, "HS")
        assert o.owner == O.UNCLASSIFIED and "trap-path" in o.basis
    o = O.classify_register("a3", "HS", O.RegisterContext(pc=0x80200050, v=0, trap_paths=[]))
    assert o.owner == O.UNCLASSIFIED


def test_m_mode_gpr_is_firmware_only_before_any_lower_context():
    boot = O.RegisterContext(pc=0x80001000, v=0, lower_context_started=False)
    later = O.RegisterContext(pc=0x80001000, v=0, lower_context_started=True)
    assert O.classify_register("a0", "M", boot).owner == O.FIRMWARE
    assert O.classify_register("a0", "M", later).owner == O.UNCLASSIFIED
    assert O.classify_register("a0", "M").owner == O.UNCLASSIFIED


@pytest.mark.parametrize("mode", ["S", "U", "S?", "U?", "reserved"])
def test_contexts_absent_from_this_architecture_are_unclassified(mode):
    assert O.classify_register("a0", mode).owner == O.UNCLASSIFIED
    assert O.classify_register("x0", "VS").owner == O.UNCLASSIFIED            # hard-wired zero: no state


# ----------------------------------------------------------------------------
# R2: CSRs by what the gdbstub name reaches at the stop's V (G13)
# ----------------------------------------------------------------------------

def test_guest_csr_is_guest_owned_while_the_hypervisor_runs():
    # D-05 item 2: at V=0 the vs* CSRs hold the guest's VS state
    for mode in ("HS", "M"):
        o = O.classify_register("vsepc", mode)
        assert o.owner == O.GUEST and o.line == "gate1-recovery"


def test_vs_names_at_v1_reach_a_dead_shadow():
    for n in ("vstvec", "vsscratch", "vsepc"):
        o = O.classify_register(n, "VS")
        assert o.owner == O.UNCLASSIFIED and "shadow" in o.basis


def test_s_names_at_v1_reach_the_guests_csr():
    # G13: at a VS stop the gdbstub's stvec is the guest's vstvec [measured]
    for n in ("stvec", "sscratch", "sepc", "satp"):
        assert O.classify_register(n, "VS").owner == O.GUEST
    assert "[measured]" in O.classify_register("stvec", "VS").basis
    assert "[reasoned" in O.classify_register("sepc", "VS").basis


def test_s_names_at_v0():
    assert O.classify_register("stvec", "HS").owner == O.HYPERVISOR
    assert O.classify_register("sscratch", "HS").owner == O.HYPERVISOR
    o = O.classify_register("sepc", "HS")                       # the guest's resume pc held in an HS CSR
    assert o.owner == O.SHARED and o.line == "hypervisor-resilience" and "open owner question" in o.basis
    assert O.classify_register("sstatus", "VS").owner == O.UNCLASSIFIED   # composite view, not verified


def test_shared_registers_are_explicit_and_justified():
    for n in ("hgatp", "htimedelta", "priv"):
        o = O.classify_register(n, "HS")
        assert o.owner == O.SHARED and o.line == "hypervisor-resilience" and len(o.basis) > 40


def test_unknown_register_is_unclassified_not_guessed():
    assert O.classify_register("custom_csr_0x7c0", "HS").owner == O.UNCLASSIFIED
    assert O.classify_register("mstatus", "VS").owner == O.FIRMWARE


# ----------------------------------------------------------------------------
# The trap-path decoder (R1b)
# ----------------------------------------------------------------------------

# Encodings and their disassembly, from riscv64-linux-gnu-objdump -d of the
# prototype ELF [measured 2026-12-02].
OBJDUMP = [
    (0x14011173, ("csrrw", {"rd": 2, "rs1": 2, "csr": 0x140})),       # csrrw sp,sscratch,sp
    (0x7111, ("addi", {"rd": 2, "rs1": 2, "imm": -256})),             # addi sp,sp,-256 (c.addi16sp)
    (0xE406, ("sd", {"rs2": 1, "rs1": 2, "imm": 8})),                 # sd ra,8(sp)
    (0xF4B6, ("sd", {"rs2": 13, "rs1": 2, "imm": 104})),              # sd a3,104(sp)
    (0xFDFE, ("sd", {"rs2": 31, "rs1": 2, "imm": 248})),              # sd t6,248(sp)
    (0x140022F3, ("csrrs", {"rd": 5, "rs1": 0, "csr": 0x140})),       # csrr t0,sscratch
    (0xE816, ("sd", {"rs2": 5, "rs1": 2, "imm": 16})),                # sd t0,16(sp)
    (0x850A, ("addi", {"rd": 10, "rs1": 2, "imm": 0})),               # mv a0,sp
    (0x10010293, ("addi", {"rd": 5, "rs1": 2, "imm": 256})),          # addi t0,sp,256
    (0x14029073, ("csrrw", {"rd": 0, "rs1": 5, "csr": 0x140})),       # csrw sscratch,t0
    (0x60A2, ("ld", {"rd": 1, "rs1": 2, "imm": 8})),                  # ld ra,8(sp)
    (0x7F4E, ("ld", {"rd": 30, "rs1": 2, "imm": 240})),               # ld t5,240(sp)
    (0x6142, ("ld", {"rd": 2, "rs1": 2, "imm": 16})),                 # ld sp,16(sp)
    (0x10200073, ("sret", {})),
]


@pytest.mark.parametrize("word,expect", OBJDUMP)
def test_decoder_agrees_with_objdump(word, expect):
    n, f = O.decode(word)
    assert n == (4 if word & 3 == 3 else 2)
    assert f["op"] == expect[0]
    for k, v in expect[1].items():
        assert f[k] == v, (hex(word), k, f)


def _assemble(words):
    """Little-endian code bytes from (word, length) pairs; returns read(addr, n), addresses."""
    code, addrs, a = bytearray(), [], 0x1000
    for w in words:
        n = 4 if w & 3 == 3 else 2
        addrs.append(a + len(code))
        code += w.to_bytes(n, "little")
    code += b"\0" * 8

    def read(addr, k):
        return bytes(code[addr - a:addr - a + k])
    return read, addrs


def _entry_exit():
    """The stand-in's own path: entry, 30 c.sdsp, csrr t0/sd t0, then restore."""
    sd = {i: (0b111 << 13) | (((8 * i >> 3) & 7) << 10) | (((8 * i >> 6) & 7) << 7) | (i << 2) | 2
          for i in range(1, 32)}
    ld = {i: (0b011 << 13) | (((8 * i >> 5) & 1) << 12) | (i << 7) | (((8 * i >> 3) & 3) << 5)
          | (((8 * i >> 6) & 7) << 2) | 2 for i in range(1, 32)}
    assert sd[1] == 0xE406 and ld[1] == 0x60A2 and ld[2] == 0x6142        # objdump, above
    save = [0x14011173, 0x7111] + [sd[i] for i in range(1, 32) if i != 2] + [0x140022F3, 0xE816]   # ..., sd t0,16(sp)
    rest = [0x10010293, 0x14029073] + [ld[i] for i in range(1, 32) if i != 2] + [ld[2], 0x10200073]
    read, addrs = _assemble(save + rest)
    return read, addrs, len(save)


def test_trap_path_liveness_on_the_stand_ins_code():
    read, addrs, ns = _entry_exit()
    for i, a in enumerate(addrs[:ns]):
        assert O.decode(int.from_bytes(read(a, 4), "little"))[1]["op"] != "unknown", i
    tp = O.derive_trap_path(read, addrs[0], addrs[ns - 1] + 2, addrs[ns], addrs[-1])
    entry = tp.guest_live[addrs[0]]
    assert entry == frozenset(f"x{i}" for i in range(1, 32))                    # nothing saved yet
    after_csrrw = tp.guest_live[addrs[1]]
    assert "x2" not in after_csrrw and "sscratch" in after_csrrw                 # the guest's sp moved to sscratch
    sd_a3 = addrs[2 + [i for i in range(1, 32) if i != 2].index(13)]
    assert "x13" in tp.guest_live[sd_a3]                                         # the store has not executed
    assert "x13" not in tp.guest_live[sd_a3 + 2]                                 # saved: a3 is scratch now
    last = addrs[ns - 1]
    assert tp.guest_live[last] == frozenset({"x5"}) and tp.carries[last]["x5"] == 2   # t0 carries the guest sp
    assert tp.guest_live[addrs[ns]] == frozenset()                               # restore start: all in the frame
    assert len(tp.guest_live[addrs[-1]]) == 31                                   # at sret: every register restored
    ctx = O.RegisterContext(pc=addrs[0], v=0, trap_paths=[tp])
    assert O.classify_register("a3", "HS", ctx).owner == O.GUEST                 # G1: the unsaved guest hash
    ctx.pc = sd_a3 + 2
    assert O.classify_register("a3", "HS", ctx).owner == O.HYPERVISOR
    ctx.pc = addrs[1]
    assert O.classify_register("sscratch", "HS", ctx).owner == O.GUEST
    ctx.pc = 0x5000                                                              # outside the windows
    assert O.classify_register("a3", "HS", ctx).owner == O.HYPERVISOR
    assert O.context_class("HS", O.RegisterContext(pc=addrs[0], v=0, trap_paths=[tp]))[0] == O.GUEST
    assert O.context_class("HS", O.RegisterContext(pc=sd_a3, v=0, trap_paths=[tp]))[0] == "mixed"


def test_decoder_refuses_code_it_does_not_model():
    read, addrs = _assemble([0x14011173, 0x00000013 | (5 << 7) | (1 << 15)])   # addi t0,ra,0 copies a guest value
    with pytest.raises(ValueError):
        O.derive_trap_path(read, addrs[0], addrs[1] + 4, addrs[1] + 4, addrs[1] + 4)
    read, addrs = _assemble([0x00000013 | (13 << 7)])                          # addi a3,x0,0: clobbers unsaved a3
    with pytest.raises(ValueError):
        O.derive_trap_path(read, addrs[0], addrs[0] + 4, addrs[0] + 4, addrs[0] + 4)


# ----------------------------------------------------------------------------
# Memory (G11)
# ----------------------------------------------------------------------------

def test_memory_most_specific_region_wins():
    regions = [O.Region(0x1000, 0x9000, O.HYPERVISOR, "hyp", "M3"),
               O.Region(0x2000, 0x2100, O.GUEST, "save", "M2: saved guest registers")]
    assert O.classify_memory(0x2050, regions).owner == O.GUEST
    assert O.classify_memory(0x3000, regions).owner == O.HYPERVISOR
    assert O.classify_memory(0x9000, regions).owner == O.UNCLASSIFIED


def test_shared_region_needs_basis_and_line():
    with pytest.raises(ValueError):
        O.classify_memory(5, [O.Region(0, 10, O.SHARED, "ring", "", "")])
    o = O.classify_memory(5, [O.Region(0, 10, O.SHARED, "ring", "virtio ring read by both", "gate1-recovery")])
    assert o.owner == O.SHARED and o.line == "gate1-recovery"


def test_prototype_regions_without_symbols_leave_gaps_not_guesses():
    regs = O.prototype_regions({"buf": 0x80200638})
    assert [r.name for r in regs] == ["opensbi"]
    assert O.classify_memory(0x80200638, regs).owner == O.UNCLASSIFIED


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    from sq0h.gate1 import proto as P
    return P.build_target(tmp_path_factory.mktemp("own"), rounds=1000)


@needs_cc
def test_prototype_map_classifies_every_model_draw_as_guest(built):
    """G11 fix sketch: every `mem` and `text` draw is guest-owned; the map's other
    regions have the owners link.ld documents."""
    import numpy as np
    from sq0h.gate1 import proto as P
    syms = built.symbol_values()
    regs = O.prototype_regions(syms)
    rng = np.random.default_rng(20261202)
    for model in ("mem", "text"):
        for _ in range(500):
            c = P.draw(rng, model, built)
            assert O.classify_memory(c["addr"], regs).owner == O.GUEST, (model, hex(c["addr"]))
    assert O.classify_memory(built.buf[0] + 0x100, regs).owner == O.GUEST
    assert O.classify_memory(syms["hv_trap_entry"], regs).owner == O.HYPERVISOR
    assert O.classify_memory(syms["__rodata_start"], regs).owner == O.HYPERVISOR
    assert O.classify_memory(syms["hv_stack_top"] - 8, regs).owner == O.GUEST              # M2 trap frame
    assert O.classify_memory(syms["hv_stack_top"] - 0x200, regs).owner == O.HYPERVISOR     # HS stack below it
    assert O.classify_memory(syms["guest_stack_top"] - 8, regs).owner == O.GUEST
    assert O.classify_memory(0x80001000, regs).owner == O.FIRMWARE
    assert O.classify_memory(syms["guest_stack_top"] + 8, regs).owner == O.UNCLASSIFIED


@needs_cc
def test_prototype_trap_path_decodes_from_the_elf(built):
    tps = built.trap_paths()
    assert len(tps) == 1 and built.trap_path_error is None
    tp = tps[0]
    syms = built.symbol_values()
    assert len(tp.guest_live[syms["hv_trap_entry"]]) == 31
    assert len(tp.guest_live[syms["hv_trap_sret"]]) == 31
    assert tp.frame_slots == {8 * i: i for i in range(1, 32)}


# ----------------------------------------------------------------------------
# Coverage table (D-05 amendment 1)
# ----------------------------------------------------------------------------

def test_coverage_report_keeps_every_run_visible():
    runs = ([{"owner": O.GUEST, "outcome": "survived"}] * 6 + [{"owner": O.GUEST, "outcome": "late", "excluded_reason": "late"}]
            + [{"owner": O.HYPERVISOR, "outcome": "trapped"}] * 2 + [{"owner": O.SHARED, "outcome": "sdc"}]
            + [{"owner": O.UNCLASSIFIED, "outcome": "survived"}] * 2 + [{"owner": O.FIRMWARE, "outcome": "hang"}])
    rep = O.coverage_report(runs)
    assert rep["runs"] == 13 and sum(v["runs"] for v in rep["owners"].values()) == 13
    assert rep["owners"][O.UNCLASSIFIED]["runs"] == 2 and rep["owners"][O.SHARED]["runs"] == 1
    assert rep["exclusions"] == {"late": 1}
    assert 0 < rep["exclusion_ci"]["late"]["share_ci"][0] < 1 / 13 < rep["exclusion_ci"]["late"]["share_ci"][1]
    assert rep["owners"][O.GUEST]["outcome_ci"]["survived"]["k"] == 6
    gap = rep["not_covered_by_gate1_recovery"]
    assert gap["runs"] == 7 and 0 < gap["share_ci"][0] < 7 / 13 < gap["share_ci"][1]
