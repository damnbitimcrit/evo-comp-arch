# eca.xf economy investigation (formal workstream)

The owner's direction (2026-11-30): the measured overhead hints that ECA may benefit from hierarchical metadata, shared uncertainty descriptors, batching and implicit context, rather than full metadata on every value. **Do not sacrifice the richness of the contracts; find more economical ways of expressing them.** D-formal-35 adds: continue "without sacrificing semantic integrity or extensibility"; and D-formal-28: unknown noncritical elements may be forwarded opaquely.

## The criterion (strict form, since 2026-11-30)

**Richness is preserved** when every value, after decoding, *expands* to exactly the draft.2 inline `VALUE` it came from. That means its representation, uncertainty bound and provenance, and also every child record a draft.2 reader keeps. A candidate that fails this check is reported `LOSSY` and is out. `semantics.same` decides it; the rich form is documented at the top of `semantics.py`.

What is compared, value by value and in order:

- `REPR` (with `AFFINE`), `BOUND`, `PROV` and `DATA`, as before.
- The `NOTE` children (`"notes"`) and the unknown safe-to-ignore children (`"unknown"`) of the `VALUE`, `REPR`, `AFFINE`, `BOUND`, `PROV`, `INPUTS` (`prov.inputs_children`), `VERIFIED` and `DIGEST`. A shared template's children count as children of every value that expands from it.
- Skipped records: a `NOTE` or `EVIDENCE` of another version or not UTF-8 (SPEC §3 rule 8), a known safe-to-ignore type in a parent that does not allow it (rule 4), and a malformed `VERIFIED` or a `SEED` of another version. Each is kept as `{"t", "v", "body"}` at its wire position (Appendix A).
- Explicit empty lineage. `inputs: []` is an `INPUTS` record with n = 0, and differs from no `INPUTS`, which a coordinator treats as unverifiable lineage (SPEC §6.5).
- The value's `DIGEST` record, if it has one, with its children.
- Every floating field by its binary64 bit pattern: magnitudes, `delta`, `AFFINE` scales, and any float the harness does not interpret. So `-0.0` differs from `+0.0`.
- Any key the harness does not know is compared verbatim, so a decoder that invents a field fails too.

`normalize` treats two forms as equal only where the wire cannot tell them apart:

1. An empty child list equals an absent one.
2. Unknown children compare in wire order, which is by type number and stable for repeats.
3. `"inf"` is the same as float +inf.
4. A decimal-string integer equals its int.
5. A `DIGEST` given as `True` or `"auto"` equals the computed hex.

Not part of a value, so not compared: children of `REPR_REF` and `PROV_REF` (they belong to the reference), `DEFS`, and top-level records that are not values.

A `DIGEST` is checked only as a record that must survive with the right content. An unkeyed digest or seal detects *accidental* corruption (bit flips, truncation, a faulty relay that reorders, drops or duplicates). It also lets a party that already holds an authenticated copy of the digest check content against it. It does **not** detect deliberate modification by anyone who can rewrite the content and recompute the hash. Authenticity needs a signature, a MAC under a key the intermediary lacks, an authenticated channel, or a digest from a trusted source (D-formal-33; `architecture/contracts/exchange-format/security/`).

### What changed on 2026-11-30, and why

The four panel reviewers found the first harness weaker than it read:

- **NOTE and unknown children.** `from_xf_value` stripped them and `normalize` ignored them, so a candidate that dropped template NOTEs or unknown children passed: scoped-groups review F1, implicit-context D1/D1b, shared-descriptors B3. That conflicts with Rules 5.2/5.3 and D-formal-28.
- **Explicit empty lineage.** `to_xf_value` dropped `inputs: []`, so even `xf-inline` was LOSSY on it (shared-descriptors A23, columnar-batches A-empty-inputs, implicit-context D4). The harness could not judge any candidate on it.
- **Skipped `EVIDENCE` records** had no place in the rich form (implicit-context D2).
- **`AFFINE` scales** were compared as floats, so `-0.0 == +0.0` (all four reviewers).
- **A value's `DIGEST`** was not compared at all.

The changes, file by file:

- **`semantics.py`:**
  - The strict rich form. `normalize` and `same` use bit patterns everywhere and carry every child list.
  - `differences` and `summarize` report every differing field (positions folded) for reports.
  - `to_xf_value` and `from_xf_value` carry every child, empty `INPUTS` and `DIGEST`.
  - A self-test, `python3 semantics.py`: 22 mutations of W9, each dropping or altering one feature, must be detected. 4 canonical respellings must not be. Every baseline must round-trip W9.
- **`baselines.py`:** every baseline carries the strict form. `xf-defs` shares a `REPR` or `PROV` only when its encoded bytes, children included, are identical. `validate(values)` checks that a workload is valid draft.2, survives the reference reader exactly and re-encodes byte for byte.
- **`workloads.py`:** adds W9 and W10, plus `PARTS` and `LABELS` for diagnosis.
- **`bench.py`:**
  - Every workload is validated first.
  - Each encoder gets a private deep copy and is compared against the pristine source.
  - LOSSY rows print the differing fields with counts and the first differing value.
  - `--parts` reruns a LOSSY encoding on each part of W9 and W10, and a summary table is printed at the end.
  - The exit status is 1 only if a baseline is LOSSY or a workload is invalid (a harness bug). A LOSSY candidate is a result, not a harness bug.

**Stricter, never weaker.** Every W1–W8 byte count is identical to the previous harness, and every W1–W8 row is still `ok` for all eight encodings. Only W9 and W10, the new workloads, produce new verdicts.

**Side effect on candidates.** columnar-batches, scoped-groups and shared-descriptors call `semantics.to_xf_value` or `from_xf_value` inside their codecs: for the inline fallback, for decoding inline values, and as shared-descriptors' `SEAL` input. The corrected functions change those paths too (the inline fallbacks now keep children and empty `INPUTS`). On W1–W8 this changes no byte.

## Results (2026-11-30, `bench.py --parts`)

Metadata bytes per value. `LOSSY`: the decoded values differ from the source. `CRASH`: encode or decode raised. In both cases the numbers are not comparable.

| encoding | W1 | W2 | W3 | W4 | W5 | W6 | W7 | W8 | W9 | W10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| xf-inline | 59.00 | 127.99 | 69.00 | 56.91 | 4061.04 | 1072.41 | 167.16 | 114.00 | 224.33 | 164.55 |
| xf-defs | 32.01 | 133.91 | 34.01 | 28.61 | 4028.09 | 1076.48 | 172.28 | 125.00 | 153.98 | 151.69 |
| inline+zlib9 | 5.14 | 63.99 | 0.29 | 3.81 | 27.93 | 537.73 | 52.92 | 173.00 | 34.30 | 38.86 |
| inline+lzma | 2.69 | 27.75 | 0.41 | 3.28 | 12.30 | 368.08 | −71.52 | 2788.00 | 29.73 | 28.74 |
| columnar-batches | 0.03 | 3.90 | 0.03 | 0.98 | 0.36 | 501.41 | 17.66 | 114.00 | LOSSY | LOSSY |
| implicit-context | 5.05 | 10.01 | 5.05 | 6.76 | 6.18 | 19.82 | 23.28 | 182.00 | CRASH | CRASH |
| scoped-groups | 0.01 | 4.97 | 0.01 | 0.80 | 0.12 | 1.44 | 16.00 | 114.00 | LOSSY | LOSSY |
| shared-descriptors | 4.01 | 12.88 | 4.02 | 4.08 | 5.14 | 19.54 | 33.12 | 114.00 | CRASH | CRASH |

All four candidates now fail the strict criterion. That is the expected outcome, and it is information: the losses below were invisible to the first harness. None of the four keeps NOTE and unknown children through its templates, so none yet meets D-formal-35's extensibility condition.

What each loses, from the per-part reruns. W9 parts are its five families; W10 parts are the reviewers' corpora.

| candidate | loses | crashes |
|---|---|---|
| columnar-batches | NOTE and unknown children of `REPR`, `BOUND`, `PROV`, `INPUTS`, `VERIFIED`, `DIGEST` and the value (all 5 W9 families; W10 parts scoped F1, implicit-context, shared-descriptors). Also explicit empty `INPUTS` when no value in the stream has lineage or a `DIGEST` (W10 part "empty lineage alone": 7 of 7 lose `prov.inputs`). In a mix, another value's lineage hides that bug. | none |
| implicit-context | NOTE and unknown children of `REPR`, `BOUND`, `PROV`, `INPUTS` and `VERIFIED` (W9 families 0, 1, 3; W10 parts F1, shared-descriptors). Also the value `DIGEST` (W10 columnar part: 112 of 200 values). | encode raises `TypeError: unhashable type: 'dict'` on any skipped `EVIDENCE` record, as reviewer D2 reported (W9 families 2 and 4, W10 implicit-context part). One such value stops the whole stream. |
| scoped-groups | the same children as columnar-batches, and the whole value `DIGEST` (W9 family 2; W10 columnar part: 112 of 200). | none |
| shared-descriptors | `PROV` NOTE and unknown children (W9 families 0, 3, 4; W10 parts F1, implicit-context, shared-descriptors), value-level NOTEs (family 4), and `INPUTS` NOTEs (W10 shared-descriptors part, its reviewer's B3 case; a 3-value check with external inputs only loses them too). It keeps `REPR`, `BOUND` and `VERIFIED` children: W9 family 1 passes. | decode raises `E_DIGEST: seal does not match the expanded values` wherever its compact path drops an explicit empty `INPUTS` or a value `DIGEST` (W9 family 2; W10 parts lineage_tricks, columnar rnd_values, empty lineage alone, and therefore every whole-stream run). Its encoder computes the unkeyed `SEAL` from `semantics.to_xf_value` over the full expansion, and its decoder expands less. The seal caught an *accidental* inconsistency between the codec's own encoder and decoder, which is what an unkeyed seal can catch. It shows nothing about deliberate modification. |

All four keep `AFFINE` children: no `repr.affine.*` path differs in any run. columnar-batches, scoped-groups and shared-descriptors also keep skipped `EVIDENCE` records (no `bound.evidence` path differs); implicit-context crashes on them. columnar-batches, implicit-context and scoped-groups still lose the unknown `BOUND` child of W9 family 1, a `SEED` record placed where `BOUND` does not allow it.

Every candidate passes the other W10 parts on their own. Those parts are the reviewers' corpora of hard shapes, kinds and lineage: hetero, edge_shapes, moments_prob_backward, affine_trit, lineage_tricks (except shared-descriptors), seeds, zero_elem_column, and columnar rnd_values (except implicit-context and scoped-groups, which drop its `DIGEST`s).

## Files

| File | Holds |
|---|---|
| `semantics.py` | The strict rich form, `normalize` / `same` / `differences` / `summarize`, value digests, the draft.2 inline conversions, and a self-test (`python3 semantics.py`) |
| `workloads.py` | W1–W10, deterministic. W1–W8: scalars without and with lineage, supervisor decisions, mixed scalars, uniform and varying per-element bounds, a refinement trace, a large matrix. W9: children at every level, in five families. W10: 1,883 values in 12 parts ported from the four `review_test.py` corpora. `PARTS` and `LABELS` serve diagnosis |
| `baselines.py` | eca.xf draft.2 inline, draft.2 with `DEFS`, and the inline form under zlib and lzma; `validate(values)` |
| `bench.py` | Runs everything, validates the workloads, checks equivalence, reports what differs |
| `candidates/<name>/codec.py` | One candidate encoding each: `NAME`, `encode(values) -> bytes`, `decode(bytes) -> values` |

```bash
python3 evidence/scripts/formal_xf_economy/semantics.py        # harness self-test (about 1 s)
python3 evidence/scripts/formal_xf_economy/bench.py --parts    # everything (about 2.5 min, pure Python)
python3 evidence/scripts/formal_xf_economy/bench.py [--only W9,W10] [--candidates name] [--no-baselines] [--parts] [--json out.json]
```

**Metadata cost** is the total bytes minus the payload. For compressed encodings it is the total minus the same compressor applied to the payload alone. Times are pure Python, a prototype limit; compare bytes first.

## What this check does not cover

- It compares decoded values only. It says nothing about the compact bytes themselves: one canonical encoding, malleability, covert channels and error precedence need their own tests (the reviewers' sections B to G).
- It does not test relays. Rule 5.3's copy-safe behaviour, applied when a value is changed, is a separate check.
- It tests no integrity or authentication claim. A digest or seal appears here only as a record that must survive (see above).
- The workloads are synthetic. In W10, magnitudes a candidate's own rule would produce are replaced with `mag()`, which rounds up into the mtype, and random bytes come from a seeded generator. A candidate's rule-fitting paths are therefore exercised less than in its reviewer's script.
- A mix can hide an encoder bug that shows only in a uniform stream. For that reason `--parts` reruns each part alone, and "empty lineage alone" is a separate part.
