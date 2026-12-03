# ECA uncertainty semantics

<!-- {% raw %} GitHub Pages: publish this file without Liquid processing (see _config.yml). -->

| | |
|---|---|
| **Identifier** | `eca.spec.uncertainty` |
| **Version** | 1.0.0-draft.3, **unreleased** (see [Changelog](#changelog)). Snapshots of this draft were pushed to `origin/ws/formal` in commits labelled unreviewed work in progress, not a release: `bd2b273`, `b4da0dd`, `d09497d`, `be64f44`, `9222663`, `0cb2b31`, `056653b`, `409850a`, `112aa9c` and `caea691` before the answer to the two reviews of draft.3, and further snapshots, from `b36853b` on, taken while that answer was being written. The text changed between them, and the changelog lists every change. A document that cites draft.3 read one of these snapshots or the working tree, and says which (header row "Used by") |
| **Lifecycle status** | Experimental (draft). Adoption requires a recorded [project decision](../decisions/README.md) |
| **Owner of this file** | Formal architecture workstream (`formal`) |
| **Design doc read** | Owner's Markdown + PDF export dated 29 Nov 2026 (no revision number shown; Step 0 says revision 63). SHA-256 of the Markdown export: `796ddf21c5258b0d012ef1302f6a88de706e396806c1e18bad5df2c9239507d3` |
| **Answers** | Audit B4, B5, B6, C8 (effective derivation), G3 (control codes); doc open decision 12; the doc's "Uncertainty everywhere" property and "A reference emulation for every engine"; limits L4, L5 and L7. Triage rows RM-1 to RM-16 (part 1) and RC-4 to RC-7, RC-10 to RC-12, RC-14, RC-15, RC-17, RC-18, RC-20, RC-21 and RC-23 (parts 1 and 2); the two adversarial reviews of draft.3 (2026-12-02, mathematics and consistency), and `eca.spec.adaptive`'s proposals P-UNC-1 to P-UNC-8 (§10.8), see [Changelog](#changelog). Every row is "fix drafted", not mitigated (D24) |
| **Used by** | `eca.xf` 1.0.0-draft.2 (wire encodings; its header still names this document's draft.1, and draft.3 is in preparation); `eca.req` and `eca.engine` 1.0.0-draft.1 (they name this document's draft.1); `eca.verifier` 1.0.0-draft.1 (it cites this document without a version); their draft.2 is in preparation. Coordinator protocol 1.0.0-draft.4 (R-SELECT, δ accounting), which read a working tree of 2026-12-02 from before the answer to the draft.3 reviews: it charges candidates on receipt and counts `δ_defect` for verifier lineages only, both of which this revision changes. `eca.spec.adaptive` 1.0.0-draft.2 (§3, §4, §8), which read the working tree of 2026-11-30 (its header says so). Each of those fixes its own reference in its next draft (triage RC-21) |
| **Owner decisions applied** | D04(c), D12, D13(4) and (5), D15, D24 `[source: origin/ws/wp1 architecture/decisions/]`; D-ref-impl-01 with amendment 1 `[source: origin/ws/ref-impl architecture/decisions/]`; D-formal-28 items 1–2, D-formal-29, D-formal-30, D-formal-31, D-formal-32, D-formal-33, D-formal-34, D-formal-38, D-formal-39 `[source: ws/formal architecture/decisions/]` |
| **Reconciled with** | wp1's uncertainty proposal under D13(4): section 10 maps every kind, field and rule (triage RC-11) |

The keywords MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119 and RFC 8174. Every claim carries an evidence tag: `[source]` (read in a primary source, cited in [References](#references)), `[computed]` (checked by a committed script, named), `[measured]` (observed in a run, with the conditions stated), `[reasoned]` (proof given here), `[unverified]`.

## 0. What this fixes and what it leaves free

**Fixes:** what an uncertainty bound *says* about a value, so that a producer and a consumer that never met agree on it; how bounds compose through the four operation classes the first hybrid needs (add, multiply, matrix-vector product, linear solve); how bound arithmetic is evaluated, bit for bit; what accuracy and reliability mean, including when a result is selected from several; and what a residual does and does not certify. Since draft.3 part 2 it also fixes: the per-slot states `absent` and `invalid` and what the trit5 control codes mean; located values; the reference of categorical values, of operations without exact semantics and of samplers; what a seeded run's probability ranges over; the derivation a consumer may rely on (`eff(B)`); and the allowance for design defects. Since the answer to the draft.3 reviews it also fixes: that every attempt is charged when it is launched, with its `δ` in the requirement's form (R-SELECT); the two forms of the defect allowance, design and per use; that a committed value must be complete to be evidence; the order of the elements of a granule; and the subnormal mode of a conversion.

**Leaves free:** how an engine obtains its bounds (rounding analysis, noise model, calibration, a verifier), the representation of values, the algorithms, and the coordinator's policy for choosing which bound to trust when several are available.

Every contract that carries a bound (exchange format, requirement contract, engine descriptor, verifier interface) refers to this document for the meaning of the bound. The wire encodings live in those contracts.

---

## 1. Values, references and errors

**Definition 1.1 (value).** A *value* is a tensor with a shape `(n₁, …, n_r)`, `r ≥ 0` (`r = 0` is a scalar), encoded in some representation. `I` is its index set; `|I| = n₁⋯n_r`. Its *value class* is `real` or `categorical` (Definition 1.6). For a real value, `val(v̂) ∈ (ℝ ∪ {NaN, +∞, −∞})^I` is the tensor of numbers the encoding denotes. `val` is defined only on the elements whose state is `present` with data (§3, Definition 3.2). For a located value it is defined before readout but not available to a reader until that reader has read it (Definition 1.5). Complex values are reserved (§9).

**Definition 1.2 (reference).** Every value `v̂` has a *reference* `v*`: the result of the operation named in the value's provenance, applied to the references of that operation's inputs. For an operation with exact mathematical semantics (arithmetic, a linear solve, a comparison) the result is computed in exact real arithmetic, so `v* ∈ ℝ^I` for a real value. For an operation without exact semantics it is the output of the operation's designated reference emulation (Definition 1.7). For a sampler it is a distribution, not a value (Definition 1.8). The recursion ends at program inputs, whose reference is their own denotation unless the program attaches a bound to them (for example measured data, whose reference is the unknown true quantity). A reference is real: a non-finite entry of a program input has none, and neither has anything computed from it, so no bound other than `unknown` or a magnitude of `+∞` says anything about them (Rule 1.4).

So the reference is the **end-to-end exact answer**, not the exact answer to the inputs the engine happened to receive. A bound therefore accounts for both the error the engine adds and the error it inherits.

The reference includes method error: for an iterative solver, `v*` is the exact solution, not the iterate after k exact steps. For an estimator of an expectation (Monte Carlo, a quantum expectation value), `v*` is the exact expectation.

**Definition 1.3 (error).** For a real value, `e(v̂) = val(v̂) − v*`, defined where `val(v̂)` is finite and the element is present with data (§3). For a categorical value, `e` is the discrete metric of Definition 1.6.

**Rule 1.4 (non-finite values; a producer duty).** A bound other than `exact` makes no statement about a granule (§2) that contains a NaN or an infinity. `exact` on a real value with a non-finite entry is always false, because a reference is real, and a non-finite entry of a program input has none (Definition 1.2). Both are duties of the **producer**:
- a producer MUST encode such a granule's magnitude as `+∞` (unbounded);
- a producer MUST NOT state `exact` on such a value.

A decoder is not required to scan the data to check this (the exchange format decides what it checks). A consumer that does find a violation MUST read the granule as `+∞`, or an `exact` bound as `unknown`. Both readings only drop claims, so they are sound `[reasoned; computed: test_rule14_producer_duty]`.

**Values that are samples.** An engine whose job is to *draw a sample* from a distribution (rather than estimate a quantity) has no reference *value*. Its reference is a distribution, and its bound states a distance to it (Definition 1.8, kind `dist.tv`). The bound says nothing about a single draw. Composition of sampler bounds is still open (O1, narrowed).

**Physical engines: a v1 scope limit.** In v1, analog, photonic or quantum state does not cross the waist. What crosses is a digital encoding of a measurement or estimate, or a located value (Definition 1.5) whose holder keeps a fixed digital datum, and either has a reference in the sense above. This is a limit of v1 and of today's engines, where analog-to-digital conversion is an engineering constraint (limits register), not a rule of the architecture. A later version MAY define values whose denotation is a physical state read by measurement; that is open issue O10. `[reasoned]`

**Definition 1.5 (located value).** A *located value* is a value whose data is not carried with it but held by a named holder: an engine (by engine id and a handle that engine defines) or a fabric object (by object, slab and offset). It states its holder, its representation and the content digest of its data. Its denotation is what the named holder would report on readout, decoded in the stated representation: `val(v̂)` is that tensor. The denotation is defined before readout, but it is not available to a reader that has not read it: for that reader the value is `absent` (states are relative to a reader, Definition 3.2), and the readout moves it to `present` or `invalid` (Rule 3.4). Everything else is unchanged: its reference (Definition 1.2), its bound and the meaning of the bound are those of the same data carried inline.
- **Integrity.** The data is identified by its content digest. A readout whose digest differs from the stated one is not this value: the reader MUST treat it as `invalid` (§3). A readout not yet made, or a holder not yet reachable, leaves the value `absent` for that reader `[computed: test_located_value_readout]`.
- **What the digest does not do.** An unkeyed digest detects accidental change: a faulty holder or relay, a bit flip, truncation. It does not stop a malicious holder or intermediary, which can recompute it. Authenticity needs a signature, a MAC under a key the intermediary does not hold, an authenticated channel, or a digest from a trusted source (D-formal-33; triage §9).
- In v1 the holder keeps a fixed digital datum, so the digest can be stated before readout. The wire form (a locator in place of the data) is the exchange format's.

**Definition 1.6 (categorical value).** A *categorical* value's elements are labels from a finite set `Σ` that its representation declares (a routed action, a token, a class, a verdict, a bit). Labels are compared only by identity; there is no arithmetic on them. `val(v̂) ∈ Σ^I`, and its error is the discrete metric: `eᵢ = 0` if `val(v̂)ᵢ = v*ᵢ`, else `1`. With this `e`, the kinds `exact`, `abs` and `prob.abs` keep their meaning (§3), and so do the conversions of §5 that use only `e` (C2, C3, C4a, C4b, C6–C8). With `ν = max`, `ε_g < 1` says that every element of `g` equals its reference. With `ν = l1`, `ε_g` bounds the number of mismatches, a Hamming distance. `rel`, `prob.rel`, `abs.interval`, `dist.moments` and the arithmetic rules of §6.2–§6.5 do not apply. `prob.abs` with `ε = 0`, element granularity and scope `joint` says `P[val(v̂) = v*] ≥ 1 − δ`: decision reliability, Rely's definition (§8) `[reasoned]`.

**Definition 1.7 (reference of an operation without exact semantics).** Some operations have no exact mathematical semantics: a learned classifier or router, a heuristic, a parser, an uncertainty head. For each, the operation's registry entry (engine descriptor) names a **designated reference emulation**: an implementation, by id and version, that is deterministic given its inputs (if it uses random numbers, the registry entry fixes the seed). This is the doc's "a reference emulation for every engine". The reference of the output is the emulation's output on the references of the inputs, `v* = Ref_op(x*)`, compared by equality (Definition 1.6).
- So a bound on such an output states **execution reliability**: whether this engine produced what the reference emulation would have produced. It does not state whether the decision is right about the world. Rely defines reliability the same way, against a fully reliable execution `[source: Carbin, Misailovic, Rinard, OOPSLA 2013, §1.5]`.
- For a learned model the emulation is the model as the registry fixes it: weights by content digest, and its own bit-exact arithmetic.
- If the inputs are real, `Ref_op` must be defined on real inputs. The registry entry states how, for example by rounding each real input to the emulation's input format first. Without a margin argument such as R-THRESHOLD (§6.8), a real input that is not exact makes the output's bound `unknown`.
- How well a model's decisions match the world over a population of inputs (calibration) is a different statement, about a distribution of inputs. It is open issue O12.
- **What the registry lacks.** `eca.engine` draft.1 registers only operations with exact real semantics (its §4), and its entries have no field that names a reference emulation `[source: architecture/contracts/engine-descriptor/SPEC.md §4]`. Until its draft.2 adds an operation-level reference-emulation field, and registry entries for comparison (R-THRESHOLD), choice (R-CHOOSE), categorical operations (R-CAT) and samplers (R-SAMPLE-POST), every operation this definition covers is an `x-<vendor>.` operation, and Definition 4.3 makes its outputs' effective derivation `claimed` `[computed: test_effective_derivation]`.
- **Where a full emulation is infeasible.** The doc's alternative is "a small-scale emulator plus the engine's descriptor" `[source: doc export, "A reference emulation for every engine"]`. That gives a reference only for inputs at the scale emulated. Beyond it the operation has no reference in this specification's sense, and its outputs' bounds are `unknown`. How to give such outputs a reference is open issue O14.

**Definition 1.8 (reference of a sampler).** A *sampler* is an operation specified by a target distribution `P*(x)` over its outputs, a function of its inputs: for example a quantum circuit's ideal output distribution, or a Boltzmann distribution. The reference of its output is the distribution `P*(x*)`, not a value. The output is one draw from the distribution `Q` that the procedure induces over its randomness (§3, Rule 3.1). Its bound is of kind `dist.tv` (§3): `TV(Q, P*(x*)) ≤ ε` for the whole output, jointly (granularity `tensor`). In v1 the named distance is total variation, `TV(Q, P) = sup_A |Q(A) − P(A)|` over events `A`. `[reasoned]`

---

## 2. Granules and norms

A bound may state one number per element, one per block, or one for the whole tensor. That choice is the bound's *granularity*.

**Definition 2.1 (granules).** A granularity `G` partitions `I` into granules:
- `element`: `G = {{i} : i ∈ I}`.
- `block(b₁, …, b_r)`, each `bₖ ≥ 1`: tiles of shape `b`. Along axis `k` there are `⌈nₖ/bₖ⌉` tiles; the last may be partial. Granules are ordered row-major by tile index.
- `tensor`: `G = {I}`.

For a scalar all three coincide. `|G|` is the number of granules. The elements of a granule are taken in row-major order of their indices in every sum and norm over the granule (`l1`, `l2`, C4b, `ν(v̂_g)`, C11c), as Rule 7.1 requires of every sum; this matters for blocks of a tensor of rank 2 or more, where a granule's elements are not contiguous `[computed: test_granule_indices, test_granule_order_is_pinned]`.

**Definition 2.2 (granule norms).** For `z ∈ ℝ^g`:
- `max(z) = maxᵢ |zᵢ|`;
- `l1(z) = Σᵢ |zᵢ|`;
- `l2(z) = (Σᵢ zᵢ²)^{1/2}`.

For a matrix-shaped granule these are *entrywise* norms (`l2` is the Frobenius norm). Operator norms appear only inside composition rules (§5), derived from these.

**Lemma 2.3 (norm order).** For `z ∈ ℝ^m`: `max(z) ≤ l2(z) ≤ l1(z) ≤ √m · l2(z) ≤ m · max(z)`, and `|zᵢ| ≤ ν(z)` for every `i` and every `ν ∈ {max, l1, l2}`. `[reasoned]` (standard; the middle inequality is Cauchy–Schwarz.)

---

## 3. Bound kinds

A *bound* is a statement about `e(v̂)`. Each kind is defined by a predicate. Throughout, `g` ranges over the granules of `G`, `ν` is the bound's norm, and `ε_g ≥ 0` (possibly `+∞`) is the magnitude for granule `g`.

| Kind | Statement it makes |
|---|---|
| `exact` | `e = 0`: `val(v̂) = v*` |
| `abs` | `∀g: ν(e_g) ≤ ε_g` |
| `abs.interval` | `∀g, ∀i ∈ g: lo_g ≤ v*ᵢ − val(v̂)ᵢ ≤ hi_g`: the reference lies in `[val + lo_g, val + hi_g]`. Signed offsets, per granule; no norm parameter (the statement is per element, as for `ν = max`). Note the sign: the offset is `−eᵢ` |
| `rel` | `∀g: ν(e_g) ≤ ε_g · ν(v*_g)` |
| `prob.abs` | scope `joint`: `P[∀g: ν(e_g) ≤ ε_g] ≥ 1 − δ`; scope `each`: `∀g: P[ν(e_g) ≤ ε_g] ≥ 1 − δ` |
| `prob.rel` | as `prob.abs`, with `ε_g · ν(v*_g)` on the right |
| `dist.moments` | for every element `i` in granule `g`: `|E[eᵢ]| ≤ μ_g` and `Var[eᵢ] ≤ σ_g²`; plus a declared `family` and `corr` (below) |
| `dist.tv` | for a sampler's output (Definition 1.8): `TV(Q, P*(x*)) ≤ ε`, one `ε` for the whole output (granularity `tensor`). It says nothing about a single draw |
| `unknown` | nothing |

`abs` and `rel` state a radius `ε_g` (in norm `ν`) around the value; for `ν = max` that is a symmetric interval per element. `abs.interval` is wp1's asymmetric interval (section 10), written as offsets from the value. This document does not use the names `interval.abs` and `interval.rel` of audit B5, because wp1's proposal and the measurement log use `interval.abs` for an interval with absolute ends `lo`, `hi`, which maps to `abs.interval`, not to `abs` (§10.1). The names are shortened because on the wire they are codes (exchange format §6). A producer MUST NOT emit `abs.interval` with `lo_g > hi_g`, `lo_g = +∞` or `hi_g = −∞`; an infinite end, `lo_g = −∞` or `hi_g = +∞`, makes no statement on its side. For a categorical value the kinds are those of Definition 1.6.

**Probability space.** In `prob.*` and `dist.*`, probability and expectation are over every source of randomness *in producing this value for these input references*: engine noise, random numbers (unseeded, or seeded under Rule 3.1), scheduling. They are **not** over a distribution of inputs. `[reasoned]`

**Rule 3.1 (seeded randomness; triage RC-7(a)).** A run whose random numbers come from a recorded seed is deterministic once the seed is fixed. Its `prob.*`, `dist.*` and `dist.tv` bounds are statements over the seed's distribution. They mean something only if all three hold:
1. **Drawn before the run.** The seed is drawn before the run, from a source independent of the inputs, of every earlier result and verdict, and of the requirement being checked.
2. **Committed before the run.** A commitment to the seed (its hash; the exchange format names the algorithm) is recorded in the value's provenance before the run, so that a checker can see the seed was fixed before any result existed. What makes that timing evidence against a producer that is not trusted is stated below. The seed itself is recorded too, for replay. A commitment to a nonce `N`, with the seed derived as `seed_k = PRF(N, request id, k)` and its index `k` recorded, meets this item too (`eca.spec.adaptive` Definition 1.5 items 2–3). R-SELECT then charges attempts `1` to `k`, which the index shows were launched `[computed: test_seed_nonce_commitment]`.
3. **Retries are part of the procedure.** Every re-run with another seed is a new attempt of the procedure, charged when it is launched by R-SELECT (§8). Its seed is drawn and committed afresh under items 1 and 2. This supplies the fresh randomness that R-SELECT item 2 requires.

A bound whose seed was chosen after any result of the computation was seen (seed grinding), or whose commitment is missing, was recorded after the run, or does not match the seed, has derivation `claimed` (§4). Choosing the seed after seeing results is retry-until-satisfied without the accounting: in an exact example where one seed in 100 gives a wrong result with a bound narrow enough to pass, an honest run commits it with probability `1/100` and a grinder with probability 1 `[computed: test_seed_grinding_exact]`. Replaying a run with its recorded seed reproduces the value. It is not a fresh trial and adds no evidence about `δ`.

**A seeded bound is never `certified`.** Its `δ` treats the generator's output, from a uniformly drawn seed, as truly random. No run-time check shows that, and `certified` requires one (§4); the same reason caps stochastic rounding (§6.5). So a seeded bound that would otherwise be `certified` is at most `modelled`. `eca.spec.adaptive` Definition 1.5 goes further: it caps every bound that rests on PRF-derived seeds at `modelled`, `measured` included, and cites this specification's §6.5 and O8 as its source. This draft leaves a `measured` derivation as it is, because its evidence was gathered over the generator's actual output: that the output behaves as random is part of what was measured, for runs that resemble the measured ones (§4). The two documents disagree on `measured`. The disagreement is recorded in O8 for the owner; `eca.spec.adaptive` Q10 asks only about `certified` `[reasoned; computed: test_seed_grinding_exact]`.

The seed SHOULD be drawn by a seed service that is independent of the producer and of the coordinator that selects among candidates, and whose records are authenticated. The owner decided that the Experimental Framework session runs that service (D-formal-38) `[source: D-formal-38, ws/formal architecture/decisions/]`. `eca.spec.adaptive` Definition 1.5 gives the full protocol: a nonce drawn by an independent party, per-attempt seeds derived from it and released one at a time at launch, and a log the auditor holds an authenticated copy of. A procedure that meets that definition meets this rule, item 2 through the nonce form above. This rule is the minimum that gives a seeded bound a meaning. A commitment shows that the seed was fixed before the run; it does not show that the producer did not try seeds privately before committing, which is why the producer should not draw it. `[reasoned]`

What a commitment shows depends on who can rewrite the record of it. The hash is unkeyed. Written into the value's own provenance by the producer, it guards against accidents: a seed reused or mixed up, a record corrupted in transit. It does not show *when* it was written: a malicious producer can grind a seed, then write its hash. The timing is evidence only if the commitment reached the accounting party (or a verifier) before the run's result existed, signed or on an authenticated channel, or if the seed came from the seed service's authenticated log (D-formal-33, D-formal-38; triage §9). Item 2 is met only in that way against a producer that is not trusted. `[reasoned]`

**Faults.** Every bound is conditional on correct execution of the components that produced and checked it. The probability that a fault goes undetected is accounted separately by the coordinator (requirement contract, reliability field). Design defects in the producing or checking code are accounted separately too, by the defect allowances of Definition 8.5: `design` allowances in `δ_defect`, `per-use` allowances inside R-SELECT's `δ'` at every use. Engines MUST NOT fold an unmeasured fault rate into `δ`. A *detected* fault followed by recovery is different: the recovered result comes from another execution, chosen by the procedure, so recovery is part of selection (R-SELECT, §8). `[reasoned]`

**`dist.moments` parameters.**
- `family ∈ {any, gaussian}`. `gaussian` adds: each element's error *before the final rounding to the output format* is normally distributed, with the mean and variance bounded as above. The output rounding is a separate, deterministic local error `λ` (§6.2), which C9b adds. A rounded value's error lives on a discrete grid, so it is never Gaussian itself. A bound with `family = gaussian` has derivation at most `modelled`. `[reasoned]`
- `corr ∈ {any, independent}`. `independent` adds: the errors of distinct elements *of this value* are mutually independent. Independence is never asserted *across* values. No rule in this document assumes it, except R-PROB-IND and the cross-value case of R-MOMENTS (§6.5). Both are opt-in and allowed only under an independence licence (Rule 6.4): pairwise disjoint noise-source sets **and** a named statistical model of the joint noise (D-formal-29). Their results are capped at `modelled`, or `measured` when the model is measured. `[reasoned]` This is how v1 handles audit B5's warning that correlated analog noise breaks independence: the assumption is local, explicit, and costs derivation (§4).
- Every rule that outputs `dist.moments` outputs `corr = any`, unless a proof shows otherwise (R-MOMENTS gives the reason and an example).

**`unknown` vs `+∞`.** A granule magnitude of `+∞` makes no statement about that granule; `unknown` makes none about any. `exact` is the zero bound the doc asks for ("even when the bound is zero").

**Backward sense.** The kinds above are *forward* statements: distance from the reference. A bound MAY instead declare `sense = backward`, defined only for operations that name a perturbation structure. v1 defines one: the normwise backward error of a linear solve (§6.3). A backward bound says the value is the exact answer to a nearby problem; it says nothing about forward error unless combined with a condition bound (§6). Consumers MUST NOT treat a backward bound as a forward one.

**Value states** (triage RC-4; D-formal-30). A bound describes data that is there. Some slots of a value have none yet, or must not be used. wp1's proposal calls these states, not bounds `[source: wp1 proposal §3.2]`, and this specification adopts that.

**Definition 3.2 (value state).** Every element of a value has a *state*:
- `present`: the element has been produced, and the value's bound applies to it. A present element MAY be **withheld**: its bound is `unknown` and its data is not carried (trit5c code 243, below). An element present with data is the ordinary case.
- `absent`: no value has been produced or fetched for the element yet. It has no denotation.
- `invalid`: a value was produced for the element and is known bad: a detector flagged it, a valid attestation refuted its data (verdict `refuted`, Definition 4.3), its producer reported a fault, or the reader could not read it (Rule 3.5). It MUST NOT be consumed as data. A verifier that only fails to establish the bound (verdict `fail`, which includes "could not tell") does not make the element `invalid`: its bound reads as `unknown`, and the data stay usable.

States can be relative to a reader, where this document says so: a located value that a reader has not read is `absent` for that reader (Definition 1.5), and data a reader cannot read are `invalid` for that reader (Rule 3.5). For each reader, every element has one state.

A representation MAY give states per **slot**, a fixed group of elements that share one state; in `trit5c` a slot is one byte, five trits. Every element of a slot has the slot's state, and a granule's states are those of its elements. `unknown` stays a bound kind: the claim-free bound on a present value.

**Rule 3.3 (absorption).** An operation is *strict* if it needs the data of every input element that an output element depends on; it is *non-strict* if, for some values of its inputs, it can produce an output element without some of them. An output element's dependencies are fixed by the operation: element `i` of each input for add, multiply and convert; row `i` of `A` and every element of `x` for a matrix-vector product; row `i` of `A` and column `j` of `B` for element `(i, j)` of a matrix product `AB` (`eca.engine`'s `linalg.matmul`); every input element for a solve, and for an operation with no registered rule. For a strict operation, an output element is:
1. `invalid` if any input element it depends on is `invalid`;
2. otherwise `absent` if any is `absent`;
3. otherwise present and withheld if any is withheld;
4. otherwise present with data, and its bound follows §5–§6 from the inputs' bounds.

The order is forced. Report an output's final state when every way the absent inputs can still be produced gives the same final state, and `absent` otherwise. That is exactly items 1–3 `[reasoned; computed, exhaustive over up to four inputs: test_states_absorption_is_forced; per operation: test_states_per_operation]`. A *non-strict* operation (choose `y = c ? a : b`, a multiplexer) is strict in its condition and takes the state of the operand it actually uses for each output element. The state of an operand it did not use does not matter (R-CHOOSE, §6.8) `[source: wp1 proposal §3.2, adopted per element]`.

**Rule 3.4 (bounds and states).** A bound's statement about a granule `g` is about the elements of `g` that are present with data: `e_g`, `v*_g` and `val(v̂)_g` are restricted to them, and a granule with none carries no statement. Values do not change; a later value for the same slots can have different states. A slot of a stream goes through these states `[source: wp1 proposal §3.7, slot state machine]`:
- `absent` → `present` with a bound; for a located value, through a readout whose digest matches (Definition 1.5);
- `absent` → `invalid`, through a readout whose digest does not match;
- `present` → `present` with a stronger bound, through a valid passing attestation (§4);
- `present` → `present` with bound `unknown`, through a valid attestation with verdict `fail` (Definition 4.3);
- `present` → `invalid`, through a detector, or a valid attestation with verdict `refuted`;
- `invalid` → `absent`, through a re-request. Nothing leaves `invalid` except by being produced again.

When elements of a granule stop being present (a detector, a refusal), the granule's bound carries over to its remaining present elements for `exact`, `abs`, `abs.interval` and `prob.abs`, because these statements hold outcome by outcome and the norms of Definition 2.2 only shrink under restriction. For `rel` and `prob.rel` it does not: `v* = (1, 0)` with `e = (0, 1/2)` satisfies `rel(1/2)` in the max norm, and element 2 alone fails it (C4a's counterexample). These go through C5a on the original granule first. `dist.moments` and `dist.tv` describe the value as produced, over all outcomes. They carry over only if which elements stay present does not depend on the outcome (for example a slot that was never produced). When it does (a detector, a refusal), the moments of the elements that stay present are moments conditional on presence, and the bound can be false: `e = ±1` with probability `1/2` each satisfies `dist.moments(μ = 0, σ = 1)`, and a detector that removes the element exactly when `e = −1` leaves `E[e | present] = 1 > μ`. Convert `dist.moments` first with C9a or C9b on the original granule; the resulting `prob.abs` holds outcome by outcome and carries over. An element that becomes present gets its bound from its producer; no earlier bound covers it `[reasoned; computed: test_restriction_to_present_elements, test_restriction_moments_needs_fixed_presence]`.

**Rule 3.5 (what a reader does not understand; wp1 U-1, D-formal-28).**
- A reader that does not understand a value's **bound** (its kind, a must-understand parameter, or its version) MUST read the bound as `unknown`, never as `exact` or any other claim. This is always sound (C10) `[source: wp1 proposal §3.2, U-1]`.
- A reader that cannot read a value's **data** (an unknown representation, or an unknown critical element; the exchange format says which elements are critical) MUST treat the value as `invalid` for its own use. By Rule 3.3 nothing that depends on it can then be computed or committed, which is D-formal-28's refinement 2 (unknown critical elements prevent dependent operations from committing).
- The state is relative to that reader. A reader that understands the value may use it. A relay MAY forward unchanged a value whose only unknown elements are non-critical (D-formal-28 refinement 1, which permits opaque forwarding of unknown non-critical elements only; the exchange format defines opaque forwarding). For a value with an unknown critical element, refinement 2 applies: nothing that depends on it may commit. Whether a relay may still pass such a value on whole is the exchange format's decision; D-formal-28 does not settle it `[computed: test_unknown_kind_reads_unknown]`.

**trit5 control codes** (D-formal-30, D-formal-32). The doc's in-band trit5 codes stay inside the waist as per-slot states of a `trit5c` element type. The wire form, `trit5c` and its stream parameters, is the exchange format's (`eca.xf` draft.3); this specification fixes what each slot byte means. The code names and their meanings are the doc's `[source: the doc's control-code table, "Code / Name / Meaning / Handled by", in the export of 29 Nov 2026, read in this session; audit G3 and wp1 proposal §3.7 quote it]`.

| Slot byte | State of the slot's five elements | Meaning kept from the doc |
|---|---|---|
| 0–242 | `present` with data: five trits, with the bound the stream declares for its data slots | data |
| 243 `UNCERTAIN` | `present`, bound `unknown`, data withheld | the slot's bound did not meet the stream's declared bound. The doc: "Tier 1 cannot decide; escalate", handled by Tier 2 |
| 244 `POISON` | `invalid` | the slot's value is known bad |
| 245 `NOT_READY` | `absent` | not produced or fetched yet |
| 246 `BIAS_DRIFT` | `absent`: the slot carries no data. The byte is also an event on a calibration epoch | The doc: "A bank's thresholds have drifted; retune requested". D-formal-32 decides: it suspends or invalidates the affected calibration epoch until it is revalidated. What happens to results that depend on that epoch is under investigation, without a system-wide stop (D-formal-32 item 3; open issue O13). The slot's own five elements have no value in this stream position, so they are `absent`, and by Rule 3.3 what depends on them is `absent` too |
| 247–255 | not defined here | the exchange format's |

- **Declared semantics.** Bytes 243–246 have these meanings only on a stream that explicitly declares compatible control-code semantics. For 243 this is D-formal-32 item 1. For 244–246 it is this specification's choice, for the same reason: a reader of a stream that declares nothing cannot know what the bytes mean (the reading of unknown codes in D-formal-28). On any other stream this specification gives them none, and the exchange format says what a reader does.
- **Sender rule.** A producer MUST NOT send a slot as data unless the slot's bound implies (§5) the bound the stream declares for data slots, with effective derivation (Definition 4.3) at least the declared one. Otherwise, on a stream that declares control codes, it sends 243. "Implies" is §5's implication, computed on the slot's bound and `eff(B)` (`reference.bound_meets`). So a decoded slot never claims more than the slot had `[source: wp1 proposal §3.7, "meets P", and its test T7; computed: test_trit5c_sender_rule_t7, which takes random slot bounds through bound, code and decoded bound and checks each data slot against an independent exact implication check, and test_trit5c_control_codes]`.

---

## 4. Derivation

Every bound carries a *derivation*: how much the statement can be trusted.

| Derivation | Meaning | Rank |
|---|---|---|
| `certified` | Follows by proof from the computation as performed and from hypotheses checked at run time for this value (rounding mode, subnormal mode, absence of overflow and of saturation, a convergence test that passed), with every bound computation done in BA64 (§7). Conditional only on correct execution of the producing and checking code | 3 |
| `measured` | Parameters were estimated from repeated observation of the producing engine, cited by measurement-log record IDs. Holds for this value to the extent this execution resembles the measured ones | 2 |
| `modelled` | Follows from an error model whose assumptions (for example independent Gaussian noise, or independent rounding errors) are documented but not checked for this value | 1 |
| `claimed` | Asserted with none of the above | 0 |

**Rule 4.1 (composition).** The derivation of a composed bound is the minimum rank of: the inputs' effective derivations (Definition 4.3), the local error's derivation, and the rule's own derivation. Rules in §5–§6 that are deterministic theorems are `certified`; rules that need an independence or distributional assumption are at most `modelled`, except that Rule 6.4 allows `measured` for a measured independence model. `[reasoned]` The caps are:
- at `modelled`: `family = gaussian` (§3) and C9b; the independent-local-error case of R-MOMENTS (§6.5); bounds from stochastic rounding (§6.5); a seeded bound that would otherwise be `certified` (Rule 3.1); a statistical summary converted by a named procedure (section 10, wp1's `stddev`);
- at `modelled`, or `measured` when the independence model is itself measured: R-PROB-IND and the cross-value case of R-MOMENTS, under Rule 6.4 (D-formal-29);
- at `claimed`: a bound over a seed that fails Rule 3.1.

**Rule 4.2 (priors).** Per audit B6, consumers SHOULD treat `claimed` and `modelled` bounds as priors that verifiers and the measurement log update; the requirement contract lets a program demand a minimum derivation.

**Definition 4.3 (effective derivation, `eff(B)`; triage RC-10).** A bound's `derivation` field is what its producer asserts. Let `B` be a bound that producer `P` attached to a value `v̂` as the output of operation `op`. Its *effective derivation* is

`eff(B) = max( min(B.derivation, cap_P(op), c₁, …, c_j), d₁, …, d_k )`

where:
- `cap_P(op)` is the derivation cap of the error model that `P`'s engine descriptor declares for `op`: `cap(family, provenance)` of `eca.engine` Rule 5.1 (`ref/descriptor.py`). It is `claimed` if `op` has no registered composition rule (an `x-<vendor>.` operation, `eca.engine` §4, whose outputs carry "the bound the engine itself reports"), if `P` publishes no descriptor, or if the descriptor declares no error model for `op`;
- `c₁, …, c_j` are every other cap that the value's provenance lets a consumer check: Rule 3.1's (a seeded bound whose commitment is missing, late or mismatched is `claimed`, and one that would otherwise be `certified` is `modelled`) and Rule 4.1's caps on the rule that produced `B` (for example `family = gaussian`). A producer that writes `measured` on a seeded bound with no commitment therefore gets `claimed`, whatever its descriptor allows `[computed: test_effective_derivation]`;
- `d₁, …, d_k` are, for the **valid passing attestations** of `B`, the derivation the verifier's descriptor declares for that check (`eca.verifier` `checks[].derivation`), not as the attestation states it, capped by the evidence for that check as a producer's is capped by its descriptor's provenance: `dᵢ = min(declared, cap of the check's evidence)` (`eca.engine` Rule 5.1 applied to the check). Until the check's evidence is named the cap is `claimed`, so a verifier's self-declared derivation raises nothing. How mutation-test evidence becomes such a cap is `eca.verifier`'s open issue VI-O3, an open dependency of this definition. An attestation is valid only if it is:
  1. **independent** of `P` against the **fault model** that the requirement or governance sets. The fault model is a field of the requirement (proposed for `eca.req` draft.2; draft.1 has none) or is set by governance. Without one, no attestation is valid, and `eff(B)` is the base `min(…)` above. Independence is derived from evidence, relative to that fault model; a component cannot declare it about itself (owner decision D-ref-impl-01 and its amendment 1) `[source: D-ref-impl-01, origin/ws/ref-impl architecture/decisions/]`. Two implementations with different `implementation.lineage` values can share a flawed algorithm, library, compiler, hardware dependency, specification or assumption. So a different lineage, and not being a self-check (`eca.verifier` draft.1 §3 and its Rule 3.1), are necessary, not sufficient. The attestation counts only if a derivation, with its evidence and the conditions it was tested under, finds the verifier independent of `P` for **every** fault class of the fault model. A component may add fault classes, never remove one. How shared dependencies are derived, and what evidence counts, is `eca.verifier`'s (its draft.2; ref-impl's proposal `architecture/proposals/2026-11-30-ref-impl-derived-independence.md` on `origin/ws/ref-impl` is a starting design). Without such a derivation an attestation is not independent. This is stricter than draft.1's lineage test, never looser;
  2. **authenticated**: signed or MACed by the verifier, or received from it on an authenticated channel (D-formal-33). An unkeyed digest authenticates nothing (triage §9);
  3. **bound to the value's integrity tag**, the digest over the value's representation, data, bound and provenance, so that it cannot be moved onto other content. The wire form of the tag and of the attestation is the exchange format's.

A valid attestation whose verdict is not `pass` means `B` is not established: the consumer MUST read `B` as `unknown` (C10). Two verdicts are kept apart:
- `fail`: the verifier did not establish `B`, which includes "could not tell" (`eca.verifier` draft.1 §2) `[source: architecture/contracts/verifier-interface/SPEC.md §2]`. The data stay usable, with bound `unknown`;
- `refuted`: the verifier showed the data wrong, for example by an exact recomputation that differs. The attested elements are `invalid` (Definition 3.2, Rule 3.4).

`eca.verifier` draft.1 has only `pass` and `fail`. Until its draft.2 adds `refuted`, no verifier verdict makes data `invalid`; a detector or the producer does. A consumer MAY also act on a non-passing attestation that is not valid, since that can only weaken what it uses. It MUST NOT act on a passing attestation that is not valid. For a bound a consumer computes itself with a §5–§6 rule, Rule 4.1 gives the derivation, from the inputs' `eff`. `[reasoned; computed: test_effective_derivation, which also checks the provenance caps, the evidence cap, the missing fault model and both non-passing verdicts]`

**Rule 4.4 (consumers use `eff(B)`).** Every consumer, and every check of a requirement (`eca.req`: SAT-ACC and the reliability check), MUST use `eff(B)`, never `B.derivation` alone. Otherwise derivation is self-declared: an engine that writes `certified`, with an error model whose provenance is `claimed`, would meet `min_derivation = certified` by assertion (the consistency review's finding RC-10; audits B6 and C8). `[reasoned]`

The order `measured > modelled` is a choice: a measured bound has evidence about this engine, a modelled one only an argument. Neither is a guarantee. `[reasoned]`

---

## 5. Implication between bounds

A consumer often has a bound in one form and needs another (the requirement's form, or a composition rule's input form). The following conversions are sound: if the left side holds, the right side holds. `B ⇒ B'` keeps the derivation of `B`. `m` is the granule size. A row that names kinds applies only to those kinds. Every computed magnitude follows §7.

| # | From | To | Condition / note |
|---|---|---|---|
| C1 | `exact` | any kind, any magnitudes | — |
| C2 | `abs(ε)` | `abs(ε')` | `ε_g ≤ ε'_g` for all `g` (same `G`, `ν`) |
| C3 | `abs_ν(ε)` | `abs_{ν'}(c·ε)` | `l1→l2→max`: `c = 1`; `max→l2`: `c = √m`; `l2→l1`: `c = √m`; `max→l1`: `c = m` (Lemma 2.3) |
| C4a | `abs` or `prob.abs`, any `G`, any `ν` | the same kind at `element` | each element of `g` gets `ε_g` (Lemma 2.3); `δ` and scope unchanged. Not for `rel` or `prob.rel`: apply C5a first |
| C4b | `abs` at `element`, or `prob.abs` at `element` with scope `joint` | the same kind at a coarser `G` | `max`: `maxᵢ εᵢ`; `l1`: `Σᵢ εᵢ`; `l2`: `(Σᵢ εᵢ·εᵢ)^{1/2}` over `i ∈ g`; `δ` unchanged. Scope `each`: apply C7b first. `rel`: apply C5a first |
| C5a | `rel(ε)` | `abs(ε_g · ν(v̂_g)/(1 − ε_g))` | requires `ε_g < 1`; `ν(v̂_g)` as a BA64 upper bound. Likewise `prob.rel` ⇒ `prob.abs`, `δ` and scope unchanged |
| C5b | `abs(ε)` | `rel(ε_g/(ν(v̂_g) − ε_g))` | requires `ν(v̂_g) > ε_g`; `ν(v̂_g)` as a BA64 lower bound (for `l2` this needs `down(√)`, Rule 7.1). Likewise `prob.abs` ⇒ `prob.rel` |
| C6 | `abs(ε)` | `prob.abs(ε, δ = 0, joint)` | — |
| C7a | `prob(…, δ, joint)` | `prob(…, δ, each)` | — |
| C7b | `prob(…, δ, each)` | `prob(…, |G|·δ, joint)` | union bound |
| C8 | `prob(ε, δ)` | `prob(ε', δ')` | `ε ≤ ε'`, `δ ≤ δ'` |
| C9a | `dist.moments(μ, σ, family=any)` | `prob.abs` at `element`, scope `each`: `εᵢ = μ_g + kσ_g`, `δ = 1/(k·k)` | Chebyshev, any `k > 0` |
| C9b | `dist.moments(μ, σ, family=gaussian)` | same, with `εᵢ = μ_g + kσ_g + λᵢ` and `δ = E_k` from the table below | `k ∈ {1, …, 8}`; `λᵢ` is the output rounding's local error (§3); derivation at most `modelled` |
| C10 | any | `unknown` | — |
| C11a | `abs_ν(ε)`, any `G`, any `ν` | `abs.interval(lo_g = −ε_g, hi_g = ε_g)` at the same `G` | Lemma 2.3. `rel`: apply C5a first. `exact` gives `(0, 0)` (C1) |
| C11b | `abs.interval(lo, hi)` | `abs_max(max(|lo_g|, |hi_g|))` at the same `G` | exact (no rounding); other norms by C3 |
| C11c | `abs.interval` at `G` | `abs.interval` at `element`, each element `(lo_g, hi_g)`; and back, element to a coarser `G`: `lo_g = minᵢ loᵢ`, `hi_g = maxᵢ hiᵢ` over `i ∈ g` | exact |
| C11d | `abs.interval(lo, hi)` | `dist.moments(μ_g = max(|lo_g|, |hi_g|), σ_g = (hi_g − lo_g)/2, family = any, corr = any)` | `σ_g` as a BA64 upper bound. Holds for any distribution of the error |

**Certified values for C9b.** `E_k` is the least binary64 number `≥ erfc(k/√2)`. erfc is not a correctly rounded IEEE 754 operation, so BA64 cannot compute it; the table fixes it instead.

| `k` | `E_k` (hex) | `E_k` (decimal, rounded) |
|---|---|---|
| 1 | `0x1.44ed0bb7cb20cp-2` | 0.31731050786291415 |
| 2 | `0x1.74bcf82c9d860p-5` | 0.045500263896358417 |
| 3 | `0x1.61de1f985b5d7p-9` | 0.0026997960632601892 |
| 4 | `0x1.09ad7954afff8p-14` | 6.3342483666239849e-05 |
| 5 | `0x1.33ca2f2133831p-21` | 5.7330314375838782e-07 |
| 6 | `0x1.0f30ef0092d49p-29` | 1.9731752900753966e-09 |
| 7 | `0x1.683c36759a445p-39` | 2.5596250877716703e-12 |
| 8 | `0x1.669d2c90d55cfp-50` | 1.244192114854357e-15 |

Each entry is computed in exact rational arithmetic: the Maclaurin series of erf with a rigorous alternating-series tail bound, π bracketed by Machin's formula, and `√(2/π)` bracketed by integer square roots. The brackets are narrower than `2^{−300}` relative, and each entry is the tightest possible `[computed: uncertainty/erfc_table.py; test_erfc_table_certified]`. A library `erfc` is not a substitute: on this session's platform (CPython 3.13, glibc 2.39, x86-64), `math.erfc(7/math.sqrt(2))` is one ULP *below* `erfc(7/√2)` `[measured]`.

**Proofs.** C2, C6, C8, C10 are immediate. C3 is Lemma 2.3. C4a: for every element `i` of `g`, `|eᵢ| ≤ ν(e_g)` (Lemma 2.3); for `prob.abs` this holds on the same event, so `δ` and scope carry over. C4b: on the event where all element bounds of `g` hold together, `ν(e_g)` is at most the stated combination; for scope `joint` that event has probability `≥ 1 − δ`. C5a: `ν(v*_g) ≤ ν(v̂_g) + ν(e_g) ≤ ν(v̂_g) + ε_g ν(v*_g)`, so `ν(v*_g) ≤ ν(v̂_g)/(1−ε_g)` and `ν(e_g) ≤ ε_g ν(v̂_g)/(1−ε_g)`. C5b: `ν(v*_g) ≥ ν(v̂_g) − ε_g > 0`. C7b: Boole's inequality (subadditivity of a probability measure; no independence needed) `[source: Durrett, Thm 1.1.1(ii)]`. C9a: Chebyshev's inequality `P[|X − EX| ≥ a] ≤ Var(X)/a²` `[source: Durrett, Thm 1.6.4 and (1.6.1)]` applied to `eᵢ`, then `|eᵢ| ≤ |E[eᵢ]| + |eᵢ − E[eᵢ]|`. C9b: write `eᵢ = zᵢ + ρᵢ`, with `zᵢ ~ N(m, s²)` the error before the output rounding (`|m| ≤ μ_g`, `s ≤ σ_g`) and `|ρᵢ| ≤ λᵢ` the rounding. Then `|eᵢ| ≤ |m| + |zᵢ − m| + λᵢ`, and `P[|zᵢ − m| > kσ_g] ≤ P[|zᵢ − m| > ks] = erfc(k/√2) ≤ E_k` `[reasoned]`. C11a: `|eᵢ| ≤ ν(e_g) ≤ ε_g` for every `i ∈ g` (Lemma 2.3), and the offset is `−eᵢ`. C11b: `|v*ᵢ − val(v̂)ᵢ| ≤ max(|lo_g|, |hi_g|)`. C11c: a union of intervals is inside their hull. C11d: `−eᵢ ∈ [lo_g, hi_g]` always, so `|E[eᵢ]| ≤ max(|lo_g|, |hi_g|)`, and `Var(eᵢ) ≤ E[(eᵢ − c)²] ≤ ((hi_g − lo_g)/2)²` with `c` the midpoint of `[−hi_g, −lo_g]`; a two-point error at the two ends attains it `[computed: test_interval_conversions_and_conjunction]`. The rest is `[reasoned]`.

**Why C4 and C9b are restricted** (counterexamples, all exact unless noted):
- C4a with `rel`: a tensor granule with `v* = (1, 0)`, `e = (0, 1/2)` satisfies `rel(1/2)` in the max norm, but element 2 would need `|e₂| ≤ 0` `[computed: test_c4a_restricted_to_abs]`.
- C4b with scope `each`: two elements whose failure events are disjoint, each of probability `1/10`. Each element holds with probability `9/10`, but the max-norm granule holds with probability `4/5` `[computed: test_c4b_restricted]`.
- C9b on a rounded error: if `σ` is taken as the sd of the rounded error itself (`Z ~ N(0, (0.3 ulp)²)` rounded to the grid gives sd 0.309 ulp), `P[|e| > kσ] = 0.0956` for `k = 2` and `k = 3`, against `erfc(k/√2) = 0.0455` and `0.0027`. With the pre-rounding `σ` and `λ` added, the bound holds `[computed: test_c9b_rounded_gaussian; probabilities via math.erfc, with margins of 2× or more]`.

**C5 needs the value.** Converting between `abs` and `rel` uses `ν(v̂_g)`, computed from the value itself under §7's rounding rule. This is why a consumer that holds only metadata cannot convert. Because C4a does not apply to `rel`, a relative bound at a coarse granularity reaches `element` only through its value: C5a, then C4a.

---

## 6. Composition rules

### 6.1 The split every rule uses

For an operation `f` and computed output `ŷ` from computed inputs `x̂`:

```
val(ŷ) − f(x*)  =  [val(ŷ) − f(val(x̂))]  +  [f(val(x̂)) − f(x*)]
                    local error λ             propagated error
```

so `ν(e(ŷ)) ≤ λ + (propagated error)` by the triangle inequality. `[reasoned]`

The *local error* `λ` is the engine's own contribution, on the inputs it actually received. It comes from the engine's error model (engine descriptor) or from a verifier. The *propagated error* depends only on `f` and the input bounds, and the rules below give it. Keeping the two apart is what lets a verifier replace the engine's claimed `λ` with a checked one without touching the rest.

The rules are stated for `abs` bounds at `element` granularity (componentwise) unless marked normwise; §6.2 also gives their signed-interval forms for `abs.interval`. Other forms are converted first with §5 (C5a, then C4a), composed, and converted back (C4b). The order matters: C4a does not apply to `rel` (§5). That route is sound but can be loose; tighter normwise rules are given where they matter. Only elements present with data reach a rule; Rule 3.3 gives the states of the output first.

For probabilistic inputs, apply the deterministic rule to the `ε`'s and add the failure probabilities (§6.5).

Notation: `|·|` and `≤` act componentwise on vectors and matrices. `αᵢ`, `βᵢ` are element bounds on inputs `a`, `b`; `E_A` is the matrix of element bounds on `A`.

### 6.2 Add, multiply, matrix-vector product

**R-ADD.** `y = a + b` elementwise. `|ŷᵢ − (a*ᵢ + b*ᵢ)| ≤ λᵢ + αᵢ + βᵢ`. Proof: triangle inequality. `[reasoned]`

**R-MUL.** `y = a · b` elementwise. `|ŷᵢ − a*ᵢ b*ᵢ| ≤ λᵢ + |âᵢ| βᵢ + |b̂ᵢ| αᵢ + αᵢ βᵢ`.
Proof: the identity `âb̂ − a*b* = â(b̂ − b*) + b̂(â − a*) − (â − a*)(b̂ − b*)`, then the triangle inequality. `[reasoned]` Every term is computable from the values and the input bounds; no reference value is needed.

**R-MATVEC (componentwise).** `y = A x`, `A` is `m × n`. `|ŷ − A*x*| ≤ Λ + |Â| β + E_A |x̂| + E_A β`.
Proof: `Âx̂ − A*x* = Â(x̂ − x*) + (Â − A*) x̂ − (Â − A*)(x̂ − x*)`; take absolute values componentwise. `[reasoned]`

**R-MATVEC (normwise, ∞).** With `‖x̂ − x*‖_∞ ≤ β` and `‖Â − A*‖_∞ ≤ ε_A` (induced ∞-norm, the maximum row sum):
`‖ŷ − A*x*‖_∞ ≤ ‖Λ‖_∞ + ‖Â‖_∞ β + ε_A (‖x̂‖_∞ + β)`. Same identity, norms instead of absolute values. `[reasoned]`

An entrywise tensor bound on `A` converts to the induced norm as follows `[reasoned]`:
- entrywise `max` bound `ε`: `‖ΔA‖_∞ ≤ n ε`;
- `l2` (Frobenius) bound `ε`: `‖ΔA‖_∞ ≤ √n ε`;
- `l1` bound `ε`: `‖ΔA‖_∞ ≤ ε`.

**R-MATVEC (normwise, 2).** With `‖x̂ − x*‖₂ ≤ β` and a Frobenius bound `‖Â − A*‖_F ≤ ε_A`: `‖ŷ − A*x*‖₂ ≤ ‖Λ‖₂ + ‖Â‖_F β + ε_A (‖x̂‖₂ + β)`, using `‖M‖₂ ≤ ‖M‖_F`. `[reasoned]`

**Local error of IEEE 754 binary arithmetic.** Consider an engine computing in a binary format with precision `p` (significand bits, implicit bit included) and round-to-nearest. Its unit roundoff is `u = 2^{−p}`, and `η = 2^{e_min − p}` is half the subnormal spacing (IEEE convention, `e_min = 1 − e_max`).

The engine's **subnormal mode** is a parameter of the `ieee-rn` error model in the engine descriptor: `subnormals ∈ {gradual, ftz, ftz+daz}`. It applies to conversions as well as to arithmetic (R-CONVERT below).
- `gradual`: subnormal numbers are supported on inputs and outputs. This is IEEE 754's default.
- `ftz` (flush to zero): a result below `2^{e_min}` in magnitude may be replaced by 0. Inputs are read as they are.
- `ftz+daz` (also denormals are zero): in addition, every subnormal input is read as 0. On x86 the two MXCSR bits are usually set together by fast-math start-up code, and GPU flush modes typically flush inputs too `[unverified: from the review; not checked against vendor documentation]`.

The local error of one operation, valid only if no overflow occurred (for a format with infinities, a finite `ŷ` shows that):

| Operation | `gradual` | `ftz`, `ftz+daz` |
|---|---|---|
| add, subtract | `λᵢ = u |ŷᵢ|` | `λᵢ = u |ŷᵢ| + 2^{e_min}` |
| multiply | `λᵢ = u |ŷᵢ| + η` | `λᵢ = u |ŷᵢ| + 2^{e_min}` |
| matrix-vector product, any summation order, with or without fused multiply-add | `Λ = γₙ |Â||x̂| + n η (1 + γₙ)` | `Λ = γₙ |Â||x̂| + n 2^{e_min} (1 + γₙ)` |

Here `γₙ = nu/(1 − nu)` and `nu < 1`. Addition is exact when its result is subnormal under gradual underflow, so the add rule needs no `η` there.

**Denormals-are-zero is an input conversion.** Under `ftz+daz` the engine does not operate on the inputs it received. Each subnormal input `x̂ᵢ` is read as 0, which this spec models as an R-CONVERT of that input before the operation, with `λ ≤ 2^{e_min}` (since `|x̂ᵢ| < 2^{e_min}`). The operation then sees the read value 0 with input bound `α + 2^{e_min}`. R-ADD, R-MUL and R-MATVEC propagate it like any other input error, and the operation's own local error is the `ftz` one. `[reasoned]`

Why the modes must be split: on x86-64 with FTZ and DAZ set, `a = 2^{−1060}` (subnormal) times `b = 2^{100}` gives 0 while `ab = 2^{−960}`, and `1.5·2^{−1023} + 1.5·2^{−1023}` gives 0 while the sum is the normal number `1.5·2^{−1022}`. With FTZ alone both are correct `[measured: the review's daz.c, re-run in this session on x86-64]`. Draft.2's flush rule gives `λ = 2^{−1022}` for both, too small by `2^{62}` for the product. With the input conversion, R-MUL gives `λ + |b̂|·2^{−1022} ≈ 2^{−922} ≥ 2^{−960}`, and R-ADD gives `3·2^{−1022} ≥ 1.5·2^{−1022}` `[computed: test_daz_counterexamples_binary64, which simulates DAZ exactly]`.

*Why `n` flushes suffice for the matrix-vector product under `ftz`.* A flush replaces a result below `2^{e_min}` by 0, an error below `2^{e_min}`, and an addition with a zero operand is exact. Claim: in any summation tree over `ℓ` products, at most `ℓ` operations flush, and at most `ℓ − 1` if the tree's result is nonzero. By induction: a product flushes at most once, and not at all if its result is nonzero. A node that flushes has two nonzero operands, so at most `1 + (ℓ₁ − 1) + (ℓ₂ − 1) < ℓ`. A node with a nonzero result did not flush and has a nonzero operand, so at most `(ℓ₁ − 1) + ℓ₂ = ℓ − 1`. Any other node has at most `ℓ₁ + ℓ₂ = ℓ`. Each flush error is later multiplied by at most `n − 1` factors `(1 + δ)`, `|δ| ≤ u`. A chain of `n` fused multiply-adds has `n` operations. `[reasoned]` The tests try sequential and pairwise trees, including inputs built to make partial sums flush `[computed: test_flush_modes_matvec, test_flush_modes_add_mul]`.

Sources:
- the standard model `fl(x op y) = (x op y)(1+δ) = (x op y)/(1+δ′)`, `|δ|, |δ′| ≤ u`, valid without underflow or overflow `[source: Higham ASNA 2nd ed. §2.2 eqs (2.4)–(2.5), read in the book's chapter]`;
- its underflow form `fl(x op y) = (x op y)(1+δ) + η`, with one of `δ, η` zero and `η = 0` for ± under gradual underflow `[source: ASNA eq (2.8); Boldo, Jeannerod, Melquiond, Muller 2023 §2.1 eqs (2.5a)–(2.6b)]`;
- the matrix-vector bound `fl(Ax) = (A + ΔA)x`, `|ΔA| ≤ γₙ|A|`, any order, no underflow `[source: ASNA §3.5, read via Higham & Mary 2019 §4.3 and Jeannerod & Rump 2013 §5]`.

The underflow terms (`n η (1 + γₙ)`, and the flush terms) are this spec's derivation from those models `[reasoned]`. Jeannerod & Rump (2013, Thm 4.2) sharpen `γₙ` to `nu` for all `n`, under round-to-nearest and no underflow `[source]`; an engine MAY use that constant instead. For binary64, `u = 2^{−53}` and `η = 2^{−1075}` (rounded up to `2^{−1074}` in BA64, §7). For a binary64 engine the multiply's `η` is subsumed by BA64 itself, because every bound BA64 computes is at least `nextUp(0) = 2^{−1074}`. For narrower formats it is not: in binary32, `2^{−75} · 3·2^{−76}` rounds to `2^{−149}` with error `2^{−151}`, far above `u|ŷ| = 2^{−173}` `[computed: test_r_mul_underflow_needs_eta_binary32]`. With every product of a length-`n` dot product underflowing by almost `η`, the error is about `nη`, so the tail cannot be shortened to `(n − 1)η` `[computed: test_matvec_tail_counts_every_product]`.

**R-CONVERT.** Re-encoding a value into another representation is an operation with `f = identity`, so its bound is `λ + (input bound)`.
- **Round-to-nearest into a binary format `t`:** `λᵢ = u_t |ŷᵢ| + η_t` with gradual underflow on the result. A converter that flushes tiny results (its subnormal mode is `ftz` or `ftz+daz`) gets `λᵢ = u_t |ŷᵢ| + 2^{e_min,t}`: a flushed result is 0 with an error below `2^{e_min,t}`. Under `ftz+daz` a subnormal input in its source format `s` is first read as 0, which is an R-CONVERT with `λ ≤ 2^{e_min,s}` before the conversion, as for arithmetic. Without the mode the rule fails: a flushing converter maps binary16 `2^{−15}` to 0, an error of `3.05·10^{−5}` against `u_t|ŷ| + η_t ≈ 2.98·10^{−8}`, and binary32 `2^{−127}` to 0, an error of `5.9·10^{−39}` against `7.0·10^{−46}` `[computed: test_convert_flush_modes]`. Either way, the rule holds **only if no overflow or saturation occurred.** For a format with infinities, a finite `ŷᵢ` shows that. For a format without infinity, or a saturating ("satfinite") conversion, a finite `ŷᵢ` shows nothing: the converter MUST check `|x̂ᵢ| < max_t + ulp_t(max_t)/2` on the value it converts, and an element that fails the check gets `λᵢ = +∞`. Below that threshold, round-to-nearest returns the nearest point of `t`'s grid, which is in range, and the standard model applies `[reasoned]`. Example: OCP FP8 E4M3 has no infinity and largest finite value 448 `[unverified: format values from the review; the OCP specification was not read in this session]`. A saturating conversion maps 1000 to 448, an error of 552 against `u_t·448 + η_t ≈ 28` `[computed: test_r_convert_saturation_e4m3]`.
- **Uniform quantization** with scale `s`, no clipping, `ŷᵢ = qᵢ s` with `qᵢ` an integer nearest `x̂ᵢ/s` (any tie rule):
  - if `qᵢ` is computed from the exact quotient (correctly rounded to an integer) and `qᵢ s` is exact, `λᵢ = s/2`;
  - if the quantizer computes `qᵢ = round(fl(x̂ᵢ/s))` in floating point with unit roundoff `u`, then `|fl(x̂ᵢ/s) − x̂ᵢ/s| ≤ u|x̂ᵢ/s| + η`, so `λᵢ = s/2 + s·u·|x̂ᵢ/s| + sη = s/2 + u|x̂ᵢ| + sη`;
  - if the dequantized value is itself rounded, `ŷᵢ = fl(qᵢ s)`, add `u|ŷᵢ| + η`.

  Example: `x̂ = −240.2064368806036`, `s = 0.460606782129633` in binary64 gives `q = round(fl(x̂/s)) = −522` and `|qs − x̂| = 0.5000000000000326·s > s/2` `[computed: test_quantizer_counterexample, test_quantizer_random]`.

Clipping makes `λ` unbounded on the clipped elements unless the producer bounds the clipped mass. `[reasoned]`

**Signed intervals (`abs.interval`; triage RC-11).** The rules below are the interval forms of R-ADD, R-MUL, R-MATVEC and R-CONVERT, stated per element. Write the input offsets as `a* = â + p` with `p ∈ [lo_a, hi_a]`, and `b* = b̂ + q` with `q ∈ [lo_b, hi_b]`. The local offset `f(x̂) − ŷ` lies in `[ℓ_lo, ℓ_hi]`. From a symmetric local error `λ` (the table above) this is `[−λ, λ]`; an engine model MAY state a one-sided one, for example for truncation. Every lower end is a BA64 lower bound and every upper end an upper bound (Rule 7.1 items 2 and 6).
- **R-ADD.I.** `y = a + b`: `y* − ŷ = (â + b̂ − ŷ) + p + q`, so the offset lies in `[(ℓ_lo + lo_a) + lo_b, (ℓ_hi + hi_a) + hi_b]`. Subtraction is R-ADD.I with the offsets of `−b`, which are `[−hi_b, −lo_b]`.
- **R-MUL.I.** `y = a · b`: `y* − ŷ = (âb̂ − ŷ) + g(p, q)` with `g(p, q) = â q + b̂ p + p q`. `g` is bilinear, so its extremes over the box are at the four corners. The offset lies in `[ℓ_lo + min_c g_c, ℓ_hi + max_c g_c]` over the corners `c ∈ {lo_a, hi_a} × {lo_b, hi_b}`, each corner evaluated as `((â·q) + (b̂·p)) + (p·q)`, rounded down for the lower end and up for the upper.
- **R-MATVEC.I.** `y = A x`, with `A* = Â + P`, `P_ij ∈ [Lo_ij, Hi_ij]`, and `x* = x̂ + q`: `(A*x*)ᵢ − ŷᵢ = ((Âx̂)ᵢ − ŷᵢ) + Σⱼ (Âᵢⱼ qⱼ + x̂ⱼ Pᵢⱼ + Pᵢⱼ qⱼ)`. Within row `i`, each `Pᵢⱼ` and `qⱼ` occurs in one term only, so the row's range is the sum of the terms' ranges, each term's range taken over its four corners as in R-MUL.I. Row `i`'s lower end is the sum `(…((ℓ_lo,ᵢ + loᵢ₁) + loᵢ₂) + …) + loᵢₙ`, with the local offset as its first term and each addition rounded down; the upper end is the same with `ℓ_hi,ᵢ` and `hiᵢⱼ`, each addition rounded up. It is not `ℓ + (Σⱼ loᵢⱼ)`: that reading gives other bits in 1,665 of 2,000 random rows `[computed: test_iv_matvec_row_order_is_pinned, which asserts more than 1,000]`, and the math review of draft.3 found 16,722 of 20,000 with its own script `[measured: ivmatvec_order.py, re-run in this session]`.
- **R-CONVERT.I.** `y = convert(x)`: `y* − ŷ = (x* − x̂) + (x̂ − ŷ)`. A converter holds both `x̂` and `ŷ`, so it MAY compute the local offset itself: `[lo_x + down(x̂ − ŷ), hi_x + up(x̂ − ŷ)]`. This needs no overflow or saturation hypothesis; E4M3's saturation of 1000 to 448 is enclosed exactly, as `552` within an interval narrower than `2^{−40}`. Without `x̂` the local offset is R-CONVERT's `[−λ, λ]`, with its hypotheses.

*Proofs.* Each identity is the R-ADD, R-MUL or R-MATVEC identity with signs kept; the rest is the range of a sum of independent terms, and the bilinearity of `g`. `[reasoned]` The rules are checked exactly with offsets at both ends of every input interval and inside it, on binary64 and binary16 engines, the latter simulated exactly with products that underflow `[computed: test_interval_add_mul_sound, test_interval_matvec_sound, test_interval_rules_binary16_engine, test_interval_convert]`. All four corners are needed: with `â = b̂ = 0` and `p, q ∈ [−1, 1]` the offset `pq` reaches `−1` at `(−1, 1)`, which the two diagonal corners miss. The interval can be much tighter than the symmetric rule: for `â = b̂ = 1` and `p, q ∈ [0, 1]` it is `[0, 3]`, attained at both ends, against R-MUL's `[−3, 3]` `[computed: test_interval_mul_needs_all_corners_and_is_tight]`. Two implementations agree bit for bit `[computed: test_two_ba64_implementations_agree_on_intervals]`.

### 6.3 Linear solve

The reference is `x*` with `A* x* = b*`. The engine used `Â`, `b̂` and returned `x̂`. Write `‖·‖` for a vector norm and its induced matrix norm. `ε_A ≥ ‖Â − A*‖` and `ε_b ≥ ‖b̂ − b*‖` are the input bounds, converted to these norms. `r = b̂ − Â x̂` is the exact residual of the computed solution against the data the engine actually used.

**Theorem 6.1 (a posteriori forward bound).** If `Â` is nonsingular and `‖Â⁻¹‖ ε_A < 1`, then `A*` is nonsingular and

```
‖x̂ − x*‖  ≤  ‖Â⁻¹‖ / (1 − ‖Â⁻¹‖ ε_A)  ·  ( ‖r‖ + ε_b + ε_A ‖x̂‖ ).
```

*Proof.*
1. `A*(x̂ − x*) = A*x̂ − b* = −r + (A* − Â) x̂ + (b̂ − b*)`.
2. Multiply by `A*⁻¹` and take norms: `‖x̂ − x*‖ ≤ ‖A*⁻¹‖ (‖r‖ + ε_A ‖x̂‖ + ε_b)`.
3. `A* = Â + (A* − Â)`, and by the perturbation lemma for the inverse (`‖Â⁻¹‖ ‖A* − Â‖ < 1`), `A*` is nonsingular with `‖A*⁻¹‖ ≤ ‖Â⁻¹‖/(1 − ‖Â⁻¹‖ ε_A)`. ∎

`[reasoned]`. The norm must be an induced (operator) norm, so that `‖I‖ = 1`; the perturbation lemma `‖(A+ΔA)⁻¹‖ ≤ ‖A⁻¹‖/(1 − ‖A⁻¹‖‖ΔA‖)` is stated for such norms `[source: Golub & Van Loan Lemma 2.3.3 (via secondary quotation); Bindel, CS 6210 notes, "Norms and Neumann series"]`. With exact inputs (`ε_A = ε_b = 0`) it reduces to the identity `x̂ − x = −A⁻¹ r` `[source: Carson & Higham 2018 §3, eqs (3.1)–(3.2b)]`.

The theorem uses only `x̂` and the data, never the method that produced `x̂`. A verifier can therefore apply it to any engine's output without trusting the engine. Every term matters: exact 1×1 cases attain the bound through the denominator (`‖Â⁻¹‖ε_A = 0.9`), through `ε_b`, and through `‖r‖`, and adversarial 2×2 cases with `‖Â⁻¹‖ε_A` up to 0.99 come within a factor 2 `[computed: test_theorem61_each_factor_attained, test_theorem61_adversarial_2x2]`.

Two quantities remain to be bounded.

**The residual.** `r` is not available; the computed residual `r̂ = fl(b̂ − Â x̂)` is. In binary arithmetic with unit roundoff `u_r`, `(n+1)u_r < 1` and no underflow, `|r̂ − r| ≤ γ_{n+1}(|b̂| + |Â||x̂|)`, evaluated in any order `[source: Carson & Higham 2017, p. A2837, before eq (2.3)]`. Underflow adds an absolute term. Under gradual underflow only the `n` products contribute one, at most `η` each, and each is later multiplied by at most `n` factors `(1 + δ)`. So, with no underflow hypothesis,

`|r̂ − r| ≤ γ_{n+1}(|b̂| + |Â||x̂|) + (n+1) η (1 + γ_{n+1})` and `‖r‖ ≤ ‖r̂‖ + γ_{n+1} ‖ |b̂| + |Â||x̂| ‖ + (n+1) η (1 + γ_{n+1})`

`[reasoned]`, from the models of §6.2; `n + 1` keeps one term to spare. The last term is needed. Eight products `2^{−500} · 2^{−575}(1 − 2^{−52})` each round to 0, so `r̂ = 0` while `‖r‖ ≈ 2^{−1072}`, and the bound without the term is at most `2^{−1073}` `[computed: test_residual_underflow_term_needed]`. Draft.2 stated a no-underflow hypothesis here while its reference added the term; the two now agree.

`r̂` is computed in RN, not with `up`, in Rule 7.1's canonical order. Computing it with `up` breaks the model: with `b = 1`, `a = x = 2^{−40}`, `up(1 − up(2^{−80})) = 1 + 2^{−52}`, so `|r̂ − r| > γ₂(|b| + |a||x|)` `[computed: test_literal_up_residual_breaks_bound]`.

The residual must be computed in a precision `u_r` small enough that the `γ_{n+1}` term does not swamp `‖r̂‖`. Otherwise it measures rounding, not the solution. That is why *verifier precision is a verifier-interface field* (audit B4).

**The inverse norm.** Theorem 6.1 needs an **upper** bound on `‖Â⁻¹‖`. There are two routes, with different derivations:

| Route | Bound on `‖Â⁻¹‖` | Cost | Derivation |
|---|---|---|---|
| Approximate inverse `R`, carried in the evidence, with `θ ≥ ‖I − RÂ‖`, `θ < 1`, computed in BA64 (below) | `‖R‖ / (1 − θ)` | O(n³) | `certified` |
| Condition estimator (Hager–Higham, LAPACK `xGECON`) given a factorization | estimate × safety factor | O(n²) | at most `modelled`: in exact arithmetic the estimator returns a *lower* bound on the true norm. It is usually within a factor 3, but families of matrices exist on which it underestimates by an arbitrarily large factor |

*Proof of the first row.* `RÂ = I − (I − RÂ)` with `‖I − RÂ‖ ≤ θ < 1` is invertible and `‖(RÂ)⁻¹‖ ≤ 1/(1 − θ)` by the Neumann series. So `R` is invertible and `Â⁻¹ = (RÂ)⁻¹ R`, giving `‖Â⁻¹‖ ≤ ‖R‖/(1−θ)`. ∎ `[reasoned]` The factor `1/(1 − θ)` matters: with a deliberately poor `R = 0.1·Â⁻¹`, `θ ≈ 0.9` and `‖R‖/(1 − θ)` is within `2^{−30}` relative of `‖Â⁻¹‖`, so dropping or halving the factor is unsound `[computed: test_inverse_bound_theta_near_one]`.

**`R` travels with the evidence.** `R` comes from some inverse routine, whose order and use of FMA are its own, so two checkers that each compute `R` get different bits and can reach different verdicts. A certified forward bound by this route MUST carry its `R` in the evidence, identified by a digest of its binary64 entries (the digest's encoding belongs to the exchange format), and every checker MUST use that `R`. `θ` is then computed per Rule 7.1, as an enclosure of each entry of `I − RÂ`: with `S⁺ᵢⱼ = Σₖ up(Rᵢₖ·Âₖⱼ)` and `S⁻ᵢⱼ = Σₖ down(Rᵢₖ·Âₖⱼ)` (canonical sums), the entry lies in `[down(δᵢⱼ − S⁺ᵢⱼ), up(δᵢⱼ − S⁻ᵢⱼ)]`, and `θ = maxᵢ Σⱼ max(|lo|, |hi|)`. `[reasoned]`

This is the standard verification method:
- Rump's Theorem 10.2 gives the sharper direct form `‖Â⁻¹b̂ − x̂‖ ≤ ‖R(b̂ − Âx̂)‖/(1 − ‖I − RÂ‖)`. Its Algorithm 4.1 computes `RÂ − I` with downward and upward rounding to obtain a rigorous `θ` `[source: Rump, Acta Numerica 2010, §4 Thm 4.2, §10.3 Thm 10.2 eq (10.9)]`. A verifier MAY use the sharper form for exact inputs.
- The estimator's properties are in Higham & Tisseur (2000, §1 and §3) and the LAPACK `dlacn2.f`/`dgecon.f` sources. In floating point even the lower-bound property is not guaranteed, because the estimator works on the computed factors `[source; the floating-point caveat is reasoned]`.
- LAPACK's own forward-error output (`FERR` in `xGERFS`) is documented as "an estimated upper bound", for this reason `[source: dgerfs.f]`. The most widely used forward-error "bound" in numerical software is therefore *modelled*, not certified, in this spec's terms.

**Theorem 6.2 (backward error is cheap).** The normwise backward error of `x̂` with respect to the data used,

`η(x̂) = min{ ε : (Â + ΔA) x̂ = b̂ + Δb, ‖ΔA‖ ≤ ε‖Â‖, ‖Δb‖ ≤ ε‖b̂‖ }`,

equals `‖r‖ / (‖Â‖ ‖x̂‖ + ‖b̂‖)` for any vector norm and its subordinate matrix norm. This is the Rigal–Gaches theorem with tolerances `E = Â`, `f = b̂`. Some sources use `E = |Â|`, which agrees for the 1-, ∞- and Frobenius norms but not for the 2-norm `[source: Higham 1994 survey Thm 2.1; ASNA Thm 7.1 per Carson & Higham 2018 §2]`. It costs O(n²): the residual, plus `‖Â‖₁` or `‖Â‖_∞`, computable as BA64 lower bounds (down-rounded column or row sums, Rule 7.1). They are not exact in binary64: `1 + 2^{−60}` is not a binary64 number `[computed: test_norm_bounds_directed]`. The bound is tight when the residual dominates its rounding terms, and the minimum is attained by the rank-one perturbation `ΔA = (‖Â‖/D) r zᵀ`, `Δb = −(‖b̂‖/D) r`, with `D = ‖Â‖‖x̂‖ + ‖b̂‖` and `z` dual to `x̂` `[computed, ∞-norm, exact: test_backward_error_tight_and_attained]`.

A residual check therefore yields a **certified backward** bound in O(n²). The **forward** error that the requirement contract calls accuracy needs `‖Â⁻¹‖` in addition, and that bound is certified only at O(n³), or merely modelled at O(n²). This is limit L4 (`architecture/limits-register/proposals/`).

Whether this cost gap is inherent is an open question. A published lower bound, under assumptions not yet checked here, suggests that it may be. According to its abstract, Demmel, Diament and Malajovich show, under technical assumptions in the bit-complexity RAM model over rational or algebraic numbers, that computing even a *coarse* error bound for the solution of a *triangular* system costs at least as much as testing whether the product of two matrices is zero, a problem conjectured to be as hard as matrix multiplication `[source: Found. Comput. Math. 1 (2001) 101–125, abstract only; theorems not read]`. Because the theorems were not read, nothing in this specification rests on the result. Its assumptions are the routes that stay open:
- the model: bit complexity over exact rational or algebraic numbers, not floating point at a fixed precision;
- the problem class and the bound's form: triangular systems, and what the theorems call a coarse bound;
- the kind of algorithm: whether the result also covers randomized certification, a bound that holds with a stated failure probability as `prob.*` allows, at O(n²), is not known from the abstract;
- the conjecture that testing whether a matrix product is zero is as hard as multiplying.

This is limit L7. It stays an open question, not a mathematical result, until the theorems are read (triage RC-17).

HPL-MxP, the doc's precedent for mixed-precision cooperation, accepts a run on a **backward**-error test: `‖Ax − b‖_∞ / ((‖A‖_∞‖x‖_∞ + ‖b‖_∞) · n · ε) < 16`, computed in binary64 `[source: Dongarra & Luszczek, arXiv:2509.19618, p. 3; reference code]`.

**Backward bounds and uncertain inputs.** Suppose `x̂` satisfies `(Â + ΔA) x̂ = b̂ + Δb` with `‖ΔA‖ ≤ η‖Â‖` and `‖Δb‖ ≤ η‖b̂‖`. Then it also exactly solves `(A* + ΔA*) x̂ = b* + Δb*` with

`‖ΔA*‖ ≤ η‖Â‖ + ε_A` and `‖Δb*‖ ≤ η‖b̂‖ + ε_b`.

Proof: `ΔA* = Â + ΔA − A*`, `Δb* = b̂ + Δb − b*`. `[reasoned]` This is the backward-sense composition rule. A `sense = backward` bound therefore states two **absolute** magnitudes `(ε_A, ε_b)` relative to the *reference* problem: `x̂` exactly solves `(A* + ΔA)x̂ = b* + Δb` with `‖ΔA‖ ≤ ε_A` and `‖Δb‖ ≤ ε_b`. The exchange format encodes exactly these two numbers (`eca.xf` §6.4). Relative forms need `‖A*‖` and `‖b*‖`, which the value alone does not carry.

**From backward to forward.** If `ε ‖A⁻¹‖ ‖A‖ < 1`, a backward error `ε` (relative to `‖A‖` and `‖b‖`) gives

`‖x̂ − x‖/‖x‖ ≤ ε/(1 − ε κ(A)) · (‖A⁻¹‖‖b‖/‖x‖ + κ(A))`, with `κ(A) = ‖A‖‖A⁻¹‖`.

Since `‖b‖ ≤ ‖A‖‖x‖`, this is at most `2εκ(A)/(1 − εκ(A))`. So, to first order, forward error ≤ 2κ·backward error `[source: Higham 1994 survey Thm 2.2 (ASNA Thm 7.2), with E = A, f = b and a subordinate norm]`. Either way, forward accuracy needs `‖A⁻¹‖`.

### 6.4 Iterative refinement (informative)

When a low-precision engine's solution seeds a higher-precision refinement (the first hybrid), the known guarantees are as follows `[source: Carson & Higham 2018, Cor. 3.3, §7, Table 7.1, §8 eqs (8.4)–(8.6), Table 8.1; Higham & Mary 2022, Thm 7.1; Amestoy et al. 2024 (five-precision GMRES-IR), §3.3]`.
- **Refinement with LU factors computed at unit roundoff `u_f`** converges when `3n u_f ‖|A⁻¹||L̂||Û|‖_∞ ≪ 1`. For a stable factorization that is roughly `κ(A) u_f ≪ 1`, for example `κ ≪ 2000` with fp16 factors. The condition is sufficient, not necessary.
- **The limiting forward error** is about `u + 4p·cond(A, x)·u_r`. It depends on the working and residual precisions, not on `u_f`; `u_f` affects only how fast refinement gets there.
- **GMRES-based refinement** uses the low-precision factors as a preconditioner, with residuals at `u_r = u²`. Its forward-error analysis allows `κ_∞(A)` up to about `min(u^{−1/2} u_f^{−1}, u^{−1})`, up to constants. A later analysis by the same group corrects an over-optimistic backward-error assumption in the 2018 paper, so its Table 8.1 footnote should not be relied on.

This is limit L5. It bounds which seeds are useful; it is not a composition rule, because Theorem 6.1 bounds the final iterate a posteriori whatever path produced it. An analog engine does not produce LU factors. Whether its output can play the preconditioner's role is exactly what the first hybrid should measure, against the no-seed baseline.

### 6.5 Probabilistic and distributional inputs

**R-PROB (union rule).** Suppose each input `k` satisfies `prob(εₖ, δₖ, joint)` and the local error satisfies `prob(λ, δ_λ, joint)`. Apply the deterministic rule to the `ε`'s and `λ`. The result holds with probability at least `1 − (Σₖ δₖ + δ_λ)`, scope `joint`.

Proof: on the intersection of the input and local events, the deterministic rule's hypotheses hold. Boole's inequality bounds the probability of the complement. No independence is needed. `[reasoned]` Derivation follows Rule 4.1. Inputs in scope `each` are first converted with C7b. The union bound is attained when the failure events are disjoint `[computed: test_r_prob_union_exact]`.

**R-PROB-IND (independence; opt-in, licensed).** If the input and local failure events are independent, the bound is `1 − Πₖ(1 − δₖ)·(1 − δ_λ)` instead. This rule, and the cross-value case of R-MOMENTS, are the only places where this document uses independence across values. It is allowed only under an independence licence (Rule 6.4), and its derivation is capped as Rule 6.4 says. For disjoint rather than independent events the formula is wrong: `δ = (1/20, 1/30, 1/40)` gives probability `107/120 ≈ 0.8917` against the claimed `0.8954` `[computed: test_r_prob_ind_needs_independence]`. The rule is rarely worth the cost: for small `δ` it differs from the union rule only at second order.

**Rule 6.4 (independence licence; D-formal-29; triage RC-11).** An independence rule (R-PROB-IND, the cross-value case of R-MOMENTS, and any later rule that multiplies probabilities or adds variances across values) MAY be applied only if both hold:
1. the **noise-source sets** of every factor the rule combines are pairwise disjoint, and none is `ANY`. The factors are the inputs, and also the local error whenever the rule combines it as independent (R-PROB-IND's factor `(1 − δ_λ)`; root-sum-square of the local error in R-MOMENTS). The local error's set is the operation's own sources;
2. a **named statistical model** of the joint noise of all those factors justifies independence, the local error's included, for example separate banks whose noise was measured jointly and found uncorrelated, with no shared supply or temperature domain. The model is named in the result's provenance and carries its own evidence and derivation.

Without the local error's set in item 1, an input produced earlier by the bank whose noise is the local error passes: with disjoint failure events of probability `1/10` each, the probability that one fails is `1/5`, and R-PROB-IND gives `0.19` `[computed: test_src_includes_own_and_local_sources]`. Disjoint sets are necessary, not sufficient: an unlisted common cause still correlates (D-formal-29). Two readings with disjoint sets but an unlisted shared supply can be the same noise, so `sd(x₁ + x₂) = 2` while the independent rule gives `√2` `[computed: test_disjoint_src_not_sufficient]`. The result's derivation is at most the model's: `measured` if the model is measured (measurement-log evidence of the joint noise), otherwise at most `modelled`. It is never `certified`.

A value's **noise-source set** names the engine instances, banks, seeds, calibration epochs and shared environments (supply, temperature domain) that its error can depend on. An operation's result carries the union of **the operation's own sources** (the engine instance, bank, seed and calibration epoch that produced it, and their shared environment) and its inputs' sets. Two outputs of one bank computed from exact inputs therefore both name the bank. With the inputs' union alone they would carry disjoint, empty sets, and the cross-value rule would give `sd(e₁ + e₂) ≤ √2` for shared noise whose true sd is 2 `[computed: test_src_includes_own_and_local_sources, test_src_union]`. A set larger than the cap the exchange format states becomes `ANY`, which meets every set, and a missing set, the operation's own included, reads as `ANY`. This is wp1's `src` field, with the operation's own sources made explicit `[source: wp1 uncertainty proposal, origin/ws/wp1 architecture/proposals/2026-11-30-wp1-uncertainty-framework.md §3.1, §3.3]`.

**Who writes provenance.** A producer writes some provenance fields about its own output: the operation, its inputs, the seed it used and the seed's commitment (Rule 3.1). It cannot vouch for two of them. Its noise-source set counts only as far as the party that applies the licence (a consumer or the coordinator) can derive it from what that party can check: the engine instance from the descriptor and the channel it came from, the bank and epoch from the descriptor, the seed from the seed service's log. A set a producer asserts about itself and no one can check is a claim, like a self-declared derivation (Rule 4.4). The timing of a seed commitment counts only as Rule 3.1 says.

The default rules need no licence and are sound under any dependence. wp1's example 4 is the case they exist for: readings from one bank share common-mode noise, with pairwise correlation `1/10`. The independent rule gives the mean of 100 readings an sd of `0.100`; the truth is `√0.109 ≈ 0.330`; Minkowski (R-MOMENTS' default) gives `1`, loose but sound. Every reading names the bank in its noise-source set, so the licence refuses the independent rule `[source: wp1 proposal §3.8, example 4; computed, exactly: test_common_mode_correlation_example4, also exhaustively for 4 readings]`.

**Concentration belongs in local error models, not in composition.**
- **Probabilistic rounding analysis.** Under the model that every rounding error `δ` is an independent random variable with mean zero (Model 2.1), `Π(1+δᵢ)^{±1} = 1 + θ̃ₙ` with `|θ̃ₙ| ≤ γ̃ₙ(λ) = exp(λ√n u + nu²/(1−u)) − 1` with probability at least `P(λ) = 1 − 2exp(−λ²(1−u)²/2)`. For a matrix-vector product the bound `|ΔA| ≤ γ̃ₙ(λ)|A|` holds for all `m` rows with probability at least `1 − mn(1 − P(λ))`, a union bound like R-PROB `[source: Higham & Mary, SIAM J. Sci. Comput. 41(5) 2019, Model 2.1, Thm 2.4, Thm 3.3]`. The bound grows like `√n u`, not `n u`.
- **Analog engines.** Their averaging behaves the same way.

These are *local error models* (engine descriptor), with derivation at most `modelled`. **Stochastic rounding** comes closest to guaranteeing the hypothesis. With mode-1 stochastic rounding, and absent underflow and overflow, the errors are mean-independent by construction. The same kind of bound then holds with `u` replaced by `2u` and no independence *assumption* about the data `[source: Connolly, Higham & Mary, SIAM J. Sci. Comput. 43(1) 2021, §4, Lemma 4.5, Thm 4.6]`. But its hypotheses cannot be checked at run time for a value, which `certified` requires (§4):
- the rounding's random bits must be independent of the data and of each other, which a pseudo-random generator or hardware with few random bits does not provide, and no run-time test can show;
- no underflow may occur, and nothing checks that;
- with a fixed seed the computation is deterministic, so the stated probability ranges over nothing (§3).

A probabilistic bound from stochastic rounding therefore has derivation at most `modelled`. Draft.2 said it could be `certified`; that was wrong. The route back to `certified` is open issue O8. `[reasoned]`

**R-MOMENTS (linear operations only).** Let `y = Σⱼ cⱼ xⱼ` with exact coefficients `cⱼ`. This covers addition, scaling and matrix-vector products with an *exact* matrix. Each uncertain input has `dist.moments(μⱼ, σⱼ)`; an exact input has `μⱼ = σⱼ = 0`. The local error `λ = ŷ − Σⱼ cⱼ x̂ⱼ` satisfies `|λ| ≤ L` for **every** outcome (below). Then:
- `|E[e_y]| ≤ Σⱼ |cⱼ| μⱼ + L`;
- `sd(e_y) ≤ Σⱼ |cⱼ| σⱼ + L`, always (standard deviation is a seminorm: Minkowski);
- `sd(e_y) ≤ (Σⱼ (|cⱼ| σⱼ)²)^{1/2} + L` if the inherited errors `eⱼ` are pairwise uncorrelated. Within one value, `corr = independent` provides that. Across values it needs an independence licence (Rule 6.4: disjoint noise-source sets and a named model), and the result is capped as Rule 6.4 says;
- the local error combines with the inherited one by Minkowski, as above. Root-sum-square, `(sd_inh² + L²)^{1/2}`, is allowed only if the local error is justified independent of the inherited error, and is capped at `modelled`.

**The result has `corr = any`.** A linear map makes independent inputs correlated: `y = Cx` with `C = [[1, 1], [1, 1]]` gives `y₁ = y₂`. If `y` were labelled `independent`, a second R-MOMENTS for `z = y₁ + y₂` would give `sd(z) ≤ 2`, while the truth is `2√2 ≈ 2.83` `[computed: test_r_moments_output_corr_any]`. A producer MAY state `corr = independent` only with a proof, for example `yᵢ = cᵢ xᵢ` with exact `cᵢ`, no local error, and `x` with `corr = independent`. The family is `any` unless the producer asserts joint Gaussianity, which caps the result at `modelled`.

**The local error needs a bound that holds for every outcome.** `λ` depends on the outcome `ω` through `ŷ`. A bound computed from the realized value, such as `u|ŷ|`, bounds `λ` for that outcome only; it bounds neither `E[λ]` nor `sd(λ)`. Two sound recipes:
1. A deterministic `L ≥ sup_ω |λ(ω)|`: for example the local-error rule of §6.2 evaluated at a-priori magnitude bounds (the engine's declared full-scale range) instead of the realized values. Then `|E[λ]| ≤ L` and `sd(λ) ≤ (E[λ²])^{1/2} ≤ L`, which is why `L` enters both lines above.
2. `λ` supplied as `dist.moments` by the engine's error model, with its own derivation, and combined as one more input (Minkowski unless independence is justified).

*Proof.* `e_y = Σⱼ cⱼ eⱼ + λ`. The mean bound is linearity plus `|E[λ]| ≤ L`. Minkowski's inequality in `L²` gives `sd(Σ Xⱼ) ≤ Σ sd(Xⱼ)`; for pairwise uncorrelated `Xⱼ`, `Var(Σ Xⱼ) = Σ Var(Xⱼ)`. ∎ `[reasoned]` The rule is checked exactly on finite probability spaces, with correlated and independent inputs and with a local error that moves with the inherited one (root-sum-square then fails) `[computed: test_r_moments_exact_discrete, test_r_moments_local_error_minkowski]`.

For non-linear operations (multiply, solve) and inputs with uncertain matrices, convert `dist.moments` to `prob` with C9, then use R-PROB.

### 6.6 Mixed kinds and the result kind

Inputs of different kinds are brought to a common kind before a rule applies:
- states first: Rule 3.3 decides which output elements are present with data, and only those inputs reach a rule;
- `exact`, `abs` and `rel` go to `abs` (C1, C5a); if any of them is `abs.interval`, all go to `abs.interval` instead (C11a, after C5a for `rel`), and the interval rules of §6.2 apply;
- if any input is `prob.*`, all go to `prob.abs`, scope `joint` (C6, C7b; `abs.interval` through C11b);
- `dist.moments` goes to `prob` (C9) unless every uncertain input is `dist.moments`, the others are exact, and the operation is linear (R-MOMENTS);
- categorical inputs follow §6.8;
- a `dist.tv` input (a sampler's output) admits only R-SAMPLE-POST: a map applied to that one sample, deterministic or with randomness independent of the sampler's. Any other operation on it, or on several samples, gives `unknown` (O1);
- any `unknown` input makes the output elements that depend on it `unknown` (for a value-wide `unknown`, every element).

The chain of conversions is part of the result's provenance, so a consumer can see why a bound is loose.

### 6.7 The dependency problem, and why verification resets the chain

Propagating element bounds through long chains overestimates, because it treats every occurrence of an input as independent. Interval arithmetic has the same problem. Its inclusion principle guarantees that the natural interval extension encloses the range, but "much overestimation may occur", for example `x − x` gets a non-zero width `[source: Rump 2010 §5.5 eqs (5.16)–(5.17), attributing the principle to Sunaga and Moore; IEEE P1788 FTIA]`.

The architectural answer is not a cleverer propagation rule. A verifier can replace a propagated bound at any point with an a-posteriori one (Theorem 6.1 for a solve), computed from the value alone.

**Rule 6.3 (conjunction).** Let two bounds `B₁` and `B₂` hold for the same value, converted to a common form (same `G`, `ν` and mode). Then, per kind:
- `exact`, `abs`, `rel`: their granule-wise minimum holds, with derivation `min(der₁, der₂)`;
- `abs.interval`: their granule-wise intersection `[max(lo₁, lo₂), min(hi₁, hi₂)]` holds, with derivation `min(der₁, der₂)`. If the intersection is empty for some granule, at least one of the two bounds is false, through a fault or a defect: the consumer MUST NOT use either and SHOULD report the inconsistency `[computed: test_interval_conversions_and_conjunction]`;
- `prob.abs`, `prob.rel`: their granule-wise minimum holds with `δ = δ₁ + δ₂`, scope `joint` (a bound in scope `each` is first converted with C7b), derivation `min(der₁, der₂)`. Proof: on the intersection of the two events both bounds hold, so the minimum does; Boole's inequality bounds the complement `[reasoned]`. The sum is needed: two granules whose failure events are disjoint, each of probability `1/10`, give `B₁ = prob.abs((0, +∞), 1/10)` and `B₂ = prob.abs((+∞, 0), 1/10)`, whose minimum `(0, 0)` holds with probability exactly `4/5`, not `9/10` `[computed: test_rule63_prob_needs_delta_sum]`.

Choosing one of `B₁`, `B₂` after seeing both (their values or their bounds) is a selection, not a conjunction. R-SELECT (§8) applies, and gives the same `δ₁ + δ₂`.

A coordinator MAY therefore keep the tighter of a propagated and a verified bound, and SHOULD prefer whichever satisfies the requirement at the higher derivation. For probabilistic bounds, either choice is a selection and is accounted by R-SELECT. Charging only a fresh check's `δ`, and not the `δ`s of the engines whose candidates it checked, is valid only under a policy declared before the run that every probabilistic commit rests only on fresh checks whose randomness is independent of everything the selection used (`eca.spec.adaptive` Corollary 2.7.2; its proposal P-UNC-7). `[reasoned]`

### 6.8 Categorical values, decisions and samplers (triage RC-6)

The same split as §6.1 works without arithmetic. For an operation on categorical values (Definitions 1.6, 1.7), the local event is "the engine's output differs from the reference emulation's output on the inputs it received", and the propagated event is "an input differs from its reference".

**R-CAT.** Let `y = f(x)`. Each input `k` satisfies `P[x̂ₖ ≠ x*ₖ] ≤ δₖ` (a `prob.abs` bound with `ε = 0`, scope `joint`), and the engine satisfies `P[ŷ ≠ Ref_f(x̂)] ≤ δ_f`. Then `P[ŷ ≠ y*] ≤ Σₖ δₖ + δ_f`, scope `joint`, with derivation by Rule 4.1. *Proof.* If every `x̂ₖ = x*ₖ` and `ŷ = Ref_f(x̂)`, then `ŷ = Ref_f(x*) = y*`. Boole's inequality bounds the complement. ∎ `[reasoned]` No independence is needed, and the sum is attained when the events are disjoint, so neither term may be dropped `[computed: test_categorical_union_tight]`. An `exact` input contributes 0. For example, a rules-based Tier 1 decision whose emulation is the rule table is `exact` in this sense: it is the action the table prescribes, which says nothing about whether the action is right (wp1 proposal §4 says the same). Its effective derivation is `certified` only once the operation and its emulation are registered (Definition 1.7). Until `eca.engine` registers them, the operation is an `x-<vendor>.` operation and the decision's `eff` is `claimed` (Definition 4.3).

**R-THRESHOLD (a decision from a real value).** `y = [x ≥ t]`, with `|x̂ − x*| ≤ α` and `t` a binary64 number. Comparison is exact in IEEE 754, so the engine's decision `ŷ = [x̂ ≥ t]` has no local error. The decision equals the reference decision `[x* ≥ t]` if `down(x̂ − α) ≥ t` (then `x* ≥ t`) or `up(x̂ + α) < t` (then `x* < t`): the output's bound is then `ε = 0`. Otherwise no statement is made (`ε = +∞`). With a `prob` input the same holds with the input's `δ` (R-PROB).
- At `x̂ + α = t` nothing can be certified: `x* = t` is within `α` and decides the other way.
- At `x̂ − α = t` the exact rule would certify, but BA64's `down` goes one ULP below an exact result (Rule 7.1), so it does not. That is sound and one ULP conservative.
- The directed rounding is needed: with `x̂ = 1 + 2^{−52}`, `α = 2^{−52} + 2^{−80}` and `t = 1`, `RN(x̂ − α) = 1 ≥ t`, while `x̂ − α = 1 − 2^{−80} < t`, so a rule rounded to nearest would certify a wrong decision `[computed: test_threshold_margin, also exhaustive on a grid]`.

**R-CHOOSE (non-strict).** `y = c ? a : b`, elementwise or for the whole value, where the condition `c` is categorical with `P[ĉ ≠ c*] ≤ δ_c` (`δ_c = 0` if `c` is exact). The output element takes the operand used, its data and its magnitude. If the bounds are probabilistic, the output's `δ` is `(δ_c + δ_a) + δ_b`, fixed before the run; for one condition on the whole value, `δ_c + max(δ_a, δ_b)` suffices. *Proof.* On the event `ĉ = c*`, the output's reference is the used operand's reference, so its error is that operand's error. Boole's inequality adds the condition's failure. ∎ `[reasoned]` The condition's `δ` cannot be dropped: if `c` is wrong with probability `1/10` and `b` is far from `a*`, the output fails with probability exactly `1/10` `[computed: test_choose_needs_condition_delta]`. States follow Rule 3.3: the condition is strict, and only the operand used counts.

**R-SAMPLE-POST (post-processing a sample).** If a sampler's output has `dist.tv(ε)`, then for any map `K` applied to the sample, deterministic or with randomness independent of the sampler's, `TV(K Q, K P*) ≤ TV(Q, P*) ≤ ε`. So the post-processed output has `dist.tv(ε)` against the post-processed target. And for every event `A`, `|Q(A) − P*(A)| ≤ ε`, with equality for `A = {Q > P*}`. So any acceptance test on the sample accepts with a probability within `ε` of what the ideal sampler would give. *Proof.* For an event `A` of the output, `(KQ)(A) − (KP*)(A) = ∫ h d(Q − P*)` with `h(y) = K(y, A) ∈ [0, 1]`. Such an integral is at most `(Q − P*)(B)` for `B = {Q > P*}` (take `h = 1` on `B` and 0 elsewhere), and `(Q − P*)(B) = TV(Q, P*)`. The same with `1 − h` bounds the other sign. ∎ `[reasoned; computed, exactly on random finite distributions: test_tv_events_and_post_processing]`

What stays open (O1, narrowed): composing several samplers, whose joint distribution needs an independence licence (Rule 6.4); inputs that are not exact, which need a continuity bound of `P*` in its inputs; distances other than total variation (Wasserstein, for real-valued samples); and how to establish a `dist.tv` bound by testing, with a stated sample size.

---

## 7. Bound arithmetic (normative)

Bounds are only useful if every computation of a bound errs upward. Two conforming implementations must also reach the same verdict on the same inputs.

**Rule 7.1 (BA64).** A bound magnitude MUST be computed as an upper bound of the exact real formula. Wherever this specification or a contract defines a computed bound or a satisfaction check, it MUST be evaluated under the bound-arithmetic profile **`bound_arith = "ba64"` (profile 1)**, defined by the items below. Contracts name the profile by this identifier.

1. **Operations.** IEEE 754 binary64, each operation computed as follows. `RN` is round-to-nearest-even.
   - For an upper bound: `up(x ∘ y) = nextUp(RN(x ∘ y))` for `∘ ∈ {+, −, ×, ÷}`, and `up(√x) = nextUp(RN(√x))`.
   - For a lower bound: `down(x ∘ y) = nextDown(RN(x ∘ y))`, and `down(√x) = nextDown(RN(√x))`, with `x < 0` read as 0 (a lower bound of a non-negative quantity).
2. **Direction.** Each subexpression is rounded in the direction that keeps the whole an upper (or lower) bound: terms of a sum and non-negative factors of a product in the same direction as the whole, a subtrahend or a divisor in the opposite direction. A value enters as itself: it is exact. In `abs.interval` (§6.2) the lower end is a lower bound and the upper end an upper bound, of signed quantities: every term and every product (of exact numbers: values and input ends) is rounded in its end's direction, which is sound for either sign.
3. **Canonical evaluation order.** Every formula is evaluated as follows.
   - As written in this specification: parentheses first; `×` and `÷` before `+` and `−`; operators of equal precedence associate to the left, so `a + b + c` is `(a + b) + c` and `a·b·c` is `(a·b)·c`.
   - A sum `Σᵢ₌₁ⁿ tᵢ` is `(…((t₁ + t₂) + t₃) + …) + tₙ`, in increasing index order. Its first term enters unchanged; the empty sum is 0.
   - A matrix-vector product `(Mv)ᵢ = Σⱼ Mᵢⱼ vⱼ` is evaluated row by row in increasing `i`, each row a sum as above; a matrix product `(MN)ᵢⱼ = Σₖ Mᵢₖ Nₖⱼ` likewise. Matrix expressions are evaluated entrywise, and `|M|` is exact.
   - A scalar factor of a matrix-vector expression multiplies the finished product: `γₙ |Â||x̂|` is `γₙ · (|Â||x̂|)ᵢ`.
   - Norms: `max(z)` is exact; `l1(z) = Σᵢ |zᵢ|`; `l2(z) = (Σᵢ zᵢ·zᵢ)^{1/2}`; `‖M‖_∞ = maxᵢ Σⱼ |Mᵢⱼ|`; a Frobenius norm takes the entries in row-major order.
   - Over a granule (a norm, C4b, `ν(v̂_g)`, C11c) the elements are taken in row-major order of their indices (Definition 2.1).
   - Sums this specification defines over other index sets: R-SELECT's `Δ` over attempts in launch order (attempts launched together in the order fixed before the run); `δ_defect` over lineages in increasing bytewise order of their names (Definition 8.5); R-PROB's `δ`s with the inputs' in input order, then the local error's; a row of R-MATVEC.I with the local offset first.
   - No fused multiply-add, no extended precision, no reassociation, no other transformation. A compiler setting that permits any of these is non-conforming.
4. **Quantities that are not bounds.** The computed residual `r̂` is computed in `RN`, not with `up` or `down`, in canonical order: `r̂ᵢ = b̂ᵢ − (Σⱼ Âᵢⱼ x̂ⱼ)`, the dot product first, no FMA. In the enclosure of `I − RÂ` (§6.3) each product `Rᵢₖ·Âₖⱼ` is computed in `RN` and enters as its `up` and `down`. The approximate inverse `R` is not computed by a checker; it travels in the evidence (§6.3).
5. **Constants.** A constant `c` that is not a binary64 number enters as `RU(c)`, the least binary64 `≥ c`, in an upper bound, and as `RD(c)`, the greatest binary64 `≤ c`, in a lower bound. This is a conversion, not an operation, so item 1's `nextUp` does not apply. Integers up to `2⁵³` and powers of two in range are exact. `η = 2^{−1075}` enters as `2^{−1074}`; `erfc(k/√2)` enters as `E_k` (§5).
6. **Non-finite intermediates.** In an upper-bound computation every factor of a product is a non-negative magnitude: the absolute value of a value, a constant, or an upper bound. A zero factor is therefore exact, and `0·(+∞)` is 0 before rounding (so `up(0·(+∞)) = nextUp(0)`, as for any product with an exact zero factor). Any other NaN in an upper-bound computation is `+∞`. A NaN in a lower-bound computation makes the rule inapplicable. A satisfaction check compares as `bound ≤ threshold`, so a NaN never satisfies it. Example: R-MUL with `b̂ = b* = 0` exactly and `α = +∞` gave NaN in draft.2; it now gives a finite bound, and the true error is 0 `[computed: test_nan_conventions]`. In `abs.interval`, factors can be negative: a product with an exact zero factor (a value, a constant, or an end equal to 0) is 0 whatever the other factor, a lower end that comes out NaN is `−∞`, and an upper end that comes out NaN is `+∞`. An infinite end makes no statement on its side, so this is sound, and no NaN reaches an interval `[computed: test_interval_infinite_ends]`.
7. **Floating-point mode.** BA64 requires round-to-nearest-even and gradual underflow on inputs and outputs: no flush-to-zero, no denormals-are-zero. A conforming checker MUST verify its floating-point mode at start-up, with probe operations whose results differ under each forbidden mode, and MUST NOT compute bounds if the check fails. The reference's probes are `FP_PROBES` in `uncertainty/reference.py`; on an exact simulator, each forbidden mode (FTZ, DAZ, FTZ+DAZ, rounding up, down or toward zero) fails at least one `[computed: test_fp_probes_detect_each_forbidden_mode]`.

**Soundness.** Under item 7, `nextUp(RN(z)) ≥ z` for every real `z` that does not overflow. If `RN(z) ≥ z` this is immediate. Otherwise `RN(z)` is the lower neighbour of `z` in the binary64 grid, which includes the subnormals, and `nextUp` of it is the upper neighbour. `[reasoned]` Without gradual underflow this fails: under FTZ, `up(1.5·2^{−1022} − 2^{−1022})` is `nextUp(0) = 2^{−1074}`, while the exact value is `2^{−1023}` `[measured: the review's ftz.c, re-run in this session on x86-64; computed: test_ba64_needs_gradual_underflow]`.

**Determinism.** Two conforming implementations given the same inputs, including the same `R` for the inverse-norm route, compute the same bits and so reach the same verdict. This rests on two facts. The canonical order fixes every operation and its operands. IEEE 754 requires `+`, `−`, `×`, `÷` and `√` to be correctly rounded `[unverified: the correct-rounding clause of IEEE 754 was not re-read in this session; the rounding-direction attributes of §4.3 were (IEEE 754-2008 §4.3.1–4.3.3)]`. Two implementations here agree bit for bit: `reference.py` on hardware binary64, and an independent re-implementation in exact rational arithmetic in the tests `[computed: test_two_ba64_implementations_agree]`. The conformance vectors pin the bits for other implementations `[computed: uncertainty/vectors.json, test_conformance_vectors]`. They do not yet cover the orders and directions the answer to the draft.3 reviews pinned (R-SELECT's and `δ_defect`'s sums, R-PROB, C4b, the `l2` and Frobenius norms, C11d, R-CONVERT.I and the evidence threshold). Those are pinned for now by an exact-rational oracle and exact soundness tests in the tests `[computed: test_order_is_pinned_selection_and_norms, test_evidence_threshold_is_down_one_minus_rho, test_interval_to_moments_sigma_rounded_up, test_c4b_l2_upper_bound_exact, test_interval_convert_inexact_offset]`; adding them to `vectors.json` is open. Where the inputs to a check are not all fixed, for example a verifier that computes its own `R`, every bound is still sound, but two checkers' verdicts may differ.

Draft.2 said "operations in the order written", which is undefined for sums and matrix notation, and its own reference did not follow it. R-MUL's association changed the bits in 49,237 of 100,000 random cases, and one of them flips a verdict; the residual bound's bits differed across evaluation orders in 2,000 of 2,000 random solves `[measured: the review's determinism.py, re-run in the triage]`. The verdict-flipping case is vector V16 `[computed: test_r_mul_canonical_order_review_example]`.

**Rounding is one ULP looser than necessary, on purpose.** `nextUp(RN(z))` is sometimes one ULP above the tightest upward rounding `RU(z)`. Implementations with hardware directed rounding MUST still use the formula above, because a check that compares a bound against a threshold must give the same verdict everywhere.

**Overflow** to `+∞` in an upper bound is sound (it makes no statement). A lower bound that is needed positive (a denominator) and is not MUST make the rule inapplicable, never silently wrong `[computed: test_overflow]`.

**Rule 7.2 (encoding bound magnitudes).** When a magnitude is stored in a narrower format (exchange format §6.4), it MUST be rounded toward `+∞`: to `RU(m)`, the least value of the narrower format that is ≥ `m`. This is a conversion of an existing number, not a computed bound, so Rule 7.1's `nextUp(RN(·))` does not apply, and two encoders produce the same bytes.

---

## 8. Accuracy and reliability

The doc borrows two definitions from Chisel: "accuracy is how far a result is from the exact one, and reliability is the probability that a result is acceptably accurate". Made precise:

**Definition 8.1 (acceptance predicate).** An *accuracy specification* `a = (mode, ν, G, ε)` with `mode ∈ {abs, rel}` defines

`Acc_a(v̂) :⇔ ∀g ∈ G: ν(e_g) ≤ ε_g` (`abs`), or `≤ ε_g · ν(v*_g)` (`rel`).

`Acc_a(v̂)` is false if any element of `v̂` is not present with data (`absent`, `invalid` or withheld, §3): a result with a missing element is not acceptably accurate. For a categorical value, `e` is the discrete metric (Definition 1.6).

**Definition 8.2 (accuracy of a result).** The accuracy of `v̂` under `(mode, ν, G)` is the smallest `ε` for which `Acc` holds: the actual error. It is not observable in general, because `v*` is unknown. A bound is an upper estimate of it.

**Definition 8.3 (reliability).** Let `M` be the machine's procedure for request `q` and `ω` its internal randomness: engine noise, random numbers (unseeded, or seeds drawn and committed under Rule 3.1), scheduling, transient faults. The reliability of `M` on `q` with respect to `a` is

`Rel(M, q, a) = P_ω[ Acc_a(M(q; ω)) ]`.

**Definition 8.4 (the requirement holds).** A requirement (`a`, reliability `ρ`) *holds* for `M` on `q` iff `Rel(M, q, a) ≥ ρ`.

This is a property of the procedure on one input, not of a single output. A single output is simply accurate or not.

**Definition 8.5 (evidence that it holds).** Suppose a committed result `v̂` carries a bound `B` with effective derivation `d = eff(B)` (Definition 4.3), produced by a procedure that may have launched several attempts (R-SELECT). `B` is *evidence* for (`a`, `ρ`) at level `d` when three things hold:
- **Complete.** Every element of `v̂` is present with data (Definition 3.2). Otherwise `Acc_a(v̂)` is false whatever `B` says (Definition 8.1), and the result is not evidence: the outcome is `UNMET`, and no waiver applies (Rule 8.7). Without this condition a value with one withheld or absent element passes the other two, because its bound covers only its present elements (Rule 3.4), while it fails `Acc_a` with probability 1 `[computed: test_evidence_needs_complete_value]`.
- **Accurate enough.** `B` implies, through §5's conversions, `prob(ε', δ_B, joint)` in the requirement's mode, `ν` and `G`, with `ε'_g ≤ ε_g` for every `g`.
- **Reliable enough.** `(δ' + δ_fault) + δ_defect ≤ down(1 − ρ)`, evaluated in BA64 (Rule 7.1). The left side is an upper bound, added left to right. The right side is `down(1 − ρ) = nextDown(RN(1 − ρ))`, one ULP below `RN(1 − ρ)` even when `1 − ρ` is exact `[computed: test_evidence_threshold_is_down_one_minus_rho]`. Here:
  - `δ'` is the failure probability R-SELECT assigns to the committed result. With one attempt it is `δ_B` plus that attempt's per-use defect charges; it is 0 only in R-SELECT item 4's case;
  - `δ_fault` is the coordinator's bound on the probability of an undetected fault anywhere in the procedure that produced the result;
  - **`δ_defect`** is the sum of the `design` allowances of the defect allowance below. The `per-use` allowances are not in it: R-SELECT charges them inside `δ'`, at every use.

**The defect allowance** (triage RC-18; D-formal-31; `eca.spec.adaptive` Rule A-9 items 4–6). A design defect in an implementation lineage can let a false bound or a false verdict pass. Every **eligible lineage** `L` has an allowance `δ_defect(L)`. The eligible lineages are those whose bound or verdict the committed bound may rest on, transitively through provenance:
- the lineage that computed `B`;
- each lineage that computed a bound that `B` was propagated from, and so on back through the inputs. A bound that a verifier re-established a posteriori rests on the verifier's lineage and on the inputs that bound uses: none for exact inputs, `Â` and `b̂` for Theorem 6.1 (§6.7) `[computed: test_defect_lineages_through_provenance]`;
- each verifier lineage the procedure may consult: a check that may accept a candidate, an attestation that may raise `eff(B)`.

When the lineage a commit rests on depends on the run, every lineage the procedure may use counts, as declared in its plan. Charging only the lineages actually rested on is invalid then (`eca.spec.adaptive` Proposition 2.15, the eligible set). A defect in anything `L` depends on (its algorithm, libraries, compiler, hardware, specification) counts as a defect in `L`. Two lineages can share such a dependency (D-ref-impl-01). The sums below are union bounds, so they stay valid when lineages share a dependency, and they need no independence between lineages.

Each allowance names the event it bounds, in one of two forms. `eca.spec.adaptive` Rule A-9 item 4 names the same two forms and calls the first `per-check` for verifier lineages.
- **`per-use`** `m_L`: for every use of `L` (one bound it computes, one check it runs), the probability that a defect lets that use pass a false bound or verdict, given everything the procedure observed before the use, is at most `m_L`. It is charged at **every** use, inside the charge of the attempt the use belongs to (R-SELECT item 1). Mutation testing justifies only this form: a held-out sample of mutants, drawn after the lineage is frozen, gives an upper confidence bound on a miss rate per use (`eca.spec.adaptive` Rule A-9 item 6).
- **`design`** `δ_L`: the probability of one event fixed before the run, "`L` has a defect that can falsify its bounds or verdicts", is at most `δ_L`. It is charged once, in `δ_defect`, however many of `L`'s bounds or verdicts the commit uses. It needs its own argument that every way a defect can make `L` pass a false result is that one event, for example a formally verified checker whose proof assumptions are named and carry their own derivation. A per-use rate does not supply it.

Counting a per-use rate once is unsound under retry. A producer lineage that emits a false, narrow, `certified` bound on 1 use in 64, and otherwise a correct bound too wide to pass, is retried until a bound passes. Counted once, `1/64` passes Definition 8.5 at `1 − ρ = 1/64 + 2^{−30}`, while the commit is wrong with probability `1 − (63/64)^N`: 0.270 after 20 attempts and 0.545 after 50. Charged per use, the first attempt uses up the budget `[computed: test_defect_allowance_per_use_under_retry]`. A verifier that misses each wrong candidate with probability `1/100`, retried 20 times, lets a wrong result through with probability 0.182 against `1/100` counted once (the consistency review's case, and `eca.spec.adaptive` SIM-9; same test).

Every allowance MUST carry documented justification and name its form. Neither has a default, and a value of 0 needs cited evidence like any other value (D-formal-31). `δ_defect` is the canonical BA64 sum of the design allowances, over lineages in increasing bytewise order of their names `[reasoned; computed: test_delta_defect_justified_and_counted, test_order_is_pinned_selection_and_norms]`.

**What the allowances assume.** A design defect is fixed for a given build, so neither form is a frequency over `ω` for a fixed build. Both are assumptions about a probability space that also contains the pre-run component, that is which build, with which defects, as the justification models it (`eca.spec.adaptive` Definition 1.1). Like `δ_fault`, their justification is open (O5).
- A `per-use` allowance must hold for every use, given what the procedure observed before it, including earlier attempts on the same request that were rejected. A rate averaged over requests or over a population of mutants supplies that only under the model that transfers it to this request. For mutants that model is the coupling between mutants and real faults, which caps such evidence at `modelled` (`eca.spec.adaptive` Rule A-9 item 6); for calibration see O12. A defect that fires on some requests every time is, on those requests, a certainty that no per-request bound covers.
- Both also assume that the engines' errors are not concentrated in a lineage's blind spots (`eca.spec.adaptive` Proposition 2.15, hypothesis (H-pre)). That is an independence claim between engines and lineages, and like every independence claim it needs evidence (Rule 6.4).

The coordinator protocol's draft.4 counts the allowance once per lineage (its §1.3), and only for verifier lineages. This definition counts the producing lineages too, through provenance, because §3's Faults paragraph puts defects in the producing code under this allowance; and it charges a per-use allowance at every use. Counting more only adds terms to a union bound, so it is never less sound. The coordinator's next draft should count the same way `[source: coordinator-protocol.md 1.0.0-draft.4 §1.3, read 2026-12-02]`.

**Rule R-SELECT (selection).** A procedure *selects* when it launches attempts and commits at most one of their candidates using their values or bounds. An *attempt* is a request for a result with a bound: an engine run, a retry, a recovery after a detected fault, an alternative engine, the fallback, an alternative bound on one value, or a randomized check. Examples of selection: retry until a bound satisfies the requirement; best-of-K; a race that commits the first candidate to arrive; keeping the tighter of two bounds (Rule 6.3); the coordinator's engine-step, check and commit loop. This rule follows `eca.spec.adaptive` Definition 1.3 and Theorem 2.3, and adopts its proposal P-UNC-8.
1. **Charged at launch.** Number the attempts in launch order; attempts launched together are numbered in an order fixed before the run. Attempt `i` is charged `δᵢ` when it is **launched**, whatever then happens to it: it returns a candidate, crashes, times out or is cancelled, or its candidate is discarded or never examined. A re-run is a new attempt. `δᵢ` is the sum of two parts:
   - the failure probability of the bound attempt `i` would return, **after conversion to the requirement's form** (scope `joint`, the requirement's `G` and `ν`): the `δ_B` it would carry in Definition 8.5. For a `prob` bound in scope `each` over `|G|` granules this is C7b's `|G|·δ`, not the stated per-granule `δ` `[computed: test_select_delta_after_conversion_scope_each]`. It is 0 for a deterministic bound with effective derivation `certified` (item 4);
   - the `per-use` defect allowance `m_L` of each use the attempt involves: the lineage that computes its bound, and each check run on its candidate. A check launched after the candidate returns adds its `m_L` at its own launch.

   If the committed bound is probabilistic, or its own charge is not 0, its `δ'` is `Δ = Σᵢ δᵢ` over every attempt launched up to the commit, committed or not. `Δ` is a canonical BA64 sum in launch order (Rule 7.1).
2. **Validity of each `δᵢ`.** `δᵢ` MUST be fixed before attempt `i` is launched. Attempt `i`'s bound MUST hold with probability `≥ 1 − δ_B,i` conditionally on everything the procedure observed before launching it, and each per-use allowance likewise (`eca.spec.adaptive` Definition 1.6(a)). That needs fresh randomness for each attempt: a new noise realization, or a seed that is drawn independently of earlier attempts and verdicts, committed before the attempt (Rule 3.1) and unpredictable to the procedure. Attempts launched together meet this when each has its own fresh randomness, since nothing is observed between their launches. Alternatively, a plan fixed before the run that fixes every attempt's engine, input, settings and time needs only `P[Fᵢ] ≤ δᵢ` for each attempt (`eca.spec.adaptive` Definition 1.6(b), Theorem 2.3(c)). A replay that restores the random-number state meets neither. A `δ` calibrated over a population of inputs is not conditionally valid when one input is retried (`eca.spec.adaptive` Definition 1.6(a); D-formal-39).
3. **No forgetting.** A procedure MUST NOT reset `Δ` within one request. If no candidate meets Definition 8.5 with the accumulated `Δ`, it commits a deterministic fallback, or no result.
4. **Deterministic bounds.** If the committed bound is deterministic, has effective derivation `certified`, and has a charge of its own of 0 (no `per-use` allowance on a lineage it rests on), its `δ'` is 0: selection cannot make a bound fail that is proved for every outcome. So selection among such bounds costs nothing. A deterministic bound whose effective derivation is `measured` or `modelled` holds only to the extent that this execution resembles the measured ones or meets the model (§4). When it is the only attempt launched, nothing was chosen, and its `δ'` is 0 at that derivation. When a procedure chooses among several attempts by their values or bounds, it picks exactly the executions that resemble the measured ones least, so the exemption does not apply. Such a bound is then charged as a probabilistic attempt, with `δ_B` an upper bound, supplied with its evidence, on its probability of failing for one execution. Without such a `δ_B` it is not evidence when a selecting procedure commits it. Example: an engine's error exceeds its measured bound `abs(2)` with probability `1/100`, which a calibration with no failure in 100 runs bounds only by about `3/100`. Best of `K` by largest output commits the exceedance with probability `1 − 0.99^K`, which is 0.096 for `K = 10`, while draft.3 gave `δ' = 0` `[computed: test_select_measured_deterministic_winners_curse, test_select_deterministic_commit]`.

**Why.** Per-candidate `δ` is unsound under selection. The review's experiment, re-run with a fixed seed (NumPy 2.5.3, `default_rng(5)`), gives these rates, with 95% Wilson intervals:
- one attempt's 95% t-interval (5 samples) covers the true mean in 0.9504 [0.9495, 0.9514] of 200,000 attempts;
- retrying until the half-width is at most 0.5 commits intervals that cover it in only 0.6121 [0.6016, 0.6224] of the 8,411 accepted attempts;
- the committed result misses the requirement `|error| ≤ 0.5` in 0.2691 [0.2597, 0.2786] of them, against a claimed 0.05;
- under R-SELECT, with 99% intervals and at most 5 attempts before an exact fallback, the committed result misses in 0.0081 [0.0077, 0.0085] of 200,000 requests.

The test computes all four from the same draws, and asserts the conclusions drawn here: the first interval contains 0.95, the second lies below 0.65, the third above 0.25, and the fourth below 0.01 `[measured: test_select_retry_monte_carlo]`.

Exactly: let each attempt be accurate with a wide bound (probability 99/100) or wrong with a narrow one (1/100), so `δ = 0.01` is valid per attempt. Retrying up to 50 times commits a wrong result with probability `1 − 0.99⁵⁰ ≈ 0.395`. Under R-SELECT, `ρ = 0.95` admits at most 5 attempts before a deterministic fallback, and the probability is `1 − 0.99⁵ ≈ 0.049 ≤ 0.05` `[computed: test_select_retry_exact_two_point_engine]`.

Charging on receipt is unsound too. Draft.3 numbered candidates "in the order examined", that is as they arrived. Take two engines launched together, each wrong with probability `1/16` independently, where a wrong run finishes first and its narrow bound passes. Committing the first to arrive is wrong with probability `31/256`, while the one candidate examined was charged `1/16`. Charged at launch, the two cost `1/8 ≥ 31/256`. With five engines at `δ = 1/100` the probability is 0.0490, against a charge on receipt of 0.01 `[computed: test_select_race_charged_at_launch]`.

**Proposition 8.6.** Suppose that every result a procedure `M` can commit for `q` carries evidence for (`a`, `ρ`) (Definition 8.5). Suppose `δ'` is assigned by R-SELECT over every attempt launched (selection and recovery after a detected fault included, and the per-use defect allowances charged at every use), and `D = 1 − ρ − δ_fault − δ_defect` is fixed before the run. Suppose the assumptions behind `d`, behind `δ_fault` and behind the defect allowances hold, and so does R-SELECT item 2's validity condition. Then `P[M commits a result that fails Acc_a] ≤ 1 − ρ`. If `M` always commits a result (for example, a deterministic fallback is always available), the requirement holds (Definition 8.4).

*Proof.* Let `C` be the committed candidate, if any. Let `U` be the event of an undetected fault anywhere in the procedure, so `P[U] ≤ δ_fault`. Let `X` be the event that some eligible lineage with a `design` allowance has the defect it bounds, so `P[X] ≤ δ_defect` by Boole's inequality. Take the charges of all launched attempts, each per-use charge as its own item, as one sequence in launch order, `k = 1, 2, …`. Item `k` has a charge `cₖ` fixed at its launch and a failure event `Eₖ`. For an attempt's bound, `Eₖ` is "the attempt ran without fault, and its bound, converted to the requirement's form, fails"; it is empty for a `certified` deterministic bound. For a use of `L`, `Eₖ` is "a defect let this use pass a false bound or verdict". By R-SELECT item 2, `P[Eₖ | everything observed before launch k] ≤ cₖ`. Let `Λₖ = Σ_{j≤k} cⱼ`.

Suppose `C` is committed and fails `Acc_a`. By the first condition of Definition 8.5, every element of `C` is present with data. Outside `U`, `X` and the events `Eₖ` of every use, the checks are correct and every bound the commit rests on was computed correctly. Outside `C`'s own bound event as well, `B` holds in the requirement's form. By the second condition, `ν(e_g) ≤ ε'_g ≤ ε_g` for every `g`, and with every element present that is `Acc_a`, a contradiction. So the commit lies in `U ∪ X ∪ ⋃ₖ Eₖ`.
- If `C`'s own charge is 0 (R-SELECT item 4), `C`'s bound event is empty (for a `measured` or `modelled` bound, the only attempt launched, under the assumption behind `d`) and no use it rests on has a per-use event, so the commit lies in `U ∪ X`.
- Otherwise the commit was allowed only if `Λ ≤ D` at the commit, where `Λ` is the charge of everything launched so far. `Λ` does not decrease, so every `k` launched before the commit has `Λₖ ≤ D`. Hence the commit lies in `U ∪ X ∪ ⋃ₖ (Eₖ ∩ {k launched} ∩ {Λₖ ≤ D})`.

`{k launched}` and `Λₖ` are determined before launch `k`. So `P[⋃ₖ (Eₖ ∩ {k launched} ∩ {Λₖ ≤ D})] ≤ E[Σ_{k launched, Λₖ ≤ D} cₖ]`. The indices with `Λₖ ≤ D` form an initial segment, whose charges add up to at most `D`. So `P[commit ∧ ¬Acc_a] ≤ δ_fault + δ_defect + D = 1 − ρ`. ∎ `[reasoned; this is eca.spec.adaptive Theorem 2.3(a) with its Lemma 2.2, and Proposition 2.15 for the design events]` Under a fixed plan the same bound follows from `P[Eₖ] ≤ cₖ` and Boole's inequality over the plan (Theorem 2.3(c)). The allowance is needed: a certified bound (`δ' = 0`) checked by a lineage with a design defect of probability `1/50` passes Definition 8.5 at `ρ = 0.99` without it, while the committed result is inaccurate with probability `1/50` `[computed: test_defect_allowance_needed]`.

Draft.2's proof equated "no undetected fault" with "fault-free" and bounded the committed result by its own `δ`. A detected fault followed by recovery yields output from a different, selected execution, and selection on probabilistic bounds is exactly what invalidates a per-candidate `δ`. The proof above treats detect-then-recover as part of the selection. Two limits remain:
- the statement is about committing an inaccurate result. If `M` can return no result, `P[¬Acc_a | commit]` can exceed `1 − ρ`: `δ'` is not that conditional probability (`eca.spec.adaptive` P-UNC-3);
- `δ'` depends on the run. It is valid for one comparison against a threshold fixed before the run, as here. What a run-dependent `δ'` means on its own (the p-form), and how several compose, is `eca.spec.adaptive`'s (Theorem 2.3(b), Theorem 2.5; O9). The coordinator protocol's draft.4 gives the same argument for its accounting.

**Rule 8.7 (ρ = 1 and waivers; D-formal-31; triage RC-18).** Evidence needs `(δ' + δ_fault) + δ_defect ≤ down(1 − ρ)`. At `ρ = 1` the right side is `down(0) = −2^{−1074}` and the left side is at least `nextUp(0)`, so in BA64 `ρ = 1` is never met, even if all three were 0 `[computed: test_delta_defect_justified_and_counted]`. In exact arithmetic it would need all three to be 0, each with cited evidence. A deterministic `certified` bound has `δ' = 0`, but `δ_fault` and the defect allowances have no zero default, and no evidence this specification knows of establishes either as 0: a finite test or mutation campaign bounds a rate from above by a positive number `[reasoned]`. A named owner waiver accepts residual risk:
- the outcome is then `WAIVED`, never `REQUIREMENT_MET`;
- the waiver names the owner's decision and the residual risk it accepts, and it applies only if the shortfall `((δ' + δ_fault) + δ_defect) − down(1 − ρ)`, as a BA64 upper bound, is at most that residual;
- a waiver cannot turn an uncertain reliability claim into certainty, and it does not apply to a value that is not complete (Definition 8.5, first condition), which fails `Acc_a` for certain.

The three outcomes `REQUIREMENT_MET`, `WAIVED` and `UNMET` belong to the requirement contract. `eca.req` draft.1 has none of them; its draft.2 is to implement this rule. The reference implements it, with the completeness condition `[computed: test_delta_defect_justified_and_counted, test_evidence_needs_complete_value]`. This follows the owner's decision D-formal-31, which replaced the triage's first resolution of RC-18 ("ρ = 1 only with a named owner waiver").

The requirement contract's satisfaction predicate is Definition 8.5, computed under §7, with `eff(B)` (Rule 4.4) and the accumulated `δ'` that the coordinator reports. Definition 8.4 is what it approximates. The gap between them is exactly the trust placed in derivations, and audit B6 says to manage that gap with verifiers and the measurement log.

**Relation to Chisel and Rely** `[source: Misailovic et al., OOPSLA 2014, §1.2, §6.1; Carbin, Misailovic, Rinard, OOPSLA 2013, §1.5]`.
- Rely defines the reliability of a variable as "the probability that its value in an unreliable execution of the program is the same as that in a fully reliable execution": exact equality.
- Chisel's combined specification `⟨d, r·R(…)⟩` gives `d`, "a maximum acceptable difference between the approximate and exact result values" (the maximum absolute elementwise difference), and `r`, "the probability that the kernel computes a value within d of the exact value". With `r = 1` it is a pure accuracy specification; with `d = 0` a pure reliability specification. Its factor `R(…)` carries the inputs' reliability.

The doc's two definitions are Chisel's combined form. Definitions 8.1–8.4 generalize it in three ways:
- norms other than the maximum, relative mode and granularity;
- the inputs' uncertainty is carried by the end-to-end reference (Definition 1.2) instead of a multiplicative input factor;
- the fault probability and the defect allowance are counted explicitly (Definition 8.5).

Rely's notion is the one Definition 1.7 uses for operations without exact semantics: the reference is the fully reliable execution (the designated reference emulation), outputs are compared by equality, and `prob.abs` with `ε = 0` is Rely's reliability. R-CAT (§6.8) composes such bounds by a union bound, which needs no independence. How Rely itself composes reliabilities was not re-read for this draft.

---

## 9. Open issues

| # | Issue | Why it is open |
|---|---|---|
| O1 | Samplers (narrowed in draft.3 part 2) | Definition 1.8 gives samplers a distributional reference and `dist.tv` a meaning, and R-SAMPLE-POST covers post-processing. Still open: composing several samplers (their joint distribution needs Rule 6.4's licence); inputs that are not exact (a continuity bound of `P*` in its inputs); other distances (Wasserstein for real-valued samples); establishing a `dist.tv` bound by testing, with a stated sample size |
| O2 | Complex values | Norms and R-MUL extend directly; the encoding does not yet |
| O3 | Componentwise backward error (Oettli–Prager) | Better than normwise for sparse and badly scaled problems; needs a structure field (`E`, `f`) |
| O4 | Asymmetric enclosures `[lo, hi]` | Deterministic ones are now kind `abs.interval` (draft.3 part 2, from wp1). Still open: a probabilistic asymmetric kind, and intervals for the linear solve (Theorem 6.1 is normwise) |
| O5 | Fault-rate accounting (`δ_fault`) and the defect allowance (`δ_defect`) | Which component computes them, from which evidence (limits L1, L3). For `δ_fault`, owner decision D04(c) supplies the evidence route: faults injected independently of the hypervisor, including faults that do not trap, so that detection coverage is measured by an injector the system under test does not control `[source: D04]`. For the defect allowances, D-formal-31 requires documented justification and names mutation-testing evidence as the proposed route; that evidence supports only a `per-use` allowance (Definition 8.5), and its transfer from mutants to real faults is itself a modelling assumption |
| O6 | Correlation across values | v1 never assumes it, except R-PROB-IND and the cross-value case of R-MOMENTS, which are opt-in and allowed only under Rule 6.4's licence (disjoint noise-source sets and a named model, D-formal-29), capped at `modelled` or at a measured model's `measured`. A joint bound over several values would be tighter for some hybrids |
| O7 | Quantile summaries in `dist.*` | Reserved. More robust than moments for heavy-tailed analog noise |
| O8 | A route back to `certified` for stochastic rounding (§6.5), and for seeded bounds (Rule 3.1); whether seeded `measured` bounds are capped | For stochastic rounding it would need all of: an audited randomness source; a per-request seed committed before the run; a checked no-underflow condition, or an added underflow term; and a stated number of random bits, with the bias it implies added to `u`. For seeded bounds, the two documents disagree: `eca.spec.adaptive` Definition 1.5 caps every bound that rests on PRF-derived seeds at `modelled`, `measured` included, citing this specification's §6.5 and O8; Rule 3.1 caps only `certified`, because a `measured` derivation's evidence was gathered over the generator's actual output. The owner decides which; `eca.spec.adaptive` Q10 asks only about `certified` |
| O9 | Statistically valid guarantees under adaptive execution: repeated attempts, result selection, optional stopping, and composing run-dependent `δ`s | The owner's direction (triage §8, D-formal-34): this is foundational to ECA, not only a correction. `eca.spec.adaptive` draft.2 treats it: the launched attempt as the unit (adopted here in R-SELECT), the budget, ledger (p-form) and fixed-plan forms of the union bound (its Theorem 2.3), composition of run-dependent `δ`s (Theorem 2.5), pre-run events over the eligible set (Proposition 2.15), and confidence sequences for optional stopping. It says it closes this issue for the cases it treats; this specification refers to it for them and does not restate them. Still open here: an `anytime` parameter on `prob.*` (its proposal P-UNC-5, §10.8) |
| O10 | Located physical state (draft.3 part 2) | Definition 1.5 covers a holder that keeps a fixed digital datum, which a digest can name before readout. A holder whose readout is itself random (an analog or quantum state read by measurement) is outside v1: its readout would be the value-producing operation, with the readout's randomness in the probability space, and no digest exists before it (RC-5; the limits register files analog-to-digital conversion as an engineering constraint) |
| O11 | Commit and transaction status of values (triage RC-23) | Values carry no commit status (speculative, shadow, committed, aborted) and no generation or transaction id. D12 (a universal commitment mechanism, under investigation), D13(5) (one transactional framework) and the doc's shadow stage ("compared but not committed") need consumers to tell these apart. Related: `absent` is the state of an output inside an open transaction (wp1 proposal §7), and a refused value's dependents cannot commit (D-formal-28 item 2, Rule 3.5). The exchange format's draft.3 plans a must-understand COMMIT child pending wp1's effect-commitment work; its meaning belongs here once that work settles |
| O12 | Population guarantees for learned decisions (calibration) | wp1's calibration route (its §3.6) gives a frequency over a distribution of inputs, against ground truth. This specification's `prob` is over the procedure's randomness for one input (§3), against the reference (Definition 1.7). A calibrated `δ` is therefore not a `prob` bound here. It needs its own kind or a `scope` parameter (`eca.spec.adaptive` P-UNC-4), with the input distribution named and its evidence, and requirements that accept it; out-of-distribution inputs void it. Under retries a calibrated bin is not conditionally valid for the retried input, so its `δ` cannot be charged per attempt as R-SELECT item 2 requires. The owner decided that Tier 1 confidence must account for adaptive selection and accumulated failure allowances, and that formal settles the method with wp1 (D-formal-39) `[source: architecture/decisions/D-formal-39-tier1-confidence-under-retries.md]` |
| O13 | Results that depend on a calibration epoch that 246 suspends or invalidates (D-formal-32 item 3) | Which values depend on an epoch (through provenance, noise-source sets and lineage), what happens to them (suspended, read as `unknown`, re-verified), and how revalidation restores them, without a system-wide stop. wp1's reading (bounds of `measured` or `modelled` derivation whose noise-source set names the drifted bank read as `unknown` until a new profile is declared) is one candidate; it is not adopted yet. It shares a mechanism with D-formal-28 item 2 |
| O14 | A reference where a full emulation is infeasible (Definition 1.7) | The doc's "small-scale emulator plus the engine's descriptor" gives a reference only at the scale emulated. Beyond it an operation without exact semantics has no reference in this specification's sense, and its outputs' bounds are `unknown`. A route might be a reference defined by the descriptor's behavioural model with a `modelled` derivation, or a sampled comparison at small scale with a stated extrapolation; neither is defined yet |

---

## 10. Reconciliation with wp1's proposal (triage RC-11)

The wp1 session wrote a proposal for one uncertainty representation and one set of propagation rules, under owner decision D13 item 4 ("formal uncertainty representation and propagation"; status "proposals approved, adoption pending") `[source: D13]`. It was committed before this document's draft.1. Decision D15 makes the repository the shared source of truth and asks for coordination through shared repository documents `[source: D15]`; this section is that coordination. The owner then decided, in D-formal-29 (the triage's F-D7), that this document's kinds become the single contract and absorb wp1's interval (as `abs.interval`), `invalid`, `absent`, `src` and U-1; that wp1's `stddev` satisfies no accuracy requirement until a named procedure converts it; and that disjoint noise-source sets are necessary but not sufficient for independence `[source: D-formal-29]`. wp1 checks this section (D-formal-29, consequences).

Every kind, field and rule of the proposal is mapped below, from its §3.1–§3.8, §4, §7 and §10 `[source: wp1 proposal, origin/ws/wp1 architecture/proposals/2026-11-30-wp1-uncertainty-framework.md, read in this session]`. *Adopted*: same meaning. *Adopted with change*: the change and its reason are given. *Not adopted*: the reason is given.

### 10.1 Kinds (wp1 §3.1)

| wp1 kind | Here | Status | Reason |
|---|---|---|---|
| `exact` | `exact` | adopted | same claim |
| `interval.abs` `lo`, `hi`: `lo ≤ x ≤ hi` | `abs.interval`, as offsets. For a scalar, `lo_off = down(lo − x̂)`, `hi_off = up(hi − x̂)`; back, `x̂ + lo_off` rounded down and `x̂ + hi_off` rounded up. For a granule `g` of several elements with common ends `lo`, `hi`, `lo_off_g = minᵢ down(lo − x̂ᵢ)` and `hi_off_g = maxᵢ up(hi − x̂ᵢ)` over `i ∈ g` (the hull, as in C11c) | adopted with change | Offsets keep the magnitudes small next to the value, so the rules mirror R-ADD, R-MUL and R-MATVEC (§6.2). Granularity is a field of every wp1 bound; here it applies to the offsets as to any kind (Definition 2.1). Only a record whose claim is wp1's "lo ≤ x ≤ hi, always" maps here. The measurement log also uses `interval.abs` for summaries: 27 of formal's own records, M-formal-0014 to M-formal-0040, give the interquartile range of repeated timings under that kind, which does not enclose the true value and is not this kind `[source: evidence/measurement-log/formal.jsonl, read 2026-12-02]` |
| `interval.rel` `r`: `|x − x̂| ≤ r|x̂|` | not a kind: it is `abs` with `εᵢ = up(r·|x̂ᵢ|)` | adopted with change | One relative kind, `rel`, relative to the reference as the doc's accuracy is. The two convert: wp1's `r` gives `rel(r/(1 − r))` for `r < 1`, since `|e| ≤ r|x̂| ≤ r(|v*| + |e|)`; `rel(ε)` gives wp1's form with `ε/(1 − ε)` (C5a) `[reasoned]` |
| `prob` `eps`, `delta`, `dist` | `prob.abs`, with granularity, norm and scope. wp1's `delta` is stated per bound, so a wp1 bound over several granules (`value` or `block(k)` granularity on a tensor) maps to scope `each`; one granule (a scalar, or `tensor`) gives `joint` and `each` alike | adopted with change | `dist` is not a field of the bound: a distributional assumption is named in provenance and caps the derivation at `modelled` (Rule 4.1). `dist = none` is the plain case. Because the scope is `each`, C7b (`\|G\|·δ`) applies before coarsening, a conjunction or a requirement in scope `joint` |
| `stddev` `value`, `n`, `of`, `dist` | not a bound kind | not adopted as a bound (D-formal-29) | A sample standard deviation estimates `σ`; it does not bound it, and it says nothing about bias. With two draws of a fair ±1, the sample sd is 0 with probability 1/2, and Chebyshev with `σ = 0` then claims `ε = 0` for an error that is always 1 `[computed: test_stddev_is_not_a_bound]`. A named procedure that supplies a bias bound and a factor on `σ`, with evidence, converts it to `dist.moments`, capped at `modelled`, and is named in provenance. `stddev` stays useful as measurement-log evidence |
| `unknown` (optional reason code) | `unknown` | adopted | The reason code is informative: no rule depends on it |
| `invalid` (optional reason code) | value state `invalid` (Definition 3.2) | adopted with change | A state of an element or slot, not a bound kind (wp1 §3.2 says so too), and per slot. Reason codes as for `unknown` |
| `absent` (optional reason code) | value state `absent` | adopted with change | as for `invalid` |
| non-numeric values: `exact`, `prob` with `eps = 0`, `unknown`, `invalid`, `absent` | categorical values (Definition 1.6), `prob.abs` with `ε = 0` | adopted with change | Their reference is now defined: the designated reference emulation, compared by equality (Definition 1.7) |
| — | `rel`, `dist.moments`, `dist.tv`, `sense = backward` | — | kinds wp1 does not have |

### 10.2 Fields on every bound (wp1 §3.1)

| wp1 field | Here | Status | Reason |
|---|---|---|---|
| `derivation`; a missing one reads as `claimed` | §4, with `eff(B)` (Definition 4.3) | adopted with change | `eff(B)` caps what a producer asserts by its descriptor, and only a valid attestation raises it. A missing derivation reads as `claimed`, in Rule 3.5's direction |
| `granularity` `value`, `block(k)`, `tensor` | `element`, `block(b₁, …, b_r)`, `tensor` | adopted with change | A block is a tile shape per axis; `value` is `element`. Defaults are the exchange format's (an economy question) |
| `norm` `abs`, `max`, `l1`, `l2`, `fro` | `max`, `l1`, `l2` | adopted with change | `abs` on a scalar is `max`; `fro` is `l2` on a matrix granule (Definition 2.2) |
| `src` | noise-source set (Rule 6.4) | adopted with change (D-formal-29) | The necessary licence for every independence rule, not a sufficient one: a named statistical model is also needed. Union for results, a size cap giving `ANY`, and a missing set reading as `ANY`: adopted |
| `evidence` | measurement-log record IDs of a `measured` derivation (§4) | adopted | same |

### 10.3 Rules and order (wp1 §3.2)

| wp1 rule | Here | Status | Reason |
|---|---|---|---|
| U-1: one bound per value; an unknown kind or version reads as `unknown`, never `exact` | Rule 3.5 | adopted with change | Reading as `unknown` is adopted, at value level (triage RC-1, RC-3). "One bound per value" is not: a value may carry a propagated and a verified bound, combined by Rule 6.3 or chosen under R-SELECT (§6.7). Data the reader cannot read is `invalid` for that reader (D-formal-28) |
| U-2: mixing degrades to the greatest common weaker kind | §6.6, through §5 | adopted | `prob` with `stddev` gives `unknown` in wp1; here `stddev` is not a bound, which is consistent |
| U-3: no silent strengthening; only a verifier record or a named assumption strengthens | Rule 4.1, Definition 4.3 | adopted with change | A verifier strengthens only through a valid attestation: independent of the producer as derived against the fault model (D-ref-impl-01), authenticated, bound to the integrity tag. A named assumption caps at `modelled` |
| U-4: outward rounding | Rules 7.1 and 7.2 (BA64) | adopted with change | Same directions, plus a canonical evaluation order and the profile id `bound_arith = "ba64"`, so that two checkers reach the same verdict |
| U-5: a conversion counts | R-CONVERT, R-CONVERT.I | adopted | `exact` survives only a lossless conversion (`λ = 0`) |
| strength order `exact` > `interval.*` > {`prob`, `stddev`} > `unknown` | the implications of §5 | adopted with change | The order is implication between bounds, not a ranking of kinds; `stddev` is outside it |
| `invalid` and `absent` absorb; strict operations; select propagates only the operand it uses | Rule 3.3, R-CHOOSE | adopted with change | Per element, with the dependencies of each operation; the precedence invalid > absent > withheld is shown to be forced. The choose condition's own `δ` counts (R-CHOOSE) |
| weakening conversions (wp1's table) | C1, C5a, C5b, C6, C11a–C11d | adopted | `interval.abs` → `stddev` (variance at most the half-width squared) is adopted as C11d, into `dist.moments` |

### 10.4 Composition table (wp1 §3.3)

| wp1 entry | Here | Status | Reason |
|---|---|---|---|
| add, subtract on intervals | R-ADD.I | adopted with change | on offsets, with the local error and BA64 |
| multiply on intervals: min and max of the corner products | R-MUL.I | adopted with change | on offsets: the corner rule applies to `â q + b̂ p + p q` |
| linear map `y = Mx`, `M` exact | R-MATVEC.I | adopted, extended | an uncertain matrix too |
| sum-reduce over `n` items | R-ADD, or R-MATVEC with a row of ones | adopted | a `δ ≥ 1` states nothing |
| linear solve: from the verifier only | §6.3, Theorem 6.1 | adopted | a posteriori, from the value alone |
| divide; monotone `f` | — | not adopted in v1 | the registry has no such operation (`eca.engine` §4); reserved |
| `interval.rel` rules (`r₁ + r₂ + r₁r₂`, …) | through §10.1's mapping to `abs` (`εᵢ = up(r·\|x̂ᵢ\|)`), then R-ADD and R-MUL; a result goes back to wp1's form as `r = up(ε/\|ŷ\|)` for `ŷ ≠ 0` | adopted with change | No separate relative rules. C5a and C5b are not used here: they convert this specification's `rel`, which is relative to the reference, while wp1's `interval.rel` is relative to the reported value |
| `prob`: `eps₁ + eps₂`, `delta₁ + delta₂`; multiply `|x̂|eps₂ + |ŷ|eps₁ + eps₁eps₂` | R-PROB with R-ADD, R-MUL | adopted | same formulas |
| `stddev`: GUM formula; default Minkowski; independent rule only on disjoint `src` | R-MOMENTS on `dist.moments` | adopted with change (D-formal-29) | Minkowski is the default. The independent rule needs Rule 6.4's licence: disjoint sets and a named model. `n` of the result is not adopted, since `stddev` is not a bound |
| first-order rules for non-linear `f`, derivation ≤ `modelled` | — | not adopted | a first-order expansion is not a bound; non-linear operations convert `dist.moments` to `prob` (C9), then use R-PROB |

### 10.5 The other sections

| wp1 section | Here | Status | Reason |
|---|---|---|---|
| §3.4 granularity: default `tensor`; finer only where it pays; `l2` ⇒ each element; elements ⇒ `l2` with `√m`; coarsening "is always allowed" | §2, C3, C4a, C4b | adopted with change | Coarsening is not always allowed here. C4b coarsens a `prob` bound only in scope `joint`, so a scope `each` bound goes through C7b first (`\|G\|·δ`), and it coarsens `rel` only after C5a. Coarsening a scope `each` bound directly is unsound: two elements whose failure events are disjoint, each of probability `1/10`, give a coarsened granule that holds with probability `4/5`, not `9/10` `[computed: test_c4b_restricted]`. `l2` ⇒ each element is C4a; elements ⇒ `l2` with `√m` is C4b with C3. Defaults are the exchange format's |
| §3.5 verifiers: backward error always; the residual's rounding counted; forward bound through `‖A⁻¹‖`, `certified` only with a rigorous upper bound, `modelled` with an estimate, `unknown` without; accuracy means forward error | §6.3 | adopted, extended | Theorem 6.1 also covers uncertain inputs |
| §3.6 calibration of learned uncertainty | O12 | not adopted as a `prob` bound | It is a frequency over a distribution of inputs, against ground truth. `prob` here is over the procedure's randomness for one input, against the reference emulation (§3, Definition 1.7). So the `δ` of a model Tier 1 from its calibration table is not a bound in this specification, while a rules Tier 1's `exact` is (R-CAT), once its operation is registered (Definition 1.7). Under retries a calibrated bin is not conditionally valid for the retried input (R-SELECT item 2). The owner decided that Tier 1 confidence must account for adaptive selection and accumulated failure allowances, and that formal settles the method with wp1 (D-formal-39; O12) |
| §3.7 stream profile and trit5 codes | §3, trit5 control codes; sender rule | adopted with change (D-formal-30, D-formal-32) | Per-slot states. 243 means something only on a stream that declares control-code semantics (D-formal-32). 246 follows D-formal-32: the epoch is suspended or invalidated until revalidated; wp1's reading of its effect on dependent bounds is recorded in O13, not adopted. "A bound meets P" is adopted as the sender rule, with `eff(B)`, and computed by §5's implication (`reference.bound_meets`). The profile's fields (`stream_id`, `slot`, `kind_floor`, limits, `derivation_floor`, `src`, `epoch`) are the exchange format's `trit5c` parameters |
| §3.7 slot state machine | Rule 3.4 | adopted | same transitions |
| §3.8 example 4 (common-mode noise) | Rule 6.4 | adopted, as an exact test | `test_common_mode_correlation_example4` |
| §3.8 example 5 (a residual is not accuracy) and example 6 (ECE hides a bin) | §6.3; O12 | consistent | — |
| §4 prototype TLV (`kind`, `derivation`, `granularity`, `norm` u8; `delta_q16` rounded up; `evidence` u32; `src` u32 bitmap) | — | not part of this specification | A wire form: the exchange format's. `delta` rounded up agrees with Rule 7.2. The 32-source bitmap and Q0.16 are prototype shortcuts, as wp1 says. wp1 maps the TLV onto these kinds (D-formal-29) |
| §7: `absent` is the state of an output inside an open transaction; a detector marks values `invalid` (244) | O11; Definition 3.2 | recorded; adopted | — |
| §5 tests T1–T7 | T3: `test_common_mode_correlation_example4`; T7: the sender rule, `test_trit5c_sender_rule_t7` (bound, code, decoded bound) | T3 and T7 adopted as exact tests; the rest recorded | T1, T2, T4–T6 test wp1's build and the emulators, not this specification. Until the answer to the draft.3 reviews, the T7 test passed "meets" in as a boolean and computed no implication (consistency review) |

### 10.6 wp1's open questions (its §10)

| wp1 question | Here | Status |
|---|---|---|
| Q1: adopt the closed set of eight kinds as v1's starting point | §10.1 | Decided by the owner as D-formal-29: this document's kinds are the contract, and wp1's prototype TLV maps onto them. A later version may add kinds without breaking older readers, which read a kind they do not understand as `unknown` (Rule 3.5, D-formal-28) |
| Q2: worst-case composition by default, the independent rule only on disjoint `src` | Rule 6.4, R-MOMENTS | Adopted, with D-formal-29's refinement: disjoint sets and a named statistical model |
| Q3: "accuracy" means forward error; a backward-error option | Definition 8.1 (forward); §3, backward sense | Adopted here. The requirement field is the requirement contract's |
| Q4: is `measured` stronger than `modelled`? | §4, last paragraph | Kept as a choice, with the reason stated; neither is a guarantee |
| Q5: 243 on any stream; 246 as the end of a calibration epoch | §3, trit5 control codes | Decided by the owner as D-formal-32: 243 only on streams that declare control-code semantics; 246 suspends or invalidates the epoch; its effect on dependents is O13 |
| Q6: build `SQ0_UNCERT` | — | wp1's build; not this specification's |
| Q7: refine audit B4 and clarify audit E | — | The lead's (it owns the audit) |
| Q8: `unknown` satisfies "every value carries an error bound" | — | Consistent: `unknown` is allowed, and a requirement can refuse `unknown` and `claimed` inputs. Whether the doc's wording should change is the owner's (§10.7) |

### 10.7 Points for the owner

1. **F-D7, one uncertainty representation:** decided as D-formal-29, approved with a refinement (a named model as well as disjoint noise-source sets). Applied in Rules 4.1 and 6.4 and in this section. The cap "at most `modelled`, or `measured` when the model is measured" is D-formal-29's wording, applied as written.
2. **F-D8, trit5 control codes inside the waist:** decided as D-formal-30, and wp1's Q5 as D-formal-32. Applied in §3. Formal still owes the investigation D-formal-32 item 3 asks for (O13).
3. **Still open for the owner:**
   - wp1's Q8: the doc says every value "carries an error bound", which `unknown` and `+∞` meet only nominally. That is a departure from the doc's wording.
   - Whether any v1 requirement should accept population guarantees such as calibration (O12), and in what form.
   - D-ref-impl-01: Definition 4.3 applies its principle (independence is derived against a fault model, never read from a lineage label). The derivation itself, and the change to `eca.verifier` §3, are for formal to propose in `eca.verifier` draft.2 and for the owner to adopt, as that decision says.
   - Seeded `measured` bounds: `eca.spec.adaptive` caps them at `modelled`, this specification does not (O8).
   - Adoption of this specification. Its label stays "Experimental (draft)" until the owner decides F-D3.

### 10.8 Proposals from `eca.spec.adaptive` (its §3.5)

`eca.spec.adaptive` 1.0.0-draft.2 made eight proposals to this specification `[source: architecture/spec/adaptive-validity.md §3.5, read 2026-12-02]`.

| Proposal | Status | Where, and why |
|---|---|---|
| P-UNC-1: Proposition 8.6 in the simultaneous form; the p-form as the meaning of a run-dependent `δ'`; close O9 by reference | adopted by reference | Proposition 8.6's proof is now Theorem 2.3(a)'s argument over launched attempts. The p-form and composition are referred to `eca.spec.adaptive`, not restated (§8, limits; O9) |
| P-UNC-2: R-SELECT item 2: the fixed-plan variant; `δ`s that depend on the attempt's own score; fresh randomness as conditional validity, with future seeds unpredictable; a rollback that restores the random state breaks it; a population `δ` is not conditionally valid under retries of one input | adopted, except score-dependent `δ`s | R-SELECT item 2. A `δ` chosen after seeing the attempt's own score (its Theorem 2.3(d)) is not adopted in this draft: R-SELECT requires `δᵢ` fixed at launch, which is stricter and sound. Adopting it is open |
| P-UNC-3: `δ'` is Rule A-2's `δ_commit`, with the defect and calibration parts over the eligible set; `δ'` is not `P[¬Acc \| commit]` | adopted with change | Definition 8.5: the defect allowances are over the eligible lineages, design allowances in `δ_defect` and per-use allowances inside `δ'`. Calibration parts (`α_cal`) have no place yet, because a calibrated `δ` is not a `prob` bound here (O12). The conditional probability is in §8's limits |
| P-UNC-4: a `scope` parameter on `prob.*` and on `measured` derivations | open | O12, with D-formal-39 (formal and wp1 settle Tier 1 confidence together) |
| P-UNC-5: an `anytime` parameter on `prob.*` | open | O9 |
| P-UNC-6: R-PROB-IND and independent `dist.moments` require Rule A-10's record | adopted, in part | Rule 6.4 (since part 2, D-formal-29) requires disjoint noise-source sets and a named model with its evidence and derivation, and since this revision the local error's sources too. Rule A-10's falsification monitor in operation (its item 5) is not required here yet |
| P-UNC-7: Rule 6.3's discount for a fresh verification only under a declared `certify-only` policy | adopted | §6.7, after Rule 6.3 |
| P-UNC-8: R-SELECT charges attempts at launch | adopted | R-SELECT item 1 |

---

## Executable reference and checks

The rules are checked mechanically in `architecture/spec/uncertainty/`:

| File | What it is |
|---|---|
| `reference.py` | The executable reference: BA64 in canonical order (`bound_arith = "ba64"`), every rule of §5–§8, the start-up probes, and exact engine simulators for other formats and subnormal modes. Since part 2 also: value states, absorption and `trit5c` codes; Rule 1.4; located values; seeds; `eff(B)`; `δ_defect` and the outcomes; the independence licence; `abs.interval`; categorical rules, R-THRESHOLD, R-CHOOSE and total variation. Since the answer to the draft.3 reviews: charges at launch in the requirement's form, the two forms of the defect allowance and its lineages through provenance, the completeness condition, the order of a granule's elements, matrix-product states, the `refuted` verdict, the provenance and evidence caps of `eff(B)`, 246's slot state, the sender rule's implication check, R-CONVERT's subnormal mode, and seeds derived from a committed nonce |
| `test_reference.py` | The tests (below) |
| `vectors.json`, `uncertainty_vectors.py` | 36 conformance vectors: inputs and the exact output bits, in C99 hex. A conforming BA64 implementation MUST reproduce them. The script regenerates the file; the tests fail if it is stale. They do not yet cover the part-2 interval rules, nor the orders and directions pinned since the answer to the draft.3 reviews; an exact-rational oracle in the tests pins those for now |
| `erfc_table.py` | The exact computation of C9b's table |
| `mutate.py` | The mutation check |

Run `python3 -m pytest -q architecture/spec/uncertainty`. There are five kinds of test:
- **soundness:** exact references, inputs perturbed to the extremes of their bounds, the operation run as an engine would (binary64 hardware, or an exact simulation of binary32, binary16, bfloat16, E4M3, FTZ or DAZ), and the bound checked in exact rational arithmetic;
- **counterexamples:** each finding of the mathematics review (triage rows RM-1 to RM-16) reproduced, showing draft.2's rule failing and draft.3's rule holding; and, for part 2, exact cases that show why each semantic rule has its form: seed grinding, a defective verifier lineage, an attestation whose only independence is a lineage label, common-mode noise (wp1's example 4), a shared supply behind disjoint noise-source sets, a sample sd used as `σ`, a choose whose condition fails, a threshold decided by rounding to nearest, and an interval product with only two corners; and, since the answer to the draft.3 reviews, every counterexample of those reviews: a race charged on receipt, a scope `each` candidate charged its stated `δ`, a per-use defect counted once under retry, a defect in an input's lineage, a committed value with a withheld element, a measured bound under best-of-K, moments carried over a detector, a bank's own noise missing from its set, a flushing converter, and the rounding directions of C11d, C4b, R-CONVERT.I and the evidence threshold;
- **tightness:** cases where the bound is attained or nearly so, so that dropping or shrinking any factor makes a test fail;
- **bit pinning:** the conformance vectors, and a second BA64 implementation in exact rational arithmetic that must agree with `reference.py` bit for bit. The oracle covers R-MUL, `γₙ`, the local error of a matrix-vector product, `r̂`, the residual bound, R-ADD.I, R-MUL.I and R-MATVEC.I, and since the answer to the draft.3 reviews the sums of R-SELECT, `δ_defect` and R-PROB, C4b's `l1` and `l2`, the `l2` norm, the Frobenius norm, R-MATVEC.I's row order and a granule's element order. A function outside the oracle and the vectors has its soundness tested but not its bits;
- **exhaustive:** the absorption order of Rule 3.3 over every combination of up to four input states, the `trit5c` byte table, and R-THRESHOLD on a grid.

**Mutation check** `[computed: mutate.py]`. `mutate.py` applies 116 mutants to a copy of `reference.py` and runs the suite on each. M01–M21 are the review's mutants, adapted to this draft's code; four of them (no `1/(1 − θ)`, no `1/(1 − ‖Â⁻¹‖ε_A)`, a halved backward error, no `η` in the multiply) survived draft.2's tests. M22–M63 cover the rules part 1 adds or changes, M64–M112 the semantic rules of part 2 (value states, `trit5c`, Rule 1.4, located values, seeds, `eff(B)`, `δ_defect` and the outcomes, the independence licence, `abs.interval`, categorical rules, total variation, `stddev`), M113–M115 the derived independence of Definition 4.3, and M116 the cap on seeded bounds (Rule 3.1). All 116 are killed. With the bit-pinning tests left out (`--soundness-only`), 108 are still killed, including those four. The 8 that survive (M25–M32) only reorder a sound formula: they reverse a sum, round a sum's first term, reassociate R-MUL, interleave R-MATVEC or the enclosure of `I − RÂ`, evaluate `r̂` sequentially or with FMA, or apply `γₙ` before the sum. Each is still sound but changes bits, so only the bit-pinning tests can catch it. That is the point of the canonical order (RM-7).

What the tests do not show: they are falsification attempts, not proofs. The proofs are the `[reasoned]` claims above. The Monte Carlo test of R-SELECT is a measurement with a fixed seed. The C9b rounding test uses `math.erfc`, with margins of 2× or more.

## References

Every `[source]` tag above was checked against the primary source, or an author's own open version, by the citation workflow of 2026-11-30. One agent read each source and a second agent re-read it to try to refute the transcription. The record of what was read, and where, is summarized in `evidence/research-log/formal.md` and listed in the Formal architecture report. Book theorem numbers marked "via" were confirmed only through the author's papers that cite them.

- N. J. Higham, *Accuracy and Stability of Numerical Algorithms*, 2nd ed., SIAM, 2002. Ch. 2 read directly (§2.2 eqs (2.4), (2.5); eq (2.8)). §3.5, Thm 7.1 and Thm 7.2 read via the sources below.
- N. J. Higham, "A survey of componentwise perturbation theory in numerical linear algebra", *Proc. Sympos. Appl. Math.* 48, AMS, 1994, Thms 2.1–2.4. MIMS EPrint 651.
- S. Boldo, C.-P. Jeannerod, G. Melquiond, J.-M. Muller, "Floating-point arithmetic", *Acta Numerica* 32 (2023) 203–290, §2.1, §4.6.
- C.-P. Jeannerod, S. M. Rump, "Improved error bounds for inner products in floating-point arithmetic", *SIAM J. Matrix Anal. Appl.* 34(2) (2013) 338–344.
- E. Carson, N. J. Higham, "A new analysis of iterative refinement…", *SIAM J. Sci. Comput.* 39(6) (2017) A2834–A2856.
- E. Carson, N. J. Higham, "Accelerating the solution of linear systems by iterative refinement in three precisions", *SIAM J. Sci. Comput.* 40(2) (2018) A817–A847.
- N. J. Higham, T. Mary, "Mixed precision algorithms in numerical linear algebra", *Acta Numerica* 31 (2022) 347–414.
- P. Amestoy, A. Buttari, N. J. Higham, J.-Y. L'Excellent, T. Mary, B. Vieublé, "Five-precision GMRES-based iterative refinement", *SIAM J. Matrix Anal. Appl.* 45(1) (2024) 529–552.
- N. J. Higham, F. Tisseur, "A block algorithm for matrix 1-norm estimation…", *SIAM J. Matrix Anal. Appl.* 21(4) (2000) 1185–1201; Reference-LAPACK `dlacn2.f`, `dgecon.f`, `dgerfs.f`.
- W. W. Hager, "Condition estimates", *SIAM J. Sci. Stat. Comput.* 5 (1984) 311–316, not read. N. J. Higham, ACM TOMS 14(4) (1988) 381–396, not read. Both are cited via the sources above.
- S. M. Rump, "Verification methods: Rigorous results using floating-point arithmetic", *Acta Numerica* 19 (2010) 287–449, §4, §5.5, §10.3.
- J. Demmel, B. Diament, G. Malajovich, "On the complexity of computing error bounds", *Found. Comput. Math.* 1 (2001) 101–125. Abstract only.
- J. J. Dongarra, P. Luszczek, HPL-MxP, arXiv:2509.19618, p. 3.
- N. J. Higham, T. Mary, "A new approach to probabilistic rounding error analysis", *SIAM J. Sci. Comput.* 41(5) (2019) A2815–A2835.
- M. P. Connolly, N. J. Higham, T. Mary, "Stochastic rounding and its probabilistic backward error analysis", *SIAM J. Sci. Comput.* 43(1) (2021) A566–A585.
- R. Durrett, *Probability: Theory and Examples*, 5th ed., Thm 1.1.1(ii), Thm 1.6.4.
- S. Misailovic, M. Carbin, S. Achour, Z. Qi, M. Rinard, "Chisel…", OOPSLA 2014. M. Carbin, S. Misailovic, M. Rinard, "Verifying quantitative reliability…" (Rely), OOPSLA 2013.
- G. H. Golub, C. F. Van Loan, *Matrix Computations*, Lemma 2.3.3, via secondary quotation. D. Bindel, Cornell CS 6210 notes, "Norms and Neumann series".
- IEEE Std 754-2008 §4.3, rounding-direction attributes.
- wp1 workstream, "Uncertainty framework" proposal, branch `origin/ws/wp1`, `architecture/proposals/2026-11-30-wp1-uncertainty-framework.md`. Part 1 read §3.1 (`src`) and §3.3 (the independent rule); part 2 read the whole proposal (§1–§11) for section 10. It is input, not authority.
- Formal architecture, triage of the four adversarial reviews, `evidence/reports/2026-11-30-formal-1-review-triage.md`: rows RM-1 to RM-16 and RC-1 to RC-23, the decisions F-D6 to F-D9, the owner's response (§8) and the correction on unkeyed digests (§9). The reviewers' scripts and full findings are kept with the session's scratch files.
- Owner decisions, register on `origin/ws/wp1`, `architecture/decisions/`: D04 (Gate 1 refinements, item (c), the independent injector), D12 (external effects), D13 (six architectural opportunities, item 4), D15 (repository as the shared source of truth), D24 (confirmed versus mitigated). Recorded on `origin/ws/ref-impl`, `architecture/decisions/`: D-ref-impl-01 (independence is derived from evidence, never declared) with amendment 1 (independence is relative to a fault model); ref-impl's proposal `architecture/proposals/2026-11-30-ref-impl-derived-independence.md` on the same branch was not read for this draft. Recorded on `ws/formal`, `architecture/decisions/`: D-formal-28 (evolvable codes), D-formal-29 (one uncertainty contract), D-formal-30 (trit5 codes inside the waist), D-formal-31 (waivers do not create certainty), D-formal-32 (control codes 243 and 246), D-formal-33 (exchange authentication), D-formal-34 (adaptive validity), D-formal-38 (the seed service, run by the Experimental Framework session, 2026-12-02).
- Technical audit, `evidence/reports/2026-11-30-technical-audit.md`, G3 (the control-code names and their reading as bounds).
- ECA contracts in this repository: `eca.engine` 1.0.0-draft.1 §4 (the operation registry and `x-<vendor>.` operations) and Rule 5.1 (`cap`, `ref/descriptor.py`); `eca.verifier` 1.0.0-draft.1 §3 (independence by lineage, Rule 3.1); the coordinator protocol 1.0.0-draft.4 §1.3 (`δ_defect` once per lineage); `eca.spec.adaptive` 1.0.0-draft.2 (`architecture/spec/adaptive-validity.md`), Definition 1.5 (seed commitment) and question Q10, read on 2026-12-02.

The sources added in part 2 (wp1's proposal beyond §3.1 and §3.3, the decisions, the audit and the contracts) are repository documents, read in this session by the author of part 2. They did not go through the two-agent citation workflow.

## Changelog

| Version | Date | Change |
|---|---|---|
| 1.0.0-draft.1 | 2026-11-30 | First draft. |
| 1.0.0-draft.2 | 2026-11-30 | Every "pending citation check" resolved against primary sources, with corrections. Gradual-underflow hypothesis made explicit, plus a flush-to-zero rule. Theorem 6.1 restricted to induced norms. Rigal–Gaches tolerances stated (`E = Â`, `f = b̂`). Iterative-refinement statements corrected: the convergence condition is sufficient only, the limiting accuracy is independent of `u_f`, and the GMRES-IR range is given. Higham–Mary and stochastic-rounding results added; stochastic rounding can give *certified* probabilistic bounds. Demmel–Diament–Malajovich lower bound added (limit L7). HPL-MxP's check identified as a backward-error test. LAPACK `FERR` noted as modelled, not certified. Relation to Chisel and Rely made precise. One claim downgraded to `[unverified]` (IEEE 754 correct rounding). |
| 1.0.0-draft.3 | 2026-11-30 | Review triage, **part 1 (mathematics)**. Part 2 (the semantic rows) extends this entry. **RM-1, RC-7(b):** new rule R-SELECT (§8): the committed result carries the accumulated `δ` over every candidate examined, or 0 if its bound is deterministic; Definition 8.5 uses it; Proposition 8.6 gains the hypothesis that `δ'` covers the whole procedure, says it bounds committing an inaccurate result, and has a new proof that treats detect-then-recover as part of selection; the coordinator sentence of §6.7 and §3's fault paragraph point to it. **RM-2:** Rule 6.3 stated per kind; for `prob.*` the minimum carries `δ₁ + δ₂`, scope `joint`. **RM-3:** C4a only for `abs` and `prob.abs`, C4b only for `abs` and `prob.abs` with scope `joint`; §6.1 reads "C5a, then C4a"; C5a and C5b name the direction of `ν(v̂_g)` and cover `prob.*`. **RM-4, RC-14, RM-16:** R-MOMENTS rewritten: output `corr = any` unless proven, for every rule that outputs `dist.moments`; local error by Minkowski, root-sum-square only if justified (`modelled`); the local error needs a bound valid for every outcome (two recipes); cross-value independence needs disjoint noise-source sets. **RM-5, RC-12:** subnormal modes split, `subnormals ∈ {gradual, ftz, ftz+daz}` as an `ieee-rn` parameter; DAZ modelled as an input R-CONVERT with `λ ≤ 2^{e_min}`; proof that `n` flushes suffice for a matrix-vector product; BA64 requires gradual underflow and round-to-nearest, checked at start-up (Rule 7.1 item 7). **RM-6:** stochastic rounding capped at `modelled` (draft.2 said it could be `certified`); route back is open issue O8. **RM-7:** Rule 7.1 rewritten: profile `bound_arith = "ba64"` (profile 1; this also covers RC-20's BA64 part), direction rule, canonical evaluation order, `r̂` in RN, `R` carried in the evidence by digest, determinism restated and limited; 36 conformance vectors. **RM-8:** R-CONVERT needs no overflow or saturation; saturating formats check `|x̂| < max_t + ulp_t/2`, else `λ = +∞`. **RM-9:** quantizer hypothesis stated; `λ = s/2 + u|x̂| + sη` for a floating-point quotient, plus the dequantization rounding. **RM-10:** `down(√)`; constants enter as RU/RD; C9b uses a certified table `E_k` of `erfc(k/√2)`, `k = 1…8`, computed exactly (`erfc_table.py`). **RM-11:** tests that make each factor matter, exact tests for every §5 row, R-PROB, R-PROB-IND, R-MOMENTS, R-CONVERT, normwise R-MATVEC, Rule 6.3 and overflow; `mutate.py` with 63 mutants, all killed (new section "Executable reference and checks"). **RM-12:** the residual bound gains `(n+1)η(1+γ_{n+1})` and loses its no-underflow hypothesis; "exactly computable" row sums corrected to BA64 lower bounds. **RM-13:** `family = gaussian` describes the error before the output rounding, C9b adds the rounding `λ`, and the family is capped at `modelled`. **RM-14, RC-15:** `0·(+∞) = 0` for an exact zero factor, other NaN in an upper bound is `+∞`, a NaN lower bound makes the rule inapplicable (Rule 7.1 item 6). **RM-15:** §3 and O6 name the two opt-in exceptions to cross-value independence; Rule 1.4's `exact` on a non-finite entry is always false and MUST NOT be emitted (was SHOULD NOT); §6.6 admits exact inputs to R-MOMENTS. Also: open issue O9 records the owner's direction on adaptive guarantees; Rule 4.1 lists the `modelled` caps; `[measured]` added to the evidence tags. **Reference and tests.** `reference.py` now follows the canonical order, so several outputs differ from draft.2's by a few ULPs (all still sound): `sum_up` no longer rounds its first term; R-MUL, R-MATVEC, `r̂` and the enclosure of `I − RÂ` are reordered. New in `reference.py`: formats and subnormal modes, DAZ input conversion, R-CONVERT, quantization, §5 conversions, Rule 6.3, R-PROB, R-PROB-IND, R-MOMENTS, R-SELECT, the probes, and exact engine simulators. Every draft.2 test is kept unchanged; none was weakened. **Part 2 (semantics)** extends this entry; the version stays 1.0.0-draft.3 and the label stays "Experimental (draft). Only the owner adopts." **RC-4 (D-formal-30, D-formal-32):** per-element value states `absent` and `invalid`, and present-but-withheld with bound `unknown` (Definition 3.2); absorption for strict and non-strict operations, with the order shown to be forced (Rule 3.3); bounds under state changes and the slot state machine (Rule 3.4); the `trit5c` byte table (243 withheld with bound `unknown`, 244 `invalid`, 245 `absent`, meaningful only on streams that declare control-code semantics) and the sender rule; 246 recorded as D-formal-32 decides it, with its effect on dependents left open (O13); Definition 8.1's `Acc` is false on an element that is not present with data. **RC-5:** the "physical engines" sentence is restated as a v1 scope limit (it said `[reasoned]` that such state "never crosses the waist"); Definition 1.5 (located value), with integrity by content digest and the unkeyed-digest caveat (D-formal-33, triage §9); O10. **RC-6:** Definitions 1.6 (categorical value), 1.7 (designated reference emulation, Rely-style, compared by equality) and 1.8 (sampler reference); Definitions 1.1–1.3 extended to value classes and states; kind `dist.tv`; new §6.8 with R-CAT, R-THRESHOLD, R-CHOOSE and R-SAMPLE-POST; §1's "values that are samples" no longer says they carry `unknown`; O1 narrowed, not closed; O12 (population guarantees such as calibration). **RC-7(a):** §3's probability space includes seeds; Rule 3.1 (a seed is drawn before the run, committed by hash in provenance before the run, and every retry is an R-SELECT candidate with a fresh seed; otherwise the bound is `claimed`); Definition 8.3 and R-SELECT item 2 point to it. **RC-10:** Definition 4.3 (`eff(B)`: the producer's derivation capped by its descriptor's `cap`, `claimed` for an operation without a registered rule, raised only by a valid passing attestation that is independent, authenticated and bound to the integrity tag) and Rule 4.4 (consumers use `eff(B)`); Rule 4.1 and Definition 8.5 use it. **RC-11 (D-formal-29):** new section 10 maps every kind, field, rule and section of wp1's proposal (adopted, adopted with change, not adopted, with reasons) and lists the points for the owner; new kind `abs.interval` (§3) with conversions C11a–C11d (§5), rules R-ADD.I, R-MUL.I, R-MATVEC.I and R-CONVERT.I (§6.2), the intersection in Rule 6.3, the mixed-kind rule in §6.6, and Rule 7.1 items 2 and 6 for signed ends; O4 narrowed to the probabilistic case; Rule 3.5 adopts U-1; new Rule 6.4 (independence licence). **This changes part 1's text:** R-PROB-IND, R-MOMENTS' cross-value bullet, §3's `corr` paragraph, O6 and Rule 4.1 now require a named statistical model as well as disjoint noise-source sets, and the cap is "at most `modelled`, or `measured` with a measured model" (D-formal-29; part 1 allowed the rule on disjoint sets alone, capped at `modelled`). wp1's `stddev` is not a bound (§10.1). **RC-17:** the Demmel–Diament–Malajovich paragraph reworded ("a published lower bound, under assumptions not yet checked here, suggests…"), with the assumptions listed as the open routes; it had said "the cost gap is not just a gap in today's methods"; L7 stays an open question. **RC-18 (D-formal-31):** `δ_defect` per lineage in Definition 8.5, with no default and a justification required for every value, 0 included; Proposition 8.6 restated and reproved with it; Rule 8.7: `ρ = 1` is met only if every term is 0 with evidence, and a named waiver gives `WAIVED`, never `REQUIREMENT_MET`. This follows D-formal-31, which replaced the triage's first resolution ("ρ = 1 only with a named owner waiver"). §3's Faults paragraph names the allowance. **RC-20:** nothing beyond part 1's `bound_arith = "ba64"` (profile 1). **RC-21:** header rows "Used by" (with the versions of this document those contracts name), "Owner decisions applied" and "Reconciled with"; "Answers" lists the triage rows; Rule 1.4 recast as a producer duty, with what a consumer does on a violation. The label stays "Experimental", the part of RC-21 the triage disputes (F-D3 pending). **RC-23:** O11 (commit and transaction status of values); O5 linked to D04(c), and to D-formal-31 for `δ_defect`. **Reference and tests (part 2).** `reference.py` adds a function for each rule above. Four part-1 tests changed, because the triage corrects what they encoded: `test_select_retry_exact_two_point_engine`, `test_select_retry_monte_carlo` and `test_reliability_evidence_counts_fault` now pass `δ_defect` explicitly (a justified 0, for an exact mathematical model of an engine; the last also checks that `δ_defect` counts), and `test_derivation_caps` now checks that disjoint noise-source sets alone no longer license the cross-value rule (D-formal-29). No draft.2 test changed, and no test or criterion was weakened. 27 new test functions at the stop (45 test items; 291 in all). `mutate.py`: M62 keeps its meaning (evidence ignores `δ_fault`), with its target updated to the new Definition 8.5 line; M64–M112 cover part 2. The conformance vectors are unchanged (36) and do not cover the part-2 interval rules yet; a second, exact-rational implementation in the tests pins their bits. **Part 2, continued (2026-12-02).** The owner stopped all work on 2026-11-30 while part 2 was being written; the snapshots committed then (`d09497d` and `be64f44`, both labelled unreviewed work in progress, not a release; `9222663` only renamed decision ids) hold the text above. Changes since that snapshot: **RC-10 and owner decision D-ref-impl-01:** Definition 4.3 item 1 said an attestation is independent of the producer if its verifier has a different `implementation.lineage` and is not a self-check. D-ref-impl-01 says lineage labels do not establish independence: it is derived from evidence, relative to a fault model the requirement or governance sets. Item 1 now requires such a derivation for every fault class of the fault model; a different lineage and no self-check stay necessary. This is stricter, never looser. `reference.Attestation` gains `independent_against` (default empty: not independent), and `attestation_valid` and `effective_derivation` take the fault model. `test_effective_derivation` changed, because its snapshot version encoded lineage as independence: its passing attestation now carries a derivation, and it gains three failing cases (a lineage label alone, a derivation narrower than the fault model, no fault model). **RC-18:** Definition 8.5 adds that a defect in anything a lineage depends on counts as a defect in it, and that the per-lineage sum is a union bound, valid when lineages share dependencies. The snapshot said the coordinator's draft.4 "counts it the same way"; it counts verifier lineages only, and the text now says so. **RC-7(a):** Rule 3.1 states what makes a seed commitment's timing evidence against a producer that is not trusted. An unkeyed hash written into the producer's own provenance is not (triage §9). The snapshot said the seed SHOULD be drawn by the coordinator; it now says by a seed service independent of the producer and of the selecting coordinator, with authenticated records, which the owner assigned to the Experimental Framework session on 2026-12-02 (D-formal-38), and it points to `eca.spec.adaptive` Definition 1.5 for the full protocol. New: a seeded bound is never `certified` (its `δ` treats the generator's output as truly random, which no run-time check shows, as for stochastic rounding); one that would otherwise be `certified` is at most `modelled` (Rule 4.1, O8; `reference.seeded_derivation`, `test_seed_grinding_exact` gains the case). **RC-11:** §10.5 maps wp1's tests T1–T7. A new §10.6 maps wp1's open questions Q1–Q8, so the points for the owner move to §10.7, which also lists D-ref-impl-01's contract change. The interval rules are now also tested on an exactly simulated binary16 engine with underflowing products (`test_interval_rules_binary16_engine`). The snapshot said all four interval rules were tested on binary16; only R-CONVERT.I was. Also: "four kinds of test" corrected to five; the header and references cite D-ref-impl-01. Part 2 now has 28 new test functions (49 test items; 295 in all). `mutate.py` adds M113–M115 (derived independence) and M116 (the seeded cap). The first full mutation run in this continuation left one survivor, M106 (a NaN lower end of an interval not read as `−∞`). No test reached a NaN lower end: a `+∞` term of a lower end is rounded down to the largest finite number first, so R-MUL.I's infinite corners give `−∞` without a NaN. `test_interval_infinite_ends` now converts an infinite value (`∞ − ∞` in R-CONVERT.I's local offset) and checks the convention directly. Its docstring had said the infinite corners give `∞ − ∞`; that is corrected. After that fix, all 116 mutants are killed, and with `--soundness-only` 108 are, the 8 survivors being the expected reorderings M25–M32 `[computed: mutate.py, run 2026-12-02]`. |

<!-- {% endraw %} -->
