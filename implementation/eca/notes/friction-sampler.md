# Contract friction: probabilistic sampler engine (sampler)

Component: `eca/emulators/sampler/` and `tests/test_sampler.py` (ref-impl
build phase, 2026-12-02). Contracts as vendored from ws/formal 636a286:
- eca.engine 1.0.0-draft.1;
- eca.xf 1.0.0-draft.2;
- eca.spec.uncertainty 1.0.0-draft.3;
- the v0-prototype invocation envelope (`eca/engines/api.py`).

Each item gives the contract and section, the issue, the consequence here,
and a proposed change. Where a spec could not express what the engine needs,
the engine uses the most conservative reading the spec can express. Nothing
private goes on the wire or into a descriptor's must-understand part.

## F-S1. No error-model family for a run-time Hoeffding bound (eca.engine 5, Rule 5.1)

- **Issue.** `x-sq0.mc.mean` attaches a probabilistic bound computed at run
  time from its params: (b - a) sqrt(ln(2/delta)/(2k)) plus rounding, at a
  delta the caller chose. That bound is a theorem under a randomness model,
  so it is `modelled`. No draft.1 family states it:
  - `empirical` needs measured evidence, fixes one delta in the descriptor,
    and has scope `each`;
  - `bounded` is deterministic;
  - `gaussian-noise` gives `dist.moments`.
- **Consequence.**
  - The descriptor declares `family: "unknown", provenance: "claimed"`, and
    EngineSession caps the attached bound from `modelled` to `claimed`.
  - `cap("unknown", "measured")` is also `claimed`, so no measurement can
    promote it.
  - A requirement with a minimum derivation of `modelled` can never accept
    this engine's estimates, although the bound's argument is the same kind
    as the analog engine's (also `modelled`, also capped).
  - Same root cause as F-LB2 (lowint, data-dependent quantization).
- **Proposal.** A family `runtime` ("the engine attaches a bound computed
  by the named rule at run time"). Its params name the rule, for example
  `{rule: "hoeffding-mean", randomness: "seeded-prng" | "physical"}`, and its
  best derivation is that of the rule (`modelled` here). Alternatively, a
  dedicated family `concentration` with best derivation `modelled`.

## F-S2. Cost-model size variables of x- operations depend on params (eca.engine 4, 6; E-O1, E-O2)

- **Issue.** eca.engine 6 says each cost resource is "a polynomial in the
  op's size variables". The registry defines size variables only for
  registry ops. The sampler's costs depend on params (`shape`, `n`, `k`),
  which travel in the v0 invocation envelope, not in input shapes.
  `eca.contracts.descriptors.op_sizes` computes x- sizes as
  `n = total input elements`. That is 0 for every sampler op, because
  samplers have no inputs.
- **Consequence.**
  - The descriptor uses its own variables: `s` (elements drawn), and `n`,
    `k` (sketch shape; mc.mean vector length and sample count).
  - They are documented only in `advisory.size_variables`, which is
    safe-to-ignore.
  - A coordinator that evaluates the cost model with `op_sizes` gets
    KeyError (a missing variable). The failure is loud, not a silently
    under-sized reserve, and `test_cost_models_bound_the_engines_own_usage`
    pins it.
  - `engine.op_sizes(op, input_dims, params)` gives the right sizes.
- **Proposal.**
  - Let an operation entry declare its size variables and how each is
    derived: from an input dimension, or from a named parameter. This needs
    E-O2 to define parameters first.
  - Until then, ref-impl's `descriptors.op_sizes` should take `params` and
    defer to the engine for x- ops (request filed).

## F-S3. Parameters cannot be declared (eca.engine 3; E-O2)

- **Issue.** An operation entry lists inputs and outputs, but not
  parameters. `mc.mean`'s `delta` changes the meaning of the output's bound,
  and `a`, `b` are preconditions on the input values.
- **Consequence.** The parameter names, defaults and meanings are in
  `advisory.operations`, which a coordinator may ignore. A coordinator that
  ignores them cannot call the ops. A coordinator that guesses them is
  refused (unknown params are refused, never ignored).
- **Proposal.** Add a `params` list per operation entry
  (`{name, type, required, default?, meaning}`), must-understand, as part of
  resolving E-O2. `a <= v_i <= b` is a value precondition. The closed
  `preconditions` enum (`square`, `nonsingular`, `spd`) cannot express it,
  so the engine checks it at run time and refuses violations.

## F-S4. No composition rule for an estimator of a registry quantity (eca.engine 4)

- **Issue.**
  - `x-sq0.mc.mean` estimates mean(v), a linear function of v. With an
    inexact input, |e_y| <= eps_local + max_i alpha_i (C4a, then the mean of
    the element bounds) would be sound.
  - But x- ops have no composition rule, so `compose.propagate` returns
    `unknown` for any non-exact input.
- **Consequence.** An inexact input gives an `unknown` output, the most
  conservative reading. A NOTE says why.
- **Proposal.** Add a registry operation `stat.mean`: exact semantics
  (1/n) sum v_i, composition rule "mean of the inputs' element bounds" (or a
  normwise variant). A Monte Carlo estimator would then be an engine
  implementing `stat.mean` with a probabilistic *local* error, which is
  exactly what uncertainty 6.5 says concentration results should be.
  Draws-with-replacement, quasi-Monte Carlo and exact engines would become
  interchangeable under one op.

## F-S5. The probability space of a seeded engine (uncertainty 3, 6.5, 8)

- **Issue.** Uncertainty 3 defines the probability of `prob.*` bounds over
  "engine noise, unseeded random numbers, scheduling". Uncertainty 6.5 adds
  that "with a fixed seed the computation is deterministic, so the stated
  probability ranges over nothing". The sampler's randomness comes from a
  seed that the coordinator draws fresh per candidate (R-SELECT item 2), so
  it is seeded, but the seed itself is random.
- **Consequence.** The engine documents that its delta ranges over the
  coordinator's choice of seed. The statement requires that seed to be
  drawn independently of the input and of earlier verdicts, and the
  generator to be ideal randomness. That is why the derivation is
  `modelled`. A replay with the recorded seed reproduces the outcome and is
  not a new sample. This reading is stated in the README and in the output
  bound's NOTE, but no contract field says it, and the engine cannot check
  how the seed was drawn.
- **Proposal.** Uncertainty 3: list "seeds drawn by the coordinator
  independently of the inputs and of earlier verdicts" as a source of
  randomness, and state that the bound is about the procedure that drew the
  seed, not about re-execution. The coordinator protocol: record how each
  seed was drawn (the noise-source set of 6.5 names seeds already).

## F-S6. `seed+version` does not say which "version" (eca.engine 7)

- **Issue.**
  - `seed+version` needs "the inputs, the seed and the same
    `implementation.version`". This implementation's version string is
    `0.1.0+numpy<ver>` (DESIGN.md section 6).
  - NumPy documents no stream compatibility for `Generator` distributions
    across versions [source: numpy 2.5.3 `Generator` docstring]. Bit
    identity may also depend on the NumPy build and host: SIMD dispatch,
    and the libm used in rare rejection paths of the normal sampler
    [unverified; not checked in this session].
  - `mc.mean` avoids SIMD-dependent summation by using a sequential
    accumulation [computed: test_recursive_sum_is_sequential_round_to_nearest].
- **Consequence.** Replay is tested bit-identical on one host (fresh
  instances, over the wire). Across hosts with the same version string it is
  untested.
- **Proposal.**
  - eca.engine 7 should say that `implementation.version` must change
    whenever anything the output bits depend on changes, including the
    library build and platform.
  - ref-impl's `implementation_version()` could append a build or platform
    tag (request filed).
  - A sampler that wants `seed` replay would use only the raw PCG64DXSM
    integer stream, which NumPy guarantees per seed [source: numpy 2.5.3
    `PCG64DXSM` docstring], with frozen transforms of its own.

## F-S7. PROV.SEED has no defined format (eca.xf 6.5)

- **Issue.** SEED is a blob, "the recorded random seed, for replay". Its
  length, byte order and generator scheme are not defined, so a replayer
  must know each engine's convention.
- **Consequence.** The sampler fixes 16 bytes, unsigned, little-endian (the
  full 128-bit seed range), stated in `advisory.seed` and the README, and
  `seed_from_bytes` refuses any other length. A coordinator that logs seeds
  (DESIGN 9, replay.py) must use the same convention.
- **Proposal.** Define SEED's body as `scheme:uvarint seed:bytes`, the
  scheme naming the encoding (for example 1 = unsigned little-endian
  integer, as given to the engine). Or state that SEED holds the seed
  exactly as the coordinator passed it, in a fixed encoding.

## F-S8. 128-bit seeds in a JSON frame (v0-prototype invocation envelope; E-O2)

- **Issue.** `ExecContext.seed` travels as a JSON number in the boundary's
  frame. Python's json keeps big integers exactly. Many JSON implementations
  read numbers as binary64 and would round seeds above 2^53 silently, so the
  engine would run a different seed from the one the coordinator logged.
- **Consequence.** In this prototype (Python on both sides) 128-bit seeds
  round-trip exactly; `test_replay_over_the_wire_from_decoded_prov_seed`
  covers 2^64, 2^127 and 2^128 - 1. A cross-language boundary would break
  this.
- **Proposal.** In whatever E-O2 adopts, carry seeds as bytes (the PROV.SEED
  encoding), not as JSON numbers.

## F-S9. No way to cap total size or rank of a variable-rank output (eca.engine 3)

- **Issue.** `max_dims` caps each dimension of a port. It cannot express
  "at most 2^26 elements in total" or "rank at most 32", which are the
  sampler's real limits (output rank is set by `params.shape`).
- **Consequence.** The limits live in vehicle config and in
  `advisory.limits`, and the engine refuses calls beyond them. A refusal
  never yields a wrong result, but a coordinator cannot plan around the
  limits from the descriptor alone.
- **Proposal.** Add a port field `max_elements` (and optionally
  `max_rank`), must-understand.

## Also found (not a contract issue)

- `eca.mlog.proportion_ci` raises OverflowError for n above about 1030 when
  the count is large: it computes `math.comb(n, i) * float`. It also costs
  about 2 s at n = 1000. The method label prints "Clopper-Pearson 100%" for
  conf = 0.999 (`{conf:.0%}`). The sampler's tests work around the
  overflow: the Clopper-Pearson interval is exactly symmetric under
  complement, so they compute coverage intervals from miss counts. They
  keep n at or below 400 where counts are near n/2. Request filed.
- `eca/coordinator/protocol.py` (another agent's work in progress, read on
  2026-12-02):
  - `_seed` derives each call's seed from SHA-256 of
    `request_id|step|call` (63 bits). That is independent of earlier
    verdicts, as R-SELECT item 2 asks. But the same request id always gives
    the same seeds, so rerunning a request draws no fresh randomness, and
    the sampler's delta then ranges only over the choice of request id
    (F-S5). Proposal: draw seeds from an entropy source at run time and log
    them (replay.py already logs the seed).
  - Its `model_cost` evaluates cost models at `descriptors.op_sizes`, so
    for any x-sq0 op it raises KeyError (F-S2) instead of reading the cost
    as unbounded. Request filed.
