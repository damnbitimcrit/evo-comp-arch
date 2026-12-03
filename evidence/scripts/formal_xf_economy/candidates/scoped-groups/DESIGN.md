# Candidate `scoped-groups`: hierarchical, scope-bounded metadata for eca.xf

| | |
|---|---|
| **Lens** | Hierarchical metadata with a bounded scope. A `GROUP` carries shared templates; its members inherit them with per-member overrides; all context ends with the group |
| **Status** | Candidate for the economy investigation (`evidence/scripts/formal_xf_economy`). Proposed as additions for a next revision, label `draft.3`. Nothing here is adopted |
| **Files** | `codec.py` (`NAME`, `encode`, `decode`, plus `expand`), `selftest.py`, `measure.py`, this file |
| **Bench** | `python3 evidence/scripts/formal_xf_economy/bench.py --candidates scoped-groups --reps 3`: **lossless on all eight workloads** |

## 0. Summary

A top-level `GROUP` record holds ordinary eca.xf `REPR`, `BOUND` and `PROV` records as *templates*, an optional table of external digests, nested `GROUP`s, and one columnar `MEMBERS` block. Each member picks its templates through bit-packed selectors, and carries only what differs from them:
- its data, concatenated in one `PAYLOAD`;
- its bound magnitudes, written out in a column, packed, or computed by a declared rule with exceptions;
- its inputs, as references to *sibling* members or to the digest table instead of 32-byte digests;
- its seed.

Every member **expands to exactly one eca.xf draft.2 inline `VALUE`**, and every consumer (digest, requirement check, verifier, acceptance policy) works on that expanded form. Scope is lexical and ends with the root `GROUP`. A `GROUP` has no stream state, so it can be copied, reordered or archived on its own; a draft.2 stream is still a valid draft.3 stream.

Results:
- Scalar metadata falls from 57–128 B/value (inline) to **0.01–5 B/value**.
- Per-element bounds fall from 27–100 % of payload to **under 0.04 %**.
- The large-tensor control (W8) is unchanged.
- This is without generic compression, and random access is kept at group granularity.
- Part of this depends on `RULE`, the data-derived magnitude form (§8 ablations). With magnitudes written out or packed instead, the scalar figures are 0.01–13 B/value and W6 is 501 B/value (12.5 %).

## 1. Records added

Type number = `id·4 + flags` (eca.xf §2). Ids 22–30 and 32 are new; id 31 is GREASE and is skipped. Every record is version 1.

| Id | Type | Name | Flags | Fixed part | Children (`*` repeatable) | Required | Allowed in |
|---|---|---|---|---|---|---|---|
| 22 | `0x58` | `DTAB` | must | `count:uv` (≥ 1), `digest:bytes32 × count` | `NOTE*` | — | `GROUP` |
| 23 | `0x5C` | `GROUP` | must | `nvalues:uv`, the number of values in this group's subtree | `REPR*`, `BOUND*`, `PROV*`, `NOTE*`, `DTAB`, `GROUP*`, `MEMBERS` | at least one of `GROUP`, `MEMBERS` | top level (draft.3 streams), `GROUP` |
| 24 | `0x60` | `MEMBERS` | must | `n:uv`, 1 ≤ n ≤ 2³² | `NOTE*`, `SEL*`, `MAGCOL`, `MAGX`, `LINKS`, `PAYLOAD`, `SEEDS` | `PAYLOAD` | `GROUP` |
| 25 | `0x64` | `MAGS` | must | `mode:uv`; `CONST`(0): `m:mtype`; `RULE`(1): `arith:uv a:f64 b:f64`; `COLUMN`(2): nothing | `NOTE*` | — | `BOUND` that is a child of `GROUP` (a template) |
| 26 | `0x68` | `SEL` | must | `field:uv` (0 `REPR`, 1 `BOUND`, 2 `PROV`), `width:uv`, `⌈n·width/8⌉` bytes of LSB-first indices | `NOTE*` | — | `MEMBERS` |
| 27 | `0x6C` | `MAGCOL` | must | `form:uv`; form 0: `m:mtype` for each column granule; form 1 (all `e8`): `base:uv width:uv` then `⌈G·width/8⌉` bytes of offsets | `NOTE*` | — | `MEMBERS` |
| 28 | `0x70` | `MAGX` | must | `count:uv`, then `(gap:uv m:mtype) × count` | `NOTE*` | — | `MEMBERS` |
| 29 | `0x74` | `LINKS` | must | for each of the n members: `c:uv`, then `c−1` item codes `:uv` | `NOTE*` | — | `MEMBERS` |
| 30 | `0x78` | `PAYLOAD` | must | blob: the members' `DATA` bodies concatenated | — | — | `MEMBERS` |
| 32 | `0x81` | `SEEDS` | ignorable, not copy-safe (as `SEED`) | `form:uv`; form 0: per member `c:uv` then `c−1` bytes; form 1 (counter): `width:uv` (1–32), `start:byte×width` | `NOTE*` | — | `MEMBERS` |

**Changes to existing parts of the contract:**
- **Template `BOUND`.** Its layout is unchanged. When it has a `MAGS` child, its fixed-part `count` is 0.
- **Labels and stream grammar.** Readers accept the stream label `draft.3`. In draft.3 file streams the grammar becomes `HELLO (DEFS | VALUE | GROUP | ERROR | skipped)*`. The positional rule for `VALUE` (not before the version is fixed) applies to `GROUP`.
- **New error code.** 20, `E_NONCANONICAL`: valid content written in a redundant form.

**Child order.** Templates (`0x20`–`0x2C`) come before `DTAB` (`0x58`), and `DTAB` before nested `GROUP`s (`0x5C`) and `MEMBERS` (`0x60`). A streaming reader therefore meets every template before any value that uses it. Inside `MEMBERS`, the selectors (`0x68`) come before the columns that need the selection, and `PAYLOAD` (`0x78`) comes last among the must-understand columns.

**Templates are ordinary records.** `REPR`, `BOUND` and `PROV` templates are byte-for-byte the records a draft.2 `VALUE` would carry, children included (`AFFINE`, `EVIDENCE`, `INPUTS`, `SEED`, `VERIFIED`, `NOTE`, unknown safe-to-ignore children). The one exception is a `BOUND` with a `MAGS` child, whose magnitudes are given by `MAGS` (count 0). `REPR_REF` and `PROV_REF` are not allowed in a `GROUP` (`E_UNEXPECTED`): groups never see `DEFS`.

## 2. Expansion rule (normative)

**Scope.**
- Each `GROUP` has four in-scope lists: `R` (representations), `B` (bounds), `P` (provenances) and `D` (digests).
- A root `GROUP` starts with all four empty. A nested `GROUP` starts with its parent's lists as they stand when the nested group begins. Because of the child order, these lists hold all of the parent's templates and its `DTAB`.
- The group's own `REPR`, `BOUND` and `PROV` children, and its `DTAB` entries, are appended in wire order.
- When the `GROUP` ends, its additions are removed. Nothing outlives the root `GROUP`.

**Flat order.**
- The values of a root `GROUP` are numbered 0, 1, … depth-first in wire order.
- A nested `GROUP`'s values precede the parent's own `MEMBERS`, as the type order dictates.

**Selection.**
- Member `j` of a `MEMBERS` block uses `R[SEL₀[j]]`, `B[SEL₁[j]]` and `P[SEL₂[j]]`.
- A missing `SEL` for a field means *the last entry of that list*. So a nested group's own template becomes the default for its members, while the outer ones stay selectable.
- An empty list is `E_MISSING`.

**Expanded value of member `j`.** It is the draft.2 `VALUE` whose children are:

1. **`REPR`**: the selected template record, unchanged.
2. **`BOUND`**: the selected template, with its `MAGS` child removed and its magnitudes set as follows (`g` is the number of granules of the member's shape under the bound's granularity, eca.xf §6.4; for backward sense `g = 2`):
   - **no `MAGS`**: the template's own magnitudes;
   - **`CONST m`**: `g` copies of `m`;
   - **`COLUMN`**: the next `g` magnitudes of the block's `MAGCOL`, which concatenates the granules of the block's `COLUMN` members in member order, each in its template's `mtype`. In form 1 a magnitude is the `e8` code `base + offset`;
   - **`RULE (arith, a, b)`**: each granule must hold exactly one element (`g` equals the element count, else `E_SHAPE`). The etype must be `f64`, `f32`, `f16`, `bf16`, or an integer of at most 32 bits, without `AFFINE` (else `E_DOMAIN`), so that `x` is exact in binary64. For element value `x`:
     - if `x` is NaN or ±∞: `ε = +∞`. This is uncertainty Rule 1.4's requirement, met automatically;
     - `arith = 0` (exact): `ε = RU_mtype(|x|·a + b)`, the **exact real** value rounded upward once, as in eca.xf §6.4 (Rule 7.2 of the uncertainty spec);
     - `arith = 1` (BA64): `ε = RU_mtype(up(up(|x|×a) + b))` with `up(z) = nextUp(RN(z))`. This is uncertainty Rule 7.1, the arithmetic a certified producer is required to use: binary64, no fused multiply-add, no extended precision.

     Then `MAGX` overrides apply. Its positions index the concatenated granules of the block's `RULE` members, in member order. The first position is `gap₀`, each later one is `previous + 1 + gap`, and the magnitude is in that member's `mtype`. Each override replaces the rule's value.
3. **`PROV`**: the selected template, except:
   - **`INPUTS`.** The `LINKS` entry `c`:
     - `c = 0` contributes nothing: the template's `INPUTS`, if any, stands;
     - `c ≥ 1` makes `INPUTS` present, with the template's digests (if any) followed by `c−1` items.
     
     An item code `2k` is the **sibling** `k+1` places earlier in the root group's flat order, and expands to that sibling's eca.xf `DIGEST` value, SHA-256 over the canonical critical-only `REPR` and the `DATA` record (§6.6). An item code `2k+1` is `D[k]`.
   - **`SEED`.** A seed from `SEEDS` becomes the member's `SEED`. Form 1 gives member `j` the value `start + j mod 2^(8·width)`, big-endian.
4. **`DATA`**: the member's slice of `PAYLOAD`. Its size follows from its `REPR`, so no per-member length is sent.

The expanded value carries no `DIGEST` and no value-level `NOTE`. A value that needs either is sent as a plain `VALUE`, which can sit between groups.

**What consumers see.**
- A digest, signature, requirement check, verifier or acceptance policy MUST operate on the expanded `VALUE`s.
- Grouping asserts nothing: members that share a bound template still have one bound each, about that member only. A shared `prob.abs … joint` is joint over *that value's* granules, never across members, and independence across values is still never asserted (uncertainty §3).
- `MAGS` coefficients are an encoding device. They are not the producer's error model, and a consumer MUST NOT apply them to anything but the magnitudes they expand to. In W6 the encoder found `a = 0.0200000214`, `b = 0.000100011` for a model of 2 % plus 1e-4.
- An implementation MAY check per template as an optimisation (for example, minimum derivation), because expansion copies those fields verbatim. Magnitudes produced by `RULE`, `CONST` or `COLUMN` must be expanded, or computed exactly, before they are compared with a requirement.

`codec.expand(b)` returns each value's expanded draft.2 record. `selftest.py` checks that, under every encoder policy, these records are byte-identical to the draft.2 inline records of the source values. So every digest is the inline digest.

## 3. Decoding order and error precedence

This follows eca.xf §4: depth-first, each record header then §3 rules 1–5, then the fixed part with each field checked as it is read, then the children.

1. **`GROUP`.**
   - Read `nvalues`, then the children. Each template is appended to its list as soon as it is parsed; a template byte-identical to one in scope is `E_DUPLICATE`. `DTAB` checks `count ≥ 1` (`E_NONCANONICAL`), the §4.2 count pre-check (`E_TRUNCATED`) and duplicates (`E_DUPLICATE`).
   - Nested `GROUP`s are decoded recursively, then `MEMBERS`.
   - After the child sequence: a group with no `GROUP` or `MEMBERS` child is `E_MISSING`; an `nvalues` mismatch is `E_SHAPE`; any own entry of `R`, `B`, `P`, `D` (in that order) that no value in the subtree used is `E_NONCANONICAL`.
2. **`MEMBERS`.**
   - `n` (`E_DOMAIN` if 0, `E_LIMIT` above 2³²).
   - Each `SEL`, checked as read: `field` (`E_DOMAIN`); strictly increasing fields (`E_ORDER` or `E_DUPLICATE`); list length ≥ 2 and minimal `width = bitlen(L−1)` (`E_NONCANONICAL`); the bits (`E_TRUNCATED`); zero padding (`E_DOMAIN`); index < L (`E_REF`); not every index equal to the default (`E_NONCANONICAL`).
   - **Resolution** runs just before the first child whose type exceeds `SEL`'s, or after the sequence if there is none. It applies the selection, rejects an empty list (`E_MISSING`), and checks the block rank of block-granularity bounds (`E_SHAPE`).
   - Then `MAGCOL` (no `COLUMN` member: `E_NONCANONICAL`; form, base and width `E_DOMAIN`; non-minimal base or width `E_NONCANONICAL`), `MAGX` (empty `E_NONCANONICAL`; position out of range `E_SHAPE`), `LINKS` (sibling before the root or `DTAB` index out of range `E_REF`; `c = 1` under a template `INPUTS`, or all entries 0, `E_NONCANONICAL`), `PAYLOAD` (`E_LENGTH`) and `SEEDS`. Any fault in `SEEDS` makes it skipped (§3 rule 8): a seed that also comes from the template, a bad width, or all entries empty.
   - After the sequence: missing `PAYLOAD` is `E_MISSING`; `COLUMN` members without `MAGCOL` is `E_MISSING`.
   - Per-member cross-checks, in member order and in eca.xf §4.3's order: `trit5` (`E_DOMAIN`); backward sense needs `op`/granularity (`E_DOMAIN`) and 2 magnitudes (`E_SHAPE`); the explicit magnitude count (`E_SHAPE`); `RULE` needs one element per granule (`E_SHAPE`) and an exact etype (`E_DOMAIN`); a `MAGX` value equal to the rule's value is `E_NONCANONICAL`.
3. **`MAGS`**, inside a template `BOUND`:
   - On a kind without single magnitudes (`exact`, `unknown`, `dist.moments`): `E_DOMAIN`.
   - Mode, `arith`, and `a`, `b` finite, ≥ 0 and with the sign bit clear: `E_DOMAIN`.
   - After the `BOUND`'s child sequence: a template count ≠ 0 is `E_DOMAIN`; `CONST` or `RULE` with backward sense is `E_DOMAIN`; `CONST` on a tensor bound is `E_NONCANONICAL` (write the magnitude instead).

**Two readers never disagree, because:**
- every derived quantity is defined exactly. That covers the selection default, flat numbering, sibling-to-digest resolution, the exact-real `RULE` (a single upward rounding, implementable with integers) and the BA64 `RULE` (correctly rounded binary64, with no FMA permitted);
- every redundancy that could be read two ways is rejected rather than tolerated;
- the safe-to-ignore column follows rule 8.

`selftest.py` checks the exact mode against a `fractions.Fraction` reference on 8,000 random cases, including subnormals, overflow and non-finite values, and the BA64 mode against the literal Rule 7.1 formula. There were 0 mismatches.

## 4. Canonical form

**Guarantee.** For a given encoder policy, the bytes are unique, and decoding then re-encoding reproduces them. `selftest.py` checks this for seven policies × seven workloads. This is the same notion eca.xf already has with `DEFS`, where inline and referenced encodings of the same values are both valid and differ.

**Uniqueness of the layout.** Fixed layouts, minimal uvarints, sorted children, minimal selector and packing widths and zero padding make the layout unique.

**Redundancy rejections.**

| Redundancy | Error |
|---|---|
| Unused templates or digests | `E_NONCANONICAL` |
| Duplicate templates in scope | `E_DUPLICATE` |
| A selector over a one-entry list, or one equal to the default | `E_NONCANONICAL` |
| `CONST` on a tensor bound | `E_NONCANONICAL` |
| A `MAGX` entry that repeats the rule's value | `E_NONCANONICAL` |
| Empty `MAGX`, `LINKS` or `DTAB` | `E_NONCANONICAL` |
| `c = 1` under a template `INPUTS` | `E_NONCANONICAL` |

These close the redundant forms that cost nothing to police.

**What the policy still chooses:**
- template order;
- which values share a group;
- `COLUMN` versus `RULE` versus split templates;
- `RULE` coefficients inside the feasible region;
- sibling reference versus `DTAB` for a digest that matches an earlier member.

None of these changes any expanded value or any digest.

**Diagnostic form (for conformance vectors; not implemented).** A structural object `{"t":"GROUP","nvalues","reprs","bounds" (with "mags"),"provs","dtab","groups","members":{"n","sel","magcol","magx","links","payload","seeds"}}` re-encodes byte for byte. The expanded `VALUE` objects, which are Appendix A objects, compare semantically.

## 5. Criticality (Rule 5.1) and relays

**Must-understand.** Every new record that changes what another record means is must-understand, as Rule 5.1 requires:
- `GROUP`, `MEMBERS` and `PAYLOAD` define the values;
- `SEL` chooses templates;
- `MAGS`, `MAGCOL` and `MAGX` define bound magnitudes, and ignoring an override could leave a magnitude *smaller* than asserted;
- `LINKS` and `DTAB` define `INPUTS`, which draft.2 already makes must-understand (audit B8).

**Safe-to-ignore.** `SEEDS` alone is safe-to-ignore and not copy-safe, exactly like `SEED`. A reader that skips it loses replay aids, which is conservative. Templates keep their children's own flags.

**Relays.**
- **Rule 5.2 (pass-through):** a `GROUP` is forwarded byte for byte.
- **Rule 5.3 (a relay that changes a member):** the relay **expands**, changes the expanded `VALUE` (dropping its not-copy-safe children), and re-encodes. Flat order, sibling offsets, defaults and exceptions all depend on the other members, so splicing bytes inside a `GROUP` is never a valid edit.
- **Unknown not-copy-safe children.** If a relay must change the group and cannot attribute an unknown safe-to-ignore, not-copy-safe child of `GROUP` or `MEMBERS` to members, it drops that child for the whole group. That is conservative but lossy for the other members.

## 6. Archival, random access, truncation, reordering, context confusion

**The unit is the root `GROUP`.** A root group depends on nothing outside itself except the stream's version label. It does not read `DEFS`, earlier groups, or any stream default.

**Decoding one value in isolation needs:**
- the root group's header (its templates and `DTAB`: 66 B for W1/W2, 472 B for W4's 17 templates);
- the `MEMBERS` block that holds the value, located by skipping nested groups by length, with `nvalues` telling which subgroup holds index `k`;
- for each sibling input, that sibling's selected `REPR` and its `DATA` slice. A digest covers only `REPR` + `DATA`, so this is one hash per input, never a recursion.

**Cost of locating a value inside a block.**
- Fixed-width columns are O(1): selectors, and `PAYLOAD` when the `REPR` is fixed.
- Variable-length ones are an O(n) scan: `LINKS`, and `PAYLOAD` or `MAGCOL` offsets under a `REPR` selector.

**Group size is the policy knob.** It sets the random-access and truncation unit, and it trades against lineage compactness, because sibling references stop at the root:

| Policy | W1 | W2 (lineage) | W3 | W4 | W5 | Unit decoded to reach one value |
|---|---|---|---|---|---|---|
| One root group (default) | 0.013 | 4.97 | 0.012 | 0.80 | 0.12 | whole group (W2: 130 KB) |
| Nested subgroups of 100 (`SG_SUBGROUP=100`) | 0.15 | 5.15 | 0.12 | 1.04 | 0.28 | 66 B header + one 1.1–1.3 KB subgroup (+ siblings' subgroups) |
| Root groups of 1000 (`SG_MAX_GROUP=1000`) | 0.086 | 45.8 | 0.083 | 1.25 | 0.12 | one group (W2: ~54 KB) |
| Root groups of 100 | 0.80 | 64.8 | 0.75 | 5.70 | 0.80 | one group |
| Root groups of 10 | 7.80 | 75.4 | 7.40 | 32.4 | 7.64 | one group |

Figures are metadata bytes per value.

Nested subgroups give fine-grained random access while lineage stays compact. That is the main use of nesting in this design. In W2 lineage is uniformly random over all earlier values, so with separate root groups most inputs leave the group and fall back to 32-byte `DTAB` digests. That is the "lineage digest floor" again, now confined to cross-group references.

**Truncation.**
- A truncated `GROUP` is `E_TRUNCATED`, and all its values are lost; inline draft.2 loses only the cut value. Bounding loss means bounding group size.
- A cut between top-level records leaves every earlier group whole, since nothing refers forward. As in draft.2, a cut exactly at a record boundary is undetectable without an end marker.

**Reordering and copying.**
- Top-level groups may be reordered, duplicated or copied into another draft.3 stream with identical expansion (self-tested). Plain `VALUE`s that use `REPR_REF`/`PROV_REF` stay stream-dependent, as in draft.2.
- Reordering **members inside** a group is an edit (Rule 5.3) and silently changes what sibling references point to. Nothing detects it without an integrity check (weakness 11).

**Context confusion.**
- A member's bytes cannot be copied out on their own: they are column slices with no self-description. Copying means expanding to an inline `VALUE`, which is self-contained.
- A **nested** `GROUP` spliced into a different parent would inherit different lists and change meaning silently. The spec forbids it, since a nested group is part of its root's must-understand content.
- An optional guard, not adopted here, would make a nested group's fixed part carry the inherited list lengths (4 uvarints) and reject mismatches with `E_REF`. That catches most splices, but not same-shaped ones.

## 7. Security considerations

**Expansion amplification.**
- A member can cost 0 wire bits: no selectors, no columns, and a zero-element `REPR`. A few bytes can therefore declare n = 2³² members, and a large template (say a 300 KB `INPUTS`) multiplies by n.
- §4's count pre-check cannot bound this. The proposal is normative instead:
  - a reader computes the expanded size from `n` and the selected template sizes after resolution, before materialising anything, and MAY reject with `E_LIMIT` above a local budget;
  - conformance requires an expansion ratio of at least 1024 to be supported. The workloads reach 69× (W3).
- The prototype does not enforce a budget.

**Hash work.** Sibling digests MUST be memoised, so each member is hashed at most once and total hashing is bounded by the group's `REPR` + `DATA` bytes. Without memoisation, 3-byte references to an 8 MB sibling would cost 8 MB of SHA-256 each.

**Exact arithmetic.** `RULE` exact mode needs integers of at most about 2,300 bits per element, which is a bounded cost. BA64 mode is a parser-differential trap on platforms that contract `x*a+b` into a fused multiply-add. Go does this on arm64, ppc64 and s390x unless the code writes `float64(x*a)`, so the spec must say no FMA, as uncertainty Rule 7.1 already does.

**Covert channels and malleability.**
- The rejections in §4 remove padding, unused templates, non-minimal widths and redundant exceptions.
- What remains: `RULE` coefficients have about 100 free bits inside the feasible region, and template order and sibling-versus-`DTAB` are free choices.
- None of this alters an expanded value or digest, so value identity is not malleable. Group bytes are, within the policy freedom.

**Misreading shared descriptors.** The risk is reading a shared bound as joint across members, or reading `MAGS` coefficients as a model. Both are excluded normatively in §2. Neither can happen to a consumer that works on the expanded form, which it MUST.

**Lineage.** A sibling reference cannot point outside its root group (`E_REF`), and it expands to a real digest. A group without integrity protection is exactly as forgeable as inline values: eca.xf §12 still applies.

## 8. Results

Command: `cd /home/user/sq0 && python3 evidence/scripts/formal_xf_economy/bench.py --candidates scoped-groups --reps 3`. Pure Python, median of 3. The table shows metadata bytes per value (total minus payload); compressed rows are measured against the same compressor applied to the payload.

| Workload | Values × payload | xf-inline | xf-defs | inline+zlib9 | inline+lzma | **scoped-groups** | sg enc / dec (s) | inline enc / dec (s) |
|---|---|---|---|---|---|---|---|---|
| W1 scalars, per-value bound | 10000 × 8 B | 59.00 | 32.01 | 5.14 | 2.69 | **0.013** | 0.112 / 0.031 | 0.139 / 0.226 |
| W2 scalars + 2 lineage digests | 10000 × 8 B | 127.99 | 133.91 | 63.99 | 27.75 | **4.97** | 0.149 / 0.065 | 0.146 / 0.296 |
| W3 supervisor decisions | 10000 × 1 B | 69.00 | 34.01 | 0.29 | 0.41 | **0.012** | 0.121 / 0.027 | 0.128 / 0.241 |
| W4 mixed: 4 engines × 3 ops × 4 kinds | 10000 × 8 B | 56.91 | 28.61 | 3.81 | 3.28 | **0.80** | 0.153 / 0.043 | 0.122 / 0.230 |
| W5 f32[1000], uniform element bound | 1000 × 4 KB | 4061.04 (101.5 %) | 4028.09 | 27.93 | 12.30 | **0.12** (0.003 %) | 0.092 / 0.011 | 0.347 / 0.456 |
| W6 f32[1000], varying e8 element bound | 100 × 4 KB | 1072.41 (26.8 %) | 1076.48 | 537.73 | 368.08 | **1.44** (0.036 %) | 0.322 / 0.127 | 0.040 / 0.035 |
| W7 refinement trace f64[1000] | 50 × 8 KB | 167.16 | 172.28 | 52.92 | −71.52 | **16.00** | 0.001 / 0.001 | 0.002 / 0.002 |
| W8 f64[1000,1000] (control) | 1 × 8 MB | 114.00 | 125.00 | 173.00 | 2788.00 | **114.00** (plain `VALUE` chosen) | 0.030 / 0.025 | 0.023 / 0.025 |

All rows are `ok` (lossless). The large negative and positive lzma numbers on W7 and W8 come from lzma treating interleaved payload differently and carry no meaning; the same holds in the baseline.

**Where the bytes go** (`measure.py`, bytes per value):

| Workload | Breakdown |
|---|---|
| W1, W3, W5 | Only the shared header (HELLO 41 B, templates, group header) spread over the values |
| W2 | `LINKS` 4.96: one count byte plus two sibling offsets of about 2 B each. Inputs point uniformly at any of up to 10⁴ earlier values |
| W4 | `SEL` 0.75: a 2-bit bound selector plus a 4-bit provenance selector; the entropy is 5.58 bits. Templates 0.05. Both `RULE`s fitted with 0 exceptions |
| W6 | `SEEDS` counter 0.14; `RULE` (2 % + floor) with 0 exceptions; the rest is header |
| W7 | `MAGCOL` 8.1 (a shrinking f64 tensor bound per iterate); `PROV` 4.04 (two templates, one for the first iterate's `fallback-output`, each carrying the shared `[A, b]` digests); `LINKS` 2.04 (one sibling reference to the previous iterate); `SEL` 0.24 |

**Ablations: what each mechanism buys** (metadata B/value; full workloads; all lossless):

| Policy | W1 | W2 | W3 | W4 | W5 | W6 | W7 |
|---|---|---|---|---|---|---|---|
| Templates, selectors and columns only (`SG_MAGS=explicit`: magnitudes written out) | 8.01 | 12.97 | 0.012 | 3.12 | 4.12 | 1010.25 | 16.00 |
| + `CONST`, packed `e8`, counter seeds (`SG_MAGS=compact`) | 8.01 | 12.97 | 0.012 | 3.10 | 0.12 | 501.35 | 16.00 |
| + `RULE` (default) | 0.013 | 4.97 | 0.012 | 0.80 | 0.12 | 1.44 | 16.00 |
| Default, no sibling references (`SG_SIBLINGS=0`) | 0.013 | 26.36 | 0.012 | 0.80 | 0.12 | 1.44 | 47.46 |

**Reading the ablations.**
- Hierarchy alone (templates, selectors and columns, with magnitudes written out) cuts scalar metadata 4–10× against `DEFS`/inline on W1, W2, W4 and W7, and 2,800× on W3. Its scalar floor is the bound magnitude itself: 8 B for an f64 per-value bound. It does nothing for W6's varying per-element magnitudes (1,010 against 1,072 B/value) until packing (501) or `RULE` (1.44).
- `RULE` removes that floor when, and only when, the producer's magnitudes are an affine function of |x| with reproducible rounding. That covers certified `u·|x|` bounds (exact mode, b = 0), BA64-computed bounds (BA64 mode) and noise-model bounds such as W6.
- Sibling references cut lineage from 64 B to about 5 B per value. They are also what lets this design beat lzma on W2, where lzma still pays about 28 B because digests are incompressible.

**Generic compression on top**, reported separately; the design does not rely on it. zlib9 / lzma metadata B/value:

| Workload | zlib9 | lzma |
|---|---|---|
| W1 | 0.010 | 0.008 |
| W2 | 4.06 | 3.54 |
| W3 | 0.015 | 0.007 |
| W4 | 0.78 | 0.75 |
| W5 | 0.11 | — (noise) |
| W6 | 1.17 | 1.32 |
| W7 | 5.62 | — (noise) |

Compression adds little once repetition is expressed structurally, and it would cost random access.

## 9. Implementation complexity

`codec.py` has 1,028 physical lines and **879 code lines** (no blanks, comments or docstrings). Measured the same way, the reference `xf.py` has 840.

| Part | Code lines | Notes |
|---|---|---|
| Shared (registry, bit packing, `RULE` arithmetic) | 130 | — |
| Encoder | 272 | 98 of them policy that a conforming encoder need not have: the `RULE` fitter (a 2-variable LP over the extreme `x` per magnitude) and the per-class choice between explicit, split, `CONST`, `RULE` and `COLUMN` |
| Decoder | 477 | Reuses `xf.py` primitives and its `REPR`/`PROV`/`VALUE`/`HELLO` parsers; owns the child-sequence rules for the new parents, the template `BOUND` parser with `MAGS`, and expansion |

A second implementation needs:
- big-integer, or careful 128-bit-plus-sticky, arithmetic for exact-mode `RULE`, or binary64 without FMA for BA64 mode;
- bit packing;
- SHA-256 for sibling references.

`selftest.py` (140 code lines) holds:
- 49 round-trip, re-encode and expand checks;
- context checks: reorder, duplicate, nested override, lineage across subgroups;
- 27 single-fault rejections, plus GREASE and rule-8 skips;
- the arithmetic property tests.

88 checks in all, 0 failures.

## 10. Weaknesses (honest list)

1. **`RULE` carries the most striking numbers.** W1 and W6 fall from 8 and 501 B/value to ~0, and W2 from 13 to 5. That needs the producer's magnitudes to follow `RU(|x|·a+b)` or its BA64 form exactly. Any other formula (ulp-based, condition-number-based, per-element calibration) falls back to `COLUMN`, which is never lossy, at 8 B per f64 scalar bound. The encoder-side fitter is a heuristic and costs encode time (W6: 0.32 s against 0.04 s inline). A producer that declares its model avoids the fitting, but not the exact-verification pass.
2. **`RULE` coefficients** are about 100 bits of free encoder choice (a covert channel), and they invite misreading as a model. This is excluded normatively, not technically.
3. **The group is the truncation and archival unit.** A truncated group loses all its values. Random access inside a block scans the variable-length columns (`LINKS`, and offsets under a `REPR` selector), and each sibling input costs a hash of the sibling.
4. **Lineage is compact only inside a root group.** Cross-group inputs still cost 32 B (W2 at 1000-value groups: 45.8 B/value, worse than lzma's 27.75). Nested subgroups recover random access without losing it, but the whole root remains the truncation unit.
5. **Latency.** A group is length-prefixed, so it must be complete before it is sent. A streaming producer buffers up to its group size or deadline; plain `VALUE`s may be interleaved for urgent values.
6. **No entropy coding.** Selectors are fixed-width (W4 uses 6 bits against an entropy of 5.58), and there is no run-length or delta coding of sibling offsets (W2: about 2 B per offset where about 1.75 is possible).
7. **Not compressed by this design.**
   - per-member `VERIFIED` and `EVIDENCE` (each distinct one becomes a template);
   - per-member `AFFINE` scales;
   - varying `dist.moments` magnitudes (`MAGS` excludes them, so they become split templates at about inline cost);
   - value-level `DIGEST` and `NOTE` (such values go out as plain `VALUE`s).

   Columns for these (a `VERIFIEDS`, a `SCALES`, a moments `MAGCOL`) would be straightforward additions but are not designed here.
8. **Canonical only per encoder policy**, as with `DEFS`. The structural diagnostic form and the conformance vectors for the new records are not written. There are no Go or JavaScript implementations, so the blind-implementation test that produced draft.2 has not been applied.
9. **Relays** cannot edit a member in place. They must expand and re-encode the group, and an unknown not-copy-safe group-level child is dropped for all members when any member changes.
10. **Expansion amplification** needs the normative budget of §7, and the prototype does not enforce one.
11. **No integrity at group level.** Splicing a nested group into another parent, or reordering members, changes meaning silently. A proposed `GDIGEST` (SHA-256 over the expanded `VALUE` records, 32 B per group) would close this and also bind lineage, which per-value `DIGEST` does not. It is not implemented.
12. **Prototype limits.**
    - It reads file streams only.
    - A `MAGS` inside a plain `VALUE`'s `BOUND` is rejected with `E_UNKNOWN_CRITICAL` (by the draft.2 parser it delegates to) instead of `E_UNEXPECTED`.
    - It implements `RULE` only for the etypes §2 allows, which is also the spec's restriction.
13. **The workloads are kind to grouping.** Each comes from one producer with homogeneous metadata; W4 is the only interleaved one. Real coordinator traffic with many producers per window would need more templates and wider selectors. On W4 that costs about 1 B/value, still far below the baselines.

## 11. Reproduce

```bash
cd /home/user/sq0
python3 evidence/scripts/formal_xf_economy/bench.py --candidates scoped-groups --reps 3
SG_MAGS=explicit python3 evidence/scripts/formal_xf_economy/bench.py --no-baselines --candidates scoped-groups   # ablations: also SG_MAGS=compact, SG_SIBLINGS=0, SG_MAX_GROUP=N, SG_SUBGROUP=N
python3 evidence/scripts/formal_xf_economy/candidates/scoped-groups/measure.py      # breakdown, compression on top
python3 evidence/scripts/formal_xf_economy/candidates/scoped-groups/selftest.py     # 0 failures expected
```
