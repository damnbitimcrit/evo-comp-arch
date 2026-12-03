#!/bin/sh
# Build the Gate 1 prototype target. Output: wl.elf in $OUT (default: this directory's build/).
# Free: OUT, ROUNDS (workload length), CC. Fixed: flags, link map (link.ld), entry 0x80200000.
# --build-id=none and the link map's /DISCARD/ keep notes away from 0x80200000 (see link.ld).
# Each source is compiled to a fixed object name first: compiling start.S straight to the
# ELF named its STT_FILE symbol after a random temporary (ccXXXXXX.o), so identical sources
# gave different ELF hashes while the loaded image was identical [measured 2026-12-02].
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${OUT:-$HERE/build}
ROUNDS=${ROUNDS:-60000}
CC=${CC:-riscv64-linux-gnu-gcc}
FLAGS="-O2 -march=rv64imac_zicsr -mabi=lp64 -mcmodel=medany -ffreestanding -fno-pic \
  -fno-asynchronous-unwind-tables -fno-unwind-tables -DROUNDS=$ROUNDS"
mkdir -p "$OUT"
cd "$OUT"
"$CC" $FLAGS -c -o start.o "$HERE/start.S"
"$CC" $FLAGS -c -o wl.o "$HERE/wl.c"
"$CC" $FLAGS -nostdlib -nostartfiles -no-pie -Wl,--build-id=none -Wl,--no-warn-rwx-segments \
  -T "$HERE/link.ld" -o wl.elf start.o wl.o
sha256sum wl.elf
