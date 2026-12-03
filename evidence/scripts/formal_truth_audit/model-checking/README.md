# Formal truth audit (D-formal-41): model-checking evidence

Target: the model-checking evidence for `architecture/spec/coordinator-protocol.md` (1.0.0-draft.4, unreleased)
and `architecture/spec/meta-architecture.md` (1.0.0-draft.3): `tla/CoordinatorProtocol.tla`,
`tla/TwoRequests.tla`, `tla/Lifecycle.tla`, `tla/run_tlc.py`, `coordinator/*.py`, `lifecycle/*.py`.
The audited files were unmodified in the working tree (`git status`) at commit `b89c4d6` ("WIP snapshot ...
unreviewed; not a release"). Audit written 2026-12-02 by an agent of the same model family as the authors.

Nothing outside this directory was edited. The repository's own scripts are imported read-only; the TLA+
modules are copied into `tla/` with an `Audit` suffix and the changes marked in their headers.

## Commands (run from the repository root; outputs are the `*.out` files next to each script)

| Script | What it tests | Output |
|---|---|---|
| `python3 evidence/scripts/formal_truth_audit/model-checking/validate.py` | `gexplore.py` (the audit's generalised copy of `explore.py`) reproduces explore.py's default sweep state for state and edge for edge, without and with faults | (stdout) 79,822 / 181,819 states, identical graphs |
| `.../exp1_nonmonotone_fallback_cost.py` | I1 against every fallback cost table over levels 0..3, values 1..4 | `exp1.out` |
| `.../exp2_inexact_fallback.py` | causes of UNMET in the default sweep; an inexact fallback (FB = 1) vs eca.req best_effort | `exp2.out` |
| `.../exp3_deadline_under_faults.py` | S <= B under fault injection, three release rules (open question 1) | `exp3.out` |
| `.../exp3b_deadline_sensitivity.py` | the same against the corrupt-seed cost constant (0, 1, 2) | `exp3b.out` |
| `.../exp4_rollback_coordinator_state.py` | a supervisor rollback of the coordinator's in-memory state: J and real deadline | `exp4.out` |
| `.../exp5_shared_time_deadlines.py` | two (and three) requests: MI1-MI3 vs wall-clock deadlines (eca.req 2.4) | `exp5.out` |
| `.../exp6_cost_assumptions.py` | engine-step overrun, fallback overrun of its `upper` model, zero-cost steps | `exp6.out` |
| `.../exp7_vacuity.py` | five useless coordinators through explore.py's checks and the committed pytest functions | `exp7.out` |
| `.../exp8_mutation_analysis.py --jobs 3` | 193 mechanical mutants of `explore.successors` | `exp8.out`, `exp8_mutants.json` |
| `.../exp9_delta_montecarlo.py` | Monte Carlo of P[wrong commit and delta <= t] <= t (n = 2,000,000 per policy) | `exp9.out` |
| `.../exp10_lifecycle.py` | lifecycle: M6's purpose, M2's text, M5's purpose; Python vs TLC count | `exp10.out` |
| `.../exp11_rho1_met_without_waiver.py` | rho = 1 MET outcomes vs owner decision D-formal-31 | `exp11.out` |
| `.../exp12_enlarged_ranges.py 400 --jobs 2` (and `2000`) | small-scope: random sample of a 118,800-set enlarged space, heterogeneous delta, two failures per run | `exp12_n400.out`, `exp12_n2000.out` |
| `python3 .../run_tlc_audit.py /path/to/tla2tools.jar` | TLC on the audit copies: useless coordinators; lifecycle intent properties | `run_tlc_audit.out` |

TLC: `tla2tools.jar` SHA-256 `df7cef5d37bcca879817424c001696e07fd094d68a72690449af3045fd972469` (the jar
`run_tlc.py` names), from this session's scratch directory. Python 3, numpy (exp9 only).

## Results (see the `.out` files; numbers below are copied from them)

Tags: `[computed]` = a script here, command above; `[source]` = quoted text with location; `[reasoned]`.
"Default sweep" = explore.py's 720 parameter sets (B 0..9, three cost sets, check cost 1..2, A 0..2,
CERT 0..1, DDEF 0..1). Every count below is a count of model parameter sets or states, not a probability of
anything in a real machine.

### Negative results

1. **I1 ("reserve first") holds only because both models choose a monotone fallback cost** `[computed: exp1]`.
   Of 256 fallback cost tables over levels 0..3 (values 1..4), the 35 monotone non-decreasing ones break no
   invariant and all 221 others break I1 (first violation: `admit -> engine(claim 0) -> check:accept` at B = 3
   for compute = {0:2, 1:1, 2:1, 3:1}). The text's check keeps any better candidate and its release sets
   R := F(best); neither states monotonicity nor guards the keep. A guard "keep only if F(cand) <= R" restores
   I1 for all 221 tables. `[source]` eca.engine SPEC.md sec 6: a cost model is "a polynomial in the op's size
   variables", so no contract field can express the seed-dependent F(x) the protocol's release needs, and its
   example is `"kind": "upper", "provenance": "claimed"`.
2. **The hard deadline does not survive a single failed bound, and open question 1's remedy does not help**
   `[computed: exp3, exp3b]`. Default sweep with one injected failure: S > B reachable in 160/720 sets with
   the protocol's release, 160/720 with "release only against a deterministic bound" (open question 1's
   proposal), and 160/720 with no release at all. 32 of those sets have A = 0 (no probabilistic candidate;
   the defective lineage alone does it): `(defective lineage) admit -> engine(claim 0, corrupt) -> check:accept
   -> fallback` gives S = 8 > B = 6. With only probabilistic failures (DDEF = 0): 64/360 for all three rules.
   Sensitivity to the models' constant "a corrupt seed costs compute(E0) + 2": with + 0, no release removes the
   overrun (0/360, 0/360), but det-only still overruns in 46/360 (DDEF = 0) and 96/360 (DDEF = 1), because
   `best` can turn probabilistic after a release against a deterministic one.
3. **The accounting assumes the coordinator's state is never rolled back** `[computed: exp4]`. One supervisor
   rollback of (R, S, cand, best, D) to the admission checkpoint, with real time and draws not rolled back:
   J fails in 96/720 sets (also when the rollback is allowed only right after a `check:reject`:
   `engine(prob, corrupt) -> check:reject -> ROLLBACK -> engine(prob, FAILS) -> check:accept -> commit:met`, a
   wrong MET reporting delta 1 after two draws), and the real deadline fails in 300/720. Control without
   rollback: 0/720.
4. **MI1-MI3 do not give wall-clock deadlines on a shared machine** `[computed: exp5]`. With TwoRequests'
   ranges (648 sets) MI1-MI3 never fail, yet a request commits after its deadline (eca.req 2.4: elapsed time
   since receipt) in 44 sets, 31 of them with both requests admitted at t = 0 and both reserves held:
   C = 6, B = (3, 3): `admit0 -> admit1 -> fallback1 -> fallback0`, request 0 commits at t = 6 > 3 with its own
   spend S0 = 3. Assumes the shared capacity is serial time.
5. **Useless coordinators pass every model check** `[computed: exp7, run_tlc_audit]`. reject-always,
   never-commit-met, never-engine, false-unmet and never-release: 0 failures in 1,440 explore.py runs each; TLC
   (MaxB = 7, with and without faults): NO ERROR for the first four. The committed pytest functions fail for
   them mostly through exact state-count pins (`test_draft4_is_a_conservative_extension_of_draft3`,
   `test_python_state_counts_equal_tlc`), which fail on any change, improvements included.
6. **The doc's "not always an exact" fallback and eca.req's best_effort are not exercised** `[computed: exp2]`.
   All 451 UNMET states of the default sweep are UNMET only because delta > A; none because the bound misses
   the requirement. explore.py's `compute`/`FB` hooks are never set by any sweep, test or TLC run (grep).
   With FB = 1, EREQ = 0: I1-I8 hold in all 720 sets, but a commit returns a worse bound than the verified best
   in 192 sets; in 130 states it is forced (A = 0, DDEF = 1: the fallback is the only terminal move).
7. **Cost honesty is assumed** `[computed: exp6]`. An engine step that spends one unit more than declared:
   I1b/I2/I8 fail in 300/720 sets. A fallback that exceeds its `upper` model by one unit: I2/I8 fail in 372/720.
   Steps of cost 0: cycles (no termination) in 396/720 sets while I1-I8 hold.
8. **rho = 1 is MET with delta 0 without a waiver** `[computed: exp11]`: 116 MET states reporting delta = 0
   in 36 of the 120 default-sweep sets with A = 0 and DDEF = 1 (uncertified fallback from the inputs, whose
   own implementation is outside the model). Owner decision D-formal-31 requires a WAIVED outcome and no zero
   default for delta_defect; 360 of the 720 default-sweep sets use DDEF = 0.
9. **Lifecycle** `[computed: exp10, run_tlc_audit]`. (a) The end state that sec 3 calls "no usable version at
   all" is reachable with M6 in force: `verify-pass(v1) -> adopt(v1) -> verify-pass(v2) -> adopt(v2) ->
   deprecate(v1) -> retire(v1) -> rollback(v2)` (24 states; TLC witness). (b) Both models' M2 omit Rejected,
   which the text includes; a mutant that makes abandoned versions unreadable survives both (Python 0
   violations; TLC NO ERROR, 1,408 states) and is caught by M2 as the text states it. (c) The default can be a
   revoked version while another Adopted, unrevoked one exists (18 states; TLC witness).

MUTATION_PLACEHOLDER

### Source and reasoned findings (no script; exact locations)

- **TLC-Python agreement shows that two encodings of one abstraction agree, not that either follows the text.**
  `[source]` coordinator-protocol.md line 269: "Each checker is evidence that the other's encoding of the
  protocol is faithful, which neither could show alone." Against it: CoordinatorProtocol.tla line 4 "Same
  abstraction as coordinator/explore.py"; both fix `Compute(e) == e + 1` (tla line 41, explore.py line 68), an
  exact fallback (explore.py line 69), and "corrupt seed costs compute(E0) + 2" (tla line 60, explore.py line
  111); line 123: the mutant `launder-on-check` survived "both checkers explored 1,457,983 states without
  error"; sec 1.1 rule 5: strategies S1 and S2 reached a wrong MET with delta 0 in both; the lifecycle M2
  omission of Rejected is in both (Lifecycle.tla line 73, explore_lifecycle.py line 104). Findings 1, 2, 6 and 9
  above are invisible to both encodings for the same reason.
- **Collaboration and in-flight checking are outside the protocol.** `[source]` line 53: the engine step
  requires "no pending candidate", so one engine runs at a time and checks happen between steps; sec 3 lists
  "engines whose candidate depends on best" as not modelled. The doc's "engines cooperate", "checks run in
  flight" and "Convergence is monitored as work proceeds" are therefore neither specified nor checked.
- **The models' fault model is one failure per run** (sec 2.1, `[reasoned]` there). exp12 found no
  counterexample with two failures, inside the abstraction.
- **Text inconsistencies the models cannot see** `[source]`/`[reasoned]`: the reject guard (line 52) "F0 > B
  (and, under on_unmet = reject, no plan can meet the requirement)" read as a conjunction leaves INIT with no
  enabled transition when on_unmet = reject, F0 > B and some plan could meet the requirement; neither model has
  on_unmet. The check row (line 54) says "D is unchanged" while rule 1 (line 70) adds a randomized check's
  delta to D with no exhaustion guard, and delta(c) (line 42) already includes that check's delta.

### Positive results (tried to break, could not)

- `gexplore.py` reproduces explore.py exactly (79,822 / 181,819 states, identical edges) `[computed: validate]`.
- TLC on the audit copy with no mutant: 92,628 states at MaxB = 7, as sec 4.1 states `[computed]`.
- Lifecycle: Python with TLC's ghost `rolled` added has exactly 1,408 states, TLC's count `[computed: exp10]`.
- Small-scope, inside the models' abstraction: random sample of 2,000 of 118,800 enlarged parameter sets (E0
  to 5, A to 4, CERT and DDEF to 2, heterogeneous delta units {1,2}, three-element cost sets, check cost to 3,
  B up to F0 + 7), 2.59 M states without faults, 9.03 M with one failure and 10.73 M with two failures per
  run: 0 violations, deadlocks or cycles `[computed: exp12]`. 0 of 2,000 bounds the fraction of violating sets
  in that space at about 3/2000 = 0.15% (95%, uniform over the space); it says nothing outside the abstraction.
- Three requests in the original explore_multi (C 0..9, budgets 0..4, CERT 0..1; 2,500 sets): no MI1-MI3
  violation, deadlock or cycle `[computed: exp5]`.
- Monte Carlo of the delta argument, n = 2,000,000 per policy, adversarial retry-until-it-looks-good with
  real-valued deltas (fixed 0.02, and adaptive {0.005, 0.02, 0.05}), A = 0.10: C-SELECT's
  P[wrong and delta <= t] is never significantly above t at any t tested. Where the bound is exact (t = delta,
  true value 0.02) the estimate is 0.02003, 95% Wilson [0.01983, 0.02022], which contains t. The per-attempt
  mutant is refuted (0.07909 [0.07871, 0.07946] at t = 0.02) `[computed: exp9]`. This tests one adversary class
  with independent failures, not the argument in general.
