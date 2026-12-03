"""The value that crosses every engine boundary: data, representation tag,
uncertainty bound and provenance (eca.xf 1.0.0-draft.2 section 6, with bound
meanings from eca.spec.uncertainty 1.0.0-draft.3).

These classes are the in-memory form. The wire form is produced by
`eca.contracts.xf`; both carry exactly the same information, plus `extras`,
which holds unknown safe-to-ignore records so that a relay can forward them
(eca.xf Rules 5.2 and 5.3).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from .etypes import ETYPES, storage_to_f64

BOUND_KINDS = ("exact", "abs", "rel", "prob.abs", "prob.rel", "dist.moments", "unknown")
SENSES = ("forward", "backward")
DERIVATIONS = ("claimed", "modelled", "measured", "certified")
NORMS = ("max", "l1", "l2")
GRANS = ("tensor", "element", "block")
MTYPES = ("f64", "f32", "f16", "e8")
ORIGINS = ("program-input", "engine-output", "verifier-output", "fallback-output", "conversion")
ZERO_ID = "0" * 32


def derivation_rank(d: str) -> int:
    return DERIVATIONS.index(d)


def derivation_min(*ds: str) -> str:
    return min(ds, key=derivation_rank)


# --------------------------------------------------------------- granules --
def granule_count(gran: str, dims: tuple[int, ...], block: tuple[int, ...] | None) -> int:
    """Number of granules (uncertainty spec Definition 2.1; eca.xf 6.4)."""
    if gran == "tensor":
        return 1
    if gran == "element":
        return int(np.prod(dims, dtype=np.int64)) if dims else 1
    if gran == "block":
        if block is None or len(block) != len(dims):
            raise ValueError("block rank must equal tensor rank")
        n = 1
        for d, b in zip(dims, block):
            n *= -(-d // b)
        return n
    raise ValueError(f"unknown granularity {gran!r}")


def granule_index(gran: str, dims: tuple[int, ...], block: tuple[int, ...] | None) -> np.ndarray:
    """For every element in row-major order, the index of its granule
    (granules ordered row-major by tile index). Shape: (number of elements,)."""
    n = int(np.prod(dims, dtype=np.int64)) if dims else 1
    if gran == "tensor":
        return np.zeros(n, dtype=np.int64)
    if gran == "element":
        return np.arange(n, dtype=np.int64)
    if gran == "block":
        if not dims:
            return np.zeros(1, dtype=np.int64)
        idx = np.indices(dims).reshape(len(dims), -1)
        tiles = [-(-d // b) for d, b in zip(dims, block)]
        g = np.zeros(idx.shape[1], dtype=np.int64)
        for k in range(len(dims)):
            g = g * tiles[k] + idx[k] // block[k]
        return g
    raise ValueError(f"unknown granularity {gran!r}")


# --------------------------------------------------------------- records --
@dataclass(frozen=True)
class Affine:
    """eca.xf AFFINE: denoted value = scale[g(i)] * q_i for integer / trit5 etypes."""
    stype: str                       # 'f64' | 'f32' | 'f16'
    gran: str                        # 'tensor' | 'block'  ('element' is E_DOMAIN)
    block: tuple[int, ...] | None
    scales: np.ndarray               # float64, each exactly representable in stype

    def __post_init__(self):
        object.__setattr__(self, "scales", np.asarray(self.scales, dtype=np.float64))


@dataclass(frozen=True)
class Repr:
    etype: str
    dims: tuple[int, ...]
    affine: Affine | None = None
    notes: tuple[str, ...] = ()

    def __post_init__(self):
        if self.etype not in ETYPES:
            raise ValueError(f"etype {self.etype!r} is not in eca.xf draft.2")
        object.__setattr__(self, "dims", tuple(int(d) for d in self.dims))

    @property
    def count(self) -> int:
        return int(np.prod(self.dims, dtype=np.int64)) if self.dims else 1


@dataclass
class Bound:
    """An uncertainty bound (uncertainty spec section 3; eca.xf 6.4).

    `eps` holds one magnitude per granule (for dist.moments: the mean bounds).
    For sense='backward' (linalg.solve only) eps = [eps_A, eps_b]."""
    kind: str
    sense: str = "forward"
    derivation: str = "claimed"
    norm: str = "max"
    gran: str = "tensor"
    block: tuple[int, ...] | None = None
    mtype: str = "f64"
    eps: np.ndarray | None = None
    sigma: np.ndarray | None = None
    delta: float | None = None
    scope: str | None = None        # 'joint' | 'each'
    family: str | None = None       # 'any' | 'gaussian'
    corr: str | None = None         # 'any' | 'independent'
    evidence: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def __post_init__(self):
        if self.kind not in BOUND_KINDS:
            raise ValueError(f"unknown bound kind {self.kind!r}")
        if self.eps is not None:
            self.eps = np.asarray(self.eps, dtype=np.float64).reshape(-1)
        if self.sigma is not None:
            self.sigma = np.asarray(self.sigma, dtype=np.float64).reshape(-1)

    @staticmethod
    def exact(derivation: str = "certified") -> "Bound":
        return Bound("exact", derivation=derivation)

    @staticmethod
    def unknown() -> "Bound":
        return Bound("unknown", derivation="claimed")

    @property
    def is_probabilistic(self) -> bool:
        return self.kind in ("prob.abs", "prob.rel")

    @property
    def carries_magnitudes(self) -> bool:
        return self.kind not in ("exact", "unknown")


@dataclass
class Prov:
    origin: str
    producer: str = ZERO_ID          # 32 lowercase hex digits
    op: str = ""
    inputs: tuple[str, ...] | None = None    # DIGEST hex of each input, operand order
    seed: bytes | None = None
    verified: tuple[str, str] | None = None  # (verifier id hex, 'pass' | 'fail')
    notes: tuple[str, ...] = ()

    def __post_init__(self):
        if self.origin not in ORIGINS:
            raise ValueError(f"unknown origin {self.origin!r}")


@dataclass
class Value:
    repr: Repr
    data: np.ndarray
    bound: Bound
    prov: Prov
    notes: tuple[str, ...] = ()
    # Unknown safe-to-ignore records seen when this value was decoded, kept
    # for byte-exact forwarding (Rule 5.2). Opaque to everything but the codec.
    extras: dict[str, Any] = field(default_factory=dict)
    # Cache of digest(). init=False: dataclasses.replace() resets it rather
    # than carry it to new content. It is only a cache: it goes stale if
    # `data` is changed in place after digest(), so nothing that crosses a
    # boundary trusts it (the codec and eca.boundary recompute and compare;
    # review X-XF-1). Code that re-bounds a value with unchanged data may
    # assign it.
    _digest: str | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self):
        st = ETYPES[self.repr.etype].storage
        arr = np.asarray(self.data)
        if arr.dtype != st:
            raise TypeError(f"{self.repr.etype} data must be stored as {st}, got {arr.dtype}")
        if tuple(arr.shape) != self.repr.dims:
            raise ValueError(f"data shape {arr.shape} != repr dims {self.repr.dims}")
        self.data = arr

    # The digest names representation + elements, not bound or provenance
    # (eca.xf 6.6), so re-bounding keeps it. It detects accidental corruption
    # only; it does not authenticate (an intermediary can recompute it).
    # Cached: after changing `data` in place, xf.checked_digest(v) reports
    # the stale cache (E_DIGEST) and xf.value_digest(v) gives the fresh one.
    def digest(self) -> str:
        if self._digest is None:
            from eca.contracts import xf  # local import: codec depends on this module
            self._digest = xf.value_digest(self)
        return self._digest

    def denote(self) -> np.ndarray:
        """Denoted reals as binary64, shape = dims. Exact for float etypes;
        AFFINE products s*q are rounded to nearest (use bounds where it matters)."""
        x = storage_to_f64(self.repr.etype, self.data)
        a = self.repr.affine
        if a is not None:
            g = granule_index(a.gran, self.repr.dims, a.block).reshape(self.repr.dims)
            x = x * a.scales[g]
        return x

    def with_bound(self, bound: Bound) -> "Value":
        """Same content (and digest), new bound; extras that are not copy-safe
        are the codec's concern (Rule 5.3 applies when content changes)."""
        v = replace(self, bound=bound)
        v._digest = self._digest
        return v


def f64_value(x, *, bound: Bound | None = None, prov: Prov | None = None) -> Value:
    """Convenience: a binary64 tensor value (program input by default, exact)."""
    arr = np.ascontiguousarray(np.asarray(x, dtype=np.float64))
    return Value(Repr("f64", tuple(arr.shape)), arr,
                 bound if bound is not None else Bound.exact(),
                 prov if prov is not None else Prov("program-input"))


def finite_or_inf(x: float) -> float:
    return x if not math.isnan(x) else math.inf
