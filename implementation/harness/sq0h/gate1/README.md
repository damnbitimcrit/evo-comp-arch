# sq0h/gate1: Gate 1 injector prototype

The fault injector for Gate 1. It drives QEMU's gdbstub from pure Python and judges each run from evidence the target does not produce about itself.

- **Specification:** proposal `architecture/proposals/2026-11-30-exp-framework-gate1-harness-interface.md`, section 2.
- **Recorded decisions:** D-exp-framework-01 (hypervisor-state faults kept out of the recovery line) and D-exp-framework-02 (gdbstub injection accepted, with the shared emulator documented).
- **Status:** prototype on a bare-metal stand-in target, not on Xvisor. Nothing here writes to `evidence/measurement-log/`.

Claim tags: [source] primary source consulted, [measured] executed (command given), [computed] checked by a named script or test, [reasoned] argument given, [unverified] not checked.

## Files

| Path | What it is |
|---|---|
| `rsp.py` | GDB remote serial protocol client: framing, checksums, escaping, run-length encoding, target description, `p`/`P`/`m`/`M`/`c`/`s`/0x03, `qRcmd`, `Qqemu.PhyMemMode` |
| `proto.py` | CLI and engine: launcher, reference run, injection runs, classifier, summary with Clopper–Pearson intervals, `--probe` |
| `baremetal/` | target: `start.S` (entry, HS trap path, guest entry), `wl.c` (HS stand-in and VS workload), `link.ld`, `build.sh` |
| `patch_policy/` | a separate component (patch-policy conformance, proposal section 5); not described here |
| `../../tests/test_gate1_rsp.py` | protocol unit tests, no QEMU |
| `../../tests/test_gate1_proto.py` | helper tests, plus integration tests that skip without QEMU, the cross compiler or OpenSBI |

## Use

```sh
cd implementation/harness
PYTHONPATH=. python3 -m sq0h.gate1.proto --probe                                  # what the gdbstub exposes
PYTHONPATH=. python3 -m sq0h.gate1.proto --runs 10 --seed 20261202 --model gpr --out DIR
python3 -m pytest -q tests/test_gate1_rsp.py tests/test_gate1_proto.py
```

**Needs:**
- `qemu-system-riscv64`;
- `riscv64-linux-gnu-gcc` (only when building; `--elf` skips the build);
- OpenSBI at `/usr/lib/riscv64-linux-gnu/opensbi/generic/fw_jump.bin`.

**Output in DIR:**
- `build/wl.elf`;
- `ref/` and `runs/NNNN/`, each with `serial.txt` (console), `int.log` (QEMU's `-d int,guest_errors` trace) and `qemu.out`;
- `runs.jsonl` (one record per run);
- `summary.json` (metadata, reference run, summary).

The default DIR is a new temporary directory.

**Known failures:** three helper tests in `tests/test_gate1_proto.py` fail at the public repository's `6a992a3` in two recorded runs (M-publication-0002). The same three fail at the source revision `8b577b9` (M-publication-0003). See the [measurement log](../../../../evidence/measurement-log/publication.jsonl).
- `test_mode_class_never_puts_hs_or_m_in_the_workload_line`: `mode_class` returns `firmware` for `M` and `hypervisor` for `HS`; the test expects `hypervisor-firmware` for both.
- `test_classify_rules`: `classify` returns `other` for a run whose `DONE` digest matches the reference; the test expects `survived`.
- `test_summary_intervals_and_class_separation`: `summarize` returns no `classes` key.

## The two 2026-11-30 failures

### 1. The target printed nothing under OpenSBI

The cause was the old link map [measured 2026-12-02].

- It did not place `.note.gnu.build-id`, so `ld` put that orphan note at 0x80200000 and `_start` at 0x80200030.
- OpenSBI fw_jump jumps to 0x80200000, not to the ELF entry.
- The hart executed the note's first halfword, 0x0004, a reserved compressed encoding, and took an illegal-instruction trap to M mode. MEDELEG is 0xf0b509: bit 2 is clear, so illegal instructions are not delegated.
- OpenSBI redirected the trap to `stvec`, which still held 0x80200000. The trap repeated: 330,282 traps at epc 0x80200000 with tval 0x4 in a 5 s `-d int` trace.

Evidence: `readelf -S` showed `.note.gnu.build-id` at 0x80200000, and the trace was taken with `timeout 5 qemu-system-riscv64 -M virt -cpu rv64,h=true -smp 1 -m 128M -bios .../fw_jump.bin -kernel wl.elf -display none -serial file:... -monitor none -d int,guest_errors -D ...`.

The fix has three parts:
- `link.ld` discards notes, `.eh_frame` and `.comment`;
- `build.sh` passes `--build-id=none`;
- `link.ld` asserts `_start == 0x80200000`, so the link fails if the entry ever moves.

[measured: `readelf -h` gives entry 0x80200000, and the target prints BUF, P and DONE.]

### 2. The RSP client printed nothing over `-gdb`

Three things each suffice to explain it: the target's boot loop (failure 1), and the two below. Which one the 2026-11-30 attempt hit first is not known.

- **The XML parse failed.** `RSP.load_registers` raised `xml.etree.ElementTree.ParseError: unbound prefix`. QEMU's `target.xml` uses `<xi:include>` without declaring the `xi` namespace [measured with the original `rsp.py` against QEMU 8.2.2]. The client now scans the description with a tolerant reader (`rsp.scan_target_xml`). `tests/test_gate1_rsp.py::test_stdlib_xml_parser_rejects_qemu_target_xml` reproduces the parser failure.
- **Attaching pauses the VM** [measured]. A run that had printed 62 progress lines before the attach still showed 62 lines 1.5 s later, and `?` answered `T05`. It finished only after `c`. A client that attaches and never continues sees no output.

The old client also expanded run-length codes and escapes in a single pass. That decodes a run that starts inside an escape sequence wrongly. Since the rewrite, runs are expanded on the raw bytes first, and only binary replies are then unescaped. That order is the inverse of a stub that escapes and then encodes [reasoned; `test_expansion_precedes_unescaping`]. It is also, from memory, what GDB's `read_frame` does [unverified].

The framing, checksum, escaping and run-length rules, and both examples (`0* ` is `0000`; `0*"00` is eight zeros), come from the GDB manual [source: GDB manual, "Remote Protocol" > "Overview", read 2026-12-02]. The PhyMemMode packets are documented in QEMU's manual [source: QEMU docs, system/gdb.rst, "Examining physical memory", master branch, read 2026-12-02]. Their behaviour on 8.2.2 is measured below.

## Target

The workload runs in VS mode. The guest is entered from a minimal HS-mode stand-in, so injections can land in M, HS or VS mode (`start.S`, `wl.c`). It is not a hypervisor.

**Setup by the HS stand-in:**
- `hedeleg = hideleg = 0`;
- `hgatp = 0` (Bare). The guest never sets `vsatp`, so guest-virtual = guest-physical = host-physical.

**HS services:**
- `ecall` a7 = 1 prints a string for the guest;
- a7 = 2 halts;
- every other trap prints `TRAP scause sepc stval htval mode` and halts with `wfi`.

**Guest:**
- fills a 64 KiB buffer (xorshift64);
- hashes it 60,000 rounds with FNV-1a;
- prints `BUF`, `P` (every 256 rounds) and `DONE <digest>`.

**Layout** (`build.sh` default, ROUNDS = 60000):

| Range | Contents |
|---|---|
| 0x80200000 | entry and HS code |
| 0x80200380 – 0x802005b4 | guest text: `__guest_text_start`/`_end`, the `text` model's range |
| 0x80200638 | `buf`, 0x10000 bytes (the `mem` model's range) |

**Reference values** [measured]:
- digest `daceebad032fbb25`;
- a fault-free run takes 0.84–1.41 s of wall time [measured, indicative; vehicle cost].

**Checks:**
- **Round 0.** `proto.expected_round0` recomputes the buffer and the round-0 hash in Python from the C source's definition. It shares no code with QEMU or the compiler output. It matches the console's `P 0 97d88bfcdc9111e5` [computed: `test_expected_round0_matches_measured_console`; and every reference run checks it].
- **Reproducible build.** Compiling `start.S` straight to the ELF named its STT_FILE symbol after a random temporary (`ccXXXXXX.o`). Three builds of the same sources therefore had three SHA-256 values with identical loaded images. `build.sh` now compiles to fixed object names: three builds into different directories give the same SHA-256, `8b46024e…3908` [measured: `OUT=<dir> sh build.sh` three times; `objcopy -O binary` images compared with `cmp`].

## What QEMU 8.2.2 exposes

All measured 2026-12-02 on `qemu-system-riscv64` 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.18), `-M virt -cpu rv64,h=true`, OpenSBI 1.7. Command: `PYTHONPATH=. python3 -m sq0h.gate1.proto --probe`, plus the integration test.

| Question | Answer |
|---|---|
| Target description features | `org.gnu.gdb.riscv.cpu` (33 registers), `.fpu` (32), `.virtual` (1), `.csr` (147). `qSupported` reply: `PacketSize=1000;qXfer:features:read+;vContSupported+;multiprocess+` |
| Does it expose the privilege level? | Yes. `priv` is in `org.gnu.gdb.riscv.virtual`, register number 65 under GDB numbering. It reads 3 in M, 1 in HS and 1 in VS (all three observed) |
| Does it expose virtualization (V)? | **No.** `priv` reads 1 in both HS and VS, and bit 2 (the debug spec's v field) stays clear in VS. No register named v, virt or dcsr. `hstatus`, `vsstatus`, `hgatp` and `misa` are in the CSR feature, but none of them holds the current V [unverified: from memory of the H-extension specification, which keeps V out of every CSR] |
| Where V comes from | The monitor: `qRcmd` "info registers" prints ` V      =   1` in VS and `0` otherwise. The injector reads it there: about 3.7 ms per call [indicative, vehicle cost] |
| Does `Qqemu.PhyMemMode` work? | **Yes.** `qqemu.PhyMemMode` answers `0`; after `Qqemu.PhyMemMode:1` it answers `1`. With it on, `m`/`M` read and write guest-physical memory: a byte of `buf` flipped in physical mode reads back flipped in both modes, and restores. A flipped buffer byte changes the digest (8 of 8 VS-mode `mem` runs), so the write reached guest RAM |
| Do gdbstub writes to guest text reach executing code? | Yes, for the case tested: flipping bit 6 of the hot loop's `mul` (opcode 0x33 → 0x73, an undefined SYSTEM encoding) traps at exactly that pc. Seen as `TRAP 2 …` on the console and as `illegal_instruction` at that epc in `-d int`. So TCG invalidated the translated block, since the loop had been executing before the flip [reasoned] (`test_one_boot_two_injections`) |
| Where does a stop land? | At translation-block boundaries. Without stepping, 3 of 3 VS stops landed on the loop head 0x802004b6. `proto` single-steps a seeded 0–63 instructions after the stop |
| Is the `-d int` file current while the VM is stopped? | Yes. 125 lines at a stop, 125 after exit. The injector records the line count at the injection |
| Console sharing | OpenSBI writes to the same UART. Its illegal-instruction diagnostic has no trailing newline, so the target's `TRAP` line can follow it on the same line; the parser does not anchor `TRAP`/`DONE` to line starts |

## Injection and classification

Each run uses a fresh QEMU, started paused (`-S`). The QEMU options are:
- `-gdb unix:<sock>,server=on,wait=off`;
- `-serial file:<console>`;
- `-d int,guest_errors -D <trace>`;
- `-nodefaults -no-reboot`.

Steps per run:
1. Continue, then sleep a seeded delay δ ~ U(0, 0.95 × reference duration).
2. Stop with 0x03, then single-step a seeded k ~ U{0..63}.
3. Read `pc`, `priv`, `misa` and V. Decide the mode: M, HS, VS, VU, U, or S?/U? when V is unknown.
4. Flip one bit:
   - `gpr`: one of x1..x31, bit 0..63;
   - `mem`: a byte of `buf` through PhyMemMode, bit 0..7;
   - `text`: a byte of guest text through PhyMemMode.

   The flip is read back.
5. Continue, then wait for DONE or TRAP, QEMU's exit, or a timeout of max(3 × reference duration, reference + 5 s).

**Mode class (D-exp-framework-01).**
- M and HS go to "hypervisor/firmware resilience (investigation)".
- VS and VU go to "workload".
- Anything else goes to "unclassified".

The three lines are never summed. Each record also carries the region in the ELF of the pc at the injection: firmware, hv or guest. `summarize` counts disagreements between that region and the mode QEMU reports; the demonstration passes had 0 in 60 runs. That cross-check does not depend on QEMU's V bookkeeping [measured].

**Outcomes, first match wins** (`proto.classify`):

| Outcome | Rule |
|---|---|
| `late` | DONE or TRAP was already on the console at the stop; excluded from all rates |
| `other` | harness error, or QEMU exited |
| `survived` | DONE with the reference digest. Any trap evidence is recorded in `trap_observed` |
| `trapped` | a TRAP line, or an exception in `-d int` after the injection whose (cause, epc) never occurs in the reference trace. The reference trace's expected pairs are the OpenSBI boot traps and the guest's ecalls |
| `sdc` | no trap evidence, and either DONE with a different digest (`wrong-digest`), or the hart halted at a `wfi` without a well-formed DONE line (`no-valid-done`). Halted means two pc samples 50 ms apart were equal; the check is calibrated on every reference run, where it must say halted, and on a running guest in the integration test, where it must not. Example [measured]: a `text` flip in the hex formatter printed `DONE d:cee;:d032f;;25` for digest `daceebad032fbb25`. Before the halt check, the classifier called such runs "hang" |
| `hang` | still running at the timeout |

The digest is unkeyed FNV-1a. It detects accidental corruption of the output, which is this fault model. It does not detect deliberate modification.

**Per-run record fields:**
- the draw: `seed`, `run`, `delay_s`, `steps`;
- the stop and the hart: `pc_stop`, `pc`, `priv`, `virt_monitor`, `virt_priv_bit`, `misa`, `mode`, `class`, `region`;
- the injection: target, bit, old and new values, and `owner`;
- the evidence: `trace_lines_at_injection`, the console traps, up to 8 unexpected trace entries, `guest_errors` lines (recorded, not used by the classifier), `halt_check`;
- the result: `outcome` and `sdc_kind`;
- costs and identity: `injection_wall_s` (vehicle cost), `elf_sha256`.

## Demonstration (unlogged, 2026-12-02)

Commands, run one after another on the shared 4-vCPU host with the final code. Nothing was appended to the measurement log.

```sh
cd implementation/harness
PYTHONPATH=. python3 -m sq0h.gate1.proto --runs 10 --seed 20261202 --model gpr  --out <scratch>/demo3/gpr
PYTHONPATH=. python3 -m sq0h.gate1.proto --runs 10 --seed 20261202 --model mem  --out <scratch>/demo3/mem
PYTHONPATH=. python3 -m sq0h.gate1.proto --runs 10 --seed 20261202 --model text --out <scratch>/demo3/text
```

**Setup:**
- ELF SHA-256 `8b46024e8285fe125a4e30afd87d0636d0d283b699852777b99e5326525a3908`, identical in all three builds;
- reference digest `daceebad032fbb25`, with round 0 matching the Python model;
- the halt check said "halted" after DONE on all three reference runs;
- no `late` or `other` runs;
- 0 region/mode disagreements in 30 runs.

Each cell gives k/n and the 95% two-sided Clopper–Pearson interval [measured]:

| Model | Class (modes hit) | survived | sdc | trapped | hang |
|---|---|---|---|---|---|
| gpr | workload, n = 9 (VS 9) | 5/9 [0.212, 0.863] | 1/9 [0.003, 0.482] | 3/9 [0.075, 0.701] | 0/9 [0, 0.336] |
| gpr | hyp./firmware, n = 1 (M 1) | 0/1 [0, 0.975] | 0/1 [0, 0.975] | 1/1 [0.025, 1] | 0/1 [0, 0.975] |
| mem | workload, n = 8 (VS 8) | 0/8 [0, 0.369] | 8/8 [0.631, 1] | 0/8 [0, 0.369] | 0/8 [0, 0.369] |
| mem | hyp./firmware, n = 2 (M 2) | 2/2 [0.158, 1] | 0/2 [0, 0.842] | 0/2 [0, 0.842] | 0/2 [0, 0.842] |
| text | workload, n = 9 (VS 9) | 6/9 [0.299, 0.925] | 2/9 [0.028, 0.600] | 1/9 [0.003, 0.482] | 0/9 [0, 0.336] |
| text | hyp./firmware, n = 1 (M 1) | 0/1 [0, 0.975] | 1/1 [0.025, 1] | 0/1 [0, 0.975] | 0/1 [0, 0.975] |

**Notes:**
- **Trapped runs, console versus trace.** In the 4 trapped VS runs, the console's TRAP (cause, sepc) equals the trace's unexpected (cause, epc).
- **An M-mode trap only the trace saw.** The fifth trapped run was `gpr` run 8: a flip of `s4` in OpenSBI during boot (M mode, before the console was set up).
  - The console stayed empty (0 bytes).
  - The trace showed two `guest_errors` lines ("Invalid read at addr 0x10000008", "… 0x8") and then an M-mode `fault_load` at epc 0x8001318a.
  - The hart then halted at a `wfi`.
  - So the classification came from QEMU's trace alone. The target could not report the trap itself [measured].
- **What this is.** A smoke demonstration of the pipeline, not an estimate anyone should use.
  - **Sample size.** With 8 or 9 runs in a class and zero events, the one-sided 95% upper bound is 0.312 or 0.283. Bounding a rate below 0.01 needs 299 event-free runs, and below 0.001 needs 2,995 (`stats.zero_failure_sample_size`) [computed].
  - **Conditioning.** Class counts are random, because they depend on where the stop lands. The intervals are conditional on them.
  - **Shared draws.** The three models share the seed, so their delay fractions and step counts are paired, not independent.
- **What "survived" means.** "Survived" is masking: this target has no recovery mechanism, so these are not Gate 1 recovery rates.
- **The seed does not fix the mode.** An earlier pass with the same commands differed in run 7, which landed in M (`gpr`, `mem`) or HS (`text`). It also differed in `gpr` run 8 (survived) and in the classes' n.
  - Its counts, from code differing only in recorded fields: `gpr` workload 5/8 survived, 3/8 trapped; `mem` workload 8/8 sdc; `text` workload 5 survived, 2 sdc, 1 trapped of 8.
  - The delay is wall-clock, so the same draws can stop the hart at a different instruction or mode.
- **Mode rule versus target ownership.** `text` run 8 stopped in M mode, during OpenSBI boot. Its flip in guest text later corrupted the guest's DONE line (`no-valid-done`).
  - The task's mode rule puts that run in the hypervisor/firmware line, although the corrupted state was the guest's.
  - The rule can only move guest-state faults out of the workload line, never move hypervisor-state faults into it.
  - Target ownership was unresolved for this early trial. [D-exp-framework-05](../../../../architecture/decisions/D-exp-framework-05-fault-classification-by-ownership.md) subsequently recorded the classification rule.
- **Injection cost.** Stop to resume (`injection_wall_s`, which includes the steps, the mode read and the flip) took 6–22 ms, median 15 ms, over 30 runs [measured, indicative; vehicle cost].

## Independence of the injector

Required by D-exp-framework-02. Following D-ref-impl-01, independence is derived per fault model from evidence, never declared. Where evidence is missing, the default is "not independent".

### Fault model

Single-bit transient upsets in architectural state at one instant per run:
- one GPR of the hart, x1..x31;
- one byte of the guest's data buffer in guest-physical RAM;
- one byte of the guest's text.

The instant is a translation-block boundary plus 0–63 single steps, after a wall-clock delay. The model does not include:
- faults in CSRs, floating-point registers or the pc;
- faults in device state;
- multi-bit or permanent faults;
- faults below the ISA: caches, TLBs, pipelines.

### What the injector and the system under test share

- **The QEMU binary and version.** `qemu-system-riscv64` 8.2.2, Debian build 1:8.2.2+ds-0ubuntu1.18, one process per run. The same process:
  - executes the SUT;
  - serves the gdbstub, which is the injector's only access path for stop, read, write and step;
  - answers `info registers`, the source of V;
  - writes the `-d int` trap trace, which is the "independent" trace. Every trace line names `riscv_cpu_do_interrupt` in that same process [measured]. That this function also delivers the trap to the SUT is from memory of QEMU's `target/riscv` source [unverified].
- **The TCG translator.** It runs the SUT's code and must invalidate translated blocks when the gdbstub writes guest text. Stops take effect only at block boundaries.
- **Device models.** The ns16550 UART and the chardev file backend carry the console, which is the harness's only view of the SUT's output. Also shared: the virt machine's memory map, ACLINT and PLIC.
- **Firmware.** OpenSBI 1.7 is part of the SUT stack. It handles undelegated traps first and writes to the same console.
- **The host.** One Linux VM without KVM (4 vCPU Xeon), one kernel, one file system for console and trace files, one wall clock for delays and timeouts, and Python 3.13 for the harness.
- **The build toolchain.** `riscv64-linux-gnu-gcc` 13.3 builds the target. The harness reads symbol addresses and ranges from that ELF.
- **Authorship.** The target, the injector and the classifier were written in one session by one model family. That is a common cause for a shared misreading of what a trap or an outcome means.

### Fault classes the sharing can hide

1. **Gdbstub write defects that are consistent with reads.**
   - The flip is confirmed by reading it back through the same gdbstub path.
   - A QEMU defect that makes reads agree with a write that never reached the CPU state would pass the read-back.
   - Partial evidence against it: the effects observed downstream (8/8 VS `mem` flips changed the digest; the `mul` positive control trapped at the flipped pc). These cover only the cases exercised.
2. **Stale translation.**
   - A text flip that TCG fails to propagate reads back correctly and is then never executed. It would be counted "survived".
   - The positive control shows invalidation for one case: a hot loop, with the flip at a stop.
   - It does not cover other cases, for example code in the block being executed, blocks that span pages, or other QEMU versions.
3. **Trap delivery and trap logging share code.**
   - A QEMU defect that drops or misroutes an exception would be absent from the SUT's TRAP line and possibly from the trace too, so a trap could look like `sdc` or `hang`.
   - The console-versus-trace comparison (4/4 agreement on VS traps) catches only defects where the two disagree.
4. **Mode classification.**
   - `priv` and V both come from the same QEMU state that runs the SUT. A defect in QEMU's virtualization bookkeeping would misclassify consistently.
   - The cross-check against the ELF code region (0 disagreements in 60 runs) does not depend on that bookkeeping. It does depend on the harness's ELF reader and on the target's layout (one mode per region), which holds for this stand-in, not for Xvisor.
5. **Systematic emulation errors common to the reference run and the injected runs.**
   - Outcomes are judged against a reference digest produced by the same QEMU, so a deterministic emulation error cancels.
   - The only check independent of QEMU is the Python round-0 model. It covers the buffer and one of 60,000 rounds.
6. **Device-model faults.**
   - A UART or chardev defect that drops or corrupts output looks like `sdc`, `hang` or a missed DONE. The harness cannot tell it from a workload fault.
   - Faults inside device models are not injected at all.
7. **Faults QEMU does not model.**
   - QEMU has no microarchitecture and no ECC, so upsets in caches, TLBs, pipeline latches or the uncore cannot be expressed.
   - Faults in QEMU's own host-side state are not injected either.
8. **Host effects.**
   - A host stall or a host memory error affects the SUT and the injector's timing together. For example, a stall past the wall-clock timeout is classified `hang`.
   - The timeout is a vehicle-dependent threshold.

### Fault classes the sharing cannot hide

These are bounded by the fault model above and by QEMU implementing the ISA paths used.

- **Logic errors in the SUT's own software**, here the HS stand-in and the guest; in Gate 1, the hypervisor.
  - QEMU executes them as ISA semantics, and their effect is judged on evidence the SUT does not author about itself: the reference digest, the console parse, and the `-d int` trace.
  - The SUT's self-report (its TRAP line) is corroborated, never trusted alone.
- **Guest-visible state the injector reads back itself.**
  - The flipped register or byte differs from its old value in exactly one bit, as QEMU exposes it, subject to class 1.
  - The pre-injection values are recorded, so the injection is reproducible as data even though the stop instant is not.
- **Whether a run started.** Every reference run checks the Python round-0 model, which shares no code with QEMU or the compiler output.
- **Whether injections hit the intended privilege mode, in the sense of D-exp-framework-01.** QEMU's mode readout is checked against the ELF region. Class 4 bounds this.

**Removing the sharing.** Phase 2: a hardware debug-module or JTAG injector removes the shared emulator. Until then, the dependency is a prototype limit.

## Prototype limits

- **Not reproducible to the instruction.** The seed fixes the delay fraction, the step count, the register or address, and the bit; it does not fix the stop instant. The record holds the actual pc and mode. A reproducible stop would need icount or a breakpoint and step budget.
- **Stops are not uniform over dynamic instructions.** They land at block boundaries plus up to 63 steps.
- **A stand-in target.** Not Xvisor; no recovery; no guest kernel. VU and U modes are decoded but never reached.
- **One QEMU process per run.** Measured costs are vehicle costs:
  - about 1–2 s per run, dominated by process start, OpenSBI boot and the 0.84–1.41 s workload;
  - stop to resume, recorded per run as `injection_wall_s`, took 6–22 ms (median 15 ms, 30 runs);
  - `info registers` takes about 3.7 ms.

  None of these is a property of the injection method [measured, indicative].
- **The socket path.** The gdbstub socket goes in the run directory when the path is short enough. Otherwise it goes in a fresh directory from `tempfile.mkdtemp` (sun_path holds at most 108 bytes).
- **No logging.** Runs are not logged to `evidence/measurement-log/`. The v1 `gate` block, the run plan hash and preregistration (proposal section 2.5) are not wired in.
