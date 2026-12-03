# ECA verifier interface (`eca.verifier`), minimal draft

| | |
|---|---|
| **Contract** | `eca.verifier`, major version 1 |
| **Revision** | 1.0.0-draft.1; on the wire `(major 1, label "draft.1")`. See [Changelog](CHANGELOG.md) |
| **Lifecycle status** | Experimental (draft). Adoption requires a recorded [project decision](../../decisions/README.md) |
| **Scope of this draft** | The first-milestone minimum, so that the Experimental framework session can build verifiers against it: what a verifier certifies, the bound kind it reports, its precision and its cost. The coordinator-protocol state machine that calls verifiers is a separate document (`architecture/spec/coordinator-protocol.md`) |
| **Schema** | [`schema.json`](schema.json) |
| **Conformance vectors** | [`vectors/vectors.json`](vectors/vectors.json) |
| **Depends on** | `eca.spec.uncertainty`, `eca.xf`, `eca.engine` (cost-model form, `implementation.lineage`) |
| **Answers** | Doc: the verifier-interface row; "Check cheaply, during execution"; "Verification is evidence, not proof". Audit B4 (forward vs backward error, verifier precision), B6, B8, C12 |

## 0. What this fixes and what it leaves free

**Fixes:** how a verifier announces what statement it can establish about a result, how strong that statement is, how precise its own arithmetic is and what the check costs; and what a verifier's answer means.

**Leaves free:** the checking method.

## 1. What a verifier is

A verifier `V` for operation `op` takes three things:
- a value `v̂` claimed to be `op`'s result;
- the inputs it was computed from, as `eca.xf` values named by `DIGEST`;
- the producer's claimed bound, if any.

It returns an `eca.xf` value whose `PROV.origin` is `verifier-output` and whose `PROV.producer` is `V`'s id. That value has the same `DATA` and `REPR` as `v̂`, and a `BOUND` that `V` *itself established*.
- The returned bound MUST hold, in the sense of its derivation, **without relying on any claim by the producer**. A verifier that merely restates the producer's bound is not a verifier.
- If `V` cannot establish a useful bound, it returns kind `unknown`. It does not fail silently.
- `V` MAY also attach a `VERIFIED` record to the original value. `verdict = pass` means the established bound is at least as strong as the producer's claim (uncertainty §5 implication). `fail` means it is not, which includes "could not tell".

**Verification is evidence, not proof** (doc). A verifier's derivation `certified` is conditional on the verifier being correct. Verifiers are themselves components with descriptors and measured defect rates (§5).

## 2. The verifier descriptor

JSON, under the same must-understand rules as `eca.engine` §1:

```json
{
  "contract": "eca.verifier",
  "version": {"major": 1, "label": "draft.1"},
  "id": "22222222222222222222222222222222",
  "name": "solve-residual-f64",
  "implementation": {"lineage": "sq0-harness-verifiers", "version": "0.1"},
  "trust_domain": "local",
  "checks": [{
    "op": "linalg.solve",
    "certifies": {"sense": "backward", "kind": "abs", "norm": "max", "gran": "tensor"},
    "derivation": "certified",
    "method": "residual-rigal-gaches",
    "precision": {"etype": "f64", "u": 1.1102230246251565e-16},
    "needs": ["inputs"],
    "cost_model": {"time_ns": {"terms": [{"coef": 4, "pow": {"n": 2}}]}, "kind": "upper", "provenance": "claimed"}
  }]
}
```

Each entry of `checks`:

| Field | Meaning |
|---|---|
| `op` | The operation whose results it checks (`eca.engine` §4) |
| `certifies` | The form of the statement it establishes: `sense`, `kind`, `norm`, `gran` (uncertainty §2–§3). This is the *bound kind it reports* |
| `derivation` | The strongest derivation its bounds carry. `certified` requires every hypothesis to be checked at run time and bound arithmetic rounded upward (uncertainty §4, §7) |
| `method` | A name from the method registry (§4), or `x-<vendor>.<name>` |
| `precision` | The unit roundoff `u` of the arithmetic the check itself uses, with the etype if it is a standard format (audit B4) |
| `needs` | Any of `inputs`, `factorization`, `reexecution`, `seed`: what it must be given |
| `cost_model` | As `eca.engine` §6, in the op's size variables. A verifier is useful only if its cost is below the computation's (doc: "Check cheaply") |

## 3. Independence

A verifier `V` is **independent** of a producer `P` iff the two have different `implementation.lineage` values. The requirement contract's `integrity.independent` uses exactly this test.

Distinct ids are not enough, because two builds of one codebase share its defects. [Details of an unresolved upstream issue are kept in the project's private repository.] Lineage is the unit that has to differ.

**Rule 3.1 (no self-certification).** A `self-check` hook (`eca.engine` §8) never counts as independent verification, whatever the lineage strings say. It is the producer's own claim.

## 4. Method registry (v1)

| `method` | `op` | Statement | Derivation | Cost | Notes |
|---|---|---|---|---|---|
| `residual-rigal-gaches` | `linalg.solve` | backward, `abs`, induced norm: `[ε_A, ε_b] = [η‖Â‖, η‖b̂‖]` with `η` from uncertainty Theorem 6.2, plus the input bounds by the backward composition rule | `certified` | O(n²) | Needs a residual precision `u_r` well below the solve's backward error, or the rounding term dominates. That is why `precision` is a field |
| `residual-approx-inverse` | `linalg.solve` | forward, `abs`, `max` (∞-norm), tensor: Theorem 6.1 with `‖Â⁻¹‖ ≤ ‖R‖/(1−θ)` | `certified` | O(n³) | The only certified forward route in this registry. Limit L4 |
| `residual-condition-estimate` | `linalg.solve` | forward, as above, with a Hager–Higham estimate times a stated safety factor in place of `‖Â⁻¹‖` | at most `modelled` | O(n²) given a factorization (`needs: factorization`) | The estimator is a lower bound on the true norm |
| `exact-recompute` | any | forward, `abs`, element: recompute in exact or interval arithmetic and compare | `certified` | ≥ the op's cost | Not cheap. Useful for small cases and for testing other verifiers |
| `redundant-execution` | any | as the second engine's own bound, intersected (uncertainty Rule 6.3) | the weaker of the two | ≈ the op's cost | Independent only across lineages |
| `patch-policy` | `supervisor.patch` (reserved) | — | `certified` for the policy it enforces | O(instruction) | Placeholder for the supervisor's patch checker (doc: "a length and policy check for a patch"); WP1 defines the op |

## 5. What a verifier must publish about itself

The doc treats verifiers as evolvable components that can carry defects. A verifier therefore SHOULD publish two kinds of evidence in the measurement log:
- its **detection rate** under mutation testing: known-bad results injected, catch rate measured (research log Q2);
- its **false-alarm rate**.

A verifier found defective after it has approved results invalidates every approval whose `VERIFIED` names its id or lineage. That is the re-verify set (research log Q3). This is why `VERIFIED` carries the verifier id.

## 6. Conformance

`vectors/vectors.json` holds two categories:
- **`document`**: descriptor validity;
- **`independence`**: two lineage strings and whether a `self-check` is involved, with the expected independence verdict.

The Experimental framework's linear-solve verifier is the first real implementation. Its own tests against seeded-wrong solutions are the substantive conformance check.

## 7. Open issues

| # | Issue |
|---|---|
| VI-O1 | A verifier's verdict on a *requirement* (combining SAT-ACC with its bound), returned in-flight for convergence monitoring |
| VI-O2 | Incremental verification of iterates: cheap residual updates across refinement steps |
| VI-O3 | Verifiers of verifiers: how mutation-test evidence becomes a derivation cap on a verifier's `certified` |
| VI-O4 | Probabilistic verifiers (for example Freivalds' check for matrix products), which give `prob.*` statements |
