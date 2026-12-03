# D11: Access to llm.asm for upstream checks

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** owner message, 2026-11-30

## Decision

Read-only access only. No push-level credentials are attached to llm.asm. Research that needs the GitHub API (PR descriptions, issues) is delegated to the prior-art workstream.

## Owner's words

"Do not attach push-level credentials to llm.asm. Delegate API research to the prior-art workstream."

## Consequences

Sessions read llm.asm through anonymous git only.
