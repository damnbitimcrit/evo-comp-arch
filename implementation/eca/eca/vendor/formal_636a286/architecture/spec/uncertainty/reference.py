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

Only the standard library is used.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Sequence

INF = math.inf
MAX64 = float.fromhex("0x1.fffffffffffffp+1023")

# --- Section 7: bound arithmetic, profile bound_arith = "ba64" ---------------

BOUND_ARITH = "ba64"
BOUND_ARITH_PROFILE = 1
SUBNORMAL_MODES = ("gradual", "ftz", "ftz+daz")


class Inapplicable(ValueError):
    """A rule's hypothesis failed, or a lower bound is NaN (Rule 7.1).

    The rule then says nothing. It is never silently wrong."""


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


def convert_local(x_hat: float, y_hat: float, fmt: BinaryFormat) -> float:
    """lambda for y = RN_t(x) into format t.

    u_t|y| + eta_t only without overflow or saturation, which the converter
    checks on the value it converts: |x| < max_t + ulp_t/2. A saturated or
    overflowed element gets +inf."""
    if not math.isfinite(y_hat) or not abs(x_hat) < const_down(fmt.overflow_threshold):
        return INF
    return add_up(mul_up(const_up(fmt.u), abs(y_hat)), const_up(fmt.eta))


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
    """R-PROB-IND: 1 - prod(1 - delta_k). Derivation at most modelled; only
    for inputs with pairwise disjoint noise-source sets."""
    p = None
    for d in deltas:
        f = sub_down(1.0, d)
        p = f if p is None else mul_down(p, f)
    return sub_up(1.0, 1.0 if p is None else p)


def r_moments(c: Sequence[float], mu: Sequence[float], sigma: Sequence[float],
              L: float = 0.0, uncorrelated: str | None = None,
              local_independent: bool = False) -> dict:
    """R-MOMENTS for y = sum_j c_j x_j, exact c_j.

    L: a deterministic bound on |lambda| valid for every outcome. It adds to
    both the mean bound and the sd bound (sd(lambda) <= sup|lambda|).
    uncorrelated: None (Minkowski, always valid), "within-value" (the x_j are
    elements of one value with corr = independent) or "disjoint-src"
    (different values with pairwise disjoint noise-source sets: modelled).
    local_independent: the local error is independent of the inherited error
    (root-sum-square; modelled). The output corr is always "any"."""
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
    cap = "modelled" if (uncorrelated == "disjoint-src" or local_independent) else None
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


def select_delta(deltas_examined: Sequence[float], committed_deterministic: bool = False) -> float:
    """R-SELECT: the committed result's delta'. For a probabilistic committed
    bound, the accumulated delta over every candidate examined up to the
    commit (committed or not; 0 for a deterministic candidate). For a
    deterministic committed bound, 0: selection cannot make it fail."""
    if committed_deterministic:
        return 0.0
    return sum_up(list(deltas_examined))


def reliability_evidence(delta_acc: float, delta_fault: float, rho: float) -> bool:
    """Definition 8.5, second bullet: delta' + delta_fault <= 1 - rho."""
    return satisfies_le(add_up(delta_acc, delta_fault), sub_down(1.0, rho))


DERIVATIONS = ("claimed", "modelled", "measured", "certified")


def derivation_min(*ds: str | None) -> str:
    """Rule 4.1: the minimum rank; None entries (no cap) are ignored."""
    return min((d for d in ds if d is not None), key=DERIVATIONS.index)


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
