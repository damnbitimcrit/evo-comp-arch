# Review dot2-adversarial: an empirical attack on the dot2 residual verifier

- **Reviewer key:** `dot2-adversarial` (independent adversarial reviewer, exp-framework session)
- **Date:** 2026-12-02
- **Target:** `implementation/harness/sq0h/verifiers/residual_dot2.py` (blob `22835763`, last changed in 94b5870) and the BA64 helpers it calls in `sq0h/ba64.py` (blob `b226f21e`). Tests: `tests/test_residual_dot2.py`. Design note: `docs/residual-dot2.md`.
- **Reproducer:** `tests/test_review_dot2-adversarial.py`. It has 4 tests, and all 4 FAIL on the reviewed code.
- **Vehicle:** Python 3.13.18, numpy 2.5.3, scipy 1.16.3, x86-64 Linux (glibc). The host is shared, with 4 vCPU.

## 0. Verdict

The quantity this review set out to break survived. No input inside H1–H4 produced a Theorem D1 residual bound below the exact residual. The search covered:
- 120,000 seeded cases in strategies 1–3;
- 1.5 million guided evaluations;
- 20,000 layout and thread cases;
- 24,000 exactly solved systems. Across that whole set, the rigal-gaches-dot2 and approx-inverse-dot2 statements never fell below the exact backward or forward error. The bound is very tight. The closest case found leaves 2 ulps of `err_i` (§2.4), so the BA64 upward roundings are what keep it sound in the worst case. This result is evidence against the five search strategies below only. It does not show that the module is defect-free.

The run-time checks *around* the theorem have two confirmed holes. Both give wrong `pass` verdicts. Neither is mitigated.

| # | Finding | Severity | Status |
|---|---|---|---|
| F1 | The H0 probes cannot see DAZ (denormals-are-zero). `check()` then passes false backward statements. | **unsound** | confirmed, not mitigated; shared with the binary64 route and BA64 |
| F2 | Non-binary64 inputs (int64 above 2^53, longdouble, complex) are silently coerced, and the bound describes a different problem. | **unsound** (input boundary) | confirmed, not mitigated; shared with `linsolve.check`. The dot2 route has no slack to absorb the rounding. |
| F3 | Modelled condition-estimate route: with the dot2 residual, its bound falls below the exact forward error on numerically singular systems about 10 times as often as the binary64 route's. "Equivalent guarantee" (module docstring) is not supported for this pair. | overclaim | measured |
| F4 | `check()` does not snapshot `b` and `x`. Hypotheses, residual and norms read the caller's buffer at different times. | minor | `[reasoned]`, not demonstrated |
| C1 | "the dot2 bound was never more than 4u above the binary64 bound" | n/a | **survives.** The maximum dot2/binary64 ratio found is exactly 1.0. |

## 1. Method

**Exact reference** `[computed]`. Every finite binary64 value is an integer multiple of 2^-1074. The residual is therefore computed exactly as an integer multiple of 2^-2148, with `v.as_integer_ratio()` and Python integers. The comparison is exact (`|r_i − r̂_i| ≤ err_i`, `|r_i| ≤ row_bound_i`, `‖r‖ ≤ norm_bound`). This reference agreed with `fractions.Fraction` on all 21,514 rows checked (3,000 cases, seed 99). End-to-end forward errors use exact Gaussian elimination in `Fraction` (n ≤ 6). Backward errors use the exact Rigal–Gaches value `‖r‖/(‖A‖‖x‖ + ‖b‖)` in `Fraction`.

**Search budget.** Each strategy has its own seeded generator. Strategies 1–3 ran 40,000 cases each. Strategy 4 ran 100,000 hill-climbing evaluations per objective and seed (5 objectives, 3 seeds). Strategy 5 ran 20,000 cases, each in many layouts. The end-to-end run had 24,000 systems.

**Closeness measures:**
- `ratio` = max_i |r_i − r̂_i| / err_i (a violation iff > 1);
- `nratio` = ‖r‖ / norm_bound;
- `slack` = min_i (err_i − |r_i − r̂_i|) / ulp(err_i), over rows with r_i ≠ r̂_i.

**Interval convention.** Zero violations in N i.i.d. cases gives a one-sided 95 % Clopper–Pearson upper bound on the per-case violation rate (`sq0h.stats.proportion_ci(0, N, sides="upper")`). That bound holds for that generator's distribution only. Hill-climbing steps are not independent, so they get no interval, only a budget.

**Scripts.** They were in a non-durable scratch directory (local path omitted): `common.py` (exact reference), `gens.py` (strategies 1–3), `run_strategy.py`, `guided.py`, `layouts.py`, `e2e.py` + `e2e_lib.py`, `ce_compare.py`, `ce_detail.py`, `fpenv2.py`, `fastmath_demo.py`. The defects are reproduced by the repository test, which does not depend on the scratchpad.

## 2. Search results (Theorem D1 residual bound)

### 2.1 Strategy 1: edges of every checked hypothesis

**Command:** `python3 run_strategy.py s1 20261202 40000` (27 s) `[measured]`.

There are six sub-families of 6,667 cases each, n = 1..8:
- **near-overflow:** entries up to and equal to ±2^995 (H2); x scaled so that the exact K is 0.3–1.0 × 2^1016 (H3); b up to the remainder, or b = RN(Ax) ± 2 ulps;
- **flag-boundary:** E_a + E_x ∈ {−972..−968}, so that ulp(a)ulp(x) straddles 2^-1074; 25 % subnormal a with x ∈ [2^50, 2^54]; extreme significands (1 and 2 − 2^-52);
- **subnormal-x:** subnormal x, with A up to 2^995;
- **mixed-exp:** exponents uniform over [−1074, 995] for A and x, and up to 2^1016 for b;
- **signed-zeros:** 40 % ±0 entries, all-zero rows, x = −0, b = −0;
- **split-limit:** significand 2 − 2^-52 at exponents 990–994, plus exactly 2^995.

**Results:**
- 39,629 cases were applicable and 371 inapplicable. Every inapplicable case was checked in exact arithmetic: H2 or H3 really fails in each, so none was spurious.
- Flagged products occurred in 20,233 cases.
- **0 violations** in 39,629 applicable cases. The one-sided 95 % upper bound is **7.6e-5** per case under this generator.
- Closest cases: ratio 0.99992 (split-limit); slack **1 ulp of err**, in case 35311 (flag-boundary, 1 × 1, unflagged); nratio 1 − 2^-53.
- How case 35311 comes out: r̂ = −0x1.02584dc9a709ap-1019, so the grid spacing there is 8η. The error is 4η, a half-ulp tie in the final rounding, and err = 5η. This is the u|r̂| term at the bottom of the normal range, where each `up` adds one η.

### 2.2 Strategy 2: catastrophic cancellation

**Command:** `python3 run_strategy.py s2 20261202 40000` (36 s) `[measured]`.

There are seven sub-families of 5,714 or 5,715 cases each:
- integer data scaled by 2^±1000, with b = RN(Ax) ± 0–3 ulps, so r = 0 or a few ulps;
- wide exponent spread within rows, with b = RN(exact Ax) ± 3 ulps;
- GenDot-style rows with condition up to 2^400, with b the rounded exact product or 0;
- exactly cancelling product pairs plus a tiny term;
- large terms that cancel exactly, mixed with terms near underflow (b = RN of the large part);
- producer solves with b = RN(exact Ax).

**Results:**
- **0 violations** in 40,000 cases. The upper bound is **7.5e-5**.
- Closest cases: ratio 0.99911 (wide-rn), slack 4.5 ulps (deep-mix).

### 2.3 Strategy 3: rectangular and degenerate shapes

**Command:** `python3 run_strategy.py s3 20261202 40000` (63 s) `[measured]`.

The shapes were:
- n = 1 with up to 9 rows;
- m = 1 with up to 39 columns;
- rectangular m, n ≤ 12;
- tall or wide: 50–200 × 1–2;
- 50 % zero rows;
- all-zero x (±0);
- all-zero A.

Separately, the following are refused `[measured]`: m = 0 and n = 0 (`Inapplicable` H1), and n = 0 through `check()` (kind `unknown`). An all-zero square system gives `unknown`, because the Rigal–Gaches denominator lower bound is not positive.

**Results:**
- **0 violations** in 40,000 cases. The upper bound is **7.5e-5**.
- Closest cases: ratio 0.99991 (tall-wide), slack 2 ulps.

### 2.4 Strategy 4: guided search

**Method.** A random-mutation hill climb with restarts. Seeds are drawn from strategies 1–3 and capped at 4 × 4. The mutations are:
- flip a significand bit;
- step ±1–3 ulps;
- shift the exponent by ±1, 2, 8, 52 or 100;
- negate, or set to ±0;
- set to a power of two or an extreme significand;
- copy another entry;
- draw a fresh significand;
- set b_i = RN(exact (Ax)_i) ± 2 ulps.

A move is accepted if the objective does not decrease, or else with probability 0.01. A restart follows 600 steps without improvement.

**Command:** `python3 guided.py OBJ SEED 100000` for OBJ in {ratio, nratio, slack, d2b64, d2b64any} and SEED in {101, 102, 103} `[measured]`. That is 1.5 million evaluations in total, 37–69 s per run.

| objective | best over 3 seeds | violation hits |
|---|---|---|
| maximise ratio | **0.9999999999999996** (= 1 − 2^-51), reached in every seed | 0 |
| maximise nratio | 0.9999999999999999 | 0 |
| minimise slack | **1 ulp of err** (seeds 101 and 103), 2 ulps (seed 102) | 0 |
| maximise dot2/binary64, binary64 ≥ 2^-1000 | **1.0 exactly** | – |
| maximise dot2/binary64, any size | **1.0 exactly** | – |

**The tightest case** (`[computed]`, seed 101):
- shape 7 × 1; row 0 has r̂ = 2^-913, a power of two;
- the exact residual is r̂ (1 + u), a tie that rounds to even;
- the true error is exactly u |r̂|, and err = u |r̂| (1 + 2^-51).

The theorem's term u|r̂_i| is attained, and only the BA64 upward roundings separate the bound from a violation. So the implementation sits exactly at the theorem's edge. A single missing `up` in that chain would be found by this search. That is an argument for keeping this search, or one like it, as a regression test.

### 2.5 Strategy 5: memory layouts and threads

**Command:** `python3 layouts.py 20261202 20000` `[measured]`.

**Variants of A:** C order, Fortran order, strided view, negative-stride view, transposed view, 1-byte-misaligned buffer, big-endian `>f8`, read-only.

**Variants of b and x:** plain, strided, negative stride, 3-byte-misaligned, big-endian, (n, 1) column.

**Compared bit for bit:** r̂, err, row_bound, norm_bound, the flag count and the hypotheses dict, plus `check()` outputs (M_RG, and M_AI with a carried R in the same layout). In addition, 4 threads ran residual_dot2 on all cases, interleaved, 3 times.

**Results** `[measured]` (406 s):
- 19,817 applicable cases (183 inapplicable);
- 951,216 layout comparisons of the residual;
- 193,472 `check()` comparisons;
- 59,451 multi-threaded comparisons;
- **0 bit mismatches.**

The claim "memory layout and threads do not change the bits" survives for these variants. NumPy's `errstate` is per context, so the in-loop overflow trap is thread-safe `[unverified: numpy docs not re-read]`.

### 2.6 End to end: rigal-gaches-dot2 and approx-inverse-dot2 on exactly solvable systems

**Command:** `python3 e2e.py 20261202 24000` (37 s) `[measured]`.

**Systems:** n = 1..6, in eight families: Gaussian, ill-conditioned (κ up to 10^16), scaled 2^±900, subnormal-range, integer-exact, Hilbert, wide exponents, near-dependent rows.

**Candidates x̂:** producer solve, a significand bit flip, a 1-ulp step, or the correctly rounded exact solution.

**Input bounds.** In 25 % of systems, eps_A and eps_b are drawn from {0, 2^-60, 1e-12, 2^-1074} × the scale of the data.

**R for the approximate-inverse route:**
- R = none (the verifier computes it);
- R = inv(A);
- inv(A) perturbed so that θ ∈ (0.5, 0.999);
- inv(A) with a high bit flipped.

**What was compared** `[computed]`:
- **Rigal–Gaches:** the established `eta_backward_rel` against the exact η = ‖r‖/(‖A‖‖x‖ + ‖b‖); the established eps_A against η‖A‖ + eps_A_in; the established eps_b against η‖b‖ + eps_b_in.
- **Approximate inverse:** the established eps against the exact ‖x̂ − x*‖. Whenever an input bound was non-zero, also against a reference problem chosen adversarially within it: dA x̂ = −eps_A ‖x̂‖ s and db = eps_b s, with s the sign pattern of the largest row of A^-1, solved exactly.

| statement | checked | violations | 95 % upper bound | worst exact/established |
|---|---|---|---|---|
| rigal-gaches-dot2, η | 22,927 | 0 | 1.3e-4 | 0.9999999999999996 (n = 1) |
| rigal-gaches-dot2, eps_A / eps_b | 22,927 | 0 | 1.3e-4 | 0.9999999999999999 / 0.9999999999999999 |
| approx-inverse-dot2, eps vs ‖x̂ − x*‖ | 18,898 | 0 | 1.6e-4 | 0.9999999999999988 (n = 1) |
| approx-inverse-dot2, adversarial reference within eps_A, eps_b | 3,941 | 0 | 7.6e-4 | 0.999999999999999 |

The approximate-inverse route was `unknown` (θ ≥ 1 or R unusable) in 4,048 systems and Rigal–Gaches in 19. Both are refusals, not failures.

## 3. Findings

### 3.1 F1 (unsound): the H0 probes are blind to DAZ, and `check()` passes false statements

**Claim under test** `[source: residual_dot2.py docstring H0; docs/residual-dot2.md §4 H0 row; ba64.py lines 55–97]`. H0, "RN with gradual underflow", is checked at run time by `ba64.check_fp_mode()` and `check_eft()`, and failure raises `FPModeError`. `_probe_values` has dedicated `no_daz` and `no_daz_add` probes.

**Defect** `[measured: python3 fpenv2.py MODE 900]`:

| MXCSR / rounding mode | `check_fp_mode` | `check_eft` | residual_dot2 bound below exact (subnormal-product / subnormal-x / ordinary families, 300 each) |
|---|---|---|---|
| default (control) | passed | passed | 0 / 0 / 0 |
| FE_UPWARD, FE_DOWNWARD, FE_TOWARDZERO | FPModeError | – | not run |
| FTZ only | FPModeError | FPModeError | 117 / 300 / 0, but only by calling `residual_dot2` directly, which leaves H0 to the caller; `check()` refuses |
| **DAZ only** | **passed** | **passed** | **118 / 300 / 0** |
| **FTZ + DAZ** | **passed** | **passed** | **118 / 300 / 0** |

Under DAZ, `check()` (with `fp_checked=False`, i.e. full H0 probing) established a Rigal–Gaches η below the exact value in 3 of 291 square cases.

**Cause** `[measured: inline probe in this session]`. Under DAZ (MXCSR 0x1fe2), every SSE operation reads a subnormal operand as 0, comparisons included:
- In Python, `tiny * 2.0` gives 0, yet `tiny * 2.0 == 2.0 ** -1073` is True. The probe compares 0 with a subnormal that DAZ also reads as 0. The numpy path behaves the same.
- `Fraction(subnormal)` gives 0. `check_eft` compares through `Fraction(float(v))`, which uses `float.as_integer_ratio`, and that conversion does float arithmetic. So the subnormal-factor probe (3·2^-1074, 2^52+1) compares 0 with 0.

So neither probe set can see DAZ. FTZ alone is caught, presumably because without DAZ the comparison reads the subnormal constant on its right-hand side correctly `[reasoned]`.

**Deterministic case**, now `test_h0_detects_daz_or_check_is_sound_under_it`:
- Data: A = [[2^-1001, 2^60], [0, 1]], x = [1, 2^-1060], b = [2^-1001, 0]. The exact r_1 is −2^-1000.
- Under FTZ + DAZ, `D.check(..., M_RG, claim=(2^-1010, 2^-1010))` returns kind `abs`, verdict **pass**, with eps_A = eps_b = 2^-1074.
- Why that is false: any (dA, db) making x a solution has ‖r‖ ≤ ‖dA‖‖x‖ + ‖db‖, which would require 2^-1000 ≤ 2^-1009. No such perturbation exists, so the statement and the pass are false.
- `linsolve.check(..., "residual-rigal-gaches")` passes the same false claim `[measured: daz_case.py]`, so the binary64 route has the same defect.

**Real trigger** `[measured: fastmath_demo.py]`. A shared library built with `gcc -O2 -ffast-math -shared` and with `crtfastmath.o` linked into it changes the loading thread's MXCSR from 0x1fa2 to 0x9fe2 (FTZ | DAZ) at `ctypes.CDLL` load. The full `check()` then returns the false `pass` above.

With gcc 13.3, `-ffast-math -shared` alone did **not** link `crtfastmath.o`: MXCSR was unchanged `[measured]`. It had to be added explicitly. Older toolchains, and wheels built with them, are reported to link it by default `[unverified: recalled, not re-read]`.

**Scope:** x86-64 SSE/AVX DAZ. Other ISAs were not tested.

**Fix direction** `[reasoned]`. Compare probe results by bit pattern (`struct.pack("<d", v)`, or `ndarray.view(np.uint64)`), against operands decoded from bits, never with float `==`. In `check_eft`, build the exact rationals from integer-decoded bits instead of `Fraction(float)`. `compare_dev` and the experiment drivers probe once and then pass `fp_checked=True`. A library loaded mid-run would also escape them, so H0 should be re-probed per batch.

### 3.2 F2 (unsound at the input boundary): non-binary64 inputs are silently coerced

**Source** `[source: residual_dot2.py lines 253–255 and 346–348]`. `np.asarray(..., dtype=np.float64)` is applied without a dtype check. "binary64 inputs only" appears only under "Prototype limits", not among the run-time-checked hypotheses.

**Measured** `[measured: tests/test_review_dot2-adversarial.py]`:

| input | method, claim | established | exact for the input as given | verdict |
|---|---|---|---|---|
| A = [[2^53+1]] int64, b = [2^53], x = [1] | approx-inverse-dot2, eps ≤ 1e-20 | eps = 5e-324 | ‖x̂ − x*‖ = 1/(2^53+1) ≈ 1.1e-16 | **pass (wrong)** |
| A = diag(1 + 2^-60, 1) longdouble | approx-inverse-dot2 | eps = 3e-323 | 2^-60/(1 + 2^-60) ≈ 8.7e-19 | **pass (wrong)** |
| A = [[1+1j]], b = [1], x = [1] | rigal-gaches-dot2, (1e-10, 1e-10) | eps_A = 2e-323 | r = −1j, so no perturbation with norms ≤ 1e-10 exists | **pass (wrong)**; only a ComplexWarning is emitted |

**Comparison with the binary64 route** `[measured]`. On the int64 case, the binary64 route `residual-approx-inverse` returns eps = 4.4e-16 (≥ 1.1e-16) and **fails** the claim correctly. Its γ term absorbs the u-relative coercion error, and the dot2 route, which has almost no slack, does not. The complex case defeats both routes `[reasoned]`: the imaginary part is O(1), far above either bound.

**Fix direction:** refuse (kind `unknown`) unless every input array's dtype is float64, or a type that converts exactly (bool, the small integer types, float16, float32).

### 3.3 F3 (overclaim): the modelled condition-estimate routes do not have an equivalent guarantee on numerically singular systems

**Claim** `[source: residual_dot2.py lines 22–24]`: "Each method establishes the same statement ... so the two are comparable at an equivalent guarantee (D-exp-framework-04)". For a `modelled` method, equivalence also needs the modelling assumption (the dgecon estimate × 10 ≥ ‖A^-1‖) to fail no more often. The binary64 residual's γ slack, about n times the true residual, used to hide estimator underestimates. The dot2 residual removes that slack.

**Measured.** Exact forward error, `Fraction` Gaussian elimination. Intervals are 95 % Clopper–Pearson.

| run | systems | dot2 CE bound below exact | binary64 CE bound below exact |
|---|---|---|---|
| `ce_compare.py 20261203 24000`, eight families | 22,714 | 111 = 0.49 % (0.40 %, 0.59 %) | 1 = 0.0044 % (0.0001 %, 0.025 %) |
| same run, near-dependent family only | 1,714 | 111 = 6.5 % (5.4 %, 7.7 %) | 1 = 0.06 % (0.001 %, 0.32 %) |
| `ce_detail.py 77 6000`, near-dependent only, n = 2..6 | 3,287 | 181 = 5.5 % (4.8 %, 6.3 %) | 17 = 0.52 % (0.30 %, 0.83 %) |

The other seven families had 0 below-truth cases for both routes, in 3,000 each.

**In every one of the 181 dot2 misses** `[measured]`:
- rcond < 6e-17, i.e. below u, so the system is numerically singular;
- the certified approx-inverse route was `unknown`;
- the worst exact error was 147 × the modelled bound.

**Scope.** This does not contradict any certified claim. The route is labelled `modelled`, and the design note says the estimator and safety factor are modelling assumptions. It does contradict reading the dot2/binary64 pair as "equivalent guarantee": on numerically singular input the dot2 modelled bound is below the truth about 10 times as often. §7.2 of the design note reports the drop in false alarms but no miss rate.

**Suggested guard** `[reasoned]`: return `unknown` from the condition-estimate route when rcond ≤ c·u. Every miss here had rcond < 1e-13.

### 3.4 F4 (minor): inputs are not snapshotted

**Source** `[source: residual_dot2.py lines 346–348, 253–255, 264, 280, 287, 368, 389]`. `np.asarray(...).reshape(-1)` returns views for float64 input, so `b` and `x` are the caller's buffers. `x` is then read at several separate times:
- for H2;
- for `split(x)`;
- again as `x[j]` inside the column loop;
- again in `backward_error_inf_up` and `solve_forward_bound_inf`.

A concurrent writer, such as a producer thread still holding the array, can make these reads disagree. TwoProduct would then combine parts of two different x_j and lose exactness.

`[reasoned]`, not demonstrated: a race is not a deterministic reproducer. **Fix:** copy `A`, `b` and `x` once at entry to `check()`.

## 4. Claims re-checked

| Claim | Where | Result |
|---|---|---|
| "in no case was the dot2 bound more than 4u above the binary64 bound" | docs §7.1; test asserts `dot2_over_b64 == 0` | **Survives** in all searches: 120,000 cases from strategies 1–3, plus 600,000 guided steps that maximised exactly this ratio, with binary64 bound ≥ 2^-1000 and at any size. The maximum dot2/binary64 found is **1.0 exactly**, so the bounds were equal but dot2 was never larger. It is a scoped computed claim. Its generalisation in the test docstring, "never looser than the binary64 bound", was not broken either. That is evidence against these strategies only. |
| Theorem D1 (residual bound) | docs §5 | Not broken (§2). The bound is attained up to BA64 rounding (§2.4). |
| Layout and thread bit identity | docstring, "What is free" | Not broken (§2.5). |
| H0 "checked at run time" | docs §4 | **Broken for DAZ** (F1). |
| "certified": "every hypothesis checked at run time" | docs §8 | Not met: H0 (F1) and the binary64 input domain (F2) are not reliably checked. |

## 5. What this review did not do

- No other ISA, and no other numpy build or BLAS. In particular, a numpy built with FMA contraction inside ufunc loops was not tested.
- No review of the proofs: that is a separate review, `dot2-proof`.
- Strategy 1 did not generate rows longer than 8, and the guided search was capped at 4 × 4. Strategy 3 reached n = 200, and the existing tests reach n = 40. Large-n accumulation of the Σ|s_j| term was therefore not attacked adversarially.
- The race in F4 was not demonstrated.
- Absence of a counterexample is evidence against these five strategies only. Each zero-violation bound above holds for its own generator's distribution, not for inputs in general.
