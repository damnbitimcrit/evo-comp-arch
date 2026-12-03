# Proposed doc edits from the Recursive evolution workstream (milestone 1)

- **Date:** 2026-12-02 · **Session:** `recursive-evolution` · **Branch:** `ws/recursive-evolution`
- **Against:** the design doc export the owner attached (Markdown and PDF; the PDF was generated 2026-11-30 01:09 UTC, which fits revision 63). The live doc refuses this session, so the revision is unconfirmed; each edit quotes the text it changes.
- **Status:** proposals. The owner accepts or rejects each one; the lead lays accepted ones into the doc (owner decision D08).

Each edit says what the doc says, what was found, and the replacement text.

## E1. "Who may change what": split the top row and name the authority for the table itself

**Doc says:** one row, "Verification and governance | Separate, higher-authority approval".

**Found:** verifiers and governance rules are different artifacts, and the table does not say who may change the table. Of 66 real Generation 1 and 2 proposals catalogued by this workstream, 43 are at this layer [computed over reader labels: `architecture/governance/notes/reader-reports-2026-12-02/README.md`]. The top row is the busiest, not the slowest.

**Replace the table's last row with:**

| Layer | Evolution authority |
|---|---|
| Verification (verifiers, their oracles, thresholds and test data) | A change that makes a verifier stricter, shown mechanically to accept a subset of what it accepted: the verifier in force, recorded. Any other change: separate, higher-authority approval |
| Governance (this table, the lifecycle gates, the approval rules) | Separate, higher-authority approval, today the owner |

**And add after the table:** "Approval names the content approved, and installation is done by something the changed component cannot modify. Otherwise a faulty component bypasses the approval (Formal's Theorem 23.1(d))."

## E2. Principle 12: say what protects it

**Doc says:** "The system never unilaterally changes the mechanisms that judge its own proposals; those mechanisms evolve through a separate, higher-authority process."

**Found** [computed: `architecture/governance/models/`, configurations C2 and C3]: if the higher authority can err, it can adopt a governance table that hands the judges to the system, after which the system does change its own judges, in six steps. Principle 12 holds in every reachable state only if the higher authority does not err (C1) or if principle 12 is made unamendable (C3), which is a frozen rule.

**Add after the principle:** "This principle is protected by the higher authority's judgment, not by entrenchment. Whether to entrench it, at the price of one rule that cannot change, is an open decision."

## E3. Research workstream: the Gödel II sentence

**Doc says:** "Gödel's second incompleteness theorem, which suggests a verifier cannot fully certify itself, so some judgment must come from outside the system being judged."

**Found:** the Prior-art session's NEW-F13F14-01 (`ws/prior-art` @ `1fd8b0c`) and Formal's Theorem 23.2 (`ws/formal` @ `09f4922`) give the precise result and its derivation. This workstream adds its scope for ECA (`architecture/governance/notes/godel-lob.md`): ECA's present verifiers are decidable checks and statistics, which these theorems do not bind. An independent re-check of Prior-art's record by this session (2026-12-02) found its statement correct and added one qualification, now in the text below: the theorems concern consistency and soundness stated with a standard provability predicate; with a Rosser-style predicate a system can "prove" its own consistency (SEP, Gödel's Incompleteness Theorems, §3.1, rev. 2025-10-08).

**Replace with:** "A consistent, effectively axiomatized system that contains enough arithmetic cannot prove its own consistency (Gödel II), and proves its own soundness statement 'if A is provable, then A' exactly for the sentences it already proves (Löb), when both are stated with the standard provability predicate. So a verifier whose approval is a proof in its own logic cannot certify a successor at least as strong as itself. Such a successor needs a separate checker with a small trusted core, or a proof, checked by the current verifier, that it accepts nothing the current one rejects. These results bind formal proofs only. Most of ECA's verifiers are decidable checks or statistical evidence; for them, the corresponding limit is that every finite approval structure rests on a root it cannot certify from inside (Formal's Theorem 23.1)."

## E4. Research workstream: the Nomic and Tezos sentence

**Doc says:** "Nomic, a game whose rules for changing rules are themselves changeable, with harder thresholds for deeper rules. Self-amending blockchains such as Tezos, whose amendment process can amend itself."

**Found:** Prior-art's NEW-F13F14-03: in Nomic, Tezos and DAO constitutions, the higher tier is the same electorate under a stricter rule, and that rule can be relaxed by the process it constrains. This workstream's prior-art clusters (pending their independent source check) add cases where a separate authority was neutralized or entrenched itself (`architecture/governance/prior-art/`).

**Add:** "In these precedents the higher tier is the same body under a stricter rule, not a separate authority, and the stricter rule has been relaxed by the process it constrains. Square 0's separate authority needs a mechanism these precedents do not supply."

## E5. Lifecycle: rollback past a revoked intermediate version

**Doc says:** the lifecycle diagram (PDF p. 13) has no way back from Adopted; Formal's `eca.meta` adds rollback, undeprecate and acceptance revocation, and the owner's `ARCHITECTURE.md` on `main` adds rollback.

**Found** [computed: `models/authority_explore.py`, exploratory run with three versions]: when a verifier is found defective and both the current and the previous version rest on its approval, the safe target is an older version. Rolling back to it leaves the skipped version Deprecated with no adopted successor, which `eca.meta`'s rule M6 forbids. The rules for trust revision need a lifecycle step the doc and `eca.meta` do not have.

**Proposed:** handled in `eca.meta` (Formal's contract), not in the doc text: "M6 applies to versions still accepted for new work. A Deprecated version whose acceptance is revoked needs no adopted successor." The doc's diagram note would then read: "Rollback may skip versions whose acceptance has been revoked."

## E6. Open decision 14: record what the evidence says about the owner's load

**Doc says:** "Owner plus an independent verifier from version 1; a published process before third-party engines plug in; policy-governed autonomous adoption as the long-term aim."

**Add to the starting position:** "Measured so far: most proposed changes are to verification and governance rules, which only the owner approves; and no verifier in the project has yet been shown independent of the proposers (same model family, shared prompts and inputs). Autonomous adoption for contracts presupposes both a lower owner load at that layer and measured verifier independence (`architecture/governance/graphs/self-approval.md`)."
