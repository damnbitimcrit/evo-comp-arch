# Public snapshot

This repository starts at commit `4986a3f`, a snapshot of commit `8b577b9` on `main` in Square 0's private development repository, `damnbitimcrit/sq0`, taken on 2026-12-03. The development history, branches and pull requests are not included; later changes are in this repository's history. Documents that name `damnbitimcrit/sq0`, such as [D06](architecture/decisions/D06-repository.md) and [D-recursive-evolution-01](architecture/decisions/D-recursive-evolution-01-repository-public.md), refer to the development repository.

Some files from the source commit are not included, and some are published with passages removed. [Redacted and private references](#redacted-and-private-references) explains the markings. Licence notices and upstream credits are in [LICENSING.md](LICENSING.md).

## What you can rerun

Each result holds for the configuration its record names. Failures, counterexamples and negative results are published with the components they concern.

- **trit5:** `make -C implementation/trit5 test-python test-host`, with GCC, GNU Make and Python 3. See [Run the host tests](implementation/README.md#run-the-host-tests). The RISC-V and llama.cpp interoperability tests are in the [trit5 guide](implementation/trit5/README.md#build-and-test).
- **Contracts and uncertainty semantics:** `python3 -m pytest -q architecture/spec/uncertainty architecture/contracts`, as given in the [contracts guide](architecture/contracts/README.md#running-every-check).
- **Python prototype and harness:** pytest suites in `implementation/eca` and `implementation/harness`, with pinned dependencies in each `requirements.txt`.
- **Formal models:** TLA+ and ProVerif models under `architecture/spec/` and `architecture/contracts/`, with their configurations and recorded outputs. They include the supervisor's state-machine models in `architecture/spec/wp1-machines/`, which also have Python explorers. Rerunning the models needs TLC or ProVerif.
- **RISC-V bring-up:** `build.sh` rebuilds everything needed to boot the Linux guest under Xvisor, from downloads pinned by commit or sha256, and `run.sh measure` repeats the timed boots on QEMU TCG. See [bring-up](implementation/supervisor/bringup/README.md).
- **Measurement log:** the [measurement log](evidence/measurement-log/README.md) has 329 records. Each of the 300 unredacted records gives the command that produced it. Recorded commands use the development machine's paths: `/home/user/sq0` is the repository root, and `/home/user/build` is a build directory outside it.

## What you can read but not rerun

- **Ring −1 supervisor:** public as design, in the [architecture overview](ARCHITECTURE.md) and the proposals, decisions and limits that concern it. Its state-machine models are listed above. Its implementation and test results are not in this repository. Documents that report supervisor behaviour, campaign outcomes or measurements from that work cite records that cannot be checked here.
- **Patch-policy conformance suite:** its design, oracle, review and results are here; building it needs the supervisor library it tests.
- **Prior-art ledger:** the summaries are here; rebuilding the ledger needs its raw records.
- **Governance graphs:** `architecture/governance/graphs/derive_evidence.py` derives graph edges from the development repository's branches. Its results are recorded as edges in `sessions.json`, which `selfapproval.py` reads.

## Review and reproducibility

Much of the checking was done by AI agents of one model family, and documents say so where it applies. A review by agents of the same model family establishes neither that a result reproduces nor that it was independently verified. A recorded rerun establishes reproducibility for the configuration it records.

## Redacted and private references

- **Removed passages** are replaced by a note in square brackets, for example "[Details of an unresolved upstream issue are kept in the project's private repository.]".
- **Links to files not in this repository** are replaced by the link text followed by "(kept in the private repository)". Paths named in text or code without a link are left as written; the file may not be here.
- **Redacted measurement records:** 29 of the 329 records are stubs that keep `schema`, `id`, `date` and `workstream`, with `"redacted": true` and a `notes` field.
- **Local paths:** placeholders such as `<work>` and `<tools>` replace paths on the machines that ran the work in a few model-checker logs and result files. Some paths were removed from notes.
- **Identifiers of records not in this repository:** claims-ledger records (`PA-…`, `F…`, `W-…`, `NEW-…`), design-audit findings (a letter and a number, such as `A3` or `C14`), and lines of the original design document, revision 63 (`doc:…`). The identifier names the source, but the claim it supports cannot be checked here. Measurement records (`M-…`) are in the measurement log.

## Not in this repository

| Category | Contents |
|---|---|
| Unresolved issues in upstream software | Technical details of issues in upstream projects that the supervisor work builds on and that are not fixed upstream. One is under responsible private disclosure ([D07](architecture/decisions/D07-a2-disclosure.md)). Withheld for this reason: the supervisor decision core, the Xvisor adapter, the fault suite and guest test programs, the supervisor experiments, the x86 baseline, the Tier 2 model evaluation, the supervisor design documents, the design audit, the work package 1 reports and the claims ledger. |
| Disclosure | The disclosure draft and the disclosure process. |
| Agent operating records | Prompts and task briefs for AI agents, workflow scripts, session handoff notes, raw agent outputs and reader reports. |
| Access control | The setup of the development repository's signing, permissions and hidden-test custody. |
| Copied text and contact data | Raw prior-art search records, which hold copied abstracts and contact data, and the governance prior-art ledger. |
| Unsettled status | Files whose publication status could not be settled. |

Hidden test material (held-out items, answer keys, seeds and salts) is not in this repository. The [workloads](evidence/workloads/README.md) folder holds only the commitments to it.
