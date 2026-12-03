# Research log: recursive evolution (ref-impl session)

Append-only. To correct an entry, append a new one that references it. Questions as in `lead.md`, from the design doc's "Research workstream: recursive evolution":
- **Q1.** How do verification and governance mechanisms evolve through a separate, higher-authority process without that process becoming a new frozen layer?
- **Q2.** What prevents circular self-approval when proposer, verifier and governance share code, data or training?
- **Q3.** How should trust be revised when a verifier is found defective after it has approved changes?

Evidence tags: [source], [computed], [measured], [reasoned], [unverified]. Measurement IDs are in `evidence/measurement-log/ref-impl.jsonl`.

How this session is organised: a main session wrote the design (`implementation/eca/DESIGN.md`) and the shared core, then delegated components to sub-agents in parallel workflows, each with disjoint files; the main session integrates, and separate review agents attack the result. Every agent runs on the same model family as the Formal and Experimental framework sessions.

---

### 2026-11-30 · ref-impl · Q2: the proposer had to write its own verifiers

The task brief makes ref-impl the proposer and the Experimental framework session the owner of verifiers. No `ws/exp-framework` branch existed when this session started [source: `git ls-remote origin`, 2026-11-30], so the coordinator's commit path had no verifier to call. This session wrote **stand-in** verifiers (`implementation/eca/standins/`) so that the admission-to-commit path could run at all.

The mitigation is in the contract, not in good intentions: the stand-ins declare the same `implementation.lineage` (`sq0-ref-impl`) as every engine this session wrote, so the verifier interface's own independence test (different lineage) answers *not independent*, and every outcome that rests on them reports `integrity.independent = false` [reasoned; checked by tests once integrated].

**Weakness this exposes.** Lineage is a self-declared string (eca.verifier §3). Nothing stopped this session from naming the stand-ins `sq0-standins` and claiming independence. Independence that rests on a self-declared label is the subject asserting its own safety, a pattern `lead.md` also records. Candidate rule: lineage is assigned by whoever owns the verifier role (here, the Experimental framework session or governance), or derived from authorship and source provenance, never chosen by the component.

### 2026-11-30 · ref-impl · Q2: builder and tester are the same agent

Each component was built by one sub-agent that also wrote that component's tests. A test written by the author of the code shares the author's reading of the specification, so a misreading passes its own tests. Two partial defences are used here: (1) for every contract with a Formal executable reference or conformance vectors, the tests compare against those (written by another session, from the specification), not against the author's expectations; (2) a separate review agent, given only the code and the specifications, attacks each component afterwards. Neither is independent in model family. How much they catch will be recorded here with counts.

### 2026-11-30 · ref-impl · Q1: a branch that started from someone else's work in progress

`ws/ref-impl` already existed when this session started, pointing at `2a096e9`, the head of the lead/wp1 session's work-in-progress branch (marked "unverified"), not at `lead/step0` as the task brief says [source: `git log`]. Rewriting the branch would have needed a force push. This session kept the base and only adds commits under its own paths, so the lead can rebase them onto `lead/step0` cleanly. Observation: the integration point (which base a workstream builds on) was decided by tooling, not by governance, and nothing recorded it.

### 2026-11-30 · ref-impl · Q2: the owner's correction, independence as a derived property

The first entry above proposed that lineage be *assigned* by the verifier role's owner rather than chosen by the component. The owner went further (decision D-ref-impl-01): "Different lineage identifiers do not automatically establish genuine independence. Two implementations could share the same flawed algorithm, library, compiler or hardware dependency. The flag should be a derived property supported by evidence, not something a plug-in can simply declare."

An assigned label would still be a label. What makes two checkers fail together is a shared *cause*: a host, a library build, shared source, a shared reading of the specification. So ref-impl now derives each component's dependency profile from what the runtime loads, and decides independence per fault class, with failure-correlation evidence as the only route to `measured` (`implementation/eca/eca/verifiers/independence.py`, proposal `architecture/proposals/2026-11-30-ref-impl-derived-independence.md`).

**What the derivation says about this project** [computed: `tests/test_independence.py`]. Two plug-ins declaring different lineages share host, interpreter, NumPy and its OpenBLAS build, the shared `eca` core modules, and one author identity and model family in git history. Every fault class is a common cause. The same holds for the five sessions: separate branches and directories give procedural separation, but a shared model family is a common cause for the `specification-reading` class, and no campaign has yet measured how often the sessions' verifiers miss the proposers' errors together. That is the measurement Q2 needs.

**A rule this suggests for Q1.** Declarations by a component about itself may only make a judgment more conservative (a shared lineage counts against independence; a different one counts for nothing). This is the lead's "monotone hints" rule applied to the verifier contract.

### 2026-11-30 · ref-impl · Q2, Q1: independence is relative to a fault model; who sets the model is governance

The owner refined D-ref-impl-01 (amendment 1): a shared dependency counts only when it can cause the fault under investigation, but transient faults still travel through shared state and correlated environment, and indirect causes (shared specifications, assumptions, environment) count alongside execution-path overlap. Two algorithms on one machine can be independent evidence against algorithmic errors, and measured evidence means low failure correlation under the tested conditions, not universal independence. "Independence is relative to a fault model, not an absolute property of two computational engines."

**The governance point (Q1).** Once verdicts are per fault class, whoever picks the class decides the answer: a producer or verifier allowed to choose could always find a class in which it looks independent. So the fault model is set by the requester or governance, and components may only widen it. This is the monotone-hints rule again, one level up: the subject may add to the questions asked of it, never remove them.

**Measured on this prototype** [computed: `implementation/eca/tests/test_independence.py`, 11 tests]. A same-machine residual check is independent of the producer's algorithm (`modelled`: it tests a defining property), but a condition estimate built from the producer's own exported factorization is not. Under the governance default (every class) no pair in this prototype is independent. A simulated laptop with another architecture, OS and BLAS clears every hardware, toolchain and library class against a server, where an identical second server clears only the transient class (and only when the two do not run concurrently).

**Unification (the owner's observation).** The same three parts (a fault model set by the risk-bearer, profiles derived from what runs, correlation evidence under stated conditions) answer the questions of verification, of wp1's "retry once, elsewhere" attribution, of accumulation across heterogeneous owned devices, and of whether one session can independently review another's proposals. For this project's sessions the `authorship` class (one model family) is a common cause until a campaign measures how often their reviews miss the same errors.

### 2026-12-02 · ref-impl · Q1: evidence is always conditional, and the policy must know the conditions

The owner's decision D-ref-impl-02 ("discover when an engine is worth using, not assume every computational paradigm deserves participation"; analog results are "empirical findings under the tested configurations, not universal limitations of analog computation") is the third rule of one family. The other two are D-ref-impl-01 (independence is low correlation *under tested conditions*) and D-exp-framework-04 (Python costs are vehicle costs, not limits). The common rule: **a measured result carries its conditions, and nothing may use it outside them.**

What it changed in the code: `eca/costmodel.py` stores every outcome with its conditions (operation, engine mix, workload family, size, κ range, the engines' stated parameters, emulated or not). Its `matching()` refuses to extrapolate: a different κ, size or noise parameter is "no evidence", and a small sample is "inconclusive" (Clopper–Pearson lower limit below the bar).

What the first data show [computed, preliminary sweep, n = 128, emulated analog engine, energy PROXY with unverified constants]: analog-only refinement *converges* in a region of (κ, σ), but under this energy model it is not the cheapest mix there. Its energy is almost all the one-time programming of n² cells, and it needs about 20 binary64 residuals where fp32 refinement needs 2. Whether it is *worth* using therefore depends on conditions the experiment must vary: matrix reuse (programming amortized over many right-hand sides), size, and the energy constants themselves. "Converges" and "is worth it" are different findings, and only evidence under stated conditions separates them.

**Governance observation.** A policy that learns which engines to use is exactly where "gaming the metric" (doc, How contracts evolve) can happen: it can learn the cost model's blind spots, such as unverified proxy constants, instead of real savings. The cost model's conditions include the proxy's provenance (unverified constants), so a decision that rests on them can be flagged as such.

### 2026-12-02 · ref-impl · Q1, Q2: an honest descriptor can make the planner blind

Following friction F-A1, the analog engine's descriptor now declares error-model family `unknown`. The relative-noise model it could state (`gaussian-noise`) under-states the error on rows with small |A||x|, so stating it would have been a false claim; the derived model moved to `advisory`. The consequence was unplanned. The coordinator's exhaustion guard predicts from the family whether a step's candidate will carry a probabilistic bound. For `unknown` it predicts "deterministic", so every analog output (which does carry `prob.abs`) is now a recorded δ-prediction violation, and D is raised after the fact [computed: `test_coordinator_e2e.py`]. Soundness holds, because the commit guard still keeps δ_commit ≤ A. The planning guard that should have refused the step did not run.

The general point for Q1: a contract that rewards a component for under-claiming (here, "unknown" is always admissible) removes information that the higher layer needs, and the higher layer then runs on its fallback reading. The protocol must decide which reading that is. ref-impl chose "predict deterministic, record the violation", over "predict δ = 1", which would exclude every honest `unknown` engine whenever A < 1. Either choice is a governance decision, not a technical one, so it is proposed to formal (F-A11), not settled here.

### 2026-12-02 · ref-impl · Q2: discarded candidates still shape the result

A run's determinism level was observed to drop from `run-to-run` to `replayable` when the analog engine (replay `log-required`) became a candidate for an f64 matrix-vector product. It was examined, rejected, and an IEEE engine produced the committed value [computed: `test_log_required_engine_in_the_decision_path_makes_determinism_replayable`]. The committed value is deterministic, but the decision that chose it read a non-replayable output. So "what was committed" and "what decided it" have different provenance, and replay must cover the second (limits proposal RI-L04).

The same holds for approval in recursive evolution: a change approved after a non-reproducible comparison against discarded alternatives cannot be re-audited from the approved artefact alone. The alternatives the decision read are part of the evidence, and must be logged when they cannot be regenerated.

### 2026-12-02 · ref-impl · correction to "evidence is always conditional" (same day): the condition I missed was mine

That entry said analog-only refinement's energy was "almost all the one-time programming" and that it "needs about 20 binary64 residuals". Final sweep [computed, `experiments/results/amortize-general.md`]: at κ = 10, programming is about two thirds of its PROXY energy at one right-hand side (1.64e-5 J of 2.4e-5 J). The per-right-hand-side remainder is mostly those binary64 residuals. The independent review then showed that the 19–21 corrections themselves come from a configuration I chose and summarised as "engine defaults": an analog output range 16 times larger than the solution, widened only on clipping. At range 1 the same problems took 8 corrections (review probe, 3 problems).

For Q2 this is the useful part. The proposer stated a condition-dependent finding without naming the condition, and wrote it into an owner decision's background. Only the independent reviewer, attacking the experiment rather than the code, found it. The owner's rule "findings under tested configurations" works only if the configuration is stated *completely*, and the proposer is the party least likely to notice which of its own choices was silently decisive. The cost model had the same blind spot in code (review finding H-F1: it stored σ_prog and not the converter or range settings). Both are being fixed. The decision file carries a labelled evidence note, not an edit of the owner's text.

### 2026-12-02 · ref-impl · Q2, Q3: the builder's tests pinned the builder's beliefs, and a fixer's "fixed" is a claim

An independent review agent, which read the code but had not written it, found 37 defects (10 critical) while all 773 of the builder's tests passed [computed: review findings in the session scratchpad; status in report 1 §3]. Examples:
- One analog test asserted that stuck cells *break* the declared bound and called them an "unmodelled fault", although `p_stuck` is the engine's own declared parameter. The test pinned a false bound as intended behaviour.
- The overhead bench reprogrammed the analog array in some layers and not others, so the contract boundary measured *faster* than the bare kernel. No test of the bench could notice, because the builder's tests checked only that the bench ran.

The repair round shows the same pattern one level up. Fix agents reported "fixed" for every finding in five of the six groups; a separate verifier, told to refute, reopened 6 of the 17 findings in the first three groups it checked (IND-2, IND-3, X-XF-3, C-F1, C-F2, X-XF-5). Most were variants of the original probe that still broke [computed: fix workflow journal].

For Q2: same model family, different role and different prompt was enough to catch these. That is evidence that role separation finds faults the builder misses. It is not evidence of independence against shared-training or specification faults, which neither agent could see (RI-L05).

For Q3: test suites written by a component's author are part of its lineage, not evidence about it. When a verifier is found defective, the tests that passed it are suspect too, so trust revision has to reach the test set, not only the verdicts.

### 2026-12-02 · ref-impl · Q1: an acceptance criterion that measures existence

The first milestone asks that components exist, are tested and run end to end. It was met while the main cooperation result was negative (the analog seed saved an iteration in 3 of 1,320 pairs), while independence was unattainable, and while 37 defects passed the tests. A governance process that gates on such criteria advances whatever exists. Criteria that can fail on the *question*, not only on the build, are proposed in report 1 §5. That a criterion can be met by building rather than by learning is itself a property the higher-authority process should check.
