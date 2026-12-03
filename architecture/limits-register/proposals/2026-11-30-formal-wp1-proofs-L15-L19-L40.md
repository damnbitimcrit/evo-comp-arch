# Proofs and categories owed for wp1's limits WP1-L15, WP1-L19 and WP1-L40

- **Date:** 2026-11-30 · **Session:** `formal` (Formal architecture workstream, branch `ws/formal`)
- **Status:** proposals only. Nothing here is in the register, and adoption is the owner's call. The JSON blocks are entries proposed for `../register.json`. They are not written there.
- **Owed, per wp1:** L15 "category: Formal"; L19 "category: Formal"; L40 "statement: Formal". [source: wp1 §3, rows L15, L19, L40]
- **Read in full:**
  - wp1's limits file (*wp1*), `origin/ws/wp1:architecture/limits-register/proposals/2026-11-30-wp1-limits.md` at `4380b28fb5cb`, sha256 `857fe0096e8aeaba…`. Entries WP1-L15 (line 207), WP1-L19 (line 240) and WP1-L40 (line 414), with §1 to §3.
  - Its sources on the same commit: `architecture/proposals/2026-11-30-wp1-effect-commitment.md` (*EC*; §3.1 to §3.8, §8, §9 row 9, §12), `…-transactional-framework.md` (*TX*; §3.1 glossary, §3.2 fault model, §9) and `…-uncertainty-framework.md` (*UN*; §3.1 to §3.8, §5, §6, §8 row 2, §10 Q2, §11).
  - The design doc export (*doc*, sha256 `796ddf21c5258b0d…`): lines 26 to 29 (foundational rules 2 and 3), 67 to 84 (the limits register) and 375 (holding I/O).
  - This register's `README.md`, `schema.json`, `register.json` and `proposals/2026-11-30-formal-entries.md` (L1 to L11). The sibling `proposals/2026-11-30-formal-wp1-proofs-L08-L10-L14.md`, whose L108 refers to WP1-L15 and WP1-L19.
  - Formal's uncertainty spec `architecture/spec/uncertainty.md` at 1.0.0-draft.3: §3 (`corr`), §4, §6.5 (R-PROB-IND, R-MOMENTS, stochastic rounding). Also its reference `architecture/spec/uncertainty/reference.py` (`r_moments`, `r_prob_ind_delta`). Both are in the working tree, uncommitted, as read in this pass. Draft.3's text appeared during this pass, so an earlier reading here showed draft.2.
- **Executable checks:** [`2026-11-30-formal-wp1-proofs-L15-L19-L40/checks.py`](2026-11-30-formal-wp1-proofs-L15-L19-L40/checks.py). Run it as `python3 -I checks.py` from any directory. It uses the standard library only, exact rational arithmetic except for one seeded Monte Carlo run, and takes about 3 s. Its output is [`checks.out`](2026-11-30-formal-wp1-proofs-L15-L19-L40/checks.out). It exits non-zero if any expectation fails. All 33 expectations hold [computed]. sha256 of `checks.py` at the time of the run: `728aa873ad05771c6c70faa379218140d3ac47effff5109d206ac8c253e3d566`. The last check parses the JSON blocks in this file and validates them against `schema.json`'s entry rules. An adversarial verifier's independent checks are in [`verify_adversarial.py`](2026-11-30-formal-wp1-proofs-L15-L19-L40/verify_adversarial.py), with output in `verify_adversarial.out`: 14 of 14 hold [computed]. Its findings and changes are in §5.
- **Evidence tags:**
  - **[source]** a text opened in this pass and cited at a location.
  - **[computed]** a result of `checks.py`.
  - **[reasoned]** an argument. A complete proof written out here carries this tag too.
  - **[unverified]** recall, or a citation that was not opened.
- **Placeholder register ids:** `L115`, `L119` and `L140`, which are 100 plus wp1's number, as in the sibling files. `L219` is a second entry split out of WP1-L19 (200 plus 19). The curator renumbers them at filing.

## 0. Summary

| wp1 id | wp1's category | Verdict here | Category proposed | Placeholder |
|---|---|---|---|---|
| L15 Compensation is not restoration | "not settled; EC leaves it to Formal" | **Proved in a corrected form.** Read literally, wp1's "rules out" is false: a cascading abort *does* return a tracked observer to its pre-read state (to its counterfactual state only if the aborted reader is re-executed), and observers the effect did not change need nothing. Read as "by compensation", as its title and "rests on" suggest, it is true and is part (i) below. What holds: (i) no action confined to the target restores an observer that the effect changed (definitional); (ii) the target itself is restored only under an exact information condition K on the writes that ran in between. Against arbitrary writers, (ii) fails for every effect that changed the target. Part (ii) is Sagas' own point and is missing from wp1's wording | **Mathematical impossibility** (within the model) | `L115` |
| L19 Consumed resources are never restored | "not settled. Energy and wear suggest a physical basis, but none is argued" | **False as stated** for quota, and for energy that was stored rather than dissipated (19.3c). Quota comes back by refund. A refund is itself a compensation, so even wp1's narrower "by any rollback or compensation" fails for quota. A refilling rate limit (RFC 2697) returns the balance to its pre-attempt value, though not always to the value it would have had without the attempt (§2.3, verifier's note). Wear comes back where the medium can heal (a reported result; the primary is not opened). That refutes the title's "never", not the rules-out sentence, because healing is neither rollback nor compensation. True for elapsed time, and for work dissipated into the coldest reservoir available, each with a named physical basis. True by definition for a restore that copies back pre-images, for all four. "Rests on: outside every effect class" is wrong for quota, because a debit on someone's ledger is an outward effect | Split. **Physical limit** for time and dissipated work (`L119`). **Engineering constraint** for wear (`L219`). Quota is not a limit: it belongs in EC's effect taxonomy | `L119`, `L219` |
| L40 Independence is not visible in marginals | "claimed mathematical result; statement owed" | **Proved, with the statement made precise.** No procedure that reads only the marginal content of the bounds, even exact marginal laws, can soundly license an independence-based rule. For the root-sum-square rules, that holds exactly when two combined error terms are non-degenerate with nonzero coefficients. For R-PROB-IND on `prob` records, it holds exactly when at least two failure probabilities lie strictly between 0 and 1 and none equals 1 (Prop 40.3′, added by the verifier). Corollary: for stddev records the worst-case rule is attained, so nothing tighter is sound without non-marginal information. Draft.3's `src` licence is sound under a stated hypothesis H that no record can check, so it is rightly capped at `modelled`. Two refinements for draft.3 follow (§3.6) | **Mathematical impossibility** | `L140` |

The proposed fifth category **mathematical result** (owner decision F-D5) does not change any of these. Each primary statement *forbids* a goal under stated assumptions rather than bounding it. L40's corollary 40.2 is a mathematical result in F-D5's sense, but it is part of the same entry. [reasoned]

### Sources opened in this pass

Each source was downloaded into its own directory in the session scratchpad and read as text. Quotes from scanned PDFs (Sagas, BHG) are reconstructed from OCR and checked against the reading-order (`pdftotext -raw`) text.

| Short | Work | Retrieved from | sha256 (prefix) |
|---|---|---|---|
| Sagas | Garcia-Molina, Salem, "Sagas", *Proc. ACM SIGMOD 1987*, 249–259 (ACM front-matter line "0-89791-236-5/87/0005/0249") | cs.cornell.edu/andru/cs711/2002fa/reading/sagas.pdf | `7d49642d4871a855` |
| BHG1 | Bernstein, Hadzilacos, Goodman, *Concurrency Control and Recovery in Database Systems* (Addison-Wesley 1987), ch. 1 "The Problem", §1.2 "Recoverability", pp. 6–9 | microsoft.com/en-us/research/wp-content/uploads/2016/05/chapter1.pdf | `9c23c522a955fce5` |
| Survey | Elnozahy, Alvisi, Wang, Johnson, "A Survey of Rollback-Recovery Protocols in Message-Passing Systems" (the copy has no journal header; *ACM Comput. Surv.* 34(3), 2002, per EC) | dpss.inesc-id.pt/~ler/docencia/tfd0405/bib/RollbackRecovery.pdf | `d79b15a00c200e48` |
| EMS | Embrechts, McNeil, Straumann, "Correlation and dependency in risk management: properties and pitfalls", preprint dated November 1998. Published in Dempster (ed.), *Risk Management: Value at Risk and Beyond*, CUP 2002 [unverified: venue from recall] | people.math.ethz.ch/~embrecht/ftp/pitfalls.pdf | `2705fc20f5bad0de` |
| GUM | JCGM 100:2008, *Evaluation of measurement data — Guide to the expression of uncertainty in measurement*, §5.2 | bipm.org/documents/20126/2071204/JCGM_100_2008_E.pdf | `41bbf068fbc0d798` |
| Durrett | Durrett, *Probability: Theory and Examples*, Version 5, 11 January 2019, §2.1. The copy was fetched earlier today by the citation workflow (`cite/D-probability-E-definitions-check/durrett/`) and opened in this pass | services.math.duke.edu/~rtd/PTE/PTE5_011119.pdf | `aeac36cbf5e44c53` |
| Bennett | Bennett, "Notes on Landauer's principle, reversible computation, and Maxwell's Demon", arXiv:physics/0210005v2 (2003) | arxiv.org/pdf/physics/0210005 | `2bf1c386e945d3a9` |
| Crooks | Crooks, "Entropy production fluctuation theorem and the nonequilibrium work relation for free energy differences", arXiv:cond-mat/9901352v4 (1999) | arxiv.org/pdf/cond-mat/9901352 | `ecfd514f0963c68e` |
| RFC2697 | Heinanen, Guerin, "A Single Rate Three Color Marker", RFC 2697 (Informational), September 1999, §3 | rfc-editor.org/rfc/rfc2697.txt | `a5f862a1997cf6fe` |
| Spectrum | Chiu, "Flash memory survives 100 million cycles", *IEEE Spectrum*, 30 Nov 2012. Secondary: a news report of the IEDM paper | spectrum.ieee.org/flash-memory-survives-100-million-cycles (read through a fetch tool; no hash) | — |

**Not opened, and [unverified] wherever mentioned:**
- The IEDM 2012 paper itself: Lue et al. (Macronix), "Radically Extending the Cycling Endurance of Flash Memory (to > 100M Cycles) by Using Built-in Thermal Annealing to Self-heal the Stress-Induced Damage". IEEE Xplore 6479008 returned HTTP 418. *Verifier:* Crossref's metadata confirms the bibliographic record: DOI 10.1109/IEDM.2012.6479008, *2012 International Electron Devices Meeting*, December 2012, first authors Lue, Du, Chen, Chen. That confirms the paper exists, not what it says. Its content stays [unverified].
- Landauer (1961), the doc's source for D-4.
- A textbook statement of the Kelvin–Planck form of the second law, and the Gouy–Stodola lost-work theorem.
- Hoeffding (1940) and Fréchet (1957) themselves; EMS Theorem 4 states their result with a proof.
- Speculator, Time Warp and Rethink the Sync, which EC quotes. Their quotes are EC's and are not re-checked here.
- The integrality of transportation polytopes, which `checks.py` uses only to read its grid enumeration as exhaustive.

---

## 1. WP1-L15 · Compensation is not restoration

### 1.1 What wp1 states

- **Rules out:** "returning those who observed a compensated effect to their earlier state".
- **Rests on:** "the inverse acts on the target, not on whoever saw the effect".
- **Open:** "revocable effects with dependence tracking".
- **Category:** "not settled; EC leaves it to Formal". [source: wp1 lines 207–213]

The source rows:
- EC §9 row 9 says the same, citing Sagas §1.
- EC §3.2: "**Compensation is semantic, not a restore.**"
- EC E-1 trace 2: "The target is restored; the observer is not".
- EC §3.2, `COMPENSABLE` row: the declarer must supply an inverse that is "still valid after whatever others did to the target meanwhile (or the target is exclusively owned)". [source: EC lines 42, 68, 151, 314]

### 1.2 Model M15

[reasoned] The model follows TX §3.1 and EC §3.2 and §3.5.

- **State.** A product S = T × O₁ × … × O_k × X. T is the effect's target, O_i are observers, X is everything else.
- **Run.**
  - The effect applies f : T → T to the target.
  - Before compensation, a schedule of further steps runs. *Reads:* observer i updates O_i := g_i(O_i, v(T)), where v is the observer's view of the target. *Interleaved writes:* T := w(T) for some w in a class W of writers that the compensator does not know. *Observers' own steps:* on X or on one another.
  - Then a compensation runs. It has the current target value s and the effect's log, which holds the before-image t₀ and the effect's identity. It writes T := c(s, t₀).
- **Frame F.** A compensation writes T only. That is what makes it a compensation (EC §3.2, `COMPENSABLE`: "A declared inverse runs", by the sender).
- **Counterfactual run.** The same schedule and programs with the effect step deleted. Every read then sees the unaffected target, and every later step is computed from that.
- **Restoration (R).** After compensation, the global state equals the counterfactual state at the same point. Two weaker criteria:
  - **(R_T):** the target alone equals its counterfactual value.
  - **(R_sem):** an application-defined equivalence holds. Sagas' "semantic" undo is this criterion.

"Earlier state" in wp1's wording must mean the counterfactual state. The literal pre-effect state would also erase the observer's unrelated progress. [reasoned]

### 1.3 Statements and proofs

**Proposition 15.1 (observers).** [reasoned] Under F, suppose that at the compensation point some observer's state differs from its counterfactual state. Then (R) fails for every compensation c.

*Proof.* c writes only T. The O_i coordinate differs before c and is unchanged by c. ∎

The proposition is definitional. Its content lies in when the hypothesis holds:
- It holds as soon as an observer read a changed value v(f(t₀)) ≠ v(t₀) and its update distinguishes the two values.
- An observer that records its inputs (a log, a person, a peer that passes the value on) distinguishes every changed read. [reasoned]
- The classical statement of this half is BHG's split of an aborted transaction's effects: "The effects of a transaction T are of two kinds: effects on data, that is, values that T wrote in the database; and effects on other transactions, namely, transactions that read values written by T. Both should be obliterated." BHG removes the second kind "by aborting the affected transactions" (cascading abort). Once a reader has committed, "Either way we are doomed". For terminal output read by a user, "the DBS doesn't know about this dependency … and therefore isn't in a position to ensure automatically that the cascading abort takes place". [source: BHG1 §1.2, pp. 6–8]
- The survey: "the outside world cannot be relied on to roll back … an automatic teller machine cannot recover the money that it dispensed to a customer". [source: Survey §2.3]
- Sagas states the observer half as a design choice: "When a compensating transaction C_i is run, no effort is made to notify or abort transactions that might have seen the results of T_i before they were compensated for by C_i". [source: Sagas §1, p. 250]

**Theorem 15.2 (the target, against unknown interleaved writes).** [reasoned] Fix f and a class W of possible interleaved writers. A compensation c : T × T → T, reading the current value s = w(f(t₀)) and the before-image t₀, achieves (R_T) for every t₀ ∈ T and every w ∈ W if and only if:

> **(K)** for all t₀ ∈ T and w₁, w₂ ∈ W: w₁(f(t₀)) = w₂(f(t₀)) ⇒ w₁(t₀) = w₂(t₀).

*Proof.*
- (⇒) If K fails at (t₀, w₁, w₂), both runs present the same input (s, t₀) to c. c returns one value, but (R_T) needs w₁(t₀) in one run and w₂(t₀) ≠ w₁(t₀) in the other.
- (⇐) Define c(s, t₀) := w(t₀) for any w ∈ W with w(f(t₀)) = s. K makes this well defined. Set c arbitrarily on the remaining inputs. ∎

**Corollaries.** [reasoned; each checked exhaustively in `checks.py`, §1.7]

- **(a) Exclusive ownership,** W = {id}. K holds trivially, and the before-image c(s, t₀) = t₀ works.
- **(b) Fixed inverse,** c independent of t₀, with id ∈ W. c∘f = id forces f to be injective. If f is also surjective, which is automatic for an injective f on a finite T, then c = f⁻¹ is forced, and it restores against w if and only if f∘w = w∘f. So on a finite target, without a before-image, compensation works exactly when the effect commutes with the interleaved writes.
  - *Corrected by the verifier:* on an infinite target, commutation is sufficient for a bijective f, but it is not necessary for an injective, non-surjective f. Counterexample on Z: f(t) = 2t, W = {id, +1}, c(n) = ⌈n/2⌉. Then c restores against both writers although f∘w ≠ w∘f [computed: `verify_adversarial.py` V1, on |t| ≤ 10⁴]. The general condition is that some left inverse c of f satisfies c(w(f(t))) = w(t) for every t and every w ∈ W. The finite case was re-checked exhaustively on |T| = 4 (V1).
- **(c) Arbitrary writers,** W = T^T with |T| ≥ 2. K holds if and only if f = id. *Proof:* if f(t₀) ≠ t₀, take w₁ ≡ a, and let w₂ send f(t₀) to a and t₀ to some b ≠ a. ∎ Against an adversarial or unknown interleaving, then, no compensation from (current state, before-image) undoes an effect that changed the target.
- **(d) Writing the before-image** restores against {id, w} if and only if w = id. Otherwise it erases the interleaved work (a lost update). Sagas: "C_i cannot simply store in the database the number of seats that existed when T_i ran because other transactions could have run between the time T_i reserved the seat and C_i canceled the reservation". Its compensation "subtract[s] one from the number of reservations", which is corollary (b) for the commuting class {+k}. [source: Sagas §1, p. 250]
  - *Verifier's note:* that reading holds only while no interleaved transaction's action depends on the count. Sagas' compensation also does "some other checks", and a capacity check is the usual one. Suppose the other customers book only if a seat is free. Then the writer does not commute with the booking. At the last free seat both runs show the same count, so K fails, and no compensation from (count, before-image) restores the counterfactual count. "Subtract one" leaves empty a seat that the run without the saga sold [computed: `verify_adversarial.py` V3, capacity 5].
- **(e) Deposit then interest** on Z₁₂: f = +1, W = {id, ×2}.
  - The fixed inverse −1 is wrong for every t₀, because 2(t₀ + 1) − 1 ≠ 2t₀.
  - A compensation that reads the before-image can tell which writer ran in 11 of 12 states. At t₀ = 11 both writers give s = 0, so K fails and no compensation works for every t₀. [computed]

### 1.4 Verdict on wp1's wording, and the strongest true version

- **Read literally, "rules out" is false.**
  - Observers inside a recoverable domain whose reads are tracked are returned to their pre-read state by cascading abort (BHG1 §1.2's example restores y "to 1", its initial value). That meets wp1's literal "earlier state". That is not compensation, but wp1's sentence does not say "by compensation".
  - *Corrected by the verifier:* returning them to the *counterfactual* state, the reading adopted in §1.2, also needs the aborted readers to be re-executed. In §1.7's model, abort alone matches the counterfactual in only 192 of 384 cases [computed: `verify_adversarial.py` V2]. Read with its title and "rests on", wp1's sentence means "by compensation". Under that reading it is true, and it is part (i): definitional. So "false" applies to the literal wording only.
  - Observers whose state does not depend on the changed value need nothing.
  - Counterexamples: §1.7 item 2. [computed; source: BHG1 §1.2]
- **"Rests on" is right but incomplete.** It needs three further assumptions: the observer is outside every domain the recovery can restore, it read a changed value, and its state depends on that value. [reasoned]
- **The entry misses half its own source.** Sagas' sentence is about the *target*: compensation "does not necessarily return the database to the state that existed when the execution of T_i began". [source: Sagas §1] EC's `COMPENSABLE` row encodes the condition only in prose ("still valid after whatever others did … or … exclusively owned"). Theorem 15.2 makes it exact. EC's trace 2 says "The target is restored", which holds only under K. [reasoned]

**Strongest true version.** [reasoned]
- A compensation, being an action confined to the target:
  - (i) never returns an observer that the effect changed to its counterfactual state;
  - (ii) returns the target to its counterfactual state if and only if condition K holds for the writes that ran in between. Exclusive ownership and commutation are the standard sufficient cases. Against arbitrary writers, no effect that changed the target can be undone this way.
- Restoring an observer needs either an action *on the observer* or that the observation never happened:
  - An action on the observer means its cooperation (EC's `REVOCABLE` promise 2) or the observer being inside a domain you can restore, with its reads tracked (cascading abort, then re-execution of the aborted readers). Either way, transitively, through whatever it passed on.
  - The observation never happening means a hold, or cascadeless execution.

### 1.5 Assumptions, and the ways around

Each way around drops exactly one assumption. [reasoned]

| Assumption | Dropped by | Cost or bound |
|---|---|---|
| A15.1 Frame: recovery writes the target only | Act on the observers too. Revocation by a cooperating receiver (EC §3.7, promise 2), or cascading abort of tracked readers (BHG1 §1.2) followed by their re-execution | Dependence tracking. Unbounded cascades: WP1-L18, and BHG's "uncontrollably many transactions being forced to abort" [source: BHG1 §1.2]. Reach ends at observers outside every recoverable domain, such as people, physical processes and peers that do not cooperate [source: BHG1 §1.2, "Terminal I/O"; Survey §2.3]. A recall never overtakes consequences already in flight (L108 §1.4, D-5) |
| A15.2 The observer read before the compensation | Hold the effect until commit (EC E-1 case (a)). Cascadeless execution: "every transaction reads only those values that were written by committed transactions" [source: BHG1 §1.2] | Output-commit latency: L2 / WP1-L09, WP1-L13 |
| A15.3 The read value changed, and the observer's state depends on it | Effects whose visible part is unchanged (`REPLAYABLE`'s orphan- and disclosure-harmless conditions). Observers that act only on committed status | A declaration is a claim (EC §3.6) |
| A15.4 The interleaved writes are not determined by (current state, log) | Exclusive ownership (K trivially). Commuting effects, for example counters or escrow (corollary b). Logging the interleaved writes so that they can be undone and redone: the target then sits inside a recoverable domain, and this is rollback and re-run, not compensation | Locking or ownership costs concurrency. Commutation restricts operation semantics |
| A15.5 Restoration means state equality with the counterfactual | Accept a semantic criterion (R_sem), as Sagas does: compensation "undoes, from a semantic point of view, any of the actions performed by T_i" [source: Sagas §1] | The criterion must be stated per effect, and it is a claim |

### 1.6 Category, with justification

The doc's test is what can revise an entry: "Physical limits can be revised by new evidence. Mathematical results cannot be overturned, only sidestepped by changing their assumptions" (doc:67). Engineering limits are "research objectives, not permanent architectural restrictions" (doc:29). [source: doc]

- **Not a physical limit.**
  - No law of nature forbids un-observing. The obstacle is reach: whether the recovery can act on the observer.
  - The survey's outside-world process is a modelling choice: it "cannot be relied on to roll back" [source: Survey §2.3].
  - The same line was drawn for L108 (sibling file §1.4). [reasoned]
- **Not an engineering constraint as stated.**
  - No engineering progress makes an action on the target change an observer's state, or makes (current state, log) determine an unknown writer.
  - Engineering widens reach (A15.1), shortens holds (A15.2) or restricts semantics (A15.4). Each of those changes an assumption. [reasoned]
- **Not an open question.** Both parts are proved. [reasoned]
- **Mathematical impossibility, within model M15.**
  - Part (i) is definitional, like L108 and Formal's L10.
  - Part (ii) is an exact information criterion: Theorem 15.2 with corollary (c). That is the part with content.
  - Under F-D5 the category is unchanged: the entry forbids rather than bounds. [reasoned]
- **Keep it separate from L108.**
  - L108 says a restore cannot undo a released effect. One of its sidesteps is compensation (L108 A8.3).
  - L15 bounds that sidestep. Its "stays open" list (revocation, cascading abort, hold) differs from L108's, so merging would hide which assumption each sidestep drops. [reasoned]

### 1.7 Executable checks [computed]

`checks.py`, functions `l15_observers()` and `l15_target()`; output in `checks.out`.

1. **Proposition 15.1, on every small instance.**
   - Instances: T = Z₃, O = {0, 1}, all 27 effects, all 64 observer update rules, all 6 initial states, and 28 compensations (every fixed map T → T, plus "write the before-image"). That is 10,368 scenarios.
   - Results: no compensation restores a changed observer. The observer is changed in 3,456 scenarios. With no interleaved writer, the before-image restores exactly the other 6,912.
2. **The ways around (A15.1, A15.2).** A tracked observer whose abort cascades, and a hold, restore every scenario.
   - *Verifier's note:* both checks compare the counterfactual observer state with its own defining expression. `checks.py` sets `o_cf = g[o0 * 3 + t0]` and then tests `g[o0 * 3 + t0] == o_cf`, so they pass by construction and test nothing. The cascade check also assumes re-execution: abort alone matches in 192 of 384 cases (V2). The "recording observer" line in item 1's output is the same kind of identity, (a ≠ b) = ((a,) ≠ (b,)). These are encodings of the definitions, not evidence.
3. **Theorem 15.2, |T| = 2.** Full brute force over all 16 compensations c : T × T → T, for every effect and every nonempty writer class. The existence of a restoring c equals K in 60 of 60 cases.
4. **Theorem 15.2, |T| = 3.** Every effect, and every writer class of size 1 or 2 (378 classes). Brute force over all values of the cells of c that the restoration condition reads. Existence equals K in 10,206 of 10,206 cases. A restoring compensation exists in 6,318.
5. **Corollaries (b), (c), (d), over Z₃.**
   - (c): K holds against all 27 maps only for f = id.
   - (b): the fixed inverse works if and only if f is bijective and commutes with w (6 × 27 cases). The 21 non-injective effects have no fixed inverse.
   - (d): the before-image works if and only if w = id.
6. **Sagas' airline example and deposit/interest, on Z₁₂.**
   - Airline: "subtract one" restores the count against every +k. The stored count fails for every k ≠ 0.
   - Deposit and interest: K fails only at t₀ = 11, and −1 is wrong for every t₀.

These checks confirm the encoding of a definitional statement (part i) and an exact criterion (part ii) on finite instances. They are not independent evidence for the model's assumptions. [reasoned]

### 1.8 Proposed register entry

```json
{
  "id": "L115",
  "title": "Compensation acts on the target, not on its observers, and restores the target only when the interleaved writes allow it",
  "category": "mathematical-impossibility",
  "rules_out": "(i) Returning, by any compensation (an action confined to the effect's target), an observer that the compensated effect changed to the state it would have had without the effect. (ii) Returning the target itself to that counterfactual state, from its current value and the effect's before-image, when the writes that ran in between are not determined by them: a compensation exists if and only if, for every before-image t0 and possible writers w1, w2, w1(f(t0)) = w2(f(t0)) implies w1(t0) = w2(t0) (condition K). Against arbitrary interleaved writers, no effect that changed the target can be compensated back to the counterfactual target",
  "rests_on": "Model M15: the compensation writes only the target (frame); the observer is outside every domain the recovery can restore and does not cooperate; it read a value the effect changed, and its state depends on that value; restoration means equality with the run without the effect; the compensation knows the interleaved writes only through the target's current value and the log. Part (i) is definitional. Part (ii) is an exact information criterion. No physical law is involved. Classical forms: Sagas section 1 (compensation 'does not necessarily return the database to the state that existed'; 'no effort is made to notify or abort transactions that might have seen the results') and Bernstein, Hadzilacos and Goodman section 1.2 (effects on data versus effects on other transactions, the latter removed only by cascading abort)",
  "stays_open": "Act on the observers instead of only the target: revocation by a cooperating receiver (EC REVOCABLE, promise 2) or cascading abort of tracked readers followed by their re-execution, at the cost of dependence tracking and unbounded cascades (WP1-L18), and only within reach (people, physical processes and uncooperative peers stay out). Prevent the observation: hold until commit (EC E-1 case (a); cost L2 / WP1-L09, WP1-L13) or cascadeless execution. Effects whose visible part does not change, or observers that act only on committed status. For the target: exclusive ownership, effects that commute with the interleaved writes (counters, escrow), or logging the interleaved writes so that the target is rolled back and re-run (then it is rollback, not compensation). Or accept a stated semantic equivalence instead of state equality, as Sagas does",
  "evidence": [
    "Proposition 15.1 (frame, one line) and Theorem 15.2 with corollaries: exclusive ownership; on a finite target, a fixed inverse works iff the effect is bijective and commutes with the writers (on an infinite target a non-surjective effect can have a working fixed left inverse without commuting); against all writers only the identity; the before-image erases interleaved work [reasoned: architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L15-L19-L40.md section 1]",
    "Sagas, SIGMOD 1987, section 1, p. 250: compensation is semantic; 'C_i cannot simply store in the database the number of seats that existed when T_i ran because other transactions could have run'; readers are not notified or aborted [source]",
    "Bernstein, Hadzilacos, Goodman 1987, section 1.2: both kinds of effect 'should be obliterated', readers by cascading abort; for terminal output 'the DBS doesn't know about this dependency'; cascadeless executions read only committed values [source]",
    "Exhaustive checks: 10,368 observer scenarios x 28 compensators; criterion K equals brute-force existence in 60 of 60 (|T|=2) and 10,206 of 10,206 (|T|=3) cases; Sagas airline and deposit/interest examples [computed: 2026-11-30-formal-wp1-proofs-L15-L19-L40/checks.py, l15_observers(), l15_target()]",
    "wp1's wording ('returning those who observed a compensated effect to their earlier state') is false read literally (cascading abort returns tracked observers to their pre-read state, and with re-execution to their counterfactual state), true read as 'by compensation', and omits the target half; corrected here [reasoned]",
    "Adversarial verification: fixed-inverse corollary fails on infinite targets; cascading abort needs re-execution to reach the counterfactual; Sagas' airline example with a capacity check fails K [computed: 2026-11-30-formal-wp1-proofs-L15-L19-L40/verify_adversarial.py, V1-V4]",
    "Category: physical limit rejected (the obstacle is reach, not a law of nature); engineering constraint rejected as stated (engineering changes the assumptions: reach, hold time, operation semantics) [reasoned]"
  ],
  "status": "proposed",
  "origin": "WP1-L15 (origin/ws/wp1:architecture/limits-register/proposals/2026-11-30-wp1-limits.md; EC section 9 row 9); statement, proof and category in architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L15-L19-L40.md. Placeholder id"
}
```

---

## 2. WP1-L19 · Consumed resources are never restored

### 2.1 What wp1 states

- **Rules out:** "recovering, by any rollback or compensation, the time, energy, quota or media wear a discarded attempt consumed".
- **Rests on:** "those costs are outside every effect class".
- **Open:** "accounting for them in the cost model rather than restoring them".
- **Category:** "not settled. Energy and wear suggest a physical basis, but none is argued".
- **Source:** "EC review only". [source: wp1 lines 240–246]
- EC's text: "So is what every operation consumes whatever its class: time, energy, quota, media wear; an `INTERNAL` write still wears the medium." [source: EC line 85]

### 2.2 Model M19

[reasoned] M19 extends L108's model (sibling §1.2):

- **State.** (i, o, r). i is the recoverable domain R(t), o the outside, and r a vector of four resource quantities:
  - τ: the real time on the clock against which deadlines and latency are judged. The guest's clock is in i. This clock is not.
  - Σ: the entropy exported to the environment, a heat bath at temperature T₀, with dissipated heat Q = T₀·ΔΣ.
  - u: the physical wear state of a medium, for example consumed program/erase cycles.
  - q: a quota balance on a provider's ledger. This is part of o.
- **Operations.** A restore ρ_g maps (i, o, r) to (g, o, r′). Like every physical step, it advances τ and Σ, and it writes pre-images, which advances u on a wearing medium. A compensation is an effect: it changes o, and it also advances τ and Σ.
- **"Restored".** Some later sequence of operations, by the machine or by any party, returns a quantity to its pre-attempt value. "Restored by rollback or compensation" restricts that sequence to the machine's restore and compensation operations.

### 2.3 Statements and proofs

**Proposition 19.1 (rollback; definitional).** [reasoned] A restore returns none of τ, Σ, u or q.

*Proof.* τ, Σ and u are not in R(t), and q is in o. A restore writes R(t) only (L108, Prop 8.1), and as a physical step it advances τ and Σ. ∎ Compensation, as an effect, changes o and so could change q. Whether one exists is a property of the provider, not of the machine (19.4).

**Proposition 19.2 (elapsed time).** [reasoned] Suppose an attempt starts at τ_s and is discarded at τ_a. Any result produced by a later attempt of duration d is delivered no earlier than τ_a + d. Its latency is therefore at least (τ_a − τ_s) + d.

*Proof.* The later attempt is a response to the discard, so the discard lies in its causal past. No operation influences events in its own causal past. ∎

- The premise is causality: a response does not precede its cause. [reasoned] *Corrected by the verifier:* the first text called this "the same physics behind the doc's D-5 ('Speed of light … Relativity')" [source: doc:75]. D-5 rests on the finite signal speed. 19.2 does not use it, and the causal order it does use holds in Newtonian physics too. The rest of the proposition is arithmetic: a later attempt starts at or after τ_a and takes d.
- An alternative started in parallel *before* the discard does not recover time. It spends energy and hardware instead. That way around drops the premise that attempts run in sequence. [reasoned]

**Proposition 19.3 (dissipated work).** [reasoned, on the sources cited]

- (a) Heat Q dissipated into the bath at T₀ during the attempt exports entropy Q/T₀ > 0 to the bath. Getting that work back as work, from that bath alone, requires an entropy production of −ΔΣ.
  - *Corrected by the verifier:* the first text equated Q/T₀ with the entropy production ΔΣ. Crooks' ω (eq. (6), p. 3) also counts the change in the system's own entropy, so the two are equal only when the system ends in the distribution it started in. [source: Crooks eq. (6)] [reasoned]
  - Crooks' fluctuation theorem gives P_F(+ω)/P_R(−ω) = e^{+ω}. Here ω is the entropy production over the interval (in units of k), P_F is its distribution under the forward driving and P_R under the time-reversed driving. [source: Crooks eq. (2), p. 1; eq. (1) is the general form, P(+σ)/P(−σ) ≃ e^{τσ}] So a reversal producing −ω under the time-reversed driving is e^{−ω} times as likely as the forward production of +ω. [reasoned, from eq. (2)]
  - *Hypotheses, added by the verifier* (the first text named only the dynamics): a finite classical system coupled to one heat bath of constant temperature; stochastic, Markovian dynamics satisfying the microscopic reversibility condition eq. (5); and a process in which "the system begins and ends in equilibrium or the system begins and ends in the same time symmetric nonequilibrium steady state". [source: Crooks §II, pp. 2–3] A running computer meets the last condition only approximately, as a steady state. [reasoned]
  - *Any later action, added by the verifier:* eq. (2) speaks of the time-reversed driving only. For any later process that meets the same hypotheses, Crooks' eq. (4), ⟨e^{−ω}⟩ = 1, together with Markov's inequality gives P(ω ≤ −ζ) ≤ e^{−ζ}. That is the form "no later action" needs. [source: Crooks eq. (4), p. 2; the Markov step is reasoned] Both forms were checked on an exact two-level toy with heat-bath dynamics. Without the equilibrium start the bound fails: a system that starts with stored free energy gives a negative βW − βΔF with certainty, which is case (c) [computed: `verify_adversarial.py` V8].
  - For Q = 1 nJ at 300 K, ω ≈ 2.4·10¹¹ and the ratio is about 10^(−1.05·10¹¹). For Q = 10⁻²⁰ J the ratio is about 10^(−1.05). [computed]
  - So the "never" of the second law is exact in the limit and practically exact for macroscopic heat. For heat of a few kT it is only a strong bias.
  - *The coldest reservoir, added by the verifier:* the argument assumes that the bath at T₀ is the coldest reservoir available. Suppose heat Q is rejected at T₀ while a reservoir at T_c < T₀ is available. A heat engine can then turn up to Q(1 − T_c/T₀) of it back into work, because rejecting Q_c at T_c needs Q_c/T_c ≥ Q/T₀ (Clausius). Only T_c·Q/T₀ is lost for good. For a chip at 350 K over a 300 K ambient, 14% is recoverable in principle [computed: `verify_adversarial.py` V6] [reasoned]. "Never" therefore holds for heat already at the coldest reservoir, the environment, and for the rest only beyond the Carnot fraction. This is assumption A19.7.
- (b) The restore itself overwrites the discarded state. Where that state is not retained and is not determined by retained information, the overwrite is logically irreversible.
  - "any logically irreversible manipulation of information, such as the erasure of a bit … must be accompanied by a corresponding entropy increase in non-information-bearing degrees of freedom" (Landauer's principle). [source: Bennett, abstract] That is at least kT ln 2 per bit, about 2.87·10⁻²¹ J at 300 K. [computed] This matches the doc's D-4.
  - *Corrected by the verifier:* the floor counts bits of *entropy*: the Shannon entropy of the discarded state given what is retained. It does not count stored bits, and it is an energy only when that entropy leaves as heat into a bath at T. A 4 KiB page of independent bits with P(1) = 0.01 has a floor of 7.6·10⁻¹⁸ J, not 9.4·10⁻¹⁷ J [computed: `verify_adversarial.py` V7]. Bennett adds that the entropy increase "need not" take the form of heat, "since entropy can be exported in other ways, for example by randomizing configurational degrees of freedom in the environment". Erasing random data is "thermodynamically reversible", an entropy transfer. [source: Bennett pp. 1, 4]
  - The floor is negligible beside today's costs: 9.4·10⁻¹⁷ J for a fully random 4 KiB page, 2.5·10⁻¹¹ J for 1 GiB. [computed] The doc: "today's chips sit many orders of magnitude above the limit". [source: doc:74]
  - The floor applies only to the part that no retained information determines. Bennett: "it is always possible to globally reprogram any computation that saves a copy of its input as a sequence of logically reversible steps, and therefore to perform it in a thermodynamically reversible fashion". [source: Bennett p. 4] A deterministic attempt from a retained checkpoint and a retained input log could therefore be uncomputed rather than erased. Only nondeterministic inputs and injected faults carry an erasure cost. *Corrected by the verifier:* that cost is incurred only when the information is eventually erased. Keeping it, or moving it into blank memory, defers the cost to space. The first text said "unavoidable". [reasoned]
- (c) Energy that was *stored*, not dissipated, is not covered by (a), for example charge on a node. Thermodynamically reversible (adiabatic) operation can in principle return it. So "energy is never restored" is false as worded. Only dissipated work is unrecoverable. How dissipation scales with finite operating speed is [unverified] here.

**Counterexample 19.4 (quota).**
- A quota or billing balance is a quantity on a provider's ledger. The attempt's debit is an operation whose result "crosses the edge of a transaction's recoverable domain … outward (something outside can observe it or be changed by it)", which is EC's own definition of an effect. [source: EC §3.1, line 30] So it is *inside* the taxonomy, contrary to EC §3.2's "Exhaustive?" sentence and to wp1's "rests on". [reasoned]
- Its class depends on the provider:
  - A refundable charge is `COMPENSABLE`: the inverse is a keyed refund request.
  - A charge that stays tentative until confirmed is `REVOCABLE` in shape.
  - A rate quota that refills with time comes back with no action at all. RFC 2697's committed bucket has its token count "updated CIR times per second", each update incrementing Tc while Tc < CBS. [source: RFC2697 §3] In `checks.py` the 8 tokens a discarded attempt spent return after 1.6 s at CIR = 5/s. [computed] The 1.6 s do not return (19.2).
  - *Verifier's note:* the refill returns the bucket to its *pre-attempt* value, which is M19's criterion (§2.2). Against the run without the attempt, which is L15's criterion, the refill closes the deficit only if that run's bucket would have sat at its cap and wasted refills. Under steady demand the 8-token deficit persists. In RFC 2697's two-bucket meter, with Te below EBS, the refills that would have gone to E go to C, so the deficit moves to E [computed: `verify_adversarial.py` V5]. The refund case does not depend on this.
- So "quota is never restored" is false. Quota is not a limit. It is an effect with a provider-dependent class. [reasoned]

**Counterexample 19.5 (wear).**
- A discarded attempt's writes and the restore's pre-image writes consume endurance on a wearing medium (19.1). Nothing the machine does at the logical level returns it. [reasoned]
- Physical wear is not irreversible as a class. Macronix reported at IEDM 2012 a NAND flash whose "[c]urrent flowing through the memory cells' gate heats and heals the oxide layers", surviving "more than 100 million cycles" against "about 10 000". [source: Spectrum, a secondary report; the IEDM paper is unverified] *Verifier:* the article was re-fetched and the three quotes are present. The first is the illustration caption, not body text, and the article reports what Macronix "plan to report" at the meeting. The healing itself spends energy and time on heating, which 19.2 and 19.3 do not return.
- Media that do not wear by writing (DRAM, SRAM) avoid the cost altogether. [unverified: recall]
- So "wear is never restored" is false as a law. It is true of current wearing media without healing: an engineering fact. [reasoned]

### 2.4 Verdict, and the strongest true version

- wp1's sentence bundles four quantities of three different natures. [reasoned]
- **Strongest true version:**
  - No rollback restores any of them (19.1, definitional).
  - No later action recovers the real time a discarded attempt took (19.2, causality). No later action recovers the work it dissipated into the coldest reservoir available (19.3a, second law). Heat rejected above that reservoir keeps at most its Carnot fraction. For a process meeting Crooks' hypotheses, an entropy production of −ζ or less has probability at most e^{−ζ}, which is negligible at any macroscopic scale.
  - The rollback adds an erasure floor of kT ln 2 per bit of entropy of the discarded state given what is retained, when that entropy leaves as heat and the state is not kept (19.3b, Landauer).
  - Quota can be restored by compensation (a refund), and its pre-attempt balance by regeneration (19.4). Wear can be restored by healing media, which is neither rollback nor compensation (19.5). [reasoned; corrected by the verifier, since the first text counted refunds as outside compensation]
- **"Rests on: those costs are outside every effect class"** is right for τ, Σ and u, which are not effects in EC's sense, and wrong for q, which is one. [reasoned]
- **For EC:** I suggest that §3.2's "Exhaustive?" sentence say "time, dissipated energy and media wear", and that quota debits be classified like any other outward effect. That is a proposal for EC's owner. This file does not edit EC. [reasoned]

### 2.5 Assumptions, and the ways around

| Assumption | Dropped by | Cost or bound |
|---|---|---|
| A19.1 The attempt is discarded | Discard less: check before acting, predict which path will commit, use redundancy that masks rather than retries (L1, WP1-L13) | Verification and redundancy cost |
| A19.2 The attempts run in sequence | Run alternatives in parallel, so that the discarded one cost energy and hardware rather than latency | Energy, hardware (D-4's floor per erasure still applies) |
| A19.3 The energy was dissipated | Logically reversible, adiabatic operation that stores rather than dissipates, and uncomputes a deterministic attempt from retained inputs instead of erasing it [source: Bennett, pp. 1, 4] | Speed and space. Bennett: "the space/time tradeoff for reversible simulation of irreversible computations" [source: Bennett p. 4]. Nondeterministic inputs still carry the erasure floor if they are eventually erased. Keeping them costs space |
| A19.4 Recovery means getting the quantity back | Account for it instead: the consumed time, energy, wear and quota enter the cost model as the price of speculation (wp1's "Open") | None. This is the honest default |
| A19.5 (wear) The medium wears and does not heal | Keep speculative writes and pre-images on media that do not wear by writing, and write wearing media only at commit (EC's `INTERNAL` overlay and `HELD`). Self-healing media | Engineering: L219 |
| A19.6 (quota) The provider neither refunds nor regenerates | Refundable or tentative charges (`COMPENSABLE`, `REVOCABLE`); time-regenerating rate limits | Provider contract. Not a limit. Regeneration restores the pre-attempt balance, and the counterfactual one only at saturation (V5) |
| A19.7 (dissipated work; added by the verifier) The heat went into the coldest reservoir available | Reject heat above the ultimate sink and run a heat engine on it (waste-heat recovery) | At most Q(1 − T_c/T₀) comes back. T_c·Q/T₀ is lost (V6) |

### 2.6 Category, with justification

The test, as in §1.6, is what could revise each part. [source: doc:67, doc:29]

- **Time and dissipated work: physical limit (established).** Each rests on a named physical principle that only new evidence could revise:
  - causality for time (D-5 rests on relativity's finite signal speed, which 19.2 does not need; verifier's correction);
  - the second law for dissipated work, quantified by Crooks' theorem;
  - Landauer's principle (D-4) for the erasure the restore performs.
  - It is not a mathematical impossibility: nothing in the machine's model forbids reversing heat flow. Physics does. It is not an engineering constraint: no engineering progress returns dissipated work at the same temperature, and engineering changes only how much is dissipated or discarded (A19.1 to A19.3). [reasoned]
- **Wear: engineering constraint (current).**
  - It is revisable by progress in media and placement (A19.5), and a reported healing mechanism exists.
  - It is a research objective in the sense of rule 3: endurance under speculation. [reasoned; source: Spectrum for the healing report]
- **Quota: no category.** It is an effect, classified by EC §3.2 per provider. [reasoned]
- **The definitional part (19.1)** is L108's Proposition 8.1 applied to resource quantities. It needs no entry of its own. I suggest L108's "rests on" or "stays open" text mention resources. [reasoned]
- **F-D5** does not affect this entry, which is physical. [reasoned]

wp1's hint is half right. Energy has a physical basis, but only for dissipated energy, and the basis is the second law, not "energy" as such. Wear has no physical law behind it. [reasoned]

### 2.7 Executable checks [computed]

`checks.py`, function `l19()`.

1. **The resource model M19, every trace of length 1 to 6** over {write, effect, restore, compensate} (5,460 traces).
   - Time and heat strictly increase at every step. Wear never falls. Quota never returns. A restore leaves the outside and the ledger untouched.
   - Adding a provider `refund` and an annealing medium's `anneal` operation (traces of length 1 to 5) yields traces where quota and wear return. No trace returns time or heat.
   - This checks the model's encoding and exhibits the counterexamples. It is not evidence for the physics.
2. **Numbers.**
   - kT ln 2 at 300 K is 2.8710·10⁻²¹ J, using k = 1.380649·10⁻²³ J/K [unverified: the 2019 SI defined value, from recall].
   - Erasure floors: 9.4·10⁻¹⁷ J for one 4 KiB page, 2.5·10⁻¹¹ J for 1 GiB.
   - Crooks exponents for 1 nJ, 1 fJ and 10⁻²⁰ J at 300 K: log₁₀ ratios −1.05·10¹¹, −1.05·10⁵ and −1.05.
3. **The RFC 2697 committed bucket** refills 8 spent tokens in 8 updates, which is 1.6 s at CIR = 5/s.

### 2.8 Proposed register entries

```json
{
  "id": "L119",
  "title": "A discarded attempt's elapsed time and dissipated work are not recovered",
  "category": "physical-limit",
  "rules_out": "Recovering, by rollback, compensation or any later action, the real time a discarded attempt took (it counts against every deadline and latency budget: a result from a later attempt of duration d arrives no earlier than the discard plus d) or the work it dissipated as heat into its environment, when that environment is the coldest reservoir available. When the restore erases the discarded state rather than keeping it, it adds at least kT ln 2 (about 2.87e-21 J at 300 K) per bit of entropy of that state given the retained information, if the entropy leaves as heat",
  "rests_on": "Causality for time: no operation influences events in its causal past (cause precedes effect; D-5's finite signal speed is not needed). The second law for dissipated work into the coldest available reservoir. Quantitatively, Crooks' fluctuation theorem applies to a finite classical system with one heat bath, stochastic Markovian microscopically reversible dynamics, and a process that begins and ends in equilibrium or in the same time-symmetric steady state. Under those conditions the time-reversed process produces -omega (in units of k) exp(-omega) times as often as the forward process produces +omega (eq. 2), and any such process has P(omega <= -z) <= exp(-z) (eq. 4 with Markov's inequality): about 10^(-1.05e11) for 1 nJ at 300 K. Landauer's principle (D-4) for the erasure. Definitional part: a restore writes only the recoverable domain and none of these quantities is in it (L108 Proposition 8.1). It does not cover energy that was stored rather than dissipated, or quota and media wear (see L219; quota debits are effects in EC's taxonomy)",
  "stays_open": "Discard less: check or predict before speculating, mask by redundancy instead of retrying. Spend other resources instead of time: run alternatives in parallel. Reject heat above the coldest reservoir and recover up to its Carnot fraction 1 - Tc/T0 as work. Do not dissipate: logically reversible, adiabatic operation can in principle return stored energy, and a deterministic attempt from a retained checkpoint and input log can be uncomputed instead of erased (Bennett), at a space and time cost, so the erasure floor binds only on nondeterministic inputs and faults, and only when they are erased rather than kept. Account for the consumed time and energy in the cost model as the price of speculation. Today's chips sit many orders of magnitude above the Landauer floor (D-4): the binding cost is engineering, not the floor",
  "evidence": [
    "Propositions 19.1 to 19.3 [reasoned: architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L15-L19-L40.md section 2]",
    "Crooks, arXiv:cond-mat/9901352, eq. (2): P_F(+omega)/P_R(-omega) = exp(+omega) for the entropy production of stochastic, microscopically reversible dynamics under forward and time-reversed driving; eq. (4): <exp(-omega)> = 1; hypotheses in section II: one heat bath, Markovian dynamics, eq. (5), a process that begins and ends in equilibrium or the same time-symmetric steady state [source]",
    "Adversarial verification: exact two-level toy confirms eqs. (2) and (4) and the Markov bound, and shows the bound fails without the equilibrium start; Carnot fraction of heat rejected above the coldest reservoir; Landauer floor scales with entropy, not bit count [computed: 2026-11-30-formal-wp1-proofs-L15-L19-L40/verify_adversarial.py, V6-V8]",
    "Bennett, arXiv:physics/0210005: Landauer's principle for logically irreversible operations; 'it is always possible to globally reprogram any computation that saves a copy of its input as a sequence of logically reversible steps, and therefore to perform it in a thermodynamically reversible fashion' [source]",
    "kT ln 2 at 300 K = 2.871e-21 J; erasure floors 9.4e-17 J per 4 KiB page and 2.5e-11 J per GiB; Crooks exponents for 1 nJ, 1 fJ, 1e-20 J [computed: 2026-11-30-formal-wp1-proofs-L15-L19-L40/checks.py, l19()]",
    "wp1's statement is false as worded for quota (refunds, which are compensations; RFC 2697's token count is 'updated CIR times per second', which restores the pre-attempt balance, and the counterfactual one only at saturation) and for stored energy; its title's 'never' is also false for media wear (self-healing flash reported at IEDM 2012), though healing is neither rollback nor compensation; split accordingly [source: RFC 2697 section 3; IEEE Spectrum, 30 Nov 2012, secondary] [computed: verify_adversarial.py V5] [reasoned]",
    "Category: physical limit, because each part rests on a named physical principle; not mathematical (nothing in the machine model forbids reversing heat flow) and not engineering (engineering changes how much is discarded or dissipated, not whether dissipated work returns) [reasoned]"
  ],
  "status": "proposed",
  "origin": "WP1-L19 (origin/ws/wp1:architecture/limits-register/proposals/2026-11-30-wp1-limits.md; EC section 3.2 'Exhaustive?' and the EC review); split, proofs and category in architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L15-L19-L40.md. Placeholder id"
}
```

```json
{
  "id": "L219",
  "title": "Discarded attempts and restores spend media endurance",
  "category": "engineering-constraint",
  "rules_out": "Rollback-based recovery on a wearing medium without spending endurance on work that is discarded: the discarded attempt's writes, and the restore's writes of pre-images, consume program/erase cycles that neither rollback nor compensation returns",
  "rests_on": "Current wearing media (NAND flash: about 10^4 program/erase cycles, per IEEE Spectrum's report) that do not heal in service; rollback and compensation act on logical state, not on the medium's physical condition (L108 Proposition 8.1 applied to the medium). No physical law makes wear irreversible as a class",
  "stays_open": "Keep speculative writes and pre-images on media that do not wear by writing and write wearing media only at commit (EC's INTERNAL overlay and HELD classes). Wear-levelling and endurance budgets in the cost model. Self-healing media: built-in thermal annealing reported to extend NAND flash beyond 10^8 cycles (Macronix, IEDM 2012, primary not opened)",
  "evidence": [
    "Counterexample 19.5 and section 2.6 [reasoned: architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L15-L19-L40.md]",
    "'Current flowing through the memory cells' gate heats and heals the oxide layers'; 'survives more than 100 million cycles' against 'about 10 000' [source: IEEE Spectrum, Y.-T. Chiu, 30 Nov 2012; secondary report] [unverified: the IEDM 2012 paper itself]",
    "Resource-model traces: wear never falls under write/effect/restore/compensate, and returns only with an annealing operation [computed: 2026-11-30-formal-wp1-proofs-L15-L19-L40/checks.py, l19()]"
  ],
  "status": "proposed",
  "origin": "WP1-L19 (wear part), split off in architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L15-L19-L40.md. Placeholder id"
}
```

---

## 3. WP1-L40 · Independence is not visible in marginals

### 3.1 What wp1 states, and where draft.3 stands

- **wp1:**
  - **Rules out:** "deciding from two bounds alone whether the rule for independent inputs applies".
  - **Rests on:** "marginal distributions do not determine the joint distribution".
  - **Open:** "provenance fields, which are a claim about mechanism and not a proof of independence".
  - **Evidence:** UN §3.8 example 4.
  - **Owed:** "the statement, by Formal". [source: wp1 lines 414–420]
- **UN:**
  - §3.3 allows the independent `stddev` rule σ_f = √(Σcᵢ²σᵢ²) "only when the inputs' `src` sets are pairwise disjoint and none is `ANY`", at derivation at most `modelled`. Otherwise the default rule σ_f = Σ|cᵢ|σᵢ applies.
  - §3.1 says that "The result of an operation carries the union of its inputs' sets". [source: UN lines 43, 85–89]
- **Formal's draft.3 reference:**
  - `r_moments(..., uncorrelated="disjoint-src")` allows root-sum-square across values "with pairwise disjoint noise-source sets" and sets `derivation_cap = "modelled"`.
  - `r_prob_ind_delta` is "only for inputs with pairwise disjoint noise-source sets".
  - `local_independent` (root-sum-square of the local and inherited errors) is also capped at `modelled`.
  - The within-value licence `corr = independent` is a field of the bound itself. [source: `architecture/spec/uncertainty/reference.py`, `r_prob_ind_delta` and `r_moments`]
- **The draft.3 spec text** says: "Independence is never asserted *across* values. No rule in this document assumes it, except R-PROB-IND and the cross-value case of R-MOMENTS (§6.5). Both are opt-in, capped at `modelled`, and allowed only on inputs whose noise-source sets are pairwise disjoint."
  - §6.5 defines the set: "an operation's result carries the union of its inputs' sets". It says "Disjoint sets are evidence of independence, not proof (an unlisted common cause still correlates)".
  - For the local error: "Root-sum-square … is allowed only if the local error is justified independent of the inherited error, and is capped at `modelled`".
  - Stochastic rounding: "its hypotheses cannot be checked at run time for a value, which `certified` requires". [source: `architecture/spec/uncertainty.md` 1.0.0-draft.3, §3 and §6.5, working tree]

### 3.2 Model M40

[reasoned]

- **Errors.** Errors e₁, …, e_k are random variables on one probability space. Their joint law π is unknown, and each marginal law is μᵢ.
- **Composition.** The output y = Σcᵢeᵢ has exact coefficients. Nonlinear operations enter through their first-order coefficients, as in UN §3.3.
- **Marginal content of a bound.** The bound's kind and parameters, read as a predicate on μᵢ alone. Examples:
  - `stddev`/`dist.moments`: |E eᵢ| ≤ μ̄ᵢ and sd(eᵢ) ≤ σᵢ, with an optional family;
  - `prob`: P(|eᵢ| ≤ εᵢ) ≥ 1 − δᵢ;
  - interval: support in [loᵢ, hiᵢ].

  The strongest marginal content is μᵢ itself. `src`, `corr` and anything else that speaks about more than one error term is *not* marginal content.
- **Coupling class.** Π(μ₁, …, μ_k) is the set of joint laws with these marginals (the Fréchet class).
- **Independence-based rules.** Rules whose output is a valid bound under independence and not under every coupling:
  - R-IND-σ: sd(y) ≤ √(Σcᵢ²σᵢ²);
  - R-PROB-IND: the failure probability is at most 1 − Π(1 − δᵢ);
  - root-sum-square of a local and an inherited error.
- **Licensing procedure.** A marginal-only licensing procedure D maps marginal contents to {licence, no licence}. D is *sound* if, whenever it licenses, the rule's output is valid for every joint law consistent with the inputs. The adversary picks the coupling. That is the sense of `certified` (uncertainty spec §4: "Follows by proof … from hypotheses checked at run time").

### 3.3 Statements and proofs

**Theorem 40.1 (no sound marginal-only licence).** [reasoned; the coupling facts are source] Let μ₁, …, μ_k have finite variances. The following are equivalent:

- (a) some π ∈ Π(μ₁, …, μ_k) violates R-IND-σ, that is, Var_π(y) > Σcᵢ²Var(eᵢ);
- (b) at least two indices i ≠ j have cᵢ ≠ 0, Var(eᵢ) > 0 and Var(eⱼ) > 0.

The independent coupling ⊗μᵢ is always in Π, and R-IND-σ holds under it with equality. So when (b) holds, the same marginal content is consistent with a joint law under which the inputs are independent and the rule is exact, and with one under which the rule is violated. A sound D must refuse the licence on every input satisfying (b). Where (b) fails, the rule adds nothing. So the only sound marginal-only procedure is, in effect, "never license".

*Proof.*
- (b ⇒ a) Take i, j as in (b). Couple eᵢ and eⱼ comonotonically if cᵢcⱼ > 0 and countermonotonically if cᵢcⱼ < 0. Take every other coordinate independent of the pair and of each other.
  - By Hoeffding–Fréchet, "the extremal correlations ρ_min < 0 < ρ_max" are attained "if and only if X and Y are countermonotonic" and "comonotonic" respectively. [source: EMS Theorem 4, parts 1–2, p. 24]
  - So cᵢcⱼCov(eᵢ, eⱼ) > 0 and every other covariance is 0. Var(y) = Σc²Var + 2cᵢcⱼCov > Σc²Var.
- (a ⇒ b) If at most one term cᵢeᵢ is non-degenerate, every covariance in Var(y) vanishes, because a degenerate variable has zero covariance with anything. Then Var(y) = Σc²Var under every coupling. ∎

The `prob` analogue:

**Proposition 40.3.** [reasoned] For k = 2, δ₁, δ₂ > 0 and δ₁ + δ₂ ≤ 1, the union-bound value δ₁ + δ₂ is attained by a coupling consistent with the two `prob` bounds. In that coupling the failure events are disjoint and each failure exceeds ε₁ + ε₂. R-PROB-IND's 1 − (1 − δ₁)(1 − δ₂) is then violated by exactly δ₁δ₂. The independent coupling of the same marginals attains R-PROB-IND exactly.

*Proof.* By construction (§3.7, check 4). ∎ The gap is second order, as the spec says ("for small δ it differs from the union rule only at second order"). [source: `uncertainty.md` R-PROB-IND]

**Proposition 40.3′ (added by the verifier: the exact condition for `prob` records).** [reasoned; computed] Take any k, with failure probabilities δ₁, …, δ_k, the local δ_λ included, on terms with nonzero coefficients. Some joint law consistent with the `prob` records violates R-PROB-IND's 1 − Π(1 − δ) if and only if at least two of the δ's lie strictly between 0 and 1 and none equals 1.
- *Proof.* Over all couplings, the largest failure probability of the output is min(1, Σδ). It is at most that by Boole's inequality. It is attained by laying the failure events end to end on [0, 1), wrapping around when Σδ > 1, and giving each failing term a large value of the sign of its coefficient. If some δ = 1, the rule's bound is 1, and nothing violates it. If at most one δ lies in (0, 1) and the rest are 0, the rule equals the union bound. If two lie in (0, 1) and none is 1, then 1 − Π(1 − δ) < 1. Also 1 − Π(1 − δ) < Σδ: for independent events, with N the number that occur, Σδ − P(N ≥ 1) = E[(N − 1)⁺] ≥ P(Aᵢ ∩ Aⱼ) = δᵢδⱼ > 0. ∎ Checked on every δ vector over {0, ¼, ½, ¾, 1} for k = 2 and 3 [computed: `verify_adversarial.py` V9].
- So Theorem 40.1's condition, two non-degenerate terms, is *not* the condition for R-PROB-IND. With δ = (0, ½), both records admit non-degenerate laws, yet the rule is sound under every coupling. The first text of §3.8's `rules_out` applied the non-degeneracy condition to all three rules.

**Corollary 40.2 (the worst case is the best sound marginal-only rule).** [reasoned]

- (i) *Bound records.* Given only sd(eᵢ) ≤ σᵢ, with family `any` or `gaussian`, sup over all admissible laws of sd(y) is Σ|cᵢ|σᵢ, and it is attained.
  - *Attained:* eᵢ = sign(cᵢ)σᵢZ, with Z either a fair ±1 variable (`any`) or standard normal (`gaussian`). Then sd(y) = Σ|cᵢ|σᵢ.
  - *Upper bound:* for every coupling, |Cov(eᵢ, eⱼ)| ≤ sd·sd (Cauchy–Schwarz), so sd(y) ≤ Σ|cᵢ| sd(eᵢ) (Minkowski).
  - UN's default rule and the reference's R-MOMENTS default are therefore optimal among sound rules that read only σ. They are not merely "loose but sound".
- (ii) *Exact laws.* If the exact marginal laws are known, the supremum is the variance of the comonotone sum of the sign-adjusted terms, by EMS Theorem 4 applied pairwise. A comonotone vector is pairwise comonotone, so every covariance reaches its maximum at once.
  - This is strictly below (Σ|cᵢ|sd)² unless all sign-adjusted marginals are of the same type, because "ρ_max = 1 iff X and Y are of the same type". [source: EMS Theorem 4, part 3]
  - So carrying marginal *shape* can tighten the sound bound without any independence claim. A way around inside the marginals.

**Proposition 40.4 (what `src` licenses, and under which hypothesis).** [reasoned; Durrett is source]

- *Hypothesis H:*
  - (H1) each eᵢ is a measurable function of the noise sources listed in srcᵢ, together with deterministic data;
  - (H2) the primitive noise sources are mutually independent;
  - (H3) srcᵢ lists *every* random influence on eᵢ, including the local error of each operation that produced the value and every shared environment (supply, temperature domain, calibration epoch).
- *Claim:* under H, pairwise disjoint src₁, …, src_k imply that e₁, …, e_k are mutually independent. R-IND-σ, R-PROB-IND and the independent-local-error rule are then valid.
- *Proof.* Durrett Theorem 2.1.10: "If for 1 ≤ i ≤ n, 1 ≤ j ≤ m(i), X_{i,j} are independent and f_i : R^{m(i)} → R are measurable then f_i(X_{i,1}, …, X_{i,m(i)}) are independent". [source: Durrett §2.1.1, Thm 2.1.10, p. 47] Pairwise disjoint index sets are disjoint collections, which is the theorem's hypothesis. Mutual independence gives pairwise zero covariance, hence R-IND-σ, and it gives the product formula for R-PROB-IND. ∎
- **H is not checkable from the records.** By Theorem 40.1, no marginal content can confirm it, and src is the producer's account of mechanism. A source that src omits breaks the conclusion (§3.7, check 7). So the licence yields at most `modelled`, which is what draft.3 does.
- Metrology has the same rule. GUM §5.2.4: "There may be significant correlation between two input quantities if the same measuring instrument, physical measurement standard, or reference datum … is used in their determination". GUM §5.2.5: the correlations "can be avoided if the common influences are introduced as additional independent input quantities". [source: GUM §5.2.4–5.2.5] This is exactly src with H3.

### 3.4 Verdict on wp1's wording, and the strongest true version

- **Substance:** correct. **Statement:** now given (Theorem 40.1). [reasoned]
- **"Rests on" is necessary but not sufficient.** "Marginals do not determine the joint" is true whenever two marginals are non-degenerate. The theorem needs more: that the coupling class contains *both* an independent coupling and a rule-violating one. That holds exactly under condition (b). If one input is a point mass, the marginals do determine the joint and the rule is safe. [reasoned]
- **"From two bounds alone" is ambiguous in UN's own design**, because `src` is a common field of every bound (UN §3.1). The precise reading is "from the marginal content of the bounds". With src, the licence *can* be decided, but only as `modelled` (Prop 40.4). [reasoned]
- **Example 4 is reproduced.** sd of the mean is √((1 + 99·0.1)/100) = 0.33015; the independent rule gives 0.100; the floor is √0.1 = 0.316; the default gives 1.0. [computed] A seeded Monte Carlo run of 20,000 trials gives 0.3291 (UN reports 0.330 over 200,000). [computed]
- **"Naive is wrong in both directions"** (UN §3.8) is true of the naive value as an *estimate*. As a *bound*, R-IND-σ fails in one direction only: understatement under positive covariance for a sum. For x − y with ρ = +1 it gives 1.414 against a true 0, which is loose but safe. [computed: check 6] [reasoned]

**Strongest true version.** [reasoned] No procedure that reads only the marginal content of the input bounds can soundly license an independence-based composition rule when two combined error terms are non-degenerate with nonzero coefficients (root-sum-square rules), or when two failure probabilities lie in (0, 1) and none equals 1 (R-PROB-IND, Prop 40.3′). This holds even if the procedure is given the exact marginal laws. For stddev bounds, the worst case Σ|cᵢ|σᵢ is attained, so it is the tightest sound marginal-only rule. Any licence must therefore come from non-marginal information, and draft.3's `src` licence is sound exactly under hypothesis H, which no record can check.

### 3.5 Assumptions, and the ways around

| Assumption | Dropped by | Cost or bound |
|---|---|---|
| A40.1 Only marginal content is read | Provenance: pairwise disjoint `src` (draft.3), sound under H (Prop 40.4). Joint information: a covariance or correlation-bound field; shared noise symbols (affine forms [unverified]); paired joint measurements, where a test can reject dependence but never prove independence | `src` and correlation fields are claims (`modelled`). Joint measurements are `measured`, for the measured distribution only (WP1-L41) |
| A40.2 Soundness against every coupling (`certified`) | Accept a documented independence assumption at `modelled` (Rule 4.1) | The consumer's minimum derivation decides whether it is usable (Rule 4.2) |
| A40.3 Independence is a claim about mechanism nobody checks | Mechanisms that produce the needed property by construction. Mode-1 stochastic rounding gives mean-independent errors with no independence assumption about the data. Independent physical sources with attested provenance | The trust moves to the mechanism. Draft.3 still caps stochastic rounding at `modelled`: "the rounding's random bits must be independent of the data and of each other, which … no run-time test can show". [source: `uncertainty.md` draft.3 §6.5, citing Connolly, Higham and Mary 2021, which was not re-opened here] |
| A40.4 Two non-degenerate terms with nonzero coefficients | Nothing to sidestep: with one non-degenerate term the rule is exact | — |
| A40.5 The bounds carry moments only | Carry marginal shape: the exact sup is the comonotone sum (Cor. 40.2 ii), tighter when shapes differ, with no independence claim | Metadata (WP1-L43, Formal L8) |
| A40.6 The rule needs independence at all | Coupling-free rules: intervals and the union bound "hold under any dependence" (UN §3.3), at a looseness the worst case quantifies | Looseness (example 4: 1.0 against 0.33) |

### 3.6 Two refinements for draft.3 (proposals; not edits)

1. **The result's `src` must include each operation's own noise sources,** not only "the union of its inputs' sets" (UN §3.1, carried into draft.3 §6.5). The noise-source set names what the value's error "can depend on" (draft.3 §6.5), and a result's error depends on the local error too. Counterexample:
   - x₁ and x₂ are independent, with src {a} and {b}. y₁ = x₁ + λ and y₂ = x₂ + λ are computed on one engine with a shared local error λ.
   - The input-only union gives disjoint {a} and {b}, but Var(y₁ + y₂) = 6 > 4 = what R-IND-σ allows. [computed: check 8]
   - H3 requires the local source, here the engine instance, to be in both sets, which then overlap. [reasoned]
2. **Root-sum-square of the local and inherited errors** (draft.3 R-MOMENTS: "allowed only if the local error is justified independent of the inherited error"; `local_independent` in the reference) is an independence rule across error terms too. Theorem 40.1 applies to it unchanged: the bounds L and sd_inh alone cannot justify it. Its licence should be stated the same way: the local error's noise sources are disjoint from the inherited error's, under H, at `modelled`.

   That also makes draft.3's noise-source licence ("the only places where this document uses independence across values") uniform. It is a design choice, not a theorem: Theorem 40.1 shows that the licence must be *non-marginal*. `src` is one such licence. A correlation-bound field would be another (A40.1).

   A `measured` `corr = independent` claim within a value needs paired (joint) measurements of the elements. Per-element measurements are marginal and cannot support it. [reasoned]

### 3.7 Executable checks [computed]

`checks.py`, function `l40()`.

1. **Couplings on a grid.** Every pair of marginals on {−1, 0, 1} with masses in sixths: 784 pairs.
   - The independent, comonotone (north-west-corner) and countermonotone couplings have the given marginals.
   - Over all 3,003 integer couplings, the comonotone attains the maximum of E[XY] and the countermonotone the minimum.
2. **Theorem 40.1.** R-IND-σ is violated (for X + Y by the comonotone coupling, for X − Y by the countermonotone one) if and only if both marginals are non-degenerate (625 pairs). The independent coupling has zero covariance in every pair. ρ_max = 1 if and only if the two marginals are of the same type (EMS Thm 4 part 3), with "type" decided independently from the masses.
3. **Corollary 40.2 (i).** For σ ∈ {½, 1, 2, 3}² and c ∈ {±1, ±2}², two-point laws attain Var(y) = (Σ|cᵢ|σᵢ)², which exceeds what R-IND-σ allows. On 4,000 random exact couplings, Cov² ≤ Var·Var holds, so the default rule is sound.
4. **Proposition 40.3.** On 190 pairs (δ₁, δ₂) in twentieths, disjoint failures give δ₁ + δ₂ > 1 − (1 − δ₁)(1 − δ₂), while independence of the same marginals gives that value exactly.
5. **Example 4.** Exact 0.33015, floor 0.3162 and 0.100. The seeded Monte Carlo run gives 0.3291.
6. **Two inputs with ρ = +1.** Var(x + y) = 4 > 2: unsafe. Var(x − y) = 0 < 2: safe.
7. **Proposition 40.4.**
   - Under H, with four fair independent binary sources, every pair of functions h₁(N₁, N₂), h₂(N₃, N₄) into {−1, 0, 1} is independent (6,561 pairs).
   - With one shared source, 4,356 of the same pairs are dependent.
   - An unlisted common cause Z with src {a}, {b} gives Var(e₁ + e₂) = 6 > 4.
8. **Refinement 1 of §3.6.** A local noise source omitted from `src` gives disjoint sets and Var = 6 > 4.

*Verifier's note:* `checks.out` labels the attained-worst-case line "Theorem 40.2". The text calls it Corollary 40.2. Same result, different label; `checks.py` was not edited.

### 3.8 Proposed register entry

```json
{
  "id": "L140",
  "title": "Independence is not visible in marginals",
  "category": "mathematical-impossibility",
  "rules_out": "Any procedure that, reading only the marginal content of the input bounds (their kinds and parameters, or even the exact marginal laws), soundly licenses a composition rule that assumes independence (root-sum-square of standard deviations, R-PROB-IND's 1 - prod(1 - delta_i), root-sum-square of a local and an inherited error). For the root-sum-square rules this holds whenever at least two combined error terms are non-degenerate with nonzero coefficients. For R-PROB-IND on prob records it holds whenever at least two failure probabilities lie strictly between 0 and 1 and none equals 1. The same marginals admit the independent coupling, under which the rule is exact, and a comonotone or countermonotone coupling, under which it is violated. Consequently the tightest sound marginal-only rule is the worst case over couplings; for stddev bounds that is sum |c_i| sigma_i, and it is attained",
  "rests_on": "Model M40: errors are random variables with an unknown joint law; a bound's marginal content constrains only its own error's law; soundness is required against every joint law consistent with the inputs (the sense of 'certified'); at least two non-degenerate terms with nonzero coefficients. The coupling facts are the Hoeffding-Frechet theorem: for non-degenerate marginals the attainable correlations form [rho_min, rho_max] with rho_min < 0 < rho_max, attained by the countermonotone and comonotone couplings, and rho_max = 1 iff the marginals are of the same type (Embrechts, McNeil, Straumann, Theorem 4)",
  "stays_open": "Non-marginal information. Provenance: pairwise disjoint noise-source sets (src) imply independence when every random influence on each value is a listed source and the listed sources are mutually independent (Durrett, Theorem 2.1.10); that hypothesis cannot be checked from records, so the licence gives at most 'modelled', as in uncertainty draft.3, and GUM 5.2.4-5.2.5 is the metrological form. A result's src must include the producing operation's own noise sources, not only the union of its inputs' sets, and the independent-local-error rule needs the same licence. Joint information: covariance or correlation-bound fields, shared noise symbols (affine forms), paired measurements (which can reject dependence, never prove independence). Mechanisms that produce the needed property by construction (mode-1 stochastic rounding gives mean-independent errors; draft.3 still caps it at 'modelled' because its random bits cannot be checked at run time). Carrying marginal shape tightens the worst case to the comonotone bound when shapes differ, with no independence claim. Coupling-free rules (intervals, the union bound) need no licence",
  "evidence": [
    "Theorem 40.1 (equivalence with the non-degeneracy condition), Proposition 40.3 (prob bounds) and 40.3' (the exact condition for R-PROB-IND, added by the verifier) [computed: verify_adversarial.py V9], Corollary 40.2 (the worst case is attained and optimal), Proposition 40.4 (src under hypothesis H) [reasoned: architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L15-L19-L40.md section 3]",
    "Embrechts, McNeil, Straumann, 'Correlation and dependency in risk management: properties and pitfalls' (preprint Nov 1998), Theorem 4 (Hoeffding 1940, Frechet 1957), p. 24, and Fallacies 1 and 2, pp. 22-24 [source]",
    "Durrett, Probability: Theory and Examples, version 5 (2019), Theorem 2.1.10, p. 47: measurable functions of disjoint collections of independent random variables are independent [source]",
    "JCGM 100:2008 (GUM) 5.2.1, 5.2.4, 5.2.5: equation (10) holds only for independent or uncorrelated inputs; a shared instrument correlates inputs; common influences introduced as separate independent inputs remove the correlation [source]",
    "784 marginal pairs and 3,003 integer couplings; violation iff both non-degenerate (625 pairs); worst case attained; R-PROB-IND violated by disjoint failures on 190 delta pairs; UN example 4 reproduced (0.33015 exact; Monte Carlo 0.3291); src counterexamples (unlisted common cause; local source omitted) [computed: 2026-11-30-formal-wp1-proofs-L15-L19-L40/checks.py, l40()]",
    "Category: forbids a goal (a sound marginal-only licence) and is sidestepped only by changing assumptions (adding non-marginal information or accepting 'modelled'); the attained worst case is a mathematical result in F-D5's sense inside the same entry [reasoned]"
  ],
  "status": "proposed",
  "origin": "WP1-L40 (origin/ws/wp1:architecture/limits-register/proposals/2026-11-30-wp1-limits.md; UN section 8 row 2 and section 3.8 example 4); statement, proof and category in architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L15-L19-L40.md. Placeholder id"
}
```

---

## 4. Points for other files (not edits)

None of these edits another file. Each owner decides.

- **EC §3.2 "Exhaustive?"** (wp1). A quota debit is an outward effect and should be classified like one: `COMPENSABLE` with a refund, `REVOCABLE` for a tentative charge, otherwise `HELD`. The sentence would then read "time, dissipated energy and media wear" (§2.3, 19.4).
- **EC E-1 trace 2** (wp1). "The target is restored" holds only under condition K. The `COMPENSABLE` declaration should name which of exclusive ownership or commutation it relies on (§1.3).
- **L108** (Formal sibling). Its Proposition 8.1 also covers resource quantities (19.1). Its A8.3 row already points to WP1-L15, which becomes L115.
- **Uncertainty draft.3** (Formal). The two refinements in §3.6 apply to draft.3's text as it now stands. §6.5's "an operation's result carries the union of its inputs' sets" should add the operation's own noise sources. R-MOMENTS' "justified independent" for the local error should name the noise-source licence.

---

## 5. Verification (adversarial pass, 2026-11-30)

An adversarial verifier checked this file after it was written. Its brief: try to break each proof, re-open every citation, run every check, and test each category against the doc's definitions. The text before this pass has sha256 prefix `0276cb672cf362f1` (as committed in `bd2b273`). Every change it made is listed in §5.2 and marked in place ("corrected by the verifier", "added by the verifier", or "verifier's note").

### 5.1 What was checked

- **Sources.** The verifier re-downloaded seven primaries into a fresh directory: Sagas, BHG1, EMS, Crooks v4, Bennett v2, RFC 2697 and Durrett v5. Each is byte-identical to the hash prefixes in "Sources opened". The Survey and GUM were read from this file's copies, whose hashes match. Each quoted passage was found at the cited location:
  - Sagas §1, p. 250
  - BHG1 §1.2, pp. 6–9
  - Survey §2.3
  - EMS Theorem 4, p. 24, with its hypothesis 0 < σ² < ∞
  - Durrett Thm 2.1.10, p. 47 (pdf page 55)
  - Crooks eq. (1) and (2), p. 1
  - Bennett, abstract and p. 4
  - RFC 2697 §3
  - GUM §5.2.4–5.2.5
  - EC lines 30, 42, 68, 85 and 151 on `origin/ws/wp1` at `4380b28fb5cb`
  - UN lines 43, 87 and 144
  - `uncertainty.md` draft.3 §3 and §6.5, working tree

  IEEE Spectrum was re-fetched (sha256 prefix `2b627eca60d5642c`, a dynamic page) and its three quotes are present. [source]
- **Not opened.** The IEDM 2012 paper: only its Crossref metadata was read. The Clausius inequality behind the Carnot bound added in 19.3(a) is a textbook result; no textbook was opened, so that step is [reasoned].
- **`checks.py`.** Re-run before and after the edits with `python3 -I`: 33 of 33 hold, the output is byte-identical to `checks.out`, and the sha256 is unchanged (`728aa873…`). The code was read in full. The checks of Theorem 15.2 compare K with an independent brute force, so they are genuine evidence. Those of Proposition 15.1, the ways around A15.1 and A15.2, and the "recording observer" are identities in the encoding (§1.7, verifier's note), and so are the resource traces of §2.7, which the file already says. [computed]
- **`verify_adversarial.py`** (new, beside `checks.py`; output in `verify_adversarial.out`; sha256 `ff01db2913237c9c98d8d2b56f41b5232a296584046d8f9a834543b1e0a87402`). It shares no code with `checks.py`. 14 of 14 expectations hold, V1 to V9 [computed]:
  - V1: the infinite-target counterexample to corollary (b), and an exhaustive check of the finite case on |T| = 4.
  - V2: cascading abort without re-execution.
  - V3: Sagas' airline example with a capacity check.
  - V4: Theorem 15.2 resampled on writer classes of size 3 and 4.
  - V5: the RFC 2697 meter against the run without the attempt.
  - V6: the Carnot fraction.
  - V7: the Landauer floor against entropy.
  - V8: an exact Crooks toy, with and without the equilibrium start.
  - V9: the exact R-PROB-IND condition.

### 5.2 Changes made (each one certain; each marked in place)

1. **L15 corollary (b)** was false on infinite targets as written ("compensation works exactly when the effect commutes"). Qualified to finite targets or bijective effects. The counterexample f(t) = 2t, W = {id, +1}, c(n) = ⌈n/2⌉ on Z was added (V1), and the L115 evidence string was fixed to match.
2. **L15, cascading abort.** It returns a tracked reader to its *pre-read* state; BHG's example restores y "to 1", its initial value. Reaching the *counterfactual* state, the criterion of §1.2, also needs re-execution (V2). Fixed in §0, §1.4, §1.5 A15.1 and L115 `stays_open`/evidence. A note was added that wp1's sentence is true read as "by compensation".
3. **L15 §1.7 item 2.** A note was added that the cascade and hold checks, and the recording-observer line, are tautologies in `checks.py` (`g[o0 * 3 + t0] == o_cf` with `o_cf = g[o0 * 3 + t0]`).
4. **L15 BHG gloss.** "Removed only 'by aborting …'": "only" is not BHG's word. Removed.
5. **L15 Sagas example.** A note was added that the commuting-class reading fails once interleaved bookings check capacity: K fails at the last seat (V3).
6. **L19 summary and §2.4.** Internally inconsistent: "false for two of four resources", yet 19.3(c) says energy is false as worded too. Refunds were also listed as "outside rollback and compensation", but a refund is a compensation. Restated:
   - wp1's rules-out sentence is false for quota, and for stored energy;
   - the title's "never" is false for wear, but healing is neither rollback nor compensation.
7. **L19 Prop 19.2.** "The same physics behind D-5" overstated the link: D-5 rests on the finite signal speed, which 19.2 does not use. Fixed in §2.3, §2.6 and the L119 `rests_on`.
8. **L19 Prop 19.3(a).** Four fixes:
   - Q/T₀ is the entropy exported to the bath, not the entropy production; Crooks' ω, eq. (6), includes the system's own entropy change.
   - Crooks' hypotheses were missing: one bath, Markovian dynamics, eq. (5), and a process that begins and ends in equilibrium or the same time-symmetric steady state (pp. 2–3). Added.
   - "No later action" needs eq. (4) with Markov's inequality, P(ω ≤ −ζ) ≤ e^{−ζ}, not only the time-reversed ratio of eq. (2). Added, checked on a toy, and shown to fail without the equilibrium start (V8).
   - The argument needs the bath to be the coldest reservoir. Heat rejected above it keeps a Carnot fraction 1 − T_c/T₀ that can be recovered (V6). New assumption row A19.7; L119 `rules_out`, `rests_on`, `stays_open` and evidence updated.
9. **L19 Prop 19.3(b).** Landauer's floor counts bits of entropy given the retained information, not stored bits (V7). By Bennett's own text, it is energy only when the entropy leaves as heat. The "unavoidable" erasure cost of nondeterministic inputs is avoidable by keeping them, at a space cost. Fixed in §2.3, §2.4, A19.3 and L119.
10. **L19 RFC 2697.** The refill restores the pre-attempt balance (M19's criterion). It does not always restore the balance the bucket would have had without the attempt (L15's criterion): under steady demand the deficit persists, and with Te < EBS it moves to the E bucket (V5). A note was added in 19.4 and A19.6, and the L119 evidence string updated.
11. **L19 wear quote.** The "heats and heals" sentence is IEEE Spectrum's illustration caption, and the article reports what Macronix "plan to report". Noted. Crossref metadata for the IEDM paper was added to "Not opened"; the content stays [unverified].
12. **L40, the R-PROB-IND condition.** The summary and L140 `rules_out` applied Theorem 40.1's non-degeneracy condition to R-PROB-IND. That condition is wrong for it: δ = (0, ½) admits non-degenerate laws and no violation. Added Proposition 40.3′, with proof and an exhaustive grid check (V9): a violation exists iff at least two δ's lie in (0, 1) and none equals 1. Fixed in §0, §3.4 and L140.
13. **L40 §3.7.** A note was added on the "Theorem 40.2" versus "Corollary 40.2" label in `checks.out`.

All four JSON blocks still parse and pass `checks.py`'s schema check, and the placeholder ids are unchanged.

### 5.3 Reported, not changed (for the author or the curator)

- **L15 category.** Part (i) is a tautology under the frame F. Filing it as a mathematical impossibility follows the L108 and L10 precedent, but the owner may prefer the register not to carry definitional entries (as L108 §1.6 already offers). Part (ii) is a genuine characterization. [reasoned]
- **L15, scope of W in Theorem 15.2.** The proof is right if W ranges over the *composite* maps of the whole interleaved schedule, as functions of the target value right after the effect. That reading needs deterministic programs and a schedule that is the same in both runs. It includes observers that later write, and V3 shows why that matters. Applying K to individual atomic writes, as the Sagas reading did, can mislead. [reasoned]
- **L15, a missing way around.** Some observers re-derive their state from the target after the compensation, such as caches with invalidation and views. They are returned by their own later step, not by the compensation. Proposition 15.1 is unaffected, because it speaks of the compensation point, but §1.5 does not list this way around. [reasoned]
- **L19, the time part.** Proposition 19.2 is arithmetic plus "a response does not precede its cause". The category "physical limit" is defensible, but the entry's physical content is thin. [reasoned]
- **L119 and D-4.** The erasure floor restates D-4. wp1's own rule (§2 of its file) merges instances of existing entries, so L119 could cite D-4 instead of carrying the floor. [reasoned]
- **L40 refinement 2.** Under deterministic rounding, the local error is a function of the computed inputs. Under H3 its noise-source set therefore contains the inherited sources, and the licence never fires. That is correct behaviour, but worth stating in draft.3. H1 and H3 overlap: H1 already makes eᵢ a function of srcᵢ alone. [reasoned]
- **What survived.** Theorem 15.2 and corollaries (a), (c) and (d); Proposition 15.1; Theorem 40.1, Corollary 40.2 and Proposition 40.4; every citation listed as opened; and the categories proposed for L115, L140 and L219. No counterexample to these was found. [reasoned; computed where V-numbered]
