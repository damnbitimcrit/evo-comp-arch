# ECA requirement contract (`eca.req`)

| | |
|---|---|
| **Contract** | `eca.req`, major version 1, and its companion `eca.req.outcome` |
| **Revision** | 1.0.0-draft.1; on the wire `(major 1, label "draft.1")`. See [Changelog](CHANGELOG.md) |
| **Lifecycle status** | Experimental (draft). Adoption requires a recorded [project decision](../../decisions/README.md) |
| **Schema** | [`schema.json`](schema.json) (JSON Schema 2020-12, both documents) |
| **Conformance vectors** | [`vectors/vectors.json`](vectors/vectors.json): document validity and satisfaction |
| **Executable predicate** | [`ref/satisfies.py`](ref/satisfies.py) (part of the specification; standard library plus the `eca.xf` reference codec) |
| **Depends on** | `eca.spec.uncertainty` 1.0.0-draft.1 (meaning of bounds, §5 conversions, §7 BA64, §8 accuracy and reliability); `eca.xf` 1.0.0-draft.1 (the result value) |
| **Answers** | Doc: Requirements in, implementation out; the requirements table under Adaptive execution; Reserve before you spend; open decision 9 (per-kernel contracts first). Audit B4, B7, C9 |

The keywords MUST, SHOULD and MAY are used as in RFC 2119 and RFC 8174.

## 0. What this fixes and what it leaves free

**Fixes:** how a program states what one result must achieve; how the machine reports what it achieved; and a deterministic predicate deciding, from those two documents and the result value, which requirements were met.

**Leaves free:** everything in the doc's "Machine chooses" column: radix, numerical representation, working precision, execution hardware, voltage, clock frequency, error correction, storage density, verification and redundancy. Each field below also says what it leaves free.

One requirement document describes one result (doc open decision 9: per-kernel contracts first). A program with several results sends several documents.

## 1. Documents and encoding

v1 encodes both documents as JSON objects (RFC 8259). Requirements are written by programs and people and are small, so a readable encoding costs nothing measurable here. An `eca.xf` record binding is open issue Q-O1.

**Requirement document:**

```json
{
  "contract": "eca.req",
  "version": {"major": 1, "label": "draft.1"},
  "accuracy": {"mode": "rel", "sense": "forward", "norm": "l2", "gran": "tensor", "eps": 1e-10},
  "reliability": 0.999999,
  "min_precision": {"bits": 24},
  "deadline": {"ns": 50000000, "kind": "hard"},
  "energy": {"joules": 2.5},
  "determinism": "replayable",
  "integrity": {"level": "verified", "independent": true},
  "confidentiality": {"domains": ["local"]},
  "memory": {"peak_bytes": 1073741824},
  "acceptable_uncertainty": {"min_derivation": "measured", "resource_min_derivation": "modelled", "kinds": ["exact", "abs", "rel", "prob.abs", "prob.rel"]},
  "on_unmet": "best_effort_with_bounds",
  "admission": {"guarantee": "reserved"},
  "min_versions": {"eca.xf": 1},
  "advisory": {}
}
```

**Rules.**
- **Required members:** `contract`, `version`, `accuracy` and `on_unmet`. Every other field, when absent, means *no constraint*. Absent `accuracy` is not allowed, because the doc's first requirement is accuracy. A program that does not care writes `"accuracy": "any"`.
- **Must-understand.** Every member is must-understand except `advisory`, whose contents are safe-to-ignore hints. A reader that meets an unknown member outside `advisory` MUST reject the document (`E_UNKNOWN_CRITICAL`). This is `eca.xf` Rule 5.1 transposed to JSON. A requirement a machine does not understand cannot be satisfied knowingly, so it cannot be ignored. JOSE's `crit` header is the precedent for marking must-understand extensions in JSON `[source: pending citation check, RFC 7515 §4.1.11]`.
- **Version.** A reader that does not implement the document's `version` rejects it (`E_VERSION`). Version labels follow `eca.xf` §8.1.
- **Numbers** are JSON numbers, read as IEEE binary64 (round-to-nearest). A number that does not fit (overflow to ±∞) is invalid.

## 2. Fields

For each field: its type and unit, its meaning, the satisfaction predicate `Sat_f`, and what it leaves free. "Evidence" means the outcome document (§3). All comparisons use BA64 (uncertainty spec §7): the evidence side is always an upper bound (`hi`), the requirement side is exact.

### 2.1 `accuracy`

- **Type:** `"any"`, or an object:
  - `mode` ∈ {`abs`, `rel`};
  - `sense` ∈ {`forward`, `backward`}, default `forward`;
  - `norm` ∈ {`max`, `l1`, `l2`}, default `max`;
  - `gran` ∈ {`tensor`, `element`} or `{"block": [b₁, …]}`, default `tensor`;
  - `eps`, a number ≥ 0.
- **Unit:** the value's unit for `abs`; dimensionless for `rel`.
- **Meaning:** the accuracy specification `a = (mode, ν, G, ε)` of uncertainty spec Definition 8.1, with the same `ε` for every granule. The reference is the end-to-end exact result (uncertainty Definition 1.2).
- **`sense = backward`** is allowed only for `linalg.solve` results, and means the backward-error statement of uncertainty §6.3. A program that wants accuracy in the everyday sense writes `forward`. A residual check alone certifies only `backward` (limit L4).
- **`Sat_acc`:** the algorithm SAT-ACC (§4), together with `reliability`.
- **Leaves free:** radix, representation, working precision, algorithm, engines, and how the bound is obtained (propagation, verification, redundancy).

### 2.2 `reliability`

- **Type:** a number `ρ` in (0, 1]; default 1 when `accuracy` is an object.
- **Unit:** probability.
- **Meaning:** uncertainty spec Definitions 8.3 and 8.4. The probability is over the machine's internal randomness, transient faults included, for this one request.
- **`Sat_rel`:** part of SAT-ACC step 7: `δ' + δ_fault.hi ≤ 1 − ρ`, evaluated in BA64. With `ρ = 1` that needs `δ' = δ_fault = 0`, which only `exact` or deterministic bounds and a claimed-zero fault probability give.
- **Leaves free:** redundancy, verification, checkpointing and fault tolerance.

### 2.3 `min_precision`

- **Type:** `{"bits": p}`, `p` an integer ≥ 1.
- **Unit:** bits.
- **Meaning:** a requirement on the *resolution* of the delivered value, not on its correctness. For every finite, non-zero element `x` of the committed value, the gap between `x` and its neighbours in the value's representation must be at most `2^(1−p) · |x|`. Formally, with `spacing_R(x)` the larger of the distances from `x` to the next representable value above and below:

  `spacing_R(x) ≤ 2^(1−p) · |x|`.

  - For a binary floating-point format with `t` significand bits, this holds for every normal `x` exactly when `t ≥ p`. Subnormal elements can fail it.
  - For integers or `trit5` with an `AFFINE` scale `s` (no `AFFINE`: `s = 1`), `x = s·q` and `spacing = |s|`, so it holds iff `|q| ≥ 2^(p−1)`. Fixed-point resolution is absolute, and the predicate says so.
  - Zero elements are exempt. A NaN or infinite element fails.

  This is radix-agnostic: it is stated in terms of representable values, not bits of a format.
- **`Sat_prec`:** check every element.
- **Leaves free:** working precision, intermediate representations, radix, and the output format, as long as it resolves.

Accuracy and resolution are different. A result can carry 53 bits of resolution and three correct bits.

### 2.4 `deadline`

- **Type:** `{"ns": D, "kind": "hard" | "soft"}`, with `D` a positive integer; `kind` defaults to `hard`.
- **Unit:** nanoseconds of the coordinator's monotonic clock.
- **Meaning:** `t_out − t_in ≤ D`, where `t_in` is when the coordinator received the request and `t_out` is when the outcome document became available to the program. The outcome counts, not the result, so a rejection or an unmet report also has to arrive in time.
  - `hard`: the machine MUST deliver an outcome by `D`. This is why admission reserves the fallback (doc: Reserve first).
  - `soft`: lateness is reported, not prevented.
- **`Sat_dl`:** `elapsed_ns.hi ≤ D`.
- **Leaves free:** scheduling, parallelism, engine choice and clock frequency.

### 2.5 `energy`

- **Type:** `{"joules": J}`, `J > 0`.
- **Unit:** joules.
- **Meaning:** the energy attributed to this request, which includes:
  - every engine's work for it;
  - representation conversions;
  - verification;
  - coordination;
  - the contracts' own encode and decode costs.

  The attribution method, for example how idle or shared power is split, is the machine's choice. It MUST be named in the outcome (`energy_j.accounting`).
- **`Sat_en`:** `energy_j.hi ≤ J`.
- **Leaves free:** voltage, frequency, engines, placement and attribution method.

### 2.6 `determinism`

- **Type:** one of `none` < `replayable` < `run-to-run` < `portable`; default `none`.
- **Meaning:**
  - `replayable`: the machine keeps what is needed (seeds, logs of physical noise) to reproduce the committed value bit for bit by replay on the same machine configuration.
  - `run-to-run`: two executions of the request on the same configuration (same engines and versions) commit bitwise-identical values with no replay log.
  - `portable`: bitwise-identical on any conforming machine.

  For `run-to-run` and above, every adaptive decision (re-planning, convergence tests) must depend on values only, never on timing. Adaptive execution that re-plans on elapsed time is not run-to-run deterministic. `[reasoned]`
- **`Sat_det`:** `determinism.level ≥` the required level, in the order above.

  The level is computed by the coordinator from the plan: the minimum over the engines used of each engine descriptor's determinism property for the operation used, and over the coordinator's own decisions. Its derivation is that of the descriptors (`claimed` or `measured`).
- **Leaves free:** which engines are used, as long as they reach the level, and scheduling that does not influence values.

### 2.7 `integrity`

- **Type:** `{"level": L, "independent": bool, "k": n}`, with `L` one of `none` < `lineage` < `verified` < `redundant`. `independent` defaults to `false`; `k ≥ 2` is used only for `redundant`.
- **Meaning:**
  - `lineage`: the committed value, and every retained intermediate that seeded it, carries `DIGEST` and `PROV` with `INPUTS` (audit B8).
  - `verified`: in addition, the committed value's bound was produced or checked by a verifier (`eca.verifier`). With `independent: true`, the verifier and the producing engine must share no implementation lineage (verifier interface §2).
  - `redundant`: in addition, `k` executions with pairwise-independent lineages agreed within the accuracy specification.
- **`Sat_int`:** `integrity.level ≥ L`, and if required, `integrity.independent = true` and `integrity.k ≥ k`.
- **Leaves free:** which verifier, which redundancy scheme, and where checks run.

### 2.8 `confidentiality`

- **Type:** `{"domains": [string, …]}`.
- **Meaning:** the request's inputs, intermediates and result may be processed only by components whose descriptor's `trust_domain` is in the list.
- **`Sat_conf`:** `domains_used ⊆ domains`.
- **Leaves free:** placement within the allowed domains.

`integrity` and `confidentiality` together are the doc's "Security and integrity" row.

### 2.9 `memory`

- **Type:** `{"peak_bytes": M}`, `M` a positive integer.
- **Unit:** bytes.
- **Meaning:** the peak of the memory attributed to this request, summed over all components at any instant.
- **`Sat_mem`:** `peak_bytes.hi ≤ M`.
- **Leaves free:** placement, tiling, representation and storage density.

### 2.10 `acceptable_uncertainty`

- **Type:** `{"min_derivation": d, "resource_min_derivation": d, "kinds": [kind, …]}`. Each `d` defaults to `claimed`; `kinds` defaults to all kinds except `dist.moments` (see §4, step 1).
- **Meaning:** how much uncertainty the program accepts *about the evidence itself*:
  - the weakest derivation accepted for accuracy evidence, which is `min(bound.derivation, δ_fault.derivation)`;
  - the weakest derivation accepted for resource evidence (time, energy, memory);
  - which bound kinds the committed value may carry.
- **`Sat_unc`:** evaluated inside SAT-ACC (step 8) and as a condition on each resource predicate.
- **Leaves free:** how the evidence reaches that derivation.

**Interpretation note.** The doc lists "acceptable uncertainty" as a requirement beside accuracy and reliability, and does not define it. Read as "how uncertain the *result* may be", it would duplicate accuracy plus reliability. This draft reads it as uncertainty *about the claims*, the gap that audit B6 identifies. The owner may prefer the other reading; see the report.

### 2.11 `on_unmet`

- **Type:** `reject` | `best_effort_with_bounds` (audit B7).
- **Meaning:** what happens when the machine cannot satisfy the accuracy-related requirements (`accuracy`, `reliability`, `min_precision`, `determinism`, `integrity`, `acceptable_uncertainty`) within the resource limits (`deadline` when hard, `energy`, `memory`, `confidentiality`).
  - **Resource limits are never knowingly exceeded**, under either value. They are constraints, not goals.
  - **`reject`:** the machine commits a result only if every predicate holds. Otherwise the outcome has `status = unmet`, no `result`, and the bounds it did reach. If admission already shows that no plan can succeed within the limits, it says so before spending (`status = rejected`).
  - **`best_effort_with_bounds`:** the machine commits the best result it reached within the limits, with honest bounds, and lists the failed predicates in `unmet`.
- **Predicate (consistency, not satisfaction):** see §3.2.
- **Leaves free:** how "best" is chosen among results that fail.

The doc's principle 6 says unmet requirements "are reported, with the best result and its bounds, never hidden". Under `reject` the bounds are still reported; only the value is withheld, because the program asked for that.

### 2.12 `admission`

- **Type:** `{"guarantee": "reserved"}` or `{"guarantee": "statistical", "p": number in (0, 1)}`; default `reserved`.
- **Meaning:**
  - `reserved`: at admission the coordinator reserves, in every resource dimension the requirement limits, at least the fallback's worst-case cost bound (coordinator protocol invariant I1).
  - `statistical`: the reserve may be smaller, covering the fallback's cost with probability at least `p`. The machine may then overbook.

  Audit B7 records the tension: worst-case reserves underuse the machine. The program, not the machine, chooses.
- **Predicate:** `guarantee.kind` in the outcome equals the requirement. Whether the reserve sufficed can be judged only when the fallback actually runs.
- **Leaves free:** the fallback method, and how the reserve is held.

### 2.13 `min_versions`

- **Type:** an object mapping contract names to minimum major versions (audit C9).
- **Meaning:** every contract version negotiated on any link that carries this request's values must have a major ≥ the minimum. The coordinator passes these minimums as `OFFER.min` (`eca.xf` §8). A request whose integrity needs semantics that exist only in version `k` sets `k` here, and negotiation then fails rather than degrades.
- **`Sat_ver`:** for every contract `c` listed, every entry of `versions_used[c]` has `major ≥ min_versions[c]`.
- **Leaves free:** which version at or above the floor.

### 2.14 `advisory`

- **Type:** an object; its members are safe-to-ignore hints, for example a preferred engine or an expected input size.
- **Meaning:** none that binds. No predicate.

## 3. The outcome document

### 3.1 Shape

```json
{
  "contract": "eca.req.outcome",
  "version": {"major": 1, "label": "draft.1"},
  "status": "met" | "unmet" | "rejected",
  "unmet": ["accuracy", "..."],
  "result": "<eca.xf VALUE in diagnostic form, or absent>",
  "evidence": {
    "delta_fault":  {"hi": 1e-12, "derivation": "modelled"},
    "elapsed_ns":   {"hi": 41000000, "derivation": "measured"},
    "energy_j":     {"hi": 1.9, "derivation": "modelled", "accounting": "rapl-attributed"},
    "peak_bytes":   {"hi": 52428800, "derivation": "measured"},
    "determinism":  {"level": "replayable", "derivation": "claimed"},
    "integrity":    {"level": "verified", "independent": true, "k": 1},
    "domains_used": ["local"],
    "versions_used": {"eca.xf": [{"major": 1, "label": "draft.1"}]},
    "guarantee":    {"kind": "reserved"}
  }
}
```

- Every quantity is an upper bound (`hi`) with a derivation. The doc's "every value carries a bound" applies to evidence too.
- `elapsed_ns` covers `t_in` to the moment this document was produced. Delivering it is the coordinator protocol's commit step.
- Evidence members MAY be omitted when the requirement does not constrain them. A predicate whose evidence is missing fails.

### 3.2 Consistency predicate

An outcome is *consistent* with its requirement iff:
1. `status = met` ⇔ every `Sat_f` holds (§4) ⇔ `unmet` is empty;
2. `status = unmet` ⇒ `unmet` lists exactly the fields whose predicate fails, in the order of §2;
3. `result` is present iff `status = met`, or `status = unmet` and `on_unmet = best_effort_with_bounds`;
4. `status = rejected` ⇒ no `result`, and `unmet` lists the fields admission found unsatisfiable.

A verifier of the coordinator checks consistency. It cannot check that a rejection was necessary.

## 4. SAT-ACC: the accuracy and reliability predicate (normative)

**Inputs:**
- the requirement's `accuracy` `(mode_R, sense_R, ν_R, G_R, ε_R)`, `reliability ρ` and `acceptable_uncertainty`;
- the committed `eca.xf` value `v̂`: its representation, data and bound `B`;
- the evidence `δ_fault`.

All arithmetic is BA64 (uncertainty §7). Element values are the denoted reals of `v̂`, converted to binary64. Float formats are exact. For `AFFINE`, `x = s·q` is computed as `up` or `down` of the product, whichever the step needs. Sums over a granule run in row-major element order.

SAT-ACC fails as soon as a step cannot conclude. A failure means "not shown", never "shown false".

0. If `accuracy = "any"`, accuracy and reliability hold.
1. Fail in any of these cases:
   - `B.kind = unknown`;
   - `B.kind = dist.moments`: v1 accepts moments only after the producer converts them to `prob.*` with uncertainty C9, because choosing `k` is a policy;
   - `B.kind ∉ acceptable_uncertainty.kinds`;
   - `B.sense ≠ sense_R`: converting between senses needs a condition bound the checker does not have;
   - any element of `v̂` is NaN or infinite (uncertainty Rule 1.4).

   If `sense_R = backward` (allowed only with `mode_R = abs`, `gran = tensor`): pass steps 3–6 iff `B.norm = ν_R` and both magnitudes `ε_A`, `ε_b` are `≤ ε_R`; then continue at step 7. A relative backward requirement needs the input norms, which the value alone does not carry (open issue Q-O7).
2. If `B.kind = exact`, set `ε'_g = 0` for every `g ∈ G_R` and `δ' = 0`, and go to step 6.
3. **Joint probability.**
   - `prob.*` with scope `each`: `δ = up(|G_B| · δ_B)` (C7b).
   - `prob.*` with scope `joint`: `δ = δ_B`.
   - `abs` or `rel`: `δ = 0`.
4. **To absolute, at the bound's own granules.** If `B` is `rel` or `prob.rel`, for each granule `g` of `G_B`, require `ε_g < 1` (else fail) and set `α_g = up(up(ε_g · νᵤ(v̂_g)) / down(1 − ε_g))` (C5a). Here `νᵤ` is an upper bound of the granule norm. Otherwise `α_g = ε_g`.
5. **To the requirement's granules and norm.**
   - **Canonical partitions.** First canonicalize both partitions: a scalar's partition is `tensor`; a block whose dimensions are all 1 is `element`; a block whose every dimension is ≥ the tensor's is `tensor`.
   - (a) If `G_B = G_R` after canonicalization:
     - and `ν_B = ν_R`: `ε'_g = α_g`, with no arithmetic (C2);
     - otherwise `ε'_g = up(c_g · α_g)`, with `c_g` from C3 for `ν_B → ν_R` and `m` the size of granule `g`. `c = √m` is computed as `sqrt_up(m)`, and `c = m` exactly.
   - (b) Otherwise, go through elements (C4a, then C4b). Each element `i` gets `α_{g(i)}`. Then for each `h ∈ G_R`, using sums in element order:
     - `max`: `ε'_h = max_{i∈h} α_{g(i)}`;
     - `l1`: `ε'_h = sum_up(α_{g(i)})`;
     - `l2`: `ε'_h = sqrt_up(sum_up(mul_up(α_{g(i)}, α_{g(i)})))`.
   - (c) If `mode_R = rel`: for each `h`, compute `n_h = ν_down(v̂_h)`, a lower bound of the granule norm. Require `n_h > ε'_h` (else fail), and set `ε'_h = up(ε'_h / down(n_h − ε'_h))` (C5b).
   - If `G_R` is a block shape whose rank differs from the value's, fail.
6. **Compare:** for every `h ∈ G_R`, `ε'_h ≤ ε_R`, as an exact comparison of binary64 values.
7. **Reliability:** if `δ = 0` and `δ_fault.hi = 0`, it passes. Otherwise it passes iff `up(δ + δ_fault.hi) ≤ down(1 − ρ)`. With `ρ = 1` that is never true, as intended.
8. **Derivation:** `min(B.derivation, δ_fault.derivation) ≥ min_derivation`, in the order `claimed < modelled < measured < certified`.

Accuracy and reliability are met iff steps 0–8 all pass. The predicate reports `accuracy` as the unmet field when steps 1–6 or 8 fail, and `reliability` when step 7 fails.

**Soundness.** Each step is one of the conversions proved in uncertainty §5. BA64 rounds every computed bound upward and every needed lower bound downward; steps that need no arithmetic perform none, so a bound already in the requirement's form is compared exactly. So if SAT-ACC passes and the assumptions of the derivations hold, the requirement holds (uncertainty Proposition 8.6). `[reasoned]`

**Determinism.** Every step is a fixed sequence of correctly rounded IEEE operations in a fixed order, so all conforming implementations give the same verdict. `[reasoned]`; conformance vectors S01–S24 check it.

**Conservatism.** SAT-ACC can fail where a cleverer argument would succeed. Path (b) is loose for coarse-to-coarse conversions; step 1 refuses `dist.moments`. That is the price of a predicate every implementation computes identically. A producer that wants to pass should state its bound in the requirement's own form.

## 5. Resource predicates

Each fails if its evidence is absent, or if the evidence's derivation is below `resource_min_derivation`:

| Field | Predicate |
|---|---|
| `deadline` (hard or soft) | `elapsed_ns.hi ≤ D` |
| `energy` | `energy_j.hi ≤ J` |
| `memory` | `peak_bytes.hi ≤ M` |

## 6. Conformance

`vectors/vectors.json` holds two categories:
- **`document`:** a requirement or outcome document, with the expected verdict: valid, or the error `E_SCHEMA`, `E_UNKNOWN_CRITICAL` or `E_VERSION`.
- **`satisfaction`:** a requirement, an outcome and an `eca.xf` stream holding the result value, with the expected `{"met": bool, "unmet": [...]}`. `met` is the conjunction of the §2 predicates (consistency, §3.2, aside), and `unmet` lists failing fields in §2 order.

The reference runner is `ref/check_req_vectors.py`.

## 7. Open issues

| # | Issue |
|---|---|
| Q-O1 | An `eca.xf` record binding for both documents, so requirements travel with values on the fast path |
| Q-O2 | Requirements over several results (joint accuracy, a deadline for a group) |
| Q-O3 | Distributional requirements for sampling engines (uncertainty O1) |
| Q-O4 | Per-granule tolerances (an `eps` array) |
| Q-O5 | Who computes `δ_fault`, and from which evidence (limits L1, L3) |
| Q-O7 | Relative backward-error requirements, which need the input norms `‖A*‖`, `‖b*‖` |
| Q-O6 | Requirements stated by the supervisor itself (audit G6): a decision deadline and reliability for fault handling, which would make the supervisor the first latency-critical user of this contract (audit G2) |
