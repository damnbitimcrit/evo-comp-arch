# Contract friction: analog in-memory-computing engine (analog)

Component: `eca/emulators/analog/` and `tests/test_analog.py` (ref-impl
build phase, finished 2026-12-02 after the pause). Contracts as vendored
from ws/formal 636a286:
- eca.engine 1.0.0-draft.1;
- eca.xf 1.0.0-draft.2;
- eca.spec.uncertainty 1.0.0-draft.3;
- the v0-prototype invocation envelope (`eca/engines/api.py`).

Each item gives the contract and section, the issue, the consequence here,
and a proposed change. Where a spec could not express what the engine needs,
the engine uses the most conservative reading the spec can express, except
where the build brief fixed the choice (F-A1, noted). Nothing private goes
on the wire or into a descriptor's must-understand part: the datasheet
parameters sit in `advisory`.

Tags as in the README: [source], [computed] (named test), [measured],
[reasoned], [unverified].

## F-A1. `gaussian-noise` cannot state full-scale-relative errors (eca.engine 5)

- **Issue.** The family states sd(λᵢ) ≤ sigma_abs + sigma_rel·sᵢ, with
  sᵢ = (|Â||x̂|)ᵢ for matvec. An analog array's read noise, DAC and ADC
  quantization and stuck devices scale with the **full scale**: max|A|,
  max|x| and n (read-noise sd = σ_read·n·max|A|·max|x|). sᵢ can be ≪ the
  full scale (sparse x, a small row of A, or sᵢ = 0 for a zero row while the
  read noise is not 0). sigma_abs is absolute, and the full scale depends on
  the data, so **no value of the family's parameters is true for every
  input**.
- **Consequence.**
  - The descriptor states `gaussian-noise` with sigma_rel from programming
    noise and drift only, and sigma_abs = 0, as the build brief fixed. For
    rows where full-scale terms dominate, **that claim is false**. The
    strictly most conservative expressible reading would be
    `family: "unknown"`. Rule 5.1 caps the claim at `claimed`, and the
    coordinator's delta prediction already treats `gaussian-noise` as
    unpredictable (`protocol.py`: taken as 1), so nothing relies on it as
    more than a prior. Still, it is a known under-statement and should not
    become `measured` without F-A1 being solved.
  - The bound each output carries (`prob.abs`, per call) includes every
    full-scale term, so per-value accuracy is stated correctly.
- **Proposal.** Add a full-scale term to the family:
  `sigma_fs` with sd(λᵢ) ≤ sigma_abs + sigma_rel·sᵢ + sigma_fs·fᵢ, where
  fᵢ = n·max|Â|·max|x̂| for matvec (the registry defines fᵢ per op, like sᵢ).
  Deterministic full-scale terms (DAC, ADC) would go in a matching
  `bounded` term, `fs` (|λᵢ| ≤ abs + rel·|ŷᵢ| + fs·fᵢ), or in a new
  `analog` family that combines both.

## F-A2. `bias` is absolute; analog mean errors are relative (eca.engine 5; uncertainty 3, dist.moments)

- **Issue.** Drift without compensation moves each device's mean by
  −(1 − t^(−ν̄)): −0.34 at 3600 s for ν̄ = 0.05 [computed:
  sigma_rel_envelope]. Drift spread (e^(s/2) − 1) and the clip at zero
  conductance (σφ(1/σ)) add small positive means. The error's mean is
  therefore relative to sᵢ, and the family's `bias` cannot state it.
- **Consequence.** The relative mean is folded into sigma_rel, and bias is
  stated as 0.
  - Every probability a consumer derives through C9a/C9b with k ≥ 1 stays
    sound: k·(|m| + κ·sd)·sᵢ ≥ |m|·sᵢ + k·κ·sd·sᵢ. That also holds after
    R-MOMENTS under `corr = any` (Minkowski) [reasoned].
  - **But the stated mean bound (0) is false.** A consumer that uses μ
    directly, for example to correct a bias, is misled.
  - Under an independence licence (Rule 6.4) the folding is no longer
    conservative. Averaging N outputs shrinks the root-sum-square of the
    sigmas by √N, but a common mean does not shrink [reasoned].
- **Proposal.** Add `bias_rel` (|E λᵢ| ≤ bias + bias_rel·sᵢ), and later
  `bias_fs` as in F-A1.

## F-A3. `family = gaussian` vs lognormal drift tails (uncertainty 3, C9b)

- **Issue.** `gaussian-noise` maps to `dist.moments` with family
  `gaussian`, so a consumer may apply C9b at any k ∈ 1..8 with E_k. The
  device deviation is D + 1 = g·max(0, 1 + σξ)·e^(ν_s z L): a Gaussian times
  a lognormal factor. Its tails are skewed and heavier than Gaussian.
  - Worked example, ν_s = 0.01, L = ln 3000, σ = 0: a drift coefficient
    4.6 sd below its mean moves D by +5.5·sd(D), and one 4.6 sd above it
    by −3.9·sd(D). A Gaussian would give ±4.6 [computed:
    test_drift_tail_example_in_friction_note].
  - The engine therefore inflates sd by a skew factor κ: the exact
    two-sided E_j-quantile over j·sd, maximized over the levels, computed by
    quadrature and checked against mpmath (see the README).
  - κ = 1.371 for that example and 1.394 at the defaults' maximum age
    [computed: same test].
  - κ grows fast with the drift spread rs = ν_s·L: 4.0 at rs = 0.3, 162 at
    rs = 1, 3.2·10⁵ at rs = 3 (σ = 0.1) [measured: one run of the skew-factor
    timing scan, 2026-12-02]. Beyond rs ≈ 0.3 the "Gaussian" label is
    meaningless; the sd it states has to be inflated by orders of magnitude
    to keep C9b's tail probabilities.
- **Consequence.**
  - The descriptor's sigma_rel is κ-inflated over levels 1..8 and over a
    grid of ages.
  - Per device, the per-call bound's C9b-style statement holds at every level
    [computed: test_skew_factor_covers_single_device_tail].
  - That a sum over many devices stays inside the κ-inflated Gaussian
    statement is a modelling assumption. Coverage tests check it; nothing
    proves it. The derivation is at most `modelled`, which C9b already
    implies.
- **Proposal.** Let `dist.moments` (and the error-model family) state
  certified **tail levels** instead of a family label: a table q_k with
  P[|e − E e| > q_k] ≤ E_k for k = 1..8, which C9b would read directly. A
  Gaussian family is then the special case q_k = k·σ. Alternatively, a
  sub-Gaussian or sub-exponential family with a stated variance proxy.

## F-A4. No backward-sense error-model family (eca.engine 5; uncertainty 3 "Backward sense", 6.3; eca.xf 6.4)

- **Issue.** An analog solver's natural statement is backward: x̂ exactly
  solves (A + ΔA)x̂ = b + Δb.
  - ΔA comes from programming noise, drift and stuck devices, roughly
    σ_prog·‖A‖ per programming, as a k-sigma statement.
  - Δb comes from the DAC, plus A·δx for the read noise, the ADC
    quantization and the loop-gain error in the settled state.
  - eca.xf §6.4 can carry such a bound on a `linalg.solve` output: kind
    `abs` or `prob.abs`, sense backward, granularity tensor, magnitudes
    (ε_A, ε_b) [source].
  - eca.engine §5 has no family to declare it a priori. Every family states a
    forward local error λ. A forward error cannot be stated a priori either,
    because it depends on κ(A).
- **Consequence.** The solve declares `family: "unknown"` and outputs
  `unknown`, as the build brief fixed. The coordinator learns nothing from
  the engine about the solve's quality and relies on residual verification.
  `test_solve_error_grows_like_kappa_times_sigma_prog` measures the forward
  behaviour: log-log slope 0.816 over κ = 10..1e4, first-order prediction
  0.849 [computed].
- **Proposal.**
  - A backward-sense family, for example `gaussian-noise-backward` with
    `{sigma_A_rel, sigma_b_fs, norm}` and best derivation `modelled`, from
    which the engine attaches a per-call `prob.abs` backward bound.
  - Theorem 6.1 with a condition bound then gives forward bounds when a
    verifier supplies κ.
  - Until then, an engine could attach the per-call backward bound even
    under family `unknown`: it would be capped at `claimed`.

## F-A5. Cost models cannot depend on state (eca.engine 6; E-O1)

- **Issue.** Programming happens only for a new matrix, at age >
  max_age_s, or on a clock reset. Its energy, 1e-9 J per cell [unverified
  proxy constant], dominates a read (≈ 2e-14 J per cell). A draft.1 cost
  model is a polynomial in the size variables only.
- **Consequence.** Programming is charged on every call, so the energy
  upper bound exceeds a cached call's proxy by about 5·10⁴ at 128×128
  [computed from the constants]. Reserves sized from it are very loose. The
  time model has the same shape, with a smaller effect.
- **Proposal.** Cost terms conditioned on a state the coordinator can see:
  `{"when": "programming", ...}`. The coordinator knows which matrices it
  has sent, so it can predict whether a call reprograms if the descriptor
  states the policy (`max_age_s`, the cache size).

## F-A6. Time-varying error models (eca.engine 5; E-O4)

- **Issue.** The error grows with the time since programming (drift). The
  descriptor must hold for every call, so it states the envelope over
  [0, max_age_s]: sigma_rel = 0.121 at the defaults, against 0.02 just after
  programming [computed]. The reprogramming policy, which bounds the age,
  can only go in `advisory`, so a must-understand reader cannot rely on it.
- **Consequence.** The descriptor is loose for young programmings, and its
  validity depends on a safe-to-ignore field.
- **Proposal.** Must-understand error-model params for state-dependent
  models: `max_age_s` and the parameters as functions of age (here
  τ^(−ν) moments), or per-age-band entries, as E-O4 suggests.

## F-A7. Calls that share a programming are not fresh candidates (uncertainty 8, R-SELECT item 2; Rule 6.4 noise-source sets)

- **Issue.** The per-call bound's probability ranges over the programming
  draw and the call's read noise. Calls on one programming share the
  programming draw, so a retry on the same programming is not conditionally
  fresh. R-SELECT item 2 requires fresh randomness per adaptively chosen
  candidate. Nothing in the descriptor or in PROV says which calls share a
  draw. Rule 6.4's noise-source sets would name it (a "programming epoch"),
  but they are taken from provenance that the engine does not author, and
  this implementation has no `src` field yet.
- **Consequence.** A coordinator that retries an analog matvec until a check
  passes, without reprogramming, under-accounts δ. The engine cannot prevent
  it. The README warns. There is no call parameter to force reprogramming
  (open issue; adding one is an invocation-envelope change, E-O2).
- **Proposal.**
  - An engine-reported noise-source identifier (programming or calibration
    epoch) that the coordinator copies into the output's noise-source set.
  - An invocation parameter, or descriptor-declared operation, that
    requests a fresh draw (reprogram).
  - A descriptor statement that names which randomness is per call and which
    is per state.

## F-A8. Solve preconditions the registry cannot express (eca.engine 3, 4)

- **Issue.** I recall that a closed-loop crossbar solver settles only if the
  conductance matrix satisfies an eigenvalue condition (all eigenvalues with
  positive real part, in the sign convention of the feedback) [unverified:
  recalled, not re-read]. The registry's preconditions for `linalg.solve` are
  `square`, `nonsingular` and `spd`. `spd` is sufficient but much stronger,
  and declaring it would refuse most general matrices.
- **Consequence.** The engine declares `square` and `nonsingular`, and the
  emulator settles for every nonsingular matrix. This is a prototype limit
  that the README states. If the recalled condition holds, a physical engine
  of this kind would not settle on many matrices that the first hybrid
  generates (random orthogonal factors). Results from the emulated solver
  on such matrices would then overstate what a device can do.
- **Proposal.** First check Sun et al. 2019 and its follow-ups for the exact
  stability condition (a Prior-art task). Then add a registry precondition,
  for example `positive-stable` (all eigenvalues with positive real part),
  or let an engine name a precondition with a checkable definition.

## F-A9. Requests to other files (not contract friction)

- `eca/energy.py`: no constant for device programming or program-and-verify
  energy. The engine uses a local `PROGRAM_CELL_J = 1e-9` J per cell
  [unverified] until the energy table has one. Prior-art should check it with
  the other constants.
- `eca/mlog.py`: `median_ci` raises `OverflowError` for n above ~1030
  samples (`math.comb(n, i) * 0.5**i` converted to float). Found while
  computing a tightness statistic over 12800 elements; worked around by a
  per-call statistic. Proposal: compute the binomial CDF in log space or
  with `fractions`.
- Coordinator or replay owner: the engine's virtual clock assumption is that
  `ExecContext.device_time_ns` is monotone within a run. A clock that goes
  backwards reprograms the array (`clock-reset`), which costs energy and
  changes the noise draw. Worth stating in the coordinator's virtual-clock
  rules.

## F-A10. The wall-time cost model is a vehicle cost (eca.engine 6)

- **Issue.** A matvec at a new virtual age computes the skew factor κ for a
  new rs by quadrature and bisection: 3 to 44 ms over the parameter grid
  [measured: 2026-12-02, Xeon @ 2.30 GHz, OPENBLAS_NUM_THREADS=1]. The time
  model's constant of 10 ms did not cover it, so small matvecs broke their
  own `upper` model. The constant is now 1.5e8 ns.
- **Consequence.** Small analog matvecs look 150 ms expensive to the
  planner. That is a property of this Python vehicle (the bound is
  recomputed per call), not of analog computing or of the method. A device
  would read κ from a calibration table indexed by age, at negligible cost.
  It must not enter a limits register (owner rule: vehicle costs are not
  limits).
- **Proposal.** None for the contract. For the vehicle: tabulate κ per
  engine instance over an age grid, with a proved or checked envelope
  between grid points, if the per-call cost matters for an experiment.

## F-A11. A planner cannot predict probabilistic outputs from family 'unknown' (eca.engine 5; coordinator C-SELECT, exhaustion guard)

Since F-A1 the analog matvec and solve declare `error_model.family =
"unknown"`, yet every output carries a `prob.abs` bound (its per-call model,
capped at `claimed` by Rule 5.1). The coordinator's exhaustion guard predicts
from the family whether a step's candidate will be probabilistic and how
much delta it adds; for 'unknown' it predicts neither. Observed
[measured, tests/test_coordinator_e2e.py::test_log_required_engine_in_the_decision_path_makes_determinism_replayable]:
the candidate is recorded as a delta-prediction violation and D is raised
after the fact, so D may exceed A. Soundness holds (the commit guard keeps
delta_commit <= A; a probabilistic record cannot commit once D + its delta
exceeds A) [reasoned]; liveness and planning do not (the guard that should
have refused the step did not run).

Proposal (eca.engine): an optional per-operation `output_bounds` list naming
the bound kinds an output may carry (e.g. `["prob.abs"]`) with an optional
per-call delta ceiling, usable with any family including 'unknown'. The
coordinator would predict from it; an engine that emits a kind it did not
list is a descriptor violation. Until then the reference coordinator predicts
'unknown' as deterministic and records each violation (chosen over
predicting delta = 1, which would make every honest 'unknown' engine
unusable whenever A < 1).

## F-A12. A fault rate in the datasheet has no place in the error model (eca.engine 5; uncertainty 4 "modelled"). Review-fix pass, finding EMU-2

With `program_verify` off, the matvec bound used to leave out the stuck
devices that the engine's own `p_stuck` draws, while still claiming
delta = m E_k (36/60 violations at the defaults, CP95 [0.465, 0.724],
against delta = 2.0e-3 [measured: review probe]). The fix puts them in the
per-call bound: delta gains m C(N, t) p_stuck^t (binomial tail, union over
t-subsets) and eps the worst case of t - 1 stuck devices, N = 2 nnz(x_q)
[reasoned; computed: tests/test_review_emulators.py::test_emu2_*]. Two
contract gaps remain:
- draft.1's families cannot state a per-device fault rate, nor that delta
  depends on the input (nnz(x_q), so a sparse x gets a smaller delta). The
  family stays `unknown` and the treatment is in
  `advisory.derived_error_model.stuck_devices` only, so a planner cannot
  predict delta (F-A11 again).
- There is no declared "fault-injection" mode. An experiment that wants an
  analog matvec whose bound is broken by unmodelled faults now has none
  (the hybrid's fault scenario B uses the solve, whose bound is `unknown`,
  so it is unaffected). Proposal: if such a mode is wanted, it is a vehicle
  configuration that must also mark the descriptor (`advisory`, and the
  bound's derivation `claimed` at most), never a silent default.

## F-A13. Implementation note, not contract friction: de-scaling order (review EMU-1)

The host-rounding term was derived for the normalized chain and the final
products, but y = ((c ADC(I)) w) max|x| let an underflow of (c ADC(I)) w be
amplified by max|x| alone (no term had eta * max|x|), and let the product
overflow before the small factor. Applying the power-of-two scale last
(ldexp of the mantissa product) removes both and keeps every pre-fix result
bit-identical. Lesson for any engine that de-scales: bound underflow by the
factor applied after it, or scale by a power of two last. No contract change
is needed.
