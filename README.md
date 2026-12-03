# Square 0

Square 0 is a research project developing the Evolvable Computing Architecture (ECA). ECA coordinates different compute engines under explicit requirements for accuracy, reliability and resource use. Versioned contracts describe what each engine can do and carry representation, uncertainty and provenance with intermediate results. A coordinator checks progress while work runs, changes the plan when requirements are at risk, and reserves resources for a fallback before work starts.

## What exists today

- **Contracts and models.** Experimental drafts of the requirement, engine-descriptor, exchange-format and verifier-interface contracts, with conformance vectors, reference codecs, TLA+ and ProVerif models, and a register of physical, mathematical and engineering limits.
- **Reference prototype.** A Python coordinator with emulated engines (64-bit digital, low-precision integer and float, analog, ternary and sampling) and an exchange boundary.
- **Experimental harness.** Benchmark and measurement tools, numerical verifiers and a prototype fault injector for the supervisor's first gate.
- **trit5.** A C library that packs ternary values, tested against llama.cpp's TQ1_0 format on x86-64 and on riscv64 under emulation.
- **RISC-V bring-up.** An unmodified Linux guest boots to a shell under Xvisor on emulated RISC-V (QEMU TCG).
- **Evidence.** A measurement log with reproduction commands, milestone and campaign reports, research logs and prior-art summaries.

## What is experimental

All of it. The contracts are drafts, and the code is prototypes. Each result holds only for the configuration its evidence names. Most results come from emulated engines, energy proxies or QEMU TCG, not from hardware. Much of the checking so far was done by AI agents of one model family, which shows that a result reproduces, not that it was checked independently. Reports list failed runs, unfavorable results and open verification limits next to the results.

## Where the project is going

ECA aims for self-healing, self-optimizing and self-evolving computation. The research covers:
- adaptive fault detection and independent verification against silent data corruption;
- coordination only where the gain justifies the overhead;
- choosing numerical radix and precision at run time;
- a Ring −1 supervisor beneath the guest operating system that contains and repairs faults, built in three gated phases: QEMU, then open FPGA hardware, then optional custom silicon;
- Computational Accumulation: combining devices an owner authorizes into one persistent computing environment.

## Start here

- [Architecture overview](ARCHITECTURE.md): the contract layer, contract lifecycle, collaboration loop, supervisor and build plan, with diagrams.
- [Contracts, specifications and decisions](architecture/README.md).
- [Implementation guide](implementation/README.md): the maturity of each component, with links to setup and test instructions.
- [Evidence index](evidence/README.md): measurements, reports, negative results and their limits.
- [Licensing and upstream credits](LICENSING.md).

This repository is a curated public snapshot of the project's private development repository. [Public snapshot](PUBLIC-SNAPSHOT.md) explains what it leaves out and how to read citations of records that are not public.
