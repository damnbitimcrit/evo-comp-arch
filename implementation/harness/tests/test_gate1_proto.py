"""Tests of the Gate 1 injector prototype (sq0h/gate1/proto.py).

Pure helpers run everywhere. The integration tests need qemu-system-riscv64,
riscv64-linux-gnu-gcc and OpenSBI's fw_jump.bin, and are skipped without them:
- one QEMU boot, two injections: a memory bit flip in the workload buffer through
  Qqemu.PhyMemMode (read back through both memory modes), then a positive control
  for the text path: bit 6 of the hot loop's `mul` turns it into a SYSTEM-opcode
  encoding that no extension defines, so the hart must trap at exactly that address,
  which shows a gdbstub write to guest text reaches the executing code (TCG
  invalidated its translation), as seen on the console and in QEMU's trap trace;
- the CLI with --runs 2 (three QEMU boots: reference plus two injections).
"""
import json
import os
import shutil
import time

import pytest

from sq0h.gate1 import proto as P
from sq0h.gate1.rsp import RSPError, flip_mem_bit

HAVE_QEMU = (shutil.which(P.QEMU) is not None and shutil.which(P.CROSS_CC) is not None
             and os.path.exists(P.OPENSBI_FW_JUMP))
needs_qemu = pytest.mark.skipif(not HAVE_QEMU, reason="qemu-system-riscv64, riscv64 gcc or OpenSBI fw_jump absent")


# ----------------------------------------------------------------------------
# pure helpers
# ----------------------------------------------------------------------------

def test_decode_mode_table():
    assert P.decode_mode(3, 0, True) == "M"
    assert P.decode_mode(3, None, True) == "M"
    assert P.decode_mode(1, 0, True) == "HS"
    assert P.decode_mode(1, 1, True) == "VS"
    assert P.decode_mode(0, 1, True) == "VU"
    assert P.decode_mode(0, 0, True) == "U"
    assert P.decode_mode(1, None, True) == "S?"
    assert P.decode_mode(0, None, True) == "U?"
    assert P.decode_mode(1, None, False) == "S"
    assert P.decode_mode(1 | 4, None, True) == "VS"          # debug-spec V bit in priv, if a QEMU sets it
    assert P.decode_mode(2, 0, True) == "reserved"


def test_mode_class_never_puts_hs_or_m_in_the_workload_line():
    assert P.mode_class("VS") == P.mode_class("VU") == "workload"
    assert P.mode_class("M") == P.mode_class("HS") == "hypervisor-firmware"
    for m in ("S?", "U?", "U", "S", "reserved"):
        assert P.mode_class(m) == "unclassified"


def test_classify_rules():
    kw = dict(late=False, error=False, ref_digest="aa", done=None, console_trap=False, unexpected_trace=0,
              timed_out=False)
    assert P.classify(**{**kw, "late": True, "done": "aa"}) == "late"
    assert P.classify(**{**kw, "error": True}) == "other"
    assert P.classify(**{**kw, "done": "aa"}) == "survived"
    assert P.classify(**{**kw, "done": "aa", "unexpected_trace": 1}) == "survived"   # masked; trap recorded
    assert P.classify(**{**kw, "done": "bb"}) == "sdc"
    assert P.classify(**{**kw, "done": "bb", "unexpected_trace": 2}) == "trapped"
    assert P.classify(**{**kw, "console_trap": True}) == "trapped"
    assert P.classify(**{**kw, "timed_out": True}) == "hang"
    assert P.classify(**{**kw, "timed_out": True, "halted": True}) == "sdc"            # malformed or no DONE
    assert P.classify(**{**kw, "timed_out": True, "halted": True, "unexpected_trace": 1}) == "trapped"
    assert P.classify(**kw) == "other"                                                # QEMU exited


def test_parse_console_and_trace():
    con = ("OpenSBI\nBUF 0000000080200638 0000000000010000\nP 0000000000000000 97d88bfcdc9111e5\n"
           "TRAP 0000000000000005 00000000802004b6 0000000088000000 0000000000000000 VS\n")
    c = P.parse_console(con)
    assert c["buf"] == (0x80200638, 0x10000) and c["done"] is None
    assert c["traps"] == [{"scause": 5, "sepc": 0x802004B6, "stval": 0x88000000, "htval": 0, "mode": "VS"}]
    assert c["progress"] == [(0, "97d88bfcdc9111e5")]
    assert P.parse_console("DONE daceebad032fbb25\n")["done"] == "daceebad032fbb25"
    fw = ("system_opcode_insn: Invalid opcode for CSR read/write instruction"
          "TRAP 0000000000000002 00000000802004bc 0000000002b706f3 0000000000000000 VS\n")
    assert P.parse_console(fw)["traps"][0]["sepc"] == 0x802004BC                       # measured console
    assert P.parse_console("DONE daceebad032fbb25 trailing\n")["done"] is None
    t = P.parse_trace("riscv_cpu_do_interrupt: hart:0, async:0, cause:000000000000000a, "
                      "epc:0x00000000802005ae, tval:0x0000000000000000, desc=hypervisor_ecall\n"
                      "Invalid read at addr 0x0\n")
    assert t == [{"hart": 0, "async": 0, "cause": 10, "epc": 0x802005AE, "tval": 0, "desc": "hypervisor_ecall"}]


def test_expected_round0_matches_measured_console():
    # The P 0 line of the reference run on QEMU 8.2.2 [measured 2026-12-02]; the
    # Python model is written from wl.c, independently of QEMU.
    buf, h0 = P.expected_round0()
    assert len(buf) == 8192 and buf[0] == 0xDC1B77AE0BF34DAD          # bytes ad 4d f3 0b ... read via PhyMemMode
    assert f"{h0:016x}" == "97d88bfcdc9111e5"


def test_summary_intervals_and_class_separation():
    runs = ([{"outcome": "survived", "class": "workload", "mode": "VS"}] * 7
            + [{"outcome": "sdc", "class": "workload", "mode": "VS"}] * 3
            + [{"outcome": "trapped", "class": "hypervisor-firmware", "mode": "HS"}]
            + [{"outcome": "late", "class": "hypervisor-firmware", "mode": "HS"}])
    s = P.summarize(runs)
    w = s["classes"]["workload"]
    assert w["n"] == 10 and w["outcomes"]["sdc"]["k"] == 3
    assert 0.06 < w["outcomes"]["sdc"]["lo"] < 0.07 and 0.65 < w["outcomes"]["sdc"]["hi"] < 0.66
    assert s["classes"]["hypervisor-firmware"]["n"] == 1 and s["late"] == 1
    assert "Clopper-Pearson" in P.format_summary(s, "mem")


# ----------------------------------------------------------------------------
# integration
# ----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def target_long(tmp_path_factory):
    return P.build_target(tmp_path_factory.mktemp("g1long"), rounds=120000)


@pytest.fixture(scope="module")
def target_short(tmp_path_factory):
    return P.build_target(tmp_path_factory.mktemp("g1short"), rounds=20000)


def _is_mul(w):
    return (w & 0x7F) == 0x33 and (w >> 25) == 1 and ((w >> 12) & 7) == 0


@needs_qemu
def test_one_boot_two_injections(target_long, tmp_path):
    t = target_long
    assert t.syms["_start"][0] == 0x80200000                       # nothing ahead of the entry (link.ld)
    g0, g1 = t.guest_text
    mul = P.find_insn(t.elf, g0, g1, _is_mul)
    assert mul is not None
    s = P.Session(P.SUT(kernel=t.elf), tmp_path / "s")
    try:
        r = s.rsp
        assert r.features["org.gnu.gdb.riscv.virtual"] == ["priv"]
        assert r.phys_mode_query() == b"0"
        s.start()
        time.sleep(0.3)
        hc = s.halt_check()                                          # leaves the machine stopped
        assert not hc["halted"], hc                                  # negative control: guest running
        assert P.parse_console(s.console())["done"] is None, "workload ended before the first stop"
        st = s.state()
        region = t.region(st["pc"])
        assert st["mode"] == P.REGION_MODE[region]                  # QEMU's mode agrees with the code layout
        if st["mode"] == "VS":
            assert st["priv"] == 1 and st["virt_monitor"] == 1      # V only from the monitor on 8.2.2
        # injection 1: a bit in the buffer, guest-physical
        addr = t.buf[0] + 0x1234
        old, new = flip_mem_bit(r, addr, 3)
        assert new == old ^ 8
        assert r.read_mem(addr, 1)[0] == new                         # virtual mode agrees (identity maps)
        s.resume()
        time.sleep(0.05)
        s.stop()
        # injection 2: positive control on the text path
        lines_before = len(P.parse_trace(s.trace_text()))
        old, new = flip_mem_bit(r, mul, 6)
        assert old & 0x7F == 0x33 and new & 0x7F == 0x73
        s.resume()
        w = s.wait_outcome(10.0)
        assert not w["timed_out"]
    finally:
        s.close()
    con = P.parse_console(s.console())
    assert con["done"] is None and len(con["traps"]) == 1
    trap = con["traps"][0]
    assert trap["sepc"] == mul and trap["scause"] in (2, 22) and trap["mode"] == "VS"
    after = P.parse_trace(s.trace_text())[lines_before:]
    assert any(e["epc"] == mul and e["cause"] == trap["scause"] for e in after)


@needs_qemu
def test_cli_two_runs(target_short, tmp_path):
    out = tmp_path / "out"
    rc = P.main(["--runs", "2", "--seed", "7", "--model", "gpr", "--out", str(out), "--elf", target_short.elf])
    assert rc == 0
    runs = [json.loads(l) for l in (out / "runs.jsonl").read_text().splitlines()]
    assert len(runs) == 2
    for r in runs:
        assert r["outcome"] in P.OUTCOMES + ("late",)
        if r["outcome"] != "late":
            assert r["error"] is None
            for k in ("seed", "delay_s", "steps", "pc", "priv", "virt_monitor", "mode", "class", "injection"):
                assert k in r, k
            for k in ("target", "bit", "old", "new"):
                assert k in r["injection"], k
            assert r["region_mode_consistent"]
    summ = json.loads((out / "summary.json").read_text())
    assert summ["meta"]["reference"]["ok"] and summ["meta"]["reference"]["round0_matches"]
    assert summ["meta"]["reference"]["halt_check_after_done"]["halted"]               # positive control
    assert summ["summary"]["n_runs"] == 2


def test_session_reports_missing_qemu(tmp_path):
    sut = P.SUT(kernel="/nonexistent.elf", qemu="/nonexistent/qemu-system-riscv64")
    with pytest.raises((RSPError, OSError)):
        P.Session(sut, tmp_path / "x", connect_timeout=1.0)
