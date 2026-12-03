"""Byte layouts of sq0_pp.h's records, written from the header's comment text.

Source: `include/sq0_pp.h` on ws/wp1 @ fa33e47, the block comment "Request record"
and "Policy table v0", the #defines and `struct sq0_pp_verdict` [source]. Nothing is
derived from patch_policy.c. All multi-byte fields little-endian (header).

Fixed: the numbers below, transcribed from the header (they are the interface).
Free: every field of a record can be overridden, so tests can build malformed
records on purpose (`pack_request(..., length=..., type_=...)`).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

# ---- constants [source: sq0_pp.h #defines] ----------------------------------
TYPE_REQ = 0x5152
TYPE_VERDICT = 0x5156
VERSION = 0
REQ_HDR = 12
REQ_MAX = REQ_HDR + 8
POL_HDR = 16
POL_ROW = 20
POL_MAX_ROWS = 64
ISA_RV64 = 1
TGT_RAM = 1
ACCEPT = 1
REJECT = 2
RULE_NONE = 0xFFFF
POL_MAGIC = b"SQ0P"

# enum sq0_pp_reason, in declaration order [source: sq0_pp.h]
REASONS = ["OK", "BAD_ARGS", "POLICY_MALFORMED", "POLICY_VERSION", "REQ_TRUNCATED", "REQ_TYPE",
           "REQ_VERSION", "REQ_LENGTH", "ISA", "TARGET_CLASS", "FAULT_LEN", "LEN_MISMATCH",
           "PATCH_LEN", "NO_RULE", "WRONG_REPLACEMENT", "PATCH_CLASS"]
R = {name: i for i, name in enumerate(REASONS)}
R_N = len(REASONS)

#: The header's own one-line description of each reason [source: sq0_pp.h enum comments]
REASON_DOC = {
    "BAD_ARGS": "NULL pointer",
    "POLICY_MALFORMED": "magic, lengths, row contents",
    "REQ_TRUNCATED": "shorter than its header or than hdr.length",
    "REQ_LENGTH": "hdr.length != req_len or != 12 + fault_len + patch_len",
    "TARGET_CLASS": "patch target is not guest RAM (MMIO, unmapped, unresolved)",
    "FAULT_LEN": "fault bytes are not exactly one 2- or 4-byte instruction",
    "LEN_MISMATCH": "patch_len != fault_len",
    "PATCH_LEN": "patch bytes are not exactly one instruction of patch_len",
    "NO_RULE": "faulting instruction is not on the allowlist",
    "WRONG_REPLACEMENT": "on the allowlist, but not with this replacement",
    "PATCH_CLASS": "replacement does not decode as a no-op",
}

VERDICT_SIZE = 12          # "sizeof(struct sq0_pp_verdict) = 12" [source: sq0_pp.h]
_VERDICT = struct.Struct("<HHIBBH")
assert _VERDICT.size == VERDICT_SIZE


@dataclass(frozen=True)
class Verdict:
    rc: int
    type: int
    version: int
    length: int
    decision: int
    reason: int
    rule_index: int

    @classmethod
    def from_bytes(cls, rc: int, raw: bytes) -> "Verdict":
        return cls(rc, *_VERDICT.unpack(raw))

    def to_bytes(self) -> bytes:
        return struct.pack("<i", self.rc) + _VERDICT.pack(self.type, self.version, self.length,
                                                          self.decision, self.reason, self.rule_index)

    @property
    def accepted(self) -> bool:
        """Header: return 0 AND decision == ACCEPT; anything else is REJECT."""
        return self.rc == 0 and self.decision == ACCEPT

    @property
    def reason_name(self) -> str:
        return REASONS[self.reason] if self.reason < R_N else "UNKNOWN(%d)" % self.reason


@dataclass(frozen=True)
class Row:
    rule: int
    fault_len: int
    mask: bytes
    value: bytes
    patch: bytes
    isa: int = ISA_RV64
    target: int = TGT_RAM
    patch_len: int | None = None       # None: = fault_len
    pad: bytes = b"\0\0"

    def pack(self) -> bytes:
        pl = self.fault_len if self.patch_len is None else self.patch_len

        def four(b: bytes) -> bytes:
            return (bytes(b) + bytes(4))[:4]
        return (struct.pack("<HBBBB", self.rule, self.isa, self.target, self.fault_len & 0xFF, pl & 0xFF)
                + (bytes(self.pad) + bytes(2))[:2] + four(self.mask) + four(self.value) + four(self.patch))


def pack_policy(rows, version: int = VERSION, magic: bytes = POL_MAGIC, n_rows: int | None = None,
                total_length: int | None = None, row_size: int = POL_ROW, trailer: bytes = b"") -> bytes:
    """Policy table v0: "SQ0P", u16 version, u16 rows, u32 total length, u32 row size, rows."""
    body = b"".join(r.pack() if isinstance(r, Row) else bytes(r) for r in rows)
    n = len(rows) if n_rows is None else n_rows
    total = POL_HDR + len(body) + len(trailer) if total_length is None else total_length
    return magic[:4].ljust(4, b"\0") + struct.pack("<HHII", version, n, total, row_size) + body + trailer


@dataclass(frozen=True)
class PolicyRow:
    """A row as parsed back from table bytes (header layout), for the oracle."""
    index: int
    rule: int
    isa: int
    target: int
    fault_len: int
    patch_len: int
    pad: bytes
    mask: bytes
    value: bytes
    patch: bytes


def unpack_rows(pol: bytes, n_rows: int) -> list[PolicyRow]:
    rows = []
    for i in range(n_rows):
        b = pol[POL_HDR + i * POL_ROW: POL_HDR + (i + 1) * POL_ROW]
        if len(b) < POL_ROW:
            break
        rule, isa, tgt, fl, pl = struct.unpack_from("<HBBBB", b)
        rows.append(PolicyRow(i, rule, isa, tgt, fl, pl, b[6:8], b[8:12], b[12:16], b[16:20]))
    return rows


def pack_request(fault: bytes, patch: bytes, isa: int = ISA_RV64, target: int = TGT_RAM,
                 type_: int = TYPE_REQ, version: int = VERSION, length: int | None = None,
                 fault_len: int | None = None, patch_len: int | None = None) -> bytes:
    """Request record v0: u16 type, u16 version, u32 length, u8 isa, u8 target_class,
    u8 fault_len, u8 patch_len, fault_bytes, patch_bytes."""
    fl = len(fault) if fault_len is None else fault_len
    pl = len(patch) if patch_len is None else patch_len
    n = REQ_HDR + len(fault) + len(patch) if length is None else length
    return struct.pack("<HHIBBBB", type_ & 0xFFFF, version & 0xFFFF, n & 0xFFFFFFFF, isa & 0xFF,
                       target & 0xFF, fl & 0xFF, pl & 0xFF) + bytes(fault) + bytes(patch)


@dataclass(frozen=True)
class Request:
    """A request as parsed by the header's layout; `ok_header` False if shorter than 12 bytes."""
    raw: bytes
    type: int = 0
    version: int = 0
    length: int = 0
    isa: int = 0
    target: int = 0
    fault_len: int = 0
    patch_len: int = 0
    fault: bytes = b""
    patch: bytes = b""
    ok_header: bool = False

    @classmethod
    def parse(cls, raw: bytes) -> "Request":
        if len(raw) < REQ_HDR:
            return cls(raw)
        t, v, n, isa, tgt, fl, pl = struct.unpack_from("<HHIBBBB", raw)
        return cls(raw, t, v, n, isa, tgt, fl, pl, raw[REQ_HDR:REQ_HDR + fl],
                   raw[REQ_HDR + fl:REQ_HDR + fl + pl], True)
