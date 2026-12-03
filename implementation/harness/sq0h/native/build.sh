#!/bin/sh
# Build the compiled BA64 kernels. Output: libba64_native.so in $OUT (default: this directory's build/).
# Free: OUT, CC. Fixed: the flags below; they are what makes the object BA64-conforming (Rule 7.1 item 3).
#   -std=c11 -O2 -ffp-contract=off -fno-fast-math   no FMA contraction, no reassociation
#   x86-64: -march=x86-64 -mtune=generic -msse2 -mfpmath=sse -mno-fma -mno-avx -mno-80387
#           baseline SSE2 only, so the object cannot hold an FMA or x87 instruction even if the
#           compiler's default -march is wider; the scan below checks that it does not.
# After linking, the disassembly is scanned; an FMA (FMA3/FMA4) or x87 mnemonic fails the build
# and removes the library. sha256 of the library is printed: it identifies the build and detects
# accidental corruption only; it does not authenticate anything.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${OUT:-$HERE/build}
CC=${CC:-cc}
FLAGS="-std=c11 -O2 -ffp-contract=off -fno-fast-math -fPIC -Wall -Wextra"
case "$(uname -m)" in
  x86_64|amd64) FLAGS="$FLAGS -march=x86-64 -mtune=generic -msse2 -mfpmath=sse -mno-fma -mno-avx -mno-80387" ;;
esac
mkdir -p "$OUT"
cd "$OUT"
"$CC" $FLAGS "-DBA64N_BUILD_FLAGS=\"$FLAGS\"" -c -o ba64_native.o "$HERE/ba64_native.c"
"$CC" -shared -o libba64_native.so.tmp ba64_native.o -lm
if command -v objdump >/dev/null 2>&1; then
  objdump -d --no-show-raw-insn libba64_native.so.tmp > ba64_native.dis
  # FMA3/FMA4: vfmadd*, vfmsub*, vfnmadd*, vfnmsub*, vfmaddsub*, vfmsubadd*; x87: any mnemonic starting with f.
  if grep -En '^[[:space:]]+[0-9a-f]+:[[:space:]]+(v?f(n)?m(add|sub)|f[a-z])' ba64_native.dis; then
    rm -f libba64_native.so.tmp
    echo "build.sh: FMA or x87 instruction in the object (listed above); library removed" >&2
    exit 1
  fi
  echo "build.sh: disassembly scanned: no FMA, no x87 ($(grep -c ':' ba64_native.dis) lines)"
else
  echo "build.sh: objdump not found; FMA/x87 scan NOT done" >&2
fi
mv libba64_native.so.tmp libba64_native.so
sha256sum libba64_native.so
