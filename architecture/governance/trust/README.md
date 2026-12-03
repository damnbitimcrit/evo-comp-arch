# Trust revision (Q3)

**Question.** How should trust be revised when a verifier is found defective after it has approved changes?

**Answer proposed here, in two parts.**
1. **Which approvals to re-verify is a provenance computation, not a judgment call.** The re-verify set is: every pass by the defective judge's version within the defect's window and fault classes (*direct*); every pass by a judge that was itself admitted on such an approval (*admitted*, transitively); and every artifact derived from those (*derived*). An approval that recorded no scope cannot be excluded, so it is in. `authority-model.md` checks that only this transitive rule keeps every version in force trustworthy (its `direct-revision` mutant breaks S3).
2. **How far belief should move is a Bayesian update** in which verdicts from judges that share a common cause count once. When a judge is found defective, its approvals stop counting, and belief in what it approved returns to the prior unless an independent judge also checked it. That is the practical reason to measure independence (`../graphs/self-approval.md`): it decides whether two approvals are worth more than one.

## Tool

```bash
python3 -I architecture/governance/trust/revise.py architecture/governance/trust/ledger-2026-12-02.json
```

```bash
python3 -I -m unittest discover -s architecture/governance/trust
```

`revise.py` reads a ledger of judges, artifacts, approvals (with outcome, date and scope), defects and common-cause groups. Its docstring gives the format. Standard library only. 8 tests, including closed-form checks of the posterior.

## The project's own ledger

`ledger-2026-12-02.json` records 17 real approvals by 14 judges between 2026-11-29 and 2026-11-30, and the 11 judge defects found afterwards, each with its evidence (branch commits in the file). Output: `ledger-2026-12-02.out` [computed].

| Result | Value |
|---|---|
| Approvals in a re-verify set | 16 of 16 passes (the 17th approval is the adversarial review's *fail*) |
| ... included only because no scope was recorded | 4 (wp1's three first-pass reviews; phase 04's evaluation check) |
| ... reached through an admitted judge | 1: exp-framework's campaign records M-0061 to M-0078 rest on verifier 0.1.1, which was admitted by a bit-identity test that compared the wrong things |

**What has happened to each set** [source, as of the branch commits read]:

| Defect | Re-verified? |
|---|---|
| Conformance vectors and blind implementations cannot catch wrong intent (`eca.xf` draft.1) | Partly. Formal's drafts address the 89 findings ("fix drafted", not verified, per D24). **ref-impl's codec, approved by the same vectors, is in the set and has not been re-checked** |
| TLC and the Python explorer shared invariant I7 | Yes: ghost variables added, the mutant is now caught |
| trit5 checker built from an incomplete governing text | Yes: re-run after the edit, by a separate check (wp1 log, last entry) |
| An upstream judge defect (details of an unresolved upstream issue are kept in the project's private repository) | Upstream; owner decision D19 makes Gate 1 results valid only at the shipped configuration |
| Lineage labels as the independence test | **No.** `eca.verifier` §3 and vector I01 on `ws/formal`, and exp-framework's own independence test, still assert lineage independence. exp-framework's *report* withdrew the claim; its test did not |
| wp1's first-pass reviews | Three re-reviewed, all with further defects; six not re-reviewed |
| wp1's report-1 checker | Yes: the owner caught it; D24 and a two-status template followed |
| exp-framework's bit-identity test | Partly: a reader's re-run found two of three routes bit-identical on 60 cases; the third was not run (no SciPy) |

So no mechanism in the project tracks re-verify sets today, and at least three are open: ref-impl's codec, the lineage-based independence assertions, and six first-pass reviews.

## What a ledger entry must carry for this to work

From the sessions' logs (`../notes/2026-12-02-synthesis-1.md`, pattern 4): the judge's identity *and version hash*; the artifact's content hash; the governing text's revision; the scope (fault classes or brief); the outcome; the date; and which judge admitted the judge. exp-framework's verifier id does not include its version, so today a defect in one version cannot be told apart from a defect in another (exp-framework reader).

## Limits

- The priors in the project ledger are illustrative. The set computation does not use them; the belief column only shows direction and rough size.
- Judges are perfect or broken per class; real judges are partially defective. The simulator (`../sim/DESIGN.md`, E4) varies that.
- Discovery is outside the tool: it starts from a reported defect.
