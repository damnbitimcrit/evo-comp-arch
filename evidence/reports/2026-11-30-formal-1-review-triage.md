# Formal architecture: triage of the four adversarial reviews (report 1 annex)

- **Date:** 2026-11-30 · **Session:** `formal` · **Branch:** `ws/formal`
- **Governing principle (owner, D-formal-41, 2026-12-02):** the objective is the truth about ECA, not a demonstration that it works. A fix that satisfies a finding's letter but not its intent is not a fix.
- **Reviews:** four independent agents reviewed the drafts after report 1 was written:
  - mathematics of `eca.spec.uncertainty` draft.2 (16 findings);
  - security of `eca.xf` draft.2 (18);
  - consistency of both drafts with the design doc, the audit and the owner's decisions D01–D16 (23);
  - precision of `eca.xf` draft.2 against its codec and vectors (32).

  None of them edited the repository. Their full text is kept with the session's scratch files; each finding below is cited by review and number.
- **Categories (owner decision D24).**
  - **Confirmed:** evidence shows the defect exists. Every finding below is confirmed. How:
    - (R) I re-ran the reviewer's script and got its numbers;
    - (T) the defect is a direct contradiction between quoted texts, checked by reading.
  - **Fix drafted:** a later draft changes the text or code. This is not mitigation.
  - **Mitigated:** only once a built mechanism that removes or bounds the defect has been verified independently. **No finding is mitigated yet.**
- **IDs:**

  | Prefix | Review |
  |---|---|
  | RM | mathematics |
  | RS | security |
  | RC | consistency |
  | RP | precision |

  Where two reviews found the same defect, both IDs are listed and the defect is counted once.

## 1. Summary

| | RM | RS | RC | RP | All |
|---|---|---|---|---|---|
| Findings | 16 | 18 | 23 | 32 | 89 |
| Blocker / major | 0 / 8 | 1 / 12 | 0 / 13 | 0 / 13 | 1 / 46 |
| Confirmed | 16 | 18 | 23 | 32 | 89 |
| Disputed | 0 | 0 | 1 in part (RC-21) | 0 | 1 in part |
| Mitigated | 0 | 0 | 0 | 0 | 0 |

Findings that repeat another review's finding:
- RC-12 = RM-5;
- RC-14 = RM-4;
- RC-15 = RM-14;
- RC-8 = RS-9;
- RC-7(b) = RM-1;
- RP-5 and RP-18 = RS-17;
- RP-7 = RS-1/RS-2.

Re-run this session with the reviewers' own scripts. All gave the reviewers' numbers [measured]:

| Defect | Reproduced result |
|---|---|
| Proposition 8.6 under retry-until-satisfied | Coverage 0.874, 0.782 and 0.611 against a claimed 0.95 |
| C4a, C4b and Rule 6.3 | Exact counterexamples give probability 4/5 against a claimed 9/10 |
| R-MOMENTS correlation | 2.83 against 2.0 |
| Determinism | R-MUL association differs in 49,237 of 100,000 cases; residual bits differ in 2,000 of 2,000 solves |
| Quantizer | Error of 0.5000000000000326·s |
| r_mul(0·∞) | Returns NaN |
| Security probes in `attacks.py` §7–§13 | DEFS reorder turns scale 0.5 into 1000.0; PROV swap under DIGEST; truncation undetected; redundant floor (0 of 20,000 differ); closed label domain; uint64-wrapping limit |

## 2. Mathematics of `eca.spec.uncertainty` (RM)

| ID | Sev. | Defect | How confirmed | Resolution (target: uncertainty draft.3 unless named) |
|---|---|---|---|---|
| RM-1 | major | Proposition 8.6 is false when a result is selected by its own probabilistic bound (retry, best-of-K). The proof equates "no undetected fault" with "fault-free" | R | **Selection rule R-SELECT.** If a procedure examines K candidates whose bounds are probabilistic and picks one using their values or bounds, the committed failure probability is Σᵢ δᵢ over all K examined (union bound). Deterministic bounds (δ = 0) are unaffected. Proposition 8.6 gains the hypothesis "δ′ is valid for the whole procedure, including selection and recovery after a detected fault". The proof treats detect-then-recover as part of selection. Coordinator draft.4 accumulates δ over examined candidates; eca.req draft.2 checks the accumulated δ |
| RM-2 | major | Rule 6.3 (conjunction) for prob kinds has no valid δ | R | Stated per kind. Deterministic kinds: granule-wise minimum. prob.*: granule-wise minimum with δ₁ + δ₂, scope `joint` (after C7b). Choosing one bound after seeing both falls under R-SELECT |
| RM-3 | major | C4a is unsound for rel/prob.rel; C4b is unsound for scope `each` | R | C4a only for abs and prob.abs (δ and scope unchanged); rel and prob.rel go through C5a first. C4b only for abs and prob scope `joint`; scope `each` goes through C7b first. §6.1 reads "(C5a, then C4a)" |
| RM-4, RC-14 | major | R-MOMENTS leaves the output's `corr` open | R | Every rule that outputs dist.moments outputs `corr = any`, unless a proof shows otherwise (for example a diagonal map of independent inputs). Local error combines with inherited error by Minkowski (standard deviations add) unless independence is justified; the independent rule is capped at `modelled` |
| RM-5, RC-12 | major | Flush-to-zero rule unsound under DAZ (subnormal inputs read as 0); BA64 itself needs gradual underflow | T, and the reviewers' C programs | Split the modes. FTZ (outputs only) keeps the η = 2^e_min rule. DAZ: each subnormal input is modelled as an R-CONVERT with λ ≤ 2^e_min before the operation, so R-ADD, R-MUL and R-MATVEC propagate it. `subnormals ∈ {gradual, ftz, ftz+daz}` becomes an `ieee-rn` parameter in eca.engine. BA64 requires gradual underflow on inputs and outputs; a checker MUST verify its floating-point mode at start-up |
| RM-6 | major | Stochastic rounding is claimed `certified`, but its hypotheses (independent random bits, no underflow, an unseeded probability space) cannot be checked at run time | T | Capped at `modelled`. A route back to `certified` (an audited randomness source, a per-request seed committed before the run, a checked no-underflow condition, a stated bit count) is recorded as an open issue |
| RM-7 | major | Rule 7.1's determinism fails: "order written" is undefined; r̂, RÂ and R are computed in RN outside BA64; read literally, Rule 7.1 breaks the residual bound | R | Canonical evaluation order: left-associative; sums in increasing index order; A·x row by row in index order; no FMA. r̂ and RÂ are computed in RN in that order. R travels in the evidence (by digest), so every checker uses the same R. Determinism is claimed only given R and the canonical order; otherwise "sound everywhere, the verdict may differ". `reference.py` follows the order, and conformance vectors pin the bits |
| RM-8 | major | R-CONVERT round-to-nearest lacks a no-overflow/no-saturation hypothesis (e.g. E4M3 saturating to 448) | T | Holds only without overflow or saturation. For formats with no infinity, the input bound must show \|x\| < max_t + ulp_t/2; otherwise a saturated element gets λ = +∞ |
| RM-9 | minor | Uniform quantization λ = s/2 assumes round(x/s) is computed exactly | R | Hypothesis stated (q is the integer nearest x/s, correctly rounded). Otherwise λ = s/2 + s·u·\|x/s\|, plus the dequantization rounding term if q·s is computed in floating point |
| RM-10 | minor | BA64 lacks down(√), erfc and a rule for constants | T | down(√x) = nextDown(RN(√x)). C9b uses a table of certified upper bounds on erfc(k/√2) for fixed k, computed in high precision and rounded up. Constants enter as RU(c) in upper bounds and RD(c) in lower bounds |
| RM-11 | minor | Four mutants survive the tests; about ten rules are untested | R (`mutate.py`) | Tests that make each factor matter: θ near 1; ‖A⁻¹‖ε_A near 1; a tight backward-error case; an underflowing product (kills the surviving `mul_no_eta` mutant). Exact counterexample tests for every row of the §5 table and for R-PROB, R-PROB-IND, R-MOMENTS, R-CONVERT, the normwise R-MATVEC, Rule 6.3 and overflow. A mutation script is committed and run |
| RM-12 | minor | Residual route assumes no underflow, but the reference adds an underflow term; "exactly computable" row sums are not exact in binary64 | T | The underflow term (n+1)η(1+γ_{n+1}) goes into the spec, and the hypothesis is dropped. "Computable as a BA64 lower bound (down-rounded row sums)" |
| RM-13 | minor | `gaussian` cannot hold literally for a rounded output; C9b keeps a `certified` derivation it cannot have | R | `gaussian` describes the error before the final rounding; the output rounding is a separate deterministic λ. The family is capped at `modelled` |
| RM-14, RC-15 | minor | 0·∞ gives NaN; a NaN bound compares false | R | 0·(+∞) = 0 when the zero factor is exact. Any NaN in an upper-bound computation is +∞; a NaN lower bound makes the rule inapplicable |
| RM-15 | minor | Three internal contradictions: R-PROB-IND vs §3 and O6; Rule 1.4 vs Definition 1.2; §6.6 vs R-MOMENTS | T | §3 and O6 reworded ("except R-PROB-IND, opt-in, capped at `modelled`, and allowed only on disjoint noise-source sets", see RC-11). Rule 1.4: `exact` on a non-finite entry is always false, and producers MUST NOT emit it. §6.6 admits exact inputs |
| RM-16 | minor | R-MOMENTS gives no sound recipe for local-error moments | T | The local error is bounded deterministically for every outcome (a sup over ω using an a-priori magnitude bound), added to the mean bound, with sd(λ) ≤ sup\|λ\|. Alternatively it is supplied as dist.moments by the engine's error model, with its own derivation |

## 3. Security of `eca.xf` (RS)

All are resolved in **eca.xf draft.3**, which also carries the economy redesign (section 6), so the two are written once.

| ID | Sev. | Defect | How confirmed | Resolution |
|---|---|---|---|---|
| RS-1 | **blocker** | AUTH covers only the handshake: values, DEFS, order and end of stream are unprotected, so §8.3/§8.4/§12 claim protection that does not exist | R (§7 probes) | **Revised after the owner's direction (section 8).** Authentication covers every record after the handshake, not only the handshake: <br>• keys derived from the full transcript, so the negotiated contract versions are bound into every later record; <br>• per-direction keys and sequence numbers, which give replay, reordering and deletion protection; <br>• an authenticated END record, which detects truncation; <br>• replay protection across sessions through fresh nonces from both sides. <br>Stored files get a context-bound signature or MAC, and their stated freshness limits. Channel binding to an already-protected channel (TLS 1.3 exporter) remains an alternative. Verified with a symbolic protocol model. §8.4/§12 say exactly what is protected |
| RS-2 | major | AUTH can be reflected (no direction label) | R (§5) | Removed with AUTH (RS-1). Any future MAC uses per-direction labels |
| RS-3 | major | Handshake stripped by self-declared role=file | R (§4) | The stream kind belongs to the endpoint, not the bytes. A session endpoint rejects any peer role other than the complement of its own, as soon as the HELLO is decoded, with an explicit precedence |
| RS-4 | major | Retry-after-ERROR downgrade; the closed joint pushes implementers to retry | R (§10) | Unknown versions and label forms in an OFFER never match (no error). Contracts can be optional. A retried HELLO_I MUST carry the hash of the previous attempt's offers, and the responder checks it |
| RS-5 | major | Minor version absent from the wire; drafts of different minors collide; HELLO's record version can never change | T, R (§10) | Wire version (major, minor, label). HELLO, OFFER, CHOICE and SELECT keep record version 1 forever and evolve only through ignorable children. GREASE version entries |
| RS-6 | major | The floor `min` is provably redundant and major-only | R (§9: 0 of 20,000 differ) | `min` is dropped from OFFER. Floors are local policy expressed in the offer list; requirements set it. A responder preference marker is added. §8.4 reworded |
| RS-7 | major | Negotiated version not tied to record versions; semantics can be left out | T | The registry maps each contract version to allowed record versions and to children that must be present. Inside a stream fixed at V, a must-understand record version not allowed under V is E_VERSION |
| RS-8 | major | Read and write versions conflated; archival readers are a superset | R (Go draft.1 differential) | OFFER means "can read and write in this session". The archival read set stays out of session offers. A writer or relay at V emits only streams valid under V |
| RS-9, RC-8 | major | VERIFIED `fail` is safe-to-ignore (breaks Rule 5.1) and bound to nothing | R (§3) | VERIFIED becomes must-understand with an open verdict set, and carries the integrity tag of the value it attests (RC-9). The tag binding stops an authenticated attestation from being moved onto other content. The attestation itself must be authenticated (signed or MACed by the verifier, or received from it on an authenticated channel, D-formal-33); an unauthenticated VERIFIED proves nothing |
| RS-10 | major | Rule 5.3 goes by tree position, so a sibling PROV's attestations survive a conversion; NOTE called copy-safe though it can assert | T | Dependency by subject: every not-copy-safe record whose subject is the VALUE is dropped when the value's REPR or DATA changes. Converters set origin = conversion with INPUTS naming the original. NOTE is defined as non-assertive (no consumer may act on it) |
| RS-11 | major | Duplicate known ignorable records give E_DUPLICATE, bringing the differential back | R (§2) | Rule 8 extends to cardinality: extra occurrences of a known ignorable non-repeatable type are skipped (the first understood one is kept), and unknown versions never count |
| RS-12 | major | Positional DEFS remap; no end of stream; unkeyed optional DIGEST; INPUTS has no algorithm | R (§7) | END trailer. References carry, or can be checked against, the digest of their definition. An integrity tag covers REPR, DATA, BOUND and PROV (RC-9). INPUTS carries an algorithm id. §8.4 row: version protection is per hop. **Threat model:** these digests are unkeyed. They detect accidental corruption, truncation and faulty relays, and let a party that holds an authenticated digest check content against it. They do **not** stop a malicious intermediary, which can recompute them; that needs an authentication profile (D-formal-33), a signature or MAC over the digest, or a digest from a trusted source |
| RS-13 | major | Quadratic negotiation on unauthenticated input; DEFS grows without limit | R (Go timings) | MUST caps: versions per OFFER, OFFERs per HELLO, HELLO size, live definitions. Selection in O(n log n). A DEFS reset |
| RS-14 | minor | Transcript covers only the two HELLOs | R (§6) | Transcript covers the whole prefix up to SELECT |
| RS-15 | minor | Recorded streams are not checked for consistency; the grammar rejects the refusal path | R (§8) | Grammar fixed. A stream's own SELECT choice must be among its HELLO's offers |
| RS-16 | minor | Responder's required contracts can be bypassed by omission | R (§11) | `required` flag per OFFER (with RC-2) |
| RS-17 | minor | `registry.json` says draft.1; role-check order differs between codec and spec | T | Registry generated from `xf.REVISION`; role check placed in step order; reference checks added |
| RS-18 | minor | E_LIMIT is a MAY (sanctioned differential) | R (§13) | E_LIMIT is a MUST at the stated limits, with overflow-checked counts |

## 4. Consistency with the doc, the audit and the owner's decisions (RC)

| ID | Sev. | Defect | How confirmed | Resolution and target |
|---|---|---|---|---|
| RC-1 | major | Closed enums: an unknown etype, kind or code kills the stream; new formats cannot join | T | eca.xf draft.3: an unknown code is refused at value level. An opaque etype (element bit size, semantics unknown) lets relays forward what they cannot read. Parameterised small-float (E, M bits) and radix-pack(r, digits, bits) etypes. A capability list in OFFER. An algorithm-identified transcript. **Owner decision F-D6** (contract change, D16) |
| RC-2 | major | Negotiation is all-or-nothing across contracts | T | eca.xf draft.3: optional/required per OFFER. A per-request stricter floor opens a new stream. Revoked versions are not offered. E3 updated |
| RC-3 | major | One unknown must-understand child rejects the whole stream | T | eca.xf draft.3: refuse only the enclosing top-level VALUE, with an ERROR naming its index. Stream-level rejection is kept for HELLO, SELECT, DEFS and END. E1 amended to "…refused rather than misread, one value at a time" |
| RC-4 | major | trit5 control codes banned, contradicting the doc's in-band codes; G3 claimed but not answered | T | uncertainty draft.3: per-slot value states `absent`, `invalid` and `unknown`, with wp1's absorption rules. eca.xf draft.3: a `trit5c` etype in which 243/244/245 are per-slot states (wp1 §3.7 stream profile). 246 is left to the owner (wp1 Q5) |
| RC-5 | major | Today's ADC hand-off is written into the waist; no by-reference values | T | uncertainty draft.3: the "physical engines" sentence is restated as a v1 scope limit, and located values are defined (denotation: what the named engine or fabric object would report on readout; bound semantics unchanged). eca.xf draft.3: LOCATOR child, DATA absent. Limits register: engineering-constraint entry |
| RC-6 | major | No reference value for samplers, categorical or learned outputs | T | uncertainty draft.3: Rely-style reference for non-arithmetic operations, namely the output of the operation's designated reference emulation, compared by equality, so `prob` with ε = 0 states decision reliability. A categorical value class. A distributional reference with a named distance for samplers (O1 narrowed, not closed) |
| RC-7 | major | (a) A seeded run lies outside the probability space; seed grinding; (b) = RM-1 | T | (a) uncertainty draft.3: probability is over seeds drawn before the run, independently of inputs and verdicts; the seed is committed by hash in provenance before the run; retries are part of the procedure. A seed chosen after results makes the bound `claimed`. (b) R-SELECT |
| RC-9 | major | DIGEST excludes BOUND and PROV; lineage is not referenceable; the scalar-with-lineage cost (164 B) is not reported | R (`lineage_cost.py`) | eca.xf draft.3: an integrity tag over REPR, DATA, BOUND and PROV (DIGEST stays content-only, for identity). The tag is an unkeyed digest: it detects accidental change and gives signatures, MACs and attestations a target to bind to. It authenticates nothing by itself (see RS-12). PROV split into a shared part and per-value INPUTS. The lineage configuration is measured and logged (the economy harness's W2 measures it) |
| RC-10 | major | Derivation is self-declared at the wire; audits B6 and C8 are not enforced | T | uncertainty draft.3: normative **effective derivation** `eff(B) = min(B.derivation, descriptor cap for the producer and operation)`. It is `claimed` for an operation without a registered rule, and raised only by a passing attestation from an independent verifier that is both **authenticated** (signed or MACed by the verifier, or received on an authenticated channel, D-formal-33) and bound to the value's integrity tag. eca.req draft.2: SAT-ACC uses `eff(B)` |
| RC-11 | major | wp1's uncertainty proposal (D13(4)) is ignored; D15 coordination missing | T | uncertainty draft.3, new section: reconciliation with wp1, kind by kind. wp1's asymmetric interval is added as kind `abs.interval`. wp1's `src` noise-source sets become the only licence for an independence rule (capped at `modelled`). U-1 (unknown kind reads as unknown) is adopted at value level (RC-1, RC-3). `invalid`/`absent` are adopted (RC-4). Cites D13 and D15. Points needing the owner: section 7 below |
| RC-13 | major | Principle 5, the "pick a conservative mode" sentence, WP2, OD10 and OD13 contradict limit L7; E7 edits only one bullet | T | Doc edits E12–E15 in the doc-edits proposal |
| RC-16 | minor | B9 replay claimed but not possible from a value's own metadata | T | eca.xf draft.3: REPLAY child (implementation version hash, RNG algorithm id, stream ids, replay class). eca.engine draft.2: RNG algorithm id field. Doc edit for "replaying them costs only the seed" |
| RC-17 | minor | L7 moved toward "mathematical result" on an abstract alone | T | uncertainty draft.3 rewords: "a published lower bound, under assumptions not yet checked, suggests…", with the open routes listed. L7 stays an open question |
| RC-18 | minor | Design defects in producer or checker are counted nowhere; ρ = 1 passes | T | uncertainty draft.3: δ_defect per verifier lineage in Definition 8.5. eca.req draft.2: ρ = 1 is satisfiable only with a named owner waiver |
| RC-19 | minor | Reserve covers the fallback's computation, not certifying its result | T | Coordinator draft.4: F(x) includes establishing the fallback's bound at the requirement's sense and minimum derivation. E8 amended |
| RC-20 | minor | Rank 32 and 2⁴⁸ are unjustified; the trit5 layout is tied to a WIP commit; BA64 has no profile id | T | eca.xf draft.3 justifies the limits or negotiates them, and defines the trit5 layout in the spec alone. uncertainty draft.3: BA64 is `bound_arith` profile 1, named in eca.req and eca.engine |
| RC-21 | minor | Cross-reference drift (registry draft.1, header cites uncertainty draft.1, V15 op `sample.mean`); Rule 1.4 never checked; "Experimental" vs Proposed | T | Drift fixed in each next draft, and Rule 1.4 recast as a producer duty. **Partly disputed:** the label stays "Experimental" because the workstream prompt requires it, until the owner answers F-D3 |
| RC-22 | minor | Missing doc edits: replay, OD12/WP2 "every value carrying a bound", quantum sampler, "naming its contract and version", precedent column, control-code text | T | Doc edits E16–E21 |
| RC-23 | minor | No commit/transaction status on values; D04 Gate 1 text not written; O5 does not point to D04(c) | T | uncertainty draft.3: open issue plus a link from O5 to D04(c). eca.xf draft.3: a must-understand COMMIT child (generation or transaction id and state), pending wp1's effect-commitment work. The Gate 1 text is a proposal (`architecture/proposals/2026-11-30-formal-gate1-text.md`) |

## 5. Precision of `eca.xf` (RP)

All 32 are confirmed (R: the reviewer's probe bytes reproduce on the reference codec, or T). All are resolved in eca.xf draft.3, where every place §4 left the error code open gets one stated rule and a vector. Grouped:

| Group | IDs | Resolution in draft.3 |
|---|---|---|
| Codec and text disagree | RP-1 (backward-sense kind check location), RP-2 (disorder vs duplicate precedence), RP-5 (= RS-17), RP-6 (runner compares floats by value, not bits), RP-18 (role-check order) | The text and the codec follow one stated order. `check_vectors.py` compares bit patterns and exact integers |
| Error code not unique | RP-3 (file vs session detection), RP-14 (OFFER order timing), RP-15 (dist.moments norm timing), RP-16 (10th uvarint byte), RP-17 (header length overrun precedence), RP-19 (file HELLO with several unreadable versions), RP-20 (backward branch), RP-21 (element-limit timing), RP-25 (rule 2 vs rule 8) | One precedence per case, each with a vector |
| Ambiguous inputs | RP-4 (count pre-check wraps in uint64), RP-13 (Rule 1.4 on decode), RP-22 (UTF-8 per RFC 3629; BOM kept), RP-23 (ASCII digits only), RP-24 (non-ASCII contract order is bytewise UTF-8, not UTF-16) | Overflow-free check stated; definitions stated |
| Security-adjacent | RP-7 (= RS-1/RS-2, AUTH), RP-8 (relay vectors at byte level) | AUTH removed; relay vectors compare bytes |
| Vector defects | RP-26 (X37–X39 carry several faults), RP-27 (X40 timing), RP-28 (V19 SELECT not an echo), RP-29 (Appendix A and §10.1 drift), RP-31 (§7.5 claim) | Fixed vectors; one fault each |
| Coverage gaps | RP-9 (9 of 13 etypes, stype f64, norm l1, origins), RP-10 (skipped EVIDENCE listing), RP-11 (encoder rounding, e8 boundaries), RP-12 (error paths), RP-30 (element granule order, backward INPUTS), RP-32 (negotiation) | New vectors; a coverage table in §10 generated from the vectors |

## 6. Order of work

1. **Now, in parallel with the economy panel:**
   - uncertainty draft.3, with reference and tests;
   - eca.req draft.2, eca.engine draft.2 and eca.verifier draft.2;
   - coordinator draft.4 with δ accounting and the fallback-certification reserve, re-checked with TLC and Python.

   Each is reviewed by a fresh adversarial agent against the rows above before it is committed.
2. **After the economy panel reports:** eca.xf draft.3 carries RS-1…18, RC-1…5, 9, 16, 20, 21, 23 and RP-1…32 together with the economical encoding. Then a second blind-implementer round runs against draft.3.
3. Doc edits E12–E21 and the Gate 1 text proposal.

## 7. Decisions this triage added for the owner (all accepted 2026-11-30)

| # | Decision | Recommendation |
|---|---|---|
| F-D6 | **Evolvable codes (RC-1).** Unknown representation and code values are refused per value, not per stream. An opaque etype lets a relay forward bytes it cannot interpret. Capabilities are negotiated in OFFER | Accept. It is what "number formats change freely" and "either side can upgrade first" need, and it costs nothing on the fast path |
| F-D7 | **One uncertainty representation (RC-11).** Formal's kinds become the contract, absorbing wp1's `interval` (as `abs.interval`), `invalid`, `absent`, `src` and U-1. wp1's `stddev` is a statistical summary that satisfies no accuracy requirement until a named procedure converts it (capped at `modelled`) | Accept, with wp1's prototype TLV mapped onto these kinds (wp1 Q1) |
| F-D8 | **trit5 control codes (RC-4).** Keep the doc's per-slot codes inside the waist through a `trit5c` element type, rather than moving supervisor streams outside the waist | Keep them inside, as the doc says. wp1's Q5 (243 on every stream, 246 as an epoch end) stays the owner's |
| F-D9 | **ρ = 1 (RC-18).** A reliability requirement of exactly 1 can be met only with a named owner waiver, since verification is "evidence, never a guarantee" | Accept |

## 8. Owner's response (2026-11-30)

Recorded as decisions D-formal-25 to D-formal-35 in `architecture/decisions/` on `ws/formal`, in the register's format. The register's home is `ws/wp1`; the lead merges, and renumbers if needed.

| Decision | Effect on this triage |
|---|---|
| **D-formal-28** (F-D6, approved with refinements) | RC-1 and RC-3: unknown non-critical elements may be forwarded opaquely; unknown critical elements prevent dependent operations from committing, so a refused value's dependents cannot commit. Algorithm agility needs authenticated negotiation and downgrade protection |
| **D-formal-29** (F-D7, approved with refinement) | RC-11, RM-15: disjoint `src` sets are necessary, not sufficient. An independence rule also needs a justified statistical model of the joint noise |
| **D-formal-30** (F-D8, approved) | RC-4: `trit5c` per-slot states, subject to D-formal-32 |
| **D-formal-31** (F-D9, modified) | RC-18: a waiver accepts residual risk but never turns an uncertain claim into certainty. Outcomes are `REQUIREMENT_MET`, `WAIVED` and `UNMET`. δ_defect needs documented justification and has no zero default. This **replaces** "ρ = 1 only with a named owner waiver" |
| **D-formal-32** (wp1 Q5) | 243 only on streams that declare compatible control-code semantics. 246 suspends or invalidates the calibration epoch pending revalidation. Dependents are treated in scope, without a system-wide stop (to be investigated) |
| **D-formal-33** (authentication) | RS-1 and related findings: the spec states end-to-end guarantees (later messages, replay, negotiated versions). Authenticated transport or record-level protection are both allowed where each demonstrably meets them. This **refines** the RS-1 resolution in section 3 |
| **D-formal-34** (adaptive validity) | RM-1 and RC-7: R-SELECT is the first case of a foundational study, not the whole answer |
| **D-formal-35** (economy) | Continue without losing semantic integrity or extensibility |
| **D-formal-25–D-formal-27** (Gate 1) | G-1 report only; G-2 statistically justified sample sizes with intervals; G-3 containment separate from recovery |

**No finding is mitigated** until an independently verified implementation removes it (D24, and the owner again on 2026-11-30: "Independently verify the resulting implementations before marking findings mitigated").

## 9. Correction (2026-11-30): what an unkeyed digest protects

The owner pointed out an overstatement in a status message of this session. The message said a commitment over a group's expanded values detects tampering "even without an authenticated channel". It does not. An unkeyed hash detects **accidental** corruption only: bit flips, truncation, and a faulty relay that reorders, drops or duplicates. A malicious intermediary can rewrite the content and recompute the hash. Authenticity needs one of:
- a signature;
- a MAC under a key the intermediary does not hold;
- an authenticated channel;
- a digest obtained from a trusted source.

The rows for RS-9, RS-12, RC-9 and RC-10 above now say this. The same correction went into the brief of the economy synthesis workflow before its build stage started. The follow-up pass on the uncertainty and contract drafts applies it to their attestation text. The authentication workflow's brief already required signatures or MACs for stored streams.
