# Project status

This page summarizes the state of the project's private development repository at revision `01c73ff`, as recorded on 2026-12-10. The files in this public repository come from an earlier revision, `8b577b9`. Most of the code, results and records behind the later state described here have not yet been reviewed for publication and are not in this repository. [Public snapshot](PUBLIC-SNAPSHOT.md) explains the boundary. Identifiers such as decision IDs (`D-…`) and campaign IDs (`C…`) may refer to private records.

ECA consists of separately functioning prototypes, draft specifications and recorded experiments. No run has yet combined the contract layer, coordinator, verification, supervisor and recovery, and every engine is emulated in software or under QEMU. No capability has been externally validated or qualified; individual results are reproduced, checked by independent methods or proved within stated models, as noted below. The reviews and reruns behind these results were carried out by agents of one model family under the project owner's direction.

Development is organized in six workstreams, all of which stopped on 2026-12-10 with recorded closeout state; each resumes on the owner's authorization. A seventh, the Demonstration workstream, is planned to integrate the components and has not started.

## Maturity levels

Each capability is classified by the strongest evidence that exists for it. The amount of documentation, code, tests or completed workflows does not raise a level.

| Level | Meaning | Does not imply |
| --- | --- | --- |
| Vision | An intended capability of the architecture | That it can be built, or how |
| Adopted principle | An owner decision that governs design or reporting | Any implementation |
| Proposed specification | An unreleased draft, possibly with reference code, conformance vectors and bounded model checks | Adoption or release |
| Implemented | Code exists and runs in the stated configuration | That it achieves the intended property |
| Demonstrated | A recorded experiment showed the behavior under stated conditions. Negative results are reported at the same level | A general property, or behavior outside those conditions |
| Externally validated or qualified | A party outside the project and its reviewing model family checked the result, or the result passed preregistered qualification criteria | Absolute correctness. Results stay relative to their assumptions, fault model and evidence scope |

Below external validation, a result can carry three further kinds of evidence. They are checks made within the project, mostly by agents of one model family, and each is cited where it exists.

| Evidence | Meaning | Examples in the record |
| --- | --- | --- |
| Reproduction | A recorded rerun obtained the same result under the recorded configuration | The public test reruns (`M-publication-0001` to `0007`); formal's re-runs of its computed claims; the evolution demonstration's identical transcripts across runs |
| Independent method | A method that shares no implementation with the one under test confirmed the result | Blind Go and JavaScript implementations of `eca.xf`; the coordinator and lifecycle models checked by TLC and by separate Python explorers; authority models agreeing across three encodings; exact-arithmetic oracles for the numerical verifiers |
| Proof or exhaustive check | A mathematical argument, or exhaustive checking within stated bounds, establishes the result within its model and trusted base | Written proofs of the uncertainty specification's composition rules and theorems; bounded TLC model checks; ProVerif analysis of the exchange-format authentication proposal |

Where a capability is incomplete, deferred or not implemented, its entry says so.

## Integration

The most integrated work so far is in the verification experiments: in later campaigns, the experimental harness's numerical verifiers ran through the reference coordinator, with emulated engines and development workloads. The supervisor and recovery work runs on its own under QEMU, and it is not connected to the coordinator. The evolution demonstration operates on a sandbox copy of the repository, not on the contracts in use. The hardware build plan is in Phase 1. Gate 1's acceptance criteria are drafts, and Gate 1 has not been attempted ([build plan](ARCHITECTURE.md#three-phase-three-gate-build-plan)).

End-to-end integration is the scope of the planned Demonstration workstream. The limitations it must state are recorded, first among them that no requirement is reported as met without justified evidence.

## Capabilities

| Capability | Vision | Strongest evidence | Current state and limits | Not yet done |
| --- | --- | --- | --- | --- |
| Heterogeneous computation | Engines of different kinds join through versioned contracts. The coordinator uses an engine where the gain pays for the coordination | Implemented and demonstrated, on emulated engines | The [Python reference](implementation/eca/DESIGN.md) coordinates emulated binary64, low-precision float and integer, ternary, analog and sampler engines. Its exchange codec passes all 100 `eca.xf` draft.2 conformance vectors. Energy figures are modelled proxies; boundary bytes are measured. As charged through the coordinator, analog refinement cost 16–25× the conventional route at n = 128 and paid in no tested cell | Physical non-digital engines; cross-device Computational Accumulation, which is research only ([D-wp1-27](architecture/decisions/D-wp1-27-accumulation-exploration-scope.md)) |
| Adaptive resolution | The coordinator selects numerical precision and radix at runtime | Demonstrated for precision only, in emulation | Mixed-precision refinement and an economics ladder run in the [hybrid experiments](implementation/eca/experiments/hybrid/README.md). The adaptive ladder cost more than fixed fp32 in 28 of 28 cases. Against the conventional route, adaptive selection was cheaper in 17 cases, dearer in 12 and equal in 20 (p = 0.46), which establishes no advantage. A resolution prototype exists as a proposed specification | Radix selection is not implemented |
| Verification | Results are checked independently, silent corruption is detected, and an assurance track governs mandatory guarantees | Implemented, and demonstrated on development workloads; not qualified | The harness verifiers share one boundary for inputs, claims and floating-point mode. Results so far: 0 unsound results on 60 development instances, and, with inputs bound by origin digests, no requirement reported as met on a bad result. Negative results: LAPACK's forward-error estimate was refuted by 32 counterexamples, the condition-estimate route was unsound on 52 of 52 cases, and certified-only routes reach a met verdict on 60–72% of good cases. The Rigal–Gaches backward-error route failed its soundness gate, and its trusted base is not qualified. Its promotion stays disabled until an open floating-point integrity issue is resolved. While a verifier's defect probability is unknown, the reference coordinator reports no requirement as met. The owner records this as a current implementation limitation, not an architectural one (this snapshot's [campaign register](evidence/reports/exp-framework-campaigns.md) covers the earlier campaigns) | Separate-process checker; input-binding campaign (built, not run); held-out evaluation; cross-family review |
| Computational recovery | A Ring −1 supervisor contains faults and recovers. Survival, computational recovery and safe recovery are judged separately | Implemented in part, under QEMU/TCG; demonstrated in small same-family runs | The decision core runs with an oracle Tier 2 stand-in, not a learned model. In the fault-path suite, 213/219 runs (one CPU) and 207/213 (two CPUs) went as expected. The first ROLLBACK stages have smoke tests with one run per probe. When a patch skipped a load-bearing store, the guest kept running with silently wrong output in 12 of 12 runs, while the supervisor recorded the patch as committed. Safe recovery of external effects has not been established. The supervisor code and fault records are private (this snapshot's [campaign register](evidence/reports/wp1-campaigns.md) covers the earlier campaigns) | Rollback experiment arm; output commit (plan only); learned Tier 2; Gate 1 |
| Recursive evolution | Contracts, verifiers and governance rules evolve through staged adoption and rollback, without circular self-approval | Implemented in a sandbox: functional, not sound | A demonstration proposes, evaluates, authorizes, adopts and reverses changes in a sandbox with stand-in keys. The owner set three foundational requirements. Authority separation is not met: candidate code run during evaluation could still modify the controls that govern it. Reversibility and atomicity are partly met. Authority models agree across three encodings on five bounded targets. An outside-model-family assessment is prepared, and no answers have come back. The [governance models](architecture/governance/README.md) in this snapshot predate the demonstration | Soundness fixes; distinguishing exact rollback from selective reversal; independent enforcement |
| Contract layer and specifications | Versioned requirements, engine descriptors, an exchange format, a verifier interface and a coordinator protocol | Proposed specifications | Every specification and prototype stays an unreleased draft, and nothing is qualified (owner decision, 2026-12-10). The drafts come with reference predicates, conformance vectors and bounded TLC checks. This snapshot holds earlier drafts ([contracts](architecture/contracts/README.md), [specifications](architecture/spec/README.md)). The exchange-format security guarantees are a proposal: no profile is admitted, and the findings they answer are not mitigated ([guarantees](architecture/contracts/exchange-format/security/GUARANTEES.md)) | Applying the owner's 2026-12-10 decisions to the drafts; cross-family review |
| Architectural extensibility | New engine kinds and paradigms join through descriptors without core changes | Proposed; carriage tests and two toy demonstrations | An extensibility harness and paradigm-carriage tests run on simulated engines. They test carriage only. A prior-art generality assessment found 6 existing fits, 8 additions and 2 undetermined cases. The owner's assessment: "encouraging preliminary findings, but they do not establish architectural generality until those integrations are actually demonstrated." Two toy integrations ran. One showed qualification evidence fitting as an additive engine-eligibility predicate. The other, on rollback of engine-resident state, remains undetermined | A sealed extensibility test; demonstrations of the catalogued additions |
| Prior-art research | ECA's design is grounded in verified sources, and its novelty claims are bounded | Research record; same-family checks | A claims ledger, kept private, holds 368 records: 142 confirmed, 203 partly confirmed, 11 refuted and 12 unverifiable. The claim that no existing system combines ECA's elements was refuted. Novelty is stated only as "no evidence found" by searches of measured low recall. A technology watch tracks 190 entries ([prior-art index](evidence/prior-art/README.md)) | Completing the ledger census; screening the watch backlog |

## Workstreams

| Workstream | Covers | State on 2026-12-10 |
| --- | --- | --- |
| Formal | Contracts, specifications, uncertainty semantics, model checks, soundness gates | Closed out. The owner's answers to 64 outstanding design questions are recorded; they settle decisions and do not restart work |
| Reference implementation | Coordinator, emulated engines, exchange boundary, exploratory and assurance tracks, adaptive precision | Closed out. A promotion transition is built but not integrated |
| Experimental framework | Measurement harness, verifiers, campaigns, held-out workload custody, fault injection | Closed out. One campaign is built but not run, and some merged work is unreviewed |
| WP1 | Ring −1 supervisor, fault paths, rollback, recovery accounting | Closed out. The rollback arm is prepared but not run |
| Recursive evolution | Lifecycle and authority models, evolution demonstration | Stopped. The soundness fixes are deferred |
| Prior art | Claims ledger, technology watch, integration fits | Paused |
| Demonstration | End-to-end integration of the components | Planned; not started |

## Adopted principles

These owner decisions govern how ECA is designed and how its results are reported. Adopting a principle does not implement it.

- **Requirements are judged against the original request.** A conditional result meets a requirement only when the requirement explicitly permits it.
- **Exploration is separate from assurance.** Exploratory checks may steer computation, but they never release resources reserved for guarantees and never authorize irreversible actions. Established results remain relative to their declared assumptions, fault models and evidence scope.
- **Deterministic evidence is relative to a trusted base.** The failure probability of that base is "not established" unless separate evidence bounds it.
- **The requested guarantee is verified, never a weaker substitute.** Adaptive computation must justify its own cost.
- **Unknown uncertainty constrains guarantees, not computation.** A result with an unknown uncertainty term stays conditional and names what is unknown. It does not meet a mandatory requirement unless that requirement permits a conditional basis.
- **Measured and modelled figures are reported separately** ([D-ref-impl-03](architecture/decisions/D-ref-impl-03-evidence-prediction-outcome-classes.md)). Prototype costs measure the vehicle, not fundamental limits ([D-exp-framework-04](architecture/decisions/D-exp-framework-04-verification-economics.md)).
- **Independence is derived from evidence, not declared** ([D-ref-impl-01](architecture/decisions/D-ref-impl-01-derived-independence.md)).
- **Recovery has three separate verdicts.** Survival, computational recovery and safe recovery are judged separately. Exactly-once delivery is not correct delivery.
- **Exploration before known economics is a supported direction.** It is capped, budgeted and labelled, and it is not yet built or validated.
- **Autonomous evolution requires authority separation, reversibility and atomicity.** An exact rollback is reported only when the prior state was restored.
- **Numerical correctness, functional correctness and model fidelity are distinct.** No single definition of correctness is imposed. Qualification on a test set is conditional, not a per-input guarantee.
- **Failed, interrupted and unfavorable experiments stay in the record** ([D-wp1-38](architecture/decisions/D-wp1-38-assurance-scope.md)).

## Roadmap

The items below are ordered by dependency, not by schedule. Each requires the owner's authorization to resume.

1. **Demonstration.** Integrate the available components end to end, stating each limitation.
2. **Verification soundness.** Resolve the floating-point integrity issue, meet the backward-error soundness gate and qualify its trusted base. Then demonstrate economical promotion, comparing routes only at equivalent assurance.
3. **Binding and held-out evaluation.** Run the input-binding campaign at its pinned configuration. Preregister the held-out criteria, then reveal and evaluate the held-out workloads.
4. **Recovery.** Correct the consumer model, run the rollback arm, and build output commit. Then establish safe recovery channel by channel, and prepare Gate 1.
5. **Recursive evolution.** Meet authority separation, reversibility and atomicity in the demonstration.
6. **Specifications.** Apply the recorded owner decisions to the drafts, and obtain reviews from outside the model family.
7. **Extensibility.** Demonstrate the catalogued integrations in their owning workstreams.
8. **Later phases.** FPGA hardware (Phase 2), physical engines and Computational Accumulation have not started.

