# Matrix-reuse amortization (energy PROXY, [unverified] constants)

Question: the analog engine pays a one-time programming cost (n^2 cells);
LU-based refinement pays a one-time factorization (O(n^3) in its format).
With k right-hand sides for the same matrix, setup is paid once and the
per-right-hand-side work k times. For which k, if any, does analog-ir use
less PROXY energy than a digital variant?

Split of each run's PROXY energy [reasoned, from the counters kernel.py
records]:
- analog-ir: setup = analog_programs * n^2 * energy.ANALOG_PROGRAM_CELL;
  per-RHS = total - setup;
- ir / gmres-ir in format f: setup = LU in f (lowfloat.solve_counts minus the
  cached solve) + n^2 conversions (one f16 add-equivalent each, as kernel.py
  counts them); per-RHS = total - setup;
- fp64: setup = LU in f64; per-RHS = total - setup.

Assumptions (stated, not measured): every further right-hand side costs what
the first one's refinement cost (same iteration count); the analog array is
not reprogrammed between right-hand sides (drift over the reuse window is
ignored); the PROXY constants are [unverified]. Results are findings under
this proxy and these tested configurations only (D-ref-impl-02), not limits
of analog computing.


| kappa | sigma_prog | vs | paired | analog setup J | analog per-RHS J | digital setup J | digital per-RHS J | break-even k (per problem) |
|---|---|---|---|---|---|---|---|---|
| 1e+01 | 0.0 | ir/f16 | 7/7 | 1.64e-05 | 7.91e-06 | 1.05e-06 | 2.29e-06 | never, never, never, never, never, never, never |
| 1e+01 | 0.0 | gmres-ir/f16 | 7/7 | 1.64e-05 | 7.91e-06 | 1.05e-06 | 8.95e-06 | 15, 23, 23, 15, 15, 47, 15 |
| 1e+01 | 0.0 | ir/f32 | 7/7 | 1.64e-05 | 7.91e-06 | 3.21e-06 | 8.65e-07 | never, never, never, never, never, never, never |
| 1e+01 | 0.0 | gmres-ir/f32 | 7/7 | 1.64e-05 | 7.91e-06 | 3.21e-06 | 2.58e-06 | never, never, never, never, never, never, never |
| 1e+01 | 0.0 | fp64/f64 | 7/7 | 1.64e-05 | 7.91e-06 | 1.52e-05 | 3.73e-07 | never, never, never, never, never, never, never |
| 1e+01 | 0.005 | ir/f16 | 7/7 | 1.64e-05 | 7.91e-06 | 1.05e-06 | 2.29e-06 | never, never, never, never, never, never, never |
| 1e+01 | 0.005 | gmres-ir/f16 | 7/7 | 1.64e-05 | 7.91e-06 | 1.05e-06 | 8.95e-06 | 11, 11, 15, 15, 23, 47, 15 |
| 1e+01 | 0.005 | ir/f32 | 7/7 | 1.64e-05 | 7.91e-06 | 3.21e-06 | 8.65e-07 | never, never, never, never, never, never, never |
| 1e+01 | 0.005 | gmres-ir/f32 | 7/7 | 1.64e-05 | 7.91e-06 | 3.21e-06 | 2.58e-06 | never, never, never, never, never, never, never |
| 1e+01 | 0.005 | fp64/f64 | 7/7 | 1.64e-05 | 7.91e-06 | 1.52e-05 | 3.73e-07 | never, never, never, never, never, never, never |
| 1e+01 | 0.02 | ir/f16 | 7/7 | 1.64e-05 | 7.91e-06 | 1.05e-06 | 2.29e-06 | never, never, never, never, never, never, never |
| 1e+01 | 0.02 | gmres-ir/f16 | 7/7 | 1.64e-05 | 7.91e-06 | 1.05e-06 | 8.95e-06 | 11, 15, 11, 9, 23, 23, 23 |
| 1e+01 | 0.02 | ir/f32 | 7/7 | 1.64e-05 | 7.91e-06 | 3.21e-06 | 8.65e-07 | never, never, never, never, never, never, never |
| 1e+01 | 0.02 | gmres-ir/f32 | 7/7 | 1.64e-05 | 7.91e-06 | 3.21e-06 | 2.58e-06 | never, never, never, never, never, never, never |
| 1e+01 | 0.02 | fp64/f64 | 7/7 | 1.64e-05 | 7.91e-06 | 1.52e-05 | 3.73e-07 | never, never, never, never, never, never, never |
| 1e+01 | 0.05 | ir/f16 | 7/7 | 1.64e-05 | 7.91e-06 | 1.05e-06 | 2.29e-06 | never, never, never, never, never, never, never |
| 1e+01 | 0.05 | gmres-ir/f16 | 7/7 | 1.64e-05 | 7.91e-06 | 1.05e-06 | 8.95e-06 | 15, 23, 15, 11, 23, 47, 15 |
| 1e+01 | 0.05 | ir/f32 | 7/7 | 1.64e-05 | 7.91e-06 | 3.21e-06 | 8.65e-07 | never, never, never, never, never, never, never |
| 1e+01 | 0.05 | gmres-ir/f32 | 7/7 | 1.64e-05 | 7.91e-06 | 3.21e-06 | 2.58e-06 | never, never, never, never, never, never, never |
| 1e+01 | 0.05 | fp64/f64 | 7/7 | 1.64e-05 | 7.91e-06 | 1.52e-05 | 3.73e-07 | never, never, never, never, never, never, never |
| 1e+02 | 0.0 | ir/f16 | 7/7 | 1.64e-05 | 7.2e-06 | 1.05e-06 | 2.67e-06 | never, never, never, never, never, never, never |
| 1e+02 | 0.0 | gmres-ir/f16 | 7/7 | 1.64e-05 | 7.2e-06 | 1.05e-06 | 1.11e-05 | 5, 4, 4, 4, 7, 5, 4 |
| 1e+02 | 0.0 | ir/f32 | 7/7 | 1.64e-05 | 7.2e-06 | 3.21e-06 | 8.65e-07 | never, never, never, never, never, never, never |
| 1e+02 | 0.0 | gmres-ir/f32 | 7/7 | 1.64e-05 | 7.2e-06 | 3.21e-06 | 3.65e-06 | never, never, never, never, never, never, never |
| 1e+02 | 0.0 | fp64/f64 | 7/7 | 1.64e-05 | 7.2e-06 | 1.52e-05 | 3.73e-07 | never, never, never, never, never, never, never |
| 1e+02 | 0.005 | ir/f16 | 7/7 | 1.64e-05 | 7.2e-06 | 1.05e-06 | 2.67e-06 | never, never, never, never, never, never, never |
| 1e+02 | 0.005 | gmres-ir/f16 | 7/7 | 1.64e-05 | 7.2e-06 | 1.05e-06 | 1.11e-05 | 5, 4, 5, 4, 7, 4, 4 |
| 1e+02 | 0.005 | ir/f32 | 7/7 | 1.64e-05 | 7.2e-06 | 3.21e-06 | 8.65e-07 | never, never, never, never, never, never, never |
| 1e+02 | 0.005 | gmres-ir/f32 | 7/7 | 1.64e-05 | 7.2e-06 | 3.21e-06 | 3.65e-06 | never, never, never, never, never, never, never |
| 1e+02 | 0.005 | fp64/f64 | 7/7 | 1.64e-05 | 7.2e-06 | 1.52e-05 | 3.73e-07 | never, never, never, never, never, never, never |
| 1e+02 | 0.02 | ir/f16 | 7/7 | 1.64e-05 | 7.2e-06 | 1.05e-06 | 2.67e-06 | never, never, never, never, never, never, never |
| 1e+02 | 0.02 | gmres-ir/f16 | 7/7 | 1.64e-05 | 7.2e-06 | 1.05e-06 | 1.11e-05 | 5, 4, 6, 4, 7, 4, 4 |
| 1e+02 | 0.02 | ir/f32 | 7/7 | 1.64e-05 | 7.2e-06 | 3.21e-06 | 8.65e-07 | never, never, never, never, never, never, never |
| 1e+02 | 0.02 | gmres-ir/f32 | 7/7 | 1.64e-05 | 7.2e-06 | 3.21e-06 | 3.65e-06 | never, never, never, never, never, never, never |
| 1e+02 | 0.02 | fp64/f64 | 7/7 | 1.64e-05 | 7.2e-06 | 1.52e-05 | 3.73e-07 | never, never, never, never, never, never, never |
| 1e+03 | 0.0 | ir/f16 | 7/7 | 1.64e-05 | 7.2e-06 | 1.05e-06 | 4.2e-06 | never, never, never, never, never, never, never |
| 1e+03 | 0.0 | gmres-ir/f16 | 7/7 | 1.64e-05 | 7.2e-06 | 1.05e-06 | 1.65e-05 | 2, 2, 2, 2, 2, 2, 2 |
| 1e+03 | 0.0 | ir/f32 | 7/7 | 1.64e-05 | 7.2e-06 | 3.21e-06 | 1.3e-06 | never, never, never, never, never, never, never |
| 1e+03 | 0.0 | gmres-ir/f32 | 7/7 | 1.64e-05 | 7.2e-06 | 3.21e-06 | 3.65e-06 | never, never, never, never, never, never, never |
| 1e+03 | 0.0 | fp64/f64 | 7/7 | 1.64e-05 | 7.2e-06 | 1.52e-05 | 3.73e-07 | never, never, never, never, never, never, never |
| 1e+03 | 0.005 | ir/f16 | 4/7 | 1.64e-05 | 1.02e-05 | 1.05e-06 | 4.2e-06 | never, never, never, never |
| 1e+03 | 0.005 | gmres-ir/f16 | 4/7 | 1.64e-05 | 1.02e-05 | 1.05e-06 | 1.65e-05 | 2, 3, 2, 4 |
| 1e+03 | 0.005 | ir/f32 | 4/7 | 1.64e-05 | 1.02e-05 | 3.21e-06 | 1.3e-06 | never, never, never, never |
| 1e+03 | 0.005 | gmres-ir/f32 | 4/7 | 1.64e-05 | 1.02e-05 | 3.21e-06 | 3.65e-06 | never, never, never, never |
| 1e+03 | 0.005 | fp64/f64 | 4/7 | 1.64e-05 | 1.02e-05 | 1.52e-05 | 3.73e-07 | never, never, never, never |
| 1e+04 | 0.0 | gmres-ir/f16 | 7/7 | 1.64e-05 | 6.84e-06 | 1.05e-06 | 3.79e-05 | 1, 1, 1, 1, 1, 1, 1 |
| 1e+04 | 0.0 | ir/f32 | 7/7 | 1.64e-05 | 6.84e-06 | 3.21e-06 | 1.3e-06 | never, never, never, never, never, never, never |
| 1e+04 | 0.0 | gmres-ir/f32 | 7/7 | 1.64e-05 | 6.84e-06 | 3.21e-06 | 3.65e-06 | never, never, never, never, never, never, never |
| 1e+04 | 0.0 | fp64/f64 | 7/7 | 1.64e-05 | 6.84e-06 | 1.52e-05 | 3.73e-07 | never, never, never, never, never, never, never |
