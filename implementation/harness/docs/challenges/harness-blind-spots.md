# Challenge: what the exp-framework harness does not measure

- **Key:** `harness-blind-spots` · **Date:** 2026-12-02 · **Session:** exp-framework (research sub-agent, independent judge)
- **Status:** challenge report. Every change below is a **proposal, not decided**. Nothing here edits the harness, a decision, a record or the measurement log, and nothing was committed.
- **Scripts:** `implementation/harness/docs/challenges/harness-blind-spots/`. Run each from `implementation/harness` with `PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python3 docs/challenges/harness-blind-spots/<script>`. All runs are unlogged.

| script | what it measures | runtime |
|---|---|---|
| `clustering.py` | distinct inputs behind the mutation campaign's n | < 1 s |
| `resolution.py [trials] [n]` | slack (bound / true error) per method, how far "bad" mutants sit past the claim, where the dev instances lie | 5–20 s |
| `mutants.py [--trials 300] [--out f]` | 16 code mutants × 4 instruments (campaign, vectors, tests, independent oracle). `mutlib.py` and `_site/sitecustomize.py` support it | about 2 min |
| `spec_oracle.py` | formal's executable reference judged by the same independent oracle | about 1 s |
| `stale_census.py` | the logged false-alarm census, recomputed with today's code | about 5 s |
| `validator_probe.py [dir]` | planted invalid records against the measurement-log validator (scratch copy only) | about 2 s |
| `noise_probe.py` | null trip rate of the host-noise monitor, plus a co-runner test | about 12 s |
| `heldout_twin.py` | where a twin of the held-out distribution falls against the verifier's guards (the secret bundle is not read) | about 1 s |
| `claim_forms.py` | true backward claims that the verifier cannot confirm | < 1 s |

- **Sources read** (every `[source]` cites one of these):
  - the harness at `ws/exp-framework` HEAD `3117ced`;
  - the measurement log `evidence/measurement-log/exp-framework.jsonl` (132 records) and its schema `schema/v1.json`;
  - `evidence/reports/exp-framework-campaigns.md` and `2026-11-30-exp-framework-1.md`;
  - `architecture/coordination/exp-framework.md`;
  - `implementation/harness/CHANGELOG.md`;
  - `docs/reviews/evidence-campaign-design.md` and `dot2-adversarial.md`;
  - `docs/challenges/gate1-letter-vs-intent.md`;
  - `ws/formal` @ `09f4922`: `architecture/spec/uncertainty/reference.py` and `vectors.json`;
  - `ws/ref-impl` @ `19915b4`: `implementation/eca/eca/verifiers/independence.py`;
  - the design doc export (principles, "Guard against gaming the metric", "Check cheaply");
  - `git reflog` of `origin/ws/exp-framework`.
- **Tags:** `[source]` read and cited · `[measured]` ran it, command given · `[computed]` arithmetic or a script on stated inputs · `[reasoned]` argument given · `[unverified]` not checked.
- **Host caveat.** Other sessions ran on this 4-vCPU host throughout, with a 1-minute load average of 3.2–5.3. The correctness experiments (every count of unsound bounds, kills or records) are deterministic and unaffected. The noise and timing numbers in F9 are the numbers of a shared, loaded host.
- **Memory used** (from the project's memory notes, not from this session's sources):
  - the owner's rule that a zero count carries its one-sided bound, the distribution it holds for, and any clustering;
  - the four properties of a commitment (binding, timing, authorship, custody);
  - independence is derived per fault model, never declared;
  - vehicle costs are not limits;
  - confirmed is not mitigated.

## 0. Summary

The harness measures soundness well where its inputs put the verifier under stress: the backward routes, and gross mutants. Elsewhere it measures much less than its records suggest:
- **Forward-bound defects are invisible** to the mutation campaign unless they shrink the bound by more than 13% (approx-inverse route, n = 8), 68% (n = 32), or a factor of 11–15 (condition-estimate routes).
- **The input-uncertainty path is never exercised.** No campaign ever sets ε_A or ε_b.
- **Two planted defects pass every soundness check the harness has:** removing the modelled route's safety factor, and removing the 0.2.0 near-singular guard. They survive the campaign, the vectors and every soundness test. Only a tightness test and an output fingerprint catch them, and those two would fire on any behaviour change, a fix included.
- **The logged intervals count repeats as independent trials.** They are also attached to code that has since changed.
- **The validator and the "preregistration" certify form, not content.**

Cheap targeted inputs, judged by an independent exact oracle, close most of these gaps. Against them, today's verifier (0.2.1) and formal's reference were both sound. That is a positive result, bounded below.

| # | Blind spot | What it could change | Class |
|---|---|---|---|
| F1 | The mutation campaign's **resolution** on forward bounds is coarse:<br>- minimum slack 1.13 (ai, n=8), 1.68 (ai, n=32), 11.3 (ce, n=8), 15.0 (ce, n=32);<br>- θ ≤ 0.0055 and ε_A = ε_b = 0 on every trial.<br>`condition-safety-factor-1` and `singularity-guard-off` survive the campaign, the vectors and every soundness test. The full test suite catches them only through a tightness assertion and an output fingerprint. The oracle kills both by unsoundness (16/60, and a single case in 575) | The δ_defect evidence (D31) excludes only gross forward defects. "Killed 5 of 9" (M-0079) is a statement about gross defects | [measured] |
| F2 | **Clustering and census.**<br>- Each 3000-check false-alarm record is 60 distinct deterministic checks repeated 50 times.<br>- About 6000 "unsound" checks are 2612 (n=8) and 2774 (n=32) distinct inputs on 60 instances.<br>- `float32` mutants: 325 draws, 60 distinct.<br>- Miss ⊆ unsound for any sound verifier, so the miss records add nothing, and a route that fails everything (ce) scores a perfect miss rate | "≤ 5.0e-4" (register C4) becomes ≤ 1.1e-3 counted over distinct inputs, and ≤ 4.9e-2 counted over instances as clusters. The false-alarm intervals [0, 0.001] are a census of 60 instances | [measured] + [reasoned] |
| F3 | **Evidence is attached to code it was not measured on.**<br>- Every record is writer 0.1.x, while the code is 0.2.1.<br>- Today, ce2 at n=32 fails 12/60 true claims, against a logged 0/3000.<br>- The CHANGELOG's "re-run at 0.2.0 / 0.2.1" has no record.<br>- The register's C8 "verifier 0.2.0" ran before the 0.2.0 commit.<br>- The plug-in's descriptor says 0.1.1. ref-impl's derived profile hashes no sq0h file, so it cannot tell 0.1.1 from 0.2.1 or from a mutant | Any consumer pairing evidence to code by version (ref-impl rule 5) pairs the wrong ones | [measured] + [source] |
| F4 | The **measurement-log validator** accepted 17 of 17 planted defective records with no finding at all. Ten are false or inconsistent records. Among them:<br>- value ≠ successes/n;<br>- a CI inconsistent with (k, n);<br>- a 50% interval labelled 95%;<br>- `stopping: "not fixed in advance"`;<br>- a nonexistent commit;<br>- a wrong spec hash.<br>A deleted or duplicated record raised no error. An edited value raised one warning | "Nothing invalid enters the log" means "nothing schema-invalid" | [measured] |
| F5 | **Preregistration is a local commit made seconds before the run.**<br>- C4's records were written 7 s and 38 s after the commit. The commit was first pushed 4 minutes later.<br>- Unlogged dry runs and pilots preceded both C4 and C7.<br>- `attempts` is never written.<br>- `verifier_code_mutants --append` bypasses every runner guard.<br>- The commit check ignores data files.<br>- HEAD moved mid-run (0123–0132) | "Preregistered" in a record means "the code was committed", not "the plan preceded the data" | [measured: reflog] + [source] |
| F6 | **Shared specification.**<br>- The 15 vectors are 9 scalar primitives plus 6 functions on one 2×2 system. They test conformance, not truth.<br>- `no-outward-rounding` is killed only by conformance checks (the vectors and a bit-identity assertion), and the exact oracle found no unsound bound under it (0/400).<br>- formal's reference itself was sound on 598 targeted cases | The common-cause risk is smaller than feared for the classes tested, and untested elsewhere | [measured] |
| F7 | **Workloads.** The held-out set comes from the same public generator.<br>- The regimes where the verifier is stressed are chosen by the campaign, not by any workload: large θ, aligned errors, input uncertainty, near-singular systems.<br>- dev n=8 has no instance inside the modelled guard. No verifier campaign ran at n=128.<br>- The held-out set has never been revealed or used | Held-out evaluation cannot falsify F1 and F8 | [source] + [computed] |
| F8 | **Claim semantics.**<br>- True backward claims that split the residual differently fail: 60/60 with all of it on b, 60/60 with all of it on A.<br>- The derivation clause is tested only by unit tests.<br>- The plug-in takes input bounds without checking their provenance | The 0% false-alarm records hold for the one claim form the campaign chose | [measured] + [source] |
| F9 | **Noise monitor.**<br>- The drift check tripped on 23/200 empty blocks (11.5%, 95% CI [7.4%, 16.8%]).<br>- On this shared host the load check tripped on 200/200.<br>- A noisy verdict gates nothing.<br>- The co-runner test was inconclusive | Noisy flags carry no information on this host. That matters for C2's cost records; for C4 and C8 the counts are deterministic and the flag is irrelevant | [measured] |
| F10 | **Evidence campaign.** Already reviewed (F1–F13). Added here: no shared-method fault and no corrupted-claim channel are injected (both acknowledged in the source) | The self routes' independence and the pass-on-bad rates hold only for the injected channels | [source] |

## 1. Method

I read each instrument's code. For each one I asked: what input, defect or bias would pass it, and can that be shown cheaply?
- The mutation campaign's draws were **replayed exactly**: same seed scheme `SeedSequence(20261130, spawn_key=(point, rep))`, same mutation stream. The replay reproduces the logged per-kind trial counts in M-0122 and M-0132: flip-low 314, flip-high 281 … float32 325 at n=8, and flip-low 285 … at n=32 `[measured: clustering.py vs the records' tally]`.
- **Code mutants.** 16 mutants: the 9 of M-0079/0080, plus 7 new ones aimed at code that no campaign reaches.
- **Instruments.** Each mutant was run against four instruments:
  - the campaign (300 trials at n=8, 100 at n=32, binary64 and dot2);
  - formal's vectors;
  - the committed unit and review tests: 6 quick files for every mutant, plus the 3 slow files (`test_residual_dot2.py`, `test_linsolve_evidence.py`, `test_native_ba64.py`) for the six mutants the quick files miss. These run in a subprocess, with the mutant also applied inside the child processes that the DAZ tests spawn. A first version of the script missed those children and wrongly reported `fp-mode-probe-off` as a survivor;
  - an **independent oracle**: targeted inputs judged by an mpmath reference (with `reference_margin`) or by exact rational solves, never by formal's reference.
- **Oracle families.** Five families (definitions in the `mutants.py` docstring):
  - T1: producer R = R₀/2 or a float32 inverse, with an aligned error;
  - T2: input uncertainty ε_A, ε_b, plus an aligned ε_b-only variant;
  - T3: exact n ≤ 3 systems near the rounding floor;
  - T4: near-dependent systems, n = 2–6;
  - T5: the modelled routes with an aligned error on every dev n=8 instance.

## 2. Findings

### F1. The campaign cannot see forward-bound defects that are not gross, and never exercises the input-uncertainty or large-θ paths

**Claim.** A sound bound that a defect shrinks by a factor f becomes visibly unsound only on a trial whose slack (bound / true error) is below f. The campaign's smallest forward slack is large, so most plausible forward defects are invisible to it.

**Evidence** `[measured: resolution.py 3000 8 and 3000 32, verifier 0.2.1, the logged campaign's own draws]`. The table gives the minimum slack per route, and the fraction of mutant trials with slack below 2.

| route | producer results, n=8 | mutants, n=8 | mutants, n=32 | mutants with slack < 2 (n=8) |
|---|---|---|---|---|
| rg / rg2 (backward) | 6.48 / 1.000 | 1 + 2e-15 | 1 + 7e-15 | 97% / 100% |
| ai / ai2 | 17.3 / 1.37 | 1.135 / 1.133 | 1.68 / 1.67 | 1.6% / 1.7% |
| ce / ce2 (modelled) | 173 / 13.3 | 11.3 / 11.3 | 15.0 / 15.0 | 0% |

- The backward routes have full resolution: η is nearly exact once the residual is large. That is why `backward-eta-halved` and `drop-gamma` were killed.
- The forward routes do not. On every dev instance, θ = ‖I − RA‖ ≤ 0.0028 (n=8) and ≤ 0.0054 (n=32). So `drop-1/(1-θ)` and `theta-halved` change the bound by at most 0.55%, well inside a slack of at least 13%. They are invisible to the campaign by construction.
- The campaign calls `check` with ε_A = ε_b = 0 on every trial `[source: linsolve_mutation.measure]`. So `drop-epsA-term` and the new `drop-epsb-term` are the identity there: zero power by construction. The plug-in's input-bound conversion (n·ε for `max`, √n·ε for `l2`) is untested anywhere. No test passes an `abs` input bound `[source: tests/test_refimpl_plugin.py]`.
- **The "bad" results are gross** `[measured]`:
  - n=8: median error/claim 1.3e6; 52.6% above 1e6; only 3.8% within (1, 10];
  - n=32: median 1.2e5; 12.2% within (1, 10].

Kill matrix `[measured: mutants.py --trials 300; deterministic given its seeds]`. ✓ = killed. Oracle counts are unsound/total.

| mutant | campaign | vectors | tests (6 quick files) | slow test files¹ | oracle | note |
|---|---|---|---|---|---|---|
| drop-gamma-rounding-term | ✓ | ✓ V21 | ✓ | not run | ✓ T3 86/400 | |
| drop-1/(1−θ) | – | ✓ V23 | ✓ `test_carried_R…` (monotonicity) | not run | ✓ T1 76/108 | |
| drop-epsA-term | – | ✓ V24 | ✓ (amortized = single, consistency) | not run | ✓ T2 9/108 | |
| theta-halved | – | ✓ V22–23 | ✓ (monotonicity) | not run | ✓ T1 54/104 | |
| backward-eta-halved | ✓ | ✓ V25 | – | ✓ `test_residual_dot2::test_sound_on_dev_n8` (soundness; the dot2 backward slack is 1) | – | |
| verdict-inverted | ✓ | – | ✓ | not run | n/a | |
| residual-sign-error | ✓ | ✓ | ✓ | not run | – | |
| no-outward-rounding | – | ✓ V21–23 | – | ✓ `test_sigma_t_witness_row`, its **bit-identity** assertion | **0/400 (T3, exact)** | conformance kills only, see F6 |
| condition-safety-factor-0.1 | ✓ | n/a | – | ✓ `test_residual_dot2::test_sound_on_dev_n8` (soundness) | ✓ T5 60/60 | |
| **condition-safety-factor-1** (new) | **–** | n/a | **–** | ✓ 5 tests, none a soundness test: two tightness assertions (`test_model_claims_no_longer_false_alarm_on_dev_n8`, `test_claims_each_route_can_confirm`: "the binary64 ce route now passes true claims"), one design assertion that ce never passes a good answer, and the two `test_v1_outputs_are_unchanged` hash fingerprints | ✓ T5 16/60, T2 8/100 | removes the modelled route's whole margin |
| **singularity-guard-off** (new, undoes 0.2.0's F3 fix) | **–** | n/a | **–** | ✓ only the two `test_v1_outputs_are_unchanged` output **hash fingerprints** | ✓ T4 1/575 | a single case, under the oracle's seed 7 |
| drop-epsb-term (new) | – | ✓ V24 | – | ✓ `test_native_ba64::test_vector[V24]` (the same vector) | ✓ T2/T2b 54/100 | |
| derivation-clause-off (new) | – | – | ✓ `test_verdicts` | not run | n/a | |
| claim-compared-as-float (new, pre-0.2.1) | – | – | ✓ review V2 | not run | n/a | |
| input-domain-off (new, pre-0.2.0) | – | – | ✓ review V1 | not run | n/a | |
| fp-mode-probe-off (new) | – | – | ✓ review V4 (child process) | not run | n/a | |

¹ `tests/test_residual_dot2.py`, `test_linsolve_evidence.py` and `test_native_ba64.py`, run (about 40 s each) only on the six mutants the quick files miss: `mutants.py --slow-only NAME [--slow-only NAME …]`. The two survivors were also run without `-x`, to list every failure: `SQ0H_MUTANT=NAME PYTHONPATH=docs/challenges/harness-blind-spots/_site:. python3 -m pytest -q -p no:cacheprovider` on the same three files.

- The campaign kills 5 of the 16 mutants.
- Campaign, vectors and the 6 quick test files kill 14 of 16.
- With the slow test files, all 16 are killed. Not all kills are equal, though:
  - **Soundness kills** (a bound compared with the truth): drop-gamma, backward-eta-halved and safety-0.1, by the campaign or `test_sound_on_dev_n8`.
  - **Consistency and monotonicity kills**: drop-1/(1−θ), θ-halved, drop-ε_A.
  - **Comparator and domain kills**: verdict-inverted, derivation-clause-off, claim-compared-as-float, input-domain-off, fp-mode-probe-off.
  - **Conformance-only kills** (formal's vectors or bit-identity assertions): no-outward-rounding, and, among committed instruments, drop-ε_b.
  - **Kills only by tests that fire on any behaviour change:** `condition-safety-factor-1` and `singularity-guard-off`. The first trips assertions that the binary64 ce route "never passes a true claim", so it is caught because it made the route look *better*. A legitimate tightening would trip the same assertions. The second trips only output-hash fingerprints. **No committed soundness check sees either. The two guard the modelled route.**
- The baseline (verifier 0.2.1) was sound on every oracle family `[measured]`:
  - T1: 0/98 per route (one-sided 95% upper bound 0.030);
  - T2: 0/100 (0.030);
  - T3: 0/400 (0.0075);
  - T4: 0/263 accepted (0.011);
  - T5: 0/60 (0.049).

  Each bound holds for that family's generator only.

**What would refute it.** A campaign trial with forward slack below 1.01 on today's draws. Or a committed *soundness* test, one that compares a bound with the truth, that fails under `condition-safety-factor-1` or `singularity-guard-off`. Neither exists `[measured]`.

**Consequence.**
- The δ_defect evidence for the linear-solve lineage (D31; the descriptor's `advisory.delta_defect` points at the campaign records) supports only this statement: no defect that shrinks a forward bound by more than a factor of about 1.1–15 shows up on dev inputs.
- For the modelled route, the campaign cannot tell a safety factor of 10 from a factor of 1. Its smallest ce slack is 11.3, so every safety factor above about 0.9 looks the same to it.
- The 0.2.0 F3 fix is "confirmed, not mitigated" (D24) **and has no soundness regression test**. Only the v1 output fingerprint notices its removal.
- The coordination file says "Formal's bit-exact vectors killed the other four" `[source: architecture/coordination/exp-framework.md l.100]`. That omits that three of the four are also killed by spec-independent unit tests. Those tests are consistency and monotonicity checks (a carried R = R₀/2 must not tighten the bound; amortized and single checks must agree), not soundness checks, but they do not depend on formal's reference. The omission understates the harness. The reverse error is worse: one would conclude that the campaign plus the vectors were sufficient, when the soundness of two guards of the modelled route is untested.

**Settle it.**
- Add T1, T2b, T4 and T5 as committed tests or campaign arms: aligned-error candidates, producer R with θ ∈ [0.1, 0.9], nonzero ε_A and ε_b, and a near-dependent family.
- Report the per-route minimum slack next to every zero-unsound record.
- Re-run `mutants.py` as the acceptance test. Cost: about 2 CPU-minutes.
- Turn the guards' fingerprint and tightness tests into soundness tests. T4 and T5 judge the bound against the exact error, so they keep working when the route legitimately gets tighter.

### F2. The intervals count repeats as independent trials, and the miss rate measures nothing new

**Claim.** The good arm of `linsolve_mutation.measure` checks `case["xg"]`, which is fixed per instance, with a deterministic verifier. Each "3000-trial" false-alarm rate is therefore a census of 60 instances. The unsound rates pool about 3000 such repeats with mutants clustered on the same 60 (A, b).

**Evidence** `[measured: clustering.py]`.

| | n=8 | n=32 |
|---|---|---|
| distinct producer results in the 3000 good checks | 60 (each about 50×) | 60 |
| distinct mutated results in 3000 bad checks | 2552 | 2714 |
| `float32` draws → distinct | 325 → 60 | 298 → 60 |
| `flip-sign` / `zero` draws → distinct | 298 → 225 / 329 → 252 | 270 → 254 / 310 → 280 |
| CP 95% upper bound for 0 false alarms: as logged (n=3000) → over distinct inputs | 0.0010 → **0.049** | same |
| CP 95% upper bound for 0 unsound: as logged (n≈6000) → distinct inputs → instances as clusters | 0.0005 → 0.0011 → **0.049** | 0.0005 → 0.0011 → 0.049 |

- **Miss ⊆ unsound** `[reasoned from linsolve_mutation.measure and linsolve._verdict]`. A trial counts as a miss only when the claim is false (err > claim + margin) and the verdict is `pass`, which means bound ≤ claim. So bound < err − margin, which is an unsound event. The backward case is analogous.
  - A sound verifier therefore has a miss rate of 0 identically.
  - So does a verifier that always says `fail`: ce has a false-alarm rate of 3000/3000, and its records M-0068 and M-0077 still log a miss rate of 0.0 [0, 0.0012].
  - The miss outputs add information only about defects in the comparator, such as `verdict-inverted`. A unit test already covers that.

**What would refute it.**
- A nondeterministic verifier. It is deterministic with one thread, and the replay reproduced the logged tallies.
- A reading under which the estimand is the 60-instance population with mutation randomness only. Then the false-alarm "interval" is simply the census value, and an interval adds nothing.

**Consequence.**
- These statements claim about 2× (over distinct inputs) to about 100× (over instances) more precision than the data support:
  - register C4, "0 unsound in about 5,990 checks per n (≤ 5.0e-4)";
  - coordination, "failed every true model claim: 3000 of 3000";
  - report 1, "≤ 0.15%" (from the evidence campaign, also on 60 instances).
- `docs/amortized-and-probabilistic.md` §"At a realistic δ" already states its own clustering. The evidence-trust proposal states that its intervals "cover that instance set". The mutation-campaign records state neither.

**Settle it.** Re-emit these rates with the unit of analysis declared. Use either a census of instances, or distinct inputs with a cluster bootstrap over instances (as the evidence-campaign review did for its one nonzero rate). Drop the miss outputs, or report them only next to the false-alarm rate. Cost: re-analysis only.

### F3. Logged evidence describes older code, and nothing in the chain notices

**Evidence.**
- Every record has `writer.version` 0.1.0 or 0.1.1. Records `0113`–`0132` have environment commit `85da22e`, which is an ancestor of the 0.2.0 commit `4f5797a`. At `85da22e`, `linsolve.py` had neither `SINGULARITY_LIMIT` nor `exact_f64` `[measured: git show]`.
  - The register's C8 says "Mutation campaign, dot2 methods, verifier 0.2.0 … superseded in part: ran before the 0.2.0 → 0.2.1 soundness fixes" `[source: exp-framework-campaigns.md]`. "0.2.0" may name the release that introduced the dot2 methods. The precise defect is that the 0.2.0 fixes themselves were missing too: the input-domain check, the bit-exact probes and the near-singular guard.
  - The CHANGELOG's 0.2.0 row has, in its Re-run column, "Mutation campaigns (binary64, dot2), code mutants and the evidence campaign, re-run at 0.2.0". Its 0.2.1 row has "Same campaigns as 0.2.0, run at 0.2.1" `[source: CHANGELOG.md l.9–10]`. Read as a statement of what was done, the log contradicts it. Read as a plan, the workstream rule in the CHANGELOG's own line 3 ("every verifier change gets … a re-run against past results") is unmet. Either way, no record at 0.2.x exists.
  - The register's C11 states the truth: the runs used versions with known defects.
- **Today's code changes a logged conclusion** `[measured: stale_census.py]`. ce2 at n=32 now fails **12/60** true model claims: the 0.2.0 guard refuses them. Record M-0129 says 0.0 with 95% CI [0, 0.0012]. The other 11 route × n cells reproduce their logged census values: 0/60, or 60/60 for ce.
- **The plug-in** `[measured: derive_profile on plugins/sq0h-linsolve]`:
  - `descriptor.json` declares implementation version **0.1.1**; the code is 0.2.1;
  - ref-impl's derived profile copies that version;
  - its `library` atom is `sq0h==unknown`, and its `module` atoms hash only the adapter `plugin:verifier.py`, not `sq0h/verifiers/linsolve.py` or `sq0h/ba64.py`. So the profile is identical for 0.1.1, for 0.2.1 and for any of the 16 mutants above;
  - scipy is missing (already a strict xfail in `tests/test_refimpl_plugin.py`).
- The descriptor's `advisory.delta_defect` points to "mutation campaign records" `[source]`, which are clustered (F2), coarse (F1) and measured on code at 0.1.1.
- **HEAD moved during a run.** Records 0123–0132 carry environment commit `85da22e` and writer commit `518f686`. The WIP snapshot `518f686` committed the log lines of the run's first half while the run was going `[measured: log + git log]`. The loaded modules did not change in that commit, so these records are unaffected. Nothing in the runner would have noticed if they had.

**What would refute it.** Records at 0.2.1 for the campaigns. Or a profile that hashes the verifier core. Neither exists.

**Consequence.**
- ref-impl's rule 5 pairs measured evidence with a component by "tested conditions (versions, …) match the present ones" `[source: independence.py docstring]`. With a declared, stale version and no core hash, that pairing is satisfied by mismatched code. This is the self-declaration that D-ref-impl-01 forbids, re-entering through the version field.
- It is **confirmed, not mitigated**.

**Settle it.**
- Derive the version and core hashes from the loaded modules, not from the descriptor.
- Make the runner write the hash of every loaded module into each record.
- Re-run C4 and C8 at 0.2.1 (C4 at n=8 takes under 1 minute).

### F4. The measurement-log validator checks shape, not consistency

**Evidence** `[measured: validator_probe.py on a copy of M-0115]`. Each of 17 single-defect variants produced **no finding at any level**; the unmodified control produced none either.

The plainest letter-versus-intent defect: the stopping rule is enforced by searching for the substring "fixed" `[source: validate.py]`. So `stopping: "not fixed in advance"` and `"optional stopping, fixed after peeking"` both pass the check that exists to reject them.

The other variants fall into two groups.

**False or internally inconsistent records** (each should be an error):
- value 0 with `successes` 50 of 5970;
- `hi` = 1e-9 for k = 0, n = 5970 (not the Clopper–Pearson bound for those counts);
- `stats.n` ≠ `uncertainty.n`;
- a 50% interval labelled 0.95;
- a nonexistent `sq0_commit`;
- a preregistration commit ≠ `sq0_commit`;
- `spec_sha256` of another file;
- `worktree_dirty: true` under a preregistration. Records 0081–0132 actually carry this flag while their plan note says "committed";
- `command: "true"`;
- `sides` inconsistent with the bound.

**Quality signals with no warning** (arguably warnings, not errors):
- a `noisy` verdict;
- class `computed` for a sampled rate;
- writer and harness versions disagreeing;
- a recorded pin mismatch;
- a 1999 date.

On a scratch copy of the whole log:
- deleting M-0067 (the 1.0 false-alarm rate): 0 errors;
- duplicating a run: 0 errors;
- editing 0067's value from 1.0 to 0.0: 0 errors, one extra warning (`value-outside-ci`).

**What would refute it.** A validator rule that recomputes CIs from counts, or checks commits against git.

**Consequence.**
- The writer's "nothing invalid enters the log" holds only for schema validity.
- The log's integrity rests on git history. Under the owner's rule on unkeyed digests, that history gives timing evidence, not authenticity.
- An unfavorable record can be dropped, or a run repeated until it is favorable, without any validator signal.

**Settle it.** Proposed rules:
- recompute value and CI from `stats.successes` and `n`, using the named method;
- check `stats.n` against `uncertainty.n`;
- check that `stopping` has a value from an enumerated list;
- error on `worktree_dirty: true` under a preregistration;
- resolve commits and the spec hash with `git cat-file`;
- per plan id and point, warn on more than one run, and require `attempts`;
- add a hash chain, or a pushed signed tag per append.

### F5. "Preregistration" is a local commit made seconds before the run, after unlogged looks

**Evidence** `[measured: git reflog of origin/ws/exp-framework; record times]`. The reflog is a local record that the author controls. It is weaker timing evidence than GitHub's push events or a signed timestamp, and is used here only to show the order of events as this clone recorded them.

| campaign | prereg. commit (time) | records written | first push containing it |
|---|---|---|---|
| C4 | `f917cb0` 07:10:28 | 07:10:35 (n=8), 07:11:06 (n=32) | 07:14:31 (`e866a89`): **after** |
| C7 | `5ac9a1d` 17:18:48 | 17:19:02 (n=8), 17:19:56 (n=32) | 17:19:21 (`94b5870`): after n=8, before n=32 |
| C8 | `85da22e` 17:21:01 | 17:21:18, 17:22:11 | 17:21:03: 15 s before |

The records say `"published": false`, which is accurate `[source]`. What the runner does and does not do:
- **Dry runs.** `--dry-run` prints every result and leaves no trace `[source: run.py]`. The register lists a withdrawn dry-run design (C3) and unlogged pilots of the same campaigns (C10, 500/n and 300/n) `[source: campaigns register]`.
- **Attempts.** The runner never writes the schema's `attempts` block `[source: run.py; schema v1]`.
- **Seeds.** Every mutation campaign uses seed 20261130 `[source: specs]`, so each re-run repeats the same draws.
- **Code-mutant records.** `verifier_code_mutants --append` writes records 0079 and 0080 with no tree check, no plan and no noise block `[source]`.
- **Commit check.** The runner's committed-files check covers Python modules in `sys.modules` plus the spec only `[source: hostinfo.loaded_repo_files]`. Data opened with `open()`, and the gitignored native library `sq0h/native/build/libba64_native.so` (no logged campaign uses it yet), are not covered.

**Consequence.** In the terms of the owner's four properties:
- the record shows **binding** of the code that ran: the commit exists;
- it does not show **timing** relative to the data: the plan was not published first, and earlier looks are not recorded.

So "preregistered" should be read as "reproducible", not as "the analysis was fixed before results were seen". Forking paths remain open:
- the claim model, chosen after C3's dry run;
- the uniform class weights;
- the mutation mix;
- the trial count;
- the seed.

**What would refute it.** A push, or an external timestamp, of each spec before its first look, dry runs included, with the log of attempts.

**Settle it.**
- The runner refuses to log unless the spec's commit is an ancestor of the remote branch.
- `--dry-run` appends an `attempts` entry to a side log.
- Seeds are derived from the published commit hash.

### F6. The shared specification: the vectors test conformance, and the spec held up where tested

**Evidence.**
- The "15 linear-solve conformance vectors" (report 1 l.19; coordination l.96) are V01–V09, nine scalar BA64 primitives, and V20–V25, six linear-solve functions all evaluated **on the same 2×2 system** `[source: tests/vectors/uncertainty-vectors.json, identical to ws/formal @ 09f4922]`.
- M-0080's note, "vectors kill marginal ones … at a few points", describes one point.
- Among the committed instruments, two mutants are killed only by the vectors:
  - `drop-epsb-term`, which the independent oracle also kills (T2/T2b 54/100);
  - `no-outward-rounding`, which it does not. The exact oracle found **0/400** unsound bounds under it, with aligned errors near the rounding floor (T3). That is consistent with the γ term's slack of (n+1)u exceeding the total round-to-nearest loss `[reasoned]`. The vectors kill it because the bits differ, which is not soundness power.
- **formal's executable reference itself**, run on the oracle families, was sound `[measured: spec_oracle.py]`:
  - T1: 0/98;
  - T2/T2b: 0/100;
  - T3: 0/400.

**Consequence.**
- The feared common cause (formal's reference → vectors → sq0h → "conformant") is real by construction.
- For producer R, input uncertainty and the rounding floor it is now bounded by an independent oracle, in sq0h's verifier and in formal's reference alike.
- It remains **untested** for anything the families do not reach. ref-impl's `eca/core/compose.py` implements the same Theorem 6.1/6.2 functions from the same spec `[source]`, so a spec-level error there would be shared by a ref-impl producer's claim and by this verifier.
- ref-impl's profile does list `uncertainty§7` as a specification atom `[measured]`, so the derivation records this shared cause. That is correct.

**What would refute it.**
- That the vectors are conformance-only would be refuted by a mutant that preserves the bits on V20–V25 but is unsound, and that the vectors nevertheless kill. That cannot happen by construction.
- The positive part ("the spec held up") would be refuted by an oracle family that finds an unsound reference bound.

**Settle it.**
- A proof review of Theorems 6.1 and 6.2 as instantiated in BA64, by a reviewer who did not write either implementation.
- Commit `spec_oracle.py`'s families as a test that runs formal's reference against the independent oracle, so that a spec revision cannot pass the vectors alone.
- Extend the vectors to several points per function, including one with θ near 1/2 and one with ε_A, ε_b > 0.

### F7. The workload sets cannot falsify F1, and the held-out set has never been used

**Evidence.**
- linsys-dev-v1 and linsys-heldout-v1 share the generator, the classes and b = A x₀ `[source: sets.py, linsys.py]`. Only the seed, the κ values and the scaling are hidden. The commitment protects against tuning to instances, not to the distribution.
- The regimes that expose verifier defects (F1) are **campaign choices, not workload properties**:
  - candidate structure (aligned errors);
  - producer R;
  - ε_A and ε_b;
  - near-dependent rows.

  A held-out run of today's campaign would therefore have the same blind spots.
- dev n=8 has 0 instances in the modelled guard's refusal region; n=32 has 12, n=128 has 18 `[computed: heldout_twin.py]`. No verifier campaign ran at n=128.
- No `reveals.jsonl` exists, so no verifier result uses held-out data `[source]`.
- A twin drawn from the held-out set's public distribution (κ log-uniform in [10, 10¹³]) put 59/420 instances at rcond < 1e-13, against 11/180 on dev `[computed; depends on the twin's own κ draw]`.

**What would refute it.** A held-out family whose hidden parameters include candidate structure, R quality or ε regimes. Or a verifier result computed on revealed held-out data. Neither exists `[source: sets.py; evidence/workloads/heldout/]`.

**Consequence.** The design doc's defense against gaming the metric ("independent verifiers and held-out workloads the proposer never sees") is, for the verifier, a defense against instance-level overfitting only.

**Settle it.** Hidden *adversarial* families, committed like the held-out seed: hidden near-dependent structures, hidden R-quality levels, hidden ε regimes.

### F8. Claim semantics: true claims in another form fail, and inputs' bounds are taken on trust

**Evidence.**
- **Backward claims of another form fail** `[measured: claim_forms.py]`. On all 60 dev n=8 producer results:
  - a true backward claim with all of the residual on b, (0, 1.01·‖r‖), **failed 60/60**;
  - all of it on A, (1.01·‖r‖/‖x‖, 0), failed 60/60;
  - the proportional claim at 1.01× the verifier's own bound passed 60/60.

  The verdict compares (ε_A, ε_b) componentwise with (η‖A‖, η‖b‖) `[source: _verdict]`. The Rigal–Gaches truth condition is ‖r‖ ≤ ε_A‖x‖ + ε_b. So the campaign's 0% false alarms for rg hold for the proportional form the campaign chose. The plug-in passes any two-element backward bound `[source: plugins/…/verifier.py _claim]`.
- **Derivation.** Campaign claims never set `derivation`, so it defaults to `claimed`, rank 0. The derivation clause is exercised only by `test_verdicts`, which kills `derivation-clause-off` `[measured]`.
- **Input bounds.** The plug-in takes ε_A and ε_b from `req.inputs[i].bound` without checking those inputs' provenance against the candidate's producer `[source]`. The core's docstring says input bounds come "never from the producer of x" `[source: linsolve.py l.22]`, a requirement no code enforces. A producer that also supplies A labelled `exact` after rounding it gets a statement about the rounded problem `[reasoned]`.
- **"Never relies on a claim by the producer."** `linsolve.py` l.13 is true of the claim. It is not true of producer **evidence**: the `ce` route's bound with producer LU becomes unsound under corrupted factors (evidence campaign, M-0082: 3.8%) `[source]`.

**What would refute it.**
- For the claim forms: a contract text (eca.verifier SPEC.md) that defines backward claims as proportional only. Then the failures are by design, and the defect is that neither the descriptor nor the campaign says so.
- For the input bounds: a ref-impl check, upstream of the plug-in, that ties `inputs[i].bound` to a producer other than the candidate's.

**Consequence.**
- The campaign's false-alarm rate for rg (0/60 producer results) holds only for the proportional form. For other true forms it is 60/60. That is a loss of availability, not of soundness.
- A producer that controls the inputs' bound labels controls which problem the forward statement is about.
- The derivation clause is protected by one unit test.

**Settle it.** Either:
- (a) define backward verdicts by the truth condition ‖r̂‖-bound ≤ ε_A‖x‖ + ε_b, which is cheap and exact in BA64; or
- (b) state in the descriptor that only proportional backward claims can pass.

Also add a provenance check on input bounds to the plug-in.

### F9. The noise monitor: high null trip rate, no gating, and little power where it would matter

**Evidence** `[measured: noise_probe.py --null 200 --blocks 6 --reps 60; load average 3.5 at start, 3.2 at end]`.
- **Null.** The drift check tripped on 23/200 empty blocks: 11.5%, 95% CP [7.4%, 16.8%]. The median |drift| was 2.3% and the 95th percentile 22%. This matches register C9's "about 1 in 8".
- **Load.** The load check (1-minute load > 0.75 × 4 vCPUs) tripped on **200/200**, because other sessions share this host. **Every block run on this host is "noisy".**
- **Gating.** A noisy verdict gates nothing. The noisy records 0037–0044, 0053–0060, 0061–0069 and 0123–0132 were logged and used `[source: run.py, log]`.
- **Trend check.** It runs only on the first output named `t_*` `[source]`.
- **Co-runner test.** A same-core busy loop present throughout the block left the drift at ≤ 2.8% (0/6 drift trips). The test is **confounded**: the "none" arm was itself slower and drift-tripped on this loaded host, and the median of 1-ms solves is insensitive to time-slicing. So this run is not evidence either way about the monitor's power.

**Consequence.**
- For proportions (C4, C8) the flag is irrelevant: deterministic counts.
- For cost records the flag carries no information on a shared host.
- The before/after drift design cannot see interference that is constant across the block `[reasoned]`.

**What would refute it.**
- A dedicated-host null with a drift-trip rate near the nominal level.
- A co-runner test in which a constant interferer trips the monitor.

Either would make the flag informative, but neither changes the fact that it gates nothing.

**Settle it.**
- Run the null and the co-runner arms on a dedicated host.
- Set the threshold from the null's 95th percentile.
- Gate cost records on `quiet`, or report them as noisy with a stated widening.

### F10. Evidence campaign: two fault channels are not injected

**Claim.** The design review covers this campaign: `docs/reviews/evidence-campaign-design.md` F1–F13. Two gaps remain that neither the review nor this report measured, both acknowledged in the source `[source: linsolve_evidence.py docstring]`:
- no shared-method fault is injected (a getrf or dgecon defect, pivot growth). So the self routes' zeros say nothing about faults in the method that producer and verifier both run;
- the corrupted-**claim** channel is not injected. In it, a faulty producer derives its claim from its corrupted state, rather than from the fault-free model.

**Evidence.** The docstring says both, in so many words: "no shared-method fault … is injected", and "A faulty producer could also derive its claim from its corrupted state; that channel is not injected".

**What would refute it.** A logged arm with either channel.

**Consequence.**
- The self routes' independence from the producer is established only against faults injected after the shared factorization.
- Pass-on-bad rates under faults whose claims track the fault are unknown. These are the realistic case for a silently corrupted engine whose error model reads its own state.

**Settle it.**
- A shared-method arm: perturb the LAPACK call both sides make, e.g. through a wrapped `lu_factor` returning factors of A + E, applied to producer and self route alike.
- A claim-from-corrupted-state arm: claim = 2 n u κ̂ ‖x̂‖ computed from the corrupted factors.

Both arms cost about as much as v2 itself.

## 3. Overclaim audit

Grep over the consumer-facing texts. The files:
- the two exp-framework reports and the campaign register;
- the CHANGELOG;
- `docs/*.md`;
- the coordination file;
- the three exp-framework proposals;
- the plug-in descriptor;
- `linsolve.py`'s docstring;
- `gate1/README.md`;
- the workloads and measurement-log READMEs;
- the limits-register proposal (X1, X2);
- the five D-exp-framework decisions.

`docs/reviews/` was not grepped: the reviews are the critics, not the claims.

Hits: "never" 59, "always" 1, "0 " 73 (raw; I read the zero-count lines among them), "verified" 44, "certified" 88, for **265 hits in 21 files**. I read every never/always/verified line and every zero-count line. Most "certified" hits name a derivation label. Most "never" hits state design rules, or proof claims already tagged `[reasoned]` with their conditions.

These fail or need qualification:

| Text | Says | Against the evidence |
|---|---|---|
| `implementation/harness/CHANGELOG.md` l.9–10 | 0.2.0: campaigns "re-run at 0.2.0"; 0.2.1: "run at 0.2.1" | No record at 0.2.x (F3). Read as done, it is contradicted by the log and by register C11. Read as a plan, the rule on its line 3 is unmet |
| `evidence/reports/exp-framework-campaigns.md` C8 | "verifier 0.2.0 … ran before the 0.2.0 → 0.2.1 soundness fixes" | Ran at `85da22e`, before the 0.2.0 commit, so the 0.2.0 fixes were missing too; the records say 0.1.1 (F3) |
| `architecture/limits-register/proposals/2026-11-30-exp-framework-entries.md` X2, Evidence row | "see `evidence/reports/2026-11-30-exp-framework-1.md` §3 for which planted defects the campaign detects and which it misses" | Report 1 has no §3 and lists the code-mutant check as "written, not run". The pointer dangles. X2's rule of three assumes "n independent trials", which the campaign's trials are not (F2). X2's thesis itself (silence bounds only detectable defects) is supported by F1 |
| same, C4 | "0 unsound in about 5,990 checks per n (≤ 5.0e-4)" | 60 distinct producer checks plus about 2600 distinct mutants on 60 instances: ≤ 1.1e-3 to ≤ 4.9e-2, and only for gross forward defects (F1, F2) |
| `architecture/coordination/exp-framework.md` l.96; report 1 l.19 | "matched all 15 linear-solve vectors bit for bit" | 9 scalar primitives plus 6 functions at one 2×2 point (F6) |
| coordination l.97 | ce "failed every true model claim: 3000 of 3000" | 60 of 60 instances, each counted 50× (F2) |
| coordination l.100–101; M-0080 `notes` | the vectors killed the four survivors "at a few points" | One point. Three of the four are also killed by spec-independent unit tests, and an independent oracle kills them too (F1) |
| M-0068, M-0077 (records) | miss rate 0.0 [0, 0.0012] for ce | ce fails every true claim. Miss = 0 is implied, not measured (F2) |
| M-0129 (record) | ce2 n=32 false alarms 0.0 [0, 0.0012] | Today's code: 12/60 (F3) |
| `plugins/sq0h-linsolve/descriptor.json` | version 0.1.1; `delta_defect` → "mutation campaign records" | Code 0.2.1; records clustered and coarse (F1–F3) |
| `linsolve.py` l.13 | "The returned bound never relies on a claim by the producer" | True of claims, not of producer evidence (`lu=`), which can make the ce bound unsound (F8) |
| `linsolve.py` l.33 | "a wrong R … can only make theta >= 1 (inapplicable), never an unsound bound" | "Never unsound" is a proof claim, conditional on execution; T1 found 0/98 unsound with θ up to 0.5. "Can only make θ ≥ 1" is literally false: R₀/2 gives θ ≈ 0.5 and a valid bound. Wording |
| runner `plan.preregistration.note` | "committed at this commit before the run" | True, but on 0081–0132 next to `worktree_dirty: true`. Not published before the run for C4 and C7 at n=8 (F5) |
| report 1 l.43 | "the campaign bounds the observed unsound rate at ≤ 0.15%" | Evidence-campaign R route on 60 instances; the proposal states the instance caveat, the report does not (F2) |

Texts that already state their limits correctly:
- `amortized-and-probabilistic.md` ("the draws are clustered, 50 per instance");
- `residual-dot2.md` §7.2 (60-instance census with CP (0, 0.060));
- coordination l.104 ("does not establish that the verifier is defect-free");
- the campaign register's C9–C11.

## 4. What survived

Each item holds for the stated generators only.
- **Today's verifier (0.2.1)** produced no unsound bound on any targeted family: 0/98, 0/100, 0/400, 0/263, 0/60. It also produced none on the 3000 replayed campaign trials per n (60 distinct producer results plus about 2970 mutants), across six routes `[measured: resolution.py; every slack ≥ 1]`.
- **formal's reference** produced none on 598 targeted cases `[measured]`.
- **The backward routes** have essentially exact resolution on the campaign: slack 1 + O(1e-15) on mutants.
- **The committed unit and review tests.** The 6 quick files kill 10 of 16 mutants, including every pre-0.2.1 regression reintroduced here: input domain, float comparison, FP probe, derivation. With the slow files, all 16 are killed, two of them only by fingerprint or tightness assertions (F1).
- **The campaign replay** reproduces the logged tallies exactly.

## 5. Experiments that would settle the open points

| # | Experiment | Settles | Cost |
|---|---|---|---|
| E1 | Commit the oracle families T1–T5 as tests, and as a campaign arm with min-slack reporting | F1 | ~2 CPU-min per run |
| E2 | Re-run C4 and C8 at 0.2.1, with the record's unit of analysis declared (instances, distinct inputs, cluster bootstrap) | F2, F3 | < 2 CPU-min at n=8 and 32 |
| E3 | Derive the version and module hashes of the verifier core in the profile and in every record | F3 | code change |
| E4 | Validator rules listed in F4, and a pushed-ancestor check in the runner | F4, F5 | code change |
| E5 | Proof review of Theorem 6.1/6.2 in BA64, and an oracle family for the dot2 residual's flagged-product path | F6 | review |
| E6 | Hidden adversarial families under commit–reveal | F7 | judge time |
| E7 | Backward verdict by the truth condition, with 60/60 alternate-split claims as its test | F8 | small |
| E8 | Noise null and co-runner arms on a dedicated host | F9 | ~1 CPU-min, needs a quiet host |
