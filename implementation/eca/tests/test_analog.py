"""Tests of the analog in-memory-computing engine emulator
(eca/emulators/analog/).

All randomness is seeded (engine `seed` config and the test's own
numpy Generators). Statistical tests state their sample sizes and why, and
judge rates with Clopper-Pearson intervals (eca.mlog.proportion_ci) and
medians with order-statistic intervals (eca.mlog.median_ci). Acceptance
intervals are fixed from the model before running, never tuned.

Prototype limit: every "device" here is the emulator's noise model; these
tests check that the emulator does what its model and its bound say, not
that the model matches any physical crossbar.
"""
from __future__ import annotations

import json
import math
import os
from fractions import Fraction

import numpy as np
import pytest

from eca import formalref, mlog
from eca.boundary import EngineSession
from eca.contracts import descriptors as D
from eca.core import ba64
from eca.core.value import Value, f64_value
from eca.engines import loader
from eca.engines.api import Call, ExecContext

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_DIR = os.path.join(os.path.dirname(HERE), "eca", "emulators", "analog")
MANIFEST = os.path.join(PLUGIN_DIR, "analog.plugin.json")
E_K = formalref.uncertainty().ERFC_K_SQRT2_UP
S = 1_000_000_000          # ns per second of virtual device time

NOISE_OFF = dict(sigma_prog=0.0, p_stuck=0.0, nu_mean=0.0, nu_std=0.0, sigma_read=0.0,
                 g_levels=0, program_verify=False)
# converters fine enough to isolate a noise source; ADC range 2 x full scale
# so that no output clips (|I| <= n g_max without noise)
FINE = dict(dac_bits=40, adc_bits=40, adc_range=2.0)


def _digest_available() -> bool:
    try:
        f64_value(np.zeros(2)).digest()
        return True
    except Exception:
        return False


needs_digest = pytest.mark.skipif(
    not _digest_available(),
    reason="Value.digest() needs eca.contracts.xf (the codec is being written by another agent); "
           "engine outputs carry PROV.INPUTS = input digests, so execute() cannot run without it")


def engine(base: dict | None = None, **cfg):
    """A fresh engine instance, through the real loader (describe + the
    eca.engine draft.1 document check); `cfg` overrides `base`."""
    return loader.load_manifest(MANIFEST, dict(base or {}, **cfg)).instance


def exact_errors(A, x, y) -> list[Fraction]:
    """|y_i - (A x)_i| in exact rational arithmetic."""
    A = np.asarray(A, dtype=np.float64)
    x = np.asarray(x, dtype=np.float64)
    xf = [Fraction(float(t)) for t in x]
    out = []
    for i in range(A.shape[0]):
        s = sum((Fraction(float(a)) * b for a, b in zip(A[i], xf)), Fraction(0))
        out.append(abs(Fraction(float(y[i])) - s))
    return out


def violations(A, x, y, eps) -> np.ndarray:
    """Boolean per element: |y_i - (A x)_i| > eps_i, decided exactly. A
    binary64 screen settles the clear cases (|fl(Ax) - Ax| <= gamma_n |A||x|
    + n eta for the canonical sum, uncertainty spec 6.2); ambiguous elements
    are decided in rational arithmetic."""
    A = np.asarray(A, dtype=np.float64)
    x = np.asarray(x, dtype=np.float64)
    m, n = A.shape
    r = ba64.matvec_rn(A, x)
    ref_err = ba64.add_up(ba64.mul_up(ba64.gamma_up(n + 2), ba64.matvec_up(np.abs(A), np.abs(x))),
                          (n + 2) * 2.0 ** -1074)
    d = np.abs(y - r)
    hi = ba64.add_up(ba64.mul_up(d, 1.0 + 2.0 ** -51), ref_err)
    lo = d * (1.0 - 2.0 ** -51) - ref_err
    out = np.zeros(m, dtype=bool)
    for i in range(m):
        if not np.isfinite(eps[i]) or hi[i] <= eps[i]:
            continue
        if lo[i] > eps[i]:
            out[i] = True
            continue
        out[i] = exact_errors(A[i:i + 1], x, y[i:i + 1])[0] > Fraction(float(eps[i]))
    return out


def chi2_interval(N: int, alpha: float) -> tuple[float, float]:
    """Two-sided (1 - alpha) interval for chi2_N / N, from mpmath's
    regularized incomplete gamma (bisection)."""
    import mpmath
    mpmath.mp.dps = 30

    def cdf(v):
        return mpmath.gammainc(N / 2.0, 0, v * N / 2.0, regularized=True)

    def q(p):
        lo, hi = 0.0, 4.0
        for _ in range(80):
            mid = (lo + hi) / 2
            if cdf(mid) < p:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2
    return q(alpha / 2), q(1 - alpha / 2)


def z_two_sided(alpha: float) -> float:
    import mpmath
    return float(mpmath.sqrt(2) * mpmath.erfinv(1 - alpha))


def _slow_selected(request) -> bool:
    """Slow tests run only with -m slow (or ECA_RUN_SLOW=1), as elsewhere in tests/."""
    expr = request.config.getoption("-m") or ""
    return ("slow" in expr and "not slow" not in expr) or os.environ.get("ECA_RUN_SLOW") == "1"


# ====================================================================== loader --
def test_descriptor_valid_and_loadable_via_loader():
    """The plug-in loads through eca.engines.loader (manifest -> describe ->
    vendored eca.engine draft.1 document check) and through discovery.
    Catches: a descriptor field outside the schema (E_UNKNOWN_CRITICAL), a
    wrong id convention, a manifest the loader refuses."""
    h = loader.load_manifest(MANIFEST)
    d = h.descriptor
    assert D.check_document(d) is None
    assert d["id"] == D.component_id("analog") and d["name"] == "analog"
    assert d["implementation"] == {"lineage": "sq0-ref-impl", "version": D.implementation_version()}
    assert d["trust_domain"] == "local" and d["contracts"] == D.CONTRACTS_ENGINE
    assert d["substrate"] == "emulator:analog"
    ops = {e["op"]: e for e in d["operations"]}
    assert set(ops) == {"linalg.matvec", "linalg.solve"}
    for e in ops.values():
        assert e["replay"] == "log-required"          # physical noise cannot be replayed
        assert e["verification_hooks"] == []
        assert e["error_model"]["provenance"] == "claimed"
        assert e["cost_model"]["kind"] == "upper" and e["cost_model"]["provenance"] == "claimed"
    # gaussian-noise with sigma_abs 0 would under-state full-scale terms (F-A1):
    # the family is unknown and the derived model is stated in advisory.
    assert ops["linalg.matvec"]["error_model"]["family"] == "unknown"
    assert d["advisory"]["derived_error_model"]["relative_part"]["sigma_rel"] > 0
    assert ops["linalg.solve"]["error_model"]["family"] == "unknown"
    assert ops["linalg.solve"]["preconditions"] == ["square", "nonsingular"]
    assert D.cap("gaussian-noise", "claimed") == "claimed"
    reg = loader.discover()
    assert not [r for r in reg.refused if "analog" in r.path]
    assert reg.by_name("analog").id == D.component_id("analog")
    # a second instance from the same plug-in gets its own id
    h2 = loader.load_manifest(MANIFEST, {"instance": "analog-b"})
    assert h2.id == D.component_id("analog-b") and h2.id != h.id


def test_config_refuses_unknown_and_out_of_range():
    """A typo in an override must not run silently with defaults."""
    for bad in ({"sigma_prgo": 0.1}, {"k_sigma": 9}, {"g_levels": 1}, {"adc_bits": 1},
                {"p_stuck": 1.5}, {"program_verify": 1}, {"max_age_s": 0.0},
                {"sigma_prog": 0.26}, {"sigma_prog": float("nan")}, {"seed": -1}):
        with pytest.raises(ValueError):
            engine(**bad)


def test_descriptor_derived_from_noise_parameters_and_never_states_the_seed():
    """describe() derives the matvec error model from the noise parameters
    (sigma_rel changes with sigma_prog, nu_std, max_age_s and compensation)
    and states nothing about the emulator: two seeds give byte-identical
    descriptors; no seed value or RNG name appears. Catches: a hard-coded
    error model; leaking the emulator seed or generator into the descriptor
    (DESIGN section 6)."""

    def desc(**cfg):
        return loader.load_manifest(MANIFEST, cfg).descriptor

    def srel(**cfg):
        # The derived model lives in advisory.derived_error_model since the
        # family became 'unknown' (F-A1: draft.1's gaussian-noise cannot state
        # the full-scale terms, so stating it would under-state the error).
        return desc(**cfg)["advisory"]["derived_error_model"]["relative_part"]["sigma_rel"]

    a, b = srel(sigma_prog=0.01), srel(sigma_prog=0.03)
    assert a < b
    assert srel(nu_std=0.0) < srel(nu_std=0.02)
    assert srel(max_age_s=10.0) < srel(max_age_s=1e5)
    assert srel(drift_compensation=True) < srel(drift_compensation=False)
    # with drift off sigma_rel is sigma_prog (up to the stated libm margins)
    s0 = srel(sigma_prog=0.03, nu_mean=0.0, nu_std=0.0)
    assert 0.03 <= s0 <= 0.03 * (1 + 1e-10) + 1e-15
    em = [e for e in desc()["operations"] if e["op"] == "linalg.matvec"][0]["error_model"]
    assert em == {"family": "unknown", "provenance": "claimed"}     # F-A1: no false claim on the wire
    d1 = json.dumps(desc(seed=918273645), sort_keys=True)
    d2 = json.dumps(desc(seed=1), sort_keys=True)
    assert d1 == d2
    low = d1.lower()
    for word in ("seed", "pcg", "rng", "generator", "philox", "mt19937", "918273645", "numpy.random"):
        assert word not in low, word


def test_descriptor_sigma_rel_bounds_every_age():
    """The descriptor's sigma_rel must bound |E[D]| + kappa sd(D) at every
    age up to max_age_s (it is an a-priori statement; kappa the skew factor
    over all C9b levels), with and without compensation. Catches:
    evaluating the envelope at the wrong end, or a non-monotone mean (no
    compensation) taken at L_max only."""
    mod = _engine_module()
    for comp in (True, False):
        for nu_m, nu_s in ((0.05, 0.01), (0.1, 0.05), (0.0, 0.03), (0.02, 0.0)):
            _, _, p = mod.parse_config({"drift_compensation": comp, "nu_mean": nu_m, "nu_std": nu_s,
                                        "max_age_s": 1e5})
            env, _ = mod.sigma_rel_envelope(p)
            for age in np.concatenate([[0.0, 0.5, 1.0], np.geomspace(1.0, 1e5, 30)]):
                tau = max(age, 1.0)
                L = math.log(tau)
                c = tau ** nu_m if comp else 1.0
                mean, sd = mod.device_moments(p.sigma_prog, nu_m, nu_s, L, c)
                kap = mod.skew_factor(p.sigma_prog, nu_s * L, 1)
                assert mean + kap * sd <= env * (1 + 1e-12), (comp, nu_m, nu_s, age)


def test_erfc_vec_accuracy():
    """The vectorized erfc used by the skew factor has relative error <=
    1.2e-7 (ERFC_REL_ERR) against math.erfc on [-6, 26.5], 200001 points.
    Catches a mistyped coefficient."""
    mod = _engine_module()
    x = np.linspace(-6, 26.5, 200001)
    ref = np.array([math.erfc(v) for v in x])
    rel = np.abs(mod.erfc_vec(x) - ref) / ref
    assert rel.max() <= mod.ERFC_REL_ERR, rel.max()


def _mp_device_tail(sigma, rs, T):
    """Reference P[|F - E F| > T], F = max(0, 1 + sigma xi) e^(rs z), by
    mpmath tanh-sinh quadrature at 30 digits with breakpoints every unit
    on [-12, 12], integrating the smooth variable (z when sigma >= rs,
    else xi; with too few breakpoints the other order is a near-step and
    loses accuracy) and mpmath's erfc. Independent of the engine's
    trapezoid and erfc approximation."""
    import mpmath
    mpmath.mp.dps = 30
    sigma, rs, T = mpmath.mpf(sigma), mpmath.mpf(rs), mpmath.mpf(T)
    m1 = mpmath.exp(rs * rs / 2)
    hi_v, lo_v = m1 + T, m1 - T

    def zt(v):           # P[N > v]
        if v > 1e4:
            return mpmath.mpf(0)
        if v < -1e4:
            return mpmath.mpf(1)
        return mpmath.erfc(v / mpmath.sqrt(2)) / 2

    pts = [-40] + list(range(-12, 13)) + [40]
    if sigma == 0:
        return zt(mpmath.log(hi_v) / rs) + (zt(-mpmath.log(lo_v) / rs) if lo_v > 0 else 0)
    if sigma >= rs:
        def f(z):
            B = mpmath.exp(rs * z)
            p = zt((hi_v / B - 1) / sigma)
            if lo_v > 0:
                p += zt(-(lo_v / B - 1) / sigma)
            return mpmath.npdf(z) * p
        return mpmath.quad(f, pts)
    a0 = -1 / sigma

    def g(xi):
        A = 1 + sigma * xi
        if A <= 0:                           # clipped device: F = 0
            return mpmath.npdf(xi) * (1 if lo_v > 0 else 0)
        p = zt(mpmath.log(hi_v / A) / rs)
        if lo_v > 0:
            p += zt(mpmath.log(A / lo_v) / rs)
        return mpmath.npdf(xi) * p
    v = mpmath.quad(g, [a0] + [b for b in pts if b > a0])
    if lo_v > 0:
        v += mpmath.ncdf(a0)
    return v


def test_device_tails_against_mpmath():
    """The engine's quadrature for one device's tail probability agrees with
    an independent mpmath computation to 1e-6 relative on a grid that
    includes sigma/rs from 5e-3 to 300 and levels 1, 4 and 8 (the erfc
    approximation alone allows 1.2e-7). Catches integrating the variable in
    which the integrand is a near-step (an earlier draft was off by 2 % at
    sigma/rs = 300 on a coarse grid)."""
    mod = _engine_module()
    for sigma, rs in ((0.3, 0.001), (0.02, 0.02), (0.02, 0.08), (0.1, 0.12), (0.001, 0.2), (0.0, 0.08)):
        s2 = rs * rs
        m1 = math.exp(s2 / 2)
        sd = math.sqrt(math.exp(s2) * (sigma * sigma * math.exp(s2) + math.expm1(s2)))
        for j in (1, 4, 8):
            T = 1.2 * j * sd
            got = float(mod.device_tails(sigma, rs, np.array([T]), m1)[0])
            want = float(_mp_device_tail(sigma, rs, T))
            assert abs(got - want) <= 1e-6 * want, (sigma, rs, j, got, want)


def test_skew_factor_covers_single_device_tail():
    """For one device, D + 1 = max(0, 1 + sigma xi) e^(rs z) (times a
    constant), the tail P[|D - E D| > j kappa sd(D)] computed by the
    independent mpmath reference is <= E_j at every level j = k..8 checked,
    and without kappa it is not (so the factor is needed). Cases include the
    default device at its maximum age (sigma 0.02, rs = 0.01 ln 3600) and
    the worst case of the parameter scan (sigma 0.1, rs 0.12). Catches a
    skew factor computed from the moments alone, or from one level only."""
    mod = _engine_module()
    need = False
    for sigma, rs, levels in ((0.02, 0.01 * math.log(3600.0), (4, 8)), (0.1, 0.12, (4, 7, 8)),
                              (0.0, 0.08, (4, 8)), (0.05, 0.2, (5, 8))):
        k = levels[0]
        kap = mod.skew_factor(sigma, rs, k)
        s2 = rs * rs
        sd = math.sqrt(math.exp(s2) * (sigma * sigma * math.exp(s2) + math.expm1(s2)))
        for j in levels:
            assert _mp_device_tail(sigma, rs, j * kap * sd) <= E_K[j], (sigma, rs, j)
            if _mp_device_tail(sigma, rs, j * sd) > E_K[j]:
                need = True
    assert need


def test_drift_tail_example_in_friction_note():
    """The worked example of notes/friction-analog.md F-A3 and the
    skew_factor docstring: with nu_std = 0.01, L = ln 3000 and no
    programming noise, a drift coefficient 4.6 sd below (above) its mean
    moves D by +5.5 (-3.9) of sd(D), against +-4.6 for a Gaussian; the skew
    factor there is 1.371, and at the defaults' maximum age (sigma 0.02,
    L = ln 3600) 1.394. Pins the numbers the note cites."""
    mod = _engine_module()
    rs = 0.01 * math.log(3000.0)
    s2 = rs * rs
    sd = math.sqrt(math.exp(s2) * math.expm1(s2))
    ED = math.exp(s2 / 2) - 1
    up, down = (math.exp(4.6 * rs) - 1 - ED) / sd, (math.exp(-4.6 * rs) - 1 - ED) / sd
    assert 5.45 < up < 5.55 and -3.92 < down < -3.82, (up, down)
    assert 1.370 < mod.skew_factor(0.0, rs, 4) < 1.372
    assert 1.393 < mod.skew_factor(0.02, 0.01 * math.log(3600.0), 4) < 1.395


def test_skew_factor_uses_exact_rs():
    """kappa is not monotone in rs (it dips by ~1e-5 relative at small rs
    for sigma = 0.1), so any rounding of rs before caching can under-cover:
    an earlier version that rounded rs up to a 1 % grid returned
    1.0012422 < 1.0012425 at (sigma 0.1, rs 1.03e-3, k 1). Pins the fix:
    skew_factor evaluates at the exact rs, and kappa = 1 at rs = 0."""
    mod = _engine_module()
    for sigma in (0.0, 0.02, 0.1):
        for k in (1, 4):
            for rs in np.geomspace(1.03e-3, 0.29, 7):
                assert mod.skew_factor(sigma, rs, k) == mod._skew_cached(float(sigma), float(rs), k)
    assert mod.skew_factor(0.05, 0.0, 4) == 1.0


def test_device_mean_bound_includes_zero_conductance_clip():
    """A device's programmed conductance is max(0, 1 + sigma xi) times its
    target, so E[D] = sigma phi(1/sigma) - Phi(-1/sigma) > 0 even without
    drift: 1.8e-6 at sigma = 0.25 (mpmath, 30 digits), far above the
    mean's BA64 slack (16 u ~ 1.8e-15). device_moments' mean bound and
    clip_excess must cover it, and the variance bound (the unclipped
    formula) must cover the clipped variance, at every allowed sigma
    checked. Catches the clip ignored in the mean (an earlier version) and
    an unsound variance shortcut."""
    import mpmath
    mpmath.mp.dps = 30
    mod = _engine_module()
    assert mod.SIGMA_PROG_MAX == 0.25
    for sigma in (0.01, 0.05, 0.1, 0.15, 0.2, 0.25):
        sg = mpmath.mpf(sigma)
        EA = mpmath.ncdf(1 / sg) + sg * mpmath.npdf(1 / sg)
        EA2 = (1 + sg * sg) * mpmath.ncdf(1 / sg) + sg * mpmath.npdf(1 / sg)
        excess = EA - 1
        assert excess >= 0
        assert mod.clip_excess(sigma) >= excess
        mean, sd = mod.device_moments(sigma, 0.0, 0.0, 0.0, 1.0)
        assert mean >= excess and sd * sd >= EA2 - EA * EA
    assert float(mpmath.mpf(0.25) * mpmath.npdf(4) - mpmath.ncdf(-4)) > 1e-6


def _engine_module():
    h = loader.load_manifest(MANIFEST)
    import sys
    return sys.modules[type(h.instance).__module__]


# ============================================================ deterministic --
def test_noise_off_equals_Ax_within_deterministic_quantization_term():
    """With every noise source off, y differs from A x only by DAC and ADC
    quantization (plus host rounding), and that difference stays within the
    engine's deterministic term on every element, decided exactly in
    rational arithmetic. 60 random (A, x) pairs of 24 x 40, so 1440
    elements. Catches: a missing or halved DAC/ADC term, a wrong de-scaling
    (w, max|x|) or a wrong ADC step."""
    rng = np.random.default_rng(101)
    for g_levels in (0, 16):
        e = engine(dict(NOISE_OFF, g_levels=g_levels), dac_bits=8, adc_bits=8)
        worst = 0.0
        for t in range(60 if g_levels == 0 else 20):
            A = rng.uniform(-1, 1, (24, 40)) * 10.0 ** rng.uniform(-3, 3)
            x = rng.uniform(-1, 1, 40) * 10.0 ** rng.uniform(-3, 3)
            y, lam, det = e.simulate_matvec(A, x, 0)
            terms = e.last_terms
            assert det["clipped"] == 0
            # the random and mean terms are negligible with noise off (BA64's
            # floor: sqrt_up of the least subnormal is ~2e-162, so compare
            # relative to the deterministic term)
            assert np.all(terms["random"] <= 1e-12 * terms["deterministic"])
            assert np.all(terms["mean"] <= 1e-12 * terms["deterministic"])
            errs = exact_errors(A, x, y)
            for i, err in enumerate(errs):
                assert err <= Fraction(float(terms["deterministic"][i])), (g_levels, t, i)
                worst = max(worst, float(err) / float(terms["deterministic"][i]))
        # the term is a bound, not a gross over-estimate: some element uses a
        # sizeable fraction of it (sum of two independent quantization
        # errors against the sum of their maxima) [reasoned]
        assert worst > 0.3, worst
    # Extreme scales (review EMU-1): max|A| subnormal and max|x| large. The
    # old de-scaling ((c Iq) w) max|x| underflowed in (c Iq) w and max|x|
    # amplified the loss: 50/50 calls of the reviewer's case broke the
    # bound (worst err/eps 29.9). Also the mirror case, max|A| near the
    # overflow threshold and max|x| small, where (c Iq) w overflowed to inf
    # under a finite bound.
    e = engine(NOISE_OFF, dac_bits=8, adc_bits=8, adc_range=1.0)
    for a, xs in ((2.0 ** -1074, 1e300), (1e-322, 1e250), (2e-321, 1e200), (1e-315, 1e200), (1e308, 1e-300)):
        for t in range(20):
            A = np.zeros((2, 8))
            A[0, :2] = a
            A[1, :8] = a
            x = np.zeros(8)
            x[0], x[1] = xs, (0.3 + 0.01 * t) * xs
            x[2:] = xs * 0.5
            y, lam, det = e.simulate_matvec(A, x, 0)
            assert det["clipped"] == 0 and np.all(np.isfinite(y))
            for i, err in enumerate(exact_errors(A, x, y)):
                assert err <= Fraction(float(e.last_terms["deterministic"][i])), (a, xs, t, i)


def test_adc_term_is_tight_and_dac_term_is_tight_on_one_column():
    """Each converter term alone is attained: (a) ADC only (40-bit DAC): the
    ADC error is close to uniform on [-step/2, step/2], so over 1600
    elements the largest error exceeds 0.9 of the term (P[all below] ~
    0.9^1600) [reasoned]; (b) DAC only on a one-column matrix, where the
    DAC term sum_j |A_ij||dx_j| is an equality: ratio > 0.99. Catches a
    term inflated by a constant factor (e.g. step instead of step/2)."""
    rng = np.random.default_rng(102)
    e = engine(NOISE_OFF, dac_bits=40, adc_bits=8)
    worst = 0.0
    for t in range(100):
        A = rng.uniform(-1, 1, (16, 32))
        x = rng.uniform(-1, 1, 32)
        y, lam, det = e.simulate_matvec(A, x, 0)
        errs = exact_errors(A, x, y)
        adc = e.last_terms["adc"]
        for i, err in enumerate(errs):
            assert err <= Fraction(float(e.last_terms["deterministic"][i]))
            worst = max(worst, float(err) / float(adc[i]))
    assert worst > 0.9, worst
    e = engine(NOISE_OFF, dac_bits=4, adc_bits=40, adc_range=1.0)
    worst = 0.0
    for t in range(50):
        A = np.column_stack([rng.uniform(-1, 1, 8), np.zeros(8)])
        x = np.array([rng.uniform(-1, 1), 1.0])           # max|x| = 1, x_0 off the 4-bit grid
        y, lam, det = e.simulate_matvec(A, x, 0)
        assert det["clipped"] == 0
        errs = exact_errors(A, x, y)
        for i, err in enumerate(errs):
            assert err <= Fraction(float(e.last_terms["deterministic"][i]))
            if e.last_terms["dac"][i] > 0:
                worst = max(worst, float(err) / float(e.last_terms["dac"][i]))
    assert worst > 0.99, worst


def test_high_resolution_converters_reproduce_Ax():
    """Noise off and 52-bit converters: y = A x to near binary64 accuracy.
    Catches a scale or sign error hidden by coarse quantization."""
    rng = np.random.default_rng(103)
    e = engine(NOISE_OFF, dac_bits=52, adc_bits=52, adc_range=1.0)
    for _ in range(10):
        A = rng.standard_normal((12, 20))
        x = rng.standard_normal(20)
        y, lam, det = e.simulate_matvec(A, x, 0)
        ref = A @ x
        scale = np.abs(A) @ np.abs(x)
        assert np.all(np.abs(y - ref) <= 1e-12 * np.max(scale))
        assert np.all(np.array([float(v) for v in exact_errors(A, x, y)]) <= lam.eps)


def test_zero_inputs():
    """A = 0 or x = 0 gives y = 0 exactly (de-scaling by a zero scale), with
    a finite bound: no division by zero."""
    e = engine(p_stuck=0.2, program_verify=True)
    y, lam, _ = e.simulate_matvec(np.zeros((4, 5)), np.ones(5), 0)
    assert np.all(y == 0) and np.all(np.isfinite(lam.eps))
    y, lam, _ = e.simulate_matvec(np.ones((4, 5)), np.zeros(5), 0)
    assert np.all(y == 0) and np.all(np.isfinite(lam.eps))


# ========================================================= noise statistics --
def _row_stats(errs: np.ndarray):
    N = errs.shape[0]
    return np.sqrt(np.sum(errs ** 2, axis=0) / N), np.mean(errs, axis=0)


def test_programming_noise_statistics_match_model():
    """Programming noise alone (sigma_prog = 0.05; 40-bit converters): over
    N = 2000 independent programmings, each output's error has sd
    sigma_prog * ||A_i . x||_2 (the differential pair puts one noisy device
    per cell) and mean 0. Relative to s_i = (|A||x|)_i that is
    sigma_prog * ||A_i . x||_2 / (|A||x|)_i, the brief's statement.
    Interval: with known mean 0, S^2/sd^2 ~ chi2_N/N; two-sided 99.9 %
    Bonferroni-split over the 6 rows (mpmath quantiles). N = 2000 gives
    about +-6 % on the sd, enough to detect l1 instead of l2 (factor 1.5-3
    here) or noise on both devices of a pair (factor sqrt 2) [reasoned].
    Each call is a fresh programming: max_age_s = 0.5 and the virtual clock
    advances 1 s per call (the engine's own reprogramming policy)."""
    sigma = 0.05
    e = engine(NOISE_OFF, sigma_prog=sigma, max_age_s=0.5, **FINE)
    rng = np.random.default_rng(201)
    A = rng.uniform(-1, 1, (6, 12))
    x = rng.uniform(-1, 1, 12) * np.geomspace(1, 0.05, 12)
    ref = np.array([float(sum(Fraction(float(a)) * Fraction(float(b)) for a, b in zip(row, x))) for row in A])
    N = 2000
    errs = np.empty((N, 6))
    for k in range(N):
        y, lam, det = e.simulate_matvec(A, x, k * S)
        assert det["programming_events"] == 1 and det["clipped"] == 0
        errs[k] = y - ref
    sd_emp, mean_emp = _row_stats(errs)
    sd_model = sigma * np.sqrt(np.sum((A * x) ** 2, axis=1))
    s_i = np.abs(A) @ np.abs(x)
    lo, hi = chi2_interval(N, 1e-3 / 6)
    ratio = (sd_emp / sd_model) ** 2
    print("\nprogramming noise: empirical/model sd ratio", np.round(np.sqrt(ratio), 4),
          "relative sd (model, per s_i)", np.round(sd_model / s_i, 4), f"[computed, N={N}]")
    assert np.all((ratio >= lo) & (ratio <= hi)), (ratio, lo, hi)
    z = z_two_sided(1e-3 / 6)
    assert np.all(np.abs(mean_emp) <= z * sd_model / math.sqrt(N))
    # the engine's own per-call sigma uses the same l2 form (within margins)
    sd_engine = e.last_terms["sd_dev"]
    assert np.allclose(sd_engine, sd_model, rtol=1e-6)


def test_programming_noise_is_drawn_once_per_programming():
    """Without reprogramming, programming noise is a fixed offset: two reads
    with read noise off are identical; after reprogramming they differ.
    Catches drawing programming noise per call (which would make the
    variance right but the correlation structure wrong)."""
    e = engine(NOISE_OFF, sigma_prog=0.05, **FINE)
    rng = np.random.default_rng(202)
    A = rng.uniform(-1, 1, (5, 7))
    x = rng.uniform(-1, 1, 7)
    y1, _, d1 = e.simulate_matvec(A, x, 0)
    y2, _, d2 = e.simulate_matvec(A, x, 0)
    assert d1["programming_events"] == 1 and d2["programming_events"] == 0
    assert np.array_equal(y1, y2)
    y3, _, d3 = e.simulate_matvec(A, x, 2 * 3600 * S)       # age > max_age_s
    assert d3["reprogram_reason"] == "age" and not np.array_equal(y1, y3)


def test_read_noise_statistics_match_model():
    """Read noise alone (sigma_read = 0.01): sd of each output's error is
    sigma_read * n * g_max * w * max|x| (full scale), fresh every call.
    N = 2000 calls on one programming; chi2 interval as above (99.9 %,
    Bonferroni over 6 rows); lag-1 autocorrelation within 4/sqrt(N) (a
    per-call draw is independent). Catches read noise drawn once, scaled
    with sqrt(n) instead of n, or not de-scaled."""
    sr = 0.01
    e = engine(NOISE_OFF, sigma_read=sr, **FINE)
    rng = np.random.default_rng(203)
    A = rng.uniform(-1, 1, (6, 10)) * 3.0
    x = rng.uniform(-1, 1, 10) * 0.2
    N = 2000
    errs = np.empty((N, 6))
    for k in range(N):
        y, lam, det = e.simulate_matvec(A, x, 0)
        assert det["clipped"] == 0
        errs[k] = y - A @ x
    sd_emp, mean_emp = _row_stats(errs)
    sd_model = sr * 10 * np.max(np.abs(A)) * np.max(np.abs(x))
    lo, hi = chi2_interval(N, 1e-3 / 6)
    ratio = (sd_emp / sd_model) ** 2
    assert np.all((ratio >= lo) & (ratio <= hi)), (ratio, lo, hi)
    z = z_two_sided(1e-3 / 6)
    assert np.all(np.abs(mean_emp) <= z * sd_model / math.sqrt(N))
    e0 = errs - mean_emp
    rho = np.sum(e0[1:] * e0[:-1], axis=0) / np.sum(e0 ** 2, axis=0)
    assert np.all(np.abs(rho) <= 4 / math.sqrt(N)), rho


def test_drift_moments_match_model_and_compensation():
    """Drift alone, on a one-column matrix with x = [1]: each output is
    w * A_i1/w * c * tau^(-nu_i), i.e. one device's factor 1 + D. Over
    64 rows x 100 programmings = 6400 devices per age, the sample mean and
    sd of D match device_moments (mean within 4.4 standard errors, the
    two-sided 1e-5 normal quantile; variance within the chi2 99.999 %
    interval) at ages 10, 100, 1000, 3000 s, with and without compensation.
    6400 samples give the mean to about +-0.0005 relative, enough to tell
    compensated (mean ~ s/2 ~ 3e-4) from uncompensated drift (mean ~ -0.1 to
    -0.33) and to detect a wrong sign or a missing e^(s/2) at 3000 s
    (s/2 = 3.2e-3) [reasoned]."""
    ages = [10.0, 100.0, 1000.0, 3000.0]
    rng = np.random.default_rng(204)
    A = rng.uniform(0.2, 1.0, (64, 1))
    x = np.array([1.0])
    mod = _engine_module()
    for comp in (False, True):
        e = engine(NOISE_OFF, nu_mean=0.05, nu_std=0.01, drift_compensation=comp, max_age_s=3600.0, **FINE)
        samples = {a: [] for a in ages}
        t = 0
        for prog in range(100):
            t += 4000 * S                                   # > max_age: reprogram
            y, _, d = e.simulate_matvec(A, x, t)
            assert d["programming_events"] == 1
            for a in ages:
                y, _, d = e.simulate_matvec(A, x, t + int(a * S))
                assert d["programming_events"] == 0 and abs(d["age_s"] - a) < 1e-9 and d["clipped"] == 0
                samples[a].append(y / A[:, 0] - 1.0)
        for a in ages:
            Dv = np.concatenate(samples[a])
            N = Dv.size
            L = math.log(a)
            c = a ** 0.05 if comp else 1.0
            mean_m, sd_m = mod.device_moments(0.0, 0.05, 0.01, L, c)
            true_mean = c * math.exp(-0.05 * L + (0.01 * L) ** 2 / 2) - 1
            assert abs(mean_m - abs(true_mean)) < 1e-12
            assert abs(np.mean(Dv) - true_mean) <= 4.42 * sd_m / math.sqrt(N), (comp, a)
            lo, hi = chi2_interval(N - 1, 1e-5)
            v = np.var(Dv, ddof=1) / sd_m ** 2
            assert lo <= v <= hi, (comp, a, v)


def test_error_grows_with_age_and_compensation_reduces_it():
    """Drift alone, dense 16 x 16 matrix: the relative error ||y - Ax||/||Ax||
    grows with virtual age (medians over 200 programmings strictly increase
    from 10 s to 3000 s, and at age <= t0 = 1 s there is no drift), and
    global compensation reduces it: at every age >= 10 s the 95 %
    order-statistic interval of the paired difference (comp - no comp, same
    devices via the same seed) lies below 0, and so does the mean
    difference. Catches: drift applied with the wrong sign or not at all,
    compensation that divides instead of multiplies, or age taken from the
    wall clock instead of the virtual clock."""
    ages = [0.5, 10.0, 100.0, 1000.0, 3000.0]
    rng = np.random.default_rng(205)
    A = rng.uniform(-1, 1, (16, 16))
    x = rng.uniform(-1, 1, 16)
    ref = A @ x
    P = 200
    rel = {}
    for comp in (False, True):
        e = engine(NOISE_OFF, nu_mean=0.05, nu_std=0.01, drift_compensation=comp, **FINE)
        r = np.empty((P, len(ages)))
        t = 0
        for prog in range(P):
            t += 4000 * S
            e.simulate_matvec(A, x, t)
            for j, a in enumerate(ages):
                y, _, _ = e.simulate_matvec(A, x, t + int(a * S))
                r[prog, j] = np.linalg.norm(y - ref) / np.linalg.norm(ref)
        rel[comp] = r
        med = np.median(r, axis=0)
        assert med[0] < 1e-9                      # no drift before t0
        assert np.all(np.diff(med[1:]) > 0), med
    for j, a in enumerate(ages[1:], start=1):
        diff = rel[True][:, j] - rel[False][:, j]
        ci = mlog.median_ci(diff)
        assert ci["hi"] < 0, (a, ci)
        assert np.mean(rel[True][:, j]) < np.mean(rel[False][:, j])


def test_stuck_cell_rate_and_known_deviation_with_verify():
    """Stuck devices alone, program_verify on: the identified fraction is
    consistent with p_stuck (95 % Clopper-Pearson interval of 40
    programmings x 128 devices = 5120 devices contains p_stuck = 0.01), and
    because the identified deviations are in the bound, the realized error
    stays within the deterministic term (exact check). Catches: stuck
    probability applied per cell instead of per device, or verify
    deviations computed against the wrong target."""
    e = engine(NOISE_OFF, p_stuck=0.01, program_verify=True, max_age_s=0.5, **FINE)
    rng = np.random.default_rng(206)
    A = rng.uniform(-1, 1, (8, 8))
    x = rng.uniform(-1, 1, 8)
    found = 0
    for k in range(40):
        y, lam, det = e.simulate_matvec(A, x, k * S)
        found += det["stuck_identified"]
        for i, err in enumerate(exact_errors(A, x, y)):
            assert err <= Fraction(float(e.last_terms["deterministic"][i]))
    ci = mlog.proportion_ci(found, 40 * 128)
    assert ci["lo"] <= 0.01 <= ci["hi"], ci


# ================================================================= coverage --
def _coverage_run(e, T: int, m: int, n: int, age_s: float, seed: int):
    """T independent trials (fresh programming each, read at `age_s`); half
    with a one-hot x (tight case: one device per output, so l2 = l1 and the
    k-sigma term has no slack), half dense. Returns (joint failures,
    element failures, delta)."""
    rng = np.random.default_rng(seed)
    fails = 0
    efails = 0
    delta = None
    t = 0
    for k in range(T):
        A = rng.uniform(-1, 1, (m, n))
        if k % 2:
            x = np.zeros(n)
            x[rng.integers(n)] = rng.uniform(0.5, 2.0)
        else:
            x = rng.uniform(-1, 1, n)
        t += int((e.p.max_age_s + 10) * S)
        e.simulate_matvec(A, x, t)                         # programs
        y, lam, det = e.simulate_matvec(A, x, t + int(age_s * S))
        assert det["programming_events"] == 0
        delta = lam.delta
        v = violations(A, x, y, lam.eps)
        efails += int(np.count_nonzero(v))
        fails += int(np.any(v))
    return fails, efails, delta


def test_coverage_of_per_call_bound_all_noise_on():
    """Every noise source on (programming 2 %, drift at age 500 s with
    compensation, read noise, 8-bit DAC/ADC, stuck devices p = 0.005 with
    program_verify): the fraction of calls whose outputs all lie inside the
    per-call bound is >= 1 - delta. T = 3000 calls of 16 x 16
    (delta = 16 * E_4 = 1.01e-3). Accept if the 95 % Clopper-Pearson
    interval's LOWER end is <= delta (the data do not show a failure rate
    above delta). Sample size: 8 failures in 3000 already put the CP lower
    end (1.15e-3) above delta, and if the true per-call failure rate were
    5 * delta, P[Bin(3000, 5.07e-3) >= 8] = 0.984, so the test has ~98 %
    power against a 5x under-covering bound [computed: binomial sum and
    eca.mlog.proportion_ci]. Element-wise rates are checked against E_4 the same way.
    Catches: a k-sigma term missing read noise, the wrong scale K, the mean
    drift term or the stuck term."""
    e = engine(p_stuck=0.005, program_verify=True, max_age_s=1000.0)
    T, m, n = 3000, 16, 16
    fails, efails, delta = _coverage_run(e, T, m, n, 500.0, seed=301)
    assert delta == ba64.mul_up(16.0, E_K[4])
    ci = mlog.proportion_ci(fails, T)
    eci = mlog.proportion_ci(efails, T * m)
    print(f"\ncoverage: {fails}/{T} calls with a violation, CP95 {ci['lo']:.2e}..{ci['hi']:.2e}, "
          f"delta {delta:.3e}; elements {efails}/{T * m}, CP95 {eci['lo']:.2e}..{eci['hi']:.2e}, "
          f"E_4 {E_K[4]:.3e} [computed]")
    assert ci["lo"] <= delta, ci
    assert eci["lo"] <= E_K[4], eci


def test_coverage_without_drift_compensation():
    """As the all-noise coverage test, but with drift compensation OFF and
    the read at 900 s of a 1000 s programming life, where the mean drift
    (1 - 900^-0.05 = 0.29 of every device's conductance) dominates the
    error and must sit in the bound's mean term. T = 2000 calls of 16 x 16;
    accept if the 95 % CP lower end is <= delta. Power: if the true rate
    were 5 delta (5.07e-3), P[>= 6 failures, the first count whose CP lower
    end exceeds delta] = 0.94 [computed: binomial sum and
    eca.mlog.proportion_ci]. Catches a mean term computed as if
    compensation were on, or with the drift's sign reversed."""
    e = engine(p_stuck=0.005, program_verify=True, max_age_s=1000.0, drift_compensation=False, seed=3)
    T, m, n = 2000, 16, 16
    fails, efails, delta = _coverage_run(e, T, m, n, 900.0, seed=304)
    assert e.last_terms["c"] == 1.0 and e.last_terms["mean_d"] > 0.28
    ci = mlog.proportion_ci(fails, T)
    print(f"\ncoverage, no compensation: {fails}/{T} calls with a violation, CP95 {ci['lo']:.2e}..{ci['hi']:.2e}, "
          f"delta {delta:.3e}; elements {efails}/{T * m} [computed]")
    assert ci["lo"] <= delta, ci


def test_stuck_cells_without_verify_are_in_the_bound_and_verify_tightens_it():
    """p_stuck = 0.01 with program_verify OFF and ON, same seed (same device
    realizations) and the same 400 calls of 16 x 16 at 100 s (half one-hot
    x, half dense, as _coverage_run).

    Changed in the review-fix pass (finding EMU-2). This test used to assert
    that with verify off the bound FAILS far more often than delta (CP95
    lower end > delta), calling the stuck devices an unmodelled fault. But
    p_stuck is the engine's own datasheet parameter and the advisory said
    every output carries a bound "from this whole model", so that assertion
    pinned a bound that was false on the wire. The bound now covers
    unidentified stuck devices (binomial tail in delta, worst case of the
    remaining count in eps; engine.stuck_count_bound), so both modes must
    pass the CP rule against their own (largest) delta, and verify must buy
    a tighter bound: delta_off > delta_on on dense calls, and eps with
    verify off is at least eps with verify on, element by element, on
    every call of this seeded sample (the identified deviations are within
    the worst case unless a row has more than t - 1 stuck devices, which has
    probability <= tau per row). Sample size: as before; 400 calls keep the clean case's CP upper end at
    0.9 % [computed by proportion_ci]."""
    T, m, n = 400, 16, 16
    res = {}
    for pv in (False, True):
        e = engine(p_stuck=0.01, program_verify=pv, max_age_s=1000.0, seed=7)
        rng = np.random.default_rng(302)
        fails, dmax, eps_all, deltas, t = 0, 0.0, [], [], 0
        for k in range(T):
            A = rng.uniform(-1, 1, (m, n))
            if k % 2:
                x = np.zeros(n)
                x[rng.integers(n)] = rng.uniform(0.5, 2.0)
            else:
                x = rng.uniform(-1, 1, n)
            t += int((e.p.max_age_s + 10) * S)
            e.simulate_matvec(A, x, t)                         # programs
            y, lam, det = e.simulate_matvec(A, x, t + int(100.0 * S))
            dmax = max(dmax, lam.delta)
            deltas.append(lam.delta)
            eps_all.append(np.array(lam.eps))
            fails += int(np.any(violations(A, x, y, lam.eps)))
        res[pv] = (fails, dmax, eps_all, deltas)
    (f_off, d_off, eps_off, del_off), (f_on, d_on, eps_on, del_on) = res[False], res[True]
    ci_off, ci_on = mlog.proportion_ci(f_off, T), mlog.proportion_ci(f_on, T)
    print(f"\nstuck p=0.01: verify off {f_off}/{T} violations (CP95 {ci_off['lo']:.2e}..{ci_off['hi']:.2e}, "
          f"max delta {d_off:.2e}); verify on {f_on}/{T} (CP95 {ci_on['lo']:.2e}..{ci_on['hi']:.2e}, "
          f"delta {d_on:.2e}) [computed]")
    assert ci_off["lo"] <= d_off and ci_on["lo"] <= d_on
    assert all(a > b for a, b in zip(del_off[::2], del_on[::2]))          # dense calls
    assert all(np.all(a >= b) for a, b in zip(eps_off, eps_on))


def test_clipping_counted_and_unbounded():
    """An ADC range far below the signal clips: usage detail counts the
    clipped outputs, their bound is +inf and the others stay finite."""
    e = engine(NOISE_OFF, adc_range=0.02)
    A = np.ones((6, 8))
    A[3:] *= 1e-3
    x = np.ones(8)
    y, lam, det = e.simulate_matvec(A, x, 0)
    assert det["clipped"] == 3
    assert np.all(np.isinf(lam.eps[:3])) and np.all(np.isfinite(lam.eps[3:]))


def test_reprogramming_policy_uses_virtual_clock():
    """Reprogramming happens on a new matrix, when the virtual age exceeds
    max_age_s, and when the virtual clock goes backwards; never otherwise.
    The age reported is the virtual age, not wall time."""
    e = engine(max_age_s=100.0)
    rng = np.random.default_rng(401)
    A, B = rng.uniform(-1, 1, (4, 4)), rng.uniform(-1, 1, (4, 4))
    x = rng.uniform(-1, 1, 4)
    seq = [(A, 10 * S, "new-matrix"), (A, 60 * S, None), (A, 110 * S, None), (A, 111 * S, "age"),
           (A, 150 * S, None), (A, 5 * S, "clock-reset"), (B, 6 * S, "new-matrix"), (A, 7 * S, "new-matrix")]
    total = 0
    for M, t, want in seq:
        _, _, d = e.simulate_matvec(M, x, t)
        assert d["reprogram_reason"] == want, (t, d)
        total += d["programming_events"]
        assert d["programming_events_total"] == total
    _, _, d = e.simulate_matvec(A, x, 50 * S)
    assert d["reprogram_reason"] is None and abs(d["age_s"] - 43.0) < 1e-12


# ============================================================= reproducible --
def _sequence(e):
    rng = np.random.default_rng(501)
    A = rng.uniform(-1, 1, (8, 8))
    B = rng.uniform(-1, 1, (8, 8)) + 8 * np.eye(8)
    x = rng.uniform(-1, 1, 8)
    out = []
    for t in (0, 100 * S, 5000 * S, 5001 * S):
        y, lam, _ = e.simulate_matvec(A, x, t)
        out += [y.tobytes(), lam.eps.tobytes(), repr(lam.delta).encode()]
    xs, _ = e.simulate_solve(B, x, 6000 * S)
    out.append(xs.tobytes())
    y, lam, _ = e.simulate_matvec(A, x, 6001 * S)
    out += [y.tobytes(), lam.eps.tobytes()]
    return out


def test_same_config_seed_and_calls_give_bit_identical_outputs():
    """Same config + seed + call sequence: bit-identical outputs and bounds
    (canonical-order element operations, no BLAS); a different seed gives
    different outputs. Catches any unseeded draw or order-dependent
    summation."""
    cfg = dict(seed=12345, p_stuck=0.02)
    a, b = _sequence(engine(**cfg)), _sequence(engine(**cfg))
    assert a == b
    c = _sequence(engine(**dict(cfg, seed=54321)))
    assert a[0] != c[0]


# ==================================================================== solve --
def _system(n: int, kappa: float, rng):
    def haar():
        q, r = np.linalg.qr(rng.standard_normal((n, n)))
        return q * np.sign(np.diag(r))
    U, V = haar(), haar()
    s = kappa ** (-np.arange(n) / (n - 1))
    A = (U * s) @ V.T
    x = rng.standard_normal(n)
    return A, A @ x


def test_solve_error_grows_like_kappa_times_sigma_prog():
    """Programming noise only (sigma_prog = 1e-6, 48-bit converters, so
    kappa * sigma <= 1e-2 stays in the first-order regime), n = 24,
    kappa in {1e1, 1e2, 1e3, 1e4} (A = U diag(s) V^T, s geometric from 1 to
    1/kappa), 20 fresh programmings per kappa. First-order theory:
    x_hat - x ~ -A^-1 dA x with dA_ij = A_ij sigma xi_ij, so
    E||x_hat - x||^2 = sigma^2 sum_i ||A^-1 e_i||^2 sum_j A_ij^2 x_j^2
    [reasoned]. Checks: (a) per kappa, the 95 % order-statistic interval of
    the median of measured/predicted intersects [0.6, 1.1] (for Gaussian
    errors that median lies in [0.674, 1): sqrt of the median of a convex
    combination of chi2_1 variables, 10 % margin for second-order terms)
    [reasoned]; (b) the log-log slope of the median relative error against
    kappa is within 0.15 of the slope the first-order prediction gives on
    the same systems, and in [0.6, 1.2]. 20 per kappa keep the median
    interval to about +-30 %, i.e. +-0.06 on a slope over three decades.
    The measured slope is printed as [computed]. Catches a wrong
    de-scaling (b_scale / w), noise on both devices of a pair, or a solve
    that ignores the programmed conductances."""
    sigma = 1e-6
    n = 24
    kappas = [1e1, 1e2, 1e3, 1e4]
    rng = np.random.default_rng(601)
    e = engine(NOISE_OFF, sigma_prog=sigma, dac_bits=48, adc_bits=48, max_age_s=0.5)
    t = 0
    med_meas, med_pred = [], []
    for kappa in kappas:
        A, b = _system(n, kappa, rng)
        xref = np.linalg.solve(A, b)
        Ainv = np.linalg.inv(A)
        pred = sigma * math.sqrt(float(np.sum(np.sum(Ainv ** 2, axis=0) * np.sum((A * xref) ** 2, axis=1)))) \
            / np.linalg.norm(xref)
        # ADC range of the solve output: a priori from the exact normalized
        # solution (a test configuration of the converter, not a threshold)
        w = np.max(np.abs(A))
        R = 2.0 * np.max(np.abs(xref)) * w / np.max(np.abs(b))
        rels = []
        for k in range(20):
            t += 2 * S
            xs, det = e.simulate_solve(A, b, t, out_range=R)
            assert det["programming_events"] == 1 and det["clipped"] == 0 and not det["singular"]
            rels.append(np.linalg.norm(xs - xref) / np.linalg.norm(xref))
        ratios = np.array(rels) / pred
        ci = mlog.median_ci(ratios)
        assert ci["lo"] <= 1.1 and ci["hi"] >= 0.6, (kappa, ci)
        med_meas.append(np.median(rels))
        med_pred.append(pred)
    lk = np.log10(kappas)
    slope = float(np.polyfit(lk, np.log10(med_meas), 1)[0])
    slope_pred = float(np.polyfit(lk, np.log10(med_pred), 1)[0])
    print(f"\nanalog solve: median rel. error {['%.2e' % v for v in med_meas]} for kappa {kappas}; "
          f"slope {slope:.3f} (first-order prediction {slope_pred:.3f}); "
          f"error/(kappa*sigma) {['%.3f' % (v / (k * sigma)) for v, k in zip(med_meas, kappas)]} [computed]")
    assert abs(slope - slope_pred) <= 0.15
    assert 0.6 <= slope <= 1.2


def test_solve_noise_off_reproduces_solution_and_saturates_when_singular():
    """Noise off and fine converters: the settled output solves A x = b to
    near binary64 accuracy (relative error <= 1e-9 at kappa ~ 10); a
    singular matrix saturates every output (all counted as clipped); an
    out_range below the solution clips."""
    rng = np.random.default_rng(602)
    e = engine(NOISE_OFF, dac_bits=48, adc_bits=48)
    A, b = _system(10, 10.0, rng)
    xref = np.linalg.solve(A, b)
    xs, det = e.simulate_solve(A, b, 0, out_range=1e3)
    assert np.linalg.norm(xs - xref) <= 1e-9 * np.linalg.norm(xref)
    Z = np.ones((4, 4))
    xs, det = e.simulate_solve(Z, np.ones(4), 0)
    assert det["singular"] and det["clipped"] == 4
    xs, det = e.simulate_solve(A, b, 0, out_range=1e-3)
    assert det["clipped"] > 0


def _lu_interleaved(M, v):
    """Reference copy of the engine's original settled-state computation:
    Gaussian elimination with partial pivoting, the right-hand side
    eliminated alongside the matrix (as before the factor cache)."""
    a = np.array(M, dtype=np.float64, copy=True)
    b = np.array(v, dtype=np.float64, copy=True)
    n = b.shape[0]
    for k in range(n):
        p = k + int(np.argmax(np.abs(a[k:, k])))
        if p != k:
            a[[k, p]] = a[[p, k]]
            b[[k, p]] = b[[p, k]]
        if k + 1 < n:
            l = a[k + 1:, k] / a[k, k]
            a[k + 1:, k + 1:] -= l[:, None] * a[k, k + 1:][None, :]
            b[k + 1:] -= l * b[k]
    x = b
    for i in range(n - 1, -1, -1):
        x[i] = x[i] / a[i, i]
        if i:
            x[:i] -= a[:i, i] * x[i]
    return x


def test_solve_factor_cache_is_bit_identical():
    """The settled state from the cached factorization (`_lu_factor` then
    `_lu_apply`) equals the interleaved elimination bit for bit on random
    matrices that pivot (n = 1..40); at engine level a second solve at the
    same virtual time hits the cache and equals the same call on a twin
    engine whose cache was cleared; a solve at another time, or after
    reprogramming, misses it; a singular settled matrix is cached as
    singular. Catches: multipliers permuted by later row swaps (another
    operation order), a cache keyed without the device time (drift
    ignored), a cache that survives reprogramming."""
    mod = _engine_module()
    rng = np.random.default_rng(603)
    for n in (1, 2, 3, 7, 40):
        for _ in range(6):
            M = rng.standard_normal((n, n)) * 10.0 ** rng.uniform(-3, 3, (n, 1))
            v = rng.standard_normal(n)
            assert mod._lu_apply(mod._lu_factor(M), v).tobytes() == _lu_interleaved(M, v).tobytes()
    A, b = _system(16, 100.0, rng)
    e1, e2 = engine(seed=5), engine(seed=5)
    xa, da = e1.simulate_solve(A, b, 10 * S, out_range=64.0)
    xb, db = e1.simulate_solve(A, b, 10 * S, out_range=64.0)
    assert not da["settle_cache_hit"] and db["settle_cache_hit"]
    ya, _ = e2.simulate_solve(A, b, 10 * S, out_range=64.0)
    for arr in e2._arrays.values():
        arr.settle_cache = None
    yb, eb = e2.simulate_solve(A, b, 10 * S, out_range=64.0)
    assert not eb["settle_cache_hit"]
    assert xa.tobytes() == ya.tobytes() and xb.tobytes() == yb.tobytes()
    _, dc = e1.simulate_solve(A, b, 500 * S, out_range=64.0)
    assert not dc["settle_cache_hit"] and dc["programming_events"] == 0
    _, dd = e1.simulate_solve(A, b, 4200 * S, out_range=64.0)       # age > max_age_s: reprogram
    assert dd["programming_events"] == 1 and not dd["settle_cache_hit"]
    z = engine(NOISE_OFF)
    for hit in (False, True):
        xs, d = z.simulate_solve(np.ones((4, 4)), np.ones(4), 0)
        assert d["singular"] and d["settle_cache_hit"] == hit and d["clipped"] == 4


# ================================================================== execute --
@needs_digest
def test_execute_matvec_value_prov_bound_and_usage():
    """Through the engine API: the output Value is f64 of shape (m,), PROV
    origin engine-output, producer = engine id, op = linalg.matvec, INPUTS
    = the input digests in operand order, no SEED (the op is not seeded:
    replay log-required); the bound is the per-call local error passed
    through eca.core.compose.propagate: prob.abs, element granularity, scope
    joint, derivation modelled, delta = m E_k; usage reports DAC + ADC (+
    verify read-back) conversions and the energy PROXY, which never exceeds
    the descriptor's upper energy model."""
    h = loader.load_manifest(MANIFEST)
    e = h.instance
    rng = np.random.default_rng(701)
    m, n = 12, 20
    A = f64_value(rng.uniform(-1, 1, (m, n)))
    x = f64_value(rng.uniform(-1, 1, n))
    entry = e.op_entry("linalg.matvec")
    for k in range(2):
        res = e.execute(Call("linalg.matvec", [A, x], {}, ExecContext(device_time_ns=k * S)))
        (out,) = res.outputs
        assert isinstance(out, Value) and out.repr.etype == "f64" and out.repr.dims == (m,)
        assert out.prov.origin == "engine-output" and out.prov.producer == e.id
        assert out.prov.op == "linalg.matvec" and out.prov.inputs == (A.digest(), x.digest())
        assert out.prov.seed is None
        b = out.bound
        assert (b.kind, b.gran, b.scope, b.derivation, b.norm) == ("prob.abs", "element", "joint", "modelled", "max")
        assert b.delta == ba64.mul_up(float(m), E_K[e.p.k_sigma])
        assert np.array_equal(b.eps, e.last_terms["eps"])
        u = res.usage
        assert u.detail["programming_events"] == (1 if k == 0 else 0)
        assert u.conversions == n + m + (2 * m * n if k == 0 else 0)
        cb = D.cost_bound(entry["cost_model"], D.op_sizes("linalg.matvec", [(m, n), (n,)]))
        assert 0 < u.energy_proxy_j <= cb["energy_j"] and cb["usable_for_reserve"]
        for key in ("clipped", "age_s", "reprogram_reason", "device_time_ns_proxy"):
            assert key in u.detail
        # every element inside its bound here (all noise sources at defaults)
        assert not np.any(violations(A.data, x.data, out.data, b.eps))


@needs_digest
def test_execute_solve_outputs_unknown_bound():
    """linalg.solve outputs carry bound `unknown` (error model `unknown`: a
    forward error is not statable a priori; friction F-A4), with PROV as for
    matvec, and the call's out_range parameter reaches the ADC."""
    e = engine()
    rng = np.random.default_rng(702)
    A0, b0 = _system(8, 10.0, rng)
    A, b = f64_value(A0), f64_value(b0)
    res = e.execute(Call("linalg.solve", [A, b], {"out_range": 64.0}, ExecContext(device_time_ns=0)))
    (out,) = res.outputs
    assert out.bound.kind == "unknown"
    assert out.prov.producer == e.id and out.prov.op == "linalg.solve"
    assert out.prov.inputs == (A.digest(), b.digest()) and out.prov.seed is None
    assert res.usage.detail["out_range"] == 64.0
    assert res.usage.conversions == 8 + 8 + 2 * 64
    with pytest.raises(ValueError):
        e.execute(Call("linalg.solve", [A, b], {"bogus": 1}, ExecContext()))


@needs_digest
def test_execute_reproducible_and_cache_keyed_by_digest():
    """Two engines, same config and seed, same Call sequence: bit-identical
    output Values; programming is cached by A's digest (a second Value
    with equal content does not reprogram)."""
    rng = np.random.default_rng(703)
    A0, x0 = rng.uniform(-1, 1, (6, 6)), rng.uniform(-1, 1, 6)

    def run():
        e = engine(seed=99)
        outs = []
        for t in (0, 10 * S, 20 * S):
            r = e.execute(Call("linalg.matvec", [f64_value(A0), f64_value(x0)], {}, ExecContext(device_time_ns=t)))
            outs.append((r.outputs[0].data.tobytes(), r.outputs[0].bound.eps.tobytes(),
                         r.usage.detail["programming_events"]))
        return outs
    a, b = run(), run()
    assert a == b
    assert [o[2] for o in a] == [1, 0, 0]


@needs_digest
def test_execute_non_exact_input_bound():
    """A non-exact input x (abs 1e-6 per element, certified): the output
    bound is R-MATVEC with R-PROB through eca.core.compose.propagate:
    prob.abs, the local delta, derivation min(modelled, certified) =
    modelled, and every element's magnitude covers the local error plus the
    inherited term sum_j |A_ij| 1e-6. Catches an engine that treats received
    inputs as exact (drops the inherited error) or that gives up with
    `unknown` although composition is available."""
    from eca.core.value import Bound
    e = engine()
    rng = np.random.default_rng(704)
    A0 = rng.uniform(-1, 1, (4, 4))
    A = f64_value(A0)
    x = f64_value(rng.uniform(-1, 1, 4), bound=Bound("abs", derivation="certified", gran="element",
                                                     eps=[1e-6] * 4))
    (out,) = e.execute(Call("linalg.matvec", [A, x], {}, ExecContext())).outputs
    b = out.bound
    assert (b.kind, b.gran, b.derivation, b.scope) == ("prob.abs", "element", "modelled", "joint")
    assert b.delta == e.last_terms["delta"]
    inherited = np.abs(A0) @ np.full(4, 1e-6)
    assert np.all(b.eps >= (e.last_terms["eps"] + inherited) * (1 - 1e-12))


@needs_digest
def test_execute_refusals():
    """Inputs the engine cannot run are refused with ValueError, before
    anything is produced: a non-f64 input; matvec beyond the array
    (max_dims); a non-square or oversize solve; an out_range that is not a
    positive finite number (bool included); unknown parameters; a
    caller-supplied programming key reused for a matrix of another shape
    (it would otherwise read the wrong devices)."""
    from eca.core.value import Bound, Prov, Repr
    e = engine(rows=8, cols=6)
    rng = np.random.default_rng(705)
    A = f64_value(rng.uniform(-1, 1, (8, 6)))
    x = f64_value(rng.uniform(-1, 1, 6))
    x32 = Value(Repr("f32", (6,)), rng.uniform(-1, 1, 6).astype(np.float32), Bound.exact(), Prov("program-input"))
    with pytest.raises(ValueError):
        e.execute(Call("linalg.matvec", [A, x32], {}, ExecContext()))
    with pytest.raises(ValueError):
        e.execute(Call("linalg.matvec", [f64_value(rng.uniform(-1, 1, (9, 6))), x], {}, ExecContext()))
    with pytest.raises(ValueError):
        e.execute(Call("linalg.matvec", [A, x], {"bound_gran": "tensor"}, ExecContext()))
    with pytest.raises(ValueError):
        e.execute(Call("linalg.solve", [A, f64_value(np.ones(8))], {}, ExecContext()))
    S6 = f64_value(rng.uniform(-1, 1, (6, 6)) + 6 * np.eye(6))
    for bad in (True, 0.0, -1.0, float("nan"), float("inf"), "16"):
        with pytest.raises(ValueError):
            e.execute(Call("linalg.solve", [S6, x], {"out_range": bad}, ExecContext()))
    with pytest.raises(ValueError):
        e.execute(Call("linalg.matvec.x", [A, x], {}, ExecContext()))
    e.simulate_matvec(rng.uniform(-1, 1, (4, 4)), np.ones(4), 0, key="K")
    with pytest.raises(ValueError):
        e.simulate_matvec(rng.uniform(-1, 1, (5, 4)), np.ones(4), 0, key="K")


@needs_digest
@pytest.mark.parametrize("transport", ["wire", "inproc"])
def test_engine_session_round_trip(transport):
    """Through eca.boundary.EngineSession (handshake, then values as eca.xf
    records; the virtual device time travels in the JSON frame): a matvec
    at programming time and one 600 s later, and a solve, equal a direct
    execute on a second engine with the same config and seed bit for bit
    (data, bound magnitudes, delta, PROV); the coordinator-side PROV checks
    pass; the cap (Rule 5.1) lowers the matvec bound from modelled to
    claimed (gaussian-noise, claimed) and leaves the solve's `unknown`; the
    drift age seen by the engine is the frame's device time, and usage
    (JSON) survives the trip. Catches: device_time_ns lost at the boundary
    (age 0, no drift), a bound that does not survive the codec, a usage
    detail that is not JSON-serializable, PROV.INPUTS not the decoded
    inputs' digests."""
    cfg = dict(seed=31, p_stuck=0.01)
    h = loader.load_manifest(MANIFEST, cfg)
    direct = engine(**cfg)
    rng = np.random.default_rng(706)
    A = f64_value(rng.uniform(-1, 1, (12, 10)))
    x = f64_value(rng.uniform(-1, 1, 10))
    M0, b0 = _system(10, 30.0, rng)
    M, b = f64_value(M0), f64_value(b0)
    calls = [("linalg.matvec", [A, x], {}, 5 * S), ("linalg.matvec", [A, x], {}, 605 * S),
             ("linalg.solve", [M, b], {"out_range": 64.0}, 700 * S)]
    with EngineSession(h, transport=transport) as s:
        assert s.transport == transport
        reports = [s.call(op, ins, params, ExecContext(device_time_ns=t)) for op, ins, params, t in calls]
    for (op, ins, params, t), rep in zip(calls, reports):
        d = direct.execute(Call(op, ins, params, ExecContext(device_time_ns=t)))
        (o,), (od,) = rep.outputs, d.outputs
        assert o.data.tobytes() == od.data.tobytes() and o.digest() == od.digest()
        assert o.prov.producer == h.id and o.prov.op == op and o.prov.origin == "engine-output"
        assert o.prov.inputs == tuple(v.digest() for v in ins) and o.prov.seed is None
        assert rep.usage.detail["age_s"] == d.usage.detail["age_s"]
        assert rep.usage.conversions == d.usage.conversions
        assert rep.usage.energy_proxy_j == d.usage.energy_proxy_j
        if op == "linalg.matvec":
            assert od.bound.derivation == "modelled" and o.bound.derivation == "claimed"
            assert rep.detail["cap"]["limit"] == "claimed" and rep.detail["cap"]["family"] == "unknown"
            assert o.bound.kind == "prob.abs" and o.bound.delta == od.bound.delta
            assert np.array_equal(o.bound.eps, od.bound.eps)
        else:
            assert o.bound.kind == "unknown" and rep.detail["cap"]["family"] == "unknown"
    assert reports[0].usage.detail["programming_events"] == 1
    assert reports[1].usage.detail["programming_events"] == 0
    assert abs(reports[1].usage.detail["age_s"] - 600.0) < 1e-9          # the frame's device time
    assert not np.array_equal(reports[0].outputs[0].data, reports[1].outputs[0].data)


@needs_digest
def test_shipped_descriptor_is_the_derived_default():
    """descriptor.json is what describe() derives for the manifest's config
    (gen_descriptors.py), apart from implementation.version (set at load),
    so a reader of the file sees the engine's real statement, not a
    template: in particular the default matvec sigma_rel is not 0 (a zero
    would claim a noiseless engine) and equals the envelope of the default
    parameters. It also advertises the solve's optional `out_range`
    parameter in advisory.params, where the coordinator's refine strategy
    looks for it (without it a clipping analog correction is never retried
    with a wider range). Catches: a stale JSON after a model change; a
    placeholder error model shipped as if it were the engine's claim; the
    out_range parameter undiscoverable by the coordinator."""
    mod = _engine_module()
    with open(os.path.join(PLUGIN_DIR, "descriptor.json")) as f:
        doc = json.load(f)
    assert D.check_document(doc) is None
    want = mod.build_descriptor()
    doc["implementation"]["version"] = want["implementation"]["version"]
    assert doc == want
    with open(MANIFEST) as f:
        assert json.load(f)["config"] == mod.MANIFEST_CONFIG
    em = [e for e in doc["operations"] if e["op"] == "linalg.matvec"][0]["error_model"]
    _, _, p = mod.parse_config({})
    assert em == {"family": "unknown", "provenance": "claimed"}     # F-A1
    assert doc["advisory"]["derived_error_model"]["relative_part"]["sigma_rel"] == mod.sigma_rel_envelope(p)[0] > 0.02
    assert loader.load_manifest(MANIFEST).descriptor == mod.build_descriptor()
    assert doc["advisory"]["params"]["linalg.solve"]["out_range"]["default"] == p.solve_out_range
    assert loader.load_manifest(MANIFEST, {"solve_out_range": 4.0}).descriptor[
        "advisory"]["params"]["linalg.solve"]["out_range"]["default"] == 4.0


# ===================================================================== slow --
@pytest.mark.slow
def test_coverage_large_run(request):
    """The coverage test at T = 20000 calls (delta = 1.01e-3), read at
    3000 s of a 3600 s programming life (rs near its maximum, where the
    lognormal drift tail is heaviest): CP lower end <= delta; reported with
    its interval, whose upper end can then fall below delta (0 failures in
    20000 give 1.8e-4). Slow (about 45 s; run with -m slow)."""
    if not _slow_selected(request):
        pytest.skip("run with -m slow")
    e = engine(p_stuck=0.005, program_verify=True, max_age_s=3600.0)
    T, m, n = 20000, 16, 16
    fails, efails, delta = _coverage_run(e, T, m, n, 3000.0, seed=303)
    ci = mlog.proportion_ci(fails, T)
    print(f"\ncoverage (slow): {fails}/{T}, CP95 {ci['lo']:.2e}..{ci['hi']:.2e}, delta {delta:.3e} [computed]")
    assert ci["lo"] <= delta


@pytest.mark.slow
def test_solve_time_report(request):
    """Wall time of one linalg.solve with default noise at n = 128 and 256
    (task item 5; the first hybrid calls it many times), reported as
    medians with 95 % order-statistic intervals (eca.mlog.median_ci):
    first call (programming included; 11 fresh engines), repeated calls at
    one device time (settle-cache hit; 31), repeated calls at a new device
    time each (cache miss, as under an advancing virtual clock; 31), and
    through execute (Values, digest; 31). 31 samples give a median interval
    between order statistics 10 and 22. Python wall times on this host,
    prototype limit; the only assertion is that the medians stay below the
    descriptor's upper time model. Run with -m slow."""
    if not _slow_selected(request):
        pytest.skip("timing report: run with -m slow")
    import time
    rng = np.random.default_rng(801)
    for n in (128, 256):
        A, b = _system(n, 100.0, rng)
        Av, bv = f64_value(A), f64_value(b)

        def t_ns(f):
            t0 = time.perf_counter_ns()
            f()
            return time.perf_counter_ns() - t0
        first = []
        for k in range(11):
            e = engine(seed=k)
            first.append(t_ns(lambda: e.simulate_solve(A, b, 0, key="A", out_range=64.0)))
        e = engine(seed=99)
        e.simulate_solve(A, b, 0, key="A", out_range=64.0)
        hit = [t_ns(lambda: e.simulate_solve(A, b, 0, key="A", out_range=64.0)) for _ in range(31)]
        miss = [t_ns(lambda k=k: e.simulate_solve(A, b, (k + 1) * S, key="A", out_range=64.0)) for k in range(31)]
        ex = []
        for k in range(31):
            Av, bv = f64_value(A), f64_value(b)               # fresh Values: digest not memoized
            ex.append(t_ns(lambda: e.execute(Call("linalg.solve", [Av, bv], {"out_range": 64.0},
                                                  ExecContext(device_time_ns=0)))))
        model = D.cost_bound(e.op_entry("linalg.solve")["cost_model"], {"n": n})["time_ns"]
        for name, xs in (("first call", first), ("cache hit", hit), ("cache miss", miss), ("execute, hit", ex)):
            ci = mlog.median_ci(np.array(xs) / 1e6)
            print(f"\nanalog solve n={n} {name}: median {np.median(xs) / 1e6:.2f} ms, "
                  f"95% CI [{ci['lo']:.2f}, {ci['hi']:.2f}] ms, {len(xs)} samples [measured]", end="")
            assert np.median(xs) <= model
        print(f"\n  (descriptor upper time model {model / 1e6:.1f} ms)")
