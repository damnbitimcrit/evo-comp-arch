# Doubled-precision residual for the linear-solve verifier (audit B4)

- **Module:** `implementation/harness/sq0h/verifiers/residual_dot2.py`
- **Tests:** `implementation/harness/tests/test_residual_dot2.py`
- **Date:** 2026-12-02, workstream exp-framework
- **Status:** prototype, verifier 0.2.0. Theorem D1 and Lemmas D2 and D3 are this session's own proofs, `[reasoned]` and tested.
  - Three adversarial reviews read them on 2026-12-02: `docs/reviews/dot2-proof.md` ("the proof holds with corrections"), `docs/reviews/oro-source-check.md` (an independent derivation of the bound matches it term for term) and `docs/reviews/dot2-adversarial.md` (no input inside H1–H4 broke the bound).
  - The reviewers and the author are the same model family. Their agreement is evidence of a shared reading, not an independent proof (oro-source-check, "Independence"). Formal should still review Theorem D1.
  - The text corrections those reviews asked for are listed in §10. Formal's `uncertainty.md` does not cover this residual route yet (§9 below).

## 1. What it changes and why

The binary64 route (`sq0h/verifiers/linsolve.py`, uncertainty.md §6.3) computes `r̂ = fl(b − A x̂)` and bounds

`‖r‖ ≤ ‖r̂‖ + γ_{n+1} ‖ |b| + |A||x̂| ‖ + (n+1) η (1 + γ_{n+1})`.

For a backward-stable solve the true residual is already about `u ‖A‖‖x̂‖`. The γ term is therefore larger than the quantity it bounds, by a factor of about `n` `[measured: §7, binary64 bound / true backward error, median 20.2 at n = 8]`. The mutation campaign (M-exp-framework-0061..0078) found certified bounds near the a priori model `2 n u κ ‖x‖`, and the modelled route false-alarmed on every true model claim.

This module computes `r` with error-free transformations (EFTs) instead, as in the Dot2 algorithm of Ogita, Rump and Oishi. It bounds the remaining error a posteriori. That error is `u |r̂_i|` plus, in the worst case, terms of order `n² u²` times `N_i = |b_i| + Σ_j |a_ij||x̂_j|` (§5, "Size of the bound"). The `n²` is real: on one constructed row the term is at least `n(n+1)/8 · u² N_i` for `n` = 40, 400 and 4000 `[computed: test_rounding_term_order_is_n2_u2]`. The three statements, their derivations and the θ/‖R‖ machinery are unchanged.

## 2. Primary source read this session

`[source: T. Ogita, S. M. Rump, S. Oishi, "Accurate sum and dot product", SIAM J. Sci. Comput. 26(6):1955–1988, 2005]`. Read as the author-hosted PDF at `https://www.tuhh.de/ti3/paper/rump/OgRuOi05.pdf` (TUHH, Rump's institutional page): 34 pages, "TeX output 2005.11.22", SHA-256 `56e897ff…74255cfcc`. Step 1 of the open-access waterfall (author copy). It may differ in detail from the typeset journal version. The DOI 10.1137/030601818 first came from a search-result listing. Review oro-source-check then confirmed it through CrossRef, and fetched the author copy again, byte-identical (same SHA-256 and size) `[source: docs/reviews/oro-source-check.md §0]`. Page numbers below are those of the author copy.

What was read, and is used here ("ORO" below):

| Item | Content |
|---|---|
| §2 | IEEE 754 arithmetic is assumed. "We assume that no overflow occurs, but allow underflow." `eps = 2^-53`, `eta = 2^-1074`. |
| (2.1) | `\|a ∘ b − fl(a ∘ b)\| ≤ eps \|a ∘ b\|` and `≤ eps \|fl(a ∘ b)\|` for `∘ ∈ {+, −}`. Addition and subtraction are exact on underflow. |
| (2.2) | `\|a ∘ b − fl(a ∘ b)\| ≤ eps \|fl(a ∘ b)\| + eta` for `∘ ∈ {·, /}`. |
| Alg. 3.1 | TwoSum (Knuth). |
| Alg. 3.2 | Split, factor `2^s + 1` with `s = 27`. ORO attributes it to Dekker [10] (Dekker 1971). Common usage calls it Veltkamp's split. |
| Alg. 3.3 | TwoProduct. ORO attributes it to "G.W. Veltkamp (see [10])". Common usage calls it Dekker's product. This note follows ORO's attribution (review oro-source-check R2). |
| Thm. 3.4 | (3.2): TwoSum gives `a + b = x + y`, `x = fl(a + b)`, `\|y\| ≤ eps\|x\|`, also under underflow. (3.3): TwoProduct gives `a·b = x + y` "if no underflow occurs". |
| Thm. 3.4 (3.4) and p. 8 | Two different statements (review oro-source-check R5). p. 8 runs the algorithm with an unbounded exponent range, calls its results `x′`, `y′`, and says "a rudimentary analysis yields `\|y′ − y\| ≤ 5eta`". (3.4) states `a·b = x + y + 5η` with `\|η\| ≤ eta`. They differ when `fl(a·b)` itself underflows: then `x ≠ x′`. The review estimates about `6·eta` from the paper's own pieces `[source: docs/reviews/oro-source-check.md §3]`. The analysis is not shown, and this module uses neither statement. |
| Alg. 5.3 | Dot2. |
| Prop. 5.5 | Dot2 satisfies `\|res − xᵀy\| ≤ eps\|xᵀy\| + γ_n² \|xᵀ\|\|y\|` if `n eps < 1` and no underflow occurs. On underflow, (5.6) adds `5 n eta`. Review oro-source-check S2: the paper's own sketch does not yield the constant `5n` under underflow. Used here only as a cross-check (§7.1). |
| Alg. 5.8 / Cor. 5.9 | Dot2Err: an error bound computed in floating point, "rigorous, also in the presence of underflow", if the algorithm runs to completion (with §2's no-overflow assumption). Review oro-source-check S1: the printed proof uses the first inequality of (5.4), which is false as printed (a counterexample at `n = 2`). The reviewer believes Cor. 5.9 still holds for practical `n` (a sketch, not a checked proof). Not relied on here. Used only as a cross-check. |
| Alg. 6.1 | GenDot, a generator of extremely ill-conditioned dot products. The tests use it as the model for adversarial cancellation. |

Design choice: the module does **not** use ORO's bound formulas directly.
- Prop. 5.5 is an a priori bound (γ_n² |xᵀ||y|).
- Cor. 5.9 is evaluated in round-to-nearest under its own proof. BA64 requires every bound quantity to go through `up`/`down` in canonical order.
- (3.4) rests on an argument the paper does not show.

Instead, Theorem D1 below uses only (2.1), (2.2) and Theorem 3.4 (3.2)–(3.3). Theorem D1 is a Wilkinson-style a posteriori running-error analysis, built on ORO's EFTs and the elementary error bounds (2.1)–(2.2): each addition's error is at most `eps` times its computed result. It uses (3.3) only through Lemma D2.
- Of ORO's §5, only the first step of (5.9), the `eps|res|` term for the final rounding, has this per-operation form.
- (5.4) is a γ-type summation bound, not a running-error bound (review oro-source-check R3).
- Running-error analysis goes back to Wilkinson; Higham, ASNA §3.3 `[unverified: not re-read this session]`.

ORO's published bounds are checked in the tests as cross-checks (§7.1).

## 3. The algorithm (fixed order)

For each row `i`, independently, in this order (`u = 2^-53`, `η = 2^-1074`, every operation one binary64 RN operation, no FMA):

```
p_0 = b_i
for j = 1..n (increasing):
    (h_j, e_j) = TwoProduct(a_ij, x_j)            # ORO Alg. 3.3, split factor 2^27 + 1
    if product (i, j) is flagged (H4):  e_j := 0
    (p_j, q_j) = TwoSum(p_{j-1}, -h_j)             # ORO Alg. 3.1
    t_j = fl(q_j - e_j)
    s_1 = t_1;  s_j = fl(s_{j-1} + t_j) for j >= 2
r̂_i = fl(p_n + s_n)
```

Without flagged products, and for `|b_i| ≤ 2^995`, this is ORO's Alg. 5.3 (Dot2) on `(b_i, a_i1, …, a_in)·(1, −x_1, …, −x_n)`. TwoProduct(b_i, 1) = (b_i, 0), and RN is sign-symmetric `[computed: test_rhat_equals_oro_dot2; also no mismatch on the unflagged rows of every 6th case of test_residual_bound_sound_random, which compares only when max |b_i| ≤ 2^995]`.

The equivalence needs `|b_i| ≤ 2^995` (review oro-source-check R4):
- Literal Dot2 splits `b_i`. For `|b_i|` above about `2^996`, that overflows, which is outside ORO's no-overflow hypothesis. H3 allows `|b_i|` up to `2^1016`.
- This algorithm never multiplies `b_i`, so its `r̂` stays finite.
- Example: `A = [[3, 5]]`, `x = (0.25, 0.5)`, `b = 2^1000`. The module gives `r̂ = 1.07e301`, and literal Dot2Err gives NaN `[source: docs/reviews/oro-source-check.md R4]`.

Theorem D1 does not use the equivalence.

Rows are independent sums. The module vectorises across rows: one numpy call per operation, applied to a column. Each row's operations and their order are those above, so the bits do not depend on memory layout or threads `[computed: test_layout_bit_identity, test_thread_independence]`.

## 4. Hypotheses and their run-time checks

| # | Hypothesis | Run-time check | If it fails |
|---|---|---|---|
| H0 | RN with gradual underflow. Each numpy elementwise call is one correctly rounded binary64 operation (no FMA contraction, no extended precision). | `ba64.check_fp_mode()` (Rule 7.1 item 7 probes). `check_eft()`: TwoProduct and TwoSum on 12 fixed probes, compared exactly. Since 0.2.0 both build operands from bits, compare bit patterns, and decode exact rationals from bits (`ba64.exact_fraction`), because float comparisons were blind to DAZ (review dot2-adversarial F1). That fix is not yet independently verified. **Who runs them:** `check()`, on every call unless the caller passes `fp_checked=True`. The drivers run them once per run. For example, `compare_dev` and `sq0h.verifiers.dot2_families` run both probes, `run.py` runs `check_fp_mode`, and the dot2 setups of `sq0h.experiments.linsolve_mutation` and `linsolve_evidence` run `check_eft` (state of the working tree, 2026-12-02). `residual_dot2()` runs neither: H0 is its caller's requirement (review dot2-proof F6). | `FPModeError` from the probe. No bound is computed by a caller that probes. A direct caller of `residual_dot2()` that skips the probes gets a bound with no basis. A mode change after the probe, for example a library loaded mid-run that sets FTZ/DAZ, is not detected `[reasoned]`. |
| H1 | Binary64 inputs, finite, `1 ≤ n ≤ 2^40`. | Direct. Since 0.2.0, `ba64.exact_f64` refuses other dtypes, and integers that binary64 cannot represent exactly (review dot2-proof F1, dot2-adversarial F2). It also takes the private copy (below). Not yet independently verified. | `Inapplicable`, so kind `unknown`. |
| H2 | `max\|a_ij\| ≤ 2^995` and `max\|x_j\| ≤ 2^995`. | Direct, exact comparisons. | `Inapplicable`. |
| H3 | `K = up(up(‖A‖_∞ ‖x‖_∞) + ‖b‖_∞) ≤ 2^1016`. | BA64, so `K ≥ \|b_i\| + Σ_j \|a_ij\|\|x_j\|` for every `i`. As a second check, numpy runs the EFTs under `np.errstate(over="raise", invalid="raise")`. | `Inapplicable`. |
| H4 | Product `(i, j)` is exact under TwoProduct. | Flag rule: `a_ij ≠ 0`, `x_j ≠ 0` and `ulp(a_ij)·ulp(x_j) < 2^-1074`, from `np.frexp` exponents (exact). | Never fails. A flagged product's low part is dropped and its error is added (Theorem D1). |

`ulp(v) = 2^max(E−52, −1074)` with `2^E ≤ |v| < 2^(E+1)`, the grid spacing at `v`. `v` is an integer multiple of `ulp(v)`.

A flagged product has `|a x| < 2^-969`, so `< 2^-968` as used below (review dot2-proof F5, corrected derivation):
- `ulp(v) ≥ 2^(E_v − 52)` for every nonzero `v`, with equality for normal `v`.
- So `ulp(a)·ulp(x) < 2^-1074` gives `E_a + E_x − 104 < −1074`, that is `E_a + E_x ≤ −971`, also for subnormal factors.
- Then `|a x| < 2^(E_a+E_x+2) ≤ 2^-969`. With a subnormal factor the bound is `2^-970`.

`[reasoned; computed: test_flagged_products_are_below_2_969, over every pair of binary64 exponents]`

The earlier text gave only the normal-factor step (`ulp = 2^(E−52)`).

**Inputs are copied once at entry** (`ba64.exact_f64`, 0.2.0). The hypotheses, the residual and the norms therefore read one snapshot, even if the caller keeps writing to its arrays. Review dot2-adversarial F4 reasoned that, before 0.2.0, `check()` read `x` through views at several separate times, so a concurrent writer could make the reads disagree and break TwoProduct's exactness. That race was not demonstrated, and the copy is not yet independently verified. Status: confirmed by reasoning, fixed in code, not counted as mitigated (D24).

ORO's Prop. 5.5 needs `n eps < 1`; Theorem D1 needs no such condition. H1's bound on `n` serves only the overflow argument (Lemma D3).

## 5. Theorem and proofs

**Lemma D2 (TwoProduct is exact for unflagged products, even under gradual underflow).** Assume H0, H2 and H3 (so nothing overflows; Lemma D3). Let `a`, `x` be binary64 numbers with `a = 0`, or `x = 0`, or `ulp(a)·ulp(x) ≥ 2^-1074`. Then TwoProduct returns `(h, e)` with `a·x = h + e` exactly.

*Proof.* If `a = 0` or `x = 0`, every operation returns ±0, and `a·x = 0 = h + e`.

Otherwise write `g_a = ulp(a)`, `g_x = ulp(x)` and `G = g_a g_x ≥ 2^-1074`. Two facts about RN with gradual underflow and no overflow:
- (C1) If the exact result `z` is an integer multiple of a power of two `g ≥ 2^-1074`, so is `RN(z)`. Either the grid spacing at `|z|` is `≥ g`, so every candidate result is a multiple of that spacing and hence of `g`. Or the spacing is `< g`, so `z` is itself a binary64 number and `RN(z) = z`.
- (C2) For such `z`, binary64 RN and 53-bit RN with unbounded exponent range return the same value. If `|z| ≥ 2^-1022` the two grids coincide near `z`. If `|z| < 2^-1022`, then `z = k·2^-1074` with `|k| < 2^52`, which both formats represent exactly.

Now follow the operations of Split(a), Split(x) and TwoProduct.
- In Split(a), every exact intermediate is an integer multiple of `g_a`. `a` is one, `(2^27+1)·a` is one, and so are sums and differences of multiples.
- In Split(x), every exact intermediate is a multiple of `g_x`, likewise.
- In TwoProduct, every exact intermediate is a multiple of `G`. The five products multiply a multiple of `g_a` by a multiple of `g_x`, and the subtractions combine multiples of `G`.

By induction with C1 and C2, every computed value equals its counterpart in unbounded-exponent arithmetic. There, Dekker's theorem gives `a·x = h + e` `[source: ORO Thm. 3.4 (3.3), "if no underflow occurs", citing Dekker 1971]`. ∎ `[reasoned; computed: test_two_product_exact_when_not_flagged, 20,000 random pairs over the exponent range including subnormal factors; every unflagged product exact; some flagged products are inexact, so the flag is not vacuous]`. Only 15 of those 20,000 pairs lie exactly at `G = 2^-1074` `[source: docs/reviews/dot2-proof.md §1]`. The boundary itself is pinned by `test_flag_threshold_boundary_pairs`: 2,003 pairs at `2^-1074` (all exact, none flagged) and 2,003 at `2^-1075` (all flagged, 466 inexact) `[computed]`.

**Lemma D3 (no overflow).** Under H1–H3, no operation of §3 overflows.

*Proof.* The constants are crude but sufficient; `max` = `2^1024 − 2^971`.
1. **Split(v), `|v| ≤ 2^995`.**
   - `|(2^27+1) v| < 2^1023`, so `|c| ≤ 2^1023`.
   - `|c − v| ≤ 2^28 |v|`, so `d = fl(c − v)` is finite.
   - `c − d = v + ((c − v) − d)`, so `|c − d| ≤ |v| + |(c − v) − d| ≤ |v| + u |c − v| ≤ (1 + 2^-25)|v|` by (2.1). So `|hi| ≤ 2|v|`. (Corrected sign, review dot2-proof F5: the earlier text wrote `|c − d| = |v − ((c − v) − d)|`, which is false as an equality. The inequality holds for both signs, so the bound was unaffected.)
   - `|lo| = |fl(v − hi)| ≤ 4|v|`.
2. **TwoProduct(a, x), `|a x| ≤ K ≤ 2^1016`.**
   - `|h| ≤ (1+u) 2^1016`.
   - Each partial product is at most `16 |a x| ≤ 2^1020`.
   - The three successive differences stay below `2^1021`, `2^1022` and `2^1023`.
   - The last subtraction is below `1.13·2^1023 < max`.
3. **TwoSum chain.**
   - `|p_j| ≤ (1+u)^{j+1} K ≤ 2K ≤ 2^1017`, using `(1+u)^{n+1} ≤ 2` for `n ≤ 2^40`. Likewise `|h_j| ≤ 2^1017`.
   - TwoSum on operands at most `2^1017` keeps every intermediate below `2^1022`.
4. **The remaining values are small.** Once (2) and (3) hold:
   - `|q_j| ≤ u|p_j|` by Thm. 3.4 (3.2), which holds also under underflow.
   - For `e_j`, ORO's (3.3) assumes no underflow, so it is not cited for every `j` (review dot2-proof F5, oro-source-check R6):
     - for an unflagged product, Lemma D2 makes every computed value equal its unbounded-exponent counterpart, where (3.3) gives `|e_j| ≤ u|h_j|`;
     - for a flagged product, `e_j := 0`; moreover `|a x| < 2^-968`, so every intermediate is far from overflow.

   So `t_j`, `s_j` and `r̂_i` are small. Only that conclusion is used.
5. **BA64 accumulations.** These are upper bounds. If one overflowed to `+∞` it would be sound (Rule 7.1, Overflow) and reported as `unknown`. ∎ `[reasoned]`

**Theorem D1 (residual error bound).** Assume H0–H3. Let `F_i` be the set of `j` whose product `(i, j)` is flagged, and `c_i = |F_i|`. For every row `i`, the exact residual `r_i = b_i − Σ_j a_ij x_j` satisfies

```
|r_i − r̂_i|  ≤  u ( |r̂_i| + Σ_{j=1..n} |t_j| + Σ_{j=2..n} |s_j| )  +  u Σ_{j∈F_i} |h_j|  +  c_i η .
```

*Proof.*
1. For `j ∉ F_i`, Lemma D2 gives `a_ij x_j = h_j + e_j`. For `j ∈ F_i`, `e_j = 0`. Write `δ_j = a_ij x_j − h_j − e_j`; then `δ_j = 0` for `j ∉ F_i`. For `j ∈ F_i`, `|δ_j| = |a_ij x_j − fl(a_ij x_j)| ≤ u|h_j| + η` `[source: ORO (2.2)]`.
2. TwoSum is exact without overflow (Lemma D3), also under underflow `[source: ORO Thm. 3.4 (3.2)]`. So `p_{j−1} − h_j = p_j + q_j`, and hence `p_{j−1} − a_ij x_j = p_j + τ_j − δ_j` with `τ_j = q_j − e_j`.
3. Summing over `j = 1..n` with `p_0 = b_i` gives `r_i = p_n + Σ_j τ_j − Σ_j δ_j`.
4. Three rounding facts:
   - `t_j = fl(τ_j)`, so `|τ_j − t_j| ≤ u|t_j|` `[source: ORO (2.1), second form; exact on underflow]`.
   - `s_1 = t_1` exactly. For `j ≥ 2`, `|s_{j−1} + t_j − s_j| ≤ u|s_j|`, so `|Σ_j t_j − s_n| ≤ u Σ_{j≥2} |s_j|`.
   - `|p_n + s_n − r̂_i| ≤ u |r̂_i|`.
5. By the triangle inequality,
   `|r_i − r̂_i| ≤ |p_n + s_n − r̂_i| + |Σ t_j − s_n| + |Σ τ_j − Σ t_j| + Σ_j |δ_j|`.
   Inserting the bounds from steps 1 and 4 gives the claim. ∎ `[reasoned]`

**Evaluation in BA64** (sq0h.ba64; upward, in this order). All terms are non-negative magnitudes; `η` and `c_i η` are exact.
1. `acc = |t_1|`.
2. For `j ≥ 2`: `acc = up(up(acc + |t_j|) + |s_j|)`.
3. `acc = up(acc + |r̂_i|)` and `err_i = up(u · acc)`.
4. If `c_i > 0`:
   - `S_i = Σ↑_{j∈F_i} |h_j|`, summed upward in increasing `j`, the first term entering unchanged;
   - `err_i = up(err_i + up(up(u · S_i) + c_i η))`.
5. `|r_i| ≤ up(|r̂_i| + err_i)`, and `‖r‖_∞ ≤ max_i up(|r̂_i| + err_i)`.

These steps, in this order, fix the bits of `err_i`. The order is not BA64 Rule 7.1 item 3's canonical order of D1's formula as written, which would be `|r̂_i|` first, then `Σ|t_j|`, then `Σ|s_j|`. Both orders are sound, but they give different `err` bits:
- on 4,531 of 4,968 rows in review dot2-proof's run `[source: docs/reviews/dot2-proof.md §1, "BA64 evaluation"]`;
- on 2,851 of the 3,410 unflagged rows in `test_ba64_evaluation_order_is_documented_steps`. That test also checks that the module equals a scalar transcription of steps 1–5 bit for bit, on 4,745 rows, 1,335 of them with flagged products `[computed]`.

§9.1 therefore names the step order (review dot2-proof F8).

**Size of the bound.**
- By ORO's (5.2), `Σ_j |t_j| ≲ n u (|b_i| + Σ_j |a_ij||x_j|)`, and `Σ_{j≥2} |s_j| ≤ n · max_j |s_j|`.
- So the error term is `u|r̂_i| + O(n² u²) N_i` in the worst case, against `γ_{n+1} N_i ≈ n u N_i` for the binary64 route. ORO's a priori bound has the same order (`γ_n²` in Prop. 5.5) `[reasoned from ORO (5.2); source: Prop. 5.5]`.
- The `n²` is attained up to a constant. Take one row with `b = 1`, `a_1j = 1`, `x_j = 0.75·2^-53`. Then `t_j = 2^-55` and `s_j = j·2^-55` exactly, and the term beyond `u|r̂_i|` is at least `n(n+1)/8 · u² N_i` for `n` = 40, 400 and 4000 `[computed: test_rounding_term_order_is_n2_u2]`. The true error is 0 there. The bound is a posteriori and stays sound; only its size is at issue.
- This is ORO's "as if computed in twice the working precision" (u² = 2^-106), with a constant that grows like `n²`. The descriptor's `precision.u = 2^-106` means exactly that. It is not a unit roundoff for a `γ_{n+1}` model: read that way it understates the worst-case term by a factor of about `n/8` (review oro-source-check R1, dot2-proof F4; `advisory.precision_note` says so).
- Compared with ORO's floating-point bound, Dot2Err (Cor. 5.9): the Theorem D1 bound was at most 1 ulp above it on every compared row (max ratio `1 + 2^-52`), and 0.31 of it at the median `[computed: test_residual_bound_sound_random, 9,123 rows, 3,060 cases]`. On the first 3,000 cases (the reviewed run) these figures were 8,923 rows and 0.30.

## 6. Behaviour at underflow and overflow

| Situation | Behaviour |
|---|---|
| Ordinary data (`ulp(a)ulp(x) ≥ 2^-1074`, including subnormal `a` with `\|x\| ≥ 2^52`) | Exact EFT products (Lemma D2), no extra term |
| Flagged products (`\|a x\| < 2^-968`) | Low part dropped. `u\|h\| + η` added per product. In such rows `r̂` can differ from ORO's Dot2, so ORO's Prop. 5.5 is not claimed for them |
| Products that round to 0 | Covered. In uncertainty.md §6.3's example (eight products `2^-500 · 2^-575(1 − 2^-52)`), `r̂ = 0` while `r ≠ 0`, and the bound `≥ \|r\|` `[computed: test_underflow_term_needed]` |
| Additions in the subnormal range | Exact (ORO §2). The `u·\|computed\|` bound holds, so no extra term is needed |
| Bound arithmetic below about `2^-1000` | Each `up` adds about one `η`. Bounds there carry a few `η` of rounding. They were never looser than the binary64 bound: 271 such cases out of 3,060, minimum ratio binary64/dot2 = 1.0000000000000002, median 1.007 `[computed: test_residual_bound_sound_random; python3 -m sq0h.verifiers.dot2_families]`. On the first 3,000 cases there were 265 such cases, with the same minimum and median. |
| Entries above `2^995`, or `‖A‖‖x‖ + ‖b‖` above `2^1016` | `Inapplicable`, so `unknown` with a reason naming H2 or H3. A power-of-two pre-scaling would extend the domain; it is not built |
| BA64 upper bound overflows | `+∞`, so `unknown` ("bound overflowed to +inf"), as in linsolve.py |

## 7. Results

### 7.1 Soundness of the residual bound

**Command:** `cd implementation/harness && python3 -m pytest -q -s tests/test_residual_dot2.py -k sound_random` (about 25 s on the shared host).

**Cases.** 3,060 cases, sizes 1–40, in twelve families of 255 each. The generator is `sq0h.verifiers.dot2_families.make_case`, seed 20261202. The families are:
- linear solves, at unit scale and scaled by up to `2^±600`;
- random data with large residuals;
- subnormal-range products;
- subnormal entries times large `x`;
- mixed ranges from `2^-2148` to about `2^1060`;
- near overflow, with entries up to `2^995` and `b` up to `2^1016`;
- GenDot-style cancellation, with `b` the exact dot product rounded or `b = 0`;
- integer systems with `r = 0` exactly;
- sparse and signed-zero data;
- rectangular `A`.

Cases 0–2,999 are the 3,000 cases of the reviewed run. The stream is consumed in order, so they are a prefix of these.

**Reference.** The exact residual in `fractions.Fraction`.

**Sample size** (corrected; review dot2-proof F2):
- The trials are the *applicable* cases, where H1–H3 hold and a bound is computed. An inapplicable case cannot violate the bound.
- The target is a one-sided 95% Clopper–Pearson upper bound of 1e-3 on the per-case violation rate. That needs `stats.zero_failure_sample_size(1e-3)` = 2,995 applicable cases with zero violations.
- The earlier text said "0 of 3,000 … 1.0e-3; N chosen as 2,995". In fact only 2,942 of those 3,000 cases were applicable, so the bound was 1.02e-3, just above the target.
- N is now 3,060, which gives 3,002 applicable cases. The test computes the bound on the applicable count and asserts that it meets the target.
- N was set by looking at the applicable count for this seed. Applicability depends only on H2/H3, never on whether the bound holds, so this choice does not bias the violation count `[reasoned]`.

**Results** `[computed: the command above, 2026-12-02]`:
- **Violations:** 0 of 3,002 applicable cases.
  - The one-sided 95% Clopper–Pearson upper bound on the per-case violation rate is 9.97e-4.
  - The rate it bounds is the violation rate averaged over the twelve families, weighted by their applicable counts, under this generator only.
  - Zero violations is not a zero probability. The proof is the argument; the test checks the implementation.
- **Inapplicable:** 58 cases (34 near-overflow, 24 mixed-range), each only where H2 or H3 fails, which the test confirms in exact arithmetic. All 58 are among the first 3,000 cases.
- **Flagged products** occurred in 740 cases (724 in the first 3,000).
- **ORO's published claims**, checked on the same data. Zero counts here are cross-checks on this distribution, not proofs:
  - Prop. 5.5, with its `5(n+1)η` term, on rows without flagged products: 0 violations.
  - Cor. 5.9 (literal Dot2Err), on every 6th case with `max|b_i| ≤ 2^995`: 0 enclosure failures.
  - `r̂` equal to the literal Alg. 5.3 on every unflagged row checked.

**Power against planted defects** (review dot2-proof F3) `[source: docs/reviews/dot2-proof.md §3, exact Fraction evaluation of each mutant, first 3,000 cases]`. The random test has almost no power against some defects in the bound:
- **Dropped `u Σ|t_j|`:** detected in 8 of 2,942 applicable cases, and never in the reviewer's adversarial families.
- **Dropped `|t_1|` alone, or `|s_2|` alone:** never detected.
- **Flag threshold moved one binade in the unsound direction (`< 2^-1075`):** never detected.
- **For comparison:** a dropped `u|r̂|` was detected in 1,267 cases, and a halved `u` in 1,132.

So "0 violations" says little about those terms. They are carried by the proof, and since 2026-12-02 by deterministic regression tests:
- **`test_sigma_t_witness_row`.** This is the reviewer's 1×2 witness row. Recomputed in exact arithmetic without the `u Σ|t_j|` term, the bound is 2.48e-33, below the exact error 3.08e-33. Theorem D1's bound, 2.46e-32, covers it.
- **`test_flag_threshold_boundary_pairs`.** It uses 2,003 pairs at `ulp(a)·ulp(x) = 2^-1074` and 2,003 pairs at `2^-1075`: normal and subnormal factors, extreme significands, and hand-picked corners.
  - At `2^-1074`: all exact and unflagged.
  - At `2^-1075`: all flagged, and 466 inexact (23%, 95% CP 21–25%).
  - On rows `b = fl(a x)`, the exact evaluation of the unsound-threshold mutant violates on 415 of the `2^-1075` pairs, and the module covers all of them.
  - The 0 inexact products at `2^-1074` check the implementation on these pairs only. Lemma D2 is the argument. As a rate it would bound inexactness by 1.5e-3 (one-sided 95%) for this pair generator.
- **`test_ba64_evaluation_order_is_documented_steps`:** the step order of §5 (F8).
- **`test_rounding_term_order_is_n2_u2`:** the `n²` order (§5).

Not covered deterministically: dropping `|t_1|` alone, or `|s_2|` alone. Killing planted defects measures test power for those defect classes only. It does not show that the code is free of defects.

**Tightness.**
- **dot2 vs binary64:** in no applicable case was the dot2 bound more than 4u above the binary64 bound (binary64 bound `≥ 2^-1000`).
- **Overall ratio** (binary64/dot2, over the 3,002 applicable cases): minimum 1.0, median 1.04, maximum `+∞`. Many cases have a large residual, where both bounds are about `‖r‖`. The `+∞` comes from the integer-exact family, where the binary64 bound is large and the dot2 bound is a few `η`.
- **By family** `[computed: cd implementation/harness && PYTHONPATH=. python3 -m sq0h.verifiers.dot2_families, 2026-12-02; review dot2-proof F7]`. The script uses the test's generator and cases, and prints all twelve families:

  | family | applicable | ratio min | ratio median | ratio max | median, first 3,000 cases (`--cases 3000`) |
  |---|---|---|---|---|---|
  | linear solves (`solve`) | 255 | 6.17 | 20.5 | 57.6 | 20.5 |
  | random data, large residual (`random`) | 255 | 1.0 | 1.0 | 1.0 | 1.0 |
  | GenDot-style, `b` = rounded exact dot product (`cancellation`) | 255 | 5.59 | 2.83e16 | 5.76e17 | 2.78e16 |
  | GenDot-style, `b = 0` (`cancel-zero-rhs`) | 255 | 1.0 | 1.21e14 | 7.29e17 | 4.13e14 |

  Notes on the table:
  - The earlier text gave 20.5, 2.8e16, 4.1e14 and 1.0. Those are the first-3,000 values, rounded, and the script reproduces them.
  - The `cancel-zero-rhs` median moved from 4.13e14 to 1.21e14 with 5 more cases, because that family's ratios span 1 to 7.3e17. Read its median as an order of magnitude, not a stable statistic.
  - No interval is given: the families are fixed constructions, not a sample from a population of interest.

### 7.2 Tightness on public dev instances, at an equivalent guarantee

The ratio is the binary64-route bound divided by the dot2-route bound, for the same statement on the same `x̂ = numpy.linalg.solve(A, b)`. With exact inputs (`eps_A = eps_b = 0`), every final bound is proportional to the residual bound. So the backward, approximate-inverse and condition-estimate ratios equal the residual ratio up to rounding.

**Command:** `cd implementation/harness && PYTHONPATH=. python3 -m sq0h.verifiers.residual_dot2 --n 8` (add `--rows` for per-instance rows; about 1 s).

| dev set `linsys-dev-v1` | instances | ratio min | ratio median (95% CI) | ratio max |
|---|---|---|---|---|
| n = 8 | 60 | 6.48 | 20.2 (16.5, 27.4) | 79.3 |
| n = 32 | 60 | 7.34 | 41.3 (25.7, 52.6) | 122.7 |
| n = 128 (no reference; AI route applicable on 57) | 60 | 13.2 | 103.4 (42.4, 144.7) | 385.6 |

`[measured: the command above for n = 8; compare_dev(32) and compare_dev(128, with_reference=False) for the other rows, 2026-12-02]`. The median CI is the order-statistic interval of `sq0h.stats.median_ci`. It assumes the dev instances are i.i.d. draws from the generator's distribution. They are in fact stratified by class and κ, so read it as indicative.

**How close the bounds come to the truth** (n = 8, 60 instances, reference `x*` to about 30 digits, exact `η`) `[measured]`:

| Quantity | min | median | max |
|---|---|---|---|
| certified backward `η̂`, dot2 / true backward error | 1.00 | 1.00 | 1.00 (three significant digits) |
| certified backward, binary64 / true | 6.48 | 20.2 | 79.3 |
| certified forward (approx-inverse), dot2 bound / true error | 1.36 | 6.0 | 9.1e4 |
| certified forward, binary64 / true | 17.3 | 131 | 1.2e6 |
| modelled forward (condition-estimate ×10), dot2 / true | 13.3 | 60 | 9.1e5 |

The forward bound's remaining slack is `‖A⁻¹‖‖r‖` against `‖A⁻¹r‖`, a norm-wise overestimate. The residual no longer contributes to it. Rump's sharper form `‖R r‖/(1 − θ)` (uncertainty.md §6.3) would attack that slack. It is not built.

**False alarms on the producer's true a priori model claims.** The claims are those of `sq0h.experiments.linsolve_mutation`: forward `2 n u κ_∞ ‖x̂‖`, backward `2 n u`. Rates over the instances whose claim is true, with Clopper–Pearson 95% intervals `[measured: same command]`:

| route | n = 8 | n = 32 |
|---|---|---|
| condition-estimate, binary64 residual | 60/60 = 1.0 (0.940, 1) | 60/60 (0.940, 1) |
| condition-estimate, dot2 residual | **0/60** (0, 0.060) | **0/60** (0, 0.060) |
| approx-inverse, both residuals | 0/60 (0, 0.060) | 0/60 (0, 0.060) |
| rigal-gaches, both residuals | 0/60 (0, 0.060) | 0/60 (0, 0.060) |

60 instances per size is the whole public dev cell set at that size. No sample size was chosen. The interval width is what 60 gives. A miss or false-alarm rate under mutation needs the full campaign re-run with the dot2 methods, which is the parent's logged measurement. The n = 8 rows of both tables reproduce unchanged at verifier 0.2.0 `[measured: the command above, 2026-12-02, dry run, not a log record]`.

**Misses of the modelled route, and what "equivalent guarantee" covers** (review dot2-adversarial F3). The tables above report fewer false alarms but no miss rate. Same statement is not the same guarantee for a `modelled` method. Its guarantee also depends on how often the modelling assumption fails (dgecon estimate × safety factor `≥ ‖A⁻¹‖`). The binary64 residual's `γ` slack, about `n` times the true residual, used to hide estimator underestimates. The dot2 residual removes that slack.

On exactly solved systems (`n ≤ 6`, exact forward error in `Fraction`), the reviewer measured the condition-estimate bound below the exact forward error `[source: docs/reviews/dot2-adversarial.md §3.3; verifier before 0.2.0; 95% Clopper–Pearson]`:

| run | systems | dot2 residual | binary64 residual |
|---|---|---|---|
| eight families | 22,714 | 111 = 0.49% (0.40%, 0.59%) | 1 = 0.0044% (0.0001%, 0.025%) |
| near-dependent family only | 1,714 | 111 = 6.5% (5.4%, 7.7%) | 1 = 0.06% (0.001%, 0.32%) |
| near-dependent, `n` = 2..6, second run | 3,287 | 181 = 5.5% (4.8%, 6.3%) | 17 = 0.52% (0.30%, 0.83%) |

The other seven families had 0 below-truth cases for both routes in 3,000 systems each. As a rate that is at most about 1.0e-3 per family (one-sided 95%), for those generators only.

Every one of the 181 dot2 misses had `rcond < 6e-17`, below `u`, so the systems were numerically singular, and the certified approximate-inverse route was `unknown` on all of them. No certified claim is contradicted.

**Status:**
- **The claim.** The dot2/binary64 condition-estimate pair is **not** claimed to be at an equivalent guarantee. The two certified pairs are, each conditional on its own proof (module docstring).
- **The 0.2.0 refusal.** 0.2.0 makes both modelled routes refuse (kind `unknown`) when `n u κ̂ ≥ 2^-7`, with `κ̂ ≈ 1/rcond` from dgecon, that is when `rcond ≤ n · 1.4e-14` or so.
  - The 181 misses of the second run had `rcond < 6e-17`, so `n u κ̂ > 1.8 n`, and all of them fall in the refused region `[reasoned from the reported rcond range, not re-run]`.
  - For the first run's 111 misses the review reports only `rcond < 1e-13`. That is inside the refused region only when `rcond ≤ n · 1.4e-14`, so for those misses coverage is not established.
- **Not yet done.** The miss rates at 0.2.0 have not been re-measured, and the refusal has not been independently verified. F3 is therefore confirmed, **not mitigated** (D24).

### 7.3 Cost: method versus vehicle

**Method** `[reasoned]`:
- The Dot2 residual costs about 25 n² flops (ORO: 25n − 7 per dot product).
- The bound adds about 6 n² (absolute values, upward additions), H3's norm pass 2 n², and the flag test (`frexp`) n². Total: about 34 n².
- The binary64 route costs about 2 n² for the residual plus 5 n² for the bound: about 4–5× fewer operations.
- With a hardware FMA, TwoProduct costs 2 flops (ORO Alg. 3.5). Dot2 then drops to about 10 n². The EFT results are unique: `e = a x − h` exactly, for every unflagged product. So an FMA-based TwoProduct would produce the same bits as ORO's Alg. 3.3, even though BA64 Rule 7.1 says "no FMA" (§9).
- Both routes stay O(n²). The O(n³) approximate-inverse part (θ, ‖R‖) is unchanged.

**Vehicle** `[measured, indicative only; single-threaded BLAS; shared host; 41 or 9 repetitions, median]`:

```
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python3 -c '...'  # residual_dot2 vs ba64.residual_norm_bound_inf
```

- **Residual plus its bound:** dot2 costs 2.2× (n = 8), 1.7× (n = 32), 3.1× (n = 128) and 2.0× (n = 512) the binary64 route. Absolute times were 215 µs, 700 µs, 5.4 ms and 30 ms.
- **Interpreter overhead:** at n ≤ 32 the cost is mostly per-call overhead (about 30 numpy calls per column), not arithmetic.
- **Status:** these numbers are not records. The parent runs logged measurements alone.

## 8. Is `derivation: certified` justified?

The verifier-interface draft says `certified` "requires every hypothesis to be checked at run time and bound arithmetic rounded upward" `[source: verifier-interface/SPEC.md §2, ws/formal @ 09f4922]`.

**What is checked:**
- H1–H3 are checked at run time, including, since 0.2.0, the binary64 input domain (H1). That fix is not yet independently verified.
- H4 cannot fail; it is accounted for.
- The bound is evaluated in BA64.
- θ < 1 is checked, as before.

**What is not checked at run time:**
1. **The vehicle's arithmetic (H0).** H0 assumes each numpy elementwise call is a single correctly rounded binary64 operation.
   - **Probes only.** `check_eft` and `check_fp_mode` probe this on fixed inputs only. The binary64 route and every BA64 evaluation rest on the same assumption. IEEE 754's correct-rounding clause is itself `[unverified]` in uncertainty.md §7.
   - **Who probes.** The probes run in `check()` and in the drivers, not in `residual_dot2()` (§4).
   - **A mode change after the probe** is not seen.
   - **DAZ.** Before 0.2.0 the probes could not see DAZ, and `check()` passed false statements under it (review dot2-adversarial F1). The 0.2.0 bit-pattern probes are not yet independently verified.
2. **The proofs.** Theorem D1 and Lemmas D2 and D3 are `[reasoned]` by this session.
   - **Reviews.** Two adversarial reviews checked them (dot2-proof: holds with the corrections in §10; oro-source-check: an independent derivation matches). Both reviewers share the author's model family, so this is not independent verification.
   - **Sources.** The cited results are `[source]`: Knuth's TwoSum, and the TwoProduct that ORO attributes to Veltkamp via Dekker 1971, both through ORO Thm. 3.4.
   - **Common cause.** A proof error would be a common cause across every use of this route. The random test bounds its observable effect on the tested distribution only, and it has little power against some terms of the bound (§7.1, "Power against planted defects").
3. **The input bounds `eps_A`, `eps_b`.** They come from upstream, as in linsolve.py.
4. **Condition-estimate route.** The estimator's quality and the safety factor are modelling assumptions, which is why that route stays `modelled`. With a producer-supplied LU, its validity also depends on that evidence (D-exp-framework-04 amendment 1).

**Verdict** `[reasoned]`: `certified` holds to the same degree as for linsolve.py's certified routes, plus one dependency, the correctness of Theorem D1. That dependency should be reviewed by formal before any gate relies on it. The two unsound findings at the run-time boundary are fixed in code at 0.2.0 but not yet independently verified, so they count as confirmed, not mitigated (D24):
- the H0 probes blind to DAZ (dot2-adversarial F1);
- the unchecked binary64 input domain (dot2-proof F1, dot2-adversarial F2).

**Assurance trade-off** `[reasoned]`:
- **No producer evidence is reused.** The dot2 route uses no producer evidence beyond what its binary64 counterpart already uses.
- **Less slack.** The bound has much less slack than the binary64 bound: the binary64 route's γ term was about 20× the true residual. The dot2 bound therefore relies more on everything else being right:
  - on the EFTs being exact. An arithmetic fault in a low-order part (for example a transient bit flip) that the binary64 slack would have absorbed can make it unsound;
  - for the modelled route, on the condition estimate. Review dot2-adversarial F3 measured this case (§7.2).
- **Fault model.** Neither route claims coverage of arithmetic faults in the verifier's own host. Under that fault class the two are not equivalent, and the difference is untested.

**Independence (D-ref-impl-01).**
- **Shared with linsolve.py and with numpy- or LAPACK-based producers:** host, Python interpreter and numpy; LAPACK only through R (applicability only) and `dgecon` (condition-estimate route).
- **Not shared:** the residual path uses no BLAS or LAPACK.
- **Measurements:** no failure-correlation measurement exists. Report "not independent".

## 9. Friction and proposals for formal

1. **uncertainty.md §6.3 and BA64 Rule 7.1 item 4** define `r̂` as `fl(b − Σ a x)` in canonical order, and its bound as the γ_{n+1} formula. This route computes `r̂` differently and bounds it by Theorem D1. A conforming checker that follows the spec text would not reproduce these bits. Proposal: add an EFT residual profile as a named alternative, so that two implementations agree bit for bit. The profile has three parts:
   - §3's algorithm, in its fixed order;
   - Theorem D1;
   - the BA64 evaluation of D1's bound in the order of §5, "Evaluation in BA64", steps 1–5: `|t_1|`; then for `j ≥ 2`, `up(up(acc + |t_j|) + |s_j|)`; then `|r̂_i|`; then `u·`; then the flagged term.

   The profile must name that step order, not D1's formula as written. Rule 7.1 item 3's canonical order for the formula (`|r̂|`, then `Σ|t|`, then `Σ|s|`) is also sound but gives different `err` bits on most rows (review dot2-proof F8; §5) `[computed: test_ba64_evaluation_order_is_documented_steps]`.
2. **The verifier-interface `precision` field** is one number per check. This check uses binary64 BA64 (u = 2^-53) for θ and norms, and an EFT residual that is "as if computed in twice the working precision" (u² = 2^-106), with a constant that grows like `n²` (§5). The descriptor reports `u = 2^-106` without `etype` and explains it in `advisory.precision_note`, including the `n²` constant. Formal may want:
   - a residual precision and a bound-arithmetic precision as separate fields;
   - a way to state that a precision is not a unit roundoff for a `γ_n` model.
3. **Rule 7.1's "no FMA".** An FMA-based TwoProduct returns the same bits as ORO's Alg. 3.3 (Veltkamp's product, per ORO) for every unflagged product, because the exact error term is unique. The rule could allow FMA inside EFTs whose result is exact. That would cut the method cost by about 2.5× in a compiled vehicle (§7.3).

## 10. Corrections after the 2026-12-02 reviews

The reviews are in `docs/reviews/`. "Text" means that only this note, comments, docstrings or the descriptor's `advisory` text changed; the computed bound did not. A finding whose code fix is in 0.2.0 counts as confirmed, not mitigated, until the fix is independently verified (D24).

| Finding | What was wrong | Correction | Where |
|---|---|---|---|
| dot2-proof F2 | Clopper–Pearson bound computed over all 3,000 cases. Only 2,942 were applicable, so the bound was 1.02e-3, not 1.0e-3. | N raised to 3,060 (3,002 applicable). The bound is now computed on the applicable count, and the test asserts it meets the target. | §7.1; `tests/test_residual_dot2.py`; `dot2_families.N_CASES` |
| dot2-proof F3 | The random test has almost no power against a dropped `u Σ\|t\|` term or an off-by-one flag threshold. | Deterministic regression tests: the `Σ\|t\|` witness row, and boundary pairs at `2^-1074` and `2^-1075`. Each is checked against the mutant evaluated exactly. Power stated in §7.1. Dropping `\|t_1\|` alone or `\|s_2\|` alone is still not covered deterministically. | §7.1; tests |
| dot2-proof F4, oro-source-check R1 | The rounding term was called linear in `n` in three places. It is `O(n² u²) N` in the worst case. `precision.u = 2^-106` was explained with the linear reading. | Text in all three places. `RESIDUAL_U_EFFECTIVE` comment and `advisory.precision_note` restated. Regression test for the order and the wording. | §1, §5, §9.2; module docstrings; descriptor |
| dot2-proof F5, oro-source-check R6 | Lemma D3 step 1 had a sign error. Step 4 cited (3.3) beyond its no-underflow hypothesis. §4's flagged-product bound was derived only for normal factors. | Sign corrected. Step 4 now goes through Lemma D2, or through `e_j := 0` for flagged products. Derivation via `ulp(v) ≥ 2^(E−52)`, checked over all exponent pairs. | §4, §5 |
| dot2-proof F6 | §4 said an H0 failure means no bound is computed, but `residual_dot2()` does not probe H0. | H0 is the caller's requirement. The note says who probes. | §4, §8; `residual_dot2` and `check` docstrings |
| dot2-proof F7 | The per-family medians had no committed script. | `sq0h/verifiers/dot2_families.py`, which also holds the generator the test imports. | §7.1 |
| dot2-proof F8 | §9.1 did not name the BA64 evaluation order. | §9.1 names steps 1–5. A bit-exact test pins them. | §5, §9.1 |
| oro-source-check R2 | Split and TwoProduct attributions were swapped relative to ORO. | ORO's attribution, with common usage noted. | §2, §7.3, §8, §9.3; code docstrings |
| oro-source-check R3 | "as in ORO's (5.4)–(5.9)" overstated the correspondence. | Theorem D1 described as a Wilkinson-style running-error analysis. Only (5.9)'s first step is cited. | §2 |
| oro-source-check R4 | The equivalence with literal Dot2 needs `\|b_i\| ≤ 2^995`. | Condition added. | §3; module docstring |
| oro-source-check R5 | (3.4) was paraphrased as "≤ 5 eta". | The sentence on p. 8 and (3.4) are quoted separately, with how they differ. | §2 |
| oro-source-check (provenance, S1, S2) | The DOI was "not fetched". The gaps in Cor. 5.9's proof and in (5.6) were not mentioned. | DOI confirmed via CrossRef, per the review. Gaps noted; neither is relied on. | §2 |
| dot2-adversarial F3 | "Equivalent guarantee" was claimed for all three pairs. The modelled dot2 route misses about 10 times as often on numerically singular input. | Equivalence claimed for the certified pairs only. Miss rates reported. 0.2.0 refusal: confirmed, not mitigated. | §7.2, §8; module docstring |
| dot2-adversarial F4 | Inputs were read through views at several times. | 0.2.0 copies them at entry (code by the parent; not independently verified). Text added. | §4; module docstring |
| dot2-proof F1, dot2-adversarial F1/F2 | Unsound at the run-time boundary: the input domain was unchecked, and the probes were blind to DAZ. | Code fixed in 0.2.0 by the parent, not in this text pass. Text now states the 0.2.0 checks and their status. | §4, §8; module docstring |
