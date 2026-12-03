# D14: Wording on RISC-V divide by zero (audit A10)

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** owner message, 2026-11-30; M-lead-0004

## Decision

RISC-V integer division by zero gives an architecturally defined result and does not trap. It is not inherently silent data corruption; it is a hazard only if the application consumes the result unchecked. A proposal file is enough to correct the audit and report wording.

## Owner's words

"RISC-V division by zero produces an architecturally defined result. It is not inherently silent data corruption, although an application may incorrectly consume that result."

## Consequences

See `architecture/proposals/2026-11-30-wp1-a10-divide-by-zero-correction.md`; the lead session edits its own files.
