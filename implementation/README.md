# Implementation

Square 0's implementation is experimental. The [architecture overview](../ARCHITECTURE.md) describes the target. Each result below applies to its documented configuration.

| Component | Maturity | Scope and evidence |
| --- | --- | --- |
| RISC-V guest bring-up | Demonstrated | An unmodified Linux guest booted to a shell under Xvisor on QEMU/TCG. See [bring-up](supervisor/bringup/README.md). |
| Ring −1 supervisor | Partially implemented; not in this public snapshot | The Xvisor adapter and portable decision core exercise selected fault paths with an oracle Tier 2. The integration uses a rollback stub. The code, the fault suite and its results are kept in the project's private repository, because their tests and notes describe unresolved issues in upstream software. The [campaign register](../evidence/reports/wp1-campaigns.md) lists the campaigns and how each ended. See [public evidence and reproduction limits](../PUBLIC-SNAPSHOT.md#evidence-and-reproduction). |
| trit5 | Demonstrated in tested configurations | The packing library and TQ1_0 interoperability checks have a [reference and test suite](trit5/README.md). |
| ECA reference | Experimental | The [Python prototype](eca/DESIGN.md) includes emulated engines, an exchange boundary and a coordinator. The [hybrid experiments](eca/experiments/hybrid/README.md) use development workloads and energy proxies. The [milestone report](../evidence/reports/2026-12-02-ref-impl-1.md) records unfavorable results and pending reruns. |
| Experimental harness | Experimental | Benchmark and measurement tools, numerical verifiers and a [fault-injection prototype](harness/sq0h/gate1/README.md). The [campaign register](../evidence/reports/exp-framework-campaigns.md) records completed and pending work. Reviews document [numerical verification limits](harness/docs/reviews/verify-0.2.0.md) and [injection and classification limits](harness/docs/reviews/gate1-injector.md). |
| Cross-device computing and physical engines | Proposed | Computational Accumulation remains architecture research. See the [exploration scope](../architecture/decisions/D-wp1-27-accumulation-exploration-scope.md) and [hardware build plan](../ARCHITECTURE.md#three-phase-three-gate-build-plan). |

Use the component guides for setup and reproduction. Independent verification is scoped to the artifact, conditions and failure modes named in its evidence. See the [evidence index](../evidence/README.md) and [licensing and upstream credits](../LICENSING.md).

## Run the host tests

The trit5 host tests exercise the C packing library and its Python reference. They require GCC, GNU Make, and Python 3. From the repository root, run:

```sh
make -C implementation/trit5 test-python test-host
```

On Ubuntu 24.04 with GCC 13.3 and Python 3.13, the recorded runs passed 3,045 Python checks and 39,463 C checks. The C and Python reference dumps matched across all 1,885 lines. See M-wp1-0005, M-wp1-0001, and M-wp1-0003 in the [measurement log](../evidence/measurement-log/wp1.jsonl).

The [trit5 guide](trit5/README.md#build-and-test) covers the RISC-V and llama.cpp interoperability tests and their prerequisites.
