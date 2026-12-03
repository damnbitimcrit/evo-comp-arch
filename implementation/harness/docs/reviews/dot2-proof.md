# Review dot2-proof: Theorem D1, Lemmas D2 and D3 (residual-dot2.md)

- **Reviewer:** adversarial reviewer, exp-framework workflow, 2026-12-02. Not the author of the reviewed code or proofs.
- **Reviewed:** `docs/residual-dot2.md` (Theorem D1, Lemmas D2–D3, H0–H4) and `sq0h/verifiers/residual_dot2.py` at `ws/exp-framework` e5324b4; `sq0h/ba64.py`; formal's `architecture/spec/uncertainty.md` §6.3 and §7 (`ws/formal` @ 09f4922).
- **Primary source:** Ogita, Rump, Oishi 2005, the author copy. The SHA-256 matches the doc (`56e897ff…74255cfcc`) `[measured: sha256sum]`. Read: §2 (2.1)–(2.3), §3 Alg. 3.1–3.3 and Thm. 3.4, §5 (5.1)–(5.9), Prop. 5.5, Alg. 5.8 and Cor. 5.9 `[source]`.
- **Reproducer:** `tests/test_review_dot2-proof.py`. It has 3 tests, and all 3 fail on the current code (finding F1).

## Verdict

**The proof holds with corrections.** I found no gap in Theorem D1, Lemma D2 or Lemma D3 that lets the bound fall below the truth on binary64 inputs. I could not break it on 542,516 adversarial cases, and every check used exact `Fraction` arithmetic. The corrections are:
- a sign error in one step of Lemma D3;
- two citations or derivations that are loose but harmless;
- one unchecked domain hypothesis in the code (F1, which can produce a wrong `pass` on non-binary64 input);
- several overclaims or weak spots in the evidence and the comments.

F1 is **confirmed, not mitigated**.

## 1. Step-by-step check of the proof

### Lemma D2 (TwoProduct is exact when ulp(a)·ulp(x) ≥ 2^-1074)

**C1.** If `z` is a multiple of `g ≥ 2^-1074`, then `RN(z)` is a multiple of `g`. The case split is complete:
- if the spacing at `|z|` is at least `g`, every candidate result is a multiple of `g`, including the case where `z` rounds up to `2^(E+1)`;
- if the spacing is smaller than `g`, then `z` is representable.

`[reasoned]`

**C2.** For such `z`, binary64 RN equals RN with an unbounded exponent:
- for `|z| ≥ 2^-1022` the grids coincide on both sides of `z`, and ties-to-even agrees;
- for smaller `|z|`, `z = k·2^-1074` with `|k| < 2^52` is exact in both.

`[reasoned]`

**Induction.** Every exact intermediate of Split(a) is a multiple of `ulp(a)`, every intermediate of Split(x) is a multiple of `ulp(x)`, and every intermediate of the product is a multiple of `G`. This is correct; I checked each of the 5 products and the 4 subtractions against ORO Alg. 3.2–3.3 `[source]`.

**Dekker's theorem.** In unbounded-exponent RN arithmetic, Dekker's theorem then applies. ORO (3.3) states it "if no underflow occurs", which holds trivially there `[source]`.

**The flag rule sits exactly at the boundary** `[measured: scratchpad probe, 200,000 random pairs per value, mantissas uniform, normal and subnormal factors]`:

| `ulp(a)·ulp(x)` | inexact TwoProduct (exact `Fraction` check) | flagged by the code? |
|---|---|---|
| 2^-1073 | 0 / 200,000 | no |
| 2^-1074 | 0 / 200,000 (95% one-sided CP upper 1.5e-5; Lemma D2 proves 0) | no |
| 2^-1075 | 50,171 / 200,000 (95% CP 0.249–0.253) | yes |
| 2^-1076 | 99,762 / 199,821 | yes |

So moving the threshold by one binade in the unsound direction makes about 25% of products at the new boundary inexact, and those products would get no error term.

The repository's own Lemma D2 test (`test_two_product_exact_when_not_flagged`) has only 15 of its 20,000 pairs exactly at `G = 2^-1074` `[computed: same seed, counted]`. Its evidence at the boundary is therefore thin. The threshold itself is pinned by `test_flag_matrix_matches_scalar_rule`.

`ulp_exponent` returns the correct exponents for subnormals and powers of two. The checked values were 2^-1074, 3·2^-1074, 2^-1023, 2^-1022, the largest subnormal, 1 and 2^995 `[measured: np.frexp vs math.frexp]`.

### Lemma D3 (no overflow)

The constants hold:
- `(2^27+1)·2^995 < 2^1023`;
- the partial products are at most `16|ax| ≤ 2^1020`, and the differences stay below `2^1021`, `2^1022` and `2^1023`, with the last at most `1.125·2^1023`;
- `|p_j| ≤ (1+u)^(j+1) S_j ≤ 2K` by induction, with `S_j = |b_i| + Σ_{k≤j} |a_ik x_k|`.

`[reasoned]`

Corrections:
- **D3.1 (sign).** The doc says `|c − d| = |v − ((c − v) − d)|`. The identity is `c − d = v + ((c − v) − d)`, so the equality as written is false. The inequality that follows, `≤ |v| + u|c − v|`, holds for both signs, so the bound survives.
- **D3.4 (citation).** "By Thm. 3.4 … `|e_j| ≤ u|h_j|`" cites (3.3), which assumes no underflow.
  - For unflagged products that underflow, the correct reason is Lemma D2: if `|ax| < 2^-1022`, then `ax` is representable and `e = 0`.
  - For flagged products, `e := 0`.
  - Only the conclusion "small" is used, so the conclusion stands.

**Probe at the corners of H2/H3** `[measured: scratchpad]`. Entries were at `2^995` and `nextDown(2^995)`, with `|ax| + |b|` within `2^-48` (relative) of `2^1016`, in both signs and in 2×2 rows. Results:
- 36 rows checked, every TwoProduct exact, no floating-point exception, bound covers;
- at exactly `|ax| + |b| = 2^1016`, the two upward roundings in `K` make H3 refuse. This is correct and conservative.

### Theorem D1

**Step 2.** TwoSum is exact without overflow, also under underflow `[source: ORO Thm 3.4 (3.2)]`.

**Step 3.** The sum telescopes: `r_i = p_n + Σ τ_j − Σ δ_j`. I re-derived the signs `[reasoned]`.

**Step 4.** The three rounding facts are correct:
- `|τ_j − t_j| ≤ u|t_j|` holds for every `j`, including `j = 1`; this is (2.1), second form;
- `s_1 = t_1` is exact, so the `s` sum starts at `j = 2`;
- the final rounding gives `u|r̂|`.

No index is off by one. There is no γ, so the theorem itself needs no `n·eps < 1`. `n ≤ 2^40` is used only in Lemma D3 `[reasoned]`.

**Step 1 (flagged products).** The bound `|ax − fl(ax)| ≤ u|h| + η` is ORO (2.2), second form, with `η = 2^-1074`. The true underflow error is at most `2^-1075`, so this is generous `[source]`.

**Each term is needed.** Three witnesses `[computed: scratchpad witness_t.py, mutants.py]`:
- **Without `u Σ|t_j|`, the bound fails on a 1×2 row with no flagged products.**
  - The row is:
    - `b = 0x1.4036081c9cd9dp+0`;
    - `a = (0x1.f25e669ef9159p+0, 0x1.937262b3b4543p-1)`;
    - `x = (0x1.30774cfc107dcp-6, 0x1.8a9d86c0790dep+0)`.
  - In that row `p_2 = 0`, and `t_1 ≈ −t_2` cancel in `s_2`.
  - The true error `|r − r̂|` is `3.08e-33`. The bound without the `t` term is `2.48e-33`. Theorem D1's bound (code) is `2.46e-32` and covers it.
- **Dropping `u|r̂|`, `u Σ|s_j|`, `u Σ_F |h_j|` or `c_i η`** gives violations in my search and in the repository's (§3).
- **The `c_i η` term** is also shown by the doc's own `test_underflow_term_needed`.

### BA64 evaluation

- **Direction.** Every operation is `vadd_up` or `vmul_up`, all terms are non-negative magnitudes, and `c_i η` is exact for `c_i ≤ 2^40`. The direction is upward, as claimed `[source: residual_dot2.py lines 283–314]`.
- **Order.** The order is the one documented in steps 1–5 (interleaved `|t_j|`, `|s_j|`, then `|r̂|`). It is **not** Rule 7.1 item 3's canonical order of D1's formula as written, which would be `|r̂|` first, then `Σ|t|`, then `Σ|s|`.
  - Both orders are sound.
  - They give different `err` bits on 4,531 of 4,968 rows `[computed: scratchpad, 300 random solves]`.
  - The doc does not claim Rule 7.1 order, but §9.1's proposal ("§3's algorithm and Theorem D1, with its fixed order") must name the step 1–5 evaluation order. Otherwise two conforming checkers disagree (§7 Determinism).

### Non-finite and rectangular data

- **Non-finite values.**
  - NaN or ±inf in `A`, `b` or `x` makes `residual_dot2` raise `Inapplicable` ("H1: non-finite input"), and `check` returns `unknown`/`fail`.
  - A NaN in `R` or in `eps_A` also gives `unknown` `[measured: scratchpad probe]`.
  - A non-finite `r̂` or row bound gives `Inapplicable` (§6 of the doc).
  - Overflow in a BA64 accumulation happens inside `np.errstate(over="raise")`. It raises and is reported as "H3: floating-point exception in the EFTs". That is sound (`unknown`) but mislabelled, and it is reachable only for `n` around `2^30` or more.
- **Rectangular data.**
  - `residual_dot2` handles `m ≠ n`, and Theorem D1 is per row.
  - `check` rejects non-square input as `unknown`.
  - My boundary family used rows of 1–4 by 1–19 columns, with 0 violations.
  - Nit: `b.reshape(-1)` silently accepts, for example, `b` of shape (2,2) against a 4×1 `A`.

## 2. Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| F1 | unsound (API boundary; not a Theorem D1 gap) | The binary64 input domain is assumed but not checked. `np.asarray(..., dtype=float64)` silently rounds integers above 2^53 and drops imaginary parts. The bound is then for other data. | confirmed by `tests/test_review_dot2-proof.py` (3 failing tests); not mitigated; pre-existing in `linsolve.check` |
| F2 | overclaim | §7.1 "0 of 3,000 … 95% CP upper bound 1.0e-3; N chosen as 2,995" | 58 cases were inapplicable and could not violate. The applicable N is 2,942, below the 2,995 target, and the bound is **1.02e-3** `[computed: stats.proportion_ci(0, 2942, sides="upper")]` |
| F3 | invalid-evidence (power) | The 3,000-case soundness test has almost no power against some planted bound defects (§3). Its "0 violations" therefore says little about the `Σ|t|` term or the flag threshold. | measured |
| F4 | overclaim | The module docstring (line 122) and the `descriptor` docstring say the rounding term is "O(n u^2)". The doc §5 says O(n² u²), which is correct: on a constructed family `err ≈ 0.125 n² u² N` for n = 10…4000 `[computed: scratchpad]`. The descriptor's `precision.u = 2^-106` hides this n² factor. | open |
| F5 | minor | Lemma D3 step 1: sign error (§1). Step 4 cites (3.3) beyond its hypothesis (§1). §4 "`|ax| < 2^-968` because `E_a + E_x < −970`" holds only for normal factors; for subnormal `a` the bound is `< 2^-970`, so the conclusion stands. | doc text |
| F6 | minor | The doc's §4 table says H0 failure means "no bound is computed". `residual_dot2()` itself runs neither `check_fp_mode` nor `check_eft`; only `check()` (unless `fp_checked=True`), `compare_dev` and the runner (`run.py`) do. | doc/code mismatch |
| F7 | minor | §7.1's per-family medians (20.5, 2.8e16, 4.1e14, 1.0) are tagged `[computed]` but no committed script produces them. I reproduced them from the test's generator (20.5, 2.78e16, 4.13e14, 1.0) `[computed: scratchpad perfam.py]`. The numbers stand; the provenance does not. | traceability |
| F8 | minor | The order in §9.1 must be pinned as the evaluation steps, not as D1's formula (§1, BA64 evaluation). | proposal text |

**F1 details.**

*Inputs and results.*
- **Integer input.** With `A = [[2**53+1]]`, `b = [2**53]`, `x = [1.0]`:
  - the exact residual is −1;
  - the code returns `r̂ = 0` and `err = 2^-1074`;
  - `check(…, M_RG)` passes the false backward claim `eps_A = eps_b = 1/4`.
- **Complex input.** With `A = [[1+1j]]`, `b = [0]`, `x = [1.0]`, the row bound is `1 + 2^-51` against `|r| = √2`.

*What this is and is not.*
- The code applies the theorem outside its domain; this is not a flaw in the theorem.
- The doc's design rule "else `Inapplicable`, never a silent failure" is still not met.

*Fix.* Reject non-`float64` dtypes, or values that change on conversion, with `Inapplicable`.

*Scope.* `linsolve.check` converts the same way, so the binary64 route has the same exposure.

## 3. Power of the evidence against planted defects

Each mutant changes one term of D1, and is evaluated **exactly** with `Fraction`, so BA64's extra ulps do not mask it. The unmutated row is `r̂` reproduced bit for bit from a scalar transcription of §3, with 0 mismatches. The table counts cases with at least one violated row `[computed: scratchpad mutants.py and mutants_repo.py]`.

| mutant | repo generator (seed 20261202), 2,942 applicable cases | my adversarial families, 36,293 cases |
|---|---|---|
| none (D1 as written) | 0 | 0 |
| drop `u|r̂|` | 1,267 | 29,181 |
| drop `u Σ|s_j|` | 608 | 273 |
| drop `u Σ|t_j|` | **8** (95% CP 0.0012–0.0054 per case) | **0** |
| drop `|t_1|` only / `|s_2|` only | 0 / 0 | 0 / 0 |
| drop `u Σ_F |h_j|` | 15 | 214 |
| drop `c_i η` | 250 (all from the `subnormal` family) | 52 |
| flag threshold `< 2^-1075` (one binade unsound) | 0 | 0 |
| `u` halved | 1,132 | 14,150 |

What this measures, per the owner's rule, is test power for these defect classes only. It does not show that the code is free of defects.

**Result.** Neither random search detects a dropped `Σ|t|`, a dropped `|t_1|`, or the off-by-one flag rule. Those terms are carried by the proof, by the hand-made witnesses in §1 (the `Σ|t|` row, and the boundary pairs at `G = 2^-1075`) and by the threshold unit test. They are not carried by the 3,000-case result.

**Recommendation.** Add the `Σ|t|` witness row and a set of boundary pairs at `G ∈ {2^-1074, 2^-1075}` to `tests/test_residual_dot2.py` as regression tests.

## 4. What I tried that did not break it

**Families.** Five adversarial families, all checked against the exact `Fraction` residual and requiring both `|r − r̂| ≤ err` and `|r| ≤ row_bound` per row:
- few-bit significands that create ties;
- products on both sides of the flag boundary, rectangular;
- subnormal multiples of 2^-1074 times integers up to 2^85;
- H2/H3 corners;
- exact cancellation of large terms.

**Results** `[measured]`:
- **Volume:** 3 seeds × 150 s, 542,516 cases, of which 532,700 were applicable (the rest were refused by H2 or H3).
- **Violations:** 0. The one-sided 95% CP upper bound is **5.6e-6** per case, for these families only. The number of cases was set by the time budget, not chosen in advance. The stopping rule does not depend on the outcomes.
- **Tightness:** the minimum `err / |r − r̂|` was 1.0000000000000007. The bound is attained to within a few ulps (ties in the final rounding), so there is no hidden slack that could be masking a missing term.

**Command:**
```
cd implementation/harness && PYTHONPATH=. python3 <scratchpad>/dot2rev/adv.py <seed> 150
```

**Also tried:**
- the repository's `tests/test_residual_dot2.py`: all pass, and the soundness summary matches the doc (0 violations, 58 inapplicable, 724 cases with flagged products, Dot2Err ratio max 1 ulp) `[measured: python3 -m pytest -q -s tests/test_residual_dot2.py -p no:cacheprovider]`;
- the transcription of ORO Alg. 3.1–3.3 in the code against the paper;
- the claims in the doc's §2 table against the paper text.

## 5. Claims that survive

- **Theorem D1 is sound on binary64 inputs under H0–H3,** with the corrections above. No γ is involved, and no `n·eps < 1` is needed.
- **Lemma D2 holds, and the flag rule `ulp(a)ulp(x) < 2^-1074` is exactly at the boundary:**
  - at 2^-1074: 0 of 200,000 pairs inexact;
  - at 2^-1075: 50,171 of 200,000 inexact.
- **Lemma D3's overflow argument holds,** after fixing the sign in step 1.
- **The code evaluates the documented bound upward,** in the documented order, with every term present: `u(|r̂| + Σ|t| + Σ_{j≥2}|s|) + u Σ_F|h| + c_i η`.
- **Non-finite inputs give `unknown`,** and rectangular rows are handled by `residual_dot2`.
- **The doc's §7.1 soundness numbers and per-family medians reproduce exactly,** apart from the CP denominator (F2).
