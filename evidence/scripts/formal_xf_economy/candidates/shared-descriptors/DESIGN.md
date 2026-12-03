# Candidate `shared-descriptors`: shared bound descriptors, parametric magnitudes, lineage by position

| | |
|---|---|
| **Extends** | `eca.xf` 1.0.0-draft.2 (`architecture/contracts/exchange-format/SPEC.md`), proposed on the wire as `(major 1, label "draft.3")` |
| **Lens** | Shared uncertainty descriptors and parametric bounds; provenance templates; lineage by sequence index |
| **Files** | `codec.py` (NAME, `encode`, `decode`, `decode_info`), `selftest.py` (52 checks), `ablation.py`, `bench.json` (bench output, `--reps 3`) |
| **Status** | Prototype for the economy investigation. Not part of the contract. File streams only |

## 0. Summary

A stream defines **bound descriptors** once: the bound's kind, sense, derivation, norm, granularity and magnitude type, plus a **magnitude rule** per magnitude array. The rule is `explicit` (the value carries the magnitudes), `const` (one list for every value, with one magnitude broadcast to every granule) or `scaled` (`ε_g = RU(c·ν(x_g) [+ a])`, computed from the value's own data in exactly specified binary64 arithmetic). **Value templates** bind a representation, a descriptor and a provenance template. A **templated value** is then a record of 4 bytes plus its data. Per-value differences ride in small must-understand children: magnitude exceptions, packed `e8` magnitude arrays, lineage by **back-reference** to an earlier value in the stream (the 32-byte digest is recomputed on expansion), seeds. Every templated value **expands to exactly one draft.2 inline `VALUE`**, and digests, requirement checks and verifiers see only that. An optional **`SEAL`** hashes the expanded values, so that a reordered, spliced or truncated stream is detected.

Result: all 8 workloads are lossless. Metadata is 4.0 B/value for the W1, W3 and W4 scalars (draft.2: 59, 69, 57), 12.9 for W2 with lineage (128), 5.1 for W5 per-element bounds (4061), 19.5 for W6 varying per-element bounds (1072) and 33 for the W7 refinement trace (167). None of this relies on generic compression.

## 1. Records added

All new ids are below 32, so each type number is one byte. None is a GREASE id (`31 + 64k`). All new records are **must-understand** (flags `00`), version 1.

| Type | Id | Name | Where | Fixed part | Children (`*` repeatable) |
|---|---|---|---|---|---|
| `0x58` | 22 | `TV` templated value, short form | top level | `tmpl:uvarint  data:byte[rest of body]` | none (no child sequence) |
| `0x5C` | 23 | `TVX` templated value, full form | top level | `tmpl:uvarint  dlen:uvarint  data:byte[dlen]` | `REPR`, `REPR_REF`, `BOUND`, `PROV`, `PROV_REF`, `DIGEST`, `NOTE*`, `SEED`, `VERIFIED`, `MAGS*`, `MEXC*`, `LINKS` |
| `0x60` | 24 | `MAGS` explicit magnitude array | `TVX` | `arr:uvarint  mtype:uvarint  count:uvarint  form:uvarint  payload` | `NOTE*` |
| `0x64` | 25 | `MEXC` magnitude exceptions | `TVX` | `arr:uvarint  mtype:uvarint  n:uvarint  gap:uvarint×n  m:mtype×n` | `NOTE*` |
| `0x68` | 26 | `LINKS` per-value inputs | `TVX` | `n:uvarint  entry×n`, `entry = 0 digest:bytes32` or `d:uvarint` with `d ≥ 1` | `NOTE*` |
| `0x6C` | 27 | `BDESC` bound descriptor | `DEFS` | see 1.1 | `EVIDENCE*`, `NOTE*` |
| `0x70` | 28 | `VTMPL` value template | `DEFS` | `repr:uvarint  bdesc:uvarint  prov:uvarint` | `NOTE*` |
| `0x74` | 29 | `SEAL` segment seal | top level | `n:uvarint  h:bytes32` | `NOTE*` |

The registry changes for existing records:
- `DEFS` gains the children `BDESC*` and `VTMPL*`. Adding children needs no new version (SPEC §2).
- `SEED` and `VERIFIED` (safe-to-ignore, not copy-safe) are also allowed as children of `TVX`, with unchanged flags.
- The stream grammar becomes `HELLO (DEFS | VALUE | TV | TVX | SEAL | ERROR | skipped)*`.

**Numbering.**
- `BDESC` and `VTMPL` each have their own counter from 0, across all `DEFS` in the stream, in stream order. This is exactly like draft.2's `REPR` and `PROV` counters, which `VTMPL` also uses.
- In a `VTMPL`, `0` means *open* (the value supplies that part) and `k ≥ 1` means definition `k − 1`.
- Every `VALUE`, `TV` and `TVX` takes the next **sequence position** `s`, from 0 in stream order. Skipped records take none.

### 1.1 `BDESC`

```
kind:uvarint  sense:uvarint  derivation:uvarint
[ if kind ∉ {exact, unknown}:
    norm:uvarint  gran  mtype:uvarint  rule
    [ if kind ∈ {prob.abs, prob.rel}:  delta:f64  scope:uvarint ]
    [ if kind = dist.moments:          family:uvarint  corr:uvarint  rule ] ]   -- first rule μ, second σ
rule = form:uvarint
       form 0 explicit :  (nothing)
       form 1 const    :  count:uvarint  m₁…m_count:mtype
       form 2 scaled   :  mode:uvarint  c:f64  a:f64          -- mode 0 rn, 1 up (BA64)
```

This is draft.2's `BOUND` fixed part, with the magnitude arrays replaced by rules. Every code table is draft.2's.

### 1.2 `MAGS` payload by `form`
- **0 `raw`:** `count × mtype`.
- **1 `bcast`:** one `mtype` magnitude shared by all `count` granules.
- **2 `pack`**, `e8` only: `base:u8  width:u8  bits:byte[⌈count·width/8⌉]`. Field `j` is bits `j·width … j·width + width − 1` of the little-endian integer formed by `bits`, and the `e8` code is `base + field_j`. This is the "quantized magnitude array relative to a shared exponent": the W6 codes 114…122 take 4 bits each instead of 8.

`MEXC` indices are gap-coded: `idx₀ = gap₀` and `idx_j = idx_{j−1} + 1 + gap_j`, so they are strictly increasing by construction.

`MAGS` and `MEXC` state their `mtype` so that they parse without context (§5). It MUST equal the descriptor's.

## 2. What a templated value means: the expansion rule (normative)

A `TV` or `TVX` at sequence position `s` names template `P = VTMPL[tmpl] = (r, b, p)`. It denotes exactly one draft.2 `VALUE`, built as follows.

1. **`REPR`.** `R` is `REPR` definition `r` if `r` is given. Otherwise it is the value's `REPR` child, or the definition its `REPR_REF` names.
2. **`PROV`.** Start from `Π₀`: `PROV` definition `p`, or the value's `PROV` / `PROV_REF` child. Then:
   - **Inputs.** If `LINKS = (e₁…e_n)` is present, the expanded `INPUTS` lists `Π₀`'s input digests, then `δ(e₁) … δ(e_n)`. Here `δ(0‖h) = h`, and `δ(d)` is the `DIGEST` (SPEC §6.6) of the value at position `s − d`. If `LINKS` is absent, `INPUTS` is `Π₀`'s (present iff `Π₀` has one). `Π₀`'s `INPUTS` keeps its `NOTE`s.
   - **`SEED`, `VERIFIED`.** The value's child if present, else `Π₀`'s.
3. **`DATA`** is `DATA(data)`.
4. **`BOUND`.** If `b` is open, the value's `BOUND` child. Otherwise expand `BDESC` definition `b`:
   - The fixed fields are the descriptor's. Its `EVIDENCE`, `NOTE` and skipped children become the `BOUND`'s.
   - For each magnitude array (`eps`; or `mu`, then `sigma`), let `g` be the required count: 2 for `sense = backward`, otherwise the number of granules of `R`'s shape (SPEC §6.4).
     1. If `MAGS` for this array is present, the magnitudes are its own (`bcast`: `g` copies).
     2. Else, under rule `const(L)`: `L` if `|L| = g`, or `g` copies of `L₁` if `|L| = 1`.
     3. Else, under rule `scaled(mode, c, a)`, for granule `k`:
        - `ε_k = +∞` if the granule holds a NaN or an infinity. This is Rule 1.4 of the uncertainty spec, which the rule therefore satisfies by construction.
        - Otherwise `ε_k = RU_mtype(z_k)`, with `z_k = c ⊗ ν_k`, then `z_k = z_k ⊕ a` if `a > 0`.
        - `ν_k = max_{i∈g_k} |x_i|`, which is 0 for an empty granule. The `x_i` are the elements of `data` widened exactly to binary64.
        - `⊗` and `⊕` are binary64 round-to-nearest-even (mode `rn`) or BA64's `nextUp(RN(·))` (mode `up`, uncertainty Rule 7.1). There is no fused multiply-add and no extended precision, and operations run in the order written.
        - `RU_mtype` is Rule 7.2's conversion: the least `mtype` value ≥ `z`, the identity for f64.
     4. Then each `MEXC` entry for this array replaces `ε_{idx_j}` by `m_j`.
5. **`DIGEST`, `NOTE` and skipped children** of the `TVX` become the `VALUE`'s.

The result is the canonical draft.2 record `VALUE{REPR R, BOUND, PROV Π, DATA, DIGEST?, NOTE*}`, and it MUST pass every draft.2 `VALUE` check (SPEC §4.3). That covers data length, `trit5`, count against granules, backward sense, and the digest. `codec.py` does it literally: it re-encodes the expanded value and parses it with the reference codec's `parse_value`.

**What downstream sees.** Digests, `INPUTS` comparisons, requirement checks, verifiers and Rule 5.3 relays operate on the expanded `VALUE` and on nothing else. Two encodings of the same expanded value, inline or templated, with any rule, are indistinguishable to them. The digest definition is unchanged (§6.6, over `REPR` and `DATA`).

**A rule is an encoding, not a derivation.** `scaled(c, a)` says that the magnitude *equals* `RU(c·ν + a)`. It does not say that the bound was derived from that formula, and a reader MUST NOT treat it as evidence. The bound's `derivation` field is unchanged and keeps its meaning. A rule that rounded differently from the producer's computation is simply not usable, because the encoder must reproduce the producer's magnitudes bit for bit. That is why both `rn` (plain IEEE evaluation, as most producers compute `u·|x|`) and `up` (BA64, as a Rule 7.1 producer computes it) exist.

**Back-references are one hop.** A digest covers only `REPR` and `DATA`, and those never depend on `LINKS`. Resolving `δ(d)` therefore needs only the referenced value's representation (from `DEFS`) and its data, never that value's own lineage.

**`SEAL`.**
- `h₀ = SHA-256(HELLO record bytes)`, which binds the stream's nonce.
- A `SEAL` covering the `n` values since the previous `SEAL` holds `h = SHA-256(h_prev ‖ uvarint(n) ‖ L₁ ‖ … ‖ L_n)`.
- `L_i = SHA-256(critical-only canonical expanded VALUE of value i)`, where "critical-only" removes every descendant with bit 0 = 1, as §6.6 does for `REPR`. A relay that legitimately drops `NOTE`, `SEED` or `EVIDENCE` therefore keeps the seal valid, while everything that affects meaning is covered.
- A wrong `n` or `h` is `E_DIGEST`.
- The writer computes the seal from the values it *intended* to send, not from its bytes. That is what turns context confusion into a detectable error (§6).

## 3. Canonical form and what the decoder rejects

Draft.2's rules carry over unchanged: minimal uvarints, children sorted by type, and a canonical encoding for every record. Each new record's content likewise has exactly one byte string. The decoder rejects the alternatives, so that two readers never disagree about validity or meaning.

| Check (order within the record as listed) | Error |
|---|---|
| `BDESC`: unknown code in any field, or an unknown rule `form` | `E_DOMAIN` |
| `BDESC` `const`: `count = 0`, or `count ≥ 2` with all magnitudes equal (the canonical form is one magnitude, broadcast) | `E_DOMAIN` |
| `BDESC` `scaled`: `mode > 1`; `c` not in (0, ∞); `a` not in [0, ∞) or `−0`; any `scaled` rule on `sense = backward` | `E_DOMAIN` |
| `BDESC`: magnitudes NaN or sign bit set; `delta` outside [0, 1]; `dist.moments` with `norm ≠ max`; backward with `kind ∉ {abs, prob.abs}` (all as `BOUND`) | `E_DOMAIN` |
| `VTMPL`: an index naming a definition not yet defined | `E_REF` |
| `MAGS`: `raw` when `bcast` or `pack` applies; `bcast` with `count < 2`; `pack` with `mtype ≠ e8`, width ∉ 1…7, nonzero padding bits, smallest field ≠ 0 (`base` not the minimum), width not minimal, `base + field > 255`, or not shorter than `raw`; unknown `form`; `arr > 1` | `E_DOMAIN` |
| `MEXC` or `LINKS` with `n = 0`; `TVX` with an empty child sequence (canonical form is `TV`) | `E_DOMAIN` |

**`TV` / `TVX` cross-checks** run after the child sequence, in this order:
1. Template index (`E_REF`).
2. Slots. A slot the template fills MUST NOT also come from the value (`E_DUPLICATE`). An open slot MUST be filled exactly once (`E_MISSING`, or `E_DUPLICATE` for both `REPR` and `REPR_REF`).
3. `REPR_REF` and `PROV_REF` indices (`E_REF`).
4. `LINKS` back-reference `d > s` (`E_REF`).
5. `SEED` or `VERIFIED` in both `Π₀` and the value (`E_DUPLICATE`).
6. Data length against `R` (`E_LENGTH`).
7. Magnitudes:
   - `MAGS`/`MEXC` `arr` beyond the kind's arrays, or `mtype` ≠ the descriptor's, or present with an open bound slot (`E_DOMAIN`);
   - `arr` not increasing (`E_ORDER`/`E_DUPLICATE`), or `MAGS` and `MEXC` for one array (`E_DUPLICATE`);
   - an `explicit` rule without `MAGS` (`E_MISSING`);
   - block rank (`E_SHAPE`);
   - `scaled` not applicable to this value (`E_DOMAIN`). It applies only to float etypes, forward sense, and either `norm = max` or granules of at most one element;
   - counts: `MAGS.count ≠ g`, or a `const` length ∉ {1, g} (`E_SHAPE`);
   - a `MEXC` index ≥ `g` (`E_SHAPE`);
   - **a `MEXC` entry equal to the rule's magnitude** (`E_DOMAIN`). Redundant exceptions would be a malleability channel.
8. Then the expanded `VALUE`'s draft.2 checks (§4.3): `trit5` (`E_DOMAIN`), bound against representation and provenance (`E_DOMAIN`/`E_SHAPE`), and `DIGEST` (`E_DIGEST`).

**`SEAL`:** `n` or `h` mismatch is `E_DIGEST`.

**Encoder freedom that remains,** and why it is harmless:
- which values share a template; which rule a descriptor uses; inline `VALUE` or `TV`;
- `MEXC` or `MAGS` override under a `const`/`scaled` rule; a literal digest or a back-reference; which of two identical earlier values to reference.

This is the freedom draft.2 already has between `REPR` and `REPR_REF`. All of it disappears on expansion, which is what digests, seals and verifiers use. So "one byte string per message for a given encoder policy" holds, while two encoders can still differ. A stricter profile could pin the policy, for example "`MEXC` iff shorter" or "nearest back-reference". `selftest.py` exercises 26 rejections and the expected-accept cases.

## 4. Criticality (Rule 5.1)

| Record | Flag | Why |
|---|---|---|
| `TV`, `TVX` | must | A value. Ignoring it would also shift every later sequence position, so later back-references would silently change meaning |
| `BDESC`, `VTMPL` | must | They define the meaning of other records (Rule 5.1: templates, defaults and contexts change what others say) |
| `MAGS`, `MEXC` | must | They are the bound's magnitudes. Ignoring them would let a reader believe the rule's magnitudes, which are a different statement |
| `LINKS` | must | They extend `INPUTS`, which is must-understand (audit B8) |
| `SEAL` | must | Integrity, like `DIGEST`: a reader that ignored a failing seal would accept a stream the writer did not send |
| `SEED`, `VERIFIED` in `TVX` | ignorable, not copy-safe (unchanged) | They describe the value's exact content. A relay that changes the value drops them (Rule 5.3), exactly as inside `PROV` |
| `EVIDENCE` in `BDESC` | ignorable, not copy-safe (unchanged) | It applies to every value using the descriptor. A relay that changes one value's bound drops it *for that value*: it re-encodes that value with another descriptor, or inline |

A draft.2 reader cannot misread any of this. A file stream declares `draft.3`, which a draft.2 reader refuses at the `HELLO` (`E_NO_COMMON`, before any value). A mislabelled stream fails at the first `BDESC` with `E_UNKNOWN_CRITICAL`. Both are verified in `selftest.py`.

## 5. Versioning, negotiation, superset

- **Superset.** Every draft.1 or draft.2 stream decodes exactly as before. `codec.py` hands them to the reference codec, and `selftest.py` checks inline and `DEFS` streams of W2, W4, W6 and W7. A draft.3 stream may also mix inline `VALUE`, `DEFS`/`REPR_REF` and templated values freely.
- **Negotiation.** A writer offers `[draft.2, draft.3]`. The §8.2 selection picks draft.3 only when both sides read it; with a draft.2 peer it writes inline. A writer of a file declares exactly one version, so a file that uses templates needs a draft.3 reader for as long as it is kept (meta-architecture rule M2).
- **Extension.** New rule forms, `MAGS` forms or `LINKS` entry kinds are new code-table values. An older reader rejects them with `E_DOMAIN` rather than misreading, as with new `etype`s.
- **Context-free parsing.** Every new record parses from its own bytes. `TV`'s data fills its body; `TVX` carries `dlen`; `MAGS` and `MEXC` carry their `mtype`. A structural walker (indexer, filter-by-type relay, archive scanner) needs no `DEFS`. Only *expansion* needs context.

## 6. Archival, random access, context confusion

**Context needed to decode one value in isolation:**
1. the `HELLO`;
2. every `DEFS` before the value (in the benchmark, one `DEFS` right after the `HELLO`, 65 to 757 B; column "ctx" below);
3. the value's record;
4. only if it has `LINKS` back-references, the *data* of each referenced value: one hop, never a chain (§2). W2 needs 2 other values per value; W7 needs 1.

Finding value `s − d` needs an index of value offsets. That is a header-only scan, since records are self-delimiting and need no context, or a stored index of 8 B per value. Compared with draft.2 inline, which needs nothing but the record, this is the price. It is the same price draft.2 `REPR_REF`/`PROV_REF` already pay, and the same rule applies: **an archive keeps streams whole**, or at least `HELLO` + `DEFS` + every record a kept value refers to.

**Truncation.**
- Every reference points backward, so a prefix of a valid stream that ends at a record boundary is a valid stream; a cut inside a record is `E_TRUNCATED`.
- Without `SEAL`, a reader cannot tell a truncated stream from a complete one. That is true of draft.2 too.
- With `SEAL`, `decode_info` reports how many leading values are sealed. Values after the last seal are *unconfirmed*, and acting on them is a policy decision. Sealing every `K` values costs about `36/K` B per value and bounds what a cut can make unconfirmed.

**Reordering and filtering.**
- Moving a `DEFS` after its first use fails (`E_REF`).
- Reordering, dropping or inserting *values* changes sequence positions. Every later back-reference then resolves to a different value, **silently**: wrong lineage, with no error. `selftest.py` shows a swap accepted without `SEAL`, and caught with it (`E_DIGEST`).
- Rule: a component that removes, inserts or reorders values MUST expand and re-encode at least every later value that has `LINKS`. In practice it re-encodes the stream, which is what an encoder does anyway. Digest-based draft.2 `INPUTS` do not have this hazard, and that is the main cost of the 30× saving on lineage.

**Copying a value into another stream (context confusion).**
- A `TV`/`TVX` copied as bytes resolves its template index, and its back-references, in the *new* stream. The result is `E_REF` if the index is undefined there, `E_LENGTH` if the representation size differs, and otherwise **a valid value with another stream's metadata**. `selftest.py` copies a W4 `TV` into a W1 stream: it is accepted with `op = arith.add` and an `abs` bound instead of `arith.mul` and `exact`.
- Rules:
  1. a value leaves its stream only expanded (as an inline `VALUE`), or re-encoded against the destination's definitions;
  2. `TV`/`TVX` bytes are never spliced.
- `SEAL` makes a violation detectable whenever the writer seals what it *meant* to send: the spliced stream above fails with `E_DIGEST`.
- `DIGEST` alone would not catch it, because it covers `REPR` and `DATA` but not the bound or the provenance.

## 7. Security considerations

- **Allocation.**
  - Every count is checked against the bytes present (SPEC §4 rule 2) before allocation.
  - The one exception by design is `MAGS bcast`, whose `count` is checked against the value's granule count *before* any magnitude is materialized (verified with `count = 2⁴⁰`: `E_SHAPE`, no allocation).
  - Expansion is linear in the bytes present. Granule count ≤ element count ≤ 5 × `DATA` bytes (`trit5`), so a broadcast or scaled rule yields at most 5 magnitudes, 40 B as binary64, per data byte.
  - Readers SHOULD keep magnitudes in rule form until needed.
- **CPU.**
  - A `scaled` rule costs one pass over the data.
  - A back-reference costs one SHA-256 of the referenced value's `REPR + DATA`, memoized, so at most once per value.
  - `SEAL` costs one SHA-256 over each expanded critical-only value, which is what `DIGEST` costs.
- **Memory for lineage.** A reader must be able to resolve any earlier position, so it retains 32 B per value (eager digests) or the values themselves. An unbounded session stream therefore has unbounded state. Open issue: a declared reference window.
- **Floating-point determinism is now on the decode path.**
  - Before, magnitudes were literal bytes. A `scaled` rule makes the *expanded bound* depend on binary64 evaluation.
  - That evaluation is exactly specified (IEEE 754 RN multiply and add, `nextUp`, and the Rule 7.2 conversion; no FMA, no extended precision). But a C or Go implementation built with FP contraction (`c*nu + a` fused) or x87 arithmetic would compute different magnitudes from the same bytes. That is a parser differential on meaning.
  - Conformance vectors MUST include rule evaluations at rounding boundaries (an `e8` power-of-two edge, a `nextUp` edge, subnormal `ν`, overflow to +∞).
  - This is the same discipline BA64 already demands of satisfaction checks.
- **Integrity.** `SEAL` and `DIGEST` are unkeyed. They detect accidents and buggy relays, not an attacker who can rewrite the stream: such an attacker recomputes them. Authentication remains `AUTH` and open issue X-O1.
- **Malleability.** Redundant `MEXC` entries, non-canonical `MAGS`, an empty `TVX` and equal-valued `const` lists are rejected. The remaining encoder freedom (§3) never reaches the expanded form. A covert channel of a few bits per value through template choice exists, as it does in draft.2 through `REPR_REF`.
- **Fitting is encoder-side only.** A decoder evaluates rules and never searches, so a hostile stream cannot make a reader fit anything.

## 8. Measurements

`python3 evidence/scripts/formal_xf_economy/bench.py --candidates shared-descriptors --reps 3` gives the following metadata bytes per value. All rows are lossless. Raw output is in `bench.json`.

| Workload | values | payload B | xf-inline | xf-defs | inline+zlib9 | inline+lzma | **shared-descriptors** | meta % of payload | enc s | dec s |
|---|---|---|---|---|---|---|---|---|---|---|
| W1 scalars, per-value bound | 10000 | 80000 | 59.00 | 32.01 | 5.14 | 2.69 | **4.01** | 50.2%¹ | 0.37 | 0.56 |
| W2 scalars + 2 lineage digests | 10000 | 80000 | 127.99 | 133.91 | 63.99 | 27.75 | **12.88** | 161% | 0.42 | 0.72 |
| W3 supervisor decisions (i8) | 10000 | 10000 | 69.00 | 34.01 | 0.29 | 0.41 | **4.02** | 402% | 0.30 | 0.63 |
| W4 mixed scalars, 4 bound kinds | 10000 | 80000 | 56.91 | 28.61 | 3.81 | 3.28 | **4.08** | 51.0% | 0.47 | 0.54 |
| W5 f32[1000], uniform element bound | 1000 | 4000000 | 4061.04 | 4028.09 | 27.93 | 12.30 | **5.14** | 0.13% | 0.46 | 0.82 |
| W6 f32[1000], varying element bound | 100 | 400000 | 1072.41 | 1076.48 | 537.73 | 368.08 | **19.54** | 0.49% | 0.83 | 0.14 |
| W7 refinement trace + lineage | 50 | 400000 | 167.16 | 172.28 | 52.92 | −71.52 | **33.12** | 0.41% | 0.009 | 0.008 |
| W8 f64[1000,1000], tensor bound | 1 | 8000000 | 114.00 | 125.00 | 173.00 | 2788.00 | **114.00** | 0.001% | 0.024 | 0.056 |

¹ 50.2% of an 8-byte payload: 4 B per value.

Times are pure Python and the median of 3. The decoder re-encodes and re-parses every expanded value through the reference codec, which roughly doubles decode time; a direct expansion would not need to. Compare bytes first.

**Where the bytes go,** per value, with `HELLO` + `DEFS` + `SEAL` amortized:

| Workload | Per-value record | Bytes |
|---|---|---|
| W1, W3, W4 | `TV`: type 1 + version 1 + length 1 + template index 1, then the data | 4 |
| W5 | `TV` with a 2-byte length | 5 |
| W2 | `TVX` (5: header, template, `dlen`) + `LINKS` (header 3, `n` 1, two back-references of 2 B each, 4) | ≈ 13 |
| W6 | `TVX` (7) + `SEED` (11). The magnitudes cost **0**: the encoder fitted `scaled(rn, c = 0.020004…, a = 9.92e−5)` and reproduced all 100,000 `e8` magnitudes exactly from the f32 data (the producer's true model was `0.02·|x| + 1e−4` evaluated on the f64 value) | 18 |
| W7 | `TVX` (7) + one tensor magnitude as `MEXC` (15) + `LINKS` back-reference to the previous iterate (5). The first iterate (origin `fallback-output`) is a singleton, written inline | ≈ 27 |
| W8 | One value: written inline, exactly the draft.2 bytes | — |

**Ablation:** what each mechanism buys (`ablation.py`), in metadata B/value. "ctx" is the bytes of `HELLO` + `DEFS`, the context a reader must keep. Generic compression is applied to the *full* stream and reported separately; the design does not rely on it.

| Workload | inline | defs | tmpl | +param | +refs | full | full+zlib | full+lzma | ctx (B) |
|---|---|---|---|---|---|---|---|---|---|
| W1 | 59.00 | 32.01 | 20.01 | 4.01 | 4.01 | 4.01 | 0.48 | 0.05 | 112 |
| W2 | 127.99 | 133.91 | 89.99 | 75.00 | 12.87 | 12.88 | 5.25 | 4.43 | 112 |
| W3 | 69.00 | 34.01 | 4.01 | 4.01 | 4.01 | 4.02 | 0.12 | 0.08 | 114 |
| W4 | 56.91 | 28.61 | 9.54 | 4.08 | 4.08 | 4.08 | 1.31 | 1.02 | 798 |
| W5 | 4061.04 | 4028.09 | 5.11 | 5.11 | 5.11 | 5.14 | 3.96 | 9.23 | 106 |
| W6 | 1072.41 | 1076.48 | 499.94 | 19.18 | 19.18 | 19.54 | 10.49 | 5.52 | 118 |
| W7 | 167.16 | 172.28 | 63.76 | 63.76 | 32.40 | 33.12 | 10.56 | -93.92 | 178 |
| W8 | 114.00 | 125.00 | 114.00 | 114.00 | 114.00 | 114.00 | 173.00 | 2788.00 | 41 |

Reading the ablation:
- **Templates alone** (descriptors with `const`/`explicit` rules) already remove the shape and provenance repetition. W3 and W5 reach their floor here.
- **Parametric rules** remove per-value magnitudes for W1, W4 and W6 (W6: 500 → 19 B, because `pack` at 4 bits per granule was the best explicit form).
- **Back-references** remove the 32-byte lineage digests (W2: 75 → 12.9; W7: 64 → 32). This is the part generic compression cannot do: `inline+lzma` still pays 27.75 B/value on W2, because digests are incompressible.
- **`SEAL`** costs 36 B per stream: 0.004 to 0.7 B/value here.
- Under zlib/lzma, the compact stream drops further (W1: 0.05 B/value with lzma). The remaining per-value cost is the TLV header and template index, which a run-length or batching layer would remove; that is the other lenses' territory.

## 9. Implementation complexity

`codec.py`: 888 lines, about 780 of them code (tokenizer count). It reuses the reference codec for every draft.2 record (parse, encode, canonical `REPR`, magnitude encoding, `parse_value` checks).

| Part | Lines | Holds |
|---|---|---|
| Registry and magnitude arithmetic | ≈ 135 | `RU` per `mtype`, granule norms, rule evaluation, canonical `MAGS` form |
| Encoder | ≈ 265 | Grouping, the rule fitter (exact-ratio candidates; for quantized `mtype`s a max-overlap interval sweep over `c` and a refined grid over `a`, with refits on misses), definitions, per-value records, seal |
| Decoder | ≈ 455 | Child-sequence rules for the new registry, parsers for the 8 records, expansion, seal check, legacy delegation |

A reader that does not encode needs the decoder and the magnitude part, about 590 lines of Python atop a draft.2 reader. The encoder's fitter, about 90 lines, is policy and not part of the format: a producer that knows its error model passes the rule directly.

## 10. Weaknesses (honest list)

1. **The per-value floor is 4 B for a scalar** (type, version, length, template). W3's decisions cost 4.02 B/value against 0.29 for `inline+zlib9`, and W1 4.01 against 2.69 for `inline+lzma`. Descriptors cannot remove the TLV header itself; batching values under one record can, at a cost in random access and per-value extensibility.
2. **Lineage by position is fragile.** Removing, inserting or reordering values silently re-targets later back-references unless the stream is re-encoded. `SEAL` detects it but is optional and unkeyed. Digest `INPUTS` (draft.2) are position-independent; this design trades that robustness for 30 B per reference.
3. **Context dependence.** Losing `DEFS` makes every templated value undecodable, and a spliced `TV` is silently wrong without `SEAL`. Archives must keep streams whole, as with draft.2 references, but the dependence now covers bounds as well, not just `REPR`/`PROV`.
4. **Reader state for back-references grows with the stream** (32 B per value). There is no window bound yet.
5. **Floating-point evaluation enters decoding.** `scaled` rules require bit-exact binary64 (no FMA contraction, no x87). A non-conforming build silently expands different magnitudes: a parser differential on meaning. It needs targeted vectors, and no independent implementation has tried it.
6. **Scaled rules are narrow on purpose:**
   - only one affine form, `c·ν + a`;
   - only float etypes and forward sense;
   - `l1`/`l2` only on single-element granules, because an ordered BA64 accumulation would be needed otherwise;
   - nothing for magnitudes that follow the iteration count (W7's halving) or the value's position.

   Those fall back to `explicit`/`const` plus exceptions.
7. **Lossless compaction of non-`e8` magnitude arrays is not provided.** `pack` is `e8`-only. A per-element f32/f64 bound that varies and follows no rule still costs its full width; the cure is a producer choosing `e8` (Rule 7.2 makes that sound), which changes the rich form.
8. **The encoder must find rules.**
   - The fitter is heuristic. It uses a 3000-pair sample with up to 3 refits, takes 0.8 s for W6 in Python, and a worse fit costs exceptions (the first fit gave 1.8 B/value of them on W6).
   - A streaming encoder must fit on a prefix or be told the model.
   - Two encoders will produce different bytes for the same values. Bytes are canonical per record, not per value list.
9. **Per-value seeds are not reduced** (11 B/value in W6). A provenance rule such as "seed = base + position" would do it, but was not added.
10. **`SEAL` cost and semantics.** It costs one SHA-256 over every expanded value at both ends; for large tensors that is what `DIGEST` costs. Values after the last seal are only "unconfirmed", and the policy for them is left to the reader.
11. **The prototype is a prototype:**
    - file streams only (session streams are handed to the draft.2 codec);
    - no Appendix A diagnostic form and no conformance vectors for the new records;
    - the decoder validates by re-encoding each expanded value;
    - one author, no independent implementation.
12. **A draft.2-only reader cannot read these files at all.** Interoperability with older readers is by negotiation (write inline to them), not by graceful degradation.

## 11. Reproduce

```bash
cd /home/user/sq0
python3 evidence/scripts/formal_xf_economy/bench.py --candidates shared-descriptors --reps 3
python3 evidence/scripts/formal_xf_economy/candidates/shared-descriptors/selftest.py   # 52 checks, exit 0
python3 evidence/scripts/formal_xf_economy/candidates/shared-descriptors/ablation.py   # about 40 s
```
