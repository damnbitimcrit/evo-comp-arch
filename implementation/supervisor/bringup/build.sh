#!/usr/bin/env bash
# Rebuild everything needed to boot an unmodified Linux guest under Xvisor on
# qemu-system-riscv64 (virt, H extension, TCG).
#
# Follows xvisor/docs/riscv/riscv64-qemu.txt; every deviation is marked
# "DEVIATION" below and listed in README.md.
#
# Nothing upstream is copied into the repo: sources are downloaded into
# $BUILD (default /home/user/build/xvisor), pinned by commit / sha256.
#
# Usage: ./build.sh [all|fetch|xvisor|linux|busybox|disk|clean]
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
BUILD="${BUILD:-/home/user/build/xvisor}"
JOBS="${JOBS:-3}"
export CROSS_COMPILE="${CROSS_COMPILE:-riscv64-linux-gnu-}"   # DEVIATION: docs say riscv64-unknown-linux-gnu-

# ---- pins -------------------------------------------------------------------
XVISOR_URL=https://github.com/xvisor/xvisor
XVISOR_COMMIT=ddbfcd6aee19ba3e2687f18f1d246744edad3495
LINUX_VER=6.12.119
LINUX_URL=https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-${LINUX_VER}.tar.xz
LINUX_SHA256=143b287965acb9e270095b95894e59e2eba306d7e1f6b260d4ba74fca70c0333
BUSYBOX_VER=1.33.1
BUSYBOX_URL=https://busybox.net/downloads/busybox-${BUSYBOX_VER}.tar.bz2
BUSYBOX_SHA256=12cec6bd2b16d8a9446dd16130f2b92982f1819f6e1c5f5887b6db03f5660d28
# OpenSBI: distro package "opensbi" (Ubuntu 24.04), not rebuilt.  DEVIATION:
# docs build OpenSBI from source with "make PLATFORM=generic".
OPENSBI_BIN="${OPENSBI_BIN:-/usr/lib/riscv64-linux-gnu/opensbi/generic/fw_jump.bin}"
# sha256 of the fw_jump.bin the results were measured with (opensbi 1.7-1~24.04.1).
# The package is not version-pinned by apt, so a mismatch is only warned about.
OPENSBI_SHA256=5f79dda166298f06c441467fae1fe72d8157d3acd90ed691c4398bc7cc990d64

XV="$BUILD/xvisor"
LSRC="$BUILD/src/linux-${LINUX_VER}"
LOBJ="$BUILD/linux-build"
BSRC="$BUILD/src/busybox-${BUSYBOX_VER}"
DL="$BUILD/dl"

log() { printf '\n=== %s ===\n' "$*"; }

preflight() {
  local c miss=""
  for c in git curl tar xz bzip2 make dtc genext2fs cpio bc bison flex file "${CROSS_COMPILE}gcc"; do
    command -v "$c" >/dev/null 2>&1 || miss="$miss $c"
  done
  [ -z "$miss" ] || { echo "ERROR: missing host tools:$miss (see README.md, 'host packages')"; exit 1; }
  if [ ! -f "$OPENSBI_BIN" ]; then
    echo "ERROR: $OPENSBI_BIN not found (apt-get install opensbi)"; exit 1
  elif ! echo "$OPENSBI_SHA256  $OPENSBI_BIN" | sha256sum -c --quiet 2>/dev/null; then
    echo "WARNING: $OPENSBI_BIN differs from the OpenSBI 1.7 binary the recorded results used"
  fi
  # Pinned host packages (QEMU, OpenSBI, cross toolchain): ../host-packages.lock.
  # Fails on drift unless SQ0_ALLOW_HOST_DRIFT=1.
  sh "$HERE/../check-host.sh" qemu-system-misc opensbi gcc-riscv64-linux-gnu \
     binutils-riscv64-linux-gnu device-tree-compiler genext2fs || exit 1
}

fetch_one() { # url sha256
  local f="$DL/$(basename "$1")"
  if [ ! -f "$f" ] || ! echo "$2  $f" | sha256sum -c --quiet 2>/dev/null; then
    curl -fsSL -o "$f" "$1"
  fi
  echo "$2  $f" | sha256sum -c
}

do_fetch() {
  log fetch
  mkdir -p "$DL" "$BUILD/src"
  if [ ! -d "$XV/.git" ]; then git clone -q "$XVISOR_URL" "$XV"; fi
  git -C "$XV" checkout -q "$XVISOR_COMMIT"
  [ "$(git -C "$XV" rev-parse HEAD)" = "$XVISOR_COMMIT" ]
  fetch_one "$LINUX_URL" "$LINUX_SHA256"
  fetch_one "$BUSYBOX_URL" "$BUSYBOX_SHA256"
  [ -d "$LSRC" ] || tar -C "$BUILD/src" -xf "$DL/linux-${LINUX_VER}.tar.xz"
  [ -d "$BSRC" ] || tar -C "$BUILD/src" -xf "$DL/busybox-${BUSYBOX_VER}.tar.bz2"
}

do_xvisor() {
  log "xvisor (generic-64b-defconfig) + basic firmware"
  make -C "$XV" ARCH=riscv generic-64b-defconfig
  make -C "$XV" -j"$JOBS"
  make -C "$XV" -C tests/riscv/virt64/basic
  ls -l "$XV/build/vmm.bin" "$XV/build/tests/riscv/virt64/basic/firmware.bin"
}

do_linux() {
  log "linux ${LINUX_VER} (pristine tarball, riscv defconfig + xvisor linux_extra.config)"
  mkdir -p "$LOBJ"
  # DEVIATION: the docs copy the merged defconfig into the kernel tree
  # (arch/riscv/configs/tmp-virt64_defconfig).  To keep the source tree
  # byte-identical to the tarball we keep it outside and use olddefconfig.
  cp "$LSRC/arch/riscv/configs/defconfig" "$BUILD/tmp-virt64_defconfig"
  "$XV/tests/common/scripts/update-linux-defconfig.sh" \
      -p "$BUILD/tmp-virt64_defconfig" \
      -f "$XV/tests/riscv/virt64/linux/linux_extra.config"
  cp "$BUILD/tmp-virt64_defconfig" "$LOBJ/.config"
  make -C "$LSRC" O="$LOBJ" ARCH=riscv olddefconfig
  make -C "$LSRC" O="$LOBJ" ARCH=riscv -j"$JOBS" Image dtbs
  cp "$LOBJ/.config" "$BUILD/linux.config"
  ls -l "$LOBJ/arch/riscv/boot/Image"
  if ! cmp -s "$LOBJ/.config" "$HERE/linux-${LINUX_VER}.config"; then
    echo "NOTE: generated .config differs from $HERE/linux-${LINUX_VER}.config (compiler version line?)"
    diff "$LOBJ/.config" "$HERE/linux-${LINUX_VER}.config" | head -20 || true
  fi
}

do_busybox() {
  log "busybox ${BUSYBOX_VER} (static riscv64, xvisor defconfig)"
  cp "$XV/tests/common/busybox/busybox-${BUSYBOX_VER}_defconfig" "$BSRC/.config"
  # DEVIATION: CONFIG_TC off. networking/tc.c in busybox 1.33.1 uses CBQ
  # definitions that were removed from the kernel UAPI headers (>= 6.8) that
  # the Ubuntu 24.04 cross toolchain ships. Config-only change, no source patch.
  sed -i 's/^CONFIG_TC=y/# CONFIG_TC is not set/; /^CONFIG_FEATURE_TC_INGRESS/d' "$BSRC/.config"
  (cd "$BSRC" && { yes "" || true; } | make oldconfig >/dev/null && make -j"$JOBS" && make install >/dev/null)
  local I="$BSRC/_install" C="$XV/tests/common/busybox"
  mkdir -p "$I/etc/init.d" "$I/dev" "$I/proc" "$I/sys"
  ln -sf /sbin/init "$I/init"
  cp -f "$C/fstab" "$I/etc/fstab"
  cp -f "$C/rcS" "$I/etc/init.d/rcS"
  cp -f "$C/motd" "$I/etc/motd"
  cp -f "$C/logo_linux_clut224.ppm" "$C/logo_linux_vga16.ppm" "$I/etc/"
  (cd "$I" && find ./ | cpio -o -H newc > "$BUILD/rootfs.img")
  file "$BSRC/busybox"; ls -l "$BUILD/rootfs.img"
}

do_disk() {
  log "xvisor disk image (docs step 13)"
  local D="$XV/build/disk" T="$XV/tests/riscv/virt64"
  rm -rf "$D" "$XV/build/disk.img"
  mkdir -p "$D/tmp" "$D/system" "$D/images/riscv/virt64"
  cp -f "$XV/docs/banner/roman.txt" "$D/system/banner.txt"
  cp -f "$XV/docs/logo/xvisor_logo_name.ppm" "$D/system/logo.ppm"
  dtc -q -I dts -O dtb -o "$D/images/riscv/virt64-guest.dtb" "$T/virt64-guest.dts"
  cp -f "$XV/build/tests/riscv/virt64/basic/firmware.bin" "$D/images/riscv/virt64/firmware.bin"
  cp -f "$T/linux/nor_flash.list" "$D/images/riscv/virt64/nor_flash.list"
  cp -f "$T/linux/cmdlist" "$D/images/riscv/virt64/cmdlist"
  cp -f "$T/xscript/one_guest_virt64.xscript" "$D/boot.xscript"
  cp -f "$LOBJ/arch/riscv/boot/Image" "$D/images/riscv/virt64/Image"
  dtc -q -I dts -O dtb -o "$D/images/riscv/virt64/virt64.dtb" "$T/linux/virt64.dts"
  cp -f "$BUILD/rootfs.img" "$D/images/riscv/virt64/rootfs.img"
  # Layout limits from tests/riscv/virt64/linux/{nor_flash.list,cmdlist}:
  # Image <= 0x1E00000 (flash 0x00100000..0x01F00000), rootfs <= 0x1000000.
  local isz rsz
  isz=$(stat -c %s "$D/images/riscv/virt64/Image"); rsz=$(stat -c %s "$BUILD/rootfs.img")
  echo "Image=$isz bytes (limit 31457280), rootfs=$rsz bytes (limit 16777216)"
  [ "$isz" -le 31457280 ] || { echo "ERROR: Image too large for xvisor nor_flash layout"; exit 1; }
  [ "$rsz" -le 16777216 ] || { echo "ERROR: rootfs too large for xvisor nor_flash layout"; exit 1; }
  # DEVIATION (if needed): docs use -b 32768 (32 MiB); see DISK_BLOCKS.
  genext2fs -B 1024 -b "${DISK_BLOCKS:-32768}" -d "$D" "$XV/build/disk.img"
  ls -l "$XV/build/disk.img"
  sha256sum "$XV/build/vmm.bin" "$D/images/riscv/virt64/Image" "$BUILD/rootfs.img" "$OPENSBI_BIN"
}

do_clean() { rm -rf "$BUILD/linux-build" "$BUILD/src" "$BUILD/rootfs.img" "$BUILD/tmp-virt64_defconfig"; [ -d "$XV" ] && git -C "$XV" clean -fdxq || true; }

case "${1:-all}" in clean) ;; *) preflight ;; esac
case "${1:-all}" in
  fetch) do_fetch ;;
  xvisor) do_xvisor ;;
  linux) do_linux ;;
  busybox) do_busybox ;;
  disk) do_disk ;;
  clean) do_clean ;;
  all) do_fetch; do_xvisor; do_linux; do_busybox; do_disk ;;
  *) echo "usage: $0 [all|fetch|xvisor|linux|busybox|disk|clean]"; exit 2 ;;
esac
