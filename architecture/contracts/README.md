# Contracts

The contract waist defines six interfaces and shared artifacts. The four contract directories below contain experimental specifications, machine-readable definitions and conformance vectors. The coordinator has a separately checked draft, and the limits register records proposed entries.

| Contract | Directory | Revision | Schema | Vectors |
|---|---|---|---|---|
| Exchange format `eca.xf` | [`exchange-format/`](exchange-format/) | 1.0.0-draft.2 | `registry.json` | 100 |
| Requirement contract `eca.req` (+ outcome) | [`requirement/`](requirement/) | 1.0.0-draft.1 | `schema.json` | 50 |
| Engine descriptor `eca.engine` | [`engine-descriptor/`](engine-descriptor/) | 1.0.0-draft.1 | `schema.json` | 24 |
| Verifier interface `eca.verifier` (minimal) | [`verifier-interface/`](verifier-interface/) | 1.0.0-draft.1 | `schema.json` | 8 |
| Coordinator protocol | [`../spec/coordinator-protocol.md`](../spec/coordinator-protocol.md) | 1.0.0-draft.4 | — | — |
| Limits register | [`../limits-register/`](../limits-register/) | entries proposed | — | — |

The meaning of every uncertainty bound is defined once, in [`../spec/uncertainty.md`](../spec/uncertainty.md).

## Rules for every contract here

- **Versions.** `MAJOR.MINOR.PATCH-draft.N`. On the wire a draft is `(major, "draft.N")`; two different drafts never interoperate. Every revision gets a new number and a changelog entry; a pushed draft is never edited in place.
- **Must-understand.** A field may be safe-to-ignore only if ignoring it is conservative (`eca.xf` Rule 5.1). In JSON documents every member outside `advisory` is must-understand.
- **No vehicle limits.** Nothing here may encode a limit of Python, NumPy, QEMU or today's hardware. The executable references are specifications, not prototypes. They use the standard library and `jsonschema` for structural checks; the security references under `exchange-format/security/` also use `cryptography`. The test selection in [Running every check](#running-every-check) also requires NumPy, for `architecture/spec/uncertainty/test_reference.py` ([M-publication-0004 to M-publication-0006](../../evidence/measurement-log/publication.jsonl)).
- **One artifact.** Each contract's schema, reference and vectors are generated from or checked against each other by tests, so they cannot drift apart (audit A3).

## Running every check

```bash
python3 -m pytest -q architecture/spec/uncertainty architecture/contracts
```

The command needs `pytest`, `jsonschema`, NumPy and `cryptography`. NumPy is imported by `architecture/spec/uncertainty/test_reference.py`. `cryptography` is imported by `architecture/contracts/exchange-format/security/ref/test_record_protection.py`. Without them, collection stops with an import error and no check runs (M-publication-0004, M-publication-0005). With all four installed, the recorded runs at `6a992a3` passed all 408 checks (M-publication-0006). See the [measurement log](../../evidence/measurement-log/publication.jsonl).
