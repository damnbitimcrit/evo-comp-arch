# Limits register: proposed entries from the Formal architecture workstream

- **Date:** 2026-11-30
- **Session:** `formal`
- **Status of every entry:** Proposed. Adoption into the doc's register is the owner's call.
- **Format:** [`../README.md`](../README.md). Machine-readable copies are in [`../register.json`](../register.json).

L1–L6 are audit section I, written out in full. L7–L11 are new and come from this workstream's drafts and measurements.

The doc has four categories: physical limit (established), mathematical impossibility, engineering constraint (current) and open question. L4 and L5 fit none of them cleanly. Each is a *theorem* that bounds what is achievable without being an impossibility, so this file uses a fifth category, **mathematical result**, which is itself a proposal (see the README).

Evidence tags: `[source]`, `[computed]`, `[measured]`, `[reasoned]`, `[unverified]`. Citations marked "pending" are being checked against primary sources by the citation workflow recorded in `evidence/research-log/formal.md`.

---

## L1. Rollback detection coverage

| | |
|---|---|
| **Category** | Engineering constraint (current) |
| **Rules out** | Recovering, by ROLLBACK, a fault that is never detected; and recovering one whose corruption predates the oldest retained checkpoint. The first is committed as silent data corruption. The second is restored rather than repaired, and then either masked or misattributed |
| **Rests on** | Trap-based detection: ROLLBACK runs only when something traps. A finite checkpoint retention window |
| **Stays open** | Detection that does not rely on traps: redundant execution, checksums on data and snapshots, invariant monitors (wp1's silent-corruption proposal). K ≥ 2 checkpoint generations sized from measured detection latency |
| **Evidence** | Audit C4 `[reasoned]`. RISC-V integer divide-by-zero gives a defined result without trapping (`M-lead-0004` `[measured]`; owner decision D14), so the same fault class traps on one ISA and not on another. Detection coverage is a measured quantity per ISA and fault class, not an assumption |
| **Bears on** | Gate 1 (owner decision D4: independent injection including non-trapping faults); `eca.req` `reliability` (the coordinator's `δ_fault` must include undetected faults) |

## L2. Output-commit latency

| | |
|---|---|
| **Category** | Engineering constraint (current) |
| **Rules out** | Externally visible latency below the checkpoint interval plus the commit time, for outputs held until the next checkpoint so that a rollback never has to un-send them |
| **Rests on** | The rule never to externalize unverified state, applied by buffering |
| **Stays open** | Output classes that are idempotent or compensable (owner decision D12: investigate a universal commitment mechanism; wp1's effect-commitment proposal); adaptive checkpoint intervals (doc open decision 4); speculation with rollback of effects where the receiver cooperates |
| **Evidence** | Audit L2 `[reasoned]`. Remus's output buffering is the classic instance `[unverified; prior-art F2]` |

## L3. Attribution needs replay

| | |
|---|---|
| **Category** | Engineering constraint (current) |
| **Rules out** | Concluding that "the fault follows the code" from a re-run that is not deterministic. After rollback, timer interrupts, input order and DMA timing differ, so the re-run may not reach the same code at all |
| **Rests on** | Nondeterministic inputs to the re-execution |
| **Stays open** | Deterministic record and replay (ReVirt-style `[unverified; F2]`); attribution reported as a probability with a stated statistical power |
| **Evidence** | Audit C5 `[reasoned]`. The `eca.engine` `replay` property (`none` < `log-required` < `seed+version` < `seed`) and the `eca.req` determinism levels make the same distinction for computation |

## L4. A residual certifies backward error, not accuracy

| | |
|---|---|
| **Category** | Mathematical result |
| **Rules out** | Certifying *forward* error, which is what the requirement contract calls accuracy, from a residual alone |
| **Rests on** | Perturbation theory for linear systems. A residual `r = b − Âx̂` gives the normwise backward error exactly (Rigal–Gaches), at O(n²). The forward error satisfies `‖x̂ − x‖ ≤ ‖A⁻¹‖ ‖r‖` and, to first order, `forward ≤ 2κ(A)·backward`, so it needs `‖A⁻¹‖` |
| **Stays open** | Stating the requirement as backward error (`eca.req` `sense: backward`); a certified upper bound on `‖A⁻¹‖` from an approximate inverse (O(n³); `eca.verifier` method `residual-approx-inverse`); a modelled bound from an O(n²) condition *estimate*. The estimate is a lower bound on the true norm and so cannot certify (method `residual-condition-estimate`) |
| **Evidence** | `architecture/spec/uncertainty.md` Theorems 6.1–6.2 `[reasoned]`, with exact-arithmetic falsification tests passing (`architecture/spec/uncertainty/test_reference.py` `[computed]`). The test `test_inverse_estimate_is_not_an_upper_bound` shows a one-probe estimate a thousand times below the true norm on a nearly singular 2×2 matrix `[computed]`. Higham, *Accuracy and Stability*, Thm 7.1 and 7.2 `[source: pending citation check]` |

## L5. Iterative refinement converges only for `κ(A)·u_f` sufficiently below 1

| | |
|---|---|
| **Category** | Mathematical result |
| **Rules out** | Classical iterative refinement from a factorization at unit roundoff `u_f` when `κ(A)·u_f ≳ 1`. For an analog engine with about 6–8 effective bits (`u_f ≈ 2⁻⁷`), that means `κ` up to roughly 100 |
| **Rests on** | The rounding-error analysis of iterative refinement |
| **Stays open** | GMRES-based refinement, which uses the low-precision factors as a preconditioner and extends the range `[source: pending citation check, Carson & Higham 2017, 2018]`; using the analog result as a seed or preconditioner rather than as a factorization; the no-seed baseline, which measures whether a seed helps at all |
| **Evidence** | Audit B4 `[reasoned]`. It bounds which seeds are useful in the first hybrid. It is not a composition rule: uncertainty Theorem 6.1 bounds the final iterate a posteriori whatever path produced it |

## L6. A system cannot certify its own soundness

| | |
|---|---|
| **Category** | Mathematical impossibility |
| **Rules out** | A consistent, recursively axiomatized system strong enough for arithmetic proving its own consistency (Gödel II), or trusting its own successor's soundness by its own proof (Löb's theorem; the "Löbian obstacle") |
| **Rests on** | Consistency and sufficient strength of the system. The results do not rule out an external or strictly smaller trusted base checking a larger system |
| **Stays open** | An external or strictly smaller trust base; bounded properties checked by decision procedures; staged, reversible adoption that limits the damage when a verifier is wrong (doc: "Verification is evidence, not proof") |
| **Evidence** | Audit B10 `[reasoned; precise sources unverified, prior-art F14]`. The coordinator model's `unsound-verifier` mutant shows concretely that every protocol guarantee is conditional on the verifier being sound (`M-formal-0042` `[computed]`). The meta-architecture's verify-pass gate requires a different lineage, which is a necessary condition for independence, not a sufficient one |

---

## L7. Certified forward error for a linear solve costs a cubic-time step today (new)

| | |
|---|---|
| **Category** | Open question (provisional; see Evidence) |
| **Rules out** | (as far as known) A *certified* forward-error bound for a general dense `n × n` linear solve at O(n²) cost, which is the cost of the residual. Every certified route in this workstream's registry needs an O(n³) step (an approximate inverse and `‖I − RA‖`). The O(n²) routes are modelled, not certified |
| **Rests on** | The need for a guaranteed **upper** bound on `‖A⁻¹‖` (L4). Known cheap estimators give lower bounds |
| **Stays open** | Whether a matching lower bound on the cost exists. A published complexity result on computing error bounds (Demmel, Diament, Malajovich, *Found. Comput. Math.* 2001) is relevant; until it is read, this stays an open question, not a result. Structured matrices (triangular, diagonally dominant, SPD with a certified Cholesky) can have cheaper certified bounds |
| **Evidence** | `eca.verifier` §4 method costs `[reasoned]`; uncertainty §6.3 `[reasoned]`; the citation `[source: pending citation check]` |
| **Why it matters** | Doc principle 5 says "Verification must cost less than the computation it checks". For linear solves, *certified accuracy* costs about as much as the solve. Only *certified backward error* is cheap. The requirement contract therefore lets the program choose the sense |

## L8. The waist has a per-value floor that dominates scalars (new)

| | |
|---|---|
| **Category** | Engineering constraint (current) |
| **Rules out** | Moving individual scalars across the self-describing waist at fast-path rates without the metadata costing several times the payload. Measured for `eca.xf` 1.0.0-draft.1: a binary64 scalar costs 67 bytes with inline metadata, 33 with stream references and a 1-byte bound, and 28 with references and an `exact` bound. The payload is 8 bytes |
| **Rests on** | Three choices: every message self-describes (type, version, length); every value carries a representation tag, a bound and provenance (doc: Uncertainty everywhere); and canonical, unambiguous framing |
| **Stays open** | Values crossing as tensors: with a tensor-level bound the overhead is 0.79% for 1,000 elements and 0.0009% for 10⁶. Batching scalars into vectors. Stream-scoped defaults (a default bound and provenance per stream), a candidate for draft.2. Per-element bounds in the 1-byte `e8` form (12.5% for binary64 data) rather than binary64 (100%) |
| **Evidence** | `M-formal-0001` to `M-formal-0013` `[measured]`; command `python3 evidence/scripts/formal_xf_overhead.py` |
| **Why it matters** | The doc's own risk: "If the contracts add measurable overhead on fast paths, engineers will route around them." The supervisor's Tier 1 decisions (audit G2) are scalar-sized. They will need the batched or default-context form |

## L9. Negotiation cannot detect a peer that lies about its own capabilities (new)

| | |
|---|---|
| **Category** | Mathematical impossibility (within the protocol model) |
| **Rules out** | Any version-negotiation protocol without external attestation forcing a peer to use the highest version it really supports. A peer's offer is its own claim, and "does not support v2" and "claims not to support v2" produce identical transcripts |
| **Rests on** | Offers being self-reports; no external evidence about the peer's implementation |
| **Stays open** | Floors: a requirement sets a minimum version, and negotiation fails rather than degrades (`eca.req` `min_versions`, `eca.xf` §8, vector N04). Attestation of the peer's implementation. Measurement of peers over time |
| **Evidence** | `eca.xf` §8.4 `[reasoned]`. A transcript MAC (TLS 1.3's pattern) defeats third parties who strip versions, not the peer itself `[source: pending citation check, RFC 8446]` |

## L10. Run-to-run determinism excludes adaptation driven by timing (new)

| | |
|---|---|
| **Category** | Mathematical impossibility (a logical consequence) |
| **Rules out** | Bitwise run-to-run reproducibility of a result when the coordinator's choices depend on elapsed time, load or any other quantity that varies between runs. Examples: re-planning on a stall, switching engines when a deadline nears |
| **Rests on** | Nondeterministic timing as an input to the plan |
| **Stays open** | Adaptation driven only by values (convergence tests on the iterates); recording the coordinator's decisions so that the run is *replayable* rather than run-to-run reproducible (`eca.req` `determinism: replayable`) |
| **Evidence** | `eca.req` §2.6 `[reasoned]` |
| **Why it matters** | The doc asks for both adaptive execution and a determinism requirement. Both are available, but a program asking for `run-to-run` constrains the coordinator's policy, and the contract says so |

## L11. Implementations agree on verdicts only if bound arithmetic is fixed, at a small cost in tightness (new)

| | |
|---|---|
| **Category** | Engineering constraint (current) |
| **Rules out** | Bitwise agreement between independent implementations of a satisfaction predicate together with the tightest possible directed rounding. The fixed rule `nextUp(RN(·))` is sometimes one ULP looser per operation than `RU(·)` |
| **Rests on** | IEEE 754 correctly rounded `RN`; the decision that a predicate must give one verdict everywhere |
| **Stays open** | Exact rational arithmetic where cost allows. Avoiding arithmetic when the bound is already in the requirement's form (SAT-ACC step 5a does this, so equality cases compare exactly) |
| **Evidence** | `architecture/spec/uncertainty.md` §7 `[reasoned]`. The requirement vectors S02, S06 and S07 show the boundary behaviour `[computed]` |

---

## Update, 2026-11-30 (later the same day), after the citation check

Appended rather than edited in place. Sources are in `evidence/reports/2026-11-30-formal-1-citations.json`.

- **L4:** the cited theorems are confirmed. Rigal–Gaches holds for any vector norm with its subordinate matrix norm and tolerances `E = A`, `f = b`. With `E = |A|` it can fail for the 2-norm. Higham's survey, Thm 2.1 `[source]`. HPL-MxP's acceptance test is a backward-error test, `< 16` in units of `n·ε` `[source: arXiv:2509.19618]`. LAPACK documents its forward-error output `FERR` as "an estimated upper bound" `[source: dgerfs.f]`.
- **L5, corrected:** for refinement from LU factors at `u_f`, convergence needs roughly `κ(A)·u_f ≪ 1`, with a factor `3n` and the growth factor, and the condition is **sufficient, not necessary**. The limiting accuracy depends on the working and residual precisions, not on `u_f`. GMRES-IR, with residuals at `u²`, extends the forward-error range to about `κ ≲ min(u^{−1/2} u_f^{−1}, u^{−1})` up to constants. A 2024 analysis by the same group corrects an over-optimistic backward-error assumption of the 2018 paper `[source: Carson & Higham 2018; Higham & Mary 2022; Amestoy et al. 2024]`.
- **L7, now cited:** Demmel, Diament and Malajovich (*Found. Comput. Math.* 1, 2001) show, under technical assumptions in the bit-complexity RAM model over rational or algebraic numbers, that "computing even a coarse error bound for the solution of a triangular system of equations costs at least as much as testing whether the product of two matrices is zero", a problem conjectured to be as hard as matrix multiplication `[source: abstract only]`. Proposed category change: **open question → mathematical result (conditional on a complexity conjecture)**. Not ruled out: *probabilistic* certification. Freivalds-style randomized checks of matrix products run in O(n²) `[unverified: Freivalds 1977 not read]`, and the uncertainty spec's `prob.*` kinds with `certified` derivation can carry their result. This is open issue VI-O4.
- **L9:** cite RFC 9846 (July 2026), which obsoletes RFC 8446, for the Finished-MAC downgrade protection. RFC 9368 validates version information during the authenticated handshake `[source]`.
