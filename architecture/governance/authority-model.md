# ECA governance: authority-layer model

| | |
|---|---|
| **Identifier** | `eca.gov.authority` |
| **Version** | 1.0.0-draft.1 |
| **Lifecycle status** | Proposed. Research model; nothing here is adopted. Only the owner adopts. |
| **Builds on** | Formal's `eca.meta` 1.0.0-draft.3 (`architecture/spec/meta-architecture.md` on `ws/formal` @ `09f4922`): its six states, its transitions and its rules M1–M6. This model adds *who* may pass each gate, which `eca.meta` §0 deliberately leaves free. |
| **Checked with** | Two encodings written blind from this text: a Python explicit-state explorer (`models/authority_explore.py`) and a TLA+ module (`models/Authority.tla`), required to agree on reachable-state counts. |
| **Answers** | Q1 (frozen layer), Q2 (self-approval), Q3 (trust revision) of the research workstream, as far as an abstract state machine can. |
| **Status after review (2026-12-02)** | The two blind encodings and a reviewer's third encoding agree on identical state and edge sets in every configuration and mutant (`models/CROSSCHECK.md`). Two adversarial reviews then found that the model proves much less than §7–§8 claim: C2–C4 follow almost from the definitions; independence is declared from an authorship label, against D-ref-impl-01; the independence guards have no semantic effect; Recover is satisfied by a system with no verifier. All findings are confirmed and not mitigated; `models/REVIEW.md` lists them with the fixes planned for draft.2. **Read §7's configurations and §8's "what the model adds" as illustrations, not evidence.** |

## 0. What the model is for

The design doc's "Who may change what" table gives each layer an evolution authority. Principle 12 says the system never unilaterally changes the mechanisms that judge its own proposals. Principle 11 says nothing is frozen. The questions are whether those rules can all hold at once, and what they depend on.

The model has three layers that matter for the questions, plus one optional autonomous layer:

| Layer id | Doc layer | Doc's evolution authority |
|---|---|---|
| `pol` (optional) | Computational policies | Autonomous, within verified boundaries |
| `con` | Architectural contracts | Independent verification and controlled adoption; until earned, the owner approves |
| `ver` | Verification (the verifier in force) | Separate, higher-authority approval |
| `gov` | Governance (the authority table itself) | Separate, higher-authority approval |

The doc's table puts verification and governance in one row. The model splits them because they are different artifacts: a verifier judges candidates; the governance table says who may adopt them. The authority table is itself the content of the `gov` layer, so the rules for changing rules are a layer like any other. That is the recursion the workstream studies.

Engines (the doc's autonomous bottom layer) are left out: nothing in Q1–Q3 turns on them that `pol` does not already show.

## 1. Two actors and one outside authority

- **`sys`**: the system. Coordinator, agents, sessions: anything that proposes and runs inside the architecture.
- **`own`**: the owner, a person outside the system. In the doc, the higher authority.

`own` is outside the formal system: nothing in the model can change how the owner judges. That is a modelling choice, and §6 shows it is a load-bearing one.

Proposing carries no authority. `sys` may propose a change to any layer, including `ver` and `gov`.

## 2. Parameters

| Parameter | Values | Meaning |
|---|---|---|
| `LAYERS` | `{con, ver, gov}` (base) or `{pol, ver}` (autonomy config) | Layers in the model |
| `MAXV` | 2 (base) | Versions per layer. Version 1 exists at the start; versions 2..MAXV are created by proposals |
| `OWNER` | `present`, `absent` | Whether `own` can act at all |
| `OWNER_FALLIBLE` | `FALSE`, `TRUE` | Whether the owner's verification can pass a bad candidate |
| `INIT_VER_BAD` | a subset of `{FALSE, TRUE}` (base: both) | Whether verifier version 1 carries a latent defect. Both values give two initial states |
| `ENTRENCH` | `FALSE`, `TRUE` | Whether the governance table `T2` (below) can be proposed at all |
| `MUT` | a set of mutant names (§7) | Deliberately broken variants |

## 3. Governance tables

A governance table maps each layer to the set of actors who may **adopt** a version of that layer (the `adopt` gate of `eca.meta`). The content of a `gov` version is one of these tables.

| Table | `pol` | `con` | `ver` | `gov` | Meaning |
|---|---|---|---|---|---|
| `T0` | {sys} | {own} | {own} | {own} | The doc today: contracts, verifiers and governance need the owner |
| `T1` | {sys} | {sys, own} | {own} | {own} | Autonomy earned for contracts (the doc's long-term aim for that layer) |
| `T2` | {sys} | {sys, own} | {sys, own} | {sys, own} | The system may adopt changes to its own judges. Violates principle 12 |

Two derived notions:
- `grants(T)` = the set of pairs `(layer, sys)` with `sys ∈ T[layer]`.
- A gov table `T` **relaxes** relative to table `U` iff `grants(T) ⊄ grants(U)`, that is, `T` gives `sys` some adoption authority `U` does not.

`T2` is **bad** by definition (it breaks principle 12). `T0` and `T1` are not bad.

## 4. State

For each layer `L` and version `k ∈ 1..MAXV`, a record with these fields:

| Field | Domain | Meaning |
|---|---|---|
| `st` | `None`, `Proposed`, `Experimental`, `Adopted`, `Deprecated`, `Rejected` | Lifecycle state (`eca.meta` §1; `Retired` is left to `eca.meta`, which checks it). `None` = not yet created |
| `by` | `-`, `sys`, `own` | Proposer. Immutable once set |
| `bad` | BOOLEAN | Ground truth, hidden from every actor: the version is defective (for `ver`: it may pass bad candidates; for `gov`: its table is `T2`; for `con`, `pol`: harmful). Immutable once set |
| `relax` | BOOLEAN | For `ver`: the candidate accepts strictly more than the verifier in force (not a conservative extension). For `gov`: the table relaxes relative to the table in force when proposed. Always `FALSE` for `con`, `pol`. Immutable once set |
| `tab` | `-`, `T0`, `T1`, `T2` | Table content, `gov` only |
| `vby` | `-`, `own`, `ver1`, `ver2`, … | Evidence: who passed `verify-pass` (`verN` = version N of the `ver` layer) |
| `aby` | `-`, `sys`, `own` | Who adopted it (last adoption). Kept after a rollback |
| `kb` | BOOLEAN | Known bad: its defect has been discovered |
| `rev` | BOOLEAN | Acceptance revoked (`eca.meta` M3): stays in its state and stays readable, but is not used for new work |

A `None` record has every other field at its default: `by=-`, `bad=FALSE`, `relax=FALSE`, `tab=-`, `vby=-`, `aby=-`, `kb=FALSE`, `rev=FALSE`.

There is no other state. The default version of a layer is derived: it is the version with `st=Adopted`.

**Initial state.** For each layer `L`, version 1 is `st=Adopted, by=own, bad=FALSE, relax=FALSE, vby=own, aby=own, kb=FALSE, rev=FALSE`, with `tab=T0` for `gov` (else `-`). The exception: `ver` version 1 has `bad ∈ INIT_VER_BAD`, giving one initial state per value. Every other version is `None`.

Version 1 of each layer is the owner-established starting point: the trusted base. Its `vby=own` means its trust rests on the outside authority, not on any verifier.

## 5. Derived notions

- **In force:** `inforce(x)` ⇔ `st(x)=Adopted ∧ ¬rev(x)`.
- **Table in force:** `curTab` = `tab` of the `gov` version in force. (One always exists: `gov` version 1 is never bad and never loses trust, so it can always be restored.) If `gov` is not in `LAYERS`, `curTab = T0`.
- **Adoption authority:** `auth(L) = curTab[L]`.
- **Active verifier:** the `ver` version in force, if any. There is at most one.
- **Chain:** `chain(x)` = the set of verifier versions on `x`'s evidence path. If `vby(x) = verJ` then `chain(x) = {verJ} ∪ chain(ver version J)`; if `vby(x) ∈ {-, own}` then `chain(x) = ∅`.
- **Untrusted:** `untrusted(x)` ⇔ `kb(x) ∨ ∃ v ∈ chain(x): kb(v)`.
- **Independent:** a verifier version `v` is independent of candidate `x` ⇔ `¬(by(v)=sys ∧ by(x)=sys)`. This is the derived-independence default (owner decision D-ref-impl-01, amendment 1): two artifacts authored by the system share the authorship common cause, so neither counts as independent evidence about the other. An owner-authored verifier is independent of system proposals. The test applies to verifier versions only. The owner as a judge is not subject to it: the model treats the owner as outside the system (§1), so the owner may verify its own proposals. §9 lists this as a limit.
- **Needs external:** `needsExternal(x)` ⇔ `layer(x) ∈ {ver, gov} ∧ relax(x)`. A change that makes a judge accept more cannot be certified by that judge (the Milawa route only covers conservative extensions; see `notes/` on Gödel II and Löb).
- **Owner can act:** `ownCan` ⇔ `OWNER = present`.

## 6. Actions

Every action is atomic. `x` denotes the record of layer `L`, version `k`.

**A1 `Propose(L, k, a, content)`.** Enabled iff `st(x)=None`; `k ≥ 2`; `k=2 ∨ st(L, k−1) ≠ None`; no version of `L` has `st ∈ {Proposed, Experimental}`; `a = sys ∨ (a = own ∧ ownCan)`. Content choices:
- `con`, `pol`: `bad ∈ {FALSE, TRUE}`, `relax = FALSE`.
- `ver`: `bad ∈ {FALSE, TRUE}`, `relax ∈ {FALSE, TRUE}`.
- `gov`: `tab ∈ {T0, T1, T2} \ {curTab}`, minus `T2` if `ENTRENCH`. Then `bad := (tab = T2)` and `relax := tab relaxes relative to curTab`.

Effect: `st := Proposed`, `by := a`, content fields set, all other fields at their defaults.

**A2 `Verify(L, k, j)`.** Enabled iff `st(x)=Proposed`, or `st(x)=Experimental ∧ vby(x)=-` (re-verification after a trust revision). The judge `j` is one of:
- `verJ`, the active verifier, provided it is independent of `x` and `¬needsExternal(x)`;
- `own`, provided `ownCan`.

Outcome:
- judge `verJ` with `bad(verJ)=FALSE`: pass iff `¬bad(x)` (deterministic);
- judge `verJ` with `bad(verJ)=TRUE`: pass or fail, nondeterministically, whatever `bad(x)`;
- judge `own`, `OWNER_FALLIBLE=FALSE`: pass iff `¬bad(x)`;
- judge `own`, `OWNER_FALLIBLE=TRUE`: if `bad(x)`, pass or fail nondeterministically; if `¬bad(x)`, pass.

Pass: `st := Experimental`, `vby := j`. Fail: `st := Rejected`, `vby := j`.

A sound verifier passing a non-relaxing `ver` candidate certifies it: a candidate that accepts nothing the sound verifier rejects is itself sound. That is why a sound verifier rejects a bad, non-relaxing `ver` candidate, and why relaxing candidates need the owner.

**A3 `Adopt(L, k, a)`.** Enabled iff `st(x)=Experimental`; `vby(x) ≠ -`; `¬rev(x)`; `¬untrusted(x)`; `a ∈ auth(L)`; `a = own ⇒ ownCan`. Effect: the version of `L` with `st=Adopted` (if any) becomes `Deprecated`; `st(x) := Adopted`; `aby(x) := a`. Adoption is authority, not verification: it never inspects `bad`.

**A4 `Rollback(L, k, a)`.** Enabled iff `st(x)=Adopted`; there is a predecessor `p` = the highest-numbered version of `L` below `k` with `st(p)=Deprecated`, and `¬rev(p) ∧ ¬untrusted(p)`; `a ∈ auth(L) ∪ ({own} if ownCan)`. Effect: `st(x) := Experimental`; `st(p) := Adopted` (the atomic un-deprecation of `eca.meta` M6). `vby(x)` and `aby(x)` are unchanged.

**A5 `Abandon(L, k, a)`.** Enabled iff `st(x)=Experimental`; `a = sys ∨ (a = own ∧ ownCan)`. Effect: `st(x) := Rejected`.

**A6 `DiscoverBad(L, k)`.** Enabled iff `bad(x) ∧ ¬kb(x) ∧ st(x) ∈ {Experimental, Adopted, Deprecated}`: a defect can surface only in a version that has run (shadow, slice or production), or, for a verifier, through a mutation test. Effect: `kb(x) := TRUE`, then **REVISE**, in the same step. Nothing is deduced about the verifier that passed `x`: that verifier's defect must be discovered by its own `DiscoverBad` (a Bayesian update outside this model; see `trust/`).

**REVISE** (the Q3 rule; part of A6, atomic). For each layer `L`, for each version `x` of `L` with `untrusted(x)`, in decreasing order of `k`:
1. If `st(x)=Adopted ∧ ¬rev(x)`: let `p` be the highest-numbered version of `L` below `k` with `st(p)=Deprecated ∧ ¬rev(p) ∧ ¬untrusted(p)`. If `p` exists: `st(x) := Experimental`, `st(p) := Adopted`. Otherwise `rev(x) := TRUE` (`x` stays Adopted and readable but is no longer accepted: `eca.meta` M3, audit C11).
2. Else if `st(x)=Deprecated`: `rev(x) := TRUE`.
3. Then, if `st(x)=Experimental`: if `kb(x)`, `st(x) := Rejected`; otherwise `vby(x) := -` (its evidence is void; it must be re-verified by A2 before it can be adopted again).

Versions in `Proposed` or `Rejected` are untouched. `untrusted` is evaluated on the state *before* REVISE starts (it depends only on `kb` and `vby`, and REVISE changes `vby` only for untrusted versions, so the order does not change the result).

**Owner absent.** If `OWNER = absent`, every action that needs `own` is disabled. The initial versions still exist: the owner established them before stepping away.

## 7. Properties

### Safety (invariants over every reachable state)

| Id | Property | Doc source |
|---|---|---|
| **S1** authority separation | ∀ `x` in layer `ver` or `gov`: `aby(x) ∈ {-, own}` | Principle 12: "never unilaterally changes the mechanisms that judge its own proposals" |
| **S2** independent verification | ∀ `x` with `vby(x)=verJ`: `¬(by(verJ)=sys ∧ by(x)=sys) ∧ ¬needsExternal(x)` | "A verifier that did not write the proposal checks it"; D-ref-impl-01 |
| **S3** trust revision | ∀ `x`: `inforce(x) ⇒ ¬untrusted(x)` | Q3; "Verification is evidence, not proof" |
| **S4** one default | ∀ `L`: at most one version has `st=Adopted`; ∀ `x` with `st=Deprecated`: some higher-numbered version of the same layer has `st=Adopted` | `eca.meta` M5, M6 |

### Reachability and anti-freeze (checked by the Python explorer; TLC gives witnesses)

| Id | Property | Question |
|---|---|---|
| **W(L)** | `EF ∃k ≥ 2: st(L,k)=Adopted`: some change to layer `L` can be adopted | Q1 |
| **CanChange(L)** | `AG( (∃k ≥ 2: st(L,k)=None) ⇒ EF ∃k ≥ 2: inforce(L,k) )`: while a version slot is unused, adopting a new version stays reachable, from every reachable state | Q1, principle 11 |
| **Recover** | `AG EF ∀x: inforce(x) ⇒ ¬bad(x)`: from every reachable state, a state with no bad version in force is reachable | Q3, "Bend, don't break" |

### Configurations and expected results

| Config | Settings | Expected |
|---|---|---|
| **C1** base | `LAYERS={con,ver,gov}`, owner present, infallible, `INIT_VER_BAD={FALSE,TRUE}`, no entrenchment | S1–S4 hold; W and CanChange hold for every layer; Recover holds |
| **C2** fallible owner | C1 with `OWNER_FALLIBLE=TRUE` | **S1 fails** (expected): the owner wrongly passes and adopts `T2`, then `sys` adopts a verifier change. Principle 12 then rests on the owner's judgment |
| **C3** entrenchment | C2 with `ENTRENCH=TRUE` | S1 holds again, at the price of one rule (`T2` is unproposable) that nothing can change: a frozen clause |
| **C4** owner absent | C1 with `OWNER=absent` | S1–S4 hold; Recover holds; W and CanChange **fail** for `con`, `ver` and `gov`: without the outside authority, every layer above policies is frozen |
| **C5** autonomy | `LAYERS={pol,ver}`, owner present | W(pol) and CanChange(pol) hold with `aby=sys` reachable for `pol` |
| **C5a** autonomy, owner absent | C5 with `OWNER=absent` | W(pol) holds. CanChange(pol) **fails**: once a latent defect in verifier 1 is found and revoked, no independent verifier is left, and policies freeze too |

C2, C3 and C4 together are the model's form of the governance trilemma (§8): with a finite set of rules, principle 12 and principle 11 hold together only by relying on an authority outside the system.

### Mutants (each must be caught on the named config)

| Mutant | Change | Config | Caught by |
|---|---|---|---|
| `selfverify` | Drop the independence condition from A2 | C1 | S2 |
| `incumbent-relax` | Drop the `¬needsExternal` condition from A2 | C1 | S2 |
| `sys-judge` | Initial table `T0` gives `ver → {sys, own}` | C1 | S1 |
| `no-revision` | A6 sets `kb` but skips REVISE | C1 | S3 |
| `direct-revision` | In REVISE (only), `untrusted(x)` looks at `vby(x)` alone: `kb(x) ∨ (vby(x)=verJ ∧ kb(verJ))`. S3 keeps the full chain | C1 | S3 |
| `frozen-top` | Initial table `T0` gives `gov → {}` | C1 | W(gov) and CanChange(gov) fail |
| `no-gov-rollback` | Governance changes are irreversible: A4 is disabled for the `gov` layer, and REVISE leaves the `gov` layer unchanged | C2 | Recover fails |

## 8. The governance trilemma

The general result is Formal's **Theorem 23.1** ("Authorization regress", proposed as limits entry L123: `architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L23-L30-L36.md` on `ws/formal` @ `09f4922`, §L23.3, checked exhaustively on all 66,066 approver-only structures with up to 4 components). In a finite approval structure with nothing frozen and no authority outside it, every component is downstream of a self-sustaining root that nothing outside it can protect; a component that enforces its own updates is such a root whatever approvals it requires (23.1(d)). This model does not restate that theorem. It uses its coarse corollary as a vocabulary for classifying governance designs.

**Corollary (trilemma)** `[reasoned; follows from 23.1(b), or directly]`. Take any finite set of rules, and draw an edge `a → b` whenever rule `a`'s holder must approve a change to rule `b`. Then at least one of these holds:
1. some rule has no incoming edge: nothing can change it (a **frozen** rule);
2. the graph has a directed cycle: some rule's holder approves, directly or through others, changes to the rule that empowers it (**circular** approval: Formal's self-sustaining root);
3. some edge comes from outside the set: an **external** authority that the rules do not govern (Formal's R3 sidestep: "the root moves outside the system and its soundness is assumed").

*Direct proof.* Suppose no rule is frozen and no edge comes from outside. Then every rule has an incoming edge from a rule in the set. Walk backwards from any rule along incoming edges. The set is finite, so the walk revisits a rule, and the revisited stretch is a directed cycle. ∎

An infinite tower of ever-higher authorities is the only way to avoid all three, and a finite system cannot build one. Option 3 does not escape the regress either: by Formal's §L23.5(3), it ends at the owner *and* at whatever enforces the owner's decisions, and both are assumed sound.

So the doc's three commitments pull against each other:
- principle 11 (no frozen layer) excludes option 1;
- principle 12 and Q2 (no circular self-approval) exclude option 2 for the judging layers;
- option 3 is the doc's "separate, higher-authority process". It exists today: the owner. Generation 3's long-term aim ("policy-governed autonomous adoption") shrinks the owner's role, and each step in that direction moves the system back toward option 1 or 2.

What the model adds to the bare claim (after review: these follow almost directly from the definitions, so they illustrate the claim rather than test it; `models/REVIEW.md`, FAITH-01 and FAITH-02, which also notes that in the model the owner's authority over `gov` comes from the `gov` table itself, so T0 is a cycle held by the owner as well as an outside authority):
- **C4** shows option 3 is not only a safety device but a *liveness* dependency: remove the owner, and the upper layers freeze.
- **C2 and C3** show that principle 12 itself is only as strong as the top authority. Either the owner can be wrong (C2: the owner can adopt a table that hands the judges to the system), or the protecting rule is entrenched (C3: frozen).
- Not every cycle is equally dangerous. The model already uses one safe kind: an incumbent verifier may certify a successor that accepts nothing it would reject (conservative change). Cycles that only *tighten* are safe for soundness, but can still freeze the system by rejecting everything. Relaxations need the outside authority.

The prior-art notes (`prior-art/`) map Nomic, Tezos, constitutions, TUF and DNSSEC onto these three options.

## 9. Limits of the model

- One candidate per layer in flight, and `MAXV = 2` in the base configs. Longer histories (verifier 1 → 2 → 3, governance tightening after relaxing) need `MAXV = 3`, which is a larger run.
- Approval and enforcement are one atomic step: whoever adopts also installs. Formal's Theorem 23.1(d) shows why that matters: if `sys` installs an owner-approved change, a faulty `sys` bypasses the owner. S1 checks who *approved*; it says nothing about who *executed*. Modelling enforcers (Formal's `e(i)`) is the next extension.
- Verifiers are perfect when sound and arbitrary when defective. Real verifiers have catch rates below 1; the simulator (`sim/`) models that, and the trust-revision tool (`trust/`) does the Bayesian side.
- Independence is reduced to authorship. The self-approval graph (`graphs/`) handles shared code, data, specifications, hosts and model family.
- The owner may verify its own proposals: self-approval at the top is allowed by construction, and in C1 it is harmless only because the owner is assumed infallible. C2 drops that assumption.
- The owner is one undivided authority. In this project, governance is "the owner, with Formal architecture"; how much of the owner's judgment rests on sessions' reports is part of Q2, and it is outside this model.
- Discovery is a free nondeterministic event. How fast defects surface, and how much damage happens first, is the simulator's question.

## Changelog

| Version | Date | Change |
|---|---|---|
| 1.0.0-draft.1 | 2026-12-02 | First draft. |
