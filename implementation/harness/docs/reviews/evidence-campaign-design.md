# Review evidence-campaign-design: does the corrupted-evidence campaign show what it claims?

- **Reviewer key:** `evidence-campaign-design` (independent adversarial reviewer, exp-framework session)
- **Date:** 2026-12-02
- **Targets:**
  - `sq0h/experiments/linsolve_evidence.py` (blob `04c0f2f`, last changed in 5ac9a1d);
  - `experiments/linsolve-evidence.json` (blob `e53f11d`);
  - `tests/test_linsolve_evidence.py`;
  - the records `M-exp-framework-0081`–`0112` (per-point summaries `0096`, `0112`);
  - the proposal `architecture/proposals/2026-11-30-exp-framework-verifier-evidence-trust.md`, revision 2 (blob `e160b90`);
  - `D-exp-framework-04`, amendment 1.
  - The ground truth and claims come from `sq0h/experiments/linsolve_mutation.py` (blob `3954277`).
- **Reproducer:** `tests/test_review_evidence-campaign-design.py`. It has 5 tests, and all 5 FAIL on the reviewed code (HEAD `08595f3`). Run time is about 1.5 s.
- **Vehicle:** Python 3.13, numpy 2.5.3, scipy 1.16.3, mpmath 1.4.1. The host is a shared 4-vCPU x86-64 machine. Thread variables were set to 1.

## 0. Verdict

The campaign is reproducible to the last count:
- the ce-producerLU bound really can be made unsound, and can pass bad results, when the producer's factors are corrupted;
- ai-producerR showed no soundness loss.

Three of the proposal's revision-2 statements claim more than the records show:
- **"R reuse costs availability."** Every `unknown` that the R route returned fell on an answer that was already wrong, and the self route failed those answers too. No good answer was denied in 2,085 good answers across both points.
- **The self-factoring ce route's 0 pass-on-bad, and the pivot-swap "empirical support".** The ce routes never pass a true model claim at all, so these zeros carry no information.
- **"Rule 3 is over-conservative for the self-factoring route."** The self route recomputes the producer's fault-free factorization bit for bit. No injected fault could reach it except through the answer.

The headline rates (about 2%) are an artifact of the mixture:
- 1 kind in 10 does all the work;
- half the pooled kinds cannot touch the evidence the route consumes;
- the cap |k| ≤ 64 decides the magnitude.

Detecting these planted faults measures test power for these fault kinds only. It does not show that any route is free of defects.

| # | Finding | Severity | Changes a conclusion? | Status |
|---|---|---|---|---|
| F1 | "R from the producer cost availability … the denial-of-verification path" is not shown: 0 good answers denied, and the design cannot produce one | **overclaim** | yes (proposal rev. 2, R bullet) | confirmed (test 4), not mitigated |
| F2 | The ce routes fail every true model claim (bound/claim 1.21–7.35), so ce-self's 0/2545, 0/2370 and the pivot-swap 0/384, 0/385 are uninformative | **invalid-evidence** | the evidence, not the direction (re-analysis supports the direction) | confirmed (test 1), not mitigated |
| F3 | 4 of the 8 kinds pooled into ce-producerLU's entries never reach the evidence it consumes. The headline rate and the transient-hardware "measured" status rest on that dilution | **invalid-evidence** | yes (ce-producerLU transient-hardware entry; magnitudes) | confirmed (test 2), not mitigated |
| F4 | The ~2% pass-on-bad rate is set by the k cap and the claim's tightness. It is 0 for a cap ≤ 44, 6.3–6.5% for a cap of 1023, and 1.0 for a producer that chooses its factors | **overclaim** (interpretation) | yes (any reading of the 2% as a risk level) | computed |
| F5 | The self-factoring route is not independent of the producer's method. Its factorization equals the producer's bit for bit, and no shared-method fault was injected. "Over-conservative" (rule 3) and the `producer-algorithm` label are unsupported | **overclaim** | yes (the "To ref-impl" bullet) | confirmed `[computed]`, not mitigated |
| F6 | `correlation_evidence`: 5 entries per ref-impl key. `derive()` mixes routes and methods (75 records cited for one ce verdict) | minor (latent unsound in a consumer) | no, with the present data | confirmed (test 3, and ref-impl `derive` run) |
| F7 | `records` is filled, but it cites the output records rather than the summary record that holds the counts. The note in the same record says that `records` is empty | minor | no | confirmed `[source]` |
| F8 | pass-on-bad and unsound records say "n fixed in advance". Their n is random. The intervals are still valid conditionally on n | minor | no | confirmed `[source]` |
| F9 | Inverse-pipeline control: the backward claim is false with no fault on 35/60 instances. Most backward-bad results under the R kinds are not caused by the fault | minor | no (rg-none only) | computed |
| F10 | `ref_unc` is not a bound on the reference's error. It is 17× too small on one κ ≈ 3e12 instance. No label changes | minor | no | confirmed (test 5) |
| F11 | Errors in the reps-justification arithmetic, and the pilot does not reproduce from its stated seed | minor | no | computed |
| F12 | The proposal quotes bare counts (133/3493, 5/3500, …) without intervals, and gives no lower bound for the nonzero rate | minor | no | `[source]` |
| F13 | Amendment 1 requires the saving and the assurance numbers in one report. No artifact pairs them yet | minor | no | `[source]` |

## 1. Method

**Exact reproduction** `[computed]`. `scratchpad/ev/repro.py` re-runs `measure`'s logic with the runner's seed scheme: `SeedSequence(20261202, spawn_key=(point_index, rep))` [source: `sq0h/run.py` line 132]. It keeps every trial's instance, fault kind, injection parameters, truth per sense, and each route's verdict, kind and bound. The tallies it rebuilds match `M-exp-framework-0096` and `0112` exactly. There are 0 mismatches in trials, inapplicable, bad, PASS_ON_BAD, good and fail_on_good for all 50 route/kind cells at both points. Every count below therefore refers to the logged trials themselves.

**Commands** (from `implementation/harness`, `PYTHONPATH=.:<scratch>`, thread variables set to 1):

```
python3 repro.py 0 8 3500 n8.pkl
python3 repro.py 1 32 3500 n32.pkl                # about 9 s and 60 s
python3 analyze.py n8.pkl n32.pkl                 # F1–F3, clustering, control
python3 ksweep.py 8 1023 k8.pkl
python3 ksweep.py 32 1023 k32.pkl
python3 kanalyze.py k8.pkl 8
python3 kanalyze.py k32.pkl 32                    # F4
```

The scratch directory was not durable (local path omitted). The defects themselves are reproduced by the repository test, which does not depend on it. Nothing was appended to the measurement log.

**Intervals:**
- `cp_upper` is the one-sided 95% Clopper–Pearson upper bound;
- "two-sided" is the 95% Clopper–Pearson interval;
- every rate holds for this campaign's distribution of instances and faults only.

## 2. Findings

### F1 (overclaim): "R from the producer cost availability" is not shown

**Claim attacked:** proposal rev. 2, "R from the producer cost availability; no soundness loss was observed … inapplicable in 1448/3500 and 1508/3500 trials … That is the denial-of-verification path this proposal names." Also the module docstring: "inapplicability rises with the R and LU faults (the producer can deny verification)".

**What the trials show** `[computed: analyze.py]`:

| point | good answers (forward claim true) | ai-producerR `unknown` on good | good answers denied (ai-self passes, ai-producerR does not) | `unknown` on bad answers |
|---|---|---|---|---|
| n=8 | 955 | 0 | 0 (cp_upper 0.31%) | 1448 |
| n=32 | 1130 | 6 (ai-self failed all 6 as well) | 0 (cp_upper 0.26%) | 1502 |

Every one of the 1448 `unknown` verdicts at n=8, and 1502 of the 1508 at n=32, fell on an answer whose claim was already false. ai-self also says `fail` on every one of those answers: its pass-on-bad is 0/2545 and 0/2370. So no verdict changed. What changed is a `fail` with a bound becoming a `fail` without one.

The per-kind tallies show the same thing. ai-producerR and ai-self have identical `fail_on_good` counts in every fault kind at both points, for example R-bitflip 58/85 and 84/108, and lu-bitflip 42/120 and 48/170 [source: `0096`, `0112` detail.tally].

**Why the design cannot show denial** `[source: produce()]`:
- every R fault is injected *before* `x = R b` is computed;
- every LU fault is passed on to R through `R = lu_solve(F, I)`.

So a grossly wrong R always comes with a grossly wrong x. The denial path the proposal names needs a wrong R handed on with a *correct* answer: an export-time corruption, or a producer that chooses R. That case is not injected. The only answer-preserving corruptions in the mix are the 15 + 29 lu-bitflip trials that left x unchanged, plus a few R bit flips (about 4–7% of R-bitflip draws, `[computed]`) that leave R usable.

**Reproducer:** test 4 FAILS: 0 `unknown` and 0 denied over 333 good answers in the first 1200 logged trials at n=8.

**Fix:**
- add export-time kinds, in which x is fault-free and R is corrupted (bit flip, scaled R, R of another matrix);
- split the `inapplicable` tally by truth;
- report denial as P(ai-producerR does not pass | good answer, ai-self passes), with its interval.

Until then, rewrite the bullet: "a corrupted R turned fails with a bound into fails without one on answers that were already wrong; no good answer was denied (0/955, 0/1130); the denial path was not exercised".

### F2 (invalid-evidence): the condition-estimate routes never pass a true model claim

On every fault-free answer, the bound of `residual-condition-estimate` (safety factor 10, `linsolve.DEFAULT_SAFETY`) divided by the a priori model claim 2nuκ‖x‖ is `[computed]`:
- min 1.42, median 3.98, max 7.35 at n=8;
- min 1.21, median 2.50, max 5.86 at n=32.

Both ce routes therefore pass **0 of 3500** results at each point, including 955 and 1130 true claims. This shows in `fail_on_good = good` in every ce row of the tallies [source], and is reproduced by test 1.

Consequences:
- **The ce-self zero is the zero of a constant-`fail` verifier.** "Factoring A itself, it passed 0/2545 … at most 0.12%" (`0092`, `0102`) cannot distinguish self-factoring from a stub that always says `fail`. The record says nothing about selectivity. For a sound route, pass-on-bad is a subset of unsound, so the informative ce-self number is the unsound rate: 0/3493 and 0/3492 (cp_upper 0.086%).
- **The pivot-swap "empirical support" is vacuous** (proposal: "0/384 … 0/385 … about 0.78%"). Under a pivot swap the answer is scrambled, with err of order ‖x‖. A pass would need the estimate to shrink by a factor of order 2^47. No pivot-dependent estimator could do that either, so the count could not have come out otherwise. The reasoned argument is correct (§3, S5). Stronger, deterministic evidence exists: ce-producerLU's bound is **bitwise equal** to ce-self's in all 384 + 385 pivot-swap trials `[computed]`.
- **Re-analysis at operating points where ce is usable** `[computed: same trials, claim multiplied by c]`. At c = 3, 10, 100 and 1000:
  - ce-self passes 106/1018, 612/1080, 698/1238 and 823/1484 true claims at n=8 (396/1181 … 925/1654 at n=32);
  - ce-self still passes **0** bad results (cp_upper ≤ 0.16%);
  - ce-producerLU passes 52/2482, 57/2420, 67/2262 and 49/2016 bad results at n=8 (cp_upper 2.6%, 2.9%, 3.6%, 3.1%);
  - at n=32: 60/2319, 65/2241, 63/1989 and 66/1846 (cp_upper 3.2%, 3.6%, 3.9%, 4.4%).

  The direction of the conclusion survives. The logged records are not the evidence for it.

**Fix:**
- log pass-on-good (or fail-on-good) next to every pass-on-bad record;
- for the ce pair, use a claim the route can confirm (×10), or argue from the unsound pair;
- replace the pivot-swap rate with the bitwise-identity check.

### F3 (invalid-evidence): no-op kinds dilute ce-producerLU's pooled rates and its transient-hardware entry

ce-producerLU consumes the packed factors F[0] only. In these kinds its bound is bitwise identical to ce-self's in **every** trial `[computed]`:
- `none` and `none-inv`;
- `lu-pivot-swap` (dgecon ignores the pivots);
- `R-bitflip`, `R-perturbed` and `R-of-perturbed-A` (F is untouched by construction).

The bounds are also identical in 130/338 and 141/379 lu-bitflip trials. The two ce routes differ in only **1259/3500** (n=8) and **1241/3500** (n=32) trials. Every pooled ce-producerLU number counts the rest anyway.

The module's own guard ("every injected corruption really changes the evidence it targets", `test_linsolve_evidence.py`) checks the pivots, not the evidence the route consumes. Test 2 lists the four no-op kinds.

| quantity | logged (pooled) | restricted to trials in which the consumed evidence changed `[computed]` |
|---|---|---|
| pass-on-bad, n=8 | 49/2545 = 1.9% (two-sided [1.43%, 2.54%]) | 49/1196 = 4.1% (two-sided [3.05%, 5.38%]) |
| pass-on-bad, n=32 | 54/2370 = 2.3% ([1.72%, 2.96%]) | 54/1118 = 4.8% ([3.65%, 6.26%]) |
| transient-hardware entry, n=8 | 0/457, miss_upper 0.65% | 0/218 (lu-bitflip only), cp_upper **1.36%** |
| transient-hardware entry, n=32 | 0/445, miss_upper 0.67% | 0/209, cp_upper **1.42%** |

ref-impl's `derive()` default `miss_threshold` is 0.01. The ce-producerLU transient-hardware entry clears it only because 239 and 236 of its bad results are R bit flips, which never touch F. On the trials that could carry a common cause, it does not clear the threshold. The class would then come out `modelled`, not `measured`.

The reps justification ("3500 reps reach 299 bad results per route and per registry class") is met nominally. It is not met for the count that matters here. At the measured lower rates (lu-bitflip and bad in 218/3500 and 209/3500 trials), P(≥ 299) ≥ 0.99 needs about 6,100 and 6,400 reps `[computed: scipy binom]`.

**Fix:**
- record per trial whether the route's consumed evidence differs from the self route's;
- report per route the rates conditional on that, and build each `correlation_evidence` entry over kinds that can reach the route's evidence;
- resize reps on that basis.

### F4 (overclaim, interpretation): the ~2% is a property of the k cap, the 1/10 weight and the claim

**Sweep** `[computed: ksweep.py]`. Every instance was run with every k from 1 to 1023 and from −1 to −64, through `lu-scaled-U` and ce-producerLU. The sweep reproduces the campaign trial by trial: all 49 logged n=8 passes, and no others.

- **Pass threshold.** No instance passes below k = 47 (n=8) or k = 43 (n=32). The medians are 51 and 48. No negative k passes, and no negative k is unsound.
- **Unsound threshold.** The bound becomes unsound from k = 4 (median 17 or 18). In this kind, the soundness loss is far more common than the wrong passes.

| cap K on \|k\| | P(pass \| scaled-U) n=8 | implied pass-on-bad n=8 | P(pass \| scaled-U) n=32 | implied pass-on-bad n=32 |
|---|---|---|---|---|
| 44 | 0 | 0 | 0.0006 | 0.0001 |
| 48 | 0.0009 | 0.0001 | 0.014 | 0.002 |
| 52 | 0.023 | 0.003 | 0.051 | 0.007 |
| **64 (campaign)** | 0.113 | 0.015 | 0.135 | 0.019 |
| 128 | 0.306 | 0.040 | 0.318 | 0.043 |
| 1023 | 0.475 | 0.063 | 0.476 | 0.065 |

The implied rate uses the logged scaled-U share of bad results (335/2545, 323/2370). The logged 49/335 at n=8 lies above the sweep's expectation of 0.113 because the campaign drew k > 48 in 54 trials against 41.9 expected. That is chance; the two-sided interval for 49/335 is [0.110, 0.189].

The rate also depends on the claim. With the claim loosened by c = 10, 10^3 and 10^6, P(pass | scaled-U, K = 64) rises to 0.14, 0.19 and 0.27 (n=8).

A producer that chooses its factors is not bounded by any of this. U scaled by 2^300 makes ce-producerLU pass x = 0 on **120 of 120** instances `[computed]`.

The proposal discloses the distribution ("U scaled by 2^k with |k| ≤ 64"), but not how the number depends on it. A cap of 44 would have shown 0 wrong passes, and a cap of 1023 about 6%.

**Fix:** report pass-on-bad and unsound per fault kind and as a function of k. State the chosen-factor worst case (1.0) next to the random-fault rate. Do not quote the pooled rate as a risk level.

### F5 (overclaim): the self-factoring route is not independent of the producer's method

ce-self's factorization `lu_factor(np.ascontiguousarray(A))` is **bitwise identical** to the producer's fault-free factorization on all 120 dev instances `[computed]`. The ce pair therefore compares "the producer's clean factors" with "the producer's corrupted factors". The campaign injects only:
- corruptions applied *after* factorization;
- corruptions of the producer's private copy of A.

None of them is a fault in the factorization method that both sides run, such as a LAPACK getrf or dgecon defect, or pivot-growth instability on a matrix family. The self route's zeros are therefore true by construction for every injected kind. The fault reaches it only through x [reasoned: `measure` passes only x to the self routes].

Consequences:
- **"Rule 3 … calls the self-factoring route a common cause (over-conservative)"** (proposal, To ref-impl) is not supported. The route reruns the producer's own method. For a producer whose error lies in that method, common cause is the right verdict until an injected shared-method fault shows otherwise. ref-impl assigns shared libraries to a separate class, but the producer-algorithm class is defined as "an error in the producer's method … that the check might share" [source: independence.py REGISTRY]. Here the check shares the method.
- **The `producer-algorithm` label** (REGISTRY_CLASS) is attached to six kinds, none of which the check could share. The entries measure detection of corrupted producer state, not algorithm sharing.
- **"It also misses an undeclared R (under-conservative)"** conflicts with the campaign's own result. ref-impl's independence asks whether one fault can both corrupt a result and make the check accept it. A wrong R cannot make the certified route accept (0/2545, 0/2370, and the θ argument), so for that question, ignoring R is not under-conservative. It is an availability matter, which is F1.

**Fix:**
- restrict the rule-3 sentence to "for corruptions of exported evidence";
- rename the injected classes (for example "producer-state corruption");
- to test the claim, add a shared-method fault: patch `lu_factor` for both sides, or use matrices with large pivot growth.

### F6 (minor, latent unsound in a consumer): correlation-evidence entries collide on ref-impl's key

All ten entries per point share `producer_id` and `verifier_id`, because the three methods are one verifier. Each `(producer_id, verifier_id, fault_class)` key therefore has five entries, and `route` lives only in `conditions`, which `applies()` ignores [source: independence.py lines 379–391, 486–493]. Test 3 reproduces the collision.

Feeding `0096`'s entries to ref-impl `derive()` @ 19915b4 `[computed]`, with two processes on this host, `concurrent=False`:
- `method="residual-condition-estimate"`: transient-hardware comes out `low-correlation-measured`, citing **75** record ids (all five routes, rg-none and ai included);
- `method="residual-approx-inverse"`: producer-algorithm comes out `measured` on four routes' entries, ce-self and rg-none included.

With the present data no verdict flips. ce is caught by rule 3 for producer-algorithm, and each route's own entry would pass on its own. But F3 shows that ce-producerLU's own transient-hardware entry is diluted.

The proposal asks ref-impl for a route key. The campaign still emits entries that today's `derive()` misuses.

**Fix:** until the key exists, emit a distinct verifier id per route (a hash of verifier id and route), or one entry per key carrying the worst route.

### F7 (minor): `records` is filled, but with the wrong ids, and the note contradicts it

This answers question 6: in `0096` and `0112` the runner fills `records` [source: run.py lines 201–203; the logged detail].

- The ids are the point's 15 output records, which include other routes' inapplicable and unsound records. **Not one of them carries the entry's `trials`/`misses`.** Those numbers exist only in the summary record itself (`0096` or `0112`), and it is not listed. ref-impl copies `records` into `ClassVerdict.evidence`, so a verdict would cite records that do not contain its evidence.
- `correlation_evidence_note`, in the same record, says "'records' is empty because the runner assigns measurement-log ids after this detail is built: a consumer fills it". That is stale.

**Fix:** cite the summary record id and the route's own pass-on-bad record, and update the note.

### F8 (minor): "n fixed in advance" on records whose n is random

Every pass_on_bad and unsound record, for example `0091` with n = 2545 and `0082` with n = 3493, carries:
- `stopping`: "n fixed in advance by the experiment spec";
- `assumptions`: "n fixed in advance; …".

[source: stats.py lines 52 and 152; the records.] The `notes` field states the correct conditional argument. That argument holds `[reasoned]`: trials are i.i.d., so given which trials are bad, the bad trials are i.i.d. draws from the conditional distribution. Coverage then holds for every n, and therefore unconditionally. The machine-readable fields are still false.

**Fix:** let `describe()` supply the `stopping` text, for example "n = bad results among 3500 fixed trials; interval conditional on n".

### F9 (minor): the inverse-pipeline control is not a no-fault control for the backward claim

I could not find "26/56" in the repository or the log. From the logged trials `[computed]`: under `none-inv` (x = R b, no fault) the backward claim c = 2nu is false on **35 of 60 instances** at both n=8 and n=32. That gives 188/348 and 227/368 trials. The forward claim is never false in the control.

The labels are computed correctly: η is exact (rational), and the closest backward decision is 1.2% away from c, against a margin of 1e-9. The problem is that the LU pipeline's claim is attached to an inverse-pipeline answer. Most backward-bad results under the R kinds fall on instances that are already bad with no fault:

| point | R-bitflip | R-perturbed | R-of-perturbed-A |
|---|---|---|---|
| n=8 | 188 of 294 | 200 of 345 | 216 of 358 |
| n=32 | 209 of 317 | 199 of 331 | 216 of 323 |

rg-none's records (`0095`, `0110`) and its class entries count them as fault trials. Counting only the fault-attributable results, transient-hardware is 0/359 and 0/363, so cp_upper is 0.83% and 0.82%, not 0.55% and 0.52%. The forward routes are unaffected.

**Fix:** give the inverse pipeline its own claim model, or drop pipeline-bad results from the fault-attributed tallies.

### F10 (minor, ground truth): `ref_unc` is not a bound

`ref_unc = 4 · rel_correction · ‖x‖` [source: `make_case`] is a modelled margin. I compared the 40-digit reference with a 90-digit one `[computed]` on the four worst-conditioned instances per n:
- it is too small on svd-one-small n=8 κ=1e12 i=0 (error 4.8e-30 against 2.8e-31, ×17);
- and on svd-one-large n=8 i=2 (×2.3).

No label is affected. The closest forward truth decision is 3.8e14 margins from its threshold, and the closest soundness decision is 2.4e16 margins away. The ambiguous zone is empty at both points.

**Fix:** a margin that accounts for the 40-digit residual, for example max(4 · rel_correction, κ · 10^-dps) · ‖x‖. Test 5 reproduces the defect.

### F11 (minor): the reps-justification arithmetic, and the pilot

`[computed: scipy 1.16.3]`:
- P(Bin(3500, 0.102) ≥ 299) = 0.99959, not "≥ 0.9999";
- P ≥ 0.99 needs 2,994 and 3,319 reps, not 2,986 and 3,309 (at those values, P = 0.9887 and 0.9885).

The pilot does not reproduce from "seed 777" with the runner's seed scheme at HEAD. That run gives forward bad 370 and 334 (spec: 362, 346), backward bad 420 and 399 (spec: 404, 402), and transient-hardware bad 76 and 57 (spec: 69, 63). At 57/500, the design's P(≥ 299) would have been 0.895.

The run reached its nominal targets anyway: 457 and 445 transient-hardware bad results. Note that 299 is the zero-failure size. It says nothing about the precision of a nonzero rate.

### F12 (minor): bare counts in the proposal

These counts appear without an interval:
- "unsound in 133/3493 and 126/3489" (the records give upper bounds of 4.38% and 4.17%);
- "5/3500 and 7/3500" (two-sided [0.05%, 0.33%] and [0.08%, 0.41%], from `0087` and `0105`).

The claim that reuse *costs* assurance needs the lower side: 49/2545 is in [1.43%, 2.54%] and 54/2370 is in [1.72%, 2.96%] (two-sided 95%). Ten or more separate 95% bounds are quoted with no family-wise statement. Each interval's coverage is per interval.

### F13 (minor): amendment 1 is not yet satisfied

Amendment 1 requires every evidence-reusing economy to be reported "with three things": the saving, the assurance effect, and the fault model. Revision 2 gives no saving. Report 1 §6 still contains only the plan [source: `evidence/reports/2026-11-30-exp-framework-1.md` line 60]. D-ref-impl-01 says the fault model is set by the requester or governance, but this one was chosen by the measuring workstream. It is narrower than the governance default: it has no shared-input transient, no numeric-library fault, and no chosen evidence.

## 3. What survived (and what I tried)

- **S1. Reproducibility.** A re-run at HEAD with the runner's seeds reproduced every logged tally cell at both points (§1).
- **S2. Ground truth labels.** I checked three things:
  - margins: §F10, no label within 3.8e14 margins;
  - the exact η: closest backward decision 1.2% from c;
  - the ambiguous zone: empty.

  The "bad" decisions are correct for the claims as stated. The ground truth for F9 is correct too; its problem is the claim attached to the inverse pipeline.
- **S3. Clopper–Pearson bounds.**
  - The one-sided upper bounds are the right ones for "at most" statements.
  - The record values match `beta.ppf`. For example, 0/2545 gives 1 − 0.05^(1/2545) = 0.001176.
  - `zero_failure_sample_size(0.01, 0.95)` = 299 is correct.
  - The inapplicable two-sided intervals quoted in the proposal match `0085` and `0103`.
- **S4. i.i.d. and instance reuse.**
  - Each repetition has its own SeedSequence and draws its instance with replacement. For the stated estimand (uniform over the 60 instances × the fault distribution) the trials are i.i.d., and the proposal's "the intervals cover that instance set" is correct.
  - Clustering for a population reading: for the one nonzero rate (ce-producerLU pass-on-bad), the ANOVA intraclass correlation over instances is −0.0006 (n=8) and 0.0017 (n=32). The design effect is 0.97 and 1.06. The instance-bootstrap 95th percentile is 0.0236 and 0.0282, against CP 0.0244 and 0.0285 `[computed]`.
  - Instance reuse therefore does not materially distort that interval, even when it is read as a rate over new instances from the same eight generator classes. That reading goes no wider than those classes. 34 and 35 of the 60 instances had at least one pass.
- **S5. "Pivot faults are not a common cause" (for this ce implementation).** The reasoning holds:
  - ‖A⁻¹‖∞ = ‖U⁻¹L⁻¹Pᵀ‖∞, and a column permutation leaves the row sums unchanged; the 1-norm is likewise unchanged;
  - `check()` passes only `lu_` to dgecon [source: linsolve.py];
  - the bounds are bitwise equal to ce-self's in all 769 trials `[computed]`.

  The claim survives. Its stated empirical support does not (F2).
- **S6. ai-producerR soundness.** Unsound 0/2052 and 0/1992, and pass-on-bad 0. This is consistent with the certified θ argument, which stays a proof claim conditional on correct execution, as the proposal says.
- **S7. Paired design.** All routes check the same (x, evidence). The ce pair differs in 49 + 54 bad results, all in one direction. The exact two-sided sign test gives p = 2^-48 < 1e-14 at n=8.
- **S8. The scaled-U mechanism**, as described in the module docstring: the sweep confirms it exactly (F4).
- **S9. "The trust role attaches to what a run consumed"** survives on the unsound pair: 133/3493 against 0/3493, and 126/3489 against 0/3492.
- **S10. CorrelationEvidence field names and `conditions` keys** match ref-impl @ 19915b4. `hardware` equals the string `DependencyProfile.hardware_signature()` builds on this host `[computed: built with ref-impl's `_cpu`]`, doubled as "hw||hw".

## 4. The six questions, briefly

1. **Ground truth.**
   - The labels are right (S2).
   - The margin is modelled, not bounded, but it never matters (F10).
   - The inverse-pipeline control fails the backward claim on 35/60 instances with no fault (F9).
2. **Fair comparison.**
   - Each pair establishes the same statement (same method).
   - The ce pair is compared at a claim neither route can ever pass (F2).
   - Half the ce-producerLU kinds are no-ops on its evidence (F3).
   - The self route is "independent" only of corruptions applied after factorization (F5).
3. **Common cause.**
   - For ce-producerLU, it is real only in lu-bitflip (in 208 and 238 of those trials), lu-perturbed-A, lu-other-matrix and lu-scaled-U.
   - For ai-producerR, every fault kind reaches R, but none reaches R without also reaching x (F1).
   - lu-bitflip leaves the answer unchanged in 15/338 and 29/379 trials.
4. **Statistics.**
   - The one-sided CP bounds are correct, and valid conditionally on a random n (F8 is a labelling issue).
   - Instance reuse is covered, with a design effect of about 1 (S4).
   - 3500 reps is met nominally only (F3, F11).
5. **Interpretation.**
   - The pivot claim survives on reasoning, not on the count (S5, F2).
   - "R reuse costs availability" is not shown (F1).
   - The ~2% scales with the cap from 0 to 6.5%, and to 1.0 when the producer chooses its factors (F4).
6. **CorrelationEvidence.**
   - The fields match.
   - `records` is filled, but with ids that do not hold the counts (F7).
   - The keys collide (F6).
