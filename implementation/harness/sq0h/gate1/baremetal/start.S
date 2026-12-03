/* sq0h Gate 1 prototype target: entry, HS-mode trap path, guest entry.
 *
 * OpenSBI fw_jump enters _start at 0x80200000 in S mode; with the H extension
 * (QEMU -cpu rv64,h=true) that is HS mode. The HS part ("hv") is a minimal
 * stand-in for a hypervisor, not a hypervisor:
 *   - stvec = hv_trap_entry, and every guest exception traps to HS (hedeleg = 0,
 *     hideleg = 0);
 *   - G-stage translation is off (hgatp = 0, Bare) and the guest never sets
 *     vsatp, so guest-virtual = guest-physical = host-physical addresses;
 *   - it enters guest_entry in VS mode (hstatus.SPV = 1, sstatus.SPP = 1, sret).
 * The guest asks HS to print through ecall (a7 = 1, a0 = NUL-terminated string)
 * and to stop (a7 = 2). Every other trap prints one TRAP line and halts the hart
 * (hv_trap in wl.c). Injections can therefore land in M (OpenSBI, during boot),
 * HS (this file and hv_* in wl.c) or VS (the guest).
 *
 * Prototype limit: a trap taken while HS is already in hv_trap (for example after
 * an injected fault in HS) finds the guest's sp in sscratch and builds its frame on
 * the guest stack. It still prints TRAP and halts, which is all the harness needs.
 *
 * Ownership windows (owner decision D-exp-framework-05; sq0h/gate1/ownership.py
 * rule R1). Between hv_trap_entry and hv_trap_saved the hart is in HS but guest
 * registers not yet stored are still the guest's only copy; between
 * hv_trap_restore and hv_trap_sret (inclusive) every register already loaded holds
 * the value the guest resumes with. The labels only mark these windows: they add
 * symbols, not instructions. The harness decodes the instructions between them to
 * find, for each register, the instant it is saved or restored, and refuses to
 * classify HS stops in a window whose instructions it cannot decode.
 */
#define CSR_HSTATUS 0x600
#define CSR_HEDELEG 0x602
#define CSR_HIDELEG 0x603
#define CSR_HGATP   0x680
#define HSTATUS_SPV (1 << 7)
#define SSTATUS_SPP (1 << 8)
#define FRAME (32 * 8)

    .section .text.hv.entry, "ax"
    .globl _start
_start:
    la   sp, hv_stack_top
    csrw sscratch, sp
    la   t0, hv_trap_entry
    csrw stvec, t0
    csrw CSR_HEDELEG, zero
    csrw CSR_HIDELEG, zero
    csrw CSR_HGATP, zero
    li   t0, HSTATUS_SPV
    csrs CSR_HSTATUS, t0
    li   t0, SSTATUS_SPP
    csrs sstatus, t0
    la   t0, guest_entry
    csrw sepc, t0
    sret

    .section .text.hv, "ax"
    .align 4
    .globl hv_trap_entry
hv_trap_entry:
    csrrw sp, sscratch, sp          /* sp = HS stack, sscratch = interrupted sp */
    addi sp, sp, -FRAME
    sd   x1,  1*8(sp)
    sd   x3,  3*8(sp)
    sd   x4,  4*8(sp)
    sd   x5,  5*8(sp)
    sd   x6,  6*8(sp)
    sd   x7,  7*8(sp)
    sd   x8,  8*8(sp)
    sd   x9,  9*8(sp)
    sd   x10, 10*8(sp)
    sd   x11, 11*8(sp)
    sd   x12, 12*8(sp)
    sd   x13, 13*8(sp)
    sd   x14, 14*8(sp)
    sd   x15, 15*8(sp)
    sd   x16, 16*8(sp)
    sd   x17, 17*8(sp)
    sd   x18, 18*8(sp)
    sd   x19, 19*8(sp)
    sd   x20, 20*8(sp)
    sd   x21, 21*8(sp)
    sd   x22, 22*8(sp)
    sd   x23, 23*8(sp)
    sd   x24, 24*8(sp)
    sd   x25, 25*8(sp)
    sd   x26, 26*8(sp)
    sd   x27, 27*8(sp)
    sd   x28, 28*8(sp)
    sd   x29, 29*8(sp)
    sd   x30, 30*8(sp)
    sd   x31, 31*8(sp)
    csrr t0, sscratch
    sd   t0,  2*8(sp)
    .globl hv_trap_saved
hv_trap_saved:                      /* every guest register is in the frame from here */
    mv   a0, sp
    call hv_trap                    /* returns only for a serviced guest ecall */
    .globl hv_trap_restore
hv_trap_restore:                    /* restore window: loaded registers are the guest's */
    addi t0, sp, FRAME
    csrw sscratch, t0               /* HS stack top back into sscratch */
    ld   x1,  1*8(sp)
    ld   x3,  3*8(sp)
    ld   x4,  4*8(sp)
    ld   x5,  5*8(sp)
    ld   x6,  6*8(sp)
    ld   x7,  7*8(sp)
    ld   x8,  8*8(sp)
    ld   x9,  9*8(sp)
    ld   x10, 10*8(sp)
    ld   x11, 11*8(sp)
    ld   x12, 12*8(sp)
    ld   x13, 13*8(sp)
    ld   x14, 14*8(sp)
    ld   x15, 15*8(sp)
    ld   x16, 16*8(sp)
    ld   x17, 17*8(sp)
    ld   x18, 18*8(sp)
    ld   x19, 19*8(sp)
    ld   x20, 20*8(sp)
    ld   x21, 21*8(sp)
    ld   x22, 22*8(sp)
    ld   x23, 23*8(sp)
    ld   x24, 24*8(sp)
    ld   x25, 25*8(sp)
    ld   x26, 26*8(sp)
    ld   x27, 27*8(sp)
    ld   x28, 28*8(sp)
    ld   x29, 29*8(sp)
    ld   x30, 30*8(sp)
    ld   x31, 31*8(sp)
    ld   x2,  2*8(sp)
    .globl hv_trap_sret
hv_trap_sret:
    sret

    .globl hv_frame_size
    .set hv_frame_size, FRAME       /* size of the trap frame below hv_stack_top (M2 save area) */

    .section .text.guest, "ax"
    .globl guest_entry
guest_entry:
    la   sp, guest_stack_top
    call guest_main
    li   a7, 2
    ecall
1:  j    1b
