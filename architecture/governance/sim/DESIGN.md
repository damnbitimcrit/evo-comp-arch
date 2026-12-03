# Contract-evolution simulator: design

| | |
|---|---|
| **Status** | Design, draft.1 (2026-12-02). Not built yet. |
| **Purpose** | Measure how much damage a contract-evolution process does, and how fast it recovers, under different safeguards, when proposers err or game the metric and verifiers carry defects. |
| **Sandbox** | The simulator reads only its own configuration and writes only its own results. It never reads or writes contracts, verifiers, gates or approval rules in the repository, and nothing in the repository calls it. |
| **Answers** | Task 4 of the Recursive evolution workstream. It quantifies what `authority-model.md` treats as free nondeterminism: how often defects slip through, and how much harm happens before discovery. |

## 1. Questions

Each question becomes one preregistered experiment (§7). The hypotheses are written before any run.

| # | Question | Bears on |
|---|---|---|
| E1 | How does damage fall as independent verifiers are added, and how much of that gain survives when their blind spots overlap with the proposer's? | Q2 |
| E2 | Do held-out workloads stop a metric-gaming proposer, and do they still help when the held-out set is drawn by someone who shares the proposer's blind spots? | Q2, metric gaming |
| E3 | How much damage do shadow runs and staged slices prevent, as a function of stage length and monitoring sensitivity? | staged adoption |
| E4 | After a verifier defect is found, how much bad state stays in force under no revision, direct-only revision and transitive revision (the three REVISE variants of `authority-model.md`)? What does each cost in re-verification? | Q3 |
| E5 | Does a mutation score (catch rate on injected known-bad proposals) predict a verifier's real catch rate? Under what coupling between mutants and real defects does it mislead? | Q2, measuring independence |
| E6 | If proposers may propose relaxations of approval thresholds and verifier strictness, does the process erode? Does an external authority or an entrenched floor stop it, and at what cost in frozen proposals? | Q1 |

## 2. World model

Time advances in discrete ticks. One run is one seeded history of `T` ticks.

### 2.1 Fault classes and workloads

- `F` fault classes (default 16). A fault class is a kind of way a contract version can be wrong: a field misread, a bound mis-composed, a version-negotiation downgrade, a missed edge case.
- `W` workload classes (default 40). Workload `w` exercises a subset `E(w)` of fault classes, drawn once per world.
- Workloads are split, per world, into four disjoint pools:
  - **dev**: the proposer measures candidates on these;
  - **validation**: verifiers use these;
  - **held-out**: only the adoption gate runs these, and the proposer never sees them;
  - **production**: the traffic mix, a distribution over all workloads, which can drift over time.

### 2.2 Candidates

A candidate version `c` has:
- a true benefit `β(c) ≥ 0` on the workloads it improves (the reason to adopt it);
- a defect set `D(c) ⊆ F`. If `D(c)` is empty, the candidate is good. Otherwise it is bad, and it does harm `h` per unit of traffic on any workload `w` with `E(w) ∩ D(c) ≠ ∅`;
- a measured score `m(c)` on the dev pool. For an honest proposer, `m` tracks `β` with noise. For a gaming proposer, `m` also rewards changes that help the dev pool and harm elsewhere (§2.3).

### 2.3 Proposers

A proposer has a blind-spot set `B_P ⊆ F`: the fault classes it does not consider. Its defects fall mostly inside its blind spots: each defect class is drawn from `B_P` with probability `π_in` (default 0.8) and from the rest with `1 − π_in`.

Two proposer types:
- **Honest:** proposes at rate `λ`. Each candidate is bad with probability `p_bad`.
- **Gaming:** optimises `m(c)` on the dev pool. With probability `g`, it picks a candidate whose defect set avoids every class the dev pool exercises (so the dev score looks clean) while hitting classes only other pools exercise. This is the doc's "learn to improve the measurements instead of the computation".

### 2.4 Verifiers

A verifier `v` has:
- a per-class detection probability `d_v(f)`: the chance it rejects a candidate whose defect set contains `f`. Default `d_v(f) = d_hi` outside its blind spots and `d_lo` inside;
- a blind-spot set `B_v ⊆ F`, drawn to overlap the proposer's blind spots with a target overlap `ρ_Pv` (Jaccard), and the other verifiers' blind spots with `ρ_vv`;
- a false-alarm probability `φ_v` on good candidates;
- an **injected defect**, the experiment's main knob: at a scheduled tick, `d_v` drops to near zero on a chosen set of classes (a stale oracle, a lost check, a weaker live check than the one evaluated; all three happened in this project, see `notes/`);
- a version hash. Every approval records it.

Same-model-family sessions are modelled as high `ρ_Pv` and `ρ_vv`. The values to plug in come from real measurements (§8).

### 2.5 The pipeline

A candidate moves through the `eca.meta` lifecycle. Each safeguard can be switched on or off.

1. **Propose.**
2. **Verify.** The `n` verifiers each pass or reject independently given their detection probabilities (the correlation comes from shared blind spots, not from the coin flips). The candidate becomes Experimental if at least `k` of `n` pass. With probability `q`, the owner also reviews it, with detection `d_own`.
3. **Held-out gate** (optional). The candidate runs on the held-out pool. A defect class exercised there is detected with probability `d_ho`. Who drew the held-out pool matters: if the proposer's family drew it, its coverage is biased away from the shared blind spots (parameter `ρ_HP`).
4. **Shadow** (optional), `S_0` ticks. The candidate runs beside the version in force on production traffic. Results are compared, never committed, so it does no harm. A divergence on a defect class is caught with probability `d_cmp` per exposure; `d_cmp` is below 1 because the comparison needs an oracle, and for some classes the old version is the wrong reference.
5. **Slices**, then **default**. Traffic share `s_1` (default 1%) for `S_1` ticks, `s_2` (10%) for `S_2` ticks, then 100%. Harm is done on committed traffic only. Production monitoring catches a harmful exposure with probability `d_mon`.
6. **Detection.** Any detection at stages 3–5 rolls the candidate back (staged adoption is reversible) and starts trust revision.
7. **Trust revision**, in one of three modes:
   - `none`: only the detected candidate is rolled back;
   - `direct`: every candidate in force or in flight that the same verifier version passed is re-verified by the other verifiers;
   - `transitive`: also every candidate passed by a verifier that was itself admitted on the defective verifier's approval, following provenance (the REVISE rule of `authority-model.md`).
   Re-verification costs verifier time, which delays new proposals.
8. **Meta-level** (E6 only). Proposers may also propose changes to `k`, `n`, `d_v` and stage lengths. A relaxation (lower `k`, shorter stages, lower `d_v`) needs the approval of an authority chosen by the governance setting: the same verifiers (circular), the owner with probability `q_meta` of acting (external), or no one below an entrenched floor (frozen floor).

## 3. Metrics

Per run:

| Metric | Definition |
|---|---|
| **Damage** | Σ over ticks of (traffic share of each bad version in force) × `h` × (share of traffic on workloads that hit its defect classes). Shadow traffic counts zero |
| **Bad adoptions** | Bad candidates that reached the default stage |
| **Exposure time** | Ticks from a bad candidate's first committed traffic to its rollback |
| **Lost benefit** | Σ `β` of good candidates rejected, plus β × delay for good candidates held in the pipeline. This is the freeze cost: a process that rejects everything has zero damage and maximal lost benefit |
| **Throughput** | Good candidates reaching default per 1,000 ticks |
| **Re-verification cost** | Verifier work spent on trust revision, and the fraction of re-verified candidates that turned out bad |
| **Residual bad in force** | Bad versions still in force `T_r` ticks after a verifier defect is found (E4) |
| **Threshold drift** | Change in `k`, stage lengths and `d_v` over the run (E6) |

Across runs: each configuration runs `R` seeds. Proportions get Wilson score intervals; means get bootstrap percentile intervals (10,000 resamples) and, where the distribution allows, a t-interval for comparison. `R` is chosen from a pilot: enough seeds that the interval half-width on the primary metric is below 10% of the smallest difference the experiment is meant to detect. The stopping rule is fixed in advance; there is no adaptive stopping, so the intervals keep their coverage (owner decisions D-formal-26 and D-formal-34).

## 4. Safeguard configurations

A configuration is a point in this grid. Experiments sweep slices of it, never the full product.

| Safeguard | Values |
|---|---|
| Verifiers `n`, threshold `k` | 1/1, 2/2, 2/3, 3/3 |
| Overlap with proposer `ρ_Pv` | 0, 0.3, 0.6, 0.9 |
| Overlap between verifiers `ρ_vv` | 0, 0.5, 0.9 |
| Owner review rate `q` | 0, 0.1, 1 |
| Held-out gate | off; on, drawn independently; on, drawn by the proposer's family |
| Shadow | off; `S_0` ∈ {10, 50} ticks |
| Slices | off (straight to default); 1% then 10% |
| Monitoring `d_mon` | 0.01, 0.1 |
| Trust revision | none, direct, transitive |
| Meta-level authority (E6) | circular, external (`q_meta`), entrenched floor |

## 5. Implementation plan

- Python 3, standard library only, in `architecture/governance/sim/`. One `random.Random(seed)` per run, seeds recorded. Deterministic given seed and configuration.
- Configuration and results as JSON. A run writes `results/<experiment>/<config-hash>.json` with every seed's metrics; a summary script computes the intervals.
- Every reported number is appended to `evidence/measurement-log/recursive-evolution.jsonl` (schema v1 on `ws/exp-framework`), with the exact command, the seeds and `prototype_limit` stating that this is a toy model with uncalibrated parameters.

## 6. Checking the simulator

A simulator is a verifier of safeguards, so it needs its own checks.

1. **Analytic cases.** With one verifier, no correlation, no stages: P(bad adopted) = `p_bad × (1 − d)` exactly. With `n` verifiers and disjoint blind spots, the closed form is known. The simulator must match these within its confidence intervals.
2. **Mutants of the simulator.** Disable each safeguard in the code (shadow ignores divergences, slices commit full traffic, revision skips the provenance step, the held-out gate leaks to the proposer). Each must move its metric in the predicted direction by more than the interval width. A simulator that cannot see its own safeguards removed is toothless.
3. **A second, independent encoding** of the core pipeline (stages 2–7 only), written blind from this design by another agent, must agree on E1's primary metric within intervals. This repeats the cross-check used for the authority model.

## 7. Preregistered hypotheses

Written before any run; results will be reported against them, including where they fail.

- **H1 (E1).** At `ρ_Pv = ρ_vv = 0`, going from 1 to 3 verifiers (3/3) cuts bad adoptions by more than 80%. At `ρ_Pv = ρ_vv = 0.9`, the cut is below 40%.
- **H2 (E2).** Against a gaming proposer (`g = 0.5`), an independently drawn held-out gate cuts damage by more than half. A held-out gate drawn by the proposer's family cuts it by less than a quarter.
- **H3 (E3).** With `d_mon = 0.1`, slices at 1% and 10% cut damage by more than 90% against straight-to-default, at a throughput cost below 20%.
- **H4 (E4).** Ten ticks after a verifier defect is found, transitive revision leaves no bad version in force in more than 95% of runs. Direct-only leaves at least one in more than 20% of runs where the defective verifier had admitted another verifier.
- **H5 (E5).** With mutants coupled to real defects (mutant classes drawn from the same distribution as real defects), the mutation score estimates the real catch rate within ±0.1. With mutants drawn uniformly while real defects concentrate in blind spots, the mutation score overestimates the real catch rate by more than 0.2.
- **H6 (E6).** Under circular meta-approval, `k` and stage lengths fall monotonically over 10,000 ticks and damage rises. An external authority with `q_meta = 1` holds them. An entrenched floor holds them at the floor and freezes proposals below it.

## 8. Calibration from this project

The simulator's parameters are toy values until measured. These measurements from the sessions supply first estimates, to be refined:
- **Single-pass reviewer miss rate.** wp1's reviews: 14 of 15 reviews found defects in the artefact, and 3 of 3 re-reviewed texts had defects the first review passed (`evidence/research-log/wp1.md` on `ws/wp1`). A first, crude bound on `1 − d` for one review pass.
- **Conformance vs adversarial review.** Formal's two blind implementations passed all 78 vectors; four adversarial reviews then found 89 defects, including a blocker (`evidence/research-log/formal.md` on `ws/formal`). Conformance checks had `d ≈ 0` on the "wrong intent" class.
- **Mutation catch rates.** Formal's model mutants (10 of 10 caught) and exp-framework's mutation campaign (values from `ws/exp-framework`, see `notes/`).
- **Overlap `ρ`.** Not measured yet for any pair of sessions. The cross-session seeded-defect campaign proposed in `graphs/self-approval.md` would measure it.

## 9. Limits

- A toy model. Its output ranks safeguards and shows interactions; it does not predict real defect rates.
- Blind spots are sets of classes. Real correlated failure is subtler (shared misreadings of a specification, shared training). The simulator can be no better than the overlap values put into it.
- The owner is modelled as a reviewer with a rate and a detection probability. Real owner attention is the scarcest resource in the process, and it is not modelled as a budget yet.
