# Contract friction: low-bit formats and engines (lowfloat, lowint)

Component: `eca/formats.py`, `eca/emulators/lowfloat/`, `eca/emulators/lowint/`
(ref-impl build phase, 2026-11-30). Contracts as vendored from ws/formal
636a286: eca.xf 1.0.0-draft.2, eca.engine 1.0.0-draft.1,
eca.spec.uncertainty 1.0.0-draft.3. Each item: contract and section, issue,
consequence here, proposed change. Where the spec could not express what an
engine needs, the implementation uses the most conservative expressible
reading; nothing private is put on the wire or in a descriptor.

## F-LB1. No FP8 or 4-bit element types (eca.xf 6.3)

- **Issue.** The etype registry has f64, f32, f16, bf16, integers and trit5.
  OCP FP8 (E4M3, E5M2) and INT4 have no code.
- **Consequence.** FP8 values travel as `f16` (2 bytes per element instead of
  1), INT4 as `i8` (1 byte instead of 0.5) [reasoned; the INT4 packed/carried
  byte counts are reported in `usage.detail`]. The wire does not say the
  values lie on the narrower grid, so (a) every FP8 engine must re-check its
  inputs and refuse off-grid ones (`check_grid`, a full pass over the data),
  and (b) a consumer cannot know the value's resolution from its
  representation.
- **Proposal.** A registry minor revision adding `e4m3`, `e5m2` (1 byte each,
  E4M3 = the "FN" variant: no infinity, NaN = S.1111.111) and `i4` (two's
  complement, two per byte, first element in the low nibble, odd count padded
  with 0). The codes are the registry's to assign. Same item as
  `architecture/proposals/2026-11-30-ref-impl-xf-etypes.md`.

## F-LB2. No error-model family for a data-dependent local error (eca.engine 5)

- **Issue.** Symmetric quantization with a data-derived scale has a local
  error `s/2 + u|x| + s eta` (uncertainty 6.2, R-CONVERT item 2) whose `s`
  depends on the data. No draft.1 family (`ieee-rn`, `bounded`,
  `gaussian-noise`, `empirical`, `unknown`) states it.
- **Consequence.** lowint `convert` declares `family: "unknown"` and attaches
  the run-time BA64 bound to each value. Rule 5.1 caps it at `claimed`, and
  `cap("unknown", "measured")` is also `claimed`, so no amount of measurement
  can promote a bound that is in fact a theorem with run-time-checked
  hypotheses (no clipping by construction, binary64 RN checked at start-up).
- **Proposal.** A family such as `uniform-quant` with params
  `{quotient: "binary64" | "exact", stype, dequant: "exact" | "rounded"}`
  whose local error is R-CONVERT's uniform-quantization formula evaluated at
  run time on the value's own scales, best derivation `certified`; or, more
  generally, a family `runtime` ("the engine attaches a bound computed by the
  named rule") with the rule name as a param.

## F-LB3. A precondition on an input's AFFINE granularity cannot be declared (eca.engine 3, 4)

- **Issue.** lowint matvec/matmul need A's scale constant along each row and
  B's along each column, so that the k-sum is a pure integer sum. Ports list
  only etype names (`reprs`), and `preconditions` is the closed enum
  `square | nonsingular | spd`.
- **Consequence.** A coordinator can route a per-row-scaled B (what lowint's
  own `convert` produces for a matrix by default) and gets a run-time refusal.
  The engine documents the rule in `advisory` (safe to ignore, so not binding)
  and in its README.
- **Proposal.** A port field, for example `affine: {"gran": ["tensor",
  "block"], "constant_along": [1]}` (axes along which the scale must not
  vary), or registry preconditions `scale-per-row`, `scale-per-column`.
  Must-understand, like `preconditions`.

## F-LB4. Inputs must lie on a narrower grid than their etype (eca.engine 3)

- **Issue.** An FP8 engine's error model assumes FP8 operands, but its ports
  can only say `f16`. Nothing in the descriptor says "f16 values that are
  E4M3 values".
- **Consequence.** Runtime refusal (`InputRefused`) of off-grid values; a
  coordinator cannot plan around it. Disappears with F-LB1.
- **Proposal.** F-LB1; or a port field `grid: "e4m3"` until the etypes exist.

## F-LB5. Cost that depends on engine state (eca.engine 6; open issue E-O1)

- **Issue.** lowfloat `linalg.solve` caches LU factors by A's digest. A
  repeated A costs O(n^2) (triangular solves) instead of O(n^3). The cost
  model is a polynomial in `n` that must bound every execution.
- **Consequence.** The descriptor states the cache-miss polynomial. For
  n = 256 in binary16 the hit costs about 0.016 s against 0.24 s for a miss
  [measured, README]: the coordinator's reserve for repeated solves (the
  mixed-precision refinement loop of the first hybrid) is overstated about 15x.
- **Proposal.** Under E-O1: an optional second polynomial with a stated
  condition, for example `"cost_model_if": {"same_input_digest": ["A"],
  "time_ns": ...}`, usable for a reserve only when the coordinator can check
  the condition itself (it knows the digests it sent).

## F-LB6. `factorization-export` has no defined mechanism (eca.engine 8, 3)

- **Issue.** The hook name exists, but not how factors are requested or
  returned, their representation, or what their bound means. An output port
  cannot be optional.
- **Consequence.** v0-prototype: `params {"export_factors": true}` (in the
  v0 invocation envelope, E-O2) adds outputs L, U, perm. They are not
  declared in the descriptor's `outputs` (declaring them would say every
  solve returns four values). Their bound is `unknown`, because eca.engine
  defines no reference for factors (uncertainty Definition 1.2 needs one).
  A verifier must know the convention out of band.
- **Proposal.** Optional output ports (`"optional": true`, produced on
  request), and a registry entry for the factors' semantics: either an op
  `linalg.lu` (reference: the exact LU of the reference matrix, which is
  usually not what a verifier wants) or a declared "evidence output" whose
  bound is `exact` with respect to "the factors this execution used", which
  needs a new reference kind in the uncertainty spec.

## F-LB7. `eta` of binary64 is not a binary64 number (eca.engine 5, params)

- **Issue.** `ieee-rn` params are JSON numbers; binary64's `eta = 2^-1075`
  is below the smallest subnormal, so no JSON number parses to it (the
  decimal 2.47e-324 parses to 0 or 2^-1074).
- **Consequence.** lowint's descriptors state `eta = 2^-1074`, BA64's
  `RU(eta)` (uncertainty Rule 7.1 item 5), a slightly larger and therefore
  sound claim. A reader that treats `eta` as exact is off by 2x.
- **Proposal.** Say that `ieee-rn` params are upper bounds rounded up
  (`RU`), or allow `eta` as a power-of-two exponent (`"eta_log2": -1075`).

## F-LB8. No refusal message for a run-time precondition failure (eca.engine; E-O2)

- **Issue.** An engine that receives an input it cannot compute on correctly
  (wrong etype, off-grid FP8, wrong AFFINE granularity, accumulation that
  could exceed 2^53) has no contract-level way to say so.
- **Consequence.** Each engine raises its own `InputRefused(ValueError)`
  (v0-prototype); the coordinator must catch a Python exception.
- **Proposal.** With E-O2's invocation contract: an `ERROR` reply with codes
  such as `E_PRECONDITION`, `E_DOMAIN`, carrying the offending input index.

## F-LB9. Operation parameters are not declared anywhere (eca.engine 3; E-O2)

- **Issue.** `convert {"saturate": true}`, lowint `convert {"granularity":
  ...}`, `{"bound_gran": ...}`, `solve {"export_factors": true}` change what
  an op computes or returns, but a descriptor cannot list them.
- **Consequence.** They live in the v0-prototype envelope and the READMEs.
  A coordinator only learns them out of band.
- **Proposal.** A `params` schema per operation entry (must-understand when
  it changes the output's meaning, like `saturate`).

## F-LB10. The accumulation format of a mixed-precision matvec (eca.engine 5)

- **Issue.** lowfloat matvec reads FP8/binary16/bfloat16 operands and
  accumulates in binary32. `ieee-rn` has one `(u, eta)`; the descriptor
  states binary32's. That is sound (the formula with binary32's constants
  bounds the computation), but the operand format is not visible.
  Similarly, lowint's matvec states `ieee-rn` with `u = 2^-53` though it does
  not compute a binary64 dot product: the formula still bounds it (proof in
  `eca/emulators/lowint/README.md`), but a verifier that reads `ieee-rn` as
  "computed in binary64" would be wrong about the mechanism.
- **Proposal.** Document in eca.engine 5 that `ieee-rn` states a bound, not a
  mechanism; optionally a `params.operand_format`.

## Findings that are not friction (recorded for the reconciliation)

- **ml_dtypes' float64 path does not double-round** [computed:
  tests/test_formats.py::test_ml_dtypes_float64_path_characterized]: on every
  float64 midpoint between adjacent E4M3, E5M2 and bfloat16 values, and their
  float64 neighbours, ml_dtypes 0.7.0 agrees with an exact rational
  reference, and so does NumPy's float16. `eca.formats` is nevertheless
  tested against the exact reference for float64 inputs, as the task asked.
- **NumPy float16 keeps NaN payloads**; ml_dtypes canonicalizes NaN (sign
  kept). `eca.formats` canonicalizes for every format (E4M3 0x7f|S, E5M2
  0x7e|S, binary16 0x7e00|S, bfloat16 0x7fc0|S).
- **E4M3 at 464 = 448 + ulp/2** rounds to 448 (tie to even; 480 would be the
  NaN slot) in ml_dtypes and here; R-CONVERT's check `|x| < 464` gives it
  `lambda = +inf` anyway, which is conservative.
- **The OCP FP8 specification was not read** in this session. E4M3/E5M2
  semantics (special values, 448, 57344) come from ml_dtypes and the Formal
  reference; the saturating treatment of infinities (`+-max`) is [unverified].
- **Loader (vehicle, not contract):** `eca.engines.loader` executes a binding
  file afresh for every manifest under one module name, so the five lowfloat
  instances have five copies of `engine.py` and distinct `InputRefused`
  classes. Requested: cache binding modules by absolute path.

## F-LB11. Replay `seed+version` and BLAS (eca.engine 7). Review-fix pass, finding EMU-3

lowfloat's matvec/matmul declared `seed+version` while going through
OpenBLAS sgemv/sgemm, whose summation order depends on the dispatched kernel
and the thread count; `implementation.version` names only NumPy. On this
host the same bf16 inputs gave other bits under `OPENBLAS_CORETYPE=Prescott`
and under another thread count [measured: review probe t_blas.py]. Fixed by
a canonical order without BLAS (`canonical_matmul`: each product rounded to
binary32, summed left to right), so the claim is true on any host with IEEE
binary32 elementwise arithmetic and the same NumPy [reasoned; computed under
five OPENBLAS_CORETYPE / thread settings]. The cost is a vehicle cost
(k Python iterations instead of one BLAS call). Same issue and choice as
friction-digital64.md F-D3. The contract gap stays: eca.engine 7 gives no
way for an engine that does use a host-tuned library to state that its
`seed+version` replay is host-scoped.

## F-LB12. An output the declared repr cannot hold, learned only after computing (eca.engine 3; E-O2; F-LB8, F-LB9). Finding EMU-4

The lowfloat solve scales A and b by powers of two before demoting, so its
solution x = x' sb / sA can lie outside the carrier etype's range (beyond
65504 for f16, below its least subnormal), which the engine learns only
after solving. It used to escape as a bare `ValueError` from the carrier
codec. Now the engine refuses with its `InputRefused` naming
`params {'out': 'f64'}`, and with `out = 'f64'` returns x (and exported L,
U) exactly in binary64 [computed: tests/test_review_emulators.py::test_emu4_*].
Gaps: draft.1 has no refusal message (F-LB8) and cannot declare the `out`
parameter (F-LB9), so a generic coordinator sees an engine failure and
cannot know that a retry with `out = 'f64'` would succeed unless it reads
`advisory.params` (the reference coordinator's refine strategy does).
