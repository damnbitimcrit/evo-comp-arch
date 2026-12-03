# The first hybrid: an analog solver and digital mixed-precision refinement

The task brief asks for an emulated analog solver to seed a digital mixed-precision refinement of the same linear system, in the style of HPL-MxP, checked by its residual. The design has to answer audit B4. Doc open decision 13 names this experiment as the first hybrid.

Evidence tags: [source], [computed], [measured], [reasoned], [unverified]. Every number in the report is to come from a measurement-log record (`evidence/measurement-log/ref-impl.jsonl`, written by `log_results.py`) with its command. [unverified: as of the 2026-12-02 review that file had not been generated; no document may cite it before it is.]

## What B4 says, and how this design answers it

| B4 point | Answer in this design |
|---|---|
| A residual certifies **backward** error, but a requirement states accuracy as **forward** error, which needs a condition-number estimate | **Partly answered.** The commit check is the backward error, certified in BA64 by exp-framework's `residual-rigal-gaches`; every requirement in this experiment is backward-sense (`coordinated.requirement`). Forward error is only *measured*, offline, against a high-precision reference solution (mpmath, double-double), which is not available at run time. **Not tested [open]:** a forward-sense requirement, certified at run time through `residual-approx-inverse` (O(n³)) or modelled through a condition estimate (`residual-condition-estimate`, O(n²) given the factors), with the cost of each logged. No run reports κ̂·η or a forward bound, and no result file contains one (review H-F3) |
| The residual must be computed in higher precision than the solve | The residual is binary64. Every solve it checks is a low-precision LU solve (fp16, bf16, fp32) or an analog solve (about 8 effective bits) |
| Classical refinement from LU factors at unit roundoff `u_f` converges only for about κ·u_f < 1. An analog engine with 6–8 effective bits can drive it only up to κ ≈ 100; beyond that, the analog result must act as a preconditioner, or seed a digital low-precision factorization | **Two of the three roles are run** (table below): the analog solver as a seed (`seed-ir`, `seed-gmres-ir`) and as the correction solver of classical refinement (`analog-ir`), plus digital GMRES-IR for large κ. In `seed-gmres-ir` the analog result is only the initial iterate; its preconditioner is the digital low-precision LU. **Not tested [open]:** the analog solve as the preconditioner M⁻¹ inside GMRES, the role B4 names for κ beyond about 100. Each analog solve draws fresh read noise, so that preconditioner changes from one application to the next and needs a flexible method (FGMRES) [reasoned]. The sweep's conclusions about the analog engine beyond κ ≈ 10²–10⁴ therefore do not cover that role (review H-F3) |
| A seed can be worthless if the digital refinement does its own low-precision LU | The no-seed baseline runs on every problem, and seeded and unseeded runs are paired by problem. The reported effect of the seed is the paired difference in iterations and energy |
| Sweep κ and the analog noise level | κ = 10¹…10⁸ × conductance variation σ_prog ∈ {0, 0.5%, 2%, 5%}, stuck cells off (p_stuck = 0), every other analog parameter at the engine's defaults: 8-bit DAC and ADC, read noise σ_read = 5·10⁻⁴, program-verify on, drift ν = 0.05 ± 0.01 with compensation (inactive: every bare solve runs at device time 0), continuous conductances, and the solve's output ADC range **solve_out_range = 16**, widened 8× on clipping and never narrowed. The full datasheet of every σ is in the results' meta (`config.analog_datasheet`) from now on; for the committed results it is the plug-in's defaults at their commit (`evidence.py`) |

## Variants

| Variant | Initial solution x₀ | Correction dₖ (solves A d = rₖ) | Role of the analog engine |
|---|---|---|---|
| `fp64` | binary64 LU solve (LAPACK) | — | none: **baseline 2, pure FP64** |
| `ir` | LU solve in format f | LU solve in f | none: **baseline 1, no seed** |
| `gmres-ir` | LU solve in f | binary64 GMRES, preconditioned by the f-factors applied in binary64 (Carson–Higham GMRES-IR), **capped at 30 inner iterations per correction with relative tolerance 10⁻⁶** | none: no-seed baseline for large κ |
| `seed-ir` | **analog solve** | LU solve in f | seed |
| `seed-gmres-ir` | **analog solve** | as `gmres-ir` | seed |
| `analog-ir` | **analog solve** | **analog solve** (fresh read noise, the same programmed conductances) | the whole low-precision solver: no digital factorization at all |

Every refinement computes the residual rₖ = b − A xₖ and the update xₖ₊₁ = xₖ + dₖ in binary64.

- **Scaling.** A and rₖ are scaled by powers of two before being demoted to the low format, so the scaling itself adds no rounding.
- **Stopping.** A run stops at HPL-MxP's acceptance threshold, normwise backward error η ≤ 16·n·2⁻⁵³ [source: uncertainty spec §6.3, citing Dongarra and Luszczek]. It also stops on divergence (η not finite, tested first), on stagnation (η no better than 0.9 of its value three iterations earlier), or after 50 iterations. Until 2026-12-02 stagnation was tested first, so a run whose η reached +∞ was recorded as 'stagnated' (review H-F9: 1 run in the committed general sweep, 1 in the SPD sweep); `analyze.py` and `log_results.py` relabel such runs 'diverged' and say that the label was corrected in analysis.
- **GMRES cap.** `gmres_maxit = 30`, `gmres_rtol = 10⁻⁶` (kernel.METHOD_DEFAULTS; recorded in the sweep's meta). This is a cost choice for n = 128, not Carson–Higham GMRES-IR in general: the κ ≥ 10⁶ rows of `gmres-ir` and `seed-gmres-ir` in f16 are **findings under that cap**. The review reran 3 problems uncapped (maxit 128, rtol 10⁻¹⁰): at κ = 10⁶ and 10⁷ all 3 converged in 2 corrections with about 175 and 220 inner iterations, where all 3 stagnate at η ≈ 10⁻⁵ with the cap [measured, 3 problems, indicative only]. The literature range (κ up to about u_f⁻², RI-L01) is tested only by the follow-up's uncapped rows.
- **Analog output ranging.** The solve's output ADC range starts at the engine's `solve_out_range` (16 in this configuration). On clipping the solve is repeated with an 8× wider range (at most 8 attempts); it is **never narrowed** (kernel.RANGING_RULE). Every retry is charged as a full solve. At low noise the analog seed's error is therefore set by an over-ranged ADC and the converter resolution, not by the programming noise: the review measured seed forward error 0.216 at R = 16 against 0.0226 at R = 1 (σ = 0, κ = 10, no clipping) [measured, review probe]. Sweep findings about the seed hold for this ranging rule. bf16 was not seeded in the sweep.
- **Range fitting (follow-up only).** `kernel.run(..., range_fit=True)`, off by default so that the pre-registered sweep reproduces bit for bit: after a solve that does not clip, if the output peak is below a quarter of the range, the solve is repeated once at the next power of two above 1.1 × the peak; every attempt is a real solve counted in analog solves, DAC/ADC conversions and energy.

## Reported per run

- iterations to tolerance (outer, plus inner GMRES iterations), and the stop reason;
- time per phase (Python vehicle times: a prototype limit, never an engine property);
- energy **proxy** per event class, from `eca/energy.py` constants [unverified], with the event counts so the proxy can be recomputed;
- conversion cost: low-precision demotions, DAC and ADC conversions, and analog programming events;
- backward error η (binary64), and its certified bound when the run goes through the coordinator;
- forward error ‖x − x*‖∞ / ‖x*‖∞ against an mpmath reference of the binary64 system, stored as double-double;
- the κ estimate: Hager–Higham 1-norm from the low-precision factors, alongside κ₂ from an SVD and κ∞.

## Post-hoc follow-up (`followup.py`)

Chosen after the sweep's results and the review were seen, so it is **post hoc**: it is reported beside the sweep, labelled, and never merged into it. Same problems (n = 128, κ = 10¹…10⁸, problem seeds 0..6, `--family general|spd`). It runs analog-ir with range fitting at σ_prog ∈ {0, 0.005, 0.02, 0.05}; seed-ir in bf16, f16, f32 and seed-gmres-ir in bf16, f16, all with range fitting, at σ_prog ∈ {0, 0.02}; and gmres-ir and seed-gmres-ir in f16 and bf16 with `gmres_maxit = n`, `gmres_rtol = 10⁻¹⁰` (`+uncapped`). For pairing inside the file it also runs the unseeded baselines (fp64, ir, gmres-ir at the sweep's cap) and every fitted analog variant without fitting. The results JSON records the full configuration, `OPENBLAS_NUM_THREADS`, and the git commit, working-copy state and SHA-256 of `kernel.py` (an unkeyed digest: it detects an accidental difference from the committed code, not tampering). `analyze.py` reads it and adds a paired table for the effect of range fitting. Not run yet [unverified: only smoke-tested with `--limit`].

## Open (not tested by this experiment)

- The analog solve as a (flexible, FGMRES) preconditioner inside GMRES (B4's route for κ beyond about 100). Review H-F3.
- A forward-sense requirement certified at run time (`residual-approx-inverse`, or a condition-estimate check), with its cost logged. Review H-F3.
- An analog output range chosen otherwise than by the widen-only rule, in the pre-registered sweep (the follow-up tests one fitting rule).

## Two ways to run it

- **Bare** (`kernel.py`, `sweep.py`): the engines' own kernels called directly. This is the full sweep, and it is the bare-function baseline for the contract-overhead comparison.
- **Coordinated** (`coordinated.py`): the same algorithms as coordinator plans over the eca.xf boundaries, with exp-framework's verifier as the check. Its iterates must be bit-identical to the bare ones for the same seeds. In the run at `6a992a3`, all three tested parameter cases of `tests/test_hybrid_coordinated.py::test_coordinated_refinement_is_bit_identical_to_bare` (`analog-ir`, `ir/f16`, `ir/f32`) differed from the bare run ([M-publication-0001](../../../../evidence/measurement-log/publication.jsonl)). The timing difference measures end-to-end runtime for the two paths. Isolating contract-layer overhead requires matched engine calls, iteration counts, and verification work. With a cost model (`evidence.build`/`evidence.load` from a results JSON) the refine strategy orders its ladder by matching evidence: `evidence.MIX_IDS` maps an engine in its refinement role to the sweep's mix id, and the request states the workload family, κ with its norm (the evidence's κ range is the interval of the measured κ₂ of its problems), the vehicle, emulation and every datasheet parameter; anything unstated or different is "no evidence" (review H-F1, H-F2).

## Prototype limits

- **Time and energy proxy.** Times are Python and NumPy times. The energy constants are recalled, not sourced.
- **Low-precision arithmetic is emulated** by rounding binary64 results after each elementary operation. fp32 runs natively.
- **The analog emulator computes the settled state of the closed-loop solver in binary64.** Its noise model is the engine's (`eca/emulators/analog/README.md`). A physical crossbar's noise, drift and converter behaviour are not measured here.
- **Development workloads only:** dense matrices with geometrically spaced singular values. Not the Experimental framework's held-out set, which ref-impl never reads.
