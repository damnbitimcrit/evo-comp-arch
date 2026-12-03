"""Strategy `direct`: one operation, each candidate served by one engine call.

Plan (all from descriptors in the registry; no engine is named):
- **candidates**: every (engine, op) whose op entry accepts the inputs'
  representations and sizes, whose preconditions hold (checked, or asserted
  by the requester), and whose trust domain the requirement allows; engines
  the planning heuristic finds hopeless (output resolution coarser than the
  tolerance) are dropped. For each, the check it would need: none when the
  capped bound is predicted to meet the requirement (ieee-rn and sizes),
  else the best usable verifier (`policy.verifier_options`: highest
  diversity against the producer for the requester's fault model; no
  producer artifacts when the model includes producer-algorithm; cheapest).
  Ordered by predicted cost (step + planned check), limited dimensions first.
- **fallback**: the engine with an `upper` cost model, preferring
  deterministic error models, replayable engines and those not predicted to
  miss, then the cheapest F = compute + certification (C-CERT); the
  certification is the verifier check that establishes its result at the
  requirement's sense and minimum derivation, needed a priori when the
  engine's capped bound cannot (error model `unknown`, a derivation cap
  below the minimum, or a backward requirement). A deterministic candidate
  identical to the fallback's computation is not planned as a candidate: the
  fallback would repeat it. Seeded from the inputs (it does not read its
  seed), so an uncertified result rests on nothing (open question 3).
  No fallback engine at all: the degenerate fallback (commit `best` as is,
  cost 0).
- **admission analysis**: the fields no plan can satisfy (reported; under
  `on_unmet = reject` the request is rejected before spending).

Run: reject or admit; then for each candidate, engine step -> establish
(Rule 5.1 self-check when the capped bound meets, else the planned verifier
when step + check fit the spendable budget, else discard) -> commit if the
requirement holds, else re-plan (best verified is kept); probabilistic
candidates are retried with fresh seeds while the failure allowance permits
(C-SELECT exhaustion); then the fallback on the reserve.
"""
from __future__ import annotations

import math

from eca.contracts import requirement as RQ
from eca.contracts.descriptors import cap as derivation_cap
from eca.core.value import derivation_rank
from eca.verifiers import independence as IND

from ..policy import (DET_ORDER, Candidate, Plan, PlanningContext, Strategy, accepts, predict,
                      preconditions_hold, run_candidate, verifier_options)
from ..protocol import (INPUT, PROB_FAMILIES, REPLAY_LEVEL, CallPlan, FallbackPlan, Mechanism, StepPlan, Vec,
                        call_transfer_bytes, model_cost, transfer_vec)


class DirectStrategy(Strategy):
    name = "direct"

    def applies(self, ctx: PlanningContext) -> bool:
        return True

    # ------------------------------------------------------------- plan --
    def eligible(self, ctx: PlanningContext) -> tuple[list[Candidate], list[dict]]:
        out, skipped = [], []
        sizes = ctx.sizes()
        assume = tuple(getattr(ctx.request, "assume", ()) or ())
        for h in ctx.registry.engines_for(ctx.op):
            entry = next(e for e in h.descriptor["operations"] if e["op"] == ctx.op)
            ok, why = accepts(entry, ctx.inputs)
            if not ok:
                skipped.append({"engine": h.id, "name": h.descriptor["name"], "reason": why})
                continue
            ok, pcs = preconditions_hold(entry, ctx.inputs, assume)
            if not ok:
                skipped.append({"engine": h.id, "name": h.descriptor["name"],
                                "reason": f"preconditions not established: {pcs}"})
                continue
            if not ctx.domains_allowed(h):
                skipped.append({"engine": h.id, "name": h.descriptor["name"], "reason": "trust domain",
                                "confidentiality": True})
                continue
            em = entry.get("error_model", {})
            fam = em.get("family", "unknown")
            # what the mechanism will charge: the model plus the modelled
            # payload transfer (protocol.call_transfer_bytes; review C-F3)
            cost = model_cost(entry.get("cost_model"), sizes) + transfer_vec(
                call_transfer_bytes(entry, ctx.op, sizes))
            own, hopeless = predict(ctx, entry)
            opts = verifier_options(ctx, h)
            best_v = next((o for o in opts if o.usable), None)
            needs_check = own is not True and not RQ.accuracy_any(ctx.req)
            cand = Candidate(h, entry, cost, fam, derivation_cap(fam, em.get("provenance", "claimed")),
                             fam in PROB_FAMILIES, entry.get("replay", "none"), own, hopeless, best_v,
                             best_v.cost if (best_v is not None and needs_check) else Vec(),
                             f"{h.descriptor['name']}:{ctx.op}")
            out.append(cand)
        return out, skipped

    def plan(self, ctx: PlanningContext) -> Plan:
        req = ctx.req
        elig, skipped = self.eligible(ctx)
        fb_cand, fb_info, fallback = self._fallback(ctx, elig)
        cands = []
        for c in elig:
            if c.hopeless:
                continue
            if fb_cand is not None and c.engine.id == fb_cand.engine.id and not c.prob:
                continue        # the fallback would repeat this computation
            cands.append(c)
        cands.sort(key=lambda c: ctx.order_key(c.cost + c.check_cost))
        infeasible = self._infeasible(ctx, elig, skipped)
        vopts = verifier_options(ctx, cands[0].engine if cands else (fb_cand.engine if fb_cand else None))
        notes = [f"skipped {s['name']}: {s['reason']}" for s in skipped]
        return Plan(self.name, fallback, fb_info, cands, infeasible, [o.report() for o in vopts], notes)

    def _cert(self, ctx: PlanningContext, c: Candidate):
        """(needed a priori, the certifying verifier option or None)."""
        req = ctx.req
        if RQ.accuracy_any(req):
            return False, None
        needed = not (c.family in ("ieee-rn", "bounded", "empirical") and RQ.sense(req) == "forward"
                      and derivation_rank(c.cap) >= derivation_rank(RQ.min_derivation(req)))
        opt = next((o for o in verifier_options(ctx, c.engine) if o.usable), None)
        return needed, opt

    def _fallback(self, ctx: PlanningContext, elig: list[Candidate]):
        rows = []
        for c in elig:
            needed, opt = self._cert(ctx, c)
            F = c.cost + (opt.cost if (needed and opt is not None) else Vec())
            upper = all(math.isfinite(getattr(c.cost, r)) for r in ctx.limited())
            rows.append((c, needed, opt, F, upper))
        if not rows:
            return None, {"engine": None, "reason": "no engine implements the op for these inputs: "
                          "degenerate fallback (commit best verified as is, cost 0)"}, FallbackPlan(None, label="none")

        def key(r):
            c, needed, opt, F, upper = r
            certifiable = (not needed) or opt is not None
            return (not upper, c.hopeless, not certifiable, c.prob, c.own_meets is False,
                    -DET_ORDER.index(REPLAY_LEVEL.get(c.replay, "none")), ctx.order_key(F))
        rows.sort(key=key)
        c, needed, opt, F, upper = rows[0]
        n_in = len(ctx.inputs)
        params = dict(ctx.request.params)

        def compute(seed, _id=c.engine.id, _op=ctx.op):
            return StepPlan([CallPlan(_id, _op, tuple(INPUT(i) for i in range(n_in)), params, None)],
                            label=f"fallback {c.label}")
        fb = FallbackPlan(compute, opt.plan if opt is not None else None, needed, uses_seed=False,
                          label=f"fallback {c.label}")
        info = {"engine": c.engine.id, "name": c.engine.descriptor["name"], "family": c.family,
                "cert_needed": needed, "cert": None if opt is None else opt.report(), "F": F.as_dict(),
                "upper": upper}
        return c, info, fb

    def _infeasible(self, ctx: PlanningContext, elig: list[Candidate], skipped: list[dict]) -> list[str]:
        req = ctx.req
        bad = set()
        md = RQ.min_derivation(req)
        usable_v = [o for o in verifier_options(ctx, None) if o.usable]
        if not RQ.accuracy_any(req):
            if RQ.sense(req) == "backward" and ctx.op != "linalg.solve":
                bad.add("accuracy")
            if derivation_rank(md) > derivation_rank(ctx.delta_fault["derivation"]):
                bad.add("accuracy")             # SAT-ACC step 8: min(B.derivation, delta_fault.derivation)
            # the planning heuristic ("hopeless") is not proof: only certain
            # infeasibility rejects a request before spending
            paths = [c for c in elig if (
                (c.family in ("ieee-rn", "bounded", "empirical") and RQ.sense(req) == "forward"
                 and derivation_rank(c.cap) >= derivation_rank(md)) or usable_v)]
            if not paths:
                bad.add("accuracy")
            if ctx.A < 0:
                bad.add("reliability")
        det = RQ.determinism_required(req)
        if elig and DET_ORDER.index(det) > max(DET_ORDER.index(REPLAY_LEVEL.get(c.replay, "none")) for c in elig):
            bad.add("determinism")
        integ = RQ.integrity_required(req)
        if integ is not None:
            if integ.get("level") == "redundant":
                bad.add("integrity")
            if integ.get("level") == "verified" and not usable_v:
                bad.add("integrity")
            if integ.get("independent"):
                indep = False
                for c in elig:
                    for o in usable_v:
                        v = IND.derive(ctx.profile(c.engine), ctx.profile(o.handle), fault_model=ctx.governance,
                                       op=ctx.op, method=o.entry["method"],
                                       evidence=list(ctx.independence_evidence),
                                       require=max("measured", md, key=derivation_rank))
                        indep = indep or v.independent
                if not indep:
                    bad.add("integrity")
        if "confidentiality" in req and not elig and any(s.get("confidentiality") for s in skipped):
            bad.add("confidentiality")
        if not elig and not RQ.accuracy_any(req):
            bad.add("accuracy")
        if RQ.guarantee_required(req) != "reserved":
            bad.add("admission")
        known = {"eca.xf": 1, "eca.engine": 1, "eca.verifier": 1}
        for c_, mn in req.get("min_versions", {}).items():
            if c_ not in known or int(mn) > known[c_]:
                bad.add("min_versions")
        return [f for f in RQ.ORDER if f in bad]

    # -------------------------------------------------------------- run --
    def run(self, mech: Mechanism, plan: Plan, ctx: PlanningContext) -> None:
        if plan.infeasible and RQ.on_unmet(ctx.req) == "reject":
            mech.reject(plan.infeasible)
            return
        if not mech.F0.le(mech.B):
            mech.reject(plan.infeasible)
            return
        mech.admit()
        for cand in plan.candidates:
            attempts = ctx.max_attempts if cand.prob else 1
            for k in range(attempts):
                r = run_candidate(mech, ctx, cand, k)
                if r == "committed":
                    return
                if r in ("disabled", "failed") or not cand.prob:
                    break
        fb = mech.fallback_plan
        seed = mech.inputs_record() if (not fb.uses_seed and mech.F(mech.inputs_record()).le(mech.R)) else None
        mech.fallback(seed)
