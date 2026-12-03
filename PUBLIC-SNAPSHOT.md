# Public snapshot

This repository is a curated public snapshot of Square 0's private development repository, taken on 2026-12-03 from commit `8b577b9` of its `main` branch. It is published without the development history, branches or pull requests. Records that name `damnbitimcrit/sq0`, such as [D06](architecture/decisions/D06-repository.md) and [D-recursive-evolution-01](architecture/decisions/D-recursive-evolution-01-repository-public.md), refer to that development repository, which is now private. Files were reviewed one by one before publication. Some were left out, and some were published with passages removed.

## What is left out

| Category | What stays private |
|---|---|
| Unresolved issues in upstream software | Technical details of issues found in upstream projects that the supervisor work builds on and that are not fixed upstream. One is under responsible private disclosure ([D07](architecture/decisions/D07-a2-disclosure.md)). This keeps most of the Ring −1 supervisor work private: the decision core, the Xvisor adapter, the fault suite and guest test programs, the supervisor experiments, the x86 baseline, the Tier 2 model evaluation, the supervisor design documents, the design audit, the work package 1 reports and the claims ledger. |
| Disclosure | The disclosure draft and the disclosure process. |
| Agent operating records | Prompts and task briefs for AI agents, workflow scripts, session handoff notes, raw agent outputs and reader reports. |
| Access control | How the development repository's signing, permissions and hidden-test custody are set up. |
| Copied text and contact data | Raw prior-art search records, which hold copied abstracts and contact data; the governance prior-art ledger. |
| Uncertain | Files whose publication status could not be settled were left out. |

Hidden test material (held-out items, answer keys, seeds and salts) is not in this repository; the [workloads](evidence/workloads/README.md) folder holds only the commitments to it.

## How changes are marked

- A removed passage is replaced by a note in square brackets, for example "[Details of an unresolved upstream issue are kept in the project's private repository.]".
- A link to a file that is not public is replaced by its text and "(kept in the private repository)". Paths to private files that are named in text or code, without a link, are left as written.
- In the measurement log, a removed record keeps its `id`, `date` and `workstream`, and carries `"redacted": true` and a note.
- Local paths of the machines that ran the work were replaced by placeholders such as `<work>` and `<tools>` in a few model-checker logs and result files, and removed from some notes.

## What the public evidence covers

- **Contracts, specifications, governance models, the Python prototype, the harness, trit5 and the RISC-V bring-up** are public with their tests, results and reviews. Their own failures, counterexamples and negative results are published.
- **The Ring −1 supervisor** is public as design: the [architecture overview](ARCHITECTURE.md), the proposals, decisions and limits that concern it, and the state-machine models in `architecture/spec/wp1-machines/`. Its implementation and test results are not public. Where a public document reports supervisor behaviour, campaign outcomes or measurements from that work, the supporting record cannot be checked from this repository.
- **Citations of private records.** Documents cite records by identifier: measurement records (`M-wp1-…`), claims-ledger records (`PA-…`, `F…`, `W-…`, `NEW-…`), audit findings (letters and numbers such as `A3` or `C14`), and the original design document by line (`doc:…`). The original design document, revision 63, is not public. Where the record is private, the identifier names the source, but the claim it supports cannot be checked here.
- **Reproduction.** Commands that need private inputs do not run from this snapshot: rebuilding the prior-art ledger needs its raw records, and the patch-policy conformance suite needs the supervisor library it tests.
- **Independence.** Much of the checking was done by AI agents of one model family. Documents say so where it applies. A review by agents of the same model family establishes neither that a result reproduces nor that it was independently verified. A recorded rerun establishes reproducibility for the configuration it records.
