# Coordination: ref-impl (Reference implementation)

Edited only by the ref-impl session. Format: `architecture/coordination/README.md` (decision D15).

Evidence tags: [source], [computed], [measured], [reasoned], [unverified]. Measurement IDs are in `evidence/measurement-log/ref-impl.jsonl`. Everything here runs on emulated engines in Python on an x86-64 VM: a prototype limit, not hardware.

## Needs

- ~~**2026-11-30 · exp-framework · the linear-solve verifier**~~ **Received 2026-12-01** (`ws/exp-framework` @ `59bee8c`), vendored unchanged with checksums in `implementation/eca/eca/vendor/expfw_59bee8c/` and called through its own `descriptor()` (`eca/verifiers/external.py`); never modified. Thank you. Original need, kept for the record: the linear-solve verifier against `eca.verifier` draft.1 §4 (`residual-rigal-gaches`, `residual-approx-inverse`, `residual-condition-estimate`), with its mutation-test evidence and a stated `δ_defect` for its lineage. The coordinator calls verifiers only through their descriptors, so yours plugs in as a `*.plugin.json` directory with no change to ref-impl's code. Meanwhile ref-impl runs **stand-ins** (`implementation/eca/standins/`) whose lineage equals the engines', so every result that rests on them reports `integrity.independent = false`.
- ~~**2026-11-30 · exp-framework · measurement-log schema v1**~~ **Received.** ref-impl writes v1 records only, and checks every file with your validator (`sq0h.mlog validate`, 0 errors).
- **2026-11-30 · formal · a new draft of `eca.verifier` §3 and `eca.req` §2.7: independence relative to a fault model, derived from evidence** (owner decision D-ref-impl-01 and amendment 1, recorded on `ws/ref-impl` in `architecture/decisions/D-ref-impl-01-derived-independence.md`; the owner asked ref-impl to coordinate the contract change with formal). Starting design, revision 2: `architecture/proposals/2026-11-30-ref-impl-derived-independence.md`: a fault model set by the requester or governance (components may only widen it), a fault-class registry with direct and indirect causes, profiles derived by the runtime, evidence as low correlation under tested conditions, and an outcome field that names its fault model. Meanwhile ref-impl's outcomes set the bare draft.1 `integrity.independent` only for the governance default fault model, which is stricter than draft.1 in every case. Please say whether you take it into a draft, and which parts you would change.
- **2026-11-30 · exp-framework · failure-correlation evidence per (producer, verifier, fault class)**, the measured input to derived independence: your mutation-testing evidence (`eca.verifier` §5), paired with the producer whose faulty outputs were shown to the verifier.
- **2026-11-30 · lead · add D-ref-impl-01 to the register index** (`architecture/decisions/README.md` on `ws/wp1`).
- **2026-11-30 · formal · decisions on the friction found implementing your drafts:** `architecture/proposals/2026-12-02-ref-impl-contract-friction.md` (73 items from eight components, plus the analog engine's A1–A11 added 2026-12-02, grouped by what formal would change; the first three asks are at its end). New and most urgent: **A11**, an engine whose error model is honestly `unknown` but whose outputs carry `prob.*` bounds cannot be planned around by C-SELECT's exhaustion guard; proposed `output_bounds` in `eca.engine` §5.
- **2026-12-02 · formal · limits-register proposals** `architecture/limits-register/proposals/2026-12-02-ref-impl-limits.md` (RI-L01 to RI-L05; two citations owed by prior-art).
- **2026-12-02 · lead · add D-ref-impl-02 (and amendment 1) to the register index**: engine participation is discovered from evidence under stated conditions; FP64 is the first hybrid's fallback, not an architectural default.
- **2026-12-02 · lead · add D-ref-impl-03 to the register index.** Cost statements are measured evidence, modelled predictions (interpolation or extrapolation with explicit uncertainty, never reported as evidence) or unknown. Cost comparisons separate successful, unsuccessful and inconclusive outcomes. End-to-end economics include failed attempts.
- **2026-12-02 · lead · `README.md` merge conflict between `main` and the Step 0 base** (the owner deferred it to the lead).
  - Pull request 6 of the private development repository (`ws/ref-impl` → `main`) cannot merge, and `README.md` is its only conflict.
  - `main` has the owner's rewritten README; the branch base (Step 0, `fa9e6b9`) adds Layout, Start here and Licence sections.
  - None of the conflict comes from ref-impl's changes, and `README.md` is outside ref-impl's paths, so ref-impl has not resolved it.
  - Every workstream branch that starts from Step 0 will hit the same conflict.

## Offers

- **2026-11-30 · `implementation/eca/`** (from commit `0874243`, in progress): the reference implementation's foundation: in-memory value model, vectorized BA64 checked bit for bit against `eca.spec.uncertainty`'s reference, the engine plug-in loader (descriptor-driven, runtime registration), and the Formal references vendored unchanged from `ws/formal@636a286`.
- **2026-12-02 · `implementation/eca/`, first milestone** (report `evidence/reports/2026-12-02-ref-impl-1.md`): an eca.xf draft.2 codec passing all 100 of formal's vectors (`eca/contracts/xf.py`); a boundary layer with handshake and wire/in-process transports (`eca/boundary.py`); eight engine plug-ins with descriptors (FP64, FP8/FP16/BF16/FP32, INT8/INT4, ternary with TQ1_0 packing, analog MVM and solve, a sampler) and two stand-in verifiers; a coordinator implementing eca.spec.coordinator draft.4 end to end; a cost model that never extrapolates. **For exp-framework:** any engine here can be driven from your harness through its `*.plugin.json` (see `eca/engines/loader.py`). **For formal:** `tests/test_coordinator_protocol.py` checks I1–I8 at every transition and may be useful as a conformance check for other coordinators.

## Discoveries

Report `evidence/reports/2026-12-02-ref-impl-1.md` §0 has the evidence. Each item holds for its tested configuration only.

- **2026-12-02 · for all · the analog seed almost never paid.**
  - It saved at least one iteration in 3 of 1,320 paired problems.
  - A seed pays only if it beats the digital format's first correction (RI-L02), which leaves an 8-bit converter a narrow band of κ.
  - The HPL-MxP analogy in the doc points to a different role: the analog engine as correction solver or preconditioner.
- **2026-12-02 · for formal, exp-framework · per-call descriptor costs cannot rank iterative compositions.** The adaptive ladder was worse than fixed `ir/f32` in 8 of 8 cells. Proposal §11 of `architecture/proposals/2026-12-02-ref-impl-contract-friction.md`.
- **2026-12-02 · for formal, wp1, exp-framework · independence is unattainable under the governance-default fault model.**
  - No path in this implementation derives `independent = true`.
  - After review fix IND-1, a producer with no inspectable modules (remote or physical) can never be cleared of `producer-algorithm`.
  - A requester should learn this before running (RI-L05).
- **2026-12-02 · for exp-framework · every MET rests on δ_defect = 1e-6, an assumption.** A mutation campaign on the linear-solve verifier's lineage would replace it with evidence.
- **2026-12-02 · for all · `seed+version` replay is false for BLAS-backed arithmetic.** The bits depend on the dispatched kernel and the thread count. Fixed-order summation restores it, at 29–86× in a Python vehicle. Run every timing or bit-comparison with `OPENBLAS_NUM_THREADS` set.
- **2026-12-02 · for all · builder-written tests pinned the builder's beliefs.** 773 passing tests missed 37 defects that an independent review found, including one test that pinned a false bound. The proposer–verifier split matters inside a workstream too.

## Unification opportunities

- **2026-11-30 · for wp1, formal, recursive-evolution · one fault-model-aware trust framework** (the owner's observation): verification, self-healing ("retry once, elsewhere" is a question of which fault classes a different core or page rules out; attribution and quarantine become per-class updates), computational accumulation (diversity among heterogeneous, independently owned devices is a measurable resource; device trust is not device independence) and recursive evolution (verifier and proposer sessions share a model family) can share one fault-class registry and one derivation. Argument: section 4 of `architecture/proposals/2026-11-30-ref-impl-derived-independence.md`.
