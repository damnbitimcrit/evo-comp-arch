# Candidate `columnar-batches`: eca.xf `BATCH` records

**Lens:** batching and columnar layout. A `BATCH` record carries `n` values as a struct of arrays: batch-local *templates* (ordinary `REPR`, `BOUND` and `PROV` records), *selector* columns that pick a template per value, *magnitude* columns, a *lineage* column of intra-stream references, a *seed* column, and one *payload* column. The batch is defined to **expand to exactly `n` draft.2 `VALUE` records**, and every check, digest, requirement and verifier operates on that expansion. Inline `VALUE` and `DEFS` remain valid in the same stream, so a draft.2 stream is a valid stream of this design.

| | |
|---|---|
| Files | `codec.py` (the codec), `selftest.py` (41 groups of checks: round trips under five policies, the draft.2 superset, 26 one-fault rejections), `ablation.py` (batch size, lineage scope, producer hint, byte breakdown, generic compression) |
| Run | `cd /home/user/sq0 && python3 evidence/scripts/formal_xf_economy/bench.py --candidates columnar-batches --reps 3` |
| Status | Prototype. Record ids 33–39 and the label `draft.3` are placeholders. Nothing here has been checked by a blind implementation |

## 0. Result

Metadata bytes per value (total bytes minus payload, divided by the number of values; `bench.py`, all rows checked lossless). The design's numbers use the reference encoder policy (§6) and no generic compression.

| Workload | draft.2 inline | draft.2 `DEFS` | inline+zlib9 | inline+lzma | **columnar-batches** | What remains |
|---|---|---|---|---|---|---|
| W1 scalars, per-value bound | 59.00 | 32.01 | 5.14 | 2.69 | **0.03** | template and record headers, amortised over 4,096 values |
| W2 scalars + 2 lineage digests | 127.99 | 133.91 | 63.99 | 27.75 | **3.90** | two back-references, about 1.9 B each |
| W3 supervisor decisions (i8) | 69.00 | 34.01 | 0.29 | 0.41 | **0.03** | the same |
| W4 mixed scalars, 4 kinds, 12 provenances | 56.91 | 28.61 | 3.81 | 3.28 | **0.98** | selectors: 2 bits for the bound, 4 for the provenance |
| W5 f32[1000], uniform per-element bound | 4061.04 | 4028.09 | 27.93 | 12.30 | **0.36** | a `CONST` column holding one magnitude |
| W6 f32[1000], varying per-element e8 bound | 1072.41 | 1076.48 | 537.73 | 368.08 | **501.41** (1.46 with the producer's declared noise model, §9.3) | a 4-bit dictionary column |
| W7 refinement trace, lineage | 167.16 | 172.28 | 52.92 | −71.52 | **17.66** | 8 B of f64 magnitude, 6.5 B of lineage |
| W8 one 8 MB matrix | 114.00 | 125.00 | 173.00 | 2788.00 | **114.00** | written inline, so identical to draft.2 |

The lzma figure for W7 is negative because lzma compresses the inline stream better than it compresses the payload alone. Lzma is not a baseline for metadata there.

The two costs generic compression cannot remove are both removed by the design:
- **Lineage digests** (64 B per value under zlib in W2) become references to earlier values. The reader recomputes the digest. W2 drops to 3.9 B per value, close to the information content of two random choices among about 10⁴ earlier values (≈ 3.3 B).
- **Per-element bounds** are not compressed by the format, but a column states them once (W5) or by a rule over the data (W1, W2, and W6 when the producer declares its model).

Each batch remains a random-access unit, whereas compression makes the whole stream the unit.

## 1. How it sits in eca.xf

- **New top-level record `BATCH`, must-understand.** Draft.2 readers reject it with `E_UNKNOWN_CRITICAL`, which is what §2 wants: refuse rather than misread.
- **Version signalling.** The records belong to a hypothetical revision labelled `draft.3`:
  - a file stream that contains a `BATCH` declares `(1, "draft.3")` in its `HELLO`;
  - a session uses `BATCH` only once `SELECT` has fixed `draft.3`;
  - a writer that emits no `BATCH` labels its stream `draft.2`, so draft.2 readers can still read it (the codec does this; W8 is byte-identical to the baseline);
  - a `draft.3` reader reads draft.1 and draft.2 streams (§7.5 archival rule).
- **Superset.** Inside a `draft.3` stream, inline `VALUE`, `DEFS` and `BATCH` records may be interleaved in any order. `BATCH` templates are not `DEFS` and do not advance the `DEFS` counters.
- **Stream value ordinal.** Every value in a stream has an ordinal: 0, 1, 2, … in stream order. An inline `VALUE` takes one ordinal and a `BATCH` takes `n` consecutive ones. `DEFS`, `ERROR` and skipped records take none. Ordinals exist only for lineage back-references (§2.4).

## 2. Records added

`type = id·4 + flags`. Every record is version 1. Ids 33–39 avoid GREASE (31, 95) and the ids 22–32 used by the other candidates.

| id | Type | Name | Flags | Fixed part | Children (`*` repeatable) | Required | Parent |
|---|---|---|---|---|---|---|---|
| 33 | `0x84` | `BATCH` | must | `n:uvarint`, 1 ≤ n ≤ 2²⁰ | `REPR*`, `BOUND*`, `PROV*` (templates), `NOTE*`, `SEL*`, `MAGS*`, `LINKS`, `SEEDS`, `DIGESTS`, `PAYLOAD` | `REPR` ≥ 1, `BOUND` ≥ 1, `PROV` ≥ 1, `PAYLOAD` = 1 | top level (`draft.3`) |
| 34 | `0x88` | `SEL` | must | `field:uvarint` (0 `REPR`, 1 `BOUND`, 2 `PROV`), `w:uvarint` (1–20), then ⌈n·w/8⌉ bytes: n indices of w bits, LSB-first, zero padding | `NOTE*` | — | `BATCH` |
| 35 | `0x8C` | `MAGS` | must | `tmpl:uvarint mtype:uvarint M:uvarint mode:uvarint`, then by mode (§2.3) | `NOTE*` | — | `BATCH` |
| 36 | `0x90` | `LINKS` | must | `L:uvarint d:bytes32×L R:uvarint (len:uvarint c:uvarint)×R entries [xchk:bytes32]` (§2.4) | `NOTE*` | — | `BATCH` |
| 37 | `0x95` | `SEEDS` | ignorable, not copy-safe (as `SEED`) | `form:uvarint`; form 0: `(c:uvarint byte×(c−1))×n` (c = 0: no seed); form 1 (counter): `w:uvarint` (1–64), `start:byte×w` | `NOTE*` | — | `BATCH` |
| 38 | `0x98` | `DIGESTS` | must | `alg:uvarint` (1 = SHA-256), `root:bytes32` | `NOTE*` | — | `BATCH` |
| 39 | `0x9C` | `PAYLOAD` | must | blob: the values' `DATA` bodies concatenated in value order | — | — | `BATCH` |

**Child order.** The templates (`0x20`–`0x2C`) precede `SEL`, `MAGS`, `LINKS`, `SEEDS` and `DIGESTS`, and `PAYLOAD` comes last. A streaming reader therefore meets all the metadata before the data, as with `VALUE`. Within one template type, templates keep their relative order, which is significant (rule 7).

### 2.1 Templates

A template is an ordinary eca.xf record with its ordinary layout and children (`NOTE`, `AFFINE`, `EVIDENCE`, `VERIFIED`, unknown ones). The per-value parts are moved to columns:
- **A `BOUND` template whose kind carries magnitudes has `count = 0`.** Its magnitudes, and for `dist.moments` both `μ` and `σ`, come from the template's `MAGS` column. The kind, sense, derivation, norm, granularity, block, `mtype`, `delta`, `scope`, `family`, `corr` and `EVIDENCE` stay in the template.
- **A `PROV` template has no `INPUTS` and no `SEED` child.** Those come from `LINKS` and `SEEDS`. Origin, producer, op and `VERIFIED` stay in the template.

### 2.2 Selectors

`SEL` for field `f` is present if and only if the batch has two or more templates of that field. Its width is `w = bitlen(T_f − 1)`. With a single template, every value uses template 0 and no bytes are spent.

### 2.3 Magnitude columns

There is one `MAGS` per magnitude-carrying `BOUND` template, in template order. The column holds the magnitudes of the values that use that template, in value order: `M = Σ G_i`, where `G_i` is:
- the granule count of the value's shape (forward sense);
- 2 (backward sense);
- twice the granule count (`dist.moments`: `μ` then `σ`).

| mode | Payload | Meaning |
|---|---|---|
| 0 `PLAIN` | `m:mtype × M` | as listed |
| 1 `CONST` | `m:mtype` (M ≥ 1) | all M magnitudes equal `m` |
| 2 `DICT` | `k:uvarint` (k ≥ 2), `e:mtype × k` strictly increasing, then ⌈M·w/8⌉ bytes of w-bit indices, `w = bitlen(k−1)` | magnitude `j` is `e[idx_j]` |
| 3 `DERIVED` | `a:f64 b:f64 nx:uvarint (gap:uvarint m:mtype)×nx` | magnitude `j` is the listed exception, or else `RU_mtype(fl(fl(a·ν_j) + b))` |

`DERIVED` details:
- `ν_j = max |x|` over the elements `x` of granule `j`, taken from the value's own `DATA` in binary64. The widening from f32, f16 or bf16 is exact.
- If the granule contains a NaN or an infinity, the magnitude is +∞ (uncertainty Rule 1.4).
- `fl` is binary64 round-to-nearest, with two separately rounded operations: no fused multiply-add.
- `RU_mtype` is §6.4's upward rounding.
- Exception positions are gap-coded: `j_k = j_{k−1} + gap_k + 1`, with `j_0 = gap_1`.
- Applicable only to kinds `abs`, `rel`, `prob.abs` and `prob.rel` with forward sense and norm `max`, on float etypes without `AFFINE`.
- This is a **lossless encoding of the stated magnitudes**, not a statement that the bound follows from a model. Whatever the rule does not reproduce bit for bit is an exception. W1 and W2 bounds are the R-ADD/R-MUL local error `u·|ŷ|`, so `a = 2⁻⁵³` (W1) or `2⁻⁵²` (W2), `b = 0`, with no exceptions.

### 2.4 Lineage column

The counts are run-length coded: `R` runs of `(len, c)`, with `len ≥ 1`, adjacent `c` different, and the lengths summing to `n`. For value `i`:
- `c_i = 0` means no `INPUTS` child;
- `c_i = k + 1` means `INPUTS` with `k` digests.

Then come the entries of all values in order, `k` per value:
- `e = 0`, followed by `x:uvarint`: the literal `d[x]` from the batch's digest table;
- `e ≥ 1`: a **back-reference** to the value at stream ordinal `o_i − e`. Its digest (§6.6, computed by the reader) is the input digest.

A back-reference can name an earlier value in the same batch or, under the default policy, any earlier value in the stream. `xchk` is present if and only if at least one back-reference leaves the batch (target ordinal `< o_B`, the batch's first ordinal). It is SHA-256 over the concatenation of the resolved digests of those external references, in entry order (§7.3).

### 2.5 Digests

If `DIGESTS` is present, every value of the batch carries a `DIGEST` (draft.2 §6.6) in the expansion. `root` is SHA-256 over the concatenation of the `n` value digests. One 32-byte check guards all `n` values. A batch is homogeneous in this respect: the encoder starts a new batch when digest presence changes.

## 3. Expansion rule (normative)

A `BATCH` with fixed part `n`, at stream ordinals `o_B … o_B + n − 1`, **is** the sequence of `n` `VALUE` records `V_0 … V_{n−1}`, in that stream position. Let `r_i`, `b_i`, `p_i` be the selected template indices (0 when there is no `SEL`). Then:

| Field of `V_i` | Content |
|---|---|
| `REPR` | the `REPR` template `r_i` verbatim, with all its children |
| `BOUND` | template `b_i` verbatim, with its magnitude array(s) replaced by the next `G_i` magnitudes of `MAGS[b_i]` (the first `G_i/2` as `μ` and the rest as `σ` for `dist.moments`) and `count = G_i` (or `G_i/2`) |
| `PROV` | template `p_i` with its children, plus `INPUTS` with the `c_i − 1` resolved digests when `c_i > 0`, plus `SEED` when `SEEDS` gives value `i` a seed. Children are re-sorted canonically |
| `DATA` | the `i`-th slice of `PAYLOAD`, sized by `REPR_i` (§6.2) |
| `DIGEST` | present when `DIGESTS` is present: `{alg 1, SHA-256(canonical REPR_i ‖ DATA record_i)}` |
| `NOTE`, unknown children of `VALUE` | none. A value that has them is written inline |

The `NOTE` children and unknown safe-to-ignore children of the `BATCH` itself annotate the batch record. They are not copied into the values.

Consequences:
- **Digests** (`DIGEST`, the digest a back-reference resolves to, `xchk`, `root`) are computed over the expanded `REPR` and `DATA`. That is exactly §6.6: the template is the value's `REPR`, so a value has the same digest whether it travels inline or in a batch.
- **Requirement checks and verifiers** see `V_i`: the full kind, sense, derivation, norm, granularity, magnitudes, origin, producer, op, input digests, seed and attestation. A `VERIFIED` in a shared `PROV` template attests each value that uses it.
- **Draft.2's `VALUE` cross-checks** (§4.3) apply to every `V_i`. `count`-against-granules and `DATA` length hold by construction, so they are enforced as column-length checks (`E_SHAPE`, `E_LENGTH`).
- **Moving a value out of a batch** (a relay, an archive extract, a verifier request) means emitting `V_i` as an inline `VALUE`. That is always possible, and the result is self-contained: input digests are literal.

`selftest.py` checks that expansions pass the draft.2 reference reader: decode a batch stream, re-encode inline, decode with `xf.decode_stream`.

## 4. Canonical form and what the decoder rejects

**Principle.** Information-free freedom is rejected, so each set of encoder choices has exactly one byte string. Choices that select between equally valid expressions of the same expanded values are **encoder policy**:
- batch boundaries, and inline versus batch;
- the `MAGS` mode, and `DERIVED`'s `(a, b)`;
- literal versus back-reference, and which earlier copy of a repeated digest a reference names;
- the `SEEDS` form.

These choices are visible in the diagnostic form, as draft.2 already does with `REPR` versus `REPR_REF`. A reader MUST NOT reject a well-formed choice that is merely suboptimal. Two readers then agree on acceptance (the list below is complete) and on meaning (the expansion is a function of the bytes).

**Diagnostic form (Appendix A addition).**
- `{"t":"BATCH", "values":[expanded VALUE objects], "enc":{"mags":[{"mode":…, "a":…, "b":…}…], "links":[[{"ref":e} | "lit", …] per value], "seeds":"plain"|"counter"}, "notes", "unknown"}`.
- Everything else is a function of these: template tables in first-use order, `SEL` widths, dictionary tables, exception lists, runs, the literal table and `xchk`.
- Re-encoding reproduces the bytes. `selftest.py` checks `encode(decode(b)) == b` under five policies.

**Rejections, in the order a reader meets them** (draft.2 §4: depth-first, then required groups, then cross-checks):

| Step | Check | Error |
|---|---|---|
| fixed part | `n` ∈ [1, 2²⁰] | `E_DOMAIN` |
| children | §3 rules 1–8 as draft.2. `SEL` fields strictly increasing (`E_ORDER`), repeated (`E_DUPLICATE`); `MAGS.tmpl` strictly increasing | `E_ORDER` … |
| `SEL` | field ∈ {0,1,2}; `w` ∈ [1,20]; bytes present; padding bits zero | `E_DOMAIN`, `E_TRUNCATED` |
| `MAGS` | `mtype` known; mode ∈ 0–3; `M = 0` only with `PLAIN`; counts × sizes fit (§4 rule 2); magnitudes not NaN or negative; `DICT`: `k ≥ 2`, entries strictly increasing (`E_ORDER`), index < k (`E_REF`), every entry used; `DERIVED`: `a`, `b` finite with sign bit clear, exception position < M | `E_DOMAIN` unless stated |
| `LINKS` | table digests distinct; runs: `len ≥ 1`, adjacent counts differ, total `n` (`E_SHAPE`); some `c > 0`; literal index < L (`E_REF`); table in first-use order (`E_ORDER`); every entry used; target ordinal ≥ 0 (`E_REF`) | `E_DOMAIN` unless stated |
| `SEEDS` | form ∈ {0,1}; counter width 1–64 without overflow; at least one seed. **Safe-to-ignore: any failure skips the column** (rule 3.8) | — |
| `DIGESTS` | `alg = 1` | `E_DOMAIN` |
| required groups | `REPR`, `BOUND`, `PROV` ≥ 1; `PAYLOAD` exactly 1 | `E_MISSING`, `E_DUPLICATE` |
| C1 templates | no two byte-identical templates of a field (`E_DOMAIN`); a magnitude-carrying `BOUND` template has count 0 (`E_SHAPE`); a `PROV` template has no `INPUTS` or `SEED` (`E_DOMAIN`) | |
| C2 selectors | `SEL` present iff `T_f ≥ 2` (`E_MISSING`, `E_UNEXPECTED`); `w = bitlen(T_f − 1)` (`E_DOMAIN`); index < `T_f` (`E_REF`); **templates in first-use order** (`E_ORDER`); every template used (`E_DOMAIN`) | |
| C3 payload | length = Σ sizes (`E_LENGTH`); `trit5` bytes and padding (`E_DOMAIN`) | |
| C4 per value | backward sense needs op `linalg.solve` and tensor granularity (`E_DOMAIN`); forward block rank = tensor rank (`E_SHAPE`) | |
| C5 magnitudes | one `MAGS` per magnitude-carrying template (`E_MISSING`, `E_REF`); `mtype` equal to the template's (`E_DOMAIN`); `M = Σ G_i` (`E_SHAPE`); `DERIVED` applicable (`E_DOMAIN`); **an exception that equals the rule's value** (`E_DOMAIN`) | |
| C6 lineage | `xchk` matches the resolved external digests | `E_REF` |
| C7 digests | `root` matches | `E_DIGEST` |

`selftest.py` exercises 26 rejections, each by changing one thing in a valid stream:
- the stream rules: `BATCH` under draft.2, truncation, and three context-confusion cases;
- templates: first-use order (a permutation that keeps the meaning, so that only the order is wrong), repeated, unused, magnitudes in a `BOUND` template, `INPUTS` in a `PROV` template;
- `SEL`: missing, superfluous, out of range, padding;
- `MAGS`: count, a 2⁴⁰ `CONST` bomb, missing column, `mtype`, `DICT` order, an exception equal to the rule;
- `PAYLOAD` length, a backward bound outside `linalg.solve`, `DIGESTS` algorithm and root, an unused literal digest, an unknown must-understand column.

It also checks that a GREASE child and a malformed `SEEDS` column are skipped. The other rows (mostly domain checks of single fields) are implemented but have no test.

## 5. Criticality (Rule 5.1, 5.3)

| Record | Flag | Why |
|---|---|---|
| `BATCH` | must | It defines `n` values. A reader that skipped it would lose values silently, and would number later values wrongly for lineage |
| templates | must (as in draft.2) | They are the values' `REPR`, `BOUND` and `PROV` |
| `SEL` | must | It decides which template a value has: a context record in the sense of the economy brief |
| `MAGS` | must | Magnitudes are the bound. Every mode, `DERIVED` included, changes what the bound says |
| `LINKS` | must | It is `INPUTS` (must-understand, audit B8). Ignoring it would make lineage look absent rather than present, and a coordinator that requires lineage would then misjudge the value |
| `DIGESTS` | must | Like `DIGEST`, its failure is a rejection |
| `PAYLOAD` | must | It is the data |
| `SEEDS` | ignorable, not copy-safe | Like `SEED`: ignoring it only forgets replay information (conservative). Not copy-safe because it describes these exact values |

**Columns are never copy-safe.** Their entries are per value. If the batch changes (a value is changed, `n` changes, or values are re-batched), an unknown column's layout can no longer be trusted. So any future per-value column MUST be registered not-copy-safe. Rule 5.3 then makes a relay that changes or re-batches values drop unknown safe-to-ignore columns of that `BATCH`. Only batch-level annotations (`NOTE`) may be copy-safe.

## 6. Reference encoder policy (`POLICY` in `codec.py`)

1. **Batches.** Consecutive values form batches of at most 4,096 values and 1 MiB of payload. A batch is homogeneous in digest presence. A one-value batch is written as an inline `VALUE`, so W8 is unchanged. A value with `VALUE`-level notes or unknown children would also be written inline; RichValues have none.
2. **Templates** in first-use order.
3. **`MAGS` mode.**
   - `CONST` if all magnitudes are equal.
   - Otherwise, the smallest of `PLAIN`, `DICT` and `DERIVED`, ties to the lower mode.
   - `DERIVED` tries the producer's declared `(a, b)` (`hint`), then `a = m/ν` from the first granules with `b = 0`, and abandons a candidate as soon as it is no longer smaller.
4. **Lineage.** A back-reference names the nearest earlier value with that digest, anywhere in the stream (`cross_batch=True`); otherwise the digest is a literal. With `cross_batch=False`, references stay within the batch and every batch is self-contained.
5. **Seeds.** Counter form when every value has a same-width seed equal to `start + i`; else plain.

## 7. Streaming, partial batches, archival, random access, context confusion

### 7.1 Streaming latency and partial batches

- **The batch is the latency unit.** A TLV record is length-prefixed, so a writer must buffer a whole batch before sending, and a reader can act on none of its values before the record ends.
- **Partial batches are ordinary batches.** A writer that must flush (a deadline, the end of a step, an urgent supervisor decision) emits a smaller batch, or an inline `VALUE` for one value. There is no "partial batch" state on the wire.
- **The price of small batches** is the per-batch overhead (templates and headers) divided by `n` (§9.1):
  - W1 costs 5.1 B per value at `n = 16`, 1.3 B at 64 and 0.09 B at 1,024;
  - W4, with 12 provenance templates, costs 25.9 B at 16 and 1.3 B at 1,024.
- **Recommendation.** Latency-critical traffic (W3, Tier-1 decisions) should bound batching by time as well as count. The template overhead is the price of keeping batches self-contained (§7.3); stream-scope templates, another candidate's lens, would remove it.
- Within a record, `PAYLOAD` is last, so an incremental parser has every template and column before the data starts. `DERIVED` magnitudes are computed as the data arrives.

### 7.2 Archival and random access

To decode one value `i` of batch `B` in isolation you need:
1. the stream's `HELLO`, for the version;
2. the `BATCH` record of `B`, and nothing else from the stream for templates, selectors, magnitudes, seeds and data;
3. **only if `B` has external back-references:** the referenced earlier values. That means scanning headers from the start of the stream to count ordinals, then reading those values' `REPR` and `DATA` to hash them. The external references then need the stream prefix down to the oldest referenced value. Self-contained batches (`cross_batch=False`) remove this dependence, at a measured cost: W2 rises from 3.9 to 23–66 B per value, depending on batch size (§9.2).

**Within a batch:**
- `SEL` is fixed-width, so a value's templates are found in O(1).
- `PAYLOAD` and a `PLAIN` or `DICT` column are O(1) when the batch has a single `REPR` template (offset `i·size`). Otherwise an O(n) prefix sum over the selectors is needed, computed once per batch.
- `LINKS` entries and `DERIVED` exceptions are variable-length and need an O(n) scan.
- An optional index child could make this O(1); none is defined.
- Pure-Python decoding of a whole 4,096-value W1 batch takes 18 ms (4.5 µs per value).

### 7.3 Truncation, reordering and copying (context confusion)

| Event | Inline draft.2 | `DEFS` (draft.2) | `BATCH` |
|---|---|---|---|
| Stream cut mid-record | `E_TRUNCATED`; a salvaging reader loses ≤ 1 value | same, plus any value after a lost `DEFS` | `E_TRUNCATED`; a salvaging reader loses ≤ 1 batch (≤ 4,096 values or 1 MiB) |
| Record copied into another stream, or records reordered | safe | **silent rebinding**: `REPR_REF` and `PROV_REF` name another stream's definitions | templates, selectors, magnitudes, seeds, data and intra-batch lineage are batch-local, so it is safe. **External back-references are caught by `xchk` (`E_REF`)**; tested for a batch moved behind another prefix, moved to the front, and reordered |
| One value copied out | safe | needs its definitions | expand `V_i` (§3): self-contained, with literal digests |

The rest of the stream can never change the meaning of a batch. If its external lineage resolves to different values, the reader rejects the batch instead of believing other lineage. `xchk` makes this an integrity rule, not a convention ("archives keep streams whole", which draft.2 has to state for `DEFS`).

## 8. Security considerations

- **Allocation.** Every count is checked against the remaining bytes before it is read (§4 rule 2), and `n ≤ 2²⁰`. A `CONST` column is materialized only after `M` has been checked against the granule count. Testing found and fixed a version that allocated first; `selftest.py` declares `M = 2⁴⁰` and expects `E_SHAPE`. Granule counts are bounded by the payload (`M ≤ 10·|PAYLOAD| + 2n`: at most 5 elements per payload byte for `trit5`, doubled for `dist.moments`, plus 2 for each zero-element value), so no column can make a reader allocate more than a constant times the bytes present.
- **Expansion amplification.** The expanded form can exceed the wire form by up to `n × Σ template sizes`: 2²⁰ values sharing a `PROV` template with a 1 KB `NOTE` expand to 1 GB. A reader MUST NOT materialize expansions eagerly beyond its budget. It can compute the expanded size from the templates and the selectors before expanding, and refuse with `E_LIMIT`. Keeping the columnar form and expanding on access is the intended implementation.
- **Hashing work.** Back-references make a reader hash the referenced values (SHA-256 over `REPR` and `DATA`), which a draft.2 reader does only when a `DIGEST` is present. Digests are memoized per ordinal, so the total work is at most one hash of every value in the stream.
- **`DERIVED` makes arithmetic normative.** Two readers agree on a magnitude only if both compute `fl(fl(a·ν) + b)` and `RU` exactly in IEEE binary64:
  - no fused multiply-add and no x87 extended precision;
  - no flush-to-zero or denormals-are-zero, which would change `ν` for subnormal data.

  A reader that gets this wrong does not fail; it **silently believes a different bound**. This is the most serious parser-differential risk in the design. It needs conformance vectors with subnormal, overflowing and non-finite granules before adoption, and a reader that cannot guarantee strict binary64 MUST refuse `DERIVED` columns (`E_DOMAIN`) rather than approximate them. The exception-equals-rule rejection keeps the encoding unique, but it also means a wrong reader may reject a valid stream.
- **Data and bound coupling.** With `DERIVED`, a corrupted `DATA` byte also changes the bound, consistently with the corrupted value. `DIGESTS` (or per-value `DIGEST`) detects this; without them, neither draft.2 nor this design detects data corruption.
- **`xchk` is not authentication.** It detects accidental context confusion. Anyone can recompute it, just as anyone can forge `INPUTS`. Authentication remains `AUTH` or the channel (X-O1).
- **Malleability.** Encoder-policy choices (§4) can be changed by anyone without changing the expanded values, so the bytes of a `BATCH` are not a signing unit. Everything integrity-related (`DIGEST`, `INPUTS`, `root`, verifiers) is defined over the expansion. The transcript hash covers only `HELLO`s and is unaffected.
- **Rule 3.8** applies to `SEEDS`: a malformed seed column is skipped, never a differential (tested).

## 9. Costs in detail

### 9.1 Where the bytes go (default policy, whole stream)

| Workload | Batches | Largest `BATCH` (B) | `HELLO` | `BATCH` header + n | templates | `SEL` | `MAGS` | `LINKS` | `SEEDS` | `PAYLOAD` header |
|---|---|---|---|---|---|---|---|---|---|---|
| W1 | 3 | 32,853 | 41 | 23 | 135 | 0 | 78 (`DERIVED`, a = 2⁻⁵³) | 0 | 0 | 17 |
| W2 | 3 | 49,098 | 41 | 24 | 135 | 0 | 78 (`DERIVED`) | 38,726 | 0 | 17 |
| W3 | 3 | 4,180 | 41 | 21 | 186 | 0 | 30 (`CONST`) | 0 | 0 | 15 |
| W4 | 3 | 36,791 | 41 | 24 | 1,278 | 7,542 | 854 (`DERIVED`, `CONST`, `DICT`) | 0 | 0 | 17 |
| W5 | 4 | 1,048,079 | 41 | 32 | 204 | 0 | 56 (`CONST`) | 0 | 0 | 24 |
| W6 | 1 | 450,100 | 41 | 7 | 51 | 0 | 50,022 (`DICT`, 4 bits) | 0 | 14 (counter) | 6 |
| W7 | 1 | 400,842 | 41 | 7 | 83 | 13 | 409 (`PLAIN` f64) | 324 | 0 | 6 |
| W8 | 0 (inline) | — | 41 | — | — | — | — | — | — | (inline `VALUE`: 73) |

Notes:
- **W4's selectors** (6 bits per value) are close to the 5.6 bits of information in 4 bound kinds × 4 engines × 3 ops.
- **W2's lineage**, 3.87 B per value, is two uvarint back-distances, against about 3.3 B of information.
- **W7's 17.66 B per value**: 8 B is the per-iterate f64 magnitude, stored `PLAIN` because the shrinking magnitudes `2^−(i+2)` match no mode. 6.5 B is lineage (two literal digests at 2 B each per value, a 1 B back-reference, and 64 B of table).

### 9.2 Ablations (`ablation.py`; every row checked lossless)

**Batch size**, metadata B per value:

| Workload | 16 | 64 | 256 | 1,024 | 4,096 (default) | unbounded |
|---|---|---|---|---|---|---|
| W1 | 5.07 | 1.28 | 0.34 | 0.09 | 0.03 | 0.01 |
| W2 | 11.43 | 5.78 | 4.36 | 3.99 | 3.90 | 3.88 |
| W3 | 5.00 | 1.28 | 0.34 | 0.09 | 0.03 | 0.01 |
| W4 | 25.90 | 8.65 | 2.84 | 1.33 | 0.98 | 0.91 |
| W5 | 4.89 | 1.29 | 0.36 | 0.36 | 0.36 | 0.12 |
| W7 | 28.10 | 17.66 | 17.66 | 17.66 | 17.66 | 17.66 |

**Lineage scope** (W2): cross-batch back-references cost 5.78, 3.99 and 3.90 B per value at batch sizes 64, 1,024 and 4,096. Self-contained batches cost 66.37, 46.08 and 23.22: a reference to an earlier batch becomes a 32-byte literal. W7's lineage is literal anyway (`A` and `b` are not in the stream) or intra-batch, so it costs 17.66 either way.

### 9.3 Producer-declared magnitude rule (W6)

W6's per-element bound is the noise model `up_pow2(0.02·|x| + 0.0001)`, evaluated on the f64 before f32 rounding. The bench's encoder cannot infer `(0.02, 0.0001)` from e8 magnitudes, so it uses a 4-bit `DICT` (501 B per value). A producer that declares its model (`policy={"hint": (0.02, 1e-4)}`, as an engine descriptor's error model would) gets `DERIVED` with **0 exceptions out of 100,000**: 1.46 B per value, losslessly. This shows the format can express it; it is not the bench number.

### 9.4 Generic compression of this design's stream (separately; the design does not rely on it)

| W1 | W2 | W3 | W4 | W5 | W6 | W7 |
|---|---|---|---|---|---|---|
| 0.03 → zlib 0.02, lzma 0.01 | 3.90 → 3.70, 3.12 | 0.03 → 0.02, 0.01 | 0.98 → 0.90, 0.83 | 0.36 → 0.31, 5.01 | 501 → 337, 303 | 17.7 → 5.8, 16.9 |

Compression buys little on top except for W6, where it entropy-codes the e8 exponents (about 2.4 bits). The W5 lzma figure is an artefact of the measure (lzma over the payload alone does better than over the payload interleaved with batch headers).

### 9.5 Speed (pure Python, `--reps 3`, median)

| | W1 | W2 | W3 | W4 | W5 | W6 | W7 | W8 |
|---|---|---|---|---|---|---|---|---|
| encode, s | 0.118 | 0.171 | 0.148 | 0.102 | 0.055 | 0.150 | 0.005 | 0.026 |
| decode, s | 0.046 | 0.088 | 0.077 | 0.039 | 0.062 | 0.016 | 0.001 | 0.032 |
| draft.2 inline encode / decode, s | 0.131 / 0.219 | 0.165 / 0.322 | 0.132 / 0.287 | 0.163 / 0.330 | 0.339 / 0.485 | 0.041 / 0.044 | 0.001 / 0.002 | 0.028 / 0.026 |

Decoding is 3.6–8.5× faster than the inline reference on the scalar workloads W1–W4, because templates are parsed once per batch. Encoding W6 is about 4× slower, because the encoder tries the `DERIVED` rule on 100,000 magnitudes before falling back to `DICT`. This is a prototype comparison, not a performance claim.

## 10. Implementation complexity

`codec.py`: 836 lines, 728 of them neither blank nor comment:
- shared helpers (bit packing, granule norms, the rule): 82;
- encoder: 168;
- decoder with every check in §4: 426;
- registry and policy: 52.

It reuses `xf.py`'s primitives and its parsers for `HELLO`, `VALUE`, `DEFS`, `REPR`, `BOUND`, `PROV` and `NOTE`. `selftest.py` is 305 code lines and `ablation.py` 81.

For comparison, the whole draft.2 reference codec is about 1,000 lines. This design adds about 70% of a codec, mostly cross-checks. The new attack surface is the cross-check list in §4 and the `DERIVED` arithmetic.

## 11. Weaknesses (honest list)

1. **The batch is the unit of latency and of loss.** Nothing in a batch is usable until the whole record has arrived, and a cut stream loses up to a whole batch. Small batches for latency give back much of the gain: W4 costs 25.9 B per value at `n = 16`. The design has no stream-scope templates; that is deliberate, for self-containment, and it is a real cost for small batches.
2. **Cross-batch lineage couples a batch to its stream prefix.** It is cheap (3.9 B per value) and protected by `xchk`, but a batch with external references cannot be expanded in isolation. Self-contained batches cost 23–66 B per value on W2. Inserting or removing any value record before such a batch makes it undecodable: `E_REF`, detected, never silent.
3. **`DERIVED` puts IEEE arithmetic in the wire format.** Its failure mode is a silent difference of bound between readers (§8). It needs strict-binary64 conformance vectors, and a refusal rule for readers that cannot guarantee strict arithmetic. Without `DERIVED` (measured with the mode disabled, lossless), W1 costs 8.02, W2 11.90 and W4 3.07 B per value, which is still 7–19× better than inline.
4. **The encoder cannot discover affine noise models.** W6 stays at 12.5% without a producer hint. Lzma reaches 9.2% by entropy coding, which the design does not include. There is no Huffman or arithmetic-coded column mode.
5. **The template/column split is fixed.** Magnitudes, inputs and seeds are columns; everything else is per template. A field that varies per value but lives in a template multiplies templates: `delta`, dims, `VERIFIED`, `EVIDENCE`, and especially **`AFFINE` scales**, since per-tensor quantization scales cost a whole `REPR` template per value. A `SCALES` column, built like `MAGS`, would fix this; it is not defined.
6. **Per-value `VALUE`-level `NOTE` or unknown children**, and `DIGEST` children with notes, cannot be batched. Such values go inline. Mixed digest presence splits batches.
7. **Rule 5.3 granularity is lost.** A relay that changes one value, or re-batches, rewrites the batch and must drop every unknown not-copy-safe column for all `n` values, not just the changed one.
8. **Canonical only per encoder policy.** Batch boundaries, column modes and reference choices are malleable without changing the expanded values (§4, §8). Anything that signs bytes must sign expansions.
9. **Readers must hash referenced values** to resolve back-references: new decode-time work, bounded and memoized.
10. **Prototype limits.**
    - File streams only.
    - The block-granularity norm uses a naïve O(E·r) loop.
    - Bit-packing is in Python.
    - There are no conformance vectors and no blind implementation.
    - The ids and the `draft.3` label are placeholders; a synthesis would renumber them.
11. **The workloads favour the design.** W1 and W2 bounds are exactly `u·|x|` and W5 is uniform, so a rule or a constant absorbs them. Propagated bounds (`λ + α + β`) would land in `PLAIN` or `DICT`: 8 B per f64 scalar, or 1 B with `e8`. The structural savings (templates, selectors, references, payload framing) do not depend on that; the magnitude savings do.
