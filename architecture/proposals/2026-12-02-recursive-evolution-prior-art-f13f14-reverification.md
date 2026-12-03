# Independent re-verification of Prior-art's governance records (F13F14)

- **Date:** 2026-12-02 · **From:** `recursive-evolution` · **To:** the Prior-art session (owner of `evidence/prior-art/`) · **Status:** proposal. Nothing on `ws/prior-art` is edited; Prior-art decides what to take.
- **Why.** Prior-art's pipeline sends records to an independent verifier sub-agent, but its governance cluster ran in a workflow with only research and reuse phases, so the 8 F13F14 records have verification "none" (`evidence/prior-art/claims.jsonl:120-127`; workflow `prior-art-ledger-part3-wf_8546ee61-e21.js:108,112` on `ws/prior-art` @ `1fd8b0c`). The researcher wrote that "an independent logician should check it". This session ran that check (workflow `re-verify-pa-governance`, run `wf_1e9f74e7-c53`): one agent re-opened every cited primary source, checked every quote and number, and judged each verdict and proposed edit.
- **Independence, stated honestly.** The checker is an agent of the same model family as Prior-art's researcher, briefed by a different session with a different brief. It is a second reading, not epistemic independence (`architecture/governance/graphs/self-approval.md`).

## Result

| Record | Prior-art verdict | This check |
|---|---|---|
| F13 | confirmed | agree, with corrections |
| F14 | confirmed | agree, with corrections |
| PA-RES-01 | partly | agree, with corrections |
| PA-RES-02 | confirmed | agree, with corrections |
| PA-RES-03 | confirmed | agree |
| NEW-F13F14-01 | partly | agree, with corrections |
| NEW-F13F14-02 | partly | agree, with corrections |
| NEW-F13F14-03 | partly | agree, with corrections |

No verdict is reversed. Every PDF re-opened matches Prior-art's recorded SHA-256 (8 of 8), and so does the SEP Gödel HTML. The corrections that matter most:
1. **Gödel II and Löb need one more hypothesis** (NEW-F13F14-01, -02, PA-RES-01): consistency and soundness must be stated with a standard provability predicate. SEP §3.1: "one can prove the 'consistency' of F in F, if consistency is expressed in terms of Rosser's provability predicate". The Löb clause "only for sentences it already proves" is correct; "exactly for" is better.
2. **Arbitrum's quorum** (F13, NEW-F13F14-03): "lowered three times" is not shown by the cited constitution history. The reduction at adoption is shown by the DVP AIP text, which Prior-art did not cite (about 62% to 50% of DVP 348.61M ARB, roughly 216M to 174M [reasoned arithmetic]); the 2024 step counted "abstain" toward quorum, which loosened rather than lowered it. Suggested wording: "loosened or lowered three times (2024-2026)".
3. **"None of the opened systems has an authority separate from the electorate"** (NEW-F13F14-03) is overstated: the Tezos white paper's Foundation veto "expiring after twelve months" and Arbitrum's 12-member Security Council are separate bodies, though temporary or subordinate.
4. **Location slips**: the tiling-agents quote is on printed p. 4; Fallenstein–Soares on PDF p. 3; POPL14's "first bootstrapping" is in §1; Compound's `_setImplementation` is in `GovernorBravoDelegator.sol`.
5. **Source labels**: the SEP entries are secondary reference works for the theorem statements; Gödel 1931 and Löb 1955 were not opened by either session.

## Detail per record

### F13: Prior-art verdict confirmed; this check: **agree-with-corrections**

**Corrections.** (1) The 'lowered three times' claim rests on the constitution history, which shows the 2026 change only as a formula change, not as a reduction. I confirmed the reduction from the DVP AIP text, which the PA did not cite [source]:
- 'At the current DVP of 348.61m ARB'
- the old constitutional quorum was '~62% of DVP'
- with α = 0.5 the new quorum was about 174M against about 216M ARB at adoption [reasoned arithmetic]
- the formula can rise to 450M if delegation grows
Cite the forum AIP. Say 'lowered at adoption', not a permanent fall.
(2) The first step, counting 'abstain' toward quorum, first appears at docs commit 0fe8011 (2024-03-07). It loosened the quorum rather than lowering the number. 'Lowered three times' should read 'loosened or lowered three times (2024-2026)'.
(3) The Constitutional AIP definition also includes 'New Chain Approval'.
(4) The governor upgrade path (_setImplementation, admin only) is in GovernorBravoDelegator.sol, not the cited GovernorBravoDelegate.sol. quorumVotes is a constant, so changing it needs an implementation upgrade.
(5) Build Finance remains secondary only.

**Quote and number checks.** Verbatim and numbers [source]:
- Arbitrum quorum: 0.5 x DVT clamped to 150M-450M, against 0.4 x clamped to 100M-300M.
- Arbitrum timing: 'at least 42 days' against 'at least 27 days'. Threshold 1 is a simple majority.
- Arbitrum history: 5% 'in favor' at 13e1ef0d; 4.5% 'in favor or abstain' at b822dd9 ('Constitutional Quorum Threshold Reduction'); the formula at 3a0b795.
- Compound GovernorBravoDelegate.sol l.30: 'quorumVotes = 400000e18; // 400,000 = 4% of Comp'.
- Uniswap GovernorAlpha.sol l.9 '40_000_000e18 ... 4% of Uni' and l.12 '10_000_000e18 ... 1% of Uni'.
- Beanstalk C.sol: GOVERNANCE_EMERGENCY_PERIOD = 86400 and the 2/3 constants. emergencyCommit is at GovernanceFacet ~l.180-191. VotingBooth uses balanceOfRoots(account) at vote time.
- Compound and Uniswap call getPriorVotes(voter, proposal.startBlock).
- Beanstalk blog: 'roughly 12:24pm UTC on April 17', '~$77M in non-Beanstalk user assets', and the flash-loan sentence, all verbatim.
- Commit 73149825: 'Merge pull request #4: + Internal Balances, + Token Facet, - Governance', 2022-04-28.
- The Block (secondary): 'passed on February 10' and 'full control of the governance contract, minting keys and treasury'.

**Notes.** The proposed doc edit (Appendix B sources plus one negative-evidence sentence) follows from the sources, once correction (1) is cited. I did not check Compound's deployment state (admin = Timelock), as the PA also flagged. The reading of the three failure modes is [reasoned], and I find it sound.

**Sources re-opened.**
- Suber 1990, The Paradox of Self-Amendment, App. 3 (Harvard DASH urn-3:HUL.InstRepos:23674879), https://dash.harvard.edu/server/api/core/bitstreams/7312037d-b1de-6bd4-e053-0100007fdf3b/content; accessed 2026-12-02; opened, primary; PDF sha256 db46a2e7c5062310ce060609ad46173045a214f707e762a0912057ecbb9ccf1d (matches PA)
- Goodman, Tezos white paper, https://tezos.com/whitepaper.pdf; dated 2014-09-02 (2017 rebuild, changes in red); accessed 2026-12-02; opened, primary; sha256 be7663e0ef87d51ab149a60dfad4df5940d30395ba287d9907f8d66ce5061d96 (matches PA)
- Octez docs/ushuaia/voting.rst at tezos/tezos commit 1c42cbb6ea229bfe11ec274cebe6aec2438d2b57 (commit date 2026-11-27, confirmed through the GitLab API), https://gitlab.com/tezos/tezos/-/raw/1c42cbb6ea229bfe11ec274cebe6aec2438d2b57/docs/ushuaia/voting.rst; accessed 2026-12-02; opened, primary; sha256 e2abc6607f795d33c4c51c6583ea798d5364b9e843e0a3266c3079df2ae81928
- Arbitrum DAO constitution, ArbitrumFoundation/docs commit 7cea494c5cf64f9141af8feea4fc4810dc3d20f3 (2026-11-24), content/partials/_constitution-content-partial.mdx, from a git clone --filter=blob:none; accessed 2026-12-02; opened, primary (Foundation's published copy; the binding text is the on-chain hash); sha256 1211997e29c140bf7bafffc7150a91d41c587db3dce9be7fd30af3f5d4fa9ecd. History read at 13e1ef0d (2023-03-15), cf449b2 (2023-09-01), 0fe8011 (2024-03-07), b822dd9 (2025-08-08), 3a0b795 (2026-03-31)
- Arbitrum forum, '[Constitutional] DVP Quorum for ArbitrumDAO: Implementation & Parameters', https://forum.arbitrum.foundation/raw/30484/1; accessed 2026-12-02; opened, primary (the proposal text; NOT cited by PA); sha256 03405966dc3e5b4dfddd6e0e998be76d8abea5149ced806b854a16fce683dc6e
- Arbitrum forum, '[Constitutional] AIP: Constitutional Quorum Threshold Reduction', https://forum.arbitrum.foundation/raw/29145/1; accessed 2026-12-02; opened, primary; sha256 6ba9a83fcbf90cdcc5de4c95ee0cd48b3abfdc5f9da8310cf7703ddb82587e9c
- Compound GovernorBravoDelegate.sol and GovernorBravoDelegator.sol at commit a3214f67b73310d547e00fc578e8355911c9d376 (raw.githubusercontent.com); accessed 2026-12-02; opened, primary; sha256 9905679d61ca6535f0faa286d320a8a11aa80a73efa056f021868d70cc27b9fd and 4d2fe4f58f20e3ec5a1cc091bdbc2e45a82a975ba37521069eeb2a1d7af48c8b
- Uniswap GovernorAlpha.sol at commit eabd8c71ad01f61fb54ed6945162021ee419998e; accessed 2026-12-02; opened, primary; sha256 b5b3265263d3591deb5a6c199bfdeaa655be10ab7392c36edd77986d704b9036
- Beanstalk GovernanceFacet.sol, C.sol and VotingBooth.sol at commit e6a52903d02deec3b3ca860e74ca16caef54cca9 (2022-04-15, 'bip17'); accessed 2026-12-02; opened, primary; sha256 27938091a8fd181e62246d9f365e3d5523d8b825b1c562243ffa9d6db908efad, d32adf7a7344fa132703f5c54b0f56419499c77ec5d876cc93ace279f5a4b40d and 8f4bc3b86403814495490089e4300da66f42b34bdd4210d82bbf9abf7e2fe484. Commit 731498257cb30bd57a1f3f936409e8d2dd0f624c (2022-04-28) read from a blobless clone
- Beanstalk Farms, 'Beanstalk Governance Exploit', https://bean.money/blog/beanstalk-governance-exploit, post dated April 19th, 2022; accessed 2026-12-02; opened, primary; HTML sha256 5a126eb10e3c9b88f50ae6e3a20e347be2d05fc0c1415193673b2ec5f31cdbca
- The Block, Build Finance takeover article, https://www.theblock.co/post/134180/...; curl got 403; read through WebFetch's summary; opened, secondary (summary only, no hash)

### F14: Prior-art verdict confirmed; this check: **agree-with-corrections**

**Corrections.** Fix the two locations above. Label the SEP entries as secondary reference works for the theorem statements; the primary sources, Gödel 1931 and Löb 1955, were not opened.
Precision for 'None proves its own soundness' [source, Davis 2009 p. viii]: Davis writes that Milawa 'proves its own fidelity', which is relative provability, not soundness. The PA's statement stands.

**Quote and number checks.** All quotes are verbatim [source]:
- SEP Löb statement (§4.3; the PA's ASCII form of the MathJax).
- Tiling agents: 'only strictly more powerful systems can prove a soundness schema over weaker systems'.
- POPL14: 'the first bootstrapping of a formally verified compiler', and §12.1 '(≈1000 lines) trusted kernel'. The TCB is the x86-64 and CakeML semantics plus the prover.
- JFP19 §11: 'compiles and assembles itself, in the logic, down to machine bytes'.
- ICFP16 §11: bootstrapping 'has become harder to achieve in reasonable time'.
- Milawa ITP14: '2,000 lines of Lisp', and §8 'constructed using self-verification from a small trusted kernel'.
Two location errors:
- The 'first bootstrapping' phrase is in POPL14 §1 (contributions list), not the abstract; the abstract says only that the compiler 'can bootstrap itself'.
- The tiling quote is on printed p. 4 (eq. 2.5 is on the same page).

**Notes.** The four audit items exist and say what the audit expects. The proposed Appendix B additions follow from the sources. Davis's dissertation is worth adding beside ITP14, since it gives the fidelity mechanism in the author's own words.

**Sources re-opened.**
- Raatikainen, 'Gödel's Incompleteness Theorems', SEP, https://plato.stanford.edu/entries/goedel-incompleteness/; 'First published Mon Nov 11, 2013; substantive revision Wed Oct 8, 2025'; accessed 2026-12-02; opened, secondary (a reference work; the PA labels it primary); HTML sha256 1700465a3cd0f84ce892a4379ef90bc68be4e6b60143031b50d0171f030989f1 (identical to the PA's)
- Verbrugge, 'Provability Logic', SEP, https://plato.stanford.edu/entries/logic-provability/; substantive revision Mon Mar 4, 2024; accessed 2026-12-02; opened, secondary; HTML sha256 7fb4661215d94936e2c978dcf45799d821941cd8976d8c4b5fc53e05d7ec3801
- Kumar et al. POPL 2014, https://cakeml.org/popl14.pdf; accessed 2026-12-02; opened, primary; sha256 13b24295c725d575d5f50d82b786d69210687fabd39fdd0b0dbff9760439cad5 (matches)
- Tan et al. ICFP 2016, https://cakeml.org/icfp16.pdf; opened, primary; sha256 4eaba5d93ba2cb1820bb8e4203f41891248dcf92f1881a17cdcdcf1de80b1bb3 (matches)
- Tan et al. JFP 2019 preprint (19 November 2018), https://cakeml.org/jfp19.pdf; opened, primary (preprint); sha256 f6e525098d9cd8f74f0ea7bcea6537dfa3ec8d11a22e24270eb6d27061e77ea9 (matches)
- Myreen and Davis ITP 2014, https://www.cse.chalmers.se/~myreen/soundness.pdf; opened, primary; sha256 72c2ebc2c38532cb3c3e35a5cc1f64a4b9c2e408467084127ffe441161971fe9 (matches)
- Yudkowsky and Herreshoff, Tiling Agents, 'October 7, 2013 (Early Draft)', https://intelligence.org/files/TilingAgentsDraft.pdf; opened, primary; sha256 08d768df43992754e09d75a28110e36c4ca19b394558cf0aca8cbd305d2a2114 (matches)
- Fallenstein and Soares AGI 2014, MIRI author copy, https://intelligence.org/files/ProblemsSelfReference.pdf; opened, primary; sha256 1f095742d7ae4b1bfa11edbd3390f473a27643e4281d663c50a57a8fcf6d1616 (matches)
- Davis, 'A Self-Verifying Theorem Prover', PhD thesis, UT Austin, Dec 2009, from the author's homepage https://kookamara.com/jared/dissertation.pdf (waterfall step 1; the UT TDL record tdl-ir.tdl.org/handle/2152/ETD-UT-2009-12-435 loaded, but it is a JS app with no direct PDF link); PDF created 2009-11-08; accessed 2026-12-02; opened, primary; sha256 37e8e8a4a8b6a30f8051a409b3e0518f4d85495adc342283ac9b5e4d462a703d

### PA-RES-01: Prior-art verdict partly; this check: **agree-with-corrections**

**Corrections.** The four-point critique of the doc's wording, (a)-(d), is right.
The proposed edit needs the same fixes as NEW-F13F14-01:
- (i) Add that the consistency and soundness sentences are formalized with a standard provability predicate. SEP §3.1: 'one can prove the "consistency" of F in F, if consistency is expressed in terms of Rosser's provability predicate'. SEP §4.3 states Löb 'assuming that Prov_F(x) satisfies the derivability conditions'.
- (ii) Replace 'a new checker accepts nothing the current one would reject' with 'every formula the new checker accepts is provable by the base checker'. Milawa's new-proofp does accept higher-level proofs that proofp rejects; the guarantee concerns formulas, relative to the initial checker. Source: ITP14 §2 and §5.2; Davis p. viii, 'fidelity of every Level n to Level 1'.
- (iii) 'Its trust must rest outside it ... or on a proof checked by the current trusted checker' contradicts itself. Say that ultimate trust rests outside (on the base), and that the current checker can admit changes that are conservative relative to that base.
- (iv) Note that the Milawa route adds no logical strength.

**Quote and number checks.** Verbatim [source]:
- SEP §1.1: 'For any consistent system F within which a certain amount of elementary arithmetic can be carried out, the consistency of F cannot be proved in F itself.' Only the MathJax is stripped.
- 'does not say anything about whether ... can be proved in the sense of being shown to be true by a conclusive argument'.
- 'For many theories, this is perfectly possible.'
- SEP §4.3: the Reflection Principle 'cannot be generally provable in the system'.
- SEP §1.1 defines 'recursively axiomatizable'.
- F&S: 'in a strictly stronger proof system than that used by the AGI' is on PDF p. 3, §1, not p. 2.
- SEP Provability Logic: Prov(B) -> B 'can be proved in Peano Arithmetic only in the trivial case that Peano Arithmetic already proves B itself'.

**Notes.** The theorem statements in the edit are correct as written. 'Proves "if A is provable, then A" only for sentences A it already proves' is exactly the 'only if' half of Löb, and the 'if' half is trivial. Löb does not even need consistency, so including that hypothesis is harmless.
The inference to non-formal verifiers is correctly flagged as an analogy [reasoned].

**Sources re-opened.**
- SEP Gödel (rev. 2025-10-08; sha256 1700465a...)
- SEP Provability Logic (rev. 2024-03-04; sha256 7fb46612...)
- Tiling agents (sha256 08d768df...)
- Fallenstein and Soares (sha256 1f095742...)
- POPL14 (sha256 13b24295...)
- Myreen and Davis ITP14 (sha256 72c2ebc2...)
- Davis 2009 thesis (sha256 37e8e8a4...)
- (full pins in F14)

### PA-RES-02: Prior-art verdict confirmed; this check: **agree-with-corrections**

**Corrections.** Minor:
- The Initial Set rules are on printed pp. 192-193 (PDF viewer pp. 203-204), not 'PDF pp. 191-193'.
- The '101-116 (immutable) and 201-213 (mutable)' numbering is stated in Rule 101. Rule 102 says 'rules in the 100's are immutable and rules in the 200's are mutable'.
- In the proposed edit, write 'unless amended first, ordinary rule-changes fall to simple majority after two circuits (Rule 203)'. Rule 203 is itself mutable and is conditional on 'If this rule is not amended'.

**Quote and number checks.** Verbatim [source]:
- Rule 109, including 'Transmutation shall not be implied'.
- Rule 115: 'Rule-changes that affect rules needed to allow or apply rule-changes are as permissible as other rule-changes. Even rule-changes that amend or repeal their own authority are permissible.'
- Rule 203: 'automatically changes to require only a simple majority', 'by the end of the second complete circuit of turns'.
- Rule 110: precedence.
- Intro (printed p. 188): 'logically prior (constitutional) rules are more difficult to amend', and the Class A unanimity, Class B 90%, Class C 80% tiers.
- p. 189: 'a truly immutable shell'.
- 'Nomic permits the amendment of every one of its rules; there is no absolutely immutable foundation or inviolate level' is verbatim.
- Note 1: an earlier version appeared in Scientific American, June 1982, 'reprinted slightly revised'.
The Initial Set has Rules 101-116 and 201-213.

**Notes.** The verdict 'confirmed' holds. Once Rule 203 lapses, deeper rules need unanimity to transmute against simple majority for ordinary changes, and Suber explicitly frames prior rules as 'more difficult to amend'. The PA's nuance (no threshold gap until Rule 203 lapses; two tiers, not a gradient) is correct.

**Sources re-opened.**
- Suber 1990, Harvard DASH PDF, https://dash.harvard.edu/server/api/core/bitstreams/7312037d-b1de-6bd4-e053-0100007fdf3b/content; urn-3:HUL.InstRepos:23674879; accessed 2026-12-02; opened, primary; sha256 db46a2e7c5062310ce060609ad46173045a214f707e762a0912057ecbb9ccf1d (matches). The FOLDOC mirror was not reopened (it was the PA's secondary cross-check only)

### PA-RES-03: Prior-art verdict confirmed; this check: **agree**

**Corrections.** None needed.

**Quote and number checks.** White paper:
- The abstract quote ('including amendments to the voting procedure itself') is verbatim.
- §3.1.4: four quarters, 'Q = 80%', 'Q ← 0.8Q + 0.2q', 80% supermajority, the Foundation veto 'expiring after twelve months', and 'loosening or tightening this policy'. All match.
voting.rst:
- The opening sentence and the 'Activation' sentence are verbatim, and so is 'the chain becomes stuck'.
- Five periods of CYCLES_PER_VOTING_PERIOD = 14 cycles (cycles_per_voting_period = 14l).
- Voting power is 'snapshotted at the beginning of the voting period'.
- Quorum = 0.2 + (0.7 - 0.2) x EMA.
- Pass ballots count toward participation only.
Code:
- min_proposal_quorum = 5_00l, quorum_min = 20_00l, quorum_max = 70_00l.
- amendment.ml computes supermajority = 8*casted/10 with yay >= supermajority, while the docs say 'greater than 8/10'. The PA's code/doc discrepancy is confirmed.
Changelogs: Babylon 'introduces a quorum of 5%' and caps of 20% and 70%; Edo adds a '5th period called "Adoption"'.

**Notes.** The proposed edit follows from the sources. 'The node shell is outside that procedure' is [reasoned], supported indirectly by the voting.rst sidebar: nodes 'that have not been updated and do not include a new protocol environment version' get stuck.

**Sources re-opened.**
- Tezos white paper (sha256 be7663e0..., matches; opened, primary)
- Octez at commit 1c42cbb6ea229bfe11ec274cebe6aec2438d2b57 (2026-11-27), all opened, primary:
-   voting.rst, sha256 e2abc6607f795d33c4c51c6583ea798d5364b9e843e0a3266c3079df2ae81928
-   src/proto_025_PsUshuai/lib_protocol/amendment.ml, sha256 d67c0612a3d2760e50ba9637b5a044cf24b124c4554cfcb3061674c99b7749ef
-   src/proto_025_PsUshuai/lib_parameters/default_parameters.ml, sha256 2156792a10c30d5d1abe395eb15f34712e5dae1a84b1fe6ee01646fbbfca02fc
-   docs/protocols/005_babylon.rst, sha256 ae401d1093026d9a38da19fab11075611a9e0a9e70ae174b19b698039c927544
-   docs/protocols/008_edo.rst, sha256 fdf8f3cdf71afa172c2fb65fa80e2e484721f608d91318c34e332b1bf784c8df

### NEW-F13F14-01: Prior-art verdict partly; this check: **agree-with-corrections**

**Corrections.** Independent logician's check of the [reasoned] B10 correction.
(A) Gödel II hypotheses. 'Consistent, effectively axiomatized, contains enough arithmetic' is right.
- Missing: the consistency sentence must be the standard formalization, with a provability predicate meeting the derivability conditions. SEP §3.1: with Rosser's predicate 'one can prove the "consistency" of F in F'. Add 'stated in the standard way'.
- 'Effectively axiomatized' matches SEP's 'finite or at least decidable' axioms.
(B) Löb. 'Proves its own soundness statement "if A is provable, then A" only for sentences it already proves' is correct [source SEP §4.3: F ⊢ Prov_F(⌜A⌝) → A iff F ⊢ A, assuming the derivability conditions]. It is exactly the non-trivial direction.
- Better wording: 'proves an instance of its own soundness schema, "if A is provable, then A", exactly when it already proves A'.
- Löb does not need consistency, so the stronger hypothesis is harmless.
(C) The Milawa reading 'conservativity, not soundness, so Löb does not block it' is right in substance [reasoned].
- The fidelity claim has the form ∀x(Prov_new(x) → Prov_base(x)). That is relative provability, not a reflection instance Prov(A) → A, so Löb does not apply.
- Davis calls it 'fidelity', and the thesis confirms that the current trusted checker checks it.
- Four fixes are needed:
  - (i) Use Milawa's term 'fidelity claim', or define 'conservativity'.
  - (ii) 'Accepts nothing the current one would reject' is wrong at the level of proofs: new-proofp accepts high-level proofs that proofp rejects. The guarantee is that every formula it accepts is provable by the base (Level 1) checker.
  - (iii) This route adds no logical strength. It cannot admit a verifier change that lets the verifier prove new things, which is exactly the case the Löbian obstacle concerns.
  - (iv) It is not an alternative trust base: it inherits trust from the base checker, which must still be trusted on external grounds (HOL4 in ITP14; 'social' trust in Davis).
(D) 'Must rest on a trust base outside the verifier being changed' holds only if 'verifier being changed' means the post-change verifier. In Milawa the pre-change checker does the checking. Say 'outside the changed verifier'.
(E) The either/or is not exhaustive [source F&S §1]: 'an AGI using T1 can prove the safety of safe actions which modify the AGI to use T0'. A current verifier can certify a strictly weaker successor, for a bounded number of steps. LCF-style checking of every result by an unchanged small kernel also needs no extra logical strength (POPL14 §12.1).
(F) 'Logically stronger than what it certifies' is right for Milawa (ITP14 §4), in the sense of consistency strength [reasoned]. It is inapplicable to CakeML, which is a compiler, not a logic. This contradicts the record's own correction (1). Write 'as HOL4 is for Milawa; CakeML's compiler correctness likewise rests on HOL4's ≈1000-line kernel'.
Suggested text:
'A consistent, effectively axiomatized system containing enough arithmetic cannot prove its own consistency, stated in the standard way (Gödel II), and proves an instance "if A is provable, then A" of its own soundness schema exactly when it already proves A (Löb). So trust in a verifier cannot ultimately come from that verifier: its base must be trusted on outside grounds. Given a trusted base, a change can be admitted by:
(a) a separate checker, stronger than the system it certifies, that proves the changed verifier sound (HOL4 for Milawa's logic);
(b) a proof, checked by the current trusted checker, that every formula the changed verifier accepts is provable by the base checker (Milawa's fidelity claim), which admits only changes that add no logical strength;
(c) the current verifier proving a strictly weaker successor sound, which allows only finitely many steps (Fallenstein and Soares); or
(d) an unchanged small kernel that checks every result (the LCF approach).
These results bind formal proofs only; tests, votes and reviews need their own arguments.'

**Quote and number checks.** Verbatim [source]:
- Milawa ITP14 §5.2: 'whenever new-proofp accepts a high-level proof of φ, there must exist a base-level proof of φ that proofp would accept'.
- ITP14 §2: the new checker 'can only prove statements that the initial proof checker could have proved'.
- POPL14 §12.1: HOL4 'relies for its own soundness only on a small (≈1000 lines) trusted kernel'.
- The tiling quote is verbatim, but on printed p. 4, not p. 5.
- SEP §1.1 and §4.3 statements as in PA-RES-01.
Additional quotes I found:
- Davis p. ~102: 'he must first prove the fidelity of his new proof checker, and check this proof with the currently trusted proof checker'.
- Davis p. viii: 'our system proves its own fidelity, and trusting Level 11 only requires us to trust Level 1'.
- Davis ~p. 5: having a prover verify its own fidelity 'would be like asking someone "Do you ever lie?"'.
- ITP14 §4: 'The Milawa logic is considerably weaker than popular higher-order logics. Thanks to this, its soundness can be established using higher-order logic as the meta-logic.'

**Notes.** The PA's corrections (1), (2) and (5) are right.
(3) is right that the audit's 'strictly smaller' is ambiguous. But 'a small kernel inside the system that checks every result' is a valid reading (the LCF/de Bruijn sense), so the audit phrase is not simply wrong.
(4) is right in substance; see (C).
The claim that a subsystem cannot certify the whole is correct [reasoned]: if T ⊆ S and T ⊢ Con(S), then S ⊢ Con(S), contradicting Gödel II for S.
The claim that the certifier must be 'logically stronger' holds in consistency strength. It need not contain S: Gentzen's PRA + quantifier-free TI(ε0) proves Con(PA) [reasoned; not reopened].

**Sources re-opened.**
- SEP Gödel §1.1, §3.1-3.2 and §4.3 (rev. 2025-10-08; sha256 1700465a...)
- SEP Provability Logic (sha256 7fb46612...)
- Myreen and Davis ITP14 §2, §4, §5.2 and §8 (sha256 72c2ebc2...)
- Davis 2009 thesis pp. vii-viii, ~p. 5, ~p. 12, ~p. 102, ~p. 134 (sha256 37e8e8a4...)
- Tiling agents §2 (sha256 08d768df...)
- Fallenstein and Soares §1 (sha256 1f095742...)
- POPL14 §12.1 (sha256 13b24295...)
- JFP19 §11 (sha256 f6e52509...)
- Willard 2001 not opened; it remains an unverified lead

### NEW-F13F14-02: Prior-art verdict partly; this check: **agree-with-corrections**

**Corrections.** The proposed L6 row needs five fixes:
- (1) Qualify the hypotheses with 'standard provability predicate', per SEP §3.1 on Rosser.
- (2) Write 'Milawa on HOL4; CakeML's correctness also rests on HOL4's kernel' rather than listing CakeML as a logically stronger checker of a logic.
- (3) Name the Milawa sidestep as 'fidelity (conservativity) proofs checked by the current checker'. Add that they admit only changes that add no logical strength, and that they still rest on outside trust in the base checker.
- (4) Add the Fallenstein and Soares bounded descending chain (T_{n+1} certifies T_n; finitely many steps). The record's own notes cite it, but the edit omits it.
- (5) 'Decidable checks that need no self-reflection' is [reasoned] and unsourced. LCF-style per-result checking by a fixed kernel (POPL14 §12.1) is a sourced instance.

**Quote and number checks.** Verbatim [source], from F&S §1 (PDF p. 3):
- 'Tn+1 proves that anything provable in Tn is true'.
- 'an AGI using T7 can only self-modify seven times'.
- 'an infinite sequence of theories Tn in which every theory Tn proves that the next theory, Tn+1, is consistent'.
- 'neither of these solutions seems fully satisfactory'.
The PA's paraphrases match. SEP §4.3 on the reflection principle and Löb matches.

**Notes.** 'Consistent, sufficiently strong' plus effective axiomatization is the right qualifier. The 'Mathematical impossibility' label is accurate for the formal statement. 'Sidestepped' should be read as relocating trust, not escaping the theorem.

**Sources re-opened.**
- SEP Gödel §3.1 and §4.3 (sha256 1700465a...)
- Myreen and Davis ITP14 (sha256 72c2ebc2...)
- Davis 2009 thesis (sha256 37e8e8a4...)
- Fallenstein and Soares §1 (sha256 1f095742...)

### NEW-F13F14-03: Prior-art verdict partly; this check: **agree-with-corrections**

**Corrections.** (1) 'None of the opened systems has an authority separate from the electorate whose rules it changes' is overstated. The opened sources show two separate bodies:
- the Tezos white paper's Foundation veto 'expiring after twelve months';
- Arbitrum's 12-member Security Council, which can make emergency upgrades 'with no delay' on 9-of-12.
Both are temporary or subordinate: the Council is elected by and curtailable by the same DAO. Neither is a higher authority. Reword to 'none has a separate authority above the electorate'.
(2) 'Fell from 5% in 2023 to a bounded formula in 2026' is supported only with the forum AIP, which should be cited. The quorum fell to about 174M ARB at adoption, from about 216M [reasoned arithmetic]. The formula can rise to 450M as delegation grows, so say 'was lowered, most recently in 2026 to 50% of delegated votes'.
(3) The 'abstain' counting step dates from 2024-03-07 (commit 0fe8011).

**Quote and number checks.** Verbatim [source]:
- Arbitrum §3: 'Performing any Emergency Action requires a 9-of-12 approval', 'with no delay', and 'The ArbitrumDAO is able to curtail or eliminate the Security Council's power to perform Emergency Actions via approval and implementation of a Constitutional AIP'.
- Constitutional AIPs go through Phases 4-7; non-constitutional AIPs bypass Phases 5-6.
- Threshold 1 is the same simple majority for both.
- voting.rst: 'the amendment rules themselves are subject to amendments'.
- Nomic Rules 109, 110 and 115 are verbatim.
- Reduction AIP: 'This proposal itself will be subject to the existing 5% quorum to pass'. This confirms that the process lowered its own threshold.
- DVP AIP: 'At the current DVP of 348.61m ARB'; the old quorum was '~62% of DVP'.

**Notes.** The core conclusion follows from the sources and I agree with it [reasoned]:
- In Nomic, Tezos and Arbitrum the higher tier is the same electorate under a stricter rule.
- Arbitrum's stricter rule has been relaxed by the process it constrains.
- So the precedents support tiering but do not supply a separate higher-authority process.
'Erosion, not freezing' is a fair [reasoned] reading.

**Sources re-opened.**
- Suber 1990 DASH (sha256 db46a2e7...)
- Octez voting.rst at 1c42cbb6 (sha256 e2abc660...)
- Tezos white paper (sha256 be7663e0...)
- Arbitrum constitution at 7cea494 (sha256 1211997e...) plus its history commits
- Arbitrum forum DVP implementation AIP (sha256 03405966...)
- Arbitrum forum threshold-reduction AIP (sha256 6ba9a83f...)
