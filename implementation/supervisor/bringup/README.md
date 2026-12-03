# RISC-V hypervisor bring-up: unmodified Linux under Xvisor on QEMU (TCG)

Work package 1, step 2 (Step 0 report §3; audit C6). Date: 2026-11-30.

**Result.** An unmodified Linux 6.12.119 guest boots to a busybox shell under
Xvisor (HS-mode) on `qemu-system-riscv64 -M virt -cpu rv64,h=true`, driven
non-interactively. `[measured]` Guest kick to guest shell takes 3.87 s (mean,
n=10, sd 0.18 s) at `-smp 1 -m 512M`.

**Prototype limit.** Everything here runs on QEMU 8.2.2 **TCG** (no KVM, no
RISC-V hardware). The times characterise emulation on this host. They say
nothing about real RISC-V hardware.

Evidence tags: `[source]` read in source, `[measured]` ran it and saw it,
`[computed]`, `[reasoned]`, `[unverified]`.

## Files

| File | What |
|---|---|
| `build.sh` | Rebuilds everything from clean. Downloads are pinned by commit or sha256 |
| `run.sh` | Interactive boot, or `measure` (evidence run plus timed runs) |
| `boot_measure.py` | Drives the QEMU console, defines and measures the intervals |
| `linux-6.12.119.config` | The exact guest kernel `.config` |
| `results/boot-evidence-smp1.log` | Full console log of one boot with all evidence commands (CR and ANSI escapes stripped) |
| `results/boot-evidence-smp2.log` | Same at `-smp 2` |
| `results/boot-smp1-run1.raw.log` | One timed run, raw bytes |
| `results/summary-smp{1,2}.json` | Per-run times and statistics |
| `results/evidence-smp{1,2}.json` | Evidence-run times and the QEMU monitor samples |

Build trees, clones and downloads live outside the repo in
`/home/user/build/xvisor/` (override with `BUILD=`).


**Host package pin.** The exact Ubuntu package versions these results were measured with, and the sha256 of the QEMU and OpenSBI binaries, are in `../host-packages.lock`. `build.sh` runs `../check-host.sh` and stops if the installed packages differ. To build anyway, set `SQ0_ALLOW_HOST_DRIFT=1` and say so in any result. Install the pinned set with `apt-get install -y $(awk '!/^#/ && NF {printf "%s=%s ", $1, $2}' ../host-packages.lock)`; whether the Ubuntu archive keeps these exact versions available is [unverified].

## Commands

```sh
# host packages (Ubuntu 24.04)
apt-get install -y qemu-system-misc gcc-riscv64-linux-gnu opensbi \
    device-tree-compiler genext2fs cpio bc bison flex libssl-dev python3

cd implementation/supervisor/bringup
./build.sh                 # fetch + xvisor + linux + busybox + disk (JOBS=3 default)
./run.sh measure 10        # evidence run + 10 timed runs, -smp 1 -m 512M
./run.sh measure-smp2 10   # same at -smp 2
./run.sh                   # interactive console
```

`measure` writes to `$BUILD/runs` and overwrites what is there; set `RUNS_DIR=<dir>`
to write elsewhere. The files in `results/` were copied from `$BUILD/runs` by hand.
The two `boot-evidence-*.log` copies were filtered with
`sed 's/\r//g; s/\x1b\[[0-9;]*[A-Za-z]//g'`; the JSON and `.raw.log` files are
byte copies.

`build.sh` checks for the host tools first. It warns, without stopping, if
`fw_jump.bin` is not the OpenSBI 1.7 binary pinned below: the distro packages
(OpenSBI, QEMU, toolchain) are not version-pinned by the script.

Interactive console steps (Xvisor docs steps 15 to 19):

```
XVisor# guest kick guest0
XVisor# vserial bind guest0/uart0
[guest0/uart0] basic# autoexec
...                                   (press Enter at "Please press Enter")
[guest0/uart0] / # uname -a
ESC x q                               (back to the Xvisor prompt)
```

QEMU command line used (from `boot_measure.py`):

```sh
qemu-system-riscv64 -M virt -cpu rv64,h=true -smp 1 -m 512M -nographic \
  -bios /usr/lib/riscv64-linux-gnu/opensbi/generic/fw_jump.bin \
  -kernel $BUILD/xvisor/build/vmm.bin -initrd $BUILD/xvisor/build/disk.img \
  -append 'vmm.bootcmd="vfs mount initrd /;vfs run /boot.xscript;vfs cat /system/banner.txt"'
```

## Versions and pins

| Component | Version | Pin | Licence |
|---|---|---|---|
| Xvisor | v0.3.2-59-gddbfcd6a | commit `ddbfcd6aee19ba3e2687f18f1d246744edad3495` | GPL-2.0 |
| Linux (guest) | 6.12.119 (longterm) | `linux-6.12.119.tar.xz` sha256 `143b287965acb9e270095b95894e59e2eba306d7e1f6b260d4ba74fca70c0333` | GPL-2.0 |
| busybox | 1.33.1 | `busybox-1.33.1.tar.bz2` sha256 `12cec6bd2b16d8a9446dd16130f2b92982f1819f6e1c5f5887b6db03f5660d28` | GPL-2.0 |
| OpenSBI (M-mode) | 1.7, Ubuntu package `opensbi 1.7-1~24.04.1` | `fw_jump.bin` sha256 `5f79dda166298f06c441467fae1fe72d8157d3acd90ed691c4398bc7cc990d64` | BSD-2-Clause |
| QEMU | 8.2.2 (`1:8.2.2+ds-0ubuntu1.18`) | distro package | GPL-2.0 |
| Toolchain | `riscv64-linux-gnu-gcc` 13.3.0, binutils 2.42 | distro package | |

- The Linux tarball sha256 matches kernel.org's `sha256sums.asc` entry `[measured]`. The file's PGP signature was not checked `[unverified]`.
- The busybox sha256 matches `busybox-1.33.1.tar.bz2.sha256` on busybox.net `[measured]`.

**The guest kernel is unmodified.** `[measured]`
- After the build, `diff -rq` between the source tree and a fresh extract of the tarball reported no difference. The build uses `O=`, so nothing is written into the tree.
- Zero source patches. Only a config: riscv `defconfig` plus Xvisor's `tests/riscv/virt64/linux/linux_extra.config`, merged by Xvisor's `update-linux-defconfig.sh`. That script also appends its own built-in list of common options (virtio, goldfish RTC, ext2 and others).
- The result is `linux-6.12.119.config`. Image size is 22,121,472 bytes; Xvisor's NOR flash layout allows 31,457,280.

## Reuse

Nothing from upstream is copied into this repo. `build.sh` uses these Xvisor
files in place, from the clone (all GPL-2.0):

- `tests/common/scripts/update-linux-defconfig.sh` and `tests/riscv/virt64/linux/linux_extra.config`
- `tests/riscv/virt64/virt64-guest.dts`, `linux/virt64.dts`, `linux/nor_flash.list`, `linux/cmdlist`, `xscript/one_guest_virt64.xscript`
- `tests/common/busybox/busybox-1.33.1_defconfig`, `fstab`, `rcS`, `motd`, and the two logo files
- the basic firmware in `tests/riscv/virt64/basic`

`linux-6.12.119.config` is generated by the Linux kconfig from GPL-2.0 inputs.
The scripts here are original.

## Deviations from `docs/riscv/riscv64-qemu.txt`

1. **Toolchain prefix.** `riscv64-linux-gnu-` (Ubuntu) instead of `riscv64-unknown-linux-gnu-`.
2. **OpenSBI.** The distro's prebuilt 1.7 `fw_jump.bin`, not built from source.
3. **Kernel config step.** The merged defconfig is kept outside the kernel tree and applied with `olddefconfig`. The docs copy it into `arch/riscv/configs/`. Same inputs; the tree stays byte-identical to the tarball.
4. **busybox `CONFIG_TC` off.** `networking/tc.c` in 1.33.1 fails to compile against the toolchain's kernel headers (`TCA_CBQ_MAX undeclared`) `[measured]`. Config change only, no source patch.
5. **QEMU flags.** `-cpu rv64,h=true -smp N` are passed explicitly. The docs' command has neither.
6. **Enter at the console.** busybox init prints "Please press Enter to activate this console"; the script sends Enter. The docs don't mention it.
7. **Kernel version.** The docs name none. 6.12.119 was the first one tried and it worked, so nothing had to be pinned back.

No Xvisor build break, and no QEMU 8.2.2 problem was hit.

**Clean rebuild check.** `[measured]` `BUILD=<empty dir> ./build.sh all` ran to
completion at `-j3`, produced a byte-identical kernel `.config`, and the result
booted to the guest shell (1 run). The binaries are not bit-for-bit
reproducible: Xvisor and Linux embed build timestamps.

**Outside the boot path.** The script passes the numeric ids from `vcpu list` to `vcpu dumpreg` and `vcpu dumpstat`. [Details of an unresolved upstream issue are kept in the project's private repository.]

## Evidence that the guest is virtualised

All in `results/boot-evidence-smp1.log`. `[measured]` unless marked.

1. **QEMU's own view, independent of Xvisor and the guest.** While the guest ran two busy loops, the QEMU monitor's `info registers` showed `V = 1` (virtualisation mode on) in 19 of 20 samples of hart 0, 0.25 s apart. In the logged sample (`V = 1`) the trap vector is a Linux kernel address (`ffffffff809b4a94`); Xvisor's own code sits at `0x100xxxxx`.
2. **Xvisor's view.** `vcpu dumpreg 8` and `9` (guest0/vcpu0 and vcpu1) show `hstatus=0x0000000200200080`. Bit 7, SPV, is set: the vCPU was last trapped from V=1. `[computed]` from the value.
3. **Trap counters.** `vcpu dumpstat 8` counts traps Xvisor handled for the guest: virtual supervisor ecalls, virtual-instruction faults, and load/store guest page faults. Those causes exist only for a guest in VS/VU-mode.
4. **The guest's SBI is Xvisor.** Linux prints `SBI implementation ID=0x2 Version=0x3002`. Xvisor's `cpu_vcpu_sbi.h` defines `CPU_VCPU_SBI_IMPID 2` `[source]`. Xvisor itself, one level down, prints `SBI implementation ID=0x1 Version=0x10007` (OpenSBI 1.7).
5. **ISA strings.** The host shows `rv64imafdch_sstc` (`host cpu info`). The guest's `/proc/cpuinfo` shows `rv64imafdc_..._sstc`: no `h`.
6. **Machine and devices.** The guest reports `Machine model: Virt64` (Xvisor's guest device tree), 256 MB of RAM and 2 CPUs. QEMU's machine has 512 MB and, at `-smp 1`, one hart. Guest virtio devices report vendor `0x52535658`.

## Guest I/O: what is mediated (audit C6)

From `guest region_list guest0` in the evidence log `[measured]`, and Xvisor's
`tests/riscv/virt64/virt64-guest.dts` `[source]`.

**Emulated inside Xvisor (trap-and-emulate MMIO):**

| Guest device | Guest address | Xvisor emulator |
|---|---|---|
| `uart0` (the Linux console, `ttyS0`) | `0x10000000` | `ns16550_emulator` |
| `plic` | `0x0c000000` | `plic` |
| `rtc` | `0x10003000` | `goldfish_rtc_emulator` |
| `simplefb` control | `0x10002000` | `simplefb` |
| `virtio-net0` (device id 1) | `0x20000000` | `virtio_mmio` |
| `virtio-blk0` (id 2) | `0x20001000` | `virtio_mmio` |
| `virtio-con0` (id 3) | `0x20002000` | `virtio_mmio` |
| `virtio-rpmsg0` (id 7) | `0x20003000` | `virtio_mmio` |
| `virtio-input0` (id 18) | `0x20004000` | `virtio_mmio` |
| `vminfo` | `0x10001000` | (listed in the device tree) |

The guest's SBI calls (timer, IPI, remote fence, HSM, reset, debug console) are
also handled by Xvisor.

**Not passed through.** No QEMU-emulated device is mapped into the guest. Xvisor
alone drives QEMU's UART and PLIC. So the C5 prototype limit (QEMU devices
writing guest RAM unseen by the G-stage tables) does not arise in this setup
`[reasoned]`.

**What ROLLBACK still has to deal with:**

1. **Direct-mapped memory regions are not I/O-mediated** `[measured]`: `mem0` (256 MB), `nor_flash0` (48 MB at guest address 0, holding the firmware, kernel Image, DTB and rootfs that Xvisor loads at guest creation), `videomem` (16 MB) and `shmem` (16 MB, a `shared_ram` region backed by Xvisor's "default" shared memory). Anything another party can read from `shmem` or the framebuffer leaves the guest without passing an emulator.
2. [Details of an unresolved upstream issue are kept in the project's private repository.]
3. **The guest timer is not trapped.** The guest sees `sstc`, so it programs `vstimecmp` directly; time is offset by `htimedelta` `[reasoned]` from the ISA string and the register dump.
4. **Only the UART data path was exercised.** `virtio-blk0` has no backing block device (the guest sees `vda` as 0 bytes), and `virtio-net0` sits on bridge `br0` with no other port. Disk and network I/O under Xvisor are `[unverified]`.

## Boot time

**Setup.** QEMU 8.2.2 TCG; host Intel Xeon 2.1 GHz, 4 vCPUs, no KVM. Other
other builds were running. Host load average was 1.4 to 1.8 during the runs.
Guest: 2 vCPUs, 256 MB. Kernel Image 22.1 MB, rootfs 1.8 MB (uncompressed cpio).

**Intervals** (host wall clock, `time.monotonic()`, stamped when the bytes that
complete the pattern arrive on QEMU's stdout pipe):

- **QEMU start → Xvisor prompt.** From just before the QEMU process is created to the first `XVisor# `. Includes OpenSBI, Xvisor init, and `boot.xscript` (which creates the guest and loads its images into the emulated NOR flash).
- **Guest kick → Linux first console line.** From writing `guest kick guest0` to QEMU's stdin until `Linux version` appears. Includes the basic firmware start, the scripted `vserial bind` and `autoexec` (sent as soon as each prompt shows), and the firmware's copy of Image, DTB and rootfs from flash to RAM.
- **Guest kick → guest shell prompt.** Same start, until the first `/ # `. Includes the scripted Enter at busybox's "Please press Enter" line.

**Results** `[measured]`, n = 10 timed runs each, all 10 successful; stddev is
the sample standard deviation (n−1):

| Interval | `-smp 1 -m 512M` mean ± sd (min to max) | `-smp 2 -m 512M` mean ± sd (min to max) |
|---|---|---|
| QEMU start → Xvisor prompt | 1.997 ± 0.192 s (1.691 to 2.276) | 2.324 ± 0.154 s (2.163 to 2.713) |
| Guest kick → Linux first console line | 0.201 ± 0.027 s (0.147 to 0.249) | 0.211 ± 0.018 s (0.186 to 0.237) |
| Guest kick → guest shell prompt | 3.870 ± 0.182 s (3.564 to 4.091) | 3.707 ± 0.148 s (3.532 to 3.947) |

The evidence runs are separate and not in these statistics. The script also
records `kick_to_init_askfirst_s` and `autoexec_to_linux_first_line_s`; see the
JSON files.

**Not measured:** a native (no hypervisor) boot of the same kernel on the same
QEMU, so there is no overhead figure for Xvisor here.

## Independent re-check (2026-11-30)

Done on the existing artefacts, without rebuilding. `[measured]` unless marked.

- **Pins.** Tarball sha256 values match the files in `$BUILD/dl` and the values kernel.org and busybox.net publish. The Xvisor clone is at `ddbfcd6` with a clean work tree.
- **Kernel tree.** A fresh extract of the tarball and `$BUILD/src/linux-6.12.119` are identical (`diff -rq`, no output).
- **Config.** `linux-build/.config` equals `linux-6.12.119.config`. Regenerating it in an empty `O=` directory gives the same file by the `olddefconfig` route used here and by the docs' `make <defconfig>` route, so deviation 3 changes nothing.
- **Image.** The Image inside the Xvisor disk is the one in `linux-build`.
- **Boot.** 3 evidence runs plus 13 timed runs, all 16 reached the guest shell. OpenSBI printed `Boot HART Base ISA: rv64imafdch`; the guest printed `SBI implementation ID=0x2` and `Machine model: Virt64`. `V = 1` in 20, 20 and 19 of 20 monitor samples in the three new evidence runs.
- **Times.** Means agree with the table above within one standard deviation. The spread was larger at higher host load (3.4 to 4.5):

| Interval | `-smp 1`, n=5, load 3.4 to 3.6 | `-smp 2`, n=5, load 4.0 to 4.5 | `-smp 1`, n=3, load 1.1 |
|---|---|---|---|
| QEMU start → Xvisor prompt | 2.103 ± 0.217 s | 2.216 ± 0.160 s | 2.058 ± 0.187 s |
| Guest kick → Linux first console line | 0.225 ± 0.037 s | 0.251 ± 0.054 s | 0.201 ± 0.021 s |
| Guest kick → guest shell prompt | 3.875 ± 0.372 s | 3.785 ± 0.441 s | 3.781 ± 0.095 s |

- **`-smp 1` vs `-smp 2`.** The difference in the shell-prompt interval is inside the run-to-run spread. Do not read it as an effect of the hart count.

## Not verified

- Guest disk and network I/O through Xvisor's virtio emulation (see above).
- Any kernel other than 6.12.119, and any OpenSBI other than 1.7.
- Behaviour on RISC-V hardware or under KVM.
- The PGP signature of the kernel tarball.
