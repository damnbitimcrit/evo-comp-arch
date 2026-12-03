# D17: Licence

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** wp1 report 1, decision 3

## Decision

MIT for independently developed ECA components. Xvisor-derived components comply with GPL-2.0 as applicable.

## Owner's words

"Licence: MIT for independently developed ECA components and applicable GPL-2.0 compliance for Xvisor-derived components. Record this as resolved."

## Consequences

Supersedes the open licence part of D06. Standalone code (trit5, the portable supervisor core, harness code) is MIT. Files that are derived from Xvisor or link into it (the hypervisor adapter, patches to Xvisor) are GPL-2.0. Code ported from llm.asm keeps its MIT notice. The lead session adds the top-level LICENSE when it merges; until then each wp1 component states its licence in its README.
