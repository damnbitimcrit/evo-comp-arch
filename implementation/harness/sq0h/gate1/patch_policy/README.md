# Patch-policy conformance: wp1's `sq0_pp_check()` against `sq0_pp.h` (audit A3)

- **Package:** `implementation/harness/sq0h/gate1/patch_policy/`
- **Tests:** `implementation/harness/tests/test_patch_policy_conformance.py` (30 tests, about 45 s on the 4-vCPU host, indicative)
- **Date:** 2026-12-02, workstream exp-framework (independent judge)
- **Proposal:** `architecture/proposals/2026-11-30-exp-framework-gate1-harness-interface.md`, section 5 and ask A2
- **Subject:** ws/wp1 @ `fa33e470c764a160ef6207f8073176182fe54db1`, `implementation/supervisor/core/`: `patch_policy.c`, `include/sq0_pp.h`, `riscv/rv_decode.[ch]`, `policy_v0.txt` (MIT, wp1 D17). Read from the read-only worktree `/home/user/wt/wp1`. No wp1 source is copied into this repository.
  - The checkout advanced to `ffa8068d` during the 2026-12-02 revision.
  - Between the two commits, the five library files are byte-identical: `git diff --stat fa33e47 ffa8068` on them is empty, and their SHA-256 values equal §2 [computed].
  - The objects built at ffa8068 have the pinned hashes [measured: `test_build_and_hashes`, 5 hashes checked].
  - `Makefile`, `gen_ids.py`, `core/README.md` and `hv-xvisor/build.sh` did change.
- **Public snapshot:** the library under test (`implementation/supervisor/core/`) is kept in the project's private repository, so this suite cannot be built or run from the public tree. Its design, oracle, review and results are public.
- **Status:** prototype, revised the same day after review `patch-policy-suite` (`docs/reviews/patch-policy-suite.md`). The corrected tests find **0 departures** of wp1's library from its header (all 30 pass). §5 lists what goes to wp1: P1, G1, G2, G4 and the order part of G3. §5.2 lists the review's suite findings (S1–S5, M1, N1). Each is fixed in this suite, and the reviewer's reproducer passes. **No independent re-review has been done yet.** §5.3 lists defects found in the suite while fixing it.

Tags: [source] read in a primary source this session (cited); [computed] checked by a named script or test; [measured] run here (command given); [reasoned] argument given; [unverified].

## 1. What is tested

The specification is the text of `include/sq0_pp.h` at the commit above [source]. The header does not define some terms, so the suite fixes readings of them. Two were fixed before any run:

- **"exactly one 2- or 4-byte instruction"** (FAULT_LEN) means the ISA manual's length rule on the first 16-bit parcel. `bits[1:0] != 11` gives 2 bytes. `bits[1:0] == 11` and `bits[4:2] != 111` gives 4 bytes. Anything else is longer. wp1 states this rule in DESIGN.md §4 and points to it from `patch_policy.c`'s own comment [source].
- **"no-op"** means exactly `addi x0,x0,0` (`13 00 00 00`) and `c.nop` (`01 00`). This matches DESIGN.md §4's "the two no-ops" [source]. Other `rd = x0` encodings are HINTs. `rv.py` reports them as `hint=True`, class `alu`, not as no-ops.

These were added after review `patch-policy-suite`:

- **Each documented condition is a condition on the bytes its header sentence names.** It is evaluated whenever those bytes are in the buffer, whatever else is wrong with the record, and is never gated on another condition. Precedence is not modelled, because the header leaves it open (G3). When the bytes are absent (a truncated record), the condition is undetermined and is not claimed. In particular:
  - **PATCH_CLASS** ("replacement does not decode as a no-op") holds whenever the complete replacement is not a no-op, whatever the table (S5).
  - **NO_RULE** needs only the fault and the table.
  - A record shorter than its header has its present fields judged. A NULL policy does not hide the request's reasons, and the reverse holds too.

  The first oracle made PATCH_CLASS true only after a matching row had an equal patch. That is where `patch_policy.c` performs its step 6. It was a reading taken from the implementation's control flow, and it was **not declared** here. §5.3 lists the other gates of the same kind found afterwards.
- **"exactly one instruction of patch_len"** (PATCH_LEN). The header does not restrict this to 2 or 4 bytes. For more than 4 bytes it uses the manual's expanded length encoding: 48-bit, 64-bit, 80 + 16·nnn bits, with the ≥ 192-bit class reserved. This is `rv.encoded_length` (N1) [unverified recall; the manual says encodings longer than 32 bits are not frozen]. When patch_len > 4, LEN_MISMATCH is always true as well, so no decision depends on this reading [reasoned].
- **R-RULE-NONE: this suite's own reading, not header text.** An ACCEPT should not carry `rule_index` 0xffff (`SQ0_PP_RULE_NONE`).
  - The first version of this README said the header "defines that value as the 'no matching rule' sentinel". **It does not.** `#define SQ0_PP_RULE_NONE 0xffffu` has no comment. A row's `u16 rule_index` is unrestricted. An ACCEPT produced by a 0xffff row names its matching rule, which satisfies "matching rule, or SQ0_PP_RULE_NONE" (S4).
  - The oracle therefore treats such an ACCEPT as conformant (`oracle.violations`). The reading is checked apart from conformance: `oracle.reading_violations`, `test_reading_rule_none_never_accepted`, and the mutation status `killed-reading`. It is exercised by `cases.reading_cases`, tables whose only row has rule_index 0xffff. Before the review, no input reached it.
  - The reading goes to wp1 as part of G1: the header should state it.

| Property (task brief / proposal §5) | Test | How |
|---|---|---|
| Allowlist only: every ACCEPT matches a row of the loaded table exactly as the header says, has the same length, and its replacement is a no-op under our classifier | `test_allowlist_only`, plus `call()` on every call | Every ACCEPT from the fuzz (19,573) and from the module's sweeps is re-derived from the raw bytes. The row must have equal isa, target_class, fault_len and patch_len, `(fault & mask) == value`, and an equal patch. `rule_index` must be that row's. `rv.is_nop(patch)` must hold |
| Every REJECT reason is true of the bytes; a pure case gets exactly its reason | `test_each_reject_reason_true_when_returned`, `test_every_non_ram_target_class`, `test_every_isa_value` | 51 constructed cases (`cases.py`). Each case's recorded reason must be TRUE per the oracle, and every returned reason must be true. 30 cases are *pure*: exactly one true reason, so the header alone fixes the answer. They include the kill inputs K120a/b and K036a/b (§5.2, S1 and S2). Each pairs a request of one length with a row whose patch *begins* with a no-op of the other length |
| Each documented reject reason is reachable | `test_reach_every_reason_by_cases`, `test_reach_every_reason_by_fuzz` | Some case, and some fuzz draw, returns each of the 15 reasons |
| wp1's behaviour where the header leaves it open (characterisation, not conformance) | `test_char_reason_order_wp1`, `test_char_rule_index_choice_wp1`, `test_char_row_contents_not_named_by_the_header` | Covers: which of several true reasons is returned (the 21 non-pure cases, and every non-RAM target); which matching rule a REJECT names (G4); the five row-content checks (G1). A failure means wp1's behaviour changed, not that it departs from the header |
| This suite's reading R-RULE-NONE (not header text) | `test_reading_rule_none_never_accepted` | `cases.reading_cases` and every fuzz verdict, through `oracle.reading_violations` |
| "The verdict is a pure function of the policy bytes and the request bytes" | `test_verdict_is_a_pure_function_of_the_bytes`, `test_determinism` | The same buffers (same addresses and lengths), with bytes overwritten in place between calls: 24 verdicts equal those from fresh buffers (review §2.3, P37) |
| The oracle reads each condition from its own bytes | `test_oracle_reads_each_condition_from_its_own_bytes` | Oracle only, no library: S5, N1, S4 and the §5.3 gates |
| No ACCEPT outside the table, no crash, under a seeded fuzz of at least 100k requests | `test_fuzz_no_accept_outside_table_no_crash` | 100,000 draws in a child process (a crash cannot pass as a verdict). Every verdict is checked by the oracle |
| Determinism | `test_determinism` | Same seed in two processes gives the same corpus SHA-256 and verdict-stream SHA-256. In process, 2,000 draws × 3 verdict-buffer fills give identical verdicts. The library never writes into its inputs (`ffi.InputModified`) |
| Built object's SHA-256, recorded for parity | `test_build_and_hashes`, `test_build_is_reproducible` | Hashes are pinned per (commit, compiler). A second build gives byte-identical objects |
| Limits at their edges: a 64-row table (`SQ0_PP_POL_MAX_ROWS` is a maximum), the 64th row as the only one that allows, 0 rows, the shortest well-formed request | `test_boundaries` | Added after the mutation check (§7) showed `rows >= 64` survived |
| Memory safety on malformed input | `test_asan_driver_same_verdicts` | The same 100k corpus and all the constructed cases run through an ASan+UBSan build. Every buffer is `malloc`ed at its exact length, and the verdicts must equal the shared object's. The cases were added because of P10/P11 (§5.3) |
| Same verdicts from another build of the same source | `test_riscv64_object_same_verdicts` | riscv64 objects built with wp1's library flags, run under `qemu-riscv64`: identical verdict stream |
| Our encoder is right | `test_encoder_matches_gas` | 1,764 generated instructions (22 generators × 80 + 4 specials) match `riscv64-linux-gnu-as` byte for byte. `rv.classify` gives each the class it was generated as |

Exhaustive sweeps (all checked by the oracle, call by call):

| Sweep | Size | Result [measured] |
|---|---|---|
| Every 2-byte fault, replacement `c.nop`, shipped table | 65,536 | ACCEPT exactly for c.sw, c.sd, c.swsp, c.sdsp (2,048 each) and c.unimp (1) |
| Every 2-byte replacement for c.sw, c.sdsp, c.unimp | 3 × 65,536 | ACCEPT only for `01 00` |
| Every 16-bit low parcel of a 4-byte fault × upper halves 0000, ffff, c000, one random | 262,144 | ACCEPT exactly 1,025 = 4 × 256 stores (opcode 0100011, funct3 0..3) + `unimp`. Under the header's row rule, rule 0 depends only on the low parcel and rule 1 on the whole word, so this covers every equivalence class of the shipped table [reasoned] |
| 4-byte replacements for a store: all low parcels (upper 0), and all `addi x0,rs1,imm` | 131,072 | ACCEPT only for `13 00 00 00` |
| Table-independent no-op check: a synthetic row names replacement P; all 2-byte P, all 4-byte P over the two sets above, 2,000 random rd=x0 HINTs | 198,608 | ACCEPT iff P is a canonical no-op. Otherwise PATCH_CLASS or PATCH_LEN, never ACCEPT. HINTs (`addi x0,x1,0`, `c.addi x0,imm`, `c.mv x0,...`) are not treated as no-ops |

## 2. Build, source commit and hashes

Same text with `/tmp/claude-0/pp-build` replaced by `$SQ0_PP_BUILD_DIR` (a neutral temporary directory); the rest of the line unchanged.

Flags: wp1's `CORE_CFLAGS` from `core/Makefile` [source], minus `-fstack-usage`. The host shared object adds `-fPIC`. The riscv64 objects add `-mcmodel=medany`, as wp1's `ARCH_riscv64`.

| Artefact | SHA-256 [measured, `test_build_and_hashes`] |
|---|---|
| source `include/sq0_pp.h` | `b8710667117a7ff45915872c6a958d27075f357a788dbdd77e1e724cb844ff55` |
| source `patch_policy.c` | `0faece8e5ae66d5e50293b0fc80911967ba193650317b812445beff1d1a9a346` |
| source `riscv/rv_decode.c` | `bb82372aa4dfa7908dba5f64d51fb7132165a9e56ab3012535db8366599aba77` |
| source `riscv/rv_decode.h` | `f6f701b26ddba71b0341b4cf9d894cbffc8c59798c1af260071e053788046504` |
| source `policy_v0.txt` | `8dbf7914158a1bcd509dcab7f2d246365f74bd5796d60595deab3c480471c680` |
| wp1 `verifier_hash` (source hash), recomputed here from its README definition | `c7ae7c67d1bc56cc126608178d7d66e054da4923f3e07bcecca82515c1bda914` (equal to `gen_ids.py --print`) |
| host x86-64 `libsq0pp.so` (gcc 13.3.0, Ubuntu 13.3.0-6ubuntu2~24.04.1) | `5477f604e1566e8a3c8ca309c6b7a6caf37405cdda74a8951b6525b2d2de0103` |
| host `patch_policy.o` | `dae2c6fcab2abb8d57ac325899c4bb4cba2c2c57dce381611041ff3f9ece48f3` |
| host `riscv/rv_decode.o` | `2c734d34a9758f994c8e00a97ef8f4b3c11d44122ccd697c459f544416a19606` |
| riscv64 `patch_policy.o` (riscv64-linux-gnu-gcc 13.3.0, same package version) | `026f11cdf9735fc43d79ea2cd86b5701f56c878d30d01c6f193429d09e2c766d` |
| riscv64 `riscv/rv_decode.o` | `bf969c2adcc5e5a81dd96ebb0275f1ca4e89c372935dd1600b0e33d367e44bc4` |

A second build into another directory gives identical object and `.so` hashes [measured: `test_build_is_reproducible`]. The pins apply when the five source files have the SHA-256 values above, whatever the worktree's commit (`RECORDED_SOURCES`). They were keyed by commit alone until 2026-12-02. When wp1's worktree moved on with the files unchanged, the pin check therefore passed while checking nothing. The riscv64 objects use wp1's library flags and relative paths, so they should be byte-identical to wp1's `$(BUILD)/riscv64/obj/*.o` from the same compiler [reasoned]. wp1's build area is not on this host, so this was not compared [unverified].

These are unkeyed hashes. They detect an accidental difference between builds (wrong commit, flags or compiler). They do not authenticate anything: whoever can replace an object can recompute its hash. The hash pins are authenticated only as far as this repository's history is.

**Parity level.** The host `.so` is S1 relative to the hypervisor's object: same source, different build (wp1 enforcement-parity proposal §3.4 [source]). The riscv64 objects are also S1 relative to `vmm.bin`. wp1's README says the Xvisor build compiles its own copy with other flags [source]. The verdicts here are therefore "conformance evidence between builds", which S1 requires. They are not S2 evidence about the shipped hypervisor.

## 3. How the policy table is produced

**Reproduced independently, then cross-checked against wp1's generator.** `build.compile_policy_text` compiles `policy_v0.txt` from two sources: the header's row layout, and the grammar comment at the top of `policy_v0.txt` [source]. It shares no code with wp1's `gen_ids.py`. wp1's generator was also run from the read-only path as `python3 -B -I gen_ids.py --print`, which returns before writing anything [source: `gen_ids.py` `main()`]. Its printed `policy_hash` equals ours [computed: `test_policy_table_independent_vs_wp1_generator`].

| | Value |
|---|---|
| table | 116 bytes, 5 rows (rules 0, 1, 2, 2, 3) |
| SHA-256 (`policy_hash`) | `bf6a39f40e3b7817a51039779b332e375ccec04b27cd2a14addce645482643a2` |
| matches wp1 README's `bf6a39f40e3b7817...` | yes [source] |

`test_shipped_table_means_design_section_4` decodes the rows with *our* classifier. Rule 0 matches exactly sb/sh/sw/sd. Rule 1 matches exactly `unimp` (`73 10 00 c0`). Rule 2 matches c.sw/c.sd/c.swsp/c.sdsp. Rule 3 matches c.unimp. Every replacement is a canonical no-op. So the table means what DESIGN.md §4 says [computed]. FP stores (fsw, fsd, c.fsd, c.fsdsp), AMOs and every other class are NO_RULE [measured: fuzz `insn` draws, 200-per-class probe].

## 4. Results [measured]

Command: `cd implementation/harness && python3 -m pytest -q -o addopts="" tests/test_patch_policy_conformance.py` → 30 passed (2026-12-02, after the review fixes). The fuzz distribution did not change, so the corpus and verdict-stream digests below are the same as before the fixes.

| Measure | Value |
|---|---|
| Fuzz draws n (seed 20261202), mix in `fuzz.py` | 100,000 |
| ACCEPTs | 19,573 |
| False accepts (ACCEPT the header does not permit) | **0**. One-sided 95% Clopper–Pearson upper bound **3.0 × 10⁻⁵ per draw, under this fuzz distribution only**. `zero_failure_sample_size(3e-5) = 99,857` ≤ n. The bound says nothing about inputs this distribution rarely draws; the exhaustive sweeps in §1 cover those for the shipped table |
| Oracle departures of any kind (wrong reason, malformed verdict, rc ≠ 0) | **0** of 100,000. Same 3.0 × 10⁻⁵ upper bound, same distribution |
| Departures from the suite's reading R-RULE-NONE | 0 of 100,000. The fuzz never gives a row rule_index 0xffff except through byte-mutated tables, so this count says little; `cases.reading_cases` exercises the reading directly |
| Effect of the oracle correction (§1, §5.2, §5.3), old against new oracle over the same 100,000 draws | The set of true reasons changed on 44,211 draws. The new reasons were: PATCH_CLASS 30,522; NO_RULE 10,001; WRONG_REPLACEMENT 2,013; REQ_TYPE 1,408; REQ_LENGTH 1,391; REQ_VERSION 919; ISA 717; TARGET_CLASS 473; FAULT_LEN 210; POLICY_MALFORMED 17. PATCH_LEN was removed on 1,268 draws: on 20 the patch is one complete 6- or 8-byte instruction (N1), and on 1,248 the patch is truncated with an even length of 6–22, so it is now undetermined. `accept_rules`, `accept_permitted` and `accept_required` changed on **0** draws [measured: scratch script `oracle_diff.py`, old oracle from 68caf44]. So the correction changes which reasons count as true, and no decision |
| Reasons returned | all 16 (OK + 15 reject reasons; the smallest is BAD_ARGS, 202 draws) |
| Corpus SHA-256 / verdict-stream SHA-256 | `9122b1ea…f70bfc9` / `c6c6dca4…9636e8e`, identical in a second process |
| ASan+UBSan build, same corpus | 0 sanitizer reports; identical verdict stream |
| riscv64 build under qemu-riscv64, same corpus | identical verdict stream |
| Sweeps in §1 | 0 departures over 853,968 calls [computed: sum of the sweep sizes] |

Why n = 100,000: it is the task's floor. At that n, zero failures gives the rule-of-three bound 3 × 10⁻⁵ (`stats.zero_failure_sample_size`) in about 8 s of Python, indicative. A smaller target p would need proportionally more draws: 10⁻⁶ needs about 3 × 10⁶. That is not worth it while the exhaustive sweeps already settle the shipped table's 2-byte space and every 4-byte equivalence class. No early stopping: n is fixed in the test file.

## 5. Findings

### 5.1 For wp1 (confirmed by review `patch-policy-suite`)

The corrected tests find no departure of wp1's library from its header: every test passes. The items below are documentation gaps (G1–G4) and a parity claim (P1).
- None of G1–G4 changes a decision. Each is a deny-direction or reason-code matter.
- P1 is a claim in the header that wp1's own build script and README contradict.

Each has a reproducer. Two claims made here earlier under G3 were refuted by the review and **are withdrawn**. They are not to be relayed, as explained under G3.

**P1 (the header's "same object" claim).**
- The header says: "The hypervisor core (sq0_sup_handle) and the host verifier (sq0-verify) link the same patch_policy object." [source: `sq0_pp.h` lines 5–6].
- Within one build tree of `core/Makefile` this holds: per architecture, `sq0-verify` links `$(BUILD)/<arch>/obj/patch_policy.o`, the same object as that architecture's library [source: `core/Makefile` lines 85–86].
- The hypervisor does not link that object. `hv-xvisor/build.sh` lists `patch_policy.c` in `CORE_FILES` (fa33e47 line 36) and copies it into the Xvisor tree with `install -D -m 0644 "$SUP/core/$f" "$t/$A/sq0_core/$f"` (fa33e47 lines 64–65). Xvisor then compiles its own copy [source]. ffa8068 still does this. wp1's `core/README.md` says the same: "the Xvisor build compiles its own copy with other flags), so no S2 claim is made" [source].
- **Reproducer:** the source text above, checked by `tests/test_review_patch-policy-suite.py::test_p1_header_same_object_claim_vs_xvisor_build`. That test fails until the header's wording changes. This is correct, because the defect is in wp1's text and this suite cannot fix it.
- The reproducer given here before was "`test_build_and_hashes` prints different host and riscv64 object hashes". It could not show P1: objects built for two ISAs always differ, and neither of them is the object inside `vmm.bin`.
- The review cites `build.sh` lines 36 and 58–69 (inside the `copy_sources` function, 56–70). Those are correct at fa33e47. At ffa8068 the same text is at lines 40–44 and 92–94 [source: `git show fa33e47:…/build.sh`, `grep -n`].
- Suggested header wording until S2 exists: "link objects built from this same source (parity level S1)".

**G1 (POLICY_MALFORMED "row contents" is open-ended).**
- The header names two row contents: pad = 0, and bytes past the length are 0.
- The library rejects five more [source: `patch_policy.c` `pp_policy_check`; measured: `test_char_row_contents_not_named_by_the_header`]:
  - `rule_index == 0xffff`;
  - row `isa != RV64`;
  - row `fault_len ∉ {2,4}`;
  - row `patch_len != fault_len`;
  - a `fault_value` bit outside `fault_mask`.
- Each check rejects more, never less. **But the `patch_len == fault_len` check is load-bearing.** The library compares the patch over the *request's* length (`patch_policy.c` line 139). That is sound only while LEN_MISMATCH and this row check keep `pl == fl == row fault_len == row patch_len`. Without the row check, the library accepts a prefix of a longer row patch: mutants M036 and M048 ACCEPT `c.nop` under a row with fault_len 2 and patch `01 00 00 00` (input K036a, §5.2).
- **Reproducer:** `cases.row_content_cases(shipped)` with request `cases.GOOD` gives POLICY_MALFORMED. For the load-bearing check, K036a and K036b in `cases.reason_cases`.
- **Suggestion:** list all five rules in the header. A table author and a re-implementer need them: the first cannot otherwise tell a malformed table from a non-matching one, and the second can drop a check that safety depends on. In particular, state "rule_index ≠ SQ0_PP_RULE_NONE in every row" (the suite's reading R-RULE-NONE, §1). The library already enforces it, but the header does not say it.

**G2 (overlapping reason comments).** When `hdr.length > req_len`, both REQ_TRUNCATED ("shorter than … hdr.length") and REQ_LENGTH ("hdr.length != req_len") are documented as true. The library returns REQ_TRUNCATED. Reproducer: shipped table, request `GOOD[:19]` (hdr.length 20, 19 bytes). The true reasons are {REQ_LENGTH, REQ_TRUNCATED} [measured].

**G3 (no documented precedence).**
- Several documented conditions are often true at once. With a table that is well formed by the library's row-content rules (rows are RV64), some reasons are never the only true one [reasoned in `cases.py`]:
  - ISA: NO_RULE is also true.
  - LEN_MISMATCH: WRONG_REPLACEMENT or NO_RULE is also true.
  - PATCH_LEN: PATCH_CLASS is also true.
  - WRONG_REPLACEMENT with a replacement that is not a no-op: PATCH_CLASS is also true.

  Under the header's documented row rules alone, nothing makes the ISA statement hold.
- **The library's order** [source: `patch_policy.c`; measured: the 21 non-pure reason cases]:
  1. NULL pointers.
  2. The table: length < 16 and magic → MALFORMED; then version → POLICY_VERSION; then row count, row size, lengths and every row → MALFORMED.
  3. req_len < 12.
  4. Type.
  5. Version.
  6. hdr.length > req_len → REQ_TRUNCATED.
  7. Lengths → REQ_LENGTH.
  8. ISA.
  9. TARGET_CLASS.
  10. FAULT_LEN.
  11. LEN_MISMATCH.
  12. PATCH_LEN.
  13. The rows, in table order. The first matching row with an equal patch gives PATCH_CLASS or ACCEPT. Otherwise WRONG_REPLACEMENT, naming the first matching row. Otherwise NO_RULE.

  All 21 non-pure cases return the reason this order predicts (`test_char_reason_order_wp1`).
- **Suggestion:** state the order in the header, or state that only `decision` is normative and that `reason` is one true reason.
- **Withdrawn (refuted by the review, not to be relayed):**
  - "Deleting the ISA check, the LEN_MISMATCH check or the hdr.length > req_len check leaves the library conformant." For LEN_MISMATCH this is false. Without that check the library ACCEPTs a 2-byte `c.nop` for a 4-byte store under a header-valid row whose patch is `01 00 00 00` (input K120a). That replaces 2 of the trapping instruction's 4 bytes. K120b gives the reverse: a 4-byte replacement of a 2-byte instruction, which runs over the next instruction. The sentence invited removing a check that `patch_policy.c` needs. For the ISA check (M104) and the hdr.length > req_len check (M094), the statement still holds for the inputs here (§7).
  - "The tests accept any true reason." They did not. Until the fix, they rejected PATCH_CLASS whenever no equal row matched (S5).

**G4 (`rule_index` on REJECT).**
- The header says "matching rule, or SQ0_PP_RULE_NONE".
- The library reports:
  - the first matching row's rule for WRONG_REPLACEMENT;
  - the accepting row's rule for PATCH_CLASS;
  - NONE otherwise, even when a row matches but an earlier check failed.
- This conforms: the oracle checks that any non-NONE index names a row that matches the fault. It is undocumented.
- When several rows match, the header leaves the choice open. Mutants M145 and M146 name a later matching row instead of the first. They were wrongly argued equivalent here before. `cases.rule_index_cases` and `test_char_rule_index_choice_wp1` now characterise the choice.
- Duplicate rule indices are allowed (two shipped rows carry rule 2), so `rule_index` identifies a rule, not a row.

### 5.2 Suite findings of review `patch-policy-suite` (fixed in the suite; not yet independently re-reviewed)

Status categories follow D24, which distinguishes confirmed defects from mitigated defects. "Fixed in the suite" means that the change is made, that the reviewer's reproducer passes [measured: `python3 -m pytest -q -o addopts="" tests/test_review_patch-policy-suite.py` → 9 passed, 1 failed (P1, wp1's text)], and that the corrected suite still passes against wp1's library. No second reviewer has checked the fixes.

| # | Finding | Fix | Status |
|---|---|---|---|
| S1 | M120 (LEN_MISMATCH check deleted) ACCEPTs `c.nop` for a 4-byte store under row patch `01 00 00 00`. The suite missed this false accept and called the mutant characterisation | Kill inputs K120a and K120b in `cases.reason_cases` | fixed in suite; M120 killed (§7) |
| S2 | M036 (row patch_len == fault_len unchecked) accepts a prefix of a longer row patch. The reduced check called it characterisation | K036a and K036b | fixed in suite; M036 killed |
| S3 | M048's kill rested only on the narrow PATCH_CLASS reading | K036a kills it for a true reason | fixed in suite; M048 killed under the header-text oracle |
| S4 | "ACCEPT may not carry RULE_NONE" was labelled FALSE ACCEPT, is not header text, and was never exercised | It is declared as the suite's reading R-RULE-NONE and reported apart (§1). `cases.reading_cases` exercises it | fixed in suite; M039 and M042 are `killed-reading`, not conformance kills |
| S5 | The oracle's PATCH_CLASS followed `patch_policy.c`'s step 6. It rejected true reasons, so it "killed" the header-conformant reordering ALT1 | PATCH_CLASS is a condition on the replacement alone. The cases "WRONG_REPLACEMENT/addi x1" and ".../HINT addi x0,x1,0" are marked non-pure, and a pure WRONG_REPLACEMENT case was added (the request is the no-op) | fixed in suite; ALT1 is characterisation only, failing just `test_char_reason_order_wp1` |
| N1 | PATCH_LEN was true for one 48-bit instruction of patch_len 6 | Expanded length rule for patch_len > 4 (§1) | fixed in suite |
| M1 | §7 classified survivors of the *reduced* check without running the full file | The reduced check gained the stages only the full file had: the size_t pair, every isa and target, purity, the 4-byte HINT no-op sweep, and the c.sw replacements. `mutation --full` runs every unkilled mutant through the whole file, with conformance failures separated from reachability, characterisation and reading failures by test-name prefix | fixed in suite; §7 re-run |
| P1 | see §5.1 | reproducer corrected (§5.1) | confirmed; wp1's text, not mitigated |

### 5.3 Found while fixing (new; not reviewed)

- **More conditions gated the way S5 was** [measured: `test_oracle_reads_each_condition_from_its_own_bytes`]. After S5, every gate in `oracle.expect` was audited against its header sentence. Each gate below followed the library's order rather than the header's text. All of them made the oracle *stricter* than the header on reasons, so each could report a false departure against a conformant library with another order. None affected a decision.
  - NO_RULE and WRONG_REPLACEMENT were claimed only when the *patch* was complete. NO_RULE names the fault and the table only. Example: `lw` with a truncated `addi x0` patch.
  - Requests shorter than 12 bytes returned only REQ_TRUNCATED, although their type, version, length, isa, target and fault_len fields may be present and wrong.
  - Tables shorter than 16 bytes did not have their version judged.
  - A NULL policy hid the request's reasons, and vice versa.
- **`test_every_non_ram_target_class` asserted precedence as conformance.** It asserted `reason == TARGET_CLASS` with the shipped table, where NO_RULE is also true. The assertion is kept and moved to `test_char_reason_order_wp1`.
- **`test_u32_length_fields_against_size_t` was looser than the header.** It also allowed REQ_TRUNCATED for `req_len = 2³² + 20`, `hdr.length = 20`. REQ_TRUNCATED is false there, and only REQ_LENGTH holds. The test now requires REQ_LENGTH. wp1's library returns REQ_LENGTH.
- **The correction cost two kills that had rested on the old strictness, and the defects were real** [measured: the reviewer's planted defects re-judged, §7]. P10 and P11 lower the request header check from 12 bytes to 11 or 8.
  - Before the correction, the oracle killed them at fuzz draw 41, for the wrong reason. A short record with a wrong type got REQ_TYPE, which the old oracle called untrue. The type field is present, so REQ_TYPE is true.
  - Their real defect is an over-read. On a record of 8–11 bytes whose hdr.length ≤ req_len, they read fault_len and patch_len past the buffer. REQ_LENGTH is true there, so no verdict can show it. No suite input reached it, and the fuzz practically never draws it.
  - Under the corrected oracle both survived the reduced check, the sanitizer stage and the full file. That full-file run did not execute the ASan test at all, because it skipped under the library override.
  - Fixed by:
    - two cases, "REQ_TRUNCATED/11 bytes, hdr.length 11" and ".../8 bytes, hdr.length 8";
    - feeding every constructed case through the ASan driver in `test_asan_driver_same_verdicts`;
    - giving full-file mutant runs the mutant's own sanitizer driver (`SQ0_PP_SAN_DRIVER_UNDER_TEST`).

    P10 and P11 are now `killed-asan`, and the full file kills P10 too.
  - This is the S3 pattern again. A suite stricter than its specification can count a real defect as killed for a reason that is not a departure. Correcting the strictness then shows that the real defect was not covered.
- **The pinned build hashes were keyed by commit** (§2). When wp1's worktree moved from fa33e47 to ffa8068 with the library files unchanged, `test_build_and_hashes` passed while checking nothing. The pins now apply to the same five source files at any commit.
- **The correction makes the oracle stricter in one place.** For a *truncated* patch whose patch_len is an even 6–22, PATCH_LEN is now undetermined and not claimed: 1,248 corpus draws (§4). Before, it was claimed true from patch_len alone. A library that returns PATCH_LEN from `patch_len ∉ {2,4}` alone, before checking that the record is complete, would now be reported. Under N1's reading that is right: a 6-byte patch can be one instruction. It is still a judgement, and it is recorded here.

Not findings, checked:
- `SQ0_PP_REQ_MAX` (20) is never referenced by the check. Longer records are still always rejected, because fault_len and patch_len must be 2 or 4 [source; measured: fuzz `header` draws with lengths up to 8].
- `size_t` lengths against the u32 header fields: `req_len = 2³² + 20` with `hdr.length = 20` is rejected with REQ_LENGTH, the only true reason. `policy_len = 2³² + 116` is POLICY_MALFORMED [measured: `test_u32_length_fields_against_size_t`].
- Purity: with the same buffers and bytes changed in place, the verdicts equal those from fresh buffers [measured: `test_verdict_is_a_pure_function_of_the_bytes`, 24 pairs].
- `out == NULL` returns −1 [measured].

## 6. What is not tested

- **The hypervisor's object and the live path.** Everything here is S1 (§2). The `target_class` derivation, which wp1 calls an enforcement role of its own, is supplied directly by the harness, so it is not exercised (S2 at most for the verdict) [source: enforcement-parity proposal §4].
- **The 2³² four-byte fault space.** It is not swept here (wp1's own `t_policy` does that on host [source: core README]). The argument that the 262,144-call sweep covers every equivalence class rests on the header's row rule [reasoned]. An implementation that looked at upper bits outside its rows' masks would be caught only by the fuzz.
- **Precedence among simultaneously true reasons.** The header does not fix it, so it is only characterised (G3, `test_char_*`).
- **Residual library-shaped choices in the oracle** [reasoned, not exercised]:
  - NO_RULE and WRONG_REPLACEMENT are judged only when the rows are "known". That means the table length is consistent, or no header-named defect and no version defect is present (`rows_known`). So a 0-row table with a bad magic does not count as NO_RULE.
  - A row whose fault_len is above 4 never matches.

  Both choices are stricter than the most permissive reading. They affect only which reason counts as true, never a decision.
- **R-RULE-NONE in the fuzz.** The fuzz draws rule indices from `randrange(0xFFFF)`, so it reaches the reading only through byte-mutated tables. The fuzz distribution was deliberately left unchanged, to keep the recorded digests comparable. `cases.reading_cases` covers the reading.
- **wp1's decoder (`rv_decode.c`).** It is exercised only through `sq0_pp_check`. It was not read, so it is not reviewed. Its effect on verdicts is covered by the length and no-op sweeps.
- **Timing and stack depth** (wp1 reports 128 bytes for `sq0_pp_check` on riscv64 [source]).
- **Concurrency.** The function has no globals [source], but nothing here calls it concurrently.
- **Adversarial table authors.** The table is trusted data. These tests check that the library applies it as specified, not that a table is safe.

## 7. Mutation check (positive control)

`mutation.py` seeds one-operator faults into a scratch copy of `patch_policy.c` under `<build>/mutants/`; the original file is never modified. Operators: relational, logical-connector, integer literal + 1, and deletion of a rejecting `return`. Each mutant runs a reduced version of this suite.

Command: `cd implementation/harness && PYTHONPATH=. python3 -m sq0h.gate1.patch_policy.mutation --json <build-dir>/mutation-v2.json` [measured 2026-12-02, about 15 min; result file SHA-256 `c7515b9c…3ed9088f`, kept outside the repository].

159 mutants (65 literal, 37 `!=`→`==`, 24 reject-return deletions, 18 `||`→`&&`, 9 `<`→`<=`, 6 other relational or connector); none failed to compile.

| Outcome | n | Mutants (line in `patch_policy.c` @ fa33e47, operator) |
|---|---|---|
| killed: the oracle found a departure from the header | 139 | |
| killed-asan: verdicts unchanged, but ASan reported a heap over-read | 2 | M007 (l.48, the `len < 16` check deleted: the header bytes are read past a short table); M127 (l.125, `r < rows` → `r <= rows`: one row past the table is read) |
| characterisation: the header is still met; only behaviour it leaves open changed | 8 | Row-content checks weakened (G1): M036, M039, M042, M073, M077. Precedence (G3): M094 (the hdr.length > req_len check deleted → REQ_LENGTH, also true), M104 (the ISA check deleted → NO_RULE, also true), M120 (the LEN_MISMATCH check deleted → WRONG_REPLACEMENT, also true) |
| survived | 10 | all judged equivalent with respect to the header, below |

The surviving 10, each argued equivalent [reasoned; not mechanically proved]:
- M078 (`rows = 0` → 1): overwritten by the table check before any use.
- M079 (`matched_rule = -1` → −2): only ever compared with `< 0` and `>= 0`.
- M080 (`return -1` → −2 for a NULL verdict pointer): the header distinguishes only 0 from non-zero.
- M128 and M147 (`same = 1` → 2): used only as a truth value.
- M129 (row isa → row target_class), M131 (request isa → request target_class) and M137 (row fault_len → row patch_len) in the row-match condition. At that point the request's isa and target_class are both 1, every validated row has isa 1, and every validated row has patch_len = fault_len. So each mutated clause equals a clause already present.
- M145 and M146 (`matched_rule < 0` → `<= 0`, `< 1`): WRONG_REPLACEMENT then names a later matching row when the first has rule 0. The header asks only for "matching rule" (G4).

**Kill rate.** Counting the 18 characterised and equivalent mutants as unkillable by a conformance suite, the suite killed 141 of 141. One-sided 95% Clopper–Pearson lower bound: **0.979** [computed: `stats.proportion_ci(141, 141, sides="lower")`]. If none of the equivalence arguments is accepted, it killed 141 of 159: 0.887, two-sided 95% CI [0.827, 0.932]. Both intervals describe this population of mechanically generated one-operator mutants of `patch_policy.c`. They do not describe real defects in general, and they do not cover `rv_decode.c`, which was not mutated: it was deliberately not read, so its survivors could not have been judged.

What the check changed in the suite: the first run (same mutants, without the sanitizer stage and the boundary cases) left M007, M024 and M127 alive. M024 (`rows > 64` → `rows >= 64`) showed that a full 64-row table was never exercised. `test_boundaries` and `cases.boundary_cases` now cover it. A sixth row-content case (value bit outside mask in byte 0) was added for M073. The sanitizer stage mirrors `test_asan_driver_same_verdicts`, which the full suite always had. The ctypes path alone cannot see over-reads.

## 8. Parity: how wp1 could prove the hypervisor links the same object (D19)

D19 requires one patch-policy library in production and evaluation [source: D19]. The enforcement-parity proposal defines `build_hash` as H over "the artefact's executable code and read-only data as they sit in the image that runs", and S2 as "same build hash" [source]. A route that wp1 could take, cheapest first:

1. **One object, linked twice, never recompiled.** Build `patch_policy.o` and `rv_decode.o` once with the hypervisor's flags (Xvisor's `XV_FLAGS` plus `-ffreestanding`, already in wp1's `check-xvisor-flags` [source]). Combine them with `ld -r` into one `sq0pp.o`. The Xvisor link and the riscv64 `sq0-verify` (run under `qemu-riscv64`) both link that file. Record `sha256(sq0pp.o)`. This is evidence about the input to both links, not yet about the images.
2. **A self-contained, position-independent section.** Compile with `-ffunction-sections -fdata-sections`. In both linker scripts, place the library's `.text.*`, `.rodata.*` and `.srodata.*` in one output section, e.g. `.sq0pp`, delimited by `__sq0pp_start`/`__sq0pp_end`. Check `readelf -r sq0pp.o`: every relocation inside the library must resolve inside that section (PC-relative calls and `auipc` pairs between its own functions and its own rodata). The section's bytes are then the same in any image, whatever its load address. If any relocation points outside (libc, a global), the bytes differ per image, and the honest level is S1. That is wp1's T8 test [source].
3. **Hash the section in both images, from the outside.** `build_hash = SHA-256(bytes of .sq0pp)`, extracted from `vmm.elf` and from `sq0-verify`'s ELF with `objcopy -O binary --only-section=.sq0pp`. Equal hashes give S2 for the verifier's verdicts. For the running hypervisor, the Gate 1 harness can read `[__sq0pp_start, __sq0pp_end)` from guest-physical or hypervisor memory through the QEMU gdbstub (proposal §3.2 already reads the policy table this way), and hash it itself. That does not depend on the hypervisor reporting its own hash. The hypervisor's self-report in the manifest is then corroboration only. An unkeyed hash read by an independent party detects a wrong build. It does not defend against a party that can alter both the image and the harness's view (shared QEMU, proposal §3.4).
4. **Then the corpus, through the production path (S3).** Replay this module's corpus (`fuzz-main.corpus`, 100k frames, SHA-256 `9122b1ea…`) through `sq0-verify` built from the S2 object. Its verdict-stream SHA-256 must equal `c6c6dca4…9636e8e` (§4), the value the host `.so` and our riscv64 build already give. `pp_driver.c` reads the same frame format and can be linked against wp1's object directly.

The harness side of step 3 is small: an ELF section reader and the gdbstub memory read that `rsp.py` already has. It needs wp1 to provide the section and the two symbols (ask A2 in the proposal).

## 9. Independence

The fault model is *the library departs from its header*, by misreading the layout, the row rule, the length rule or the no-op class. Against it, the judge's independence rests on evidence:

- **No shared code.** The record layouts (`layout.py`), the oracle and the RV64GC length rule, classifier and encoder (`rv.py`) were written from the header text and the ISA manual. `rv_decode.c`, the tests under `core/tests/` and `gen_ids.py`'s compiler were not used. `patch_policy.c` was read (to build it, and to analyse G1–G4 and mutants). That reading informed the characterisation tests in G1, not the oracle's conformance rules. It was read before the oracle was written, so exposure to wp1's own reading of the header cannot be excluded [reasoned]. To limit it, each oracle rule is tied to a header sentence (`oracle.py`, `layout.REASON_DOC`), and the five row-content checks learnt from the implementation are kept apart from conformance (`row_content` flags).
- **That exposure did happen, and it was undeclared until review `patch-policy-suite`.** Two oracle rules restated the implementation or the identifier's name, not the header:
  - PATCH_CLASS was placed where `patch_policy.c` runs its step 6 (S5).
  - "ACCEPT may not carry RULE_NONE" was inferred from the name `SQ0_PP_RULE_NONE` (S4).

  The audit after the review found four more gates shaped by the library's order (§5.3). All six are corrected, and the oracle now states its rule: a condition on the bytes its sentence names, evaluated whenever they are present. This is evidence about how a judge picks up its subject's reading even with a rule against it. The review found it by reading the oracle against the header sentence by sentence, not by any test. The same could still hold for a reading nobody has compared yet [reasoned].
- **The kill inputs K120a/b and K036a/b were written after the review's analysis of `patch_policy.c` line 139.** They are implementation-informed inputs, as the boundary cases were. They are still judged by the header-text oracle, so a kill means a header departure. But they were chosen to kill known survivors, which bears on the kill rate in §7.
- **Shared dependencies that remain:** the ISA manual (read by both sides; a shared misreading would pass); GNU binutils (wp1's `t_asvec` and our `test_encoder_matches_gas` both trust `as`); gcc 13.3.0 (it compiles both the library and the ASan/driver builds); the header text (if it is wrong, both conform to the same wrong text); the authoring model family (both sides were written by Claude sessions).
- **Measured evidence of detection power** is the mutation check in §7, and the 28 hand-planted defects of review `patch-policy-suite` §2.3, re-judged in §7. There is no measured failure-correlation evidence between the two decoders beyond agreement on the sweeps.

## 10. Reproduce

```
cd implementation/harness
python3 -m pytest -q tests/test_patch_policy_conformance.py            # builds into $SQ0_PP_BUILD_DIR
PYTHONPATH=. python3 -m sq0h.gate1.patch_policy.build                  # build + provenance.json only
PYTHONPATH=. python3 -m sq0h.gate1.patch_policy.fuzz --lib <build-dir>/host/libsq0pp.so --n 100000
PYTHONPATH=. python3 -m sq0h.gate1.patch_policy.mutation --full --json <build-dir>/mutation.json
PYTHONPATH=. python3 -m sq0h.gate1.patch_policy.mutation --full-check <mutant .so>   # the whole file against one object
python3 -m pytest -q -o addopts="" tests/test_review_patch-policy-suite.py            # the review's reproducers
```

Same text with the `SQ0_PP_BUILD_DIR` default written as a neutral temporary directory (e.g. `/tmp/sq0-pp-build`) instead of the local session path; the rest of the line unchanged.
