# ECA engine descriptor (`eca.engine`)

| | |
|---|---|
| **Contract** | `eca.engine`, major version 1 |
| **Revision** | 1.0.0-draft.1; on the wire `(major 1, label "draft.1")`. See [Changelog](CHANGELOG.md) |
| **Lifecycle status** | Experimental (draft). Adoption requires a recorded [project decision](../../decisions/README.md) |
| **Schema** | [`schema.json`](schema.json) (JSON Schema 2020-12) |
| **Conformance vectors** | [`vectors/vectors.json`](vectors/vectors.json) |
| **Executable parts** | [`ref/descriptor.py`](ref/descriptor.py): document check, cost-bound evaluation, derivation cap |
| **Depends on** | `eca.spec.uncertainty` 1.0.0-draft.1, `eca.xf` 1.0.0-draft.1 (representation names, `PROV.producer`) |
| **Answers** | Doc: "Discoverable"; the engine-descriptor row of the contract table; "A reference emulation for every engine". Audit B9 (replay), C8 (a descriptor is a claim), C15/G5 (one queue contract for every Tier 2 backend) |

## 0. What this fixes and what it leaves free

**Fixes:** how an engine announces what it can do, at what cost and with what error, how far each of those statements can be trusted, what it offers to verifiers, and how its results can be replayed.

**Leaves free:** the engine's substrate and internals. A descriptor never says *how* an engine computes, only what it computes, what that costs and how wrong it can be.

## 1. Encoding and the must-understand rule

A descriptor is a JSON object, with the same encoding rules as `eca.req` §1:
- every member outside `advisory` is must-understand;
- a reader rejects unknown members with `E_UNKNOWN_CRITICAL`;
- a reader rejects an unsupported `version` with `E_VERSION`;
- a reader rejects structural errors with `E_SCHEMA`.

The rule matters most here. A descriptor field that *restricts* an operation (a precondition, a size limit) would be dangerous to ignore, because a coordinator that skipped it would route work the engine cannot do correctly (`eca.xf` Rule 5.1). An engine that wants older coordinators to keep using it publishes a descriptor in the oldest version that can express it.

## 2. Top-level fields

| Field | Type | Meaning |
|---|---|---|
| `contract`, `version` | as `eca.req` | — |
| `id` | 32 hex digits | The engine's 128-bit identifier, as it appears in `eca.xf` `PROV.producer` |
| `name` | string | Human-readable |
| `implementation` | `{lineage, version, source?}` | `lineage` names the implementation family. Two components with the same lineage are *not* independent, whatever their ids (verifier interface §3). `source` is a URL or content hash of the published source (doc principle 9) |
| `substrate` | string | Informative only (for example `cpu`, `analog-crossbar`, `emulator:analog`) |
| `emulates` | string (optional) | For a reference emulator, the `id` of the physical engine it emulates. Doc: "A reference emulation for every engine" |
| `trust_domain` | string | Used by `eca.req` `confidentiality` |
| `contracts` | `{name: [version…]}` | The contract versions the engine speaks, for `eca.xf` negotiation |
| `operations` | array of operation entries (§3) | What the engine computes |
| `advisory` | object | Safe-to-ignore |

## 3. Operation entries

Each entry describes one operation that the engine implements.

| Field | Type | Meaning |
|---|---|---|
| `op` | string | A name from the operation registry (§4) |
| `inputs`, `outputs` | arrays of `{name, reprs, max_dims?}` | Accepted and produced representations, as `eca.xf` etype names. `max_dims` caps each dimension |
| `preconditions` | array of strings | Conditions on inputs the engine relies on, from the registry's list for the op (for example `square`, `nonsingular`, `spd`). Must-understand: a coordinator MUST NOT route an input that violates one |
| `error_model` | object (§5) | How wrong the output can be |
| `cost_model` | object (§6) | What one execution costs |
| `replay` | `none` \| `log-required` \| `seed+version` \| `seed` | What reproducing an output needs (§7, audit B9) |
| `verification_hooks` | array of strings (§8) | What the engine exposes to verifiers |

## 4. Operation registry (v1)

Every operation is named, has exact real semantics (the reference of its output, uncertainty §1), size variables for cost models, and the composition rule that propagates input bounds through it.

| `op` | Inputs → output | Exact semantics | Size variables | Composition rule (uncertainty spec) | Preconditions it may declare |
|---|---|---|---|---|---|
| `arith.add` | `a, b` (same shape) → `y` | `y = a + b` | `n` (elements) | R-ADD | — |
| `arith.mul` | `a, b` (same shape) → `y` | `y = a ⊙ b` | `n` | R-MUL | — |
| `linalg.matvec` | `A` (m×n), `x` (n) → `y` (m) | `y = A x` | `m`, `n` | R-MATVEC | — |
| `linalg.matmul` | `A` (m×k), `B` (k×n) → `C` | `C = A B` | `m`, `k`, `n` | R-MATVEC column by column | — |
| `linalg.solve` | `A` (n×n), `b` (n) → `x` | `A x = b` | `n` | Theorem 6.1 (forward), Theorem 6.2 and the backward rule (backward) | `square`, `nonsingular`, `spd` |
| `convert` | `x` → `y` (other representation) | `y = x` | `n` | R-CONVERT | — |

The registry grows by minor revisions. An engine that implements an operation not in the registry describes it under a name with a `x-<vendor>.` prefix. Such an operation has no composition rule, so its outputs carry the bound the engine itself reports, and nothing is propagated through it.

## 5. Error model

An error model states the **local error** `λ` of uncertainty §6.1: how far the output is from the exact operation applied to the inputs the engine actually received.

```json
{"family": "ieee-rn", "params": {"u": 1.1102230246251565e-16}, "provenance": "measured", "evidence": ["M-exp-framework-0012"]}
```

| `family` | `params` | Local error it states | Bound kind and best derivation |
|---|---|---|---|
| `ieee-rn` | `u`, `eta` | The binary floating-point formulas of uncertainty §6.2 for the op (add, mul, matvec; matmul per column; convert) | `abs` per element; `certified` |
| `bounded` | `abs ≥ 0`, `rel ≥ 0` | `|λᵢ| ≤ abs + rel · |ŷᵢ|` | `abs` per element; `certified` if the engine proves it, else as provenance allows |
| `gaussian-noise` | `sigma_abs`, `sigma_rel`, `bias`, `corr` | `λᵢ` has mean bounded by `bias` and standard deviation at most `sigma_abs + sigma_rel · sᵢ`. Here `sᵢ = (|Â||x̂|)ᵢ` for matvec and `|ŷᵢ|` otherwise | `dist.moments` (`family = gaussian`); `modelled` |
| `empirical` | `eps_rel`, `eps_abs`, `delta` | `P[|λᵢ| ≤ eps_abs + eps_rel·|ŷᵢ|] ≥ 1 − delta` for each element, estimated from measurements | `prob.abs`, scope `each`; `measured` |
| `unknown` | — | Nothing | `unknown` |

**Rule 5.1 (a descriptor is a claim; audit C8).** Every error model carries `provenance` ∈ {`claimed`, `measured`}. `measured` requires a non-empty `evidence` list of measurement-log IDs. A bound computed from an error model gets the derivation `cap(family, provenance)`:
- `provenance = claimed` gives at most `claimed`, whatever the family;
- `provenance = measured` gives the family's best derivation from the table.

`cap` is in `ref/descriptor.py` and in the vectors. The coordinator therefore never treats an engine's unmeasured self-description as more than a claim. Measurement promotes it, and a verifier on the result can replace it altogether.

## 6. Cost model

```json
{"time_ns":      {"terms": [{"coef": 2000, "pow": {}}, {"coef": 1.5, "pow": {"m": 1, "n": 1}}]},
 "energy_j":     {"terms": [{"coef": 3e-9, "pow": {"m": 1, "n": 1}}]},
 "memory_bytes": {"terms": [{"coef": 8, "pow": {"m": 1, "n": 1}}, {"coef": 8, "pow": {"n": 1}}]},
 "kind": "upper", "provenance": "claimed"}
```

- **Shape.** Each resource is a polynomial in the op's size variables: a sum of terms `coef · Π var^pow`, where `coef ≥ 0` and each `pow` is an integer ≥ 0. A missing resource is unknown.
- **`kind`.** `upper` means the polynomial bounds every execution of that size from above. `expected` means it estimates the mean. Only an `upper` model can size a reserve (coordinator protocol invariant I1). The doc's "Reserve first" needs a bounded fallback cost (audit B7), and this field says whether one exists.
- **`provenance`.** As in Rule 5.1, with the same `evidence` requirement.
- **Evaluation (normative).** For given sizes, evaluate each term in BA64 (uncertainty §7): start from 1, multiply by each variable `pow` times with `mul_up`, taking variables in bytewise order of their names, then `mul_up` by `coef`. Then sum the terms with `add_up` from 0, in the listed order. A deterministic evaluation lets the coordinator and an auditor agree on whether a reserve fitted.
- **Not included.** The cost of the contract layer itself (encoding and transfer) is not in an engine's model. It is measured separately, in the measurement log, as the waist's cost.

## 7. Replay

| `replay` | What reproducing an output needs | Determinism level it supports (`eca.req` §2.6) |
|---|---|---|
| `seed` | The inputs and the recorded seed, on any engine of the same `implementation.lineage` | `portable` |
| `seed+version` | The inputs, the seed and the same `implementation.version` | `run-to-run` |
| `log-required` | A log of the physical noise or nondeterministic events, kept by the coordinator | `replayable` |
| `none` | Cannot be reproduced | `none` |

The order is `none < log-required < seed+version < seed`. A plan's determinism is the minimum over its steps. Audit B9 records that seed replay holds only with fixed library versions, random-number streams and reduction order; `seed+version` is the honest default for most digital engines.

## 8. Verification hooks

What the engine exposes so that *others* can check it:

| Hook | Meaning |
|---|---|
| `factorization-export` | It can hand out the factorization it used (for example LU factors), enabling an O(n²) condition estimate (uncertainty §6.3) |
| `deterministic-reexecution` | It reproduces outputs bit for bit on request (`replay` of `seed+version` or `seed`), enabling redundant checks |
| `self-check` | It reports its own residual or check. This is never an *independent* verification (verifier interface §3) |
| `attestation` | It signs its outputs with a key whose public part is in `advisory.attestation_key` |

## 9. Conformance

`vectors/vectors.json` holds three categories:
- `document`: validity, with the error code;
- `cost`: a descriptor, an op and sizes, giving the expected BA64 cost bound per resource;
- `cap`: an error-model family and provenance, giving the expected derivation cap.

## 10. Open issues

| # | Issue |
|---|---|
| E-O1 | Cost models that depend on more than size (condition number, sparsity, input values) |
| E-O2 | A queue or transport binding for engines behind a command interface (audit C15, G5): Tier 2 as an engine |
| E-O3 | How an engine's `measured` evidence is checked to be about *this* engine and version: a signed link between descriptor and measurement record |
| E-O4 | Error models for engines whose error depends on state (drift, temperature): time-varying descriptors and their re-measurement cadence |
