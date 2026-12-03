"""Executable reference for eca.spec.uncertainty 1.0.0-draft.3.

This is part of the specification, not a prototype. It exists so that the
rules of uncertainty.md (sections 5 to 8) can be checked mechanically, and so
that independent implementations have bits to compare against (vectors.json).
It favours clarity over speed.

Plain Python floats are IEEE 754 binary64. CPython performs each float
operation as one binary64 operation, rounded to nearest-even, with no fused
multiply-add and no extended precision. check_fp_environment() confirms the
floating-point mode at import (Rule 7.1: a conforming checker verifies it at
start-up).

Every bound formula here follows Rule 7.1's canonical evaluation order:
  - left-associative: a + b + c is (a + b) + c;
  - a sum is taken in increasing index order, and its first term enters
    unchanged: sum(t_1..t_n) = (...((t_1 + t_2) + t_3) + ...) + t_n;
  - a matrix-vector product is computed row by row, each row a sum as above;
  - a scalar factor multiplies the finished product: g |A||x| is g * (|A||x|)_i;
  - no FMA.

Part 2 of draft.3 adds the semantic rules: value states and trit5c control
codes (section 3), located values and seeds (sections 1, 3), the effective
derivation (Definition 4.3), signed intervals abs.interval (sections 3, 5,
6.2), the independence licence (Rule 6.4), categorical values, decisions and
samplers (section 6.8), and the defect allowance and outcomes (section 8).

The answer to the two adversarial reviews of draft.3 (2026-12-02) adds
prob_charge and attempt_charge (R-SELECT's charge per launched attempt),
defect forms in delta_defect_total, defect_lineages, commit_evidence,
granule_indices, states_matmul, attested_state, trit5c_event, bound_meets and
prf_seed, and changes select_delta, requirement_outcome, src_union,
r_prob_ind, convert_local, attestation_valid, effective_derivation,
restrict_bound, trit5c_slot_state, trit5c_send and seeded_derivation (see the
changelog of uncertainty.md).

Only the standard library is used.
"""
from __future__ import annotations

import hashlib
import hmac
import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Callable, Collection, Mapping, Sequence

INF = math.inf
MAX64 = float.fromhex("0x1.fffffffffffffp+1023")

# --- Section 7: bound arithmetic, profile bound_arith = "ba64" ---------------

BOUND_ARITH = "ba64"
BOUND_ARITH_PROFILE = 1
SUBNORMAL_MODES = ("gradual", "ftz", "ftz+daz")


class Inapplicable(ValueError):
    """A rule's hypothesis failed, or a lower bound is NaN (Rule 7.1).

    The rule then says nothing. It is never silently wrong."""


class Inconsistent(ValueError):
    """Two bounds on one value contradict each other (Rule 6.3 for
    abs.interval): at least one is false, through a fault or a defect."""


# Start-up probes: (what it guards, op, a, b, result under RN-even binary64
# with gradual underflow). Each result differs under the mode it guards against
# (test_reference.py checks this on the exact simulator).
FP_PROBES = [
    ("round to nearest, tie to even (down)", "+", "0x1p+0", "0x1p-53", "0x1p+0"),
    ("round to nearest (0.75 ulp rounds up)", "+", "0x1p+0", "0x1.8p-53", "0x1.0000000000001p+0"),
    ("round to nearest, tie to even (up)", "+", "0x1.0000000000001p+0", "0x1p-53", "0x1.0000000000002p+0"),
    ("round to nearest (negative)", "-", "-0x1p+0", "0x1p-53", "-0x1p+0"),
    ("no FTZ: subnormal product", "*", "0x1p-1022", "0x1p-1", "0x1p-1023"),
    ("no FTZ: subnormal difference", "-", "0x1.8p-1022", "0x1p-1022", "0x1p-1023"),
    ("no DAZ: subnormal factor", "*", "0x1p-1074", "0x1p+1000", "0x1p-74"),
    ("no DAZ: subnormal addends", "+", "0x1.8p-1023", "0x1.8p-1023", "0x1.8p-1022"),
]
_OPS = {"+": lambda a, b: a + b, "-": lambda a, b: a - b, "*": lambda a, b: a * b}


def check_fp_environment() -> None:
    """Rule 7.1 start-up check of the floating-point mode BA64 needs.

    Round-to-nearest-even, gradual underflow on outputs (no FTZ) and on inputs
    (no DAZ), and binary64 storage. Operands come from float.fromhex, which
    builds bit patterns without arithmetic. Raises RuntimeError on failure."""
    h = float.fromhex
    bad = [name for name, op, a, b, want in FP_PROBES if _OPS[op](h(a), h(b)) != h(want)]
    if (h("0x1p+53") + 1.0) - h("0x1p+53") != 0.0:
        bad.append("binary64 storage (no extended precision)")
    if bad:
        raise RuntimeError("BA64 floating-point mode check failed: " + "; ".join(bad))


def up(x: float) -> float:
    """nextUp(x) of an RN result. NaN becomes +inf (Rule 7.1)."""
    if x != x or x == INF:
        return INF
    return math.nextafter(x, INF)


def down(x: float) -> float:
    """nextDown(x) of an RN result. A NaN lower bound makes the rule inapplicable."""
    if x != x:
        raise Inapplicable("NaN in a lower-bound computation")
    if x == -INF:
        return -INF
    return math.nextafter(x, -INF)


def _rn_mul_upper(a: float, b: float) -> float:
    """RN(a*b) inside an upper bound. A zero factor there is exact (a value,
    a constant, or an upper bound <= 0 on a non-negative quantity), so
    0 * (+-inf) is 0 (Rule 7.1), not NaN."""
    if (a == 0.0 and math.isinf(b)) or (b == 0.0 and math.isinf(a)):
        return 0.0
    return a * b


def add_up(a: float, b: float) -> float:
    return up(a + b)


def sub_up(a: float, b: float) -> float:
    return up(a - b)


def add_down(a: float, b: float) -> float:
    return down(a + b)


def sub_down(a: float, b: float) -> float:
    return down(a - b)


def mul_up(a: float, b: float) -> float:
    return up(_rn_mul_upper(a, b))


def mul_down(a: float, b: float) -> float:
    return down(a * b)


def div_up(a: float, b: float) -> float:
    """Upper bound of a/b for a >= 0 and b > 0 (b already a lower bound)."""
    if not b > 0:
        raise Inapplicable("denominator lower bound not positive")
    return up(a / b)


def div_down(a: float, b: float) -> float:
    """Lower bound of a/b for b > 0 (b already an upper bound)."""
    if not b > 0:
        raise Inapplicable("denominator not positive")
    return down(a / b)


def sqrt_up(a: float) -> float:
    if a != a:
        return INF
    if a < 0:
        raise Inapplicable("square root of a negative upper bound")
    return up(math.sqrt(a))


def sqrt_down(a: float) -> float:
    """down(sqrt(a)) = nextDown(RN(sqrt(a))); a < 0 is read as 0 (a lower
    bound of a non-negative quantity)."""
    if a != a:
        raise Inapplicable("NaN in a lower-bound computation")
    return down(math.sqrt(max(a, 0.0)))


def sum_up(xs: Sequence[float]) -> float:
    """Canonical upper-bound sum: first term unchanged, then left to right."""
    s = None
    for x in xs:
        s = x if s is None else add_up(s, x)
    return 0.0 if s is None else s


def sum_down(xs: Sequence[float]) -> float:
    s = None
    for x in xs:
        s = x if s is None else add_down(s, x)
    return 0.0 if s is None else s


def sum_rn(xs: Sequence[float]) -> float:
    """Canonical RN sum, for quantities that are not bounds (r_hat)."""
    s = None
    for x in xs:
        s = x if s is None else s + x
    return 0.0 if s is None else s


def const_up(c) -> float:
    """RU(c): the least binary64 >= c (Rule 7.1, constants in upper bounds)."""
    q = Fraction(c)
    try:
        f = float(q)
    except OverflowError:
        return INF if q > 0 else -MAX64
    while Fraction(f) < q:
        f = math.nextafter(f, INF)
        if f == INF:
            return INF
    while True:
        g = math.nextafter(f, -INF)
        if g != -INF and Fraction(g) >= q:
            f = g
        else:
            return f


def const_down(c) -> float:
    """RD(c): the greatest binary64 <= c (constants in lower bounds)."""
    return -const_up(-Fraction(c))


def satisfies_le(bound: float, threshold: float) -> bool:
    """bound <= threshold, written so that a NaN never satisfies (Rule 7.1)."""
    return bound <= threshold


# --- Engine formats (section 6.2) ---------------------------------------------


@dataclass(frozen=True)
class BinaryFormat:
    """A binary floating-point format with round-to-nearest-even.

    p: precision in bits, implicit bit included. emin: exponent of the
    smallest normal number. max_finite: largest finite value."""

    name: str
    p: int
    emin: int
    emax: int
    max_finite: Fraction
    has_inf: bool = True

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
        """RN does not overflow or saturate iff |x| < max_finite + ulp_max/2
        (sufficient for every format here)."""
        return self.max_finite + self.ulp_max / 2


def _ieee(name: str, p: int, emin: int, emax: int) -> BinaryFormat:
    return BinaryFormat(name, p, emin, emax, (2 - Fraction(2) ** (1 - p)) * Fraction(2) ** emax)


BINARY64 = _ieee("binary64", 53, -1022, 1023)
BINARY32 = _ieee("binary32", 24, -126, 127)
BINARY16 = _ieee("binary16", 11, -14, 15)
BFLOAT16 = _ieee("bfloat16", 8, -126, 127)
# OCP FP8 E4M3: no infinity; S.1111.111 is NaN, so the largest finite is 448.
E4M3 = BinaryFormat("e4m3", 4, -6, 8, Fraction(448), has_inf=False)

U64 = 2.0 ** -53          # unit roundoff of binary64, round to nearest
# eta = 2^-1075 is not a binary64 number; RU(2^-1075) = 2^-1074.
ETA64_UP = math.nextafter(0.0, INF)


def gamma_up(n: int, u: float = U64) -> float:
    """Upper bound of gamma_n = n u / (1 - n u)."""
    nu = mul_up(float(n), u)
    den = sub_down(1.0, nu)
    if not den > 0:
        raise Inapplicable("n*u >= 1: gamma_n undefined")
    return div_up(nu, den)


def _eta_mode(fmt: BinaryFormat, subnormals: str) -> float:
    """The additive underflow term per operation: eta under gradual
    underflow, 2^emin when outputs are flushed (ftz, ftz+daz)."""
    if subnormals == "gradual":
        return const_up(fmt.eta)
    if subnormals in ("ftz", "ftz+daz"):
        return const_up(fmt.tiny)
    raise ValueError(f"unknown subnormals mode {subnormals!r}")


# --- Local error models (section 6.2) -----------------------------------------


def local_add(y_hat: float, fmt: BinaryFormat = BINARY64, subnormals: str = "gradual") -> float:
    """gradual: u|y|. ftz, ftz+daz: u|y| + 2^emin."""
    lam = mul_up(const_up(fmt.u), abs(y_hat))
    if subnormals == "gradual":
        return lam
    return add_up(lam, _eta_mode(fmt, subnormals))


def local_mul(y_hat: float, fmt: BinaryFormat = BINARY64, subnormals: str = "gradual") -> float:
    """u|y| + eta (gradual) or u|y| + 2^emin (ftz, ftz+daz)."""
    return add_up(mul_up(const_up(fmt.u), abs(y_hat)), _eta_mode(fmt, subnormals))


def local_matvec(A: Sequence[Sequence[float]], x: Sequence[float],
                 fmt: BinaryFormat = BINARY64, subnormals: str = "gradual") -> list[float]:
    """Lambda = gamma_n |A||x| + n eta' (1 + gamma_n), componentwise.

    eta' = eta (gradual) or 2^emin (ftz, ftz+daz). Any summation order, with
    or without FMA (section 6.2)."""
    n = len(x)
    g = gamma_up(n, const_up(fmt.u))
    tail = mul_up(mul_up(float(n), _eta_mode(fmt, subnormals)), add_up(1.0, g))
    out = []
    for row in A:
        s = sum_up([mul_up(abs(a), abs(xj)) for a, xj in zip(row, x)])
        out.append(add_up(mul_up(g, s), tail))
    return out


def is_subnormal(x: float, fmt: BinaryFormat = BINARY64) -> bool:
    return x != 0 and abs(Fraction(x)) < fmt.tiny


def daz_read(x_hat: float, alpha: float, fmt: BinaryFormat = BINARY64) -> tuple[float, float]:
    """DAZ as an input R-CONVERT (section 6.2): a subnormal input is read as 0,
    with lambda <= 2^emin, so its bound becomes lambda + alpha. Returns the
    value the engine reads and its bound."""
    if is_subnormal(x_hat, fmt):
        return 0.0, add_up(const_up(fmt.tiny), alpha)
    return x_hat, alpha


# --- Composition rules, elementwise abs (section 6.2) -------------------------


def r_add(lam: float, alpha: float, beta: float) -> float:
    """(lambda + alpha) + beta."""
    return add_up(add_up(lam, alpha), beta)


def r_mul(lam: float, a_hat: float, b_hat: float, alpha: float, beta: float) -> float:
    """((lambda + |a|beta) + |b|alpha) + alpha beta."""
    s = add_up(lam, mul_up(abs(a_hat), beta))
    s = add_up(s, mul_up(abs(b_hat), alpha))
    return add_up(s, mul_up(alpha, beta))


def matvec_up(M: Sequence[Sequence[float]], v: Sequence[float]) -> list[float]:
    """(M v)_i upper bound for non-negative M and v: row by row, canonical sums."""
    return [sum_up([mul_up(m, vj) for m, vj in zip(row, v)]) for row in M]


def r_matvec(Lam: Sequence[float], A_hat, x_hat, EA, beta) -> list[float]:
    """|y - A*x*| <= ((Lam + |A|beta) + EA|x|) + EA beta, componentwise."""
    absA = [[abs(a) for a in row] for row in A_hat]
    absx = [abs(v) for v in x_hat]
    t1, t2, t3 = matvec_up(absA, beta), matvec_up(EA, absx), matvec_up(EA, beta)
    return [add_up(add_up(add_up(Lam[i], t1[i]), t2[i]), t3[i]) for i in range(len(A_hat))]


def r_matvec_norm_inf(Lam: Sequence[float], A_hat, x_hat, eps_A: float, beta: float) -> float:
    """||y - A*x*||_inf <= (||Lam|| + ||A|| beta) + eps_A (||x|| + beta)."""
    s = add_up(norm_up(Lam, "max"), mul_up(mat_inf_up(A_hat), beta))
    return add_up(s, mul_up(eps_A, add_up(norm_up(x_hat, "max"), beta)))


def r_matvec_norm_2(Lam: Sequence[float], A_hat, x_hat, eps_A_fro: float, beta: float) -> float:
    """||y - A*x*||_2 <= (||Lam||_2 + ||A||_F beta) + eps_A (||x||_2 + beta)."""
    s = add_up(norm_up(Lam, "l2"), mul_up(mat_fro_up(A_hat), beta))
    return add_up(s, mul_up(eps_A_fro, add_up(norm_up(x_hat, "l2"), beta)))


def entrywise_to_induced_inf(norm: str, eps: float, n: int) -> float:
    """Entrywise tensor bound on an m x n matrix -> bound on ||dA||_inf."""
    if norm == "max":
        return mul_up(float(n), eps)
    if norm == "l2":
        return mul_up(sqrt_up(float(n)), eps)
    if norm == "l1":
        return eps
    raise ValueError(norm)


# --- R-CONVERT (section 6.2) ----------------------------------------------------


def convert_local(x_hat: float, y_hat: float, fmt: BinaryFormat, subnormals: str = "gradual") -> float:
    """lambda for y = RN_t(x) into format t.

    u_t|y| + eta_t only without overflow or saturation, which the converter
    checks on the value it converts: |x| < max_t + ulp_t/2. A saturated or
    overflowed element gets +inf.

    subnormals is the converter's own mode (section 6.2): "gradual" needs
    gradual underflow on the result; a converter that flushes tiny results
    ("ftz", "ftz+daz") gets u_t|y| + 2^emin_t. Under "ftz+daz" a subnormal
    input in its source format is read as 0 first: model that with daz_read
    in the source format, then convert the value read."""
    if not math.isfinite(y_hat) or not abs(x_hat) < const_down(fmt.overflow_threshold):
        return INF
    u_t = const_up(fmt.u)
    return add_up(mul_up(u_t, abs(y_hat)), _eta_mode(fmt, subnormals))


def quantize_local(x_hat: float, s: float, quotient: str = "exact", y_hat: float | None = None) -> float:
    """lambda for y = q*s with q = round(x/s) and no clipping.

    quotient="exact": q is the integer nearest the exact x/s: lambda = s/2.
    quotient="binary64": q = round(fl(x/s)): lambda = s/2 + u|x| + s eta,
    since |fl(x/s) - x/s| <= u|x/s| + eta.
    y_hat given: the dequantized value is fl(q*s) and u|y| + eta is added."""
    lam = mul_up(0.5, s)
    if quotient == "binary64":
        lam = add_up(add_up(lam, mul_up(U64, abs(x_hat))), mul_up(s, ETA64_UP))
    elif quotient != "exact":
        raise ValueError(quotient)
    if y_hat is not None:
        lam = add_up(lam, add_up(mul_up(U64, abs(y_hat)), ETA64_UP))
    return lam


# --- Norms under BA64 -----------------------------------------------------------


def norm_up(v: Sequence[float], nu: str) -> float:
    if nu == "max":
        return max((abs(x) for x in v), default=0.0)  # exact
    if nu == "l1":
        return sum_up([abs(x) for x in v])
    if nu == "l2":
        return sqrt_up(sum_up([mul_up(abs(x), abs(x)) for x in v]))
    raise ValueError(nu)


def norm_down(v: Sequence[float], nu: str) -> float:
    if nu == "max":
        return max((abs(x) for x in v), default=0.0)
    if nu == "l1":
        return sum_down([abs(x) for x in v])
    if nu == "l2":
        return sqrt_down(sum_down([mul_down(abs(x), abs(x)) for x in v]))
    raise ValueError(nu)


def vec_inf_up(v: Sequence[float]) -> float:
    return norm_up(v, "max")


def mat_inf_up(M: Sequence[Sequence[float]]) -> float:
    """Induced infinity norm (max row sum), upper bound."""
    return max((sum_up([abs(a) for a in row]) for row in M), default=0.0)


def mat_inf_down(M: Sequence[Sequence[float]]) -> float:
    """Induced infinity norm, lower bound (down-rounded row sums)."""
    return max((sum_down([abs(a) for a in row]) for row in M), default=0.0)


def mat_fro_up(M: Sequence[Sequence[float]]) -> float:
    """Frobenius norm, upper bound; entries in row-major order."""
    return norm_up([a for row in M for a in row], "l2")


def granule_indices(shape: Sequence[int], block: Sequence[int] | None) -> list[list[int]]:
    """Definition 2.1 with Rule 7.1's element order. Returns the granules of a
    tensor of the given shape, each as the flat row-major positions of its
    elements, in row-major order within the granule; the granules themselves
    are in row-major order of their tile index. block=None is tensor
    granularity; a block of all 1s is element granularity. Every sum and norm
    over a granule (l1, l2, C4b, nu(v_g), C11c) takes its elements in this order."""
    r = len(shape)
    if block is None:
        block = list(shape) if r else []
    if len(block) != r or any(b < 1 for b in block):
        raise ValueError("block must give a tile size >= 1 for every axis")
    strides = [1] * r
    for k in range(r - 2, -1, -1):
        strides[k] = strides[k + 1] * shape[k + 1]

    def rowmajor(ranges):
        out = [[]]
        for rg in ranges:
            out = [p + [i] for p in out for i in rg]
        return out

    tiles = rowmajor([range(-(-n // b)) for n, b in zip(shape, block)])
    granules = []
    for t in tiles:
        ranges = [range(t[k] * block[k], min((t[k] + 1) * block[k], shape[k])) for k in range(r)]
        granules.append([sum(i * s for i, s in zip(idx, strides)) for idx in rowmajor(ranges)])
    return granules


# --- Section 5: implication between bounds --------------------------------------

DETERMINISTIC_KINDS = ("exact", "abs", "rel")
PROB_KINDS = ("prob.abs", "prob.rel")


def c3(eps: float, nu_from: str, nu_to: str, m: int) -> float:
    """abs_nu(eps) => abs_nu'(c eps) on a granule of m elements (Lemma 2.3)."""
    if nu_from == nu_to or (nu_from, nu_to) in (("l1", "l2"), ("l1", "max"), ("l2", "max")):
        return eps
    if (nu_from, nu_to) in (("max", "l2"), ("l2", "l1")):
        return mul_up(sqrt_up(float(m)), eps)
    if (nu_from, nu_to) == ("max", "l1"):
        return mul_up(float(m), eps)
    raise ValueError((nu_from, nu_to))


def c4a(kind: str, eps_g: float, size: int) -> list[float]:
    """Granule -> element: each element gets eps_g. abs and prob.abs only
    (delta and scope unchanged); rel and prob.rel go through C5a first."""
    if kind not in ("exact", "abs", "prob.abs"):
        raise Inapplicable(f"C4a does not apply to {kind}: apply C5a first")
    return [eps_g] * size


def c4b(kind: str, eps_elems: Sequence[float], nu: str, scope: str | None = None) -> float:
    """Element -> coarser granule. abs, or prob.abs with scope joint; scope
    each goes through C7b first."""
    if kind == "prob.abs":
        if scope != "joint":
            raise Inapplicable("C4b needs scope joint: apply C7b first")
    elif kind not in ("exact", "abs"):
        raise Inapplicable(f"C4b does not apply to {kind}")
    if nu == "max":
        return max(eps_elems, default=0.0)
    if nu == "l1":
        return sum_up(list(eps_elems))
    if nu == "l2":
        return sqrt_up(sum_up([mul_up(e, e) for e in eps_elems]))
    raise ValueError(nu)


def c5a(eps: float, vnorm_up: float) -> float:
    """rel(eps) => abs(eps nu(v)/(1 - eps)); nu(v) as an upper bound."""
    if not eps < 1:
        raise Inapplicable("C5a needs eps < 1")
    return div_up(mul_up(eps, vnorm_up), sub_down(1.0, eps))


def c5b(eps: float, vnorm_down: float) -> float:
    """abs(eps) => rel(eps/(nu(v) - eps)); nu(v) as a lower bound."""
    if not vnorm_down > eps:
        raise Inapplicable("C5b needs nu(v) > eps")
    return div_up(eps, sub_down(vnorm_down, eps))


def c7b(delta: float, n_granules: int) -> float:
    """scope each -> joint: |G| delta (union bound)."""
    return mul_up(float(n_granules), delta)


def c9a(mu: float, sigma: float, k: float) -> tuple[float, float]:
    """Chebyshev: eps = mu + k sigma, delta = 1/(k k), any k > 0."""
    if not k > 0:
        raise Inapplicable("C9a needs k > 0")
    return add_up(mu, mul_up(k, sigma)), div_up(1.0, mul_down(k, k))


# Least binary64 >= erfc(k/sqrt 2), computed in exact rational arithmetic by
# erfc_table.py (checked by test_reference.py). Each entry is the tightest.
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


def c9b(mu: float, sigma: float, k: int, lam_round: float) -> tuple[float, float, str]:
    """family=gaussian (pre-rounding error) => prob.abs, scope each:
    eps = (mu + k sigma) + lambda_round, delta = ERFC_K_SQRT2_UP[k].
    Derivation at most modelled."""
    if k not in ERFC_K_SQRT2_UP:
        raise Inapplicable("C9b: k must be one of 1..8")
    eps = add_up(add_up(mu, mul_up(float(k), sigma)), lam_round)
    return eps, ERFC_K_SQRT2_UP[k], "modelled"


# --- Rule 6.3: conjunction --------------------------------------------------------


def conjunction(kind: str, eps1: Sequence[float], eps2: Sequence[float],
                delta1: float = 0.0, delta2: float = 0.0, scope: str = "joint"):
    """Granule-wise minimum of two bounds on the same value, same form.

    exact/abs/rel: (min, 0). prob.*: (min, delta1 + delta2), scope joint
    (scope each goes through C7b first)."""
    mins = [min(a, b) for a, b in zip(eps1, eps2)]
    if kind in DETERMINISTIC_KINDS:
        return mins, 0.0
    if kind in PROB_KINDS:
        if scope != "joint":
            raise Inapplicable("Rule 6.3 on prob needs scope joint: apply C7b first")
        return mins, add_up(delta1, delta2)
    raise Inapplicable(f"Rule 6.3 not defined for {kind}")


# --- Section 6.5: probabilistic and distributional inputs ----------------------


def r_prob_delta(deltas: Sequence[float]) -> float:
    """R-PROB: sum of the inputs' and the local error's delta (union bound)."""
    return sum_up(list(deltas))


def r_prob_ind_delta(deltas: Sequence[float]) -> float:
    """R-PROB-IND arithmetic: 1 - prod(1 - delta_k). Use r_prob_ind, which
    also checks the independence licence (Rule 6.4)."""
    p = None
    for d in deltas:
        f = sub_down(1.0, d)
        p = f if p is None else mul_down(p, f)
    return sub_up(1.0, 1.0 if p is None else p)


# Noise-source sets (Rule 6.4; wp1's src). A set is a frozenset of source
# names, or ANY, which meets every set. A missing set reads as ANY.
ANY = "ANY"


@dataclass(frozen=True)
class NoiseModel:
    """A named statistical model of the joint noise of several values (D-formal-29).

    derivation: the model's own derivation. evidence: measurement-log record
    IDs, needed for a measured model."""

    name: str
    derivation: str
    evidence: tuple[str, ...] = ()


def src_union(sets: Sequence, cap: int, *, own):
    """The noise-source set of an operation's result (Rule 6.4): the
    operation's own sources (the engine instance, bank, seed and calibration
    epoch that produced it, and its shared environment) together with its
    inputs' sets. ANY if one of them is ANY, if own is None (a missing set
    reads as ANY), or if the union has more than cap names. Two outputs of one
    bank from exact inputs therefore share the bank's name."""
    if own is None or own == ANY or any(s == ANY for s in sets):
        return ANY
    u = frozenset(own).union(*sets)
    return ANY if len(u) > cap else u


def independence_licence(src_sets: Sequence, model: NoiseModel | None) -> str:
    """Rule 6.4 (D-formal-29). An independence rule needs both: pairwise disjoint
    noise-source sets, none ANY, and a named statistical model of the joint
    noise. Returns the derivation cap: measured for a measured model with
    evidence, else at most modelled; never certified."""
    if model is None or not model.name:
        raise Inapplicable("D-formal-29: disjoint noise-source sets alone license nothing; a named model is required")
    seen: set = set()
    for s in src_sets:
        if s == ANY:
            raise Inapplicable("a noise-source set is ANY")
        if seen & s:
            raise Inapplicable("noise-source sets overlap")
        seen |= s
    if model.derivation == "measured" and model.evidence:
        return "measured"
    return derivation_min(model.derivation, "modelled")


def r_prob_ind(deltas: Sequence[float], src_sets: Sequence, model: NoiseModel | None) -> tuple[float, str]:
    """R-PROB-IND under its licence: (delta, derivation cap).

    One noise-source set per factor, in the order of deltas: every input's,
    and the local error's (the operation's own sources) when its delta is
    multiplied in. Rule 6.4 checks all of them, so an input produced earlier
    by the bank whose noise is the local error does not pass."""
    if len(src_sets) != len(deltas):
        raise Inapplicable("Rule 6.4: one noise-source set per factor, the local error's included")
    cap = independence_licence(src_sets, model)
    return r_prob_ind_delta(deltas), cap


def r_moments(c: Sequence[float], mu: Sequence[float], sigma: Sequence[float],
              L: float = 0.0, uncorrelated: str | None = None,
              local_independent: bool = False, licence: str | None = None) -> dict:
    """R-MOMENTS for y = sum_j c_j x_j, exact c_j.

    L: a deterministic bound on |lambda| valid for every outcome. It adds to
    both the mean bound and the sd bound (sd(lambda) <= sup|lambda|).
    uncorrelated: None (Minkowski, always valid), "within-value" (the x_j are
    elements of one value with corr = independent) or "disjoint-src"
    (different values: needs licence, the cap that independence_licence
    returned, Rule 6.4 and D-formal-29). local_independent: the local error is
    independent of the inherited error (root-sum-square; modelled). The
    output corr is always "any"."""
    if uncorrelated == "disjoint-src" and licence is None:
        raise Inapplicable("R-MOMENTS across values needs an independence licence (Rule 6.4)")
    mu_y = add_up(sum_up([mul_up(abs(cj), m) for cj, m in zip(c, mu)]), L)
    if uncorrelated is None:
        s = sum_up([mul_up(abs(cj), sj) for cj, sj in zip(c, sigma)])
    elif uncorrelated in ("within-value", "disjoint-src"):
        t = [mul_up(abs(cj), sj) for cj, sj in zip(c, sigma)]
        s = sqrt_up(sum_up([mul_up(tj, tj) for tj in t]))
    else:
        raise ValueError(uncorrelated)
    if local_independent:
        sigma_y = sqrt_up(add_up(mul_up(s, s), mul_up(L, L)))
    else:
        sigma_y = add_up(s, L)
    caps = ([licence] if uncorrelated == "disjoint-src" else []) + (["modelled"] if local_independent else [])
    cap = derivation_min(*caps) if caps else None
    return {"mu": mu_y, "sigma": sigma_y, "corr": "any", "family": "any", "derivation_cap": cap}


# --- Linear solve (section 6.3) -----------------------------------------------------


def residual_rn(A_hat, b_hat, x_hat) -> list[float]:
    """r_hat = b - A x in RN, canonical order: the row's dot product first
    (increasing index, no FMA), then one subtraction."""
    return [b_hat[i] - sum_rn([a * xj for a, xj in zip(row, x_hat)]) for i, row in enumerate(A_hat)]


def residual_bound_inf(A_hat, b_hat, x_hat) -> float:
    """||r||_inf <= ||r_hat|| + gamma_{n+1} || |b| + |A||x| || + (n+1) eta (1 + gamma_{n+1})."""
    n = len(x_hat)
    r_hat = residual_rn(A_hat, b_hat, x_hat)
    mags = [add_up(abs(b_hat[i]), sum_up([mul_up(abs(a), abs(xj)) for a, xj in zip(row, x_hat)]))
            for i, row in enumerate(A_hat)]
    g = gamma_up(n + 1)
    tail = mul_up(mul_up(float(n + 1), ETA64_UP), add_up(1.0, g))
    return add_up(add_up(norm_up(r_hat, "max"), mul_up(g, norm_up(mags, "max"))), tail)


def inv_theta_inf(A_hat, R) -> float:
    """theta >= ||I - R A||_inf. Each entry delta_ij - sum_k R_ik A_kj is
    enclosed: the sum's ends are canonical BA64 sums of up/down products,
    then one directed subtraction."""
    n = len(A_hat)
    theta = 0.0
    for i in range(n):
        mags = []
        for j in range(n):
            d = 1.0 if i == j else 0.0
            s_hi = sum_up([mul_up(R[i][k], A_hat[k][j]) for k in range(n)])
            s_lo = sum_down([mul_down(R[i][k], A_hat[k][j]) for k in range(n)])
            lo, hi = sub_down(d, s_hi), sub_up(d, s_lo)
            mags.append(max(abs(lo), abs(hi)))
        theta = max(theta, sum_up(mags))
    return theta


def inv_norm_bound_certified_inf(A_hat, R) -> float:
    """||A^-1||_inf <= ||R||_inf / (1 - theta), theta >= ||I - R A||_inf."""
    den = sub_down(1.0, inv_theta_inf(A_hat, R))
    if not den > 0:
        raise Inapplicable("||I - RA|| >= 1: certification failed")
    return div_up(mat_inf_up(R), den)


def solve_forward_bound_inf(inv_norm_up: float, r_norm_up: float, eps_A: float, eps_b: float, x_hat) -> float:
    """Theorem 6.1, infinity norm:
    (||A^-1|| / (1 - ||A^-1|| eps_A)) ((||r|| + eps_b) + eps_A ||x||)."""
    t = mul_up(inv_norm_up, eps_A)
    den = sub_down(1.0, t)
    if not den > 0:
        raise Inapplicable("||A^-1|| eps_A >= 1: theorem inapplicable")
    k = div_up(inv_norm_up, den)
    s = add_up(add_up(r_norm_up, eps_b), mul_up(eps_A, norm_up(x_hat, "max")))
    return mul_up(k, s)


def backward_error_inf(A_hat, b_hat, x_hat, r_norm_up: float) -> float:
    """Theorem 6.2 (Rigal-Gaches), normwise, infinity norm; upper bound:
    ||r|| / (||A|| ||x|| + ||b||) with the denominator a BA64 lower bound."""
    den = add_down(mul_down(mat_inf_down(A_hat), norm_down(x_hat, "max")), norm_down(b_hat, "max"))
    return div_up(r_norm_up, den)


# --- Section 8: selection and evidence ---------------------------------------------


def prob_charge(delta: float, scope: str, n_granules: int) -> float:
    """R-SELECT: a candidate's delta after conversion to the requirement's
    form, scope joint over the requirement's |G| granules: delta itself for
    scope joint, C7b's |G| delta for scope each (the stated per-granule delta
    is not the delta_B the bound would carry in Definition 8.5)."""
    if scope == "joint":
        return delta
    if scope == "each":
        return c7b(delta, n_granules)
    raise ValueError(scope)


def attempt_charge(delta_bound: float, per_use: Sequence[float] = ()) -> float:
    """R-SELECT: what one launched attempt is charged, at launch. delta_bound:
    its bound's delta after conversion to the requirement's form (prob_charge;
    0 for a deterministic bound with eff certified). per_use: the per-use
    defect allowance m_L of each use the attempt involves, in launch order
    (the lineage that computes its bound first, then each check run on its
    candidate). Canonical sum: (delta_bound + m_1) + m_2 + ..."""
    return sum_up([delta_bound, *per_use])


def select_delta(deltas_launched: Sequence[float], committed_deterministic: bool = False, *,
                 committed_eff: str | None = None, committed_charge: float = 0.0) -> float:
    """R-SELECT: the committed result's delta'.

    deltas_launched: the charge of every attempt launched up to the commit, in
    launch order (attempt_charge), whatever happened to it: returned,
    crashed, timed out, cancelled or discarded. Attempts launched together are
    numbered in an order fixed before the run. delta' is their canonical sum.

    committed_deterministic: the committed bound holds for every outcome.
    Then delta' = 0, but only if (a) its effective derivation is certified,
    or it is the only attempt launched (a measured or modelled deterministic
    bound is a statistical statement that selection among several attempts
    voids: charge an evidenced exceedance delta for it instead, as a
    probabilistic attempt), and (b) its own charge is 0 (no per-use defect
    allowance on a lineage it rests on). With a nonzero own charge it is not
    exempt, and delta' is the sum."""
    if committed_deterministic:
        if committed_eff != "certified" and len(deltas_launched) > 1:
            raise Inapplicable("R-SELECT item 4: under selection only a deterministic bound with eff certified "
                               "is exempt; charge a measured or modelled one its evidenced exceedance delta")
        if committed_charge == 0.0:
            return 0.0
    return sum_up(list(deltas_launched))


def reliability_evidence(delta_acc: float, delta_fault: float, rho: float, *, delta_defect: float) -> bool:
    """Definition 8.5, third bullet: (delta' + delta_fault) + delta_defect <= down(1 - rho).

    The left side is an upper bound evaluated left to right; the right side is
    down(1 - rho) = nextDown(RN(1 - rho)), one ULP below RN(1 - rho) even when
    1 - rho is exact (Rule 7.1). delta_defect has no default (D-formal-31):
    pass delta_defect_total(...). This checks only the reliability bullet;
    commit_evidence checks all three."""
    return satisfies_le(add_up(add_up(delta_acc, delta_fault), delta_defect), sub_down(1.0, rho))


DEFECT_FORMS = ("design", "per-use")


def delta_defect_total(allowances: Mapping[str, tuple[float, str, str]]) -> float:
    """Definition 8.5: delta_defect, the defect allowances charged once.

    allowances maps every eligible lineage (each lineage whose bound or
    verdict the committed bound may rest on, transitively through provenance)
    to (allowance, justification, form). form "design": one pre-run event,
    charged here once. form "per-use": a bound per use, charged by R-SELECT
    inside each attempt's charge at every use (attempt_charge), so it adds 0
    here. Every allowance needs a documented justification and a form
    (D-formal-31; eca.spec.adaptive Rule A-9): there is no default, and 0
    needs cited evidence like any other value. The sum is canonical, over
    lineages in increasing bytewise order of their names."""
    if not allowances:
        raise Inapplicable("no lineage named: delta_defect has no default (D-formal-31)")
    for lineage, entry in allowances.items():
        if len(entry) != 3:
            raise Inapplicable(f"delta_defect of lineage {lineage!r} must name its form: design or per-use")
        d, justification, form = entry
        if not justification:
            raise Inapplicable(f"delta_defect of lineage {lineage!r} has no documented justification (D-formal-31)")
        if form not in DEFECT_FORMS:
            raise Inapplicable(f"delta_defect of lineage {lineage!r}: unknown form {form!r}")
        if not d >= 0:
            raise Inapplicable(f"delta_defect of lineage {lineage!r} is not a probability")
    names = sorted(allowances, key=lambda k: k.encode("utf-8"))
    return sum_up([allowances[k][0] for k in names if allowances[k][2] == "design"])


def defect_lineages(provenance: Mapping[str, tuple[str, Sequence[str]]], value: str) -> set[str]:
    """Definition 8.5: the lineages whose design a committed bound rests on,
    transitively through provenance. provenance maps a value id to (the
    lineage that computed its bound, the ids of the inputs whose bounds that
    computation used). A bound a verifier re-established a posteriori is
    entered with the verifier's lineage and only the inputs its bound uses
    (none for exact inputs; A and b for Theorem 6.1), which is how
    verification resets the chain (section 6.7). The caller adds every check
    lineage the procedure may consult (the eligible set)."""
    out: set[str] = set()
    stack, seen = [value], set()
    while stack:
        v = stack.pop()
        if v in seen:
            continue
        seen.add(v)
        lineage, inputs = provenance[v]
        out.add(lineage)
        stack.extend(inputs)
    return out


def commit_evidence(states: Sequence[str], eps_implied: Sequence[float], eps_required: Sequence[float],
                    delta_sel: float, delta_fault: float, rho: float, *, delta_defect: float) -> bool:
    """Definition 8.5, all three bullets: the committed value is complete
    (every element present with data), the bound B implies the requirement's
    magnitudes granule by granule (eps_implied: B converted by section 5 to
    the requirement's form), and the reliability bullet holds."""
    if any(s != PRESENT for s in states):
        return False
    if len(eps_implied) != len(eps_required) or not all(satisfies_le(e, r) for e, r in zip(eps_implied, eps_required)):
        return False
    return reliability_evidence(delta_sel, delta_fault, rho, delta_defect=delta_defect)


@dataclass(frozen=True)
class Waiver:
    """A named owner decision that accepts a stated residual risk (D-formal-31)."""

    decision: str
    residual: float


def requirement_outcome(delta_sel: float, delta_fault: float, delta_defect: float, rho: float,
                        waiver: Waiver | None = None, *, states: Sequence[str]) -> str:
    """Rule 8.7 (D-formal-31): REQUIREMENT_MET only on evidence (Definition 8.5).
    A named waiver that accepts at least the shortfall gives WAIVED, never
    REQUIREMENT_MET. Otherwise UNMET. eca.req draft.2 is to implement the
    outcomes. states: the committed value's element states. A value with an
    element that is not present with data fails Acc for certain (Definition
    8.1), so it is UNMET, and no waiver applies: a waiver accepts a risk, not
    a known failure. (The accuracy bullet is the caller's: commit_evidence.)"""
    if any(s != PRESENT for s in states):
        return "UNMET"
    if reliability_evidence(delta_sel, delta_fault, rho, delta_defect=delta_defect):
        return "REQUIREMENT_MET"
    if waiver is not None and waiver.decision:
        shortfall = sub_up(add_up(add_up(delta_sel, delta_fault), delta_defect), sub_down(1.0, rho))
        if satisfies_le(shortfall, waiver.residual):
            return "WAIVED"
    return "UNMET"


DERIVATIONS = ("claimed", "modelled", "measured", "certified")


def derivation_min(*ds: str | None) -> str:
    """Rule 4.1: the minimum rank; None entries (no cap) are ignored."""
    return min((d for d in ds if d is not None), key=DERIVATIONS.index)


def derivation_max(*ds: str) -> str:
    return max(ds, key=DERIVATIONS.index)


# --- Definition 4.3: effective derivation (RC-10) ----------------------------------


@dataclass(frozen=True)
class Attestation:
    """A verifier's verdict on one bound of one value.

    lineage: the verifier's implementation.lineage (eca.verifier section 3).
    derivation: the check's derivation as the verifier's descriptor declares
    it (eca.verifier checks[].derivation), not as the attestation asserts.
    tag: the integrity tag of the value it attests (eca.xf).
    authenticated: signed or MACed by the verifier, or received from it on an
    authenticated channel (D-formal-33). An unkeyed digest authenticates nothing.
    independent_against: the fault classes for which a derivation, with
    evidence, found the verifier independent of the producer (D-ref-impl-01).
    The default is empty: not independent. A lineage label alone gives nothing.
    verdict: "pass" (the bound is established), "fail" (not established,
    which includes "could not tell": the bound reads as unknown, the data
    stay usable) or "refuted" (the data are shown wrong: the elements become
    invalid; a verdict eca.verifier draft.1 does not have yet).
    evidence_cap: the cap of the check's own evidence, eca.engine Rule 5.1
    applied to the verifier's check (eca.verifier VI-O3 is open). The default
    is claimed: a verifier's self-declared derivation counts for nothing
    until its evidence is named."""

    lineage: str
    verdict: str
    derivation: str
    tag: str
    authenticated: bool
    self_check: bool = False
    independent_against: frozenset = frozenset()
    evidence_cap: str = "claimed"


VERDICTS = ("pass", "fail", "refuted")


def attestation_valid(a: Attestation, producer_lineage: str, value_tag: str, fault_model: Collection[str]) -> bool:
    """Definition 4.3, items 1-3: independent of the producer against every
    fault class of the fault model the requester or governance sets (a
    different lineage and no self-check are necessary, not sufficient;
    D-ref-impl-01), authenticated, and bound to the value's integrity tag.
    Without a fault model no attestation is valid: there is nothing to derive
    independence against."""
    if not fault_model:
        return False
    return (a.lineage != producer_lineage and not a.self_check
            and set(fault_model) <= a.independent_against
            and a.authenticated and a.tag == value_tag)


def effective_derivation(stated: str, cap: str, producer_lineage: str, value_tag: str,
                         attestations: Sequence[Attestation] = (), registered: bool = True,
                         fault_model: Collection[str] = (), provenance_caps: Sequence[str] = ()) -> str | None:
    """Definition 4.3: eff(B) = max(min(B.derivation, cap, c_1, ..., c_j), d_1, ..., d_k).

    cap: eca.engine Rule 5.1's cap(family, provenance) for the producer's
    error model for this operation, or "claimed" when the producer has no
    descriptor or no error model for it. registered=False: the operation has
    no registered composition rule (an x-<vendor>. operation), so the cap is
    claimed. provenance_caps c_i: every other cap checkable from the value's
    provenance, such as Rule 3.1's (seeded_derivation) and Rule 4.1's.
    d_i: for each valid passing attestation, the derivation the verifier's
    descriptor declares, capped by the check's evidence (evidence_cap).
    Without a fault model no attestation is valid, and eff is the base.
    Returns None when a valid attestation does not pass: the bound is then
    read as unknown (attested_state says whether the data are also invalid)."""
    base = derivation_min(stated, cap if registered else "claimed", *provenance_caps)
    valid = [a for a in attestations if attestation_valid(a, producer_lineage, value_tag, fault_model)]
    if any(a.verdict not in VERDICTS for a in valid):
        raise ValueError("unknown verdict")
    if any(a.verdict != "pass" for a in valid):
        return None
    return derivation_max(base, *[derivation_min(a.derivation, a.evidence_cap) for a in valid])


def attested_state(producer_lineage: str, value_tag: str, attestations: Sequence[Attestation],
                   fault_model: Collection[str]) -> str:
    """Definition 3.2 and Rule 3.4: a valid attestation whose verdict is
    "refuted" (the data are shown wrong) makes the attested elements invalid.
    "fail" (the bound is not established) leaves them present, with the bound
    read as unknown (effective_derivation returns None)."""
    valid = [a for a in attestations if attestation_valid(a, producer_lineage, value_tag, fault_model)]
    return INVALID if any(a.verdict == "refuted" for a in valid) else PRESENT


# --- Section 1: Rule 1.4 (a producer duty), located values (RC-5, RC-21) -------------


def read_nonfinite(kind: str, val: Sequence[float], granules: Sequence[Sequence[int]],
                   eps: Sequence[float] | None) -> tuple[str, list[float] | None]:
    """Rule 1.4. A producer MUST give a granule with a NaN or an infinity the
    magnitude +inf, and MUST NOT state exact on a value with one. A consumer
    that sees a violation reads the granule as +inf, or exact as unknown."""
    bad = [any(not math.isfinite(val[i]) for i in g) for g in granules]
    if kind == "exact":
        return ("unknown", None) if any(bad) else ("exact", None)
    out = list(eps)
    for k, b in enumerate(bad):
        if b:
            out[k] = INF
    return kind, out


PRESENT = "present"         # data carried; the value's bound applies
WITHHELD = "withheld"       # present at its producer, bound unknown, data not carried (trit5c 243)
ABSENT = "absent"           # not produced or fetched yet (trit5c 245)
INVALID = "invalid"         # produced and known bad: MUST NOT be consumed (trit5c 244)
EPOCH_EVENT = "epoch-event"  # trit5c 246: an event on a calibration epoch, not a slot state (D-formal-32)
SLOT_STATES = (PRESENT, WITHHELD, ABSENT, INVALID)


@dataclass(frozen=True)
class Locator:
    """Definition 1.5: a located value names its holder (an engine and a
    handle it defines, or a fabric object, slab and offset), its
    representation, and the content digest of its data."""

    holder: str
    handle: str
    representation: str
    digest: str


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_located(loc: Locator, fetch: Callable[[str, str], bytes | None],
                 digest_fn: Callable[[bytes], str] = _sha256) -> tuple[str, bytes | None]:
    """Definition 1.5: a readout is the value only if its content digest
    matches. Not read (holder unreachable): absent. Digest differs: invalid.
    The digest algorithm is the exchange format's; sha256 is an example."""
    data = fetch(loc.holder, loc.handle)
    if data is None:
        return ABSENT, None
    if digest_fn(data) != loc.digest:
        return INVALID, None
    return PRESENT, data


# --- Section 3: value states, absorption, trit5c control codes (RC-4) --------------


def strict_state(states: Sequence[str]) -> str:
    """Rule 3.3: the state of an output element of a strict operation, from
    the states of the input elements it depends on: invalid, else absent,
    else withheld, else present."""
    s = set(states)
    if s - set(SLOT_STATES):
        raise ValueError(f"unknown slot state in {sorted(s)}")
    for st in (INVALID, ABSENT, WITHHELD):
        if st in s:
            return st
    return PRESENT


RESTRICTABLE = ("exact", "abs", "abs.interval", "prob.abs", "unknown")
# Statements over the distribution of the value as produced, not pathwise:
RESTRICTABLE_FIXED_PRESENCE = ("dist.moments", "dist.tv")


def restrict_bound(kind: str, presence_depends_on_outcome: bool = True) -> str:
    """Rule 3.4: when some elements of a granule stop being present, its bound
    carries over to the rest for the pathwise kinds (norms only shrink under
    restriction). rel and prob.rel go through C5a on the original granule
    first, as for C4a. dist.moments and dist.tv describe the value as
    produced, over all outcomes: they carry over only if which elements stay
    present does not depend on the outcome (presence_depends_on_outcome=False).
    Otherwise convert dist.moments with C9a or C9b on the original granule
    first (a prob.abs bound, which is pathwise)."""
    if kind in RESTRICTABLE_FIXED_PRESENCE and not presence_depends_on_outcome:
        return kind
    if kind not in RESTRICTABLE:
        raise Inapplicable(f"{kind}: convert first (C5a for rel, C9a or C9b for dist.moments)")
    return kind


def states_elementwise(*inputs: Sequence[str]) -> list[str]:
    """add, multiply, convert: output element i depends on element i of each input."""
    return [strict_state(col) for col in zip(*inputs)]


def states_matvec(A_states: Sequence[Sequence[str]], x_states: Sequence[str]) -> list[str]:
    """y = A x: y_i depends on row i of A and on every element of x."""
    xs = strict_state(list(x_states))
    return [strict_state(list(row) + [xs]) for row in A_states]


def states_matmul(A_states: Sequence[Sequence[str]], B_states: Sequence[Sequence[str]]) -> list[list[str]]:
    """C = A B: C_ij depends on row i of A and column j of B."""
    cols = list(zip(*B_states))
    return [[strict_state(list(row) + list(col)) for col in cols] for row in A_states]


def states_all(*inputs: Sequence[str]) -> str:
    """A solve, or an operation with no registered rule: every output
    element depends on every input element."""
    return strict_state([s for inp in inputs for s in inp])


def state_choose(cond: str, a: str, b: str, take_a: bool) -> str:
    """Non-strict choose y = c ? a : b. The condition is strict; only the
    operand used counts (take_a is the condition's value when present)."""
    if cond != PRESENT:
        return cond
    return a if take_a else b


TRIT5C_STATES = {243: WITHHELD, 244: INVALID, 245: ABSENT, 246: ABSENT}


def trit5c_slot_state(byte: int, declares_control_codes: bool) -> str:
    """Section 3, trit5c: the state of a slot from its byte. Bytes 243-246
    mean something only on a stream that declares compatible control-code
    semantics (D-formal-32 item 1 for 243; this specification's choice for
    244-246); the wire form is the exchange format's. A slot that carries 246
    holds no data, so its five elements are absent; the byte is also an event
    on a calibration epoch (trit5c_event)."""
    if not 0 <= byte <= 255:
        raise ValueError(byte)
    if byte <= 242:
        return PRESENT
    if not declares_control_codes:
        raise Inapplicable(f"byte {byte} on a stream without declared control-code semantics")
    if byte in TRIT5C_STATES:
        return TRIT5C_STATES[byte]
    raise Inapplicable(f"byte {byte}: not defined by this specification")


def trit5c_event(byte: int, declares_control_codes: bool) -> str | None:
    """246 (BIAS_DRIFT) is an event on a calibration epoch (D-formal-32 item 2):
    it suspends or invalidates the epoch until it is revalidated. Other bytes
    carry no event."""
    if byte == 246 and declares_control_codes:
        return EPOCH_EVENT
    return None


def bound_meets(bound: Mapping, declared: Mapping) -> bool:
    """Section 5 implication for the trit5c sender rule (wp1's "meets P"): does
    the slot's bound imply the bound the stream declares for data slots, with
    effective derivation at least the declared one? Both at element
    granularity, norm max. A bound is a mapping with kind ("exact", "abs",
    "prob.abs", "unknown"), eps (one per element), delta and scope (prob.abs),
    and derivation (for the slot's bound, its eff(B); for the declared one,
    the minimum). Rows used: C1, C2, C6, C7a, C7b, C8, C10. Anything else is
    not shown to imply, so the slot is sent as 243."""
    if DERIVATIONS.index(bound.get("derivation") or "claimed") < DERIVATIONS.index(declared["derivation"]):
        return False
    dk, bk = declared["kind"], bound["kind"]
    if dk == "unknown" or bk == "exact":
        return True  # C10, C1
    if bk == "unknown":
        return False
    eps_ok = len(bound["eps"]) == len(declared["eps"]) and all(
        satisfies_le(e, d) for e, d in zip(bound["eps"], declared["eps"]))
    if bk == "abs":
        return eps_ok and dk in ("abs", "prob.abs")  # C2; C6 then C8
    if bk == "prob.abs" and dk == "prob.abs":
        delta = bound["delta"]
        if bound["scope"] == "each" and declared["scope"] == "joint":
            delta = c7b(delta, len(bound["eps"]))  # C7b
        return eps_ok and satisfies_le(delta, declared["delta"])  # C7a, C8
    return False


def trit5c_send(state: str, bound: Mapping | None = None, declared: Mapping | None = None):
    """The sender rule: a present slot is sent as data only if its bound
    implies the bound the stream declares for data slots (bound_meets);
    otherwise 243. Returns "data" or a byte."""
    if state == PRESENT:
        return "data" if bound_meets(bound, declared) else 243
    return {WITHHELD: 243, INVALID: 244, ABSENT: 245}[state]


def read_bound_kind(kind: str, understood: Sequence[str]) -> str:
    """Rule 3.5 (wp1 U-1): a bound the reader does not understand reads as
    unknown, never as exact or any other claim."""
    return kind if kind in understood else "unknown"


def read_value_state(representation_understood: bool) -> str:
    """Rule 3.5: data the reader cannot read is invalid for that reader, so
    nothing that depends on it can be computed or committed (D-formal-28 item 2)."""
    return PRESENT if representation_understood else INVALID


# --- Rule 3.1: seeded randomness (RC-7(a)) -------------------------------------------


def seed_commitment(seed: bytes) -> str:
    """The commitment recorded in provenance before the run (sha256 here as an
    example; the exchange format names the algorithm)."""
    return _sha256(seed)


def prf_seed(nonce: bytes, request_id: bytes, k: int) -> bytes:
    """seed_k = PRF(N, request id, k), eca.spec.adaptive Definition 1.5 item 3.
    HMAC-SHA256 keyed with the nonce is an example; the exchange format and
    the seed service name the PRF."""
    return hmac.new(nonce, request_id + b"\x00" + k.to_bytes(8, "big"), hashlib.sha256).digest()


def seeded_derivation(derivation: str, seed: bytes, commitment: str | None, committed_before_run: bool,
                      *, nonce: bytes | None = None, request_id: bytes | None = None,
                      seed_index: int | None = None) -> str:
    """Rule 3.1: a bound over a seed's distribution keeps its derivation only
    if a matching commitment was recorded before the run. Otherwise the seed
    could have been chosen after seeing results, and the bound is claimed.

    Two forms of commitment meet item 2: a commitment to the seed itself, or
    (eca.spec.adaptive Definition 1.5) a commitment to a nonce N, with the
    seed derived as prf_seed(N, request id, k) and its index k >= 1 recorded.
    R-SELECT must then charge attempts 1..k, which the index shows were
    launched (the coordinator's duty, not checked here).

    committed_before_run: the accounting party has evidence that the
    commitment existed before any result did: the seed came from the seed
    service's authenticated log (D-formal-38), or the commitment was received
    signed or on an authenticated channel before the result. An unkeyed hash
    the producer wrote into the value's own provenance is not such evidence
    against a producer that is not trusted.

    Even then a seeded bound is never certified: its delta treats the
    generator's output as truly random, which no run-time check shows (as
    for stochastic rounding, section 6.5). certified becomes modelled."""
    if commitment is None or not committed_before_run:
        return "claimed"
    if nonce is not None:
        if (seed_commitment(nonce) != commitment or request_id is None or seed_index is None
                or seed_index < 1 or prf_seed(nonce, request_id, seed_index) != seed):
            return "claimed"
    elif seed_commitment(seed) != commitment:
        return "claimed"
    if derivation == "certified":
        return "modelled"
    return derivation


# --- abs.interval: signed offsets lo <= v* - v <= hi (sections 3, 5, 6.2; RC-11) ----


def down_end(x: float) -> float:
    """nextDown(x) for the lower end of an interval. A NaN lower end reads as
    -inf: an infinite end makes no statement on its side (Rule 7.1 item 6)."""
    if x != x or x == -INF:
        return -INF
    return math.nextafter(x, -INF)


def _rn_mul_signed(a: float, b: float) -> float:
    """RN(a*b) for signed exact numbers: an exact zero factor (a value, a
    constant or an interval end equal to 0) gives 0 (Rule 7.1 item 6)."""
    if a == 0.0 or b == 0.0:
        return 0.0
    return a * b


def iv_add(l_lo: float, l_hi: float, a_lo: float, a_hi: float, b_lo: float, b_hi: float) -> tuple[float, float]:
    """R-ADD.I: y = a + b. Offsets [(l_lo + a_lo) + b_lo, (l_hi + a_hi) + b_hi],
    the lower end rounded down and the upper end up. [l_lo, l_hi] encloses the
    local offset (a + b) - y; from a symmetric lambda it is [-lambda, lambda]."""
    lo = down_end(down_end(l_lo + a_lo) + b_lo)
    hi = up(up(l_hi + a_hi) + b_hi)
    return lo, hi


def iv_neg(lo: float, hi: float) -> tuple[float, float]:
    """Offsets of -a: [-hi, -lo] (exact). Subtraction is R-ADD.I with -b."""
    return -hi, -lo


def _iv_corners(a_hat: float, b_hat: float, p_lo: float, p_hi: float, q_lo: float, q_hi: float) -> tuple[float, float]:
    """Enclosure of a q + b p + p q over the box [p_lo, p_hi] x [q_lo, q_hi].
    The function is bilinear, so its extremes are at the four corners; each
    corner is ((a q) + (b p)) + (p q), rounded down for the lower end and up
    for the upper end."""
    los, his = [], []
    for p, q in ((p_lo, q_lo), (p_lo, q_hi), (p_hi, q_lo), (p_hi, q_hi)):
        los.append(down_end(down_end(down_end(_rn_mul_signed(a_hat, q)) + down_end(_rn_mul_signed(b_hat, p)))
                            + down_end(_rn_mul_signed(p, q))))
        his.append(up(up(up(_rn_mul_signed(a_hat, q)) + up(_rn_mul_signed(b_hat, p))) + up(_rn_mul_signed(p, q))))
    return min(los), max(his)


def iv_mul(l_lo: float, l_hi: float, a_hat: float, b_hat: float,
           a_lo: float, a_hi: float, b_lo: float, b_hi: float) -> tuple[float, float]:
    """R-MUL.I: y = a b. With a* = a + p, b* = b + q:
    a*b* - y = (a b - y) + a q + b p + p q. Offsets [l_lo + min, l_hi + max]."""
    rlo, rhi = _iv_corners(a_hat, b_hat, a_lo, a_hi, b_lo, b_hi)
    return down_end(l_lo + rlo), up(l_hi + rhi)


def sum_down_end(xs: Sequence[float]) -> float:
    """Canonical sum of lower ends (first term unchanged), NaN read as -inf."""
    s = None
    for x in xs:
        s = x if s is None else down_end(s + x)
    return 0.0 if s is None else s


def iv_matvec(L_lo: Sequence[float], L_hi: Sequence[float], A_hat, x_hat,
              P_lo, P_hi, q_lo: Sequence[float], q_hi: Sequence[float]) -> tuple[list[float], list[float]]:
    """R-MATVEC.I: y = A x, A* = A + P, x* = x + q. Row i:
    [L_lo_i + sum_j lo_ij, L_hi_i + sum_j hi_ij], (lo_ij, hi_ij) enclosing
    A_ij q_j + x_j P_ij + P_ij q_j. Within a row each P_ij and q_j occurs in
    one term only, so the row's range is the sum of the terms' ranges."""
    out_lo, out_hi = [], []
    for i, row in enumerate(A_hat):
        rl, rh = [L_lo[i]], [L_hi[i]]
        for j, a in enumerate(row):
            lo, hi = _iv_corners(a, x_hat[j], P_lo[i][j], P_hi[i][j], q_lo[j], q_hi[j])
            rl.append(lo)
            rh.append(hi)
        out_lo.append(sum_down_end(rl))
        out_hi.append(sum_up(rh))
    return out_lo, out_hi


def iv_convert(x_hat: float, y_hat: float, a_lo: float, a_hi: float) -> tuple[float, float]:
    """R-CONVERT.I when the converter holds both x and y: the local offset
    x - y is computed from the two values, so no overflow or saturation
    hypothesis is needed. [a_lo + down(x - y), a_hi + up(x - y)]."""
    return down_end(a_lo + down_end(x_hat - y_hat)), up(a_hi + up(x_hat - y_hat))


def abs_to_interval(eps: float) -> tuple[float, float]:
    """C11a: abs (any norm, any granularity) => abs.interval(-eps, eps) at the same G."""
    return -eps, eps


def interval_to_abs(lo: float, hi: float) -> float:
    """C11b: abs.interval(lo, hi) => abs_max(max(|lo|, |hi|)) at the same G. Exact."""
    return max(abs(lo), abs(hi))


def interval_coarsen(los: Sequence[float], his: Sequence[float]) -> tuple[float, float]:
    """C11c, element -> granule: (min lo, max hi). Exact."""
    return min(los), max(his)


def interval_to_moments(lo: float, hi: float) -> tuple[float, float]:
    """C11d: abs.interval(lo, hi) => dist.moments with mu = max(|lo|, |hi|)
    and sigma = (hi - lo)/2 (a variable in [m, M] has variance at most
    ((M - m)/2)^2). family any, corr any. Returns (mu, sigma)."""
    return interval_to_abs(lo, hi), mul_up(0.5, sub_up(hi, lo))


def interval_conjunction(lo1: float, hi1: float, lo2: float, hi2: float) -> tuple[float, float]:
    """Rule 6.3 for abs.interval: the intersection. Empty: Inconsistent."""
    lo, hi = max(lo1, lo2), min(hi1, hi2)
    if lo > hi:
        raise Inconsistent("the two intervals do not meet: at least one bound is false")
    return lo, hi


# --- Section 6.8: categorical values, decisions, samplers (RC-6) ---------------------


def categorical_error(val: Sequence, ref: Sequence) -> list[int]:
    """Definition 1.6: the discrete metric, e_i = 0 if val_i = ref_i, else 1."""
    return [0 if a == b else 1 for a, b in zip(val, ref)]


def r_cat(delta_inputs: Sequence[float], delta_local: float) -> float:
    """R-CAT: P[y != y*] <= sum of the inputs' delta + the local delta, where
    the local delta bounds P[y != Ref(x received)] (union bound)."""
    return sum_up([*delta_inputs, delta_local])


def r_threshold(x_hat: float, t: float, alpha: float) -> tuple[int, float]:
    """R-THRESHOLD: y = [x >= t] with |x - x*| <= alpha. The decision equals
    the reference decision [x* >= t] if x - alpha >= t or x + alpha < t
    (computed as down and up): eps 0. Otherwise no statement: eps +inf."""
    if not alpha >= 0:
        raise Inapplicable("alpha must be a non-negative bound")
    y = 1 if x_hat >= t else 0
    if down(x_hat - alpha) >= t or up(x_hat + alpha) < t:
        return y, 0.0
    return y, INF


def r_choose(take_a: bool, eps_a: float, eps_b: float, delta_c: float = 0.0,
             delta_a: float = 0.0, delta_b: float = 0.0) -> tuple[float, float]:
    """R-CHOOSE, y = c ? a : b (non-strict). eps: the operand used.
    delta = (delta_c + delta_a) + delta_b: the condition's own delta counts."""
    eps = eps_a if take_a else eps_b
    return eps, add_up(add_up(delta_c, delta_a), delta_b)


def tv_distance(P: Mapping, Q: Mapping) -> Fraction:
    """Total variation distance of two finite distributions (exact)."""
    keys = set(P) | set(Q)
    return sum((abs(Fraction(P.get(k, 0)) - Fraction(Q.get(k, 0))) for k in keys), Fraction(0)) / 2


def pushforward(P: Mapping, f: Callable) -> dict:
    """The distribution of f(Y) for Y ~ P (exact)."""
    out: dict = {}
    for k, p in P.items():
        out[f(k)] = out.get(f(k), Fraction(0)) + Fraction(p)
    return out


def from_stddev(value: float, n: int, procedure: Mapping | None = None) -> dict:
    """Section 10 (wp1 stddev, D-formal-29): a sample standard deviation is a
    statistical summary, not a bound. Only a named procedure converts it
    (it must supply a sigma factor and a bias bound with evidence); the
    result is dist.moments capped at modelled."""
    if not procedure or not procedure.get("name") or "sigma_factor" not in procedure or "bias_bound" not in procedure:
        raise Inapplicable("stddev satisfies no accuracy requirement until a named procedure converts it")
    return {"mu": procedure["bias_bound"], "sigma": mul_up(procedure["sigma_factor"], value),
            "derivation_cap": "modelled", "procedure": procedure["name"], "n": n}


# --- Exact helpers for tests ---------------------------------------------------------


def rn_format(z, fmt: BinaryFormat = BINARY64, subnormals: str = "gradual", tininess: str = "after",
              rounding: str = "nearest"):
    """Exact rounding of the rational z into fmt (an engine simulator).

    rounding: "nearest" (ties to even; the engine model of section 6.2), or
    "up", "down", "zero" (used only to test the start-up probes). Overflow
    gives +-inf, or saturates to +-max_finite in a format with no infinity.
    subnormals "ftz" or "ftz+daz" flushes a tiny result to 0: after rounding
    (tininess="after") or when the exact result is below 2^emin
    (tininess="before"). Returns a Fraction, or a float infinity."""
    z = Fraction(z)
    if z == 0:
        return Fraction(0)
    flush = subnormals in ("ftz", "ftz+daz")
    sign = 1 if z > 0 else -1
    a = abs(z)
    if flush and tininess == "before" and a < fmt.tiny:
        return Fraction(0)
    e = a.numerator.bit_length() - a.denominator.bit_length()
    if Fraction(2) ** e > a:
        e -= 1
    if Fraction(2) ** (e + 1) <= a:
        e += 1
    q = Fraction(2) ** (max(e, fmt.emin) - fmt.p + 1)
    m = a / q
    n = m.numerator // m.denominator
    rem = m - n
    if rounding == "nearest":
        bump = rem > Fraction(1, 2) or (rem == Fraction(1, 2) and n % 2 == 1)
    elif rounding in ("up", "down", "zero"):
        bump = rem > 0 and ((rounding == "up" and sign > 0) or (rounding == "down" and sign < 0))
    else:
        raise ValueError(rounding)
    r = (n + bump) * q
    if r > fmt.max_finite:
        return sign * INF if fmt.has_inf else sign * fmt.max_finite
    if flush and r < fmt.tiny:
        return Fraction(0)
    return sign * r


def engine_op(op: str, a, b, fmt: BinaryFormat = BINARY64, subnormals: str = "gradual",
              tininess: str = "after", rounding: str = "nearest"):
    """One engine operation on format values a, b, simulated exactly.
    "ftz+daz" (and "daz", inputs only, for testing the probes) first reads
    subnormal inputs as 0."""
    a, b = Fraction(a), Fraction(b)
    if subnormals in ("ftz+daz", "daz"):
        a = Fraction(0) if 0 < abs(a) < fmt.tiny else a
        b = Fraction(0) if 0 < abs(b) < fmt.tiny else b
    z = {"+": a + b, "-": a - b, "*": a * b}[op]
    return rn_format(z, fmt, subnormals, tininess, rounding)


def engine_dot(row, x, fmt: BinaryFormat = BINARY64, subnormals: str = "gradual",
               tininess: str = "after", order: str = "seq"):
    """Engine dot product, simulated exactly: "seq" (left to right) or
    "pairwise" (recursive halving)."""
    prods = [engine_op("*", a, b, fmt, subnormals, tininess) for a, b in zip(row, x)]

    def pw(ps):
        if len(ps) == 1:
            return ps[0]
        h = len(ps) // 2
        return engine_op("+", pw(ps[:h]), pw(ps[h:]), fmt, subnormals, tininess)

    if order == "pairwise":
        return pw(prods)
    s = prods[0]
    for p in prods[1:]:
        s = engine_op("+", s, p, fmt, subnormals, tininess)
    return s


def frac_solve(A: Sequence[Sequence[Fraction]], b: Sequence[Fraction]) -> list[Fraction]:
    """Exact Gaussian elimination with partial pivoting on Fractions."""
    n = len(b)
    M = [list(A[i]) + [b[i]] for i in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        if M[p][c] == 0:
            raise ZeroDivisionError("singular")
        M[c], M[p] = M[p], M[c]
        for r in range(c + 1, n):
            f = M[r][c] / M[c][c]
            if f:
                for k in range(c, n + 1):
                    M[r][k] -= f * M[c][k]
    x = [Fraction(0)] * n
    for i in reversed(range(n)):
        s = M[i][n] - sum(M[i][k] * x[k] for k in range(i + 1, n))
        x[i] = s / M[i][i]
    return x


def frac_inv(A: Sequence[Sequence[Fraction]]) -> list[list[Fraction]]:
    """Exact inverse, column by column."""
    n = len(A)
    cols = [frac_solve(A, [Fraction(int(i == j)) for i in range(n)]) for j in range(n)]
    return [[cols[j][i] for j in range(n)] for i in range(n)]


check_fp_environment()
