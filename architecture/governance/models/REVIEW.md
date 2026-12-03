# Review of `eca.gov.authority` draft.1 and its encodings (2026-12-02)

**Sources.** Two blind encodings, a cross-check, and two adversarial reviews with different briefs, a *faithfulness* lens (is this the right model?) and a *toothless-check* lens (do the checks prove anything?). Cross-check: `CROSSCHECK.md`. All agents are the same model family as this session.

## 1. The encodings are faithful

| Config | States (Python = TLC) | Edges (Python = TLC) | Third encoding (reviewer's naive fixpoint) |
|---|---|---|---|
| C1 | 161,382 | 531,269 distinct | identical state and labelled-edge sets |
| C2 | 639,179 | 2,429,640 | identical |
| C3 | 237,963 | 866,846 | identical |
| C4 | 813 | 1,988 | identical |
| C5 | 8,142 | 18,103 | identical |
| C5a | 469 | 877 | identical |

Every mutant: identical graphs in both encodings and caught as the spec predicts [computed: `CROSSCHECK.md`]. The expected-failure traces replay as ordinary executions of the spec. Both blind encodings independently found the same spec defect at three versions (REVISE can leave a revoked version Deprecated with no adopted successor). Caveat from the reviewer: the third encoding shares two readings of the spec with the others, so a misreading common to all three would not show.

## 2. The model proves less than the spec claimed

Status words follow owner decision D24. Every finding below is **confirmed** (re-read against the spec by this session) and **not mitigated**: the fixes are planned for draft.2, the first task of the next milestone.

| Id | Finding | Consequence for what the spec claimed | Planned fix |
|---|---|---|---|
| FAITH-01, F6 | C2, C3 and C4 follow in one or two steps from the definitions (T0 gives every upper gate to the owner; T2 is bad by definition; entrenchment removes the only bad table from a menu of three) | The trilemma's "demonstration" in §7–§8 is an *illustration*, not evidence | Say "illustrates"; give each its one-line derivation; add C4′ (start from T1, owner absent) and a semantic entrenchment |
| FAITH-02 | The owner's authority over `gov` comes from the `gov` table itself (`own ∈ curTab[gov]`), so T0 is a cycle held by the owner as well as external | §8 classified the doc's table as option 3 only; in the model it is options 2 and 3 together. `graphs/authority-structures.json` has the same simplification | Reclassify; state that option 3 names who holds the root and is not an alternative to a cycle |
| FAITH-03 | Independence is decided from an authorship label | Contradicts D-ref-impl-01, which the spec cites: the declared-independence error this workstream flags in others, made in its own spec | `INDEP` as a parameter for a stated fault model, default ∅; derive it per class |
| FAITH-04, F2 | A sound verifier judges perfectly whoever wrote the candidate, so the independence guard and `needsExternal` protect no semantic property; S2 only restates the guard | The `selfverify` and `incumbent-relax` catches are tautological | Correlated blind spots: without independence, a sound judge may pass a bad candidate; a consequence property that the mutants break |
| FAITH-05 | `relax` is set by the proposer, and `needsExternal` trusts it | A proposer that mislabels a relaxing verifier cannot be expressed | Split true and declared relaxation |
| FAITH-06, F1 | Defect discovery has no actor and no false alarms; REVISE and Rollback change judges with no recorded actor, and S1 sees only adoption | Principle 12 is only partly encoded: `sys` rolling back a judge leaves no trace | Actor and false-alarm parameter on discovery; record who changes the judge in force; extend S1 |
| FAITH-07, F4 | Recover is satisfied by a system with no verifier left | "Recover holds" in C4 and C5a is satisfied by a broken system | Recover′ requiring a working verifier and a default in every layer |
| FAITH-08 | Trust revision follows verifier evidence, not the authority under which a version was adopted | Rolling back a bad governance table leaves the judges adopted under it in force | Record adoption provenance; revise on it |
| FAITH-09 | The model's own rules (lifecycle, independence test, REVISE) are fixed | Against principle 11, the model's meta-level is a frozen layer | State it; add a meta layer that carries at least the independence rule and the REVISE variant |
| F3 | Three trust guards are dead code at two versions; a revoked verifier judging is caught by nothing | The guards were never tested alone | S5 "live evidence is trusted" and mutant `verify-revoked-judge` |
| F5, FAITH-16 | At two versions, CanChange covers only the states before a layer's first proposal | Anti-freeze was checked only on a prefix | Targeted runs at three versions; state the limit |
| FAITH-10..15, F7..F14 | Minor and informational: owner self-verification unstated in the C1 row; undeclared extensions of `eca.meta`; trilemma edges should mean "may approve alone"; relax frozen at proposal time; no S4 mutant; the contract column of T0 checked by nothing; and others | Precision of the text | Fix in draft.2's text |

## 3. What still stands

- **The encodings** (§1), and the **three-version lifecycle gap**, found independently by both blind encoders and confirmed by the cross-check. It was carried into the `main` correction's limits and needs a fix in `eca.meta` (Formal's).
- **The transitive-revision result.** The `direct-revision` mutant is a real execution in which a contract stays in force on evidence from a verifier admitted by a defective one. That is the rule `trust/revise.py` implements and the real ledger exercises.
- **The trilemma corollary itself** (a finite rule set has a frozen rule, a cycle or an outside authority), which a reviewer confirmed for finite static graphs, with the edge definition tightened to "may approve alone".
- **What does not stand** is the claim that configurations C2–C4 *show* something the definitions did not already say. They illustrate it. The evidence for the trilemma's practical force is the prior art (`../prior-art/README.md`) and the project's own record, not this model.

## 4. For Q2

The faithfulness reviewer found in this session's model the same flaw this session had reported in Formal's `eca.verifier` §3: independence declared from a label. On the same day, a second reviewer had found it in this session's lifecycle text ("two independent encodings"). So twice in one day the session that reports on derived independence wrote declared independence into its own artifacts, and each time a second reader with a different brief caught it. That is a measured case for P2 of `../graphs/self-approval.md`: briefs written by someone other than the author, with an explicit adversarial lens.
