# Review patch-policy-suite: adversarial review of the patch-policy conformance suite

- **Reviewer key:** `patch-policy-suite` (independent judge's sub-agent, exp-framework session). I did not write the suite.
- **Date:** 2026-12-02
- **Targets** `[source]`:
  - the suite on `ws/exp-framework` at HEAD 68caf44 (files unchanged since 4f5797a): `sq0h/gate1/patch_policy/` (`README.md`, `oracle.py`, `rv.py`, `layout.py`, `fuzz.py`, `mutation.py`, `cases.py`, `build.py`, `ffi.py`, `pp_driver.c`) and `tests/test_patch_policy_conformance.py`;
  - wp1's library, read only, at `ws/wp1` fa33e47: `implementation/supervisor/core/patch_policy.c`, `core/include/sq0_pp.h`, `core/policy_v0.txt`, `core/Makefile`, `core/README.md`, `hv-xvisor/build.sh`.
  - I did **not** read `riscv/rv_decode.c`, so the suite's `rv.py` keeps its independence from it. Defects in the length rule and the no-op class were planted at the call sites in `patch_policy.c`.
- **Reproducer:** `tests/test_review_patch-policy-suite.py`, with 10 tests. All 10 FAIL on the code above `[measured: python3 -m pytest -q -o addopts="" tests/test_review_patch-policy-suite.py → 10 failed in 24 s]`. Mutants are planted under pytest's `tmp_path` and never in the wp1 worktree.
- **Vehicle:** Python 3.13, gcc 13.3.0 (Ubuntu 13.3.0-6ubuntu2~24.04.1), x86-64 host, 4 vCPU, shared. Build directory `<build-dir>` (`SQ0_PP_BUILD_DIR`). Its host `.so` and objects have the hashes pinned in the suite. The baseline suite passes there: 23 passed in 36.4 s `[measured]`.
- **Scripts** were in a non-durable scratch directory (local path omitted). They are:
  - `planted.py`: the planted defects, judged by the suite's `mutation.quick_check` plus its sanitizer stage;
  - `ppplug.py`: a pytest plugin that runs the full test file against a planted `.so`;
  - `rejudge.py`: re-runs `quick_check` with a header-text variant of the oracle;
  - `fixsim.py`: simulates the suite fix.

  The reproducer test does not depend on them.

Killing planted defects measures the suite's power against those defect classes only. It does not show that wp1's library is free of defects. Every zero count below holds only for its own inputs.

## 0. Verdict

| Question | Answer |
|---|---|
| (1) The 10 "argued equivalent" mutants | 8 are equivalent: M078, M079, M080, M128, M147, M129, M131, M137. The arguments hold `[reasoned]`. M078 compiles to identical `.text`/`.rodata` `[computed]`. The other 7 gave 0 differing verdicts over the 100k corpus and the constructed cases (100,053 frames) `[measured]`. M145 and M146 are **not equivalent**. They change an observable output: on a table whose first matching row is rule 0 and a later matching row is rule 5, WRONG_REPLACEMENT names rule 5 instead of 0 `[measured]`. The header leaves that choice open (G4), so they belong with the characterisation group, not the equivalent group. |
| (1) The 8 "characterisation-only" mutants | 4 are correct: M073, M077 (a row that can never match), M094 and M104 (another true reason is returned). **M036 and M120 are refuted.** Each one admits a FALSE ACCEPT on a table the suite's own oracle accepts as input (S1, S2). M039 and M042 are characterisation under the header's text, but killable under the suite's own RULE_NONE reading, which no suite input ever exercises (S4). |
| (1) Planted defects that the operators cannot produce | I planted 28 (§2.3). They cover table parsing, endianness, off-by-one in row matching, length versus boundary, the no-op class and hidden state. The reduced check (`quick_check`, the instrument of README §7) killed 25. The full test file killed the other 3 (P21, P34, P35). Two kills are fragile: P02 died at fuzz draw 14,523 of 20,000, and P37 only through CPython reusing buffer addresses. |
| (2) Oracle independence | **Partly a re-statement of `patch_policy.c`.** PATCH_CLASS is documented as a condition on the replacement bytes alone. The oracle makes it true only after a matching row has an equal patch, which is where the library performs its step 6 (S5). A header-conformant library that checks the class first is "killed": 4 of 23 tests fail, and 8,878 of 100,000 fuzz draws are flagged. Other shared readings are declared in the README: the no-op set and the length rule come from wp1's DESIGN.md and `patch_policy.c`'s comment, and the five row-content checks come from the library. Only the PATCH_CLASS narrowing and the RULE_NONE reading are undeclared. |
| (3) P1, G1–G4 | **P1 confirmed** `[source]`, but its README reproducer does not reproduce it (§4.1). **G1 confirmed**, with a caveat on "reject more, never less". **G2 confirmed.** **G3:** the order is confirmed. Two of its claims are refuted: "deleting the LEN_MISMATCH check leaves the library conformant" (S1) and "the tests accept any true reason" (S5). **G4 confirmed.** |
| (4) "An ACCEPT may not carry RULE_NONE" | **Not supported by the header's text.** It is inferred from the identifier's name. A row's `u16 rule_index` is unrestricted, and an ACCEPT that names a 0xffff row satisfies "matching rule, or SQ0_PP_RULE_NONE". The oracle reports such an ACCEPT as "FALSE ACCEPT: header conditions not met", which is a decision-level claim the header does not support. No suite input exercises the reading (S4). |

**Findings (suite gaps unless marked)**

| # | Finding | Severity | Status |
|---|---|---|---|
| S1 | M120 (the LEN_MISMATCH `return` deleted) ACCEPTs a 2-byte `c.nop` for a 4-byte store, given a header-valid row whose 4-byte replacement is `01 00 00 00`. That replaces 2 of the trapping instruction's 4 bytes. Neither the reduced check nor the full file's oracle sees it: the full file fails only its reason-reachability assertions, with 0 oracle violations in 100k draws. README §7 calls M120 characterisation, and §5 G3 says the library stays conformant without the check | **missed false accept** (suite power; wp1's library has the check) | confirmed (1 test), not mitigated |
| S2 | M036 (`fl = row[5]` in table validation) drops the check that a row's patch_len equals its fault_len. The library then accepts a prefix of a longer row patch. The reduced check calls it characterisation. The full file's fuzz kills it in 2 of 100,000 draws, and only through an unrelated documented defect | **missed false accept** in the instrument that classified it | confirmed (1 test), not mitigated |
| S3 | M048's recorded kill rests only on the oracle's narrow PATCH_CLASS reading (S5). With PATCH_CLASS read as the header states it, the reduced check reports characterisation, although M048 is a real departure (the S2 input kills it) | kill counted for the wrong reason | confirmed (1 test), not mitigated |
| S4 | The RULE_NONE reading is labelled "FALSE ACCEPT" (a decision-level claim), is not entailed by the header, and is never exercised. M039 and M042 are therefore classified inconsistently with README §1 | wrong label; dead oracle rule | confirmed (1 test), not mitigated |
| S5 | The oracle's PATCH_CLASS condition follows `patch_policy.c`'s control flow, not the header. It rejects true reasons and so "kills" a header-conformant reordering (ALT1). The `cases.py` cases "WRONG_REPLACEMENT/addi x1" and ".../HINT addi x0,x1,0" are labelled pure but are not | **false departures against a conformant library** (independence) | confirmed (5 tests), not mitigated |
| N1 | The oracle makes PATCH_LEN true for `patch_len` 6 even when the bytes are exactly one 48-bit instruction under the suite's own length-rule reading. The oracle is looser than the header on a reason that is never alone | nit | confirmed (1 test), not mitigated |
| M1 | README §7 classifies survivors of the *reduced* check without running the full file. M036 (oracle kill), P21, P34 and P35 are killed only by the full file | method | `[measured]`, no test |
| P1 (wp1) | The header says the hypervisor core and `sq0-verify` "link the same patch_policy object". `hv-xvisor/build.sh` copies `patch_policy.c` into Xvisor's tree, which compiles its own copy | wp1 header text | confirmed `[source]` (1 test) |

**Corrected mutation figures** (§5). The README gives 141 of 141 killable mutants killed, with a one-sided lower bound of 0.979. Corrected:
- Under the header's text: 140 killed of 143 killable (0.979), two-sided 95 % Clopper–Pearson [0.940, 0.996], one-sided lower bound 0.947.
- Under the suite's own readings: 141 of 145 (0.972), [0.931, 0.992], lower bound 0.938.

Both describe only this population of one-operator mutants of `patch_policy.c`.

## 1. Method

- **Specification:** the text of `sq0_pp.h` at fa33e47 (91 lines) `[source]`. I accept the suite's two declared readings, the ISA length rule and the two canonical no-ops, and judge each further reading against the header's words.
- **Instrument under test:** `mutation.quick_check`, the "reduced version of the suite" behind README §7, and the full test file. The full file was run against a planted `.so` through `ppplug.py`, which replaces `build.build()` with the original provenance pointed at the planted object. riscv64 is skipped. The pinned hashes are the original's, so `test_build_and_hashes` passes and says nothing in those runs.
- **Mutant replays:** each was recompiled from `mutation.mutants()` into my build directory. Its source text was checked against the operator table in README §7.
- **Targeted kill inputs:** run through `ffi.PatchPolicyLib` and judged by the suite's own `oracle.violations`, with the original library as control.
- **Header-text oracle** (`rejudge.py`): the suite's oracle plus two readings taken from the header's words:
  - HT-1: PATCH_CLASS is true whenever the complete replacement is not a no-op;
  - HT-2: a 0xffff row may be the accepting row.

  Case purity is recomputed with it. On the original library, `quick_check` with this oracle finds no departure `[measured]`.
- **Intervals:** Clopper–Pearson at 95 %, from `sq0h.stats.proportion_ci`.

## 2. Attack 1: mutants, equivalence and characterisation

### 2.1 The 10 "argued equivalent" mutants

| Mutant | Change | Verdict | Evidence |
|---|---|---|---|
| M078 | `rows = 0` → 1 | equivalent | identical `.text`/`.rodata` at `-O2` `[computed]`. `rows` is written by `pp_policy_check` on the only path that reads it `[source l.91–93, 73]` |
| M079 | `matched_rule = -1` → −2 | equivalent | it is only compared with `< 0` and `>= 0` `[source l.136, 149]`; 0 of 100,053 verdicts differ `[measured]` |
| M080 | NULL `out` returns −2 | equivalent w.r.t. the header ("Any other return … REJECT") | `test_out_null_returns_nonzero` checks only `rc != 0` |
| M128, M147 | `same = 1` → 2 | equivalent | `same` is used only as `!same` `[source l.134, 142]`; 0 differ |
| M129, M131 | isa/target_class swapped in the row-match clause | equivalent | at l.129 `req[8] == req[9] == 1` (checked at l.107/109), and every validated row has `row[2] == 1` (l.62); 0 differ |
| M137 | `row[4]` → `row[5]` | equivalent | every validated row has `row[5] == row[4]` (l.64); 0 differ |
| M145, M146 | `matched_rule < 0` → `<= 0` / `< 1` | **not equivalent; characterisation** | table `[R(0, sw-mask, NOP4), R(5, sw-mask, NOP4)]`, request sw + `addi x1,x1,1`. Original: WRONG_REPLACEMENT rule 0. M145: rule 5 `[measured]`. Both conform (G4). The 100k corpus never draws such a table (0 differ), so the suite cannot see the change either way |

M129, M131 and M137 are equivalent only because of the library's row-content checks (row isa == RV64 and patch_len == fault_len). In a second-order mutant that also weakens those checks, they would not be equivalent. That is outside a one-operator campaign.

### 2.2 The 8 "characterisation" mutants

| Mutant | README claim | Verdict | Evidence |
|---|---|---|---|
| M073, M077 | value-outside-mask check weakened | **correct** | such a row can never match: `(f & m) == v` is impossible when `v` has a bit outside `m` |
| M094 | hdr.length > req_len → REQ_LENGTH | **correct** | REQ_LENGTH is also true, and no byte past `req_len` is read before l.106 |
| M104 | ISA deleted → NO_RULE | **correct** | every validated row is RV64 |
| M036 | row-content weakened | **refuted** | K036a: `P([R(9, 2, 0000, 0000, 01000000, patch_len=4)])`, `Q(c.sw, c.nop)` → M036 ACCEPTs rule 9. The oracle reports "FALSE ACCEPT" with true reasons POLICY_MALFORMED (row contents) and WRONG_REPLACEMENT. Original: POLICY_MALFORMED, conforms. Also K036b: `R(9, 4, sw-mask, sw-value, 1300, patch_len=2)` with `Q(sw, nop4)` `[measured]`. The full file kills M036 only in fuzz draws 34,874 and 67,368 of 100,000, through a mutated row with fault_len 0 whose mask bytes lie past its length (a documented defect) `[measured]` |
| M120 | precedence (LEN_MISMATCH deleted → WRONG_REPLACEMENT) | **refuted** | K120a: `P([R(9, 4, sw-mask, sw-value, 01000000)])`, `Q(sw, c.nop)` → M120 ACCEPTs rule 9: "FALSE ACCEPT" plus "replacement not a no-op of the fault's length". K120b: `R(9, 2, 0000, 0000, 1300)` with `Q(c.sw, nop4)` → ACCEPT. Original: LEN_MISMATCH on both `[measured]`. Both tables are well formed under the header and under the library's own row checks. The full file fails on M120 only in `test_each_reject_reason_reachable_and_true` and in the reachability assertion of the fuzz test (LEN_MISMATCH never returned). The fuzz itself has 0 oracle violations `[measured]` |
| M039, M042 | rule_index/isa row check weakened | characterisation under the header's text; **killable under the suite's own reading** | K039: `P([R(0xffff, 4, sw-mask, sw-value, NOP4)])`, GOOD → M039 ACCEPTs naming 0xffff, and the oracle reports "FALSE ACCEPT" `[measured]`. No suite input reaches this: the row-content case appends the 0xffff row after shipped row 0, which accepts GOOD first `[source: cases.py l.110, 117]`, and the fuzz draws rule indices from `randrange(0xFFFF)`, i.e. at most 0xfffe `[source: fuzz.py l.87]`. See S4 |

**Why the suite misses M120 and M036.** The library compares `patch[k]` with the row's patch for `k < pl`, where `pl` is the request's length `[source l.139]`. That is sound only while `pl == fl == row fault_len == row patch_len`. LEN_MISMATCH (l.119) and the row check `pl != fl` (l.64) are what keep it so. The suite's tables never pair a request of one length with a row patch whose first parcel is a no-op of the other length.
- In `match_all_policy`, the 2-byte row precedes the 4-byte row, and the 4-byte row's patch is `13 00 00 00`.
- The fuzz's random row patches would have to start with `01 00` (or be `13 00` for a 2-byte row). For random patch bytes that is about one draw in 65,536.

### 2.3 Planted defects

These are hand-written changes to a scratch copy of `patch_policy.c`, of kinds the four mutation operators cannot generate: field-width and endianness changes, named-constant changes (`SQ0_PP_REQ_HDR` is a macro, so the literal operator never touches it), changed loop bounds, dropped clauses and added state. Each was judged as README §7 judges a mutant: the reduced check, then the sanitizer stage. The survivors were then run through the full test file `[measured: planted.py, ppplug.py]`.

| ID | Class | Defect | Reduced check | Full file |
|---|---|---|---|---|
| P01 | row match | row fault_len not compared | killed: fuzz draw 37 (reason soundness) | — |
| P02 | row match | row target_class not compared | killed **late**: fuzz draw 14,523 of 20,000 | — |
| P15 | row match | ACCEPT names the first *matching* row's rule | killed: boundary "only the 64th row" | — |
| P16 | row match | stop at the first matching row | killed: same boundary case | — |
| P17 | off-by-one | mask compared over the first parcel only | killed: fuzz draw 46 | — |
| P18 | off-by-one | patch compared over the first parcel only | killed: fuzz draw 645 (reason soundness) | — |
| P03 | parsing | table total length read as u16 | killed: fuzz draw 3,086 | — |
| P04 | parsing | row size read as u16 | killed: fuzz draw 6,650 | — |
| P05 | parsing | request hdr.length read as u16 | killed: fuzz draw 183 | — |
| P06 | endianness | `rows` read big-endian | killed: reason case | — |
| P07 | endianness | the halves of a u32 swapped | killed: reason case | — |
| P08 | parsing | ACCEPT rule_index read as u8 | killed: fuzz draw 25 | — |
| P09 | endianness | ACCEPT rule_index read big-endian | killed: boundary case | — |
| P12 | parsing | value bytes past the length not checked | killed: fuzz draw 632 | — |
| P13 | parsing | mask bytes past the length not checked | killed: reason case | — |
| P14 | parsing | patch bytes past the length not checked | killed: reason case | — |
| P32 | off-by-one | past-length check stops before byte 3 | killed: fuzz draw 107 | — |
| P28 | parsing | only row 0 validated | killed: reason case | — |
| P34 | length | `policy_len` truncated to u32 | survived; sanitizer clean | killed: `test_u32_length_fields_against_size_t` |
| P35 | length | `req_len` truncated to u32 | survived; sanitizer clean | killed: same test |
| P10 | length/boundary | minimum request length 11, not 12 | killed: fuzz draw 41 (reason soundness) | — |
| P11 | length/boundary | minimum request length 8 | killed: fuzz draw 41 | — |
| P19 | length rule | a fault with a 48-bit prefix passes as 4 bytes | killed: reason case | — |
| P23 | length | REQ_LENGTH checks hdr.length only | killed: reason case | — |
| P36 | length/boundary | FAULT_LEN accepts a shorter first instruction | killed: reason case | — |
| P21 | no-op class | 4-byte HINT `addi x0,rs1,imm` treated as a no-op | survived; sanitizer clean | killed: `test_noop_class_is_canonical_whatever_the_table` |
| P22 | no-op class | `c.addi x0,imm` HINT treated as a no-op | killed: no-op-class sweep | — |
| P37 | hidden state | table validation cached by (pointer, length) | killed: fuzz draw 4,382, **incidentally** (CPython reused a buffer address for a mutated table of the same size) | — |

All 28 were killed: 25 by the reduced check and 28 by the full file. These were chosen by hand, not drawn from a population, so no rate is claimed. For the record, the 0 survivors of 28 would give a one-sided 95 % upper bound of 0.105 only for a population these 28 had been sampled from at random.

Two observations, neither a gap with a reproducer:
- **P02** relies on fuzz bit-flips that hit a row's target byte. No constructed case has a RAM request whose only otherwise-matching row is for another target class. One case would make this robust.
- **P37** is caught only because ctypes buffers happen to land at reused addresses. An explicit purity test would make the header's "pure function of the policy bytes and the request bytes" a tested property: the same address, bytes changed in place between calls.

### 2.4 Method finding M1: the reduced check under-reports kills

README §7 argues equivalence and characterisation for the survivors of `quick_check`, which omits several tests of the full file:
- `test_u32_length_fields_against_size_t`;
- the 4-byte HINT sweep of `test_noop_class_is_canonical_whatever_the_table`;
- `test_exhaustive_two_byte_replacements` and `test_every_isa_value`;
- 80 % of the fuzz draws.

M036 (an oracle kill at draws 34,874 and 67,368), P21, P34 and P35 are killed only by the full file. In the other direction, a failing reachability assertion in the full file (M120) is not a header departure. Survivors should be re-run against the full file, and the conformance failures separated from the reachability and characterisation failures, before a survivor is argued equivalent or characterised.

## 3. Attack 2: oracle independence

The fault model is the one in README §9: *the library departs from its header*. I compared each oracle condition with the header sentence it cites.

| Oracle element | Source of the reading | Finding |
|---|---|---|
| Record layouts, row rule, verdict layout (`layout.py`, `row_matches`, `row_patch_equal`) | header text | independent, no shared misreading found `[reasoned]`. Field widths and endianness are exercised by P03–P09 |
| REQ_LENGTH: `q.length != n or n != 12 + fl + pl` | the same parse as `patch_policy.c` l.105 | equivalent to the header's natural parse "hdr.length ≠ req_len or hdr.length ≠ 12 + fl + pl" `[reasoned: if L = n both reduce to n ≠ S; if L ≠ n both are true]` |
| **PATCH_CLASS**: added only in the `elif` after `equal` is non-empty (`oracle.py` l.156–161) | **`patch_policy.c` l.145–146 (step 6 runs only after a row matched with an equal patch)** | **S5.** The header: `SQ0_PP_R_PATCH_CLASS, /* replacement does not decode as a no-op */`, where "replacement" is the request's `patch_bytes` ("the proposed replacement", header l.21). The condition depends on the patch bytes alone. The oracle's `if/elif` chain makes NO_RULE, WRONG_REPLACEMENT and PATCH_CLASS mutually exclusive, which mirrors the library's loop rather than the header |
| **ACCEPT may not name 0xffff** (`oracle.py` l.163–166) | the identifier `SQ0_PP_RULE_NONE` | **S4**, see §5 |
| No-op = `13 00 00 00` or `01 00` | wp1 DESIGN.md §4 (the producer's own design document) | declared in README §1. It is stricter than "decodes as a no-op", which in the ISA manual's terms could include HINTs. A shared dependency by construction: if wp1's design intent changes, both sides move together. Recommendation to wp1: state the two encodings in the header (a doc gap of the same kind as G1) |
| "Exactly one instruction" = the ISA length rule | DESIGN.md §4 and `patch_policy.c`'s own comment | declared. It is a shared reading: if the header meant "a defined instruction", both sides would be wrong together. That is not testable here |
| Five row-content checks | `patch_policy.c` | declared, kept apart from conformance (`row_content`) |
| PATCH_LEN for `patch_len ∉ {2, 4}` | the oracle's own shortcut | **N1.** "Exactly one instruction of patch_len" is true for 6 bytes that form one 48-bit instruction, under the suite's own length-rule reading. The oracle adds PATCH_LEN anyway. LEN_MISMATCH always holds there, so no decision changes |

**Measured consequence of S5.** ALT1 is `patch_policy.c` with `if (pi.cls != RV_CL_NOP) return PP_REJECT(SQ0_PP_R_PATCH_CLASS);` moved before the allowlist loop. It is conformant under the header's text: with HT-1, `quick_check` reports characterisation (precedence only) `[measured]`. The suite reports it as a departure:
- `quick_check`: "killed" at the reason case "WRONG_REPLACEMENT/addi x1";
- the full file: 4 of 23 tests fail (`test_each_reject_reason_reachable_and_true`, `test_exhaustive_two_byte_replacements`, `test_four_byte_replacements`, `test_fuzz_no_accept_outside_table_no_crash`), and 8,878 of 100,000 fuzz draws are flagged "REJECT reason PATCH_CLASS does not hold" `[measured]`.

wp1's own comment calls the check "independently of the table", so this reordering is a plausible future change. The suite would then report false departures to wp1.

**Effect on the recorded kills** `[measured: rejudge.py over the 139 recorded oracle kills]`. With HT-1 and HT-2, 138 of 139 remain killed. The exception is M048 (S3). Its recorded kill was "REJECT reason PATCH_CLASS does not hold (… WRONG_REPLACEMENT)" at fuzz draw 5,964. Yet M048 is a real departure: K036a makes it ACCEPT, which is reported under both oracles. No recorded kill rests on HT-2 (the RULE_NONE reading).

**`cases.py` purity.** Under the header's text, "WRONG_REPLACEMENT/addi x1" and "WRONG_REPLACEMENT/HINT addi x0,x1,0" have two true reasons: WRONG_REPLACEMENT and PATCH_CLASS. `test_each_reject_reason_reachable_and_true` therefore asserts a precedence the header leaves open.

**What remains independent.** `rv.py` was written without `rv_decode.c` (I kept it that way). The layouts and the row rule come from the header text. The record of shared dependencies in README §9 is accurate, apart from the two undeclared readings above.

## 4. Attack 3: re-reproduction of P1 and G1–G4

All against fa33e47, with the original library built in my directory (same hashes as the pins).

### 4.1 P1: confirmed, but the README's reproducer does not reproduce it

- Header l.5–6: "The hypervisor core (sq0_sup_handle) and the host verifier (sq0-verify) link the same patch_policy object." `[source]`
- `core/Makefile` l.85–87: per architecture, `sq0-verify` links `$(BUILD)/<arch>/obj/patch_policy.o`, the same object as that architecture's `libsq0core.a` `[source]`. Within one build tree the claim holds for the library.
- `hv-xvisor/build.sh` l.36 and l.58–69 copies `patch_policy.c` into the Xvisor tree (`install -D … $t/$A/sq0_core/$f`), and Xvisor compiles it `[source]`. wp1's `core/README.md` says so as well: "the Xvisor build compiles its own copy with other flags … no S2 claim is made" `[source]`.

So the hypervisor's `sq0_sup_handle` and the host `sq0-verify` do not link one object. The README's reproducer, "`test_build_and_hashes` prints different host and riscv64 object hashes", cannot show this: objects for two ISAs always differ, and neither is the object inside `vmm.bin`. The decisive evidence is the source text above. `test_p1_header_same_object_claim_vs_xvisor_build` checks it and fails until the header's wording changes. The wording suggested in the README ("link objects built from this same source (parity level S1)") fits.

### 4.2 G1: confirmed, with a caveat

The library rejects five row contents that the header does not name `[source l.62–71]`:
- `rule_index == 0xffff`;
- row isa ≠ RV64;
- fault_len ∉ {2, 4};
- patch_len ≠ fault_len;
- a value bit outside the mask.

Each of the six `cases.row_content_cases` with GOOD gives POLICY_MALFORMED, and the oracle finds no departure `[measured]`.

The caveat concerns "All reject more, never less". That is true of the checks themselves. But the patch_len == fault_len check is load-bearing for the library's own comparison (l.139 compares over the request's length). Without it, the library accepts a prefix of a longer row patch (M036, M048). This strengthens G1's suggestion: the header should list these rules, because a table author and a re-implementer need them.

### 4.3 G2: confirmed

Shipped table, `GOOD[:19]` (hdr.length 20, 19 bytes): the library returns REQ_TRUNCATED, and the true reasons are {REQ_LENGTH, REQ_TRUNCATED} `[measured]`. Both comments are literally true there `[source: header l.60, l.63]`.

### 4.4 G3: order confirmed, two claims refuted

- **Order.** The library's order matches README §5 `[source l.86–151]`. All 12 non-pure cases return the reason that order predicts `[measured]`.
- **Refuted:** "deleting … the LEN_MISMATCH check … leaves the library conformant, because another true reason is reported instead". M120 admits a false ACCEPT (§2.2, S1). This sentence should not be relayed to wp1 as written: it invites removing a check that `patch_policy.c` needs.
- **Refuted:** "The tests accept any true reason (soundness)". They reject PATCH_CLASS whenever no equal row matches (S5).
- **Nuance:** "with any well-formed table, ISA … can never be the only true one" holds for tables that are well formed *by the library's row-content rules* (rows are RV64). It also holds in the oracle, because a non-RV64 row makes POLICY_MALFORMED (row contents) true. Under the header's documented rules alone, nothing makes it hold.

### 4.5 G4: confirmed

On the shipped table, sw with `addi x1,x1,1` gives WRONG_REPLACEMENT naming rule 0, the first matching row. A row replacing sw with `addi x1` gives PATCH_CLASS naming rule 5. sw with `c.nop` (LEN_MISMATCH) names NONE, although row 0 matches the fault. TARGET_CLASS names NONE when a row for that class matches `[measured]`. Rule 2 appears in two shipped rows `[source: policy_v0.txt]`. The oracle accepts any matching rule on a REJECT, which is all the header asks.

## 5. Attack 4: "an ACCEPT may not carry rule_index RULE_NONE"

**What the header says** `[source]`:
- `#define SQ0_PP_RULE_NONE 0xffffu` (l.53);
- the verdict field `uint16_t rule_index; /* matching rule, or SQ0_PP_RULE_NONE */` (l.80);
- the row layout `u16 rule_index`, with no restriction (l.27). The only row-content rules stated are pad = 0 and "bytes past the length are 0".

The header never says that 0xffff means "no matching rule", and never forbids 0xffff in a row.

**Reading.** An ACCEPT produced by a row whose rule_index is 0xffff reports that row's rule, and that is "matching rule". The disjunction "matching rule, or SQ0_PP_RULE_NONE" is satisfied twice over. The suite's reading ("the sentinel cannot be the reason to accept") is inferred from the identifier's name. It is plausible as design intent: wp1's library rejects such tables, and a caller that tests `rule_index == RULE_NONE` would be confused. But it is not entailed by the text. README §1 says the header "defines that value as the 'no matching rule' sentinel"; the header contains no such definition.

**Consequences in the suite:**
1. The oracle reports such an ACCEPT as "FALSE ACCEPT: header conditions not met", although the only true reason is the open "row contents" clause and every documented accept condition holds `[measured]`. If the reading is kept, it needs its own label (a rule_index finding), not a decision-level one.
2. No suite input reaches it, as §2.2 explains. The reading therefore changes no recorded result: no kill rests on it `[measured: rejudge]`. Yet README §7 classes M039 and M042, which it would kill, as characterisation. That contradicts README §1.
3. "It makes the oracle stricter, never looser" is true for decisions. But a stricter oracle is not the conservative choice for a conformance judge: it can report departures against a conformant library (S5 shows that cost for PATCH_CLASS).

**Recommendation.** Relay to wp1, as part of G1, that the header should state "rule_index ≠ SQ0_PP_RULE_NONE in every row" (the library already enforces it). Until then, the oracle should accept a 0xffff-row ACCEPT as conformant in decision and flag the rule_index separately. If the stricter reading is kept, add an input that exercises it.

## 6. Corrected mutation figures

Population: the 159 one-operator mutants of `patch_policy.c` from README §7. Instrument: `quick_check` plus the sanitizer stage, as recorded in `<build-dir>/mutation-v2.json`, which I read.

| Reading | Killed | Killable, not killed | Unkillable (equivalent + characterisation) | Kill rate among killable |
|---|---|---|---|---|
| README §7 | 141 | 0 | 18 | 141/141; lower bound 0.979 |
| Suite's own readings (RULE_NONE, narrow PATCH_CLASS) | 141 | 4: M036, M120, M039, M042 | 14: the 8 equivalent + M073, M077, M094, M104, M145, M146 | 141/145 = 0.972; two-sided 95 % [0.931, 0.992]; one-sided lower 0.938 |
| Header's text (HT-1, HT-2) | 140 (M048 not killed) | 3: M036, M120, M048 | 16: the above + M039, M042 | 140/143 = 0.979; [0.940, 0.996]; one-sided lower 0.947 |

All intervals are `[computed: stats.proportion_ci]`. They assume the mutants are exchangeable draws, which a mechanical operator set is not. They describe this mutant population only, not real defects, and not `rv_decode.c`.

If the suite adds the two inputs K120a and K036a, the reduced check kills M120, M036 and M048 (the last under HT-1 as well), and the original library still passes `[measured: fixsim.py]`.

## 7. What the reproducer asserts (tests/test_review_patch-policy-suite.py)

| Test | Fails now because | Passes when |
|---|---|---|
| `test_s1_len_mismatch_deletion_M120_is_killed` | the reduced check returns "characterisation" | the suite has an input like K120a |
| `test_s2_row_patch_len_unchecked_M036_is_killed` | the reduced check returns "characterisation" | the suite has an input like K036a |
| `test_s3_M048_killed_for_a_true_reason` | with HT-1 installed in the child, the reduced check returns "characterisation" | the same K036a-type input |
| `test_s4_rule_none_row_accept_is_not_a_false_accept` | the oracle says "FALSE ACCEPT" | the oracle accepts it, or flags the rule_index under another label |
| `test_s5_patch_class_true_for_any_non_noop_replacement` (3 cases) | PATCH_CLASS is missing from the true reasons | the oracle reads PATCH_CLASS as the header states it |
| `test_s5_header_conformant_reordering_is_not_killed` | ALT1 is "killed" | as above; `cases.py` must then mark the two WRONG_REPLACEMENT cases non-pure |
| `test_n1_patch_len_not_true_for_one_48_bit_instruction` | PATCH_LEN is among the true reasons | the oracle applies the length rule to 6-byte patches (or the README fixes "exactly one instruction" to 2/4 bytes for PATCH_LEN too, in which case rewrite this test) |
| `test_p1_header_same_object_claim_vs_xvisor_build` | header and `build.sh` disagree | wp1 changes the header's wording |

The S1–S3 and S5-ALT1 tests run `quick_check` in a child process. They take about 24 s together on this host, indicative only.

## 8. Not covered by this review

- `rv_decode.c` was neither read nor mutated, and the length-rule and no-op defects were planted at the call sites. A defect inside the decoder that shows only for encodings the sweeps do not reach is not covered. The 2-byte space is exhaustive in the sweeps; for 4 bytes, the low parcel is exhaustive under four upper halves.
- Second-order mutants (for example M129 combined with a weakened row isa check).
- riscv64 runs of planted defects (`qemu-riscv64` was skipped in the planted full-file runs).
- Concurrency, and adversarial table authors (README §6 says the same).

## 9. Reproduce

```
cd implementation/harness
python3 -m pytest -q -o addopts="" tests/test_review_patch-policy-suite.py         # 10 failed
SQ0_PP_BUILD_DIR=<build-dir> PYTHONPATH=. python3 -m sq0h.gate1.patch_policy.build
# planted defects, the full-file runs and the re-judging: scripts in the scratchpad (header of this file)
```
