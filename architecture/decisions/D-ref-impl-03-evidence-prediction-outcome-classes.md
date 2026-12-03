# D-ref-impl-03: Cost evidence, predictions and unknowns are kept apart; cost comparisons separate outcomes and charge failed attempts

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** ref-impl
- **Background:**
  - **The cost model never applied.** The first hybrid's evidence-based cost model never extrapolates, and the problem generator pins κ to its target, so every evidence cell covers a single κ. A request at κ = 100·(1 + 10⁻⁷) therefore got "no evidence" (independent verifier of review finding H-F2). In practice, the model applied to no new problem.
  - **The cost table hid failures.** It took medians over all runs of a cell, converged or not. Analog-only refinement at σ_prog = 0.005, κ = 10⁴ (0 of 7 converged) showed a *lower* energy PROXY (1.82e-5 J) than at σ_prog = 0 (7 of 7, 2.32e-5 J).

## Decision

1. **Three kinds of cost statement.** The cost model distinguishes:
   - *measured evidence*: an observation under matching conditions;
   - *modelled predictions*: an interpolation or extrapolation from evidence, with explicit uncertainty;
   - *unknown conditions*: no justified basis.

   Justified interpolation and extrapolation are permitted, but a prediction is never treated or reported as measured evidence.
2. **Outcomes are separated.** Cost comparisons keep successful, unsuccessful and inconclusive outcomes apart.
3. **End-to-end economics include failed attempts.** An engine that uses less energy because it fails to complete the computation must not look more efficient than one that succeeds.

## Owner's words

"Revise the cost-model approach to distinguish measured evidence, modelled predictions and unknown conditions. Permit justified interpolation and extrapolation with explicit uncertainty, without treating predictions as measured evidence."

"Separate successful, unsuccessful and inconclusive outcomes in cost comparisons. Include the cost of failed attempts in end-to-end execution economics. An engine that consumes less energy because it fails to complete the computation must not appear more efficient than one that succeeds."

## Consequences

- **ref-impl: `eca/costmodel.py`.**
  - A recommendation carries its basis: `measured`, `predicted` with the model, its inputs, its uncertainty and how far it reaches beyond the evidence, or `unknown`.
  - A prediction's uncertainty must widen with distance from the evidence, and its justification is stated (for example, monotonicity of iterations in κ, or a contraction model such as RI-L01 and RI-L02).
  - The policy may act on a prediction. The outcome records that it did, and the measured result of acting on it becomes new evidence.
  - Replaces the "never extrapolates" rule of the first milestone.
- **ref-impl: analysis** (`experiments/hybrid/analyze.py`, `amortize.py`, `log_results.py`, coordinated-sweep analysis).
  - Every cost row carries its outcome class (converged, failed, inconclusive) with counts.
  - Medians are taken within a class, never across classes.
  - The end-to-end cost of a strategy is the cost of every attempt it made plus whatever completes the job after a failure (for example, the reserved fallback): the expected cost per *completed* result.
- **ref-impl: measurement log.** Records keep outcome classes apart. A modelled value is never logged as a measurement.
- **This is the same discipline as D-ref-impl-01 and D-ref-impl-02:** a claim states its basis and conditions, and evidence, inference and absence of evidence are reported as different things.
