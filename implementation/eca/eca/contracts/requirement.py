"""eca.req 1.0.0-draft.1 and eca.req.outcome draft.1: helpers for the
coordinator (requirement fields, the failure allowance, outcome documents,
the section 3.2 consistency predicate).

Normative parts are NOT re-implemented here: the document check and the
satisfaction predicate (SAT-ACC and the resource predicates) are the vendored
Formal reference `satisfies.py` (`eca.formalref.satisfies()`), called with the
committed value encoded as an eca.xf file stream by this implementation's own
codec (`eca.contracts.xf`). That keeps the coordinator's verdict identical to
the specification's on every input.

What this module adds, each a reading of the spec text recorded in
`notes/friction-coordinator.md` where the text leaves room:
- `limits()`: the resource dimensions the requirement limits. A `soft`
  deadline is not a limit (SPEC 2.4: lateness is reported, not prevented;
  2.11 lists `deadline` among the resource limits only when hard).
- `failure_allowance()`: the coordinator protocol's `A`, the part of
  `1 - rho` the coordinator may spend on probabilistic bounds:
  `A = down(down(1 - rho) - delta_fault.hi)` in BA64 (rounded down, which the
  protocol says is sound). `accuracy = "any"` has no reliability predicate
  (SAT-ACC step 0), so `A = +inf`.
- `consistency()`: SPEC 3.2 items 1-4 as a checkable predicate.
"""
from __future__ import annotations

import copy
import math
from fractions import Fraction

from eca import formalref
from eca.contracts import xf
from eca.core import ba64
from eca.core.value import Value

REQ_CONTRACT = "eca.req"
OUTCOME_CONTRACT = "eca.req.outcome"
VERSION = {"major": 1, "label": "draft.1"}

DERIVATIONS = ("claimed", "modelled", "measured", "certified")
DETERMINISM = ("none", "replayable", "run-to-run", "portable")
INTEGRITY = ("none", "lineage", "verified", "redundant")
# SPEC section 2 order (the reference's ORDER): `unmet` lists fields in it.
ORDER = ("accuracy", "reliability", "min_precision", "deadline", "energy", "determinism",
         "integrity", "confidentiality", "memory", "admission", "min_versions")
RESOURCE_FIELDS = ("deadline", "energy", "memory")
# requirement field -> the coordinator protocol's resource dimension
RESOURCE_OF = {"deadline": "time_ns", "energy": "energy_j", "memory": "memory_bytes"}
FIELD_OF = {v: k for k, v in RESOURCE_OF.items()}
# fields that "accuracy-related" covers for on_unmet (SPEC 2.11)
ACCURACY_RELATED = ("accuracy", "reliability", "min_precision", "determinism", "integrity")


class RequirementError(ValueError):
    """A requirement document the coordinator must refuse (SPEC 1):
    `code` is E_SCHEMA, E_UNKNOWN_CRITICAL or E_VERSION."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def _sat():
    return formalref.satisfies()


def check_document(doc: dict) -> str | None:
    """SPEC 1 document check (vendored reference): None or an error code."""
    return _sat().check_document(doc)


def require_valid(doc: dict) -> None:
    err = check_document(doc)
    if err is not None:
        raise RequirementError(err, f"{doc.get('contract') if isinstance(doc, dict) else type(doc).__name__} document")


# ------------------------------------------------------------------ fields --
def accuracy(req: dict):
    return req["accuracy"]


def accuracy_any(req: dict) -> bool:
    return req["accuracy"] == "any"


def sense(req: dict) -> str | None:
    """Required error sense, None for `accuracy = "any"`."""
    a = req["accuracy"]
    return None if a == "any" else a.get("sense", "forward")


def min_derivation(req: dict) -> str:
    return req.get("acceptable_uncertainty", {}).get("min_derivation", "claimed")


def resource_min_derivation(req: dict) -> str:
    return req.get("acceptable_uncertainty", {}).get("resource_min_derivation", "claimed")


def acceptable_kinds(req: dict) -> list[str]:
    return list(req.get("acceptable_uncertainty", {}).get("kinds", _sat().DEFAULT_KINDS))


def reliability(req: dict) -> float:
    """rho; default 1 when accuracy is an object (SPEC 2.2)."""
    return float(req.get("reliability", 1.0))


def on_unmet(req: dict) -> str:
    return req["on_unmet"]


def integrity_required(req: dict) -> dict | None:
    return req.get("integrity")


def determinism_required(req: dict) -> str:
    return req.get("determinism", "none")


def guarantee_required(req: dict) -> str:
    return req.get("admission", {}).get("guarantee", "reserved")


def limits(req: dict) -> dict[str, float]:
    """{resource dimension: limit}; +inf where the requirement sets no limit.
    A soft deadline is not a limit (module docstring)."""
    out = {"time_ns": math.inf, "energy_j": math.inf, "memory_bytes": math.inf}
    dl = req.get("deadline")
    if dl is not None and dl.get("kind", "hard") == "hard":
        out["time_ns"] = float(dl["ns"])
    if "energy" in req:
        out["energy_j"] = float(req["energy"]["joules"])
    if "memory" in req:
        out["memory_bytes"] = float(req["memory"]["peak_bytes"])
    return out


def sub_down(a: float, b: float) -> float:
    """A lower bound of a - b: exact when the binary64 difference is exact
    (ba64.sub_down always steps down, which would turn 1 - 1 into a negative
    allowance), else one step below round-to-nearest."""
    r = float(a) - float(b)
    if Fraction(r) == Fraction(float(a)) - Fraction(float(b)):
        return r
    return float(ba64.down(r))


def failure_allowance(req: dict, delta_fault: dict) -> float:
    """The coordinator protocol's A (module docstring), rounded down. May be
    negative (then no commit can be MET: SAT-ACC step 7 cannot pass either)."""
    if accuracy_any(req):
        return math.inf
    rho = reliability(req)
    return sub_down(sub_down(1.0, rho), float(delta_fault["hi"]))


def without_resources(req: dict) -> dict:
    """The requirement with its resource predicates removed: what a commit
    guard can evaluate from values alone (the resource limits are kept by the
    protocol's model-based invariant S <= B, never by measured time)."""
    return {k: copy.deepcopy(v) for k, v in req.items() if k not in RESOURCE_FIELDS}


# ------------------------------------------------------------- the result --
FILE_OFFERS = [{"contract": "eca.xf", "min": 1, "versions": [dict(xf.WRITE_VERSION)]}]


def result_stream(value: Value | None, *, digest: bool = True) -> bytes | None:
    """The committed value as an eca.xf file stream (HELLO role file + one
    VALUE), written by this implementation's codec: what `satisfies` reads.
    The file nonce is zero: a file stream needs no freshness."""
    if value is None:
        return None
    w = xf.StreamWriter("file")
    w.hello("file", bytes(16), FILE_OFFERS)
    w.value(value, digest=digest)
    return w.getvalue()


def result_diag(value: Value) -> dict:
    """`result` member of an outcome: the VALUE in eca.xf diagnostic form."""
    return xf.value_to_msg(value, digest=True)


def satisfies(req: dict, outcome: dict, stream: bytes | None) -> dict:
    """The vendored SAT predicate: {"met": bool, "unmet": [fields in SPEC 2 order]}."""
    return _sat().satisfies(req, outcome, stream)


# --------------------------------------------------------------- outcomes --
def outcome_document(status: str, unmet: list[str], result: Value | None, evidence: dict) -> dict:
    doc = {"contract": OUTCOME_CONTRACT, "version": dict(VERSION), "status": status,
           "unmet": [f for f in ORDER if f in set(unmet)], "evidence": evidence}
    if result is not None:
        doc["result"] = result_diag(result)
    return doc


def consistency(req: dict, outcome: dict, sat: dict | None) -> list[str]:
    """SPEC 3.2: the list of violated items (empty = consistent). `sat` is the
    satisfaction verdict for status met/unmet (computed with the result
    value, whether or not the document carries it); ignored for rejected."""
    problems = []
    status = outcome["status"]
    unmet = list(outcome.get("unmet", []))
    has_result = "result" in outcome
    if unmet != [f for f in ORDER if f in set(unmet)]:
        problems.append("unmet is not in SPEC 2 order")
    if status == "met":
        if unmet:
            problems.append("3.2.1: status met with a non-empty unmet")
        if sat is None or not sat["met"]:
            problems.append("3.2.1: status met but a predicate fails")
        if not has_result:
            problems.append("3.2.3: met without result")
    elif status == "unmet":
        if sat is None:
            problems.append("3.2.2: no satisfaction verdict for an unmet outcome")
        else:
            if sat["met"]:
                problems.append("3.2.1: every predicate holds but status is unmet")
            if unmet != sat["unmet"]:
                problems.append(f"3.2.2: unmet {unmet} is not exactly the failing fields {sat['unmet']}")
        want_result = on_unmet(req) == "best_effort_with_bounds"
        if has_result != want_result:
            problems.append(f"3.2.3: result {'present' if has_result else 'absent'} under on_unmet {on_unmet(req)}")
    elif status == "rejected":
        if has_result:
            problems.append("3.2.4: rejected with a result")
        if not unmet:
            problems.append("3.2.4: rejected without the fields admission found unsatisfiable")
    else:
        problems.append(f"unknown status {status!r}")
    return problems
