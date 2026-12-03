"""Compiled BA64: the same computations as `sq0h.ba64`, in C, loaded through ctypes.

Why (owner decision D-exp-framework-04): Python measurements are not
fundamental limits. This module keeps the METHOD fixed (Rule 7.1, the same
operations in the same order as `sq0h.ba64`) and changes only the VEHICLE, so
that the cost difference between the two belongs to the vehicle.

Fixed:
- every function returns the same bits as its `sq0h.ba64` namesake, or raises
  the same exception class with the same message (`sq0h.ba64.Inapplicable`,
  and the Python-specific `ZeroDivisionError` of `div_down(a, 0)` and
  `ValueError` of `sqrt_up(x < 0)`, mirrored on purpose; `FPModeError` names
  the native probes); `tests/test_native_ba64.py` checks this on formal's
  vectors and on random cases;
- Rule 7.1: up = nextUp(RN(.)), down = nextDown(RN(.)), canonical left-to-right
  sums with the first term unchanged, no FMA, no reassociation, NaN -> +inf in
  upper bounds, 0*inf = 0 for magnitudes, NaN in a lower bound -> Inapplicable;
- the object is compiled by `build.sh` with -O2 -ffp-contract=off
  -fno-fast-math, x86-64 baseline SSE2 (-mno-fma -mno-avx -mno-80387), and
  `build.sh` rejects it if its disassembly holds an FMA or x87 instruction.
Free:
- the order in which INDEPENDENT sums advance (Rule 7.1 allows it): two rows,
  or two entries of R A, per SSE2 register; tiling for the cache;
- array layout: any strides are read in place, except that `theta_inf_up`
  copies a non-C-contiguous A once (O(n^2), layout only).

Floating-point mode: every array-level C entry point re-runs the nine probes
of `sq0h.ba64._PROBES` (scalar SSE2 and packed SSE2) and reads MXCSR before
computing, and refuses (FPModeError) unless all pass. The probes compare
results bit for bit. A `==` comparison obeys DAZ on x86, so an `==`-based
probe passes under DAZ: with MXCSR set to DAZ or FTZ+DAZ, all seven `==`
probes of a scratch C program passed while their bit comparisons failed, and
`sq0h.ba64.check_fp_mode` at 08595f3 (`==` probes) passed under both modes
[measured 2026-12-02, this host]. The working-tree `sq0h.ba64` compares bits
(review dot2-adversarial F1); `test_reference_refuses_each_forbidden_mode`
checks it.

Domain: inputs that `sq0h.ba64` itself handles only through numpy edge
behaviour (an empty dimension, a non-2-D matrix, b or x of the wrong length,
a non-square theta) are passed to `sq0h.ba64` unchanged, so the result or the
exception is the reference's. These paths do no BA64 work at the sizes measured.

Independence: this is a second implementation of `sq0h.ba64` by the same
author, from the same reading of Rule 7.1. Agreement with `sq0h.ba64` shows
that the vehicle changed nothing; it is not independent evidence about the
specification (formal's vectors are that).

Prototype limits: x86-64 SSE2 (2 lanes) and one thread, while the host has
AVX-512 and 4 vCPUs; other ISAs compile to scalar code. ctypes adds about a
microsecond per call and the wrapper converts non-float64 input with numpy.
The library is found at `build/libba64_native.so` next to this file, or at
the path in SQ0H_BA64_NATIVE_LIB, or as given to `load()`; build it with
`sh sq0h/native/build.sh`.
"""
from __future__ import annotations

import ctypes
import hashlib
import os

import numpy as np

from sq0h import ba64 as _ref
from sq0h.ba64 import ETA64, INF, U64, FPModeError, Inapplicable  # noqa: F401  (same names as sq0h.ba64)

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LIB = os.path.join(HERE, "build", "libba64_native.so")
ENV_LIB = "SQ0H_BA64_NATIVE_LIB"
ABI = 2
BACKEND = "native"

__all__ = [
    "add_up", "sub_up", "mul_up", "div_up", "sqrt_up", "add_down", "sub_down", "mul_down",
    "div_down", "sqrt_down", "sum_up", "sum_down", "gamma_up", "rowsum_up", "rowsum_down",
    "vec_norm_inf", "mat_norm_inf_up", "mat_norm_inf_down", "residual_rn",
    "residual_norm_bound_inf", "residual_and_bound_inf", "backward_error_inf_up",
    "theta_inf_up", "inv_norm_bound_inf_up", "solve_forward_bound_inf", "fp_mode_report",
    "check_fp_mode", "load", "available", "build_info", "Inapplicable", "FPModeError",
    "NativeUnavailable", "U64", "ETA64", "INF",
]


class NativeUnavailable(RuntimeError):
    """The compiled library is not built or cannot be loaded."""


_lib = None
_lib_path = None
_build_info = None


class _Err(ctypes.Structure):
    """ba64n_err: the first error's code and the value its message names."""
    _fields_ = [("code", ctypes.c_int), ("val", ctypes.c_double)]


_d = ctypes.c_double
_i = ctypes.c_int
_z = ctypes.c_ssize_t           # ptrdiff_t
_p = ctypes.c_void_p
_ip = ctypes.POINTER(ctypes.c_int)
_ep = ctypes.POINTER(_Err)

_SIGS = {
    "ba64n_abi": (_i, []),
    "ba64n_probe_names": (ctypes.c_char_p, []),
    "ba64n_build_info": (ctypes.c_char_p, []),
    "ba64n_probe": (_i, [_ip, _i]),
    "ba64n_selftest": (_i, []),
    "ba64n_nextafter_array": (None, [_z, _p, _p, _i]),
    "ba64n_add_up": (_d, [_d, _d, _ep]),
    "ba64n_sub_up": (_d, [_d, _d, _ep]),
    "ba64n_mul_up": (_d, [_d, _d, _ep]),
    "ba64n_div_up": (_d, [_d, _d, _ep]),
    "ba64n_sqrt_up": (_d, [_d, _ep]),
    "ba64n_add_down": (_d, [_d, _d, _ep]),
    "ba64n_sub_down": (_d, [_d, _d, _ep]),
    "ba64n_mul_down": (_d, [_d, _d, _ep]),
    "ba64n_div_down": (_d, [_d, _d, _ep]),
    "ba64n_sqrt_down": (_d, [_d, _ep]),
    "ba64n_sum_up": (_d, [_z, _p, _z, _ep]),
    "ba64n_sum_down": (_d, [_z, _p, _z, _ep]),
    "ba64n_gamma_up": (_d, [_d, _d, _ep]),
    "ba64n_vec_norm_inf": (_d, [_z, _p, _z, _ep]),
    "ba64n_rowsum": (None, [_z, _z, _p, _z, _z, _i, _p, _ep]),
    "ba64n_mat_norm_inf": (_d, [_z, _z, _p, _z, _z, _i, _ep]),
    "ba64n_residual_rn": (None, [_z, _z, _p, _z, _z, _p, _z, _p, _z, _p, _ep]),
    "ba64n_residual_bound_inf": (_d, [_z, _z, _p, _z, _z, _p, _z, _p, _z, _d,
                                      _p, _z, _z, _i, _p, _ep]),
    "ba64n_backward_error_inf_up": (_d, [_z, _z, _p, _z, _z, _p, _z, _z, _p, _z, _z, _d, _ep]),
    "ba64n_theta_inf_up": (_d, [_z, _p, _z, _z, _p, _z, _z, _ep]),
    "ba64n_inv_norm_bound_inf_up": (_d, [_z, _p, _z, _z, _z, _z, _p, _z, _z, _d, _i, _ep]),
    "ba64n_solve_forward_bound_inf": (_d, [_d, _d, _d, _d, _p, _z, _z, _ep]),
}


def load(path: str | None = None):
    """Load (or reload from `path`) the compiled library; run its self-test and FP probes."""
    global _lib, _lib_path
    path = path or os.environ.get(ENV_LIB) or DEFAULT_LIB
    if not os.path.exists(path):
        raise NativeUnavailable(f"{path} not found: build it with sh {os.path.join(HERE, 'build.sh')}")
    try:
        lib = ctypes.CDLL(path)
    except OSError as e:
        raise NativeUnavailable(f"cannot load {path}: {e}") from e
    for name, (res, args) in _SIGS.items():
        f = getattr(lib, name)
        f.restype = res
        f.argtypes = args
    if lib.ba64n_abi() != ABI:
        raise NativeUnavailable(f"{path}: ABI {lib.ba64n_abi()} != {ABI}; rebuild")
    _lib, _lib_path = lib, path
    check_fp_mode()
    return lib


def _L():
    if _lib is None:
        load()
    return _lib


def available() -> bool:
    try:
        _L()
        return True
    except NativeUnavailable:
        return False


def build_info() -> dict:
    """Identify the vehicle: library path, sha256, compiler and flags.

    The sha256 names the build and detects accidental corruption of the file;
    it authenticates nothing (whoever can replace the file can recompute it).
    """
    lib = _L()
    with open(_lib_path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    return {"backend": BACKEND, "path": _lib_path, "sha256": digest,
            "build": lib.ba64n_build_info().decode()}


# ----------------------------------------------------------------------------
# Floating-point mode
# ----------------------------------------------------------------------------

def fp_mode_report() -> dict:
    """The C probes (scalar SSE2, packed SSE2, MXCSR) and the nextUp self-test."""
    lib = _L()
    names = [n for n in lib.ba64n_probe_names().decode().split(",") if n]
    out = (ctypes.c_int * len(names))()
    k = lib.ba64n_probe(out, len(names))
    if k != len(names):
        raise NativeUnavailable(f"probe count {k} != {len(names)} names")
    rep = {f"native.{n}": bool(out[i]) for i, n in enumerate(names)}
    rep["native.selftest.nextup"] = bool(lib.ba64n_selftest())
    return rep


def check_fp_mode() -> dict:
    """Raise FPModeError unless every probe passes; return the report."""
    rep = fp_mode_report()
    bad = [k for k, v in rep.items() if not v]
    if bad:
        raise FPModeError("floating-point mode is not RN with gradual underflow: failed " + ", ".join(bad))
    return rep


# ----------------------------------------------------------------------------
# Errors and arrays
# ----------------------------------------------------------------------------

def _raise(err: _Err, where: str, n=None):
    """Raise what sq0h.ba64 raises, with the same message text."""
    c, v = err.code, err.val
    if c == 1:
        raise Inapplicable("NaN in a lower bound")
    if c == 2:
        raise Inapplicable(f"divisor lower bound {v!r} is not positive")
    if c == 3:
        raise Inapplicable(f"gamma_{n if n is not None else int(v)}: n u >= 1")
    if c == 4:
        raise Inapplicable(f"theta = {v!r} >= 1: R is not a good enough inverse")
    if c == 5:
        raise Inapplicable("||A^-1|| eps_A >= 1: the perturbed matrix may be singular")
    if c == 6:
        raise ZeroDivisionError("float division by zero")      # as sq0h.ba64.div_down(a, 0.0)
    if c == 7:
        raise ValueError("math domain error")                  # as sq0h.ba64.sqrt_up(x < 0)
    if c == 8:
        bad = [k for k, ok in fp_mode_report().items() if not ok]
        raise FPModeError("floating-point mode is not RN with gradual underflow: failed " + ", ".join(bad or [where]))
    if c == 9:
        raise MemoryError(where)
    raise RuntimeError(f"ba64 native error code {c} in {where}")


def _f64(a) -> np.ndarray:
    a = np.asarray(a, dtype=np.float64)
    if not a.flags.aligned or any(s % 8 for s in a.strides):
        a = np.array(a, dtype=np.float64)
    return a


def _vec(a):
    """Any-shaped array read as a flat vector: (array, length, stride in elements)."""
    a = _f64(a)
    if a.ndim != 1:
        a = np.ascontiguousarray(a).reshape(-1)
    return a, a.shape[0], (a.strides[0] // 8 if a.shape[0] else 1)


def _mat(a):
    return a, a.strides[0] // 8, a.strides[1] // 8


def _scalar(name, *args):
    err = _Err(0, 0.0)
    v = getattr(_L(), name)(*[float(a) for a in args], ctypes.byref(err))
    if err.code:
        _raise(err, name[6:])
    return v


# ----------------------------------------------------------------------------
# Scalar operations (sq0h.ba64 namesakes)
# ----------------------------------------------------------------------------

def add_up(a: float, b: float) -> float: return _scalar("ba64n_add_up", a, b)
def sub_up(a: float, b: float) -> float: return _scalar("ba64n_sub_up", a, b)
def mul_up(a: float, b: float) -> float: return _scalar("ba64n_mul_up", a, b)
def div_up(a: float, b: float) -> float: return _scalar("ba64n_div_up", a, b)
def sqrt_up(a: float) -> float: return _scalar("ba64n_sqrt_up", a)
def add_down(a: float, b: float) -> float: return _scalar("ba64n_add_down", a, b)
def sub_down(a: float, b: float) -> float: return _scalar("ba64n_sub_down", a, b)
def mul_down(a: float, b: float) -> float: return _scalar("ba64n_mul_down", a, b)
def div_down(a: float, b: float) -> float: return _scalar("ba64n_div_down", a, b)
def sqrt_down(a: float) -> float: return _scalar("ba64n_sqrt_down", a)


def _sum(name, terms) -> float:
    t = np.array([float(v) for v in terms], dtype=np.float64)
    err = _Err(0, 0.0)
    v = getattr(_L(), name)(t.shape[0], t.ctypes.data, 1, ctypes.byref(err))
    if err.code:
        _raise(err, name[6:])
    return v


def sum_up(terms) -> float: return _sum("ba64n_sum_up", terms)
def sum_down(terms) -> float: return _sum("ba64n_sum_down", terms)


def gamma_up(n: int, u: float = U64) -> float:
    err = _Err(0, 0.0)
    v = _L().ba64n_gamma_up(float(n), float(u), ctypes.byref(err))
    if err.code:
        _raise(err, "gamma_up", n=n)
    return v


def nextafter_array(x, direction: int) -> np.ndarray:
    """Test support: the SSE2 bit-form nextUp (direction > 0) or nextDown (< 0), elementwise."""
    x = np.ascontiguousarray(x, dtype=np.float64).reshape(-1)
    out = np.empty_like(x)
    _L().ba64n_nextafter_array(x.shape[0], x.ctypes.data, out.ctypes.data, 1 if direction > 0 else -1)
    return out


# ----------------------------------------------------------------------------
# Row sums and norms
# ----------------------------------------------------------------------------

def _rowsum(M, down: int):
    M = _f64(M)
    if M.ndim != 2 or M.shape[0] == 0:
        return (_ref.rowsum_down if down else _ref.rowsum_up)(M)
    M, rs, cs = _mat(M)
    out = np.empty(M.shape[0])
    err = _Err(0, 0.0)
    _L().ba64n_rowsum(M.shape[0], M.shape[1], M.ctypes.data, rs, cs, down, out.ctypes.data, ctypes.byref(err))
    if err.code:
        _raise(err, "rowsum_down" if down else "rowsum_up")
    return out


def rowsum_up(M) -> np.ndarray: return _rowsum(M, 0)
def rowsum_down(M) -> np.ndarray: return _rowsum(M, 1)


def vec_norm_inf(x) -> float:
    x, n, xs = _vec(x)
    err = _Err(0, 0.0)
    v = _L().ba64n_vec_norm_inf(n, x.ctypes.data, xs, ctypes.byref(err))
    if err.code:
        _raise(err, "vec_norm_inf")
    return v


def _mat_norm(A, down: int) -> float:
    A = _f64(A)
    if A.ndim != 2 or A.shape[0] == 0:
        return (_ref.mat_norm_inf_down if down else _ref.mat_norm_inf_up)(A)
    A, rs, cs = _mat(A)
    err = _Err(0, 0.0)
    v = _L().ba64n_mat_norm_inf(A.shape[0], A.shape[1], A.ctypes.data, rs, cs, down, ctypes.byref(err))
    if err.code:
        _raise(err, "mat_norm_inf_down" if down else "mat_norm_inf_up")
    return v


def mat_norm_inf_up(A) -> float: return _mat_norm(A, 0)
def mat_norm_inf_down(A) -> float: return _mat_norm(A, 1)


# ----------------------------------------------------------------------------
# Linear-solve quantities (uncertainty section 6.3)
# ----------------------------------------------------------------------------

def _resid_args(A, b, x):
    """(A, b, x) as float64 if the native kernel covers them, else None."""
    A, b, x = _f64(A), _f64(b), _f64(x)
    if A.ndim != 2 or A.shape[0] == 0 or A.shape[1] == 0:
        return None
    if b.shape != (A.shape[0],) or x.shape != (A.shape[1],):
        return None
    return A, b, x


def residual_rn(A, b, x) -> np.ndarray:
    """r_hat = fl(b - A x) in RN, canonical order: dot product first, no FMA."""
    args = _resid_args(A, b, x)
    if args is None:
        return _ref.residual_rn(A, b, x)
    A, b, x = args
    A, rs, cs = _mat(A)
    r = np.empty(A.shape[0])
    err = _Err(0, 0.0)
    _L().ba64n_residual_rn(A.shape[0], A.shape[1], A.ctypes.data, rs, cs, b.ctypes.data, b.strides[0] // 8,
                           x.ctypes.data, x.strides[0] // 8, r.ctypes.data, ctypes.byref(err))
    if err.code:
        _raise(err, "residual_rn")
    return r


def _resid_bound(A, b, x, u_r, rhat, want_rhat):
    args = _resid_args(A, b, x)
    if args is None:
        if want_rhat:
            rh = _ref.residual_rn(A, b, x)
            return rh, _ref.residual_norm_bound_inf(A, b, x, u_r, rhat=rh)
        return None, _ref.residual_norm_bound_inf(A, b, x, u_r, rhat=rhat)
    A, b, x = args
    A, rs, cs = _mat(A)
    m, n = A.shape
    err = _Err(0, 0.0)
    if rhat is not None:
        rh, rhn, rhs = _vec(rhat)
        out = None
        v = _L().ba64n_residual_bound_inf(m, n, A.ctypes.data, rs, cs, b.ctypes.data, b.strides[0] // 8,
                                          x.ctypes.data, x.strides[0] // 8, float(u_r),
                                          rh.ctypes.data if rhn else None, rhn, rhs, 1, None,
                                          ctypes.byref(err))
    else:
        out = np.empty(m) if want_rhat else None
        v = _L().ba64n_residual_bound_inf(m, n, A.ctypes.data, rs, cs, b.ctypes.data, b.strides[0] // 8,
                                          x.ctypes.data, x.strides[0] // 8, float(u_r), None, 0, 1, 0,
                                          out.ctypes.data if out is not None else None, ctypes.byref(err))
    if err.code:
        _raise(err, "residual_norm_bound_inf")
    return out, v


def residual_norm_bound_inf(A, b, x, u_r: float = U64, rhat: np.ndarray | None = None) -> float:
    """Upper bound of ||b - A x||_inf from the computed residual (as sq0h.ba64)."""
    return _resid_bound(A, b, x, u_r, rhat, False)[1]


def residual_and_bound_inf(A, b, x, u_r: float = U64):
    """(r_hat, bound) in one sweep over A: the same bits as
    `r = ba64.residual_rn(A, b, x); ba64.residual_norm_bound_inf(A, b, x, u_r, rhat=r)`.

    Not in `sq0h.ba64`: fusing reads A once for two independent families of
    sums, which Rule 7.1 allows; neither sum's order changes.
    """
    return _resid_bound(A, b, x, u_r, None, True)


def backward_error_inf_up(A, b, x, r_bound: float) -> float:
    """Upper bound of eta(x) = ||r|| / (||A|| ||x|| + ||b||) (Theorem 6.2), inf-norm."""
    A = _f64(A)
    if A.ndim != 2 or A.shape[0] == 0:
        return _ref.backward_error_inf_up(A, b, x, r_bound)
    A, rs, cs = _mat(A)
    bb, bn, bs = _vec(b)
    xx, xn, xs = _vec(x)
    err = _Err(0, 0.0)
    v = _L().ba64n_backward_error_inf_up(A.shape[0], A.shape[1], A.ctypes.data, rs, cs,
                                         bb.ctypes.data if bn else None, bn, bs,
                                         xx.ctypes.data if xn else None, xn, xs, float(r_bound),
                                         ctypes.byref(err))
    if err.code:
        _raise(err, "backward_error_inf_up")
    return v


def _theta_args(A, R):
    A, R = _f64(A), _f64(R)
    if A.ndim != 2 or A.shape[0] == 0 or A.shape != (A.shape[0], A.shape[0]) or R.shape != A.shape:
        return None
    if A.strides[1] != 8:
        A = np.ascontiguousarray(A)       # theta reads A by rows; layout only
    return A, R


def theta_inf_up(A, R) -> float:
    """Upper bound of ||I - R A||_inf by entrywise enclosure (section 6.3)."""
    args = _theta_args(A, R)
    if args is None:
        return _ref.theta_inf_up(A, R)
    A, R = args
    A, ars, acs = _mat(A)
    R, rrs, rcs = _mat(R)
    err = _Err(0, 0.0)
    v = _L().ba64n_theta_inf_up(A.shape[0], A.ctypes.data, ars, acs, R.ctypes.data, rrs, rcs, ctypes.byref(err))
    if err.code:
        _raise(err, "theta_inf_up")
    return v


def inv_norm_bound_inf_up(A, R, theta: float | None = None) -> float:
    """Certified upper bound of ||A^-1||_inf = ||R|| / (1 - theta), theta < 1."""
    err = _Err(0, 0.0)
    if theta is None:
        args = _theta_args(A, R)
        if args is None:
            return _ref.inv_norm_bound_inf_up(A, R, theta)
        A, R = args
        A, ars, acs = _mat(A)
        R, rrs, rcs = _mat(R)
        v = _L().ba64n_inv_norm_bound_inf_up(A.shape[0], A.ctypes.data, ars, acs, R.shape[0], R.shape[1],
                                             R.ctypes.data, rrs, rcs, 0.0, 0, ctypes.byref(err))
    else:
        R = _f64(R)
        if R.ndim != 2 or R.shape[0] == 0:
            return _ref.inv_norm_bound_inf_up(A, R, theta)
        R, rrs, rcs = _mat(R)
        v = _L().ba64n_inv_norm_bound_inf_up(0, None, 0, 0, R.shape[0], R.shape[1], R.ctypes.data, rrs, rcs,
                                             float(theta), 1, ctypes.byref(err))
    if err.code:
        _raise(err, "inv_norm_bound_inf_up")
    return v


def solve_forward_bound_inf(N: float, r_bound: float, eps_A: float, eps_b: float, x) -> float:
    """Theorem 6.1: ||x - x*|| <= N/(1 - N eps_A) * (||r|| + eps_b + eps_A ||x||)."""
    xx, xn, xs = _vec(x)
    err = _Err(0, 0.0)
    v = _L().ba64n_solve_forward_bound_inf(float(N), float(r_bound), float(eps_A), float(eps_b),
                                           xx.ctypes.data if xn else None, xn, xs, ctypes.byref(err))
    if err.code:
        _raise(err, "solve_forward_bound_inf")
    return v
