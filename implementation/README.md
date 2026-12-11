# Implementation

Square 0's implementation is experimental. The [architecture overview](../ARCHITECTURE.md) describes the target, and [project status](../STATUS.md) defines the maturity levels used below. The maturity column reflects the private development repository at `44b4fff` (2026-12-11). The linked guides come from this snapshot's earlier revision and may describe an earlier state. Each result applies to its documented configuration. The components run separately, except on the integrated path below, and none has been externally validated or qualified.

| Component | Maturity | Scope and evidence |
| --- | --- | --- |
| RISC-V guest bring-up | Demonstrated | An unmodified Linux guest booted to a shell under Xvisor on QEMU/TCG. See [bring-up](supervisor/bringup/README.md). |
| Ring −1 supervisor | Implemented in part; demonstrated in small same-family runs; not in this public snapshot | The Xvisor adapter and portable decision core exercise selected fault paths with an oracle Tier 2 stand-in, not a learned model. The first ROLLBACK stages are built and have smoke tests only. When a patch skipped a load-bearing store, the guest kept running with silently wrong output. Recovery and safe recovery are not established. The code, the fault suite and its results are kept in the project's private repository, because their tests and notes describe unresolved issues in upstream software. The [campaign register](../evidence/reports/wp1-campaigns.md) lists the earlier campaigns and how each ended. See [public evidence and reproduction limits](../PUBLIC-SNAPSHOT.md#evidence-and-reproduction). |
| trit5 | Demonstrated in tested configurations | The packing library and TQ1_0 interoperability checks have a [reference and test suite](trit5/README.md). |
| ECA reference | Implemented; demonstrated on emulated engines | The [Python prototype](eca/DESIGN.md) includes emulated engines, an exchange boundary and a coordinator. Later private revisions add exploratory and assurance tracks, input-integrity binding, and a promotion transition that is built but not integrated. The reference cannot establish that a requirement is met while verifier reliability is unknown. The [hybrid experiments](eca/experiments/hybrid/README.md) use development workloads and modelled energy proxies. The [milestone report](../evidence/reports/2026-12-02-ref-impl-1.md) records unfavorable results. |
| Experimental harness | Implemented; demonstrated on development workloads | Benchmark and measurement tools, numerical verifiers and a [fault-injection prototype](harness/sq0h/gate1/README.md) on a bare-metal stand-in. The [campaign register](../evidence/reports/exp-framework-campaigns.md) records the earlier completed and pending work; later campaigns, including refuted verification routes, are private. Reviews document [numerical verification limits](harness/docs/reviews/verify-0.2.0.md) and [injection and classification limits](harness/docs/reviews/gate1-injector.md). |
| Integrated execution path | Implemented; demonstrated for one operation on emulated engines | The private Demonstration workstream runs `linalg.solve` from an `eca.req` draft.1 request through the ECA reference coordinator and engines, the harness's verifier and the formal workstream's reference predicate and codec, on development workloads in one process, without changing the components. No request reaches a met verdict while the verifier's defect probability is unknown. The coordinator's own Python took 95 % of request time, and the emulated low-precision engines changed no outcome. Faults in the fallback engine were detected and not recovered. The supervisor, the evolution demonstration and physical engines are not on the path. Its code and records are private; [project status](../STATUS.md#integration) summarizes the results. |
| Evolution demonstration | Implemented in a sandbox; functional, not sound; not in this public snapshot | A sandbox demonstration of proposing, evaluating, authorizing, adopting and reversing changes. Authority separation is not met, and reversibility and atomicity are partly met. See [project status](../STATUS.md#capabilities). |
| Cross-device computing and physical engines | Vision | Computational Accumulation remains architecture research. See the [exploration scope](../architecture/decisions/D-wp1-27-accumulation-exploration-scope.md) and [hardware build plan](../ARCHITECTURE.md#three-phase-three-gate-build-plan). |

Use the component guides for setup and reproduction. Independent verification is scoped to the artifact, conditions and failure modes named in its evidence. See the [evidence index](../evidence/README.md) and [licensing and upstream credits](../LICENSING.md).

## Run the host tests

The trit5 host tests exercise the C packing library and its Python reference. They require GCC, GNU Make, and Python 3. From the repository root, run:

```sh
make -C implementation/trit5 test-python test-host
```

On Ubuntu 24.04 with GCC 13.3 and Python 3.13, the recorded runs passed 3,045 Python checks and 39,463 C checks. The C and Python reference dumps matched across all 1,885 lines. See M-wp1-0005, M-wp1-0001, and M-wp1-0003 in the [measurement log](../evidence/measurement-log/wp1.jsonl).

The [trit5 guide](trit5/README.md#build-and-test) covers the RISC-V and llama.cpp interoperability tests and their prerequisites.
