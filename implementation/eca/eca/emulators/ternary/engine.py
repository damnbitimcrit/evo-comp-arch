"""Ternary engine, emulated (instance `ternary`): weights in {-1, 0, +1}
with one binary16 scale per 256 consecutive weights of a row. See README.md
in this directory for the quantization rule, the error-model proofs, the
energy PROXY, the weight-memory layout and the prototype limits.

Operations (eca.engine 1.0.0-draft.1 operation registry):
- convert        f64/f32/f16/bf16 matrix W (m x n) -> eca.xf trit5 + AFFINE
                 (stype f16, granularity block (1, 256)), absmean quantization:
                 s = mean|W| over the block, stored scale f16(s),
                 q = clip(round(W / f16(s)), -1, 1). Error model family
                 `unknown` (clipping makes the local error data-dependent);
                 the engine attaches the run-time BA64 bound
                 lambda_i = |W_i - f16(s) q_i| (exact here) to the value.
- linalg.matvec  A trit5 (+ AFFINE) x f64 -> y f64. A is stored in llama.cpp
  linalg.matmul  TQ1_0 block layout (the engine's weight memory, tq1.py),
                 unpacked from there, each 256-weight block accumulated with
                 additions and subtractions only (zero weights skipped), each
                 block sum multiplied by its scale, the block products summed
                 in binary64. Error model ieee-rn, u = 2^-53 (README section 3
                 proves the formula bounds this computation).

PROTOTYPE LIMITS: NumPy on the host. The accumulation order is fixed and
documented, so results are bit-reproducible, but every time is a Python time.
The weight memory is rebuilt on every call (a physical engine keeps weights
resident). Energy is the eca/energy.py PROXY.
"""
from __future__ import annotations

import copy
import math
import time

import numpy as np

from eca import energy
from eca.contracts import descriptors as D
from eca.core import ba64, compose
from eca.core.compose import LocalError, propagate
from eca.core.etypes import ETYPES
from eca.core.value import Affine, Prov, Repr, Value, granule_count, granule_index
from eca.emulators.ternary import tq1
from eca.engines.api import Call, Engine, Result, Usage

INSTANCES = ("ternary",)
FLOAT_IN = ["f64", "f32", "f16", "bf16"]
SUBSTRATE = "emulator:ternary"
STYPE = "f16"
QK = tq1.QK                      # weights per block (and per TQ1_0 block)
BLOCK = (1, QK)
F16_MAX = 65504.0


class InputRefused(ValueError):
    """v0-prototype refusal (eca.engine draft.1 has no refusal message; F-LB8)."""


# =============================================================== descriptor --
def _poly(*terms) -> dict:
    return {"terms": [{"coef": float(c), "pow": dict(p)} for c, p in terms]}


def _up(c: float) -> float:
    return math.nextafter(float(c), math.inf)


# ns. Generous, uncalibrated upper bounds (provenance claimed): a 50 ms
# constant for a cold first call; size terms about 10x the largest per-size
# times observed on this host (README section 6).
TIME = {
    "convert": ((5e7, {}), (3e3, {"n": 1})),
    "linalg.matvec": ((5e7, {}), (4e4, {"m": 1}), (2e3, {"n": 1}), (1.5e3, {"m": 1, "n": 1})),
    "linalg.matmul": ((5e7, {}), (4e4, {"m": 1, "n": 1}), (2e3, {"k": 1, "n": 1}), (8e2, {"k": 1, "m": 1}),
                      (1e2, {"k": 1, "m": 1, "n": 1})),
}


def _energy_poly(op: str) -> dict:
    """PROXY event counts (README section 5) as upper-bound polynomials. The
    number of 256-weight blocks per row is ceil(n/256) <= n/256 + 1."""
    fmul, fadd = energy.DIGITAL["f64"]
    if op == "convert":
        # per element: one add (sum of |W|) and one compare (add class); per
        # block one division (multiply class); blocks <= elements
        return _poly((_up(2 * fadd + fmul), {"n": 1}))
    blk = fmul + fadd             # per block and output column: scale multiply + block-sum add
    if op == "linalg.matvec":
        return _poly((_up(fadd + blk / QK), {"m": 1, "n": 1}), (_up(blk), {"m": 1}))
    if op == "linalg.matmul":
        return _poly((_up(fadd + blk / QK), {"k": 1, "m": 1, "n": 1}), (_up(blk), {"m": 1, "n": 1}))
    raise KeyError(op)


def _memory_poly(op: str) -> dict:
    """Peak memory (bytes): about 4x the tracemalloc peak observed on this
    host, rounded up (README section 6)."""
    if op == "convert":
        return _poly((1e6, {}), (384, {"n": 1}))
    if op == "linalg.matvec":
        return _poly((1e6, {}), (1e4, {"m": 1}), (256, {"n": 1}), (256, {"m": 1, "n": 1}))
    if op == "linalg.matmul":
        return _poly((1e6, {}), (5e3, {"m": 1, "n": 1}), (128, {"k": 1, "n": 1}), (128, {"k": 1, "m": 1}),
                     (40, {"k": 1, "m": 1, "n": 1}))
    raise KeyError(op)


def _cost(op: str) -> dict:
    return {"time_ns": _poly(*TIME[op]), "energy_j": _energy_poly(op),
            "memory_bytes": _memory_poly(op), "kind": "upper", "provenance": "claimed"}


IEEE_RN_64 = {"family": "ieee-rn",
              # eta = 2^-1075 is not a binary64 number: BA64's RU(eta) = 2^-1074 (F-LB7)
              "params": {"u": 2.0 ** -53, "eta": ba64.ETA64_UP, "subnormals": "gradual"},
              "provenance": "claimed"}


def build_descriptor(instance: str = "ternary") -> dict:
    if instance not in INSTANCES:
        raise ValueError(f"unknown ternary instance {instance!r}")
    ops = [
        {"op": "convert", "inputs": [{"name": "x", "reprs": FLOAT_IN}], "outputs": [{"name": "y", "reprs": ["trit5"]}],
         "error_model": {"family": "unknown", "provenance": "claimed"},
         "cost_model": _cost("convert"), "replay": "seed+version"},
        {"op": "linalg.matvec", "inputs": [{"name": "A", "reprs": ["trit5"]}, {"name": "x", "reprs": ["f64"]}],
         "outputs": [{"name": "y", "reprs": ["f64"]}], "error_model": copy.deepcopy(IEEE_RN_64),
         "cost_model": _cost("linalg.matvec"), "replay": "seed+version"},
        {"op": "linalg.matmul", "inputs": [{"name": "A", "reprs": ["trit5"]}, {"name": "B", "reprs": ["f64"]}],
         "outputs": [{"name": "C", "reprs": ["f64"]}], "error_model": copy.deepcopy(IEEE_RN_64),
         "cost_model": _cost("linalg.matmul"), "replay": "seed+version"},
    ]
    return {
        "contract": "eca.engine", "version": dict(D.ENGINE_VERSION),
        "id": D.component_id(instance), "name": instance,
        "implementation": {"lineage": D.LINEAGE, "version": D.implementation_version()},
        "substrate": SUBSTRATE, "trust_domain": "local",
        "contracts": copy.deepcopy(D.CONTRACTS_ENGINE),
        "operations": ops,
        "advisory": {
            "format": {"name": "ternary-absmean", "weights": [-1, 0, 1], "scale_etype": STYPE,
                       "block": list(BLOCK), "quantization": "absmean: s = mean|W| per block, "
                       "q = clip(round(W / f16(s)), -1, 1), ties to even"},
            "weight_memory": "llama.cpp TQ1_0 block layout: 54 bytes per 256 weights (qs 48, qh 4, fp16 d)",
            "carrier": "values travel as eca.xf trit5 + AFFINE (stype f16, block (1, 256))",
            "convert": "matrices only; its local error is data-dependent (clipping): error_model unknown, "
                       "run-time BA64 bound attached to the value; params {'bound_gran': 'block'|'element'|'tensor'}",
            "matvec/matmul inputs": "A's scale must be constant within each (row, 256-column) block and a "
                                    "binary16 number (TQ1_0 stores one fp16 scale per block); other AFFINEs are "
                                    "refused; a trit5 A without AFFINE is read with scale 1",
            "energy": energy.PROXY_LABEL,
            "cost_models": "time_ns and memory_bytes: generous upper bounds for the Python prototype, "
                           "uncalibrated (provenance claimed); energy_j: PROXY event counts x constants",
        },
    }


# ================================================================ kernels --
def blocks_per_row(n: int) -> int:
    return tq1.blocks_per_row(n)


def _blocked(a: np.ndarray, fill=0.0) -> np.ndarray:
    """(m, n) -> (m, nb, w), w = min(256, n): the 256-column blocks of each
    row, the last one completed with `fill`. (A row shorter than 256 is one
    block of width n, so that a tall thin matrix is not padded 256-fold.)"""
    m, n = a.shape
    nb = blocks_per_row(n)
    w = min(QK, n)
    if nb * w == n:
        return a.reshape(m, nb, w)
    out = np.full((m, nb * w), fill, dtype=a.dtype)
    out[:, :n] = a
    return out.reshape(m, nb, w)


def block_lengths(n: int) -> np.ndarray:
    """Number of real weights in each 256-column block of a row."""
    nb = blocks_per_row(n)
    L = np.full(nb, QK, dtype=np.int64)
    if nb:
        L[-1] = n - QK * (nb - 1)
    return L


def absmean_scales(x: np.ndarray) -> np.ndarray:
    """Stored scale of each (row, 256-column) block: f16(s), s the block's
    mean |x| computed in binary64 as fl(S / L), S the left-to-right sum of
    |x| over the block (canonical order, vectorized across blocks), L the
    block's element count; then rounded to nearest binary16 (ties to even).
    Returns (m, nb) float64 holding binary16 numbers. OverflowError if a
    block's f16(s) overflows (s >= 65520). The scale only has to be a
    binary16 number for the local-error bound to hold; how it is chosen
    affects tightness, not soundness."""
    a = _blocked(np.abs(x))
    acc = a[:, :, 0].copy()
    with np.errstate(over="ignore", invalid="ignore"):
        for k in range(1, a.shape[2]):               # canonical left-to-right sum; padding adds exact 0
            acc += a[:, :, k]
        s = acc / block_lengths(x.shape[1]).astype(np.float64)[None, :]
        s16 = s.astype(np.float16)
    if not np.all(np.isfinite(s16)):
        raise OverflowError("a block's mean |W| does not fit binary16 (f16(s) overflows)")
    return s16.astype(np.float64)


def scales_per_element(s: np.ndarray, n: int) -> np.ndarray:
    """(m, nb) block scales -> (m, n) scale of each element."""
    return s[:, np.arange(n) // QK]


def quantize(x: np.ndarray, s_el: np.ndarray) -> np.ndarray:
    """q = clip(round(x / s), -1, 1), round half to even, evaluated exactly:
    q = sign(x) where |x| > s/2 (s/2 is exact: s is a binary16 number),
    else 0; q = 0 wherever s = 0."""
    return np.where((s_el > 0) & (np.abs(x) > s_el * 0.5), np.sign(x), 0.0).astype(np.int8)


def abs_diff_up(a, b) -> np.ndarray:
    """Upper bound of |a - b| for binary64 arrays: |RN(a - b)| where TwoSum
    shows the binary64 difference is exact, else nextUp(|RN(a - b)|)
    (Rule 7.1's `up`). TwoSum (Knuth) recovers the exact rounding error of
    RN(a + b) when nothing overflows [unverified recall: Knuth TAOCP vol. 2
    4.2.2; tested here against exact rationals]."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    with np.errstate(all="ignore"):
        nb_ = -b
        s = a + nb_
        ap = s - nb_
        bp = s - ap
        err = (a - ap) + (nb_ - bp)
    d = np.abs(s)
    return np.asarray(np.where(err == 0, d, ba64.up(d)), dtype=np.float64)


def accumulate(t: np.ndarray, X: np.ndarray, lanes: int = QK) -> np.ndarray:
    """Block sums S[i, j, c] = sum over lanes k of t[i, j, k] * X[j, k, c],
    computed with additions and subtractions only: for k = 0, 1, ..., the
    running sum gets + X where the weight is +1 and - X where it is -1; a
    zero weight is skipped (its lane is masked out, nothing is added). The
    order is left to right in k, the same for every (i, j, c).
    t: (m, nb, 256) int8; X: (nb, 256, c) float64."""
    m, nb, _ = t.shape
    c = X.shape[2]
    S = np.zeros((m, nb, c))
    with np.errstate(over="ignore", invalid="ignore"):
        for k in range(lanes):
            tk = t[:, :, k]
            xk = X[None, :, k, :]
            np.add(S, xk, out=S, where=(tk == 1)[:, :, None])
            np.subtract(S, xk, out=S, where=(tk == -1)[:, :, None])
    return S


def ternary_mm(t: np.ndarray, d: np.ndarray, X: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """y (m, c) = sum_j fl(d[i, j] * S[i, j, :]) summed left to right over the
    blocks j in binary64; S from `accumulate`. X: (n, c) float64."""
    m, nb, _ = t.shape
    c = X.shape[1]
    Xb = np.zeros((nb * QK, c))
    Xb[:n] = X
    S = accumulate(t, Xb.reshape(nb, QK, c), lanes=min(QK, n))
    with np.errstate(over="ignore", invalid="ignore"):
        P = d[:, :, None] * S
        y = P[:, 0, :].copy() if nb else np.zeros((m, c))
        for j in range(1, nb):
            y = y + P[:, j, :]
    return y, S


# ================================================================= engine --
class TernaryEngine(Engine):

    @classmethod
    def describe(cls, base_descriptor: dict, config: dict) -> dict:
        d = copy.deepcopy(base_descriptor)
        d["implementation"]["version"] = D.implementation_version()
        return d

    def __init__(self, descriptor: dict, config: dict | None = None):
        super().__init__(descriptor, config)
        inst = self.config.get("instance", descriptor["name"])
        if inst not in INSTANCES:
            raise ValueError(f"unknown ternary instance {inst!r}")
        self.instance = inst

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

    @staticmethod
    def _bound_opts(params: dict, default: str) -> dict:
        g = params.get("bound_gran", default)
        allowed = ("tensor", "element", "block") if default == "block" else ("tensor", "element")
        if g not in allowed:
            raise InputRefused(f"params.bound_gran must be one of {list(allowed)}")
        return {"out_gran": g, "norm": "max", "block": BLOCK if g == "block" else None}

    def _prov(self, op: str, inputs: list[Value]) -> Prov:
        return Prov("engine-output", producer=self.id, op=op, inputs=tuple(v.digest() for v in inputs))

    def execute(self, call: Call) -> Result:
        t0 = time.perf_counter_ns()
        handler = {"convert": self._convert, "linalg.matvec": self._mm,
                   "linalg.matmul": self._mm}.get(call.op)
        if handler is None:
            raise InputRefused(f"{self.instance} does not implement {call.op}")
        outputs, events, conv, detail = handler(call)
        e = float(sum(energy.digital(c, n, 0) if k == "mul" else energy.digital(c, 0, n)
                      for (c, k), n in events.items()))
        usage = Usage(wall_ns=time.perf_counter_ns() - t0, energy_proxy_j=e, conversions=int(conv),
                      bytes_in=int(sum(_nbytes(v) for v in call.inputs)),
                      bytes_out=int(sum(_nbytes(v) for v in outputs)),
                      detail=dict(detail, energy_model=energy.PROXY_LABEL,
                                  energy_events={f"{c}.{k}": int(n) for (c, k), n in events.items()}))
        return Result(outputs, usage)

    # convert ---------------------------------------------------------------
    def _convert(self, call: Call):
        self._check_inputs(call, 1)
        (v,) = call.inputs
        if len(v.repr.dims) != 2:
            raise InputRefused(f"convert: a matrix is required (one scale per 256 weights of a row), "
                               f"got shape {v.repr.dims}")
        m, n = v.repr.dims
        if m == 0 or n == 0:
            raise InputRefused("convert: empty matrix")
        x = v.denote()
        if not np.all(np.isfinite(x)):
            raise InputRefused("convert: non-finite input has no finite scale")
        try:
            s = absmean_scales(x)
        except OverflowError as e:
            raise InputRefused(f"convert: {e}") from None
        s_el = scales_per_element(s, n)
        q = quantize(x, s_el)
        y = q.astype(np.float64) * s_el                   # exact: q in {-1, 0, 1}, s a binary16 number
        lam = abs_diff_up(x, y)
        bound = propagate("convert", [v], y, LocalError(lam, self._cap("convert")),
                          **self._bound_opts(call.params, "block"))
        rep = Repr("trit5", (m, n), Affine(STYPE, "block", BLOCK, s.reshape(-1)))
        out = Value(rep, np.ascontiguousarray(q), bound, self._prov("convert", [v]))
        nblk = int(s.size)
        zeros = int(np.count_nonzero(q == 0))
        clipped = int(np.count_nonzero((s_el > 0) & (np.abs(x) >= 1.5 * s_el)))
        detail = {"scales": nblk, "zero_blocks": int(np.count_nonzero(s == 0)),
                  "zero_weights": zeros, "zero_fraction": zeros / q.size, "clipped": clipped,
                  "trit5_wire_bytes": int((q.size + 4) // 5 + 2 * nblk),
                  "tq1_0_bytes": nblk * tq1.BLOCK_BYTES, "dense_f16_bytes": int(2 * q.size)}
        events = {("f64", "add"): 2 * q.size, ("f64", "mul"): nblk}
        return [out], events, q.size, detail

    # matvec / matmul ---------------------------------------------------------
    def _block_scales(self, op: str, A: Value) -> np.ndarray:
        """One scale per (row, 256-column) block, as TQ1_0 stores it: the
        AFFINE scale must be constant within each block and a binary16
        number; refused otherwise. No AFFINE: scale 1."""
        m, n = A.repr.dims
        nb = blocks_per_row(n)
        a = A.repr.affine
        if a is None:
            return np.ones((m, nb))
        try:
            ng = granule_count(a.gran, (m, n), a.block)
        except ValueError as e:
            raise InputRefused(f"{op}: A's AFFINE granularity: {e}") from None
        if a.gran not in ("tensor", "block") or a.scales.size != ng:
            raise InputRefused(f"{op}: A's AFFINE has {a.scales.size} scales for {ng} {a.gran} granules")
        if a.gran == "tensor":
            lo = hi = np.full((m, nb), float(a.scales[0]))
        elif a.gran == "block" and tuple(a.block) == BLOCK:          # what convert produces
            lo = hi = a.scales.reshape(m, nb)
        else:
            g = granule_index(a.gran, (m, n), a.block).reshape(m, n)
            s = _blocked(a.scales[g], fill=np.nan)
            with np.errstate(invalid="ignore"):
                lo = np.nanmin(s, axis=2)
                hi = np.nanmax(s, axis=2)
        if not np.all(np.isfinite(lo)) or not np.all(np.isfinite(hi)):
            raise InputRefused(f"{op}: non-finite AFFINE scale")
        if not np.array_equal(lo, hi):
            raise InputRefused(f"{op}: A's scale varies within a 256-weight block of a row "
                               f"(AFFINE {a.gran} {a.block}); TQ1_0 stores one scale per block")
        if not np.array_equal(lo.astype(np.float16).astype(np.float64), lo):
            raise InputRefused(f"{op}: A's scales are not binary16 numbers (stype {a.stype}); "
                               "TQ1_0 stores an fp16 scale")
        return lo

    def _mm(self, call: Call):
        op = call.op
        self._check_inputs(call, 2)
        A, B = call.inputs
        da, db = A.repr.dims, B.repr.dims
        if op == "linalg.matvec":
            if len(da) != 2 or len(db) != 1 or da[1] != db[0]:
                raise InputRefused(f"{op}: shapes {da} x {db}")
            X = B.denote().reshape(-1, 1)
        else:
            if len(da) != 2 or len(db) != 2 or da[1] != db[0]:
                raise InputRefused(f"{op}: shapes {da} x {db}")
            X = B.denote()
        m, n = da
        c = X.shape[1]
        if m == 0 or n == 0 or c == 0:
            raise InputRefused(f"{op}: empty operand")
        q = np.asarray(A.data)
        if q.min() < -1 or q.max() > 1:
            raise InputRefused(f"{op}: A has elements outside {{-1, 0, +1}}")
        d = self._block_scales(op, A)
        # weight memory: TQ1_0 blocks; the computation reads them back from there
        mem = tq1.pack_matrix(q, d)
        t, dm = tq1.unpack_matrix(mem, m, n)
        y, _ = ternary_mm(t, dm, X, n)
        # local error: the binary64 matvec formula on |A^| = |d| |q| (exact) and |x|
        absA = np.abs(scales_per_element(dm, n)) * np.abs(q).astype(np.float64)
        if op == "linalg.matvec":
            y = y[:, 0]
            lam = np.asarray(compose.local_matvec(absA, np.abs(X[:, 0]), "f64"), dtype=np.float64)
        else:
            lam = np.asarray(compose.local_matmul(absA, np.abs(X), "f64"), dtype=np.float64).reshape(m, c)
        lam = np.where(np.isfinite(y), lam, np.inf)
        bound = propagate(op, [A, B], y, LocalError(lam, self._cap(op)), **self._bound_opts(call.params, "tensor"))
        out = Value(Repr("f64", y.shape), np.ascontiguousarray(y, dtype=np.float64), bound, self._prov(op, [A, B]))
        nb = blocks_per_row(n)
        nnz = int(np.count_nonzero(q))
        zeros = q.size - nnz
        events = {("f64", "add"): nnz * c + m * (nb - 1) * c, ("f64", "mul"): m * nb * c}
        detail = {"weight_memory": "TQ1_0", "tq1_0_blocks": int(mem.size),
                  "tq1_0_bytes": int(mem.nbytes), "dense_f16_bytes": int(2 * q.size),
                  "padding_lanes": int(mem.size * QK - q.size),
                  "zero_weights": zeros, "zero_fraction": zeros / q.size,
                  "skipped_lanes": zeros * c, "accumulate_ops": nnz * c,
                  "scale_multiplies": m * nb * c, "block_sum_adds": m * (nb - 1) * c,
                  "accumulation": "binary64, add/subtract only, left to right per block"}
        return [out], events, m * nb * c, detail


def _nbytes(v: Value) -> int:
    """Element bytes as carried on the wire (trit5 packed five per byte) plus
    AFFINE scale bytes."""
    a = v.repr.affine
    el = (v.repr.count + 4) // 5 if v.repr.etype == "trit5" else v.data.nbytes
    return int(el + (a.scales.size * ETYPES[a.stype].size if a is not None else 0))
