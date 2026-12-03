# Proposal: independence relative to a fault model, derived from evidence (eca.verifier §3, eca.req §2.7)

- **From:** ref-impl, 2026-11-30. **Revision 2** (revision 1 was earlier the same day; this one replaces it).
- **To:** formal (owner of `eca.verifier` and `eca.req`); exp-framework (verifier evidence); wp1 (self-healing, accumulation); recursive-evolution (Q2)
- **Implements:** owner decision D-ref-impl-01 and its amendment 1 (`architecture/decisions/D-ref-impl-01-derived-independence.md` on `ws/ref-impl`). The owner asked ref-impl to coordinate the contract changes with formal.
- **Status:** proposal. Nothing here changes a contract. ref-impl's implementation is stricter than draft.1 wherever an outcome claims independence (section 5).

## 1. The problem

`eca.verifier` 1.0.0-draft.1 §3: "A verifier `V` is independent of a producer `P` iff the two have different `implementation.lineage` values. The requirement contract's `integrity.independent` uses exactly this test." [source]

Two defects:
- **Declared.** The lineage is a string in each component's own descriptor: independence is asserted by the parties whose independence is in question.
- **Absolute.** It is one bit for a pair of components. But whether two components can fail together depends on the fault: a residual check on the same machine is strong evidence against an error in the solver's algorithm, and no evidence against a defect in the BLAS both call. The owner: "independence is relative to a fault model, not an absolute property of two computational engines."

## 2. Proposed semantics

**2.1 Fault model.** Independence is always stated *against a fault model*: a set of fault classes from a registry. The **requester or governance** sets it. Components may **propose additional classes** (the model only widens); they **cannot narrow** the required coverage. An unregistered class cannot be evaluated and counts as a common cause.

**2.2 Fault-class registry (v1 proposal).** Each class names the dependency categories through which one fault could both corrupt a result and make the check accept it:

| Class | Kind | Dependency categories | Notes |
|---|---|---|---|
| `transient-hardware` | direct | shared state (process, input buffers), environment (host, power, thermal, radiation domain, overlapping in time) | **Not excluded on shared hardware**: transients propagate through shared state and correlated environment |
| `systematic-hardware` | direct | hardware design (ISA, processor model, microcode) | e.g. an arithmetic-unit design defect |
| `toolchain` | direct | OS and C library, interpreter, compiler | |
| `numeric-library` | direct | numerical libraries and their builds | |
| `shared-code` | direct | source both paths execute, by content hash | a renamed copy is still the same code |
| `producer-algorithm` | algorithmic | the producer's method | see 2.4 |
| `specification` | indirect | specifications both implement (contracts, sections, executable references) | |
| `assumption` | indirect | assumptions both rely on (floating-point semantics and mode, input correctness) | |
| `authorship` | indirect | authors, model family (and, for learned components, training data), declared lineage | |

**2.3 Relevance: direct and indirect.** A shared dependency counts against independence only for the classes it can cause. Direct causes lie on both execution paths. Indirect causes influence both without being on either path: shared specifications, assumptions and environment. Both are evaluated.

**2.4 Same hardware can be independent against algorithmic errors.** A check that tests a *defining property* of the result (a residual, an exact recompute) detects a wrong result whatever algorithm produced it, so it is independent of the producer for `producer-algorithm` by construction. That holds unless the check consumes artifacts the producer computed (an exported factorization, a seed, a re-execution), which carry the producer's computation into the check. Shared sub-computations are judged under `shared-code` and `numeric-library`, separately.

**2.5 Profiles are derived, never declared.** The runtime or transport derives each component's dependency profile from what actually runs: process, host and hardware, OS, interpreter, library builds, source hashes, specification references, assumptions, authorship. Descriptor statements can only **add** atoms (a declared shared lineage or specification counts against independence; nothing declared can remove a shared cause). A category that cannot be derived for both parties counts as shared.

**2.6 Evidence and derivation.**
- `modelled`: no shared cause found for the class. The dependency model may be incomplete.
- `measured`: a failure-correlation campaign for this pair and this class. The verifier saw N faulty outputs of the producer and missed k, and the upper confidence limit of the miss rate is below a stated threshold. The campaign records its **tested conditions**: both component versions, both hardware and OS signatures, the injected fault distribution and the workloads. It is evidence of **low failure correlation under those conditions**, not universal independence. Under other conditions it does not apply and the class falls back to `modelled`. Campaigns that retry, select or stop early follow the D34 / R-SELECT validity rules.
- `certified`: reserved (for example a formally verified checker whose trusted base shares nothing with the producer).

**2.7 Statement.** A verdict always names its fault model, who set it, and its derivation: "independent evidence against [F] at derivation d". It never states a bare "independent".

## 3. Proposed contract changes

- **`eca.verifier` §3:** replace the lineage test with section 2. Keep `implementation.lineage` as an informative field that only counts against independence. §5 ("what a verifier must publish") gains failure-correlation records per producer and fault class, each with its tested conditions.
- **`eca.req` §2.7:** `integrity` gains `fault_model: [classes]` (required coverage; absent means the governance default) and `independence_min_derivation` (default `measured`).
- **Outcome evidence:** `evidence.integrity.independent` becomes `{"value": bool, "fault_model": [...], "fault_model_source": "requester" | "governance", "proposed_by_components": [...], "derivation": ..., "per_class": {...}, "evidence": [M-ids]}`.
- **A fault-class registry**, versioned like the operation and method registries (`eca.xf` X-O5), extensible by minor revision.
- **`eca.engine`:** no change. Descriptors still say nothing about internals; profiles come from the runtime.

## 4. Unification: one fault-model-aware trust framework

The owner observed that "a fault-model-aware trust framework could serve verification, self-healing, computational accumulation and recursive evolution alike". The same three parts appear in all four: (a) a fault model set by the party bearing the risk, (b) dependency profiles derived from what runs, and (c) evidence of low failure correlation under stated conditions.

| Where | The question it asks | What the framework supplies |
|---|---|---|
| Verification (this proposal) | Is this check independent evidence about this result? | Per-class verdicts for a (producer, verifier) pair |
| Self-healing (wp1) | After ROLLBACK, "retry once, elsewhere": does a different core or page rule out the fault? Attribution is "a probability, not a verdict" (doc) | The re-run is a second execution whose independence from the first is relative to the fault class: a different core clears `systematic-hardware` only if the design differs, and `transient-hardware` only if no state is shared; it never clears `shared-code`. Quarantine decisions become per-class updates (audit G4) |
| Computational accumulation (D-wp1-25 to D-wp1-31) | Which devices may verify or substitute for which, across owners and trust levels? (D-wp1-28: four trust dimensions) | Diversity among heterogeneous devices is measurable; an old laptop with another ISA, OS and library clears classes an identical server cannot. Device trust dimensions and fault classes compose: trust in an owner is not independence of a device |
| Recursive evolution (Q2) | Is the verifier of a proposed contract change independent of its proposer? | The same derivation applied to sessions: they share a model family, so `authorship` is a common cause until a correlation campaign measures how often their reviews miss the same errors |

A single registry of fault classes and a single derivation then serve all four, instead of four ad-hoc notions of "independent" and "different".

## 5. What ref-impl has built

`implementation/eca/eca/verifiers/independence.py` (v2) implements sections 2.1–2.7 for in-process Python plug-ins, plus `diversity()`, which counts the classes without a common cause so that a policy can place a check where it is most diverse. There are 11 tests in `implementation/eca/tests/test_independence.py`, all passing [computed]. Among them:
- two plug-ins with different lineages, under the governance default: every class is a common cause; not independent;
- the same pair, with the requester's model {`producer-algorithm`} and a residual check: independent at `modelled`, not at `measured` without a campaign;
- a condition estimate built from the producer's exported factorization: not independent for `producer-algorithm`;
- transient faults reach both through the shared process and shared input buffers;
- hardware diversity: a different-architecture laptop clears 4 of 4 classes where an identical server clears fewer;
- evidence taken under other versions or hardware does not transfer.

**In ref-impl's outcomes (eca.req draft.1).** Draft.1's outcome can carry only a bare `integrity.independent` with no fault model. ref-impl therefore sets it to true only for the **governance default** (every registered class) at `measured`, which never happens in this prototype. A narrower verdict for the requester's model travels in the run report, with its fault model. This is stricter than draft.1's lineage test in every case: it never reports independence that draft.1 would not.

## 6. Open questions

| # | Question |
|---|---|
| I-1 | Completeness of derived profiles: dynamic imports, native extensions, firmware and microcode are partly invisible to a static import closure. Static closure over-approximates code paths (safe), but can miss non-Python dependencies (unsafe). |
| I-2 | Coverage of campaigns: a measured miss rate covers the injected fault distribution, not unknown faults. How is a campaign's fault distribution named and compared across campaigns? |
| I-3 | Learned components and sessions: do a shared base model and overlapping training data form one `authorship` atom or several? (The five sessions of this project share a model family.) |
| I-4 | Cost: campaigns per (producer, verifier, class) grow quadratically. Can evidence transfer across versions under stated change rules, and who decides? |
| I-5 | Redundant execution (`integrity.level = redundant`): pairwise derivation for k producers, and whether pairwise independence is enough. |
| I-6 | Who maintains the fault-class registry, and how a component's proposed class becomes registered (governance, Q1). |

## 7. Prior art to verify (Prior-art session)

All [unverified], recalled, not read in this session:
- Knight and Leveson (1986): independently developed versions failed coincidentally more often than independence predicts (N-version programming).
- Eckhardt and Lee (1985); Littlewood and Miller (1989): models of coincident failure of diverse software, including "forced diversity".
- Common-cause failure analysis and the beta-factor model (IEC 61508).
- Dissimilar software and hardware in avionics guidance (DO-178C, ARP4754A).
