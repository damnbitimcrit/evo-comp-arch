# D21: Authority of guest-written data

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** wp1 report 1, decision 5; proposal authorization-guest-trust

## Decision

Guest-written data may inform diagnosis but must never independently authorize privileged actions. Independently verifiable evidence and alternative repair-authorization mechanisms are to be investigated.

## Owner's words

"Guest-written data may inform diagnosis but must never independently authorize privileged actions. Investigate independently verifiable evidence and alternative repair authorization mechanisms."

## Consequences

The supervisor treats guest-written values and hints as diagnostic input that can only make a decision more conservative. wp1 investigates what evidence the supervisor can verify itself and how a repair could be authorized without guest claims, and reports it as a proposal.
