# D-prior-art-07: CPU-scale Tier 1 retraining authorized

- **Status:** approved, conditional (adoption only on demonstrated improvement). **Adoption criterion refined by D-wp1-34** (`ws/wp1`, 2026-12-02): mandatory guarantees preserved plus a meaningful overall advantage; the learned model need not beat the rules on every metric. D-wp1-34 replaces the "clears every criterion" reading in the Consequences below.
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** prior-art
- **Background:** opportunity map v2, row O11 (`evidence/prior-art/opportunities.md`). An uncertainty-gated Tier 1 needs phase 05's small recurrent model retrained on fault features. D02 covers Tier 2 training spend only, so Tier 1 retraining was an open owner question.
- **Related:** D02 (no Tier 2 training spend yet), D10 (rollback-first routing), D19 (identical safety policies in production and evaluation), D-formal-26 (statistically justified sample sizes, on `ws/formal`), doc Supervisor NPU → Tier 1 ("Start Tier 1 as those rules, and replace them with the model only once it measurably beats them").

## Decision

1. CPU-scale retraining of the Tier 1 model is authorized.
2. The rule-based implementation is retained as the baseline and as the fallback.
3. The learned model is evaluated against:
   - held-out faults;
   - calibration accuracy;
   - escalation decisions;
   - dangerous misclassifications;
   - total execution overhead.
4. Adoption is conditional on demonstrated improvement without weakening required guarantees.
5. No additional spending.

## Owner's words

"Approved. CPU-scale Tier 1 retraining is authorized.

Retain the rule-based implementation as the baseline and fallback. Evaluate the learned model against held-out faults, calibration accuracy, escalation decisions, dangerous misclassifications and total execution overhead.

Adoption remains conditional on demonstrated improvement without weakening required guarantees.

No additional spending or workflow restarts necessary."

## Consequences

- The rule-based Tier 1 stays the shipped default until the learned model clears every criterion. It also stays as the fallback afterwards.
- "Demonstrated improvement" is to be reported with confidence intervals and justified sample sizes, not bare percentages: the owner's statistical-reporting rule and D-formal-26. Clean containment (an expected HALT) is reported apart from recovery.
- Held-out faults should come from the independent injector (D04c) and stay unseen by the training run.
- Execution overhead counts the whole path, including any vehicle cost (QEMU, CPU emulation), reported separately from the method's cost (D-exp-framework-04).
- Tier 1 is wp1's component. This record answers the question prior-art raised in O11; wp1 owns the work.
- Tier 2 training spend remains governed by D02.
