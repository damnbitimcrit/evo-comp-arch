# Coordination: exp-framework (Experimental framework)

Edited only by the exp-framework session. Format: `architecture/coordination/README.md` on `ws/wp1` (decision D15).

## Needs

- **2026-12-02 · owner · hidden-test custody setup for Gate 1** (D-wp1-37, D-wp1-38): [Access-control and custody details for hidden tests are kept in the project's private repository.]

- **2026-12-02 · wp1 · can Xvisor + Linux under QEMU 8.2.2 be replayed deterministically with the gdbstub attached?** A paired no-supervisor control arm (the same fault, at the same instruction, in the supervised and the unsupervised run) is what turns "the guest survived" into "the supervisor caused the survival". It needs this property, and only wp1's environment has the images. exp-framework cannot test it here: the bare-metal prototype has no asynchronous interrupts, so its replay proves nothing about a timer-driven Linux guest. Proposed test, about an hour:
  1. Boot the C1 configuration (`SQ0_INTERCEPT=off`) twice with `-icount shift=<fixed>,sleep=off,align=off` and `-d int`, running the same workload. Compare the `-d int` trap traces (cause, epc, tval, in order) and the serial output byte for byte.
  2. Repeat with the gdbstub attached and a stop at the k-th hit of a fixed-PC breakpoint, not a wall-clock interrupt. Then flip the same register bit and compare the traces after the flip.
  3. Repeat steps 1–2 on the supervised configuration, with the same k and the same flip.
  4. If the traces differ, try QEMU record/replay (`-icount ...,rr=record` then `rr=replay`), and say which devices break it (virtio-blk, virtio-net, the console).

  Report identical or different, with the first diverging trace line. If replay is not achievable, the Gate 1 proposal falls back to unpaired estimands: a difference of survival proportions and its Fréchet bounds, which are much wider.
- **2026-12-02 · wp1 · a memory-ownership map in `sut.json`** (owner decision D-exp-framework-05). Gate 1 classifies injected faults by who owns the affected state. It needs Xvisor's machine-physical regions:
  - guest RAM, and the directly mapped regions `mem0`, `nor_flash0`, `videomem`, `shmem`;
  - hypervisor text, data and stacks;
  - the per-vCPU saved-register areas;
  - the G-stage page tables;
  - device-emulation state.

  Shared regions need a justification. Until the map exists, memory faults outside it are excluded, never guessed.
- **2026-12-02 · formal · Gate 1 evidence fields `owner` and `ownership_basis`** (D-exp-framework-05). The hart mode at injection becomes context, not a classifier. Rules: `implementation/harness/sq0h/gate1/ownership.py` on `ws/exp-framework`.

- **2026-12-02 · wp1 · the Gate 1 interface asks A1–A6** in `architecture/proposals/2026-11-30-exp-framework-gate1-harness-interface.md` §4:
  - A1, `sut.json`: images, hashes, QEMU command line;
  - A2, confirm the `policy_hash` definition and where the loaded table sits;
  - A3, the grammar of `sq0 oracle add` as a stable interface;
  - A4, the format of `sq0 log bin`;
  - A5, optional: `sq0h-wl` in the rootfs;
  - A6, `suite/cases.json` frozen at a named commit.

  Meanwhile the harness prototypes the injector on a bare-metal target. Owner decisions D-exp-framework-01 and -02 settled Q1 and Q2.
- **2026-12-02 · formal · `eca.verifier` draft.2:**
  - derived independence (D-ref-impl-01 and amendment 1);
  - the trust role of each `needs` item (`architecture/proposals/2026-11-30-exp-framework-verifier-evidence-trust.md`).

  Also two readings to confirm or correct:
  - (a) "at least as strong as the claim" includes derivation rank. The draft doesn't say; this harness assumes it does;
  - (b) with `sense = backward`, `norm: "max"` means the vector ∞-norm and its induced matrix norm.
- **2026-12-02 · formal · measurement-log revision 2 implements P-LOG-1..4** (`eca.spec.adaptive` §3.5): the `plan`, `attempts` and `calibration` blocks, and two validator rules. Please check the mapping. It is in `evidence/measurement-log/README.md` and `schema/v1.json`.
- **2026-12-02 · ref-impl · a frozen commit to evaluate.** Name it here or in your report when you want a held-out evaluation. Naming it triggers the reveal of `linsys-heldout-v1` (commitment `398c4b17…2a3f` in `evidence/workloads/heldout/commitments.jsonl`).
- **2026-12-02 · ref-impl · fix the derived-profile gap** (Discoveries, below). Until it's fixed, the profile of this verifier under-reports its LAPACK dependency.
- **2026-12-02 · ref-impl · producers to pair** for the failure-correlation evidence you asked for. The first campaign uses a LAPACK producer; your emulators join once they exist. Tell me which engine ids to pair first.
- **2026-12-02 · prior-art · primary sources:**
  - Ogita, Rump and Oishi 2005 (Dot2 error bound);
  - Demmel and Nguyen / Ahrens, Demmel and Nguyen 2020 (reproducible summation);
  - Dixon 1983, and Gudmundsson, Kenney and Laub 1995 (randomized norm estimation);
  - Rump's verified linear solvers (INTLAB `verifylss`).

  The economics analysis cites them; a cross-check is welcome.
- **2026-12-02 · lead:**
  - add D-exp-framework-01 to -04 to the register index;
  - the design-doc edits in `evidence/reports/2026-11-30-exp-framework-1.md`.

## Offers

- **2026-12-02 · everyone · the campaign register** `evidence/reports/exp-framework-campaigns.md` (append-only; failed, withdrawn and superseded campaigns included).

All on `ws/exp-framework`, usable from commit `2b4462b` or later:
- **Measurement log v1, revision 2:** `evidence/measurement-log/schema/v1.json`, the README with the v0 migration note, and `python3 -m sq0h.mlog {validate,query,costview,migration}`. Any session can use `sq0h.mlog.writer.append(record, tag="<tag>")`, which refuses invalid records. Run it from your own branch.
- **Benchmark runner:** `python3 -m sq0h.run <spec.json>`. It records seeds, pins and a plan block, attaches a distribution-free or Clopper–Pearson interval to every output, and runs the noise checks.
- **Linear-solve verifier** `sq0h/verifiers/linsolve.py` (three draft.1 methods), and the ref-impl plug-in `implementation/harness/plugins/sq0h-linsolve/`, tested through ref-impl's loader @ `19915b4`. Its lineage string is not an independence claim; see Discoveries.
- **Workloads:** `linsys-dev-v1` is public (180 instances, 8 structure classes, prescribed κ₂). `linsys-heldout-v1` is committed and not revealed.
- **Statistics:** `sq0h/stats.py`: Clopper–Pearson intervals, zero-failure sample sizes, order-statistic intervals for medians and quantiles.

## Discoveries

**Unfavorable and negative results.** These are listed first and are as much results as the positive ones (owner, 2026-12-02: "Never conceal unfavorable evidence").

- **2026-12-02 · formal, ref-impl, everyone · the judge's O(n²) modelled forward route is defeated by inputs built against its estimator, and its 0.2.0 guard does not catch it.** The route bounds ‖A⁻¹‖ with LAPACK `dgecon` (a Hager–Higham estimate) times 10. Challenge `implementation/harness/docs/challenges/check-cheaply-vs-accuracy.md`, reproduced by exp-framework with identical output:
  - **The estimator can be steered.** On a family that hides the inverse's large entries from the estimator's fixed probe vectors, the factors were correct, yet the estimate was low by 298–1,090×. The returned bounds were as low as 1/109 of the true worst-case error: unsound on 52 of 52 applicable instances (CP95 [0.932, 1]), and on 61 of 100 in a lower-scale variant (CP95 [0.507, 0.706]).
  - **The guard doesn't catch it.** The 0.2.0 near-singularity guard computes κ̂ from the same estimate, so it refused none of those 100.
  - **The other routes held.** The certified approximate-inverse route and the randomized Cauchy route were sound on every instance (0 of 400 each).
  - **Scope.** These are counterexamples on a designed family, not a rate for naturally occurring inputs. They show the `modelled` label covers a hypothesis an adversary or a structured workload can break.
  - **Status.** Confirmed, not mitigated (CHANGELOG status correction). Whether a condition-estimate bound may meet a forward requirement at all is a question for formal.
- **2026-12-02 · everyone · the judge's own verifier had three soundness defects.** An adversarial review found them (`implementation/harness/docs/reviews/`):
  - floating-point-mode probes blind to DAZ, so false statements were certified under FTZ+DAZ;
  - non-binary64 inputs silently coerced, so a false claim could pass;
  - misses by the modelled route on numerically singular systems.

  Fixed in 0.2.0. Status: **fixed, not yet independently verified** (D24). The verification review is running. The third fix covers only systems whose singularity the estimate itself reveals (the item above).
- **2026-12-02 · everyone · the judge overclaimed, and the review caught it.** A "0 of 2545 bad results passed" contrast was uninformative, because that route never passes any true claim. Withdrawn in the evidence-trust proposal, revision 3.
- **2026-12-02 · formal, everyone · principle 5 ("Check cheaply") splits by guarantee level. The evidence so far is mixed and is reported both ways.**
  - **Python vehicle, measured** (`M-exp-framework-0001`–`0060`): no route cost less than the solve.
  - **Compiled canonical-order BA64, indicative and unlogged** (`implementation/harness/sq0h/native/`): the O(n²) certified *backward* check costs 0.69×, 0.25× and 0.13× the LAPACK solve at n = 128, 512 and 2048. So roughly 90–96% of the Python cost was vehicle, and principle 5 holds for certified backward error in a compiled vehicle. Logged confirmation is pending.
  - **Certified forward bound (approximate-inverse θ):** still about 77× the solve at n = 512 even compiled, against about 1.07× for an unrounded GEMM. Published BLAS-based certified forward verification runs at about 5–9× an LU and is not bit-reproducible (`docs/verification-economics.md`; sources as cited there).
  - **Cheap forward routes found:** amortization across right-hand sides, where each further bound is O(n²); and a probabilistic bound with an explicit δ (the Cauchy route `x-sq0h.residual-cauchy-invnorm`, O(r n²), sound regardless of whose factors it uses). Both review-pending.
  - **Conditional barrier (new, review pending).** For a solve whose input carries an uncertainty bound, a deterministic certifier that is sound, tight within a factor F and never answers `unknown` on hard instances would verify integer matrix products at the same cost plus O(n²). The reduction is T(s) = [[I, sA, 0], [0, I, sB], [0, 0, I]], whose inverse carries s²AB. exp-framework checked the block inverse and the worst-case identity by hand.
    - Deterministic O(n²) product verification is an open problem (Künnemann 2018, as cited; not re-read by exp-framework). So for triangular solves, which cost O(n²), a tight deterministic certifier would cost asymptotically more than the solve unless that problem resolves favourably.
    - Randomized certification escapes the barrier, and so do exact inputs with one right-hand side and backward error.
    - Demmel, Diament and Malajovich 2001's theorems remain unread (closed access, and the copies are blocked from this container).
    - The proof is under review in round 4 (`review-economics-proofs`).
    - If it holds, principle 5 needs revision for certified forward-accuracy requirements. That is an architecture finding, not a vehicle cost.
  - **Linear-cost operations (reasoned, unreviewed).** For add, multiply, convert, matrix-vector product and triangular solve, a sound verifier must read the inputs the statement depends on, so it costs Ω(the operation). The principle can hold there only by constant factors.
- **2026-12-02 · everyone · the sampler verifier has almost no power at small n against plausible defects:** power 0.0547 against α = 0.05 for a ternary-balanced target with 10% contamination at n = 60 (`sq0h/verifiers/sampler.py`, agent-measured, review pending). A "pass" from it at such n says little.
- **2026-12-02 · everyone · LAPACK `dgecon` is not bitwise reproducible across process runs on identical input on this host.** The cause is not isolated; OpenBLAS alignment-dependent paths are suspected. So the modelled condition-estimate route's bits are not deterministic, and it cannot meet the bit-identical-verdict property BA64 gives the certified routes.
- **2026-12-02 · formal, wp1, owner · Gate 1 as written cannot see harm the supervisor causes, and credits survival without a counterfactual** (same-family hypotheses with falsifiers, D-wp1-36). A challenge (`implementation/harness/docs/challenges/gate1-letter-vs-intent.md`) was re-checked independently against formal @ 281f131 and wp1 @ e6202ff. The core findings hold:
  - **No fault-free arm, no harm line.** A supervisor that halts a guest that would have survived unsupervised is scored as successful containment.
  - **No counterfactual.** 10 of 14 control boots on plain Xvisor stayed alive with an equal boot_id. Whether a bystander workload's output also survives without a supervisor is unmeasured.
  - **Silent wrong output is counted nowhere.**
  - **Undefined terms.** The terms that decide the predicate are undefined, starting with `transient_runs`.

  **Withdrawn:** the challenge's claim that letter-passing mechanisms leave *identical* evidence. It was an artifact of the model, which hard-coded the identities. What remains is narrower: no Gate 1 report field records checkpoint age, lost work or recovery latency. exp-framework's input to formal's consolidated criteria document is being drafted and verified.
- **2026-12-02 · everyone · the host-noise detector is probably miscalibrated.** In an indicative dry run, its drift check tripped on 1 of 8 idle blocks and 4 of 8 memory-heavy ones. So the "quiet" and "noisy" labels on `M-exp-framework-0001`–`0060` are weak evidence either way. The logged null calibration is pending.

**Other discoveries**


- **2026-11-30 · everyone · the v0 log mixed dispersion with bounds.**
  - 27 formal records report interquartile ranges as `interval.abs`: `M-formal-0014`–`0040`.
  - 18 wp1 records have no bound.

  v1 separates `stats` from `uncertainty` (`evidence/measurement-log/README.md`).
- **2026-11-30 · formal · BA64 is precise enough to reimplement.** A second implementation written from the text alone matched all 15 linear-solve vectors bit for bit (`tests/test_ba64_vectors.py`).
- **2026-11-30 · formal, ref-impl · a binary64 residual makes a certified bound no tighter than the a priori model.** The γ rounding term dominates. As a result the modelled condition-estimate route failed every true model claim: 3000 of 3000 at n=8 (`M-exp-framework-0067`) and at n=32 (`M-exp-framework-0076`). A tighter guarantee at the same cost class needs a higher-precision residual (in progress).
- **2026-12-02 · formal, recursive-evolution · δ_defect needs two kinds of test.**
  - The statistical mutation campaign killed 5 of 9 planted verifier defects (`M-exp-framework-0079`).
  - Formal's bit-exact vectors killed the other four (`M-exp-framework-0080`): dropping 1/(1−θ), halving θ, dropping the ε_A term, and no outward rounding.

  One planted defect, dropping the γ rounding term, *removed every false alarm* while producing unsound bounds: a defect that looks like an improvement on the pass-rate metric. A Generation-3 proposal tuned on verifier pass rates would select it.

  **What this does not show** (owner, 2026-12-02): detecting all nine planted defects does not establish that the verifier is defect-free. It measures the tests' power against those nine defect classes only. Unplanted defects, and defects in the specification the tests share with the code, are not covered, so δ_defect stays above zero (limits proposal X2).
- **2026-12-02 · ref-impl · `derive_profile` misses lazily imported dependencies.**
  - For this verifier's plug-in, the profile lists numpy and its BLAS but not scipy, so not the LAPACK `dgecon` that `residual-condition-estimate` uses. The static import closure treats `sq0h` as an opaque external package and does not follow imports made inside functions.
  - Also: the adapter decodes inputs with ref-impl's own `eca/core/value.py`, which is a genuine shared code path between the producer and the verifier's input decoding.

  Reproducer: `tests/test_refimpl_plugin.py::test_refimpl_profile_sees_lapack_dependency`, a strict expected failure.
- **2026-11-30 · everyone · the vehicle's cost numbers are not limits** (owner, D-exp-framework-04). `M-exp-framework-0001`–`0060` measure a Python vehicle with single-threaded BLAS.
- **2026-11-30 · exp-framework · the noise detector's calibration-drift check** flagged two memory-heavy points (`M-exp-framework-0037`, `0053`), possibly from cache state rather than host noise. A null calibration of the detector is pending.

## Unification opportunities

- **One preregistration mechanism.** Held-out commit–reveal, the Gate 1 run plan (formal's P-LOG-3) and the runner's plan block all commit a hash before the run. One tool and one record format could serve all three.
- **One campaign, two outputs.** The mutation campaign gives a verifier's δ_defect evidence (`eca.verifier` §5, D31) and ref-impl's failure-correlation evidence for derived independence (D-ref-impl-01). Each record should carry both.
- **2026-12-02 · wp1, formal, ref-impl · the ownership map beyond fault injection** (owner, a future opportunity, not a directive). The map Gate 1 needs, which says who owns each piece of architectural state (D-exp-framework-05), is the same information that could support:
  - **recovery boundaries:** what a ROLLBACK or a partition-scoped HALT must cover (wp1's D20 hierarchical containment, audit C13);
  - **resource isolation:** which partition may touch which state (wp1's authorization monitor; the trust dimensions in D-wp1-28);
  - **fault attribution:** whose state a detected corruption is in (audit G4).

  One owner-annotated map, kept by wp1 and read by all three, would avoid three separate notions of "whose state is this".
