# Uncertainty everywhere: does per-value certified propagation stay informative?

Formal truth audit (D-formal-41), target **uncertainty-viability**. Experiments written and run on 2026-12-02 in `ws/formal`, under this folder only. Nothing else in the repository was edited.

**What is audited.**
- `eca.spec.uncertainty` 1.0.0-draft.3. It is **unreleased**: its committed snapshots are labelled "unreviewed work in progress, not a release", and another agent edited its working tree while these runs were in progress.
- `eca.spec.adaptive` 1.0.0-draft.2, also **unreleased**.
- The rules are run through `reference.py`. A verbatim copy, pinned at commit `a3bd8dd`, sits in `pinned/reference.py` (sha256 `aef29a99421d10908a569c3a4919b8906e59a57aef92a2e610be84cd0207fdae`), with `adaptive_lib.py` pinned beside it (sha256 `ec4cae2e…`).
- The live `reference.py` changed twice during this work. HEAD moved from `a3bd8dd` to `54aaf52`, and the working tree was being rewritten (it was empty for a moment at 19:52 UTC). `check_pinned.py` shows that all 64 definitions used here are textually identical in the pinned copy, in HEAD and in the live file.
- Line numbers quoted below are at `a3bd8dd`, and they are the same at `54aaf52`. The working tree of `uncertainty.md` is 2 lines longer, and it keeps every passage quoted.

## The question

wp1's uncertainty proposal, §6 (`origin/ws/wp1:architecture/proposals/2026-11-30-wp1-uncertainty-framework.md`) `[source]`:

> **Hardest objection.** Sound composition may be useless in practice. Worst-case rules widen at every step, and the first solve, iteration or cancellation sends a bound to `unknown` or to something too loose to act on. If that is the common case (T5), all the real assurance comes from end-of-computation verifiers and the digital reference, and per-value propagation is metadata that costs and tells nobody anything.

Its test T5 reads: "Bound half-life: operations until a chain's bound becomes `unknown` or useless, per workload | typical chains degrade within a few operations, so the bounds carry no information and the framework is dead weight" `[source: same file, §5]`.

Formal did not run T5. `uncertainty.md` §10.5 (line 738) says "T1, T2, T4–T6 test wp1's build and the emulators, not this specification" `[source]`. T5 is a property of the composition rules, though. Every experiment below uses only the specification's rules, on simulated engines.

## Method (common to all experiments)

- **Inputs are exact program inputs** (bound `exact`), so the reference (Definition 1.2) is exact real arithmetic on them. It is computed with Python integers, Fractions or fraction-free Bareiss, and in two places with a ≥3000-bit rational, as noted.
- **Engines** are binary64, binary32, binary16, bfloat16, and bf16 storage with fp32 accumulation. Their arithmetic is correctly rounded: numpy in a format with at least 2p+2 bits, then rounded. It was checked bit for bit against `reference.engine_dot`, `engine_op` and `rn_format`, with 0 mismatches over 270 rows and 30 sequences (`python3 common.py`).
- **Bounds** use the spec's rules in BA64. `common.py` vectorizes them and matches `reference.py` bit for bit (0 mismatches, 200 random cases × 6 checks).
- **Granularity.** Unless stated otherwise, every intermediate value crosses the waist and carries an element-granularity `abs` bound.
- **Measures.**
  - *Relative bound*: ‖β‖∞/‖ŷ‖∞. A value ≥ 1 means the bound says nothing about the leading digit.
  - *Bound/true*: ‖β‖∞/‖e‖∞.
  - *Half-life*: the first operation, layer or step at which the bound reaches |value|.
- **Costs** are reported two ways:
  - method cost, in operations;
  - vehicle cost, as Python wall-clock in this container. Following the owner's rule (memory note `vehicle-costs-not-limits`), vehicle cost is never read as a limit.

## Results

### Headline

| Workload | Per-value certified propagation | True error | End-to-end verifier |
|---|---|---|---|
| Sums and dot products, binary64 and binary32, n ≤ 10⁶ | **Informative per operation.** Per-op relative bound at n = 10⁶: binary64 ≤ 7.8×10⁻¹⁰; binary32 0.03 (positive data) and 0.02–0.42 (cancelling data, seed range). Over the true error by ×10 to ×2.4×10⁵. The one-crossing `γ_n` bound is vacuous on cancelling binary32 data from n = 10⁵ | 10⁻⁴ to 10⁻¹⁷ | Exact integer sum, O(n), tight |
| Sums, binary16 and bfloat16 | Half-life about 4,100 (binary16) and about 500 (bf16) additions for positive data. At that point the computation itself has failed (true relative error 1.4 and 0.9), and the bound is ×2 to ×8.5 over it. Cancelling data: the bound reaches the running scale at 3,500–7,000 and 470–740 additions, about ×10² to ×10⁴ over the truth | 10⁻² to 10¹ | same |
| Deep linear network, L = 100 | **Uninformative after a predictable depth.** Half-life in layers for n = 16 / 64 / 256: binary64 27–31 / 18–19 / 13; binary32 12–13 / 7–8 / 5; binary16 5 / 3 / 1–2; bf16 2–3 / 1–2 / 1 (`unknown`); bf16 with fp32 accumulation 6–7 / 5 / 4. Over the truth by ×10⁴–10¹² at layer 10. Growth per layer = Perron root of \|W\| (3.2, 6.4, 12.8), while ‖W‖₂ = 1 (orthogonal) or about 2 (Gaussian), and the true error stays flat | binary64 ≤ 6×10⁻¹⁵, binary32 ≤ 7×10⁻⁶ at L = 100 | Exact recompute, O(L n²) big-integer operations |
| Iterative refinement, n = 50, κ = 10…10¹⁶ | **Uninformative after 1–3 steps.** Proved to at least double per step for every matrix; measured growth about κ per step. Vacuous at step 3 (κ = 10), 2 (κ = 10²), 1 (κ ≥ 10⁴) | falls to 10⁻¹⁶ to 10⁻¹² | Theorem 6.1 on the iterate: ×6 to ×3,000 over the true error, informative wherever refinement converges |
| Newton (reciprocal, inverse square root), multiply and add only | **Informative at convergence**: binary64 9.3×10⁻¹⁵ (×98), binary32 2.3×10⁻⁶ (×39), binary16 8.6×10⁻³ (×15). Grows with each extra step: ×2.00–2.06 in binary64 and binary32; ×2.6–4.2 in binary16, and ×2,120 for inverse square root from a crude start. Half-life 51 / 22 / 9–10 iterations (binary64 / binary32 / binary16), against convergence in 0–7 | about u | One residual, about 5 operations: ×1 to ×9 |
| Quantized MLP 64-128-128-10, int8 weights, e8 bounds | **Uninformative.** With the spec's rules alone, a finite bound on 0/300 inputs: ReLU has no rule, and R-THRESHOLD + R-CHOOSE turn a straddling unit `unknown`, which every input has (median 10 of 128 units). With a Lipschitz ReLU (not in the spec): relative bound 1.43 (4.7 with e8), ×430 the true error, 0/300 decisions certified (95% upper 0.012) | logits about 1.7% relative; argmax agrees with the float model 300/300 | binary64 recompute: 300/300 certified (≥ 0.988), relative bound 0.008 |
| Probabilistic pipeline under R-SELECT and the launch-time ledger | δ accounting is sound and not wasteful (one stage: exact P(wrong \| commit) ≤ 9.2×10⁻⁶ against 2×10⁻⁴ charged). The ε side fails: Chebyshev (keeps `measured`) is vacuous by 3 stages; Gaussian (capped at `modelled`) is informative at 3 stages (0.03–0.07) and vacuous at 10 (no stage count between them was run) | relative sd 10⁻³ | A fresh check per commit (adaptive Rule A-3) |

Soundness: **no bound fell below the exact error in any run**. There were 2,112,306 checks and 0 violations. These are clustered in about 585 independent instances (90 networks, 27 linear systems, 120 Newton runs, 48 sum and dot-product cases, 300 MLP inputs), so the one-sided 95% upper bound is about 5.1e-03 per instance, for the distributions simulated here (`results/SUMMARY.txt`). The problem is informativeness, not soundness.

### E1/E2: sums and dot products (`exp_sums.py`)

The full table, with seed ranges, is in `results/SUMMARY.txt`; the raw rows are in `results/sums.txt`.
- **One crossing per sum** (the spec's `γ_n` row) is *looser* than per-operation propagation on cancelling data. For binary32 with symmetric data at n = 10⁵, the one-op relative bound is 1.4–15 for sums and 1.1–4.1 for dot products (vacuous). The per-op bound is 2×10⁻³ to 2×10⁻² and the true error 10⁻⁶ to 2×10⁻⁵. Coarser waist granularity costs ×4×10⁵ to ×5×10⁷ over the truth here.
- **The one-op model is inapplicable** (`gamma_up` raises `Inapplicable`, so the bound is `unknown`) when n·u ≥ 1: n ≥ 256 for bf16 accumulation and n ≥ 2048 for binary16.
- **Vehicle cost at n = 10⁶.** The exact integer sum, which is the verifier, took 0.3–0.8 s. The per-op BA64 bound took 0.7–3.0 s.

### E3: deep linear network (`exp_deepnet.py`)

x_l = W_l x_{l−1}, W Haar-orthogonal or N(0, 1/n), rounded to the engine format. Rules compared:
- P1: componentwise R-MATVEC;
- P1e8: P1, with e8 magnitudes at each crossing;
- P2: normwise ∞;
- P3: normwise 2 (Frobenius).

This is the **best case** for propagation: exact weights (`E_A = 0`) and an exact input. Any input uncertainty or weight error makes it worse.

- All four spec rules lose informativeness at the same rate. Their half-lives differ by at most 1–3 layers. e8 costs 0–6 layers: most for binary64 n = 16 (27–31 → 21–25), 0–1 for n = 256.
- **Predictive formula** `[computed]`: L* ≈ 1 + ln(1/r₁)/ln ρ(|W|), with r₁ the relative bound after one layer. For example, gauss n = 64 binary64 predicts 18.1–18.2 and observes 18–19; binary32 predicts 7.1–7.3 and observes 7–8.
- ρ(|W|) ≈ 0.8√n for these ensembles (measured 2.97–3.27 for n = 16, 6.28–6.38 for n = 64, about 12.8 for n = 256), while ‖W‖₂ ≈ 1–2.
- **AFF diagnostic (not in the spec; float64; not certified; soundness checked with a 10⁻⁹ tolerance).** The error is the linear form e_L = Σ_l P_{L←l} λ_l, so |e_L| ≤ Σ_l |P_{L←l}| Λ_l. This bound stays informative at L = 100 for binary64 (6×10⁻¹³ to 2×10⁻¹⁰) and binary32 (3×10⁻⁴ to 0.12), so for those engines the loss lies in **memoryless** per-value propagation, not in certification. For low-precision engines even AFF is vacuous at L = 100 (binary16 2.8 to 1,100; bf16 with fp32 accumulation 0.5–2.5), because the worst-case local error model accumulates over 100 layers. AFF needs the products P, O(L n³). It is shown only to locate the loss and is not offered as an equivalent guarantee.
- **When the loss disappears.** The loss rate is ρ(|W|)/(true growth). It vanishes when |W| acts like W: nonnegative matrices, near-diagonal ones, or data without cancellation. The positive-data sums, which stay informative, are the evidence.
- **Verifier cost.** An exact recompute costs O(L n²) multiplications on integers whose length grows linearly in L (about 90 bits per layer for binary64 data), so about n²L²·p bit operations in all. At n = 256 and L = 100 it took 8–24 s in this vehicle, against 3–7 s for the per-value bounds.
- **The result does not depend on how often values cross the waist** `[reasoned]`. One engine running the whole network and reporting the standard a-priori bound faces the same ρ(|W|)^L: P1 unrolled is Σ_l |W_L|⋯|W_{l+1}| Λ_l, which is the textbook forward bound for a product.
- **n = 256** (orthogonal; ρ(|W|) = 12.8, ‖W‖₂ = 1.00): half-life 13 layers in binary64 (true relative error at L = 100: 4–7×10⁻¹⁵) and 5 in binary32 (true 2–4×10⁻⁶). It is 1–2 in binary16. In bf16 it is 1: n·u ≥ 1, so the bound is `unknown` from layer 1. Gaussian n = 256 is in `results/SUMMARY.txt`.

### E4: iterative refinement (`exp_refine.py`)

Per-value propagation (PV) follows the spec's rules:
- Theorem 6.1 for each solve, with the certified ‖A⁻¹‖ ≤ ‖R‖/(1−θ);
- the residual as an operation;
- R-ADD for the update.

**Two statements of different scope** `[reasoned]`.

(a) *Monotone.* For **any** sound bound on the correction, composed by R-ADD, ‖β_{k+1}‖ ≥ ‖β_k‖. The correction's reference is 0, so a sound bound must cover |d̂_k| itself, and R-ADD only adds non-negative terms.

(b) *Doubling* `[computed 27/27 runs]`. With Theorem 6.1 and a certified ‖A⁻¹‖ as the solve rule (the spec's route), ‖β_{k+1}‖∞ ≥ 2‖β_k‖∞ at every step.
- *Proof.* The reference of every iterate is x* (Definition 1.2), so the references of the residual and of the correction are 0.
  - Theorem 6.1 bounds the correction by at least K·ε_b, with K ≥ ‖A⁻¹‖∞ and ε_b ≥ ‖|A|β_k‖∞ ≥ ‖Aβ_k‖∞ (β_k ≥ 0).
  - So the correction's bound is at least ‖A⁻¹‖∞‖Aβ_k‖∞ ≥ ‖β_k‖∞.
  - R-ADD adds it to every element.
- It holds for every matrix, engine, precision and data. The measured growth is about κ∞ per step.

The verifier (Theorem 6.1 on x_k alone) costs the same O(n³) inverse-norm bound, which PV also needs, plus O(n²). So **PV costs no less than the verifier, and after 10 steps it is ×7×10³⁰ (κ = 10) to ×4×10⁹⁴ (κ = 10⁸) over the true error, where the verifier is ×6 to ×3,000 over it** wherever refinement converges (κ ≤ 10⁸). Both bounds are vacuous where fp32 refinement diverges (κ ≥ 10¹⁰), and both are `unknown` at κ = 10¹⁶ (θ ≥ 1).

### E5: Newton (`exp_newton.py`)

The rule set has no division or square root, so the iterations use only multiply and add.

The per-op bound states the distance to the **exact iterate**, which is the reference of a chain of operations (Definition 1.2). It does not state the distance to the limit 1/a. To compare the two, the exact method error is added (PO+M).
- Example with a = 1.9542, binary64, k = 1: the per-op bound is 1.7×10⁻¹⁶, while |x − 1/a| = 2.7×10⁻⁴.
- The bound is correct about what it covers. A consumer that reads it as accuracy against 1/a would be misled unless it reads the provenance granularity.

Growth per extra iteration, median over 20 values of a:
- 2.00–2.06 for binary64 and binary32. The rules' absolute Jacobian is 2 at the fixed point, where the true Jacobian is 0 `[reasoned]`.
- For binary16, 2.57 and 4.17 (reciprocal) and 3.41 and 2,120 (inverse square root, 8-bit-table and crude starts). Once β is no longer small, R-MUL's β·β term dominates.

### E6: quantized MLP (`exp_mlp.py`)

Model and data:
- A 64-128-128-10 ReLU MLP trained here on a synthetic 10-class Gaussian mixture. No dataset can be downloaded in this session, so this is a stand-in.
- The reference is the binary32 float model, computed in exact arithmetic.
- Weights are per-tensor int8, activations uint8, accumulation exact in int32, followed by dequantization and the bias add in binary32.

Bounds:
- Weight and activation offsets come from the converter exactly (R-CONVERT.I). Their exactness was checked afterwards with Fractions.
- R-MATVEC with E_A, then e8 at each layer's crossing.
- ReLU has **no rule in the spec**. As an unregistered operation it would be `claimed` (Definition 4.3). The spec's own route is R-THRESHOLD followed by R-CHOOSE: a unit whose interval contains 0 becomes `unknown`, and by §6.6 every output of the next layer becomes `unknown`.

**E6 numbers.** 300 test inputs. Intervals are two-sided 95% Clopper–Pearson. Source: `results/mlp.txt`.

The engine against the truth:
- Logit error: median 0.044, max 0.21 (max calibration) and 1.15 (99.9th-percentile calibration, which clips), against a median logit scale of 2.57.
- The argmax agrees with the float reference on **300/300** inputs ([0.988, 1]).
- Accuracy against labels: 0.99.

**The spec's route** (R-THRESHOLD then R-CHOOSE for ReLU):
- **0/300** inputs get a finite logit bound ([0, 0.012]).
- Per input, a median of 10 of the 128 layer-1 units straddle 0 (16 with e8), and **every** input has at least one. So every layer-2 output is `unknown` (§6.6).

**Lipschitz ReLU, not in the spec:**
- Bounds are finite. The relative bound per layer is 0.041, 0.25, 1.43, and with e8 at each crossing 0.052, 0.61, 4.7. The final bound is ×430 the true error (×1,500 with e8).
- **0/300** decisions are certified ([0, 0.012]).

**Clipping** (99.9th-percentile calibration):
- `abs`-kind R-CONVERT gives `λ = +∞` on clipped elements, so only 0.783 of inputs ([0.732, 0.829]) keep a finite bound.
- The interval reading (R-CONVERT.I) keeps all of them.

**The binary64 verifier** certifies **300/300** decisions ([0.988, 1]), with median relative bound 0.0082. It took 3.3 s for 300 inputs in this vehicle. Its method cost is one binary64 inference (51,200 multiply-adds), plus its own bound matvecs.

Exactness of the converter offsets used as exact: 35,459 checked with Fractions, 0 inexact.

### E7: probabilistic pipeline, and D-formal-29 (`exp_prob.py`)

**Part A** (`results/prob.txt`). With S stages, K_max launched attempts per stage, n elements, uniform spending and C7b:
- the ε multiplier is k_cheb = √(nSK_max/A) for C9a, which keeps `measured`;
- C9b gives k_gauss ≤ 8 but is capped at `modelled` by Rule 4.1.

For example, A = 10⁻³, n = 64, S = 10, K = 5: k_cheb = 1,789 and k_gauss = 6. A 10-bit analog engine (σ_rel ≈ 10⁻³) is vacuous on the Chebyshev route. A *measured* per-element tail bound at that δ would need 3/δ_elem ≈ 9.6×10⁶ observations (rule of three). For n = 10⁶, it would need 1.5×10¹⁰.

**Part B.** Monte Carlo, 20,000 trials per configuration, with `adaptive_lib.Ledger` charged at launch and a detected-fault rate of 0 or 0.3. The figure in the *P(commit ∧ wrong)* column is a 95% Clopper–Pearson upper bound.

| Stages | Chebyshev: final relative ε | Gaussian: final relative ε | True relative sd | P(commit ∧ wrong) | Ledger |
|---|---|---|---|---|---|
| 1 | 0.12–0.23 | 2–3×10⁻³ | 4–8×10⁻⁴ | 0/20,000, ≤ 1.5×10⁻⁴ | 2×10⁻⁴ |
| 3 | 2.9–4.5 | 0.03–0.07 | 0.6–1.4×10⁻³ | 0/20,000 | 2–2.7×10⁻⁴ |
| 10 | 2.4–3.0×10⁴ | 1.4–2.6×10² | 1.2–2.5×10⁻³ | 0/20,000 | 2–2.8×10⁻⁴ |

The Gaussian failure probability given a commit, from the exact covariance (a diagnostic: union over elements of `math.erfc` terms, not certified), is ≤ 9.2×10⁻⁶ for one stage on the Gaussian route, and effectively 0 for every other configuration. **The ledger is not the problem. The width is**, through |W| growth and the Chebyshev factor.

Scope of E7: here the bounds do not depend on the data, and retries fire only on detected faults. Selection therefore cannot bias the commit, so this experiment measures the ledger's cost and the width of ε, **not** selection bias. Selection bias under retries and races is covered by the adaptive spec's own simulations (SIM-3, SIM-11 to SIM-14).

**Part C (D-formal-29).** Each cost below is attributed to the decision that causes it.

- **C1. Averaging r readings across values.**
  - Without a licence, the Minkowski sd is σ for every r: averaging gives no gain. With a licence it is σ/√r, capped at `modelled`, or `measured` with a measured model.
  - Cost of D-formal-29: ×√r (×10 at r = 100, ×100 at r = 10⁴).
  - Under common-mode correlation 0.1 the truth at r = 100 is 0.330, so the licence is rightly refused there.
- **C2. Deep analog chain** (orthogonal W, fresh noise each layer). R-MOMENTS outputs `corr = any`, so from layer 3 the inherited part uses Minkowski *whatever* licences are granted.
  - With every independence the spec allows, the sd bound is ×5.6×10⁸ (n = 16) and ×1.1×10¹⁴ (n = 64) over the true sd at layer 20. With none it is ×1.8×10⁹ and ×5.7×10¹⁴.
  - Every input in this chain is an element of one value, so `independence_licence` is never called. D-formal-29's own cost here is about 0.
  - The ×3–5 between the two columns comes from independence the spec allows **without** a licence: within-value RSS, which has no cap, and local-error RSS, which `r_moments` caps at `modelled`.
  - The `corr = any` output (R-MOMENTS, part 1, RM-4) causes the remaining ×10⁸–10¹⁴. This is a structural limit of per-element moments, and it holds whatever licences are granted.
- **C3. R-PROB-IND against the union bound.** The relative gain is 5×10⁻⁴ in typical cases (m = 50, δ = 2×10⁻⁵) and at most 2.3% (m = 20, δ = 0.0025). D-formal-29 costs almost nothing here.
- **C4. Packaging loophole.** wp1's example 4 (100 readings of one bank, pairwise correlation 1/10) gives different results depending on how it is packaged:
  - as **one value** with `corr = independent`: `r_moments(..., uncorrelated="within-value")` returns sd 0.1 with `derivation_cap = None` (no licence, no cap). The exact truth is √(109/1000) = 0.330, so the bound understates it ×3.3 and is false;
  - as **separate values**: `independence_licence` refuses ("noise-source sets overlap").

  The spec says "Within one value, `corr = independent` provides that" (`uncertainty.md` line 474; also line 125), and `test_reference.py:1345` asserts the cap is `None`. `adaptive-validity.md` Rule A-10 (line 481) lists "R-PROB-IND and independent `dist.moments`" among the rules that need an `indep_model` record. Its proposal P-UNC-6 (line 526) reads: "R-PROB-IND and independent `dist.moments` require Rule A-10's record. The working-tree text of 2026-11-30 asks for disjoint `src` but not yet for the model". In `uncertainty.md` draft.3, the within-value route needs neither the record nor a licence. The two unreleased drafts disagree, and the within-value path escapes D-formal-29's "require a justified statistical model". This is also where the ×3–5 of C2 comes from: the gains D-formal-29 was meant to gate are the ones that escape it.

## Conclusion

Per-value certified propagation stays informative in two places:
- shallow linear work in binary32 and binary64 (sums and dot products up to 10⁶ terms, propagated per operation);
- Newton iterations stopped at convergence.

It flags real low-precision catastrophes within a factor of 2–8.5.

It does **not** stay informative in four other workloads:
- **deep linear chains:** half-life 1–31 layers, predicted by ρ(|W|);
- **iterative refinement:** provably at least doubling per step, vacuous after 1–3 steps;
- **a quantized ReLU MLP:** under the spec's own route, `unknown` at layer 2 for every input;
- **multi-stage probabilistic pipelines:** vacuous by 3 stages on the Chebyshev route, and between 4 and 10 stages on the Gaussian route.

In every workload measured, an end-to-end verifier costs the same order of operations as the propagation or less, and it is informative where the propagation is not. wp1's hardest objection is confirmed for 4 of the 6 workloads. There, a waist-crossing bound carries information only if a verifier fills it at that crossing, and the propagation is metadata that costs 2–4 extra matvec-equivalents per matvec. The spec's own §6.7 ("verification resets the chain") is therefore not an optimization but the only source of information for these workloads.

## What the specification's tests do not measure

`uncertainty.md` lines 776–786 list five kinds of test: soundness, counterexamples, tightness, bit pinning and exhaustive. Its "What the tests do not show" paragraph is silent on informativeness. Tightness is checked per rule, on single steps ("cases where the bound is attained or nearly so"). No test composes more than a few rules or compares a chain's bound with the chain's true error. The mutation check (116 mutants) measures how strongly the tests catch defects in soundness and bit-exactness. The tightness tests would catch a rule inflated on a single step. But the current rules pass the whole suite while their composed bounds are vacuous in 4 of the 6 workloads here. The suite measures soundness and single-step tightness, never informativeness over a chain.

## Runs

Each command runs from this folder. The environment is CPython 3.13.18 and numpy 2.5.3, with no scipy.

Set `OPENBLAS_NUM_THREADS=1` for the deep-net runs. With threaded BLAS under load, a 256×256 QR took 4.5 s here, against 0.014 s single-threaded. That is a vehicle effect only.

```
python3 common.py            # BA64 vectorization and engine simulators vs reference.py: 0 mismatches
python3 check_pinned.py      # the 64 reference.py definitions used: identical in pinned, HEAD and live
python3 exp_sums.py          > results/sums.txt      # about 1.5 min
OPENBLAS_NUM_THREADS=1 python3 exp_deepnet.py --kinds=gauss --ns=16,64 --out=results/deepnet_gauss_16_64.json
OPENBLAS_NUM_THREADS=1 python3 exp_deepnet.py --kinds=orth  --ns=16,64 --out=results/deepnet_orth_16_64.json
OPENBLAS_NUM_THREADS=1 python3 exp_deepnet.py --kinds=orth,gauss --ns=256 --out=results/deepnet_256.json
python3 exp_refine.py        > results/refine.txt
python3 exp_newton.py        > results/newton.txt
python3 exp_mlp.py           > results/mlp.txt       # several minutes
python3 exp_prob.py          > results/prob.txt
python3 summarize.py         # writes results/SUMMARY.txt (tables, seed ranges, soundness tally with CP bounds)
```

`results/deepnet_killed_partial.txt` is the log of a first all-in-one deep-net run. It was stopped at 34/90 configurations because of the BLAS slowdown; its rows agree with the reruns. Seeds are fixed in each script.

## Limits of this study

- Engines are simulated, not hardware. The analog engine is an additive-Gaussian model. The MLP and its data are synthetic. The deep networks are random, not trained.
- The experiments use the rules as written. Where the spec has no rule (ReLU, division), that absence is reported as a finding, and any non-spec rule used is labelled.
- AFF and the binary64 MLP verifier's per-op bounds are diagnostics. AFF is float64 and not certified. The MLP verifier uses spec rules in binary64, with a Lipschitz ReLU that never straddles 0 in those runs.
- Zero violation counts are reported with their Clopper–Pearson upper bounds. The checks are clustered (many layers and elements per instance), so they cover only the distributions simulated. Soundness itself rests on the spec's proofs.
