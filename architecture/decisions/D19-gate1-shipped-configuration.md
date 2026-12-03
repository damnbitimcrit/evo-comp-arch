# D19: Gate 1: identical production and evaluation safety policies

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** wp1 report 1, decision 2; audit A3, H5; proposal enforcement-parity

## Decision

Production and evaluation use identical safety policies. A Gate 1 result is valid only at the shipped configuration.

## Owner's words

"Maintain identical production and evaluation safety policies."

## Consequences

Adds the fifth refinement to D04 (audit H5). One patch-policy library is linked into both the hypervisor and the evaluation verifier, and every decision record carries the policy and build hash. An evaluation may add checks, but the headline result is the one under the production configuration.
