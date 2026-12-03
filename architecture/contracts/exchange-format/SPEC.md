# ECA exchange format (`eca.xf`)

| | |
|---|---|
| **Contract** | `eca.xf`, major version 1 |
| **Revision** | 1.0.0-draft.2; on the wire `(major 1, label "draft.2")`. Readers also read draft.1 streams (§7.5). See [Changelog](CHANGELOG.md) |
| **Lifecycle status** | Experimental (draft). Adoption requires a recorded [project decision](../../decisions/README.md) |
| **Machine-readable schema** | [`registry.json`](registry.json): every record type, flag, version, child rule and code table |
| **Conformance vectors** | [`vectors/vectors.json`](vectors/vectors.json): 100 vectors, byte-exact |
| **Independent implementations** | Two blind implementations, in Go and JavaScript, were written from draft.1's text and vectors alone and passed all 78 draft.1 vectors. Their recorded ambiguities produced most of draft.2's changes ([Changelog](CHANGELOG.md)) |
| **Reference codec** | [`ref/xf.py`](ref/xf.py) (executable specification, standard library only). Where it and this text disagree, this text is normative; report the disagreement |
| **Semantics of bounds** | [`architecture/spec/uncertainty.md`](../../spec/uncertainty.md) (`eca.spec.uncertainty` 1.0.0-draft.1) |
| **Answers** | Doc: "Self-describing and versioned", "Uncertainty everywhere", How contracts evolve; open decision 12. Audit B5, B8, B9, C9, C10, C11, G3 |

The keywords MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119 and RFC 8174.

## 0. What this fixes and what it leaves free

**Fixes:**
- how a partial result moves between any two components, as bytes: its value, representation tag, uncertainty bound and provenance;
- how a component that meets a field it does not know decides between skipping it and refusing the message;
- how two components agree on a version without being forced down to a weaker one.

**Leaves free:**
- which engines produce or consume a value;
- transport, framing below the stream, compression and encryption;
- in-memory layout;
- every policy decision about which bound to trust.

## 1. Primitive encodings

- **Byte order.** Every multi-byte number is little-endian.
- **`uvarint`.** Unsigned LEB128.
  - Each byte carries 7 bits, least significant group first; the high bit (0x80) means "more bytes follow".
  - The value MUST be < 2⁶⁴. An encoding longer than 10 bytes, or a 10th byte greater than 0x01, is `E_VARINT_OVERFLOW`.
  - The encoding MUST be minimal: its last byte MUST NOT be 0x00 unless the whole encoding is the single byte 0x00. Otherwise `E_NONCANONICAL_VARINT`.
  - Running out of bytes inside a uvarint is `E_TRUNCATED`.
- **`str`.** A uvarint byte count, then that many bytes of UTF-8. Invalid UTF-8 is `E_UTF8`. Strings and UTF-8 blobs are decoded exactly: no byte-order-mark removal, no normalization. The diagnostic string is the exact code-point sequence.
- **`bytes16`, `bytes32`.** Exactly 16 or 32 raw bytes.
- **`f64`, `f32`, `f16`.** IEEE 754 binary64, binary32 and binary16, little-endian.
- **`e8`.** One byte `k` encoding a power of two: `k = 0` means 0; `k = 255` means +∞; otherwise the value is `2^(k−127)`.

Why minimal uvarints: every valid message then has exactly one encoding. Digests (§6.6) and the transcript hash (§8) depend on that, and non-minimal encodings are a malleability channel.
- Precedent: BOLT #1 requires that a sender "MUST minimally encode `type` and `length`" and that a receiver "MUST fail to parse" a non-minimal one `[source: lightning/bolts 01-messaging.md @ 1914628]`.
- DWARF 5 §7.6 describes the minimal LEB128 form but is silent on padded encodings, and QUIC's variable-length integers need not be minimal (RFC 9000 §16) `[source]`. So minimality is a deliberate restriction this spec adds.

**Enumerated fields (draft.2).** Every uvarint field whose values are listed in a code table (here or in `registry.json`) MUST be one of the listed values. Any other value is `E_DOMAIN`, checked when the field is read. The one exception is `ERROR.code` (§7), which accepts unknown codes so that a newer peer can report new errors.

## 2. Records

Everything on the wire is a *record*:

```
record = type:uvarint  version:uvarint  length:uvarint  body:byte[length]
```

**Type.** The two low bits of the type number are flags. The registry assigns `type = id·4 + flags`:

| Bit | Name | 0 | 1 |
|---|---|---|---|
| 0 | ignorable | **must-understand**: a reader that does not understand this record MUST reject the enclosing stream | **safe-to-ignore**: a reader that does not understand it skips it |
| 1 | copy-safe (meaningful only when bit 0 = 1) | the record describes its parent's exact content; a component that changes the parent drops it | the record stays valid when its parent changes; a component that changes the parent keeps it |

Criticality is part of the type number, not a separate flag. A record's criticality therefore cannot be changed without changing what the record *is*; an encoder cannot mark a meaning-changing field as ignorable. This answers audit C10.

Precedents `[source]`:
- **Lightning BOLT #1** ("it's ok to be odd"). An unknown even TLV type "MUST fail to parse"; an unknown odd type "MUST discard the next `length` bytes".
- **PNG.** Its property bits "are an inherent part of the chunk type, and hence are fixed for any chunk type". An unknown chunk with the ancillary bit 0 makes the decoder "indicate to the user that the image contains information it cannot safely interpret". The safe-to-copy bit "defines the proper handling of unrecognized chunks in a datastream that is being modified" (W3C PNG 3rd ed. §5.4, §14.2).
- **X.509** carries criticality as a per-instance flag instead (RFC 5280 §4.2), which is the weaker design for this purpose.
- **Protocol Buffers** keep unknown fields but have no criticality at all, and their serialization "is not (and cannot be) canonical" (protobuf.dev).

**GREASE (draft.2).** Type ids `31 + 64k` (`k ≥ 0`) are reserved and never assigned. With the safe-to-ignore flags, those are types `0x7D`, `0x7F`, `0x17D`, `0x17F` and so on.
- A sender SHOULD occasionally include such a record, with an arbitrary short body, at a position allowed by the ordering rule. It MUST NOT send one with bit 0 = 0.
- A reader skips them as it skips any unknown record (vector U14).

This keeps readers' unknown-record handling exercised, so that the joint does not rust shut before a real extension needs it. That is GREASE's purpose in TLS: "to prevent extensibility failures" `[source: RFC 8701 abstract, §1]`. It is also the doc's ossification risk.

**Version.** The version of *this record type's body layout*. A reader that understands type `T` but not version `v`:
- if `T` is must-understand, rejects with `E_VERSION`;
- if it is safe-to-ignore, skips it.

Version 1 is the only version of every record type in this revision. Adding fields to a record type does not need a new version: new fields are new child records (§3), each with its own criticality. A new version is needed only when an existing fixed field changes meaning or layout.

**Length.** The body's byte count. A body that runs past the end of its enclosing body, or of the stream, is `E_TRUNCATED`.

## 3. Bodies and child sequences

Each record type is either a **blob** or a **struct**:
- A **blob**'s body is opaque bytes. In this revision: `DATA`, `SEED`, and the UTF-8 blobs `NOTE` and `EVIDENCE`. A UTF-8 blob that is not valid UTF-8 fails its record's checks (rule 8 below).
- A **struct**'s body is a *fixed part*, whose layout is defined by (type, version) in §6–§8, followed by a *child sequence*: zero or more records that exactly fill the rest of the body. Bytes after the fixed part that do not parse as complete records are an error of the record they fail to form, usually `E_TRUNCATED` (vector X28).

Rules for a child sequence. For each child, after its header is read, rules 1–5 are applied **in this order**; then its body is parsed:

1. **Order.** Child type numbers MUST be non-decreasing. Otherwise `E_ORDER`.
2. **Repetition.** A known child type allowed in this parent may appear more than once only if the registry marks it *repeatable* in that parent. Otherwise `E_DUPLICATE`. Every occurrence counts, whatever its version. `NOTE` is repeatable everywhere. Unknown types may repeat; a reader cannot know their cardinality, and they are skipped.
3. **Unknown type.** Safe-to-ignore: skip and retain (§5). Must-understand: `E_UNKNOWN_CRITICAL`.
4. **Known type, not allowed in this parent.** Safe-to-ignore: treat as unknown. Must-understand: `E_UNEXPECTED`.
5. **Known type, unknown version.** As in §2.
6. **Required groups.** Each parent lists required groups, checked in the order `registry.json` lists them. For a group of non-repeatable types, exactly one member MUST be present: none is `E_MISSING`, more than one is `E_DUPLICATE`. For a group of repeatable types, at least one MUST be present. These checks run after the whole child sequence has been read.
7. **Repeatable children** keep their relative order, and that order is significant.
8. **A malformed safe-to-ignore record is skipped (draft.2).** If the body of a *known* safe-to-ignore record fails any check, the reader skips it exactly like an unknown record of that type, and reports no error. Examples: a `NOTE` that is not UTF-8, or a `VERIFIED` with an unknown verdict.

   Without this rule, a reader that knows the type and a reader that does not would disagree about whether the same bytes are valid: a parser differential (vectors U12, U13).

Canonical form follows from these rules: an encoder MUST emit children sorted by type number (stable for repeats), with minimal uvarints. With the fixed layouts below, every valid stream has exactly one encoding, and decoding followed by re-encoding reproduces it byte for byte.

**Limits.** Readers MUST support tensor and block rank up to 32 and up to 2⁴⁸ elements. A stream beyond those limits is outside conformance; a reader MAY reject it with `E_LIMIT`, checked when the rank or dimensions are read. Nesting depth needs no limit, because the registry bounds it (the deepest known path is `VALUE > REPR > AFFINE > NOTE`) and unknown records are never parsed.

## 4. Decoding order and error precedence

So that two readers report the same error for the same bytes, a reader MUST check in this order and report the first failure.

1. **Depth-first, left to right.** Read a record header: type, version, length, in that order, each fully checked. Then apply §3 rules 1–5. Then parse the fixed part field by field, checking each field's domain as it is read. Then the child sequence, applying the same steps to each child as it is reached. Then the required groups (§3 rule 6). Then the parent's own cross-field checks (§6, §8), including the contract-name ordering of `HELLO`'s offers and `SELECT`'s choices.
2. **Counts (draft.2).** Immediately after reading any count, a reader MUST check that `count × s` does not exceed the bytes remaining in the body, where `s` is the smallest possible encoded size of one element:
   - 1 for a uvarint;
   - 2 for an `OFFER` version entry;
   - the element size for fixed-size elements, doubled for `dist.moments`, which holds two arrays.

   Otherwise it reports `E_TRUNCATED` before reading any element (vector X37). This also bounds allocation (§12).
3. **`VALUE` cross-checks** run after all its children are parsed, in this order:
   1. reference resolution (`E_REF`);
   2. `DATA` length against the representation (`E_LENGTH`);
   3. `trit5` domain and padding (`E_DOMAIN`);
   4. the bound against the representation and provenance. If `sense = backward`: `op` and granularity (`E_DOMAIN`), then `count = 2` (`E_SHAPE`). Otherwise: block rank (`E_SHAPE`), then count against granules (`E_SHAPE`);
   5. the digest (`E_DIGEST`).
4. **Stream rules** (§7) are checked at the positions §7 gives.

Each conformance vector contains exactly one fault, so a reader that checks everything required reports the vector's code.

## 5. Criticality rule, and relays

**Rule 5.1 (conservative ignore).** A field may be registered safe-to-ignore only if ignoring it is *conservative*: every conclusion a reader can draw without the field remains valid when the field is present.

A field that restricts, qualifies, rescales or invalidates what its parent says is therefore must-understand. Ignoring it would let a reader believe more than the sender asserted. A field that only adds support (a note, a citation, a seed, an attestation) is safe-to-ignore.

**Corollary (audit C10).** Every field that affects a value's meaning, its bound or its integrity is must-understand. `[reasoned]`

The registry applies the rule as follows. `REPR`, `AFFINE`, `BOUND`, `DATA` and `DIGEST` are must-understand. `INPUTS` is must-understand because ignoring it would let a reader seed from an intermediate whose lineage it cannot check (audit B8). `SEED`, `EVIDENCE`, `VERIFIED` and `NOTE` are safe-to-ignore.

**Rule 5.2 (pass-through).** A component that forwards a record without changing it MUST forward every unknown safe-to-ignore child byte for byte (vectors U01–U04, M03).

**Rule 5.3 (relays that change a value).** Some components change a record's must-understand content, for example by re-encoding a value into another representation (R-CONVERT), re-bounding it or re-deriving it. Such a component MUST apply this rule to that record and to every ancestor whose content thereby changes:
- it drops their safe-to-ignore children whose copy-safe bit is 0, known or unknown;
- it keeps those whose copy-safe bit is 1 (vector R01).

A known not-copy-safe child (`EVIDENCE`, `SEED`, `VERIFIED`) may instead be re-derived for the new content.

The doc says "unknown safe fields pass through untouched". That is only correct when their parent is also untouched. Rule 5.3 is the missing half. Precedent: PNG §14.2 lets an editor copy an unknown chunk to a modified datastream only if its safe-to-copy bit is 1 `[source]`.

## 6. Values

### 6.1 Record registry

| Type | Name | Flags | Body | Allowed children (`*` repeatable) | Required |
|---|---|---|---|---|---|
| 0x04 | `HELLO` | must | struct | `OFFER*`, `NOTE*` | `OFFER` (≥1) |
| 0x08 | `SELECT` | must | struct | `CHOICE*`, `AUTH`, `NOTE*` | `CHOICE` (≥1) |
| 0x0C | `VALUE` | must | struct | `REPR`, `REPR_REF`, `BOUND`, `PROV`, `PROV_REF`, `DATA`, `DIGEST`, `NOTE*` | one of `REPR`/`REPR_REF`; `BOUND`; one of `PROV`/`PROV_REF`; `DATA` |
| 0x10 | `DEFS` | must | struct | `REPR*`, `PROV*`, `NOTE*` | — |
| 0x14 | `ERROR` | must | struct | `NOTE*` | — |
| 0x18 | `OFFER` | must | struct | `NOTE*` | — |
| 0x1C | `CHOICE` | must | struct | `NOTE*` | — |
| 0x20 | `REPR` | must | struct | `AFFINE`, `NOTE*` | — |
| 0x24 | `REPR_REF` | must | struct | `NOTE*` | — |
| 0x28 | `BOUND` | must | struct | `EVIDENCE*`, `NOTE*` | — |
| 0x2C | `PROV` | must | struct | `INPUTS`, `SEED`, `VERIFIED`, `NOTE*` | — |
| 0x30 | `PROV_REF` | must | struct | `NOTE*` | — |
| 0x34 | `DATA` | must | blob | — | — |
| 0x38 | `DIGEST` | must | struct | `NOTE*` | — |
| 0x3F | `NOTE` | ignorable, copy-safe | blob (UTF-8) | — | — |
| 0x40 | `AUTH` | must | struct | `NOTE*` | — |
| 0x44 | `AFFINE` | must | struct | `NOTE*` | — |
| 0x48 | `INPUTS` | must | struct | `NOTE*` | — |
| 0x4D | `EVIDENCE` | ignorable, not copy-safe | blob (UTF-8) | — | — |
| 0x51 | `SEED` | ignorable, not copy-safe | blob | — | — |
| 0x55 | `VERIFIED` | ignorable, not copy-safe | struct | `NOTE*` | — |

Top-level messages are `HELLO`, `SELECT`, `VALUE`, `DEFS` and `ERROR`. Any other known type at top level is "not allowed in this parent" (§3, rule 4).

The children of `VALUE` are numbered so that a streaming reader meets the representation, the bound and the provenance before the data.

### 6.2 `VALUE` and `DATA`

`VALUE` has no fixed part. Its `DATA` holds the elements, laid out by the representation:
- **Order:** row-major, last index fastest.
- **Byte order:** each element little-endian, fixed-size types packed with no padding.
- **`trit5`:** see §6.3.

The `DATA` length MUST equal the size implied by the representation (`E_LENGTH`). A zero-element tensor has an empty `DATA`.

`DATA` may contain NaN and infinities. Their bound semantics are in uncertainty spec Rule 1.4: a granule containing one is unbounded unless its bound is `exact`. Readers MUST NOT reject them.

### 6.3 `REPR`: the representation tag

**Fixed part:** `etype:uvarint  rank:uvarint  dims:uvarint×rank`.

| etype | Name | Size | Meaning | `u` (round-to-nearest) |
|---|---|---|---|---|
| 1 | `f64` | 8 | IEEE binary64 | 2⁻⁵³ |
| 2 | `f32` | 4 | IEEE binary32 | 2⁻²⁴ |
| 3 | `f16` | 2 | IEEE binary16 | 2⁻¹¹ |
| 4 | `bf16` | 2 | bfloat16: the high 16 bits of a binary32 | 2⁻⁸ |
| 5–8 | `i8`, `i16`, `i32`, `i64` | 1, 2, 4, 8 | two's-complement integers | exact |
| 9–12 | `u8`, `u16`, `u32`, `u64` | 1, 2, 4, 8 | unsigned integers | exact |
| 13 | `trit5` | ⌈n/5⌉ bytes | ternary {−1, 0, +1}, five per byte | exact |

An unknown `etype` is `E_DOMAIN`. Element types are added by registry minor revisions; since `REPR` is must-understand, an older reader refuses rather than misreads.

**`trit5` layout.** Five consecutive elements `t₀…t₄` (in index order) form one byte:

`b = Σₖ (tₖ + 1) · 3^(4−k)`

so the first element is the most significant base-3 digit and `b ≤ 242`. If the element count is not a multiple of 5, the last byte is completed with `t = 0` (digit 1).
- Bytes 243–255 MUST NOT appear in `DATA` (`E_DOMAIN`). They are the supervisor's control codes (doc, Data encoding), which have no place in a value. Their exchange-format equivalents are bounds and errors: `UNCERTAIN` ≈ `unknown`, `POISON` ≈ a value refused with an error, `NOT_READY` ≈ no value sent (audit G3).
- Padding digits other than 1 are `E_DOMAIN`.

The layout matches the wp1 session's trit5-raw at commit `dade60e` (`implementation/trit5/ref/trit5_ref.py`), which was marked work in progress when read; any divergence found later is a defect in one of the two, and the contract wins only after the owner decides.

**`AFFINE` (child of `REPR`, must-understand).** It scales integer and `trit5` elements:
- **Fixed part:** `stype:uvarint  gran  count:uvarint  scales:stype×count`.
- `stype` ∈ {1 `f64`, 2 `f32`, 3 `f16`}.
- `gran` is as in §6.4, with `element` not allowed.
- The denoted value of element `i` is `scale_{g(i)} · qᵢ`, where `qᵢ` is the stored integer or trit and `g(i)` its granule.

Conditions, each checked as stated:
- The scales MUST be finite (`E_DOMAIN`).
- `AFFINE` on a float etype (`f64`, `f32`, `f16`, `bf16`) is `E_DOMAIN`.
- `count` MUST equal the number of granules (`E_SHAPE`).
- A block rank MUST equal the tensor rank (`E_SHAPE`).

- `element` granularity is `E_DOMAIN`, checked when the field is read.
- The order of the cross-field checks, run after `REPR`'s child sequence, is: float etype (`E_DOMAIN`), then block rank (`E_SHAPE`), then count (`E_SHAPE`).
- The stored scales are exact: the denoted value uses them as encoded. A producer that rounds a scale to fit `stype` accounts for that in the value's bound (R-CONVERT).

This is how a ternary weight block with one scale per block (the doc's "one scale per block") is a value.

### 6.4 `BOUND`: the uncertainty bound

The bound's meaning is defined in the uncertainty spec. This section only encodes it.

**Fixed part:**

```
kind:uvarint  sense:uvarint  derivation:uvarint
[ if kind ∉ {exact, unknown}:
    norm:uvarint  gran  mtype:uvarint  count:uvarint  m₁…m_count:mtype
    [ if kind ∈ {prob.abs, prob.rel}:  delta:f64  scope:uvarint ]
    [ if kind = dist.moments:          family:uvarint  corr:uvarint  s₁…s_count:mtype ] ]

gran = granularity:uvarint [ if block: brank:uvarint  b₁…b_brank:uvarint ]
```

| Field | Codes |
|---|---|
| `kind` | 0 `exact`, 1 `abs`, 2 `rel`, 3 `prob.abs`, 4 `prob.rel`, 5 `dist.moments`, 6 `unknown` |
| `sense` | 0 `forward`, 1 `backward` |
| `derivation` | 0 `claimed`, 1 `modelled`, 2 `measured`, 3 `certified` |
| `norm` | 0 `max`, 1 `l1`, 2 `l2` |
| `granularity` | 0 `tensor`, 1 `element`, 2 `block` |
| `mtype` | 1 `f64`, 2 `f32`, 3 `f16`, 4 `e8` |
| `scope` | 0 `joint`, 1 `each` |
| `family` | 0 `any`, 1 `gaussian` |
| `corr` | 0 `any`, 1 `independent` |

An unknown code in any field is `E_DOMAIN`. These fields change the statement, so a reader cannot skip them.

Conditions:
- **Magnitudes** `mᵢ`, and for `dist.moments` the `sᵢ`, MUST NOT be NaN and MUST have the sign bit clear: −0 and negative values are `E_DOMAIN`. +∞ is allowed and makes no statement about that granule.
- **Rounding.** An encoder converting a magnitude to a narrower `mtype` MUST round toward +∞ (uncertainty spec Rule 7.2). That means `RU(m)`, the least value of the narrower format that is ≥ `m`. It is not `nextUp(RN(m))`, which is reserved for computed bounds (uncertainty Rule 7.1), so two encoders produce the same bytes. For `e8`:
  - 0 encodes as `k = 0`;
  - a positive magnitude ≤ 2⁻¹²⁶ encodes as `k = 1`;
  - a magnitude > 2¹²⁷ or +∞ encodes as `k = 255`;
  - otherwise `k = ⌈log₂ m⌉ + 127`.
- **`delta`** MUST be in [0, 1] with the sign bit clear (`E_DOMAIN`).
- **Block dimensions** MUST be ≥ 1 (`E_DOMAIN`).
- **`dist.moments`** MUST use `norm = max` (`E_DOMAIN`). Its `m` values are the mean bounds `μ` and its `s` values the standard-deviation bounds `σ`.
- **Count and shape** (checked in `VALUE`): for `sense = forward`, `count` MUST equal the number of granules of the value's shape (`E_SHAPE`):
  - 1 for tensor, even for a zero-element tensor (V24);
  - `|I|` for element;
  - `Π⌈nₖ/bₖ⌉` for block, which is 1 for a scalar with block rank 0 (V23).

  A block rank MUST equal the tensor rank (`E_SHAPE`).
- **Backward sense** (checked in `VALUE`): v1 defines it only for a `linalg.solve` output (uncertainty spec §6.3). It requires:
  - `kind` ∈ {`abs`, `prob.abs`} (`E_DOMAIN`);
  - provenance `op = "linalg.solve"` and `granularity = tensor` (`E_DOMAIN`);
  - `count = 2` (`E_SHAPE`).

  The two magnitudes are `ε_A` and `ε_b`: the solution exactly solves `(A* + ΔA) x̂ = b* + Δb` with `‖ΔA‖ ≤ ε_A` and `‖Δb‖ ≤ ε_b`, where the norm is the vector norm `norm` and its induced matrix norm (`max` gives the max-row-sum norm, `l1` the max-column-sum norm, `l2` the spectral norm). `A*` and `b*` are the references of the inputs named in `INPUTS`.

`EVIDENCE` children (safe-to-ignore, UTF-8) cite what backs the bound: measurement-log IDs or verifier attestations. A `measured` bound SHOULD carry them (uncertainty spec §4).

### 6.5 `PROV`: provenance

**Fixed part:** `origin:uvarint  producer:bytes16  op:str`.
- `origin`: 0 `program-input`, 1 `engine-output`, 2 `verifier-output`, 3 `fallback-output`, 4 `conversion`.
- `producer`: the 128-bit identifier of the producing component, as in its engine descriptor. It SHOULD be all zeros for program input. This is descriptive, not checked.
- `op`: the operation's name in the operation registry (engine descriptor §4), for example `linalg.solve`. It SHOULD be empty for program input.

Children:
- **`INPUTS`** (must-understand): `n:uvarint  d₁…d_n:bytes32`, the `DIGEST`s of the input values, in operand order.
- **`SEED`** (ignorable): the recorded random seed, for replay (audit B9).
- **`VERIFIED`** (ignorable): `verifier:bytes16  verdict:uvarint` (0 `pass`, 1 `fail`), an attestation that the named verifier checked this value.

A coordinator that requires lineage (audit B8, the requirement contract's integrity field) treats a value without `INPUTS` as unverifiable lineage. That is a policy, not a decode error.

### 6.6 `DIGEST`

**Fixed part:** `alg:uvarint  digest:bytes32`. `alg` = 1 means SHA-256; any other value is `E_DOMAIN`.

The digest is SHA-256 over the concatenation of two encodings:
1. the value's `REPR` as a complete record in canonical form. Every descendant record whose type has bit 0 = 1 is removed, recursively, whether known, unknown or skipped, and lengths are recomputed. If the value uses `REPR_REF`, use the referenced definition, encoded the same way (vector V20).
2. the complete `DATA` record (header included).

A mismatch is `E_DIGEST`.

The digest names the value's content (representation plus elements), not its bound or provenance. A value can be re-bounded (verified later) and keep its identity. `[reasoned]`

### 6.7 `DEFS`, `REPR_REF`, `PROV_REF`

`DEFS` carries `REPR` and `PROV` definitions for later reference within the same stream.
- **Numbering:** definitions are numbered from 0 in stream order, one counter for representations and one for provenances, across all `DEFS` messages in the stream.
- **`REPR_REF` and `PROV_REF`:** fixed part `index:uvarint`. An index not yet defined is `E_REF`.

References make the per-value metadata small enough for scalars (measurements `M-formal-0002` and `M-formal-0004`). A value encoded with references can only be decoded in its stream, so an archive keeps streams whole.

## 7. Streams

A *stream* is a sequence of top-level records sent in one direction of a session, or stored as a file. Every stream has exactly one `HELLO`, and it comes first.

| Rule | Checked | Error |
|---|---|---|
| The stream is empty, or its first record is not `HELLO` | after the first record's header | `E_FIRST` |
| A second `HELLO` in any stream | after its header and version decision | `E_UNEXPECTED` |
| `SELECT` in a file stream, or a second `SELECT` in a session stream | after its header and version decision | `E_UNEXPECTED` |
| `VALUE` or `DEFS` before the `eca.xf` version is fixed | after its header and version decision | `E_UNEXPECTED` |
| File stream: the `HELLO`'s `eca.xf` offer is missing (`E_NO_COMMON`), lists more than one version (`E_DOMAIN`), or lists a version this reader does not read (`E_NO_COMMON`). That fixes the version. The offer's `min` is not checked | after the `HELLO` is fully decoded | as stated |
| Session stream: the `SELECT`'s `eca.xf` choice is missing or names a version this reader does not read. That fixes the version | after the `SELECT` is fully decoded | `E_NO_COMMON` |

In grammar form, where `*` means any number of records:
- a file stream is `HELLO (DEFS | VALUE | ERROR | skipped)*`;
- a session stream is `HELLO (ERROR | skipped)* SELECT (DEFS | VALUE | ERROR | skipped)*`.

Unknown top-level records follow §3 rules 3–5.

**`ERROR`.** Fixed part `code:uvarint  detail:str`. Codes are those of §10.2, so a peer can say why it refused. Unknown codes are accepted.

**7.5 Archival readability (draft.2).** A reader of this revision also reads draft.1 streams, file or session (meta-architecture rule M2). Every valid draft.1 stream decodes to the same values under draft.2's rules. The only differences are in the diagnostic listing of skipped `NOTE` records (Appendix A) and in error codes for some *invalid* streams. This was checked by running the draft.1 vectors under the draft.2 reader: 76 of 78 agree, and the two that differ are exactly those cases (measurement-log `M-formal-0045`). A writer of this revision writes only draft.2. Negotiation still never pairs two different drafts (§8.2).

## 8. Version handshake, negotiation and downgrade protection

### 8.1 Messages

**`HELLO`.** Fixed part `role:uvarint  nonce:bytes16`.
- `role`: 0 `initiator`, 1 `responder`, 2 `file`.
- The nonce SHOULD be random in sessions. It MAY be zero in files.
- Children: one or more `OFFER`s, one per contract. They are sorted by contract name, compared bytewise, strictly increasing (`E_ORDER`; repeats are `E_DUPLICATE`).

**`OFFER`.** Fixed part `contract:str  min:uvarint  n:uvarint  (major:uvarint label:str)×n`, with `n ≥ 1` (`E_DOMAIN`).
- `min` is the lowest major version this side accepts for the contract. It comes from local policy and from the requirement contract's minimum-version field (audit C9).
- `label` is either `""` (an adopted version) or `"draft.N"`, where `N` is a decimal from 1 to 2³² − 1 without leading zeros. Anything else is `E_DOMAIN`.
- **Version order.** Versions are totally ordered by `(major, adopted-after-draft, N)`. Within a major, every draft precedes the adopted version, and drafts are ordered by `N`. The list MUST be strictly increasing in this order: `E_ORDER`, or `E_DUPLICATE` for equal entries.

**`SELECT`.** Fixed part `transcript:bytes32`.
- Children: one `CHOICE` per contract, strictly increasing by contract name (`E_ORDER`; repeats are `E_DUPLICATE`; a cross-field check after the child sequence), and optionally `AUTH`.
- **`CHOICE`**: `contract:str  major:uvarint  label:str`. `label` has the same domain as in `OFFER` (`E_DOMAIN`).
- **`AUTH`**: `alg:uvarint  tag:bytes32`. `alg` = 1 means HMAC-SHA-256; others are `E_DOMAIN`.

### 8.2 Selection function

For each contract `c` the initiator offers:
1. `floor(c) = max(min_I(c), min_R(c))`.
2. Let `C` be the versions present in **both** offers, compared by exact `(major, label)` equality, with `major ≥ floor(c)`.
3. If `C` is empty, or the responder did not offer `c`, the **whole** negotiation fails with `E_NO_COMMON` (vector N11). Otherwise `choice(c)` is the greatest element of `C` in the version order. Contracts offered only by the responder are ignored.

Consequences:
- Two different drafts never interoperate (vectors N06, M05).
- An adopted version beats a draft of the same major (N05).
- `draft.10` beats `draft.9` (N07).

### 8.3 Handshake

1. The initiator sends `HELLO_I`.
2. The responder sends `HELLO_R`, then `SELECT_R`, whose choices are the selection function's output and whose `transcript = SHA-256(bytes(HELLO_I) ‖ bytes(HELLO_R))`. Each `HELLO` is hashed as a complete record, exactly as sent or received.
3. The initiator checks, in order, and on failure sends `ERROR` and stops:
   - the transcript, recomputed over the `HELLO_I` it sent and the `HELLO_R` it received (`E_DOWNGRADE`; vector N10);
   - the selection function applied to the two offers. If it fails, the error is `E_NO_COMMON`;
   - that the list of `(contract, major, label)` triples in the `SELECT`, in order, equals the selection function's output (`E_DOWNGRADE`; N09). That check includes the floors. `NOTE` children are not compared.
4. The initiator sends `SELECT_I` with the same choices and transcript. The responder checks that `SELECT_I`'s transcript and `(contract, major, label)` list equal those of the `SELECT_R` it sent (`E_DOWNGRADE`). `HELLO_I` MUST have role `initiator` and `HELLO_R` role `responder` (`E_DOMAIN`).
5. **No value is acted on before its stream's `SELECT` has been checked.** On a channel that is not already integrity-protected, that also means after `AUTH` has been verified. A reader that has no session key on such a channel MUST stop with `ERROR`. This follows QUIC's rule that version information is validated as part of the authenticated handshake `[source: RFC 9368 §3–4]`.

### 8.4 What this protects against

| Threat | Protection | Limits |
|---|---|---|
| A **peer** that is buggy or hostile and picks a version lower than the best common one | Both sides recompute the deterministic selection (step 3) | — |
| A peer that **claims** not to support a higher version | Nothing can detect a lie about one's own capabilities. The **floor** is what protects: a requirement that needs semantics only version ≥ k has, sets `min = k`, and negotiation then fails rather than degrades (N04) | — |
| An **on-path attacker** that strips versions from `HELLO_I` | The transcript check | Only if `SELECT` is authenticated: the attacker could rewrite an unauthenticated transcript too. Over a channel that is not already integrity-protected, `SELECT` MUST carry `AUTH`, an HMAC-SHA-256 over the transcript keyed with a session key. **Key establishment is out of scope for v1** (open issue X-O1) |

This is the TLS 1.3 pattern: the transcript is bound into an authenticated message, and "the Finished MAC (and, where present, the signature) prevents downgrade attacks" `[source: RFC 9846 (July 2026, obsoletes RFC 8446) §4.1, §4.5.3, security appendix]`. The audit's C9 asked for both the floor and the binding. The floor is the stronger of the two, and the doc's "settle on the best common one" needs it added. Limit L9 records why: nothing can detect a peer that lies about its own capabilities.

### 8.5 Readers of recorded streams

A reader that only decodes a stored stream checks §7's version rules. It does not recompute the selection.

## 9. Archival readability vs acceptance

A reader that implements version `v` of this contract MUST keep decoding `v`-encoded streams for as long as it exists. That is archival readability.

Whether a decoded value is *acceptable for new work* is a separate, revocable policy, applied after decoding: for example "reject values encoded under a version later found flawed", or "reject `claimed` bounds". Decoding never implies acceptance. This answers audit C11; the lifecycle side is in `architecture/spec/meta-architecture.md`.

## 10. Conformance

### 10.1 Vector file

`vectors/vectors.json` holds `{contract, revision, comparison, vectors[]}`. Each vector has an `id`, a `category`, a `description` and an `expect`.

| Category | Input | Expectation |
|---|---|---|
| `valid`, and the `ok` cases of other categories | `hex`: a complete stream | `decoded` (Appendix A) equals the reader's diagnostic form, and re-encoding the decoded form reproduces `hex` exactly |
| `invalid`, `unknown-field`, `version-mismatch` with `ok: false` | `hex` | the reader rejects with `error`. Offsets and messages are not compared |
| `negotiation` | `hello_i`, `hello_r`; for `ok` cases also `select` | the selection function gives `choices` (or `error`); the transcript equals `transcript`; checking `select` per §8.3 gives `select_check` (`ok` or an error code) |
| `relay` | `unknown_types` | the types a value-changing relay keeps (Rule 5.3) |

**Comparison (draft.2).**
- JSON structures compare exactly.
- Integer fields (dimensions, counts, indices, versions, codes, `t` and `v` of skipped records) compare exactly as integers.
- Floating fields (magnitudes, `delta`, scales) compare by their binary64 bit pattern, so −0 differs from +0. The string `"inf"` appears only in magnitude positions and denotes +∞.
- An integer above 2⁵³ − 1 appears in the diagnostic form as a decimal string (vectors U15, V22), so that JSON readers that use binary64 numbers do not lose it.
- For `ok` vectors, re-encoding **`expect.decoded`** must reproduce `hex`. A conforming reader's own diagnostic form must do so too.

A reader conforms to this revision if it passes every vector. The reference codec's runner is `ref/check_vectors.py`.

### 10.2 Error codes

| Code | Name | Code | Name |
|---|---|---|---|
| 1 | `E_TRUNCATED` | 11 | `E_SHAPE` |
| 2 | `E_NONCANONICAL_VARINT` | 12 | `E_DOMAIN` |
| 3 | `E_VARINT_OVERFLOW` | 13 | `E_REF` |
| 4 | `E_UNKNOWN_CRITICAL` | 14 | `E_DIGEST` |
| 5 | `E_VERSION` | 15 | `E_UTF8` |
| 6 | `E_ORDER` | 16 | `E_FIRST` |
| 7 | `E_DUPLICATE` | 17 | `E_NO_COMMON` |
| 8 | `E_MISSING` | 18 | `E_DOWNGRADE` |
| 9 | `E_UNEXPECTED` | 19 | `E_LIMIT` |
| 10 | `E_LENGTH` | | |

`E_LIMIT` (19) is never expected by a vector; streams beyond the §3 limits are outside conformance.

## 11. Cost of the waist

The doc requires the waist's own cost to be measured from day one. Every number below is in `evidence/measurement-log/formal.jsonl`, with its command:
- bytes: `M-formal-0001` to `M-formal-0013`, a property of the format, reproduced independently by the Go implementation;
- pure-Python reference codec times: `M-formal-0014` to `M-formal-0040`, a prototype limit;
- compiled Go times: `M-formal-0048` to `M-formal-0072`, on one pinned core of a 2.3 GHz Xeon VM.

| Case | Payload | Message bytes | Overhead | Go encode | Go decode |
|---|---|---|---|---|---|
| Scalar f64, inline metadata | 8 B | 67 | 59 B (7.4×) | 0.24 µs | 0.82 µs |
| Scalar f64, `DEFS` references, `e8` bound | 8 B | 33 | 25 B (3.1×) | 0.32 µs | 0.76 µs |
| Scalar f64, references, `exact` bound | 8 B | 28 | 20 B (2.5×) | — | — |
| f64[1000], tensor bound | 8,000 B | 8,063 | 0.79% | 0.99 µs | 0.73 µs |
| f64[1000], block-64 bound | 8,000 B | 8,186 | 2.3% | 0.99 µs | 0.73 µs |
| f64[1000], element bound `e8` | 8,000 B | 9,057 | 13.2% | 2.9 µs | 1.8 µs |
| f64[1000], element bound f64 | 8,000 B | 16,057 | 100.7% | 1.8 µs | 2.5 µs |
| f64[1000,1000], tensor bound | 8 MB | 8,000,069 | 0.0009% | 0.91 ms | 1.1 µs (zero-copy) |
| f64[1000,1000], block 32×32 | 8 MB | 8,008,258 | 0.10% | 0.90 ms | 2.3 µs |
| f64[1000,1000], element `e8` | 8 MB | 9,000,065 | 12.5% | 3.0 ms | 0.80 ms |
| f64[1000,1000], element f64 | 8 MB | 16,000,066 | 100% | 1.8 ms | 1.5 ms |
| f64[1000,1000], tensor bound + `DIGEST` | 8 MB | 8,000,105 | 0.0013% | 5.3 ms | 4.5 ms |
| Baseline: copy 8 MB | — | — | — | 0.79 ms | — |

What the numbers say:
- **Tensors are cheap.** For tensors with a tensor- or block-level bound, the waist costs under 2.5% in bytes. Encoding a 1M-element matrix costs about one memory copy, which a zero-copy sender can avoid. Decoding is zero-copy.
- **Scalars are not.** The fixed per-value metadata is 20–59 bytes (limit L8). Values should cross as tensors, or scalars should be batched. Stream-scoped defaults are open issue X-O6.
- **Per-element bounds** cost 100% in binary64 but 12.5% in `e8`. One byte per element is enough for an upward-rounded power of two.
- **Digests** cost what SHA-256 costs: about 4.5 ms per 8 MB here. They are optional, required only where integrity requires lineage.

## 12. Security considerations

- **Size.** A reader MUST bound allocation by the bytes actually present, never by a declared count alone. §4 rule 2 makes the check normative.
- **Non-finite data** (Rule 1.4 of the uncertainty spec) is legal. Consumers that compute with values MUST handle it.
- **Lineage.** A `DIGEST` binds a value's content, not its claims. A bound or provenance can be forged by any producer. Derivation and the engine descriptor's `claimed`/`measured` marking (audit C8) are how a consumer weighs that.
- **Authentication.** Without `AUTH`, nothing here authenticates who produced a value.

## 13. Open issues

| # | Issue |
|---|---|
| X-O1 | Session key establishment for `AUTH`, or reliance on a channel that already authenticates |
| X-O2 | Several bounds on one value (uncertainty spec Rule 6.3). v1 allows one `BOUND` per `VALUE` |
| X-O3 | Streaming of very large `DATA` (chunking) and digests over chunks |
| X-O4 | Complex element types; asymmetric enclosures (uncertainty O2, O4) |
| X-O5 | A registry process for new `etype`, `op` names and record types (meta-architecture) |
| X-O6 | Stream-scoped default bound and provenance, so that scalars cost less (limit L8) |

## Appendix A. Diagnostic form (normative for conformance)

A reader's decoded form, compared against `expect.decoded`, is a JSON array with one object per top-level record.

**Unknown records.** An unknown or skipped record is `{"t": <type number>, "v": <version>, "body": "<hex>"}`.

**Known records.**

| Record | Object |
|---|---|
| `HELLO` | `{"t":"HELLO","role":…,"nonce":"<hex>","offers":[OFFER…]}` |
| `OFFER` | `{"contract":…,"min":…,"versions":[{"major":…,"label":…}…]}` |
| `SELECT` | `{"t":"SELECT","transcript":"<hex>","choices":[CHOICE…]}`, plus `"auth":{"alg":"hmac-sha256","tag":"<hex>"}` if present |
| `CHOICE` | `{"contract":…,"major":…,"label":…}` |
| `ERROR` | `{"t":"ERROR","code":…,"detail":…}` |
| `DEFS` | `{"t":"DEFS","defs":[REPR or PROV…]}` |
| `VALUE` | `{"t":"VALUE", "repr":REPR or "repr_ref":{"index":…}, "prov":PROV or "prov_ref":{"index":…}, "bound":BOUND, "data":"<hex>", "digest":{"alg":"sha256","hex":"<hex>"}?}` |
| `REPR` | `{"t":"REPR","etype":"<name>","dims":[…]}`, plus `"affine":{"stype":…,"gran":…,"block":[…]?,"scales":[…]}` |
| `PROV` | `{"t":"PROV","origin":…,"producer":"<hex>","op":…}`, plus `"inputs":{"digests":[…]}`, `"seed":"<hex>"` and `"verified":{"verifier":"<hex>","verdict":…}` when present |
| `BOUND` | `{"kind","sense","derivation"}`. When `kind` ∉ {`exact`, `unknown`}, add `"norm"`, `"gran"`, `"block"` (only for block), `"mtype"`, and `"eps":[…]` (or, for `dist.moments`, `"mu":[…]`, `"sigma":[…]`, `"family"`, `"corr"`). Probabilistic kinds add `"delta"` and `"scope"`. `"evidence":[strings]` when present |

**Codes, magnitudes and bytes.**
- Codes appear as their names from the tables above.
- Magnitudes appear as numbers equal to the decoded value, with `"inf"` for +∞.
- Hex is lowercase.

**Notes and skipped children (draft.2).** Any record object gets:
- `"notes":[…]` for its `NOTE` children, in wire order. A decoded `NOTE` appears as its text. A skipped record of the `NOTE` type (another version, or malformed under §3 rule 8) appears at its wire position as `{"t","v","body"}`, so that decoding and re-encoding is the identity (vector U11). `BOUND`'s `"evidence":[…]` follows the same rule for the `EVIDENCE` type;
- `"unknown":[…]` for every other skipped child, in wire order.

**Key presence.** `"notes"`, `"evidence"` and `"unknown"` appear only when non-empty. Optional sub-objects (`"affine"`, `"inputs"`, `"seed"`, `"verified"`, `"digest"`, `"auth"`) appear only when the child is present. `"eps"` (or `"mu"` and `"sigma"`) always appears when the kind carries magnitudes, even if empty (vector V14). `ERROR.code` appears as its number, not its name. Integers above 2⁵³ − 1 appear as decimal strings.
