"""Refinement of a linear solve across engines: the first hybrid as a
coordinator plan (eca.spec.coordinator draft.4, composite engine steps).

For a `linalg.solve` request the strategy builds, from descriptors only:
  - a LADDER of correction engines: every registered engine that implements
    `linalg.solve` for these inputs, except the fallback. Ordered by
    evidence when a cost model with matching conditions is given (owner
    decision D-ref-impl-02: discover when an engine is worth using; entries
    never extrapolate), otherwise by descriptor cost (cheapest per call first).
    The evidence is named in the cost model's mix vocabulary: `mix_ids`
    (EXPERIMENT CONFIGURATION, e.g. experiments/hybrid/evidence.MIX_IDS) maps
    (engine descriptor name, ROLE_IR) to a mix id; an engine without one has
    no evidence. The request's features are stated completely (review H-F1,
    H-F2): every engine parameter of the rung's datasheet (namespaced by the
    engine's name), whether the engine is emulated (its descriptor's
    substrate), the vehicle, the workload family the program states, and the
    condition-number hint together with its norm;
  - a RESIDUAL engine: one implementing `arith.mul`, `linalg.matvec` and
    `arith.add` whose error models certify a unit roundoff no larger than the
    one the REQUIREMENT needs (limits proposal RI-L03; review H-F10): the
    residual's own rounding, about (n + 1) u_r (|A||x| + |b|), must stay a
    factor RESIDUAL_MARGIN below the backward-error target, so
    u_r <= eta_target / (RESIDUAL_MARGIN (n + 1)). Families that certify a
    deterministic bound are accepted (`ieee-rn` with u <= u_r; `bounded`
    with abs = 0 and rel <= u_r). The engine's ops must accept the
    representations the plan passes them (the request's inputs and the
    literal), a planning check, not a fixed format. Among the engines that
    qualify the cheapest by descriptor cost is chosen. For the first hybrid's
    requirement (eta_target = 16 n 2^-53) u_r = 2n/(n+1) 2^-53 >= 2^-53, so a
    binary64 engine qualifies and nothing coarser does, as before; a looser
    requirement admits a cheaper residual engine. A requirement that gives no
    backward target (another sense) cannot be translated: then the most
    precise qualifying engine is chosen;
  - the FALLBACK and the VERIFIER options exactly as the direct strategy
    chooses them (descriptor-driven; never a fixed engine, D-ref-impl-02
    amendment 1).

Run (every iterate is a candidate; each step is checked by the verifier,
which is the in-flight convergence check):
  1. no verified iterate yet: one call, `solve(A, b)` on the rung's engine;
  2. otherwise one COMPOSITE step of five boundary calls:
       nx = mul(best, -1)       (exact)
       q  = matvec(A, nx)       (= -A x, binary64)
       r  = add(b, q)           (= b - A x, binary64)
       d  = solve(A, r)         (the rung's engine: the correction)
       x' = add(best, d)        (binary64)
     with x' the candidate;
  3. the verifier establishes x''s backward bound; eta = eps_A / ||A||_inf
     is the monitored quantity. Commit as soon as the requirement holds;
  4. leave the rung when eta grows or the contraction eta_k / eta_{k-1}
     exceeds `switch_rho` for `patience` steps; the next rung continues
     from the best verified iterate (intermediate results are kept);
  5. when the ladder or the spendable budget is exhausted: the fallback on
     the reserve, seeded from best.

Optional per-engine call parameters are not declarable in eca.engine
draft.1 (friction F-LB9). The strategy passes one only when the engine's
descriptor lists it under advisory.params (safe to ignore: without it a
rung just converges worse and is left sooner):
  - `out: "f64"` (low-precision solve returning its scaled solution in
    binary64, so a small correction does not underflow in the carrier);
  - `out_range` (analog output ADC range): on clipping the step is
    discarded and repeated with an 8x wider range, at most 8 times, each
    attempt a real call (it costs conversions and energy).
"""
from __future__ import annotations

import math

import numpy as np

from eca.contracts import requirement as RQ
from eca.core.value import f64_value

from ..policy import Candidate, Plan, PlanningContext, run_candidate, verifier_options
from ..protocol import BEST, INPUT, LIT, OUT, CallPlan, CheckPlan, Mechanism, StepPlan
from .direct import DirectStrategy

# "Well below" in RI-L03: the residual's own rounding may use at most this
# fraction of the backward-error target (policy, stated; not tuned).
RESIDUAL_MARGIN = 8.0
RESIDUAL_OPS = ("arith.mul", "linalg.matvec", "arith.add")
ROLE_IR = "ir"     # the rung's role: x0 and every correction of classical refinement


def _certified_u(entry: dict) -> float | None:
    """The relative error per element an op's error model certifies, as a
    unit roundoff; None when the family states no deterministic bound."""
    em = entry.get("error_model", {})
    fam, pr = em.get("family"), em.get("params", {})
    if fam == "ieee-rn":
        u = pr.get("u")
        return float(u) if isinstance(u, (int, float)) and not isinstance(u, bool) else None
    if fam == "bounded":
        # |lambda_i| <= abs + rel |y_i|; |y_i| <= (|A||x|)_i to first order,
        # so rel bounds what ieee-rn's u does. An absolute part cannot be
        # compared with a relative target before the iterate exists.
        a, r = pr.get("abs"), pr.get("rel")
        if a == 0 and isinstance(r, (int, float)) and not isinstance(r, bool):
            return float(r)
    return None


def required_residual_u(req: dict, n: int, normA: float, normb: float) -> float | None:
    """RI-L03: the largest residual unit roundoff u_r with
    (n + 1) u_r <= eta_target / RESIDUAL_MARGIN, where eta_target is the
    normwise backward error the requirement asks for. For eca.req's backward
    sense (abs, tensor; SAT-ACC needs eps_A, eps_b <= eps with eps_A =
    eta ||A||, eps_b = eta ||b|| for the Rigal-Gaches bound in the max norm):
    eta_target = eps / max(||A||_inf, ||b||_inf). None when the requirement
    states no backward target in the max norm."""
    acc = req.get("accuracy")
    if not isinstance(acc, dict) or acc.get("sense", "forward") != "backward" or acc.get("mode") != "abs" \
            or acc.get("norm") != "max":
        return None
    eps = acc.get("eps")
    scale = max(normA, normb)
    if isinstance(eps, bool) or not isinstance(eps, (int, float)) or not math.isfinite(eps) or eps <= 0 \
            or not (math.isfinite(scale) and scale > 0):
        return None
    return (eps / scale) / (RESIDUAL_MARGIN * (n + 1))


def _advisory_params(h, op: str) -> dict:
    return dict(h.descriptor.get("advisory", {}).get("params", {}).get(op, {}))


class RefineStrategy(DirectStrategy):
    name = "refine"

    def __init__(self, *, costmodel=None, kappa_hint: float | None = None, kappa_norm: str | None = None,
                 workload_family: str | None = None, mix_ids: dict | None = None, switch_rho: float = 0.5,
                 patience: int = 2, max_stage_iters: int = 50, method: str = "residual-rigal-gaches",
                 max_range_retries: int = 8):
        """`kappa_hint` with its `kappa_norm` ("1", "2", "inf") and the
        `workload_family` are what the program knows about its problem
        (eca.req draft.1 has no field for them: friction F-C24); `mix_ids`
        maps (engine descriptor name, ROLE_IR) to the cost model's mix id
        (experiment configuration)."""
        self.costmodel = costmodel
        self.kappa_hint = kappa_hint
        self.kappa_norm = kappa_norm
        self.workload_family = workload_family
        self.mix_ids = dict(mix_ids or {})
        self.ladder_source: str | None = None
        self.switch_rho = switch_rho
        self.patience = patience
        self.max_stage_iters = max_stage_iters
        self.method = method
        self.max_range_retries = max_range_retries
        self.trace: list[dict] = []

    def applies(self, ctx: PlanningContext) -> bool:
        return ctx.op == "linalg.solve" and len(ctx.inputs) == 2

    # ------------------------------------------------------------- plan --
    def _residual_engine(self, ctx: PlanningContext, literal=None):
        """The residual engine, by descriptor and requirement (module
        docstring; RI-L03, review H-F10)."""
        A = ctx.inputs[0].denote()
        b = ctx.inputs[1].denote()
        n = int(A.shape[0])
        normA = float(np.max(np.sum(np.abs(A), axis=1))) if A.size else 0.0
        normb = float(np.max(np.abs(b))) if b.size else 0.0
        u_req = required_residual_u(ctx.req, n, normA, normb)
        lit = literal if literal is not None else f64_value(np.full(n, -1.0))
        etypes = {ctx.inputs[0].repr.etype, ctx.inputs[1].repr.etype, lit.repr.etype}
        from ..protocol import model_cost
        found = []
        for h in ctx.registry.engines.values():
            ents = {e["op"]: e for e in h.descriptor["operations"]}
            if not all(op in ents for op in RESIDUAL_OPS):
                continue
            us = [_certified_u(ents[op]) for op in RESIDUAL_OPS]
            if any(u is None for u in us):
                continue
            if u_req is not None and max(us) > u_req:
                continue
            if not all(et in p["reprs"] for op in RESIDUAL_OPS for p in ents[op]["inputs"] for et in etypes):
                continue
            cost = (model_cost(ents["arith.mul"].get("cost_model"), {"n": n})
                    + model_cost(ents["linalg.matvec"].get("cost_model"), {"m": n, "n": n})
                    + model_cost(ents["arith.add"].get("cost_model"), {"n": n})
                    + model_cost(ents["arith.add"].get("cost_model"), {"n": n}))
            found.append((max(us), cost, h))
        if not found:
            ctx.notes.append(f"refine: no residual engine certifies u_r <= {u_req!r} (RI-L03)")
            return None
        if u_req is None:
            # no backward target to derive u_r from: the most precise engine
            found.sort(key=lambda t: (t[0], ctx.order_key(t[1]), t[2].descriptor["name"]))
            why = "most precise (the requirement gives no backward target)"
        else:
            found.sort(key=lambda t: (ctx.order_key(t[1]), t[2].descriptor["name"]))
            why = f"cheapest certifying u_r <= {u_req:.3e} (RI-L03, margin {RESIDUAL_MARGIN:g})"
        ctx.notes.append(f"refine: residual engine {found[0][2].descriptor['name']}: {why}")
        return found[0][2]

    def _ladder(self, ctx: PlanningContext, plan: Plan) -> tuple[list[Candidate], str]:
        # Every eligible solver except the fallback, INCLUDING those the direct
        # strategy calls hopeless: a low-precision solver cannot meet the
        # requirement alone, which is exactly why refinement uses it.
        fb = plan.fallback_info.get("engine")
        elig, _ = self.eligible(ctx)
        rungs = [c for c in elig if c.engine.id != fb]
        rungs.sort(key=lambda c: ctx.order_key(c.cost))
        if self.costmodel is None:
            return rungs, "descriptor cost order (no cost model)"
        from eca.costmodel import Features, current_vehicle
        n = ctx.inputs[0].repr.dims[0]
        params, emulated, mix_of = {}, {}, {}
        for c in rungs:
            d = c.engine.descriptor
            m = self.mix_ids.get((d["name"], ROLE_IR))
            if m is None:
                continue
            mix_of[d["name"]] = m
            ds = d.get("advisory", {}).get("datasheet", {}) or {}
            params[m] = {f"{d['name']}.{k}": v for k, v in ds.items()}
            emulated[m] = str(d.get("substrate", "")).startswith("emulator:")
        f = Features("linalg.solve", n, self.kappa_hint, params, workload_family=self.workload_family,
                     emulated=emulated, vehicle=current_vehicle(), kappa_norm=self.kappa_norm)
        rec = self.costmodel.recommend(f, [mix_of[c.engine.descriptor["name"]] for c in rungs
                                           if c.engine.descriptor["name"] in mix_of])
        status = {r["mix"]: r["status"] for r in rec}
        order = {r["mix"]: i for i, r in enumerate(rec)}
        # Ranked: supported (by objective), then no-evidence and inconclusive
        # (default order, engines without a mix id among them), then refuted.
        def rank(c):
            m = mix_of.get(c.engine.descriptor["name"])
            st = status.get(m, "no-evidence")
            return (0 if st == "supported" else 2 if st == "refuted" else 1, order.get(m, len(order)))
        pos = {id(c): i for i, c in enumerate(rungs)}
        rungs.sort(key=lambda c: (rank(c), pos[id(c)]))
        st = ", ".join(f"{c.engine.descriptor['name']}={mix_of.get(c.engine.descriptor['name'], '(no mix id)')}:"
                       f"{status.get(mix_of.get(c.engine.descriptor['name']), 'no-evidence')}" for c in rungs)
        return rungs, f"cost model ({st})"

    # -------------------------------------------------------------- run --
    def run(self, mech: Mechanism, plan: Plan, ctx: PlanningContext) -> None:
        if plan.infeasible and RQ.on_unmet(ctx.req) == "reject":
            mech.reject(plan.infeasible)
            return
        if not mech.F0.le(mech.B):
            mech.reject(plan.infeasible)
            return
        mech.admit()
        A = ctx.inputs[0].denote()
        normA = float(np.max(np.sum(np.abs(A), axis=1)))
        n = A.shape[0]
        minus = f64_value(np.full(n, -1.0))
        res = self._residual_engine(ctx, minus)
        rungs, source = self._ladder(ctx, plan)
        self.ladder_source = source
        ctx.notes.append(f"refine: ladder {[c.engine.descriptor['name'] for c in rungs]} ({source}); "
                         f"residual engine {None if res is None else res.descriptor['name']}")
        prev_eta = math.inf
        for c in rungs:
            opts = [o for o in verifier_options(ctx, c.engine) if o.usable and o.plan.method == self.method]
            if not opts or res is None:
                ctx.notes.append(f"refine: rung {c.label} skipped (no usable {self.method} verifier or no residual engine)")
                continue
            vplan = opts[0].plan
            adv = _advisory_params(c.engine, "linalg.solve")
            base_params = dict(ctx.request.params)
            if "out" in adv and "f64" in adv["out"]:
                base_params["out"] = "f64"
            slow, its, stage = 0, 0, {"rung": c.engine.descriptor["name"], "steps": [], "left": None}
            self.trace.append(stage)
            while its < self.max_stage_iters:
                if mech.best.is_inputs:
                    calls = [CallPlan(c.engine.id, "linalg.solve", (INPUT(0), INPUT(1)), dict(base_params))]
                else:
                    calls = [CallPlan(res.id, "arith.mul", (BEST(), LIT(minus)), {}, {"n": n}),
                             CallPlan(res.id, "linalg.matvec", (INPUT(0), OUT(0)), {}, {"m": n, "n": n}),
                             CallPlan(res.id, "arith.add", (INPUT(1), OUT(1)), {}, {"n": n}),
                             CallPlan(c.engine.id, "linalg.solve", (INPUT(0), OUT(2)), dict(base_params), {"n": n}),
                             CallPlan(res.id, "arith.add", (BEST(), OUT(3)), {}, {"n": n})]
                solve_idx = len(calls) - (1 if mech.best.is_inputs else 2)
                out_range, rec = None, None
                for attempt in range(self.max_range_retries if "out_range" in adv else 1):
                    if out_range is not None:
                        calls[solve_idx].params["out_range"] = out_range
                    step = StepPlan(calls, label=f"refine {c.label} it {its} try {attempt}",
                                    as_op=None if mech.best.is_inputs else "linalg.solve",
                                    producer_call=None if mech.best.is_inputs else solve_idx)
                    ok, why = mech.engine_step_enabled(step)
                    if not ok or not mech.fits(mech.step_cost(step) + mech.check_cost(vplan)):
                        ctx.notes.append(f"refine: {c.label}: step not affordable ({why or 'step + check'})")
                        rec = None
                        break
                    rec = mech.engine_step(step)
                    if rec is None:
                        break
                    clipped, rng = self._clipped(mech, solve_idx)
                    if not clipped or "out_range" not in adv:
                        break
                    mech.discard()
                    rec = None
                    out_range = (rng or float(adv["out_range"].get("default", 16.0))) * 8.0
                if rec is None:
                    stage["left"] = "step failed or not affordable"
                    break
                if not mech.check_enabled(vplan)[0]:
                    mech.discard()
                    stage["left"] = "check not affordable"
                    break
                out = mech.check(vplan)
                its += 1
                eta = math.inf
                b = out.established.bound if out.established is not None else None
                if b is not None and b.kind == "abs" and b.sense == "backward" and b.eps is not None and normA > 0:
                    eta = float(b.eps[0]) / normA
                stage["steps"].append({"eta": eta, "kept": out.kept, "verdict": out.verdict})
                if mech.phase == "RUN" and mech.F(mech.best).lt_some(mech.R):
                    mech.release()
                ok, why, _ = mech.can_commit()
                if ok:
                    mech.commit_met()
                    stage["left"] = "committed"
                    return
                if not math.isfinite(eta) or eta > prev_eta:
                    stage["left"] = "backward error grew"
                    prev_eta = min(prev_eta, eta) if math.isfinite(prev_eta) else eta
                    break
                slow = slow + 1 if eta > self.switch_rho * prev_eta else 0
                prev_eta = eta
                if slow >= self.patience:
                    stage["left"] = f"contraction above {self.switch_rho} for {self.patience} steps"
                    break
            if stage["left"] is None:
                stage["left"] = "max iterations"
        fb = mech.fallback_plan
        seed = mech.inputs_record() if (mech.best.is_inputs and not fb.uses_seed) else None
        if seed is not None and not mech.F(seed).le(mech.R):
            seed = None
        mech.fallback(seed)

    @staticmethod
    def _clipped(mech: Mechanism, solve_idx: int) -> tuple[bool, float | None]:
        """Did the correction call of the last step clip its output ADC?"""
        recs = [r for r in mech.ex.records if r.kind == "engine"]
        steps = {r.step for r in recs}
        if not steps:
            return False, None
        last = max(steps)
        for r in recs:
            if r.step == last and r.call == solve_idx:
                d = r.detail or {}
                usage = d.get("usage_detail", d)
                return bool(usage.get("clipped")), usage.get("out_range")
        return False, None
