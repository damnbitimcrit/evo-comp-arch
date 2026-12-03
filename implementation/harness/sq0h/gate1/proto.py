"""Gate 1 injector prototype: single-bit faults through QEMU's gdbstub on the bare-metal target.

    python3 -m sq0h.gate1.proto --runs N --seed S --model {gpr,mem,text} [--arm {supervisor,control}] [--out DIR]
    python3 -m sq0h.gate1.proto --probe

What it does (proposal architecture/proposals/2026-11-30-exp-framework-gate1-harness-interface.md,
section 2; owner decisions D-exp-framework-01, -02 and -05; review
docs/reviews/gate1-injector.md, findings G1-G13, N1-N3):
1. builds baremetal/ (HS-mode stand-in + VS-mode workload) unless --elf is given;
2. one fault-free reference run, which gates the campaign (G6): it must print
   exactly one DONE and no TRAP, its round-0 hash must match the Python model,
   the halt check must say "running" mid-run (negative control) and "halted"
   after DONE (positive control). It records the full console (G2), the trace's
   (cause, epc) pairs and the virtual time at the halt path's first wfi;
3. N injection runs, each in a fresh QEMU started paused (-S) with the gdbstub
   on a unix socket, the console in a file, `-d int,guest_errors -D <file>` as a
   trap trace written by QEMU, and `-icount shift=0,sleep=off` (deterministic
   virtual time: one ns per instruction while the hart runs). Per run:
   continue, sleep a seeded delay, stop (0x03), single-step a seeded number of
   instructions (0 .. --max-steps - 1), read pc, `priv`, V, the virtual clock
   and the guest's `progress`, classify the target's OWNER (ownership.py), flip
   one bit, continue, classify the outcome.

Why icount (G7, G5). Without it each single step restarts QEMU's virtual clock
for the step's host round trip: 63 steps advanced mtime by 40,053 ticks (4.0 ms)
[measured 2026-12-02]. With `-icount shift=0` virtual time advances one ns per
executed instruction and not at all while stopped: 63 steps advanced mtime by 1
tick [measured]. It also makes the hang timeout a virtual-time budget, so a
host stall is not a hang. Cost: the workload ran 2.9x slower in wall time
(1.13 s against 0.39 s for 20,000 rounds) [measured once; vehicle cost].
`sleep=off` because with `sleep=on` an idle (halted) hart's clock still advances
in real time (+10.2 M ns over a 50 ms gap [measured]), which defeats a
counter-based halt check; with `sleep=off` it stays fixed (delta 0 [measured]).

Why the steps: under TCG a stop request takes effect only at a translation-block
boundary, so without them every stop in the hot loop lands on the loop head;
the steps spread the injection point over the block's instructions. Each step
costs one ns of virtual time under icount; `steps_vclock_delta_ns` records it.

Ownership (D-exp-framework-05; G1, G8, G9, G11-G13). Every record carries
`owner`, `line`, `ownership_basis`, the short `class` of its line, and the mode
at the stop as context (`mode`, `mode_class`). Mode is not a classifier:
- `gpr`: ownership.classify_register with the pc, V, the stand-in's decoded
  trap path and whether any HS or guest code has started (R1a/R1b);
- `mem`/`text`: the guest-physical target is translated through the G-stage
  (rsp.g_stage_translate; G9), the system-physical byte is classified against
  the region map from the ELF's symbols (G11), and a guest-owned target must be
  LIVE at the instant (`mem`: the buffer is filled, i.e. the BUF line has been
  printed; `text`: guest code has started). A pre-live target is excluded
  (reason `pre-live`) and counted, never dropped.
Lines: `workload` (guest, the Gate 1 recovery line), `hypervisor`, `firmware`
(G8: separate from HS), and the coverage gaps `shared` and `unclassified`.

Outcomes, first match wins (`classify`):
  pre-injection-trap  TRAP on the console at the stop, before any injection: a
               fault-free failure; excluded, reported as an anomaly
  late         DONE already on the console at the stop; excluded
  other        harness error, or the evidence does not decide; excluded
  inconclusive the wall-clock cap passed while the virtual-time budget was not
               spent (host stall, G5); excluded
  survived     the FULL console equals the fault-free reference (every BUF, P
               and DONE line, in order, exactly one DONE; G2)
  trapped      QEMU's trace shows, after the injection, a synchronous exception
               (async 0; G4) whose (cause, epc) never occurs in the reference,
               or one that corroborates a TRAP line of the SUT (same cause and
               epc, matched per occurrence). The SUT's TRAP line alone is never
               enough (G3): uncorroborated lines are counted as disagreements
  sdc          no trapped evidence, and: a DONE with a different digest
               (`wrong-digest`), a DONE with the reference digest but other
               output different (`wrong-output`), or the hart halted without a
               valid DONE (`no-valid-done`, an omission)
  reset        QEMU exited with status 0 (a guest-requested reset or power-off
               under -no-reboot): a failure to survive, counted in the line
  hang         the hart is still running after the virtual-time budget
               (timeout factor x the reference's virtual duration) (G5)
"Halted" needs two independent signals to agree (G10): the icount virtual
clock did not advance over a 50 ms running gap, and a single step does not
complete (proto.Session.halt_check). The digests are unkeyed (FNV-1a in the
workload, SHA-256 of the console here): they detect accidental differences,
which is this fault model, not deliberate modification.

Fixed: QEMU virt, rv64 with h=true, 1 hart, 128 MiB, OpenSBI fw_jump, icount
shift 0; one fault per run; seeded numpy generator per run
(SeedSequence([seed, run]), independent of --arm, so the same seed gives the same
delay fraction and step count for every model and arm, and the same register or
offset and bit for the same model). Free: --runs, --seed, --model, --arm,
--rounds, --delay-frac, --max-steps, --timeout-factor, --out.

The seed does NOT reproduce the stop instant (N2): the delay is wall-clock, so
the pc, mode, owner and outcome of a run can differ between two runs of the same
seed. Each record holds the actual pc, mode and virtual time at the injection.
This caveat is printed by the CLI and stored in summary.json.

Arms (attribution.py). `--arm control` is the no-supervisor control. On this
target the HS stand-in has no recovery at all, so the two arms are the SAME
system (same ELF, same QEMU command): survival in either is masking. The
control arm here measures the masking baseline and the pairing noise.

Sample sizes: N is fixed before the first run; nothing stops early. Each class's
count is random (it depends on where the stop lands), so its intervals are
conditional on that count. Clopper-Pearson intervals from sq0h.stats.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from sq0h.gate1 import ownership as O
from sq0h.gate1.rsp import (RSP, RSPError, flip_mem_bit, flip_reg_bit, g_stage_translate,  # noqa: F401
                            read_guest_phys)
from sq0h.stats import proportion_ci, zero_failure_sample_size

HERE = Path(__file__).resolve().parent
BAREMETAL = HERE / "baremetal"
OPENSBI_FW_JUMP = "/usr/lib/riscv64-linux-gnu/opensbi/generic/fw_jump.bin"
QEMU = "qemu-system-riscv64"
CROSS_CC = "riscv64-linux-gnu-gcc"
ICOUNT = "shift=0,sleep=off"
INT64_MAX = (1 << 63) - 1

WFI = 0x10500073
GPRS = ["ra", "sp", "gp", "tp", "t0", "t1", "t2", "fp", "s1", "a0", "a1", "a2", "a3", "a4", "a5",
        "a6", "a7", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11", "t3", "t4", "t5", "t6"]
MODELS = ("gpr", "mem", "text")
ARMS = ("supervisor", "control")
#: Outcomes counted in a line's rates.
OUTCOMES = ("survived", "sdc", "trapped", "hang", "reset", "other")
RATE_OUTCOMES = ("survived", "sdc", "trapped", "hang", "reset")
#: Outcome -> exclusion reason (kept out of every rate, never dropped).
EXCLUDED_OUTCOMES = {"late": "late", "pre-injection-trap": "pre-injection-trap", "other": "other",
                     "inconclusive": "inconclusive-host-stall"}
CLASS_OF_OWNER = {O.GUEST: "workload", O.HYPERVISOR: "hypervisor", O.FIRMWARE: "firmware", O.SHARED: "shared",
                  O.UNCLASSIFIED: "unclassified"}
CLASSES = ("workload", "hypervisor", "firmware", "shared", "unclassified")
LINE_CLASSES = ("workload", "hypervisor", "firmware")
CLASS_TITLE = {"workload": "Gate 1 recovery line (guest-owned state)",
               "hypervisor": "hypervisor resilience (investigation; hypervisor-owned state)",
               "firmware": "firmware resilience (M-mode firmware state)",
               "shared": "coverage gap: shared state",
               "unclassified": "coverage gap: unclassified"}
CAVEATS = [
    "seed: fixes the delay fraction, step count, target and bit, not the stop instant (the delay is wall-clock); "
    "pc, mode, owner and virtual time at the injection are recorded per run and are the ground truth",
    "host: the delay is a fraction of one reference run's wall duration, so the stop distribution follows host "
    "speed; the host load is recorded, not controlled",
    "target: the HS stand-in has no recovery: 'survived' means the fault was masked, not recovered",
    "arms: on this target the supervisor and control arms are the same system (same ELF, same QEMU command)",
    "zero counts: k = 0 is not a zero probability; its one-sided upper bound and population are printed",
]

# DONE and TRAP are not anchored to the start of a line: OpenSBI writes to the same UART
# and its illegal-instruction diagnostic ("system_opcode_insn: Invalid opcode for CSR
# read/write instruction") has no newline, so the target's TRAP line follows it on the
# same line [measured 2026-12-02].
_DONE = re.compile(r"DONE ([0-9a-f]{16})[ \t\r]*$", re.M)
_TRAP = re.compile(r"TRAP ([0-9a-f]{16}) ([0-9a-f]{16}) ([0-9a-f]{16}) ([0-9a-f]{16}) (VS|VU|HS|U)"
                   r"[ \t\r]*$", re.M)
_BUF = re.compile(r"^BUF ([0-9a-f]{16}) ([0-9a-f]{16})\s*$", re.M)
_P = re.compile(r"^P ([0-9a-f]{16}) ([0-9a-f]{16})\s*$", re.M)
_SUT_LINE = re.compile(r"(^BUF |^P |DONE |TRAP )", re.M)
_INT = re.compile(r"riscv_cpu_do_interrupt: hart:(\d+), async:(\d), cause:([0-9a-f]+), "
                  r"epc:0x([0-9a-f]+), tval:0x([0-9a-f]+), desc=(\S+)")
_V = re.compile(r"^\s*V\s*=\s*(\d)\s*$", re.M)


# ----------------------------------------------------------------------------
# Small pure helpers (unit-testable)
# ----------------------------------------------------------------------------

def decode_mode(priv: int, virt: int | None, has_h: bool) -> str:
    """Hart mode from QEMU's `priv` register and the virtualization bit.

    priv bits 1:0 are the privilege level; bit 2, if set, is taken as V (the
    debug spec's encoding; QEMU 8.2.2 leaves it clear, README.md)."""
    level = priv & 3
    if (priv >> 2) & 1:
        virt = 1
    if level == 3:
        return "M"
    if level == 2:
        return "reserved"
    if not has_h:
        return "S" if level == 1 else "U"
    if virt is None:
        return "S?" if level == 1 else "U?"
    if level == 1:
        return "VS" if virt else "HS"
    return "VU" if virt else "U"


def mode_class(mode: str) -> str:
    """The line a mode would map to under a mode rule. CONTEXT ONLY: records
    are classified by ownership (D-exp-framework-05). M and HS are separate (G8)."""
    if mode in ("VS", "VU"):
        return "workload"
    if mode == "HS":
        return "hypervisor"
    if mode == "M":
        return "firmware"
    return "unclassified"


def parse_trace(text: str) -> list[dict]:
    out = []
    for m in _INT.finditer(text):
        out.append({"hart": int(m.group(1)), "async": int(m.group(2)), "cause": int(m.group(3), 16),
                    "epc": int(m.group(4), 16), "tval": int(m.group(5), 16), "desc": m.group(6)})
    return out


def parse_console(text: str) -> dict:
    """`done` is the last well-formed DONE digest (kept for compatibility);
    survival uses the full console (`output_digest`), not `done` alone (G2)."""
    done = _DONE.findall(text)
    traps = [{"scause": int(a, 16), "sepc": int(b, 16), "stval": int(c, 16), "htval": int(d, 16), "mode": e}
             for a, b, c, d, e in _TRAP.findall(text)]
    buf = _BUF.search(text)
    return {"done": done[-1] if done else None, "n_done": len(done), "traps": traps,
            "buf": (int(buf.group(1), 16), int(buf.group(2), 16)) if buf else None,
            "progress": [(int(r, 16), h) for r, h in _P.findall(text)],
            "output_digest": output_digest(text)}


def output_digest(console: str) -> str:
    """SHA-256 of the whole console text (unkeyed: accidental differences only)."""
    return hashlib.sha256(console.encode("ascii", errors="replace")).hexdigest()


def first_difference(a: str, b: str) -> dict | None:
    la, lb = a.splitlines(), b.splitlines()
    for i in range(max(len(la), len(lb))):
        x = la[i] if i < len(la) else None
        y = lb[i] if i < len(lb) else None
        if x != y:
            return {"line": i, "run": x, "reference": y, "run_lines": len(la), "reference_lines": len(lb)}
    return None


def classify(*, late: bool, error: bool, ref_digest: str, done: str | None, console_trap: bool,
             unexpected_trace: int, timed_out: bool, halted: bool = False, output_matches: bool | None = None,
             trap_corroborated: bool = False, inconclusive: bool = False, reset: bool = False,
             pre_injection_trap: bool = False) -> str:
    """The outcome rules in the module docstring, first match wins.

    `unexpected_trace`: synchronous trace exceptions after the injection whose
    (cause, epc) never occurs in the reference (the caller drops async entries,
    G4). `trap_corroborated`: some SUT TRAP line matched a trace exception.
    `console_trap` (a TRAP line on the console) is recorded by callers but is
    never sufficient for "trapped" (G3). `output_matches`: the full console
    equals the reference; "survived" requires it to be True, so a caller that
    compares only the DONE digest cannot get "survived" (G2). `timed_out`: the
    hang condition (virtual-time budget spent with the hart running)."""
    if pre_injection_trap:
        return "pre-injection-trap"
    if late:
        return "late"
    if error:
        return "other"
    if inconclusive:
        return "inconclusive"
    if done is not None and done == ref_digest and output_matches is True:
        return "survived"
    if unexpected_trace > 0 or trap_corroborated:
        return "trapped"
    if done is not None:
        if done != ref_digest or output_matches is False:
            return "sdc"
        return "other"           # DONE equals the reference digest; the rest of the output was not compared
    if output_matches is True:
        return "other"           # impossible with a reference that has a DONE line
    if halted:
        return "sdc"
    if reset:
        return "reset"
    if timed_out:
        return "hang"
    return "other"


def match_traps(sut_traps: list[dict], trace_after: list[dict]) -> tuple[list[dict], list[dict]]:
    """Match SUT TRAP lines to synchronous trace exceptions after the injection,
    per occurrence (each trace entry corroborates at most one line): same cause
    and epc. Returns (corroborated, uncorroborated) lines."""
    pool = [e for e in trace_after if e["async"] == 0]
    used = [False] * len(pool)
    ok, bad = [], []
    for t in sut_traps:
        for i, e in enumerate(pool):
            if not used[i] and e["cause"] == t["scause"] and e["epc"] == t["sepc"]:
                used[i] = True
                ok.append(t)
                break
        else:
            bad.append(t)
    return ok, bad


def lower_context_started(console: str, trace: list[dict], first_sut_addr: int = 0x80200000) -> bool:
    """Has any HS or guest code run? (for M-mode stops: rule R1b). Evidence: a
    SUT console line, or a trap logged with an epc in the SUT image."""
    return bool(_SUT_LINE.search(console)) or any(e["epc"] >= first_sut_addr for e in trace)


def expected_round0(n: int = 8192) -> tuple[list[int], int]:
    """The workload's buffer and its hash after round 0, computed here from the C
    source's definition (xorshift64 fill, FNV-1a 64), independently of QEMU. Used to
    check the reference run's `P 0 ...` line."""
    m = (1 << 64) - 1
    x = 0x9E3779B97F4A7C15
    buf = []
    for _ in range(n):
        x ^= (x << 13) & m
        x ^= x >> 7
        x ^= (x << 17) & m
        buf.append(x)
    h = 0xCBF29CE484222325
    for v in buf:
        h = ((h ^ v) * 0x100000001B3) & m
    return buf, h


# ----------------------------------------------------------------------------
# ELF symbols (no binutils needed at run time)
# ----------------------------------------------------------------------------

def elf_symbols(path: str | Path) -> dict[str, tuple[int, int]]:
    data = Path(path).read_bytes()
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError("not an ELF64 little-endian file")
    shoff, = struct.unpack_from("<Q", data, 0x28)
    shentsize, shnum = struct.unpack_from("<HH", data, 0x3A)
    secs = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shentsize) for i in range(shnum)]
    out: dict[str, tuple[int, int]] = {}
    for s in secs:
        if s[1] != 2:                                  # SHT_SYMTAB
            continue
        strtab = secs[s[6]]
        for off in range(s[4], s[4] + s[5], 24):
            st_name, st_info, st_other, st_shndx, st_value, st_size = struct.unpack_from("<IBBHQQ", data, off)
            if st_name == 0:
                continue
            a = strtab[4] + st_name
            name = data[a:data.index(b"\0", a)].decode()
            out[name] = (st_value, st_size)
    return out


def elf_read(path: str | Path, addr: int, length: int) -> bytes:
    """Bytes at virtual address `addr` from the ELF's PT_LOAD segments."""
    data = Path(path).read_bytes()
    phoff, = struct.unpack_from("<Q", data, 0x20)
    phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
    for i in range(phnum):
        p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = \
            struct.unpack_from("<IIQQQQQQ", data, phoff + i * phentsize)
        if p_type == 1 and p_vaddr <= addr and addr + length <= p_vaddr + p_filesz:
            return data[p_offset + addr - p_vaddr:p_offset + addr - p_vaddr + length]
    raise ValueError(f"{addr:#x}+{length} not in a loaded segment")


def find_insn(elf: str | Path, start: int, end: int, match) -> int | None:
    """First instruction address in [start, end) whose 32-bit word satisfies `match`,
    walking by the RISC-V length rule (low two bits 11: 4 bytes, else 2)."""
    code = elf_read(elf, start, end - start)
    i = 0
    while i + 2 <= len(code):
        if code[i] & 3 == 3:
            if i + 4 <= len(code) and match(int.from_bytes(code[i:i + 4], "little")):
                return start + i
            i += 4
        else:
            i += 2
    return None


@dataclass
class Target:
    elf: str
    sha256: str
    rounds: int | None
    syms: dict

    @property
    def buf(self) -> tuple[int, int]:
        return self.syms["buf"]

    @property
    def guest_text(self) -> tuple[int, int]:
        return self.syms["__guest_text_start"][0], self.syms["__guest_text_end"][0]

    def region(self, pc: int) -> str:
        g0, g1 = self.guest_text
        if g0 <= pc < g1:
            return "guest"
        if self.syms["_start"][0] <= pc < g0:
            return "hv"
        if pc < 0x80200000:
            return "firmware"
        return "other"

    def symbol_values(self) -> dict[str, int]:
        return {n: v for n, (v, _) in self.syms.items()}

    def regions(self) -> list[O.Region]:
        """Ownership region map from the ELF's symbols (G11)."""
        return O.prototype_regions(self.symbol_values())

    def trap_paths(self) -> list[O.TrapPath]:
        """The stand-in's trap path, decoded from the ELF (R1b); [] if the labels
        are missing or the code cannot be decoded (`trap_path_error` says why)."""
        if getattr(self, "_trap_paths", None) is None:
            try:
                self._trap_paths = O.prototype_trap_paths(self.symbol_values(), lambda a, n: elf_read(self.elf, a, n))
                self.trap_path_error = None
            except (ValueError, OSError) as e:
                self._trap_paths = []
                self.trap_path_error = f"{type(e).__name__}: {e}"
        return self._trap_paths


REGION_MODE = {"guest": "VS", "hv": "HS", "firmware": "M"}
_TARGETS: dict[str, Target] = {}


def build_target(out_dir: Path, rounds: int) -> Target:
    out_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, OUT=str(out_dir), ROUNDS=str(rounds))
    subprocess.run(["sh", str(BAREMETAL / "build.sh")], env=env, check=True, capture_output=True, text=True)
    return load_target(out_dir / "wl.elf", rounds)


def load_target(elf: Path, rounds: int | None = None) -> Target:
    return Target(str(elf), hashlib.sha256(Path(elf).read_bytes()).hexdigest(), rounds, elf_symbols(elf))


def _cached_target(elf: str) -> Target | None:
    try:
        sha = hashlib.sha256(Path(elf).read_bytes()).hexdigest()
    except OSError:
        return None
    t = _TARGETS.get(sha)
    if t is None:
        try:
            t = _TARGETS[sha] = load_target(Path(elf))
        except (OSError, ValueError):
            return None
    return t


# ----------------------------------------------------------------------------
# One QEMU instance under the injector
# ----------------------------------------------------------------------------

@dataclass
class SUT:
    kernel: str
    qemu: str = QEMU
    machine: str = "virt"
    cpu: str = "rv64,h=true"
    smp: int = 1
    mem: str = "128M"
    bios: str = OPENSBI_FW_JUMP
    icount: str | None = ICOUNT

    def argv(self, sock: str, serial: str, trace: str) -> list[str]:
        a = [self.qemu, "-M", self.machine, "-cpu", self.cpu, "-smp", str(self.smp), "-m", self.mem,
             "-bios", self.bios, "-kernel", self.kernel, "-nodefaults", "-display", "none",
             "-monitor", "none", "-serial", f"file:{serial}", "-no-reboot",
             "-gdb", f"unix:{sock},server=on,wait=off", "-S",
             "-d", "int,guest_errors", "-D", trace]
        if self.icount:
            a += ["-icount", self.icount]
        return a


def qemu_version(qemu: str = QEMU) -> str:
    try:
        return subprocess.run([qemu, "--version"], capture_output=True, text=True, timeout=10).stdout.splitlines()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return "unavailable"


def read_counter(rsp) -> int | None:
    """The virtual clock through the gdbstub's `minstret`. Under -icount QEMU
    returns icount_get(): instructions << shift plus the idle-warp bias, in ns
    [unverified: from memory of target/riscv/csr.c get_ticks]; it is frozen while
    the VM is stopped [measured]. Without -icount it is the host's tick counter,
    which advances while the VM is stopped (6.3e8 in 0.3 s [measured]): useless
    as a progress counter, and halt_check detects that."""
    try:
        return int(rsp.read_reg("minstret"))
    except (KeyError, RSPError):
        return None


class Session:
    """One QEMU process, started paused, with the injector attached."""

    def __init__(self, sut: SUT, workdir: Path, connect_timeout: float = 10.0):
        self.sut = sut
        self.workdir = Path(workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.serial = self.workdir / "serial.txt"
        self.trace = self.workdir / "int.log"
        self._sockdir = None
        sock = self.workdir / "gdb.sock"
        if len(str(sock)) > 100:                      # sun_path limit is 108 bytes
            self._sockdir = tempfile.mkdtemp(prefix="sq0g1-")
            sock = Path(self._sockdir) / "gdb.sock"
        self.sock = str(sock)
        if os.path.exists(self.sock):
            os.unlink(self.sock)
        self.argv = sut.argv(self.sock, str(self.serial), str(self.trace))
        self.qlog = open(self.workdir / "qemu.out", "wb")
        self.proc = subprocess.Popen(self.argv, stdin=subprocess.DEVNULL, stdout=self.qlog, stderr=subprocess.STDOUT)
        self.rsp: RSP | None = None
        self.running = False
        deadline = time.monotonic() + connect_timeout
        err = None
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                self.close()
                raise RSPError(f"QEMU exited with {self.proc.returncode}; see {self.workdir / 'qemu.out'}")
            if os.path.exists(self.sock):
                try:
                    self.rsp = RSP(self.sock, timeout=10.0)
                    break
                except RSPError as e:
                    err = e
            time.sleep(0.01)
        if self.rsp is None:
            self.close()
            raise RSPError(f"could not attach to the gdbstub: {err}")
        self.rsp.load_registers()
        self.t_cont: float | None = None

    # -- control --------------------------------------------------------------
    def start(self) -> None:
        self.t_cont = time.monotonic()
        self.rsp.cont()
        self.running = True

    def stop(self) -> bytes:
        """Stop the VM. A no-op on a stopped VM: QEMU does not answer 0x03 then."""
        if not self.running:
            return b""
        r = self.rsp.interrupt()
        self.running = False
        return r

    def resume(self) -> None:
        """Continue. A no-op on a running VM: any byte QEMU receives while running
        is taken as a stop request [unverified: from memory of QEMU's gdbstub]."""
        if self.running:
            return
        self.rsp.cont()
        self.running = True

    def console(self) -> str:
        try:
            return self.serial.read_bytes().decode("ascii", errors="replace")
        except FileNotFoundError:
            return ""

    def trace_text(self) -> str:
        try:
            return self.trace.read_bytes().decode("ascii", errors="replace")
        except FileNotFoundError:
            return ""

    def target(self) -> Target | None:
        return _cached_target(self.sut.kernel)

    def _mode(self) -> tuple[int, int, int | None, bool, int | None, str]:
        if self.sut.smp != 1:
            raise RSPError("mode readout (priv from the gdbstub's thread, V from the monitor's current CPU) is "
                           "validated for one hart only (review N3)")
        r = self.rsp
        pc = r.read_reg("pc")
        priv = r.read_reg("priv")
        misa = r.read_reg("misa") if "misa" in r.regnums else None
        has_h = bool(misa is not None and (misa >> 7) & 1)
        m = _V.search(r.monitor("info registers"))
        virt = int(m.group(1)) if m else None
        return pc, priv, misa, has_h, virt, decode_mode(priv, virt, has_h)

    def read_progress(self) -> int | None:
        """The guest's `progress` variable (rounds done), read at its guest-physical
        address through the G-stage; None if unavailable."""
        t = self.target()
        if t is None or "progress" not in t.syms:
            return None
        try:
            return int.from_bytes(read_guest_phys(self.rsp, t.syms["progress"][0], 8), "little")
        except (RSPError, ValueError):
            return None

    def read_insn(self, addr: int, mode: str) -> int | None:
        """The 32-bit word at `addr` as the hart at `mode` fetches it: VS/VU through
        the G-stage when the guest's VS-stage is Bare, HS when its satp is Bare, M
        physical. None when that cannot be established."""
        r = self.rsp
        try:
            if mode in ("VS", "VU"):
                if r.read_reg("satp") >> 60:           # at V=1 the gdbstub's satp is the guest's vsatp
                    return None
                return int.from_bytes(read_guest_phys(r, addr, 4), "little") if (addr & 0xFFF) <= 0xFFC else None
            if mode == "HS" and r.read_reg("satp") >> 60:
                return None
            if mode not in ("HS", "M"):
                return None
            r.phys_mode(True)
            try:
                return int.from_bytes(r.read_mem(addr, 4), "little")
            finally:
                r.phys_mode(False)
        except (RSPError, ValueError, KeyError):
            return None

    def state(self) -> dict:
        """The hart at the stop. `class` is the line of the live GPR context at
        this instant (ownership.context_class: "workload" at a trap entry whose
        saves have not run yet, "mixed" inside a window), not an injection's
        class: injection_run classifies the injected target itself."""
        pc, priv, misa, has_h, virt, mode = self._mode()
        con, tr = self.console(), parse_trace(self.trace_text())
        t = self.target()
        ctx = O.RegisterContext(pc=pc, v=virt if mode not in ("M",) else 0,
                                trap_paths=t.trap_paths() if t else [],
                                lower_context_started=lower_context_started(con, tr))
        owner, basis = O.context_class(mode, ctx)
        return {"pc": pc, "priv": priv, "virt_priv_bit": (priv >> 2) & 1, "virt_monitor": virt,
                "misa": misa, "has_h": has_h, "mode": mode, "mode_class": mode_class(mode),
                "context_owner": owner, "context_basis": basis, "class": CLASS_OF_OWNER.get(owner, owner),
                "vclock": read_counter(self.rsp), "progress": self.read_progress(),
                "lower_context_started": ctx.lower_context_started}

    def halt_check(self, gap: float = 0.05, step_timeout: float = 0.3, retries: int = 1) -> dict:
        """Is the hart halted for good? Two independent signals must agree (G10):
        - counter: the icount virtual clock read at two stops `gap` seconds of
          running apart did not advance (usable only if it is frozen while the VM
          is stopped, which holds under -icount and fails without it);
        - step probe: one single step does not complete within `step_timeout`
          (rsp.step_probe).
        pc1 is the pc at the first stop; pc2 is the pc after the gap AND one
        attempted step, so on a running hart pc2 differs from pc1 (one
        instruction was retired) and on a halted hart it equals pc1. Without a
        usable counter the verdict is the step probe plus a wfi at pc or pc - 4.
        A disagreement is retried `retries` times, then reported as not halted
        with agree False. Works from a running or a stopped VM; leaves it stopped."""
        r = self.rsp
        if not self.running:
            self.resume()
            time.sleep(gap)
        self.stop()
        pc1 = r.read_reg("pc")
        c1 = read_counter(r)
        frozen = c1 is not None and read_counter(r) == c1
        try:
            mode = self._mode()[5]
        except RSPError:
            mode = "?"
        at_wfi = any(self.read_insn(a, mode) == WFI for a in (pc1, pc1 - 4))
        prog1 = self.read_progress()
        self.resume()
        time.sleep(gap)
        self.stop()
        pc_gap = r.read_reg("pc")
        c2 = read_counter(r)
        prog2 = self.read_progress()
        probe = r.step_probe(step_timeout)
        pc2 = r.read_reg("pc")
        delta = (c2 - c1) if (c1 is not None and c2 is not None) else None
        usable = frozen and delta is not None
        if usable:
            c_halted, p_halted = delta == 0, not probe["step_completed"]
            agree = c_halted == p_halted
            halted = c_halted and agree
            method = "icount virtual clock over a running gap, and a single-step probe"
        else:
            agree = None
            halted = (not probe["step_completed"]) and at_wfi
            method = "single-step probe and wfi at pc or pc - 4 (counter unusable: not frozen while stopped)"
        res = {"pc1": f"{pc1:#x}", "pc_after_gap": f"{pc_gap:#x}", "pc2": f"{pc2:#x}",
               "pc2_is": "pc after the gap and one attempted single step", "at_wfi": at_wfi,
               "counter1": c1, "counter2": c2, "counter_delta": delta, "counter_frozen_while_stopped": frozen,
               "counter_saturated": c2 == INT64_MAX, "step_completed": probe["step_completed"],
               "probe_reply": probe["reply"], "progress1": prog1, "progress2": prog2,
               "halted": halted, "agree": agree, "method": method}
        if usable and not agree and retries > 0:
            again = self.halt_check(gap, step_timeout, retries - 1)
            again["retried_after"] = res
            return again
        return res

    def wait_outcome(self, timeout: float, poll: float = 0.01) -> dict:
        """Wait for DONE or TRAP on the console, QEMU's exit, or the wall timeout."""
        t0 = time.monotonic()
        while True:
            c = self.console()
            if _DONE.search(c) or _TRAP.search(c):
                return {"timed_out": False, "exited": False, "wait_s": time.monotonic() - t0}
            if self.proc.poll() is not None:
                self.running = False
                return {"timed_out": False, "exited": True, "exit_code": self.proc.returncode,
                        "wait_s": time.monotonic() - t0}
            if time.monotonic() - t0 > timeout:
                return {"timed_out": True, "exited": False, "wait_s": time.monotonic() - t0}
            time.sleep(poll)

    def close(self) -> None:
        if self.rsp is not None:
            self.rsp.kill()
            self.rsp.close()
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(5)
        self.qlog.close()
        if self._sockdir:
            shutil.rmtree(self._sockdir, ignore_errors=True)
        elif os.path.exists(self.sock):
            os.unlink(self.sock)


# ----------------------------------------------------------------------------
# Fault models
# ----------------------------------------------------------------------------

def draw(rng: np.random.Generator, model: str, target: Target) -> dict:
    """The run's random choice of what to flip, drawn before the stop. Addresses
    are guest-physical (the ELF's link addresses; the guest's VS-stage is Bare)."""
    if model == "gpr":
        return {"reg": GPRS[int(rng.integers(len(GPRS)))], "bit": int(rng.integers(64))}
    if model == "mem":
        base, size = target.buf
        return {"addr": base + int(rng.integers(size)), "bit": int(rng.integers(8))}
    if model == "text":
        g0, g1 = target.guest_text
        return {"addr": g0 + int(rng.integers(g1 - g0)), "bit": int(rng.integers(8))}
    raise ValueError(model)


def inject(rsp: RSP, model: str, choice: dict, target: Target) -> dict:
    """Flip the drawn bit. `mem`/`text` addresses are guest-physical and are
    translated through the G-stage (G9); the record keeps both addresses."""
    if model == "gpr":
        old, new = flip_reg_bit(rsp, choice["reg"], choice["bit"])
        return {"target": f"reg:{choice['reg']}", "bit": choice["bit"], "old": f"{old:#018x}", "new": f"{new:#018x}"}
    info: dict = {}
    old, new = flip_mem_bit(rsp, choice["addr"], choice["bit"], info)
    base = target.buf[0] if model == "mem" else target.guest_text[0]
    what = "buf" if model == "mem" else "guest_text"
    return {"target": f"gpa:{choice['addr']:#x} ({what}+{choice['addr'] - base:#x}) -> spa:{info['spa']:#x}",
            "bit": choice["bit"], "old": f"{old:#04x}", "new": f"{new:#04x}", "gpa": choice["addr"],
            "spa": info["spa"], "hgatp": f"{info.get('hgatp', 0):#x}", "hgatp_mode": info.get("hgatp_mode"),
            "g_stage_perm": info.get("perm")}


def ownership_of(model: str, choice: dict, st: dict, ctx: O.RegisterContext, target: Target, inj: dict,
                 console_at_stop: str) -> dict:
    """Owner of the injected target at the injection instant (D-exp-framework-05),
    with liveness for guest memory (`pre-live` targets are excluded, not dropped)."""
    mode = st.get("mode", "?")
    liveness = "live"
    if model == "gpr":
        o = O.classify_register(choice["reg"], mode, ctx)
    else:
        spa = inj.get("spa")
        if spa is None:
            o = O.Ownership(O.UNCLASSIFIED, O.LINE[O.UNCLASSIFIED], "no system-physical address recorded")
        else:
            o = O.classify_memory(int(spa), target.regions())
            gmode = inj.get("hgatp_mode")
            if gmode not in (None, "Bare"):
                if o.owner == O.UNCLASSIFIED:
                    o = O.Ownership(O.GUEST, O.LINE[O.GUEST],
                                    f"M1: the G-stage ({gmode}) maps guest-physical {choice['addr']:#x} to "
                                    f"{int(spa):#x} with {inj.get('g_stage_perm')}; outside the supplied map")
                elif o.owner != O.GUEST:
                    o = O.Ownership(O.SHARED, O.LINE[O.HYPERVISOR],
                                    f"M5: the G-stage maps guest-physical {choice['addr']:#x} into the guest, but the "
                                    f"map says {o.owner} ({o.basis}): an isolation conflict, reported on the "
                                    f"hypervisor-resilience line as shared")
        if o.owner == O.GUEST:
            if model == "mem" and not _BUF.search(console_at_stop):
                liveness = "pre-live"
            if model == "text" and mode not in ("VS", "VU") and not _SUT_LINE.search(console_at_stop):
                liveness = "pre-live"
    return {"owner": o.owner, "line": o.line, "ownership_basis": o.basis, "class": CLASS_OF_OWNER[o.owner],
            "liveness": liveness, "mode_class": mode_class(mode)}


# ----------------------------------------------------------------------------
# Runs
# ----------------------------------------------------------------------------

def _negative_control(s, timeout: float) -> dict:
    """Once the workload prints its first P line, the halt check must say
    'running'. Leaves the VM running."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        c = s.console()
        if _DONE.search(c) or _TRAP.search(c):
            return {"run": False, "passed": False, "reason": "the workload ended before its first P line was seen"}
        if _P.search(c):
            t = time.monotonic()
            hc = s.halt_check()
            s.resume()
            return {"run": True, "passed": not hc["halted"], "halt_check": hc, "paused_s": time.monotonic() - t}
        time.sleep(0.005)
    return {"run": False, "passed": False, "reason": "no P line before the timeout"}


def _poll_to_end(s, timeout: float, poll: float = 0.02) -> tuple[dict, list[int], float]:
    """Run to DONE/TRAP/exit/timeout, stopping every `poll` s to read the virtual
    clock. Returns (wait result, unsaturated counter samples, seconds paused).
    Under icount the stops do not move virtual time. A breakpoint on the halt
    path would give the end time exactly, but QEMU then translated every block
    on the breakpoint's page one instruction at a time, and this target's code
    is one page: the reference took 15.3 s instead of 1.1 s [measured
    2026-12-02]. Polling brackets the end time within one poll interval."""
    t0 = time.monotonic()
    paused = 0.0
    samples: list[int] = []
    while True:
        time.sleep(poll)
        t = time.monotonic()
        s.stop()
        c = read_counter(s.rsp)
        if c is not None and 0 < c < INT64_MAX:
            samples.append(c)
        con = s.console()
        ended = bool(_DONE.search(con) or _TRAP.search(con))
        exited = s.proc.poll() is not None if hasattr(s, "proc") else False
        if not ended and not exited:
            s.resume()
        paused += time.monotonic() - t
        if ended:
            return {"timed_out": False, "exited": False, "wait_s": time.monotonic() - t0}, samples, paused
        if exited:
            return {"timed_out": False, "exited": True, "exit_code": s.proc.returncode,
                    "wait_s": time.monotonic() - t0}, samples, paused
        if time.monotonic() - t0 > timeout:
            return {"timed_out": True, "exited": False, "wait_s": time.monotonic() - t0}, samples, paused


def reference_run(sut: SUT, target: Target, workdir: Path, timeout: float = 120.0, settle: float = 0.05) -> dict:
    """The fault-free reference. `ok` gates the campaign (G6): exactly one DONE,
    no TRAP, no timeout or exit, the round-0 hash matches the Python model, the
    halt check says running mid-run and halted after DONE.

    `vclock_end` is the last virtual-clock sample taken while the hart still ran
    (a lower bound on the workload's end time, within one 20 ms poll of
    execution); None when no usable sample exists (no icount, or a fake)."""
    s = Session(sut, workdir)
    neg = None
    halt = None
    samples: list[int] = []
    try:
        s.start()
        neg = _negative_control(s, timeout)
        if getattr(s, "proc", None) is not None:
            w, samples, paused = _poll_to_end(s, timeout)
        else:
            w, paused = s.wait_outcome(timeout), 0.0
        t_done = time.monotonic() - s.t_cont - paused - (neg or {}).get("paused_s", 0.0)
        time.sleep(settle)
        halt = s.halt_check() if not w["timed_out"] and not w["exited"] else None
    finally:
        s.close()
    v_end = max(samples) if samples else None
    console = s.console()
    con = parse_console(console)
    trace = parse_trace(s.trace_text())
    _, h0 = expected_round0(target.buf[1] // 8)
    p0 = dict(con["progress"]).get(0)
    checks = {"one_done": con["n_done"] == 1, "no_trap": not con["traps"], "not_timed_out": not w["timed_out"],
              "not_exited": not w["exited"], "round0_matches": p0 == f"{h0:016x}",
              "halted_after_done": bool(halt and halt.get("halted")),
              "running_mid_run": bool(neg and neg.get("passed"))}
    return {"ok": all(checks.values()), "checks": checks, "digest": con["done"], "duration_s": t_done,
            "vclock_end": v_end, "vclock_samples": len(samples), "console_traps": con["traps"],
            "halt_check_after_done": halt, "negative_control": neg,
            "buf_line": con["buf"], "buf_symbol": target.buf,
            "round0_hash_console": p0, "round0_hash_expected": f"{h0:016x}",
            "round0_matches": checks["round0_matches"],
            "console_text": console, "output_digest": con["output_digest"], "n_done": con["n_done"],
            "trace_pairs": sorted({(e["cause"], e["epc"]) for e in trace}), "trace_lines": len(trace),
            "guest_errors_n": sum(1 for l in s.trace_text().splitlines() if l.strip() and not _INT.search(l)),
            "workdir": str(workdir), "argv": s.argv}


def injection_run(sut: SUT, target: Target, model: str, *, seed: int, index: int, ref: dict, workdir: Path,
                  delay_frac: float, timeout_factor: float, max_steps: int = 64, arm: str = "supervisor",
                  settle: float = 0.05, wall_cap_factor: float = 4.0) -> dict:
    rng = np.random.default_rng(np.random.SeedSequence([seed, index]))
    delay = float(rng.uniform(0.0, delay_frac * ref["duration_s"]))
    steps = int(rng.integers(max_steps)) if max_steps > 0 else 0
    choice = draw(rng, model, target)
    timeout = max(timeout_factor * ref["duration_s"], ref["duration_s"] + 5.0)
    v_end = ref.get("vclock_end")
    v_budget = timeout_factor * v_end if (v_end and 0 < v_end < INT64_MAX) else None
    rec = {"run": index, "seed": seed, "model": model, "arm": arm, "delay_s": delay, "steps": steps,
           "steps_drawn": steps, "steps_taken": 0, "choice": choice, "timeout_s": timeout,
           "vclock_budget_ns": v_budget, "elf_sha256": target.sha256}
    error = None
    late = pre_trap = False
    hang = inconclusive = False
    halt_final = None
    con0 = ""
    s = None
    try:
        s = Session(sut, workdir)
        s.start()
        time.sleep(delay)
        t_inj = time.monotonic()
        rec["stop_reply"] = s.stop().decode(errors="replace")
        rec["stop_after_s"] = time.monotonic() - s.t_cont
        con0 = s.console()
        late = bool(_DONE.search(con0))
        pre_trap = bool(_TRAP.search(con0)) and not late
        rec["pc_stop"] = f"{s.rsp.read_reg('pc'):#x}"
        rec["vclock_at_stop"] = read_counter(s.rsp)
        if not (late or pre_trap):                    # a halted hart (wfi) would not step
            for _ in range(steps):
                s.rsp.step()
                rec["steps_taken"] += 1
        st = s.state()
        st["region"] = target.region(st["pc"])
        st["region_mode_consistent"] = REGION_MODE.get(st["region"]) in (None, st["mode"])
        rec.update({k: (f"{v:#x}" if k in ("pc", "misa") and v is not None else v) for k, v in st.items()
                    if k not in ("class",)})
        rec["context_class"] = st.get("class")
        rec["vclock_at_injection"] = st.get("vclock", rec["vclock_at_stop"])
        if rec["vclock_at_injection"] is not None and rec["vclock_at_stop"] is not None:
            rec["steps_vclock_delta_ns"] = rec["vclock_at_injection"] - rec["vclock_at_stop"]   # G7, per injection
        rec["progress_at_injection"] = st.get("progress")
        trace0 = parse_trace(s.trace_text())
        rec["trace_lines_at_injection"] = len(trace0)
        rec["sut_traps_at_injection"] = len(parse_console(con0)["traps"])
        ctx = O.RegisterContext(pc=st["pc"], v=0 if st["mode"] == "M" else st.get("virt_monitor"),
                                trap_paths=target.trap_paths(),
                                lower_context_started=lower_context_started(con0, trace0))
        if model in ("mem", "text"):
            vs = s.rsp.read_reg("satp" if st.get("virt_monitor") == 1 else "vsatp") if "vsatp" in s.rsp.regnums else 0
            if vs >> 60:
                raise ValueError("the guest's VS-stage is not Bare: the model's ELF addresses are guest-virtual, "
                                 "and VS-stage translation is not implemented (stated limit)")
        rec["injection"] = inject(s.rsp, model, choice, target)
        own = ownership_of(model, choice, st, ctx, target, rec["injection"], con0)
        rec.update(own)
        rec["injection"].update({"owner": own["owner"], "ownership_basis": own["ownership_basis"]})
        s.resume()
        t_resume = time.monotonic()
        rec["injection_wall_s"] = t_resume - t_inj      # vehicle cost: stop .. resume
        w = s.wait_outcome(timeout)
        rec.update(w)                                   # timed_out: the wall timeout fired at least once
        if w["timed_out"]:
            checks = []
            while True:
                hc = s.halt_check()
                checks.append(hc)
                rec.setdefault("halt_check", hc)
                if hc["halted"]:
                    halt_final = hc
                    break
                v0, v1 = rec.get("vclock_at_injection"), hc.get("counter2")
                v_el = (v1 - v0) if (v0 is not None and v1 is not None and hc.get("counter_frozen_while_stopped")) \
                    else None
                rec["vclock_elapsed_ns"] = v_el
                if v_budget is None or v_el is None:
                    hang = True
                    rec["hang_basis"] = ("wall-clock timeout only (no virtual-time budget): a host stall cannot be "
                                         "told from a hang here (G5 not mitigated for this run)")
                    break
                if v_el >= v_budget:
                    hang = True
                    rec["hang_basis"] = f"virtual-time budget spent: {v_el} ns >= {v_budget:.0f} ns, hart running"
                    break
                if time.monotonic() - t_resume > wall_cap_factor * timeout:
                    inconclusive = True
                    rec["inconclusive_basis"] = (f"wall cap {wall_cap_factor} x timeout passed with {v_el} ns of "
                                                 f"the {v_budget:.0f} ns virtual budget spent (host stall)")
                    break
                s.resume()
                w2 = s.wait_outcome(timeout)
                if not w2["timed_out"]:
                    rec["extended_wait"] = {"after_wall_timeout": True, **w2}
                    rec["exited"] = w2["exited"]
                    if "exit_code" in w2:
                        rec["exit_code"] = w2["exit_code"]
                    break
            rec["halt_checks_n"] = len(checks)
        if not hang and not inconclusive and halt_final is None and not rec.get("exited"):
            time.sleep(settle)                          # DONE or TRAP seen: watch the end state too (N3)
            halt_final = s.halt_check()
            rec["halt_after_end"] = halt_final
    except (RSPError, OSError, ValueError) as e:
        error = f"{type(e).__name__}: {e}"
    finally:
        if s is not None:
            s.close()
    rec["error"] = error
    console = s.console() if s else ""
    con = parse_console(console)
    trace_text = s.trace_text() if s else ""
    trace = parse_trace(trace_text)
    after = trace[rec.get("trace_lines_at_injection", len(trace)):]
    ref_pairs = {tuple(p) for p in ref["trace_pairs"]}
    unexpected = [e for e in after if (e["cause"], e["epc"]) not in ref_pairs]
    unexpected_sync = [e for e in unexpected if e["async"] == 0]
    sut_traps_after = con["traps"][rec.get("sut_traps_at_injection", 0):]
    corroborated, uncorroborated = match_traps(sut_traps_after, after)
    reported = {(t["scause"], t["sepc"]) for t in sut_traps_after}
    rec["done"] = con["done"]
    rec["n_done"] = con["n_done"]
    rec["console_traps"] = con["traps"]
    rec["trace_after"] = len(after)
    rec["trace_unexpected"] = [{**e, "epc": f"{e['epc']:#x}", "tval": f"{e['tval']:#x}"} for e in unexpected[:8]]
    rec["trace_unexpected_n"] = len(unexpected)
    rec["trace_unexpected_sync_n"] = len(unexpected_sync)
    rec["trace_unexpected_async_n"] = len(unexpected) - len(unexpected_sync)
    rec["sut_trap_corroborated_n"] = len(corroborated)
    rec["sut_trap_uncorroborated"] = uncorroborated[:4]                       # SUT-only: a disagreement
    rec["trace_trap_unreported_n"] = sum(1 for e in unexpected_sync if (e["cause"], e["epc"]) not in reported)
    ge = [l for l in trace_text.splitlines() if l.strip() and not _INT.search(l)]
    rec["guest_errors_n"] = len(ge)                   # -d guest_errors lines (e.g. "Invalid read at addr"),
    rec["guest_errors"] = ge[:4]                      # recorded as evidence, not used by classify()
    rec["output_digest"] = con["output_digest"]
    rec["output_matches"] = (console == ref["console_text"]) if "console_text" in ref else None
    if rec["output_matches"] is False:
        rec["output_first_difference"] = first_difference(console, ref["console_text"])
    rec["late"] = late
    halted = bool(halt_final and halt_final.get("halted"))
    reset = bool(rec.get("exited") and rec.get("exit_code") == 0)
    rec["outcome"] = classify(late=late, error=error is not None, ref_digest=ref["digest"], done=con["done"],
                              console_trap=bool(sut_traps_after), unexpected_trace=len(unexpected_sync),
                              timed_out=hang, halted=halted, output_matches=rec["output_matches"],
                              trap_corroborated=bool(corroborated), inconclusive=inconclusive, reset=reset,
                              pre_injection_trap=pre_trap)
    if rec["outcome"] == "sdc":
        rec["sdc_kind"] = ("wrong-digest" if con["done"] is not None and con["done"] != ref["digest"]
                           else "wrong-output" if con["done"] is not None else "no-valid-done")
    rec["trap_observed"] = bool(sut_traps_after) or bool(unexpected_sync)
    if "owner" not in rec:
        rec.update({"owner": O.UNCLASSIFIED, "line": O.LINE[O.UNCLASSIFIED], "class": "unclassified",
                    "ownership_basis": "no injection: the run ended before the target's owner was decided",
                    "liveness": None})
    reason = EXCLUDED_OUTCOMES.get(rec["outcome"])
    if reason == "other" and error is not None:
        reason = "harness-error"
    if reason is None and rec.get("liveness") == "pre-live":
        reason = "pre-live"
    rec["excluded_reason"] = reason
    rec["workdir"] = str(workdir)
    return rec


# ----------------------------------------------------------------------------
# Summary
# ----------------------------------------------------------------------------

def _cp(k: int, n: int, level: float) -> dict:
    ci = proportion_ci(k, n, level)
    e = {"k": k, "n": n, "rate": k / n, "lo": ci.lo, "hi": ci.hi, "method": ci.method}
    if k == 0:
        e["upper_one_sided"] = proportion_ci(0, n, level, sides="upper").hi
    if k == n:
        e["lower_one_sided"] = proportion_ci(n, n, level, sides="lower").lo
    return e


def summarize(runs: list[dict], level: float = 0.95) -> dict:
    """Per-line outcome tables (ownership lines, never summed), the coverage
    table (ownership.coverage_report; D-05 amendment 1), exclusions, trap
    disagreements, and the masked fraction of the recovery line."""
    out = {"n_runs": len(runs), "arms": sorted({r.get("arm", "supervisor") for r in runs}),
           "late": sum(r["outcome"] == "late" for r in runs), "lines": {}, "caveats": CAVEATS}
    for cls in LINE_CLASSES:
        rs = [r for r in runs if r.get("class") == cls and not r.get("excluded_reason")]
        n = len(rs)
        line = {"n": n, "modes": {}, "outcomes": {}, "sdc_kinds": {}}
        for r in rs:
            line["modes"][r.get("mode", "?")] = line["modes"].get(r.get("mode", "?"), 0) + 1
            if r.get("sdc_kind"):
                line["sdc_kinds"][r["sdc_kind"]] = line["sdc_kinds"].get(r["sdc_kind"], 0) + 1
        for o in RATE_OUTCOMES:
            k = sum(r["outcome"] == o for r in rs)
            line["outcomes"][o] = _cp(k, n, level) if n else {"k": 0}
        out["lines"][cls] = line
    w = out["lines"]["workload"]
    if w["n"]:
        out["masked"] = {**w["outcomes"]["survived"],
                         "meaning": "survived on the recovery line; this target has no recovery, so every survival "
                                    "is masking (the no-intervention baseline when --arm control)"}
    cov_runs = [{"owner": r.get("owner", O.UNCLASSIFIED), "outcome": r["outcome"],
                 "excluded_reason": r.get("excluded_reason")} for r in runs]
    out["coverage"] = O.coverage_report(cov_runs, level)
    k = sum(1 for r in runs if r.get("region_mode_consistent") is False)
    nr = sum(1 for r in runs if "region_mode_consistent" in r)
    out["region_mode_inconsistent"] = _cp(k, nr, level) if nr else {"k": 0, "n": 0}
    out["trap_disagreements"] = {
        "sut_trap_uncorroborated_runs": sum(1 for r in runs if r.get("sut_trap_uncorroborated")),
        "trace_trap_unreported_runs": sum(1 for r in runs if r.get("trace_trap_unreported_n")),
        "async_trace_entries_ignored": sum(r.get("trace_unexpected_async_n", 0) for r in runs)}
    hosted = [r for r in runs if r.get("timed_out")]
    out["wall_timeouts"] = {"runs": len(hosted), "extended_then_ended": sum(1 for r in hosted if r.get("extended_wait"))}
    return out


def _fmt(e: dict) -> str:
    s = f"{e['k']:4d}/{e['n']:<4d} [{e['lo']:.3f}, {e['hi']:.3f}]"
    if "upper_one_sided" in e:
        s += f" one-sided upper {e['upper_one_sided']:.3f}"
    return s


def format_summary(summary: dict, model: str, level: float = 0.95) -> str:
    pct = int(level * 100)
    cov = summary["coverage"]
    lines = [f"model {model}, arm(s) {', '.join(summary['arms'])}: {summary['n_runs']} runs "
             f"({pct}% two-sided Clopper-Pearson intervals, conditional on each line's n)"]
    for cls in LINE_CLASSES:
        line = summary["lines"][cls]
        if not line["n"]:
            lines.append(f"  {CLASS_TITLE[cls]}: n = 0")
            continue
        modes = ", ".join(f"{m} {k}" for m, k in sorted(line["modes"].items()))
        lines.append(f"  {CLASS_TITLE[cls]}: n = {line['n']} (mode at the stop, context only: {modes})")
        for o in RATE_OUTCOMES:
            lines.append(f"    {o:9s} {_fmt(line['outcomes'][o])}")
        if line["sdc_kinds"]:
            lines.append("    sdc kinds: " + ", ".join(f"{k} {v}" for k, v in sorted(line["sdc_kinds"].items())))
    lines.append(f"  coverage table (D-exp-framework-05 amendment 1), {cov['runs']} runs:")
    for o, v in cov["owners"].items():
        if "share_ci" in v:
            lines.append(f"    owner {o:12s} {v['runs']:4d}  share [{v['share_ci'][0]:.3f}, {v['share_ci'][1]:.3f}]  "
                         f"outcomes {v['outcomes']}")
    for reason, v in sorted(cov.get("exclusion_ci", {}).items()):
        lines.append(f"    excluded: {reason:24s} {v['runs']:4d}  share [{v['share_ci'][0]:.3f}, {v['share_ci'][1]:.3f}]")
    g = cov["not_covered_by_gate1_recovery"]
    if g:
        lines.append(f"    not covered by the Gate 1 recovery line: {g['runs']}/{cov['runs']} "
                     f"[{g['share_ci'][0]:.3f}, {g['share_ci'][1]:.3f}]")
    td = summary["trap_disagreements"]
    lines.append(f"  trap evidence: SUT TRAP lines without a matching trace exception in {td['sut_trap_uncorroborated_runs']} "
                 f"runs; unexpected trace exceptions the SUT did not report in {td['trace_trap_unreported_runs']} runs; "
                 f"{td['async_trace_entries_ignored']} asynchronous trace entries kept out of the trap rule")
    rm = summary["region_mode_inconsistent"]
    if rm.get("n"):
        lines.append(f"  stop pc region inconsistent with QEMU's mode: {_fmt(rm)}")
    n_w = summary["lines"]["workload"]["n"]
    if n_w:
        lines.append(f"  sample size: with {n_w} recovery-line runs and zero events, the one-sided {pct}% upper bound "
                     f"is {1 - (1 - level) ** (1 / n_w):.3f}; bounding a rate below 0.01 needs "
                     f"{zero_failure_sample_size(0.01, level)} event-free runs, below 0.001 needs "
                     f"{zero_failure_sample_size(0.001, level)}")
    lines.append("  caveats:")
    lines += [f"    - {c}" for c in summary["caveats"]]
    return "\n".join(lines)


# ----------------------------------------------------------------------------
# Probe of the gdbstub (the facts README.md records)
# ----------------------------------------------------------------------------

def probe(sut: SUT, target: Target, workdir: Path, settle: float = 0.3) -> dict:
    s = Session(sut, workdir)
    try:
        r = s.rsp
        res = {"qemu": qemu_version(sut.qemu), "argv": s.argv, "qSupported": r.supported.decode(),
               "features": {k: len(v) for k, v in r.features.items()},
               "virtual_feature_regs": r.features.get("org.gnu.gdb.riscv.virtual", []),
               "priv_regnum": r.regnums.get("priv"),
               "has_reg_named_virt_or_v": [n for n in r.regnums if n.lower() in ("v", "virt", "dcsr")]}
        res["phymem_query_initial"] = r.phys_mode_query().decode()
        r.phys_mode(True)
        res["phymem_query_after_set"] = r.phys_mode_query().decode()
        r.phys_mode(False)
        c0 = read_counter(r)
        time.sleep(0.2)
        res["counter_frozen_while_stopped"] = read_counter(r) == c0
        s.start()
        time.sleep(settle)
        s.stop()
        st = s.state()
        st["region"] = target.region(st["pc"])
        res["stop"] = {**st, "pc": f"{st['pc']:#x}", "misa": None if st["misa"] is None else f"{st['misa']:#x}"}
        base = target.buf[0]
        res["g_stage"] = {k: (f"{v:#x}" if isinstance(v, int) else v) for k, v in g_stage_translate(r, base).items()}
        r.phys_mode(True)
        before = r.read_mem(base, 8)
        r.write_mem(base, bytes([before[0] ^ 0x80]) + before[1:])
        after_phys = r.read_mem(base, 8)
        r.phys_mode(False)
        after_virt = r.read_mem(base, 8)
        r.phys_mode(True)
        r.write_mem(base, before)
        restored = r.read_mem(base, 8)
        r.phys_mode(False)
        res["phymem_roundtrip"] = {"addr": f"{base:#x}", "before": before.hex(), "after_phys": after_phys.hex(),
                                   "after_virt": after_virt.hex(), "restored": restored.hex(),
                                   "works": after_phys[0] == before[0] ^ 0x80 and after_virt == after_phys
                                   and restored == before}
        res["trap_path"] = {"derived": bool(target.trap_paths()), "error": getattr(target, "trap_path_error", None)}
    finally:
        s.close()
    return res


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------

def _prereqs(sut: SUT, need_cc: bool) -> list[str]:
    missing = []
    if shutil.which(sut.qemu) is None:
        missing.append(sut.qemu)
    if not os.path.exists(sut.bios):
        missing.append(sut.bios)
    if need_cc and shutil.which(os.environ.get("CC", CROSS_CC)) is None:
        missing.append(CROSS_CC)
    return missing


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m sq0h.gate1.proto", description=__doc__.split("\n")[0])
    ap.add_argument("--runs", type=int, help="injection runs, fixed in advance")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--model", choices=MODELS)
    ap.add_argument("--arm", choices=ARMS, default="supervisor",
                    help="supervisor (the SUT) or control (no supervisor); identical systems on this target")
    ap.add_argument("--out", help="output directory (default: a new temporary directory)")
    ap.add_argument("--elf", help="prebuilt target; default: build baremetal/ into OUT/build")
    ap.add_argument("--rounds", type=int, default=60000, help="workload rounds when building")
    ap.add_argument("--delay-frac", type=float, default=0.95,
                    help="delay ~ U(0, frac x reference duration) after continue")
    ap.add_argument("--max-steps", type=int, default=64,
                    help="after the stop, single-step U{0..max-steps-1} instructions (0: no stepping)")
    ap.add_argument("--timeout-factor", type=float, default=3.0,
                    help="wall timeout = max(factor x reference duration, reference + 5 s); hang budget = factor x "
                         "the reference's virtual duration")
    ap.add_argument("--no-icount", action="store_true",
                    help="run QEMU without -icount (G5, G7 and the counter half of G10 are then not mitigated)")
    ap.add_argument("--probe", action="store_true", help="print what the gdbstub exposes and exit")
    a = ap.parse_args(argv)
    if not a.probe and (a.runs is None or a.model is None):
        ap.error("--runs and --model are required unless --probe")
    out = Path(a.out) if a.out else Path(tempfile.mkdtemp(prefix="sq0h-gate1-"))
    out.mkdir(parents=True, exist_ok=True)
    sut = SUT(kernel="", icount=None if a.no_icount else ICOUNT)
    missing = _prereqs(sut, need_cc=a.elf is None)
    if missing:
        print("missing: " + ", ".join(missing), file=sys.stderr)
        return 2
    target = load_target(Path(a.elf)) if a.elf else build_target(out / "build", a.rounds)
    sut.kernel = target.elf
    if a.probe:
        print(json.dumps(probe(sut, target, out / "probe"), indent=2, default=str))
        return 0
    meta = {"command": "python3 -m sq0h.gate1.proto " + " ".join(argv if argv is not None else sys.argv[1:]),
            "qemu": qemu_version(sut.qemu), "sut": asdict(sut), "elf_sha256": target.sha256,
            "rounds": target.rounds, "model": a.model, "runs": a.runs, "seed": a.seed, "arm": a.arm,
            "arms_identical": True,
            "arm_note": "the HS stand-in has no recovery; the supervisor and control arms run the same ELF and QEMU "
                        "command, so they are the same system and survival in either is masking",
            "delay_frac": a.delay_frac, "max_steps": a.max_steps, "timeout_factor": a.timeout_factor,
            "buf": [hex(v) for v in target.buf], "guest_text": [hex(v) for v in target.guest_text],
            "trap_path_derived": bool(target.trap_paths()), "trap_path_error": getattr(target, "trap_path_error", None),
            "host_loadavg_start": os.getloadavg(), "caveats": CAVEATS,
            "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    ref = reference_run(sut, target, out / "ref")
    meta["reference"] = {k: v for k, v in ref.items() if k not in ("trace_pairs", "console_text")}
    meta["reference"]["trace_pairs"] = [[c, hex(e)] for c, e in ref["trace_pairs"]]
    print(f"reference: digest {ref['digest']} in {ref['duration_s']:.2f} s (indicative wall time), virtual "
          f"{ref['vclock_end']} ns, checks {ref['checks']}")
    if not ref["ok"]:
        print("reference run failed its checks; no injections (G6)", file=sys.stderr)
        (out / "summary.json").write_text(json.dumps({"meta": meta}, indent=2, default=str))
        return 1
    runs = []
    with open(out / "runs.jsonl", "w") as f:
        for i in range(a.runs):
            rec = injection_run(sut, target, a.model, seed=a.seed, index=i, ref=ref, workdir=out / "runs" / f"{i:04d}",
                                delay_frac=a.delay_frac, timeout_factor=a.timeout_factor, max_steps=a.max_steps,
                                arm=a.arm)
            runs.append(rec)
            f.write(json.dumps(rec, default=str) + "\n")
            f.flush()
            inj = rec.get("injection", {})
            print(f"run {i:3d}: delay {rec['delay_s']:.3f} s +{rec['steps_taken']:2d}/{rec['steps_drawn']:2d} steps  "
                  f"mode {rec.get('mode', '?'):3s} pc {rec.get('pc', '?')}  {inj.get('target', rec['choice'])} "
                  f"bit {inj.get('bit', '?')}  owner {rec.get('owner')}  => {rec['outcome']}"
                  + (f" ({rec['sdc_kind']})" if rec.get("sdc_kind") else "")
                  + (f" [excluded: {rec['excluded_reason']}]" if rec.get("excluded_reason") else "")
                  + (f"  [{rec['error']}]" if rec["error"] else ""))
    summary = summarize(runs)
    meta["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    meta["host_loadavg_end"] = os.getloadavg()
    (out / "summary.json").write_text(json.dumps({"meta": meta, "summary": summary}, indent=2, default=str))
    print(format_summary(summary, a.model))
    print(f"output: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
