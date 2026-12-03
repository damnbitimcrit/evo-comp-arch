"""Probabilistic upper bound on ||A^-1||_inf from a few solves with random Cauchy vectors.

Statement established by `check` (method `x-sq0h.residual-cauchy-invnorm`):

    P_omega[ ||x_hat - x*||_inf <= eps ] >= 1 - delta,

sense `forward`, kind `prob.abs`, norm `max`, granularity `tensor` (one
granule, so scope `joint` and `each` coincide), derivation `modelled`. The
probability is over the verifier's own random bits omega only, for fixed
inputs (eca.spec.uncertainty section 3, "Probability space"); every bound is
conditional on correct execution of the verifier (faults and design defects
are accounted separately: delta_fault, delta_defect).

Why `modelled` and not `certified`. Every numerical step below is bounded
rigorously; one hypothesis is not checked and cannot be checked at run time:
(H-RAND) the random bits are uniform and independent of A. They come from the
OS CSPRNG (`os.urandom`) by default, so (H-RAND) is a computational assumption
about that generator. Under (H-RAND) the statement is a theorem.

The argument [reasoned; the parts marked are sourced or computed]:

1. 1-stability. If C_1..C_n are i.i.d. standard Cauchy and a is a fixed real
   vector, a^T C has the law of ||a||_1 C_0 with C_0 standard Cauchy. Proof:
   the characteristic function of C_0 is exp(-|s|), so that of a^T C is
   prod_j exp(-|a_j s|) = exp(-||a||_1 |s|). [reasoned; the characteristic
   function of the Cauchy law is recalled, not looked up: unverified]
2. Projection. Let i* be a row of A^-1 with ||row_i*||_1 = ||A^-1||_inf =: N.
   For a Cauchy vector C independent of A, ||A^-1 C||_inf >= |row_i* C|, which
   by 1 has the law of N |C_0|, and P(|C_0| < t) = (2/pi) arctan t <= 2t/pi.
   This is the infinity-norm analogue of the Gaussian argument behind Dixon's
   and Halko-Martinsson-Tropp's estimates (docs/amortized-and-probabilistic.md),
   which work in the 2-norm: a Gaussian vector gives 2-norms of rows, a Cauchy
   vector gives their 1-norms, which is what ||.||_inf needs.
3. Order statistic. Draw r independent Cauchy vectors. With p = delta-plan
   below and t <= pi p / 2, the number of j with |row_i* C_j| < t N is
   dominated by Binomial(r, p). Fix k in advance (from delta and r only). The
   "good event" G: fewer than k of the r vectors are short. P(not G) <=
   P(Bin(r, p) >= k) <= delta, computed exactly in rational arithmetic.
4. Inexact solves, accounted rigorously. The verifier solves A y = c_j in
   binary64 (any method, any factorization, even a producer-supplied one) and
   gets y_j. With rho_j >= ||c_j - A y_j||_inf (BA64 residual bound,
   uncertainty section 6.3) and D_j >= ||c_j - C'_j||_inf (discretization,
   item 5): A^-1 C'_j = y_j + A^-1 (c_j - A y_j) - A^-1 (c_j - C'_j), so for
   every row i, |(A^-1 C'_j)_i| <= |y_ij| + N (rho_j + D_j). On G, for at
   least r - k + 1 indices j, t N <= |(A^-1 C'_j)_i*|, hence
   N (t - rho_j - D_j) <= |y_i*j|, i.e. N <= W_i*j := |y_i*j| / (t - rho_j - D_j)
   when that denominator is positive (W_ij = +inf otherwise, which the
   inequality allows trivially). So on G, N <= kth_j(W_i*j), the k-th
   smallest over j, and since i* is unknown the bound returned is
   max_i kth_j(W_ij). It is finite iff at least k of the r columns are usable.
   (Taking the order statistic per row and then the maximum over rows is
   never larger than the order statistic of the column norms ||y_j||_inf,
   and much smaller when A^-1 has many rows of similar 1-norm: the k-th order
   statistic has a lighter tail than one Cauchy draw.) Every W_ij is
   computed in BA64 (upward quotient, downward denominator). The quality of
   y_j (and so of the factorization) affects only how small W_ij is, never
   whether the inequality holds.
5. Discretization, accounted rigorously. Each entry is the ratio V2/V1 of a
   point uniform in the unit disk, which is exactly standard Cauchy (the
   angle is uniform; tan of a uniform angle is Cauchy) [reasoned]. The point
   is drawn by exact rejection from dyadic boxes of side 2^-63, refined bit by
   bit while a box straddles the circle, so a latent point exactly uniform in
   the disk lies in the final box. The binary64 value used, c, is the
   midpoint of the box's ratio range, and D bounds |c - V2/V1| over the box,
   all in exact rational arithmetic (fractions). No libm, no mpmath.
6. Singular or near-singular A. If w^T A = 0 for some w != 0, then
   w^T c_j = w^T (c_j - A y_j), so |w^T C'_j| <= ||w||_1 (rho_j + D_j), while
   w^T C'_j has the law of ||w||_1 C_0 by 1. On the analogous good event (same
   probability), t <= rho_j + D_j for at least r - k + 1 indices, so fewer
   than k columns are usable and the result is `unknown`. Hence
   P(a finite bound is returned and (A is singular or N > bound)) <= delta
   [reasoned].

Then Theorem 6.1 (uncertainty section 6.3) with this bound in place of
||A^-1||: on G the forward bound holds for EVERY candidate x_hat, so

- the candidate, the factorization and even the right-hand side may depend on
  anything, including the drawn vectors: they affect applicability, never
  soundness. What must not depend on the vectors is A. The vectors are
  therefore drawn by the verifier, after A is snapshotted, from a source the
  producer can neither choose nor predict. Producer-supplied vectors are
  refused by design: a producer who sees A can choose vectors nearly
  orthogonal to row i*, and the estimate collapses [computed:
  test_prob_invnorm.py::test_producer_chosen_vectors_defeat_the_estimate];
- one draw supports any number of candidates for the same A with ONE failure
  event of probability <= delta (`check_many`): the k bounds are jointly valid
  at delta, not at k delta. Drawing again after seeing the bound (to get a
  smaller one) is a retry: every draw then counts in the delta ledger
  (eca.spec.adaptive Theorem 2.3); each `check` call draws fresh bits
  (Theorem 2.7, (H1)).

Cost model (method; vehicle separately):

| part                                   | cost |
|----------------------------------------|------|
| plan (k, p, t) for (delta, r)          | O(r^2) exact rational ops, cached |
| r Cauchy vectors, n entries each       | O(n r) integer/rational ops, ~4/pi rejections per entry |
| factorization (if not supplied)        | ~2/3 n^3 flops, LAPACK getrf, RN |
| r solves                               | 2 r n^2 flops (getrs) |
| r residual bounds (BA64)               | 4 r n^2 + O(r n) |
| candidate residual bound, Theorem 6.1  | 4 n^2 + O(n) |

    T = c3 n^3 [only if the verifier factors] + c2 (r + 1) n^2 + c1 n r.

With a factorization supplied (`needs: factorization`), the check is O(r n^2):
there is no O(n^3) step left. Soundness does not depend on the factorization
(item 4); applicability does. Compare residual-condition-estimate, whose
modelled bound does depend on the factors it is given (D-exp-framework-04
amendment 1).

Tightness. With one dominant row the bound is about N times (k-th smallest
|C_0| among r) / t, a heavy-tailed overestimate whose median is 7.4 N at
delta = 1e-6, r = 16 and 4.1 N at r = 32 (`plan()['median_overestimate_proxy']`);
rows of similar norm add a max-over-rows factor. On the public dev set at
delta = 1e-6 the bound was a median 8-11 times the certified route's at
r = 16 and 4-6 times at r = 32 [computed: docs/amortized-and-probabilistic.md,
"Tightness and applicability"]. The certified route's N is usually within a
few percent of ||A^-1||.

What is fixed: the Cauchy construction, the order-statistic rule, the
choice of (k, p) from (delta, r) alone, BA64 for every bound. What is free:
delta (the caller's), r (default 16), the factorization, the entropy source
(tests pass a seeded SHAKE-256 stream; the statement then holds only if the
seed is independent of A).

Prototype limits: Python ints/fractions for the sampler (~20 us per entry);
binary64 residuals, so the route is inapplicable once rho_j approaches t,
roughly n u kappa_inf ||c_j||_inf >~ t; Cauchy vectors have large entries
(||c||_inf ~ n), which makes that limit tighter than the certified route's
theta < 1 by about a factor n.
"""
from __future__ import annotations

import functools
import hashlib
import math
import os
import sys
import time
import warnings
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Callable

import numpy as np

from sq0h import LINEAGE, __version__, ba64
from sq0h.verifiers.linsolve import CONTRACT_VERSION, DERIVATION_RANK, OP, _finite, digest_f64
from sq0h.verifiers.linsolve_amortized import _per_column, residual_bounds_many

METHOD = "x-sq0h.residual-cauchy-invnorm"
VERIFIER_NAME = "sq0h-linsolve-prob-f64"
VERIFIER_ID = hashlib.sha256(b"sq0-harness-verifiers/" + VERIFIER_NAME.encode()).hexdigest()[:32]

DEFAULT_R = 16
MAX_R = 64
#: Bits per coordinate of the initial dyadic box in the disk sampler.
BOX_BITS = 64
#: math.pi is the binary64 number just below pi (3.14159265358979311...), so
#: PI_LO_HALF = math.pi / 2 (exact) is a lower bound of pi / 2 [computed:
#: test_prob_invnorm.py::test_pi_lo_is_below_pi].
PI_LO_HALF = math.pi / 2

Entropy = Callable[[int], bytes]


# ----------------------------------------------------------------------------
# Randomness
# ----------------------------------------------------------------------------

class ShakeStream:
    """Deterministic byte stream: SHAKE-256(seed || counter) blocks.

    For tests and replay only. A statement made with it holds only if the
    seed was fixed independently of A; a replay with a recorded seed
    reproduces a verdict and adds no evidence about delta (uncertainty Rule 3.1).
    """

    def __init__(self, seed: bytes):
        self.seed = bytes(seed)
        self.counter = 0
        self.label = "shake256-stream (test/replay; seed must be independent of A)"

    def __call__(self, nbytes: int) -> bytes:
        out = bytearray()
        while len(out) < nbytes:
            out += hashlib.shake_256(self.seed + self.counter.to_bytes(8, "little")).digest(4096)
            self.counter += 1
        return bytes(out[:nbytes])


class _Bits:
    """Unsigned integers of a given bit width from an entropy source."""

    def __init__(self, entropy: Entropy, chunk: int = 4096):
        self.entropy = entropy
        self.chunk = chunk
        self.buf = b""
        self.pos = 0
        self.consumed = 0

    def take_bytes(self, nb: int) -> bytes:
        if self.pos + nb > len(self.buf):
            self.buf = self.buf[self.pos:] + self.entropy(max(self.chunk, nb))
            self.pos = 0
        out = self.buf[self.pos:self.pos + nb]
        self.pos += nb
        self.consumed += nb
        return out

    def take(self, nbits: int) -> int:
        nb = (nbits + 7) // 8
        v = int.from_bytes(self.take_bytes(nb), "little")
        return v & ((1 << nbits) - 1)


def _up_from_fraction(q: Fraction) -> float:
    """The smallest binary64 >= q (q rational); +inf above the binary64 range."""
    try:
        f = float(q)  # correctly rounded (CPython integer true division)
    except OverflowError:
        return ba64.INF if q > 0 else -sys.float_info.max
    if math.isinf(f):
        return ba64.INF if q > 0 else -sys.float_info.max
    if ba64.exact_fraction(f) < q:
        f = math.nextafter(f, math.inf)
    return f


def cauchy_entry(bits: _Bits, m: int = BOX_BITS) -> tuple[float, float, int]:
    """One standard Cauchy draw, as (binary64 value c, D >= |c - C'|, refinements).

    C' = V2 / V1 for a latent point (V1, V2) exactly uniform in the unit disk,
    located in a dyadic box by exact rejection (module docstring, item 5).
    D is +inf when the box touches V1 = 0 (probability about 2^-62 per draw).
    """
    s = 1 << (m - 1)
    refinements = 0
    while True:
        xlo = bits.take(m) - s
        ylo = bits.take(m) - s
        scale = s
        while True:
            # box [xlo, xlo+1] x [ylo, ylo+1] in units 1/scale; disk radius `scale`
            mx = max(xlo * xlo, (xlo + 1) * (xlo + 1))
            my = max(ylo * ylo, (ylo + 1) * (ylo + 1))
            r2 = scale * scale
            if mx + my <= r2:
                break  # inside: accept
            nx = 0 if xlo <= 0 <= xlo + 1 else min(xlo * xlo, (xlo + 1) * (xlo + 1))
            ny = 0 if ylo <= 0 <= ylo + 1 else min(ylo * ylo, (ylo + 1) * (ylo + 1))
            if nx + ny >= r2:
                xlo = None  # outside: reject, draw a new box
                break
            xlo = 2 * xlo + bits.take(1)
            ylo = 2 * ylo + bits.take(1)
            scale *= 2
            refinements += 1
        if xlo is not None:
            break
    if xlo <= 0 <= xlo + 1:
        # the ratio is unbounded on this box
        return float(Fraction(2 * ylo + 1, 2 * xlo + 1)), ba64.INF, refinements
    ratios = [Fraction(y, x) for x in (xlo, xlo + 1) for y in (ylo, ylo + 1)]
    lo, hi = min(ratios), max(ratios)
    c = float((lo + hi) / 2)
    cf = ba64.exact_fraction(c)
    return c, _up_from_fraction(max(cf - lo, hi - cf)), refinements


def draw_cauchy(n: int, r: int, entropy: Entropy) -> tuple[np.ndarray, np.ndarray, dict]:
    """An n x r matrix of standard Cauchy values and per-column D_j >= ||c_j - C'_j||_inf."""
    bits = _Bits(entropy)
    C = np.empty((n, r), dtype=np.float64)
    D = np.zeros(r, dtype=np.float64)
    refinements = 0
    for j in range(r):
        dj = 0.0
        for i in range(n):
            c, d, nref = cauchy_entry(bits)
            C[i, j] = c
            dj = max(dj, d)
            refinements += nref
        D[j] = dj
    return C, D, {"bytes_drawn": bits.consumed, "box_refinements": refinements}


# ----------------------------------------------------------------------------
# The plan: (k, p, t) from (delta, r) alone
# ----------------------------------------------------------------------------

def binom_tail_exact(k: int, r: int, p: Fraction) -> Fraction:
    """P(Bin(r, p) >= k), exact rational."""
    return sum((Fraction(math.comb(r, i)) * p ** i * (1 - p) ** (r - i) for i in range(k, r + 1)), Fraction(0))


def _largest_p(k: int, r: int, delta: float) -> float:
    """The largest binary64 p (found by bisection, then checked exactly) with
    P(Bin(r, p) >= k) <= delta."""
    from scipy.stats import binom
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if binom.sf(k - 1, r, mid) <= delta:
            lo = mid
        else:
            hi = mid
    p = lo
    D = Fraction(delta)
    while p > 0.0 and binom_tail_exact(k, r, ba64.exact_fraction(p)) > D:
        p = math.nextafter(p * (1.0 - 2.0 ** -30), 0.0)  # step down; exact check decides
    return p


def plan(delta: float, r: int) -> dict:
    """Choose the order statistic k and the threshold t for (delta, r).

    Soundness needs only P(Bin(r, p) >= k) <= delta (checked exactly) and
    t <= pi p / 2 (t = down(PI_LO_HALF * p)). k is chosen to minimize a proxy of
    the typical overestimate, median(k-th smallest of r |C_0|) / t, using
    scipy; scipy affects tightness only, never soundness. k depends on
    (delta, r) only, so it is fixed before any draw.
    """
    if not (0.0 < delta < 1.0) or not (1 <= r <= MAX_R):
        raise ValueError(f"need 0 < delta < 1 and 1 <= r <= {MAX_R}")
    return dict(_plan_cached(float(delta), int(r)))


@functools.lru_cache(maxsize=256)
def _plan_cached(delta: float, r: int) -> dict:
    from scipy.stats import beta
    best = None
    for k in range(1, r + 1):
        p = _largest_p(k, r, delta)
        if not p > 0.0:
            continue
        t = ba64.mul_down(PI_LO_HALF, p)
        med = math.tan(math.pi / 2 * float(beta.median(k, r - k + 1)))
        proxy = med / t
        if best is None or proxy < best[0]:
            best = (proxy, k, p, t)
    if best is None:
        raise ValueError(f"no usable plan for delta={delta!r}, r={r}")
    proxy, k, p, t = best
    tail = binom_tail_exact(k, r, ba64.exact_fraction(p))
    return {"delta": delta, "r": r, "k": k, "p": p, "t": t,
            "delta_bound": _up_from_fraction(tail), "median_overestimate_proxy": proxy}


# ----------------------------------------------------------------------------
# The bound on ||A^-1||_inf
# ----------------------------------------------------------------------------

@dataclass
class InvNormBound:
    """A probabilistic upper bound N on ||A^-1||_inf (None: no bound)."""
    N: float | None
    delta: float
    plan: dict
    lower_certified: float = 0.0      # deterministic lower bound of ||A^-1||_inf from the same solves
    reason: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)
    vectors: np.ndarray | None = None  # the binary64 random vectors (n x r), for replay/audit


def _validate_lu(lu, n: int):
    lu_ = ba64.exact_f64(lu[0], "factorization")
    piv = np.asarray(lu[1])
    if lu_.shape != (n, n) or not _finite(lu_):
        raise ba64.Inapplicable("factorization is not finite n x n")
    if piv.shape != (n,) or piv.dtype.kind not in "iu" or (n and (piv.min() < 0 or piv.max() >= n)):
        raise ba64.Inapplicable("pivot vector is not n integers in [0, n)")
    return lu_, piv.astype(np.int32)


def inv_norm_upper(A, *, delta: float, r: int = DEFAULT_R, lu=None, entropy: Entropy | None = None,
                   fp_checked: bool = False) -> InvNormBound:
    """P[ ||A^-1||_inf <= N ] >= 1 - delta, over this call's fresh random bits.

    `A` is snapshotted (and digested) before any random bit is drawn. `lu`:
    optional (lu, piv) in scipy.linalg.lu_factor form, from anyone (soundness
    does not depend on it). `entropy`: callable(nbytes) -> bytes; default
    os.urandom.
    """
    t0 = time.perf_counter_ns()
    if not fp_checked:
        ba64.check_fp_mode()
    pl = plan(float(delta), int(r))
    A = ba64.exact_f64(A, "A")
    n = A.shape[0] if A.ndim == 2 else -1
    if A.ndim != 2 or A.shape[1] != n or n == 0 or not _finite(A):
        return InvNormBound(None, delta, pl, reason="A is not a finite non-empty square matrix")
    ev: dict[str, Any] = {"A_digest_sha256": digest_f64(A), "plan": dict(pl)}
    ent = entropy if entropy is not None else os.urandom
    ev["entropy_source"] = getattr(ent, "label", "os.urandom (OS CSPRNG)" if ent is os.urandom else repr(ent))
    t1 = time.perf_counter_ns()
    C, D, dstats = draw_cauchy(n, pl["r"], ent)
    t2 = time.perf_counter_ns()
    ev.update(dstats)
    ev["vectors_digest_sha256"] = digest_f64(C)  # unkeyed: accidental corruption only
    return bound_from_vectors(A, C, D, pl, delta=delta, lu=lu, evidence=ev, t0=t0, t_draw=t2 - t1)


def bound_from_vectors(A: np.ndarray, C: np.ndarray, D: np.ndarray, pl: dict, *, delta: float, lu=None,
                       evidence: dict | None = None, t0: int | None = None, t_draw: int = 0) -> InvNormBound:
    """Steps 3-4 of the module docstring for given vectors C (n x r) and
    discretization bounds D (r). The probability statement holds only when C
    was drawn by `draw_cauchy` independently of A; this function is separate
    so that tests can show what chosen (non-random) vectors do."""
    t0 = time.perf_counter_ns() if t0 is None else t0
    ev = dict(evidence or {})
    n = A.shape[0]
    t2 = time.perf_counter_ns()
    from scipy.linalg import lu_factor, lu_solve
    Ac = np.ascontiguousarray(A)
    try:
        if lu is None:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                lu_, piv = lu_factor(Ac, check_finite=False)
            ev["factorization_source"] = "verifier (scipy.linalg.lu_factor)"
        else:
            lu_, piv = _validate_lu(lu, n)
            ev["factorization_source"] = "supplied (needs: factorization; applicability only)"
    except ba64.Inapplicable as e:
        return InvNormBound(None, delta, pl, reason=f"factorization: {e}", evidence=ev, vectors=C)
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        try:
            Y = lu_solve((lu_, piv), C, check_finite=False)
        except (ValueError, np.linalg.LinAlgError) as e:
            return InvNormBound(None, delta, pl, reason=f"factorization: solve failed: {e}", evidence=ev, vectors=C)
        Y = np.ascontiguousarray(np.asarray(Y, dtype=np.float64))
        _, rho = residual_bounds_many(np.asfortranarray(A), C, Y)
    t3 = time.perf_counter_ns()
    t, k, r = pl["t"], pl["k"], pl["r"]
    # Per column j: den_j = down(t - up(rho_j + D_j)); usable iff den_j > 0 and y_j finite.
    dens, ynorm, lower = [], [], 0.0
    for j in range(r):
        yj = Y[:, j]
        if not np.all(np.isfinite(yj)):
            dens.append(-ba64.INF)
            ynorm.append(ba64.INF)
            continue
        yn = ba64.vec_norm_inf(yj)
        ynorm.append(yn)
        dens.append(ba64.sub_down(t, ba64.add_up(rho[j], float(D[j]))))
        # deterministic: N ||c_j|| >= ||A^-1 c_j|| >= ||y_j|| - N rho_j (c_j is the binary64 vector)
        cn = ba64.vec_norm_inf(C[:, j])
        dl = ba64.add_up(cn, rho[j])
        if math.isfinite(dl) and dl > 0.0:
            lower = max(lower, max(ba64.div_down(yn, dl), 0.0))
    usable = [j for j in range(r) if dens[j] > 0.0]
    if len(usable) < k:
        # every row's k-th smallest W_ij is +inf: no bound
        Nb, i_max = ba64.INF, None
    else:
        # W_ij = up(|y_ij| / den_j) for usable j, +inf otherwise (item 4, per row).
        # On G, for the row i* that attains ||A^-1||_inf, at least r-k+1 indices j
        # satisfy N <= W_i*j (trivially when W_i*j = +inf), so N <= kth_j(W_i*j)
        # <= max_i kth_j(W_ij), which is finite iff at least k columns are usable.
        Wm = np.full((n, r), ba64.INF)
        for j in usable:
            Wm[:, j] = ba64.vup(np.divide(np.abs(Y[:, j]), dens[j]))
        kth = np.sort(Wm, axis=1)[:, k - 1]
        i_max = int(np.argmax(kth))
        Nb = float(kth[i_max])
    ev.update({"t": t, "k": k, "rho_inf": [float(v) for v in rho], "D_inf": [float(v) for v in D],
               "den": dens, "y_norm_inf": ynorm, "usable": len(usable), "row_of_max": i_max,
               "inv_norm_lower_certified_inf": lower,
               "time_ns": {"draw": t_draw, "solve_and_residuals": t3 - t2, "total": time.perf_counter_ns() - t0}})
    if not math.isfinite(Nb):
        return InvNormBound(None, delta, pl, lower_certified=lower,
                            reason=(f"only {len(usable)} of r={r} random solves usable, k={k} needed "
                                    "(residual + discretization >= t: A numerically singular for binary64 "
                                    "residuals, or an unusable factorization)"),
                            evidence=ev, vectors=C)
    ev["inv_norm_prob_inf"] = Nb
    return InvNormBound(Nb, delta, pl, lower_certified=lower, evidence=ev, vectors=C)


# ----------------------------------------------------------------------------
# The verifier: forward prob.abs bounds for one or k candidates
# ----------------------------------------------------------------------------

@dataclass
class ProbEstablished:
    """A prob.abs forward bound: P[||x_hat - x*||_inf <= eps] >= 1 - delta."""
    method: str
    sense: str                      # 'forward'
    kind: str                       # 'prob.abs' | 'unknown'
    derivation: str                 # 'modelled' | 'claimed' (unknown)
    delta: float | None = None
    scope: str = "joint"
    norm: str = "max"
    gran: str = "tensor"
    eps: float | None = None
    verdict: str | None = None
    reason: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)
    time_ns: int = 0

    def as_dict(self) -> dict:
        d = {k: getattr(self, k) for k in ("method", "sense", "kind", "derivation", "delta", "scope", "norm",
                                           "gran", "eps", "verdict", "reason", "evidence", "time_ns")}
        if d["eps"] is not None:
            d["eps_hex"] = float(d["eps"]).hex()
        return d


def _prob_verdict(est: ProbEstablished, claim: dict | None) -> None:
    """eca.verifier section 1, read for prob.abs: pass iff the claim is a
    prob.abs forward claim in the same norm and granularity, with delta no
    smaller than ours, eps no smaller than ours, and derivation no stronger
    than `modelled`. A deterministic (`abs`) claim is never met by a
    probabilistic statement."""
    if claim is None:
        est.verdict = None
        return
    if est.kind == "unknown":
        est.verdict = "fail"
        est.reason = (est.reason + "; " if est.reason else "") + "no bound established: could not tell"
        return
    form = (claim.get("sense", "forward"), claim.get("kind", "abs"), claim.get("norm", "max"), claim.get("gran", "tensor"))
    if form != (est.sense, "prob.abs", est.norm, est.gran):
        est.verdict = "fail"
        est.reason = f"claim form {form} not met by established ({est.sense}, prob.abs, {est.norm}, {est.gran})"
        return
    if DERIVATION_RANK.get(claim.get("derivation", "claimed"), 0) > DERIVATION_RANK[est.derivation]:
        est.verdict = "fail"
        est.reason = f"claim derivation {claim.get('derivation')} stronger than established {est.derivation}"
        return
    if float(claim.get("delta", 0.0)) < est.delta:
        est.verdict = "fail"
        est.reason = f"claim delta {claim.get('delta')} smaller than established {est.delta}"
        return
    ok = est.eps <= float(claim["eps"])
    est.verdict = "pass" if ok else "fail"
    if not ok:
        est.reason = "established bound looser than the claim"


def _unknown(reason: str, delta, evidence=None, t0: int = 0) -> ProbEstablished:
    return ProbEstablished(METHOD, "forward", "unknown", "claimed", delta=delta, reason=reason,
                           evidence=dict(evidence or {}), time_ns=(time.perf_counter_ns() - t0) if t0 else 0)


def check_many(A, B, X, *, delta: float, r: int = DEFAULT_R, eps_A=0.0, eps_b=None, claims=None, lu=None,
               entropy: Entropy | None = None, fp_checked: bool = False) -> list[ProbEstablished]:
    """One draw for the matrix, one prob.abs bound per column of X.

    All k bounds rest on one event (the good event for A), so they hold
    JOINTLY with probability >= 1 - delta, not merely each. B, X: n x k (or 1-D).
    """
    t0 = time.perf_counter_ns()
    if not fp_checked:
        ba64.check_fp_mode()
    k_guess = (np.shape(X)[1] if np.ndim(X) == 2 else 1) if np.ndim(X) in (1, 2) else 0

    def out(cols):
        cl = [claims] * len(cols) if claims is None or isinstance(claims, dict) else list(claims)
        if len(cl) != len(cols):
            raise ValueError(f"{len(cl)} claims for {len(cols)} columns")
        for est, c in zip(cols, cl):
            if not est.time_ns:
                est.time_ns = (time.perf_counter_ns() - t0) // max(len(cols), 1)
            _prob_verdict(est, c)
        return cols

    try:
        A = ba64.exact_f64(A, "A")
        B = ba64.exact_f64(B, "B")
        X = ba64.exact_f64(X, "X")
        eps_A = ba64.exact_scalar(eps_A, "eps_A")
    except ba64.Inapplicable as e:
        return out([_unknown(f"input domain: {e}", delta) for _ in range(k_guess)])
    if B.ndim == 1:
        B = B[:, None]
    if X.ndim == 1:
        X = X[:, None]
    k = X.shape[1] if X.ndim == 2 else k_guess
    if B.ndim != 2 or X.ndim != 2 or B.shape != X.shape:
        return out([_unknown(f"B and X must be n x k of one shape (B{B.shape} X{X.shape})", delta) for _ in range(k)])
    try:
        eps_bs = _per_column(eps_b, k, "eps_b")
    except ba64.Inapplicable as e:
        return out([_unknown(f"input domain: {e}", delta) for _ in range(k)])
    n = A.shape[0] if A.ndim == 2 else -1
    if A.ndim != 2 or A.shape[1] != n or B.shape[0] != n or n == 0:
        return out([_unknown(f"shape mismatch A{A.shape} B{B.shape} X{X.shape}", delta) for _ in range(k)])
    if not _finite(A) or not math.isfinite(eps_A) or eps_A < 0:
        return out([_unknown("non-finite or negative input (Rule 1.4)", delta) for _ in range(k)])
    good = [c for c in range(k) if _finite(B[:, c], X[:, c]) and math.isfinite(eps_bs[c]) and eps_bs[c] >= 0]
    cols: list[ProbEstablished | None] = [None] * k
    for c in range(k):
        if c not in good:
            cols[c] = _unknown("non-finite or negative input (Rule 1.4)", delta)
    if not good:
        return out(cols)
    # inputs are snapshotted above; only now are random bits drawn
    inv = inv_norm_upper(A, delta=delta, r=r, lu=lu, entropy=entropy, fp_checked=True)
    shared = {"inv_norm": {kk: inv.evidence.get(kk) for kk in (
        "A_digest_sha256", "entropy_source", "vectors_digest_sha256", "factorization_source", "t", "k",
        "inv_norm_prob_inf", "inv_norm_lower_certified_inf", "bytes_drawn")},
        "plan": dict(inv.plan), "joint_over_columns": k}
    if inv.N is None:
        for c in good:
            cols[c] = _unknown(f"no probabilistic bound on ||A^-1||: {inv.reason}", delta, shared)
        return out(cols)
    _, rb = residual_bounds_many(np.asfortranarray(A), np.ascontiguousarray(B[:, good]),
                                 np.ascontiguousarray(X[:, good]))
    for i, c in enumerate(good):
        ev = dict(shared)
        ev.update({"n": n, "r_bound_inf": rb[i], "u_r": ba64.U64, "eps_A_in": eps_A, "eps_b_in": eps_bs[c]})
        try:
            eps = ba64.solve_forward_bound_inf(inv.N, rb[i], eps_A, eps_bs[c], X[:, c])
        except ba64.Inapplicable as e:
            cols[c] = _unknown(f"inapplicable: {e}", delta, ev)
            continue
        if not math.isfinite(eps):
            cols[c] = _unknown("bound overflowed to +inf", delta, ev)
            continue
        cols[c] = ProbEstablished(METHOD, "forward", "prob.abs", "modelled", delta=float(delta), eps=eps,
                                  evidence=ev)
    return out(cols)


def check(A, b, x, *, delta: float, r: int = DEFAULT_R, eps_A=0.0, eps_b=0.0, claim: dict | None = None,
          lu=None, entropy: Entropy | None = None, fp_checked: bool = False) -> ProbEstablished:
    """P[||x - x*||_inf <= eps] >= 1 - delta for one candidate, with a fresh draw.

    Inputs as `linsolve.check`; `delta` is required (the caller's, never the
    producer's); `r` random solves (1..64).
    """
    if np.ndim(b) != 1 or np.ndim(x) != 1:
        est = _unknown(f"b and x must be vectors (b{np.shape(b)} x{np.shape(x)})", delta)
        _prob_verdict(est, claim)
        return est
    return check_many(A, b, x, delta=delta, r=r, eps_A=eps_A, eps_b=[eps_b], claims=[claim], lu=lu,
                      entropy=entropy, fp_checked=fp_checked)[0]


def descriptor() -> dict:
    """eca.verifier draft.1 descriptor. The draft has no field for delta or for
    the randomness requirement (VI-O4), so both go in `advisory`."""
    prec = {"etype": "f64", "u": ba64.U64}
    cm = {"time_ns": {"terms": [{"coef": 400, "pow": {"n": 2}}, {"coef": 50000, "pow": {"n": 1}},
                                {"coef": 5000000, "pow": {}}]},
          "kind": "upper", "provenance": "claimed"}
    cm_factor = {"time_ns": {"terms": [{"coef": 20, "pow": {"n": 3}}, {"coef": 400, "pow": {"n": 2}},
                                       {"coef": 50000, "pow": {"n": 1}}, {"coef": 5000000, "pow": {}}]},
                 "kind": "upper", "provenance": "claimed"}
    certifies = {"sense": "forward", "kind": "prob.abs", "norm": "max", "gran": "tensor"}
    return {
        "contract": "eca.verifier",
        "version": dict(CONTRACT_VERSION),
        "id": VERIFIER_ID,
        "name": VERIFIER_NAME,
        "implementation": {"lineage": LINEAGE, "version": __version__,
                           "source": "implementation/harness/sq0h/verifiers/prob_invnorm.py"},
        "trust_domain": "local",
        "checks": [
            {"op": OP, "certifies": dict(certifies), "derivation": "modelled", "method": METHOD,
             "precision": prec, "needs": ["inputs"], "cost_model": cm_factor},
            {"op": OP, "certifies": dict(certifies), "derivation": "modelled", "method": METHOD,
             "precision": prec, "needs": ["inputs", "factorization"], "cost_model": cm},
        ],
        "advisory": {
            "delta": "per call, set by the caller; r = 16 random solves by default",
            "randomness": "drawn by the verifier after the inputs are fixed (os.urandom); never supplied by the producer",
            "derivation_note": "modelled only because uniform, A-independent random bits are assumed; every numerical step is bounded in BA64",
            "factorization_note": "a supplied factorization affects applicability only, not soundness",
        },
    }
