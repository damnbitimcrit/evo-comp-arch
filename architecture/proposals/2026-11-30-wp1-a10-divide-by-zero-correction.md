# Proposal: correct the wording of audit A10 (RISC-V divide by zero)

- **Date:** 2026-11-30 · **Session:** wp1 (supervisor) · **Design doc:** export read; it carries no revision number, the Step 0 report says revision 63
- **Evidence tags:** [source] opened this session (citation given), [computed], [measured], [reasoned], [unverified] (recall; listed for the Prior-art session in section 11)

## 1. Status

Proposal. Owner decision pending on everything except the wording itself, which the owner approved in decision D14 [source: `architecture/decisions/D14-riscv-divide-by-zero.md`]. The audit, the Step 0 report and the measurement log belong to the lead session, so this file only proposes their edits. Nothing here changes a contract, a gate or the build plan. This proposal adds nothing to Gate 1, which stands as the owner refined it in D04. [source: `architecture/decisions/D04-gate1-refinements.md`]

## 2. Problem and the finding it comes from

Audit A10 says a RISC-V divide by zero "becomes silent data corruption". [source: audit A10, quoted in section 9] The measurement behind it is right; the conclusion drawn from it is too strong.

- **What the ISA says.** M extension, version 2.0, ratified. [source: RISC-V unprivileged manual, `src/unpriv/preface.adoc`, https://github.com/riscv/riscv-isa-manual at `main` commit `3348a11`, fetched 2026-11-30] Section "Extension for Integer Multiplication and Division", subsection "Division Operations": "The quotient of division by zero has all bits set, and the remainder of division by zero equals the dividend. Signed division overflow occurs only when the most-negative integer is divided by −1. The quotient of a signed division with overflow is equal to the dividend, and the remainder is zero." [source: same repository and commit, `src/unpriv/m-st-ext.adoc` lines 91–95]
- **The spec table** ("Semantics for division by zero and division overflow"; L is the operation width) [source: same file, lines 98–106]:

| Condition | Dividend | Divisor | DIVU[W] | REMU[W] | DIV[W] | REM[W] |
|---|---|---|---|---|---|---|
| Division by zero | x | 0 | 2^L − 1 | x | −1 | x |
| Overflow (signed only) | −2^(L−1) | −1 | n/a | n/a | −2^(L−1) | 0 |

- **It is a design choice, not an omission.** "We considered raising exceptions on integer divide by zero … only a single branch instruction needs to be added to each divide operation". [source: same file, lines 110–121]
- **Repo measurement.** `M-lead-0004`: `div 42, 0` gives −1 and `rem 42, 0` gives 42, with no trap. [source: `evidence/measurement-log/lead.jsonl` line 4] I re-ran `evidence/scripts/riscv_divzero.c` with the logged command and got the same output. [measured: this session, gcc 13.3.0, user-mode QEMU; not logged by me] The values match the table. [reasoned]
- **Why "silent data corruption" is the wrong label for the instruction.** Read as hardware corruption (state differs from what the architecture specifies), it does not apply: the result is exactly what the architecture specifies, and every correct implementation returns it. It becomes a wrong program output only if the program uses the value without checking the divisor. [reasoned; the definition is this file's, the conclusion is the owner's in D14]
- **Hardest objection, stated plainly.** The correction changes the label, not the coverage loss. A kernel bug that x86 hands to the supervisor as `#DE` gives the supervisor nothing on RISC-V, and if the value is consumed the wrong output is committed with no event. The silent-corruption proposal defines its O3 class by outcome ("wrong output committed"), and by that definition a consumed-unchecked result is O3. [source: `2026-11-30-wp1-silent-corruption-detection.md` section 3.1] So the audit's operational point (detection coverage is ISA-dependent, and this case needs a non-trap detector) stands; only the claim that the divide itself corrupts data is withdrawn. A reader could fairly call this a wording change only. [reasoned]

## 3. Proposal

**3.1 Wording.** Wherever the project describes this case, use: "architecturally defined result, no trap; a hazard only if the application consumes it unchecked". Do not call it a fault, and do not call it silent data corruption.

**3.2 Per-ISA event table.** Audit A10 already proposes "a fault-class table … stating which classes trap on each supported ISA". This proposal gives it a row format. Key: (`event`, `isa`), unique. Fields: `event` (identifier from a closed list, e.g. `int-div-zero`, `int-div-overflow`, `fp-div-zero`); `isa` (base plus the extensions the row depends on); `outcome` (exactly one of `trap` | `defined-result` | `flag-only`); `result` (the architectural value written, required unless `outcome` = `trap`); `cause_or_flag` (trap cause, required for `trap`; flag name, required for `flag-only`); `maskable` (yes | no: whether software can change `outcome` on that ISA); `citation` (specification, version, section). A pair with no row is "not known" and must be treated as not trapping. An `outcome` other than `trap` means the supervisor's trap path never sees the event. Initial rows:

| Event | ISA | Outcome | Result | Tag |
|---|---|---|---|---|
| Integer divide by zero | RV64 with M | defined-result | Quotient all bits set, remainder = dividend | [source: spec above] [measured: `M-lead-0004`] |
| Signed divide overflow | RV64 with M | defined-result | Quotient = dividend, remainder 0 | [source: spec above] |
| Floating-point divide by zero | RV64 with F/D | flag-only | DZ flag set in `fflags`; no trap | [source: `src/unpriv/f-st-ext.adoc` lines 119–135, same commit: "The base RISC-V ISA does not support generating a trap on the setting of a floating-point exception flag"] [measured: section 4] |
| Integer divide by zero | x86-64 | trap | `#DE`; Linux delivers SIGFPE | [source: Linux v6.12 `arch/x86/kernel/traps.c` line 237, `exc_divide_error`] [measured: section 4] |
| Signed divide overflow | x86-64 | trap | `#DE` | [unverified] |
| Floating-point divide by zero | x86-64 | flag-only, `maskable` = yes | Flag set; trap only if unmasked | [unverified] |

**3.3 Classification.** In the terms of the silent-corruption proposal (O1 trapping, O2 detected-by-check, O3 silent), a consumed-unchecked defined result is not a hardware fault at all. It is a deterministic software defect that every replica shares, so re-run-and-compare returns equal digests and a digest scrub sees a legitimate write. Only a check that knows the intended result can catch it: a divisor check in the code, or a workload output verifier. Undetected, it lands in that proposal's O3 by outcome, with a software cause. [reasoned; source: `2026-11-30-wp1-silent-corruption-detection.md` sections 3.1, 3.2 and 3.7 ("any fault all replicas share remain O3")]

**3.4 Invariant proposed for the architecture.** No recovery path may assume that an arithmetic event traps. Whether it does is read from the table in 3.2 for the ISA in use. [reasoned]

## 4. What the toolchain and Linux do (checked this session)

Division by zero is undefined behaviour in C, so the compiler owes the program nothing. [unverified: C standard clause not opened] What GCC 13.3.0 for `riscv64-linux-gnu` actually emits [measured: this session, compiled and run under user-mode QEMU 8.2.2; not yet in the measurement log]:

| C source | Flags | Emitted | Run with divisor 0 |
|---|---|---|---|
| `a / b`, `a % b` (`long`), `a / b` (`int`) | `-O0` and `-O2` | Bare `div`, `rem`, `divw`. No divisor check | −1, 42, −1; exit 0, no signal |
| `a / 0` (constant) | `-O2` | `ebreak` only, with a `-Wdiv-by-zero` warning | not run |
| `a / 0` (constant) | `-O0` | `li a4,0` then `div` | not run |
| `a / b` | `-O2 -fsanitize=integer-divide-by-zero -fsanitize-undefined-trap-on-error` | `beq a1,zero` to an `ebreak`, then `div` | SIGTRAP (exit 133) |
| `a / b` (`double`) | `-O0` and `-O2` | Bare `fdiv.d` | `inf`, `FE_DIVBYZERO` set, no signal (at `-O2` only when the divide is kept between the flag clear and the flag test, e.g. in a `noinline` function; GCC otherwise moved it past the test) |
| Same integer source on the x86-64 host, native gcc | `-O2` | not inspected | SIGFPE (exit 136) |

- So on RISC-V the check is software's job, and the compiler adds one only when asked. The sanitizer row is the "single branch" the spec's note describes (GCC places it before the divide; the note allows after). [reasoned] A reviewer re-compiled and re-ran every row on 2026-11-30 with the same tool versions and got the same results. [measured; not logged]
- Linux v6.12 `arch/riscv/kernel/traps.c` contains no divide handler (no match for "div"); the x86 file has `exc_divide_error`. [source: both files fetched from `torvalds/linux` tag `v6.12`, 2026-11-30] The privileged manual's machine-level chapter mentions division only for the `misa` M bit. [source: `src/priv/machine.adoc`, same manual commit; searched by text, exception-code table not read row by row]
- RISC-V Linux `BUG()` is an `ebreak`: `__BUG_INSN_32` is `0x00100073 /* ebreak */`. [source: Linux v6.12 `arch/riscv/include/asm/bug.h` lines 19–20, fetched 2026-11-30] So a kernel divisor check that calls `BUG()` raises a breakpoint exception, not an illegal-instruction one.
- "Kernel code checks its divisors" is common knowledge that I did not verify in kernel source. [unverified]

## 5. Consequences for work package 1

- **Unchanged:** phase 04's `de` trigger has no trap-based RISC-V counterpart. The doc's port list (`pf`, `ud`, `extable`, `danger`) stands. [source: doc, First work package; audit A10]
- **Changed reason:** `de` is absent because the event is a defined result, not because a fault went silent.
- **Suite addition, proposed only:** if a divide case is added, it belongs under detection of wrong outputs, as a "consumed-unchecked defined result" case, not under trap cases. Its expected outcome on the trap path is "no event". Counting it as a trap-recovery failure would be a category error. [reasoned]

## 6. What work package 1 builds as a switchable prototype

Switch: `suite.divzero_case`, one of three values, fixed when the crash module is built and reported by the module at load so every run record carries it. With `off` the module contains no divide code and its trigger list is the doc's.

| Value | Behaviour |
|---|---|
| `off` (default) | The doc's suite: `pf`, `ud`, `extable`, `danger`. No divide case |
| `consumed-unchecked` | Adds trigger `dz`, invoked the same way as the other four. It computes `q = a / z` and `r = a % z` with `a` = 42 and `z` a zero the compiler cannot fold, writes the result record below, and returns. `q` and `r` are never used as an address, index or length, so the case stays contained |
| `checked` | Same code, preceded by `if (z == 0) BUG();`. Shows the software-check route. `BUG()` is a breakpoint exception (section 4), and breakpoints are not in the doc's list of exceptions the hypervisor takes itself [source: doc, Recovery hypervisor → Traps], so with the doc's delegation the guest kernel handles it and the supervisor sees nothing. [reasoned; to be confirmed by test 5] |

Result record written by `dz`, read by the verifier (fixed layout, little-endian, 40 bytes): `magic` u32 = `0x445A3030`; `mode` u32 (1 = consumed-unchecked, 2 = checked); `dividend` i64; `divisor` i64; `quotient` i64; `remainder` i64. Invariant the verifier checks on RV64 with M: `divisor` = 0 implies `quotient` = −1 and `remainder` = `dividend`. In mode 2 no record is written when `divisor` = 0. How the record leaves the guest (kernel log line, file) is a prototype choice for exp-framework, not part of the proposal.

Out of wp1 scope:
- **formal:** the event table (3.2) and the invariant (3.4) in `architecture/spec`, if adopted.
- **exp-framework:** the output verifier that must catch `dz`, the suite definition, and logging the section 4 measurements.
- **ref-impl:** nothing; `implementation/eca` has no divide path in this proposal.
- **recursive-evolution:** none.
- **lead:** the audit, Step 0 report and measurement-log edits in section 9.

Prototype shortcut: all measurements are under QEMU user-mode emulation. The semantics come from the ISA, so they should hold on hardware; that is [reasoned], not measured.

## 7. How it would be tested, and what would falsify it

1. `dz` with `consumed-unchecked`: the supervisor logs no trap; the guest keeps running; the result buffer holds all-bits-set. A trap here falsifies the table row.
2. Any RISC-V implementation claiming M that traps, or returns another value, on divide by zero falsifies the "should hold on hardware" claim. It would be a non-conforming implementation. [reasoned]
3. Re-run-and-compare on a `dz` epoch must give equal digests. Unequal digests falsify 3.3.
4. A workload verifier with a fault-free reference must flag the `dz` output. If it does not, the suite case has no detector and should be reported as uncovered.
5. `dz` with `checked`: the guest reports a kernel BUG; the supervisor's trap log shows whether it saw anything. Either result is recorded; neither is a Gate 1 criterion.

## 8. Costs, risks, interactions, limits

- **Cost.** The wording edits are free. The `dz` trigger is a few lines. A divisor check costs one branch per divide; the spec expects "little runtime overhead" [source: `m-st-ext.adoc` lines 116–120], and that is not measured here: to be measured before anyone relies on it. [unverified as a number]
- **Risk.** A divide case in the suite could be misread as a Gate 1 requirement. It is not one unless the owner adds it.
- **Other wp1 proposals.**

| Proposal | Interaction |
|---|---|
| Authorization framework | None: no trap, so no event and no request |
| ISA-independent repair language | No fault context exists, so the language never sees the case. The same source-level event is repairable on x86 and invisible on RISC-V |
| Silent-corruption detection | Classifies the case (3.3): outside re-run and scrub, inside output verifiers |
| Uncertainty framework | A divisor interval containing zero gives `unknown` there, which makes the hazard visible to a consumer |
| Transactional framework | Abort and re-run reproduces the same value; no repair |
| Test/production enforcement parity | A sanitizer divisor check is a build flag, so it can differ between test and production builds. Parity would ask for the same check, or none, in both [reasoned] |

- **Candidate limits-register entries.**

| Category | What it rules out | What it rests on |
|---|---|---|
| ISA semantics | A trap-based detector for integer divide by zero or signed overflow on RISC-V | M extension 2.0, cited above |
| ISA semantics | A trap on floating-point divide by zero in the base RISC-V ISA | F extension text, cited above |
| Detection (shared by all replicas) | Catching a consumed-unchecked defined result by redundancy alone | Every correct replica computes the same value [reasoned] |

## 9. Edits proposed

**Audit, summary table, row A10.** Current: "RISC-V divide-by-zero doesn't trap, so phase 04's `#DE` class becomes silent data corruption on RISC-V. Fault classes are ISA-dependent."
Replace with: "RISC-V integer divide-by-zero gives an architecturally defined result with no trap, so phase 04's `#DE` class has no trap on RISC-V. It is a hazard only if the application consumes the result unchecked. Which events trap is ISA-dependent."

**Audit, A10, Evidence.** Current: "This is the M extension's defined behaviour; the spec table is to be cited by the Prior-art session."
Replace with: "This is the M extension's defined behaviour (version 2.0, ratified; 'Division Operations', table 'Semantics for division by zero and division overflow', `src/unpriv/m-st-ext.adoc` in riscv/riscv-isa-manual)."

**Audit, A10, second consequence.** Current: "**A fault class becomes silent.** What x86 reports as `#DE` becomes silent data corruption on RISC-V. Detection coverage depends on the ISA, so the architecture can't assume a fault class traps."
Replace with: "**A trap class disappears.** What x86 reports as `#DE` is, on RISC-V, an architecturally defined result with no trap; a hazard only if the application consumes it unchecked. Which events trap depends on the ISA, so the architecture can't assume an arithmetic event traps."

**Audit, A10, proposed doc edit.** Current: "`de` is dropped because RISC-V integer division by zero doesn't trap. Divide faults on RISC-V fall under silent-data-corruption detection (C4)."
Replace with: "`de` is dropped because RISC-V integer division by zero gives an architecturally defined result and doesn't trap. A divide result consumed unchecked is a software defect, caught only by a divisor check or an output verifier."

**Measurement log, `M-lead-0004`, notes.** Current: "x86 #DE has no RISC-V counterpart: a divide-by-zero becomes silent data, not a fault."
Proposed: a new entry that supersedes the note, not a rewrite: "x86 #DE has no RISC-V counterpart: divide-by-zero gives an architecturally defined result with no trap; a hazard only if the application consumes it unchecked. Spec cited."

**Step 0 report, plan item 5, and archived WP1 brief, item 5.** The WP1 brief and its source are kept in the project's private repository. Current: "Phase 04's `de` has no RISC-V counterpart: divide-by-zero doesn't trap there" (the archived WP1 brief says the same). Neither says "silent data corruption", so both are accurate as written. Optional addition after "trap there": "(architecturally defined result; a hazard only if the application consumes it unchecked)".

**Design doc, First work package.** Current: "Port phase 04's crash module (its pf, ud, extable and danger triggers) to RISC-V so the same fault suite runs."
Proposed replacement: "Port phase 04's crash module (its pf, ud, extable and danger triggers) to RISC-V so the same fault suite runs. Its de trigger is not ported: RISC-V integer division by zero gives an architecturally defined result and does not trap."

**Design doc, Recovery hypervisor → Traps.** Current: "Phase 04 intercepts kernel null-pointer page faults, divide errors and invalid opcodes on AMD SVM." No change to this sentence. Proposed addition after the paragraph: "Which events trap depends on the ISA. RISC-V raises no exception for integer divide by zero, and the base ISA raises none for floating-point exception flags."

## 10. Open questions for the owner

1. **Add the `dz` case to the suite?** Recommendation: yes, as a detection-coverage case outside Gate 1's pass criteria, default off.
2. **Adopt the event table (3.2) as the form of A10's fault-class table?** Recommendation: yes; formal owns it.
3. **Apply the two optional edits to the Step 0 report and prompt 06?** Recommendation: yes, for consistency; they are not errors.
4. **Supersede the `M-lead-0004` note with a new log entry?** Recommendation: yes, and log the section 4 measurements at the same time.

## 11. For the Prior-art session

- x86-64 `#DE` on signed divide overflow, and default masking of floating-point divide by zero. [unverified]
- The C standard clause making integer division by zero undefined. [unverified]
- Linux kernel practice for divisor checks. [unverified]
- Chapter and section numbers of the M and F text in a dated ratified PDF release; this file cites the source files at a commit instead. [unverified]
- Phase 04's `de` trigger location (`guest/crash_mod/surgeon_crash.c:190`) is taken from the audit, not re-opened. [unverified by me]
