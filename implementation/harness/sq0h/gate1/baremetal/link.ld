/* sq0h Gate 1 prototype target: link map.
 *
 * Fixed: _start at 0x80200000, OpenSBI fw_jump's FW_JUMP_ADDR for rv64 (its boot
 * banner prints "Next Address 0x80200000"). fw_jump jumps to that address, not to
 * the ELF entry, so nothing may be placed before _start.
 *
 * Root cause of the 2026-11-30 "prints nothing" failure [measured 2026-12-02]:
 * the old script did not mention .note.gnu.build-id, so ld placed that orphan
 * note at 0x80200000 and _start at 0x80200030. The hart executed the note's first
 * halfword (0x0004, a reserved compressed encoding), took an illegal-instruction
 * trap to M mode, OpenSBI redirected it to stvec, which OpenSBI had set to
 * 0x80200000, and the loop repeated: 330,282 traps at epc 0x80200000, tval 0x4,
 * in 5 s of `-d int` trace. The notes are discarded below, build.sh passes
 * --build-id=none, and the ASSERT stops the link if the entry ever moves.
 *
 * Layout: HS-mode code (.text.hv*) first, then the guest's code between
 * __guest_text_start and __guest_text_end (the `text` fault model's target range),
 * then data. Stacks follow .bss.
 *
 * Ownership map (owner decision D-exp-framework-05; ownership.prototype_regions).
 * The symbols below only name boundaries; they change no address. Owners in this
 * build [measured 2026-12-02: riscv64-linux-gnu-nm -n, objdump -s -j .rodata]:
 *   [_start, __guest_text_start)        HS stand-in text (and alignment padding)
 *   [__guest_text_start, __guest_text_end) guest text
 *   [__rodata_start, __rodata_end)       HS strings only ("TRAP ", "HS", "VS", ...)
 *   [__bss_start, __bss_end)             guest data only: line, buf, progress
 *   [hv_stack_bottom, hv_stack_top)      HS stack; its top hv_frame_size bytes are
 *                                        the trap frame, the guest's save area (M2)
 *   [hv_stack_top, guest_stack_top)      guest stack
 * If a later change puts HS data in .bss or guest constants in .rodata, this map
 * and ownership.prototype_regions must be revised together.
 */
OUTPUT_ARCH(riscv)
ENTRY(_start)
SECTIONS
{
  . = 0x80200000;
  .text : {
    KEEP(*(.text.hv.entry))
    *(.text.hv .text.hv.*)
    . = ALIGN(16);
    __guest_text_start = .;
    *(.text.guest .text.guest.*)
    __guest_text_end = .;
    *(.text .text.*)
    __text_end = .;
  }
  .rodata : { __rodata_start = .; *(.rodata .rodata.* .srodata .srodata.*) __rodata_end = .; }
  .data : { __data_start = .; *(.data .data.* .sdata .sdata.*) __data_end = .; }
  .bss : { __bss_start = .; *(.bss .bss.* .sbss .sbss.*) *(COMMON) __bss_end = .; }
  . = ALIGN(16);
  hv_stack_bottom = .;
  . += 0x4000;
  hv_stack_top = .;
  . += 0x4000;
  guest_stack_top = .;
  /DISCARD/ : { *(.note .note.*) *(.eh_frame .eh_frame_hdr) *(.comment) }
}
ASSERT(_start == 0x80200000, "_start must be at fw_jump's FW_JUMP_ADDR 0x80200000")
ASSERT(__guest_text_end > __guest_text_start, "no guest text")
