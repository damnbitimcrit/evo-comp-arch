# Challenge: "check cheaply" against forward-accuracy requirements

- **File:** `implementation/harness/docs/challenges/check-cheaply-vs-accuracy.md`
- **Scripts:** `implementation/harness/docs/challenges/check-cheaply-vs-accuracy/ddm_reduction.py`, `.../single_rhs_exact.py`
- **Date:** 2026-12-02. Written by a research sub-agent of the exp-framework session, acting as an independent judge.
- **Status:**
  - Research note. Not committed, not logged to the measurement log, not filed in any register.
  - Every proof marked `[reasoned]` is this note's own and has not been reviewed.
  - The reduction in §2.1 is my own construction. As far as I know it is not the one Demmel, Diament and Malajovich use: their theorems were not readable (§1).
- **Question:** is design principle 5, "Check cheaply, refine from where you are. Verification must cost less than the computation it checks", compatible with requirements stated as forward accuracy (uncertainty.md §8) under certified derivation?
- **Inputs read:**
  - the design doc export `c3dfbcc7-ECA.md`, lines 120 and 240;
  - ws/formal @ 09f4922: `architecture/spec/uncertainty.md` §3, §4, §6.3, §6.8, §8, §9; `architecture/contracts/requirement/SPEC.md` §2.1, §2.2, §2.10, §4; `architecture/contracts/verifier-interface/SPEC.md` §4; `architecture/limits-register/proposals/2026-11-30-formal-entries.md` (L4, L7 and the update); `architecture/proposals/2026-11-30-formal-doc-edits.md` (E7, E8, E12–E14); `evidence/reports/2026-11-30-formal-1-citations.json` record C1;
  - ws/wp1 @ fa33e47: `implementation/supervisor/core/patch_policy.c`, `core/include/sq0_pp.h`, `core/policy_v0.txt`, `DESIGN.md` §4, §5, §10;
  - this branch: `implementation/harness/sq0h/verifiers/linsolve.py`, `prob_invnorm.py`, `docs/verification-economics.md`, `docs/residual-dot2.md`, and records M-exp-framework-0025, 0027, 0029, 0030, 0053, 0055 of `evidence/measurement-log/exp-framework.jsonl`.
- **Evidence tags:**
  - `[source: …]` means read this session, cited exactly;
  - `[computed]` names the script and its output;
  - `[measured]` gives the command;
  - `[reasoned]` means the argument is given here;
  - `[unverified]` marks everything else.
- **Reproduce** (from `implementation/harness`; the outputs quoted below were produced by exactly these commands):
  ```
  PYTHONPATH=. python3 docs/challenges/check-cheaply-vs-accuracy/ddm_reduction.py --per-family 100
  PYTHONPATH=. python3 docs/challenges/check-cheaply-vs-accuracy/single_rhs_exact.py --per-family 30
  PYTHONPATH=. python3 docs/challenges/check-cheaply-vs-accuracy/ddm_reduction.py --n 40 --per-family 30
  ```
  Python 3.13.18, numpy 2.5.3, scipy 1.16.3. Fixed seeds (20261202, 20261203), so the runs are deterministic; the N = 120 run was repeated with the final script and its output was identical. Each run takes about 0.5–3 minutes on this host (single-rhs script: 1 min 49 s).

---

## 0. Verdict in brief

**1. Principle 5, read as a universal "must", does not hold as an asymptotic property.**
- **Conditionally** false for linear solves with an uncertain input when the bound must be deterministic, certified and tight. For triangular systems the verifier would cost asymptotically *more* than the solve (item 2).
- **Unconditionally,** for every operation whose computation is linear in its input size (add, multiply, matrix-vector product, conversion, triangular solve), any sound verifier must read the inputs that the certified statement depends on. So it costs at least a constant fraction of the computation, and the principle can hold only by constant factors (§2.7). The strict inequality itself is not refuted.

**2. The conflict is precise, and conditional. Three properties can hold together only if an open problem resolves favourably:**
- (i) a **deterministic, sound** forward bound (certified, δ = 0);
- (ii) the bound is **tight within a factor F and applicable on every input**: it never answers `unknown` just because the instance is hard;
- (iii) it costs **Õ(n²)**.

Holding all three for a triangular solve whose right-hand side carries an `abs` bound would give a deterministic Õ(n²) verifier for matrix products. That problem is open, and even a nondeterministic Õ(n²) verifier is open `[source: Künnemann 2018, §1]` (§2).

**3. The barrier does not cover three things:**
- **Randomized certification.** Freivalds' test escapes it. The harness's randomized route was sound on every instance on which the deterministic estimator failed (§2.6).
- **Exact inputs with one right-hand side.** The reduction does not apply. A cheap deterministic route (one solve, one comparison solve, the harness's Dot2 residual) gave a certified bound equal to the exact error on every reduction family and on random triangular matrices. It fails, by 10³ to 10²¹, where the cheap norm bound is exponentially loose (`upper_ones`, `near_ones`, N = 60–120): there it needs residuals in more than doubled precision, and its cost grows. Whether a deterministic Õ(N²) tight route exists for every triangular matrix is open (§2.5).
- **Backward error,** which is certified exactly in O(n²).

**4. None of the doc's three "cheap checks" certifies what the requirement means at less arithmetic cost than the computation:**

| Check | What it certifies | Cheaper than the computation? |
|---|---|---|
| Linear-solve residual | Backward error | Yes |
| Batched draft-token check | Distribution equality "within hardware numerics", relative to the target model | No: it *is* the target model's computation and adds 11–63% arithmetic `[source: Leviathan et al. Table 1]` |
| Patch "length and policy check" | Conformance to a syntactic allowlist | Yes, but nothing at run time certifies that the patched program is correct (§3) |

**5. What must give.** The cheapest coherent option is to give up *deterministic* certification, not forward accuracy and not the principle's intent. That means a derivation class for bounds whose only unchecked hypothesis is verifier randomness the producer cannot predict.

Today the specification files both of the following as `modelled`:
- that randomized route;
- the O(n²) condition estimate, which this note shows is unsound on structured inputs: its norm estimate was low by up to 1,090×, and the bounds it returned (after its safety factor of 10) were as low as 1/109 of the true worst-case error.

So the derivation lattice cannot tell apart the one cheap route that is sound on every input, with probability 1 − δ over coins the producer cannot predict (hypothesis H-RAND), from one that is not (§4).

**6. Harness defect, confirmed and not mitigated.** The 0.2.0 near-singularity guard on `residual-condition-estimate` computes κ̂ from the same estimator it is meant to protect.
- On the `hidden_lo` family it refused 0 of 100 instances, while 61 of 100 were unsound by up to 15.8×.
- No instance in that family exceeded the guard's limit even with the *true* κ (§2.6, §6 F4).

**7. Limits register.** No unconditional super-quadratic lower bound exists to file. I draft two entries instead (§5):
- an **open question with a conditional barrier**, which replaces L7's framing;
- an **unconditional input-reading result** for linear-cost operations, which generalizes verification-economics LC-1.

---

## 1. The primary source: what could be read

**Access record (open-access waterfall, steps tried 2026-12-02):**

| Step | Where | Result |
|---|---|---|
| 0 | Springer landing page `link.springer.com/article/10.1007/s10208001004` | HTTP 429, then a JavaScript "Client Challenge" page. A bot block: not bypassed |
| 1 | arXiv API, author `Malajovich` | DDM is not among the listed entries. Related: math/9904128, math/9904129 (no DDM citation inside) |
| 1 | Malajovich's homepage (`labma.ufrj.br/~gregorio/`) | 404; `im.ufrj.br` 403 |
| 1 | Demmel's homepage; Berkeley EECS tech-report search for "Diament" | No link to the paper on the homepage; the search URL tried returned 404 |
| 2 | Unpaywall API | `is_oa: false`, `oa_status: closed`, no OA locations |
| 2 | OpenAlex | closed; two CiteSeerX locations (10.1.1.23.8699, 10.1.1.94.8252) |
| 2 | CiteSeerX | 301 to `web.archive.org`; the archive fetch is reset by the proxy (also recorded as blocked in the waterfall protocol on `ws/prior-art`) |
| 2 | Internet Archive availability API | Snapshots exist for the LABMA homepage (2023-05-28) but not for the CiteSeerX PDFs; snapshot fetch blocked |
| 2 | Semantic Scholar | `openAccessPdf.status: CLOSED`; abstract elided by publisher |
| 5 | zbMATH Open API (Zbl 0997.65074) | Review text read directly (below) |
| 6 | Secondary restatements by an author and by Rump | Read directly (below) |

**Verdict on the source: partly.** The theorems, their "technical assumptions" and the precise meaning of "coarse" remain unread. Four texts were read:

- **Abstract, via formal's transcription** (citations record C1). I could not reach the Springer page myself, so this is secondary for me `[source: ws/formal evidence/reports/2026-11-30-formal-1-citations.json C1, transcribing the Springer page]`:
  [Abstract not reproduced; see the cited source. In short: under technical assumptions, even a coarse error bound for a triangular solve costs at least as much as testing whether a matrix product is zero.]
- **zbMATH review, read directly** `[source: api.zbmath.org, document Zbl 0997.65074, reviewer F. Uhlig]`:
  [Review text not reproduced; see the cited zbMATH entry.]
- **Rump, Acta Numerica 2010, §10.2, read directly** `[source: tuhh.de/ti3/paper/rump/Ru10.pdf, sha256 6d4d2eaa2dd40389…, pdftotext lines 2133–2141]`:
  > "there is strong evidence that a reliable condition estimator costs as much as a reliable computation of A−1. In fact Demmel, Diament and Malajovich (2001) have shown that reliably computing a bound for ‖A−1‖ has at least the cost of testing whether the product of two n × n matrices is zero, which in turn is believed to actually cost as much as computing the product."
- **Demmel et al., ACM TOMS 32(2) 2006, p. 350, read directly** `[source: people.eecs.berkeley.edu/~wkahan/p325-demmel.pdf, sha256 d4ba9212ad88cac4…]`:
  > "in Demmel et al. [2001], it was essentially shown that any condition estimator that costs asymptotically less than linear equation solving must have counterexamples … The results in Demmel et al. [2001] are not for floating-point computation … but show that mathematically guaranteed error bounds at asymptotically negligible cost may not exist."

**Discrepancies, recorded without resolving them:**
- The zbMATH reviewer calls the cost equivalence a *conjecture*. The abstract claims a *proof* relative to zero-testing, with zero-testing ≈ matrix multiplication only conjectured. Rump says "shown". An author (TOMS) says "essentially shown" and "may not exist".
- My reading, consistent with all four: proved as a reduction from zero-testing, conditional for anything stronger `[reasoned]`.

**Errors this exposes in formal's L7** `[source: formal-entries.md L7]`:
- L7 "Stays open" lists "Structured matrices (triangular, …) can have cheaper certified bounds". DDM's hardness statement is *about* triangular systems.
  - Cheap certified bounds for triangular systems do exist, for example the comparison-matrix bound of §2.5. They must be loose by about the gap factor on some inputs, and that is exactly DDM's point.
  - I measured that looseness: the bound is exactly 2^{N−1} against a true norm of 2 on `I + strict-upper-ones` for N = 10, 30, 60 `[computed: ddm_reduction.py]`, and it is loose by 6.8·10³–1.6·10⁴ on the `zero` family.
- "Coarse" in the abstract is quantified (a factor 2^{δk+τ(n)}). It does not mean "any finite bound". L7 and uncertainty.md §6.3 paraphrase it as if any bound were hard.

---

## 2. When is certifying a forward bound provably no cheaper than solving? (question 2)

### 2.1 A reduction from zero-testing a matrix product (my construction)

**Proposition 1** `[reasoned; closed form computed]`. Let A, B ∈ ℤ^{n×n}, s > 0, and let

`T(s) = [[I, sA, 0], [0, I, sB], [0, 0, I]]`.

This is unit upper triangular of order N = 3n. Then

`T(s)⁻¹ = [[I, −sA, s²AB], [0, I, −sB], [0, 0, I]]`.

*Proof.* Multiply out. Block row 1 gives `[I, −sA + sA, s²AB − s·A·sB] = [I, 0, 0]`. Block row 2 gives `[0, I, −sB + sB]`. ∎ The closed form was checked against exact back-substitution in rationals on 5 random 12 × 12 cases `[computed: ddm_reduction.py, first output line]`.

Let `m = max(‖A‖∞, ‖B‖∞)`. Then:
- if AB = 0: `‖T⁻¹‖∞ ≤ 1 + s·m`;
- if AB ≠ 0: some integer entry of AB is at least 1 in magnitude, so `‖T⁻¹‖∞ ≥ s²`.

With `s > F(m + 1) + 1`, a value U with `‖T⁻¹‖∞ ≤ U ≤ F‖T⁻¹‖∞` decides AB = 0: AB = 0 iff `U ≤ F(1 + sm)`.

**Proposition 2: the same thing in ECA's terms** `[reasoned]`.
- Take `linalg.solve` with Â = T(s) exact, b̂ = 0 carrying an `abs` bound ε_b > 0 (max norm), and the candidate x̂ = 0. That candidate is the exact solution for the data used, so r = 0.
- The reference is x* = T⁻¹b* for an unknown b* with ‖b* − b̂‖∞ ≤ ε_b (uncertainty Definition 1.2).
- The worst-case forward error over the ball is exactly `ε_b‖T⁻¹‖∞`. It is attained by `b* = ε_b·sign(row i* of T⁻¹)`.
- A sound bound therefore satisfies E ≥ ε_b‖T⁻¹‖∞.
- So any verifier that is sound, never returns `unknown` on this family, and is loose by at most F decides AB = 0 at the cost of one verification plus O(n²) work to build T(s).
- This is uncertainty Theorem 6.1 with ε_A = 0 and r = 0. Its bound `‖Â⁻¹‖ε_b` is exactly the worst case here. A forward requirement on a solve with an uncertain right-hand side is a condition-number problem, not a residual problem.

**Representability.**
- If A and B have entries of at most k bits and s is a power of two, every entry of T(s) is an integer of at most k + log₂ s bits. That is exact in binary64 while k + log₂ s ≤ 53.
- The reduction therefore covers binary64 verifiers running in the word RAM, for moderate F. For example, with F = 64, n = 20 and 0/±1 matrices, s = 2^11 to 2^13 `[computed]`.
- This sits uneasily with the TOMS remark that DDM's results "are not for floating-point computation". Perhaps their theorems are asymptotic in the bitsize k, which a fixed format cannot grow. I could not check this `[unverified]`.

### 2.2 Exact conditions under which the barrier holds

The barrier applies to a verifier V only if **all** of the following hold:
1. **Deterministic,** or nondeterministic with a certificate that a deterministic checker verifies. Randomized verifiers escape (§2.3).
2. **Sound** on every input: it never returns a bound below the true worst-case error.
3. **F-tight and applicable** on every instance of the family. A verifier that answers `unknown` whenever ‖T⁻¹‖ is large escapes; the harness's condition-estimate route refused all 100 `plain` instances `[computed]`.
4. **Worst case over inputs.** On random Gaussian matrices, every route here is accurate.
5. **The input is uncertain** (ε_b > 0 or ε_A > 0). With exact inputs and a single right-hand side the reduction yields only "is ABv = 0 for one v", which is two O(n²) matrix-vector products. That is no hardness (§2.5).
6. **Model:** word RAM, or the bit model, with entries representable as in §2.1. Not unit-cost arithmetic on unbounded integers: there Korec and Wiedermann verify integer matrix products deterministically in O(n²), "using the unrealistic assumption that integers of bit length Õ(n) can be multiplied in constant time" `[source: Künnemann, arXiv:1806.09189v1 §1.4; Korec–Wiedermann itself not read]`.

Under these conditions, a V that runs in time t(N) gives a deterministic zero-tester for n × n products in time t(3n) + O(n²). AB = C reduces to `[A, −C]·[B; I] = 0`, so it also gives a matrix-product verifier `[reasoned]`.

### 2.3 What is known about the problem it reduces from

- **Deterministic.** "A Õ(n²)-time deterministic algorithm for matrix product verification remains elusive." Whether matrix multiplication can be done in nondeterministic Õ(n²) time, with any certificate, is the open question of the cited paper `[source: Künnemann, arXiv:1806.09189v1, §1, sha256 ae173e5e1f990406…]`.
- **Randomized.** Freivalds' test runs in O(n²) with error at most 1/2 per trial `[source: same §1, describing Freivalds; Freivalds 1977 not read]`. Hence:
  - (a) the reduction gives **no** lower bound against randomized verifiers;
  - (b) it gives no lower bound beyond Ω(n²) for deterministic ones either, unless deterministic product verification is super-quadratic, which is open `[reasoned]`.
- **Whether ω = 2** is open `[source: Künnemann §1]`. If ω = 2, even the "as hard as multiplication" conjecture leaves only n^{2+o(1)}.

### 2.4 Triangular systems against dense systems

| | Computation | Deterministic tight certification (conditional) | Consequence for principle 5 |
|---|---|---|---|
| Triangular, uncertain input | N² flops | ≥ deterministic product verification of size N/3: no known Õ(N²) algorithm | The verifier is asymptotically **more** expensive than the solve, *if* deterministic product verification is super-quadratic |
| Dense, uncertain input | O(n³) by LU, O(n^ω) asymptotically | ≥ product verification. Known certified routes are O(n³): 5–9× LU published `[source: via verification-economics §3.3]` | No asymptotic saving, *if* zero-testing costs as much as multiplication (conjecture) |
| Any, exact inputs, one rhs | as above | not covered by this reduction (§2.5) | open |

Every arithmetic count here is `[reasoned]`. The cost ratios are method counts, not vehicle timings.

### 2.5 What escapes, and what that costs

**Randomized certification.** A forward bound that holds with probability ≥ 1 − δ over the verifier's own random bits, for every input.
- Built in the harness: `x-sq0h.residual-cauchy-invnorm`, O(r n²) given any factorization, whose soundness does not depend on that factorization `[source: sq0h/verifiers/prob_invnorm.py docstring]`.
- Proposed: R1/R2 `[source: verification-economics §3.6.3]`.
- Neither contradicts the barrier, by §2.3(a).
- Price:
  - δ > 0, which the requirement contract's default ρ = 1 forbids `[source: requirement SPEC §2.2]`;
  - a seed the producer cannot predict (uncertainty Rule 3.1);
  - bounds 3–46× looser than the certified O(n³) route on these families `[computed]`;
  - determinism class D1 instead of D0;
  - derivation capped at `modelled` by the unchecked hypothesis H-RAND `[source: prob_invnorm.py docstring]`.

**Exact inputs, one right-hand side.** The reduction does not apply. With ε_b = 0 and an exact candidate, the condition-estimate route returns ε ≈ 0: the largest value over the 252 of 400 instances where it was applicable was 3.6·10⁻³¹⁵, the residual's underflow term `[computed]`. The obvious deterministic route, which I tested, is:

`z₀ = fl(T⁻¹r)`, then corrections `zₖ`, and `bound = ‖Σ zⱼ‖ + ‖⟨T⟩⁻¹‖·‖r − T Σzⱼ‖`.

- It is sound for every triangular T, because `|T⁻¹| ≤ ⟨T⟩⁻¹` (Ostrowski). `⟨T⟩⁻¹e` costs one back-substitution with nonnegative terms, so upward rounding gives a rigorous bound `[reasoned; Ostrowski's comparison theorem recalled, not re-read: unverified]`.
- Two residual treatments were tested. (a) **Exact residuals** (rationals): this shows what the route can reach with unlimited residual precision, and it is *not* conservative for an implementation, because a true residual of 0 gives a radius of 0. (b) **The harness's Dot2 residual bound** (`sq0h.verifiers.residual_dot2`, Theorem D1) on the stacked system `[T … T]·[x̂; z₀; …]` (the Corollary R2 form): a real binary64 enclosure, whose radius is nonzero even when the true residual is 0.

`single_rhs_exact.py --per-family 30`, (a) exact residuals, ratio of bound to exact error `[computed]`:

| Family | ‖⟨T⟩⁻¹‖∞ (median) | k = 0 | k = 1 | k = 2 | k = 3 | k = 4 |
|---|---|---|---|---|---|---|
| `zero`, `plain`, `hidden`, `hidden_lo`, `rand_tri` (N = 60, 30 each, with and without a 10⁻⁶ perturbation of x̂) | 10⁶–10¹¹ | 1.00 | 1.00 | | | |
| `upper_ones` N = 60/120/240 | 5.8·10¹⁷ / 6.7·10³⁵ / 8.8·10⁷¹ | 1.00: an artifact of exact residuals (the correction is computed exactly, so the residual and its radius are 0); with Dot2 it is not tight, see (b) | | | | |
| `near_ones` N = 60, staggered corrections | 5.8·10¹⁷ | 414 | 1.00 | | | |
| `near_ones` N = 120, staggered | 6.7·10³⁵ | 8·10²⁰ | 1.2·10⁶ | 1.00 | | |
| `near_ones` N = 240, staggered | 8.8·10⁷¹ | 1.4·10⁵⁷ | 1.7·10⁴² | 3.2·10²⁷ | 4.0·10¹² | 1.00 |
| `near_ones` N = 240, corrections stored in binary64 | 8.8·10⁷¹ | 1.4·10⁵⁷ | 2.0·10⁵⁶ (stalls at every k ≤ 6) | | | |

(b) Dot2 residual bound, same seeds, ratio of bound to exact error, min–max over the cases `[computed]`:

| Family | x̂ = binary64 solve: k = 0 | k = 1 | x̂ perturbed by 10⁻⁶: k = 0 | k = 1 |
|---|---|---|---|---|
| `zero`, `plain`, `hidden`, `hidden_lo`, `rand_tri` (N = 60, 30 each) | 1.00 | 1.00 | 1.00 | 1.00 |
| `upper_ones` N = 60 (3) | 1.3·10³–2.1·10³ | 2.2·10³–3.3·10³ | 1.00 | 1.00 |
| `upper_ones` N = 120 (3) | 2.3·10²¹–4.9·10²¹ | 3.6·10²¹–8.6·10²¹ | 2.2·10¹²–2.4·10¹² | 3.5·10¹²–3.9·10¹² |
| `near_ones` N = 60 (3) | 1.5·10³–4.7·10³ | 2.3·10³–7.7·10³ | 304–349 | 1.00 |
| `near_ones` N = 120 (3) | 3.3·10²¹–6.4·10²¹ | 5.3·10²¹–1.1·10²² | 5.2·10²⁰–7.3·10²⁰ | 4.4·10¹²–8.4·10¹² |

Every bound in (a) and (b) was asserted to be at least the exact error.

**Reading.**
- With a real Dot2 enclosure the route is tight (ratio 1.00 to three digits) at about the cost of two triangular solves, one comparison solve and one Dot2 residual of a 2N-column system, on every reduction family and on random triangular matrices. The cost is a few times the solve, not less than it (F3).
- It breaks where the cheap certified norm bound is exponentially loose (`upper_ones`, `near_ones`: ‖T⁻¹‖ ≈ 2, ‖⟨T⟩⁻¹‖ ≈ 2^{N−1}). The Dot2 radius, about n²u² times the row scale, is multiplied by ‖⟨T⟩⁻¹‖, and a second correction does not help because the radius is a floor. At N = 120 the bound is 10¹²–10²² times the error.
- In exact arithmetic (a), staggered corrections gain about 15 decimal digits each and need about log₂‖⟨T⟩⁻¹‖/50 of them. An implementation would need K-fold residuals with K growing like N/50, so its cost grows faster than N², the cost of the solve. Corrections stored in binary64 stall at about `‖⟨T⟩⁻¹‖·u·‖T‖‖z‖`.

So the **barrier of §2.1 is confined to uncertain inputs**, which narrows formal's L4/L7 framing (it treats forward certification of a solve as needing ‖A⁻¹‖ in general). But this is an open question, not a refutation of the conflict for exact inputs. The cheap deterministic route tested here is tight only where a cheap certified norm bound is not too loose, and whether a deterministic Õ(N²) tight route exists for *every* triangular T with exact inputs is open.

For dense A with exact inputs there is a different obstacle. The cheap routes need factors, and untrusted factors turn the problem into certifying PA ≈ LU, which is matrix-product verification again `[reasoned]`.

**Well-conditioned classes.**
- On the reduction's instances `κ∞(T) ≈ (s m)² ≈ F² m⁴`.
- In binary64, requests with κ ≤ 1/u = 2^{53} can therefore host zero-testing instances up to about m ≈ (2^{53}/F²)^{1/4}: about 9,700 for F = 1 and 6,900 for F = 2 with 0/1 matrices `[computed by hand]`.
- At fixed precision and fixed accuracy targets, κ is bounded, so the *asymptotic* barrier disappears. At practical sizes it is real.
- A promise "κ ≤ K" known in advance gives a trivial bound K/‖A‖, but that promise is what needs certifying.

**Structured classes with a checkable structure.**
- Triangular M-matrices: ⟨T⟩ = T, so the comparison bound is exact, O(N²), certified `[reasoned]`.
- Strictly diagonally dominant matrices: Varah's bound, O(n²) `[unverified: Varah 1975 not read]`.
- SPD: a certified λ_min needs a Cholesky, O(n³) `[source: via verification-economics §3.7]`.

**Backward error.** It is certified exactly in O(n²) by Rigal–Gaches, and the backward composition rule adds the input bounds at no extra order `[source: uncertainty.md Thm 6.2 and "Backward bounds and uncertain inputs"]`. It is cheap because it is a different statement: turning it into accuracy needs κ, which is the hard part.

### 2.6 Experiment E1: the harness's verifiers on the reduction

`ddm_reduction.py`: n = 20 (N = 60), F = 64, ε_b = 1, x̂ = 0 exact for b̂ = 0, δ = 10⁻⁶, r = 16, 100 instances per family.

**Families.**
- `zero`: AB = 0 with |A||B| ≠ 0.
- `plain`: random 0/±1 entries.
- `hidden`: AB = c wᵀ, placed where the deterministic probes of a Hager–Higham estimator cancel. c ⟂ e, c ⟂ Higham's alternating vector, w ⟂ e, and a large positive row v of B fixes the sign probe. This design is `[reasoned]`, then `[measured]`.
- `hidden_lo`: the same, with s only 8(m + 1). It is large enough for the estimator's miss to exceed its safety factor, but does not separate F.

The randomized verifier's bits come from SHAKE-256 seeded from a public constant fixed before the instances were generated. That makes the seed independent of A by construction for this experiment. It is **not** Rule 3.1 compliance: the seed was not committed per run and not drawn by a coordinator.

Unsound = the returned ε is below the exact worst case ε_b‖T⁻¹‖∞. CP95 = two-sided Clopper–Pearson 95% interval.

| Family | Route (harness id / derivation / cost) | Applicable | Unsound [CP95] | Wrong AB = 0 decision | ε / worst case: min, median, max |
|---|---|---|---|---|---|
| `zero` | `residual-condition-estimate` (dgecon × 10) / modelled / O(N²) | 100 | 0 [0, .036] | 0 | 4.44, 10, 10 |
| | comparison matrix / certified / O(N²) | 100 | 0 | **100** [.964, 1] | 6.8e3, 8.2e3, 1.6e4 |
| | `x-sq0h.residual-cauchy-invnorm` / modelled (H-RAND) / O(rN²) | 100 | 0 | 0 | 3.56, 9.03, 31.6 |
| | `residual-approx-inverse` / certified / O(N³) | 100 | 0 | 0 | 1, 1, 1 |
| `plain` | condition estimate | **0** (all refused: n u κ̂ ≥ 2⁻⁷) | — | — | — |
| | comparison | 100 | 0 | 0 | 2.9, 3.56, 4.52 |
| | randomized | 100 | 0 | 0 | 4.15, 8.72, 45.7 |
| | approx. inverse | 100 | 0 | 0 | 1, 1, 1 |
| `hidden` | condition estimate | 52 (48 refused) | **52 [.932, 1]** | **52** | 0.009, 0.031, 0.034 |
| | comparison | 100 | 0 | 0 | 1, 1, 1 |
| | randomized | 100 | 0 [0, .036] | 0 | 2.98, 7.21, 19.8 |
| | approx. inverse | 100 | 0 | 0 | 1, 1, 1 |
| `hidden_lo` | condition estimate | 100 (0 refused) | **61 [.507, .706]** | n/a | 0.063, 0.254, 10 |
| | comparison | 100 | 0 | n/a | 1, 1, 1 |
| | randomized | 100 | 0 [0, .036] | n/a | 3.04, 7.49, 35.4 |
| | approx. inverse | 100 | 0 | n/a | 1, 1, 1 |

**Estimator detail.** dgecon's estimate is below ‖T⁻¹‖∞ by:
- 298–1090× on `hidden` (100 of 100);
- median 39×, maximum 158×, on `hidden_lo`;
- at most 2.25× on `zero`.

**The guard.** The 0.2.0 guard, which refuses when n u κ̂ ≥ 2⁻⁷, was bypassed on 52/100 `hidden` instances whose *true* n u κ exceeds the limit. On `hidden_lo` it refused none while 61 were unsound, and no instance there exceeded the limit with the true κ either. So the guard is not what failed: the estimate it reads is the problem `[computed]`.

**The same failure with exact inputs.** Take b̂ = 0 and x̂ = −T⁻¹e_j for a column j where ABe_j ≠ 0. The residual is exactly e_j and nothing is uncertain. The condition-estimate route was unsound on 52/52 applicable (`hidden`) and 61/100 (`hidden_lo`). The randomized and approximate-inverse routes: 0/100 each `[computed]`. This shows the **modelled route's** failure. It is not evidence for the barrier (§2.2 item 5).

**At n = 40** (N = 120, 30 per family, `--n 40`):
- the `hidden` estimate is low by 1.06·10³ on 30/30;
- the guard refused 29 and 1 was unsound;
- `hidden_lo` was unsound on 11/30 [CP95 0.199, 0.561];
- the randomized route was unsound on 0 of 120 instances, the approximate-inverse route on 0 of 120 `[computed]`.

**What these numbers are, and are not** (intervals for every count; a zero count is reported with its upper bound):
- 52/52 and 61/100 are *counterexample rates on one adversarially designed, clustered family*. They are not population rates and say nothing about the estimator on random inputs, where it is accurate (the `zero` family).
- The randomized route's 0/100 per family bounds its unsoundness on *these* families at about 3% one-sided 95% (≈ 3/n). The δ = 10⁻⁶ is a proof claim conditional on H-RAND, not something these counts support.
- Instances within a family share structure, so the intervals overstate the information.

### 2.7 The unconditional part: reading the input

**Proposition 3** `[reasoned; generalizes verification-economics LC-1, whose proof is for linalg.solve]`.
- Let V be a verifier, deterministic or randomized, that returns a finite forward bound valid with failure probability ≤ δ < 1/2 on every input.
- Let it return a finite bound with probability ≥ q on some input I.
- Let e be an input entry such that, with e changed and everything V reads left equal, the true error can be made arbitrarily large.

Then V reads e with probability ≥ q − δ.

*Proof.* As LC-1. On the tapes where e is unread and the bound is finite, V's output is identical on I and on I′ (I with e moved). Soundness on I′ bounds the mass of those tapes by δ. ∎

**Consequences.**
- For add, multiply, convert and matrix-vector product, every input entry that enters the result with a nonzero factor is such an entry at `tensor` granularity (an entry multiplied by an exact zero does not matter, so the statement is for generic inputs). The same holds for triangular solves, wherever the generic-nonzero conditions of LC-1 hold.
- A sound verifier therefore reads Ω(input size) entries. That is the order of the computation itself.
- Principle 5's inequality can then hold only through constant factors, which belong to the implementation, not the method.
- For a triangular solve (N² flops), the cheapest certified backward check (B1, the binary64 residual) needs about 2N² flops. The Dot2 residual needs about 17N² (half of 34 n²) `[source: residual-dot2.md §5 count; reasoned halving for triangular]`. A randomized forward check needs ≥ r solves. None of these verifiers costs less than the solve `[reasoned: operation counts for these specific verifiers, not a lower bound]`.

---

## 3. The other cheap checks the doc names (question 3)

### 3.1 Batched verification of draft tokens (speculative decoding)

**What it establishes.**
- Modified rejection sampling makes the output distribution equal the target model's: "guaranteeing that the outputs from our system have the same distribution as those from the target model" `[source: Leviathan, Kalman, Matias, arXiv:2211.17192, §1 and App. A.1; sha256 8967e2daab74178b…]`.
- Chen et al. qualify this: "we recover the distribution of the target model for the accepted tokens … within hardware numerics", and "because the different computation graphs lead to different numerics, we cannot not [sic] expect identical outputs" `[source: Chen et al., arXiv:2302.01318, sections "Modified Rejection Sampling" and "Results: Evaluation on XSum and HumanEval" (unnumbered); sha256 ffa03c6ae46f3122…]`.
- In ECA terms this is a `dist.tv` statement (Definition 1.8) with ε = 0 in exact arithmetic. Its reference is the target model *as executed in the batched scoring pass*, not a sequential reference emulation. With finite precision, ε is not established by any check: Chen et al. check it empirically on benchmarks `[source: ibid., "Results"]`. It is a distributional statement and says nothing about a single draw (uncertainty Definition 1.8).

**What it costs.**
- The "check" is γ + 1 parallel runs of the target model Mp. Its arithmetic is the target computation itself, on draft tokens that are sometimes rejected.
- Theorem 3.11: the expected factor of increase in total operations is `(1−α)(γĉ+γ+1)/(1−α^{γ+1})` `[source: Leviathan §3.4]`. This is at least 1 for every α ∈ [0, 1) and γ ≥ 1, because (1−α)/(1−α^{γ+1}) ≥ 1/(γ+1) `[reasoned]`.
- Their Table 1 (ĉ = 0): operations 1.11×–1.63×, speed 1.96×–6.86×.
- Their own conclusion: "latency is improved through increased concurrency at the cost of an increased number of arithmetic operations. Thus, our method is not helpful for configurations where additional computation resources are not available" `[source: Leviathan §6]`.

**Against principle 5.**
- The verifier costs more than the computation it checks (the draft, by about 1/ĉ) and at least as much as the computation it replaces (the target).
- The saving is latency and memory traffic, not arithmetic or energy. Principle 2 says the machine optimizes "energy, time, accuracy and reliability jointly", and principle 5 does not say which cost it means. For energy, this example violates the principle. **The doc's example of a cheap check is not cheap in the sense of operations.**

### 3.2 "A length and policy check for a patch" (wp1)

**What the check establishes** `[source: wt/wp1 core/patch_policy.c lines 5–17 and 77–151; sq0_pp.h lines 3–31; policy_v0.txt]`:
- the request and policy records are well formed;
- ISA RV64 and target class guest RAM;
- the fault bytes are exactly one 2- or 4-byte instruction;
- the patch has the same length and is exactly one instruction;
- an allowlist row matches the faulting instruction under a mask, and the patch equals that row's replacement byte for byte;
- independently of the table, the replacement decodes as a NOP.

Policy v0 allows exactly: stores `sb/sh/sw/sd`, `unimp`, `c.sw/c.sd/c.swsp/c.sdsp` and `c.unimp`, each replaced by a NOP. The cost is O(rows × bytes), at most 64 rows of 4 bytes: negligible against any Tier 2 inference.

**What it does not establish:**
- **That the repaired program is correct, or even safe to continue.** The patch is `SKIP_INSN(FAULT, PERSIST)`: "a permanent in-place write to guest text … no revert after commit" `[source: DESIGN.md §5 table; §10 item 2]`. Every *later* execution of that store, including executions with valid addresses, is skipped silently. The check cannot see this, because it sees only bytes.
- **That PATCH was the right action** rather than ROLLBACK or HALT. Correctness-relevant input enters only through the site table's `PATCH_TOLERANT` owner declaration, which "is unsigned and unsealed" in this step `[source: DESIGN.md §5, §10 item 3]`: a claim, not a check.
- The doc's only check that looks at program behaviour, "runs the patch in an isolated VM and tests the postconditions", runs "during training and evaluation", not before a write at run time `[source: ECA.md line 373]`.
- The uncertainty spec says the same about rule-based decisions: an `exact`, `certified` table decision "is the action the table prescribes, which says nothing about whether the action is right" `[source: uncertainty.md §6.8, R-CAT]`.
- The requirement contract defines accuracy for an operation without exact semantics as agreement with a designated reference emulation (Definition 1.7). No contract defines a reference under which a patched program is "correct".

**Is this fundamental?** Deciding a nontrivial semantic property of an arbitrary patched program is undecidable (Rice's theorem) `[unverified: recalled, not re-read]`. So a cheap check *must* certify a syntactic or bounded property. It can at best be cheap and *sound for a stated class*, with the class's semantic adequacy argued elsewhere. Here that argument is an unsigned human declaration.

### 3.3 Summary

| Check (doc's example) | Cost against the computation | What it certifies | What the requirement means | Certifies the requirement? |
|---|---|---|---|---|
| Residual, linear solve | O(n²) against O(n³) dense; ≥ 2× the solve for triangular | backward error, exactly | forward error (`sense` defaults to forward) | No. Yes only if the program asks `sense: backward` |
| Certified forward, approximate inverse | O(n³): 5–9× LU published (vehicle data from other vehicles); 1124× here (Python vehicle, M-exp-framework-0030) | forward error, deterministic | forward error | Yes. Not cheap |
| Randomized forward (Cauchy, R1/R2) | O(r n²) given untrusted factors | forward error with probability 1 − δ over verifier bits | forward error, ρ ≤ 1 − δ | Yes, if ρ < 1 and H-RAND is accepted; currently `modelled` |
| Condition estimate (dgecon) | O(n²) given factors | nothing on structured inputs (§2.6) | forward error | No |
| Batched draft check | ≥ 1× the target's arithmetic | `dist.tv` = 0 against the batched target, in exact arithmetic | sampler's distribution | The property yes; the cheapness no |
| Patch length and policy | O(1) | allowlist conformance | that the guest continues correctly (unstated in any contract) | No |

**Pattern.** Every check that is cheap in operations does one of two things:
- certifies a weaker property (backward error, policy conformance);
- certifies the requirement's actual statement only with probability δ over the verifier's coins.

I found no check in the doc's classes that is cheap, deterministic, and certifies the requirement's actual statement `[reasoned over the six rows above]`.

---

## 4. Conclusion for the architecture (question 4)

**Is there a fundamental conflict? Yes, in two parts:**
- **Unconditional:** principle 5 as a universal "must" cannot hold for linear-cost operations (§2.7).
- **Conditional:** for linear solves with uncertain inputs, deterministic tight certification is barred unless deterministic matrix-product verification is Õ(n²), an open problem (§2.2–§2.3).

The doc half-concedes the first part already: "If checking costs as much as computing, refinement is pointless; pick a conservative mode up front instead" `[source: ECA.md line 240]`. Formal's E12 and E13 move it into the principle's text `[source: formal-doc-edits.md]`.

**Which of the three must give, and at what price.** The costs below are method costs. The Python figures are vehicle evidence only, per the owner's ruling recorded as D-exp-framework-04 (`architecture/decisions/D-exp-framework-04-verification-economics.md`):
- M-exp-framework-0030: certified forward 1124× a LAPACK solve at n = 512.
- M-exp-framework-0027/0055: the certified backward check is 64–106 ns per entry.
- `residual-dot2.md`: Dot2 costs about 34 n² flops (10 n² with FMA), and binary64 bounds overestimate the true backward error by a median 20.2 at n = 8.

**A. Give up principle 5 (keep forward accuracy and deterministic certification).**
- Pay the O(n³) certified route per matrix, amortized over right-hand sides and refinement iterates (verification-economics §3.5).
- Admission must reserve that cost (formal E8 amended already requires it).
- In-flight refinement for these requests buys nothing (doc line 240; formal E13).
- Price: verification 5–9× LU in compiled vehicles `[source: via verification-economics]`. For triangular systems and every linear-cost operation the verifier is never cheaper than the computation.
- The architecture survives, but "check cheaply" becomes "check where cheap".

**B. Give up forward accuracy (use `sense: backward`).**
- O(n²), certified, exact. But it is not accuracy: the program's "result is within ε of the exact one" (doc line 213) becomes "the result solves a nearby problem".
- Backward bounds are defined only for `linalg.solve` and do not compose through later operations (uncertainty §3, "Backward sense"). So any end-to-end accuracy requirement downstream still needs κ.
- Price: the requirement layer's central promise. **Not recommended as the default.**

**C. Give up deterministic certification.** There are two very different ways:
- **C1, modelled condition estimates.** O(n²), but unsound on structured inputs (bounds as low as 1/109 of the worst case here; §2.6), and its near-singularity guard is defeated by the same failure. **Not acceptable under a fault model** that includes adversarial or structured inputs (D04's injected faults; malicious producers).
- **C2, randomized certification.** O(r n²) given untrusted factors, sound for every input with probability 1 − δ over coins the producer cannot predict. Price:
  1. requirements must state ρ < 1, and the default ρ = 1 rules it out;
  2. δ is accounted under R-SELECT, with seeds per Rule 3.1;
  3. determinism D1, not D0;
  4. looser bounds (3–46× on these families);
  5. **a change to the derivation lattice.** Today H-RAND caps C2 at `modelled`, beside C1, so a requirement with `min_derivation: certified` cannot accept C2. Uncertainty O8 already sketches the analogous route back to `certified` for stochastic rounding: an audited randomness source plus committed per-request seeds.

**Recommendation** `[reasoned]`:
- Keep forward accuracy as the default.
- Restate principle 5 as a conditional (formal's E12 text is close).
- Price C2 properly. Formal should decide whether a `prob.*` bound whose *only* unchecked hypothesis is verifier randomness (independent of the data, unpredictable to the producer) can carry a derivation that `min_derivation: certified` accepts. Otherwise the derivation field cannot distinguish C1 from C2.
- I would not call C2 "certified" without that rule. The owner's standing rule says a probabilistic guarantee must stay valid under adaptive execution, which R-SELECT supplies. The derivation question is separate and open.

**Is this a fundamental flaw in ECA?**
- Not fatal: the architecture's escape exists (conservative mode, backward sense, reserve).
- But principle 5 is not a property ECA can promise. Its economic premise, that cheap in-flight checks make adaptive refinement pay, holds only for computations that are super-linear in their input *and* for requirements that accept backward error or a probabilistic guarantee.
- For certified forward accuracy on solves with uncertain inputs, it is barred unless an open problem in algorithm design is resolved in the favourable direction.

---

## 5. Limits register (question 5): drafts, not filed

**Withdrawn candidates stay withdrawn.** X1 (vehicle cost ratio) is not revived. No entry below rests on a timing.

### Draft LR-A (replaces L7's framing): "Cheap, tight, deterministic certification of forward error under uncertain inputs is barred unless matrix-product verification is Õ(n²)"

| | |
|---|---|
| **Category** | Open question, with a proved conditional barrier (a reduction). Not a lower bound |
| **Statement** | Model: word RAM (or bit model), deterministic algorithms, including certificate-checking ones; inputs representable in binary64. For every F ≥ 1: a verifier that, for every unit upper triangular T of order N = 3n with integer entries, an `abs` bound ε_b > 0 on b̂ = 0 and the candidate x̂ = 0, returns in time t(N) a forward bound E that is (i) sound for every b* within ε_b, (ii) at most F times the worst-case error, and (iii) never `unknown` on this family, yields a deterministic (resp. nondeterministic) verifier of n × n integer matrix products (entries up to 2^k with k + log₂ s ≤ 53, s = 2^⌈log₂(F(m+1)+2)⌉) in time t(3n) + O(n²) |
| **Rests on** | Proposition 1 (closed form of T(s)⁻¹; `[reasoned; computed]`), Proposition 2 (uncertainty Theorem 6.1 attains ε_b‖T⁻¹‖ at r = 0), and AB = C ⇔ [A, −C][B; I] = 0 |
| **Rules out** | Nothing unconditionally. Conditionally on deterministic product verification needing ω(n²): a triangular solve whose right-hand side is uncertain cannot be certified tightly and deterministically at the solve's cost. Conditionally on zero-testing costing as much as multiplication: the same holds for dense solves |
| **Stays open** | Randomized verifiers (Freivalds; harness route `x-sq0h.residual-cauchy-invnorm`; R1/R2). Exact inputs with one right-hand side (§2.5). Verifiers that may answer `unknown` on ill-conditioned inputs. Structured classes (M-matrices: exact at O(N²)). Fixed-precision regimes where κ ≤ ε/u bounds the instance size. Whether DDM's own theorems say more (unread) |
| **Evidence** | §2.1–§2.6 of this note. Künnemann 2018 §1 and §1.4 `[source]`. DDM 2001 abstract via formal's C1, zbMATH review, Rump 2010 §10.2, TOMS 2006 p. 350 `[source; theorems unread]`. Counterexamples to the O(n²) modelled route: `ddm_reduction.py` `[computed]` |
| **Refuted by** | A deterministic Õ(n²) matrix-product verifier in the word RAM (this would remove the barrier, not refute the reduction). Or an error in Proposition 1 or 2. Or a deterministic verifier that is F-tight and applicable on all T(s) at Õ(N²) |
| **Why it matters** | Principle 5 for `linalg.solve` with uncertain inputs and `min_derivation: certified` |

### Draft LR-B: "A sound verifier of a linear-cost operation costs Ω(the operation)"

| | |
|---|---|
| **Category** | Mathematical result (query complexity; holds on every vehicle) |
| **Statement** | A verifier, deterministic or randomized with failure ≤ δ < 1/2, that returns a finite `tensor`-granularity forward bound with probability ≥ q on input I must read with probability ≥ q − δ every input entry whose change can make the true error unbounded. For add, multiply, convert and matrix-vector product, on generic inputs, that is every entry that enters the result with a nonzero factor; likewise for triangular and dense solves under LC-1's generic-nonzero condition. So its expected cost is Ω((q − δ)·input size), the order of the computation |
| **Rules out** | An asymptotic saving for these operations: principle 5's inequality can hold only by constant factors, which are implementation properties. The strict inequality is not ruled out. Sampling-based checks that give `tensor` bounds at δ below the unread fraction |
| **Stays open** | Constant factors (vehicle). Coarser statements that do not depend on every entry. Checking under a fault model where most entries are trusted by another mechanism, for example a digest of the inputs from a trusted source. An unkeyed digest detects accidental corruption only; "An unkeyed digest authenticates nothing" (uncertainty.md Definition 4.3 item 2) |
| **Evidence** | Proposition 3 `[reasoned]`; it generalizes verification-economics LC-1, also unreviewed |
| **Refuted by** | A sound sub-linear verifier for one of these operations at `tensor` granularity, or an error in the adversary argument |

**Amendments proposed to L7's current text** `[source: formal-entries.md L7]`:
- remove "triangular" from "Structured matrices … can have cheaper certified bounds", or qualify it: cheap certified bounds exist, but are loose by up to 2^{N−1} (§1);
- replace "costs a cubic-time step today" with LR-A's conditional statement;
- add exact inputs with one right-hand side as a separate open case;
- add randomized certification as an escape the reduction cannot close.

---

## 6. Ranked findings

### F1. Deterministic, tight, applicable certification of forward error under uncertain inputs reduces from matrix-product verification

- **Claim.** A deterministic certifier of that kind for a solve whose input carries a bound would verify matrix products deterministically at the same cost plus O(n²) (§2.1–§2.2). Deterministic Õ(n²) product verification is open, even nondeterministically. For triangular systems, unless that open problem resolves favourably, the verifier is asymptotically costlier than the solve.
- **Evidence.**
  - Propositions 1 and 2 `[reasoned; closed form computed]`.
  - Künnemann 2018 `[source]`.
  - DDM abstract via C1, zbMATH, Rump and TOMS `[source: theorems unread]`.
- **Refuted by.** An error in Propositions 1 or 2. A deterministic Õ(n²) product verifier in the word RAM would remove the barrier, not refute it.
- **Consequence.** L7 should be restated as LR-A. Formal's uncertainty §6.3 paraphrase ("even a coarse error bound") overstates what the abstract quantifies. L7's "triangular can be cheaper" is backwards for tight bounds.
- **Settle by.** Read DDM's theorems (institutional access, or ask an author for a copy) and compare them with Proposition 1. Have formal review Propositions 1–2.

### F2. The O(n²) condition-estimate route (`modelled`) is unsound on structured inputs: estimate low by up to 1,090×, bounds by up to 109×

- **Claim.** On a constructed family the route returned bounds 0.9–3.4% of the true worst-case error: 52/52 applicable unsound on `hidden` [CP95 0.932, 1.000] and 61/100 on `hidden_lo` [0.507, 0.706], with correct factors. With exact inputs and a wrong candidate the counts are the same.
- **Evidence.** `ddm_reduction.py` `[computed]`; commands in the header.
- **Refuted by.** An error in the exact worst-case computation. It is a closed form in integers, checked against rational back-substitution.
- **Consequence.**
  - `modelled` covers two different things here. A bound computed under an error model whose assumptions are unchecked (C1) can be wrong by a large factor on structured inputs; the counts above say nothing about its rate on random inputs. A bound whose only unchecked hypothesis is verifier randomness (C2) failed on none of these instances.
  - Under D04's fault model the condition-estimate route should not raise `eff(B)` for forward requirements.
  - The finding is about the method, LAPACK's estimator, not about the Python vehicle.
- **Settle by.**
  - Add the `hidden` and `hidden_lo` generators to the held-out campaign; they are not in the public dev set.
  - Formal decides whether C1 may meet any forward requirement at all.

### F3. For linear-cost operations, principle 5 can hold only by constant factors

- **Claim.** For add, multiply, convert, matrix-vector product and triangular solve, on generic inputs (every entry enters the result with a nonzero factor), every sound verifier costs Ω(the computation). So no asymptotic saving exists. The strict inequality "verification must cost less than the computation" is **not** refuted: a verifier that reads every entry but does fewer operations is not excluded. It can hold only through constant factors, which are properties of the implementation, not the method.
- **Evidence.** Proposition 3 `[reasoned]`. For triangular solves, operation counts of the specific verifiers listed in §2.7 `[reasoned; Dot2 count from residual-dot2.md §5]`: these are counts, not a lower bound.
- **Refuted by.** A sound sub-linear `tensor`-granularity verifier for one of these operations, or a flaw in the adversary argument.
- **Consequence.** The design principle must become conditional. The doc's "Each operation class needs a verifier that costs less than the computation" (line 240) is unsatisfiable, except by constant factors, for three of the four operation classes the first hybrid needs (add, multiply, matrix-vector product; uncertainty §0), and for linear solves whose matrix is triangular.
- **Settle by.** Formal reviews Proposition 3 and LC-1 together.

### F4. Harness defect (confirmed, not mitigated): the 0.2.0 near-singularity guard reads the estimate it guards

- **Claim.** `linsolve.py` refuses when `n·u·κ̂ ≥ 2⁻⁷`, with κ̂ = est·‖A‖ from the same dgecon call. On `hidden_lo` it refused 0/100 while 61/100 were unsound. On `hidden` it let through 52 instances whose *true* n u κ exceeds the limit.
- **Evidence.** `[computed: ddm_reduction.py]`; `[source: sq0h/verifiers/linsolve.py lines 260–296]`.
- **Refuted by.** A guard computed from an independent upper bound on κ (for example the randomized route's N) that refuses these instances.
- **Consequence.** Review dot2-adversarial F3's mitigation does not cover estimator underestimation. Status: **confirmed, not mitigated**.
- **Settle by.** Either drop the modelled route from forward requirements, or guard it with an independent upper bound. Then re-run this script; it is not wired into the harness tests.

### F5. The doc's example of a cheap check for draft tokens is not cheap in arithmetic

- **Claim.** Speculative decoding's batched verification *is* the target computation. It increases total arithmetic by a factor ≥ 1 for every α and γ (Table 1: 1.11–1.63×) and certifies distribution equality only "within hardware numerics".
- **Evidence.** Leviathan §3.4, Thm 3.11, Table 1, §6; Chen et al., "Modified Rejection Sampling" and "Results" `[source]`.
- **Refuted by.** A batched verifier whose total arithmetic is below the target's autoregressive arithmetic while keeping exact distribution equality. That would contradict their Theorem 3.11 as published.
- **Consequence.** Principle 5 must say which cost it means. For energy, the doc's own example violates it.
- **Settle by.** Formal adds a cost dimension to the verifier interface's cost field (time/latency against energy/operations). No experiment needed.

### F6. The patch check certifies policy conformance, not correctness

- **Claim.** wp1's `sq0_pp_check` establishes that the patch is a same-length NOP replacing an allowlisted store or `unimp`. Nothing at run time certifies that the patched program is correct. The patch persists and silently drops every later execution of that store.
- **Evidence.** patch_policy.c, policy_v0.txt, DESIGN.md §5 and §10 `[source]`; R-CAT `[source]`; Rice `[unverified]`.
- **Refuted by.** A runtime check in the PATCH path that tests program behaviour (none exists in `implementation/supervisor/`), or a contract that defines a reference for "correct continuation".
- **Consequence.** The patch verifier is cheap *because* it certifies a weak property. Any reliability figure for PATCH rests on an unsigned `PATCH_TOLERANT` declaration and offline evaluation. Phase 04's "0 dangerous continues" is a finite count, which bounds a rate from above; it is not a certificate.
- **Settle by.** Define the requirement a PATCH must meet (reference emulation, or a postcondition contract), then measure. A gate that counts passes of `sq0_pp_check` measures conformance only.

### F7. With exact inputs and one right-hand side, the barrier does not apply; a cheap deterministic route is tight only where a cheap norm bound is not too loose

This is a partial refutation of the broad claim "forward certification of a solve needs ‖A⁻¹‖", and an open question, not a resolution.

- **Claim.** With exact inputs, one triangular solve for the correction, one comparison solve and the harness's Dot2 residual on the stacked system give a certified bound equal to the exact error (ratio 1.00 to three digits) on every reduction family and on random triangular matrices (N = 60). Where the comparison bound is exponentially loose (`upper_ones`, `near_ones`) the same route is loose by 10³ at N = 60 and 10¹²–10²² at N = 120. Fixing that needs residuals in K-fold precision with K growing like log₂‖⟨T⟩⁻¹‖/50, so the cost grows faster than the solve.
- **Evidence.** `single_rhs_exact.py` `[computed]`: (a) exact residuals, (b) `sq0h.verifiers.residual_dot2` bounds. Both are in §2.5.
- **Refuted by.** A deterministic Õ(N²) certified route that is tight on `near_ones` for growing N; or exact-input instances, with a moderate ‖⟨T⟩⁻¹‖, on which the Dot2 route of (b) is loose.
- **Consequence.** L4/L7 are right for uncertain inputs and too broad for exact ones. Even for exact inputs, no tested deterministic route is both tight on every triangular matrix and O(N²). In every case its cost is a multiple of the solve (F3).
- **Settle by.** Implement K-fold residuals (ORO's SumK/DotK) in BA64, run `near_ones` up to N = 1000, and fit the cost against log₂‖⟨T⟩⁻¹‖. Separately, look for a reduction to the exact-input case. The one in §2.1 gives only "ABv = 0", which is easy.

### F8. The derivation lattice cannot express the only cheap route that is sound on every input

- **Claim.** C1 (condition estimate) and C2 (randomized) are both `modelled`. Requirements with `min_derivation: certified` therefore cannot accept C2, while `measured`/`modelled` requirements cannot exclude C1. With ρ = 1 as the default, no `prob.*` bound can satisfy a default requirement at all.
- **Evidence.** uncertainty §4 and O8; requirement SPEC §2.2, §2.10, §4 step 8; prob_invnorm docstring `[source]`; F2 `[computed]`.
- **Refuted by.** An existing rule that ranks C2 above C1. I found none.
- **Consequence.** The cheapest coherent resolution of the trilemma (§4 option C2) is blocked by the contract, not by mathematics.
- **Settle by.** Formal decides on an audited-randomness derivation rule (compare O8), with δ under R-SELECT, and on whether the default ρ should remain 1.

---

## 7. What the current tests and campaigns fail to measure

- **Cost campaigns.** M-exp-framework-0001…0060 time dense Gaussian systems only `[source: record subjects, e.g. M-0025 "gaussian n=512"]`. Gaussian matrices are where condition estimators work. None of the campaigns contains structured instances like `hidden`. None contains triangular or other linear-cost operations, where every verifier costs at least the computation.
- **Unsoundness counts.** The counts for the modelled route under corrupted *factors* (133/3493 and 126/3489, cited in verification-economics §3.7) measure a different failure. F2 happens with correct factors.
- **Patch campaigns.** A pass of the patch check is policy conformance. Survival of the guest (Gate 1 suites) is the closer measure, but it is still not correctness of the continued computation (F6).
- **Speculative decoding.** No harness check measures the arithmetic of a "cheap" check against the computation it replaces. The verifier interface's `cost` field does not say which cost it means (F5).

---

## 8. Sources and access

| Source | Version and access | sha256 (first 16 hex) |
|---|---|---|
| Demmel, Diament, Malajovich, *On the complexity of computing error bounds*, FoCM 1 (2001) 101–125, DOI 10.1007/s10208001004 | **Not read.** Abstract via formal C1; zbMATH review read (step 5); waterfall in §1 | — |
| zbMATH Open, Zbl 0997.65074 (review by F. Uhlig) | api.zbmath.org JSON, 2026-12-02 | — |
| S. M. Rump, *Verification methods*, Acta Numerica 19 (2010) | author copy, tuhh.de/ti3/paper/rump/Ru10.pdf (step 1) | 6d4d2eaa2dd40389 |
| J. Demmel, Y. Hida, W. Kahan, X. S. Li, S. Mukherjee, E. J. Riedy, *Error bounds from extra-precise iterative refinement*, ACM TOMS 32(2) 2006 | copy on W. Kahan's Berkeley page (step 1) | d4ba9212ad88cac4 |
| M. Künnemann, *On nondeterministic derandomization of Freivalds' algorithm*, arXiv:1806.09189v1 (ESA 2018) | arXiv preprint v1; may differ from the ESA version | ae173e5e1f990406 |
| Y. Leviathan, M. Kalman, Y. Matias, *Fast inference from transformers via speculative decoding*, arXiv:2211.17192 (ICML 2023) | arXiv preprint, current version | 8967e2daab74178b |
| C. Chen et al., *Accelerating large language model decoding with speculative sampling*, arXiv:2302.01318 | arXiv preprint | ffa03c6ae46f3122 |
| J. Demmel, I. Dumitriu, O. Holtz, P. Koev, *Accurate and efficient expression evaluation and linear algebra*, arXiv:0712.4027 | checked for a DDM restatement: only a citation ("An analogous phenomenon was already observed in [12]") | 622d0a98a2f1294b |
| Not read: Freivalds 1977; Korec & Wiedermann 2014; Varah 1975; Ostrowski's comparison theorem; Rice 1953; Hager 1984 and Higham 1988 (estimator internals) | — | — |
