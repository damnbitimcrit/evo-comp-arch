# Proposal: say what a verifier's `needs` are trusted for (eca.verifier)

- **From:** exp-framework. **To:** formal (owner of `architecture/contracts/verifier-interface/`). **Status:** proposal.
- **Against:** `eca.verifier` 1.0.0-draft.1 (`ws/formal` @ `4964e9e`), §2 `needs` and §3 independence.
- **Prompted by:** the owner's caution (D-exp-framework-04, amendment 1) that reusing the producer's factorization may reduce verification independence; D-ref-impl-01 (independence is derived, not declared).

## Problem

`needs` lists what a check must be given (`inputs`, `factorization`, `reexecution`, `seed`). It does not say what happens when that item is wrong. The consequences differ by method:

| Method and item | If the item is wrong | Independence effect |
|---|---|---|
| `residual-approx-inverse` with R from the evidence | θ ≥ 1, so `unknown`. Never unsound (θ is enclosed rigorously from R and A) | Soundness independent of the producer; applicability not (the producer can deny verification) |
| `residual-condition-estimate` with the producer's factorization | The estimate of ‖A⁻¹‖ is wrong, so the bound can be unsound | Soundness depends on the producer's evidence: common cause between producer error and verifier error |
| `residual-rigal-gaches` with `inputs` only | — | No producer evidence used |

## Proposal

1. Each `needs` entry declares its trust role:
   - `applicability`: a wrong item can only make the check return `unknown`;
   - `soundness`: a wrong item can make the established bound false.

   Example: `"needs": [{"item": "factorization", "trust": "soundness", "source": "producer"}]`. `source` ∈ {`producer`, `verifier`, `independent-third-party`}.
2. A check with any `soundness` item whose `source` is `producer` caps its result's independence at "not independent of that producer for the fault classes that item can carry". This is derived by rule, never declared by the plug-in, per D-ref-impl-01.
3. The coordinator records which evidence was reused in the `VERIFIED` record, so the re-verify set (§5) covers verdicts that rested on evidence later found bad.

## Evidence plan

exp-framework's corrupted-evidence campaign (report 1, §6 item 4). It measures pass-on-bad rates for the self-factoring and producer-factorization routes under the same mutations, each rate with a Clopper–Pearson interval.

## Revision 3 (2026-12-02): what the adversarial review refuted

An independent design review (`implementation/harness/docs/reviews/evidence-campaign-design.md`) reproduced the campaign exactly, with 0 mismatches against the logged tallies. It found that four claims in revision 2 below go beyond the evidence. They are **withdrawn** until campaign v2 measures them properly.

1. **"R from the producer cost availability" is not shown.** Every inapplicable verdict on that route fell on an answer that was already wrong, and the self route failed those answers too. No good answer was denied: 0/955 (n=8) and 0/1130 (n=32), an upper bound only. Measuring denial needs export-time faults, where the answer is fault-free and only the evidence is corrupted. These are in v2.
2. **The self-factoring route's zero pass-on-bad is uninformative.** The binary64 condition-estimate routes never pass a true a priori model claim, so neither route passes anything at all. The same holds for the pivot-swap bound. The informative contrast is the unsound rate: 133/3493 and 126/3489 with the producer's factors, against 0/3493 and 0/3492 when the verifier factors A itself (one-sided 95% bounds ≤ 0.09%). v2 compares the dot2 condition-estimate pair, which does pass true claims.
3. **The ~2% pass-on-bad rate is a property of the chosen fault mix,** not a risk level: the U-scaling cap |k| ≤ 64, the 1/10 weight, and the tightness of the claims. A malicious producer that *chooses* the scaling factor makes the route pass a bad result with probability 1.
4. **"Rule 3 is over-conservative for the self-factoring route" is unsupported.** The injected faults corrupt the producer's state, not its method. A shared-method fault, for example pivot growth, was not injected. The injected kinds are relabelled "producer-state corruption".

The core result stands: corrupting the producer's factors made the condition-estimate route unsound in about 3.7% of checks under this fault mix, and never did so when the verifier factored A itself.

## Revision 2 (2026-12-02): what the corrupted-evidence pilot showed (partly withdrawn: see revision 3)

Numbers below are from the logged campaign, `M-exp-framework-0081`–`0112` (3,500 trials per n; the per-point summaries are `M-exp-framework-0096` and `0112`). They supersede the indicative 500-trial pilot. **A zero count is not a zero probability.** Each zero is stated with its one-sided 95% Clopper–Pearson upper bound. Every rate holds only for this campaign's distribution: linsys-dev-v1 instances, 10 fault kinds drawn uniformly, U scaled by 2^k with |k| ≤ 64, perturbations 10^U(−14,−2). Trials reuse the same 60 instances per n, so the intervals cover that instance set, not a population of matrices.

- **The trust role attaches to what a run consumed, not to the method.** The same method, `residual-condition-estimate`, behaves in two ways:
  - factoring A itself, it passed 0/2545 bad results at n=8 and 0/2370 at n=32 (`M-exp-framework-0092`, `0102`). The pass-on-bad probability is therefore at most 0.12% and 0.13% (one-sided 95%), not shown to be zero;
  - with the producer's factors, it passed 49/2545 bad results at n=8 (≤ 2.4%) and 54/2370 at n=32 (≤ 2.9%) (`M-exp-framework-0091`, `0099`). Its bound was unsound in 133/3493 and 126/3489 checks (`0082`, `0098`).

  Static `needs` cannot express that. Proposal point 1 therefore becomes: the `VERIFIED` record lists the evidence the check actually consumed, with each item's source and trust role. `needs` declares only what a check *may* take.
- **Within one item, only some parts are soundness-critical.** `dgecon` reads the packed factors but not the pivots, and ‖A⁻¹‖∞ = ‖U⁻¹L⁻¹Pᵀ‖∞ does not depend on P `[reasoned]`. Pivot faults spoiled the answer in every pivot-swap trial, and the route passed 0/384 (n=8) and 0/385 (n=32) of those bad results. That bounds the pass rate under this fault kind at about 0.78% each (one-sided 95%, from the per-point tallies). The bound is only empirical support; the argument for this fault kind is the reasoned one. A scaled U is the common cause: the estimate shrinks by the same 2^k that spoils the answer.
- **R from the producer cost availability; no soundness loss was observed.**
  - Its bound was unsound in 0/2052 (n=8) and 0/1992 (n=32) applicable checks (`M-exp-framework-0086`, `0111`): at most 0.15% (one-sided 95%).
  - It passed 0/2545 and 0/2370 bad results (`0093`, `0104`): at most 0.12% and 0.13%.
  - The reasoned argument that a wrong R can only make θ ≥ 1, never an unsound bound, is a proof claim, conditional on the verifier executing correctly, and not shown by these counts.
  - The route was inapplicable in 1448/3500 and 1508/3500 trials (two-sided 95% CIs [0.397, 0.430] and [0.414, 0.448]), against 5/3500 and 7/3500 when the verifier computes R itself. That is the denial-of-verification path this proposal names.
- **To ref-impl, for the derived-independence code:**
  - `CorrelationEvidence` is keyed by (producer, verifier, fault class). It cannot separate two routes of one verifier, with and without producer evidence, whose measured correlation differs. Add a route or evidence-source key.
  - Rule 3 reads the descriptor's static `needs`, so it calls the self-factoring route a common cause (over-conservative). It also misses an undeclared R (under-conservative). It should read what the check consumed in the run.
