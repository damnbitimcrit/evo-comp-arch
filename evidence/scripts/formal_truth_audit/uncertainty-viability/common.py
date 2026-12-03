"""Shared helpers for the uncertainty-viability audit.

- BA64 (Rule 7.1) vectorized with numpy, written to reproduce
  architecture/spec/uncertainty/reference.py bit for bit (checked by
  selftest_ba64(); run `python3 common.py`).
- Engine simulators: binary64, binary32, binary16 (numpy, correctly rounded
  because the wider format has >= 2p+2 bits, Figueroa's double-rounding
  condition), bfloat16 (RNE from float32 by bit manipulation).
- Exact dyadic arithmetic with Python integers, for the reference values
  (Definition 1.2: exact real arithmetic on exact inputs).

reference.py and adaptive_lib.py are imported from pinned/, verbatim copies
of the repository files (nothing in the repository is modified).
"""
from __future__ import annotations

import math
import os
import sys

sys.dont_write_bytecode = True  # never write __pycache__ next to the spec or here

from fractions import Fraction  # noqa: E402

import numpy as np  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
# Pinned copies (see README): reference.py as of commit a3bd8dd (sha256 aef29a99...),
# adaptive_lib.py as of HEAD when pinned. Other agents edit the live files concurrently;
# check_pinned.py shows the functions used here are unchanged in the live reference.py.
sys.path.insert(0, os.path.join(HERE, "pinned"))
import reference as R  # noqa: E402
import adaptive_lib as AL  # noqa: E402


def cp_upper(x, n, conf=0.95):
    """One-sided Clopper-Pearson upper bound (adaptive_lib.cp_upper, alpha = 1 - conf)."""
    return AL.cp_upper(int(x), int(n), 1.0 - conf)


def cp_interval(x, n, conf=0.95):
    return AL.cp_interval(int(x), int(n), conf)

INF = math.inf

# --------------------------------------------------------------------------
# BA64, vectorized
# --------------------------------------------------------------------------


def up(x):
    """nextUp of an RN result; NaN -> +inf (Rule 7.1 item 6)."""
    x = np.asarray(x, dtype=np.float64)
    out = np.nextafter(x, np.inf)
    out = np.where(np.isnan(x) | (x == np.inf), np.inf, out)
    return out


def mul_up(a, b):
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    with np.errstate(invalid="ignore", over="ignore"):
        p = a * b
    zero_inf = ((a == 0) & np.isinf(b)) | ((b == 0) & np.isinf(a))
    p = np.where(zero_inf, 0.0, p)
    return up(p)


def add_up(a, b):
    with np.errstate(invalid="ignore", over="ignore"):
        return up(np.asarray(a, dtype=np.float64) + np.asarray(b, dtype=np.float64))


def rowsum_up(T):
    """Canonical BA64 sum of each row of T (first term unchanged, then left to
    right, each addition rounded up): reference.sum_up applied per row."""
    T = np.asarray(T, dtype=np.float64)
    s = T[:, 0].copy()
    for j in range(1, T.shape[1]):
        s = add_up(s, T[:, j])
    return s


def matvec_up(M, v):
    """reference.matvec_up for non-negative M, v: rows of canonical sums of
    mul_up(M_ij, v_j)."""
    M = np.asarray(M, dtype=np.float64)
    v = np.asarray(v, dtype=np.float64)
    return rowsum_up(mul_up(M, v[None, :]))


def local_matvec(A, x, fmt=R.BINARY64, subnormals="gradual"):
    """reference.local_matvec: gamma_n |A||x| + n eta (1 + gamma_n)."""
    n = len(x)
    g = R.gamma_up(n, R.const_up(fmt.u))
    tail = R.mul_up(R.mul_up(float(n), R._eta_mode(fmt, subnormals)), R.add_up(1.0, g))
    s = matvec_up(np.abs(A), np.abs(x))
    return add_up(mul_up(g, s), tail)


def r_matvec(Lam, A_hat, x_hat, EA, beta):
    """reference.r_matvec: ((Lam + |A| beta) + EA |x|) + EA beta."""
    absA = np.abs(np.asarray(A_hat, dtype=np.float64))
    absx = np.abs(np.asarray(x_hat, dtype=np.float64))
    t1 = matvec_up(absA, beta)
    if EA is None:
        return add_up(Lam, t1)  # EA = 0 exactly: EA|x| and EA beta are 0, (+0 adds nothing)
    t2 = matvec_up(EA, absx)
    t3 = matvec_up(EA, beta)
    return add_up(add_up(add_up(Lam, t1), t2), t3)


def mat_inf_up(M):
    return float(np.max(rowsum_up(np.abs(M))))


def selftest_ba64(trials=200, seed=1):
    """Check the vectorized BA64 against reference.py bit for bit."""
    rng = np.random.default_rng(seed)
    bad = 0
    for t in range(trials):
        m, n = rng.integers(1, 7), rng.integers(1, 9)
        scale = 10.0 ** rng.integers(-300, 300)
        A = rng.standard_normal((m, n)) * scale
        x = rng.standard_normal(n) * 10.0 ** rng.integers(-30, 30)
        EA = np.abs(rng.standard_normal((m, n))) * 1e-3 * scale
        beta = np.abs(rng.standard_normal(n)) * 1e-5
        Lam_ref = R.local_matvec(A.tolist(), x.tolist())
        Lam = local_matvec(A, x)
        out_ref = R.r_matvec(Lam_ref, A.tolist(), x.tolist(), EA.tolist(), beta.tolist())
        out = r_matvec(Lam, A, x, EA, beta)
        for fmt in (R.BINARY32, R.BINARY16, R.BFLOAT16):
            lr = R.local_matvec(A.astype(np.float32).astype(np.float64).tolist(),
                                x.astype(np.float32).astype(np.float64).tolist(), fmt)
            lv = local_matvec(A.astype(np.float32).astype(np.float64),
                              x.astype(np.float32).astype(np.float64), fmt)
            bad += int(not np.array_equal(np.array(lr), lv))
        bad += int(not np.array_equal(np.array(Lam_ref), Lam))
        bad += int(not np.array_equal(np.array(out_ref), out))
        bad += int(R.mat_inf_up(A.tolist()) != mat_inf_up(A))
    return bad


# --------------------------------------------------------------------------
# Engine formats
# --------------------------------------------------------------------------


def to_bf16(x32):
    """Round float32 -> bfloat16 (RNE), returned as float32 holding a bf16 value."""
    x32 = np.ascontiguousarray(x32, dtype=np.float32)
    u = x32.view(np.uint32).astype(np.uint64)
    bias = 0x7FFF + ((u >> 16) & 1)
    u = ((u + bias) & 0xFFFF0000).astype(np.uint32)
    return u.view(np.float32)


class Engine:
    """A format in which an engine stores values and does arithmetic.

    rnd(x): round float64 array to the format (returned as float64 holding the
    exact value). add/mul: one correctly rounded operation in the format."""

    def __init__(self, name):
        self.name = name
        self.fmt = {"binary64": R.BINARY64, "binary32": R.BINARY32,
                    "binary16": R.BINARY16, "bfloat16": R.BFLOAT16}[name]

    def rnd(self, x):
        x = np.asarray(x, dtype=np.float64)
        if self.name == "binary64":
            return x.copy()
        if self.name == "binary32":
            return x.astype(np.float32).astype(np.float64)
        if self.name == "binary16":
            return x.astype(np.float16).astype(np.float64)
        # bfloat16: float64 -> float32 (RN) -> bf16 (RN) may double-round; to
        # be exact we only call rnd() on values whose float64->float32 step is
        # exact or on data we generate; for generated data the double rounding
        # only changes which nearby grid point is the input, which is fine
        # because inputs are defined as the rounded values.
        return to_bf16(x.astype(np.float32)).astype(np.float64).reshape(x.shape)

    def add(self, a, b):
        # The exact sum of two format numbers (p <= 24) rounded to binary64 and
        # then to the format is correctly rounded (53 >= 2p + 2).
        return self.rnd(np.asarray(a, dtype=np.float64) + np.asarray(b, dtype=np.float64)) \
            if self.name != "binary64" else np.asarray(a) + np.asarray(b)

    def mul(self, a, b):
        return self.rnd(np.asarray(a, dtype=np.float64) * np.asarray(b, dtype=np.float64)) \
            if self.name != "binary64" else np.asarray(a) * np.asarray(b)

    def matvec_seq(self, A, x):
        """y_i = fl(...fl(fl(A_i1 x_1) + fl(A_i2 x_2)) ...), increasing j, no FMA."""
        A = np.asarray(A, dtype=np.float64)
        x = np.asarray(x, dtype=np.float64)
        acc = self.mul(A[:, 0], x[0])
        for j in range(1, A.shape[1]):
            acc = self.add(acc, self.mul(A[:, j], x[j]))
        return acc

    def cumsum_seq(self, x):
        """Sequential partial sums s_k = fl(s_{k-1} + x_k), s_1 = x_1."""
        x = np.asarray(x, dtype=np.float64)
        if self.name == "binary64":
            return np.cumsum(x)
        if self.name == "binary32":
            return np.cumsum(x.astype(np.float32), dtype=np.float32).astype(np.float64)
        if self.name == "binary16":
            return np.cumsum(x.astype(np.float16), dtype=np.float16).astype(np.float64)
        out = np.empty_like(x)
        s = x[0]
        out[0] = s
        for k in range(1, len(x)):
            s = float(self.add(s, x[k]))
            out[k] = s
        return out


# --------------------------------------------------------------------------
# Exact dyadic arithmetic (Python integers with a common power-of-two exponent)
# --------------------------------------------------------------------------


def to_dyadic(arr):
    """Exact (ints, E) with arr = ints * 2**E, for a float64 array of finite values."""
    a = np.asarray(arr, dtype=np.float64)
    m, e = np.frexp(a)
    mant = (m * (1 << 53)).astype(np.int64)  # exact: m has <= 53 significant bits
    ex = e.astype(np.int64) - 53
    nz = mant != 0
    E = int(ex[nz].min()) if nz.any() else 0
    flat_m = mant.ravel().tolist()
    flat_e = ex.ravel().tolist()
    ints = [mm << (ee - E) if mm != 0 else 0 for mm, ee in zip(flat_m, flat_e)]
    obj = np.empty(len(ints), dtype=object)
    obj[:] = ints
    return obj.reshape(a.shape), E


def dyadic_to_float(ints, E):
    """Correctly rounded float64 of ints * 2**E (object array or int)."""
    def f(i):
        if E >= 0:
            return float(i << E)
        return float(Fraction(i, 1 << (-E)))
    if isinstance(ints, np.ndarray):
        return np.array([f(int(i)) for i in ints.ravel()], dtype=np.float64).reshape(ints.shape)
    return f(int(ints))


def exact_minus_float(ints, E, yhat):
    """float64 of (yhat - ints*2**E), computed exactly then rounded once."""
    yi, Ey = to_dyadic(np.asarray(yhat, dtype=np.float64))
    if Ey >= E:
        diff = [int(a) * (1 << (Ey - E)) - int(b) for a, b in zip(yi.ravel(), ints.ravel())]
        return dyadic_to_float(np.array(diff, dtype=object), E)
    diff = [int(a) - int(b) * (1 << (E - Ey)) for a, b in zip(yi.ravel(), ints.ravel())]
    return dyadic_to_float(np.array(diff, dtype=object), Ey)


def e8_encode(m):
    """eca.xf e8 magnitude encoding (SPEC.md: k=0 -> 0, k=255 -> +inf, else
    2^(k-127)), rounded toward +inf (Rule 7.2): least power of two >= m."""
    m = np.asarray(m, dtype=np.float64)
    out = np.empty_like(m)
    for i, v in np.ndenumerate(m):
        if v == 0:
            out[i] = 0.0
        elif not np.isfinite(v):
            out[i] = np.inf
        else:
            mant, ex = math.frexp(v)  # v = mant * 2^ex, mant in [0.5, 1)
            p = ex - 1 if mant == 0.5 else ex  # least 2^p >= v
            k = p + 127
            if k >= 255:
                out[i] = np.inf
            elif k <= 0:
                out[i] = 2.0 ** (1 - 127)  # least positive e8 value (k = 1)
            else:
                out[i] = 2.0 ** p
    return out


if __name__ == "__main__":
    R.check_fp_environment()
    bad = selftest_ba64()
    print(f"vectorized BA64 vs reference.py: {bad} mismatches over 200 random cases x 6 checks")
    # engine sanity: binary16 and bfloat16 sequential matvec vs reference.engine_dot (exact simulator)
    rng = np.random.default_rng(7)
    mism = 0
    for name, fmt in (("binary16", R.BINARY16), ("bfloat16", R.BFLOAT16), ("binary32", R.BINARY32)):
        eng = Engine(name)
        for t in range(30):
            n = int(rng.integers(2, 12))
            A = eng.rnd(rng.standard_normal((3, n)))
            x = eng.rnd(rng.standard_normal(n))
            y = eng.matvec_seq(A, x)
            for i in range(3):
                yr = R.engine_dot(A[i].tolist(), x.tolist(), fmt)
                if float(yr) != float(y[i]):
                    mism += 1
    print(f"engine matvec vs reference.engine_dot (exact simulator): {mism} mismatches over 270 rows")
    sys.exit(1 if bad or mism else 0)
