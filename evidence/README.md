# Evidence

This directory keeps measurements, reproductions, failed runs and unresolved findings with their conditions. A passing test is evidence for the mechanism and configuration it exercised. Most reviews and reruns recorded here were made by agents of one model family. They establish reproduction, independent-method checks and proofs where cited, not external validation. [Project status](../STATUS.md) summarizes what the evidence establishes, including later private results.

| Area | Contents |
| --- | --- |
| [Measurement log](measurement-log/README.md) | Per-workstream records, uncertainty and reproduction commands |
| [Reports](reports/) | Milestones, review findings and campaigns, including [Step 0](reports/2026-11-30-step0.md). The design audit and the work package 1 reports are kept in the private repository |
| [Prior art](prior-art/README.md) | Version pins, reuse map, patent landscape, opportunities, coverage gaps and inaccessible sources. The claim-by-claim ledger is kept in the private repository |
| [Research log](research-log/) | Observations on recursive evolution and workstream decisions |
| [Workloads](workloads/README.md) | Development sets and commit–reveal procedures for held-out workloads |
| [Scripts](scripts/) | Checks and analysis used by the reports |

## Research references

- Mixed-precision iterative refinement and its baselines are documented in the [hybrid experiment](../implementation/eca/experiments/hybrid/README.md). The claims ledger, which records source checks for HPL-MxP, Carson and Higham's GMRES-based refinement, and the Hager–Higham condition estimate, is kept in the private repository.
- The [upstream reuse map](prior-art/reuse-map.md) and [version pins](prior-art/version-pins.md) identify the software and hardware precedents considered for the build plan.
- The [governance prior-art summary](../architecture/governance/prior-art/README.md) covers precedents for protocol evolution, verification and authority. Its item-by-item ledger is kept in the private repository.

Failed experiments remain in the record. Corrections use a new record with `supersedes` to preserve the original result.

Some records here are redacted stubs, and some cited records are not in this repository. [Redacted and private references](../PUBLIC-SNAPSHOT.md#redacted-and-private-references) explains how to read them.
