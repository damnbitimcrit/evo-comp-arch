# Two cheaper verification routes for `linalg.solve`: amortized and probabilistic

Workstream `exp-framework`, verification-economics investigation (D-exp-framework-04 and its amendment 1; plan in `evidence/reports/2026-11-30-exp-framework-1.md` §6, items 3 and 6). Written 2026-12-02.

Code:
- (a) `sq0h/verifiers/linsolve_amortized.py`, tests in `tests/test_linsolve_amortized.py`;
- (b) `sq0h/verifiers/prob_invnorm.py`, tests in `tests/test_prob_invnorm.py`.

Tags: `[source]` read in a primary source this session (cited), `[computed]` checked by the named test or script, `[measured]` ran it (command given), `[reasoned]` argument given here or in the module docstring, `[unverified]` recalled or not checked.

## Summary

| route | statement per candidate | derivation | method cost | what it shares or reuses | effect on soundness |
|---|---|---|---|---|---|
| `residual-approx-inverse` (existing) | forward, `abs`, `max`, tensor | `certified` | O(n³) per candidate | — | — |
| (a) `check_many`, same method | the same statement, bit-identical | `certified` | O(n³) once + O(n²) per candidate | θ, ‖R‖, R across k right-hand sides | none [computed]; common-mode across the batch [reasoned] |
| (b) `x-sq0h.residual-cauchy-invnorm` | forward, `prob.abs`, `max`, tensor, δ chosen by the caller | `modelled` (one unchecked hypothesis: uniform random bits independent of A) | O(r n²) given any factorization; + ⅔n³ if the verifier factors | optionally the producer's LU | none: the LU affects applicability only [reasoned; computed] |

Neither route is free in assurance terms. (a) makes k verdicts common-mode with respect to verifier faults in the shared part. (b) weakens the statement from deterministic to probabilistic, and its derivation from `certified` to `modelled`. Per D-exp-framework-04, (b) may be compared on cost only with methods that establish at least `prob.abs` at the same δ, forward, `max`, tensor, `modelled` or stronger. The certified route establishes a stronger statement, so the comparison runs one way only: it shows what the weaker guarantee saves.

---

## (a) Amortized certified forward check

### Statement

For each column c of X̂, `check_many(A, B, X, R=None, eps_A=0, eps_b=None)` establishes ‖x̂_c − x*_c‖_∞ ≤ ε_c: forward, `abs`, `max`, tensor, `certified`. This is exactly the statement of `linsolve.check(..., 'residual-approx-inverse', R=R)`: uncertainty Theorem 6.1, with ‖A⁻¹‖_∞ ≤ ‖R‖/(1−θ) and θ ≥ ‖I − RA‖_∞ enclosed in BA64 `[source: /home/user/wt/formal/architecture/spec/uncertainty.md §6.3]`.

Given the same R, every column's ε, kind, derivation, verdict and shared evidence (θ, the ‖A⁻¹‖ bound, the R digest, the residual bounds) is bit-identical to a separate call. This was checked on every `i=0` instance of `linsys-dev-v1` at n = 8 and 32 (40 instances, 7 columns each, with per-column ε_b and a nonzero ε_A at n = 8). It was also checked on isolated bad columns, on shared failures (θ ≥ 1, wrong R shape, ‖A⁻¹‖ε_A ≥ 1), on claims, on 1-D inputs and on k = 0 `[computed: tests/test_linsolve_amortized.py, 46 tests]`.

### Why sharing is exact

θ, ‖R‖ and N = ‖R‖/(1−θ) are functions of (A, R) only. The per-column work is the RN residual fl(b_c − A x̂_c), its BA64 bound and Theorem 6.1. Each of these keeps linsolve's canonical order (j = 0..n−1, multiply then add, no FMA). Batching across columns changes which independent sums one numpy call evaluates, never the order inside a sum `[reasoned; computed: test_residual_helper_bit_identical]`.

### Cost model (method)

T(n, k) = c₃n³ + k(c₂n² + c₁n). The c₃n³ term is θ: n³ products, each rounded up and down, plus 2n³ directed additions; computing R adds ~2n³ RN flops if R is not carried. The c₂n² term is the residual (n² mul + n² add, RN) plus its bound (n² up-mul + n² up-add). Per column, T/k = c₂n² + c₃n³/k, which is O(n²) once k ≳ n. Against k separate checks, the saving is (k−1)c₃n³ `[reasoned]`.

The same holds for refinement iterates x⁽⁰⁾, x⁽¹⁾, … of one A (VI-O2): pass them as columns with B repeated.

### Vehicle cost, indicative only

Single run on the shared 4-vCPU host, not a logged measurement: `timing.py` (a scratch script, not committed; the parent should re-measure with the runner).
- n = 128, k = 32: `check_many` took 104 ms (shared part 88 ms, residuals 15 ms); 32 separate checks took 2575 ms (ratio 24.7) `[measured, indicative]`.
- n = 256, k = 8: 698 ms against 5751 ms (ratio 8.2) `[measured, indicative]`.

Part of the ratio is the vehicle. Separate checks also repeat the O(n) Python loop and the per-call overhead k times. The batched residual runs n Python iterations of n×k numpy operations instead of k·n iterations of n-element operations. The method saving is the (k−1)c₃n³ term. Separating the two needs the runner's repetitions and a compiled vehicle (plan §6 item 1).

### Independence and assurance

D-exp-framework-04 amendment 1 asks for the cost saving, the effect on soundness versus applicability, the common-cause modes opened, the measured correlation under corrupted evidence, and the fault model.
- **R carried in the evidence.** As for linsolve: soundness does not depend on R, because θ is recomputed rigorously from R and A. Applicability does depend on R: a bad R gives θ ≥ 1, and then every column is `unknown`. That is a denial-of-verification path, now for k candidates at once `[reasoned; computed: test_shared_failures_hit_every_column_as_in_single_checks]`.
- **New common mode.** A fault or defect in the shared part (θ, N) affects all k columns of a batch together. For δ_defect and fault accounting, the k verdicts of one batch are one verifier execution, not k independent ones. A batch whose N is wrong produces k wrong bounds at once `[reasoned]`. No fault-injection measurement of this exists yet.
- No new dependency on the producer is added.

---

## (b) A probabilistic upper bound on ‖A⁻¹‖ from a few random solves

### What the literature states

**Dixon 1983** (SIAM J. Numer. Anal. 20(4), 812–814, DOI 10.1137/0720053). The original was not opened: SIAM paywall, and neither OpenAlex nor the searches found an open-access copy `[source: SIAM and scilit listings, metadata only]`. It is read here through Higham's 1987 survey, which restates it as Theorem 4.1 `[source: N. J. Higham, "A survey of condition number estimation for triangular matrices", SIAM Rev. 29 (1987); MIMS EPrint 2007.10, eprints.maths.manchester.ac.uk/695, §4, read through text extraction of the scanned PDF]`:

> Let A ∈ ℝⁿˣⁿ be nonsingular and let θ > 1 be a constant. If x ∈ ℝⁿ is a random vector from the uniform distribution on the unit sphere S = {y : yᵀy = 1}, then the inequality (xᵀ(AAᵀ)⁻ᵏx)^{1/2k} ≤ ‖A⁻¹‖₂ ≤ θ(xᵀ(AAᵀ)⁻ᵏx)^{1/2k} holds with probability at least 1 − 0.8θ^{−k/2}n^{1/2} (k ≥ 1).

The text extraction loses exponents. The form above was reconstructed and then checked against the survey's own numbers:
- for k = 1, "if n = 100 and θ = 6400 then inequality (4.2) holds with probability at least .9";
- Table 4.1 gives θ = (0.8n^{1/2}/(1−p))^{1/j} for k = 2j: 80, 4.31 and 2.41 for p = 0.9 and j = 1, 3, 5.

Both are consistent with the probability 1 − 0.8θ^{−k/2}n^{1/2} `[source + computed by hand from the quoted formula]`. The survey adds: "The left-hand inequality in (4.1) always holds … Only the right-hand inequality is in question".

Hypotheses:
- exact arithmetic: A⁻¹x is exact;
- x is uniform on the unit sphere. The survey generates it as normalized independent N(0, 1) samples, (4.3) `[source]`;
- 2-norm only.

The k = 1 form puts θ on the norm, and its failure probability scales as θ^{−1/2}. A direct argument for k = 1 gives ≈ 0.8√n/θ for the same form. Projecting x on the top right singular vector of A⁻¹ gives √n·|vᵀx| ≈ |N(0,1)| and P(|g| < s) ≤ √(2/π)·s `[reasoned]`. So either the restatement is conservative for k = 1, or the original's θ applies to λ_max = ‖A⁻¹‖² and the extraction lost a square root. It is not settled without the original. Nothing below rests on the θ^{−k/2} form.

**Halko, Martinsson, Tropp 2011**, Lemma 4.1 `[source: arXiv:0909.4061v2 §4.3, eq. (4.3) and Lemma 4.1, p. 23–24]`:

> Let B be a real m × n matrix. Fix a positive integer r and a real number α > 1. Draw an independent family {ω⁽ⁱ⁾ : i = 1, 2, …, r} of standard Gaussian vectors. Then ‖B‖ ≤ α √(2/π) max_{i=1,…,r} ‖Bω⁽ⁱ⁾‖ except with probability α^{−r}.

‖·‖ is the ℓ₂ operator norm (§3.1, "Basic definitions"). The radical sign is lost in text extraction, and √(2/π) is read from the typeset layout and eq. (4.3), "10 √(2/π)". The proof is in Woolfe, Liberty, Rokhlin, Tygert (ACHA 25, 2008) §3.4, which was not opened. The authors say the estimate is "inspired by work of Dixon" and call it "somewhat crude" (Remark 4.1) `[source]`.

Hypotheses: exact products Bω, standard Gaussian vectors, and r independent draws. Martinsson and Tropp add the independence condition explicitly for a posteriori error estimation: "We assume that Φ is statistically independent from whatever process was used to compute Q" `[source: arXiv:2002.01387v3 §12.1]`.

With B = A⁻¹ this is the explicit-δ statement the task asks for. In the 2-norm: δ = α^{−r}, with factor α√(2/π).

**Gudmundsson, Kenney, Laub 1995** (SIAM J. Matrix Anal. Appl. 16(3), 776–792, DOI 10.1137/S0895479893243876). Not opened: OpenAlex and Semantic Scholar both list it as closed access `[source: api.openalex.org and api.semanticscholar.org metadata]`. Gratton and Titley-Peloquin's 2018 analysis of the same estimator (DOI 10.1137/17M1137541) has green open-access copies listed at oatao.univ-toulouse.fr and hal.science. From this container, OATAO returned HTTP 503 or reset the connection, and HAL served a bot-challenge page; neither copy was read.

The vector estimator underneath, Kenney and Laub 1994, is restated in arXiv:1601.03787v2 §4 `[source]`:
- for d uniform on the unit sphere S^{p−1}, E|∇f(x)ᵀd|/ω_p = ‖∇f(x)‖₂, with ω_p the Wallis factor;
- for γ > 1, "Prob(‖∇f(x)‖₂/γ ≤ ν ≤ γ‖∇f(x)‖₂) ≥ 1 − 2/(πγ) + O(γ⁻²)";
- for two orthonormalized samples, "≈ 1 − π/(4γ²)".

As restated, these carry an O(γ⁻²) term or "≈". They are not an explicit δ. The exact law is available: (vᵀd)²/‖v‖² ~ Beta(1/2, (p−1)/2) for d uniform on the sphere `[unverified: recall]`, so an explicit δ could be derived. The estimators target the 2-norm of a vector or the Frobenius norm of a matrix. They do not target the ∞-norm.

**Higham, *Accuracy and Stability of Numerical Algorithms*, ch. 15.** Not opened (a book with no open-access copy). What this document says about it comes from the 1987 survey above and from the uncertainty spec's citations of Higham & Tisseur 2000.

**Floating-point solves.** None of the sources read accounts for rounding. Every statement is about the exact vector A⁻¹x and an exactly distributed x. With a computed LU, ŷ = (A + ΔA)⁻¹x for a backward error ΔA, so the estimate is of ‖(A + ΔA)⁻¹‖. That can differ from ‖A⁻¹‖ by an unbounded factor once κnu is not small `[reasoned]`. The uncertainty spec makes the same point about the Hager–Higham estimator: "In floating point even the lower-bound property is not guaranteed, because the estimator works on the computed factors" `[source: uncertainty.md §6.3]`.

### Why the literature statement was not implemented as is

Four reasons:
1. **Norm.** The existing certified route establishes a `max`-norm statement. HMT and Dixon bound ‖A⁻¹‖₂. Converting with ‖A⁻¹‖_∞ ≤ √n‖A⁻¹‖₂ is valid but loses up to √n. In floating point, on dev instances at δ = 10⁻⁶ and r = 16, HMT × √n overestimates ‖A⁻¹‖_∞ by a median 6.8×, 13.4× and 27.2× at n = 8, 32 and 128. The route below overestimates by 7.6×, 9.0× and 11.3× `[computed, non-rigorous floating-point comparison of overestimation factors: scratch script gauss_vs_cauchy.py, one draw per instance, 15–16 instances per n]`. At n = 8 the Gaussian route is as tight or tighter; from n = 32 the Cauchy route is tighter, and the gap grows like √n.
2. **Rounding in the solves.** The theorem needs the exact A⁻¹x. That gap has to be closed by an argument, not by assumption.
3. **Discretization.** A binary64 "Gaussian" or "uniform on the sphere" vector is not exactly distributed as the theorem requires. A Gaussian coupling needs transcendental functions with certified enclosures.
4. **No explicit δ in GKL as restated.** O(γ⁻²) is not a δ.

### What was implemented: Cauchy projections, every numerical step bounded

The full argument is in the module docstring. In short `[reasoned]`:
1. **1-stability.** If C has i.i.d. standard Cauchy entries and a is fixed, then aᵀC has the law of ‖a‖₁C₀. The characteristic function is exp(−‖a‖₁|s|); the Cauchy characteristic function exp(−|s|) is recalled, not looked up `[unverified]`. The law was checked by KS on 4000 projections `[computed: test_one_stable_projection]`. A Cauchy vector therefore measures 1-norms of rows of A⁻¹, which is what ‖A⁻¹‖_∞ = max_i ‖row_i‖₁ needs. This is the ∞-norm analogue of the Gaussian argument behind HMT's Lemma 4.1.
2. **Projection.** For the row i* attaining ‖A⁻¹‖_∞ = N: |(A⁻¹C)_{i*}| has the law of N|C₀|, and P(|C₀| < t) = (2/π)arctan t ≤ 2t/π.
3. **Order statistic and the plan.** Draw r vectors. Fix k and p from (δ, r) alone, before any draw, so that P(Bin(r, p) ≥ k) ≤ δ exactly in rational arithmetic. Take t = down(π_lo/2 · p) with π_lo = `math.pi` < π `[computed: test_pi_lo_is_below_pi, test_plan_failure_probability_is_exact]`. On the good event G, fewer than k of the r draws are short on row i*. k is chosen by a scipy-computed proxy of the typical overestimate; that choice affects tightness only.
4. **Inexact solves, rigorously.** For any ŷ_j, from any factorization including the producer's, let ρ_j ≥ ‖c_j − Aŷ_j‖_∞ (BA64 residual bound) and D_j ≥ ‖c_j − C′_j‖_∞ (discretization). Then |(A⁻¹C′_j)_i| ≤ |ŷ_ij| + N(ρ_j + D_j). On G this gives N ≤ max_i kth_j |ŷ_ij|/(t − ρ_j − D_j), with every quotient rounded up and every denominator rounded down. Taking the order statistic per row and then the maximum over rows is never larger than using the column norms, and it is much tighter when A⁻¹ has many rows of similar 1-norm. On the diag-dominant n = 128 dev instance, the column-norm rule overestimated by 363× (median over the 17 applicable n = 128 instances: 19.8×). The per-row rule gives a median 11.1× and a maximum of 27× over the same instances at r = 16 `[computed: scratch script tightness.py, before and after the change]`.
5. **Discretization, rigorously.** Each entry is V₂/V₁ for a point uniform in the unit disk, which is exactly standard Cauchy. The point is drawn by exact rejection from dyadic boxes of side 2⁻⁶³, refined bit by bit while a box straddles the circle. The binary64 value is the midpoint of the box's ratio range, and D bounds the distance to every point of the box, in exact rationals. No libm, no mpmath. A box touching V₁ = 0 gives D = +∞ (probability ≈ 2⁻⁶²) `[reasoned; computed: test_discretization_enclosure_exact, test_cauchy_sampler_law (KS on 20 000 draws), test_box_touching_the_axis_has_infinite_enclosure]`.
6. **Singular A.** If wᵀA = 0, the same projection argument forces t ≤ ρ_j + D_j on at least r − k + 1 draws, with the same probability. Fewer than k columns are then usable, and the result is `unknown`. Hence P(finite bound ∧ (A singular ∨ N > bound)) ≤ δ `[reasoned; computed: test_singular_and_near_singular_give_unknown]`.

Theorem 6.1 with this N then gives `prob.abs`: P_ω[‖x̂ − x*‖_∞ ≤ ε] ≥ 1 − δ, over the verifier's random bits only.

**Why `modelled`.** Each numerical step is bounded. One hypothesis is not checked and cannot be checked at run time. **(H-RAND):** the bits are uniform and independent of A. They come from `os.urandom`, so (H-RAND) is a computational assumption about the OS CSPRNG. Under it, the statement is a theorem conditional on correct execution `[reasoned]`. uncertainty §4 defines `certified` as "hypotheses checked at run time for this value", which this one is not. Hence `modelled`.

### Adaptive validity and independence

**Fresh draw per call.** Each `check` and `inv_norm_upper` call draws new bits after the inputs are snapshotted and A is digested. That is (H1) of eca.spec.adaptive Theorem 2.7 `[source: /home/user/wt/formal/architecture/spec/adaptive-validity.md §2.4]`. Two calls with the default source give different vector digests; a seeded SHAKE-256 stream replays a verdict exactly `[computed: test_fresh_draw_per_call_and_replay]`. A replay is not a fresh trial and adds no evidence about δ (uncertainty Rule 3.1).

**What may and may not depend on the vectors.** The failure event G depends only on (A, the latent Cauchy draws). On G, the bound holds for every candidate x̂, every right-hand side and every ŷ.
- The candidate, the factorization and the right-hand side may depend on anything, including the drawn vectors. They affect applicability, never soundness `[reasoned]`. This is stronger than Theorem 2.7 needs.
- A must not depend on the vectors. Vectors chosen by someone who has seen A defeat the estimate. A producer projecting out the dominant row of A⁻¹ gets a "bound" below ‖A⁻¹‖_∞/1000, while the verifier's own draw stays above ‖A⁻¹‖_∞ `[computed: test_producer_chosen_vectors_defeat_the_estimate]`.
- So the vectors are drawn by the verifier, never supplied by the producer, from a source that neither the producer nor whatever chose A can predict. If A itself comes from an upstream engine, that engine must not see the verifier's randomness.

**One draw, many candidates.** `prob_invnorm.check_many` uses one draw for k columns. All k bounds rest on one event, so they hold jointly with probability ≥ 1 − δ, not k·δ `[reasoned; computed: test_check_many_one_event_for_all_columns]`. This combines (a) and (b): the per-matrix work is shared, and the per-column work is O(n²).

**Retries count.** Drawing again after seeing N, to get a smaller bound, is a selection. Every draw then enters the δ ledger (eca.spec.adaptive Theorem 2.3), and a procedure that hides draws breaks the accounting (Theorem 2.16) `[source: adaptive-validity.md §2.2, §2.8]`.

**Reusing the producer's factorization** (D-exp-framework-04 amendment 1):
- **Saving.** The check becomes O(r n²): there is no O(n³) step left in the verifier.
- **Soundness versus applicability.** Soundness does not depend on the LU: the residuals ρ_j are computed by sq0h's BA64 code against A itself. Applicability does depend on it: a bad LU gives large ρ_j and `unknown`, a denial-of-verification path. Out-of-range pivots are refused before LAPACK sees them.
- **Common-cause modes.** The verifier's triangular solves run in scipy/LAPACK, as the producer's may. A shared LAPACK defect can only spoil ŷ, which the residual catches. The remaining common cause is the shared host and interpreter (fault model: shared-host faults, not covered).
- **Corrupted evidence, smoke test only.** Over 30 fresh draws each with an honest LU, an LU of A + 10⁻⁴E, and a garbage LU, no finite bound was below the exact ‖A⁻¹‖_∞. The garbage LU gave `unknown` in all 30 `[computed: test_supplied_factorization_affects_applicability_only]`. That is 0 unsound outcomes among at most 60 finite bounds, from one instance and one draw per seed. The 95% one-sided Clopper–Pearson upper bound on the unsound rate is about 4.9% for 60. This is a smoke test of the argument, not a measurement of it.

By contrast, `residual-condition-estimate` with the producer's LU has a modelled bound whose validity depends on those factors (report 1 §6 item 4).

### Cost model

| part | operations |
|---|---|
| plan (k, p, t) for (δ, r) | O(r²) exact rational operations, cached |
| r Cauchy vectors | n·r entries, ≈ 4/π boxes per entry, 16 bytes of entropy per box (20.2 bytes per entry measured) `[computed: draw of 1000 entries]` |
| factorization, only if not supplied | ⅔n³ flops (LAPACK getrf) |
| r solves | 2rn² flops |
| r residual bounds (BA64) | 4rn² + O(rn) |
| per candidate: residual bound + Theorem 6.1 | 4n² + O(n) |

T = [⅔n³] + c₂(r + 1)n² + c₁rn. With a supplied factorization the verifier is O(r n²), below the solve's own O(n³). That is the economy, bought with a weaker statement.

**Vehicle, indicative** (same scratch timing script, single run, shared host) `[measured, indicative]`:
- n = 128, r = 16: `inv_norm_upper` took 69 ms, of which drawing took 41 ms and solves plus residual bounds 27 ms;
- n = 256: 132 ms (draw 94 ms);
- a certified check with R computed took 248 ms at n = 128 and 725 ms at n = 256.

The draw dominates: about 20 µs per entry of Python integer and fraction arithmetic. The method cost of the draw is O(nr) integer operations, so this share is vehicle overhead.

### Tightness and applicability on the dev set

Dev set `linsys-dev-v1`, i = 0, x̂ = numpy solve, δ = 10⁻⁶, one draw per instance `[computed: scratch script tightness.py]`.

| n | certified applicable | prob r = 16 applicable | prob r = 32 applicable | N_prob/N_cert, r = 16: median (max) | r = 32: median (max) |
|---|---|---|---|---|---|
| 8 | 20/20 | 20/20 | 20/20 | 8.1 (18.0) | 4.2 (6.1) |
| 32 | 20/20 | 20/20 | 20/20 | 9.7 (51.5) | 5.1 (9.9) |
| 128 | 19/20 | 17/20 | 18/20 | 11.1 (27.1) | 5.5 (10.2) |

The prob route was applicable on no instance where the certified route was not. The certified route was applicable on two n = 128, κ = 10¹² instances where the r = 16 prob route was not.
- **Why.** ρ_j scales with ‖c_j‖_∞ ~ n, because Cauchy entries are large. So the binary64-residual limit is roughly nuκ‖c‖_∞ < t, which is tighter than θ < 1 `[reasoned]`. A double-double residual (plan item 5) would move both limits.
- **Tightness.** The prob bound is typically 4–11× looser than the certified one, with tails to 50×. It improves with r. The plan's proxy for the median overestimate is 7.4 at (δ = 10⁻⁶, r = 16) and 4.1 at r = 32 `[computed: plan()]`.

Plan table `[computed: prob_invnorm.plan]`:

| δ | r | k | p | t | proxy (median overestimate, one dominant row) |
|---|---|---|---|---|---|
| 10⁻³ | 8 | 6 | 0.193 | 0.303 | 6.0 |
| 10⁻³ | 16 | 10 | 0.236 | 0.370 | 3.6 |
| 10⁻⁶ | 16 | 12 | 0.180 | 0.282 | 7.4 |
| 10⁻⁶ | 32 | 20 | 0.221 | 0.346 | 4.1 |
| 10⁻⁹ | 16 | 13 | 0.129 | 0.202 | 13.4 |
| 10⁻⁹ | 32 | 22 | 0.188 | 0.296 | 5.9 |

### Empirical failure rates

The theorem bounds P(N < ‖A⁻¹‖_∞) per fixed A. The test computes ‖A⁻¹‖_∞ exactly, by Gauss–Jordan in fractions, on six public dev instances at n = 8. It uses 400 fresh seeded draws per instance and configuration. The seeds are SHAKE-256 streams from fixed strings, domain-separated from the dev-set generator seed. Each decision uses a one-sided Clopper–Pearson bound at level 0.999, fixed in advance `[computed: test_failure_rate_within_delta; counts reproduced by the scratch script rates.py]`.

| δ, r (k) | instance | failures/400 | CP bounds (each one-sided 0.999) | doubled-t mutant failures/400 |
|---|---|---|---|---|
| 0.2, 1 (1) | gaussian | 62 | [0.104, 0.218] | 135 |
| | svd-geometric κ=10⁴ | 77 | [0.136, 0.260] | 136 |
| | svd-one-small κ=10⁴ | 78 | [0.138, 0.262] | 140 |
| | svd-one-small κ=10⁸ | 80 | [0.142, 0.268] | 154 |
| | badly-scaled | 71 | [0.123, 0.243] | 132 |
| | triangular | 70 | [0.121, 0.240] | 146 |
| 0.05, 6 (4) | gaussian | 7 | [0.004, 0.048] | 91 |
| | svd-geometric κ=10⁴ | 18 | [0.019, 0.087] | 103 |
| | svd-one-small κ=10⁴ | 12 | [0.010, 0.066] | 96 |
| | svd-one-small κ=10⁸ | 14 | [0.013, 0.073] | 87 |
| | badly-scaled | 17 | [0.018, 0.083] | 109 |
| | triangular | 13 | [0.012, 0.070] | 98 |

Pooled over the six instances, which is a mixture over fixed instances, not a population claim:
- δ = 0.2: 438/2400, CP [0.159, 0.208];
- δ = 0.05: 81/2400, CP [0.024, 0.047].

No lower bound exceeds δ. Rates close to δ at δ = 0.2 are expected: A⁻¹ dominated by one row direction nearly attains the theorem, and the predicted rate for the nearly rank-one case is 0.194 `[computed: binomial with (2/π)arctan t]`. The certified lower bound from the same solves, ‖ŷ_j‖/(‖c_j‖ + ρ_j), was never above the exact norm in these 4800 draws, as it must not be `[computed]`.

**Sample size and power.** 400 draws per cell at one-sided level 0.001 detect the doubled-threshold mutant with power ≥ 0.999. The mutant's predicted rates are 0.357 at δ = 0.2 and 0.254 at δ = 0.05, and it was rejected in every cell above. A true rate of 2δ is detected with power ≥ 0.99 at δ = 0.2, but only about 0.77 at δ = 0.05 `[computed: test_sample_size_is_justified]`. The test therefore checks the derivation's constants to within a factor of about 2. It cannot check δ = 10⁻⁶ directly.

**At a realistic δ.** At δ = 10⁻⁶ and r = 16, on all 60 dev n = 8 instances with 50 fresh draws each, there were 0 failures in 3000 draws. The one-sided 95% Clopper–Pearson upper bound is 1.0·10⁻³ `[computed: scratch script zero_fail.py]`. N/exact had median 8.5, 90th percentile 15.7 and maximum 65.7. Three caveats limit what this zero shows:
- the bound is about 1000 times δ, so the zero says nothing about δ = 10⁻⁶;
- the draws are clustered, 50 per instance;
- it covers only the dev generator's classes at n = 8.

Soundness at 10⁻⁶ rests on the proof, conditional on (H-RAND) and correct execution, not on this count.

**End to end.** On all 20 `i=0` dev instances at n = 8, the forward bound ε at δ = 10⁻⁶ was at least the reference forward error from `linsys.reference_solution`, and N was at least the exact ‖A⁻¹‖_∞ `[computed: test_sound_end_to_end_on_dev_n8]`.

### Comparison at equivalent guarantees

- **Prob route vs certified route.** Not the same statement: `prob.abs`(δ), `modelled` against `abs`, `certified`. The certified statement implies the probabilistic one for every δ. The comparison is therefore "what the weaker guarantee saves": O(r n²) with a supplied factorization against O(n³), at a typical 4–11× looser ε.
- **Prob route vs `residual-condition-estimate`.** Not the same statement either. CE gives `abs`, `modelled`, with no δ, and rests on an unquantified safety factor whose validity depends on the factors used. The prob route gives `prob.abs` with an explicit δ, `modelled` only through (H-RAND), and its soundness does not depend on the factors. Neither implies the other. Comparing their costs requires the owner or formal to say how an unquantified modelled `abs` relates to a δ-quantified `prob.abs`.
- **Prob route vs Gaussian/HMT × √n.** Same statement form when both are made rigorous in the same way. Only the Cauchy route is implemented and made rigorous here. The overestimation factors above are a floating-point comparison only.

---

## Open issues and proposals (for the parent and for formal)

1. **Descriptor.** eca.verifier draft.1 has no field for δ or for a randomness requirement (VI-O4) `[source: architecture/contracts/verifier-interface/SPEC.md §7, schema.json]`. `prob_invnorm.descriptor()` puts both in `advisory`, and it validates against the schema `[computed: test_descriptor_valid_against_formal_schema]`. Proposed to formal: a `prob` block on a check, `{delta: "per-call" | number, randomness: "verifier-drawn", fresh: true}`.
2. **Derivation.** A bound that is a theorem under ideal randomness is `modelled` today, the same rank as a bound resting on a Gaussian error model. A qualifier such as `certified-given-randomness` would let a requirement accept the first and not the second. Proposal only.
3. **k could depend on n.** k is chosen from (δ, r) by a one-dominant-row proxy. When A⁻¹ has many rows of similar norm, a smaller k (a lighter tail) is better. k may depend on n, since n is fixed before the draw. Not done.
4. **Vehicle.** The sampler is Python fractions, about 20 µs per entry. A compiled integer implementation is straightforward: the rational midpoint and enclosure need ~128-bit integers.
5. **Applicability at large κ·n.** A higher-precision residual would widen both routes; the Cauchy route needs it more.
6. **Rows of a fresh-check ledger.** A coordinator that uses (b) has to record each draw: the vector digest and the entropy-source label, in the evidence. Re-draws go in the δ ledger.

## Reproduce

```
cd /home/user/sq0/implementation/harness
python3 -m pytest -q tests/test_linsolve_amortized.py tests/test_prob_invnorm.py
```

Scratch scripts for the tables are not committed (`rates.py`, `tightness.py`, `zero_fail.py`, `gauss_vs_cauchy.py`, `timing.py`; local path omitted); the parent may move them into `sq0h/experiments/`.
