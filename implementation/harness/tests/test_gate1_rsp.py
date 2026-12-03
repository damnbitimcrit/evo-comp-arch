"""Unit tests of the Gate 1 GDB remote-protocol client (sq0h/gate1/rsp.py), without QEMU.

Framing, checksums, `}` escaping, run-length encoding (including the order of
expansion and unescaping), the tolerant target-description reader, GDB-style
register numbering, and the client's ack/retransmit and multi-packet paths
against a scripted fake stub on a unix socket.
"""
import os
import random
import socket
import tempfile
import threading
import time

import pytest

from sq0h.gate1 import rsp as R


# ----------------------------------------------------------------------------
# checksums and framing
# ----------------------------------------------------------------------------

def test_checksum_known_values():
    assert R.checksum(b"") == b"00"
    assert R.checksum(b"OK") == b"9a"                   # 0x4f + 0x4b = 0x9a
    assert R.checksum(b"g") == b"67"
    assert R.checksum(b"qSupported") == b"%02x" % (sum(b"qSupported") & 0xFF)
    assert R.checksum(bytes([0xFF, 0x02])) == b"01"     # modulo 256


def test_frame_and_parse_roundtrip():
    f = R.frame(b"m80200000,4")
    assert f == b"$m80200000,4#" + R.checksum(b"m80200000,4")
    body, rest = R.parse_frame(b"++" + f + b"tail")
    assert body == b"m80200000,4" and rest == b"tail"


def test_frame_rejects_unescaped_specials():
    for c in b"#$}*":
        with pytest.raises(ValueError):
            R.frame(b"X" + bytes([c]))


def test_parse_frame_bad_checksum_and_incomplete():
    with pytest.raises(R.RSPError, match="checksum"):
        R.parse_frame(b"$OK#00")
    with pytest.raises(R.RSPError, match="incomplete"):
        R.parse_frame(b"$OK#9")
    with pytest.raises(R.RSPError):
        R.parse_frame(b"no frame")


def test_checksum_compare_is_case_insensitive():
    body, _ = R.parse_frame(b"$OK#9A")
    assert body == b"OK"


# ----------------------------------------------------------------------------
# escaping
# ----------------------------------------------------------------------------

def test_escape_vectors():
    assert R.escape(b"#") == b"}\x03"
    assert R.escape(b"$") == b"}\x04"
    assert R.escape(b"}") == b"}]"
    assert R.escape(b"*") == b"}\x0a"
    assert R.escape(b"abc") == b"abc"


def test_escape_roundtrip_all_bytes():
    data = bytes(range(256)) * 2
    e = R.escape(data)
    assert not any(c in b"#$*" for c in e)
    assert R.unescape(e) == data


def test_unescape_trailing_escape_is_error():
    with pytest.raises(R.RSPError):
        R.unescape(b"abc}")


# ----------------------------------------------------------------------------
# run-length encoding
# ----------------------------------------------------------------------------

def test_rle_manual_example():
    # GDB manual: "0* " encodes "0000" (space = 32 = 3 + 29 more copies).
    assert R.rle_expand(b"0* ") == b"0000"
    assert R.rle_expand(b'0*"00') == b"0" * 8           # manual: '"' = 34 -> 5 more, then "00"
    assert R.rle_expand(b"x*!y") == b"xxxxxy"           # '!' = 33 -> 4 more


def test_rle_marker_without_preceding_byte_is_error():
    with pytest.raises(R.RSPError):
        R.rle_expand(b"* ")
    with pytest.raises(R.RSPError):
        R.rle_expand(b"0*")


def test_rle_encode_avoids_forbidden_count_chars():
    for n in range(1, 400):
        enc = R.rle_encode(b"a" * n)
        assert R.rle_expand(enc) == b"a" * n
        counts = [enc[i + 1] for i in range(len(enc) - 1) if enc[i] == 0x2A]
        assert all(32 <= c <= 126 and c not in b"#$*" for c in counts), (n, enc)


def test_rle_roundtrip_random():
    rng = random.Random(20261202)
    for _ in range(300):
        data = bytes(rng.choice(b"0f  ab#$*}") for _ in range(rng.randrange(0, 80)))
        data = b"".join(bytes([c]) * rng.choice([1, 1, 2, 5, 9, 40]) for c in data)
        assert R.rle_expand(R.rle_encode(R.escape(data))) == R.escape(data)
        assert R.unescape(R.rle_expand(R.rle_encode(R.escape(data)))) == data


def test_expansion_precedes_unescaping():
    # Data "*" followed by four "\n": escaped "}\n" + "\n\n\n\n"; a stub may RLE the
    # run that starts at the escape's second byte: "}\n*!". GDB expands raw bytes
    # first, then unescapes; doing both in one pass would repeat '*' instead.
    data = b"*\n\n\n\n"
    wire = b"}\n*!"
    assert R.rle_expand(wire) == b"}\n\n\n\n\n"
    assert R.unescape(R.rle_expand(wire)) == data


# ----------------------------------------------------------------------------
# target description
# ----------------------------------------------------------------------------

QEMU_TARGET = (b'<?xml version="1.0"?><!DOCTYPE target SYSTEM "gdb-target.dtd"><target>'
               b'<architecture>riscv:rv64</architecture><xi:include href="cpu.xml"/>'
               b'<xi:include href="fpu.xml"/><xi:include href="virtual.xml"/>'
               b'<xi:include href="csr.xml"/></target>')
DOCS = {
    "cpu.xml": b'<?xml version="1.0"?><!-- c --><feature name="org.gnu.gdb.riscv.cpu">'
               + b"".join(b'<reg name="x%d" bitsize="64" type="int"/>' % i for i in range(32))
               + b'<reg name="pc" bitsize="64" type="code_ptr"/></feature>',
    "fpu.xml": b'<feature name="org.gnu.gdb.riscv.fpu">'
               + b"".join(b'<reg name="ft%d" bitsize="64"/>' % i for i in range(32)) + b"</feature>",
    "virtual.xml": b'<feature name="org.gnu.gdb.riscv.virtual">\n  <reg name="priv" bitsize="64"/>\n</feature>',
    "csr.xml": b"<feature name='org.gnu.gdb.riscv.csr'><reg name=\"sstatus\" bitsize=\"64\" regnum=\"322\"/>"
               b"<!-- <reg name=\"commented\" bitsize=\"64\"/> -->"
               b"<reg name=\"hstatus\" bitsize=\"64\" regnum=\"1602\"/><reg name=\"next\" bitsize=\"32\"/></feature>",
}


def test_stdlib_xml_parser_rejects_qemu_target_xml():
    import xml.etree.ElementTree as ET
    with pytest.raises(ET.ParseError):                   # undeclared xi: prefix (the 2026-11-30 failure)
        ET.fromstring(QEMU_TARGET)


def test_scan_and_number_registers():
    items = R.scan_target_xml(QEMU_TARGET)
    assert [k for k, _ in items] == ["include"] * 4
    regs = R.number_registers(items, lambda href: DOCS[href])
    num = {n: k for n, k, _ in regs}
    size = {n: b for n, _, b in regs}
    assert num["x0"] == 0 and num["pc"] == 32 and num["ft0"] == 33 and num["ft31"] == 64
    assert num["priv"] == 65                              # QEMU 8.2.2 numbering, measured
    assert num["sstatus"] == 322 and num["hstatus"] == 1602 and num["next"] == 1603
    assert "commented" not in num and size["next"] == 32


# ----------------------------------------------------------------------------
# client against a scripted fake stub
# ----------------------------------------------------------------------------

class FakeStub:
    """Serves one client on a unix socket. `handler(body) -> list of reply bodies`
    (already escaped/RLE-encoded as they should appear on the wire)."""

    def __init__(self, handler, nak_first=0, corrupt_first=0):
        self.dir = tempfile.mkdtemp(prefix="sq0rsp-")
        self.path = os.path.join(self.dir, "s")
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(self.path)
        self.srv.listen(1)
        self.handler = handler
        self.nak_first = nak_first
        self.corrupt_first = corrupt_first
        self.received = []
        self.client_acks = []
        self.t = threading.Thread(target=self._serve, daemon=True)
        self.t.start()

    def _send(self, conn, body):
        while self.corrupt_first > 0:
            self.corrupt_first -= 1
            conn.sendall(b"$" + body + b"#" + (b"00" if R.checksum(body) != b"00" else b"01"))
            self.client_acks.append(conn.recv(1))
        conn.sendall(b"$" + body + b"#" + R.checksum(body))
        self.client_acks.append(conn.recv(1))

    def _serve(self):
        conn, _ = self.srv.accept()
        buf = b""
        try:
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    return
                buf += chunk
                while True:
                    if buf[:1] == b"\x03":
                        buf = buf[1:]
                        self.received.append(b"\x03")
                        for r in self.handler(b"\x03"):
                            self._send(conn, r)
                        continue
                    if b"#" not in buf or len(buf) < buf.index(b"#") + 3:
                        break
                    body, buf = R.parse_frame(buf)
                    self.received.append(body)
                    if self.nak_first > 0:
                        self.nak_first -= 1
                        conn.sendall(b"-")
                        continue
                    conn.sendall(b"+")
                    for r in self.handler(body):
                        self._send(conn, r)
        except OSError:
            return

    def close(self):
        self.srv.close()


def _qemu_like(body):
    if body.startswith(b"qSupported"):
        return [b"PacketSize=1000;qXfer:features:read+"]
    if body.startswith(b"qXfer:features:read:"):
        annex, rng = body[len(b"qXfer:features:read:"):].rsplit(b":", 1)
        off, ln = (int(x, 16) for x in rng.split(b","))
        doc = QEMU_TARGET if annex == b"target.xml" else DOCS[annex.decode()]
        ln = min(ln, 40)                                 # force chunking
        part = doc[off:off + ln]
        kind = b"l" if off + ln >= len(doc) else b"m"
        return [R.rle_encode(kind + R.escape(part))]
    if body == b"p20":
        return [R.rle_encode((0x80200000).to_bytes(8, "little").hex().encode())]
    if body.startswith(b"P"):
        return [b"OK"]
    if body == b"\x03":
        return [b"T02thread:01;"]
    if body.startswith(b"qRcmd,"):
        return [b"O" + b" V      =   1\n".hex().encode(), b"O" + b" pc  0\n".hex().encode(), b"OK"]
    return [b""]


def test_client_handshake_xfer_registers_monitor():
    stub = FakeStub(_qemu_like)
    try:
        c = R.RSP(stub.path, timeout=5)
        assert c.supported.startswith(b"PacketSize")
        regs = c.load_registers()
        assert regs["priv"] == 65 and regs["hstatus"] == 1602
        assert c.features["org.gnu.gdb.riscv.virtual"] == ["priv"]
        assert c.read_reg("pc") == 0x80200000            # reply arrives run-length encoded
        c.write_reg("pc", 0x80200004)
        assert any(b.startswith(b"P20=0400208000000000") for b in stub.received)
        assert c.interrupt() == b"T02thread:01;"
        assert "V      =   1" in c.monitor("info registers")
        assert stub.received[-1] == b"qRcmd," + b"info registers".hex().encode()
        c.close()
    finally:
        stub.close()


def test_client_retransmits_after_nak():
    stub = FakeStub(_qemu_like, nak_first=2)
    try:
        c = R.RSP(stub.path, timeout=5)
        assert c.supported.startswith(b"PacketSize")
        assert [b for b in stub.received if b.startswith(b"qSupported")].__len__() == 3
        c.close()
    finally:
        stub.close()


def test_client_naks_a_corrupted_reply_and_reads_the_retransmission():
    stub = FakeStub(_qemu_like, corrupt_first=1)
    try:
        c = R.RSP(stub.path, timeout=5)
        assert c.supported.startswith(b"PacketSize")
        deadline = time.monotonic() + 5                  # the stub records acks on its own thread
        while len(stub.client_acks) < 2 and time.monotonic() < deadline:
            time.sleep(0.005)
        assert stub.client_acks[:2] == [b"-", b"+"]
        c.close()
    finally:
        stub.close()


def test_client_gives_up_after_three_corrupted_replies():
    stub = FakeStub(_qemu_like, corrupt_first=3)
    try:
        with pytest.raises(R.RSPError, match="bad checksum"):
            R.RSP(stub.path, timeout=5)
    finally:
        stub.close()


def test_client_gives_up_after_three_naks():
    stub = FakeStub(_qemu_like, nak_first=3)
    try:
        with pytest.raises(R.RSPError, match="not acknowledged"):
            R.RSP(stub.path, timeout=5)
    finally:
        stub.close()


def test_connect_failure_is_rsp_error(tmp_path):
    with pytest.raises(R.RSPError):
        R.RSP(str(tmp_path / "absent.sock"), timeout=1)
