# ECA architecture

These diagrams describe the target architecture and build plan, not an implemented system. [Project status](STATUS.md) records which parts exist and the evidence for each, and the [implementation guide](implementation/README.md) records prototype maturity and demonstrated behavior. The [evidence index](evidence/README.md) links results, limitations and unresolved findings.

## Contract waist

Programs specify requirements. Engines register descriptors and can be replaced behind the negotiated interface. Exchanged values carry a representation, uncertainty under a common contract, and provenance. Unknown critical elements block dependent commits.

```mermaid
flowchart TD
    Programs["Programs state requirements"]
    Waist["Versioned contract waist<br/>Requirements · engine descriptors · exchange format<br/>Verifier interface · coordinator protocol · limits register"]
    Engines["Engines join by descriptor<br/>Digital · analog · probabilistic · multi-radix<br/>Photonic · quantum · molecular · future engines"]
    Programs <--> Waist
    Waist <--> Engines
```

## Contract evolution lifecycle

Six states: five form the adoption path, and Rejected is a separate terminal outcome. Verifier and governance versions follow the same lifecycle under separate, higher authority. Retired and Rejected versions stay readable, with their specifications, evidence and reference adapters, so old data can still be read.

```mermaid
stateDiagram-v2
    [*] --> Proposed
    Proposed --> Experimental: Independent verification passes
    Proposed --> Rejected: Verification fails or the proposal is withdrawn
    Experimental --> Adopted: Staged rollout, approved at the required authority, of the version verified
    Experimental --> Rejected: Fails or is outperformed
    Adopted --> Experimental: Roll back adoption
    Adopted --> Deprecated: Successor adopted
    Deprecated --> Adopted: Part of the successor's rollback, in the same step
    Deprecated --> Retired: No dependents without an adapter, and the successor is adopted
    Rejected --> [*]: Retain version and evidence
    Retired --> [*]: Specification and adapter stay published
```

The lifecycle keeps seven rules:
1. One gate per step: no version goes from Proposed to Adopted directly. A compatible minor extension is a new version: it enters as Proposed and follows this lifecycle, and its predecessor is deprecated when it is adopted.
2. A version that has run stays readable, whatever its later state.
3. Acceptance for new work is a separate policy. It can be revoked for an Adopted or Deprecated version, for example when a flaw is found before any successor exists. Revocation never affects readability.
4. A version retires only when nothing depends on it without an adapter and its successor is adopted.
5. The default for new work is always an adopted version, and while any version is adopted, exactly one is the default. If the default's acceptance is revoked, new work has no accepted default until a successor is adopted.
6. A deprecated version always has an adopted successor. Rolling back the successor returns the predecessor to Adopted in the same step.
7. The version adopted is the version verified. The adoption record names the content hash of the version verified and of the version adopted, and adoption is refused unless they are equal. Adopting part of a verified change, or a modified one, makes a new version, which goes back to Proposed.

Checked with Formal's two-version model of this diagram (`eca.meta` draft.3): in every reachable state, a deprecated version has an adopted successor and the default is an adopted version (rules 5 and 6); rules 2 and 4 hold by construction of the model. The four situations the rules call for are reachable: revoking a flawed version that has no successor, rejecting a failed proposal, reversing an adoption, and returning to the predecessor. A Python explorer and a TLA+ transcription by the same workstream agree on every invariant verdict, which guards against transcription errors, not against modelling choices they share. The diagram before 2026-12-02 drew rollback without the predecessor's same-step return: in six steps it left a deprecated version with no adopted successor and the default on a version that was no longer adopted.

## Reserve-first adaptive collaboration loop

Admission reserves the fallback budget before work begins. Engines share intermediate results and check progress in flight. Replanning and fallback reuse verified state. An owner waiver accepts residual risk, and the outcome records it separately.

```mermaid
flowchart TD
    Request["Request with requirements and total budget"] --> Admit{"Can the fallback fit?"}
    Admit -->|No| Decline["Report before spending"]
    Admit -->|Yes| Reserve["Reserve fallback budget"]
    Reserve --> Plan["Plan across engines for time, energy, accuracy and reliability"]
    Plan --> Run["Engines collaborate and exchange intermediate results"]
    Run --> Check{"Requirements met in flight?"}
    Check -->|Yes| Commit["Commit result and bounds"]
    Check -->|No| Budget{"Spendable budget left?"}
    Budget -->|Yes| Replan["Replan from verified state<br/>Swap or add engines"]
    Replan --> Run
    Budget -->|No| Fallback["Run fallback on the reserve<br/>Start from best verified state"]
    Fallback --> Outcome["Record bounds and outcome<br/>Requirement met · waived · unmet"]
```

The outcome includes the result as allowed by the request. Replay records retain what cannot be reconstructed.

## Ring −1 system architecture

The supervisor runs beneath the guest OS in memory the guest cannot map. The initial configurable policy tries rollback and rerun for faults without a PASS rule, then consults Tier 2 if the fault recurs. Containment starts at the smallest affected failure domain.

```mermaid
flowchart TD
    subgraph Guest["Guest layers"]
        Comfort["Sandboxed desktop and apps"]
        Core["Core guest with minimal kernel and terminal"]
    end
    subgraph Supervisor["Ring −1 supervisor"]
        Fast["Tier 1 fast path"]
        Deep["Tier 2 repair proposal"]
        Actions["Action menu<br/>PASS · ROLLBACK · RESTART · JMP · PATCH · HALT<br/>Verify patches before applying"]
        Fast -->|Routine decision or rollback| Actions
        Fast -->|Escalate recurring fault| Deep
        Deep --> Actions
    end
    Hardware["Phase 2 hardware target<br/>Virtualization-capable core · snapshot and fault state<br/>NPU queue · ternary arithmetic · adaptive links where supported"]
    Fabric["Reused memory fabric via supervisor client"]
    Peers["Peer memory"]
    Comfort -->|Faults| Fast
    Core -->|Faults| Fast
    Actions -->|Actions and log| Core
    Hardware -->|Telemetry and fault context| Fast
    Actions -->|Snapshot, restore and NPU jobs| Hardware
    Actions <--> Fabric
    Fabric <--> Peers
```

## Three-phase, three-gate build plan

Each gate precedes the next phase. Phase 1 uses RISC-V and Xvisor in QEMU. CVA6 with hardware virtualization is the initial FPGA candidate. The memory-fabric client starts after Gate 1, and adaptive links depend on board support.

```mermaid
flowchart TD
    QEMU["Phase 1 · QEMU<br/>RISC-V supervisor, fault actions and rollback<br/>Tier 1 rules and Tier 2 model port"]
    G1{"Gate 1 · Linux fault suite<br/>1a mechanism with oracle Tier 2<br/>1b learned Tier 2"}
    FPGA["Phase 2 · Open FPGA hardware<br/>Snapshot and fault state, NPU queue and ternary arithmetic<br/>Evaluate a Tier 1 model against rules"]
    G2{"Gate 2 · Equivalent suite on the board<br/>Runs without x86 and Tier 1 model beats rules"}
    Silicon["Phase 3 · Optional custom FD-SOI silicon<br/>Per-bank body bias, multilevel links and native ternary research"]
    G3{"Gate 3 · Measure leakage and density gains<br/>against the same design at fixed bias"}
    QEMU --> G1 --> FPGA --> G2 --> Silicon --> G3
```

Gate 1 uses independent injection, including cases without guest hints, and the shipped safety policy. Recovery requires correct workload output, including after rollback for transient faults. Use justified sample sizes and report confidence intervals. Report clean containment separately from recovery and measure non-trapping detection coverage without a minimum threshold. Gate 2 requires an unmodified Linux boot on the target bitstream before the suite runs.
