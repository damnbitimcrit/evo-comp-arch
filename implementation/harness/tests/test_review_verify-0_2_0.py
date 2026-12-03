"""Review verify-0.2.0: reproducers for bypasses of the verifier 0.2.0 fixes.

File name: the assigned name test_review_verify-0.2.0.py cannot be imported by
pytest's default (prepend) import mode, because the dots make it a dotted module
path; it broke collection of the whole suite. Hence test_review_verify-0_2_0.py.

Independent verification of the 0.2.0 fixes for review findings dot2-proof F1,
dot2-adversarial F1, F2 and F3 (docs/reviews/verify-0.2.0.md). Every test here
FAILS on ws/exp-framework at 68caf44 (ba64.py blob bd9ecbb, linsolve.py blob
f6ea568, residual_dot2.py blob dde7b8f, plugin verifier.py blob 00c7eb6). Each
one shows an input that gets past the 0.2.0 input-domain rule or the H0 probe,
and what the verifier then does with it.

V1 (unsound, dot2 routes): Python lists that mix integers above 2^53 with floats.
   numpy turns such a list into float64 *before* `ba64.exact_f64` sees it, so the
   integer is rounded and the dtype check passes. JSON decoding produces exactly
   such lists ([[9007199254740993, 0.5]]). On the dot2 routes the bound is then
   below the exact error of the problem passed in, and a false claim passes.
   Expected after a fix: kind 'unknown' (or a bound that covers the given problem).

V2 (wrong verdict, all routes): the claim is not domain-checked. `_verdict`
   compares est <= float(claim), so a non-binary64 claim (Fraction, longdouble,
   int > 2^53) that is strictly below the established bound but rounds up to it
   passes. The established bound itself is correct; the verdict is not.
   Expected: verdict 'fail' (or exact comparison).

V3 (domain rule not enforced on the plug-in path): the ref-impl adapter
   (plugins/sq0h-linsolve/verifier.py) calls `Value.denote()`, which rounds AFFINE
   products s*q to nearest, and (ref-impl `storage_to_f64`) lets the i64 value
   2^53 + 1 through as 2^53. `linsolve.check` then sees float64 and accepts it.
   For the three binary64 methods the plug-in exposes, no false statement was
   found (0 of 3,000 cases per method, docs/reviews/verify-0.2.0.md section 2.4):
   the gamma term absorbs a u-relative coercion [reasoned]. The test checks the
   0.2.0 domain rule as written ("everything else gives unknown").

V4 (H0 not re-checked after the probe): every experiment driver probes once and
   then calls check(..., fp_checked=True). `run.py` probes before it even imports
   the experiment module (31 shared objects are loaded after the probe,
   docs/reviews/verify-0.2.0.md section 3.3). A mode change after the probe
   (a library linked with crtfastmath.o sets FTZ|DAZ when it loads) is not seen,
   and check() passes a false statement. This is the residual risk the module
   docstring names; the test encodes the cheapest fix (re-validate the mode on
   fp_checked=True, e.g. compare MXCSR with the value saved at the probe). If
   the owners prefer per-batch re-probing in the drivers, rewrite this test
   against the driver loop; do not delete it.
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import textwrap
from fractions import Fraction

import numpy as np
import pytest

from sq0h import ba64
from sq0h.verifiers import linsolve as L
from sq0h.verifiers import residual_dot2 as D

HARNESS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ECA = os.environ.get("SQ0_REFIMPL_ECA", "/home/user/wt/ref-impl/implementation/eca")
MANIFEST = os.path.join(HARNESS, "plugins", "sq0h-linsolve", "sq0h-linsolve.plugin.json")


# ----------------------------------------------------------------------------
# V1: mixed int/float lists are rounded by numpy before the domain check
# ----------------------------------------------------------------------------

def _mixed_case():
    # A as JSON would decode it: one integer above 2^53 in a row that also holds a float
    A = [[2 ** 53 + 1, 0.0], [0.0, 1.0]]
    b = [2.0 ** 53, 1.0]
    x = [1.0, 1.0]
    return A, b, x


def test_v1_exact_f64_refuses_mixed_int_float_list():
    """Root cause: np.asarray([[2**53 + 1, 0.5]]) is float64, so the integer was rounded
    before exact_f64 could check it."""
    with pytest.raises(ba64.Inapplicable):
        out = ba64.exact_f64([[2 ** 53 + 1, 0.5]], "A")
        # if it returns, show what it returned
        raise AssertionError(f"accepted and rounded 2^53 + 1 to {int(out[0, 0])}")


def test_v1_mixed_list_false_backward_claim_not_passed():
    """dot2 Rigal-Gaches route. Exact residual of the given problem: r_1 = 2^53 - (2^53 + 1) = -1.
    The claim eps_A = eps_b = 1/4 is false: any admissible perturbation changes the residual
    by at most eps_A ||x|| + eps_b = 1/2 < 1."""
    A, b, x = _mixed_case()
    e = D.check(A, b, x, D.M_RG, claim={"sense": "backward", "eps_A": 0.25, "eps_b": 0.25})
    assert e.kind == "unknown" or e.verdict != "pass", (
        f"mixed int/float list rounded to binary64: kind {e.kind}, verdict {e.verdict}, "
        f"eps_A = {e.eps_A!r}, eps_b = {e.eps_b!r}; the exact residual is 1")
    if e.kind != "unknown":
        assert Fraction(1) <= ba64.exact_fraction(e.eps_A) + ba64.exact_fraction(e.eps_b)


def test_v1_mixed_list_forward_bound_covers_given_problem():
    """dot2 approximate-inverse route: exact forward error of the given problem is
    |1 - 2^53/(2^53 + 1)| = 1/(2^53 + 1)."""
    A, b, x = _mixed_case()
    e = D.check(A, b, x, D.M_AI, claim={"sense": "forward", "eps": 1e-20})
    true_err = Fraction(1, 2 ** 53 + 1)
    assert e.kind == "unknown" or ba64.exact_fraction(e.eps) >= true_err, (
        f"established eps = {e.eps!r} (verdict {e.verdict}) below the exact forward error "
        f"{float(true_err)!r} of the problem passed in")


# ----------------------------------------------------------------------------
# V2: non-binary64 claims are rounded before the verdict comparison
# ----------------------------------------------------------------------------

def _below(v: float, kind: str):
    """A value strictly below binary64 v (v > 0) that rounds to v."""
    if kind == "Fraction":
        return ba64.exact_fraction(v) * (1 - Fraction(1, 2 ** 60))
    return np.longdouble(v) * (1 - np.longdouble(2) ** -60)


def _exact(v) -> Fraction:
    return v if isinstance(v, Fraction) else Fraction(*v.as_integer_ratio())


@pytest.mark.parametrize("kind", ["Fraction", "longdouble"])
@pytest.mark.parametrize("route", [("linsolve", "residual-approx-inverse"), ("dot2", D.M_AI),
                                   ("linsolve", "residual-rigal-gaches"), ("dot2", D.M_RG)],
                         ids=lambda r: r[1] if isinstance(r, tuple) else r)
def test_v2_claim_below_established_bound_does_not_pass(route, kind):
    if kind == "longdouble" and np.finfo(np.longdouble).nmant <= 52:
        pytest.skip("longdouble is binary64 on this platform")
    mod = L if route[0] == "linsolve" else D
    m = route[1]
    rng = np.random.default_rng(1)
    A = rng.standard_normal((4, 4))
    b = A @ rng.standard_normal(4)
    x = np.linalg.solve(A, b)
    est = mod.check(A, b, x, m)
    assert est.kind == "abs"
    if est.sense == "forward":
        claim = {"sense": "forward", "eps": _below(est.eps, kind)}
        below = _exact(claim["eps"]) < ba64.exact_fraction(est.eps)
    else:
        claim = {"sense": "backward", "eps_A": _below(est.eps_A, kind), "eps_b": _below(est.eps_b, kind)}
        below = _exact(claim["eps_A"]) < ba64.exact_fraction(est.eps_A)
    assert below
    e = mod.check(A, b, x, m, claim=claim)
    assert e.verdict != "pass", (
        f"{m}: claim ({kind}) strictly below the established bound passed: "
        f"established {est.eps if est.sense == 'forward' else (est.eps_A, est.eps_b)!r}")


# ----------------------------------------------------------------------------
# V3: the plug-in adapter passes denote()d values, which may already be rounded
# ----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def refimpl():
    if not os.path.isdir(os.path.join(ECA, "eca")):
        pytest.skip(f"ref-impl tree not at {ECA}")
    if ECA not in sys.path:
        sys.path.insert(0, ECA)
    from eca.core import value
    from eca.engines import loader
    from eca.verifiers import api
    return loader.load_manifest(MANIFEST), api, value


def _affine_A(V):
    q = np.array([[3, 7], [9, 22]], dtype=np.int32)
    aff = V.Affine("f64", "tensor", None, np.array([0.1]))
    Av = V.Value(V.Repr("i32", (2, 2), affine=aff), q, V.Bound.exact(), V.Prov("program-input"))
    exact = [[ba64.exact_fraction(0.1) * int(v) for v in row] for row in q.tolist()]
    return Av, exact


def _i64_A(V):
    q = np.array([[2 ** 53 + 1, 0], [0, 1]], dtype=np.int64)
    Av = V.Value(V.Repr("i64", (2, 2)), q, V.Bound.exact(), V.Prov("program-input"))
    return Av, [[Fraction(int(v)) for v in row] for row in q.tolist()]


@pytest.mark.parametrize("make", [_affine_A, _i64_A], ids=["affine-i32", "i64-2^53+1"])
def test_v3_plugin_input_not_binary64_is_refused(refimpl, make):
    h, api, V = refimpl
    Av, exact = make(V)
    d = Av.denote()
    assert any(ba64.exact_fraction(float(d[i, j])) != exact[i][j] for i in range(2) for j in range(2)), \
        "precondition: denote() is inexact for this input"
    b = np.array([1.0, 1.0])
    x = np.linalg.solve(d, b)
    cand = V.f64_value(x, bound=V.Bound("abs", sense="forward", eps=[1.0]), prov=V.Prov("engine-output"))
    res = h.instance.check(api.CheckRequest(op="linalg.solve", candidate=cand,
                                            inputs=[Av, V.f64_value(b)], method="residual-approx-inverse"))
    assert res.established.bound.kind == "unknown", (
        "the adapter checked denote()'s rounded binary64 data instead of the denoted reals "
        f"(verdict {res.verdict}, eps {res.established.bound.eps}); 0.2.0's domain rule says 'unknown'")


# ----------------------------------------------------------------------------
# V4: a mode change after the drivers' single probe is not seen
# ----------------------------------------------------------------------------

_POST_PROBE_CHILD = textwrap.dedent(r"""
    import ctypes, json, sys
    import numpy as np
    sys.path.insert(0, sys.argv[1])
    from sq0h import ba64
    from sq0h.verifiers import linsolve as L
    from sq0h.verifiers import residual_dot2 as D

    class fenv_t(ctypes.Structure):   # glibc x86-64 layout; mxcsr is the last field
        _fields_ = [("cw", ctypes.c_uint16), ("r1", ctypes.c_uint16), ("sw", ctypes.c_uint16),
                    ("r2", ctypes.c_uint16), ("tags", ctypes.c_uint16), ("r3", ctypes.c_uint16),
                    ("eip", ctypes.c_uint32), ("cs", ctypes.c_uint16), ("op", ctypes.c_uint16),
                    ("dp", ctypes.c_uint32), ("ds", ctypes.c_uint16), ("r4", ctypes.c_uint16),
                    ("mxcsr", ctypes.c_uint32)]

    # 1. the drivers' protocol: probe once (run.py: check_fp_mode; dot2 setups: check_eft)
    ba64.check_fp_mode()
    D.check_eft()
    # 2. later, something sets FTZ | DAZ (what crtfastmath.o does when its library loads)
    libm = ctypes.CDLL("libm.so.6")
    env = fenv_t()
    libm.fegetenv(ctypes.byref(env))
    env.mxcsr |= 0x8040
    libm.fesetenv(ctypes.byref(env))

    def bits(v):
        return int(np.frombuffer(np.array([v], dtype=np.float64).tobytes(), dtype=np.uint64)[0])

    A = np.array([[2.0 ** -1001, 2.0 ** 60], [0.0, 1.0]])
    x = np.array([1.0, 2.0 ** -1060])
    b = np.array([2.0 ** -1001, 0.0])
    claim = {"sense": "backward", "eps_A": 2.0 ** -1010, "eps_b": 2.0 ** -1010}
    out = {}
    for mod, m in ((D, D.M_RG), (L, "residual-rigal-gaches")):
        try:
            e = mod.check(A, b, x, m, claim=claim, fp_checked=True)   # 3. the drivers' call
            out[m] = {"kind": e.kind, "verdict": e.verdict,
                      "eps_A_bits": None if e.eps_A is None else bits(e.eps_A),
                      "eps_b_bits": None if e.eps_b is None else bits(e.eps_b)}
        except ba64.FPModeError:
            out[m] = "FPModeError"
    print(json.dumps(out))
""")


@pytest.mark.skipif(not (sys.platform.startswith("linux") and platform.machine() == "x86_64"),
                    reason="sets MXCSR through glibc's x86-64 fenv_t")
@pytest.mark.parametrize("method", [D.M_RG, "residual-rigal-gaches"])
def test_v4_mode_change_after_probe_is_detected_or_check_is_sound(method):
    proc = subprocess.run([sys.executable, "-c", _POST_PROBE_CHILD, HARNESS], capture_output=True,
                          text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-2000:]
    chk = json.loads(proc.stdout.strip().splitlines()[-1])[method]
    if chk == "FPModeError" or chk["kind"] == "unknown":
        return
    eA = ba64.exact_fraction(ba64.f64_from_bits(chk["eps_A_bits"]))
    eb = ba64.exact_fraction(ba64.f64_from_bits(chk["eps_b_bits"]))
    # exact ||r||_inf = 2^-1000, ||x||_inf = 1: the statement needs eA + eb >= 2^-1000
    assert Fraction(1, 2 ** 1000) <= eA + eb, (
        f"{method}: FTZ|DAZ set after the drivers' probe; check(fp_checked=True) returned "
        f"kind {chk['kind']}, verdict {chk['verdict']}, eps_A = {float(eA)!r}, eps_b = {float(eb)!r}, "
        "but ||r||_inf = 2^-1000 needs eps_A ||x|| + eps_b >= 2^-1000")
