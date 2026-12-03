"""Evidence about when an engine mix is worth using (owner decision
D-ref-impl-02: discover, do not assume).

The measurement log is the cost model (design doc: "This log becomes the cost
model"). An entry here is one measured outcome class:
  - its CONDITIONS: operation, engine mix, workload family, size range,
    condition-number range WITH ITS NORM (the interval of the measured
    condition numbers of the problems tested, not a target), every stated
    parameter of the engines in the mix (for analog: the whole datasheet,
    converter bits, stuck-cell rate, program-verify, drift, output range ...),
    whether the engines were emulated, and the vehicle the run used;
  - the METHOD the mix id stands for (stopping rule, inner-solver caps,
    ranging rule): stored with the entry, and one mix id may stand for only
    one method configuration in a cost model (`CostModel.add` refuses a
    second), so the mix id alone names the method;
  - its OUTCOME: trials, successes (with a Clopper-Pearson interval), and
    median costs (energy proxy, time, iterations), with the measurement-log
    record IDs or result files it came from.

Rules (D-ref-impl-02, and the same rule as D-ref-impl-01 for independence):
  * an entry speaks only for requests whose features fall inside its
    conditions; nothing is extrapolated. The match is COMPLETE and TWO-SIDED
    (review H-F1): the request must state the workload family, the emulation
    flag, the vehicle and the condition number's norm, and these must equal
    the entry's; an engine parameter that one side states and the other does
    not is a mismatch, so a parameter the evidence was never measured under
    cannot be ignored and a request cannot match by omitting one;
  * a result is an empirical finding under its tested configuration, never a
    property of a paradigm ("analog cannot ..." is not representable here);
  * where no entry matches, the answer is "no evidence": the policy then uses
    its default ordering or explores, and the reserved fallback (coordinator
    protocol invariant I1) keeps exploration safe.

The mix vocabulary is the evidence's (e.g. "analog-ir", "ir/f16"). A policy
that orders engines by evidence translates an engine and its role in the plan
into a mix id through a mapping that is EXPERIMENT CONFIGURATION (review
H-F2; e.g. `experiments/hybrid/evidence.py`), never through engine names
written into architecture code.
"""
from __future__ import annotations

import json
import math
import platform
from dataclasses import asdict, dataclass, field
from typing import Callable

import numpy as np

from eca import mlog


def _freeze(v):
    """A hashable, comparable form of a stated parameter value (JSON lists
    become tuples, recursively)."""
    if isinstance(v, (list, tuple)):
        return tuple(_freeze(x) for x in v)
    if isinstance(v, dict):
        return tuple(sorted((k, _freeze(x)) for k, x in v.items()))
    if isinstance(v, np.generic):
        return v.item()
    return v


def _thaw(v):
    if isinstance(v, tuple):
        return [_thaw(x) for x in v]
    return v


def params_tuple(d: dict | None) -> tuple:
    """Canonical (sorted, frozen) form of a parameter dict."""
    return tuple(sorted((str(k), _freeze(v)) for k, v in (d or {}).items()))


def vehicle_id(python_version: str, numpy_version: str) -> str:
    """'python3.13+numpy2.5' from full version strings (major.minor of each)."""
    py = ".".join(str(python_version).split(".")[:2])
    nv = ".".join(str(numpy_version).split(".")[:2])
    return f"python{py}+numpy{nv}"


def current_vehicle() -> str:
    """The vehicle this process runs on, in `vehicle_id` form."""
    return vehicle_id(platform.python_version(), np.__version__)


@dataclass(frozen=True)
class Conditions:
    op: str
    mix: str                                   # e.g. "analog-ir", "gmres-ir/f16", "fp64"
    workload_family: str                       # e.g. "ref-impl-dev/general"
    n: tuple[int, int]                         # inclusive range of sizes tested
    kappa: tuple[float, float]                 # inclusive range of the MEASURED condition numbers tested
    engine_params: tuple[tuple[str, object], ...] = ()   # every stated (datasheet) parameter, sorted
    emulated: bool = True
    vehicle: str = "python3.13+numpy2.5"
    kappa_norm: str = "2"                      # the norm of `kappa` ("1", "2", "inf")
    method: tuple[tuple[str, object], ...] = ()          # what the mix id stands for (stored, not matched)

    def params(self) -> dict:
        return dict(self.engine_params)


@dataclass
class Entry:
    conditions: Conditions
    trials: int
    successes: int
    success_ci: tuple[float, float]
    median_energy_j: float | None
    median_time_s: float | None
    median_iterations: float | None
    sources: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["conditions"]["engine_params"] = {k: _thaw(v) for k, v in self.conditions.engine_params}
        d["conditions"]["method"] = {k: _thaw(v) for k, v in self.conditions.method}
        return d


@dataclass
class Features:
    """What a request lets the policy observe before running. Every field
    the entries are conditioned on must be stated; an unstated one (None)
    matches no entry."""
    op: str
    n: int
    kappa: float | None = None                 # a hint or an estimate; None if unknown
    engine_params: dict = field(default_factory=dict)   # per mix: the engines' stated parameters
    workload_family: str | None = None
    emulated: bool | dict | None = None        # one flag, or per mix
    vehicle: str | None = None
    kappa_norm: str | None = None              # the norm `kappa` is stated in

    def emulated_for(self, mix: str):
        return self.emulated.get(mix) if isinstance(self.emulated, dict) else self.emulated


def _within(x, rng) -> bool:
    return rng[0] <= x <= rng[1]


def _value_equal(v, r, rel_tol: float) -> bool:
    v, r = _freeze(v), _freeze(r)
    if isinstance(v, bool) or isinstance(r, bool):
        return isinstance(v, bool) and isinstance(r, bool) and v == r
    if isinstance(v, (int, float)) and isinstance(r, (int, float)):
        if v == r:
            return True
        return math.isclose(v, r, rel_tol=rel_tol, abs_tol=0.0)
    if isinstance(v, tuple) and isinstance(r, tuple):
        return len(v) == len(r) and all(_value_equal(a, b, rel_tol) for a, b in zip(v, r))
    return v == r


def _params_match(entry_params: dict, request_params: dict, rel_tol: float = 1e-9) -> bool:
    """Exact, two-sided match of the stated parameters. A request whose
    engine has different stated parameters is outside the tested
    configuration (no interpolation); a parameter stated on one side only is
    a mismatch too: the evidence was not measured under a stated value of it,
    or the request does not say which value it has (review H-F1)."""
    if set(entry_params) != set(request_params):
        return False
    return all(_value_equal(v, request_params[k], rel_tol) for k, v in entry_params.items())


class CostModel:
    def __init__(self, entries: list[Entry] | None = None):
        self.entries: list[Entry] = []
        for e in entries or []:
            self.add(e)

    def add(self, e: Entry) -> None:
        """Add an entry. One mix id names one method configuration: an entry
        whose mix id is already used with a different method is refused, so
        that the mix vocabulary stays one-to-one (review H-F2)."""
        for o in self.entries:
            if o.conditions.mix == e.conditions.mix and o.conditions.op == e.conditions.op \
                    and o.conditions.method != e.conditions.method:
                raise ValueError(f"mix id {e.conditions.mix!r} already stands for method "
                                 f"{dict(o.conditions.method)}; this entry's method is "
                                 f"{dict(e.conditions.method)}: give it its own mix id")
        self.entries.append(e)

    def matching(self, f: Features, mix: str | None = None) -> list[Entry]:
        out = []
        for e in self.entries:
            c = e.conditions
            if c.op != f.op or (mix is not None and c.mix != mix):
                continue
            if f.workload_family is None or f.workload_family != c.workload_family:
                continue
            em = f.emulated_for(c.mix)
            if em is None or bool(em) != bool(c.emulated):
                continue
            if f.vehicle is None or f.vehicle != c.vehicle:
                continue
            if not _within(f.n, c.n):
                continue
            if f.kappa is None or f.kappa_norm is None or f.kappa_norm != c.kappa_norm \
                    or not _within(f.kappa, c.kappa):
                continue
            if not _params_match(c.params(), f.engine_params.get(c.mix, {})):
                continue
            out.append(e)
        return out

    def recommend(self, f: Features, mixes: list[str], *, objective: str = "median_energy_j",
                  min_success_lower: float = 0.5) -> list[dict]:
        """Rank `mixes` for this request from matching evidence only.

        Each item: {mix, status, entry}. status 'supported' means a matching
        entry whose success interval's lower end is at least
        `min_success_lower`; 'refuted' means a matching entry whose success
        interval's upper end is below it; 'no-evidence' otherwise. Supported
        mixes come first, by the objective; then no-evidence mixes in the
        given (default) order; refuted mixes last."""
        sup, none, ref = [], [], []
        for m in mixes:
            es = self.matching(f, m)
            if not es:
                none.append({"mix": m, "status": "no-evidence", "entry": None})
                continue
            e = max(es, key=lambda e: e.trials)
            if e.success_ci[0] >= min_success_lower:
                sup.append({"mix": m, "status": "supported", "entry": e})
            elif e.success_ci[1] < min_success_lower:
                ref.append({"mix": m, "status": "refuted", "entry": e})
            else:
                none.append({"mix": m, "status": "inconclusive", "entry": e})
        sup.sort(key=lambda d: (getattr(d["entry"], objective) if getattr(d["entry"], objective) is not None else math.inf))
        return sup + none + ref

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump([e.as_dict() for e in self.entries], f, indent=1)

    @staticmethod
    def load(path: str) -> "CostModel":
        with open(path) as f:
            raw = json.load(f)
        es = []
        for d in raw:
            c = d["conditions"]
            cond = Conditions(c["op"], c["mix"], c["workload_family"], tuple(c["n"]), tuple(c["kappa"]),
                              params_tuple(c["engine_params"]), c["emulated"], c["vehicle"],
                              c.get("kappa_norm", "2"), params_tuple(c.get("method", {})))
            es.append(Entry(cond, d["trials"], d["successes"], tuple(d["success_ci"]), d["median_energy_j"],
                            d["median_time_s"], d["median_iterations"], d.get("sources", [])))
        return CostModel(es)


def from_hybrid_sweep(results: dict, source: str, *, conditions_of: Callable[[dict], dict],
                      workload_family: str, vehicle: str) -> CostModel:
    """Entries from a hybrid sweep (experiments/hybrid/sweep.py output): one
    per cell of runs with the same mix, condition-number target and
    conditions.

    `conditions_of(run)` is the experiment's statement of what each run held
    fixed (experiments/hybrid/evidence.py): {"mix": id, "engine_params":
    the full stated parameters of every engine in the mix, "emulated": bool,
    "method": the method configuration}. It is required: a cost model built
    from a partial statement (e.g. only sigma_prog) would speak for engines
    with other converter widths, stuck-cell rates or ranges (review H-F1).

    The kappa range of an entry is the interval of the 2-norm condition
    numbers MEASURED on its problems (`kappa2`, from an SVD), not the target
    (review H-F2)."""
    runs = results["runs"]
    n = results["meta"]["grid"]["n"]
    cells: dict = {}
    for r in runs:
        c = conditions_of(r)
        key = (c["mix"], r["kappa_target"], params_tuple(c["engine_params"]), bool(c["emulated"]),
               params_tuple(c.get("method", {})))
        cells.setdefault(key, []).append(r)
    cm = CostModel()
    for (mix, _kt, params, emulated, method), rs in sorted(
            cells.items(), key=lambda kv: (kv[0][0], kv[0][1], repr(kv[0][2]), repr(kv[0][4]))):
        k = len(rs)
        s = sum(1 for r in rs if r["converged"])
        ci = mlog.proportion_ci(s, k)
        conv = [r for r in rs if r["converged"]]
        med = lambda xs: float(np.median(xs)) if xs else None  # noqa: E731
        k2 = [float(r["kappa2"]) for r in rs]
        cm.add(Entry(Conditions("linalg.solve", mix, workload_family, (n, n), (min(k2), max(k2)), params,
                                emulated, vehicle, "2", method),
                     k, s, (ci["lo"], ci["hi"]),
                     med([r["energy"]["total_j"] for r in conv]), med([r["times_s"]["total"] for r in conv]),
                     med([r["iterations"] for r in conv]), [source]))
    return cm
