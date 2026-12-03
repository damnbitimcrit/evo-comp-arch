# Vendored: Experimental framework session's linear-solve verifier

Copied **unchanged** from branch `ws/exp-framework` at commit
`59bee8cd46b780280f516f713b2897cf6ee29e91` (2026-11-30 07:35 UTC), keeping the
relative paths that `plugins/sq0h-linsolve/verifier.py` uses to find `sq0h`.
`SHA256SUMS` lists every file; `tests/test_vendor_integrity.py` fails if any byte changes.

- `implementation/harness/sq0h/verifiers/linsolve.py`: the three `eca.verifier`
  draft.1 methods for `linalg.solve` (`residual-rigal-gaches`,
  `residual-approx-inverse`, `residual-condition-estimate`), with their own BA64
  (`sq0h/ba64.py`, written from the specification text).
- `implementation/harness/plugins/sq0h-linsolve/`: their adapter to ref-impl's
  verifier interface.

**Ownership.** The Experimental framework workstream owns these files; ref-impl
calls them and never edits them. The upstream plug-in directory names a
`descriptor.json` it does not contain, so ref-impl's `eca/verifiers/external.py`
builds the manifest at run time from exp-framework's own
`sq0h.verifiers.linsolve.descriptor()`; ref-impl writes no claim about this
verifier. Dependencies: numpy and scipy 1.16.3 (LAPACK `dgecon`), pinned in
their `requirements.txt`.

**Independence** is derived (owner decision D-ref-impl-01), not taken from the
lineage string: this verifier runs in ref-impl's process, on the same host,
interpreter and NumPy, and imports ref-impl's `eca.core.value` and
`eca.verifiers.api`. exp-framework's own report says the same (their report 1,
"Correction: independence of this verifier").
