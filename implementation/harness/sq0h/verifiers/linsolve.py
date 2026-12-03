"""Linear-solve verifier against `eca.verifier` 1.0.0-draft.1, section 4.

Three methods, all in the infinity norm (vector max norm and its induced
matrix norm, the maximum row sum):

| method                        | statement                         | derivation | cost |
|-------------------------------|-----------------------------------|------------|------|
| `residual-rigal-gaches`       | backward abs: (eps_A, eps_b)       | certified  | O(n^2) |
| `residual-approx-inverse`     | forward abs, max, tensor           | certified  | O(n^3) |
| `residual-condition-estimate` | forward abs, max, tensor           | modelled   | O(n^2) given LU; O(n^3) if the verifier factors |

Every bound is computed in BA64 (`sq0h.ba64`, an independent implementation of
eca.spec.uncertainty section 7). The returned bound never relies on a claim by
the producer (eca.verifier section 1): the producer's claim is used only to
decide the verdict. If no useful bound can be established the result is kind
`unknown`, never a silent failure.

What the inputs mean (uncertainty Definition 1.2): `A`, `b` are the data the
engine used; `eps_A >= ||A - A*||_inf` and `eps_b >= ||b - b*||_inf` bound their
distance from the reference problem (0 for exact program inputs); `x` is the
candidate. These input bounds are inputs to the check, taken from the
program or from an upstream verifier, never from the producer of `x`.

Prototype limits:
- binary64 inputs only; the residual is computed in binary64 (u_r = 2^-53).
  A solve whose backward error is near 2^-53 cannot be certified much tighter
  than its rounding terms. Higher residual precision (double-double) would fix
  that; it is not built.
- the condition estimate calls LAPACK `dgecon` through scipy. Producers that
  also use LAPACK share that dependency, so the modelled route is not
  independent of them at the dependency level, whatever the lineage strings
  say. The certified routes are immune: a wrong `R` from LAPACK can only make
  theta >= 1 (inapplicable), never an unsound bound.
"""
from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from sq0h import LINEAGE, __version__, ba64

OP = "linalg.solve"
CONTRACT_VERSION = {"major": 1, "label": "draft.1"}
VERIFIER_NAME = "sq0h-linsolve-f64"
VERIFIER_ID = hashlib.sha256(b"sq0-harness-verifiers/" + VERIFIER_NAME.encode()).hexdigest()[:32]

METHODS = ("residual-rigal-gaches", "residual-approx-inverse", "residual-condition-estimate")

#: Default safety factor on the Hager-Higham estimate (method 3). The estimate
#: is a lower bound of ||A^-1|| in exact arithmetic and is usually within a
#: factor 3 (uncertainty section 6.3, citing Higham & Tisseur 2000); 10 leaves
#: margin. It is a modelling assumption, which is why the route is `modelled`.
DEFAULT_SAFETY = 10.0

#: The modelled route refuses when n * u * kappa_hat reaches this (version 0.2.0).
SINGULARITY_LIMIT = 2.0 ** -7

DERIVATION_RANK = {"claimed": 0, "modelled": 1, "measured": 2, "certified": 3}


@dataclass
class Established:
    """The bound this verifier established for one candidate."""
    method: str
    sense: str                      # 'forward' | 'backward'
    kind: str                       # 'abs' | 'unknown'
    derivation: str                 # 'certified' | 'modelled' | 'claimed'(unknown)
    norm: str = "max"
    gran: str = "tensor"
    eps: float | None = None        # forward: ||x - x*||_inf <= eps
    eps_A: float | None = None      # backward: x solves (A* + dA) x = b* + db
    eps_b: float | None = None      #   with ||dA||_inf <= eps_A, ||db||_inf <= eps_b
    verdict: str | None = None      # 'pass' | 'fail' | None (no claim given)
    reason: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)
    time_ns: int = 0

    def as_dict(self) -> dict:
        d = {k: getattr(self, k) for k in ("method", "sense", "kind", "derivation", "norm", "gran",
                                           "eps", "eps_A", "eps_b", "verdict", "reason", "evidence", "time_ns")}
        for k in ("eps", "eps_A", "eps_b"):
            if d[k] is not None:
                d[k + "_hex"] = float(d[k]).hex()
        return d


def digest_f64(M: np.ndarray) -> str:
    """SHA-256 of the binary64 entries, little-endian, row-major (C order).

    Threat model: detects accidental corruption of R in transit (bit flips,
    truncation). It does not authenticate R: whoever can replace R can
    recompute the digest. Soundness does not depend on R's authenticity,
    because theta is recomputed from R itself; only reproducibility of a
    verdict does.
    """
    a = np.ascontiguousarray(np.asarray(M, dtype="<f8"))
    h = hashlib.sha256()
    h.update(np.asarray(a.shape, dtype="<u8").tobytes())
    h.update(a.tobytes())
    return h.hexdigest()


def _finite(*arrs) -> bool:
    return all(np.all(np.isfinite(np.asarray(a, dtype=np.float64))) for a in arrs)


def _unknown(method: str, sense: str, reason: str, t0: int, evidence: dict | None = None) -> Established:
    return Established(method=method, sense=sense, kind="unknown", derivation="claimed",
                       reason=reason, evidence=evidence or {}, time_ns=time.perf_counter_ns() - t0)


def _claim_rational(v):
    """A claimed magnitude as an exact rational (no rounding)."""
    from fractions import Fraction
    if isinstance(v, bool):
        raise TypeError("bool is not a magnitude")
    if isinstance(v, Fraction):
        return v
    if isinstance(v, (int, np.integer)):
        return Fraction(int(v))
    if isinstance(v, float) or (isinstance(v, np.floating) and np.dtype(type(v)).itemsize <= 8):
        f = float(v)
        if not math.isfinite(f):
            raise ValueError("non-finite claim")
        return ba64.exact_fraction(f)
    if isinstance(v, np.floating):   # longdouble: exact via its integer ratio
        n, d = np.longdouble(v).as_integer_ratio()
        return Fraction(n, d)
    raise TypeError(f"{type(v).__name__}")


def _verdict(est: Established, claim: dict | None) -> None:
    """eca.verifier section 1: pass iff the established bound is at least as
    strong as the producer's claim; otherwise fail ("could not tell" included).

    "At least as strong" is read here as: same sense, same norm and
    granularity (no section 5 conversion is attempted), magnitudes no larger,
    and derivation rank no lower than the claim's. The derivation clause is
    this implementation's reading; the draft does not say (reported as
    friction).
    """
    if claim is None:
        est.verdict = None
        return
    if est.kind == "unknown":
        est.verdict = "fail"
        est.reason = (est.reason + "; " if est.reason else "") + "no bound established: could not tell"
        return
    c_sense = claim.get("sense", "forward")
    c_norm = claim.get("norm", "max")
    c_gran = claim.get("gran", "tensor")
    c_deriv = claim.get("derivation", "claimed")
    if c_sense != est.sense or c_norm != est.norm or c_gran != est.gran or claim.get("kind", "abs") != "abs":
        est.verdict = "fail"
        est.reason = f"claim form ({c_sense}, {claim.get('kind', 'abs')}, {c_norm}, {c_gran}) not comparable with established ({est.sense}, abs, {est.norm}, {est.gran})"
        return
    if DERIVATION_RANK.get(c_deriv, 0) > DERIVATION_RANK[est.derivation]:
        est.verdict = "fail"
        est.reason = f"claim derivation {c_deriv} stronger than established {est.derivation}"
        return
    # 0.2.1 (review verify-0.2.0 V2): compare exactly, as rationals. float(claim)
    # could round a claim (a big int, a Fraction, a longdouble) and flip a verdict.
    try:
        if est.sense == "forward":
            ok = ba64.exact_fraction(est.eps) <= _claim_rational(claim["eps"])
        else:
            ok = (ba64.exact_fraction(est.eps_A) <= _claim_rational(claim["eps_A"]) and
                  ba64.exact_fraction(est.eps_b) <= _claim_rational(claim["eps_b"]))
    except (TypeError, ValueError, KeyError) as e:
        est.verdict = "fail"
        est.reason = f"claim magnitude not a finite real number: {e}"
        return
    est.verdict = "pass" if ok else "fail"
    if not ok:
        est.reason = "established bound looser than the claim"


def check(A, b, x, method: str, *, eps_A: float = 0.0, eps_b: float = 0.0,
          claim: dict | None = None, R: np.ndarray | None = None, lu=None,
          safety: float = DEFAULT_SAFETY, fp_checked: bool = False) -> Established:
    """Establish a bound on candidate `x` for A x = b by `method`.

    `R`: approximate inverse carried in the evidence (method 2). If absent the
    verifier computes one and returns its digest, so that another checker can
    reproduce the verdict with the same R (uncertainty section 6.3).
    `lu`: (lu, piv) from the producer's factorization (method 3, `needs:
    factorization`). If absent the verifier factors A itself (O(n^3)).
    """
    t0 = time.perf_counter_ns()
    # 0.2.1 (review verify-0.2.0 V4): the FP mode is probed on EVERY call, and
    # again before a bound is returned. A mode change after a driver's single
    # start-up probe would otherwise go unseen. `fp_checked` is kept for
    # compatibility and no longer skips this probe.
    ba64.check_fp_mode()
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}")
    sense = "backward" if method == "residual-rigal-gaches" else "forward"
    # Input domain (0.2.0): binary64 data only, snapshotted at entry. Inputs that
    # do not convert exactly would make the bound a statement about another problem.
    try:
        A = ba64.exact_f64(A, "A")
        b = ba64.exact_f64(b, "b")
        x = ba64.exact_f64(x, "x")
        eps_A = ba64.exact_scalar(eps_A, "eps_A")
        eps_b = ba64.exact_scalar(eps_b, "eps_b")
    except ba64.Inapplicable as e:
        return _finish(_unknown(method, sense, f"input domain: {e}", t0), claim)
    if b.ndim != 1 or x.ndim != 1:
        return _finish(_unknown(method, sense, f"b and x must be vectors (b{b.shape} x{x.shape})", t0), claim)
    n = A.shape[0] if A.ndim == 2 else -1
    if A.ndim != 2 or A.shape[1] != n or b.shape[0] != n or x.shape[0] != n or n == 0:
        est = _unknown(method, sense, f"shape mismatch A{A.shape} b{b.shape} x{x.shape}", t0)
        _verdict(est, claim)
        return est
    if not _finite(A, b, x) or not (math.isfinite(eps_A) and math.isfinite(eps_b)) or eps_A < 0 or eps_b < 0:
        est = _unknown(method, sense, "non-finite or negative input (Rule 1.4)", t0)
        _verdict(est, claim)
        return est

    # Layout only (version 0.1.1): the canonical-order sums walk columns, so a
    # column-major copy makes them contiguous. The arithmetic and its order are
    # unchanged, so every bit is the same (test_layout_bit_identity).
    Ac = np.ascontiguousarray(A)
    A = np.asfortranarray(A)
    try:
        rhat = ba64.residual_rn(A, b, x)
        r_bound = ba64.residual_norm_bound_inf(A, b, x, rhat=rhat)
        evidence: dict[str, Any] = {"n": n, "r_hat_norm_inf": float(ba64.vec_norm_inf(rhat)),
                                    "r_bound_inf": r_bound, "u_r": ba64.U64,
                                    "eps_A_in": eps_A, "eps_b_in": eps_b}
        if method == "residual-rigal-gaches":
            eta = ba64.backward_error_inf_up(A, b, x, r_bound)
            A_up = ba64.mat_norm_inf_up(A)
            bn = ba64.vec_norm_inf(b)
            ea = ba64.add_up(ba64.mul_up(eta, A_up), eps_A)
            eb = ba64.add_up(ba64.mul_up(eta, bn), eps_b)
            evidence.update({"eta_backward_rel": eta, "A_norm_inf_up": A_up, "b_norm_inf": bn})
            est = Established(method, "backward", "abs", "certified", eps_A=ea, eps_b=eb, evidence=evidence)
        elif method == "residual-approx-inverse":
            if R is None:
                R = np.linalg.inv(A)
                evidence["R_source"] = "verifier (numpy.linalg.inv)"
            else:
                evidence["R_source"] = "evidence"
            R = ba64.exact_f64(R, "R")
            if R.shape != A.shape or not _finite(R):
                return _finish(_unknown(method, sense, "approximate inverse R is not finite n x n", t0, evidence), claim)
            evidence["R_digest_sha256"] = digest_f64(R)
            theta = ba64.theta_inf_up(Ac, np.asfortranarray(R))
            evidence["theta"] = theta
            N = ba64.inv_norm_bound_inf_up(Ac, R, theta=theta)
            evidence["inv_norm_bound_inf"] = N
            eps = ba64.solve_forward_bound_inf(N, r_bound, eps_A, eps_b, x)
            est = Established(method, "forward", "abs", "certified", eps=eps, evidence=evidence)
        else:  # residual-condition-estimate
            from scipy.linalg import lapack
            from scipy.linalg import lu_factor
            if lu is None:
                lu_, piv = lu_factor(Ac, check_finite=False)
                evidence["factorization_source"] = "verifier (scipy.linalg.lu_factor)"
            else:
                lu_ = ba64.exact_f64(lu[0], "factorization")
                piv = lu[1]
                if lu_.shape != A.shape or not _finite(lu_):
                    return _finish(_unknown(method, sense, "factorization is not finite n x n", t0, evidence), claim)
                evidence["factorization_source"] = "producer (needs: factorization)"
            anorm = float(np.max(np.sum(np.abs(A), axis=1)))  # RN; only scales the estimate
            rcond, info = lapack.dgecon(lu_, anorm, norm="I")
            if info != 0 or not (rcond > 0.0) or not math.isfinite(rcond):
                return _finish(_unknown(method, sense, f"dgecon rcond={rcond} info={info}", t0, evidence), claim)
            est_inv = 1.0 / (rcond * anorm)
            # 0.2.0: refuse near numerical singularity. The estimate models ||A^-1||
            # through the computed factors; once n u kappa_hat is not small, those
            # factors need not be the exact factors of any nearby nonsingular matrix
            # and the model has no basis (review dot2-adversarial F3: every miss of
            # the modelled routes had rcond < 1e-13). Threshold: n u kappa_hat < 2^-7.
            kappa_hat = est_inv * anorm
            if n * ba64.U64 * kappa_hat >= SINGULARITY_LIMIT:
                evidence["kappa_hat_inf"] = kappa_hat
                return _finish(_unknown(method, sense, f"numerically singular for the estimator: n u kappa_hat = "
                                        f"{n * ba64.U64 * kappa_hat:.3g} >= 2^-7", t0, evidence), claim)
            N = ba64.mul_up(est_inv, safety)
            evidence.update({"inv_norm_estimate_inf": est_inv, "safety_factor": safety,
                             "inv_norm_modelled_inf": N, "rcond_inf": float(rcond)})
            eps = ba64.solve_forward_bound_inf(N, r_bound, eps_A, eps_b, x)
            est = Established(method, "forward", "abs", "modelled", eps=eps, evidence=evidence)
    except ba64.Inapplicable as e:
        return _finish(_unknown(method, sense, f"inapplicable: {e}", t0, locals().get("evidence")), claim)
    except np.linalg.LinAlgError as e:
        return _finish(_unknown(method, sense, f"linear algebra: {e}", t0, locals().get("evidence")), claim)

    if not math.isfinite(est.eps if est.sense == "forward" else max(est.eps_A, est.eps_b)):
        est.kind, est.derivation = "unknown", "claimed"
        est.reason = "bound overflowed to +inf"
    try:
        ba64.check_fp_mode()          # 0.2.1: the mode must still be right after the computation
    except ba64.FPModeError as e:
        est = _unknown(method, sense, f"FP mode changed during the check: {e}", t0, est.evidence)
    est.time_ns = time.perf_counter_ns() - t0
    _verdict(est, claim)
    return est


def _finish(est: Established, claim: dict | None) -> Established:
    _verdict(est, claim)
    return est


def descriptor(cost_models: dict | None = None) -> dict:
    """The eca.verifier draft.1 descriptor of this verifier.

    `cost_models` maps method -> cost_model; without it the cost models are
    `claimed` operation-count upper bounds in ns with conservative
    coefficients, to be replaced by measured ones (provenance `measured`,
    evidence = measurement-log IDs) once the runner has measured them.
    """
    cm = cost_models or {}
    default = {
        "residual-rigal-gaches": {"time_ns": {"terms": [{"coef": 200, "pow": {"n": 2}}, {"coef": 2000000, "pow": {}}]},
                                  "kind": "upper", "provenance": "claimed"},
        "residual-approx-inverse": {"time_ns": {"terms": [{"coef": 200, "pow": {"n": 3}}, {"coef": 2000000, "pow": {}}]},
                                    "kind": "upper", "provenance": "claimed"},
        "residual-condition-estimate": {"time_ns": {"terms": [{"coef": 200, "pow": {"n": 2}}, {"coef": 2000000, "pow": {}}]},
                                        "kind": "upper", "provenance": "claimed"},
    }
    prec = {"etype": "f64", "u": ba64.U64}
    checks = [
        {"op": OP, "certifies": {"sense": "backward", "kind": "abs", "norm": "max", "gran": "tensor"},
         "derivation": "certified", "method": "residual-rigal-gaches", "precision": prec,
         "needs": ["inputs"], "cost_model": cm.get("residual-rigal-gaches", default["residual-rigal-gaches"])},
        {"op": OP, "certifies": {"sense": "forward", "kind": "abs", "norm": "max", "gran": "tensor"},
         "derivation": "certified", "method": "residual-approx-inverse", "precision": prec,
         "needs": ["inputs"], "cost_model": cm.get("residual-approx-inverse", default["residual-approx-inverse"])},
        {"op": OP, "certifies": {"sense": "forward", "kind": "abs", "norm": "max", "gran": "tensor"},
         "derivation": "modelled", "method": "residual-condition-estimate", "precision": prec,
         "needs": ["inputs", "factorization"],
         "cost_model": cm.get("residual-condition-estimate", default["residual-condition-estimate"])},
    ]
    return {
        "contract": "eca.verifier",
        "version": dict(CONTRACT_VERSION),
        "id": VERIFIER_ID,
        "name": VERIFIER_NAME,
        "implementation": {"lineage": LINEAGE, "version": __version__,
                           "source": "implementation/harness/sq0h/verifiers/linsolve.py"},
        "trust_domain": "local",
        "checks": checks,
        "advisory": {
            "norm_note": "norm 'max' with sense 'backward' is read as the vector inf-norm and its induced matrix norm (max row sum)",
            "delta_defect": "see evidence/measurement-log/exp-framework.jsonl, mutation campaign records",
        },
    }
