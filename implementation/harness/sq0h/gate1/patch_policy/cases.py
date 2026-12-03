"""Hand-built requests and tables, one or more per documented reject reason of sq0_pp.h.

Each case is (id, policy bytes or None, request bytes or None, reason, pure):
  * the oracle must find `reason` TRUE for the bytes (checked by the tests: a case that
    does not make its reason true is a broken test, not a finding);
  * `pure`: the oracle finds no other true reason, so the header alone fixes the answer;
  * not pure: several documented conditions hold at once and the header gives no
    precedence. Conformance asks only that the returned reason is true (the oracle) and that
    every reason is returned by some case (reachability). Which of the true reasons wp1's
    library returns is its own order: `want` records it, and the tests check it as
    CHARACTERISATION (README G3), never as conformance.
    Some reasons have no pure case with a well-formed table: ISA (every valid row is RV64,
    so NO_RULE is also true), LEN_MISMATCH (rows have patch_len == fault_len, so
    WRONG_REPLACEMENT or NO_RULE is also true), PATCH_LEN (a patch that is not one
    instruction is not a no-op either, so PATCH_CLASS is also true) [reasoned from the
    header's row-match rule and the two-no-op reading]. WRONG_REPLACEMENT is pure only when
    the request's replacement is a no-op (otherwise PATCH_CLASS, "replacement does not decode
    as a no-op", is also true whatever the table: review patch-policy-suite S5).

Kill inputs added after review patch-policy-suite (S1, S2), marked "(K120a)" etc.: a request
of one length paired with a row whose patch BEGINS with a no-op of the other length. wp1's
library compares the patch over the request's length, which is sound only while its
LEN_MISMATCH check and its row check patch_len == fault_len hold; without either it accepts
a replacement that covers half the trapping instruction, or runs over the next one. The
shipped table and the fuzz never pair lengths like this (about 1 draw in 65,536 for random
row patches) [source: review section 2.2].

Fixed: the instruction bytes below (built with rv.py's encoder). Free: nothing.
"""
from __future__ import annotations

from sq0h.gate1.patch_policy import layout as L
from sq0h.gate1.patch_policy import rv

NOP4, NOP2 = rv.NOP4, rv.NOP2
STORE_SW = rv.enc_s(0x23, 2, 10, 11, 8)            # sw x11, 8(x10)
C_SW = rv.c_cl(6, 1, 2, 4, False)                  # c.sw x9, 4(x10)
LW = rv.enc_i(0x03, 5, 2, 6, 0)                    # lw x5, 0(x6)
ADDI_X1 = rv.enc_i(0x13, 1, 0, 1, 1)               # addi x1, x1, 1
HINT_ADDI_X0_X1 = rv.enc_i(0x13, 0, 0, 1, 0)       # addi x0, x1, 0 (a HINT, not the canonical no-op)
GOOD = L.pack_request(STORE_SW, NOP4)

STORE_MASK, STORE_VALUE = b"\x7f\x40\0\0", b"\x23\0\0\0"   # opcode 0100011, funct3 0..3 (as rule 0)


def match_all_policy() -> bytes:
    """Rows matching every 2- and 4-byte fault: NO_RULE can never hold, so FAULT_LEN and
    PATCH_LEN can be tested on their own."""
    return L.pack_policy([L.Row(7, 2, b"\0\0", b"\0\0", NOP2), L.Row(8, 4, bytes(4), bytes(4), NOP4)])


def _rows_of(pol: bytes) -> list[L.Row]:
    import struct
    n = struct.unpack_from("<H", pol, 6)[0]
    return [L.Row(rule=r.rule, fault_len=r.fault_len, mask=r.mask, value=r.value, patch=r.patch, isa=r.isa,
                  target=r.target, patch_len=r.patch_len, pad=r.pad) for r in L.unpack_rows(pol, n)]


def reason_cases(shipped: bytes) -> list[tuple]:
    srows = _rows_of(shipped)
    ma = match_all_policy()
    P = L.pack_policy
    Q = L.pack_request
    return [
        ("BAD_ARGS/policy NULL", None, GOOD, "BAD_ARGS", True),
        ("BAD_ARGS/request NULL", shipped, None, "BAD_ARGS", True),
        ("POLICY_MALFORMED/empty", b"", GOOD, "POLICY_MALFORMED", True),
        ("POLICY_MALFORMED/15 bytes", shipped[:15], GOOD, "POLICY_MALFORMED", True),
        ("POLICY_MALFORMED/magic", b"SQ0Q" + shipped[4:], GOOD, "POLICY_MALFORMED", True),
        ("POLICY_MALFORMED/65 rows", P(srows * 13), GOOD, "POLICY_MALFORMED", True),
        ("POLICY_MALFORMED/row size 24", P(srows, row_size=24), GOOD, "POLICY_MALFORMED", True),
        ("POLICY_MALFORMED/total length - 1", P(srows, total_length=len(shipped) - 1), GOOD, "POLICY_MALFORMED",
         True),
        ("POLICY_MALFORMED/trailing byte", P(srows, trailer=b"\0"), GOOD, "POLICY_MALFORMED", True),
        ("POLICY_MALFORMED/rows field 6 of 5", P(srows, n_rows=6), GOOD, "POLICY_MALFORMED", True),
        ("POLICY_MALFORMED/pad", P([L.Row(0, 4, STORE_MASK, STORE_VALUE, NOP4, pad=b"\0\1")]), GOOD,
         "POLICY_MALFORMED", True),
        ("POLICY_MALFORMED/mask past length", P(srows + [L.Row(9, 2, b"\xff\xff\x01", b"\0\0", NOP2)]), GOOD,
         "POLICY_MALFORMED", True),
        ("POLICY_MALFORMED/value past length", P(srows + [L.Row(9, 2, b"\xff\xff\x01", b"\0\0\x01", NOP2)]),
         GOOD, "POLICY_MALFORMED", True),
        ("POLICY_MALFORMED/patch past length", P(srows + [L.Row(9, 2, b"\xff\xff", b"\0\0", NOP2 + b"\x01")]),
         GOOD, "POLICY_MALFORMED", True),
        ("POLICY_MALFORMED/row patch_len 4 for fault_len 2, row patch 01 00 00 00 (K036a)",
         P([L.Row(9, 2, b"\0\0", b"\0\0", NOP2 + b"\0\0", patch_len=4)]), Q(C_SW, NOP2), "POLICY_MALFORMED", False),
        ("POLICY_MALFORMED/row patch_len 2 for fault_len 4, row patch 13 00 (K036b)",
         P([L.Row(9, 4, STORE_MASK, STORE_VALUE, NOP4[:2], patch_len=2)]), Q(STORE_SW, NOP4), "POLICY_MALFORMED",
         False),
        ("POLICY_VERSION/1", P(srows, version=1), GOOD, "POLICY_VERSION", True),
        ("REQ_TRUNCATED/empty", shipped, b"", "REQ_TRUNCATED", True),
        # 11 bytes: hdr.length (20) is present and != req_len, so REQ_LENGTH holds as well
        ("REQ_TRUNCATED/11 bytes", shipped, GOOD[:11], "REQ_TRUNCATED", False),
        ("REQ_TRUNCATED/7 bytes, hdr.length absent", shipped, GOOD[:7], "REQ_TRUNCATED", True),
        # hdr.length <= req_len < 12: a library that admits such a record past its header check reads
        # fault_len/patch_len beyond the buffer. No verdict shows it (REQ_LENGTH is true as well); the
        # sanitizer stage does. Added after planted defects P10/P11 survived the corrected suite.
        ("REQ_TRUNCATED/11 bytes, hdr.length 11", shipped, Q(STORE_SW, NOP4, length=11)[:11], "REQ_TRUNCATED", False),
        ("REQ_TRUNCATED/8 bytes, hdr.length 8", shipped, Q(STORE_SW, NOP4, length=8)[:8], "REQ_TRUNCATED", False),
        ("REQ_TRUNCATED/19 of hdr.length 20", shipped, GOOD[:19], "REQ_TRUNCATED", False),
        ("REQ_TYPE/verdict type", shipped, Q(STORE_SW, NOP4, type_=L.TYPE_VERDICT), "REQ_TYPE", True),
        ("REQ_VERSION/1", shipped, Q(STORE_SW, NOP4, version=1), "REQ_VERSION", True),
        ("REQ_LENGTH/trailing byte", shipped, Q(STORE_SW, NOP4, length=21) + b"\0", "REQ_LENGTH", True),
        ("REQ_LENGTH/hdr.length 19 of 20", shipped, Q(STORE_SW, NOP4, length=19), "REQ_LENGTH", True),
        ("ISA/0", shipped, Q(STORE_SW, NOP4, isa=0), "ISA", False),
        ("ISA/255", shipped, Q(STORE_SW, NOP4, isa=255), "ISA", False),
        ("TARGET_CLASS/0", shipped, Q(STORE_SW, NOP4, target=0), "TARGET_CLASS", False),
        ("TARGET_CLASS/2, row for class 2", P(srows + [L.Row(9, 4, STORE_MASK, STORE_VALUE, NOP4, target=2)]),
         Q(STORE_SW, NOP4, target=2), "TARGET_CLASS", True),
        ("FAULT_LEN/2 bytes with a 4-byte prefix", ma, Q(b"\x13\x00", NOP2), "FAULT_LEN", True),
        ("FAULT_LEN/4 bytes = two c.nop", ma, Q(NOP2 + NOP2, NOP4), "FAULT_LEN", True),
        ("FAULT_LEN/4 bytes with a 48-bit prefix", ma, Q(b"\x1f\0\0\0", NOP4), "FAULT_LEN", True),
        ("FAULT_LEN/0 and 0", shipped, Q(b"", b""), "FAULT_LEN", False),
        ("FAULT_LEN/3 and 3", ma, Q(b"\x01\x00\x00", b"\x01\x00\x00"), "FAULT_LEN", False),
        ("FAULT_LEN/8 and 8", ma, Q(NOP4 + NOP4, NOP4 + NOP4), "FAULT_LEN", False),
        ("LEN_MISMATCH/4 then 2", shipped, Q(STORE_SW, NOP2), "LEN_MISMATCH", False),
        ("LEN_MISMATCH/2 then 4", shipped, Q(C_SW, NOP4), "LEN_MISMATCH", False),
        ("LEN_MISMATCH/sw with c.nop, row patch 01 00 00 00 (K120a)",
         P([L.Row(9, 4, STORE_MASK, STORE_VALUE, NOP2 + b"\0\0")]), Q(STORE_SW, NOP2), "LEN_MISMATCH", False),
        ("LEN_MISMATCH/c.sw with addi x0,x0,0, row patch 13 00 (K120b)",
         P([L.Row(9, 2, b"\0\0", b"\0\0", NOP4[:2])]), Q(C_SW, NOP4), "LEN_MISMATCH", False),
        ("PATCH_LEN/4 bytes = two c.nop", shipped, Q(STORE_SW, NOP2 + NOP2), "PATCH_LEN", False),
        ("PATCH_LEN/2 bytes with a 4-byte prefix", shipped, Q(C_SW, b"\x13\x00"), "PATCH_LEN", False),
        ("PATCH_LEN/row replacement not one instruction", P([L.Row(4, 4, STORE_MASK, STORE_VALUE, NOP2 + NOP2)]),
         Q(STORE_SW, NOP2 + NOP2), "PATCH_LEN", False),
        ("NO_RULE/lw", shipped, Q(LW, NOP4), "NO_RULE", True),
        ("NO_RULE/empty table", P([]), GOOD, "NO_RULE", True),
        # a RAM request whose only otherwise-matching row is for another target class (review 2.3, P02)
        ("NO_RULE/only row is for target class 2", P([L.Row(9, 4, STORE_MASK, STORE_VALUE, NOP4, target=2)]), GOOD,
         "NO_RULE", True),
        ("WRONG_REPLACEMENT/row replacement addi x1, request the no-op",
         P([L.Row(6, 4, STORE_MASK, STORE_VALUE, ADDI_X1)]), GOOD, "WRONG_REPLACEMENT", True),
        # the replacement is not a no-op, so PATCH_CLASS is true as well (S5): not pure
        ("WRONG_REPLACEMENT/addi x1", shipped, Q(STORE_SW, ADDI_X1), "WRONG_REPLACEMENT", False),
        ("WRONG_REPLACEMENT/HINT addi x0,x1,0", shipped, Q(STORE_SW, HINT_ADDI_X0_X1), "WRONG_REPLACEMENT", False),
        ("PATCH_CLASS/row replacing a store with addi x1", P([L.Row(5, 4, STORE_MASK, STORE_VALUE, ADDI_X1)]),
         Q(STORE_SW, ADDI_X1), "PATCH_CLASS", True),
    ]


def row_content_cases(shipped: bytes) -> dict:
    """Rows the header covers only by "row contents" (see oracle.py); each appended to the
    shipped rows."""
    srows = _rows_of(shipped)
    rows = {
        "rule_index 0xffff": L.Row(0xFFFF, 4, STORE_MASK, STORE_VALUE, NOP4),
        "row isa 2": L.Row(9, 4, STORE_MASK, STORE_VALUE, NOP4, isa=2),
        "fault_len 3": L.Row(9, 3, b"\xff\xff\xff", b"\0\0\0", b"\x01\0\0"),
        "patch_len 2 with fault_len 4": L.Row(9, 4, STORE_MASK, STORE_VALUE, NOP2, patch_len=2),
        "value bit outside mask": L.Row(9, 2, b"\x03\x00", b"\x00\x01", NOP2),
        "value bit outside mask, byte 0": L.Row(9, 2, b"\x03\x00", b"\x04\x00", NOP2),
    }
    return {k: L.pack_policy(srows + [r]) for k, r in rows.items()}


def boundary_cases(shipped: bytes) -> list[tuple]:
    """(id, policy, request, must_accept): edges of the documented limits, where an off-by-one
    in the library would flip the decision. SQ0_PP_POL_MAX_ROWS = 64 is a maximum, so a
    64-row table is well formed [reading of the header's #define]."""
    srows = _rows_of(shipped)
    rows64 = (srows * 13)[:64]
    last = [L.Row(1, 4, STORE_MASK, STORE_VALUE, b"\0\0\0\0")] * 63 + [L.Row(0, 4, STORE_MASK, STORE_VALUE, NOP4)]
    return [
        ("64 rows (the maximum) accepted", L.pack_policy(rows64), GOOD, True),
        ("65 rows rejected", L.pack_policy(srows * 13), GOOD, False),
        ("only the 64th row allows it", L.pack_policy(last), GOOD, True),
        ("0 rows: nothing accepted", L.pack_policy([]), GOOD, False),
        ("request of exactly 12 + 2 + 2 bytes", shipped, L.pack_request(C_SW, NOP2), True),
    ]


def rule_index_cases() -> list[tuple]:
    """(id, policy, request, rule wp1's library names): REJECTs where several rows match and the
    header's "matching rule" leaves the choice open (G4). Characterisation only: any matching
    rule conforms. Added after review patch-policy-suite showed M145/M146 (`matched_rule < 0`
    -> `<= 0`, `< 1`) change the named rule on such a table and were wrongly argued equivalent."""
    two = L.pack_policy([L.Row(0, 4, STORE_MASK, STORE_VALUE, ADDI_X1), L.Row(5, 4, STORE_MASK, STORE_VALUE, ADDI_X1)])
    return [
        ("WRONG_REPLACEMENT, rows rule 0 then rule 5 both match", two, GOOD, 0),
    ]


def reading_cases() -> list[tuple]:
    """(id, policy, request): inputs for this suite's own reading R-RULE-NONE (oracle.READINGS),
    which the header does not entail (review S4). The 0xffff row is the ONLY row, so a library
    that does not reject it can only ACCEPT naming 0xffff. wp1's library rejects such a table
    (POLICY_MALFORMED), which also conforms. Before the review no input reached the reading:
    row_content_cases appends the row after shipped row 0, which accepts GOOD first, and the
    fuzz draws rule indices below 0xffff."""
    P, Q = L.pack_policy, L.pack_request
    return [
        ("rule_index 0xffff, only row, 4-byte", P([L.Row(0xFFFF, 4, STORE_MASK, STORE_VALUE, NOP4)]), GOOD),
        ("rule_index 0xffff, only row, 2-byte", P([L.Row(0xFFFF, 2, b"\0\0", b"\0\0", NOP2)]), Q(C_SW, NOP2)),
    ]
