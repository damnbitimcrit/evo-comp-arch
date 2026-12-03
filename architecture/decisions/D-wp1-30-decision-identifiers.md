# D-wp1-30: Collision-free decision identifiers across parallel workstreams

- **Status:** approved; scheme set by wp1 at the owner's request and approved by the owner on 2026-11-30 ("The numbering correction is approved.")
- **Decided by:** owner (the requirement); wp1 (the scheme, as a routine engineering choice under D16)
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** wp1 recorded D25–D27 on `ws/wp1` while formal recorded D25–D35 on `ws/formal`. The register's old rule ("take the next free number on your branch; the lead renumbers at merge") could not prevent this, because parallel branches cannot see each other's next free number.

## Decision

Reconcile the collision, and use decision identifiers that cannot collide across parallel workstreams.

The scheme (full rules in `README.md`):

- Every decision recorded from now on is `D-<tag>-NN`, with the recording session's tag, counting up within that tag. This mirrors the measurement log's `M-<tag>-NNNN`.
- D01–D24 stay as a closed legacy block; they are identical on every branch.
- Reconciliation: wp1's D25–D27 became D-wp1-25 to D-wp1-27, keeping their numbers. Formal's D25–D35 become D-formal-25 to D-formal-35, keeping their numbers and content. Each renamed file keeps its old ID in a `Formerly:` line.
- Citations use the full ID. A bare number above 24 is ambiguous and is not used.

## Owner's words

"Also, reconcile the D25/D26 numbering collision with Formal's existing decisions. Establish collision-free decision identifiers across parallel workstreams."

## Consequences

- wp1 renamed its own three files. wp1 does not write on `ws/formal`; the formal session renames its files, or the lead does at merge. Until then, `README.md` indexes both sets.
- The coordination files tell formal, lead and prior-art (whose branch carries a copy of D01–D24).
- Citations of D25–D27 in wp1's own files are updated to D-wp1-25 to D-wp1-27.
