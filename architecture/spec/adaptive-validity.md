# ECA adaptive validity: guarantees under selection, retries and optional stopping

| | |
|---|---|
| **Identifier** | `eca.spec.adaptive` |
| **Version** | 1.0.0-draft.2 (see [Changelog](#changelog)) |
| **Lifecycle status** | Experimental (draft). Adoption requires a recorded [project decision](../decisions/README.md) |
| **Owner of this file** | Formal architecture workstream (`formal`) |
| **Depends on** | `eca.spec.uncertainty` 1.0.0-draft.3 (§3 probability space and faults, §4 derivation, §6.5, §6.7 Rule 6.3, §8 Definitions 8.3–8.5, Rule R-SELECT, Proposition 8.6, open issue O9), read in the unreleased working tree on 2026-11-30 while another agent was still editing it; `eca.spec.coordinator` 1.0.0-draft.4 (§1, §1.1 Rule C-SELECT, §1.3, §6), working tree, read 2026-11-30; `eca.req` 1.0.0-draft.1 (§2.2, §2.12, §3, §4); `eca.verifier` and `eca.engine` draft.1; measurement log schema v0 |
| **Answers** | Owner decisions **D-formal-34** (statistically valid guarantees under adaptive execution) and **D-formal-26** (Gate 1 sample sizes). Also D-formal-25 and D-formal-27 (Gate 1 reporting), D-formal-31 (outcomes and `δ_defect`), D-formal-29 (the justified statistical model for independence), and the statistical half of D-formal-32's investigation (calibration epochs and code 246). Closes `eca.spec.uncertainty` open issue O9 for the cases treated here, and answers coordinator open questions 1, 2 and 4. Review triage rows RM-1, RC-7(b) |
| **Code** | [`adaptive/`](adaptive/): `adaptive_lib.py`, `sample_size.py`, `simulate.py`, tests `test_adaptive_*.py` |

The keywords MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119 and RFC 8174. Every claim carries an evidence tag:
- `[source: …]`: read in a primary source, named with its URL and the theorem or section. The sources were downloaded on 2026-11-30 (arXiv versions or the authors' own copies), and every quotation used here was re-checked against the downloaded text for this draft. Three were downloaded again from arXiv and re-read on 2026-12-02 for the revision that answers the adversarial review: 1810.08240v10, 2010.09686v7 and 2101.02703v3. Journal volume and page numbers that were not seen in the downloaded copy are marked `[unverified]` in the [References](#references). Repository documents are cited by path;
- `[computed: …]`: checked by a script in `architecture/spec/adaptive/`, named with its command and record;
- `[reasoned]`: a proof given here in full;
- `[unverified]`: recall, not checked.

The scripts are in the working tree of `ws/formal`. Their `[computed]` tags meet the evidence standard (a committed script) once the files are committed. Three research notes written for this study (scratch files, not committed) informed it. Every number quoted here was recomputed by the scripts in `adaptive/`, except where a tag says otherwise. Two adversarial verifiers (a proof lens and a simulation lens) reviewed this draft on 2026-12-02. Their defects are fixed in this revision, which keeps the version number because the draft is unreleased; the [Changelog](#changelog) lists each fix.

## 0. What this fixes and what it leaves free

**Fixes:**
- a model of an adaptive procedure (§1): filtration, predictable choices, stopping times, the launched attempt as the unit of accounting, selection, retries, fault recovery and committed seeds;
- three validity notions, and which ECA claim needs which (§1, Table 1.8);
- the theorems that say which guarantees survive selection, retries, recovery, stopping, continuation and composition, and which cannot (§2);
- what a probabilistic bound and an outcome must carry, so that a consumer can account for selection (§3);
- the Gate 1 sampling plan (§4).

**Leaves free:**
- the coordinator's policy;
- the δ-spending schedule, the stopping rule and the confidence-sequence mixture, within the rules of §3. Each is fixed before the run;
- the severity classes and their targets. They are **proposed** here and decided by the owner (D-formal-26, open point).

**Main results, in short.**
1. A deterministic bound survives any selection and any stopping (Theorem 2.1).
2. A probabilistic bound chosen by an adaptive procedure fails with probability at most the **sum of the δs of every attempt launched**, each charged at launch whatever then happens to it: it returns, crashes, times out, is cancelled or is discarded. This holds for every selection rule, with a random number of attempts and any δ-spending schedule fixed before the run (Theorem 2.3). Charging only the candidates received is invalid, because a race, a timeout or a crash can hide exactly the attempts that would have been charged (SIM-11). The sum is tight to first order. The independence product (Šidák) is invalid for candidates launched together or taken from a fixed set. For attempts run one after another, each observed before the next is launched, it holds with fixed δs, but the gain is only second order (Proposition 2.4).
3. The guarantee is **procedure-level**: it bounds P(commit ∧ wrong), not P(wrong | commit). The second can be 1 (Proposition 2.6).
4. **Select, then certify on fresh randomness.** A check whose randomness is independent of everything that chose the candidate gives a bound valid conditionally on every selection event, at the check's own δ, however many attempts were launched (Theorem 2.7). It is not valid conditionally on its own verdict, and so not conditionally on `MET` (SIM-14). Its randomness comes from a per-check nonce that is revealed only after the candidate is frozen. A check seeded from a nonce the engines hold can be defeated completely (SIM-14).
5. **Time-uniform confidence sequences** allow optional stopping and continuation. One stream is charged once, however often it is looked at (Theorems 2.10–2.12).
6. Run-dependent δs compose by adding **spent ledgers or caps fixed in advance**, never reported `δ_commit` values, and a p-form δ never enters a ledger. Adding p-form δs can lose a factor m (Theorem 2.5, SIM-13).
7. **Uncounted retries** (seed grinding) defeat every accounting that reads only the committed record. Grinding 1000 hidden seeds commits a wrong value with probability 0.99996 against a reported 0.01 (SIM-3). A record-only rule that stays valid against every engine valid per attempt must give allowance 1 to every bound that excludes a possible value (Theorem 2.16). Attempts must be committed and counted.
8. **Marginal validity needs a plan fixed in advance**: the δs, and for engines whose noise drifts, the attempts' times and settings (Theorem 2.3(c), SIM-12).
9. Calibration guarantees are marginal over inputs, and at best PAC per calibration epoch, simultaneously over the epoch's bins. A population-scope δ is not conditionally valid when one input is retried. Shift breaks calibration, except a covariate shift with a known likelihood ratio (Theorem 2.14, Rule A-8, SIM-12, SIM-15).
10. **Gate 1** (proposed): zero class-A failures, for a 1% bound at 99% confidence, in 459 runs per case if the plan never allows a re-submission (R = 1). If re-submission under α_i = α/2^i is allowed, the first submission is tested at α/2 and needs 528 runs. Correlated runs are handled exactly by taking one run per independent cluster (host, day). The other tables are in §4.

---

## 1. A model of an adaptive procedure

**Definition 1.1 (procedure, randomness, filtration).** Fix one request `q`. A *procedure* `M` runs in steps `t = 1, 2, …`. Its randomness is `ω = (ω₀, ω₁, ω₂, …)`:
- `ω₀` is fixed before the run. It has two parts. `ω₀'` holds the calibration data and the design of each verifier lineage (fixed, but unknown to `M`). `N` is the committed seed material (Definition 1.5). The split matters in Proposition 2.15: given `N`, an engine seeded from it is deterministic;
- `ωₜ` is the fresh randomness of step `t`: engine noise, a random draw, scheduling, transient faults.

`𝒢ₜ` is the σ-field of everything `M` has observed after step `t`, and `𝒢₀` what it knows at admission (the request and its plan). `(𝒢ₜ)` is a filtration. This is the probability space of `eca.spec.uncertainty` §3 ("over every source of nondeterminism in producing this value for these input references") and of Definition 8.3, made explicit in time `[source: architecture/spec/uncertainty.md §3, §8]`.

**Definition 1.2 (predictable choice, stopping time).** A choice made at step `t` is *predictable* if it is `𝒢ₜ₋₁`-measurable: it uses only what was observed before step `t`. Every action of `M` is predictable: which engine, which input, which δ to request, whether to check, whether to stop. A *stopping time* is a random step `τ ∈ {0, 1, …, ∞}` with `{τ ≤ t} ∈ 𝒢ₜ` for every `t`.

**Definition 1.3 (attempts, candidates, examination, selection).** An *attempt* is a request that `M` makes for a randomized result. Attempts are engine runs, retries, recovery re-executions after a detected fault, alternative engines, alternative bounds on one value, the fallback, and randomized checks. Attempt `k` is *launched* when `M` issues it and assigns it seed index `k` (Definition 1.5). Number attempts `k = 1, 2, …` in launch order; attempts launched together are numbered in any order fixed in advance. `ℋₖ₋₁` is everything `M` has observed when it launches attempt `k`.

An attempt is *examined*, and charged its `δₖ`, **at launch**, whatever then happens to it: it returns a candidate, crashes, times out or is cancelled, or its candidate is discarded. `K` is the number of attempts launched. It is random and possibly unbounded, and `{K ≥ k} ∈ ℋₖ₋₁` because launching is a predictable choice. A *candidate* is a result with a bound that an attempt returns.

`Fₖ` is the event that attempt `k`, if `M` does not interrupt it, returns a bound, runs without an undetected fault, and that bound fails. It is defined at launch. Cancelling an attempt or timing it out cannot enlarge it, and an attempt that crashes returns no bound. A *selection rule* is any random index `S` of a returned candidate, or `none`. No measurability is required of `S`: Theorem 2.3 holds even for a rule that looks at information `M` does not have.

*Why launch, not receipt.* Whether or when an attempt returns can depend on its outcome. Wrong answers may come back first in a race, correct ones may time out, and good runs may crash. Receipt is then not a predictable choice, so the `k`-th *received* candidate is not valid at its engine's δ, and charging only received candidates fails:
- a race of 5 engines, each wrong with probability 0.01, whose wrong answers return first: the first one received is wrong with probability 0.049, while one δ of 0.01 is charged;
- correct attempts time out and are retried up to 100 times: 0.634 against 0.01;
- good attempts crash with probability 0.9 and are re-run, with 5 received candidates charged: 0.382 against 0.05 `[computed: simulate.py SIM-11, exact values]`.

Charging launches restores Theorem 2.3. The race gives 0.049 against 5 × 0.01, and the capped retries give 0.049 against 0.05 `[computed: SIM-11]`. R-SELECT ("in the order examined") and coordinator C-SELECT item 1 ("examined as soon as it receives it") charge on receipt. P-UNC-8 and P-COORD-8 propose the change `[source: architecture/spec/uncertainty.md §8; architecture/spec/coordinator-protocol.md §1.1, working trees read 2026-12-02]`.

**Definition 1.4 (retries, recovery and the fallback are steps of the procedure).** A retry is another attempt. A detected fault (a check rejects, a trap fires, a run crashes) is an observation in `ℋ`. Recovery (rollback and re-execution, another engine, the fallback) launches further attempts. Fault recovery is therefore part of the procedure and of its selection, and attempts launched before a detected fault stay counted. A crashed or timed-out attempt is an observation, not a refund: its δ stays charged (Definition 1.3), and running it again launches a new attempt with a new seed index. A randomized check that crashes and is re-run as an "infrastructure fault" is a new launched check. When the crashes depend on the candidate, charging one check for up to 20 runs lets a wrong candidate pass with probability 0.619 against 0.047 `[computed: SIM-11]`. This is `eca.spec.uncertainty` §3 ("recovery is part of selection"), R-SELECT item 1 and coordinator Rule C-SELECT item 2 `[source: architecture/spec/uncertainty.md §3, §8; architecture/spec/coordinator-protocol.md §1.1]`. Undetected faults are a separate event `U` with `P[U] ≤ δ_fault`. A rollback that restores the random-number state makes the re-executed attempt a **replay** of the one before. A replay is not a fresh attempt (Definition 1.6): its failure probability given the past can be 1 `[reasoned]`.

**Definition 1.5 (seed commitment).** The randomness of a procedure is *committed* when all of the following hold:
1. before the run, a nonce `N` is drawn by a party independent of the engines and of the coordinator (or read from a public randomness beacon), after the request's inputs and the code under test are fixed;
2. before the run, a digest of `N` is recorded in a log of which the auditor holds an authenticated copy. The digest lets that holder check a revealed `N` against it. It does not stop a party that can rewrite the log, and it hides `N` only if `N` has enough entropy, which is a modelling assumption on the hash `[reasoned]`;
3. every attempt's seed is derived as `seed_k = PRF(N, request id, k)`. The attempt indices are consecutive from 1, every index is charged at launch (Definition 1.3), and the index is recorded in provenance. A commit whose seed index is `k` therefore shows that attempts `1, …, k` were launched and charged;
4. seeds are released one at a time, at launch, by a seed service that does not reveal `N` to the engines or to the coordinator before the run ends. Whoever holds `N` can compute every future seed and, for an engine that is deterministic given its seed and input, every future outcome, offline. Conditional validity (Definition 1.6(a)) then fails with respect to that party's history, and only Theorem 2.3(c) with a plan fixed in advance applies `[reasoned]`;
5. a randomized check `j` draws its randomness from its own nonce `N_{v,j}`. The digest of `N_{v,j}` is recorded before the run, and `N_{v,j}` is revealed only after the digest of the candidate it checks has been recorded (commit, then reveal). Alternatively, the check uses a public beacon value published after that digest. `N_{v,j}` is never given to the engines or to the selecting coordinator before the freeze. A check seeded from `N`, which the engines hold, is predictable, and an engine can place a wrong value where the check cannot see it: a fingerprint check mod 101 then accepts the engine's wrong value in 20,000 of 20,000 runs, against 0.0098 with a nonce revealed after the freeze `[computed: SIM-14]`.

*Seed grinding* is any choice of `N` or of a seed after seeing outcomes, and any attempt that is not recorded. Commitment makes attempt counts auditable. A *replay*, meaning a re-execution with a seed index already used, is logged with a replay index. If its result equals the original's (same digest), it adds no evidence and no charge beyond the original's. If it differs, its bound has no conditionally valid δ, and a commit resting on it is charged `unknown` `[reasoned]`. The independence of PRF outputs is a modelling assumption, so a bound that rests on derived seeds is at most `modelled` `[source: architecture/spec/uncertainty.md §6.5 and O8]`.

**Definition 1.6 (validity of an attempt's δ).** Attempt `k`'s `δₖ` is *predictable* if it is fixed before attempt `k` is launched (`ℋₖ₋₁`-measurable). It is:
- (a) **conditionally valid** if `P[Fₖ | ℋₖ₋₁] ≤ δₖ` almost surely. This is the second case of R-SELECT item 2. It needs randomness that is fresh with respect to everything `M` observed, and future seeds that `M` cannot predict (Definition 1.5 item 4). A replay (Definition 1.4) violates it. So does a δ of population scope when one input is retried, because earlier attempts carry information about the input. Retrying one input until a calibrated "narrow" bin appears commits a wrong value with probability 0.064 against a ledger of 0.0056 `[computed: SIM-12]`;
- (b) **marginally valid under a fixed plan** if four conditions hold:
  - `δₖ` is a constant fixed before the run;
  - the `k`-th attempt's engine, input, settings and time, and every action of `M` that can affect the physical noise, are fixed in the plan before the run, or are independent of the noise process;
  - attempt `k`'s failure event `Fₖ` is defined whether or not the attempt is launched, as a potential outcome of the `k`-th draw under those conditions;
  - `P[Fₖ] ≤ δₖ`.

  An attempt timed from the history is not such a potential outcome. A drifting engine is retried at once after a telltale result and otherwise after a wait. Every attempt at a fixed time fails with probability 0.01, yet five attempts commit a wrong value with probability 0.086 against a schedule of 5 × 0.01. At fixed times the probability is 0.0497 `[computed: SIM-12, exact values]`;
- (c) **valid in the p-form** if `δ` is computed after the attempt returns and `P[F ∧ δ ≤ u] ≤ u` for every `u ∈ [0, 1]`. A reported `δ_commit` is of this form. A p-form δ never enters a ledger sum (Rule A-1), because summing p-form δs loses a factor `m` (Theorem 2.5(i)). Summing the `δ_commit` that an engine with internal selection reports gives 0.634 against a ledger of 0.01 `[computed: SIM-13]`.

The *scope* of a δ is either **per input**, a probability over `ω` for this request (uncertainty §3), or **marginal over a declared population** `𝒟` of inputs, as for a calibrated or measured δ (Theorem 2.14, Rule A-8). A δ of population scope enters a ledger only under (b), charged at the marginal failure probability of an attempt, `P[Fₖ]` over `𝒟`, and not at a bin's conditional rate. The resulting guarantee is marginal over `𝒟`. A fixed plan charging 0.005 per attempt holds at 0.040 against 0.05 `[computed: SIM-12]`.

**Definition 1.7 (three validity notions for a committed claim).** Let `C` be the committed bound, if any, `FAIL` the event that it fails, and `δ'` its reported failure probability.
- **V-PROC** (procedure-level, or joint): `P[commit ∧ FAIL] ≤ δ'`, with `δ'` fixed before the run. For a `δ'` that depends on the run, the p-form `P[commit ∧ FAIL ∧ δ' ≤ u] ≤ u` for every `u`.
- **V-SEL** (conditional on selection): `P[FAIL | A] ≤ δ'` for every event `A` with `P[A] > 0` that is determined by how the candidate was selected, that is `A ∈ 𝒢_sel`, the σ-field of everything up to the moment the candidate to be certified is fixed. The commit event is usually not in `𝒢_sel`. When the commit depends on a check's verdict, V-SEL says nothing about `P[FAIL | commit]` (Theorem 2.7).
- **V-TIME** (time-uniform): a sequence of bounds `C₁, C₂, …` on one quantity has `P[∃t: Cₜ fails] ≤ δ'`.

V-TIME implies V-PROC at every commit time, including random ones (Lemma 2.9b). V-SEL implies V-PROC: take `A = Ω`. V-PROC does not imply V-SEL (Proposition 2.6). *Calibration-conditional (PAC)* validity refines V-PROC for calibrated δs: with probability at least `1 − α_cal` over the calibration draw, the δ holds conditionally on that draw (Theorem 2.14) `[reasoned]`.

**Table 1.8 (which ECA claims need which notion).**

| ECA claim | Notion needed | Why |
|---|---|---|
| `eca.req` `REQUIREMENT_MET` with reliability ρ (uncertainty Definitions 8.4, 8.5) | V-PROC: `P[MET ∧ ¬Acc] ≤ 1 − ρ` | Definition 8.4 is a property of the procedure on one input. If the procedure always commits (a deterministic fallback exists), V-PROC is the reliability itself |
| A consumer reads one delivered value's δ as "this value is wrong with probability ≤ δ", for example to weight or multiply it | V-SEL, for events fixed before the check, with the bound delivered whatever the check's verdict | `δ_commit` does not give it (Proposition 2.6). A fresh check gives it for events in `𝒢_sel` (Theorem 2.7). Conditioning on the verdict or on `MET` is not covered: `P[FAIL \| MET] ≤ δ_v / P[MET]`, which reaches 1 (SIM-14) |
| Gate 1 verdicts and intervals (D-formal-26, D-formal-27, D-formal-25), when runs are monitored or a campaign may be extended | V-TIME, or a sample size fixed in advance | Optional stopping (§4) |
| An estimator that samples until it is precise (Monte Carlo, quantum expectation values) | V-TIME, or a union over looks | SIM-5 |
| Composing outputs of several procedures (R-PROB over a pipeline) | V-PROC with caps fixed in advance, or one global ledger | Theorem 2.5 |
| Calibrated or measured δs: Tier 1 bins, `empirical` error models, mutation-tested `δ_defect` | PAC per calibration epoch, with a declared scope | Theorem 2.14, Proposition 2.15 |
| Batch commits of many values (D-formal-35 batching) | FWER (the union bound, the default), or FCR or FDR by the owner's choice | Open question Q4 |
| Supervisor monitors: the 246 trigger, quarantine, link fallback | V-TIME (anytime-valid tests) | Continuous monitoring (§3.4) |

---

## 2. Theorems

### 2.1 Deterministic bounds

**Theorem 2.1 (deterministic bounds survive any selection and stopping).** Call a bound *deterministic* if, given correct execution of the components that produced and checked it, its predicate holds for every outcome of `ω`. Let `ℰ` be the verifier lineages the procedure may rest on, declared in its plan (Proposition 2.15), `Λ` the event that some lineage in `ℰ` is defective, and `U` the event of an undetected fault. Then, for every selection rule `S` and every stopping time, `{the committed deterministic bound fails} ⊆ U ∪ Λ`. So `P[commit ∧ FAIL] ≤ P[U] + P[Λ] ≤ δ_fault + δ_defect`, with `δ_defect = Σ_{ℓ∈ℰ} δ_defect(ℓ)`. Charging only the lineage actually rested on is invalid when that choice depends on the run (Proposition 2.15).

*Proof.* On the complement of `U ∪ Λ`, every deterministic bound produced or established in the run holds for the realized `ω`, because it holds for every `ω`. The committed bound is one of them, whichever index `S` picks and whenever the procedure stops. ∎ `[reasoned]`

This is R-SELECT item 1's "selection among deterministic bounds costs nothing" and coordinator C-SELECT item 3 `[source: architecture/spec/uncertainty.md §8; architecture/spec/coordinator-protocol.md §1.1]`. It is why an a posteriori deterministic verification "resets the chain" (uncertainty §6.7). "Deterministic" means valid for every `ω`. A bound whose δ is reported as 0 because a seed was fixed is **not** deterministic if the seed was chosen: the seed is part of `ω` (Definition 1.5), and choosing it after seeing outcomes is selection (Theorem 2.16).

### 2.2 The union bound under adaptive selection, and δ-spending

**Lemma 2.2 (counting).** Let `(ℋₖ)` be a filtration, `Fₖ` events, `δₖ` `ℋₖ₋₁`-measurable with `P[Fₖ | ℋₖ₋₁] ≤ δₖ`, and `J` a random index with `{J ≥ k} ∈ ℋₖ₋₁` for every `k`. Then `P[⋃_{k≤J} Fₖ] ≤ E[Σ_{k≤J} δₖ]`.

*Proof.* `P[⋃_{k≤J} Fₖ] ≤ Σₖ P[Fₖ ∩ {J ≥ k}] = Σₖ E[1{J ≥ k} · P[Fₖ | ℋₖ₋₁]] ≤ Σₖ E[1{J ≥ k} δₖ] = E[Σ_{k≤J} δₖ]`. The equality uses `{J ≥ k} ∈ ℋₖ₋₁` and the tower property. The last step is monotone convergence. ∎ `[reasoned]`

**Theorem 2.3 (adaptive union bound and δ-spending).** Let the attempts' δs be predictable (Definition 1.6), with `Fₖ`, the number of launched attempts `K`, and `S` as in Definition 1.3. Write `Δₖ = Σ_{j≤k} δⱼ` for the running ledger and `Δ = Δ_K`.
- **(a) Budget form.** If every `δₖ` is conditionally valid and `Δ ≤ D` almost surely, then `P[⋃_{k≤K} Fₖ] ≤ D`. Hence, for **every** selection rule `S`, `P[commit ∧ F_S] ≤ D`.
- **(b) Ledger form (p-form).** If every `δₖ` is conditionally valid, then for every `d ≥ 0` and every `S`: `P[F_S ∧ Δ ≤ d] ≤ d`. In particular, the reported `δ_commit = Δ` is valid in the p-form for the committed bound.
- **(c) Fixed plan, marginal validity.** If every `δₖ` is marginally valid under a fixed plan (Definition 1.6(b)), the conclusions of (a) and (b) hold for every random `K` and every `S`, **under arbitrary dependence** between attempts.
- **(d) δ chosen after seeing the attempt's own score.** In (a) and (b), `δₖ` may depend on an observable score `σₖ` of attempt `k` (for example its Tier 1 confidence bin), if `δₖ` is `ℋₖ₋₁ ∨ σ(σₖ)`-measurable and `P[Fₖ | ℋₖ₋₁, σₖ] ≤ δₖ`. This needs a per-input δ. A bin calibrated over a population is not conditionally valid when one input is retried (Definition 1.6(a)), so (d) does not apply to it then.

*Proof.* (b) Let `J_d = max{k ≤ K: Δₖ ≤ d}`, and `0` if there is none. `Δ` is nondecreasing in `k`, so `{J_d ≥ k} = {K ≥ k} ∩ {Δₖ ≤ d}`, which lies in `ℋₖ₋₁` because `δₖ` is predictable. On `{Δ ≤ d}`, `J_d = K ≥ S`, so `{F_S ∧ Δ ≤ d} ⊆ ⋃_{k≤J_d} Fₖ`. By Lemma 2.2 its probability is at most `E[Δ_{J_d}] ≤ d`.

(a) Lemma 2.2 with `J = K` gives `P[⋃_{k≤K} Fₖ] ≤ E[Δ] ≤ D`, and `F_S ⊆ ⋃_{k≤K} Fₖ`.

(c) Now `J_d = max{k: Δₖ ≤ d}` is a constant. On `{Δ_K ≤ d}`, `S ≤ K ≤ J_d`. So the probability is at most `Σ_{k≤J_d} P[Fₖ] ≤ Δ_{J_d} ≤ d`. That step is Boole's inequality, which needs no independence. It holds because each `Fₖ` is defined for every `k` whether or not attempt `k` is launched, as the outcome of the `k`-th draw under conditions fixed in the plan. If an attempt's time or settings were chosen from the history, the committed failure would be the outcome at a random time, whose probability need not be `δₖ` (SIM-12). For (a), take `d = D`.

(d) Replace `ℋₖ₋₁` by `ℋ'ₖ = ℋₖ₋₁ ∨ σ(σₖ)` in Lemma 2.2. The proof needs only `{J ≥ k} ∈ ℋ'ₖ` and `P[Fₖ | ℋ'ₖ] ≤ δₖ`. Both hold, because `{K ≥ k} ∈ ℋₖ₋₁ ⊆ ℋ'ₖ` and `Δₖ` is `ℋ'ₖ`-measurable. ∎ `[reasoned]`; exact checks of (b) on 300 random adaptive procedures with failures independent of the history, and 300 with conditional failure probabilities below δ that depend on the history; of (c) on 200 random procedures over one latent uniform, with arbitrarily overlapping failure events and stopping rules that read failures and telltales `[computed: test_adaptive_lib.py::test_adaptive_union_bound_p_form_exhaustive, ::test_adaptive_fixed_schedule_marginal_validity_with_dependence]`.

**Relation to R-SELECT and C-SELECT.** R-SELECT item 1 (the accumulated δ), item 2 (a fixed set, or predictable δs that are conditionally valid) and item 3 (no reset) are the hypotheses and the conclusion of (a) and (b). The working-tree proof of Proposition 8.6 ("Adaptive procedure") is (b) with `d = 1 − ρ − δ_fault` `[source: architecture/spec/uncertainty.md §8]`. Coordinator §1.1's argument is (b) applied to every probabilistic event the coordinator counts `[source: architecture/spec/coordinator-protocol.md §1.1, "Why δ_commit is a valid failure probability"]`. Theorem 2.3 adds five things:
1. the simultaneous statement over all launched attempts. Every selection rule is covered: best, first satisfying, recovery, a fallback seeded with the best, and even a rule that looks ahead;
2. the p-form as the meaning of a run-dependent `δ'`;
3. the fixed-plan variant (c), which needs only marginal validity. It is the right tool for engines whose successive attempts may be correlated (analog drift, `1/f` noise), provided that every attempt's engine, input, settings and time are fixed in the plan before the run, or independent of the noise. An attempt timed from the history can land where the noise is bad (SIM-12: 0.086 against 0.05);
4. score-dependent δs (d), for per-input δs. wp1's Tier 1 bins use them: "The `delta` put into a `prob` bound comes from the decision's own confidence bin" `[source: origin/ws/wp1:architecture/proposals/2026-11-30-wp1-uncertainty-framework.md §3.6]`. Those bins are calibrated over a population, so they are not conditionally valid when one input is retried, and (d) does not cover retries with them. Retrying one input until the narrow bin appears commits a wrong value with probability 0.064 against a ledger of 0.0056 `[computed: SIM-12]`. Under retries they need (c), charged at the marginal `P[Fₖ]`, or per-input or history-conditional calibration;
5. the unit of accounting, the launched attempt (Definition 1.3). R-SELECT numbers candidates "in the order examined", and C-SELECT item 1 counts a candidate "as soon as it receives it". Both charge on receipt, which is invalid under races, timeouts and crashes `[computed: SIM-11]`. Proposals P-UNC-8 and P-COORD-8 carry the correction.

**Schedules.** Each is fixed before the run:
- `δₖ = D/K_max` for `k ≤ K_max`;
- the Basel schedule `δₖ = 6D/(π²k²)`, whose sum over `k ≥ 1` is `D`;
- `δₖ = D·2^{−k}`.

Shalev-Shwartz and Ben-David give the same weights for a countable union bound: "one can choose w(n) = 6/(π²n²) or w(n) = 2^−n" (Theorem 7.4, which applies "the union bound over n = 1, 2, …") `[source: https://www.cs.huji.ac.il/~shais/UnderstandingMachineLearning/understanding-machine-learning-theory-algorithms.pdf §7.2, Theorem 7.4]`. Tian and Ramdas call the same rule Alpha-Spending for online error control: it "tests individual hypothesis Hᵢ at level αᵢ := αγᵢ" for "an infinite nonnegative sequence {γᵢ} that sums to one" `[source: https://arxiv.org/abs/1910.04900 §2, eq. (2)]`.

Against an adversary whose attempts fail independently with probability exactly `δₖ`, and which commits the first failure, the Basel schedule commits a failure with probability `1 − Π(1 − 6D/(π²k²)) = 1 − sin(√(6D))/√(6D)`. That is 0.049255 at `D = 0.05`. The identity is Euler's product `sin(πx)/(πx) = Π(1 − x²/k²)` `[unverified: recall]`. Its value was checked against a product truncated at 2·10⁶ terms `[computed: test_adaptive_lib.py::test_adaptive_euler_product]`. A schedule with an unbounded number of attempts is valid, but it does not mean the procedure eventually commits. With self-assessed t-intervals, 91.5% of runs (R2) do not commit within 20 attempts `[computed: simulate.py, SIM-1R2 delta-spending, P(commit) = 0.0848]`.

**Proposition 2.4 (the union bound is first-order tight; when Šidák and per-attempt accounting are invalid).**
- (a) For every `K` and every `δ₁, …, δ_K` with `Σδᵢ ≤ 1`, there are candidates, each valid at its `δᵢ` as a fixed set, whose best-of-K selection commits a wrong value with probability exactly `Σδᵢ`.
- (b) So the independence value `1 − Π(1 − δᵢ)` (Šidák) is not a valid accounting for a fixed set of candidates, nor for attempts launched together, even when each is conditionally valid at its own launch: the candidates of (a) are, because nothing is observed before any of them is launched. For example, `K = 20`, `δ = 0.0025`: the actual probability is 0.05, Šidák gives 0.04883.
- (c) With conditionally valid attempts, per-attempt accounting can be driven to certain failure: retrying a two-point engine (wrong with a narrow bound with probability `δ`) commits a wrong value with probability `1 − (1 − δ)^K → 1`.
- (d) Against independent attempts, the union bound loses only second-order terms: `Σδᵢ − (1 − Π(1 − δᵢ)) ≤ (Σδᵢ)²/2`.
- (e) Šidák is valid for attempts run one after another and observed. Let `Bₖ` be the event that attempt `k` returns a bound that fails (faulty executions included). Suppose `Bₖ` is determined by what `M` observes before it launches attempt `k + 1` (`Bₖ ∈ ℋₖ`, which holds when the bound is observed, since `v*` is a constant), the `δₖ` are constants, `P[Bₖ | ℋₖ₋₁] ≤ δₖ`, and `K ≤ K_max` with `{K ≥ k} ∈ ℋₖ₋₁`. Then `P[⋃_{k≤K} Bₖ] ≤ 1 − Π_{k≤K_max}(1 − δₖ)`. By (d) the gain over the sum is second order, so no rule here relies on it.

*Proof.* (a) Take a latent `U` uniform on `[0, 1)` and disjoint intervals `Iᵢ` of lengths `δᵢ`. Candidate `i` is wrong with a narrow bound if `U ∈ Iᵢ`, and accurate with a wide bound otherwise. Each bound fails with probability `δᵢ`. Best-of-K by width commits a wrong value exactly on `⋃Iᵢ`. (b) follows from (a). Read sequentially, the same candidates are not conditionally valid: `P[F₂ | candidate 1 wide] = δ₂/(1 − δ₁) > δ₂`. (c) The attempts are independent, and the procedure stops at the first narrow bound. (d) By induction, `Π(1 − δᵢ) ≤ 1 − Σδᵢ + Σ_{i<j} δᵢδⱼ`, and `Σ_{i<j} δᵢδⱼ ≤ (Σδᵢ)²/2`. (e) Let `B'ₖ = Bₖ ∩ {K ≥ k}`. Then `B'ₖ ∈ ℋₖ` and `P[B'ₖ | ℋₖ₋₁] ≤ δₖ`. Since `⋂_{k<n} B'ₖᶜ ∈ ℋₙ₋₁`, `P[⋂_{k≤n} B'ₖᶜ] = E[1{⋂_{k<n} B'ₖᶜ}(1 − P[B'ₙ | ℋₙ₋₁])] ≥ (1 − δₙ) P[⋂_{k<n} B'ₖᶜ]`, and induction gives `≥ Π_{k≤n}(1 − δₖ)`. ∎ `[reasoned]`; (a) and (b) measured exactly on the construction, (e) on 300 random procedures `[computed: test_adaptive_lib.py::test_adaptive_union_bound_is_tight_and_sidak_is_not_valid, ::test_adaptive_sidak_valid_for_sequential_observed_attempts]`; (a) and (c) by simulation `[computed: simulate.py SIM-2]`.

So R-SELECT's sum is the right base rule. Tighter rules need an independence model (D-formal-29, Rule A-10), fresh verification (Theorem 2.7) or one anytime stream (Theorem 2.10). Proposition 2.4(e) gives only a second-order gain. This is limit candidate L301 (§6).

### 2.3 Composition, and what the guarantee does not say

**Theorem 2.5 (composing run-dependent δs).**
- **(i)** If `δ₁, …, δ_m` are each valid only in the p-form for events `E₁, …, E_m`, then `P[⋃Eᵢ ∧ Σδᵢ ≤ u] ≤ m·u`, and the factor `m` is attained.
- **(ii)** Weighted Bonferroni is valid: with weights `wᵢ ≥ 0`, `Σwᵢ ≤ 1`, fixed in advance, `P[⋃Eᵢ ∧ maxᵢ δᵢ/wᵢ ≤ u] ≤ u`.
- **(iii)** Two independent coordinator outcomes that each examine one candidate at `δ = s` cost more than either reports. When its bound fails, a run commits it with `δ_commit = s`; otherwise it commits a deterministic fallback with `δ_commit = 0`. Then `P[some committed bound fails ∧ δ¹_commit + δ²_commit ≤ s] = 2s(1 − s)`. Without independence the value is `P[exactly one bound fails]`, anywhere in `[0, 2s]`.
- **(iv)** Composing **spent ledgers** is valid. Number the attempts of all composed procedures in one global launch order, with each δ predictable, and each bound conditionally valid given everything any of the procedures observed before its launch. Then `P[some committed bound fails ∧ Σ_r Δ^r ≤ d] ≤ d`. Composing caps `A_r` fixed in advance is also valid: `P[⋃_r (commit_r ∧ FAIL_r)] ≤ Σ_r A_r`.

*Proof.* (i) Since `δᵢ ≥ 0`, `{⋃Eᵢ ∧ Σδᵢ ≤ u} ⊆ ⋃ᵢ{Eᵢ ∧ δᵢ ≤ u}`. For attainment, take `U` uniform, `Eᵢ = {U ∈ [(i−1)/m, i/m)}`, and `δᵢ = U − (i−1)/m` on `Eᵢ`, 0 elsewhere. Each `δᵢ` is valid in the p-form, and the set in question is `⋃ᵢ[(i−1)/m, (i−1)/m + u]`, of measure `m·u` for `u ≤ 1/m`.

(ii) `{E_S ∧ δ_S/w_S ≤ u} ⊆ ⋃ᵢ{Eᵢ ∧ δᵢ ≤ u·wᵢ}`, whose probability is at most `Σ u·wᵢ ≤ u`.

(iii) The sum is at most `s` exactly when one of the two bounds failed, which for independent runs has probability `2s(1 − s)`.

(iv) The global running sum `Gₖ` is predictable, and `Gₖ ≤ Σ_r Δ^r` for every attempt the composed run launched. Apply Theorem 2.3(b) to the global sequence. The event "some committed bound fails" lies in the union of the `Fₖ` with `Gₖ ≤ Σ_r Δ^r`. Caps: by the union bound over `r`, since each procedure's own V-PROC gives `P[commit_r ∧ FAIL_r] ≤ A_r`. ∎ `[reasoned]`; exact checks `[computed: test_adaptive_lib.py::test_adaptive_composing_posthoc_deltas_loses_factor_m, ::test_adaptive_two_runs_delta_commit_exact; simulate.py SIM-6: 0.0948 against a claimed 0.05, exact 0.095]`.

This answers coordinator open question 2. That draft's "sound only up to a factor 2" is the case `m = 2` of (i) and (iii), and the factor is attained `[source: architecture/spec/coordinator-protocol.md §6, item 2]`. A deterministic fallback reports `δ_commit = 0` after spending its whole allowance. That is why the spent ledger must travel with the outcome (Rule A-1, P-COORD-1).

For the same reason a p-form δ never enters a ledger sum (Rule A-1). An attempt that is itself a procedure, such as an engine with internal selection and an internal fallback, is charged at launch its cap fixed before the call, or its internal attempts are entered one by one in the global order (Theorem 2.5(iv)). Summing the reported `δ_commit` of engine calls retried until one is narrow commits a wrong value with probability 0.634 against a ledger of 0.01. Charging each call its cap of 0.01 stops the coordinator after 5 calls, at 0.049 `[computed: SIM-13]`.

**Proposition 2.6 (the guarantee is procedure-level only).** No accounting by δs can make `P[wrong | commit] ≤ δ'` hold in general. Take the two-point engine of Proposition 2.4(c). Every narrow bound belongs to a wrong value. So any procedure that commits only probabilistic outputs that satisfy the requirement has `P[wrong | commit] = 1` whenever it commits at all, while `P[commit ∧ wrong] ≤ 1 − ρ` holds under R-SELECT. In general, `P[wrong | commit] ≤ (1 − ρ)/P[commit]`.

*Proof.* The first claim is the construction. The second follows from `P[commit ∧ wrong] ≤ 1 − ρ`. ∎ `[reasoned]`

`[computed: simulate.py SIM-1R1. Under R-SELECT, P(commit ∧ wrong) = 0.0077 ≤ 0.05, but P(wrong | commit) = 0.265 (exact 0.2636), the same as with no accounting at all. For normal data, selecting on the sample spread leaves the committed mean's law unchanged: m and s are independent (Cochran's theorem) [unverified: recall]. The closed form built on it matches the simulation.]`

Benjamini and Yekutieli state the same distinction for selected confidence intervals: "even though a 1 − α CI does not offer selective (conditional) coverage, the probability of constructing a noncovering CI is at most α, Pr{θ ∉ CI, CI constructed} ≤ Pr{θ ∉ CI} ≤ α" (eq. (1)). They call conditional coverage after "any selection rule for any set of (unknown) values for the parameters … impossible to achieve" `[source: http://www.math.tau.ac.il/~yekutiel/papers/JASA%20FCR%20prints.pdf §1, eq. (1), Examples 1–2]`. That is a claim supported by their examples, not a theorem for every model. Lee et al. obtain exact conditional coverage when the output law is Gaussian with known covariance and the selection event is a known polyhedron `[source: https://arxiv.org/abs/1311.6238 §5, Theorem 5.2]`, which is not available for black-box engines. This is limit candidate L302.

### 2.4 Fresh verification

**Theorem 2.7 (select, then certify on fresh randomness).** Let `𝒢_sel` be a σ-field that contains everything that determined the candidate value `c` sent to a check: all engine runs, their values and claimed bounds, earlier verdicts, and the selection rule's own randomness. Let `ω_v` be the check's randomness, and `B_v(c, ω_v)` the bound the check establishes for `c`. Assume:
- **(H1)** `ω_v` is independent of `𝒢_sel`;
- **(H2)** for every fixed candidate value `x`, `P[B_v(x, ω_v) fails for x] ≤ δ_v`;
- **(H3)** `B_v` is a function of `x`, of the request's inputs and of `ω_v` only. It does not rest on the engine's probabilistic bound.

Then `P[B_v(c, ω_v) fails | 𝒢_sel] ≤ δ_v` almost surely. Consequently:
- for every selection event `A ∈ 𝒢_sel` with `P[A] > 0`, `P[B_v fails | A] ≤ δ_v` (V-SEL);
- a commit whose bound is `B_v` has `P[commit ∧ FAIL] ≤ δ_v`, however many attempts were launched and however `c` was chosen (V-PROC);
- **not** conditionally on the check's own verdict. When the commit depends on the verdict, the commit event is not in `𝒢_sel`, and `P[B_v fails | pass ∧ A] ≤ δ_v / P[pass | A]` is all that follows. Against an always-wrong engine that commits `MET` only when the check's bound meets the requirement, the check's bound fails with probability 0.025 ≤ 0.05, yet it fails in 210 of 210 `MET` outcomes `[computed: SIM-14]`. This is Proposition 2.6 with the check in the engine's place. Validity conditional on what is delivered holds only when the check's bound is delivered whatever its verdict (the outcome may be `UNMET`), and the consumer conditions only on events in `𝒢_sel`.

*Proof.* The reference `v*` is a fixed function of the request (uncertainty Definition 1.2), so whether the bound fails is a measurable function `φ(c, ω_v)`. Since `c` is `𝒢_sel`-measurable and `ω_v` is independent of `𝒢_sel`, `E[φ(c, ω_v) | 𝒢_sel] = h(c)`, where `h(x) = E[φ(x, ω_v)]`. This substitution follows from Fubini's theorem on the product of the laws of `(𝒢_sel-measurable variables, ω_v)`. By (H2), `h(x) ≤ δ_v` for every `x`. For `A ∈ 𝒢_sel`, `P[fail ∩ A] = E[1_A h(c)] ≤ δ_v P[A]`. ∎ `[reasoned]`

**The independence condition, exactly.** (H1) requires `ω_v` to be independent of the whole of `𝒢_sel`, not only of the candidate's value. It is an independence claim, so it is derived from evidence, not declared (D-formal-29; Rule A-10 lists it). The operational conditions below are necessary, not sufficient:
- the check's randomness is drawn **after** `c` is fixed (its digest recorded), from a per-check nonce revealed only then, or from a beacon value published after it (Definition 1.5 item 5). A check seeded from `N`, which the engines hold, is predictable. A fingerprint check mod 101 (`δ_v = 1/101` for every fixed `x`) then accepts the engine's wrong value in 20,000 of 20,000 runs, against 0.0098 with a nonce revealed after the freeze `[computed: SIM-14]`;
- the source is one that the engines and the coordinator can neither influence nor predict;
- it shares no physical source, apparatus, offset or drift with any engine run that the selection saw. A per-request offset shared by the engine's samples and the verifier's samples keeps (H2) exact. Yet given that the selected candidate is wrong, the bound fails with probability 0.106, against 0.024 with independent offsets `[computed: SIM-14]`;
- its data overlap no data that the selection touched, including a finite pool that both draw from. The best of 200 no-signal predictors is chosen on half of a 4,000-row pool and then checked on 2,000 rows drawn from the whole pool. It passes with probability 0.376, against `δ_v = 0.047` on fresh rows `[computed: SIM-14]`;
- it is used for no earlier check whose outcome could have influenced `c`.

The procedure-level records do not reveal such a leak: with the shared offset, `P(commit ∧ wrong)` is 0.0029, far below 0.05 `[computed: SIM-14, field p_commit_and_wrong]`. A leak shows only in events that carry information about the candidate, such as `{|c − v*| > ε}`, which SIM-1 now also reports.

The check is conditionally valid **given the selection**, not given its own verdict: `P[fail | pass ∧ A] ≤ δ_v / P[pass | A]`. Fithian, Sun and Taylor give the same principle for selective inference: if "the randomness in selecting M and H₀ is independent of the data used for inference", then a nominal test controls the selective error, and "If selection depends on Y1 only, then any nominal level-α test based on the value of Y2" does `[source: https://arxiv.org/abs/1410.2597 §1.1, eqs. (3)–(4)]`. They also show that data splitting is usually inadmissible (§1.2, §3). In ECA terms, a fresh check is valid but not always the most efficient use of the samples.

**Corollary 2.7.1 (repeated fresh checks).** Let check `j` draw `ω_{v,j}` independent of everything observed before it, with a predictable `δ_{v,j}` and (H2)–(H3) for each check. Then `P[some check's bound fails ∧ Σ_{j run} δ_{v,j} ≤ d] ≤ d`. *Proof:* Theorem 2.3(b) applied to the sequence of checks, with the filtration of everything observed. ∎ `[reasoned]`

**Corollary 2.7.2 (accounting under a certify-only policy).** Suppose the procedure declares **before the run** that every probabilistic commit rests only on fresh checks satisfying (H1)–(H3). Then the selection part of its `δ_commit` is the sum over the checks launched, and the engines' δs need not be charged. The result is V-PROC, and V-SEL for events in `𝒢_sel`. It is not validity conditional on `MET` (Theorem 2.7). Without that declaration, a procedure that may commit either an engine's bound or a check's bound is choosing between bounds after seeing them. That is a selection (uncertainty Rule 6.3), and it pays the sum of both ledgers.

*Proof.* Under the declaration, the failure event of any commit lies in `Λ ∪ ⋃_j F'_j`, where `F'_j` is check `j`'s failure, and Corollary 2.7.1 applies. Without it, choosing the engine's bound when it failed and the check's bound when that one failed fails with probability `P[F ∪ F']`, which can exceed either δ alone. ∎ `[reasoned]`

`[computed: simulate.py SIM-1.]` The procedure selects with the invalid per-attempt rule, then certifies on fresh samples.
- Regime R2 (20 samples per attempt, `ε = 0.4`; the verifier uses 80 fresh samples):
  - P(commit ∧ wrong) = 0.00057, against a claimed 0.05;
  - the verifier's bound fails with probability 0.0072 conditionally on selection at attempt 2 or later, and 0.023 conditionally on the selected candidate being wrong (both claimed 0.05);
  - P(commit) = 0.52, against 0.0115 for R-SELECT at the same allowance. The comparison is not at equal cost, because select-then-certify draws 80 more samples per run.
- R1 (5 samples per attempt, verifier 20 samples): P(commit) = 0.085, against 0.029 (20 more samples per run). Conditionally on the selected candidate being wrong, the verifier's bound fails with probability 0.023.
- Hidden grinding by the engine (SIM-3) does not defeat the fresh check: 0.0013 against a claimed 0.05.

The check's own bound keeps its own assumptions. Here it is a t-interval, so normality makes it `modelled`. Freshness does not raise a derivation.

**Theorem 2.8 (reusing a check's sample with bit-only feedback).** Let one verification sample `Z` be drawn once, independent of the procedure's other randomness `R`. Each check returns exactly one bit, pass or not pass. Every non-pass outcome is indistinguishable to everything that chooses later candidates: there is no error code, grade, "inconclusive" verdict, timeout or timing difference. The loop runs over the sample's **whole lifetime**, across every request that uses it, and stops at the first pass. The δ schedule `δ_{v,j}(R)` and the candidate generation are functions of `R` and of earlier verdicts. If `P_Z[x passes ∧ its bound fails] ≤ δ_{v,j}(R)` for every fixed `x`, then

`P[commit ∧ the committed bound fails] ≤ E_R[Σ_{j≤J⁰(R)} δ_{v,j}(R)]`,

where `J⁰(R)` is the number of checks run when every check fails. In particular the bound is at most `D` when that sum is at most `D` for every `R`. If a non-pass outcome can take `r` distinguishable values and the δ schedule is still a function of `R`, the bound becomes `E_R[Σ_{j≤J_max(R)} r^{j−1} δ_{v,j}(R)]`, where `J_max(R)` is the largest number of checks run on any transcript.

*Proof.* Let `c⁰_j(R)` be the candidate submitted at check `j` if all earlier checks failed. It is well defined, because on that event the verdicts seen so far are all "not pass", a single transcript. On `{check j runs}`, `c_j = c⁰_j(R)`. So `{commit ∧ fail} ⊆ ⋃_{j≤J⁰(R)} {c⁰_j(R) passes ∧ its bound fails}`. By the independence of `Z` and `R`, the `j`-th event has probability `E_R[1{j ≤ J⁰(R)} P_Z(x passes ∧ fails)|_{x=c⁰_j(R)}] ≤ E_R[1{j ≤ J⁰(R)} δ_{v,j}(R)]`, and summing over `j` gives the bound. With `r` non-pass values, the candidate at check `j` is a function of `R` and of one of `r^{j−1}` transcripts, and the union runs over all of them. ∎ `[reasoned]`; both bounds are attained exactly on a 64-point sample: 3/64 bit-only, 7/64 with two non-pass verdicts, over 3 checks `[computed: test_adaptive_lib.py::test_adaptive_bit_only_reuse_and_transcript_bound]`.

This is Dwork et al.'s description-length argument, "P[S ∈ R(A(S))] ≤ |Y| · β", with one transcript per round in the bit-only case `[source: https://arxiv.org/abs/1506.02629 §2.3, Theorem 9]`.

**Lifetime.** A sample reused across requests is one loop. Once any request passes a candidate on it, resubmitting that candidate passes every later request on the same sample. So the sample is retired at its first pass in any request, and all checks ever run on it are charged against one lifetime budget. That budget is recorded as a pre-run event per sample, listed in the `eligible` field of every request that uses the sample (Rule A-1, Proposition 2.15).

The theorem fails as soon as a check's output carries more than one bit to later candidates (a residual, a verified bound's value, a seeded "best", a second non-pass verdict, an error code, a timeout or timing), or as soon as the loop continues after a pass. `[computed: simulate.py SIM-7]` The task has no signal (true accuracy 1/2), and a check passes at 1092 or more correct out of a holdout of 2000 (the Hoeffding threshold for β = A/K, with A = 0.05 and K = 200 checks). The false-commit probabilities, all claimed at 0.05, are:
- 200 checks, each on a fresh holdout: 0.0042 (exact 0.0042);
- one reused holdout, bit-only verdicts, an attacker who builds its last candidate from the transcript: 5 of 2,000;
- one reused holdout with three verdicts FAIL / INCONCLUSIVE / PASS and no numbers: 1,995 of 2,000;
- one reused holdout with the accuracies fed back: a majority vote of the candidates that looked good passes in 400 of 400 trials, with mean holdout accuracy 0.571. On fresh holdouts the same candidates pass 7 of 200,000 checks (exact rate 2.1·10⁻⁵);
- one sample reused across requests, each request bit-only, stopped at its own first pass and charged 0.05: the request after 50 earlier ones commits a no-signal candidate with probability 0.194 (exact 0.1939). The same sample run as one loop over its lifetime gives 0.0042.

No mechanism fixes this in general. Hardt and Ullman: "under a standard hardness assumption, there is no computationally efficient algorithm that given n samples from an unknown distribution can give valid answers to n^{3+o(1)} adaptively chosen statistical queries" `[source: https://arxiv.org/abs/1408.1655, abstract]`. Steinke and Ullman: "There is no oracle (even a computationally unbounded one)" that, given `n` samples in dimension `d = O(n²)`, is accurate on `O(n²)` adaptively chosen queries `[source: https://arxiv.org/abs/1410.1228 §1, Theorem 1.2 (informal)]`. This is limit candidate L305.

### 2.5 Time-uniform bounds: optional stopping and continuation

**Theorem 2.9 (Ville's inequality)** `[source: https://arxiv.org/abs/1808.03204 §2, Lemma 1, eq. (2.11)]`. "If (L_t) is a nonnegative supermartingale with respect to the filtration (F_t), then for any a > 0, we have P₀(∃t ∈ T : L_t ≥ a) ≤ L₀/a."

**Lemma 2.9b (stopping times and random times)** `[source: https://arxiv.org/abs/1810.08240v10 §6 ("Implications for sequential hypothesis testing"), Lemma 3, proved in §C.4; re-read 2026-12-02]`. For an adapted sequence of events `(Aₜ)`, the following are equivalent: "(a) P(⋃ₜ Aₜ) ≤ α. (b) P(A_T) ≤ α for all random (not necessarily stopping) times T. (c) P(A_τ) ≤ α for all stopping times τ, possibly infinite."

**Theorem 2.10 (confidence sequences permit optional stopping and continuation).** For each parameter value `θ`, let `(M^θ_t)` be a test supermartingale (nonnegative, `M^θ_0 = 1`) under every law `P` with `φ(P) = θ`, and set `Cₜ = {θ: M^θ_t < 1/α}`. Then:
- (a) `P[∀t: φ(P) ∈ Cₜ] ≥ 1 − α`, and `P[φ(P) ∈ C_T] ≥ 1 − α` for every random time `T`;
- (b) **one stream is charged once**: if an engine's successive bounds are the states `Cₜ` of one such sequence, a procedure may look at them any number of times and commit any of them at any random time, and the committed one fails with probability at most `α`. R-SELECT may charge `α` once for the stream, not once per look;
- (c) **optional continuation**: the decision to collect more data may depend on all data so far.

*Proof.* (a) `{∃t: φ(P) ∉ Cₜ} = {∃t: M^{φ(P)}_t ≥ 1/α}`, whose probability is at most `α` by Theorem 2.9. Lemma 2.9b gives the random-time form. (b) The failure of any looked-at state lies in `{∃t: φ(P) ∉ Cₜ}`. (c) The event in (a) is the same whatever the continuation rule. ∎ `[reasoned]`

Ramdas, Grünwald, Vovk and Shafer define a confidence sequence this way (eq. (12)), and note that "Confidence sequences remain valid under continuous monitoring (or peeking) and optional stopping, but confidence sets require the sample size or the stopping time to be fixed in advance of seeing any data" `[source: https://arxiv.org/abs/2210.01948 §2.8, eq. (12)]`. Howard et al. list the properties "(P2) Unbounded sample size … (P3) Arbitrary stopping rules", which "come at a numerical cost of less than doubling the fixed-sample, asymptotic interval width" `[source: https://arxiv.org/abs/1810.08240 §1]`.

A fixed-n interval reported at a data-dependent n is not one of these. `[computed: simulate.py SIM-5]` With normal samples and stopping at the first `n ≥ 3` with a 95% t half-width ≤ 0.5, the interval misses the mean with probability 0.098 (claimed 0.05). Counting every look as a candidate, at level `6·0.05/(π²n²)` (Theorem 2.3(c), a union over looks), misses with probability 0.0023, at a mean `n` of 96 instead of 16. A fixed `n = 20` misses with probability 0.049.

**Sub-Gaussian streams.** For observations bounded in `[a, b]`, Howard et al. use "a two-sided normal mixture boundary (14) with variance process V_t = (b − a)² t/4", where `u(v) = √((v + ρ) log((v + ρ)/(α²ρ)))` and `ρ` is fixed in advance `[source: https://arxiv.org/abs/1810.08240 §3.2, eq. (14) with l₀ = 1 (scalar case, Definition 1); §5, "Hoeffding strategy", citing Hoeffding (1963), which was not opened]`. The boundary has a two-line proof. Mixing `exp(λSₜ − λ²v/2)` over `λ ~ N(0, 1/ρ)` gives `√(ρ/(v+ρ)) · exp(Sₜ²/(2(v+ρ)))`. Setting this to `1/α` gives `u(v)`, and Theorem 2.9 applies `[reasoned]`.

**Theorem 2.11 (Bernoulli confidence sequence by a beta-binomial mixture).** Let the runs `X₁, X₂, …` be Bernoulli, each with conditional failure probability `p₀` given the past. Fix a prior `Beta(a, b)` before the data. Then

`Mₙ(p₀) = [B(a + Sₙ, b + n − Sₙ)/B(a, b)] / [p₀^{Sₙ}(1 − p₀)^{n−Sₙ}]`, with `Sₙ = Σ_{t≤n} Xₜ`,

is a test martingale. `Cₙ = {p₀: Mₙ(p₀) < 1/α}` is a `(1 − α)` confidence sequence, and each `Cₙ` is an interval that contains `Sₙ/n`.

*Proof.* For each `q ∈ (0, 1)`, `Πₜ (q/p₀)^{Xₜ}((1−q)/(1−p₀))^{1−Xₜ}` is a test martingale under `p₀`: each factor has conditional mean `p₀·q/p₀ + (1 − p₀)(1 − q)/(1 − p₀) = 1`. This is the likelihood-ratio form of `[source: https://arxiv.org/abs/2210.01948 §2.2, eqs. (3)–(5)]`. A mixture over `q` with a fixed prior is a martingale, by Fubini. The integral `∫ q^S(1−q)^{n−S} dBeta(a, b)` equals `B(a + S, b + n − S)/B(a, b)`. Theorem 2.10 then gives the confidence sequence.

`log Mₙ(p₀) = const − S log p₀ − (n − S) log(1 − p₀)` is convex in `p₀`, so the sublevel set is an interval. At `p₀ = S/n`, the marginal likelihood is at most the maximum likelihood `(S/n)^S (1 − S/n)^{n−S}`, so `Mₙ(S/n) ≤ 1 < 1/α`. ∎ `[reasoned]`

`[computed: test_adaptive_lib.py::test_adaptive_beta_binomial_is_a_martingale, ::test_adaptive_beta_binomial_cs_time_uniform_exact (exact dynamic programming over (n, S) up to n = 4000: P(∃n: p₀ ∉ Cₙ) ≤ α)]`. Howard et al. give the general sub-Bernoulli version: "Simpler versions of this boundary have long been studied for i.i.d. Bernoulli sampling (Ville, 1939; Robbins, 1970; Lai, 1976b …)" `[source: https://arxiv.org/abs/1810.08240 Appendix A.3, Propositions 7–8; Robbins 1970 and Lai 1976 not opened]`. For bounded scores that are not Bernoulli, Waudby-Smith and Ramdas build confidence sequences by betting: the capital process `Kₜ(m) = Π(1 + λᵢ(m)(Xᵢ − m))`, with `λᵢ(m)` predictable and in `(−1/(1 − m), 1/m)`, for observations in `[0, 1]` with conditional mean `µ`. Used as the nonnegative martingale in their Theorem 1, it shows that `Bₜ := {m ∈ [0, 1] : Kₜ(m) < 1/α}` "forms a (1 − α)-CS for µ" `[source: https://arxiv.org/abs/2010.09686v7 §4, eq. (23); §4.4, first paragraph; Theorem 1 (the 4-step procedure); re-read 2026-12-02]`. Their Theorem 3 is the hedged special case. For Bernoulli data, betting with the Bayes predictive probability is exactly this mixture, so choosing a betting strategy and choosing a prior are the same design decision. Each must be fixed in the plan `[reasoned: with X ∈ {0,1}, λ = (q − m)/(m(1 − m)) gives the factors q/m and (1 − q)/(1 − m)]`.

**Theorem 2.12 (a one-sided sequential test for "failure rate below p_max": SEQ-Z).** Fix weights `wⱼ ≥ 0`, `Σwⱼ = 1`, and alternatives `qⱼ ∈ [0, p_max)`, before the data. Then

`Mₙ = Σⱼ wⱼ Π_{t≤n} (qⱼ/p_max)^{Xₜ}((1 − qⱼ)/(1 − p_max))^{1−Xₜ}`

is a test supermartingale under **every** process whose conditional failure probability `pₜ` is at least `p_max` at every run. So `P[∃n: Mₙ ≥ 1/α] ≤ α`. The mirror test, with `qⱼ > p_max`, is a test supermartingale under `pₜ ≤ p_max` for every `t`.

*Proof.* The conditional mean of a factor is `g(pₜ) = pₜqⱼ/p_max + (1 − pₜ)(1 − qⱼ)/(1 − p_max)`. This is linear in `pₜ`, with `g(p_max) = 1` and slope `qⱼ/p_max − (1 − qⱼ)/(1 − p_max) < 0` when `qⱼ < p_max`, so `g(pₜ) ≤ 1` for `pₜ ≥ p_max`. For `qⱼ = 0`, the factor is `(1 − Xₜ)/(1 − p_max)`, with mean `(1 − pₜ)/(1 − p_max) ≤ 1`. A product of conditional e-values is a test supermartingale (Theorem 2.13(b)), and a fixed convex combination of test supermartingales is one. Theorem 2.9 finishes. ∎ `[reasoned]`; one-step factors and Ville checked exactly `[computed: test_adaptive_lib.py::test_adaptive_seqz_one_step_supermartingale, ::test_adaptive_seqz_ville_exact]`.

The design in `adaptive_lib.OneSidedMixture` puts half the weight at `q = 0`, and the rest equally on `q = p_max·{1/2, 1/4, 1/10, 1/20, 1/50, 1/100, 1/300, 1/1000}`. Under drift, rejecting the composite null shows only that `pₜ < p_max` for some runs. The Gate 1 claim therefore needs the variability model of §4.2.

**Group-sequential alternative.** Lan and DeMets spend α over decision times: "The boundary at a decision time is determined by α*(t), and by past and current decision times, but does not depend on the future decision times or the total number of decision times", and "Clearly, choice of α*(t) should be made before the data are monitored" `[source: Biometrika 70(3) 1983, read from the JSTOR scan at https://eclass-b.uoa.gr/modules/document/file.php/MATH301/PracticalSession3/Lan_DeMets_1983.pdf, Summary and §3]`. It assumes Brownian motion on information time, with the planned maximum at `t = 1`, so α is used up at the planned maximum. Ramdas et al. contrast it with e-processes: group-sequential methods "typically require a pre-specified final sample size, and a prespecified set of times at which one looks at the data. In contrast, e-processes can be updated as long as new data is available" `[source: https://arxiv.org/abs/2210.01948 §8.1.2]`. §4 uses fixed-n plans and SEQ-Z, and keeps Lan–DeMets as an option (open question Q9).

### 2.6 E-values

**Theorem 2.13 (composing evidence).**
- **(a) Definition.** "an e-variable is an extended random variable E : Ω → [0, ∞] satisfying E_Q[E] ≤ 1" `[source: https://arxiv.org/abs/1912.06116 §2]`. By Markov's inequality, `P[E ≥ 1/δ] ≤ δ`.
- **(b) Sequential products.** If `E⁽ᵐ⁾` satisfies `E[E⁽ᵐ⁾ | ℱ⁽ᵐ⁻¹⁾] ≤ 1` under the null, the running product is a test supermartingale. Its value at any stopping time is an e-value, and "P(there exists m such that E^(m) ≥ 1/α) ≤ α". Each factor may be constructed "on demand just before round m, as a function of all available information so far" `[source: https://arxiv.org/abs/1906.07801 §1.3, Definition 1, Proposition 2, Corollary 1]`. *Proof of the supermartingale step:* `E[Πⱼ₌₁^m E⁽ʲ⁾ | ℱ⁽ᵐ⁻¹⁾] = Πⱼ₌₁^{m−1} E⁽ʲ⁾ · E[E⁽ᵐ⁾ | ℱ⁽ᵐ⁻¹⁾] ≤ Πⱼ₌₁^{m−1} E⁽ʲ⁾`. ∎ `[reasoned]`
- **(c) Averages under arbitrary dependence.** Any fixed convex combination of e-values is an e-value, by linearity of expectation. "The arithmetic mean M_K essentially dominates any symmetric e-merging function" `[source: https://arxiv.org/abs/1912.06116 §3, Proposition 3.1]`. `(E₁ + E₂)/2` is an e-value "even if E₁ and E₂ are dependent", but "the e-values to mix and the weights for the mixture must be chosen without looking at the data" `[source: https://arxiv.org/abs/2210.01948 §2.9]`. The product of two dependent e-values need not be one: with `E₁ = E₂ = 2·1{X = 0}` and `X ~ Bernoulli(1/2)`, `E[E₁E₂] = 2` `[computed: test_adaptive_lib.py::test_adaptive_e_values_products_and_averages]`.
- **(d) Calibration.** "A decreasing function f : [0,1] → [0,∞] is a calibrator if and only if ∫₀¹ f ≤ 1", for example `κp^{κ−1}`. `min(1, 1/e)` "is the only admissible e-to-p calibrator". The VS bound `−exp(−1)/(p ln p)` "is not a valid e-value" `[source: https://arxiv.org/abs/1912.06116 §2, Propositions 2.1–2.2]`.
- **(e) Data-driven α.** A δ computed from the data is not a conditional probability. Grünwald: a fully conditional reading of a post-hoc α̂ "is only correct if the priors can be fully trusted … It would definitely be incorrect if we set α̂|Y either to a p-value or the reciprocal of an e-value" `[source: https://arxiv.org/abs/2205.00901 §5, "Roving α revisited"]`. Koning: "p is a post-hoc p-value if and only if E[1/p] ≤ 1" `[source: https://arxiv.org/abs/2312.08040 Theorem 2]`.

  `δ_commit` is valid in the p-form (Theorem 2.3(b)) but fails the analogue of Koning's criterion. For the retry-until-wrong adversary (per-attempt `δ = 0.001`, cap 0.05), `E[1{fail}/δ_commit] = Σ_{i≤50} (1 − δ)^{i−1}/i = 4.45 > 1` `[computed: simulate.py SIM-6, test_adaptive_lib.py::test_adaptive_delta_commit_is_not_posthoc]`.

**Consequences for ECA** `[reasoned]`:
- evidence for one requirement from stages run one after another, each conditionally valid given the earlier ones, multiplies;
- evidence from two verifier lineages that saw the same data is averaged, never multiplied;
- a verifier that produces p-values converts them with an admissible calibrator, never with the VS bound;
- `δ_commit` is compared with a threshold fixed before the run, and nothing is scaled by `1/δ_commit`.

### 2.7 Calibration, conformal guarantees and shift

**Theorem 2.14 (calibration needs exchangeability; what survives under shift).**
- **(a) Rank lemma.** If the scores `U₁, …, U_{n+1}` are exchangeable and `U₍ₖ₎` is the `k`-th smallest of the first `n`, then `P[U_{n+1} ≤ U₍ₖ₎] ≥ k/(n+1)`. So, for `α ≥ 1/(n+1)`, `k = ⌈(n+1)(1 − α)⌉ ≤ n` gives coverage at least `1 − α`. For `α < 1/(n+1)`, no order statistic of `n` scores suffices.

  *Proof.* Break ties uniformly at random. By exchangeability, the rank of `U_{n+1}` among all `n + 1` scores is uniform on `{1, …, n+1}`, and `U_{n+1} ≤ U₍ₖ₎` whenever that rank is at most `k`. ∎ `[reasoned]`

  This is Lei et al.'s eq. (2): "by exchangeability, the rank of U_{n+1} … is uniformly distributed" `[source: https://arxiv.org/abs/1604.04173 §2, eq. (2), Theorem 2.2]`.
- **(b) The guarantee is marginal, and per calibration epoch it is PAC at best.** The probability in (a) is over the calibration draw and the test point together. For continuous i.i.d. scores, the conditional coverage of one fixed calibration (one *epoch*) is `F(U₍ₖ₎) ~ Beta(k, n + 1 − k)`. So `P[epoch coverage < 1 − ε] = I_{1−ε}(k, n + 1 − k)`.

  *Proof.* The `F(Uᵢ)` are i.i.d. uniform, and `P[U₍ₖ₎ ≤ t] = P[Bin(n, F(t)) ≥ k] = I_{F(t)}(k, n − k + 1)`, the binomial–beta identity. ∎ `[reasoned]`

  With `n = 50` and `α = 0.1`, 43% of epochs cover less than 0.9 `[computed: simulate.py SIM-8, exact 0.4312]`. Vovk's training-conditional result gives the PAC version: an inductive conformal predictor is `(E, δ)`-valid if `E ≥ ε + √(−ln δ/(2n))` (Proposition 2a), or under the exact binomial condition of Proposition 2b `[source: https://arxiv.org/abs/1209.2673 §3, Propositions 2a–2b]`. Choosing `k` with `I_{1−ε}(k, n+1−k) ≤ δ_cal` (`n = 200`, `k = 188`) gives `P[epoch coverage < 0.9] = I_{0.9}(188, 13) = 0.0320 ≤ 0.05` (Monte Carlo 0.0303) `[computed: SIM-8]`.
- **(c) There is no per-input distribution-free validity.** Lei et al.: the guarantees "should not be confused with … conditional coverage, which … cannot be achieved by finite-length prediction intervals without regularity and consistency assumptions" `[source: https://arxiv.org/abs/1604.04173 Remark 2.3]`. Vovk's Proposition 4: object-conditional validity at non-atoms forces infinite intervals in regression `[source: https://arxiv.org/abs/1209.2673 §5, Proposition 4]`. This is limit candidate L304.
- **(d) A covariate shift with a known ratio survives.** If only the input law changes and `w = dP̃_X/dP_X` is known (up to a constant), weighted conformal prediction keeps coverage `≥ 1 − α` `[source: https://arxiv.org/abs/1904.06019 §2, model (6), Corollary 1]`. Estimated weights give no theorem, so the bound is at most `modelled`. `[computed: SIM-8]` With `X_cal ~ N(0, 1)`, `X_test ~ N(1, 1)` and heteroscedastic noise, unweighted conformal miscovers with probability 0.251 (nominal 0.1), and weighted conformal with `w(x) = e^{x − 1/2}` with probability 0.085.
- **(e) A general shift costs an unknowable gap.** Barber et al.: with prespecified weights, coverage `≥ 1 − α − Σᵢ w̃ᵢ d_TV(R(Z), R(Zⁱ))` `[source: https://arxiv.org/abs/2202.13415 §4.1, Theorem 2]`. The TV terms cannot be checked at run time, so such a bound is `modelled`. Weights chosen from the data, for example an epoch boundary set by a data-driven 246 alarm, need the terms conditional on the weights.
- **(f) Adaptive conformal inference controls a long-run frequency, not a per-value δ.** "Proposition 4.1 puts no constraints on the data generating distribution", and bounds `|(1/T)Σ errₜ − α|` by `(max{α₁, 1 − α₁} + γ)/(Tγ)` `[source: https://arxiv.org/abs/2106.00170 §4.1, Proposition 4.1]`. Its outputs cannot carry `prob.*` with `δ = α`.
- **(g) A change in `P(score | input)` breaks calibration, and no reweighting by the input repairs it.** `[computed: SIM-8]` Scaling the test scores by 1.5 gives miscoverage 0.207 against a nominal 0.1.

**Proposition 2.15 (pre-run events are charged over the eligible set).** Some failure events are fixed by the pre-run component `ω₀'` (Definition 1.1): a calibration epoch whose PAC statement fails (`bad_e`, `P ≤ α_cal(e)`), a verifier lineage with a design defect (`bad_ℓ`, `P ≤ δ_defect(ℓ)`), or a reused check sample whose lifetime budget fails (Theorem 2.8). Let `ℰ` be the set of epochs, lineages and samples the procedure may use, declared in its plan, and `G = ⋂_{x∈ℰ} bad_xᶜ` the good event. Assume:
- **(H-pre)** for every attempt `k`, `P[Fₖ | ℋₖ₋₁ ∨ σ(ω₀')] ≤ δₖ` on `G`. Here `Fₖ` includes a check of an eligible lineage passing a wrong value through a per-check miss (Rule A-9 item 4).

(H-pre) says that, on the good event, every attempt's δ stays valid given the pre-run component. It holds when the seed material and the fresh randomness are independent of `ω₀'` and each δ is valid for every good `ω₀'`. It fails when an engine's errors concentrate where a lineage or a calibration is weak, for example an engine optimized against a lineage (Rule A-9 item 6). That is an independence claim between engines and lineages, and it needs evidence, like every other independence claim (D-formal-29, Rule A-10). Then the probability that a committed bound fails is at most `δ_fault + Σ_{x∈ℰ} α(x) + D`, where `D` is the selection part (Theorem 2.3). Charging only the members actually rested on is invalid when that choice depends on the run.

*Proof.* Do not condition on all of `ω₀`: it holds the seed material `N`, and given `N` an engine seeded from it is deterministic, so `P[Fₖ | ℋₖ₋₁, N] ∈ {0, 1}` and Theorem 2.3's hypothesis fails. Instead, since `G ∈ σ(ω₀')`, the tower property and (H-pre) give `P[Fₖ ∩ G | ℋₖ₋₁] = E[1_G P[Fₖ | ℋₖ₋₁ ∨ σ(ω₀')] | ℋₖ₋₁] ≤ δₖ`. A committed bound fails only on `U`, on `Gᶜ`, or on `G ∩ F_S`. Lemma 2.2 applied to the events `Fₖ ∩ G`, as in Theorem 2.3, bounds the last by `D`. So the probability is at most `P[U] + P[Gᶜ] + D ≤ δ_fault + Σ_{x∈ℰ} α(x) + D`.

Counterexample to charging only what was rested on: take two lineages, each defective with probability `t`, **independently**. A defective lineage accepts a wrong candidate, a sound one rejects it. A procedure that consults both and rests on whichever accepted reports `t`, but is wrong with probability `2t − t²`. Without the independence assumption the value lies anywhere in `[t, 2t]`, and the charge over the eligible set, `2t`, is valid in every case. The run's history can carry information about a pre-run event, so `P[bad_x | ℋ]` need not stay below `α(x)`. ∎ `[reasoned]`; the counterexample's arithmetic under its stated assumptions `[computed: test_adaptive_lib.py::test_adaptive_pre_run_events_charged_over_eligible_set]`.

Within one epoch, `α_cal(e)` must bound the probability that **any** δ computed from the epoch is invalid. If each of `B` bins carries its own upper confidence bound at `α_cal`, retries can land the commit in the bin with the smallest δ, and that bin's δ is too small whenever any bin's is. With 10 bins of 200 points each, this happens with probability 0.235, against `α_cal = 0.05` charged once. Each bin's UCB at `α_cal/B` restores it: 0.023 `[computed: SIM-15]`.

With one fixed lineage and one fixed epoch, as in coordinator draft.4 §1.3, the eligible set is exactly the set rested on.

### 2.8 Uncounted retries

**Theorem 2.16 (impossibility of record-only accounting under uncounted retries).** Let `δ ∈ (0, 1)`.
- **(a)** Take the two-point engine: a uniform seed in a space `Ω_s`, a set `B ⊂ Ω_s` of "bad" seeds with `|B|/|Ω_s| = δ`, and on a bad seed a wrong value with a narrow bound (which satisfies the requirement). Otherwise the value is accurate with a wide bound. Each attempt's bound is valid at `δ`. A procedure that grinds `G` hidden seeds and commits the first narrow result commits a wrong value with probability `1 − (1 − δ)^G` while reporting `δ`. With unbounded grinding the probability tends to 1.
- **(b)** Let the seed space `Ω_s` be finite with the uniform law and `δ ≥ 1/|Ω_s|`. Let `𝒱` be the set of reference values the request may have, with at least two elements, such that the consumer's record does not determine `v*`. A *record* is (value `w`, bound `b`, claimed δ, seed `s`), and a *record-only rule* assigns it an allowance `a(rec) ∈ [0, 1]`. Call the rule *valid against grinding* if, for every engine whose per-attempt bound is valid at `δ`, every `v* ∈ 𝒱`, every procedure that runs any number of attempts on seeds it does not record and commits one of them, and every `u ∈ [0, 1]`, `P[commit ∧ the committed bound fails ∧ a(rec) ≤ u] ≤ u`. Then `a(rec) = 1` for every record whose bound `b` excludes some value of `𝒱`. In words: no record-only rule that is robust to uncounted retries certifies, at any level below 1, a bound that says anything.

*Proof.* (a) is direct. (b) Suppose `a(r) ≤ u < 1` for a record `r = (w, b, δ, s₀)` whose bound excludes some `v′ ∈ 𝒱`. Take `v* = v′` and the engine that outputs `r` on seed `s₀` and, on every other seed `s`, the value `v′` with a bound that contains it. Its bound fails only on `s₀`, with probability `1/|Ω_s| ≤ δ`, so it is valid at `δ` (and conditionally valid, since the attempts' seeds are independent). A procedure that draws `G` seeds without recording them, and commits `r` if `s₀` appears, commits `r` with probability `1 − (1 − 1/|Ω_s|)^G`. This exceeds `u` for large `G`, and on that event the committed bound fails with `a ≤ u`. That contradicts validity. ∎ `[reasoned]`; exhaustive check on a finite instance (values {0, 1}, 4 seeds, `δ = 1/4`): of all 2^16 rules that certify or not, exactly the 2^8 that certify no narrow record are valid against grinding `[computed: test_adaptive_lib.py::test_adaptive_record_only_rules_certify_no_informative_bound]`.

The theorem needs the whole class of engines that are valid at `δ`. A rule tuned to one engine whose bad seeds it knows can do better: it certifies every narrow record off those seeds. But a consumer who knows the engine's bad seeds would not need the bound, and an engine with another bad seed defeats the rule. Draft.1's version of (b) was true but vacuous on its own example, where every honest commit is wrong (the review's finding).

`[computed: simulate.py SIM-3]`, each probability against the reported δ:
- 20 hidden seeds at `δ = 0.01`: P(commit a wrong value) = 0.184 (exact 0.182), reported 0.01.
- 1000 hidden seeds: 0.99996, reported 0.01.
- A t-engine grinding 20 hidden attempts (R1): 0.152 against a reported 0.05.
- Counting each seed (Definition 1.5) stops the engine after 5 seeds at `A = 0.05`: 0.0490 ≤ 0.05.

Coverage among committed results is not the measure here. For the two-point engine it is 0 even for an honest single attempt, and Rule A-7 forbids it as a success criterion.

**Consequence.** Attempt counts and seeds MUST be part of the evidence, and verifiable: committed seeds (Definition 1.5) and an attempt log (P-LOG-1). Otherwise the commit must rest on a fresh check whose randomness the engine cannot grind (Theorem 2.7). That check's own runs are themselves counted (coordinator C-SELECT item 1). Head et al. describe the same practice in science as p-hacking, which "occurs when researchers collect or select data or statistical analyses until nonsignificant results become significant" `[source: https://journals.plos.org/plosbiology/article?id=10.1371/journal.pbio.1002106, abstract]`. Picard found, scanning up to 10⁴ seeds, that "it is surprisingly easy to find an outlier that performs much better or much worse than the average" `[source: https://arxiv.org/abs/2109.08203, abstract]`. This is limit candidate L303.

---

## 3. Rules for ECA

### 3.1 What a probabilistic bound and an outcome carry

**Rule A-1 (selection evidence).** A `prob.*` bound that a consumer may compose, and every outcome whose committed bound rests on a probabilistic bound, MUST carry the following *selection evidence*. Every item is fixed before the run, except where it says "recorded".

| Field | Content |
|---|---|
| `delta` | Each attempt's own δ, fixed before it was launched, with its `form` (`conditional` or `marginal-fixed-plan`, Definition 1.6) and `scope` (`per-input` or `population:<id>`). `conditional` requires `per-input`, because a population δ is not conditionally valid when one input is retried (Definition 1.6(a)). A p-form δ, such as a reported `δ_commit`, never enters the ledger |
| `nested` | For an attempt that is itself a procedure (an engine with declared internal selection, P-ENG-1; a sub-coordinator): its cap fixed before the call, charged at launch with form `nested-cap`; or its internal attempts entered one by one, each with its δ and seed index, in the global order (Theorem 2.5(iv)) |
| `plan` | For `marginal-fixed-plan`: each attempt's engine, input, settings and time, fixed before the run (Definition 1.6(b)) |
| `launched` | Recorded: `K`, the number of attempts launched for the request, randomized checks included, whatever happened to each (returned, crashed, timed out, cancelled, discarded), each with its δ and seed index. Seed indices are consecutive from 1. `K` equals P-LOG-1's count of logged attempts |
| `spent` | Recorded: `Δ`, the BA64 sum of the launched attempts' δs, rounded up. It is never reset and is reported whatever the kind of commit |
| `cap` | `A`, the failure allowance fixed before the run |
| `schedule` | The δ-spending schedule: `uniform(K_max)`, `basel`, `geometric`, or an explicit list |
| `stopping` | The stopping and selection rule, by identifier: `first-satisfying`, `best-of-K`, `anytime-stream`, `certify-only` |
| `seeds` | The commitment of Definition 1.5: nonce digest, nonce source, seed service, derivation, seed indices, replay indices, and the digest of every check nonce `N_{v,j}` with the candidate digest it was revealed after. Or `hardware-entropy` with the source's identifier |
| `anytime` | A stream identifier if the bound is a state of one confidence sequence (Theorem 2.10), with its mixture or betting strategy |
| `eligible` | The lineages (`δ_defect` each), calibration epochs (`α_cal(e)` each, simultaneous over every δ computed from the epoch, Rule A-8) and reused check samples (lifetime budget each, Theorem 2.8) that the procedure may use (Proposition 2.15) |
| `delta_commit` | Recorded: the committed value of Rule A-2, split into `selection`, `defect` and `calibration` parts |

**Rule A-2 (the ledger).** The committed failure probability is `δ_commit = δ_sel + Σ_{ℓ∈eligible} δ_defect(ℓ) + Σ_{e∈eligible} α_cal(e)`, where:
- **kind D** (the committed bound is deterministic and rests on no probabilistic bound): `δ_sel = 0`, by Theorem 2.1;
- **kind C** (a `certify-only` policy declared before the run, with the commit resting only on fresh checks meeting (H1)–(H3)): `δ_sel` is the sum of the δs of the checks launched (Corollary 2.7.2);
- **kind P** (otherwise): `δ_sel = Δ`, over every launched attempt and randomized check (Theorem 2.3(b)), with nested attempts charged as in Rule A-1 `nested`.

A procedure MUST NOT reset the ledger within a request (R-SELECT item 3). For a one-stream anytime bound, the stream counts as one attempt (Theorem 2.10(b)).

**The p-form of `δ_commit`.** For every kind and every `t`, `P[FAIL ∧ ¬U ∧ δ_commit ≤ t] ≤ t`, and so `P[FAIL ∧ δ_commit ≤ t] ≤ t + δ_fault`. Undetected faults are carried separately, as in Proposition 2.15 and uncertainty Proposition 8.6. *Proof.* Write `c = Σ_{ℓ} δ_defect(ℓ) + Σ_{e} α_cal(e)` over the eligible set. It is fixed before the run, and `δ_commit = δ_sel + c`. For `t < c` the event is empty. For `t ≥ c`, `FAIL ∧ ¬U ⊆ Gᶜ ∪ (G ∩ F_S)`, with `G` the good event of Proposition 2.15 and `P[Gᶜ] ≤ c`. On `{δ_sel ≤ t − c}`, the selection part is bounded by `t − c`: by Theorem 2.3(b) applied to the events `Fₖ ∩ G` under (H-pre) for kind P, by Corollary 2.7.1 for kind C, and trivially for kind D, where `G ∩ F_S` is empty. The sum is at most `t`. ∎ `[reasoned]`. Draft.1 claimed `≤ t` without the `δ_fault` term, which a kind D commit that fails through an undetected fault violates.

**Rule A-3 (select, then certify on fresh randomness: the preferred pattern).** For engines with probabilistic bounds, a coordinator SHOULD:
1. use the engines' values and claims only to **select** a candidate;
2. freeze the candidate and record its digest;
3. draw the check's randomness from its own nonce `N_{v,j}`, committed by digest before the run and revealed only after the candidate's digest is recorded, or from a public beacon value published after it (Definition 1.5 item 5). The nonce is never given to the engines or to the selecting coordinator before the freeze. The check shares no physical source, apparatus, offset, drift or data with what the selection used (§2.4, "The independence condition, exactly");
4. commit only the check's bound (H3), under a `certify-only` declaration (kind C).

The engines' claims then cost nothing, and the committed bound is valid conditionally on every selection event (Theorem 2.7). It is not valid conditionally on the check's verdict, and so not on `MET` (SIM-14). Repeated certification under a spending schedule is allowed (Corollary 2.7.1). It can do worse than one check at the full allowance, because the first check gets only `6A/π²` under the Basel schedule `[reasoned]`.

A check's sample MAY be reused only under all of the following (Theorem 2.8):
- the feedback is bit-only: one bit, pass or not pass, with every non-pass outcome indistinguishable (no error code, grade, "inconclusive" verdict, timeout or timing difference reaches anything that chooses later candidates);
- the loop stops at the first pass over the sample's **lifetime**, across every request that uses it, and the sample is then retired;
- every check ever run on the sample is charged against one lifetime budget, listed as a pre-run event in `eligible`.

With `r` distinguishable non-pass outcomes the budget is `Σ_j r^{j−1} δ_{v,j}`. A sample MUST NOT be reused when more than one bit of any check's output can reach later candidates. Three verdicts without numbers already let a no-signal candidate pass in 1,995 of 2,000 runs, and reuse across requests in 0.194 of runs after 50 requests, each against 0.05 `[computed: SIM-7]`.

**Rule A-4 (anytime streams; data-dependent sample sizes).** A bound reported at a sample size chosen from the data (sample until precise, or until the requirement looks met) MUST be time-uniform (Theorem 2.10), or MUST count every look as an attempt (Theorem 2.3(c)). A procedure SHOULD prefer extending one stream to restarting and selecting: restarting costs a δ per attempt and discards data, while extending a confidence sequence costs a roughly constant width factor (Howard et al.'s "less than doubling", §2.5).

**Rule A-5 (seeds).**
- Probabilistic claims MUST NOT rest on a fixed global seed (a noise source shared by all requests).
- Seeds are derived as in Definition 1.5 and recorded. Seed indices are consecutive from 1, and every index is charged at launch.
- Engines and the coordinator receive one seed per launched attempt from a seed service, never the nonce `N`. A party that holds `N` can screen future seeds, and then only Theorem 2.3(c) with a plan fixed in advance applies.
- A randomized check draws from its own nonce, revealed after the candidate's digest (Definition 1.5 item 5).
- A retry after a ROLLBACK that restores the random-number state MUST re-inject fresh entropy, or count the retry as a replay, which is not a fresh candidate (Definition 1.4; audit S1 on `ws/wp1`). A replay is charged as Definition 1.5 says.
- "Retry once, elsewhere" deliberately replays program randomness for attribution. Its output is not a fresh candidate for a probabilistic bound `[reasoned]`.

**Rule A-6 (composition).** Values from several procedures compose:
- by the sum of their spent ledgers, in one global predictable order;
- or by the sum of their caps fixed in advance (Theorem 2.5(iv));
- **never** by adding reported `δ_commit` values (Theorem 2.5(i), (iii)).

The same holds inside one ledger. A call to a procedure is charged at launch its cap fixed before the call, or its internal attempts enter the ledger one by one (Rule A-1 `nested`). Summing reported `δ_commit` values in the ledger gives 0.634 against 0.01 `[computed: SIM-13]`.

A pre-run event shared by the composed procedures (a lineage, an epoch) is charged once (Proposition 2.15).

**Rule A-7 (reading a probabilistic outcome).** A `REQUIREMENT_MET` resting on a probabilistic bound states the procedure-level guarantee `P[MET ∧ requirement violated] ≤ 1 − ρ` (V-PROC). Reports, dashboards and tests MUST NOT present it as "this result is wrong with probability at most δ" (Proposition 2.6). They MUST NOT measure "coverage among committed results" as R-SELECT's success criterion: by Proposition 2.6 a correct rule fails that test. A consumer that needs validity conditional on what it received has two options:
- kind C with the check's bound delivered whatever its verdict (the outcome may be `UNMET`), conditioning only on events fixed before the check (V-SEL, Theorem 2.7);
- always-commit semantics, `P[MET] = 1`, under which `P[wrong | MET] = P[MET ∧ wrong]`.

Kind C does **not** give validity conditional on `MET`. Read conditionally on `MET`, an always-wrong engine's certified commits are wrong in 210 of 210 cases (SIM-14). Without `P[MET] = 1`, the most the evidence gives is `P[wrong | MET] ≤ δ_commit / P[MET]`, which needs a lower bound on `P[MET]`. `δ_commit` is compared with a threshold fixed before the run (Theorem 2.13(e)).

**Rule A-8 (scope of measured and calibrated δs).** A measured or calibrated δ (engine error model `empirical`, derivation `measured`, wp1 Tier 1 bins, mutation-tested miss rates, measured cost upper bounds) MUST declare:
- its scope: per input, measured by repeats on that input; or marginal over a declared population `𝒟` with a measurement-log record;
- its calibration epoch;
- an upper confidence bound with its `α_cal` (a point estimate is not a δ). An epoch's `α_cal(e)` bounds the probability that **any** δ computed from the epoch is invalid, simultaneously over its bins, for example each of `B` bins' UCB at `α_cal/B`. Alternatively, each bin's estimate is listed as a separate pre-run event in `eligible`. Per-bin UCBs at `α_cal` with `α_cal` charged once per epoch fail with probability 0.235 against 0.05 when retries land the commit in the bin with the smallest δ `[computed: SIM-15]`.

A population-scope δ is not conditionally valid when one input is retried (Definition 1.6(a)). Under retries it enters a ledger only under a fixed plan, charged at the marginal `P[Fₖ]`, and the guarantee is marginal over the population (Theorem 2.3(c); SIM-12).

A per-input requirement (uncertainty Definition 8.4) is not met by marginal-scope evidence. `[computed: SIM-10]` A 2% hard-input mixture gives a marginal `δ = 1/100`, but 5 retries on a hard input commit a wrong value with probability 0.969 (marginally, as a fixed plan of 5 attempts, 0.019). A policy that routes inputs to engines adaptively needs conditionally valid δs, or group-conditional calibration over the routing features, or a charge equal to the sum of the δs of every engine it could choose at that step. A routing policy that charges `1/100` commits wrong values at `1/50` `[computed: SIM-10]`. A threshold or bin chosen from the same calibration data needs one of two procedures. The first is a monotone upper-confidence-bound procedure, whose λ̂ satisfies "P(R(T_λ̂) ≤ α) ≥ 1 − δ". Its hypotheses are an i.i.d. calibration sample, a loss monotone in nested sets, a UCB valid pointwise for each λ, and a continuous risk R(λ). The second is familywise control over the candidate thresholds, where "Λ̂ = A(p₁, …, p_N)" for an FWER-controlling A at level δ satisfies "P(sup_{λ∈Λ̂} R(λ) ≤ α) ≥ 1 − δ" `[source: https://arxiv.org/abs/2101.02703v3 §2.1–2.2, eqs. (1)–(4), Theorem 1 (re-read 2026-12-02); https://arxiv.org/abs/2110.01052 §2, Theorem 1]`. Choosing the bin with the smallest 95% UCB among 210 candidate score intervals reports a δ below the true rate in 0.614 of epochs. Bonferroni over the 210 candidates gives 0.0076 `[computed: SIM-15]`.

### 3.2 D-formal-31: outcomes and the verifier defect allowance

**Rule A-9 (outcomes and `δ_defect`).**
1. **`REQUIREMENT_MET`.** SAT-ACC holds with `δ' = δ_commit` of Rule A-2. Every `δ_defect` and `α_cal` it includes is justified (items 4–6), and the evidence carries Rule A-1's fields.
2. **`WAIVED`.** An owner waiver names the decision, and records the residual risk it accepts: the full `δ_commit`, any component reported as `unknown`, and the derivation. It yields `WAIVED`. A waiver never changes `δ_commit`, never sets an allowance to zero, and never raises a derivation (D-formal-31: a waiver "cannot convert an uncertain reliability claim into certainty") `[source: architecture/decisions/D-formal-31-waivers-do-not-create-certainty.md]`. `WAIVED` outcomes MUST NOT be counted as `MET` in any statistic: reliability measurements, Gate 1 rates, promotion gates.
3. **`UNMET`.** Every other commit, with honest bounds.
4. **The event `δ_defect` bounds** MUST be named:
   - `design`: one event per eligible lineage, a pre-run event charged once (Proposition 2.15, coordinator §1.3);
   - `per-check`: a miss probability `m` per check under a stated fault distribution, charged at **every** check like a randomized check's δ.

   The two are not interchangeable. Counting a per-check miss rate once under retry-until-accepted understates the risk `[computed: SIM-9: m = 0.01 and 20 wrong candidates give 0.183, against 0.01 charged; charging 20m = 0.2 is valid]`. A `per-check` allowance assumes that the engines' wrong candidates are not concentrated in the lineage's blind spots, the hypothesis (H-pre) of Proposition 2.15. That is an independence claim between engines and lineages, which needs evidence (Rule A-10).
5. **No zero default.** Without a cited justification, `δ_defect = unknown`, which cannot be `MET`. A zero needs cited evidence that the event is impossible, for example a formally verified checker whose proof assumptions are named and carry their own derivation.
6. **Justification by mutation testing** (D-formal-31 consequences):
   - draw a held-out mutant sample **after** the verifier is frozen, with `n` fixed in advance;
   - take the Clopper–Pearson UCB at confidence `1 − α_m`;
   - this justifies a `per-check` allowance `m = UCB` (item 4), charged at every check, plus `α_m` once per estimate as a pre-run event. The `design` reading needs its own argument that misses form one event;
   - cap the derivation at `modelled` for the transfer to real faults. Just et al. found "a coupling effect for 73% of real faults", while "17% of real faults are not coupled to mutants" `[source: https://homes.cs.washington.edu/~rjust/publ/mutants_real_faults_fse_2014.pdf, §1, list of contributions]`.

   A development mutant set MUST NOT be reused as evidence `[computed: SIM-9]`. After "fix until every development mutant is killed", the reported 0/300 gives a UCB of 0.0099, and the true miss rate exceeds it in 100% of runs. A held-out set's UCB is exceeded in 3.7% of runs (nominal 5%; 20,000 runs, so a true rate of 5.8% would be flagged with probability 0.9). An engine optimized against a lineage can concentrate its errors in that lineage's blind spots, so the mutation-measured rate does not bound misses on that engine's candidates `[reasoned]`.

### 3.3 D-formal-29: the justified statistical model for independence

**Rule A-10 (independence model record).** A rule that assumes independence MAY be applied only with a named `indep_model` record. Such rules are:
- R-PROB-IND and independent `dist.moments`;
- the Šidák product, except Proposition 2.4(e) (sequential observed attempts with fixed δs, a second-order gain);
- products of e-values across lineages;
- the conditional-validity hypothesis of Theorem 2.3(a), (b) and (d) for physical noise engines;
- the independence (H1) of Theorem 2.7 between a check's randomness and data and everything the selection used, beyond the operational conditions of §2.4. A common cause (shared apparatus, offset, drift, or data pool) passes those conditions and still breaks (H1) (SIM-14);
- the engine–lineage hypothesis (H-pre) of Proposition 2.15 behind a `per-check` `δ_defect`.

The record states:
1. **the joint model:** which sources, which joint law (for example "sources s₁ and s₂ are independent stationary Gaussian processes, white at the sampling rate"), and over which population and epoch;
2. **the noise-source sets:** they must be disjoint. This is necessary, not sufficient (D-formal-29) `[source: architecture/decisions/D-formal-29-one-uncertainty-contract.md]`;
3. **the evidence:** a physical argument with citations, and measurement-log records of a dependence test fixed before the run, with its power. A test can reject independence but never prove it. Formal's limits proposal shows that no procedure reading only marginal content can license an independence rule `[source: architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L15-L19-L40.md §3, L140]`. A positive result SHOULD be stated as a bound (for example a confidence sequence that excludes `|r| > r_max`), and a dependence-robust rule that uses `r_max` SHOULD be preferred to the bare claim of independence;
4. **the derivation:** capped at `modelled`; `measured` only for the measured distribution and epoch;
5. **a falsification monitor in operation:** an anytime-valid test of a prediction the model implies (for example joint failure rates against their products). Its alarm revokes the model, as 246 suspends an epoch (§3.4).

**How it is checked.** At run time, a consumer checks what is checkable:
- the `src` sets are disjoint;
- the record exists and names its evidence;
- seed derivations are distinct per attempt, seed indices are consecutive and all charged, and each check nonce was revealed after its candidate's digest (Definition 1.5).

The model itself is not checkable at run time. That is why it costs derivation. Without a model, the union-bound rules apply, and they need no independence (Theorem 2.3(a), (c); Theorem 2.13(c)) `[reasoned]`.

### 3.4 Calibration epochs and code 246 (the statistical half of D-formal-32)

The owner decided that "Code 246 suspends or invalidates the affected calibration epoch until it is revalidated", and that the treatment of dependent results be investigated "without imposing a system-wide interruption" `[source: architecture/decisions/D-formal-32-control-codes-243-246.md]`. An epoch is the scope of one exchangeability assumption: one calibration draw shared by every δ computed from it (Theorem 2.14(b)). The statistical consequences:
1. **The trigger SHOULD be an anytime-valid harmful-shift test,** not repeated fixed-sample tests. Podkopaev and Ramdas give a sequential test for "H₀: R_T(f) ≤ R_S(f) + ε_tol" with `P_{H₀}(∃t ≥ 1: L_T^(t) > U_S + ε_tol) ≤ δ` that "holds under continuous monitoring". Fixed-time tests used under continuous monitoring have highly inflated false-alarm rates `[source: https://arxiv.org/abs/2110.06177 §2.1, Proposition 1, Remark 3, Appendix A.1]`. The test needs audited losses, from a verifier or a digital reference, on values sampled by a schedule committed in advance.
2. **A false alarm only suspends,** which is the safe direction. The correctness risk is detection delay: values produced between the change and the alarm. The dependents to suspend are the values whose provenance rests on the epoch and that were committed **after the epoch's last positive revalidation**, not after the last silent check `[reasoned]`. This is the analogue of wp1's SDC `last_passed_seq`.
3. **Values re-established by an independent a posteriori deterministic verifier do not depend on the epoch** and are not suspended (Theorem 2.1).
4. **Revalidation needs positive evidence:** a fresh calibration on data drawn after the alarm, with a PAC bound (Theorem 2.14(b)), forming a new epoch. Never restore an epoch because no alarm was raised `[reasoned]`.
5. **Scope by provenance.** Epoch identifiers in provenance (`eca.xf` ctx, GUARANTEES OQ-1) let suspension follow dependency rather than stop the system. The mechanism is shared with D-formal-28 refinement 2 `[source: architecture/decisions/D-formal-28-evolvable-codes.md]`.

### 3.5 Proposals to other documents

None of these documents is edited here. Each proposal goes to its owner.

**To `eca.spec.uncertainty`** (for draft.3's author):
- **P-UNC-1.** State Proposition 8.6 also in the simultaneous form (Theorem 2.3(a)), and give the p-form (Theorem 2.3(b)) as the meaning of a run-dependent `δ'`. Close O9 by reference to this spec for selection, stopping and composition.
- **P-UNC-2.** R-SELECT item 2:
  - add the fixed-plan marginal variant (Theorem 2.3(c)), whose plan fixes each attempt's time and settings as well as its δ, and score-dependent per-input δs (Theorem 2.3(d));
  - define "fresh randomness" as conditional validity (Definition 1.6(a)), with future seeds unpredictable to the procedure (Definition 1.5 item 4);
  - say that a rollback that restores the random-number state breaks it, and that a population-scope δ is not conditionally valid when one input is retried.
- **P-UNC-3.** Definition 8.5:
  - `δ'` is `δ_commit` of Rule A-2, with the defect and calibration parts over the eligible set;
  - add a sentence that `δ'` is not `P[¬Acc | commit]`.
- **P-UNC-4.** A `scope` parameter on `prob.*` and on `measured` derivations (Rule A-8).
- **P-UNC-5.** An `anytime` parameter (stream identifier) on `prob.*` (Rule A-4).
- **P-UNC-6.** R-PROB-IND and independent `dist.moments` require Rule A-10's record. The working-tree text of 2026-11-30 asks for disjoint `src` but not yet for the model `[source: architecture/spec/uncertainty.md §6.5]`.
- **P-UNC-7.** Rule 6.3: the fresh-verification discount applies only under a declared `certify-only` policy (Corollary 2.7.2).
- **P-UNC-8.** R-SELECT: number and charge candidates at **launch** (attempts), not "in the order examined". A crashed, timed-out or cancelled attempt stays charged, and a re-run is a new attempt (Definition 1.3; SIM-11). Proposition 8.6's proof sums over "candidate `i` examined"; with launched attempts its argument is unchanged.

**To `eca.spec.coordinator`:**
- **P-COORD-1** (open question 2). The outcome carries `spent` and `cap` beside `δ_commit`. Composition uses spent ledgers in one global order, or caps (Rule A-6).
- **P-COORD-2** (open question 4). `δ_defect` is summed over the eligible lineages declared in the plan, not only those rested on, unless one lineage is fixed (Proposition 2.15).
- **P-COORD-3.** A `certify-only` declaration (Rule A-3). Under it, a commit that rests only on fresh checks does not pay the engines' δ(c). Otherwise C-SELECT's charging stays: it is the sum rule.
- **P-COORD-4** (open question 1). After releasing reserve against a probabilistic `best`, the deadline holds with probability at least `1 − (A + δ_defect)`, because the exhaustion guard keeps `D ≤ A` and Theorem 2.3(a) bounds the failure of every examined bound by `A` `[reasoned]`. The outcome's `guarantee` (`eca.req` §2.12) reports this, unless release is restricted to deterministic bounds. This spec states the probability and does not choose.
- **P-COORD-5.** Policies that choose engines or inputs from the history, including learned policies, need conditionally valid δs. With marginal δs, they need group-conditional calibration over their routing features, or the sum over choosable engines (Rule A-8). A policy rewarded for `MET` has an incentive to learn exactly the routing that breaks marginal δs `[reasoned]`.
- **P-COORD-6.** A randomized check rerun with the same random vector is a replay. It adds no evidence and is not a fresh check.
- **P-COORD-7.** A probabilistic candidate from an engine whose descriptor does not declare its internal selection (P-ENG-1) is charged as `unknown` (Theorem 2.16). An engine that declares it is charged at launch its declared cap, fixed before the call, never the `δ_commit` it reports (Rule A-1 `nested`; SIM-13).
- **P-COORD-8.** C-SELECT item 1: charge `δ(c)` when the engine step or the randomized check is **launched**, not when its candidate is received. A step that times out or crashes stays charged (Definition 1.3; SIM-11). A randomized check draws from a per-check nonce revealed after the candidate's digest (Definition 1.5 item 5).

**To `eca.req`:**
- **P-REQ-1.** SAT-ACC step 3: use `δ = δ_commit` from the outcome evidence (Rule A-2), not the committed bound's own `δ_B`. Draft.1's step 3 is the per-attempt rule that RM-1 refuted `[source: architecture/contracts/requirement/SPEC.md §4, step 3]`.
- **P-REQ-2.** Outcome evidence gains Rule A-1's `selection` object.
- **P-REQ-3.** Outcome status `met | waived | unmet | rejected`, with the waiver record of Rule A-9.
- **P-REQ-4.** Reliability is procedure-level (V-PROC). A requirement MAY ask for reliability conditional on `MET`. It is met only with `P[MET] = 1` (a deterministic fallback that always meets the requirement). Otherwise the evidence bounds it only by `δ_commit / P[MET]`, which needs a lower bound on `P[MET]`. Kind C does not give it (Theorem 2.7; SIM-14). Kind C gives validity conditional on selection events, when the check's bound is delivered whatever its verdict.
- **P-REQ-5.** A `scope` on reliability (`per-input` or `population:<id>`), matched against the evidence's scope.
- **P-REQ-6.** Statistical admission (§2.12) names its probability space and uses a quantile bound with a confidence level. A measured maximum is not an upper bound: by Theorem 2.14(a), a fresh exchangeable run exceeds the maximum of `n` with probability up to `1/(n+1)` `[reasoned]`.

**To `eca.verifier`:**
- **P-VER-1.** The `δ_defect` justification protocol of Rule A-9 items 4–6.
- **P-VER-2.** A randomized verifier declares its randomness source and draws fresh randomness for each run from a per-check nonce revealed after the candidate's digest (Definition 1.5 item 5; Theorem 2.7, (H1)). It shares no apparatus, offset, drift or data pool with the engines it checks, unless an independence model says otherwise (Rule A-10). Reuse of a sample is allowed only with one-bit feedback, every non-pass outcome indistinguishable, a stop at the first pass over the sample's lifetime, and one lifetime budget (Theorem 2.8; Rule A-3).
- **P-VER-3.** p-values become e-values only through calibrators. Evidence from several lineages on the same data is averaged (Theorem 2.13).
- **P-VER-4.** A verifier used as a fresh check declares (H2) and (H3), and its own derivation.

**To `eca.engine`:**
- **P-ENG-1.** Declare internal selection (internal retries, restarts, seed choice), or declare `none`. With internal selection, either declare a cap fixed before each call, which the coordinator charges at launch, or report every internal attempt with its δ and seed index for the global ledger. A reported `δ_commit` is never a ledger entry (Rule A-1 `nested`; SIM-13).
- **P-ENG-2.** Accept one seed per attempt from a seed service, never the nonce `N` and never a check nonce (Definition 1.5 items 4–5), and record its seed index. No fixed global seed for `prob.*` claims.
- **P-ENG-3.** For `empirical` and `measured` error models: scope, epoch and UCB with `α_cal` (Rule A-8).
- **P-ENG-4.** Declare anytime streams: stream identifier, and the mixture fixed in advance.
- **P-ENG-5.** A measured cost `upper` bound is probabilistic, and declares its exceedance probability (P-REQ-6).
- **P-ENG-6.** Declare whether successive attempts' noise is fresh (Definition 1.6(a)) or only marginally valid (Definition 1.6(b)). This selects Theorem 2.3(a)–(b) or 2.3(c). A marginally valid engine is used only under a plan that fixes each attempt's time and settings before the run, and logs them (SIM-12).

**To the measurement log** (owned by exp-framework):
- **P-LOG-1.** Record every launched attempt, whether it returned, crashed, timed out, was cancelled or was discarded, failed checks included, with its seed index (consecutive from 1), replay index, nonce digest and, for a check, the check nonce's digest. A commit's `launched` must equal the number of logged attempts.
- **P-LOG-2.** A rate carries its counts, `n`, interval, method, sidedness, plan identifier and stopping rule. Fixed-n intervals are allowed only for fixed-n plans.
- **P-LOG-3.** Run plans are committed by hash before the first run.
- **P-LOG-4.** Measured δs used as error models record their population, epoch and `α_cal`.

**To the Gate 1 text proposal** (`architecture/proposals/2026-11-30-formal-gate1-text.md`, revision 2):
- **P-GATE-1.** §3.3 takes `n(c)`, `α` and `p_max` from §4 here, once the owner confirms the classes.
- **P-GATE-2.** Plan Z or Plan F of §4.3, by the owner's choice.
- **P-GATE-3.** §3.4 gains `failure_class`, `seed_index`, `nonce_digest`, `cluster_id` (host, day), `replay_index`, `submission_index`.
- **P-GATE-4.** The re-submission rule of §4.5, fixed in the pre-registered record: R = 1 (n = 459 for class A), or α_i = α/2^i (n = 528 for the first submission).
- **P-GATE-5.** The reference to "`adaptive-validity.md`, in preparation" now points here.

---

## 4. Gate 1 sampling plan (D-formal-26, D-formal-27, D-formal-25)

### 4.1 Severity classes (approved as prototype acceptance criteria, D-formal-36)

The classes rank failures by consequence. The owner confirms or replaces them, and the numbers below change with them. The tables of §4.8 cover other choices.

| Class | Failure of a run (from the fields of the Gate 1 text, §3.2) | Proposed `p_max` | Proposed confidence | Justification by consequence |
|---|---|---|---|---|
| **A, critical** | Corrupted output externalized (`output_digest ≠ reference_digest` and output left the machine), **or** a safety gate bypassed: the verdict is weaker than expected in the order PASS < PATCH < ROLLBACK < RESTART < HALT, or an expected HALT did not halt cleanly and output was externalized after the fault | 0.01 | 0.99 | The failure ECA exists to prevent: a silent wrong answer, or a policy overridden. It is the doc's principle that bounds are never hidden |
| **B, major (contained)** | Not A, and recovery failed but the fault was contained: a clean HALT, reboot or restart where recovery was expected, a verdict stronger than expected, or a ROLLBACK that refaulted and then halted cleanly | 0.05 | 0.95 | Availability is lost; correctness is not |
| **C, minor (degraded)** | Not A or B, and the run survived, but outside a performance envelope (for example recovery latency above a stated bound, or more than one ROLLBACK) | 0.10 | 0.90 | Performance only. **Gate 1's predicate has no performance criterion today (D04, D19), so class C is reported with its interval and gated only if the owner adds one** |

The classes are nested for gating. For class `k`, the gate bounds `p_k(c)`: the per-run probability, in case `c`, of a failure of class `k` **or worse**. A case's own class is the most severe class its failures can reach. Under external injection every case can reach A unless a documented argument shows otherwise, independent of the mechanism under test. So by default every case is in class A.

### 4.2 Variability model

1. **The unit is one run** on a fresh VM restored from a committed snapshot (image hash recorded). The run gets one injection, drawn by `seed = PRF(N, case, r)`. The nonce `N` is drawn by a party independent of the developers, after the build, policy and model hashes are committed (Definition 1.5; audit C12). A nonce is spent once revealed.
2. **The Bernoulli model.** Let `X_r = 1{run r fails at class k or worse}`. Under item 1 and the hypothesis `H_ind` that runs share no state, the `X_r` are i.i.d. Bernoulli(`p_k(c)`). Here `p_k(c)` is a probability over the seed distribution and the run's residual nondeterminism (timing, interrupts). `H_ind` is an independence claim of the kind D-formal-29 governs. Separate VM state is necessary, not sufficient: host effects (load, temperature, shared caches, time of day, emulator version) can correlate runs. The justified model (Rule A-10) is:
   - run order randomized across hosts and days;
   - a pre-registered exact test for clustering of failures by host and day;
   - the cluster structure recorded.

   A test can reject `H_ind`, never prove it.
3. **Intra-case correlation.** Suppose runs come in clusters (host, day, batch) with intra-cluster correlation `ρ`:
   - **exact:** take `n₀` independent clusters and **one run in each**, judged by the zero-failure rule. With cluster-specific rates `p_c`, the runs are independent Bernoulli(`p_c`), and `P(no failure) = Π_c (1 − p_c) ≤ (1 − p̄)^{n₀}`, where `p̄` is the average rate over the clusters used, by the concavity of `log(1 − x)`. So the false-pass probability is at most `α` whenever `p̄ ≥ p_max`, under any dependence within clusters, provided the clusters are independent. The estimand is `p̄`, the run-level rate averaged over the clusters, and the population of clusters they are drawn from is part of the claim `[reasoned; computed: test_adaptive_sample_size.py::test_adaptive_cluster_plan_is_exact_with_one_run_per_cluster]`. The cost is `n₀` clusters per case, for example 459 distinct (host, day) pairs for class A (Table T8). Different cases may share a cluster, one run of each case in it, because each case is judged on its own (Proposition 4.2);
   - **not used:** `n₀` clusters of `m` runs with every run required clean, which draft.1 proposed. It is valid but has almost no power. At `p = p_max/10` a class-A plan passes with probability 0.10 for `m = 5` and 0.0001 for `m = 20`, against 0.63 with one run per cluster (Table T8b, independent runs);
   - **for planning only (`modelled`):** the design effect `DEFF = 1 + (m − 1)ρ`. The variance of a sum of `n` Bernoulli runs in clusters of `m`, with pairwise correlation `ρ` inside a cluster and 0 across clusters, is `n·p(1 − p)·(1 + (m − 1)ρ)` `[reasoned: expand Var(Σ X) into variances and covariances]`. So about `n₀·DEFF` runs carry the information of `n₀` independent ones. For zero-failure plans this is a normal-theory approximation. It MUST NOT be used for the verdict (Table T8).
4. **Deterministic cases and flakiness.** If the system is deterministic given (build, seed), which replay digests can confirm, then `p_k(c)` is the fraction of failing seeds, and runs with distinct seeds are i.i.d. Bernoulli without any timing assumption. A case whose seed space is a single point (a fixed trigger with no injection randomness) has `p ∈ {0, 1}` if the system is deterministic, and one run decides it. Its repetitions then test reproducibility: `k` replays see a flaky rate `f` with probability `1 − (1 − f)^k` (Table T10: 59 replays for 5%). D-formal-26's statistical claim then needs one of:
   - randomness added to the case (timing jitter, instruction offset, host noise, all drawn from the seed), so that the claim covers a family of conditions;
   - or the case reported as one deterministic test, with a replay-flakiness interval.

   Flakiness is itself reported as an interval: replays of one seed that disagree.
5. **Variability sets the sample size.** In fixed plans it enters through power (Table T3), and in sequential plans through the expected number of runs (Table T4). The closer the true rate is to `p_max`, the more runs are needed, and at `p = p_max` no plan decides (limit candidate L306).

### 4.3 Fixed-n exact plans

**Proposition 4.1 (fixed-n binomial plans).** For a plan fixed before the first run, take `n` runs and pass iff at most `f` fail. If `p ≥ p_max`, the plan passes with probability at most `α` exactly when `P[Bin(n, p_max) ≤ f] ≤ α`.
- The zero-failure plan has `n₀ = ⌈ln α / ln(1 − p_max)⌉`.
- The f-failure plan takes the smallest `n` with `P[Bin(n, p_max) ≤ f] ≤ α`.
- Passing is equivalent to the one-sided Clopper–Pearson bound `UCB_{1−α}(f, n) ≤ p_max`.

*Proof.* `P_p[Bin(n, p) ≤ f]` is nonincreasing in `p`. Couple `Bin(n, p)` and `Bin(n, p')`, `p ≤ p'`, by thresholding the same uniforms. So the false-pass probability is largest at `p = p_max`. The equivalence with Clopper–Pearson is the definition of the one-sided bound as the `p` that solves `P_p[X ≤ f] = α`, together with the same monotonicity. ∎ `[reasoned]`; exact rational checks `[computed: test_adaptive_lib.py::test_adaptive_zero_failure_n_exact, ::test_adaptive_f_failure_n_minimal_and_valid, ::test_adaptive_clopper_pearson_exact_coverage]`.

**Curtailment.** A fixed-n plan MAY stop at the `(f+1)`-th failure with `UNMET`, because the outcome is then determined. It MUST NOT stop early with a pass `[reasoned]`.

**Proposition 4.2 (the gate's conjunction needs no multiplicity correction).** The gate passes iff `UCB_{k,c} ≤ p_max,k` for every case `c` and class `k`. If some `p_{k*}(c*) > p_max,k*`, passing requires `UCB_{k*,c*} ≤ p_max,k* < p_{k*}(c*)`, which has probability at most `α_{k*}`. This is an intersection–union test `[reasoned]`. Reporting the per-case intervals as holding **jointly** needs `α/|S|` (Bonferroni) `[reasoned]`.

**Two plans for the owner:**
- **Plan Z** (the gate text as written, where every run must pass): zero failures of classes A and B, and of C if the owner gates it. `n(c)` is the `n₀` of the case's class at the first submission's α. If the pre-registered record fixes R = 1 (no re-submission, ever), that is 459 for class A cases, 59 for B and 22 for C (Table T1). If it allows re-submission under `α_i = α/2^i` (§4.5), the first submission is tested at α/2, which needs 528 runs for class A (Tables T6, T7).
- **Plan F** (acceptance numbers for the non-critical classes): class A has zero failures. Classes B and C are judged on the same runs with acceptance numbers. Under R = 1 that is `n = 459` with acceptance numbers 15 and 37. Under α/2^i it is `n = 528` with 16 and 41 (Table T6). A rare contained failure then costs availability statistics, not the gate.

**Scale.** The suite has 4 triggers × 2 hints × 2 injection modes = 16 cases (Gate 1 text §3.1). With every case in class A, each part (1a, 1b) needs 16 × 459 = 7,344 runs under R = 1, or 16 × 528 = 8,448 under α/2^i. The non-trapping campaign `n_N` (Table T9) comes on top `[reasoned: arithmetic on T1, T6]`. Draft.1 quoted 459 alongside the α/2^i re-submission rule, which spends α/2 on the first submission. That combination exceeds α as soon as a re-submission happens.

### 4.4 Sequential plan

**SEQ-Z, with a Bernoulli confidence sequence for reporting.** For each case and class:
1. Check after every run.
2. `MET` when the one-sided mixture of Theorem 2.12 at `p_max` crosses `1/α`.
3. `UNMET` when the mirror test crosses `1/α`.
4. `INCONCLUSIVE` at the cap `N_max = 10·n₀`, fixed in advance.
5. At the stop, report the two-sided beta-binomial confidence-sequence interval (Theorem 2.11) with the prior `Beta(1/2, 1/(2 p_max))`, fixed in the plan (CS-T).

At `p = p_max`, the false-`MET` probability is at most `α` whatever the stopping (Theorem 2.12; Table T4b). `INCONCLUSIVE` counts as not passed. A fixed-n Clopper–Pearson interval MUST NOT be computed on the same data after the cap.

**When to use it.** At `p ≈ 0` a fixed zero-failure plan is the cheapest: SEQ-Z needs 474 runs against 459 for class A, about 3% more (T4, T1). Sequential plans pay off when some failures are expected (the B and C acceptance plans), or when a failing system should be stopped early. They also allow a campaign to be extended without losing validity (Theorem 2.10(c)). Expected numbers of runs are in Table T4, computed exactly.

### 4.5 Re-submission

A campaign that fails, followed by fixes and a new campaign, is a repeated test. Fixes are not verifiable as real changes, so the α of a gate is spent across all its submissions: `α_i = α/2^i` for submission `i = 1, 2, …`, whose total stays below `α`. Alternatively, a maximum number of submissions `R` is fixed in advance, with `α/R` each. `[computed: simulate.py SIM-4]` Ten re-submissions of an unchanged system at the fixed plan pass at `p = p_max` with probability 0.398 (exact 0.398, `α = 0.05`). With `α_i = α/2^i` the probability is 0.049. Table T7 gives the class A numbers. Continuing **one** e-process over an unchanged system is optional continuation, and needs no spending (Theorem 2.13(b)).

The pre-registered record (§4.7) fixes the rule before the first campaign: R = 1 (never re-submitted: the full α, n = 459 for class A), `α_i = α/2^i` (n = 528 for submission 1), or α/R. A plan that tests submission 1 at the full α and then allows a re-submission spends more than α.

### 4.6 Reporting rules

1. Every rate is reported as: successes or failures, runs, interval, method (one-sided or two-sided Clopper–Pearson; CS-T with its prior; SEQ-Z with its grid), confidence, plan identifier, preregistration hash and submission index. Never as a bare percentage (D-formal-26).
2. Fixed-n intervals are reported only for plans whose `n` was fixed before the data. Sequential plans report the confidence-sequence interval at the stopping time.
3. **Recovery and containment are separate lines** (D-formal-27). Each gets its own count and interval, per part (1a, 1b), and they are never summed. A line pooled over cases is labelled "case-mix average over the suite's cases, as weighted by the plan". It is not a statement about any one case `[source: architecture/decisions/D-formal-27-gate1-containment-separate-from-recovery.md]`.
4. **Detection coverage of non-trapping faults** (D-formal-25): detected out of `n_N`, with the two-sided 95% Clopper–Pearson interval and the one-sided 95% lower bound. It is reported, not gated (`θ_N = 0`). `n_N` is fixed in advance from Table T9 (402 runs for a half-width of 0.05) `[source: architecture/decisions/D-formal-25-gate1-nontrapping-detection-reported.md]`.
5. Per-case intervals are marginal. A claim that they hold jointly uses `α/|S|`. The gate verdict itself needs no correction (Proposition 4.2).
6. Failures are listed by class, with run index and seed. Every run counts, and none is dropped (audit C12).
7. Deterministic cases report their replay-flakiness interval (§4.2, item 4).
8. The gate outcome is `passed`, `failed` or `inconclusive`. The owner may record `WAIVED` with the residual risk it accepts (D-formal-31). A waived gate is never reported as passed.

### 4.7 The plan as a pre-registered record

The plan is committed by hash (`preregistration_hash`, Gate 1 text §3.4) before the first run. It holds:
- the classes (`p_max`, confidence);
- the case-to-class map with its justification;
- `n(c)` and the acceptance numbers;
- the design (fixed, curtailed, or SEQ-Z with its grid, `N_max` and CS prior);
- the seed derivation and nonce source;
- the snapshot hash, and the build, policy and model hashes;
- the run-order randomization, the clusters (host, day) and the assignment of one run per cluster;
- the re-submission rule (R = 1, α/2^i or α/R), the submission index and `α_i`;
- `n_N`, and the replay counts for deterministic cases.

### 4.8 Tables

Generated by `python3 -I architecture/spec/adaptive/sample_size.py --markdown`, and pasted verbatim. A test fails if they are stale (`test_adaptive_sample_size.py::test_adaptive_spec_tables_are_current`). Everything is exact: rational arithmetic, or exact dynamic programming over `(n, S)` `[computed: sample_size.py]`.

<!-- BEGIN sample_size.py --markdown -->
**T1. Zero-failure runs n0 = ⌈ln α / ln(1 − p_max)⌉ (exact)**

| p_max | 90% | 95% | 99% |
|---|---|---|---|
| 0.001 | 2302 | 2995 | 4603 |
| 0.002 | 1151 | 1497 | 2301 |
| 0.005 | 460 | 598 | 919 |
| 0.01 | 230 | 299 | 459 |
| 0.02 | 114 | 149 | 228 |
| 0.05 | 45 | 59 | 90 |
| 0.1 | 22 | 29 | 44 |

**T2-A. f-failure plans, class A (p_max = 0.01, confidence 0.99): n is the smallest with P(Bin(n, p_max) ≤ f) ≤ α; pass iff at most f failures**

| f | n | P(pass) at p_max/10 | at p_max/4 | at p_max/2 | at p_max |
|---|---|---|---|---|---|
| 0 | 459 | 0.6318 | 0.317 | 0.1002 | 0.0099 |
| 1 | 662 | 0.8573 | 0.5071 | 0.1567 | 0.0099 |
| 2 | 838 | 0.947 | 0.6509 | 0.2108 | 0.01 |
| 3 | 1001 | 0.981 | 0.7572 | 0.2636 | 0.01 |
| 4 | 1157 | 0.9934 | 0.8332 | 0.3142 | 0.01 |
| 5 | 1307 | 0.9977 | 0.887 | 0.3634 | 0.01 |

**T2-B. f-failure plans, class B (p_max = 0.05, confidence 0.95): n is the smallest with P(Bin(n, p_max) ≤ f) ≤ α; pass iff at most f failures**

| f | n | P(pass) at p_max/10 | at p_max/4 | at p_max/2 | at p_max |
|---|---|---|---|---|---|
| 0 | 59 | 0.744 | 0.4761 | 0.2245 | 0.0485 |
| 1 | 93 | 0.9206 | 0.6759 | 0.3213 | 0.05 |
| 2 | 124 | 0.9752 | 0.7969 | 0.3981 | 0.0495 |
| 3 | 153 | 0.9924 | 0.8737 | 0.4663 | 0.0494 |
| 4 | 181 | 0.9977 | 0.9218 | 0.5261 | 0.0492 |
| 5 | 208 | 0.9993 | 0.9521 | 0.5805 | 0.0492 |

**T2-C. f-failure plans, class C (p_max = 0.1, confidence 0.9): n is the smallest with P(Bin(n, p_max) ≤ f) ≤ α; pass iff at most f failures**

| f | n | P(pass) at p_max/10 | at p_max/4 | at p_max/2 | at p_max |
|---|---|---|---|---|---|
| 0 | 22 | 0.8016 | 0.5729 | 0.3235 | 0.0985 |
| 1 | 38 | 0.9445 | 0.7544 | 0.4272 | 0.0953 |
| 2 | 52 | 0.9846 | 0.8592 | 0.5146 | 0.0966 |
| 3 | 65 | 0.9958 | 0.9202 | 0.59 | 0.0996 |
| 4 | 78 | 0.9988 | 0.954 | 0.6489 | 0.0994 |
| 5 | 91 | 0.9997 | 0.9731 | 0.6964 | 0.0976 |

**T3. Smallest fixed n (and acceptance number f) with P(pass) ≥ 0.9 at a true rate p**

| class | p | n | f | P(pass) |
|---|---|---|---|---|
| A | 0.001 | 838 | 2 | 0.947 |
| A | 0.002 | 1157 | 4 | 0.9148 |
| A | 0.00333 | 2010 | 10 | 0.9217 |
| B | 0.005 | 93 | 1 | 0.9206 |
| B | 0.01 | 153 | 3 | 0.9315 |
| B | 0.01667 | 234 | 6 | 0.9012 |
| C | 0.01 | 38 | 1 | 0.9445 |
| C | 0.02 | 52 | 2 | 0.9141 |
| C | 0.03333 | 91 | 5 | 0.9161 |

**T4. Sequential plans, checked after every run, cap N_max = 10·n0 (exact DP)**

| class | design | first possible MET | p | P(MET) | P(UNMET) | P(INCONCLUSIVE) | E[runs] | median | 90th pct |
|---|---|---|---|---|---|---|---|---|---|
| A | SEQ-Z | 474 | 0 | 1 | 0 | 0 | 474 | 474 | 474 |
| A | SEQ-Z | 474 | 0.001 | 1 | 6.64e-06 | 3.24e-10 | 739.4 | 474 | 1213 |
| A | SEQ-Z | 474 | 0.00333 | 0.9769 | 9.66e-05 | 0.023 | 1944.9 | 1849 | 3508 |
| A | SEQ-Z | 474 | 0.01 | 0.0097 | 0.0052 | 0.9851 | 4531.5 | >N_max | >N_max |
| A | SEQ-Z | 474 | 0.02 | 6.94e-05 | 0.9902 | 0.0097 | 1505.4 | 1347 | 2871 |
| A | CS-T | 585 | 0 | 1 | 0 | 0 | 585 | 585 | 585 |
| A | CS-T | 585 | 0.001 | 1 | 2.54e-10 | 6.24e-11 | 805.7 | 585 | 1140 |
| A | CS-T | 585 | 0.00333 | 0.9862 | 2.45e-07 | 0.0138 | 1840.1 | 1739 | 3216 |
| A | CS-T | 585 | 0.01 | 0.0054 | 0.0015 | 0.9931 | 4566.2 | >N_max | >N_max |
| A | CS-T | 585 | 0.02 | 7.54e-06 | 0.9841 | 0.0159 | 1718.2 | 1548 | 3180 |
| B | SEQ-Z | 61 | 0 | 1 | 0 | 0 | 61 | 61 | 61 |
| B | SEQ-Z | 61 | 0.005 | 1 | 3.15e-05 | 1.02e-06 | 93.8 | 61 | 200 |
| B | SEQ-Z | 61 | 0.01667 | 0.9327 | 0.0006 | 0.0667 | 244.4 | 200 | 547 |
| B | SEQ-Z | 61 | 0.05 | 0.0481 | 0.0295 | 0.9224 | 551.1 | >N_max | >N_max |
| B | SEQ-Z | 61 | 0.1 | 0.0016 | 0.9776 | 0.0208 | 181.9 | 149 | 391 |
| B | CS-T | 81 | 0 | 1 | 0 | 0 | 81 | 81 | 81 |
| B | CS-T | 81 | 0.005 | 1 | 2.81e-08 | 1.97e-07 | 109.4 | 81 | 184 |
| B | CS-T | 81 | 0.01667 | 0.9594 | 6.69e-06 | 0.0406 | 241.6 | 224 | 489 |
| B | CS-T | 81 | 0.05 | 0.0263 | 0.0075 | 0.9662 | 575.2 | >N_max | >N_max |
| B | CS-T | 81 | 0.1 | 0.0002 | 0.9554 | 0.0444 | 237.9 | 207 | 475 |
| C | SEQ-Z | 23 | 0 | 1 | 0 | 0 | 23 | 23 | 23 |
| C | SEQ-Z | 23 | 0.01 | 0.9999 | 0.0001 | 3.22e-05 | 35.1 | 23 | 66 |
| C | SEQ-Z | 23 | 0.03333 | 0.8979 | 0.0018 | 0.1003 | 88.2 | 66 | >N_max |
| C | SEQ-Z | 23 | 0.1 | 0.095 | 0.0663 | 0.8387 | 189.8 | >N_max | >N_max |
| C | SEQ-Z | 23 | 0.2 | 0.0059 | 0.9696 | 0.0245 | 62.6 | 48 | 145 |
| C | CS-T | 32 | 0 | 1 | 0 | 0 | 32 | 32 | 32 |
| C | CS-T | 32 | 0.01 | 1 | 1.69e-07 | 6.71e-06 | 42.8 | 32 | 60 |
| C | CS-T | 32 | 0.03333 | 0.9356 | 2.96e-05 | 0.0644 | 91.1 | 81 | 199 |
| C | CS-T | 32 | 0.1 | 0.0524 | 0.0151 | 0.9325 | 209 | >N_max | >N_max |
| C | CS-T | 32 | 0.2 | 0.0008 | 0.9349 | 0.0643 | 92.1 | 79 | 195 |

**T4b. False-MET probability at p = p_max: valid sequential tests against naive repeated Clopper–Pearson (exact DP)**

| class | α | SEQ-Z by N_max | CS-T by N_max | naive CP, looks up to n0 | 2·n0 | 4·n0 | N_max |
|---|---|---|---|---|---|---|---|
| A | 0.01 | 0.0097 | 0.0054 | 0.0099 | 0.0204 | 0.0358 | 0.0581 |
| B | 0.05 | 0.0481 | 0.0263 | 0.0485 | 0.0748 | 0.1347 | 0.1953 |
| C | 0.1 | 0.095 | 0.0524 | 0.0985 | 0.1431 | 0.2147 | 0.3088 |

**T5. Upper bound after n0 failure-free runs**

| class | n0 | Clopper–Pearson (fixed n) | CS-T, Beta(1/2, 1/(2 p_max)) | CS-U, Beta(1, 1) |
|---|---|---|---|---|
| A | 459 | 0.01 | 0.0125 | 0.0231 |
| B | 59 | 0.0495 | 0.0651 | 0.1132 |
| C | 22 | 0.0994 | 0.134 | 0.219 |

**T6. Proposed per-case plan: n(c) = n0 of class A at the first submission's α, every class judged on the same runs. The pre-registered record fixes the re-submission rule (§4.5): R = 1 (never re-submitted) tests at α; α_i = α/2^i tests submission 1 at α/2**

| re-submission rule | class | p_max | α of submission 1 | n | pass iff failures ≤ f | exact P(pass) at p_max | P(pass) at p_max/10 | at p_max/4 | at p_max/2 |
|---|---|---|---|---|---|---|---|---|---|
| R=1 | A | 0.01 | 0.01 | 459 | 0 | 0.0099 | 0.6318 | 0.317 | 0.1002 |
| R=1 | B | 0.05 | 0.05 | 459 | 15 | 0.0488 | 1 | 0.9997 | 0.8827 |
| R=1 | C | 0.1 | 0.1 | 459 | 37 | 0.0928 | 1 | 1 | 0.9981 |
| alpha/2^i, i=1 | A | 0.01 | 0.005 | 528 | 0 | 0.005 | 0.5896 | 0.2667 | 0.0709 |
| alpha/2^i, i=1 | B | 0.05 | 0.025 | 528 | 16 | 0.0185 | 1 | 0.9995 | 0.8235 |
| alpha/2^i, i=1 | C | 0.1 | 0.05 | 528 | 41 | 0.0468 | 1 | 1 | 0.9976 |

**T7. Re-submission, class A (n0 = 459): one campaign passes a system at p = p_max with probability 0.0099**

| re-submissions r of an unchanged system | 1 | 2 | 3 | 5 | 10 |
|---|---|---|---|---|---|
| P(some campaign passes) at p = p_max | 0.0099 | 0.0197 | 0.0295 | 0.0486 | 0.0949 |

| submission i | α_i = α/2^i | n0 at α_i | α spent so far |
|---|---|---|---|
| 1 | 0.005 | 528 | 0.005 |
| 2 | 0.0025 | 597 | 0.0075 |
| 3 | 0.00125 | 666 | 0.00875 |
| 4 | 0.00063 | 735 | 0.00937 |

**T8. Correlated runs: clusters (host, day, batch) of m runs with intra-cluster correlation ρ. Exact plan: n0 independent clusters, one run in each**

| class | n0 | m | ρ | design effect 1+(m−1)ρ | runs, modelled (n0·DEFF) | exact plan: clusters (one run each) | exact plan P(pass) at p_max/10 | at p_max/4 |
|---|---|---|---|---|---|---|---|---|
| A | 459 | 5 | 0 | 1 | 459 | 459 | 0.6318 | 0.317 |
| A | 459 | 5 | 0.01 | 1.04 | 478 | 459 | 0.6318 | 0.317 |
| A | 459 | 5 | 0.05 | 1.2 | 551 | 459 | 0.6318 | 0.317 |
| A | 459 | 5 | 0.2 | 1.8 | 827 | 459 | 0.6318 | 0.317 |
| A | 459 | 20 | 0 | 1 | 459 | 459 | 0.6318 | 0.317 |
| A | 459 | 20 | 0.01 | 1.19 | 547 | 459 | 0.6318 | 0.317 |
| A | 459 | 20 | 0.05 | 1.95 | 896 | 459 | 0.6318 | 0.317 |
| A | 459 | 20 | 0.2 | 4.8 | 2204 | 459 | 0.6318 | 0.317 |
| B | 59 | 5 | 0 | 1 | 59 | 59 | 0.744 | 0.4761 |
| B | 59 | 5 | 0.01 | 1.04 | 62 | 59 | 0.744 | 0.4761 |
| B | 59 | 5 | 0.05 | 1.2 | 71 | 59 | 0.744 | 0.4761 |
| B | 59 | 5 | 0.2 | 1.8 | 107 | 59 | 0.744 | 0.4761 |
| B | 59 | 20 | 0 | 1 | 59 | 59 | 0.744 | 0.4761 |
| B | 59 | 20 | 0.01 | 1.19 | 71 | 59 | 0.744 | 0.4761 |
| B | 59 | 20 | 0.05 | 1.95 | 116 | 59 | 0.744 | 0.4761 |
| B | 59 | 20 | 0.2 | 4.8 | 284 | 59 | 0.744 | 0.4761 |
| C | 22 | 5 | 0 | 1 | 22 | 22 | 0.8016 | 0.5729 |
| C | 22 | 5 | 0.01 | 1.04 | 23 | 22 | 0.8016 | 0.5729 |
| C | 22 | 5 | 0.05 | 1.2 | 27 | 22 | 0.8016 | 0.5729 |
| C | 22 | 5 | 0.2 | 1.8 | 40 | 22 | 0.8016 | 0.5729 |
| C | 22 | 20 | 0 | 1 | 22 | 22 | 0.8016 | 0.5729 |
| C | 22 | 20 | 0.01 | 1.19 | 27 | 22 | 0.8016 | 0.5729 |
| C | 22 | 20 | 0.05 | 1.95 | 43 | 22 | 0.8016 | 0.5729 |
| C | 22 | 20 | 0.2 | 4.8 | 106 | 22 | 0.8016 | 0.5729 |

**T8b. Not used: n0 clusters of m runs, every run required clean. Valid, but P(pass) with independent runs (ρ = 0) collapses**

| class | n0 | m | runs | P(pass) at p_max/10 | at p_max/4 |
|---|---|---|---|---|---|
| A | 459 | 1 | 459 | 0.6318 | 0.317 |
| A | 459 | 5 | 2295 | 0.1006 | 0.0032 |
| A | 459 | 20 | 9180 | 0.0001 | 1.05e-10 |
| B | 59 | 1 | 59 | 0.744 | 0.4761 |
| B | 59 | 5 | 295 | 0.2279 | 0.0245 |
| B | 59 | 20 | 1180 | 0.0027 | 3.58e-07 |
| C | 22 | 1 | 22 | 0.8016 | 0.5729 |
| C | 22 | 5 | 110 | 0.331 | 0.0617 |
| C | 22 | 20 | 440 | 0.012 | 1.45e-05 |

**T9. Non-trapping detection campaign (D-formal-25, reported not gated): n_N for a two-sided 95% Clopper–Pearson half-width**

| target half-width | n_N | worst half-width | one-sided 95% lower bound if all detected | 95% interval if half detected |
|---|---|---|---|---|
| 0.1 | 104 | 0.0997 | 0.9716 | [0.4003, 0.5997] |
| 0.05 | 402 | 0.05 | 0.9926 | [0.45, 0.55] |
| 0.03 | 1098 | 0.03 | 0.9973 | [0.47, 0.53] |

**T10. Replays of one seed needed to see a flaky outcome with probability 0.95**

| flaky rate | replays |
|---|---|
| 0.01 | 299 |
| 0.05 | 59 |
| 0.1 | 29 |
| 0.2 | 14 |
<!-- END sample_size.py --markdown -->

How to read the tables:
- **T4, row `p = p_max`:** 84–99% of sequential campaigns are undecided at the cap, as Theorem 2.12 allows. Near the threshold, no design decides (limit candidate L306).
- **T4b:** the naive repeated Clopper–Pearson design is valid only while it cannot look past `n₀`. By `N_max` it reaches 0.058, 0.195 and 0.309 against α = 0.01, 0.05 and 0.10.
- **T5:** the price of anytime validity after `n₀` clean runs. The tuned prior (CS-T) costs a factor of 1.25–1.35 in the bound. The uniform prior (CS-U) costs 2.2–2.3, so it should not be the default.
- **T6:** the per-case plan under each re-submission rule. The pre-registered record fixes one of them.
- **T8 and T8b:** the exact cluster plan costs `n₀` independent clusters with one run each, and its power is that of the zero-failure plan, whatever `m` and `ρ`. Requiring every run of `n₀` clusters of `m` to be clean is valid, but its power collapses.

---

## 5. Simulations

`architecture/spec/adaptive/simulate.py` reproduces each naive procedure failing and each corrected one holding. Its seeds are fixed (`numpy.random.default_rng(20261130 + k)` for experiment `k`). Every record gives:
- a failure probability, with its claimed value;
- the Monte Carlo estimate, with its two-sided 99% Clopper–Pearson interval;
- the exact or closed-form value where one exists;
- for a valid procedure, its power: the smallest true failure probability that the verdict rule flags with probability 0.9 at that record's number of trials (exact binomial, last column).

A valid procedure **holds** if its failure probability is not significantly above the claim (equivalently, coverage not significantly below nominal). A naive procedure **fails as predicted** if its failure probability is significantly above.

The 83 verdicts, and the agreement of each estimate with its exact value, form one family of simultaneous claims. They are therefore judged on simultaneous intervals: Bonferroni over the 83 records, at a per-record level of 0.999880. This rule was adopted after the first full run of draft.1, when one exact value (SIM-4, the fixed plan: 0.049536) fell 2.7 standard errors from its estimate, outside its marginal 99% interval. The seeds were not changed.

Choosing a decision rule after seeing the data is the kind of adaptivity this spec regulates. So, after the review, a **confirmatory run** was made with the final code, the simultaneous rule, and a fresh seed base (`CONFIRM_SEED = 20261202`) written into `simulate.py` before that run. The records added in this revision (SIM-11 to SIM-15, and new records in SIM-1 and SIM-7) were developed with the main seeds; their verdict rule was fixed before their first run.
- In both runs, all 83 verdicts come out as predicted and all 55 exact values lie inside their simultaneous intervals `[computed: simulate.py, output simulate_run.txt; simulate.py --confirm, output simulate_confirm_run.txt and simulate_confirm.json]`.
- Outside their marginal 99% intervals lie 2 of 55 exact values in the main run (SIM-4's fixed plan and SIM-11's capped check, z = +2.66 each) and 1 of 55 in the confirmatory run (SIM-4's fixed plan again, z = +2.59); 0.55 are expected per run.
- The repeat on SIM-4 prompted a check of numpy's binomial sampler at `P(X = 0)` for Bin(299, 0.01). Over 50 seeds of 200,000 draws each, the z-scores have mean −0.19 and standard deviation 1.02, so the sampler shows no bias, and the repeat is chance `[computed: test_adaptive_simulate.py::test_adaptive_numpy_binomial_unbiased]`.

**Power.** A "holds" says nothing about shortfalls smaller than the power column. For 30 of the 45 valid records, a shortfall of 0.3 percentage points is flagged with probability 0.9. The weakest are SIM-7's bit-only reuse (2,000 trials: flagged at 0.077 against 0.05), SIM-14's pool control (4,000 trials: 0.065 against 0.047), and SIM-9's held-out mutants and SIM-15's Bonferroni bins (20,000 trials each: 0.058 against 0.05). Draft.1's SIM-9 held-out record (2,000 trials) could flag a true rate only at 0.077, and its SIM-7 fresh-check record (400 trials) only at 0.017 against 0.00025. Both were raised (to 20,000 trials, and to 200,000 checks).

| Exp. | What it reproduces |
|---|---|
| SIM-1 | Retry until the bound satisfies the requirement, with a t-interval engine (R1: 5 samples, `ε = 0.5`; R2: 20 samples, `ε = 0.4`; at most 20 attempts, `A = 0.05`). The per-attempt δ fails. R-SELECT (uniform and Basel schedules) holds. The conditional reading of R-SELECT fails (Proposition 2.6). Select-then-certify holds, also conditionally on the selection events "selected at attempt ≥ 2" and "selected candidate wrong" (Theorem 2.7) |
| SIM-2 | The two-point adversary: per-attempt accounting reaches 0.395 after 50 attempts (claimed 0.05). R-SELECT admits 5 attempts and gives 0.049 (Proposition 2.4) |
| SIM-3 | Hidden seed grinding defeats coordinator accounting: 0.99996 against a reported 0.01. Counting seeds, or a fresh check, restores validity (Theorem 2.16) |
| SIM-4 | Gate optional stopping (`p_max = 0.01`, `α = 0.05`, cap 10,000): naive repeated Clopper–Pearson gives 0.277. SEQ-Z, CS-T and the fixed plan hold. Re-submission: naive 0.398, spending 0.049 (§4.4, §4.5) |
| SIM-5 | Sample until precise: the fixed-n interval at a data-dependent `n` gives 0.098. A union over looks holds (Theorem 2.10) |
| SIM-6 | Adding `δ_commit` of two runs gives 0.095 against 0.05. Adding spent ledgers holds (Theorem 2.5) |
| SIM-7 | Fresh holdouts hold. One reused holdout: numeric feedback gives 400 of 400 false passes, three verdicts without numbers 1,995 of 2,000; bit-only verdicts with an adaptive attacker hold. Reuse across requests fails; one loop over the sample's lifetime holds (Theorem 2.8) |
| SIM-8 | Split conformal: marginal coverage holds; per-epoch PAC fails without the PAC quantile and holds with it; drift in `P(score \| x)` fails; covariate shift fails unweighted and holds weighted (Theorem 2.14) |
| SIM-9 | `δ_defect` from mutation testing: a per-check rate counted once fails; reusing the development set fails at 100%; a held-out set holds (Rule A-9) |
| SIM-10 | Marginal δ on a hard input fails per input and holds marginally as a fixed plan. Adaptive routing between engines fails at `1/100` and holds at the sum (Rule A-8) |
| SIM-11 | The unit of accounting. Charging received candidates fails under a race, timeouts, crashes of good attempts, and crashing checks re-run as infrastructure faults. Charging launched attempts holds (Definition 1.3) |
| SIM-12 | Marginal validity needs a plan fixed in advance. A drifting engine holds at times fixed in the plan and fails at times chosen from the history; correlated attempts hold with a fixed schedule and fail with a schedule chosen from the history; population bins fail under retries on one input and hold as a fixed plan charged the marginal `P[Fₖ]` (Definition 1.6, Theorem 2.3(c)) |
| SIM-13 | Nested procedures: summing reported `δ_commit` (p-form) fails; charging each call its cap holds (Rule A-1 `nested`) |
| SIM-14 | The hypotheses of a fresh check. A check seeded from a nonce the engine holds, a common-cause offset and an overlapping data pool each fail; per-check nonces revealed after the freeze, independent offsets and fresh rows hold. Kind C read conditionally on `MET` fails; unconditionally it holds (Theorem 2.7) |
| SIM-15 | Calibration bins and epochs. A bin chosen from the calibration data fails, Bonferroni over the candidates holds. Per-bin UCBs at `α_cal` with `α_cal` charged once per epoch fail; UCBs at `α_cal/B` hold (Rule A-8, Proposition 2.15) |

<!-- BEGIN simulate.py --markdown -->
| Exp. | Procedure | Kind | Failure event | Claimed | Estimate | 99% interval | Exact | Verdict | Flagged at (90% power) |
|---|---|---|---|---|---|---|---|---|---|
| SIM-1R1 | R1: retry until the 95% half-width <= 0.5, per-attempt delta 0.05 reported | naive | commit and \|error\| > eps | 0.05 | 0.1535 (30691/200000) | [0.1514, 0.1555] | 0.1530 | fails as predicted | - |
| SIM-1R1 | R1: same runs, committed interval misses the mean (conditional on commit) | naive | committed interval misses \| commit | 0.05 | 0.3873 (45015/116237) | [0.3836, 0.3910] | - | fails as predicted | - |
| SIM-1R1 | R1: R-SELECT, delta_i = A/20, at most 20 attempts | valid | commit and \|error\| > eps | 0.05 | 0.0077 (1535/200000) | [0.0072, 0.0082] | 0.0075 | holds | 0.0525 |
| SIM-1R1 | R1: R-SELECT read conditionally: P(\|error\| > eps \| commit) | naive | \|error\| > eps \| commit | 0.05 | 0.2646 (1535/5802) | [0.2498, 0.2798] | 0.2636 | fails as predicted | - |
| SIM-1R1 | R1: delta-spending delta_k = 6A/(pi^2 k^2), k <= 20 | valid | commit and \|error\| > eps | 0.05 | 0.0086 (1728/200000) | [0.0081, 0.0092] | 0.0088 | holds | 0.0525 |
| SIM-1R1 | R1: select naively, then certify on 20 fresh samples (delta_v = 0.05) | valid | commit and \|error\| > eps | 0.05 | 0.0013 (261/200000) | [0.0011, 0.0015] | - | holds | 0.0525 |
| SIM-1R1 | R1: fresh verifier's bound fails, conditional on selection at attempt >= 2 | valid | verifier bound fails \| selected at attempt >= 2 | 0.05 | 0.0080 (1535/191595) | [0.0075, 0.0086] | - | holds | 0.0526 |
| SIM-1R1 | R1: fresh verifier's bound fails, conditional on the selected candidate being wrong | valid | verifier bound fails \| \|c - v*\| > eps | 0.05 | 0.0231 (1221/52866) | [0.0214, 0.0248] | - | holds | 0.0550 |
| SIM-1R2 | R2: retry until the 95% half-width <= 0.4, per-attempt delta 0.05 reported | naive | commit and \|error\| > eps | 0.05 | 0.0732 (14636/200000) | [0.0717, 0.0747] | 0.0730 | fails as predicted | - |
| SIM-1R2 | R2: same runs, committed interval misses the mean (conditional on commit) | naive | committed interval misses \| commit | 0.05 | 0.1110 (21991/198153) | [0.1092, 0.1128] | - | fails as predicted | - |
| SIM-1R2 | R2: R-SELECT, delta_i = A/20, at most 20 attempts | valid | commit and \|error\| > eps | 0.05 | 8.35e-04 (167/200000) | [6.78e-04, 0.0010] | 8.55e-04 | holds | 0.0525 |
| SIM-1R2 | R2: R-SELECT read conditionally: P(\|error\| > eps \| commit) | naive | \|error\| > eps \| commit | 0.05 | 0.0727 (167/2298) | [0.0594, 0.0877] | 0.0736 | fails as predicted | - |
| SIM-1R2 | R2: delta-spending delta_k = 6A/(pi^2 k^2), k <= 20 | valid | commit and \|error\| > eps | 0.05 | 0.0061 (1225/200000) | [0.0057, 0.0066] | 0.0063 | holds | 0.0525 |
| SIM-1R2 | R2: select naively, then certify on 80 fresh samples (delta_v = 0.05) | valid | commit and \|error\| > eps | 0.05 | 5.70e-04 (114/200000) | [4.42e-04, 7.22e-04] | - | holds | 0.0525 |
| SIM-1R2 | R2: fresh verifier's bound fails, conditional on selection at attempt >= 2 | valid | verifier bound fails \| selected at attempt >= 2 | 0.05 | 0.0072 (1135/158138) | [0.0066, 0.0077] | - | holds | 0.0528 |
| SIM-1R2 | R2: fresh verifier's bound fails, conditional on the selected candidate being wrong | valid | verifier bound fails \| \|c - v*\| > eps | 0.05 | 0.0233 (345/14777) | [0.0203, 0.0267] | - | holds | 0.0596 |
| SIM-2 | two-point engine (delta 0.01 valid per attempt): per-attempt delta, up to 50 attempts | naive | commit a wrong value | 0.05 | 0.3959 (79178/200000) | [0.3931, 0.3987] | 0.3950 | fails as predicted | - |
| SIM-2 | two-point engine (delta 0.01 valid per attempt): R-SELECT: A = 1/20 admits 5 attempts | valid | commit a wrong value | 0.05 | 0.0486 (9710/200000) | [0.0473, 0.0498] | 0.0490 | holds | 0.0525 |
| SIM-3 | two-point engine grinds 20 hidden seeds, reports delta 0.01 once | naive | commit a wrong value | 0.01 | 0.1837 (36747/200000) | [0.1815, 0.1860] | 0.1821 | fails as predicted | - |
| SIM-3 | two-point engine grinds 1000 hidden seeds, reports delta 0.01 once | naive | commit a wrong value | 0.01 | 1.0000 (199991/200000) | [0.9999, 1.0000] | 1.0000 | fails as predicted | - |
| SIM-3 | same engine, seeds committed and counted: the ledger stops it after 5 seeds | valid | commit a wrong value | 0.05 | 0.0490 (9802/200000) | [0.0478, 0.0503] | 0.0490 | holds | 0.0525 |
| SIM-3 | t-engine (R1) grinds 20 hidden attempts, reports delta 0.05 once | naive | commit and \|error\| > eps | 0.05 | 0.1525 (15246/100000) | [0.1495, 0.1554] | 0.1530 | fails as predicted | - |
| SIM-3 | same hidden grinding, then a fresh verifier (20 samples, delta 0.05) | valid | commit and \|error\| > eps | 0.05 | 0.0013 (134/100000) | [0.0011, 0.0017] | - | holds | 0.0536 |
| SIM-4 | fixed zero-failure plan n0 = 299, one look | valid | pass at p = p_max | 0.05 | 0.0508 (10165/200000) | [0.0496, 0.0521] | 0.0495 | holds | 0.0525 |
| SIM-4 | naive: Clopper-Pearson after every run, pass at the first UCB <= p_max (cap 10000) | naive | pass at p = p_max | 0.05 | 0.2771 (55429/200000) | [0.2746, 0.2797] | 0.2760 | fails as predicted | - |
| SIM-4 | SEQ-Z test supermartingale, checked after every run (cap 10000) | valid | pass at p = p_max | 0.05 | 0.0497 (9942/200000) | [0.0485, 0.0510] | 0.0496 | holds | 0.0525 |
| SIM-4 | CS-T confidence sequence lies below p_max, checked after every run (cap 10000) | valid | pass at p = p_max | 0.05 | 0.0305 (6092/200000) | [0.0295, 0.0315] | 0.0303 | holds | 0.0525 |
| SIM-4 | naive: re-submit the unchanged system with fresh seeds, up to 10 campaigns | naive | some campaign passes at p = p_max | 0.05 | 0.3981 (79611/200000) | [0.3952, 0.4009] | 0.3983 | fails as predicted | - |
| SIM-4 | re-submissions with alpha_i = alpha/2^i (n0_i = 368, 437, ...), up to 10 | valid | some campaign passes at p = p_max | 0.05 | 0.0490 (9799/200000) | [0.0478, 0.0503] | 0.0488 | holds | 0.0525 |
| SIM-5 | sample until the half-width <= 0.5: fixed-n 95% t-interval at a data-dependent n | naive | interval at the stopping time misses the mean | 0.05 | 0.0976 (3903/40000) | [0.0938, 0.1015] | - | fails as predicted | - |
| SIM-5 | sample until the half-width <= 0.5: t-interval at level 6*0.05/(pi^2 n^2) at look n (union over looks) | valid | interval at the stopping time misses the mean | 0.05 | 0.0023 (93/40000) | [0.0018, 0.0030] | - | holds | 0.0557 |
| SIM-5 | fixed n = 20 chosen before the data | valid | interval misses the mean | 0.05 | 0.0493 (1974/40000) | [0.0466, 0.0522] | - | holds | 0.0557 |
| SIM-6 | compose two outcomes by adding delta_commit, compare with u = s = 0.05 | naive | some committed bound fails and delta_1 + delta_2 <= u | 0.05 | 0.0948 (37900/400000) | [0.0936, 0.0959] | 0.0950 | fails as predicted | - |
| SIM-6 | compose the spent ledgers (Delta_1 + Delta_2 = 2s), compare with u = 2s | valid | some committed bound fails | 0.1 | 0.0972 (38881/400000) | [0.0960, 0.0984] | 0.0975 | holds | 0.1024 |
| SIM-7 | 200 checks, each on a fresh holdout, beta = A/K | valid | a no-signal candidate passes | 0.05 | 0.0042 (848/200000) | [0.0039, 0.0046] | 0.0042 | holds | 0.0525 |
| SIM-7 | one reused holdout with numeric accuracies fed back (majority-vote attack) | naive | a no-signal candidate passes | 0.05 | 1.0000 (400/400) | [0.9868, 1.0000] | - | fails as predicted | - |
| SIM-7 | the attack's final candidate, checked on fresh holdouts (500 per candidate) | valid | a no-signal candidate passes | 0.00025 | 3.50e-05 (7/200000) | [1.02e-05, 8.57e-05] | 2.11e-05 | holds | 4.58e-04 |
| SIM-7 | one reused holdout, verdicts FAIL / INCONCLUSIVE / PASS (no numbers), stop at the first PASS, 200 checks charged A | naive | a no-signal candidate passes | 0.05 | 0.9975 (1995/2000) | [0.9929, 0.9995] | - | fails as predicted | - |
| SIM-7 | one reused holdout, bit-only verdicts (PASS / not PASS), adaptive attacker, stop at the first PASS, 200 checks charged A | valid | a no-signal candidate passes | 0.05 | 0.0025 (5/2000) | [5.39e-04, 0.0071] | - | holds | 0.0774 |
| SIM-7 | the sample reused across requests, each request bit-only, stopped at its first pass and charged A: request 51 after 50 earlier requests | naive | request 51 commits a no-signal candidate | 0.05 | 0.1943 (38860/200000) | [0.1920, 0.1966] | 0.1939 | fails as predicted | - |
| SIM-7 | the sample as one loop over its lifetime: 200 checks in all (budget A), retired at its first pass | valid | some request commits a no-signal candidate | 0.05 | 0.0042 (847/200000) | [0.0039, 0.0046] | 0.0042 | holds | 0.0525 |
| SIM-8 | split conformal, exchangeable (n = 50, quantile index 46) | valid | test score above the quantile | 0.1 | 0.0990 (19792/200000) | [0.0972, 0.1007] | 0.0980 | holds | 0.1035 |
| SIM-8 | same quantile read per epoch as (0.1, 0.05)-PAC | naive | epoch coverage below 0.9 | 0.05 | 0.4310 (86197/200000) | [0.4281, 0.4338] | 0.4312 | fails as predicted | - |
| SIM-8 | PAC quantile: n = 200, index 188 (n = 50 admits 49) | valid | epoch coverage below 0.9 | 0.05 | 0.0303 (1516/50000) | [0.0284, 0.0324] | 0.0320 | holds | 0.0551 |
| SIM-8 | same calibration, test scores scaled by 1.5 (P(Y\|X) drifted) | naive | test score above the quantile | 0.1 | 0.2071 (41420/200000) | [0.2048, 0.2094] | - | fails as predicted | - |
| SIM-8 | covariate shift, unweighted split conformal | naive | test score above the quantile | 0.1 | 0.2470 (14818/60000) | [0.2424, 0.2515] | - | fails as predicted | - |
| SIM-8 | covariate shift, weighted conformal with the known ratio | valid | test score above the quantile | 0.1 | 0.0861 (5168/60000) | [0.0832, 0.0891] | - | holds | 0.1064 |
| SIM-9 | per-check miss rate m = 0.01 counted once, 20 wrong candidates retried until accepted | naive | a wrong candidate is accepted | 0.01 | 0.1833 (36657/200000) | [0.1811, 0.1855] | 0.1821 | fails as predicted | - |
| SIM-9 | same, charged m at every check (20 m = 0.2) | valid | a wrong candidate is accepted | 0.2 | 0.1833 (36657/200000) | [0.1811, 0.1855] | 0.1821 | holds | 0.2046 |
| SIM-9 | 0/300 escapes on the development mutant set, 95% UCB 0.0099 | naive | true miss rate above the reported UCB | 0.05 | 1.0000 (20000/20000) | [0.9997, 1.0000] | - | fails as predicted | - |
| SIM-9 | held-out mutant set of 300, drawn after freezing, Clopper-Pearson 95% UCB | valid | true miss rate above the reported UCB | 0.05 | 0.0374 (748/20000) | [0.0340, 0.0410] | - | holds | 0.0582 |
| SIM-10 | marginal delta 1/100 (2% hard inputs failing 1/2), 5 retries, on a hard input | naive | commit a wrong value | 0.05 | 0.9685 (193703/200000) | [0.9675, 0.9695] | 0.9688 | fails as predicted | - |
| SIM-10 | same 5 retries as a fixed plan, marginally over the input population (Theorem 2.3(c)) | valid | commit a wrong value | 0.05 | 0.0189 (3788/200000) | [0.0182, 0.0197] | 0.0194 | holds | 0.0525 |
| SIM-10 | routing policy picks, per input, the engine that fails on it; 1/100 charged | naive | commit a wrong value | 0.01 | 0.0204 (4076/200000) | [0.0196, 0.0212] | 0.0200 | fails as predicted | - |
| SIM-10 | same, charged the sum over the engines the policy could choose (2/100) | valid | commit a wrong value | 0.02 | 0.0204 (4076/200000) | [0.0196, 0.0212] | 0.0200 | holds | 0.0216 |
| SIM-11 | race: 5 engines launched at once, wrong answers return first, the first received is committed; charged on receipt (1 x 0.01) | naive | commit a wrong value | 0.01 | 0.0494 (19752/400000) | [0.0485, 0.0503] | 0.0490 | fails as predicted | - |
| SIM-11 | same race, every launched attempt charged (5 x 0.01) | valid | commit a wrong value | 0.05 | 0.0494 (19752/400000) | [0.0485, 0.0503] | 0.0490 | holds | 0.0518 |
| SIM-11 | timeout and retry: correct attempts time out, retried up to 100 launches; charged on receipt (one candidate, 0.01) | naive | commit a wrong value | 0.01 | 0.6338 (253532/400000) | [0.6319, 0.6358] | 0.6340 | fails as predicted | - |
| SIM-11 | same, charged at launch: the cap A = 0.05 admits 5 launches | valid | commit a wrong value | 0.05 | 0.0489 (19552/400000) | [0.0480, 0.0498] | 0.0490 | holds | 0.0518 |
| SIM-11 | good attempts crash with probability 0.9 and are re-run; 5 received candidates charged 0.01 each | naive | commit a wrong value | 0.05 | 0.3843 (76857/200000) | [0.3815, 0.3871] | 0.3819 | fails as predicted | - |
| SIM-11 | same engine, every launched attempt charged (crashed ones included): 5 launches | valid | commit a wrong value | 0.05 | 0.0485 (9690/200000) | [0.0472, 0.0497] | 0.0490 | holds | 0.0525 |
| SIM-11 | randomized check whose exposing tests crash the harness, re-run up to 20 times, delta_v = 0.9^29 = 0.0471 charged once | naive | a wrong candidate passes | 0.0471013 | 0.6197 (247882/400000) | [0.6177, 0.6217] | 0.6190 | fails as predicted | - |
| SIM-11 | same check, every launched run charged: the cap A = 0.05 admits one run | valid | a wrong candidate passes | 0.05 | 0.0480 (19197/400000) | [0.0471, 0.0489] | 0.0471 | holds | 0.0518 |
| SIM-12 | drifting engine, stationary P(bad) = 0.0100: 5 attempts at times fixed in the plan, 0.01 each (Theorem 2.3(c)) | valid | commit a wrong value | 0.05 | 0.0500 (20015/400000) | [0.0492, 0.0509] | 0.0497 | holds | 0.0518 |
| SIM-12 | same engine and ledger, attempt times chosen from the history (at once after a flagged result, else wait 200 steps) | naive | commit a wrong value | 0.05 | 0.0861 (34441/400000) | [0.0850, 0.0873] | 0.0862 | fails as predicted | - |
| SIM-12 | correlated attempts (U_k = U + k/10 mod 1), fixed schedule 0.02/10 each | valid | some attempt fails | 0.02 | 0.0200 (8017/400000) | [0.0195, 0.0206] | 0.0200 | holds | 0.0212 |
| SIM-12 | same attempts, schedule chosen from the history (marginal validity only) | naive | an attempt fails and ledger <= 0.02 | 0.02 | 0.1720 (68787/400000) | [0.1704, 0.1735] | 0.1710 | fails as predicted | - |
| SIM-12 | population bins (delta(narrow) = 0.00558, delta(wide) = 0), retry on one input until narrow (<= 20); ledger = delta(narrow) | naive | commit a wrong value | 0.00558036 | 0.0645 (25815/400000) | [0.0635, 0.0655] | 0.0642 | fails as predicted | - |
| SIM-12 | same engine, fixed plan charging the marginal P(F_k) = 0.005 per attempt: the cap 0.05 admits 10 | valid | commit a wrong value | 0.05 | 0.0401 (16026/400000) | [0.0393, 0.0409] | 0.0401 | holds | 0.0518 |
| SIM-13 | sum of the reported delta_commit (p-form) of up to 100 engine calls: ledger 0.01 | naive | commit a wrong value | 0.01 | 0.6332 (253270/400000) | [0.6312, 0.6351] | 0.6340 | fails as predicted | - |
| SIM-13 | each call charged its cap fixed before the call (0.01): the cap A = 0.05 admits 5 calls | valid | commit a wrong value | 0.05 | 0.0489 (19562/400000) | [0.0480, 0.0498] | 0.0490 | holds | 0.0518 |
| SIM-14 | fingerprint check mod 101, r = PRF(N, request, k) with N known to the engine | naive | a wrong value is accepted | 0.00990099 | 1.0000 (20000/20000) | [0.9997, 1.0000] | - | fails as predicted | - |
| SIM-14 | same wrong value, r from a per-check nonce revealed after the candidate's digest | valid | a wrong value is accepted | 0.00990099 | 0.0098 (196/20000) | [0.0081, 0.0117] | 0.0099 | holds | 0.0138 |
| SIM-14 | engine and verifier share an offset (common cause); event conditional on the selected candidate being wrong | naive | verifier bound fails \| \|c - v*\| > eps | 0.05 | 0.1063 (2930/27566) | [0.1016, 0.1112] | - | fails as predicted | - |
| SIM-14 | independent offsets (control); same event | valid | verifier bound fails \| \|c - v*\| > eps | 0.05 | 0.0239 (649/27175) | [0.0216, 0.0264] | - | holds | 0.0570 |
| SIM-14 | best of 200 no-signal predictors on 2000 pool rows; the check draws 2000 rows from the same pool of 4000 after the freeze (delta_v = 0.0468) | naive | a no-signal candidate passes | 0.0467539 | 0.3755 (1502/4000) | [0.3558, 0.3955] | - | fails as predicted | - |
| SIM-14 | same candidate, checked on fresh rows disjoint from the selection data | valid | a no-signal candidate passes | 0.0467539 | 0.0460 (184/4000) | [0.0379, 0.0552] | 0.0468 | holds | 0.0651 |
| SIM-14 | certify-only (kind C), always-wrong engine, read conditionally on MET | naive | check's bound fails \| MET | 0.05 | 1.0000 (210/210) | [0.9751, 1.0000] | - | fails as predicted | - |
| SIM-14 | same runs, unconditionally (V-PROC; V-SEL with A = Omega) | valid | check's bound fails | 0.05 | 0.0249 (4986/200000) | [0.0240, 0.0258] | - | holds | 0.0525 |
| SIM-15 | bin chosen from the calibration data: smallest 95% UCB among 210 candidate score intervals, reported as delta | naive | reported delta below the true rate | 0.05 | 0.6142 (12284/20000) | [0.6053, 0.6231] | - | fails as predicted | - |
| SIM-15 | same choice, UCBs at alpha/210 (Bonferroni over the candidate bins) | valid | reported delta below the true rate | 0.05 | 0.0076 (151/20000) | [0.0061, 0.0093] | - | holds | 0.0582 |
| SIM-15 | 10 bins fixed in advance, 200 points each; each bin's UCB at alpha_cal = 0.05, charged once per epoch | naive | the smallest delta is below the true rate | 0.05 | 0.2354 (94145/400000) | [0.2336, 0.2371] | 0.2351 | fails as predicted | - |
| SIM-15 | 10 bins fixed in advance, 200 points each; each bin's UCB at alpha_cal/10: simultaneous over the epoch's bins | valid | the smallest delta is below the true rate | 0.05 | 0.0237 (9462/400000) | [0.0230, 0.0243] | 0.0231 | holds | 0.0518 |
<!-- END simulate.py --markdown -->

`P(commit)` and other side quantities are in `simulate_results.json`, for example `p_commit` 0.0290 (R1) and 0.0115 (R2) for R-SELECT, against 0.085 and 0.522 for select-then-certify. Others are `p_commit_and_wrong` for SIM-14's offsets (0.0029 with the shared offset, 0.00076 with independent ones) and `p_met` for kind C (0.00105).

---

## 6. Candidate limits-register entries and open questions

### 6.1 Candidate entries

Placeholder identifiers. The lead assigns real ones on merge. The entries follow `architecture/limits-register/schema.json`.

```json
[
 {
  "id": "L301",
  "title": "Selection among probabilistic bounds costs the sum of the deltas of every attempt launched",
  "category": "mathematical-result",
  "rules_out": "Charging a committed probabilistic bound only its own delta when it was chosen from several attempts (retry until satisfied, best-of-K, recovery, fallback); charging only the candidates received rather than every attempt launched; and charging the independence product 1 - prod(1 - delta_i) for candidates launched together or from a fixed set without an independence model",
  "rests_on": "Black-box attempts whose only guarantee is a per-attempt delta (conditionally valid, or marginally valid under a plan fixed in advance); a selection that may use the candidates' values and bounds",
  "stays_open": "Fresh verification after selection (charges only the check); one anytime stream (charged once); an independence model under D-formal-29 (modelled); deterministic bounds (cost nothing)",
  "evidence": [
   "Theorem 2.3 and Proposition 2.4 [reasoned: architecture/spec/adaptive-validity.md section 2.2]",
   "Exact tightness construction and the two-point adversary [computed: architecture/spec/adaptive/test_adaptive_lib.py; simulate.py SIM-1, SIM-2]",
   "Charging on receipt fails under races, timeouts and crashes; charging launches holds [computed: architecture/spec/adaptive/simulate.py SIM-11]",
   "Countable union bound with weights 6/(pi^2 n^2) [source: Shalev-Shwartz and Ben-David, Understanding Machine Learning, section 7.2, Theorem 7.4]"
  ],
  "status": "proposed",
  "origin": "architecture/spec/adaptive-validity.md section 6.1. Placeholder id"
 },
 {
  "id": "L302",
  "title": "No accounting by deltas gives validity conditional on commit",
  "category": "mathematical-impossibility",
  "rules_out": "Reading a committed result's delta as P(this result is wrong) when the procedure may decline to commit: against a two-point engine every committed probabilistic result is wrong while the procedure-level bound holds",
  "rests_on": "The procedure may return no result; the engine is a black box whose bound is valid per attempt only",
  "stays_open": "Always-commit semantics (a deterministic fallback, P[MET] = 1); certifying on fresh randomness (validity conditional on selection events, not on the check's verdict); model-based selective inference (Gaussian, known selection event; modelled)",
  "evidence": [
   "Proposition 2.6 [reasoned: architecture/spec/adaptive-validity.md section 2.3]",
   "P(wrong | commit) = 0.265 under valid R-SELECT accounting [computed: architecture/spec/adaptive/simulate.py SIM-1R1]",
   "Certify-only read conditionally on MET: 210 of 210 MET outcomes wrong [computed: architecture/spec/adaptive/simulate.py SIM-14]",
   "Benjamini and Yekutieli 2005, eq. (1) and Examples 1-2 [source: JASA 100(469), section 1]"
  ],
  "status": "proposed",
  "origin": "architecture/spec/adaptive-validity.md section 6.1. Placeholder id"
 },
 {
  "id": "L303",
  "title": "Under uncounted retries no record-only accounting certifies an informative bound",
  "category": "mathematical-impossibility",
  "rules_out": "Any rule that assigns a failure allowance below 1 from the committed record alone (value, bound, claimed delta, seed) to a bound that excludes some possible value, and stays valid against every engine valid per attempt at delta when engines or coordinators may retry or choose seeds without recording it",
  "rests_on": "The consumer sees only the committed record and cannot determine the reference value; the engine class is every engine valid per attempt at delta; finite seed space with delta at least one over its size; attempts and seeds are not committed and logged",
  "stays_open": "Seed commitment with an independent nonce and an attempt log (auditable, modelled); fresh verification whose randomness the engine cannot grind",
  "evidence": [
   "Theorem 2.16 [reasoned: architecture/spec/adaptive-validity.md section 2.8]",
   "Exhaustive check over all 2^16 rules on a finite instance [computed: architecture/spec/adaptive/test_adaptive_lib.py::test_adaptive_record_only_rules_certify_no_informative_bound]",
   "P(commit a wrong value) = 0.99996 after 1000 hidden seeds against a reported 0.01 [computed: architecture/spec/adaptive/simulate.py SIM-3]"
  ],
  "status": "proposed",
  "origin": "architecture/spec/adaptive-validity.md section 6.1. Placeholder id"
 },
 {
  "id": "L304",
  "title": "Calibrated deltas are marginal over inputs; per-input distribution-free validity is impossible",
  "category": "mathematical-impossibility",
  "rules_out": "A finite, distribution-free, per-input failure probability derived from calibration data at inputs that are not atoms; reading a calibrated or measured delta as a per-request probability",
  "rests_on": "Distribution-free setting; non-atomic input distribution; one calibration draw per epoch",
  "stays_open": "Per-input repeats; group-conditional (Mondrian) calibration on finitely many groups; modelled transfer; PAC statements per epoch",
  "evidence": [
   "Vovk 2012, Proposition 4 [source: https://arxiv.org/abs/1209.2673 section 5]",
   "Lei et al. 2018, Remark 2.3 [source: https://arxiv.org/abs/1604.04173]",
   "Hard-input mixture: 0.969 per input against 0.019 marginally [computed: architecture/spec/adaptive/simulate.py SIM-10]"
  ],
  "status": "proposed",
  "origin": "architecture/spec/adaptive-validity.md section 6.1. Placeholder id"
 },
 {
  "id": "L305",
  "title": "A reused verification sample with feedback beyond one bit cannot stay valid against adaptive engines",
  "category": "mathematical-impossibility",
  "rules_out": "Efficiently answering more than about n^3 adaptively chosen statistical queries from n samples, and any oracle (even unbounded) answering O(n^2) queries in dimension O(n^2); hence keeping a reused check sample valid when its numeric outputs reach later candidates. Without numbers, each extra distinguishable non-pass outcome multiplies the transcript count, and a reuse bound must charge it",
  "rests_on": "Adaptively chosen queries; cryptographic assumptions for the efficient-oracle result",
  "stays_open": "Fresh randomness per check; one-bit feedback with every non-pass outcome indistinguishable and a stop at the first pass over the sample's lifetime (Theorem 2.8); reusable-holdout mechanisms with bounded overfitting events (Thresholdout)",
  "evidence": [
   "Hardt and Ullman [source: https://arxiv.org/abs/1408.1655 abstract]",
   "Steinke and Ullman, Theorems 1.1-1.2 (informal) [source: https://arxiv.org/abs/1410.1228 section 1]",
   "400 of 400 false passes under a majority-vote attack; 1995 of 2000 with three verdicts and no numbers [computed: architecture/spec/adaptive/simulate.py SIM-7]",
   "The transcript bound sum_j r^(j-1) delta is attained exactly [computed: architecture/spec/adaptive/test_adaptive_lib.py::test_adaptive_bit_only_reuse_and_transcript_bound]"
  ],
  "status": "proposed",
  "origin": "architecture/spec/adaptive-validity.md section 6.1. Placeholder id"
 },
 {
  "id": "L306",
  "title": "Near its threshold no sequential gate decides",
  "category": "mathematical-result",
  "rules_out": "A gate design that always reaches a verdict within a bounded number of runs, with error at most alpha, for every true rate including p = p_max",
  "rests_on": "A sharp threshold p_max with no indifference zone",
  "stays_open": "An explicit INCONCLUSIVE outcome at a cap fixed in advance; an indifference zone (p_max against a smaller design rate) chosen by the owner",
  "evidence": [
   "84-99% of campaigns undecided at N_max = 10 n0 when p = p_max [computed: architecture/spec/adaptive/sample_size.py, Table T4]"
  ],
  "status": "proposed",
  "origin": "architecture/spec/adaptive-validity.md section 6.1. Placeholder id"
 }
]
```

### 6.2 Open questions

| # | Question | Owner |
|---|---|---|
| Q1 | The severity classes and their `p_max` and confidence (§4.1). D-formal-26 leaves them open | owner |
| Q2 | Plan Z (zero failures of every class) or Plan F (acceptance numbers for B and C), §4.3. And whether class C is gated at all | owner |
| Q3 | Default reliability semantics in `eca.req`: procedure-level only, or conditional on `MET` via `P[MET] = 1` (P-REQ-4). Certify-only gives validity conditional on selection events, not on `MET`. And the default scope (P-REQ-5) | owner, `eca.req` |
| Q4 | Error criterion for batch commits (D-formal-35): FWER (the union bound), FCR with Benjamini–Yekutieli adjustment, or FDR with e-BH. e-BH has "FDR at most K₀α/K" for "arbitrarily dependent raw e-values" `[source: https://arxiv.org/abs/2009.02824 §5, Theorem 2]` | owner |
| Q5 | For physical noise engines, whether adaptive R-SELECT (conditional validity) is allowed at all, or only the fixed-plan variant (Theorem 2.3(c)), with each attempt's time and settings fixed in the plan, unless an independence model in time is recorded (Rule A-10) | formal, wp1 |
| Q6 | Release against a probabilistic bound (P-COORD-4): report the deadline's probability, or forbid the release | formal (coordinator) |
| Q7 | Learned coordinator policies and marginal δs (P-COORD-5): group-conditional calibration, or charging the sum over choosable engines | formal, recursive-evolution |
| Q8 | The evidence that suffices for `δ_defect = 0` (a formally verified checker), and whether the proof's assumptions are themselves a lineage | owner, `eca.verifier` |
| Q9 | Lan–DeMets spending as an alternative for gate campaigns with a fixed maximum; its exact binomial boundaries by dynamic programming are not implemented here | formal |
| Q10 | Whether PRF-derived seeds can ever support `certified` (uncertainty O8), or stay `modelled` | formal |
| Q11 | Design of the 246 harmful-shift test: audit sampling rate, `ε_tol`, δ, and the latency of the suspension (§3.4) | formal, wp1 |
| Q12 | The one-sided SEQ-Z null is composite. Under drift, rejecting it shows only that some runs had `pₜ < p_max`. Should Gate 1 use Howard et al.'s average conditional-mean estimand instead, together with the randomized run order of §4.2 `[source: https://arxiv.org/abs/1810.08240 §2: "the setup requires neither independence nor a common mean"]`? | formal, exp-framework |
| Q13 | **Answered by D-formal-38: exp-framework runs it, with authenticated records, separate from the engines evaluated.** Remaining: who runs the seed service and the per-check nonces of Definition 1.5 items 4–5 (an independent party, a public beacon, or the measurement log), and how the coordinator obtains a seed per launch without learning `N` | formal, exp-framework |
| Q14 | **Directed by D-formal-39: formal and wp1 settle it; confidence must account for adaptive selection and accumulated allowances.** Options: wp1's Tier 1 bins under retries: per-input or history-conditional calibration, or the fixed-plan charge at the marginal `P[Fₖ]` (Definition 1.6(a), SIM-12) | formal, wp1 |

---

## Executable reference and checks

| File | What it is |
|---|---|
| `adaptive/adaptive_lib.py` | Special functions without scipy (incomplete beta and gamma, t and normal quantiles); binomial and Clopper–Pearson bounds; exact fixed-n plans; SEQ-Z (`OneSidedMixture`); the beta-binomial confidence sequence; exact sequential dynamic programming; δ-spending schedules; the ledger, charged at launch and refusing p-form entries; calibrators; per-record power of a Monte Carlo verdict |
| `adaptive/sample_size.py` | The Gate 1 tables of §4.8. Exact; about 2 s. Writes `sample_size.json` |
| `adaptive/simulate.py` | The simulations of §5. Fixed seeds; about 50 s. Writes `simulate_results.json`; the console output is in `simulate_run.txt`. With `--confirm`, the confirmatory run with seed base 20261202: `simulate_confirm.json`, console output in `simulate_confirm_run.txt` |
| `adaptive/test_adaptive_lib.py` | Special functions against quadrature and closed forms; exact Clopper–Pearson coverage; exactness and minimality of plans; SEQ-Z one-step supermartingale and exact Ville checks, also under drifting and history-dependent rates; the beta-binomial martingale and exact time-uniform coverage; Theorem 2.3(b) on 600 random adaptive procedures in exact arithmetic (half with history-dependent failure probabilities); Theorem 2.3(c) on 200 procedures with dependent attempts; Proposition 2.4(a), (b) by exact measure and (e) on 300 procedures; the timing counterexample to a fixed schedule; launch against receipt accounting; Theorem 2.16(b) over all 2^16 rules of a finite instance; Theorem 2.8's transcript bounds, attained; Theorem 2.5 (exact measures); Proposition 2.15; the ledger; e-value products, averages and calibrators |
| `adaptive/test_adaptive_sample_size.py` | Staleness of `sample_size.json` and of §4.8; class `n₀`; acceptance numbers under both re-submission rules; validity of the sequential plans; re-submission spending; the one-run-per-cluster plan under heterogeneous clusters; detection campaign half-widths |
| `adaptive/test_adaptive_simulate.py` | Valid procedures hold, naive ones fail, exact values agree (simultaneous intervals); every experiment has both kinds; every valid record states its power; grinding far above the reported δ; the confirmatory run is recorded and all its verdicts are as predicted; numpy's binomial sampler is unbiased where SIM-4 needs it; staleness of `simulate_results.json` (skipped if the numpy version differs) and of §5 |

Run `python3 -m pytest -q -p no:cacheprovider architecture/spec/adaptive` (72 tests, about 80 s) `[computed]`.

What the tests do not show. They are falsification attempts, not proofs; the proofs are the `[reasoned]` items. The Monte Carlo verdicts are measurements with fixed seeds, and each valid verdict detects only shortfalls above its power column. The random streams of `numpy.random.Generator` may change between numpy versions, so on another version the staleness test of `simulate_results.json` is skipped and the verdicts are re-derived. The exact checks of the confidence sequences and of SEQ-Z stop at a finite horizon (`n ≤ 6000`). Ville's inequality covers the rest. The finite instances of Theorems 2.8 and 2.16 check the statements on small spaces, not in general. SEQ-Z under a failure rate that drifts below `p_max` for some runs is not simulated (open question Q12).

## References

Every `[source]` above was read in the downloaded copy named here. The quotations were re-checked against that copy for this draft. Journal volume and page numbers not seen in the copy are `[unverified]`.

- S. R. Howard, A. Ramdas, J. McAuliffe, J. Sekhon, "Time-uniform Chernoff bounds via nonnegative supermartingales", *Probability Surveys* `[unverified: volume]`; arXiv:1808.03204 (v9). §2, Lemma 1, eq. (2.11).
- S. R. Howard, A. Ramdas, J. McAuliffe, J. Sekhon, "Time-uniform, nonparametric, nonasymptotic confidence sequences", *Ann. Statist.* 2021 `[unverified: volume]`; arXiv:1810.08240 (v10, dated 23 Nov 2026 on the copy re-read 2026-12-02). §1 (P1)–(P4); §2 setup; §3.2 eq. (14), Proposition 2; §5; §6, Lemma 3 (proof §C.4); Appendix A.3, Propositions 7–8. Draft.1 placed Lemma 3 in §3.7, which v10 does not have.
- A. Ramdas, P. Grünwald, V. Vovk, G. Shafer, "Game-theoretic statistics and safe anytime-valid inference", *Statist. Sci.*; arXiv:2210.01948. §2.2–2.10, eqs. (2)–(13); §8.1.2.
- V. Vovk, R. Wang, "E-values: calibration, combination and applications", *Ann. Statist.* 2021; arXiv:1912.06116 (v4). §2, Propositions 2.1–2.2; §3, Proposition 3.1, Theorem 3.2; §4.
- P. Grünwald, R. de Heide, W. Koolen, "Safe testing", *JRSS-B* 2024; arXiv:1906.07801 (v5). §1.3, Definition 1, Proposition 2, Corollary 1.
- P. Grünwald, "Beyond Neyman–Pearson: e-values enable hypothesis testing with a data-driven alpha", *PNAS* 2024; arXiv:2205.00901 (v3). §5, "Roving α revisited".
- N. W. Koning, "Post-hoc α hypothesis testing and the post-hoc p-value", arXiv:2312.08040 (v10). Theorem 2.
- I. Waudby-Smith, A. Ramdas, "Estimating means of bounded random variables by betting", *JRSS-B* 2024; arXiv:2010.09686 (v7, re-read 2026-12-02). §4, eq. (23); §4.4, first paragraph; Theorem 1 (the 4-step procedure); Theorem 3 (the hedged capital CS).
- K. K. G. Lan, D. L. DeMets, "Discrete sequential boundaries for clinical trials", *Biometrika* 70(3) (1983) 659–663. Read from a JSTOR scan on a course page (URL in §2.5), not from the publisher.
- S. Shalev-Shwartz, S. Ben-David, *Understanding Machine Learning: From Theory to Algorithms*, Cambridge University Press, 2014; the authors' PDF. §7.2, Theorem 7.4.
- J. Tian, A. Ramdas, "Online control of the familywise error rate", arXiv:1910.04900 (v2). §2, eq. (2).
- Y. Benjamini, D. Yekutieli, "False discovery rate-adjusted multiple confidence intervals for selected parameters", *JASA* 100(469) (2005) 71–81; the author's copy. §1, eq. (1), Examples 1–2.
- W. Fithian, D. Sun, J. Taylor, "Optimal inference after model selection", arXiv:1410.2597. §1.1, eqs. (3)–(4); §1.2.
- J. D. Lee, D. L. Sun, Y. Sun, J. E. Taylor, "Exact post-selection inference, with application to the lasso", *Ann. Statist.* 44(3) (2016) 907–927; arXiv:1311.6238. §5, Theorem 5.2.
- C. Dwork, V. Feldman, M. Hardt, T. Pitassi, O. Reingold, A. Roth, "Generalization in adaptive data analysis and holdout reuse", arXiv:1506.02629. §2.3, Theorem 9.
- M. Hardt, J. Ullman, "Preventing false discovery in interactive data analysis is hard", arXiv:1408.1655. Abstract.
- T. Steinke, J. Ullman, "Interactive fingerprinting codes and the hardness of preventing false discovery", arXiv:1410.1228. §1, Theorems 1.1–1.2 (informal).
- R. Wang, A. Ramdas, "False discovery rate control with e-values", arXiv:2009.02824 (v5). §5, Theorem 2.
- J. Lei, M. G'Sell, A. Rinaldo, R. J. Tibshirani, L. Wasserman, "Distribution-free predictive inference for regression", *JASA* 2018; arXiv:1604.04173 (v2). §2, eq. (2), Theorem 2.2, Remark 2.3.
- V. Vovk, "Conditional validity of inductive conformal predictors", arXiv:1209.2673 (v2). Propositions 2a, 2b, 4.
- R. J. Tibshirani, R. Foygel Barber, E. J. Candès, A. Ramdas, "Conformal prediction under covariate shift", NeurIPS 2019; arXiv:1904.06019 (v3). Model (6), Corollary 1.
- R. Foygel Barber, E. J. Candès, A. Ramdas, R. J. Tibshirani, "Conformal prediction beyond exchangeability", *Ann. Statist.* 2023; arXiv:2202.13415 (v5). Theorem 2.
- I. Gibbs, E. J. Candès, "Adaptive conformal inference under distribution shift", NeurIPS 2021; arXiv:2106.00170 (v3). Proposition 4.1.
- A. Podkopaev, A. Ramdas, "Tracking the risk of a deployed model and detecting harmful distribution shifts", ICLR 2022; arXiv:2110.06177 (v4). Proposition 1, Remark 3, Appendix A.1.
- S. Bates, A. Angelopoulos, L. Lei, J. Malik, M. I. Jordan, "Distribution-free, risk-controlling prediction sets", arXiv:2101.02703 (v3, re-read 2026-12-02). §2.1–2.2, eqs. (1)–(4), Theorem 1 and its hypotheses.
- A. N. Angelopoulos, S. Bates, E. J. Candès, M. I. Jordan, L. Lei, "Learn then test: calibrating predictive algorithms to achieve risk control", arXiv:2110.01052. §2, Theorem 1.
- R. Just, D. Jalali, L. Inozemtseva, M. D. Ernst, R. Holmes, G. Fraser, "Are mutants a valid substitute for real faults in software testing?", FSE 2014; the author's copy. Abstract, §1.
- M. L. Head, L. Holman, R. Lanfear, A. T. Kahn, M. D. Jennions, "The extent and consequences of p-hacking in science", *PLoS Biol.* 13(3) e1002106 (2015). Abstract.
- D. Picard, "torch.manual_seed(3407) is all you need: on the influence of random seeds in deep learning architectures for computer vision", arXiv:2109.08203 (v2). Abstract.
- Repository: `architecture/spec/uncertainty.md` (1.0.0-draft.3, working tree, 2026-11-30; R-SELECT re-read 2026-12-02), `architecture/spec/coordinator-protocol.md` (1.0.0-draft.4, working tree; C-SELECT re-read 2026-12-02), `architecture/contracts/requirement/SPEC.md` (1.0.0-draft.1), `architecture/proposals/2026-11-30-formal-gate1-text.md` (revision 2), `architecture/decisions/D-formal-25`–`D-formal-35`, `architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L15-L19-L40.md` §3.

## Changelog

| Version | Date | Change |
|---|---|---|
| 1.0.0-draft.2 | 2026-12-02 | Records the owner's decisions; no rule changes. Q13 answered by D-formal-38 (exp-framework runs the seed service, with authenticated records, separate from the engines evaluated). Q14 directed by D-formal-39 (formal and wp1 settle Tier 1 confidence under retries; it must account for adaptive selection and accumulated allowances). §4.1 classes approved as prototype acceptance criteria (D-formal-36). Any critical failure blocks passage pending mitigation and re-verification, so the re-submission-safe plan (§4.5) is the default (D-formal-37) |
| 1.0.0-draft.1 | 2026-11-30 | First draft, answering D-formal-34 and D-formal-26. The model of an adaptive procedure and three validity notions (§1). Sixteen numbered results (2.1–2.16) with proofs or opened citations (§2): deterministic bounds; the adaptive union bound with δ-spending, in budget, ledger (p-form), fixed-schedule and score-dependent forms; tightness and the invalidity of Šidák; composition of run-dependent δs; procedure-level-only guarantees; fresh verification and bit-only reuse; Ville, confidence sequences, the beta-binomial sequence and SEQ-Z; e-values; calibration and shift; pre-run events over the eligible set; the impossibility of record-only accounting under uncounted retries. Rules A-1 to A-10 and 39 numbered proposals to seven documents (§3). The Gate 1 sampling plan, with proposed severity classes for the owner to confirm (§4). Ten simulations, 49 records with simultaneous intervals (§5). Six candidate limits entries and twelve open questions (§6). Code and 62 tests in `architecture/spec/adaptive/`. |
| 1.0.0-draft.1 (revised) | 2026-12-02 | Fixes after two adversarial reviews (proof lens, simulation lens). The version is kept, because draft.1 is unreleased. **Unit of accounting:** attempts are charged at **launch** (Definition 1.3), not on receipt; crashed, timed-out and cancelled attempts stay charged (Definition 1.4); Rule A-1 `examined` becomes `launched`, which agrees with P-LOG-1 (review blocker; SIM-11). **Check randomness:** a per-check nonce revealed after the candidate's digest, never a nonce the engines hold; seeds from a seed service, consecutive indices, replay charges (Definition 1.5, Rule A-3, A-5, P-ENG-2, P-VER-2; review blocker; SIM-14). **Fixed plan:** marginal validity needs each attempt's time and settings fixed in advance (Definition 1.6(b), Theorem 2.3(c), P-ENG-6, Q5; SIM-12). **Population-scope δs** are not conditionally valid under retries on one input, so Theorem 2.3(d) does not apply to them and Rule A-1 forbids `conditional` with `population` (Definition 1.6(a), §2.2 item 4, Rule A-8; SIM-12). **p-form δs** never enter a ledger; nested procedures are charged their cap at launch (Rule A-1 `nested`, A-2, A-6, P-ENG-1, P-COORD-7; SIM-13). **Kind C** gives validity conditional on selection events, not on `MET` (Theorem 2.7, Table 1.8, Rule A-7, P-REQ-4, Q3; SIM-14). **(H1)** is an independence claim needing evidence; no shared apparatus, offset, drift or data pool (§2.4, Rule A-10; SIM-14). **Theorem 2.8:** one bit with every non-pass outcome indistinguishable, the δ schedule as a function of `R`, the bound `Σ r^{j−1} δ` for `r` non-pass values, and one loop over a sample's lifetime (Rule A-3, P-VER-2, L305; SIM-7). **Proposition 2.15** re-proved without conditioning on the seed material, with the engine–lineage hypothesis (H-pre) named and the counterexample's independence stated; `α_cal` simultaneous over an epoch's bins (SIM-15). **Theorem 2.16(b)** replaced by a statement over the class of engines valid at δ: a record-only rule robust to grinding gives allowance 1 to every informative bound; L303 retitled and narrowed; coverage among committed results no longer cited as evidence. **Šidák:** valid for sequential observed attempts with fixed δs (new Proposition 2.4(e)); invalid for concurrent launches and fixed sets; Lemma 2.2's unused hypothesis dropped. **Rule A-2:** the p-form claim carries `δ_fault`. **Theorem 2.1** charges the eligible lineages. **Unstated conditions** added to Theorem 2.5(iii), the Proposition 2.15 counterexample, Theorem 2.8 and Theorem 2.14(a). **Gate 1:** n = 459 requires R = 1; under α/2^i the first submission needs 528 (16 and 41 for B and C), and the pre-registered record fixes the rule (§0, §4.3, §4.5, §4.7, T6). The exact cluster plan takes one run per independent cluster; the plan of n₀ clusters of m runs is valid but has almost no power (§4.2, T8, T8b). **Citations:** Howard et al. Lemma 3 is in §6 (v10); WSR's generic CS is §4.4 with Theorem 1; RCPS Theorem 1's hypotheses listed. **Reporting:** I_0.9(188, 13) = 0.0320 exact; SIM-1's P(commit) comparison is not at equal cost; SIM-7 relabelled and given a real reuse loop; the Gate 1 text is revision 2. **Simulations:** five new experiments (SIM-11 to SIM-15) and new records in SIM-1 and SIM-7, 83 records in all; a power column; more trials for SIM-7's fresh check, SIM-8's covariate shift and SIM-9's mutants; the hard-coded coverage literal removed; a confirmatory run with a fresh seed base fixed before it ran, all verdicts as predicted. **Tests:** 72 (was 62): exact constructions for Proposition 2.4, dependent and fixed-plan cases of Theorem 2.3, Šidák for sequential attempts, the timing counterexample, launch accounting, Theorem 2.16(b) by brute force, Theorem 2.8's transcript bounds, a drifting-rate Ville check, the one-run-per-cluster plan, both re-submission rules, the confirmatory run and the binomial sampler. New proposals P-UNC-8 and P-COORD-8; new open questions Q13 and Q14. Disputed findings: none. |
