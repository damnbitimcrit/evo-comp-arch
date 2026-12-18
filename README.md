# Square 0

Square 0 is a research project developing the Evolvable Computing Architecture (ECA). Programs specify requirements for accuracy, reliability, and resource use. Versioned contracts describe engine capabilities and let engines exchange intermediate results with explicit representations, uncertainty bounds, and provenance. The target coordinator reserves resources for fallback before admitting work and can revise the execution plan as verification evidence arrives.

## Current state

The repository contains draft contracts and checked models, a Python coordinator with emulated engines, a numerical verification and benchmarking harness, and a C library for ternary packing. An unmodified Linux guest booted to a shell under Xvisor on RISC-V emulated by QEMU. In the private repository, one operation, a linear solve on development workloads, now runs end to end through the coordinator, the harness's verifier and the formal specifications' reference predicate and codec. On 2026-12-17 that path's components were accepted as the draft.1 development integration baseline; the acceptance qualifies nothing. The supervisor and the evolution demonstration are not yet connected to that path, and no component has been externally validated. [Project status](STATUS.md) gives the maturity of each capability, the integration results and the plan. The implementation and evidence guides describe the tested configurations, failed runs, and remaining verification limits.

## Research objectives

ECA aims to recover from faults, adapt execution, and evolve its contracts under controlled adoption and rollback. This includes detecting silent data corruption, verifying results independently, and choosing numerical radix and precision at runtime. Engines would handle fine-grained operations autonomously where coordination overhead outweighs the benefit.

Computational Accumulation explores combining owner-authorized devices into a persistent computing environment. Local heuristics and AI models could assist with resource decisions while the owner retains authority over device participation, data access, and adoption of changes.

## Start here

- [Project status](STATUS.md): capability maturity, the integrated path, adopted principles and development plan.
- [Architecture overview](ARCHITECTURE.md): the contract layer, contract lifecycle, collaboration loop, supervisor and build plan, with diagrams.
- [Contracts, specifications and decisions](architecture/README.md).
- [Implementation guide](implementation/README.md): the maturity of each component, with links to setup and test instructions.
- [Evidence index](evidence/README.md): measurements, reports, negative results and their limits.
- [Licensing and upstream credits](LICENSING.md).

This repository is a curated public snapshot of the project's private development repository. [Public snapshot](PUBLIC-SNAPSHOT.md) explains what it leaves out and how to read citations of records that are not public.
