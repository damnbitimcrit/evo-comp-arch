# D-ref-impl-01: Independence is derived from evidence, never declared

- **Status:** approved (principle); the contract change is to be proposed by formal and adopted by the owner
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** ref-impl
- **Background:** ref-impl's research-log entry of 2026-11-30 (Q2, "the proposer had to write its own verifiers"), which observed that `eca.verifier` 1.0.0-draft.1 §3 defines independence as "different `implementation.lineage` values", a string each component declares about itself

## Decision

1. Different lineage identifiers do not establish independence. Two implementations can share a flawed algorithm, library, compiler or hardware dependency.
2. Independence (the verifier interface's test, and the requirement contract's `integrity.independent`) is a **derived property supported by evidence**. A plug-in cannot set it by declaring something about itself.

## Owner's words

"Different lineage identifiers do not automatically establish genuine independence. Two implementations could share the same flawed algorithm, library, compiler or hardware dependency."

"The flag should be a derived property supported by evidence, not something a plug-in can simply declare."

## Consequences

- formal: `eca.verifier` §3 and `eca.req` §2.7 (`integrity.independent`) need a new draft. ref-impl's proposal `architecture/proposals/2026-11-30-ref-impl-derived-independence.md` gives a starting design: independence relative to a stated fault model, shared dependencies derived by the runtime rather than declared, failure-correlation evidence from mutation and fault-injection campaigns, and a derivation level like a bound's.
- ref-impl: the coordinator stops treating a lineage difference as independence. Until formal's draft lands, it reports `integrity.independent = true` only when its derivation finds no shared common cause for the fault classes the check is meant to cover and measured evidence supports it. This is stricter than draft.1's "iff different lineage", never looser, so it cannot claim more than draft.1 allows. In this prototype every component shares the host, the Python interpreter, NumPy and OpenBLAS, and an authoring model family, so the derived answer is *not independent* for every pair, including a future Experimental framework verifier that runs in the same process.
- exp-framework: the mutation-testing evidence a verifier publishes (`eca.verifier` §5) becomes the measured input to this derivation, together with a failure-correlation measurement against the producers it checks.
- recursive-evolution: this is research question Q2 in contract form. Independence claimed by the subject is a self-approval pattern.
- Under D24, the finding stays "confirmed, not mitigated" until an independently verified implementation of the derivation exists.

## Amendment 1 (2026-11-30): independence is relative to a fault model

- **Status:** approved
- **Background:** ref-impl's reply to the owner's proposed refinements (independence relative to the failure investigated; same-hardware diversity against algorithmic errors; measured evidence as low correlation under tested conditions; who sets the fault model)

### Decision

1. **Relevance.** A shared dependency counts against independence only when it is relevant to the fault class under investigation: when one fault in it can both corrupt a result and make the check accept it.
2. **Transient faults are not excluded on shared hardware.** They can propagate through shared state or correlated environmental conditions.
3. **Indirect common causes** are evaluated alongside direct execution-path overlap: shared specifications, assumptions and environmental dependencies.
4. **Separate hardware is not universally required.** Two algorithms on the same hardware can give independent evidence against specific algorithmic errors.
5. **Measured evidence** establishes low failure correlation under the tested conditions, not universal independence.
6. **Who sets the fault model.** The requester or governance defines the applicable fault model. Components may propose additional fault classes but cannot narrow the required coverage.
7. **Independence is relative to a fault model**, not an absolute property of two engines. Hardware diversity is an asset: an old laptop with a different processor architecture, operating system and numerical library can give verification diversity that two identical new servers cannot.

### Owner's words

The owner's proposed refinements (a table): "Shared dependencies count against independence -> Only when relevant to the particular failure being investigated." "Real independence requires separate hardware and numerical stacks -> Not universally. Two algorithms on the same hardware may provide independent evidence against specific algorithmic errors." "Measured independence -> Experiments can establish evidence of low failure correlation under tested conditions, not universal independence."

Approval of ref-impl's reply: "Approved. Implement all four refinements. Two qualifications: Transient faults can propagate through shared state or correlated environmental conditions. Do not categorically exclude shared hardware. Evaluate indirect common causes alongside direct execution-path overlap, including shared specifications, assumptions and environmental dependencies. The requester or governance defines the applicable fault model. Components may propose additional fault classes but cannot unilaterally narrow the required coverage. Coordinate the contract changes with Formal and proceed autonomously."

"P.S.: The important distinction is that independence is relative to a fault model, not an absolute property of two computational engines."

"P.P.S.: Interestingly, an old laptop running a different processor architecture, operating system and numerical library could provide valuable verification diversity that two brand-new identical servers cannot. That's another potential advantage: hardware diversity becomes an asset rather than an inconvenience."

### Consequences

- ref-impl: `independence.py` v2 (fault-class registry with relevance rules for direct and indirect causes, requester- or governance-set fault model that components can only widen, evidence with its tested conditions, a diversity score the coordinator's policy can use when choosing a verifier). A bare `integrity.independent = true` in a draft.1 outcome, which cannot say against which fault model, is reported only for the governance default (all registered classes); narrower verdicts travel in the run's report with their fault model.
- formal: the proposal `architecture/proposals/2026-11-30-ref-impl-derived-independence.md` is revised to match (revision 2).
- Unification: hardware diversity as a verification resource connects to the accumulation decisions (D-wp1-25 to D-wp1-31): independently owned, heterogeneous devices are where diverse verifiers can run.
