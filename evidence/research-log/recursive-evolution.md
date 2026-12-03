# Research log: recursive evolution (recursive-evolution session)

Append-only. To correct an entry, append a new one that references it. Questions as in `lead.md`:
- **Q1.** How do verification and governance evolve through a separate, higher-authority process without that process becoming a new frozen layer?
- **Q2.** What prevents circular self-approval when proposer, verifier and governance share code, data or training?
- **Q3.** How should trust be revised when a verifier is found defective after it has approved changes?

Evidence tags: [source], [computed], [measured], [reasoned], [unverified]. Measurement IDs are in `evidence/measurement-log/recursive-evolution.jsonl`. This session also curates every session's log; the syntheses are in `architecture/governance/notes/`.

Branch commits this session read (read-only worktrees): `ws/formal` @ `09f4922`, `ws/exp-framework` @ `59bee8c`, `ws/ref-impl` @ `19915b4`, `ws/prior-art` @ `1fd8b0c`, `ws/wp1` @ `289ffce`, `claude/amazing-rubin-rv7jrl` @ `0ee536d`, `main` @ `f2a1b54`, `lead/step0` @ `ea390d4`.

---

### 2026-12-02 · recursive-evolution · Q1, Q3: the governing text is not pinned for this session

The design-doc link refuses this session (the Docs connector answers "access"; the artifact reader returns only a title). Work here uses the Markdown and PDF exports the owner attached. The PDF was generated 2026-11-30 01:09 UTC, which fits the lead's "revision 63", but neither export carries a revision number [source: `pdfinfo`]. wp1 hit the same wall on 2026-11-30 (`wp1.md`, "Friction").

**For Q3.** Every judgment this session makes "against the doc" is a judgment against an unpinned text. If the doc has moved since revision 63, the re-verify set is everything here that cites it, and nothing records which revision that was. Proposed rule: every approval names the revision (or content hash) of the governing text it was checked against, as the lead's log proposes for verifier versions.

### 2026-12-02 · recursive-evolution · Q3: the same checker URL now serves a different checker

Formal pinned the TLA+ tools by URL and SHA-256 (`architecture/spec/tla/run_tlc.py` on `ws/formal`: `df7cef5d…`, "TLC Version 2026.11.28.004411"). The same URL (`…/releases/download/v1.8.0/tla2tools.jar`) served this session a different file on 2026-12-02: SHA-256 `71c10e61d3ffe3b55549a9915142f5e2da106449d83119ee5418524ac719aae7`, "TLC Version 2026.12.01.201816" [measured: `curl` then `sha256sum`].

The URL names a rolling pre-release, so this is upstream behaving as designed, not tampering. But it is the lesson `lead.md` records for Q2, one level down: two parties can agree on a checker's *name* (a release URL) and run different checkers. Formal's hash check would refuse the new jar, which is the defence working. A session that pinned only the URL would have changed its model checker silently between two "identical" runs.

**For Q3.** A model-checking result is evidence about (model, checker build). If a TLC build is later found defective, the re-verify set is every result whose record names that build's hash. Records that name only "TLC" or a URL cannot be sorted. This session records both hashes and uses the new build as a second, diverse checker build rather than as a replacement.

### 2026-12-02 · recursive-evolution · Q1, Q2: the verifier contract still encodes a rule the owner rejected

`eca.verifier` §3 on `ws/formal` says "A verifier `V` is **independent** of a producer `P` iff the two have different `implementation.lineage` values" [source: `architecture/contracts/verifier-interface/SPEC.md:72`]. Formal's lifecycle model uses the same test for the verify-pass gate (`meta-architecture.md:37`, `:86`). The owner rejected lineage labels as evidence of independence in D-ref-impl-01 (committed on `ws/ref-impl` at 06:48 UTC, amendment 06:57) [source: `git log`]. Formal last edited `meta-architecture.md` at 04:04 and stopped at 07:14; ref-impl sent a proposal to formal (`architecture/proposals/2026-11-30-ref-impl-derived-independence.md`) [source].

So two days later, the contract that defines what counts as independent verification, which is the judge layer's own rule, says something the highest authority has overruled. Nothing is wrong in anyone's process: the decision was recorded on one branch, the contract lives on another, and the session that owns the contract stopped before it could react.

**For Q1.** The judging rules changed (by the owner, correctly) faster than the artifacts that encode them. The risk is not a frozen layer but a *split* one: the decision register and the contract disagree, and a reader can cite whichever suits. That is the same label-split formal recorded for "Experimental" (`formal.md`, F-D3).

**For Q3.** Any approval that relied on `eca.verifier` §3 to call a check "independent" is in a re-verify set. ref-impl's runtime already derives independence and answers "not independent" for every pair in its prototype, so no known approval depends on the lineage test today [source: `ref-impl.md`]. The set is empty by luck of timing, not by mechanism.

### 2026-12-02 · recursive-evolution · Q1: the owner changed the lifecycle outside the lifecycle

On `main`, the owner's own commit `f2a1b54` (2026-12-01) draws the lifecycle with `Adopted --> Experimental: Roll back adoption` and a terminal `Rejected` (`ARCHITECTURE.md`) [source]. The doc export draws neither edge (PDF p. 13); Formal's `eca.meta` added both on 2026-11-30 as proposals [source]. Formal's `verify-fail`, `undeprecate` and acceptance revocation are not in the owner's diagram.

This is the doc's "separate, higher-authority process" working as described: the owner is outside the system and amends the rules directly. It is also exactly option 3 of the trilemma in `architecture/governance/authority-model.md` §8: the top layer is neither frozen nor self-approving because its authority comes from outside the rules. The cost is that the owner's edit did not pass through the lifecycle it amends, so the diagram on `main` and the checked model on `ws/formal` now differ in three transitions, and no record says which is current.

### 2026-12-02 · recursive-evolution · Q2: the designed independent verifier has never verified the proposer

The prompts cast ref-impl as the proposer and exp-framework as its independent verifier. On the commits read, exp-framework lists "ref-impl plug-in test" under "Not done" (`evidence/reports/2026-11-30-exp-framework-1.md:74`), and ref-impl's handoff says to "Re-check `ws/exp-framework` for its verifier" (`HANDOFF.md:35`) [source]. The only link between them runs the other way: exp-framework's linear-solve verifier imports the proposer's `Bound`, `Prov` and verifier API types, "Built against `ws/ref-impl` @ 8472fa9" (`implementation/harness/plugins/sq0h-linsolve/verifier.py:4-5, 33-34`) [source].

**For Q2.** The case study's central edge has never been exercised, so its independence is untested by construction, not merely unmeasured. And the one coupling that does exist is the kind that matters most for a verifier: it states its verdicts in the proposer's vocabulary. If `Bound` had a defect in how it composes, the verifier would inherit it.

### 2026-12-02 · recursive-evolution · Q2, Q3: a research-log entry that outran its artifact

ref-impl's log says "This session wrote **stand-in** verifiers (`implementation/eca/standins/`)". The directory does not exist on `ws/ref-impl` @ `19915b4`, and `HANDOFF.md:22-23` lists the stand-ins as "not started" [source]. The entry describes an intention as a fact, probably written ahead of a build that the pause stopped.

**For Q3.** Research logs are append-only and uncorrected here, so a reader of the log alone would believe the stand-ins exist. Curating the logs therefore includes checking their factual claims against the repository; `architecture/governance/notes/2026-12-02-synthesis-1.md` does this for every claim it uses.

### 2026-12-02 · recursive-evolution · Q2: the governance prior art skipped the verification pipeline

Prior-art's pipeline sends research to an "INDEPENDENT ADVERSARIAL VERIFIER" sub-agent, which re-checked 136 of 236 records. Its governance cluster (F13F14: Nomic, Tezos, Gödel II, Löb, CakeML, Milawa) ran in a workflow with only research and reuse phases, so all 8 records have verification "none" (`claims.jsonl:120-127`; workflow `prior-art-ledger-part3-wf_8546ee61-e21.js:108,112`) [source, via this session's prior-art reader]. The researcher itself wrote that "an independent logician should check it".

**For Q2.** The records about self-verification were the ones not verified. Nobody chose that; it fell out of which workflow ran last before the stop. This session is re-verifying them (workflow `re-verify-pa-governance`).

### 2026-12-02 · recursive-evolution · Q1: the busiest layer is the top one

Of 66 real Generation 1 and 2 change proposals catalogued by this session's readers, 43 change the verification-and-governance layer, 19 contracts, 3 policies and 1 an engine [computed over the readers' layer labels, which are reasoned: `architecture/governance/notes/reader-reports-2026-12-02/README.md`].

**For Q1.** The doc expects contracts to change "more slowly and by rule" and the judging rules to change through a separate, higher-authority process. In this young project, the judging rules are what changes most, and the owner is their only approver. The frozen-layer risk in Q1 is real but not near; the near risk is that the higher-authority process becomes the bottleneck, and that sessions route around it (the D-wp1-30 scheme marked "approved" before the owner's words, `notes/2026-12-02-synthesis-1.md`).

### 2026-12-02 · recursive-evolution · Q3: re-verify sets exist in the project, and nobody tracks them

`architecture/governance/trust/ledger-2026-12-02.json` records 17 real approvals and the 11 judge defects found after them. 16 of the 16 passes fall into some re-verify set; 4 only because they recorded no scope [computed: `trust/revise.py`]. At least three sets are unprocessed: ref-impl's codec, approved by the conformance vectors whose blind spot for wrong intent is known; the lineage-based independence assertions still in `eca.verifier` §3, vector I01 and exp-framework's own test; and six of wp1's nine first-pass proposal reviews [source].

### 2026-12-02 · recursive-evolution · Q2: how reliable were this session's own readers?

This session's reader agents (same model family) produced the catalogues the synthesis rests on. Before using a reader's claim, this session re-checked it against the repository. Of 7 claims checked, 7 were right in substance; 2 needed more precise wording (an edit count that the source does not give; a paraphrase presented near a citation) [source: the checks are in this session's transcript; the corrected text is in `notes/2026-12-02-synthesis-1.md`]. n = 7 from one family: a count, not a rate. The checks were chosen because the claims were load-bearing, which biases the sample toward claims the readers stated with evidence.

### 2026-12-02 · recursive-evolution · Q1, Q3: correction to "the owner changed the lifecycle outside the lifecycle"

That entry (above) is wrong in one detail and missed its main point. Both were found by this session's completeness critic, an agent of the same family briefed by this session, and re-checked here.

- **The detail.** It says the doc export "draws neither edge" (rollback and a terminal `Rejected`). The export's diagram (PDF p. 13) does draw `Rejected`, reached from Experimental, with no outgoing edge, so it is already a sink; `main`'s `Rejected --> [*]` only marks it terminal. What the export lacks is the rollback edge. And Formal states Rejected's terminality in prose (`meta-architecture.md:47`), so "Formal's `eca.meta` added both" overstates it [source].
- **The missed point.** `main`'s lifecycle (`ARCHITECTURE.md:22-32` @ `f2a1b54`) has rollback (`Adopted --> Experimental`) but no atomic un-deprecation of the predecessor and no "successor is adopted" condition on retirement. That is exactly the structure of Formal's mutant `doc-gates-only`, which Formal's explorer catches: `verify-pass(v1) -> adopt(v1) -> verify-pass(v2) -> adopt(v2) -> deprecate(v1) -> rollback(v2)` leaves v1 Deprecated with no adopted successor, and with retirement gated only on dependents, the next step `retire(v1)` leaves no usable version [computed: `python3 -I architecture/spec/lifecycle/explore_lifecycle.py` on `ws/formal` @ `09f4922`; rule M6, `meta-architecture.md:42-44, 104-105`].

**For Q1 and Q3.** The highest authority adopted one arrow from a model-checked bundle (Formal's edit E4 proposed rollback, undeprecate, a successor condition on retirement and revocation together), and no gate re-ran the checker on the part it adopted. The bundle was safe as a whole; the subset is not. That is a governance defect of the kind the doc's Q1 asks about, at the top layer, and nobody has yet told the owner. It goes in this session's report.

**Also verified while checking.** The doc export this session uses is byte-identical to the one Formal pinned on 2026-11-30 (Markdown SHA-256 `796ddf21…`, PDF `80c35784…`) [computed], so every session has worked from the same text. [Commit-signing details are kept in the project's private repository.]

### 2026-12-02 · recursive-evolution · Q1, Q3: partial adoption, measured on the project's own lifecycle

At the owner's request, this session checked every way an adopter could take part of Formal's verified lifecycle correction (six parts, 2⁶ = 64 subsets), with both of Formal's encodings vendored unchanged [computed: `architecture/governance/models/partial_adoption.py`; Python explorer and TLC agree on every verdict for all 64; TLC jar SHA-256 `71c10e61…`]. 16 subsets break an invariant that the whole keeps: exactly those that take the rollback arrow without the predecessor's same-step return. Of the 48 safe subsets, only 4 can still reach all four situations the doc requires. `main` (`f2a1b54`) adopted the subset {rollback}.

**For Q1.** The higher authority is the one place where no gate re-runs the checker, so it is where partial adoption is most natural: taking the useful part of a proposal is what owners do. The defence is mechanical and cheap: approvals name content hashes, and the check runs on the adopted artifact, not on the proposal (`architecture/governance/lifecycle-correction/`, `notes/partial-adoption.md`).

### 2026-12-02 · recursive-evolution · Q2: session identity on GitHub

[Access-control details (account permissions, repository settings and commit signing) are kept in the project's private repository.]

### 2026-12-02 · recursive-evolution · Q2: correlated judges cannot calibrate each other

A research agent's survey of latent-class identifiability (Dawid–Skene, Hui–Walter, Allman–Matias–Rhodes, and recent work on LLM judges) supports, with qualifications, this statement: when every judge may share a common cause with unrestricted effect on their errors, a judge's miss rate is not identified from verdicts alone; even a small amount of ground truth from outside the judges largely restores it. The survey is one agent's, not yet independently source-checked (`architecture/limits-register/proposals/2026-12-02-recursive-evolution-entries.md`, RE-1).

**For Q2.** This is why the seeded-defect campaign (P1) is not one option among several: in a project whose judges all share a model family, it is the only route to a measured miss rate that does not rest on an untestable independence assumption.

### 2026-12-02 · recursive-evolution · Q3: re-verifying the governance prior art

This session re-verified Prior-art's 8 F13F14 records, which had skipped Prior-art's own verifier. All 8 hold; 7 need corrections, none reverses a verdict; every re-opened PDF matches Prior-art's recorded hash [source: `architecture/proposals/2026-12-02-recursive-evolution-prior-art-f13f14-reverification.md`]. The correction with most consequence: Gödel II and Löb hold for consistency stated with a standard provability predicate, which this session's own doc edit E3 had omitted; E3 is fixed. The re-verification changed this session's output as well as Prior-art's, which is the point of a second reader.

### 2026-12-02 · recursive-evolution · Q3: this session's verifier, found defective after its change was adopted

This session prepared a lifecycle correction for `main` with a checker, a model check and a rehearsed Codex prompt, and the owner applied it at 17:52 UTC (`a81963a`). An independent adversarial reviewer, an agent of the same family with a different brief, then attacked the package. The adoption itself was sound: the text on `main` equals the checked text byte for byte, and nothing else changed. But the reviewer found 8 major and 7 minor defects in what this session had written and built [source: `architecture/governance/lifecycle-correction/README.md`]:
- **The text claimed more than was checked.** It called the two encodings "independent" when both are Formal's and share one mapping, which is the declared-independence error this workstream flags in others. It said the old diagram broke rule 5, which held as worded.
- **Two gaps in the rules.** A "minor extension" self-loop let a modified version stay Adopted without passing the gates, against the rule 7 the same text introduced. And rule 5 could make a revoked version the default.
- **The checker was weaker than presented.** It passed 13 adversarial texts without the hash pin, and one even with it.
- **The prompt did not confine the push.**

**For Q3.** The re-verify set here is one adoption (`a81963a`), and the revision is a new version (draft 2), verified as adopted, for the owner to decide on. That is the lifecycle working as designed: the flawed version stays readable, and its successor goes through the gates. Two observations:
- **The defects were in the verifier's claims and coverage, not in the correspondence between checked and adopted content.** Rule 7 (adopt what was verified) was kept, and it was not enough: the verified content itself overclaimed. Binding approval to content is necessary, and it says nothing about whether the content is right.
- **A second reader with a different brief found what three rehearsals by the author did not.** The author's checks confirmed the author's intent (the prompt ran, the hashes matched). The reviewer asked whether the intent was right. That is formal's "conformance is not correctness" (`formal.md`), reproduced on this session's own work within an hour of the session writing it up.

### 2026-12-02 · recursive-evolution · correction to the entry above

"It passed 13 adversarial texts without the hash pin" should read 14: the reviewer's list of false passes has 14 variants (03, 04, 05, 06, 08, 09, 10c, 12b, 12d, 13, 14, 15, 16, 19), one of which (12d) passed even with the pin [source: the reviewer's `checker_attacks` output, workflow `re-partial-adoption-and-signing`].
