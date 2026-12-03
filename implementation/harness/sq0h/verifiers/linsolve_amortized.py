"""Amortized certified forward check: k solutions of one matrix, the O(n^3) part shared.

Statement (per column, unchanged from `residual-approx-inverse` in
`sq0h.verifiers.linsolve`): for each column c of the candidate X_hat,

    ||x_hat_c - x*_c||_inf <= eps_c,   x*_c = A*^-1 b*_c,

sense `forward`, kind `abs`, norm `max`, granularity `tensor`, derivation
`certified` (eca.spec.uncertainty Theorem 6.1 with ||A^-1||_inf <= ||R|| / (1 - theta),
every bound computed in BA64). One statement per column; the k statements are
established together, not as one joint statement about the matrix X_hat (they
are, in fact, simultaneously true whenever each is, since none is
probabilistic).

What is shared, and why sharing is exact [reasoned]. theta >= ||I - R A||_inf,
||R||_inf and N = ||R|| / (1 - theta) depend on (A, R) only, never on b_c or
x_hat_c. Computing them once and using them for every column is therefore the
same arithmetic, in the same canonical order, as k separate calls of
`linsolve.check(A, b_c, x_c, 'residual-approx-inverse', R=R)`. Each column's
bound is bit-identical to the separate call's [computed:
tests/test_linsolve_amortized.py]. What stays per column: the RN residual
fl(b_c - A x_c), its BA64 bound (uncertainty section 6.3) and Theorem 6.1.

Cost model, operation counts (method cost; vehicle costs are separate):

| part                            | per call      | notes |
|---------------------------------|---------------|-------|
| R (only if not carried)         | ~2 n^3 flops  | LAPACK getrf + getri through numpy; RN |
| theta (enclosure of I - R A)    | n^3 products, each rounded up and down, 2 n^3 directed adds | once |
| ||R||_inf, 1/(1 - theta)        | O(n^2)        | once |
| residual fl(b_c - A x_c)        | n^2 mul + n^2 add (RN) | per column |
| residual bound                  | n^2 up-mul + n^2 up-add, O(n) scalars | per column |
| Theorem 6.1                     | O(n)          | per column |

    T(n, k) = c3 n^3 + k (c2 n^2 + c1 n),
    per column  T / k = c2 n^2 + c3 n^3 / k  ->  O(n^2) once k >= n.

Against k separate checks, k (c3 n^3 + c2 n^2): the saving is (k - 1) c3 n^3.
The same applies to refinement iterates x^(0), x^(1), ... of one A (VI-O2):
pass them as the columns of X with B repeated.

Vehicle (prototype limit): Python + numpy, as `linsolve`. The canonical-order
sums loop over n in Python with n x k (residual) or n x n (theta) vector
operations, so the Python overhead is O(n) per call, not O(n k): the batch
also amortizes the interpreter. That is a vehicle saving, not a method
saving; timings in docs/amortized-and-probabilistic.md say which is which.

Assurance (D-exp-framework-04 amendment 1) [reasoned]:
- R carried in the evidence: soundness does not depend on R (theta is
  recomputed rigorously); applicability does (a bad R gives theta >= 1, and
  then every column is `unknown`, a denial-of-verification path).
- Sharing makes the k columns' bounds common-mode with respect to verifier
  defects and faults in the shared part: a wrong theta or N spoils all k at
  once. For delta_defect accounting the k verdicts of one batch count as one
  verifier execution, not k independent ones.

What is free: the batch size k, the column order (columns do not interact),
the eps_b per column, and whether R is carried. What is fixed: the method,
its arithmetic and its order, which are linsolve's.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from sq0h import ba64
from sq0h.verifiers.linsolve import Established, _finite, _verdict, digest_f64

METHOD = "residual-approx-inverse"


@dataclass
class ManyResult:
    """The k per-column statements, plus what they share."""
    columns: list[Established]
    shared: dict[str, Any] = field(default_factory=dict)
    R: np.ndarray | None = None          # the R every column used (None if none was used)
    time_ns: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"columns": [c.as_dict() for c in self.columns], "shared": dict(self.shared),
                "time_ns": dict(self.time_ns)}


def residual_bounds_many(Af: np.ndarray, B: np.ndarray, X: np.ndarray, u_r: float = ba64.U64):
    """Per column c: (||fl(b_c - A x_c)||_inf, BA64 upper bound of ||b_c - A x_c||_inf).

    The same operations, in the same order, as `ba64.residual_rn` and
    `ba64.residual_norm_bound_inf` applied to each column: every elementwise
    operation acts on independent sums (one per row and column), each sum in
    canonical order j = 0..n-1, multiply then add, no FMA. Only the batching
    across columns differs, so every bit is the same [computed:
    test_linsolve_amortized.py::test_residual_helper_bit_identical].
    """
    A = np.asarray(Af, dtype=np.float64)
    n = A.shape[1]
    # r_hat = fl(B - A X), RN, dot product first
    acc = np.multiply(A[:, 0:1], X[0:1, :])
    for j in range(1, n):
        acc = np.add(acc, np.multiply(A[:, j:j + 1], X[j:j + 1, :]))
    rhat = np.subtract(B, acc)
    rn = np.max(np.abs(rhat), axis=0) if rhat.shape[0] else np.zeros(rhat.shape[1])
    # gamma_{n+1} || |b| + |A||x| || + (n+1) eta (1 + gamma_{n+1})
    absA = np.abs(A)
    absX = np.abs(X)
    acc = ba64.vmul_up(absA[:, 0:1], absX[0:1, :])
    for j in range(1, n):
        acc = ba64.vadd_up(acc, ba64.vmul_up(absA[:, j:j + 1], absX[j:j + 1, :]))
    s = ba64.vadd_up(np.abs(B), acc)
    Ns = np.max(s, axis=0)
    g = ba64.gamma_up(n + 1, u_r)
    term_c = ba64.mul_up(ba64.mul_up(float(n + 1), ba64.ETA64), ba64.add_up(1.0, g))
    out_rn, out_rb = [], []
    for c in range(X.shape[1]):
        rnc = float(rn[c])
        term_b = ba64.mul_up(g, float(Ns[c]))
        out_rn.append(rnc)
        out_rb.append(ba64.add_up(ba64.add_up(rnc, term_b), term_c))
    return out_rn, out_rb


def _unknown_col(reason: str, evidence: dict | None = None) -> Established:
    return Established(method=METHOD, sense="forward", kind="unknown", derivation="claimed",
                       reason=reason, evidence=dict(evidence or {}))


def _per_column(v, k: int, name: str):
    """None -> 0.0 for every column; a scalar -> broadcast; a sequence -> one per column."""
    if v is None:
        return [0.0] * k
    if np.ndim(v) == 0:
        return [ba64.exact_scalar(v, name)] * k
    seq = list(v)
    if len(seq) != k:
        raise ba64.Inapplicable(f"{name}: {len(seq)} values for {k} columns")
    return [ba64.exact_scalar(s, f"{name}[{i}]") for i, s in enumerate(seq)]


def _claims(claims, k: int) -> list:
    if claims is None or isinstance(claims, dict):
        return [claims] * k
    claims = list(claims)
    if len(claims) != k:
        raise ValueError(f"{len(claims)} claims for {k} columns")
    return claims


def check_many(A, B, X, R=None, eps_A=0.0, eps_b=None, *, claims=None,
               fp_checked: bool = False) -> ManyResult:
    """Certified forward bounds for the k columns of X (B the k right-hand sides).

    `R`: approximate inverse carried in the evidence; if None the verifier
    computes one (numpy.linalg.inv, as linsolve does) and returns it in
    `ManyResult.R` with its digest, so that a separate check can reproduce each
    column's verdict. `eps_A`: one bound for the matrix. `eps_b`: None (0 for
    every column), a scalar, or one bound per column. `claims`: None, one
    claim dict for every column, or one per column (linsolve's claim form).

    B and X may be 1-D (k = 1). Per-column problems (a non-finite column, a
    negative eps_b) make that column `unknown`; problems with A, R or theta
    make every column `unknown`.
    """
    t0 = time.perf_counter_ns()
    if not fp_checked:
        ba64.check_fp_mode()
    k_guess = (np.shape(B)[1] if np.ndim(B) == 2 else 1) if np.ndim(B) in (1, 2) else 0

    def finish(cols: list[Established], shared: dict, Rused=None, times=None) -> ManyResult:
        total = time.perf_counter_ns() - t0
        clist = _claims(claims, len(cols))
        for c, est in enumerate(cols):
            # amortized: each column is charged an equal share of the whole call
            if not est.time_ns:
                est.time_ns = total // max(len(cols), 1)
            _verdict(est, clist[c])
        tm = dict(times or {})
        tm["total_ns"] = total
        return ManyResult(columns=cols, shared=shared, R=Rused, time_ns=tm)

    def all_unknown(reason: str, k: int, evidence: dict | None = None, shared: dict | None = None) -> ManyResult:
        return finish([_unknown_col(reason, evidence) for _ in range(k)], dict(shared or {}))

    # Input domain (as linsolve 0.2.0): binary64 data only, snapshotted at entry.
    try:
        A = ba64.exact_f64(A, "A")
        B = ba64.exact_f64(B, "B")
        X = ba64.exact_f64(X, "X")
        eps_A = ba64.exact_scalar(eps_A, "eps_A")
    except ba64.Inapplicable as e:
        return all_unknown(f"input domain: {e}", k_guess)
    if B.ndim == 1:
        B = B[:, None]
    if X.ndim == 1:
        X = X[:, None]
    if B.ndim != 2 or X.ndim != 2 or B.shape != X.shape:
        return all_unknown(f"B and X must be n x k of one shape (B{B.shape} X{X.shape})", k_guess)
    k = X.shape[1]
    try:
        eps_bs = _per_column(eps_b, k, "eps_b")
    except ba64.Inapplicable as e:
        return all_unknown(f"input domain: {e}", k)
    n = A.shape[0] if A.ndim == 2 else -1
    if A.ndim != 2 or A.shape[1] != n or B.shape[0] != n or n == 0:
        return all_unknown(f"shape mismatch A{A.shape} B{B.shape} X{X.shape}", k)
    if not _finite(A) or not math.isfinite(eps_A) or eps_A < 0:
        return all_unknown("non-finite or negative input (Rule 1.4)", k)
    if k == 0:
        return finish([], {"n": n, "k": 0})

    good = [c for c in range(k) if _finite(B[:, c], X[:, c]) and math.isfinite(eps_bs[c]) and eps_bs[c] >= 0]
    cols: list[Established | None] = [None] * k
    for c in range(k):
        if c not in good:
            cols[c] = _unknown_col("non-finite or negative input (Rule 1.4)")

    Ac = np.ascontiguousarray(A)
    Af = np.asfortranarray(A)
    t1 = time.perf_counter_ns()
    if good:
        Bg = np.ascontiguousarray(B[:, good])
        Xg = np.ascontiguousarray(X[:, good])
        rn, rb = residual_bounds_many(Af, Bg, Xg)
    else:
        rn, rb = [], []
    t2 = time.perf_counter_ns()
    evid: dict[int, dict] = {}
    for i, c in enumerate(good):
        evid[c] = {"n": n, "r_hat_norm_inf": rn[i], "r_bound_inf": rb[i], "u_r": ba64.U64,
                   "eps_A_in": eps_A, "eps_b_in": eps_bs[c]}

    shared: dict[str, Any] = {"n": n, "k": k}
    Rused = None
    try:
        if R is None:
            R = np.linalg.inv(Af)
            shared["R_source"] = "verifier (numpy.linalg.inv)"
        else:
            shared["R_source"] = "evidence"
        R = ba64.exact_f64(R, "R")
        if R.shape != A.shape or not _finite(R):
            reason = "approximate inverse R is not finite n x n"
            for c in good:
                e = dict(evid[c]); e.update(shared)
                cols[c] = _unknown_col(reason, e)
            return finish(cols, shared)
        Rused = R
        shared["R_digest_sha256"] = digest_f64(R)
        theta = ba64.theta_inf_up(Ac, np.asfortranarray(R))
        shared["theta"] = theta
        N = ba64.inv_norm_bound_inf_up(Ac, R, theta=theta)
        shared["inv_norm_bound_inf"] = N
    except ba64.Inapplicable as e:
        for c in good:
            ev = dict(evid[c]); ev.update(shared)
            cols[c] = _unknown_col(f"inapplicable: {e}", ev)
        return finish(cols, shared, Rused)
    except np.linalg.LinAlgError as e:
        for c in good:
            ev = dict(evid[c]); ev.update(shared)
            cols[c] = _unknown_col(f"linear algebra: {e}", ev)
        return finish(cols, shared, Rused)
    t3 = time.perf_counter_ns()

    for c in good:
        ev = dict(evid[c])
        ev.update({kk: shared[kk] for kk in ("R_source", "R_digest_sha256", "theta", "inv_norm_bound_inf")})
        ev["batch"] = {"k": k, "column": c, "shared": ["R", "theta", "inv_norm_bound_inf"]}
        try:
            eps = ba64.solve_forward_bound_inf(N, ev["r_bound_inf"], eps_A, eps_bs[c], X[:, c])
        except ba64.Inapplicable as e:
            cols[c] = _unknown_col(f"inapplicable: {e}", ev)
            continue
        est = Established(METHOD, "forward", "abs", "certified", eps=eps, evidence=ev)
        if not math.isfinite(est.eps):
            est.kind, est.derivation = "unknown", "claimed"
            est.reason = "bound overflowed to +inf"
        cols[c] = est
    t4 = time.perf_counter_ns()
    times = {"columns_residual_ns": t2 - t1, "shared_ns": t3 - t2, "columns_bound_ns": t4 - t3}
    return finish(cols, shared, Rused, times)
