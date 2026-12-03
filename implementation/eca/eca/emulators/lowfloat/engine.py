"""Low-precision floating-point engines, emulated: OCP FP8 E4M3 and E5M2,
IEEE binary16, bfloat16 and binary32 (instances fp8-e4m3, fp8-e5m2, fp16,
bf16, fp32). See README.md in this directory for the format semantics, the
error-model derivations, the energy PROXY and the prototype limits.

Operations (eca.engine operation registry):
- convert        f64/f32/f16/bf16 -> the format's grid, carried in the
                 format's carrier etype (f16 for E4M3, E5M2 and binary16;
                 bf16; f32). ieee-rn of the target format, with R-CONVERT's
                 saturation check at run time (an element that overflowed or
                 saturated gets local error +inf).
- arith.add/mul  inputs on the format's grid, result rounded to the format.
- linalg.matvec  inputs on the format's grid; products and accumulation in
  linalg.matmul  binary32 (output f32), in a fixed order: each product
                 rounded to binary32, then summed left to right over the
                 inner index (elementwise NumPy only, no BLAS), so the bits
                 depend on nothing but the inputs and NumPy (replay
                 seed+version; review EMU-3). ieee-rn with u = 2^-24.
- linalg.solve   LU with partial pivoting in the format (every elementary
                 operation rounded to the format), factorization cached by
                 A's digest. Error model `unknown`.

PROTOTYPE LIMITS: all arithmetic is NumPy on the host. Low-precision
rounding is emulated with eca.formats (binary64 arithmetic followed by one
exact rounding into the format; for +, -, *, / this equals the correctly
rounded result because binary64 has p' = 53 >= 2p + 2 for every format here
[reasoned; tested exhaustively for FP8 and on random data for the 16-bit
formats in tests/test_lowfloat.py]). Times are Python times; energy is the
eca/energy.py PROXY.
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
from eca.core.etypes import storage_to_f64
from eca.core.value import Bound, Prov, Repr, Value
from eca.engines.api import Call, Engine, Result, Usage

# instance name -> (eca.formats name, eca/energy.py class)
INSTANCES = {
    "fp8-e4m3": ("e4m3", "f8"),
    "fp8-e5m2": ("e5m2", "f8"),
    "fp16": ("f16", "f16"),
    "bf16": ("bf16", "bf16"),
    "fp32": ("f32", "f32"),
}
FLOAT_IN = ["f64", "f32", "f16", "bf16"]
ACC = "f32"                          # accumulator of matvec / matmul
SUBSTRATE = "emulator:lowfloat"


class InputRefused(ValueError):
    """The engine refuses an input it cannot compute on correctly (wrong
    etype or shape, or values off the format's grid, which the error model
    assumes). v0-prototype: eca.engine draft.1 defines no refusal message."""


# =============================================================== descriptor --
def _poly(*terms) -> dict:
    return {"terms": [{"coef": float(c), "pow": dict(p)} for c, p in terms]}


def _up(c: float) -> float:
    """A coefficient rounded up (cost polynomials are upper bounds)."""
    return math.nextafter(float(c), math.inf)


# Time coefficients (ns): generous upper bounds for this Python prototype.
# The constant term (50 ms) covers a cold first call; the size terms are
# about 10x the largest times observed on this host (README "Cost models").
# provenance 'claimed' until calibrated against measurement-log records.
TIME = {
    "convert": ((5e7, {}), (2.5e3, {"n": 1})),
    "arith": ((5e7, {}), (2.5e3, {"n": 1})),
    "linalg.matvec": ((5e7, {}), (2e5, {"n": 1}), (1e3, {"m": 1, "n": 1})),
    "linalg.matmul": ((5e7, {}), (2e5, {"k": 1}), (2e2, {"k": 1, "m": 1, "n": 1})),
    "linalg.solve": ((5e7, {}), (2e6, {"n": 1}), (2e4, {"n": 2}), (6e2, {"n": 3})),
}


def _energy_poly(op: str, ecls: str) -> dict:
    """energy_j PROXY polynomials (eca/energy.py; constants [unverified])."""
    mul_e, add_e = energy.DIGITAL[ecls]
    acc_add = energy.DIGITAL[ACC][1]
    if op == "convert":
        return _poly((_up(add_e), {"n": 1}))                    # one rounding per element, add-class
    if op == "arith.add":
        return _poly((_up(add_e), {"n": 1}))
    if op == "arith.mul":
        return _poly((_up(mul_e), {"n": 1}))
    if op == "linalg.matvec":
        return _poly((_up(mul_e + acc_add), {"m": 1, "n": 1}))
    if op == "linalg.matmul":
        return _poly((_up(mul_e + acc_add), {"k": 1, "m": 1, "n": 1}))
    if op == "linalg.solve":
        # multiplies (divisions counted as multiplies) <= n^3/3 + n^2,
        # adds <= n^3/3 + n^2/2 (cache miss; README "Energy PROXY")
        return _poly((_up((mul_e + add_e) / 3), {"n": 3}), (_up(mul_e + add_e / 2), {"n": 2}))
    raise KeyError(op)


def _memory_poly(op: str) -> dict:
    """Peak memory of one execution (bytes): about 4x the tracemalloc peak
    observed on this host (README "Cost models"); claimed, not calibrated."""
    if op in ("convert", "arith.add", "arith.mul"):
        return _poly((1e6, {}), (512, {"n": 1}))
    if op == "linalg.matvec":
        return _poly((1e6, {}), (256, {"m": 1}), (256, {"n": 1}), (256, {"m": 1, "n": 1}))
    if op == "linalg.matmul":
        return _poly((1e6, {}), (128, {"k": 1, "m": 1}), (128, {"k": 1, "n": 1}), (128, {"m": 1, "n": 1}))
    if op == "linalg.solve":
        # working copy, rounding temporaries, the cached factorization this call adds
        return _poly((1e6, {}), (256, {"n": 1}), (320, {"n": 2}))
    raise KeyError(op)


def _cost(op: str, ecls: str) -> dict:
    key = "arith" if op.startswith("arith.") else op
    return {"time_ns": _poly(*TIME[key]), "energy_j": _energy_poly(op, ecls),
            "memory_bytes": _memory_poly(op), "kind": "upper", "provenance": "claimed"}


def _ieee_rn(fname: str) -> dict:
    f = formats.FORMATS[fname]
    return {"family": "ieee-rn", "params": {"u": f.u, "eta": f.eta, "subnormals": "gradual"},
            "provenance": "claimed"}


def build_descriptor(instance: str) -> dict:
    """The eca.engine 1.0.0-draft.1 descriptor of one instance. The JSON
    files next to this module are this function's output (a test checks
    that they agree); `describe` fills in implementation.version at load."""
    fname, ecls = INSTANCES[instance]
    f = formats.FORMATS[fname]
    car = f.carrier
    ops = []
    ops.append({"op": "convert", "inputs": [{"name": "x", "reprs": FLOAT_IN}],
                "outputs": [{"name": "y", "reprs": [car]}],
                "error_model": _ieee_rn(fname), "cost_model": _cost("convert", ecls), "replay": "seed+version"})
    for op in ("arith.add", "arith.mul"):
        ops.append({"op": op, "inputs": [{"name": "a", "reprs": [car]}, {"name": "b", "reprs": [car]}],
                    "outputs": [{"name": "y", "reprs": [car]}],
                    "error_model": _ieee_rn(fname), "cost_model": _cost(op, ecls), "replay": "seed+version"})
    ops.append({"op": "linalg.matvec", "inputs": [{"name": "A", "reprs": [car]}, {"name": "x", "reprs": [car]}],
                "outputs": [{"name": "y", "reprs": [ACC]}],
                "error_model": _ieee_rn(ACC), "cost_model": _cost("linalg.matvec", ecls), "replay": "seed+version"})
    ops.append({"op": "linalg.matmul", "inputs": [{"name": "A", "reprs": [car]}, {"name": "B", "reprs": [car]}],
                "outputs": [{"name": "C", "reprs": [ACC]}],
                "error_model": _ieee_rn(ACC), "cost_model": _cost("linalg.matmul", ecls), "replay": "seed+version"})
    ops.append({"op": "linalg.solve", "inputs": [{"name": "A", "reprs": FLOAT_IN}, {"name": "b", "reprs": FLOAT_IN}],
                "outputs": [{"name": "x", "reprs": sorted({car, "f64"})}],
                "preconditions": ["square", "nonsingular"],
                "error_model": {"family": "unknown", "provenance": "claimed"},
                "cost_model": _cost("linalg.solve", ecls), "replay": "seed+version",
                "verification_hooks": ["factorization-export", "deterministic-reexecution"]})
    fd = formats.describe_format(fname)
    return {
        "contract": "eca.engine", "version": dict(D.ENGINE_VERSION),
        "id": D.component_id(instance), "name": instance,
        "implementation": {"lineage": D.LINEAGE, "version": D.implementation_version()},
        "substrate": SUBSTRATE, "trust_domain": "local",
        "contracts": copy.deepcopy(D.CONTRACTS_ENGINE),
        "operations": ops,
        "advisory": {
            "format": fd,
            "carrier": f"values travel as eca.xf {car}, which holds every {fname} value exactly",
            "energy": energy.PROXY_LABEL,
            "cost_models": "time_ns and memory_bytes: generous upper bounds for the Python prototype, "
                           "uncalibrated (provenance claimed); energy_j: PROXY event counts x constants",
            "linalg.solve": "cost assumes a factorization-cache miss (O(n^3)); a repeated A costs O(n^2) "
                            "(cost depends on engine state: eca.engine open issue E-O1). "
                            "params {'export_factors': true} adds outputs L, U, perm. The solve works on "
                            "A / sA and b / sb (exact powers of two); with the default out = 'carrier' a "
                            "solution x = x' sb / sA (or an exported U = U' sA) that the carrier cannot hold "
                            "exactly is refused (InputRefused, no output); params {'out': 'f64'} returns x, L "
                            "and U exactly in binary64",
            "linalg.matvec/matmul": "binary32 products summed left to right over the inner index (elementwise "
                                    "NumPy, no BLAS), so the output bits depend only on the inputs and the "
                                    "NumPy version named in implementation.version (the replay class's "
                                    "condition), not on the host's BLAS kernel or thread count",
            # optional call parameters (eca.engine draft.1 cannot declare them: friction F-LB9);
            # safe to ignore: without them the defaults apply
            "params": {"linalg.solve": {"out": ["carrier", "f64"], "export_factors": [False, True]}},
        },
    }


# ============================================================ arithmetic --
def rounder(fname: str):
    f = formats.FORMATS[fname]
    return lambda z: formats.round_to(z, f)


def lu_factor(A: np.ndarray, fname: str, native: bool | None = None):
    """LU with partial pivoting computed in the format: every elementary
    operation's result (quotient, product, difference) is rounded to the
    format; no fused multiply-add. binary32 runs natively in float32.

    A: float64 (n, n) on the format's grid. Returns (LU, perm, info): LU in
    float64 holding the unit-lower L below the diagonal and U on and above;
    perm such that (P A) = A[perm]. Row updates are vectorized per step.
    `native` (binary32 only; default True) runs in float32 instead of
    emulating binary32 rounding in binary64; the tests check both agree."""
    n = A.shape[0]
    native = (fname == "f32") if native is None else bool(native)
    if native and fname != "f32":
        raise ValueError("native arithmetic exists only for binary32")
    LU = np.array(A, dtype=np.float32 if native else np.float64, copy=True)
    rnd = (lambda z: z) if native else rounder(fname)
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
            l = rnd(LU[k + 1:, k] / piv)
            LU[k + 1:, k] = l
            LU[k + 1:, k + 1:] = rnd(LU[k + 1:, k + 1:] - rnd(np.multiply.outer(l, LU[k, k + 1:])))
        if n and LU[n - 1, n - 1] == 0:
            zero_pivot = True
    return LU.astype(np.float64), perm, {"zero_pivot": bool(zero_pivot)}


def lu_solve(LU: np.ndarray, perm: np.ndarray, b: np.ndarray, fname: str, native: bool | None = None) -> np.ndarray:
    """Forward (unit lower) and back substitution in the format, column
    oriented, every elementary operation rounded to the format."""
    native = (fname == "f32") if native is None else bool(native)
    if native and fname != "f32":
        raise ValueError("native arithmetic exists only for binary32")
    dt = np.float32 if native else np.float64
    rnd = (lambda z: z) if native else rounder(fname)
    M = LU.astype(dt)
    y = np.array(b, dtype=dt)[perm]
    n = y.size
    with np.errstate(all="ignore"):
        for j in range(n - 1):
            y[j + 1:] = rnd(y[j + 1:] - rnd(M[j + 1:, j] * y[j]))
        for j in range(n - 1, -1, -1):
            y[j:j + 1] = rnd(y[j:j + 1] / M[j, j])
            if j:
                y[:j] = rnd(y[:j] - rnd(M[:j, j] * y[j]))
    return y.astype(np.float64)


def pow2_scale(v: np.ndarray) -> float:
    """A power of two s with max|v| / s in [0.5, 1): dividing by s is exact in
    binary64, so demoting v / s instead of v adds no rounding and keeps small
    entries (a refinement residual) out of the format's subnormal and
    underflow range (HPL-MxP scales before demoting for the same reason)."""
    m = float(np.max(np.abs(v))) if v.size else 0.0
    if m == 0.0 or not math.isfinite(m):
        return 1.0
    return math.ldexp(1.0, math.frexp(m)[1])


def solve_counts(n: int, cached: bool) -> tuple[int, int, int]:
    """(multiplies incl. divisions, adds, roundings) of one solve."""
    lu_m = n * (n - 1) // 2 + (n - 1) * n * (2 * n - 1) // 6
    lu_a = (n - 1) * n * (2 * n - 1) // 6
    tri_m = n * (n - 1) // 2 + n + n * (n - 1) // 2
    tri_a = n * (n - 1)
    m = tri_m + (0 if cached else lu_m)
    a = tri_a + (0 if cached else lu_a)
    return m, a, m + a


# ================================================================ kernels --
# Pure functions on float64 arrays (no Values), so that the numerics are
# testable on their own. The engine methods below wrap them.
def check_grid(op: str, name: str, x: np.ndarray, fname: str) -> None:
    """Refuse inputs off the format's grid (only FP8 can be: it is carried in
    f16; the other formats' carrier etype is the format itself)."""
    if fname not in ("e4m3", "e5m2"):
        return
    ok = formats.on_grid(x, fname)
    if not np.all(ok):
        i = int(np.flatnonzero(~ok.reshape(-1))[0])
        raise InputRefused(f"{op}: input {name} element {i} = {x.reshape(-1)[i]!r} is not a "
                           f"{fname} value; the error model assumes inputs on the format's grid")


def k_convert(x: np.ndarray, fname: str, saturate: bool = False):
    """(r, lam): RN-even into the format and R-CONVERT's local error with the
    saturation check (+inf where |x| >= max + ulp/2 or r is not finite)."""
    r = formats.round_to(x, fname, saturate=saturate)
    lam = np.asarray(compose.convert_local(x, r, compose.get_format(fname)), dtype=np.float64).reshape(np.shape(x))
    return r, lam


def k_arith(op: str, xa: np.ndarray, xb: np.ndarray, fname: str):
    """(r, lam) of arith.add / arith.mul on values of the format: the
    binary64 result (exact for mul; for add one rounding, innocuous because
    53 >= 2p + 2) rounded once into the format; ieee-rn local error, +inf
    where the operation overflowed."""
    f = formats.FORMATS[fname]
    cf = compose.get_format(fname)
    with np.errstate(all="ignore"):
        z = xa + xb if op == "arith.add" else xa * xb
    r = formats.round_to(z, f)
    lam = compose.local_add(r, cf) if op == "arith.add" else compose.local_mul(r, cf)
    lam = np.asarray(lam, dtype=np.float64).reshape(r.shape)
    # valid only without overflow: a finite result shows it for formats with
    # infinities; E4M3 (no infinity) is also checked on the exact result, as R-CONVERT does
    with np.errstate(invalid="ignore"):
        bad = ~np.isfinite(r) | ~(np.abs(z) < f.overflow_threshold)
    return r, np.where(bad, np.inf, lam)


def canonical_matmul(a: np.ndarray, b: np.ndarray, dtype) -> np.ndarray:
    """C = A B in `dtype` in one fixed order: C[i, j] = ((p_0 + p_1) + p_2)
    + ... with p_k = RN(A[i, k] B[k, j]); one rounding per product and per
    addition, no FMA, no reassociation. Elementwise NumPy ufuncs only (IEEE
    correctly rounded on every host), never BLAS, whose summation order
    depends on the dispatched kernel and the thread count (review EMU-3:
    bf16 matvec bits changed under OPENBLAS_CORETYPE=Prescott). Column j
    equals the matvec of B[:, j] bit for bit. b may be 1-D (matvec).
    Prototype cost: k Python iterations of O(m p) vectorized work."""
    a = np.asarray(a, dtype=dtype)
    b = np.asarray(b, dtype=dtype)
    vec = b.ndim == 1
    B = b[:, None] if vec else b
    m, k = a.shape
    p = B.shape[1]
    if k == 0:
        C = np.zeros((m, p), dtype=dtype)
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
    """(y float32, lam): binary32 products summed left to right in binary32
    (canonical_matmul: a fixed order, inside the ieee-rn model, which covers
    any order); local error gamma_n|A||x| + n eta (1 + gamma_n) with
    binary32's u and eta; +inf where y is not finite."""
    y = canonical_matmul(xa.astype(np.float32), xx.astype(np.float32), np.float32)
    lam = np.asarray(compose.local_matvec(xa, xx, ACC), dtype=np.float64).reshape(y.shape)
    return y, np.where(np.isfinite(y), lam, np.inf)


def k_matmul(xa: np.ndarray, xb: np.ndarray):
    """As k_matvec, per column of B (column j is k_matvec(A, B[:, j]) bit
    for bit)."""
    C = canonical_matmul(xa.astype(np.float32), xb.astype(np.float32), np.float32)
    lam = np.asarray(compose.local_matmul(xa, xb, ACC), dtype=np.float64).reshape(C.shape)
    return C, np.where(np.isfinite(C), lam, np.inf)


# ================================================================= engine --
class LowFloatEngine(Engine):
    """One instance per format; the format comes from the manifest's config
    ("instance"). Values of narrower formats travel in their carrier etype."""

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
        inst = self.config.get("instance", descriptor["name"])
        if inst not in INSTANCES:
            raise ValueError(f"unknown lowfloat instance {inst!r}")
        self.instance = inst
        self.fname, self.ecls = INSTANCES[inst]
        self.fmt = formats.FORMATS[self.fname]
        self.carrier = self.fmt.carrier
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
                raise InputRefused(f"{call.op}: input {port['name']} must be one of {port['reprs']}, got {v.repr.etype}")
            if v.repr.affine is not None:
                raise InputRefused(f"{call.op}: AFFINE on a float etype")

    def _check_grid(self, op: str, name: str, x: np.ndarray) -> None:
        check_grid(op, name, x, self.fname)

    def _bound_opts(self, params: dict) -> dict:
        g = params.get("bound_gran", "tensor")
        if g not in ("tensor", "element"):
            raise InputRefused("params.bound_gran must be 'tensor' or 'element'")
        return {"out_gran": g, "norm": "max"}

    def _value(self, op: str, etype: str, data: np.ndarray, inputs: list[Value], lam: np.ndarray | None,
               params: dict, *, bound: Bound | None = None) -> Value:
        data = np.ascontiguousarray(data)
        if bound is None:
            y = storage_to_f64(etype, data)
            le = None if lam is None else LocalError(lam.reshape(y.shape), self._cap(op))
            bound = propagate(op, inputs, y, le, **self._bound_opts(params))
        prov = Prov("engine-output", producer=self.id, op=op, inputs=tuple(v.digest() for v in inputs))
        return Value(Repr(etype, data.shape), data, bound, prov)

    def _carry(self, r: np.ndarray) -> np.ndarray:
        return formats.to_carrier(r, self.fmt)

    def _carry_or_refuse(self, r: np.ndarray, what: str) -> np.ndarray:
        """The carrier storage of r, or InputRefused when r (on the format's
        grid times a power of two) is not exactly representable in the
        carrier: beyond its largest finite value, or below its least
        subnormal (review EMU-4: this used to escape as a bare ValueError
        from the codec, which a coordinator records as an engine failure)."""
        with np.errstate(over="ignore", under="ignore", invalid="ignore"):
            try:
                return formats.to_carrier(r, self.fmt)
            except ValueError:
                pass
        fin = r[np.isfinite(r)]
        big = float(np.max(np.abs(fin))) if fin.size else 0.0
        raise InputRefused(f"linalg.solve: the {what} (max |entry| {big:.6g}) is not exactly representable in "
                           f"the {self.carrier} carrier; call with params {{'out': 'f64'}} to receive it exactly "
                           f"in binary64")

    def _reencoded(self, v: Value) -> int:
        """Elements re-encoded between the wire etype and the engine's format
        (FP8 always: it travels as f16; others when the etype differs)."""
        return v.repr.count if (v.repr.etype != self.carrier or self.fname in ("e4m3", "e5m2")) else 0

    def _energy(self, events: dict) -> float:
        """PROXY: events {(class, 'mul'|'add'): count} x eca/energy.py constants."""
        return float(sum(energy.digital(c, n, 0) if k == "mul" else energy.digital(c, 0, n)
                         for (c, k), n in events.items()))

    # ------------------------------------------------------------ execute --
    def execute(self, call: Call) -> Result:
        t0 = time.perf_counter_ns()
        handler = {"convert": self._convert, "arith.add": self._arith, "arith.mul": self._arith,
                   "linalg.matvec": self._matvec, "linalg.matmul": self._matmul,
                   "linalg.solve": self._solve}.get(call.op)
        if handler is None:
            raise InputRefused(f"{self.instance} does not implement {call.op}")
        outputs, events, conv, detail = handler(call)
        usage = Usage(wall_ns=time.perf_counter_ns() - t0,
                      energy_proxy_j=self._energy(events),
                      conversions=int(conv),
                      bytes_in=int(sum(v.data.nbytes for v in call.inputs)),
                      bytes_out=int(sum(v.data.nbytes for v in outputs)),
                      detail=dict(detail, energy_model=energy.PROXY_LABEL,
                                  energy_events={f"{c}.{k}": int(n) for (c, k), n in events.items()}))
        return Result(outputs, usage)

    # convert ---------------------------------------------------------------
    def _convert(self, call: Call):
        self._check_inputs(call, 1)
        (v,) = call.inputs
        saturate = bool(call.params.get("saturate", False))
        x = v.denote()
        r, lam = k_convert(x, self.fname, saturate)
        out = self._value("convert", self.carrier, self._carry(r), [v], lam, call.params)
        with np.errstate(invalid="ignore"):
            nsat = int(np.sum(~(np.abs(x) < self.fmt.overflow_threshold)))
        n = x.size
        return [out], {(self.ecls, "add"): n}, n, {"saturated_or_overflowed": nsat, "saturate": saturate}

    # add / mul -------------------------------------------------------------
    def _arith(self, call: Call):
        self._check_inputs(call, 2)
        a, b = call.inputs
        if a.repr.dims != b.repr.dims:
            raise InputRefused(f"{call.op}: shapes {a.repr.dims} and {b.repr.dims} differ (no broadcasting)")
        xa, xb = a.denote(), b.denote()
        self._check_grid(call.op, "a", xa)
        self._check_grid(call.op, "b", xb)
        r, lam = k_arith(call.op, xa, xb, self.fname)
        out = self._value(call.op, self.carrier, self._carry(r), [a, b], lam, call.params)
        kind = "add" if call.op == "arith.add" else "mul"
        conv = self._reencoded(a) + self._reencoded(b) + (r.size if self.fname in ("e4m3", "e5m2") else 0)
        return [out], {(self.ecls, kind): r.size}, conv, {}

    # matvec / matmul -------------------------------------------------------
    def _mv_inputs(self, call: Call):
        self._check_inputs(call, 2)
        A, B = call.inputs
        xa, xb = A.denote(), B.denote()
        self._check_grid(call.op, "A", xa)
        self._check_grid(call.op, "x" if call.op == "linalg.matvec" else "B", xb)
        return A, B, xa, xb

    def _matvec(self, call: Call):
        A, x, xa, xx = self._mv_inputs(call)
        if xa.ndim != 2 or xx.ndim != 1 or xa.shape[1] != xx.shape[0]:
            raise InputRefused(f"linalg.matvec: shapes {xa.shape} x {xx.shape}")
        y, lam = k_matvec(xa, xx)
        out = self._value("linalg.matvec", ACC, y.astype(np.float32), [A, x], lam, call.params)
        mn = xa.size
        conv = self._reencoded(A) + self._reencoded(x) if self.fname in ("e4m3", "e5m2") else 0
        return [out], {(self.ecls, "mul"): mn, (ACC, "add"): mn}, conv, {}

    def _matmul(self, call: Call):
        A, B, xa, xb = self._mv_inputs(call)
        if xa.ndim != 2 or xb.ndim != 2 or xa.shape[1] != xb.shape[0]:
            raise InputRefused(f"linalg.matmul: shapes {xa.shape} x {xb.shape}")
        C, lam = k_matmul(xa, xb)
        out = self._value("linalg.matmul", ACC, C.astype(np.float32), [A, B], lam, call.params)
        mkn = xa.shape[0] * xa.shape[1] * xb.shape[1]
        conv = self._reencoded(A) + self._reencoded(B) if self.fname in ("e4m3", "e5m2") else 0
        return [out], {(self.ecls, "mul"): mkn, (ACC, "add"): mkn}, conv, {}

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
        out = call.params.get("out", "carrier")
        if out not in ("carrier", "f64"):
            raise InputRefused(f"linalg.solve: params.out must be 'carrier' or 'f64', got {out!r}")
        key = A.digest()
        hit = key in self._lu_cache
        conv = 0
        # Exact power-of-two scaling before demotion (A / sA and b / sb): it
        # adds no rounding, and keeps a small right-hand side (a refinement
        # residual) or small matrix entries out of the format's underflow range.
        if hit:
            LU, perm, info, sA = self._lu_cache[key]
            self._lu_cache.move_to_end(key)
        else:
            Ad = A.denote()
            sA = pow2_scale(Ad)
            Af = formats.round_to(Ad / sA, self.fmt)   # an f64 A is converted first (part of the local error)
            conv += self._reencoded(A)
            LU, perm, info = lu_factor(Af, self.fname)
            self._lu_cache[key] = (LU, perm, info, sA)
            while len(self._lu_cache) > self.cache_entries:
                self._lu_cache.popitem(last=False)
        bd = b.denote()
        sb = pow2_scale(bd)
        bf = formats.round_to(bd / sb, self.fmt)
        conv += self._reencoded(b)
        x = lu_solve(LU, perm, bf, self.fname) * (sb / sA)
        # params {"out": "f64"}: return x (and exported L, U) in binary64. x is
        # on the format's grid times a power of two, so this is exact; it
        # matters when the scaled solution is outside the carrier's range (a
        # refinement correction). With out = 'carrier' such a solution is
        # refused before any output is built (review EMU-4).
        if out == "f64":
            outs = [self._value("linalg.solve", "f64", np.ascontiguousarray(x, dtype=np.float64), [A, b], None, call.params)]
        else:
            outs = [self._value("linalg.solve", self.carrier, self._carry_or_refuse(x, "solution"), [A, b], None,
                                call.params)]
        if export:
            note = ("factorization-export: the factors this engine computed in its format (P A = L U, "
                    "(P A) = A[perm]); eca.engine defines no reference for them, so their bound is unknown")
            L = np.tril(LU, -1) + np.eye(n)
            U = np.triu(LU) * sA        # factors of A / sA, rescaled exactly: P A = L U
            if out == "f64":
                fac = ((np.ascontiguousarray(L), "f64"), (np.ascontiguousarray(U), "f64"))
            else:
                fac = ((self._carry_or_refuse(L, "exported factor L"), self.carrier),
                       (self._carry_or_refuse(U, "exported factor U (U' sA)"), self.carrier))
            for arr, et in fac + ((perm.astype(np.int32), "i32"),):
                v = self._value("linalg.solve", et, arr, [A, b], None, call.params, bound=Bound.unknown())
                v.notes = (note,)
                outs.append(v)
        mults, adds, rounds = solve_counts(n, hit)
        finite = bool(np.all(np.isfinite(LU))) and bool(np.all(np.isfinite(x)))
        detail = {"cache": "hit" if hit else "miss", "roundings": rounds, "zero_pivot": info["zero_pivot"],
                  "finite": finite, "export_factors": export,
                  "cost_note": "the cost model's upper bounds assume a cache miss (eca.engine E-O1)"}
        return outs, {(self.ecls, "mul"): mults, (self.ecls, "add"): adds}, conv, detail
