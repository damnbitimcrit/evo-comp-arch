# digital64: the FP64 digital engine

Engine plug-in `digital64` (`digital64.plugin.json`, `descriptor.json`,
`engine.py`). It computes in IEEE 754 binary64 on the host CPU through NumPy
elementwise operations (no BLAS since the review-fix pass of 2026-12-02; see
Replay). It implements every operation of the
eca.engine v1 registry, with a bounded, `upper` cost model for each, which
makes it a candidate fallback. The coordinator chooses the fallback from
descriptors per request; FP64 is not an architectural default
(D-ref-impl-02 amendment 1), and the first hybrid names it as its fallback
only as that experiment's configuration.

Tags: `[source]` read in the cited text; `[computed]` a command or test was
run and its output read; `[measured]` timed on this host; `[reasoned]` argued
here; `[unverified]` not checked.

## Identity (DESIGN.md section 6)

| Field | Value |
|---|---|
| `id` | `component_id("digital64")` = `a2ed14e447eaa5361874b22649454106` [computed] |
| `implementation.lineage` | `sq0-ref-impl` (same authors and code as every ref-impl engine and stand-in: not independent of them) |
| `implementation.version` | `implementation_version()`, `0.1.0+numpy2.5.3` here, refreshed at load by `Digital64Engine.describe` |
| `substrate` | `cpu`: binary64 on the host processor itself, not an emulation of another engine |
| `trust_domain` | `local` |
| `contracts` | `eca.xf` draft.2, `eca.engine` draft.1 |

The descriptor states only what a physical binary64 engine could also state
(formats, error and cost models, replay class). `descriptor.json` is the
output of `engine.build_descriptor()` (regenerate with
`python3 -m eca.emulators.digital64.gen_descriptor`; a test checks that the
file and the function agree).

## Operations

| Op | Inputs | Output | Error model (`provenance: claimed`) | Output bound |
|---|---|---|---|---|
| `arith.add` | f64/f32/f16/bf16 (same shape) | f64 | `ieee-rn`, u = 2^-53, eta = 2^-1074, gradual | R-ADD |
| `arith.mul` | as add | f64 | as add | R-MUL |
| `linalg.matvec` | A (m,n), x (n) | f64 (m) | as add | R-MATVEC |
| `linalg.matmul` | A (m,k), B (k,n) | f64 (m,n) | as add | R-MATVEC per column |
| `linalg.solve` | A (n,n), b (n) | f64 x (n); with `export_factors`: + L, U (f64), perm (i32) | `unknown` | `unknown` |
| `convert` | f64/f32/f16/bf16 | f32, f16 or bf16 (params `to`) | `ieee-rn`, u = 2^-8, eta = 2^-25 (see below) | R-CONVERT |

Narrower float inputs widen exactly to binary64 [reasoned: every binary32,
binary16 and bfloat16 number is a binary64 number]. AFFINE inputs and integer
etypes are refused (`InputRefused`): reading an AFFINE value through
`Value.denote()` rounds the product scale × q, and that error would be
unaccounted.

Parameters (v0-prototype invocation envelope; a descriptor cannot declare
them, friction-lowbit.md F-LB9):
- `bound_gran`: `tensor` (default) or `element`, the granularity of the
  output bound (norm `max`);
- `to` (convert, required): `f32`, `f16` or `bf16`;
- `export_factors` (solve): also return L, U and perm.

### Local error and the output bound

Every output bound is computed under BA64 by `eca.core.compose`:
- the local error of uncertainty §6.2 for binary64 with gradual underflow
  [source: uncertainty 1.0.0-draft.3 §6.2]: add `u|ŷ|`, multiply `u|ŷ| + η`,
  matrix-vector product `γ_n|Â||x̂| + nη(1 + γ_n)`, which holds for any
  summation order with or without FMA, so it covers the engine's fixed
  left-to-right order (and the OpenBLAS order used before the review-fix
  pass); matmul is the same per column;
- valid only without overflow: an element whose result is not finite gets
  `+inf` [reasoned: a finite result in a format with infinities shows that no
  overflow occurred; BA64 also makes `γ_n|Â||x̂|` infinite whenever a partial
  sum overflowed, so the explicit check is defensive (two mutation tests
  confirmed it is redundant)];
- composed with the inputs' own bounds by `compose.propagate`, so inputs may
  be non-exact (abs or rel, any granularity, probabilistic); `unknown` inputs
  give `unknown`; Rule 1.4 makes every element that depends on a non-finite
  input `+inf`.

The derivation is `cap(family, provenance)` of the op's descriptor entry
(eca.engine Rule 5.1): `claimed`, until calibration records let the error
model's provenance become `measured`. `EngineSession` enforces the same cap.
The formulas themselves are theorems [source: uncertainty §6.2], so a verifier
(`standins/standin-recompute`) can re-establish the same outputs as
`certified`.

eta: binary64's `η = 2^-1075` is not a binary64 number, so the descriptor
states `RU(η) = 2^-1074` (friction-lowbit.md F-LB7). For a binary64 engine the
multiply's η is subsumed by BA64 anyway, because every BA64 bound is at least
`nextUp(0) = 2^-1074` [source: uncertainty §6.2].

### convert

`k_convert` rounds the exact binary64 value once, to nearest even, into the
target (`eca.formats.round_to`, never through binary32 first), carries the
result in the target etype (bf16 as bit patterns), and attaches R-CONVERT's
local error `u_t|ŷ| + η_t` of the **target's own** constants with the overflow
check (`|x| ≥ max_t + ulp_t/2` gives `+inf`). The descriptor has one `convert`
entry and one `(u, eta)`, so it states the componentwise largest over the
targets, u = 2^-8 (bfloat16) and eta = 2^-25 (binary16): one statement that
holds whichever target is chosen, loose by 2^16 in u for binary32
(friction-digital64.md F-D1). The per-target constants are in
`advisory.convert.per_target`.

### linalg.solve

- **Algorithm.** `lu_factor`: right-looking LU with partial pivoting in
  binary64, one Python iteration per column, each a vectorized NumPy step (the
  pivot is the first largest |entry|; multipliers by one division; the
  trailing block updated by one product and one subtraction per entry, no
  FMA). A zero pivot skips its step, as LAPACK's `dgetrf` does, and is
  reported (`detail.zero_pivot`; U is then singular and x non-finite).
  `lu_solve`: column-oriented forward substitution with the unit-lower L,
  then back substitution with U.
- **No BLAS in the solve**: only elementwise NumPy operations, so the result
  is bit-for-bit reproducible for a given A and b on any host with IEEE
  binary64 [reasoned; computed on this host: test_replay_bit_identical_across_fresh_instances].
- **Cache.** Factorizations are cached by A's eca.xf digest (LRU,
  `config.cache_entries`, default 8). A hit skips the O(n^3) factorization.
  The cost model assumes a miss (eca.engine E-O1, friction-lowbit.md F-LB5).
  The digest detects accidental corruption only; it does not authenticate
  (DESIGN.md section 4), and a cache keyed by it trusts the process.
- **Error model `unknown`.** The forward error depends on the condition
  number, which the engine does not certify. The bound of x is `unknown`;
  a verifier establishes one: exp-framework's `residual-approx-inverse`
  (forward, certified) or `residual-rigal-gaches` (backward, certified),
  vendored in `eca/vendor/expfw_59bee8c/` and registered by
  `eca/verifiers/external.py`.
- **`export_factors`** (`verification_hooks: factorization-export`): extra
  outputs L (unit lower), U and perm (i32) with `(P A) = A[perm] = L U`,
  exactly the factors that produced x. Their bound is `unknown`: eca.engine
  defines no reference for factors (friction-lowbit.md F-LB6). A verifier that
  consumes them takes the producer's algorithm into its check, which
  eca/verifiers/independence.py counts against `producer-algorithm`
  independence.
- **`deterministic-reexecution`**: the same inputs give the same bits (see
  Replay).

Tested against LAPACK (`numpy.linalg.solve`) within `8 n κ_∞ u`, against the
exact rational solution on matrices that need pivoting, normwise backward
error ≤ 10 n u, and `|A[perm] − L U| ≤ γ_n |L||U|` checked exactly
[computed: tests/test_digital64.py].

## Replay (`seed+version`)

Every op declares `replay: seed+version`. The engine is deterministic and uses
no seed; a seed the coordinator passes in `ExecContext` is recorded in
`PROV.seed` as 8 little-endian bytes. Bit-identical outputs and bounds across
fresh instances and repeated calls [computed: test_replay_bit_identical_across_fresh_instances].

Matvec and matmul are computed in one fixed order: each product rounded to
binary64, then summed left to right over the inner index, with elementwise
NumPy operations only (`canonical_matmul`; no BLAS, no FMA; matmul column j
is the matvec of `B[:, j]` bit for bit) [computed:
tests/test_review_emulators.py::test_emu3_digital64_kernels_use_the_documented_canonical_order].
Before the review-fix pass of 2026-12-02 they went through OpenBLAS
(`scipy-openblas 0.3.34`, `DYNAMIC_ARCH`), whose summation order depends on
the kernel it dispatches to and on the thread count; neither is in
`implementation.version` (`0.1.0+numpy<ver>`), so the descriptor's
`seed+version` claim was false across hosts: identical inputs gave other
matvec bits under `OPENBLAS_CORETYPE=Prescott` than under the default kernel
on this host [measured: review probe t_blas.py, finding EMU-3]. Of the three
remedies in friction-digital64.md F-D3 (version naming the BLAS build, core
and threads; a host-scoped replay class in eca.engine; a fixed order), the
fixed order was chosen: it makes the existing claim true without a contract
change or a host-dependent descriptor, it matches the solve (already
BLAS-free) and the analog and ternary engines, and it lets a host with
another ISA or numerical library (the hardware-diversity laptop of
D-ref-impl-01 amendment 1) replay a log. With IEEE binary64 elementwise
arithmetic and the same NumPy the bits are the same on any host [reasoned];
on this host they are identical under five `OPENBLAS_CORETYPE` /
`OPENBLAS_NUM_THREADS` settings in subprocesses [computed:
test_emu3_matvec_matmul_bits_do_not_depend_on_blas_dispatch_or_threads].
The ieee-rn bound holds for any order either way.

The price is a vehicle cost, not a property of binary64 engines: k Python
iterations of vectorized steps instead of a BLAS call. It is small next to
the BA64 local error the engine computes anyway: one run of `cost_probe.py`
after the change (`OPENBLAS_NUM_THREADS=1`, same host, 2026-12-02) gave
2048² matvec 206 ms (175 ms with BLAS, below) and 512³ matmul 1.39 s
(1.56 s), and model/observed ratios of at least 9.8 for time and 3.9 for
memory [measured: informal, one run, not in the measurement log].

## Cost models

Polynomials in the registry's size variables, `kind: upper`,
`provenance: claimed`. **The coefficients are deliberately generous and
uncalibrated**: roughly 10× the largest times and several times the peak
memory observed for this Python prototype, plus a 50 ms constant for a cold
first call. Calibration against measurement-log records comes later; until
then nothing may treat them as measured. The solve model is `upper` (the
coordinator sizes the fallback's reserve from it) and assumes a cache miss.

| Op | time_ns | memory_bytes |
|---|---|---|
| add, mul | 5e7 + 1e3 n | 1e6 + 512 n |
| convert | 5e7 + 2e3 n | 1e6 + 512 n |
| matvec | 5e7 + 2e4 m + 1e5 n + 500 mn | 1e6 + 256 m + 256 n + 192 mn |
| matmul | 5e7 + 2e5 k + 100 (km + kn + mn + kmn) | 1e6 + 128 km + 128 kn + 256 mn |
| solve | 5e7 + 2e5 n + 200 n² + 20 n³ | 1e6 + 256 n + 96 n² |

One run of `cost_probe.py` (`OPENBLAS_NUM_THREADS=1`, Intel Xeon @ 2.30 GHz,
4 CPUs, 2026-12-02) gave model/observed ratios of at least 8.8 for time
(512³ matmul: 1.56 s observed) and at least 2.2 for memory (tracemalloc peak);
for example 2048² matvec 175 ms (ratio 13.7), solve n = 1024 with factor
export 778 ms (ratio 28) [measured: informal, one run, **not** in the
measurement log]. The polynomials were checked only at the sizes
`cost_probe.py` lists (up to n = 2^20 elements, 2048^2 matvec, 512^3 matmul,
n = 1024 solve) on this host; beyond them they are extrapolations, which is
one reason their provenance is `claimed` (evidence is conditional on what was
tested, D-ref-impl-02). Most of the time of add/mul/matvec/matmul goes into
computing the BA64 local error, not the operation (a vehicle cost, not a
method cost: the bound needs O(op) work with directed rounding, which Python
evaluates as O(n) or O(k) NumPy steps).

Energy (`energy_j`) is the PROXY of `eca/energy.py` (binary64 multiply
20 pJ, add 1.8 pJ, constants [unverified]): add n adds; mul n multiplies;
convert n adds; matvec mn (mul + add); matmul kmn (mul + add); solve
`(mul + add)/3 n³ + (mul + add/2) n²` on a miss, which bounds `solve_counts`
[computed: test_cost_models_evaluate_and_bound_the_energy_proxy]. Each
execution reports its event counts in `usage.detail.energy_events`.

## Prototype limits (labelled)

- **Python speed.** Times are Python + NumPy times on one host; interpreter
  dispatch dominates small sizes; the LU is O(n) Python iterations of
  vectorized steps, not a blocked LAPACK factorization; the BA64 local error
  costs more than the operation. None of these is a property of a binary64
  engine.
- **Host arithmetic.** The engine is the host's binary64 (checked at start-up
  by `eca.core.ba64`: round to nearest even, gradual underflow).
- **Fixed accumulation order** instead of BLAS (Replay above): a vehicle
  cost of reproducibility in this prototype.
- **Energy** is a proxy, not a measurement.

## Tests

`tests/test_digital64.py` (37 default tests, about 2 s; one slow test with
`-m slow`, about 2 s): descriptor valid and equal to the generator; loader and
discovery; every op's result and bound against exact rational arithmetic,
with exact and bounded inputs (abs, rel, element, tensor), at underflow,
overflow and with non-finite inputs; convert against the Formal reference's
`rn_format` including the exact overflow threshold; the solve against LAPACK
and the exact solution; exported factors; the cache; provenance and seed;
bit-identical replay; outputs through `EngineSession` with transport `wire`
and `inproc`; refusals. A mutation run on a scratch copy (10 engine mutants:
no pivoting, perm exported inverted, plain `u|y|` for products, input bounds
ignored, matvec local error scaled by 0.01, convert through binary32, cache
keyed by shape, factors given a bound, two overflow-check removals) was caught
by these tests except the two overflow-check removals, which are equivalent
mutants (see above) [computed].
