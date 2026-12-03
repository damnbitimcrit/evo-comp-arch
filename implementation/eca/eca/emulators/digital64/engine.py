"""FP64 digital engine: binary64 on the host CPU, a candidate fallback (the
coordinator chooses one per request from descriptors; FP64 is not an
architectural default, D-ref-impl-02 amendment 1). See README.md in this directory for the error-model derivations,
the cost and energy models and the prototype limits.

Operations (eca.engine 1.0.0-draft.1 operation registry):
- arith.add, arith.mul   elementwise, one binary64 operation per element.
- linalg.matvec          binary64 products summed left to right over the
  linalg.matmul          inner index (`canonical_matmul`: elementwise NumPy,
                         no BLAS, no FMA), so the bits depend only on the
                         inputs and NumPy (replay seed+version; review
                         EMU-3). The `ieee-rn` model covers any order.
- linalg.solve           this module's own LU with partial pivoting in
                         binary64 (`lu_factor`, vectorized per column) and
                         triangular solves (`lu_solve`), factorization cached
                         by A's digest. Error model `unknown`: the forward
                         error depends on the condition number, which the
                         engine does not certify (a verifier does).
- convert                binary64 (or any narrower float etype, widened
                         exactly) -> binary32 / binary16 / bfloat16, chosen by
                         params {'to': 'f32' | 'f16' | 'bf16'}, carried in that
                         etype. ieee-rn of the target with R-CONVERT's
                         overflow check (an element that overflowed gets +inf).

Every output's BOUND is computed in BA64 (eca.core.compose): the op's local
error (uncertainty 6.2, `ieee-rn` with u = 2^-53, eta = 2^-1075 entering as
2^-1074) composed with the inputs' own bounds by `compose.propagate`
(R-ADD, R-MUL, R-MATVEC, R-MATVEC per column, R-CONVERT), so inputs may be
non-exact. The bound's derivation is `cap(family, provenance)` of the
descriptor entry (eca.engine Rule 5.1): `claimed`, because the error model's
provenance is `claimed` until calibration records exist.

PROTOTYPE LIMITS (labelled): times are Python + NumPy times on this host,
dominated by interpreter dispatch for small sizes; the LU is O(n) Python
iterations of vectorized NumPy steps, not a blocked LAPACK factorization;
energy is the eca/energy.py PROXY (event counts x [unverified] constants),
not a measurement; matvec and matmul are O(k) Python iterations of
vectorized elementwise steps instead of BLAS (a vehicle cost of the fixed
order, not a property of binary64 engines: README "Replay").
"""
from __future__ import annotations

import copy
import math
import time
from collections import OrderedDict

import numpy as np

from eca import energy, formats
from eca.contracts import descriptors as D
from eca.core import compose
from eca.core.compose import LocalError, propagate
from eca.core.etypes import ETYPES, storage_to_f64
from eca.core.value import Bound, Prov, Repr, Value
from eca.engines.api import Call, Engine, Result, Usage

NAME = "digital64"
SUBSTRATE = "cpu"
FLOAT_IN = ["f64", "f32", "f16", "bf16"]        # all widen exactly to binary64
CONVERT_TO = ["f32", "f16", "bf16"]
U64 = 2.0 ** -53
ETA64_RU = math.nextafter(0.0, math.inf)       # RU(2^-1075) = 2^-1074 (uncertainty 7.1 item 5)


class InputRefused(ValueError):
    """The engine refuses an input it cannot compute on correctly (wrong
    etype, AFFINE, shape, a missing or unknown `to`). v0-prototype: eca.engine
    draft.1 defines no refusal message (friction-lowbit.md F-LB8)."""


# =============================================================== descriptor --
def _poly(*terms) -> dict:
    return {"terms": [{"coef": float(c), "pow": dict(p)} for c, p in terms]}


def _up(c: float) -> float:
    """A coefficient rounded up (cost polynomials are upper bounds)."""
    return math.nextafter(float(c), math.inf)


# Time coefficients (ns). DELIBERATELY GENEROUS, UNCALIBRATED upper bounds for
# this Python prototype (provenance 'claimed'): roughly 10x the largest times
# observed on this host at the sizes cost_probe.py lists (README "Cost
# models"), plus a 50 ms constant for a cold first call. Beyond those sizes
# the polynomials are extrapolations.
# Calibration against measurement-log records comes later; until then nothing
# may treat these as measured.
TIME = {
    "arith": ((5e7, {}), (1e3, {"n": 1})),
    "convert": ((5e7, {}), (2e3, {"n": 1})),
    "linalg.matvec": ((5e7, {}), (2e4, {"m": 1}), (1e5, {"n": 1}), (5e2, {"m": 1, "n": 1})),
    "linalg.matmul": ((5e7, {}), (2e5, {"k": 1}), (1e2, {"k": 1, "m": 1}), (1e2, {"k": 1, "n": 1}),
                      (1e2, {"m": 1, "n": 1}), (1e2, {"k": 1, "m": 1, "n": 1})),
    # cache miss: n Python iterations of vectorized steps, O(n^3) element work
    "linalg.solve": ((5e7, {}), (2e5, {"n": 1}), (2e2, {"n": 2}), (2e1, {"n": 3})),
}

E_MUL, E_ADD = energy.DIGITAL["f64"]


def _energy_poly(op: str) -> dict:
    """energy_j PROXY polynomials (eca/energy.py; constants [unverified])."""
    if op == "arith.add":
        return _poly((_up(E_ADD), {"n": 1}))
    if op == "arith.mul":
        return _poly((_up(E_MUL), {"n": 1}))
    if op == "convert":
        return _poly((_up(E_ADD), {"n": 1}))               # one rounding per element, add-class
    if op == "linalg.matvec":
        return _poly((_up(E_MUL + E_ADD), {"m": 1, "n": 1}))
    if op == "linalg.matmul":
        return _poly((_up(E_MUL + E_ADD), {"k": 1, "m": 1, "n": 1}))
    if op == "linalg.solve":
        # multiplies (divisions counted as multiplies) <= n^3/3 + n^2 and
        # adds <= n^3/3 + n^2/2 on a cache miss (solve_counts; README)
        return _poly((_up((E_MUL + E_ADD) / 3), {"n": 3}), (_up(E_MUL + E_ADD / 2), {"n": 2}))
    raise KeyError(op)


def _memory_poly(op: str) -> dict:
    """Peak memory of one execution in bytes: generous (several copies of every
    array the op touches, 8 bytes per element), claimed, not calibrated."""
    if op in ("arith.add", "arith.mul", "convert"):
        return _poly((1e6, {}), (512, {"n": 1}))
    if op == "linalg.matvec":
        return _poly((1e6, {}), (256, {"m": 1}), (256, {"n": 1}), (192, {"m": 1, "n": 1}))
    if op == "linalg.matmul":
        return _poly((1e6, {}), (128, {"k": 1, "m": 1}), (128, {"k": 1, "n": 1}), (256, {"m": 1, "n": 1}))
    if op == "linalg.solve":
        # A's working copy, the outer-product temporaries, exported L and U,
        # and the cache entry this call adds
        return _poly((1e6, {}), (256, {"n": 1}), (96, {"n": 2}))
    raise KeyError(op)


def _cost(op: str) -> dict:
    key = "arith" if op.startswith("arith.") else op
    return {"time_ns": _poly(*TIME[key]), "energy_j": _energy_poly(op),
            "memory_bytes": _memory_poly(op), "kind": "upper", "provenance": "claimed"}


def _ieee_rn(u: float, eta: float) -> dict:
    return {"family": "ieee-rn", "params": {"u": u, "eta": eta, "subnormals": "gradual"},
            "provenance": "claimed"}


def convert_model_params() -> tuple[float, float]:
    """(u, eta) for the single `convert` entry: the componentwise largest over
    the targets (bfloat16's u = 2^-8, binary16's eta = 2^-25), so that the one
    statement `u|y| + eta` holds whichever target params.to selects. The
    descriptor cannot make the error model depend on a parameter
    (friction-digital64.md F-D1); each output's attached bound uses its
    target's own, tighter constants."""
    u = max(formats.FORMATS[t].u for t in CONVERT_TO)
    eta = max(formats.FORMATS[t].eta for t in CONVERT_TO)
    return u, eta


def build_descriptor() -> dict:
    """The eca.engine 1.0.0-draft.1 descriptor. descriptor.json next to this
    module is this function's output (a test checks that they agree);
    `Digital64Engine.describe` refreshes implementation.version at load."""
    ops = []
    for op in ("arith.add", "arith.mul"):
        ops.append({"op": op, "inputs": [{"name": "a", "reprs": list(FLOAT_IN)}, {"name": "b", "reprs": list(FLOAT_IN)}],
                    "outputs": [{"name": "y", "reprs": ["f64"]}],
                    "error_model": _ieee_rn(U64, ETA64_RU), "cost_model": _cost(op), "replay": "seed+version"})
    ops.append({"op": "linalg.matvec", "inputs": [{"name": "A", "reprs": list(FLOAT_IN)}, {"name": "x", "reprs": list(FLOAT_IN)}],
                "outputs": [{"name": "y", "reprs": ["f64"]}],
                "error_model": _ieee_rn(U64, ETA64_RU), "cost_model": _cost("linalg.matvec"), "replay": "seed+version"})
    ops.append({"op": "linalg.matmul", "inputs": [{"name": "A", "reprs": list(FLOAT_IN)}, {"name": "B", "reprs": list(FLOAT_IN)}],
                "outputs": [{"name": "C", "reprs": ["f64"]}],
                "error_model": _ieee_rn(U64, ETA64_RU), "cost_model": _cost("linalg.matmul"), "replay": "seed+version"})
    ops.append({"op": "linalg.solve", "inputs": [{"name": "A", "reprs": list(FLOAT_IN)}, {"name": "b", "reprs": list(FLOAT_IN)}],
                "outputs": [{"name": "x", "reprs": ["f64"]}],
                "preconditions": ["square", "nonsingular"],
                "error_model": {"family": "unknown", "provenance": "claimed"},
                "cost_model": _cost("linalg.solve"), "replay": "seed+version",
                "verification_hooks": ["factorization-export", "deterministic-reexecution"]})
    cu, ceta = convert_model_params()
    ops.append({"op": "convert", "inputs": [{"name": "x", "reprs": list(FLOAT_IN)}],
                "outputs": [{"name": "y", "reprs": list(CONVERT_TO)}],
                "error_model": _ieee_rn(cu, ceta), "cost_model": _cost("convert"), "replay": "seed+version"})
    per_target = {t: {"u": formats.FORMATS[t].u, "eta": formats.FORMATS[t].eta} for t in CONVERT_TO}
    return {
        "contract": "eca.engine", "version": dict(D.ENGINE_VERSION),
        "id": D.component_id(NAME), "name": NAME,
        "implementation": {"lineage": D.LINEAGE, "version": D.implementation_version()},
        "substrate": SUBSTRATE, "trust_domain": "local",
        "contracts": copy.deepcopy(D.CONTRACTS_ENGINE),
        "operations": ops,
        "advisory": {
            "arithmetic": "IEEE 754 binary64, round to nearest even, gradual underflow (checked at start-up "
                          "by eca.core.ba64); matvec/matmul: each product rounded, then summed left to right "
                          "over the inner index (no BLAS, no FMA)",
            "eta": "binary64 eta = 2^-1075 is stated as RU(eta) = 2^-1074 (friction-lowbit.md F-LB7)",
            "convert": {"params": "{'to': 'f32' | 'f16' | 'bf16'} (required)",
                        "error_model": "the entry states the componentwise largest (u, eta) over the targets; "
                                       "each output's bound uses its target's own constants",
                        "per_target": per_target},
            "bound_gran": "params {'bound_gran': 'tensor' (default) | 'element'} selects the output bound's "
                          "granularity (norm max)",
            "linalg.solve": "LU with partial pivoting in binary64 and triangular solves. The cost model assumes a "
                            "factorization-cache miss (O(n^3)); a repeated A costs O(n^2) (eca.engine E-O1). "
                            "params {'export_factors': true} adds outputs L, U (f64) and perm (i32) with "
                            "(P A) = A[perm] = L U; their bound is unknown (friction-lowbit.md F-LB6)",
            "cost_models": "time_ns and memory_bytes: deliberately generous upper bounds for the Python "
                           "prototype, uncalibrated (provenance claimed; calibration comes later); "
                           "energy_j: " + energy.PROXY_LABEL,
            "replay": "seed+version: every op is computed in a fixed order from elementwise IEEE binary64 "
                      "operations (no BLAS), so the bits depend only on the inputs and the NumPy version named "
                      "in implementation.version, not on the host's BLAS kernel or thread count "
                      "(friction-digital64.md F-D3)",
        },
    }


# ================================================================ kernels --
# Pure functions on float64 arrays (no Values), so the numerics are testable
# on their own. The engine methods below wrap them.

def k_arith(op: str, xa: np.ndarray, xb: np.ndarray):
    """(y, lam) of arith.add / arith.mul in binary64 with the ieee-rn local
    error (uncertainty 6.2, gradual underflow): add u|y|, mul u|y| + eta;
    +inf where y is not finite (the model holds only without overflow, and a
    finite y shows there was none)."""
    with np.errstate(all="ignore"):
        y = xa + xb if op == "arith.add" else xa * xb
    lam = compose.local_add(y) if op == "arith.add" else compose.local_mul(y)
    lam = np.asarray(lam, dtype=np.float64).reshape(y.shape)
    return y, np.where(np.isfinite(y), lam, np.inf)


def canonical_matmul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """C = A B in binary64 in one fixed order: C[i, j] = ((p_0 + p_1) + p_2)
    + ... with p_k = RN(A[i, k] B[k, j]); no FMA, no reassociation.
    Elementwise NumPy ufuncs only (IEEE correctly rounded on every host),
    never BLAS: OpenBLAS's summation order depends on the dispatched kernel
    (OPENBLAS_CORETYPE) and the thread count, which implementation.version
    does not name (review EMU-3; friction F-D3). Column j equals the matvec
    of B[:, j] bit for bit; b may be 1-D (matvec). Prototype cost: k Python
    iterations of O(m p) vectorized work."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    vec = b.ndim == 1
    B = b[:, None] if vec else b
    m, k = a.shape
    p = B.shape[1]
    if k == 0:
        C = np.zeros((m, p))
        return C[:, 0] if vec else C
    At = np.ascontiguousarray(a.T)          # row l = column l of A
    Bc = np.ascontiguousarray(B)
    with np.errstate(all="ignore"):
        C = np.multiply(At[0][:, None], Bc[0][None, :])
        T = np.empty_like(C)
        for l in range(1, k):
            np.multiply(At[l][:, None], Bc[l][None, :], out=T)
            np.add(C, T, out=C)
    return C[:, 0] if vec else C


def k_matvec(xa: np.ndarray, xx: np.ndarray):
    """(y, lam): y = A x in binary64, products summed left to right
    (canonical_matmul); local error gamma_n |A||x| + n eta (1 + gamma_n)
    componentwise (any order, with or without FMA); +inf where y is not
    finite."""
    y = canonical_matmul(xa, xx)
    lam = np.asarray(compose.local_matvec(xa, xx), dtype=np.float64).reshape(y.shape)
    return y, np.where(np.isfinite(y), lam, np.inf)


def k_matmul(xa: np.ndarray, xb: np.ndarray):
    """As k_matvec, per column of B (eca.engine: matmul per column; column j
    is k_matvec(A, B[:, j]) bit for bit)."""
    C = canonical_matmul(xa, xb)
    lam = np.asarray(compose.local_matmul(xa, xb), dtype=np.float64).reshape(C.shape)
    return C, np.where(np.isfinite(C), lam, np.inf)


def k_convert(x: np.ndarray, to: str):
    """(r, lam, storage): RN-even of the exact binary64 values into `to`
    (eca.formats, one rounding from the exact value), R-CONVERT's local error
    u_t|r| + eta_t with the overflow check (+inf where |x| >= max_t + ulp_t/2
    or r is not finite), and the carrier storage of `to`."""
    r = formats.round_to(x, to)
    lam = np.asarray(compose.convert_local(x, r, compose.get_format(to)), dtype=np.float64).reshape(np.shape(x))
    return r, lam, formats.to_carrier(r, to)


def lu_factor(A: np.ndarray):
    """LU with partial pivoting in binary64, right-looking, vectorized per
    column: at step k the pivot is the first largest |entry| of column k on
    or below the diagonal, the multipliers are one division each, and the
    trailing block gets one product and one subtraction per entry (no FMA,
    elementwise NumPy only, so the result does not depend on BLAS: bit-for-bit
    reproducible for a given A).

    Returns (LU, perm, info): LU holds the unit-lower L below the diagonal and
    U on and above it; (P A) = A[perm] = L U. A zero pivot (its whole column
    below the diagonal is zero) skips that elimination step, as LAPACK's
    dgetrf does, and is reported in info['zero_pivot'] (U is then singular)."""
    LU = np.array(A, dtype=np.float64, copy=True)
    n = LU.shape[0]
    perm = np.arange(n)
    zero_pivot = False
    with np.errstate(all="ignore"):
        for k in range(n - 1):
            p = k + int(np.argmax(np.abs(LU[k:, k])))
            if p != k:
                LU[[k, p]] = LU[[p, k]]
                perm[[k, p]] = perm[[p, k]]
            piv = LU[k, k]
            if piv == 0:
                zero_pivot = True
                continue
            l = LU[k + 1:, k] / piv
            LU[k + 1:, k] = l
            LU[k + 1:, k + 1:] -= np.multiply.outer(l, LU[k, k + 1:])
        if n and LU[n - 1, n - 1] == 0:
            zero_pivot = True
    return LU, perm, {"zero_pivot": bool(zero_pivot)}


def lu_solve(LU: np.ndarray, perm: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Forward substitution with the unit-lower L, then back substitution
    with U, both column oriented and vectorized per column, in binary64."""
    y = np.array(b, dtype=np.float64)[perm]
    n = y.size
    with np.errstate(all="ignore"):
        for j in range(n - 1):
            y[j + 1:] -= LU[j + 1:, j] * y[j]
        for j in range(n - 1, -1, -1):
            y[j] = y[j] / LU[j, j]
            if j:
                y[:j] -= LU[:j, j] * y[j]
    return y


def solve_counts(n: int, cached: bool) -> tuple[int, int]:
    """(multiplies incl. divisions, adds) of one solve; the factorization's
    share only on a cache miss."""
    lu_m = n * (n - 1) // 2 + (n - 1) * n * (2 * n - 1) // 6
    lu_a = (n - 1) * n * (2 * n - 1) // 6
    tri_m = n * (n - 1) // 2 + n + n * (n - 1) // 2
    tri_a = n * (n - 1)
    return tri_m + (0 if cached else lu_m), tri_a + (0 if cached else lu_a)


# ================================================================= engine --
class Digital64Engine(Engine):
    """The FP64 digital engine. Config (vehicle side, not in the descriptor):
    `cache_entries` (LU cache size, default 8)."""

    CACHE_ENTRIES = 8

    @classmethod
    def describe(cls, base_descriptor: dict, config: dict) -> dict:
        """implementation.version names the runtime NumPy (replay
        seed+version depends on it), so it is filled in at load."""
        d = copy.deepcopy(base_descriptor)
        d["implementation"]["version"] = D.implementation_version()
        return d

    def __init__(self, descriptor: dict, config: dict | None = None):
        super().__init__(descriptor, config)
        self.cache_entries = int(self.config.get("cache_entries", self.CACHE_ENTRIES))
        self._lu_cache: OrderedDict[str, tuple] = OrderedDict()

    # ------------------------------------------------------------ helpers --
    def _cap(self, op: str) -> str:
        em = self.op_entry(op)["error_model"]
        return D.cap(em["family"], em["provenance"])

    def _check_inputs(self, call: Call, arity: int) -> None:
        entry = self.op_entry(call.op)
        if len(call.inputs) != arity:
            raise InputRefused(f"{call.op} takes {arity} inputs, got {len(call.inputs)}")
        for v, port in zip(call.inputs, entry["inputs"]):
            if v.repr.etype not in port["reprs"]:
                raise InputRefused(f"{call.op}: input {port['name']} must be one of {port['reprs']}, "
                                   f"got {v.repr.etype}")
            if v.repr.affine is not None:
                raise InputRefused(f"{call.op}: input {port['name']} carries AFFINE on a float etype")

    @staticmethod
    def _bound_opts(params: dict) -> dict:
        g = params.get("bound_gran", "tensor")
        if g not in ("tensor", "element"):
            raise InputRefused("params.bound_gran must be 'tensor' or 'element'")
        return {"out_gran": g, "norm": "max"}

    def _prov(self, call: Call) -> Prov:
        """PROV of every output. The engine is deterministic and uses no seed;
        a seed the coordinator chose (ExecContext) is recorded unchanged as
        8 little-endian bytes, as the engine API asks of replay seed+version ops."""
        seed = None
        if call.ctx.seed is not None:
            s = int(call.ctx.seed)
            if not 0 <= s < 2 ** 64:
                raise InputRefused(f"ctx.seed {s} is not an unsigned 64-bit integer")
            seed = s.to_bytes(8, "little")
        return Prov("engine-output", producer=self.id, op=call.op,
                    inputs=tuple(v.digest() for v in call.inputs), seed=seed)

    def _value(self, call: Call, etype: str, data: np.ndarray, lam: np.ndarray | None, *,
               bound: Bound | None = None) -> Value:
        data = np.ascontiguousarray(data, dtype=ETYPES[etype].storage)
        if bound is None:
            y = storage_to_f64(etype, data)
            le = None if lam is None else LocalError(np.asarray(lam, dtype=np.float64).reshape(y.shape),
                                                     self._cap(call.op))
            bound = propagate(call.op, call.inputs, y, le, **self._bound_opts(call.params))
        return Value(Repr(etype, data.shape), data, bound, self._prov(call))

    # ------------------------------------------------------------ execute --
    def execute(self, call: Call) -> Result:
        t0 = time.perf_counter_ns()
        handler = {"arith.add": self._arith, "arith.mul": self._arith,
                   "linalg.matvec": self._matvec, "linalg.matmul": self._matmul,
                   "linalg.solve": self._solve, "convert": self._convert}.get(call.op)
        if handler is None:
            raise InputRefused(f"{NAME} does not implement {call.op}")
        self._bound_opts(call.params)                     # refuse a bad bound_gran before any work
        outputs, mults, adds, conv, detail = handler(call)
        usage = Usage(wall_ns=time.perf_counter_ns() - t0,
                      energy_proxy_j=float(energy.digital("f64", mults, adds)),
                      conversions=int(conv),
                      bytes_in=int(sum(v.data.nbytes for v in call.inputs)),
                      bytes_out=int(sum(v.data.nbytes for v in outputs)),
                      detail=dict(detail, energy_model=energy.PROXY_LABEL,
                                  energy_events={"f64.mul": int(mults), "f64.add": int(adds)}))
        return Result(outputs, usage)

    # add / mul -------------------------------------------------------------
    def _arith(self, call: Call):
        self._check_inputs(call, 2)
        a, b = call.inputs
        if a.repr.dims != b.repr.dims:
            raise InputRefused(f"{call.op}: shapes {a.repr.dims} and {b.repr.dims} differ (no broadcasting)")
        y, lam = k_arith(call.op, a.denote(), b.denote())
        out = self._value(call, "f64", y, lam)
        n = int(y.size)
        return [out], (n if call.op == "arith.mul" else 0), (n if call.op == "arith.add" else 0), 0, {}

    # matvec / matmul -------------------------------------------------------
    def _matvec(self, call: Call):
        self._check_inputs(call, 2)
        A, x = call.inputs
        xa, xx = A.denote(), x.denote()
        if xa.ndim != 2 or xx.ndim != 1 or xa.shape[1] != xx.shape[0]:
            raise InputRefused(f"linalg.matvec: shapes {xa.shape} x {xx.shape}")
        y, lam = k_matvec(xa, xx)
        mn = int(xa.size)
        return [self._value(call, "f64", y, lam)], mn, mn, 0, {}

    def _matmul(self, call: Call):
        self._check_inputs(call, 2)
        A, B = call.inputs
        xa, xb = A.denote(), B.denote()
        if xa.ndim != 2 or xb.ndim != 2 or xa.shape[1] != xb.shape[0]:
            raise InputRefused(f"linalg.matmul: shapes {xa.shape} x {xb.shape}")
        C, lam = k_matmul(xa, xb)
        mkn = int(xa.shape[0] * xa.shape[1] * xb.shape[1])
        return [self._value(call, "f64", C, lam)], mkn, mkn, 0, {}

    # convert ---------------------------------------------------------------
    def _convert(self, call: Call):
        self._check_inputs(call, 1)
        (v,) = call.inputs
        to = call.params.get("to")
        if to not in CONVERT_TO:
            raise InputRefused(f"convert: params.to must be one of {CONVERT_TO}, got {to!r}")
        x = v.denote()
        r, lam, stored = k_convert(x, to)
        out = self._value(call, to, stored, lam)
        f = formats.FORMATS[to]
        with np.errstate(invalid="ignore"):
            nover = int(np.sum(~(np.abs(x) < f.overflow_threshold) & np.isfinite(x)))
        n = int(x.size)
        return [out], 0, n, n, {"to": to, "overflowed": nover}

    # solve -----------------------------------------------------------------
    def _solve(self, call: Call):
        self._check_inputs(call, 2)
        A, b = call.inputs
        if len(A.repr.dims) != 2 or A.repr.dims[0] != A.repr.dims[1]:
            raise InputRefused(f"linalg.solve: A must be square (precondition 'square'), got {A.repr.dims}")
        n = A.repr.dims[0]
        if b.repr.dims != (n,):
            raise InputRefused(f"linalg.solve: b must have shape ({n},), got {b.repr.dims}")
        export = bool(call.params.get("export_factors", False))
        key = A.digest()
        hit = key in self._lu_cache
        if hit:
            LU, perm, info = self._lu_cache[key]
            self._lu_cache.move_to_end(key)
        else:
            LU, perm, info = lu_factor(A.denote())
            LU.setflags(write=False)
            perm.setflags(write=False)
            self._lu_cache[key] = (LU, perm, info)
            while len(self._lu_cache) > self.cache_entries:
                self._lu_cache.popitem(last=False)
        x = lu_solve(LU, perm, b.denote())
        # family 'unknown': no local error is stated, so propagate gives unknown
        outs = [self._value(call, "f64", x, None)]
        if export:
            note = ("factorization-export: the factors this execution used, (P A) = A[perm] = L U, "
                    "computed in binary64; eca.engine defines no reference for them, so their bound is unknown")
            L = np.tril(LU, -1) + np.eye(n)
            U = np.triu(LU)
            for arr, et in ((L, "f64"), (U, "f64"), (np.asarray(perm, dtype=np.int32), "i32")):
                v = self._value(call, et, arr, None, bound=Bound.unknown())
                v.notes = (note,)
                outs.append(v)
        mults, adds = solve_counts(n, hit)
        finite = bool(np.all(np.isfinite(LU))) and bool(np.all(np.isfinite(x)))
        detail = {"cache": "hit" if hit else "miss", "zero_pivot": info["zero_pivot"], "finite": finite,
                  "export_factors": export,
                  "cost_note": "the cost model's upper bounds assume a cache miss (eca.engine E-O1)"}
        return outs, mults, adds, 0, detail
