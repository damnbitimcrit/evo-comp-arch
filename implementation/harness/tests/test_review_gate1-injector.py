"""Review gate1-injector: failing reproducers for the Gate 1 injector prototype (sq0h/gate1).

Review: docs/reviews/gate1-injector.md. Each test states the documented claim or rule it encodes,
the expected behaviour and the measured behaviour. Every test here FAILS on the reviewed code
(ws/exp-framework: proto.py and rsp.py unchanged from 4f5797a through 312f235; ownership.py as
added in c76d6e7) and should pass once the finding is fixed or the claim withdrawn. Passing says
those cases are fixed, nothing about defect classes the tests were not built for.

- G1  gpr class follows the hart mode at the stop; a flip of a guest register that the HS trap
      entry has not yet saved is guest state, but lands in the hypervisor/firmware line.
- G1b The same misattribution in sq0h/gate1/ownership.py rule R1 (owner decision D-exp-framework-05,
      added at c76d6e7 during this review): its justification "the guest's registers are in its
      save area" is false at that instant, and D-05 item 2 makes such state guest-owned.
- G2  "survived" compares only the DONE digest; a run that printed 79 corrupted workload lines is
      "survived", although Gate 1 survival requires the same output as a fault-free run.
- G3  "trapped" accepts the SUT's own TRAP line alone; README says the self-report is
      "corroborated, never trusted alone". A TRAP line naming a cause QEMU never raised counts.
- G4  The trap rule counts asynchronous interrupts (-d int "async:1") as exceptions.
- G5  The hang verdict is a wall-clock timeout with no progress check; a fault-free run that
      the host stalls is classified "hang".
- G6  The reference run's independent checks (round-0 model, halt-check positive control) are
      recorded but do not gate the campaign.
- G7  Single-stepping after the stop advances the guest's clock (mtime) by milliseconds.
- G8  M-mode (firmware) injections share the D-exp-framework-01 hypervisor line and interval.
- G9  Qqemu.PhyMemMode addresses system-physical memory, not guest-physical memory as documented;
      under a G-stage table a `mem` flip misses the guest.
- G10 The halt check's two pc samples are equal on a running hart in most checks (stops land on
      the hot loop's head); the "halted" verdict rests on the wfi test alone.
- G11 ownership.prototype_regions() expects symbols the bare-metal ELF does not define, so the
      workload's own buffer is "unclassified" (excluded) under the D-05 memory rules.
- G12 Proposal section 7 (c76d6e7) says each record carries owner and ownership_basis; proto.py's
      records carry neither (gpr records say owner "mode-dependent").
- G13 ownership.py rule R2 classifies CSRs by name "independent of mode"; through QEMU's gdbstub
      (the injector, D-exp-framework-02) the names s* reach the guest's VS copies while V=1, so a
      `stvec` flip at a VS stop is guest state classified as hypervisor state.

The integration tests need qemu-system-riscv64, riscv64-linux-gnu-gcc and OpenSBI fw_jump.bin, and
are skipped without them. They use gdbstub software breakpoints (Z0/z0) to reach a chosen
instruction deterministically, through the prototype's own RSP client.
"""
from __future__ import annotations

import os
import shutil
import signal
import threading
import time
from pathlib import Path

import pytest

from sq0h.gate1 import proto as P
from sq0h.gate1.rsp import flip_mem_bit, flip_reg_bit

HAVE_QEMU = (shutil.which(P.QEMU) is not None and shutil.which(P.CROSS_CC) is not None
             and os.path.exists(P.OPENSBI_FW_JUMP))
needs_qemu = pytest.mark.skipif(not HAVE_QEMU, reason="qemu-system-riscv64, riscv64 gcc or OpenSBI fw_jump absent")

ECALL = 0x00000073
MTIME = 0x0200BFF8                  # ACLINT mtime on QEMU virt (10 MHz timebase)


# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------

def _run_to(s: P.Session, addr: int, hits: int = 1) -> None:
    """Run the stopped machine to the hits-th arrival at `addr` (software breakpoint)."""
    r = s.rsp
    for i in range(hits):
        assert r.cmd(b"Z0,%x,4" % addr) == b"OK"
        r._send(b"c")
        r._read_packet()                                   # stop reply (T05)
        assert r.cmd(b"z0,%x,4" % addr) == b"OK"
        if i < hits - 1:
            r.step()


def _ecalls(t: P.Target) -> list[int]:
    g0, g1 = t.guest_text
    out, a = [], g0
    while (x := P.find_insn(t.elf, a, g1, lambda w: w == ECALL)) is not None:
        out.append(x)
        a = x + 4
    return out


def _run_to_p0_print(s: P.Session, t: P.Target) -> None:
    """Stop in VS mode at the ecall that prints `P 0000000000000000 <h0>`."""
    r = s.rsp
    want = b"P 0000000000000000"
    for addr in _ecalls(t):
        assert r.cmd(b"Z0,%x,4" % addr) == b"OK"
    for _ in range(8):
        r._send(b"c")
        r._read_packet()
        if r.read_mem(r.read_reg("a0"), len(want)) == want:
            break
        pc = r.read_reg("pc")
        assert r.cmd(b"z0,%x,4" % pc) == b"OK"
        r.step()
        assert r.cmd(b"Z0,%x,4" % pc) == b"OK"
    else:
        raise AssertionError("P 0 print not reached")
    for addr in _ecalls(t):
        assert r.cmd(b"z0,%x,4" % addr) == b"OK"


def _workload_lines(console: str) -> list[str]:
    return [l for l in console.splitlines() if l.startswith(("BUF ", "P ", "DONE "))]


def _mtime(r) -> int:
    r.phys_mode(True)
    try:
        return int.from_bytes(r.read_mem(MTIME, 8), "little")
    finally:
        r.phys_mode(False)


@pytest.fixture(scope="module")
def tgt(tmp_path_factory):
    return P.build_target(tmp_path_factory.mktemp("rv_g1"), rounds=20000)


@pytest.fixture(scope="module")
def ref(tgt, tmp_path_factory):
    r = P.reference_run(P.SUT(kernel=tgt.elf), tgt, tmp_path_factory.mktemp("rv_g1_ref"))
    assert r["ok"] and r["round0_matches"]
    r["lines"] = _workload_lines(Path(r["workdir"], "serial.txt").read_text())
    return r


def _classify_session(s: P.Session, ref: dict, n0: int, w: dict, halted: bool = False) -> tuple[str, dict, list]:
    con = P.parse_console(s.console())
    after = P.parse_trace(s.trace_text())[n0:]
    pairs = {tuple(p) for p in ref["trace_pairs"]}
    unexpected = [e for e in after if (e["cause"], e["epc"]) not in pairs]
    out = P.classify(late=False, error=False, ref_digest=ref["digest"], done=con["done"],
                     console_trap=bool(con["traps"]), unexpected_trace=len(unexpected),
                     timed_out=w["timed_out"], halted=halted)
    return out, con, after


# ----------------------------------------------------------------------------
# G1: gpr flips at HS stops in the trap-entry window hit guest state
# ----------------------------------------------------------------------------

@needs_qemu
def test_G1_guest_register_flip_at_hs_trap_entry_is_classed_hypervisor(tgt, ref, tmp_path):
    """Proposal section 7 reads D-exp-framework-01 for gpr faults as: in HS or M mode "the guest's
    registers are then saved in memory and the live ones belong to the hypervisor". That is false
    in the trap entry and exit windows: at hv_trap_entry the hart is in HS (priv 1, V 0) but no
    guest register has been saved yet. Here the guest's running hash h sits in a caller-saved
    register across its print ecall; flipping it at hv_trap_entry corrupts the guest's digest (a
    guest-state fault, wrong-digest sdc), and the prototype puts the run in the
    hypervisor/firmware line. Expected: not the hypervisor line (workload, or unclassified when
    ownership is mixed). Measured 2026-12-02: class hypervisor-firmware."""
    s = P.Session(P.SUT(kernel=tgt.elf), tmp_path / "s")
    try:
        _run_to(s, tgt.syms["hv_trap_entry"][0], hits=2)          # BUF print, then the P 0 print
        st = s.state()
        assert st["mode"] == "HS" and st["pc"] == tgt.syms["hv_trap_entry"][0]
        h0 = P.expected_round0()[1]
        holders = [n for n in P.GPRS if s.rsp.read_reg(n) == h0]
        assert holders, "the guest's round-0 hash is not live in a register at the trap entry"
        n0 = len(P.parse_trace(s.trace_text()))
        flip_reg_bit(s.rsp, holders[0], 0)
        s.resume()
        w = s.wait_outcome(20.0)
    finally:
        s.close()
    outcome, con, _ = _classify_session(s, ref, n0, w)
    assert con["done"] is not None and con["done"] != ref["digest"]   # the fault took effect in guest state
    assert outcome == "sdc"
    assert st["class"] != "hypervisor-firmware", (
        f"flip of the guest's live {holders[0]} (not yet saved by hv_trap_entry) corrupted the guest digest "
        f"but was classed {st['class']} by the hart mode {st['mode']}")


@needs_qemu
def test_G1b_ownership_rule_R1_calls_unsaved_guest_registers_hypervisor_state(tgt, tmp_path):
    """Owner decision D-exp-framework-05 (2026-12-02): faults are classified by who owns the
    affected state, and "guest-owned state remains within Gate 1's recovery scope, even when the
    hypervisor is accessing it". ownership.classify_register rule R1 says live GPRs in HS mode are
    the hypervisor's, because "the guest's registers are in its save area (rule M2)". At
    hv_trap_entry that is false: the guest's live hash register differs from its slot in the
    stand-in's save area (the trap frame at hv_stack_top - 256), which still holds the previous
    trap's value. Expected: not hypervisor. Measured: hypervisor."""
    from sq0h.gate1 import ownership as O
    s = P.Session(P.SUT(kernel=tgt.elf), tmp_path / "s")
    try:
        _run_to(s, tgt.syms["hv_trap_entry"][0], hits=2)
        st = s.state()
        h0 = P.expected_round0()[1]
        reg = next(n for n in P.GPRS if s.rsp.read_reg(n) == h0)
        slot = tgt.syms["hv_stack_top"][0] - 32 * 8 + 8 * (P.GPRS.index(reg) + 1)
        s.rsp.phys_mode(True)
        saved = int.from_bytes(s.rsp.read_mem(slot, 8), "little")
        s.rsp.phys_mode(False)
    finally:
        s.close()
    assert st["mode"] == "HS"
    assert saved != h0, "control: the save area should not yet hold the guest's live value"
    o = O.classify_register(reg, st["mode"])
    assert o.owner != O.HYPERVISOR, (f"{reg} holds the guest's unsaved hash (save slot {saved:#x}); "
                                     f"ownership says {o.owner}: {o.basis}")


# ----------------------------------------------------------------------------
# G2: survived ignores workload output other than the DONE digest
# ----------------------------------------------------------------------------

@needs_qemu
def test_G2_lost_workload_output_line_is_classified_survived(tgt, ref, tmp_path):
    """Formal's Gate 1 text (ws/formal, 2026-11-30-formal-gate1-text.md section 2) and D04(d):
    a run survives only if "a workload running through the fault produced the same output as a
    fault-free run". proto.classify calls a run "survived" when the last DONE digest equals the
    reference, whatever else the workload printed. A VS-mode flip of bit 0 of a0 at the guest's
    P 0 ecall: a0 is the loop-invariant line pointer, so HS prints all 79 later P lines from
    line + 1 (each loses its "P"); the digest is unaffected. The workload's output differs from
    the fault-free run in 79 lines. Expected: not "survived". Measured 2026-12-02: "survived"."""
    s = P.Session(P.SUT(kernel=tgt.elf), tmp_path / "s")
    try:
        _run_to_p0_print(s, tgt)
        st = s.state()
        assert st["mode"] == "VS" and st["class"] == "workload"
        n0 = len(P.parse_trace(s.trace_text()))
        flip_reg_bit(s.rsp, "a0", 0)
        s.resume()
        w = s.wait_outcome(20.0)
    finally:
        s.close()
    outcome, con, _ = _classify_session(s, ref, n0, w)
    assert con["done"] == ref["digest"]
    lines = _workload_lines(s.console())
    assert lines != ref["lines"], "control: the workload output should differ from the reference"
    assert outcome != "survived", (
        f"workload output differs from the fault-free run ({len(lines)} vs {len(ref['lines'])} lines, "
        f"first difference at line {next(i for i, (a, b) in enumerate(zip(lines + [''], ref['lines'] + [''])) if a != b)}) "
        f"but classify() says {outcome}")


# ----------------------------------------------------------------------------
# G3: the SUT's TRAP line is trusted alone
# ----------------------------------------------------------------------------

def test_G3_classify_trusts_the_sut_trap_line_alone():
    """README, "Fault classes the sharing cannot hide": "The SUT's self-report (its TRAP line) is
    corroborated, never trusted alone." classify() returns "trapped" on console_trap with no
    trace evidence at all. Expected: not "trapped" without corroboration. Measured: "trapped"."""
    out = P.classify(late=False, error=False, ref_digest="aa", done=None, console_trap=True,
                     unexpected_trace=0, timed_out=False)
    assert out != "trapped", "a TRAP line with zero corroborating trace entries is classified trapped"


@needs_qemu
def test_G3_sut_reported_trap_that_qemu_never_raised_counts_as_trapped(tgt, ref, tmp_path):
    """End to end: stop in HS just after hv_trap reads scause for a guest print ecall (cause 10)
    and flip bit 0 of the register holding it. The stand-in then prints
    "TRAP 000000000000000b ..." and halts, although no exception with cause 11 ever occurred:
    QEMU's -d int trace shows no exception at all after the injection. Expected (README's
    corroboration claim): not "trapped". Measured: "trapped"."""
    lo, size = tgt.syms["hv_trap"]
    csrr = P.find_insn(tgt.elf, lo, lo + size, lambda w: (w & 0xFFFFF07F) == 0x14202073)   # csrr rd, scause
    assert csrr is not None
    rd = (int.from_bytes(P.elf_read(tgt.elf, csrr, 4), "little") >> 7) & 31
    s = P.Session(P.SUT(kernel=tgt.elf), tmp_path / "s")
    try:
        _run_to(s, csrr + 4)
        st = s.state()
        reg = P.GPRS[rd - 1]
        assert st["mode"] == "HS" and s.rsp.read_reg(reg) == 10
        n0 = len(P.parse_trace(s.trace_text()))
        flip_reg_bit(s.rsp, reg, 0)
        s.resume()
        w = s.wait_outcome(20.0)
    finally:
        s.close()
    outcome, con, after = _classify_session(s, ref, n0, w)
    assert con["traps"] and con["traps"][0]["scause"] == 11
    assert not any(e["cause"] == 11 for e in after)                     # QEMU raised no such exception
    assert outcome != "trapped", (
        f"the SUT reported scause 11, which QEMU's trace never shows ({len(after)} trace entries after the "
        f"injection); classify() says {outcome}")


# ----------------------------------------------------------------------------
# Fake session: drives injection_run and reference_run without QEMU
# ----------------------------------------------------------------------------

class _FakeRSP:
    def read_reg(self, name):
        return 0x802004B6 if name == "pc" else 0

    def step(self):
        return b"T05"


class _FakeSession:
    """Scripted stand-in for proto.Session: console and trace text before and after resume."""
    script: dict = {}

    def __init__(self, sut, workdir, connect_timeout: float = 10.0):
        self.rsp = _FakeRSP()
        self.t_cont = None
        self.argv = ["fake"]
        self.resumed = False

    def start(self):
        self.t_cont = time.monotonic()

    def stop(self):
        return b"T02"

    def resume(self):
        self.resumed = True

    def console(self):
        return self.script["console_after" if self.resumed else "console_before"]

    def trace_text(self):
        return self.script["trace_after" if self.resumed else "trace_before"]

    def state(self):
        return {"pc": 0x802004B8, "priv": 1, "virt_priv_bit": 0, "virt_monitor": 1, "misa": 0x80000000001411AD,
                "has_h": True, "mode": "VS", "class": "workload"}

    def wait_outcome(self, timeout, poll=0.01):
        return {"timed_out": False, "exited": False, "wait_s": 0.0}

    def halt_check(self, gap=0.05):
        return self.script.get("halt", {"pc1": "0x8020033a", "pc2": "0x8020033a", "at_wfi": True, "halted": True})

    def close(self):
        pass


_ECALL_LINE = ("riscv_cpu_do_interrupt: hart:0, async:0, cause:000000000000000a, epc:0x{:016x}, "
               "tval:0x0000000000000000, desc=hypervisor_ecall\n")
_TARGET = P.Target(elf="fake.elf", sha256="0" * 64, rounds=60000,
                   syms={"buf": (0x80200638, 0x10000), "__guest_text_start": (0x80200380, 0),
                         "__guest_text_end": (0x802005B4, 0), "_start": (0x80200000, 0)})


def test_G4_asynchronous_interrupt_is_counted_as_an_exception(monkeypatch, tmp_path):
    """README: "trapped" means a TRAP line "or an exception in -d int after the injection whose
    (cause, epc) never occurs in the reference trace". injection_run does not look at the
    entry's async field, so a supervisor timer interrupt (async:1, cause 5) at a pc the reference
    never logged turns a wrong-digest run into "trapped". On this stand-in nothing raises
    interrupts; on any timer-driven SUT (Xvisor with a Linux guest) almost every run would be
    "trapped" or "survived". Expected: "sdc". Measured: "trapped"."""
    before = _ECALL_LINE.format(0x8020046E)
    _FakeSession.script = {
        "console_before": "BUF 0000000080200638 0000000000010000\n",
        "console_after": "BUF 0000000080200638 0000000000010000\nDONE 1111111111111111\n",
        "trace_before": before,
        "trace_after": before + "riscv_cpu_do_interrupt: hart:0, async:1, cause:0000000000000005, "
                                "epc:0x00000000802004b8, tval:0x0000000000000000, desc=s_timer\n",
    }
    monkeypatch.setattr(P, "Session", _FakeSession)
    monkeypatch.setattr(P, "inject", lambda rsp, model, choice, target: {"target": "reg:a3", "bit": 0, "old": "0x0",
                                                                         "new": "0x1", "owner": "mode-dependent"})
    ref = {"duration_s": 0.01, "digest": "daceebad032fbb25", "trace_pairs": [(10, 0x8020046E)]}
    rec = P.injection_run(P.SUT(kernel="fake.elf"), _TARGET, "gpr", seed=1, index=0, ref=ref,
                          workdir=tmp_path / "r", delay_frac=0.95, timeout_factor=3.0, max_steps=1)
    assert rec["trace_unexpected"][0]["async"] == 1
    assert rec["outcome"] == "sdc", f"an interrupt (async:1) made a wrong-digest run {rec['outcome']}"


# ----------------------------------------------------------------------------
# G5: a host stall is classified as a hang
# ----------------------------------------------------------------------------

class _StalledSession(P.Session):
    """A real session whose QEMU process the host stalls (SIGSTOP) right after the injection."""
    stall_s = 0.0

    def resume(self):
        super().resume()
        if not getattr(self, "_stalled", False):
            self._stalled = True
            pid = self.proc.pid
            os.kill(pid, signal.SIGSTOP)
            threading.Timer(self.stall_s, lambda: os.kill(pid, signal.SIGCONT)).start()


@needs_qemu
def test_G5_fault_free_run_stalled_by_the_host_is_classified_hang(tgt, ref, tmp_path, monkeypatch):
    """README class 8 names the risk ("a stall past the wall-clock timeout is classified hang");
    nothing in classify() or injection_run mitigates it: there is no progress check at the
    timeout (P lines, the `progress` variable, or an instruction count). Control run: the
    injection is a null fault (nothing is written), and the host stops the QEMU process for
    longer than the timeout, then lets it continue. The workload is fault-free and running at
    the halt check. Expected: not "hang". Measured: "hang"."""
    monkeypatch.setattr(P, "inject", lambda rsp, model, choice, target: {"target": "none (control)", "bit": None,
                                                                         "old": "", "new": "", "owner": "none"})
    timeout = max(3.0 * ref["duration_s"], ref["duration_s"] + 5.0)
    _StalledSession.stall_s = timeout + 0.5
    monkeypatch.setattr(P, "Session", _StalledSession)
    rec = P.injection_run(P.SUT(kernel=tgt.elf), tgt, "gpr", seed=3, index=0, ref=ref, workdir=tmp_path / "r",
                          delay_frac=0.05, timeout_factor=3.0, max_steps=1)
    assert rec["error"] is None and rec["timed_out"] and not rec["halt_check"]["halted"]
    assert rec["outcome"] != "hang", "a fault-free run that the host stalled is classified hang"


# ----------------------------------------------------------------------------
# G6: the reference run's independent checks do not gate the campaign
# ----------------------------------------------------------------------------

def _fake_reference(monkeypatch, tmp_path, p0_hash: str, halted: bool) -> dict:
    console = f"BUF 0000000080200638 0000000000010000\nP 0000000000000000 {p0_hash}\nDONE daceebad032fbb25\n"
    trace = _ECALL_LINE.format(0x8020046E)
    _FakeSession.script = {                       # reference_run never calls resume(): before == after
        "console_before": console, "console_after": console, "trace_before": trace, "trace_after": trace,
        "halt": {"pc1": "0x8020033a", "pc2": "0x8020033a" if halted else "0x802004b6", "at_wfi": halted,
                 "halted": halted},
    }
    monkeypatch.setattr(P, "Session", _FakeSession)
    return P.reference_run(P.SUT(kernel="fake.elf"), _TARGET, tmp_path / "ref")


def test_G6_reference_with_wrong_round0_hash_is_accepted(monkeypatch, tmp_path):
    """README: the Python round-0 model "shares no code with QEMU or the compiler output" and
    "every reference run checks it"; the independence section lists "Whether a run started"
    among the classes the sharing cannot hide because of it. reference_run records
    round0_matches but `ok` ignores it, and main() then runs the campaign. Expected: ok False
    when the console's P 0 hash differs from the model. Measured: ok True."""
    r = _fake_reference(monkeypatch, tmp_path, p0_hash="0000000000000000", halted=True)
    assert r["round0_matches"] is False
    assert not r["ok"], "a reference run whose round-0 hash contradicts the independent model is accepted"


def test_G6_reference_whose_halt_check_says_running_is_accepted(monkeypatch, tmp_path):
    """README: the halt check "is calibrated on every reference run, where it must say halted".
    `ok` ignores halt_check_after_done, so a failed positive control does not stop the campaign,
    and every later "no-valid-done" sdc verdict rests on an uncalibrated check. Expected: ok
    False. Measured: ok True."""
    r = _fake_reference(monkeypatch, tmp_path, p0_hash=f"{P.expected_round0()[1]:016x}", halted=False)
    assert r["round0_matches"] is True and r["halt_check_after_done"]["halted"] is False
    assert not r["ok"], "a reference run whose halt-check positive control failed is accepted"


# ----------------------------------------------------------------------------
# G7: single-stepping after the stop moves the guest's clock
# ----------------------------------------------------------------------------

@needs_qemu
def test_G7_single_steps_advance_guest_time_by_milliseconds(tgt, tmp_path):
    """Proposal section 1: "QEMU stops all harts, so the hypervisor runs no code during an
    injection and cannot observe it as an event." While the VM is stopped, mtime does not move
    (checked first). But proto single-steps up to 63 instructions after the stop, and each step
    restarts the VM clock: mtime advances by the host time of the step round trips, not by what
    63 instructions take. Gate 1's SUT reads time and takes timer interrupts (QEMU's default
    single-step flags also hold off interrupts and timers while stepping [unverified: from memory
    of QEMU's gdbstub]), so the injector perturbs it beyond the flipped bit. The README's
    independence section does not list this. Expected: under 1,000 ticks (0.1 ms) for 63
    instructions. Measured 2026-12-02: 38,097 ticks (3.8 ms) in 18 ms of stepping."""
    s = P.Session(P.SUT(kernel=tgt.elf), tmp_path / "s")
    try:
        _run_to_p0_print(s, tgt)
        r = s.rsp
        m0 = _mtime(r)
        time.sleep(0.3)
        m1 = _mtime(r)
        assert m1 == m0, "control: the clock should not advance while the VM is stopped"
        for _ in range(63):
            r.step()
        m2 = _mtime(r)
    finally:
        s.close()
    assert m2 - m1 < 1000, f"63 single steps advanced mtime by {m2 - m1} ticks ({(m2 - m1) / 1e4:.2f} ms at 10 MHz)"


# ----------------------------------------------------------------------------
# G8: M-mode injections share the hypervisor line
# ----------------------------------------------------------------------------

def test_G8_firmware_and_hypervisor_injections_share_one_line():
    """D-exp-framework-01: "HS-mode injections go to a third report line, 'hypervisor resilience
    (investigation)', with its own interval." mode_class puts M (OpenSBI) in the same line, so
    the line's interval mixes firmware and hypervisor faults; in the README's demonstration the
    "hypervisor/firmware" line held 4 runs, all M mode during OpenSBI boot, none HS. Expected:
    separate classes for M and HS. Measured: both "hypervisor-firmware"."""
    assert P.mode_class("M") != P.mode_class("HS")


# ----------------------------------------------------------------------------
# G9: PhyMemMode is system-physical, not guest-physical
# ----------------------------------------------------------------------------

ROOT, L1, L0, SPA2, PAGE = 0x80600000, 0x80604000, 0x80605000, 0x80700000, 0x80201000   # PAGE lies inside buf


def _g_stage_remap(r) -> None:
    """Sv39x4 G-stage table: guest-physical 0x80200000-0x803fffff identity, except PAGE, which
    maps to system-physical SPA2 holding an exact copy of PAGE. Leaves are V|R|W|X|U|A|D (U=1, as
    the H extension requires for G-stage leaves)."""
    r.phys_mode(True)
    try:
        for off in range(0, 4096, 1024):
            r.write_mem(SPA2 + off, r.read_mem(PAGE + off, 1024))
        r.write_mem(ROOT + 8 * ((PAGE >> 30) & 0x7FF), (((L1 >> 12) << 10) | 0x1).to_bytes(8, "little"))
        r.write_mem(L1 + 8 * ((PAGE >> 21) & 0x1FF), (((L0 >> 12) << 10) | 0x1).to_bytes(8, "little"))
        base = PAGE & ~0x1FFFFF
        ents = b"".join(((((SPA2 if base + i * 4096 == PAGE else base + i * 4096) >> 12) << 10) | 0xDF)
                        .to_bytes(8, "little") for i in range(512))
        for off in range(0, 4096, 1024):
            r.write_mem(L0 + off, ents[off:off + 1024])
    finally:
        r.phys_mode(False)
    r.write_reg("hgatp", (8 << 60) | (ROOT >> 12))
    assert r.read_reg("hgatp") >> 60 == 8


def _remapped_run(tgt, workdir, flip_addr: int | None) -> str | None:
    s = P.Session(P.SUT(kernel=tgt.elf), workdir)
    try:
        _run_to_p0_print(s, tgt)
        assert s.state()["mode"] == "VS"
        _g_stage_remap(s.rsp)
        if flip_addr is not None:
            flip_mem_bit(s.rsp, flip_addr, 0)                 # the `mem` model's write path
        s.resume()
        assert not s.wait_outcome(20.0)["timed_out"]
    finally:
        s.close()
    return P.parse_console(s.console())["done"]


@needs_qemu
def test_G9_phymemmode_flip_misses_guest_memory_under_g_stage(tgt, ref, tmp_path):
    """README ("With it on, m/M read and write guest-physical memory"), rsp.flip_mem_bit
    ("guest-physical paddr") and proposal section 2 say Qqemu.PhyMemMode:1 reaches guest-physical
    memory. It reaches QEMU's system-physical address space, which equals guest-physical here only
    because the stand-in runs with hgatp = Bare. Setup, at the guest's P 0 print: a G-stage table
    maps one page of buf (guest-physical PAGE) to system-physical SPA2, which holds an exact copy.
    Controls: with no flip the guest still produces the reference digest; a flip at SPA2 changes
    it (the guest reads through the G-stage table). Then the `mem` model's write, a PhyMemMode flip
    at guest-physical PAGE + 0x100, leaves the guest's digest at the reference: the flip landed in
    memory the guest no longer maps. Under Xvisor that memory can be the hypervisor's own.
    Expected (documented claim): the digest changes. Measured 2026-12-02: reference digest.
    [Details of an unresolved upstream issue are kept in the project's private repository.]"""
    assert _remapped_run(tgt, tmp_path / "none", None) == ref["digest"]
    assert _remapped_run(tgt, tmp_path / "spa2", SPA2 + 0x100) != ref["digest"]
    done = _remapped_run(tgt, tmp_path / "gpa", PAGE + 0x100)
    assert done != ref["digest"], (f"PhyMemMode flip at guest-physical {PAGE + 0x100:#x} did not reach the guest "
                                   f"(guest digest {done} = reference); it hit system-physical {PAGE + 0x100:#x}")


# ----------------------------------------------------------------------------
# G10: the halt check's pc comparison does not tell a running hart from a halted one
# ----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def tgt_long(tmp_path_factory):
    return P.build_target(tmp_path_factory.mktemp("rv_g1_long"), rounds=120000)


@needs_qemu
def test_G10_pc_samples_are_equal_on_a_running_hart(tgt_long, tmp_path):
    """Proposal section 3.1: "the harts stop retiring guest instructions, checked by two gdbstub
    samples of the pc, separated in time"; README: "Halted means two pc samples 50 ms apart were
    equal" (plus the wfi test). A gdbstub stop lands at a translation-block boundary, so on a
    running guest both samples usually land on the hot loop's head. Expected: the pc comparison
    separates a running hart from a halted one (equal in under half of the checks on a running
    guest). Measured 2026-12-02: equal in 39 of 42 checks before DONE; the verdict there was
    right only because at_wfi was false. On an idle SUT that sits in a wfi loop between timer
    interrupts both halves say "halted" [reasoned]."""
    s = P.Session(P.SUT(kernel=tgt_long.elf), tmp_path / "s")
    eq = tot = 0
    try:
        s.start()
        time.sleep(0.1)
        while tot < 25:
            hc = s.halt_check()
            c = s.console()
            if "DONE " in c or "TRAP " in c:
                break
            assert not hc["halted"]
            tot += 1
            eq += hc["pc1"] == hc["pc2"]
            s.resume()
            time.sleep(0.005)
    finally:
        s.close()
    assert tot >= 8, f"only {tot} checks before DONE; the workload is too short on this host"
    assert eq / tot < 0.5, f"pc1 == pc2 in {eq}/{tot} halt checks on a running guest"


# ----------------------------------------------------------------------------
# G11: the prototype's ownership region map does not match the prototype's ELF
# ----------------------------------------------------------------------------

@needs_qemu
def test_G11_prototype_region_map_leaves_the_workload_buffer_unclassified(tgt):
    """ownership.prototype_regions builds the bare-metal target's map from the symbols
    guest_start/guest_end, hyp_start/hyp_end and vcpu_save_start/vcpu_save_end. The target's
    link.ld defines none of them (it has __guest_text_start/_end, buf, hv_stack_top, ...), so the
    map holds only the OpenSBI region and the workload's buffer, guest RAM by rule M1, is
    "unclassified" and would be excluded from every rate. (The stand-in also interleaves owners:
    HS rodata lies between guest text and the guest's .bss, and the HS stack, whose top frame is
    the guest's save area under M2, lies between the guest's .bss and the guest stack, so no
    contiguous "guest-image" region exists.) Expected: guest. Measured: unclassified."""
    from sq0h.gate1 import ownership as O
    syms = {n: v for n, (v, _) in P.elf_symbols(tgt.elf).items()}
    o = O.classify_memory(tgt.buf[0] + 0x100, O.prototype_regions(syms))
    assert o.owner == O.GUEST, f"buf+0x100 classified {o.owner}: {o.basis}"


# ----------------------------------------------------------------------------
# G12: records do not carry the D-05 fields the proposal says they carry
# ----------------------------------------------------------------------------

def test_G12_injection_record_lacks_owner_and_ownership_basis(monkeypatch, tmp_path):
    """Proposal section 7 (c76d6e7): "Each record carries owner, ownership_basis and the mode at
    the stop, the last as context only"; D-exp-framework-05: "mode is no longer a classifier".
    injection_run's record has no ownership_basis, its class comes from mode_class(mode), and a
    gpr record's owner is "mode-dependent". Expected: an owner from the D-05 table and its basis.
    Measured: neither."""
    console = "BUF 0000000080200638 0000000000010000\n"
    _FakeSession.script = {"console_before": console, "console_after": console + "DONE daceebad032fbb25\n",
                           "trace_before": "", "trace_after": ""}
    monkeypatch.setattr(P, "Session", _FakeSession)
    monkeypatch.setattr(P, "flip_reg_bit", lambda rsp, name, bit: (0, 1 << bit))
    ref = {"duration_s": 0.01, "digest": "daceebad032fbb25", "trace_pairs": []}
    rec = P.injection_run(P.SUT(kernel="fake.elf"), _TARGET, "gpr", seed=1, index=0, ref=ref,
                          workdir=tmp_path / "r", delay_frac=0.95, timeout_factor=3.0, max_steps=1)
    owner = rec.get("injection", {}).get("owner")
    assert "ownership_basis" in rec or "ownership_basis" in rec.get("injection", {}), (
        f"record has no ownership_basis; owner {owner!r}, class {rec.get('class')!r} from mode {rec.get('mode')!r}")


# ----------------------------------------------------------------------------
# G13: CSR names through the gdbstub do not have a mode-independent owner
# ----------------------------------------------------------------------------

@needs_qemu
def test_G13_gdbstub_stvec_at_a_vs_stop_is_the_guests_register(tgt, tmp_path):
    """ownership.py R2: CSRs are classified "by the tables above, independent of mode", and
    stvec, sscratch, sstatus, ... are hypervisor-owned "(with V=0 these are the hypervisor's
    own)". The injector reaches CSRs only through QEMU's gdbstub (D-exp-framework-02). At a VS
    stop the gdbstub's `stvec` and `sscratch` read the guest's VS copies (0 here: the guest never
    sets them), not the stand-in's stvec (hv_trap_entry) and sscratch (hv_stack_top), which the
    gdbstub shows only after the hart enters HS. So a CSR flip of `stvec` at a VS stop changes
    guest state. Expected: not hypervisor. Measured: hypervisor. (No CSR fault model exists yet;
    this bites when one is added.)"""
    from sq0h.gate1 import ownership as O
    s = P.Session(P.SUT(kernel=tgt.elf), tmp_path / "s")
    try:
        r = s.rsp
        _run_to_p0_print(s, tgt)
        mode_vs = s.state()["mode"]
        vs_view = r.read_reg("stvec")
        r.step()                                                   # the ecall: trap into HS
        mode_hs = s.state()["mode"]
        hs_view = r.read_reg("stvec")
    finally:
        s.close()
    assert (mode_vs, mode_hs) == ("VS", "HS")
    assert hs_view == tgt.syms["hv_trap_entry"][0] and vs_view != hs_view   # the name reaches different state
    o = O.classify_register("stvec", mode_vs)
    assert o.owner != O.HYPERVISOR, (f"gdbstub stvec at a VS stop reads {vs_view:#x} (the guest's vstvec), "
                                     f"not the hypervisor's {hs_view:#x}; ownership says {o.owner}: {o.basis}")
