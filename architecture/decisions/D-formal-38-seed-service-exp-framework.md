# D-formal-38: Experimental Framework runs the seed service

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-12-02
- **Recorded by:** formal (on `ws/formal`; identifier scheme D-wp1-30)
- **Background:** `eca.spec.adaptive` Definition 1.5 and open question Q13

## Decision

The Experimental Framework session manages the seed service. Its records are authenticated, and the service is separated from the engines being evaluated.

## Owner's words

"Experimental Framework should manage the seed service, with authenticated records and separation from the engines being evaluated."

## Consequences

- exp-framework builds the seed service: per-launch seeds and per-check nonces (Definition 1.5 items 4–5). Every issued seed and its index is recorded in an authenticated log, by signature, MAC or an authenticated channel. An unkeyed digest is not enough (triage §9).
- No engine under evaluation, and no coordinator that selects among candidates, can read the nonce `N` or obtain seeds outside the logged sequence.
- formal: `eca.spec.adaptive` Q13 is answered. The interface between coordinator and seed service is a formal deliverable with exp-framework.
