"""The coordinator's MECHANISM: eca.spec.coordinator 1.0.0-draft.4
(`architecture/spec/coordinator-protocol.md`), extended to the three resources
an eca.req requirement can limit, as its section 5 ("I1 per dimension, with a
vector reserve") anticipates.

What this module fixes, and what it leaves to the policy
=========================================================
It holds the protocol state of one request and refuses every transition whose
guard fails, with `ProtocolViolation`, before changing anything. The policy
(`policy.py`, `strategies/`) only *proposes* transitions; it cannot write the
state (the state attributes are read-only properties whose setters raise
`ProtocolViolation`; Python cannot stop a policy from writing private fields,
so the runtime invariant checks below also run after every transition and
raise `InvariantViolation` if bookkeeping was corrupted, e.g. `D` decreased).

State (draft.4 section 1), per resource dimension `time_ns`, `energy_j`,
`memory_bytes` (a `Vec`):
- `B` the limits (+inf where the requirement sets none), `R` the reserve,
  `S` spent so far;
- `best`: the best *verified* record, initially the inputs; `cand`: the
  latest unverified candidate or None;
- `D`: the accumulated failure allowance (C-SELECT), never reset; `A` the
  requirement's allowance; `defect`: delta_defect per verifier lineage (no
  default: a lineage without an entry is unusable, D31/F-D9).

Transitions and their guards (draft.4 table, vector form; `<=` on vectors is
componentwise; every sum is BA64 upward, exact when an operand is 0):

| transition | guard |
|---|---|
| admit | INIT, F0 <= B; then R := F0, D := 0 |
| reject | INIT, F0 > B in some dimension, or (on_unmet = reject and the policy's admission analysis lists unsatisfiable fields) |
| engine_step(plan) | RUN, no candidate, S + c + R <= B, and if the candidate's bound will be probabilistic, D + delta(cand) + delta_defect <= A |
| check(plan) | RUN, a candidate, S + c_v + R <= B, the verifier's lineage has a delta_defect; check(SELF): the candidate is self-establishing (`self_establishing`, below) |
| discard | a candidate |
| release(to) | RUN, F(best) <= to, to < R in some dimension; R := min(R, to) |
| commit_met | RUN, best (not the inputs) satisfies the requirement, delta_commit <= A; a best established by Rule 5.1 is the request op on the request inputs |
| fallback(seed) | RUN (always enabled); seed = best, or the inputs when F(inputs) <= R (open question 3) |

Costs come from the descriptors' cost models (`eca.contracts.descriptors.
cost_bound` over the call's declared op sizes) plus the modelled energy of
the payload each boundary crossing moves (`transfer_vec`: elements from the
op registry's shapes at the declared sizes, times the widest etype each
port declares, times `eca.energy.transfer` per byte), so every guard
depends on values, never on timing. The outcome's energy evidence uses the
same term (request.py), so a run kept within its energy limit by the guards
is reported within it unless a component's reported proxy exceeds its model
(review C-F3). A resource missing from a cost model, or a model that is not
`kind = upper`, is +inf in that dimension (eca.engine 6: "A missing
resource is unknown"; only an upper model sizes a reserve), which no limited
dimension admits; so is the transfer term of an op outside the registry
(its output size has no a-priori bound). Measured wall time and the energy
PROXY are recorded beside the model cost; a measurement above its model is
a cost-model violation, reported, never used in a guard.

Engine steps may be COMPOSITE: several boundary calls (e.g. residual,
correction and update of one refinement iteration) whose cost upper bound is
the sum of their bounds and of which only one output is the candidate. Calls
name their inputs by reference (`INPUT(i)`, `BEST()`, `OUT(j, k)`, `LIT(v)`).

Delta accounting (C-SELECT, rule by rule):
1. a candidate is counted when received: `D += delta(cand)`, the joint delta
   of its bound as received (C7b for scope each), whatever happens to it next;
   a randomized check's delta is added when the check runs. Composite steps
   seeded by a probabilistic `best` count that bound's delta again (the
   output bound propagates it): an over-count, which is sound;
2. `D` is never reset or decreased (asserted after every transition);
3. `delta_commit = (D if the committed bound is probabilistic else 0) +
   sum of delta_defect over the verifier lineages the bound rests on`
   (each lineage once, section 1.3);
4. exhaustion: the engine-step guard above; whether a step "will be
   probabilistic" and its delta are predicted by THIS module from the
   descriptors (error-model family `empirical`: C7b of its per-element delta
   over the output elements; `gaussian-noise`: unpredictable, taken as 1;
   probabilistic inputs and a probabilistic `best` seed), never taken from
   the policy, which may only raise the prediction. An output whose delta
   exceeds the prediction is still counted in full and reported;
5. an uncertified fallback pays for its seed.

Runtime-checkable invariants, asserted after every transition
(`InvariantViolation`): I1 (R >= F(best), certification included), I1b
(S + R <= B), I2 (S <= B), I3 (best verified), I6 (REJECTED => S = 0), I7
(bookkeeping: reported delta == the delta recomputed from ghost facts that
only engine steps and checks write; MET => delta <= A; D monotone), I8
structure (S <= B; MET => committed bound at the requirement's sense and
minimum derivation). **I4 and I5 need the reference result** (true error <=
reported bound; the requirement truly holds): only tests with a reference can
check them (tests/test_coordinator_protocol.py, test_coordinator_e2e.py).

Prototype limits (labelled): every quantity is BA64 on the host's binary64;
the cost models of the registry's emulators are generous claimed bounds,
Python-time based; measured times are Python times around in-process calls;
the coordinator's own time, energy and memory are in no cost model
(spec section 3), so a measured elapsed time can exceed a deadline the
model kept (reported by `settle`, never hidden).

What is not the spec's (each in notes/friction-coordinator.md):
- the Rule 5.1 "self-establishing" check: a candidate whose bound, capped by
  the boundary at `cap(family, provenance)`, already meets the requirement
  becomes `best` through `check(SELF)` at zero cost and resting on no
  verifier lineage; the spec does not say how such a candidate is verified.
  The mechanism, not the policy, enforces its precondition (review C-F1):
  the candidate is output 0 of one call of the REQUEST's op on the
  request's inputs in order (the call record the coordinator wrote and the
  value's PROV agree; not a composite `as_op` step), its bound is at the
  requirement's sense and minimum derivation, and it meets the
  requirement's value predicates with delta_commit. `commit_met` re-checks
  the provenance part for a best established this way;
- several verifier lineages (open question 4): a record carries the set of
  lineages it rests on and delta_commit adds each once;
- engine failures (exceptions) are not modelled: the step's model cost stays
  charged and no candidate is received;
- a fallback certification (`FallbackPlan.cert`) that cannot be used (no
  verifier, an unknown verifier or check, or a lineage without
  delta_defect) is treated as no certifier at construction: F excludes it
  and the fallback commits its a-priori bound (review C-F4, `notes`).
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterable

from eca import energy
from eca.contracts import xf
from eca.contracts.descriptors import component_id, cost_bound, op_sizes
from eca.core import ba64
from eca.core.compose import c7b, joint_delta
from eca.core.etypes import ETYPES, wire_nbytes
from eca.core.value import Bound, Prov, Value, derivation_rank
from eca.engines.api import ExecContext

from .outcome import rebind

RESOURCES = ("time_ns", "energy_j", "memory_bytes")
INF = math.inf
PROB_FAMILIES = ("empirical", "gaussian-noise")
REPLAY_LEVEL = {"seed": "portable", "seed+version": "run-to-run", "log-required": "replayable", "none": "none"}
SEEDED = ("seed", "seed+version")

INIT, RUN, MET, UNMET, REJECTED = "INIT", "RUN", "MET", "UNMET", "REJECTED"


class ProtocolViolation(Exception):
    """A transition was requested whose guard does not hold. Nothing changed."""

    def __init__(self, transition: str, reason: str):
        super().__init__(f"{transition}: {reason}")
        self.transition = transition
        self.reason = reason


class InvariantViolation(AssertionError):
    """A runtime-checkable invariant failed after a transition: a bug in the
    mechanism or corrupted bookkeeping, never a policy mistake."""


# ------------------------------------------------------------------ BA64 --
def acc(a: float, b: float) -> float:
    """a + b rounded upward (BA64), exact when an operand is 0 (so adding a
    zero cost or a deterministic delta changes nothing)."""
    if b == 0.0:
        return float(a)
    if a == 0.0:
        return float(b)
    return float(ba64.add_up(a, b))


@dataclass(frozen=True)
class Vec:
    time_ns: float = 0.0
    energy_j: float = 0.0
    memory_bytes: float = 0.0

    @staticmethod
    def of(d: dict) -> "Vec":
        return Vec(*(float(d.get(r, 0.0)) for r in RESOURCES))

    @staticmethod
    def inf() -> "Vec":
        return Vec(INF, INF, INF)

    def __add__(self, o: "Vec") -> "Vec":
        return Vec(*(acc(getattr(self, r), getattr(o, r)) for r in RESOURCES))

    def le(self, o: "Vec") -> bool:
        return all(getattr(self, r) <= getattr(o, r) for r in RESOURCES)

    def lt_some(self, o: "Vec") -> bool:
        return any(getattr(self, r) < getattr(o, r) for r in RESOURCES)

    def exceeds(self, o: "Vec") -> list[str]:
        return [r for r in RESOURCES if not getattr(self, r) <= getattr(o, r)]

    def min(self, o: "Vec") -> "Vec":
        return Vec(*(min(getattr(self, r), getattr(o, r)) for r in RESOURCES))

    def is_zero(self) -> bool:
        return all(getattr(self, r) == 0.0 for r in RESOURCES)

    def as_dict(self) -> dict:
        return {r: getattr(self, r) for r in RESOURCES}


ZERO = Vec()


def model_cost(cost_model: dict | None, sizes: dict[str, int]) -> Vec:
    """BA64 upper bound of one execution from an eca.engine / eca.verifier
    cost model (vendored `cost_bound`); +inf in every dimension the model
    does not bound (missing resource, or kind != upper)."""
    if not cost_model:
        return Vec.inf()
    try:
        cb = cost_bound(cost_model, sizes)
    except KeyError:
        # A size variable the model uses is not among the op's registry size
        # variables (x- ops whose sizes depend on params, friction F-S2): the
        # model does not bound this execution, so it counts as unbounded.
        return Vec.inf()
    if not cb.get("usable_for_reserve"):
        return Vec.inf()
    return Vec(*(float(cb[r]) if r in cb else INF for r in RESOURCES))


# ------------------------------------------------------- transfer energy --
# The widest element any eca.xf draft.2 etype puts on the wire (bytes): the
# a-priori width of a value whose etype is not yet known (a candidate to be
# checked before it exists).
MAX_ETYPE_BYTES = max(e.size for e in ETYPES.values())


def port_elements(op: str, sizes: dict[str, int]) -> tuple[tuple[int, ...], tuple[int, ...]] | None:
    """Element counts of the op's input and output ports at `sizes`, from
    the operation registry's shapes (eca.engine section 4) [source]; None for
    an op outside the registry, whose output size has no a-priori bound."""
    try:
        if op in ("arith.add", "arith.mul"):
            n = int(sizes["n"])
            return (n, n), (n,)
        if op == "convert":
            n = int(sizes["n"])
            return (n,), (n,)
        if op == "linalg.matvec":
            m, n = int(sizes["m"]), int(sizes["n"])
            return (m * n, n), (m,)
        if op == "linalg.matmul":
            m, k, n = int(sizes["m"]), int(sizes["k"]), int(sizes["n"])
            return (m * k, k * n), (m * n,)
        if op == "linalg.solve":
            n = int(sizes["n"])
            return (n * n, n), (n,)
    except (KeyError, TypeError, ValueError):
        return None
    return None


def _port_bytes(reprs, count: int) -> int | None:
    """The widest declared etype's wire bytes for `count` elements; None if
    a port declares no etype or one outside eca.xf draft.2."""
    reprs = list(reprs or ())
    if not reprs or any(r not in ETYPES for r in reprs):
        return None
    return max(wire_nbytes(r, count) for r in reprs)


def call_transfer_bytes(entry: dict, op: str, sizes: dict[str, int]) -> float:
    """Payload bytes one engine call moves across its boundary, a priori:
    for every input and output port, its elements at `sizes` times the
    widest etype the port declares (eca.xf wire width; trit5 packed). The
    eca.xf encoding around the payload (headers, BOUND magnitudes, PROV,
    NOTEs, the prototype's JSON frames) is not in it: draft.2 gives no
    a-priori bound for it (friction F-C19). +inf for an op outside the
    registry or ports that do not match its shape."""
    pe = port_elements(op, sizes)
    if pe is None:
        return INF
    ins, outs = entry.get("inputs", []), entry.get("outputs", [])
    if len(ins) != len(pe[0]) or len(outs) != len(pe[1]):
        return INF
    total = 0                                   # integer bytes: exact
    for port, k in list(zip(ins, pe[0])) + list(zip(outs, pe[1])):
        b = _port_bytes(port.get("reprs"), k)
        if b is None:
            return INF
        total += b
    return float(total)


def check_transfer_bytes(op: str, sizes: dict[str, int], inputs: list[Value], candidate_etype: str | None,
                         extras: Iterable[Value | None] = ()) -> float:
    """Payload bytes one verifier check moves: the request's inputs (their
    etypes), the candidate to the verifier and the established value back
    (same REPR and DATA: the boundary refuses any other), and extra values.
    A candidate whose etype is not known yet counts at the widest etype
    (`MAX_ETYPE_BYTES`); an extra value that cannot be resolved a priori is
    +inf. Same exclusions as `call_transfer_bytes`."""
    pe = port_elements(op, sizes)
    if pe is None or len(pe[1]) != 1:
        return INF
    n = pe[1][0]
    total = 0                                   # integer bytes: exact
    for v in inputs:
        total += wire_nbytes(v.repr.etype, _count(v))
    total += 2 * (wire_nbytes(candidate_etype, n) if candidate_etype in ETYPES else MAX_ETYPE_BYTES * n)
    for v in extras:
        if v is None:
            return INF
        total += wire_nbytes(v.repr.etype, _count(v))
    return float(total)


def _count(v: Value) -> int:
    k = 1
    for d in v.repr.dims:
        k *= int(d)
    return k


def transfer_vec(nbytes: float) -> Vec:
    """The energy of moving `nbytes` across a boundary (eca.energy PROXY,
    BYTE_MOVED per byte, constants [unverified]); time and memory 0."""
    return Vec(0.0, energy.transfer(nbytes) if math.isfinite(nbytes) else INF, 0.0)


COORDINATOR_ID = component_id("coordinator")   # producer of composite-step results (F-H1)


# ------------------------------------------------------------------ plans --
@dataclass(frozen=True)
class Ref:
    """Where a call's input comes from: 'input' (request input `index`),
    'best' (the best verified value), 'out' (output `output` of call `index`
    of the same step), 'value' (a literal value the policy supplies)."""
    kind: str
    index: int = 0
    output: int = 0
    value: Value | None = field(default=None, compare=False)

    def __post_init__(self):
        if self.kind not in ("input", "best", "out", "value"):
            raise ValueError(f"unknown reference kind {self.kind!r}")
        if self.kind == "value" and self.value is None:
            raise ValueError("a literal reference needs a value")


def INPUT(i: int) -> Ref:
    return Ref("input", i)


def BEST() -> Ref:
    return Ref("best")


def OUT(call: int, output: int = 0) -> Ref:
    return Ref("out", call, output)


def LIT(v: Value) -> Ref:
    return Ref("value", value=v)


@dataclass
class CallPlan:
    """One boundary call. `sizes` are the op's size variables (eca.engine 4)
    the cost bound is evaluated at; the mechanism checks them against the
    actual inputs before the call."""
    engine: str
    op: str
    inputs: tuple[Ref, ...]
    params: dict = field(default_factory=dict)
    sizes: dict[str, int] | None = None


@dataclass
class StepPlan:
    """An engine step: one or more calls; output `candidate[1]` of call
    `candidate[0]` (default: the last call's first output) is the candidate.
    `delta`: a prediction the policy may give to RAISE the mechanism's own."""
    calls: list[CallPlan]
    candidate: tuple[int, int] = (-1, 0)
    delta: float = 0.0
    check_lineage: str | None = None
    label: str = ""
    # A composite step that computes, as a whole, registry operation `as_op`
    # on the request's inputs (e.g. one refinement iteration of linalg.solve).
    # The candidate is then labelled with that op, the request's inputs and
    # the coordinator as producer, its a-priori bound becomes `unknown` (the
    # constituent calls' bounds are about their own ops, not this one), and a
    # NOTE lists the calls. eca.xf draft.2 has no provenance for composite
    # results (friction F-H1). `producer_call` names the call whose engine is
    # treated as the algorithmic producer for independence (default: the
    # candidate's call).
    as_op: str | None = None
    producer_call: int | None = None


@dataclass
class CheckPlan:
    """`verifier` None: the Rule 5.1 self-establishing check (module
    docstring). Otherwise a verifier id, its method, and extra needs."""
    verifier: str | None
    method: str | None = None
    extra: dict[str, list[Ref]] = field(default_factory=dict)
    params: dict = field(default_factory=dict)
    label: str = ""


SELF = CheckPlan(None, "rule-5.1-cap", label="capped bound as received (eca.engine Rule 5.1)")


@dataclass
class FallbackPlan:
    """The fallback: `compute(seed_record) -> StepPlan`, then, when the
    result's bound is not at the requirement's sense and minimum derivation,
    the certification `cert` (C-CERT). `cert_needed` is the a-priori answer
    used to size the reserve; `cert` None with `cert_needed` means no usable
    certifier exists (the fallback then commits its a-priori bound, UNMET)."""
    compute: Callable[["Record"], StepPlan]
    cert: CheckPlan | None = None
    cert_needed: bool = False
    uses_seed: bool = False
    label: str = ""


# ---------------------------------------------------------------- records --
@dataclass(frozen=True)
class Record:
    """A value the protocol tracks, with the bookkeeping the coordinator keeps
    about its bound and, separately, the ghost facts I7 compares against.
    Ghosts (`gk`, `glineages`) are written only by engine steps and checks."""
    kind: str                         # 'inputs' | 'candidate' | 'verified'
    value: Value | None
    prob: bool = False                # bound rests on a probabilistic bound
    lineages: frozenset = frozenset() # verifier lineages it rests on
    verified: bool = False
    step: int = -1
    call: tuple[int, int] | None = None   # (call record index, output) that produced its data
    producer: str | None = None       # engine id
    established_by: str | None = None  # verifier id, 'rule-5.1', or None
    method: str | None = None
    verdict: str | None = None
    composite: bool = False           # produced by a composite step labelled `as_op`
    gk: bool = False
    glineages: frozenset = frozenset()
    uid: int = 0

    @property
    def is_inputs(self) -> bool:
        return self.kind == "inputs"


@dataclass
class CallRecord:
    """What the replay log needs about one engine call (replay.py)."""
    index: int
    step: int
    position: int
    engine: str
    version: str
    lineage: str
    op: str
    params: dict
    inputs: list[str]                 # digests, operand order
    literal_inputs: dict[str, Value]  # digest -> literal values the policy supplied
    seed: int | None
    device_time_ns: int
    request_id: str
    replay: str
    outputs: list[Value]
    fallback: bool = False


@dataclass
class Commit:
    record: Record
    delta: float                  # delta_commit (or delta_fb)
    selection: float              # its selection part (D or 0)
    defect: float                 # its delta_defect part
    ghost_delta: float
    via: str                      # 'commit_met' | 'fallback'
    certified: bool = False
    at_min: bool = True
    met: bool = False
    note: str = ""


@dataclass(frozen=True)
class Prediction:
    prob: bool
    delta: float
    lineages: frozenset
    gprob: bool          # the same, from ghost facts
    glineages: frozenset


@dataclass
class CheckOutcome:
    record: Record
    kept: bool
    verdict: str | None
    established: Value


# ============================================================== mechanism ==
class Mechanism:
    """One request's protocol state machine (see the module docstring).

    `executor`: eca.coordinator.executor.SessionExecutor (or a test double
    with the same methods). `judge`: eca.coordinator.outcome.Judge (meets,
    better, at_min). `defect`: {lineage: {'delta': float, 'justification': str}}."""

    def __init__(self, *, request_id: str, op: str, inputs: list[Value], limits: dict | Vec, A: float,
                 defect: dict[str, dict], fallback: FallbackPlan, executor, judge, on_unmet: str,
                 check_invariants: bool = True):
        self.request_id = request_id
        self.op = op
        self.inputs = list(inputs)
        self._B = limits if isinstance(limits, Vec) else Vec.of(limits)
        self._A = float(A)
        self.defect = {k: dict(v) for k, v in defect.items()}
        for lin, d in self.defect.items():
            if "delta" not in d or not str(d.get("justification", "")).strip():
                raise ValueError(f"delta_defect for lineage {lin!r} needs a delta and a justification "
                                 "(D-formal-31, formerly D31: no zero default)")
            if not 0.0 <= float(d["delta"]) <= 1.0:
                raise ValueError(f"delta_defect for lineage {lin!r} must be in [0, 1]")
        self.ex = executor
        self.judge = judge
        self.on_unmet = on_unmet
        self.check_invariants = check_invariants
        self.notes: list[str] = []
        if fallback.cert is not None:
            why = self.cert_unusable(fallback.cert)
            if why:
                # review C-F4: F must not reserve, and the fallback must not
                # call, a certifier the mechanism would refuse as a check
                self.notes.append(f"fallback certification {fallback.cert.verifier} {fallback.cert.method} not "
                                  f"used: {why}; the fallback commits its a-priori bound")
                fallback = replace(fallback, cert=None)
        self.fallback_plan = fallback
        self._self_memo: dict = {}
        self._uid = 0
        self._phase = INIT
        self._R = ZERO
        self._S = ZERO
        self._D = 0.0
        self._G = 0.0          # ghost: running sum of the delta of every probabilistic record received
        self._D_seen = 0.0
        self._G_seen = 0.0
        self._best = self._new(Record("inputs", None, verified=True))
        self._cand: Record | None = None
        self.commit: Commit | None = None
        self.trace: list[dict] = []
        self.refused: list[dict] = []
        self.calls: list[CallRecord] = []
        self.steps = 0
        self.cost_model_violations: list[dict] = []
        self.delta_prediction_violations: list[dict] = []
        self.failures: list[dict] = []
        self.checks: list[dict] = []
        self.rejected_fields: list[str] = []
        self.settled: dict | None = None
        self._F0 = self.F(self._best)

    # -------------------------------------------------- read-only state --
    def _ro(name):  # noqa: N805  (property factory)
        def get(self):
            return getattr(self, "_" + name)

        def put(self, value):
            raise ProtocolViolation("write " + name, f"{name} is protocol state; only transitions change it"
                                    + (" (C-SELECT rule 2: D is never reset)" if name == "D" else ""))
        return property(get, put)

    phase = _ro("phase")
    B = _ro("B")
    R = _ro("R")
    S = _ro("S")
    D = _ro("D")
    A = _ro("A")
    best = _ro("best")
    cand = _ro("cand")
    F0 = _ro("F0")
    del _ro

    def _new(self, rec: Record) -> Record:
        self._uid += 1
        return replace(rec, uid=self._uid)

    def snapshot(self) -> tuple:
        """Everything a refused transition must leave unchanged."""
        return (self._phase, self._R, self._S, self._D, self._G, self._best.uid,
                None if self._cand is None else self._cand.uid, len(self.trace), len(self.calls),
                None if self.commit is None else id(self.commit))

    # --------------------------------------------------------------- costs --
    def _sizes(self, call: CallPlan, values: list[Value] | None = None, best: Record | None = None) -> dict[str, int]:
        """The op's size variables for `call`; BEST refers to `best` (default
        the current best: F(seed) evaluates a plan against its seed)."""
        if call.sizes is not None:
            return dict(call.sizes)
        best = self._best if best is None else best
        if values is None:
            dims = []
            for r in call.inputs:
                if r.kind == "input":
                    dims.append(self.inputs[r.index].repr.dims)
                elif r.kind == "best" and best.value is not None:
                    dims.append(best.value.repr.dims)
                elif r.kind == "value":
                    dims.append(r.value.repr.dims)
                else:
                    raise ProtocolViolation("cost", "a call that reads another call's output must declare its sizes")
            return op_sizes(call.op, dims)
        return op_sizes(call.op, [v.repr.dims for v in values])

    def call_parts(self, call: CallPlan, best: Record | None = None) -> tuple[Vec, float]:
        """(the engine's cost-model bound, the payload bytes the call moves)."""
        entry = self.ex.engine_entry(call.engine, call.op)
        sizes = self._sizes(call, best=best)
        return model_cost(entry.get("cost_model"), sizes), call_transfer_bytes(entry, call.op, sizes)

    def call_cost(self, call: CallPlan, best: Record | None = None) -> Vec:
        """What one engine call is charged: its cost model plus the modelled
        energy of the payload it moves (review C-F3)."""
        model, nbytes = self.call_parts(call, best=best)
        return model + transfer_vec(nbytes)

    def step_cost(self, plan: StepPlan, best: Record | None = None) -> Vec:
        c = ZERO
        for call in plan.calls:
            c = c + self.call_cost(call, best=best)
        return c

    def check_parts(self, plan: CheckPlan, candidate: Value | None = None,
                    best: Record | None = None) -> tuple[Vec, float]:
        """(the verifier's cost-model bound, the payload bytes the check
        moves) for checking `candidate` (None: not known yet, counted at the
        widest etype); BEST references in `extra` read `best` (default the
        current best)."""
        entry = self.ex.check_entry(plan.verifier, self.op, plan.method)
        sizes = op_sizes(self.op, [v.repr.dims for v in self.inputs])
        best = self._best if best is None else best
        extras = []
        for refs in plan.extra.values():
            for r in refs:
                if r.kind == "input":
                    extras.append(self.inputs[r.index] if 0 <= r.index < len(self.inputs) else None)
                elif r.kind == "value":
                    extras.append(r.value)
                elif r.kind == "best":
                    extras.append(best.value)
                else:
                    extras.append(None)
        nbytes = check_transfer_bytes(self.op, sizes, self.inputs,
                                      None if candidate is None else candidate.repr.etype, extras)
        return model_cost(entry.get("cost_model"), sizes), nbytes

    def check_cost(self, plan: CheckPlan | None, candidate: Value | None = None, best: Record | None = None) -> Vec:
        """What a check is charged: its cost model plus the modelled energy
        of the payload it moves. Without `candidate` the pending candidate is
        used, if any, else the widest etype (an upper bound for planning and
        for F's certification term)."""
        if plan is None or plan.verifier is None:
            return ZERO
        if candidate is None and self._cand is not None and self._cand.value is not None:
            candidate = self._cand.value
        model, nbytes = self.check_parts(plan, candidate, best=best)
        return model + transfer_vec(nbytes)

    def F(self, seed: Record) -> Vec:
        """The fallback's cost upper bound seeded with `seed`: compute and,
        when needed a priori, certify (C-CERT). The certification's
        candidate is not known yet: its payload counts at the widest etype."""
        fb = self.fallback_plan
        if fb.compute is None:          # degenerate fallback: commit best as is
            return ZERO
        c = self.step_cost(fb.compute(seed), best=seed)
        if fb.cert_needed and fb.cert is not None:
            c = c + self._apriori_check_cost(fb.cert, seed)
        return c

    def _apriori_check_cost(self, plan: CheckPlan, best: Record) -> Vec:
        model, nbytes = self.check_parts(plan, None, best=best)
        return model + transfer_vec(nbytes)

    def spendable(self) -> Vec:
        """B - R - S per dimension (informative; guards use S + c + R <= B)."""
        return Vec(*(getattr(self._B, r) - getattr(self._R, r) - getattr(self._S, r) for r in RESOURCES))

    def fits(self, c: Vec) -> bool:
        return ((self._S + c) + self._R).le(self._B)

    # --------------------------------------------------------------- delta --
    def defect_of(self, lineages: Iterable[str]) -> float:
        d = 0.0
        for lin in sorted(set(lineages)):
            d = acc(d, float(self.defect[lin]["delta"]))
        return d

    def usable_lineage(self, lineage: str) -> bool:
        return lineage in self.defect

    def _predict(self, plan: StepPlan) -> "Prediction":
        """Will the candidate's bound be probabilistic, its predicted delta,
        and the lineages it rests on: from the descriptors and the inputs,
        never from the policy (whose `plan.delta` may only raise the delta of
        a step already predicted probabilistic). The same facts are also
        derived from the ghost fields, for I7.

        An engine whose error-model family is 'unknown' is predicted
        deterministic: draft.1 gives it no way to say that its outputs may
        carry prob.* bounds (friction F-A11). When one does, `_run_step`
        records a delta-prediction violation and raises D by what it
        received, so D can exceed A after the fact. That costs liveness, not
        soundness: the commit guard (I7: delta_commit <= A at MET) still
        holds, and a probabilistic record can no longer commit. Predicting
        such engines probabilistic with delta 1 instead would make every
        honest 'unknown' engine unusable whenever A < 1."""
        prob = gprob = False
        delta, lins, glins = 0.0, set(), set()
        for call in plan.calls:
            e = self.ex.engine_entry(call.engine, call.op)
            fam = e.get("error_model", {}).get("family")
            if fam in PROB_FAMILIES:
                prob = gprob = True
                delta = acc(delta, self._family_delta(e, call))
            for r in call.inputs:
                if r.kind == "best":
                    prob = prob or self._best.prob
                    gprob = gprob or self._best.gk
                    lins |= set(self._best.lineages)
                    glins |= set(self._best.glineages)
                elif r.kind in ("input", "value"):
                    v = self.inputs[r.index] if r.kind == "input" else r.value
                    if v.bound.is_probabilistic:
                        prob = gprob = True
                        delta = acc(delta, joint_delta(v.bound, v.repr.dims))
        if prob and plan.delta and plan.delta > delta:
            delta = float(plan.delta)
        return Prediction(prob, delta, frozenset(lins), gprob, frozenset(glins))

    def _family_delta(self, entry: dict, call: CallPlan) -> float:
        em = entry["error_model"]
        if em["family"] == "empirical":
            d = float(em.get("params", {}).get("delta", 1.0))
            n = _output_elements(call.op, self._sizes(call))
            return 1.0 if n is None else min(1.0, float(c7b(d, n)))
        return 1.0      # gaussian-noise states moments, not a failure probability (friction)

    def commit_delta(self, rec: Record) -> tuple[float, float, float]:
        """(delta_commit, selection part, delta_defect part) for a commit
        resting on `rec` (C-SELECT rule 3, section 1.3)."""
        sel = self._D if rec.prob else 0.0
        dd = self.defect_of(rec.lineages)
        return acc(sel, dd), sel, dd

    def _ghost_delta(self, gk: bool, glineages: frozenset) -> float:
        return acc(self._G if gk else 0.0, self.defect_of(glineages))

    # ------------------------------------------------------------- tracing --
    def _log(self, t: str, **detail) -> None:
        self.trace.append({"t": t, "phase": self._phase, "S": self._S.as_dict(), "R": self._R.as_dict(),
                           "D": self._D, "F_best": self.F(self._best).as_dict(), "best": self._best.uid,
                           **detail})

    def _refuse(self, t: str, reason: str):
        self.refused.append({"t": t, "reason": reason})
        raise ProtocolViolation(t, reason)

    def _audit(self) -> None:
        """Before any transition: bookkeeping that only transitions write must
        not have moved backwards since the last one (D and the ghost G never
        decrease, C-SELECT rule 2)."""
        if self.check_invariants and (self._D < self._D_seen or self._G < self._G_seen):
            raise InvariantViolation(f"I7 D decreased from {self._D_seen} to {self._D} (or the ghost G from "
                                     f"{self._G_seen} to {self._G}) outside a transition (C-SELECT rule 2)")

    def _need(self, t: str, phase: str | tuple) -> None:
        self._audit()
        phases = (phase,) if isinstance(phase, str) else phase
        if self._phase not in phases:
            self._refuse(t, f"phase {self._phase}, needs {' or '.join(phases)}")

    # ========================================================= transitions ==
    def admit(self) -> None:
        self._need("admit", INIT)
        if not self._F0.le(self._B):
            self._refuse("admit", f"F0 > B in {self._F0.exceeds(self._B)}")
        self._R = self._F0
        self._D = 0.0
        self._phase = RUN
        self._log("admit", F0=self._F0.as_dict())
        self._invariants()

    def reject(self, infeasible: Iterable[str] = ()) -> None:
        self._need("reject", INIT)
        infeasible = list(infeasible)
        over = self._F0.exceeds(self._B)
        if not over and not (self.on_unmet == "reject" and infeasible):
            self._refuse("reject", "F0 <= B and no unsatisfiable field under on_unmet = reject: admit instead")
        from eca.contracts.requirement import FIELD_OF
        self.rejected_fields = [FIELD_OF[r] for r in over] + [f for f in infeasible if f not in
                                                                [FIELD_OF[r] for r in over]]
        self._phase = REJECTED
        self._log("reject", F0=self._F0.as_dict(), over=over, infeasible=infeasible)
        self._invariants()

    # ------------------------------------------------------------- engine --
    def engine_step_enabled(self, plan: StepPlan) -> tuple[bool, str]:
        if self._phase != RUN:
            return False, f"phase {self._phase}"
        if self._cand is not None:
            return False, "a candidate is pending (check or discard it first)"
        try:
            self._validate_step(plan)
            c = self.step_cost(plan)
        except (KeyError, ValueError, ProtocolViolation) as e:
            return False, f"invalid plan: {e}"
        if not self.fits(c):
            return False, f"S + c + R > B in {((self._S + c) + self._R).exceeds(self._B)}"
        pr = self._predict(plan)
        if pr.prob:
            planned = set(pr.lineages) | ({plan.check_lineage} if plan.check_lineage else set())
            unknown = [x for x in planned if x not in self.defect]
            if unknown:
                return False, f"lineage(s) {unknown} have no delta_defect"
            need = acc(acc(self._D, pr.delta), self.defect_of(planned))
            if not need <= self._A:
                return False, f"exhaustion: D + delta(cand) + delta_defect = {need} > A = {self._A}"
        return True, ""

    def _validate_step(self, plan: StepPlan) -> None:
        if not plan.calls:
            raise ValueError("an engine step needs at least one call")
        for j, call in enumerate(plan.calls):
            self.ex.engine_entry(call.engine, call.op)
            for r in call.inputs:
                if r.kind == "input" and not 0 <= r.index < len(self.inputs):
                    raise ValueError(f"call {j}: input {r.index} does not exist")
                if r.kind == "out" and not 0 <= r.index < j:
                    raise ValueError(f"call {j}: reads call {r.index}, which does not run before it")
                if r.kind == "best" and self._best.is_inputs:
                    raise ValueError(f"call {j}: reads best, which is still the inputs (use INPUT refs)")
        ci, _ = plan.candidate
        if not -len(plan.calls) <= ci < len(plan.calls):
            raise ValueError("candidate call index out of range")

    def engine_step(self, plan: StepPlan) -> Record | None:
        self._audit()
        ok, why = self.engine_step_enabled(plan)
        if not ok:
            self._refuse("engine_step", why)
        pr = self._predict(plan)
        c = self.step_cost(plan)
        self._S = self._S + c                     # charged in full, before execution (failures keep it)
        self.steps += 1
        rec = self._run_step(plan, pr, fallback=False)
        self._cand = rec
        self._log("engine_step", label=plan.label, cost=c.as_dict(), predicted_prob=pr.prob,
                  predicted_delta=pr.delta, received=None if rec is None else
                  {"producer": rec.producer, "prob": rec.prob, "bound": rec.value.bound.kind,
                   "derivation": rec.value.bound.derivation})
        self._invariants()
        return rec

    def _resolve(self, r: Ref, outs: list[list[Value]]) -> Value:
        if r.kind == "input":
            return self.inputs[r.index]
        if r.kind == "best":
            return self._best.value
        if r.kind == "out":
            return outs[r.index][r.output]
        return r.value

    def _seed(self, step: int, j: int) -> int:
        h = hashlib.sha256(f"{self.request_id}|step {step}|call {j}".encode()).digest()
        return int.from_bytes(h[:8], "little") >> 1

    def _run_step(self, plan: StepPlan, pr: "Prediction", *, fallback: bool) -> Record | None:
        """Execute the calls; returns the candidate record (with ghosts) or
        None on failure. Counts delta(cand) in D and in the ghost G."""
        step = self.steps
        outs: list[list[Value]] = []
        t_dev = self._S.time_ns
        try:
            for j, call in enumerate(plan.calls):
                values = [self._resolve(r, outs) for r in call.inputs]
                declared = self._sizes(call)
                actual = op_sizes(call.op, [v.repr.dims for v in values])
                if declared != actual:
                    raise ValueError(f"call {j}: declared sizes {declared} but the inputs give {actual}")
                entry = self.ex.engine_entry(call.engine, call.op)
                mode = entry.get("replay", "none")
                seed = self._seed(step, j) if mode in SEEDED else None
                ctx = ExecContext(seed=seed, device_time_ns=int(t_dev) if math.isfinite(t_dev) else 0,
                                  request_id=self.request_id)
                rep, brec = self.ex.call(call.engine, call.op, values, dict(call.params), ctx, step=step, call=j)
                model, nbytes = self.call_parts(call)
                self._measure(brec, model, nbytes)
                h = self.ex.engine(call.engine)
                self.calls.append(CallRecord(
                    len(self.calls), step, j, call.engine, h.descriptor["implementation"]["version"],
                    h.descriptor["implementation"]["lineage"], call.op, dict(call.params),
                    [v.digest() for v in values],
                    {r.value.digest(): r.value for r in call.inputs if r.kind == "value"},
                    seed, ctx.device_time_ns, self.request_id, mode, list(rep.outputs), fallback))
                outs.append(list(rep.outputs))
                t_dev = acc(t_dev, model.time_ns) if math.isfinite(model.time_ns) else t_dev
        except Exception as e:                      # engine failure: not modelled by the spec
            self.failures.append({"step": step, "fallback": fallback, "error": f"{type(e).__name__}: {e}"})
            return None
        ci, co = plan.candidate
        ci = ci % len(plan.calls)
        v = outs[ci][co]
        own_prob = v.bound.is_probabilistic
        got = (joint_delta(v.bound, v.repr.dims) if own_prob else 0.0) or 0.0
        prob = own_prob or pr.prob
        delta = got if own_prob else (pr.delta if pr.prob else 0.0)
        if own_prob and not (pr.prob and got <= pr.delta):
            self.delta_prediction_violations.append({"step": step, "predicted_prob": pr.prob,
                                                     "predicted": pr.delta, "received": got})
        if prob:
            self._D = acc(self._D, delta)
        # ghosts: what was received, written only here and in _establish
        gk = own_prob or pr.gprob
        if gk:
            self._G = acc(self._G, delta)
        call_index = len(self.calls) - len(plan.calls) + ci
        producer = plan.calls[ci].engine
        if plan.as_op is not None:
            names = [f"{k}:{self.ex.engine(c.engine).descriptor['name']}:{c.op}" for k, c in enumerate(plan.calls)]
            # Re-deriving BOUND and PROV is a Rule 5.3 change (review X-XF-5):
            # the not-copy-safe children of the changed records and of the
            # VALUE are dropped (EVIDENCE, SEED, VERIFIED, unknown 0x..1), the
            # copy-safe ones (NOTEs, unknown 0x..3) are kept, and the unchanged
            # REPR's children are forwarded as they are (Rule 5.2). The
            # coordinator's note is appended to the surviving PROV notes.
            note = (f"composite step of the coordinator (v0-prototype; eca.xf has no composite provenance, "
                    f"friction F-H1): {'; '.join(names)}; candidate = output {co} of call {ci}")
            kept = xf.drop_not_copy_safe(v, changed={"bound", "prov"})
            prov = Prov("engine-output", producer=COORDINATOR_ID, op=plan.as_op,
                        inputs=tuple(x.digest() for x in self.inputs), notes=tuple(kept.prov.notes) + (note,))
            v = rebind(kept, Bound.unknown(), prov=prov)
            if plan.producer_call is not None:
                producer = plan.calls[plan.producer_call % len(plan.calls)].engine
        return self._new(Record("candidate", v, prob=prob, lineages=pr.lineages, verified=False, step=step,
                                call=(call_index, co), producer=producer, gk=gk,
                                glineages=pr.glineages, composite=plan.as_op is not None))

    def _measure(self, brec, model: Vec, transfer_bytes: float) -> None:
        """Record beside the measurement what was charged for it: the cost
        model (component only) and the modelled payload bytes, from which the
        outcome's energy evidence is computed by the same function the
        guards used (`transfer_vec`)."""
        brec.model = model.as_dict()
        brec.transfer_model_bytes = transfer_bytes
        if brec.total_ns > model.time_ns:
            self.cost_model_violations.append({"component": brec.component, "name": brec.name, "op": brec.op,
                                               "resource": "time_ns", "model": model.time_ns,
                                               "measured": brec.total_ns})
        if brec.energy_proxy_j > model.energy_j:
            self.cost_model_violations.append({"component": brec.component, "name": brec.name, "op": brec.op,
                                               "resource": "energy_j", "model": model.energy_j,
                                               "measured_proxy": brec.energy_proxy_j})

    # -------------------------------------------------------------- check --
    def check_enabled(self, plan: CheckPlan) -> tuple[bool, str]:
        if self._phase != RUN:
            return False, f"phase {self._phase}"
        if self._cand is None:
            return False, "no candidate to check"
        return self._check_ok(plan)

    def cert_unusable(self, plan: CheckPlan) -> str:
        """Why `plan` cannot establish a bound through a verifier ('' if it
        can): no verifier, an unknown verifier or check, or a lineage with no
        delta_defect (D31/F-D9)."""
        if plan.verifier is None:
            return "a certification needs a verifier (the Rule 5.1 self-establishing check certifies nothing)"
        try:
            self.ex.check_entry(plan.verifier, self.op, plan.method)
            lin = self.ex.verifier(plan.verifier).lineage
        except KeyError as e:
            return str(e)
        if lin not in self.defect:
            return f"verifier lineage {lin!r} has no delta_defect (D31/F-D9): unusable"
        return ""

    def _check_ok(self, plan: CheckPlan) -> tuple[bool, str]:
        if plan.verifier is not None:
            why = self.cert_unusable(plan)
            if why:
                return False, why
        else:
            ok, why = self.self_establishing(self._cand)
            if not ok:
                return False, f"check(SELF) refused: {why}"
        try:
            c = self.check_cost(plan)
        except KeyError as e:
            return False, str(e)
        if not self.fits(c):
            return False, f"S + c_v + R > B in {((self._S + c) + self._R).exceeds(self._B)} (checks are never paid from the reserve)"
        return True, ""

    # ------------------------------------------------- Rule 5.1 self check --
    def _self_provenance(self, rec: Record | None) -> tuple[bool, str]:
        """The provenance part of the self-establishing precondition (review
        C-F1): `rec` is output 0 of ONE call of the request's op on the
        request's inputs, in order. Both what the coordinator sent (its own
        call record) and what the value's PROV says must agree; a composite
        step (`as_op`) is never one call of the op."""
        if rec is None or rec.value is None:
            return False, "no candidate value"
        if rec.composite:
            return False, ("a composite step's candidate is not one call of the request op on the request "
                           "inputs (its bound is not established by Rule 5.1)")
        want = [v.digest() for v in self.inputs]
        if rec.call is None or not 0 <= rec.call[0] < len(self.calls):
            return False, "the candidate has no call record: not the request op applied to the request inputs"
        cr = self.calls[rec.call[0]]
        if cr.op != self.op or list(cr.inputs) != want or rec.call[1] != 0:
            return False, (f"the candidate is not the request op applied to the request inputs in order (call "
                           f"{cr.op!r} on {len(cr.inputs)} operand(s), output {rec.call[1]}; request "
                           f"{self.op!r} on {len(want)}): its bound is about another computation")
        p = rec.value.prov
        if p.op != self.op or tuple(p.inputs or ()) != tuple(want):
            return False, ("the candidate's PROV does not name the request op on the request inputs in order: "
                           "not the request op's result")
        return True, ""

    def self_establishing(self, rec: Record | None) -> tuple[bool, str]:
        """Is `rec` established by its own Rule 5.1-capped bound (check(SELF),
        friction F-C1)? The provenance condition above, the bound at the
        requirement's sense and minimum derivation (judge.at_min), and the
        requirement's value predicates met with delta_commit (judge.meets).
        Memoized per record and D (delta_commit depends on D)."""
        key = (None if rec is None else rec.uid, self._D)
        hit = self._self_memo.get(key)
        if hit is not None:
            return hit
        ok, why = self._self_provenance(rec)
        if ok and not self.judge.at_min(rec.value):
            ok, why = False, "its bound is not at the requirement's sense and minimum derivation"
        if ok:
            d, _, _ = self.commit_delta(rec)
            met, sat = self.judge.meets(rec, d)
            if not met:
                ok, why = False, f"its capped bound does not meet the requirement: unmet {sat.get('unmet')}"
        self._self_memo = {key: (ok, why)}
        return ok, why

    def check(self, plan: CheckPlan) -> CheckOutcome:
        self._audit()
        ok, why = self.check_enabled(plan)
        if not ok:
            self._refuse("check", why)
        cand = self._cand
        c = self.check_cost(plan, cand.value)
        self._S = self._S + c
        out = self._establish(cand, plan)
        kept = False
        if out is not None:
            rec, verdict, est = out
            # "If it is better than best, then best := cand", and (for a
            # fallback whose cost depends on its seed) only if the reserve
            # still covers the fallback from it, so that I1 keeps holding.
            kept = bool(self.judge.better(rec, self._best)) and self.F(rec).le(self._R)
            if kept:
                self._best = rec
        else:
            rec, verdict, est = cand, None, cand.value
        self._cand = None
        self.checks.append({"step": cand.step, "verifier": plan.verifier, "method": plan.method,
                            "verdict": verdict, "kept": kept, "cost": c.as_dict()})
        self._log("check", verifier=plan.verifier, method=plan.method, verdict=verdict, kept=kept,
                  cost=c.as_dict(), failed=out is None)
        self._invariants()
        return CheckOutcome(rec, kept, verdict, est)

    def _establish(self, cand: Record, plan: CheckPlan, *, step: int | None = None):
        """Run the check; returns (verified record, verdict, established
        value) or None if the verifier failed. Writes the ghosts."""
        if plan.verifier is None:
            rec = self._new(replace(cand, kind="verified", verified=True, established_by="rule-5.1",
                                    method=plan.method))
            return rec, None, cand.value
        model, nbytes = self.check_parts(plan, cand.value)
        try:
            extra = {k: [self._resolve(r, []) for r in refs] for k, refs in plan.extra.items()}
            rep, brec = self.ex.check(plan.verifier, self.op, cand.value, self.inputs, method=plan.method,
                                      extra=extra, params=dict(plan.params),
                                      step=cand.step if step is None else step)
        except Exception as e:
            self.failures.append({"check_of_step": cand.step, "verifier": plan.verifier,
                                  "error": f"{type(e).__name__}: {e}"})
            return None
        self._measure(brec, model, nbytes)
        est = rep.established
        lin = self.ex.verifier(plan.verifier).lineage
        prob = est.bound.is_probabilistic or any(v.bound.is_probabilistic for v in self.inputs)
        if prob:   # a randomized check (or probabilistic inputs): counted when it runs (C-SELECT rule 1)
            d = joint_delta(est.bound, est.repr.dims) if est.bound.is_probabilistic else 0.0
            for v in self.inputs:
                if v.bound.is_probabilistic:
                    d = acc(d, joint_delta(v.bound, v.repr.dims))
            d = 1.0 if d is None else d
            self._D = acc(self._D, d)
            self._G = acc(self._G, d)
        # the committed form: the candidate's data and engine provenance, the
        # bound the verifier established, and a VERIFIED record naming it
        val = rebind(cand.value, est.bound, prov=replace(cand.value.prov, verified=(plan.verifier, rep.verdict)))
        rec = self._new(Record("verified", val, prob=prob, lineages=frozenset({lin}), verified=True,
                               step=cand.step, call=cand.call, producer=cand.producer,
                               established_by=plan.verifier, method=rep.detail.get("method", plan.method),
                               verdict=rep.verdict, gk=prob, glineages=frozenset({lin})))
        return rec, rep.verdict, est

    def discard(self) -> None:
        self._audit()
        if self._cand is None:
            self._refuse("discard", "no candidate")
        self._cand = None
        self._log("discard")
        self._invariants()

    # ------------------------------------------------------------ release --
    def release(self, to: Vec | dict | None = None) -> None:
        self._need("release", RUN)
        fb = self.F(self._best)
        target = fb if to is None else (to if isinstance(to, Vec) else Vec.of(to))
        if not fb.le(target):
            self._refuse("release", f"to {target.as_dict()} is below F(best) {fb.as_dict()}: "
                                    "the reserve is released only against verified progress")
        if not target.lt_some(self._R):
            self._refuse("release", "F(best) is not below R in any dimension")
        self._R = self._R.min(target)
        self._log("release", to=target.as_dict())
        self._invariants()

    # ------------------------------------------------------------- commit --
    def can_commit(self) -> tuple[bool, str, float]:
        if self._phase != RUN:
            return False, f"phase {self._phase}", 0.0
        if self._best.is_inputs:
            return False, "best is still the inputs (no verified result)", 0.0
        if self._best.established_by == "rule-5.1":
            # review C-F1: a best that rests on its own capped bound must be
            # the request op's result on the request inputs
            ok, why = self._self_provenance(self._best)
            if not ok:
                return False, f"best was established by Rule 5.1 but {why}", 0.0
        d, _, _ = self.commit_delta(self._best)
        if not d <= self._A:
            return False, f"delta_commit {d} > A {self._A}", d
        met, sat = self.judge.meets(self._best, d)
        if not met:
            return False, f"best does not satisfy the requirement: unmet {sat.get('unmet')}", d
        return True, "", d

    def commit_met(self, record: Record | None = None) -> Commit:
        self._need("commit_met", RUN)
        if record is not None and record is not self._best:
            self._refuse("commit_met", "only the best verified record can be committed (I3, mutant commit-unverified)")
        ok, why, d = self.can_commit()
        if not ok:
            self._refuse("commit_met", why)
        _, sel, dd = self.commit_delta(self._best)
        g = self._ghost_delta(self._best.gk, self._best.glineages)
        self.commit = Commit(self._best, d, sel, dd, g, "commit_met", certified=self._best.established_by not in
                             (None, "rule-5.1"), at_min=bool(self.judge.at_min(self._best.value)), met=True)
        self._phase = MET
        self._R = ZERO
        self._cand = None
        self._log("commit_met", delta=d, selection=sel, defect=dd)
        self._invariants()
        return self.commit

    # ----------------------------------------------------------- fallback --
    def inputs_record(self) -> Record:
        return Record("inputs", None, verified=True)

    def fallback(self, seed: Record | None = None) -> Commit:
        self._need("fallback", RUN)
        if seed is None or seed is self._best:
            seed = self._best
        elif seed.is_inputs:
            seed = self.inputs_record()                 # canonical: nothing but "the inputs"
            if not self.F(seed).le(self._R):
                self._refuse("fallback", "seeding from the inputs needs F(inputs) <= R")
        else:
            self._refuse("fallback", "the fallback starts from the best verified state (or the inputs), "
                                     "never from an unverified candidate (mutant fallback-from-unverified)")
        fb = self.fallback_plan
        if fb.compute is None:
            return self._degenerate_fallback(seed)
        plan = fb.compute(seed)
        try:
            self._validate_step(plan)
            if seed.is_inputs and any(r.kind == "best" for c in plan.calls for r in c.inputs):
                raise ValueError("a fallback seeded from the inputs reads best")
        except (KeyError, ValueError) as e:
            self._refuse("fallback", f"invalid fallback plan: {e}")
        compute_cost = self.step_cost(plan)
        self._cand = None
        self.steps += 1
        pr = self._predict(plan)
        res = self._run_step(plan, pr, fallback=True)
        self._S = self._S + compute_cost            # paid from the reserve (R covers it: I1)
        if res is None:
            # the fallback's engine failed (not modelled): commit the best
            # verified result, if any, MET exactly when it meets the
            # requirement (as the degenerate fallback decides; review C-F5)
            note = "fallback engine failed"
            if self._best.is_inputs:
                self.commit = Commit(Record("inputs", None), 0.0, 0.0, 0.0, 0.0, "fallback", at_min=False,
                                     met=False, note=note + "; no result")
            else:
                final = self._best
                d, sel, dd = self.commit_delta(final)
                at_min = bool(self.judge.at_min(final.value))
                met = at_min and d <= self._A and self.judge.meets(final, d)[0]
                if met and final.established_by == "rule-5.1":
                    met = self._self_provenance(final)[0]
                self.commit = Commit(final, d, sel, dd, self._ghost_delta(final.gk, final.glineages), "fallback",
                                     certified=final.established_by not in (None, "rule-5.1"), at_min=at_min,
                                     met=bool(met), note=note + "; best verified result committed")
            return self._finish_fallback(compute_cost, seed)
        at_min = bool(self.judge.at_min(res.value))
        certified, note, charged, final = False, "", compute_cost, res
        if not at_min:
            unusable = "" if fb.cert is None else self.cert_unusable(fb.cert)
            cert_cost = ZERO if fb.cert is None or unusable else self.check_cost(fb.cert, res.value)
            if fb.cert is None:
                note = ("no usable certifier at the requirement's sense and minimum derivation; "
                        "a-priori bound committed")
            elif unusable:
                # review C-F4: never call a certifier the check guard would refuse
                note = f"certifier not usable ({unusable}); a-priori bound committed"
            elif not (self._S + cert_cost).le(self._B):
                note = "certification does not fit (it was not reserved); a-priori bound committed"
            else:
                self._S = self._S + cert_cost      # C-CERT: certification is paid from the reserve
                charged = compute_cost + cert_cost
                out = self._establish(res, fb.cert, step=res.step)
                if out is None:
                    note = "certification failed; a-priori bound committed"
                else:
                    final, certified = out[0], True
                    at_min = bool(self.judge.at_min(final.value))
        if certified:
            # rests only on the certifying lineage (and is probabilistic only if the check is)
            prob_b, lin_b, prob_g, lin_g = final.prob, final.lineages, final.gk, final.glineages
            rec = final
        else:
            # C-SELECT rule 5: an uncertified fallback rests on whatever its seed rests on
            s_prob, s_lin = (False, frozenset()) if seed.is_inputs else (seed.prob, seed.lineages)
            s_gk, s_glin = (False, frozenset()) if seed.is_inputs else (seed.gk, seed.glineages)
            prob_b, lin_b = res.prob or s_prob, frozenset(res.lineages) | s_lin
            prob_g, lin_g = res.gk or s_gk, frozenset(res.glineages) | s_glin
            rec = replace(res, established_by="rule-5.1", method=SELF.method)
        rec = self._new(replace(rec, kind="verified", verified=True, prob=prob_b, lineages=lin_b,
                                gk=prob_g, glineages=lin_g))
        sel = self._D if prob_b else 0.0
        dd = self.defect_of(lin_b)
        d = acc(sel, dd)
        met = False
        if at_min and d <= self._A:
            met, _ = self.judge.meets(rec, d)
        self.commit = Commit(rec, d, sel, dd, self._ghost_delta(prob_g, lin_g), "fallback", certified=certified,
                             at_min=at_min, met=bool(met), note=note)
        return self._finish_fallback(charged, seed)

    def _degenerate_fallback(self, seed: Record) -> Commit:
        """No engine can serve as the fallback (no plan to reserve for, F = 0):
        commit the best verified result as is, with its honest bound, or no
        result. Not in the spec (friction): it keeps "no request stranded"."""
        self._cand = None
        if self._best.is_inputs:
            self.commit = Commit(Record("inputs", None), 0.0, 0.0, 0.0, 0.0, "fallback", at_min=False, met=False,
                                 note="no fallback engine and no verified result: nothing to commit")
        else:
            rec = self._best
            d, sel, dd = self.commit_delta(rec)
            at_min = bool(self.judge.at_min(rec.value))
            met = at_min and d <= self._A and self.judge.meets(rec, d)[0]
            if met and rec.established_by == "rule-5.1":
                met = self._self_provenance(rec)[0]
            self.commit = Commit(rec, d, sel, dd, self._ghost_delta(rec.gk, rec.glineages), "fallback",
                                 certified=rec.established_by not in (None, "rule-5.1"),
                                 at_min=at_min, met=bool(met), note="no fallback engine: best verified committed")
        return self._finish_fallback(ZERO, seed)

    def _finish_fallback(self, charged: Vec, seed: Record) -> Commit:
        self._phase = MET if self.commit.met else UNMET
        self._R = ZERO
        self._log("fallback", seed="inputs" if seed.is_inputs else f"best#{seed.uid}",
                  charged=charged.as_dict(), certified=self.commit.certified, delta=self.commit.delta,
                  met=self.commit.met, note=self.commit.note)
        self._invariants()
        return self.commit

    # -------------------------------------------------------------- settle --
    def settle(self, status: str, unmet: list[str], reason: str) -> None:
        """Reporting correction, not a protocol transition: the final outcome
        document is judged with the final resource evidence: the MEASURED
        elapsed time (it includes coordinator overhead no cost model covers)
        and the energy proxy (what the guards charged, plus any component's
        reported proxy above its cost model). If it fails a resource
        predicate the protocol's MET (judged on the model) becomes UNMET, and
        the run says why (`reason`, per failing field)."""
        if self._phase == MET and status == "unmet":
            self._phase = UNMET
            self.settled = {"from": MET, "to": UNMET, "unmet": list(unmet), "reason": reason}
            self.trace.append({"t": "settle", "phase": UNMET, "unmet": list(unmet), "reason": reason})

    # ---------------------------------------------------------- invariants --
    def _invariants(self) -> None:
        if not self.check_invariants:
            return
        bad = []
        if not self._S.le(self._B):
            bad.append(f"I2 S <= B: S {self._S.as_dict()} B {self._B.as_dict()}")
        if self._D < self._D_seen:
            bad.append(f"I7 D decreased from {self._D_seen} to {self._D} (C-SELECT rule 2)")
        if self._G < self._G_seen:
            bad.append(f"I7 ghost G decreased from {self._G_seen} to {self._G}")
        self._D_seen = max(self._D_seen, self._D)
        self._G_seen = max(self._G_seen, self._G)
        if self._phase == RUN:
            fb = self.F(self._best)
            if not fb.le(self._R):
                bad.append(f"I1 R >= F(best): R {self._R.as_dict()} F {fb.as_dict()}")
            if not (self._S + self._R).le(self._B):
                bad.append("I1b S + R <= B")
            if not self._best.verified:
                bad.append("I3 best is verified")
        if self._phase == REJECTED and not self._S.is_zero():
            bad.append("I6 REJECTED => S = 0")
        if self._phase in (MET, UNMET) and self.commit is not None and self.commit.record.value is not None:
            c = self.commit
            if c.delta != c.ghost_delta:
                bad.append(f"I7 reported delta {c.delta} != ghost delta {c.ghost_delta}")
            if self._phase == MET and not c.delta <= self._A:
                bad.append(f"I7 MET with delta {c.delta} > A {self._A}")
            if self._phase == MET and not c.at_min:
                bad.append("I8 MET with a bound below the requirement's sense or minimum derivation")
        if bad:
            raise InvariantViolation("; ".join(bad))


def _output_elements(op: str, sizes: dict[str, int]) -> int | None:
    if op in ("arith.add", "arith.mul", "convert"):
        return int(sizes["n"])
    if op == "linalg.matvec":
        return int(sizes["m"])
    if op == "linalg.matmul":
        return int(sizes["m"]) * int(sizes["n"])
    if op == "linalg.solve":
        return int(sizes["n"])
    return None


def determinism_level(modes: Iterable[str]) -> str:
    order = ("none", "replayable", "run-to-run", "portable")
    lv = "portable"
    for m in modes:
        x = REPLAY_LEVEL.get(m, "none")
        if order.index(x) < order.index(lv):
            lv = x
    return lv


__all__ = ["ProtocolViolation", "InvariantViolation", "Mechanism", "Vec", "Ref", "INPUT", "BEST", "OUT", "LIT",
           "CallPlan", "StepPlan", "CheckPlan", "FallbackPlan", "SELF", "Record", "Commit", "CallRecord",
           "model_cost", "acc", "determinism_level", "RESOURCES", "INIT", "RUN", "MET", "UNMET", "REJECTED",
           "port_elements", "call_transfer_bytes", "check_transfer_bytes", "transfer_vec", "MAX_ETYPE_BYTES"]
