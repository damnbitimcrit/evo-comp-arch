# Friction: FP64 digital engine and the exact-recompute STAND-IN verifier

Components: `eca/emulators/digital64/` (engine `digital64`) and
`standins/standin-recompute/` (verifier `STANDIN-recompute`). Contracts read:
eca.engine 1.0.0-draft.1 SPEC and schema, eca.verifier 1.0.0-draft.1 SPEC and
schema, eca.spec.uncertainty 1.0.0-draft.3 sections 1-7 (vendored references
from Formal @ 636a286; SPEC texts read in the read-only worktree, Formal @
9222663, whose eca.engine and eca.verifier are still draft.1 and whose
uncertainty draft.3 adds `abs.interval` and value states without changing
what is cited here), coordinator protocol draft.4 (C-CERT only), and
D-ref-impl-01 with amendment 1.

Nothing is forked: no private etypes, fields, codes or parameters on the wire
or in a descriptor. Where a contract could not say what these components do,
they say less (the most conservative reading) and the item is recorded here.

Tags: `[source]` read in the cited text; `[computed]` a command or test was
run and its output read; `[reasoned]` argued here.

## F-D1. One error model per operation entry; convert's depends on its target (eca.engine 3, 5)

- **Issue.** digital64's `convert` rounds to binary32, binary16 or bfloat16,
  chosen by `params.to`. An operation entry has one `error_model` with one
  `(u, eta)` [source: eca.engine 3, 5], and a coordinator finds the entry by
  op name only (`EngineSession.op_entry`), so three entries for one op would
  be ambiguous.
- **What was done.** One entry stating the componentwise largest constants
  over the targets, `u = 2^-8` (bfloat16) and `eta = 2^-25` (binary16), which
  bound every target's `u_t|y| + eta_t` [reasoned; test_descriptor_valid_and_matches_generator
  checks the inequalities]. Each output's attached bound uses its own
  target's constants; the per-target constants are in `advisory`.
- **Consequence.** A planner that reads the descriptor overestimates a
  binary32 conversion's error by 2^16 (relative) and 2^125 (absolute
  underflow term).
- **Proposal.** Error models keyed by output representation
  (`"error_model": {"by_output_repr": {"f32": {...}, "f16": {...}}}`), or
  several entries per op distinguished by a must-understand parameter value,
  which needs F-LB9's per-op `params` schema first.

## F-D2. A verifier cannot state exact arithmetic (eca.verifier 2, `precision`)

- **Issue.** `precision.u` must be `> 0` (schema `exclusiveMinimum: 0`)
  [source: verifier-interface/schema.json]. `exact-recompute`'s exact path
  does no rounding at all except one final, upward rounding of the error
  magnitude, so its `u` is 0.
- **What was done.** `precision: {etype: "f64", u: 2^-53}`, true of the
  interval path and of the final rounding, and conservative for the exact
  path.
- **Consequence.** A policy choosing a verifier by `precision` (the reason the
  field exists, audit B4) cannot tell an exact check from a binary64 one.
- **Proposal.** Allow `u = 0` (`minimum: 0`) with `etype: "exact"`, or
  document that `u` bounds the largest rounding the check's statement depends on.

## F-D3. `seed+version` replay and BLAS reduction order (eca.engine 7; DESIGN.md 6)

- **Issue.** `seed+version` means "the inputs, the seed and the same
  `implementation.version`" [source: eca.engine 7]. digital64's matvec and
  matmul go through OpenBLAS (`DYNAMIC_ARCH`; Haswell kernels on this host
  [computed: numpy.show_config]), whose summation order depends on the kernel
  dispatched for the CPU and on the thread count. Neither is in
  `implementation.version`, which DESIGN.md fixes as `0.1.0+numpy<ver>`.
- **What was done.** The descriptor claims `seed+version` (DESIGN.md's
  decision) and says in `advisory.replay` that bit-identical replay holds on the same
  host, NumPy version, OpenBLAS kernel and thread count. Bit-identical outputs across
  fresh instances on this host were tested [computed: test_replay_bit_identical_across_fresh_instances].
  The LU solve uses no BLAS and is reproducible on any IEEE binary64 host
  [reasoned]. The error bound holds whatever the order (ieee-rn covers any
  order) [source: uncertainty 6.2].
- **Consequence.** A replay of a logged run on another host can differ in the
  last bits of matvec/matmul outputs while the log says `seed+version`
  suffices; `replay(log)` would then report a mismatch that is not a fault.
- **Proposal.** Either (a) `implementation_version()` includes the BLAS build,
  the dispatched core and the thread count (a session-lead change to
  `eca/contracts/descriptors.py`), or (b) eca.engine 7 adds that `seed+version`
  replay also needs the same platform when the engine says so (a
  `replay_scope: "host"` field), or (c) engines pin the order
  (OpenBLAS `OPENBLAS_CORETYPE` and one thread) at a performance cost.

## F-D4. `abs` with every magnitude 0 does not imply `exact` (uncertainty 5; eca.verifier 2 `certifies`)

- **Issue.** The stand-in declares `certifies.kind = "abs"` and reports abs.
  An abs bound whose magnitudes are all 0 says the error is 0, which is what
  `exact` says, but section 5 has no conversion from abs(0) to `exact` (C1 only
  goes from `exact`) [source: uncertainty 5, C1-C11], and `compose.implies`
  follows the table.
- **Consequence.** A claim of kind `exact` never passes exact-recompute, even
  when the verifier proves every local error is 0 and the inputs are exact
  (pinned by test_exact_claim_never_passes). Example: a binary16 to binary32
  conversion that an engine correctly claims `exact`.
- **Proposal.** A conversion "deterministic `abs` (or `rel`) with every
  magnitude 0 implies `exact`" in section 5; or let `certifies.kind` list the
  kinds a verifier may report, so the stand-in could report `exact` when it
  proves it.

## F-D5. A verifier returns an end-to-end bound; exact-recompute certifies a local error (eca.verifier 1; uncertainty 4, 6.1, 6.7)

- **Issue.** A verifier returns a value whose bound is about the reference
  of Definition 1.2, the end-to-end exact answer [source: eca.verifier 1,
  uncertainty 1]. exact-recompute proves something else: the local error
  `|y - f(val(inputs))|` (uncertainty 6.1's `lambda`), certified. To return a
  bound on the value it must compose that with the inputs' bounds, which are
  claims by the inputs' producers, and Rule 4.1 then sets the derivation to
  the weakest input's. eca.verifier 1 says the returned bound "MUST hold
  without relying on any claim by the producer"; whether claims by *upstream*
  producers may be relied on is not said.
- **What was done.** The most conservative reading: compose with the inputs'
  bounds as given (`compose.propagate`), so the derivation is
  min(certified, inputs) and an `unknown` input gives `unknown`; never use the
  candidate's own claim [computed: test_never_uses_the_candidates_claim,
  test_end_to_end_bound_holds_for_bounded_inputs,
  test_unknown_input_bound_gives_unknown].
- **Consequence.** (a) With claimed inputs, the certified local statement is
  lost in transit: the coordinator cannot keep "lambda certified" and
  recompose when the inputs are verified later (uncertainty 6.7, "verification
  resets the chain", wants exactly that). (b) `verdict = pass` against claimed
  inputs carries derivation `claimed`; a consumer that reads only the verdict
  over-trusts it.
- **Proposal.** Let a verifier also return the local error it established
  (a `BOUND` with `sense: "local"`, or an EVIDENCE record carrying lambda and
  its derivation), and state in eca.verifier 1 that input bounds are used as
  given with Rule 4.1 deciding the derivation.

## Already recorded elsewhere, also met here

- **F-LB5** (cost depends on engine state): digital64's solve caches LU by
  A's digest; the cost model states the miss.
- **F-LB6** (`factorization-export` has no mechanism): digital64 uses the same
  v0 convention as lowfloat (`params.export_factors`, extra outputs L, U,
  perm with bound `unknown`, not declared in `outputs`).
- **F-LB7** (binary64's eta is not a binary64 number): stated as `2^-1074`.
- **F-LB8** (no refusal message): `InputRefused(ValueError)`; the stand-in
  answers `unknown` + `fail` + `detail.reason` instead, which eca.verifier 1
  allows ("returns kind unknown").
- **F-LB9** (op parameters undeclared): `to`, `bound_gran`, `export_factors`.
- **eca.verifier 3** (independence as different lineage strings), superseded
  by D-ref-impl-01: the stand-in shares its lineage with every engine it
  checks, so draft.1 already says "not independent"; the derived verdict
  agrees under the governance default and adds that `producer-algorithm` is
  clear (modelled) [computed: test_independence_is_derived_not_declared].

## Not friction (recorded for the reconciliation)

- eca.verifier 2 says "a verifier is useful only if its cost is below the
  computation's"; exact-recompute is registered as "≥ the op's cost" [source:
  eca.verifier 4]. Its use here is the registry's own: small cases and testing
  other verifiers, until other sessions provide cheaper ones.
- The explicit overflow checks in digital64's kernels (`+inf` where the result
  is not finite) are redundant with BA64: an overflowed partial sum makes
  `gamma_n |A||x|` infinite too [reasoned; two mutation tests confirmed they
  are equivalent mutants]. They stay as documentation of the ieee-rn validity
  condition.

## F-D3, resolution in the review-fix pass (2026-12-02, finding EMU-3)

The review measured what F-D3 predicted: identical inputs gave other
matvec bits under `OPENBLAS_CORETYPE=Prescott` and `Sandybridge` than under
the default kernel, with the same `implementation.version` [measured: review
probe t_blas.py]. Of F-D3's options, (c) was taken in a form without a
performance pin: matvec and matmul no longer use BLAS. They sum binary64
products left to right with elementwise NumPy operations
(`canonical_matmul`), as the solve already did, so `seed+version` is true on
any IEEE binary64 host with the same NumPy [reasoned; computed on this host
under five OPENBLAS_CORETYPE / OPENBLAS_NUM_THREADS settings in subprocesses:
tests/test_review_emulators.py::test_emu3_matvec_matmul_bits_do_not_depend_on_blas_dispatch_or_threads].
`advisory.replay` and README "Replay" say so. The cost is a vehicle cost,
small next to the BA64 local error (cost_probe: 2048² matvec 206 ms vs
175 ms, 512³ matmul 1.39 s vs 1.56 s; one run [measured]). The contract gap
of F-D3 (b), a host-scoped replay class for engines that do use host-tuned
libraries, stays open.
