"""Low-bit integer engines, emulated: symmetric INT8 and INT4 (instances int8,
int4). See README.md in this directory for the quantization semantics, the
error-model derivations (including the proof that ieee-rn with u = 2^-53
bounds the dequantization), the energy PROXY and the prototype limits.

Operations (eca.engine operation registry):
- convert        f64/f32/f16/bf16 -> i8 values with an eca.xf AFFINE, stype
                 f32: per-row scales (block (1, n)) for matrices by default,
                 per-tensor for vectors. INT4 values ([-7, 7]) are carried in
                 i8: eca.xf draft.2 has no 4-bit etype. Error model family
                 `unknown` (the local error depends on the data-derived
                 scale: no draft.1 family states it); the engine attaches the
                 run-time BA64 bound of eca.formats.quantize_symmetric.
- linalg.matvec  i8 + AFFINE inputs; exact integer accumulation in int64
  linalg.matmul  (with an overflow check), dequantization in binary64;
                 output f64; error model ieee-rn, u = 2^-53.

PROTOTYPE LIMITS: NumPy on the host; integer products and sums are exact, so
the emulation is bit-faithful to an exact-accumulator INT8/INT4 datapath, but
times are Python times. INT4 is packed two per byte only as this engine's
internal memory layout (reported in usage.detail), never on the wire.
Energy is the eca/energy.py PROXY.
"""
from __future__ import annotations

import copy
import math
import time

import numpy as np

from eca import energy, formats
from eca.contracts import descriptors as D
from eca.core import ba64, compose
from eca.core.compose import LocalError, propagate
from eca.core.etypes import ETYPES
from eca.core.value import Affine, Prov, Repr, Value
from eca.engines.api import Call, Engine, Result, Usage

INSTANCES = {"int8": (8, "i8"), "int4": (4, "i4")}      # bits, eca/energy.py class
FLOAT_IN = ["f64", "f32", "f16", "bf16"]
SUBSTRATE = "emulator:lowint"
STYPE = "f32"
ACC_CLASS = "i32"            # PROXY class of the accumulator adds (a hardware INT8 MAC accumulates in int32)
EXACT_STYPES = ("f32", "f16")  # scale products and q*s are exact in binary64 for these
TWO53 = 2 ** 53


class InputRefused(ValueError):
    """v0-prototype refusal (eca.engine draft.1 has no refusal message)."""


# =============================================================== descriptor --
def _poly(*terms) -> dict:
    return {"terms": [{"coef": float(c), "pow": dict(p)} for c, p in terms]}


def _up(c: float) -> float:
    return math.nextafter(float(c), math.inf)


# ns; generous uncalibrated upper bounds: a 50 ms constant for a cold first
# call, size terms about 10x the largest times observed on this host (NumPy's
# int64 matmul has no BLAS path); provenance claimed
TIME = {
    "convert": ((5e7, {}), (3e3, {"n": 1})),
    "linalg.matvec": ((5e7, {}), (2e5, {"n": 1}), (3e3, {"m": 1, "n": 1})),
    "linalg.matmul": ((5e7, {}), (2e5, {"k": 1}), (3e3, {"k": 1, "m": 1, "n": 1})),
}


def _energy_poly(op: str, ecls: str) -> dict:
    imul = energy.DIGITAL[ecls][0]
    iadd = energy.DIGITAL[ACC_CLASS][1]
    fmul = energy.DIGITAL["f64"][0]
    if op == "convert":
        # per element: one binary64 quotient (multiply-class) and one max/round (f32 add-class)
        return _poly((_up(fmul + energy.DIGITAL["f32"][1]), {"n": 1}))
    if op == "linalg.matvec":
        return _poly((_up(imul + iadd), {"m": 1, "n": 1}), (_up(2 * fmul), {"m": 1}))
    if op == "linalg.matmul":
        return _poly((_up(imul + iadd), {"k": 1, "m": 1, "n": 1}), (_up(2 * fmul), {"m": 1, "n": 1}))
    raise KeyError(op)


def _memory_poly(op: str) -> dict:
    """Peak memory (bytes): about 4x the tracemalloc peak observed on this host."""
    if op == "convert":
        return _poly((1e6, {}), (512, {"n": 1}))
    if op == "linalg.matvec":
        return _poly((1e6, {}), (256, {"m": 1}), (256, {"n": 1}), (320, {"m": 1, "n": 1}))
    if op == "linalg.matmul":
        return _poly((1e6, {}), (192, {"k": 1, "m": 1}), (192, {"k": 1, "n": 1}), (192, {"m": 1, "n": 1}))
    raise KeyError(op)


def _cost(op: str, ecls: str) -> dict:
    return {"time_ns": _poly(*TIME[op]), "energy_j": _energy_poly(op, ecls),
            "memory_bytes": _memory_poly(op), "kind": "upper", "provenance": "claimed"}


IEEE_RN_64 = {"family": "ieee-rn",
              # eta = 2^-1075 is not a binary64 number; the descriptor states its BA64 value RU(eta) = 2^-1074
              "params": {"u": 2.0 ** -53, "eta": ba64.ETA64_UP, "subnormals": "gradual"},
              "provenance": "claimed"}


def build_descriptor(instance: str) -> dict:
    bits, ecls = INSTANCES[instance]
    ops = [
        {"op": "convert", "inputs": [{"name": "x", "reprs": FLOAT_IN}], "outputs": [{"name": "y", "reprs": ["i8"]}],
         "error_model": {"family": "unknown", "provenance": "claimed"},
         "cost_model": _cost("convert", ecls), "replay": "seed+version"},
        {"op": "linalg.matvec", "inputs": [{"name": "A", "reprs": ["i8"]}, {"name": "x", "reprs": ["i8"]}],
         "outputs": [{"name": "y", "reprs": ["f64"]}], "error_model": copy.deepcopy(IEEE_RN_64),
         "cost_model": _cost("linalg.matvec", ecls), "replay": "seed+version"},
        {"op": "linalg.matmul", "inputs": [{"name": "A", "reprs": ["i8"]}, {"name": "B", "reprs": ["i8"]}],
         "outputs": [{"name": "C", "reprs": ["f64"]}], "error_model": copy.deepcopy(IEEE_RN_64),
         "cost_model": _cost("linalg.matmul", ecls), "replay": "seed+version"},
    ]
    qmax = formats.qmax_for(bits)
    return {
        "contract": "eca.engine", "version": dict(D.ENGINE_VERSION),
        "id": D.component_id(instance), "name": instance,
        "implementation": {"lineage": D.LINEAGE, "version": D.implementation_version()},
        "substrate": SUBSTRATE, "trust_domain": "local",
        "contracts": copy.deepcopy(D.CONTRACTS_ENGINE),
        "operations": ops,
        "advisory": {
            "format": {"name": instance, "bits": bits, "q_range": [-qmax, qmax], "scale_etype": STYPE,
                       "symmetric": True},
            "carrier": "values travel as eca.xf i8 + AFFINE" + (" (INT4 values in i8: draft.2 has no 4-bit etype)"
                                                                   if bits == 4 else ""),
            "convert": "per-row scales (block (1, n)) for matrices, per-tensor otherwise; params "
                       "{'granularity': 'row'|'column'|'tensor'}; its local error is data-dependent: "
                       "error_model unknown, run-time BA64 bound attached to the value",
            "matvec/matmul inputs": "A's scale must be constant along each row, B's (or x's) along each "
                                    "column (per-tensor, per-row A, per-column B); other granularities are refused",
            "energy": energy.PROXY_LABEL,
            "cost_models": "time_ns and memory_bytes: generous upper bounds for the Python prototype, "
                           "uncalibrated (provenance claimed); energy_j: PROXY event counts x constants",
        },
    }


# ================================================================ kernels --
def abs_denoted(q: np.ndarray, s: np.ndarray, stype, rows: bool) -> np.ndarray:
    """|denoted value| per element: exact for f32/f16 scales (q*s has at
    most 31 significant bits), else rounded up (BA64), so that the local
    error formula is evaluated on upper bounds of |A^|, |B^|. `s` holds one
    scale per row (rows=True) or per column (rows=False); a vector uses s[0]."""
    if q.ndim == 1:
        sm = np.abs(s)[:1]
    else:
        sm = np.abs(s)[:, None] if rows else np.abs(s)[None, :]
    aq = np.abs(q).astype(np.float64)
    if stype in EXACT_STYPES or stype is None:
        return aq * sm
    return np.asarray(ba64.mul_up(aq, np.broadcast_to(sm, aq.shape)), dtype=np.float64)


def k_mm(op: str, qa: np.ndarray, sa: np.ndarray, ta, qb: np.ndarray, sb: np.ndarray, tb):
    """Integer matvec/matmul with per-row scales sa (A) and per-column scales
    sb (B, or one scale for x), then dequantization in binary64.

    Returns (y float64, lam, S): S = qa @ qb exactly (int64; the caller has
    checked k max|qa| max|qb| <= 2^53), y = fl(fl(sa_i sb_j) S_ij) (the
    first product is exact for f32/f16 scales), lam the ieee-rn local error
    with u = 2^-53 on |A^||B^| (README.md: why it bounds the two roundings),
    +inf wherever the proof's hypotheses fail (f64 scales whose product is
    inexact and either underflows or meets k = 1) or y is not finite."""
    k = qa.shape[1]
    S = np.matmul(qa, qb)
    with np.errstate(all="ignore"):
        P = sa[:, None] * sb[None, :] if op == "linalg.matmul" else sa * sb[0]
        y = P * S.astype(np.float64)
    absA = abs_denoted(qa, sa, ta, rows=True)
    absB = abs_denoted(qb, sb, tb, rows=False)
    if op == "linalg.matvec":
        lam = np.asarray(compose.local_matvec(absA, absB.reshape(-1), "f64"), dtype=np.float64)
    else:
        lam = np.asarray(compose.local_matmul(absA, absB, "f64"), dtype=np.float64)
    lam = lam.reshape(y.shape)
    if not ((ta in EXACT_STYPES or ta is None) and (tb in EXACT_STYPES or tb is None)):
        # two roundings are covered only for k >= 2 and a scale product that
        # did not underflow (a product that underflowed to 0 is NOT exact);
        # an exact product (zero scales included) needs neither
        with np.errstate(all="ignore"):
            ok = (np.abs(P) >= 2.0 ** -1022) if k >= 2 else np.zeros(np.shape(P), dtype=bool)
        ok = ok | _product_exact(sa, sb, op)
        lam = np.where(np.broadcast_to(ok, lam.shape), lam, np.inf)
    return y, np.where(np.isfinite(y), lam, np.inf), S


# ================================================================= engine --
class LowIntEngine(Engine):

    @classmethod
    def describe(cls, base_descriptor: dict, config: dict) -> dict:
        d = copy.deepcopy(base_descriptor)
        d["implementation"]["version"] = D.implementation_version()
        return d

    def __init__(self, descriptor: dict, config: dict | None = None):
        super().__init__(descriptor, config)
        inst = self.config.get("instance", descriptor["name"])
        if inst not in INSTANCES:
            raise ValueError(f"unknown lowint instance {inst!r}")
        self.instance = inst
        self.bits, self.ecls = INSTANCES[inst]
        self.qmax = formats.qmax_for(self.bits)
        self.qlo, self.qhi = (-128, 127) if self.bits == 8 else (-8, 7)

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

    def _bound_opts(self, params: dict, default_gran: str = "tensor", default_block=None) -> dict:
        g = params.get("bound_gran", default_gran)
        if g not in ("tensor", "element", default_gran):
            raise InputRefused("params.bound_gran must be 'tensor' or 'element'")
        return {"out_gran": g, "norm": "max", "block": default_block if g == "block" else None}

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
        x = v.denote()
        gran_p = call.params.get("granularity", "row" if x.ndim == 2 else "tensor")
        if gran_p == "tensor":
            kw = {}
        elif gran_p == "row" and x.ndim == 2:
            kw = {"axis": 1}
        elif gran_p == "column" and x.ndim == 2:
            kw = {"axis": 0}
        else:
            raise InputRefused(f"convert: granularity {gran_p!r} needs a matrix ('tensor' works for any rank)")
        if not np.all(np.isfinite(x)):
            raise InputRefused("convert: non-finite input has no finite symmetric scale")
        try:
            q, scales, lam = formats.quantize_symmetric(x, self.bits, scale_type=STYPE, **kw)
        except OverflowError as e:
            raise InputRefused(f"convert: {e}") from None
        gran, blk = formats.quant_granularity(x.shape, kw.get("axis"), None)
        aff = Affine(STYPE, gran, blk, scales)
        rep = Repr("i8", q.shape, aff)
        y = q.astype(np.float64) * scales[_granules(gran, q.shape, blk)].reshape(q.shape)   # exact (<= 31 bits)
        le = LocalError(lam, self._cap("convert"))
        bound = propagate("convert", [v], y, le, **self._bound_opts(call.params, gran, blk))
        out = Value(rep, np.ascontiguousarray(q), bound, self._prov("convert", [v]))
        n = x.size
        packed = (n + 1) // 2 if self.bits == 4 else n
        detail = {"granularity": gran_p, "scales": int(scales.size), "bytes_carried": int(n + 4 * scales.size),
                  "bytes_packed": int(packed + 4 * scales.size)}
        return [out], {("f64", "mul"): n, ("f32", "add"): n}, n, detail

    # matvec / matmul ---------------------------------------------------------
    def _ints(self, op: str, name: str, v: Value) -> np.ndarray:
        q = np.asarray(v.data).astype(np.int64)
        if q.size and (q.min() < self.qlo or q.max() > self.qhi):
            raise InputRefused(f"{op}: input {name} has values outside the {self.instance} range "
                               f"[{self.qlo}, {self.qhi}]")
        return q

    def _scales_along(self, op: str, name: str, v: Value, axis_len: int, axis: int):
        """Per-row (axis=0 for A: one scale per row, constant along columns) or
        per-column (axis=1 for B: one per column, constant along rows) scale
        vector of length axis_len, and the stype. Refuses granularities whose
        scale varies along the summation index."""
        a = v.repr.affine
        dims = v.repr.dims
        if a is None:
            return np.ones(axis_len), None
        if a.gran == "tensor":
            return np.full(axis_len, float(a.scales[0])), a.stype
        if a.gran != "block":
            raise InputRefused(f"{op}: input {name} AFFINE granularity {a.gran!r}")
        if len(dims) == 1:                                    # x of a matvec
            if a.block[0] < dims[0]:
                raise InputRefused(f"{op}: input {name}'s scale varies along the summation index")
            return np.full(axis_len, float(a.scales[0])), a.stype
        bm, bn = a.block
        if axis == 0:                                         # A: need one tile along the columns
            if bn < dims[1]:
                raise InputRefused(f"{op}: input {name}'s scale varies along its rows' summation index "
                                   f"(block {a.block}); use per-row or per-tensor scales")
            return a.scales[np.arange(axis_len) // bm], a.stype
        if bm < dims[0]:                                      # B: need one tile along the rows
            raise InputRefused(f"{op}: input {name}'s scale varies along the summation index (block {a.block}); "
                               f"use per-column or per-tensor scales (convert params {{'granularity': 'column'}})")
        return a.scales[np.arange(axis_len) // bn], a.stype

    def _mm(self, call: Call):
        op = call.op
        self._check_inputs(call, 2)
        A, B = call.inputs
        da, db = A.repr.dims, B.repr.dims
        if op == "linalg.matvec":
            if len(da) != 2 or len(db) != 1 or da[1] != db[0]:
                raise InputRefused(f"{op}: shapes {da} x {db}")
            m, k, n = da[0], da[1], 1
        else:
            if len(da) != 2 or len(db) != 2 or da[1] != db[0]:
                raise InputRefused(f"{op}: shapes {da} x {db}")
            m, k, n = da[0], da[1], db[1]
        qa = self._ints(op, "A", A)
        qb = self._ints(op, "B" if op == "linalg.matmul" else "x", B)
        sa, ta = self._scales_along(op, "A", A, m, 0)
        sb, tb = self._scales_along(op, "B" if op == "linalg.matmul" else "x", B, n, 1)
        # exact integer accumulation: |S| <= k max|qa| max|qb| <= 2^53 < 2^63 (checked)
        amax = int(np.abs(qa).max()) if qa.size else 0
        bmax = int(np.abs(qb).max()) if qb.size else 0
        if k * amax * bmax > TWO53:
            raise InputRefused(f"{op}: integer accumulation could exceed 2^53 (k={k}): not exact in binary64")
        detail = {}
        if self.bits == 4:
            # engine memory layout: two INT4 values per byte (emulation reads them back)
            pa, pb = formats.pack_int4(qa), formats.pack_int4(qb)
            qa = formats.unpack_int4(pa, qa.size).astype(np.int64).reshape(qa.shape)
            qb = formats.unpack_int4(pb, qb.size).astype(np.int64).reshape(qb.shape)
            detail.update(bytes_packed=int(pa.size + pb.size), bytes_carried=int(A.data.nbytes + B.data.nbytes))
        else:
            detail.update(bytes_packed=int(A.data.nbytes + B.data.nbytes),
                          bytes_carried=int(A.data.nbytes + B.data.nbytes))
        y, lam, S = k_mm(op, qa, sa, ta, qb, sb, tb)
        le = LocalError(lam, self._cap(op))
        bound = propagate(op, [A, B], y, le, **self._bound_opts(call.params))
        out = Value(Repr("f64", y.shape), np.ascontiguousarray(y, dtype=np.float64), bound, self._prov(op, [A, B]))
        macs = m * k * n
        outs = m * n
        events = {(self.ecls, "mul"): macs, (ACC_CLASS, "add"): macs, ("f64", "mul"): 2 * outs}
        detail.update(accumulator="int64 exact", max_abs_sum=int(np.abs(S).max()) if S.size else 0)
        return [out], events, outs, detail


def _nbytes(v: Value) -> int:
    """Element bytes plus AFFINE scale bytes, as carried."""
    a = v.repr.affine
    return v.data.nbytes + (a.scales.size * ETYPES[a.stype].size if a is not None else 0)


def _granules(gran, dims, blk):
    from eca.core.value import granule_index
    return granule_index(gran, tuple(dims), blk)


def _product_exact(sa: np.ndarray, sb: np.ndarray, op: str) -> np.ndarray:
    """Elementwise: is fl(sa*sb) the exact product? (math.fma residual; only
    used for f64 scales, whose products may round)."""
    if op == "linalg.matmul":
        A, B = np.broadcast_arrays(sa[:, None], sb[None, :])
    else:
        A, B = sa, np.full_like(sa, sb[0])
    out = np.zeros(A.shape, dtype=bool)
    for idx in np.ndindex(A.shape):
        a, b = float(A[idx]), float(B[idx])
        p = a * b
        # fma(a, b, -p) is the exact residual when it does not underflow; require a normal p for that
        out[idx] = (p == 0 and (a == 0 or b == 0)) or (abs(p) >= 2.0 ** -969 and math.fma(a, b, -p) == 0)
    return out
