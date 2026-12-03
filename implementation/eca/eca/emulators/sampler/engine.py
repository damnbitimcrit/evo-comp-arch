"""Probabilistic sampler engine, emulated: a digital pseudo-random sampler
(instance `sampler`). See README.md in this directory for the operations,
the seed encoding, the Hoeffding bound of `x-sq0.mc.mean`, the energy PROXY
and the prototype limits.

Operations (none is in the eca.engine draft.1 registry, so all are
`x-sq0.` operations: no composition rule, outputs carry the bound the engine
reports, eca.engine section 4):
- x-sq0.sample.normal      params {shape, mean=0, std=1}  -> f64 samples
- x-sq0.sample.uniform     params {shape, low=0, high=1}  -> f64 samples
- x-sq0.sample.rademacher  params {shape}                 -> i8 samples in {-1, +1}
- x-sq0.sketch.gaussian    params {n, k}                  -> f64 n x k N(0, 1) test matrix
  Samples have no deterministic reference (eca.spec.uncertainty section 1,
  open issue O1): bound `unknown`.
- x-sq0.mc.mean            input v (f64 vector), params {a, b, k, delta}
                           -> f64 scalar estimate of mean(v) from k indices
                           drawn uniformly with replacement. a <= v_i <= b is
                           checked. Bound prob.abs, scope joint, tensor:
                           Hoeffding (b - a) sqrt(ln(2/delta) / (2k)) plus the
                           binary64 rounding of the estimate, BA64, derivation
                           `modelled` (assumes ideal randomness).

Randomness: numpy.random.Generator(PCG64DXSM(seed)), seed = ExecContext.seed
chosen by the coordinator (fresh per candidate, R-SELECT item 2). A call
without a seed is refused. Each output records the seed in PROV.SEED as 16
bytes, little-endian, unsigned (`seed_to_bytes`). replay `seed+version`:
NumPy documents no compatibility guarantee for Generator streams (installed
numpy 2.5.3, `numpy.random.Generator` docstring, "No Compatibility
Guarantee") [source], so implementation.version names the NumPy version.

What the descriptor states (and only that): the operations, their
representations, error models (`unknown`, claimed), cost models and replay
class. Never the generator, its seeding or code internals: a physical
sampler (for example a p-bit array) could state everything the descriptor
states, and would declare replay `log-required` because true randomness
cannot be replayed from a seed.

PROTOTYPE LIMITS: a pseudo-random generator stands in for an entropy source;
its output is *modelled* as ideal i.i.d. randomness, which no run-time test
can show (uncertainty 6.5). Arithmetic is NumPy binary64 on the host. Times
are Python times. Energy is a PROXY (eca/energy.py constants [unverified],
event counts per random word [reasoned order of magnitude]).
"""
from __future__ import annotations

import copy
import functools
import math
import numbers
import time
from fractions import Fraction

import numpy as np

from eca import energy
from eca.contracts import descriptors as D
from eca.core import ba64, compose
from eca.core.compose import LocalError, propagate
from eca.core.etypes import storage_to_f64
from eca.core.value import Prov, Repr, Value
from eca.engines.api import Call, Engine, Result, Usage

INSTANCE = "sampler"
SUBSTRATE = "emulator:sampler"
SEED_BYTES = 16                         # PROV.SEED length: 128-bit seed, little-endian
SEED_LIMIT = 1 << (8 * SEED_BYTES)      # seeds are 0 <= seed < 2**128

OP_NORMAL = "x-sq0.sample.normal"
OP_UNIFORM = "x-sq0.sample.uniform"
OP_RADEMACHER = "x-sq0.sample.rademacher"
OP_SKETCH = "x-sq0.sketch.gaussian"
OP_MEAN = "x-sq0.mc.mean"
SAMPLE_OPS = (OP_NORMAL, OP_UNIFORM, OP_RADEMACHER)
OPS = (OP_NORMAL, OP_UNIFORM, OP_RADEMACHER, OP_SKETCH, OP_MEAN)

# Vehicle limits (config, never in the descriptor's must-understand part):
# the largest output (elements) and the largest k one call may ask for.
MAX_ELEMENTS = 1 << 26
MAX_SAMPLES = 1 << 26
MAX_RANK = 32

PARAMS = {
    OP_NORMAL: {"shape", "mean", "std"},
    OP_UNIFORM: {"shape", "low", "high"},
    OP_RADEMACHER: {"shape"},
    OP_SKETCH: {"n", "k"},
    OP_MEAN: {"a", "b", "k", "delta"},
}


class InputRefused(ValueError):
    """The engine refuses a call it cannot execute correctly (bad params,
    inputs out of the stated range, too large). v0-prototype: eca.engine
    draft.1 defines no refusal message."""


class SeedRequired(InputRefused):
    """A call without a usable seed. The seed must come from the coordinator
    (fresh per candidate, R-SELECT item 2) so that the output can be
    replayed; the engine never draws one itself."""


# ================================================================== seeds --
def check_seed(seed) -> int:
    """The coordinator's seed as a Python int in [0, 2**128), or SeedRequired."""
    if seed is None:
        raise SeedRequired("the sampler needs ExecContext.seed (chosen by the coordinator, fresh per "
                           "candidate); a call without a seed is refused")
    if isinstance(seed, bool) or not isinstance(seed, numbers.Integral):
        raise SeedRequired(f"ExecContext.seed must be an integer, got {type(seed).__name__}")
    s = int(seed)
    if not 0 <= s < SEED_LIMIT:
        raise SeedRequired(f"ExecContext.seed must be in [0, 2**{8 * SEED_BYTES}), got {s}")
    return s


def seed_to_bytes(seed: int) -> bytes:
    """PROV.SEED encoding: 16 bytes, little-endian, unsigned."""
    return check_seed(seed).to_bytes(SEED_BYTES, "little")


def seed_from_bytes(b: bytes) -> int:
    """Inverse of seed_to_bytes (for replay from a decoded PROV.SEED)."""
    b = bytes(b)
    if len(b) != SEED_BYTES:
        raise ValueError(f"PROV.SEED of the sampler has {SEED_BYTES} bytes, got {len(b)}")
    return int.from_bytes(b, "little")


def generator(seed: int) -> np.random.Generator:
    """The emulator's random source for one call (vehicle detail)."""
    return np.random.Generator(np.random.PCG64DXSM(check_seed(seed)))


# ========================================================= ln upper bound --
def _atanh_upper(t: Fraction, terms: int) -> Fraction:
    """A rational upper bound of atanh(t) for 0 <= t < 1: the first `terms`
    terms of sum t^(2j+1)/(2j+1) plus the tail bound
    t^(2J+1) / ((2J+1)(1 - t^2)) [reasoned: every tail term is at most
    t^(2J+1)/(2J+1) times t^(2i), a geometric series]."""
    if not 0 <= t < 1:
        raise ValueError("atanh series needs 0 <= t < 1")
    t2 = t * t
    p = t
    s = Fraction(0)
    for j in range(terms):
        s += p / (2 * j + 1)
        p *= t2
    return s + p / ((2 * terms + 1) * (1 - t2))


_LN2_UPPER = 2 * _atanh_upper(Fraction(1, 3), 60)     # ln 2 = 2 atanh(1/3); tail < 3^-121


@functools.lru_cache(maxsize=1024)
def ln_up(x: Fraction) -> float:
    """RU-upper binary64 bound of ln(x) for rational x >= 1, computed in exact
    rational arithmetic: x = 2^e m with m in [1, 2), ln x = e ln 2 +
    2 atanh((m - 1)/(m + 1)), each series with a rigorous tail bound, the sum
    converted with ba64.const_up (Rule 7.1 item 5: a constant that is not a
    binary64 number enters as RU(c)). ln is not a BA64 operation, so the
    bound is fixed this way, as the uncertainty spec fixes E_k for erfc.
    The rational bound exceeds ln x by less than 2^-150 (tail terms), so the
    result is RU(ln x) or, rarely, one binary64 step above it."""
    x = Fraction(x)
    if x < 1:
        raise ValueError("ln_up needs x >= 1")
    e = x.numerator.bit_length() - x.denominator.bit_length()
    if Fraction(2) ** e > x:
        e -= 1
    m = x / Fraction(2) ** e                       # 1 <= m < 2
    assert 1 <= m < 2
    t = (m - 1) / (m + 1)                          # 0 <= t < 1/3
    bound = e * _LN2_UPPER + 2 * _atanh_upper(t, 50)
    return float(ba64.const_up(bound))


# ============================================================== Hoeffding --
@functools.lru_cache(maxsize=4096)
def hoeffding_eps(a: float, b: float, k: int, delta: float) -> float:
    """(b - a) sqrt(ln(2/delta) / (2k)) as a BA64 upper bound (Rule 7.1):
    (b - a) up, ln(2/delta) as RU of a rigorous rational bound, divided by
    the exact 2k with div_up, sqrt_up, then mul_up. Two-sided Hoeffding for
    the mean of k i.i.d. draws in [a, b] [unverified citation: Hoeffding,
    JASA 1963, Theorem 2; the inequality P(|mean - mu| >= t) <=
    2 exp(-2 k t^2 / (b - a)^2) is recalled, and solving it for
    t at probability delta gives this formula, reasoned]."""
    k = int(k)
    if not (0.0 < delta < 1.0):
        raise ValueError("delta must be in (0, 1)")
    if k < 1 or 2 * k > 2 ** 53:
        raise ValueError("k must be in [1, 2^52]")
    L = ln_up(Fraction(2) / Fraction(delta))
    w = ba64.sub_up(b, a)
    q = ba64.div_up(L, float(2 * k))
    return float(ba64.mul_up(w, ba64.sqrt_up(q)))


@functools.lru_cache(maxsize=4096)
def sum_rounding_eps(k: int, a: float, b: float) -> float:
    """Upper bound of |s - S| / k for a recursive binary64 sum s of k terms
    in [a, b]: gamma_{k-1} max(|a|, |b|), BA64 (see mc_mean)."""
    return float(ba64.mul_up(ba64.gamma_up(int(k) - 1), max(abs(a), abs(b))))


def recursive_sum(x: np.ndarray) -> float:
    """((x0 + x1) + x2) + ... in binary64 round-to-nearest: a sequential
    accumulation (NumPy add.accumulate, a dependency chain, so its order is
    fixed; tests check it against a Python loop bit for bit). Empty -> 0."""
    if x.size == 0:
        return 0.0
    with np.errstate(over="ignore", invalid="ignore"):
        return float(np.add.accumulate(x)[-1])


def mc_mean(v: np.ndarray, a: float, b: float, k: int, delta: float, seed: int):
    """Kernel of x-sq0.mc.mean on the float64 vector v (checked by the
    caller). Returns (y, eps, detail):

    y = fl(fl(sum_j v[I_j]) / k), I_j i.i.d. uniform on {0..n-1} (k draws,
    with replacement), the sum recursive in binary64.

    eps bounds |y - mean(v)| with probability >= 1 - delta over the seed,
    modelling the generator as ideal randomness:
      |y - mean(v)| <= |y - s/k| + |s/k - S/k| + |S/k - mean(v)|
    with S the exact sum and s the computed one:
      - |S/k - mean(v)| <= hoeffding_eps(a, b, k, delta), probability >= 1 - delta;
      - |s - S| <= gamma_{k-1} sum|x_j| <= k gamma_{k-1} max(|a|, |b|): every
        term passes through at most k - 1 additions, each with relative
        error <= u and none with an underflow error (a binary64 sum that
        lands in the subnormal range is exact) [reasoned];
      - |y - s/k| <= u|y| + eta: one correctly rounded division, the same
        model as multiplication (compose.local_mul) [reasoned].
    Summed with add_up in that order (Hoeffding, sum, division)."""
    n = v.shape[0]
    rng = generator(seed)
    idx = rng.integers(0, n, size=int(k), dtype=np.int64)
    xs = np.ascontiguousarray(v[idx], dtype=np.float64)
    s = recursive_sum(xs)
    with np.errstate(over="ignore", invalid="ignore"):
        y = float(np.float64(s) / np.float64(k))
    e_h = hoeffding_eps(a, b, k, delta)
    e_sum = sum_rounding_eps(int(k), a, b)
    e_div = float(compose.local_mul(y))
    eps = float(ba64.add_up(ba64.add_up(e_h, e_sum), e_div))
    detail = {"n": int(n), "k": int(k), "a": a, "b": b, "delta": delta, "eps_hoeffding": e_h,
              "eps_rounding_sum": e_sum, "eps_rounding_div": e_div, "eps": eps}
    return y, eps, detail


# ================================================================ samples --
def c_array(x, dtype) -> np.ndarray:
    """C-contiguous array of `dtype` that keeps rank 0 (np.ascontiguousarray
    would turn a scalar into shape (1,))."""
    a = np.asarray(x, dtype=dtype)
    return a if a.flags.c_contiguous else np.ascontiguousarray(a)


def sample(op: str, params: dict, seed: int) -> tuple[str, np.ndarray]:
    """(etype, data) of a sampler op with validated params (`check_params`)."""
    rng = generator(seed)
    if op == OP_NORMAL:
        return "f64", c_array(rng.normal(params["mean"], params["std"], size=params["shape"]), np.float64)
    if op == OP_UNIFORM:
        return "f64", c_array(rng.uniform(params["low"], params["high"], size=params["shape"]), np.float64)
    if op == OP_RADEMACHER:
        bits = rng.integers(0, 2, size=params["shape"], dtype=np.int8)
        return "i8", c_array(2 * bits - 1, np.int8)
    if op == OP_SKETCH:
        return "f64", c_array(rng.standard_normal(size=(params["n"], params["k"])), np.float64)
    raise KeyError(op)


# ================================================================= params --
def _real(params: dict, key: str, default=None) -> float:
    if key not in params:
        if default is None:
            raise InputRefused(f"params.{key} is required")
        return float(default)
    x = params[key]
    if isinstance(x, bool) or not isinstance(x, numbers.Real):
        raise InputRefused(f"params.{key} must be a real number, got {type(x).__name__}")
    f = float(x)
    if not math.isfinite(f):
        raise InputRefused(f"params.{key} must be finite, got {x!r}")
    if isinstance(x, numbers.Integral) and Fraction(f) != Fraction(int(x)):
        raise InputRefused(f"params.{key} = {x} is not exactly a binary64 number")
    return f


def _count(params: dict, key: str, lo: int, hi: int) -> int:
    if key not in params:
        raise InputRefused(f"params.{key} is required")
    x = params[key]
    if isinstance(x, bool) or not isinstance(x, numbers.Integral):
        raise InputRefused(f"params.{key} must be an integer, got {type(x).__name__}")
    x = int(x)
    if not lo <= x <= hi:
        raise InputRefused(f"params.{key} must be in [{lo}, {hi}], got {x}")
    return x


def _shape(params: dict, max_elements: int) -> tuple[int, ...]:
    if "shape" not in params:
        raise InputRefused("params.shape is required")
    s = params["shape"]
    if isinstance(s, (str, bytes)) or not isinstance(s, (list, tuple)):
        raise InputRefused("params.shape must be a list of non-negative integers")
    if len(s) > MAX_RANK:
        raise InputRefused(f"params.shape has rank {len(s)} > {MAX_RANK}")
    out = []
    for d in s:
        if isinstance(d, bool) or not isinstance(d, numbers.Integral) or int(d) < 0:
            raise InputRefused(f"params.shape entries must be non-negative integers, got {d!r}")
        out.append(int(d))
    total = 1
    for d in out:
        total *= d
    if total > max_elements:
        raise InputRefused(f"params.shape asks for {total} elements > {max_elements} (vehicle limit)")
    return tuple(out)


def check_params(op: str, params: dict, *, max_elements: int = MAX_ELEMENTS,
                 max_samples: int = MAX_SAMPLES) -> dict:
    """Validated, normalized params of `op`; unknown keys are refused."""
    if op not in PARAMS:
        raise InputRefused(f"the sampler does not implement {op!r}")
    if not isinstance(params, dict):
        raise InputRefused("params must be an object")
    extra = set(params) - PARAMS[op]
    if extra:
        raise InputRefused(f"{op}: unknown params {sorted(extra)}")
    if op == OP_NORMAL:
        std = _real(params, "std", 1.0)
        if std < 0:
            raise InputRefused("params.std must be >= 0")
        return {"shape": _shape(params, max_elements), "mean": _real(params, "mean", 0.0), "std": std}
    if op == OP_UNIFORM:
        lo, hi = _real(params, "low", 0.0), _real(params, "high", 1.0)
        if not lo < hi or not math.isfinite(hi - lo):
            raise InputRefused("params need low < high with high - low finite")
        return {"shape": _shape(params, max_elements), "low": lo, "high": hi}
    if op == OP_RADEMACHER:
        return {"shape": _shape(params, max_elements)}
    if op == OP_SKETCH:
        n = _count(params, "n", 0, max_elements)
        k = _count(params, "k", 0, max_elements)
        if n * k > max_elements:
            raise InputRefused(f"n * k = {n * k} > {max_elements} (vehicle limit)")
        return {"n": n, "k": k}
    # OP_MEAN
    a, b = _real(params, "a"), _real(params, "b")
    if not a <= b:
        raise InputRefused("params need a <= b")
    k = _count(params, "k", 1, max_samples)
    delta = _real(params, "delta")
    if not 0.0 < delta < 1.0:
        raise InputRefused("params.delta must be in (0, 1)")
    return {"a": a, "b": b, "k": k, "delta": delta}


def op_sizes(op: str, input_dims: list[tuple[int, ...]], params: dict) -> dict[str, int]:
    """Size variables of the cost models (advisory.size_variables): unlike the
    registry ops, they depend on params, which eca.contracts.descriptors.op_sizes
    cannot see (friction F-S2). s: elements drawn; n, k: matrix shape or
    vector length and sample count."""
    p = check_params(op, params, max_elements=1 << 62, max_samples=1 << 62)
    if op in SAMPLE_OPS:
        total = 1
        for d in p["shape"]:
            total *= d
        return {"s": total}
    if op == OP_SKETCH:
        return {"n": p["n"], "k": p["k"]}
    (d,) = input_dims
    return {"n": int(np.prod(d, dtype=np.int64)) if d else 1, "k": p["k"]}


# ============================================================ energy PROXY --
# Per raw 64-bit random word: a 128-bit LCG step with a 64-bit multiplier
# plus the output permutation's 64-bit multiply, counted as 32-bit partial
# products and adds [reasoned order of magnitude, not a measurement].
WORD_EVENTS = {("i32", "mul"): 12, ("i32", "add"): 12}
# Per output element: the transform from random bits to the sample.
ELEMENT_EVENTS = {
    OP_NORMAL: {("f64", "mul"): 2, ("f64", "add"): 2},      # ziggurat test + loc + scale*z
    OP_UNIFORM: {("f64", "mul"): 2, ("f64", "add"): 1},     # bits -> [0,1), low + (high-low)*u
    OP_RADEMACHER: {("i8", "mul"): 1, ("i8", "add"): 1},    # 2b - 1
    OP_SKETCH: {("f64", "mul"): 1, ("f64", "add"): 1},      # ziggurat test
}
# Words per element (normal: the ziggurat's fast path takes one word; the
# rare rejections take more; the cost polynomial allows 2) [reasoned].
WORDS_PER_ELEMENT_BOUND = 2


def _energy(events: dict) -> float:
    return float(sum(energy.digital(c, n, 0) if kind == "mul" else energy.digital(c, 0, n)
                     for (c, kind), n in events.items()))


def _scaled(events: dict, factor: int) -> dict:
    return {k: v * factor for k, v in events.items()}


def _merge(*ds: dict) -> dict:
    out: dict = {}
    for d in ds:
        for k, v in d.items():
            out[k] = out.get(k, 0) + v
    return out


# =============================================================== descriptor --
def _poly(*terms) -> dict:
    return {"terms": [{"coef": float(c), "pow": dict(p)} for c, p in terms]}


def _up(c: float) -> float:
    """A coefficient rounded up (cost polynomials are upper bounds)."""
    return math.nextafter(float(c), math.inf)


# Time (ns): generous upper bounds for this Python prototype, at least 10x
# the median times measured on this host (README "Cost models"); the 50 ms
# constant term covers a cold first call, and mc.mean's n term covers the
# first-call SHA-256 digest of v. provenance 'claimed', uncalibrated.
TIME = {
    OP_NORMAL: ((5e7, {}), (2e2, {"s": 1})),
    OP_UNIFORM: ((5e7, {}), (2e2, {"s": 1})),
    OP_RADEMACHER: ((5e7, {}), (2e2, {"s": 1})),
    OP_SKETCH: ((5e7, {}), (2e2, {"k": 1, "n": 1})),
    OP_MEAN: ((5e7, {}), (2e2, {"n": 1}), (5e2, {"k": 1})),
}
# Peak memory (bytes): about 4x the tracemalloc peaks measured on this host
# at large sizes (README "Cost models"), plus 4 MB fixed (a cold first call
# peaked near 1 MB for 1000 elements).
MEMORY = {
    OP_NORMAL: ((4e6, {}), (64, {"s": 1})),
    OP_UNIFORM: ((4e6, {}), (64, {"s": 1})),
    OP_RADEMACHER: ((4e6, {}), (32, {"s": 1})),
    OP_SKETCH: ((4e6, {}), (64, {"k": 1, "n": 1})),
    OP_MEAN: ((4e6, {}), (96, {"n": 1}), (128, {"k": 1})),
}


def _energy_poly(op: str) -> dict:
    """energy_j PROXY polynomials: per element (or per sample) events x
    eca/energy.py constants, words counted at WORDS_PER_ELEMENT_BOUND."""
    word = _energy(_scaled(WORD_EVENTS, WORDS_PER_ELEMENT_BOUND))
    if op in SAMPLE_OPS:
        return _poly((_up(word + _energy(ELEMENT_EVENTS[op])), {"s": 1}))
    if op == OP_SKETCH:
        return _poly((_up(word + _energy(ELEMENT_EVENTS[op])), {"k": 1, "n": 1}))
    # mc.mean: per sample one index word and one f64 add; per element two
    # range compares (add class); one division (mul class)
    per_k = word + _energy({("f64", "add"): 1})
    per_n = _energy({("f64", "add"): 2})
    return _poly((_up(_energy({("f64", "mul"): 1})), {}), (_up(per_n), {"n": 1}), (_up(per_k), {"k": 1}))


def _cost(op: str) -> dict:
    return {"time_ns": _poly(*TIME[op]), "energy_j": _energy_poly(op), "memory_bytes": _poly(*MEMORY[op]),
            "kind": "upper", "provenance": "claimed"}


UNKNOWN_MODEL = {"family": "unknown", "provenance": "claimed"}


def build_descriptor(instance: str = INSTANCE) -> dict:
    """The eca.engine 1.0.0-draft.1 descriptor. descriptor.json next to this
    module is this function's output (a test checks that they agree);
    `describe` fills in implementation.version at load."""
    if instance != INSTANCE:
        raise ValueError(f"unknown sampler instance {instance!r}")
    hooks = ["deterministic-reexecution"]
    ops = []
    for op in (OP_NORMAL, OP_UNIFORM):
        ops.append({"op": op, "inputs": [], "outputs": [{"name": "x", "reprs": ["f64"]}],
                    "error_model": dict(UNKNOWN_MODEL), "cost_model": _cost(op), "replay": "seed+version",
                    "verification_hooks": list(hooks)})
    ops.append({"op": OP_RADEMACHER, "inputs": [], "outputs": [{"name": "x", "reprs": ["i8"]}],
                "error_model": dict(UNKNOWN_MODEL), "cost_model": _cost(OP_RADEMACHER), "replay": "seed+version",
                "verification_hooks": list(hooks)})
    ops.append({"op": OP_SKETCH, "inputs": [], "outputs": [{"name": "omega", "reprs": ["f64"]}],
                "error_model": dict(UNKNOWN_MODEL), "cost_model": _cost(OP_SKETCH), "replay": "seed+version",
                "verification_hooks": list(hooks)})
    ops.append({"op": OP_MEAN, "inputs": [{"name": "v", "reprs": ["f64"]}],
                "outputs": [{"name": "mean", "reprs": ["f64"]}],
                "error_model": dict(UNKNOWN_MODEL), "cost_model": _cost(OP_MEAN), "replay": "seed+version",
                "verification_hooks": list(hooks)})
    return {
        "contract": "eca.engine", "version": dict(D.ENGINE_VERSION),
        "id": D.component_id(instance), "name": instance,
        "implementation": {"lineage": D.LINEAGE, "version": D.implementation_version()},
        "substrate": SUBSTRATE, "trust_domain": "local",
        "contracts": copy.deepcopy(D.CONTRACTS_ENGINE),
        "operations": ops,
        "advisory": {
            "operations": {
                OP_NORMAL: "params {shape: [d1..dr], mean = 0, std = 1}: i.i.d. normal samples, shape = params.shape",
                OP_UNIFORM: "params {shape, low = 0, high = 1}: i.i.d. uniform samples on [low, high)",
                OP_RADEMACHER: "params {shape}: i.i.d. uniform signs in {-1, +1}, as i8",
                OP_SKETCH: "params {n, k}: an n x k matrix of i.i.d. N(0, 1) entries (a Gaussian test matrix)",
                OP_MEAN: ("input v (f64 vector, a <= v_i <= b checked), params {a, b, k, delta}: estimate of "
                          "mean(v) from k indices drawn uniformly with replacement"),
            },
            "bounds": ("samples have no deterministic reference (eca.spec.uncertainty section 1, O1): bound "
                       "unknown. x-sq0.mc.mean: the engine attaches at run time prob.abs, scope joint, tensor "
                       "granularity, eps = (b - a) sqrt(ln(2/delta)/(2k)) (Hoeffding) + binary64 rounding of the "
                       "estimate, BA64, derivation modelled (assumes ideal randomness and a seed drawn "
                       "independently of the input). No draft.1 error-model family states it, so the family is "
                       "unknown and Rule 5.1 caps it at claimed"),
            "seed": ("every call needs the coordinator's seed (0 <= seed < 2^128); a call without one is refused. "
                     "PROV.SEED records it as 16 bytes, little-endian, unsigned"),
            "replay": ("seed+version: the same op, params, inputs, seed and implementation.version give "
                       "byte-identical outputs. A physical true-random sampler would declare log-required"),
            "size_variables": {
                OP_NORMAL: "s = elements drawn (product of params.shape)",
                OP_UNIFORM: "s = elements drawn (product of params.shape)",
                OP_RADEMACHER: "s = elements drawn (product of params.shape)",
                OP_SKETCH: "n, k = params.n, params.k",
                OP_MEAN: "n = length of v, k = params.k",
            },
            "limits": (f"refuses outputs above {MAX_ELEMENTS} elements, k above {MAX_SAMPLES}, rank above "
                       f"{MAX_RANK}"),
            "energy": energy.PROXY_LABEL,
            "cost_models": ("time_ns and memory_bytes: generous upper bounds for the Python prototype, "
                            "uncalibrated (provenance claimed); energy_j: PROXY event counts x constants"),
        },
    }


# ================================================================= engine --
class SamplerEngine(Engine):
    """The sampler. Config (vehicle side, never in the descriptor):
    `max_elements`, `max_samples`."""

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
        if inst != INSTANCE:
            raise ValueError(f"unknown sampler instance {inst!r}")
        self.instance = inst
        self.max_elements = int(self.config.get("max_elements", MAX_ELEMENTS))
        self.max_samples = int(self.config.get("max_samples", MAX_SAMPLES))

    def _cap(self, op: str) -> str:
        em = self.op_entry(op)["error_model"]
        return D.cap(em["family"], em["provenance"])

    def _check_inputs(self, op: str, inputs: list[Value]) -> None:
        entry = self.op_entry(op)
        if len(inputs) != len(entry["inputs"]):
            raise InputRefused(f"{op} takes {len(entry['inputs'])} inputs, got {len(inputs)}")
        for v, port in zip(inputs, entry["inputs"]):
            if v.repr.etype not in port["reprs"]:
                raise InputRefused(f"{op}: input {port['name']} must be one of {port['reprs']}, got {v.repr.etype}")

    def _value(self, op: str, etype: str, data: np.ndarray, inputs: list[Value], lam: LocalError | None,
               seed: int, notes: tuple[str, ...]) -> Value:
        data = c_array(data, data.dtype)
        y = storage_to_f64(etype, data)
        bound = propagate(op, inputs, y, lam, out_gran="tensor", norm="max")
        bound.notes = tuple(bound.notes) + notes
        prov = Prov("engine-output", producer=self.id, op=op, inputs=tuple(v.digest() for v in inputs),
                    seed=seed_to_bytes(seed))
        return Value(Repr(etype, data.shape), data, bound, prov)

    def execute(self, call: Call) -> Result:
        t0 = time.perf_counter_ns()
        if call.op not in OPS:
            raise InputRefused(f"the sampler does not implement {call.op!r}")
        seed = check_seed(call.ctx.seed)
        params = check_params(call.op, call.params, max_elements=self.max_elements, max_samples=self.max_samples)
        self._check_inputs(call.op, list(call.inputs))
        if call.op == OP_MEAN:
            out, events, variates, detail = self._mean(call, params, seed)
        else:
            etype, data = sample(call.op, params, seed)
            note = ("a sample has no deterministic reference (eca.spec.uncertainty section 1, open issue O1): "
                    "bound unknown",)
            out = self._value(call.op, etype, data, [], None, seed, note)
            variates = int(data.size)
            events = _merge(_scaled(WORD_EVENTS, variates), _scaled(ELEMENT_EVENTS[call.op], variates))
            detail = {"elements": variates}
        usage = Usage(wall_ns=time.perf_counter_ns() - t0,
                      energy_proxy_j=_energy(events),
                      conversions=int(variates),
                      bytes_in=int(sum(v.data.nbytes for v in call.inputs)),
                      bytes_out=int(out.data.nbytes),
                      detail=dict(detail, seed_le_hex=seed_to_bytes(seed).hex(), energy_model=energy.PROXY_LABEL,
                                  energy_events={f"{c}.{k}": int(n) for (c, k), n in events.items()},
                                  conversions_counted="random variates produced (bits-to-number conversions)",
                                  words_counted="one 64-bit word per variate (PROXY; rejection sampling may "
                                                "take more)"))
        return Result([out], usage)

    def _mean(self, call: Call, p: dict, seed: int):
        (vv,) = call.inputs
        if vv.repr.affine is not None:
            raise InputRefused("x-sq0.mc.mean: AFFINE on a float etype")
        if len(vv.repr.dims) != 1 or vv.repr.dims[0] < 1:
            raise InputRefused(f"x-sq0.mc.mean: v must be a non-empty vector, got dims {vv.repr.dims}")
        x = vv.denote()
        a, b, k, delta = p["a"], p["b"], p["k"], p["delta"]
        with np.errstate(invalid="ignore"):
            ok = (x >= a) & (x <= b)                     # False for NaN
        if not bool(np.all(ok)):
            i = int(np.flatnonzero(~ok)[0])
            raise InputRefused(f"x-sq0.mc.mean: v[{i}] = {x[i]!r} is outside [a, b] = [{a!r}, {b!r}]; the "
                               "Hoeffding bound needs every element in [a, b]")
        y, eps, detail = mc_mean(np.ascontiguousarray(x, dtype=np.float64), a, b, k, delta, seed)
        lam = LocalError(np.asarray(eps, dtype=np.float64), "modelled", delta)
        notes = (f"Hoeffding: k={k} draws with replacement in [{a!r}, {b!r}], delta={delta!r}; eps includes the "
                 "binary64 rounding of the estimate; derivation modelled: the generator is modelled as ideal "
                 "randomness and the seed as drawn independently of v",)
        if vv.bound.kind != "exact":
            notes += ("v's bound is not exact and x- operations have no composition rule (eca.engine section 4):"
                      " bound unknown",)
        out = self._value(OP_MEAN, "f64", np.asarray(y, dtype=np.float64), [vv], lam, seed, notes)
        n = int(x.size)
        events = _merge(_scaled(WORD_EVENTS, k), {("f64", "add"): k + 2 * n, ("f64", "mul"): 1})
        return out, events, k, detail
