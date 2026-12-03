# Candidate `synthesis`: context-free compact groups for `eca.xf`

| | |
|---|---|
| **What** | The economy panel's synthesis. A top-level `GROUP` record carries batch-local templates, selector columns, magnitude columns, lineage links, seeds and one payload. Every member expands to exactly one draft.2 inline `VALUE` |
| **Status** | Proposal for `eca.xf` draft.3. Nothing here is adopted. Type ids 22 to 29, error code 24 and the GROUP versions are provisional. Revised after two adversarial reviews (sec 14): every finding is fixed in this prototype or disputed with a measurement; none is independently verified yet |
| **Normative** | This file. `codec.py` implements it; where they disagree, this file wins and the disagreement is a bug |
| **Decisions** | D-formal-35 (economy without loss of meaning or extensibility), D-formal-28 (unknown non-critical elements forwarded; unknown critical elements stop dependants), D-formal-33 (authentication stated as guarantees, designed separately under `architecture/contracts/exchange-format/security/`) |
| **Files** | `codec.py` (`NAME`, `encode`, `encode_group`, `decode`, `decode_report`, `expand`, `groups`), `selftest.py`, `adversarial_test.py` (the four panel reviewers' corpora, adapted), `vectors.py` and `vectors.json` (conformance vectors), `review1_test.py` and `review2_test.py` (the second-round reviewers' tests, unchanged), `review_fixes_test.py` (evidence for the fixes and the disputes, sec 14), `ablation.py` (what `POW2` buys, group size, record-protection framing), this file |

The keywords MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119 and RFC 8174. "SPEC" means `architecture/contracts/exchange-format/SPEC.md` (draft.2).

## 0. Summary

**What it keeps from the panel.**
- **Normative expansion.** Each member expands to exactly one draft.2 `VALUE` (§2). Digests, requirement checks and verifiers see only that expansion.
- **Context-free scope.** All context ends with the top-level `GROUP`: no stream state and no `DEFS` dependence. Groups can be copied, reordered and archived alone.
- **The columns.** Batch-local templates; selector columns; one `PAYLOAD`; magnitude columns (`PLAIN`, `CONST` broadcast, `DICT`, packed `e8`) with exceptions; a per-member safe-to-ignore `SEEDS` column; a digest table (`DTAB`) for external lineage.
- **Compatibility.** Draft.2 inline streams stay valid. The encoder writes the draft.2 label when it emits no `GROUP`.

**What it rejects.**
- Every reader-side floating-point magnitude rule.
- Stream-level implicit context (ICX epochs).
- Nesting.

**What every panel reviewer found, fixed here.**
- Template and value `NOTE`s and unknown children survive byte for byte. Templates are copied verbatim, and `VEXT` carries the value-level children.
- Explicit empty lineage survives: an `INPUTS` shell with `k = 0`.
- **Sibling references are covered by the group digest.** The digest is over the ordered expansion. Reordering, dropping or duplicating a member is detected when it is accidental (§5).
- No nesting.
- **Bounded counts.** `n` is checked against the bytes present, and the expansion limit is a MUST with `E_LIMIT` (§7). All index arithmetic is bounded and checked before it is formed.
- **One canonical encoding** per group and GROUP version. The encoder freedoms are enumerated (§4.1), and every other alternative is rejected with `E_NONCANONICAL`.
- Normative error precedence (§3).
- `-0.0` and NaN magnitudes are rejected.
- No quadratic decode path (§7).

**What the second review round found, and what changed** (sec 14 has every finding, its evidence and its status):
- **CANON is frozen per GROUP version** (§4.4). The set of encoding alternatives (MAGS modes and their admissibility, the `POW2` parameter rule, `SEEDS` forms, the bit coding) belongs to the version on the wire. A new mode is a new GROUP version, so it can never make an archived group non-canonical.
- **The root covers every member's full expansion, seeds included**, and nothing else (§5.1). A reader whose `SEEDS` or `POW2` evaluation diverges gets `E_DIGEST`. Unknown safe-to-ignore GROUP children are outside the root, so relays that drop them keep an authenticated root.
- **`SEEDS` is strict inside a GROUP** (§2.6): every GROUP v1 reader knows it, so a failing `SEEDS` refuses the group instead of being skipped. Known draft.3 types that a GROUP does not allow are `E_UNEXPECTED`, even when safe-to-ignore (§1).
- **The encoder checks the producer's `DIGEST`** and sends a mismatching value inline, unchanged (§2.2).
- **Per-record refusal is specified** (§6.1) and implemented (`decode_report`).
- **The expansion limit is E ≤ 128·L**, with no additive allowance (§7).
- **The integer rule is specified shift-free** (§2.4): a 64-bit implementation never shifts by 64 or more.
- **`c*` comes from the first 16 eligible granules** (§4.2), so a reader proves `POW2` is not shorter in O(16) work where it does not apply.
- **Field-by-field precedence everywhere** in MAGS and SEL bodies (§3).
- **The safe-to-ignore twins of GROUP and VALUE are reserved** in draft.3 streams (§5.3): a one-bit header flip is loud.
- **Conformance vectors** (`vectors.json`, 120 rule vectors and 34 stream vectors), generated by this codec: a consistency check, not yet a blind second implementation.

**What is new.**
- An **integer-only magnitude rule**, `POW2`: `m_g = RU_mtype(2^c · max|x_g|)`, read from element bit patterns. For `e8` this is exactly the proposed `2^(E(max|x_g|) + c)` (§2.4). It is evaluated, measured, and checked for covert channels and ambiguity (§2.4, §8, §10).
- An unkeyed **group digest** (a Merkle root over the expansion). It detects accidental corruption, truncation inside a group, context confusion and reader divergence. It gives signatures, MACs and attestations one encoding-independent target (§5).

**The group digest alone gives no protection against a malicious intermediary.** Anyone who can rewrite a group can recompute its digest. `adversarial_test.py` section C does exactly that and is accepted. Authenticity needs the digest, or the record, to be protected by a signature, a MAC under a key the intermediary does not hold, an authenticated channel, or a copy obtained from a trusted source (D-formal-33).

**Results.** Metadata bytes per value, `bench.py --candidates synthesis`, re-run after the review fixes (2026-12-02). All ten workloads are lossless in every profile. The two ablation rows are written as measurement-only GROUP versions 232 and 240 (§4.4), whose two-byte version number adds one byte per group.

| profile | W1 | W2 | W3 | W4 | W5 | W6 | W7 | W8 | W9 | W10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **synthesis** (POW2 on every mtype) | 0.01 | 5.10 | 0.02 | 0.82 | 0.47 | 501.59 | 17.28 | 114.00 | 33.57 | 94.47 |
| synthesis, POW2 `e8` only (as first proposed; v232) | 8.01 | 13.10 | 0.02 | 2.87 | 0.47 | 501.60 | 17.30 | 114.00 | 41.57 | 94.97 |
| synthesis, POW2 off (v240) | 8.01 | 13.10 | 0.02 | 2.98 | 0.47 | 501.60 | 17.30 | 114.00 | 41.57 | 94.97 |
| xf-inline | 59.00 | 127.99 | 69.00 | 56.91 | 4061.04 | 1072.41 | 167.16 | 114.00 | 224.33 | 164.55 |
| xf-defs | 32.01 | 133.91 | 34.01 | 28.61 | 4028.09 | 1076.48 | 172.28 | 125.00 | 153.98 | 151.69 |
| inline+lzma | 2.69 | 27.75 | 0.41 | 3.28 | 12.30 | 368.08 | −71.52 | 2788.00 | 29.73 | 28.74 |

The four panel candidates are all LOSSY or CRASH on W9 and W10 under the strict harness (README). This candidate is the first to pass all ten.

## 1. Records

Type number = `id·4 + flags` (SPEC §2). Every record is version 1, except that a `GROUP`'s version names the frozen set of encoding alternatives it uses (§4.4). Id 31 stays GREASE.

| Id | Type | Name | Flags | Body | Allowed children (`*` repeatable) | Required | Allowed in |
|---|---|---|---|---|---|---|---|
| 22 | `0x58` | `GROUP` | must | `n:uv alg:uv root:bytes32`, then children | `REPR*`, `BOUND*`, `PROV*`, `VEXT*`, `DTAB`, `SEL*`, `MAGS*`, `LINKS`, `SEEDS`, `PAYLOAD` | `PAYLOAD`; ≥ 1 each of `REPR`, `BOUND`, `PROV` (§3) | top level of a draft.3 stream |
| 23 | `0x5C` | `VEXT` | must | struct, no fixed part | `DIGEST`, `NOTE*`, any safe-to-ignore record | at least one child | `GROUP` |
| 24 | `0x60` | `DTAB` | must | `k × bytes32`, k ≥ 1 | none | — | `GROUP` |
| 25 | `0x64` | `SEL` | must | `field:uv`, then `⌈n·w/8⌉` bytes | none | — | `GROUP` |
| 26 | `0x68` | `MAGS` | must | `tmpl:uv arr:uv mode:uv` + mode body | none | — | `GROUP` |
| 27 | `0x6C` | `LINKS` | must | for each lineage member: `k:uv`, then `k` item codes `:uv` | none | — | `GROUP` |
| 28 | `0x71` | `SEEDS` | ignorable, not copy-safe (as `SEED`); strict inside a `GROUP` (§2.6) | `form:uv` + form body | none | — | `GROUP` |
| 29 | `0x74` | `PAYLOAD` | must | blob: the members' `DATA` bodies, concatenated | — | — | `GROUP` |

New error code: **24 `E_NONCANONICAL`**. The group is valid content, but not the canonical encoding of it (§4).

**Numbering against the other draft.3 proposals.** The record-protection profile (`security/profile-record.md` §3) proposes type id 30 (`RP_REC`, `0x78`), ids from 64 upward, and error codes 20 to 23 (`E_AUTH`, `E_INCOMPLETE`, `E_PEER`, `E_STALE`). This design takes ids 22 to 29 and error code 24, so the two sets do not collide. Both leave the final assignment to draft.3 (profile-record OQ-R2).

**Column records have no child sequence.** Their body is exactly the fixed part, and trailing bytes are `E_LENGTH`. They extend only by new record types or new versions. So no child of a column can be lost: the shared-descriptors reviewer found `NOTE`s on such records parsed and discarded (B3).

**Children of a `GROUP` are classified strictly** against the draft.3 registry, which is frozen with GROUP v1 (a later registry does not change how a v1 group is read):
- an allowed type of a version other than 1 is `E_VERSION`, whether or not it is safe-to-ignore (`SEEDS` v2 included);
- a draft.3 type the `GROUP` does not allow is `E_UNEXPECTED`, whether or not it is safe-to-ignore (a `NOTE`, `SEED` or `VERIFIED` child of `GROUP`, for example);
- a body that fails its checks is an error, never a rule-8 skip (`SEEDS` included);
- only a type the draft.3 registry does not know is treated by SPEC §3 rule 3: must-understand is `E_UNKNOWN_CRITICAL`; safe-to-ignore is retained, reported by `groups()`, and outside the root (§5.1).

The reason: every reader of a GROUP v1 knows the draft.3 registry, so a known record that is misplaced, of another version or malformed can only be a writer error or a free-byte channel. Rule 8 exists so that readers that know a type and readers that do not agree (SPEC §3); inside a `GROUP` every reader knows it. Draft.2 records (templates, and value-level children in `VEXT`) keep draft.2's own rules 4, 5 and 8 unchanged.

**Templates are ordinary draft.2 records.** `REPR`, `BOUND` and `PROV` templates are the records a draft.2 `VALUE` would carry, byte for byte, children included. There are three constraints, each `E_DOMAIN` when the template has been parsed:
- a `BOUND` whose kind carries magnitudes has count 0. Its magnitudes come from `MAGS`;
- a `PROV`'s `INPUTS`, if present, has `n = 0`. It is the member's lineage slot, and the digests come from `LINKS`;
- a `PROV` holds no version-1 `SEED`. Seeds come from `SEEDS`. A skipped `SEED`-type record of another version is an ordinary retained child.

`REPR_REF`, `PROV_REF`, `DEFS` and `GROUP` are not allowed inside a `GROUP` (`E_UNEXPECTED`). Groups never see stream state.

**Child order** (by type number): templates `0x20`–`0x2C`, then `VEXT`, `DTAB`, `SEL`, `MAGS`, `LINKS`, `SEEDS`, `PAYLOAD`. So a streaming reader meets every template, then the selectors, before any column that depends on the selection.

**Stream grammar (draft.3).**
- A file stream is `HELLO (DEFS | VALUE | GROUP | ERROR | skipped)*`. A session stream allows `GROUP` wherever it allows `VALUE`.
- `GROUP` follows `VALUE`'s positional rule: `E_UNEXPECTED` before the version is fixed.
- Before the version is fixed, a draft.3 reader treats draft.3 types as known. A misplaced draft.3 record is then `E_UNEXPECTED`, never `E_UNKNOWN_CRITICAL` (scoped-groups D2, columnar D).
- In a stream labelled draft.1 or draft.2, the new types are unknown, as they are to a draft.2 reader: a `GROUP` is `E_UNKNOWN_CRITICAL`.
- **Reserved twins.** The safe-to-ignore twins of `GROUP` and `VALUE`, types `0x59`, `0x5B`, `0x0D` and `0x0F`, are never assigned in draft.3. At the top level of a stream labelled draft.3 they are `E_UNEXPECTED`, so a one-bit flip of a `GROUP` or `VALUE` type is loud (§5.3). In a draft.2-labelled stream a draft.3 reader skips them, as every draft.2 reader does.
- **GROUP versions.** A `GROUP` whose version the reader does not implement is `E_VERSION` (§4.4).
- Known draft.3 column types at top level, or inside a draft.2 record (for example `MAGS` in a `VALUE`'s `BOUND`), are `E_UNEXPECTED`. `SEEDS` there is skipped, since it is safe-to-ignore.

## 2. Expansion (normative)

### 2.1 Members and selection

- **The lists.** A `GROUP` has four lists, filled in wire order:
  - R, its `REPR` templates;
  - B, its `BOUND` templates;
  - P, its `PROV` templates;
  - X, its `VEXT` templates.
- **List sizes.** L₀ = |R|, L₁ = |B|, L₂ = |P| and L₃ = |X| + 1. Field 3 has the extra choice 0, "no value-level children".
- **Selection.** Member j (0 ≤ j < n) has selection s_f(j) for each field f.
  - It is read from the `SEL` record for f, LSB-first in w = bitlen(L_f − 1) bits per member.
  - A `SEL` record is present iff L_f ≥ 2. With no `SEL`, s_f(j) = 0.
- **Templates.** Member j uses R[s₀(j)], B[s₁(j)] and P[s₂(j)], and X[s₃(j) − 1] if s₃(j) ≥ 1.
- **Data.** d_j = data_size(R[s₀(j)]) (SPEC §6.2). Member j's `DATA` body is the slice of `PAYLOAD` at offset d₀ + … + d_{j−1}, of length d_j.
- **Granules.** g_j is member j's granule count under its bound template:
  - 0 when the kind carries no magnitudes;
  - 2 for backward sense;
  - otherwise SPEC §6.4's count for its shape and granularity.

### 2.2 The expanded value

The **expansion** X_j of member j is the draft.2 `VALUE` record whose children, sorted by type number (stably), are:
1. **`REPR`**: R[s₀(j)], byte for byte.
2. **`BOUND`**: B[s₁(j)] with count g_j.
   - Layout: its fixed part up to count; `uv(g_j)`; the g_j magnitudes of array 0; the fixed fields after count (`delta scope` or `family corr`); for `dist.moments`, the g_j magnitudes of array 1; then the template's child records unchanged.
   - This is the SPEC §6.4 layout with the magnitudes put back.
3. **`PROV`**: P[s₂(j)]. If it has an `INPUTS` shell, the shell becomes `INPUTS` with `n = k_j` and the k_j digests of §2.5, followed by the shell's children unchanged. If `SEEDS` gives member j a seed, a `SEED` record holding it is added. The children are re-sorted by type.
4. **`DATA`**: member j's slice of `PAYLOAD`.
5. **`DIGEST`**, if X[s₃(j) − 1] holds a `DIGEST` shell. Its 32-byte field is the SPEC §6.6 digest of member j: SHA-256 over the critical-only `REPR` and the `DATA` record. The shell's children are kept.
6. **The other children** of X[s₃(j) − 1] (`NOTE`s, unknown and skipped records), byte for byte.

**`DIGEST` inside a group is a derived field.** The wire carries only a shell; every reader computes the field from `REPR` and `DATA`, so a grouped value can never show a stale digest. Therefore:
- an encoder MUST check each input value's `DIGEST` against SPEC §6.6, and MUST NOT make a value whose `DIGEST` does not match a group member. It sends that value inline, unchanged, so every reader refuses it with `E_DIGEST` exactly as in draft.2. `codec.encode` does this; `codec.canon` raises for such a member (review 1, R8);
- the end-to-end check that a producer's `DIGEST` gives runs to the group encoder, which performs it. From the encoder on, accidental faults are the root's job (§5.2), and deliberate modification by an intermediary needs a D-formal-33 profile: the root and `DIGEST` are both unkeyed.

The group digest covers X_j whole, seeds included (§5.1). (The first draft covered a "core expansion" K_j without `SEEDS` contributions; review 2 showed that a reader that expanded `SEEDS` differently then saw the same root and a silently different value. K_j is withdrawn.)

X_j is a canonical draft.2 `VALUE`. Every member of a valid group satisfies SPEC §4.3. `selftest.py` §1 and `adversarial_test.py` §A check that X_j is byte-identical to the reference encoder's inline record of the source value, on W1–W10 and on every reviewer corpus, under five encoder policies.

### 2.3 Magnitude columns

- **Columns.** For a bound template t, G(t) = Σ g_j over its members, in member order. A template with magnitudes and G(t) ≥ 1 has one `MAGS` record per array a: a = 0, plus a = 1 for `dist.moments`.
- **Splitting.** The record gives G(t) magnitudes of the template's mtype. They are split in member order, g_j each.
- **No `MAGS` when there is nothing to give.** A `MAGS` for a template with G(t) = 0, or for a kind without magnitudes, is `E_DOMAIN`. So the zero-granule ambiguity scoped-groups had (its blocker) cannot arise.

The modes (`ms` = the mtype's size):

| mode | body | value of granule i |
|---|---|---|
| 0 `PLAIN` | G × `m:mtype` | the i-th magnitude |
| 1 `CONST` | `m:mtype`, exceptions | m, or the exception at i |
| 2 `DICT` | `k:uv` (2 ≤ k ≤ min(G, 2¹⁶)), k ascending distinct magnitudes, then G indices of bitlen(k−1) bits | dict[index_i] |
| 3 `E8PACK` (`e8` only) | `base:byte`, `w:uv` (1 ≤ w ≤ 8), G offsets of w bits | base + offset_i (≤ 255) |
| 4 `POW2` | `c:zigzag-uv` (\|c\| ≤ 4096), exceptions | RU_mtype(2^c · M_i) (§2.4), or the exception at i |

**Exceptions** are `count:uv`, then `(gap:uv m:mtype) × count`.
- Positions are formed as `p = next + gap`, where `next` is 0 at first and then the previous position + 1.
- A reader MUST check `gap < G − next` **before** adding (`E_SHAPE`). An implementation in 64-bit integers therefore never overflows. The shared-descriptors reviewer's `2⁶⁴ − 3` gap (B5) is rejected, and `selftest.py` §5 has it as a vector.

**Magnitudes.** Every magnitude in a `MAGS` body satisfies SPEC §6.4: not NaN, sign bit clear (`E_DOMAIN`). So `-0.0` is rejected. Bit strings are packed LSB-first with zero padding (non-zero padding is `E_DOMAIN`).

### 2.4 `POW2`: the integer-only rule

**Definition.** For granule i of member j, with element format F (`f64` (11, 1023, 52), `f32` (8, 127, 23), `f16` (5, 15, 10), `bf16` (8, 127, 7): exponent bits, bias, mantissa bits):
1. Take each element's bit pattern with the sign bit cleared, as an unsigned integer.
2. If any element of the granule has an all-ones exponent field (±∞ or NaN), the magnitude is **+∞**.
3. Otherwise let A be the largest of those integers. IEEE order equals unsigned order for non-negative patterns, so A is max|x|.
   - If A = 0 (all zero, or the granule is empty), the magnitude is **0**. This is the stated minimum.
4. Otherwise A denotes the exact dyadic value mant · 2^exp:
   - with exponent field e and mantissa field m, a normal value has mant = 2^p + m and exp = e − bias − p;
   - a subnormal has mant = m and exp = 1 − bias − p.
5. The magnitude is **RU_mtype(2^c · mant · 2^exp)**: the least value of the mtype that is ≥ that exact real (SPEC §6.4's rounding rule, uncertainty Rule 7.2). For `e8`, with value v = mant · 2^(exp+c):
   - k = ⌈log₂ v⌉ + 127, computed as bitlen(mant) − 1 + exp + c, plus 1 unless mant is a power of two;
   - code 1 if k < 1, code 255 if k > 254, else k.
   - For the `f` mtypes the same exact value is rounded upward into the format, with the subnormal quantum 2^(emin−p) below the least normal and +∞ above the largest finite value. `codec.ru_scaled` is the reference pseudo-code: 40 lines of shifts and comparisons.
6. **Shift-free evaluation (normative).** Let L = bitlen(mant) (L ≤ 53 for every element format), e = exp + c, E = L − 1 + e, and (w, bias, p) the mtype's format, emin = 1 − bias, emax = 2^w − 2 − bias.
   - E > emax: +∞.
   - E ≥ emin (normal result): s = L − (p + 1). If s > 0: q = ⌈mant / 2^s⌉ (mant >> s, plus 1 if any of the s low bits is set); if q = 2^(p+1), then q = 2^p and E = E + 1 (+∞ if E > emax). If s ≤ 0: q = mant << −s. Result (E + bias) << p | (q − 2^p).
   - E < emin (subnormal result): s = (emin − p) − e. **If s ≥ L, the result is 1** (the least subnormal: 0 < value < one quantum), and no shift by s is performed; s can reach 5,146. Otherwise q = ⌈mant / 2^s⌉ for s > 0, or mant << −s for s ≤ 0, and the result is q (q = 2^p is the least normal, encoded correctly).
   - With the guard, every shift count is below 54 and every intermediate fits in 64 bits, so a C, Java, Rust or Go implementation needs no wider integer and no shift by a count ≥ its width. Without it, a 64-bit port with masked shifts was wrong on 19,237 of 100,000 random cases (review 2, R2: C makes such a shift undefined behaviour; x86, Java and Rust release builds mask the count).
   - `selftest.py` §10 checks a 64-bit port that asserts every shift < 64 against `codec.ru_scaled` on 100,000 random cases plus the boundaries s = 52, 53, 54, 63, 64, 65, 1000 and 5,146 for every element format and `f` mtype: 0 differ. `review_fixes_test.py` adds the guard to the reviewer's own masked-shift port: 0 of the reviewer's 100,000 cases differ, and the reviewer's end-to-end case is accepted by, and written byte-identically by, the guarded port. `vectors.json` holds 120 rule vectors at these boundaries.

**For `e8`, this is the proposed rule** m_g = 2^(E(max|x_g|) + c) with E the **ceiling** binary exponent.
- The ceiling makes `RU_e8(2^c·|x|)` exact even when |x| is an exact power of two. With the floor (the "unbiased exponent"), such elements would need an exception each.
- Measured: the floor rule with c + 1 gives the same magnitudes except at granules whose max|x| is an exact power of two. There are none among the finite non-zero granules of W1–W7, W1e8, W5abs and W6p2, and 300 of 6,000 in W9. So the choice costs nothing on the benchmark; it matters for data with integer-valued or power-of-two elements. The ceiling is chosen because it is what SPEC §6.4's upward rounding of u·|x| produces when u is a power of two.
- The floor read from the exponent field alone would also be wrong for subnormal elements, which all share one exponent field. The definition above takes the exponent from the exact dyadic value, so subnormals are exact.
- Non-finite gives +∞, zero gives 0, and codes clamp to 1…254 and 255, exactly as SPEC §6.4 rounds.

**Admissibility.**
- `POW2` needs forward sense and a float etype for **every** member of the template (`E_DOMAIN`). Integer and `trit5` etypes are excluded: with `AFFINE`, the stored integer is not the denoted value.
- This admissibility is part of GROUP v1's frozen definition (§4.4). The ablation's counterfactual versions make `POW2` inadmissible for every mtype (v240, `SYN_POW2=off`) or for every mtype except `e8` (v232, `SYN_POW2=e8`).

**No floating point in the reader.**
- The rule uses integer comparisons, shifts and additions on bit patterns. It has no multiply-add, so FMA contraction cannot change it. It never loads an element into a floating-point register, so DAZ/FTZ cannot. Its one rounding is defined exactly, so float32 narrowing cannot.
- A reader MUST NOT evaluate it in floating point.
- `adversarial_test.py` §D measures a non-conforming float reader (binary64 `|x|·2^c`, then RN into the mtype):
  - it is exact on all 367,106 evaluations where the mtype is at least as wide as the element format and nothing underflows;
  - it is wrong on 385 of 1,035 narrowing evaluations and on 1,910 of 2,409 underflowing ones;
  - a DAZ reader is wrong on every evaluation with a subnormal element (970 of 970).
- So the integer definition and conformance vectors at narrowing, subnormal and underflow boundaries are load-bearing.
- **The root makes such a reader fail loudly.** The group root (§5) covers the expanded magnitudes, so a reader that evaluates `POW2` differently from the writer computes a different root and reports `E_DIGEST`. `adversarial_test.py` "D float reader + root" decodes conforming `POW2` groups with a float reader (narrowing into `f32` and into `f16`) and with a DAZ reader (subnormal `f32` elements, `e8`): all three are refused with `E_DIGEST`, and the case where the float path is exact (`f64` into `f64`) is accepted. The divergence becomes an interoperability failure, not a wrong bound. This holds only for a reader that checks the root, which is a MUST (§3 step 7). It is the root's accidental-fault function (§5.2); it does nothing against a writer that lies.
- `selftest.py` §3 checks `ru_scaled` against an independent reference (Fractions plus binary search over bit patterns) on 20,000 random cases: 0 mismatches. Review 2 (R1) re-derived it against three independent oracles over about 6 million evaluations, every `f16` and `bf16` pattern included: 0 disagreements, re-run after the guard was added. A zero count bounds the disagreement rate for that input distribution only (one-sided 95 % bound about 3/n); exactness is a proof claim about the definition, conditional on a correct implementation, not something the counts establish.

**What `c` is.** An encoding device, like a dictionary index. A consumer MUST NOT read it as the producer's error model, or apply it to anything but the magnitudes it expands to.

### 2.5 Lineage: `DTAB` and `LINKS`

**Lineage members.** A member whose `PROV` template has an `INPUTS` shell is a *lineage member*. `LINKS` gives each lineage member, in member order, `k:uv` and k item codes:
- code `2i` is **sibling** i (0 ≤ i < n, else `E_REF`). It expands to sibling i's SPEC §6.6 digest. Forward, self and cyclic references are allowed, because a digest covers only `REPR` and `DATA`, which never depend on lineage;
- code `2i + 1` is `DTAB[i]` (`E_REF` if i ≥ k).

**Bounded parsing.** k is count-checked against the bytes remaining (SPEC §4.2, s = 1, `E_TRUNCATED`). Codes are compared after a shift, so nothing overflows. `LINKS` is present iff some member is a lineage member.

**No reference leaves its `GROUP`.** Cross-group and external inputs are literal digests in `DTAB`. That is the price of context freedom, measured in §6.

### 2.6 `SEEDS`

Forms (frozen with GROUP v1, §4.4):
- **0, explicit**: per member, `uv(0)` (no seed) or `uv(len+1)` followed by the seed;
- **1, counter**: `w:uv` (1 ≤ w ≤ 32) and `start:w bytes`. Member j's seed is (start + j) mod 2^(8w), as **arbitrary-width big-endian addition**: the carry propagates through all w bytes. A reader that keeps the counter in a 64-bit integer is wrong for w > 8 (review 2, R3b), and gets `E_DIGEST`, because the root covers seeds (§5.1);
- **2, constant**: `len:uv`, then the seed, which every member gets.

**Strict inside a GROUP.** `SEEDS` keeps the flags of `SEED` (safe-to-ignore, not copy-safe), which govern it outside a group (a stray `SEEDS` at the top level or in a draft.2 record is skipped). Inside a GROUP every reader knows it, so:
- a failing check is a group error, never a rule-8 skip: an unknown form or w out of range is `E_DOMAIN`, a field past the record is `E_TRUNCATED`, trailing bytes are `E_LENGTH`;
- a seed for a member whose `PROV` template holds a `SEED`-type record (of any version) is `E_DUPLICATE`: the expansion would hold two (columnar G-expansion-invalid);
- a version other than 1 is `E_VERSION`;
- a `SEEDS` not in its canonical form (§4.2, step 5) is `E_NONCANONICAL` (§3, step 8).

The first draft skipped a failing `SEEDS` under rule 8 and covered it only by its bytes. Review 2 showed both halves were silent: a writer that tested the counter form before the constant form lost a one-member group's seed with no error at any reader (R3a), and two readers could expand different seeds under one root (R3b). Both are now refused: `E_NONCANONICAL` for R3a, and `E_DIGEST` in the reader that diverges for R3b (`review_fixes_test.py`).

### 2.7 What consumers see

- **Consumers.** A digest, signature, requirement check, verifier or acceptance policy MUST operate on X_j.
- **Grouping asserts nothing.** Members that share a bound template still carry one bound each, about that member only. A shared `prob.abs … joint` is joint over that value's granules, never across members.
- **Shortcuts.** An implementation MAY check a requirement per template as an optimisation, because expansion copies template fields verbatim. Magnitudes MUST be expanded, or computed exactly, before they are compared with a requirement.

## 3. Decoding order and error precedence (normative)

A reader MUST check in this order and report the first failure. `selftest.py` §5 has one single-fault vector for every row (75 cases). `adversarial_test.py` §D checks the precedence pairs, and `vectors.json` (M01–M14) has two-fault vectors for every MAGS mode and for `SEL`.

**Every body is read field by field** (SPEC §4 rule 1). A field's domain is checked as it is read. A count read from the wire is checked against the bytes remaining at once (SPEC §4.2, `E_TRUNCATED`). A field that runs past the end of its record is `E_TRUNCATED` where it runs out, including fixed-size runs whose count is implied (`PLAIN`'s G magnitudes, packed selectors, `DICT` indices, `E8PACK` offsets). Packed values are checked in order as they are read; then the padding bits of the last byte (`E_DOMAIN`); then bytes after the last field (`E_LENGTH`). So the first faulty field in wire order decides the code, and a short body is `E_TRUNCATED` in every mode. (The first draft length-checked `PLAIN`, `DICT`, `E8PACK` and `SEL` bodies as a whole first, which contradicted this section: review 2, R6.)

1. **Top level.**
   - The `GROUP` header: type, version, length, as SPEC §4. A reserved twin (§1) is `E_UNEXPECTED`.
   - SPEC §3 rules 3–5; a `GROUP` version the reader does not implement is `E_VERSION` (§4.4); the positional rules (§1).
   - Body length > 2²⁶: `E_LIMIT`.
2. **Fixed part**, each field as read:
   - n = 0: `E_DOMAIN`;
   - n > 2²⁰: `E_LIMIT`;
   - **n > bytes remaining in the body: `E_LIMIT`**;
   - alg ≠ 1: `E_DOMAIN`;
   - root short: `E_TRUNCATED`.
3. **Children, in wire order.** For each child:
   - its header, then rules 1–5 with the draft.3 registry, strictly (§1: `E_ORDER`, `E_DUPLICATE`, `E_UNKNOWN_CRITICAL`, `E_UNEXPECTED`, `E_VERSION`);
   - then, if this is the first child whose type exceeds `SEL`'s (`0x64`), skipped or not, **resolution** (step 4);
   - then its body:
     - **Templates.** The draft.2 record's own checks (SPEC §4, with draft.3 types reported as `E_UNEXPECTED`). Then the template constraints of §1 (`E_DOMAIN`). Then a byte-identical repeat within its list (`E_DUPLICATE`, by hash set).
     - **`VEXT`.** Its child rules; a `DIGEST` shell not all zero (`E_DOMAIN`); no children (`E_DOMAIN`); a repeat (`E_DUPLICATE`).
     - **`DTAB`.** Empty (`E_DOMAIN`); length not a multiple of 32 (`E_LENGTH`); repeated entries (`E_DUPLICATE`).
     - **`SEL`.** field > 3 (`E_DOMAIN`); fields not strictly increasing (`E_ORDER`, or `E_DUPLICATE` if equal); L_f < 2 (`E_DOMAIN`); the n indices in member order, each ≥ L_f is `E_REF`, a run past the record `E_TRUNCATED`; non-zero padding (`E_DOMAIN`); trailing bytes (`E_LENGTH`).
     - **`MAGS`.**
       - The header: tmpl ≥ |B| (`E_REF`); the kind has no magnitudes (`E_DOMAIN`); arr out of range (`E_DOMAIN`); (tmpl, arr) not strictly increasing (`E_ORDER`, `E_DUPLICATE`); G(tmpl) = 0 (`E_DOMAIN`).
       - The mode: unknown, `E8PACK` on a non-`e8` mtype, or `POW2` not admissible (`E_DOMAIN`).
       - The mode body, field by field:
         - `PLAIN`: the G magnitudes in order (NaN or sign bit: `E_DOMAIN`; past the record: `E_TRUNCATED`).
         - `CONST`: the magnitude (`E_DOMAIN`, `E_TRUNCATED`); the exception count (`E_TRUNCATED` if count × (1 + ms) exceeds the bytes left); each exception's gap (`E_SHAPE` if gap ≥ G − next, checked before adding), then its magnitude.
         - `DICT`: k (`E_DOMAIN` unless 2 ≤ k ≤ min(G, 2¹⁶)); count check (`E_TRUNCATED`); the k entries in order (`E_DOMAIN`, `E_ORDER` if not ascending); the G indices in order (`E_REF`, `E_TRUNCATED`); padding (`E_DOMAIN`).
         - `E8PACK`: base (`E_TRUNCATED`); w (`E_DOMAIN` unless 1 ≤ w ≤ 8); the G offsets in order (base + offset > 255: `E_DOMAIN`; `E_TRUNCATED`); padding (`E_DOMAIN`).
         - `POW2`: c (`E_DOMAIN` if |c| > 4096); exceptions as for `CONST`.
         - Then, for every mode, bytes after the body (`E_LENGTH`).
     - **`LINKS`.** No lineage member (`E_DOMAIN`); counts (`E_TRUNCATED`); codes (`E_REF`); trailing bytes (`E_LENGTH`).
     - **`SEEDS`.** The form (`E_DOMAIN`); form 0: the n entries in member order (count check, then each length and seed: `E_TRUNCATED`); form 1: w (`E_DOMAIN`), start (`E_TRUNCATED`); form 2: length and seed (`E_TRUNCATED`); trailing bytes (`E_LENGTH`); then, in member order, a seed for a member whose `PROV` template holds a `SEED`-type record (`E_DUPLICATE`). Its canonical form is step 8.
     - **`PAYLOAD`.** Length ≠ Σ d_j (`E_LENGTH`).
4. **Resolution**, once, at the point step 3 names, or after the last child if none:
   - |R|, |B|, |P| ≥ 1, in that order (`E_MISSING`);
   - for f = 0…3 with L_f ≥ 2, its `SEL` present (`E_MISSING`);
   - then for each member j, in order:
     - backward sense needs op `linalg.solve` and tensor granularity (`E_DOMAIN`);
     - forward block rank must equal tensor rank (`E_SHAPE`);
     - d_j is added to the running Σ d, which must not exceed the body length (`E_TRUNCATED`, checked at each step, so it never overflows);
   - then G(t) per template.
5. **After the child sequence**:
   - `PAYLOAD` present (`E_MISSING`);
   - a `MAGS` for every (t, a) with G(t) ≥ 1, in template order (`E_MISSING`);
   - `LINKS` present if any lineage member (`E_MISSING`);
   - per member, the `trit5` domain and padding (`E_DOMAIN`, SPEC §6.3).
6. **Expansion size**: E = Σ |X_j| > min(128·L, 2²⁸) is `E_LIMIT`, where L is the body length. E is computed from sizes **before anything is materialised**. A reader may stop summing as soon as the limit is passed.
7. **Group digest**: the root of §5 ≠ the `root` field: `E_DIGEST`.
8. **Canonical form**: the group ≠ CANON_v(its expansion, its retained unknown safe-to-ignore children), where v is its version: `E_NONCANONICAL` (§4).

**Two readings closed.**
- *Resolution timing* (scoped-groups D1) is fixed as "after the child's header and rules 1–5, before its body". `adversarial_test.py` sg-D1 checks it.
- Because `E_NONCANONICAL` is the last stage, a reader may implement it by local checks or by re-encoding, as `codec.py` does. The result is the same.

## 4. Canonical form

### 4.1 Encoder freedoms (enumerated; nothing else is free)

- **F1, partition.** Which runs of the value sequence go into which `GROUP`, and which values are sent as inline draft.2 `VALUE`s instead. This is the same kind of freedom draft.2 already has between inline values and `DEFS`. It never changes any value, any digest, or the root of any given group.
  - An encoder MUST NOT emit a group that breaks a reader limit of §7: n ≤ 2²⁰, n ≤ the bytes after `n`, body ≤ 2²⁶ bytes, and the expansion limit. It partitions further, or sends values inline, instead. A single member always fits on the first two counts, and inline is always available.
  - `codec.py` checks all four (`group_fits`) and halves a run that fails. The first build of this codec checked only the expansion limit, and its encoder wrote groups of 100 or more zero-element members that its own reader refused with `E_LIMIT`: the scoped-groups blocker class. `selftest.py` §7 and `adversarial_test.py` "cb-F encoder" now cover it.
- **F2, draft.2's own freedoms** for inline values: `DEFS` references, the `HELLO` nonce.
  - **Reference annotations.** Children of `REPR_REF` and `PROV_REF` (`NOTE`s, skipped and unknown safe-to-ignore records) annotate the reference, not the value: they are outside the value's `DIGEST`, the harness's rich form excludes them, and an inline `REPR` or `PROV` has no position for them that keeps their meaning (a `SEED`-type child skipped on a `PROV_REF` would become the value's seed inside a `PROV`). A component that re-encodes a value, as a draft.2 inline `VALUE` or as a group member, drops them, as a draft.2 relay that resolves references already does. A component that must keep them forwards the draft.2 records unchanged (Rule 5.2): a draft.3 stream may carry `DEFS` and inline `VALUE`s, and `expand()` returns such a `VALUE` byte for byte, references unresolved (review 1, R1).
- **F3, the GROUP version** (§4.4). In this proposal there is one, v1; versions 232 and 240 exist only for the ablation. A writer that knows several versions chooses which one to write, as a draft.2 writer chooses the version label: a few bits per group, a channel of the same class as F1.
- **F4, unknown safe-to-ignore `GROUP` children**, as at draft.2's top level. They carry bytes by design (GREASE, future columns), they belong to no member, they are outside the root, and `groups()` reports them (`retained`). They are a free-byte channel invisible at the value level, of exactly the class draft.2 has with top-level skipped records; refusing them would break D-formal-28 refinement 1 and SPEC §2's GREASE (review 2, R5: disputed, sec 14).

Within a `GROUP` there is no other freedom. Given its version, its ordered members and its retained unknown safe-to-ignore children, its bytes are unique. Known draft.3 records in a GROUP that it does not allow, of another version or malformed, are refused (§1), so they are not a channel.

### 4.2 CANON (the one encoding)

CANON_v(members, retained) is defined as follows for GROUP v1; a version v differs only in the alternatives §4.4 lists. `codec.canon` implements it.
1. **Templates.**
   - Each member's `REPR` is its draft.2 `REPR` record.
   - Its `BOUND` is its draft.2 `BOUND` with count 0, and its `PROV` its draft.2 `PROV` with `INPUTS` emptied and `SEED` removed.
   - Its `VEXT` holds its value-level children and, if it has a `DIGEST`, a `DIGEST` shell with a zero digest. A member with no value-level children has no `VEXT` (selector 0).
   - Each list holds the distinct templates **in first-use order**. Every entry is used.
2. **`SEL`** for every field with L_f ≥ 2, at the minimal width (implied).
3. **Lineage.**
   - An input digest equal to the §6.6 digest of some member is written as a sibling reference to the **lowest-index** such member.
   - Every other input digest is a `DTAB` entry. `DTAB` holds those digests in first-use order, without repeats.
4. **`MAGS` modes.** For each template with G ≥ 1 and each array, the mode is the admissible one with the **shortest body**. Ties go to the lower mode number. The parameters are fixed:
   - `CONST`'s m is the most frequent magnitude, ties to the smallest bit pattern. Its exceptions are exactly the granules that differ.
   - `DICT` lists the distinct magnitudes in ascending bit-pattern order.
   - `E8PACK` uses base = min, w = bitlen(max − min).
   - `POW2` uses c* and the exceptions it implies:
     - A granule is *eligible* if its M is finite and non-zero and its magnitude u is finite and non-zero. An eligible granule has a *candidate* c_g: the smaller of d − 1 and d, with d = ⌊log₂ u⌋ − ⌊log₂ M⌋, for which RU(2^c·M) = u, if either matches. These two are the only possible unclamped matches.
     - **The probe** is the first 16 eligible granules in column order (all of them if fewer). c* is the most frequent candidate among the probe's granules, ties to the smallest. If no probe granule has a candidate, POW2 does not apply to the column.
     - The exceptions are exactly the granules where RU(2^{c*}·M) ≠ u.
     - **Why the probe.** To check that a column's mode is the shortest, a reader must show that POW2 is not shorter. With c* taken over the whole column (the first draft), that meant scanning every element and evaluating every granule's candidate even where POW2 saves nothing: W5 decoded 4.2 to 6.5 times slower with POW2 admissible, for 0 bytes saved (review 2, R7f). With the probe, a reader evaluates at most 16 candidates to find c*, then counts exceptions only until POW2's size reaches the chosen mode's: on W5 the probe finds no candidate and stops. The scan is O(G) only where POW2 is close to winning, where reading the magnitudes would cost O(G) anyway. Measured (vehicle times, one run each on the shared VM): W5(200 × 1000) decodes in 0.04 s under v1 and under v240 alike (review 2's R7f re-run: 1.1×). The bench numbers are unchanged to two decimals.
     - **What the probe costs.** A column whose first 16 eligible granules do not fit a common c loses POW2 for the whole column, even if every later granule fits. `selftest.py` §10 pins this edge (15 misfitting granules: POW2; 16: not). A producer whose bounds follow one c from the start is unaffected.
   - `PLAIN` wins ties against everything, so a one-granule column is never `CONST` (columnar's CONST/PLAIN finding, scoped B2).
5. **`SEEDS`** is absent iff no member has a seed. Otherwise, in this order:
   - form 2 if every member has the same seed (n = 1 included);
   - else form 1 if n ≥ 2, every seed has the same length w ∈ [1, 32] and they count up from the first mod 2^(8w) (big-endian, arbitrary width);
   - else form 0.
6. **Assembly.**
   - `PAYLOAD` holds the members' data in order.
   - The children are stably sorted by type, with the retained safe-to-ignore children in their wire order.
   - Fixed part: `n`, `alg = 1`, and the root of §5. The record's version is v.

### 4.3 Decoder rejections

| What a writer might do | Rejected with |
|---|---|
| Templates out of first-use order; an unused template | `E_NONCANONICAL` |
| The same template twice | `E_DUPLICATE` |
| A `SEL` for a one-choice field | `E_DOMAIN` |
| A mode that is not the shortest (including `CONST` vs `PLAIN` on one granule); `CONST` with a non-most-frequent base; a `DICT` with unused entries; `E8PACK` with a non-minimal base or width; `POW2` with c ≠ c*; a redundant or missing exception | `E_NONCANONICAL` |
| `E8PACK` of width 0; `DICT` of one entry | `E_DOMAIN` |
| A `MAGS` for a template with no granules | `E_DOMAIN` |
| Magnitudes in a template `BOUND`; digests in a template `INPUTS`; a `SEED` in a template `PROV` | `E_DOMAIN` |
| A member's digest written into `DTAB`; a sibling reference to a non-lowest identical member; `DTAB` unused, repeated or out of first-use order | `E_NONCANONICAL` (repeats `E_DUPLICATE`) |
| An empty `VEXT` | `E_DOMAIN` |
| `SEEDS` not canonical (including the counter form for one member) | `E_NONCANONICAL` |
| `SEEDS` malformed, of another version, or giving a seed beside a `SEED`-type record | `E_DOMAIN`, `E_TRUNCATED`, `E_LENGTH`, `E_VERSION`, `E_DUPLICATE` (§2.6) |
| A known draft.3 record the `GROUP` does not allow (`NOTE`, `SEED`, `VERIFIED`, ...) | `E_UNEXPECTED` |
| A group written under one version's CANON and labelled with another | `E_NONCANONICAL` or `E_DOMAIN` |
| Nesting | `E_UNEXPECTED` |

**Measured.**
- Single-bit flips of `GROUP` bodies: 17,586 in `adversarial_test.py` §B and 3,298 single-byte changes in `selftest.py` §6. Every one is rejected; 0 are accepted, whether with the same values or with different ones. These flips are exhaustive over the bits of a few small streams, not a random sample: they show that no single-bit edit of those streams survives, not a rate for other streams.
- Every "two accepted byte strings" pair the reviewers built has its synthesis analogue rejected: scoped B1–B11, columnar C-const-plain and C-derived-slack, shared B1/B2.
- For a `POW2` column, of 81 exponent offsets c, each with its exceptions recomputed to give the same values, exactly 1 is accepted: **0 bits of encoder freedom in c**.

### 4.4 GROUP versions freeze the encoding alternatives

CANON says "the admissible mode with the shortest body". So the set of alternatives decides which bytes are canonical: if a reader added a mode that some old group could have used to be shorter, that old group would become `E_NONCANONICAL` to the newer reader. The first draft said new modes were "new codes" that older readers refuse; review 1 (R4) and review 2 (R4) showed this breaks archival readability (SPEC §9) the other way round, for newer readers meeting older groups.

**Rule.** A `GROUP` version fixes, for every group of that version, forever:
- the MAGS modes and each one's admissibility (`POW2`'s mtypes, etypes and senses);
- the `POW2` parameter rule (§4.2 step 4, the probe size included);
- the `SEEDS` forms and their canonical order;
- the bit coding of `SEL` and `DICT`, and the draft.3 registry against which GROUP children are classified (§1).

A reader keeps one CANON per version it implements and checks each group against the CANON of the version on its wire. Any new mode, any change to admissibility (S-O3, widening or narrowing `POW2`), a new `SEEDS` form or an entropy-coded column (S-O6) is a new GROUP version. An older reader refuses it with `E_VERSION`, never misreads it; a newer reader still reads every older version with that version's CANON. A new *must-understand* child type or a new etype is also a new version or type number, as before. A new *safe-to-ignore* child type is not: it is ignored by older readers (§9).

**Consequence for S-O3.** Whether v1's `POW2` is admissible for every mtype or only for `e8` must be decided before any v1 group is written; it cannot change inside v1.

**The ablation versions.** `codec.py` implements the proposal as v1 and two counterfactual mode sets as versions 232 (`POW2` for `e8` only, the rule exactly as first proposed) and 240 (no `POW2`). They are not proposed for draft.3. They let one reader read all three, which exercises the mechanism: `SYN_POW2` selects the version the writer emits, every reader reads all three, and `SYN_READ` (or `codec.READ_VERSIONS`) restricts a reader to model an older one.

Measured (`selftest.py` §8, `review1_test.py` R4, `review2_test.py` R4):
- W1(200) + W4(200) written under each of the three versions and read by readers of each profile: all 9 combinations accepted, with the same values (review 2 R4: 6 of 6 cross pairs accepted; before the fix, every cross pair failed).
- The roots are equal across versions: the root covers the expansion, not the encoding.
- A reader that knows only v240 refuses a v1 group with `E_VERSION`; salvaging (§6.1), it delivers the v240 groups and refuses each v1 group alone.
- `vectors.json` G01–G04: the same four values as v1 (`POW2`) and v240 (no `POW2`), both accepted with one expansion; v240's bytes labelled v1 are `E_NONCANONICAL`; GROUP v2 is `E_VERSION`.

## 5. The group digest, and authentication

### 5.1 Definition (alg = 1)

```
leaf_j = SHA-256(0x00 || X_j)                       X_j: §2.2, member j's expanded draft.2 VALUE, seeds included
MTH    = RFC 6962 Merkle Tree Hash over leaf_0 … leaf_{n-1}   (node = SHA-256(0x01 || left || right))
root   = SHA-256("eca.xf/GROUP/1" || 0x00 || uvarint(n) || MTH)
```

The root is a function of the ordered expansions only. It depends neither on the compact encoding nor on the GROUP version, and CANON leaves the encoding no choices anyway. `selftest.py` §6 recomputes it from the draft.2 inline records of the same values, seeds included: it matches.

**What the root covers, and why.**
- **Every member's whole expansion, `SEEDS` contributions included.** Every GROUP v1 reader knows `SEEDS`, so all of them compute the same X_j, and any reader whose expansion differs from the writer's, in any field, computes another root and reports `E_DIGEST`. The first draft left seeds out of the leaves (covering the `SEEDS` record only by its bytes); review 2 (R3) showed two readers then expanding different seeds under one root, silently. Now a reader that keeps form 1's counter in 64 bits, or reads form 1 byte-reversed, is refused (`review_fixes_test.py`).
- **Not the unknown safe-to-ignore `GROUP` children** (GREASE, future columns), as SPEC §6.6 leaves safe-to-ignore records out of `DIGEST`. The first draft covered them by their bytes (H_I). Review 1 (R3) showed the cost: a relay that decodes and re-encodes the same members drops them, which changed the root and broke any signature or MAC over it, and stripping one without re-rooting refused every member. Now both keep the root.
- **The cost.** Accidental corruption inside an unknown safe-to-ignore child is not detected by the root. Such a child means nothing to a v1 reader, so no v1 value can be corrupted through it. A future safe-to-ignore column that does contribute content, for readers that know it, MUST carry its own integrity check binding its contributions to the group root (for example a hash over its per-member contributions and the root), because the v1 root does not cover them (§9).

### 5.2 What the unkeyed digest does

**Detects accidental corruption.**
- Bit flips the framing does not catch, inside any column or template.
- A faulty relay that reorders, drops or duplicates members, or swaps payload slices.
- Truncation inside a group, which the framing already reports as `E_TRUNCATED`.
- Mis-splicing of bytes from another group.
- Reading a group under the wrong rules. That is the context confusion that remains once groups are context-free. Byte surgery is the only way left to confuse a group, and the digest catches it when the surgery is accidental.
- A reader whose expansion differs from the writer's: an implementation divergence, such as a float or DAZ evaluation of `POW2` (§2.4), a 64-bit port that shifts by s ≥ 64 (§2.4), or a 64-bit `SEEDS` counter (§2.6). The reader computes a different root and refuses the group.

Measured:
- **Payload swap.** A faulty relay's payload swap is `E_DIGEST`. Scoped-groups accepted it and silently retargeted lineage (C1).
- **Data bit flip.** A bit flip in a cited member's `DATA` is `E_DIGEST`. Columnar-batches silently rebound 10 citers (E-intra-batch-rebinding).
- **Our own encoder bug.** The digest also caught an accidental inconsistency between this codec's encoder and decoder during development: a closure captured a reassigned exception list. The result was `E_DIGEST`, not silent loss. That is evidence of the accidental-fault function. It says nothing about deliberate tampering.

**Lets a party that already holds an authenticated root check the content.** A root that was signed, MACed, attested, or obtained from a trusted source can be checked against a received group, or against a single value extracted with an inclusion proof.

### 5.3 What it does not do

**The group digest alone gives no protection against a malicious intermediary.** An intermediary that can rewrite the group decodes it, changes what it likes, re-encodes it and recomputes the root. `adversarial_test.py` §C:
- swaps two members' data and retargets the lineage;
- §F: of each fuzzed stream's 1,500 mutations, those the root refused with `E_DIGEST` are accepted once the attacker recomputes the root: 527 to 649 per stream, over 4 streams (re-run after the fixes).

**Damage to the record header is invisible to any digest inside the record.** In the first draft, flipping bit 0 of the type (`0x58` → `0x59`) turned the `GROUP` into its safe-to-ignore twin: every reader skipped it, and all its members vanished without an error. Per record that is draft.2's exposure (`0x0C` → `0x0D`); per value it is not: review 1 (R6) measured, on W1 (10,000 values in one 80,139-byte group), 1.56·10⁻² values silently lost per uniformly random single-bit flip, against 1.87·10⁻³ for draft.2 inline, 8.4 times more, and all or nothing.

**Fix: reserved twins.** Draft.3 never assigns `0x59`, `0x5B`, `0x0D` or `0x0F`, and a draft.3 reader reports `E_UNEXPECTED` for them at the top level of a draft.3 stream (§1). Every reader of a draft.3 stream knows this registry. `adversarial_test.py` "R6 header flips" flips every bit of W1's `GROUP` header (40 bits) and of an inline `VALUE` header in a draft.3 stream (24 bits): 0 silent losses (exhaustive over those bits: `E_UNEXPECTED` 4, `E_UNKNOWN_CRITICAL` 4, `E_VERSION` 8, `E_TRUNCATED` 21, `E_LIMIT`, `E_DOMAIN`, `E_NONCANONICAL_VARINT` 1 each). It holds in draft.3 streams only; in a draft.2 stream a draft.3 reader must skip `0x0D`, as draft.2 readers do. Losing a whole record, or a cut at a record boundary, stays silent (S-O4).

**Stream-level faults.** These need what the D-formal-33 guarantees require of a profile, not this digest:
- truncation exactly at a group boundary;
- dropped, duplicated or reordered whole groups;
- replay, splicing between streams, and header damage of more than one bit (single-bit flips are loud in draft.3 streams, above).

They are SG-3 (per-record origin and integrity), SG-4 (order, exactly once), SG-5 (authenticated end with a count) and SG-10 (stored streams: context, order, seal), all in `security/GUARANTEES.md`.

### 5.4 How compact groups meet authentication (D-formal-33)

**(a) A `GROUP` is an ordinary record.**
- Any profile that protects records protects it without special handling: a per-record MAC or AEAD with a sequence position (SG-3, SG-4), a stored-stream signature over records (SG-10), or TLS with channel binding.
- Because a group is context-free, the protected bytes alone fix every member's meaning. No unprotected `DEFS` or stream state can remap it. That was the hazard of draft.2's positional references (RS-12).
- **What record protection then costs.** The proposed record profile (`security/profile-record.md`) puts each record, or each chunk of at most 65,519 bytes, in one `RP_REC` frame: type, version, length and a 16-byte tag, 19 to 21 bytes. `ablation.py` adds that framing to every record after the `HELLO`. Bytes per value, metadata plus framing (framing alone in brackets):

  | workload | inline | synthesis |
  |---|---:|---:|
  | W1 | 78.00 (19.00) | 0.01 (0.00) |
  | W2 | 147.99 (20.00) | 5.10 (0.00) |
  | W4 | 75.91 (19.00) | 0.82 (0.00) |
  | W5 | 4081.00 (20.00) | 1.73 (1.30) |
  | W7 | 186.34 (20.00) | 19.38 (2.92) |
  | W9 | 244.32 (20.00) | 33.58 (0.02) |
  | W10 | 183.84 (19.31) | 94.49 (0.04) |

  Per-record protection costs inline traffic about 19 B per value, as much as draft.2's own scalar metadata; a group pays it once per chunk. This is framing arithmetic over the proposed layout; the profile itself is not admitted yet (`GUARANTEES.md`, status).

**(b) The root is one target for signatures, MACs and verifier attestations.**
- **What to sign.** A profile that authenticates values end to end signs or MACs the statement (alg, root, context). The context is what SG-11(c) asks for: the identity, the kind of statement, the contract version and encoding, and the inputs. This authenticates the values only for a party that verifies the signature or MAC: the root itself, like every unkeyed digest, can be recomputed by anyone who rewrites the group.
- **What survives.** The root does not depend on the encoding, so the authentication survives:
  - storage;
  - pass-through relays (Rule 5.2: the group is forwarded byte for byte);
  - relays that decode and re-encode the same members in one group, whether they drop the group's unknown safe-to-ignore children (Rule 5.3), carry them (`encode_group`), or write another GROUP version. The root is a function of the expansions only (`adversarial_test.py` "auth target", on a group with a GREASE child, with a toy HMAC as a stand-in, **not** an admitted profile; `review1_test.py` R3 now passes).
  - It does not survive a relay that changes a member, or re-groups (F1): those produce new roots (S-O2).
- **Single values.** A value extracted from a group is checked against a signed root with its inline record X_j, its index, n and an RFC 6962 audit path of ⌈log₂ n⌉ hashes: root = H(DOMAIN, n, MTH). `adversarial_test.py` "inclusion proof" verifies against the root itself, for a member with a seed (6 hashes for 37 members; the first draft verified against the MTH and also needed H_I, review 1 nit). The leaf is the whole inline record, seed included, so SG-11(c)'s per-value integrity tag can be computed from it.

**(c) What a profile must add.**
- A signed root says "these n values, in this order". It does not say where in a stream they belong, or that the stream is complete.
- So the profile binds stream position, ssid, audience and Π, and supplies the authenticated end (SG-3, SG-4, SG-5, SG-10).
- A relay that re-groups values (F1) produces new roots: end-to-end authentication over the original root then needs the original group or its audit paths (open issue S-O2).

**(d) Algorithm agility.**
- `alg` is an enumerated field: a new hash is a new code, and an older reader gives `E_DOMAIN`.
- The root is unkeyed, so downgrading `alg` gains an attacker nothing on its own. A signed statement MUST include `alg`, so that a signature over one algorithm's root cannot be presented as another's.
- Negotiation of algorithms is D-formal-33/D-formal-28 refinement 3 territory, under the profile's protection.

## 6. Archival, random access, truncation, context confusion

**The unit is the `GROUP`.** A group depends only on its stream's version label (draft.3) and its own GROUP version.
- **To decode** one value in isolation, a reader needs the `HELLO` and that one `GROUP`.
- **To validate** it, the whole group: the root and the canonical check cover every member.
- **Without validation**, a reader can locate member j directly:
  - selectors: O(1);
  - `PAYLOAD`: O(1) under one `REPR` template, else an O(j) prefix sum;
  - `PLAIN`, `DICT` and `E8PACK` columns: O(1) when the template's members share a shape;
  - `LINKS` and `SEEDS` form 0: an O(j) scan.
- **Self-tested properties:**
  - reordering groups, repeating them, or copying one into another stream keeps the expansion;
  - a `DEFS` before a group changes nothing;
  - concatenating two encoded files, minus the second `HELLO`, decodes exactly (shared-descriptors C1, where that candidate silently mis-decoded 32 of 50 values).

**Group size is the policy knob** (F1), with a 2¹⁶-member and 1 MiB-of-data default. `ablation.py` gives metadata B/value, with the largest group's size in brackets: the unit a reader must hold and validate.

| workload | default | ≤ 4096 members | ≤ 256 | ≤ 16 |
|---|---:|---:|---:|---:|
| W1 | 0.01 (78 K) | 0.03 (32 K) | 0.39 (2.1 K) | 5.94 (0.2 K) |
| W2 (lineage) | 5.10 (128 K) | 23.46 (147 K) | 60.13 (19 K) | 72.69 (1.3 K) |
| W3 | 0.02 (10 K) | 0.04 (4 K) | 0.46 (0.4 K) | 6.88 (0.1 K) |
| W4 | 0.82 (86 K) | 0.92 (36 K) | 2.78 (2.7 K) | 26.27 (0.6 K) |
| W9 | 33.57 (146 K) | 33.57 (146 K) | 36.22 (13 K) | 92.40 (1.8 K) |

Lineage compactness stops at the group. Cross-group inputs cost 32 B in `DTAB` (W2 at 256 members: 60 B/value). This is the "lineage digest floor" every panel reviewer measured, now confined to cross-group references.

**Truncation.**
- A cut inside a group is `E_TRUNCATED` and loses that group (W1 default: all 10,000 values; at 256 members: 256).
- A cut at a group boundary is a shorter valid stream, as in draft.2 (§5.3).

**Corruption blast radius.** One bad byte refuses its group: 5,000 values by default, 136 at 256 members (`adversarial_test.py` sg-C5). Groups are independent, so a reader that salvages keeps the others (§6.1).

**Context confusion.** With no stream state, the only "context" is the version label, the GROUP version and the group's own bytes. A group copied into a draft.2 stream is refused (`E_UNKNOWN_CRITICAL`). A future reader reads `GROUP` v1 with v1's frozen CANON (§4.4: archival readability, SPEC §9). Members cannot be copied out as bytes; they leave a group only as expansions. Accidental byte-level confusion is §5.2's job.

**Archival readability.** Every draft.2 conformance vector gets the same verdict and error code from this reader as from the reference reader, except M05. M05 checks that a draft.2 reader refuses the draft.3 label, which a draft.3 reader must accept (`selftest.py` §4, 88 vectors).

### 6.1 Refusal per record (D-formal-28 refinement 2)

D-formal-28 asks that an unknown value be refused per value, not per stream, and that only its dependants stop. The first draft asserted "values elsewhere are unaffected" but specified nothing, and its reader stopped the stream at the first refused group (review 1, R5). This section is normative for a draft.3 reader that salvages; a reader MAY instead stop at the first error, as draft.2 readers do.

- **Group-local errors.** Once a `GROUP` or `VALUE` record is *framed* (its header read and the positional rules for it passed, §3 step 1), an error in its body refuses that record only, and so does an unknown `GROUP` version or a reserved twin (§1). The reader reports the refusal and continues with the next record.
- **Stream-level errors** still stop the stream: a header that cannot be read (truncation, a malformed uvarint), `HELLO`, `SELECT` and `DEFS` errors (they change stream state), and positional errors.
- **The report** gives, in stream order with the delivered values: the record's offset and length, its type and version, the error code and detail, and n, the number of members, when n itself was readable (else "unknown").
- **Dependants.** A refused record's members are not delivered and their digests are not known. A coordinator MUST NOT commit a delivered value whose `INPUTS` cite a digest it cannot resolve to a delivered or otherwise accepted value while a refusal in that stream is outstanding: such a value may depend on a refused one. Values that cite only resolvable digests, or carry no lineage, are unaffected. This is the narrowest rule the reader can support, since a refused group's digests are untrusted; the coordinator side (which commits wait, for how long) is for the coordinator contract (D-formal-28 consequences).
- **Granularity.** The unit is the record, so a group refuses all its members even when one depends on the unknown element (stated, §8). An encoder that emits elements its audience may not know SHOULD isolate the values that carry them.

`codec.decode_report()` implements this; `codec.decode()` stays the strict reader, because a list of values cannot carry a refusal and silently returning fewer values would hide one. On review 1's stream (groups A, B, C of 50 values and an inline `VALUE`, B with an unknown critical child in a template): `decode()` raises `E_UNKNOWN_CRITICAL`; `decode_report()` delivers 101 values and one report (`E_UNKNOWN_CRITICAL`, n = 50, offset 536), in stream order (`selftest.py` §11, `review_fixes_test.py`).

## 7. Limits and resources (normative)

| Quantity | Limit | Error |
|---|---|---|
| members n | 1 ≤ n ≤ 2²⁰, and n ≤ bytes remaining after `n` | `E_DOMAIN` / `E_LIMIT` |
| `GROUP` body | ≤ 2²⁶ bytes | `E_LIMIT` |
| members' data Σ d_j | ≤ body length (checked while summing) | `E_TRUNCATED` |
| expansion E = Σ \|X_j\| | ≤ min(128·L, 2²⁸), computed before materialising | `E_LIMIT` |
| `POW2` offset | \|c\| ≤ 4096 | `E_DOMAIN` |
| `DICT` entries | 2 ≤ k ≤ min(G, 2¹⁶) | `E_DOMAIN` |
| `SEEDS` counter width | 1 ≤ w ≤ 32 | `E_DOMAIN` |
| nesting | none: the registry bounds depth (`GROUP` > `PROV` > `INPUTS` > `NOTE`), as SPEC §3 says | `E_UNEXPECTED` |

**Overflow safety.** With these checks in this order, every intermediate quantity is bounded:
- G ≤ 5·Σd_j + 2n ≤ 7·L < 2³¹;
- selector and dictionary indices fit their widths;
- exception positions are checked before they are formed;
- E's partial sums stay below 2⁶³ when summing stops at the limit;
- the `POW2` rule needs no integer wider than 64 bits and no shift by 64 or more (§2.4, step 6);
- the `SEEDS` counter is w-byte big-endian arithmetic, w ≤ 32 (256 bits): an implementation adds with carry across bytes, or in a big integer; it MUST NOT reduce the counter to 64 bits (§2.6).

**Why 128·L, and no more.**
- **The measured maximum** expansion/body ratio on the benchmark is **69.2** (W3: 10,000 one-byte decisions under one 70-byte template). Next come W2 at 10.4 and W1 at 8.4. A `trit5` tensor with per-element `f64` `dist.moments` reaches 79 (shared-descriptors D2).
- **What the format allows.** Members cost no body bytes and a shared template sits inside L, so E grows like n·T while L grows like T + n: without a multiplicative cap the ratio is about L/2. The first draft allowed E ≤ 128·L + 2¹⁶ and claimed "128× is the most any group can demand"; review 2 (R7a) built a group the encoder itself emitted at 312× (343 zero-element values sharing a 260-byte `PROV` `NOTE`), and the allowance repeats along a stream. The additive term is dropped: **E ≤ 128·L per group, hence per stream.** `vectors.json` A01/A02 pin the boundary (156 members accepted at E = 21,372 ≤ 128·L = 21,504; 157 members `E_LIMIT`). Review 2's own search now finds at most 128.0×.
- **What a reader is held to.** The scoped-groups reviewer objected to a design that *mandated* support for 1024×. Here 128× is the most any conforming group can demand, and 2²⁸ bytes is the absolute cap per group. The work is streamable: memory O(L + one member), hashing O(E).
- **The encoder never exceeds it,** nor any other limit in this table (§4.1, F1). It splits a group that would exceed one, down to inline values, which are 1:1 (`adversarial_test.py` sg-E2: 3,000 members of a 34 kB template become 32 groups within the limit; "cb-F encoder": 5,000 zero-element members become groups with n ≤ the bytes present). No benchmark number changed with the tighter limit.

**Linear-time algorithms are required, and all of these are linear:**
- template de-duplication (hash set);
- bit unpacking (a rolling accumulator: no big-integer shifts, the shared-descriptors D1 trap);
- users per template (grouped by index once);
- Merkle hashing (O(n log n) over 32-byte nodes);
- the canonical re-check.

**The `POW2` canonical check is bounded where `POW2` does not apply** (§4.2, the probe): at most 16 candidate evaluations plus an exception scan that stops when `POW2`'s size reaches the chosen mode's. The element scan for granule maxima is done member by member, only as far as needed. Where `POW2` is chosen, the scan is O(elements), as the expansion needs it anyway.

**Prototype memory.** Parsed templates are cached across calls only for groups that were accepted, in an LRU bounded by an estimate of its bytes (8 MiB); the first draft's cache kept templates of refused groups, bounded only by count (review 2, R7d: 30.8 MiB held after 40 refused streams; now 0.8 MiB of unrelated allocations and 0 cache entries). This is a property of `codec.py`, not of the format.

Measured in `adversarial_test.py` §E:
- 1,500 to 12,000 templates (one per member): decode time per member is flat within noise (23 to 37 µs in a dedicated run; the test checks a log-log slope below 1.5 over an 8× range, since single sub-second timings on the loaded VM vary by ±50 %) (scoped-groups: ×12.7 for 4×);
- packed columns of 8k to 64k granules decode in at most ×2.3 per doubling (shared-descriptors: ×3.8);
- a 198-byte stream declaring 2²⁰ zero-size members is `E_LIMIT` in 0.2 ms with 3 KiB peak (columnar-batches allocated 1.1 GiB in 74 s);
- 5,000 nested groups are `E_UNEXPECTED` with no recursion (scoped-groups crashed at depth 400).

**Hash work.**
- A reader hashes each member's `REPR` and `DATA` once, memoised, for sibling and `DIGEST` digests, and the expansion once for the root: about twice the payload, bounded by the expansion limit.
- No stream state, so a streaming reader keeps nothing between groups.
- This is real new decode work compared with draft.2, which hashes only values that carry a `DIGEST`.

## 8. Security considerations

- **Authenticity.** None from the format: see §5.3. The root is unkeyed. It detects accidental faults and reader divergence; it lets a party that already holds an authenticated copy of it (signed, MACed, or from a trusted source) check content; it does not detect an intermediary who rewrites the group and recomputes it.
- **Amplification and exhaustion.** §7. The n check and the expansion limit (E ≤ 128·L) are MUSTs. A zero-cost member cannot be declared beyond the bytes present.
- **Covert channels and malleability.**
  - Within a group, given its version and its retained unknown safe-to-ignore children: none. CANON fixes every byte. The mutation scans accept nothing, and `POW2`'s c has 0 free bits (§4.3).
  - The enumerated channels (§4.1) are F1, the partition (about 1 bit per value boundary); F3, the GROUP version (a few bits per group); and F4, unknown safe-to-ignore `GROUP` children, which carry bytes by design and are invisible at the value level, exactly as draft.2's top-level skipped records are. `groups()` exposes F4's records. Contents (`NOTE`s, unknown children of values and templates) carry data by design and are part of the values.
  - "No second encoding" means only that: the encoding is canonical. It says nothing about an intermediary that changes the content and recomputes the unkeyed root (§5.3); only an authenticated root or record detects that. (The first draft's "value identity, group bytes and the root are not malleable" could be read as tamper resistance: review 1 nit.)
- **Parser differentials.**
  - Closed so far:
    - resolution timing is fixed (§3);
    - error codes for misplaced draft.3 types are fixed, and GROUP children are classified strictly against a frozen registry (§1);
    - error precedence inside every MAGS mode and `SEL` is field by field (§3; `vectors.json` M01–M14);
    - `SEEDS` is strict and its seeds are inside the leaves (§2.6, §5.1), so two readers cannot accept one group with different seeds;
    - `POW2` has no floating point, and its normative evaluation needs no shift by 64 or more (§2.4);
    - CANON is per GROUP version (§4.4), so readers with different mode sets agree on every version both implement;
    - any remaining divergence in what two readers expand from the same bytes, in any field of X_j, changes the root, so it is `E_DIGEST` in the reader that diverges from the writer, never a silently different value (measured for float, DAZ and 64-bit-shift `POW2` readers and for 64-bit and byte-reversed `SEEDS` readers). This covers what a reader expands; it says nothing about what an application does with values after decoding.
  - Still owed: a blind second implementation (weakness 7). The conformance vectors are generated by this codec, so they check consistency, not correctness.
- **Refusal granularity (D-formal-28 refinement 2).** Specified in §6.1: the refusal unit is the record; a salvaging reader continues; dependants that cite unresolvable digests are not committed. A group refuses all its members even when one depends on the unknown element; an encoder that emits elements its audience may not know SHOULD isolate the values that carry them, in their own groups or inline.
- **Misreading shared metadata.** Excluded normatively (§2.7). It cannot happen to a consumer that works on X_j, which it MUST.

## 9. Extensibility (D-formal-28)

- **Unknown safe-to-ignore children of templates** (`REPR`, `AFFINE`, `BOUND`, `PROV`, `INPUTS`, `VERIFIED`, `DIGEST`) are inside template records and are expanded byte for byte. W9 and every reviewer corpus check this, through skipped `NOTE`/`EVIDENCE`/`SEED`/`VERIFIED` records and known types in parents that do not allow them. Review 1 (R1) re-checked it on 1,080 raw draft.2 values with 57 extension shapes, built with the reference codec: every one byte-exact under 4 policies.
- **Value-level children** live in `VEXT`. Per-value-distinct children make per-value templates: the cost of inline, never a loss. `inputs: []` is an `INPUTS` shell.
- **Per-member extensions that must survive relays belong in `VEXT` or in the templates**, not in a GROUP-level column. A relay that changes one member keeps every other member's `VEXT` children, exactly as inline (`adversarial_test.py` "R4 VEXT durability": 3 of 4 kept, the changed member's dropped under Rule 5.3).
- **Unknown safe-to-ignore `GROUP` children** (future columns, GREASE):
  - retained, reported by `groups()`, carried by `encode_group()`, and outside the root (§5.1), so older and newer readers agree on the root and relays that drop them keep it;
  - a pass-through relay keeps the `GROUP` byte for byte (Rule 5.2);
  - they belong to the group, not to any member. A component that expands the group to inline values, re-groups it, or changes any member changes their parent and applies Rule 5.3: it drops not-copy-safe ones and keeps copy-safe ones only if it emits the same group. **The cost (review 1, R4):** a future not-copy-safe per-member column loses every member's entry when one member changes (inline, only that member's child would go), and any re-grouping (F1) drops even copy-safe ones. That is why durable per-member extensions go in `VEXT`. A generic per-member framing for future columns, which would let an older relay split them, is not defined: an older relay cannot tell such a column from any other unknown record.
  - **A future safe-to-ignore column that contributes content** to members for readers that know it MUST carry its own integrity check binding that content to the root (§5.1), and MUST NOT change how any v1 column is encoded.
- **New must-understand columns, etypes, modes, `SEEDS` forms, admissibility rules, or a new registry against which children are classified** are new GROUP versions or type numbers (§4.4). An older reader refuses (`E_UNKNOWN_CRITICAL`, `E_DOMAIN`, `E_VERSION`) rather than misreading; a newer reader still reads v1 with v1's CANON. Review 1 (R4) checked 7 such futures: every one refused, none misread.
- **Rule 5.3 for a relay that changes a member.** It expands the group, changes the expanded value (dropping that value's not-copy-safe children), and re-encodes. Splicing bytes inside a group is never a valid edit; the root makes an accidental splice loud.

## 10. Results

**Bench** (§0 table). Reproduced after the fixes by `bench.py --candidates synthesis`, the same with `SYN_POW2=off`, and with `SYN_POW2=e8` (2026-12-02). Every row is lossless, and every v1 figure is unchanged to two decimals. The ablation versions 232 and 240 take one more byte per group for their two-byte version number (W6 501.60, W7 17.30).

Decode times from the same `bench.py` run, synthesis against `xf-inline`, pure Python, one run each on a shared 4-core VM under concurrent load (load average about 8 to 10). Synthesis includes the root and the canonical re-check. These are vehicle costs, not properties of the format, and single runs vary by tens of percent:
- W1: 0.22 s against 0.39 s;
- W2: 0.31 s against 0.45 s;
- W5: 0.24 s against 0.88 s (the first draft: 2.39 s against 1.41 s; review 2 R7f traced the difference to the unconditional `POW2` check, now bounded by the probe, §4.2);
- W9: 0.24 s against 0.29 s.

**What the integer-only rule buys** (`ablation.py`, re-run after the fixes, metadata B/value, all lossless; "off" and "`e8` only" are written as versions 240 and 232, whose two-byte version number adds one byte per group: that, not `POW2`, is the 0.01 and 0.02 on W6, W7 and W6p2):

| workload | off | `e8` only | all mtypes | `e8` buys | all buys |
|---|---:|---:|---:|---:|---:|
| W1 (f64 bound `|x|·2⁻⁵³`) | 8.01 | 8.01 | 0.01 | 0.00 | 8.00 |
| W2 | 13.10 | 13.10 | 5.10 | 0.00 | 8.00 |
| W4 | 2.98 | 2.87 | 0.82 | 0.11 | 2.16 |
| W5 (uniform relative f32) | 0.47 | 0.47 | 0.47 | 0.00 | 0.00 |
| W6 (`e8` of 2 % + floor) | 501.60 | 501.60 | 501.59 | 0.00 | 0.00 |
| W7 (shrinking tensor bound) | 17.30 | 17.30 | 17.28 | 0.00 | 0.00 |
| W9 | 41.57 | 41.57 | 33.57 | 0.00 | 8.00 |
| W10 | 94.97 | 94.97 | 94.47 | 0.00 | 0.50 |
| W1e8 (W1 written as `e8`) | 0.51 | 0.01 | 0.01 | 0.50 | 0.50 |
| W5abs (per-element `RU_e8(2⁻²⁴|x|)`) | 625.47 | 0.46 | 0.46 | 625.01 | 625.01 |
| W6p2 (noise `RU_e8(2⁻⁶|x|)`) | 501.60 | 1.58 | 1.57 | 500.02 | 500.02 |

**Reading it.**
- **The rule as proposed (`e8` only) buys nothing on W1, W5, W6 or W7**, and 0.11 B on W4:
  - W1, W2 and W7 have `f64` bounds;
  - W5 is a uniform constant, which `CONST` already removes;
  - W6's noise model `RU_e8(0.02|x| + 10⁻⁴)` is not a power-of-two multiple of |x|. About 44 % of its elements would be exceptions, and `E8PACK` at 4 bits (500 B) wins.
- **Where bounds have the shape, the rule removes the whole per-element column**: 625 → 0.46 B/value and 502 → 1.57. That shape is any per-element bound `RU_e8(2^k·|x|)`, such as a conversion bound u·|x|.
- **The all-mtype extension** is the same integer definition, with `RU` into `f64`/`f32`/`f16`. It removes W1's and W2's 8-byte `f64` magnitudes, which are exactly `|x|·2⁻⁵³` and `|x|·2⁻⁵²`.
- **Neither variant is a covert channel or ambiguous.** c is canonical (0 free bits, §4.3), and evaluation is integer-exact (§2.4). The cost: about 170 code lines (the integer RU, granule maxima, the candidate function, the probe and the `POW2` part of the mode choice), the conformance vectors at narrowing, subnormal and underflow boundaries (`vectors.json`), and one extensibility cost that the first draft missed: because `POW2` takes part in the shortest-mode rule, whether it is admissible for `f` mtypes is part of GROUP v1's frozen definition (§4.4) and must be settled before v1 is used (S-O3).

**Adversarial** (`adversarial_test.py`): the four reviewers' corpora and attacks, adapted. The run output lists every case.
- 131 corpora (24 columnar-batches, 12 scoped-groups, 23 implicit-context, 60 shared-descriptors, the 12 W10 parts), every one lossless, canonical, expanding to the inline records, and accepted by the reference reader in expanded form, under 5 encoder policies.
- Every reviewer finding of the classes canonical form, context, precedence, resources and fuzz has its synthesis case checked: 0 findings.
- Run totals after the review fixes: 206 PASS, 0 FINDING, 10 LIMIT, 5 INFO, no LOSSY corpus, in 162 s on a shared 4-core VM under concurrent load. The cases changed by the fixes: sg-B8 and cb-G1 (`SEEDS` failures are now group errors), "auth target" (now with a GREASE child and four relay kinds), "inclusion proof" (verified against the root), "Rule 5.2/5.3" (retained children outside the root), and two added cases, "R6 header flips" and "R4 VEXT durability". The template-linearity case now uses a log-log slope over 1,500 to 12,000 templates (1.10 decode, 1.09 encode).
- One defect of this codec was found while adapting the corpora and is fixed: its encoder wrote groups of 100 or more zero-element members that its own reader refused (§4.1, F1). The "cb-F encoder" cases (12) cover it.
- The stated limits are measured as LIMIT lines: unkeyed root, boundary truncation, group blast radius, float readers.

**Economy realism** (`adversarial_test.py` §G, from the reviewers' G and cost sections; metadata B/value):

| workload | synthesis | inline | DEFS | lzma |
|---|---:|---:|---:|---:|
| [sg] W1 half-ulp bounds | 0.55 | 59.01 | 32.02 | 0.86 |
| [sg] W1 `γ_k·|x|` (BA64) | 8.03 | 60.01 | 32.02 | 8.20 |
| [sg] lineage to 2 external digests | 69.38 | 128.01 | 133.98 | 66.62 |
| [sg] hetero (1500) | 111.49 | 136.34 | 146.15 | 75.27 |
| [cb] all distinct (1000) | 70.75 | 70.75 | 83.49 | 41.56 |
| [sd] A13 300 producers × 2 | 16.31 | 59.07 | 49.15 | 11.72 |
| [sd] A14 unique external input first | 36.73 | 128.02 | 133.72 | 52.60 |
| [sd] A18 fully heterogeneous | 29.14 | 48.45 | 54.84 | 22.02 |
| [sd] A19 W6 sqrt noise | 378.95 | 1073.03 | 1077.20 | 268.50 |
| [sd] A19 W6 jitter | 494.10 | 1073.03 | 1077.20 | 358.90 |
| [sd] A20 W1 `k·u·|x|` | 7.81 | 59.02 | 32.04 | 5.77 |
| [sd] A21 constant seed | 0.07 | 58.02 | 20.05 | 0.23 |
| [sd] A28 two constants | 0.34 | 55.02 | 28.06 | 0.64 |
| POW2 shape: W1 with `e8` `RU(2⁻⁵³|x|)` | 0.01 | 52.00 | 25.01 | 0.55 |
| POW2 shape: W6 with `RU(2⁻⁶|x|)` | 1.57 | 1072.41 | 1076.48 | 327.56 |

- Where values share nothing, synthesis costs what inline costs. It is never more: the encoder compares and falls back.
- lzma wins on repetitive heterogeneous scalars.
- Synthesis's distinctive wins are lineage (W2: 5.1 vs lzma 27.8), uniform or POW2-shaped per-element bounds, and template sharing, all with random access per group.

## 11. Weaknesses (honest list)

1. **The headline scalar numbers rest on `POW2` for `f` mtypes.** That extension goes beyond the rule as first proposed. Without it, W1 is 8.01 and W2 13.10 B/value. Bounds that are not exactly `RU(2^k·|x|)` (half-ulp, `γ_k|x|`, `k·u·|x|`, propagated) get no help from it.
2. **A non-conforming `POW2` implementation refuses valid groups.** A float evaluation is wrong often where it narrows or underflows, and a 64-bit port that shifts by s ≥ 64 is wrong in the subnormal branch (§2.4). The mandatory root check turns either into `E_DIGEST`, not a wrong bound: an interoperability failure. The shift-free form is now normative and `vectors.json` has 120 rule vectors at the boundaries, but they are generated by this codec; only a blind second implementation tests them.
3. **The group is the unit of everything:**
   - truncation;
   - validation: verifying one value means hashing the whole group, or holding an audit path;
   - refusal: one unknown critical element refuses every member of its group (§6.1 keeps other records);
   - latency: a group is length-prefixed, so it is complete before it is sent.

   Smaller groups trade these against lineage compactness (§6).
4. **Cross-group lineage costs 32 B per digest.** W2 at 256-member groups costs 60 B/value, against 27.8 for lzma.
5. **Decode does more work than draft.2.**
   - It hashes the payload about twice: member digests plus root leaves.
   - It re-checks canonicality, which costs about one re-encode.
   - It evaluates `POW2` per granule where `POW2` is used (4.4 µs/element in the first draft's Python measurement against 0.7 for inline magnitudes; vehicle costs). Where `POW2` is admissible but not used, the probe bounds the check (§4.2).
6. **No entropy coding.** Selectors and `DICT` indices are fixed width, and lineage codes are uvarints. lzma still wins on heterogeneous scalar traffic and on W6-like noise models. Adding an entropy-coded mode is a new GROUP version (§4.4).
7. **Unverified by independence.**
   - There is no diagnostic form for the new records, and the conformance vectors come from this codec.
   - There is no blind second implementation, which is the test that shaped draft.2. Every fix in sec 14 is built and self-tested, not independently verified.
   - `codec.py` has 1,276 code lines (no blanks, comments or docstrings), against 840 for the whole draft.2 reference codec counted the same way (1,158 before the fixes).
8. **The root binds the order of members, not their place in a stream.** Boundary truncation and whole-group drops, duplicates or reorders need D-formal-33 profiles (§5.3). Header bit flips are now loud in draft.3 streams; whole-record loss is not (S-O4).
9. **GROUP-level safe-to-ignore columns are less durable than value-level children** (review 1, R4). One changed member loses every member's entry of a not-copy-safe column, and re-grouping loses copy-safe ones. Durable per-member extensions go in `VEXT` (§9); a column is only for content that may be lost on re-encoding.
10. **Unknown safe-to-ignore `GROUP` children are outside the root.** Accidental corruption inside one is not detected by the root (it carries nothing a v1 reader uses), and a future column that contributes content must bring its own integrity check (§5.1, §9). They are also a free-byte channel of draft.2's top-level class (F4).
11. **Every GROUP version is a CANON a reader keeps forever** (§4.4). Mode-set changes cannot be made inside a version, so S-O3 must be decided before v1 is used, and each later mode costs a version.
12. **The probe can forgo `POW2`** for a column whose first 16 eligible granules share no c, even if the rest do (§4.2).
13. **`decode()` is the strict reader.** Salvaging needs `decode_report()`, and the dependants rule of §6.1 needs the coordinator contract to adopt it (S-O7).
14. **Reference annotations are dropped by any re-encoding** (§4.1, F2), as by draft.2's own inline re-encoding. Only pass-through keeps them.

## 12. Open issues

| # | Issue |
|---|---|
| S-O1 | Conformance vectors exist (`vectors.json`, generated by this codec: a consistency check). Still owed: a diagnostic form for `GROUP` and its children, and a blind second implementation that passes the vectors |
| S-O2 | End-to-end authentication across a relay that re-groups (F1): carry audit paths, or forbid re-grouping of authenticated groups. For the D-formal-33 profiles |
| S-O3 | Whether v1's `POW2` is admissible for every mtype (as here) or only `e8`, or only non-narrowing `f` mtypes. **Must be decided before any v1 group is written** (§4.4); the trade is in §2.4, §10 and weakness 2 |
| S-O4 | A stream-level end or count record under record protection, so that boundary truncation and whole-record loss are detected (SG-5, SG-10(c)). Header bit flips are covered by the reserved twins (§5.3) |
| S-O5 | An optional offset index for O(1) random access to members under several `REPR` templates or variable `LINKS` |
| S-O6 | Entropy-coded selector, index and lineage columns (an ANS or Rice mode), as a new GROUP version, if heterogeneous scalar traffic matters |
| S-O7 | The coordinator side of §6.1: which commits wait on an outstanding refusal, and for how long (coordinator contract, D-formal-28 consequences) |
| S-O8 | The harness (`semantics.py`) defines reference annotations as outside a value, so the bench cannot see whether a candidate keeps them (review 1, R1). The harness owner should confirm that definition or add a slot |

## 13. Reproduce

```bash
cd /home/user/sq0
python3 evidence/scripts/formal_xf_economy/bench.py --candidates synthesis              # all ten workloads, baselines too
SYN_POW2=off python3 evidence/scripts/formal_xf_economy/bench.py --candidates synthesis # integer-only rule disabled
SYN_POW2=e8  python3 evidence/scripts/formal_xf_economy/bench.py --candidates synthesis # the rule for e8 only, as proposed
python3 evidence/scripts/formal_xf_economy/candidates/synthesis/selftest.py            # exit 0
python3 evidence/scripts/formal_xf_economy/candidates/synthesis/adversarial_test.py    # exit 0: no LOSSY corpus, no FINDING
python3 evidence/scripts/formal_xf_economy/candidates/synthesis/vectors.py             # exit 0: conformance vectors (--write regenerates)
python3 evidence/scripts/formal_xf_economy/candidates/synthesis/review_fixes_test.py   # exit 0: fixes and disputes (sec 14)
python3 evidence/scripts/formal_xf_economy/candidates/synthesis/review1_test.py        # the reviewers' tests, unchanged: sec 14
python3 evidence/scripts/formal_xf_economy/candidates/synthesis/review2_test.py --only R1,R2,R4,R5,R6,R7,R7g   # R3: sec 14
python3 evidence/scripts/formal_xf_economy/candidates/synthesis/ablation.py            # the §6 and §10 tables
```

## 14. Second review round: findings and status

Two adversarial reviews of the first synthesis draft (2026-12-02): review 1, integrity and extensibility (`review1_test.py`); review 2, canonical form, arithmetic and resources (`review2_test.py`). Both test files are kept unchanged. Status words follow the owner's rule (D24): **fixed** means a mechanism is built here and passes this designer's tests, and is *not* independently verified, so no finding is resolved yet; **disputed** means the evidence below contradicts the finding or the test line, and the dispute is for the reviewer to accept or reject; **stated cost** means the behaviour stays and is now counted in this document.

`review_fixes_test.py` imports both review modules without changing them, re-runs their probes, and gives the evidence for every line that still prints FINDING.

### 14.1 Review 1 (integrity and extensibility)

| # | Finding (severity) | Status | What changed | Evidence; the review-test line now |
|---|---|---|---|---|
| 1 | Canonical form tied to the reader's mode set (major) | fixed | CANON frozen per GROUP version (§4.4); ablation profiles are versions 232/240 | R4 "mode-set coupling": PASS (off→all, e8→all accepted); `vectors.json` G01–G04; `selftest.py` §8 |
| 2 | Encoder hides a `DIGEST` mismatch, depending on the partition (major) | fixed | The encoder checks SPEC 6.6 and sends a mismatching value inline, unchanged; `canon()` raises (§2.2). The reviewer proposed raising; inline-unchanged gives every reader draft.2's `E_DIGEST` whatever the partition | R8: PASS (all 4 partitions `E_DIGEST`); `vectors.json` D01; `selftest.py` §11 |
| 3 | Authentication claim false when the GROUP has a safe-to-ignore child (major) | fixed | Option (b): unknown safe-to-ignore GROUP children are outside the root (§5.1); `groups()` reports them, `encode_group()` carries them | R3 "auth-survives-reencode": PASS; `adversarial_test.py` "auth target" with a GREASE child, through 4 relay kinds |
| 4 | Sec 8 overbroad: `SEEDS` divergence is silent (minor) | fixed; the test line disputed | Seeds inside the leaves; `SEEDS` strict (§2.6, §5.1) | A reader whose `SEEDS` parser reverses form 1 gets `E_DIGEST`. R3 "seeds-outside-root" still FINDING: its divergent reader edits the members after `parse_group` returned, i.e. after the root check; the same edit on `DATA` is also "accepted" (`review_fixes_test.py`). R3 "seeds-root" now False (the root depends on seeds) |
| 5 | `REPR_REF`/`PROV_REF` children lost (minor) | fixed (the reviewer's option 1); the test line disputed | `expand()` returns an inline `VALUE` byte for byte; the drop on any re-encoding is normative (§4.1 F2) | R1 "REPR_REF children": expand keeps them = True; "decode→encode keeps them = False" stays FINDING: `decode()` returns the harness value, which by definition has no slot for them, and draft.2 inline re-encoding drops them too. Harness gap: S-O8 |
| 6 | Refusal scope asserted, not specified (minor) | fixed; the test line disputed | §6.1 normative per-record refusal; `decode_report()` | `decode_report()` on the reviewer's stream: 101 of 151 values, one report (`E_UNKNOWN_CRITICAL`, n = 50). R5 still FINDING because it calls the strict `decode()`, which cannot carry a refusal |
| 7 | GROUP-level columns less durable than inline (minor) | stated cost | §9, weakness 9: durable per-member extensions go in `VEXT`; a generic per-member framing is not defined (an older relay cannot recognise it) | R4 "group-column durability": LIMIT, unchanged; `adversarial_test.py` "R4 VEXT durability": 3 of 4 kept, as inline |
| 8 | Silent loss from header damage understated (minor) | fixed | Reserved twins `0x59`, `0x5B`, `0x0D`, `0x0F` are `E_UNEXPECTED` at the top level of draft.3 streams (§1, §5.3); the per-value figure is stated | Every single-bit flip of W1's GROUP header (40 bits) and of an inline VALUE header (24 bits): 0 silent (`adversarial_test.py` "R6 header flips"; exhaustive over those bits). R6 LIMIT line now reports `E_UNEXPECTED` |
| 9 | Inclusion-proof cost understated (nit) | fixed | Proof = inline record, audit path, n (§5.4) | `adversarial_test.py` "inclusion proof" verifies against the root, for a seeded member |
| 10 | "Not malleable" wording (nit) | fixed | §8 reworded | — |

Review 1 now prints 13 PASS, 3 FINDING (rows 4, 5 and 6, disputed above), 4 LIMIT, 4 INFO.

### 14.2 Review 2 (canonical form, arithmetic, resources)

| # | Finding (severity) | Status | What changed | Evidence; the review-test line now |
|---|---|---|---|---|
| 1 | `SEEDS` reader divergence invisible to the root (major) | fixed; R3 test stops on the fix | Seeds inside the leaves; a failing `SEEDS` is a group error; counter is arbitrary-width big-endian (§2.6) | R3a: the conforming reader now refuses the counter-first writer's group with `E_NONCANONICAL`; the test's unguarded `conf_vals = C.decode(b)` (line 757) raises there, so section R3 cannot finish. R3b reproduced in `review_fixes_test.py`: the roots differ, and a uint64-counter reader gets `E_DIGEST`. `vectors.json` S01–S07 |
| 2 | Canonical form freezes the mode set (major) | fixed | §4.4 | R4: PASS, 6 of 6 cross-profile pairs accepted (before: 0 of 6) |
| 3 | `ru_scaled` pseudo-code relies on unbounded shifts (minor) | fixed in the specification and code; the test lines disputed | §2.4 step 6: `if s ≥ bitlen(mant): 1` before any shift by s | R2 "shift width" and "end to end" still FINDING: their `ru_u64` ports the pre-fix pseudo-code. The reviewer's own port plus the one guard line agrees on all 100,000 of the reviewer's cases and on the end-to-end case (`review_fixes_test.py`); `selftest.py` §10 asserts every shift < 64; 120 rule vectors |
| 4 | Error precedence in MAGS bodies ambiguous (minor) | fixed | Field by field everywhere, including `SEL` (§3) | R6: 5 PASS, 2 INFO (both codes agree); `vectors.json` M01–M14 |
| 5 | Amplification beyond 128× (minor) | fixed | E ≤ 128·L, no additive term (§7) | R7a: PASS (maximum found 128.0×); `vectors.json` A01/A02 |
| 6 | `POW2` reader cost unconditional (minor) | fixed | c* from the first 16 eligible granules; lazy, early-exit exception scan (§4.2) | R7f: 1.1× (before: 4.2 to 6.5×), INFO; bench numbers unchanged |
| 7 | Accepted second encodings via group-level children (minor) | fixed in part; the remainder disputed | Failing or non-canonical `SEEDS`, `SEEDS` v2 and known misplaced records are refused (§1, §2.6); unknown safe-to-ignore children are enumerated as F4 (§4.1) and exposed by `groups()` and `encode_group()` | R5: 1 of 5 alternatives still accepted, the GREASE-type unknown child: refusing it would break D-formal-28 refinement 1 and SPEC §2 GREASE, and draft.2 accepts the same bytes at the top level |
| 8 | Template cache keeps refused groups' data (minor, prototype) | fixed | Accepted-only LRU bounded by bytes (§7) | R7d: PASS (0 cache entries, 0.8 MiB held) |

Review 2 R1 (POW2 exactness against three oracles, about 6 million evaluations) still passes after the changes: 12 PASS, 0 disagreements; R7g linearity: 5 PASS. Run with `--only R1,R2,R4,R5,R6,R7,R7g`, review 2 now prints 27 PASS, 3 FINDING (row 3 twice and row 7, disputed above), 0 LIMIT, 6 INFO; run whole, it stops in R3 on the `E_NONCANONICAL` of row 1.

### 14.3 Re-run after the fixes (2026-12-02, shared 4-core VM; times are vehicle costs)

| command | result |
|---|---|
| `selftest.py` | 935 checks passed, 0 failed, 42 s |
| `adversarial_test.py` | 206 PASS, 0 FINDING, 10 LIMIT, 5 INFO, no LOSSY corpus, 162 s |
| `vectors.py` | 120 rule and 34 stream vectors, 0 failed |
| `review_fixes_test.py` | 8 PASS, 0 FAIL, 5 DISPUTE |
| `review1_test.py` | 13 PASS, 3 FINDING (disputed), 4 LIMIT, 4 INFO, 10 s |
| `review2_test.py --only R1,R2,R4,R5,R6,R7,R7g` | 27 PASS, 3 FINDING (disputed), 6 INFO, 65 s |
| `bench.py --candidates synthesis` (and `SYN_POW2=off`, `=e8`) | every row ok; the §0 table |
