# D-formal-37: An observed critical failure blocks the gate until mitigated and re-verified

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** formal (on `ws/formal`; identifier scheme D-wp1-30)
- **Background:** `eca.spec.adaptive` §4.3 and §4.5 (Plan Z, re-submission)

## Decision

Any observed critical (class A) failure blocks passage of the gate pending mitigation and re-verification.

## Owner's words

"Any observed critical failure blocks passage pending mitigation and re-verification."

## Consequences

- One class-A failure in any run of a campaign fails that campaign, whatever its other runs show. This matches Plan Z, which admits zero class-A failures.
- Passage then needs a mitigation and a **new** campaign: a re-verification, run under the pre-registered re-submission rule. Re-verification is expected, so the confidence must be split across submissions (α/2ⁱ for submission i, `eca.spec.adaptive` §4.5). Re-running the same campaign until it passes would be the uncounted retry that §2 of that spec shows to be invalid. Formal therefore makes the re-submission-safe plan the default. That means 528 runs per class-A case in the first campaign, rather than 459 [computed: `architecture/spec/adaptive/sample_size.py`].
- Per D24 and D-formal-31, a mitigation counts only once an independently verified mechanism removes the failure; a waiver never turns a critical failure into a pass.
