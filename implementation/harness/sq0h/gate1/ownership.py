"""Who owns the architectural state an injected fault affects (owner decision D-exp-framework-05).

Gate 1 classifies every injection by the OWNER of the affected architectural
state at the injection instant, never by the privilege mode alone:
- `guest`: in Gate 1's recovery scope, even while the hypervisor is accessing it;
- `hypervisor`: the separate resilience investigation (D-exp-framework-01);
- `firmware`: M-mode firmware state (OpenSBI). It has its own line, separate from
  the hypervisor's (review gate1-injector G8). It is neither guest nor
  hypervisor, and Gate 1 makes no claim about it;
- `shared`: state that more than one owner relies on. It is never silently
  folded into a line: every shared entry names the line it is reported under
  and why;
- `unclassified`: the evidence does not decide the owner. Reported as a
  coverage gap, never guessed.

The mode at the stop is still recorded, as context. Every decision returns
(owner, line, basis), where `basis` cites the rule or table entry below, so a
record can be checked against this file.

Registers (rules R1, R2) depend on the instant:
- R1a: the pc always belongs to the executing context, because a trap moves the
  interrupted pc into xepc atomically. The architecture decides this.
- R1b: x1..x31 do NOT follow the mode. At a hypervisor's trap entry the hart is
  in HS, but the guest's registers stay live until the entry code stores them,
  and on the exit path they are live again from the instant they are loaded.
  The hypervisor's save and restore code decides ownership, not the
  architecture, so R1b needs the SUT's trap-path map (`TrapPath`) and the pc.
  Without it, an HS or M stop is `unclassified` (review G1, G1b).
- R2: a CSR name, as the injector reaches it through QEMU's gdbstub, does not
  name the same state at V=0 and V=1 (review G13; see `CSR_REACH`).

Memory (rules M1-M5) needs the SUT's memory map. The prototype's map comes from
its linker symbols (`prototype_regions`); for Xvisor it must come from wp1 (ask
A1, `sut.json`). Addresses are system-physical: the injector translates a
guest-physical target through the G-stage before it classifies it (G9).

Gaps stay visible (D-exp-framework-05, amendment 1). Shared, unclassified and
otherwise excluded injections are kept out of the recovery and containment
rates, but never dropped: `coverage_report` lists every owner class and every
exclusion with counts and intervals, and the fraction of injections the Gate 1
recovery claim does not cover.
"""
from __future__ import annotations

from dataclasses import dataclass, field

GUEST, HYPERVISOR, FIRMWARE, SHARED, UNCLASSIFIED = "guest", "hypervisor", "firmware", "shared", "unclassified"

#: Report line for each owner.
LINE = {
    GUEST: "gate1-recovery",
    HYPERVISOR: "hypervisor-resilience",
    FIRMWARE: "firmware-resilience",
    UNCLASSIFIED: "coverage-gap-unclassified",
}


@dataclass(frozen=True)
class Ownership:
    owner: str
    line: str
    basis: str

    def as_dict(self) -> dict:
        return {"owner": self.owner, "line": self.line, "ownership_basis": self.basis}


def _unclassified(basis: str) -> Ownership:
    return Ownership(UNCLASSIFIED, LINE[UNCLASSIFIED], basis)


# ----------------------------------------------------------------------------
# Trap paths (rule R1b)
# ----------------------------------------------------------------------------

GPR_ABI = ["zero", "ra", "sp", "gp", "tp", "t0", "t1", "t2", "s0", "s1", "a0", "a1", "a2", "a3", "a4", "a5",
           "a6", "a7", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11", "t3", "t4", "t5", "t6"]
_ABI_INDEX = {n: i for i, n in enumerate(GPR_ABI)}
_ABI_INDEX["fp"] = 8
CSR_SSCRATCH = 0x140


def gpr_index(name: str) -> int | None:
    n = name.lower()
    if n in _ABI_INDEX:
        return _ABI_INDEX[n]
    if n.startswith("x") and n[1:].isdigit() and 0 <= int(n[1:]) < 32:
        return int(n[1:])
    return None


def _sext(v: int, bits: int) -> int:
    return v - (1 << bits) if v >> (bits - 1) & 1 else v


def decode(word: int) -> tuple[int, dict]:
    """Decode the few RV64GC instructions a trap entry/exit path uses.

    Returns (length, fields) with fields["op"] one of: sd, ld, addi, csrrw,
    csrrs, sret, jal, or "unknown". Compressed forms (c.sdsp, c.ldsp, c.mv,
    c.addi16sp, c.addi) are expanded to their base form. Encodings: RISC-V
    unprivileged ISA, RV32I/RV64I base formats and the C extension's
    quadrant 1 and 2 tables [unverified as a citation: from memory of the spec;
    every form used is checked against riscv64-linux-gnu-objdump in
    tests/test_gate1_ownership.py]."""
    if word & 3 != 3:
        h = word & 0xFFFF
        op, f3 = h & 3, h >> 13
        if op == 2 and f3 == 7:                                     # c.sdsp
            return 2, {"op": "sd", "rs2": (h >> 2) & 31, "rs1": 2,
                       "imm": ((h >> 10) & 7) << 3 | ((h >> 7) & 7) << 6}
        if op == 2 and f3 == 3 and (h >> 7) & 31:                   # c.ldsp
            return 2, {"op": "ld", "rd": (h >> 7) & 31, "rs1": 2,
                       "imm": ((h >> 12) & 1) << 5 | ((h >> 5) & 3) << 3 | ((h >> 2) & 7) << 6}
        if op == 2 and (h >> 12) == 0b1000 and (h >> 2) & 31 and (h >> 7) & 31:   # c.mv
            return 2, {"op": "addi", "rd": (h >> 7) & 31, "rs1": (h >> 2) & 31, "imm": 0}
        if op == 1 and f3 == 3 and (h >> 7) & 31 == 2:              # c.addi16sp
            imm = (((h >> 12) & 1) << 9 | ((h >> 3) & 3) << 7 | ((h >> 5) & 1) << 6
                   | ((h >> 2) & 1) << 5 | ((h >> 6) & 1) << 4)
            return 2, {"op": "addi", "rd": 2, "rs1": 2, "imm": _sext(imm, 10)}
        if op == 1 and f3 == 0 and (h >> 7) & 31:                   # c.addi
            imm = ((h >> 12) & 1) << 5 | (h >> 2) & 31
            return 2, {"op": "addi", "rd": (h >> 7) & 31, "rs1": (h >> 7) & 31, "imm": _sext(imm, 6)}
        return 2, {"op": "unknown", "word": h}
    w = word & 0xFFFFFFFF
    opc, rd, f3, rs1, rs2 = w & 0x7F, (w >> 7) & 31, (w >> 12) & 7, (w >> 15) & 31, (w >> 20) & 31
    if w == 0x10200073:
        return 4, {"op": "sret"}
    if opc == 0x23 and f3 == 3:
        return 4, {"op": "sd", "rs1": rs1, "rs2": rs2, "imm": _sext(((w >> 25) << 5) | ((w >> 7) & 31), 12)}
    if opc == 0x03 and f3 == 3:
        return 4, {"op": "ld", "rd": rd, "rs1": rs1, "imm": _sext(w >> 20, 12)}
    if opc == 0x13 and f3 == 0:
        return 4, {"op": "addi", "rd": rd, "rs1": rs1, "imm": _sext(w >> 20, 12)}
    if opc == 0x73 and f3 in (1, 2):
        return 4, {"op": "csrrw" if f3 == 1 else "csrrs", "rd": rd, "rs1": rs1, "csr": w >> 20}
    if opc == 0x6F:
        return 4, {"op": "jal", "rd": rd}
    return 4, {"op": "unknown", "word": w}


@dataclass
class TrapPath:
    """One hypervisor trap entry/exit path, decoded from its code.

    `entry` .. `saved` (exclusive) is the save window and `restore` .. `sret`
    (inclusive) the restore window. `guest_live[pc]` is the set of locations
    ("x5", "sscratch") that hold the guest's only live copy of one of its
    registers at the instant `pc` is about to execute: a flip there changes the
    guest's state. Derived by `derive_trap_path`, by a forward pass (which
    guest value each location holds) and a backward liveness pass (whether that
    value still reaches the frame, or the guest at sret)."""
    name: str
    entry: int
    saved: int
    restore: int
    sret: int
    guest_live: dict[int, frozenset] = field(default_factory=dict)
    carries: dict[int, dict] = field(default_factory=dict)       # pc -> {location: guest register index}
    frame_slots: dict[int, int] = field(default_factory=dict)    # frame offset -> guest register index

    def window(self, pc: int) -> str | None:
        if self.entry <= pc < self.saved:
            return "save"
        if self.restore <= pc <= self.sret:
            return "restore"
        return None


def _loc(i: int) -> str:
    return f"x{i}"


def derive_trap_path(read, entry: int, saved: int, restore: int, sret: int, name: str = "hv") -> TrapPath:
    """Decode the save and restore windows of a trap path; raise ValueError on
    any instruction it does not model, so a changed path is never misread.

    `read(addr, n)` returns n code bytes at addr. Modelled instructions: sd/ld
    relative to the hypervisor's sp, addi (mv) on hypervisor values,
    csrrw/csrrs on sscratch, jal outside the windows, sret. Guest registers are
    x1..x31 (x0 has no state)."""
    tp = TrapPath(name, entry, saved, restore, sret)

    def insns(lo: int, hi_incl: int):
        out, a = [], lo
        while a <= hi_incl:
            w = int.from_bytes(read(a, 4), "little") if (read(a, 2)[0] & 3) == 3 else int.from_bytes(read(a, 2), "little")
            n, f = decode(w)
            out.append((a, f))
            a += n
        return out

    # ---- save window: forward pass. hold[loc] = guest register index held, or None (hypervisor value)
    hold: dict[str, int | None] = {_loc(i): i for i in range(1, 32)}
    hold["sscratch"] = None
    trace = []
    for a, f in insns(entry, saved - 1):
        snap = dict(hold)
        op = f["op"]
        uses: set[str] = set()
        defs: dict[str, str | None] = {}            # loc -> source loc (copy/move) or None (new hypervisor value)
        if op == "csrrw" and f["csr"] == CSR_SSCRATCH:
            if f["rd"]:
                defs[_loc(f["rd"])] = "sscratch"
            defs["sscratch"] = _loc(f["rs1"]) if f["rs1"] else None
        elif op == "csrrs" and f["csr"] == CSR_SSCRATCH and f["rs1"] == 0:
            defs[_loc(f["rd"])] = "sscratch"
        elif op == "addi":
            if hold.get(_loc(f["rs1"])) is not None:
                raise ValueError(f"{a:#x}: addi copies a guest value; not modelled")
            defs[_loc(f["rd"])] = None
        elif op == "sd":
            if f["rs1"] != 2 or hold.get("x2") is not None:
                raise ValueError(f"{a:#x}: store not relative to the hypervisor's sp")
            g = hold.get(_loc(f["rs2"]))
            if g is None:
                raise ValueError(f"{a:#x}: stores a hypervisor value into the frame")
            if f["imm"] in tp.frame_slots:
                raise ValueError(f"{a:#x}: frame slot {f['imm']} written twice")
            tp.frame_slots[f["imm"]] = g
            uses = {_loc(f["rs2"])}
        else:
            raise ValueError(f"{a:#x}: instruction {f} not modelled in the save window")
        new = dict(hold)
        for loc, src in defs.items():
            new[loc] = hold.get(src) if src else None
        before = {g for g in hold.values() if g is not None} | set(tp.frame_slots.values())
        after = {g for g in new.values() if g is not None} | set(tp.frame_slots.values())
        if before - after:
            raise ValueError(f"{a:#x}: destroys the only copy of guest register(s) {sorted(before - after)} "
                             f"before it is saved")
        trace.append((a, snap, uses, defs))
        hold = new
    missing = set(range(1, 32)) - set(tp.frame_slots.values())
    if missing:
        raise ValueError(f"save window ends with guest registers {sorted(missing)} not in the frame")
    # backward liveness: live = locations whose current guest value still reaches a frame store
    live: set[str] = set()
    for a, snap, uses, defs in reversed(trace):
        live_out = set(live)
        live_in = live_out - set(defs)
        for loc, src in defs.items():
            if loc in live_out and src:
                live_in.add(src)
        live_in |= uses
        tp.guest_live[a] = frozenset(l for l in live_in if snap.get(l) is not None)
        tp.carries[a] = {l: snap[l] for l in tp.guest_live[a]}
        live = live_in
    # ---- restore window: forward pass from "every guest register is in the frame"
    hold = {_loc(i): None for i in range(1, 32)}
    hold["sscratch"] = None
    rest = insns(restore, sret)
    if rest[-1][1]["op"] != "sret" or rest[-1][0] != sret:
        raise ValueError("restore window does not end at sret")
    snaps = []
    for a, f in rest:
        snaps.append((a, dict(hold)))
        op = f["op"]
        if op == "ld":
            if f["rs1"] != 2 or hold.get("x2") is not None:
                raise ValueError(f"{a:#x}: load not relative to the hypervisor's sp")
            if f["imm"] not in tp.frame_slots:
                raise ValueError(f"{a:#x}: loads frame offset {f['imm']}, which the save path did not write")
            hold[_loc(f["rd"])] = tp.frame_slots[f["imm"]]
        elif op == "addi":
            if hold.get(_loc(f["rs1"])) is not None:
                raise ValueError(f"{a:#x}: addi on a guest value; not modelled")
            hold[_loc(f["rd"])] = None
        elif op == "csrrw" and f["csr"] == CSR_SSCRATCH:
            if hold.get(_loc(f["rs1"])) is not None:
                raise ValueError(f"{a:#x}: guest value written to sscratch; not modelled")
            if f["rd"]:
                hold[_loc(f["rd"])] = None
            hold["sscratch"] = None
        elif op == "sret":
            pass
        else:
            raise ValueError(f"{a:#x}: instruction {f} not modelled in the restore window")
    final = hold
    for i in range(1, 32):
        if final[_loc(i)] != i:
            raise ValueError(f"at sret x{i} holds {final[_loc(i)]}, not the guest's x{i}")
    # a location's guest value is live in the restore window iff it is not redefined before sret
    redefined_from: dict[int, set[str]] = {}          # locations written at or after pc
    later: set[str] = set()
    for a, f in reversed(rest):
        if f["op"] in ("ld", "addi"):
            later.add(_loc(f["rd"]))
        elif f["op"] == "csrrw":
            later.add("sscratch")
            if f["rd"]:
                later.add(_loc(f["rd"]))
        redefined_from[a] = set(later)
    for a, snap in snaps:
        tp.guest_live[a] = frozenset(l for l, g in snap.items() if g is not None and l not in redefined_from[a])
        tp.carries[a] = {l: snap[l] for l in tp.guest_live[a]}
    return tp


@dataclass
class RegisterContext:
    """What R1b and R2 need besides the register name and the mode.

    pc: the pc at the injection instant.
    v: the virtualization bit read at the stop (monitor), None if unknown.
    trap_paths: the SUT's mapped trap entry/exit paths.
    lower_context_started: True once any HS or guest code has run (for M-mode
      stops: before that, the live registers are the firmware's boot context).
    """
    pc: int | None = None
    v: int | None = None
    trap_paths: list[TrapPath] = field(default_factory=list)
    lower_context_started: bool | None = None


# ----------------------------------------------------------------------------
# Registers
# ----------------------------------------------------------------------------

#: CSRs that QEMU keeps as two copies, swapped at every change of V
#: (riscv_cpu_swap_hypervisor_regs [unverified: from memory of QEMU 8.2's
#: target/riscv/cpu_helper.c]). What the gdbstub name reaches:
#:   V=0: `s*` -> the hypervisor's own CSR; `vs*` -> the guest's (stored) VS CSR.
#:   V=1: `s*` -> the guest's live VS CSR; `vs*` -> a stale shadow that the next
#:        V=1 -> V=0 switch overwrites: a write reads back, then is lost.
#: [measured 2026-12-02, QEMU 8.2.2, for stvec/vstvec and sscratch/vsscratch:
#: at a VS stop a write to `stvec` reappeared as `vstvec` after the trap into HS;
#: a write to `vstvec` read back, then read 0 after the trap (tests
#: test_gate1_proto.py::test_csr_names_reach_different_state_at_v1). The other
#: pairs are inferred from the same QEMU code [reasoned].]
SWAPPED_PAIRS = {"stvec": "vstvec", "sscratch": "vsscratch", "sepc": "vsepc", "scause": "vscause",
                 "stval": "vstval", "satp": "vsatp"}
SWAP_MEASURED = {"stvec", "sscratch", "vstvec", "vsscratch"}
#: Views that QEMU builds from several fields at V=1 (sstatus over mstatus,
#: sie/sip through hideleg and hvip); not verified which state a write reaches.
VIEW_CSRS = {"sstatus", "sie", "sip", "vsstatus", "vsie", "vsip"}
#: HS trap CSRs: at V=0 they hold the context of the last trap into HS, which on
#: this hypervisor is a guest trap (the guest's pc in sepc, its cause, ...).
HS_TRAP_CSRS = {"sepc", "scause", "stval", "htval", "htinst"}
HYPERVISOR_CSRS = {
    "hstatus", "hedeleg", "hideleg", "hie", "hip", "hvip", "hgeie", "hgeip", "hcounteren", "henvcfg",
    "htval", "htinst",
    "sstatus", "sie", "stvec", "sscratch", "sepc", "scause", "stval", "sip", "satp", "scounteren", "senvcfg",
}
#: Hypervisor-owned registers that define what the guest sees. Shared: written
#: only by the hypervisor, but a fault in them changes the guest's architectural view.
SHARED_CSRS = {
    "hgatp": "S1: the G-stage root defines the guest's physical memory. It is written only by the hypervisor, "
             "so it is reported on the hypervisor-resilience line; a fault in it is guest-visible, and the record "
             "says so",
    "htimedelta": "S2: the offset defines the guest's time. It is written only by the hypervisor, so it is "
                  "reported on the hypervisor-resilience line, marked guest-visible",
}
FIRMWARE_PREFIX = "m"   # mstatus, mepc, mtvec, ... (M-mode CSRs), plus pmp*


def _v_of(mode: str, ctx: RegisterContext | None) -> int | None:
    if ctx is not None and ctx.v is not None:
        return ctx.v
    m = mode.upper()
    if m in ("VS", "VU"):
        return 1
    if m in ("HS", "M", "U"):
        return 0
    return None


def classify_register(name: str, mode_at_stop: str, context: RegisterContext | None = None) -> Ownership:
    """Owner of a register at the injection instant.

    R1a (pc): the executing context's: guest in VS/VU, hypervisor in HS,
      firmware in M. A trap moves the interrupted pc into xepc atomically, so
      the architecture decides it.
    R1b (x1..x31):
      - VS/VU: the guest's.
      - HS: the guest's while its trap entry has not yet saved them, and again
        once its exit path has loaded them (D-exp-framework-05 item 2: guest
        state even while the hypervisor accesses it); the hypervisor's
        elsewhere. Decided from `context.trap_paths` at `context.pc`. Without a
        trap-path map and the pc: `unclassified`, never guessed (review G1b).
      - M: the firmware's boot context before any lower-privilege code has run
        (`context.lower_context_started` False). After that the firmware's own
        trap path, which is not mapped, may hold the interrupted HS or guest
        registers: `unclassified`.
      - U at V=0, S or U without H, unknown V: `unclassified` (no such
        context exists in this architecture; a stop there is a coverage gap).
    R2 (CSRs): by what the gdbstub name reaches at the stop's V (`SWAPPED_PAIRS`),
      then by the tables. See CSR_REACH in the README.
    """
    n = name.lower()
    m = mode_at_stop.upper()
    ctx = context
    gi = gpr_index(n)
    if n == "pc":
        if m in ("VS", "VU"):
            return Ownership(GUEST, LINE[GUEST], f"R1a: the pc in {m} is the guest's")
        if m == "HS":
            return Ownership(HYPERVISOR, LINE[HYPERVISOR],
                             "R1a: the pc in HS is the hypervisor's; the guest's pc is in sepc (trap entry moved it)")
        if m == "M":
            return Ownership(FIRMWARE, LINE[FIRMWARE], "R1a: the pc in M is the firmware's; the interrupted pc is in mepc")
        return _unclassified(f"R1a: mode {mode_at_stop!r} has no owner in this architecture")
    if gi is not None:
        if gi == 0:
            return _unclassified("R1b: x0 is hard-wired zero; no state")
        if m in ("VS", "VU"):
            return Ownership(GUEST, LINE[GUEST], f"R1b: live x{gi} in {m} is the guest's register")
        if m == "HS":
            return _classify_hs_gpr(gi, ctx)
        if m == "M":
            if ctx is not None and ctx.lower_context_started is False:
                return Ownership(FIRMWARE, LINE[FIRMWARE],
                                 "R1b: M mode before any HS or guest code has run: the firmware's boot context")
            return _unclassified("R1b: M-mode stop after a lower-privilege context started (or not known): the "
                                 "firmware's trap path is not mapped, so the live registers may be the interrupted "
                                 "HS or guest context's (D-exp-framework-05 item 2)")
        return _unclassified(f"R1b: mode {mode_at_stop!r}: no host user or non-H supervisor context exists in this "
                             f"architecture; reported as a coverage gap")
    v = _v_of(m, ctx)
    if n in SWAPPED_PAIRS or n in SWAPPED_PAIRS.values():
        how = "[measured]" if n in SWAP_MEASURED else "[reasoned from the measured stvec/sscratch pairs]"
        is_vs = n.startswith("vs")
        if v == 1:
            if is_vs:
                return _unclassified(f"R2: at V=1 the gdbstub's {n} is QEMU's stale shadow copy; a write reads back "
                                     f"and is lost at the next V=1->V=0 switch, so it reaches no architectural "
                                     f"state {how}")
            return Ownership(GUEST, LINE[GUEST], f"R2: at V=1 the gdbstub's {n} reaches the guest's live "
                                                 f"{SWAPPED_PAIRS[n]} {how}")
        if v == 0:
            if is_vs:
                return Ownership(GUEST, LINE[GUEST], f"R2: at V=0 {n} holds the guest's VS-level state "
                                                     f"(D-05 item 2) {how}")
            if n == "sscratch" and ctx is not None and ctx.pc is not None:
                for tp in ctx.trap_paths:
                    if "sscratch" in tp.guest_live.get(ctx.pc, ()):
                        return Ownership(GUEST, LINE[GUEST], f"R1b/R2: at {ctx.pc:#x} trap path {tp.name} carries "
                                                             f"the guest's sp in sscratch, not yet saved")
            if n in HS_TRAP_CSRS:
                return Ownership(SHARED, LINE[HYPERVISOR],
                                 f"S4: at V=0 {n} holds the context of the last trap into HS, here a guest trap (the "
                                 f"guest's resume pc, cause or value), which the hypervisor reads and rewrites. "
                                 f"Reported on the hypervisor-resilience line as shared, guest-visible; open owner "
                                 f"question")
            return Ownership(HYPERVISOR, LINE[HYPERVISOR], f"R2: at V=0 {n} is the hypervisor's own {how}")
        return _unclassified(f"R2: V unknown at the stop; {n} reaches different state at V=0 and V=1")
    if n in VIEW_CSRS:
        if v == 0 and not n.startswith("vs"):
            return Ownership(HYPERVISOR, LINE[HYPERVISOR], f"R2: at V=0 {n} is the hypervisor's own")
        if v == 0:
            return Ownership(GUEST, LINE[GUEST], f"R2: at V=0 {n} holds the guest's VS-level state")
        return _unclassified(f"R2: {n} at V={v} is a composite view in QEMU; which state a write reaches is "
                             f"not verified [unverified]")
    if n in SHARED_CSRS:
        return Ownership(SHARED, LINE[HYPERVISOR], f"R2/{SHARED_CSRS[n]}")
    if n in HS_TRAP_CSRS and v == 0:
        return Ownership(SHARED, LINE[HYPERVISOR],
                         f"S4: {n} holds the context of the last trap into HS (a guest trap here); shared, "
                         f"reported on the hypervisor-resilience line")
    if n in HYPERVISOR_CSRS:
        return Ownership(HYPERVISOR, LINE[HYPERVISOR], f"R2: {n} is HS-level (hypervisor) state at any V")
    if n.startswith(FIRMWARE_PREFIX) or n.startswith("pmp"):
        return Ownership(FIRMWARE, LINE[FIRMWARE], f"R2: {n} is M-level (firmware) state")
    if n in ("priv", "virt"):
        return Ownership(SHARED, LINE[HYPERVISOR],
                         "S3: the privilege/virtualization state is the machine's; a flip changes which context "
                         "runs. Reported on the hypervisor-resilience line, because only trap handling (HS/M) "
                         "legitimately changes it")
    return _unclassified(f"R2: register {n!r} is not in the ownership table")


def _classify_hs_gpr(gi: int, ctx: RegisterContext | None) -> Ownership:
    if ctx is None or ctx.pc is None or not ctx.trap_paths:
        return _unclassified(
            "R1b: in HS a live GPR is the guest's until the hypervisor's trap entry saves it and again once its "
            "exit path restores it; without the SUT's trap-path map and the pc, ownership is undetermined "
            "(D-exp-framework-05 item 2; review G1b). Reported as a coverage gap, never guessed")
    for tp in ctx.trap_paths:
        w = tp.window(ctx.pc)
        if w is None:
            continue
        if ctx.pc not in tp.guest_live:
            return _unclassified(f"R1b: pc {ctx.pc:#x} lies inside trap path {tp.name}'s {w} window but is not an "
                                 f"instruction boundary of it")
        loc = f"x{gi}"
        if loc in tp.guest_live[ctx.pc]:
            g = tp.carries[ctx.pc][loc]
            what = f"the guest's x{g}" + ("" if g == gi else f" (carried in x{gi})")
            verb = "not yet saved" if w == "save" else "already restored"
            return Ownership(GUEST, LINE[GUEST], f"R1b: at {ctx.pc:#x} ({tp.name} {w} window) x{gi} holds {what}, "
                                                 f"{verb}: guest state while the hypervisor runs (D-05 item 2)")
        verb = "already saved to the frame (M2)" if w == "save" else "not yet restored; the frame holds it (M2)"
        return Ownership(HYPERVISOR, LINE[HYPERVISOR], f"R1b: at {ctx.pc:#x} ({tp.name} {w} window) x{gi} is "
                                                       f"hypervisor scratch: the guest's x{gi} is {verb}")
    return Ownership(HYPERVISOR, LINE[HYPERVISOR],
                     f"R1b: pc {ctx.pc:#x} is outside every mapped trap entry/exit window, so every guest register "
                     f"is in the hypervisor's save area (M2) or no guest context exists yet; the live x{gi} is the "
                     f"hypervisor's")


def context_class(mode: str, context: RegisterContext | None) -> tuple[str, str]:
    """(owner, basis) of the live x1..x31 at an instant, when it is the same
    for all of them; "mixed" inside a trap window where it depends on the
    register. Used as the stop's context, not as an injection's class."""
    owners = {classify_register(f"x{i}", mode, context).owner for i in range(1, 32)}
    if len(owners) == 1:
        o = owners.pop()
        return o, classify_register("x1", mode, context).basis
    return "mixed", f"live GPR owners at this instant: {sorted(owners)} (inside a trap window)"


# ----------------------------------------------------------------------------
# Memory
# ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Region:
    start: int          # system-physical address (what QEMU's PhyMemMode reaches)
    end: int            # exclusive
    owner: str
    name: str
    basis: str
    line: str = ""      # required when owner is SHARED: the line it is reported under


def classify_memory(spa: int, regions: list[Region]) -> Ownership:
    """Owner of the system-physical byte at `spa`, from the SUT's region map.

    M1: memory the hypervisor maps into the guest as guest RAM or as directly
        mapped guest devices is `guest`, whoever accesses it. Shared rings
        (virtio) live there too, so they are guest state.
    M2: per-vCPU save areas inside hypervisor memory hold the guest's
        architectural registers: `guest`. They are state the hypervisor holds
        for the guest (D-exp-framework-05, item 2).
    M3: hypervisor text, data, stacks, heap, G-stage page tables and
        device-emulation state are `hypervisor`.
    M4: firmware (OpenSBI) memory is `firmware`.
    M5: a region the map marks `shared` must carry its own basis, naming the
        line it is reported under.
    Anything outside the map is `unclassified` (excluded, never guessed).
    The most specific region wins: the smallest containing region, so that a
    save area inside hypervisor memory is classified as M2.
    The caller must pass a system-physical address: translate a guest-physical
    target through the G-stage first (rsp.g_stage_translate; review G9).
    """
    hits = [r for r in regions if r.start <= spa < r.end]
    if not hits:
        return _unclassified(f"no region of the supplied map covers {spa:#x}; reported as a coverage gap, never guessed")
    r = min(hits, key=lambda q: q.end - q.start)
    if r.owner == SHARED:
        if not r.basis or r.line not in LINE.values():
            raise ValueError(f"shared region {r.name} needs a justification and an explicit report line "
                             f"(D-exp-framework-05 item 4)")
        return Ownership(SHARED, r.line, f"M5/{r.name}: {r.basis}")
    return Ownership(r.owner, LINE.get(r.owner, LINE[UNCLASSIFIED]), f"{r.basis} ({r.name})")


#: Symbols the prototype map needs (baremetal/link.ld, start.S).
PROTOTYPE_SYMBOLS = ("_start", "__guest_text_start", "__guest_text_end", "__rodata_start", "__rodata_end",
                     "__bss_start", "__bss_end", "hv_stack_bottom", "hv_stack_top", "guest_stack_top",
                     "hv_frame_size")


def prototype_regions(symbols: dict[str, int]) -> list[Region]:
    """Region map of the bare-metal prototype target (sq0h/gate1/baremetal),
    built from its linker symbols (values only). The owners interleave (review
    G11): HS text, guest text, HS rodata, guest .bss, the HS stack whose top
    frame is the guest's save area, the guest stack. A boundary whose symbols
    are missing leaves that range out of the map (`unclassified`), never
    guessed. Addresses equal system-physical ones because QEMU loads the image
    at its link addresses."""
    s = symbols
    out = [Region(0x80000000, 0x80200000, FIRMWARE, "opensbi", "M4: OpenSBI image and data")]

    def add(lo, hi, owner, name, basis):
        if lo in s and hi in s and s[hi] > s[lo]:
            out.append(Region(s[lo], s[hi], owner, name, basis))

    add("_start", "__guest_text_start", HYPERVISOR, "hv-text", "M3: the HS stand-in's text")
    add("__guest_text_start", "__guest_text_end", GUEST, "guest-text", "M1: the VS workload's text")
    add("__rodata_start", "__rodata_end", HYPERVISOR, "hv-rodata",
        "M3: the HS stand-in's strings (TRAP, mode names); the guest has no rodata in this build [measured: "
        "objdump -s -j .rodata]")
    add("__bss_start", "__bss_end", GUEST, "guest-bss",
        "M1: the workload's line, buf and progress; the HS stand-in has no .bss [measured: nm]")
    add("hv_stack_bottom", "hv_stack_top", HYPERVISOR, "hv-stack", "M3: the HS stand-in's stack")
    if "hv_stack_top" in s and "hv_frame_size" in s and s["hv_frame_size"] > 0:
        out.append(Region(s["hv_stack_top"] - s["hv_frame_size"], s["hv_stack_top"], GUEST, "trap-frame",
                          "M2: the trap frame, where the HS entry saves the guest's registers. Its content is "
                          "live guest state only between a slot's save and its restore; at other instants it is a "
                          "stale copy (liveness is not tracked for this region)"))
    add("hv_stack_top", "guest_stack_top", GUEST, "guest-stack", "M1: the workload's stack")
    return out


def prototype_trap_paths(symbols: dict[str, int], read) -> list[TrapPath]:
    """The stand-in's single trap path, decoded from its code. Empty if the
    labels are missing; raises ValueError if the code is not decodable."""
    need = ("hv_trap_entry", "hv_trap_saved", "hv_trap_restore", "hv_trap_sret")
    if not all(k in symbols for k in need):
        return []
    return [derive_trap_path(read, *(symbols[k] for k in need), name="hv_trap")]


# ----------------------------------------------------------------------------
# Coverage table (D-exp-framework-05, amendment 1)
# ----------------------------------------------------------------------------

OWNERS = (GUEST, HYPERVISOR, FIRMWARE, SHARED, UNCLASSIFIED)


def coverage_report(runs: list[dict], level: float = 0.95) -> dict:
    """Coverage table over per-run records.

    Each run is a dict with `owner` (one of OWNERS) and `outcome`, plus
    optionally `excluded_reason` (str): a run counted in no rate for a stated
    reason, for example 'late', 'pre-live', 'harness-error' or 'inconclusive'.

    Returns every owner class with its count, outcome counts (each with a
    Clopper-Pearson interval conditional on the class count) and the
    Clopper-Pearson interval of its share; every exclusion reason with its count
    and share interval; and the share of runs that the Gate 1 recovery claim
    does not cover: every run that is not guest-owned, or that is excluded.
    Nothing is dropped: the counts add up to len(runs), and the function checks it.
    """
    from sq0h.stats import proportion_ci
    n = len(runs)
    if n == 0:
        return {"runs": 0, "owners": {}, "exclusions": {}, "not_covered_by_gate1_recovery": None}
    owners = {}
    for o in OWNERS:
        rs = [r for r in runs if r.get("owner") == o]
        outcomes = {}
        for r in rs:
            outcomes[r.get("outcome", "?")] = outcomes.get(r.get("outcome", "?"), 0) + 1
        ci = proportion_ci(len(rs), n, level)
        oc = {}
        for k, c in sorted(outcomes.items()):
            oci = proportion_ci(c, len(rs), level)
            oc[k] = {"k": c, "n": len(rs), "ci": [oci.lo, oci.hi]}
        owners[o] = {"runs": len(rs), "share": len(rs) / n, "share_ci": [ci.lo, ci.hi], "outcomes": outcomes,
                     "outcome_ci": oc, "line": LINE.get(o, "coverage-gap-shared" if o == SHARED else "?")}
    other = [r for r in runs if r.get("owner") not in OWNERS]
    if other:
        owners["(invalid owner value)"] = {"runs": len(other), "share": len(other) / n}
    exclusions = {}
    for r in runs:
        if r.get("excluded_reason"):
            exclusions[r["excluded_reason"]] = exclusions.get(r["excluded_reason"], 0) + 1
    excl = {}
    for k, c in exclusions.items():
        eci = proportion_ci(c, n, level)
        excl[k] = {"runs": c, "share": c / n, "share_ci": [eci.lo, eci.hi]}
    gap = [r for r in runs if r.get("owner") != GUEST or r.get("excluded_reason")]
    gci = proportion_ci(len(gap), n, level)
    total = sum(v["runs"] for v in owners.values())
    assert total == n, "coverage table lost runs"
    return {"runs": n, "owners": owners, "exclusions": exclusions, "exclusion_ci": excl,
            "not_covered_by_gate1_recovery": {"runs": len(gap), "share": len(gap) / n, "share_ci": [gci.lo, gci.hi],
                                              "method": gci.method}}
