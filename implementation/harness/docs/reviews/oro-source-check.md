# Review oro-source-check: Ogita–Rump–Oishi 2005, as `residual_dot2.py` and `docs/residual-dot2.md` use it

- **Reviewer.** Adversarial reviewer in the exp-framework workflow, 2026-12-02. I did not write the reviewed code or proofs.
- **Reviewed files.**
  - All at `ws/exp-framework` HEAD `08595f3`. They are unchanged since `94b5870` (`git diff HEAD` is empty for them).
  - `sq0h/verifiers/residual_dot2.py`, SHA-256 `08e80354…f7d7`.
  - `docs/residual-dot2.md`, SHA-256 `11631ec6…0215`.
  - I also read `sq0h/ba64.py` (the upward-rounding helpers and the mode probes), and the ORO transcriptions and cross-checks in `tests/test_residual_dot2.py`.
- **Independence.**
  - I did not read the other reviews in `docs/reviews/` (`dot2-proof.md`, `dot2-adversarial.md`). The exception is five header lines of `dot2-proof.md`, which a directory-listing command printed.
  - I wrote section 5's derivation **before** opening `docs/residual-dot2.md`. I then compared it with the doc.
  - The reviewed author and I are the same model family. Our agreement is therefore evidence of a shared reading, not an independent proof, under the owner's rule that independence must be derived, not declared. Formal should still review Theorem D1, as the doc itself says (§8).
- **Files written.**
  - This file.
  - `tests/test_review_oro-source-check.py`, which fails on the current code (finding R1).
- **Not done.** No commit, and no measurement-log lines.

## 0. Source provenance

| Check | Result |
|---|---|
| Workflow copy `scratchpad/src-orrioi05/OgRuOi05.pdf` | SHA-256 `56e897ffce0a843ea531769d50b8466241ae4f01094b0ddf83d8fff74255cfcc`, 373,558 bytes, 34 pages, "TeX output 2005.11.22", dvipdfm `[measured: sha256sum, pdfinfo]` |
| Independent fetch from Rump's page, `https://www.tuhh.de/ti3/paper/rump/OgRuOi05.pdf` (HTTP 200, 2026-12-02) | Byte-identical: same SHA-256 and size `[measured: curl -L then sha256sum]`. I used curl through the agent proxy rather than WebFetch, because a checksum needs the raw bytes. Step 1 of the open-access waterfall (author copy); no shadow library was used. |
| Workflow text `scratchpad/orrioi05.txt` | Identical to my own `pdftotext -layout` of the PDF `[measured: cmp]` |
| Bibliographic data | CrossRef `api.crossref.org/works/10.1137/030601818`: "Accurate Sum and Dot Product", SIAM J. Sci. Comput. 26(6), pp. 1955–1988, authors Ogita, Rump, Oishi `[measured: curl, CrossRef]`. This confirms the DOI that docs §2 says "was not fetched". |

**Page numbers.** All page numbers below are the printed page numbers of the author copy (pp. 1–34). The journal version has the same page count (1955–1988). I did not check that pages correspond one to one, and the author copy may differ from the typeset version.

## Verdict summary

1. **The bound the code uses** (Theorem D1, evaluated in BA64) matches my independent derivation (D) term for term, in the same evaluation order (§5).
   - It relies only on ORO results inside their hypotheses: (2.1), (2.2), Thm. 3.4 (3.2), and Thm. 3.4 (3.3) for products shown (Lemma D2) to compute identically to the no-underflow case.
   - It deliberately does **not** rely on ORO's unproved underflow claim (3.4), on Prop. 5.5 or on Cor. 5.9.
   - I found no unsoundness.
2. **One overclaim (R1, reproducer test).** Three places state that the residual's rounding term is O(n u²) N. Two other places, and ORO, say O(n² u²). The bound's term reaches n(n+1)/8 · u² N `[computed]`. The descriptor's `precision.u = 2^-106` is justified with the O(n u²) reading.
3. **Five minor citation discrepancies** (R2–R6).
4. **ORO itself contains gaps that the repo does not depend on** (S1–S4):
   - The first inequality of (5.4) is false as printed. I have a counterexample, and Cor. 5.9's printed proof uses that inequality.
   - The 5η of (3.4) is asserted, not proved.
   - The underflow version of Prop. 5.5, (5.6), does not follow from the paper's own sketch with the constant 5n.
   - η/eps is called "the smallest positive normalized floating point number"; it is twice that.

## 1. What the source states about the error-free transformations

**Global hypotheses (§2, p. 5; §1.1, p. 1).**
- "Throughout the paper we assume a floating point arithmetic adhering to IEEE 754 floating point standard [2]. We assume that no overflow occurs, but allow underflow."
- eps = 2^-53 and eta = 2^-1074 for binary64.
- p. 6: "IEEE 754 arithmetic is not necessary if the error-free transformations TwoSum and TwoProduct … are available."
- **Rounding mode.** No section states the rounding mode as a hypothesis of TwoSum or TwoProduct. It is implicit:
  - in "IEEE 754" (default RN);
  - in (2.1)–(2.2) with |ε| ≤ eps = 2^-53, which is the RN bound;
  - in p. 5 ("This check is also performed in working precision and in rounding to nearest") and p. 13 ("in pure floating point in round to nearest").
- **Radix.** Radix 2 is implicit in "IEEE 754 … double precision" and eps = 2^-t. It is stated explicitly only for FastTwoSum.

**Elementary error models (p. 6).**
- (2.1), for ∘ ∈ {+, −}: |a∘b − fl(a∘b)| ≤ eps|a∘b| and ≤ eps|fl(a∘b)|. "Addition and subtraction is exact in case of underflow [13]."
- (2.2), for ∘ ∈ {·, /}: the same bounds plus eta.
- (2.3): the error of a product is a floating-point number, "where no underflow is assumed for multiplication".

**FastTwoSum (Alg. 1.1, p. 2).** "For floating point arithmetic with rounding to nearest and base 2, e.g. IEEE 754 arithmetic, Dekker [10] showed … that the correction is exact if the input is ordered by magnitude … provided |a| ≥ |b|." On p. 9 the error-free property is "only proved … if |π_{i−1}| ≥ |p_i|". The repo does not use FastTwoSum `[computed: grep]`.

**TwoSum (Knuth, Alg. 3.1, p. 7; Thm. 3.4 (3.2), p. 8).**
- x = fl(a+b), z = fl(x−a), y = fl((a−(x−z)) + (b−z)); 6 flops.
- (3.1): a+b = x+y and x = fl(a+b).
- p. 7: "The proof for that [23] is also valid in the presence of underflow since addition and subtraction is exact in this case."
- (3.2), "also in the presence of underflow": a+b = x+y, x = fl(a+b), |y| ≤ eps|x|, |y| ≤ eps|a+b|.
- Only the global hypotheses apply: no overflow, IEEE RN.
- The paper says nothing about spurious intermediate overflow.

**Split (Dekker per ORO, Alg. 3.2, p. 7).**
- factor = 2^s + 1 with s = ⌈t/2⌉ and eps = 2^-t. For binary64, t = 53 and s = 27.
- c = fl(factor·a), x = fl(c − (c − a)), y = fl(a − x).
- "both parts have at most s − 1 nonzero bits."
- **Underflow:** "The multiplication to calculate 'c' … cannot cause underflow except when the input 'a' is deep in the gradual underflow range. Since addition and subtraction is exact in case of underflow, the analysis [10] of Split is still valid and we obtain a = x + y and x and y nonoverlapping with |y| ≤ |x|."
- **Overflow:** the paper states no overflow limit for Split. Only the global "no overflow occurs" applies, and it must be read as covering the intermediate factor·a.
- A numeric limit is the reader's own work.
  - [reasoned] (2^27+1)·2^995 < 2^1023, so |a| ≤ 2^995 suffices.
  - The true threshold is about 2^1024/(2^27+1) ≈ 2^996.99.
- [measured] Split was exact on 1,459,176 calls with random inputs, including subnormal inputs (zero failures; one-sided 95% upper bound 2.1e-6 on the failure rate, for this generator only; `scratchpad/oro-scripts/tp_underflow.py`, seeds 1–4).
- [reasoned] For subnormal a = k·2^-1074, the exact (2^27+1)·a is a multiple of 2^-1074. If it is below 2^-1022 it is representable, so c is exact. The paper's "deep in the gradual underflow range" caveat is therefore harmless.

**TwoProduct (attributed by ORO to "G.W. Veltkamp (see [10])", Alg. 3.3, p. 7; Thm. 3.4 (3.3)–(3.4), p. 8).**
- y = fl(a2·b2 − (((x − a1·b1) − a2·b1) − a1·b2)); 17 flops.
- p. 8: "In case no underflow occurs, we know [10] that a·b = x + y and x = fl(a·b)."
- (3.3), "if no underflow occurs": a·b = x+y, x = fl(a·b), |y| ≤ eps|x|, |y| ≤ eps|a·b|.
- (3.4), "in the presence of underflow": a·b = x + y + 5η with |η| ≤ eta.
- Proof of Thm. 3.4, in full: "The assertions follow by (2.1), (2.2), [23], [10] and the fact that addition and subtraction is exact in the presence of underflow."
- [10] is T. J. Dekker, Numer. Math. 1971, and [23] is Knuth, TAOCP vol. 2 (references, pp. 33–34).

## 2. Prop. 5.5 and Cor. 5.9: exact statements

**Algorithm 5.3 Dot2 (p. 18).**

    [p, s] = TwoProduct(x1, y1)
    for i = 2:n
        [h, r] = TwoProduct(xi, yi)
        [p, q] = TwoSum(p, h)
        s = fl(s + (q + r))
    res = fl(p + s)

**Proposition 5.5 (p. 20).** "Let x_i, y_i ∈ F, 1 ≤ i ≤ n, be given and denote by res ∈ F the result computed by Algorithm 5.3 (Dot2). Assume n eps < 1. Then, if no underflow occurs, |res − xᵀy| ≤ eps|xᵀy| + γ_n²|xᵀ||y|, and, in the presence of underflow, (5.6) |res − xᵀy| ≤ eps|xᵀy| + γ_n²|xᵀ||y| + 5n eta. Algorithm 5.3 requires 25n − 7 flops."
- Hypotheses: n·eps < 1, plus §2 (IEEE RN, no overflow).
- γ_n = n eps/(1 − n eps) (p. 6).
- The underflow case is justified by one paragraph (p. 20), "Our analysis is easily adapted to the presence of underflow …", which rests on (3.4). See S2.

**Algorithm 5.8 Dot2Err (p. 22).**

    if 2n eps ≥ 1, error('inclusion failed')
    Dot2 loop, with t = fl(q + r), s = fl(s + t), e = fl(e + |t|), e initialised to |s|
    res = fl(p + s)
    δ = fl((n eps)/(1 − 2n eps))
    α = fl(eps|res| + (δe + 3eta/eps))
    err = fl(α/(1 − 2eps))

**Corollary 5.9 (p. 23).** "Let x_i, y_i ∈ F, 1 ≤ i ≤ n, be given and denote by res, err ∈ F the results computed by Algorithm 5.8 (Dot2Err). If Algorithm 5.8 runs to completion, then, also in the presence of underflow, res − err ≤ xᵀy ≤ res + err."
- Hypotheses: §2 (IEEE RN, no overflow) and 2n eps < 1, which the algorithm checks.
- The pre-announcement on p. 22 reads: "We will prove the error bound to be rigorous, also in the presence of underflow."
- Its proof (pp. 22–23) starts from the first inequality of (5.4) (see S1) and, through (5.9), from the 5n·eta of (3.4) (see S3).

## 3. Is the 5·eta underflow claim for TwoProduct proved? No. It is asserted.

The whole argument is on p. 8: "In case of underflow of any of the five multiplications in Algorithm 3.3, suppose the algorithm is performed in a floating point arithmetic with the same length of mantissa but an exponent range so large that no underflow occurs. Denote the results by x′ and y′. Then a rudimentary analysis yields |y′ − y| ≤ 5eta. We do not aim to improve on that because underflow is rare and the quantities are almost always negligible."

The proof of Thm. 3.4 adds only citations. So:
- The "rudimentary analysis" is not shown.
- The sentence bounds |y′ − y|. (3.4) states a·b = x + y + 5η, which is a different claim when x = fl(a·b) itself underflows: then x ≠ x′, and a·b − x − y = (x′ − x) + (y′ − y). Using the paper's own pieces, |x′ − x| can be up to about eta, giving about 6·eta, not 5·eta [reasoned]. (3.4) therefore does not follow from the sentence before it without a further argument.
- [measured] The largest |a·b − x − y| I found was 1.49·eta.
  - Sample: 729,588 random pairs whose products lie in or near the subnormal range. Significands were dense, sparse and near-all-ones; factors were normal and subnormal.
  - Command: `python3 -I scratchpad/oro-scripts/tp_underflow.py <seed> 200000`, seeds 1–4.
  - Zero samples exceeded 5·eta: a one-sided 95% upper bound of 4.1e-6 on the exceedance rate, for this generator only.
  - This is test power against the distribution I sampled. It is not a proof of (3.4), and it says nothing about adversarial inputs outside it.

## 4. Gaps in the source itself (informational: the repo does not depend on them)

**S1. The first inequality of (5.4) (p. 20) is false as printed. Cor. 5.9's proof uses it.**
- (5.4) reads |s1 + Σ(q_i + r_i) − s_n| ≤ γ_{n−1}(|s1| + Σ|fl(q_i + r_i)|) ≤ γ_n(|s1| + Σ|q_i + r_i|).
- The first step bounds only the summation of the computed t_i = fl(q_i + r_i). It omits the rounding of each t_i, Σ|q_i + r_i − t_i| ≤ eps Σ|t_i|.
- The second step, γ_n(…), is correct by the standard argument [reasoned]. Prop. 5.5 is therefore unaffected.
- **Counterexample, n = 2** [computed: `scratchpad/oro-scripts/eq54.py`, `eq54_case.py`]:
  - x = (−0x1.e80ffd2b95a6dp+2, 0x1.5ccb50557168dp+2) and y = (0x1.a3e844759f705p+0, −0x1.ee2b91962a7dap−1).
  - The algorithm gives s1 = 0x1.fafbb09e886f8p−53, q2 = −0x1p−49, r2 = −0x1.3762385b25e24p−52, t2 = −0x1.26ec470b64bc4p−49 and s2 = −0x1.073c8c017c354p−49.
  - LHS = 3.94e−31 against γ_1(|s1| + |t2|) = 2.52e−31, a ratio of 1.57. Both roundings are 1.97e−31 and have the same sign.
- **Rates** (Clopper–Pearson 95%, for the generator in `eq54.py` only):
  - n = 2: 230 of 100,000 random trials, rate 0.0023 (0.0020, 0.0026).
  - n = 3: 1 of 50,000.
  - n = 5: 0 of 30,000.
- Cor. 5.9 held on all 180,000 trials: one-sided 95% upper bound of 1.7e−5 on the failure rate, this generator only.
- [reasoned] Whether Cor. 5.9 still holds:
  - The paper's constant chain has slack, because it bounds (n−1)eps/(1−(2n−2)eps) by about n·eps.
  - With the running-error form, the missing term is ≤ eps·e·((1+eps)^{n−1} + n − 1). This uses |s_i| ≤ e_i ≤ e, which follows from the monotonicity of RN.
  - That fits under (1+eps)^{-3} n eps/(1−2n eps) for 2 ≤ n with n·eps ≤ 2^-13; n = 1 is trivial.
  - So I believe Cor. 5.9 holds for practical n, but **its printed proof has a gap**. This is a sketch, not a checked proof.

**S2. (5.6) is not what the paper's own sketch yields.**
- The underflow paragraph (p. 20) charges only the 5n·eta defect of the transformation.
- The analysis also bounds |r_i| ≤ eps|x_i y_i| and |fl(x_i y_i)| ≤ (1+eps)|x_i y_i| using (3.3). Under underflow, these need +5eta and +eta respectively, by (3.4) and (2.2).
- Carried through (5.4)–(5.5), the eta coefficient becomes at least 5n(1+eps)(1+γ_n) > 5n [reasoned].
- When all products underflow, |xᵀ||y| is tiny, and the slack in the γ_n² step cannot absorb this.
- In magnitude this is a relative O(n eps) change of the eta term. With the measured per-product error of at most 1.5·eta (§3), (5.6) is very likely true, but the paper does not prove it.

**S3. (3.4) is asserted (§3).** Cor. 5.9 in the underflow case, and (5.6), inherit this.

**S4. "eta/eps, the smallest positive normalized floating point number" (p. 23) is off by a factor of 2.** eta/eps = 2^-1074/2^-53 = 2^-1021, while the smallest normal is 2^-1022. Dot2Err uses 3·eta/eps as a constant, so the slip does not affect its validity [reasoned].

## 5. My derivation (written before reading the doc's proofs) and the comparison

The algorithm, from the module docstring and code lines 248–318. Row i, p_0 = b_i. For j = 1..n:
- (h_j, e_j) = TwoProduct(a_ij, x_j);
- e_j := 0 if (i, j) is flagged;
- (p_j, q_j) = TwoSum(p_{j−1}, −h_j);
- t_j = fl(q_j − e_j);
- s_1 = t_1, and s_j = fl(s_{j−1} + t_j) for j ≥ 2.

Then r̂ = fl(p_n + s_n).

Facts used:
- **F1.** p_{j−1} − h_j = p_j + q_j exactly, also under underflow, provided nothing overflows [source: (3.2), p. 8].
- **F2.** For unflagged j, a_ij x_j = h_j + e_j exactly [source: (3.3), "if no underflow occurs"].
  - Extended to underflow [reasoned]. Every Split and product intermediate is an integer multiple of ulp(a), of ulp(x), or of ulp(a)·ulp(x) ≥ 2^-1074.
  - RN maps a multiple of a power of two g ≥ 2^-1074 to a multiple of g.
  - Below 2^-1022 such a value has at most 52 significant bits, so the bounded-exponent and unbounded-exponent RN arithmetics agree step for step. Dekker's theorem then applies.
- **F3.** For flagged j, |a_ij x_j − h_j| ≤ u|h_j| + eta [source: (2.2), second line, p. 6].
- **F4.** For + and −: |exact − fl| ≤ u|fl|, and the operation is exact on underflow [source: (2.1), second line, p. 6].

By F1–F3, r_i = p_n + Σ_j (q_j − e_j) − Σ_{j∈F} d_j. Write each rounding as t_j = (q_j − e_j) + τ_j, s_j = s_{j−1} + t_j + σ_j and r̂ = p_n + s_n + ρ. By F4,

    |r_i − r̂_i| ≤ u(|r̂_i| + Σ_{j=1..n}|t_j| + Σ_{j=2..n}|s_j|) + Σ_{j∈F}(u|h_j| + eta).     (D)

- There is no condition on n·eps.
- Each upward step is nextUp(RN(·)) ≥ the exact value, because RN errs by at most half the gap on that side.
- c_i·eta is exact for c_i < 2^53.

**Comparison with the doc** (read after (D) was written):

| Item | Result |
|---|---|
| Theorem D1 (doc §5, lines 114–130) | Identical to (D): the same terms, no σ_1 term (s_1 = t_1 is not rounded), and the same flagged term. The doc's τ_j is my q_j − e_j; the names differ, the content does not. |
| Lemma D2 | Identical to my F2 argument (its C1 and C2 are my two RN facts). |
| BA64 evaluation order (doc lines 132–139; code lines 298–314) | Matches the code. Each step is an upper bound. |
| Lemma D3 (no overflow) | Not this review's focus. I checked step 1 (Split at 2^995) and the H3 bound on p_j and found no error. |
| Further independent checks [measured: `scratchpad/oro-scripts/d2_boundary.py 7 100000`] | At the flag boundary (ulp(a)·ulp(x) ∈ {2^-1073, 2^-1074}), all 66,670 unflagged products were exact: zero failures, one-sided 95% upper bound 4.5e-5, this generator only. 8,276 of 33,330 flagged products at 2^-1075 were inexact, so the flag rule is tight there. |
| Repo tests | `pytest tests/test_residual_dot2.py -k "sound_random or rhat_equals or two_product_exact or underflow_term"` passes and reproduces docs §7.1's summary numbers `[measured]`. |

**My conclusion: matches.** It holds conditionally on Dekker's no-underflow theorem for p = 53, radix 2 and split factor 2^27 + 1, which ORO cites ([10]) and does not prove, and on H0 (one correctly rounded binary64 operation per numpy call), which is probed, not proved.

## 6. Citation check, one row per cited result

| Cited where | Cited result | Verdict |
|---|---|---|
| code l. 5, 32; doc l. 33, 60 | Alg. 5.3 = Dot2 (p. 18) | **cited correctly**. The equivalence with (b_i, a_i)·(1, −x) holds only within ORO's no-overflow hypothesis (R4). |
| doc l. 26 | §2: IEEE 754, "no overflow occurs, but allow underflow", eps = 2^-53, eta = 2^-1074 (p. 5) | **cited correctly** (verbatim) |
| doc l. 27; doc l. 101, 125; doc l. 153 | (2.1), both forms; exact on underflow (p. 6) | **cited correctly** |
| code l. 57; doc l. 28, 121 | (2.2), u|fl(ab)| + eta (p. 6) | **cited correctly** |
| code l. 145; doc l. 29, 54, 122 | Alg. 3.1 TwoSum (Knuth); (3.2), also under underflow | **cited correctly**. The code matches the algorithm operation for operation. |
| code l. 117; doc l. 30 | Alg. 3.2 Split, factor 2^s + 1, s = 27 for t = 53 (p. 7) | **cited correctly** |
| code l. 134 | Split: "each part with at most 26 significant bits" | **cited correctly**: ORO says "at most s − 1 nonzero bits" |
| code l. 29–30, 134, 154; doc l. 262 | Attribution: "Veltkamp split …, Dekker product", "Dekker's TwoProduct (ORO Algorithm 3.3)" | **cited with a discrepancy** (R2). ORO attributes Split to Dekker [10] and TwoProduct to "G.W. Veltkamp (see [10])". The repo's attribution follows common usage, not the cited source. |
| doc l. 31 | Alg. 3.3 TwoProduct (Veltkamp/Dekker) | **cited correctly** |
| doc l. 93; code l. 154 | (3.3), exact "if no underflow occurs", citing Dekker 1971 | **cited correctly**. The extension to unflagged products under underflow is the repo's own Lemma D2 and is not attributed to ORO; I agree with it. |
| doc l. 111 (Lemma D3 step 4) | Thm. 3.4 for \|e_j\| ≤ u\|h_j\| for every j | **cited with a discrepancy** (R6). (3.3) excludes underflow. It is valid for unflagged products via Lemma D2, and only used as a crude no-overflow bound otherwise. No effect. |
| doc l. 32 | (3.4): "on underflow, the error is ≤ 5 eta", "a rudimentary analysis", not shown | **cited with a discrepancy** (R5). The "not shown" part is correct. But the text bounds \|y′ − y\| against an unbounded-exponent run, while (3.4) states a·b = x + y + 5η; these differ when x underflows (§3). The repo does not rely on (3.4). |
| doc l. 34, 76; test l. 313–323 | Prop. 5.5: n eps < 1, γ_n², 5n·eta (p. 20) | **cited correctly**. The test applies it with n + 1, which is correct for the augmented vector. Used only as a cross-check. |
| doc l. 35, 40; test l. 96–113 | Alg. 5.8 / Cor. 5.9, "rigorous, also in the presence of underflow", if it runs to completion (pp. 22–23) | **cited correctly**. The transcription is exact. Not relied on. The doc does not mention the proof gap S1, which is not needed. |
| code l. 80; doc l. 234 | "25n − 7 flops" (p. 20) | **cited correctly** |
| doc l. 237 | Alg. 3.5 TwoProductFMA, 2 flops (p. 8) | **cited correctly** |
| doc l. 36; test l. 125 | Alg. 6.1 GenDot (p. 25) | **cited correctly** |
| doc l. 142 | (5.2), Σ\|t_j\| ≲ n u N_i | **cited correctly** (order of magnitude, with n → n + 1) |
| doc l. 43 | "each addition's error is at most eps times its computed result, as in ORO's (5.4)–(5.9)" | **cited with a discrepancy** (R3). ORO's (5.4) is a γ-type summation bound (via (2.4)), not a per-addition running-error bound, and its first inequality is false (S1). Only (5.9)'s eps\|res\| step is of that form. |
| code l. 122–123; code l. 425–427; doc l. 16 | "O(n u²)" rounding term, "as if computed in twice the working precision" (ORO abstract, §5) | **cited with a discrepancy** (R1). The quoted phrase is in ORO (abstract; p. 18). The order is wrong: ORO has γ_n² = O(n² u²), and so do the repo's own code l. 13–14 and doc l. 143. |
| doc l. 20 | SHA-256 `56e897ff…74255cfcc`, author copy, DOI 10.1137/030601818 | **cited correctly** `[measured: independent fetch; CrossRef]` |

## 7. Findings

**R1. Overclaim. The order of the residual rounding term is stated as O(n u²) N; the bound's term is O(n² u²) N in the worst case.**
- Where: `residual_dot2.py` l. 122–123 (the RESIDUAL_U_EFFECTIVE comment), the `descriptor` docstring l. 425–427, and docs l. 16. These contradict code l. 13–14, docs l. 143 and ORO (5.6).
- The descriptor publishes `precision.u = 2^-106` on this reading. Read as a unit roundoff in a γ_{n+1} model, it understates the worst-case term by about n/8.
- Reproducer: `tests/test_review_oro-source-check.py`.
  - One row: b = 1, a_1j = 1, x_j = 0.75·2^-53. This gives t_j = 2^-55 and s_j = j·2^-55 exactly.
  - Measured: (err − u|r̂|)/(n u² N) = 5.45, 50.4 and 500.4 at n = 40, 400 and 4000, which grows like n/8 `[computed: that test, which FAILS]`.
- Not a soundness defect. The certified bound is a posteriori and holds, and the true error in this construction is 0.
- Fix:
  - say O(n² u²) N in all three places;
  - restate what `precision.u = 2^-106` means, for example "ORO's 'as if twice the working precision', with a constant of order n²";
  - or report the factor in `advisory.precision_note`.

**R2. Minor. Attribution reversed relative to the cited source.** Code l. 29–30, 134 and 154 and doc l. 262 call the product Dekker's and the split Veltkamp's. ORO (p. 7) says the opposite. Fix: attribute as ORO does, or cite Dekker 1971 directly for the attribution.

**R3. Minor. "as in ORO's (5.4)–(5.9)" (doc l. 43) overstates the correspondence** (see the table). Fix: cite (5.9)'s first step only, and describe Theorem D1 as a Wilkinson running-error analysis that uses ORO's EFTs and (2.1)–(2.2).

**R4. Minor. The equivalence "this is ORO Alg. 5.3 on (b_i, a_i)·(1, −x)" (code l. 32–34, doc l. 60) holds only within ORO's no-overflow hypothesis.**
- Literal Dot2 splits b_i. For |b_i| above about 2^996 (H3 allows |b_i| up to 2^1016), ORO's algorithm overflows and returns NaN, while the module returns a finite r̂.
- [computed] A = [[3, 5]], x = (0.25, 0.5), b = 2^1000: the module gives r̂ = 1.07e301, and the literal `oro_dot2err` gives (nan, nan).
- The test already restricts its literal comparison to max|b| ≤ 2^995 (test l. 334). The bound does not use the equivalence.
- Fix: add "for |b_i| ≤ 2^995" to both statements.

**R5. Minor. Doc l. 32 paraphrases (3.4) as "the error is ≤ 5 eta".** The paper's sentence bounds |y′ − y| against an unbounded-exponent run, which is a different quantity when fl(a·b) underflows (§3). Nothing relies on it. Fix: quote both the sentence and (3.4), and note that they differ.

**R6. Minor. Lemma D3 step 4 cites Thm. 3.4 for |e_j| ≤ u|h_j| for all j.** (3.3) excludes underflow.
- For unflagged products this holds via Lemma D2.
- For flagged products, |a x| < 2^-968, so every intermediate is far from overflow anyway.
- Fix: say so in the lemma.

No finding is "unsound" or "invalid-evidence". Every finding above is confirmed and **not mitigated**: no fix has been applied.

## 8. What I tried, and what survives

**Tried:**
- Byte-level provenance of the source, with an independent fetch and CrossRef.
- Line-by-line reading of ORO §1–§5 for every result the repo cites.
- Derivation of the bound before reading the doc.
- A random search for violations of:
  - (5.4)'s first line (found);
  - Cor. 5.9 (none in 180,000 trials);
  - the 5η claim (none in 729,588 samples; max 1.49η);
  - Split exactness under underflow (none in 1,459,176 calls);
  - Lemma D2 at the exact flag boundary (none in 66,670).
- A worst-case construction for the order of the bound term (R1).
- Literal ORO Dot2 outside the split range (R4).
- Re-running the repo's soundness and ORO cross-check tests.

**Survives:**
- The bound actually used (Theorem D1 with BA64 evaluation) is (D), and it stands on ORO results used inside their hypotheses.
- Lemma D2's flag rule is sufficient for exactness, and it is tight at 2^-1075.
- The repo avoids ORO's unproved (3.4) and the gap-affected Cor. 5.9.

**Limits:**
- Every random search measures test power against its own generator only. None shows any component is defect-free.
- My derivation agrees with the author's, and we share a model family.
- Dekker's theorem and H0 are taken as given.

**Scratch scripts.** The scratchpad may be cleared. The counterexample values above are given in full, so they do not depend on it. Full paths:
- `eq54.py`, `eq54_case.py`, `tp_underflow.py`, `d2_boundary.py` (in a non-durable scratch directory; local path omitted)
