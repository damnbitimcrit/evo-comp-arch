"""Executable parts of eca.engine and eca.verifier 1.0.0-draft.1.

    check_document(doc) -> None | error code     (both contracts)
    cost_bound(cost_model, sizes) -> {resource: BA64 upper bound}
    cap(family, provenance) -> derivation        (eca.engine Rule 5.1)
    independent(lineage_v, lineage_p, self_check) -> bool  (eca.verifier sec 3)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "spec", "uncertainty"))
import reference as BA  # noqa: E402

SUPPORTED = [{"major": 1, "label": "draft.1"}]
SCHEMAS = {
    "eca.engine": os.path.join(HERE, "..", "schema.json"),
    "eca.verifier": os.path.join(HERE, "..", "..", "verifier-interface", "schema.json"),
}
POLY = {"terms"}
TERM = {"coef", "pow"}
COST = {"time_ns", "energy_j", "memory_bytes", "kind", "provenance", "evidence"}
KNOWN = {
    "eca.engine": {
        "": {"contract", "version", "id", "name", "implementation", "substrate", "emulates", "trust_domain",
             "contracts", "operations", "advisory"},
        "version": {"major", "label"}, "implementation": {"lineage", "version", "source"},
        "operations[]": {"op", "inputs", "outputs", "preconditions", "error_model", "cost_model", "replay", "verification_hooks"},
        "operations[].inputs[]": {"name", "reprs", "max_dims"}, "operations[].outputs[]": {"name", "reprs", "max_dims"},
        "operations[].error_model": {"family", "params", "provenance", "evidence"},
        "operations[].cost_model": COST,
        "operations[].cost_model.time_ns": POLY, "operations[].cost_model.energy_j": POLY,
        "operations[].cost_model.memory_bytes": POLY,
        "operations[].cost_model.time_ns.terms[]": TERM, "operations[].cost_model.energy_j.terms[]": TERM,
        "operations[].cost_model.memory_bytes.terms[]": TERM,
    },
    "eca.verifier": {
        "": {"contract", "version", "id", "name", "implementation", "trust_domain", "checks", "advisory"},
        "version": {"major", "label"}, "implementation": {"lineage", "version", "source"},
        "checks[]": {"op", "certifies", "derivation", "method", "precision", "needs", "cost_model"},
        "checks[].certifies": {"sense", "kind", "norm", "gran"}, "checks[].precision": {"etype", "u"},
        "checks[].cost_model": COST, "checks[].cost_model.time_ns": POLY, "checks[].cost_model.energy_j": POLY,
        "checks[].cost_model.memory_bytes": POLY, "checks[].cost_model.time_ns.terms[]": TERM,
        "checks[].cost_model.energy_j.terms[]": TERM, "checks[].cost_model.memory_bytes.terms[]": TERM,
    },
}


def _walk(obj, parts):
    """Yield every object reached by a path like 'operations[].cost_model'."""
    if not parts:
        yield obj
        return
    p = parts[0]
    arr = p.endswith("[]")
    key = p[:-2] if arr else p
    nxt = obj.get(key) if isinstance(obj, dict) else None
    if nxt is None:
        return
    if arr:
        if isinstance(nxt, list):
            for x in nxt:
                yield from _walk(x, parts[1:])
    else:
        yield from _walk(nxt, parts[1:])


def check_document(doc):
    if not isinstance(doc, dict) or doc.get("contract") not in KNOWN:
        return "E_SCHEMA"
    v = doc.get("version")
    if not (isinstance(v, dict) and set(v) == {"major", "label"}):
        return "E_SCHEMA"
    if v not in SUPPORTED:
        return "E_VERSION"
    for path, keys in KNOWN[doc["contract"]].items():
        for o in _walk(doc, [q for q in path.split(".") if q]):
            if isinstance(o, dict) and set(o) - keys:
                return "E_UNKNOWN_CRITICAL"
    import jsonschema
    try:
        jsonschema.validate(doc, json.load(open(SCHEMAS[doc["contract"]])), cls=jsonschema.Draft202012Validator)
    except jsonschema.ValidationError:
        return "E_SCHEMA"
    return None


def poly_up(poly, sizes):
    total = 0.0
    for term in poly["terms"]:
        t = 1.0
        for var, pw in sorted(term["pow"].items()):
            for _ in range(pw):
                t = BA.mul_up(t, float(sizes[var]))
        total = BA.add_up(total, BA.mul_up(t, float(term["coef"])))
    return total


def cost_bound(cost_model, sizes):
    """eca.engine sec 6: BA64 evaluation, terms in listed order, variables in
    sorted name order within a term. Only an 'upper' model sizes a reserve."""
    out = {r: poly_up(cost_model[r], sizes) for r in ("time_ns", "energy_j", "memory_bytes") if r in cost_model}
    out["usable_for_reserve"] = cost_model["kind"] == "upper"
    return out


BEST = {"ieee-rn": "certified", "bounded": "certified", "gaussian-noise": "modelled", "empirical": "measured", "unknown": "claimed"}


def cap(family, provenance):
    return "claimed" if provenance == "claimed" else BEST[family]


def independent(lineage_v, lineage_p, self_check=False):
    return (not self_check) and lineage_v != lineage_p
