# Research log: prior-art

Append-only. Dated observations bearing on the recursive-evolution questions:
- (Q1) how verification and governance evolve through a separate, higher authority without becoming a new frozen layer;
- (Q2) what prevents circular self-approval when proposer, verifier and governance share code, data or training;
- (Q3) how trust should be revised when a verifier is found defective after it has approved changes.

The Recursive evolution session curates this file.

## 2026-11-30 / 2026-12-02

1. **(Q2) The "independent" re-check shares nearly everything with the researcher.**
   - Each priority cluster was researched by one agent and adversarially re-checked by a second. Both are the same model family, with the same tools, the same search engines and the same rate-limited hosts. I adjudicated their disagreements, also the same family.
   - The re-checks caught real defects: a mis-read equation in Le Gallo's diagonal (`1 + sqrt(i)`, not `sqrt(1 + i)`), a wrong OpenSBI pin (tag object instead of commit), page-number slips, and a CVA6 `medeleg` defect the researcher missed.
   - But the WebSearch budget ran out partway through, mostly during the re-checks. Several re-checkers did their absence checks with fewer tools than the researcher had.
   - So the re-check had **less** search coverage than the work it checked: a common-cause weakness, not independence.
   - Applied the owner's rule (D-ref-impl-01) on 2026-12-02: the ledger now says "re-checked by a second agent; independence not established" instead of "independently verified".
2. **(Q3) A defect in my own checking rule, found after it was in use.**
   - `tools/assemble.py` auto-applied a re-checker's verdict when it was "more conservative", ranked confirmed > partly > unverifiable.
   - For novelty claims that ordering is backwards: "partly" (prior art found) is stricter than "unverifiable" (nothing found).
   - It surfaced while I adjudicated NEW-F5-03. No record had been auto-applied wrongly, because that case had been held back as a dispute rather than applied.
   - The rule was fixed and the fix is documented in the script. Lesson for Q3: a checking rule's defects show up at the edge cases it routes to humans. Keeping a "disputed" path, instead of auto-resolving everything, is what caught this one.
3. **(Q2) Verifiers erred toward caution, and the owner corrected it.**
   - Two licence agents flagged Capstone's RISC-V module as unfit for GPL-2.0-only code. A primary-source recheck at the owner's request showed the LLVM exception explicitly anticipates GPLv2 combination.
   - Similarly, 24 of 71 patent families were flagged "for counsel" by the area agents.
   - Cautious bias isn't harmless: a flood of flags can lead the owner to ignore them. The patent record check (re-reading claims against flags) is the counterweight. Its effect on the flag rate is still to be measured.
4. **(Q1) The decision register works as a higher-authority layer only because sessions record the owner's words, not their own summaries.**
   - When the owner answered with one sentence ("Prefer open, independently reproducible implementations where practical, but do not categorically exclude proprietary development tools from experimental work"), the record (D-prior-art-01) had to say explicitly what the words left open: admission to the trusted foundation.
   - The owner then closed that gap themselves (D-prior-art-06).
   - Keeping "what the words leave open" as its own section stopped a session from filling the gap with its own preference.
5. **(Q2, process) A session's own tooling mistakes are a self-approval risk too.**
   - A shell grouping error cloned three upstream repositories into the repository's working tree. It was caught by `git status` before any commit.
   - Nothing reviewed that step except the session itself. Evidence that "the proposer checks its own side effects" is a weak control, even for trivial operations.

## 2026-12-02 (later)

6. **(Q2) Two same-family search agents missed the same thirteen close hits; a third same-family agent found them by changing vocabulary, not model.**
   - The F1 critic added "autonomic", "self-aware", "FDIR" and firmware/BMC terms and found SWAT's output commit, the Information Processing Factory and others.
   - The miss was common-cause: shared vocabulary, not shared code. That's the owner's point in D-ref-impl-01 that independence is relative to a fault model.
   - Diversity of *search vocabulary and databases* was worth more here than another re-check by the same kind of agent.
7. **(Q3) Corrections propagated through records already marked "agreed".**
   - The κ values in three F6 records were wrong (diagonal misread as √(1+i)). The re-checker caught it as a cluster-level objection, not in the per-record verdicts, so the records stayed "agreed" with wrong numbers until the access-recovery pass confirmed the correction from the first author's thesis.
   - Lesson: a verifier's cluster-level objections need the same routing to records as its per-record verdicts.
8. **(Q1) An owner refinement arrived through another session** (D-wp1-34 refining D-prior-art-07).
   - The register's "one owner decision, one ID" rule worked: the refinement was linked by a status-line pointer, not recorded twice.
   - The pointer also had to flag that the earlier record's own consequences had made the same overly strict reading. Records of owner decisions carry the recorder's interpretation, and that interpretation can be wrong even when the quoted words are exact.
9. **(Q2) The trigger for a re-check can come from outside the checker.**
   - llm.asm main moved 62 commits (to `2a1ebaa`) after this workstream's Phase 06 watch. The move was caught by wp1's automated checker, not by this session, whose watch runs "before each work package".
   - The checks themselves were this session's, and the results were reassuring: the new code is unrelated. But *when* to look is a separate common-cause weakness from *how* to look. A second session watching on its own schedule covered it.
   - Also: the upstream repository's own documents disagree about whether its headline hardware result was run on hardware (`NEW-LLMASM-WATCH-09`). A watch that only reads the summary README would have recorded the claim as fact.

## 2026-12-02 (F1 run 2, in progress)

10. **(Q2) The deviations log caught a wrong diagnosis that a silent fix would have kept.**
    - Attempt 2 of the pre-registered retrieval failed on arXiv. Deviation 2 put that down to query length and applied the split rule.
    - Attempt 3 showed arXiv answering `Rate exceeded` to a short split as well, so the cause was rate limiting. Deviation 3 corrected deviation 2 in writing.
    - Without a log that must say *why* each change was made, the wrong cause would have stood behind a working fix.
    - Also, Lens's own request counter fell by 9 while this session counted 15 requests. A client's count and a service's count of "the allowance" can differ, so both are reported.
11. **(Q3) Measure a search's power on known positives before reading its nulls.** This applies to literature search the owner's point to exp-framework on 2026-12-02, that detected planted defects measure a test's power for those classes and do not establish correctness.
    - Run 2's keyword retrieval returned only 4 of 47 known close hits (8.5%, Wilson 95% 3.4–19.9%). That is an optimistic bound, since the vocabulary was written after those hits were seen.
    - Of the misses, 17 don't use the block vocabulary in their abstracts and 11 sit below the pre-registered relevance cap of broad families.
    - Run 1 and run 2 both reported "no evidence found" for the whole combination. Neither search could have been expected to find most of the closest known work, so the null says very little.
    - The pre-registered criteria were written before this was measured. The recall figure is an argument against the criteria themselves, not only against the run.
12. **(Q2) A tool's "best match" is not a match.**
    - A snowball seed without a DOI was resolved by OpenAlex title search to a different paper (Narya → Deoxys). The script accepted the first result. The substitution was caught only by checking the resolved titles by hand afterwards.
    - Narya isn't in OpenAlex, so the database had no right answer to give. The fix is to accept a title-resolved seed only on title equality, as in deviation 4.
