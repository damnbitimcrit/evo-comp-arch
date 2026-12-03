"""exp-framework's own minimal RV64GC instruction length rule, classifier and encoder.

Written for the patch-policy conformance tests from the RISC-V ISA manual's encoding
tables (unprivileged volume: base instruction-length encoding, RV32I/RV64I, M, A, F, D,
Zicsr, Zifencei, the C extension's RVC tables for RV64; privileged volume: SRET, MRET,
WFI, SFENCE.VMA) [unverified recall of the manual's tables; every encoder below is
checked against `riscv64-linux-gnu-as` by tests/test_patch_policy_conformance.py,
test_encoder_matches_gas]. No code, table or text from wp1's `riscv/rv_decode.c` was
read or used: that file is deliberately not opened, so a misreading of the manual
shared by both would have to arise twice independently (the shared dependency that
remains: the ISA manual itself, and GNU as for the cross-check).

Fixed:
  * length rule: low 16-bit parcel, bits[1:0] != 11 -> 2 bytes; bits[1:0] == 11 and
    bits[4:2] != 111 -> 4 bytes; otherwise longer than 4 bytes (returned as None:
    "not a 2- or 4-byte instruction"; the exact longer length is not needed here);
  * no-op means exactly the two canonical encodings, `addi x0,x0,0` = 0x00000013 and
    `c.nop` = 0x0001 (wp1 DESIGN.md section 4, "the two no-ops" [source]). Other
    rd=x0 computational encodings are HINTs: architecturally no-ops, but reported as
    `hint=True`, class "alu", NOT as no-ops;
  * classes: nop, alu, load, store, fp_load, fp_store, branch, jal, jalr, csr, amo,
    fence, fence_i, ecall, ebreak, sret, mret, wfi, sfence_vma, fp, illegal (the
    defined-illegal c.unimp 0x0000), reserved (anything not recognised).
Free: the generator's random choices (seeded `random.Random`).

Prototype limits: FP computational opcodes (OP-FP, FMADD..FNMADD) are classed "fp"
without checking funct/fmt fields, so reserved FP encodings are reported as "fp"; the H
extension, V, Zcb and other extensions are "reserved". Neither matters to the
conformance properties, which use only the length rule, the no-op predicate and the
generator's defined instructions.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

NOP4 = bytes.fromhex("13000000")
NOP2 = bytes.fromhex("0100")
UNIMP4 = bytes.fromhex("731000c0")       # csrrw x0, cycle, x0
CUNIMP2 = bytes.fromhex("0000")


# ----------------------------------------------------------------------------
# Length rule and the no-op predicate
# ----------------------------------------------------------------------------

def insn_length(b: bytes) -> int | None:
    """2 or 4 from the first parcel; None if fewer than 2 bytes or longer than 4 bytes."""
    if len(b) < 2:
        return None
    lo = b[0]
    if lo & 0b11 != 0b11:
        return 2
    if lo & 0b11100 != 0b11100:
        return 4
    return None


def exactly_one(b: bytes, n: int) -> bool:
    """True iff `b` is exactly one instruction of n in {2, 4} bytes by the length rule."""
    return n in (2, 4) and len(b) == n and insn_length(b) == n


#: Every length (bytes) the expanded length encoding can give: 16, 32, 48, 64, then 80 + 16*nnn bits
#: for nnn = 0..6. The >= 192-bit class (nnn = 111) is reserved and has no defined length.
ENCODED_LENGTHS = frozenset((2, 4, 6, 8) + tuple(10 + 2 * nnn for nnn in range(7)))


def encoded_length(b: bytes) -> int | None:
    """Length in bytes from the first 16-bit parcel by the ISA manual's expanded
    instruction-length encoding [unverified recall of the unprivileged manual's "Expanded
    Instruction-Length Encoding" figure; the manual says encodings longer than 32 bits are not
    frozen]: bits[1:0] != 11 -> 2; bits[4:2] != 111 -> 4; bits[5:0] == 011111 -> 6;
    bits[6:0] == 0111111 -> 8; bits[6:0] == 1111111 and nnn = bits[14:12] != 111 -> 10 + 2*nnn;
    nnn == 111 (reserved, >= 192 bits) and fewer than 2 bytes -> None.

    Used only for PATCH_LEN ("patch bytes are not exactly one instruction of patch_len"), whose
    header text does not restrict patch_len to 2 or 4 (review patch-policy-suite N1). FAULT_LEN
    names 2- or 4-byte instructions and keeps `exactly_one`."""
    if len(b) < 2:
        return None
    lo, hi = b[0], b[1]
    if lo & 0b11 != 0b11:
        return 2
    if lo & 0b11100 != 0b11100:
        return 4
    if lo & 0b111111 == 0b011111:
        return 6
    if lo & 0b1111111 == 0b0111111:
        return 8
    nnn = (hi >> 4) & 0b111
    return None if nnn == 0b111 else 10 + 2 * nnn


def exactly_one_any(b: bytes, n: int) -> bool:
    """True iff `b` is exactly one instruction of n bytes by the expanded length encoding."""
    return len(b) == n and encoded_length(b) == n


def is_nop(b: bytes) -> bool:
    return bytes(b) in (NOP4, NOP2)


# ----------------------------------------------------------------------------
# Classifier
# ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Decoded:
    length: int | None
    cls: str
    name: str
    hint: bool = False

    @property
    def nop(self) -> bool:
        return self.cls == "nop"


def _bits(w: int, hi: int, lo: int) -> int:
    return (w >> lo) & ((1 << (hi - lo + 1)) - 1)


_LOADS = {0: "lb", 1: "lh", 2: "lw", 3: "ld", 4: "lbu", 5: "lhu", 6: "lwu"}
_STORES = {0: "sb", 1: "sh", 2: "sw", 3: "sd"}
_BRANCHES = {0: "beq", 1: "bne", 4: "blt", 5: "bge", 6: "bltu", 7: "bgeu"}
_CSR = {1: "csrrw", 2: "csrrs", 3: "csrrc", 5: "csrrwi", 6: "csrrsi", 7: "csrrci"}
_AMO = {0b00010: "lr", 0b00011: "sc", 0b00001: "amoswap", 0b00000: "amoadd", 0b00100: "amoxor",
        0b01100: "amoand", 0b01000: "amoor", 0b10000: "amomin", 0b10100: "amomax",
        0b11000: "amominu", 0b11100: "amomaxu"}
_OP = {(0, 0): "add", (0x20, 0): "sub", (0, 1): "sll", (0, 2): "slt", (0, 3): "sltu", (0, 4): "xor",
       (0, 5): "srl", (0x20, 5): "sra", (0, 6): "or", (0, 7): "and",
       (1, 0): "mul", (1, 1): "mulh", (1, 2): "mulhsu", (1, 3): "mulhu", (1, 4): "div", (1, 5): "divu",
       (1, 6): "rem", (1, 7): "remu"}
_OP32 = {(0, 0): "addw", (0x20, 0): "subw", (0, 1): "sllw", (0, 5): "srlw", (0x20, 5): "sraw",
         (1, 0): "mulw", (1, 4): "divw", (1, 5): "divuw", (1, 6): "remw", (1, 7): "remuw"}
_OPIMM = {0: "addi", 2: "slti", 3: "sltiu", 4: "xori", 6: "ori", 7: "andi"}
_SYSTEM_EXACT = {0x00000073: ("ecall", "ecall"), 0x00100073: ("ebreak", "ebreak"),
                 0x10200073: ("sret", "sret"), 0x30200073: ("mret", "mret"),
                 0x10500073: ("wfi", "wfi")}


def _decode32(w: int) -> Decoded:
    op, rd, f3, rs1, rs2, f7 = _bits(w, 6, 0), _bits(w, 11, 7), _bits(w, 14, 12), _bits(w, 19, 15), \
        _bits(w, 24, 20), _bits(w, 31, 25)
    R = lambda cls, name, hint=False: Decoded(4, cls, name, hint)          # noqa: E731
    if op == 0x03:
        return R("load", _LOADS[f3]) if f3 in _LOADS else R("reserved", "load-f3")
    if op == 0x07:
        return R("fp_load", {2: "flw", 3: "fld"}[f3]) if f3 in (2, 3) else R("reserved", "load-fp-f3")
    if op == 0x23:
        return R("store", _STORES[f3]) if f3 in _STORES else R("reserved", "store-f3")
    if op == 0x27:
        return R("fp_store", {2: "fsw", 3: "fsd"}[f3]) if f3 in (2, 3) else R("reserved", "store-fp-f3")
    if op == 0x63:
        return R("branch", _BRANCHES[f3]) if f3 in _BRANCHES else R("reserved", "branch-f3")
    if op == 0x6F:
        return R("jal", "jal")
    if op == 0x67:
        return R("jalr", "jalr") if f3 == 0 else R("reserved", "jalr-f3")
    if op == 0x2F:
        f5 = f7 >> 2
        if f3 not in (2, 3) or f5 not in _AMO or (f5 == 0b00010 and rs2 != 0):
            return R("reserved", "amo")
        return R("amo", "%s.%s" % (_AMO[f5], "w" if f3 == 2 else "d"))
    if op == 0x0F:
        if f3 == 1:
            return R("fence_i", "fence.i")
        if f3 == 0:
            fm = _bits(w, 31, 28)
            if fm == 0:
                return R("fence", "fence")
            if fm == 0b1000 and _bits(w, 27, 20) == 0x33:
                return R("fence", "fence.tso")
        return R("reserved", "misc-mem")
    if op == 0x73:
        if f3 == 0:
            if w in _SYSTEM_EXACT:
                return R(*_SYSTEM_EXACT[w])
            if f7 == 0b0001001 and rd == 0:
                return R("sfence_vma", "sfence.vma")
            return R("reserved", "system")
        if f3 in _CSR:
            return R("csr", "unimp" if w == 0xC0001073 else _CSR[f3])
        return R("reserved", "system-f3")
    if op == 0x13:
        if w == 0x00000013:
            return R("nop", "nop")
        if f3 in _OPIMM:
            name = _OPIMM[f3]
        elif f3 == 1 and _bits(w, 31, 26) == 0:
            name = "slli"
        elif f3 == 5 and _bits(w, 31, 26) in (0, 0x10):
            name = "srli" if _bits(w, 31, 26) == 0 else "srai"
        else:
            return R("reserved", "op-imm")
        return R("alu", name, rd == 0)
    if op == 0x1B:
        if f3 == 0:
            name = "addiw"
        elif f3 == 1 and f7 == 0:
            name = "slliw"
        elif f3 == 5 and f7 in (0, 0x20):
            name = "srliw" if f7 == 0 else "sraiw"
        else:
            return R("reserved", "op-imm-32")
        return R("alu", name, rd == 0)
    if op == 0x33:
        return R("alu", _OP[(f7, f3)], rd == 0) if (f7, f3) in _OP else R("reserved", "op")
    if op == 0x3B:
        return R("alu", _OP32[(f7, f3)], rd == 0) if (f7, f3) in _OP32 else R("reserved", "op-32")
    if op in (0x37, 0x17):
        return R("alu", "lui" if op == 0x37 else "auipc", rd == 0)
    if op in (0x53, 0x43, 0x47, 0x4B, 0x4F):
        return R("fp", "fp-op")
    return R("reserved", "opcode-%02x" % op)


def _decode16(h: int) -> Decoded:
    q, f3, bit12 = h & 3, _bits(h, 15, 13), _bits(h, 12, 12)
    rd = _bits(h, 11, 7)
    rs2 = _bits(h, 6, 2)
    imm_zero = bit12 == 0 and rs2 == 0          # CI-format 6-bit immediate == 0
    R = lambda cls, name, hint=False: Decoded(2, cls, name, hint)          # noqa: E731
    if q == 0:
        if f3 == 0:
            if h == 0:
                return R("illegal", "c.unimp")
            if _bits(h, 12, 5) == 0:
                return R("reserved", "c.addi4spn-0")
            return R("alu", "c.addi4spn")
        return {1: R("fp_load", "c.fld"), 2: R("load", "c.lw"), 3: R("load", "c.ld"),
                4: R("reserved", "c.q0-100"), 5: R("fp_store", "c.fsd"), 6: R("store", "c.sw"),
                7: R("store", "c.sd")}[f3]
    if q == 1:
        if f3 == 0:
            if h == 0x0001:
                return R("nop", "c.nop")
            return R("alu", "c.addi", rd == 0 or imm_zero)
        if f3 == 1:
            return R("reserved", "c.addiw-rd0") if rd == 0 else R("alu", "c.addiw")
        if f3 == 2:
            return R("alu", "c.li", rd == 0)
        if f3 == 3:
            if imm_zero:
                return R("reserved", "c.addi16sp/c.lui-0")
            return R("alu", "c.addi16sp") if rd == 2 else R("alu", "c.lui", rd == 0)
        if f3 == 4:
            f2 = _bits(h, 11, 10)
            if f2 in (0, 1):
                return R("alu", "c.srli" if f2 == 0 else "c.srai", imm_zero)
            if f2 == 2:
                return R("alu", "c.andi")
            sub = _bits(h, 6, 5)
            if bit12 == 0:
                return R("alu", ("c.sub", "c.xor", "c.or", "c.and")[sub])
            return R("alu", ("c.subw", "c.addw")[sub]) if sub < 2 else R("reserved", "c.q1-misc")
        return {5: R("jal", "c.j"), 6: R("branch", "c.beqz"), 7: R("branch", "c.bnez")}[f3]
    if q == 2:
        if f3 == 0:
            return R("alu", "c.slli", rd == 0 or imm_zero)
        if f3 == 1:
            return R("fp_load", "c.fldsp")
        if f3 in (2, 3):
            if rd == 0:
                return R("reserved", "c.lwsp/c.ldsp-rd0")
            return R("load", "c.lwsp" if f3 == 2 else "c.ldsp")
        if f3 == 4:
            if bit12 == 0:
                if rs2 == 0:
                    return R("reserved", "c.jr-0") if rd == 0 else R("jalr", "c.jr")
                return R("alu", "c.mv", rd == 0)
            if rs2 == 0:
                return R("ebreak", "c.ebreak") if rd == 0 else R("jalr", "c.jalr")
            return R("alu", "c.add", rd == 0)
        return {5: R("fp_store", "c.fsdsp"), 6: R("store", "c.swsp"), 7: R("store", "c.sdsp")}[f3]
    raise AssertionError("not a compressed parcel")


def classify(b: bytes) -> Decoded:
    """Class of the single instruction in `b` (len(b) must equal its length to be valid)."""
    n = insn_length(b)
    if n is None or len(b) != n:
        return Decoded(n, "reserved", "length")
    if n == 2:
        return _decode16(int.from_bytes(b[:2], "little"))
    return _decode32(int.from_bytes(b[:4], "little"))


# ----------------------------------------------------------------------------
# Encoder
# ----------------------------------------------------------------------------

def _le(w: int, n: int) -> bytes:
    return (w & ((1 << (8 * n)) - 1)).to_bytes(n, "little")


def enc_r(op, rd, f3, rs1, rs2, f7) -> bytes:
    return _le((f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op, 4)


def enc_i(op, rd, f3, rs1, imm) -> bytes:
    return _le(((imm & 0xFFF) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op, 4)


def enc_s(op, f3, rs1, rs2, imm) -> bytes:
    imm &= 0xFFF
    return _le(((imm >> 5) << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | ((imm & 0x1F) << 7) | op, 4)


def enc_b(op, f3, rs1, rs2, imm) -> bytes:
    imm &= 0x1FFF
    return _le((((imm >> 12) & 1) << 31) | (((imm >> 5) & 0x3F) << 25) | (rs2 << 20) | (rs1 << 15)
               | (f3 << 12) | (((imm >> 1) & 0xF) << 8) | (((imm >> 11) & 1) << 7) | op, 4)


def enc_u(op, rd, imm20) -> bytes:
    return _le(((imm20 & 0xFFFFF) << 12) | (rd << 7) | op, 4)


def enc_j(op, rd, imm) -> bytes:
    imm &= 0x1FFFFF
    return _le((((imm >> 20) & 1) << 31) | (((imm >> 1) & 0x3FF) << 21) | (((imm >> 11) & 1) << 20)
               | (((imm >> 12) & 0xFF) << 12) | (rd << 7) | op, 4)


def _b(v: int, i: int) -> int:
    return (v >> i) & 1


def _c(w: int) -> bytes:
    return _le(w, 2)


def c_cl(f3, rdp, rs1p, off, wide: bool) -> bytes:
    """CL/CS: c.lw/c.sw (wide=False: off[5:3] at 12:10, off[2] at 6, off[6] at 5) or
    c.ld/c.sd/c.fld/c.fsd (wide=True: off[5:3] at 12:10, off[7:6] at 6:5)."""
    lo = ((_b(off, 2) << 1) | _b(off, 6)) if not wide else ((off >> 6) & 3)
    return _c((f3 << 13) | (((off >> 3) & 7) << 10) | (rs1p << 7) | (lo << 5) | (rdp << 2))


def c_addi4spn(rdp, nzuimm) -> bytes:
    # nzuimm[5:4|9:6|2|3] at bits 12:5
    v = (((nzuimm >> 4) & 3) << 11) | (((nzuimm >> 6) & 0xF) << 7) | (_b(nzuimm, 2) << 6) | (_b(nzuimm, 3) << 5)
    return _c(v | (rdp << 2))


def c_ci(f3, q, rd, imm6) -> bytes:
    """CI: imm[5] at 12, imm[4:0] at 6:2 (c.addi, c.addiw, c.li, c.lui (imm = nzimm[17:12]),
    c.slli, c.srli/c.srai/c.andi with rd' in 9:7 and funct2 in 11:10 passed via rd)."""
    return _c((f3 << 13) | (_b(imm6, 5) << 12) | (rd << 7) | ((imm6 & 0x1F) << 2) | q)


def c_addi16sp(nzimm) -> bytes:
    # nzimm[9] at 12; nzimm[4|6|8:7|5] at 6:2
    v = (_b(nzimm, 9) << 12) | (_b(nzimm, 4) << 6) | (_b(nzimm, 6) << 5) | (((nzimm >> 7) & 3) << 3) \
        | (_b(nzimm, 5) << 2)
    return _c((3 << 13) | v | (2 << 7) | 1)


def c_j(f3, off) -> bytes:
    # offset[11|4|9:8|10|6|7|3:1|5] at 12:2
    v = (_b(off, 11) << 12) | (_b(off, 4) << 11) | (((off >> 8) & 3) << 9) | (_b(off, 10) << 8) \
        | (_b(off, 6) << 7) | (_b(off, 7) << 6) | (((off >> 1) & 7) << 3) | (_b(off, 5) << 2)
    return _c((f3 << 13) | v | 1)


def c_bz(f3, rs1p, off) -> bytes:
    # offset[8|4:3] at 12:10; offset[7:6|2:1|5] at 6:2
    v = (_b(off, 8) << 12) | (((off >> 3) & 3) << 10) | (((off >> 6) & 3) << 5) | (((off >> 1) & 3) << 3) \
        | (_b(off, 5) << 2)
    return _c((f3 << 13) | v | (rs1p << 7) | 1)


def c_lsp(f3, rd, off, wide: bool) -> bytes:
    """c.lwsp (off[5] at 12, off[4:2|7:6] at 6:2) / c.ldsp, c.fldsp (off[5] at 12, off[4:3|8:6] at 6:2)."""
    if wide:
        lo = (((off >> 3) & 3) << 3) | ((off >> 6) & 7)
    else:
        lo = (((off >> 2) & 7) << 2) | ((off >> 6) & 3)
    return _c((f3 << 13) | (_b(off, 5) << 12) | (rd << 7) | (lo << 2) | 2)


def c_ssp(f3, rs2, off, wide: bool) -> bytes:
    """c.swsp (off[5:2|7:6] at 12:7) / c.sdsp, c.fsdsp (off[5:3|8:6] at 12:7)."""
    if wide:
        v = (((off >> 3) & 7) << 3) | ((off >> 6) & 7)
    else:
        v = (((off >> 2) & 0xF) << 2) | ((off >> 6) & 3)
    return _c((f3 << 13) | (v << 7) | (rs2 << 2) | 2)


def c_cr(bit12, rd, rs2) -> bytes:
    return _c((4 << 13) | (bit12 << 12) | (rd << 7) | (rs2 << 2) | 2)


def c_ca(bit12, rdp, sub, rs2p) -> bytes:
    return _c((4 << 13) | (bit12 << 12) | (3 << 10) | (rdp << 7) | (sub << 5) | (rs2p << 2) | 1)


# ----------------------------------------------------------------------------
# Generators: one defined instruction of a class, with its assembler text
# ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Insn:
    bytes: bytes
    asm: str
    cls: str

    @property
    def compressed(self) -> bool:
        return len(self.bytes) == 2


def _x(rng, nonzero=False) -> int:
    return rng.randrange(1 if nonzero else 0, 32)


def _xp(rng) -> int:
    return rng.randrange(8)               # rd'/rs1'/rs2' -> x8..x15


def _simm(rng, bits) -> int:
    return rng.randrange(-(1 << (bits - 1)), 1 << (bits - 1))


_FENCE_SETS = "iorw"


def _fence_set(v: int) -> str:
    return "".join(c for i, c in enumerate(_FENCE_SETS) if v & (8 >> i))


def gen_load(rng):
    f3 = rng.choice(list(_LOADS))
    rd, rs1, imm = _x(rng), _x(rng), _simm(rng, 12)
    return Insn(enc_i(0x03, rd, f3, rs1, imm), "%s x%d, %d(x%d)" % (_LOADS[f3], rd, imm, rs1), "load")


def gen_fp_load(rng):
    f3 = rng.choice((2, 3))
    rd, rs1, imm = _x(rng), _x(rng), _simm(rng, 12)
    return Insn(enc_i(0x07, rd, f3, rs1, imm), "%s f%d, %d(x%d)" % ({2: "flw", 3: "fld"}[f3], rd, imm, rs1),
                "fp_load")


def gen_store(rng):
    f3 = rng.choice(list(_STORES))
    rs1, rs2, imm = _x(rng), _x(rng), _simm(rng, 12)
    return Insn(enc_s(0x23, f3, rs1, rs2, imm), "%s x%d, %d(x%d)" % (_STORES[f3], rs2, imm, rs1), "store")


def gen_fp_store(rng):
    f3 = rng.choice((2, 3))
    rs1, rs2, imm = _x(rng), _x(rng), _simm(rng, 12)
    return Insn(enc_s(0x27, f3, rs1, rs2, imm), "%s f%d, %d(x%d)" % ({2: "fsw", 3: "fsd"}[f3], rs2, imm, rs1),
                "fp_store")


def gen_branch(rng):
    f3 = rng.choice(list(_BRANCHES))
    rs1, rs2, off = _x(rng), _x(rng), _simm(rng, 12) * 2
    return Insn(enc_b(0x63, f3, rs1, rs2, off), "%s x%d, x%d, .%+d" % (_BRANCHES[f3], rs1, rs2, off), "branch")


def gen_jal(rng):
    rd, off = _x(rng), _simm(rng, 20) * 2
    return Insn(enc_j(0x6F, rd, off), "jal x%d, .%+d" % (rd, off), "jal")


def gen_jalr(rng):
    rd, rs1, imm = _x(rng), _x(rng), _simm(rng, 12)
    return Insn(enc_i(0x67, rd, 0, rs1, imm), "jalr x%d, %d(x%d)" % (rd, imm, rs1), "jalr")


def gen_csr(rng):
    f3 = rng.choice(list(_CSR))
    rd, csr, src = _x(rng), rng.randrange(0x1000), _x(rng)
    w = enc_i(0x73, rd, f3, src, csr)
    if w == UNIMP4:
        csr ^= 1
        w = enc_i(0x73, rd, f3, src, csr)
    op = "x%d" % src if f3 < 4 else "%d" % src
    return Insn(w, "%s x%d, 0x%x, %s" % (_CSR[f3], rd, csr, op), "csr")


def gen_amo(rng):
    f5 = rng.choice(list(_AMO))
    f3 = rng.choice((2, 3))
    aq, rl = rng.randrange(2), rng.randrange(2)
    rd, rs1, rs2 = _x(rng), _x(rng), _x(rng)
    if f5 == 0b00010:
        rs2 = 0
    sfx = ("." + ("aq" if aq else "") + ("rl" if rl else "")) if (aq or rl) else ""
    name = "%s.%s%s" % (_AMO[f5], "w" if f3 == 2 else "d", sfx)
    w = enc_r(0x2F, rd, f3, rs1, rs2, (f5 << 2) | (aq << 1) | rl)
    asm = ("%s x%d, (x%d)" % (name, rd, rs1)) if f5 == 0b00010 else ("%s x%d, x%d, (x%d)" % (name, rd, rs2, rs1))
    return Insn(w, asm, "amo")


def gen_fence(rng):
    if rng.random() < 0.1:
        return Insn(_le(0x8330000F, 4), "fence.tso", "fence")
    pred, succ = rng.randrange(1, 16), rng.randrange(1, 16)
    return Insn(_le((pred << 24) | (succ << 20) | 0x0F, 4), "fence %s, %s" % (_fence_set(pred), _fence_set(succ)),
                "fence")


def gen_fence_i(rng):
    return Insn(_le(0x0000100F, 4), "fence.i", "fence_i")


def gen_system(rng):
    w = rng.choice(list(_SYSTEM_EXACT))
    name = _SYSTEM_EXACT[w][0]
    return Insn(_le(w, 4), name, _SYSTEM_EXACT[w][1])


def gen_sfence_vma(rng):
    rs1, rs2 = _x(rng), _x(rng)
    return Insn(enc_r(0x73, 0, 0, rs1, rs2, 0b0001001), "sfence.vma x%d, x%d" % (rs1, rs2), "sfence_vma")


def gen_alu(rng):
    k = rng.randrange(6)
    rd, rs1, rs2 = _x(rng, True), _x(rng), _x(rng)
    if k == 0:
        f3 = rng.choice(list(_OPIMM))
        imm = _simm(rng, 12)
        return Insn(enc_i(0x13, rd, f3, rs1, imm), "%s x%d, x%d, %d" % (_OPIMM[f3], rd, rs1, imm), "alu")
    if k == 1:
        f3 = rng.choice([0, 1, 5])
        if f3 == 0:
            imm = _simm(rng, 12)
            return Insn(enc_i(0x1B, rd, 0, rs1, imm), "addiw x%d, x%d, %d" % (rd, rs1, imm), "alu")
        sh = rng.randrange(32)
        if f3 == 1:
            return Insn(enc_r(0x1B, rd, 1, rs1, sh, 0), "slliw x%d, x%d, %d" % (rd, rs1, sh), "alu")
        f7 = rng.choice((0, 0x20))
        return Insn(enc_r(0x1B, rd, 5, rs1, sh, f7), "%s x%d, x%d, %d" % ("srliw" if f7 == 0 else "sraiw",
                                                                            rd, rs1, sh), "alu")
    if k == 2:
        key = rng.choice(list(_OP))
        return Insn(enc_r(0x33, rd, key[1], rs1, rs2, key[0]), "%s x%d, x%d, x%d" % (_OP[key], rd, rs1, rs2), "alu")
    if k == 3:
        key = rng.choice(list(_OP32))
        return Insn(enc_r(0x3B, rd, key[1], rs1, rs2, key[0]), "%s x%d, x%d, x%d" % (_OP32[key], rd, rs1, rs2),
                    "alu")
    if k == 4:
        sh, which = rng.randrange(64), rng.randrange(3)
        name, f3, top = (("slli", 1, 0), ("srli", 5, 0), ("srai", 5, 0x10))[which]
        return Insn(enc_i(0x13, rd, f3, rs1, (top << 6) | sh), "%s x%d, x%d, %d" % (name, rd, rs1, sh), "alu")
    imm20 = rng.randrange(1 << 20)
    op, name = rng.choice(((0x37, "lui"), (0x17, "auipc")))
    return Insn(enc_u(op, rd, imm20), "%s x%d, 0x%x" % (name, rd, imm20), "alu")


def gen_nop(rng):
    return Insn(NOP4, "addi x0, x0, 0", "nop")


# ---- compressed -------------------------------------------------------------

def gen_c_load(rng):
    k = rng.randrange(6)
    if k == 0:
        rd, rs1, off = _xp(rng), _xp(rng), rng.randrange(32) * 4
        return Insn(c_cl(2, rd, rs1, off, False), "c.lw x%d, %d(x%d)" % (rd + 8, off, rs1 + 8), "load")
    if k == 1:
        rd, rs1, off = _xp(rng), _xp(rng), rng.randrange(32) * 8
        return Insn(c_cl(3, rd, rs1, off, True), "c.ld x%d, %d(x%d)" % (rd + 8, off, rs1 + 8), "load")
    if k == 2:
        rd, rs1, off = _xp(rng), _xp(rng), rng.randrange(32) * 8
        return Insn(c_cl(1, rd, rs1, off, True), "c.fld f%d, %d(x%d)" % (rd + 8, off, rs1 + 8), "fp_load")
    if k == 3:
        rd, off = _x(rng, True), rng.randrange(64) * 4
        return Insn(c_lsp(2, rd, off, False), "c.lwsp x%d, %d(x2)" % (rd, off), "load")
    if k == 4:
        rd, off = _x(rng, True), rng.randrange(64) * 8
        return Insn(c_lsp(3, rd, off, True), "c.ldsp x%d, %d(x2)" % (rd, off), "load")
    rd, off = _x(rng), rng.randrange(64) * 8
    return Insn(c_lsp(1, rd, off, True), "c.fldsp f%d, %d(x2)" % (rd, off), "fp_load")


def gen_c_store(rng, fp: bool | None = None):
    k = rng.randrange(6) if fp is None else (rng.choice((2, 5)) if fp else rng.choice((0, 1, 3, 4)))
    if k == 0:
        rs2, rs1, off = _xp(rng), _xp(rng), rng.randrange(32) * 4
        return Insn(c_cl(6, rs2, rs1, off, False), "c.sw x%d, %d(x%d)" % (rs2 + 8, off, rs1 + 8), "store")
    if k == 1:
        rs2, rs1, off = _xp(rng), _xp(rng), rng.randrange(32) * 8
        return Insn(c_cl(7, rs2, rs1, off, True), "c.sd x%d, %d(x%d)" % (rs2 + 8, off, rs1 + 8), "store")
    if k == 2:
        rs2, rs1, off = _xp(rng), _xp(rng), rng.randrange(32) * 8
        return Insn(c_cl(5, rs2, rs1, off, True), "c.fsd f%d, %d(x%d)" % (rs2 + 8, off, rs1 + 8), "fp_store")
    if k == 3:
        rs2, off = _x(rng), rng.randrange(64) * 4
        return Insn(c_ssp(6, rs2, off, False), "c.swsp x%d, %d(x2)" % (rs2, off), "store")
    if k == 4:
        rs2, off = _x(rng), rng.randrange(64) * 8
        return Insn(c_ssp(7, rs2, off, True), "c.sdsp x%d, %d(x2)" % (rs2, off), "store")
    rs2, off = _x(rng), rng.randrange(64) * 8
    return Insn(c_ssp(5, rs2, off, True), "c.fsdsp f%d, %d(x2)" % (rs2, off), "fp_store")


def gen_c_branch(rng):
    f3, rs1, off = rng.choice((6, 7)), _xp(rng), _simm(rng, 8) * 2
    return Insn(c_bz(f3, rs1, off), "%s x%d, .%+d" % ("c.beqz" if f3 == 6 else "c.bnez", rs1 + 8, off), "branch")


def gen_c_jump(rng):
    k = rng.randrange(3)
    if k == 0:
        off = _simm(rng, 11) * 2
        return Insn(c_j(5, off), "c.j .%+d" % off, "jal")
    rs1 = _x(rng, True)
    return Insn(c_cr(k - 1, rs1, 0), "%s x%d" % ("c.jr" if k == 1 else "c.jalr", rs1), "jalr")


def gen_c_ebreak(rng):
    return Insn(_c(0x9002), "c.ebreak", "ebreak")


def gen_c_alu(rng):
    k = rng.randrange(11)
    rd = _x(rng, True)
    if k == 0:
        imm = rng.choice([i for i in range(-32, 32) if i])
        return Insn(c_ci(0, 1, rd, imm & 0x3F), "c.addi x%d, %d" % (rd, imm), "alu")
    if k == 1:
        imm = _simm(rng, 6)
        return Insn(c_ci(1, 1, rd, imm & 0x3F), "c.addiw x%d, %d" % (rd, imm), "alu")
    if k == 2:
        imm = _simm(rng, 6)
        return Insn(c_ci(2, 1, rd, imm & 0x3F), "c.li x%d, %d" % (rd, imm), "alu")
    if k == 3:
        rd = rng.choice([r for r in range(1, 32) if r != 2])
        v = rng.randrange(1, 32)
        return Insn(c_ci(3, 1, rd, v), "c.lui x%d, %d" % (rd, v), "alu")
    if k == 4:
        nz = rng.choice([i for i in range(-32, 32) if i]) * 16
        return Insn(c_addi16sp(nz), "c.addi16sp x2, %d" % nz, "alu")
    if k == 5:
        rdp, nz = _xp(rng), rng.randrange(1, 256) * 4
        return Insn(c_addi4spn(rdp, nz), "c.addi4spn x%d, x2, %d" % (rdp + 8, nz), "alu")
    if k == 6:
        sh = rng.randrange(1, 64)
        return Insn(c_ci(0, 2, rd, sh), "c.slli x%d, %d" % (rd, sh), "alu")
    if k == 7:
        rdp, sh, f2 = _xp(rng), rng.randrange(1, 64), rng.randrange(3)
        name = ("c.srli", "c.srai", "c.andi")[f2]
        imm = sh if f2 < 2 else _simm(rng, 6)
        return Insn(c_ci(4, 1, (f2 << 3) | rdp, imm & 0x3F), "%s x%d, %d" % (name, rdp + 8, imm), "alu")
    if k == 8:
        rdp, rs2p, sub = _xp(rng), _xp(rng), rng.randrange(4)
        name = ("c.sub", "c.xor", "c.or", "c.and")[sub]
        return Insn(c_ca(0, rdp, sub, rs2p), "%s x%d, x%d" % (name, rdp + 8, rs2p + 8), "alu")
    if k == 9:
        rdp, rs2p, sub = _xp(rng), _xp(rng), rng.randrange(2)
        return Insn(c_ca(1, rdp, sub, rs2p), "%s x%d, x%d" % (("c.subw", "c.addw")[sub], rdp + 8, rs2p + 8), "alu")
    rs2, which = _x(rng, True), rng.randrange(2)
    return Insn(c_cr(which, rd, rs2), "%s x%d, x%d" % (("c.mv", "c.add")[which], rd, rs2), "alu")


def gen_c_nop(rng):
    return Insn(NOP2, "c.nop", "nop")


#: generator name -> function; the names the task asks for are all present
GENERATORS = {
    "load": gen_load, "fp_load": gen_fp_load, "store": gen_store, "fp_store": gen_fp_store,
    "branch": gen_branch, "jal": gen_jal, "jalr": gen_jalr, "csr": gen_csr, "amo": gen_amo,
    "fence": gen_fence, "fence_i": gen_fence_i, "system": gen_system, "sfence_vma": gen_sfence_vma,
    "alu": gen_alu, "nop": gen_nop,
    "c.load": gen_c_load, "c.store": gen_c_store, "c.branch": gen_c_branch, "c.jump": gen_c_jump,
    "c.ebreak": gen_c_ebreak, "c.alu": gen_c_alu, "c.nop": gen_c_nop,
}


def gen_any(rng) -> Insn:
    return GENERATORS[rng.choice(sorted(GENERATORS))](rng)


def specials() -> list[Insn]:
    """Fixed encodings the policy names, or that sit at the edges of the no-op class."""
    return [Insn(UNIMP4, "unimp", "csr"), Insn(CUNIMP2, "c.unimp", "illegal"),
            Insn(NOP4, "addi x0, x0, 0", "nop"), Insn(NOP2, "c.nop", "nop")]
