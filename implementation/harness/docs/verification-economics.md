# Verification economics for linear solves: cheaper methods at equivalent guarantees

- **File:** `implementation/harness/docs/verification-economics.md`
- **Date:** 2026-12-02, workstream exp-framework (economics-literature sub-task)
- **Answers:** owner decision D-exp-framework-04 and its amendment 1 (`architecture/decisions/D-exp-framework-04-verification-economics.md`), and the plan in `evidence/reports/2026-11-30-exp-framework-1.md` §6.
- **Status:** research note. No code was written and no measurement was logged.
  - One scratch sanity check was run (§3.6.3). It is labelled indicative and is not committed.
  - Every proof marked `[reasoned]` is this note's own and is unreviewed. Formal should review them before anything relies on them.
- **Companion:** `docs/amortized-and-probabilistic.md`, written in parallel by another exp-framework sub-agent. It implements two of the candidates below: amortization (`sq0h/verifiers/linsolve_amortized.py`) and a Cauchy-projection probabilistic bound on ‖A⁻¹‖∞ (`sq0h/verifiers/prob_invnorm.py`). This note cites that document where they overlap, and does not repeat its measurements.

**What this note fixes:**
- the rule for comparing two verification methods (§1);
- for each candidate method: the statement it establishes, its cost, its determinism, what it needs from the producer, and the experiment that would measure it (§3);
- the experiments ranked (§5);
- the one limits-register candidate that survives the vehicle rule (§6).

**What it leaves free:** implementations, and the choice among the proposals to formal in §7. Those changes are formal's to make (D-exp-framework-04, "Consequences").

**Prototype limits:**
- Cost figures for methods not built here are operation counts or published timings. Published timings come from other vehicles (MATLAB/INTLAB, C with vendor BLAS, 2002–2013 hardware), so they are vehicle data too, not limits.
- Several sources were reachable only in part (§8).

**Evidence tags** follow the repository rule:
- `[source: …]` means read this session in a primary source or an author or institutional copy, named in §8 with its URL, the access step that yielded it, and the first 16 hex digits of its SHA-256;
- `[computed]` names the script;
- `[measured]` gives the command or the record id;
- `[reasoned]` means the argument is given here;
- `[unverified]` marks everything else.

---

## 0. Findings in brief

1. **The 1.6–1124× ratios are almost all vehicle cost.**
   - The Python certified backward check spends 64–106 ns per matrix entry. A compiled loop needs about a dozen vector operations per entry `[computed from M-exp-framework-0027, 0055; reasoned for the compiled count]`.
   - The θ enclosure spends 32 ns per term at n = 512 `[computed from M-exp-framework-0029]`.
   - For the O(n²) routes, the method's cost falls like 1/n relative to the O(n³) solve `[reasoned]`. The literature reports BLAS-based certified *forward* verification at 5–9× an LU decomposition `[source: Rump 2010 Table 10.5; Ogita–Rump–Oishi 2005 Table 5.4]`.
2. **Reproducible summation is compatible with BA64's arithmetic but not with Rule 7.1 as written.**
   - ReproBLAS needs only round-to-nearest (any tie-breaking) and gradual underflow `[source: EECS-2016-121 §1 goal 1, §3]`. That is exactly the environment Rule 7.1 item 7 requires.
   - Its result is a reproducible approximation, not an upper bound. An upper bound needs its a priori error term added in BA64 (§3.2.2).
   - The result is bit-identical across orders, so a "reproducible-summation profile" keeps verdict determinism. It needs a new profile identifier, because its bits differ from the canonical order's `[reasoned]`.
3. **Determinism can come from exactness instead of from a fixed order.** Three mechanisms give a bound that depends only on the multiset of terms:
   - correctly rounded upward sums (`UpSum`, built from RN operations only `[source: Rump–Ogita–Oishi 2008 Part II §7]`);
   - exact slice products (the Ozaki scheme `[source: Ootomo et al. 2024 §2.3]`);
   - integer accumulation.

   Each lets blocked, threaded or vendor kernels produce bit-identical bounds `[reasoned]`.
4. **The fast verified solvers of Rump, Oishi and Ogita are sound for any order of execution, but not bit-reproducible.**
   - Their published costs: 2/3·n³ beyond the LU for the a priori LU method `[source: Oishi–Rump 2002 §4, abstract]`; measured 5.0–5.6× LU (RN only) and 7.0–8.4× LU (directed rounding) `[source: Ogita–Rump–Oishi 2005 Table 5.4]`; 6.4–7.7× Gaussian elimination for Algorithm 10.7, on which INTLAB's `verifylss` is based `[source: Rump 2010 §10.5, Table 10.5]`.
   - Their bits vary with the BLAS. Their soundness rests on hypotheses about the BLAS (classical inner products, honoured rounding modes) that are not checked at run time.
   - The fastest variant, the a priori LU bound, is sound only if the factors really are a floating-point LU's output. Fed a producer's factors, its *soundness* depends on producer evidence `[reasoned]`.
5. **A randomized forward bound costs O(r n²) given any approximate factorization, and its soundness does not depend on that factorization.** It gives `prob.abs` with an explicit δ.
   - **Already built.** The companion's Cauchy-projection route bounds ‖A⁻¹‖∞ with an exact discretization and is `modelled` only through its randomness hypothesis. Its forward ε is 4–11× looser than the certified one `[source: docs/amortized-and-probabilistic.md (b)]`.
   - **What this note adds:**
     - a Gaussian 2-norm variant (Proposition R1, `[reasoned]`);
     - a correction step, the form of Rump–Ogita 2006 eq. (6) `[source]`, that multiplies the probabilistic norm bound only by a second-order residual (Corollary R2, §3.6.3). It applies unchanged to the companion's ∞-norm bound. On a scratch check it brought the forward bound to within 4 digits of the true error.
   - **Comparisons.** For a requirement that accepts `prob.abs`, it is a cheaper alternative to the certified O(n³) route. Against the modelled condition-estimate route, neither statement implies the other (§3.6.5).
6. **Amortization:** the O(n³) part of the certified forward route depends on A and R only.
   - Across k right-hand sides, refinement iterates (VI-O2) or a sequence of nearby matrices, each further certified forward bound costs O(n²) `[reasoned]`.
   - Only the final refinement iterate needs a certified bound, unless one is needed in flight (VI-O1) `[reasoned from uncertainty Theorem 6.1]`.
7. **Limits register.** One candidate survives the vehicle rule. It is an adversary argument that any verifier of a finite forward bound must read Θ(n²) input entries (§6, LC-1, `[reasoned]`). It shows the residual check is asymptotically optimal, and that sampling-based checks cannot give tensor-granularity bounds. It says nothing about whether certified forward bounds need more than O(n²) work. That question (L4/L7) stays open, and X1 stays withdrawn.

---

## 1. The comparison rule

### 1.1 What must match

Two methods are compared on cost only when they establish the same **statement** (D-exp-framework-04):
- `sense` (forward, backward);
- `kind` (`abs`, `abs.interval`, `prob.abs`, …);
- `norm`;
- `gran`;
- `derivation`;
- for `prob.*` kinds, a matched δ.

This note tracks two more properties. Both are part of the guarantee a consumer gets:
- **Determinism class:**
  - **D0:** bit-identical bound and verdict across conforming implementations. Rule 7.1 requires this for every computed bound and satisfaction check `[source: uncertainty.md §7, Rule 7.1 and "Determinism", ws/formal @ 09f4922]`.
  - **D1:** bit-identical given a committed seed and a bit-specified sampler. The verdict is a random variable over seeds.
  - **D2:** sound for every order of execution, but the bits, and so a verdict near its threshold, vary between implementations. Rule 7.1 already notes this case for "a verifier that computes its own R" `[source: ibid.]`.
- **Assurance:**
  - whether soundness or only applicability rests on producer-supplied evidence (amendment 1);
  - which hypotheses are not checked at run time. `certified` requires every hypothesis to be checked at run time `[source: uncertainty.md §4; verifier-interface SPEC.md §2]`.

A deterministic bound (δ = 0) implies a `prob.abs` bound at every δ `[reasoned: P(true) = 1]`. So a certified `abs` method is a legitimate competitor for a requirement stated as `prob.abs(ε, δ)`. The converse does not hold. A `modelled` bound states no δ, so it cannot be matched to any δ `[reasoned]`.

### 1.2 The baselines (this harness, verifier 0.2.0)

| id | method | statement | derivation | cost order |
|---|---|---|---|---|
| B1 | `residual-rigal-gaches` | backward, `abs` (ε_A, ε_b), ∞-induced (`max`), `tensor` | certified | O(n²) |
| B2 | `residual-approx-inverse` | forward, `abs`, `max`, `tensor` | certified | O(n³) |
| B3 | `residual-condition-estimate` | forward, `abs`, `max`, `tensor` | modelled | O(n²) given LU |

`[source: sq0h/verifiers/linsolve.py module docstring; verifier-interface SPEC.md §4]`. All are D0. B2 is D0 once R is fixed by the evidence (uncertainty.md §6.3 "R travels with the evidence").

### 1.3 Method cost and vehicle cost

- **Method cost:** operation counts and memory traffic in a stated machine model.
- **Vehicle cost:** interpreter dispatch, temporaries, layout and strides, missing SIMD or threads.

Every ratio below says which it is. A ratio to "the solve" means the LU-based solve on a comparable vehicle: a compiled verifier against LAPACK, both single-threaded or both multi-threaded.

---

## 2. Where today's cost goes (Python vehicle)

**Measured.** Paired median ratios, verifier time over solve time, with 95% CI, from `python3 -m sq0h.run experiments/linsolve-cost.json`, sq0h 0.1.0, single-threaded BLAS `[measured: M-exp-framework-0004…0060]`:

| n | B1 rg | B2 R computed by the verifier | B2 R from evidence | B3 producer LU | B3 verifier LU |
|---|---|---|---|---|---|
| 32 | 19.4 [18.4, 21.0] | 76.1 [73.9, 80.6] | 74.0 [72.2, 78.2] | 14.2 [13.4, 15.3] | 15.2 [14.3, 15.7] |
| 128 | 12.2 [11.2, 12.4] | 372 [353, 380] | 368 [339, 376] | 9.1 [8.5, 9.3] | 9.3 [8.8, 9.6] |
| 512 | 4.46 [4.37, 4.55] | 1124 [1087, 1140] | 1115 [1089, 1175] | 3.16 [3.06, 3.31] | 4.21 [4.10, 4.38] |
| 2048 | 1.68 [1.43, 1.92] | — | — | 1.27 [0.96, 1.38] | 2.07 [1.71, 2.54] |
| 4096 (noisy) | 1.62 [1.52, 1.67] | — | — | 1.06 [1.02, 1.14] | 2.03 [1.97, 2.10] |

**Per-element costs** `[computed from the records: median verifier time divided by n² or n³]`:
- **B1 at n = 512:** 16.7 ms over 262,144 entries is 64 ns per entry (M-exp-framework-0027).
- **B1 at n = 4096:** 1.77 s over 16.8 M entries is 106 ns per entry (M-exp-framework-0055, noisy).
- **B2's θ at n = 512:** 4.25 s over 1.34·10⁸ terms is 32 ns per term (M-exp-framework-0029).
- **The LAPACK solve** runs at about 24 GFLOP/s at n = 512 (3.76 ms for about 9.0·10⁷ flops, M-exp-framework-0025). At n = 4096 it runs at about 41 GFLOP/s (1.12 s, M-exp-framework-0053, noisy).

**Attribution** `[reasoned from sq0h/ba64.py; not profiled]`:
- **B1.** `residual_norm_bound_inf` runs one numpy call per column, `A[:, j]` with stride 8n bytes on a C-ordered matrix, and allocates several temporaries per column (`vmul_up`, `vadd_up`, `np.nextafter`, `np.where`). That is several full passes of strided memory traffic per entry, and a cache-line fetch per element.
  - A compiled row-major kernel does about 12 vector operations per entry: RN product and sum for r̂; product, add and two `nextUp`s for |A||x̂|.
  - With 2 SSE2 lanes at an assumed 3 instructions per cycle and 2.3 GHz, that is about 0.2 ms at n = 512 and 15 ms at n = 4096. Against the solves above, that is about 0.06× and 0.013× `[reasoned estimate]`.
- **B2.** `theta_inf_up` builds an n × n outer product per k and makes about eight full n × n array passes per k. That is O(n³) memory traffic where a register-tiled kernel has O(n³/b).
- **Conclusion.** The method gap between B1 (O(n²)) and the solve (O(n³)) is real and favours the verifier. The Python vehicle hides it below n ≈ 4096.

---

## 3. Candidates

Each subsection gives:
- (a) the statement established;
- (b) the cost: asymptotic order and constants;
- (c) determinism;
- (d) what it needs from the producer, and the assurance trade-off;
- (e) the experiment.

### 3.1 C1: compiled canonical BA64 (same method, better vehicle)

**(a) Statement.** Identical to B1–B3 and bit-identical. The kernel computes the same operations in the same order. A compiled kernel is in the working tree (`sq0h/native/ba64_native.c`, WIP, unreviewed). It runs SSE2 with 2 lanes, one thread, `-ffp-contract=off`, and its build rejects any FMA or x87 instruction `[source: its header comment]`.

**(b) Cost** `[reasoned]`:
- **B1 and the residual bound:** about 10–12 vector operations per matrix entry. The Dot2 residual is about 34 n² flops, against about 7 n² for the binary64 route `[source: docs/residual-dot2.md §7.3]`.
- **θ for B2:** each of the n³ terms costs one RN product, the `nextUp` and `nextDown` of it, two RN additions, and a `nextUp`/`nextDown` of each sum. That is about 19–20 vector operations per term, counting about 4 integer or logic operations per `nextUp`/`nextDown`. LU costs about n³/3 FMAs, which LAPACK ran here at about 24 GFLOP/s at n = 512 (§2).
  - **SSE2, 2 lanes, as built:** about 10 instructions per term. At an assumed 3 instructions per cycle and 2.3 GHz that is about 0.7·10⁹ terms/s, or about 0.2 s for n = 512. Against the 3.76 ms solve, about 50× (range 30–100×).
  - **8-lane vectors without FMA:** about 10–30× `[reasoned estimates, not measured; consistent with X1's "tens of times"]`.
  - If the verifier computes R itself, add about 2n³ flops, roughly 3× the LU. Formal's rule carries R in the evidence instead.
- **Vectorisation and threads.** θ has n² independent sums of length n each. Rule 7.1 fixes the order within a sum, not across sums, so all of them can advance together in SIMD lanes and threads `[reasoned from Rule 7.1 item 3]`.
  - Cache blocking also stays possible. Keep each C tile in registers and run k over panels in increasing order, so every sum still runs k = 1..n in order `[reasoned]`.
  - So canonical order is no parallelism barrier for the n × n quantities. It is one only for a *single* long sum, for example a dot product split across nodes.

**(c) Determinism.** D0 `[source: Rule 7.1, "Determinism"]`.

**(d) Producer.** As for B1–B3. Nothing changes.

**(e) Experiment.** E1 (§5).

### 3.2 C2: determinism by exactness — reproducible summation profiles

**3.2.1 What ReproBLAS guarantees.**
- **Reproducibility.** It defines reproducibility as bitwise-identical results across runs, "independent of the order of summation" `[source: EECS-2016-121 abstract]`. It needs one read-only pass, or one reduction in parallel, and a 6-word accumulator in double precision by default (K = 3 folds, bin width W = 40) `[source: ibid. abstract, §1 goals 4–6, §6.9]`.
- **Arithmetic assumed.** "We only use binary arithmetic (any precision) with the default round-to-nearest-even rounding mode", and "rounding mode 'to nearest' (no specific tie breaking behavior is required) and gradual underflow". A variant handles abrupt underflow. At most 2⁶⁴ summands in double `[source: ibid. §1 goal 1, §3]`. The deposit uses an integer or-bit operation `[source: ibid. §6.3, §8.1]`.
- **Error bound.** From §1 goal 2, eq. (1.1), with ε = 2⁻⁵³ `[source]`:

  `|S − Σxⱼ| ≤ n·2⁻⁸⁰·max|xⱼ| + 7ε·|Σxⱼ|`

  Theorem 6.11, eq. (6.27), gives a computable form in terms of the returned Y. Its first term is `n·max(2^{W(1−K)}·max|xⱼ|, 2^{emin−2})` and its second is a constant of about 7ε times |Y| `[source: ibid. §6.9; the exact constant should be re-read in the TOMS version, DOI 10.1145/3389360, which was not reached (§8)]`.
- **Cost** `[source: ibid. §8.1, Intel Core i7-2600, against MKL]`. Each element costs 3K − 2 = 7 additions, 1 multiplication and K = 3 or-bit operations. Measured slowdowns:

  | routine | slowdown | conditions |
  |---|---|---|
  | `rddot` against `ddot` | 3.3–4.2× | n ≥ 1024 |
  | `rdgemv` against `dgemv`, non-transposed | 5.7–7.7× | |
  | `rdgemv`, transposed | 2.43× | |
  | `rdgemm` against `dgemm` | 12.6× | `rdgemm` at 47.1% of its peak |

**3.2.2 Is it compatible with BA64, and what would an upper bound look like?**
- **Arithmetic: compatible.** Rule 7.1 item 7 already requires RN-even with gradual underflow and probes for it. ReproBLAS needs no directed rounding `[reasoned from the two sources]`.
- **Directed rounding: not directly.** Y is an approximation of either sign of error. An upper bound must add the a priori error term. For a sum `S = Σᵢ tᵢ` of binary64 terms tᵢ, each produced elementwise as Rule 7.1 defines it (for example `tᵢ = up(|aᵢ||xᵢ|)`):

  ```
  Y   = ReproSum_{K,W}(t)                      # bit-identical for any order (ReproBLAS)
  M   = max |t_i|                              # exact, order-independent
  E   = n·max(2^{W(1−K)}·M, 2^{emin−2}) + c_ε·|Y|   # Theorem 6.11 (6.27); c_ε ≈ 7ε entered as RU
  upper(S) = up(Y + E↑),   lower(S) = down(Y − E↑)
  ```

  Here E↑ is E evaluated in BA64 canonical order. Its terms are non-negative, n ≤ 2⁵³ is exact and the powers of two are exact.
  - `upper` is a function of the multiset of terms and of (K, W), so it is bit-identical across orders, blockings and thread counts (D0).
  - It is sound wherever Theorem 6.11 holds `[reasoned]`.
- **Canonical-order determinism: not compatible.** The bits differ from BA64 profile 1, so formal's conformance vectors do not apply. This would be a second profile. Rule 7.1 names profiles by identifier ("Contracts name the profile by this identifier"), so the mechanism exists `[source: Rule 7.1 preamble]`. The profile identifier must pin K, W, the data type and the conversion algorithm.
- **Tightness.** For non-negative terms, the canonical up-sum's worst-case error grows to about 2(n − 1)·u·Σt, because each `up` adds up to about 2u relative `[reasoned]`. The profile's worst-case error is n·2⁻⁸⁰·max t + 7ε·Σt, with ε = u = 2⁻⁵³. For n ≥ 5 the profile's worst-case bound is the smaller `[reasoned from (1.1); worst cases, not typical errors]`.

**3.2.3 Correctly rounded sums: the tightest D0 option.**
- **The algorithm.** Rump, Ogita and Oishi give `DownSum` and its counterpart, which return `resD = max{f ∈ F : f ≤ s}` and `resU = min{f ∈ F : s ≤ f}` for `s = Σpᵢ`. Their only operations are RN additions, subtractions and multiplications in working precision `[source: RuOgOi Part II, abstract and §7, Alg. 7.1]`.
- **A profile from it.** "Every sum's upper bound is RU(Σtᵢ) of the exact sum" (or `nextUp(RN(Σtᵢ))`, which keeps Rule 7.1's deliberate one-ulp looseness).
  - The value is unique by definition, so any algorithm, order or parallelism that returns it gives the same bits (D0). Soundness is immediate (RU ≥ the exact sum) `[reasoned]`.
- **Cost.**
  - `AccSum`'s time is "proportional to the logarithm of the condition number" `[source: Part II §1]`. The rounded-to-nearest `NearSum` costs about 2× `AccSum` for small condition numbers `[source: Part II §9]`.
  - Most BA64 upper bounds are sums of non-negative magnitudes, whose condition number Σ|p|/|Σp| is 1 `[reasoned]`. That is `AccSum`'s best case.
  - The θ enclosure (δᵢⱼ − (RA)ᵢⱼ, with cancellation) is not that case.
  - Absolute timings of `AccSum` against a plain sum are in Part I, which was not read `[unverified]`.
- **The trade-off.** ReproBLAS notes that correctly rounded approaches need a long accumulator or several passes, which violates its one-pass goal `[source: EECS-2016-121 §1]`. That is the trade between §3.2.2 and §3.2.3.

**3.2.4 Exact matrix products (Ozaki scheme) for θ.**
- **The scheme.** The Ozaki scheme splits A and B into slices A⁽ⁱ⁾, B⁽ʲ⁾ such that "the rounding error does not occur in the computation of the inner product between each" slice pair, "even on low-precision computing units". It sums the slice products in high precision, and "can leverage the GEMM implementations that are highly optimized … Intel MKL and NVIDIA cuBLAS" `[source: Ootomo, Ozaki et al., arXiv:2306.11975v4 §2.3, §2.3.2]`.
  - The bits per slice are `α = ⌊(−log₂ u_acc − log₂ k)/2⌋` `[source: ibid. eq. (3)]`. For binary64 accumulation and k = 1000 that is ⌊(53 − 9.97)/2⌋ = 21 bits `[computed by hand]`.
  - On integer units (INT8 × INT8 → INT32) the scheme computes double-precision products "faster than cuBLAS" on consumer GPUs. The paper analyses the absence of INT32 overflow `[source: ibid. abstract, §3, partly read]`.
- **Why exact slice products are deterministic** `[reasoned]`:
  - An exact product does not depend on summation order or FMA use, so every classical (inner-product) GEMM, blocked or threaded, returns the same bits for each slice product.
  - Integer accumulation without overflow is exact by associativity, whatever the algorithm.
  - Summing the s² slice products per entry in a fixed order with `up`/`down`, or exactly with §3.2.3, gives a D0 enclosure of (RA)ᵢⱼ. It is tighter than the canonical n-term enclosure: s² roundings per entry instead of n.
- **Cost** `[reasoned]`:
  - With 21-bit slices, 53-bit significands need s = 3 slices when the entries of a row share one exponent, and more as the exponent spread grows.
  - An exact product then needs about 9–16 GEMMs. A dropped tail must be bounded.
  - At GEMM efficiency, with an LU costing about a third of a GEMM `[source: Rump 2010 §10.5, "The cost of Gaussian elimination is one third of one real matrix multiplication"]`, θ costs about 27–48 LU-equivalents. That is of the same order as C1, but it runs on any vendor GEMM, multi-threaded.
- **The hypothesis.** The GEMM must compute classical inner products. A Strassen-like GEMM can break the exactness of the slice products `[reasoned]`, and Oishi–Rump already exclude Strassen for their bounds `[source: Oishi–Rump 2002 §2]`.
  - A *floating-point* vendor GEMM gives no run-time check of this hypothesis. An integer GEMM needs none as long as no overflow occurs `[reasoned]`.
- **Source gap.** The original paper (Ozaki, Ogita, Oishi, Rump, Numer. Algor. 59, 2012) was downloaded from TUHH, but its text could not be extracted (font encoding), so it was not read `[unverified]`.

**3.2.5 What C2 would change, and at what assurance cost.**
- **No change to the statement.** C2 keeps sense, kind, norm, granularity and derivation, and keeps D0 within the profile. Magnitudes get tighter.
- **New proof dependency.** The profile's soundness rests on a more complex proof (ReproBLAS Theorem 6.11, `UpSum`'s correctness, or the Ozaki exactness condition) than `nextUp(RN(·)) ≥ z`. A defect in that proof or its implementation is a common cause across every check that uses the profile (D31's `δ_defect`).
- **New library dependency.** If producers use the same library (ReproBLAS, an Ozaki-scheme GEMM), it is a shared dependency under D-ref-impl-01. Independence must then be derived for the fault model, not assumed.
- **Verdicts across profiles.** Two checkers on different profiles can disagree near a threshold, both soundly. The coordinator must pin the profile per check.

**(c)** D0. **(d)** Nothing from the producer. **(e)** E6 (§5).

### 3.3 C3: the fast verified solvers of Rump, Oishi and Ogita

| Method (source) | Statement | Reported cost | Determinism | Producer evidence | Unchecked hypotheses |
|---|---|---|---|---|---|
| R-based: Alg. 3.1–3.2 of Oishi–Rump 2002; Alg. 4.1 of Ogita–Rump–Oishi 2005 (directed rounding) | forward, `abs`, ∞, tensor: `‖A⁻¹b − x̃‖∞ ≤ ‖R(Ax̃ − b)‖∞/(1 − ‖RA − I‖∞)` | 6n³ flops, "a factor 9 to Gaussian elimination" `[source: OiRu02 §3]`; with R from an LU, 16/3 n³, ratio 8; measured **7.0–8.4×** LU, n = 500–4000 `[source: OgRuOi 2005 §4, Table 5.4]` | D2: sound "independent of the order of execution", so BLAS can be used `[source: OiRu02 §2]` | R, or an LU to build it: **applicability only** `[reasoned]` | the BLAS honours the switched rounding mode, and is not Strassen `[source: OiRu02 §2]` |
| `verifylss` (INTLAB), Algorithm 10.7 | componentwise enclosure: `abs.interval`, element (stronger than B2) | expected 9× (point) or 12× (interval); measured **6.4–7.7×** (point), 8.2–10.4× (interval), n = 100–2000 `[source: Rump 2010 §10.5, Table 10.5]` | D2 | none (R computed) | as above |
| RN only: Alg. 4.5 of Ogita–Rump–Oishi 2005 | forward, `abs`, ∞ | 10/3 n³, ratio 5; measured **5.0–5.6×** LU `[source: Table 5.4]`. Bounds about 10⁴ looser than Alg. 4.1; fails for cond ≳ 10¹¹ at n = 1000 `[source: Tables 5.1–5.3]` | D2: the a priori dot-product bound is "independent of the order of execution" `[source: §2, Lemma 2.6]` | R: applicability only | classical BLAS; behaviour under FMA not stated in the sections read `[unverified]` |
| a posteriori LU: Alg. 3.3–3.5 of Oishi–Rump 2002 | forward, `abs`, ∞ | 17/3 n³ beyond the LU `[source: OiRu02 §3]` | D2 | L, U, X_L, X_U: **applicability only**; any approximations, bounds rigorous `[reasoned]` | as R-based |
| a priori LU: Prop. 4.3 of Oishi–Rump 2002 | forward, `abs`, ∞ | "2/3 n³ flops computational cost for the verification step, the same as for the LU decomposition" `[source: OiRu02 abstract, §4]` | D2 | L, U and X_L, X_U must be the **actual floating-point outputs** of some Gaussian elimination and substitution (Thm. 4.1, 4.2): **soundness** `[reasoned]` | that the factorization ran as an IEEE GE variant; not checkable a posteriori without O(n³) |
| SPD "super-fast" (Rump–Ogita 2006, Alg. 3.1) | componentwise, `abs.interval`; positive definiteness proved | total about equal to a Cholesky solve; flop ratios 1.04–2.17 on the Harwell–Boeing matrices, except NOS2 (94); 56–326 for the tridiagonal model problem, where Cholesky itself costs under 6n flops `[source: RuOg05 §4, Tables 4.1–4.4; the "ratio" is a flop-count ratio including Dot2 residual iterations]` | D2 | none: the verifier's **own** Cholesky of A − 2αI must run to completion | "barring overflow and underflow" `[source: Thm. 3.2]`, so it is not certified as stated: underflow needs a term or a check |

Two more published data points:
- **`LssErrBnd`.** Rump's later dense solver runs at "about 6 to 7" times `A\b` with extra-precise residual corrections, "about 5" without, against a theoretical 9 `[source: Ru12a §8]`.
- **Vehicle effects at a fixed statement.** The same interval matrix product costs 11.3–23.6× a floating-point product with traditional code, and 3.1–3.8× in midpoint-radius form on BLAS `[source: Rump 2010 §9.1, Table 9.2, real × interval]`. The implementation, not the statement, moved the constant by up to about 7.5× `[computed by hand from that table: 23.6/3.14]`.

**What these results establish** `[reasoned]`:
1. **Certified forward verification of dense systems costs a small constant times the LU on BLAS vehicles: about 1× (SPD) to 9×.** The 1124× in §2 is not a method constant.
2. **None of these is D0.** Each verdict depends on the BLAS's bits. Rule 7.1 also forbids hardware directed rounding for BA64 bounds ("Implementations with hardware directed rounding MUST still use the formula above") `[source]`. So the setround methods do not conform as written.
   - Adopting them would mean giving up verdict reproducibility, or rebuilding them on C2's exact products.
   - Re-verification (the re-verify set, verifier SPEC §5) then may not reproduce an earlier verdict.
3. **Every BLAS-based method assumes something about the third-party BLAS** (classical algorithm, rounding mode honoured, no Strassen) that is not checked at run time. Under uncertainty.md §4, a hypothesis that is not checked caps `certified`, unless the verifier pins and audits its own kernel.
   - Rump's Theorem 2.1 even assumes that two GEMM calls use "the same order of execution" `[source: Rump 2012, Fast interval matrix multiplication, Thm. 2.1, Remark 1]`.
   - A vendor BLAS is also a dependency shared with LAPACK-based producers (D-ref-impl-01).
4. **The cheapest method (a priori LU, 2/3·n³) is also the one whose soundness rests on the provenance of the factors.**
   - Given a producer's factors, it is unsound whenever those factors are not genuine output: corruption, a transient fault, a malicious producer.
   - Even with the verifier's own factorization, a transient arithmetic fault during the factorization can make it unsound silently. An a posteriori check would catch that.
   - Under a fault model that includes transient faults in the verifier's host, this route is weaker than the a posteriori ones `[reasoned]`.

**(e)** E4 (corrupted evidence for the a priori route) and E7 (SPD), §5.

### 3.4 C4: error-free transformations and accurate dot products

- **Built.** `sq0h/verifiers/residual_dot2.py` computes the residual with Ogita–Rump–Oishi TwoSum and TwoProduct, under this session's Theorem D1 `[source: docs/residual-dot2.md]`.
  - The statements are unchanged. The two certified pairs are at an equivalent guarantee; the modelled pair is not (residual-dot2 §7.2).
  - Bound ratios, binary64 over dot2: median 20.2 at n = 8, 41.3 at n = 32 and 103.4 at n = 128.
  - The certified backward bound comes to 1.00× the true backward error at n = 8 `[source: ibid. §7.2, measured there]`.
  - Method cost: about 34 n² flops against about 7 n². In the Python vehicle it is 1.7–3.1× the binary64 route `[source: ibid. §7.3, indicative]`.
- **Cheaper still.** With a hardware FMA, TwoProduct costs 2 flops, and Dot2 drops to about 10 n². The error term is unique, so the bits are identical. Rule 7.1's blanket "no FMA" would need an exception for operations whose result is proven exact `[source: ibid. §7.3, §9]`.
- **Tighter for the same order of cost.** The forward route's remaining slack is ‖A⁻¹‖‖r‖ against ‖A⁻¹r‖ `[source: ibid. §7.2]`. The sharper form `‖R(Ax̃ − b)‖∞/(1 − ‖RA − I‖∞)` `[source: OiRu02 eq. (4), Alg. 3.2; uncertainty.md §6.3 citing Rump 2010 Thm 10.2]` costs only O(n²) more once θ is known:
  - Dot2 gives a componentwise residual enclosure `|rᵢ − r̂ᵢ| ≤ errᵢ`;
  - then `|R r| ≤ |R r̂| + |R|·err`, computed upward.

  Formal allows this form for exact inputs `[source: uncertainty.md §6.3]`. It is not built. E5 measures it.
- **K-fold and correctly rounded dot products** (`AccSum`/`AccDot` families) exist `[source: RuOgOi Part II abstract]`. At n = 8 Dot2 already reaches the true backward error, so they matter only for extreme cancellation `[reasoned]`.

### 3.5 C5: amortization across right-hand sides, iterates and nearby matrices (VI-O2)

**Built for right-hand sides.** `linsolve_amortized.check_many` is bit-identical per column to separate checks, and refinement iterates can be passed as columns `[source: docs/amortized-and-probabilistic.md (a), which cites its 46 tests]`. This section adds the nearby-matrix case, the final-iterate rule and the cache-keying rule.

**(a) Statement.** Identical to B2, and to the sharper form. θ and ‖R‖ depend on (A, R) only `[source: uncertainty.md §6.3; ba64.inv_norm_bound_inf_up]`.

**(b) Cost** `[reasoned]`:
- **Right-hand sides.** For k right-hand sides, θ once (O(n³)) plus k × O(n²): a residual, plus R r̂ for the sharper form. The producer pays the LU once plus k × 2n² for triangular solves.
  - As k grows, the per-rhs ratio tends to (34 + about 6)/2 ≈ 20× in operation count with the Dot2 residual, and about (7 + 6)/2 ≈ 6× with the binary64 residual. That is a constant, not a growing factor.
- **Refinement iterates (VI-O2).**
  - Theorem 6.1 is a posteriori, so only the iterate that is returned needs a certified bound. Intermediate iterates need one only for in-flight monitoring (VI-O1) `[reasoned from uncertainty.md §6.3, "uses only x̂ and the data"; §6.4 "Theorem 6.1 bounds the final iterate a posteriori whatever path produced it"]`.
  - A "cheap residual update" `r_{k+1} = r_k − A d_k` costs O(n²), as recomputing does. A rigorous enclosure carried this way widens at every step, so recomputing with Dot2 is no dearer and tighter.
  - The refinement's own residual is producer evidence. Using it for soundness would rest the bound on the producer's claim. It may decide *when* to check (applicability), not *what* is certified.
- **Nearby matrices.** For a matrix A′ that differs from a verified A, the perturbation lemma inside Theorem 6.1 gives `‖A′⁻¹‖ ≤ N/(1 − N‖A′ − A‖)` from the base bound N `[source: uncertainty.md §6.3 proof step 3]`. So each new matrix in a slowly changing sequence (Newton steps, time steps) gets a certified forward bound for O(n²): an upward ‖A′ − A‖∞ and Theorem 6.1. It stays applicable while N‖A′ − A‖ < 1.

**(c) Determinism.** D0, because the amortized bound is the same computation as the unamortized one.

**(d) Cache and assurance** `[reasoned]`:
- The cache of θ must be keyed by the data itself. The verifier should compare the A and R it holds byte for byte with the cached copies, which costs O(n²), the order of the residual.
- A digest supplied by another party authenticates nothing (owner rule; uncertainty Definition 4.3 item 2).
- A digest the verifier computes itself makes a false hit depend on a SHA-256 collision. That is a cryptographic assumption, and a byte comparison avoids it.
- No soundness rests on the producer.

**(e)** E2 (§5).

### 3.6 C6: randomized checks

**3.6.1 Freivalds.**
- **The check.** To test AB = C, draw r uniform in {0,1}ⁿ and compare A(Br) with Cr, in O(n²).
- **Error bound.** If D = AB − C ≠ 0, then P(Dr = 0) ≤ 1/2 `[reasoned]`:
  - take a row d of D with dⱼ ≠ 0;
  - conditioned on the other coordinates of r, at most one of the two values of rⱼ makes d·r = 0.
- **Source.** The original paper, Freivalds 1977/1979, was not read `[unverified]`.
- **Use for linear solves.** Freivalds' check is for exact arithmetic. For a linear solve, Ax̂ = b is already checked deterministically in O(n²) by the residual. The costly part is ‖A⁻¹‖, a norm, not an equality.
  - In floating point, Freivalds turns into randomized *norm* estimation: `‖B‖ ≤ c·maxᵢ‖Bωᵢ‖` with a stated failure probability (§3.6.2). B can be I − RA (a claimed inverse), PA − LU (claimed factors), or A⁻¹ itself (§3.6.3).

**3.6.2 Randomized norm bounds.**
- **HMT Lemma 4.1** `[source: Halko, Martinsson, Tropp, arXiv:0909.4061 §4.3]`. "Let B be a real m × n matrix. Fix a positive integer r and a real number α > 1. Draw an independent family {ω⁽ⁱ⁾ : i = 1, 2, …, r} of standard Gaussian vectors. Then ‖B‖ ≤ α √(2/π) maxᵢ ‖Bω⁽ⁱ⁾‖ except with probability α^(−r)." The norm is spectral.
  - The proof appears in Woolfe, Liberty, Rokhlin and Tygert 2008, §3.4, which was not read `[unverified]`.
  - A one-line argument suffices: ‖Bω‖ ≥ σ₁|⟨v₁, ω⟩|, and P(|g| < t) ≤ t√(2/π) for g ~ N(0,1), because the density is at most 1/√(2π) `[reasoned]`.
  - HMT say their methods "are inspired by work of Dixon" `[source: ibid.]`. Dixon 1983 itself was not read (paywalled, not open access per OpenAlex) `[unverified]`.
- **Gudmundsson–Kenney–Laub small-sample estimators** give two-sided Frobenius-norm estimates. Their bound carries a rank factor r that makes it "very pessimistic" for large rank. Gratton and Titley-Peloquin prove rank-free bounds in terms of the stable rank `[source: Gratton & Titley-Peloquin 2018, SIMAX 39(2), §1–3 and eq. (2.3)]`. The GKL paper itself was not read `[unverified]`.
Same text with the scratch-script citation written as `[computed: scratch script rand_bound_sanity.py, not committed, indicative]` (local path omitted); the rest of the line unchanged.

**3.6.3 A randomized forward bound for linear solves (proposed).**

**Proposition R1** `[reasoned]`.
- **Setting.** Let A ∈ ℝⁿˣⁿ, α > 1 and c = α√(2/π). Let ω₁, …, ω_r be independent standard Gaussian vectors, drawn independently of A.
- **Inputs from anywhere.** Let z₁, …, z_r be any vectors. They may depend on the ωᵢ and on untrusted evidence, for example the producer's LU.
- **Rigorous quantities.** ρᵢ ≥ ‖Azᵢ − ωᵢ‖₂ and ζ ≥ maxᵢ‖zᵢ‖₂, both computed rigorously (BA64).
- **Claim.** If c·maxᵢρᵢ < 1, then, except with probability at most α^(−r) over the ωᵢ, A is nonsingular and

  `‖A⁻¹‖₂ ≤ M := c·ζ / (1 − c·maxᵢρᵢ)`.

*Proof.*
1. *A singular.* Take a unit u ⊥ range(A). Then ρᵢ ≥ |⟨u, Azᵢ − ωᵢ⟩| = |⟨u, ωᵢ⟩|, and these are independent N(0,1). The check passes only if |⟨u, ωᵢ⟩| < 1/c for every i. That has probability at most ((1/c)√(2/π))^r = α^(−r).
2. *A nonsingular.* Lemma 4.1 with B = A⁻¹ gives the event E = {‖A⁻¹‖ ≤ c·maxᵢ‖A⁻¹ωᵢ‖}, with P(E) ≥ 1 − α^(−r).
3. Since A⁻¹ωᵢ = zᵢ − A⁻¹(Azᵢ − ωᵢ), we have ‖A⁻¹ωᵢ‖ ≤ ζ + ‖A⁻¹‖ρᵢ.
4. On E, therefore, ‖A⁻¹‖ ≤ c(ζ + ‖A⁻¹‖·maxρᵢ), which rearranges to the claim. E depends on A and the ωᵢ only, so no choice of the zᵢ can make it fail. ∎

**Corollary R2 (forward bound, exact inputs)** `[reasoned]`. Let z be any vector, and let s ≥ ‖b − Ax̂ − Az‖₂ be computed rigorously, for example by a Dot2 residual of [A A]·[x̂; z]. On the event of R1,

`‖x̂ − x*‖∞ ≤ ‖z‖∞ + M·s`,

because x* − x̂ = A⁻¹r = z + A⁻¹(r − Az).
- **The form is Rump and Ogita's, with a probabilistic norm bound in place of their certified λ_min bound.** Their (6) is `|A⁻¹b − x̃| ≤ |ỹ| + ‖A⁻¹‖₂‖b − Ax̃ − Aỹ‖₂ e` (they cite Ogita, Oishi and Ushiro 2003). They use a certified lower bound on λ_min for SPD A `[source: RuOg05 §3, eq. (6)]`. Rump's dense algorithm likewise encloses the difference x* − x̃ rather than x* `[source: Rump 2010 §10.5, eq. (10.14)]`.
- **The ∞-norm variant.** With an ∞-norm bound N ≥ ‖A⁻¹‖∞, for example the companion's Cauchy-projection N `[source: docs/amortized-and-probabilistic.md (b)]`, the same step gives `‖x̂ − x*‖∞ ≤ ‖z‖∞ + N·‖b − Ax̂ − Az‖∞` with no norm conversion `[reasoned]`.
  - That route now applies Theorem 6.1 with N directly, so its ε inherits N's 4–11× overestimate.
  - With the correction step, the overestimate moves to a second-order term. That costs one more solve and one doubled-precision residual.
- **Inexact inputs.** Theorem 6.1 applies with the 2-norm bound M and ‖ΔA‖₂ ≤ √n‖ΔA‖∞.
- **Tightness.** M multiplies only the second-order quantity s. Its overestimate, c·‖A⁻¹ω‖ against ‖A⁻¹‖, up to about c√(stable rank), barely matters.
- **Scratch check.** 40 random systems, n = 12, r = 3, α = 10, with mpmath references.
  - M ≥ ‖A⁻¹‖₂ held in 40 of 40 (one-sided 95% CP lower bound on the rate about 0.93).
  - M/‖A⁻¹‖₂ ranged from 3.35 to 24.0.
  - The forward bound over the true error was 1.0000 (min, median and max to 4 digits) `[computed: same scratch script; this checks the algebra on one generator, not the implementation or the probability]`.

**Assessment against the five questions:**
- **(a) Statement.** Forward, `prob.abs` with δ = α^(−r) (plus any other δ, by R-PROB), `max`, `tensor`. Examples: r = 9 with α = 10 gives δ = 10⁻⁹ and c ≈ 7.98; r = 30 with α = 2 also gives δ ≈ 10⁻⁹, with c ≈ 1.60 `[computed by hand]`.
  - The derivation is `modelled` today, for three reasons:
    - **Sampler gap.** The lemma is for ideal Gaussians. A floating-point sampler draws from a discrete distribution. An anti-concentration bound for the actual sampler must be proved; a bounded-support alternative such as Rademacher needs its own small-ball lemma.
      - The companion closes the analogous gap for Cauchy vectors. It uses exact rejection sampling from dyadic boxes, with a rigorous discretization term D `[source: docs/amortized-and-probabilistic.md (b), step 5]`.
      - This favours building the correction step on that route rather than on a Gaussian R1.
    - **The randomness hypothesis.** Uniform bits, independent of A, is a computational assumption about the entropy source. It cannot be checked at run time, which caps the derivation at `modelled` under uncertainty.md §4 `[source: same document, "Why modelled"]`.
    - **Rule 3.1 for the seed.** The seed must be drawn after (A, b, x̂) are fixed, independently of them and by the coordinator, committed before the check, and accounted by R-SELECT on retry `[source: uncertainty.md §3, Rule 3.1]`. If the party that controls A knows the ωᵢ in advance, it can choose A to defeat E. The companion demonstrates the related failure, vectors chosen after A is seen, which drives the estimate below ‖A⁻¹‖∞/1000 `[source: ibid., "Adaptive validity and independence"]`.
- **(b) Cost** `[reasoned, operation count]`.
  - Per sample: two triangular solves (2n²), plus ρᵢ by the binary64 residual route (about 7n²). Only cρ < 1 is needed, so no Dot2.
  - Plus one correction: z solve (2n²) and a Dot2 residual of the 2n-column system (about 68n²).
  - Total about (9r + 70)·n², or about 150 n² for r = 9: about 225/n of an LU. That is about 0.22× at n = 1024 and 0.055× at n = 4096, given a factorization.
  - Without one, the verifier must factor A at O(n³).
- **(c) Determinism.** D1. The seed must be shared, and the sampler bit-specified.
  - A sampler that calls `log`/`cos` from libm is not bit-reproducible across libm versions `[reasoned]`.
  - numpy's `Generator` streams are not promised stable across versions `[unverified]`.
- **(d) Producer.** An approximate factorization is optional. It is untrusted for soundness and used for **applicability only**: bad factors give large ρ, so the result is inapplicable. Common-cause modes for soundness: none through the factors.
  - The producer can still deny verification by supplying useless factors. The verifier can fall back to factoring A itself.
  - This is the economy amendment 1 asks for: cheap through reuse, with soundness unaffected by the reuse.
- **(e)** E3 (§5).

**3.6.4 A randomized θ (the Freivalds analogue for R)** `[reasoned]`.
- **The bound.** With R from the evidence, compute an enclosure of (I − RA)ωᵢ as ωᵢ − R(Aωᵢ): two mat-vecs with BA64 enclosures, O(n²). Then Lemma 4.1 gives θ₂ ≤ c·maxᵢ‖(I − RA)ωᵢ‖ with probability ≥ 1 − α^(−r).
- **The inverse norm.** ‖A⁻¹‖₂ ≤ ‖R‖₂/(1 − θ₂), with ‖R‖₂ ≤ (‖R‖₁‖R‖∞)^{1/2} certified in O(n²).
- **Cost and trade-off.** This removes the verifier's O(n³) but moves it to the producer, who must form R (about 2n³ flops). R1/R2 avoids that.

**3.6.5 Comparing at matched δ** `[reasoned]`.
- **Against B3 (modelled).** B3 states no δ, and its estimator can underestimate "by an arbitrarily large factor" on some families `[source: uncertainty.md §6.3 table]`. R2 states a δ at the same O(n²) cost given an LU.
  - Formally, neither statement implies the other: `abs` under an unchecked model against `prob.abs` at δ. A cost comparison between them needs a rule from the owner or formal on how the two relate. The companion reaches the same conclusion `[source: docs/amortized-and-probabilistic.md, "Comparison at equivalent guarantees"]`. This note does not claim either is stronger.
  - What does differ is the assurance. B3 with the producer's LU was unsound in 133/3493 and 126/3489 checks under corrupted factors `[source: architecture/proposals/2026-11-30-exp-framework-verifier-evidence-trust.md, revision 2 and 3]`. R2's soundness does not rest on the factors `[reasoned]`.
- **Against B2 (certified, δ = 0).** B2 satisfies every `prob.abs(ε, δ)` requirement. R2 satisfies only those with δ ≥ α^(−r). For such a requirement the costs compare as O(n³) against O(r n²). For a requirement of kind `abs` (deterministic), R2 does not qualify.
- **Against Rump's open problem.** Rump lists as open "a verification algorithm to compute an upper bound for ‖A‖₂ with about 1% accuracy in O(n²) operations", and doubts one exists `[source: Rump 2010 §10.11, Challenge 10.17]`. R1 does not answer it: R1 is probabilistic and loose by the factor c. R2 sidesteps the need, because M enters only a second-order term.

### 3.7 C7: reusing producer evidence (amendment 1)

| Evidence | Method that uses it | Trust role | Common-cause modes opened | Saving | Measured |
|---|---|---|---|---|---|
| R (approximate inverse) | B2 and its sharper form | applicability `[reasoned: a wrong R gives θ ≥ 1]` | denial of verification (useless R) | about 2n³ flops of inversion; in Python only 1124 → 1115× at n = 512, because θ dominates `[measured: M-0030, M-0032]` | unsound 0/2052 and 0/1992 applicable checks (≤ 0.15% one-sided 95%) `[source: evidence-trust proposal rev. 2]`; denial not demonstrated: 0 good answers denied `[source: ibid. rev. 3; review evidence-campaign-design F1]` |
| LU factors | B3 (`dgecon`) | **soundness** (modelled bound) | scaled U, wrong matrix, the faulty solve's own factors | ce_givenLU 3.16 against ce_selfLU 4.21 at n = 512; 1.27 against 2.07 at n = 2048 `[measured: M-0034/0036, M-0050/0052]` | unsound 133/3493 and 126/3489 with producer factors, 0/3493 and 0/3492 with own factors `[source: evidence-trust proposal rev. 3]`. The self route recomputes the producer's factors bit for bit, so it is not independent against method faults `[source: review evidence-campaign-design F5]` |
| LU factors, X_L, X_U | a priori LU (Oishi–Rump Prop. 4.3) | **soundness**: a priori bounds assume genuine GE output `[reasoned]` | any corruption, transient fault or malicious factors | the verifier's own LU (2/3·n³) | none. E4 proposes it |
| LU factors, X_L, X_U | a posteriori LU (Oishi–Rump Alg. 3.3–3.5) | applicability `[reasoned]` | denial | the verifier's LU | none |
| LU factors | R1/R2 randomized | applicability `[reasoned, Proposition R1]` | denial | O(n³) → O(r n²) | none. E3 proposes it |
| Cholesky factor | SPD super-fast | cannot be reused: the theorem needs the verifier's own floating-point execution `[source: RuOg05 Thm. 3.2, "Algorithm 3.1 runs to completion"]` | — | none | — |
| producer's residual r̂, or its FERR | any | **soundness** if used for the bound. FERR is documented as an "estimated" bound `[source: uncertainty.md §6.3 citing dgerfs.f]` | everything the producer got wrong | O(n²) | none. Not recommended |
| refinement history | VI-O2 | applicability only (deciding when to check) | none if kept to that role | the check frequency | none |

**Fault model.** These roles hold under D-ref-impl-01's classes: corrupted producer state, a faulty producer method, a malicious producer. None of them covers arithmetic faults in the verifier's own host, under which every route here is unprotected `[reasoned]`.

---

## 4. Summary of candidates

| id | candidate | statement against the baseline | cost (method) | determinism | soundness rests on producer evidence? |
|---|---|---|---|---|---|
| C1 | compiled canonical BA64 | identical (bits too) | B1 about 0.01–0.06× solve at n ≥ 512; θ about 10–100× LU (8-lane to SSE2) `[reasoned]` | D0 | as B1–B3 |
| C2 | reproducible or correctly rounded profile; Ozaki-exact θ | same form, tighter, new profile | sums 3–4× plain (ReproBLAS dot) `[source]`; θ about 27–48 LU-equivalents on any GEMM `[reasoned]` | D0 within the profile | no |
| C3 | Rump / Oishi / Ogita methods | same form, or stronger (componentwise) | 5–9× LU measured `[source]`; a priori LU 2/3·n³ beyond the LU `[source]` | **D2** | no, except the a priori LU route: **yes** |
| C4 | Dot2 residual (built); sharper form | same, tighter | 34 n² (10 n² with FMA) `[source: residual-dot2]` | D0 | no |
| C5 | amortization | identical | O(n²) per additional rhs, iterate or nearby matrix | D0 | no |
| C6 | randomized: companion's Cauchy N (built); R1; correction step R2 | `prob.abs`, explicit δ; `modelled` | about (9r + 70)·n² given an LU (R1/R2 count) | D1 | no (applicability only) |
| C7 | evidence reuse | depends on the item (§3.7) | see §3.7 | — | per §3.7 |

---

## 5. Experiments to run next, ranked

**Ranking criterion:** expected information about D-exp-framework-04, divided by the cost to run it in this harness.
- All are dry or unit-level until the parent runs logged measurements alone.
- Sample sizes follow the owner's rule: confidence intervals, justified n.
- Cost points use the existing runner: 21 repetitions, with an order-statistic CI on the median paired ratio, as in `experiments/linsolve-cost.json`.

1. **E1: vehicle separation with the compiled kernel (C1).**
   - **What.** Experiment `linsolve_cost` with routes rg, θ-only (R given) and residual bound, `vehicle ∈ {python, native}`; n ∈ {32, 128, 512, 1024, 2048}; single-threaded BLAS for the solve.
   - **Expected.** Native bits equal Python bits on every case. The rg ratio falls roughly like 1/n, below 0.1 at n ≥ 512. θ costs 30–100× LU with SSE2 `[reasoned estimates, §3.1, §2]`.
   - **Falsified by:**
     - any bit mismatch: it is then not the same method;
     - the rg ratio not decreasing with n;
     - θ above 150× at n = 512, which would mean the operation-count model misses memory or latency effects;
     - θ below 10×, which would mean the baseline or the model is off.
2. **E2: amortization (C5).**
   - **What.** k right-hand sides ∈ {1, 8, 64, n}, with the built `linsolve_amortized.check_many`. The companion has indicative single-run timings only `[source: docs/amortized-and-probabilistic.md (a)]`. Plus a refinement sequence that checks only the final iterate. Plus a nearby-matrix sequence A_t = A₀ + t·E with ‖E‖ small, which is not built.
   - **Expected.** The per-rhs verifier cost is O(n²). The asymptotic per-rhs ratio is about 20× (Dot2) or 6× (binary64) of the producer's 2n² solve, in operation count. Amortized bounds are bit-identical to unamortized ones.
   - **Falsified by** per-rhs cost growing faster than n², or any bit difference.
3. **E5: sharper form with a componentwise Dot2 enclosure (C4).**
   - **What.** On linsys-dev-v1 at n = 8, 32, 128, the certified forward bound over the true error, against the current approximate-inverse route. Its median is 6.0 at n = 8 `[source: residual-dot2 §7.2]`.
   - **Expected.** The median falls to about 1–2 for O(n²) extra.
   - **Falsified by** a median that does not fall below 2, or any bound below the mpmath truth.
   - **Sample size.** The 60 dev instances per size, as in residual-dot2. The median CI is indicative (stratified instances).
4. **E3: randomized forward bound with the correction step (C6).** Build the correction step of Corollary R2 on the companion's `prob_invnorm` N, in the ∞-norm. Its sampler and failure-rate tests already exist `[source: docs/amortized-and-probabilistic.md (b)]`. Five parts:
   - **(a) Cost given the producer LU.** Expected about 225/n of an LU by operation count.
   - **(b) Tightness against B2, the uncorrected `prob_invnorm` ε, and the truth on dev sets.** Expected near 1, as in the scratch check, against the uncorrected route's 4–11×. Falsified if the median corrected ε over the true error exceeds 2.
   - **(c) Calibration at a loose δ.** α = 1.5, r = 1, with a rank-one-dominant A⁻¹. N = 2400 gives a CP half-width ≤ 0.02 at p ≈ 0.6. Expected rate about 0.60 (scratch: 0.604). Falsified if the lower CI end exceeds 1/α = 0.667.
   - **(d) Production δ.** α = 10, r = 9, zero-failure campaign. N = 2995 applicable cases bounds the per-case violation rate at ≤ 10⁻³ (one-sided 95%) `[computed: stats.zero_failure_sample_size(1e-3)]`. This measures implementation defects on the tested distribution, not δ. Any violation falsifies the implementation or the proof: the expected count from δ is about 3·10⁻⁶.
   - **(e) Corrupted producer LU** (the existing campaign's fault kinds). Expected 0 unsound, with inapplicability rising with corruption. Falsified by an unsound case.
   - **Prerequisite.** If a Gaussian R1 is built instead, close or cap the sampler gap (§3.6.3) first. The Cauchy route has its discretization term already.
5. **E4: the a priori LU route under corrupted factors (C3, C7).**
   - **What.** Implement Oishi–Rump Prop. 4.3 as an `x-sq0h.` route. Run `linsolve_evidence` v2's fault kinds against it and against the a posteriori LU route (Alg. 3.3). Use producer-state corruption and export-time faults, per review evidence-campaign-design F1/F3: report per fault kind, not pooled.
   - **Expected.** The a priori route is unsound under factor corruption at a measurable rate; the a posteriori route shows 0.
   - **Falsified by** an a priori route never unsound at N ≈ 3500 per kind. Report that only as an upper bound for those kinds.
6. **E6: determinism by exactness (C2).**
   - **What.** Prototype (i) `RU(Σ)` sums for the non-negative BA64 bounds (|A||x̂|, ‖·‖∞), and (ii) Ozaki-exact θ with numpy `matmul` slices.
   - **Bit-identity test.** 1000 random permutations of summation order, and OPENBLAS_NUM_THREADS ∈ {1, 4}. Expected 0 differences for (i) and (ii), while canonical BA64 under permutation is expected to differ: it is order-defined, so permuting changes the definition.
   - **Measurements.** Tightness against canonical BA64, and cost per term.
   - **Falsified by** any bit difference across threads for (ii). That would mean the GEMM is not exact on the slices, a non-classical kernel, and it falsifies the hypothesis of §3.2.4 for that BLAS.
7. **E7: SPD super-fast (C3).**
   - **What.** Rump–Ogita Alg. 3.1 with an added underflow term, on SPD dev instances. Time against `cho_solve`.
   - **Expected.** Total about 1–2× a Cholesky solve on the same vehicle class `[source: RuOg05 Tables 4.2–4.4, flop ratios]`.
   - **Falsified by** a ratio above 5 in a compiled vehicle.
8. **E8: guard-band verdict divergence (D2 methods).**
   - **What.** Run the RN-only a priori method (OgRuOi 2005 Alg. 4.5) under two BLAS thread counts. Count verdict flips near the threshold, with CP intervals.
   - **Why.** It quantifies what giving up D0 costs.
   - **Expected.** Flips are rare but nonzero for claims within a few ulps of the bound.

---

## 6. Limits register

**Withdrawn and not re-proposed.** X1 stays withdrawn.
- Nothing here supports a vehicle-independent constant-factor limit.
- The published 5–9× figures (§3.3) are themselves BLAS-vehicle measurements.

**Candidate LC-1: reading the input is necessary, Θ(n²)** `[reasoned; the proof is this note's own, unreviewed]`.

| | |
|---|---|
| **Category** | Mathematical result (query complexity; holds on every vehicle) |
| **Statement** | Let V be any verifier, deterministic or randomized, for `linalg.solve`. Suppose V returns a forward error bound for x̂ that is valid with failure probability at most δ over V's own randomness on **every** input. Take an input (A, b, x̂) on which every entry of A⁻¹ and of x* = A⁻¹b is nonzero (a generic condition), and on which V returns a finite bound with probability at least q. Then the expected number of input entries V reads on that input is at least (q − δ)(n² + 2n). |
| **Proof** | Fix an entry e that V leaves unread with probability p_e, while still returning a finite bound. (i) On those random tapes, V behaves identically on any input that differs from (A, b, x̂) only in e. (ii) For b_i and x̂_j, moving the entry by Δ moves the true error by an unbounded amount as Δ → ∞. For a_ij, by Sherman–Morrison, A' = A + Δeᵢeⱼᵀ has A'⁻¹b = x* − Δ·x*ⱼ·A⁻¹eᵢ/(1 + Δ(A⁻¹)ⱼᵢ), which is unbounded as Δ → −1/(A⁻¹)ⱼᵢ. (iii) Because the bound is finite on each such tape, a Δ exists that makes the true error exceed it on all but an η-fraction of those tapes. So soundness on the modified input forces p_e ≤ δ + η for every η > 0. Each entry is therefore read with probability at least q − δ. ∎ |
| **What it rules out** | (1) Any verifier asymptotically cheaper than reading A, b and x̂. So the O(n²) residual check (B1) is optimal up to constants. (2) Sampling-based checks (a subset of rows or entries) giving a `tensor` bound at δ smaller than the unread fraction. (3) The same argument applied to a single solution component shows that an `element`-granularity bound for a dense solve needs Θ(n²) reads too. Verifying "only the granule the requirement names" (plan item 7) saves arithmetic, not input reading |
| **What stays open** | Whether certified forward bounds need ω(n²) work (L4, L7). LC-1 is silent on it. Demmel, Diament and Malajovich (2001) is known here only by its abstract (§8). It reduces product-zero testing to computing coarse error bounds in the bit model. Freivalds tests a matrix product for zero in randomized O(n²), so such a reduction cannot give a super-quadratic lower bound against *randomized* bounds. At most it could support a conditional one for deterministic verifiers `[reasoned from the abstract; the theorems were not read]` |
| **Relation** | Complements L4 and L7. It is a floor, not a ceiling. Formal should check the generic-entry condition and the treatment of backward bounds before adoption. For backward bounds the adversary can only force the true backward error up to about ‖Aeⱼ‖/‖A‖, so the analogue holds only for bounds below that |

**Not candidates:**
- **Rump's Challenge 10.17** is an open problem, not a bound `[source: Rump 2010 §10.11]`.
- **Canonical order's sequential depth.** A single canonical sum has a dependency chain of length n. No proof was found that a canonical BA64 sum *cannot* be computed with smaller parallel depth, so this is an observation, not a limit.

---

## 7. Proposals for formal (described only; formal decides)

1. **A second bound-arithmetic profile with determinism by exactness.**
   - **Profile "ba64x".** Every sum's upper (lower) bound is RU (RD) of the exact sum of its terms, each term defined as in Rule 7.1. Implementations are free in order, blocking and threads. Conformance vectors are per profile.
   - **Profile "ba64r" (optional).** The ReproBLAS form of §3.2.2, with K and W pinned.
   - **Both.** State the proof obligations, and require the coordinator to pin the profile per check.
2. **FMA inside proven-exact operations.** Allow FMA where the result is unique and exact: TwoProduct, and Ozaki slice products. That removes about 2.5× from the Dot2 cost (residual-dot2 §9).
3. **The sharper forward form.** Register it as a method, or a flag of `residual-approx-inverse`, for exact inputs (C4).
4. **Trust roles on `needs`, extended.** The evidence-trust proposal is extended by §3.7: the a priori LU route consumes factors with role *soundness*, and the a posteriori and randomized routes with role *applicability*.
5. **VI-O4 (probabilistic verifiers).** Register the corrected probabilistic forward route, on the companion's Cauchy N or a Gaussian R1 once its sampler gap is closed. It needs:
   - δ accounted by R-PROB;
   - the seed drawn by the coordinator after the inputs are fixed (Rule 3.1);
   - a bit-specified sampler for D1.

   The companion's proposals cover the descriptor side: a `prob` block, and a qualifier such as `certified-given-randomness` `[source: docs/amortized-and-probabilistic.md, "Open issues and proposals" 1–2]`.
6. **VI-O2.** Record that only the returned iterate needs certification, and that θ is shareable across right-hand sides and nearby matrices (C5).

---

## 8. Sources

All were fetched on 2026-12-02 into a non-durable scratch directory. "Step" is the open-access waterfall step that yielded the copy. An author or institutional copy may differ from the published version.

| Short name | Citation | Copy read | Step | SHA-256 (16) | Read |
|---|---|---|---|---|---|
| OiRu02 | S. Oishi, S. M. Rump, "Fast verification of solutions of matrix equations", Numer. Math. 90(4):755–773, 2002 | https://www.tuhh.de/ti3/paper/rump/OiRu02.pdf | author (TUHH) | b3bc5fc6ed9ef998 | §1–5 |
| Ru10 | S. M. Rump, "Verification methods: Rigorous results using floating-point arithmetic", Acta Numerica 19:287–449, 2010 | https://www.tuhh.de/ti3/paper/rump/Ru10.pdf | author | 6d4d2eaa2dd40389 | §9.1, §10.5 (Alg. 10.7, Tables 10.5–10.6), §10.11 |
| OgRuOi05 | T. Ogita, S. M. Rump, S. Oishi, "Verified solutions of linear systems without directed rounding", Tech. Rep. 2005-04, ARISE, Waseda University | https://www.tuhh.de/ti3/paper/rump/OgRuOi05z.pdf | author | f14b0d3627821338 | §1–5, Tables 5.1–5.4 |
| RuOg05 | S. M. Rump, T. Ogita, "Super-fast validated solution of linear systems", JCAM 199(2):199–206, 2006 | https://www.tuhh.de/ti3/paper/rump/RuOg05.pdf | author | 1f3af1630b32f04e | all |
| Ru11a | S. M. Rump, "Fast interval matrix multiplication", Numer. Algor. 61(1):1–34, 2012 | https://www.tuhh.de/ti3/paper/rump/Ru11a.pdf | author | 431564c7e0f04103 | abstract, §1–2 (Thm. 2.1, Remarks 1–2) |
| RuOgOi-II | S. M. Rump, T. Ogita, S. Oishi, "Accurate floating-point summation part II", SISC 31(2):1269–1302, 2008 | https://www.tuhh.de/ti3/paper/rump/RuOgOi07II.pdf | author | 944e6820470af4f7 | abstract, §1, §7, parts of §9 |
| Ru12a | S. M. Rump, "Accurate solution of dense linear systems, Part II", JCAM 242:185–212, 2013 | https://www.tuhh.de/ti3/paper/rump/Ru12a.pdf | author | 6cb12ac7c89c76b4 | abstract, §8 (time ratio 6–7 against A\b) |
| ReproBLAS | W. Ahrens, H. D. Nguyen, J. Demmel, "Efficient reproducible floating point summation and BLAS", UCB/EECS-2016-121 | https://www2.eecs.berkeley.edu/Pubs/TechRpts/2016/EECS-2016-121.pdf | institutional tech report | a9d6161b3292d889 | abstract, §1, §3, §6.3, §6.9 (Thm. 6.11), §8.1 |
| HMT | N. Halko, P.-G. Martinsson, J. A. Tropp, "Finding structure with randomness", SIAM Review, 2011, DOI 10.1137/090771806 (per OpenAlex) | https://arxiv.org/pdf/0909.4061 | arXiv | d5d99d95b3d9657d | §4.3 (Lemma 4.1) |
| Ootomo24 | H. Ootomo, K. Ozaki et al., "DGEMM on integer matrix multiplication unit", arXiv:2306.11975v4 | https://arxiv.org/pdf/2306.11975v4 | arXiv | 3368abe5ee7277f8 | abstract, §2.3, parts of §3 |
| GTP18 | S. Gratton, D. Titley-Peloquin, "Improved bounds for small-sample estimation", SIMAX 39(2):922–931, 2018 | https://hal.science/hal-02147979/document | HAL (publisher's version deposited) | f6ab8ceee086c345 | §1–3.1 |

Repository sources:
- `uncertainty.md` (§3, §4, §6.3, §7) and `verifier-interface/SPEC.md` (§2, §4, §7) on `ws/formal` @ 09f4922 (read-only worktree);
- `docs/residual-dot2.md`;
- `architecture/proposals/2026-11-30-exp-framework-verifier-evidence-trust.md`;
- `docs/reviews/evidence-campaign-design.md` (§0);
- `sq0h/ba64.py`, `sq0h/verifiers/linsolve.py`, `sq0h/native/ba64_native.c` (header) and `sq0h/experiments/linsolve_cost.py` (docstring);
- `evidence/measurement-log/exp-framework.jsonl`, records 0001–0060.

**Not reached or not read** (each stays `[unverified]`):

| Source | Waterfall steps tried |
|---|---|
| Demmel, Diament, Malajovich, FoCM 1 (2001) 101–125 | publisher (paywalled); OpenAlex lists CiteSeerX submitted versions; the CiteSeerX document endpoint reset the connection and redirects to web.archive.org, which this tool cannot fetch; Semantic Scholar marks it closed. Known only through formal's reading of the abstract |
| Ahrens, Demmel, Nguyen, ACM TOMS 46(3), 2020, DOI 10.1145/3389360 | not open per OpenAlex; a copy on ethw.org (IEEE Milestones wiki) was not used, because it is neither the author's nor an institution's. The 2016 tech report was read instead |
| Ozaki, Ogita, Oishi, Rump, Numer. Algor. 59 (2012) | TUHH author copy downloaded (a88e235f24da792a); text not extractable (font encoding) |
| Dixon 1983; Gudmundsson, Kenney, Laub 1995 | paywalled; not open per OpenAlex |
| Freivalds 1977/1979; Woolfe et al. 2008 | not sought further. The claims used are proved here, or quoted from HMT |
| Rump–Ogita–Oishi Part I (`AccSum` timings); Mukunoki, Ogita, Ozaki (reproducible Ozaki-scheme BLAS) | not read |

---

## 9. Open issues

1. Proposition R1, Corollary R2 and LC-1 are this note's own proofs, `[reasoned]` and unreviewed. They need formal's review and an adversarial reviewer.
2. R1's sampler gap: ideal Gaussians against a discrete floating-point sampler (§3.6.3).
3. ReproBLAS Theorem 6.11's exact constant must be taken from the TOMS version before a "ba64r" profile is specified.
4. FMA under the a priori bounds of Ru11a and OgRuOi05: not stated in the sections read.
5. All cost constants for C1, C2 and C6 are operation-count estimates. E1, E2, E3 and E6 measure them, and the parent runs the logged measurements.
