# STANDIN-recompute: exact-recompute STAND-IN verifier

Verifier plug-in `STANDIN-recompute` (`standin-recompute.plugin.json`,
`descriptor.json`, `verifier.py`), method `exact-recompute` of the
eca.verifier 1.0.0-draft.1 registry, for `arith.add`, `arith.mul`,
`linalg.matvec`, `linalg.matmul` and `convert`.

Tags: `[source]` read in the cited text; `[computed]` a command or test was
run and its output read; `[measured]` timed on this host; `[reasoned]` argued
here; `[unverified]` not checked.

## Read this first: what a STAND-IN is

- **It stands in for verifiers that no other session provides yet.** The only
  verifier written outside this session is the Experimental framework
  session's linear-solve verifier, vendored unchanged in
  `eca/vendor/expfw_59bee8c/` and registered by `eca/verifiers/external.py`.
  That one covers `linalg.solve`; **this stand-in has no solve check** and
  must not grow one.
- **It was written by the proposer**: the ref-impl session, which also wrote
  every engine it checks, with the same authoring model family, in the same
  codebase (`implementation.lineage = "sq0-ref-impl"`).
- **Its independence is derived, never declared** (owner decision
  D-ref-impl-01 and amendment 1; `eca/verifiers/independence.py`). It runs in
  the same Python process as every engine, on the same host, NumPy and
  OpenBLAS, and imports the same `eca` code (`eca.core.ba64`,
  `eca.core.compose`, `eca.core.value`, `eca.core.etypes`, and `eca.contracts.xf`
  through `Value.digest`). Under the governance default fault model (every
  class) it is therefore **not independent** of any ref-impl engine: shared
  code, numeric library, toolchain, hardware, transient-hardware,
  specification, assumption and authorship all have common causes. The one
  class that comes out clear is `producer-algorithm`, as `modelled`: exact
  recompute tests a defining property of the result from the inputs alone and
  consumes no producer artifact [computed:
  tests/test_standins.py::test_independence_is_derived_not_declared]. That
  covers a wrong algorithm or implementation inside an engine (for example a
  BLAS result outside the ieee-rn model, or an emulator bug), not a defect in
  the shared `eca` code. In the run at `6a992a3`, the implementation returned
  `claimed` where this test expected `modelled`, so the test failed and does
  not support `modelled` independence there
  ([M-publication-0001](../../../../evidence/measurement-log/publication.jsonl)).
- **Opt-in.** It is not on the built-in plug-in search path. A caller loads it
  explicitly (`loader.discover([".../implementation/eca/standins"])`; the
  coordinator's `use_standins=True`, DESIGN.md section 8).

## What it establishes

For a candidate ŷ of op f on inputs x̂:

1. **Local statement, certified.** For every element i, a binary64 number
   `eps_i ≥ |val(ŷ)_i − f(val(x̂))_i|`, where val is the exact real each value
   denotes: float etypes exactly, integer and trit5 etypes exactly, AFFINE as
   the exact product scale × q.
   - **Exact path** (default, up to `config.exact_max_terms` = 2^22 terms; a
     term is one product of a matvec/matmul or one element of add/mul/convert):
     every element is decomposed exactly as M · 2^E (M a Python integer),
     f is summed exactly in integer arithmetic at a common exponent, the
     difference to the candidate is exact, and eps_i is its magnitude **rounded
     up once** to binary64 (`ru`). So eps_i is the least binary64 number
     ≥ the true local error [reasoned; computed: equality with
     `ba64.const_up` of the Fraction error on every element tested,
     test_established_bound_holds_and_is_tight].
   - **Interval path** (above the limit, and only for inputs that are exactly
     binary64): a BA64 enclosure lo ≤ f ≤ hi from directed products and
     canonical directed sums (`ba64.add_down/add_up/mul_down/mul_up/sum_down/
     sum_up`, compose's directed matrix products), then
     `eps_i = max(up(ŷ_i − lo_i), up(hi_i − ŷ_i))`. Sound, but looser by the
     enclosure's width, which is about the size of an ieee-rn local error: a
     correct result can fail a tight claim there (a false alarm, never a false
     pass). AFFINE inputs are refused on this path (`unknown`, `fail`, with the
     reason).
   - A non-finite input element makes every element depending on it `+inf`; a
     non-finite candidate element is `+inf` (uncertainty Rule 1.4).
2. **End-to-end statement.** eps goes to `compose.propagate` as a `certified`
   LocalError, with the inputs' own bounds (R-ADD, R-MUL, R-MATVEC, R-MATVEC
   per column, R-CONVERT), at element granularity, norm max: the declared
   `certifies` form (forward, abs, max, element). Its derivation is
   min(certified, the inputs' derivations) (uncertainty Rule 4.1): `certified`
   for exact program inputs, `claimed` when an input's bound is claimed,
   `unknown` when an input's bound is unknown. The candidate's own claim is
   never used to build it [computed: test_never_uses_the_candidates_claim].

**Verdict**: `pass` iff `compose.implies(established, candidate.bound,
candidate)` (uncertainty §5, conservative), else `fail`, which includes "could
not tell". A request the check cannot run (another method, an op it has no
check for, wrong arity or shapes, an unusable input bound) gives `unknown` and
`fail` with `detail.reason`; it never fails silently and never passes, even
against an `unknown` claim. A `pass` against claimed inputs carries derivation
`claimed`: read the derivation, not only the verdict (friction-digital64.md
F-D5).

Known conservative behaviour: the stand-in reports kind `abs` (its declared
form), and `compose.implies` does not read abs(0) as `exact`, so a claim of
kind `exact` never passes, even when every local error is exactly 0
(friction-digital64.md F-D4; pinned by test_exact_claim_never_passes).

Representations it checks [computed: test_checks_other_engines_outputs]:
digital64's f64 outputs, lowfloat's f16/bf16/f32 carriers, lowint's AFFINE i8
values (as candidate and as inputs).

## Detection and false alarms (eca.verifier §5)

One campaign, in the slow test (`-m slow`): N = 2000 correct digital64 matvec
outputs (random shapes up to 11 × 39, magnitudes over 2^±300) and N = 2000
corrupted ones (one element moved by 2.1× to 10^6× the engine's claimed
bound). Result: **0/2000 misses, 0/2000 false alarms**; with zero events the
two-sided 95% Clopper–Pearson upper bound on each rate is
1 − 0.025^(1/2000) = 0.18% [computed: one run, 2026-12-02; **not** in the
measurement log]. Sample size: N = 2000 is about the smallest that bounds a
zero-event rate below 0.2% at that confidence (1843 needed). The tested
conditions are this fault model (single-element additive corruption of one
producer's output, exact inputs), this host and these versions; they say
nothing about other fault classes. The exact path cannot miss such a
corruption by construction [reasoned: eps_i is RU of the exact error, which
exceeds the claim], so the campaign mainly tests the implementation.

## Cost model

`kind: upper`, `provenance: claimed`, **deliberately generous, uncalibrated**
(roughly 10× the largest times and several times the peak memory observed;
calibration comes later). The method's cost order equals the op's (eca.verifier
§4: exact-recompute is "≥ the op's cost", not cheap). In this vehicle the
exact path is about 4-20× slower per term than digital64's own execution
(which is itself dominated by computing its BA64 bound) and 100× or more
slower than the bare BLAS operation [measured: cost_probe.py runs, informal]:
Python vehicle costs, not method costs.

| Op | time_ns | memory_bytes |
|---|---|---|
| add, mul, convert | 5e7 + 1e4 n | 5e7 + 2048 n |
| matvec | 5e7 + 5e4 m + 1e4 n + 2e3 mn | 5e7 + 512 m + 512 n + 256 mn |
| matmul | 5e7 + 5e4 k + 5e4 mn + 2e3 kmn | 5e7 + 256 km + 256 kn + 512 mn |

One run of `cost_probe.py` (`OPENBLAS_NUM_THREADS=1`, Intel Xeon @ 2.30 GHz,
2026-12-02) gave model/observed ratios of at least 8.3 for time (a matvec with
exponents spread over 2^±1000, whose integer terms reach thousands of bits)
and at least 4.0 for memory, on both paths; the exact path ran at about
0.12-0.9 µs per term [measured: informal, one run, **not** in the measurement
log]. The polynomials were checked only at the sizes `cost_probe.py` lists
(up to 4.2 M terms); beyond them they are extrapolations, hence `claimed`
(D-ref-impl-02: evidence is conditional on what was tested). Energy is the
eca/energy.py PROXY with an assumed 4 binary64 multiplies
+ 8 adds per exact term [unverified multiplier].

## Prototype limits (labelled)

- **Python speed**: the exact path is Python-integer arithmetic over NumPy
  object arrays; the interval path runs at NumPy speed with O(n) or O(k)
  Python-level steps.
- **Binary64 host arithmetic** for the interval path and the final rounding
  (checked at start-up by `eca.core.ba64`). The descriptor states
  `precision: {etype: f64, u: 2^-53}` because draft.1 cannot state exact
  arithmetic (friction-digital64.md F-D2).
- **Shared everything** with the engines it checks (above): the evidence it
  gives is against producer-algorithm faults only, as `modelled`. In the run
  at `6a992a3`, the implementation returned `claimed` instead
  ([M-publication-0001](../../../../evidence/measurement-log/publication.jsonl)).

## Tests

`tests/test_standins.py` (21 default tests, about 2 s; one slow test, about
5 s): descriptor and loading (opt-in, no solve check); `ru` against
`ba64.const_up`; exact decomposition of every representation; a correct
matvec certified, including all-positive data, where a directed-rounding
enclosure alone would be too loose; a corrupted element failed and pinned;
exact tightness for every op over wide magnitude ranges; end-to-end soundness
with bounded inputs; claim independence; unknown inputs; non-finite values
(including a lying finite candidate); refusals; the interval path's soundness;
other engines' representations; `VerifierSession` with `wire` and `inproc`;
derived independence. A mutation run on a scratch copy (9 verifier mutants:
`ru` rounding down, `ru` one ulp loose, matmul columns mixed up, the
candidate's exponent ignored, the claim restated, input bounds ignored, the
interval's upper end rounded down, non-finite inputs ignored in the local
enclosure, a refused check passing) was caught by these tests, every one
[computed].
