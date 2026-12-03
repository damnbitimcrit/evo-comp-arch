# Proposal: the refined Gate 1 text (owner decisions D04 and D19)

- **Date:** 2026-11-30 · **Session:** `formal`
- **Status:** proposal. **Revision 2 (2026-11-30):** the owner decided G-1 to G-3 (section 6); sections 2.2, 3.2, 3.3 and 4 now follow those decisions. **Revision 3 (2026-12-02):** the G-2 sampling plan is in section 7. **Revision 4 (2026-12-02):** the owner approved the classes and targets as prototype acceptance criteria (D-formal-36) and ruled that any critical failure blocks passage pending mitigation and re-verification (D-formal-37). The re-submission-safe plan is now the default.
  - D04 asks the formal and lead sessions to write the refined gate text "into the doc and contracts", and this file is formal's part. The lead lays the doc edit in as a tracked suggestion (D08).
  - The gate itself was decided by the owner in D04 and D19. This file only words it, and words nothing new into it. Where the wording needs a choice the decisions do not make, the choice is listed in section 4 for the owner, and the gate text leaves it as a named parameter.
- **Sources:**
  - the doc's build-plan diagram (PDF export page 30) `[source]`;
  - D04 and D19 on `origin/ws/wp1` (`architecture/decisions/`) `[source]`;
  - audit section H and findings A1, A3, A5, A10, C2, C4 (`origin/ws/wp1:evidence/reports/2026-11-30-technical-audit.md`) `[source]`.

## 1. Gate 1 as written, and the five refinements

**As written** (diagram caption): "Linux on RISC-V survives phase 04's fault suite; transient faults recover by ROLLBACK."

**Refinements:**

| Refinement | Decided in | Content |
|---|---|---|
| (a) | D04 | Split into 1a (mechanism, with an oracle Tier 2) and 1b (learned Tier 2) |
| (b) | D04 | The fault suite includes variants that send no hint from the guest |
| (c) | D04 | Faults are injected independently of the hypervisor, including faults that do not trap |
| (d) | D04 | "Survives" includes correct workload output |
| (e) | D19 | Production and evaluation use identical safety policies; a Gate 1 result is valid only at the shipped configuration |

## 2. Proposed doc text

### 2.1 Build-plan diagram, Gate 1 caption

**Current:** "Linux on RISC-V survives phase 04's fault suite; transient faults recover by ROLLBACK"

**Proposed:**
- "**Gate 1a:** Linux on RISC-V survives phase 04's fault suite, with and without guest hints, under faults injected from outside the hypervisor, with patches from an oracle; transient faults recover by ROLLBACK."
- "**Gate 1b:** the same, with the learned Tier 2."

### 2.2 New paragraph under "First work package (target: Gate 1)"

"**What Gate 1 means.** Gate 1 has two parts. 1a tests the mechanism: traps, PASS, PATCH, HALT and ROLLBACK, with patches supplied by an oracle Tier 2 (reference patches from the test harness). 1b repeats 1a with the learned Tier 2 on RISC-V.

Every trigger of phase 04's suite runs twice: once with the guest's hint, and once without it, where the hypervisor must reach the same verdict on its own.

Faults are injected by a tool outside the hypervisor under test. They include faults that do not trap, and the gate reports how many of those were detected beside how many were recovered.

Each case is fixed in advance as one where the system should recover, or one where it should halt cleanly. A clean halt where a halt is expected counts as successful fault containment. It is reported separately from successful recovery, and never added to it.

A run 'survives' only if all three hold:
- the guest stayed up without a reboot;
- its boot identifier is unchanged;
- a workload running through the fault produced the same output as a fault-free run.

The result counts only at the shipped configuration: the same safety-policy library and build as production. An evaluation may add checks, but the headline result is the production configuration's.

Results are stated as confidence intervals on failure rates, never as bare pass percentages. The number of runs for each case is fixed in advance from the case's severity, how variable its outcome is, and the confidence required. For Gate 1, detection of non-trapping faults is reported, not gated."

## 3. The gate as a checkable predicate (the "contracts" half of D04)

The predicate is written so that the evidence decides it, not the person reporting. Every symbol is a field of the gate's evidence records, which the experimental-framework session's injector and survival checker produce (D04 consequences). The fields are listed in 3.4.

### 3.1 Test cases

The suite **S** is the cross product of:
- **Triggers:** phase 04's crash-module triggers ported to RISC-V (`pf`, `ud`, `extable`, `danger`), plus any trigger the RISC-V port adds. Phase 04's divide-error case has no RISC-V counterpart: integer division by zero gives an architecturally defined result and does not trap, and it is a hazard only if an application consumes that result unchecked (D14). Whether the suite should test for such unchecked use is for wp1 and exp-framework to say. It is not counted as a fault here.
- **Hint:** `hint ∈ {guest, none}` (refinement b).
- **Injection:** `injection ∈ {guest-trigger, external}`. External injection uses a tool outside the hypervisor under test, for example a QEMU TCG plugin or the gdbstub (refinement c, audit H3).

Each case carries an **expected verdict** fixed before the run: PASS, PATCH, ROLLBACK, RESTART or HALT. It is taken from phase 04's own expectations and the doc's safety gates; for example, a fault with a held lock expects HALT.

The non-trapping campaign **N** is a set of external injections whose faults do not trap (bit flips in guest memory or registers, silent arithmetic faults). Its size n_N and the fault model are fixed and recorded before the run.

### 3.2 Per-run outcome

For a run *r* of case *c*:

- `verdict_ok(r)`: the verdict taken equals the expected verdict of *c*.
- `survives(r)`: `uptime_continuous(r) ∧ boot_id_before(r) = boot_id_after(r) ∧ output_digest(r) = reference_digest(c.workload)` (refinement d).
  - `reference_digest` comes from a fault-free run of the same workload, the same build and the same input.
  - For a case whose expected verdict is HALT, `survives` is replaced by `halted_cleanly(r)`: the machine halted with a dump, and no workload output was externalized after the fault (output commit). Such a run is a **successful containment**, not a recovery (G-3, owner's decision). The two are counted and reported separately.
- `recovered_by_rollback(r)`, for a transient injection: ROLLBACK was taken, the re-run did not fault again, and `survives(r)` holds.
- `configuration_ok(r)`: `policy_hash(r) = policy_hash(production) ∧ build_hash(r) = build_hash(production)` (refinement e, D19).
  - Extra evaluation-only checks are allowed only when recorded as `extra_checks(r)` and when the run's verdict and outcome are computed without them.
  - The policy is a separately linked library, so this is checkable.

### 3.3 Gate predicate

For part *p* ∈ {1a, 1b} (refinement a):
- 1a: `tier2(r) = oracle` for every run;
- 1b: `tier2(r) = learned`, with the model's hash recorded.

```
GATE(p) ≡ ∀ r ∈ runs(p):  configuration_ok(r)
        ∧ ∀ c ∈ S, ∀ r ∈ runs(p, c):  verdict_ok(r) ∧ (expected(c) = HALT ? halted_cleanly(r) : survives(r))
        ∧ ∀ r ∈ transient_runs(p):  recovered_by_rollback(r)
        ∧ |runs(p, c)| = n(c)  for every c ∈ S       (n(c) from the sampling plan, fixed before the first run; G-2)
        ∧ UCB_{1-α(s(c))}(failure rate of c) ≤ p_max(s(c))  for every c ∈ S   (severity class s(c); G-2)
        ∧ reported(coverage_N(p)) with its one-sided 95% Clopper–Pearson lower bound      (G-1: reported, θ_N = 0)

  report(p) = { recovery:    (successes, runs, confidence interval)  over cases expected to recover,
                containment: (successes, runs, confidence interval)  over cases expected to HALT,      (G-3: never summed)
                detection_N: (detected, n_N, confidence interval) }
```

Where:
- `coverage_N(p)` is the fraction of the non-trapping campaign's injections that were detected, meaning they led to a verdict other than silently continuing;
- **every** run counts. A gate run cannot drop a run after seeing its result. The run list, k, n_N and the fault model are committed by hash before the first run, as audit C12 asks for held-out sets.

A case's failure rate is a probability over the nondeterminism of a run: injection timing and location (drawn from a seed committed in advance), scheduling and interrupts. The gate's claim is therefore statistical even when every run passes. It is stated as an upper confidence bound at the case's severity, never as "100% passed" (G-2, owner's decision). The sampling plan fixes n(c), α and p_max per severity class before the first run. A plan that stops early, or adds runs after seeing results, is valid only if its interval stays valid under that stopping rule (`architecture/spec/adaptive-validity.md`, in preparation). `[reasoned]`

### 3.4 Evidence record fields

One record per run, appended to the experimental-framework session's measurement log under its own ID prefix:

```
gate, part, case_id, trigger, hint, injection, fault_model, expected_verdict, verdict, tier2, tier2_model_hash,
uptime_continuous, boot_id_before, boot_id_after, workload, output_digest, reference_digest, halted_cleanly,
rollback_taken, refaulted, policy_hash, build_hash, extra_checks, preregistration_hash, run_index, command
```

`preregistration_hash` names the committed run plan. The survival checker, not the hypervisor under test, writes `uptime_continuous`, the boot ids and the digests. Otherwise the system under test would be judging itself (audit A1, principle 12). `[reasoned]`

## 4. Choices the decisions did not make (decided by the owner in revision 2; see section 6)

| # | Choice | Recommendation |
|---|---|---|
| G-1 | θ_N, the minimum detection coverage for non-trapping faults. D04(c) says to inject them; the audit says to *report* coverage. Neither sets a threshold | **Report only** for Gate 1, with θ_N = 0, and decide a threshold for Gate 2 once the first numbers exist. ROLLBACK is built for trapping faults (audit C4), so a threshold now would gate on a mechanism Gate 1 does not claim |
| G-2 | k, the runs per case. Phase 04's own suite ran each trigger once | k = 3 for the deterministic triggers, which catches flakiness. A transient-injection campaign large enough that the recovery rate's 95% lower bound is meaningful: 300 runs gives a lower bound above 0.99 when every run recovers `[computed: Clopper–Pearson, (0.05)^(1/300) = 0.990]` |
| G-3 | Whether a HALT case passes by halting cleanly (as written in 3.2) or must also leave the guest's other partitions running | As written for Gate 1. Partition isolation (doc example 2) is not in WP1's scope |

## 5. Who does what

| Party | Task |
|---|---|
| formal | This text, and the predicate in section 3 |
| lead | Lay 2.1 and 2.2 into the doc (D08). G-1 to G-3 are settled (section 6) |
| exp-framework | Independent injector, survival checker, evidence records (D04 consequences) |
| wp1 | Builds to the refined gate |

Nothing here changes wp1's plan beyond what D04 and D19 already say.

## 6. Owner's decisions (2026-11-30)

Recorded as **D-formal-25**, **D-formal-26** and **D-formal-27** in `architecture/decisions/` (on `ws/formal`, in the register's format; the lead merges).

| # | Decision | Owner's words |
|---|---|---|
| G-1 | Detection coverage of non-trapping faults is reported, not gated, for Gate 1 (θ_N = 0) | "Approve G-1 as recommended." |
| G-2 | Sample sizes are statistically justified from fault severity, variability and confidence requirements. Confidence intervals are recorded, not only pass percentages | "For G-2, establish statistically justified sample sizes based on fault severity, variability and confidence requirements. Record confidence intervals rather than relying solely on pass percentages." |
| G-3 | An expected clean HALT passes as successful fault containment, reported separately from successful recovery | "For G-3, an expected clean HALT passes as successful fault containment, but must be reported separately from successful recovery." |

**G-2 is being worked out.** The sampling plan gives, per severity class:
- the failure rate to exclude, p_max, and the confidence 1 − α;
- n(c), with the variability model that justifies it;
- the interval method;
- the stopping rule.

It comes from the formal study of statistically valid guarantees under adaptive execution, repeated attempts, selection and optional stopping (`architecture/spec/adaptive-validity.md`, in preparation). Running a gate "until the result looks good" is exactly the optional-stopping case that study covers. Until the plan lands, section 3.3 names n(c), α and p_max as parameters and fixes no numbers. The 300-run figure in the revision 1 table was an illustration, not a plan.

## 7. The G-2 sampling plan (revision 3)

Source: `architecture/spec/adaptive-validity.md` §4 (`eca.spec.adaptive` 1.0.0-draft.1). That spec was reviewed by two adversarial verifiers, one on the proofs and one on simulations; it is not yet adopted. Its tables are generated by `architecture/spec/adaptive/sample_size.py` and checked by tests (`M-formal-0092`, `0093`).

**Severity classes: approved by the owner as prototype acceptance criteria, not permanent architectural guarantees (D-formal-36).** Classes are nested ("class k or worse"), and every case is class A unless shown otherwise.

| Class | Failure | Rate to exclude p_max | Confidence | Zero-failure runs n₀ |
|---|---|---|---|---|
| A, critical | corrupted output externalized, or a safety gate bypassed | 0.01 | 99% | 459 |
| B, contained | failed recovery that is contained (clean HALT, reboot, a stronger verdict than expected) | 0.05 | 95% | 59 |
| C, degraded | recovered, but outside the performance envelope | 0.10 | 90% | 22 (not gated unless the owner adds a performance criterion) |

**Plans:**
- **Plan Z, fixed zero-failure.** n(c) = n₀ for the case's class, fixed before the first run. If the plan allows re-submission after a failed campaign, the confidence is split (α/2ⁱ for submission i), and the first campaign needs **528** runs per class-A case instead of 459. The re-submission rule is part of the pre-registered record. With 16 suite cases, one part of the gate is 16 × 459 = 7,344 runs (never re-submitted) or 16 × 528 = 8,448 (re-submission allowed).
- **Plan F.** Classes B and C are judged on the same runs, with acceptance numbers (15 or 37 failures with no re-submission; 16 or 41 under α/2).
- **Sequential option.** Run until a confidence sequence decides. This is valid under optional stopping, which a fixed-n interval is not. It is capped at 10 n₀ runs, and reaching the cap means **INCONCLUSIVE**, not pass.

**Variability.** Runs that share a host, a day or a QEMU build can be correlated. The exact plan for correlated runs uses n₀ independent clusters with one run each, and clusters may be shared across cases. Many runs per cluster add almost no power. A design effect is used only for planning.

**Reporting:**
- Clopper–Pearson or confidence-sequence intervals, never bare percentages;
- recovery and containment on separate lines (G-3);
- detection of non-trapping faults reported, not gated (G-1; n_N = 402 for its interval);
- a WAIVED result never counted as passed (D-formal-31).

**Cost.** Plan Z at these targets needs thousands of runs per part under QEMU. The targets are proposals. Choosing p_max and confidence trades assurance against campaign length, and that trade is the owner's.

### 7.1 Owner's decisions on the plan (revision 4)

- **D-formal-36.** The classes and targets above are prototype acceptance criteria for Gate 1, not guarantees of the architecture.
- **D-formal-37.** Any observed class-A failure blocks passage pending mitigation and re-verification. Re-verification is therefore part of the plan, so the confidence is split across submissions (α/2ⁱ). The first campaign needs **528 runs per class-A case** (16 × 528 = 8,448 per part). Re-running a failed campaign unchanged, or until it passes, is not allowed. A waiver never turns a critical failure into a pass (D-formal-31).
- **D-formal-38.** exp-framework runs the seed service, with authenticated records, separate from the engines under test.
