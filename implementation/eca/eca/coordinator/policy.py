"""The coordinator's POLICY (eca.spec.coordinator section 0: "Leaves free").

A policy chooses among the transitions the mechanism enables: which engines
to plan, in which order, when to verify, when to release reserve, when to
stop. It never names an engine: everything it knows comes from the
descriptors in the registry, and every number it acts on (costs, predicted
accuracy, independence) is derived from them or from the inputs. It cannot
change protocol state except by asking the mechanism for a transition; a
transition whose guard fails raises `ProtocolViolation` and changes nothing.

`DefaultPolicy` selects the first strategy in `strategies.STRATEGIES` that
applies to the request (today: `direct`, one operation served by one engine
per candidate) and runs it.

`PlanningContext` gives strategies read-only access to what planning needs:
the registry (stand-in verifiers filtered out unless `use_standins`), the
requirement's limits and allowance, delta_defect per lineage, the requester's
and governance's fault models, cached dependency profiles
(`eca.verifiers.independence.derive_profile`), and descriptor helpers.

Planning heuristics (predicted accuracy, "hopeless" engines) decide only what
to TRY; they are never evidence, and every committed bound comes from an
engine's capped bound or a verifier (prototype: the heuristics are simple
binary64 formulas, labelled [reasoned] where used).
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field

import numpy as np

from eca.contracts import requirement as RQ
from eca.contracts.descriptors import cap as derivation_cap, op_sizes
from eca.core.etypes import ETYPES
from eca.core.value import Value, derivation_rank
from eca.engines.loader import PluginHandle, Registry
from eca.verifiers import independence as IND

from .protocol import (PROB_FAMILIES, REPLAY_LEVEL, RESOURCES, CheckPlan, FallbackPlan, Mechanism, ProtocolViolation,
                       StepPlan, Vec, check_transfer_bytes, model_cost, transfer_vec)

STANDINS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "standins")
DET_ORDER = ("none", "replayable", "run-to-run", "portable")
# Needs a direct (single-op) plan can supply to a verifier.
SUPPLIABLE_NEEDS = {"inputs"}


def is_standin(h: PluginHandle) -> bool:
    """A STAND-IN verifier: loaded from the stand-ins directory (DESIGN.md 8)."""
    return os.path.abspath(h.manifest_path).startswith(os.path.abspath(STANDINS_DIR) + os.sep)


@dataclass
class PlanningContext:
    request: object                     # eca.coordinator.request.Request
    registry: Registry
    limits: Vec
    A: float
    defect: dict
    delta_fault: dict
    fault_model: IND.FaultModel         # the requester's (or governance's when the requester set none)
    # The model the bare integrity.independent flag is derived against: the
    # governance default widened by the configured governance model, never
    # narrower (request.bare_flag_model; review C-F6).
    governance: IND.FaultModel
    use_standins: bool = False
    max_attempts: int = 16
    profiles: dict = field(default_factory=dict)
    independence_evidence: tuple = ()
    notes: list = field(default_factory=list)

    @property
    def req(self) -> dict:
        return self.request.requirement

    @property
    def op(self) -> str:
        return self.request.op

    @property
    def inputs(self) -> list[Value]:
        return self.request.inputs

    def profile(self, h: PluginHandle) -> IND.DependencyProfile:
        p = self.profiles.get(h.id)
        if p is None:
            p = self.profiles[h.id] = IND.derive_profile(h)
        return p

    def sizes(self) -> dict[str, int]:
        return op_sizes(self.op, [v.repr.dims for v in self.inputs])

    def domains_allowed(self, h: PluginHandle) -> bool:
        conf = self.req.get("confidentiality")
        return conf is None or h.descriptor["trust_domain"] in conf["domains"]

    def verifiers(self) -> list[PluginHandle]:
        return [h for h in self.registry.verifiers_for(self.op) if self.use_standins or not is_standin(h)]

    def limited(self) -> list[str]:
        return [r for r in RESOURCES if math.isfinite(getattr(self.limits, r))]

    def order_key(self, c: Vec) -> tuple:
        """Cheapest first: limited dimensions first, in RESOURCES order."""
        lim = self.limited()
        return tuple(getattr(c, r) for r in lim) + tuple(getattr(c, r) for r in RESOURCES if r not in lim)


# ---------------------------------------------------------------- plans --
@dataclass
class VerifierOption:
    handle: PluginHandle
    entry: dict
    plan: CheckPlan
    cost: Vec
    usable: bool
    reason: str
    diversity: tuple[int, int] = (0, 0)
    producer_artifacts: bool = False

    def report(self) -> dict:
        return {"verifier": self.handle.id, "name": self.handle.descriptor["name"],
                "lineage": self.handle.lineage, "method": self.entry["method"],
                "needs": list(self.entry.get("needs", [])), "certifies": self.entry.get("certifies"),
                "derivation": self.entry.get("derivation"), "cost": self.cost.as_dict(), "usable": self.usable,
                "reason": self.reason, "diversity": list(self.diversity),
                "producer_artifacts": self.producer_artifacts,
                "trade_off": ("consumes producer artifacts: cheaper verification, weaker independence against "
                              "producer-algorithm faults (D-exp-framework-04 amendment 1)")
                if self.producer_artifacts else ""}


@dataclass
class Candidate:
    engine: PluginHandle
    entry: dict
    cost: Vec
    family: str
    cap: str
    prob: bool
    replay: str
    own_meets: bool | None            # predicted: the capped bound meets the requirement (None: unknown)
    hopeless: bool
    verifier: VerifierOption | None   # the check planned when the capped bound will not do
    check_cost: Vec
    label: str

    def step(self, ctx: "PlanningContext", attempt: int = 0) -> StepPlan:
        from .protocol import CallPlan, INPUT
        return StepPlan([CallPlan(self.engine.id, ctx.op, tuple(INPUT(i) for i in range(len(ctx.inputs))),
                                  dict(ctx.request.params), None)],
                        check_lineage=None if self.verifier is None else self.verifier.handle.lineage,
                        label=f"{self.label} attempt {attempt}")


@dataclass
class Plan:
    strategy: str
    fallback: FallbackPlan
    fallback_info: dict
    candidates: list[Candidate]
    infeasible: list[str]
    verifier_options: list[dict]
    notes: list[str] = field(default_factory=list)


class Strategy:
    name = "abstract"

    def applies(self, ctx: PlanningContext) -> bool:  # pragma: no cover
        raise NotImplementedError

    def plan(self, ctx: PlanningContext) -> Plan:  # pragma: no cover
        raise NotImplementedError

    def run(self, mech: Mechanism, plan: Plan, ctx: PlanningContext) -> None:  # pragma: no cover
        raise NotImplementedError


class Policy:
    def plan(self, ctx: PlanningContext) -> Plan:  # pragma: no cover
        raise NotImplementedError

    def run(self, mech: Mechanism, plan: Plan, ctx: PlanningContext) -> None:  # pragma: no cover
        raise NotImplementedError


class DefaultPolicy(Policy):
    def __init__(self, strategies=None):
        from .strategies import STRATEGIES
        self.strategies = list(strategies or STRATEGIES)
        self._chosen: dict[int, Strategy] = {}

    def plan(self, ctx: PlanningContext) -> Plan:
        for S in self.strategies:
            s = S() if isinstance(S, type) else S
            if s.applies(ctx):
                p = s.plan(ctx)
                self._chosen[id(p)] = s
                return p
        raise LookupError(f"no strategy applies to op {ctx.op!r}")

    def run(self, mech: Mechanism, plan: Plan, ctx: PlanningContext) -> None:
        self._chosen.pop(id(plan)).run(mech, plan, ctx)


# ------------------------------------------------------------- helpers --
def accepts(entry: dict, inputs: list[Value]) -> tuple[bool, str]:
    """The op entry accepts these inputs' representations and sizes."""
    ports = entry.get("inputs", [])
    if len(ports) != len(inputs):
        return False, f"{len(ports)} input ports, {len(inputs)} inputs"
    for p, v in zip(ports, inputs):
        if v.repr.etype not in p["reprs"]:
            return False, f"input {p['name']}: {v.repr.etype} not in {p['reprs']}"
        if v.repr.affine is not None and ETYPES[v.repr.etype].is_float:
            return False, f"input {p['name']}: AFFINE on a float"
        md = p.get("max_dims")
        if md is not None and (len(md) != len(v.repr.dims) or any(d > m for d, m in zip(v.repr.dims, md))):
            return False, f"input {p['name']}: dims {v.repr.dims} beyond max_dims {md}"
    return True, ""


def preconditions_hold(entry: dict, inputs: list[Value], assume: tuple[str, ...]) -> tuple[bool, list[str]]:
    """eca.engine 3: a coordinator MUST NOT route an input that violates a
    precondition. `square` is checked; a precondition the coordinator cannot
    check cheaply (`nonsingular`, `spd`) is routed only when the requester
    asserts it (`Request.assume`: eca.req has no field for it, friction)."""
    unmet = []
    for pc in entry.get("preconditions", []) or []:
        if pc == "square":
            d = inputs[0].repr.dims
            if not (len(d) == 2 and d[0] == d[1]):
                unmet.append("square")
        elif pc == "spd":
            A = inputs[0].denote()
            if not (A.ndim == 2 and A.shape[0] == A.shape[1] and np.array_equal(A, A.T)) or "spd" not in assume:
                unmet.append("spd")
        elif pc not in assume:
            unmet.append(pc)
    return not unmet, unmet


def unit_roundoff(entry: dict) -> float | None:
    """The coarsest unit roundoff the descriptor states for the output:
    the error model's `u` (ieee-rn) or the output etype's (planning only)."""
    us = []
    u = entry.get("error_model", {}).get("params", {}).get("u")
    if u is not None:
        us.append(float(u))
    for o in entry.get("outputs", []):
        for r in o.get("reprs", [])[:1]:
            e = ETYPES.get(r)
            if e is not None and e.u is not None:
                us.append(e.u)
    return max(us) if us else None


def predict(ctx: PlanningContext, entry: dict) -> tuple[bool | None, bool]:
    """(own_meets, hopeless) for an engine's op entry: a PLANNING HEURISTIC
    [reasoned], never evidence.
    - own_meets: will the capped bound from the error model meet the
      accuracy (ieee-rn on add/mul/convert/matvec/matmul with exact inputs:
      gamma_n |A||x| + n eta, or u|y| + eta), None when not predictable;
    - hopeless: the output's resolution alone exceeds the tolerance
      (rel: u_out > eps; abs: u_out max|y| > eps; backward solve:
      u_out ||A||_inf / 2 > eps), so no verifier can certify it either."""
    req = ctx.req
    if RQ.accuracy_any(req):
        return True, False
    acc = req["accuracy"]
    eps, mode = float(acc["eps"]), acc["mode"]
    em = entry.get("error_model", {})
    fam = em.get("family")
    op = ctx.op
    u_out = unit_roundoff(entry)
    xs = [v.denote() for v in ctx.inputs]
    y = None
    try:
        with np.errstate(all="ignore"):
            if op == "linalg.matvec":
                y, mag, n = xs[0] @ xs[1], np.abs(xs[0]) @ np.abs(xs[1]), xs[0].shape[1]
            elif op == "linalg.matmul":
                y, mag, n = xs[0] @ xs[1], np.abs(xs[0]) @ np.abs(xs[1]), xs[0].shape[1]
            elif op == "arith.add":
                y, mag, n = xs[0] + xs[1], np.abs(xs[0]) + np.abs(xs[1]), 1
            elif op == "arith.mul":
                y, mag, n = xs[0] * xs[1], np.abs(xs[0] * xs[1]), 1
            elif op == "convert":
                y, mag, n = xs[0], np.abs(xs[0]), 1
    except Exception:
        y = None
    hopeless = False
    if u_out is not None:
        if RQ.sense(req) == "backward" and op == "linalg.solve":
            A = np.abs(xs[0])
            hopeless = 0.5 * u_out * float(np.max(A.sum(axis=1))) > eps if A.size else False
        elif mode == "rel":
            hopeless = u_out > eps
        elif y is not None and y.size:
            hopeless = u_out * float(np.max(np.abs(y))) > eps
    if RQ.sense(req) != "forward" or y is None or fam not in ("ieee-rn", "bounded"):
        return None, hopeless
    if any(v.bound.kind != "exact" for v in ctx.inputs):
        return None, hopeless
    p = em.get("params", {})
    if fam == "ieee-rn":
        u, eta = float(p.get("u", 1.0)), float(p.get("eta", 0.0))
        g = n * u / (1 - n * u) if n * u < 1 else math.inf
        err = g * mag + n * eta + u * np.abs(y)
    else:
        err = float(p.get("abs", 0.0)) + float(p.get("rel", 0.0)) * np.abs(y)
    err = np.asarray(err, dtype=np.float64).reshape(-1)
    yy = np.abs(np.asarray(y, dtype=np.float64)).reshape(-1)
    norm = acc.get("norm", "max")
    agg = {"max": np.max, "l1": np.sum, "l2": lambda a: float(np.sqrt(np.sum(a * a)))}[norm]
    if acc.get("gran", "tensor") == "element":
        val = float(np.max(err / np.where(yy > 0, yy, np.nan))) if mode == "rel" else float(np.max(err))
    else:
        e_n = float(agg(err)) if err.size else 0.0
        val = e_n / float(agg(yy)) if mode == "rel" and yy.size and float(agg(yy)) > 0 else e_n
    if math.isnan(val):
        return None, hopeless
    cap_ok = derivation_rank(derivation_cap(fam, em.get("provenance", "claimed"))) >= \
        derivation_rank(RQ.min_derivation(req))
    return bool(2.0 * val <= eps and cap_ok), hopeless


def verifier_options(ctx: PlanningContext, producer: PluginHandle | None) -> list[VerifierOption]:
    """Every verifier check entry for the op, with whether a direct plan can
    use it and why not, its cost, and its diversity against `producer` for
    the requester's fault model. Sorted best first: usable; highest
    diversity; when the fault model includes producer-algorithm, methods that
    consume no producer artifacts first; cheapest."""
    req = ctx.req
    out = []
    want_sense = RQ.sense(req)
    md = RQ.min_derivation(req)
    sizes = ctx.sizes()
    for h in ctx.verifiers():
        for c in h.descriptor["checks"]:
            if c["op"] != ctx.op:
                continue
            needs = set(c.get("needs", []))
            arts = bool(needs & IND.PRODUCER_ARTIFACT_NEEDS)
            # the mechanism's charge for this check: its model plus the modelled
            # payload transfer, the candidate counted at the widest etype
            # (protocol.check_transfer_bytes; review C-F3)
            cost = model_cost(c.get("cost_model"), sizes) + transfer_vec(
                check_transfer_bytes(ctx.op, sizes, list(ctx.inputs), None))
            plan = CheckPlan(h.id, c["method"], label=f"{h.descriptor['name']}/{c['method']}")
            reason = ""
            if want_sense is not None and c["certifies"]["sense"] != want_sense:
                reason = f"certifies sense {c['certifies']['sense']}, the requirement needs {want_sense}"
            elif derivation_rank(c["derivation"]) < derivation_rank(md):
                reason = f"derivation {c['derivation']} below min_derivation {md}"
            elif h.lineage not in ctx.defect:
                reason = f"lineage {h.lineage!r} has no delta_defect configured (D-formal-31/F-D9: unusable)"
            elif not needs <= SUPPLIABLE_NEEDS:
                reason = f"needs {sorted(needs - SUPPLIABLE_NEEDS)}, which a direct plan does not supply"
            elif not ctx.domains_allowed(h):
                reason = f"trust domain {h.descriptor['trust_domain']} not allowed by confidentiality"
            elif any(not math.isfinite(getattr(cost, r)) for r in ctx.limited()):
                reason = (f"cost (model + modelled payload transfer) does not bound "
                          f"{[r for r in ctx.limited() if not math.isfinite(getattr(cost, r))]}")
            div = (0, 0)
            if producer is not None:
                try:
                    div = IND.diversity(ctx.profile(producer), ctx.profile(h), ctx.fault_model, op=ctx.op,
                                        method=c["method"])
                except Exception as e:      # an underivable profile counts as no diversity
                    ctx.notes.append(f"diversity of {h.descriptor['name']}: {type(e).__name__}: {e}")
            out.append(VerifierOption(h, c, plan, cost, not reason, reason or "usable", div, arts))
    alg = "producer-algorithm" in ctx.fault_model.effective()
    out.sort(key=lambda o: (not o.usable, -o.diversity[0], (o.producer_artifacts if alg else False),
                            ctx.order_key(o.cost)))
    return out


def run_candidate(mech: Mechanism, ctx: PlanningContext, cand: Candidate, attempt: int) -> str:
    """One engine step of `cand`, then establish its bound: through the
    Rule 5.1 self-establishing check when the capped bound already meets
    the requirement, else through the planned verifier when it fits, else
    discard. Returns 'committed', 'kept', 'rejected', 'discarded',
    'failed' or 'disabled'."""
    from .protocol import SELF
    step = cand.step(ctx, attempt)
    ok, why = mech.engine_step_enabled(step)
    if not ok:
        ctx.notes.append(f"{cand.label}: engine step not enabled: {why}")
        return "disabled"
    if cand.verifier is not None and cand.own_meets is not True:
        # foresight: do not spend on a step whose check could not be paid afterwards
        if not mech.fits(mech.step_cost(step) + cand.check_cost):
            ctx.notes.append(f"{cand.label}: step + check does not fit the spendable budget")
            return "disabled"
    rec = mech.engine_step(step)
    if rec is None:
        if mech.cand is not None:
            mech.discard()
        return "failed"
    d, _, _ = mech.commit_delta(rec)
    self_ok = mech.judge.at_min(rec.value) and mech.judge.meets(rec, d)[0]
    if self_ok and mech.check_enabled(SELF)[0]:
        out = mech.check(SELF)
    elif cand.verifier is not None and mech.check_enabled(cand.verifier.plan)[0]:
        out = mech.check(cand.verifier.plan)
    else:
        mech.discard()
        return "discarded"
    fb = mech.F(mech.best)
    if mech.phase == "RUN" and fb.lt_some(mech.R):
        mech.release()
    ok, why, _ = mech.can_commit()
    if ok:
        mech.commit_met()
        return "committed"
    return "kept" if out.kept else "rejected"


__all__ = ["DefaultPolicy", "Policy", "PlanningContext", "Plan", "Candidate", "Strategy", "VerifierOption",
           "accepts", "preconditions_hold", "predict", "verifier_options", "run_candidate", "is_standin",
           "STANDINS_DIR", "ProtocolViolation"]
