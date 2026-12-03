#!/usr/bin/env bash
# Reproduces measurement-log M-lead-0002: does llm.asm phase 04's hypervisor
# initialise under QEMU TCG with emulated AMD SVM (no KVM needed)?
# Usage: probe_phase04_tcg.sh <path/to/surgeon.elf> [workdir]
# Needs: qemu-system-x86_64, grub-mkrescue (grub-pc-bin), xorriso, mtools.
set -euo pipefail
ELF="${1:?usage: probe_phase04_tcg.sh <surgeon.elf> [workdir]}"
W="${2:-$(mktemp -d)}"
mkdir -p "$W/iso/boot/grub"
cp "$ELF" "$W/iso/boot/surgeon.elf"
# Placeholder modules: 4 KiB of zeros. The hypervisor reaches its Linux loader
# and stops there; a real Linux 5.15 bzImage + initramfs goes here next.
head -c 4096 /dev/zero > "$W/iso/boot/vmlinuz"
head -c 4096 /dev/zero > "$W/iso/boot/initramfs.cpio.gz"
cat > "$W/iso/boot/grub/grub.cfg" <<'CFG'
set timeout=0
serial --unit=0 --speed=115200
terminal_output serial console
menuentry hv {
 multiboot2 /boot/surgeon.elf
 module2 /boot/vmlinuz vmlinuz
 module2 /boot/initramfs.cpio.gz initramfs
 boot
}
CFG
grub-mkrescue -o "$W/hv.iso" "$W/iso" >/dev/null 2>&1
timeout 90 qemu-system-x86_64 -accel tcg -cpu EPYC,+svm -m 8G -smp 1 \
  -display none -monitor none -serial "file:$W/serial.log" -no-reboot \
  -cdrom "$W/hv.iso" 2>/dev/null || true
grep -a -E '\[MB2\]|\[SVM\]|\[NPT\]|\[LINUX\]|\[HV\]|\[LLM\]' "$W/serial.log"
