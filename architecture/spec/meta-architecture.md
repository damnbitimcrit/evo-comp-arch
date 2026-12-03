# ECA meta-architecture: contract lifecycle

| | |
|---|---|
| **Identifier** | `eca.meta` |
| **Version** | 1.0.0-draft.3 (see [Changelog](#changelog)) |
| **Lifecycle status** | Experimental (draft). The meta-architecture follows its own lifecycle (doc: "The meta-architecture is itself versioned and changes through the same lifecycle"). Only the owner adopts |
| **Checked with** | **TLA+/TLC** ([`tla/Lifecycle.tla`](tla/Lifecycle.tla)) and an exhaustive explicit-state explorer in Python ([`lifecycle/explore_lifecycle.py`](lifecycle/explore_lifecycle.py)) |
| **Used by** | The Recursive evolution workstream (`architecture/governance/`), which owns the authority and governance model built on these states |
| **Answers** | Doc: How contracts evolve (lifecycle diagram, mechanisms table), Who may change what. Audit C11 (archival readability vs acceptance), C9 |

## 0. What this fixes and what it leaves free

**Fixes:** the states a version of any contract, verifier or governance rule can be in; the allowed transitions and their gates; and two properties that are deliberately kept apart:
- **readability**, whether old data can still be decoded;
- **acceptance**, whether new work may use a version.

**Leaves free:** who exercises each gate's authority (the governance model), the criteria inside each gate, and timelines.

## 1. States

The doc's diagram is captioned "five states" but draws six. Rejected is a state too.

| State | Meaning |
|---|---|
| **Proposed** | Written, with its evidence. Has never run on real work |
| **Experimental** | Passed independent verification. Runs beside the current version (shadow, then small slices). Its outputs are not the default |
| **Adopted** | The default for new work. Reversible |
| **Deprecated** | A successor is adopted. Use is announced as ending and is measured |
| **Retired** | No dependent remains without an adapter. Its specification and a reference adapter stay published |
| **Rejected** | Failed or was outperformed. Kept on record with its evidence |

## 2. Transitions

| Transition | From → To | Gate | In the doc's diagram? |
|---|---|---|---|
| verify-pass | Proposed → Experimental | Independent verification by a lineage other than the proposer's (`eca.verifier` §3) | Yes |
| **verify-fail** | Proposed → Rejected | Verification fails, or the proposer withdraws | **No** (added) |
| abandon | Experimental → Rejected | Fails, or is outperformed | Yes |
| adopt | Experimental → Adopted | Staged, reversible rollout, approved at the layer's authority (§4) | Yes |
| *extend* | Adopted → Adopted | Compatible extension (a minor version) | Yes (self-loop) |
| **rollback** | Adopted → Experimental | Adoption reversed during or after rollout | **No** (the doc says Adopted is "Reversible" but draws no way back) |
| deprecate | Adopted → Deprecated | A successor is adopted | Yes |
| **undeprecate** | Deprecated → Adopted | The successor's adoption is rolled back. MUST happen in the same step as that rollback | **No** (added) |
| retire | Deprecated → Retired | No live, dormant or archived dependent without an adapter, **and** the successor is Adopted | Partly. The doc gives only the first condition |

Retired and Rejected are terminal. A revised proposal is a new version, not a transition back.

**Precedents** `[source; read 2026-11-30, see evidence/reports/2026-11-30-formal-1-citations.json, cluster G]`:
- **PEP 1** has Draft → Rejected, Withdrawn and Deferred, and Provisional → Rejected or Withdrawn, so failed proposals stay on record. Its Final → Superseded corresponds to Deprecated here, and Provisional to Experimental.
- **RFC 2026's "Historic" status** keeps obsolete specifications published. The RFC series is archival (§2.1), which corresponds to rule M2.
- **Kubernetes' deprecation policy** never removes a GA API within a major version (Rule #4a), which corresponds to M4 and M6.

None of them separates "readable" from "accepted for new work" as an explicit, revocable policy. Rule M3 adds that.

## 3. Rules

- **M1 (one gate per step).** No transition skips a state. In particular, Proposed → Adopted is impossible, so every adopted version has run as Experimental beside its predecessor.
- **M2 (archival readability).** A version that has ever reached Experimental stays decodable forever, whatever its later state, including Retired and Rejected. A Rejected version may have produced experimental data that is still evidence.
- **M3 (acceptance is a separate, revocable policy).** Whether new work may *use* a version is a policy, evaluated per context (commit-critical or exploratory, for example). It is not the lifecycle state.
  - Acceptance for a version that is Adopted or Deprecated can be **revoked** without changing its state, for example after a flaw is found and before any successor exists.
  - Revocation never affects readability.

  This is audit C11's "Archived versions stay decodable forever; accepting them for new work is a policy that can be revoked." In `eca.xf` it is §9.
- **M4 (measured retirement).** Retire only with zero dependents lacking an adapter (doc: Measured retirement).
- **M5 (a default exists).** While any version of a contract is Adopted, exactly one Adopted version is the default for new work.
- **M6 (deprecation needs a successor).** A Deprecated version always has an Adopted successor. A rollback of the successor therefore un-deprecates the predecessor in the same step.

The explorer found M6 missing. With only the doc's gates, the following sequence is possible:

`adopt(v1) → adopt(v2) → deprecate(v1) → rollback(v2) → retire(v1)`

It ends with no usable version at all. The trace is in §5.

## 4. Authority

The doc's "Who may change what" table assigns the authority that exercises the gates of §2:

| Layer | Authority for verify-pass and adopt | Note |
|---|---|---|
| Computational engines | Autonomous optimization | The engine descriptor's `measured` evidence is the gate |
| Computational policies | Autonomous, within verified boundaries | — |
| Architectural contracts | Independent verification and controlled adoption. **Until that is earned, the owner approves** (doc; open decision 14) | — |
| Verification and governance | Separate, higher-authority approval | The system never changes the mechanisms that judge its own proposals (doc, foundational rule 12) |

The independence in verify-pass is the same lineage test as `eca.verifier` §3. That test is a minimum, not a sufficient condition. The research log's Q2 entries record why: sessions running the same model family share more than code lineage.

## 5. Results

**Command:**

```bash
python3 architecture/spec/lifecycle/explore_lifecycle.py
```

Measurement-log record `M-formal-0043`.

The model is one contract with versions v1 and its successor v2. Each version carries its lifecycle state, whether it has ever run, whether its acceptance is revoked, and 0–2 dependents.

| Model | Result |
|---|---|
| §2–§3 transitions and rules | 508 reachable states; M2, M4, M5 and M6 hold in all of them |
| The doc's diagram alone, with no revocation | 121 states. Four situations the doc's own text requires are **not expressible**: revoking a flawed version that has no successor (C11); rejecting a failed proposal; reversing an adoption; v1 becoming the default again after v2 is rolled back |
| Mutant `retire-with-dependents` | Caught: M4 |
| Mutant `unread-retired` (a retired version stops being readable) | Caught: M2 |
| Mutant `no-atomic-undeprecate` | Caught: M6, via `adopt(v1) → adopt(v2) → deprecate(v1) → rollback(v2)` |
| Mutant `doc-gates-only` (the doc's retirement gate, with no undeprecate) | Caught: M6, same trace |

**TLC re-check (draft.3; `M-formal-0076`, `M-formal-0077`):**
- The full model has 1,408 states. It is larger than the Python explorer's 508 because a ghost variable records rollbacks; M2, M4, M5 and M6 hold in every state.
- The doc-diagram model has exactly 121 states, as in the Python explorer.
- Each of the four required situations is shown reachable in the full model by a TLC witness trace, and unreachable under the doc's diagram alone:
  - `VerifyPass → Adopt → Revoke`;
  - `VerifyFail`;
  - `VerifyPass → Adopt → Rollback`;
  - `VerifyPass → Adopt → VerifyPass → Adopt → Rollback`.
- All four mutants are caught.

## 6. On the wire, and in this repository

- **Wire labels.** A version label `draft.N` (`eca.xf` §8.1) is a Proposed or Experimental version. The empty label is an Adopted version. Deprecation, retirement and revocation are not on the wire. They are local acceptance policy (M3), so a reader never refuses to *decode* data because of them.
- **Repository.** `architecture/contracts/README.md` records each contract's current revision and state, and each contract's `CHANGELOG.md` records its history.

**A discrepancy to settle.** This workstream's instructions say its drafts carry the doc's *Experimental* status. By §2, a version is Experimental only after passing independent verification by another lineage. These drafts have had a partial check: blind implementations and reviews by agents of the same model family. They have had no owner-approved verification. By the doc's own diagram they are **Proposed**. The report asks the owner to choose (decision F-D3).

## Changelog

| Version | Date | Change |
|---|---|---|
| 1.0.0-draft.1 | 2026-11-30 | First draft: six states, nine transitions, rules M1–M6, explorer and four mutants. |
| 1.0.0-draft.2 | 2026-11-30 | Precedents added from checked sources (PEP 1, RFC 2026 and RFC 6410, Kubernetes deprecation policy). No change to states, transitions or rules. |
| 1.0.0-draft.3 | 2026-11-30 | Re-checked with TLA+/TLC (§5). No change to states, transitions or rules. |
