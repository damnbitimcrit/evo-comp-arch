"""Regression tests for the independent review's emulator findings
(EMU-1 .. EMU-5, 2026-12-02): the analog matvec de-scaling, the analog bound
without program-and-verify, replay `seed+version` of the BLAS-free
low-precision and binary64 kernels, the lowfloat solve's carrier, and the
analog configuration's drift-spread limit.

Each test was run against the code before its fix and failed there (the
result notes of the review-fix pass record how). Exact decisions use
rational arithmetic (fractions.Fraction); statistical acceptance uses the
Clopper-Pearson rule of tests/test_analog.py ("the CP95 lower end <= delta":
the data do not show a failure rate above delta), with sample sizes argued
in each docstring.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
import warnings
from fractions import Fraction

import numpy as np
import pytest

from eca import formalref, mlog
from eca import formats as F
from eca.core.value import f64_value
from eca.emulators.digital64 import engine as D64
from eca.emulators.lowfloat import engine as LF
from eca.engines import loader
from eca.engines.api import Call, ExecContext

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANALOG = os.path.join(ROOT, "eca", "emulators", "analog", "analog.plugin.json")
LOWFLOAT = os.path.join(ROOT, "eca", "emulators", "lowfloat")
E_K = formalref.uncertainty().ERFC_K_SQRT2_UP
NOISE_OFF = dict(sigma_prog=0.0, p_stuck=0.0, nu_mean=0.0, nu_std=0.0, sigma_read=0.0,
                 g_levels=0, program_verify=False)
TINY = 2.0 ** -1074


def analog(**cfg):
    return loader.load_manifest(ANALOG, cfg).instance


def analog_module():
    return sys.modules[type(analog()).__module__]


def exact_row_errors(A, x, y) -> list[Fraction]:
    """|y_i - (A x)_i| exactly (y_i finite)."""
    xf = [Fraction(float(t)) for t in x]
    return [abs(Fraction(float(y[i])) - sum((Fraction(float(a)) * b for a, b in zip(A[i], xf)), Fraction(0)))
            for i in range(A.shape[0])]


def bound_violations(A, x, y, eps) -> int:
    """Elements whose realized error exceeds the attached eps, decided
    exactly. A non-finite y_i violates any finite eps_i (A x is finite here)."""
    bad = 0
    for i in range(A.shape[0]):
        if not np.isfinite(eps[i]):
            continue
        if not np.isfinite(y[i]):
            bad += 1
            continue
        if exact_row_errors(A[i:i + 1], x, y[i:i + 1])[0] > Fraction(float(eps[i])):
            bad += 1
    return bad


# ================================================================== EMU-1 --
@pytest.mark.parametrize("noise", ["off", "defaults"])
def test_emu1_subnormal_max_A_and_large_max_x_through_execute(noise):
    """The reviewer's case through execute(): A is 1 x 8 with two entries
    2^-1074 (so w = max|A| is the least subnormal) and x_0 = 1e300,
    x_1 = (0.3 + 0.01 t) 1e300. Before the fix y = ((c Iq) w) xs lost the
    product (c Iq) w to underflow and max|x| then amplified that error past
    the attached bound in 50/50 calls (worst err/eps 29.9 noise off, 4.37 at
    the defaults). Every one of the 50 calls must now hold, decided exactly
    (noise off: the bound is deterministic; defaults: 50 calls at
    delta = 6.3e-5 each expect 0.003 violations, so one violation already
    fails the CP rule)."""
    cfg = dict(NOISE_OFF, seed=9) if noise == "off" else {"seed": 9}
    e = analog(**cfg)
    bad = 0
    delta = None
    for t in range(50):
        A = np.zeros((1, 8))
        A[0, :2] = TINY
        x = np.zeros(8)
        x[0], x[1] = 1e300, (0.3 + 0.01 * t) * 1e300
        out = e.execute(Call("linalg.matvec", [f64_value(A), f64_value(x)], {}, ExecContext())).outputs[0]
        assert out.bound.kind == "prob.abs"
        delta = out.bound.delta
        bad += bound_violations(A, x, out.denote(), out.bound.eps)
    if noise == "off":
        assert bad == 0
    else:
        assert mlog.proportion_ci(bad, 50)["lo"] <= delta, bad


def test_emu1_descaling_does_not_overflow_before_the_small_factor():
    """The mirror image of the underflow: max|A| = 1e308 and max|x| = 1e-300
    (true y = 8e8). The old order computed (c Iq) w = 8e308 = inf first and
    returned y = inf with a finite bound (3.1e6). The output must now be
    finite and inside the bound, decided exactly."""
    e = analog(**dict(NOISE_OFF, adc_range=1.0))
    A = np.full((1, 8), 1e308)
    x = np.full(8, 1e-300)
    y, lam, det = e.simulate_matvec(A, x, 0)
    assert det["clipped"] == 0
    assert np.all(np.isfinite(y)) and np.all(np.isfinite(lam.eps))
    assert bound_violations(A, x, y, lam.eps) == 0


def test_emu1_extreme_scales_noise_off_exact():
    """Search, not estimation: with every noise source off the per-call
    bound is deterministic, so no element may exceed it. 500 random
    (A, x) pairs of 3 x 6 with scales 2^a (A) and 2^b (x) drawn from five
    regimes, a + b kept where A x is representable: both scales uniform over
    the binary64 exponents; max|A| subnormal with max|x| large (the
    reviewer's underflow); max|A| near the overflow threshold with max|x|
    small (the mirror overflow, same-sign entries so that |A x| nears the
    ADC's full scale); and the same two with A and x swapped. Random signs
    (except in the overflow regimes) and zeros, converters 8 and 12 bits, decided exactly; a
    non-finite output must carry eps = +inf. Before the fix this failed
    (underflow amplified by max|x|, overflow before the small factor)."""
    rng = np.random.default_rng(2026)
    engines = [analog(**dict(NOISE_OFF, dac_bits=b, adc_bits=b, adc_range=r)) for b, r in ((8, 0.25), (12, 1.0))]
    checked = bad = nonfinite_unbounded = 0
    for t in range(500):
        e = engines[t % 2]
        mode = t % 5
        if mode == 0:
            a = int(rng.integers(-1074, 1024))
        elif mode in (1, 3):
            a = int(rng.integers(-1074, -1030))
        else:
            a = int(rng.integers(1018, 1024))
        lo_b, hi_b = max(-1074, -1074 - a), min(1023, 1020 - a)
        if mode == 0:
            b = int(rng.integers(lo_b, hi_b + 1))
        elif mode in (1, 3):
            b = int(rng.integers(max(lo_b, hi_b - 40), hi_b + 1))
        else:
            b = int(rng.integers(lo_b, min(hi_b, lo_b + 60) + 1))
        # the overflow regimes need |A x| near the ADC's full scale: same-sign entries
        lo_u = 0.5 if mode in (2, 4) else -1.0
        A = np.ldexp(rng.uniform(lo_u, 1, (3, 6)), a)
        x = np.ldexp(rng.uniform(lo_u, 1, 6), b)
        if mode in (3, 4):                      # swap the roles of the two scales
            A = np.ldexp(rng.uniform(lo_u, 1, (3, 6)), b)
            x = np.ldexp(rng.uniform(lo_u, 1, 6), a)
        A[rng.random((3, 6)) < 0.2] = 0.0
        y, lam, det = e.simulate_matvec(A, x, 0)
        for i in range(3):
            if not np.isfinite(y[i]) and not np.isinf(lam.eps[i]):
                nonfinite_unbounded += 1
        bad += bound_violations(A, x, y, lam.eps)
        checked += int(np.count_nonzero(np.isfinite(lam.eps)))
    assert checked >= 600, checked
    assert nonfinite_unbounded == 0
    assert bad == 0, bad


def test_emu1_new_descaling_is_bit_identical_to_the_old_order_without_underflow():
    """The fix de-scales as ldexp(((c Iq) mw) mx, ew + ex) with w = mw 2^ew,
    max|x| = mx 2^ex. Scaling by a power of two is exact in the normal
    range, so this equals the old ((c Iq) w) max|x| bit for bit whenever the
    old intermediates neither underflowed nor overflowed [reasoned]; results
    produced before the fix are therefore unchanged. Checked on 200000
    random operand sets in the normal range [computed]."""
    rng = np.random.default_rng(5)
    N = 200_000
    c = 1.0 + rng.random(N) * 3.0
    Iq = rng.uniform(-64.0, 64.0, N)
    w = np.ldexp(rng.uniform(0.5, 1.0, N), rng.integers(-300, 300, N))
    xs = np.ldexp(rng.uniform(0.5, 1.0, N), rng.integers(-300, 300, N))
    old = ((c * Iq) * w) * xs
    mw, ew = np.frexp(w)
    mx, ex = np.frexp(xs)
    new = np.ldexp(((c * Iq) * mw) * mx, ew + ex)
    assert np.array_equal(old, new)


# ================================================================== EMU-2 --
def _verify_off_run(e, T, m, n, seed):
    rng = np.random.default_rng(seed)
    fails = 0
    delta = None
    for t in range(T):
        A = rng.standard_normal((m, n))
        x = rng.standard_normal(n)
        y, lam, det = e.simulate_matvec(A, x, now_ns=0)      # a new matrix: a fresh programming
        assert det["programming_events"] == 1
        delta = lam.delta
        fails += int(bound_violations(A, x, y, lam.eps) > 0)
    return fails, delta


def test_emu2_verify_off_bound_accounts_for_unidentified_stuck_devices():
    """The reviewer's configuration: the defaults except program_verify =
    False (p_stuck stays 1e-3), 32 x 32 Gaussian A, a fresh programming per
    call. Before the fix 36/60 calls violated a bound that claimed
    delta = 2.0e-3 (CP95 [0.465, 0.724]). The bound now carries the
    unidentified devices (binomial tail in delta, worst-case deviation of
    the remaining count in eps), so the CP95 lower end over T = 600 calls
    must be <= the attached delta (3.4e-3 here: 32 E_4 + 32 C(64, 3) 1e-9).
    Power: 6 failures are the first count whose CP lower end (3.7e-3)
    exceeds delta, and a true rate of 5 delta (1.7e-2) gives
    P[Bin(600, 0.0168) >= 6] = 0.94 [computed: eca.mlog.proportion_ci and a
    binomial sum]."""
    e = analog(seed=5, program_verify=False)
    assert e.p.p_stuck == 1e-3
    T = 600
    fails, delta = _verify_off_run(e, T, 32, 32, seed=42)
    ci = mlog.proportion_ci(fails, T)
    assert delta < 1.0
    assert ci["lo"] <= delta, (fails, ci, delta)
    terms = e.last_terms
    assert terms["stuck_unidentified"]["count_bound"] >= 1
    assert terms["stuck_unidentified"]["tail"] > 0


def test_emu2_binomial_tail_bound_is_an_upper_bound_and_t_is_minimal():
    """The per-row tail tau = C(N, t) p^t used for unidentified stuck devices
    bounds P[Bin(N, p) >= t] (union over t-subsets), checked exactly against
    the binomial sum, and t is the least count with tau <= E_k."""
    mod = analog_module()
    for N, p, k in ((64, 1e-3, 4), (16, 0.01, 4), (2, 0.5, 4), (200, 1e-4, 6), (10, 0.0, 4), (1, 1.0, 4)):
        t, tau = mod.stuck_count_bound(N, p, k)
        pf = Fraction(p)
        exact = sum(Fraction(math.comb(N, j)) * pf ** j * (1 - pf) ** (N - j) for j in range(t, N + 1)) \
            if t <= N else Fraction(0)
        assert Fraction(tau) >= exact, (N, p, t, tau, float(exact))
        assert tau <= E_K[k] or t == N + 1
        if t > 1 and p > 0:
            prev = math.comb(N, t - 1) * p ** (t - 1)
            assert prev > E_K[k] * (1 - 1e-12), (N, p, t)


def test_emu2_verify_off_high_stuck_rate_small_array_holds():
    """p_stuck = 0.05 without verify on 6 x 6: about 3.6 stuck devices per
    call, so the deterministic worst case of the count bound is exercised
    (t - 1 = 5 devices per row; delta = 6 E_4 + 6 C(12, 6) 0.05^6 = 4.7e-4).
    The CP rule over T = 4000 calls: 6 failures are the first count whose CP
    lower end (5.5e-4) exceeds delta, and a true rate of 5 delta gives
    P[Bin(4000, 2.3e-3) >= 6] = 0.90 [computed: as above]."""
    e = analog(seed=11, program_verify=False, p_stuck=0.05)
    T = 4000
    fails, delta = _verify_off_run(e, T, 6, 6, seed=77)
    assert e.last_terms["stuck_unidentified"]["count_bound"] >= 2
    ci = mlog.proportion_ci(fails, T)
    assert ci["lo"] <= delta, (fails, ci, delta)


def test_emu2_advisory_names_the_treatment_of_unidentified_devices():
    """The descriptor states how the bound treats stuck devices when
    program_verify is off (the per-call bound's claim must not be false on
    the wire)."""
    d = loader.load_manifest(ANALOG, {"program_verify": False}).descriptor
    txt = json.dumps(d["advisory"]["derived_error_model"]).lower()
    assert "unidentified stuck" in txt and "binomial" in txt


# ================================================================== EMU-3 --
_KERNEL_SCRIPT = r"""
import hashlib, sys
sys.path.insert(0, sys.argv[1])
import numpy as np
from eca import formats
from eca.emulators.lowfloat import engine as LF
from eca.emulators.digital64 import engine as D64
rng = np.random.default_rng(0)
out = []
for f in ("bf16", "f32"):
    A = formats.round_to(rng.standard_normal((64, 300)), f)
    x = formats.round_to(rng.standard_normal(300), f)
    B = formats.round_to(rng.standard_normal((300, 40)), f)
    out.append(LF.k_matvec(A, x)[0].tobytes())
    out.append(LF.k_matmul(A, B)[0].tobytes())
A = rng.standard_normal((64, 300)); x = rng.standard_normal(300); B = rng.standard_normal((300, 40))
out.append(D64.k_matvec(A, x)[0].tobytes())
out.append(D64.k_matmul(A, B)[0].tobytes())
print(" ".join(hashlib.sha256(o).hexdigest()[:16] for o in out))
"""


def test_emu3_matvec_matmul_bits_do_not_depend_on_blas_dispatch_or_threads(tmp_path):
    """replay seed+version means the same inputs and implementation.version
    give the same bits (eca.engine 7), and implementation.version names only
    the NumPy version. Before the fix lowfloat and digital64 matvec/matmul
    went through OpenBLAS, whose kernel (OPENBLAS_CORETYPE) and thread count
    changed the output bits on this host (bf16 k_matvec b35de714 vs
    109a2617 under Prescott). The kernels must now give identical bits in
    subprocesses with other kernels and thread counts."""
    script = tmp_path / "k.py"
    script.write_text(_KERNEL_SCRIPT)
    envs = [{}, {"OPENBLAS_CORETYPE": "Prescott"}, {"OPENBLAS_CORETYPE": "Sandybridge", "OPENBLAS_NUM_THREADS": "1"},
            {"OPENBLAS_NUM_THREADS": "1"}, {"OPENBLAS_CORETYPE": "Haswell", "OPENBLAS_NUM_THREADS": "4"}]
    got = []
    for extra in envs:
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENBLAS_")}
        env.update(extra)
        r = subprocess.run([sys.executable, "-I", str(script), ROOT], env=env, capture_output=True, text=True,
                           timeout=300)
        assert r.returncode == 0, r.stderr
        got.append(r.stdout.strip())
    assert len(set(got)) == 1, dict(zip([json.dumps(e) for e in envs], got))


def _lr_sum32(products):
    s = np.float32(products[0])
    for p in products[1:]:
        s = np.float32(s + np.float32(p))
    return s


def test_emu3_lowfloat_kernels_use_the_documented_canonical_order():
    """lowfloat matvec: every product rounded to binary32, then summed left
    to right in binary32 (the order the README and replay rely on), checked
    against a scalar NumPy float32 loop; matmul column j is the matvec of
    B[:, j] bit for bit."""
    rng = np.random.default_rng(3)
    for f in ("bf16", "f16", "f32", "e4m3"):
        A = F.round_to(rng.standard_normal((7, 23)) * 8, f)
        x = F.round_to(rng.standard_normal(23) * 8, f)
        y, _ = LF.k_matvec(A, x)
        for i in range(7):
            prods = [np.float32(np.float32(a) * np.float32(b)) for a, b in zip(A[i], x)]
            assert y[i].tobytes() == _lr_sum32(prods).tobytes(), (f, i)
        B = F.round_to(rng.standard_normal((23, 5)), f)
        C, _ = LF.k_matmul(A, B)
        for j in range(5):
            assert C[:, j].tobytes() == LF.k_matvec(A, B[:, j])[0].tobytes()


def test_emu3_digital64_kernels_use_the_documented_canonical_order():
    """digital64 matvec: binary64 products summed left to right (Python
    float arithmetic is the oracle: IEEE binary64, round to nearest); matmul
    column j is the matvec of B[:, j] bit for bit."""
    rng = np.random.default_rng(4)
    A = rng.standard_normal((9, 31))
    x = rng.standard_normal(31)
    y, _ = D64.k_matvec(A, x)
    for i in range(9):
        s = float(A[i, 0]) * float(x[0])
        for j in range(1, 31):
            s = s + float(A[i, j]) * float(x[j])
        assert y[i] == s and math.copysign(1.0, y[i]) == math.copysign(1.0, s)
    B = rng.standard_normal((31, 4))
    C, _ = D64.k_matmul(A, B)
    for j in range(4):
        assert C[:, j].tobytes() == D64.k_matvec(A, B[:, j])[0].tobytes()


# ================================================================== EMU-4 --
def _lf(inst):
    return loader.load_manifest(os.path.join(LOWFLOAT, f"{inst}.plugin.json")).instance


def _refused(eng):
    return type(eng).execute.__globals__["InputRefused"]


@pytest.mark.parametrize("inst", ["fp16", "fp8-e4m3", "bf16", "fp32"])
def test_emu4_solve_outside_the_carrier_is_refused_not_crashed(inst):
    """A solution the carrier cannot hold (fp16/fp8 carried in f16: 1e6;
    bf16/fp32: 1e60) must raise the engine's InputRefused naming
    params.out = 'f64', not a bare ValueError from the carrier codec; with
    out = 'f64' the same call returns the scaled solution."""
    e = _lf(inst)
    if inst in ("fp16", "fp8-e4m3"):
        A, b = np.eye(3) * 1e-3, np.array([1e3, 1.0, 3.0])          # the reviewer's case: x ~ 1e6
    else:
        A, b = np.eye(3) * 1e-30, np.array([1e60, 1e30, 3e30])      # x ~ 1e90
    A, b = f64_value(A), f64_value(b)
    with pytest.raises(_refused(e), match="out"):
        e.execute(Call("linalg.solve", [A, b], {}))
    r = e.execute(Call("linalg.solve", [A, b], {"out": "f64"}))
    assert r.outputs[0].repr.etype == "f64" and np.all(np.isfinite(r.outputs[0].denote()))


def test_emu4_solve_underflow_below_the_carrier_is_refused():
    """The other side of the carrier range: x = 2^-31 is on the fp16 grid
    times a power of two but below binary16's least subnormal (2^-24), so
    it cannot be carried exactly: refused, and returned exactly with
    out = 'f64'."""
    e = _lf("fp16")
    A = f64_value(np.eye(2) * 2.0 ** 12)
    b = f64_value(np.array([2.0 ** -19, 1.0]))
    with pytest.raises(_refused(e)):
        e.execute(Call("linalg.solve", [A, b], {}))
    x = e.execute(Call("linalg.solve", [A, b], {"out": "f64"})).outputs[0].denote()
    assert x[0] == 2.0 ** -31 and x[1] == 2.0 ** -12


@pytest.mark.parametrize("inst", ["fp16", "bf16"])
def test_emu4_exported_factors_follow_out(inst):
    """export_factors: U = triu(LU) sA can leave the carrier's range for a
    large A (here 2^20 diag(1, 2, 4) for fp16, 2^200 diag(1, 2, 4) for
    bf16). With out = 'carrier' that is refused (InputRefused, not a bare
    ValueError); with out = 'f64' x, L and U come back in binary64 and
    P A = L U holds exactly for this diagonal A."""
    e = _lf(inst)
    s = 2.0 ** 20 if inst == "fp16" else 2.0 ** 200
    A = f64_value(np.diag([s, 2 * s, 4 * s]))
    b = f64_value(np.array([s, s, s]))
    with pytest.raises(_refused(e)):
        e.execute(Call("linalg.solve", [A, b], {"export_factors": True}))
    x, L, U, P = e.execute(Call("linalg.solve", [A, b], {"export_factors": True, "out": "f64"})).outputs
    assert x.repr.etype == L.repr.etype == U.repr.etype == "f64"
    perm = P.data.astype(int)
    assert np.array_equal(L.denote() @ U.denote(), A.denote()[perm])


# ================================================================== EMU-5 --
@pytest.mark.parametrize("cfg", [{"nu_std": 1.0, "max_age_s": 1e12}, {"nu_std": 0.9, "max_age_s": 1e12}])
def test_emu5_config_with_overflowing_drift_moments_is_refused(cfg):
    """nu_std ln(max_age_s) = 27.6 made the descriptor derivation raise
    OverflowError (math.exp), and 24.9 loaded with 'invalid value
    encountered in divide' (kappa = NaN, max(1, NaN) = 1.001). Both must be
    refused by the configuration check with a ValueError, with no warning."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        with pytest.raises(ValueError, match="nu_std"):
            loader.load_manifest(ANALOG, cfg)


def test_emu5_largest_allowed_drift_spread_derives_a_finite_descriptor_without_warnings():
    """At the configuration limit (nu_std ln(max_age_s / t0) = RS_MAX) the
    descriptor derives without warnings and states a finite sigma_rel; just
    above it the configuration is refused."""
    mod = analog_module()
    age = 1e6
    nu = mod.RS_MAX / math.log(age)
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        d = loader.load_manifest(ANALOG, {"nu_std": nu, "max_age_s": age}).descriptor
    s = d["advisory"]["derived_error_model"]["relative_part"]["sigma_rel"]
    assert math.isfinite(s) and s > 0
    with pytest.raises(ValueError):
        loader.load_manifest(ANALOG, {"nu_std": nu * (1 + 1e-9), "max_age_s": age})


def test_emu5_moment_helpers_state_nothing_instead_of_overflowing():
    """Called directly beyond the configuration limit, the moment and skew
    helpers return +inf (state nothing) without raising or warning."""
    mod = analog_module()
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        assert mod._skew_cached(0.0, 20.0, 4) == math.inf
        assert mod._skew_cached(0.02, 27.0, 1) == math.inf
        mean, sd = mod.device_moments(0.02, 0.05, 1.0, 27.6, 1.0)
        assert sd == math.inf and not math.isnan(mean)


def test_emu5_skew_factor_validated_up_to_rs_max():
    """RS_MAX = 8 is where the configuration check draws the line, so the
    skew factor must be right up to there: the engine's quadrature agrees
    with the independent mpmath reference of tests/test_analog.py to 1e-6
    relative at 1.2 j sd (j = 1, 4, 8), and the mpmath tail at j kappa sd is
    <= E_j for the levels checked, at drift spreads 2, 4, 5 and 8 with
    programming noise 0, 0.02, 0.1 and 0.25 (the earlier grid stopped at
    rs = 0.2)."""
    from test_analog import _mp_device_tail
    mod = analog_module()
    assert mod.RS_MAX == 8.0
    for sigma, rs in ((0.0, 2.0), (0.02, 4.0), (0.1, 5.0), (0.25, 8.0), (0.0, 8.0)):
        s2 = rs * rs
        m1 = math.exp(s2 / 2)
        sd = math.sqrt(math.exp(s2) * (sigma * sigma * math.exp(s2) + math.expm1(s2)))
        for j in (1, 4, 8):
            T = 1.2 * j * sd
            got = float(mod.device_tails(sigma, rs, np.array([T]), m1)[0])
            want = float(_mp_device_tail(sigma, rs, T))
            assert abs(got - want) <= 1e-6 * want, (sigma, rs, j, got, want)
        for k, levels in ((1, (1, 4, 8)), (4, (4, 8))):
            kap = mod.skew_factor(sigma, rs, k)
            assert math.isfinite(kap) and kap >= 1.0
            for j in levels:
                assert _mp_device_tail(sigma, rs, j * kap * sd) <= E_K[j], (sigma, rs, k, j)
