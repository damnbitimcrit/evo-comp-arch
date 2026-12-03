"""Linear-system workload generator: structure classes x condition numbers.

Every instance is reproducible from (generator version, set seed, instance
id). The instance seed is a hash of the set seed and the instance id, so an
instance does not depend on which other instances were generated or in what
order.

Structure classes (Higham, "Accuracy and Stability", ch. 28, motivates most
of them; LAPACK's dlatms modes are the model for the SVD classes):

| class            | construction                                                   | kappa_2 |
|------------------|----------------------------------------------------------------|---------|
| gaussian         | i.i.d. N(0,1) entries                                          | uncontrolled (~n) |
| svd-geometric    | U diag(s) V^T, Haar U, V; s geometric from 1 to 1/kappa        | prescribed |
| svd-one-small    | as above, s = (1, ..., 1, 1/kappa)                             | prescribed |
| svd-one-large    | as above, s = (1, 1/kappa, ..., 1/kappa)                       | prescribed |
| spd              | Q diag(s) Q^T, s geometric                                     | prescribed |
| diag-dominant    | N(0,1) off-diagonal, diagonal = row abs-sum + |N(0,1)| + 1     | small |
| badly-scaled     | D1 G D2, G gaussian, log10 of D entries uniform in [-s, s]     | ~10^(4s) |
| triangular       | upper triangular, N(0,1) entries, unit-modulus diagonal signs  | typically exponential in n |

Right-hand sides: b = A x0 with x0 ~ N(0,1)^n, evaluated in binary64. The
reference solution of the stored problem is x* = A^-1 b in exact arithmetic;
it is not x0 (b was rounded). `reference_solution` computes x* to about 30
significant digits when kappa * 2^-53 is well below 1.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass

import numpy as np

GENERATOR = "sq0h.workloads.linsys"
GENERATOR_VERSION = "1"

CLASSES = ("gaussian", "svd-geometric", "svd-one-small", "svd-one-large", "spd",
           "diag-dominant", "badly-scaled", "triangular")
PRESCRIBED_KAPPA = {"svd-geometric", "svd-one-small", "svd-one-large", "spd"}


@dataclass
class Instance:
    id: str
    cls: str
    n: int
    kappa: float | None          # prescribed kappa_2, if the class prescribes one
    A: np.ndarray
    b: np.ndarray
    x0: np.ndarray
    seed_hex: str

    def meta(self) -> dict:
        return {"id": self.id, "class": self.cls, "n": self.n, "kappa_prescribed": self.kappa,
                "seed_sha256_prefix": self.seed_hex[:16], "generator": GENERATOR,
                "generator_version": GENERATOR_VERSION}


def instance_id(set_name: str, cls: str, n: int, kappa: float | None, i: int, scale: float | None = None) -> str:
    k = "none" if kappa is None else f"{kappa:.6g}"
    s = "" if scale is None else f"/scale={scale:g}"
    return f"linsys/{set_name}/{cls}/n={n}/kappa={k}{s}/i={i}"


def _instance_seed(set_seed: bytes, iid: str) -> tuple[np.random.SeedSequence, str]:
    h = hashlib.sha256(b"sq0h-linsys-instance/v1\x00" + set_seed + b"\x00" + iid.encode()).digest()
    return np.random.SeedSequence(int.from_bytes(h[:16], "little")), h.hex()


def _haar(n: int, rng: np.random.Generator) -> np.ndarray:
    Z = rng.standard_normal((n, n))
    Q, R = np.linalg.qr(Z)
    return Q * np.sign(np.diag(R))


def _geometric(n: int, kappa: float) -> np.ndarray:
    if n == 1:
        return np.ones(1)
    return kappa ** (-np.arange(n) / (n - 1))


def make(set_name: str, set_seed: bytes, cls: str, n: int, kappa: float | None = None, i: int = 0,
         scale: float | None = None) -> Instance:
    if cls not in CLASSES:
        raise ValueError(f"unknown class {cls!r}")
    if cls in PRESCRIBED_KAPPA and (kappa is None or kappa < 1):
        raise ValueError(f"class {cls} needs kappa >= 1")
    if cls not in PRESCRIBED_KAPPA:
        kappa = None
    if cls == "badly-scaled" and scale is None:
        scale = 3.0
    if cls != "badly-scaled":
        scale = None
    iid = instance_id(set_name, cls, n, kappa, i, scale)
    ss, hx = _instance_seed(set_seed, iid)
    rng = np.random.default_rng(ss)
    if cls == "gaussian":
        A = rng.standard_normal((n, n))
    elif cls in ("svd-geometric", "svd-one-small", "svd-one-large"):
        U, V = _haar(n, rng), _haar(n, rng)
        if cls == "svd-geometric":
            s = _geometric(n, kappa)
        elif cls == "svd-one-small":
            s = np.ones(n)
            s[-1] = 1.0 / kappa
        else:
            s = np.full(n, 1.0 / kappa)
            s[0] = 1.0
        A = (U * s) @ V.T
    elif cls == "spd":
        Q = _haar(n, rng)
        s = _geometric(n, kappa)
        A = (Q * s) @ Q.T
        A = (A + A.T) / 2
    elif cls == "diag-dominant":
        A = rng.standard_normal((n, n))
        np.fill_diagonal(A, 0.0)
        d = np.abs(A).sum(axis=1) + np.abs(rng.standard_normal(n)) + 1.0
        A[np.arange(n), np.arange(n)] = d * rng.choice([-1.0, 1.0], size=n)
    elif cls == "badly-scaled":
        G = rng.standard_normal((n, n))
        d1 = 10.0 ** rng.uniform(-scale, scale, n)
        d2 = 10.0 ** rng.uniform(-scale, scale, n)
        A = (d1[:, None] * G) * d2[None, :]
    elif cls == "triangular":
        A = np.triu(rng.standard_normal((n, n)))
        A[np.arange(n), np.arange(n)] = rng.choice([-1.0, 1.0], size=n)
    x0 = rng.standard_normal(n)
    b = A @ x0
    return Instance(iid, cls, n, kappa, np.ascontiguousarray(A), b, x0, hx)


def reference_solution(A: np.ndarray, b: np.ndarray, dps: int = 40, tol_digits: int = 30, max_iter: int = 60):
    """x* = A^-1 b of the stored binary64 problem, by mixed-precision refinement:
    residuals in mpmath at `dps` digits, corrections from a binary64 LU.

    Returns (x_ref as a list of mpmath numbers, info). info['rel_correction'] is the last
    correction's relative size: a modelled estimate of the reference's own
    relative error (converges at rate ~ kappa * 2^-53 per step). If it does not
    reach 10^-tol_digits, info['converged'] is False and the caller must not
    use x_ref to judge bounds tighter than info['rel_correction'] * ||x||.
    """
    import mpmath
    from scipy.linalg import lu_factor, lu_solve

    n = A.shape[0]
    mpmath.mp.dps = dps
    Am = [[mpmath.mpf(float(v)) for v in row] for row in A]
    bm = [mpmath.mpf(float(v)) for v in b]
    lu = lu_factor(A)
    x = [mpmath.mpf(float(v)) for v in lu_solve(lu, b)]
    rel = math.inf
    it = 0
    for it in range(1, max_iter + 1):
        r = [bm[i] - mpmath.fsum(Am[i][j] * x[j] for j in range(n)) for i in range(n)]
        d = lu_solve(lu, np.array([float(v) for v in r]))
        x = [x[j] + mpmath.mpf(float(d[j])) for j in range(n)]
        xn = max(abs(v) for v in x)
        dn = float(np.max(np.abs(d)))
        rel = dn / float(xn) if xn else 0.0
        if rel < 10.0 ** (-tol_digits) or not math.isfinite(rel):
            break
    info = {"iterations": it, "rel_correction": rel, "converged": bool(rel < 10.0 ** (-tol_digits)),
            "dps": dps, "method": "mixed-precision refinement: mpmath residuals, binary64 LU corrections"}
    return x, info


def forward_error_inf(x_hat: np.ndarray, x_ref_mp) -> float:
    """||x_hat - x*||_inf with x* in mpmath; returned as float rounded up."""
    import mpmath
    e = max(abs(mpmath.mpf(float(a)) - r) for a, r in zip(x_hat, x_ref_mp))
    return math.nextafter(float(e), math.inf)


def backward_error_true_inf(A, b, x_hat) -> float:
    """eta(x_hat) = ||b - A x_hat|| / (||A|| ||x_hat|| + ||b||), inf-norm, exact
    residual in rational arithmetic (fractions), returned rounded up."""
    from fractions import Fraction
    n = A.shape[0]
    xs = [Fraction(float(v)) for v in x_hat]
    rmax = Fraction(0)
    for i in range(n):
        s = Fraction(float(b[i])) - sum(Fraction(float(A[i, j])) * xs[j] for j in range(n))
        rmax = max(rmax, abs(s))
    An = max(sum(abs(Fraction(float(A[i, j]))) for j in range(n)) for i in range(n))
    xn = max(abs(v) for v in xs)
    bn = max(abs(Fraction(float(v))) for v in b)
    den = An * xn + bn
    if den == 0:
        return math.inf
    q = rmax / den
    return math.nextafter(float(q), math.inf) if float(q) < q else float(q)
