# Review gate1-injector: the Gate 1 injector prototype (`sq0h/gate1`)

- **Reviewer.** Adversarial reviewer in the exp-framework workflow, 2026-12-02. I did not write the reviewed code, target or documents.
- **Reviewed files** (`ws/exp-framework` at `68caf44` when I started; the gate1 code is unchanged since `4f5797a`, and is still unchanged at `312f235`, the HEAD when I finished):

  | File | SHA-256 |
  |---|---|
  | `sq0h/gate1/proto.py` | `444e49a3…580291af` |
  | `sq0h/gate1/rsp.py` | `603b1aa8…10643fb9` |
  | `sq0h/gate1/README.md` | `76ee11d1…c433dbe6` |
  | `sq0h/gate1/baremetal/start.S`, `wl.c`, `link.ld`, `build.sh` | `dd8b42f5…`, `63ad0e7d…`, `71222d98…`, `131c4c40…` |
  | `architecture/proposals/2026-11-30-exp-framework-gate1-harness-interface.md` (last changed `f1814de`) | `0d218753…cafc6e8e` |

  I also read `tests/test_gate1_rsp.py`, `tests/test_gate1_proto.py`, D-exp-framework-01 and -02, D04 (`/home/user/wt/wp1`), and formal's Gate 1 text §2–3.2 (`/home/user/wt/formal`).
- **Changes during the review.** Commit `c76d6e7`, made while I worked, added three things:
  - owner decision **D-exp-framework-05** (classify by ownership of the affected state);
  - `sq0h/gate1/ownership.py`, with `tests/test_gate1_ownership.py`;
  - a rewritten proposal §7.

  `proto.py`, `rsp.py` and the README did not change. §1.3 assesses the question I was given against D-01, and then the owner's answer, D-05, together with `ownership.py`.
- **Vehicle.** `qemu-system-riscv64` 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.18), OpenSBI 1.7-1~24.04.1, `riscv64-linux-gnu-gcc` 13.3.0, Python 3.13. The host is a shared 4-vCPU VM without KVM.
- **Independence.**
  - I did not read the other reviews in `docs/reviews/`. A directory listing showed me their names.
  - The reviewed author and I are the same model family. Agreement between us is a shared reading, not independent confirmation (D-ref-impl-01: independence is derived, not declared).
  - Every QEMU fact below was measured through the prototype's own RSP client and the same QEMU binary. So the review inherits the shared-emulator dependency it examines (README class 1–7).
- **Files written.**
  - This file.
  - `tests/test_review_gate1-injector.py`: 16 tests for 14 findings (G1, G1b, G2–G13). All 16 fail on the reviewed code.
- **Not done.** No commit, no measurement-log lines, and no edits to the gate1 files.
- **Tags.** [source] read in a primary source this session; [measured] ran it (the command is given); [computed] checked by a named script or test; [reasoned] argument given; [unverified] not checked.
- **Status vocabulary.** Every finding below is **confirmed, not mitigated** (owner rule D24): a reproducer shows it, and nothing removes it yet.

## Verdict summary

1. **Mode readout is right for what I could exercise.**
   - `priv` plus the monitor's V gives M, HS and VS correctly at deterministic stops. For example, at `hv_trap_entry` it reads HS (priv 1, V 0), and at the guest's `ecall` it reads VS.
   - The *classification built on it* has three defects:
     - it puts guest-owned live registers into the hypervisor line at HS trap entry and exit (**G1**, and in `ownership.py` **G1b**);
     - it merges M-mode firmware with HS in the D-exp-framework-01 line (**G8**);
     - its memory address space is system-physical, not guest-physical, which breaks the `mem`/`text` models and the ownership reading under any G-stage translation (**G9**).
2. **The parent's intended reading of D-exp-framework-01 was closer to the decision than the prototype** (§1.3). That reading: `mem`/`text` faults by target ownership, `gpr` faults by mode.
   - It contradicted the recorded Consequences bullet, so it needed the owner. The owner has since decided D-05: ownership everywhere, "even when the hypervisor is accessing it".
   - `ownership.py` still decides live GPRs by mode (rule R1), with a justification that is false in the trap windows. So the G1 misattribution survives D-05 (**G1b**).
   - Its prototype region map does not match the prototype's ELF, so the workload buffer is "unclassified" (**G11**).
   - `proto.py` does not use it yet, although proposal §7 says records carry `ownership_basis` (**G12**).
   - Ownership must be taken at the injection instant. Before the guest starts, its memory is not live state: 3.6–8.2% of stops here [measured].
3. **Outcome classification can be wrong in five ways I reproduced end to end or with the prototype's own `injection_run`/`reference_run`:**
   - "survived" ignores all workload output except the DONE digest (**G2**: 79 corrupted output lines, verdict "survived");
   - "trapped" accepts the SUT's own TRAP line with no trace corroboration (**G3**: a cause QEMU never raised), although the README says the opposite;
   - asynchronous interrupts count as exceptions (**G4**, latent here, active on any timer-driven SUT);
   - a host stall is a "hang" (**G5**);
   - the reference run's two independent checks do not gate the campaign (**G6**).
   - The halt check's pc comparison has almost no power: 39/42 equal on a running hart (**G10**).
4. **Injection correctness.**
   - Flips are read back, through the same path, and their effects are visible downstream (G1, G2, G9 controls).
   - The stop pauses the guest's clock. Single-stepping after it does not: 63 steps advanced `mtime` by 3.8–4.1 ms (**G7**).
   - Under G-stage translation, a PhyMemMode flip at a guest-physical address misses the guest entirely (**G9**). [Details of an unresolved upstream issue are kept in the project's private repository.]
5. **The independence section is careful but incomplete.** It omits four things:
   - the time and interrupt perturbation by the injector (G7);
   - that the SUT authors every console byte the classifier reads (G3);
   - the injector's address-space semantics (G9);
   - the halt check's dependence on the same stop mechanism (G10).

   Five of its "cannot hide" claims are contradicted by the code or lack support (§4).
6. **Statistics.**
   - All 12 interval cells in the README's demonstration table recompute exactly [computed].
   - Two zero counts are stated without their upper bound.
   - "Reproducible only in distribution" assumes a stationary host: the late fraction tracked the reference run's speed (2/12, 0/12, 3/12 at 1.25, 0.86 and 1.24 s) [measured].
   - The seed caveat is stated wherever the results are cited in prose, but not in the CLI's own summary output (§5).

## 0. What I ran

| What | Command | Result |
|---|---|---|
| Existing tests, with QEMU | `cd implementation/harness && python3 -m pytest -q -o addopts="" tests/test_gate1_rsp.py tests/test_gate1_proto.py` | 30 passed, including `test_one_boot_two_injections` and `test_cli_two_runs` [measured] |
| Unlogged smoke demo | `PYTHONPATH=. python3 -m sq0h.gate1.proto --runs 12 --seed 4242 --model {gpr,mem,text} --out <scratchpad>/demo/<model>`, one after another | Below [measured] |
| Probes | Scratch scripts in the session scratchpad, not in the repo. They drive `proto.Session` and `rsp.RSP` with gdbstub software breakpoints (`Z0`/`z0`) | Cited per finding |
| Reproducers | `python3 -m pytest -q -o addopts="" "tests/test_review_gate1-injector.py"` | All 16 fail, in about 15 s. The first 12 were stable over 3 runs [measured] |

**Smoke demo** (ELF built by the CLI with ROUNDS 60000, digest `daceebad032fbb25`; round 0 matched the Python model in all three reference runs; the halt check said halted after DONE in all three):

| Model | Reference duration | late | Workload line (VS) | Hypervisor/firmware line |
|---|---|---|---|---|
| gpr | 1.25 s | 2 | n = 10: survived 4, sdc 3, trapped 2, hang 1 | n = 0 |
| mem | 0.86 s | 0 | n = 11: sdc 11 | n = 1 (M): survived 1 |
| text | 1.24 s | 3 | n = 9: survived 7, sdc 1, trapped 1 | n = 0 |

**What the demo shows** [measured]:
- **The gpr hang is genuine.** The flip was `t4` (the round counter) bit 47, at stop pc 0x802004b6, which put the counter past ROUNDS; the console kept printing `P 000080000006…`. Its halt check read pc1 = pc2 = 0x802004b6 (the loop head) with `at_wfi` false, so only the wfi test kept a running hart from reading "halted" (G10).
- **The M-mode `mem` run** flipped `buf` during OpenSBI boot (stop at 0.034 s), before the guest filled the buffer. The flip was overwritten, so the run "survived" (§1.3).
- **The text sdc** is `no-valid-done`. A flip in the DONE print path suppressed the DONE line, and the hart halted at `wfi`. That is an omission, reported as `sdc` (§2).
- **All five late runs** stopped in HS at `hv_halt`'s `wfi`. Their records still carry the drawn `steps` (54, 30, 54, 30, 0), although `injection_run` takes no steps on a late run (§2).

## 1. Mode classification

### 1.1 Is the mode read correctly?

**For the stops I could construct, yes** [measured: probes and G1, G3, G7, G9]. At a breakpoint on `hv_trap_entry`, reached from a guest `ecall`, `state()` returned pc 0x80200050, priv 1, monitor V 0, mode HS. At breakpoints on guest `ecall`s it returned VS. After 63 single steps from `hv_trap_entry` it returned HS at pc 0x80200362. The integration test also checks mode against the code region at one running stop. `decode_mode` is a faithful table [source: `proto.py` 127–145].

**Residual uncertainties:**
- **Multi-hart.** `priv` comes from the gdbstub's selected thread, and V from the monitor's current CPU. Nothing checks that they are the same hart. With `-smp 1` they are; Gate 1 may not run with one hart [reasoned; not exercised].
- **Bit 2 of `priv`.** That `priv` bit 2 is the debug spec's v field is [unverified] in the README and code. If a later QEMU sets it while the monitor says 0, `decode_mode` silently takes 1 rather than flagging a conflict [source: `proto.py` 133–134].

### 1.2 Where the classification is wrong

**G1: HS trap entry and exit windows hold guest registers.**
- Proposal §7 justifies "gpr by mode": "the guest's registers are then saved in memory and the live ones belong to the hypervisor."
- That is false between `hv_trap_entry` and the last `sd`, and between the first `ld` and `sret` (about 64 instruction instants per trap here) [source: `start.S` 49–119].
- In this build the guest's running hash `h` lives in `a3` across the print `ecall` [measured: `riscv64-linux-gnu-objdump -d`; probe].
- A flip of bit 0 of `a3` at `hv_trap_entry` (HS) changed the guest's digest (wrong-digest sdc), and the run was classed `hypervisor-firmware` [measured: `test_G1_…`].
- On this stand-in HS stops are rare: 0 of 31 non-late stops in my demo, and 1 of 60 in the README's two passes. Under Xvisor, which takes timer, SBI and MMIO traps continually, the windows are a larger share of HS time [reasoned].

**G8: M-mode firmware and HS share one line and one interval.**
- D-exp-framework-01 sends "HS-mode injections" to "a third report line … with its own interval". It says nothing about M.
- `mode_class` puts M and HS together [source: `proto.py` 148–153].
- In the README's demonstration that line held 4 runs, all M mode during OpenSBI boot, and no HS run [source: README demonstration table]. The line reported as hypervisor resilience measured firmware boot.
- Audit C16 makes M-mode firmware the *repairer* of the hypervisor, so mixing the two populations is incoherent for the investigation D-01 asks for.
- The README's "the three lines are never summed" holds, but within the line, M and HS are summed.

**G9: the memory models address system-physical memory.** See §3. This matters for classification. If `mem`/`text` move to ownership classification, a "guest" address under Xvisor's G-stage tables can be hypervisor memory. A hypervisor-state fault would then enter the workload line, which is the one direction the README says cannot happen ("never move hypervisor-state faults into it").

### 1.3 Is the parent's reading consistent with D-exp-framework-01?

The reading under review: classify `mem`/`text` faults by target ownership, and `gpr` faults by the hart mode at the stop.

**What D-01 says** [source: `architecture/decisions/D-exp-framework-01-gate1-hypervisor-state-faults.md`]:
- **Decision:** "Faults injected into the hypervisor's own state (harts stopped in HS mode, hypervisor memory) are excluded".
- **Owner's words:** "Exclude hypervisor-state faults from Gate 1's recovery criterion".
- **Consequences** (written by the recorder, exp-framework): "the injector classifies every injection by the privilege mode it hit".

**Verdict:**
- **Consistent with the owner's words and the Decision sentence.** The governing noun is "hypervisor's own state". The parenthetical names a register-side instance ("harts stopped in HS mode") and a memory-side instance ("hypervisor memory"). That reads as registers by mode and memory by owner, which is the parent's reading. The prototype's all-mode rule fits the decision less well: a `text` flip at an M-mode boot stop corrupted guest output and was filed under hypervisor/firmware [source: README demonstration notes].
- **Inconsistent with the recorded Consequences bullet**, which says "every injection by the privilege mode it hit". The recorder wrote that text, so changing it amends the decision record. It should be put to the owner as an amendment to D-01, not only in proposal §7.
- **"gpr by mode" is literal to the parenthetical, not to the principle.** In G1 the flipped value is guest state, which the principle says is in scope. The parenthetical "harts stopped in HS mode" puts it out of scope. D-05 item 2 has since settled this for the principle (§1.4). My test accepts "workload" or "unclassified", anything but the hypervisor line.
- **Ownership is time-dependent**, and the reading needs a liveness rule:
  - **Before the guest starts.** The guest's first output (`BUF`) appeared 0.046–0.071 s after continue, in 5 boots. With δ ~ U(0, 0.95 × reference), 3.6–8.2% of stops land before the guest starts [measured: probe, 5 boots of the 60,000-round ELF].
    - A `mem` flip there hits `.bss` that the guest will overwrite, so it is always masked. My demo's M-mode `mem` run is an example.
    - A `text` flip there is an image corruption before first execution, not a transient during execution.
    - Under ownership classification, both enter the workload line and inflate "survived".
  - **Under Xvisor.** A physical page's owner changes as the hypervisor allocates and maps memory. Ownership at the injection instant must come from QEMU's view of `hgatp` (a G-stage walk done by the harness). It must not come from the hypervisor's own bookkeeping, which would be the SUT judging itself (audit A1), nor from ELF symbols (G9).
- **M mode needs its own place** under an ownership reading. Firmware state is neither the guest's nor the hypervisor's (G8).
- **The README's "can only move guest-state faults out of the workload line" is not harmless.** Removing a subpopulation of guest faults selected by instant (trap windows, boot) changes what the workload line estimates, in either direction [reasoned].

### 1.4 After the owner's answer: D-exp-framework-05 and `ownership.py` (commit `c76d6e7`)

**What D-05 decides** [source: `architecture/decisions/D-exp-framework-05-fault-classification-by-ownership.md`]:
- Faults are classified by "who owns the architectural state it affects, not by the privilege mode at injection time".
- "Guest-owned state remains within Gate 1's recovery scope, even when the hypervisor is accessing it."
- Ambiguous or shared state is classified explicitly, with a justification.
- Consequences: "mode is no longer a classifier"; "the injector is changed to classify through the table".

That settles §1.3's open questions in favour of ownership. I checked the new module against the decision and against the prototype [source: `sq0h/gate1/ownership.py`]:

- **G1b: rule R1 still decides live GPRs by mode, with a false premise.**
  - R1's basis reads: "live GPR/pc in HS mode (V=0) is the hypervisor's execution context; the guest's registers are in its save area (rule M2)".
  - At `hv_trap_entry` the guest's hash was live in `a3`, and the stand-in's save slot for `a3` (the trap frame at `hv_stack_top` − 256 + 13·8) still held the previous trap's value, 0x8020060d [measured: `test_G1b_…`]. `classify_register("a3", "HS")` says hypervisor.
  - By D-05 item 2 this is guest state. The same holds at the M-level trap entry when OpenSBI takes a trap from VS [reasoned].
  - R1's docstring says mode decides "only where the architecture itself makes ownership depend on mode". The architecture does not decide this; the hypervisor's save and restore code does. So R1 needs the SUT's trap entry and exit ranges, from the A1 map, just as memory does.
- **G13: rule R2 names CSRs "independent of mode", but the gdbstub's names are not.**
  - At a VS stop, the gdbstub's `stvec` and `sscratch` read the guest's VS copies (0x0 and 0x0). The stand-in's own values (0x80200050 and 0x80214640) appear only after the hart enters HS [measured: probe and `test_G13_…`].
  - So a `stvec` flip at a VS stop is a guest-state fault that R2 labels hypervisor.
  - Also, while V=1 the HS values are not reachable through the gdbstub at all. That QEMU 8.2.2 keeps them in swap fields is [unverified: from memory of `riscv_cpu_swap_hypervisor_regs`].
  - No CSR fault model exists yet. This bites when one is added.
- **G11: `prototype_regions()` does not fit the prototype.**
  - It looks up `guest_start`/`guest_end`, `hyp_start`/`hyp_end` and `vcpu_save_start`/`vcpu_save_end`. `link.ld` defines none of them, so the map holds only OpenSBI, and `buf` is "unclassified", excluded from every rate [measured: `test_G11_…`].
  - The stand-in's owners also interleave:
    - HS text runs [0x80200000, 0x80200380);
    - guest text runs [0x80200380, 0x802005b4);
    - HS rodata (the `TRAP ` strings) sits at 0x802005b8;
    - guest `.bss` (`line`, `buf`, `progress`) runs from 0x802005e8;
    - the HS stack comes next, and its top 256 bytes are the guest's save area under M2;
    - the guest stack is last.

    [measured: `riscv64-linux-gnu-nm -n`]. No pair of contiguous "guest image" and "hypervisor image" regions describes this.
- **G12: the injector does not use the table yet.**
  - Proposal §7 says "Each record carries `owner`, `ownership_basis` and the mode at the stop". D-05's Consequences say "the injector is changed to classify through the table".
  - `proto.py` is unchanged: `class` comes from `mode_class(mode)`, there is no `ownership_basis`, and a `gpr` record's `owner` is "mode-dependent" [measured: `test_G12_…`].
  - Until it is wired, G8's remedy (a separate `firmware-resilience` line, which `ownership.py` has) is not in effect. G8 stays confirmed, not mitigated.
- **Memory addresses.** `Region.start` is documented as "machine-physical", which matches what PhyMemMode reaches (G9). But the `mem` and `text` models draw their addresses from ELF symbols, which are guest-physical. They coincide only because `hgatp` is Bare. Under Xvisor the harness must translate each drawn guest-physical address through a harness-side `hgatp` walk before it injects and before it classifies (G9).
- **Liveness is still open under D-05.**
  - Pre-guest stops (3.6–8.2% here) flip memory that the guest has not yet made live.
  - Under Xvisor, the owner of a machine page changes over time.
  - D-05's map is static (`sut.json`). Either it must be checked at the injection instant, or the stop distribution must be restricted to instants at which it holds. Either way, say which.

## 2. Outcome classification

| Outcome | Can it be wrong? | Evidence |
|---|---|---|
| `survived` | **Yes (G2).** Only the last DONE digest is compared. Formal's text and D04(d) require "the same output as a fault-free run". A VS flip of `a0` (the guest's loop-invariant line pointer) at its P 0 `ecall` made HS print all 79 later P lines without their "P". The digest was unchanged, so the run was "survived" | `test_G2_…` [measured] |
| | Also: `n_done` is computed but ignored. If two DONE lines appear, the last one decides | [source: `proto.py` 165–171, 181] |
| | Also: the harness stops watching at the first DONE, so effects that occur after DONE are not seen. Examples: a flip in `guest_entry`'s halt path, or latent corruption | [reasoned] |
| `trapped` | **Yes (G3).** `console_trap or unexpected_trace > 0`: the SUT's TRAP line alone suffices. At HS just after `csrr t4, scause`, flipping bit 0 made the stand-in print `TRAP 000000000000000b …`. QEMU's trace showed no exception at all after the injection, and the run was "trapped" | `test_G3_…` (unit and end to end) [measured] |
| | **Yes (G4).** The `async` field of `-d int` entries is ignored, so a timer interrupt at a new pc turns a wrong-digest run into "trapped". Latent: the stand-in has no interrupts | `test_G4_…` (prototype `injection_run` with a scripted session) [computed] |
| | Design limit for Gate 1: the expected set is the (cause, epc) pairs of one reference run. It fits only a deterministic SUT. Under Linux, demand-paging faults and interrupts land at timing-dependent pcs | [reasoned] |
| `hang` | **Yes (G5).** A wall-clock timeout with no progress check. A null-fault control run that the host stopped (SIGSTOP) for longer than the timeout was "hang". README class 8 names the risk; nothing mitigates it | `test_G5_…` [measured] |
| | Related (G10): the halt check's two pc samples were equal on a running hart in 39/42 checks, and 24/25 in the test. So "halted" rests on the wfi test alone. An idle SUT in a wfi loop between timer interrupts would read "halted" | `test_G10_…` [measured]; idle case [reasoned] |
| `sdc` | Merges corruption (`wrong-digest`) and omission (`no-valid-done`) into one rate. The kind is in each record but not in the summary | [source: `summarize`] |
| | The `no-valid-done` verdict depends on the halt check, whose positive control does not gate the campaign (G6) | `test_G6_…` [computed] |
| `late` | Also absorbs "TRAP on the console before any injection", which is a fault-free failure. It is excluded from all rates rather than reported as an anomaly | [source: `proto.py` 538] |
| | The record keeps the drawn `steps` although none were taken | [measured: demo] |
| | A stop during the DONE line's printing is not "late". The `mem`/`text` flips there are dead and count as "survived" | [reasoned] |
| `other` | Harness errors and "QEMU exited" share one outcome, and both are in the class's n. A step into `wfi` ends in a 10 s socket timeout and becomes "other", even when DONE was printed | [source: `rsp.step` docstring; `classify`] |
| | A SUT-requested reset under `-no-reboot` exits QEMU. That is a survival failure, not a harness error | [reasoned] |

**The task's three examples:**
- **A trap the workload handles silently** cannot occur in the guest here: `hedeleg = 0`, and the HS stand-in halts on every non-ecall trap. With OpenSBI emulation and a correct digest it would be "survived" with `trap_observed`, which is right by the README's rule. Under Linux it would be common, and the set rule above would mislabel it.
- **A hang caused by host stalls:** reproduced (G5).
- **A digest printed before the fault took effect:** the late rule covers a complete DONE line. A partial line or post-DONE effects are not covered.

## 3. Injection correctness

- **Read-back.**
  - `flip_reg_bit` and `flip_mem_bit` write, then read back, and raise on a mismatch [source: `rsp.py` 392–416]. The read-back uses the gdbstub path that wrote, as the README says (class 1).
  - Downstream effects confirm the flips reached architectural state in the cases I constructed: G1 (digest changed), G2 (output changed), G9 control (digest changed) [measured].
- **G9: PhyMemMode is system-physical.**
  - The README ("With it on, `m`/`M` read and write guest-physical memory"), `rsp.flip_mem_bit` and proposal §2 call it guest-physical. That holds only because the stand-in runs with `hgatp` = Bare.
  - Test setup: at the guest's P 0 print, an Sv39x4 G-stage table (leaves V R W X U A D) maps guest page 0x80201000 (inside `buf`) to system page 0x80700000, which holds an exact copy.
  - Control 1: with no flip, the guest's digest stayed at the reference.
  - Control 2: a flip at 0x80700100 changed the digest.
  - The `mem` model's own write, `flip_mem_bit` at 0x80201100, left the digest at the reference. The flip landed in memory the guest no longer maps [measured: `test_G9_…`].
  - Under Xvisor that memory can be anything, including the hypervisor's.
- [Details of an unresolved upstream issue are kept in the project's private repository.]
- **G7: does the stop perturb the run?**
  - The stop itself does not move the clock: `mtime` (ACLINT, 0x0200BFF8, 10 MHz) did not change over 0.3 s and 0.5 s stopped, nor across `info registers` [measured: probe, `test_G7_…`].
  - The 0–63 single steps do: 63 steps took 18 ms of host time and advanced `mtime` by 38,097 and 40,795 ticks (3.8 and 4.1 ms) [measured].
  - Proposal §1's "the hypervisor … cannot observe it as an event" is therefore false for a SUT that reads `time` or has a timer pending.
  - QEMU's default single-step flags also hold off interrupts and timers while stepping [unverified: from memory], so the stepped instructions run on a trajectory an unperturbed SUT might not take.
  - None of this affects the stand-in, which has no timer.
- **Breakpoints.** With a software breakpoint on the DONE `ecall` of a 20,000-round run (about 0.3 s free-running), the breakpoint was not reached within 10 s [measured once; cause unverified]. Measure this before adopting breakpoint-based stops for reproducibility.
- **Where the flip lands.** The record's `pc` is the injection instant, after the steps, and `pc_stop` is before them. Both are correct [source: `proto.py` 539–546].

## 4. The independence section (README, required by D-exp-framework-02)

**What it does well:**
- It derives rather than declares.
- It names the fault model and its exclusions.
- It lists the QEMU process, TCG, device models, firmware, host, toolchain and authorship as shared.
- Its eight hidden fault classes are real.

**What it omits:**
1. **The injector perturbs the SUT's time and interrupt delivery** (G7). This is a shared-state common cause: the injector's stepping and the SUT's clock are the same QEMU state. It belongs under "what they share" and "classes the sharing can hide". For example, a timer-driven recovery path whose behaviour changes because of the time jump.
2. **The SUT authors the console.**
   - Every console byte the classifier reads, including the guest's BUF/P/DONE lines, is written by the HS stand-in's `hv_putc` on the guest's behalf [source: `wl.c` 32–33, 80–107, 118, 130]. In Gate 1, Xvisor relays the guest console.
   - A relay defect that drops, corrupts or fabricates lines is shared by the SUT and the evidence channel. G3 shows a fabricated TRAP line being accepted.
3. **The injector's address-space semantics** (G9): what "guest-physical" means to PhyMemMode, and that the gdbstub's own guest view fails under G-stage translation.
4. **The halt check uses the same stop mechanism as the injection.** Stops land on block boundaries, so its pc samples carry little information (G10).
5. **The trap trace includes asynchronous interrupts** (G4). Its expected-pair set is drawn from one run, so the trace's independence from the SUT depends on the SUT being deterministic.

**Claims in "Fault classes the sharing cannot hide" that the code contradicts:**
- "their effect is judged on evidence the SUT does not author about itself: the reference digest, the console parse …". The console is SUT-authored (item 2). What gives independence is the comparison with a fault-free reference, not authorship.
- "The SUT's self-report (its TRAP line) is corroborated, never trusted alone." `classify` trusts it alone (G3).
- "Whether a run started. Every reference run checks the Python round-0 model …". It is checked and recorded, but `ok` ignores it (G6). The halt check's "must say halted" calibration is likewise not enforced (G6).
- "Guest-visible state the injector reads back itself … differs … in exactly one bit". For `mem`/`text` the byte is system-physical, so it need not be guest-visible (G9).
- "Whether injections hit the intended privilege mode … checked against the ELF region": "0 disagreements in 60 runs" has no bound, and the check was exercised almost only on VS hot-loop stops (§5).

## 5. Statistics and reproducibility

- **Intervals.** All 12 Clopper–Pearson cells of the README's table recompute exactly with `sq0h.stats.proportion_ci` [computed]. Other values that recompute:
  - the zero-event one-sided bounds 0.283 and 0.312 (n = 9, 8);
  - the sample sizes 299 and 2,995 [computed: `zero_failure_sample_size`];
  - `format_summary`'s bound formula, 1 − 0.05^(1/n).
- **Zero counts** (owner rule: give the one-sided bound and the distribution it holds for):
  - "0 disagreements in 60 runs" (README, classification section) and "0 region/mode disagreements in 30 runs" (demonstration) carry no bound.
  - The bound for 0/60 is 0.049 one-sided at 95% [computed]. It holds for the stop distribution of those runs: almost all VS hot-loop stops, a few M boot stops, and 1 HS stop across both passes. So it says little about HS/VS discrimination at transitions.
  - The table's zeros carry two-sided intervals, whose upper ends are 97.5% one-sided bounds. That is correct, but it should be labelled as such.
- **What the intervals estimate.**
  - Each class interval is conditional on the class count, which is valid because runs are independent fresh processes [reasoned].
  - The estimand is an outcome rate under a stop-instant distribution that is set by a wall-clock delay, scaled by *one* reference duration, on a host of varying speed.
  - My three reference durations were 1.25, 0.86 and 1.24 s minutes apart; the README's were 0.84–1.41 s. The late fraction tracked them: 2/12, 0/12, 3/12 [measured: demo].
  - So proposal §7's "reproducible only in distribution" holds only for a stationary host, which nothing records or controls.
  - **Recommendation:** record the injection's position in workload terms, such as the guest's `progress` variable read through PhyMemMode at the injection, the P-line count, or an instruction count under `-icount`.
- **Where the "seed does not reproduce the stop instant" caveat appears:**

  | Place that uses the results | Caveat present? |
  |---|---|
  | README, prototype limits and demonstration notes | Yes |
  | `proto.py` module docstring | Yes |
  | Proposal §7 | Yes ("reproducible only in distribution", with the overclaim above) |
  | `format_summary` printout and `summary.json` meta, i.e. the CLI's own outputs | **No** |
  | Other repository documents | None cites the demo numbers [computed: `git grep` outside `sq0h/gate1`]. Report 1 says only that the prototype works end to end |

- **Denominators.**
  - "other", which includes harness errors after the mode read, is inside each class's n.
  - `sdc` merges corruption and omission.
  - Both should be stated, or separated, before any rate is used.

## 6. Findings

| ID | Severity | Finding | Reproducer | Status |
|---|---|---|---|---|
| G1 | important | `gpr` class by hart mode puts unsaved guest registers at HS trap entry/exit in the hypervisor line; the old proposal §7's justification is false in those windows | `test_G1_guest_register_flip_at_hs_trap_entry_is_classed_hypervisor` (QEMU) | confirmed, not mitigated; D-05 item 2 makes it a defect |
| G1b | important | The same misattribution in `ownership.py` rule R1, whose "the guest's registers are in its save area" is false at that instant (save slot held the previous trap's value) | `test_G1b_ownership_rule_R1_calls_unsaved_guest_registers_hypervisor_state` (QEMU) | confirmed, not mitigated |
| G2 | important | "survived" compares only the DONE digest; corrupted or missing workload output is "survived" | `test_G2_lost_workload_output_line_is_classified_survived` (QEMU) | confirmed, not mitigated |
| G3 | important | "trapped" accepts the SUT's TRAP line alone, contradicting the README; a fabricated cause counted | `test_G3_classify_trusts_the_sut_trap_line_alone`, `test_G3_sut_reported_trap_that_qemu_never_raised_counts_as_trapped` (QEMU) | confirmed, not mitigated |
| G4 | latent | `-d int` interrupts (`async:1`) count as exceptions in the trap rule | `test_G4_asynchronous_interrupt_is_counted_as_an_exception` | confirmed, not mitigated |
| G5 | important | No progress check at the timeout; a host stall is a "hang" | `test_G5_fault_free_run_stalled_by_the_host_is_classified_hang` (QEMU, about 6 s) | confirmed, not mitigated (documented in README class 8) |
| G6 | medium | Reference run's round-0 model and halt-check positive control are recorded but do not gate the campaign | `test_G6_reference_with_wrong_round0_hash_is_accepted`, `test_G6_reference_whose_halt_check_says_running_is_accepted` | confirmed, not mitigated |
| G7 | medium | Single steps after the stop advance the guest's clock by milliseconds; undocumented; proposal §1 overclaims | `test_G7_single_steps_advance_guest_time_by_milliseconds` (QEMU) | confirmed, not mitigated |
| G8 | medium | M-mode firmware and HS share the D-01 line and interval; the demo's line was all M | `test_G8_firmware_and_hypervisor_injections_share_one_line` | confirmed, not mitigated; owner question |
| G9 | latent (Gate 1: important) | PhyMemMode is system-physical; under G-stage a `mem` flip misses the guest, and ownership classification could admit hypervisor-state faults to the workload line | `test_G9_phymemmode_flip_misses_guest_memory_under_g_stage` (QEMU) | confirmed, not mitigated |
| G10 | medium | Halt check's pc comparison is equal on a running hart in most checks; the verdict rests on the wfi test | `test_G10_pc_samples_are_equal_on_a_running_hart` (QEMU) | confirmed, not mitigated |
| G11 | important (once wired) | `ownership.prototype_regions()` looks up symbols the target does not define; the workload buffer is "unclassified"; the stand-in's owners interleave | `test_G11_prototype_region_map_leaves_the_workload_buffer_unclassified` (needs the cross compiler) | confirmed, not mitigated |
| G12 | overclaim | Proposal §7 and D-05's Consequences say records carry `owner`/`ownership_basis` and the injector classifies through the table; `proto.py` does neither | `test_G12_injection_record_lacks_owner_and_ownership_basis` | confirmed, not mitigated |
| G13 | latent | `ownership.py` R2 classifies CSRs by name independent of mode; through the gdbstub, `stvec`/`sscratch` at a VS stop are the guest's VS copies | `test_G13_gdbstub_stvec_at_a_vs_stop_is_the_guests_register` (QEMU) | confirmed, not mitigated (no CSR model yet) |
| N1 | doc | Independence section omits G7, SUT-authored console, address-space semantics, halt-check dependence, async entries; three "cannot hide" claims contradicted (§4) | via G3, G6, G7, G9, G10 | open |
| N2 | stats | Zero counts without bound; "reproducible only in distribution" assumes a stationary host; caveat absent from CLI outputs (§5) | none (documentation) | open |
| N3 | nit | `late` absorbs pre-injection TRAPs and records steps not taken; `other` mixes harness errors and SUT exits inside n; `n_done` ignored; post-DONE effects unobserved; multi-hart V/priv source mismatch unchecked | none | open |

The severity column uses this scale:
- **important:** misclassifies on this target.
- **latent:** misclassifies only on the Gate 1 SUT.
- **medium:** weakens a check or a stated guarantee.
- **doc / stats / nit:** documentation or reporting.

None of the 16 tests says anything about classes of defect they were not built for. Passing them later would show those cases fixed, not that the injector is correct.

## 7. Fix sketches (for the author)

- **G1, G1b.** Give `classify_register` the pc and the SUT's trap entry and exit ranges, from the build or the A1 map. Inside a save window, a register not yet saved is guest-owned. Inside a restore window, a register already restored is guest-owned. Or exclude those instants from the stop distribution, and say so.
- **G11.** Build the stand-in's map from the symbols it has: `__guest_text_start`/`_end`, `line`, `buf`, `progress`, the guest stack, the HS text and rodata, the HS stack, and the trap frame as the M2 save area. Add a test that classifies every `mem`/`text` draw as `guest`.
- **G12.** Wire `ownership.py` into `injection_run` and `summarize`, keep the mode as context, and only then change the proposal's tense.
- **G13.** Key CSR ownership on (name, V): at V=1 the gdbstub's s* names reach the VS copies. Or inject CSR faults only by the architectural vs* or h* names, and verify which state each name reaches on the QEMU version in use.
- **G2.** Compare the full workload output stream with the reference: every BUF/P/DONE line, in order, with exactly one DONE. Make `output_digest` a digest of that stream.
- **G3.** Treat the console TRAP as `sut_reported_trap`. Classify "trapped" only when the trace shows a matching exception after the injection: same cause and epc, counted per occurrence rather than by set membership. Report disagreements, as proposal §3.3 already requires.
- **G4.** Filter `async == 1` entries out of the exception rule, or report them separately.
- **G5.** At the timeout, sample progress twice: the guest's `progress` variable through PhyMemMode, or the P-line count. Classify "slow/inconclusive" when it advances. Prefer `-icount` virtual-time timeouts.
- **G6.** Make `ok` require `round0_matches` and `halt_check_after_done["halted"]`.
- **G7.** Document the perturbation. Prefer `-icount` (deterministic virtual time) or a stop at a breakpoint instead of stepping. Record the `mtime` delta of each injection.
- **G8.** Use separate M and HS lines. Ask the owner where firmware faults belong.
- **G9.** Translate guest-physical to system-physical with a harness-side walk of `hgatp`, read through PhyMemMode. Record both addresses. Do not rely on the gdbstub's virtual-mode reads of guest memory on 8.2.2.
- **G10.** Use an instruction counter (`-icount`, or `instret`/`mcycle` read twice through the gdbstub) instead of pc equality.
