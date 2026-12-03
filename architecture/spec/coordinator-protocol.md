# ECA coordinator protocol: state machine and invariants

| | |
|---|---|
| **Identifier** | `eca.spec.coordinator` |
| **Version** | 1.0.0-draft.4 (see [Changelog](#changelog)) |
| **Lifecycle status** | Experimental (draft). Adoption requires a recorded [project decision](../decisions/README.md) |
| **Checked with** | **TLA+/TLC** ([`tla/CoordinatorProtocol.tla`](tla/CoordinatorProtocol.tla), [`tla/TwoRequests.tla`](tla/TwoRequests.tla); TLC 2026.11.28), **and** an exhaustive explicit-state explorer in Python ([`coordinator/explore.py`](coordinator/explore.py), [`coordinator/explore_multi.py`](coordinator/explore_multi.py)). The two encodings were written separately and find identical state counts for identical parameters; since draft.4, `run_tlc.py` checks this equality on every passing coordinator and two-request run |
| **Depends on** | `eca.req` (requirement, outcome, `on_unmet`, `admission`, reliability), `eca.engine` (cost models of `kind = upper`; whether an engine's bounds are probabilistic), `eca.verifier`, `eca.spec.uncertainty` 1.0.0-draft.3 (R-SELECT, read in the unreleased working-tree text, §1.1; `δ_defect` in Definition 8.5 not yet there, §1.3) |
| **Answers** | Doc: Adaptive collaboration loop (diagram), "Reserve first", "Keep intermediate results", "Check cheaply, during execution". Audit B7, B8. Review triage (2026-11-30) rows RM-1, RC-7(b), RC-18, RC-19, and the adversarial review of draft.4 (2026-11-30) |

Evidence tags: `[source]` (read in a cited text), `[computed]` (checked by a committed script, command given), `[measured]`, `[reasoned]` (argument given here), `[unverified]`.

## 0. What this fixes and what it leaves free

**Fixes:** the protocol states every coordinator passes through for one request, which transitions are allowed, and the invariants that must hold in every reachable state.

**Leaves free:** the policy that chooses among enabled transitions, which is what the doc says evolves. That covers which engines to run, when to verify, when to release reserve, and when to stop refining.

## 1. Phases and transitions

One request, one resource dimension. Section 5 gives the extension to several resources and requests.

| Phase | Meaning |
|---|---|
| `INIT` | Request received. Nothing spent |
| `RUN` | Admitted; the reserve is held; engines cooperate |
| `MET` | Committed; every predicate of the requirement holds |
| `UNMET` | Committed with honest bounds; some predicate fails |
| `REJECTED` | Refused before spending anything |

**State variables:**
- `B`: the request's budget (from `eca.req` `deadline`, `energy` or `memory`);
- `R`: the reserve held;
- `S`: spent so far;
- `cand`: the latest unverified candidate, if any;
- `best`: the best *verified* state, initially the inputs;
- `D` (draft.4): the **accumulated failure allowance** spent, the sum of `δ(c)` over every candidate `c` the coordinator has received for this request (§1.1).

**Parameters of the request** (draft.4):
- `A`: the requirement's failure allowance, the part of `1 − ρ` the coordinator may spend on probabilistic bounds (`eca.req` computes it from the reliability `ρ` and the fault bound `δ_fault`). The coordinator counts in whole units of a quantum it chooses, rounding `A` **down** and every `δ` **up**, which is sound;
- `δ(c)`: the failure allowance that candidate `c` **adds**, for its bound *as established*. It is the `δ` of its engine's error model, composed with the bounds of the inputs it was given (`0` for a deterministic engine), plus, when the check that establishes the bound is randomized, that check's own `δ`. An example of a randomized check is a probabilistic verifier such as Freivalds' check (`eca.verifier` VI-O4) `[reasoned]`;
- `δ_defect`: the defect allowance of the verifier lineage (§1.3).

A bound **rests on** every probabilistic bound and every verifier lineage it was derived from or established by. It is **probabilistic** if it rests on at least one probabilistic bound. Two consequences follow. First, a deterministic engine that refines a probabilistic `best` produces a probabilistic bound with `δ(c) = 0`: re-planning starts from `best` (I3), and the seed's possible failure is already counted in `D`. Second, a fallback bound that is not certified rests on whatever its seed's bound rests on (§1.1, rule 5) `[reasoned]`. The model has neither re-planning engines nor randomized checks (§3).

`F(x)` is the fallback's **cost upper bound** when seeded with state `x`. It comes from an `eca.engine` cost model of `kind = upper`. Since draft.4 it covers the fallback's **whole** job (§1.2): computing its result *and* establishing that result's bound at the requirement's error sense and minimum derivation, `F(x) = compute(x) + cert`. `F₀ = F(inputs)`.

| Transition | Guard | Effect |
|---|---|---|
| **admit** | `F₀ ≤ B` | `R := F₀`, `D := 0`; to `RUN` |
| **reject** | `F₀ > B` (and, under `on_unmet = reject`, no plan can meet the requirement) | to `REJECTED`; `S` stays 0 |
| **engine step** (cost `c`) | `RUN`, no pending candidate, `S + c + R ≤ B`, and, if the candidate's bound will be probabilistic, `D + δ(cand) + δ_defect ≤ A` | `S += c`; `D += δ(cand)`; `cand :=` the engine's output, with its *claimed* bound |
| **check** (cost `c_v`) | `RUN`, a candidate exists, `S + c_v + R ≤ B` | `S += c_v`; the verifier establishes the candidate's bound. If it is better than `best`, then `best := cand`. In every case `cand := none`. `D` is unchanged: a rejected candidate's `δ` stays counted |
| **discard** | a candidate exists | `cand := none`. Its `δ` stays counted |
| **release** | `F(best) < R` | `R := F(best)`, so spendable budget grows as verified progress lowers the fallback's cost |
| **commit (met)** | `best` satisfies the requirement (`eca.req` §4, §5), and `δ_commit ≤ A` where `δ_commit = (D if best's bound is probabilistic, else 0) + δ_defect` | to `MET`; the outcome carries `best`, its verified bound and `δ_commit`, split into its selection part and its `δ_defect` part (§2.1, open question 2) |
| **fallback** | `RUN` (always enabled) | run the fallback seeded with `best`, paid from `R`: compute its result, then establish its bound at the requirement's sense and minimum derivation. Commit it with that bound and `δ_fb`. If the bound was **certified**, it rests only on the lineage that certified it, so `δ_fb = δ_defect`. If it was **not** certified (no certification step is needed, or the deadline cut it), it is the fallback's a-priori bound, derived from the seed's, so `δ_fb = (D if best's bound is probabilistic, else 0) + (δ_defect if a check established best)`. That is `0` only when the seed is the inputs. The commit is `MET` if the requirement holds, including `δ_fb ≤ A`, else `UNMET`, with `on_unmet` deciding whether the value is delivered |

The doc's diagram maps onto this as follows:
- *Requirements met? → yes → Commit* is **commit (met)**;
- *no → Spendable budget left? → yes → Re-plan* is another **engine step** or **check**;
- *no → Fallback on the reserve* is **fallback**.

### 1.1 Selection and the failure allowance (draft.4; triage RM-1, RC-7(b))

The loop (engine step, check, keep the better candidate, commit once the requirement holds) is a **selection procedure**. When candidates' bounds are probabilistic, the committed candidate's own per-attempt `δ` is not a valid failure probability for the committed result: retrying until a bound looks good selects the attempts whose bounds failed. The mathematics review measured this by Monte Carlo: 95% intervals selected by "retry until the half-width is at most h" cover the truth in 87.4%, 78.2% and 61.1% of committed results for h = 1.0, 0.75 and 0.5, and an adversarial engine whose every attempt is a valid 99% bound drives coverage to 0 `[measured: mathematics review RM-1, its script kept with the session's scratch files and re-run in the triage]`. The uncertainty spec's answer is the selection rule: when a procedure examines `K` candidates whose bounds are probabilistic and picks one using their values or bounds, the committed failure probability is the sum of the `K` deltas (union bound); deterministic bounds (`δ = 0`) are unaffected `[source: eca.spec.uncertainty 1.0.0-draft.3, §8, Rule R-SELECT items 1–3, read in the working tree on 2026-11-30 for this revision; that draft is unreleased and still being edited]`. Draft.4 as first written cited the rule before its text existed; the review flagged this, and the text was read once it had landed. R-SELECT item 1 confirms this draft's reading of "deterministic bounds are unaffected": "If the committed bound is deterministic, `δ' = 0`". Item 1 also sums over every candidate examined, "committed or not, kept or discarded, including candidates examined before a detected fault". Item 3 forbids resetting the sum and, when no candidate qualifies, commits "a deterministic fallback, or no result". R-SELECT lists the fallback among the candidates. Two points in this draft go beyond its text and need agreeing with it (open question 7): counting randomized checks (rule 1), and treating a bound derived from a probabilistic one as probabilistic (§1, "rests on"; rule 5).

**Rule C-SELECT (delta accounting).** The coordinator:
1. counts a candidate as **examined as soon as it receives it**, and adds `δ(c)` to `D` then. A later check, discard, keep or rejection may depend on the candidate's value or claimed bound, so it is part of the selection whatever happens to it. This covers the review's "retry until the bound looks good", which is engine step → discard → engine step. A **randomized check** is a probabilistic event of the same kind: its `δ` is added to `D` when the check runs, whatever its verdict, because keeping the first candidate that passes a randomized check is itself a selection (not modelled, §3);
2. **never resets `D`** within a request. A detected fault followed by recovery (a check rejects a corrupt candidate, and the coordinator runs another engine step or the fallback) is part of the same selection procedure, so the candidates examined before the fault stay counted;
3. commits as `MET` only when `δ_commit ≤ A`, and the outcome reports `δ_commit`: the accumulated `D` (plus `δ_defect`) when the committed bound is probabilistic, never the committed candidate's own `δ`. A committed bound that is **deterministic** reports `δ_defect` only: selection cannot make a bound fail that holds for every outcome `[reasoned]`;
4. **exhaustion:** an engine step whose candidate's bound is probabilistic is enabled only while `D + δ(cand) + δ_defect ≤ A`. The allowance is spent like budget. Once no such step fits, deterministic engine steps and checks remain enabled, and they can still lead to `MET`; a probabilistic `best` already kept can also still be committed, since its `D` is within `A`. Otherwise the coordinator takes the **fallback** on the reserve. We chose the fallback over committing `UNMET` at once because the reserve exists for exactly this case. A *certified* fallback bound is established after the fact, so it rests only on the certifying lineage and carries no selection risk (its cost can, open question 1). An *uncertified* one rests on its seed and pays for it (rule 5). With a probabilistic `best`, that charge is `D + δ_defect ≤ A`, by the guard above, so the fallback can still be `MET`. It commits `MET` if its bound meets the requirement, `UNMET` otherwise. Treating exhaustion of `A` like exhaustion of the spendable budget keeps the doc's guarantee that no request is stranded: the fallback stays enabled (no deadlock is `[computed]`, §4);
5. (added after the review of draft.4) **charges an uncertified fallback for its seed.** The modelled fallback is exact only from a correct seed. From a seed whose bound has failed, it is slower and its result is wrong (`FB(CORRUPT) = CORRUPT` in both models). This is also why the mutant `fallback-from-unverified` overspends. The fallback's a-priori bound is therefore derived from the seed's, and fails whenever the seed's does. It reports the seed's `δ`: `D` if `best`'s bound is probabilistic, plus `δ_defect` if a check established `best`. When the fallback certifies its result, the certification establishes the bound after the fact, and a sound lineage reports a wrong result with an honest, unbounded bound. That bound rests only on the certifying lineage. Draft.4 as first written reported `δ = 0` for every uncertified fallback. The review found two strategies that commit a wrong `MET` with `δ = 0`, and the second also bypasses F-D9 (§1.3):
   - **S1:** at `A = 1`, `cert = 0`: a probabilistic candidate whose bound fails, then `check:accept`, then the fallback;
   - **S2:** at `A = 0`, `cert = 0`, `δ_defect = 1`: a corrupt candidate accepted by a defective lineage, then the fallback.

   The mutant `fallback-ignores-seed-delta` restores that rule and is caught by I7 and, under fault injection, by J (§2.1).

**Why `δ_commit` is a valid failure probability** `[reasoned]`. Assume each probabilistic candidate `i`'s bound fails with probability at most `δᵢ` given everything before it was produced (fresh randomness for each candidate, independent of earlier candidates and verdicts, which eca.spec.uncertainty 1.0.0-draft.3 makes a requirement in R-SELECT item 2 `[source: working-tree text, read 2026-11-30]`), and that the verifier lineage is defective with probability at most `δ_defect`. Let `Dᵢ` be `D` just after candidate `i` was received. `D` never decreases, and `δᵢ` is known before `i` is produced, so for every `s`:

`P[some received i with Dᵢ ≤ s fails] ≤ Σᵢ E[δᵢ · 1{i received, Dᵢ ≤ s}] = E[Σ_{received i, Dᵢ ≤ s} δᵢ] ≤ s`.

The last step holds because the `δᵢ` whose running sum stays at most `s` add up to at most `s`. The same holds for every probabilistic event the coordinator counts, randomized checks included, since each is added to `D` when it happens. There are four cases for the committed bound:
- a committed probabilistic bound fails only if the lineage is defective or the committed candidate `j`, for which `D_j ≤ D`, failed;
- a committed deterministic bound fails only if the lineage is defective;
- a certified fallback bound fails only if the certifying lineage is defective;
- an uncertified fallback bound fails only if its seed's bound failed. It reports the seed's `δ` (rule 5), so this reduces to the first two cases, or cannot happen when the seed is the inputs.

In every case `P[the committed bound fails and δ_commit ≤ t] ≤ t` for every `t`. The model checks the combinatorial core of this argument under injected failures (invariant J, §2.1) `[computed]`. The reported `δ_commit` is therefore valid in the strong sense used for data-dependent error rates. `eca.req`'s check `δ_commit + δ_fault ≤ 1 − ρ` is sound with it, and, by the exhaustion guard, `δ_commit ≤ A` on every path. One caution follows: adding two *data-dependent* deltas, such as two coordinator outcomes, is sound only up to a factor 2 by this argument. A consumer that composes the outcome with other probabilistic bounds SHOULD use the procedure's cap `A` (open question 2).

### 1.2 The reserve covers certifying the fallback's result (draft.4; triage RC-19)

**Rule C-CERT.** `F(x)` includes establishing the fallback result's bound at the requirement's error sense and minimum derivation, not only computing the result: `F(x) = compute(x) + cert`, with `cert ≥ 1` when the requirement needs a certified forward bound that the fallback does not produce as a by-product (for example an a-posteriori forward-error bound for a solve, which can itself cost O(n³), limit L7) `[source: consistency review RC-19]`. The certification is paid from the reserve, like the rest of the fallback. Checks of *candidates* are still paid from the spendable budget, never from the reserve (rule 1 of §2).

Without this, a hard deadline cuts the certification, and the fallback commits with a bound below the minimum derivation. That bound fails `min_derivation`, so the commit is `UNMET` even when the result is good. The mutant `reserve-without-certification` shows this (§4). Proposal E8 in [`../proposals/2026-11-30-formal-doc-edits.md`](../proposals/2026-11-30-formal-doc-edits.md) states that checks are never paid from the reserve but not that the reserve includes certification. It needs the same amendment (not edited here).

### 1.3 The verifier's own defects (draft.4; triage RC-18)

A design defect in a verifier lineage (one implementation, with its own code and assumptions) is one event that can falsify every verdict it gives, so it is counted **once per lineage** whose verdicts a commit rests on, not once per check `[reasoned: union bound over lineages]`. A `commit (met)` rests on the verifier that checked the candidates. A fallback commit rests on the lineage that certified its bound or, if its bound was not certified, on whatever its seed rests on: the lineage that checked `best`, unless `best` is still the inputs (§1.1, rule 5). The protocol adds `δ_defect` of each such lineage to `δ_commit`, and reserves room for it in the exhaustion guard. The model has one lineage that both checks and certifies. With `A < δ_defect`, no commit that rests on the lineage can be `MET` `[computed: test_explore.py, test_uncertified_fallback_is_charged_for_its_seed]`. The only `MET` left is an uncertified fallback seeded by the inputs, whose bound rests on no verifier. That is the triage's decision F-D9 in protocol form: a reliability of exactly 1 can be met only if the owner waives the defect allowance by name. Draft.4 as first written claimed this but did not achieve it. The review's strategy S2 reached `MET` through an uncertified fallback seeded by a checked `best`, and `explore.py` found 27 such `MET` states at `B = 12` with the other parameters at their defaults. Those 27 are now `UNMET` with `δ = 1`, and the 9 `MET` states left are fallbacks from the inputs `[computed]`. Whether `ρ = 1` can be required at all is `eca.req`'s waiver rule, outside this protocol. The fallback's own design defects are not counted here, because RC-18's fix counts verifier lineages only. The definition of `δ_defect` belongs to `eca.spec.uncertainty`: the triage assigns it to draft.3's Definition 8.5 `[unverified: that definition's working-tree text, read on 2026-11-30, has no δ_defect yet]`.

## 2. Invariants

I1–I8 hold in every reachable state of the protocol model, and both checkers check every one of them in every state. J is checked in every state of the fault-injection model (§2.1).

| # | Invariant | Why |
|---|---|---|
| **I1** | In `RUN`: `R ≥ F(best)`, the fallback's true cost from the seed it will actually use, **certification included** (draft.4) | "Reserve first": the fallback can always be paid, and its result certified. This is the prompt's example invariant, stated against the *verified* seed |
| **I1b** | In `RUN`: `S + R ≤ B` | The reserve is unspent budget, not borrowed |
| **I2** | Always: `S ≤ B` | Never overspend; with I1 this gives the hard deadline |
| **I3** | In `RUN`: `best` is verified (its claimed bound equals its established one) | Audit B8: re-planning and the fallback start only from verified intermediates |
| **I4** | In `MET` and `UNMET`: the committed result's true error ≤ its reported bound | Doc principle 6: honest bounds, never hidden |
| **I5** | In `MET`: the requirement holds | No false "met" |
| **I6** | In `REJECTED`: `S = 0` | "Say so before spending anything" |
| **I7** (draft.4) | In `MET` and `UNMET`: the reported `δ` equals the `δ` that R-SELECT assigns to the committed result, computed from ghost facts. That `δ` is the accumulated `δ` of every probabilistic candidate received if the committed bound rests on a probabilistic bound (else 0), plus `δ_defect` of the lineage it rests on. In `MET`, that `δ ≤ A` | RM-1, RC-7(b), RC-18: no understated failure probability, and no `MET` beyond the allowance |
| **I8** (draft.4) | In `MET` and `UNMET`: the committed bound, the fallback's included, is at the requirement's sense and minimum derivation, and `S ≤ B` | RC-19: the reserve pays for a certified fallback result within the deadline |
| **J** (draft.4, after its review) | Under fault injection only (§2.1): a committed bound that is wrong is paid for by the reported `δ`. Either its selection part covers the candidate whose bound failed, or its `δ_defect` part covers the defective lineage | RM-1, RC-18: the accounting pays for every failure that can make the committed bound wrong |

The model checks I7 against a `δ` computed from **ghosts** alone:
- `G`, the running sum of the units received;
- on each record, the kind its engine gave it (`gk`) and whether a check of the lineage established it (`gv`).

Only the engine step and the check write the ghosts, no other transition or mutant does, and no guard reads them. Draft.4 as first written read the record's `d`, which the coordinator writes, so a check that relabelled a kept probabilistic candidate as deterministic went unnoticed. The review's mutant `launder-on-check` showed this: both checkers explored 1,457,983 states without error. It is now caught by I7, and by J. I7 checks that the coordinator's bookkeeping (`D`, and each record's `d` and `v`) gives the same `δ` as the facts. In particular, `D` is never decremented or reset, and no record's kind is relabelled `[computed]`. I7 does not check that this `δ` pays for every failure. J does that, under fault injection (§2.1) `[computed]`. That the accounting gives a valid failure probability is the argument of §1.1 `[reasoned]`: a finite model of choices cannot represent probabilities.

Two further properties are checked:
- **No deadlock:** every non-terminal state has an enabled transition. In particular, **fallback** is always enabled in `RUN` and affordable by I1.
- **Termination:** the state graph is acyclic, so every run reaches `MET`, `UNMET` or `REJECTED` within the budget.

Together these give the doc's guarantee: *running out of budget never strands a request*. Since draft.4 this includes running out of failure allowance.

**Rules the invariants force, which the doc does not yet state.**
1. **Checks are paid from spendable budget, never from the reserve** (guard of **check**). The mutant `unbudgeted-check` breaks I1b.
2. **The reserve may be released only against verified progress** (`F(best)`, not `F(cand)`). The mutant `release-unverified` breaks I1.
3. **The fallback starts from the best *verified* state.** The doc's diagram says "Starts from best result so far". With an unverified seed, mutant `fallback-from-unverified` overspends (I2): a corrupt seed can make an iterative fallback slower than starting from scratch, which the reserve did not cover. And with mutant `commit-unverified`, the committed bound is dishonest (I4).
4. (draft.4) **Every probabilistic candidate received counts toward the committed `δ`** (C-SELECT). Seven mutants break I7, and under fault injection each also breaks J checked alone:
   - `per-attempt-delta` checks each candidate's own `δ` against `A` and reports only the committed candidate's;
   - `forget-rejected-delta` drops the `δ` of a candidate the verifier rejects;
   - `forget-discarded-delta` drops the `δ` of a discarded candidate, the review's retry-until-it-looks-good;
   - `reset-after-recovery` restarts the account after a detected fault;
   - from the review of draft.4: `forget-unkept-delta` drops the `δ` of a candidate that is checked but not kept;
   - from the same review: `reset-on-improvement` restarts the account when a better candidate is kept;
   - from the same review: `launder-on-check` relabels a kept probabilistic candidate as deterministic.

   The review's `no-guards` (no exhaustion guard and no commit guard) breaks I7's `δ ≤ A` in `MET`.
5. (draft.4) **The reserve includes certifying the fallback's result** (C-CERT). The mutant `reserve-without-certification` breaks I1 at admission. Checked against I8 alone, it shows the consequence: the fallback commits a bound below the minimum derivation. The review's `release-drops-cert` (a release that leaves certification out of the reserve) breaks I1, and I8.
6. (draft.4) **The verifier lineage's defect allowance is counted** (§1.3). The mutant `no-defect-allowance` breaks I7, and J.
7. (draft.4, after its review) **An uncertified fallback pays for its seed** (§1.1, rule 5). The mutant `fallback-ignores-seed-delta`, draft.4's first rule, breaks I7 and J.

### 2.1 Fault injection (draft.4, after its review)

The protocol model takes every established bound to hold. The **fault-injection** model (`Faults = TRUE` in TLA+, `FI = 1` in Python) drops that assumption. Each run gets one injected failure, chosen nondeterministically:
- **a probabilistic candidate's bound fails.** Its value is wrong (true error unbounded). A check may accept it, because it establishes only a probabilistic bound, or may reject it;
- **or the verifier lineage is defective** for the whole run (only when `δ_defect ≥ 1`). It may accept corrupt candidates, and its certification passes a wrong fallback result.

A *sound* lineage's certification of a wrong result gives an honest, unbounded bound, in both modes. The outcome reports `δ_commit` split into its selection part and its `δ_defect` part. Under faults, I1–I5 and I8 are not claimed, because they assume that no bound fails. For example, a failed seed makes the fallback overrun the reserve (open question 1). The model claims I1b, I6, I7 and J, no deadlock, and termination.

One failure per run is enough in this model `[reasoned]`. A committed bound is wrong only through the record or lineage it rests on. Only two things read whether a record is wrong: a check (reject or accept) and the fallback's cost (through its seed). Every other guard reads claims and `d` only. Take a run with several failures. Replace each failed record the committed bound does not rest on by a correct record with the same claim, if the run accepted it, or by a corrupt one, if the run rejected it. When the lineage is defective, it may accept or reject a corrupt record alike, so a failed record can be replaced by a corrupt one. Either way the run takes the same steps to the same commit, now with a single failure.

Results: J holds over every sweep and over TLC's ranges. Nine mutants each break J when J alone is checked, including the four selection mutants, `launder-on-check` and `fallback-ignores-seed-delta` (§4). The review's own fault-injection explorer found S1 and S2 the same way.

## 3. The abstraction, and what it leaves out

- **Resources.** One resource, counted in integer units. Budgets up to 9, engine costs from {1}, {1, 2} or {2, 3}, check cost 1 or 2.
- **Error.** Error levels 0..3, where 3 means no result yet and the requirement is level ≤ 1. Fallback computation cost `compute(e) = e + 1`. The fallback is exact from a correct seed. From a seed whose bound has failed (true error unbounded), its result is wrong: `FB(CORRUPT) = CORRUPT`.
- **Candidates.** An engine step can produce any claimed level, and may be **corrupt**, meaning its true error is unbounded.
- **Corrupt seeds.** A corrupt seed costs the fallback's computation `compute(E0) + 2`.
- **Verifier.** Sound unless stated otherwise. A sound certification of a wrong result reports an honest, unbounded bound.
- **Delta accounting (draft.4).** A candidate's bound is deterministic (`δ = 0`) or probabilistic (`δ = 1` unit); the allowance `A` is 0, 1 or 2 units. Integer units are a quantum of the real allowance: rounding each `δ(c)` up, and `A` down, to whole units is sound. Each record also carries the ghosts `gk` and `gv` (§2). The protocol model takes every established bound to hold. `D` bounds the probability that this assumption fails for some received candidate, and I1–I5 and I8 are conditional on it (open question 1). The fault-injection model drops the assumption for one failure per run (§2.1).
- **Certification (draft.4).** `cert` is 0 (the fallback's own bound already meets the minimum derivation) or 1. The deadline is hard. If the certification does not fit in the remaining budget, the fallback skips it and commits its a-priori bound, below the minimum derivation, as `UNMET`, with the seed's `δ` (§1.1, rule 5). In the protocol this never happens (I8). Under an injected failure it does: a failed seed slows the fallback (§2.1).
- **Verifier defects (draft.4).** One verifier lineage, which both checks candidates and certifies the fallback's result, with `δ_defect` of 0 or 1 unit.
- Default sweep: 720 parameter sets, each checked once without faults and once with fault injection. With `A = cert = δ_defect = 0` and no faults, the draft.4 model is exactly the draft.3 model, which both checkers confirm state for state (§4).

**Not modelled:**
- several resources at once;
- partial failures of engines (timeouts, which become cost);
- more than one failure in a run (§2.1 says why one is enough here);
- several verifier lineages, and a certifier distinct from the verifier;
- engines whose candidate depends on `best`. In the model a candidate never depends on `best`, so a deterministic re-planning engine that propagates a probabilistic seed's bound is not represented (§1, `δ(c)` and "rests on");
- randomized verifiers (`eca.verifier` VI-O4). The model's checks are deterministic, so a check's own `δ` (§1.1, rule 1) is not represented;
- `δ_fault` for transient faults, which `eca.req` adds separately;
- the energy and time of the coordinator itself.

## 4. Results

**Command:**

```bash
python3 architecture/spec/coordinator/explore.py              # default sweep and all mutants
python3 architecture/spec/coordinator/explore.py --extended   # extended sweep
```

Draft.3's measurement-log records are `M-formal-0041`, `M-formal-0042`, `M-formal-0044` and, for the two-request model, `M-formal-0073`. The draft.4 numbers below have no measurement-log records yet.

| Model | Result |
|---|---|
| Protocol, default sweep, 720 parameter sets (budgets 0–9, three engine-cost sets, check cost 1–2, `A` 0–2, `cert` 0–1, `δ_defect` 0–1) | 79,822 reachable states; I1–I8 hold in all; no deadlock; acyclic `[computed]`. Draft.4 as first written had 80,307. The difference comes from rule 5. An uncertified fallback (`cert = 0`) that ends in the same state as a `commit (met)`, except for `δ`, now carries the same `δ`, so the two states merge. Exactly 485 states are reached by both, with `δ > 0` `[computed]` |
| The same 720 sets under fault injection (§2.1) | 181,819 reachable states; I1b, I6, I7 and J hold; no deadlock; acyclic `[computed]` |
| Protocol, extended sweep (`--extended`): budgets 0–16, four engine-cost sets, error levels 2–5, thresholds 0–2, the same `A`, `cert`, `δ_defect`; 17,952 parameter sets | 17,409,867 reachable states (draft.4 as first written: 17,454,388). The cause is presumably the same merge as above, which was counted state by state on the default sweep only `[reasoned]`. All invariants hold, and all 18 mutants are caught. Under fault injection: 41,997,206 states, I1b, I6, I7 and J hold, and the nine J mutants are caught `[computed]` |
| The same two sweeps without faults, restricted to `A = cert = δ_defect = 0` | 3,682 and 587,812 states: exactly draft.3's counts (`M-formal-0041`, `M-formal-0044`), so the extension is conservative `[computed]` (`test_explore.py`) |
| Mutant `no-reserve` (admit without a reserve) | Caught: I1, trace `admit` |
| Mutant `unbudgeted-check` (checks may eat the reserve) | Caught: I1b, trace `admit → engine → check` |
| Mutant `release-unverified` (release reserve on an engine's claim) | Caught: I1, trace `admit → engine(claim 0) → release` |
| Mutant `commit-unverified` (commit an unverified candidate) | Caught: I4, trace `admit → engine(claim 0, corrupt) → commit` |
| Mutant `fallback-from-unverified` (seed the fallback with the latest candidate) | Caught: I2, trace `admit → engine(claim 0, corrupt) → fallback` |
| Mutant `unsound-verifier` (verifier accepts a corrupt candidate) | Caught: I1, trace `admit → engine(corrupt) → check:accept` |
| Mutant `per-attempt-delta` (each candidate's own `δ` is checked against `A`; MET reports only the committed candidate's own `δ`) | Caught: I7, trace `admit → engine(claim 0, prob) → check:accept → release → engine(claim 0, prob) → commit:met` (`A = 1`: two probabilistic candidates received, `δ = 1` reported) `[computed]` |
| Mutant `forget-rejected-delta` (a rejected candidate's `δ` is not counted) | Caught: I7, trace `admit → engine(claim 0, prob) → check:accept → release → engine(claim 0, prob, corrupt) → check:reject → commit:met` (`A = 2`) `[computed]` |
| Mutant `forget-discarded-delta` (a discarded candidate's `δ` is not counted) | Caught: I7, trace `admit → engine(claim 0, prob) → check:accept → release → engine(claim 0, prob) → discard → commit:met` (`A = 2`) `[computed]` |
| Mutant `reset-after-recovery` (the account restarts after a detected fault) | Caught: I7, trace `admit → engine(claim 0, prob) → check:accept → release → engine(claim 0, corrupt) → check:reject → commit:met` (`A = 1`) `[computed]` |
| Mutant `reserve-without-certification` (the reserve covers computing only) | Caught: I1, trace `admit` (`cert = 1`). With I1 not checked, I8: `admit → fallback`, which cannot certify within the budget `[computed]` |
| Mutant `no-defect-allowance` (`δ_defect` is not counted) | Caught: I7, trace `admit → fallback` (`cert = 1`, `δ_defect = 1`, `A = 0`: the mutant reports `δ = 0` and `MET`) `[computed]` |
| Mutant `forget-unkept-delta` (review; a candidate checked but not kept loses its `δ`) | Caught: I7, trace `admit → engine(claim 0, prob) → check:accept → release → engine(claim 0, prob) → check:accept → commit:met` (`A = 2`) `[computed]` |
| Mutant `reset-on-improvement` (review; the account restarts when a better candidate is kept) | Caught: I7, trace `admit → engine(claim 1, prob) → check:accept → release → engine(claim 0, prob) → check:accept → commit:met` (`A = 2`) `[computed]` |
| Mutant `launder-on-check` (review; a kept probabilistic candidate is relabelled deterministic) | Caught: I7, trace `admit → engine(claim 0, prob) → check:accept → commit:met` (`A = 1`). Draft.4 as first written missed it (§2) `[computed]` |
| Mutant `release-drops-cert` (review; a release leaves certification out of the reserve) | Caught: I1, trace `admit → release` (`cert = 1`); also I8: `admit → release → engine(claim 0) → fallback` `[computed]` |
| Mutant `no-guards` (review; no exhaustion guard and no commit guard) | Caught: I7, trace `admit → engine(claim 0, prob) → check:accept → commit:met` (`A = 0`: `MET` beyond the allowance) `[computed]` |
| Mutant `fallback-ignores-seed-delta` (draft.4's first fallback rule: an uncertified fallback reports `δ = 0`) | Caught: I7, trace `admit → engine(claim 0) → check:accept → fallback` (`A = 0`, `cert = 0`, `δ_defect = 1`: the review's S2 without the fault) `[computed]` |
| Nine mutants under fault injection, J checked alone: the four selection mutants above, `no-defect-allowance`, `forget-unkept-delta`, `reset-on-improvement`, `launder-on-check` and `fallback-ignores-seed-delta` | Each breaks J; every trace ends in `commit:met` or `fallback`. For example, `launder-on-check` gives `admit → engine(claim 0, prob, fails) → check:accept → commit:met`, a wrong `MET` reporting `δ = 0`; `fallback-ignores-seed-delta` gives `(defective lineage) admit → engine(claim 0, corrupt) → check:accept → fallback`, the review's S2 `[computed]` |

Every mutant is caught. The invariants therefore have teeth: a checker that reported "all hold" for a broken protocol would itself be defective, and this is the test that it is not (research log, Q3). The `unsound-verifier` mutant shows the protocol's guarantees are *conditional on verifier soundness*. That is the doc's "verification is evidence, not proof", made concrete, and since draft.4 the defect allowance puts a number on it (§1.3).

### 4.1 TLC re-check (draft.3, extended in draft.4)

Command: `python3 architecture/spec/tla/run_tlc.py /path/to/tla2tools.jar [--json OUT]`. Draft.3's records are `M-formal-0074` to `M-formal-0077`. For every passing run, the script also runs the Python explorer over the same ranges and fails unless the two distinct-state counts are equal. Mutant runs stop at the first violation, so their state counts are partial and are not compared. They run with one TLC worker, so their traces are reproducible.

| Model | TLC result |
|---|---|
| `CoordinatorProtocol` (draft.4): `B` 0–12, `E0` 2–4, `EREQ` 0–1, cost sets `{1}`, `{1,2}`, `{2,3}`, `CV` 1–2, `A` 0–2, `CERT` 0–1, `DDEF` 0–1 | 1,759,381 distinct states (draft.4 as first written: 1,767,337; presumably the merge counted in §4 on the default sweep). I1–I8 hold, there is no deadlock, and the temporal property `<>Terminated` holds under weak fairness. The Python explorer finds exactly 1,759,381 states (`explore.py --tlc 12,2,1,1`) `[computed]` |
| The same ranges with `Faults = TRUE` (§2.1) | 4,137,921 distinct states. TypeOK, I1b, I6, I7 and J hold, there is no deadlock, and `<>Terminated` holds. Python: 4,137,921 `[computed]` |
| State graphs at `MaxB = 7` (other ranges as above) | TLC's dumped state graph (`-dump dot`) and the Python explorer's are identical edge for edge. Without faults: 92,628 states and 282,522 transitions. With faults: 196,230 states and 612,866 transitions (`coordinator/compare_tlc_graph.py`, adapted from the review's script) `[computed]` |
| `CoordinatorProtocol` with `A = CERT = DDEF = 0` | 67,762 distinct states, the draft.3 count (`M-formal-0074`); Python: 67,762 `[computed]` |
| `TwoRequests` (draft.4): `C` 0–8, budgets 0–5, `CERT` 0–1 | 5,664 states. MI1–MI3 hold, and so does `<>Terminated`. Python: 5,664. With `CERT = 0`: 3,566 on both, the draft.3 count (`M-formal-0075`) `[computed]` |
| Eighteen coordinator mutants, the I8-only run, nine fault-injection mutants checked against J alone, and two two-request mutants | All violate an invariant, the same one as in the Python explorer. TLC's traces (one worker, global breadth-first search) are shown below `[computed]` |

| Mutant | TLC: invariant violated, trace |
|---|---|
| `no-reserve` | I1: `Admit` |
| `unbudgeted-check` | I1b: `Admit → EngineStep(claim 0) → Check` |
| `release-unverified` | I1: `Admit → EngineStep(claim 0) → Release` |
| `commit-unverified` | I4: `Admit → EngineStep(claim 0, corrupt) → CommitUnverified` |
| `fallback-from-unverified` | I2: `Admit → EngineStep(claim 0, corrupt) → Fallback` |
| `unsound-verifier` | I1: `Admit → EngineStep(claim 0, corrupt) → Check` |
| `per-attempt-delta` | I7: `Admit → EngineStep(claim 0, prob) → Check → EngineStep(claim 0, prob) → CommitMet` |
| `forget-rejected-delta` | I7: `Admit → EngineStep(claim 0, prob, corrupt) → Check → EngineStep(claim 0, prob) → Check → CommitMet` |
| `forget-discarded-delta` | I7: `Admit → EngineStep(claim 0, prob) → Discard → EngineStep(claim 0, prob) → Check → CommitMet` |
| `reset-after-recovery` | I7: `Admit → EngineStep(claim 0, prob) → Check → EngineStep(claim 0, corrupt) → Check → CommitMet` |
| `reserve-without-certification` | I1: `Admit`. Checked against I8 alone: `Admit → Fallback` |
| `no-defect-allowance` | I7: `Admit → Fallback` |
| `forget-unkept-delta` | I7: `Admit → EngineStep(claim 2, prob) → Check → EngineStep(claim 0, prob) → Check → CommitMet` |
| `reset-on-improvement` | I7: `Admit → EngineStep(claim 0, prob) → Discard → EngineStep(claim 0, prob) → Check → CommitMet` |
| `launder-on-check` | I7: `Admit → EngineStep(claim 0, prob) → Check → CommitMet` |
| `release-drops-cert` | I1: `Admit → Release` |
| `no-guards` | I7: `Admit → EngineStep(claim 0, prob) → Check → CommitMet` |
| `fallback-ignores-seed-delta` | I7: `Admit → EngineStep(claim 0) → Check → Fallback` |
| Under faults, J alone: `per-attempt-delta` | J: `Admit → EngineStep(claim 0, prob) → Discard → EngineStep(claim 0, prob, fails) → Check → CommitMet` |
| Under faults, J alone: `forget-rejected-delta` | J: `Admit → EngineStep(claim 0, prob, corrupt) → Check → EngineStep(claim 0, prob, fails) → Check → CommitMet` |
| Under faults, J alone: `forget-discarded-delta` | J: `Admit → EngineStep(claim 0, prob) → Discard → EngineStep(claim 0, prob, fails) → Check → CommitMet` |
| Under faults, J alone: `reset-after-recovery` | J: `Admit → EngineStep(claim 0, prob, corrupt) → Check → EngineStep(claim 0, prob, fails) → Check → CommitMet` |
| Under faults, J alone: `no-defect-allowance` | J: (defective lineage) `Admit → EngineStep(claim 0, corrupt) → Check → CommitMet` |
| Under faults, J alone: `forget-unkept-delta` | J: `Admit → EngineStep(claim 2, prob) → Check → EngineStep(claim 0, prob, fails) → Check → CommitMet` |
| Under faults, J alone: `reset-on-improvement` | J: `Admit → EngineStep(claim 0, prob) → Discard → EngineStep(claim 0, prob, fails) → Check → CommitMet` |
| Under faults, J alone: `launder-on-check` | J: `Admit → EngineStep(claim 0, prob, fails) → Check → CommitMet` |
| Under faults, J alone: `fallback-ignores-seed-delta` | J: (defective lineage) `Admit → EngineStep(claim 0, corrupt) → Check → Fallback`, the review's S2 |
| `overbook` (two requests) | `Inv` (MI1): `AdmitOverbooked → Fallback` |
| `borrow-reserve` (two requests) | `Inv` (MI1): `Admit → Admit → Step` |

Every TLC trace violates the same invariant as the Python explorer's. Draft.4 as first written said three of the `δ` traces were one step shorter than Python's; in fact all four were, as the review pointed out. Now six of them are one step shorter: every mutant whose trace needs a second candidate (`per-attempt-delta`, `forget-rejected-delta`, `forget-discarded-delta`, `reset-after-recovery`, `forget-unkept-delta`, `reset-on-improvement`). TLC searches every budget at once and finds a run that needs no **release**. The Python explorer stops at the smallest budget that shows the violation, where a release is needed to afford the second candidate. The traces of `launder-on-check`, `no-guards` and `fallback-ignores-seed-delta` have the same length in both. Under faults the two checkers may pick different shortest traces, but both break J. `run_tlc.py` names an engine step after the candidate it produced, read from the trace's `cand` variable.

The exact agreement matters. Each checker is evidence that the other's encoding of the protocol is faithful, which neither could show alone (research log, Q3).

## 5. Several requests, and extensions

**Several requests (checked).** [`coordinator/explore_multi.py`](coordinator/explore_multi.py) models two requests sharing a machine capacity `C`, interleaved arbitrarily. Under `admission.guarantee = reserved` it checks:
- the machine invariant `Σᵢ (Sᵢ + Rᵢ) ≤ C` (MI1): reserves are real capacity;
- per-request `Rᵢ ≥ F(bestᵢ)` (MI2) and `Sᵢ ≤ Bᵢ` (MI3);
- no deadlock and termination.

Result: 648 parameter sets (`C` 0–8, budgets 0–5, `cert` 0–1), 5,664 states, all hold `[computed]`. With `cert = 0` this is draft.3's 324 sets and 3,566 states (`M-formal-0073`). Two mutants are caught:
- `overbook`, admission with a promised but unbacked reserve, which is statistical admission the program did not ask for. Caught as MI1 when the fallback runs: `admit-overbooked → fallback`;
- `borrow-reserve`, a step spending capacity held as another request's reserve. Caught as MI1: `admit₀ → admit₁ → step₁`.

Statistical admission is therefore safe only for requests that chose it (`eca.req` `admission`). Its guarantee is a probability over how often fallbacks coincide, which this finite model does not quantify.

**What draft.4 changes in the two-request model, and what it does not.**
- **Certification (RC-19): extended.** `F(e) = e + 1 + cert` with `cert` 0–1, so MI1 checks that a reserve which includes certification is still real capacity. A separate certification mutant would add nothing at this level: the machine treats a reserve as opaque capacity, and the single-request model already checks what a reserve without certification does (I1, I8).
- **Delta accounting (RM-1, RC-18): not added.** Each request has its own requirement and therefore its own allowance `A`. There is no machine-wide pool of failure allowance, so the accounting has no cross-request interaction. The model's steps are verified deterministically (`δ = 0`), so `D` would stay 0 and I7 would hold vacuously.

**Still to do:**
- **Several resources:** I1 per dimension, with a vector reserve.
- **Supervisor escalation as the first client (audit G2).** Tier 1 → 243 → Tier 2 is this loop, with ROLLBACK and HALT as the reserve. A fault decision with a deadline is a request; Tier 2 is an engine step whose output is checked by the patch policy before commit.
- ~~Re-check with TLA+ and TLC~~: done in draft.3 (§4.1).

## 6. Open questions (draft.4)

1. **Release against a probabilistic bound.** I1 is checked against `best`'s established bound. If that bound is probabilistic and the reserve was released against it, the fallback's cost is covered only with probability at least `1 − D`, so the hard deadline (I1, I2) becomes probabilistic. A rule "release only against a deterministic bound" would keep deadlines hard at the cost of slower release. The same gap affects the **bound**, not only the deadline, as the review showed. A seed whose bound failed slows the fallback, so it can lose its certification to the deadline and commit its a-priori bound. Draft.4 charges that bound the seed's `δ` (§1.1, rule 5), so it stays paid for, and J holds (§2.1). The commit is `UNMET`, as it must be, because the bound is below the minimum derivation. Committing an unbounded bound instead would be simpler and equally sound, but would say less. Draft.4 states the gap and does not choose.
2. **Composing data-dependent deltas.** `δ_commit` depends on the run. It is valid for `eca.req`'s single comparison (§1.1), but adding it to other data-dependent deltas is sound only up to a factor 2 by the argument given. The outcome could also carry the procedure's cap `A` for composition. Since the review, the outcome reports the selection and `δ_defect` parts separately. Two outcomes that rest on the same lineage should count its `δ_defect` once. This needs agreeing with `eca.spec.uncertainty` R-SELECT and R-PROB.
3. **Fallbacks that do not depend on their seed.** Draft.4 as first written said that the modelled fallback does not depend on its seed. The model said otherwise (`FB(CORRUPT) = CORRUPT`), and the review showed the consequence. The protocol now charges every uncertified fallback for its seed (§1.1, rule 5). Some fallbacks use the seed only for speed: they recompute from the inputs and establish their bound independently of the seed, for example by an a-posteriori residual check that needs no separate certification. Such a fallback rests on nothing and could report `δ = 0`. The protocol does not yet distinguish it, and an engine descriptor would have to declare it. Seeding the fallback from the inputs instead of `best`, when the reserve allows, also avoids the charge. That is policy, and it is not modelled as a separate transition.
4. **Several verifier lineages.** The model has one lineage. With a separate certifier, or several verifiers, `δ_commit` adds each lineage's `δ_defect` once. The per-lineage accounting is a set of lineages used, not yet modelled.
5. **Preferring deterministic candidates.** The check keeps a candidate only if its bound is strictly better. On a tie, a deterministic candidate would give a smaller `δ_commit`. This is policy (§0), but `eca.spec.uncertainty` Rule 6.3's "SHOULD prefer whichever satisfies the requirement at the higher derivation" suggests the same preference for `δ`.
6. **The definition of `δ_defect`** (§1.3) is assigned to `eca.spec.uncertainty` draft.3 by the triage, and it was not in that draft's text when this draft was checked.
7. **Agreeing with R-SELECT's text** (§1.1). The rule's text in `eca.spec.uncertainty` 1.0.0-draft.3 was read in the working tree, unreleased. It confirms this draft's reading of deterministic bounds. Two points need agreeing with its author:
   - R-SELECT sums `δᵢ` over *candidates*, while this draft also counts a randomized check's `δ` (rule 1);
   - R-SELECT does not say when a bound derived from a probabilistic one is probabilistic. This draft says it is (§1, "rests on"), which is what charges an uncertified fallback for its seed (rule 5) and matches R-SELECT item 3's "a deterministic fallback".

   If the released text differs, this section needs re-reading.

## Changelog

| Version | Date | Change |
|---|---|---|
| 1.0.0-draft.1 | 2026-11-30 | First draft: phases, transitions, invariants I1–I6, single-request explorer and six mutants. |
| 1.0.0-draft.2 | 2026-11-30 | Extended sweep (587,812 states, `M-formal-0044`). Two-request model with machine invariant MI1 and mutants `overbook` and `borrow-reserve` (`M-formal-0073`). |
| 1.0.0-draft.3 | 2026-11-30 | Re-checked with TLA+/TLC once the owner allowed the download: invariants, deadlock freedom and termination (`M-formal-0074`–`0077`). State counts equal the Python explorer's. No protocol change. |
| 1.0.0-draft.4 | 2026-11-30 | Review triage rows **RM-1** and **RC-7(b)**: rule C-SELECT, delta accounting over every candidate received, including those rejected, discarded or examined before a detected fault, with exhaustion handled by the fallback, and invariant I7 (§1.1). Row **RC-19**: rule C-CERT, `F(x)` includes certifying the fallback's result, I1 amended to match, and invariant I8 (§1.2); proposal E8 needs the same amendment. Row **RC-18**: per-lineage `δ_defect` in the accounting (§1.3). Six new mutants: `per-attempt-delta`, `forget-rejected-delta`, `forget-discarded-delta`, `reset-after-recovery`, `reserve-without-certification` and `no-defect-allowance`. Both models and both explorers extended identically: TLC and Python agree to the state (1,767,337 and 5,664), and with the new dimensions at 0 they reproduce draft.3's counts. `run_tlc.py` now checks the agreement itself. Cites eca.spec.uncertainty 1.0.0-draft.3, R-SELECT. **Extended after the adversarial review of draft.4** (2026-11-30). Draft.4 was unreleased, so it keeps its version. Rows **RM-1**, **RC-7(b)** and **RC-18**: an uncertified fallback is now charged for its seed (C-SELECT rule 5). Draft.4 as first written reported `δ = 0` for it, although the model's fallback from a failed seed is wrong. The review's strategies S1 and S2 reached a wrong `MET` with `δ = 0`, and S2 bypassed F-D9 (27 `MET` states at `B = 12`, now `UNMET`). The commit outcome reports its selection and `δ_defect` parts. I7's ghost now reads ghost facts (`gk`, `gv`) that only the engine step and the check write. The review's mutant `launder-on-check`, which survived in both checkers, is now caught. The `[computed]` claim for I7 is narrowed to what I7 checks. New **fault-injection** model in both checkers, with one failure per run (a failed probabilistic bound or a defective lineage) and invariant **J**: every wrong committed bound is paid for by the reported `δ` (§2.1). A sound certification of a wrong result is now honest. Row **RC-19**: a certification cut by the deadline commits the a-priori bound with the seed's `δ` (`UNMET`), and open question 1 covers the bound as well as the deadline. `δ(c)` is defined for the bound as established, randomized checks are counted in `D`, and `A` is rounded down. Re-planning engines and randomized verifiers (VI-O4) are listed as not modelled. R-SELECT's text was read once it landed in the working tree, and its tag was corrected (open question 7). Open question 3 is rewritten, and §4.1's trace comparison is corrected. Six more mutants: `forget-unkept-delta`, `reset-on-improvement`, `launder-on-check`, `release-drops-cert` and `no-guards` (the review's), and `fallback-ignores-seed-delta`. Nine mutants break J alone under faults. New counts: TLC and Python 1,759,381 (was 1,767,337, §4) and, under faults, 4,137,921. Default sweep 79,822, and 181,819 under faults; extended sweep 17,409,867, and 41,997,206 under faults. Draft.3's counts are unchanged with the new dimensions at 0. New script `coordinator/compare_tlc_graph.py`, adapted from the review's: TLC's and Python's state graphs are identical edge for edge at `MaxB = 7`, with and without faults (§4.1). |
