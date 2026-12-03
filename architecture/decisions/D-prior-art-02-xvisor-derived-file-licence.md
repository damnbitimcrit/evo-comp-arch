# D-prior-art-02: Licence of newly authored Xvisor-derived files

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** prior-art
- **Background:** prior-art's reuse map and licence re-check (`evidence/prior-art/reuse-map.md`, flag 1). Xvisor's RISC-V and core files are mostly GPL-2.0-or-later. About 130 files are GPL-2.0-only, including `libs/common/rational.c`, which every build links, so a built Xvisor binary is GPL-2.0-only as a whole.
- **Related:** D17 (licence), D05 (Xvisor, kept replaceable).

## Decision

1. Newly authored Xvisor-derived files are licensed GPL-2.0-or-later, where inherited licensing permits.
2. All existing licence obligations are preserved.
3. Independent ECA components remain MIT.

## Owner's words

"GPL-2.0-or-later for newly authored Xvisor-derived files where inherited licensing permits. Preserve all existing licence obligations. Independent ECA components remain MIT."

## Consequences

- A file derived from a GPL-2.0-only Xvisor file keeps GPL-2.0-only, because inherited licensing doesn't permit "or later" there [reasoned].
- Existing notices and the licence of each file stay as they are.
- Binaries that link Xvisor remain GPL-2.0-only as a whole; this decision governs the licence of the new source files.
- The supervisor core and other independently written ECA components stay MIT behind the narrow hypervisor interface (D05, D17).
