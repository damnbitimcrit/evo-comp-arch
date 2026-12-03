# Proposal: the Gate 1 harness and its interface with work package 1

- **From:** exp-framework (`ws/exp-framework`)
- **To:** wp1 (owner of `implementation/supervisor/`); copy to formal (Gate 1 text) and the lead
- **Status:** proposal. Nothing here changes Gate 1 or wp1's plan; it asks wp1 for six things (section 4) and offers what the harness will do.
- **Built against:** wp1's latest work in progress, `claude/amazing-rubin-rv7jrl` @ `e06fbef` (supervisor core, `sq0_pp.h`, guest crash module, `suite/`); the decision register on `ws/wp1` @ `6acc3d8`; formal's Gate 1 text, `ws/formal` @ `4964e9e`, `architecture/proposals/2026-11-30-formal-gate1-text.md` §3; owner decisions D04, D19, D25–D27.

## 1. What the harness must guarantee

| Requirement | Source | How the harness meets it |
|---|---|---|
| Faults injected independently of the hypervisor under test, including faults that never trap | D04(c), audit H3 | The injector drives QEMU's gdbstub. QEMU stops all harts, so the hypervisor runs no code during an injection and cannot observe it as an event |
| "Survives" = continuous uptime, unchanged `boot_id`, and workload output equal to a fault-free run | D04(d), formal §3.2 | The survival checker owns the serial console. It never reads the supervisor's own log for these fields |
| The system under test does not judge itself | audit A1, principle 12, formal §3.4 | Every gate field is written by the harness. The supervisor's records are kept only as corroboration (section 3.4) |
| Containment reported separately from recovery; detection of non-trapping faults reported, not gated | D25, D27 | Two report lines and one detection line, each with a Clopper–Pearson interval |
| Sample sizes justified; intervals, not percentages; valid under the stopping rule | D26, D34 | The run plan fixes n(c) per case before the first run and is committed by hash. No early stopping until formal's adaptive-validity study supplies a method |
| Result valid only at the shipped configuration | D19 | Each run records `policy_hash` and `build_hash`; the harness links wp1's patch-policy library itself (section 4, A2) |

## 2. Components

All of these live in `implementation/harness/sq0h/gate1/`. None imports wp1 code: the harness launches QEMU itself, speaks the GDB remote protocol itself, and parses the console itself.

1. **Launcher.**
   - Starts QEMU from a system-under-test (SUT) description: machine, CPU, memory, hart count, images and their SHA-256.
   - Adds `-gdb unix:<sock>,server=on,wait=off` and owns the serial console through a socket.
   - Optionally adds `-d int,guest_errors -D <file>` for an independent trap trace (section 3.3).
2. **Injector.** A minimal GDB remote-serial-protocol client in pure Python. Per injection it:
   - stops the machine at a seeded random delay;
   - reads the hart's privilege level. On QEMU 8.2.2, the gdbstub's `priv` register (regnum 65) carries only the privilege level, not V. The virtualization bit comes from the monitor (`info registers` over qRcmd) `[measured: sq0h/gate1/README.md]`;
   - flips one bit, either in a general register or in guest-physical memory (`maintenance packet Qqemu.PhyMemMode:1`);
   - records the address, bit, old and new value and the stop pc;
   - continues.

   Fault models (each is a fixed choice in the run plan):

   | Model | Target | Expected to trap? |
   |---|---|---|
   | `reg-flip-vs` | a GPR while the hart is in VS mode (guest kernel) | sometimes |
   | `reg-flip-vu` | a GPR while in VU mode (guest user, the workload) | sometimes |
   | `mem-flip-data` | a bit in the workload's data pages (guest-physical) | rarely: the silent-data-corruption campaign N |
   | `mem-flip-ktext` | a bit in guest kernel text | often (illegal instruction) |
   | `trap-induce` | a base-address register set to a near-null value in VS mode | yes: the transient-trap campaign for ROLLBACK |

   Faults on the hypervisor's own state (stops in HS mode) are recorded and excluded from Gate 1 (audit C16; owner question Q1).
3. **Survival checker.** Over the console, it:
   - reads `boot_id` and `/proc/uptime` before the fault;
   - starts the workload;
   - after the fault, reads `boot_id` and `/proc/uptime` again, checks that the shell answers, and collects the workload's digest.

   `uptime_continuous` means uptime advanced by at least the guest-visible elapsed time minus a stated tolerance, with no reboot banner on the console.
4. **Workload.** `sq0h-wl` is a static riscv64 program, source in the harness. It:
   - runs a deterministic compute over a fixed input (iterated SHA-256 over a buffer plus an integer matrix product, for a configurable time);
   - prints progress counters and a final SHA-256 digest.

   The reference digest comes from a fault-free run on the same build. It is delivered over the console (base64), so wp1's rootfs needs no change; section 4 (A5) offers a faster alternative.
5. **Recorder.** One v1 measurement-log record per run, carrying formal's §3.4 fields in its `gate` block:

   ```text
   gate, part, case_id, trigger, hint, injection, fault_model, expected_verdict, verdict, tier2,
   tier2_model_hash, uptime_continuous, boot_id_before, boot_id_after, workload, output_digest,
   reference_digest, halted_cleanly, rollback_taken, refaulted, policy_hash, build_hash,
   extra_checks, preregistration_hash, run_index, command
   ```

   It adds the injection record (target, bit, values, pc, privilege) and the trap trace's summary.
6. **Reporter.** For each part (1a, 1b) it writes three lines:
   - recovery: successes and runs over the cases expected to recover;
   - containment: successes and runs over the cases expected to HALT;
   - `detection_N`: detected and n_N.

   Each line carries a two-sided 95% Clopper–Pearson interval. Each case also gets the upper confidence bound its severity class requires (D26). Recovery and containment are never summed (D27).

   Beside those lines, every report carries a **coverage table** (D-exp-framework-05, amendment 1). Its entries are:
   - each owner class (guest, hypervisor, firmware, shared, unclassified), with its injection count, outcome counts and the interval of its share;
   - every exclusion, with its reason and count;
   - the share of all injections the Gate 1 recovery claim does not cover, with its interval.

   Shared, unclassified and excluded injections stay visible as coverage gaps. They are never dropped and never folded into the recovery lines. Implementation: `sq0h/gate1/ownership.py`, `coverage_report`.

## 3. What each field rests on

### 3.1 Fields the harness observes directly

`boot_id_before`, `boot_id_after`, `uptime_continuous`, `output_digest`, `reference_digest`, `halted_cleanly` and the injection record.

`halted_cleanly`, when HALT is expected, means three things:
- the console shows the HALT dump;
- the harts stop retiring guest instructions, checked by two gdbstub samples of the pc, separated in time;
- no workload output appears after the fault.

### 3.2 Fields the harness checks against the build

`policy_hash` and `build_hash`: the SHA-256 of the images the launcher booted, and of the policy table bytes. The policy bytes are read back from guest-physical memory through the gdbstub, so the hash is of what is loaded, not of what a file says.

### 3.3 Fields that need the SUT's cooperation, and how they are corroborated

`verdict`, `rollback_taken` and `refaulted` describe what the supervisor did. The harness corroborates each one independently:

| Field | External evidence |
|---|---|
| `verdict = PATCH` | The faulting instruction's bytes changed, read through PhyMemMode |
| `verdict = ROLLBACK` | The workload's progress counter went back, and guest memory pages hashed before the fault match afterwards |
| `verdict = HALT` | Section 3.1 |
| `verdict = PASS` | The guest kernel handled it: an oops, or the extable fix-up, is visible on the console |
| trap occurred | QEMU's `-d int` trace shows an exception after the injection's pc. This trace is QEMU's, not Xvisor's |

Where the supervisor's record and the external evidence disagree, the run counts as a failure, and the disagreement is reported.

### 3.4 What independence does not cover

The injector and the SUT share QEMU (prototype limit). A QEMU defect that affects both the injection and the hypervisor's view of it would not be caught. The harness also cannot see faults that QEMU's own device models introduce.

## 4. What the harness needs from wp1

| # | Ask | Why | Proposed form |
|---|---|---|---|
| A1 | A machine-readable SUT description per Gate 1 build, **with a memory-ownership map** (D-exp-framework-05) | Launcher; `build_hash`; classifying memory faults by owner | `implementation/supervisor/sut.json`: QEMU binary version, `-M`/`-cpu`/`-m`/`-smp`/firmware, image paths and SHA-256, the commit they were built from, the console prompt strings. **Plus machine-physical regions with owners:** guest RAM; directly mapped guest regions (`mem0`, `nor_flash0`, `videomem`, `shmem`); Xvisor text, data and stacks; per-vCPU saved-register areas; G-stage page tables; device-emulation state. Each shared region carries a justification |
| A2 | The patch-policy library as the single checker: `sq0_pp_check()` in `core/patch_policy.c`, policy table from `policy_v0.txt` | D19 / enforcement parity: the checker tested is the checker shipped | The harness compiles `patch_policy.c` from wp1's commit into a shared object and runs conformance tests against it through `sq0_pp.h` (section 5). `policy_hash` = SHA-256 of the binary policy table as loaded. Please confirm that definition and where the table sits in guest-physical memory (or a console command that prints its hash) |
| A3 | The oracle Tier 2 for part 1a | "Patches supplied by the test harness" (formal §2.2) | The harness writes the oracle table (reference patches per site) and loads it with `sq0 oracle add`. Please document that command's grammar as a stable interface |
| A4 | The supervisor's binary record stream (`sq0 log bin`), format documented | Corroboration only (3.3) | A versioned format note in `core/README.md` |
| A5 | Optional: a rootfs that already holds `sq0h-wl` | Faster than console upload | `mkrootfs.sh` copies `implementation/harness/sq0h/gate1/guest/sq0h-wl` if present; its SHA-256 goes in `sut.json` |
| A6 | The case list with expected verdicts, fixed before Gate 1 runs | Preregistration (formal §3.3) | `suite/cases.json` at a named commit. The harness commits the run plan's hash, covering cases, n(c), fault models and seeds, before the first run |

## 5. Patch-policy conformance (audit A3)

These tests exercise `sq0_pp_check` exactly as shipped. Requests are built by the harness's own RISC-V encoder, which shares no code with wp1's `rv_decode.c`. The tests:

- **Allowlist only.** Every accepted request is a replacement listed in the policy table, of the same length, that decodes as a no-op under the harness's own decoder.
- **Rejections with the documented reason codes:**
  - truncated, wrong type, wrong version or wrong length;
  - ISA other than RV64;
  - target not RAM;
  - fault bytes that are not exactly one 2- or 4-byte instruction;
  - `patch_len ≠ fault_len`;
  - a fault not on the list;
  - a listed fault with the wrong replacement.
- **Fuzzing.** Seeded random and mutated requests (bit flips, length edits). No accept may occur outside the table's rows as the header specifies them.
- **Parity.** wp1 links the same object into the hypervisor and into `sq0-verify` (`core/verify/sq0_verify.c`). The harness records that object's SHA-256 next to the result.

## 6. Owner questions (decided 2026-11-30)

| # | Question | Decision |
|---|---|---|
| Q1 | Are faults in the hypervisor's own state (harts stopped in HS mode) in Gate 1's scope? | **D-exp-framework-01:** excluded from Gate 1's recovery criterion, and kept as a separate resilience investigation with its own report line and interval |
| Q2 | Is QEMU-gdbstub injection independent enough for Gate 1, given the shared QEMU (3.4)? | **D-exp-framework-02:** accepted, provided every report documents the shared-emulator dependency and the limits of independence. Per D-ref-impl-01, independence is derived per fault model, never declared |

## 7. Status of the harness side (2026-11-30)

- **Built:** the statistics the reporter needs (`sq0h/stats.py`: Clopper–Pearson, zero-failure sample sizes) and the v1 record format with a `gate` block.
- **Prototype, working end to end (2026-12-02):** the GDB-protocol injector (`sq0h/gate1/rsp.py`, `proto.py`) on QEMU 8.2.2 `virt` with `h=true`, against a bare-metal HS-mode stand-in that runs a VS-mode workload.
  - It covers the `gpr`, `mem` and `text` fault models, mode classification per D-exp-framework-01, and outcome classification.
  - `Qqemu.PhyMemMode` works `[measured]`.
  - The demo is a smoke test, not an estimate (sq0h/gate1/README.md).
  - The seed does not reproduce the stop instant (the delay is wall-clock), so runs are reproducible only in distribution.
  - A full Gate 1 run needs wp1's Xvisor and guest images (A1).
- **Classification by ownership (owner decision D-exp-framework-05, 2026-12-02).** Every injected fault is classified by who owns the architectural state it affects, never by the privilege mode at injection time. The rules and their justifications are in `implementation/harness/sq0h/gate1/ownership.py`:
  - **Guest-owned, Gate 1 recovery line, even while the hypervisor accesses it:**
    - the live GPRs and pc in VS or VU mode;
    - the VS-level CSRs (`vs*`), in any mode;
    - guest RAM and directly mapped guest devices, virtio rings included;
    - the per-vCPU save areas holding the guest's registers inside hypervisor memory.
  - **Hypervisor-owned, resilience line:**
    - the live GPRs and pc in HS mode;
    - the HS-level CSRs;
    - hypervisor text, data, stacks, page tables and device-emulation state.
  - **Firmware-owned, its own line:** M-mode CSRs, PMP and OpenSBI memory.
  - **Shared, classified and justified one by one:**
    - `hgatp` and `htimedelta`: written only by the hypervisor but guest-visible, reported on the hypervisor line and marked guest-visible;
    - `priv`/`virt`: reported on the hypervisor line;
    - a shared memory region must carry its own basis and report line.
  - Memory outside the system under test's supplied map is `unclassified` and excluded, never guessed.
  - Each record carries `owner`, `ownership_basis` and the mode at the stop, the last as context only.
