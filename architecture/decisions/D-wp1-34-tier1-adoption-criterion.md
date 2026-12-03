# D-wp1-34: Adopting a learned Tier 1: mandatory guarantees preserved, meaningful overall advantage

- **Status:** approved (criterion for when adoption is evaluated)
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** wp1
- **Background:** refines the adoption condition of D-prior-art-07 (CPU-scale Tier 1 retraining, recorded by prior-art on `ws/prior-art`). wp1's coordination note had read that condition as "beats the rules on every criterion"; the owner corrected it.

## Decision

1. A learned Tier 1 need not outperform the rule-based Tier 1 on every metric individually.
2. It must preserve all mandatory guarantees.
3. It must demonstrate a meaningful overall advantage.

The point is not to exclude potentially valuable trade-offs. This applies when adoption is evaluated; it changes no current work.

## Owner's words

"the learned model need not outperform the rules on every metric individually. it must preserve all mandatory guarantees while demonstrating a meaningful overall advantage. potentially valuable trade-offs could be unnecessarily excluded."

"for when adoption is evaluated. doesn't warrant a workflow restart."

## Consequences (wp1's reading, to be settled before any evaluation runs)

- The evaluation separates two kinds of metric. Mandatory guarantees are hard constraints, each checked on its own and never traded (likely candidates: dangerous misclassifications no worse than the rules', required fault coverage, the D19 and D21 rules; the list itself needs the owner or the formal workstream). The remaining metrics (for example calibration, escalation rate, recovery rate, overhead) may trade against each other.
- "Meaningful overall advantage" needs a definition fixed before the evaluation, so that it cannot be tuned to the result: the aggregate, its weights and the smallest advantage that counts, with confidence intervals on the aggregate (the owner's statistical-reporting rule; D-formal-26). Fixing it in advance is the doc's guard against gaming the metric.
- The rule-based Tier 1 stays the baseline and the fallback (D-prior-art-07).
