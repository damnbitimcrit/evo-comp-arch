# Contract friction: ternary engine

Component: `eca/emulators/ternary/` (engine, TQ1_0 weight memory) and
`tests/test_ternary.py` (ref-impl build phase, 2026-12-02). Contracts as
vendored from ws/formal 636a286: eca.xf 1.0.0-draft.2, eca.engine
1.0.0-draft.1, eca.spec.uncertainty 1.0.0-draft.3. Built against wp1's trit5
library at `bdb7d9710bf26ec0deff5a8d09bd8de1d79f6a08`. Each item: contract and
section, issue, consequence here, proposed change. Where a spec could not
express what the engine needs, the engine uses the most conservative
expressible reading; nothing private is on the wire or in the descriptor.
Items already recorded for lowint/lowfloat (`notes/friction-lowbit.md`) are
cited, not repeated.

## F-T1. A local error that is computed exactly at run time has no family (eca.engine 5; uncertainty 6.2)

- **Issue.** Ternary absmean quantization clips: an outlier at `40 f16(s)` is
  stored as `f16(s)` with error `39 f16(s)`. R-CONVERT's uniform-quantization
  rule assumes no clipping ("Clipping makes lambda unbounded on the clipped
  elements unless the producer bounds the clipped mass"), and no draft.1
  error-model family states a data-dependent local error (same gap as
  F-LB2). Yet for `convert` the local error is trivially computable exactly:
  `f` is the identity, so `lambda_i = |x^_i - y^_i|` from the input and the
  output alone.
- **Consequence.** `convert` declares `family: "unknown"` and attaches the
  run-time bound `lambda_i = up(|x^_i - y^_i|)` (exact here, README 2.2).
  Rule 5.1 caps it at `claimed`, and `cap("unknown", "measured")` is
  `claimed` too: a bound that is a BA64 evaluation of the exact error can
  never rise above `claimed` through the descriptor. A verifier holding both
  values can re-establish it at `certified` at O(n) cost.
- **Proposal.** In uncertainty 6.2, a rule "R-CONVERT, computed: for any
  re-encoding, `lambda_i = up(|x^_i - y^_i|)` evaluated under BA64 is a local
  error, derivation certified"; and in eca.engine 5 a family such as
  `computed` ("the engine attaches the local error the named rule computes
  from inputs and outputs"), best derivation `certified`. That also covers
  F-LB2's quantizers with and without clipping.

## F-T2. The AFFINE shape an engine accepts cannot be declared (eca.engine 3)

- **Issue.** The ternary engine stores weights in TQ1_0 blocks, which hold
  one fp16 scale per 256 weights of a row. It therefore needs A's AFFINE
  scale to be constant within each (row, 256-column) block and a binary16
  number. Ports list etype names only (F-LB3 for lowint's per-row/per-column
  variant).
- **Consequence.** A coordinator may route a trit5 value with, for example,
  `block (1, 128)` scales or f32 scales off the binary16 grid; the engine
  refuses it at run time (`InputRefused`, F-LB8). The rule is in `advisory`
  and the README only.
- **Proposal.** As F-LB3, a must-understand port field, here for example
  `"affine": {"stype": ["f16"], "constant_within": [1, 256]}` (a tile inside
  which the scale must not vary), or `"stype_grid": "f16"` beside it.

## F-T3. A port cannot require a rank (eca.engine 3)

- **Issue.** `convert` quantizes matrices only (scales are per 256 weights of
  a row; a rank-1 or rank-3 tensor has no rows). `max_dims` caps each
  dimension; nothing states the rank.
- **Consequence.** Run-time refusal of non-matrices.
- **Proposal.** A port field `rank` (exact) or `ranks` (allowed list),
  must-understand.

## F-T4. A cost polynomial cannot see block counts or shapes (eca.engine 6, 4; E-O1)

- **Issue.** The work of a blocked operation is proportional to the number
  of blocks per row, `ceil(n/256)`, which is not a polynomial. For `convert`
  the registry's only size variable is `n` = total elements, so the
  descriptor cannot tell a 1 x 65,536 matrix (256 blocks) from a
  65,536 x 1 matrix (65,536 blocks).
- **Consequence.** The energy polynomials use `ceil(n/256) <= n/256 + 1`
  (matvec, matmul) and, for `convert`, blocks <= elements, which overstates
  the division events of a wide matrix up to 256-fold (one binary64 multiply
  per element instead of per 256 elements). Sound, loose.
- **Proposal.** Size variables for `convert` that keep the shape (`m`, `n`
  for matrices), or polynomial terms with a ceiling divisor
  (`{"coef": c, "pow": {"n": 1}, "ceil_div": {"n": 256}}`), evaluated in BA64
  like the rest.

## F-T5. `ieee-rn` again describes a bound, not a mechanism (eca.engine 5)

- **Issue.** The ternary matvec is not a binary64 dot product: it sums each
  block with additions and subtractions, multiplies the block sum by the
  scale, and adds the block products. The §6.2 matvec formula with
  `u = 2^-53` still bounds it (README 3.2: every term sees at most
  `L_j + nb - 1 <= n` roundings), but that needs a proof the descriptor
  cannot point to.
- **Consequence.** None for soundness here; a reader that takes `ieee-rn`
  to mean "a binary64 dot product" is wrong about the mechanism. Same
  finding as F-LB10.
- **Proposal.** F-LB10's: say in eca.engine 5 that a family states a bound
  on the result, and let an error model cite its derivation (`params.proof`
  or an `evidence`-like list of documents).

## Findings that are not friction

- **The wire and memory encodings stay apart, as audit B2 proposed.** eca.xf
  `trit5` is wp1's trit5-raw: our codec's DATA equals `trit5_ref.pack`
  (first trit most significant, padding digit 1) on every tested shape, and
  each control code 243..255 in DATA is `E_DOMAIN` [computed]. eca.xf 6.3
  cites trit5-raw at commit `dade60e`; the agreement still holds at
  `bdb7d97`. TQ1_0 lives only inside the engine; the same weights do use
  TQ1_0 bytes 243..255 there [computed], which is exactly why they could not
  be carried as `trit5`. Conversion between the two is the 243-entry map.
- **trit5 + AFFINE (stype f16, block (1, 256)) expresses "one scale per
  block" exactly** (eca.xf 6.3's stated purpose), and the stored scales are
  the same binary16 numbers TQ1_0's `d` holds, so no rounding happens
  between wire and memory.
- **Two padding conventions** coexist without conflict: trit5-raw pads a
  partial last byte with trit 0 (digit 1); TQ1_0's `qh` bytes carry four
  trits and a fifth digit 0 (trit -1); this engine completes a partial
  256-weight block with trit 0 in memory (TQ1_0 itself has no partial
  blocks). Each is internal to its own layer.
- **Control codes never reach a value.** The engine emits none; eca.xf maps
  `UNCERTAIN`/`POISON`/`NOT_READY` to bounds, errors and absence (audit G3).

## For the session lead (vehicle, not contract)

- `eca/energy.py` class `"trit"` (no multiply, i8-add energy) is not used by
  this engine, which accumulates binary64 activations as specified; pricing
  its adds as i8 adds would understate the PROXY about 60-fold. The class
  fits a datapath with 8-bit activations; its comment could say so.
- `usage.conversions` has no definition beyond "DAC/ADC or representation
  conversions"; this engine counts elements quantized (convert) and block
  dequantizations (matvec, matmul). A one-line definition per engine class in
  `eca/engines/api.py` would make the numbers comparable.
- `notes/HANDOFF.md` lists the ternary emulator as not started; it now
  exists (unreviewed).
