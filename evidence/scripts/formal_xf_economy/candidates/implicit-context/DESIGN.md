# Candidate `implicit-context` (ICX): stream-scoped contexts for eca.xf

**Lens.** Implicit context. A producer establishes once per *epoch* what its values have in common. A value then carries only its differences from that context, its per-value residue and its data. The design question was how to make long-lived state safe, so most of this note is about expansion, canonical form and what goes wrong when context and value part company.

**Result in one line.** All 8 workloads are lossless. Metadata falls from 57–128 B to 5–10 B per scalar, and from 1–4 KB to 6–20 B per per-element-bounded vector (tables in §7). The design does not depend on compression. It adds 4 record types, 1 error code and 1 negotiable contract name, and a draft.2 stream stays valid unchanged.

Files in this directory:

| File | Holds |
|---|---|
| `codec.py` | The executable form of this note: `NAME`, `encode(values, **policy)`, `decode(bytes)` |
| `selftest.py` | 67 checks: randomized losslessness, determinism, superset, every rejection below, the FMA hazard |
| `ablation.py` | Policy variants, byte breakdown, generic compression, random-access cost, the delta-from-previous counterfactual |
| `bench.json`, `ablation.json` | The numbers quoted here |

Reproduce with:

```bash
python3 evidence/scripts/formal_xf_economy/bench.py --candidates implicit-context --reps 3
python3 evidence/scripts/formal_xf_economy/candidates/implicit-context/selftest.py
python3 evidence/scripts/formal_xf_economy/candidates/implicit-context/ablation.py
```

---

## 1. The idea in three rules

1. **Context, not previous value.**
   - A `CONTEXT` record carries four tables: representations `R`, provenance templates `P`, bound templates `B` and external digests `D`.
   - A `CVALUE` selects one entry from each of `R`, `B` and `P`. Entry 0 is the default and costs nothing.
   - Nothing is inherited from the previous value. That is deliberate (§5.2): a value's meaning then depends on its epoch's context alone, never on its neighbours. Measured, inheriting from the previous value would save nothing on these workloads (§7.4).
2. **The residue stays with the value**, in the cheapest exact form:
   - magnitudes the template does not fix;
   - lineage as back-references to earlier values in the stream (2–3 B instead of 32);
   - seed, attestation, evidence and notes.
   - A bound template may state its magnitudes as a **rule** over the value's own data, plus exceptions. This is the "shared uncertainty descriptor" part.
3. **Epochs are sealed.**
   - Context ids are chained from the `HELLO`.
   - Each value may carry a short **tag** binding it to its context id and its position in the epoch.
   - A mandatory `SEAL` closes every epoch with a hash over the epoch's value records.
   - Together these turn reordering, truncation and splicing from silent misreadings into errors.

---

## 2. Records added

Ids 22–25 are unassigned in draft.2. None is GREASE (`31 + 64k`). All four new types are must-understand (bit 0 = 0), so bit 1 has no meaning. Every type number is below 128 and encodes in 1 byte. All are version 1.

| Type | Id | Name | Where | Fixed part | Children (`*` repeatable) |
|---|---|---|---|---|---|
| `0x58` | 22 | `CONTEXT` | top level | `epoch:uv mode:uv window:uv tagbytes:uv` | `REPR*`, `PROV*`, `NOTE*`, `INPUTS` (at most 1), `BTPL*` |
| `0x5C` | 23 | `CVALUE` | top level | see §2.2 | `DIGEST`, `NOTE*`, `EVIDENCE*`, `SEED`, `VERIFIED` |
| `0x60` | 24 | `BTPL` | in `CONTEXT` | see §2.1 | `EVIDENCE*`, `NOTE*` |
| `0x64` | 25 | `SEAL` | top level | `alg:uv count:uv hash:bytes32` | `NOTE*` |

The children are existing draft.2 types and keep their flags and meaning. In `CONTEXT`:
- `REPR` entries form table `R`;
- `PROV` entries form table `P`. They hold `origin`, `producer` and `op` only. A `PROV` template with `INPUTS`, `SEED` or `VERIFIED` is `E_UNEXPECTED`;
- `INPUTS` appends its digests to table `D`;
- each `BTPL` appends to table `B`.

Children are sorted by type, so each table keeps its own order of appearance.

**`CONTEXT` fields.**
- `epoch` is 0 for the first context and +1 for each later one.
- `mode` is 0 `fresh` (a reset: empty tables, and the back-reference horizon restarts) or 1 `extend` (the previous tables plus this record's entries).
- `window` is the largest back-reference distance. 0 disables back-references.
- `tagbytes` ∈ {0, 1, 2, 4} is the per-value tag length.

**New error code.** `E_CONTEXT` = 20: a value's tag does not match its context and position. Peers already accept unknown codes in `ERROR` (SPEC §7).

**Negotiation.** ICX is a separate contract, `eca.xf.icx` version (1, "draft.1"), offered next to `eca.xf` draft.2. Offers are sorted bytewise, and `"eca.xf" < "eca.xf.icx"`.
- **File stream:** the `HELLO` offers it, with exactly one version.
- **Session stream:** `SELECT` chooses it.

Without it, `CONTEXT`, `CVALUE` and `SEAL` are `E_UNEXPECTED`. A peer that does not want implicit context, such as an archival sink or a minimal engine, simply does not offer it and receives draft.2 `VALUE`s. A draft.2 reader that meets a `CONTEXT` stops with `E_UNKNOWN_CRITICAL`. It never misreads (selftest).

### 2.1 `BTPL` (bound template)

```
kind:uv sense:uv derivation:uv
[ kind ∉ {exact, unknown}:
    norm:uv gran mtype:uv msrc:uv
    [ msrc = 0 const : count:uv m×count  [dist.moments: s×count] ]
    [ msrc = 1 value : (nothing: each CVALUE carries its magnitudes) ]
    [ msrc = 2 rule  : a:f64 b:f64       [dist.moments: a_s:f64 b_s:f64] ]
    [ kind ∈ {prob.abs, prob.rel}: dsrc:uv [dsrc = 0: delta:f64] scope:uv ]
    [ kind = dist.moments: family:uv corr:uv ] ]
```

- The codes and field checks are those of `BOUND` (SPEC §6.4): magnitudes not NaN and not negative, `delta` in [0, 1], `dist.moments` only with `max`, backward sense only with `abs` or `prob.abs`.
- Added checks, each `E_DOMAIN`:
  - `msrc` ∈ {0, 1, 2} and `dsrc` ∈ {0, 1};
  - rule coefficients finite with the sign bit clear;
  - `msrc = 2` with backward sense.
- `EVIDENCE` children belong to every value that uses the template.

### 2.2 `CVALUE`

```
[tag: tagbytes bytes]
flags:uv                     bit0 R, bit1 B, bit2 P, bit3 I, bit4 X; other bits E_DOMAIN
[R: r:uv ≥ 1] [B: b:uv ≥ 1] [P: p:uv ≥ 1]          absent = entry 0
[I: n:uv  spec×n]           spec:uv = 0 → digest:bytes32 follows
                                    = 2d−1 (odd)  → back-reference, distance d ≥ 1
                                    = 2k+2 (even) → D[k]
[template msrc = 1: m×G  [dist.moments: s×G]]       G = granules of the value's shape (2 if backward)
[template dsrc = 1: delta:f64]
[X: nexc:uv ≥ 1  (gap:uv m:mtype [s:mtype])×nexc]   exception index = previous + gap + 1, starting at −1
data: data_size(R[r]) bytes                         length implied by the representation
children
```

The data sits in the fixed part, and its length is implied by the representation, so a value needs no `DATA` header. The per-value floor is therefore:
- 3 B of record framing (type, version, length);
- 1 B of flags;
- `tagbytes` B of tag.

---

## 3. State and the expansion rule (normative)

### 3.1 Reader state

| Name | What it holds |
|---|---|
| `anchor` | Initially `H("eca.xf.icx/hello" ‖ HELLO record)`. Afterwards the hash of the last `SEAL` |
| `cid` | The context id: `H("eca.xf.icx/cid" ‖ anchor ‖ CONTEXT record)`, set at each `CONTEXT` |
| `R`, `P`, `B`, `D`, `window`, `tagbytes` | From the contexts |
| Horizon `Hz` | The values (VALUE and CVALUE) since the last `fresh` context, in stream order |
| `j` | Values since this epoch's `CONTEXT` |
| `S` | A running hash, `H("eca.xf.icx/seal" ‖ cid ‖ R₁ ‖ … ‖ R_j)`, where `R_k` is the complete wire record of the epoch's k-th value |
| `unsealed` | Values not yet covered by a `SEAL` |

`H` is SHA-256. Records are hashed exactly as they appear on the wire.

### 3.2 Expansion

A `CVALUE` expands to exactly one draft.2 `VALUE`:

| Part of the VALUE | Comes from |
|---|---|
| `REPR` | `R[r]`, with its children |
| `PROV` | `origin`, `producer` and `op` from `P[p]`. `INPUTS` = the resolved specs if flag I is set (with `n = 0`, an empty `INPUTS`); otherwise none. `SEED` and `VERIFIED` = the CVALUE's children |
| `BOUND` | The fields of `B[b]`. Magnitudes per §3.3. `delta` from the template, or from the value if `dsrc = 1`. `EVIDENCE` = the template's, then the CVALUE's |
| `DATA` | The data bytes |
| `DIGEST`, `NOTE` | The CVALUE's children |

Lineage is **never inherited**. An absent `INPUTS` reads as "no lineage claimed", which a coordinator treats as unverifiable (SPEC §6.5). That is conservative by Rule 5.1. Inheriting `INPUTS` from a neighbour could manufacture a false lineage claim.

### 3.3 Magnitudes

- **`const`:** the template's magnitudes. Their count must equal `G` (`E_SHAPE`).
- **`value`:** read from the CVALUE.
- **`rule`:** `m_g = RU_mtype( RN( RN(a × s_g) + b ) )`. The terms:
  - `s_g = max_{i∈g} |x_i|`, and `s_g = 0` for an empty granule;
  - `x_i` is the *stored* element as binary64: integers converted round-to-nearest-even, `trit5` as −1/0/+1, `AFFINE` not applied;
  - if any `x_i` in the granule is NaN or ±∞, then `m_g = +∞`. This is exactly Rule 1.4 of the uncertainty spec;
  - `RN` is binary64 round-to-nearest-even, with no fused multiply-add, no extended precision and operations in the order written. `RU_mtype` is SPEC §6.4's narrowing rule.
  - `dist.moments` uses `(a, b)` for μ and `(a_s, b_s)` for σ.
  - Then each exception replaces granule `g`.

The rule is an encoding device: a decompression function. It is not a computed bound in the sense of uncertainty Rule 7.1. The value's bound *is* the expanded list, and the producer is responsible for it exactly as if it had written the list out.

### 3.4 Lineage specs

- `D[k]` is that digest.
- A back-reference at distance `d` is the draft.2 digest (SPEC §6.6) of the value `Hz[|Hz| − d]`: SHA-256 over that value's canonical critical-only `REPR` and its `DATA` record. It is computed on the expanded value. It requires `1 ≤ d ≤ min(window, |Hz|)` (`E_REF`), so references never cross a `fresh` context.

A value is hashed at most once (readers cache). It is one level deep, because a digest covers content, not lineage.

### 3.5 What other components see

- **Digests, requirement checks, verifiers and relays** operate on the expanded `VALUE`, never on templates.
- **`DIGEST` covers the expansion.** A `DIGEST` child, and every back-reference, is computed over the expanded value's `REPR` and `DATA` record. So a value keeps its identity across encodings: VALUE, CVALUE, another context, another stream.
- **A shortcut is allowed** only where its verdict is provably identical for every value that uses an entry. An example is checking `derivation ≥ measured` once per `BTPL`.

---

## 4. Canonical form and what a reader must reject

### 4.1 Canonical form

The canonical form is the draft.2 notion: given the decoded form, there is exactly one encoding. It follows from:
- fixed field order and minimal uvarints;
- children sorted by type;
- the data length implied by the representation;
- the gap encoding, which forces exception indices to strictly increase;
- the minimality rejections below.

Which tables to build, which template a value uses, and back-reference versus `D` versus an explicit digest are **encoder policy**. That mirrors draft.2's choice between `REPR` and `REPR_REF`. The reference policy is deterministic (§6): `encode(decode(encode(x))) == encode(x)` is tested.

### 4.2 Stream rules

Positional rules are checked after the record header and the version decision. Field rules are checked as each field is read.

| Condition | Error |
|---|---|
| `CONTEXT`, `CVALUE` or `SEAL` when `eca.xf.icx` was not offered or chosen | `E_UNEXPECTED` |
| `CVALUE` before the first `CONTEXT` | `E_UNEXPECTED` |
| `CONTEXT` while values are unsealed | `E_MISSING` |
| `CONTEXT` that would close an empty epoch | `E_UNEXPECTED` |
| `SEAL` with nothing to seal | `E_UNEXPECTED` |
| End of stream with unsealed values | `E_TRUNCATED` |
| `epoch` ≠ previous + 1 | `E_ORDER` |
| `mode` ∉ {0, 1}, or `tagbytes` ∉ {0, 1, 2, 4} | `E_DOMAIN` |
| `extend` with no previous context | `E_REF` |
| `extend` that changes `window` or `tagbytes`, or adds nothing | `E_DOMAIN` |
| `window` beyond the reader's limit (this reader: 2²⁰; readers MUST support 2¹⁶) | `E_LIMIT` |
| Duplicate table entry, byte-equal record, also across extensions | `E_DUPLICATE` |
| `SEAL`: `alg` ≠ 1 | `E_DOMAIN` |
| `SEAL`: `count` ≠ `j`, or `hash` ≠ `S` | `E_DIGEST` |

### 4.3 `CVALUE` checks

They run in this order, and the first failure is reported (SPEC §4):
1. Header, then §3 rules 1–5.
2. Tag (`E_CONTEXT`).
3. Flags: unknown bits are `E_DOMAIN`.
4. `r`, `b`, `p`, in that order: an explicit 0 is `E_DOMAIN` (a redundant default); out of range is `E_REF`.
5. Input specs: `E_REF`, `E_TRUNCATED`.
6. `G` (block rank, `E_SHAPE`).
7. Per-value magnitudes and `delta` (`E_DOMAIN`, `E_TRUNCATED`).
8. Exceptions: X without a rule, or `nexc = 0`, is `E_DOMAIN`; an index ≥ `G` is `E_SHAPE`.
9. Data (`E_TRUNCATED`).
10. Children, under §3 rules.
11. Cross-checks on the expansion, in draft.2 `VALUE` order:
    1. `trit5` domain;
    2. backward-sense op and granularity (`E_DOMAIN`);
    3. constant-template count (`E_SHAPE`);
    4. **an exception equal to the rule's own magnitude** (`E_DOMAIN`), so there is one encoding only;
    5. `DIGEST` (`E_DIGEST`).

### 4.4 Parser-differential surfaces this design adds, and how they are closed

- **Rule arithmetic.** A reader that contracts `RN(RN(a·s)+b)` into `fma(a, s, b)` expands different bits. The selftest finds such a case in random inputs (for example `a = 0.2550…, s = 0.4954…, b = 4.49e−4`). Hence:
  - the normative "no FMA, no extended precision" (Rule 7.1's wording);
  - C builds need `-ffp-contract=off`;
  - Go needs explicit `float64()` conversions around the product;
  - JavaScript is safe by construction.
  - The rule needs conformance vectors placed at e8 power-of-two boundaries and f32/f16 rounding ties.
- **Off-by-one in the horizon.** Distance `d` counts every value, VALUE or CVALUE, since the last `fresh` context; `d = 1` is the immediately preceding value.
- **Tag and seal inputs.** These are exact byte strings with domain-separation prefixes. Skipped records (unknown or GREASE) are *not* hashed, so a relay that drops them does not break the seal (tested).

---

## 5. Criticality, and long-lived state

### 5.1 Criticality justification (Rule 5.1)

| Record | Why it is must-understand |
|---|---|
| `CONTEXT` | It changes the meaning of every record that follows: the task's rule and Rule 5.1 |
| `BTPL` | It *is* the bound statement of every value that selects it |
| `CVALUE` | It is a value, as `VALUE` is |
| `SEAL` | It can invalidate an epoch, like `DIGEST`. A reader that skipped it would attribute spliced or reordered values to the producer, believing more than was asserted. Its mandatory presence also makes truncation detectable |

Reused children keep their flags:
- **`SEED`, `VERIFIED` and per-value `EVIDENCE`** are safe-to-ignore and not copy-safe, as in draft.2.
- **Template `EVIDENCE` is the delicate case.** It is not copy-safe, and every value using the template inherits it. A relay that re-bounds one value applies Rule 5.3 *to the expanded value*, then re-encodes it under a different template or as a draft.2 `VALUE`. It can never edit a shared template in place, which would silently change other values.

**Relay rule (ICX addendum to Rules 5.2 and 5.3).**
- A `CVALUE` may be forwarded byte for byte only inside its stream, together with:
  - the `CONTEXT` chain since the last `fresh` context;
  - the anchoring `SEAL`;
  - the values it back-references.
  In practice that means forwarding whole epochs.
- A component that moves a value to another stream MUST re-encode it from its expansion, as a `VALUE` or under its own output context.
- Encoding is a pure function of (expanded values, policy), so this is always possible and lossless.

### 5.2 Why the default comes from the context, not the previous value

Delta coding against the previous value makes value `i` depend on value `i − 1`. Drop, duplicate or swap one value, and its successors silently change meaning: a run of misread bounds, not one. Against the context, a value depends only on (its epoch, its position). Position matters only for its tag and its back-references, and both are checked.

On the workloads:
- **W4 (random interleave):** previous-relative indices would cost 16,724 B, context-relative 16,631 B. The context is *cheaper*.
- **W7:** 2 B against 1 B.
- **Every other workload:** 0 against 0.

The saving belongs to bursty streams, and the encoder can get the same effect by putting the burst's template at entry 0 of an `extend` context.

### 5.3 The hazards, the mitigations, and what the selftest observes

`tag = c` bytes. "Seal" means the epoch's `SEAL`.

| Hazard | `tag = 0` | `tag ≥ 1` | Notes |
|---|---|---|---|
| Truncated mid-record | `E_TRUNCATED` | `E_TRUNCATED` | As draft.2 |
| Truncated at a record boundary, or the final `SEAL` cut | `E_TRUNCATED` (unsealed values) | same | Draft.2 cannot detect this at all. State flows forward only, so the sealed prefix is still correct and a tolerant reader may deliver it |
| Two values swapped | `E_DIGEST` at the seal | `E_CONTEXT` at the value (miss 2⁻⁸ᶜ per value) | |
| A value dropped or inserted | `E_DIGEST` | `E_CONTEXT` | |
| Two `CONTEXT`s swapped | `E_ORDER` | `E_ORDER` | The epoch field |
| `SEAL` before an `extend` dropped | `E_MISSING` | `E_MISSING` | |
| Value spliced in from a stream with another context | `E_DIGEST`, or a layout error (`E_TRUNCATED` seen) | `E_CONTEXT` | |
| Spliced from a stream with a **byte-identical `HELLO` and context**, same position | `E_DIGEST` (seal only) | `E_DIGEST` (seal only) | Zero-nonce files written by one policy give identical context ids, so identical tags. A random `HELLO` nonce (allowed, costs 0 B) makes every context id stream-specific: then `E_CONTEXT` (tested) |
| Back-reference beyond the window, or across a `fresh` context | `E_REF` | `E_REF` | |
| A draft.2 reader given an ICX stream | `E_UNKNOWN_CRITICAL` | same | Never a misread |
| A relay that splices and then re-seals | **undetected by seal**; tag only | `E_CONTEXT` (probabilistic) | The relay vouched for the bytes. That is why the relay rule requires re-encoding from expansions |

Draft.2's `DEFS` is positional in the same way: `REPR_REF` and `PROV_REF` indices are stream-global. Yet it has none of these checks. A spliced or reordered `DEFS` stream misreads silently. ICX is the first eca.xf mechanism whose implicit state is checked.

**Recommended profile.**
- **Default:** `tagbytes = 1`. Splices made by bugs are systematic, so several values miss with probability 2⁻⁸ᵏ.
- **For archives:** `tagbytes = 2`, plus a random nonce in file `HELLO`s.

### 5.4 Archival and random-access cost

To decode value *i* in isolation, a reader needs:
1. the `HELLO`;
2. every `CONTEXT` from the last `fresh` one up to *i*'s epoch;
3. the anchoring `SEAL` (for the context id, when tags are used);
4. *i*'s position in its epoch (from an offset index, or by scanning record headers);
5. the records of the values *i* back-references.

Their digests are one level deep: a digest covers `REPR` and `DATA` only.

Measured, in bytes needed besides the value's own record (`ablation.py` D):

| | W1 | W2 | W3 | W4 | W5 | W6 | W7 | W8 |
|---|---|---|---|---|---|---|---|---|
| draft.2 inline (`HELLO` only) | 41 | 41 | 41 | 41 | 41 | 41 | 41 | 41 |
| draft.2 `DEFS` (all `DEFS` so far, mean) | 79 | **504,469** | 87 | 457 | 85 | 2,472 | 3,533 | 87 |
| ICX default | 136 | 172 | 140 | 540 | 142 | 142 | **8,085** | 137 |
| ICX, back-references only to records ≤ 1 KiB | 136 | 172 | 140 | 540 | 142 | 142 | 227 | 137 |

Two consequences:
- **Back-references move lineage bytes into a dependency.** W7 saves 32 B per iterate by having the reader hash the previous 8 KB iterate. The encoder policy `ref_max` caps this: W7 then costs 54.6 B/value instead of 23.3, and isolated decoding needs 227 B.
- **Resets bound the context chain, but cut the lineage horizon.** W2 with a `fresh` context every 4,096 values costs 33.8 B/value instead of 10.0.

Recommended archival profile: `tagbytes 2`, `ref_max 1 KiB`, a reset every N batches. Results for it are in §7.

---

## 6. The reference encoder policy (deterministic)

1. **Values are planned in batches of 1,024.** For each batch:
   - new `REPR`, `PROV`, `BTPL` and `D` entries are decided;
   - an `extend` `CONTEXT` is emitted if any are needed (a `fresh` one for the first batch, and for every `reset_every` batches if set);
   - then the values, then a `SEAL`.
2. **Table order.** In a `fresh` context, entries are sorted by frequency in the batch, ties by first appearance, so the commonest entry is the free default. In an `extend` context, by first appearance.
3. **Bound templates.** For each shape key (everything but magnitudes and `delta`), the values that no existing template expresses at zero cost get one candidate template. The first applicable form is chosen:
   1. *constant*: identical magnitude lists. As `rule (0, m)` when the list is uniform with `G ≥ 2` and reproduces exactly; otherwise `const`;
   2. *proportional*: `rule (a = m/s, 0)`, if it reproduces every value exactly;
   3. *affine*, e8 only, at least 32 samples: the feasible region `m/2 < a·s + b ≤ m` is intersected over up to 4,096 samples. Its width in `a` is concave in `b`, so a ternary search finds the widest point, and the encoder takes its midpoint. It is kept if exceptions cost less than ¼ of per-value magnitudes;
   4. *per value*.

   A candidate is added only if it saves more bytes in the batch than its own encoding. Each value then uses its cheapest template, index cost included.
4. **`D`.** External digests used twice or more in a batch, and not reachable by back-reference, go into `D`.
5. **Lineage specs.** Each spec is the shortest of `D[k]` and a back-reference within the window. Ties go to `D`, which is position-independent. Otherwise the digest is explicit.

Policy parameters (`codec.encode`): `tag`, `batch`, `window` (65,535), `rules`, `backrefs`, `ref_max`, `reset_every`, `nonce`. The `HELLO` nonce is zero in the benchmark, so the output is deterministic.

---

## 7. Cost

Metadata bytes per value are `(stream − payload) / values`, as `bench.py` computes them. The `HELLO`, `CONTEXT` and `SEAL` records are included.

### 7.1 The benchmark (`bench.py --candidates implicit-context --reps 3`)

| Workload | payload/value | draft.2 inline | draft.2 `DEFS` | **ICX** | ICX as % of payload | ICX vs inline |
|---|---|---|---|---|---|---|
| W1 scalars, certified u·\|x\| | 8 | 59.00 | 32.01 | **5.05** | 63% | 11.7× less |
| W2 scalars + 2 lineage digests | 8 | 127.99 | 133.91 | **10.01** | 125% | 12.8× |
| W3 supervisor i8 decisions | 1 | 69.00 | 34.01 | **5.05** | 505% | 13.7× |
| W4 mixed engines, ops, kinds | 8 | 56.91 | 28.61 | **6.76** | 84% | 8.4× |
| W5 f32[1000], uniform element bound | 4,000 | 4,061.04 | 4,028.09 | **6.18** | 0.15% | 657× |
| W6 f32[1000], e8 element noise model | 4,000 | 1,072.41 | 1,076.48 | **19.82** | 0.50% | 54× |
| W7 refinement trace, lineage | 8,000 | 167.16 | 172.28 | **23.28** | 0.29% | 7.2× |
| W8 f64[1000,1000] | 8 MB | 114.00 | 125.00 | 182.00 | 0.002% | 1.6× **more** |

All eight are `ok` (lossless).

Pure-Python times (median of 3, encode/decode, in seconds):

| | W1 | W2 | W3 | W4 | W5 | W6 | W7 | W8 |
|---|---|---|---|---|---|---|---|---|
| ICX | 0.17/0.13 | 0.32/0.15 | 0.18/0.11 | 0.19/0.09 | 0.23/0.13 | 0.09/0.02 | 0.002/0.001 | 0.015/0.008 |
| inline | 0.16/0.26 | 0.28/0.52 | 0.21/0.38 | 0.21/0.33 | 0.36/0.59 | 0.05/0.04 | 0.001/0.002 | 0.028/0.027 |

ICX decodes faster than inline in this prototype because there is less to parse. Compare bytes first: these are pure-Python times.

### 7.2 Where the bytes go (default policy, per value; `ablation.py` B)

| | Framing | Tag | Flags | Indices | Lineage | Magnitudes | Exceptions | Children | HELLO + CONTEXT + SEAL |
|---|---|---|---|---|---|---|---|---|---|
| W1 | 3 | 1 | 1 | – | – | – | – | – | 0.05 |
| W2 | 3 | 1 | 1 | – | 4.96 | – | – | – | 0.05 |
| W3 | 3 | 1 | 1 | – | – | – | – | – | 0.05 |
| W4 | 3 | 1 | 1 | 1.66 | – | – | 0.002 | – | 0.09 |
| W5 | 4 | 1 | 1 | – | – | – | – | – | 0.18 |
| W6 | 4 | 1 | 1 | – | – | – | 1.03 | 11 (`SEED`) | 1.79 |
| W7 | 4 | 1 | 1 | 0.02 | 3.98 | 8 (f64 ε) | – | – | 5.28 |
| W8 | 6 | 1 | 1 | – | – | – | – | – | 174 |

The floor is the TLV framing (3–4 B) plus flags and tag. In W6, the seed (an 8-byte blob in an 11-byte record) is now the largest item. In W7 it is the bound's own f64 magnitude: genuine per-value content.

### 7.3 Policy variants (`ablation.py` A; all lossless)

| Variant | W1 | W2 | W3 | W4 | W5 | W6 | W7 | W8 |
|---|---|---|---|---|---|---|---|---|
| default (tag 1) | 5.05 | 10.01 | 5.05 | 6.76 | 6.18 | 19.82 | 23.28 | 182 |
| tag 0 (seal only) | 4.05 | 9.01 | 4.05 | 5.76 | 5.18 | 18.82 | 22.28 | 181 |
| tag 2 | 6.05 | 11.01 | 6.05 | 7.76 | 7.18 | 20.82 | 24.28 | 183 |
| magnitude rules off (pure defaults + deltas) | 13.05 | 18.01 | 5.05 | 9.05 | 10.17 | **1,018.63** | 23.28 | 182 |
| back-references off | 5.05 | 44.67 | 5.05 | 6.76 | 6.18 | 19.80 | 54.60 | 180 |
| batch 64 (more seals) | 5.61 | 10.57 | 5.61 | 7.57 | 6.75 | 20.28 | 23.28 | 182 |
| batch 8,192 | 5.02 | 9.98 | 5.02 | 6.71 | 6.18 | 19.82 | 23.28 | 182 |
| back-references only to records ≤ 1 KiB | 5.05 | 10.01 | 5.05 | 6.76 | 6.18 | 19.82 | 54.64 | 182 |
| archival (tag 2, `ref_max` 1 KiB, reset every 4 batches) | 6.07 | 33.77 | 6.07 | 7.84 | 7.18 | 20.82 | 55.64 | 183 |
| W6 with the producer declaring its model (0.02, 1e−4) | | | | | | 18.79 | | |

How much each mechanism buys:
- **Pure implicit context** (tables, defaults, back-references, no rules) already reaches 5–18 B per scalar and 10 B per uniform vector.
- **Magnitude rules** add the per-value proportional bounds (W1 13 → 5 B) and, decisively, the per-element noise model (W6 1,019 → 20 B).
- **The affine fit costs about 1 B/value** against a producer-declared model. A real producer would take the model from its engine descriptor rather than have the encoder fit it.

### 7.4 Generic compression (reported separately; the design does not rely on it)

Metadata is measured against the same compressor applied to the payload alone.

| | W1 | W2 | W3 | W4 | W5 | W6 | W7 | W8 |
|---|---|---|---|---|---|---|---|---|
| inline + zlib | 5.14 | 63.99 | 0.29 | 3.81 | 27.93 | 537.73 | 52.92 | 173 |
| inline + lzma | 2.69 | 27.75 | 0.41 | 3.28 | 12.30 | 368.08 | −71.52 | 2,788 |
| ICX (no compression) | 5.05 | 10.01 | 5.05 | 6.76 | 6.18 | 19.82 | 23.28 | 182 |
| ICX + zlib | 1.78 | 6.06 | 1.65 | 3.36 | 5.79 | 13.45 | 12.20 | 256 |
| ICX + lzma | 1.39 | 5.66 | 1.29 | 2.92 | 10.54 | 9.20 | −104.72 | −56 |
| ICX, tag 0, + zlib | 0.52 | | 0.17 | | | | | |
| ICX, tag 0, + lzma | 0.10 | | 0.12 | | | | | |

Uncompressed ICX against compressed inline:
- **ICX wins** on lineage (W2: 10 against 28–64; compression cannot shrink digests), on per-element bounds (W5, W6) and on W7.
- **ICX loses** on W3 (5.05 against 0.29) and on W1/W4 against lzma. That is the per-record floor that only batching removes.

The 1-byte tags are incompressible by design: they cost 1.2–1.5 B/value under compression. Without tags, ICX plus a compressor beats the compressed inline stream everywhere measured, W3 included (0.17 against 0.29 B/value). Compression, though, destroys random access, which is why the uncompressed ICX numbers are the ones to compare.

---

## 8. Security considerations

- **Bounded expansion.**
  - Output is linear in input: `G` is at most the element count, which is at most 8× the data bytes (5× for `trit5`), with at most 8 B per magnitude.
  - Rule evaluation is O(elements), the same order as reading the data.
  - Back-reference hashing is cached: each value is hashed at most once.
  - Memory is `window` × 32 B with eager digests. Count-before-allocate (SPEC §4 rule 2) applies to `n`, `nexc`, `G` and table counts.
- **Amplified tampering.** On an unauthenticated channel, one injected `CONTEXT` or `BTPL` rewrites the meaning of every following value, for example raising `derivation` to `certified` for a whole epoch. Draft.2 would need every `VALUE` rewritten.
  - Seals and tags are **unkeyed**. They detect accidents, not attackers, who can recompute them.
  - `SEAL.alg` reserves room for an HMAC-SHA-256 seal keyed with the session key. It depends on open issue X-O1 (key establishment).
  - Until then, the threat is no worse in kind than draft.2, where values have no integrity at all beyond `DIGEST`.
- **Lineage by reference is only as good as the stream's integrity.** A back-reference expands to whatever value sits at that distance. Tags and the seal are what make "that distance" mean what the producer meant.
- **The tag is not a MAC.** A 1-byte tag catches a random splice with probability 255/256 per value.
- **New parser-differential surface:** the rule arithmetic and the chain definitions (§4.4). They need conformance vectors before any adoption.
- **Privacy:** nothing new. Tags and seals are hashes of what is already sent.

---

## 9. Implementation complexity

Code lines below exclude blank lines, comments and docstrings.
- **`codec.py`:** 907 code lines (1,046 in total). Of these:
  - 269 are shared: registry, magnitudes, rule evaluation, `BTPL`, child-sequence rules;
  - 325 are the decoder: the stream loop, the `CONTEXT`, `SEAL` and `CVALUE` parsers, expansion and cross-checks;
  - 331 are the encoder, about 120 of them the policy heuristics (template derivation, affine fit, planning).
  - The prototype re-implements, rather than modifies, xf.py's child-sequence rules and stream loop (about 80 lines), because the task forbade editing xf.py.
- **`selftest.py`:** 299 code lines. **`ablation.py`:** 181.

For scale, `ref/xf.py`, the whole draft.2 codec, is 1,020 lines. A reader therefore roughly doubles in logic. A writer can stay trivial: an encoder that only ever emits draft.2 `VALUE`s is a conforming ICX writer. An encoder with no rules and no fitting would be about 150 lines (an estimate; not written).

---

## 10. Weaknesses (honest list)

1. **The per-value floor is 4–5 B:** framing 3, flags 1, tag 1. For 1-byte payloads (W3), that is 5× the payload and 17× worse than zlib on the inline stream. Only batching several values into one record (runs or columns, another lens) removes it, at the price of per-value records. ICX keeps every value an individually addressable, individually checked record.
2. **The big wins on W1, W2 and W6 come from magnitude rules, and rules fit only simple bounds.** They work when bounds are simple functions of the data: local rounding error u·|x|, or a relative-plus-floor noise model. These workloads were generated that way. A composed bound with propagated error has no such form and falls back to per-value magnitudes: W1 would cost 13 B. Without rules, W6 stays at 1,019 B/value.
3. **The affine fit is an encoder heuristic.** On W6 it leaves 24 of 100 values with exceptions (about 1 B/value). Fitted rules also depend on the batch the encoder saw. The right source is the producer's declared error model, wired from the engine descriptor; that is not done here.
4. **Back-references trade isolation for bytes.** W7 isolated decoding needs the previous 8 KB iterate. Capping it costs 31 B/value. Resets for archival random access cut the lineage horizon (W2: 10 → 34 B/value).
5. **More state, more ways to disagree.** About 600 lines of reader logic; FMA and extended-precision hazards in rule evaluation; chain and tag definitions to get byte-exact. All need vectors and a second implementation before they can be trusted (draft.1 needed two blind implementations to shake out ambiguities).
6. **Integrity is accidental-only.** Seals and tags are unkeyed. A relay that splices and re-seals is caught only by tags, probabilistically. Context injection amplifies tampering on unauthenticated channels.
7. **Identical contexts collide across streams.** With zero-nonce files written by the same policy, tags cannot distinguish the streams; the seal must. This needs random nonces, a policy recommendation that is not enforced.
8. **Latency and cost for small streams.**
   - Planning buffers one batch. Small batches mean more seals: batch 64 costs +0.6 B/value. A strictly streaming encoder with batch 1 would pay one `SEAL` (37 B) per value, so the seal interval should be decoupled from planning in a real encoder.
   - Values in an open epoch are unchecked until its `SEAL` arrives.
   - Single-value streams cost more than inline: W8 pays +68 B for the `CONTEXT`, the `SEAL` and the longer `HELLO`. That is negligible on 8 MB, but real for one-scalar messages, where the encoder should send a draft.2 `VALUE`.
9. **Shared templates complicate relays.** Template-inherited `EVIDENCE` (not copy-safe) forces a relay to re-encode a value in order to change its bound. A shared template cannot be edited in place.
10. **Prototype gaps.**
    - Session streams (`SELECT` choosing `eca.xf.icx`) are specified but not implemented: the reader reads file streams.
    - The diagnostic (conformance) form of `CONTEXT`, `CVALUE` and `SEAL` is not written.
    - Skipped `NOTE` and `EVIDENCE` children inside templates are dropped from the rich output.
    - Type ids and the `E_CONTEXT` code are provisional.
