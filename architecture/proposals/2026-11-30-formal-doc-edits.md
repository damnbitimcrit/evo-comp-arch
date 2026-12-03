# Proposed design-doc edits from the Formal architecture workstream

- **Date:** 2026-11-30
- **Session:** `formal`
- **Doc read:** the owner's Markdown and PDF export dated 29 Nov 2026. It shows no revision number; the Step 0 report says revision 63.
- **Status:** proposals. Per decision D08, the lead lays them into the doc as tracked suggestions, and the owner accepts or rejects each one.
- **Revision 2 (2026-11-30):** after the four adversarial reviews (`evidence/reports/2026-11-30-formal-1-review-triage.md`), E1, E3 and E8 are amended and E12–E21 are added; see [Revision 2](#revision-2-amendments-and-new-edits). The revision 1 text of E1, E3 and E8 above is kept for the record and is superseded where the amendments say so.

Each edit gives the section, the current text (quoted from the export), the proposed text, and the evidence. Edits marked † settle an audit item: B4, B5, B7, B8, C9, C10, C11.

---

## E1. The contract layer → "Self-describing and versioned" (audit C10) †

**Current:** "Every message carries its type, version and length, so a component skips fields it does not understand. A field added in a century does not break a component built today."

**Proposed:** "Every message carries its type, version and length. Each field's type says whether it is *must-understand* or *safe-to-ignore*, and the registry assigns that, not the sender. A component skips the safe-to-ignore fields it does not understand, and refuses a message with a must-understand field it does not understand. A field added in a century does not break a component built today, and cannot be silently misread by one."

**Evidence:** `eca.xf` §2, §5 (Rule 5.1: a field may be safe-to-ignore only if ignoring it is conservative). Precedents: BOLT #1 "it's ok to be odd"; PNG's property bits are "an inherent part of the chunk type" `[source]`.

## E2. How contracts evolve → Extension with criticality

**Current:** "New fields are marked must-understand or safe-to-ignore; unknown safe fields pass through untouched."

**Proposed:** "New fields are must-understand or safe-to-ignore by their registered type. Unknown safe fields pass through untouched when their message is untouched. A component that changes a message drops the unknown fields that are not marked safe-to-copy, as PNG editors do."

**Evidence:** `eca.xf` Rule 5.3. PNG 3rd ed. §14.2 `[source]`. Protocol Buffers "preserve" unknown fields, but re-emit them after the known ones and lose them through JSON. Their docs say serialization "is not (and cannot be) canonical" `[source]`. So the doc's precedent column overstates protobuf.

## E3. How contracts evolve → Negotiation (audit C9) †

**Current:** "Each side advertises the versions it supports, and they settle on the best common one."

**Proposed:** "Each side advertises the versions it supports and the oldest it will accept; a requirement can raise that floor. They settle on the best common version at or above both floors, and bind the choice to an authenticated transcript of the exchange, so a third party cannot force a weaker version and a peer cannot push one below the floor."

**Evidence:** `eca.xf` §8. Vectors N04 (floor), N09 (downgrade) and N10 (transcript). Limit L9: no protocol can detect a peer that lies about its own capabilities, which is why the floor matters more than the transcript. TLS 1.3: "the Finished MAC … prevents downgrade attacks" (RFC 9846, which obsoletes RFC 8446) `[source]`.

## E4. How contracts evolve → lifecycle diagram (audit C11) †

1. **Caption:** "Contract lifecycle · five states, one gate per step" becomes "**six** states". Rejected is drawn and is a state.
2. **Add three arrows:**
   - Proposed → Rejected ("fails independent verification or is withdrawn");
   - Adopted → Experimental ("adoption reversed"). The diagram calls Adopted "Reversible" but draws no way back;
   - Deprecated → Adopted ("the successor's adoption is reversed"), taken in the same step as that reversal.
3. **Retire gate:** "no live, dormant or archived dependents left" becomes "… left, and the successor is adopted".
4. **New sentence under the table:** "Archived versions stay decodable forever. Whether a version is *accepted* for new work is a separate, revocable policy: a flawed version can be refused for new work before any successor exists, without becoming unreadable."

**Evidence:** `architecture/spec/meta-architecture.md` §2, §3, §5. The exhaustive lifecycle explorer (`M-formal-0043`) shows two things:
- the diagram alone cannot express four situations the doc's text requires;
- under the diagram's gates, the sequence `adopt(v1) → adopt(v2) → deprecate(v1) → rollback(v2) → retire(v1)` leaves no usable version at all.

## E5. The contract layer → "Uncertainty everywhere" (audit B5) †

**Current:** "Every value crossing the waist carries an error bound, even when the bound is zero."

**Proposed:** "Every value crossing the waist carries an error bound, even when the bound is zero, or the explicit statement that none is known. A bound says what kind of statement it is (an interval, a probability, a distribution summary), over which elements and in which norm, and how it was derived: certified, measured, modelled or merely claimed. The composition rules are part of the contract."

**Evidence:** `architecture/spec/uncertainty.md` §2–§6. Its falsification tests run in exact arithmetic (`architecture/spec/uncertainty/test_reference.py`).

## E6. Adaptive execution → accuracy and reliability definitions

**Current:** "Two definitions from the Chisel work help: accuracy is how far a result is from the exact one, and reliability is the probability that a result is acceptably accurate."

**Proposed:** append "Here 'the exact one' is the end-to-end exact answer to the program's inputs, and the probability counts every source of nondeterminism, including faults that go undetected."

**Evidence:** uncertainty Definitions 1.2 and 8.1–8.5. Chisel's combined specification `⟨d, r·R(…)⟩` `[source: OOPSLA 2014 §1.2]`.

## E7. Adaptive execution → "Check cheaply, during execution" (audit B4, L4, L7) †

**Current:** "…a residual for a linear solve…"

**Proposed:** "…a residual for a linear solve, which certifies backward error cheaply. Accuracy in the forward sense also needs a bound on the inverse's norm. That is certified only at a cost comparable to the solve; a fast condition estimate gives a modelled bound, not a guarantee…"

**Evidence:** uncertainty §6.3. Limits L4 and L7. Demmel, Diament and Malajovich (2001) show that, under stated assumptions, even a coarse error bound costs at least as much as testing whether a matrix product is zero `[source: abstract]`. LAPACK documents its own forward error as "an estimated upper bound" `[source: dgerfs.f]`. HPL-MxP's acceptance test is a backward-error test `[source]`.

## E8. Adaptive execution → collaboration loop diagram and rules (audit B7, B8) †

1. **Diagram box "Fallback on the reserve":** "Starts from best result so far" becomes "Starts from the best **verified** result so far".
2. **"Check cheaply" bullet:** add "Checks are paid from the spendable budget, never from the reserve."
3. **"Keep intermediate results" bullet:** after "the fallback starts there too", add "A retained result seeds re-planning only after a verifier has checked it. The reserve may shrink only as verified progress lowers the fallback's cost."
4. **"Reserve first" bullet:** add "The program states whether the reserve must cover the fallback's worst case or only a stated probability of it."

**Evidence:** `architecture/spec/coordinator-protocol.md`. In 587,812 explored states (`M-formal-0044`), each of these rules is needed: removing any one breaks an invariant, with a concrete counterexample. The requirement contract's `admission.guarantee` is the program's choice, which is the tension audit B7 records.

## E9. Adaptive execution → requirements table: "Minimum precision" and "Acceptable uncertainty"

The doc lists both without defining them. Proposed one-line definitions to add beneath the table:
- **Minimum precision:** "the resolution of the delivered value: neighbouring representable values must be within 2^(1−p) of each element".
- **Acceptable uncertainty:** "how much the program trusts the evidence: the weakest derivation (claimed, modelled, measured, certified) it accepts for each requirement".

**Evidence:** `eca.req` §2.3 and §2.10. The second reading is a choice; the owner may prefer another. See decision F-D4.

## E10. Limits register → new category and entries

1. **New category:** add "Mathematical result" for theorems that bound what is achievable without forbidding it, for example "forward error ≤ condition number × backward error". Without it, such results get filed either as impossibilities, which they are not, or as engineering constraints, which suggests engineering can remove them.
2. **Entries:** add L1–L11 from `architecture/limits-register/proposals/2026-11-30-formal-entries.md`, as the owner chooses.

## E11. The contract layer → "The risk: … the measurement log tracks the waist's own cost from day one"

**Proposed:** append "First measurements (eca.xf draft): for tensors with a tensor- or block-level bound the waist costs under 2.5% in bytes, and encoding a million-element matrix costs about one memory copy; for single scalars the self-description costs 20–59 bytes per 8-byte value, so values cross as tensors or in batches."

**Evidence:** `M-formal-0001`–`0013`, `M-formal-0048`–`0072`. Limit L8.

---

## Revision 2: amendments and new edits

### E1 (amended). Refuse one value, not the stream (review RC-3)

Revision 1 kept "a field added in a century does not break a component built today". Under `eca.xf` draft.2 that was false: one unknown must-understand field rejected the whole stream.

**Proposed instead:** "Every message carries its type, version and length. Each field's type says whether it is *must-understand* or *safe-to-ignore*, and the registry assigns that, not the sender. A component skips the safe-to-ignore fields it does not understand. A value with a must-understand field it does not understand is refused rather than misread, one value at a time; the rest of the exchange goes on. A field added in a century does not break a component built today, and cannot be silently misread by one."

**Evidence:** triage RC-3. `eca.xf` draft.3 (in preparation) refuses only the enclosing value.

### E3 (amended). What negotiation can and cannot protect (reviews RS-1, RS-4, RS-6, RC-2)

Revision 1 promised a floor and "an authenticated transcript". The security review showed both promises too strong:
- the floor is redundant with each side's own offer list (0 of 20,000 random offer pairs differ);
- an authenticated handshake protects nothing sent after it unless the channel itself is protected.

**Proposed instead:** "Each side advertises the contract versions it will read and write for new work, leaving out any it does not accept, and marks each contract optional or required. They settle on the best common version of every contract both offer. Where integrity matters, every message after the handshake is authenticated with keys derived from the whole exchange, including the versions chosen, and numbered in each direction. A third party then cannot force a weaker version, and a message that is replayed, reordered, dropped or cut off is detected. A retry after a failure carries a record of the earlier offer, so a forged failure cannot push a later attempt lower. Nothing can stop a peer that lies about its own capabilities, so a requirement that needs a version lists only that version."

**Evidence:** triage RS-1 (resolution revised at the owner's direction, triage §8), RS-4, RS-6, RC-2. Limit L9. RFC 9266 channel bindings (`tls-exporter`) `[unverified: to be read before eca.xf draft.3 cites it]`. RFC 9368 §3–4 `[source: cited in eca.xf §8.3]`; RFC 7507 (TLS_FALLBACK_SCSV) `[unverified: named by the security review, not yet read here]`.

### E8 (amended). The reserve pays for certifying the fallback; keeping the best is a selection (reviews RC-19, RM-1)

Replaces items 2 and 4 of E8, and adds item 5:

- **Item 2, "Check cheaply" bullet:** add "Checks are paid from the spendable budget, never from the reserve. The reserve covers the fallback's whole cost: computing its result **and** establishing that result's bound at the requirement's error sense and minimum derivation, for example a certified forward-error bound. So the fallback can always commit at the required derivation within the deadline."
- **Item 4, "Reserve first" bullet:** add "The reserve is the fallback's cost bound, including certifying its result. The program states whether the reserve must cover the fallback's worst case or only a stated probability of it."
- **Item 5, "Keep intermediate results" bullet:** add "Keeping the better of several results is a selection. When their bounds are probabilistic, the committed result's failure probability counts every probabilistic candidate examined, kept or not, and a fallback started from such a result inherits that count."

**Evidence:** triage RC-19, RM-1. `architecture/spec/coordinator-protocol.md` draft.4:
- rule C-CERT and invariant I8: the mutant `reserve-without-certification` breaks I1, and I8 when checked alone;
- rule C-SELECT and invariant I7: the selection mutants `per-attempt-delta`, `forget-rejected-delta`, `forget-discarded-delta`, `reset-after-recovery` and `launder-on-check` each break I7 or, under fault injection, J.

TLC and the Python explorer agree state for state, and their state graphs were compared edge by edge.

### E12. Design principle 5 (review RC-13) †

**Current:** "Verification must cost less than the computation it checks, and runs during execution where possible."

**Proposed:** "Verification must cost less than the computation it checks, for the kind of error the requirement states, and runs during execution where possible. Backward error is usually cheap to certify. Forward accuracy can cost as much as the computation itself, and then the program either pays for it, accepts a modelled bound, or picks a conservative mode up front."

**Evidence:** uncertainty §6.3, Theorems 6.1–6.2. Limits L4 and L7.

### E13. Adaptive execution → "Check cheaply, during execution", last sentence (RC-13)

**Current:** "If checking costs as much as computing, refinement is pointless; pick a conservative mode up front instead."

**Proposed:** "If checking at the requirement's error sense and evidence level costs as much as computing, refinement buys nothing for that requirement; pick a conservative mode up front, or accept a modelled bound where the requirement allows one."

**Evidence:** as E12. Without this edit, the doc's own sentence makes the first hybrid pointless for any requirement of certified forward accuracy.

### E14. Build plan → second work package, first-hybrid bullet (RC-13)

**Current:** "…seeds a digital mixed-precision refinement of the same linear system, checked by its residual, following HPL-MxP."

**Proposed:** "…checked by its residual (backward error), plus a certified or modelled bound on the inverse's norm where the requirement asks for accuracy, following HPL-MxP."

**Evidence:** HPL-MxP's acceptance test is a backward-error test `[source]`. Uncertainty Theorem 6.1.

### E15. Open decisions 10 and 13 (RC-13)

- **Open decision 10, starting position.** Current: "Start with linear-algebra residuals and the patch checks phase 04 already has". Proposed: append "(residuals certify backward error; forward-accuracy checks also need an inverse-norm bound, see limit L7)".
- **Open decision 13, starting position.** Current: "…cheap to emulate and easy to verify". Proposed: "…cheap to emulate, cheap to verify for backward error, and costly to certify for forward accuracy".

### E16. Adaptive execution → "Log selectively" (RC-16, audit B9)

**Current:** "Probabilistic engines use recorded random seeds, so replaying them costs only the seed."

**Proposed:** "Probabilistic engines use recorded random seeds, committed before the run. Replaying one costs the seed plus what makes the seed meaningful: the engine's implementation version, its random-number algorithm and stream layout, and its reduction order. Each value's provenance records them."

**Evidence:** triage RC-16 and RC-7. `eca.engine` §7 replay classes.

### E17. Open decision 12 and the second work package: "every value carrying an uncertainty bound" (RC-22)

**Current (OD12 starting position):** "Self-describing and versioned, with a mandatory uncertainty bound on every value". **Current (WP2 bullet):** "…with every value carrying an uncertainty bound and its provenance."

**Proposed (both):** "…with every value carrying an uncertainty bound (possibly the explicit statement that nothing is known), how that bound was derived, and its provenance."

**Evidence:** under the drafts, `unknown` and an infinite magnitude satisfy "carries a bound" while claiming nothing; the derivation is what makes the bound usable. wp1's proposal Q8 asks the owner the same question.

### E18. The contract layer → "Uncertainty everywhere", second sentence (RC-6, RC-22)

**Current:** "That lets an exact digital unit, an analog crossbar and a quantum sampler hand work to one another."

**Proposed:** append "A sampler's output is judged against a distribution, not a single exact value, and a decision against what a reference emulation would decide; the uncertainty contract defines both comparisons."

**Evidence:** uncertainty draft.3 (in preparation): Rely-style references for categorical outputs, and a distributional reference for samplers (open issue O1, narrowed).

### E19. How contracts evolve → precedent table, "Version handshake" row (RS-5, RC-22)

**Current:** "Every exchange opens by naming its contract and version, with room for successors."

**Proposed:** "Every exchange opens by naming its contracts and their versions (major, minor and any pre-release label), each optional or required, with room for successors."

**Evidence:** triage RS-5. In draft.2 the minor version was not on the wire, so a 1.1 writer could not be told from a 1.0 one.

### E20. How contracts evolve → precedent table, "Extension with criticality" row (RC-22)

**Current precedent column:** "X.509 critical extensions; Protocol Buffers' unknown fields".

**Proposed:** "Criticality fixed by the registered type: BOLT #1 ('it's ok to be odd') and PNG chunk property bits. X.509's per-extension critical flag is set by the sender, which is the weaker design. Protocol Buffers preserve unknown fields but do not re-emit them canonically."

**Evidence:** E1, E2. BOLT #1 and PNG 3rd ed. `[source]`. X.509: RFC 5280 §4.2, as cited in `eca.xf` §5.

### E21. Data encoding → "Supervisor messages, telemetry, Tier 1 outputs…" (RC-4, F-D8)

**Current:** "…trit5 bytes with in-band codes. Here a code really is the cheapest way to say 'this slot is uncertain' or 'this sample is bad'."

**Proposed:** append "Crossing the waist, these codes keep their meaning as per-slot states of the exchange format's trit5 element type: 243 means nothing is claimed about the slot, 244 means the slot holds a known-bad value, and 245 means the slot has no value yet. Data bytes carry the bound declared for the stream."

**Evidence:** triage RC-4. wp1's uncertainty proposal §3.7. Owner decision F-D8. wp1's Q5 on 243 and 246 stays open.
