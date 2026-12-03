# Limits-register proposals from ref-impl (first milestone)

- **Date:** 2026-12-02 · **Session:** ref-impl (workstream 3, reference implementation) · **Branch:** `ws/ref-impl`
- **Status:** proposals only. Nothing here is in the register. Formal curates the register; the owner adopts.
- **Evidence tags:** [source] a text opened and cited; [computed]; [measured] (with a measurement-log id where one exists); [reasoned] an argument and nothing more; [unverified] recall or an unchecked citation.
- **Rules followed** (as in `2026-11-30-wp1-limits.md` §2): a mathematical category only with a checkable statement and a proof or verified citation; otherwise "claimed …; proof owed". Nothing true only of this vehicle (Python, NumPy, OpenBLAS, emulated engines) is proposed. Owner decision D-ref-impl-02 and its amendment: analog results are **findings under the tested configurations**, not limits of analog computation, so none of them is proposed here (see §3).

## 1. Summary

| Id | Title | Category proposed | Evidence | Owed |
|---|---|---|---|---|
| RI-L01 | Refinement with an inexact correction solver needs contraction | claimed mathematical result; citation to verify | [reasoned], [unverified] citation; consistent with [measured] sweep | citation check: prior-art; statement: Formal |
| RI-L02 | A seed saves refinement work only if it beats the first correction | claimed mathematical result under a stated contraction model; proof sketch below | [reasoned]; consistent with [measured] sweep | proof check: Formal |
| RI-L03 | Residual precision floors the certifiable backward error | claimed mathematical result; citation to verify | [reasoned], [unverified] citation; illustrated [measured] | citation check: prior-art |
| RI-L04 | A result's determinism is capped by its decision path | mathematical result (elementary; proof below) | [reasoned]; pinned by a test | none |
| RI-L05 | Independence is relative to a fault model; no finite evidence covers an open fault model | Open question | [reasoned]; owner decision D-ref-impl-01 | statement: Formal |

## 2. Entries

### RI-L01. Refinement with an inexact correction solver needs contraction

**Statement.** Iterative refinement x_{k+1} = x_k + d_k, where d_k approximately solves A d = r_k = b − A x_k with relative error φ_k (‖d_k − A⁻¹r_k‖ ≤ φ_k ‖A⁻¹r_k‖), reduces the forward error geometrically only while φ_k < 1 (more precisely, while φ_k plus the residual's own rounding contribution stays below 1). For LU-based correction in a precision with unit roundoff u_f, φ ≈ c·n·κ(A)·u_f, so convergence is expected only for κ(A)·u_f ≲ 1. GMRES-based correction preconditioned by the same factors extends the range (the literature states κ up to about u_f⁻² under its assumptions). [reasoned; citation [unverified]: Carson and Higham, SIAM J. Sci. Comput. 40(2), 2018, "Accelerating the solution of linear systems by iterative refinement in three precisions"; Higham, *Accuracy and Stability of Numerical Algorithms*, 2nd ed., ch. 12]

**Why a limit.** It bounds which engines can usefully serve as correction solvers for a given κ, whatever the engine's physics: an engine whose correction error φ does not fall below 1 for the problem cannot drive refinement, however cheap. It is the configuration-independent reason behind every per-engine convergence range the sweep measures.

**Consistent observations [measured, n = 128, 7 problems per κ; report `evidence/reports/2026-12-02-ref-impl-1.md` §measurements].** fp16 LU refinement converged up to κ ≈ 10³ (u_f = 2⁻¹¹, κu_f ≈ 0.5); fp32 to every κ tested. The analog correction solver's φ is set by its noise (about σ_prog and the converter resolution), so its convergence range moves with the configuration, as RI-L01 predicts.

### RI-L02. A seed saves refinement work only if it beats the first correction

**Statement (under a geometric contraction model).** Suppose each correction multiplies the forward error by at most φ < 1, and the unseeded method's first step (solve from x = 0) yields error about φ. Starting instead from a seed x₀ with relative error e₀ reaches error φ·e₀ after one correction, so to reach a tolerance τ the seeded run needs ⌈log(τ/e₀)/log φ⌉ corrections against ⌈log(τ/φ)/log φ⌉ + 1 solves unseeded. The seed therefore saves at least one correction only when e₀ ≤ φ, it saves about log_φ(e₀) − 1 corrections in general, and it always costs one extra residual (r₀ = b − A x₀ instead of r₀ = b) plus the seed's own computation. [reasoned; proof sketch here, model assumption stated]

**Why a limit.** It is the condition under which "engine X seeds engine Y" is worth composing, independent of X's physics: a seed is useful only when its accuracy beats what Y's first step already gives. A coordinator can test it from descriptors and measured φ before spending the seed's cost.

**Consistent observations [measured].** In the pre-registered sweep (8-bit DAC/ADC, analog solve output range R = 16 widened only on clipping), the analog seed saved at least one correction in 3 of 1,320 paired problems that converged both ways. Its error there was set mainly by the over-ranged output ADC and the converter resolution, not by the programming noise: an independent review measured seed forward error 0.216 at R = 16 against 0.0226 at R = 1 (σ = 0, κ = 10, no clipping), and indicative savings of 1–2 bf16 corrections at R = 1 (4 problems). Where the seed's error was worse than starting from zero (κ = 10⁸, σ = 0: seed forward error about 10⁴), seeded f32 refinement needed 14–25 corrections against 8–14 unseeded [measured, post-hoc sensitivity run]. Both are findings for these configurations, as RI-L02 predicts, not properties of analog seeds in general. A labelled follow-up with output-range fitting tests the condition directly.

**Owed.** The geometric model is an assumption; real contraction varies per step. Formal to check whether a model-free statement (monotone φ_k) holds.

### RI-L03. Residual precision floors the certifiable backward error

**Statement.** A residual r = b − A x̂ computed in precision u_r carries rounding error up to about γ_{n+1}(u_r)·(‖A‖‖x̂‖ + ‖b‖) componentwise-normwise. A verifier that bounds the backward error η = ‖r‖ / (‖A‖‖x̂‖ + ‖b‖) from a computed residual cannot certify η below about (n + 1)·u_r, whatever the solver. To certify η ≤ c·n·u (here c = 16, u = 2⁻⁵³), the residual must be computed in precision u_r ≤ u, or with error-free transformations. [reasoned; classical, citation [unverified]: Higham, *Accuracy and Stability*, §12.1]

**Why a limit.** It fixes who can verify whom: no low-precision or analog engine can certify a binary64-level backward error from its own residual. It is why the first hybrid computes residuals on an `ieee-rn` engine at u ≤ 2⁻⁵³ (audit B4) and why exp-framework's verifier uses directed-rounding bounds.

### RI-L04. A result's determinism is capped by its decision path

**Statement.** If the choice of which candidate is committed depends on a value v that cannot be replayed (determinism level `replayable` or `none`: v must be logged to reproduce it), then the committed outcome cannot be reproduced without v's log, even when the committed value itself came from a deterministic engine. So the reported determinism of an outcome is the minimum over every value on its decision path, not over the committed value's producer alone. [reasoned: the outcome is a function of the decision path's values; one of them is only reproducible from a log]

**Pinned:** `implementation/eca/tests/test_coordinator_e2e.py::test_log_required_engine_in_the_decision_path_makes_determinism_replayable` [computed].

**Why a limit.** "Log only what can't be replayed" (the coordinator's logging rule) must log every non-replayable value the decision read, not only the committed one; any engine examined and discarded still costs its log.

### RI-L05. Independence is relative to a fault model; open fault models cannot be covered

**Statement (open question).** Owner decision D-ref-impl-01 and its amendment: independence between a producer and a verifier holds only relative to a fault model F (the fault classes against which their failures must not be correlated). Evidence can establish low correlation under tested conditions for classes in F. It cannot establish independence against an unenumerated fault class. Is there a useful formal statement, for example that no finite test campaign bounds the correlation of an unenumerated common cause, and which classes (specification, assumption, authorship) can only be argued, never measured? [reasoned]

**Owed.** A statement by Formal; whether it is a mathematical result or an engineering constraint.

## 3. Considered and not proposed

- **Analog-only refinement (analog-ir) converged up to κ = 10⁴ at σ_prog = 0 and to κ = 10¹–10³ at σ_prog = 0.005–0.05; it was never the lowest-energy mix at one right-hand side.** Findings of this emulator under its tested configuration (n = 128, dense general and SPD matrices, 8-bit DAC/ADC, output range 16 widened only on clipping, the [unverified] energy PROXY). Analog-*seeded* digital refinement converged wherever its digital format did, up to κ = 10⁸ in f32. D-ref-impl-02 and its amendment classify these as findings, not limits; they are in the report and the measurement log.
- **The contract layer's per-boundary overhead** (handshake, encode/decode, bound propagation). Measured on a Python vehicle; vehicle costs are not limits (owner rule). The method's own cost (bytes per value, BA64 operations per bound) is reported in the report as a count, not as a limit.
- **FP64 as fallback.** It is this experiment's configuration (D-ref-impl-02 amendment 1), not an architectural constraint.
