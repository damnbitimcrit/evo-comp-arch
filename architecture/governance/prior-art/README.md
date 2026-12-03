# Governance prior art (Recursive evolution workstream)

**What this is.** 81 precedents in eight clusters, beyond what the Prior-art session had already verified (Nomic, Tezos, Arbitrum, the SEP statements of Gödel II and Löb, CakeML, Milawa, tiling agents: see `evidence/prior-art/claims.md` on `ws/prior-art`, and this session's re-verification of those records in `architecture/proposals/2026-12-02-recursive-evolution-prior-art-f13f14-reverification.md`). Each item was researched by one agent from primary sources and then source-checked by a second agent, which re-opened at least one primary source per item.

- **Ledger:** the item-by-item ledger, with each researcher's text and the checker's findings side by side, is kept in the project's private repository.
- **Checker outcome:** full agreement on 42 of 81 items (27 of the first 63; 15 of the 18 in `partial` and `signing`). Of the others, the checker confirmed the source facts and quotes in nearly every case and disputed the researcher's *reasoned lessons* or locations; a few factual corrections matter (Compound proposal 289's content, the size of Compound's guardian multisig, a misattributed Build Finance detail). That pattern is itself evidence for Q2: a second reader of the same family mostly agrees on what a source says and often disagrees on what it means.
- **Source rules:** the owner's open-access waterfall; no shadow libraries. Löb 1955 and Feferman 1960 could not be reached through any legal route and rest on secondary sources (SEP and others), as the ledger says.
- **Partial adoption** (cluster `partial`, 9 items) is summarised in `../notes/partial-adoption.md` §6; **signing and owner-exclusive authorization** (cluster `signing`, 9 items, with a design evaluation and the checker's critique) in the signing investigation, which is kept in the project's private repository.

Below, every precedent is cited by ledger id. "Confirmed" means the checker confirmed the source facts; a lesson marked *disputed* was corrected by the checker and is stated here in its corrected form.

## Q1. Changing the top rules without a frozen layer

| Precedent | What it shows | Ledger |
|---|---|---|
| **IETF BCP 9** amends itself through the ordinary standards process (8 RFCs in the BCP); process experiments exist (RFC 3933); procedural adequacy is appealed to the ISOC Board, outside the process | The top rules can change through the normal path when the checks are public review, consensus and an outside appeal. The researcher's "process rules are never staged" was contradicted by RFC 3933 | const-01, const-02 (lesson disputed) |
| **Unused change mechanisms rust shut** (GREASE, RFC 8701; RFC 9170) | A change path that exists only on paper becomes frozen in practice. The owner's path must be exercised (`../who-may-change-what.md`, R8) | const-06 |
| **The RFC maturity ladder collapsed**, and its periodic review gate was not run | Intermediate stages collapse when the next step costs more than it is worth; entry status becomes de facto adoption. A warning for `Experimental` | const-03 |
| **US Article V**: proposal and ratification by different bodies; the 1808 clauses entrenched only until a date | Two-body approval answers Q2; time-limited entrenchment is a frozen rule with an expiry | const-08 |
| **German Basic Law Art. 79(3)** with a separate court | The explicit frozen-layer model: an unamendable core, enforced from outside | const-09 |
| **India's basic-structure doctrine** | An outside reviewer struck down amendments that removed limits on the amending power. *Disputed*: one judge's conclusion, not shown to be the Court's holding | const-10 |
| **Ross's puzzle; Suber; Hart** | Under a pure inference model, the supreme rule of change cannot validate its successor, the legal twin of Löb. *Disputed* reading of Hart: the checker says the lesson misreads where the rule of recognition rests | const-11, const-12 |
| **DNSSEC root KSK rollover** (2017–2019, and 2026) | A top-level trust anchor changed twice without freezing: long overlap, telemetry from relying parties, a pre-committed back-out criterion, and a postponement when the telemetry said so | revise-05 |
| **RFC 5011** | The incumbent endorses its successor, which takes effect after a hold-down; adding trust is slow, revoking it is fast; a full compromise needs an out-of-band update (the outside authority again) | revise-06 |
| **TUF root rotation** | A threshold of the outgoing *and* the incoming keys signs each new root; versions are strictly consecutive | supply-06 |
| **Bootstrappable builds** | Shrink the irreducible trusted seed until people can audit it; everything above it is re-derivable | supply-05 |
| **Compound's Proposal Guardian** (2024) | A higher authority created against capture can cancel any proposal (the design post disclosed this; its narrower intended scope was policy only), and only governance can remove it. In October 2026 it cancelled proposal 619, which would have ended its own cancellation power. Two readings, both supported: the higher authority protected itself, a frozen layer in the making; or it did its job, because almost all of 619's votes in favour came from two addresses linked to one entity, the capture it exists to stop. Either way, scope enforced only by policy was advisory | chain-04 (multisig size and expiry corrected; both readings per the checker) |
| **MakerDAO's Emergency Shutdown Module** and governance delay | The ordinary layer set the separate authority's trigger threshold to infinity, and set its own delay (0 to 72 h to 16 h to 48 h). A higher authority whose parameters the lower layer controls is separate in name only | chain-08, chain-09 |

**Reading for ECA** [reasoned]. The precedents that changed their top without freezing it (IETF, DNSSEC, TUF) all combine three things: the incumbent takes part in choosing its successor, the change is slow and observable, and some party outside the process can stop it. Two failure shapes appear: a separate authority whose parameters the checked layer controls is neutralized (Maker); and a separate authority that alone decides its own removal can entrench itself, which is one reading of Compound. In the trilemma vocabulary (`../authority-model.md` §8), the working precedents are circular-with-an-outside-check, never purely circular [computed: `../graphs/trilemma.py ../graphs/authority-structures.json`, output in `../graphs/authority-structures.out`]: IETF, TUF, DNSSEC and Article V classify as circular and external; Nomic, Compound and Maker as purely circular; the German Basic Law as all three. ECA today classifies as purely external: every change above policies waits on the owner, which is the liveness dependency `../authority-model.md` measures in configuration C4. The precedents suggest the path from there: let the incumbent judge take part in its own succession (circular, tightening-only or dual-threshold as in TUF), and keep the owner as the outside check rather than the only path.

## Q2. Circular self-approval and how to measure independence

| Precedent | What it shows | Ledger |
|---|---|---|
| **Knight and Leveson 1986; Eckhardt and Lee 1985** | Independently developed versions fail together more than independence predicts; varying difficulty alone forces dependence | indep-01, indep-02 |
| **Measured redundancy gain** | Multiplying catch rates over-predicted the benefit of redundancy by orders of magnitude in one reported example. Never multiply verifiers' catch rates; measure the joint rate. *Scope corrected*: the figures are one example state | indep-04 |
| **Littlewood and Miller 1989** | Forced diversity can help, but nothing currently justifies assuming negative correlation | indep-03 |
| **Mutation testing** (DeMillo, Lipton and Sayward; Just et al. 2014) | A mutation score is meaningful only over non-equivalent mutants, and in one Java corpus about 17% of real faults coupled to no mutant: pair seeded defects with real historical defects | indep-06, indep-07 |
| **LLM self-preference** (Panickssery et al. 2024) | An evaluator recognizes and favours its own model's output; same-model review is weak evidence | indep-08 |
| **CAPA** (Goel et al. 2025); **correlated errors across 350+ LLMs** (Kim et al. 2025) | Use chance-adjusted error agreement, not raw disagreement; models agree about 60% of the time when both are wrong | indep-09, indep-10 |
| **Same-model self-verification** (Stechly et al.) | Measured false-acceptance rates of a model checking its own answers, against a sound external verifier | indep-11 |
| **Separation of duty** (Saltzer and Schroeder 1975; Clark and Wilson 1987) | Whoever may propose or execute must not certify the same thing: principle 12 in 1987's words | indep-12 |
| **FAA delegation and the Boeing 737 MAX** (House report 2020) | Circular self-approval through shared employer and incentives, not shared code | revise-09 |
| **Thompson 1984; Wheeler's diverse double-compiling** | The structural rule is that the candidate never runs in, builds or feeds the process that verifies it; "diverse" means no shared lineage for the effect in question | supply-01, supply-02, supply-03 |
| **Proof-carrying code; foundational PCC; seL4's assumptions** | When the proposer's output is a checkable certificate and the checker is small and owned by the consumer, sharing code with the proposer matters much less. *Disputed*: "strongest precedent" overclaims. seL4 lists what lies outside its proof, with sizes | logic-06, logic-07, logic-09 |
| **Rough consensus** (RFC 7282) | Objections must be addressed, not outvoted, so a majority of correlated verifiers cannot overrule one independent dissenter | const-04 |
| **Approvers never select themselves** (IETF NomCom) | Random, verifiable selection of approvers by a panel that cannot benefit | const-07 |
| **Beanstalk; Tornado Cash** | Approval weight bought and used in one step; an approval bound to an address, not to content, and not re-checked at execution | chain-01, chain-05 |

**Reading for ECA** [reasoned]. Together with the identifiability result (`architecture/limits-register/proposals/2026-12-02-recursive-evolution-entries.md`, RE-1), these settle how independence must be measured here: seeded known-bad items written outside the judges' lineage, joint miss rates measured directly with exact intervals, chance-adjusted agreement, and real historical defects beside the seeds. That is P1 of `../graphs/self-approval.md`.

## Q3. Revising trust in a defective judge

| Precedent | What it shows | Ledger |
|---|---|---|
| **DigiNotar 2011** | When the approval channel itself is compromised, the judge's own records cannot scope the damage; revocation was total | revise-01 (lesson corrected) |
| **Symantec distrust 2017–2018; CT-scoped distrust** | Staged, boundary-scoped distrust: approvals before an evidence boundary revoked on a schedule; transparency logging as a condition of continued trust | revise-02, revise-03 |
| **Certificate Transparency** (RFC 6962, RFC 9162) | Append-only logs make approvals auditable after the fact, so the affected set becomes a query | revise-04 |
| **Debian OpenSSL 2008** | When the defective process is reproducible and small, derive the affected set from the defect itself (regenerate every possible output) | revise-07 |
| **Retraction propagation** | Revocation does not propagate unless dependency links are recorded and checked; retracted papers keep being cited | revise-08 |
| **737 MAX changed-product rule** | Re-verification scoped to changed areas missed cumulative effects; the analysis approved one revision and the aircraft shipped another (a partial-adoption instance) | revise-10 |
| **xz-utils 2024** | The release authority was captured socially, and signatures authenticated the captured authority. Recovery re-verified everything it touched since gaining authority | supply-08, supply-09 |
| **Audius 2022** | After an audited contract was exploited: stop, regain authority, enumerate everything the defect could have changed | chain-10 |

**Reading for ECA** [reasoned]. `../trust/revise.py` computes the provenance closure these cases needed. They add three rules it does not yet have: classify the defect first (wrong judgment versus compromised channel: only the first can be scoped by the judge's own records); prefer an external log of approvals to the judge's records; and when the defective process is reproducible, derive the affected set from the defect.
