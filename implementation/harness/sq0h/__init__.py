"""sq0h: the Square 0 experimental-framework harness (workstream `exp-framework`).

Holds the measurement-log tools, the benchmark runner, the verifiers, the
workload generators and the Gate 1 harness. Everything here is a vehicle
(Python on a container host); nothing here is a contract.

Independence rule (workstream prompt): verifiers import only the Reference
implementation's public interface, never its internals. The verifier cores in
`sq0h.verifiers` import nothing from `implementation/eca/`; only the plug-in
adapters in `implementation/harness/plugins/` touch ref-impl's public
`eca.verifiers.api` and `eca.core.value` types.
"""

__version__ = "0.2.1"

#: The `implementation.lineage` string of every verifier in this package
#: (eca.verifier draft.1 section 3), as in that contract's own example and
#: vector I01. It differs from ref-impl's "sq0-ref-impl".
#: A lineage string is a claim, not an authenticated identity: nothing stops a
#: component from copying it. It is evidence of independence only together
#: with the code and its history.
LINEAGE = "sq0-harness-verifiers"

TAG = "exp-framework"
