#!/usr/bin/env bash
# Boot Xvisor + unmodified Linux guest on qemu-system-riscv64 (TCG).
#
#   ./run.sh                 interactive console (docs step 14; then type the
#                            commands of steps 15-17, see README.md)
#   ./run.sh measure [N]     evidence run + N timed runs (default 10), -smp 1
#   ./run.sh measure-smp2 [N]  same with -smp 2 (secondary data point)
#
# Needs ./build.sh to have been run. QEMU/TCG is a prototype limit.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
export BUILD="${BUILD:-/home/user/build/xvisor}"
export OPENSBI_BIN="${OPENSBI_BIN:-/usr/lib/riscv64-linux-gnu/opensbi/generic/fw_jump.bin}"
SMP="${SMP:-1}"
MEM="${MEM:-512M}"
# Where measure* writes logs and summary JSON. A re-run overwrites what is
# there, so point this elsewhere to keep earlier results.
RUNS_DIR="${RUNS_DIR:-$BUILD/runs}"

case "${1:-interactive}" in
  interactive)
    # DEVIATION from the docs' command line: "-cpu rv64,h=true -smp N" are
    # explicit (QEMU 8.2.2 enables H on rv64 by default; -smp defaults to 1).
    exec qemu-system-riscv64 -M virt -cpu rv64,h=true -smp "$SMP" -m "$MEM" -nographic \
      -bios "$OPENSBI_BIN" \
      -kernel "$BUILD/xvisor/build/vmm.bin" \
      -initrd "$BUILD/xvisor/build/disk.img" \
      -append 'vmm.bootcmd="vfs mount initrd /;vfs run /boot.xscript;vfs cat /system/banner.txt"'
    ;;
  measure)
    exec python3 "$HERE/boot_measure.py" --evidence -n "${2:-10}" --smp 1 --mem "$MEM" --outdir "$RUNS_DIR"
    ;;
  measure-smp2)
    exec python3 "$HERE/boot_measure.py" --evidence -n "${2:-10}" --smp 2 --mem "$MEM" --outdir "$RUNS_DIR"
    ;;
  *) echo "usage: $0 [interactive|measure [N]|measure-smp2 [N]]"; exit 2 ;;
esac
