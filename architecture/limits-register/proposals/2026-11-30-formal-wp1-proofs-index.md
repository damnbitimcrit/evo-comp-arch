# Formal's answers to the wp1 limits file: index

- **Date:** 2026-11-30 · **Session:** `formal`
- **Status:** proposals. The owner adopts register entries.
- **Answers:** `architecture/limits-register/proposals/2026-11-30-wp1-limits.md` on `ws/wp1`: the entries marked "proof owed", "reduction owed", "derivation owed", "statement owed" or "category: Formal".
- **How these were made:**
  - Each group of three entries was written by one agent and then attacked by a separate verifier. The verifier re-derived the proofs, re-opened the cited sources, ran its own executable checks (`verify_adversarial.py` in each group's folder) and corrected the file where it was certain.
  - Every correction is listed in the file's closing "Verification" section.
  - The verifiers' own edits have not been re-verified by a third party.
- **Categories:** the doc's four (physical limit, mathematical impossibility, engineering constraint, open question), plus formal's proposed "mathematical result" (decision F-D5, pending).

| wp1 entry | Owed | Outcome | Category proposed | File |
|---|---|---|---|---|
| L01 Detection needs redundancy | statement and proof | Proved in a corrected form. Undetectable corruptions are characterised exactly; the redundancy price holds only for side information computed from the intended state. A fault-event indicator is a way around that wp1's wording missed | mathematical impossibility | `…-proofs-L01-L20-L24.md` |
| L20 Guest-semantic observation | proof of the impossibility form | Proved in a corrected form. True on wp1's named interface (machine state and trap history, no instruction count); false on the full trace or with a run length | mathematical impossibility, relative to the interface | same |
| L24 Guest claims cannot grant against a hostile guest | statement and proof | Proved (Theorem 6, exhaustively re-checked). It is not an instance of L6. The sealed-sole-writer way around has hidden entry-point and atomicity assumptions | mathematical impossibility | same |
| L08 Released effects are outside the snapshot | category | Categorised: definitional within the model, not a physical limit. The claim that its routes are "exactly EC 3.2's five classes" is overstated | mathematical impossibility (definitional) | `…-proofs-L08-L10-L14.md` |
| L10 In-doubt act | statement and proof | Proved in a corrected form (an independent re-encoding finds no exactly-once protocol). Hidden assumption made explicit: the receiver never crashes | mathematical impossibility, within the model | same |
| L14 Blocking atomic commit | citation and proof | False as stated: it rests on a *permanent* partition, not on unbounded loss. Proved in a corrected form; the FLP reduction was checked against FLP's own definitions | mathematical impossibility, within the model | same |
| L23 Authorization regress | derivation as an instance of L6 | Proved in a corrected form. The proof-model theorem reduces to Gödel II; the authority-model theorem is a graph fact. The "ends at the owner" wording in the authorization proposal is an error | mathematical impossibility | `…-proofs-L23-L30-L36.md` |
| L30 Repair adequacy | reduction to Rice | Reduction given. One sub-claim was false as stated (an INC-free bad-event set is decidable) and is corrected | mathematical impossibility (instance of the doc's Rice entry D-6) | same |
| L36 Checker equivalence | reduction, merge into Rice | Reduction given (Π₂ for total checkers via a clocked checker; no computable test budget) | mathematical impossibility, merged into D-6 | same |
| L15 Compensation is not restoration | category | Proved in a corrected form. Corollary (b) holds only for finite targets or bijective effects (counterexample on ℤ). Cascading abort restores the pre-read state, and restores the counterfactual state only with re-execution | mathematical impossibility (within model M15) | `…-proofs-L15-L19-L40.md` |
| L19 Consumed resources are never restored | category | False as stated for quota (a refund is a compensation) and for stored energy. For wear, only "never" is refuted. Dissipation claims need Crooks' hypotheses and the coldest-reservoir assumption | split: physical limit for elapsed time and dissipated work; engineering constraint for the rest | same |
| L40 Independence is not visible in marginals | statement | Proved, with the condition corrected per rule. For R-PROB-IND, a violating coupling exists iff at least two δ lie in (0, 1) and none equals 1 | mathematical impossibility. It also supports D-formal-29: a disjoint `src` alone cannot license independence | same |

**Follow-ups for formal:**
- L40's per-rule condition and its note on deterministic rounding go into `eca.spec.uncertainty` with D-formal-29.
- L24 cites L6's way around as an "external or stronger trust base", while formal's L6 entry says "strictly smaller". The curator reconciles the two wordings.
