# Proposal: one uncertainty representation and one set of propagation rules for every engine

- **Date:** 2026-11-30 · **Session:** wp1 (supervisor) · **Design doc:** export read in full; it carries no revision number, the Step 0 report says revision 63
- **Evidence tags:** [source] opened this session (citation given), [computed] (derived here; numbers from a throwaway numpy script, not committed), [measured], [reasoned], [unverified] (recall; listed for the Prior-art session in section 11)

## 1. Status

Proposal. Owner decision pending. Nothing here is adopted, and nothing here changes a contract, a gate or the build plan. This proposal adds nothing to Gate 1, which stands as the owner refined it in D04. [source: `architecture/decisions/D04-gate1-refinements.md`] The Formal architecture workstream owns the contract text; this file is input to it. Phase 1 scope only.

## 2. Problem and the finding it comes from

- The doc requires that "Every value crossing the waist carries an error bound, even when the bound is zero", and open decision 12 makes the bound mandatory in the exchange format. [source: doc, The contract layer; Open decisions 12] It defines no kind of bound, no rule for combining bounds, and no granularity. [source: audit B5; confirmed by reading the doc in full]
- The doc's verifier for a linear solve is a residual. [source: doc, Adaptive execution → Check cheaply; build plan WP2] A residual bounds backward error; the requirement the program states is accuracy, which the doc defines as distance from the exact result, that is forward error. [source: doc, Adaptive execution, Chisel definitions; audit B4]
- The trit5 control codes UNCERTAIN, POISON and NOT_READY say something about a value's bound, yet are defined separately from the exchange format. [source: doc, Data encoding; audit G3]
- The measurement log already requires an `uncertainty` object on every record, with kinds `exact`, `interval.abs`, `stddev` and an open "…". [source: evidence/measurement-log/README.md] All five existing records use `exact`. [source: evidence/measurement-log/lead.jsonl]
- One refinement and one clarification of the audit, found while checking the math:
  - Audit B4 writes forward error ≤ κ·η with η = ‖r‖/(‖A‖‖x̂‖+‖b‖). The audit says "to first order", which is right only when x̂ is already close to x. With that η the rigorous statement is ‖x−x̂‖ ≤ κ·η·(‖x‖+‖x̂‖), a relative error of κη·(1 + ‖x̂‖/‖x‖): about 2κη when ‖x̂‖ ≈ ‖x‖, and without limit when x̂ is far off, which is the case a verifier exists to catch. Proof: x−x̂ = A⁻¹r, ‖r‖ = η(‖A‖‖x̂‖+‖b‖), ‖b‖ ≤ ‖A‖‖x‖. A random search over 200,000 2×2 systems (2-norm and ∞-norm) never violated the rigorous form and found relative error up to several hundred times κη. [computed]
  - Audit E quotes phase 05's ECE as 0.025. The phase 05 README gives 0.025 in its headline table and 0.0025 on a separate 1,536-workflow holdout; its eval report says 15 equal-width bins and that calibration "describes probability accuracy on this fixture distribution". [source: raw.githubusercontent.com/alesha-pro/llm.asm/main/05-ebpf-jev/README.md and ml/out/eval_report.md, fetched this session]

## 3. Proposal

### 3.1 Bound kinds (closed set, v1)

A bound is a statement about the true value x given the reported value x̂. The set is closed: a new kind is a contract change. `kind` and its parameters are must-understand. [source: audit C10 for the rule]

| Kind | Parameters | Claim | Log form |
|---|---|---|---|
| `exact` | none | x = x̂ | `{"kind":"exact"}` (as today) |
| `interval.abs` | `lo`, `hi` | lo ≤ x ≤ hi, always | `{"kind":"interval.abs","lo":..,"hi":..}` (as today) |
| `interval.rel` | `r` ≥ 0 | \|x − x̂\| ≤ r·\|x̂\|, always. Relative to the *reported* value, so a consumer can check it without knowing x | new |
| `prob` | `eps`, `delta`, `dist` | P(\|x − x̂\| ≤ eps) ≥ 1 − delta. `dist` names the distribution assumption the claim needs; `none` means distribution-free | new |
| `stddev` | `value`, `n`, optional `of`, `dist` | Sample standard deviation `value` over `n` observations. `of` is `sample` (default: spread of one observation) or `mean` (standard error). A summary, not a guarantee | `{"kind":"stddev","value":..,"n":..}` (as today; new fields optional) |
| `unknown` | optional reason code | A value exists; nothing is claimed about its error | new |
| `invalid` | optional reason code | The value is known bad and must not be consumed | new |
| `absent` | optional reason code | No value has been produced or fetched yet | new |

Non-numeric values (a routed action, a token) use only `exact`, `prob` with `eps = 0` ("equals the reference value with probability ≥ 1 − delta"), `unknown`, `invalid`, `absent`. [reasoned]

Common fields on every bound. All are optional on the wire so that today's log records stay valid; a missing `derivation` reads as `claimed`, a missing `src` as `ANY`, a missing `granularity` as `value` for a scalar and `tensor` otherwise. [reasoned]

- `derivation` ∈ {`certified`, `measured`, `modelled`, `claimed`}. [source: audit B5, B6] A composed bound takes the weakest derivation among its inputs and the rule used. Proposed order, strongest first: certified, measured, modelled, claimed. [reasoned; open question Q4]
- `granularity` ∈ {`value`, `block(k)`, `tensor`} and `norm` ∈ {`abs`, `max`, `l1`, `l2`, `fro`} (3.4).
- `src`: a set of noise-source identifiers (engine instance, bank, seed, calibration epoch, and any shared environment such as a supply or temperature domain), taken from the value's provenance. The result of an operation carries the union of its inputs' sets. A set over a size cap is replaced by `ANY`, which intersects every set (3.3).
- `evidence`: for `measured` bounds, the measurement-log id that backs it.

### 3.2 Strength order and mixing

Claim strength is a partial order: `exact` > `interval.*` > {`prob`, `stddev`} > `unknown`. `prob` and `stddev` are incomparable. `invalid` and `absent` are states, not bounds, and absorb: any strict operation with an `invalid` input yields `invalid`; otherwise with an `absent` input yields `absent`. A non-strict operation (select) propagates only the operand it uses. [reasoned]

Weakening conversions, always allowed, each sound:

| From → to | Rule |
|---|---|
| `exact` → `interval.abs` | [x̂, x̂] |
| `interval.rel` → `interval.abs` | [x̂ − r\|x̂\|, x̂ + r\|x̂\|] |
| `interval.abs` → `interval.rel` | r = max(hi − x̂, x̂ − lo)/\|x̂\|; needs x̂ ≠ 0, else stay absolute |
| `interval.*` → `prob` | eps = max(hi − x̂, x̂ − lo), delta = 0, dist = none |
| `interval.abs` → `stddev` | value = (hi − lo)/2, `n` null. Sound because Var(X) ≤ E[(X − mid)²] ≤ ((hi − lo)/2)² [computed] |
| anything → `unknown` | drop the claim |

Rules:

- **U-1 One bound per value.** A value that arrives with no bound, or with a kind or version the reader does not understand, is read as `unknown`, never as `exact`.
- **U-2 Mixing degrades.** To combine two kinds, weaken both to their greatest common weaker kind, then compose. `prob` with `stddev` has no sound common kind without an assumption, so the result is `unknown`.
- **U-3 No silent strengthening.** No composition produces a kind or derivation stronger than its weakest input. Two things may strengthen a bound, both explicit and recorded: a verifier record (3.5), and a named assumption (for example `dist: normal` to turn `stddev` into `prob`), which sets derivation to at most `modelled`.
- **U-4 Outward rounding.** Computed bound parameters round away from the claim: `lo` down, `hi`, `r`, `eps`, `delta` up.
- **U-5 Conversion counts.** A change of representation (quantize, pack, ADC) is an operation with its own error term; `exact` survives only a lossless conversion.

### 3.3 Composition table per operation class

Notation: X = [a, b], Y = [c, d]; relative errors r₁, r₂ on x̂, ŷ; standard deviations σ₁, σ₂.

| Class | `interval.abs` | `interval.rel` | `prob` (any dependence) | `stddev` |
|---|---|---|---|---|
| add / subtract | [a+c, b+d] / [a−d, b−c] | (r₁\|x̂\| + r₂\|ŷ\|)/\|x̂ ± ŷ\|; if the denominator is 0, go absolute | eps₁+eps₂, delta₁+delta₂ (union bound) | see below |
| multiply | [min, max] of {ac, ad, bc, bd} | r₁ + r₂ + r₁r₂ (exact) | eps = \|x̂\|eps₂ + \|ŷ\|eps₁ + eps₁eps₂, delta₁+delta₂ | first order, see below |
| divide | if 0 ∈ Y: `unknown`; else X · [1/d, 1/c] | (r₁ + r₂)/(1 − r₂), needs r₂ < 1 | if eps₂ ≥ \|ŷ\|: `unknown`; else eps = (\|x̂\|eps₂ + \|ŷ\|eps₁)/(\|ŷ\|(\|ŷ\| − eps₂)), delta₁+delta₂ | first order |
| monotone f | [f(a), f(b)] or reversed | via absolute | eps mapped through f's Lipschitz bound on the interval | \|f′(x̂)\|·σ, derivation ≤ `modelled` |
| linear map y = Mx (M exact) | row-wise interval sums | via absolute | eps·‖M‖ in the matching norm, same delta | below, with the row's coefficients |
| sum-reduce over n items | n-fold add | n-fold add | sum of eps, sum of delta; `unknown` once delta ≥ 1 | below |
| linear solve | from the verifier only (3.5) | from the verifier only | from the verifier only | from the verifier only |

All formulas above were checked by hand or brute force this session. [computed] The interval and union-bound rules hold under any dependence between the inputs. [reasoned] Interval rules are sound but loose when a variable occurs more than once: x − x with x ∈ [1.9, 2.1] gives [−0.2, 0.2], not 0 (the dependency problem). [computed; audit B5 names it]

**`stddev` rule.** For f(x₁..x_k) with coefficients cᵢ = ∂f/∂xᵢ: σ_f² = Σ cᵢ²σᵢ² + 2Σ_{i<j} ρᵢⱼcᵢcⱼσᵢσⱼ. Exact for linear f; first order (derivation ≤ `modelled`) otherwise. [reasoned] The correlations ρ are usually not known, so:

- **Independent rule** σ_f = √(Σ cᵢ²σᵢ²): allowed only when the inputs' `src` sets are pairwise disjoint and none is `ANY`. Disjoint `src` is evidence of independence, not proof (an unlisted common cause still correlates), so a result of this rule has derivation at most `modelled`.
- **Default (worst-case) rule** σ_f = Σ \|cᵢ\|σᵢ: used otherwise. It is the maximum of the formula over all ρ ∈ [−1, 1] (Minkowski's inequality). [reasoned]
- `n` of the result is the minimum input `n`. [reasoned; a finer rule (effective degrees of freedom) is left to Formal]

### 3.4 Granularity

- `value`: one bound per scalar. `block(k)`: one bound per k elements. `tensor`: one bound for the whole object. Default for anything larger than a scalar is `tensor`; finer granularity is used only where a measurement shows it pays, since per-element bounds multiply metadata. [reasoned; audit B5]
- A `max`-norm bound of eps on a block is the claim that every element is within eps. An `l2` bound of eps implies each element is within eps; an element-wise eps over m elements implies an `l2` bound of eps·√m (0.01 over 4,096 elements gives 0.64). [computed]
- Coarsening (several bounds merged into one that covers all) is always allowed. Refining is allowed only through the implications above.
- In a trit5 stream the finest in-band granularity is one byte, five trits, because a control code sits only on a 5-trit boundary. [source: implementation/trit5/include/trit5.h]

### 3.5 Verifiers: forward versus backward error

A verifier record is the only way a bound gets stronger. It names the method, the precision the check ran in, and what it bounds.

For a linear solve Ax = b with computed x̂ and residual r = b − Ax̂:

- The verifier always reports backward error η = ‖r‖/(‖A‖‖x̂‖ + ‖b‖), with the norm named.
- The residual's own rounding error is added to ‖r‖ before use, or the residual is computed in higher precision than the solve. [source: audit B4] Verifier precision is a field.
- A forward bound is reported as ‖x − x̂‖ ≤ ‖A⁻¹‖·‖r‖ (exact identity x − x̂ = A⁻¹r). [computed] Its derivation depends on where ‖A⁻¹‖ comes from:
  - `certified` only with a rigorous *upper* bound on ‖A⁻¹‖, for example ‖A⁻¹‖ ≤ ‖R‖/(1 − ‖I − RA‖) for an approximate inverse R with ‖I − RA‖ < 1 (Neumann series), with ‖I − RA‖ itself rounded up (U-4). [reasoned] Forming R is of the order of the solve's own cost [reasoned; to be measured], which runs into the doc's rule that a verifier "costs less than the computation"; so `certified` forward bounds are expected to be the exception, used where the requirement demands them.
  - `modelled` with a condition *estimate*. The usual cheap estimators return a lower bound on ‖A⁻¹‖, so the product can understate the error. [unverified: Hager–Higham estimator properties]
  - With no ‖A⁻¹‖ information the forward bound is `unknown`; a small residual alone does not upgrade it.
- **Rule:** a requirement stated as accuracy is met only by a forward bound. A requirement stated as backward error is met by η. Which one a requirement means is a field of the requirement contract (Formal's call).

### 3.6 Learned uncertainty (calibration)

A model's uncertainty output is `claimed` until calibration evidence exists; then it is `measured`, and only for the distribution it was measured on.

- Calibration is measured on data the model's training never saw, and logged: ECE with the number of bins, the binning scheme, the sample count per bin and a confidence interval. ECE = Σ_b (n_b/N)·\|acc_b − conf_b\|. [unverified: standard definition]
- ECE is an average, so it does not bound any one decision. The `delta` put into a `prob` bound comes from the decision's own confidence bin: delta_b = (1 − acc_b) + t_b, with t_b = √(ln(1/α)/(2n_b)) a one-sided Hoeffding margin at confidence 1 − α. [unverified: Hoeffding's inequality, standard] The margin holds per bin; for all B bins at once use α/B. A bin with fewer samples than a minimum set in the calibration record yields `unknown`.
- A promotion gate on ECE (audit E) and the per-bin table are separate things: the first decides whether a model generation may load, the second gives each decision its bound.
- Out-of-distribution input voids the bound. Detecting that is not solved here (section 8).

### 3.7 trit5 control codes as the compact wire form

A trit5 stream is opened by an exchange-format record that declares a **stream profile** P. The stream itself has no framing, so the profile lives in the enclosing record. [source: trit5.h, "no in-band length or framing"] Profile fields: `stream_id`; `slot` (how many data bytes make one value); `kind_floor` (the weakest kind a data slot may have); the limits for that kind (`eps_max`, `r_max`, `delta_max`, `stddev_max`, whichever apply); `derivation_floor`; `src`; `epoch` (calibration epoch).

A bound b **meets** P when, after weakening b to `kind_floor` by the table in 3.2, its parameters are within P's limits and its derivation is at least `derivation_floor`. The sender emits data only for a slot whose bound meets P; the receiver assigns every data slot the bound (`kind_floor`, P's limits, `derivation_floor`, `src`). A control code replaces the whole slot. [reasoned]

| Byte | Decoded bound | Doc meaning kept |
|---|---|---|
| 0–242 | five trits, each with the stream profile's bound | data |
| 243 UNCERTAIN | `unknown`: the slot's bound does not meet the profile, so the value is withheld | "Tier 1 cannot decide; escalate" |
| 244 POISON | `invalid` | "This slot's value is known bad" |
| 245 NOT_READY | `absent` | "Value not produced or fetched yet" |
| 246 BIAS_DRIFT | not a bound kind: an event that ends a calibration epoch. Bounds whose `src` names the drifted bank and whose derivation is `measured` or `modelled` are read as `unknown` from this point until a new profile is declared | "A bank's thresholds have drifted; retune requested" |

[source: doc, Control codes table; audit G3 for 243–245; the 246 reading is this proposal's, reasoned] The mapping is lossy in one direction: 243 says the profile was not met, not what the bound was. The full bound travels in the decision record (section 4). Two departures from the doc, both for the owner (Q5): the doc defines 243 only as a Tier 1 escalation to Tier 2, and this reading extends it to any slot of any stream; and audit G3 calls 246 telemetry, while this reading gives it an effect on bounds. WP1 builds nothing for 246; the repo's trit5 library still has it unassigned. [source: doc, Control codes table; implementation/trit5/include/trit5.h, `RESERVED_246`]

Slot state machine: `absent` → present with a bound → (verifier) present with a stronger bound, or (detector) `invalid` → (re-request) `absent`. Nothing leaves `invalid` except by being produced again.

### 3.8 Worked examples

1. **Intervals.** X = [1.9, 2.1], Y = [−3.05, −2.95]: X + Y = [−1.15, −0.85]; X·Y = [−6.405, −5.605]. [computed]
2. **Relative.** r₁ = 0.01, r₂ = 0.02: product 0.0302; quotient 0.03061 (brute force over the box gives 0.030612). Sum of x̂ = 1.000 and ŷ = −0.990: relative bound 2.98, that is 298% of the result. Cancellation destroys a relative bound; the absolute bound (0.0298) is the useful one. [computed]
3. **Probabilistic.** (eps, delta) = (ε₁, 0.01) and (ε₂, 0.02) added: (ε₁ + ε₂, 0.03), no independence needed. A chain of 200 values each with delta 0.005 reaches delta = 1: `unknown`. [computed]
4. **Where naive composition is wrong: correlated inputs.** An emulated analog bank adds noise with σ = 1 to each of n = 100 readings, of which a common-mode part (drift shared by the bank) gives pairwise correlation ρ = 0.1. The independent rule says the mean has σ = 1/√100 = 0.100. The true value is √((1 + 99·0.1)/100) = 0.330 (Monte Carlo over 200,000 trials: 0.330). The naive bound is too small by 3.3 times, in the unsafe direction, and averaging more readings does not help: the floor is √ρ = 0.316. The default rule gives 1.0, loose but sound. Under 3.3 the independent rule was never permitted here, because all 100 readings carry the same bank in `src`. Two-input version: s = x + y with ρ = +1 has σ = 2, the naive rule says 1.414; d = x − y with ρ = +1 has σ = 0, the naive rule says 1.414. Naive is wrong in both directions. [computed]
5. **Residual is not accuracy.** A = [[1, 1], [1, 1.0001]], b = [2, 2.0001], true x = [1, 1]. Candidate x̂ = [2, 0] has r = [0, 0.0001], η = 1.7·10⁻⁵ (∞-norm). Its forward error is 1.0, 100% of x. κ∞ = 4.0·10⁴. The rule in 3.5 gives ‖A⁻¹‖‖r‖ = 2.0001 ≥ 1.0: sound. A verifier that accepts on η alone would pass a wrong answer. [computed]
6. **ECE hides a bin.** Five bins with (confidence, accuracy, count) = (0.55, 0.60, 100), (0.65, 0.60, 100), (0.75, 0.80, 200), (0.85, 0.80, 600), (0.95, 0.93, 4000) give ECE = 0.026. The top bin, which holds 80% of decisions, errs 7% of the time while claiming 5%. With the Hoeffding margin at α = 0.05 (0.019 for n = 4000) its `delta` is 0.089, not 0.05. [computed]

## 4. What work package 1 builds, and what it does not

**Switch:** `SQ0_UNCERT`, a boot parameter of the supervisor.

| Value | Behaviour |
|---|---|
| `doc` (default) | The doc's behaviour: Tier 1 is phase 04's fast-path rules and emits 243 when it escalates (under D10, for a fault that reproduces after rollback and a re-run). The decision record carries no bound. [source: doc, build plan WP1] |
| `shadow` | As `doc`, and each Tier 1 decision also computes the bound and logs it. Any case where the bound-derived code differs from the emitted one is logged |
| `bound` | Each Tier 1 decision record carries a bound, and the code on the wire is derived from it by 3.7: `unknown`, or `prob` with delta above the profile's `delta_max`, emits 243; `invalid` emits 244; `absent` emits 245 |

Prototype bound in the Tier 1 decision record: a TLV (the doc requires every message to carry "its type, version and length") with `kind` u8, `derivation` u8, `granularity` u8, `norm` u8, `delta_q16` u16 (delta = n/65536, rounded up; a delta that would round above 65535/65536 is recorded as kind `unknown`), `evidence` u32 (index into a boot-time table of measurement-log ids; 0 = none), `src` u32 bitmap. `eps` is omitted because a routed action is non-numeric (eps = 0). Fixed size, fixed point, no allocation on the fault path. The Tier 1 output stream's profile is `kind_floor = prob`, `delta_max` set by the owner, and `bound` mode applies "meets P" from 3.7.

- **Rules Tier 1 (what WP1 builds):** a matching rule gives `exact` with derivation `certified`, meaning only "this is the action the rule table prescribes", not "this action is correct". No matching rule gives `unknown`, hence 243. So `doc` and `bound` must emit identical codes for the rules; that equivalence is test T1. [reasoned]
- **Model Tier 1 (later; interface only in WP1):** the head's output indexes a precomputed table of delta_b (3.6). Phase 05 already ends in a 256-byte calibrated sigmoid lookup table, so the shape fits. [source: phase 05 README, architecture diagram]
- **Prototype shortcuts, not architecture:** the bitmap `src` with 32 sources, the Q0.16 delta, a boot parameter as the switch, and anything timed under QEMU TCG. None of these belongs in the contract.

Out of WP1 scope:

| Item | Owner |
|---|---|
| Contract text: kinds, composition table with proofs or primary citations, requirement-contract field for forward vs backward | formal (`architecture/spec`, `architecture/contracts`) |
| Measurement-log schema v1 accepting the new kinds, validator, coverage harness, correlated-noise injector, linear-solve verifier | exp-framework |
| Bound propagation in the emulators, coordinator and first hybrid | ref-impl (`implementation/eca`) |
| Who may add a kind or change a composition rule; calibration as a promotion gate | recursive-evolution (governance) |

## 5. How it would be tested, and what would falsify it

| # | Test | Falsified if |
|---|---|---|
| T1 | Switch equivalence on the ported fault suite, rules Tier 1 | `doc` and `bound` emit different codes for any fault |
| T2 | Coverage: for each kind, compare claimed bounds with ground truth from the digital reference on held-out workloads | any violation of an `interval` bound with derivation `certified`; a `prob` violation rate above delta by a one-sided binomial test at a significance level fixed before the run |
| T3 | Correlated injector (example 4): emulated analog engine with common-mode noise | the default rule is violated, or the independent rule is ever selected for inputs sharing a source |
| T4 | Linear solve over κ = 10¹..10⁸ (audit B4's sweep) | a reported forward bound is below the true forward error in any `certified` case; `modelled` cases report their miss rate |
| T5 | Bound half-life: operations until a chain's bound becomes `unknown` or useless, per workload | typical chains degrade within a few operations, so the bounds carry no information and the framework is dead weight |
| T6 | Overhead on the Tier 1 path and per record | the cost pushes Tier 1 past the doc's "under 10 µs" target on real hardware, or is large enough that implementers bypass it. Phase 1 has no hardware: only bytes and instruction counts relative to `doc` can be measured now, so this test cannot pass or fail the target before Phase 2 |
| T7 | Round trip: bound → trit5 code → decoded bound | the decoded bound is ever stronger than the original |

## 6. Costs and risks

To be measured, none estimated here: bytes per bound and per decision record; time added per Tier 1 decision under `shadow` and `bound`; metadata ratio at each granularity; interval arithmetic slowdown in the emulators; `src`-set size and how often it saturates to `ANY`.

- **Hardest objection.** Sound composition may be useless in practice. Worst-case rules widen at every step, and the first solve, iteration or cancellation sends a bound to `unknown` or to something too loose to act on. If that is the common case (T5), all the real assurance comes from end-of-computation verifiers and the digital reference, and per-value propagation is metadata that costs and tells nobody anything; the doc's single unspecified "error bound" plus good verifiers would then do as well. The second half of the objection: the only escape from worst-case looseness is the independent rule, and that rests on `src`, which is a claim about mechanism that no test can prove complete. This proposal has no answer beyond measuring T5 and T3 before adoption.
- **Bypass risk.** The doc's own warning: an abstraction that costs too much on fast paths gets routed around. [source: doc, The contract layer] T6 is the check.
- **Looseness.** Worst-case rules are sound and can be very loose (example 4: 1.0 against a true 0.33). If engines respond by declaring independence they cannot back, the framework fails quietly. `src` comes from provenance the engine does not author; that is the defence, and it is only as good as provenance.
- **False comfort.** A bound with derivation `claimed` looks like a bound. Consumers must read derivation; U-3 keeps it from being laundered through composition.
- **Closed set.** Eight kinds may prove too few (correlated-noise models, affine forms). The set is closed on purpose so every consumer can handle every kind; growth goes through the contract lifecycle.
- **TCG timing.** Overhead numbers taken under QEMU TCG are prototype numbers and say little about hardware. [reasoned; the Step 0 report, Environment, records that this session's QEMU is TCG only]

## 7. Interaction with the other wp1 proposals

- **Authorization framework.** A bound from a proposer is a claim. It may make a decision more conservative (escalate, deny) and never permits anything, matching that proposal's I-3 and I-5. Its `ABSENT < UNKNOWN < PRESENT` lattice and U-1 here share one direction: unknown is unsafe. [source: authorization proposal 3.2, 3.4]
- **ISA-independent repair language.** A repair proposal is a non-numeric value; its bound is `prob` with `eps = 0`, or `unknown`. No ISA term enters the bound.
- **Silent-corruption detection.** Every bound here assumes the mechanism ran without a fault. Detection covers that assumption: a detector marks values `invalid` (244), and its coverage is itself a `prob` bound that needs measuring.
- **Uncertainty framework.** This file.
- **Transactional framework.** A value's bound is part of its state: it is checkpointed, rolled back and committed with it. `absent` is the state of an output inside an open transaction. Only verified intermediates should survive a re-plan. [source: audit B8]
- **Test/production parity.** Composition code, thresholds and the calibration table must be the same artefacts in test and in production, and calibration must be measured through the production path. The switch itself is a parity hazard: evidence gathered under `shadow` is not evidence about `bound` until T1 passes.
- **A10 divide-by-zero wording.** Consistent: a divisor interval containing 0 gives `unknown` (3.3), which is how an architecturally defined, non-trapping result becomes visible to a consumer instead of being consumed unchecked. [source: audit A10 for the non-trapping behaviour]

## 8. Limits it runs into (candidate limits-register entries)

| Entry | Category | What it rules out | What it rests on, and what stays open |
|---|---|---|---|
| Dependency problem | Mathematical result | Tight guaranteed bounds from composing per-value intervals when a variable recurs | Composition forgets correlation. Sidestepped by carrying correlation (affine forms [unverified]) or by verifying at the end |
| Independence is not visible in marginals | Mathematical result | Deciding from two bounds alone whether the independent rule applies | Marginals do not determine the joint distribution. Sidestepped by provenance (`src`), which is a claim about mechanism |
| Calibration is distribution-bound | Mathematical result (statistical) | Certifying a learned `delta` on inputs unlike the calibration data, such as a new fault class | Exchangeability of calibration and deployment data. Open: detecting distribution shift cheaply |
| Condition estimates are not upper bounds | Mathematical result [unverified for the specific estimators] | A certified forward bound from a residual plus a cheap estimate | Refines audit L4. Sidestepped by verified upper bounds at about the cost of the solve |
| Bound metadata overhead | Engineering constraint (current) | Per-element bounds on large tensors, and rich bounds on the fastest path | Current record formats; to be measured (T6) |

## 9. Doc edits proposed (apply only if the owner adopts)

Audit J items 8 and 9 cover the same places; these replace them where they overlap.

1. The contract layer. Current: "**Uncertainty everywhere.** Every value crossing the waist carries an error bound, even when the bound is zero." Replacement: "**Uncertainty everywhere.** Every value crossing the waist carries a bound of a defined kind (exact, interval, probabilistic, statistical, unknown, invalid or absent) with its derivation and granularity. Bounds combine by published rules; mixing kinds yields the weaker kind, never a stronger one. A value with no bound is read as unknown."
2. Adaptive execution, Check cheaply. Current: "a residual for a linear solve". Replacement: "a residual, with a bound or estimate of the inverse's norm where accuracy is required, for a linear solve (a residual alone bounds backward error, not accuracy)".
3. Supervisor NPU, Tier 1. Current: "Its uncertainty head drives escalation: above a threshold it emits code 243." Replacement: "Its uncertainty head gives each decision a bound, calibrated on held-out data; a decision whose bound misses the owner's threshold is sent as code 243."
4. Data encoding, after the control-codes table. Add: "Codes 243, 244 and 245 are the compact wire form of the exchange format's unknown, invalid and absent bounds. Data bytes carry the bound declared when the stream was opened."
5. Open decision 12, starting position. Current: "Self-describing and versioned, with a mandatory uncertainty bound on every value". Replacement: "Self-describing and versioned, with a mandatory uncertainty bound on every value, from a closed set of kinds with published composition rules".

## 10. Open questions for the owner

| # | Question | Recommendation |
|---|---|---|
| Q1 | Adopt the closed set of eight kinds as the v1 starting point? | Yes, as input to Formal, which may rename or merge kinds while keeping the log's three existing forms readable |
| Q2 | Default to worst-case composition, with the independent rule only on disjoint `src`? | Yes. It is the only default that is not wrong for correlated analog noise (example 4) |
| Q3 | Should a requirement stated as "accuracy" mean forward error, as the doc's Chisel definition says? | Yes, and add an explicit backward-error option to the requirement contract for callers who want the cheap check |
| Q4 | Order of derivations: is `measured` stronger than `modelled`? | Yes provisionally; ask Formal to check it against cases where a model extrapolates and a measurement does not |
| Q5 | Extend 243 from "Tier 1 cannot decide" to "this slot's bound does not meet the stream profile" on any stream, and read 246 BIAS_DRIFT as "calibration epoch ended"? Both go beyond the doc's table | Yes for 243, since Tier 1's case is the special case; yes for 246 in the spec only, build nothing in WP1 |
| Q6 | Build `SQ0_UNCERT` in WP1 with `doc` as default? | Yes; start with `shadow` runs to get overhead numbers before any `bound` run |
| Q7 | Refine audit B4 (the factor 1 + ‖x̂‖/‖x‖) and clarify audit E (ECE 0.025 and 0.0025 are two different evaluation sets)? | Yes, as proposals to the lead session, which owns the audit |
| Q8 | The doc says every value "carries an error bound". Under this proposal `unknown` satisfies that rule while claiming nothing. Accept? | Yes: an honest `unknown` is better than a forced number, provided a requirement contract can refuse `unknown` and `claimed` inputs. This is a departure from the doc's wording and is the owner's call |

## 11. Prior art to verify (for the Prior-art session)

All [unverified], from recall: interval arithmetic and its standard (Moore; IEEE 1788); affine arithmetic and Taylor models as answers to the dependency problem; the GUM (JCGM 100) law of propagation of uncertainty with its correlation term, and Welch–Satterthwaite effective degrees of freedom; the Rigal–Gaches backward-error formula and Higham's forward bound 2κη/(1 − κη) (Accuracy and Stability of Numerical Algorithms, ch. 7); Hager–Higham condition estimation returning a lower bound; ECE (Naeini et al. 2015; Guo et al. 2017) and its binning bias; Hoeffding and Clopper–Pearson intervals; Popoviciu's variance inequality; Uncertain\<T\> (audit F7); Rely and Chisel reliability definitions beyond the one sentence the doc quotes.
