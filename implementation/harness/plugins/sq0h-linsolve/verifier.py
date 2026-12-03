"""ref-impl plug-in adapter for the sq0h linear-solve verifier.

Imports from ref-impl only its public verifier interface:
`eca.verifiers.api` (Verifier, CheckRequest, CheckResult) and the value types
in `eca.core.value` (Bound, Prov). Built against `ws/ref-impl` @ 8472fa9
(plug-in manifest "v0-prototype"). The checking itself is
`sq0h.verifiers.linsolve`, which imports nothing from ref-impl.

Input bounds (uncertainty section 6.3): the inputs' bounds are converted to the
infinity norm the verifier uses:
- matrix A, kind `abs`, granularity `tensor`: entrywise `max` eps gives
  ||dA||_inf <= n eps; `l2` (Frobenius) gives sqrt(n) eps; `l1` gives eps;
  granularity `element` uses the largest element bound with the `max` rule;
- vector b, kind `abs`, `tensor` or `element`: ||db||_inf <= the largest eps,
  for any of the three norms (Lemma 2.3);
- `exact` gives 0. Any other kind (rel, prob.*, dist.*, unknown, block
  granularity) is not converted in this draft: the verifier returns `unknown`
  rather than guess.
"""
from __future__ import annotations

import math
import os
import sys
from dataclasses import replace

import numpy as np

_HARNESS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _HARNESS not in sys.path:
    sys.path.insert(0, _HARNESS)

from eca.core.value import Bound, Prov  # noqa: E402  (ref-impl public types)
from eca.verifiers.api import CheckRequest, CheckResult, Verifier  # noqa: E402

from sq0h.verifiers import linsolve as L  # noqa: E402


def _input_bound_inf(v, is_matrix: bool):
    b = v.bound
    if b.kind == "exact":
        return 0.0
    if b.kind != "abs" or b.sense != "forward" or b.eps is None or b.gran not in ("tensor", "element"):
        return None
    eps = float(np.max(b.eps))
    if not math.isfinite(eps):
        return None
    if not is_matrix:
        return eps
    n = v.repr.dims[1]
    from sq0h import ba64
    if b.gran == "element" or b.norm == "max":
        return ba64.mul_up(float(n), eps)
    if b.norm == "l2":
        return ba64.mul_up(ba64.sqrt_up(float(n)), eps)
    return eps  # l1


def _claim(bound) -> dict | None:
    if bound.kind != "abs" or bound.eps is None:
        return None
    c = {"sense": bound.sense, "kind": "abs", "norm": bound.norm, "gran": bound.gran,
         "derivation": bound.derivation}
    if bound.sense == "backward":
        if len(bound.eps) != 2:
            return None
        c.update(eps_A=float(bound.eps[0]), eps_b=float(bound.eps[1]))
    else:
        c["eps"] = float(np.max(bound.eps))
    return c


class Sq0hLinsolveVerifier(Verifier):
    def check(self, req: CheckRequest) -> CheckResult:
        A_v, b_v = req.inputs[0], req.inputs[1]
        x_v = req.candidate
        # 0.2.1 (review verify-0.2.0 V3): only plain binary64 values. denote() of an
        # AFFINE or narrower etype returns already-rounded data, and a bound for it
        # would describe another problem.
        for v, nm in ((A_v, "A"), (b_v, "b"), (x_v, "x")):
            if getattr(v.repr, "etype", None) != "f64" or getattr(v.repr, "affine", None) is not None:
                est = L.Established(req.method, "forward", "unknown", "claimed",
                                    reason=f"{nm} is not plain binary64 (etype {v.repr.etype}, affine "
                                           f"{v.repr.affine is not None})")
                prov = Prov("verifier-output", producer=self.id, op=req.op,
                            inputs=tuple(w.digest() for w in req.inputs))
                established = replace(x_v, bound=Bound.unknown(), prov=prov)
                established._digest = None
                return CheckResult(established=established, verdict="fail", detail=est.as_dict())
        eA = _input_bound_inf(A_v, True)
        eb = _input_bound_inf(b_v, False)
        claim = _claim(x_v.bound) if x_v.bound.kind != "unknown" else None
        if eA is None or eb is None:
            est = L.Established(req.method, "forward", "unknown", "claimed",
                                reason="input bound kind not convertible to the inf-norm in this draft")
            L._verdict(est, claim if claim is not None else {"sense": "forward", "eps": 0.0})
        else:
            R = None
            if req.extra.get("approx_inverse"):
                R = req.extra["approx_inverse"][0].denote()
            est = L.check(A_v.denote(), b_v.denote(), x_v.denote(), req.method, eps_A=eA, eps_b=eb,
                          claim=claim, R=R)
        if est.kind == "unknown":
            bound = Bound.unknown()
        elif est.sense == "backward":
            bound = Bound("abs", sense="backward", derivation=est.derivation, norm="max", gran="tensor",
                          eps=[est.eps_A, est.eps_b])
        else:
            bound = Bound("abs", sense="forward", derivation=est.derivation, norm="max", gran="tensor",
                          eps=[est.eps])
        prov = Prov("verifier-output", producer=self.id, op=req.op,
                    inputs=tuple(v.digest() for v in req.inputs))
        established = replace(x_v, bound=bound, prov=prov)
        established._digest = None
        return CheckResult(established=established, verdict=est.verdict or "fail", detail=est.as_dict())
