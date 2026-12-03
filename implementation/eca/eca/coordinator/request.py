"""Request API: `Request`, `Coordinator.submit(request) -> Outcome`.

The Coordinator wires the pieces for one request and decides nothing itself:
- the **policy** (`policy.py`, default `DefaultPolicy`) plans from the
  registry's descriptors and proposes transitions;
- the **mechanism** (`protocol.py`) holds the eca.spec.coordinator draft.4
  state and refuses every transition whose guard fails;
- the **executor** (`executor.py`) reaches engines and verifiers only through
  `eca.boundary` sessions (handshake first, values as eca.xf records);
- the **Judge** (`outcome.py`) applies the vendored eca.req predicate;
- `replay.py` keeps what cannot be replayed.

A ProtocolViolation that a policy lets escape is recorded in
`stats['protocol_violations']` and the request is then completed through the
transitions that are always enabled (fallback in RUN; admit-then-fallback or
reject in INIT), so a broken policy never strands a request.

Configuration that binds every run:
- `verifier_defect` has NO default: a verifier lineage without an entry is
  unusable (delta_defect never defaults to zero; D-formal-31, formerly D31;
  F-D9). Each entry needs `delta` and a non-empty `justification`.
- `delta_fault` is configured and labelled (eca.req open issue Q-O5); its
  default `{"hi": 0.0, "derivation": "claimed"}` caps accuracy evidence at
  `claimed` (SAT-ACC step 8).
- independence: `integrity.independent` in the outcome is true only if
  `eca.verifiers.independence.derive` finds the committing verifier
  independent of EVERY engine on the committed value's execution path (its
  ancestor calls and every call of its step; review C-F7) for the
  governance default model widened by the configured governance model
  (`bare_flag_model`: never narrower than the default; review C-F6),
  at derivation >= max(measured, min_derivation). draft.1's outcome cannot
  say against which model, so the bare flag is reserved for the widest one
  (D-ref-impl-01 amendment 1). The configured governance model's verdict
  (when it differs) and the requester's travel in `stats['independence']`.

Evidence in the outcome: delta_fault (configured), elapsed_ns (measured,
from `clock`), energy_j (the PROXY, derivation modelled, accounting
`ref-impl-energy-proxy`: what the guards charged, i.e. per boundary crossing
its cost model's energy bound plus `eca.energy.transfer` of the payload
bytes from the op's sizes and the ports' etype widths, by the same function
(`protocol.transfer_vec`), plus any amount by which a component's reported
proxy exceeds its model; review C-F3. The bytes the prototype's transport
actually moved, eca.xf encoding and JSON frames included, are reported per
crossing in `stats['energy_terms']`, not in energy_j: friction F-C19),
peak_bytes (the sum of the memory cost bounds
charged, an upper bound of the peak because calls run one after another;
derivation `claimed` unless every cost model used is measured, then
`modelled`), determinism (minimum over steps of eca.engine 7's replay
mapping, derivation claimed), integrity, domains_used, versions_used (from
the handshakes), guarantee (`reserved`).

Prototype limits: one process, Python speed; elapsed time includes the
coordinator's own Python overhead, which no cost model covers.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import asdict, dataclass, field, replace

from eca import energy
from eca.contracts import requirement as RQ
from eca.core.value import Value, derivation_rank
from eca.engines.loader import PluginError, Registry, find_manifests, load_manifest
from eca.verifiers import independence as IND
from eca.verifiers.independence import GOVERNANCE_DEFAULT, FaultModel

from .replay import ReplayLog, _ancestors, build as build_replay_log
from .executor import SessionExecutor
from .outcome import Judge
from .policy import STANDINS_DIR, DefaultPolicy, PlanningContext, is_standin
from .protocol import (INIT, MET, REJECTED, REPLAY_LEVEL, RUN, Mechanism, ProtocolViolation, Vec, acc,
                       transfer_vec)

DEFAULT_DELTA_FAULT = {"hi": 0.0, "derivation": "claimed"}
DET_ORDER = ("none", "replayable", "run-to-run", "portable")
ENERGY_ACCOUNTING = "ref-impl-energy-proxy"


def bare_flag_model(governance: FaultModel) -> FaultModel:
    """The fault model the bare draft.1 `integrity.independent` is derived
    against: every class of the governance default (all registered classes)
    plus any class the configured governance model adds. A configured model
    can widen it, never narrow it (FaultModel.propose semantics; D-ref-impl-01
    amendment 1: the bare flag is reported only for the governance default;
    review C-F6). A narrower configured model's verdict goes to stats only."""
    base = tuple(IND.GOVERNANCE_DEFAULT.effective())
    extra = tuple(c for c in governance.effective() if c not in base)
    # dataclasses.replace keeps whatever else the configured model states
    # (e.g. per-class fault distributions for evidence), only the class list
    # is widened; its proposed classes are already in `extra`
    return replace(governance, required=base + extra, proposed=())


@dataclass
class PathVerdict:
    """Independence of a verifier from EVERY engine on a committed value's
    execution path (review C-F7): the conjunction of one
    `eca.verifiers.independence.derive` verdict per engine. A composite step
    (e.g. a refinement iteration x' = x + solve(A, b - A x)) runs several
    engines; a common cause with any of them is a common cause with the
    result."""
    independent: bool
    derivation: str
    fault_model: FaultModel
    verdicts: list            # [(engine id, IndependenceVerdict)], engine order sorted

    def statement(self) -> str:
        fm = ", ".join(self.fault_model.effective())
        k = len(self.verdicts)
        scope = "the producing engine" if k == 1 else f"each of the {k} engines on the result's execution path"
        if self.independent:
            return f"independent evidence against [{fm}] at derivation {self.derivation}, from {scope}"
        bad = [e for e, v in self.verdicts if not v.independent]
        return f"not shown independent against [{fm}] (from {len(bad)} of {k} engine(s) on the execution path)"

    def as_dict(self) -> dict:
        per_engine = {e: v.as_dict() for e, v in self.verdicts}
        per_class: dict = {}
        reasons: list = []

        def weakness(cv: dict) -> tuple:
            d = cv.get("derivation")
            return (cv.get("verdict") == "common-cause", -derivation_rank(d) if d in RQ.DERIVATIONS else 1)

        for e, d in per_engine.items():
            for cls, cv in d.get("per_class", {}).items():      # per class: the weakest engine's verdict
                cur = per_class.get(cls)
                if cur is None or weakness(cv) > weakness(cur):
                    per_class[cls] = dict(cv, engine=e)
            reasons += [f"{e}: {r}" for r in d.get("reasons", [])]
        first = next(iter(per_engine.values()), {})
        fm = first.get("fault_model") or {"required": list(self.fault_model.required),
                                          "source": self.fault_model.source,
                                          "proposed": [list(x) for x in self.fault_model.proposed]}
        return {"independent": self.independent, "derivation": self.derivation, "fault_model": fm,
                "statement": self.statement(), "engines": [e for e, _ in self.verdicts],
                "per_engine": per_engine, "per_class": per_class, "reasons": reasons}


@dataclass
class Request:
    requirement: dict
    op: str
    inputs: list[Value]
    params: dict = field(default_factory=dict)
    request_id: str = ""
    fault_model: FaultModel | None = None     # set by the requester; None: the governance default
    # Input properties the requester asserts (engine preconditions the
    # coordinator cannot check cheaply, e.g. 'nonsingular'). eca.req draft.1
    # has no field for them (friction-coordinator.md F-C9).
    assume: tuple[str, ...] = ()


@dataclass
class Outcome:
    document: dict
    result: Value | None
    trace: list[dict]
    replay_log: ReplayLog
    stats: dict

    @property
    def status(self) -> str:
        return self.document["status"]


@dataclass
class Run:
    """One request in progress (Coordinator.prepare / complete)."""
    request: Request
    rid: str
    t_in: int
    ctx: PlanningContext
    executor: SessionExecutor
    policy: object
    plan: object
    judge: Judge
    mech: Mechanism
    box: dict
    violations: list = field(default_factory=list)


class Coordinator:
    def __init__(self, registry: Registry, *, verifier_defect: dict, policy=None, transport: str = "wire",
                 delta_fault: dict | None = None, use_standins: bool = False,
                 governance_fault_model: FaultModel = GOVERNANCE_DEFAULT, independence_evidence=(),
                 clock=time.monotonic_ns, max_attempts: int = 16, check_invariants: bool = True):
        if not isinstance(verifier_defect, dict):
            raise TypeError("verifier_defect: {lineage: {'delta': float, 'justification': str}} (no default)")
        for lin, d in verifier_defect.items():
            if not isinstance(d, dict) or "delta" not in d or not str(d.get("justification", "")).strip():
                raise ValueError(f"verifier_defect[{lin!r}] needs 'delta' and a non-empty 'justification'")
            if not 0.0 <= float(d["delta"]) <= 1.0:
                raise ValueError(f"verifier_defect[{lin!r}]['delta'] must be in [0, 1]")
        df = dict(DEFAULT_DELTA_FAULT if delta_fault is None else delta_fault)
        if set(df) != {"hi", "derivation"} or df["derivation"] not in RQ.DERIVATIONS or not 0 <= float(df["hi"]) <= 1:
            raise ValueError("delta_fault: {'hi': float in [0, 1], 'derivation': one of " + str(RQ.DERIVATIONS) + "}")
        if governance_fault_model.source != "governance":
            raise ValueError("the governance fault model must have source 'governance'")
        self.registry = registry
        self.verifier_defect = {k: dict(v) for k, v in verifier_defect.items()}
        self.policy = policy
        self.transport = transport
        self.delta_fault = df
        self.use_standins = bool(use_standins)
        self.governance = governance_fault_model
        self.bare_model = bare_flag_model(governance_fault_model)     # what the bare flag is derived against
        self.independence_evidence = tuple(independence_evidence)
        self.clock = clock
        self.max_attempts = int(max_attempts)
        self.check_invariants = check_invariants
        self._profiles: dict = {}
        self._standins: Registry | None = None
        self.standin_errors: list[str] = []

    # ------------------------------------------------------------ registry --
    def _registry_view(self) -> Registry:
        reg = Registry()
        reg.engines = dict(self.registry.engines)
        reg.verifiers = {k: v for k, v in self.registry.verifiers.items() if self.use_standins or not is_standin(v)}
        if self.use_standins:
            if self._standins is None:
                self._standins = Registry()
                for path in find_manifests([STANDINS_DIR]):
                    try:
                        h = load_manifest(path)
                        if h.id not in reg.engines and h.id not in reg.verifiers:
                            self._standins.register(h)
                    except PluginError as e:
                        self.standin_errors.append(str(e))
            for k, h in self._standins.verifiers.items():
                reg.verifiers.setdefault(k, h)
        return reg

    @staticmethod
    def derive_request_id(req: Request) -> str:
        """Content-derived, so two runs of the same request draw the same
        seeds (run-to-run determinism)."""
        h = hashlib.sha256()
        h.update(json.dumps(req.requirement, sort_keys=True).encode())
        h.update(req.op.encode())
        h.update(json.dumps(req.params, sort_keys=True, default=str).encode())
        for v in req.inputs:
            h.update(v.digest().encode())
        return h.hexdigest()[:16]

    # -------------------------------------------------------------- submit --
    def submit(self, req: Request) -> Outcome:
        run = self.prepare(req)
        try:
            run.policy.run(run.mech, run.plan, run.ctx)
        except ProtocolViolation as e:
            run.violations.append({"transition": e.transition, "reason": e.reason})
        return self.complete(run)

    def prepare(self, req: Request) -> "Run":
        """Everything up to (not including) the policy's run: requirement
        check, planning, the mechanism in INIT. Tests use it to drive the
        mechanism directly with the real wiring."""
        t_in = self.clock()
        RQ.require_valid(req.requirement)
        if not req.inputs or not all(isinstance(v, Value) for v in req.inputs):
            raise TypeError("Request.inputs must be a non-empty list of eca Values")
        if req.fault_model is not None and req.fault_model.source not in ("requester", "governance"):
            raise ValueError("a fault model is set by the requester or governance")
        rid = req.request_id or self.derive_request_id(req)
        requirement = req.requirement
        fm = req.fault_model or self.governance
        A = RQ.failure_allowance(requirement, self.delta_fault)
        limits = Vec.of(RQ.limits(requirement))
        reg = self._registry_view()
        # ctx.governance is the model the bare integrity.independent flag is
        # derived against, so the admission analysis agrees with the outcome
        ctx = PlanningContext(req, reg, limits, A, self.verifier_defect, dict(self.delta_fault), fm, self.bare_model,
                              self.use_standins, self.max_attempts, self._profiles, self.independence_evidence)
        ex = SessionExecutor(reg, transport=self.transport, min_versions=requirement.get("min_versions"))
        policy = self.policy or DefaultPolicy()
        plan = policy.plan(ctx)
        box: dict = {}
        judge = Judge(requirement, evidence_fn=lambda rec, final: self._evidence(box["mech"], ex, ctx, rec))
        mech = Mechanism(request_id=rid, op=req.op, inputs=list(req.inputs), limits=limits, A=A,
                         defect=self.verifier_defect, fallback=plan.fallback, executor=ex, judge=judge,
                         on_unmet=RQ.on_unmet(requirement), check_invariants=self.check_invariants)
        box["mech"] = mech
        return Run(req, rid, t_in, ctx, ex, policy, plan, judge, mech, box)

    def complete(self, run: "Run") -> Outcome:
        """Finish through the always-enabled transitions (fallback in RUN;
        admit-then-fallback or reject in INIT), then build the outcome. In
        RUN, a best that commit_met would accept is committed instead of
        falling back (review C-F5: the fallback would spend the reserve and
        commit nothing better)."""
        mech, plan, requirement = run.mech, run.plan, run.request.requirement
        if mech.phase == INIT:
            if mech.F0.le(mech.B) and not (plan.infeasible and RQ.on_unmet(requirement) == "reject"):
                mech.admit()
            else:
                mech.reject(plan.infeasible)
        if mech.phase == RUN:
            if mech.cand is not None:
                mech.discard()
            if mech.can_commit()[0]:
                mech.commit_met()
            else:
                mech.fallback()
        out = self._finish(run.request, run.rid, mech, run.executor, run.ctx, plan, run.judge, run.t_in,
                           run.violations)
        run.executor.close()
        return out

    # ------------------------------------------------------------ evidence --
    def _determinism(self, mech: Mechanism, ex: SessionExecutor, rec) -> str:
        if rec is None or rec.call is None:
            return "none"
        anc = _ancestors(mech.calls, rec.call[0])
        lv = "portable"
        for i in anc:
            x = REPLAY_LEVEL.get(mech.calls[i].replay, "none")
            lv = min(lv, x, key=DET_ORDER.index)
        if DET_ORDER.index(lv) > DET_ORDER.index("replayable"):
            # run-to-run and above need every decision reproducible: every call
            # executed, and the verifiers, whose descriptors state no replay
            # property (eca.verifier draft.1): counted as replayable at most
            for c in mech.calls:
                lv = min(lv, REPLAY_LEVEL.get(c.replay, "none"), key=DET_ORDER.index)
            if any(r.kind == "verifier" for r in ex.records):
                lv = min(lv, "replayable", key=DET_ORDER.index)
        return lv

    @staticmethod
    def path_engines(mech: Mechanism, rec) -> list[str]:
        """Every engine on `rec`'s execution path (review C-F7): the engines
        of the calls its data depends on (replay ancestors, which reach back
        through `best` to earlier steps) and of every call of its own step,
        plus its recorded producer."""
        ids = set()
        if rec.producer is not None:
            ids.add(rec.producer)
        if rec.call is not None and 0 <= rec.call[0] < len(mech.calls):
            ci = rec.call[0]
            ids |= {mech.calls[i].engine for i in _ancestors(mech.calls, ci)}
            st = mech.calls[ci].step
            ids |= {c.engine for c in mech.calls if c.step == st}
        return sorted(ids)

    def _independence(self, mech: Mechanism, ctx: PlanningContext, rec, fault_model: FaultModel, require: str):
        """The verifier that established `rec` against every engine on its
        execution path, ANDed (PathVerdict); None when nothing was verified
        by a verifier or a component is not in the registry (underivable:
        the bare flag stays false)."""
        if rec is None or rec.established_by in (None, "rule-5.1"):
            return None
        vh = ctx.registry.verifiers.get(rec.established_by)
        engines = self.path_engines(mech, rec)
        if vh is None or not engines:
            return None
        verdicts = []
        for e in engines:
            ph = ctx.registry.engines.get(e)
            if ph is None:
                return None
            verdicts.append((e, IND.derive(ctx.profile(ph), ctx.profile(vh), fault_model=fault_model, op=ctx.op,
                                           method=rec.method, shared_inputs=tuple(v.digest() for v in ctx.inputs),
                                           concurrent=True, evidence=list(self.independence_evidence),
                                           require=require)))
        ok = all(v.independent for _, v in verdicts)
        der = min((v.derivation for _, v in verdicts), key=derivation_rank) if ok else "claimed"
        return PathVerdict(ok, der, fault_model, verdicts)

    def _require_level(self, requirement: dict) -> str:
        return max("measured", RQ.min_derivation(requirement), key=derivation_rank)

    def _evidence(self, mech: Mechanism, ex: SessionExecutor, ctx: PlanningContext, rec) -> dict:
        ev = {"delta_fault": dict(self.delta_fault)}
        if rec is not None and rec.value is not None:
            ev["determinism"] = {"level": self._determinism(mech, ex, rec), "derivation": "claimed"}
            base = "lineage" if rec.value.prov.inputs is not None else "none"
            level = base
            if rec.established_by not in (None, "rule-5.1"):
                level = "verified" if base == "lineage" else "none"
            integ = {"level": level, "independent": False}
            v = self._independence(mech, ctx, rec, self.bare_model, self._require_level(ctx.req))
            if v is not None:
                integ["independent"] = bool(v.independent)
            ev["integrity"] = integ
        ev["domains_used"] = ex.domains_used()
        ev["versions_used"] = ex.versions_used()
        ev["guarantee"] = {"kind": "reserved"}
        return ev

    def _energy(self, mech: Mechanism, ex: SessionExecutor) -> tuple[float, list[dict], str]:
        """(energy_j.hi, per-crossing terms, basis). Review C-F3: the
        transfer term is the one the guards charged (`transfer_vec` of the
        modelled payload bytes), never a quantity the guards did not see.
        When every charge was finite, energy_j.hi = S.energy_j (BA64, what
        the guards kept within B, including calls charged but not completed)
        plus, BA64 upward, every amount by which a component's reported
        proxy exceeded its cost model (a cost-model violation, reported).
        Otherwise (an unbounded model, possible only in an unlimited
        dimension) the BA64 sum over crossings, each the larger of reported
        proxy and model plus its transfer term (the encoded bytes moved when
        no payload model exists)."""
        per, excess, terms, all_modelled = 0.0, 0.0, [], True
        for r in ex.records:
            m = r.model.get("energy_j", math.inf) if r.model else math.inf
            comp = max(r.energy_proxy_j, m) if math.isfinite(m) else r.energy_proxy_j
            tb = r.transfer_model_bytes
            moved = r.bytes_to + r.bytes_from
            modelled = tb is not None and math.isfinite(tb)
            all_modelled = all_modelled and modelled and math.isfinite(m)
            tr = transfer_vec(tb).energy_j if modelled else energy.transfer(moved)
            per = acc(per, acc(comp, tr))
            if math.isfinite(m) and r.energy_proxy_j > m:
                excess = acc(excess, acc(r.energy_proxy_j, -m))
            terms.append({"component": r.name, "op": r.op, "kind": r.kind, "reported_proxy_j": r.energy_proxy_j,
                          "model_j": m if math.isfinite(m) else None, "transfer_j": tr,
                          "transfer_basis": "modelled payload" if modelled else "encoded bytes (no payload model)",
                          "transfer_model_bytes": tb if modelled else None,
                          "moved_bytes": moved, "moved_transfer_j": energy.transfer(moved),
                          "used": "model" if math.isfinite(m) and m >= r.energy_proxy_j else "reported"})
        s = mech.S.energy_j
        if all_modelled and math.isfinite(s):
            return acc(s, excess), terms, ("charged: S.energy_j (cost models + modelled payload transfer) + "
                                           "reported proxies above their models")
        return per, terms, "per crossing: max(reported proxy, model) + transfer"

    # -------------------------------------------------------------- finish --
    def _finish(self, req: Request, rid: str, mech: Mechanism, ex: SessionExecutor, ctx: PlanningContext, plan,
                judge: Judge, t_in: int, violations: list) -> Outcome:
        requirement = req.requirement
        e_total, e_terms, e_basis = self._energy(mech, ex)
        committed = None
        sat = None
        if mech.phase == REJECTED:
            ev = {"delta_fault": dict(self.delta_fault), "elapsed_ns": None,
                  "energy_j": {"hi": 0.0, "derivation": "modelled", "accounting": ENERGY_ACCOUNTING},
                  "peak_bytes": {"hi": 0, "derivation": "modelled"}, "domains_used": [], "versions_used": {},
                  "guarantee": {"kind": "reserved"}}
            ev["elapsed_ns"] = {"hi": int(self.clock() - t_in), "derivation": "measured"}
            doc = RQ.outcome_document("rejected", mech.rejected_fields, None, ev)
            status, result = "rejected", None
        else:
            c = mech.commit
            rec = c.record if c.record.value is not None else None
            committed = judge.committed_value(rec, c.delta) if rec is not None else None
            ev = self._evidence(mech, ex, ctx, rec)
            ev["energy_j"] = {"hi": float(e_total), "derivation": "modelled", "accounting": ENERGY_ACCOUNTING}
            mem = mech.S.memory_bytes
            if math.isfinite(mem):
                provs = {r.get("provenance") for r in self._cost_provenances(mech, ex)}
                ev["peak_bytes"] = {"hi": int(math.ceil(mem)),
                                    "derivation": "modelled" if provs == {"measured"} else "claimed"}
            ev["elapsed_ns"] = {"hi": int(self.clock() - t_in), "derivation": "measured"}
            stream = RQ.result_stream(committed)
            sat = RQ.satisfies(requirement, RQ.outcome_document("met", [], committed, ev), stream)
            if mech.phase == MET and sat["met"]:
                status, unmet = "met", []
            else:
                status = "unmet"
                unmet = list(sat["unmet"]) or (["reliability"] if c.delta > mech.A else ["accuracy"])
            if mech.phase == MET and status == "unmet":
                mech.settle("unmet", unmet, self._settle_reason(unmet, mech))
            deliver = status == "met" or RQ.on_unmet(requirement) == "best_effort_with_bounds"
            result = committed if deliver else None
            doc = RQ.outcome_document(status, unmet, result, ev)
        err = RQ.check_document(doc)
        problems = RQ.consistency(requirement, doc, sat)
        if err is not None:
            problems.append(f"outcome document check: {err}")
        rlog = build_replay_log(mech, committed, list(req.inputs))
        stats = self._stats(req, rid, mech, ex, ctx, plan, e_total, e_terms, violations, problems, committed)
        stats["energy_basis"] = e_basis
        return Outcome(doc, result, list(mech.trace), rlog, stats)

    @staticmethod
    def _settle_reason(unmet: list[str], mech: Mechanism) -> str:
        """Why the final evidence fails a predicate the protocol's MET kept,
        per failing field (review C-F3: energy_j is modelled, not measured)."""
        out = []
        for f in unmet:
            if f == "deadline":
                out.append("deadline: the measured elapsed time includes the coordinator's own overhead, which "
                           "no cost model covers (F-C8)")
            elif f == "energy":
                over = [v for v in mech.cost_model_violations if v.get("resource") == "energy_j"]
                out.append("energy: a component's reported energy proxy exceeded its cost model's bound "
                           f"({len(over)} cost-model violation(s) in stats)")
            else:
                out.append(f"{f}: fails on the final evidence although the model-based guards kept it")
        return "; ".join(out)

    def _cost_provenances(self, mech: Mechanism, ex: SessionExecutor) -> list[dict]:
        out = []
        for c in mech.calls:
            out.append(ex.engine_entry(c.engine, c.op).get("cost_model", {}))
        for r in ex.records:
            if r.kind == "verifier":
                out.append(ex.check_entry(r.component, r.op, r.method).get("cost_model", {}))
        return out

    def _stats(self, req, rid, mech, ex, ctx, plan, e_total, e_terms, violations, problems, committed) -> dict:
        c = mech.commit
        indep = None
        if c is not None and c.record.value is not None:
            req_lvl = self._require_level(req.requirement)
            gv = self._independence(mech, ctx, c.record, self.bare_model, req_lvl)
            # a configured governance model other than the bare flag's (e.g.
            # narrower): its verdict travels here only (review C-F6)
            cv = None
            if set(self.governance.effective()) != set(self.bare_model.effective()):
                cv = self._independence(mech, ctx, c.record, self.governance, req_lvl)
            # the requester's verdict is reported with the derivation it reaches
            rv = self._independence(mech, ctx, c.record, ctx.fault_model, "claimed")
            if gv is not None:
                indep = {"governance": gv.as_dict(), "requester": rv.as_dict() if rv is not None else None,
                         "governance_configured": cv.as_dict() if cv is not None else None,
                         "requester_at_required_derivation": bool(
                             rv is not None and rv.independent
                             and derivation_rank(rv.derivation) >= derivation_rank(req_lvl)),
                         "required_derivation": req_lvl,
                         "statement": (rv or gv).statement(),
                         "bare_flag": "integrity.independent is the verdict against the governance default "
                                      "widened by the configured governance model (never narrower), for every "
                                      "engine on the result's execution path (draft.1 cannot name the fault "
                                      "model)"}
        return {
            "request_id": rid,
            "strategy": plan.strategy,
            "phase": mech.phase,
            "boundaries": [asdict(r) for r in ex.records],
            "handshakes": list(ex.handshakes),
            "cost_model_violations": list(mech.cost_model_violations),
            "delta_prediction_violations": list(mech.delta_prediction_violations),
            "energy_proxy_j": e_total,
            "energy_terms": e_terms,
            "energy_model": energy.PROXY_LABEL,
            "independence": indep,
            "verifier_options": plan.verifier_options,
            "delta": None if c is None else {
                "commit": c.delta, "selection": c.selection, "defect": c.defect, "ghost": c.ghost_delta,
                "D": mech.D, "A": mech.A, "lineages": sorted(c.record.lineages),
                "note": "eca.req.outcome draft.1 cannot carry the split (coordinator open question 2)"},
            "resources": {"B": mech.B.as_dict(), "R": mech.R.as_dict(), "S": mech.S.as_dict(),
                          "F0": mech.F0.as_dict()},
            "admission": {"infeasible": list(plan.infeasible), "rejected_fields": list(mech.rejected_fields)},
            "fallback": plan.fallback_info,
            "candidates": [{"engine": x.engine.id, "name": x.engine.descriptor["name"], "cost": x.cost.as_dict(),
                            "check_cost": x.check_cost.as_dict(), "prob": x.prob, "own_meets": x.own_meets,
                            "verifier": None if x.verifier is None else x.verifier.handle.id}
                           for x in plan.candidates],
            "commit": None if c is None else {"via": c.via, "certified": c.certified, "at_min": c.at_min,
                                              "met_protocol": c.met, "note": c.note,
                                              "established_by": c.record.established_by,
                                              "producer": c.record.producer},
            "reached_bound": None if committed is None else {"kind": committed.bound.kind,
                                                             "sense": committed.bound.sense,
                                                             "derivation": committed.bound.derivation,
                                                             "eps": None if committed.bound.eps is None
                                                             else committed.bound.eps.tolist(),
                                                             "delta": committed.bound.delta},
            "delta_fault": {**self.delta_fault, "label": "configured per run (eca.req Q-O5), not measured"},
            "verifier_defect": {k: v for k, v in self.verifier_defect.items()
                                if c is not None and k in c.record.lineages},
            "checks": list(mech.checks),
            "failures": list(mech.failures),
            "refused": list(mech.refused),
            "protocol_violations": violations,
            "settled": mech.settled,
            "consistency": problems,
            "notes": list(ctx.notes) + list(plan.notes) + list(mech.notes) + list(self.standin_errors),
        }
