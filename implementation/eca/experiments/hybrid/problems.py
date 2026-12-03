"""Linear systems with a prescribed condition number, and their
high-precision reference solutions, for the first hybrid.

These are this workstream's own *development* workloads. They are not the
Experimental framework's held-out workloads, which ref-impl never reads.

Construction (LAPACK dlatms mode 3 style): A = U diag(s) V^T with U, V Haar
random orthogonal (QR of a Gaussian matrix with the sign fix) and singular
values geometrically spaced from 1 down to 1/kappa. A is rounded to binary64
(`A_fl`); b = fl(A_fl x_true) with x_true ~ N(0, 1). The reference solution is
the exact solution of the *binary64* system A_fl x = b_fl, computed with
mpmath at enough digits that its own error is negligible, and stored as a
double-double pair (hi, lo) so that forward errors near binary64 roundoff can
still be measured.

Prototype limit: the singular values of A_fl differ from the prescribed ones
by about u * ||A||, so the true kappa_2(A_fl) is reported from an SVD, not
assumed [reasoned].
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

import numpy as np

CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cache")


@dataclass
class Problem:
    n: int
    kappa_target: float
    seed: int
    A: np.ndarray
    b: np.ndarray
    x_ref_hi: np.ndarray
    x_ref_lo: np.ndarray
    kappa2: float          # from an SVD of A_fl (binary64 LAPACK) [computed]
    kappa_inf: float       # ||A||_inf * ||A^-1||_inf, inverse from binary64 LAPACK [computed]

    def forward_error(self, x: np.ndarray, norm: str = "inf") -> float:
        """||x - x*|| / ||x*|| against the double-double reference."""
        d = (np.asarray(x, dtype=np.float64) - self.x_ref_hi) - self.x_ref_lo
        if norm == "inf":
            return float(np.max(np.abs(d)) / np.max(np.abs(self.x_ref_hi)))
        return float(np.linalg.norm(d) / np.linalg.norm(self.x_ref_hi))


def _haar(rng: np.random.Generator, n: int) -> np.ndarray:
    q, r = np.linalg.qr(rng.standard_normal((n, n)))
    return q * np.sign(np.diag(r))


def _mp_solve(A: np.ndarray, b: np.ndarray, dps: int) -> tuple[np.ndarray, np.ndarray]:
    import mpmath
    mpmath.mp.dps = dps
    n = A.shape[0]
    M = mpmath.matrix(n, n)
    for i in range(n):
        for j in range(n):
            M[i, j] = mpmath.mpf(float(A[i, j]))   # exact: every binary64 is an mpf
    v = mpmath.matrix([mpmath.mpf(float(t)) for t in b])
    x = mpmath.lu_solve(M, v)
    hi = np.array([float(x[i]) for i in range(n)])
    lo = np.array([float(x[i] - mpmath.mpf(hi[i])) for i in range(n)])
    return hi, lo


def make(n: int, kappa: float, seed: int, *, use_cache: bool = True, family: str = "general") -> Problem:
    """family 'general': A = U diag(s) V^T (U, V independent). family 'spd':
    A = Q diag(s) Q^T, symmetric positive definite, so every eigenvalue is
    positive: the class on which a physical closed-loop analog solver is
    expected to settle (friction F-A8 [unverified]; the emulator settles for
    any nonsingular matrix)."""
    if family not in ("general", "spd"):
        raise ValueError(family)
    tag = "" if family == "general" else "spd|"
    key = hashlib.sha256(f"v1|{tag}{n}|{kappa!r}|{seed}".encode()).hexdigest()[:16]
    path = os.path.join(CACHE, f"problem-{key}.npz")
    if use_cache and os.path.exists(path):
        z = np.load(path)
        return Problem(n, kappa, seed, z["A"], z["b"], z["hi"], z["lo"], float(z["k2"]), float(z["kinf"]))
    rng = np.random.default_rng([seed, n, int(round(np.log10(kappa) * 1000))] + ([7] if family == "spd" else []))
    U, V = _haar(rng, n), _haar(rng, n)
    s = kappa ** (-np.arange(n) / (n - 1))
    if family == "spd":
        A = (U * s) @ U.T
        A = (A + A.T) / 2            # exactly symmetric in binary64
    else:
        A = (U * s) @ V.T
    x_true = rng.standard_normal(n)
    b = A @ x_true
    dps = 40 + int(np.ceil(np.log10(max(kappa, 10.0))))
    hi, lo = _mp_solve(A, b, dps)
    sv = np.linalg.svd(A, compute_uv=False)
    k2 = float(sv[0] / sv[-1])
    kinf = float(np.max(np.sum(np.abs(A), axis=1)) * np.max(np.sum(np.abs(np.linalg.inv(A)), axis=1)))
    if use_cache:
        os.makedirs(CACHE, exist_ok=True)
        np.savez(path, A=A, b=b, hi=hi, lo=lo, k2=k2, kinf=kinf)
    return Problem(n, kappa, seed, A, b, hi, lo, k2, kinf)
