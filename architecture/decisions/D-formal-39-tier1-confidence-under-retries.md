# D-formal-39: Tier 1 confidence under retries is coordinated with wp1

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** formal (on `ws/formal`; identifier scheme D-wp1-30)
- **Background:** `eca.spec.adaptive` open question Q14; wp1 uncertainty proposal §3.6 (calibration bins)

## Decision

Formal coordinates Tier 1 confidence handling under retries with wp1. Confidence must account for adaptive selection and for accumulated failure allowances.

## Owner's words

"Coordinate Tier 1 confidence handling under retries with WP1. Confidence must account for adaptive selection and accumulated failure allowances."

## Consequences

- A Tier 1 decision's confidence is not the per-attempt calibrated bin value once retries or escalations select among attempts. The committed confidence is charged with the failure allowances of every attempt launched for that decision (`eca.spec.adaptive` Theorem 2.3, Rule A-1). Otherwise it is established by a fresh check that meets Theorem 2.7's independence conditions.
- Calibrated population bins are not conditionally valid given earlier attempts on the same input. The options to settle with wp1 are per-input or history-conditional calibration, or the fixed-plan charge at the marginal rate (Q14).
- formal and wp1 agree on the method through the coordination files. formal's coordinator protocol and `eca.req` carry the accounting.
