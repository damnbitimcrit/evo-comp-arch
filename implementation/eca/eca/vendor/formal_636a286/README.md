# Vendored: Formal architecture session's executable references

Copied **unchanged** from branch `ws/formal` at commit
`636a2863a1d031d3bc37ce9727055deed0a6c12d` (2026-11-30 06:01 UTC), keeping their
relative paths so that their own `sys.path` look-ups still resolve.
`SHA256SUMS` lists every file; `tests/test_vendor_integrity.py` fails if any byte changes.

| File | Contract | Revision |
|---|---|---|
| `architecture/contracts/exchange-format/ref/xf.py`, `registry.json`, `vectors/` | `eca.xf` | 1.0.0-draft.2 |
| `architecture/contracts/requirement/ref/satisfies.py`, `schema.json`, `vectors/` | `eca.req` | 1.0.0-draft.1 |
| `architecture/contracts/engine-descriptor/ref/descriptor.py`, `schema.json`, `vectors/` | `eca.engine` | 1.0.0-draft.1 |
| `architecture/contracts/verifier-interface/schema.json`, `vectors/` | `eca.verifier` | 1.0.0-draft.1 |
| `architecture/spec/uncertainty/reference.py`, `erfc_table.py`, `vectors.json` | `eca.spec.uncertainty` | 1.0.0-draft.3 (working tree at that commit) |

**What they are used for here.** They are *specifications*, not this
implementation's code paths, with one exception:
- **Test oracles.** This implementation's own `eca.xf` codec, BA64 arithmetic,
  composition rules and descriptor checks are tested against them, value for
  value and bit for bit.
- **The exception: the commit decision.** `eca.req`'s satisfaction predicate
  (SAT-ACC and the resource predicates) is called from the vendored
  `satisfies.py`, so that the coordinator's verdict is the specification's
  verdict by construction rather than by a re-implementation that could drift.

**Ownership.** These files belong to the Formal architecture workstream.
Ref-impl never edits them; a disagreement is reported as a proposal in
`architecture/proposals/`. No licence has been chosen for Square 0 yet.
