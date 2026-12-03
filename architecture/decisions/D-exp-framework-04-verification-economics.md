# D-exp-framework-04: Investigate verification economics at equivalent guarantees

- **Status:** investigation approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** exp-framework
- **Background:** the cost measurements `M-exp-framework-0001`–`0060`, in which every linear-solve verifier route cost more than the solve in the Python vehicle; limits proposal X1

## Decision

Investigate the economics of verification against equivalent correctness guarantees, including opportunities for cheaper verification methods. The current Python performance measurements are not to be read as fundamental limits.

## Owner's words

"Investigate verification economics against equivalent correctness guarantees, including opportunities for cheaper verification methods. Do not interpret the current Python performance measurements as fundamental limits."

## Consequences

- **exp-framework:**
  - limits proposal X1 is withdrawn until the investigation has evidence;
  - cost comparisons are made only between methods that establish the same statement: same sense, kind, norm, granularity and derivation, at a matched δ for probabilistic methods;
  - every cost record names the implementation vehicle, and says which part of the cost belongs to the vehicle rather than the method;
  - the plan is in `evidence/reports/2026-11-30-exp-framework-1.md` §6.
- **formal:** the investigation may propose verifier-interface or bound-arithmetic changes, for example a reproducible-summation profile. These come as proposals only.

## Amendment 1 (2026-11-30): reusing producer evidence is an assurance trade-off

**Owner's words:** "One caution: reusing the producer's factorization may reduce verification independence. Its performance benefit must be evaluated alongside its assurance trade-off." And: "An inefficient implementation is not a fundamental computational limit. Maintaining that distinction is essential to ECA's long-term vision."

**Consequence for the investigation:** every economy that reuses something the producer supplied is reported with three things:
- its cost saving;
- its *assurance* effect:
  - whether the established bound's **soundness** depends on that evidence being correct, or only the check's **applicability** (whether it runs);
  - which common-cause failure modes it opens between producer and verifier;
  - the failure correlation measured when the evidence is corrupted;
- the fault model (D-ref-impl-01) under which that assessment holds.

A saving that weakens independence is never presented as free.
