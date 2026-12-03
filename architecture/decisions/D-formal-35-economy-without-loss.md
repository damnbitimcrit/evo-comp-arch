# D-formal-35: Economical exchange encoding without loss of meaning or extensibility

- **Status:** investigation approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** formal (on `ws/formal`)
- **Formerly:** D-formal-35 on ws/formal (renamed under D-wp1-30, collision-free identifiers)
- **Background:** owner direction on the waist's metadata overhead; formal economy panel

## Decision

The economy investigation of the exchange format continues. It must not sacrifice semantic integrity or extensibility.

## Owner's words

"The exchange format overhead: POTENTIALLY an early indication that ECA may benefit from hierarchical metadata, shared uncertainty descriptors, batching and implicit context rather than attaching full metadata to every individual value. Don't sacrifice the richness of the contracts. Investigate more economical ways of expressing them."

"Continue the format economy panel without sacrificing semantic integrity or extensibility."

## Consequences

- formal: an economical encoding goes into `eca.xf` draft.3 only if:
  - every value expands to exactly its full representation, bound and provenance;
  - unknown extensions keep working (D-formal-28);
  - integrity and authentication (D-formal-33) cover the economical form.
