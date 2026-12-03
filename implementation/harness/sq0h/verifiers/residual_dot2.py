"""Linear-solve verifier with a doubled-precision residual (audit B4).

Same three statements as `sq0h.verifiers.linsolve`, with one change: the
residual r = b - A x is computed with error-free transformations (EFTs), as in
Ogita, Rump and Oishi's Dot2 (SIAM J. Sci. Comput. 26(6), 2005, Algorithm 5.3;
"ORO" below) [source: author copy, read 2026-12-02; docs/residual-dot2.md
section 2], and its error is bounded a posteriori. The binary64 route bounds
the residual's rounding by gamma_{n+1} || |b| + |A||x| || (uncertainty section
6.3); with it, the certified backward bound on dev instances is 6.5-79 times
the true backward error at n = 8 [measured: docs/residual-dot2.md section
7.2], so the certified bounds
sat near the a priori model 2 n u kappa ||x|| (mutation campaign,
M-exp-framework-0061..0078). Here the rounding term is O(n^2 u^2) times the
same scale in the worst case, plus u times the residual itself [reasoned:
Theorem D1]. The n^2 is real: on one constructed row the term is at least
n(n+1)/8 u^2 N for n = 40..4000 [computed:
test_rounding_term_order_is_n2_u2; review oro-source-check R1].

| method                            | statement                   | derivation | binary64 counterpart          |
|-----------------------------------|-----------------------------|------------|-------------------------------|
| `x-sq0h.rigal-gaches-dot2`        | backward abs (eps_A, eps_b) | certified  | `residual-rigal-gaches`       |
| `x-sq0h.approx-inverse-dot2`      | forward abs, max, tensor    | certified  | `residual-approx-inverse`     |
| `x-sq0h.condition-estimate-dot2`  | forward abs, max, tensor    | modelled   | `residual-condition-estimate` |

Each method establishes the same statement (sense, kind, norm, granularity,
derivation) as its counterpart; only the residual bound differs.
- The two certified pairs are therefore comparable at an equivalent guarantee
  (D-exp-framework-04), each conditional on its own proof.
- The modelled pair is not shown to be. Its guarantee also depends on how
  often the modelling assumption (dgecon estimate x safety >= ||A^-1||) fails,
  and the binary64 residual's slack used to hide estimator underestimates.
  Review dot2-adversarial F3 measured the dot2 modelled bound below the exact
  forward error on 111 of 22,714 exactly solved systems (0.49%, 95% CP
  0.40-0.59%), against 1 (0.0044%) for the binary64 route, all on numerically
  singular systems [source: docs/reviews/dot2-adversarial.md section 3.3].
  0.2.0 makes both modelled routes refuse when n u kappa_hat >= 2^-7. The 181
  misses of the review's second run had rcond < 6e-17, inside the refused
  region; for the first run's 111 only rcond < 1e-13 is reported, which is not
  enough to place them there [reasoned]. The miss rates at 0.2.0 are not
  re-measured and the refusal is not independently verified, so F3 is
  confirmed, not mitigated (D24); docs/residual-dot2.md section 7.2.

What is fixed (the theorem and its proof are in docs/residual-dot2.md,
Theorem D1):
- Residual algorithm, per row i, in this order: p = b_i; for j = 1..n,
  increasing: (h, e) = TwoProduct(a_ij, x_j) (ORO Algorithm 3.3 with the
  split of Algorithm 3.2, factor 2^27 + 1, no FMA; ORO attributes the split to
  Dekker 1971 and the product to G. W. Veltkamp, "see [10]" = Dekker 1971;
  common usage swaps the two names); (p, q) = TwoSum(p, -h) (Knuth);
  t_j = fl(q - e); s = t_1 for j = 1, else s_j = fl(s_{j-1} + t_j); finally
  r_hat_i = fl(p + s). Without flagged products, and for |b_i| <= 2^995, this
  is ORO Algorithm 5.3 applied to (b_i, a_i1..a_in) . (1, -x_1..-x_n)
  [computed: test_rhat_equals_oro_dot2]. For larger |b_i| (H3 allows up to
  2^1016) literal Dot2 would split b_i and overflow, outside ORO's no-overflow
  hypothesis; this algorithm never multiplies b_i (review oro-source-check R4).
- Error bound, per row:
  |r_i - r_hat_i| <= u (|r_hat_i| + sum_j |t_j| + sum_{j>=2} |s_j|)
                     + sum_{j flagged} (u |h_j| + eta),
  u = 2^-53, eta = 2^-1074, evaluated in BA64 (sq0h.ba64, upward) in the
  order: acc = |t_1|; for j >= 2: acc = up(up(acc + |t_j|) + |s_j|);
  acc = up(acc + |r_hat_i|); err_i = up(u acc); if row i has c_i > 0 flagged
  products, err_i = up(err_i + up(up(u S_i) + c_i eta)) with S_i the upward
  sum of their |h_j| in increasing j (the first enters unchanged; c_i eta is
  exact). ||r||_inf <= max_i up(|r_hat_i| + err_i). This step order, not the
  order of the formula as written, is the one that fixes the bits (review
  dot2-proof F8) [computed: test_ba64_evaluation_order_is_documented_steps].
- Hypotheses. H1-H3 are checked by `residual_dot2` at run time (else
  `ba64.Inapplicable`, so kind `unknown`, never a silent failure). H0 is not:
  it is the caller's requirement (review dot2-proof F6). `check()` probes it
  on every call unless the caller passes `fp_checked=True`. The drivers probe
  once per run; for example `compare_dev` and `dot2_families` run both probes,
  `run.py` runs `check_fp_mode`, and the dot2 setups of the mutation and
  evidence experiments run `check_eft`. Failure raises `ba64.FPModeError` and
  no bound is computed. A mode change after the probe (for example a
  library loaded mid-run that sets FTZ/DAZ) is not seen [reasoned].
  H0 floating-point mode RN with gradual underflow (`ba64.check_fp_mode`) and
     EFT probes exact on fixed inputs (`check_eft`, a vehicle sanity check).
     Since 0.2.0 both compare bit patterns and decode exact rationals from
     bits, because the float comparisons were blind to DAZ (review
     dot2-adversarial F1); that fix is not yet independently verified;
  H1 binary64 inputs, finite, 1 <= n <= 2^40. Since 0.2.0 other dtypes, and
     integers that binary64 cannot represent exactly, give `Inapplicable`
     (`ba64.exact_f64`; review dot2-proof F1 / dot2-adversarial F2); not yet
     independently verified;
  H2 max |a_ij|, max |x_j| <= 2^995 (the split's multiplication cannot overflow);
  H3 up(up(||A||_inf ||x||_inf) + ||b||_inf) <= 2^1016 (no product, sum or
     EFT intermediate can overflow); numpy also runs the EFTs with overflow and
     invalid operations raising (`np.errstate`), as a second check;
  H4 underflow: TwoProduct(a, x) is exact when a = 0, x = 0, or
     ulp(a) ulp(x) >= 2^-1074 (all intermediates are then multiples of
     2^-1074, so the bounded and the unbounded-exponent computations agree).
     Other products are *flagged*: their low part is dropped and their
     rounding error u |h| + eta (ORO eq. (2.2)) is added. No hypothesis on
     underflow remains.

What is free: the vectorisation across rows (rows are independent sums, each
in the fixed order above), memory layout (bit-identical:
test_layout_bit_identity), how the producer computed x.

Inputs are copied once at entry (`ba64.exact_f64`, 0.2.0), so the
hypotheses, the residual and the norms all read one snapshot even if a caller
keeps writing to its arrays. Review dot2-adversarial F4 reasoned that the
earlier views could be read at different times; the race was not
demonstrated, and the copy is not yet independently verified.

Prototype limits:
- binary64 inputs only (H1). Inputs outside H2/H3 (entries above 2^995, or
  ||A|| ||x|| + ||b|| above 2^1016) give `unknown`; a power-of-two
  pre-scaling would extend the domain and is not built.
- the theta / ||R|| enclosure of the approximate-inverse route is unchanged
  (binary64 BA64, `ba64.theta_inf_up`), so that route needs theta < 1 exactly
  as before; only the residual factor is tighter.
- the condition-estimate route calls LAPACK `dgecon` (scipy), as in
  linsolve.py: modelled, and not independent of LAPACK-based producers
  against LAPACK defects (D-ref-impl-01).
- each numpy call is one correctly rounded binary64 operation per element
  (no contraction to FMA, no extended precision). That is a property of the
  vehicle, probed by `check_eft` on fixed inputs, not proved at run time; the
  binary64 route and BA64 rest on the same property.
- the EFT loop is about 30 numpy calls per column on length-n vectors:
  interpreter overhead dominates at small n. Method cost is about 25 n^2
  flops for the residual (ORO section 5: Dot2 is 25n - 7 flops per dot
  product) [source] plus about 9 n^2 for the bound, H3 and the flags,
  against about 7 n^2 for the binary64 route [reasoned]. Indicative vehicle
  ratio dot2/binary64 for residual plus bound: 1.7-3.1x at n = 8..512
  [measured, indicative: docs/residual-dot2.md section 7.3].
"""
from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

import numpy as np

from sq0h import LINEAGE, __version__, ba64
from sq0h.verifiers import linsolve as L

OP = L.OP
CONTRACT_VERSION = dict(L.CONTRACT_VERSION)
VERIFIER_NAME = "sq0h-linsolve-dot2"
VERIFIER_ID = hashlib.sha256(b"sq0-harness-verifiers/" + VERIFIER_NAME.encode()).hexdigest()[:32]

M_RG = "x-sq0h.rigal-gaches-dot2"
M_AI = "x-sq0h.approx-inverse-dot2"
M_CE = "x-sq0h.condition-estimate-dot2"
METHODS = (M_RG, M_AI, M_CE)

#: The binary64-residual method in sq0h.verifiers.linsolve that establishes the
#: same statement as each method here.
BINARY64_COUNTERPART = {M_RG: "residual-rigal-gaches", M_AI: "residual-approx-inverse",
                        M_CE: "residual-condition-estimate"}

U = ba64.U64                 # 2^-53, working precision (binary64, RN)
ETA = ba64.ETA64             # 2^-1074, least positive subnormal
SPLIT_FACTOR = 134217729.0   # 2^27 + 1 (ORO Algorithm 3.2, s = 27 for t = 53)
SPLIT_LIMIT = 2.0 ** 995     # H2
SUM_LIMIT = 2.0 ** 1016      # H3
N_LIMIT = 2 ** 40            # H1: keeps (1 + u)^(n+1) <= 2 in the overflow argument

#: u^2 = 2^-106: ORO's "as if computed in twice the working precision" (ORO
#: abstract and section 5), which the descriptor's `precision.u` reports (see
#: `descriptor`). It is not a unit roundoff for a gamma_{n+1} model. The
#: residual's rounding term is u |r_hat_i| plus, in the worst case,
#: O(n^2 u^2) (|b_i| + sum_j |a_ij||x_j|): at least n(n+1)/8 u^2 N on one
#: constructed row, about n/8 times what gamma_{n+1} with u = 2^-106 would give
#: (review oro-source-check R1, dot2-proof F4) [computed:
#: test_rounding_term_order_is_n2_u2]. ORO's a priori bound has the same order
#: (gamma_n^2 in Prop. 5.5) [source].
RESIDUAL_U_EFFECTIVE = 2.0 ** -106


# ----------------------------------------------------------------------------
# Error-free transformations (ORO section 3), elementwise, one numpy call per
# operation, so no fused multiply-add can occur.
# ----------------------------------------------------------------------------

def split(a):
    """Split (ORO Algorithm 3.2, which ORO attributes to Dekker 1971; often
    called Veltkamp's split): a = hi + lo, each part with at most 26
    significant bits (ORO: "at most s - 1 nonzero bits", s = 27). Needs
    |a| <= 2^995 (H2) so that (2^27 + 1) a cannot overflow."""
    a = np.asarray(a, dtype=np.float64)
    c = np.multiply(SPLIT_FACTOR, a)
    hi = np.subtract(c, np.subtract(c, a))
    lo = np.subtract(a, hi)
    return hi, lo


def two_sum(a, b):
    """Knuth's TwoSum (ORO Algorithm 3.1): x = fl(a + b), a + b = x + y exactly,
    also under underflow; needs no overflow."""
    x = np.add(a, b)
    z = np.subtract(x, a)
    y = np.add(np.subtract(a, np.subtract(x, z)), np.subtract(b, z))
    return x, y


def two_product(a, b, a_parts=None, b_parts=None):
    """TwoProduct (ORO Algorithm 3.3, which ORO attributes to G. W. Veltkamp,
    "see [10]" = Dekker 1971; often called Dekker's product): x = fl(a b),
    a b = x + y exactly when no overflow occurs and the product is not flagged
    (H4; ORO Thm. 3.4 (3.3) states it "if no underflow occurs", and Lemma D2
    of docs/residual-dot2.md extends it to unflagged products)."""
    x = np.multiply(a, b)
    a1, a2 = split(a) if a_parts is None else a_parts
    b1, b2 = split(b) if b_parts is None else b_parts
    w = np.subtract(x, np.multiply(a1, b1))
    w = np.subtract(w, np.multiply(a2, b1))
    w = np.subtract(w, np.multiply(a1, b2))
    y = np.subtract(np.multiply(a2, b2), w)
    return x, y


def ulp_exponent(v) -> np.ndarray:
    """log2 of the binary64 grid spacing at |v|: max(E - 52, -1074) with
    2^E <= |v| < 2^(E+1). v is an integer multiple of 2^ulp_exponent(v).
    Exact (frexp only reads the exponent). Meaningless for v = 0."""
    _, e = np.frexp(np.asarray(v, dtype=np.float64))
    return np.maximum(e.astype(np.int64) - 53, -1074)


def underflow_flags(A, x) -> np.ndarray:
    """Boolean matrix: product a_ij x_j is flagged (H4), i.e. both are nonzero
    and ulp(a_ij) ulp(x_j) < 2^-1074. Unflagged products are exact under
    TwoProduct even with gradual underflow (docs/residual-dot2.md, Lemma D2)."""
    A = np.asarray(A, dtype=np.float64)
    x = np.asarray(x, dtype=np.float64)
    nz = (A != 0.0) & (x != 0.0)[None, :]
    return nz & ((ulp_exponent(A) + ulp_exponent(x)[None, :]) < -1074)


# ----------------------------------------------------------------------------
# EFT probes (part of H0): a vehicle sanity check, not a proof
# ----------------------------------------------------------------------------

def _q(v) -> Fraction:
    # From the bits, not Fraction(float): as_integer_ratio does float arithmetic,
    # which DAZ would distort (review dot2-adversarial F1, 2026-12-02).
    return ba64.exact_fraction(float(v))


_PROD_PROBES = (
    (1.0 + 2.0 ** -52, 1.0 + 2.0 ** -52),          # low part 2^-104
    (134217729.0, 134217729.0),                     # (2^27+1)^2 needs 55 bits
    (-(2.0 ** 53 - 1), 2.0 ** 53 - 1),
    (0.1, 0.3),
    (3.0 * 2.0 ** -1074, 2.0 ** 52 + 1.0),          # subnormal factor, unflagged
    (2.0 ** 500 * (1 + 2.0 ** -30), 2.0 ** 500 * (1 - 2.0 ** -40)),
    (-7.0, 0.0),
)
_SUM_PROBES = (
    (1.0, 2.0 ** -60),
    (2.0 ** 52, -0.5),
    (0.1, 0.2),
    (2.0 ** -1074, -(2.0 ** -1022)),
    (1e308, -1e292),
)


def eft_probe_report() -> dict:
    """Each probe: does the vectorised EFT return an exact transformation?"""
    rep = {}
    a = np.array([p[0] for p in _PROD_PROBES])
    b = np.array([p[1] for p in _PROD_PROBES])
    with np.errstate(over="raise", invalid="raise"):
        h, e = two_product(a, b)
        s, t = two_sum(np.array([p[0] for p in _SUM_PROBES]), np.array([p[1] for p in _SUM_PROBES]))
    for k, (x, y) in enumerate(_PROD_PROBES):
        rep[f"two_product[{k}]"] = (_q(x) * _q(y) == _q(h[k]) + _q(e[k])) and \
            ba64.bits_of(float(h[k])) == ba64.bits_of(x * y)
    for k, (x, y) in enumerate(_SUM_PROBES):
        rep[f"two_sum[{k}]"] = (_q(x) + _q(y) == _q(s[k]) + _q(t[k])) and \
            ba64.bits_of(float(s[k])) == ba64.bits_of(x + y)
    return rep


def check_eft() -> dict:
    """Raise FPModeError unless every EFT probe is exact; return the report."""
    rep = eft_probe_report()
    bad = [k for k, v in rep.items() if not v]
    if bad:
        raise ba64.FPModeError("error-free transformations are not exact in this vehicle: " + ", ".join(bad))
    return rep


# ----------------------------------------------------------------------------
# Residual with a rigorous a posteriori error bound
# ----------------------------------------------------------------------------

@dataclass
class Dot2Residual:
    rhat: np.ndarray            # r_hat_i = fl(p_n + s_n), binary64
    err: np.ndarray             # |r_i - r_hat_i| <= err_i (Theorem D1)
    row_bound: np.ndarray       # |r_i| <= row_bound_i = up(|r_hat_i| + err_i)
    norm_bound_inf: float       # ||r||_inf <= max_i row_bound_i
    flagged_products: int       # number of products flagged by H4
    hypotheses: dict = field(default_factory=dict)


def residual_dot2(A, b, x) -> Dot2Residual:
    """r = b - A x with a rigorous per-row error bound (Theorem D1).

    Raises `ba64.Inapplicable` if a hypothesis H1-H3 fails; H4 never fails
    (flagged products are accounted for instead).

    H0 is the caller's requirement: this function does not probe the
    floating-point mode or the EFTs. Run `ba64.check_fp_mode()` and
    `check_eft()` first, as `check()` does unless `fp_checked=True`. Under a
    wrong mode (for example DAZ) the bound has no basis and can be below the
    exact error (review dot2-adversarial F1; review dot2-proof F6)."""
    # Input domain (0.2.0): binary64 only, snapshotted (ba64.exact_f64 raises Inapplicable).
    A = np.asfortranarray(ba64.exact_f64(A, "A"))
    b = ba64.exact_f64(b, "b")
    x = ba64.exact_f64(x, "x")
    if b.ndim != 1 or x.ndim != 1:
        raise ba64.Inapplicable(f"b and x must be vectors (b{b.shape} x{x.shape})")
    if A.ndim != 2 or A.shape[0] != b.shape[0] or A.shape[1] != x.shape[0]:
        raise ba64.Inapplicable(f"shape mismatch A{A.shape} b{b.shape} x{x.shape}")
    m, n = A.shape
    if not 1 <= n <= N_LIMIT or m < 1:
        raise ba64.Inapplicable(f"H1: need 1 <= n <= 2^40 and at least one row (n = {n}, rows = {m})")
    if not (np.all(np.isfinite(A)) and np.all(np.isfinite(b)) and np.all(np.isfinite(x))):
        raise ba64.Inapplicable("H1: non-finite input")
    amax = ba64.vec_norm_inf(A.ravel(order="K"))
    xmax = ba64.vec_norm_inf(x)
    bmax = ba64.vec_norm_inf(b)
    hyp = {"max_abs_A": amax, "max_abs_x": xmax, "split_limit": SPLIT_LIMIT}
    if amax > SPLIT_LIMIT or xmax > SPLIT_LIMIT:
        raise ba64.Inapplicable(f"H2: max |a_ij| = {amax!r} or max |x_j| = {xmax!r} exceeds 2^995 (split could overflow)")
    K = ba64.add_up(ba64.mul_up(ba64.mat_norm_inf_up(A), xmax), bmax)
    hyp.update({"K_up": K, "sum_limit": SUM_LIMIT})
    if not K <= SUM_LIMIT:
        raise ba64.Inapplicable(f"H3: ||A|| ||x|| + ||b|| <= {K!r} is not <= 2^1016 (an EFT intermediate could overflow)")

    F = underflow_flags(A, x)
    nflag = int(np.count_nonzero(F))
    hyp["flagged_products"] = nflag
    try:
        with np.errstate(over="raise", invalid="raise"):
            A1, A2 = split(A)
            X1, X2 = split(x)
            p = b.copy()
            s = acc = None
            fsum = np.zeros(m)                     # sum of |h_j| over flagged j, upward
            fcount = np.zeros(m, dtype=np.int64)   # number of flagged products per row
            fstarted = np.zeros(m, dtype=bool)
            for j in range(n):
                h, e = two_product(A[:, j], x[j], (A1[:, j], A2[:, j]), (X1[j], X2[j]))
                if nflag:
                    fj = F[:, j]
                    if fj.any():
                        e = np.where(fj, 0.0, e)
                        ah = np.abs(h)
                        fsum = np.where(fj, np.where(fstarted, ba64.vadd_up(fsum, ah), ah), fsum)
                        fcount = fcount + fj
                        fstarted = fstarted | fj
                p, q = two_sum(p, np.negative(h))
                t = np.subtract(q, e)
                if j == 0:
                    s = t.copy()
                    acc = np.abs(t)
                else:
                    s = np.add(s, t)
                    acc = ba64.vadd_up(acc, np.abs(t))
                    acc = ba64.vadd_up(acc, np.abs(s))
            rhat = np.add(p, s)
    # Second check of H2/H3 for the EFTs, unreachable if they hold. The block also
    # holds the BA64 accumulations of acc and fsum, whose overflow (reachable only
    # for n around 2^30 or more [source: docs/reviews/dot2-proof.md section 1]) is
    # then reported under the H3 label: sound (kind unknown), but mislabelled.
    except FloatingPointError as exc:
        raise ba64.Inapplicable(f"H3: floating-point exception in the EFTs ({exc})") from exc
    acc = ba64.vadd_up(acc, np.abs(rhat))
    err = ba64.vmul_up(U, acc)
    if nflag:
        # F_i = up(up(u * sum |h_j|) + c_i eta); c_i eta is exact (c_i < 2^52 times 2^-1074)
        ftot = ba64.vadd_up(ba64.vmul_up(U, fsum), np.multiply(fcount.astype(np.float64), ETA))
        err = np.where(fstarted, ba64.vadd_up(err, ftot), err)
    row = ba64.vadd_up(np.abs(rhat), err)
    if not (np.all(np.isfinite(rhat)) and np.all(np.isfinite(row))):
        raise ba64.Inapplicable("residual or its bound is not finite")
    return Dot2Residual(rhat=rhat, err=err, row_bound=row, norm_bound_inf=float(np.max(row)),
                        flagged_products=nflag, hypotheses=hyp)


# ----------------------------------------------------------------------------
# Verifier methods (eca.verifier draft.1), mirroring sq0h.verifiers.linsolve.check
# ----------------------------------------------------------------------------

def check(A, b, x, method: str, *, eps_A: float = 0.0, eps_b: float = 0.0,
          claim: dict | None = None, R: np.ndarray | None = None, lu=None,
          safety: float = L.DEFAULT_SAFETY, fp_checked: bool = False) -> L.Established:
    """Establish a bound on candidate `x` for A x = b by `method` (one of METHODS).

    Same inputs and verdict rule as `linsolve.check`: `eps_A`, `eps_b` bound
    the data's distance from the reference problem (never taken from the
    producer of x); `R` is an approximate inverse carried in the evidence
    (approx-inverse route; digested, theta recomputed from R, so a wrong R can
    only make the route inapplicable); `lu` the producer's (lu, piv)
    (condition-estimate route, `needs: factorization`: its *validity* then
    depends on that evidence, D-exp-framework-04 amendment 1).
    `fp_checked=True` skips the start-up probes (H0): the caller then vouches
    that it ran them (`ba64.check_fp_mode()` and `check_eft()`) and that the
    mode has not changed since. Inputs are snapshotted at entry (H1, 0.2.0).
    """
    t0 = time.perf_counter_ns()
    ba64.check_fp_mode()      # 0.2.1 (V4): every call; fp_checked skips only the EFT probe
    if not fp_checked:
        check_eft()
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}")
    sense = "backward" if method == M_RG else "forward"
    try:
        A = ba64.exact_f64(A, "A")
        b = ba64.exact_f64(b, "b")
        x = ba64.exact_f64(x, "x")
        eps_A = ba64.exact_scalar(eps_A, "eps_A")
        eps_b = ba64.exact_scalar(eps_b, "eps_b")
    except ba64.Inapplicable as e:
        return L._finish(L._unknown(method, sense, f"input domain: {e}", t0), claim)
    if b.ndim != 1 or x.ndim != 1:
        return L._finish(L._unknown(method, sense, f"b and x must be vectors (b{b.shape} x{x.shape})", t0), claim)
    n = A.shape[0] if A.ndim == 2 else 0
    if A.ndim != 2 or A.shape[1] != n or b.shape[0] != n or x.shape[0] != n or n == 0:
        return L._finish(L._unknown(method, sense, f"shape mismatch A{A.shape} b{b.shape} x{x.shape}", t0), claim)
    if not L._finite(A, b, x) or not (math.isfinite(eps_A) and math.isfinite(eps_b)) or eps_A < 0 or eps_b < 0:
        return L._finish(L._unknown(method, sense, "non-finite or negative input (Rule 1.4)", t0), claim)

    Ac = np.ascontiguousarray(A)
    A = np.asfortranarray(A)
    evidence: dict[str, Any] = {"n": n, "eps_A_in": eps_A, "eps_b_in": eps_b}
    try:
        res = residual_dot2(A, b, x)
        r_bound = res.norm_bound_inf
        evidence.update({"residual_route": "dot2-eft, running-error bound (docs/residual-dot2.md Theorem D1)",
                         "r_hat_norm_inf": float(ba64.vec_norm_inf(res.rhat)),
                         "residual_err_max": float(np.max(res.err)),
                         "r_bound_inf": r_bound, "u_working": U, "u_residual_effective": RESIDUAL_U_EFFECTIVE,
                         "underflow_flagged_products": res.flagged_products,
                         "hypotheses": dict(res.hypotheses)})
        if method == M_RG:
            eta = ba64.backward_error_inf_up(A, b, x, r_bound)
            A_up = ba64.mat_norm_inf_up(A)
            bn = ba64.vec_norm_inf(b)
            ea = ba64.add_up(ba64.mul_up(eta, A_up), eps_A)
            eb = ba64.add_up(ba64.mul_up(eta, bn), eps_b)
            evidence.update({"eta_backward_rel": eta, "A_norm_inf_up": A_up, "b_norm_inf": bn})
            est = L.Established(method, "backward", "abs", "certified", eps_A=ea, eps_b=eb, evidence=evidence)
        elif method == M_AI:
            if R is None:
                R = np.linalg.inv(A)
                evidence["R_source"] = "verifier (numpy.linalg.inv)"
            else:
                evidence["R_source"] = "evidence"
            R = ba64.exact_f64(R, "R")
            if R.shape != A.shape or not L._finite(R):
                return L._finish(L._unknown(method, sense, "approximate inverse R is not finite n x n", t0, evidence), claim)
            evidence["R_digest_sha256"] = L.digest_f64(R)
            theta = ba64.theta_inf_up(Ac, np.asfortranarray(R))
            evidence["theta"] = theta
            N = ba64.inv_norm_bound_inf_up(Ac, R, theta=theta)
            evidence["inv_norm_bound_inf"] = N
            eps = ba64.solve_forward_bound_inf(N, r_bound, eps_A, eps_b, x)
            est = L.Established(method, "forward", "abs", "certified", eps=eps, evidence=evidence)
        else:  # M_CE, as linsolve's residual-condition-estimate
            from scipy.linalg import lapack, lu_factor
            if lu is None:
                lu_, piv = lu_factor(Ac, check_finite=False)
                evidence["factorization_source"] = "verifier (scipy.linalg.lu_factor)"
            else:
                lu_ = ba64.exact_f64(lu[0], "factorization")
                piv = lu[1]
                if lu_.shape != A.shape or not L._finite(lu_):
                    return L._finish(L._unknown(method, sense, "factorization is not finite n x n", t0, evidence), claim)
                evidence["factorization_source"] = "producer (needs: factorization)"
            anorm = float(np.max(np.sum(np.abs(A), axis=1)))  # RN; only scales the estimate
            rcond, info = lapack.dgecon(lu_, anorm, norm="I")
            if info != 0 or not (rcond > 0.0) or not math.isfinite(rcond):
                return L._finish(L._unknown(method, sense, f"dgecon rcond={rcond} info={info}", t0, evidence), claim)
            est_inv = 1.0 / (rcond * anorm)
            kappa_hat = est_inv * anorm   # same near-singularity refusal as linsolve 0.2.0
            if n * ba64.U64 * kappa_hat >= L.SINGULARITY_LIMIT:
                evidence["kappa_hat_inf"] = kappa_hat
                return L._finish(L._unknown(method, sense, f"numerically singular for the estimator: n u kappa_hat = "
                                            f"{n * ba64.U64 * kappa_hat:.3g} >= 2^-7", t0, evidence), claim)
            N = ba64.mul_up(est_inv, safety)
            evidence.update({"inv_norm_estimate_inf": est_inv, "safety_factor": safety,
                             "inv_norm_modelled_inf": N, "rcond_inf": float(rcond)})
            eps = ba64.solve_forward_bound_inf(N, r_bound, eps_A, eps_b, x)
            est = L.Established(method, "forward", "abs", "modelled", eps=eps, evidence=evidence)
    except ba64.Inapplicable as e:
        return L._finish(L._unknown(method, sense, f"inapplicable: {e}", t0, evidence), claim)
    except np.linalg.LinAlgError as e:
        return L._finish(L._unknown(method, sense, f"linear algebra: {e}", t0, evidence), claim)

    if not math.isfinite(est.eps if est.sense == "forward" else max(est.eps_A, est.eps_b)):
        est.kind, est.derivation = "unknown", "claimed"
        est.reason = "bound overflowed to +inf"
    try:
        ba64.check_fp_mode()      # 0.2.1: the mode must still be right after the computation
    except ba64.FPModeError as e:
        est = L._unknown(method, sense, f"FP mode changed during the check: {e}", t0, est.evidence)
    est.time_ns = time.perf_counter_ns() - t0
    L._verdict(est, claim)
    return est


def descriptor(cost_models: dict | None = None) -> dict:
    """The eca.verifier draft.1 descriptor of this verifier.

    `precision.u` is RESIDUAL_U_EFFECTIVE = 2^-106, with no `etype` (it is not
    a standard format). It is ORO's "as if computed in twice the working
    precision", u^2, which is what audit B4's residual-precision question is
    about. It is not a unit roundoff for a gamma_{n+1} model: the residual's
    rounding term is u |r_hat_i| plus, in the worst case, O(n^2 u^2) times
    || |b| + |A||x| ||, with a constant of order n^2 (at least n(n+1)/8 on a
    constructed row; review oro-source-check R1, dot2-proof F4). Every other
    quantity (theta, norms, the bound arithmetic) is binary64 BA64 with
    u = 2^-53. `advisory.precision_note` says both, because the draft has one
    precision field per check (friction, reported).
    Cost models are `claimed` upper bounds with conservative coefficients
    until measured ones replace them.
    """
    cm = cost_models or {}
    default = {
        M_RG: {"time_ns": {"terms": [{"coef": 2000, "pow": {"n": 2}}, {"coef": 5000000, "pow": {}}]},
               "kind": "upper", "provenance": "claimed"},
        M_AI: {"time_ns": {"terms": [{"coef": 200, "pow": {"n": 3}}, {"coef": 2000, "pow": {"n": 2}},
                                     {"coef": 5000000, "pow": {}}]},
               "kind": "upper", "provenance": "claimed"},
        M_CE: {"time_ns": {"terms": [{"coef": 2000, "pow": {"n": 2}}, {"coef": 5000000, "pow": {}}]},
               "kind": "upper", "provenance": "claimed"},
    }
    prec = {"u": RESIDUAL_U_EFFECTIVE}
    checks = [
        {"op": OP, "certifies": {"sense": "backward", "kind": "abs", "norm": "max", "gran": "tensor"},
         "derivation": "certified", "method": M_RG, "precision": dict(prec),
         "needs": ["inputs"], "cost_model": cm.get(M_RG, default[M_RG])},
        {"op": OP, "certifies": {"sense": "forward", "kind": "abs", "norm": "max", "gran": "tensor"},
         "derivation": "certified", "method": M_AI, "precision": dict(prec),
         "needs": ["inputs"], "cost_model": cm.get(M_AI, default[M_AI])},
        {"op": OP, "certifies": {"sense": "forward", "kind": "abs", "norm": "max", "gran": "tensor"},
         "derivation": "modelled", "method": M_CE, "precision": dict(prec),
         "needs": ["inputs", "factorization"], "cost_model": cm.get(M_CE, default[M_CE])},
    ]
    return {
        "contract": "eca.verifier",
        "version": dict(CONTRACT_VERSION),
        "id": VERIFIER_ID,
        "name": VERIFIER_NAME,
        "implementation": {"lineage": LINEAGE, "version": __version__,
                           "source": "implementation/harness/sq0h/verifiers/residual_dot2.py"},
        "trust_domain": "local",
        "checks": checks,
        "advisory": {
            "norm_note": "norm 'max' with sense 'backward' is read as the vector inf-norm and its induced matrix norm (max row sum)",
            "precision_note": "precision.u = 2^-106 = u^2 (u = 2^-53) is Ogita-Rump-Oishi's 'as if computed in "
                              "twice the working precision' for the residual (binary64 error-free transformations, "
                              "Dot2). It is not a unit roundoff for a gamma_{n+1} model: the residual's rounding term "
                              "is u|r_hat_i| plus, in the worst case, O(n^2 u^2)(|b_i| + sum_j |a_ij||x_j|), at least "
                              "n(n+1)/8 u^2 on a constructed row, about n/8 times what gamma_{n+1} with u = 2^-106 "
                              "would give. Theta, norms and all bound arithmetic are binary64 BA64 (u = 2^-53)",
            "residual_theorem": "implementation/harness/docs/residual-dot2.md, Theorem D1",
            "same_statement_as": dict(BINARY64_COUNTERPART),
            "independence_note": "lineage string is a label, not evidence of independence (D-ref-impl-01); shares "
                                 "host, interpreter, numpy and (condition-estimate route) LAPACK with sq0h linsolve "
                                 "and with LAPACK-based producers",
        },
    }


# ----------------------------------------------------------------------------
# Tightness against the binary64 route on public dev instances
# ----------------------------------------------------------------------------

def compare_dev(n: int = 8, set_def: dict | None = None, with_reference: bool = True) -> dict:
    """Ratio binary64 bound / dot2 bound on every instance of a public dev set
    at size n, for each statement, and pass rates of the producer's a priori
    model claims (as in sq0h.experiments.linsolve_mutation): forward
    2 n u kappa_inf ||x||, backward c = 2 n u. Uses only public dev workloads.

    The ratios are deterministic per instance; the median interval treats the
    dev instances as a sample from the generator's distribution (assumption,
    stated in the output). Pass rates carry Clopper-Pearson intervals.
    """
    from sq0h import stats
    from sq0h.workloads import linsys, sets

    set_def = set_def or sets.LINSYS_DEV_V1
    ba64.check_fp_mode()
    check_eft()
    rows = []
    for inst in sets.instances(set_def, n_filter=[n]):
        A, b = inst.A, inst.b
        xg = np.linalg.solve(A, b)
        row: dict[str, Any] = {"id": inst.id}
        r64 = ba64.residual_norm_bound_inf(np.asfortranarray(A), b, xg)
        rd2 = residual_dot2(A, b, xg)
        row["r_bound_b64"] = r64
        row["r_bound_dot2"] = rd2.norm_bound_inf
        row["r_hat_dot2"] = float(np.max(np.abs(rd2.rhat)))
        kappa = float(np.linalg.cond(A, np.inf))
        nA, nb = float(np.max(np.sum(np.abs(A), axis=1))), float(np.max(np.abs(b)))
        claims = {"forward": {"sense": "forward", "eps": 2 * n * U * kappa * float(np.max(np.abs(xg)))},
                  "backward": {"sense": "backward", "eps_A": 2 * n * U * nA, "eps_b": 2 * n * U * nb}}
        if with_reference:
            x_ref, info = linsys.reference_solution(A, b)
            row["reference_converged"] = bool(info["converged"])
            if info["converged"]:
                row["err_true"] = linsys.forward_error_inf(xg, x_ref)
            row["eta_true"] = linsys.backward_error_true_inf(A, b, xg)
        for m in METHODS:
            sense = "backward" if m == M_RG else "forward"
            e2 = check(A, b, xg, m, claim=claims[sense], fp_checked=True)
            e1 = L.check(A, b, xg, BINARY64_COUNTERPART[m], claim=claims[sense], fp_checked=True)
            key = {M_RG: "rg", M_AI: "ai", M_CE: "ce"}[m]
            if e1.kind == "unknown" or e2.kind == "unknown":
                row[f"{key}_ratio"] = None
            elif sense == "forward":
                row[f"{key}_ratio"] = e1.eps / e2.eps
                row[f"{key}_eps_dot2"] = e2.eps
                row[f"{key}_eps_b64"] = e1.eps
            else:
                row[f"{key}_ratio"] = e1.evidence["eta_backward_rel"] / e2.evidence["eta_backward_rel"]
                row[f"{key}_eta_dot2"] = e2.evidence["eta_backward_rel"]
                row[f"{key}_eta_b64"] = e1.evidence["eta_backward_rel"]
            row[f"{key}_pass_dot2"] = e2.verdict == "pass"
            row[f"{key}_pass_b64"] = e1.verdict == "pass"
            # model-claim truth, where the truth is known
            if with_reference:
                if sense == "forward" and "err_true" in row:
                    row[f"{key}_claim_true"] = row["err_true"] <= claims["forward"]["eps"]
                elif sense == "backward":
                    row[f"{key}_claim_true"] = row["eta_true"] <= 2 * n * U
        row["residual_ratio"] = r64 / rd2.norm_bound_inf
        rows.append(row)

    def ratio_summary(vals):
        v = [x for x in vals if x is not None]
        ci = stats.median_ci(v)
        return {"count": len(v), "min": min(v), "median": float(np.median(v)), "max": max(v),
                "median_ci95": None if ci is None else [ci.lo, ci.hi],
                "median_ci_assumption": "dev instances treated as i.i.d. draws from the generator's distribution"}

    out: dict[str, Any] = {"set": set_def["set"], "n": n, "instances": len(rows),
                           "ratio_definition": "binary64-route bound / dot2-route bound, same statement",
                           "residual_norm_bound": ratio_summary([r["residual_ratio"] for r in rows])}
    for key in ("rg", "ai", "ce"):
        out[f"{key}_bound"] = ratio_summary([r[f"{key}_ratio"] for r in rows])
        if with_reference:
            good = [r for r in rows if r.get(f"{key}_claim_true") is True]
            for route in ("dot2", "b64"):
                k = sum(1 for r in good if not r[f"{key}_pass_{route}"])
                if good:
                    ci = stats.proportion_ci(k, len(good))
                    out[f"{key}_falsealarm_{route}"] = {"k": k, "n": len(good), "rate": k / len(good),
                                                        "ci95_clopper_pearson": [ci.lo, ci.hi]}
    out["rows"] = rows
    return out


if __name__ == "__main__":   # pragma: no cover - command-line entry for the comparison
    import argparse
    import json

    ap = argparse.ArgumentParser(description="dot2 vs binary64 residual: tightness on public dev instances")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--rows", action="store_true", help="print per-instance rows")
    ap.add_argument("--no-reference", action="store_true", help="skip the mpmath reference (no false-alarm rates)")
    args = ap.parse_args()
    res = compare_dev(args.n, with_reference=not args.no_reference)
    if not args.rows:
        res.pop("rows")
    print(json.dumps(res, indent=1, default=float))
