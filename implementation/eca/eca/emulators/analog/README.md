# analog: an emulated analog in-memory-computing crossbar

One eca.engine 1.0.0-draft.1 engine, `analog` (`descriptor.json`,
`analog.plugin.json`, class `AnalogEngine` in `engine.py`). It performs
`linalg.matvec` on a resistive crossbar and `linalg.solve` with a one-step
closed-loop circuit in the style of Sun et al., PNAS 116(10) 2019
[unverified: recalled, not re-read in this session]. The descriptor is
*derived* from the configuration by `AnalogEngine.describe` (the loader calls
it on every load); `gen_descriptors.py` writes the default instance's
descriptor to `descriptor.json`, and `tests/test_analog.py` checks that the
file and the code agree.

Tags: [source] read in a primary source in this session, [computed] checked
by a named test, [measured] observed in a run (conditions stated),
[reasoned] argued here, [unverified] recalled and not checked.

**Prototype limits** (labelled once here, and again where they matter):
- **This is an emulator, not a device.** Every noise source is drawn from
  NumPy's `PCG64DXSM` generator under the model of section 2. The model and
  its default parameters are recalled orders of magnitude for a mid-range
  resistive or phase-change crossbar [unverified]; nothing here is a
  measurement of a device, and every result below is a property of this
  model under its configuration, not of analog computing.
- **Binary64 host arithmetic.** The array's current sums and the solver's
  settled state are computed in IEEE binary64 with canonical-order NumPy
  element operations (no BLAS), so runs are bit-reproducible. A physical
  array sums currents and settles in continuous time. The emulator's own
  rounding is bounded by a separate, generous host term in the matvec bound.
- **The solver always settles.** The emulator computes the settled state
  G⁻¹b for every nonsingular conductance matrix. Whether a physical closed
  loop is stable for a given matrix is not modelled. I recall that the
  feedback configuration needs conditions on the eigenvalues of the
  conductance matrix (positive real parts) [unverified]. If so, many test
  matrices (for example random orthogonal factors, as in the first hybrid's
  generator) would not settle on a device. See friction F-A8.
- **Finite loop gain** is modelled only as a scalar shortening of the
  settled state by `loop_gain_error` (default 0). A real finite-gain loop
  gives a matrix-dependent error [reasoned]; that is not implemented.
- **Times are Python times** on this host. `time_ns` in the descriptor is
  this emulator's wall time (calibrated, section 6), not a device time. A
  device-time PROXY is reported per call in `usage.detail`.
- **Energy is the PROXY** of `eca/energy.py` (constants [unverified]) plus a
  local programming constant (section 6).
- **No tiling.** An operation must fit one array (`rows` × `cols`); larger
  inputs are refused, not split.

## 1. Operations

| op | inputs | params (v0 envelope) | output | bound attached |
|---|---|---|---|---|
| `linalg.matvec` | `A` f64 (m×n, m ≤ rows, n ≤ cols), `x` f64 (n) | none | `y` f64 (m) | `prob.abs`, element granularity, max norm, scope joint, derivation `modelled` (capped to `claimed` at the boundary, Rule 5.1) |
| `linalg.solve` | `A` f64 (n×n, n ≤ min(rows, cols)), `b` f64 (n) | `out_range` (positive finite number; default `solve_out_range`) | `x` f64 (n) | `unknown` |

Preconditions declared for the solve: `square`, `nonsingular`. The optional
`out_range` parameter is advertised in `advisory.params["linalg.solve"]`
(with its default), where the coordinator's refine strategy looks for it to
widen the range after a clipped correction, as the bare hybrid kernel does.
eca.engine draft.1 cannot declare call parameters (friction F-LB9). Every output
Value has `PROV` origin `engine-output`, producer = the engine id, op, and
`INPUTS` = the input digests. There is no `SEED` (the ops are not seeded:
replay is `log-required`, section 5). The matvec output bound is built by
`eca.core.compose.propagate` from the engine's local error. With exact
inputs it is that local error; with non-exact inputs it is R-MATVEC with
R-PROB [computed: test_execute_non_exact_input_bound].

Refused (ValueError, before anything is produced): non-f64 inputs, sizes
beyond the array, a non-square solve, an `out_range` that is not a positive
finite number, unknown parameters, NaN or infinite inputs (a crossbar
cannot be driven with them), and a caller-supplied programming key reused
for a matrix of another shape [computed: test_execute_refusals,
test_config_refuses_unknown_and_out_of_range].

## 2. Device and converter model

Conductances are normalized to `g_max = 1`. Time is the coordinator's
**virtual** clock, `ExecContext.device_time_ns`; it travels through
`eca.boundary` in the call frame [computed: test_engine_session_round_trip].

| Parameter | Unit | Default | Meaning |
|---|---|---|---|
| `rows`, `cols` | devices | 512, 512 | array size (`max_dims`) |
| `arrays` | count | 1 | programmed arrays kept (LRU cache of matrices) |
| `g_levels` | levels | 0 | conductance quantization: 0 = continuous, else levels on [0, g_max] |
| `sigma_prog` | relative (1) | 0.02 | multiplicative programming variation: G = G_target · max(0, 1 + σ ξ), ξ ~ N(0,1) per device. At most 0.25 (section 3.4) |
| `p_stuck` | probability per device | 1e-3 | device stuck after programming |
| `f_sa1` | fraction | 0.5 | share of stuck devices stuck at g_max (the rest at 0) |
| `program_verify` | bool | true | read back after programming and identify stuck devices (modelled as perfect identification): their known deviations enter the bound; they are never silently corrected. Off: the devices stay unidentified and the bound covers them from p_stuck (section 3, "Unidentified stuck devices") |
| `nu_mean`, `nu_std` | 1 (drift exponent) | 0.05, 0.01 | drift G(t) = G(t₀)·(t/t₀)^(−ν), ν ~ N(nu_mean, nu_std²) per device, t₀ = 1 s; stuck devices do not drift |
| `max_age_s` | s (virtual) | 3600 | reprogram when the age exceeds it. nu_std·ln(max_age_s/t₀) ≤ 8 (section 3.4) |
| `drift_compensation` | bool | true | multiply outputs by c = (t/t₀)^nu_mean (a global correction) |
| `dac_bits` | bits | 8 | input DAC: x/max|x| rounded to 2^(b−1) − 1 levels per sign |
| `adc_bits` | bits | 8 | output ADC: codes −Q..Q, Q = 2^(b−1) − 1 |
| `adc_range` | fraction of n·g_max | 0.25 | matvec ADC full scale ±adc_range·n·g_max; outputs beyond it are clipped and counted |
| `sigma_read` | fraction of full scale | 5e-4 | additive read noise per output per call: N(0, (σ_read·n·g_max)²) for matvec, N(0, (σ_read·R)²) for solve; fresh every call |
| `k_sigma` | 1 | 4 | the per-call bound's level k ∈ 1..8 |
| `loop_gain_error` | relative | 0 | solver: settled state × (1 − loop_gain_error) |
| `solve_out_range` | normalized units of x | 16 | solver ADC full scale R (per call: `out_range`) |
| `instance`, `seed` | — | "analog", 0 | **vehicle only**: the instance name (gives the id) and the emulator seed. Never in the descriptor |

The defaults are order-of-magnitude choices for a mid-range resistive or
phase-change crossbar: a few percent programming variation, PCM-like drift
exponents around 0.05, 8-bit converters [unverified: recalled, not checked
against a datasheet].

**Matvec signal chain** (A m×n, x n → y m):
1. Mapping, once per programming: w = max|A|/g_max; each A_ij becomes a
   differential pair (G⁺, G⁻) = (max(A_ij, 0), max(−A_ij, 0))/w, optionally
   quantized to `g_levels`.
2. Programming: noise, stuck devices and drift coefficients are drawn once
   per programming, in a fixed draw order (so configurations that differ only
   in a parameter see the same device realizations).
3. Read at virtual age t: drift, then optional compensation c.
4. DAC: x_n = x/max|x|, quantized.
5. Currents I = (G⁺ − G⁻)(t)·x_q plus read noise.
6. ADC over ±adc_range·n·g_max; clipping counted.
7. De-scaling: y = c·ADC(I)·w·max|x| in binary64, evaluated as
   ldexp(((c·ADC(I))·m_w)·m_x, e_w + e_x) with w = m_w·2^e_w and
   max|x| = m_x·2^e_x (frexp): no intermediate can underflow or overflow
   before the power of two is applied (review EMU-1, section 3). This equals
   the earlier ((c·ADC(I))·w)·max|x| bit for bit whenever that order had no
   underflow or overflow [reasoned; computed on 200000 operand sets:
   tests/test_review_emulators.py], so results computed before the change
   are unchanged.

**Solve**: the same mapping, programming and drift. The circuit settles to
x_n = G_eff⁻¹ b_q, where G_eff = G⁺ − G⁻ is the programmed, noisy, drifted,
stuck-cell conductance matrix and b_q the DAC'd right-hand side. Then:
shortening by `loop_gain_error`, read noise, the ADC over ±R, and
de-scaling x = ADC(·)·max|b|/(w·c). A singular G_eff saturates every output
at +R (all counted as clipped, `detail["singular"]`).

**Programming policy.** A matrix is programmed on first use (cache key: A's
eca.xf digest, which names content only), when its virtual age exceeds
`max_age_s`, or when the virtual clock goes backwards; never otherwise
[computed: test_reprogramming_policy_uses_virtual_clock]. The solver's
factorization of the settled matrix is cached per (programming, virtual
time). That is an emulator shortcut: the settled state depends on nothing
else, outputs are bit-identical to a fresh factorization, and usage is
charged per call as before [computed: test_solve_factor_cache_is_bit_identical].

## 3. The per-call matvec bound (derivation [reasoned]; coverage [computed])

Write D for one device's relative deviation at read time,
D = c·max(0, 1 + σξ)·τ^(−ν) − 1 (τ = max(age, t₀)/t₀). With V = w·max|x| and
K = c·V, the output error of element i splits exactly into

y_i − (Ax)_i = V·Σ_j Gq_ij D_ij x_q,j (noisy devices)
 + V·Σ_j (stuck deviations)_ij x_q,j
 + V·Σ_j (Gq − A/w)_ij x_q,j (conductance quantization)
 + V·Σ_j (A/w)_ij (x_q − x_n)_j (DAC)
 + K·(read noise)_i + K·(ADC error)_i
 + host rounding.

Each term is bounded in BA64 (`_matvec_bound`, `last_terms` exposes them):

| Term | Bound | Kind |
|---|---|---|
| ADC | K·step/2 (unclipped elements; a clipped element gets +∞) | deterministic |
| DAC | V·Σ_j |A/w|_ij |x_q − x_n|_j | deterministic |
| conductance quantization | V·Σ_j |Gq⁺ − Gq⁻ − A/w|_ij |x_q,j| | deterministic |
| identified stuck devices (`program_verify` on) | V·Σ_j |c·stuck value − target| |x_q,j| per pair | deterministic |
| unidentified stuck devices (`program_verify` off) | V·max(c, 1)·g_max·(sum of the t − 1 largest |x_q,j|, each column twice), and m·C(N, t)·p_stuck^t in δ | worst case of a count that holds with probability ≥ 1 − C(N, t)·p_stuck^t per row |
| host rounding | γ_{2n+32}·(K·(n·max G + |ADC(I)| + step + full) + V·n) + (6n+16)·η·(K + V + 1) | deterministic, generous |
| device mean | V·|E D|·Σ_j (Gq⁺ + Gq⁻)_ij |x_q,j| | deterministic given the model |
| random | k·sqrt((κ·sd(D)·V·‖Gq_i ∘ x_q‖₂)² + (K·σ_read·n)²) | k-sigma |

- **Moments of D** (`device_moments`) [reasoned]: τ^(−ν) is lognormal, so
  E = exp(−ν̄L + s/2) and E[·²] = exp(−2ν̄L + 2s), with s = (ν_s L)².
  Writing A = max(0, 1 + σξ): E[A] ∈ [1, 1 + h] with h = σφ(1/σ), and
  E[A²] ≤ 1 + σ². So |E D| ≤ |m₁ − 1| + m₁h with m₁ = c·exp(−ν̄L + s/2), and
  Var D ≤ c²·exp(−2ν̄L + s)·(σ²eˢ + expm1(s)). The clip term h is not
  negligible at σ = 0.25: the exact excess is 1.8e-6, against a BA64 slack of
  1.8e-15 [computed: test_device_mean_bound_includes_zero_conductance_clip].
  An earlier version ignored it; fixed in this pass.
- **Skew factor κ** (`skew_factor`): D is a Gaussian times a lognormal
  factor, and its tail is heavier than Gaussian. A drift coefficient 4.6 sd
  below its mean at L = ln 3000 (ν_s = 0.01, σ = 0) moves D by +5.5 of its sd
  [computed: notes/friction-analog.md F-A3]. κ = max over j = k..8 of
  q_j/(j·sd D), where q_j is the exact two-sided E_j-quantile of |D − E D|
  for one device. It is computed by quadrature (`device_tails`, checked
  against mpmath at 30 digits [computed: test_device_tails_against_mpmath])
  and bisection, and enlarged by 0.1 %. It holds per device for every level
  [computed: test_skew_factor_covers_single_device_tail]. At the defaults and
  the maximum age, κ = 1.394 [computed]. **Modelling assumption, not proved:**
  that the κ-inflated Gaussian statement also covers sums over many devices.
  The coverage tests check it.
- **Probability**: per element P[|random part| > k·sd] ≤ E_k (the certified
  table of eca.spec.uncertainty §5) under that assumption, and the union over
  the m outputs gives δ = m·E_k (C7b). At k = 4, δ = 6.33e-5 per output, so a
  16-row call has δ = 1.01e-3. With k_sigma = 1 and m ≥ 4, δ reaches 1 and
  the output bound becomes `unknown`.
- **What the probability ranges over**: the programming draw (programming
  noise, drift coefficients, stuck devices) and the call's read noise. See
  section 5 for what that means for retries.
- **Unidentified stuck devices** (`program_verify` off; review EMU-2)
  [reasoned]. Each device is stuck independently with probability p_stuck
  (the engine's own model). In row i only the N = 2·nnz(x_q) devices of
  columns with x_q,j ≠ 0 can matter, and the number S_i of them that are
  stuck is Binomial(N, p_stuck). Union over t-subsets: P[S_i ≥ t] ≤
  C(N, t)·p_stuck^t. `stuck_count_bound` takes the least t with that tail
  ≤ E_k (t = N + 1 and tail 0 if none), rounded up. A stuck device
  contributes c·stuck value instead of its noisy conductance, a deviation
  |c·sv − Gq| ≤ max(c, 1)·g_max from its target; t − 1 of them move y_i by
  at most V·max(c, 1)·g_max times the sum of the t − 1 largest |x_q,j|
  (two devices per column). The other devices stay in the Gaussian and mean
  terms, whose l1/l2 over all devices bound those over the non-stuck subset
  (the stuck pattern is drawn independently of the noise). So
  δ = m·E_k + m·C(N, t)·p_stuck^t. Before this pass the bound left these
  devices out while claiming δ = m·E_k: with the defaults and verify off,
  36/60 calls of 32×32 violated it (CP95 [0.465, 0.724]) against
  δ = 2.0e-3 [measured: review probe t_analog_stuck.py]. At p_stuck = 1e-3
  and 32 dense columns, t = 3 (C(64, 3)·1e-9 = 4.2e-5 ≤ E_4), so each output
  carries up to two devices' worst case, about 2·K: honest, and far looser
  than with verify on. That is the price of not verifying.
- **Host rounding: underflow** (review EMU-1) [reasoned]. Every product that
  lands in the subnormal range has an absolute error up to η = 2^-1074,
  scaled by what multiplies it afterwards: A/w and x/max|x| (n per row,
  scaled by V), the two device products per device and the product G·x_q
  per column, and code·step in the ADC ((5n + 1), scaled by K), and the
  de-scaling's three products (scaled by at most V, 2V and 4V because
  m_w, m_x ∈ [0.5, 1)) plus ldexp's own rounding (1). Sums never underflow
  inexactly. (6n + 16)·η·(K + V + 1) covers the total. The earlier order
  ((c·ADC(I))·w)·max|x| put an underflow of (c·ADC(I))·w under the factor
  max|x| alone, which no term covered: with max|A| = 2^-1074 and max|x| =
  1e300, 50/50 calls broke the bound (worst err/ε 29.9 with noise off)
  [measured: review probe t_analog_exec2.py]; and with max|A| = 1e308,
  max|x| = 1e-300 that order overflowed to y = inf under a finite bound.
  An output that is not finite now gets ε = +∞.

### 3.1 Coverage and tightness

| Check | Result |
|---|---|
| Noise off: realized error ≤ the deterministic term, decided in exact rational arithmetic, 1440 + 480 elements; the worst element uses > 30 % of it | holds [computed: test_noise_off_equals_Ax_within_deterministic_quantization_term] |
| ADC term alone, DAC term alone: attained (> 0.9 and > 0.99 of the term) | [computed: test_adc_term_is_tight_and_dac_term_is_tight_on_one_column] |
| All noise on (σ 2 %, drift at 500 s with compensation, read noise, 8-bit converters, p_stuck 0.005 with verify), 16×16, T = 3000 calls | 0/3000 calls violate; 95 % Clopper-Pearson [0, 1.23e-3]; δ = 1.01e-3; elements 0/48000 [computed: test_coverage_of_per_call_bound_all_noise_on] |
| Same, drift compensation off, read at 900 s of a 1000 s life (mean drift 0.29), T = 2000 | 0/2000; CP95 [0, 1.84e-3] [computed: test_coverage_without_drift_compensation] |
| Same as the first row at 3000 s of a 3600 s life, T = 20000 (slow) | 0/20000; CP95 [0, 1.84e-4], below δ = 1.01e-3 [computed: test_coverage_large_run, `-m slow`, run 2026-12-02] |
| Stuck devices p = 0.01, verify **off**, 16×16 at 100 s, T = 400 | 0/400 (CP95 [0, 9.2e-3]), largest δ 1.34e-3; every element's ε ≥ its verify-on ε on the same devices [computed: test_stuck_cells_without_verify_are_in_the_bound_and_verify_tightens_it]. Before the review-fix pass this row read "221/400 calls violate: the bound breaks, as it should": the bound left out devices the engine's own p_stuck draws (finding EMU-2) |
| Same devices, verify **on** | 0/400 (CP95 [0, 9.2e-3]), δ = 1.01e-3 [computed: same test] |
| Defaults with verify **off** (p_stuck 1e-3), 32×32 Gaussian, fresh programming per call, T = 600 | the CP95 lower end ≤ δ = 3.4e-3; power 0.94 against a 5δ failure rate [computed: tests/test_review_emulators.py::test_emu2_verify_off_bound_accounts_for_unidentified_stuck_devices] |
| p_stuck 0.05, verify off, 6×6, T = 4000 (t − 1 = 5 devices per row in the worst case) | the CP95 lower end ≤ δ = 4.7e-4; power 0.90 against 5δ [computed: test_emu2_verify_off_high_stuck_rate_small_array_holds] |
| Noise off, extreme scales (max|A| subnormal with max|x| up to 1e300; max|A| near overflow with max|x| small; 500 random pairs over the whole exponent range) | no element exceeds its ε, decided exactly; non-finite outputs carry ε = +∞ [computed: test_noise_off_equals_Ax_within_deterministic_quantization_term, test_emu1_extreme_scales_noise_off_exact] |
| Tightness at the defaults, 64×64 dense, 200 calls per age: median over calls of max_i |error_i|/ε_i | 0.68 (95 % CI [0.67, 0.69]) at age 0; 0.54 [0.51, 0.55] at 600 s; 0.48 [0.46, 0.51] at 3000 s. The median ε of one call is 6.5 %, 14 % and 22 % of max|Ax| at those ages, and the k-sigma term is 67 % to 86 % of ε (medians) [measured: one run, seed 11, scratch script, not committed] |

The acceptance rule of the coverage tests is "the CP lower end ≤ δ": the
data do not show a failure rate above δ. Sample sizes give ~94 % to ~98 %
power against a bound that under-covers by 5× (each test's docstring gives
the binomial computation). They cannot show coverage *at* 1 − δ except in the
slow run, whose CP upper end is below δ.

### 3.2 Each noise source alone (intervals, justified n in each docstring)

- Programming noise (σ = 0.05, N = 2000 programmings): the error's sd per
  output is σ·‖A_i ∘ x‖₂ (one noisy device per cell). Empirical/model sd
  ratios are 0.967 to 1.006, inside the chi-square 99.9 % interval
  (Bonferroni over 6 rows); means are inside their z-interval [computed:
  test_programming_noise_statistics_match_model]. Programming noise is drawn
  once per programming, not per call [computed:
  test_programming_noise_is_drawn_once_per_programming].
- Read noise (σ_read = 0.01, N = 2000 calls): sd is σ_read·n·w·max|x|,
  inside the chi-square interval; lag-1 autocorrelation within 4/√N [computed:
  test_read_noise_statistics_match_model].
- Drift (6400 devices per age, ages 10 to 3000 s, with and without
  compensation): sample mean and variance of D match `device_moments`
  [computed: test_drift_moments_match_model_and_compensation]. The relative
  error grows with virtual age (medians strictly increasing over 200
  programmings), and compensation lowers it at every age ≥ 10 s (paired
  median-difference CI below 0) [computed:
  test_error_grows_with_age_and_compensation_reduces_it].
- Stuck devices (p = 0.01, 5120 devices): the identified fraction's CP95
  interval contains p, and the identified deviations stay within the
  deterministic term [computed: test_stuck_cell_rate_and_known_deviation_with_verify].

### 3.3 Determinism

The same configuration, seed and call sequence give bit-identical outputs and
bounds, through `simulate_*` and through `execute`; another seed gives other
outputs [computed: test_same_config_seed_and_calls_give_bit_identical_outputs,
test_execute_reproducible_and_cache_keyed_by_digest]. Draws come from
`SeedSequence([seed, stream, counter])` (stream 0: programming, 1: read noise).

### 3.4 Why `sigma_prog` ≤ 0.25

`device_tails` centres a device's tail at the *unclipped* mean m₁. The clip
moves the true mean up by at most h·m₁, and h·m₁ ≤ 1.3e-4·sd(D) for σ ≤ 0.25
(φ(4) = 1.3e-4, sd(D) ≥ σ·m₁). The skew factor's 0.1 % margin absorbs that
[reasoned]. Above 0.25 that argument fails, so the configuration refuses it.

**Drift spread limit** (review EMU-5). The configuration also refuses
rs_max = nu_std·ln(max_age_s/t₀) > 8 (`RS_MAX`). Before, `parse_config`
accepted nu_std ≤ 1 and max_age_s ≤ 1e12 (rs up to 27.6): at rs > 26.6
libm's exp raised OverflowError while deriving the descriptor, and at
rs = 24.9 sd(D) overflowed to inf and κ became NaN, then 1.001 through
max(1, NaN) (sound only because sd was inf) [measured: review repro]. Up to
rs = 8 every moment is finite (e^(2·64) = 3.9e55), and the quadrature agrees
with mpmath to 1e-6 and κ covers the single-device tail at the points checked
(rs 2, 4, 5, 8; σ 0 to 0.25) [computed:
tests/test_review_emulators.py::test_emu5_skew_factor_validated_up_to_rs_max].
rs = 8 means nu_std = 0.58 over 1e6 s, beyond any device modelled here
[reasoned]. The moment helpers also return +∞ (state nothing) instead of
raising when called beyond the limit.

## 4. What the descriptor states, and what it cannot

**matvec: family `unknown`, provenance `claimed` (friction F-A1, decided
2026-12-02).** The derived model below is published under
`advisory.derived_error_model` (relative part: `gaussian-noise` with
`sigma_rel`; full-scale part; why not the family), not as the descriptor's
family, because stating `gaussian-noise` would under-state the error for
rows with small s_i (next paragraph). A planner therefore cannot predict
from the descriptor that outputs carry `prob.abs` bounds (F-A11).
`sigma_rel` is an a-priori envelope over every age in [0, max_age_s] (`sigma_rel_envelope`):
the mean deviation |E D| plus κ·sd(D), each at its worst age.
- sd: Var D = f(L)·eˢ·(σ²eˢ + expm1(s)), with f = 1 under compensation and
  f ≤ 1 without; the rest grows with L [reasoned].
- mean: E[1 + D] lies in [e^(−ν̄L_max), (1 + h)·e^(s_max/2)] without
  compensation (the exponent is convex in L) and in [1, (1 + h)·e^(s_max/2)]
  with it [reasoned].
- κ: the maximum over levels 1..8 (a consumer may apply C9b at any k) and
  over a grid of ages, plus 1e-4 for the grid spacing (κ is not monotone in
  rs; its dips are about 1e-5 relative [computed]).
- **Defaults: sigma_rel = 0.1214** (mean 0.0034, sd 0.0847, κ 1.394)
  [computed: test_shipped_descriptor_is_the_derived_default]. Drift spread
  dominates: with ν_s = 0 it is 0.02 = σ_prog; without compensation it is
  0.454.
- `sigma_rel` changes with σ_prog, ν_s, max_age_s and compensation, and
  two seeds give byte-identical descriptors with no seed, RNG name or seed
  value in them [computed:
  test_descriptor_derived_from_noise_parameters_and_never_states_the_seed].
- `advisory.datasheet` lists every device parameter (safe-to-ignore).

**What `gaussian-noise` cannot express** (friction F-A1 to F-A3; the
reason the family is `unknown`):
- *Full-scale-relative terms* (read noise, DAC, ADC, stuck devices) scale
  with max|A|·max|x|·n, not with s_i = (|A||x|)_i. A row with small s_i
  (sparse x, a small row of A) can have errors far above
  sigma_rel·s_i. `sigma_abs` is absolute and the full scale is
  data-dependent, so no stated value is true for every input. **So the
  relative model alone under-states the error for such rows**, which is
  why it stays advisory. The per-call bound attached to each output does
  include these terms (Rule 5.1 caps it at `claimed`).
- *Relative bias*: the family's `bias` is absolute. The relative mean
  deviation is folded into `sigma_rel`, and bias is stated as 0. Every
  probability statement a consumer derives with C9a/C9b at k ≥ 1 stays
  sound, also after R-MOMENTS under `corr = any`, because
  k·(|m| + κ·sd) ≥ |m| + k·κ·sd. **The stated mean bound itself (0) is
  false** whenever drift or the clip moves the mean. It also stops being
  conservative under an independence licence (Rule 6.4), where variances add
  but a common mean does not shrink. F-A2.
- *Non-Gaussian tails*: the family asserts Gaussian errors; κ inflates sd so
  that C9b's E_k holds per device, but the "Gaussian" label stays an
  assumption (F-A3).
- *State*: the error depends on the time since programming. The descriptor
  states the envelope over the whole life (eca.engine E-O4).

**solve: `unknown`.** A forward error cannot be stated a priori (it
depends on the condition number), and draft.1 has no backward-sense
error-model family. The backward error *is* statable: x̂ exactly solves
(A + ΔA)x̂ = b + Δb with ΔA from programming noise, drift and stuck devices
(roughly σ_prog·‖A‖ per programming) and Δb from the DAC, the read noise and
the ADC (through A·δx). eca.xf §6.4 can carry a per-call backward bound on a
`linalg.solve` output (kind `abs` or `prob.abs`, granularity tensor, two
magnitudes), but nothing in the descriptor could declare its family, so the
output is `unknown` here (F-A4). The first hybrid's refinement and the
coordinator's residual verifier establish accuracy instead.

How the solve error behaves [computed: test_solve_error_grows_like_kappa_times_sigma_prog]:
programming noise only, σ = 1e-6, 48-bit converters, n = 24,
κ ∈ {10, 100, 1e3, 1e4}, 20 programmings each. Median relative errors are
2.07e-6, 9.30e-6, 6.71e-5 and 5.61e-4. The **log-log slope is 0.816**,
against 0.849 for the first-order prediction σ·(Σ_i ‖A⁻¹e_i‖² Σ_j A_ij² x_j²)^½/‖x‖
on the same systems. The error divided by κσ is 0.21, 0.093, 0.067 and 0.056.
So the error grows like κ^0.8·σ here, not like κ·σ: the prediction
averages over singular directions, and only the worst case is κσ [reasoned].
At the **defaults** (n = 128, κ₂ = 100, 11 systems) the median relative
error is 3.5 (95 % CI [2.2, 4.8]). Stuck devices dominate: about 33 stuck
devices at p_stuck = 1e-3, each up to g_max. With p_stuck = 0 the median is
0.25 [0.20, 0.28], and with σ_prog = 0.005 it is 0.093 [0.076, 0.11]
[measured: one run, seeds 900..910, scratch script, not committed]. The
first hybrid's sweep sets p_stuck = 0.

## 5. Replay and selection

`replay: "log-required"` for both ops: physical noise cannot be replayed, so
the descriptor says what a device would say. The emulator *is* internally
seeded and replays bit for bit from its configuration (section 3.3), but the
seed is vehicle configuration and never crosses the waist. The coordinator
logs the outputs of this engine's steps that are ancestors of a committed
value (DESIGN §9).

**Retries on one programming are not fresh candidates.** The per-call
bound's probability is over the programming draw and the read noise. Two
calls on the same programming share the programming draw: only the read noise
is fresh. A procedure that retries an analog matvec on the same programming
until a check passes therefore violates R-SELECT item 2 (eca.spec.uncertainty
§8: each candidate needs fresh randomness). The descriptor cannot say this
(F-A7). A fresh candidate needs a reprogramming: a new matrix, an age beyond
`max_age_s` on the virtual clock, or a clock reset. No call parameter forces
one (open issue).

## 6. Cost model, energy PROXY

All cost models are `kind: "upper"`, `provenance: "claimed"`. **Programming
is charged on every call** because a draft.1 cost model cannot depend on
state (cached programming; eca.engine E-O1, F-A5). For a cached matrix the
energy bound therefore exceeds the actual proxy by a factor of about 5·10⁴
[computed from the constants].

**Time (wall time of this Python emulator; prototype limit).**
- matvec: 1.5e8 + 2500·m·n + 2e4·n + 2e3·m ns.
- solve: 1e7 + 6·n³ + 2500·n² + 2e4·n ns.

Calibration [measured: 2026-12-02, Intel Xeon @ 2.30 GHz, 4 vCPU,
OPENBLAS_NUM_THREADS=1, max over 3 engines × (1 first call + 3 or 4 calls at
new virtual times), ν_s = 0.03]:

| case | max observed | model | ratio |
|---|---|---|---|
| matvec 1×1 … 64×64, a call at a new virtual age | 14 … 35 ms | 10 … 22 ms with the old constant 1e7 | **< 1: the old model was violated** |
| matvec 128×128 / 256×256 / 512×512 | 18 / 29 / 108 ms | 53.8 / 179.5 / 676.6 ms (old constant) | 3.0 / 6.2 / 6.3 |
| solve n = 1 … 512 | 0.6 … 199 ms | 10 … 1481 ms | ≥ 7.4 |

A matvec at a new virtual age computes the skew factor for a new rs, a
quadrature plus bisection. That takes 3 to 44 ms over σ ∈ [0, 0.25],
rs ∈ [1e-4, 3] and k ∈ {1, 4, 8} [measured, same host], and the old constant
of 10 ms did not cover it. The constant is now 1.5e8 ns, about 3× the worst
skew time plus overhead. This is a vehicle cost: a device would read κ from a
calibration table.

**Solve time** for one call with default noise [measured: test_solve_time_report,
`-m slow`, 2026-12-02, same host; medians with 95 % order-statistic CIs]:

| n | first call (programming) | same virtual time (cache hit) | new virtual time (cache miss) | through `execute` (hit) | before the cache (repeat call) |
|---|---|---|---|---|---|
| 128 | 5.69 ms [5.38, 7.04] (11) | 0.50 ms [0.48, 0.51] (31) | 3.20 ms [3.19, 3.21] (31) | 0.64 ms [0.63, 0.66] (31) | 3.08 ms [3.06, 3.09] (31) |
| 256 | 22.3 ms [22.0, 22.7] (11) | 1.14 ms [1.12, 1.16] (31) | 14.5 ms [14.4, 14.6] (31) | 1.67 ms [1.63, 1.68] (31) | 17.3 ms [17.1, 18.6] (31) |

The first hybrid calls `simulate_solve` at device time 0 on one key, so its
repeated solves are cache hits: 6× (n = 128) and 15× (n = 256) faster than
before. The descriptor's time model (66 and 280 ms) bounds all of them.

**Energy PROXY** (`eca/energy.py`, constants [unverified]), per call:
- array: m·n·ANALOG_MAC (1e-14 J per cell read);
- DAC: n·dac_bits·DAC_PER_BIT (1e-15 J per bit);
- ADC: m·ADC_FOM·2^adc_bits (5e-15 J per step);
- on a programming call, also m·n·PROGRAM_CELL_J (1e-9 J per cell: a few
  program-and-verify pulses on two devices [unverified]; local to this engine,
  since `eca/energy.py` has no programming constant), and with
  `program_verify` the 2·m·n read-back ADC conversions.

The solve is charged as one array read with n DAC and n ADC conversions. Op-amp
power during settling is not in the proxy [reasoned limit]. One programming
of a 128×128 array (16 µJ) costs as much as about 5·10⁴ cached matvecs
(3.3e-10 J each) [computed from the constants]. `usage.conversions` counts
DAC + ADC conversions (n + m, plus 2·m·n verify reads when programming).

**Memory** (256 B per cell for matvec, 320 B per cell for the solve, plus
small terms) is a generous claim for the emulator's state: about 76 B per
cell of device state, temporaries, and for the solve the cached
factorization (about 12 B per cell). It is [reasoned], not calibrated.

## 7. Tests

`tests/test_analog.py`: 37 tests by default (about 45 s), and 2 slow ones
(`-m slow`, about 45 s: the 20000-call coverage run and the solve timing
report). All statistical tests use fixed seeds, Clopper-Pearson or
order-statistic intervals from `eca.mlog`, and sample sizes argued in their
docstrings. Every important test's docstring names the bug it catches.
Several were checked by mutation in this pass: dropping the clip term,
keying the settle cache without time, and losing the device time at the
boundary each make the corresponding test fail.

## 8. Changes in the review-fix pass (2026-12-02, findings EMU-1, EMU-2, EMU-5)

1. EMU-1 (critical): the de-scaling y = ((c·ADC(I))·w)·max|x| could
   underflow in (c·ADC(I))·w and max|x| then amplified the error past the
   bound (50/50 calls with max|A| = 2^-1074, max|x| = 1e300), or overflow
   before the small factor (y = inf under a finite bound). Now
   ldexp(((c·ADC(I))·m_w)·m_x, e_w + e_x), bit-identical to the old order
   without under/overflow; the host term's η part is re-derived as
   (6n + 16)·η·(K + V + 1); a non-finite output gets ε = +∞.
2. EMU-2: with `program_verify` off the bound now covers the unidentified
   stuck devices (binomial tail in δ, worst case of the remaining count in
   ε), and `advisory.derived_error_model.stuck_devices` states the
   treatment. The test that pinned the old behaviour ("the bound breaks, as
   it should") was rewritten: the old assertion encoded a false wire claim.
3. EMU-5: `parse_config` refuses nu_std·ln(max_age_s/t₀) > 8; the moment
   helpers return +∞ instead of raising or producing NaN.

## 9. Changes in the earlier pass (2026-12-02)

1. The default test run included the 45 s slow coverage test (no skip guard).
   Now it runs only with `-m slow`.
2. The matvec time model was violated for small matrices at a new virtual
   age: constant raised to 1.5e8 ns, and bisection shortened from 40 to 24
   steps. The bracket stays verified, so κ can only grow, by ≤ 2e-7 relative.
   A widening that never finds a verified bracket now gives κ = ∞ instead of
   an unverified value.
3. The mean bound ignored the clip at zero conductance, and the
   configuration allowed σ_prog up to 1. Both are fixed: the clip excess is
   in `device_moments` and `sigma_rel_envelope`, and σ_prog ≤ 0.25.
4. `descriptor.json` was a template with `sigma_rel: 0`, a statement of a
   noiseless engine to anyone reading the file. It is now generated from
   `describe` with the default configuration (`gen_descriptors.py`), and a
   test pins it.
5. The solve recomputed the settled-state factorization on every call. It is
   now cached per (programming, virtual time), with bit-identical outputs.
6. A caller-supplied key reused for a matrix of another shape would have read
   the wrong devices. It is now refused. A non-finite ADC input now
   saturates at the rail of its sign (it used to go to +rail always).
   `out_range` is validated in `execute`; the solve checks squareness.
7. A dead `NotImplementedError` fallback around `propagate` was removed.
   Non-exact inputs are now tested to give R-MATVEC + R-PROB bounds.
8. The skew example in the docstring said 6.2 sd; the correct value is
   5.5 sd.
9. The solve's `out_range` parameter was not advertised, so the coordinator's
   refine strategy (which reads `advisory.params`) could never widen a
   clipping analog correction. It is now advertised, and the descriptor also
   states in `advisory.per_call_randomness` that the programming draw is
   shared between calls.
10. New tests: boundary round trip (wire and inproc), refusals, the shipped
    descriptor, the clip term, coverage without compensation, the settle
    cache, the friction note's worked example, and the timing report.
