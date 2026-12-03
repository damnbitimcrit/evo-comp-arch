"""Composition of uncertainty bounds (eca.spec.uncertainty 1.0.0-draft.3,
sections 5, 6 and 8), vectorized, under BA64 (`eca.core.ba64`).

Two layers:

1. **Rule functions** with the same names, arguments and canonical evaluation
   order as the Formal reference (`eca.formalref.uncertainty()`), vectorized
   over NumPy arrays: local errors of binary arithmetic (6.2), R-ADD, R-MUL,
   R-MATVEC (componentwise and normwise), R-CONVERT, quantization, the
   section 5 conversions, Rule 6.3, R-PROB, R-PROB-IND, R-MOMENTS, the linear
   solve bounds (6.3), R-SELECT and Definition 8.5. Wherever the reference
   defines a function, the result here is bit-identical to it (on NaN-free
   inputs; see "NaN" below), and a vectorized call raises `Inapplicable` iff
   the reference raises for at least one element. `tests/test_compose.py`
   checks both against the reference and the conformance vectors.

2. **Bound-level helpers** for the coordinator, engines and verifiers:
   `element_abs`, `propagate`, `implies`, plus the granule conversions.

API CONTRACT of `propagate` (fixed):

    propagate(op, inputs, y, lam, *, out_gran="tensor", norm="max", block=None,
              mtype="f64", op_params=None) -> Bound

Builds the end-to-end bound of an engine output from
  - `op`: an operation-registry name ('arith.add', 'arith.mul',
    'linalg.matvec', 'linalg.matmul', 'convert'); any other op (including
    'linalg.solve' and x- ops) gets no propagation: the result is the local
    bound if every input is exact, else `unknown` (forward);
  - `inputs`: the input Values in operand order (their bounds are the
    propagated part);
  - `y`: the output's denoted values as float64, shape = output dims;
  - `lam`: the engine's LOCAL error (uncertainty 6.1), either
      * a LocalError (element-wise absolute magnitudes + derivation, and for
        probabilistic local errors a failure probability delta, scope joint), or
      * None, meaning the engine states no local bound -> result `unknown`.
The result is `abs` (or `prob.abs`, scope joint, when any input or the local
error is probabilistic, by R-PROB) in the requested granularity and norm,
derivation = min over inputs, local error and the rule (Rule 4.1). Inputs
with `unknown` or `dist.moments` bounds give `unknown` (v1 refuses moments
without an explicit conversion). Backward-sense inputs give `unknown`.
Exact inputs contribute nothing.

How the pieces are chained (pinned bit for bit by tests/test_compose.py):
each input bound -> element magnitudes (`element_abs`: C5a for rel, then
C4a); the rule's reference function on those magnitudes (an exact input in
a mixed call enters with zero magnitudes, exactly as the reference rule
would take it; a zero term still costs one upward rounding); Rule 1.4; C4b
to the requested granularity and norm (at element granularity the element
magnitudes are kept as they are); delta by R-PROB over the probabilistic
inputs in operand order (C7b for scope each), then the local error's.
When every input is exact (and no DAZ conversion applies) the result is
the local error alone, as in the first version. delta >= 1 gives `unknown`.

`op_params` (optional): `{"subnormals": "ftz+daz", "format": <name>}` says
the engine reads subnormal inputs of that format as 0 (denormals-are-zero).
`propagate` then applies the spec's DAZ input conversion (6.2: each
subnormal input element is read as 0 and its bound grows by 2^emin) before
the rule, also for exact inputs, and `lam` must be the engine's `ftz` local
error on the *read* inputs, which is what
`local_add/local_mul/local_matvec(..., "ftz+daz")` compute (for matvec, on
the read matrix and vector: `daz_read` gives them). Other keys are ignored.
The engine descriptor (eca.engine draft.1) cannot state the subnormal mode
yet (friction F-U2), so the caller passes it here.

Shapes: matvec A (m,n) x (n,) -> (m,); matmul (m,k) x (k,n) -> (m,n),
composed column by column (eca.engine section 5: "matmul per column");
add/mul two inputs of the output's shape (no broadcasting); convert one input.

NaN. Rule 1.4: a granule that contains a NaN or an infinity carries +inf.
`propagate` and `element_abs` enforce it (on outputs, and on every output
element that depends on a non-finite input element). The rule functions
mirror the reference on NaN except where the reference uses Python's
order-dependent `max`/`min` (`c4b` with `max`, `conjunction`, and the max
norms in ba64): there a NaN magnitude reads as +inf (Rule 7.1 item 6).

PROTOTYPE LIMITS (labelled): bounds are computed in binary64 on the host
(the BA64 profile itself, checked at import); canonical sums are O(n) loops
in Python/NumPy, so speed is Python speed; the engines whose local errors
these rules consume are emulated, and their noise is emulated noise.
"""
from __future__ import annotations

import functools
import math
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Sequence

import numpy as np

from . import ba64
from .ba64 import ETA64_UP, INF, U64, Inapplicable
from .etypes import ETYPES
from .value import DERIVATIONS, Bound, Value, derivation_min, granule_count, granule_index

__all__ = [
    "Inapplicable", "LocalError", "BinaryFormat", "FORMATS", "get_format",
    "BINARY64", "BINARY32", "BINARY16", "BFLOAT16", "E4M3", "E5M2", "SUBNORMAL_MODES",
    "local_add", "local_mul", "local_matvec", "local_matmul", "is_subnormal", "daz_read",
    "r_add", "r_mul", "r_matvec", "r_matmul", "r_matvec_norm_inf", "r_matvec_norm_2",
    "entrywise_to_induced_inf", "r_convert", "convert_local", "quantize_local",
    "c3", "c4a", "c4b", "c5a", "c5b", "c7b", "c9a", "c9b", "ERFC_K_SQRT2_UP",
    "conjunction", "r_prob_delta", "r_prob_ind_delta", "r_moments",
    "residual_rn", "residual_bound_inf", "backward_error_inf", "inv_theta_inf",
    "inv_norm_bound_certified_inf", "solve_forward_bound_inf",
    "select_delta", "reliability_evidence",
    "granule_sizes", "granules_to_elements", "elements_to_granules",
    "granule_norm_up", "granule_norm_down", "value_abs_up", "value_abs_down",
    "element_abs", "joint_delta", "propagate", "implies",
]

SUBNORMAL_MODES = ("gradual", "ftz", "ftz+daz")
_DET_KINDS = ("exact", "abs", "rel")
_PROB_KINDS = ("prob.abs", "prob.rel")


def _a(x) -> np.ndarray:
    return np.asarray(x, dtype=np.float64)


def _out(r):
    r = np.asarray(r)
    return r if r.ndim else float(r)


# =============================================================================
# Local error as stated by an engine
# =============================================================================

@dataclass
class LocalError:
    """An engine's local error on the inputs it actually received:
    |y_i - f(received inputs)_i| <= eps[i] for every element (with
    probability >= 1 - delta jointly over all elements, if delta is set).

    `eps` may contain +inf (no statement about that element). A NaN entry is
    read as +inf by `propagate` (Rule 7.1 item 6). An engine whose error
    model states a per-element probability (eca.engine family `empirical`,
    scope `each`) converts it with `LocalError.from_each` (C7b)."""
    eps: np.ndarray            # float64, shape = output dims, >= 0, may be +inf
    derivation: str            # claimed | modelled | measured | certified
    delta: float | None = None # None: deterministic

    def __post_init__(self):
        self.eps = np.asarray(self.eps, dtype=np.float64)
        if self.derivation not in DERIVATIONS:
            raise ValueError(f"unknown derivation {self.derivation!r}")
        if np.any(self.eps < 0):
            raise ValueError("local error magnitudes must be >= 0")
        if self.delta is not None:
            d = float(self.delta)
            if not (0.0 <= d <= 1.0):
                raise ValueError("delta must be in [0, 1]")

    @classmethod
    def from_each(cls, eps, derivation: str, delta_each: float) -> "LocalError":
        """Per-element probability (scope each) -> joint over all |I|
        elements by the union bound (C7b): delta = |I| * delta_each, BA64."""
        e = np.asarray(eps, dtype=np.float64)
        n = int(e.size) if e.ndim else 1
        return cls(e, derivation, min(1.0, c7b(delta_each, n)))


# =============================================================================
# Formats (section 6.2)
# =============================================================================

@dataclass(frozen=True)
class BinaryFormat:
    """A binary floating-point format with round-to-nearest-even, as the
    reference's BinaryFormat. p: precision (implicit bit included); emin:
    exponent of the smallest normal; max_finite: largest finite value."""
    name: str
    p: int
    emin: int
    emax: int
    max_finite: Fraction
    has_inf: bool = True
    # BA64 constants (Rule 7.1 item 5), filled in __post_init__.
    u_up: float = field(init=False, repr=False, compare=False)
    eta_up: float = field(init=False, repr=False, compare=False)
    tiny_up: float = field(init=False, repr=False, compare=False)
    tiny_f: float = field(init=False, repr=False, compare=False)
    threshold_down: float = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "max_finite", Fraction(self.max_finite))
        object.__setattr__(self, "u_up", ba64.const_up(self.u))
        object.__setattr__(self, "eta_up", ba64.const_up(self.eta))
        object.__setattr__(self, "tiny_up", ba64.const_up(self.tiny))
        object.__setattr__(self, "tiny_f", float(self.tiny))     # a power of two: exact
        object.__setattr__(self, "threshold_down", ba64.const_down(self.overflow_threshold))

    @property
    def u(self) -> Fraction:
        return Fraction(1, 2 ** self.p)

    @property
    def eta(self) -> Fraction:
        """Half the subnormal spacing, 2^(emin - p)."""
        return Fraction(2) ** (self.emin - self.p)

    @property
    def tiny(self) -> Fraction:
        """Smallest normal number, 2^emin."""
        return Fraction(2) ** self.emin

    @property
    def ulp_max(self) -> Fraction:
        return Fraction(2) ** (self.emax - self.p + 1)

    @property
    def overflow_threshold(self) -> Fraction:
        """RN does not overflow or saturate iff |x| < max_finite + ulp_max/2."""
        return self.max_finite + self.ulp_max / 2


def _ieee(name: str, p: int, emin: int, emax: int) -> BinaryFormat:
    return BinaryFormat(name, p, emin, emax, (2 - Fraction(2) ** (1 - p)) * Fraction(2) ** emax)


BINARY64 = _ieee("binary64", 53, -1022, 1023)
BINARY32 = _ieee("binary32", 24, -126, 127)
BINARY16 = _ieee("binary16", 11, -14, 15)
BFLOAT16 = _ieee("bfloat16", 8, -126, 127)
# OCP FP8 E4M3: no infinity, S.1111.111 is NaN, largest finite 448 (as the
# reference). E5M2 is IEEE-like (infinities, largest finite 57344). The
# reference defines E4M3 only; E5M2 here is built with the same constructor
# as its IEEE formats [unverified: the OCP FP8 specification was not read].
E4M3 = BinaryFormat("e4m3", 4, -6, 8, Fraction(448), has_inf=False)
E5M2 = _ieee("e5m2", 3, -14, 15)

FORMATS: dict[str, BinaryFormat] = {f.name: f for f in (BINARY64, BINARY32, BINARY16, BFLOAT16, E4M3, E5M2)}
_ALIASES = {"f64": "binary64", "f32": "binary32", "f16": "binary16", "bf16": "bfloat16",
            "fp8-e4m3": "e4m3", "fp8-e5m2": "e5m2", "e4m3fn": "e4m3"}


def get_format(fmt) -> BinaryFormat:
    """A BinaryFormat from a name, an alias (f64, f32, f16, bf16), one of
    ours, or any object with the reference BinaryFormat's fields."""
    if isinstance(fmt, BinaryFormat):
        return fmt
    if isinstance(fmt, str):
        name = _ALIASES.get(fmt, fmt)
        if name not in FORMATS:
            raise ValueError(f"unknown binary format {fmt!r}")
        return FORMATS[name]
    try:
        return BinaryFormat(fmt.name, fmt.p, fmt.emin, fmt.emax, fmt.max_finite, fmt.has_inf)
    except AttributeError:
        raise ValueError(f"not a binary format: {fmt!r}") from None


def _eta_mode(f: BinaryFormat, subnormals: str) -> float:
    """Additive underflow term per operation: eta (gradual), 2^emin (ftz, ftz+daz)."""
    if subnormals == "gradual":
        return f.eta_up
    if subnormals in ("ftz", "ftz+daz"):
        return f.tiny_up
    raise ValueError(f"unknown subnormals mode {subnormals!r}")


# =============================================================================
# Local error models (section 6.2)
# =============================================================================

def local_add(y_hat, fmt=BINARY64, subnormals: str = "gradual"):
    """gradual: u|y|. ftz, ftz+daz: u|y| + 2^emin. Valid only without overflow."""
    f = get_format(fmt)
    lam = ba64.mul_up(f.u_up, np.abs(_a(y_hat)))
    if subnormals == "gradual":
        return lam
    return ba64.add_up(lam, _eta_mode(f, subnormals))


def local_mul(y_hat, fmt=BINARY64, subnormals: str = "gradual"):
    """u|y| + eta (gradual) or u|y| + 2^emin (ftz, ftz+daz)."""
    f = get_format(fmt)
    eta = _eta_mode(f, subnormals)
    return ba64.add_up(ba64.mul_up(f.u_up, np.abs(_a(y_hat))), eta)


def _gamma_tail(n: int, f: BinaryFormat, subnormals: str) -> tuple[float, float]:
    g = ba64.gamma_up(n, f.u_up)
    tail = ba64.mul_up(ba64.mul_up(float(n), _eta_mode(f, subnormals)), ba64.add_up(1.0, g))
    return g, tail


def local_matvec(A, x, fmt=BINARY64, subnormals: str = "gradual") -> np.ndarray:
    """Lambda = gamma_n |A||x| + n eta' (1 + gamma_n), componentwise; any
    summation order, with or without FMA (section 6.2)."""
    f = get_format(fmt)
    x = _a(x).reshape(-1)
    A = ba64._mat(A, x.size)
    n = x.size
    g, tail = _gamma_tail(n, f, subnormals)
    s = ba64.matvec_up(np.abs(A), np.abs(x))
    return np.atleast_1d(ba64.add_up(ba64.mul_up(g, s), tail))


def local_matmul(A, B, fmt=BINARY64, subnormals: str = "gradual") -> np.ndarray:
    """local_matvec applied to every column of B (eca.engine: matmul per column)."""
    f = get_format(fmt)
    A = ba64._mat(A)
    B = ba64._mat(B, None)
    if A.shape[1] != B.shape[0]:
        raise ValueError(f"matmul shapes {A.shape} x {B.shape}")
    g, tail = _gamma_tail(A.shape[1], f, subnormals)
    S = _matmul_up(np.abs(A), np.abs(B))
    return np.asarray(ba64.add_up(ba64.mul_up(g, S), tail)).reshape(A.shape[0], B.shape[1])


def _matmul_up(M, N) -> np.ndarray:
    """Canonical upper-bound matrix product: (MN)_ij = sum_up_k mul_up(M_ik, N_kj)."""
    return _matmul_directed(M, N, up=True)


def _matmul_down(M, N) -> np.ndarray:
    """Canonical lower-bound matrix product: (MN)_ij = sum_down_k mul_down(M_ik, N_kj)."""
    return _matmul_directed(M, N, up=False)


def _matmul_directed(M, N, up: bool) -> np.ndarray:
    M = _a(M)
    N = _a(N)
    m, k = M.shape
    n = N.shape[1]
    if k == 0:
        return np.zeros((m, n))
    if not (np.all(np.isfinite(M)) and np.all(np.isfinite(N))):
        # General path: Rule 7.1 item 6 per operation (0 * inf, NaN).
        mul = ba64.mul_up if up else ba64.mul_down
        add = ba64.add_up if up else ba64.add_down
        acc = np.asarray(mul(M[:, 0:1], N[0:1, :]), dtype=np.float64).reshape(m, n)
        for j in range(1, k):
            acc = np.asarray(add(acc, mul(M[:, j:j + 1], N[j:j + 1, :]))).reshape(m, n)
        return acc
    # Finite inputs: no product is NaN (no 0 * inf), and no NaN can arise in
    # the sum either. Upward, every term and partial sum is >= -MAX after
    # nextafter (up(-inf) = -MAX), so +inf never meets -inf; downward,
    # symmetrically, everything is <= MAX. nextafter alone then gives up()
    # and down() exactly, so the per-step masks are not needed. Same bits as
    # the general path (tests/test_compose.py::test_directed_matmul_paths_bit_for_bit,
    # with products overflowing to +-inf).
    d = INF if up else -INF
    with np.errstate(all="ignore"):
        acc = np.nextafter(M[:, 0:1] * N[0:1, :], d)
        for j in range(1, k):
            acc = np.nextafter(acc + np.nextafter(M[:, j:j + 1] * N[j:j + 1, :], d), d)
    return acc


def is_subnormal(x, fmt=BINARY64):
    """x != 0 and |x| < 2^emin of fmt. Non-finite x is not subnormal (the
    reference's scalar version raises on inf/NaN instead; see F-U4)."""
    f = get_format(fmt)
    x = _a(x)
    return _out_bool((x != 0) & (np.abs(x) < f.tiny_f))


def _out_bool(r):
    r = np.asarray(r)
    return r if r.ndim else bool(r)


def daz_read(x_hat, alpha, fmt=BINARY64):
    """DAZ as an input R-CONVERT (section 6.2): a subnormal input is read as
    0 and its bound becomes 2^emin + alpha. Returns (read value, its bound)."""
    f = get_format(fmt)
    x = _a(x_hat)
    al = _a(alpha)
    sub = np.asarray(is_subnormal(x, f))
    xr = np.where(sub, 0.0, x)
    ar = np.where(sub, ba64.add_up(f.tiny_up, al), al) if np.any(sub) else al.copy()
    return _out(xr), _out(ar)


# =============================================================================
# Composition rules, elementwise abs (section 6.2)
# =============================================================================

def r_add(lam, alpha, beta):
    """R-ADD: (lambda + alpha) + beta."""
    return ba64.add_up(ba64.add_up(lam, alpha), beta)


def r_mul(lam, a_hat, b_hat, alpha, beta):
    """R-MUL: ((lambda + |a|beta) + |b|alpha) + alpha beta."""
    s = ba64.add_up(lam, ba64.mul_up(np.abs(_a(a_hat)), beta))
    s = ba64.add_up(s, ba64.mul_up(np.abs(_a(b_hat)), alpha))
    return ba64.add_up(s, ba64.mul_up(alpha, beta))


def r_matvec(Lam, A_hat, x_hat, EA, beta) -> np.ndarray:
    """R-MATVEC componentwise: ((Lam + |A|beta) + EA|x|) + EA beta."""
    x = _a(x_hat).reshape(-1)
    A = ba64._mat(A_hat, x.size)
    E = ba64._mat(EA, x.size)
    b = _a(beta).reshape(-1)
    t1 = ba64.matvec_up(np.abs(A), b)
    t2 = ba64.matvec_up(E, np.abs(x))
    t3 = ba64.matvec_up(E, b)
    L = _a(Lam).reshape(-1)
    return np.atleast_1d(ba64.add_up(ba64.add_up(ba64.add_up(L, t1), t2), t3))


def r_matmul(Lam, A_hat, B_hat, EA, EB) -> np.ndarray:
    """R-MATVEC for every column j of B (matmul per column):
    ((Lam + |A| EB) + EA |B|) + EA EB, entrywise canonical products."""
    A = ba64._mat(A_hat)
    B = ba64._mat(B_hat)
    t1 = _matmul_up(np.abs(A), _a(EB))
    t2 = _matmul_up(_a(EA), np.abs(B))
    t3 = _matmul_up(_a(EA), _a(EB))
    L = _a(Lam).reshape(t1.shape)
    return np.asarray(ba64.add_up(ba64.add_up(ba64.add_up(L, t1), t2), t3)).reshape(t1.shape)


def r_matvec_norm_inf(Lam, A_hat, x_hat, eps_A: float, beta: float) -> float:
    """||y - A*x*||_inf <= (||Lam|| + ||A|| beta) + eps_A (||x|| + beta)."""
    s = ba64.add_up(ba64.norm_up(Lam, "max"), ba64.mul_up(ba64.mat_inf_up(A_hat), beta))
    return float(ba64.add_up(s, ba64.mul_up(eps_A, ba64.add_up(ba64.norm_up(x_hat, "max"), beta))))


def r_matvec_norm_2(Lam, A_hat, x_hat, eps_A_fro: float, beta: float) -> float:
    """||y - A*x*||_2 <= (||Lam||_2 + ||A||_F beta) + eps_A (||x||_2 + beta)."""
    s = ba64.add_up(ba64.norm_up(Lam, "l2"), ba64.mul_up(ba64.mat_fro_up(A_hat), beta))
    return float(ba64.add_up(s, ba64.mul_up(eps_A_fro, ba64.add_up(ba64.norm_up(x_hat, "l2"), beta))))


def entrywise_to_induced_inf(norm: str, eps, n: int):
    """Entrywise tensor bound on an m x n matrix -> bound on ||dA||_inf."""
    if norm == "max":
        return ba64.mul_up(float(n), eps)
    if norm == "l2":
        return ba64.mul_up(ba64.sqrt_up(float(n)), eps)
    if norm == "l1":
        return _out(_a(eps).copy())
    raise ValueError(norm)


# =============================================================================
# R-CONVERT (section 6.2)
# =============================================================================

def r_convert(lam, alpha):
    """R-CONVERT: f = identity, so the bound is lambda + alpha."""
    return ba64.add_up(lam, alpha)


def convert_local(x_hat, y_hat, fmt):
    """lambda for y = RN_t(x) into format t: u_t|y| + eta_t only without
    overflow or saturation, checked on the converted value:
    |x| < max_t + ulp_t/2. A saturated or overflowed element gets +inf."""
    f = get_format(fmt)
    x = _a(x_hat)
    y = _a(y_hat)
    bad = ~np.isfinite(y) | ~(np.abs(x) < f.threshold_down)
    lam = _a(ba64.add_up(ba64.mul_up(f.u_up, np.abs(y)), f.eta_up))
    return _out(np.where(bad, INF, lam))


def quantize_local(x_hat, s, quotient: str = "exact", y_hat=None):
    """lambda for y = q*s with q = round(x/s), no clipping.

    quotient="exact": q nearest the exact x/s: lambda = s/2.
    quotient="binary64": q = round(fl(x/s)): lambda = s/2 + u|x| + s eta.
    y_hat given: the dequantized value is fl(q*s); u|y| + eta is added.
    (binary64 quotient and dequantization only, as the reference.)"""
    lam = ba64.mul_up(0.5, s)
    if quotient == "binary64":
        lam = ba64.add_up(ba64.add_up(lam, ba64.mul_up(U64, np.abs(_a(x_hat)))), ba64.mul_up(s, ETA64_UP))
    elif quotient != "exact":
        raise ValueError(quotient)
    if y_hat is not None:
        lam = ba64.add_up(lam, ba64.add_up(ba64.mul_up(U64, np.abs(_a(y_hat))), ETA64_UP))
    return lam


# =============================================================================
# Section 5: implication between bounds
# =============================================================================

def _nan_to_inf(e) -> np.ndarray:
    e = _a(e)
    return np.where(np.isnan(e), INF, e)


def c3(eps, nu_from: str, nu_to: str, m):
    """abs_nu(eps) => abs_nu'(c eps) on a granule of m elements (Lemma 2.3).
    `m` may be an array (one size per granule)."""
    if nu_from == nu_to or (nu_from, nu_to) in (("l1", "l2"), ("l1", "max"), ("l2", "max")):
        return _out(_a(eps).copy())
    if (nu_from, nu_to) in (("max", "l2"), ("l2", "l1")):
        return ba64.mul_up(ba64.sqrt_up(_a(m)), eps)
    if (nu_from, nu_to) == ("max", "l1"):
        return ba64.mul_up(_a(m), eps)
    raise ValueError((nu_from, nu_to))


def c4a(kind: str, eps_g: float, size: int) -> np.ndarray:
    """Granule -> element: each element gets eps_g. abs and prob.abs only
    (delta and scope unchanged); rel and prob.rel go through C5a first."""
    if kind not in ("exact", "abs", "prob.abs"):
        raise Inapplicable(f"C4a does not apply to {kind}: apply C5a first")
    return np.full(int(size), float(eps_g))


def _c4b_check(kind: str, scope: str | None) -> None:
    if kind == "prob.abs":
        if scope != "joint":
            raise Inapplicable("C4b needs scope joint: apply C7b first")
    elif kind not in ("exact", "abs"):
        raise Inapplicable(f"C4b does not apply to {kind}")


def _first_max(e: np.ndarray) -> float:
    """Python's max() of NaN-free floats: the first maximal element (so
    signed zeros come out as the reference's); NaN reads as +inf."""
    if e.size == 0:
        return 0.0
    if np.any(np.isnan(e)):
        return INF
    return float(e[int(np.argmax(e))])


def c4b(kind: str, eps_elems, nu: str, scope: str | None = None) -> float:
    """Element -> coarser granule. abs, or prob.abs with scope joint; scope
    each goes through C7b first."""
    _c4b_check(kind, scope)
    e = _a(eps_elems).reshape(-1)
    if nu == "max":
        return _first_max(e)
    if nu == "l1":
        return float(ba64.sum_up(e))
    if nu == "l2":
        return float(ba64.sqrt_up(ba64.sum_up(ba64.mul_up(e, e))))
    raise ValueError(nu)


def c5a(eps, vnorm_up, inapplicable: str = "raise"):
    """rel(eps) => abs(eps nu(v)/(1 - eps)); nu(v) as an upper bound.
    inapplicable="raise" (the reference's behaviour; raises if any granule
    has eps >= 1) or "inf" (that granule gets +inf, which any bound implies)."""
    e = _a(eps)
    ok = e < 1
    if not np.all(ok):
        if inapplicable == "raise":
            raise Inapplicable("C5a needs eps < 1")
        e1 = np.where(ok, e, 0.0)
        r = _a(ba64.div_up(ba64.mul_up(e1, vnorm_up), ba64.sub_down(1.0, e1)))
        return _out(np.where(ok, r, INF))
    return ba64.div_up(ba64.mul_up(e, vnorm_up), ba64.sub_down(1.0, e))


def c5b(eps, vnorm_down, inapplicable: str = "raise"):
    """abs(eps) => rel(eps/(nu(v) - eps)); nu(v) as a lower bound.
    inapplicable: as for c5a."""
    e = _a(eps)
    vn = _a(vnorm_down)
    ok = vn > e
    if not np.all(ok):
        if inapplicable == "raise":
            raise Inapplicable("C5b needs nu(v) > eps")
        e1 = np.where(ok, e, 0.0)
        vn1 = np.where(ok, vn, 1.0)
        r = _a(ba64.div_up(e1, ba64.sub_down(vn1, e1)))
        return _out(np.where(ok, r, INF))
    return ba64.div_up(e, ba64.sub_down(vn, e))


def c7b(delta, n_granules):
    """scope each -> joint: |G| delta (union bound)."""
    return ba64.mul_up(_a(n_granules), delta)


def c9a(mu, sigma, k):
    """Chebyshev: eps = mu + k sigma, delta = 1/(k k), any k > 0."""
    if not np.all(_a(k) > 0):
        raise Inapplicable("C9a needs k > 0")
    return ba64.add_up(mu, ba64.mul_up(k, sigma)), ba64.div_up(1.0, ba64.mul_down(k, k))


# Least binary64 >= erfc(k/sqrt 2), uncertainty section 5 table (tests check
# it equals the reference's certified table).
ERFC_K_SQRT2_UP = {
    1: float.fromhex("0x1.44ed0bb7cb20cp-2"),
    2: float.fromhex("0x1.74bcf82c9d860p-5"),
    3: float.fromhex("0x1.61de1f985b5d7p-9"),
    4: float.fromhex("0x1.09ad7954afff8p-14"),
    5: float.fromhex("0x1.33ca2f2133831p-21"),
    6: float.fromhex("0x1.0f30ef0092d49p-29"),
    7: float.fromhex("0x1.683c36759a445p-39"),
    8: float.fromhex("0x1.669d2c90d55cfp-50"),
}


def c9b(mu, sigma, k: int, lam_round):
    """family=gaussian (pre-rounding error) => prob.abs, scope each:
    eps = (mu + k sigma) + lambda_round, delta = E_k. Derivation at most modelled."""
    if k not in ERFC_K_SQRT2_UP:
        raise Inapplicable("C9b: k must be one of 1..8")
    eps = ba64.add_up(ba64.add_up(mu, ba64.mul_up(float(k), sigma)), lam_round)
    return eps, ERFC_K_SQRT2_UP[k], "modelled"


# =============================================================================
# Rule 6.3 and section 6.5
# =============================================================================

def conjunction(kind: str, eps1, eps2, delta1: float = 0.0, delta2: float = 0.0, scope: str = "joint"):
    """Granule-wise minimum of two bounds on the same value, same form.
    exact/abs/rel: (min, 0). prob.*: (min, delta1 + delta2), scope joint
    (scope each goes through C7b first). A NaN magnitude reads as +inf."""
    a = _nan_to_inf(eps1).reshape(-1)
    b = _nan_to_inf(eps2).reshape(-1)
    if a.size != b.size:
        raise ValueError("conjunction needs the same number of granules")
    mins = np.where(b < a, b, a)          # Python's min(a, b), element by element
    if kind in _DET_KINDS:
        return mins, 0.0
    if kind in _PROB_KINDS:
        if scope != "joint":
            raise Inapplicable("Rule 6.3 on prob needs scope joint: apply C7b first")
        return mins, float(ba64.add_up(delta1, delta2))
    raise Inapplicable(f"Rule 6.3 not defined for {kind}")


def r_prob_delta(deltas: Sequence[float]) -> float:
    """R-PROB: sum of the inputs' and the local error's delta (union bound)."""
    return float(ba64.sum_up(_a(list(deltas)).reshape(-1)))


def r_prob_ind_delta(deltas: Sequence[float]) -> float:
    """R-PROB-IND: 1 - prod(1 - delta_k). Derivation at most modelled; only
    for inputs with pairwise disjoint noise-source sets."""
    p = None
    for d in deltas:
        f = ba64.sub_down(1.0, float(d))
        p = f if p is None else ba64.mul_down(p, f)
    return float(ba64.sub_up(1.0, 1.0 if p is None else p))


def r_moments(c, mu, sigma, L: float = 0.0, uncorrelated: str | None = None,
              local_independent: bool = False) -> dict:
    """R-MOMENTS for y = sum_j c_j x_j, exact c_j (same contract as the
    reference: L bounds |lambda| for every outcome; uncorrelated None,
    'within-value' or 'disjoint-src'; output corr is always 'any')."""
    c = np.abs(_a(c)).reshape(-1)
    mu_y = ba64.add_up(ba64.sum_up(_a(ba64.mul_up(c, _a(mu).reshape(-1))).reshape(-1)), L)
    t = _a(ba64.mul_up(c, _a(sigma).reshape(-1))).reshape(-1)
    if uncorrelated is None:
        s = ba64.sum_up(t)
    elif uncorrelated in ("within-value", "disjoint-src"):
        s = ba64.sqrt_up(ba64.sum_up(_a(ba64.mul_up(t, t)).reshape(-1)))
    else:
        raise ValueError(uncorrelated)
    if local_independent:
        sigma_y = ba64.sqrt_up(ba64.add_up(ba64.mul_up(s, s), ba64.mul_up(L, L)))
    else:
        sigma_y = ba64.add_up(s, L)
    cap = "modelled" if (uncorrelated == "disjoint-src" or local_independent) else None
    return {"mu": float(mu_y), "sigma": float(sigma_y), "corr": "any", "family": "any", "derivation_cap": cap}


# =============================================================================
# Linear solve (section 6.3)
# =============================================================================

def residual_rn(A_hat, b_hat, x_hat) -> np.ndarray:
    """r_hat = b - A x in RN, canonical order: the row's dot product first
    (increasing index, no FMA), then one subtraction."""
    x = _a(x_hat).reshape(-1)
    A = ba64._mat(A_hat, x.size)
    b = _a(b_hat).reshape(-1)
    with np.errstate(all="ignore"):
        return b - ba64.matvec_rn(A, x)


def residual_bound_inf(A_hat, b_hat, x_hat) -> float:
    """||r||_inf <= ||r_hat|| + gamma_{n+1} || |b| + |A||x| || + (n+1) eta (1 + gamma_{n+1})."""
    x = _a(x_hat).reshape(-1)
    A = ba64._mat(A_hat, x.size)
    b = _a(b_hat).reshape(-1)
    n = x.size
    r_hat = residual_rn(A, b, x)
    mags = ba64.add_up(np.abs(b), ba64.matvec_up(np.abs(A), np.abs(x)))
    g = ba64.gamma_up(n + 1)
    tail = ba64.mul_up(ba64.mul_up(float(n + 1), ETA64_UP), ba64.add_up(1.0, g))
    return float(ba64.add_up(ba64.add_up(ba64.norm_up(r_hat, "max"),
                                         ba64.mul_up(g, ba64.norm_up(mags, "max"))), tail))


def inv_theta_inf(A_hat, R) -> float:
    """theta >= ||I - R A||_inf. Each entry delta_ij - sum_k R_ik A_kj is
    enclosed: the sum's ends are canonical BA64 sums of up/down products,
    then one directed subtraction."""
    A = ba64._mat(A_hat)
    Rm = ba64._mat(R)
    n = A.shape[0]
    if n == 0:
        return 0.0
    S_hi = _matmul_up(Rm, A)
    S_lo = _matmul_down(Rm, A)
    D = np.eye(n)
    lo = _a(ba64.sub_down(D, S_hi))
    hi = _a(ba64.sub_up(D, S_lo))
    alo, ahi = np.abs(lo), np.abs(hi)
    mags = np.where(ahi > alo, ahi, alo)  # Python's max(|lo|, |hi|)
    rows = np.atleast_1d(ba64.sum_up(mags, axis=1))
    return float(max(0.0, _first_max(rows)))


def inv_norm_bound_certified_inf(A_hat, R) -> float:
    """||A^-1||_inf <= ||R||_inf / (1 - theta), theta >= ||I - R A||_inf."""
    den = ba64.sub_down(1.0, inv_theta_inf(A_hat, R))
    if not den > 0:
        raise Inapplicable("||I - RA|| >= 1: certification failed")
    return float(ba64.div_up(ba64.mat_inf_up(R), den))


def solve_forward_bound_inf(inv_norm_up: float, r_norm_up: float, eps_A: float, eps_b: float, x_hat) -> float:
    """Theorem 6.1, infinity norm:
    (||A^-1|| / (1 - ||A^-1|| eps_A)) ((||r|| + eps_b) + eps_A ||x||)."""
    t = ba64.mul_up(inv_norm_up, eps_A)
    den = ba64.sub_down(1.0, t)
    if not den > 0:
        raise Inapplicable("||A^-1|| eps_A >= 1: theorem inapplicable")
    k = ba64.div_up(inv_norm_up, den)
    s = ba64.add_up(ba64.add_up(r_norm_up, eps_b), ba64.mul_up(eps_A, ba64.norm_up(x_hat, "max")))
    return float(ba64.mul_up(k, s))


def backward_error_inf(A_hat, b_hat, x_hat, r_norm_up: float) -> float:
    """Theorem 6.2 (Rigal-Gaches), normwise, infinity norm; upper bound:
    ||r|| / (||A|| ||x|| + ||b||) with the denominator a BA64 lower bound."""
    den = ba64.add_down(ba64.mul_down(ba64.mat_inf_down(A_hat), ba64.norm_down(x_hat, "max")),
                        ba64.norm_down(b_hat, "max"))
    return float(ba64.div_up(r_norm_up, den))


# =============================================================================
# Section 8: selection and evidence
# =============================================================================

def select_delta(deltas_examined: Sequence[float], committed_deterministic: bool = False) -> float:
    """R-SELECT: the committed result's delta' (accumulated over every
    candidate examined; 0 if the committed bound is deterministic)."""
    if committed_deterministic:
        return 0.0
    return float(ba64.sum_up(_a(list(deltas_examined)).reshape(-1)))


def reliability_evidence(delta_acc: float, delta_fault: float, rho: float) -> bool:
    """Definition 8.5, second bullet: delta' + delta_fault <= 1 - rho."""
    return ba64.satisfies_le(ba64.add_up(delta_acc, delta_fault), ba64.sub_down(1.0, rho))


# =============================================================================
# Granules (section 2), vectorized C4a / C4b and granule norms
# =============================================================================

@functools.lru_cache(maxsize=256)
def _segments(dims: tuple[int, ...], gran: str, block: tuple[int, ...] | None):
    """(gi, order, starts, sizes): granule index per element (row-major),
    element indices grouped by granule (row-major inside each granule),
    start offset and size of each granule."""
    gi = granule_index(gran, dims, block)
    ng = granule_count(gran, dims, block)
    sizes = np.bincount(gi, minlength=ng).astype(np.int64)
    order = np.argsort(gi, kind="stable")
    starts = np.zeros(ng, dtype=np.int64)
    if ng > 1:
        starts[1:] = np.cumsum(sizes)[:-1]
    for arr in (gi, order, starts, sizes):
        arr.setflags(write=False)
    return gi, order, starts, sizes


def _norm_block(block):
    return None if block is None else tuple(int(b) for b in block)


def granule_sizes(dims, gran: str, block=None) -> np.ndarray:
    """Number of elements in each granule (a zero-element tensor's single
    tensor granule has size 0)."""
    return _segments(tuple(dims), gran, _norm_block(block))[3].copy()


def granules_to_elements(eps_g, dims, gran: str, block=None) -> np.ndarray:
    """C4a, vectorized: each element gets its granule's magnitude. Shape dims."""
    dims = tuple(dims)
    gi = _segments(dims, gran, _norm_block(block))[0]
    e = _a(eps_g).reshape(-1)
    ng = granule_count(gran, dims, _norm_block(block))
    if e.size != ng:
        raise ValueError(f"{e.size} magnitudes for {ng} granules")
    return e[gi].reshape(dims)


def _seg_reduce(vals: np.ndarray, dims, gran: str, block, how: str) -> np.ndarray:
    """Per-granule reduction of row-major element values, canonical order
    inside each granule. how: max | sum_up | sum_down."""
    gi, order, starts, sizes = _segments(tuple(dims), gran, _norm_block(block))
    v = _a(vals).reshape(-1)[order]
    ng = sizes.size
    out = np.zeros(ng)
    if how == "max":
        nz = sizes > 0
        if np.any(nz):
            vv = np.where(np.isnan(v), INF, v)
            out[nz] = np.maximum.reduceat(vv, starts[nz])
        return out
    py = {"sum_up": ba64._py_sum_up, "sum_down": ba64._py_sum_down}[how]
    if ng <= ba64._PY_SUM_MAX_ROWS:
        vl = v.tolist()
        with np.errstate(all="ignore"):
            for g in range(ng):
                out[g] = py(vl[starts[g]:starts[g] + sizes[g]])
        return out
    nz = sizes > 0
    out[nz] = v[starts[nz]]
    step = ba64.add_up if how == "sum_up" else ba64.add_down
    for k in range(1, int(sizes.max()) if sizes.size else 0):
        act = np.nonzero(sizes > k)[0]
        out[act] = step(out[act], v[starts[act] + k])
    return out


def elements_to_granules(eps_elems, dims, gran: str, norm: str, block=None, *,
                         kind: str = "abs", scope: str | None = None) -> np.ndarray:
    """C4b, vectorized: element magnitudes -> one magnitude per granule in
    `norm` (max; l1 = canonical sum; l2 = sqrt of the canonical sum of
    squares), each granule's elements in row-major order. Per granule it is
    bit-identical to the reference's c4b (NaN reads as +inf in max)."""
    _c4b_check(kind, scope)
    e = _a(eps_elems)
    if norm == "max":
        return _seg_reduce(e, dims, gran, block, "max")
    if norm == "l1":
        return _seg_reduce(e, dims, gran, block, "sum_up")
    if norm == "l2":
        return _a(ba64.sqrt_up(_seg_reduce(_a(ba64.mul_up(e, e)), dims, gran, block, "sum_up")))
    raise ValueError(norm)


def _elements_to_granules(eps: np.ndarray, dims: tuple[int, ...], gran: str, norm: str,
                          block: tuple[int, ...] | None) -> np.ndarray:
    """C4b as `propagate` uses it: at element granularity the magnitudes are
    kept as they are (for a one-element granule every norm is |e_i|,
    Lemma 2.3 with m = 1); coarser granules as `elements_to_granules`."""
    flat = np.asarray(eps, dtype=np.float64).reshape(-1)
    if gran == "element":
        return flat.copy()
    return elements_to_granules(flat, dims, gran, norm, block)


def granule_norm_up(absvals, dims, gran: str, block, norm: str) -> np.ndarray:
    """nu(v_g) as a BA64 upper bound per granule, from element upper bounds
    of |v_i| (row-major inside each granule; NaN reads as +inf)."""
    a = np.abs(_nan_to_inf(absvals))
    if norm == "max":
        return _seg_reduce(a, dims, gran, block, "max")
    if norm == "l1":
        return _seg_reduce(a, dims, gran, block, "sum_up")
    if norm == "l2":
        return _a(ba64.sqrt_up(_seg_reduce(_a(ba64.mul_up(a, a)), dims, gran, block, "sum_up")))
    raise ValueError(norm)


def granule_norm_down(absvals, dims, gran: str, block, norm: str) -> np.ndarray:
    """nu(v_g) as a BA64 lower bound per granule, from element lower bounds
    of |v_i|. A NaN makes it inapplicable."""
    a = np.abs(_a(absvals))
    if np.any(np.isnan(a)):
        raise Inapplicable("NaN in a lower-bound computation")
    if norm == "max":
        return _seg_reduce(a, dims, gran, block, "max")
    if norm == "l1":
        return _seg_reduce(a, dims, gran, block, "sum_down")
    if norm == "l2":
        return _a(ba64.sqrt_down(_seg_reduce(_a(ba64.mul_down(a, a)), dims, gran, block, "sum_down")))
    raise ValueError(norm)


def _value_parts(value: Value) -> tuple[np.ndarray, np.ndarray | None]:
    """(stored elements as float64, per-element |scale| or None)."""
    from .etypes import storage_to_f64
    q = storage_to_f64(value.repr.etype, value.data)
    a = value.repr.affine
    if a is None:
        return q, None
    g = granule_index(a.gran, value.repr.dims, a.block).reshape(value.repr.dims)
    return q, np.abs(a.scales[g])


def value_abs_up(value: Value) -> np.ndarray:
    """Element upper bounds of |val(v)|: exact for float and plain integer
    etypes; for AFFINE values mul_up(|s|, |q|) (the product s*q is rounded
    by `denote`, so it is not used here)."""
    q, s = _value_parts(value)
    if s is None:
        return np.abs(q)
    return _a(ba64.mul_up(s, np.abs(q))).reshape(value.repr.dims)


def value_abs_down(value: Value) -> np.ndarray:
    """Element lower bounds of |val(v)| (mul_down for AFFINE values; a lower
    bound below 0 is read as 0)."""
    q, s = _value_parts(value)
    if s is None:
        return np.abs(q)
    with np.errstate(all="ignore"):
        r = np.where((s == 0) | (q == 0), 0.0, _a(ba64.mul_down(s, np.abs(q))))
    return np.maximum(r, 0.0).reshape(value.repr.dims)


def _nonfinite_granules(value: Value, gran: str, block) -> np.ndarray:
    """Per element: True if the element's granule (in `gran`) contains a
    NaN or an infinity (Rule 1.4)."""
    dims = value.repr.dims
    if not ETYPES[value.repr.etype].is_float and value.repr.affine is None:
        return np.zeros(dims, dtype=bool)
    q, s = _value_parts(value)
    bad = ~np.isfinite(q)
    if s is not None:
        bad = bad | ~np.isfinite(s)
    if not np.any(bad):
        return np.zeros(dims, dtype=bool)
    gi = _segments(tuple(dims), gran, _norm_block(block))[0]
    badg = np.zeros(granule_count(gran, dims, _norm_block(block)), dtype=bool)
    badg[gi[bad.reshape(-1)]] = True
    return badg[gi].reshape(dims)


def _check_eps(bound: Bound, dims) -> np.ndarray:
    ng = granule_count(bound.gran, tuple(dims), _norm_block(bound.block))
    if bound.eps is None or bound.eps.size != ng:
        n = None if bound.eps is None else bound.eps.size
        raise ValueError(f"bound {bound.kind} at {bound.gran} needs {ng} magnitudes, has {n}")
    e = _a(bound.eps)
    if np.any(e < 0):
        raise ValueError("bound magnitudes must be >= 0")
    return _nan_to_inf(e)


# =============================================================================
# Bound-level helpers
# =============================================================================

def element_abs(bound: Bound, value: Value) -> np.ndarray | None:
    """Element-wise absolute magnitudes implied by a deterministic forward
    bound on `value`: |e_i| <= result[i] for every element (shape dims).

    exact -> 0; abs at any granularity and norm -> C4a; rel -> C5a per granule
    (nu(v_g) a BA64 upper bound; a granule with eps >= 1 gets +inf), then C4a.
    None if not derivable: unknown, dist.moments, backward sense.

    prob.abs / prob.rel: the same magnitudes, which hold on the bound's event
    (scope and delta unchanged, C4a). The CALLER accounts the failure
    probability: use `joint_delta` (C7b for scope each) before combining.

    Rule 1.4: every element of a granule that contains a NaN or an infinity
    gets +inf. `exact` on a value with any non-finite element (a MUST NOT for
    producers) is read conservatively as +inf on the whole value."""
    dims = value.repr.dims
    kind = bound.kind
    if kind in ("unknown", "dist.moments") or bound.sense != "forward":
        return None
    if kind == "exact":
        e = np.zeros(dims)
        if np.any(_nonfinite_granules(value, "tensor", None)):
            e[...] = INF
        return e
    block = _norm_block(bound.block)
    eps = _check_eps(bound, dims)
    if kind in ("rel", "prob.rel"):
        vn = granule_norm_up(value_abs_up(value), dims, bound.gran, block, bound.norm)
        eps = _a(c5a(eps, vn, inapplicable="inf"))
    e = granules_to_elements(eps, dims, bound.gran, block).astype(np.float64)
    bad = _nonfinite_granules(value, bound.gran, block)
    if np.any(bad):
        e[bad] = INF
    return e


def joint_delta(bound: Bound, dims) -> float | None:
    """The failure probability of `bound` in scope joint (C7b for scope
    each), or None for a deterministic bound."""
    if not bound.is_probabilistic:
        return None
    if bound.delta is None or bound.scope not in ("joint", "each"):
        raise ValueError("a prob bound needs delta and scope")
    if bound.scope == "joint":
        return float(bound.delta)
    ng = granule_count(bound.gran, tuple(dims), _norm_block(bound.block))
    return float(c7b(float(bound.delta), ng))


_PROPAGATING = ("arith.add", "arith.mul", "linalg.matvec", "linalg.matmul", "convert")
_RULE_NAME = {"arith.add": "R-ADD", "arith.mul": "R-MUL", "linalg.matvec": "R-MATVEC",
              "linalg.matmul": "R-MATVEC per column", "convert": "R-CONVERT"}


def _check_shapes(op: str, inputs: list[Value], yshape: tuple[int, ...]) -> None:
    dims = [v.repr.dims for v in inputs]
    if op in ("arith.add", "arith.mul"):
        ok = len(dims) == 2 and dims[0] == yshape and dims[1] == yshape
    elif op == "convert":
        ok = len(dims) == 1 and dims[0] == yshape
    elif op == "linalg.matvec":
        ok = (len(dims) == 2 and len(dims[0]) == 2 and len(dims[1]) == 1
              and dims[0][1] == dims[1][0] and yshape == (dims[0][0],))
    elif op == "linalg.matmul":
        ok = (len(dims) == 2 and len(dims[0]) == 2 and len(dims[1]) == 2
              and dims[0][1] == dims[1][0] and yshape == (dims[0][0], dims[1][1]))
    else:
        ok = True
    if not ok:
        raise ValueError(f"{op}: input shapes {dims} do not give output shape {yshape}")


def _input_nonfinite(v: Value) -> np.ndarray:
    return _nonfinite_granules(v, "element", None)


def propagate(op: str, inputs: list[Value], y: np.ndarray, lam: LocalError | None, *,
              out_gran: str = "tensor", norm: str = "max", block: tuple[int, ...] | None = None,
              mtype: str = "f64", op_params: dict | None = None) -> Bound:
    """End-to-end bound of an engine output (see the module docstring for
    the API contract). Every magnitude is computed under BA64."""
    if lam is None:
        return Bound.unknown()
    y = np.asarray(y, dtype=np.float64)
    if lam.eps.shape != y.shape:
        raise ValueError("local error shape must equal output shape")
    if norm not in ("max", "l1", "l2"):
        raise ValueError(f"unknown norm {norm!r}")
    block = _norm_block(block)
    dims = tuple(y.shape)
    granule_count(out_gran, dims, block)            # validates out_gran / block
    lam_eps = _nan_to_inf(lam.eps)
    op_params = op_params or {}
    derivation = derivation_min(lam.derivation, *[v.bound.derivation for v in inputs])
    deltas: list[float] = []
    notes: list[str] = []
    nonfinite = ~np.isfinite(y)
    daz_fmt = get_format(op_params.get("format", "binary64")) \
        if op_params.get("subnormals") == "ftz+daz" else None
    # DAZ changes the inputs the operation sees, so exact inputs no longer
    # "contribute nothing" once one of them has a subnormal element.
    daz_active = daz_fmt is not None and any(
        ETYPES[v.repr.etype].is_float and v.repr.affine is None
        and bool(np.any(is_subnormal(v.denote(), daz_fmt))) for v in inputs)

    if all(v.bound.kind == "exact" for v in inputs) and not daz_active:
        # Exact inputs: the end-to-end error is the local error (uncertainty 6.1).
        eps_el = lam_eps
        notes.append("local error only (exact inputs)")
        for v in inputs:
            if np.any(_input_nonfinite(v)):        # Rule 1.4: exact on non-finite is false
                nonfinite = nonfinite | True
    else:
        if op not in _PROPAGATING:
            return Bound.unknown()
        for v in inputs:
            if v.bound.kind in ("unknown", "dist.moments") or v.bound.sense != "forward":
                return Bound.unknown()
        _check_shapes(op, inputs, dims)
        mags = [element_abs(v.bound, v) for v in inputs]
        if any(m is None for m in mags):
            return Bound.unknown()
        for i, v in enumerate(inputs):
            d = joint_delta(v.bound, v.repr.dims)
            if d is not None:
                deltas.append(d)
                notes.append(f"input {i}: {v.bound.kind} scope {v.bound.scope}"
                             + (" via C7b" if v.bound.scope == "each" else ""))
            if v.bound.kind in ("rel", "prob.rel"):
                notes.append(f"input {i}: C5a, C4a")
            elif v.bound.kind != "exact" and v.bound.gran != "element":
                notes.append(f"input {i}: C4a")
        absv = [value_abs_up(v) for v in inputs]
        nf = [_input_nonfinite(v) for v in inputs]
        if daz_fmt is not None:
            for i, v in enumerate(inputs):
                if ETYPES[v.repr.etype].is_float and v.repr.affine is None:
                    xr, ar = daz_read(v.denote(), mags[i], daz_fmt)
                    absv[i] = np.abs(_a(xr)).reshape(v.repr.dims)
                    mags[i] = _a(ar).reshape(v.repr.dims)
            notes.append(f"DAZ input conversion ({daz_fmt.name})")
        if op == "arith.add":
            eps_el = _a(r_add(lam_eps, mags[0], mags[1]))
            nonfinite = nonfinite | nf[0] | nf[1]
        elif op == "arith.mul":
            eps_el = _a(r_mul(lam_eps, absv[0], absv[1], mags[0], mags[1]))
            nonfinite = nonfinite | nf[0] | nf[1]
        elif op == "convert":
            eps_el = _a(r_convert(lam_eps, mags[0]))
            nonfinite = nonfinite | nf[0]
        elif op == "linalg.matvec":
            eps_el = r_matvec(lam_eps, absv[0], absv[1], mags[0], mags[1])
            nonfinite = nonfinite | nf[0].any(axis=1) | nf[1].any()
        else:  # linalg.matmul
            eps_el = r_matmul(lam_eps, absv[0], absv[1], mags[0], mags[1])
            nonfinite = nonfinite | nf[0].any(axis=1)[:, None] | nf[1].any(axis=0)[None, :]
        eps_el = eps_el.reshape(dims)
        notes.insert(0, _RULE_NAME[op])

    eps_el = np.array(eps_el, dtype=np.float64).reshape(dims)
    if np.any(nonfinite):
        eps_el[np.broadcast_to(nonfinite, dims)] = INF     # Rule 1.4
    if lam.delta is not None:
        deltas.append(float(lam.delta))
    eps_g = _elements_to_granules(eps_el, dims, out_gran, norm, block)
    if not deltas:
        return Bound("abs", derivation=derivation, norm=norm, gran=out_gran, block=block,
                     mtype=mtype, eps=eps_g, notes=tuple(notes))
    delta = r_prob_delta(deltas)
    if len(deltas) > 1:
        notes.append("R-PROB union bound")
    if not delta < 1.0:
        return Bound.unknown()                      # delta >= 1 states nothing
    return Bound("prob.abs", derivation=derivation, norm=norm, gran=out_gran, block=block,
                 mtype=mtype, eps=eps_g, delta=delta, scope="joint", notes=tuple(notes))


# --- implication -----------------------------------------------------------------------

def _mode(kind: str) -> str:
    return "rel" if kind in ("rel", "prob.rel") else "abs"


def _deltas_ok(est: Bound, cl: Bound, dims, same_form: bool) -> bool:
    """Is est's failure probability within cl's, after C6/C7a/C7b/C8?"""
    if not cl.is_probabilistic:
        return not est.is_probabilistic
    if cl.delta is None or cl.scope not in ("joint", "each"):
        return False
    d_cl = float(cl.delta)
    if not est.is_probabilistic:
        return 0.0 <= d_cl                                  # C6, then C8
    if est.delta is None or est.scope not in ("joint", "each"):
        return False
    if same_form and est.scope == "each" and cl.scope == "each":
        return float(est.delta) <= d_cl                     # granule by granule, C8
    d_est = joint_delta(est, dims)                          # C7b if each
    return d_est <= d_cl                                    # joint => each is C7a


def _granule_fail(value: Value, gran: str, block) -> np.ndarray:
    """Per granule: True if it contains a non-finite element (Rule 1.4)."""
    dims = value.repr.dims
    bad = _nonfinite_granules(value, gran, block).reshape(-1)
    gi = _segments(tuple(dims), gran, block)[0]
    out = np.zeros(granule_count(gran, dims, block), dtype=bool)
    out[gi[bad]] = True
    return out


def _to_claimed_mode(eps_abs_g: np.ndarray, cl: Bound, value: Value, block) -> np.ndarray:
    """abs magnitudes in cl's form -> cl's mode (rel via C5b, +inf where C5b
    does not apply)."""
    if _mode(cl.kind) == "abs":
        return eps_abs_g
    vn = granule_norm_down(value_abs_down(value), value.repr.dims, cl.gran, block, cl.norm)
    return _a(c5b(eps_abs_g, vn, inapplicable="inf"))


def _le_all(a: np.ndarray, b: np.ndarray) -> bool:
    a = _a(a).reshape(-1)
    b = _a(b).reshape(-1)
    return a.size == b.size and bool(np.all(a <= b))     # NaN never satisfies


def _implies_moments(est: Bound, cl: Bound, value: Value) -> bool:
    dims = value.repr.dims
    if est.kind != "dist.moments":
        return False
    if est.norm != "max" or cl.norm != "max" or est.sigma is None or cl.sigma is None:
        return False
    if cl.family == "gaussian" and est.family != "gaussian":
        return False
    if cl.corr == "independent" and est.corr != "independent":
        return False
    try:
        mu_e = granules_to_elements(_check_eps(est, dims), dims, est.gran, _norm_block(est.block))
        mu_c = granules_to_elements(_check_eps(cl, dims), dims, cl.gran, _norm_block(cl.block))
        s_e = granules_to_elements(_nan_to_inf(est.sigma), dims, est.gran, _norm_block(est.block))
        s_c = granules_to_elements(_a(cl.sigma), dims, cl.gran, _norm_block(cl.block))
    except ValueError:
        return False
    # The statements are per element: element i of est's granule bounds element i of cl's.
    return _le_all(mu_e, mu_c) and _le_all(s_e, s_c)


def implies(established: Bound, claimed: Bound, value: Value) -> bool:
    """Conservative check that `established` implies `claimed` for `value`
    (uncertainty section 5). True only when provable with section 5's
    conversions under BA64; False when unsure.

    - claimed `unknown` -> True; established `unknown` -> False otherwise;
    - same sense required; derivation(established) >= derivation(claimed);
    - claimed `exact` needs established `exact`; `exact` implies everything (C1);
    - deterministic => prob by C6; prob => deterministic never;
      failure probabilities compared after C7b (each -> joint), C7a, C8;
    - magnitudes: route A, same granules: C2 / C3 (abs, per-granule sizes),
      C5a / C5b for a mode change; route B: established -> element abs
      (C5a, C4a), then C4b to claimed's granules and norm, then C5b if
      claimed is relative. Either route proving every granule suffices;
    - backward sense: both abs/prob.abs at tensor with the same norm,
      (eps_A, eps_b) compared entrywise;
    - dist.moments: only from exact or from dist.moments, per element
      (mu, sigma no larger; family gaussian and corr independent only from
      the same). Moments -> prob (C9) is not attempted.
    A claimed granule that contains a NaN or an infinity is never proved
    unless claimed's magnitude there is +inf (Rule 1.4)."""
    if claimed.kind == "unknown":
        return True
    if established.kind == "unknown":
        return False
    if established.sense != claimed.sense:
        return False
    if DERIVATIONS.index(established.derivation) < DERIVATIONS.index(claimed.derivation):
        return False
    dims = value.repr.dims
    if established.kind == "exact":
        if claimed.kind == "exact":
            return True
        mags = [claimed.eps] + ([claimed.sigma] if claimed.kind == "dist.moments" else [])
        ok = all(m is not None and bool(np.all(_a(m) >= 0)) for m in mags)
        if ok and claimed.sense == "forward":
            ng = granule_count(claimed.gran, tuple(dims), _norm_block(claimed.block))
            ok = all(_a(m).size == ng for m in mags)          # malformed claim: not provable
        if claimed.is_probabilistic:
            ok = ok and claimed.delta is not None and 0.0 <= float(claimed.delta)
        return ok
    if claimed.kind == "exact":
        return False
    if claimed.kind == "dist.moments" or established.kind == "dist.moments":
        return claimed.kind == "dist.moments" and _implies_moments(established, claimed, value)
    if established.is_probabilistic and not claimed.is_probabilistic:
        return False
    if claimed.sense == "backward":
        if established.kind not in ("abs", "prob.abs") or claimed.kind not in ("abs", "prob.abs"):
            return False
        if established.norm != claimed.norm or established.eps is None or claimed.eps is None:
            return False
        if established.eps.size != 2 or claimed.eps.size != 2:
            return False
        return _le_all(_nan_to_inf(established.eps), claimed.eps) and \
            _deltas_ok(established, claimed, (), same_form=True)
    try:
        cl_eps = _check_eps(claimed, dims)
        _check_eps(established, dims)
    except ValueError:
        return False
    cl_block = _norm_block(claimed.block)
    cl_fail = _granule_fail(value, claimed.gran, cl_block)
    cl_target = np.where(cl_fail, np.where(cl_eps == INF, INF, -INF), cl_eps)

    # Route A: same granules.
    same_form = (established.gran == claimed.gran and _norm_block(established.block) == cl_block)
    if same_form and _deltas_ok(established, claimed, dims, same_form=True):
        try:
            est_eps = _check_eps(established, dims)
            est_eps = np.where(cl_fail, INF, est_eps)
            sizes = granule_sizes(dims, claimed.gran, cl_block).astype(np.float64)
            em, cm = _mode(established.kind), _mode(claimed.kind)
            cand = None
            if em == cm == "rel":
                if established.norm == claimed.norm:
                    cand = est_eps                                    # C2 (C8) for rel
            elif em == "abs":
                cand = _to_claimed_mode(_a(c3(est_eps, established.norm, claimed.norm, sizes)),
                                        claimed, value, cl_block)     # C3, then C5b if rel
            else:  # rel -> abs
                vn = granule_norm_up(value_abs_up(value), dims, established.gran, cl_block, established.norm)
                ab = _a(c5a(est_eps, vn, inapplicable="inf"))         # C5a
                cand = _a(c3(ab, established.norm, claimed.norm, sizes))
            if cand is not None and _le_all(cand, cl_target):
                return True
        except Inapplicable:
            pass

    # Route B: through element magnitudes.
    if not _deltas_ok(established, claimed, dims, same_form=False):
        return False
    try:
        e = element_abs(established, value)
        if e is None:
            return False
        g = _elements_to_granules(e, dims, claimed.gran, claimed.norm, cl_block)
        g = np.where(cl_fail, INF, g)
        cand = _to_claimed_mode(g, claimed, value, cl_block)
        return _le_all(cand, cl_target)
    except Inapplicable:
        return False
