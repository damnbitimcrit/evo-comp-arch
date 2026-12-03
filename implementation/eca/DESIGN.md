# ECA reference implementation: design

Workstream `ref-impl`, branch `ws/ref-impl`. This file fixes the decisions every
component builds on. The architecture lives in `architecture/`; this is one
vehicle for it, and every vehicle limit is labelled as a **prototype limit**.

## 1. Language and why

**Python 3.13 + NumPy 2.x** for the coordinator, the contracts layer and the
reference math. Test-only: `pytest`, `ml_dtypes` (bit-exact oracle for the
low-bit float formats), `mpmath` (high-precision reference solutions),
`jsonschema` (used by the vendored contract references). Pinned in
`requirements.txt`.

- The deliverable is a *reference*: its job is to be obviously correct,
  readable by the other sessions, and checkable against Formal's executable
  specifications, which are Python. Same language means the conformance
  vectors and references run in-process as test oracles.
- NumPy gives vectorized hot paths (matrix products, rounding emulation over
  whole tensors) at C speed without a build step.
- **A compiled hot path is added only where a measurement says it pays**
  (task brief). None is added in milestone 1. Candidates the overhead
  measurements will rank: the eca.xf codec on small values, canonical BA64
  sums (an O(n) Python loop of vector operations), and element-by-element
  rounding emulation inside low-precision LU.
- **Prototype limits this choice brings:** interpreter overhead dominates small
  operations, so absolute times are Python times, not engine times; host
  arithmetic is IEEE binary64/binary32 on x86-64; BLAS (OpenBLAS 0.3.34 via
  NumPy) may use FMA and its own summation order, which is inside every
  `ieee-rn` error model ("any order, with or without FMA") but means digital
  engines replay as `seed+version`, not `portable`.

## 2. Contracts built against

All from `ws/formal` at commit `636a2863a1d0` (2026-11-30 06:01 UTC), vendored
unchanged in `eca/vendor/formal_636a286/` (see its README):

| Contract | Revision | How this implementation uses it |
|---|---|---|
| `eca.xf` exchange format | 1.0.0-draft.2 | Own codec `eca/contracts/xf.py`; passes all 100 conformance vectors; every engine boundary speaks it |
| `eca.spec.uncertainty` | 1.0.0-draft.3 (working tree) | Bound kinds and meanings; BA64 in `eca/core/ba64.py`; composition rules in `eca/core/compose.py`, both tested bit-for-bit against the vendored reference |
| `eca.engine` descriptor | 1.0.0-draft.1 | Every engine ships one; checked by the vendored document check before registration |
| `eca.verifier` | 1.0.0-draft.1 | Verifier plug-ins; independence = different `implementation.lineage` |
| `eca.req` + outcome | 1.0.0-draft.1 | Requests and outcome documents; the commit verdict calls the vendored `satisfies.py` |
| `eca.spec.coordinator` | 1.0.0-draft.4 | The coordinator's mechanism keeps I1–I8 and rules C-SELECT, C-CERT |

**What is still `v0-prototype`** (no draft covers it yet; each is a proposal):
1. The **invocation envelope** (`eca/engines/api.py: Call`): which operation to
   run, with which parameters, on which input values. eca.engine E-O2.
2. The **plug-in manifest** (`*.plugin.json`): how the prototype reaches an
   engine implementation. A physical engine names a driver or queue instead.

Friction found while implementing a contract is recorded per component in
`notes/friction-<component>.md` and consolidated into
`architecture/proposals/2026-11-30-ref-impl-contract-friction.md`. **Never fork
a contract silently**: no private etypes, codes or fields on the wire.

## 3. Layout

```
implementation/eca/
  DESIGN.md  README.md  requirements.txt  pytest.ini
  eca/
    core/        etypes.py  value.py  ba64.py  compose.py
    contracts/   xf.py (codec)  handshake.py  descriptors.py  requirement.py
    engines/     api.py (Engine, Call, Result)  loader.py (discovery, Registry)
    verifiers/   api.py (Verifier base)
    boundary.py  EngineSession / VerifierSession: handshake, then values
    coordinator/ protocol.py (mechanism)  policy.py  strategies/  outcome.py  replay.py
    emulators/   one plug-in directory per engine (built-in search path)
      digital64/ lowfloat/ lowint/ ternary/ analog/ sampler/
    formats.py   exact rounding: FP8 E4M3/E5M2, FP16, BF16; INT8/INT4 quantization
    energy.py    the energy PROXY model (stated constants, labelled)
    mlog.py      measurement-log appender with interval statistics
    formalref.py loader for the vendored Formal references
    vendor/formal_636a286/   unchanged copies (never edited)
  standins/      STAND-IN verifiers (same lineage as the engines: never independent)
  tests/         pytest; one file per component
  bench/         contract-overhead measurements
  experiments/   the first hybrid and its sweep
  notes/         per-component friction notes
```

## 4. Values

`eca.core.value.Value` = `Repr` + `data` + `Bound` + `Prov` (+ notes, extras):
- `data` is a NumPy array of shape `repr.dims` in the etype's storage dtype:
  f64/f32/f16 native; **bf16 as uint16 bit patterns**; integers native;
  **trit5 unpacked as int8 in {−1, 0, +1}** (packed five per byte only on the
  wire, first trit most significant, padding digit 1).
- Only the 13 draft.2 etypes exist. FP8 values travel as **f16** (every E4M3
  and E5M2 value is exactly an f16 value), INT4 as **i8**. The engine that
  produced them knows they are on the narrower grid; the wire does not. That
  costs bytes and loses resolution information; it is measured and proposed
  as new etypes, not encoded privately.
- `Value.digest()` is eca.xf §6.6 SHA-256. **Threat model:** it detects
  accidental corruption (bit flips, truncation, a faulty relay). It does not
  detect deliberate modification: anyone who can rewrite the value can
  recompute the digest. Authenticity would need a MAC or signature under a key
  the intermediary lacks (D33); nothing in milestone 1 claims it.

## 5. Engine boundaries

Every engine and verifier is reached only through `eca.boundary`:
1. **Version handshake first** (eca.xf §8.3): the coordinator is the initiator.
   `HELLO_I` offers `eca.xf` (and `eca.engine` or `eca.verifier`) with floors
   from the request's `min_versions`; the engine side answers
   `HELLO_R` + `SELECT_R`; the coordinator recomputes the selection and the
   transcript and sends `SELECT_I`. Nothing is exchanged before `SELECT` is
   checked. The channel is in-process, so it is integrity-protected against
   accidental corruption by the host; no `AUTH` (and draft.2's `AUTH` covers
   the handshake only, RS-1, so nothing would rely on it anyway).
2. **Values cross as eca.xf `VALUE` records** in the session streams.
   Transport `wire` (default) materializes the bytes and decodes them on the
   other side; transport `inproc` passes the `Value` objects (same metadata,
   no serialization) and exists to measure what serialization costs.
3. The coordinator side checks every output: `PROV.producer` must be the
   session's engine id; `PROV.op` the op called; and it **caps the bound's
   derivation** at `cap(error_model.family, error_model.provenance)` of the
   op's descriptor entry (eca.engine Rule 5.1). An engine's self-description
   is never more than a claim until measured or verified.

## 6. Engines

Each emulator is a plug-in directory in `eca/emulators/<name>/` with
`<name>.plugin.json`, `descriptor.json` (or several), `engine.py`, `README.md`.

**A descriptor states only what a physical engine could also state.** Never
the emulator's seed, Python internals or RNG. Analog noise parameters,
ADC/DAC bits, drift coefficients, cost and error models are things a physical
engine's datasheet or calibration states, so they may appear (error model
params); emulator seeds may not. Consequences:
- the analog engine's `replay` is `log-required` (physical noise cannot be
  replayed) even though the emulator is internally seeded;
- the sampler's `replay` is `seed+version` (NumPy's Generator streams are not
  guaranteed across NumPy versions).

Common descriptor conventions:
- `id`: first 32 hex digits of SHA-256(`"sq0-ref-impl/" + name`).
- `implementation.lineage`: **`"sq0-ref-impl"` for every engine and stand-in
  verifier** written by the reference-implementation workstream. Same authors, same codebase, shared
  BA64 and codec: they are not independent of one another. The lineage is
  only a conservative hint: independence itself is **derived**, never
  declared (D-ref-impl-01; `eca/verifiers/independence.py`,
  section 8).
- `implementation.version`: `"0.1.0+numpy<ver>"` (replay `seed+version` depends on it).
- `trust_domain`: `"local"`; `contracts`: `{"eca.xf": [{"major":1,"label":"draft.2"}], "eca.engine": [{"major":1,"label":"draft.1"}]}`.
- Error models start as `provenance: "claimed"`. Calibration runs append
  measurement-log records; a descriptor may switch to `measured` only by
  citing those IDs.
- Cost models: polynomials in the op's size variables. Time and memory
  coefficients are calibrated upper bounds (max observed × a stated safety
  factor) and say so; energy is the **proxy** from `eca/energy.py`.
- **Data-dependent local error** (quantization with a data-derived scale,
  ternary clipping) has no draft.1 error-model family. The engine then
  declares `family: "unknown"` for that op and attaches to each output a
  bound it computes at run time in BA64. The coordinator caps it at
  `claimed` (Rule 5.1) until a verifier re-establishes it. Recorded as
  friction.

## 7. Bounds and composition

- Every bound is computed under BA64 (`eca/core/ba64.py`), never with plain
  `+`/`*`. Vectorization runs across independent sums only, so each sum keeps
  the canonical order and results are bit-identical to the reference.
- `eca/core/compose.py` implements R-ADD, R-MUL, R-MATVEC (componentwise and
  normwise), R-CONVERT (binary formats with the saturation check; uniform
  quantization), the §5 conversions (C3, C4a/b, C5a/b, C7b), local error of
  binary arithmetic (`ieee-rn` with `subnormals`), the linear-solve residual
  bound, backward error (Theorem 6.2) and the forward bound (Theorem 6.1).
- The coordinator propagates bounds through every engine step whose op has a
  composition rule; the bound a verifier establishes replaces the propagated
  one ("verification resets the chain", uncertainty §6.7).

## 8. Verifiers

Verifier plug-ins carry eca.verifier descriptors and implement
`check(op, candidate, inputs, needs) -> Value` (`PROV.origin =
verifier-output`).

- **Linear solve: the Experimental framework session's verifier**, vendored
  unchanged from `ws/exp-framework@59bee8c` in `eca/vendor/expfw_59bee8c/`
  and registered by `eca/verifiers/external.py`, which builds its manifest at
  run time from exp-framework's own `descriptor()` (their plug-in directory
  lacks the `descriptor.json` its manifest names). Methods:
  `residual-rigal-gaches`, `residual-approx-inverse`,
  `residual-condition-estimate`. Needs scipy 1.16.3 (LAPACK `dgecon`).
- **Other operations:** no other session provides verifiers yet, so
  `standins/` holds a **STAND-IN** `exact-recompute` verifier for matvec,
  matmul, add, mul and convert, written by the reference-implementation workstream (the proposer). It is
  loaded only when a caller asks for it (`use_standins=True`).

**Independence is relative to a fault model and derived, never declared**
(D-ref-impl-01 and amendment 1). `eca/verifiers/independence.py`
derives each plug-in's dependency profile from what the runtime loads, and
decides per fault class of a fault model set by the requester or governance
(components may only widen it) whether one fault could corrupt a result and
make the check accept it, through direct causes (shared state, hardware,
toolchain, library, code) or indirect ones (specification, assumption,
environment, authorship). A residual check is independent of the producer's
algorithm by construction unless it consumes producer artifacts. Evidence of
low failure correlation under tested conditions is the only route to
`measured`. A draft.1 outcome's bare `integrity.independent` is set only for
the governance default model (every class), which never holds in this
prototype; narrower verdicts travel in the run report with their fault model.
`diversity()` lets the policy place a check where it is most diverse.
Proposal: `architecture/proposals/2026-11-30-ref-impl-derived-independence.md`.

## 9. Coordinator

`eca/coordinator/protocol.py` is the **mechanism** of eca.spec.coordinator
1.0.0-draft.4, extended to three resources (time_ns, energy_j, memory_bytes)
as its §5 describes: phases INIT/RUN/MET/UNMET/REJECTED; budget `B`, reserve
`R`, spent `S` per resource; `best` (verified) and `cand`; accumulated failure
allowance `D` (C-SELECT); the fallback's reserve includes certifying its result
(C-CERT); the verifier lineage's `δ_defect` is counted once per lineage and
**never defaults to zero** (it must be configured, with its justification).
Guards use cost-model upper bounds, so decisions depend on values only, never
on timing (determinism `run-to-run` stays reachable); measured times are
reported beside them, and a measured cost above its model is logged as a
cost-model violation. Invariants I1–I8 are asserted at every transition.

**The fallback is chosen, never fixed** (D-ref-impl-02
amendment 1): like every engine choice it comes from the registered
descriptors and the evidence (an `upper` cost model that fits the reserve,
certifiable at the requirement's sense and derivation). In today's registry
that is `digital64`; no code names it, and a future engine with a better
guarantee at lower cost replaces it without a code change.

`policy.py` is the **policy**: which engines to plan, in which order, when to
verify, when to release reserve, when to stop. It only proposes transitions;
the mechanism refuses any whose guard fails. Strategies (`strategies/`) are
plan templates selected from what the registry's descriptors offer; the
coordinator's code never names an engine.

Commit: an `eca.req.outcome` document; `status`, `unmet` and `result` follow
§3.2 and `on_unmet`. SAT-ACC and the resource predicates come from the
vendored `satisfies.py`. `delta_fault` is configured per run and labelled
(open issue Q-O5); its default is `{"hi": 0, "derivation": "claimed"}`, which
caps accuracy evidence at `claimed` (SAT-ACC step 8): that consequence is
reported as friction, not hidden.

**Log only what cannot be replayed** (`replay.py`): for each step, record the
engine id and version, op, input digests and, for `seed`/`seed+version` ops,
the seed. Outputs of `log-required` ops (analog) are logged in full **only if
they are ancestors of the committed value**. `replay(log)` re-executes and
must reproduce the committed value bit for bit.

## 10. Measurements

Every number in a report has a record in
`evidence/measurement-log/ref-impl.jsonl`, written with `eca.mlog.append`
(file-locked ID allocation), with the exact command. Timings: n chosen and
stated, medians with distribution-free order-statistic intervals, rates with
Clopper–Pearson intervals. Benchmarks run with `OPENBLAS_NUM_THREADS=1`.

## 11. Rules for every contributor (human or agent)

- Write only under `implementation/eca/` (and the session's own evidence and
  proposal files, which the session lead writes).
- Never edit `eca/vendor/`. Never read `evidence/workloads/held-out/`.
- Do not commit; the session lead commits.
- Tests live in `tests/test_<component>.py` and must pass with
  `cd implementation/eca && python3 -m pytest -q`.
- **Known failures.** Six tests fail at the public repository's `6a992a3` in
  two recorded runs (M-publication-0001). The same six fail at the source
  revision `8b577b9` (M-publication-0003). See the
  [measurement log](../../evidence/measurement-log/publication.jsonl).
  - `tests/test_coordinator_protocol.py::test_integrity_independent_false_under_governance_requester_verdict_in_stats`,
    `tests/test_external_verifier.py::test_expfw_verifier_independence_is_derived_not_declared`
    and `tests/test_standins.py::test_independence_is_derived_not_declared`
    expect the `producer-algorithm` class to be derived at `modelled`.
    `eca/verifiers/independence.py` derives it at `claimed`.
  - `tests/test_hybrid_coordinated.py::test_coordinated_refinement_is_bit_identical_to_bare`,
    all three parameters: the coordinated iterate is not bit-identical to the
    bare one.
- Never weaken a test to make it pass. A test that looks wrong is reported.
- Tag claims `[source]`, `[computed]`, `[measured]`, `[reasoned]`, `[unverified]`.
