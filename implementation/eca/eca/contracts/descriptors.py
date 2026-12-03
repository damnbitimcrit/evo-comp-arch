"""Helpers shared by every descriptor writer and reader (eca.engine and
eca.verifier 1.0.0-draft.1). Normative parts (document check, BA64 cost
evaluation, the derivation cap, independence) delegate to the vendored Formal
reference so that this implementation cannot drift from it."""
from __future__ import annotations

import hashlib

import numpy as np

from eca import formalref

LINEAGE = "sq0-ref-impl"
XF_VERSION = {"major": 1, "label": "draft.2"}
ENGINE_VERSION = {"major": 1, "label": "draft.1"}
VERIFIER_VERSION = {"major": 1, "label": "draft.1"}
CONTRACTS_ENGINE = {"eca.xf": [XF_VERSION], "eca.engine": [ENGINE_VERSION]}


def component_id(name: str) -> str:
    """Deterministic 128-bit id for a ref-impl component."""
    return hashlib.sha256(("sq0-ref-impl/" + name).encode()).hexdigest()[:32]


def implementation_version(base: str = "0.1.0") -> str:
    return f"{base}+numpy{np.__version__}"


def check_document(doc: dict) -> str | None:
    return formalref.descriptor().check_document(doc)


def cost_bound(cost_model: dict, sizes: dict[str, int]) -> dict:
    """{resource: BA64 upper bound, 'usable_for_reserve': bool}."""
    return formalref.descriptor().cost_bound(cost_model, sizes)


def cap(family: str, provenance: str) -> str:
    """eca.engine Rule 5.1: the strongest derivation a bound from this error model may carry."""
    return formalref.descriptor().cap(family, provenance)


def independent(lineage_v: str, lineage_p: str, self_check: bool = False) -> bool:
    return formalref.descriptor().independent(lineage_v, lineage_p, self_check)


def op_sizes(op: str, input_dims: list[tuple[int, ...]]) -> dict[str, int]:
    """Size variables of the operation registry (eca.engine section 4) from
    the input shapes. Unknown (x-) operations use n = total input elements
    unless the engine documents otherwise."""
    if op in ("arith.add", "arith.mul", "convert"):
        d = input_dims[0]
        return {"n": int(np.prod(d, dtype=np.int64)) if d else 1}
    if op == "linalg.matvec":
        m, n = input_dims[0]
        return {"m": int(m), "n": int(n)}
    if op == "linalg.matmul":
        (m, k), (_, n) = input_dims[0], input_dims[1]
        return {"m": int(m), "k": int(k), "n": int(n)}
    if op == "linalg.solve":
        return {"n": int(input_dims[0][0])}
    total = 0
    for d in input_dims:
        total += int(np.prod(d, dtype=np.int64)) if d else 1
    return {"n": total}
