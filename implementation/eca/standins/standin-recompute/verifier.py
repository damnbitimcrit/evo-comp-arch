"""STAND-IN verifier `STANDIN-recompute`: method `exact-recompute`
(eca.verifier 1.0.0-draft.1 section 4) for arith.add, arith.mul,
linalg.matvec, linalg.matmul and convert. README.md in this directory says
why it exists, who wrote it, and what its independence is (derived, never
declared).

What it establishes, for a candidate y_hat of op f on inputs x_hat:

1. **Local statement, certified.** For every element i, a binary64 number
   eps_i >= |y_hat_i - f(val(x_hat))_i|, where val is the exact real each
   input denotes (eca.xf 6: float etypes exactly; integer and trit5 etypes
   exactly; AFFINE as the exact product scale * q). Two paths:
   - **exact** (default): every input element and every candidate element
     is decomposed exactly as M * 2^E (M a Python integer), the operation's
     result is summed exactly in Python integer arithmetic at a common
     exponent, the difference to the candidate is exact, and eps_i is its
     magnitude rounded UP to binary64 (`ru`). The only rounding in the
     whole check is that last one, upward, so eps_i is the least binary64
     number >= the true local error.
   - **interval** (only above `config.exact_max_terms` terms, and only for
     inputs that are exactly binary64 numbers): directed-rounding interval
     evaluation in BA64 (`ba64.add_down/add_up/mul_down/mul_up` for
     elementwise ops, compose's canonical directed matrix products for
     matvec/matmul) gives lo_i <= f_i <= hi_i, and
     eps_i = max(up(y_hat_i - lo_i), up(hi_i - y_hat_i)). Sound, but looser
     by the enclosure's width (about the size of an ieee-rn local error), so
     correct results can fail a tight claim there: a false alarm, never a
     false pass.
   A non-finite input element makes every output element that depends on
   it +inf; a non-finite candidate element gets +inf (Rule 1.4).

2. **End-to-end statement.** eps is passed as a `certified` LocalError to
   `compose.propagate` together with the inputs' own bounds (R-ADD, R-MUL,
   R-MATVEC, R-MATVEC per column, R-CONVERT), at element granularity, norm
   max. Its derivation is min(certified, the inputs' derivations) (Rule 4.1):
   with exact program inputs it is `certified`; with `claimed` input bounds
   it is `claimed`; with an `unknown` input bound it is `unknown`. The
   producer's claim about the candidate is never used to build it.

Verdict: `pass` iff `compose.implies(established, candidate.bound, candidate)`
(uncertainty section 5, conservative), else `fail` (which includes "could not
tell"). When the check cannot run (wrong arity or shapes, an unsupported op,
inputs too large for the exact path and not exactly binary64 for the interval
path), the established bound is `unknown`, the verdict `fail`, and
`detail['reason']` says why: it never fails silently.

PROTOTYPE LIMITS (labelled): the exact path is Python-integer arithmetic over
NumPy object arrays, about 0.2-1 us per term on this host, far slower than the
operation it checks (the method's cost order equals the op's, eca.verifier 4:
"not cheap"); the interval path runs at Python/NumPy speed; energy is the
eca/energy.py PROXY with an [unverified] per-term multiplier. It runs in the
same process, on the same NumPy, with the same eca code (ba64, compose, value,
etypes) as every engine it checks: its independence is derived by
eca/verifiers/independence.py and comes out "not independent" under the
governance default fault model.
"""
from __future__ import annotations

import copy
import math
import time

import numpy as np

from eca import energy
from eca.contracts import descriptors as D
from eca.core import ba64, compose
from eca.core.compose import Inapplicable, LocalError, implies, propagate
from eca.core.etypes import ETYPES, storage_to_f64
from eca.core.value import Bound, Prov, Value, granule_index
from eca.engines.api import Usage
from eca.verifiers.api import CheckRequest, CheckResult, Verifier

NAME = "STANDIN-recompute"
COMPONENT = "standin-recompute"
METHOD = "exact-recompute"
OPS = ("arith.add", "arith.mul", "linalg.matvec", "linalg.matmul", "convert")
ARITY = {"arith.add": 2, "arith.mul": 2, "linalg.matvec": 2, "linalg.matmul": 2, "convert": 1}
INF = math.inf
EXACT_MAX_TERMS = 1 << 22          # above this many terms: the interval path (config.exact_max_terms)
CHUNK_TERMS = 1 << 14              # object-array terms held at once by the exact path


class CheckRefused(ValueError):
    """The check cannot run on this request; the reason goes to detail['reason']."""


# =============================================================== descriptor --
def _poly(*terms) -> dict:
    return {"terms": [{"coef": float(c), "pow": dict(p)} for c, p in terms]}


def _up(c: float) -> float:
    return math.nextafter(float(c), math.inf)


# PROXY energy per exact term: one 106-bit product of two 53-bit integers
# (four limb products) and one aligned multiword addition, counted as
# 4 binary64 multiplies and 8 binary64 adds [reasoned; the multiplier is not
# measured: unverified]. The interval path uses fewer operations per term.
_E_MUL, _E_ADD = energy.DIGITAL["f64"]
E_TERM = 4 * _E_MUL + 8 * _E_ADD

# Time (ns) and memory (bytes): DELIBERATELY GENEROUS, UNCALIBRATED upper
# bounds (provenance 'claimed'), roughly 10x the largest times and several
# times the peak memory observed on this host (README "Cost model"). A term is
# one product (matvec/matmul) or one element (add/mul/convert). Elementwise
# ops have <= 3 exact terms per element; the per-element coefficient covers it.
TIME = {
    "elementwise": ((5e7, {}), (1e4, {"n": 1})),
    "linalg.matvec": ((5e7, {}), (5e4, {"m": 1}), (1e4, {"n": 1}), (2e3, {"m": 1, "n": 1})),
    "linalg.matmul": ((5e7, {}), (5e4, {"k": 1}), (5e4, {"m": 1, "n": 1}), (2e3, {"k": 1, "m": 1, "n": 1})),
}
MEMORY = {
    # exact parts of every input and candidate element (object arrays of
    # Python ints), plus one chunk of shifted big-integer terms
    # (CHUNK_TERMS x at most ~700 bytes for the widest exponent spread)
    "elementwise": ((5e7, {}), (2048, {"n": 1})),
    "linalg.matvec": ((5e7, {}), (512, {"m": 1}), (512, {"n": 1}), (256, {"m": 1, "n": 1})),
    "linalg.matmul": ((5e7, {}), (256, {"k": 1, "m": 1}), (256, {"k": 1, "n": 1}), (512, {"m": 1, "n": 1})),
}


def _cost(op: str) -> dict:
    key = op if op in TIME else "elementwise"
    if op == "linalg.matvec":
        e = _poly((_up(E_TERM), {"m": 1, "n": 1}))
    elif op == "linalg.matmul":
        e = _poly((_up(E_TERM), {"k": 1, "m": 1, "n": 1}))
    else:
        e = _poly((_up(3 * E_TERM), {"n": 1}))
    return {"time_ns": _poly(*TIME[key]), "energy_j": e, "memory_bytes": _poly(*MEMORY[key]),
            "kind": "upper", "provenance": "claimed"}


def build_descriptor() -> dict:
    """The eca.verifier 1.0.0-draft.1 descriptor; descriptor.json is this
    function's output (tests/test_standins.py checks that they agree)."""
    checks = [{"op": op,
               "certifies": {"sense": "forward", "kind": "abs", "norm": "max", "gran": "element"},
               "derivation": "certified", "method": METHOD,
               # The exact path does no rounding but the final one (upward, to
               # binary64); the interval path computes in binary64. draft.1
               # cannot state u = 0 (friction-digital64.md F-D2), so the
               # binary64 of both is stated.
               "precision": {"etype": "f64", "u": 2.0 ** -53},
               "needs": ["inputs"], "cost_model": _cost(op)} for op in OPS]
    return {
        "contract": "eca.verifier", "version": dict(D.VERIFIER_VERSION),
        "id": D.component_id(COMPONENT), "name": NAME,
        "implementation": {"lineage": D.LINEAGE, "version": D.implementation_version()},
        "trust_domain": "local",
        "checks": checks,
        "advisory": {
            "stand-in": "STAND-IN for verifiers no other session provides yet; written by the proposer "
                        "(ref-impl), same lineage and process as the engines it checks. Its independence is "
                        "derived per fault model by eca/verifiers/independence.py, never declared.",
            "statement": "eps_i >= |y_i - f(val(inputs))_i| by exact integer arithmetic (rounded up once), "
                         "composed with the inputs' bounds by compose.propagate; derivation = min(certified, "
                         "inputs' derivations)",
            "paths": "exact up to config exact_max_terms terms, else BA64 interval enclosure (sound, looser; "
                     "needs inputs that are exactly binary64)",
            "cost_models": "time_ns and memory_bytes: deliberately generous upper bounds for the Python "
                           "prototype, uncalibrated (provenance claimed); energy_j: " + energy.PROXY_LABEL
                           + " with an [unverified] per-term multiplier (4 multiplies + 8 adds)",
        },
    }


# ========================================================== exact numbers --
def _float_parts(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Finite binary64 array -> (M, E) with x = M * 2^E exactly: M int64 with
    |M| < 2^53, E int64. frexp gives x = m 2^e with m in [0.5, 1) (or 0), and
    m * 2^53 is an integer for every binary64 number, subnormals included."""
    m, e = np.frexp(np.asarray(x, dtype=np.float64))
    return (m * 2.0 ** 53).astype(np.int64), e.astype(np.int64) - 53


def exact_parts(v: Value) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(M, E, finite), each of shape dims: val(v)_i = M_i * 2^E_i exactly
    wherever finite_i (M: object array of Python ints, E: int64). Non-finite
    elements (and elements under a non-finite AFFINE scale) have M = 0."""
    dims = v.repr.dims
    et = ETYPES[v.repr.etype]
    if et.is_float:
        x = storage_to_f64(v.repr.etype, v.data)          # exact widening
        finite = np.isfinite(x)
        M64, E = _float_parts(np.where(finite, x, 0.0))
        M = M64.astype(object)
    else:
        M = np.asarray(v.data).astype(object)               # Python ints: exact for every integer etype
        E = np.zeros(dims, dtype=np.int64)
        finite = np.ones(dims, dtype=bool)
    a = v.repr.affine
    if a is not None:
        g = granule_index(a.gran, dims, a.block).reshape(dims)
        s = a.scales[g]
        sf = np.isfinite(s)
        Ms, Es = _float_parts(np.where(sf, s, 0.0))
        M = M * Ms.astype(object)
        E = E + Es
        finite = finite & sf
        M = np.where(finite, M, 0)
    return np.asarray(M, dtype=object).reshape(dims), np.asarray(E, dtype=np.int64).reshape(dims), finite.reshape(dims)


def ru(N: int, E: int) -> float:
    """RU(N * 2^E) for an integer N >= 0: the least binary64 number >= it
    (+inf beyond the largest finite). Exact: no binary64 operation rounds
    before the final, upward choice."""
    if N == 0:
        return 0.0
    top = N.bit_length() - 1 + E                       # exponent of the leading bit
    if top > 1023:
        return INF
    q = max(top, -1022) - 52                           # exponent of the ulp at this magnitude
    s = q - E
    if s > 0:
        Nq = -((-N) >> s)                              # ceil(N / 2^s) <= 2^53
        try:
            return math.ldexp(float(Nq), q)            # float(Nq) exact; result on the grid
        except OverflowError:
            return INF
    return math.ldexp(float(N), E)                     # N < 2^53 and N * 2^E is on the grid: exact


def _ru_abs(D: np.ndarray, E0: np.ndarray) -> np.ndarray:
    flatD = D.reshape(-1).tolist()
    flatE = E0.reshape(-1).tolist()
    return np.array([ru(abs(int(d)), int(e)) for d, e in zip(flatD, flatE)], dtype=np.float64).reshape(D.shape)


def _shift(M: np.ndarray, k: np.ndarray) -> np.ndarray:
    """M * 2^k elementwise for object-int M and int64 k >= 0."""
    return np.left_shift(M, np.asarray(k, dtype=np.int64).astype(object))


def _diff_elementwise(cand, terms) -> np.ndarray:
    """eps = RU(|y - sum_t term_t|) elementwise; cand and each term are (M, E)."""
    My, Ey = cand
    E0 = Ey.copy()
    for _, Et in terms:
        E0 = np.minimum(E0, Et)
    D = _shift(My, Ey - E0)
    for Mt, Et in terms:
        D = D - _shift(Mt, Et - E0)
    return _ru_abs(np.asarray(D, dtype=object), E0)


def _diff_rows(MA, EA, Mx, Ex, My, Ey) -> np.ndarray:
    """eps_i = RU(|y_i - sum_j A_ij x_j|) for every row i, exactly; rows in
    chunks of about CHUNK_TERMS terms."""
    m, n = MA.shape
    out = np.empty(m, dtype=np.float64)
    if n == 0:
        return _diff_elementwise((My, Ey), [])
    rows = max(1, CHUNK_TERMS // n)
    Mxr = Mx.reshape(1, n)
    Exr = Ex.reshape(1, n)
    for r0 in range(0, m, rows):
        r1 = min(m, r0 + rows)
        TM = MA[r0:r1] * Mxr                           # exact products (Python ints)
        TE = EA[r0:r1] + Exr
        E0 = np.minimum(TE.min(axis=1), Ey[r0:r1])
        S = _shift(TM, TE - E0[:, None]).sum(axis=1)   # exact row sums at exponent E0
        D = _shift(My[r0:r1], Ey[r0:r1] - E0) - S
        out[r0:r1] = _ru_abs(np.asarray(D, dtype=object), E0)
    return out


def local_exact(op: str, cand: Value, inputs: list[Value]) -> np.ndarray:
    """The exact path: eps (float64, shape = candidate dims) with
    eps_i = RU(|val(y)_i - f(val(inputs))_i|), +inf where not defined."""
    My, Ey, fy = exact_parts(cand)
    parts = [exact_parts(v) for v in inputs]
    if op in ("arith.add", "arith.mul", "convert"):
        if op == "arith.add":
            (Ma, Ea, fa), (Mb, Eb, fb) = parts
            eps = _diff_elementwise((My, Ey), [(Ma, Ea), (Mb, Eb)])
            bad = ~(fa & fb)
        elif op == "arith.mul":
            (Ma, Ea, fa), (Mb, Eb, fb) = parts
            eps = _diff_elementwise((My, Ey), [(Ma * Mb, Ea + Eb)])
            bad = ~(fa & fb)
        else:
            (Mx, Ex, fx), = parts
            eps = _diff_elementwise((My, Ey), [(Mx, Ex)])
            bad = ~fx
        eps = np.asarray(eps, dtype=np.float64).reshape(cand.repr.dims)
    elif op == "linalg.matvec":
        (MA, EA, fA), (Mx, Ex, fx) = parts
        eps = _diff_rows(MA, EA, Mx, Ex, My, Ey)
        bad = ~fA.all(axis=1) | (not bool(fx.all()))
    else:  # linalg.matmul, column by column
        (MA, EA, fA), (MB, EB, fB) = parts
        m, n = cand.repr.dims
        eps = np.empty((m, n), dtype=np.float64)
        for j in range(n):
            eps[:, j] = _diff_rows(MA, EA, MB[:, j], EB[:, j], My[:, j], Ey[:, j])
        bad = ~fA.all(axis=1)[:, None] | ~fB.all(axis=0)[None, :]
    bad = np.broadcast_to(bad, eps.shape) | ~fy
    return np.where(bad, INF, eps)


# ========================================================= interval path --
def _exact_f64(v: Value) -> np.ndarray:
    """Binary64 array equal to val(v) element for element, or CheckRefused.
    AFFINE values (products scale * q) are refused rather than enclosed."""
    if v.repr.affine is not None:
        raise CheckRefused("the interval path needs inputs that are exactly binary64; AFFINE values are not "
                           "(raise config exact_max_terms to use the exact path)")
    try:
        return storage_to_f64(v.repr.etype, v.data)
    except OverflowError as e:
        raise CheckRefused(f"the interval path needs exactly binary64 inputs: {e}") from None


def _enclosure_eps(y: np.ndarray, lo, hi) -> np.ndarray:
    """max(up(y - lo), up(hi - y)) >= |y - f| for every f in [lo, hi]."""
    a = np.asarray(ba64.sub_up(y, lo), dtype=np.float64)
    b = np.asarray(ba64.sub_up(hi, y), dtype=np.float64)
    return np.maximum(a, b)                            # sub_up never returns NaN (NaN -> +inf)


def local_interval(op: str, cand: Value, inputs: list[Value]) -> np.ndarray:
    """The interval path (sound, looser): eps from a BA64 enclosure [lo, hi]
    of f(val(inputs)); +inf where an input element is not finite."""
    y = storage_to_f64(cand.repr.etype, cand.data) if cand.repr.affine is None else _exact_f64(cand)
    xs = [_exact_f64(v) for v in inputs]
    fin = [np.isfinite(x) for x in xs]
    xs = [np.where(f, x, 0.0) for x, f in zip(xs, fin)]
    with np.errstate(all="ignore"):
        if op == "arith.add":
            lo, hi = ba64.add_down(xs[0], xs[1]), ba64.add_up(xs[0], xs[1])
            bad = ~(fin[0] & fin[1])
        elif op == "arith.mul":
            lo, hi = ba64.mul_down(xs[0], xs[1]), ba64.mul_up(xs[0], xs[1])
            bad = ~(fin[0] & fin[1])
        elif op == "convert":
            lo = hi = xs[0]
            bad = ~fin[0]
        elif op == "linalg.matvec":
            # canonical directed row sums of directed products (Rule 7.1 item 3);
            # nextDown(RN(p)) <= p <= nextUp(RN(p)) holds for signed p as well
            lo = ba64.sum_down(ba64.mul_down(xs[0], xs[1][None, :]), axis=1) if xs[1].size else np.zeros(y.shape)
            hi = ba64.sum_up(ba64.mul_up(xs[0], xs[1][None, :]), axis=1) if xs[1].size else np.zeros(y.shape)
            bad = ~fin[0].all(axis=1) | (not bool(fin[1].all()))
        else:
            lo, hi = compose._matmul_down(xs[0], xs[1]), compose._matmul_up(xs[0], xs[1])
            bad = ~fin[0].all(axis=1)[:, None] | ~fin[1].all(axis=0)[None, :]
        eps = _enclosure_eps(y, np.asarray(lo, dtype=np.float64).reshape(y.shape),
                             np.asarray(hi, dtype=np.float64).reshape(y.shape))
    bad = np.broadcast_to(bad, eps.shape) | ~np.isfinite(y)
    return np.where(bad, INF, eps)


# =============================================================== checks --
def _check_shapes(op: str, cand: Value, inputs: list[Value]) -> int:
    """Validate arity and shapes; return the number of terms."""
    if op not in ARITY:
        raise CheckRefused(f"{NAME} has no check for {op}")
    if len(inputs) != ARITY[op]:
        raise CheckRefused(f"{op} takes {ARITY[op]} inputs, got {len(inputs)}")
    yd = cand.repr.dims
    d = [v.repr.dims for v in inputs]
    if op in ("arith.add", "arith.mul"):
        ok = d[0] == yd and d[1] == yd
        terms = cand.repr.count
    elif op == "convert":
        ok = d[0] == yd
        terms = cand.repr.count
    elif op == "linalg.matvec":
        ok = len(d[0]) == 2 and len(d[1]) == 1 and d[0][1] == d[1][0] and yd == (d[0][0],)
        terms = int(np.prod(d[0])) if ok else 0
    else:
        ok = len(d[0]) == 2 and len(d[1]) == 2 and d[0][1] == d[1][0] and yd == (d[0][0], d[1][1])
        terms = d[0][0] * d[0][1] * d[1][1] if ok else 0
    if not ok:
        raise CheckRefused(f"{op}: input shapes {d} do not give the candidate's shape {yd}")
    return int(terms)


class StandinRecomputeVerifier(Verifier):
    """Config (vehicle side): `exact_max_terms` (default 2^22): requests with
    more terms use the interval path."""

    @classmethod
    def describe(cls, base_descriptor: dict, config: dict) -> dict:
        d = copy.deepcopy(base_descriptor)
        d["implementation"]["version"] = D.implementation_version()
        return d

    def __init__(self, descriptor: dict, config: dict | None = None):
        super().__init__(descriptor, config)
        self.exact_max_terms = int(self.config.get("exact_max_terms", EXACT_MAX_TERMS))

    def _established(self, req: CheckRequest, bound: Bound) -> Value:
        """Same REPR and DATA as the candidate (so the same digest), the bound
        this verifier established, PROV verifier-output."""
        c = req.candidate
        prov = Prov("verifier-output", producer=self.id, op=req.op, inputs=tuple(v.digest() for v in req.inputs))
        return Value(c.repr, c.data, bound, prov)

    def check(self, req: CheckRequest) -> CheckResult:
        t0 = time.perf_counter_ns()
        detail: dict = {"method": METHOD, "op": req.op}
        terms = 0
        refused = False
        try:
            if req.method != METHOD:
                raise CheckRefused(f"method {req.method!r}: this verifier implements {METHOD!r} only")
            try:
                self.check_entry(req.op, METHOD)
            except KeyError as e:
                raise CheckRefused(str(e)) from None
            terms = _check_shapes(req.op, req.candidate, req.inputs)
            if terms <= self.exact_max_terms:
                path, eps = "exact", local_exact(req.op, req.candidate, req.inputs)
            else:
                path, eps = "interval", local_interval(req.op, req.candidate, req.inputs)
            try:
                y = req.candidate.denote()        # propagate reads only its shape and finiteness
            except OverflowError:                 # an i64/u64 element beyond 2^53: finite all the same
                y = np.zeros(req.candidate.repr.dims)
            try:
                bound = propagate(req.op, list(req.inputs), y, LocalError(eps, "certified"),
                                  out_gran="element", norm="max")
            except (Inapplicable, ValueError) as e:  # a malformed input bound
                raise CheckRefused(f"composition with the inputs' bounds failed: {e}") from None
            finite = eps[np.isfinite(eps)]
            detail.update(path=path, terms=terms,
                          local_max=float(finite.max()) if finite.size else None,
                          local_nonfinite=int(eps.size - finite.size),
                          inputs_exact=all(v.bound.kind == "exact" for v in req.inputs),
                          established_kind=bound.kind, established_derivation=bound.derivation)
        except CheckRefused as e:
            refused = True
            bound = Bound.unknown()
            detail["reason"] = str(e)
        established = self._established(req, bound)
        # 'fail' includes "could not tell" (eca.verifier 1): a refused check never passes.
        verdict = "pass" if (not refused and implies(bound, req.candidate.bound, req.candidate)) else "fail"
        detail["claimed_kind"] = req.candidate.bound.kind
        usage = Usage(wall_ns=time.perf_counter_ns() - t0,
                      energy_proxy_j=float(terms * (3 * E_TERM if req.op in ("arith.add", "arith.mul", "convert")
                                                    else E_TERM)),
                      bytes_in=int(req.candidate.data.nbytes + sum(v.data.nbytes for v in req.inputs)),
                      bytes_out=int(req.candidate.data.nbytes),
                      detail={"energy_model": energy.PROXY_LABEL + "; per-term multiplier [unverified]",
                              "terms": terms})
        return CheckResult(established, verdict, usage, detail)
