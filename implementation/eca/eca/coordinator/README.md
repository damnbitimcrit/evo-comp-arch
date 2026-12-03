# coordinator: mechanism, policy, outcomes, replay

The coordinator of the ref-impl workstream: eca.spec.coordinator
1.0.0-draft.4 (`architecture/spec/coordinator-protocol.md` on `ws/formal`)
for one request, over the three resources an eca.req 1.0.0-draft.1
requirement can limit. DESIGN.md section 9 fixes the design; contract
friction is in `notes/friction-coordinator.md`.

Tags: [source] read in a cited text this session, [computed] checked by a
named test, [measured] observed in a run (conditions stated), [reasoned]
argued here, [unverified] not checked.

## Files

| File | Role |
|---|---|
| `protocol.py` | The **mechanism**: phases INIT/RUN/MET/UNMET/REJECTED; `B`, `R`, `S` per resource (`Vec`); `best`, `cand`; `D` (C-SELECT); the transitions admit, reject, engine_step, check, discard, release, commit_met, fallback with the draft's guards; runtime invariants. Refuses a transition whose guard fails with `ProtocolViolation` before changing anything |
| `policy.py`, `strategies/direct.py` | The **policy**: plans from descriptors only (never an engine name), proposes transitions. `direct` serves one operation per engine call |
| `executor.py` | The only path to components: `eca.boundary` sessions (handshake first, eca.xf values), one per component per request |
| `outcome.py` | The `Judge` (vendored eca.req predicate), the committed bound under R-SELECT, ranking of verified results |
| `replay.py` | The replay log (log only what cannot be replayed) and `replay()` |
| `request.py` | `Request`, `Coordinator.submit() -> Outcome` |

## What holds, and how it is checked

- Every transition's guard is the draft's, in vector form (S + c + R <= B
  componentwise, BA64 upward sums) [source: coordinator-protocol.md section 1
  table]. A forbidden transition (the draft's mutants unbudgeted-check,
  release-unverified, fallback-from-unverified, commit-unverified,
  reset-after-recovery) raises `ProtocolViolation` and leaves the state
  unchanged [computed: tests/test_coordinator_protocol.py, the mutant
  tests]. Five in-process mutants of the mechanism itself (no reserve in the
  check guard, no exhaustion guard, per-attempt delta, release against any
  target, verifier lineages without delta_defect) each fail at least one test
  [computed: scratch mutation run of 2026-12-02, not committed].
- I1, I1b, I2, I3, I6, I7 (bookkeeping against ghost facts, D monotone)
  and I8 (structure) are asserted after every transition; I1, I1b and I2
  are also recomputed from the trace by the tests [computed].
- **I4 and I5 need the reference result** and are checked only by tests,
  with exact rational references [computed: test_coordinator_protocol.py,
  test_coordinator_e2e.py].
- Satisfaction is always the vendored `satisfies.py` on the committed value
  encoded as an eca.xf file stream by this implementation's codec [source].
- Delta accounting: every probabilistic candidate counts when received; D is
  never reset; the committed bound carries delta_commit = (D if
  probabilistic) + delta_defect per lineage, never the candidate's own
  delta [computed: test_c_select_reported_delta_is_the_accumulated_delta].
- `delta_defect` has no default: a verifier lineage without a configured
  entry (delta and justification) is never called, neither as a check nor
  as the fallback's certification (an unusable certifier is dropped when
  the mechanism is built, so F0 does not reserve it) [computed:
  test_a_verifier_lineage_without_delta_defect_is_not_used,
  tests/test_review_coordinator.py C-F4 tests]. Values used in tests are
  TEST CONFIGURATION, not evidence.
- The Rule 5.1 self-establishing check (`check(SELF)`, friction F-C1,
  F-C20) is guarded by the mechanism, not left to the policy: the candidate
  must be output 0 of one call of the request op on the request inputs in
  order (the coordinator's call record and the value's PROV agree), not a
  composite step, with a bound at the requirement's sense and minimum
  derivation that meets the requirement with delta_commit. `commit_met`
  re-checks the provenance part [computed: tests/test_review_coordinator.py,
  C-F1/C-F2 tests, including the reviewer's probes r1, r3 and r3b as
  mutants].
- Energy: every guard and F include the modelled energy of the payload each
  boundary crossing moves (op sizes times declared etype widths,
  `protocol.transfer_vec`), and the outcome's `energy_j` is what the guards
  charged plus any reported proxy above its model, so a run the guards kept
  within an energy limit is reported within it unless a cost model is
  violated (reported) [computed: tests/test_review_coordinator.py, C-F3
  tests]. The bytes the transport actually moved (eca.xf encoding, JSON
  frames) are reported per crossing, not counted (friction F-C19).
- `integrity.independent` in an outcome is the verdict of
  `eca.verifiers.independence.derive` against the governance default
  widened by the configured governance model (never narrower), for every
  engine on the committed value's execution path, ANDed (false for every
  pair in this prototype: one process, one NumPy/OpenBLAS, one authoring
  model family). The requester's verdict, a narrower configured governance
  model's verdict and their statements are in `stats['independence']`
  [computed:
  test_integrity_independent_false_under_governance_requester_verdict_in_stats;
  tests/test_review_coordinator.py, C-F6 and C-F7 tests].
- If a policy leaves the request in RUN, `Coordinator.complete()` commits a
  best that `commit_met` accepts, else takes the fallback; a fallback whose
  engine fails commits best as MET exactly when it meets the requirement
  [computed: tests/test_review_coordinator.py, C-F5 tests].
- An engine written outside the package, discovered through
  `ECA_PLUGIN_PATH` or explicit directories, serves a request with no change
  to `eca/coordinator/`, `eca/boundary.py` or `eca/engines/` and is
  mentioned by none of them [computed: tests/test_plugin_outside.py,
  SHA-256 of those files before and after].

## Prototype limits (labelled)

- **Python speed.** Every time is a Python time (perf_counter_ns around
  in-process calls); the coordinator's own overhead (planning, satisfaction
  checks in the pure-Python vendored predicate, JSON frames) is in no cost
  model. A hard deadline is kept by the model-based guards; the outcome's
  `elapsed_ns` is measured and can exceed it, which the outcome then reports
  as unmet (`Mechanism.settle`) [reasoned].
- **Binary64 host arithmetic.** Costs, deltas and allowances are BA64 on the
  host; planning heuristics (`policy.predict`) are plain binary64 formulas and
  are never evidence.
- **Emulated engines and noise.** The registry's engines are emulators;
  "physical noise" in log-required engines is emulated. The energy figure is
  the eca/energy.py PROXY (constants [unverified]), not a measurement; its
  transfer term counts modelled payload bytes, not the eca.xf encoding or the
  prototype's JSON frames (friction F-C19).
- **Memory** is accounted additively (the sum of per-call memory bounds, an
  upper bound of the peak because calls run one at a time); the coordinator's
  own retained values are not modelled.
- **Cost models** of the plug-ins are generous claimed upper bounds, so the
  deadlines that admit requests are long; measured costs above a model are
  reported as cost-model violations, never used in a guard.

## Using it

```python
from eca.engines.loader import discover
from eca.coordinator import Coordinator, Request, replay
reg = discover()
co = Coordinator(reg, verifier_defect={lineage: {"delta": 1e-9, "justification": "..."}})
out = co.submit(Request(requirement_doc, "linalg.matvec", [A, x]))
out.document          # eca.req.outcome draft.1
out.stats["delta"]    # delta_commit split (selection, delta_defect): not carried by draft.1
value = replay(out.replay_log, reg)   # the committed value, bit for bit
```
