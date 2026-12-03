"""Review dot2-adversarial: reproducers for two defects in sq0h.verifiers.residual_dot2.check.

Both tests FAIL on the reviewed code (ws/exp-framework @ e5324b4). Each shows a `pass` (or an
established bound) that is false for the inputs given. Neither defect is in Theorem D1: the
residual bound held in every in-domain case of the adversarial search
(docs/reviews/dot2-adversarial.md). Both are defects in the run-time hypothesis checks around it.
Both are shared with the binary64 route (sq0h.verifiers.linsolve), so the dot2 module did not
introduce them. The dot2 route removes the gamma slack that partly hid the second one.

Defect 1 (unsound): the H0 probes do not detect DAZ (denormals-are-zero).
  `ba64.check_fp_mode()` compares probe results with Python float `==`, against constants
  that are themselves subnormal. `check_eft()` converts results with
  `Fraction(float)`, i.e. `float.as_integer_ratio`, which does float arithmetic. With MXCSR.DAZ
  set (x86-64), the comparison reads both sides as 0. Example: `tiny * 2.0 == 2.0 ** -1073`
  evaluates 0 == 0 and returns True. Both probe sets pass, and `check()` (fp_checked=False,
  full H0 probing) treats every subnormal input as 0. FTZ+DAZ (MXCSR |= 0x8040) is what
  crtfastmath.o sets when a shared library linked with it is loaded
  (docs/reviews/dot2-adversarial.md, section 3.1, [measured] with gcc 13 and crtfastmath.o
  linked explicitly). FTZ alone and the three directed rounding modes are detected.
  Case: A = [[2^-1001, 2^60], [0, 1]], x = [1, 2^-1060], b = [2^-1001, 0]. Exact r_1 = -2^-1000.
  Under FTZ+DAZ the verifier establishes eps_A = eps_b = 2^-1074 and passes the claim
  (2^-1010, 2^-1010). No perturbation within those bounds exists: (A + dA) x = b + db needs
  ||r|| <= ||dA|| ||x|| + ||db||, i.e. 2^-1000 <= 2^-1009.
  Expected: FPModeError, or kind 'unknown', or a bound that makes the statement true.

Defect 2 (unsound at the input boundary): non-binary64 inputs are silently coerced.
  `check()` and `residual_dot2()` call `np.asarray(..., dtype=np.float64)` and never check the
  input dtype. "binary64 inputs only" is a documented prototype limit, but it is not enforced.
  An int64 entry above 2^53 or a longdouble entry is rounded. A complex entry loses its
  imaginary part, with only a ComplexWarning. The established bound then describes the
  rounded problem. The dot2 residual has almost no slack (its bound is within a few ulps of
  the exact residual), so a u-relative coercion error becomes a wrong `pass`. The binary64
  route's gamma term happens to absorb that error in the int64 case below. It does not absorb
  the complex case.
  Expected: kind 'unknown' for non-binary64 input, or a bound that covers the problem passed.
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import textwrap
import warnings
from fractions import Fraction

import numpy as np
import pytest

from sq0h.verifiers import residual_dot2 as D

HARNESS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ----------------------------------------------------------------------------
# Defect 1: H0 probes blind to DAZ
# ----------------------------------------------------------------------------

_DAZ_CHILD = textwrap.dedent(r"""
    import ctypes, json, sys
    import numpy as np
    sys.path.insert(0, sys.argv[1])
    from sq0h import ba64
    from sq0h.verifiers import residual_dot2 as D

    class fenv_t(ctypes.Structure):   # glibc x86-64 layout; mxcsr is the last field
        _fields_ = [("cw", ctypes.c_uint16), ("r1", ctypes.c_uint16), ("sw", ctypes.c_uint16),
                    ("r2", ctypes.c_uint16), ("tags", ctypes.c_uint16), ("r3", ctypes.c_uint16),
                    ("eip", ctypes.c_uint32), ("cs", ctypes.c_uint16), ("op", ctypes.c_uint16),
                    ("dp", ctypes.c_uint32), ("ds", ctypes.c_uint16), ("r4", ctypes.c_uint16),
                    ("mxcsr", ctypes.c_uint32)]

    libm = ctypes.CDLL("libm.so.6")
    env = fenv_t()
    libm.fegetenv(ctypes.byref(env))
    env.mxcsr |= 0x8040          # FTZ | DAZ, as crtfastmath.o sets them
    libm.fesetenv(ctypes.byref(env))

    def bits(v):                  # raw bits: float formatting is itself DAZ-affected
        return int(np.frombuffer(np.array([v], dtype=np.float64).tobytes(), dtype=np.uint64)[0])

    out = {}
    for name, fn in (("check_fp_mode", ba64.check_fp_mode), ("check_eft", D.check_eft)):
        try:
            fn()
            out[name] = "passed"
        except ba64.FPModeError:
            out[name] = "FPModeError"
    A = np.array([[2.0 ** -1001, 2.0 ** 60], [0.0, 1.0]])
    x = np.array([1.0, 2.0 ** -1060])
    b = np.array([2.0 ** -1001, 0.0])
    try:
        e = D.check(A, b, x, D.M_RG, claim={"sense": "backward", "eps_A": 2.0 ** -1010,
                                            "eps_b": 2.0 ** -1010})   # fp_checked=False: full H0
        out["check"] = {"kind": e.kind, "verdict": e.verdict,
                        "eps_A_bits": None if e.eps_A is None else bits(e.eps_A),
                        "eps_b_bits": None if e.eps_b is None else bits(e.eps_b)}
    except ba64.FPModeError:
        out["check"] = "FPModeError"
    print(json.dumps(out))
""")


def _from_bits(u: int) -> float:
    return float(np.frombuffer(np.array([u], dtype=np.uint64).tobytes(), dtype=np.float64)[0])


@pytest.mark.skipif(not (sys.platform.startswith("linux") and platform.machine() == "x86_64"),
                    reason="sets MXCSR through glibc's x86-64 fenv_t")
def test_h0_detects_daz_or_check_is_sound_under_it():
    """Defect 1. The child process sets FTZ+DAZ, then calls check() with full H0 probing.
    The check must refuse (FPModeError or kind 'unknown') or establish a true statement."""
    proc = subprocess.run([sys.executable, "-c", _DAZ_CHILD, HARNESS], capture_output=True, text=True,
                          timeout=120)
    assert proc.returncode == 0, proc.stderr[-2000:]
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    chk = out["check"]
    if chk == "FPModeError" or chk["kind"] == "unknown":
        return
    # exact data of the case (computed here, in the default RN / gradual-underflow mode)
    A = [[Fraction(2) ** -1001, Fraction(2) ** 60], [Fraction(0), Fraction(1)]]
    x = [Fraction(1), Fraction(2) ** -1060]
    b = [Fraction(2) ** -1001, Fraction(0)]
    r = [b[i] - sum(A[i][j] * x[j] for j in range(2)) for i in range(2)]
    rn = max(abs(v) for v in r)                       # = 2^-1000
    xn = max(abs(v) for v in x)
    eA = Fraction(_from_bits(chk["eps_A_bits"]))
    eb = Fraction(_from_bits(chk["eps_b_bits"]))
    # backward statement "x solves (A + dA) x = b + db, ||dA|| <= eA, ||db|| <= eb"
    # needs ||r|| <= eA ||x|| + eb (r = dA x - db)
    assert rn <= eA * xn + eb, (
        f"H0 probes under FTZ+DAZ: check_fp_mode {out['check_fp_mode']}, check_eft {out['check_eft']}; "
        f"check() returned kind {chk['kind']} verdict {chk['verdict']} with eps_A = {float(eA)!r}, "
        f"eps_b = {float(eb)!r}, but ||r||_inf = 2^-1000 needs eps_A ||x|| + eps_b >= 2^-1000")


# ----------------------------------------------------------------------------
# Defect 2: silent dtype coercion
# ----------------------------------------------------------------------------

def _int64_case():
    A = np.array([[2 ** 53 + 1]], dtype=np.int64)
    b = np.array([2.0 ** 53])
    x = np.array([1.0])
    # exact forward error for the problem as given: |1 - 2^53 / (2^53 + 1)| = 1 / (2^53 + 1)
    return A, b, x, Fraction(1, 2 ** 53 + 1)


def _longdouble_case():
    A = np.eye(2, dtype=np.longdouble)
    A[0, 0] += np.longdouble(2) ** -60
    b = np.array([1.0, 1.0])
    x = np.array([1.0, 1.0])
    a00 = 1 + Fraction(1, 2 ** 60)
    return A, b, x, abs(1 - 1 / a00)


@pytest.mark.parametrize("make", [_int64_case, _longdouble_case], ids=["int64>2^53", "longdouble"])
def test_non_binary64_input_forward_bound_covers_the_given_problem(make):
    """Defect 2, approximate-inverse route: the established forward bound must cover the exact
    forward error of the problem passed in, or the result must be 'unknown'."""
    if make is _longdouble_case and np.finfo(np.longdouble).nmant <= 52:
        pytest.skip("longdouble is binary64 on this platform")
    A, b, x, true_err = make()
    e = D.check(A, b, x, D.M_AI, claim={"sense": "forward", "eps": 1e-20})
    assert e.kind == "unknown" or Fraction(e.eps) >= true_err, (
        f"input dtype {A.dtype} was coerced to float64: established eps = {e.eps!r} "
        f"(verdict {e.verdict}) below the exact forward error {float(true_err)!r}")


def test_complex_input_not_silently_truncated():
    """Defect 2, Rigal-Gaches route: a complex A loses its imaginary part. For A = [[1+1j]],
    b = [1], x = [1] the exact residual is -1j, so no (dA, db) with norms <= 1e-10 makes x a
    solution; a `pass` of that claim is wrong."""
    A = np.array([[1 + 1j]])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        e = D.check(A, np.array([1.0]), np.array([1.0]), D.M_RG,
                    claim={"sense": "backward", "eps_A": 1e-10, "eps_b": 1e-10})
    assert e.kind == "unknown" or e.verdict != "pass", (
        f"complex A coerced to its real part: kind {e.kind}, verdict {e.verdict}, eps_A = {e.eps_A!r}")
