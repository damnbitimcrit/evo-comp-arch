# Partial adoption: when the adopted change is not the verified change

**Status:** research note, 2026-12-02, requested by the owner: "Investigate partial adoption of verified proposals as a governance failure mode. Verification evidence must correspond to the actual change being adopted, not merely the original proposal." It rests on the project's own record, on computation, and on nine source-checked precedents (§6; `../prior-art/ledger.md`, cluster `partial`).

**Finding.** A verified bundle's evidence does not transfer to its parts. On the project's own lifecycle correction, 16 of the 64 ways to adopt part of a checked six-part change break an invariant that the whole keeps, and `main` adopted one of the 16 [computed: `../models/partial_adoption.py`, two encodings agreeing on all 64]. Partial adoption is one of six ways the adopted content can diverge from the verified content, and the project's record shows at least one real instance of each. The defence that covers all six is the same: verification names the exact content, base and configuration it checked, and adoption is admitted only on a match, checked on the adopted artifact itself.

## 1. Why a part of a verified whole is unverified

Safety properties of a change are properties of the whole change. A bundle often contains a part that is dangerous alone and a part that makes it safe: here, a rollback arrow (dangerous alone) and the same-step return of the predecessor (which makes it safe). A verifier that checks the bundle certifies the conjunction, not each part. Nothing in the evidence says which parts can stand alone.

The lifecycle case measures this [computed]:

| Subsets of the six-part correction | Count |
|---|---|
| Adopt rollback (R) without the same-step return (U): break M5 and M6 | 16 of 64 |
| Keep every invariant | 48 of 64 |
| Keep every invariant **and** make all four required situations reachable | 4 of 64 |
| `main` today | {R}: fails M5 and M6 in six steps |

So a subset can fail in two different ways: it can break a safety invariant (16 subsets), or it can stay safe while losing what the change was for (44 of the 48 safe subsets cannot express at least one situation the doc requires). Neither is visible from the bundle's evidence.

## 2. Six ways adopted content diverges from verified content

| Mode | What differs | Instance in this project | Evidence |
|---|---|---|---|
| **Subset** | Part of a verified bundle is adopted | `main`'s lifecycle (`f2a1b54`) took Formal's rollback arrow without the same-step return and the retirement condition | [computed] `lifecycle-correction/` |
| **Superset** | The adopted change includes things that were not approved | The commit implementing the owner-approved "numbering correction" (D-wp1-30, `2429498`) also deleted the register rules "Quote the owner" and "Don't rewrite history" | [source] `git show 2429498` on `ws/wp1` |
| **Modification after approval** | The artifact changed after its check | The trit5 library's code 246 was changed after its independent verification; the verifier's records describe the earlier library (`wp1.md`). wp1's reviewers edited the files they had approved; Formal's proof verifiers edited the files they verified, and "the verifiers' own edits have not been re-verified" | [source] `wp1.md`; `ws/formal` proofs index line 9 |
| **Substitution** | A different artifact under the same name | [Details of an unresolved upstream issue are kept in the project's private repository.] The TLA+ tools URL Formal pinned now serves a different TLC build | [measured] this session's log |
| **Context shift** | Same artifact, verified in one configuration, used in another | The reason for owner decision D19: Gate 1 results are valid only at the shipped configuration | [source] D19 on `ws/wp1` |
| **Stale base** | The change was verified against one base and applied to another | The governing text: sessions check against an export whose revision is not recorded, while the owner edits `main` and the doc directly (`recursive-evolution.md`, first entry) | [source] |

The modes compose. A reviewer who edits a file and then approves it commits a modification after approval and a self-approval in one act (`../graphs/self-approval.md`, pattern 3).

## 3. Rule 7 and what enforces it

The lifecycle text proposed for `main` adds rule 7: **the version adopted is the version verified. Adopting part of a verified change, or a modified one, makes a new version, which is verified as adopted.** Each mode above needs one binding:

| Mode | Binding that catches it | In the correction package |
|---|---|---|
| Subset, superset, modification | The approval names a content hash; adoption checks the adopted artifact's hash | `check_lifecycle_section.py --expect-sha256` on the edited `ARCHITECTURE.md` |
| Subset, superset (when no hash was approved) | Verify the adopted artifact itself, not a description of it: derive what it contains from it | The checker parses the adopted diagram, maps every arrow, fails on any arrow the model does not cover, and model-checks exactly what it found |
| Substitution | The approval names the verifier's and the tool's hashes | The prompt pins the checker's and Formal's explorer's SHA-256 |
| Context shift | The approval names the configuration (D19's shipped-configuration rule) | Not applicable to a text change |
| Stale base | The approval names the base it was checked against; adoption first checks the base | The Codex prompt's step 3: if `main`'s section no longer has SHA-256 `1233ec42…`, stop |

**When can verification carry over?** Rule 7 as written would make every trivial change re-verify. Carry-over is safe only where a prior check covers the new content:
- a **pre-verified decomposition**: the subset table in §1 now verifies all 64 subsets of this correction, so adopting any of the 48 safe ones is adopting verified content, provided its row is cited;
- a **mechanical equivalence** that the verifier's version accepts (for example, a re-wrap of text the checker hashes after normalization; this checker normalizes only trailing blank lines, deliberately);
- a declarative carry-over rule evaluated mechanically, as Gerrit's `copyCondition` does (§6).

Anything else is a new version and goes back to Proposed.

## 4. How this enters the models

- `authority-model.md` treats a version's content as atomic. Draft.2 adds a component structure: a candidate is a set of parts; verification records the parts it checked; `Adopt` may adopt a subset; a new safety property says an adopted version's parts equal its verified parts. A mutant that lets `Adopt` take a subset must be caught. (Pending the cross-check of draft.1, to avoid editing a model under check.)
- `trust/revise.py` already treats a judge's evidence as covering a named artifact. A ledger entry should carry the artifact's content hash, so that an approval of one hash is never read as an approval of another.
- The simulator design (`../sim/DESIGN.md`) gets an experiment: proposers that bundle a dangerous part with its safeguard, adopters that cherry-pick, and the damage with and without content-hash binding.

## 5. For the owner

The highest authority is the one place where no gate re-runs the checker, so partial adoption is most likely at the top: an owner who takes the useful part of a proposal is doing what owners naturally do. Two cheap habits remove most of the risk without slowing the owner down:
1. Adopt by hash: when a session proposes a change, it gives the content hash and a check that runs on the adopted file; the owner (or Codex, for the owner) runs the check after editing.
2. Ask for a decomposition before cherry-picking: a session can say which parts of its proposal stand alone (as the 64-row table does here) before the owner picks.

## 6. Precedents

Nine precedents, each from primary sources and source-checked by a second agent (`../prior-art/ledger.md`, cluster `partial`; 8 of 9 fully agreed). Rule 7 is not new; it has near-verbatim forms in four places.

| Precedent | What is bound to what | What it says about partial adoption | Ledger |
|---|---|---|---|
| **SLSA v1.2 Source track** | An approval to "the final revision submitted", for a named context (repository and branch) | States rule 7 almost word for word ("Final revision approved"). Names the failure as **"commit graph attacks"**: commits X+Y reviewed together as a net-zero change while X alone is malicious; the fix is one commit per review, or the full process for each part | partial-08 |
| ***Clinton v. City of New York*, 524 U.S. 417 (1998)** | Enactment binds every approver to one exact text | A bill with parts cancelled after passage is "a different law—one whose text was not voted on" (at 448). The adopter who cancels parts is writing an unapproved version: the owner's position when taking the useful part of a proposal | partial-05 |
| **Severability doctrine** | Which parts of an approved whole stand alone, decided by an independent body after one part fails, under a two-part test | Separates the forbidden act (the adopter choosing parts) from the permitted one (an independent judge deciding what survives). The two tests match §1's two failure kinds: "fully operative" is the invariants; "what the legislature would have enacted" is the function | partial-06 |
| **Gerrit Code Review** | Each vote to one patch set (one commit) | A new patch set voids the vote unless a declarative predicate (`copyCondition`, e.g. trivial rebase, no code change) matches. The cherry-pick submit strategy is partial adoption: it can land one change of a reviewed stack | partial-01, partial-02 |
| **GitHub rulesets** | An approval to "the state of the diff at the point when a pull request is approved" | Dismisses stale approvals when the diff or merge base changes (content rule). "Approval of the most recent reviewable push" is a separation-of-duties rule instead, and lets approval of older content stand | partial-03 |
| **IETF Final Review (formerly AUTH48)** | Approval of a specific Internet-Draft version | Edits after approval are classified: editorial passes with author approval; beyond editorial, which explicitly includes "deletion of text", goes back to the approving body | partial-04 |
| **Bishop and Dilger 1996** (time of check to time of use) | A check on a name versus a check on an object | An approval that names a proposal is a path name; one that names a content hash is a file descriptor. Rule 7 needs the object binding and no window between check and use | partial-07 |
| **in-toto and SLSA provenance** | An attestation to the artifact's digest | Content binding is standard practice in supply-chain provenance | partial-08 |
| **Tornado Cash, May 2023** | A vote on an address; execution re-resolved the address to new code | The governance form of the time-of-check-to-time-of-use flaw. *Partly*: the attack mechanics rest on a secondary write-up | partial-09 |

**Reading for ECA** [reasoned]. The precedents converge on three rules, all of which `lifecycle-correction/` now applies to one text: bind the approval to content (SLSA, GitHub, in-toto); classify any change after approval, and send everything beyond a mechanically defined trivial class back to the approver (Gerrit, IETF); and never let the adopter decide alone which parts stand (*Clinton*, severability). The last one is the owner's own position: an owner who wants part of a proposal asks for that part to be verified, as the 64-row table does for the lifecycle.
