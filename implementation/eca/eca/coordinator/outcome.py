"""Outcomes: the Judge the mechanism consults (does a record meet the
requirement, is it better than `best`, is its bound at the requirement's
sense and minimum derivation), the committed value's bound under R-SELECT,
the evidence, and the final eca.req.outcome draft.1 document.

Satisfaction is ALWAYS the vendored predicate (`eca.formalref.satisfies()`
through `eca.contracts.requirement.satisfies`), applied to the committed
value encoded as an eca.xf file stream by this implementation's codec:
- the commit guards (the mechanism's `commit_met`, the fallback's MET) use
  the value-based predicates only (`requirement.without_resources`): the
  resource limits are the protocol's model-based invariant S <= B, so
  decisions depend on values, never on measured time;
- the final document is judged with every predicate and the MEASURED
  evidence (elapsed time, energy proxy). If a resource predicate then fails
  (coordinator overhead is in no cost model), the status is `unmet` and the
  mechanism's MET is settled to UNMET with the reason (`Mechanism.settle`).

The committed bound carries `delta_commit` (C-SELECT rule 3): a
probabilistic bound's delta is replaced by delta_commit (>= its own, so the
statement only weakens); a deterministic bound with delta_commit > 0 (the
verifier lineages' delta_defect) becomes the probabilistic bound it implies
(uncertainty C6: exact -> prob.abs with zero magnitudes; abs/rel ->
prob.abs/prob.rel), scope joint. eca.req.outcome draft.1 has no field for
the split into selection and delta_defect parts (open question 2): the split
travels in the run report (`Outcome.stats['delta']`) and is friction.
"""
from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

from eca.contracts import requirement as RQ
from eca.contracts import xf
from eca.core.compose import element_abs
from eca.core.value import Bound, Value, derivation_rank


def rebind(value: Value, bound: Bound, *, prov=None) -> Value:
    """`value` with a new bound (and optionally provenance), eca.xf Rule 5.3:
    not-copy-safe children of the changed records are dropped."""
    changed = {"bound"} | ({"prov"} if prov is not None else set())
    v = xf.drop_not_copy_safe(value, changed=changed)
    v = replace(v, bound=bound, prov=prov if prov is not None else v.prov)
    v._digest = value._digest
    return v


def with_delta(value: Value, delta: float) -> Value:
    """The committed value's bound under delta_commit (module docstring)."""
    if not delta > 0.0:
        return value
    b = value.bound
    note = (f"delta = {delta!r}: R-SELECT accumulated delta and the verifier lineages' delta_defect "
            "(eca.spec.coordinator C-SELECT rule 3)",)
    if not delta < 1.0:
        return rebind(value, Bound.unknown())
    if b.kind in ("prob.abs", "prob.rel"):
        nb = Bound(**{**vars(b), "delta": float(delta), "scope": "joint", "evidence": (), "notes": b.notes + note})
    elif b.kind in ("abs", "rel"):
        nb = Bound(**{**vars(b), "kind": "prob." + b.kind, "delta": float(delta), "scope": "joint",
                      "evidence": (), "notes": b.notes + note})
    elif b.kind == "exact":
        nb = Bound("prob.abs", sense="forward", derivation=b.derivation, norm="max", gran="tensor",
                   mtype="f64", eps=np.zeros(1), delta=float(delta), scope="joint", notes=note)
    else:                     # unknown, dist.moments: nothing to weaken; SAT-ACC refuses them anyway
        return value
    return rebind(value, nb)


def magnitude(value: Value | None) -> float:
    """A scalar size of the bound for ranking (never evidence): max element
    magnitude for forward bounds, max of (eps_A, eps_b) for backward ones."""
    if value is None:
        return math.inf
    b = value.bound
    if b.kind in ("unknown", "dist.moments"):
        return math.inf
    if b.kind == "exact":
        return 0.0
    if b.sense == "backward":
        return float(np.max(b.eps)) if b.eps is not None and b.eps.size else math.inf
    e = element_abs(b, value)
    if e is None or e.size == 0:
        return math.inf if e is None else 0.0
    m = float(np.max(e))
    return math.inf if math.isnan(m) else m


class Judge:
    """Built by the Coordinator from the requirement; the mechanism consults
    it, the policy cannot replace it.

    `evidence_fn(record, final: bool) -> dict` supplies the evidence that is
    not about the value (determinism, integrity, domains, versions, ...)."""

    ACC_FIELDS = ("contract", "version", "accuracy", "reliability", "min_precision", "acceptable_uncertainty",
                  "on_unmet")

    def __init__(self, req: dict, *, evidence_fn):
        self.req = req
        self.req_value = RQ.without_resources(req)
        self.req_acc = {k: v for k, v in req.items() if k in self.ACC_FIELDS}
        self.evidence_fn = evidence_fn

    def committed_value(self, rec, delta: float) -> Value | None:
        return None if rec.value is None else with_delta(rec.value, delta)

    def sat(self, req: dict, rec, delta: float, *, final: bool, value: Value | None = None) -> dict:
        v = value if value is not None else self.committed_value(rec, delta)
        stream = RQ.result_stream(v)
        doc = RQ.outcome_document("met", [], v, self.evidence_fn(rec, final))
        return RQ.satisfies(req, doc, stream)

    def meets(self, rec, delta: float) -> tuple[bool, dict]:
        """Value-based predicates of the requirement, with delta_commit."""
        if rec.value is None:
            return False, {"met": False, "unmet": ["accuracy"]}
        s = self.sat(self.req_value, rec, delta, final=False)
        return bool(s["met"]), s

    def at_min(self, value: Value | None) -> bool:
        """I8: the bound is at the requirement's sense and minimum derivation."""
        if RQ.accuracy_any(self.req):
            return True
        if value is None or value.bound.kind == "unknown":
            return False
        return (value.bound.sense == RQ.sense(self.req)
                and derivation_rank(value.bound.derivation) >= derivation_rank(RQ.min_derivation(self.req)))

    def key(self, rec) -> tuple:
        if rec is None or rec.value is None:
            return (False, -math.inf, False, -1)
        acc_ok = bool(RQ.satisfies(self.req_acc, RQ.outcome_document(
            "met", [], rec.value, {"delta_fault": self.evidence_fn(rec, False)["delta_fault"]}),
            RQ.result_stream(rec.value))["met"])
        return (acc_ok, -magnitude(rec.value), not rec.value.bound.is_probabilistic,
                derivation_rank(rec.value.bound.derivation))

    def better(self, new, old) -> bool:
        """Strictly better for this requirement: meets the accuracy-related
        predicates where the other does not, else a smaller magnitude, else
        deterministic over probabilistic (open question 5), else a higher
        derivation (uncertainty Rule 6.3's preference). The inputs (no
        result) and `unknown` bounds are never better than anything."""
        kn, ko = self.key(new), self.key(old)
        if kn[1] == -math.inf:
            return False
        return kn > ko


def json_number(x: float) -> float | None:
    return float(x) if math.isfinite(x) else None
