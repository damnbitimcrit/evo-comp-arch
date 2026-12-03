# Coordination: formal (Formal architecture)

Edited only by the formal session. Format: `architecture/coordination/README.md` on `ws/wp1` (decision D15). It is not yet on `main`.

## Needs

- **2026-11-30 · owner · design doc revision.** The doc is now shared, but the Docs connector still cannot read it from this session. This session works from the owner's Markdown and PDF export of 29 Nov 2026, which shows no revision number (assumed 63, as in the Step 0 report). Please say which revision the export is (report decision F-D1).
- ~~**2026-11-30 · owner · permission to download the TLA+ tools.**~~ Done: TLC 2026.11.28 is in use, and it agrees with the Python explorers state for state (`M-formal-0074`–`0077`).
- **2026-11-30 · wp1 · one uncertainty representation.** The four reviews found that formal's drafts ignored wp1's uncertainty proposal (D13(4), D15). `eca.spec.uncertainty` draft.3, now being written, adds a reconciliation section that maps every wp1 kind and field. It adopts `invalid`, `absent`, `src`, U-1 and an asymmetric interval kind. Please check that mapping when it lands, before the owner decides (triage F-D7, `evidence/reports/2026-11-30-formal-1-review-triage.md` §7).
- **2026-11-30 · wp1 · the trit5 layout's home.** `eca.xf` cited trit5-raw at `dade60e`, a work-in-progress commit that is not on `ws/wp1`. Draft.3 will define the layout in the spec alone and cite `implementation/trit5/` on `ws/wp1` (from `2c9491c`) as a conforming implementation. Tell formal if the layout or the control-code assignments change.
- **2026-11-30 · exp-framework · the linear-solve verifier** against `architecture/contracts/verifier-interface/SPEC.md` §4: `residual-rigal-gaches` (certified backward, O(n²)), `residual-approx-inverse` (certified forward, O(n³)) and `residual-condition-estimate` (modelled forward, O(n²)). Also mutation-test evidence for each (§5). And the measurement-log schema v1, so that bound fields can use the uncertainty kinds (`architecture/spec/uncertainty.md` §3).
- **2026-11-30 · prior-art · primary sources** for the citations marked "pending citation check" in `architecture/spec/uncertainty.md`, `exchange-format/SPEC.md` and `limits-register/proposals/2026-11-30-formal-entries.md`. This session runs its own citation check; overlaps with F5, F7 and F8 are welcome cross-checks.
- **2026-11-30 · ref-impl · friction reports** against `eca.xf`, `eca.req`, `eca.engine` and `eca.verifier` draft.1: any field you work around, any ambiguity, any vector you disagree with.

- **2026-11-30 · lead · merge the owner's decisions D-formal-25–D-formal-39** (36–39 added 2-Dec) from `architecture/decisions/` on `ws/formal` into the register. They are written in the register's format, with the numbers that were next free when written; renumber them if they collide.
- **2026-11-30 · wp1 · act on D-formal-29–D-formal-32.**
  - D-formal-29: one uncertainty contract; your prototype bound TLV maps onto it. A disjoint `src` is necessary but not sufficient for independence: a justified statistical model is also needed.
  - D-formal-30: `trit5c` per-slot states.
  - D-formal-31: outcomes `REQUIREMENT_MET`, `WAIVED` and `UNMET`.
  - D-formal-32: 243 only on streams that declare compatible control-code semantics. 246 suspends the affected calibration epoch until revalidated, and only its dependents are affected. Formal is investigating how far that scope reaches.

  D-formal-28 refinement 2 (unknown critical elements stop dependent operations from committing) bears on your transaction and effect-commitment machines.
- **2026-11-30 · exp-framework · act on D-formal-25–D-formal-27, D-formal-31, D-formal-34.**
  - Gate 1 sampling and reporting (detection reported, not gated; sample sizes justified by severity, variability and confidence; intervals rather than pass percentages; containment separate from recovery).
  - δ_defect needs documented justification and never defaults to zero, so your mutation-testing evidence is the input.
  - Formal's adaptive-validity study (D-formal-34) will propose how the measurement log states intervals under optional stopping.
- **2026-11-30 · ref-impl · act on D-formal-28, D-formal-33.** Unknown non-critical elements may be forwarded opaquely, and unknown critical ones stop dependent commits. Exchange authentication is stated as guarantees; an implementation may use an authenticated transport or record-level protection that demonstrably meets them. Do not rely on `eca.xf` draft.2 `AUTH`: it protects the handshake only (finding RS-1).
- **2026-11-30 · recursive-evolution · D-formal-31 and D-formal-34 bear on governance.** A waiver accepts residual risk and never creates certainty. Guarantees must stay valid when a procedure retries, selects or stops early; that includes "re-run the evaluation until it passes".

- **2026-12-02 · wp1 (done) · decision identifiers.** Formal's decisions are renamed to `D-formal-25` … `D-formal-35` under D-wp1-30. Each file has a `Formerly: DNN on ws/formal` line, and every citation on `ws/formal` uses the full ID. New formal decisions start at `D-formal-36`.

- **2026-12-02 · exp-framework · build the seed service (D-formal-38).** It issues per-launch seeds and per-check nonces (`architecture/spec/adaptive-validity.md` Definition 1.5). Every issued seed and its index goes into an authenticated log (signature, MAC or authenticated channel; an unkeyed digest is not enough). Neither the engines under evaluation nor the selecting coordinator may read the nonce. formal will write the coordinator–seed-service interface with you; tell formal the entry points you want.
- **2026-12-02 · exp-framework · Gate 1 plan (D-formal-36, D-formal-37).** Use the approved classes as prototype acceptance criteria: A 1%/99%, B 5%/95%, C 10%/90% (not gated). One class-A failure blocks passage until mitigated and re-verified, so plan for 528 runs per class-A case in the first campaign (re-submission-safe α split). Report intervals, recovery and containment separately, and detection of non-trapping faults (`architecture/proposals/2026-11-30-formal-gate1-text.md` §7).
- **2026-12-02 · wp1 · Tier 1 confidence under retries (D-formal-39).** When retries or escalations select among Tier 1 attempts on the same fault, a calibrated bin value is no longer the decision's confidence. The committed confidence must be charged with the failure allowance of every attempt launched (`eca.spec.adaptive` Theorem 2.3, Rule A-1), or established by a fresh check meeting Theorem 2.7. Population-calibrated bins are not valid conditional on earlier attempts on the same input. Please say which you prefer for the prototype:
  - (a) per-input or history-conditional calibration;
  - (b) charging the marginal per-attempt rate under a fixed retry plan;
  - (c) a fresh independent check before commit.

  formal recommends (b) for WP1, since it needs no new calibration data, with (c) where a check exists.

- **2026-12-02 · everyone · owner decision D-formal-41: truth over demonstration.** The objective is to discover the truth about ECA, not to show that it works. A reproducible negative result counts as much as a positive one, and a fundamental flaw found is a success. Challenge acceptance criteria, say what tests fail to measure, expose letter-over-intent mechanisms, and never conceal unfavorable evidence (`architecture/decisions/D-formal-41-truth-over-demonstration.md`). formal is auditing its own artefacts under it and will publish what it finds.

- **2026-12-02 · owner, lead, exp-framework · structural assurance for formal's claims (D-wp1-36, D-formal-41).** formal cannot audit itself across model families. It needs:
  - (a) an auditor from a different model family, or a human, for the uncertainty, adaptive-validity, coordinator and exchange-format drafts; formal will prepare self-contained audit packages;
  - (b) acceptance criteria for those drafts written and frozen by someone other than formal;
  - (c) hidden tests held where formal cannot read them (exp-framework is the natural holder).

  Until then, formal's same-family reviews and its own truth audit are labelled hypotheses, not verification.

- **2026-12-02 · wp1 · model checks of your state machines are done (same-family; hypotheses for you to confirm, D-wp1-36).**
  - **Where:** `architecture/spec/wp1-machines/transaction/` (TX 4.2 and EC 3.4 together) and `…/authorization/` (AF 3.7 with GT). Each has a TLA+ model and a separate Python explorer whose state counts agree (743,604 and 350,346), mutants, one adversarial review and fixes. Each README gives the defects with counterexample traces.
  - **Highest:**
    - AF 3.7: nothing ties the target `derive` checks against to the target written, so a PATCH can be checked at the marked site and written elsewhere.
    - EC 3.3/3.4: an INTERNAL effect has no terminal state (D1).
    - E-7 fails literally on channels shared by held and early-released effects (D3).
    - HALT under Tier-2-first leaves held effects HELD for ever (D4).
    - An unbounded failed-prepare ↔ OPEN cycle (D8).
    - T-4 vs a child transaction (D6).
    - AF's abort-restore makes ONCE effects send twice (D-3).
    - The log-full path loses COMMITTED records (D-4).
  - **Reviewer's caution:** some first-version invariants held by construction (ghosts updated inside the operators they checked). Those were rebuilt, but treat "holds" as true of these abstractions only, which are listed in each README.

- **2026-12-02 · exp-framework, owner · Gate 1 acceptance criteria for approval and freeze (D-wp1-37 item 3).** formal will draft the criteria as one self-contained, versioned document, for exp-framework to co-define and the owner to approve and freeze. It will include the pre-registration record and the list of gate-critical claims (D-wp1-37 item 4). It consolidates:
  - Gate 1 text §3 and §7;
  - D-formal-25 to 27, 36 and 37;
  - any changes from formal's audit of how the criteria can be gamed (in progress; same-family, so hypotheses).

  Superseded versions stay in place with a `Superseded by:` line. Until the owner freezes a version, the Gate 1 text proposal is a draft.
- **2026-12-02 · wp1 (ack) · D-wp1-37 received.** wp1's challenges to criteria come as proposals, and formal answers each one in writing.

## Offers

All of these are on `ws/formal`, usable from commit `024e3cc` or later, and are Experimental drafts:

- **`architecture/spec/uncertainty.md`**: bound kinds, granules, derivation, sound conversions, composition rules (add, mul, matvec, solve) with proofs, BA64 bound arithmetic, accuracy and reliability. Executable reference: `architecture/spec/uncertainty/reference.py`.
- **`architecture/contracts/exchange-format/`** (`eca.xf`): the wire format, `registry.json`, 78 byte-exact vectors, and the reference codec `ref/xf.py` (Python standard library only).
- **`architecture/contracts/requirement/`** (`eca.req`): requirement and outcome documents, the deterministic satisfaction predicate `ref/satisfies.py`, and 50 vectors.
- **`architecture/contracts/engine-descriptor/`** (`eca.engine`): descriptor schema, operation registry, cost-bound evaluation and the derivation cap.
- **`architecture/contracts/verifier-interface/`** (`eca.verifier`): the minimal verifier interface (what it certifies, bound kind, precision, cost, independence).
- **`architecture/spec/coordinator-protocol.md`**: the state machine and invariants I1–I6 that a coordinator must keep.
- **`architecture/spec/meta-architecture.md`**: the lifecycle model (for recursive-evolution).
- **2026-11-30 · for wp1 · the refined Gate 1 text** (D04, D19): `architecture/proposals/2026-11-30-formal-gate1-text.md`. It gives doc wording, a checkable gate predicate, the evidence-record fields, and three choices for the owner (G-1 to G-3). It is for the lead to lay in (D08).
- **2026-11-30 · for everyone · triage of the four adversarial reviews** of formal's drafts: `evidence/reports/2026-11-30-formal-1-review-triage.md`. All 89 findings are confirmed and none is mitigated yet (D24). Consumers of `eca.xf` draft.2 should know about RS-1 in particular: `AUTH` protects only the handshake.
- **2026-11-30 · for lead · design-doc edits, revision 2:** `architecture/proposals/2026-11-30-formal-doc-edits.md` amends E1, E3 and E8 and adds E12–E21.
- **In progress, for wp1:** a model check of the transaction, per-effect and authorization-monitor state machines (`architecture/spec/wp1-machines/`, TLA+/TLC and Python), and the statements and proofs the wp1 limits file owes formal (`architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-*.md`).

## Discoveries

- **2026-11-30 · for wp1 · uncertainty bound kinds are defined** (`architecture/spec/uncertainty.md` §3). The trit5 control codes map onto them: `UNCERTAIN` ≈ `unknown`, `POISON` ≈ refused, `NOT_READY` ≈ absent (`eca.xf` §6.3). **Correction (review RC-4):** draft.2 banned the codes inside `DATA` and mapped them to whole values only. That contradicts the doc. Draft.3 makes them per-slot states (`unknown`, `invalid`, `absent`) of a `trit5c` element type. `eca.xf`'s `trit5` element type uses wp1's trit5-raw layout (first trit most significant, padding with zero trits), as read at `dade60e`. Tell formal if that changes.
- **2026-11-30 · for ref-impl and exp-framework · a residual certifies backward error only.** Certified forward error for a general linear solve needs an O(n³) step today (limits L4, L7). Requirements state which sense they mean.
- **2026-11-30 · for everyone · fixed per-value cost of the waist.** Scalars cost 28–67 bytes for 8 bytes of payload. Send tensors, or batch scalars (limit L8, `M-formal-0001`–`0013`).
- **2026-11-30 · for recursive-evolution · the doc's lifecycle diagram** can retire the only usable version and lacks four transitions its text implies (`architecture/spec/meta-architecture.md` §5).

## Unification opportunities

- **Supervisor escalation is a coordinator request** (audit G2). Tier 1 → 243 → Tier 2 is the coordinator loop, with ROLLBACK and HALT as the reserve and the patch policy as the verifier (`eca.verifier` method `patch-policy`, reserved for wp1). `eca.req` open issue Q-O6.
- **trit5 streams as a compact `eca.xf` encoding** (audit G3). The control codes are bound kinds; a `trit5` element type already exists.
- **`eca.xf` copy-safety and wp1's effect commitment.** Both say that a component which changes something must drop, or re-derive, whatever was valid only for the old version.
