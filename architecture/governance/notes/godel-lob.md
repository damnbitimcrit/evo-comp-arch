# Why Gödel II and Löb matter here, and where they do not (audit B10)

**Status:** research note, 2026-12-02. It builds on two pieces of work it does not repeat: the Prior-art session's records PA-RES-01, F14, NEW-F13F14-01 and NEW-F13F14-02 (`evidence/prior-art/claims.md` on `ws/prior-art` @ `1fd8b0c`), and Formal's Theorem 23.2 with its corollaries (`architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L23-L30-L36.md` §L23.4 on `ws/formal` @ `09f4922`). Prior-art's F13F14 records were not passed through its own independent verifier (prior-art reader, `notes/reader-reports-2026-12-02/`); this session's prior-art workflow re-opens the primary sources (`prior-art/`, cluster `logic`).

**The answer in four sentences.** Gödel II and Löb limit one thing: a verifier whose approval is a *proof in its own formal theory* cannot certify a successor at least as strong as itself. Almost none of ECA's current verifiers work that way: they are decidable checks on bounded objects, statistical evidence, model checks of finite state spaces, or human decisions. For those, the corresponding limit is not Gödel II but the authorization regress (Formal's Theorem 23.1): every finite approval structure rests on a root it cannot certify from inside. Both results say the same thing to the doc's Q1, from two directions: the trust that lets judges evolve indefinitely has to come from outside the judges.

## 1. The results, with their hypotheses

Statements as Prior-art verified them from the Stanford Encyclopedia of Philosophy (Raatikainen, rev. 2025-10-08; Verbrugge, rev. 2024-03-04) [source, via PA F14 and NEW-F13F14-01]:

- **Gödel II.** A consistent, effectively axiomatized formal system that contains enough arithmetic cannot prove its own consistency.
- **Löb's theorem.** For such a system F, with a provability predicate satisfying the derivability conditions, `F ⊢ Prov_F(⌜A⌝) → A` if and only if `F ⊢ A`. "The instances of soundness (reflection principle) provable in a system are exactly the ones which concern sentences which are themselves provable in the system."
- **The Löbian obstacle** (Yudkowsky and Herreshoff 2013, early draft): "only strictly more powerful systems can prove a soundness schema over weaker systems".

Each hypothesis matters for ECA:

| Hypothesis | What happens if it fails |
|---|---|
| The approval is a **proof** in a formal system | The theorems say nothing. Tests, votes, reviews, statistical bounds and model checks of finite systems are not proofs in a theory about themselves |
| The system is **effectively axiomatized** | A system whose axioms cannot be listed by a program is not a verifier anyone can run |
| It contains **enough arithmetic** | Very weak systems escape: Willard's self-verifying systems prove a restricted form of their own consistency (prior-art lead, not yet opened) |
| **Consistency/soundness** is expressed by the standard provability predicate | Non-standard representations can make "consistency" provable: "one can prove the 'consistency' of F in F, if consistency is expressed in terms of Rosser's provability predicate" (SEP §3.1, re-opened by this session's independent check of Prior-art's records, 2026-12-02) |

## 2. Which ECA judgments are bound

| ECA judgment | Kind | Bound by Gödel II / Löb? | The limit that does apply |
|---|---|---|---|
| Residual checks for a linear solve (exp-framework) | Decidable computation with a certified error bound | No | The bound's derivation (audit B4, B6); the regress |
| Patch allowlist (audit A3; wp1's enforcement parity) | Decidable syntactic check | No | Rice's theorem for anything beyond syntax (doc's limits register); the regress |
| Conformance vectors; blind implementations (Formal) | Tests | No | Tests encode the author's intent (`formal.md`): they cannot catch a wrong intent |
| TLC and the Python explorers (Formal; this workstream) | Exhaustive search of a finite state space | No: deciding a finite model needs no provability predicate | The model can be wrong in the same way in both encodings (I7) |
| Mutation campaigns; confidence intervals | Statistical evidence | No | A judge's miss rate cannot be measured from its own verdicts alone; it needs ground truth from outside (seeded defects). That is an identifiability argument [reasoned], not Löb |
| Owner decisions; reviews | Human or agent judgment | No | Formal's Theorem 23.1: the root's soundness is assumed |
| **A verifier that proves, in its own logic, that its successor is sound** | Proof-based self-certification | **Yes** | Theorem 23.2: it cannot approve a successor whose theory contains its own, "not even an unchanged copy of itself" |
| **A Generation 3 system that adopts a change to its own verifier because it has proved the change sound** | Same | **Yes** | Same |

So the theorems do not bind what ECA runs today. They bind the Generation 3 aim at the point where it would matter most: a system that improves its own verifiers *by proving the improvements sound*.

## 3. The three ways around, and what each costs

Prior-art (NEW-F13F14-01) and Formal (L23.6) list the same sidesteps. In this workstream's terms:

| Route | How it works | Precedent | Cost for ECA |
|---|---|---|---|
| **External checker, small trusted core** | A separate, logically stronger checker certifies the verifier; its own soundness is assumed, but its trusted core is small enough to inspect | CakeML and Milawa rest on HOL4's ≈1000-line kernel (PA F14) | The external checker is an outside authority: option 3 of the trilemma (`authority-model.md` §8). It must itself evolve, which moves the question up one level |
| **Conservative successor** | The current verifier checks a proof that the successor accepts nothing the current one rejects. This claims conservativity, not soundness, so Löb does not block it | Milawa's reflective extensions (PA NEW-F13F14-01) | The successor is never more permissive. This is R2's "tighten" in `who-may-change-what.md`. A judge evolved only this way can tighten until it rejects everything |
| **Decidable checks without self-reference** | Check bounded properties of each output, never the verifier's own soundness | Phase 04's patch checks; residual checks | Each output is checked, but nothing certifies the checker; its soundness is an assumption of the root |

A fourth, partial route (Fallenstein and Soares 2014, via PA NEW-F13F14-02): a descending hierarchy in which each theory proves the soundness of the next, weaker one. It allows a fixed number of self-modifications, and the chain is finite (Formal's Corollary 23.2.3). For the doc's "no permanent freezing", that is the logical form of the same problem: indefinite self-improvement of a proof-based verifier needs trust from outside, at intervals.

## 4. What this means for the three questions

- **Q1.** A proof-based verification layer that evolves only through its own proofs can either stay at its strength forever (conservative successors) or weaken step by step (descending hierarchy). Becoming stronger needs an outside checker. With Formal's Theorem 23.1 for non-proof approvals, this is why the doc's "separate, higher-authority process" is not a design convenience but a necessity, and why `authority-model.md` finds that without it every layer above policies freezes (configuration C4).
- **Q2.** Löb is the formal version of "a judge that trusts itself gains nothing": "A proof-based approver trusts its successor's verdict on an action only where it could already prove that verdict itself" (Formal, Corollary 23.2.1). Circular self-approval adds no assurance, even when it is sound.
- **Q3.** When a proof-based verifier is found unsound, everything it proved is suspect, and so is every successor it admitted, because the admission was itself a proof in the unsound system. That is the transitive re-verify rule (`trust/README.md`), with the strongest possible justification.

## 5. Proposed doc text

See `architecture/proposals/2026-12-02-recursive-evolution-doc-edits.md`, edit E3. It takes Prior-art's NEW-F13F14-01 text and adds one sentence on scope: "These results bind formal proofs only. Most of ECA's verifiers are decidable checks or statistical evidence; for them, the corresponding limit is that every finite approval structure rests on a root it cannot certify from inside (Formal's Theorem 23.1)."

## 6. The primary-source check (cluster `logic`)

The deeper sources were researched and source-checked (`../prior-art/ledger.md`, cluster `logic`, 10 items, 2 fully agreed; the checker confirmed the source facts and corrected most of the lessons). What it changes here:
- **Löb 1955 and Feferman 1960 could not be reached through any legal route**; their statements rest on the SEP entries and other secondary sources (logic-01, logic-02). §1's statements are unaffected; their evidence class stays "secondary reference work".
- **Bounded self-trust is real but narrow.** Pudlák's results (1986, primary scan) let a system prove bounded, finitistic consistency statements with short proofs (logic-03), and Critch's resource-bounded Löb theorem shows that a bounded verifier proving a *uniform* self-trust schema still ends up proving the conclusion outright (logic-04, with a notation correction). For ECA: a resource-bounded verifier may certify bounded statements about itself; it does not escape Löb for a uniform schema.
- **Willard's self-verifying systems exist** but are too weak for ECA's verifiers (logic-05). The checker corrected the researcher's inference about the doc's wording; this note's table row on weak systems stands.
- **Proof-carrying code and foundational PCC** (logic-06, logic-07) are the first sidestep done well: a small checker owned by the consumer. The checker rejected the claim that PCC is the "strongest" precedent for sharing everything with the proposer.
- **seL4 lists what lies outside its proof**, including the consistency of the logic and the proof checker, with sizes (logic-09). That is the practice this note recommends: every approval should carry its assumption manifest.
