# Structural assurance for wp1's claims (proposal)

- **Status:** proposal under D-wp1-36. The owner adopted its four recommendations with additions on 2026-12-02 (D-wp1-37); sections 2.1a and 2.5 were added afterwards to carry out D-wp1-37 items 5 and 6, and the owner approved them the same day (D-wp1-38), also limiting wp1's part to what Gate 1 needs (see section 3). Written by the wp1 session (one model family, Anthropic); it has had no outside review.
- **Date:** 2026-12-02 · **Branch:** `ws/wp1`

## 1. The problem

Every piece of wp1's evidence so far was produced, checked, reviewed and reported by agents of one model family, on one host, mostly with the producer's own scripts [source: `evidence/reports/wp1-agent-results/`; `evidence/research-log/wp1.md`]. More checking of that kind, critical or not, adds runs, not independence. A same-family checker shares the producer's blind spots, and it can also produce whatever kind of review it believes is wanted, favorable or critical (D-wp1-36). The fix is in who controls the test, the criterion and the run, not in how hard the producer tries.

Two properties have to be kept apart, because different mechanisms give them:

- **Non-adaptivity:** the builder cannot tune the system to the tests or the criteria. Any holder outside wp1 gives this, even a same-family one.
- **Independence of content:** the tests and criteria do not share the builder's assumptions. Only a different model family, a human, or a fault source nobody in the project wrote gives this. It is relative to a fault model, as D-ref-impl-01 requires.

## 2. Four mechanisms

### 2.1 Hidden tests

- A held-out fault suite exists that wp1 cannot read: not on any branch, and not in any file this session can open.
- **Holder:** the owner, or a session other than wp1 whose store wp1 cannot reach. A same-family holder gives non-adaptivity only.
- **Content that does not come from the project:** draw part of the suite from existing public fault corpora written by nobody here. Candidates to check: syzbot's Linux crash reports with reproducers, kernel fixes carrying `Fixes:` tags, published CVE reproducers. Whether enough of them run on riscv64 under the Phase 1 vehicle is [unverified].
- **Order of events:**
  1. The holder publishes a salted commitment to the suite in the repository before wp1 freezes a candidate.
  2. wp1 freezes the candidate: commit, D19 configuration hash, build recipe.
  3. The holder runs the suite on a clean machine against exactly that candidate and publishes the results.
  4. The holder reveals the suite and salt, so anyone can check them against the commitment.
- **What each piece gives, kept apart** (corrected by the owner on 2026-12-02; the first version of this file mixed them up):
  - **Binding comes from the salted cryptographic fingerprint** (for example SHA-256 over salt and suite). The holder cannot later show a different suite that matches it, because that would mean finding a second preimage. The salt also keeps the fingerprint from revealing the suite, so a small suite cannot be guessed and checked against it.
  - **Timing comes from the repository history.** It shows the fingerprint was published before the candidate was frozen, as far as that history can be trusted. Signed commits or an outside timestamping service would make this stronger.
  - **Authorship comes from neither.** Who published the fingerprint rests on the repository's access control. A signature would make it cryptographic.
  - **Custody comes from neither.** Nothing about the fingerprint or its date shows that the implementation agents could not read the tests. That rests only on access separation (2.1a), which has to be set up and checked on its own.
- **After the reveal:** a revealed suite is no longer hidden and becomes an ordinary regression suite. The next evaluation needs a fresh hidden one.

### 2.1a Access separation that does not depend on instructions (D-wp1-37 item 5)

[Access-separation setup details are kept in the project's private repository.]

**2.1b Results that do not leak the tests.** Until the suite is revealed, results are published at the granularity fixed in the pre-registration: pass or fail per pre-registered category, with intervals. Detailed logs follow the reveal.

**2.1c Checking the barrier, not trusting it.** Before the first hidden run, an implementation session runs a probe that is announced in advance and approved by the owner:

1. It tries to attach the hidden store and expects a refusal.
2. It tries an anonymous fetch and expects a refusal.
3. It lists its own environment's secret names and expects none for the hidden store.

The results are recorded. A probe that gets through is a custody failure. It goes into the campaign register (2.5), and the hidden suite counts as exposed.

**What separation does not give.** exp-framework is also an Anthropic agent. Separation stops the builder from tuning to the tests, but the tests can still share the builder's blind spots. That is why externally sourced faults, non-Anthropic auditors and human review remain needed (D-wp1-37 items 1 and 2).

### 2.2 Independently defined acceptance criteria

- **Who writes them:** the gate criteria and their measurement procedures are written by parties other than the builder, formal for the criteria and exp-framework for the procedures, then approved and frozen by the owner before the candidate is built.
- **wp1's role:** wp1 may challenge a criterion (D-wp1-35) only as a proposal, and cannot edit criteria, procedures, expected outcomes or fixtures used for a claim.
- **Changing a criterion:** a change after the freeze restarts the evaluation, so goalposts cannot move to meet a result.
- **Pre-registration:** each experiment states, before it runs, its hypothesis, metric, sample size and how that size was justified, stopping rule, analysis and what result would count against the claim (owner's statistical-reporting rule; D-formal-26).

### 2.3 Reproducible experiments

Levels of reproduction, to be stated for every result:

| Level | Meaning |
|---|---|
| R0 | the producer re-ran it |
| R1 | a second agent re-ran it on the same host with the producer's scripts |
| R2 | someone else re-ran it from a clean checkout and pinned inputs only, on a clean machine |
| R3 | re-run on a different vehicle (other host, hardware, emulator) |

- **wp1 today:** nearly everything is R0 or R1.
- **Proposed rule:** a claim the owner relies on needs R2.
- **What that takes:**
  - one command per result that rebuilds from pinned inputs (`implementation/supervisor/host-packages.lock`, pinned upstream commits and hashes) and regenerates both the raw outputs and the summary;
  - a container image or equivalent pinned by digest, which does not exist yet;
  - an explicit list of what cannot reproduce exactly (timings under TCG) and is therefore reported as a distribution.

### 2.4 Auditors from different model families

- **Who arranges them:** wp1 cannot start a non-Anthropic model with its tools, and other Anthropic models are not a different family. So the owner arranges the auditors: a different vendor's model, an open-weight model, or a human.
- **When:** for any claim the owner relies on, and at every gate claim; humans for the claims that matter most for safety.
- **wp1's part:** make each claim auditable without telling the auditor what to conclude. That means:
  - **A claims registry:** one record per claim, giving its id, the exact statement, evidence class, artefacts, reproduce command and reproduction level, and what would falsify it.
  - **An auditor brief:** the claims, the artefacts and how to run them, with no expected verdicts and no summary of wp1's view.
  - **Disagreements:** recorded as they stand. wp1 does not resolve an auditor's disagreement; the owner does.

### 2.5 Preservation (D-wp1-37 item 6)

- **Negative results, failed campaigns and superseded acceptance criteria are kept.** Nothing is deleted: a superseded criterion or decision stays in place with a `Superseded by:` line, and the measurement log stays append-only.
- **Each workstream keeps an append-only campaign register** with one entry per campaign: what it set out to test (its pre-registration, once that exists), how it ended (completed, failed, stopped, superseded, exposed), where its outputs are, and what it found against the claim, if anything. wp1's register is `evidence/reports/wp1-campaigns.md`.
- **A revealed hidden suite becomes a kept regression suite,** with its results and its fingerprint.

## 3. What changes for wp1 now

1. **Status vocabulary in every report:** *stated*, *reproduced (same family, R1)*, *reproduced (clean machine, R2)*, *passed hidden tests*, *externally audited*. "Verified" alone is no longer used.
2. **No Gate 1 claim** until 2.1 and 2.2 exist for it (D-wp1-36).
3. **The red-team review** (`evidence/reports/2026-12-02-wp1-red-team.md`) is labelled as same-family self-review: a list of hypotheses with falsifiers for auditors, not evidence of rigor. The same goes for every same-family check behind report 1, the proposals and report 2.
4. **wp1 builds only what Gate 1 needs** (D-wp1-38): a claims registry of Gate 1's gate-critical claims, a frozen-candidate recipe the custodian can build on a clean machine, and the barrier probe. A container image and reproduction scripts for every past result are dropped unless a Gate 1 claim needs them.
5. **wp1 stops writing its own expected outcomes** for anything used as evidence. It may keep smoke tests, labelled as such.

## 4. Needs from others

- **exp-framework:** hold the hidden suite and its commitment; draw part of it from an external corpus; write the measurement procedures.
- **formal:** write the gate criteria wp1 is measured against.
- **recursive-evolution:** the governance of auditors (who picks them, how disagreements are recorded and resolved).
- **The owner:** choose the hidden-test holder and the auditors; freeze the criteria.

## 5. Limits

- **Hidden tests held by a same-family session** stop tuning but not shared blind spots.
- **External fault corpora** reflect what fuzzers and users happened to hit, not a known distribution of real faults.
- **A different model family** reduces correlated errors but does not remove them: models share training data and conventions.
- **R2 reproduction** shows the result follows from the pinned inputs, not that the inputs or the method are right.
- **Cost:** none of this is free. It slows each claim and needs the owner's time.

## 6. Decisions for the owner

1. **Who holds the hidden tests.** Recommendation: the owner, or exp-framework with the commitment protocol in 2.1, and part of the suite from an external corpus.
2. **Which auditors, and when.** Recommendation: at least one non-Anthropic model family for every claim the owner relies on, and a human for safety-critical claims before any gate is called passed.
3. **Who writes and freezes the criteria.** Recommendation: formal and exp-framework write them, the owner freezes them, and wp1 proposes only.
4. **Pre-registration and the R2 rule.** Recommendation: adopt both for anything used as evidence.
