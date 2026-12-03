"""Minimal GDB remote serial protocol client for QEMU's gdbstub (Gate 1 injector).

Only what fault injection needs: stop, continue, read and write registers,
read and write memory (virtual, or system-physical through QEMU's
`Qqemu.PhyMemMode:1`), monitor commands (`qRcmd`), and the target description
to number registers. No code from wp1 or from GDB is used.

Address spaces (review gate1-injector G9). `Qqemu.PhyMemMode:1` reaches QEMU's
SYSTEM-physical address space, not the guest's physical space: they coincide
only while hgatp is Bare. `flip_mem_bit` therefore takes a guest-physical
address and translates it itself, walking hgatp's G-stage tables through
PhyMemMode reads (`g_stage_translate`); it refuses an address the G-stage does
not map. `flip_sys_mem_bit` is the raw system-physical primitive. The gdbstub's
own virtual-mode view of guest memory is not used for this.
[Details of an unresolved upstream issue are kept in the project's private repository.]

Protocol references:
- framing `$body#cs` with cs the modulo-256 sum of the body; `+`/`-` acknowledgment
  and retransmission; escaping with 0x7d and XOR 0x20, where `#`, `$` and `}` must
  always be escaped and a stub must also escape `*`; run-length encoding, a count n
  sent as n+29, never as `#` or `$` or above 126 ("0* " is "0000", `0*"00` is eight
  zeros) [source: GDB manual, "Remote Protocol" > "Overview", read 2026-12-02 at
  sourceware.org/gdb/current/onlinedocs];
- packet syntax (`?`, `p`, `P`, `m`, `M`, `c`, `s`, `k`, the 0x03 byte, `qSupported`,
  `qXfer:features:read`, `qRcmd`) [unverified as a citation: from memory of the
  manual's "Packets" section]. Each is exercised against QEMU 8.2.2 [measured], except
  that `k` was only observed not to end a running QEMU;
- `qqemu.PhyMemMode` / `Qqemu.PhyMemMode:1|0` [source: QEMU documentation
  system/gdb.rst, "Examining physical memory", master branch, read 2026-12-02;
  behaviour on 8.2.2 measured, README.md].
Decoding order: a received frame is run-length expanded on its raw bytes (the byte
before `*` is repeated as sent), and only binary replies (here `qXfer`) are then
unescaped. That is the inverse of a stub that escapes and then run-length encodes
[reasoned; test_expansion_precedes_unescaping], and is what GDB's read_frame does
[unverified: from memory of gdb/remote.c].

Fixed: one connection, acknowledged mode (no QStartNoAckMode), all-stop.
Free: the address (unix socket path or (host, port)) and the timeout.

QEMU 8.2.2 facts this module depends on [measured 2026-12-02, README.md]:
- target.xml uses `<xi:include>` without declaring the `xi` namespace, so a
  namespace-aware XML parser rejects it ("unbound prefix"); this module scans the
  description with a tolerant regular-expression reader instead. That was the
  cause of the 2026-11-30 failure of this client (it raised in load_registers).
- Attaching stops the VM: a workload that had printed 62 progress lines before
  the attach had still printed 62 1.5 s later, `?` answered T05, and it finished
  after `c`. So a client that attaches and never sends `c` sees no output. On
  2026-11-30 the target could not print at all (link-map defect, README.md), so
  that, the XML failure and the attach pause each suffice to explain the silent
  -gdb attempt; which of them that attempt hit first is not known.
- A `k` sent while the VM runs did not end QEMU within 5 s; it apparently only
  stopped the VM (QEMU treats bytes received while running as a stop request
  [unverified: from memory of QEMU's gdbstub source]). Callers terminate the
  process themselves (proto.Session.close).
"""
from __future__ import annotations

import re
import socket

SPECIAL = b"#$}*"


class RSPError(RuntimeError):
    pass


# ----------------------------------------------------------------------------
# Framing (pure functions; unit-tested without QEMU)
# ----------------------------------------------------------------------------

def checksum(data: bytes) -> bytes:
    """Two lower-case hex digits: the sum of the frame body's bytes modulo 256."""
    return b"%02x" % (sum(data) & 0xFF)


def escape(data: bytes) -> bytes:
    """Escape binary data: `#`, `$`, `}` and `*` become `}` followed by byte ^ 0x20."""
    out = bytearray()
    for c in data:
        if c in SPECIAL:
            out += bytes([0x7D, c ^ 0x20])
        else:
            out.append(c)
    return bytes(out)


def unescape(data: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(data):
        c = data[i]
        if c == 0x7D:
            if i + 1 >= len(data):
                raise RSPError("escape character at end of data")
            out.append(data[i + 1] ^ 0x20)
            i += 2
        else:
            out.append(c)
            i += 1
    return bytes(out)


def rle_expand(body: bytes) -> bytes:
    """Expand run-length encoding in a received frame body.

    `X*c` stands for X followed by (ord(c) - 29) more copies of X, where X is the
    byte before `*` as sent (raw, before any unescaping), as GDB's read_frame does.
    """
    out = bytearray()
    i = 0
    while i < len(body):
        c = body[i]
        if c == 0x2A:                                    # '*'
            if not out or i + 1 >= len(body):
                raise RSPError("run-length marker without a preceding byte or count")
            n = body[i + 1] - 29
            if n < 0:
                raise RSPError(f"bad run-length count byte {body[i + 1]:#x}")
            out += bytes([out[-1]]) * n
            i += 2
        else:
            out.append(c)
            i += 1
    return bytes(out)


def rle_encode(data: bytes) -> bytes:
    """Run-length encode `data` as a remote stub may (used by tests and fakes).

    Runs of 4 or more identical bytes become X*c with c = chr(extra + 29); counts
    whose character would be `#`, `$`, `*` or beyond `~` are shortened, as the
    GDB manual requires.
    """
    out = bytearray()
    i = 0
    while i < len(data):
        c = data[i]
        j = i + 1
        while j < len(data) and data[j] == c:
            j += 1
        extra = j - i - 1
        out.append(c)
        while extra > 0:
            n = min(extra, 126 - 29)
            while chr(n + 29) in "#$*":
                n -= 1
            if n < 3:
                out += bytes([c]) * extra
                break
            out += b"*" + bytes([n + 29])
            extra -= n
            if extra > 0:
                out.append(c)
                extra -= 1
        i = j
    return bytes(out)


def frame(payload: bytes) -> bytes:
    """A complete outgoing packet `$payload#cs`. The payload must already be
    escaped if it carries binary data; text payloads may not contain `#$}*`."""
    if any(c in SPECIAL for c in payload):
        raise ValueError("payload contains #, $, } or *; escape binary data first")
    return b"$" + payload + b"#" + checksum(payload)


def parse_frame(raw: bytes) -> tuple[bytes, bytes]:
    """Split one `$body#cs` frame off the front of `raw` (leading noise such as
    acks is skipped). Returns (body, rest). Raises RSPError on a bad checksum or
    an incomplete frame."""
    s = raw.find(b"$")
    if s < 0:
        raise RSPError("no frame start")
    e = raw.find(b"#", s + 1)
    if e < 0 or e + 3 > len(raw):
        raise RSPError("incomplete frame")
    body = raw[s + 1:e]
    if checksum(body) != raw[e + 1:e + 3].lower():
        raise RSPError("bad checksum")
    return body, raw[e + 3:]


_REG_OR_INCLUDE = re.compile(rb"<\s*(xi:include|include|reg)\b([^>]*?)/?>", re.S)
_ATTR = re.compile(rb"""([A-Za-z_:][-A-Za-z0-9_:.]*)\s*=\s*("([^"]*)"|'([^']*)')""")


def scan_target_xml(xml: bytes) -> list[tuple[str, dict[str, str]]]:
    """Return ('reg' | 'include', attributes) in document order.

    A tolerant reader: QEMU's target.xml uses an undeclared `xi:` prefix, which
    namespace-aware parsers reject. Comments are removed first."""
    xml = re.sub(rb"<!--.*?-->", b"", xml, flags=re.S)
    out = []
    for m in _REG_OR_INCLUDE.finditer(xml):
        tag = m.group(1).decode()
        attrs = {a.group(1).decode(): (a.group(3) if a.group(3) is not None else a.group(4)).decode()
                 for a in _ATTR.finditer(m.group(2))}
        out.append(("reg" if tag == "reg" else "include", attrs))
    return out


def number_registers(entries, fetch) -> list[tuple[str, int, int]]:
    """Number registers as GDB does: in document order across includes, a
    `regnum` attribute resetting the counter. `fetch(href)` returns an included
    document's bytes. Returns (name, number, bitsize)."""
    regs: list[tuple[str, int, int]] = []
    counter = 0

    def walk(items):
        nonlocal counter
        for kind, attrs in items:
            if kind == "include":
                walk(scan_target_xml(fetch(attrs["href"])))
            else:
                if "regnum" in attrs:
                    counter = int(attrs["regnum"])
                regs.append((attrs["name"], counter, int(attrs.get("bitsize", "64"))))
                counter += 1

    walk(entries)
    return regs


# ----------------------------------------------------------------------------
# Client
# ----------------------------------------------------------------------------

class RSP:
    def __init__(self, address, timeout: float = 20.0):
        """`address`: a filesystem path (unix socket) or (host, port)."""
        fam = socket.AF_UNIX if isinstance(address, str) else socket.AF_INET
        self.sock = socket.socket(fam, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        try:
            self.sock.connect(address)
        except OSError as e:
            self.sock.close()
            raise RSPError(f"connect {address}: {e}") from e
        self.buf = b""
        self.regnums: dict[str, int] = {}
        self.regsizes: dict[str, int] = {}
        self.features: dict[str, list[str]] = {}
        self.supported = self.cmd(b"qSupported:multiprocess-;swbreak+;hwbreak+;xmlRegisters=riscv")

    # -- framing --------------------------------------------------------------
    def _read_byte(self) -> int:
        while not self.buf:
            try:
                chunk = self.sock.recv(65536)
            except (TimeoutError, socket.timeout) as e:
                raise RSPError("timeout waiting for the stub") from e
            if not chunk:
                raise RSPError("connection closed")
            self.buf += chunk
        c = self.buf[0]
        self.buf = self.buf[1:]
        return c

    def _read_packet(self, tries: int = 3) -> bytes:
        """Read one frame and acknowledge it; return its run-length-expanded body.
        A frame with a bad checksum is answered with `-` and the stub's
        retransmission is read, up to `tries` frames."""
        for _ in range(tries):
            while self._read_byte() != ord("$"):
                pass
            body = bytearray()
            while (c := self._read_byte()) != ord("#"):
                body.append(c)
            cs = bytes([self._read_byte(), self._read_byte()])
            if checksum(bytes(body)) == cs.lower():
                self.sock.sendall(b"+")
                return rle_expand(bytes(body))
            self.sock.sendall(b"-")
        raise RSPError(f"bad checksum on {tries} consecutive frames")

    def _send(self, payload: bytes) -> None:
        pkt = frame(payload)
        for _ in range(3):
            self.sock.sendall(pkt)
            c = self._read_byte()
            while c not in (ord("+"), ord("-")):
                c = self._read_byte()
            if c == ord("+"):
                return
        raise RSPError("packet not acknowledged")

    def cmd(self, payload: bytes, binary: bool = False) -> bytes:
        self._send(payload)
        r = self._read_packet()
        return unescape(r) if binary else r

    # -- execution control ----------------------------------------------------
    def stop_reason(self) -> bytes:
        return self.cmd(b"?")

    def interrupt(self) -> bytes:
        """Stop a running target: send the 0x03 byte, return the stop reply."""
        self.sock.sendall(b"\x03")
        return self._read_packet()

    def cont(self) -> None:
        """Resume; the stop reply, if any, is read by a later interrupt()."""
        self._send(b"c")

    def step(self) -> bytes:
        """Execute one instruction; returns the stop reply. Blocks (until the
        socket timeout) if the hart is halted in wfi with no interrupt pending."""
        self._send(b"s")
        return self._read_packet()

    def step_probe(self, timeout: float = 0.3) -> dict:
        """Let the stopped hart execute one instruction, with a time limit.

        A running hart completes a single step at once. A hart halted in wfi
        with no interrupt pending does not: QEMU then holds the step [measured
        2026-12-02: no stop reply within 0.3 s]. After the limit this sends 0x03,
        which QEMU answers with T02, the pc unchanged [measured]. A 0x03 sent to
        a stopped target gets no reply [measured], so a late step reply racing
        the 0x03 cannot leave a stray packet: at most one reply is pending.
        Returns {"step_completed": bool, "reply": str}."""
        self._send(b"s")
        old = self.sock.gettimeout()
        self.sock.settimeout(timeout)
        try:
            return {"step_completed": True, "reply": self._read_packet().decode(errors="replace")}
        except RSPError as e:
            if "timeout" not in str(e):
                raise
        finally:
            self.sock.settimeout(old)
        self.sock.sendall(b"\x03")
        return {"step_completed": False, "reply": self._read_packet().decode(errors="replace")}

    def kill(self) -> None:
        try:
            self.sock.sendall(frame(b"k"))
        except OSError:
            pass

    # -- target description ----------------------------------------------------
    def xfer(self, annex: str) -> bytes:
        out = b""
        off = 0
        while True:
            r = self.cmd(b"qXfer:features:read:%s:%x,%x" % (annex.encode(), off, 0x800), binary=True)
            if not r or r[:1] not in (b"m", b"l"):
                raise RSPError(f"qXfer {annex}: {r[:40]!r}")
            out += r[1:]
            off += len(r) - 1
            if r[:1] == b"l":
                return out

    def load_registers(self) -> dict[str, int]:
        docs: dict[str, bytes] = {}

        def fetch(href):
            docs[href] = self.xfer(href)
            return docs[href]

        regs = number_registers(scan_target_xml(fetch("target.xml")), fetch)
        self.regnums = {n: k for n, k, _ in regs}
        self.regsizes = {n: b for n, _, b in regs}
        self.features = {}
        for href, xml in docs.items():
            m = re.search(rb'<feature\s+name="([^"]+)"', xml)
            if m:
                self.features[m.group(1).decode()] = [a["name"] for k, a in scan_target_xml(xml) if k == "reg"]
        return self.regnums

    def read_reg(self, name: str) -> int:
        r = self.cmd(b"p%x" % self.regnums[name])
        if not r or r.startswith(b"E"):
            raise RSPError(f"read {name}: {r!r}")
        return int.from_bytes(bytes.fromhex(r.decode()), "little")

    def write_reg(self, name: str, value: int) -> None:
        size = self.regsizes.get(name, 64) // 8
        r = self.cmd(b"P%x=%s" % (self.regnums[name], value.to_bytes(size, "little").hex().encode()))
        if r != b"OK":
            raise RSPError(f"write {name}: {r!r}")

    # -- memory ---------------------------------------------------------------
    def phys_mode(self, on: bool) -> None:
        r = self.cmd(b"Qqemu.PhyMemMode:%d" % (1 if on else 0))
        if r != b"OK":
            raise RSPError(f"PhyMemMode: {r!r}")

    def phys_mode_query(self) -> bytes:
        return self.cmd(b"qqemu.PhyMemMode")

    def read_mem(self, addr: int, length: int) -> bytes:
        r = self.cmd(b"m%x,%x" % (addr, length))
        if r.startswith(b"E") or len(r) != 2 * length:
            raise RSPError(f"read {addr:#x}: {r[:20]!r}")
        return bytes.fromhex(r.decode())

    def write_mem(self, addr: int, data: bytes) -> None:
        r = self.cmd(b"M%x,%x:%s" % (addr, len(data), data.hex().encode()))
        if r != b"OK":
            raise RSPError(f"write {addr:#x}: {r!r}")

    # -- monitor --------------------------------------------------------------
    def monitor(self, command: str) -> str:
        """Run a QEMU monitor command through `qRcmd`; returns its console text."""
        self._send(b"qRcmd," + command.encode().hex().encode())
        out = bytearray()
        while True:
            r = self._read_packet()
            if r.startswith(b"O") and r != b"OK":
                out += bytes.fromhex(r[1:].decode())
            elif r == b"OK" or r == b"":
                return out.decode(errors="replace")
            else:
                raise RSPError(f"qRcmd {command!r}: {r[:40]!r}")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def flip_reg_bit(rsp: RSP, name: str, bit: int) -> tuple[int, int]:
    old = rsp.read_reg(name)
    new = old ^ (1 << bit)
    rsp.write_reg(name, new)
    if rsp.read_reg(name) != new:
        raise RSPError(f"register {name} did not take the flipped value")
    return old, new


def flip_sys_mem_bit(rsp: RSP, spa: int, bit: int) -> tuple[int, int]:
    """Flip bit `bit` (0..7) of the byte at SYSTEM-physical `spa`, read back.

    The read-back goes through the same QEMU path as the write, so it confirms
    the byte in RAM, not that translated code was invalidated (README.md,
    "Independence of the injector")."""
    rsp.phys_mode(True)
    try:
        old = rsp.read_mem(spa, 1)[0]
        new = old ^ (1 << bit)
        rsp.write_mem(spa, bytes([new]))
        if rsp.read_mem(spa, 1)[0] != new:
            raise RSPError(f"memory at {spa:#x} did not take the flipped value")
    finally:
        rsp.phys_mode(False)
    return old, new


#: hgatp MODE -> (levels, name). RISC-V privileged spec, H extension, "hgatp"
#: and "Guest Physical Address Translation" [unverified as a citation: from
#: memory; the Sv39x4 walk is checked against QEMU in
#: tests/test_gate1_proto.py::test_g_stage_walk_matches_qemu].
G_STAGE_MODES = {8: (3, "Sv39x4"), 9: (4, "Sv48x4"), 10: (5, "Sv57x4")}


def g_stage_walk(read_u64, hgatp: int, gpa: int) -> dict:
    """Translate guest-physical `gpa` through the G-stage rooted at `hgatp`.

    `read_u64(spa)` reads one 8-byte PTE at a system-physical address. Returns
    {"gpa", "spa", "hgatp_mode", "levels_walked", "leaf_pte", "leaf_level",
    "perm"}. Raises RSPError when the G-stage does not map `gpa` for guest
    access: an invalid or reserved PTE, a misaligned superpage, GPA bits above
    the mode's width, or a leaf with U=0 (G-stage accesses are user-level, so a
    U=0 leaf is not guest-accessible). Bare: spa = gpa.

    Walk: the root table is 16 KiB (four pages) and its index is 2 bits wider
    than the other levels' 9 bits; PTE fields V(0) R(1) W(2) X(3) U(4) A(6) D(7),
    PPN in bits 53:10."""
    mode = hgatp >> 60
    if mode == 0:
        return {"gpa": gpa, "spa": gpa, "hgatp_mode": "Bare", "levels_walked": 0, "leaf_pte": None,
                "leaf_level": None, "perm": "rwxu (Bare)"}
    if mode not in G_STAGE_MODES:
        raise RSPError(f"hgatp mode {mode} not supported")
    levels, name = G_STAGE_MODES[mode]
    width = 12 + 9 * levels + 2
    if gpa >> width:
        raise RSPError(f"guest-physical {gpa:#x} exceeds {name}'s {width}-bit space")
    table = (hgatp & ((1 << 44) - 1)) << 12
    for i in range(levels - 1, -1, -1):
        bits = 11 if i == levels - 1 else 9
        idx = (gpa >> (12 + 9 * i)) & ((1 << bits) - 1)
        pte = read_u64(table + 8 * idx)
        v, r, w, x, u = pte & 1, (pte >> 1) & 1, (pte >> 2) & 1, (pte >> 3) & 1, (pte >> 4) & 1
        if not v or (w and not r):
            raise RSPError(f"G-stage ({name}) does not map guest-physical {gpa:#x}: level {i} PTE {pte:#x} at "
                           f"{table + 8 * idx:#x} is {'invalid' if not v else 'reserved (W without R)'}")
        ppn = (pte >> 10) & ((1 << 44) - 1)
        if r or x:
            if i and ppn & ((1 << (9 * i)) - 1):
                raise RSPError(f"G-stage ({name}) misaligned superpage at level {i} for {gpa:#x}")
            if not u:
                raise RSPError(f"G-stage ({name}) leaf for {gpa:#x} has U=0: not guest-accessible")
            off_bits = 12 + 9 * i
            spa = ((ppn >> (9 * i)) << off_bits) | (gpa & ((1 << off_bits) - 1))
            perm = "".join(c for c, b in (("r", r), ("w", w), ("x", x), ("u", u)) if b)
            return {"gpa": gpa, "spa": spa, "hgatp_mode": name, "levels_walked": levels - i, "leaf_pte": pte,
                    "leaf_level": i, "perm": perm}
        table = ppn << 12
    raise RSPError(f"G-stage ({name}) walk for {gpa:#x} ended without a leaf")


def g_stage_translate(rsp: RSP, gpa: int) -> dict:
    """g_stage_walk with hgatp and the page tables read through the gdbstub
    (hgatp by name: not one of the CSRs QEMU swaps at V changes; PTEs through
    PhyMemMode). A target without the H extension has no hgatp: Bare."""
    hgatp = rsp.read_reg("hgatp") if "hgatp" in rsp.regnums else 0
    if hgatp >> 60 == 0:
        t = g_stage_walk(None, hgatp, gpa)
    else:
        rsp.phys_mode(True)
        try:
            t = g_stage_walk(lambda a: int.from_bytes(rsp.read_mem(a, 8), "little"), hgatp, gpa)
        finally:
            rsp.phys_mode(False)
    t["hgatp"] = hgatp
    return t


def read_guest_phys(rsp: RSP, gpa: int, length: int) -> bytes:
    """Read `length` bytes at guest-physical `gpa` (not crossing a 4 KiB page)."""
    if (gpa & 0xFFF) + length > 0x1000:
        raise ValueError("read crosses a page")
    spa = g_stage_translate(rsp, gpa)["spa"]
    rsp.phys_mode(True)
    try:
        return rsp.read_mem(spa, length)
    finally:
        rsp.phys_mode(False)


def flip_mem_bit(rsp: RSP, gpa: int, bit: int, info: dict | None = None) -> tuple[int, int]:
    """Flip bit `bit` (0..7) of the byte at GUEST-physical `gpa`, read back.

    Translates `gpa` through the G-stage (g_stage_translate) and flips the
    system-physical byte it maps to; raises RSPError if the G-stage does not
    map it. Before 0.2.x this wrote `gpa` as a system-physical address, which
    missed the guest under any non-Bare hgatp (review G9). If `info` is given it
    receives the translation (gpa, spa, hgatp, mode, leaf)."""
    t = g_stage_translate(rsp, gpa)
    old, new = flip_sys_mem_bit(rsp, t["spa"], bit)
    if info is not None:
        info.update(t)
    return old, new
