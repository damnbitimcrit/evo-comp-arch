# Public snapshot

The public repository began at `4986a3f` on 2026-12-03, from `sq0` revision `8b577b9`. References to `damnbitimcrit/sq0` identify the private development repository. See [Licensing and credits](LICENSING.md) for component terms and upstream notices.

## Evidence and reproduction

The [implementation guide](implementation/README.md) links to setup and tests. The [evidence index](evidence/README.md) covers measurements, failed runs, counterexamples, and the configurations they apply to.

The Ring −1 supervisor design and state-machine models are public. Its implementation and fault-test records are private. Rebuilding the prior-art ledger and deriving the governance graph from development history require private inputs. The published governance graph can be analyzed from its recorded edges.

Much of the review used agents from one model family. Reproduction claims refer to recorded reruns and their configurations. Independent verification requires separate evidence.

## Redacted and private references

Bracketed notes mark removed passages. A reference marked “kept in the private repository” identifies a source outside the snapshot. Redacted measurement entries retain the record ID, date, and workstream with `redacted: true`. Of the 336 measurement records in this snapshot, 29 are redacted. Identifiers such as `PA-…`, `A3`, and `doc:…` may refer to private records. In recorded commands and logs, `<work>` and `<tools>` stand for local work and tool paths.

Held-out workloads are represented by [commitments](evidence/workloads/README.md). The test items and reveal material remain private.

Also private: technical details of unresolved issues in upstream software, including one under responsible private disclosure ([D07](architecture/decisions/D07-a2-disclosure.md)), with the design audit, the work package 1 reports, and the claims ledger; the disclosure draft and process; agent prompts, task briefs, workflow scripts, handoff notes, raw agent outputs, and reader reports; the setup of repository signing, permissions, and hidden-test custody; raw prior-art search records and the governance prior-art ledger, which hold copied abstracts and contact data; and files whose publication status was not settled.
