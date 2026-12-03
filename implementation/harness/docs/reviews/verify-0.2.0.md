# Review verify-0.2.0: independent verification of the verifier 0.2.0 fixes

- **Reviewer key:** `verify-0.2.0` (independent judge's sub-agent, exp-framework session). I did not write the 0.2.0 fixes.
- **Date:** 2026-12-02
- **Findings under test:**
  - `dot2-proof` F1 and `dot2-adversarial` F2: non-binary64 inputs were silently coerced. Fix: `ba64.exact_f64` / `ba64.exact_scalar`, called by `linsolve.check`, `residual_dot2.check` and `residual_dot2.residual_dot2`.
  - `dot2-adversarial` F1: the floating-point-mode (H0) probes could not see DAZ. Fix: `ba64.fp_mode_report` builds operands from bits and compares bit patterns; `residual_dot2.check_eft` compares bits and decodes exact rationals from bits.
  - `dot2-adversarial` F3: the modelled condition-estimate routes missed on numerically singular systems. Fix: refuse when n·u·κ̂ ≥ 2⁻⁷.
- **Targets** `[source: git rev-parse]`. The tree is `ws/exp-framework` at HEAD 68caf44. The code is unchanged since the 0.2.0 commit 4f5797a:
  - `sq0h/ba64.py` (blob `bd9ecbb`);
  - `sq0h/verifiers/linsolve.py` (blob `f6ea568`);
  - `sq0h/verifiers/residual_dot2.py` (working-tree blob `dde7b8f`). It differs from HEAD (`3ce4123`) only in docstrings, comments and one descriptor advisory string. The ASTs without docstrings differ only in that string `[computed]`;
  - `plugins/sq0h-linsolve/verifier.py` (blob `00c7eb6`);
  - ref-impl `eca/core/value.py` (blob `d1a1cab`) and `eca/core/etypes.py` (blob `6d6d34b`) at `ws/ref-impl` 19915b4. These were read only.
- **Reproducer:** `tests/test_review_verify-0_2_0.py`. It has 15 tests, and all 15 FAIL on the code above. The assigned name `test_review_verify-0.2.0.py` cannot be collected by pytest's default import mode (the dots make it a dotted module path), and it stopped collection of the whole suite. Hence the underscore name.
- **Vehicle:** Python 3.13, numpy 2.5.3, scipy 1.16.3, mpmath 1.4.1, glibc x86-64. The CPU is an Intel Xeon with AVX-512, and numpy dispatches X86_V3, X86_V4, AVX512_ICL and AVX512_SPR. The host is shared, with 4 vCPU, and `OPENBLAS_NUM_THREADS=1` was set for the measurements.
- **Scripts** were in a non-durable scratch directory (local path omitted). They are:
  - `fpmode_child.py`, `fpmode_child_x87.py`, `unmask.py` (attack 2);
  - `window.py` (the probe window);
  - `mixed_search.py`, `plugin_affine.py` (attack 1);
  - `sing.py`, `analyze_sing.py`, `devset.py`, `est_search.py` (attack 3).

  The reproducer test does not depend on them.

## 0. Verdict

| Finding | Verdict | Bypass or residual |
|---|---|---|
| `dot2-proof` F1 / `dot2-adversarial` F2 (non-binary64 inputs coerced) | **not mitigated** | **V1:** a Python list that mixes an integer above 2^53 with a float (as JSON decodes `[[9007199254740993, 0.5]]`). numpy rounds it to float64 *before* `exact_f64` looks at the dtype. The dot2 Rigal–Gaches route then passes a false backward claim. Under a JSON-like generator, 45.2 % of its statements are false (§2.2). Also **V2** (claims are coerced, so the verdict is wrong) and **V3** (the plug-in path passes `denote()`d data that is already rounded). The forms the reviews reported (int64 arrays, longdouble, complex, pure-integer lists) are now refused: both original reproducer files pass, 7 of 7 `[measured]`. |
| `dot2-adversarial` F1 (H0 probes blind to DAZ) | **mitigated (independently verified against the attacks tried)** | `check()` with full probing raised `FPModeError` under each of FTZ, DAZ, FTZ+DAZ, RU, RD and RZ set in MXCSR. The probes detected each mode on the Python float path and on the numpy path. The numpy path gave the same bits for 1-element, 1023-element, stride-2 and misaligned operands (§3.1–3.2). This holds for x86-64 SSE/AVX on this host only. **Residual, not mitigated (V4, new):** every experiment driver probes once and then passes `fp_checked=True`. A mode change after that probe is not seen, and the bounds are then unsound at high rates (§3.3). |
| `dot2-adversarial` F3 (modelled routes miss on numerically singular systems) | **mitigated (independently verified against the attacks tried)**, for the verifier-factored route (`lu=None`) | Families tried: 9 families × 3,000 systems with exact truth, plus linsys-dev-v1. The refusal removed every miss: 243 dot2 and 27 binary64 misses without it, 0 with it. The 95 % upper bound is 1.0e-3 per family generator (§4.1). **Cost:** 16.7 % of linsys-dev-v1 is refused (30 of 180; 95 % CI 11.5–22.9 %). On every one of those 30, the unrefused modelled bound covered the true error, and on 27 of them the certified approximate-inverse route also gave a bound (§4.3). **Out of scope of the fix:** an adversarial candidate on a well-conditioned matrix makes both modelled routes miss (O1). A producer-supplied LU bypasses the refusal (O2). |

**New findings**

| # | Finding | Severity | Status |
|---|---|---|---|
| V1 | Mixed int/float Python lists are rounded by numpy before `exact_f64` sees them. The dot2 routes then establish false statements | **unsound** (input boundary) | confirmed (3 tests), not mitigated |
| V2 | Claims are not domain-checked: `_verdict` compares `est <= float(claim)`. A Fraction, longdouble or int claim strictly below the established bound passes | **wrong verdict** (≤ ½ ulp of the claim; the established bound itself is right) | confirmed (8 tests), not mitigated |
| V3 | Plug-in adapter: `Value.denote()` rounds AFFINE products, and ref-impl `storage_to_f64` lets i64 2^53 + 1 through as 2^53. `linsolve.check` then accepts float64. No false statement was found for the 3 binary64 methods: 0 of 3,000 per method | domain rule not enforced (no unsound result found) | confirmed (2 tests), not mitigated |
| V4 | H0 is not re-checked after the drivers' single probe. `run.py` probes before it imports the experiment module, and 31 shared objects are loaded after the probe. Under FTZ or DAZ set later, 98–100 % of subnormal-family bounds are below the exact residual | **unsound** (temporal coverage of H0) | confirmed (2 tests), not mitigated. Named as a residual in the module docstring |
| N1 | `exact_f64`'s integer path reads the caller's buffer twice (copy, then the exactness test). A concurrent writer can make an inexact snapshot pass | minor | `[reasoned]`, not demonstrated |
| N2 | `np.ma.MaskedArray` is accepted, and masked entries are used as data | nit | `[measured]` |
| N3 | `exact_scalar(10**400)` raises `OverflowError`, which escapes `check()`. A ragged list raises `ValueError`. Both stop the check (fail-closed), but neither returns `unknown` | nit | `[measured]` |
| N4 | `check_eft` passes under RU. The dot2 setups of the mutation and evidence drivers call only `check_eft`; RU is caught only by `run.py`'s earlier `check_fp_mode` | minor | `[measured]` |
| O1 | Modelled route, not near singular: a 5×5 matrix found by hill climbing has dgecon below ‖A⁻¹‖∞ by ×25.6, with n·u·κ̂ = 1.3e-14. With a producer-chosen x, both modelled routes pass a false forward claim (error/bound 2.56). For small perturbations the dot2 route misses where the binary64 route covers | outside F3; a known property of `modelled` | `[measured]` |
| O2 | With a producer-supplied `lu`, κ̂ comes from the producer's evidence. The LU of A + I bypasses the refusal on near-singular systems in 249 of 249 cases, and every resulting bound misses | outside F3; the dependency is documented | `[measured]` |

Killing these planted inputs measures the power of my attacks for these classes only. Every zero count below holds for its own generator and says nothing about inputs in general.

## 1. Method

**Truth** `[computed]`:
- Exact rationals are decoded from the binary64 bits (`ba64.exact_fraction`, integer arithmetic only), so truth does not depend on the floating-point mode.
- Forward errors come from exact `Fraction` Gaussian elimination: n ≤ 12 for dense matrices, and exact back substitution up to n = 60 for triangular ones.
- On linsys-dev-v1, the triangular class gets exact back substitution (n ≤ 128). The other classes use `linsys.reference_solution`, with mpmath residuals at 40 digits, keeping only converged references (171 of 171). I widen its error by 4 × `rel_correction` × ‖x*‖.
- Backward statements are judged by the Rigal–Gaches condition ‖r‖∞ ≤ ε_A‖x‖∞ + ε_b. In the ∞-norm this condition is necessary and sufficient.

**Intervals:** Clopper–Pearson, 95 %, via `sq0h.stats.proportion_ci`. A zero count gets the one-sided upper bound and the name of the generator it holds for.

**Sample sizes.**
- The review measured miss rates of 5.5 % (dot2) and 0.52 % (binary64) on its near-dependent family.
- N = 3,000 per family gives a one-sided 95 % bound of 1.0e-3 on a zero count, which is 5× below the binary64 rate.
- At a true rate of 0.52 %, the chance of seeing 0 in 3,000 is 0.9948^3000 ≈ 1.6e-7.

**Turning the refusal off.** `L.SINGULARITY_LIMIT = inf`, set only for the call and restored afterwards, reproduces the 0.1.x behaviour of both modelled routes. Both modules read this constant at call time `[source: linsolve.py line 252, residual_dot2.py line 466]`.

## 2. Attack 1: the input domain

### 2.1 What gets through `exact_f64` / `exact_scalar` `[measured]`

| Input | Result | OK? |
|---|---|---|
| int64 array with 2^53 + 1; pure-integer list `[[2**53+1]]` | `Inapplicable` | yes |
| integers ≥ 2^64 in a list (numpy gives dtype object), with or without floats | `Inapplicable` | yes |
| **list mixing an int > 2^53 with a Python float or an np.float32 scalar** | **accepted as float64, integer already rounded** | **no (V1)** |
| longdouble array or scalar; list mixing longdouble and float | `Inapplicable` | yes |
| complex; object; Fraction; Decimal in a list; None; str; structured dtype; timedelta | `Inapplicable` | yes |
| bool, float16, float32 (subnormal float32 included), uint64 ≤ 2^63 exactly representable | accepted, exact | yes |
| big-endian `>f8`; read-only strided view; negative stride; Fortran order; strided x | accepted. `eps_A`/`eps_b` bits equal the C-order result | yes |
| 0-d array for A or x | `unknown` (shape) | yes |
| `np.matrix` | accepted as ndarray | yes |
| `np.ma.MaskedArray` | accepted; mask ignored, masked data used | nit (N2) |
| eps: longdouble, Fraction, 0-d array, str, None, np.bool_ | `unknown` (input domain) | yes |
| eps: Python int > 1.8e308 | `OverflowError` escapes `check()` | nit (N3) |
| claim values (`claim["eps"]`, `["eps_A"]`, `["eps_b"]`) | not checked; `float()` | **no (V2)** |
| `R`; `lu[0]` | `exact_f64` (snapshot) | yes |
| `lu[1]` (pivots) | not used by `dgecon` | n/a |
| object whose `__array__` returns a different array on each call | `__array__` called exactly once per input; result bit-identical to the first snapshot, for the dot2 AI, binary64 AI and dot2 RG routes | yes |

### 2.2 V1: a mixed int/float list defeats the domain check (unsound)

**Cause** `[source: ba64.py lines 60–68]`:
- `exact_f64` first calls `np.asarray(v)`.
- For a Python list, numpy finds a common dtype. An int next to a float gives float64, and the conversion rounds the int.
- The dtype is then `f8`, and the array is accepted.

**JSON.** `json.loads('[[9007199254740993, 0.5]]')` produces exactly such a list. It becomes float64 `[measured]`.

**Deterministic case** (tests `test_v1_*`):
- Data: A = [[2^53 + 1, 0.0], [0.0, 1.0]], b = [2^53, 1.0], x = [1, 1]. Exact r₁ = −1.
- `D.check(..., M_RG, claim=(1/4, 1/4))` returns kind `abs`, verdict **pass**, with ε_A = ε_b = 4.45e-308. Any admissible perturbation changes r by at most 1/2, so the pass is false.
- `M_AI` establishes ε = 3e-323. The exact forward error is 1/(2^53 + 1) ≈ 1.1e-16.
- The binary64 routes return ε_A ≈ 3.0 (RG) and ε ≈ 6.0 (AI) and fail the claims.
- Both condition-estimate routes refuse: κ = 2^53.

**Rate under a JSON-like generator** `[measured: python3 mixed_search.py 11 3000]`. Each case has n = 1–4, and each entry has a ½ chance of being an odd integer in (2^53, 2^60), otherwise a float N(0,1)·2^[40,60). b is N(0,1)·2^55 and x = numpy.linalg.solve of the float64 data. Truth is exact for the integers as given.

| route | false statements / 3,000 | 95 % CI |
|---|---|---|
| dot2 rigal-gaches | **1,357** | 43.4–47.0 % |
| dot2 approx-inverse | **172** | 4.9–6.6 % |
| dot2 condition-estimate | 1 | 0.0008–0.19 % |
| binary64 RG / AI / CE | 0 each | one-sided upper 1.0e-3 |

**Why the binary64 routes survive** `[reasoned]`:
- The coercion error is below u|a_ij| per entry, so it adds at most u(|A||x|)_i to each residual.
- The γ_{n+1}(|b| + |A||x|) term exceeds that unless the actual rounding error of r̂ is within u|A||x| of its worst case.
- The dot2 bound has no such slack, as the review already said for int64.

**Fix direction** `[reasoned]`. Do not let numpy pick the dtype for Python sequences. Either:
- refuse lists outright (`isinstance(v, (list, tuple))` gives `Inapplicable`) and require an ndarray; or
- convert element by element, keeping Python ints as Python ints (`np.asarray(v, dtype=object)`), check each int exactly, and convert each float exactly.

The `exact_f64` docstring's "everything else gives Inapplicable" holds only for ndarray inputs.

### 2.3 V2: the claim is coerced (wrong verdict)

`_verdict` reads `est.eps <= float(claim["eps"])` `[source: linsolve.py lines 147–149]`.

- **Case:** a claim strictly below the established bound that rounds up to it: Fraction(est)·(1 − 2⁻⁶⁰), or the same value in longdouble.
- **Result:** the verdict is **pass** on all four certified routes (binary64 and dot2, RG and AI) and for both claim types, 8 of 8 `[measured: test_v2_*]`.
- **Bound on the error:** at most ½ ulp of the claim (`int` claims above 2^53 likewise). The established bound is still correct.
- **What is wrong:** the `pass` says the claim is at least as weak as an established bound, and that is false.
- **Fix:** compare exactly. Python compares `float <= Fraction` and `float <= int` exactly, so drop the `float()`. Alternatively, run the claim through `exact_scalar` and return `fail` with a domain reason.

### 2.4 V3: the ref-impl plug-in path

The adapter calls `L.check(A_v.denote(), b_v.denote(), x_v.denote(), ...)` `[source: plugins/sq0h-linsolve/verifier.py line 88]`. `exact_f64` therefore sees binary64 data that `denote()` has already rounded.

**Two routes past the domain rule** `[measured]`:
- **AFFINE values.** `denote()` computes `x * a.scales[g]` in binary64, rounding to nearest (ref-impl `value.py` `denote`, whose docstring says "AFFINE products s*q are rounded to nearest"). For i32 Q = [[3, 7], [9, 22]] with scale 0.1, all four entries are inexact.
- **i64.** `storage_to_f64` refuses only when `abs(out) > 2**53` after conversion (ref-impl `etypes.py` lines 76–79). So 2^53 + 1 becomes 2^53 and passes. This is an off-by-one in ref-impl: it should compare the exact integers, or use `>=` before converting.

**Soundness** `[measured: python3 plugin_affine.py 7 3000]`. Each case has n = 1–4, i32 entries uniform in ±2^30, and an f64 scale uniform in [0.05, 0.95)·2^[−3,3]. `denote()` was inexact in 3,000 of 3,000 cases. For each of the three methods, the plug-in established a false statement about the denoted problem in **0** of 3,000 cases (one-sided 95 % upper bound 1.0e-3, for this generator only). The reason is the γ slack of §2.2 `[reasoned]`.

**What follows.** V3 is a contract defect, not a demonstrated unsound verdict. It would become unsound if a dot2 method were exposed through a plug-in.

**Fix:**
- In the adapter, refuse `repr.affine is not None` unless the products are checked to be exact (q·s exact iff `Fraction(s)·q` equals the rounded value).
- For integer etypes, check exactly in Python ints.
- Hand the i64 off-by-one to ref-impl.

### 2.5 The snapshot claim

- `exact_f64` copies at entry.
- An `__array__` object is called exactly once per argument, and the result equals the first snapshot bit for bit `[measured]`.
- Within one call there is no second read of `A`, `b`, `x`, `R` or `lu[0]` `[source: linsolve.py lines 174–260; residual_dot2.py check]`.
- **Exception (N1).** In the integer path, `out = np.array(arr, dtype=float64)` reads the caller's buffer. `np.abs(arr.astype(object))` and `int(flat_in[i])` then read it again.
  - Suppose a concurrent writer changes an entry from 2^53 + 1 to 0 between those reads.
  - The rounded 2^53 is then kept: the entry is no longer in `big`.
  - Such a snapshot holds a value the caller never stored.
  - This is `[reasoned]`, not demonstrated. **Fix:** copy once (`arr = np.array(arr, copy=True)`) and run both the conversion and the test on that copy.
- **The verdict is about the snapshot, not the caller's buffer.** The evidence carries no digest of A, b and x. A consumer can therefore not tell which data a verdict was for if the buffer changed (nit; a digest of the snapshot would fix it).

## 3. Attack 2: the floating-point-mode probes

### 3.1 Per mode `[measured: python3 fpmode_child.py HARNESS MODE 900 20261202; one child process per mode, MXCSR set with glibc fesetenv as in tests/test_review_dot2-adversarial.py]`

| MXCSR mode | `check_fp_mode` | `check_eft` | `check()` full probing, DAZ case (dot2 RG, binary64 RG) | 1-element vs SIMD paths |
|---|---|---|---|---|
| default 0x1f80 (control) | passed | passed | sound `fail` | equal; all probes correct |
| FTZ only | **FPModeError** (py. and np. `no_ftz_*`, `no_daz_*`) | FPModeError | FPModeError | equal |
| DAZ only | **FPModeError** (`no_daz_*`) | FPModeError | FPModeError | equal |
| FTZ + DAZ | **FPModeError** | FPModeError | FPModeError | equal |
| RU | **FPModeError** (`rn_tie_up`) | **passed** (N4) | FPModeError | equal |
| RD | **FPModeError** (`rn_tie_down`, `rn_tie_neg`, `rn_nearest`) | FPModeError | FPModeError | equal |
| RZ | **FPModeError** (`rn_tie_down`, `rn_nearest`) | FPModeError | FPModeError | equal |

**Other control bits:**
- **x87 control word.** RC = RU, RC = RZ and precision control 24-bit all left both probes passing. In 600 cases per mode there were 0 bound violations for both routes, because the bound path uses no x87 arithmetic `[measured: fpmode_child_x87.py]`.
- **Exception masks.** Unmasking underflow, inexact or denormal-operand ends the process with SIGFPE (exit 136) inside the probe `[measured: unmask.py]`. That is fail-closed.

On x86-64 the remaining MXCSR state is RC, FZ, DAZ and the masks, and each was tried. So the probe set covers the MXCSR state space `[reasoned]`. Other ISAs were not tried.

### 3.2 The numpy SIMD path

Each of the 9 `ba64._PROBES` was run under every mode with four operand shapes:
- length 1 (what the probe uses);
- 1,023 contiguous elements;
- a stride-2 view;
- a buffer misaligned by 3 bytes.

In all 63 mode × probe cells, all four shapes returned the same bit pattern `[measured]`. So on this build and CPU, the verdict of the 1-element probe carries over to the vectorised loops that the residual uses. No path was found that is correct under the probe and wrong in SIMD, or the reverse.

### 3.3 V4: a mode change after the probe is not seen

**Who probes once.** Every experiment driver probes once and then calls `check(..., fp_checked=True)`:
- `linsolve_mutation`, `linsolve_evidence`, `linsolve_cost` and `compare_dev` `[source: grep fp_checked=True]`;
- `run.py` calls `ba64.check_fp_mode()` and **then** imports the experiment module `[source: run.py lines 77–80]`.

**What loads after the probe** `[measured: python3 window.py HARNESS <module> for the evidence, mutation and cost modules]`. 31 shared objects are mapped after the probe. They include scipy's OpenBLAS, libgfortran, libquadmath, the scipy.linalg extensions and numpy.random. MXCSR control bits were 0x1f80 at the probe, after the import, and after one check per route plus one mpmath reference. So in this pinned configuration nothing changed the mode. That is a single observation of a deterministic configuration, not a rate: any other library set (a wheel linked with `crtfastmath.o`, or a library that calls `fesetround` or `_MM_SET_FLUSH_ZERO_MODE`) is not covered.

**What happens if the mode does change** `[measured: the same children, with residual_dot2 and ba64.residual_norm_bound_inf called as a fp_checked=True caller would; b = RN(A x) in the mode; 300 cases per family]`:

| mode set after the probe | dot2 bound below exact residual (subnormal-product / subnormal-x / ordinary) | binary64 bound below exact residual |
|---|---|---|
| FTZ | 295 / 295 / 0 | 296 / 295 / 0 |
| DAZ | 295 / 300 / 0 | 296 / 300 / 0 |
| FTZ + DAZ | 295 / 300 / 0 | 296 / 300 / 0 |
| RU | 16 / 0 / 1 | 0 / 0 / 0 |
| RD | 20 / 0 / 3 | 0 / 0 / 0 |
| RZ | 11 / 0 / 0 | 0 / 0 / 0 |

**Why the binary64 route survives directed rounding** `[reasoned]`. BA64's nextUp of any faithful rounding is still an upper bound, and γ has slack. The EFTs, by contrast, are exact only in RN.

**Reproducer.** In `test_v4_*` the child probes as the drivers do, sets FTZ|DAZ, and calls `check(..., fp_checked=True)` on the review's DAZ case. The result is verdict **pass** with ε_A = ε_b = 5e-324 for both routes, where ‖r‖ = 2⁻¹⁰⁰⁰.

**Cost of closing it** `[measured, indicative vehicle cost, not a limit]`:
- `check_fp_mode` takes 26 µs and `check_eft` 129 µs (medians of 200).
- One `check(fp_checked=True)` takes 175 µs (binary64 RG, n = 8) up to 91 ms (AI, n = 128).
- Re-probing per batch costs nothing measurable. Comparing MXCSR with the value saved at the probe (one `fegetenv`) is O(1) per call.

**Fix direction** `[reasoned]`:
- `fp_checked=True` re-validates cheaply, by comparing control bits with the probe's snapshot on x86-64 and re-probing elsewhere.
- `run.py` probes after `import_module` and after `setup`.
- Records carry the probe time.

The records' `fp_mode = "RN, gradual underflow (probed)"` is written once per run and is not re-checked.

### 3.4 N4: `check_eft` is not a complete H0 probe

Under RU, the EFT probes happen to be exact, and `bits_of(h) == bits_of(x*y)` compares two values computed in the same mode. So `check_eft` passes. The dot2 setups of `linsolve_mutation` and `linsolve_evidence` call only `check_eft` `[source: lines 109 and 679]`. They depend on `run.py`'s `check_fp_mode` for RU. A caller that runs `setup` directly (for example a test) gets no RU protection. Under RU the dot2 bound fell below the exact residual in 17 of 900 cases (§3.3).

## 4. Attack 3: the near-singularity refusal

### 4.1 Families with exact truth `[measured: python3 sing.py HARNESS FAMILY SEED 3000; seeds 20261202 (near-dependent, svd-*), 20261203 (hilbert*, gauss), 20261204 (tri-*, kahan); x = numpy.linalg.solve; lu = None]`

Misses are exact forward error > modelled bound. In the "without refusal" column, the binary64 count comes first and the dot2 count second. The 95 % CIs are two-sided for nonzero counts. A zero at 0.2.0 has the one-sided upper bound 1.0e-3.

| family (n) | n·u·κ̂ median / max | misses without refusal | misses at 0.2.0 (b64, dot2) | refused | refused, but the unrefused bound covered (b64 / dot2) | of those, certified dot2-AI available |
|---|---|---|---|---|---|---|
| near-dependent (2–6), the review's family | 48 / 2.9e4 | 24 (0.51–1.19 %) / **217** (6.3–8.2 %) | 0, 0 | 3,000 | 2,976 / 2,783 | 0 |
| svd-one-small, κ₂ ∈ 10^[8,20] (2–8) | 0.041 / 3.5e3 | 3 / 16 (0.31–0.86 %) | 0, 0 | 1,707 (55.1–58.7 %) | 1,704 / 1,691 | 632 |
| svd-geometric, κ₂ ∈ 10^[8,20] (2–8) | 0.036 / 1.4e4 | 0 / 10 (0.16–0.61 %) | 0, 0 | 1,682 (54.3–57.9 %) | 1,682 / 1,672 | 656 |
| Hilbert ×2^k (2–12) | 7.7e-7 / 53 | 0 / 0 | 0, 0 | 859 (27.0–30.3 %) | 859 / 859 | 579 |
| Hilbert, relative 2^-[30,52] perturbation (4–12) | 3.0e-5 / 6.1e3 | 0 / 0 | 0, 0 | 716 (22.4–25.4 %) | 716 / 716 | 594 |
| triangular, unit diagonal, −1 above (growth ~2^n) (4–60) | 2.4e-4 / 2.3e5 | 0 / 0 | 0, 0 | 1,267 (40.5–44.0 %) | 1,267 / 1,267 | 795 |
| triangular N(0,1), ±1 diagonal (4–60) | 1.4e-9 / 1.4e-3 | 0 / 0 | 0, 0 | 0 | 0 | – |
| Kahan, θ = 1.2 (4–60) | 4.7e-9 / 6.7e-4 | 0 / 0 | 0, 0 | 0 | 0 | – |
| Gaussian (2–8), control | 1.7e-14 / 3.8e-11 | 0 / 0 | 0, 0 | 0 | 0 | – |

**Worst misses without the refusal** (exact error / bound):
- near-dependent: 96 (binary64) and 809 (dot2);
- svd-one-small: 3.7 and 70;
- svd-geometric: 16 (dot2).

**Result.** The refusal removes every miss of both modelled routes in these families. Over all 27,000 systems, 0 misses remain at 0.2.0. The one-sided upper bound is 1.0e-3 for each family's generator, and 1.1e-4 for the equal mixture of the nine.

### 4.2 Where the misses are, by n·u·κ̂ (pooled over the nine families) `[computed from §4.1 rows]`

| n·u·κ̂ | systems | dot2 misses without refusal | binary64 misses without refusal | refused at 0.2.0 | certified dot2-AI available |
|---|---|---|---|---|---|
| < 2⁻⁷ | 17,769 | 0 | 0 | 0 | 17,769 |
| [2⁻⁷, 0.1) | 1,453 | 0 | 0 | all | 1,453 |
| [0.1, 1) | 726 | 0 | 0 | all | 722 |
| [1, 5) | 948 | 0 | 0 | all | 746 |
| [5, 10) | 436 | 8 | 2 | all | 62 |
| [10, 100) | 3,648 | 205 | 24 | all | 171 |
| ≥ 100 | 2,020 | 30 | 1 | all | 102 |

**Onset and margin:**
- The smallest n·u·κ̂ with a miss was 5.35 (dot2) and 6.1 (binary64).
- In [2⁻⁷, 5) the counts were 0 misses in 3,127 systems. That bounds the miss rate the refusal prevents in that band by 9.6e-4, for this mixture.
- So on these generators, the threshold 2⁻⁷ sits more than 2.5 decades below the first miss.

That margin is not a proof. The estimator can be fooled (O1), and the refusal reads the same estimate.

### 4.3 Refusals on linsys-dev-v1 `[measured: python3 devset.py HARNESS, all 180 instances, x = numpy.linalg.solve]`

The two modelled routes made identical refusal decisions on every instance. 30 of 180 were refused (16.7 %; 95 % CI 11.5–22.9 %). Each cell has 3 instances, and the entries below are refused / 3.

| class | κ₂ | n = 8 | n = 32 | n = 128 |
|---|---|---|---|---|
| svd-geometric, svd-one-small, svd-one-large | 1e12 | 0 | 3 | 3 |
| spd | 1e12 | 0 | 2 | 3 |
| badly-scaled (s = 3) | – | 0 | 1 | 3 |
| triangular | – | 0 | 0 | 3 |
| every class at κ₂ ≤ 1e8; gaussian; diag-dominant | | 0 | 0 | 0 |

- **Threshold position.** The smallest refused n·u·κ̂ was 0.0090 and the largest unrefused 0.0070.
- **Legitimate refusals.** For all 30 refused instances, the 0.1.x modelled bound of both routes covered the true forward error. So every refusal on the dev set was of a legitimate instance.
- **Alternatives.** On 27 of the 30, the certified dot2 approximate-inverse route established a bound. The 3 without one are the triangular n = 128 instances, where n·u·κ̂ was 1.1e3–2.5e3.
- **Unrefused instances.** All 150 were covered by both routes (one-sided upper bound 2.0e-2 on misses for this set).

**Conclusion** `[reasoned]`. On the dev set the refusal buys nothing measurable and costs a sixth of the modelled-route answers. On 9 in 10 of those, a certified answer was available at O(n³). A threshold near n·u·κ̂ ≈ 1 would have refused only the 3 triangular n = 128 instances (n·u·κ̂ ≥ 1.1e3), which are exactly the ones without a certified alternative. Every other dev-set instance had n·u·κ̂ ≤ 0.36. That threshold would still have refused every miss in §4.2, because the misses start at 5.35. "Refuse only if the certified route also fails" would have given the same result. Both are tuning observations on these generators, not proofs.

### 4.4 O1: the modelled routes under an adversarial candidate (outside F3)

**The matrix** `[measured: python3 est_search.py 1 60000]`:
- A hill climb on 3×3 to 8×8 matrices, keeping n·u·κ̂ < 2⁻⁷, found a 5×5 matrix with κ∞ ≈ 606.
- dgecon's estimate of ‖A⁻¹‖∞ there is 3.06, against the true 78.2, a ratio of **25.6**. The safety factor is 10.
- The second seed reached 19.5.

**The candidate.** It is x = x* + t·A⁻¹s, with s the sign vector of the largest row of A⁻¹:

| t | binary64 CE error/bound | dot2 CE error/bound |
|---|---|---|
| 1e-3, 1e-6, 1e-10 | **2.56** | **2.56** |
| 1e-13 | 1.42 | 2.51 |
| 1e-14 | 0.26 | **1.49** |
| 3e-15 | 0.09 | **1.21** |

- Both routes pass a false forward claim, and the refusal does not apply (n·u·κ̂ = 1.3e-14).
- The certified dot2 AI route covers: ε = 7.824001613e-05 against an exact error of 7.824001555e-05.
- For small t the binary64 route's γ slack covers and the dot2 route does not. So outside the refused region the modelled pair is still not equivalent. This agrees with the revised docstring ("the modelled pair is not shown to be").

This is the `modelled` derivation behaving as labelled. A producer who chooses x can exploit any matrix on which the estimator underestimates by more than the safety factor. No failing test is written, because a test demanding no misses from a `modelled` route would encode a wrong expectation.

### 4.5 O2: a producer-supplied factorization bypasses the refusal (outside F3)

**Setup** `[measured: inline script, 249 near-dependent systems with n = 4 and A[3] = A[0](1 + 2^-k), k ∈ [30, 50)]`. With `lu = None`, both routes refused 249 of 249. With `lu = lu_factor(A + I)`, both routes refused 0 and missed in 249 of 249.

**Why.** κ̂ is computed from the evidence. The docstring already says the route's validity depends on that evidence (D-exp-framework-04 amendment 1), so this is a scope note. The refusal does not protect the `needs: factorization` variant.

## 5. What this review did not do

- **Platforms:**
  - only x86-64 Linux with glibc;
  - no other ISA, no other numpy build (for example one with FMA contraction inside ufunc loops), and no other BLAS.
- **Threads:**
  - the per-thread MXCSR of threads created before a mode change (for example OpenBLAS workers) was not examined;
  - it affects only R, the LU factors and dgecon, which the certified routes recompute or do not depend on `[reasoned]`.
- **N1** (the integer-path race) and the buffer-versus-snapshot ambiguity were reasoned, not demonstrated.
- **Sizes:** the families used n ≤ 12 for dense matrices and n ≤ 60 for triangular ones, and the dev set reached n ≤ 128. Large-n estimator behaviour near the threshold was not attacked.
- **O1:** the estimator search was a 60,000-step hill climb per seed, 2 seeds. Published dlacn2 counterexamples were not looked up.
- **Proofs:** none were re-reviewed. Theorem D1 is out of scope here.

## 6. Status for the research log

**Status of each finding:**
- **`dot2-proof` F1 / `dot2-adversarial` F2:** still open. The original forms are fixed (int64, longdouble, complex, pure-int lists). Bypassed by V1, unsound on the dot2 routes. V2 and V3 are further holes at the same boundary.
- **`dot2-adversarial` F1:** resolved and verified for `check()` with full probing (§3.1–3.2). V4 is newly discovered, the same defect class reached through `fp_checked=True`. It is confirmed and not mitigated.
- **`dot2-adversarial` F3:** resolved and verified for `lu = None` on the families tried (§4.1–4.3). The refusal is over-conservative on the dev set: 16.7 % of instances are refused, all legitimately. O1 and O2 are newly discovered scope limits of the modelled routes.
