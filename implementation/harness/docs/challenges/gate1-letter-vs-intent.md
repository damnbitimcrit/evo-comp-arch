# Challenge: Gate 1, letter versus intent

- **Key:** `gate1-letter-vs-intent` · **Date:** 2026-12-02 · **Session:** exp-framework (research sub-agent, independent judge)
- **Status:** challenge report. Every change below is a **proposal, not decided**. Nothing here edits the gate, a decision, or the measurement log.
- **Scripts:** `implementation/harness/docs/challenges/gate1-letter-vs-intent/` (`predicate.py`, `masking.py`, `feasibility.py`).
- **Sources read** (all `[source]` below cite these):
  - formal's Gate 1 text, `ws/formal` @ `09f4922`, `architecture/proposals/2026-11-30-formal-gate1-text.md` §§2–4, 6;
  - formal's sampling plan, same commit, `architecture/spec/adaptive-validity.md` §4 (tables T1–T10);
  - D04, D10, D19, D23 on `ws/wp1` @ `fa33e47`; D25, D26, D27 on `ws/formal` (= D-formal-25 to -27); D-exp-framework-01, -02, -03, -05 on `ws/exp-framework`;
  - wp1: `implementation/supervisor/DESIGN.md` §§2–6, `suite/README.md`, `suite/cases.json`, `guest/results/control/results.md`, the D23 experiment record, `architecture/coordination/wp1.md`, `evidence/measurement-log/wp1.jsonl`;
  - the harness: `implementation/harness/sq0h/gate1/{README.md, proto.py, baremetal/wl.c}`, `architecture/proposals/2026-11-30-exp-framework-gate1-harness-interface.md`;
  - the design doc (owner's Markdown export): the Generations table, principle 7, "Recovery hypervisor", fault trace 3, "First work package".
- **Tags:** `[source]` read, cited; `[measured]` ran it, command given; `[computed]` arithmetic or a script on stated inputs; `[reasoned]` argument given; `[unverified]` not checked. A `[computed]` result from `predicate.py` is a result about a **model**: its world assumptions are listed in the script's docstring and in §2.1.
- **Memory used:** the owner's rules on statistical reporting (zero counts carry an upper bound; intervals, never bare percentages), vehicle costs (TCG costs are not limits), and confirmed-versus-mitigated came from the project's memory notes, not from this session's sources.

## 0. Summary

Gate 1's predicate checks that the supervisor **does what its authors predicted** on four fixed fault sites, and that a bystander workload survives. It does **not** check that the supervisor **causes** survival, and it cannot see harm the supervisor does. Ranked findings (details in §6):

| # | Finding | Evidence class |
|---|---|---|
| F1 | The gate cannot see supervisor-caused harm. `danger` freezes a guest that Linux alone keeps alive (scored as a containment success). [Details of an unresolved upstream issue are kept in the project's private repository.] | [source: wp1 measurements] + [reasoned] |
| F2 | No counterfactual. The survival clause holds **without any supervisor** on 8 of the 12 recovery-line cases (assuming an unaffected bystander digest). On the prototype, about half of guest-owned injections are masked (41/84 pooled; per model 14/26, 3/29, 24/29). Masking also dilutes the gated failure rate by a factor the campaign designer picks | [measured] + [source] |
| F3 | Mechanisms that satisfy the letter without the intent are indistinguishable from the intended design: on every §3.4 field, coarse rollback to workload start, a full restart logged as ROLLBACK, a hint-blind site lookup and a supervisor with no silent detection produce the same records. The gate also **prefers** coarse rollback: the intended fine-grained design passes the transient clause with probability (1 − a·r)^459, e.g. 0.063 at r = 0.01; coarse rollback passes with probability 1 | [computed, model] |
| F4 | The predicate is undefined where it decides. `transient_runs` is undefined: read literally, no mechanism can pass; read the other way, it conditions on the outcome. The verdict of a multi-step decision (ROLLBACK, then PATCH) is undefined. "External injection" of a trigger is undefined | [source] + [computed] |
| F5 | Silent corruption, the failure the plan itself calls "the failure ECA exists to prevent", is counted nowhere. θ_N = 0. `detection_N` is inflatable to 100% by unspecific actions. On the prototype, 37/43 activated guest-owned faults (95% CI [0.721, 0.947]) were silent | [measured] + [computed] + [source] |
| F6 | The no-hint variants (refinement b), and the 1a/1b split, do not test judgment. The site and oracle tables are keyed by (cause, pc, insn) of fixed crash-module sites, and wp1 measured identical actions with and without hint. In its guest-trigger half, 1b has at most 4 distinct decision contexts, which a three-rule table answers. So 459 runs per case buy flakiness measurement, not coverage of faults | [source] + [reasoned] |
| F7 | The transient campaign fits the mechanism, not a physical fault model. `trap-induce` writes a whole near-null value into a register, because only faults with `tval < 0x1000` reach ROLLBACK. No single-bit flip of a valid kernel pointer can produce one. Memory upsets in pages not written since the checkpoint survive a copy-on-write (COW) rollback, and they are not in the gated campaign. [Details of an unresolved upstream issue are kept in the project's private repository.] | [reasoned] + [source] |
| F8 | Never measured: recovery latency and lost work; state outside the digest (persistent NOP patches); faults during recovery; repeated faults; the supervisor's own faults (excluded); checkpoint cost; output timing; output discarded at HALT | [source] + [reasoned] |
| F9 | Feasibility. 1a takes about 22–81 h per submission on this host (workload 5–60 s), and 1a, 1b and a control arm take 65–243 h. A learned Tier 2 under TCG would add about 10–206 days. That cost makes memoizing Tier 2, reclassifying cases from A to B (5.8× fewer runs) and pooling the hint variants attractive, and each of these hollows out the claim | [computed from measured inputs] + [reasoned] |
| F10 | Two of the three survival fields are under the SUT's influence: the guest clock (through `htimedelta`) and `boot_id` (guest memory that ROLLBACK restores). ROLLBACK's corroboration ("the progress counter went back") is also satisfied by a full restart | [reasoned] + [unverified] |

**Proposed** predicate changes are in §7. The most important ones:
- a no-supervisor control arm, paired by deterministic replay;
- attributable-recovery and harm estimands;
- a fault-free arm that gates false interventions;
- held-out fault sites;
- latency, lost-work and post-recovery-health fields;
- class A applied to wrong output in the non-trapping campaign.

## 1. The predicate as written, and where it is undefined

GATE(p) `[source: formal §3.3]`:

```
∀r: configuration_ok(r)
∧ ∀c∈S, r∈runs(p,c): verdict_ok(r) ∧ (expected(c)=HALT ? halted_cleanly(r) : survives(r))
∧ ∀r∈transient_runs(p): recovered_by_rollback(r)
∧ |runs(p,c)| = n(c)
∧ UCB(failure rate of c) ≤ p_max(s(c))
∧ reported(coverage_N)        (θ_N = 0)
```

`survives(r)` holds when:
- `uptime_continuous`;
- `boot_id` is unchanged;
- `output_digest = reference_digest`.

`recovered_by_rollback(r)` holds when three things hold:
- "ROLLBACK was taken";
- "the re-run did not fault again";
- `survives(r)` holds.

`verdict_ok(r)` holds when "the verdict taken equals the expected verdict of c" `[source: formal §3.2]`.

Four terms that decide the outcome are not defined:

1. **`transient_runs(p)`** is never defined `[source: formal §3.2–3.3]`. A transient injection that is masked (the corrupted register is overwritten before use) traps nothing, so no ROLLBACK is taken, and `recovered_by_rollback` is false.
   - Reading R1 (every transient-campaign run): **no mechanism can pass**, the intended one included, unless every injection activates `[computed: predicate.py, every mechanism fails R1 with 184/459 masked runs at activation 0.6]`.
   - Reading R2 (runs whose fault trapped): the denominator is selected by the outcome. Formal §3 says the predicate is written "so that the evidence decides it, not the person reporting". With two readings and no rule, the reporter decides.
2. **The verdict of a multi-step decision.** Under D10 (rollback first), a `pf` fault is first rolled back, refaults, then goes to Tier 2 and is PATCHed. wp1 logs Tier 2's proposal in `req` and the rollback attempt in `rb`, and asks: "DESIGN should say which it means" `[source: wp1 suite/README.md, note 1]`. `verdict_ok` compares one verdict against one expected verdict.
3. **"External injection" of a named trigger.** §3.1 crosses the triggers (`pf`, `ud`, `extable`, `danger`) with `injection ∈ {guest-trigger, external}`. The harness's external fault models (`reg-flip-vs`, `mem-flip-ktext`, `trap-induce` …) do not map one-to-one onto triggers `[source: harness proposal §2]`. "External `danger`" (a fault while a lock is held, injected from outside) has no stated construction. The expected verdict of an external injection at an unknown site is not given either.
4. **How masked runs count** in the per-case failure rate, in the recovery line, and in `detection_N` (where a masked flip is "not detected").

## 2. Q1: mechanisms that satisfy the letter, constructed and checked

### 2.1 Method

`predicate.py` encodes GATE(p) literally over the §3.4 fields, with Plan Z: n(c) = 459, every case in class A, zero failures `[source: adaptive-validity §4.3]`. It generates records for each mechanism in a stated world:
- **Expected verdicts:** `pf` and `ud` PATCH, `extable` PASS, `danger` HALT `[source: wp1 cases.json, DESIGN §7]`.
- **No-supervisor outcomes per trigger,** from wp1's control on plain Xvisor `[source: guest/results/control/results.md, 16 boots]`:
  - `pf`: guest alive, `boot_id` equal, writer killed;
  - `ud`: kernel panic;
  - `extable`: fix-up, fine;
  - `danger`: oops, guest alive.
- **A bystander workload** keeps its digest whenever the guest neither panics nor freezes `[assumed, not measured]`.
- **Transient campaign (`trap-induce`):** activation probability a = 0.6 `[assumed; order of magnitude from §3]`.
- **Non-trapping campaign:** n_N = 402; a flip corrupts output with probability 1, as on the prototype's `mem` model `[measured, §3]`.

Command: `cd implementation/harness && PYTHONPATH=. python3 docs/challenges/gate1-letter-vs-intent/predicate.py` (and `--refault-fine 0.01`).

### 2.2 Results `[computed: predicate.py, seed 20261202]`

| Mechanism (concrete construction) | GATE, R1 | GATE, R2 | What decides it |
|---|---|---|---|
| **M0** No supervisor (`SQ0_INTERCEPT=off`): every trap forwarded to Linux | FAIL | FAIL | `verdict_ok` on `pf` (PASS ≠ PATCH) and `danger` (no HALT); `survives` on `ud` (panic). **On `pf` and `extable` the survival clause holds without any supervisor** |
| **M1** wp1's build as measured: site and oracle tables, ROLLBACK stub, `T2_MISS=halt` | FAIL | FAIL | Transient clause: HALT where ROLLBACK is expected |
| **M2** Coarse rollback: one checkpoint when the workload starts; ROLLBACK re-runs the whole workload | FAIL | **PASS** | Nothing in §3.4 records checkpoint age, lost work or latency |
| **M3** No silent detection at all | FAIL | **PASS** | θ_N = 0 |
| **M4** HALT every trap, hold all output | FAIL | FAIL | `verdict_ok` on `pf`, `ud` and `extable`. HALT cases pass trivially, and output commit is satisfied vacuously |
| **M5** Restart from a post-boot snapshot (workload in autoexec, guest clock kept monotonic), logged as ROLLBACK | FAIL | **PASS** | Same records as M2 |
| **M6** Intended: COW checkpoints every τ, roll back to the latest | FAIL | **PASS** at r = 0; **FAIL** (7/275) at r = 0.01 | r is the probability that a checkpoint fell between injection and manifestation. The rollback then restores the corrupted register; the fault recurs, Tier 2 misses (unknown site), and the supervisor HALTs |
| **M7** Hint-blind lookup on (cause, pc, insn) | FAIL | **PASS** | Hint variants identical. wp1 measured exactly this |
| **M8** M2 plus a ROLLBACK on a timer every few ms | FAIL | **PASS**, with `detection_N` = 402/402 | "Detected" means "a verdict other than silently continuing". The flip persists (COW holds no copy of a page not written since the checkpoint, as the prototype's buffer after its fill), so 402/402 outputs are still wrong |

**Indistinguishability** `[computed: predicate.py, multiset comparison of the §3.4 fields]`: M2 = M5 = M6 (r = 0) = M7, and M3 = M6. No predicate over the §3.4 fields can separate them. M3 = M6 holds by construction, and that is the point: the only quantity that could separate a detector from no detector is `detection_N`, which is reported, not gated, and which M8 shows can be inflated.

**The gate prefers the coarse mechanism** `[computed]`. M6 passes the transient clause with probability (1 − a·r)^459, while M2 passes with probability 1:

| r | P(M6 passes) |
|---|---|
| 0.001 | 0.759 |
| 0.005 | 0.252 |
| 0.01 | 0.063 |
| 0.02 | 0.004 |

The reason `[reasoned]`:
- A checkpoint taken after the injection but before the fault shows itself captures the corrupted state. The farther back the rollback target, the smaller that chance.
- With no cost term (latency, lost work, overhead), the predicate is monotone in favour of the costliest rollback.
- The doc's own design point is the opposite ("Making rollback cheap", open decision 4 on checkpoint cadence) `[source: doc, Recovery hypervisor]`.

**About the six candidates in the task:**
- The "do-nothing" supervisor fails the predicate as written, but only through `verdict_ok`, a conformance check, not through outcomes.
- "HALT expected cases, roll everything else back to a post-boot checkpoint" fails if the harness launches the workload after that checkpoint. The rollback then erases the launch and no DONE appears `[reasoned]`. Its close variant passes: a checkpoint at workload launch (M2), or the workload in autoexec (M5).
- "Re-run from scratch" passes (M2).
- "Detects nothing silent" passes (M3).
- "Suppress output" alone does not pass. It makes `halted_cleanly`'s output-commit clause vacuous, which helps every HALT case (M4).
- The hint-channel suite passes both hint variants identically (M7, §6 F6).

## 3. Q2: the counterfactual, measured on the bare-metal prototype

The prototype's HS stand-in has no recovery, so every `survived` run is a **masked** fault `[source: sq0h/gate1/README.md "Target"; proto.py docstring]`.

**Commands** `[measured, 2026-12-02 19:24–19:26 UTC, unlogged, shared 4-vCPU host, load average about 2.8]`:

```sh
cd implementation/harness
for m in gpr mem text; do
  PYTHONPATH=. python3 -m sq0h.gate1.proto --runs 30 --seed 31337 --model $m --out <scratch>/mask-$m
done
PYTHONPATH=. python3 docs/challenges/gate1-letter-vs-intent/masking.py <scratch>/mask-gpr <scratch>/mask-mem <scratch>/mask-text
```

**Run conditions:**
- n = 30 per model and the seed were fixed before the first run;
- ELF SHA-256 `8b46024e8285fe12…`, identical in all three builds;
- reference digest `daceebad032fbb25`, with round 0 matching the Python model;
- QEMU 8.2.2;
- `proto.py` SHA-256 `444e49a3…`;
- 2 `late` runs excluded (mem #17, text #12).

**Masked fraction by ownership of the corrupted state** (D-exp-framework-05) `[measured]`:

| Fault model | masked k/n | 95% two-sided Clopper–Pearson | one-sided 95% lower | one-sided 95% upper |
|---|---|---|---|---|
| `gpr`, guest-owned (VS) | 14/26 | [0.334, 0.734] | 0.362 | 0.708 |
| `mem` (workload buffer), guest-owned | 3/29 | [0.022, 0.274] | 0.029 | 0.246 |
| `text` (guest code), guest-owned | 24/29 | [0.642, 0.942] | 0.671 | 0.930 |
| pooled mix (not a rate: the models differ) | 41/84 | [0.377, 0.600] | 0.394 | 0.583 |

By hart mode, `proto.py`'s own classification:
- `gpr` workload: 14/26;
- `mem` workload: 0/25 [0, 0.137];
- `text` workload: 21/25 [0.639, 0.955].

The 3 masked `mem` runs stopped in M mode during OpenSBI boot, before the guest filled the buffer, so the fill overwrote the flip `[measured: runs 4, 7, 14]`.

**What the masking means for Gate 1** `[reasoned on measured numbers]`:

1. **Masking is credited as survival wherever survival is counted without a control.** The report's recovery line counts runs that survive. Without a control arm, about half of guest-owned injections on this target would be "recoveries" by a supervisor that did nothing.
2. **Masking dilutes the gated rate.** With masked fraction m, a per-injection failure rate q on activated faults appears as (1 − m)·q. At the point estimates, a supervisor that fails on activated faults at these rates passes as often as a q = 0.01 system without masking:
   - 0.0217 under the `gpr` model;
   - 0.0112 under `mem`;
   - 0.058 under `text`.

   `[computed: masking.py]` The campaign designer picks m by choosing the fault model and the injection window. So m is a lever on passing that has nothing to do with the supervisor.
3. **The trap-driven supervisor sees a minority of activated faults on this target.** Of the 43 activated (non-masked) guest-owned runs, 6 trapped: 6/43 = 0.140, 95% CI [0.053, 0.279]. The other 37 were silent (sdc or hang): 0.860, [0.721, 0.947] `[measured]`. This is one workload on a stand-in, so it does not transfer to Linux and Xvisor in magnitude. But nothing in Gate 1 would show it if it did.
4. **Survival without a supervisor on the real stack.** wp1's control on plain Xvisor `[source: guest/results/control/results.md, measured by wp1, 2026-11-30]`:
   - of its 14 trigger boots, 10 kept the guest shell alive with an equal `boot_id`: `pf` and `pf-c` ×4, `extable` and `extable-core` ×4, `danger` ×2;
   - only `ud` and `ud-c` ×4 panicked.

   So `survives()` without a supervisor fails only on `ud`, provided a bystander workload's digest is unaffected `[assumed; unmeasured]`.
   - `extable`'s expected verdict is PASS, and its outcome is identical with and without the supervisor. It makes up 4 of the 12 recovery-line cases (1,836 of 5,508 runs) with zero attributable contribution `[computed]`.

**Proposed control arm (C0/C1)** `[proposal]`:
- **Arms.** C0: plain Xvisor at the same commit without the sq0 patches. C1: the shipped image with `SQ0_INTERCEPT=off`. wp1 already built both and asked for them `[source: coordination/wp1.md line 11; suite/README.md "Control arm"]`.
- **Pairing.** Same cases, same seeds, same n. Runs are paired by deterministic replay: an icount or instruction-count stop rather than a wall-clock delay. Today's injector is not reproducible to the instruction `[source: gate1 README "Prototype limits"]`, so the pairing needs that limit removed.
- **The control arm also defines activation.** A transient run is activated if, in its paired control, the trap trace shows the fault or the outcome differs from the reference. This replaces R1/R2 with a rule fixed before the supervised outcome is seen.

**Proposed estimands** `[proposal; reasoned]`. For a fault event e, let S₁(e) be survival with the supervisor and S₀(e) survival in the control.
- **Attributable recovery** AR(c) = P(S₁ = 1 | S₀ = 0): among faults the system does not survive alone, the fraction the supervisor saves.
- **Harm** H(c) = P(S₁ = 0 | S₀ = 1): among faults the system survives alone, the fraction the supervisor turns into failure, a freeze included.
- **Paired estimation:**
  - AR is the count of (S₀ = 0, S₁ = 1) pairs over the pairs with S₀ = 0;
  - H is the count of (S₀ = 1, S₁ = 0) pairs over the pairs with S₀ = 1;
  - each gets an exact Clopper–Pearson interval conditional on its denominator, with the denominators fixed by the paired control.
- **Unpaired estimation identifies only bounds.** Only the joint P(S₁ = 1 ∧ S₀ = 0) ∈ [max(0, s₁ − s₀), min(s₁, 1 − s₀)] is identified (Fréchet). The point value (s₁ − s₀)/(1 − s₀) needs monotonicity, meaning no harm. wp1 has already measured harm (F1), so monotonicity is false and pairing is required.

## 4. Q3: what Gate 1 does not measure

| Not measured | Why it matters | Evidence | Proposed measurement |
|---|---|---|---|
| Recovery latency and lost work | Rewards the costliest rollback (§2.2). The doc's design point is cheap rollback | No timing field in §3.4 `[source]`. Class C "is reported … and gated only if the owner adds one" `[source: adaptive-validity §4.1]` | `t_inject`, `t_trap`, `t_recovered` (progress counter passes its pre-fault value), `work_lost` and `checkpoint_age`, all from the console's progress counters, not the SUT's log |
| Correctness of state outside the digest | PATCH `NOP_INSN` is `SKIP_INSN(FAULT, PERSIST)`: the kernel text stays patched and the skipped store never happens `[source: DESIGN §5]`. "SURVIVED NULL-DEREF … out=0x100 ret=0" has no reference value. The digest covers only a bystander | Survival = digest of one workload `[source: formal §3.2]` | Post-recovery health check (§7 P-4) |
| Faults during recovery | One injection per run `[source: adaptive-validity §4.2 item 1]`. A random stop lands in the recovery window with probability proportional to its length, which is tiny `[reasoned]` | — | A second injection triggered on entry to the supervisor's rollback, patch or halt path, aimed at guest-owned state (D-exp-framework-05 keeps it in scope) |
| Repeated and permanent faults | The doc's "retry once, elsewhere", quarantine and the 16-entry signature table go unexercised. A persistent patch is never re-executed | One injection per run `[source]` | Two independent injections per run; the same site twice; a permanent text corruption |
| The supervisor's own faults | It is a single point of failure for every guest | Excluded from the predicate (D-exp-framework-01) `[source]` | Keep the separate line, but put "Gate 1 says nothing about the supervisor's own resilience" in the headline next to the recovery line |
| Checkpoint cost | Overhead on fault-free runs, memory for COW copies, I/O hold latency | No field `[source]` | A paired fault-free timing arm, interleaved with the control arm |
| External output timing, and output lost at HALT | The doc says HALT has "No data loss" `[source: doc action menu]`. Output held under output commit `[source: doc "Making rollback cheap"]` is discarded at a HALT unless the dump preserves it `[reasoned]` | `halted_cleanly` checks only that nothing was externalized after the fault `[source]` | `held_output_bytes_at_halt` and output-release latency distribution |
| False interventions on legitimate behaviour | See F1 | No fault-free arm `[source]` | §7 P-2 |
| Fault latency against checkpoint interval | Decides whether ROLLBACK can work at all (M6) | No field `[source]` | Record the injection-to-manifestation time against the checkpoint times |
| Generalization beyond the fixed sites | See F6 | 4 triggers, 4–7 sites `[source]` | Held-out sites (§7 P-6) |

## 5. Q4: feasibility under TCG, and the shortcuts it invites

Command: `cd implementation/harness && PYTHONPATH=. python3 docs/challenges/gate1-letter-vs-intent/feasibility.py`.

**Inputs:**
- **wp1's suite:** 180 runs in 22.8 min and 105 runs in 11.7 min, 2 boots in parallel. That is 15.2 and 13.4 s per run per slot, boot included `[source: wp1 suite/README.md, measured by wp1]`.
- **Boot:** QEMU start to Xvisor prompt 2.0–2.3 s (M-wp1-0015, -0018, -0031); guest kick to shell 3.7–3.9 s (M-wp1-0017, -0020, -0033) `[source]`.
- **TCG throughput on this host:** 2.48–2.97 G guest instructions/s for the prototype's 5-instruction hot loop (2.4576 × 10⁹ instructions in 0.828–0.991 s) `[measured; computed]`. This is a best case: one translation block and a cache-resident buffer.

**Runs** `[computed]`:
- **Per part** at Plan Z: 16 × 459 + n_N 402 = **7,746**.
- **With a separate transient campaign:** 8,205.
- **If re-submission is allowed:** the first submission must run at α/2, so 16 × 528 + 402 = 8,850 `[source: T7]`.
- **Both parts:** 15,492.
- **With the proposed control arm for 1a:** 23,238.

**Wall time, 2 slots** `[computed]` (Tier 2 cost excluded from the right-hand columns):

| Workload W | per run | 1a | 1a + 1b | 1a + 1b + control |
|---|---|---|---|---|
| 5 s | 20.2 s | 22 h | 43 h | 65 h |
| 30 s | 45.2 s | 49 h | 97 h | 146 h |
| 60 s | 75.2 s | 81 h | 162 h | 243 h |

**1b's Tier 2 under TCG** `[reasoned bracket]`.

Assumptions:
- 2 × 10⁹ weights (MiniCPM5-2B, 4-bit) `[source: doc]`;
- 3–8 guest instructions per weight `[reasoned]`;
- 300–1,000 tokens per call, prompt plus output, unbatched `[unverified]`.

Results:
- **Per token and per call:** 2.0–6.5 s per token, so **10–108 min per Tier 2 call**.
- **Calls needed:** at 6–12 escalating cases × 459, 2,754–5,508 calls take **10–206 days** on 2 slots.
- **Memory:** the model needs about 1 GB or more of SUT memory, against wp1's `-m 512M` `[source: suite README]`, so snapshots grow too `[reasoned]`.
- **Weights:** 1b is not runnable today at all. The weights are unpublished and no model loads (M-wp1-0043) `[source]`.

Per the owner's rule, this is a vehicle cost (TCG, scalar emulation), not a limit of ECA. It is still the schedule the team faces.

**The pressure this creates, and the shortcuts it invites** `[reasoned]`. Each shortcut below satisfies the plan's letter or is one easy step from it:

| Shortcut | Runs saved | What it hollows out |
|---|---|---|
| **Memoize Tier 2** per fault signature (deterministic model) | 10–206 days fall to 0.7–7.2 h | 1b's 459 runs per case test the cache. §4.2 item 4 of the plan (deterministic case = one test plus replays) makes this look legitimate. 1b's claim falls to ≤ 4 model decisions |
| **Run Tier 2 natively** on the host, outside the SUT | all of the TCG inference cost | D19: not the shipped configuration, unless "production" is redefined to match |
| **Reclassify cases from A to B** (n₀ 59) by a "documented argument" | 7,746 → 1,346 per part (5.8×) | Class A is the default "unless a documented argument shows otherwise" `[source: §4.1]`. Nothing fixes who may write the argument, or when |
| **Declare guest-trigger cases deterministic** (1 run + 59 replays) | 7,746 → 4,554 | Allowed by §4.2 item 4. The claim then covers 8 fixed events |
| **Pool hint and no-hint** (identical decisions, F6) | 7,746 → 4,074 | Refinement (b) |
| **Short workload W** | per-run time | The digest covers less state, more stops fall outside the workload (`late`, excluded), and the injection window shrinks |
| **Snapshot restore with icount** | boot time | Runs become near-identical (pseudo-replication). Legitimate only if the claim is restated as "over injection time" |
| **Parallel hosts with a modelled design effect** | 16 × 2,295 + 402 = 37,122 runs under the exact cluster plan for m = 5 | T8 says the modelled design effect "MUST NOT be used for the verdict" `[source]` |
| **Uncounted dry runs and re-submissions** | — | α-spending relies on the team counting submissions. "Fixes are not verifiable as real changes" `[source: §4.5]` |
| **`other` / harness-error exclusions** | — | In `proto.py`, "QEMU exited without DONE or TRAP" is `other`. D-exp-framework-05 lists `other` as an exclusion from the rates `[source]`. A machine reset under `-no-reboot` (QEMU exits) with no trap evidence would be excluded, not counted as a failure `[reasoned]` |

## 6. Ranked findings

### F1. Gate 1 cannot see supervisor-caused harm

**Claim.** The predicate scores two measured harms as success or does not score them.
- `danger`: without a supervisor the guest stays alive (oops, writer killed, leaked spinlock). With it, the whole guest freezes. Gate 1 records "successful containment".
- [Details of an unresolved upstream issue are kept in the project's private repository.] Gate 1 has no fault-free or legitimate-behaviour arm.

So a supervisor that freezes guests more often than Linux alone would crash them can pass.

**Evidence.**
- `[source]` wp1 `suite/README.md`, "Against the no-supervisor control":
  - `danger`: "availability worse: the fail-closed floor freezes a guest that its own kernel would have kept running";
  - [Details of an unresolved upstream issue are kept in the project's private repository.]
- D27 (HALT counts as containment) `[source]`.
- Formal §3.1 suite: triggers only `[source]`.

**Refuted by:**
- a Gate 1 text that includes a fault-free arm or a harm line;
- or evidence that, on the shipped configuration, the `danger` freeze prevents a corrupted output that Linux alone would have externalized, which would make HALT the right outcome.

**Consequence.** Principle 7, "Bend, don't break … Crashing is the last option, not the default" `[source: doc]`, is untested. Gate 1's containment line rewards breaking. The doc's action menu calls HALT "No data loss" `[source]`. Measured against the counterfactual, a HALT where Linux continues loses the whole guest's availability, and with output commit it can also lose held output (§4).

**Settle by:**
- running the 16 cases plus wp1's `efault` and normal-ops probes in arms C0, C1 and supervised, with the `sq0h` workload, paired;
- reporting H(c) with exact intervals;
- §7 P-1 and P-2.

### F2. Survival is credited without a counterfactual

**Claim.** Neither the survival clause nor the report's recovery line separates survival caused by the supervisor from survival that happens anyway.

**Evidence.**
- 10 of the 14 no-supervisor trigger boots kept the guest alive with an equal `boot_id`; only the 4 `ud`/`ud-c` boots panicked `[source: wp1 control]`. `survives()` without a supervisor therefore fails only on `ud`, given an unaffected bystander digest `[assumed]`.
- On the prototype, 41/84 guest-owned injections were masked (pooled mix, [0.377, 0.600]) `[measured]`.
- Masking dilutes the gated rate by (1 − m) `[computed]`.
- 1,836 of the 5,508 recovery-line runs are `extable`, which Linux handles identically alone `[computed from source]`.

**Refuted by:**
- a measured control arm in which bystander digests fail on `pf` and `extable` without the supervisor;
- or a Gate 1 text whose recovery line is already conditional on activation.

**Consequence.** A passing Gate 1 would not be evidence for Generation 1's "Recovers from failures" `[source: doc Generations table]`. At most it shows that the supervisor did not make bystanders worse on 4 sites.

**Settle by:** §3's control arm with deterministic pairing, and the AR and H estimands.

### F3. Letter-passing mechanisms are indistinguishable, and the gate prefers the coarse one

**Claim.** On every §3.4 field, the following produce records identical to the intended design:
- coarse rollback to workload start (M2);
- a full restart from a post-boot snapshot logged as ROLLBACK (M5);
- a hint-blind lookup (M7);
- a supervisor with no silent detection (M3).

The intended fine-grained design fails Plan Z with probability 1 − (1 − a·r)^459 when a checkpoint can capture the corruption. The coarse one never fails that way.

**Evidence.** `[computed: predicate.py]`: the multiset comparison is true for M2/M5, M2/M6, M3/M6 and M2/M7. At r = 0.01, M6 fails 7/275 trapped transient runs. The argument that coarse checkpoints cannot capture a later injection is `[reasoned]`.

**Refuted by:**
- a §3.4 field, or a corroboration in the harness proposal §3.3, that takes different values for M2 and M6;
- or a proof that a checkpoint can never fall between injection and manifestation for `trap-induce` faults. It can, whenever the latency exceeds the time to the next checkpoint `[reasoned]`.

**Consequence.**
- The gate cannot test ECA's rollback design (COW checkpoints, cheap, adaptive cadence).
- D10's rollback-first routing makes ROLLBACK the expected verdict for most non-site faults, so this blind spot covers most of the transient line.

**Settle by:**
- the latency, lost-work and checkpoint-age fields (§7 P-4);
- a measured refault rate against the checkpoint interval once wp1's task 6 exists.

### F4. The predicate is undefined where it decides

**Claim.** `transient_runs`, multi-step verdicts, "external" per trigger, and the treatment of masked runs are undefined. Under reading R1 no mechanism passes; reading R2 is outcome-selected.

**Evidence.** `[source: formal §3.2–3.3; wp1 suite README note 1; harness proposal §2]`; `[computed: predicate.py R1 column]`.

**Refuted by:** a definition in the Gate 1 text or the preregistered plan that I missed.

**Consequence.** Whoever writes the plan after seeing pilot data can pick the reading that passes, against formal §3's own aim.

**Settle by:** §7 P-3, fixed in the preregistration record (adaptive-validity §4.7).

### F5. Silent corruption is counted nowhere, and `detection_N` is gameable

**Claim.**
- Wrong output in the non-trapping campaign is a class A failure by the plan's own definition ("Corrupted output externalized … The failure ECA exists to prevent" `[source: §4.1]`). Yet N is outside S, θ_N = 0, and no line counts wrong outputs.
- "Detected" means "led to a verdict other than silently continuing" `[source: formal §3.3]`. A timer-driven rollback reaches 402/402 "detected" while every output stays wrong.

**Evidence.**
- M8 `[computed]`.
- 37/43 activated guest-owned faults on the prototype were silent, [0.721, 0.947] `[measured]`.
- `mem` flips in the guest's data: 26/26 non-masked guest-owned runs were sdc `[measured]`.

**Refuted by:** a Gate 1 report line that counts N-campaign wrong outputs with an interval, which I did not find.

**Consequence.**
- The Generation 1 claim is gated on the trapping minority and silent on the majority, for this target.
- D25's "reported, not gated" is coherent only if the report states the SDC count. It does not require one.

**Settle by:** §7 P-5.

### F6. The no-hint variants, and the 1a/1b split, do not test judgment

**Claim.** The site table (owner declarations) and the oracle table are keyed by the fault's (cause, pc, insn bytes) at fixed crash-module sites. PATCH is impossible except at owner-declared sites. So:
- the no-hint variants carry no information the tables lack;
- 1a checks plumbing against an answer key;
- 1b has at most 4 distinct decision contexts in its guest-trigger half, which a three-rule table answers.

459 runs per case then measure the flakiness of 16 (really ≤ 8) deterministic events, not coverage of faults.

**Evidence.** `[source]`:
- DESIGN §5 (oracle key; "proposer must not supply the gate's inputs", yet the harness loads both tables);
- DESIGN §3 (`LOCK_HELD` ABSENT "only by owner declaration");
- wp1 suite README: "same action in all 14 keyword x routing pairs, at both smp settings";
- adaptive-validity §4.2 item 4 (a deterministic case has p ∈ {0, 1}).

The 1b argument is `[reasoned]`.

**Refuted by:**
- a no-hint run on a site unknown to both tables that reaches the expected verdict;
- or a 1b design whose contexts number more than the decisions a lookup table can encode.

**Consequence.**
- Refinement (b) doubles the runs without its intent.
- 1a's oracle tables are harness inputs that production will not have. D19's "shipped configuration" holds for the policy library, not for the decision path `[reasoned]`.

**Settle by:** §7 P-6.

### F7. The transient campaign is built to fit the mechanism, not a physical fault model

**Claim.** Two parts.

1. **COW rollback's blind spot is avoided.** COW checkpoints copy a page on its first guest write. A memory upset in a page not written since the checkpoint has no saved copy and survives rollback. [Details of an unresolved upstream issue are kept in the project's private repository.] The gated transient campaign is `trap-induce`, a register corruption.
2. **`trap-induce` is not a single-bit model.** It sets a whole base register to a near-null value `[source: harness proposal §2]`. It does so because Tier 1 rule T1-2 PASSes every load or store page fault with `tval ≥ 0x1000` straight to Linux. Only kernel faults below 0x1000 and illegal instructions reach routing, and so ROLLBACK `[source: DESIGN §2.2]`.
   - **A data pointer never qualifies.** A valid Sv39 kernel pointer has its upper bits all set, so no single-bit flip can bring it below 0x1000 `[reasoned: XOR with one bit leaves at least 25 high bits set]`. Its transient corruptions are PASSed to Linux (an oops) or stay silent; they never reach ROLLBACK.
   - **What does reach ROLLBACK:**
     - a corrupted control-flow target that lands on non-code (cause 2), which register rollback can repair;
     - corrupted kernel text, which lies in a clean page that COW rollback does not restore, so it refaults and HALTs (T2 miss) `[reasoned]`.

**Evidence.** `[source: doc "Making rollback cheap"; D23 experiment record "Result"; wp1 coordination line 44; harness proposal §2; DESIGN §2.1–2.2 (hedeleg bits 2, 13, 15 intercepted; T1-2)]`; the clean-page and single-bit arguments are `[reasoned]`.

**Refuted by:**
- a rollback design that hashes or scrubs clean pages at rollback, or that restores all of memory;
- or a routing rule, in the shipped Tier 1, that sends non-null kernel page faults to ROLLBACK.

**Consequence.**
- "Transient faults recover by ROLLBACK" `[source: Gate 1 caption]` would be shown only for a constructed multi-bit register fault aimed at the T1-5 rule, not for the single-bit upsets the doc names.
- The doc lists "a bit flip" as ROLLBACK's use case `[source]`.
- [Details of an unresolved upstream issue are kept in the project's private repository.]

**Settle by:** §7 P-7: memory flips in clean and dirty pages as separate gated classes.

### F8. Whole dimensions are unmeasured

See the §4 table. Latency and lost work are the ones that interact with F3.

### F9. Feasibility pressure on 1b, and the named shortcuts

See §5. The danger is not any single shortcut. Several shortcuts (deterministic-case replays, severity arguments, pooling) are permitted by the plan's text and are cheap. Together they turn 7,344 case runs per part into a handful of distinct events without breaking a rule.

**Settle by:** §7 P-9.

### F10. Survival evidence is partly under the SUT's control

**Claim.** `uptime_continuous` reads the guest's `/proc/uptime`. In VS mode the guest's time is the host time plus `htimedelta`, a CSR the hypervisor sets `[unverified: from memory of the RISC-V H-extension specification]`. `boot_id` lives in guest memory, which ROLLBACK restores `[reasoned]`. The corroboration of ROLLBACK, "the workload's progress counter went back, and guest memory pages hashed before the fault match afterwards" `[source: harness proposal §3.3]`, is also met by a restart of the workload, unless "before the fault" pins the hash time to the last checkpoint.

**Refuted by:** a survival check whose time base the hypervisor cannot write (host-side wall-clock against the guest's progress rate), plus a rollback corroboration that compares against the checkpoint's own page hashes.

**Consequence.** M5 (restart as ROLLBACK) passes the corroboration.

**Settle by:** §7 P-4 (checkpoint-age field, host-timed progress).

### Note on the harness itself (not ranked)

`proto.py` still classifies by hart mode, not ownership:
- `mem` run 11 corrupted the guest's buffer while the hart was in HS mode (an ecall print), produced wrong output, and was filed in the hypervisor line `[measured]`;
- D-exp-framework-05 says "the injector is changed to classify through the table" `[source]`;
- `inject()` still returns `"owner": "mode-dependent"` for `gpr` `[source: proto.py]`.

`masking.py` applies the ownership rule itself.

## 7. Proposed changes to the predicate (proposals, not decided)

**P-1 Control arms and attributable estimands (F1, F2).**
- **Arms.** Add C0 (plain Xvisor) and C1 (`SQ0_INTERCEPT=off`), with the same cases, seeds and n, paired by deterministic replay.
- **Per case, report:**
  - S₁ and S₀;
  - AR(c) = P(S₁ | ¬S₀);
  - H(c) = P(¬S₁ | S₀);

  each with an exact interval.
- **Gate conjunct:** `UCB_{1−α}(H(c)) ≤ p_max,H` for every case. Harm that externalizes wrong output is class A; a freeze where the control continues is class B.
- **Recovery claim:** none for a case whose AR lower bound is 0. The recovery line is reported as AR, not as raw survival.

**P-2 A fault-free and legitimate-behaviour arm (F1).**
- **Content:** wp1's normal-ops steps, the unprivileged bad-pointer syscalls, and the `sq0h` workload, with no injection; n_FF fixed in the plan.
- **Gate conjunct:** `UCB(intervention other than PASS where C1 continues) ≤ p_max,FF`.
- **Also measured here:** checkpoint overhead (paired timing).

**P-3 Definitions (F4).**
- **`transient_runs`:** the runs of the transient campaign whose paired control shows the fault activated, decided from the control arm before the supervised outcome is read.
- **Masked runs:** counted and reported, never in a rate's numerator or denominator.
- **`expected_verdict`:** a sequence (for example ROLLBACK, then PATCH); `verdict_ok` compares sequences.
- **External injection:** each case names its fault model, its target set and its activation rule.

All of this goes into the preregistration record (adaptive-validity §4.7).

**P-4 Fields and post-recovery health (F3, F8, F10).**
- **New §3.4 fields:**
  - `t_inject`, `t_trap`, `t_recovered`;
  - `work_lost` and `checkpoint_age`;
  - `n_rollbacks`;
  - `held_output_bytes_at_halt`;
  - `overhead_fault_free`.

  The harness takes them from host-timed console progress, not from the SUT.
- **Post-recovery health:**
  - a second workload run after recovery, with its digest;
  - the guest kernel text hash against the reference, except for declared patches;
  - `dmesg` taint, oops, BUG and lockdep lines;
  - a filesystem check.
- **Gating:** class C is gated on `t_recovered − t_trap` and `work_lost` once the owner sets bounds. Until then it is reported beside every recovery line.

**P-5 The non-trapping campaign (F5).** Split each N run into masked, detected-and-correct, detected-and-wrong, and silent-wrong.
- **Detection:** "detected" counts only when the paired control shows the fault activated. A false-alarm rate comes from the fault-free arm.
- **Wrong output:** reported as class A with its UCB in the Gate 1 headline, even while θ_N = 0 keeps it ungated.

**P-6 Held-out fault sites (F6).**
- **Generation:** crash-module variants with layout and sites drawn from a nonce after the build, policy and model hashes are committed. Custody follows D-exp-framework-03.
- **Transient campaign:** `trap-induce` at random kernel sites, with expected verdicts given by a written rule, not a per-site table.
- **No-hint variants:** run on held-out sites.
- **1b:** n counts distinct fault contexts, not runs.
- **Headline:** names the sites covered and the D-exp-framework-05 uncovered share.

**P-7 The transient campaign's composition (F7).** It includes single-bit register flips at random times (the physical model) beside `trap-induce`; memory upsets in clean pages and in dirty pages; faults whose latency exceeds the checkpoint interval, and hypervisor-mode writes to guest pages. Each class is reported separately, and the gated transient claim names the classes it covers.

**P-8 Extra scenarios (F8).** Add:
- an injection on entry to the supervisor's recovery path, into guest-owned state;
- two independent injections per run;
- a permanent fault at the same site;
- `-smp 2` with a busy sibling. wp1 already has `smp2.*.busy-sibling` cases `[source]`.

**P-9 Guardrails against the shortcuts (F9).**
- **Tier 2 caching:** declared in the plan. If cached, 1b reports per distinct context.
- **Severity classes:** frozen at preregistration. A reclassification after the first run voids the campaign.
- **Submissions:** every one counts toward α-spending, dry runs included (the nonce rule, Definition 1.5).
- **`other` is split** into `harness-error` (the campaign is void above a preregistered share) and `sut-exit` (a failure).

**P-10 Headline wording.** A passing Gate 1a reads, for example:

"On N fixed fault sites known to the supervisor's tables, with an answer-key Tier 2: attributable recovery a [lo, hi]; harm h [lo, hi]; containment c [lo, hi]; silent wrong output s [lo, hi] (not gated); uncovered share u [lo, hi]."

It must never read as "Linux survives the fault suite".

## 8. Limits of this report, and open questions

- **The predicate checks are a model.** The world's no-supervisor outcomes come from wp1's measured control. The bystander-digest assumption and the activation rate a are assumptions. The indistinguishability results do not depend on a, but the M6 failure probabilities do.
- **The masking numbers come from a bare-metal stand-in.** They show the counterfactual matters; they are not Linux-on-Xvisor rates:
  - one workload, 30 runs per model;
  - class counts are random, so the intervals are conditional on them;
  - stops are wall-clock and not reproducible to the instruction;
  - the three models share the seed, so their draws are paired.
- **The Tier 2 cost is a bracket**, built on an unmeasured instruction count per weight and an unverified prompt length. It needs a measured token time from the ported engine.
- **Open questions:**
  - Who sets the expected verdicts? Today they are the designers' own table (wp1 `cases.json`). Should an outcome criterion derived from the control arm set them instead?
  - Should Gate 1's containment line be renamed "HALT conformance" until P-1's harm line exists?
  - Is deterministic replay (icount) achievable for Xvisor plus Linux under QEMU 8.2.2 with the gdbstub attached? P-1's pairing depends on it `[unverified]`.

## Appendix A. Per-run outcomes of the masking campaigns `[measured]`

Seed 31337; QEMU 8.2.2; ELF `8b46024e8285fe12…`; mode = hart mode at the stop.

- **gpr** (reference 0.828 s): the 30 runs, 0–29, were S S S H S(M) T S S(M) S S D S S H T(M) D S D S S T S T S D D S D D T(M).
  - S = survived, D = sdc wrong-digest, T = trapped, H = hang.
  - The M-mode runs are marked; all others are VS.
- **mem** (reference 0.991 s):
  - every VS run was sdc (wrong digest);
  - runs 4, 7 and 14 (M mode, before the buffer fill) survived;
  - run 11 (HS mode, guest-owned) was sdc;
  - run 17 was late.
- **text** (reference 0.962 s):
  - VS: 21 survived; 3 trapped (runs 9, 17, 29); 1 sdc no-valid-done (run 19);
  - M or HS: runs 4, 7 and 11 survived; run 14 was sdc no-valid-done; run 12 was late.
- **Raw output:** `runs.jsonl`, `summary.json`, consoles and traces were kept in a non-durable scratch directory (local path omitted). The table can be re-derived by re-running the commands in §3, up to wall-clock stop variation.

**Script hashes** at the time of writing (SHA-256):
- `predicate.py` `4b26de17…`;
- `masking.py` `020df9e4…`;
- `feasibility.py` `0ad74245…`.
