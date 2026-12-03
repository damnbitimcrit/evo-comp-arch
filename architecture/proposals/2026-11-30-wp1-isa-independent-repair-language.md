# Proposal: an ISA-independent repair language for Tier 2

- **Date:** 2026-11-30 · **Session:** wp1 · **Design doc:** revision 63 (number taken from the Step 0 report; the Markdown export carries none)
- **Status:** Proposal. Owner decision pending. Nothing here is adopted. No contract, gate or build-plan item changes; Gate 1 stands as the owner refined it in D04, and this proposal adds nothing to it.
- **Evidence tags:** [source] opened this session, [measured] run this session, [computed], [reasoned], [unverified] recall, listed in section 11 for the Prior-art session.

## 1. Problem and the finding it comes from

- The doc makes Tier 2 the author of machine code: "New machine code comes from Tier 2 alone", and PATCH means "Replace the faulting bytes" [source: doc, Supervisor NPU → Bounded authority; Recovery hypervisor → action menu].
- Audit A5: phase 04's 600 scenarios carry x86-64 machine code in `fault_hex`, `ref_patch_hex` and `stub_hex`, and no fine-tuned weights are in the repo, so a RISC-V Tier 2 needs a new dataset and a training run [source: audit A5; I did not re-open llm.asm, so this rests on the audit's reading].
- Audit C1: a learned policy that writes bytes authors the mechanism, against principle 8 ("The mechanisms that act and check stay exact and deterministic"); C1 proposes PATCH templates [source: audit C1; doc, Design principles 8].
- If Tier 2's output stays machine code, every new ISA repeats A5's cost and needs its own free-form byte checker [reasoned]. That sits badly with "the architecture stays ISA-agnostic" [source: doc, open decision 1].

This proposal works C1's template idea out to an implementable interface: a typed repair record, per-op semantics on architectural state, backend proof obligations, and an ISA-neutral fault context.

## 2. Proposal

### 2.1 Shape

```
fault context (ISA-neutral record) -> proposer (Tier 2 model | oracle | rules) -> repair record
  -> verifier (one allowlist, checks the op against context and owner policy)
  -> backend (per ISA, deterministic: op -> state edit and/or bytes, or NOT_LOWERABLE)
  -> round-trip check (independent decode of the emitted bytes) -> apply -> log
```

The proposer never sees a register number or an opcode and never emits bytes. Everything from the verifier onward is mechanism [reasoned].

### 2.2 Operand vocabulary (abstract names only)

| Name | Meaning | Resolved by |
|---|---|---|
| `FAULT` | The instruction at the trap PC; address `a`, length `n` | Trap state plus the ISA decoder |
| `FAULT.DEST[k]` | k-th register the faulting instruction would have written | ISA decoder |
| `RET0` | ABI integer return-value register | ABI table |
| `STUB(id)` | Recovery point the code's author declared for the region containing `a` | Owner/author metadata, loaded at boot |
| `RETPATH` | Declared return-with-error path covering `a` | Same metadata; never inferred by unwinding |
| `const` | Signed 64-bit integer, restricted to an owner list (v0 proposal: `{0}`) | Verifier |

Protected roles (`SP`, `TP`, `GP`, `RA`, `ZERO`, `FP`) can never be a destination. This generalizes audit A3's `rd ∉ {sp, gp, tp, ra}` [source: audit A3].

### 2.3 Op set v0 and semantics

State is `(pc, R[], M, P)`: program counter, integer registers, memory, and everything else (privileged state; flags on ISAs that have them). `T` is the guest text as executed; writes to it go through the reversible overlay of audit G1 if that is adopted, and are the doc's direct write otherwise [source: audit G1, itself a proposal]. `mode` is `ONCE` (the hypervisor applies the effect to this trap's saved state and resumes at the new `pc`; no guest memory is written) or `PERSIST` (the hypervisor writes the lowered bytes to `T[a, a+n)`, edits no register, and resumes at `a`, so the first and every later execution run the same bytes; this is what the raw-bytes path does). Ops without a `mode` column entry carry `mode = NONE`. Anything not listed is unchanged; that frame condition is part of the semantics [reasoned].

| Op | Menu action | Effect | Preconditions beyond the safety gates |
|---|---|---|---|
| `PASS` | PASS | Re-inject the fault into the guest | none |
| `ROLLBACK` | ROLLBACK | Restore the last checkpoint and re-run | a checkpoint exists |
| `RESTART(partition)` | RESTART | Restart the faulting partition | partition is restartable |
| `JMP_RECOVERY(STUB(id))` | JMP | `pc := addr(STUB(id))`; ONCE only | stub declared for the region containing `a` |
| `RETURN_ERROR(e)` | JMP | `R[RET0] := -e; pc := addr(RETPATH)`; ONCE only | `RETPATH` declared and declares that it takes an error in `RET0`; `e` on the owner list |
| `SKIP_INSN(FAULT, mode)` | PATCH | `pc := a+n` | instruction class has no effect the gate forbids skipping; region patch-tolerant |
| `SET_REG(FAULT.DEST[k], const, mode)` | PATCH | `R[d] := const; pc := a+n` | `d` not protected; `FAULT` has exactly one destination, or one `SET_REG` per destination; region patch-tolerant |
| `INVERT_BRANCH(site)` | PATCH | PERSIST only: the branch at `site` keeps target and length, condition negated | `site` decodes as a conditional branch and is a declared guard site; disabled in v0 (section 9) |
| `HALT` | HALT | Freeze for a dump | none |

The menu and its risk order are unchanged: each op maps onto one of the doc's six actions [source: doc, action menu]. Three departures from the doc, each an owner decision (Q2, Q3, Q8): `RETURN_ERROR` stretches JMP ("Jump to a recovery stub the code's author provided") to also set one register; `INVERT_BRANCH`, which the doc's PATCH row lists ("an inverted branch"), is disabled in v0; and `ONCE` is new relative to the doc: it performs a PATCH-class repair without writing guest text, which sidesteps audit A9's permanent-write problem for one-off faults at the cost of trapping again next time [reasoned; audit A9 for the problem].

### 2.4 Record layouts (self-describing, per the doc's "type, version and length" rule)

Fault context `FC` v0, built by the hypervisor from state it reads itself. It is the proposer-facing projection of the doc's fault-context register block ("Cause, faulting address, instruction bytes, lock and interrupt state"), not a replacement for it: the hypervisor, verifier and backend keep the full block. Giving Tier 2 less than "the full fault context" departs from the doc (edit 1, Q4).

| Field | Type | Notes |
|---|---|---|
| `type, version, length` | u16, u16, u32 | unknown safe-to-ignore fields are skipped |
| `context_id` | 32 bytes | `H(FC with this field zeroed ‖ hart id ‖ trap PC ‖ the n instruction bytes ‖ checkpoint epoch ‖ fault sequence number)`; `H` is a collision-resistant hash fixed by the record version, the sequence number is per boot and never reused. The hypervisor keeps the live value; the transport echoes it and a learned proposer never receives it as input |
| `fault_class` | enum | `ACCESS_UNMAPPED_{READ,WRITE,EXEC}`, `ACCESS_DENIED`, `ILLEGAL_INSN`, `MACHINE_CHECK`, `OTHER` |
| `addr_class` | enum | `NULL_PAGE`, `GUEST_KERNEL`, `GUEST_USER`, `NONCANONICAL`, `UNKNOWN` |
| `domain` | enum | guest kernel, guest user, partition id |
| `insn_class` | enum | `LOAD`, `STORE`, `ARITH`, `BRANCH`, `CALL`, `RET`, `SYSTEM`, `ATOMIC`, `UNKNOWN` |
| `insn_len`, `dest_count`, `dest_roles[]` | u8, u8, enum[] | role = general, `RET0`, argument, or a protected role |
| `hazard` | 5 tri-state | lock held, interrupt context, side effect, stack valid, view complete; `UNKNOWN` counts as unsafe (audit A1) |
| `region` | flags | patch-tolerant mark; `STUB` ids available; `RETPATH` available |
| `history` | u16, u16 | times this PC faulted; rollbacks already tried |

No free text, no symbol names, no raw instruction bytes in v0 [the reason concerns an unresolved upstream issue; details are kept in the project's private repository]. Repair record `RR` v0, fixed layout, little-endian:

| Field | Type | Notes |
|---|---|---|
| `type, version, length` | u16, u16, u32 | `length` must equal 48 + 16·`argc` [computed: 8 + 32 + 4 + 4] |
| `context_id` | 32 bytes | must equal the live fault's |
| `proposer_id` | u32 | model generation, oracle or rule set; logged |
| `op, mode, argc, reserved` | u8 ×4 | `mode` ∈ {`NONE`, `ONCE`, `PERSIST`}; `reserved` = 0 |
| `args[argc]` | {`kind` u8, 7 pad bytes = 0, `value` i64} | `kind` ∈ {`DEST_INDEX`, `CONST`, `ERRNO`, `STUB_ID`, `PARTITION`, `SITE`}; arity and kinds per op as in 2.3 |

Every `RR` field is must-understand: an unknown op, mode or kind, a non-zero pad, a wrong arity or a length mismatch rejects the record, and rejection means the next safer menu action. A mismatched `context_id` is rejected, which closes replay and stale-decision races [reasoned].

### 2.5 Verifier and backend obligations

The verifier is one artifact used live and in evaluation (audit A3's rule): op on the owner allowlist for this region, operands well-typed, preconditions of 2.3 hold against `FC`, hazard gate passes [source: audit A3]. It never parses machine code.

Each backend is a pure function, called only after the verifier accepts:

```
lower(op, mode, args, D) -> Edit | NOT_LOWERABLE(reason)
D    = { a, n, bytes[n], insn_class, dests[] (ISA register ids), abi roles }   // from the trusted ISA decoder
Edit = { reg_writes[] (register id, value), new_pc, text: none | bytes[n] at a }
ONCE: text = none.   PERSIST: reg_writes = [], new_pc = a, text present.
```

`reason` is a closed enum (`LENGTH`, `CONST_RANGE`, `IMPLICIT_STATE`, `MULTI_DEST`, `NO_METADATA`, `PAGE_CROSS`, `UNSUPPORTED_ENCODING`) and is logged. The backend must discharge:

| # | Obligation |
|---|---|
| B1 | **Length preservation:** emitted bytes are exactly `n` long |
| B2 | **Instruction boundary:** `a` is the trap PC; the write covers `[a, a+n)` and nothing else; an instruction that crosses a page is either handled on both pages or refused |
| B3 | **No new memory writes:** emitted code has no memory operand, no control transfer (except `INVERT_BRANCH`, same target), no privileged or system instruction, and cannot raise a synchronous exception |
| B4 | **Frame:** executing the emitted bytes from any state changes exactly what 2.3 lists. An ISA with implicit state (flags) must preserve it or return `NOT_LOWERABLE` |
| B5 | **Canonical and total:** one output per input, no hidden inputs; every refusal is a typed `NOT_LOWERABLE` |
| B6 | **Round trip:** a decoder that shares no code with the emitter maps the bytes back to the same op and operands, checked at run time before the write |

`NOT_LOWERABLE` falls back to the next safer menu action, never to a "near" encoding. Applying the bytes (stop harts, overlay, instruction-cache flush) is mechanism outside the language (audit A6) [reasoned].

RISC-V backend table. Encodings were assembled with binutils and disassembled this session [measured: `riscv64-linux-gnu-as -march=rv64gc`, `objdump -d -M no-aliases`]:

| Op | n = 4 | n = 2 |
|---|---|---|
| `SKIP_INSN` PERSIST | `addi x0,x0,0` = `0x00000013` | `c.nop` (`c.addi x0,0`) = `0x0001` |
| `SET_REG` PERSIST | `addi rd,x0,c` for −2048 ≤ c ≤ 2047; `lui rd,c>>12` when the low 12 bits are zero and c fits 32-bit sign-extended; else `NOT_LOWERABLE` | `c.li rd,c` for −32 ≤ c ≤ 31, rd ≠ x0; else `NOT_LOWERABLE` |
| `INVERT_BRANCH` | flip instruction bit 12 (`beq/bne`, `blt/bge`, `bltu/bgeu`) | flip bit 13 (`c.beqz/c.bnez`) |
| any `ONCE` | `pc += n`, register write done by the hypervisor; no bytes | same |

Length rule: base instructions have their lowest two bits set to `11`; compressed ones do not [source: RISC-V unprivileged manual, `src/unpriv/intro.adoc`, riscv-isa-manual `main`, fetched 2026-11-30, hash not pinned]. Encodings longer than 32 bits are refused [reasoned].

x86 illustration, not built: `div ecx` is 2 bytes (`F7 F1`), `xor eax,eax` 2 bytes (`31 C0`), `mov eax,0` 5 bytes [measured: nasm 2.16.01]. Phase 04's `div ecx → xor eax,eax` example [source: doc, Recovery hypervisor] is therefore a `SET_REG(…, 0)` whose flag-preserving encoding does not fit and whose instruction has a second destination (`edx`) [unverified: x86 DIV flag and EDX behaviour, from recall]. Under B4 an x86 backend would have to refuse it or lower it as `ONCE` with two `SET_REG`s. A weaker frame ("writes only state the faulting instruction itself could have written") might admit it; that is a specification choice for Formal architecture, not settled here [reasoned]. The abstraction leaks exactly where ISAs differ.

## 3. What work package 1 builds (switchable prototype)

Switch: `tier2.repair_format`, values `raw-bytes` (default) and `repair-ir`.

- **`raw-bytes` (default, the doc's behaviour):** the oracle Tier 2 hands the hypervisor patch bytes; the hypervisor checks length and boundary and applies the policy check [source: doc, Verification before any write; Step 0 report §3 step 4]. The allowlist form of that policy is audit A3 as taken into the Step 0 plan, not doc text.
- **`repair-ir`:** the oracle emits `RR` v0 records; the supervisor builds `FC` v0, runs the op verifier, the RISC-V backend of 2.5 and the B6 round-trip check. Ops built: `PASS`, `ROLLBACK`, `HALT`, `SKIP_INSN`, `SET_REG` in both modes. `JMP_RECOVERY`, `RETURN_ERROR` and `RESTART` parse and verify but return `NOT_LOWERABLE` until stub metadata exists. `INVERT_BRANCH` is parsed and always rejected.
- Both paths share the trap entry, hazard gate, overlay and log, so the switch isolates one variable [reasoned].

Prototype shortcuts, not part of the proposed contract: the oracle stands in for a model (decision D2); one backend only; QEMU/TCG harts; hazard flags derived only as far as the Xvisor port manages; `FC` assembled in C structs rather than a negotiated contract message.

Out of wp1 scope:

| Item | Owner |
|---|---|
| Semantics of 2.3 as a specification, the `FC`/`RR` schemas, their relation to the verifier interface and exchange format | Formal architecture (`architecture/spec`, `architecture/contracts`) |
| Reference repair records for the suite, the independent B6 decoder, the exhaustive lowering test, coverage measurement on phase 04's scenarios, timing harness | Experimental framework |
| Treating the proposer as an engine behind the coordinator and queue (audit G2, G5) | Reference implementation (`implementation/eca`) |
| Who may add or change an op; lifecycle of the op set | Recursive evolution (`architecture/governance`) |
| A second backend, any model training, any dataset | Nobody yet; needs an owner decision (D2 stands) |

## 4. How it would be tested, and what would falsify it

| # | Test | Falsifies the proposal if |
|---|---|---|
| T1 | Exhaustive lowering: every op × destination × constant in range × n ∈ {2,4}; execute the bytes in an executor independent of the backend from randomized states; compare with 2.3 | any state differs from the semantics, or any B1–B6 check fails |
| T2 | Switch equivalence on the ported suite: same faults under both switch values | where both paths accept, the guest state after the repaired instruction differs, or survival differs. Differing bytes with equal effect (a non-canonical reference patch) are logged and classified, not counted against the proposal |
| T3 | Expressiveness: classify phase 04's reference patches as expressible in v0 or not | coverage falls below a threshold the owner states before the measurement (section 10, Q5) |
| T4 | Hostile records: malformed length, unknown op, protected destination, stale `context_id`, out-of-list constant | any such record causes a guest write |
| T5 | Second backend replays the same record stream | records need per-ISA changes to stay correct |
| T6 | Overhead: time to build `FC`, verify and lower, against the raw path's decode and allowlist check; record sizes | the IR path is materially slower on the repair path with no offsetting gain; the number goes in the measurement log either way |

Until T5 runs, "ISA-independent" is a design claim resting on one backend plus the x86 illustration above. One backend cannot confirm it [reasoned]. Audit C1 notes that phase 04's three verified examples fit three templates [source: audit C1]; three examples are not a coverage measurement.

## 5. Costs and risks

- **Lost repairs.** Not expressible in v0: multi-instruction rewrites, repairs that write memory, new control flow other than a declared stub, constants that do not fit the faulting instruction's length in `PERSIST` (a 2-byte RISC-V instruction takes only −32…31 through `c.li`; `c.lui` is not in the v0 table), instructions with several destinations on a backend that cannot preserve the frame [reasoned].
- **Lost information.** The proposer no longer "reconstructs what the code was doing" [source: doc, Tier 2] from code; it sees classes and roles. Decision quality may drop. That is unmeasured and cannot be measured with an oracle [reasoned].
- **Hardest objection: the neutral context may leave nothing for a model to do.** With all five hazards safe, `FC` v0 has 7·5·3·9·2·8 = 15,120 distinct inputs before destination roles and history [computed, taking three domain kinds and three region flags]. A reviewed rule table can cover a space that small, so under v0 a 2B-parameter Tier 2 adds nothing on the PATCH path. Enriching `FC` until a model has something to reason about (bytes, symbols, disassembly) brings back the ISA dependence and the injection surface this proposal removes. The proposal may therefore be an argument that PATCH selection belongs to deterministic rules, which is a larger change to the doc's Tier 2 than the edits in section 8 and is the owner's to judge (Q9) [reasoned].
- **Training cost is not removed.** A learned proposer still needs a dataset in this language and a training run. The claim is narrower: the labels and the run become one-off across ISAs, while scenario stubs and the execute-and-check verifier stay per ISA (audit A5's item b) [reasoned]. Decision D2 (spend nothing now) is unaffected.
- **More trusted code per ISA.** The fault-context encoder needs a decoder that reports destinations and classes, which is larger than a length check [reasoned]. Its size and defect rate should be reported.
- **Metadata dependency.** `JMP_RECOVERY` and `RETURN_ERROR` are only as available as author-declared stubs. With none, the language reduces to skip, set, rollback, halt [reasoned].
- **A verified wrong repair is still wrong.** The verifier shows the write does what the op says, not that the op is the right repair [reasoned; doc: "Verification is strong evidence, never a guarantee"].
- **Overhead to measure:** `FC` construction, verification, lowering and round-trip time per fault; record sizes; lines of trusted code per backend; `NOT_LOWERABLE` rate by reason. TCG timings are vehicle numbers and only comparable to each other.

## 6. Interaction with the other wp1 proposals

- **Authorization framework.** The op allowlist per region, the constant list and the patch-tolerant mark are authorizations; this proposal consumes them and should not define its own store. Adding an op changes the verifier, and the doc's "Who may change what" table gives the "Verification and governance" layer "Separate, higher-authority approval" [source: doc, Who may change what].
- **Silent-corruption detection.** The language is invoked only after a trap or a detector report. A detector would feed `FC` with a new `fault_class`; `SKIP_INSN`/`SET_REG` have no meaning without a faulting instruction, so only `ROLLBACK`, `RESTART`, `HALT` apply there.
- **Uncertainty framework.** `RR` could carry the proposer's confidence as an exchange-format bound; v0 leaves it out, and the verifier must never relax on it.
- **Transactional framework.** `PERSIST` is a write to the overlay and should be a transaction that can be reverted; `ONCE` is a state edit inside the current checkpoint epoch, which `context_id` already binds.
- **Test/production enforcement parity.** One verifier and one canonical backend (B5) make live and evaluation outputs identical by construction; T2 checks it.
- **A10 divide-by-zero correction.** RISC-V defines the result of division by zero and raises no trap [source: RISC-V unprivileged manual, `src/unpriv/m-st-ext.adoc`, fetched 2026-11-30; audit A10 measured it]. No trap means no `FC`, so this language never sees it; under the corrected wording it is a hazard only if the application consumes the result unchecked. The x86 `div` example shows the same class is a `SET_REG` case on one ISA and outside the language on another.

## 7. Limits it runs into (candidate limits-register entries)

| Entry | Category | What it rules out | What it rests on, and what stays open |
|---|---|---|---|
| Checkable repair languages are restricted (extends the register's existing Rice entry; not a new result) | Mathematical impossibility | A verifier that accepts arbitrary repair code and decides it safe | Rice's theorem; the register already notes restricted languages escape it. Open: how far the op set can grow while staying checkable |
| Repair adequacy | Mathematical impossibility | Deciding that a verified op is the semantically right repair for arbitrary guest code | Same. Open: author-declared recovery points, postcondition tests |
| In-place length constraint | Engineering constraint (current) | Persisting a repair whose encoding is longer than the faulting instruction | Same-length overlay. Open: `ONCE` mode, out-of-line overlays |
| ISA-neutral context completeness | Open question | Would decide whether one context format can be both ISA-neutral and sufficient for good decisions | ISAs differ in implicit state, destination counts and which faults trap (A10). Open: measured decision quality with and without an ISA-tagged annex |

## 8. Doc edits proposed (apply only if the owner adopts)

1. Supervisor NPU → Tier 2. Current: "It reads the full fault context, reconstructs what the code was doing, and proposes a rollback, a recovery jump or a patch." Replacement: "It reads an ISA-neutral fault context and proposes one typed repair op: pass, rollback, restart, a declared recovery jump, a return with an error, skipping the faulting instruction, or setting its destination register to an approved constant. It never emits machine code."
2. Bounded authority. Current: "Tier 1 applies only fixes from an owner-approved list of known patterns. New machine code comes from Tier 2 alone." Replacement: "Tier 1 applies only fixes from an owner-approved list of known patterns. No learned component emits machine code: a deterministic per-ISA backend lowers an approved repair op to bytes."
3. Action menu, PATCH row, "Use when". Current: "Tier 2 proposes it and the verifier accepts it". Replacement: "Tier 2 proposes a repair op, the verifier accepts it, and the backend can lower it".
4. Verification before any write. Current: "A decoder confirms the patch is exactly as long as the instruction it replaces, and a policy check rejects anything outside the safety contract." Replacement: "One allowlist verifier, the same in evaluation and live use, checks the repair op against the fault context and the owner's policy. The backend's output must be exactly as long as the instruction it replaces, lie on its boundary, write no memory, and decode back to the same op."
5. Build plan, fourth bullet. Current: "A RISC-V instruction-length check replaces the x86 decoder." Replacement: "A RISC-V decoder that reports length, class and destination registers replaces the x86 decoder, and a RISC-V backend lowers repair ops."

Edits 1–4 refine audit J7 (PATCH templates) and J5; they do not add to it independently.

## 9. Why `INVERT_BRANCH` is defined but disabled

A conditional branch rarely faults itself; the branch worth inverting is a guard somewhere before the fault. Finding it means reconstructing control flow, which is the ISA-specific analysis this proposal removes from the proposer [reasoned]. It becomes usable only with author-declared guard sites, so v0 reserves the op and rejects it.

## 10. Open questions for the owner

| # | Question | Recommendation |
|---|---|---|
| Q1 | Adopt now, or prototype first? | Prototype first. Decide after T1, T2, T4 and T6 report; leave the doc unchanged until then |
| Q2 | Default mode for PATCH-class ops? | `PERSIST` in the prototype so T2 can compare bytes with the raw path; evaluate `ONCE`-first as a later policy, since it avoids writing guest text |
| Q3 | Constants allowed in `SET_REG`? | `{0}` only in v0; error codes only through `RETURN_ERROR` with a declared path |
| Q4 | May the proposer also see raw instruction bytes as an ISA-tagged annex? | No in v0 (audit A2, C15). Revisit with measurements if a learned Tier 2 is ever trained |
| Q5 | Coverage threshold for T3, stated before measuring? | State one; I suggest 90% of phase 04's PATCH-labelled reference patches. Below it, keep raw bytes as an escape hatch behind the verifier |
| Q6 | Who approves a new op? | The owner, as a verification-layer change; ask Recursive evolution to draft the rule |
| Q7 | Build a second backend to test T5? | Not in wp1. Ask Experimental framework for an x86 lowering table checked against phase 04's patches, with no hypervisor work |
| Q8 | Keep `INVERT_BRANCH` disabled although the doc's PATCH row lists an inverted branch? Accept `RETURN_ERROR` as a JMP-class op? | Disabled until guard-site metadata exists; accept `RETURN_ERROR` only with a declared path. Both narrow or stretch the doc and need your yes |
| Q9 | If T3 and the input-space count show rules suffice, should PATCH selection move from Tier 2 to deterministic rules? | Do not decide now. Measure with the oracle and a rule table first; the doc's Tier 2 stays as written meanwhile |

## 11. Unverified items for the Prior-art session

All from recall, none opened: ClearView (audit F4) as automatic binary patching from a fixed repair menu; Linux exception tables and typed fixups as declared recovery points, including whether RISC-V fixup types name an error register; failure-oblivious computing and Rx (doc Appendix B, memory tier) as skip/manufacture-value repairs; kpatch, Ksplice and livepatch for stop-machine text patching; the eBPF verifier as a restricted language chosen for checkability; translation validation and proof-carrying code as precedents for B6; the Sail RISC-V model as a candidate reference for T1; x86 `DIV` flag and `EDX` semantics (Intel SDM / AMD APM).
