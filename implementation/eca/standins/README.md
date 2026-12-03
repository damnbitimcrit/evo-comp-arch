# STAND-IN verifiers

Verifiers in this directory are **STAND-INs**: written by the proposer
(the reference-implementation workstream, which also wrote every engine they check) for
operations without a verifier from a separate workstream. They share the
process, host, NumPy/OpenBLAS and `eca` code with those engines, so their
independence, derived per fault model by `eca/verifiers/independence.py`
(D-ref-impl-01), is "not independent" under the governance
default fault model. They are not on the built-in plug-in search path: a
caller asks for them (`loader.discover([<this directory>])`, the coordinator's
`use_standins=True`).

| Plug-in | Method | Ops | Notes |
|---|---|---|---|
| `standin-recompute/` | `exact-recompute` | arith.add, arith.mul, linalg.matvec, linalg.matmul, convert | exact integer recompute of the local error, composed with the inputs' bounds |

`linalg.solve` has no stand-in: the Experimental framework verifier
(`eca/vendor/expfw_59bee8c/`, registered by `eca/verifiers/external.py`)
covers it.
