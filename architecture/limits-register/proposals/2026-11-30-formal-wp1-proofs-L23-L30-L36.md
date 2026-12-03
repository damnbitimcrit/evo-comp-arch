# Limits register: proofs owed for wp1's L23, L30 and L36

- **Date:** 2026-11-30 · **Session:** `formal` (Formal architecture workstream, branch `ws/formal`) · **Status:** proposals only. Nothing here is in the register, and adoption is the owner's call. The JSON blocks are entries proposed for `../register.json`. They are not written there.
- **Entries:** WP1-L23 "Authorization regress" (the derivation from formal's L6 is owed), WP1-L30 "Repair adequacy" (the reduction to the Rice entry is owed), WP1-L36 "Checker equivalence" (the reduction is owed, and the entry is to be merged into the Rice entry).
- **Read in full:** wp1's limits file (`origin/ws/wp1:architecture/limits-register/proposals/2026-11-30-wp1-limits.md` at `4380b28`, cited as *wp1*; the scratchpad copy is byte-identical). Its sources on `origin/ws/wp1`: `architecture/proposals/2026-11-30-wp1-authorization-framework.md` (*AF*), `…-isa-independent-repair-language.md` (*RL*) and `…-enforcement-parity.md` (*EP*). From the design doc export (*doc*): Engineering philosophy (rules 2, 3, 11, 12), Limits register, Toward self-improving contracts, Who may change what, and the recursive-evolution questions. This register's `README.md`, `schema.json`, `register.json` and `proposals/2026-11-30-formal-entries.md` (L1 to L11, especially L6). The two sibling proof files, for format, numbering and their L24 finding.
- **Evidence tags:** `[source]` means a text opened in this pass and cited at a location. `[computed]` means the output of a script in the helper directory. `[reasoned]` means an argument, including the complete proofs written out here. `[unverified]` means recall, or a citation that was not opened.
- **Scripts:** in [`2026-11-30-formal-wp1-proofs-L23-L30-L36/`](2026-11-30-formal-wp1-proofs-L23-L30-L36/): `l23_regress.py`, `l30_repair_adequacy.py` and `l36_checker_equivalence.py`. They use only the Python 3.13 standard library and are run as `python3 -I <script>` from that directory. Each exits non-zero if a check fails. Their outputs are committed beside them as `*.out`. All three pass `[computed]`, in about 11 s, 18 s and 65 s. sha256 at the time of the run: `733828ec4ab2b06d…` (l23), `b3145749f9d7bb1d…` (l30), `98f73fee489844fb…` (l36).
- **Provisional register ids:** `L123`, `L130`, `L136`, following the sibling files' rule of 100 plus wp1's number. The curator assigns final numbers at filing.

## Summary

| wp1 id | wp1's claim | Verdict | Category proposed | Main change |
|---|---|---|---|---|
| L23 | AF §8: "Mathematical impossibility, as an instance of the audit's proposed L6". It rules out "a monitor that authorizes changes to itself with no outside authority" | **Proved in a corrected form. The L6 derivation holds only for proof-based approval.** There are two theorems. **(R)** For AF's monitor as specified (a signature-checked policy), the limit is elementary and is **not** an instance of L6. Every finite approval structure with no frozen part has a self-approving root that nothing inside it can protect. A component that installs its own updates is such a root, whatever approvals it demands. **(P)** When approval is a proof in the approver's own theory, the derivation from Gödel II is complete. Such an approver cannot approve any successor whose theory contains its own, not even an unchanged copy of itself. That is L6 | Mathematical impossibility (both) | "Rules out a monitor that authorizes changes to itself" is overstated: such a monitor can soundly narrow its own policy. What is ruled out is self-approval *grounding* a guarantee. Owner approval sidesteps nothing if the monitor installs its own update. A "smaller trust base" works as a checker of each output, not as a certifier of the system |
| L30 | RL §7: "Mathematical impossibility". wp1: a claimed instance of the Rice entry, reduction owed | **Reduction given, and a stronger form proved.** Adequacy needs a specification, which RL does not state. Given one, the problem is undecidable for Turing-complete guests: Π1-complete for safety specifications, Σ1-complete for reaching a recovery point, and undecidable by Rice's theorem for extensional ones. This holds with a one-op repair language and a verifier whose verdict never changes. Under RL's FC v0 the answer is not even determined by the input, and no computability argument is needed for that | Mathematical impossibility (an instance of D-6) | Finite-state guests, which every real machine is, are decidable by exhaustive state exploration. The obstacle there is cost. "Postcondition tests" refute adequacy and never confirm it |
| L36 | EP §8: "Mathematical impossibility (the register's Rice's theorem entry)". wp1: merge, reduction owed | **Reduction given.** It is one line from Rice's theorem. The exact strength: Π2-complete in general, and Π1-complete for checkers that always halt. So testing can refute equivalence and never confirm it | Mathematical impossibility (an instance of D-6), merged as a note | "Exhaustive comparison on a finite input domain" also needs the checkers to halt. With that, equivalence is decidable and what remains is cost: \|D\| runs, and coNP-complete for checkers written as Boolean formulas. EP's own checkers (total, bounded records) are in this decidable case |

The test applied throughout is the doc's: "Each entry records what kind of limit it is, what it rules out, and what it rests on, because the ways around a limit live in its assumptions. … Mathematical results cannot be overturned, only sidestepped by changing their assumptions" [source: doc, Engineering philosophy → Limits register]. Each section therefore numbers its assumptions, and each way around names the assumption it drops.

None of the three is a **mathematical result** in the sense of F-D5 ("a theorem that *bounds* what is achievable without forbidding it" [source: `../README.md`]). Each forbids. The bounds proved along the way (the m + n − 2 test length for automata, the N-step horizon for finite-state guests) go under "stays open". The F-D5 decision changes no category here `[reasoned]`.

---

## L23. Authorization regress

### L23.1 What is claimed

AF §8 row 4: "Authorization regress | Mathematical impossibility, as an instance of the audit's proposed L6 (not yet filed) | A monitor that authorizes changes to itself with no outside authority | Self-certification. Sidestepped by a smaller or external trust base and owner approval" [source: AF §8]. wp1: "claimed; … the step from L6 to this entry is an analogy until someone writes the derivation. … Owed: the derivation, or a reclassification as an engineering constraint, by Formal with Recursive evolution" [source: wp1 §4, WP1-L23].

The monitor in question is specified in AF: "Replacing the policy is itself an action whose rule requires the owner's signature, so no proposer can widen its own authority". "There are no deny rules and no rule priorities, so adding a rule can only widen and removing one can only narrow" [source: AF §3.6]. At independence level I3, "the monitor's code and policy change only through a higher-authority path than any proposer's update path (foundational rule 12)" [source: AF §3.5].

Formal's L6 rules out "A consistent, recursively axiomatized system strong enough for arithmetic proving its own consistency (Gödel II), or trusting its own successor's soundness by its own proof (Löb's theorem; the 'Löbian obstacle')" [source: `2026-11-30-formal-entries.md`, L6].

### L23.2 Two readings need two models

"Authorizes changes to itself" can mean two things, and only one of them involves provability.

- **Model R (authority).** Approval is a decision: a signature check, a policy match, a vote. This is AF's monitor. It decides policy replacement by checking the owner's signature, not by proving anything.
- **Model P (proof).** Approval is a formal proof, in the approver's own theory, that the successor is safe. This is the doc's Generation 3 pipeline when "formal checks where possible" [source: doc, Toward self-improving contracts, step 2] are applied to the verification layer itself.

### L23.3 Model R: statement and proof

**Model R.**
- **Components.** A finite set `V`. Each component `i` has an **approver set** `A(i) ⊆ V` and an **enforcer** `e(i) ∈ V ∪ {none}`, the component that executes a change to `i`. `e(i) = none` means enforcement by something outside the model. `i` is **frozen** if `A(i) = ∅` and `e(i) = none`: no change to it is possible.
- **Adoption.** A change to `i` takes effect if its enforcer executes it. A sound enforcer executes a change only if every approver in `A(i)`, and at least one approver, approved it.
- **Faults.** A fault set `S ⊆ V`, with no independence assumed. A faulty approver approves anything. A faulty enforcer executes anything, bypassing the approvers. A sound approver never approves a bad change. A bad change to a component makes that component faulty.
- **Derived notions.** `𝒟(i)` is the family of fault sets under which a bad change to `i` can be adopted. The closure `cl(S)` adds, repeatedly, every `i` with `cl(S) ∈ 𝒟(i)`: corruption spreads. A nonempty `Z` is **self-sustaining** if `Z ∈ 𝒟(i)` for every `i ∈ Z`: the joint fault of `Z` can change every member of `Z` arbitrarily with no other component involved. The **approval graph** has an edge `j → i` when `j ∈ A(i)` or `j = e(i)`. A **source SCC** is a strongly connected component with no edge entering it from outside.

**Theorem 23.1 (the regress).**
(a) *One step.* For non-frozen `i`: `S ∈ 𝒟(i)` if and only if `e(i) ∈ S`, or `A(i) ≠ ∅` and `A(i) ⊆ S`.
(b) *Roots.* Every component is downstream of some source SCC. Every source SCC is either a frozen singleton or self-sustaining. A source SCC `Z` cannot be corrupted from outside: if `S ∩ Z = ∅` then `cl(S) ∩ Z = ∅`.
(c) *Regress.* If no component is frozen, some self-sustaining set exists that no component outside it can protect. Every guarantee against bad changes to its members rests on the assumption that it is not jointly faulty, and nothing inside the system can discharge that assumption. With approvers only (`e ≡ none`), the minimal self-sustaining sets are exactly the source SCCs.
(d) *Self-enforcement.* If `e(i) = i`, then `{i}` is self-sustaining whatever `A(i)` is. Approvals required of others, the owner's included, are bypassed when `i` is faulty.

*Proof.*
(a) If `e(i) ∈ S`, the faulty enforcer executes. If `∅ ≠ A(i) ⊆ S`, every approver can approve, and either enforcer executes. Conversely, suppose `e(i) ∉ S`. If some approver `j ∈ A(i) \ S` exists, it is sound and refuses, so the sound enforcer does not execute. If `A(i) = ∅`, nothing approves. With `e(i) = none` the same argument applies without the first case.
(b) The condensation of a finite digraph is acyclic, and every vertex of a finite DAG is reachable from a source, so every component is downstream of a source SCC. Let `Z` be a source SCC. Every predecessor of a member lies in `Z`. A frozen component has no in-edges, so it can only be a singleton SCC. A non-frozen member `i` has `e(i) ∈ Z` or `∅ ≠ A(i) ⊆ Z`, so `Z ∈ 𝒟(i)` by (a). For the last claim, suppose `S ∩ Z = ∅` and let `i ∈ Z` be the first member of `Z` to enter the closure. At that moment `e(i)` or all of `A(i)` is already corrupted. But both lie in `Z`, and no member of `Z` is corrupted yet, which is a contradiction.
(c) Source SCCs exist. With no frozen component, (b) makes each one self-sustaining and unreachable from outside, and components outside it are not its predecessors, so they have no say in its changes. With approvers only, a self-sustaining `Z` satisfies `∅ ≠ A(i) ⊆ Z` for every member, so `Z` is closed under predecessors and contains a source SCC. Conversely, no proper nonempty subset of an SCC is closed under predecessors.
(d) `e(i) = i ∈ {i}`, so `{i} ∈ 𝒟(i)` by (a). ∎ `[reasoned]`

*Remark (added in verification).* With nothing frozen, the whole set `V` is always self-sustaining, because every `A(i)` and `e(i)` lies in `V`. So the existence clause of (c) holds trivially, and "nothing outside it" is vacuous for `V`. The content of 23.1 is *which* set is the root: a source SCC, which is all of `V` only when the approval graph is strongly connected and can be a single component ((b), (d)) `[reasoned; computed: verify.py V1]`.

**Corollary 23.1.1 (the doc's open question).** The doc asks how verification and governance "evolve through a separate, higher-authority process without that process becoming a new frozen layer" [source: doc, recursive evolution starting questions]. By (b), in any finite tower of higher authorities the top is either frozen or a self-sustaining set. If the doc's rule 11 ("No permanent freezing … the verifiers and the governance process all stay evolvable" [source: doc, rule 11]) is applied to the top, the top must be **self-amending**, as Nomic and Tezos are (the doc's own examples). Its integrity is then an assumption the system cannot check. This does not make the doc's goal impossible. It says exactly what the goal costs: one stated assumption about one chosen root `[reasoned]`.

**Corollary 23.1.2 (shared code).** The doc also asks "What prevents circular self-approval when proposer, verifier and governance share code, data or training?" [source: doc, same list]. Components that share an artefact fail together. In Model R they act as one component for fault purposes, so a cycle among them becomes a self-sustaining set of size one. Diversity of lineage enlarges the root, which is what L6's evidence calls "a necessary condition for independence, not a sufficient one" `[reasoned]`.

**AF as an instance** `[computed: l23_regress.py, part B]`. AF is modelled as follows: owner-signed policy and Tier 1 weight swaps installed by the monitor; monitor code installed by a loader that checks the owner's signature (AF I3); the owner rotating its own key. The roots (source SCCs) are `{owner}`, plus `{loader}` if the loader is ROM. If the loader is updatable and installs its own updates (variant B2), `{owner}` is the only source SCC, but by 23.1(d) `{loader}` is a self-sustaining singleton: its own fault changes the loader and then the monitor without the owner (B2's minimal corrupting sets for the monitor are `{owner}` and `{loader}`) `[computed: l23_regress.py B2 output; verify.py V2]`. The "loader" is this file's model of AF's "higher-authority path"; AF does not name one. The monitor alone can replace the policy and the weights, because it enforces them. In the case L23 names, where the monitor approves and installs its own code and policy, `{monitor}` is a self-sustaining root. In the "owner approves, monitor installs" variant, a faulty monitor bypasses the owner (B6). Only enforcement outside the monitor removes it as a single point for its own code (B7).

### L23.4 Model P: the derivation from L6

**Model P.** The approver `M₀` reasons in a theory `T₀`. The successor `M₁` reasons in `T₁` and takes an action `x` only after finding a `T₁`-proof of `acc(x)` ("x is acceptable"). `M₀` can verify that much by inspecting `M₁`'s code. This is the "tiling agents" set-up, which states that the approver must then prove the soundness instance `∀x : ⊢₀⌜φ(x)⌝ → φ(x)` for its offspring [source: Yudkowsky & Herreshoff, "Tiling Agents for Self-Modifying AI, and the Löbian Obstacle", early draft of 7 Oct 2013, §2, eqs. (2.3)–(2.5)]. `M₀` approves `M₁` only if

  `T₀ ⊢ Safe(M₁)`, where `Safe(M₁) := ∀x (Prov_{T₁}(⌜acc(ẋ)⌝) → acc(x))`.

**Theorem 23.2 (the Löbian obstacle for proof-based approval).** Assume:
1. `T₀` is consistent, extends PA, and has a Σ⁰₁ formula representing its axioms. Under these conditions Gödel II holds for the standard consistency statement [source: SEP, "Gödel's Incompleteness Theorems", §3.1 and §3.3 (Feferman 1960 variant)].
2. `T₁` is presented by a Σ⁰₁ formula and `Prov_{T₁}` is the standard provability predicate built from it, so `Prov_{T₁}` is Σ⁰₁ and formalized modus ponens holds for it in PA. (The proof uses both. `M₁` checks `T₁`-proofs by a program, so its proof relation is decidable.) Provable inclusion: `T₀ ⊢ ∀y (Prov_{T₀}(y) → Prov_{T₁}(y))`. This holds, for example, for `T₁ = T₀`, or for `T₁` equal to `T₀` plus Σ⁰₁-presented further axioms.
3. Some action is provably unacceptable: `T₀ ⊢ ¬acc(b̄)` for some `b`.

Then `T₀ ⊬ Safe(M₁)`. `M₀` approves no successor whose theory contains its own. That includes `T₁ = T₀`: `M₀` cannot approve an unchanged copy of itself by this criterion.

*Proof.* Suppose `T₀ ⊢ Safe(M₁)`. Instantiating at `b̄` gives `T₀ ⊢ Prov_{T₁}(⌜acc(b̄)⌝) → acc(b̄)`. With hypothesis 3, `T₀ ⊢ ¬Prov_{T₁}(⌜acc(b̄)⌝)`.
Next, `⊥ → acc(b̄)` is a logical truth, so `Prov_{T₁}(⌜⊥ → acc(b̄)⌝)` is a true Σ⁰₁ sentence, and `T₀` proves it. Formalized modus ponens for `T₁`, provable in PA as D3 is for a theory's own predicate, then gives `T₀ ⊢ Prov_{T₁}(⌜⊥⌝) → Prov_{T₁}(⌜acc(b̄)⌝)`. Hence `T₀ ⊢ ¬Prov_{T₁}(⌜⊥⌝)`.
By hypothesis 2, `T₀ ⊢ Prov_{T₀}(⌜⊥⌝) → Prov_{T₁}(⌜⊥⌝)`, so `T₀ ⊢ ¬Prov_{T₀}(⌜⊥⌝)`, which is `T₀ ⊢ Cons(T₀)`. That contradicts Gödel II: "Assume F is a consistent formalized system which contains elementary arithmetic. Then F ⊬ Cons(F)" [source: SEP, Gödel's Incompleteness Theorems, §3.1]. ∎ `[reasoned]`

The derivability conditions D1–D3 are taken from SEP §3.2 `[source]`. The use of D1 and D3 for another theory's predicate inside `T₀` is the standard argument `[reasoned]`.

**Corollary 23.2.1 (no gain from trusting yourself).** With `T₁ = T₀`, if `T₀ ⊢ Prov_{T₀}(⌜acc(b̄)⌝) → acc(b̄)` then `T₀ ⊢ acc(b̄)`. This is Löb's theorem: "F ⊢ Prov_F(⌜A⌝) → A if, and only if, F ⊢ A … the instances of soundness (reflection principle) provable in a system are exactly the ones which concern sentences which are themselves provable in the system" [source: SEP, Gödel's Incompleteness Theorems, §4.3; Provability Logic, §1 and the proof in §4.1]. A proof-based approver trusts its successor's verdict on an action only where it could already prove that verdict itself.

**Corollary 23.2.2 (a smaller base cannot certify the system).** If `T_s ⊆ T₀` and `T_s ⊢ Cons(T₀)`, then `T₀ ⊢ Cons(T₀)`, against Gödel II. A trust base *contained in* the system therefore cannot prove the system consistent. It can only check the system's individual outputs, for example proof objects checked by a small kernel. That kind of soundness is relative: it rests on the kernel's own soundness, which is assumed. This sharpens L6's "an external or strictly smaller trusted base" `[reasoned]`.

**Corollary 23.2.3 (finite descent).** If each approver trusts `T+α` (`T` with soundness schemas iterated α times), "the corresponding agent Aα who believes in the theory T+α can create the corresponding agent Aβ iff β < α", so a chain of approvals is finite [source: Yudkowsky & Herreshoff, §3. The text is an early draft, not peer reviewed, and its footnote 13 flags part of §3's reasoning as unchecked].

The modal shadow of Theorem 23.2 is checked on finite frames. In the provability logic GL, `□(□a → a) ∧ □¬a → □⊥` holds on all 242 strict partial orders with up to 4 worlds: self-trust plus one refutable action proves one's own inconsistency. The Löb axiom is valid on all of them. Reflection `□p → p` and consistency `¬□⊥` each have a one-world countermodel `[computed: l23_regress.py, part C]`. GL is sound and complete for finite transitive irreflexive frames (Segerberg). By Solovay's theorem, GL ⊢ A iff PA proves every arithmetical realization of A [source: SEP, Provability Logic, §3.1, §3.2, §4.2]. So the `¬□⊥` countermodel is a finite certificate of Gödel II for PA.

### L23.5 Verdict on wp1's and AF's wording

1. **"An instance of L6" holds for Model P and fails for AF's monitor.** Theorem 23.2 is L6's second clause made precise, with a complete derivation from Gödel II. AF's monitor approves a policy by checking a signature (AF §3.6). That involves no theory and no provability predicate, so L6 does not apply to it. What AF runs into is Theorem 23.1: elementary, true with a single component, and not an instance of L6. The sibling file reached the same conclusion for L24 `[reasoned]`.
2. **"Rules out a monitor that authorizes changes to itself with no outside authority" is overstated.** Such a monitor exists, and it can be useful. AF's own rule algebra gives a counterexample to the strong reading. If the monitor may remove its own rules without outside approval, the new allowed set `W' ⊆ W`, so `W ⊆ Acc` implies `W' ⊆ Acc`: a sound monitor stays sound, and the check "W' is W minus some rules" is syntactic. What is ruled out is narrower. In Model R, self-approval gives no protection against the monitor's own fault (23.1(d)). In Model P, proof-based self-approval cannot approve an equally strong successor (23.2). In short, self-approval can *preserve* a guarantee but never *ground* one `[reasoned]`.
3. **"Sidestepped by … owner approval" is incomplete.** Owner approval does not help if the monitor installs its own update: a faulty monitor skips it (23.1(d); B6 `[computed]`). The update must be *enforced* by something the monitor cannot corrupt, which is what AF's I3 path provides (B7 `[computed]`). Even then the regress is not removed. It ends at the owner and at whatever installs the loader. That is a frozen ROM stage (B1), or, if the loader installs its own updates (B2), the loader itself. By 23.1(d) such a loader is a self-sustaining singleton whose own fault bypasses the owner, exactly as the monitor's does in B6 `[computed: verify.py V2]`. The stated assumption is the soundness of the owner and of that installer (23.1(c), (d)).
4. **"Sidestepped by a smaller … trust base"** holds for checking outputs and fails for certifying the system (Corollary 23.2.2).
5. **wp1 §5 lists L23 as depending on L6 being filed.** Theorem 23.1 does not depend on it. Theorem 23.2 *is* L6.
6. **"Or a reclassification as an engineering constraint":** no. No engineering progress removes the root. Engineering chooses the root, hardens it and limits the damage when it fails, and that engineering belongs under "stays open" (rule 3's research objective) `[reasoned]`.

### L23.6 Assumptions, and the ways around

| # | Assumption | Way around (drops this assumption) | What it costs |
|---|---|---|---|
| R1 | Every change to a component goes through its approvers and enforcer (complete mediation of changes) | None: without mediation there is no authorization to reason about | — |
| R2 | Worst-case faults: any set of components may be faulty together; faulty ones approve or execute anything | Diversity: k-of-n approval across independent lineages, so a bad change needs a joint fault. Detection after the fact: outside observers of the root; staged, reversible adoption [source: doc, "Verification is evidence, not proof"] | Independence is an assumption. Shared code, data or training correlates faults (Cor. 23.1.2; L101 common mode) |
| R3 | Finite structure, nothing frozen, no authority outside it | An outside authority (the owner): the root moves outside the system and its soundness is assumed. A frozen root (ROM), which rule 11 excludes for the judging mechanisms ("the verifiers and the governance process all stay evolvable") but the owner may accept for hardware | The regress ends by assumption, not by proof |
| R4 | Enforcement of a component's update by the component itself (for 23.1(d)) | Enforcement by a component it cannot corrupt (AF I3's loader) | That enforcer joins the root's assumption |
| P1 | Approval is a proof in the approver's own theory | Evidence-based adoption (shadow runs, staged slices, rollback) [source: doc, Toward self-improving contracts, step 3] | Assurance is statistical, not proof |
| P2 | `T₁` provably contains `T₀` | Strictly weaker successors | Strength decreases at every step, and chains are finite (Cor. 23.2.3) |
| P3 | `T₀` must certify `T₁` itself | An external, stronger theory: "ZF can easily prove PA consistent" [source: Yudkowsky & Herreshoff, fn. 10]. A small kernel checking each output | The regress moves to the stronger theory, or relative soundness only |
| P4 | Soundness on the standard numbers, unboundedly | Herreshoff's descending family `T–n`: consistent and tiling indefinitely, but `T–0 ⊢ ∃n ¬ψ(n)`, "not sound on the standard numbers" [source: Yudkowsky & Herreshoff, §4.1]. Fallenstein's parametric polymorphism: `T_κ` proves successors "safe for κ steps" [source: same, §4.2] | A false belief about the standard numbers; or a horizon κ |
| P5 | The standard provability predicate (the derivability conditions) | Rosser-style predicates, with which "one can prove the 'consistency' of F in F" [source: SEP, Gödel's Incompleteness Theorems, §3.1] | The provable sentence no longer expresses consistency. This is not a real way around `[reasoned]` |
| P6 | (added in verification) `Safe(M₁)` covers `T₁`-proofs of every length: the successor acts on any proof it finds | A successor that acts only on proofs of length at most a fixed `n`, with `T₁ = T₀` and `T₀` given by a decidable axiom list. `T₀ ⊢ ∀x (Prov^{≤n}_{T₀}(⌜acc(ẋ)⌝) → acc(x))`. Only finitely many `x` (codes below a bound fixed by `n`) have such a proof. For each of them the short proof is a `T₀`-proof of `acc(x̄)`, and for the rest `T₀` proves the true bounded statement that no such proof exists (Σ⁰₁-completeness). So `M₀` can approve an unchanged-theory successor under this weaker, still sufficient criterion `[reasoned]` | The successor ignores every proof longer than `n`. `T₀`'s proof of the bounded statement grows with `n`. Whether a successor bounded at `n` can in turn approve one bounded at `n` is not settled here; related results on finitistic consistency statements (Pudlák 1986) were not opened `[unverified]` |

### L23.7 Category

Both parts are **mathematical impossibilities**. Theorem 23.1 forbids a closed, unfrozen approval structure without a self-sustaining root. It is a logical consequence of the model, in the same sense as formal's L10 ("a logical consequence") and the sibling's L124 [source: `2026-11-30-formal-entries.md`, L10; sibling file, L24.6]. Theorem 23.2 is L6. Neither is an engineering constraint, because no progress changes them under their assumptions. The rows above are the sidesteps [source: doc, rule 2; Limits register]. Recommendation: file Theorem 23.1 as **L123**, and fold Theorem 23.2 into **L6** as its worked instance (amended entry below).

### L23.8 Executable checks — [`l23_regress.py`](2026-11-30-formal-wp1-proofs-L23-L30-L36/l23_regress.py), output [`l23_regress.out`](2026-11-30-formal-wp1-proofs-L23-L30-L36/l23_regress.out)

- **A1.** All 66,066 approver-only structures on 1 to 4 components (65,536 on exactly 4). Of the 4-component ones, 50,625 have no frozen component, and 12,209 of those have a root that is a single self-approving component (some `A(i) = {i}`; 15⁴ − 14⁴). The script checks (a) against a brute force over every behaviour of the faulty parties. It checks that the minimal nonempty closed sets and the minimal self-sustaining sets equal the source SCCs, that every source SCC is self-sustaining and contains a cycle, that no fault set disjoint from a root ever corrupts it, and that every component is downstream of a root. Zero violations `[computed]`.
- **A2.** All 32,916 structures with enforcers on 1 to 3 components (32,768 on exactly 3): (a) against brute force; 23.1(d); every source SCC frozen or self-sustaining; every component downstream of one. Zero violations `[computed]`.
- **B.** AF's structure and its variants (§L23.3), B1–B7 `[computed]`.
- **C.** GL on finite frames: the Löb axiom valid on 242 frames; the Theorem 23.2 shadow valid; one-world countermodels to reflection and consistency. The Löb axiom fails on all 163 transitive frames with up to 3 worlds that have a reflexive world, the negative side of the frame correspondence [source: SEP, Provability Logic, §3.1] `[computed]`.

### L23.9 Proposed register entries

```json
{
  "id": "L123",
  "title": "Authorization regress: every approval structure ends in a frozen or self-approving root",
  "category": "mathematical-impossibility",
  "rules_out": "Discharging, from inside a finite approval structure for changes to a system's own mechanisms with no frozen component, the trust assumption on its root. Every such structure has a root: a source component of the approval graph, a nonempty set of components that approve and enforce one another's changes and whose changes no component outside it approves or enforces. The root's joint fault can change every member arbitrarily, and no component outside it can protect it or shrink it. The root is the whole structure only when the approval graph is strongly connected; that the whole structure can change itself by failing together is trivial. A monitor that approves or installs its own changes is such a set by itself: its own fault suffices to change it, including widening its authority, whatever approvals its policy requires of others. Self-approval can preserve a guarantee (a sound monitor that only narrows its own policy stays sound) but cannot ground one",
  "rests_on": "(1) Every change to a component is adopted only through its approvers and its enforcer (the component that executes the change). (2) Worst-case faults: a faulty approver approves and a faulty enforcer executes anything, and any set of components may be faulty together. (3) Finitely many components, none frozen (doc rule 11: 'the verifiers and the governance process all stay evolvable'), and, for the root to lie inside the system, no authority outside it. Nothing about arithmetic or provability is assumed: the result holds with one component and is not an instance of L6. When approval is a formal proof in the approver's own theory, a separate result applies, which is L6 (an approver cannot approve a successor whose theory contains its own)",
  "stays_open": "Choosing the root, not escaping it. An authority outside the system (the owner) makes the owner the root, whose soundness is then assumed. Each component's updates enforced by something it cannot corrupt (AF I3: a loader that checks the owner's signature); without this, outside approval is bypassed. The loader's own updates need the same, from a ROM stage or the owner directly, or the loader becomes the self-sustaining singleton. A frozen root (ROM), which rule 11 excludes for the judging mechanisms but the owner may accept for hardware. A diverse root: k-of-n approval across independent lineages, so a bad change needs a joint fault; shared code, data or training correlates faults and shrinks the root (common mode, L101). Damage limits after a root fails: staged, reversible adoption and outside observation (doc). For the doc's open question: a higher-authority process that is not frozen is, within the structure, a self-amending root (as Nomic and Tezos are), so its integrity is an assumption to be stated and kept cheap to revise",
  "evidence": [
    "Theorem 23.1 and Corollaries 23.1.1-23.1.2 with complete proofs, `architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L23-L30-L36.md` section L23 `[reasoned]`",
    "Exhaustive check: all 66,066 approver-only structures on 1 to 4 components and all 32,916 structures with enforcers on 1 to 3; minimal self-sustaining sets equal source SCCs; roots cannot be corrupted from outside; a self-enforcing component is a self-sustaining singleton `[computed: 2026-11-30-formal-wp1-proofs-L23-L30-L36/l23_regress.py]`",
    "AF as specified (section 3.6, I3), with its higher-authority path modelled as a loader that checks the owner's signature: the source components are the owner (plus the loader if it is ROM); a loader that installs its own updates is a self-sustaining singleton whose fault alone can change the monitor; the monitor alone can replace the policy and weights it installs; when the monitor installs its own update, owner approval is bypassed by a faulty monitor `[computed: l23_regress.py part B; verify.py V2]`",
    "AF section 8 row 4 and wp1 WP1-L23 `[source]`. AF's claim 'an instance of L6' does not apply to its signature-checked monitor: no theory or provability predicate is involved `[reasoned]`",
    "Doc rules 11 and 12, Who may change what, and the recursive-evolution questions (frozen layer; circular self-approval; Nomic, Tezos) `[source]`"
  ],
  "status": "proposed",
  "origin": "architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L23-L30-L36.md, from wp1 WP1-L23 (AF section 8 row 4)"
}
```

Amended **L6**, the formal entry that L23's proof-based form instantiates. `rules_out` keeps its text and gains the worked instance. `rests_on` and `stays_open` are rewritten to state the hypotheses and the costed ways around. `evidence` keeps its original item and adds sources.

```json
{
  "id": "L6",
  "title": "A system cannot certify its own soundness",
  "category": "mathematical-impossibility",
  "rules_out": "A consistent, recursively axiomatized system strong enough for arithmetic proving its own consistency (Gödel II), or trusting its own successor's soundness by its own proof (Löb's theorem; the \"Löbian obstacle\"). Worked instance (WP1-L23, proof-based form): an approver that approves a successor only on a proof, in its own theory T0, that every action the successor proves acceptable is acceptable, cannot approve any successor whose theory provably contains T0, including an unchanged copy of itself, as soon as T0 refutes some action; and a reflection instance it can prove for its own theory adds nothing it could not already prove",
  "rests_on": "Consistency; an effectively (Sigma-1) presented axiom set; enough arithmetic (an extension of PA for Feferman's version; something like PRA at minimum for the standard proofs); a provability predicate satisfying the derivability conditions. Goedel II is intensional: with a Rosser-style predicate a 'consistency' sentence is provable but no longer expresses consistency. The results do not rule out an external, stronger base certifying a system, or a smaller base checking each output; a base contained in the system cannot prove the system consistent",
  "stays_open": "An external, stronger trusted base (ZF proves Con(PA)), which moves the regress; a small trusted kernel that checks every output's certificate (relative soundness); strictly weaker successors (an agent trusting T+alpha can approve T+beta only for beta < alpha, so chains are finite); successors that act only on proofs up to a fixed length n, which T0 can approve even with T1 = T0 by checking the finitely many short proofs (the approval proof grows with n; whether the bound must shrink along a chain is not settled); technical constructions that tile without descent at a stated cost (Herreshoff's T-n: consistent but not sound on the standard numbers; Fallenstein's parametric polymorphism: successors proven safe for kappa steps); bounded properties checked by decision procedures; staged, reversible adoption that limits the damage when a verifier is wrong (doc: 'Verification is evidence, not proof')",
  "evidence": [
    "Audit B10 `[reasoned; precise sources unverified, prior-art F14]`. The coordinator model's `unsound-verifier` mutant shows concretely that every protocol guarantee is conditional on the verifier being sound (`M-formal-0042` `[computed]`). The meta-architecture's verify-pass gate requires a different lineage, which is a necessary condition for independence, not a sufficient one",
    "Precise sources for the statement, replacing B10's 'unverified': Goedel II for a consistent formalized system containing elementary arithmetic; the derivability conditions; Feferman's variant for extensions of PA with Sigma-1 axioms; Loeb's theorem and the reflection principle (SEP, Goedel's Incompleteness Theorems, sections 1.2.1, 3.1-3.3, 4.3; SEP, Provability Logic, sections 1, 4.1) `[source]`; Goedel 1931 and Loeb 1955 not opened `[unverified]`",
    "Theorem 23.2 and Corollaries 23.2.1-23.2.3, derivation from Goedel II, `architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L23-L30-L36.md` section L23.4 `[reasoned]`",
    "The Loebian obstacle, finite descent through T+alpha, and the T-n and parametric-polymorphism workarounds: Yudkowsky and Herreshoff, 'Tiling Agents for Self-Modifying AI, and the Loebian Obstacle', early draft, 7 Oct 2013, sections 2-4 `[source; not peer reviewed]`",
    "GL shadow of the instance and one-world countermodels to reflection and consistency on all 242 finite strict partial orders with up to 4 worlds; with Segerberg's completeness and Solovay's theorem (SEP, Provability Logic, sections 3.2, 4.2) `[computed: 2026-11-30-formal-wp1-proofs-L23-L30-L36/l23_regress.py]`"
  ],
  "status": "proposed",
  "origin": "architecture/limits-register/proposals/2026-11-30-formal-entries.md; amended by architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L23-L30-L36.md"
}
```

---

## L30. Repair adequacy

### L30.1 What is claimed

RL §7 row 2: "Repair adequacy | Mathematical impossibility | Deciding that a verified op is the semantically right repair for arbitrary guest code | Same [as the row above: Rice's theorem]. Open: author-declared recovery points, postcondition tests" [source: RL §7]. wp1: "claimed instance of the Rice entry; the reduction is not written. … Owed: the reduction, or a merge into the Rice entry as an instance" [source: wp1 §4, WP1-L30]. RL itself notes: "A verified wrong repair is still wrong. The verifier shows the write does what the op says, not that the op is the right repair" [source: RL §5].

The relevant design facts in RL are these. Fault context `FC` v0 has "No free text, no symbol names, no raw instruction bytes" [source: RL §2.4]. The verifier "never parses machine code" [source: RL §2.5]. The ops include `SKIP_INSN` (`pc := a+n`) and `JMP_RECOVERY` to an author-declared stub [source: RL §2.3].

### L30.2 Model A

- **Guest.** A deterministic program `P`, for a guest machine that is Turing-complete in the unbounded-memory idealization. Its input up to the trap is fixed. For the extensional form below, the continuation reads an input after the trap, so that it has an input–output partial function. With a fixed input throughout, the continuation computes a single value. 30.2(c) is then undecidable by a reduction from the halting problem, not from Rice's theorem. `P` runs until a trap at address `a` with trap state `σ_a`.
- **Repair language.** A finite set `R` of ops, each a computable map on trap states (RL §2.3). The verifier `V(FC, policy, r)` accepts or rejects. `FC = φ(σ_a)` is a computable projection of the trap state.
- **Continuation.** `ρ(P, r)` is the run from `r(σ_a)`.
- **Specification.** "Semantically right" is undefined in RL, so adequacy is taken relative to a stated specification `S`, in one of three forms. **Safety** `S_safe(B)`: `ρ` never executes an event in a decidable bad set `B`, such as a write outside the region, a second fault or a wrong output. **Reaching** `S_live(Q)`: `ρ` reaches a declared recovery point or finishes its task. **Extensional** `S_ext(𝒞)`: the continuation's input–output partial function lies in a class `𝒞`, for example "equals the reference".
- **Problem.** `ADEQ_S`: given `(P, a, r)` with `V` accepting `r`, decide whether `ρ(P, r)` meets `S`.

### L30.3 Statements and proofs

**Theorem 30.1 (a code-free context cannot decide adequacy).** Assume:
1. The decider sees only `FC` and the policy.
2. `FC` does not determine the code executed after the repair. This is true of FC v0 by design.
3. `S` is nontrivial on the continuations consistent with some FC value `f`.

Then no rule on `FC`, deterministic or randomized and of any computing power, decides adequacy for all guests. A sound rule, one that never accepts an inadequate repair, rejects `r` on every `f` for which some consistent guest makes `r` inadequate.

*Proof.* Take guests `P₁, P₂` with `FC = f` such that `r` is adequate for `P₁` and not for `P₂`. A rule gives both the same acceptance probability `p`. It accepts the inadequate `P₂` with probability `p` and rejects the adequate `P₁` with probability `1 − p`. Exactness would need `p = 0` and `p = 1` at once, and soundness forces `p = 0`. ∎ `[reasoned]`

This needs no computability assumption and holds for finite-state guests too. It has the same shape as the sibling's L120 and L124.

**Theorem 30.2 (white-box undecidability; an instance of D-6).** Let the decider see all of `P`: code, input and trap state. Let the guest be Turing-complete. Let `R = {r*}`, where `r*` resumes at guest-controlled code (`SKIP_INSN`, or a jump to a stub whose code belongs to the guest), and let `V` accept `r*` on an FC value that is realizable with arbitrary code after the trap. Then:
(a) For `S_safe(B)`, where guest code can produce a `B`-event at will and can simulate any machine without producing one, `ADEQ` is **Π1-complete**: co-r.e. and not r.e. This holds for "a write outside the region", "a second fault" and "print 0". "`B` nonempty" alone is not enough. With `B` = "an instruction of some kind needed for computing is executed", adequacy is decidable by a bounded walk `[computed: verify.py V3, B = "an INC executes", all machines with 1–4 instructions]`.
(b) For `S_live(Q)`, under the same condition on `Q`, `ADEQ` is **Σ1-complete**: r.e. and not co-r.e.
(c) For `S_ext(𝒞)` with `𝒞` nontrivial (some partial computable function is in `𝒞` and some is not), `ADEQ` is undecidable.

*Proof.* Let `G_M` be: trap at `a`, then code simulating the machine `M` on blank input, with `M`'s halt replaced by a `B`-event for (a) or by reaching the recovery point for (b). The map `M ↦ G_M` is computable. Every `G_M` traps at the same instruction with the same registers and flags. Only the code after the trap, which `FC` v0 does not carry, differs. So every `G_M` has the same `FC` and the same verdict from `V`.
(a) `r*` is adequate for `G_M` if and only if `M` never halts. So the complement of the blank-tape halting set many-one reduces to `ADEQ`. That set is many-one equivalent to SEP's `K` by the s-m-n theorem `[reasoned]`, and its complement is Π⁰₁-complete [source: SEP, "Recursive Functions", §3.6.1: "\overline{K} is Π⁰₁-complete"], so `ADEQ` is not r.e. It is co-r.e.: simulate the continuation and answer "inadequate" at the first `B`-event. With `B` = "print 0" this is Turing's printing problem: "there can be no machine E which, when supplied with the S.D of an arbitrary machine M, will determine whether M ever prints a given symbol (0 say)" [source: Turing 1936, §8, p. 248, read in the OCR text of the scan; quoted with the OCR errors corrected].
(b) `r*` is adequate if and only if `M` halts, so the halting set reduces to `ADEQ`. Membership is by simulation.
(c) For a program `e`, let `G_e` be: trap, then run `e` on the guest's input and output the result. Under `r*`, the continuation computes `φ_e`. So `e ∈ I_𝒞 = {e : φ_e ∈ 𝒞}` if and only if `(G_e, a, r*) ∈ ADEQ`. `I_𝒞` is a nontrivial index set, undecidable by Rice's theorem: "If I is a non-trivial index set, then I is undecidable" [source: SEP, Recursive Functions, §3.2, Theorem 3.4 (Rice 1953). SEP's text reads "non-trivial if I ≠ ∅ or I ≠ ℕ", followed by "it fails to either include or exclude all indices"; the intended condition is "neither ∅ nor ℕ"]. ∎ `[reasoned]`

**Corollary 30.2.1 (choosing the op).** A procedure that returns an adequate op from `R` when one exists, and "none" otherwise, decides `ADEQ` when `|R| = 1`. Choosing the right repair is therefore at least as hard as checking one `[reasoned]`.

**Corollary 30.2.2 (one procedure, not one table).** For a fixed guest and trap, adequacy of each op is a fixed bit, and a lookup table "decides" it. The theorem concerns one procedure for all guests. Per-scenario reference patches, such as phase 04's, do not contradict it `[reasoned]`.

**Theorem 30.3 (bounded checks).**
(a) For every `h` there is a guest whose accepted repair is inadequate for `S_safe` while its continuation shows no bad event in its first `h` steps.
(b) There is no computable `h(P)` such that every inadequate repair shows its violation within `h(P)` steps. Otherwise simulating `h(P)` steps would decide `ADEQ_safe`, against 30.2(a).
(c) If the guest is finite-state with `N` configurations (deterministic, fixed input), `ADEQ` for `S_safe` and `S_live` is decidable by simulating at most `N` steps. Within `N` steps the run stops or repeats a configuration, and after a repeat it cycles through configurations it has already visited. For guests with nondeterministic inputs or interrupts, both questions become graph searches over at most `N` configurations: reachability of a `B`-event, and the absence of a `Q`-free cycle or dead end. `N` can be as large as (code positions) × 2^(memory bits). ∎ `[reasoned]`

### L30.4 Verdict on wp1's and RL's wording

1. **The reduction holds once "semantically right" is given a specification.** For safety and reaching specifications it reduces from the halting problem. For extensional ones it reduces from Rice's theorem proper. Both are D-6, which names "Rice's theorem and the halting problem" [source: doc, Limits register]. "Claimed instance of the Rice entry" is therefore proved `[reasoned]`.
2. **It is stronger than stated.** It holds with a one-op language and a constant verifier verdict (30.2). Under RL's FC v0 it holds without any computability assumption (30.1). A learned Tier 2 that sees only FC v0 cannot be exact even on finite-state guests. Neither can the verifier. It keeps the full fault-context block, which includes the faulting instruction's bytes (RL §2.4), but that block also does not determine the code after the trap. This bears directly on RL's "hardest objection" about what a model can do with the neutral context [source: RL §5] `[reasoned]`.
3. **Without a specification, it is not a decision problem.** The author's intent is not part of the input. RL's own way around, "author-declared recovery points", is exactly how a specification gets supplied `[reasoned]`.
4. **It is weaker than the rhetoric.** Every physical guest is finite-state, so adequacy is decidable in principle (30.3(c)), by exploring a state space that is exponential in memory size. The impossibility belongs to the unbounded idealization. For real machines the operative limit is cost. Sound but incomplete acceptance is also not excluded `[reasoned]`.
5. **"Postcondition tests" refute, they do not decide.** They run some continuations for a bounded time. They refute adequacy when they observe a violation, and they never confirm it (30.3(a), (b)). EP lets such a test act as a judge when it scores or as an added stage when it filters [source: EP §3.1]. In either role it rejects on an observed violation and certifies nothing `[reasoned]`.

### L30.5 Assumptions, and the ways around

| # | Assumption | Way around (drops this assumption) | What it costs |
|---|---|---|---|
| A1 | A specification `S` exists. Without one, nothing is decided at all | The author declares it: recovery points and return paths with postconditions (RL `STUB`, `RETPATH`) | Adequacy becomes the author's claim (WP1-L28 "Marking is a claim") |
| A2 | Turing-complete, arbitrary guests | Finite-state guests: decidable within `N` steps (30.3(c)). Restricted guest code | Exponential in memory. The restriction excludes real kernels |
| A3 | Unbounded specification | A bounded one: no bad event before a declared point within `h` steps, decided by simulation | Says nothing about step `h + 1` (30.3(a)). No computable `h` works for all guests (30.3(b)) |
| A4 | Exact decision, one procedure for all guests | Sound, incomplete acceptance: repairs that carry a certificate (a proof of adequacy checked by a decidable checker). Per-guest tables | Rejects some adequate repairs. Trust moves to the certificate checker (L6) |
| A5 | Decide before running | Runtime monitoring of the actual continuation, with ROLLBACK on violation | Detection, not prevention. Coverage limits (L1, L101) |
| A6 | Worst case over guests | Measured adequacy rates on a fault distribution (Gate 1 survival) | Evidence, not decision. Distribution gap (WP1-L38) |
| A7 | (30.1 only) The decider sees a code-free context | Richer context (code bytes, stubs) | Theorem 30.2 still applies, and RL's injection concern returns [source: RL §2.4] |

### L30.6 Category

**Mathematical impossibility, an instance of D-6.** Theorem 30.2 forbids a uniform exact decider, and only changing the assumptions above sidesteps it [source: doc, rule 2; Limits register]. Theorem 30.1 is a mathematical impossibility relative to the FC interface, like L120. Recommendation: put the white-box part into D-6 as an instance note, and keep one entry, **L130**, because the FC-level form is specific to RL's design and has its own way around (A7). If the owner prefers no instance entries, L130's text becomes a D-6 note and 30.1 joins L120's family. The same reductions make WP1-L28 (a template acceptable at every entry state of a marked site) and the sibling's L20 W2 instances of Theorem 30.2 `[reasoned]`.

### L30.7 Executable checks — [`l30_repair_adequacy.py`](2026-11-30-formal-wp1-proofs-L23-L30-L36/l30_repair_adequacy.py), output [`l30_repair_adequacy.out`](2026-11-30-formal-wp1-proofs-L23-L30-L36/l30_repair_adequacy.out)

The toy guest is a two-counter machine with `FAULT`, `BAD` and `RECOVER` added. Two-counter machines are Turing-complete (Minsky) `[unverified]`, but no proof uses that: the toy only checks the construction.

The halting classifier is sound in three ways: by halting; by an exact configuration repeat or a statically unreachable `HALT`; and by a pumping certificate. The pumping certificate is an earlier configuration at the same `pc` with registers componentwise at most the current ones, such that no register that grew was tested for zero in between. *Proof of soundness:* every nonzero test stays nonzero when registers are offset upward, and every zero test is on an unchanged register, so the segment repeats forever `[reasoned]`.

- **A.** All 2,841,560 machines with 1 to 4 instructions compile to guests with a single fault context, and adequacy takes both values on it. Both context-only rules misjudge some guest (30.1) `[computed]`. The single fault context holds by construction: the toy `fault_context` returns a constant, as FC v0 omits code. What A checks is that adequacy takes both values.
- **B.** 153,052 machines halt and 2,688,508 are certified non-halting, with none uncertified. For every one, `SKIP` is safety-adequate for `G_M` exactly when `M` does not halt, and liveness-adequate exactly when it halts (30.2(a), (b)). Longest halting times by size: 0, 1, 3 and 5 steps `[computed]`.
- **C.** For every `h` from 0 to 64, a guest passes the `h`-step check with an inadequate repair (30.3(a)). A 4-step horizon misses the violation of all 132 slowest four-instruction machines `[computed]`.
- **D.** Registers modulo `m`, all 17,778 programs of up to 3 instructions, `m ∈ {2, 3}`: the exact decision equals the check with horizon `N = L·m²` (30.3(c)). An odometer guest with 7 instructions first violates at step `3m² + 2m − 1` (15, 32, 55, 84, 119, 160 and 207 for `m = 2…8`) against `N = 7m²`. An independent bounded simulator with horizon `t − 1` misses it, and horizons `t` and `N` catch it `[computed]`.

### L30.8 Proposed register entry

```json
{
  "id": "L130",
  "title": "Repair adequacy is undecidable for arbitrary guest code, and undetermined by a code-free fault context",
  "category": "mathematical-impossibility",
  "rules_out": "A procedure that decides, for every guest program, whether a repair op the verifier accepts is adequate: whether the run after the repair meets a stated specification (never reaches a bad event, reaches a declared recovery point, or computes a stated function). This holds with a one-op repair language and a verifier whose verdict never varies. Choosing the right op from a set is at least as hard. A rule that sees only a fault context without the code after the trap (RL's FC v0) cannot decide it even for finite-state guests: two guests with the same context can need opposite verdicts, so a sound context-only rule accepts only where every consistent guest makes the repair adequate",
  "rests_on": "(1) A specification of adequacy is given; without one, 'semantically right' is not a property of the code and nothing decides it. (2) Guests are arbitrary and Turing-complete (unbounded-memory idealization): the safety form is Pi-1-complete (inadequacy is semi-decidable by running), the reaching form Sigma-1-complete, both for bad events or recovery points that guest code can produce at will and can avoid while computing (a bad set such as 'an increment executes' makes the problem decidable), and a nontrivial extensional form is undecidable by Rice's theorem; an instance of D-6. (3) One procedure for all guests; a per-guest table is not excluded. (4) For the context-only form: the decider sees only a context that does not determine the code run after the repair",
  "stays_open": "Finite-state guests: adequacy is decidable by exploring at most N configurations, N up to code size times 2^(memory bits), so the escape exists and is exponential. Bounded specifications checked by simulation (no bad event before a declared point within h steps), which say nothing about step h+1; no computable horizon works for all guests. Sound, incomplete acceptance: repairs carrying a certificate of adequacy checked by a decidable checker, whose soundness rests on L6's trust base. Author-supplied specifications: declared recovery points and return paths with postconditions, which make adequacy the author's claim (WP1-L28). Runtime monitoring of the actual continuation with rollback on violation (L1, L101). Postcondition tests refute adequacy on the runs they execute and never confirm it",
  "evidence": [
    "Theorems 30.1-30.3 and Corollaries 30.2.1-30.2.2 with complete proofs, `architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L23-L30-L36.md` section L30 `[reasoned]`",
    "Rice's theorem (SEP, Recursive Functions, section 3.2, Theorem 3.4); complement of the halting set Pi-1-complete (same, section 3.6.1); Turing 1936 section 8, no machine decides whether an arbitrary machine ever prints 0 `[source]`; Rice 1953 primary not opened (AMS returned HTTP 403) `[unverified]`",
    "Reduction executed on all 2,841,560 two-counter machines with 1-4 instructions (153,052 halting, 2,688,508 certified non-halting, none uncertified): one fault context, adequacy exactly 'M does not halt' (safety) and 'M halts' (reaching); horizon counterexamples for h = 0..64; finite-state guests decided exactly within N = L*m^2 steps, odometer first violation at 3m^2+2m-1 for m = 2..8 `[computed: 2026-11-30-formal-wp1-proofs-L23-L30-L36/l30_repair_adequacy.py]`",
    "RL section 7 row 2, section 2.4 (FC v0 carries no instruction bytes), section 2.5 (the verifier never parses machine code), section 5 ('A verified wrong repair is still wrong') `[source]`"
  ],
  "status": "proposed",
  "origin": "architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L23-L30-L36.md, from wp1 WP1-L30 (RL section 7 row 2); to be filed as an instance of D-6"
}
```

---

## L36. Checker equivalence

### L36.1 What is claimed

EP §8 row 4: "Checker equivalence | Mathematical impossibility (the register's Rice's theorem entry) | Deciding that two different checkers accept the same set, in general | Unrestricted programs. Sidestepped by using one artefact, or by exhaustive comparison on a finite input domain (T1)" [source: EP §8]. wp1: "Merge as an instance of that entry; the reduction is owed" [source: wp1 §4, WP1-L36].

EP's checker is `sq0_pp_check(policy, req, out)`. "Any other return, and any decision value other than ACCEPT, must be treated by the caller as REJECT". Requests are length-prefixed records [source: EP §4]. T1 is exhaustive over "all 65,536 16-bit patterns … and all 4,294,967,296 32-bit patterns", while "Faulting-instruction bytes are sampled, since all equal-length pairs would be 2^32 and 2^64" [source: EP §5].

### L36.2 Model C

A checker is a program `e` in a Turing-complete language. Its accept set is `L(e) = {x ∈ Σ* : e halts on x with ACCEPT}`. Equivalence means `L(e₁) = L(e₂)`. A checker is **total** if it halts on every input.

### L36.3 Statements and proofs

**Theorem 36.1.**
(a) For every fixed checker `e₀`, `{e : L(e) = L(e₀)}` is undecidable. Equivalence is undecidable even with one side fixed, for example the shipped verifier.
(b) In general, equivalence is **Π2-complete**: neither r.e. nor co-r.e.
(c) For checkers promised to be total, equivalence is **Π1-complete**. Inequivalence is r.e.: search the inputs in order and run both checkers. Equivalence is not r.e. This holds even for checkers that carry an explicit clock (at most `|x|` simulated steps of a fixed machine).
(d) There is no computable test budget `β` such that total checkers of size at most `s` that agree on every input of length at most `β(s)` are equivalent.

*Proof.*
(a) `L(e)` is determined by `φ_e`, so the set is an index set. It is nontrivial because it contains `e₀` and misses a checker with any other accept set. Rice's theorem applies [source: SEP, Recursive Functions, §3.2, Theorem 3.4]. SEP lists among its consequences "whether it correctly computes a given function" [source: same].
(b) Membership: `∀x (x ∈ L(e₁) ↔ x ∈ L(e₂))`, where both sides are Σ1, is Π2. Hardness: `TOT` reduces. Map `e` to `e'`, which runs `φ_e(x)` and accepts if it halts. Then `L(e') = Σ*` if and only if `e` is total, which is equivalence with the accept-all checker. `TOT` is Π⁰₂-complete [source: SEP, Recursive Functions, §3.6.1].
(c) Membership: for total checkers, `∃x C₁(x) ≠ C₂(x)` is Σ1. Hardness: map a machine `M` to `D_M`, which accepts `x` iff `M` halts on blank tape within `|x|` steps. `D_M` is total, runs at most `|x|` steps, and is equivalent to reject-all if and only if `M` never halts. The complement of the halting set is Π⁰₁-complete [source: SEP, §3.6.1]. Totality itself is Π2-complete (`TOT`), so a decider could not even check the promise.
(d) If such a `β` existed, testing every input up to length `β(s)` would decide (c). ∎ `[reasoned]`

**Theorem 36.2 (a finite domain alone is not enough).** On the one-input domain `{x₀}`, for checkers that may fail to halt, deciding equivalence with reject-all is the complement of the halting problem, so undecidable: map `M` to "on `x₀`, run `M`, then accept". With totality, or with a step bound that is part of the checker's definition (REJECT when the budget runs out, counted in steps rather than wall-clock time, by WP1-L34), equivalence on a finite `D` is decidable with `|D|` runs of each checker. ∎ `[reasoned]`

**Theorem 36.3 (what the decidable cases cost).**
(a) *Total checkers on a finite domain:* `|D|` runs of each. EP's T1 is specified to exhaust the 2^16 two-byte replacement patterns on both paths, and the 2^32 four-byte ones only "on the host build (S1, labelled) if the run time allows" [source: EP §5]. The equal-length (fault, patch) pairs number 2^32 and 2^64, and the latter would take 584.5 years at an *assumed* 10^9 comparisons per second. That is why T1 samples faulting-instruction bytes. So T1 establishes equivalence only on what it enumerates: the sampled fault bytes crossed with all patterns, for the policy and target classes it runs `[computed]`.
(b) *Checkers written as Boolean formulas over n input bits:* equivalence is **coNP-complete**. It is in coNP because a distinguishing input is a short witness. It is coNP-hard because a CNF `A` is unsatisfiable if and only if "accept iff `A(x)`" is equivalent to reject-all. By Cook's Theorem 1, "If a set S of strings is accepted by some nondeterministic Turing machine within polynomial time, then S is P-reducible to {DNF tautologies}". His proof builds a CNF `A(w)` that is satisfiable iff `M` accepts `w`, so `¬A(w)` is a tautology iff `w ∉ S` [source: Cook 1971, Theorem 1 and proof, pp. 151–152, read as page images]. So no method polynomial in formula size exists unless P = NP (D-13) `[reasoned]`.
(c) *Deterministic finite automata:* decidable by the product construction. Inequivalent DFAs with `m` and `n` states differ on a string of length at most `m + n − 2`. *Proof:* in the disjoint union (`m + n` states) the two start states are inequivalent. Moore's refinement, which starts from the accept/reject split, adds at least one block per unstable round and has at most `m + n` blocks, so it stabilizes within `m + n − 2` rounds. ∎ `[reasoned]`. The bound is attained for all `m, n ≤ 3` `[computed]`. Moore 1956 was not opened `[unverified]`. Deterministic pushdown automata are also decidable (Sénizergues) `[unverified]`.

### L36.4 Verdict on wp1's and EP's wording

1. **"Deciding … in general" is true.** The reduction from Rice is one line (36.1(a)). The exact strength matters for EP. For total checkers, differential testing refutes every inequivalent pair given enough inputs, and confirms none (36.1(c)). No test budget computable from the checkers' size suffices (36.1(d)). This bears on EP's parity level S1 ("production claims only with conformance evidence between the builds" [source: EP §3.4]). For checkers with unbounded inputs, testing alone cannot supply that evidence. For EP's bounded records, only a test of the whole domain can do it by testing alone, and T1's domain sizes put that out of reach beyond 2^32. Non-test evidence (one artefact, C3; equivalence certificates or symbolic equivalence checking, C2) is not ruled out `[reasoned]`.
2. **"Exhaustive comparison on a finite input domain" needs a correction.** A finite domain alone is not enough; totality or a step bound is also needed (36.2). With them the problem is decidable, and what remains is cost (36.3). T1 exhausts sub-domains and samples the rest `[computed]`.
3. **EP's own checkers are in the decidable case.** `sq0_pp_check` is meant to return a verdict on bounded records, so Rice's theorem does not bind it. EP §4 states no step bound for it, though. Its return-code rule covers error returns, not non-termination, so totality is an obligation to discharge (36.2). Failing that, as a freestanding function with finite memory and bounded inputs it is finite-state, and equivalence is decidable in principle at a cost like 30.3(c)'s `[reasoned]`. The binding limit there is the size of the domain, and for formula-like representations coNP-hardness. The register should say so, so that D-6 is not cited where cost is the issue `[reasoned]`.
4. **"Using one artefact" is correct.** Its residual assumption is that execution semantics is the same, which is WP1-L33, "Identity is not behaviour".

### L36.5 Assumptions, and the ways around

| # | Assumption | Way around (drops this assumption) | What it costs |
|---|---|---|---|
| C1 | Checkers are unrestricted programs | Restricted classes: DFAs (product construction, test length `m + n − 2`); DPDAs `[unverified]`; loop-free programs of fixed input width (formulas) | Expressiveness. coNP-complete for formulas |
| C2 | Decided from the two programs alone | Equivalence certificates (translation validation, relational proofs) checked by a small checker | Sound but incomplete. Trust moves to the checker (L6) |
| C3 | Two different artefacts | One artefact (EP P-1) | WP1-L33: the same execution semantics must hold |
| C4 | Infinite input domain | A finite domain with totality: exhaustive comparison (T1) | `\|D\|` runs; 2^64 pairs is infeasible |
| C5 | Checkers that may not halt | A step budget as part of the checker's definition | Must be counted in steps, not wall-clock time (WP1-L34) |
| C6 | An exact answer | Differential testing, which refutes; sampling, which bounds the disagreement rate under the sampling distribution only | Never a confirmation |

### L36.6 Category

**Mathematical impossibility, an instance of D-6, merged as a note.** It is a nontrivial semantic property of arbitrary programs, which is exactly D-6's "a checker that decides any nontrivial behavior of every possible program" [source: doc, Limits register]. The proposed D-6 note text: *"Instances: checker equivalence (WP1-L36), Π2-complete, and Π1-complete for checkers that always halt, so testing refutes and never confirms; repair adequacy (WP1-L30). Escapes are decidable and priced: on a finite domain, totality plus |D| runs (coNP-complete for checkers written as formulas); for finite automata, the product construction with tests up to m + n − 2; for finite-state guests, at most N steps for N configurations."* L136 below is the same content in the register's schema, for use if the owner prefers instance entries.

### L36.7 Executable checks — [`l36_checker_equivalence.py`](2026-11-30-formal-wp1-proofs-L23-L30-L36/l36_checker_equivalence.py), output [`l36_checker_equivalence.out`](2026-11-30-formal-wp1-proofs-L23-L30-L36/l36_checker_equivalence.out)

- **A.** All 2,841,560 machines with 1 to 4 instructions. The clocked checker `D_M` first differs from reject-all at input length `t` exactly when `M` halts at step `t`. It never differs, up to length 12, when `M` is certified non-halting. By shortest distinguishing length, the inequivalent pairs number 69,560, 50,836, 24,728, 6,992, 804 and 132 for lengths 0 to 5. A suite of every input shorter than `k` misses 83,492, 32,656, 7,928, 936 and 132 pairs for `k = 1…5` `[computed]`.
- **B.** On the one-input domain, a comparison with a step budget of `b` is wrong exactly on the machines halting after `b` steps, with the same counts. A budget of 5 suffices for this enumeration only because its halting times stop at 5 `[computed]`.
- **C.** All 5,898 binary DFAs with up to 3 states, which recognize 2 + 24 + 1,028 distinct languages. Across 554,931 language pairs, the shortest distinguishing string is at most `m + n − 2`, and that bound is attained for every `(m, n)` with `m, n ≤ 3`. The product decision equals brute-force comparison on all 4,356 pairs of DFAs with up to 2 states `[computed]`.
- **D.** T1's domain arithmetic `[computed]`.

### L36.8 Proposed register entry

```json
{
  "id": "L136",
  "title": "Checker equivalence is undecidable; testing refutes it and never confirms it",
  "category": "mathematical-impossibility",
  "rules_out": "Deciding, for arbitrary checkers, whether two accept the same set, even with one of them fixed (e.g. the shipped verifier). In general the problem is Pi-2-complete. For checkers promised to halt on every input it is Pi-1-complete: searching inputs finds every disagreement (differential testing refutes), while no procedure confirms all equivalent pairs and no computable test budget, as a function of checker size, suffices. This holds even for checkers with an explicit clock (at most |x| simulated steps of a fixed machine)",
  "rests_on": "(1) Checkers are arbitrary programs of a Turing-complete language. (2) An infinite input domain, or, on a finite domain, checkers that may fail to halt: on a one-input domain, deciding equivalence with reject-all is the halting problem. (3) One procedure for all pairs, working from the programs alone. An instance of D-6 by a one-line reduction from Rice's theorem; to be merged into D-6 as a note",
  "stays_open": "Decidable cases, each with a cost. Total checkers on a finite domain D: |D| runs of each (EP T1 exhausts 2^16 replacement patterns, and 2^32 on the host build if run time allows; 4-byte fault and patch pairs number 2^64, so T1 samples them and shows equivalence only on what it enumerates). Checkers written as Boolean formulas over n bits: coNP-complete, so no method polynomial in formula size unless P = NP (D-13). Deterministic finite automata: the product construction; inequivalent DFAs with m and n states differ on a string of length at most m + n - 2, attained for m, n <= 3. One artefact (EP P-1): equal accept sets follow from identity under one execution semantics, which is WP1-L33's assumption. Equivalence certificates (translation validation, relational proofs) checked by a small checker: sound, incomplete, trust moves to that checker (L6). Sampling: a bound on the disagreement rate under the sampling distribution only. A step budget counted in steps, not wall-clock time (WP1-L34), makes a checker total",
  "evidence": [
    "Theorems 36.1-36.3 with complete proofs, `architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L23-L30-L36.md` section L36 `[reasoned]`",
    "Rice's theorem and its consequence 'whether it correctly computes a given function' (SEP, Recursive Functions, section 3.2, Theorem 3.4); TOT Pi-2-complete and the complement of K Pi-1-complete (same, section 3.6.1); Cook 1971 Theorem 1, every NP set P-reducible to DNF tautologies (read as page images, pp. 151-152) `[source]`; Rice 1953, Moore 1956 and Senizergues not opened `[unverified]`",
    "All 2,841,560 two-counter machines with 1-4 instructions: clocked checkers first disagree with reject-all at exactly the halting time; a suite of all inputs shorter than k misses 83,492, 32,656, 7,928, 936, 132 inequivalent pairs for k = 1..5; all 1,054 DFA languages with up to 3 states, 554,931 pairs, bound m + n - 2 holds and is attained `[computed: 2026-11-30-formal-wp1-proofs-L23-L30-L36/l36_checker_equivalence.py]`",
    "EP section 8 row 4, section 4 (sq0_pp_check, non-ACCEPT treated as REJECT), section 5 (T1's exhaustive and sampled domains) `[source]`"
  ],
  "status": "proposed",
  "origin": "architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L23-L30-L36.md, from wp1 WP1-L36 (EP section 8 row 4); to be merged into D-6"
}
```

---

## Cross-entry notes for the curator

- **L6 wording.** "An external or strictly smaller trusted base checking a larger system" is right only if "checking" means checking each output. A base contained in the system cannot prove the system consistent (Corollary 23.2.2). The amended L6 above says so. Audit B10's proposed text, "or be strictly smaller than it", needs the same qualification `[reasoned]`.
- **The self-certification family** in wp1 (L23, L24, L37). L23's authority form (L123) and L24 (the sibling's L124) are elementary and not instances of L6. L37 is an instance of L124, as the sibling found. Only L23's proof-based form is L6 `[reasoned]`.
- **D-6 instances.** L130 and L136 are instances, and so are WP1-L28 (via Theorem 30.2) and the sibling's L20 W2. WP1-L29 is a D-6 note as wp1 says. D-6's "bounded properties escape it" should be read with Theorem 30.3: a bounded check decides a bounded property and says nothing about the unbounded one `[reasoned]`.
- **Dependencies.** L123, L130 and L136 do not depend on L6 being filed. The amended L6 depends on nothing in wp1.
- **Not done here.** The primary papers of Gödel 1931, Löb 1955, Rice 1953 (AMS returned HTTP 403 for both the PDF and the abstract page), Moore 1956, Minsky and Sénizergues were not opened, and each is tagged `[unverified]` where it is used. No measurement was taken.

## Sources opened in this pass

| Source | Where (sha256 prefix of the retrieved file) | Used for |
|---|---|---|
| Stanford Encyclopedia of Philosophy, "Gödel's Incompleteness Theorems" | `plato.stanford.edu/entries/goedel-incompleteness/` (`1700465a3cd0f84c`), §1.2.1, §3.1–3.3, §4.3 | Gödel II, the derivability conditions, Feferman's variant, reflection and Löb |
| SEP, "Provability Logic" | `plato.stanford.edu/entries/logic-provability/` (`7fb4661215d94936`), §1, §3.1–3.2, §4.1–4.2 | Löb's theorem and proof; GL frames; Segerberg; Solovay |
| SEP, "Recursive Functions" | `plato.stanford.edu/entries/recursive-functions/` (`e2bd0e7712b3aa9c`), §3.2 (Theorems 3.3, 3.4), §3.6.1 | Halting problem; Rice's theorem; Π1- and Π2-completeness |
| Yudkowsky & Herreshoff, "Tiling Agents for Self-Modifying AI, and the Löbian Obstacle", early draft, 7 Oct 2013 | `intelligence.org/files/TilingAgentsDraft.pdf` (`08d768df43992754`), §2, §3, §4.1, §4.2, fn. 9, 10, 13 | Model P; finite descent; T–n; parametric polymorphism |
| Turing, "On Computable Numbers, with an Application to the Entscheidungsproblem", Proc. London Math. Soc. (2) 42, 1936 | scan at `cs.virginia.edu/~robins/Turing_Paper_1936.pdf` (`a126650c315e998b`), §8, pp. 246–248 (OCR text) | The printing problem (30.2(a)) |
| Cook, "The Complexity of Theorem-Proving Procedures", Proc. 3rd ACM STOC, 1971 | `cs.toronto.edu/~sacook/homepage/1971.pdf` (`aacaca0dd6db8b40`), pp. 151–152, a scan with no text layer, read as rendered page images | Theorem 1 (36.3(b)) |
| wp1's limits file; AF, RL, EP on `origin/ws/wp1` | as cited by section | The claims checked |
| Design doc export | Engineering philosophy (rules 2, 3, 11, 12; Limits register), Toward self-improving contracts, Who may change what, recursive-evolution questions | Categories; the governance questions |

## Verification

An adversarial verification pass by a separate `formal` subagent on 2026-11-30. The pass tried to break every proof, citation, category and check. Its own checks are in [`verify.py`](2026-11-30-formal-wp1-proofs-L23-L30-L36/verify.py), output [`verify.out`](2026-11-30-formal-wp1-proofs-L23-L30-L36/verify.out). It uses only the standard library, imports nothing from the author's scripts, runs as `python3 -I verify.py` and all checks pass in about 100 s. Its sha256 begins `57727c18464d15d9`. The author's three scripts were not modified.

### What was checked

- **Scripts re-run.** Their sha256 prefixes match the header. All three exit 0, and their outputs are byte-identical to the committed `*.out` files `[computed]`. The scripts were then read line by line. They check what the text says, with these qualifications. l23 A1/A2's "brute force" for 23.1(a) re-implements the closed form almost directly. l23 B2's label "the owner is the only root" counts source SCCs only (see change 2). l30 A1 is true by construction (change 9). l30 B1 runs the same classifier on `M` and on the relocated `G_M`, so it checks the compilation, not the "iff", which holds by construction. l30 D1's agreement is forced by pigeonhole. l36 A2 restates A1. The pumping certificate's soundness argument was re-derived and holds: an offset of the grown registers preserves every nonzero test, and no grown register is zero-tested `[reasoned]`. The odometer's `3m² + 2m − 1` is a fit to `m = 2…8`, not a proved formula (the trace for `m = 2` was re-done by hand: step 15).
- **Sources re-opened.** All six files fetched again. Their sha256 prefixes equal those in "Sources opened". Every quotation was found at the cited location `[source]`. This covers SEP Gödel §3.1 (Gödel II, Rosser), §3.2 (D1–D3, where SEP's D3 is modus ponens, so "as D3 is" is right), §3.3 (Feferman), §1.2.1 ("something like PRA, at a minimum") and §4.3 (Löb). It covers SEP Provability Logic §3.1 (frame correspondence), §3.2 (Segerberg: finite transitive irreflexive trees) and §4.2 (Solovay), and SEP Recursive Functions §3.2 (Theorem 3.4 and its "≠ ∅ or ≠ ℕ" wording) and §3.6.1 (K̄ Π⁰₁-complete, TOT Π⁰₂-complete). It covers Tiling Agents eqs. (2.3)–(2.5), fn. 9, fn. 10, the T+α passage in §3, fn. 13, §4.1 and §4.2. The draft does not discuss proof-length-bounded successors. It covers Turing 1936 p. 248 and Cook 1971 pp. 151–152, read as page images. Cook's "P-reducible" is polynomial-time *Turing* reducibility via query machines (p. 151). The many-one coNP-hardness used in 36.3(b) comes from the CNF construction in his proof, which the text cites.
- **wp1, AF, RL, EP, doc.** Every quotation was checked against `origin/ws/wp1` at `4380b28` and the doc export. All match, except as noted in changes 2 and 10. AF names no "loader"; the loader is this file's model of AF's "higher-authority path". The audit's B10 text "or be strictly smaller than it" is at `evidence/reports/2026-11-30-technical-audit.md` line 294 `[source]`.
- **JSON.** All four blocks validate against `../schema.json`, before and after the changes. The amended L6 keeps L6's `rules_out` as a prefix and its original evidence item `[computed]`.

### Changes made

1. **23.1 remark.** The existence clause of 23.1(c) is trivially true. With nothing frozen, the whole set `V` is always self-sustaining `[computed: verify.py V1, 80,893 unfrozen structures]`. A remark now says that the content of 23.1 is which set is the root.
2. **AF as an instance; L23.5 item 3; L123 evidence and `stays_open`.** "It ends at the owner" was wrong for the updatable-loader variant B2. There the loader installs its own updates, so by 23.1(d) it is a self-sustaining singleton, and its fault alone changes the monitor without the owner. The author's own B2 output lists `{loader}` among the monitor's minimal corrupting sets `[computed: l23_regress.out; verify.py V2]`. The regress now ends "at the owner and at whatever installs the loader".
3. **L123 `rules_out`.** "A structure … in which no set of components can change itself arbitrarily by failing together" rules out nothing, because `V` always can (change 1). It was restated as what the theorem forbids: discharging, from inside, the trust assumption on a root (a source component), with the whole structure as the trivial case.
4. **Theorem 23.2, hypothesis 2.** The proof uses that `Prov_{T₁}` is Σ⁰₁ (for "a true Σ⁰₁ sentence, and `T₀` proves it") and that formalized modus ponens holds for it. Neither was stated for `T₁`. Both are now stated.
5. **L23.6 row P6, and amended L6 `stays_open`.** A way around was missing. The approval criterion quantifies over `T₁`-proofs of *every* length. A successor that acts only on proofs of length at most `n` can be approved with `T₁ = T₀`, because `T₀` proves the bounded reflection statement by checking finitely many proofs `[reasoned]`. 23.2's statement is unaffected, since it is "by this criterion". Its cost and its behaviour along a chain are stated, with the chain question left open `[unverified]`.
6. **L23.8 and L123 counts.** "All 65,536 … on up to 4" became 66,066 on 1 to 4 (65,536 on exactly 4). "All 32,768 … on up to 3" became 32,916 on 1 to 3. "A single self-approving root" was made precise (some `A(i) = {i}`; 15⁴ − 14⁴ = 12,209). The 163 frames are those "with up to 3 worlds" `[computed: verify.py V4]`.
7. **Model A.** "A deterministic program with fixed input" contradicted 30.2(c), whose continuation must compute a partial function φ_e. The input before the trap is now fixed, and the continuation reads an input after it for the extensional form.
8. **Theorem 30.2(a), (b); its proof; L130 `rests_on`.** "For `S_safe(B)` with `B` nonempty, ADEQ is Π1-complete" is **false as stated**. With the nonempty, decidable `B` = "an INC executes", an INC-free two-counter run keeps both registers at 0. Adequacy is then decided exactly by an `L`-step walk, verified on all 2,841,560 machines with 1 to 4 instructions `[computed: verify.py V3]`. The same holds for `Q`. The hypothesis is now that guest code can produce a `B`-event (or reach `Q`) at will and can simulate any machine while avoiding it. "Every `G_M` has the same trap state" was also wrong for a stored-program guest, whose trap state includes the code. What is the same is the FC, which omits code. The reduction now says it is from blank-tape halting, which is m-equivalent to SEP's K.
9. **L30.4 item 2 and L30.7 A.** The verifier keeps the full fault-context block (RL §2.4), not only FC v0. 30.1 still applies to it, and the text now says why. L30.7 A now says that its single fault context holds by construction (`fault_context` returns a constant).
10. **36.3(a), L36.4 item 1, L136 `stays_open`.** "T1 exhausts 2^16 and 2^32" overstated EP. EP §5 runs the 2^32 sweep only "on the host build (S1, labelled) if the run time allows", and the sub-domain is the sampled fault bytes crossed with all patterns. "Only a test of the whole domain can" now reads "by testing alone", with non-test evidence (C2, C3) noted.
11. **L36.4 item 3.** EP §4 states no step bound for `sq0_pp_check`, so totality is an obligation. As a finite-memory function on bounded inputs it is finite-state, so it is decidable in principle either way.
12. **Theorem 36.2.** "Is the halting problem" became "is the complement of the halting problem".

### Reported, not changed

- **Category of L123.** It is a theorem that forbids, so "mathematical impossibility" follows the doc's definition. But under assumption R2 (any set may fail jointly) it is close to definitional: every guarantee rests on some set not failing. Its informative content is *where* the root is, and that self-enforcement voids required approvals (23.1(d)). The owner may prefer it filed as a note on L6's family rather than as a stand-alone limit `[reasoned]`.
- **Theorem 30.1's category and a missing cross-reference.** 30.1's only assumption (A7) is a revisable design choice in RL. It answers in the negative, for exact decisions, part of WP1-L32 (open question: whether one ISA-neutral context "can be … sufficient for good repair decisions"), which this file does not cite. Filing 30.1 as evidence on WP1-L32 may fit the doc's categories better than a separate impossibility `[reasoned]`.
- **Model R covers conjunctive approval only.** Row R2's k-of-n way around is not modelled. 23.1(b)–(c) carry over to any monotone approval rule under which all approvers being faulty suffices `[reasoned; not checked]`.
- **"A finite certificate of Gödel II for PA".** It is correct via Solovay's theorem, which is deeper than Gödel II and assumes PA's soundness. The countermodel certifies GL ⊬ ¬□⊥, not Gödel II independently `[reasoned]`.
- **Not opened in this pass either.** Gödel 1931, Löb 1955, Rice 1953, Moore 1956, Minsky, Sénizergues and Pudlák 1986 `[unverified]`.
