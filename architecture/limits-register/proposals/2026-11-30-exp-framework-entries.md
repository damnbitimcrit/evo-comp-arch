# Limits-register proposals from exp-framework (2026-11-30)

- **Status:** proposals for formal (curator) and the owner.
- **Evidence classes:** as in the audit. Measurement-log ids are in `evidence/measurement-log/exp-framework.jsonl` on `ws/exp-framework`.

## X1. Deterministic bound arithmetic excludes reordered fast kernels

> **Withdrawn, 2026-11-30, pending the verification-economics investigation (owner's D-exp-framework-04).** Two problems:
> - The evidence below is a Python-vehicle measurement. The owner directed that it not be read as a limit.
> - The "rests on" column overlooks reproducible summation, which gives bit-identical results independent of blocking and parallel order (ReproBLAS, Demmel and Nguyen `[unverified]`). If that applies to BA64's directed-rounding sums, determinism and fast kernels are not in conflict.
>
> The entry is kept below for the record, and will be re-proposed only with evidence.

| | |
|---|---|
| **Category** | Engineering constraint (current) |
| **What it rules out** | Using optimized, reordering or fused linear-algebra kernels for checks whose verdicts must be identical bit for bit across implementations. Examples: BLAS GEMM with blocked summation and FMA; multithreaded reductions; hardware directed rounding |
| **What it rests on** | BA64's canonical evaluation order: every sum runs left to right, with no FMA and no reassociation (`eca.spec.uncertainty` Rule 7.1, item 3). It makes two conforming checkers agree bit for bit. Optimized kernels choose their own order |
| **What stays open** | (a) Compiled kernels that keep each sum's order but vectorize *across* independent sums, which Rule 7.1 allows. (b) Determinism of the *verdict* rather than of the bits, for example by comparing against the threshold with a guard band. (c) Error-free transformations (Ogita–Rump–Oishi) in a fixed order `[unverified]`. (d) A second profile that trades determinism for speed, declared in the descriptor |
| **Evidence** | `[measured]` The certified forward check (`residual-approx-inverse`, θ enclosure in canonical order) costs **1124×** the LAPACK solve at n = 512 (95% CI of the median paired ratio [1087, 1140], `M-exp-framework-0030`), and 372× at n = 128. That figure includes Python interpreter overhead. `[reasoned]` A compiled kernel vectorized across independent sums performs about 4n³ rounded operations at a few GFLOP/s, against LAPACK's (2/3)n³ at about 24 GFLOP/s here (the n = 512 solve time). That is still tens of times the solve. So certified forward verification stays above the doc's "check cheaply" threshold, for constant-factor reasons as well as the O(n³) reason in L4 |
| **Relation** | Adds a constant-factor cause to L4 (forward accuracy needs ‖A⁻¹‖) and L7 (the cost of coarse error bounds) |

## X2. A finite defect-free test bounds the defect rate above zero, and only for defects it can detect

| | |
|---|---|
| **Category** | Mathematical result (statistics) |
| **What it rules out** | Concluding that a verifier's defect allowance `δ_defect` is zero, or below about 3/n, from n defect-free trials |
| **What it rests on** | With n independent trials and 0 failures, the one-sided 95% Clopper–Pearson upper bound on the failure rate is 1 − 0.05^(1/n) ≈ 3/n, the "rule of three" `[computed: sq0h/stats.py, test_clopper_pearson_known_values]`. The bound holds for the distribution the trials were drawn from, and only for defects the trials can reveal: a test's *power* limits what its silence means |
| **What stays open** | (a) Proof of the verifier, or a verified checker (CakeML-style bootstrapping `[unverified]`), which removes the defect classes the proof covers. (b) Targeted campaigns that raise power for named defect classes. (c) Code-mutant analysis, which measures which defect classes a campaign can see (eca.verifier VI-O3) |
| **Evidence** | `[measured]` The linear-solve verifier's mutation campaign and the code-mutant power check: see `evidence/reports/2026-11-30-exp-framework-1.md` §3 for which planted defects the campaign detects and which it misses. Any defect class it misses is a blind spot, about which a zero-failure result says nothing |
| **Relation** | Supplies the "documented justification" that the owner's D31 requires before δ_defect may be set, and says why that justification can never be "zero" |
