# Architecture

The [architecture overview](../ARCHITECTURE.md) describes the contract layer, lifecycle, adaptive collaboration, supervisor and build gates. Implementation status is tracked in the [implementation guide](../implementation/README.md), and the maturity of each capability in [project status](../STATUS.md). The contract and specification texts are unreleased drafts; decisions in the register govern design and reporting, and are not implementations.

| Area | Contents |
| --- | --- |
| [Contracts](contracts/README.md) and [specifications](spec/README.md) | Experimental drafts, conformance vectors, executable references and model checks |
| [Decision register](decisions/README.md) | Recorded decisions and their scope |
| [Limits register](limits-register/README.md) | Physical, mathematical and engineering constraints, with proposed entries identified |
| [Governance](governance/README.md) | Lifecycle and authority models and the limits of their checks |
| [Proposals](proposals/) | Candidate changes with their status and supporting evidence |

## Research direction

At runtime, ECA would coordinate work where the gain justifies the overhead. Engines could handle fine-grained operations autonomously and switch numerical radix or precision where supported and permitted by the workload. Adaptive checks and independent verification would help detect silent corruption and support recovery or containment.

Computational Accumulation explores keeping owner-authorized devices useful across hardware generations, subject to their capabilities, reliability and energy cost. Local heuristics and models could help allocate work. The owner retains authority over participation, data access and adoption of changes.

Contract evolution uses independent verification, staged adoption and rollback, with old data remaining readable. Evolving the verification and governance rules themselves without circular approval remains an open research question.

The original design document was referenced as revision 63 at bootstrap. It is not public; documents cite it by line as `doc:…`. The [Step 0 report](../evidence/reports/2026-11-30-step0.md) records the initial review. The design audit and the workstream instructions are kept in the project's private repository; see [Public snapshot](../PUBLIC-SNAPSHOT.md).
