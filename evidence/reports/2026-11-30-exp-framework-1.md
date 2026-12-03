# Experimental framework report 1 (interim)

- **Date:** 2026-11-30
- **Workstream:** exp-framework, branch `ws/exp-framework`
- **Design doc:** Markdown and PDF exports dated 29 Nov 2026. The exports show no revision number and the live artifact was inaccessible.
- **Status:** Execution paused near the run quota. The results below were committed. Interpretation and the full report were pending.

## Done (first milestone)

- **Measurement log v1:**
  - `evidence/measurement-log/schema/v1.json` and the README, with the migration note;
  - validator, query and cost-model view: `python3 -m sq0h.mlog ...`.

  The v0 survey of all 151 existing records found:
  - 18 wp1 records with no uncertainty bound;
  - 27 formal `interval.abs` records that are interquartile ranges, not bounds.
- **Runner:** `python3 -m sq0h.run <spec>`. It pins threads and versions, records seeds, does warm-ups, attaches a distribution-free or Clopper–Pearson interval to every output, checks host noise and appends validated v1 records.
- **Linear-solve verifier:** `sq0h/verifiers/linsolve.py`, the three `eca.verifier` draft.1 methods.
  - Its BA64 bound arithmetic was written from the spec text alone, and matches formal's 15 linear-solve conformance vectors bit for bit.
  - Its cost is `M-exp-framework-0001`–`0060`. In this Python vehicle every route costs more than the LAPACK solve: certified backward 1.6–19×, certified forward up to 1124×.
  - The mutation campaign (6,000 trials) is in the records after `M-exp-framework-0060`.
- **Held-out linear systems:** `linsys-heldout-v1` is committed by SHA-256 in `evidence/workloads/heldout/commitments.jsonl`. The secret bundle is in this session's scratchpad, which is ephemeral; if it is lost, the set is void.
- **Proposals:**
  - `architecture/proposals/2026-11-30-exp-framework-gate1-harness-interface.md`;
  - `architecture/limits-register/proposals/2026-11-30-exp-framework-entries.md`.

## Decisions recorded on 2026-11-30

See the [decision register](../../architecture/decisions/README.md).

- **D-exp-framework-01:** hypervisor-state faults are excluded from Gate 1's recovery criterion and kept as a separate resilience investigation.
- **D-exp-framework-02:** QEMU gdbstub injection is accepted for Gate 1, with the shared-emulator dependency and the limits of independence documented.
- **D-exp-framework-03:** the held-out seed is kept privately and separately: the session scratchpad, plus a copy sent to the owner as a private attachment. A Drive copy was attempted and failed.
- **D-exp-framework-04:** investigate verification economics at equivalent guarantees. The Python measurements are not limits, so limits proposal X1 is withdrawn.

## Correction: independence of this verifier (D-ref-impl-01)

Earlier text and tests leaned on the lineage string `sq0-harness-verifiers` differing from `sq0-ref-impl`. Under the owner's rule (D-ref-impl-01), a lineage label does not establish independence. Derived from the runtime, this verifier shares with ref-impl's engines:
- the host and the Python interpreter;
- numpy;
- LAPACK, through numpy and scipy;
- the authoring model family.

What follows, per fault model:
- The **certified** routes depend on LAPACK only for the approximate inverse R. A wrong R can only make θ ≥ 1, which makes the route inapplicable, never unsound `[reasoned; conditional on correct execution of the verifier; the campaign bounds the observed unsound rate at ≤ 0.15%, it does not show it to be zero]`. They are not independent of shared-host faults or interpreter defects.
- The **modelled** route uses LAPACK's `dgecon`, so it is not independent of a LAPACK-based producer against LAPACK defects.
- No failure-correlation measurement against ref-impl exists yet. Until one does, report "not independent".

The vector test `test_independence_vectors` checks only the draft's string rule. It is not evidence of independence.

## 6. Plan: verification economics at equivalent guarantees (D-exp-framework-04)

**Rule for every comparison.** Methods are compared only when they establish the same statement: same sense, kind, norm, granularity and derivation, and the same δ for probabilistic ones. Each record separates the method's cost from the vehicle's: interpreter overhead, layout, threads.

Candidates, by the guarantee they keep:
1. **Same method, better vehicle.** A compiled canonical-order BA64 kernel, vectorized across independent sums, which Rule 7.1 allows. This measures how much of today's 1.6–1124× is Python.
2. **Reproducible summation** (ReproBLAS-style `[unverified]`). Bit-identical blocked or parallel sums, if compatible with directed rounding. This would remove X1's premise.
3. **Amortization.** The certified forward check's O(n³) part (θ and ‖R‖) depends on A only. Across k right-hand sides, or across refinement iterates (VI-O2), the per-solve cost falls to O(n²).
4. **Reusing the producer's work: an assurance trade-off, not free** (D-exp-framework-04, amendment 1). The two cases differ:
   - **R carried in the evidence** (certified forward route). θ and ‖R‖ are recomputed rigorously from R and A, so a wrong R cannot make the bound unsound. Only applicability depends on the producer: a bad R gives θ ≥ 1, so `unknown`. Soundness keeps its independence, availability does not. A producer can also choose an R that makes the check inapplicable, which is a denial-of-verification path.
   - **Producer's LU** (`residual-condition-estimate`, `needs: factorization`). `dgecon` estimates ‖A⁻¹‖ from the factors it is given. Factors of the wrong matrix, or factors with the very defect that spoiled the solution, corrupt the estimate itself. The verifier's error then correlates with the producer's, so the bound's (modelled) validity depends on the evidence. In `M-exp-framework-0001`–`0060`, the `ce_givenLU` rows record the cost of this route, not of an independent check.
   - **Evaluation.** Pair the savings with a corrupted-evidence campaign: wrong pivots, a factorization of a perturbed A, factors from the faulty solve. Measure how often the verifier passes a bad result *because* the evidence was bad, compared with the self-factoring route, with Clopper–Pearson intervals.
   - **Proposed to formal:** `architecture/proposals/2026-11-30-exp-framework-verifier-evidence-trust.md`.
5. **Tighter bounds for the same cost.** A residual in double-double or another higher precision (audit B4). The campaign showed that a binary64 residual makes the certified bound roughly equal to the a priori model; that is why CE had a 100% false-alarm rate.
6. **Probabilistic verification** (VI-O4): Freivalds-style randomized checks and random projections. These give `prob.*` statements, so they are compared only at matched δ and charged for their randomness requirements (R-SELECT, fresh seeds).
7. **Verification per granule or per block.** Check only the granularity the requirement names.

**Outputs:**
- a cost-model view of cost ratio against statement strength per method and vehicle;
- limits-register proposals only where a lower bound is proved or measured independently of the vehicle.

## Not done

- Code-mutant power check: written, not run.
- Descriptor with measured cost models.
- ref-impl plug-in test.
- Null calibration of the noise detector. The drift check flagged `M-exp-framework-0037`–`0044` and `0053`–`0060` as noisy, possibly because of cache effects.
- Re-measuring cost for verifier 0.1.1.
- Gate 1 injector prototype: **fixed 2026-12-02.** The target printed nothing because the old linker script left `.note.gnu.build-id` at 0x80200000, where OpenSBI jumps, so the hart executed note bytes. The prototype now works end to end (`implementation/harness/sq0h/gate1/README.md`).
- Patch-policy conformance tests, research log, coordination file.
