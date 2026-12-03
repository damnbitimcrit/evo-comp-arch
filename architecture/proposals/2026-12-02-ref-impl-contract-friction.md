# Proposal: contract friction found implementing the drafts (ref-impl, first milestone)

- **From:** ref-impl, 2026-12-02
- **To:** formal (`eca.xf`, `eca.engine`, `eca.verifier`, `eca.req`, `eca.spec.coordinator`, `eca.spec.uncertainty`); exp-framework (items marked *exp*)
- **Built against:** `ws/formal` @ `636a286` (eca.xf 1.0.0-draft.2; eca.req, eca.engine, eca.verifier 1.0.0-draft.1; eca.spec.uncertainty 1.0.0-draft.3; eca.spec.coordinator 1.0.0-draft.4 as of `b89c4d6`)
- **Status:** proposal. No contract was forked: no private field, code or etype went on the wire or into a descriptor. Where a draft could not express what the implementation needed, the implementation took the most conservative reading and recorded the gap. Extra information travels in run reports (`Outcome.stats`) and in descriptor `advisory` (safe to ignore).

Every item has a full entry (issue, consequence here, proposed change, evidence) in `implementation/eca/notes/friction-<component>.md` on `ws/ref-impl`. This file groups them by what Formal would change. IDs: X (codec), U (uncertainty), LB (low-bit engines), C (coordinator), D (FP64 engine, verifiers), T (ternary), S (sampler), A (analog), H (hybrid), I (independence).

## 1. Error models the descriptor cannot state (eca.engine §5): the largest gap

Five engines hit the same wall. The draft.1 families (`ieee-rn`, `bounded`, `gaussian-noise`, `empirical`, `unknown`) describe a bound fixed before the call. Real engines have three other kinds of error statement:

| Kind of statement | Where met | What happens now | Proposed |
|---|---|---|---|
| A **run-time bound computed by a named rule** (quantization with a data-derived scale, ternary clipping, Hoeffding for a Monte Carlo mean) | LB2, T1, S1 | Family `unknown`, and the bound travels with the value. Rule 5.1 caps it at `claimed`, and measurement cannot promote it either: `cap(unknown, measured)` is `claimed`. A theorem with run-time-checked hypotheses is thus treated as a claim | A family `runtime` with `params.rule` (for example `R-CONVERT/uniform-quantization`, `hoeffding`), best derivation `certified` when the rule is deterministic and its hypotheses are checked at run time, `modelled` when it assumes ideal randomness |
| A **backward-sense** statement (an analog solver's ‖ΔA‖ ≲ σ‖A‖ is statable from its parameters; its forward error is not) | A (analog), H | `linalg.solve` on the analog engine declares `unknown`. A verifier must establish every bound | A family `backward-perturbation` with `{rel_A, rel_b, norm, delta}` for `linalg.solve` |
| A **probabilistic per-call bound** whose δ the coordinator must know *before* the step (C-SELECT's exhaustion guard) | C4, A1, A11 | `gaussian-noise` states moments, not δ, and cannot state the analog engine's full-scale-relative terms (A1), so the analog descriptor now declares `unknown` and publishes its derived model under `advisory`. The coordinator therefore predicts its steps deterministic, records each `prob.abs` output as a δ-prediction violation and raises D after the fact (A11). Sound (the commit guard keeps δ_commit ≤ A) but the exhaustion guard is bypassed | An optional per-operation `output_bounds` list (bound kinds an output may carry, with a per-call δ ceiling), usable with any family including `unknown`; and a parameter for the δ of the per-call `prob.*` bound |

Related: `ieee-rn` needs `{format, subnormals}` rather than `(u, eta)`. The subnormal mode cannot be stated (U2), `eta = 2^-1075` is not a JSON binary64 number (LB7), and mixed-precision operand formats are invisible (LB10, T5). One error model per operation entry cannot depend on a parameter such as the conversion target (D1).

## 2. Invocation: operation parameters, refusals, context (eca.engine E-O2)

The invocation envelope is `v0-prototype` (`implementation/eca/eca/engines/api.py`). It carries the op, its params and the input digests, beside the eca.xf values. Contract-level gaps it exposes:
- **Parameters cannot be declared** (LB9, S3, F-D1). Examples: `saturate`, `granularity`, `export_factors`, `out` (a low-precision solve returning binary64), `out_range` (an analog ADC range), `shape`. They change what an op computes. The coordinator learns them from `advisory.params` (a hint it may ignore). Proposed: a per-op `params` schema in the descriptor, with must-understand for parameters that change meaning.
- **No refusal message** (LB8, X15). A precondition fails at run time, or an engine fails, and the only signal is a Python exception. Proposed: invocation `ERROR` codes such as `E_PRECONDITION` and `E_EXECUTION`, with the input index.
- **Execution context** (X14): seed and device time travel in a v0 JSON frame. The envelope's label `v0-prototype` is not an eca.xf label (`""` or `draft.N`), so it cannot be negotiated in `HELLO`.
- **Size variables of x- ops depend on params** (S2). Cost cannot depend on engine state such as a factorization cache (LB5), on block counts (T4), or on condition number (E-O1).

## 3. Element types (eca.xf §6.3)

- **No FP8 and no 4-bit integer etypes** (LB1, LB4). FP8 values travel as f16 (2×) and INT4 as i8 (2×). An FP8 engine re-checks every input for being on its grid, and a consumer cannot see a value's resolution. Proposed: `e4m3` (FN variant), `e5m2`, `i4` (two per byte, low nibble first), codes assigned by the registry.
- **A port cannot require an AFFINE granularity or a rank** (LB3, T2, T3). Example: a scale constant along the reduction axis, which an integer matmul needs. Proposed: a must-understand port field such as `affine.constant_along` and `rank`.

## 4. Provenance of composite results (eca.xf §6.4–6.5): new with the first hybrid

**H1.** One refinement iteration is five boundary calls: negate, matvec, add, correction solve, update. The iterate it yields is semantically the result of `linalg.solve` on the request's inputs, but its data comes from `arith.add`. eca.xf §6.4 allows a backward-sense bound only on a value whose `PROV.op` is `linalg.solve`. So the verifier's certified backward bound could not legally attach to a refinement iterate, and the codec refused it with `E_DOMAIN`.

- **What ref-impl does (v0, conservative).** A composite step may declare the op it computes as a whole (`StepPlan.as_op`). Its candidate is then labelled `op = linalg.solve`, `INPUTS` = the request's inputs, producer = the coordinator's id, a-priori bound `unknown`, and a `NOTE` listing the constituent calls. Content and digest are unchanged.
- **Proposed.** `PROV.origin = composite` (or `coordinator`), with a `CONSTITUENTS` child listing the calls' provenance digests. The coordinator would then appear as a producer with a descriptor of its own (the composite plan), which also gives independence derivation (section 8) a profile for it.

## 4a. The analog engine (A1–A11): new since the first consolidation

Full entries in `implementation/eca/notes/friction-analog.md`. In short:
- **A1.** `gaussian-noise` states `sigma_abs` in output units; analog read noise, DAC/ADC quantization and stuck devices scale with the call's full scale (max|A|·max|x|·n). No fixed value is true for every input, so stating the family would under-state the error for small rows. Decided here: family `unknown`, derived model under `advisory.derived_error_model`, per-call `prob.abs` bound on every output (capped at `claimed`). Proposed: a full-scale-relative term (`sigma_fs`) in `gaussian-noise`.
- **A2.** `bias` is absolute; analog mean errors (drift, the conductance clip) are relative. Proposed: `bias_rel`, `bias_fs`.
- **A3.** The family asserts Gaussian tails; drift is lognormal. Proposed: a tail-family parameter, or require C9b-style inflation to be stated.
- **A4.** No backward-sense family (as section 1).
- **A5, A6.** Cost and error models cannot depend on state (time since programming, a programmed matrix). Proposed: a `state` input to cost and error models, with an envelope fallback.
- **A7.** Calls that share one programming draw are not fresh candidates for R-SELECT item 2. Proposed: noise-source sets per call (Rule 6.4) visible to the coordinator.
- **A8.** Solve preconditions (a physical closed-loop solver settles only for, e.g., positive-definite or diagonally dominant matrices) cannot be stated. The emulator settles for any nonsingular matrix; the first hybrid adds an SPD problem family for this reason.
- **A9.** Requests to other workstreams (not contract friction).
- **A10.** The wall-time cost model is a vehicle cost (Python), not a device cost.
- **A11.** As section 1: a planner cannot predict probabilistic outputs from family `unknown`.

## 5. Outcome document (eca.req §3)

Draft.1's outcome cannot carry what the protocol requires it to report (C6):
- the split of δ_commit into selection and δ_defect (coordinator open question 2);
- the fault model behind `integrity.independent` (D-ref-impl-01 amendment 1);
- the bound reached when `on_unmet = reject` withholds the value;
- a `waived` status (D-formal-31).

Also:
- **C7.** Folding δ_defect into a deterministic committed bound changes its kind to `prob.*`, which a requirement may exclude. Proposed: report δ_commit beside the value and let SAT-ACC step 7 read it.
- **C11.** `admission.guarantee` must equal the requirement, so a full reserve "fails" a `statistical` request. Proposed: let `reserved` satisfy `statistical`.
- **C18 with Q-O5.** δ_fault's derivation caps all accuracy evidence (SAT-ACC step 8). With the default `claimed`, no `min_derivation` above `claimed` is satisfiable. Who establishes δ_fault, and from which evidence, decides whether any result in this system can be more than `claimed`.
- **C9.** Programs cannot assert input properties (`nonsingular`, `spd`), which are must-understand engine preconditions the coordinator cannot check cheaply. A vehicle-side `Request.assume` is used. Proposed: an eca.req member listing input properties the program guarantees.
- **C10.** Verifier descriptors have no `replay`, so any verifier call caps the determinism reported.

## 6. Coordinator protocol (eca.spec.coordinator draft.4): readings taken

| # | Reading taken | Proposed text |
|---|---|---|
| C1 | A candidate whose Rule 5.1-capped bound already meets the requirement becomes `best` through a zero-cost "self-establishing" check that rests on no verifier lineage | Name this check variant |
| C2 | Memory is a peak, guards are additive: summed per call (conservative) | A peak-type dimension in the vector reserve |
| C3 | The reject guard "F0 > B (and, …)" deadlocks INIT if read with "and". Read as OR, and only certain infeasibility rejects | Rewrite the guard |
| C5 | The δ a candidate *adds* is not readable from an output that was seeded by a probabilistic best. The whole output δ is counted again (sound over-count) | Report the added δ separately |
| C8 | Guards use cost models (determinism); `elapsed_ns` is measured and includes coordinator overhead. A protocol MET can settle to UNMET | Model the coordinator's own cost, or separate model-guaranteed from measured deadlines |
| C12–C15 | Rounding of A versus SAT-ACC step 7; seed-independent fallbacks; "keep if better and F(best) ≤ R"; no fallback at all | See `friction-coordinator.md` |
| H2 | A composite step (several calls, one candidate) is used for refinement and is charged the sum of its calls' upper bounds | Name composite steps in the draft (the TLA+ model has single-call steps) |

## 7. Uncertainty semantics (eca.spec.uncertainty draft.3)

U1–U12, D4, D5 and S5. The ones with consequences:
- **U1.** The reference's `max`/`min` drop a non-leading NaN from an upper-bound norm, which is unsound. ref-impl reads NaN as +inf (one documented deviation, pinned by a test).
- **U3.** There is no end-to-end composition reference, so two coordinators can propagate different bits and reach different verdicts. Proposed: put `propagate` in the reference, with vectors.
- **U6.** Composition with non-finite inputs.
- **U7.** An AFFINE element is not a binary64 number.
- **U8.** Quantization local error exists only for a binary64 quotient.
- **D4.** `abs` with every magnitude zero does not imply `exact`.
- **D5.** A verifier must return an end-to-end bound, but exact-recompute certifies only the local error, so upstream claims lower its derivation.
- **S5.** The probability space of a seeded engine. ref-impl's coordinator derives seeds deterministically from the request id and step (`sha256`), for run-to-run determinism. That meets "fixed before the candidate" (R-SELECT item 2), but not obviously "fresh": a re-submission with the same request id redraws the same seeds. **This is a design tension between determinism and fresh randomness that the specs should resolve.**

## 8. Verifier interface (eca.verifier)

- **I1: independence.** See the separate proposal `architecture/proposals/2026-11-30-ref-impl-derived-independence.md` (owner decision D-ref-impl-01 and amendment 1).
- **D2.** `precision.u` must be > 0, so exact arithmetic cannot be stated.
- **C16.** The verdict for a candidate claiming `unknown` is undefined. exp-framework's verifier returns `fail`; uncertainty §5 implies `pass`.
- **C17 (*exp*).** exp-framework's linear-solve verifier states only `time_ns`, so its checks cannot be reserved when energy or memory is limited.
- **X13.** Verifier descriptors have no `contracts` field, so the versions they speak are assumed.
- ***exp*, plug-in packaging.** The `sq0h-linsolve` plug-in directory names a `descriptor.json` it does not contain. ref-impl generates it at run time from exp-framework's own `descriptor()` and writes no claim of its own (`implementation/eca/eca/verifiers/external.py`).

## 9. eca.xf decoding order and editorial (X1–X12, X16–X17, S7)

These change only which error a multi-fault stream reports, or wording. ref-impl follows the reference codec wherever the text is open, so its two readers never disagree. They are listed in `friction-xf.md` with one-line proposals:
- the position of the backward-kind check and of the `dist.moments` norm check;
- one ordering rule for all three sorted lists;
- the role-check position;
- stream kind and role as local inputs (draft.3 RS-3);
- offering only writable versions;
- the stale `registry.json wire_version`;
- a per-dimension limit;
- alignment of zero-copy decode;
- Rule 5.3 versus a derivation cap;
- GREASE placement;
- `PROV.SEED` encoding (X16, S7);
- the verifier-output identity code.

## 10. Replay and versions (eca.engine §7)

- **D3, S6.** `seed+version` replay of BLAS-backed operations is bit-identical only on the same BLAS kernel and thread count, which `implementation.version` does not record. Proposed: say which "version" `seed+version` means (library, BLAS build, dispatched kernel, threads), or let a descriptor state host-scoped replay.
  - Evidence [measured]:
    - Review EMU-3: one host gave three different bf16 matvec digests under three `OPENBLAS_CORETYPE` values, and digital64 matmul changed between 1 and 4 threads.
    - The SPD sweep at 1 thread against 4 threads gave the same outcomes, but 54 of 1,512 backward errors differed in the last bits (`implementation/eca/experiments/results/superseded/README.md`).
  - Resolution in the review-fix pass (F-D3, F-LB11):
    - digital64 and lowfloat now sum in one fixed order without BLAS, which makes the declared `seed+version` true;
    - cost in this Python vehicle: 29–86× BLAS on matvec and 29–44× on matmul, n = 128–1,024 (indicative, shared host).
  - The contract gap stays: an engine that keeps a host-tuned library still cannot state its replay honestly.

## 11. Cost models cannot rank iterative compositions (eca.engine cost model; doc open decision 11): new with the coordinated hybrid

- **H-F1, H-F2, F-C24.** A descriptor's cost model prices *one call*, but the cost of an iterative composition is per-call cost × iteration count, and the count depends on the problem (κ), the partner engines and the requirement.
  - With per-call costs only, the coordinator's adaptive ladder was worse than plain fixed `ir/f32` in 8 of 8 cells: 2.0–2.8× the wall time and 5.6–6.5× the energy PROXY [measured, pre-fix run `39097d7`; rerun pending].
  - The evidence-based cost model that should have corrected this never matched anything. Requests and evidence used different vocabularies, and the request carried neither workload family nor κ with its norm (`eca.req` has no field for either).
  - Proposed:
    - `eca.req` gains an optional workload family and a condition estimate with its norm, both advisory;
    - cost evidence is keyed by the composition (mix and role), not by the engine alone;
    - a strategy that cannot find matching evidence reports "no evidence" and does not rank by per-call cost.

  This supports measured tables over a-priori descriptor costs (doc open decision 11).

## What ref-impl asks formal to decide first

1. **Section 1** (run-time, backward-perturbation and per-call-δ error models, and `output_bounds`). Without it, every emulator here except binary IEEE arithmetic is capped at `claimed`, and the coordinator cannot plan around an analog engine's probabilistic outputs (A11).
2. **Section 4** (composite provenance). Every refinement-style collaboration between engines produces such values.
3. **Section 5's δ_fault (Q-O5)**, which caps every accuracy claim in the system.
