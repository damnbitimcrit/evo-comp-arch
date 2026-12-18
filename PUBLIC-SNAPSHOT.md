# Public snapshot

The public repository began at `4986a3f` on 2026-12-03, from `sq0` revision `8b577b9`. References to `damnbitimcrit/sq0` identify the private development repository. See [Licensing and credits](LICENSING.md) for component terms and upstream notices.

[Project status](STATUS.md) summarizes the private repository at `a58e4a16`, whose latest records are dated 2026-12-17; the summary was prepared on 2026-12-18. The files here remain those of `8b577b9`. Later code, results and records are not included, among them the integration layer and its records, the evidence for the draft.1 development integration baseline, the coordinator's request observer, the harness's development fault interface, the evolution demonstration, the supervisor's rollback and recovery experiments, and later verification campaigns.

## Evidence and reproduction

The [implementation guide](implementation/README.md) links to setup and tests. What can be run from these files is the components as of `8b577b9`, with the tests their guides describe. Results from later private revisions, including those in project status, are reported as summaries and cannot be rerun from this snapshot. The [evidence index](evidence/README.md) covers measurements, failed runs, counterexamples, and the configurations they apply to.

The Ring −1 supervisor design and state-machine models are public. Its implementation and fault-test records are private. The integrated demonstration cannot be rerun from this snapshot: it runs component revisions later than this snapshot, observes requests through a coordinator interface added after it, and injects faults through the harness's unpublished development fault interface. Its results appear in project status as summaries only. Rebuilding the prior-art ledger and deriving the governance graph from development history require private inputs. The published governance graph can be analyzed from its recorded edges.

Much of the review used agents from one model family. Reproduction claims refer to recorded reruns and their configurations. Independent verification requires separate evidence.

## Redacted and private references

Bracketed notes mark removed passages. A reference marked “kept in the private repository” identifies a source outside the snapshot. Redacted measurement entries retain the record ID, date, and workstream with `redacted: true`. Of the 336 measurement records in this snapshot, 29 are redacted. Identifiers such as `PA-…`, `A3`, and `doc:…` may refer to private records. In recorded commands and logs, `<work>` and `<tools>` stand for local work and tool paths.

Held-out workloads are represented by [commitments](evidence/workloads/README.md). The test items and reveal material remain private.

Additional exclusions:

- Unresolved upstream findings and disclosure records, including the design audit, WP1 reports, and claims ledger.
- Internal prompts, workflows, coordination and handoff notes, and raw review records.
- Repository access, signing, and hidden-test custody details.
- Raw prior-art records containing copied abstracts or contact data.
- Files with unresolved publication status.
- Material added to the private repository after `8b577b9`, pending publication review.
