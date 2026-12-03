#!/usr/bin/env python3
"""Boot Xvisor on qemu-system-riscv64 (TCG), start an unmodified Linux guest,
reach the guest shell, collect evidence and measure wall-clock boot intervals.

Console steps are the ones in xvisor/docs/riscv/riscv64-qemu.txt steps 14-19:
    XVisor# guest kick guest0
    XVisor# vserial bind guest0/uart0
    [guest0/uart0] basic# autoexec
    ... Linux boots ...  / #
    ESC x q  -> back to the Xvisor prompt

Intervals (host wall clock, time.monotonic(), stamped when the byte that
completes the pattern is read from QEMU's stdout pipe):
    t_spawn   just before the QEMU process is created
    t_prompt  first "XVisor# " prompt seen (after boot.xscript has created
              guest0 and loaded its images into the emulated NOR flash)
    t_kick    the moment "guest kick guest0\\n" is written to QEMU's stdin
    t_linux   first Linux console line ("Linux version") seen on guest0/uart0
    t_ask     busybox init prints "Please press Enter to activate this console."
              (the script answers with Enter immediately)
    t_shell   first guest shell prompt ("/ # ") seen after that Enter

    qemu_start_to_xvisor_prompt = t_prompt - t_spawn
    kick_to_linux_first_line    = t_linux  - t_kick
    kick_to_guest_shell         = t_shell  - t_kick

kick_to_* include the basic firmware's start, the two scripted console commands
("vserial bind", "autoexec": sent as soon as the previous prompt appears) and
the firmware's copy of Image/DTB/rootfs from emulated NOR flash to guest RAM.

QEMU/TCG is a prototype limit: these numbers characterise emulation on this
host, not RISC-V hardware.
"""
import argparse
import json
import os
import re
import selectors
import socket
import statistics
import subprocess
import sys
import time

BUILD = os.environ.get("BUILD", "/home/user/build/xvisor")
OPENSBI = os.environ.get(
    "OPENSBI_BIN", "/usr/lib/riscv64-linux-gnu/opensbi/generic/fw_jump.bin")
BOOTCMD = 'vmm.bootcmd="vfs mount initrd /;vfs run /boot.xscript;vfs cat /system/banner.txt"'

XV_PROMPT = b"XVisor# "
FW_PROMPT = b"basic# "
LINUX_FIRST = b"Linux version"
ASKFIRST = b"Please press Enter to activate this console."
SHELL_PROMPT = b"/ # "


class Console:
    def __init__(self, argv, logf):
        self.t_spawn = time.monotonic()
        self.p = subprocess.Popen(argv, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        os.set_blocking(self.p.stdout.fileno(), False)
        self.sel = selectors.DefaultSelector()
        self.sel.register(self.p.stdout, selectors.EVENT_READ)
        self.buf = b""
        self.pos = 0  # search start for the next expect()
        self.logf = logf

    def expect(self, pat, timeout):
        """Wait until `pat` appears after the current position; return the time."""
        end = time.monotonic() + timeout
        while True:
            i = self.buf.find(pat, self.pos)
            if i >= 0:
                self.pos = i + len(pat)
                return self.t_last
            left = end - time.monotonic()
            if left <= 0:
                raise TimeoutError("timeout waiting for %r; tail=%r" % (pat, self.buf[-400:]))
            if not self.sel.select(min(left, 1.0)):
                if self.p.poll() is not None:
                    raise RuntimeError("qemu exited rc=%s" % self.p.returncode)
                continue
            data = os.read(self.p.stdout.fileno(), 65536)
            if not data:
                raise RuntimeError("qemu closed stdout")
            self.t_last = time.monotonic()
            self.buf += data
            self.logf.write(data)
            self.logf.flush()

    def send(self, data):
        t = time.monotonic()
        self.p.stdin.write(data)
        self.p.stdin.flush()
        return t

    def cmd(self, line, prompt, timeout=120):
        self.send(line.encode() + b"\n")
        return self.expect(prompt, timeout)

    def drain(self, secs):
        """Read for `secs` seconds and move the search position to the end."""
        try:
            self.expect(b"\x00never\x00", secs)
        except TimeoutError:
            pass
        self.pos = len(self.buf)

    def close(self):
        try:
            self.p.kill()
        except Exception:
            pass
        self.p.wait()


def hmp(sock_path, command):
    """One command on QEMU's human monitor (unix socket); returns the reply."""
    s = socket.socket(socket.AF_UNIX)
    s.connect(sock_path)
    s.settimeout(5)
    out = b""

    def until_prompt():
        nonlocal out
        while not out.endswith(b"(qemu) "):
            out += s.recv(65536)
    until_prompt()
    out = b""
    s.sendall(command.encode() + b"\n")
    until_prompt()
    s.close()
    return out.decode(errors="replace")


def one_run(args, logpath, evidence):
    argv = ["qemu-system-riscv64", "-M", "virt", "-cpu", "rv64,h=true",
            "-smp", str(args.smp), "-m", args.mem, "-nographic",
            "-bios", OPENSBI,
            "-kernel", os.path.join(BUILD, "xvisor/build/vmm.bin"),
            "-initrd", os.path.join(BUILD, "xvisor/build/disk.img"),
            "-append", BOOTCMD]
    mon = os.path.join(args.outdir, "qemu-monitor.sock")
    if evidence:
        # Only the evidence run has a monitor; timed runs use the plain argv.
        argv += ["-monitor", "unix:%s,server,nowait" % mon]
    r = {"argv": argv, "smp": args.smp, "mem": args.mem,
         "loadavg_start": os.getloadavg()[0]}
    with open(logpath, "wb") as logf:
        c = Console(argv, logf)
        try:
            t_prompt = c.expect(XV_PROMPT, args.timeout)
            if evidence:
                # Hypervisor-side view before the guest runs.
                for x in ("version", "host info", "guest list", "vcpu list"):
                    c.cmd(x, XV_PROMPT)
            t_kick = c.send(b"guest kick guest0\n")
            c.expect(XV_PROMPT, 60)
            c.send(b"vserial bind guest0/uart0\n")
            c.expect(FW_PROMPT, 120)
            t_auto = c.send(b"autoexec\n")
            t_linux = c.expect(LINUX_FIRST, args.timeout)
            # busybox init (stock inittab, "askfirst") waits for Enter.
            t_ask = c.expect(ASKFIRST, args.timeout)
            c.send(b"\n")
            t_shell = c.expect(SHELL_PROMPT, args.timeout)
            r["loadavg_end"] = os.getloadavg()[0]
            r["qemu_start_to_xvisor_prompt_s"] = t_prompt - c.t_spawn
            r["kick_to_linux_first_line_s"] = t_linux - t_kick
            r["kick_to_guest_shell_s"] = t_shell - t_kick
            r["kick_to_init_askfirst_s"] = t_ask - t_kick
            r["autoexec_to_linux_first_line_s"] = t_linux - t_auto
            # Always run the two required commands in the guest.
            c.cmd("uname -a", SHELL_PROMPT)
            c.cmd("cat /proc/cpuinfo", SHELL_PROMPT)
            if evidence:
                for x in ("cat /proc/cmdline",
                          "dmesg | grep -i -E 'sbi|hypervisor|riscv: |Machine model|virtio|ttyS|plic|goldfish'",
                          "cat /proc/interrupts",
                          "ls /sys/bus/virtio/devices/ /sys/bus/platform/devices/",
                          "for d in /sys/bus/virtio/devices/*; do echo $d $(cat $d/device) $(cat $d/vendor); done",
                          "free -m", "echo guest-shell-ok",
                          # keep both guest vCPUs busy in guest context
                          "(while true; do :; done) & (while true; do :; done) &"):
                    c.cmd(x, SHELL_PROMPT)
                # Independent of Xvisor and of the guest: ask QEMU itself in
                # which privilege/virtualisation mode the (single) hart is.
                samples = []
                for _ in range(20):
                    time.sleep(0.25)
                    reg = hmp(mon, "info registers")
                    f = {}
                    for ln in reg.splitlines():
                        w = ln.split()
                        if len(w) >= 2 and w[0] in ("pc", "V", "hstatus", "vsatp", "hgatp", "satp", "mstatus"):
                            f[w[0]] = w[-1]
                    samples.append(f)
                r["qemu_hart0_samples"] = samples
                r["qemu_hart0_V1_fraction"] = sum(1 for f in samples if f.get("V") == "1") / len(samples)
                logf.write(("\n\n##### QEMU monitor 'info registers' (hart 0), last of 20 samples, "
                            "taken while the guest runs two busy loops #####\n" + reg +
                            "\n##### V per sample: " + " ".join(f.get("V", "?") for f in samples) +
                            " #####\n\n").encode())
                # ESC x q: leave the virtual serial port, back to Xvisor.
                c.send(b"\x1bxq")
                c.send(b"\n")
                c.drain(1.5)
                c.cmd("guest list", XV_PROMPT)
                c.cmd("vcpu list", XV_PROMPT)
                # "vcpu dumpreg/dumpstat" take the numeric id from "vcpu list".
                # (a name is parsed as id 0, so the numeric ids are used) [Details of an unresolved upstream issue are kept in the project's private repository.]
                ids = [m.group(1).decode() for m in
                       re.finditer(rb"(\d+)\s+\d+\s+\d+\s+\w+\s+guest0/vcpu\d", c.buf[-2000:])]
                for x in ["vcpu dumpreg %s" % i for i in ids] + \
                         ["vcpu dumpstat %s" % i for i in ids] + \
                         ["guest region_list guest0", "vserial list", "vdisk list",
                          "net switch list", "net port list", "host cpu info", "host cpu stats"]:
                    c.cmd(x, XV_PROMPT)
            r["ok"] = True
        except Exception as e:  # report how far it got; never claim success
            r["ok"] = False
            r["error"] = repr(e)
        finally:
            c.close()
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", "--runs", type=int, default=5)
    ap.add_argument("--smp", type=int, default=1)
    ap.add_argument("--mem", default="512M")
    ap.add_argument("--timeout", type=float, default=1800)
    ap.add_argument("--outdir", default=os.path.join(BUILD, "runs"))
    ap.add_argument("--evidence", action="store_true",
                    help="one extra, untimed-for-statistics run that collects evidence "
                         "(guest and Xvisor commands, QEMU monitor) into boot-evidence.log")
    args = ap.parse_args()
    os.makedirs(args.outdir, exist_ok=True)
    if args.evidence:
        logpath = os.path.join(args.outdir, "boot-evidence-smp%d.log" % args.smp)
        r = one_run(args, logpath, evidence=True)
        r["log"] = logpath
        with open(os.path.join(args.outdir, "evidence-smp%d.json" % args.smp), "w") as f:
            json.dump(r, f, indent=1)
        print(json.dumps({k: v for k, v in r.items() if k not in ("argv", "qemu_hart0_samples")}), flush=True)
        if not r["ok"]:
            sys.exit(1)
    if args.runs == 0:
        return
    runs = []
    for i in range(1, args.runs + 1):
        logpath = os.path.join(args.outdir, "boot-smp%d-run%d.log" % (args.smp, i))
        r = one_run(args, logpath, evidence=False)
        r["run"] = i
        r["log"] = logpath
        runs.append(r)
        print(json.dumps({k: v for k, v in r.items() if k != "argv"}), flush=True)
    out = {"host": os.uname().release, "nproc": os.cpu_count(),
           "qemu": subprocess.run(["qemu-system-riscv64", "--version"],
                                  capture_output=True, text=True).stdout.splitlines()[0],
           "accel": "tcg", "smp": args.smp, "mem": args.mem, "runs": runs, "summary": {}}
    good = [r for r in runs if r["ok"]]
    for k in ("qemu_start_to_xvisor_prompt_s", "kick_to_linux_first_line_s",
              "kick_to_guest_shell_s", "kick_to_init_askfirst_s",
              "autoexec_to_linux_first_line_s"):
        v = [r[k] for r in good]
        if v:
            out["summary"][k] = {
                "n": len(v), "mean": statistics.mean(v),
                "stddev": statistics.stdev(v) if len(v) > 1 else None,  # sample (n-1)
                "min": min(v), "max": max(v)}
    path = os.path.join(args.outdir, "summary-smp%d.json" % args.smp)
    with open(path, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out["summary"], indent=1))
    print("wrote", path)
    sys.exit(0 if len(good) == len(runs) else 1)


if __name__ == "__main__":
    main()
