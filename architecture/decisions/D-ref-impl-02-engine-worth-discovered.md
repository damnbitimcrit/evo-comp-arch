# D-ref-impl-02: Engine worth is discovered from evidence; analog results are empirical findings under tested configurations

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** ref-impl
- **Background:** ref-impl's preliminary sweep of the first hybrid (n = 128, κ = 10¹…10⁸, analog conductance variation 0–5%, 8-bit converters). Analog-only refinement converged in some regions of (κ, noise) and failed in others; the analog seed never saved an iteration against an fp16 factorization.

## Decision

1. **Discovery, not assumption.** The architecture discovers *when* an engine is worth using, from evidence. It does not assume that every computational paradigm deserves a part in every job. Example: analog-only refinement shows promise under certain conditions, and the coordinator should find and use those conditions.
2. **Analog results are empirical findings under the tested configurations.** They are not universal limitations of analog computation. Every analog result is stated together with the configuration it was measured under: noise model and parameters, converter resolution, problem family and size, emulator. It is not entered in the limits register as a limit of analog computing.

## Owner's words

"discover when an engine is worth using, not assume every computational paradigm deserves participation"

"i.e analog-only refinement showing promise under certain conditions"

"qualification: the analog results should remain classified as empirical findings under the tested configurations, not universal limitations of analog computation"

## Consequences

- ref-impl: measured outcomes become **cost-model entries with their conditions** (engine mix, workload family, size, κ range, noise parameters, success rate with its interval, cost). A coordinator policy (`eca/coordinator/strategies/`, evidence-driven) chooses among engine mixes using only entries whose conditions match the request. Outside tested conditions it either uses the default or explores, and the reserved fallback (coordinator protocol I1) keeps exploration safe. This is doc open decision 11's starting position: measured tables first.
- ref-impl's limits-register proposals keep only results that hold independently of the tested configuration: mathematical results such as the contraction condition for refinement with an inexact correction solver. The measured regions where analog refinement converged are reported as findings in the report and the measurement log, each with its configuration.
- This is the same rule the owner set for verifier independence (D-ref-impl-01: low correlation *under tested conditions*) and for Python cost measurements (D-exp-framework-04: vehicle costs are not limits). Evidence is always conditional on what was tested.

## Amendment 1 (2026-12-02): the fallback is chosen, not fixed

- **Status:** approved

### Decision

FP64 is the fallback of this experiment, not a permanent architectural default. Future engines may give better guarantees at lower cost, and nobody knows which yet. The fallback, like every other engine choice, is selected by the policy from what the registered engines' descriptors and the evidence show (eca.spec.coordinator draft.4: the fallback is whatever can be reserved with an `upper` cost model and certified at the requirement's derivation). No code outside an experiment's configuration names it.

### Owner's words

"caveat: FP64 should remain the fallback for this experiment, not become a permanent architectural default. future engines may provide better guarantees at lower cost... we don't know..."

### Consequences

- ref-impl: the adaptive ladder's last step is an experiment parameter (`fallback="fp64"` in the first hybrid's configuration), not a constant. DESIGN.md calls `digital64` "the fallback the policy selects in today's registry", not "the default fallback". The coordinator chooses its fallback from descriptors and evidence (cost model `kind = upper`, certifiable at the requirement's sense and derivation), never by engine name.
- The hybrid's FP64 rows remain one of the task's two required **baselines** (pure FP64). Being a baseline is a role in this experiment, not a privileged position in the architecture.

## Evidence note (ref-impl, 2026-12-02; not part of the owner's decision)

The background above cites the preliminary sweep. The final sweep and an independent review qualify one sentence of it: "the analog seed never saved an iteration against an fp16 factorization" holds for the tested configuration (8-bit converters, analog solve output range 16 widened only on clipping), in which the seed's error came mainly from the over-ranged output ADC. With a fitted range the review saw indicative savings of 1–2 bf16 corrections (4 problems). This is the kind of condition the decision asks the architecture to discover. A labelled follow-up measures it (report `evidence/reports/2026-12-02-ref-impl-1.md`).
