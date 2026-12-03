"""Analog in-memory-computing engine: an emulated crossbar that performs
`linalg.matvec` and a one-step closed-loop `linalg.solve`.

**This is an emulator, not a device.** Prototype limits, labelled once here
and again in README.md:
- *Emulated noise.* Every noise source is drawn from NumPy's PCG64DXSM
  generator under the model below. It is a model of a mid-range resistive
  crossbar, with parameters recalled from the literature and tagged
  [unverified] in README.md; it is not a measurement of any device.
- *Binary64 host arithmetic.* The analog sums and the settled state of the
  solver are computed in IEEE binary64 (canonical-order NumPy element
  operations, no BLAS, so that runs are bit-reproducible). A physical array
  sums currents in continuous time; the emulator's rounding is included in the
  per-call local error as a separate, generous host term.
- *Python speed.* `time_ns` in the descriptor is this emulator's wall time
  (Python), not a device's. A device-time PROXY is reported per call in
  `usage.detail["device_time_ns_proxy"]`.
- *Energy is the PROXY* of `eca/energy.py` (constants [unverified]).

What the descriptor states (and only that; `describe`): what a physical
engine's datasheet or calibration could state, namely the array size, the
noise parameters and a reprogramming policy. Never the emulator's seed or
its random-number generator: the seed is configuration of this vehicle only,
and `replay` is `log-required` because physical noise cannot be replayed.

Signal chain of `linalg.matvec` (A m x n, x n -> y m), with g_max = 1:
1. Mapping, once per programming: w = max|A| / g_max; each A_ij is a
   differential pair (G+, G-) = (max(A_ij, 0), max(-A_ij, 0)) / w, optionally
   quantized to `g_levels` levels on [0, g_max].
2. Programming noise G = G_target * max(0, 1 + sigma_prog * xi), xi ~ N(0, 1)
   per device; stuck devices (probability p_stuck each) sit at 0 or g_max
   (fraction f_sa1 at g_max) instead; drift coefficients nu ~ N(nu_mean,
   nu_std) per device. All drawn once per programming.
3. Drift at read time: G(t) = G * (max(age, t0) / t0)^(-nu), t0 = 1 s,
   age from the coordinator's virtual clock (ExecContext.device_time_ns) minus
   the programming time; stuck devices do not drift. Optional global
   compensation multiplies outputs by c = (max(age, t0)/t0)^nu_mean. The array
   is reprogrammed when age > max_age_s, on a new matrix, or when the virtual
   clock goes backwards.
4. DAC: x_n = x / max|x|, quantized to dac_bits (signed uniform).
5. Currents I = (G+ - G-)(t) x_q, plus read noise N(0, (sigma_read n g_max)^2)
   per output per call.
6. ADC: adc_bits over [-adc_range n g_max, +adc_range n g_max], clipping
   counted.
7. De-scaling: y = c * ADC(I) * w * max|x| in binary64, evaluated as
   ldexp(((c ADC(I)) mw) mx, ew + ex) with w = mw 2^ew and max|x| = mx 2^ex
   (frexp), so that no intermediate underflows or overflows before the
   power-of-two scale is applied (review EMU-1). Bit-identical to
   ((c ADC(I)) w) max|x| whenever that order had no underflow or overflow
   [reasoned; computed: tests/test_review_emulators.py].

Per-call local error (attached to every matvec output, derivation
`modelled`): for each element, k-sigma of the Gaussian part (programming
noise and drift spread of the devices not known to be stuck, inflated by
the skew factor for the lognormal drift tail, plus read noise), plus the
mean device deviation (drift and the clip at zero conductance), plus
deterministic terms the engine knows from its own ranges (DAC, ADC,
conductance quantization, stuck devices identified by program-and-verify,
host rounding). Clipped elements get +inf. The failure probability is the
union bound delta = m * E_k over the m outputs, E_k the certified upper
bound on erfc(k / sqrt 2) of eca.spec.uncertainty Section 5 (C9b table).
All bound arithmetic is BA64 (eca.core.ba64).

The probability is over the programming draw (programming noise, drift
coefficients, stuck devices) and the call's read noise. Calls that share a
programming share its draw: a retry on the same programming is NOT a fresh
candidate in the sense of R-SELECT item 2 (eca.spec.uncertainty 8); only
the read noise is fresh. README "Replay and selection".

Stuck devices are always in that bound (review EMU-2). With
`program_verify` on, the engine reads back its devices after programming,
identifies the ones that do not respond (modelled as perfect
identification), and adds their known deviations to the deterministic term;
it never silently corrects them. With `program_verify` off the stuck devices
are unidentified, and the bound covers them from the datasheet rate p_stuck:
per output row, at most t - 1 of the N = 2 nnz(x_q) devices that can affect
it are stuck, except with probability <= C(N, t) p_stuck^t (union over
t-subsets), t the least count with that tail <= E_k; delta gains m times the
tail and eps gains the worst case of t - 1 stuck devices
(`stuck_count_bound`, README section 3).
"""
from __future__ import annotations

import copy
import functools
import hashlib
import math
import time
from collections import OrderedDict
from dataclasses import dataclass

import numpy as np

from eca import energy, formalref
from eca.contracts import descriptors as D
from eca.core import ba64
from eca.core.compose import LocalError, propagate
from eca.core.value import Bound, Prov, Repr, Value
from eca.engines.api import Call, Engine, Result, Usage

G_MAX = 1.0                      # conductances normalized to g_max (model constant)
T0_S = 1.0                       # drift reference time after programming (model constant)
U64 = 2.0 ** -53
ETA = math.nextafter(0.0, 1.0)   # 2^-1074, BA64's rounded-up eta for binary64
EXP_MARGIN = 2.0 ** -40          # relative margin on libm exp/expm1/pow results [reasoned]

# Programming energy per cell (PROXY, [unverified]): eca/energy.py's
# ANALOG_PROGRAM_CELL. Order of magnitude of a few program-and-verify pulses
# on two devices.
PROGRAM_CELL_J = energy.ANALOG_PROGRAM_CELL     # kept as an alias; the constant lives in eca/energy.py

# Device-time PROXY (ns), reported in usage.detail only; [unverified].
DEVICE_NS = {"settle_mvm": 100.0, "settle_solve": 1000.0, "dac": 1.0, "adc": 10.0,
             "program_cell": 1000.0}

# Wall-time cost model of THIS EMULATOR (Python), ns. Upper bounds set from
# measured maxima times a safety factor (README "Cost model"); prototype limit.
# The matvec constant covers one skew-factor quadrature (a call at a new
# virtual age: up to 44 ms measured over the parameter grid) with a factor ~3.
WALL_NS = {
    "matvec": {"const": 1.5e8, "mn": 2500.0, "n": 2.0e4, "m": 2.0e3},
    "solve": {"const": 1.0e7, "n3": 6.0, "n2": 2500.0, "n": 2.0e4},
}

OPS = ("linalg.matvec", "linalg.solve")
SIGMA_PROG_MAX = 0.25
# Largest drift spread rs = nu_std ln(max_age_s / t0) the configuration
# accepts (review EMU-5). The moment formulas overflow binary64 near
# rs = 18.8 (e^(2 rs^2)), and libm's exp raises above rs = 26.6; at and below
# 8 every moment is finite (e^(2 * 64) = 3.9e55) and the skew factor's
# quadrature agrees with mpmath and covers the single-device tail at the
# points checked up to rs = 8 [computed: tests/test_review_emulators.py
# ::test_emu5_skew_factor_validated_up_to_rs_max]. Physically rs = 8 is far
# beyond any device we model (nu_std = 0.58 over 1e6 s) [reasoned].
RS_MAX = 8.0
EXP_ARG_MAX = 709.0              # math.exp(x) is finite below this [reasoned: ln(DBL_MAX) = 709.78]

DEFAULTS = {
    # vehicle-only configuration (never in the descriptor)
    "instance": "analog",
    "seed": 0,
    # array
    "rows": 512, "cols": 512, "arrays": 1,
    # devices
    "g_levels": 0,
    "sigma_prog": 0.02,
    "p_stuck": 1e-3,
    "f_sa1": 0.5,
    "program_verify": True,
    "nu_mean": 0.05,
    "nu_std": 0.01,
    "max_age_s": 3600.0,
    "drift_compensation": True,
    # converters and read-out
    "dac_bits": 8,
    "adc_bits": 8,
    "adc_range": 0.25,
    "sigma_read": 5e-4,
    # per-call bound policy
    "k_sigma": 4,
    # solver
    "loop_gain_error": 0.0,
    "solve_out_range": 16.0,
}
VEHICLE_ONLY = ("instance", "seed")


@dataclass(frozen=True)
class Params:
    """Validated device parameters (everything in DEFAULTS except the
    vehicle-only keys)."""
    rows: int
    cols: int
    arrays: int
    g_levels: int
    sigma_prog: float
    p_stuck: float
    f_sa1: float
    program_verify: bool
    nu_mean: float
    nu_std: float
    max_age_s: float
    drift_compensation: bool
    dac_bits: int
    adc_bits: int
    adc_range: float
    sigma_read: float
    k_sigma: int
    loop_gain_error: float
    solve_out_range: float

    def datasheet(self) -> dict:
        """The parameters a physical engine's datasheet/calibration states."""
        return {
            "array": [self.rows, self.cols], "arrays": self.arrays, "g_max": G_MAX, "t0_s": T0_S,
            "g_levels": self.g_levels, "sigma_prog": self.sigma_prog, "p_stuck": self.p_stuck,
            "f_sa1": self.f_sa1, "program_verify": self.program_verify, "nu_mean": self.nu_mean,
            "nu_std": self.nu_std, "max_age_s": self.max_age_s,
            "drift_compensation": self.drift_compensation, "dac_bits": self.dac_bits,
            "adc_bits": self.adc_bits, "adc_range": self.adc_range, "sigma_read": self.sigma_read,
            "k_sigma": self.k_sigma, "loop_gain_error": self.loop_gain_error,
            "solve_out_range": self.solve_out_range,
        }


def parse_config(config: dict | None) -> tuple[str, int, Params]:
    """(instance name, emulator seed, Params). Unknown keys and out-of-range
    values are refused, so a typo in an override never runs silently."""
    cfg = dict(DEFAULTS)
    for k, v in (config or {}).items():
        if k not in DEFAULTS:
            raise ValueError(f"analog engine: unknown config key {k!r}")
        cfg[k] = v

    def _int(k, lo, hi):
        v = cfg[k]
        if isinstance(v, bool) or not isinstance(v, (int, np.integer)) or not lo <= int(v) <= hi:
            raise ValueError(f"analog engine: {k} must be an integer in [{lo}, {hi}], got {v!r}")
        return int(v)

    def _flt(k, lo, hi, lo_open=False):
        v = cfg[k]
        if isinstance(v, bool) or not isinstance(v, (int, float, np.floating, np.integer)):
            raise ValueError(f"analog engine: {k} must be a number, got {v!r}")
        v = float(v)
        if not (math.isfinite(v) and (v > lo if lo_open else v >= lo) and v <= hi):
            raise ValueError(f"analog engine: {k} must be in {'(' if lo_open else '['}{lo}, {hi}], got {v!r}")
        return v

    def _bool(k):
        v = cfg[k]
        if not isinstance(v, (bool, np.bool_)):
            raise ValueError(f"analog engine: {k} must be a boolean, got {v!r}")
        return bool(v)

    inst = cfg["instance"]
    if not isinstance(inst, str) or not inst:
        raise ValueError("analog engine: instance must be a non-empty string")
    seed = _int("seed", 0, 2 ** 63 - 1)
    g_levels = _int("g_levels", 0, 2 ** 20)
    if g_levels == 1:
        raise ValueError("analog engine: g_levels must be 0 (continuous) or >= 2")
    p = Params(
        rows=_int("rows", 1, 1 << 16), cols=_int("cols", 1, 1 << 16), arrays=_int("arrays", 1, 1024),
        g_levels=g_levels,
        # <= SIGMA_PROG_MAX: the skew factor centres a device's tail at the
        # unclipped mean; the clip's shift is inside its margin only up to
        # there (device_tails; README "Per-call bound")
        sigma_prog=_flt("sigma_prog", 0.0, SIGMA_PROG_MAX),
        p_stuck=_flt("p_stuck", 0.0, 1.0),
        f_sa1=_flt("f_sa1", 0.0, 1.0),
        program_verify=_bool("program_verify"),
        nu_mean=_flt("nu_mean", 0.0, 1.0),
        nu_std=_flt("nu_std", 0.0, 1.0),
        max_age_s=_flt("max_age_s", 0.0, 1e12, lo_open=True),
        drift_compensation=_bool("drift_compensation"),
        dac_bits=_int("dac_bits", 2, 52),
        adc_bits=_int("adc_bits", 2, 52),
        adc_range=_flt("adc_range", 0.0, 1e6, lo_open=True),
        sigma_read=_flt("sigma_read", 0.0, 1.0),
        k_sigma=_int("k_sigma", 1, 8),
        loop_gain_error=_flt("loop_gain_error", 0.0, 0.5),
        solve_out_range=_flt("solve_out_range", 0.0, 1e300, lo_open=True),
    )
    rs_max = p.nu_std * math.log(max(p.max_age_s, T0_S) / T0_S)
    if not rs_max <= RS_MAX:
        raise ValueError(f"analog engine: nu_std * ln(max_age_s / t0) = {rs_max:.6g} exceeds {RS_MAX:g}, the "
                         f"largest drift spread whose moments and skew factor are validated (README 3.4)")
    return inst, seed, p


# ------------------------------------------------------------ noise statistics --
def _exp(x: float) -> float:
    """math.exp, +inf instead of OverflowError (review EMU-5)."""
    return math.exp(x) if x < EXP_ARG_MAX else math.inf


def _expm1(x: float) -> float:
    return math.expm1(x) if x < EXP_ARG_MAX else math.inf


def _up_rel(x: float, rel: float = EXP_MARGIN) -> float:
    """x enlarged by a relative margin, rounded up (x >= 0)."""
    return ba64.mul_up(x, 1.0 + rel) if x > 0 else 0.0


def clip_excess(sigma: float) -> float:
    """Upper bound h on E[max(0, 1 + sigma xi)] - 1, xi ~ N(0, 1).

    The exact excess is sigma phi(1/sigma) - Phi(-1/sigma), which lies in
    [0, sigma phi(1/sigma)] (the clip at zero conductance only raises the
    mean) [reasoned]. h = sigma phi(1/sigma) is 3.4e-5 at sigma = 0.25
    (exact excess 1.8e-6) and below 1e-20 at sigma <= 0.1 [computed]."""
    if sigma <= 0.0:
        return 0.0
    z = 1.0 / sigma
    v = sigma * math.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)     # exp underflows to 0, never raises
    return _up_rel(v, 8 * EXP_MARGIN) if v > 0 else ETA


def device_moments(sigma_prog: float, nu_mean: float, nu_std: float, L: float, c: float) -> tuple[float, float]:
    """Upper bounds on |E[D]| and sd(D) for the relative deviation of one
    non-stuck device at read time,

        D = c * max(0, 1 + sigma_prog xi) * tau^(-nu) - 1,  tau = e^L,
        xi ~ N(0, 1), nu ~ N(nu_mean, nu_std^2) independent.

    Moments of the lognormal tau^(-nu) = exp(-nu L): E = exp(-nu_mean L + s/2),
    E[.^2] = exp(-2 nu_mean L + 2 s), s = (nu_std L)^2. With A = max(0, 1 +
    sigma xi): E[A] in [1, 1 + h] (h = clip_excess) and E[A^2] <= 1 + sigma^2
    [reasoned]. So, with m1 = c exp(-nu_mean L + s/2),
    |E[D]| = |m1 E[A] - 1| <= |m1 - 1| + m1 h, and
    Var[D] <= c^2 exp(-2 nu_mean L + s) (sigma^2 e^s + expm1(s)) (the
    unclipped variance, written without cancellation; the clip can only
    lower it because E[A^2] <= 1 + sigma^2 and E[A] >= 1) [reasoned].
    libm results get a relative margin (EXP_MARGIN) and BA64 rounding.
    Beyond binary64's range a moment is +inf (state nothing), never an
    exception (review EMU-5)."""
    s = (nu_std * L) ** 2
    m1 = c * _exp(-nu_mean * L + s / 2.0)
    mean_abs = abs(m1 - 1.0)
    # absolute slack for the cancellation in m1 - 1 and libm error in m1
    mean_abs = ba64.add_up(mean_abs, ba64.mul_up(16.0 * U64, max(1.0, m1)))
    h = clip_excess(sigma_prog)
    if h > 0:
        mean_abs = ba64.add_up(mean_abs, ba64.mul_up(_up_rel(m1), h))
    var = (c * c) * _exp(-2.0 * nu_mean * L + s) * (sigma_prog * sigma_prog * _exp(s) + _expm1(s))
    sd = _up_rel(ba64.sqrt_up(_up_rel(max(var, 0.0), 8 * EXP_MARGIN)))
    return float(mean_abs), float(sd)


def erfc_vec(x) -> np.ndarray:
    """Vectorized complementary error function: the Chebyshev-fitted form of
    Numerical Recipes' erfcc [unverified as a citation: recalled]; its
    relative error against math.erfc is <= 1.2e-7 on [-6, 26.5]
    [computed: tests/test_analog.py::test_erfc_vec_accuracy]. Used only for
    the skew factor below, which allows for it."""
    x = np.asarray(x, dtype=np.float64)
    z = np.abs(x)
    t = 1.0 / (1.0 + 0.5 * z)
    poly = -1.26551223 + t * (1.00002368 + t * (0.37409196 + t * (0.09678418 + t * (
        -0.18628806 + t * (0.27886807 + t * (-1.13520398 + t * (1.48851587 + t * (
            -0.82215223 + t * 0.17087277))))))))
    with np.errstate(under="ignore"):
        ans = t * np.exp(-z * z + poly)
    return np.where(x >= 0, ans, 2.0 - ans)


ERFC_REL_ERR = 1.2e-7


def _upper_tail(x):
    """P[N(0,1) > x], vectorized (relative error <= ERFC_REL_ERR)."""
    return 0.5 * erfc_vec(np.asarray(x) / math.sqrt(2.0))


QUAD_N = 2001


def _gauss_grid(lo: float = -20.0, hi: float = 20.0, n: int = QUAD_N):
    """Trapezoid nodes and N(0, 1)-density weights on [lo, hi]."""
    t = np.linspace(lo, hi, n)
    w = np.exp(-0.5 * t * t) * ((t[1] - t[0]) / math.sqrt(2.0 * math.pi))
    w[0] *= 0.5
    w[-1] *= 0.5
    return t, w


def device_tails(sigma: float, rs: float, T: np.ndarray, m1: float) -> np.ndarray:
    """P[|F - E F| > T_l] for each threshold T_l, where
    F = max(0, 1 + sigma xi) e^(rs z), xi and z independent N(0, 1) and
    E F = m1 = e^(rs^2 / 2) (rs > 0).

    One variable is integrated numerically (trapezoid, QUAD_N points on
    [-20, 20]) and the other in closed form (Gaussian tail), choosing the
    order that keeps the integrand smooth on the grid's scale: over z when
    sigma >= rs, over xi otherwise [reasoned]; checked against mpmath at 30
    digits on a grid of (sigma, rs) including sigma/rs in [1e-2, 1e2]
    [computed: tests/test_analog.py::test_device_tails_against_mpmath].

    Centred at m1, the unclipped mean. The clip at zero conductance moves
    the true mean up by at most h m1 (h = clip_excess(sigma)), and
    h m1 <= 1e-3 sd(D) for sigma <= SIGMA_PROG_MAX (phi(4) = 1.3e-4 and
    sd(D) >= sigma m1); the skew factor's 0.1 % margin absorbs it
    [reasoned]. That is why config refuses sigma_prog > SIGMA_PROG_MAX."""
    with np.errstate(over="ignore", divide="ignore", under="ignore"):
        # overflow to +inf only drives a tail to 0 or 1, which is its value
        return _device_tails(sigma, rs, T, m1)


def _device_tails(sigma: float, rs: float, T, m1: float) -> np.ndarray:
    T = np.atleast_1d(np.asarray(T, dtype=np.float64))
    hi_v = (m1 + T)[:, None]
    lo_v = (m1 - T)[:, None]
    pos = lo_v > 0
    if sigma == 0.0:
        p = _upper_tail(np.log(hi_v[:, 0]) / rs)
        p = p + np.where(pos[:, 0], _upper_tail(-np.log(np.where(pos[:, 0], lo_v[:, 0], 1.0)) / rs), 0.0)
        return p
    if sigma >= rs:
        z, w = _gauss_grid()
        B = np.exp(rs * z)[None, :]
        p_up = _upper_tail((hi_v / B - 1.0) / sigma)
        p_lo = np.where(pos, _upper_tail(-(np.where(pos, lo_v, 0.0) / B - 1.0) / sigma), 0.0)
        return np.sum(w[None, :] * (p_up + p_lo), axis=1)
    a0 = max(-1.0 / sigma, -20.0)
    xi, w = _gauss_grid(a0, 20.0)
    A = np.maximum(1.0 + sigma * xi, 1e-300)[None, :]
    p_up = _upper_tail(np.log(hi_v / A) / rs)
    p_lo = np.where(pos, _upper_tail(np.log(A / np.where(pos, lo_v, 1.0)) / rs), 0.0)
    p = np.sum(w[None, :] * (p_up + p_lo), axis=1)
    if a0 > -20.0:                                   # F = 0 below the clip
        p = p + np.where(pos[:, 0], 0.5 * math.erfc((1.0 / sigma) / math.sqrt(2.0)), 0.0)
    return p


BISECT_STEPS = 24


@functools.lru_cache(maxsize=8192)
def _skew_cached(sigma: float, rs: float, k: int) -> float:
    """max_{j=k..8} q_j / (j sd), bisection on all levels at once. +inf
    (state nothing) where sd(D) is not a finite binary64 number (review
    EMU-5: it used to raise OverflowError, or return 1.001 from a NaN)."""
    ek = formalref.uncertainty().ERFC_K_SQRT2_UP
    s = rs * rs
    if not 2.0 * s < EXP_ARG_MAX:
        return math.inf
    m1 = math.exp(s / 2.0)
    sd = math.sqrt(math.exp(s) * (sigma * sigma * math.exp(s) + math.expm1(s)))
    if not (math.isfinite(sd) and sd > 0.0):
        return math.inf
    levels = np.arange(k, 9, dtype=np.float64)
    target = np.array([ek[int(j)] for j in levels]) * (1.0 - 10 * ERFC_REL_ERR)
    lo = levels * sd * 0.5
    hi = levels * sd * 4.0
    for _ in range(60):                     # widen until every bracket holds
        bad = device_tails(sigma, rs, hi, m1) > target
        if not np.any(bad):
            break
        lo = np.where(bad, hi, lo)
        hi = np.where(bad, 2.0 * hi, hi)
    else:
        return math.inf                     # no verified upper bracket: state nothing
    # `hi` always satisfies tail(hi) <= target, so stopping early only
    # over-estimates kappa (by <= 3.5 / 2^24 relative here) [reasoned]
    for _ in range(BISECT_STEPS):
        mid = 0.5 * (lo + hi)
        above = device_tails(sigma, rs, mid, m1) > target
        lo = np.where(above, mid, lo)
        hi = np.where(above, hi, mid)
    kap = float(np.max(hi / (levels * sd)))
    if not math.isfinite(kap):
        return math.inf
    return max(1.0, kap) * (1.0 + 1e-3)


def skew_factor(sigma_prog: float, rs: float, k: int) -> float:
    """Gaussian-equivalent inflation of a device's sd for the k-sigma bound.

    D + 1 = g * max(0, 1 + sigma xi) * e^(rs z) (rs = nu_std L, z the
    standardized drift coefficient, g = c e^(-nu_mean L) a constant) is a
    product of a Gaussian and a lognormal factor, and its upper tail is
    heavier than Gaussian: a drift coefficient 4.6 sd below its mean at
    L = ln 3000 (nu_std = 0.01, sigma_prog = 0) moves D by +5.5 of its sd,
    and one 4.6 sd above it by -3.9 [computed: notes/friction-analog.md,
    F-A3]; an earlier version of this docstring said 6.2. The
    factor kappa = max_{j=k..8} q_j / (j sd(D)), q_j the exact two-sided
    E_j-quantile of |D - E D| under this model (quadrature, `device_tails`),
    makes P[|D - E D| > j kappa sd(D)] <= E_j for every integer level j from
    k to 8 for one device; it is independent of g (scale invariance)
    [reasoned]. Sums over many devices are closer to Gaussian; that the
    inflated Gaussian statement covers them is a modelling assumption,
    checked by the coverage tests, not proved. kappa is computed at the
    exact rs (cached per value; 3-44 ms per new value on this host,
    [measured], README "Cost model"): it is NOT
    monotone in rs (a dip of ~1e-5 relative at small rs when sigma = 0.1
    [computed]), so rounding rs to a grid could under-cover; an earlier
    version that did so failed tests/test_analog.py. The result is enlarged
    by 0.1 % for the quadrature and erfc approximation. kappa = 1 when
    rs = 0 (Gaussian)."""
    if rs <= 0.0:
        return 1.0
    return _skew_cached(float(sigma_prog), float(rs), int(k))


def stuck_count_bound(N: int, p_stuck: float, k: int) -> tuple[int, float]:
    """(t, tau) for unidentified stuck devices (program_verify off; review
    EMU-2). Of the N devices that can affect one output row, the number S
    that are stuck is Binomial(N, p_stuck) under the engine's own model
    (each device stuck independently with probability p_stuck). Union over
    the t-subsets: P[S >= t] <= C(N, t) p_stuck^t [reasoned]. t is the least
    count in 1..N with that tail <= E_k (the per-element budget of the
    Gaussian part), and tau the tail, both rounded up (each factor
    nextafter-ed upward, as BA64 does); if no count qualifies, t = N + 1 and
    tau = 0 (S <= N always). t = 1 is the plain union bound N p_stuck."""
    if N <= 0:
        return 1, 0.0
    ek = formalref.uncertainty().ERFC_K_SQRT2_UP[int(k)]

    def up(v: float) -> float:
        return math.nextafter(v, math.inf)
    term = 1.0
    for t in range(1, N + 1):
        # C(N, t) p^t = C(N, t-1) p^(t-1) * (N - t + 1) / t * p, every step rounded up
        term = up(up(term * up((N - t + 1) / t)) * p_stuck)
        if term <= ek:
            return t, float(term)
    return N + 1, 0.0


def sigma_rel_envelope(p: Params) -> tuple[float, dict]:
    """The descriptor's `gaussian-noise` sigma_rel: an upper bound, over every
    age in [0, max_age_s], on |E[D]| + sd(D) of a device's relative deviation.

    - sd: Var[D] = f(L) e^s (sigma^2 e^s + expm1(s)) with f = c^2 e^(-2 nu_mean L)
      equal to 1 under compensation and <= 1 without (nu_mean >= 0); the rest
      increases with L, so L = L_max bounds it [reasoned].
    - mean: E[1 + D] = (c e^(-nu_mean L)) e^(s/2) E[A] lies in
      [e^(-nu_mean L_max), (1 + h) e^(s_max/2)] without compensation (the
      exponent -nu_mean L + s(L)/2 is convex in L, so its extremes over
      [0, L_max] are at the ends) and in [1, (1 + h) e^(s_max/2)] with it;
      h = clip_excess(sigma_prog) [reasoned].
    - The family has only an ABSOLUTE `bias`, so the relative mean deviation is
      folded into sigma_rel (bias stated 0). That is conservative for every
      consumer that goes through C9a/C9b with k >= 1: mu + k sigma >=
      |m| s_i + k sd s_i [reasoned]. Friction F-A2.
    Returns (sigma_rel, parts) with the parts for the README/tests."""
    Lmax = math.log(max(p.max_age_s, T0_S) / T0_S)
    s = (p.nu_std * Lmax) ** 2
    h = clip_excess(p.sigma_prog)
    up_env = ba64.add_up(_expm1(s / 2.0), ba64.mul_up(_up_rel(_exp(s / 2.0)), h))
    if p.drift_compensation:
        mean_env = up_env
    else:
        mean_env = max(-math.expm1(-p.nu_mean * Lmax), up_env)
    var_env = _exp(s) * (p.sigma_prog * p.sigma_prog * _exp(s) + _expm1(s))
    mean_env = _up_rel(mean_env, 8 * EXP_MARGIN)
    sd_env = _up_rel(ba64.sqrt_up(_up_rel(var_env, 8 * EXP_MARGIN)))
    # The family declares Gaussian errors (dist.moments, family gaussian), so
    # a consumer applies C9b with any k in 1..8: inflate sd by the skew factor
    # over all those levels (friction F-A3). kappa is not monotone in rs, so
    # take its maximum over a grid of ages up to L_max (plus 1e-4 for the
    # spacing; its dips are ~1e-5 relative [computed]).
    rs_max = p.nu_std * Lmax
    kap = 1.0
    if rs_max > 0:
        for f in (1.0, 0.8, 0.6, 0.45, 0.3, 0.2, 0.1, 0.03, 0.01, 1e-3):
            kap = max(kap, skew_factor(p.sigma_prog, rs_max * f, 1))
        kap = ba64.mul_up(kap, 1.0 + 1e-4)
    total = ba64.add_up(mean_env, ba64.mul_up(kap, sd_env))
    return float(total), {"L_max": Lmax, "mean_env": mean_env, "sd_env": sd_env, "skew": kap}


# ---------------------------------------------------------------- the array --
@dataclass
class _Array:
    """One programmed crossbar (emulator state; never described)."""
    key: str
    shape: tuple[int, int]
    t_prog_ns: int
    index: int               # programming counter
    w: float                 # weight scale max|A| / g_max
    An: np.ndarray           # (m, n) fl(A / w), the normalized target
    Gq: np.ndarray           # (2, m, n) quantized device targets [G+, G-]
    G0: np.ndarray           # (2, m, n) programmed conductances of non-stuck devices
    nu: np.ndarray           # (2, m, n) drift coefficients
    stuck: np.ndarray        # (2, m, n) bool
    stuck_val: np.ndarray    # (2, m, n) 0 or g_max
    known_stuck: np.ndarray  # (2, m, n) bool: what program-and-verify identified
    # emulator shortcut, not physics: the factorization of the settled
    # conductance matrix at one virtual time, (now_ns, factors or None if
    # singular). The settled state is a function of (programming, time) only,
    # so reusing it changes no output bit; usage is charged per call as before.
    settle_cache: tuple | None = None


class SingularSettle(Exception):
    pass


def _lu_factor(M: np.ndarray):
    """Gaussian elimination with partial pivoting, element operations only
    (no BLAS), so the emulated settled state is bit-reproducible. Returns
    (U, pivots, multipliers), the multipliers of step k as they were at step
    k (not permuted by later row swaps), so that `_lu_apply` repeats the
    exact operation sequence of the interleaved elimination. Raises
    SingularSettle on an exactly zero (or non-finite) pivot. Prototype
    limit: a physical solver settles to M^-1 v in continuous time; this is
    binary64."""
    a = np.array(M, dtype=np.float64, copy=True)
    n = a.shape[0]
    piv = []
    mult = []
    for k in range(n):
        p = k + int(np.argmax(np.abs(a[k:, k])))
        if not a[p, k] != 0.0 or not np.isfinite(a[p, k]):
            raise SingularSettle()
        if p != k:
            a[[k, p]] = a[[p, k]]
        piv.append(p)
        if k + 1 < n:
            l = a[k + 1:, k] / a[k, k]
            a[k + 1:, k + 1:] -= l[:, None] * a[k, k + 1:][None, :]
            mult.append(l)
    return a, piv, mult


def _lu_apply(factors, v: np.ndarray) -> np.ndarray:
    """Solve with the factors of `_lu_factor`: forward elimination of the
    right-hand side in the order of the factorization, then back
    substitution on U. Bit-identical to eliminating `v` alongside the
    matrix [computed: tests/test_analog.py::test_solve_factor_cache_is_bit_identical]."""
    a, piv, mult = factors
    b = np.array(v, dtype=np.float64, copy=True)
    n = b.shape[0]
    for k in range(n):
        p = piv[k]
        if p != k:
            b[[k, p]] = b[[p, k]]
        if k + 1 < n:
            b[k + 1:] -= mult[k] * b[k]
    x = b
    for i in range(n - 1, -1, -1):
        x[i] = x[i] / a[i, i]
        if i:
            x[:i] -= a[:i, i] * x[i]
    return x


def _lu_solve(M: np.ndarray, v: np.ndarray) -> np.ndarray:
    """The settled state M^-1 v (factor, then apply)."""
    return _lu_apply(_lu_factor(M), v)


def _content_key(A: np.ndarray) -> str:
    h = hashlib.sha256()
    h.update(repr((A.dtype.str, A.shape)).encode())
    h.update(np.ascontiguousarray(A).tobytes())
    return "content:" + h.hexdigest()


# Skeleton from which `describe` derives the descriptor (gen_descriptors.py
# writes build_descriptor() to descriptor.json; the loader re-derives it from
# the manifest's config, so the JSON is the default instance's descriptor).
BASE_DESCRIPTOR = {
    "contract": "eca.engine", "version": {"major": 1, "label": "draft.1"},
    "id": "", "name": "", "implementation": {"lineage": D.LINEAGE, "version": ""},
    "substrate": "emulator:analog", "trust_domain": "local", "contracts": {},
    "operations": [{"op": "linalg.matvec"}, {"op": "linalg.solve"}],
}
MANIFEST_CONFIG = {"instance": "analog", "seed": 0}


def build_descriptor(config: dict | None = None) -> dict:
    """The descriptor of an instance with this configuration (defaults:
    the shipped manifest's)."""
    return AnalogEngine.describe(copy.deepcopy(BASE_DESCRIPTOR), dict(MANIFEST_CONFIG, **(config or {})))


class AnalogEngine(Engine):
    """Emulated analog crossbar engine. See the module docstring and README."""

    # ------------------------------------------------------------ descriptor --
    @classmethod
    def describe(cls, base: dict, config: dict) -> dict:
        """Derive the descriptor from the configuration, as a physical engine
        derives it from calibration: id/name from the instance, max_dims from
        the array, the matvec error model from the noise parameters, cost
        models from the converter widths (energy PROXY) and this emulator's
        wall-time coefficients. Never the seed."""
        inst, _seed, p = parse_config(config)
        d = copy.deepcopy(base)
        d["name"] = inst
        d["id"] = D.component_id(inst)
        d["implementation"] = {"lineage": D.LINEAGE, "version": D.implementation_version()}
        d["trust_domain"] = "local"
        d["contracts"] = copy.deepcopy(D.CONTRACTS_ENGINE)
        d["substrate"] = "emulator:analog"
        sq = min(p.rows, p.cols)
        sigma_rel, _parts = sigma_rel_envelope(p)
        for e in d["operations"]:
            if e["op"] == "linalg.matvec":
                e["inputs"] = [{"name": "A", "reprs": ["f64"], "max_dims": [p.rows, p.cols]},
                               {"name": "x", "reprs": ["f64"], "max_dims": [p.cols]}]
                e["outputs"] = [{"name": "y", "reprs": ["f64"], "max_dims": [p.rows]}]
                # A descriptor must not state a false claim. Draft.1's
                # gaussian-noise family cannot state the full-scale-relative
                # terms (read noise, DAC, ADC, stuck devices: friction F-A1),
                # so `gaussian-noise` with sigma_abs 0 would UNDER-state the
                # error on rows where those terms dominate. The family is
                # therefore `unknown`; the error model derived from the noise
                # parameters is stated in advisory.derived_error_model and as
                # the per-call modelled bound every output carries (session
                # lead's decision, 2026-12-02; proposal: a family that can
                # state full-scale terms, architecture/proposals/
                # 2026-12-02-ref-impl-contract-friction.md section 1).
                e["error_model"] = {"family": "unknown", "provenance": "claimed"}
                e["cost_model"] = cls._cost_model("linalg.matvec", p)
            elif e["op"] == "linalg.solve":
                e["inputs"] = [{"name": "A", "reprs": ["f64"], "max_dims": [sq, sq]},
                               {"name": "b", "reprs": ["f64"], "max_dims": [sq]}]
                e["outputs"] = [{"name": "x", "reprs": ["f64"], "max_dims": [sq]}]
                e["preconditions"] = ["square", "nonsingular"]
                # A forward error cannot be stated a priori (it depends on the
                # condition number) and draft.1 has no backward-sense family:
                # friction F-A4.
                e["error_model"] = {"family": "unknown", "provenance": "claimed"}
                e["cost_model"] = cls._cost_model("linalg.solve", p)
            e["replay"] = "log-required"
            e["verification_hooks"] = []
        d["advisory"] = {
            "datasheet": p.datasheet(),
            "units": "conductances normalized to g_max; sigma_read relative to the full-scale current "
                     "n*g_max (matvec) or solve_out_range (solve); ages in seconds of virtual device time",
            "derived_error_model": {
                "op": "linalg.matvec",
                "relative_part": {"family": "gaussian-noise", "sigma_rel": sigma_rel, "relative_to": "(|A||x|)_i",
                                  "covers": "programming variation, drift spread over [0, max_age_s], "
                                            "the conductance clip at 0"},
                "full_scale_part": "read noise sigma_read * n * g_max, DAC and ADC quantization (computed per "
                                   "call from the call's own ranges), stuck devices (stuck_devices)",
                "stuck_devices": cls._stuck_advisory(p),
                "why_not_the_family": "draft.1's gaussian-noise states sigma_abs in output units and cannot "
                                      "state full-scale-relative terms (friction F-A1), so stating it would "
                                      "under-state the error; the family is 'unknown'",
                "per_call_bound": "every output carries prob.abs (scope joint, element granularity, derivation "
                                  "modelled) from this whole model; eca.engine Rule 5.1 caps it at claimed",
            },
            "energy": energy.PROXY_LABEL,
            "time_ns": "wall time of this Python emulator (prototype limit), not a device time",
            # Optional call parameters (v0 invocation envelope; eca.engine
            # draft.1 cannot declare them, friction F-LB9), in the form the
            # coordinator's strategies read (as lowfloat does).
            "params": {"linalg.solve": {"out_range": {
                "default": p.solve_out_range,
                "meaning": "solve output ADC full scale R, normalized units of the settled state; outputs "
                           "beyond +-R clip (usage.detail clipped, out_range); a positive finite number"}}},
            "per_call_randomness": "the programming draw (programming noise, drift coefficients, stuck devices) "
                                   "is shared by every call until reprogramming; only read noise is fresh per "
                                   "call (README 'Replay and selection', friction F-A7)",
        }
        return d

    @staticmethod
    def _stuck_advisory(p: Params) -> dict:
        """How the per-call matvec bound treats stuck devices (review EMU-2:
        with program_verify off they used to be left out of a bound that
        still claimed delta ~ m E_k)."""
        if p.p_stuck == 0.0:
            mode = "none: p_stuck = 0"
        elif p.program_verify:
            mode = "identified by program-and-verify: their known deviations are in the deterministic term"
        else:
            mode = ("unidentified stuck devices (program_verify off): bounded from the datasheet rate p_stuck by a "
                    "binomial tail per output row")
        return {
            "this_configuration": mode,
            "program_verify_on": "identified devices' known deviations |c * stuck_value - target| |x_q,j| in the "
                                 "deterministic term; delta = m E_k",
            "program_verify_off": "unidentified stuck devices: of the N = 2 nnz(x_q) devices that can affect a row, "
                                  "at most t - 1 are stuck except with probability C(N, t) p_stuck^t (binomial "
                                  "tail, union over t-subsets), t the least count with that tail <= E_k; delta = "
                                  "m E_k + m C(N, t) p_stuck^t (>= 1 gives an unknown bound) and eps gains the "
                                  "worst case of t - 1 stuck devices, w max|x| max(c, 1) g_max times the sum of "
                                  "the t - 1 largest |x_q,j| (each column counted twice)",
        }

    @staticmethod
    def _cost_model(op: str, p: Params) -> dict:
        """Upper cost models. Programming is charged on EVERY call, because a
        draft.1 cost model cannot depend on state (cached programming): E-O1.
        Energy is the eca/energy.py PROXY plus PROGRAM_CELL_J; a 1 % margin
        covers the host rounding of the per-call proxy sum."""
        adc_j = energy.ADC_FOM * (2 ** p.adc_bits)
        dac_j = energy.DAC_PER_BIT * p.dac_bits
        cell_j = ba64.add_up(energy.ANALOG_MAC, PROGRAM_CELL_J)
        if p.program_verify:
            cell_j = ba64.add_up(cell_j, 2.0 * adc_j)    # read-back of both devices
        mg = 1.01
        if op == "linalg.matvec":
            w = WALL_NS["matvec"]
            return {
                "time_ns": {"terms": [{"coef": w["const"], "pow": {}},
                                      {"coef": w["mn"], "pow": {"m": 1, "n": 1}},
                                      {"coef": w["n"], "pow": {"n": 1}},
                                      {"coef": w["m"], "pow": {"m": 1}}]},
                "energy_j": {"terms": [{"coef": ba64.mul_up(cell_j, mg), "pow": {"m": 1, "n": 1}},
                                       {"coef": ba64.mul_up(dac_j, mg), "pow": {"n": 1}},
                                       {"coef": ba64.mul_up(adc_j, mg), "pow": {"m": 1}}]},
                # emulator memory: per-device state (2 devices x 5 arrays x 8 B)
                # plus temporaries, generous
                "memory_bytes": {"terms": [{"coef": 256, "pow": {"m": 1, "n": 1}},
                                           {"coef": 64, "pow": {"n": 1}}, {"coef": 64, "pow": {"m": 1}},
                                           {"coef": 65536, "pow": {}}]},
                "kind": "upper", "provenance": "claimed",
            }
        w = WALL_NS["solve"]
        return {
            "time_ns": {"terms": [{"coef": w["const"], "pow": {}}, {"coef": w["n3"], "pow": {"n": 3}},
                                  {"coef": w["n2"], "pow": {"n": 2}}, {"coef": w["n"], "pow": {"n": 1}}]},
            "energy_j": {"terms": [{"coef": ba64.mul_up(cell_j, mg), "pow": {"n": 2}},
                                   {"coef": ba64.mul_up(ba64.add_up(dac_j, adc_j), mg), "pow": {"n": 1}}]},
            "memory_bytes": {"terms": [{"coef": 320, "pow": {"n": 2}}, {"coef": 128, "pow": {"n": 1}},
                                       {"coef": 65536, "pow": {}}]},
            "kind": "upper", "provenance": "claimed",
        }

    # -------------------------------------------------------------- lifecycle --
    def __init__(self, descriptor: dict, config: dict | None = None):
        super().__init__(descriptor, config)
        self.instance, self._seed, self.p = parse_config(config)
        self._arrays: OrderedDict[str, _Array] = OrderedDict()
        self._prog_count = 0
        self._call_count = 0
        self.programming_events_total = 0
        self.last_terms: dict | None = None     # per-call bound terms (introspection for tests)
        self._ek = formalref.uncertainty().ERFC_K_SQRT2_UP

    def _rng(self, stream: int, counter: int) -> np.random.Generator:
        """Emulator RNG: PCG64DXSM seeded from (seed, stream, counter).
        stream 0 = programming draws, 1 = per-call read noise."""
        return np.random.Generator(np.random.PCG64DXSM(np.random.SeedSequence([self._seed, stream, counter])))

    # -------------------------------------------------------------- programming --
    def _program(self, key: str, A: np.ndarray, now_ns: int) -> _Array:
        p = self.p
        m, n = A.shape
        w = float(np.max(np.abs(A))) / G_MAX if A.size else 0.0
        An = A / w if w > 0 else np.zeros_like(A)
        Gt = np.stack([np.maximum(An, 0.0), np.maximum(-An, 0.0)])
        if p.g_levels:
            Lm1 = float(p.g_levels - 1)
            Gq = np.rint(Gt * Lm1) / Lm1
        else:
            Gq = Gt
        rng = self._rng(0, self._prog_count)
        index = self._prog_count
        self._prog_count += 1
        # Fixed draw order, all drawn whatever the parameters, so configs that
        # differ only in a parameter see the same device realizations.
        xi = rng.standard_normal((2, m, n))
        u_stuck = rng.random((2, m, n))
        u_sa1 = rng.random((2, m, n))
        z_nu = rng.standard_normal((2, m, n))
        G0 = Gq * np.maximum(0.0, 1.0 + p.sigma_prog * xi)
        stuck = u_stuck < p.p_stuck
        stuck_val = np.where(u_sa1 < p.f_sa1, G_MAX, 0.0)
        nu = p.nu_mean + p.nu_std * z_nu
        known = stuck.copy() if p.program_verify else np.zeros_like(stuck)
        self.programming_events_total += 1
        return _Array(key, (m, n), int(now_ns), index, w, An, Gq, G0, nu, stuck, stuck_val, known)

    def _array_for(self, key: str, A: np.ndarray, now_ns: int) -> tuple[_Array, str | None]:
        arr = self._arrays.get(key)
        reason = None
        if arr is not None and arr.shape != tuple(A.shape):
            # a key names the matrix's content (execute uses A's eca.xf
            # digest); a caller-supplied key reused for another shape is a
            # caller error, never silently served from the wrong devices
            raise ValueError(f"analog engine: key {key!r} names a {arr.shape} matrix, got {tuple(A.shape)}")
        if arr is None:
            reason = "new-matrix"
        elif now_ns < arr.t_prog_ns:
            reason = "clock-reset"
        elif (now_ns - arr.t_prog_ns) / 1e9 > self.p.max_age_s:
            reason = "age"
        if reason is not None:
            arr = self._program(key, A, now_ns)
            self._arrays[key] = arr
            self._arrays.move_to_end(key)
            while len(self._arrays) > self.p.arrays:
                self._arrays.popitem(last=False)
        else:
            self._arrays.move_to_end(key)
        return arr, reason

    def _read_state(self, arr: _Array, now_ns: int, conductances: bool = True):
        """Device conductances at read time (None if not asked for), drift
        and compensation."""
        p = self.p
        age_s = (now_ns - arr.t_prog_ns) / 1e9
        tau = max(age_s, T0_S) / T0_S
        L = math.log(tau)
        c = float(tau ** p.nu_mean) if p.drift_compensation else 1.0
        Geff = None
        if conductances:
            d = np.power(tau, -arr.nu)
            Geff = np.where(arr.stuck, arr.stuck_val, arr.G0 * d)
        return age_s, tau, L, c, Geff

    # --------------------------------------------------------------- converters --
    def _dac(self, v: np.ndarray) -> tuple[float, np.ndarray, np.ndarray]:
        vs = float(np.max(np.abs(v))) if v.size else 0.0
        vn = v / vs if vs > 0 else np.zeros_like(v)
        Ld = float(2 ** (self.p.dac_bits - 1) - 1)
        vq = np.rint(vn * Ld) / Ld
        return vs, vn, vq

    def _adc(self, I: np.ndarray, full: float) -> tuple[np.ndarray, np.ndarray, float]:
        """Signed uniform ADC over [-full, +full], codes -Q..Q, Q = 2^(b-1)-1.
        Returns (quantized currents, clipped mask, step)."""
        Q = float(2 ** (self.p.adc_bits - 1) - 1)
        step = full / Q
        with np.errstate(invalid="ignore", over="ignore"):
            code = np.rint(I / step)
        bad = ~np.isfinite(code)
        clipped = bad | (np.abs(np.where(bad, 0.0, code)) > Q)
        # a non-finite signal saturates at the rail of its sign (NaN: +rail)
        rail = np.where(np.nan_to_num(I, nan=1.0) < 0, -Q, Q)
        code = np.where(bad, rail, np.clip(code, -Q, Q))
        return code * step, clipped, step

    # ------------------------------------------------------------------ matvec --
    def simulate_matvec(self, A: np.ndarray, x: np.ndarray, now_ns: int = 0, key: str | None = None):
        """The physics of one matvec call, without Values (used by execute,
        and by tests that check the noise model; key defaults to a content
        hash). Returns (y, LocalError, detail)."""
        p = self.p
        A = np.ascontiguousarray(A, dtype=np.float64)
        x = np.ascontiguousarray(x, dtype=np.float64)
        m, n = A.shape
        self._check_finite(A, x)
        arr, reason = self._array_for(key or _content_key(A), A, int(now_ns))
        age_s, tau, L, c, Geff = self._read_state(arr, int(now_ns))
        Gd = Geff[0] - Geff[1]
        xs, xn, xq = self._dac(x)
        I = ba64.matvec_rn(Gd, xq)
        call_index = self._call_count
        self._call_count += 1
        r = self._rng(1, call_index).standard_normal(m) * (p.sigma_read * n * G_MAX)
        full = p.adc_range * n * G_MAX
        Iq, clipped, step = self._adc(I + r, full)
        # De-scaling y = c Iq w max|x| (review EMU-1): mantissas first, the
        # power of two last, so no intermediate underflows (which max|x| would
        # then amplify) or overflows (before the small factor). ldexp is exact
        # unless the result is subnormal (one rounding, <= eta) or overflows
        # (+inf, whose eps is +inf below).
        mw, ew = math.frexp(arr.w)
        mx, ex = math.frexp(xs)
        with np.errstate(over="ignore", under="ignore"):
            y = np.ldexp(((c * Iq) * mw) * mx, ew + ex)

        eps, delta, terms = self._matvec_bound(arr, c, L, xs, xn, xq, Geff, Iq, step, full, clipped)
        # an output that overflowed binary64 (or is otherwise not finite) is unbounded
        eps = np.where(np.isfinite(y), eps, np.inf)
        terms["eps"] = eps
        self.last_terms = terms
        detail = self._detail(arr, reason, age_s, int(np.count_nonzero(clipped)), m, n, "settle_mvm")
        detail["delta"] = delta
        return y, LocalError(eps, "modelled", delta), detail

    def _matvec_bound(self, arr, c, L, xs, xn, xq, Geff, Iq, step, full, clipped):
        """Per-call modelled local error, element-wise, BA64. See README
        'Per-call bound' for each term's derivation."""
        p = self.p
        m, n = arr.shape
        w = arr.w
        V = ba64.mul_up(w, xs)                    # output units per normalized unit
        K = ba64.mul_up(ba64.mul_up(c, w), xs)    # ... including compensation
        axq = np.abs(xq)
        # ADC (unclipped): |ADC(I) - I| <= step/2 in current units
        t_adc = np.full(m, ba64.mul_up(K, step / 2.0))
        # DAC: sum_j |An_ij| |xq_j - xn_j|
        t_dac = np.atleast_1d(ba64.mul_up(V, ba64.matvec_up(np.abs(arr.An), ba64.up(np.abs(xq - xn)))))
        # conductance quantization: sum_j |Gq+ - Gq- - An|_ij |xq_j|
        dG = ba64.up(np.abs((arr.Gq[0] - arr.Gq[1]) - arr.An))
        t_gq = np.atleast_1d(ba64.mul_up(V, ba64.matvec_up(dG, axq)))
        # devices modelled as noisy: all, or those not identified as stuck
        Gq_ns = np.where(arr.known_stuck, 0.0, arr.Gq)
        l1 = ba64.matvec_up(ba64.add_up(Gq_ns[0], Gq_ns[1]), axq)
        l2sq = ba64.matvec_up(ba64.add_up(ba64.mul_up(Gq_ns[0], Gq_ns[0]), ba64.mul_up(Gq_ns[1], Gq_ns[1])),
                              ba64.mul_up(axq, axq))
        mean_d, sd_d = device_moments(p.sigma_prog, p.nu_mean, p.nu_std, L, c)
        skew = skew_factor(p.sigma_prog, p.nu_std * L, p.k_sigma)
        sd_d = ba64.mul_up(sd_d, skew)
        t_mean = np.atleast_1d(ba64.mul_up(V, ba64.mul_up(mean_d, l1)))
        sd_dev = np.atleast_1d(ba64.mul_up(V, ba64.mul_up(sd_d, ba64.sqrt_up(l2sq))))
        sd_read = ba64.mul_up(K, ba64.mul_up(p.sigma_read, float(n) * G_MAX))
        sd_tot = ba64.sqrt_up(ba64.add_up(ba64.mul_up(sd_dev, sd_dev), ba64.mul_up(sd_read, sd_read)))
        t_rand = np.atleast_1d(ba64.mul_up(float(p.k_sigma), sd_tot))
        # stuck devices identified by program-and-verify: known deviation
        # c * stuck_value - target, per device, signed by the pair
        if np.any(arr.known_stuck):
            dev = np.where(arr.known_stuck, c * arr.stuck_val - arr.Gq, 0.0)
            t_stuck = np.atleast_1d(ba64.mul_up(V, ba64.matvec_up(ba64.up(np.abs(dev[0] - dev[1])), axq)))
        else:
            t_stuck = np.zeros(m)
        # stuck devices NOT identified (program_verify off, p_stuck > 0;
        # review EMU-2). Per row, the N = 2 nnz(x_q) devices with x_q,j != 0
        # can matter; at most t - 1 of them are stuck except with probability
        # tau (stuck_count_bound). A stuck device contributes c * stuck_value
        # instead of its modelled noisy conductance; its deviation from the
        # target is |c sv - Gq| <= max(c, 1) g_max (sv in {0, g_max},
        # Gq in [0, g_max]), so t - 1 of them move the row by at most
        # V max(c, 1) g_max times the sum of the t - 1 largest |x_q,j| (each
        # column counted twice: two devices). The other devices stay in the
        # Gaussian and mean terms, whose l1/l2 over all devices bound those
        # over the non-stuck subset [reasoned].
        unid = None
        t_unid = np.zeros(m)
        delta_unid = 0.0
        if not p.program_verify and p.p_stuck > 0.0:
            nzx = axq[axq > 0]
            N = 2 * int(nzx.size)
            t_cnt, tau = stuck_count_bound(N, p.p_stuck, p.k_sigma)
            s_cnt = min(t_cnt - 1, N)
            top = 0.0
            if s_cnt > 0:
                big = np.sort(np.repeat(nzx, 2))[::-1][:s_cnt]
                top = float(ba64.sum_up(big))
            dmax = max(c, 1.0) * G_MAX
            t_unid = np.full(m, ba64.mul_up(V, ba64.mul_up(dmax, top)) if s_cnt > 0 else 0.0)
            delta_unid = ba64.mul_up(float(m), tau) if tau > 0.0 else 0.0
            unid = {"N": N, "count_bound": s_cnt, "tail": tau, "term": t_unid}
        # host binary64 rounding of the emulator's own chain (prototype limit):
        # <= n + 12 roundings, each <= u times an intermediate bounded by the
        # envelope K (n M + |ADC(I)| + step + full) + V n; generous gamma_{2n+32}.
        # Underflow (absolute, eta = 2^-1074 each) [reasoned, review EMU-1]:
        # A/w and x/max|x| (n per row, in normalized units: n eta V); the two
        # device products per device and the product G x_q per column, and
        # code * step in the ADC ((5 n + 1) eta K); the de-scaling
        # ldexp(((c Iq) mw) mx, e): the three products' underflows enter
        # scaled by at most w max|x|, 2 w max|x| and 4 w max|x| (mw, mx in
        # [0.5, 1)), and ldexp's own rounding by 1 (7.01 eta V + eta). Sums
        # and differences never underflow inexactly. (6 n + 16) eta (K + V + 1)
        # covers (5 n + 1) K + (n + 8) V + 1.
        Mg = max(1.0, float(np.max(np.abs(Geff)))) if Geff.size else 1.0
        g = ba64.gamma_up(2 * n + 32)
        env_i = ba64.add_up(ba64.add_up(ba64.mul_up(float(n), Mg), np.abs(Iq)), ba64.add_up(step, full))
        env = ba64.add_up(ba64.mul_up(K, env_i), ba64.mul_up(V, float(n)))
        t_host = np.atleast_1d(ba64.add_up(ba64.mul_up(g, env), ba64.mul_up(float(6 * n + 16) * ETA,
                                                                            ba64.add_up(ba64.add_up(K, V), 1.0))))
        det = ba64.add_up(ba64.add_up(ba64.add_up(t_adc, t_dac), ba64.add_up(t_gq, t_stuck)), t_host)
        if unid is not None:
            det = ba64.add_up(det, t_unid)
        eps = ba64.add_up(ba64.add_up(det, t_mean), t_rand)
        # A clipped element is unbounded, unless a scale is zero (A = 0 or
        # x = 0): then y = 0 = A x exactly, whatever the ADC did.
        zero_scale = (w == 0.0) or (xs == 0.0)
        eps = np.atleast_1d(eps) if zero_scale else np.where(clipped, np.inf, np.atleast_1d(eps))
        delta = ba64.mul_up(float(m), self._ek[p.k_sigma])
        if delta_unid > 0.0:
            delta = ba64.add_up(delta, delta_unid)
        delta = min(1.0, delta)
        terms = {"adc": t_adc, "dac": t_dac, "gq": t_gq, "stuck": t_stuck, "host": t_host,
                 "stuck_unidentified": unid,
                 "deterministic": np.atleast_1d(det), "mean": t_mean, "sd_dev": sd_dev,
                 "sd_read": np.full(m, sd_read), "sd": np.atleast_1d(sd_tot), "random": t_rand,
                 "eps": eps, "delta": delta, "mean_d": mean_d, "sd_d": sd_d, "skew": skew, "c": c, "L": L}
        return eps, delta, terms

    # ------------------------------------------------------------------- solve --
    def simulate_solve(self, A: np.ndarray, b: np.ndarray, now_ns: int = 0, key: str | None = None,
                       out_range: float | None = None):
        """The physics of one closed-loop solve (Sun et al. style
        [unverified]): the circuit settles to G_eff^-1 b_dac, where G_eff is
        the programmed, noisy, drifted, stuck-cell conductance matrix;
        finite loop gain shortens it by a relative loop_gain_error; then read
        noise and the ADC over [-R, R], R = out_range (normalized units).
        Returns (x, detail). The settled state is computed in binary64
        (prototype limit). A singular G_eff saturates every output (+R).

        Prototype limits: the emulator settles for every nonsingular G_eff;
        whether a physical closed loop is stable for this matrix (it needs
        conditions on the eigenvalues of the conductance matrix [unverified:
        recalled, not re-read]) is not modelled, and finite loop gain is
        only the scalar shortening loop_gain_error (README).

        The factorization of the settled conductance matrix is cached per
        (programming, virtual time): repeated solves on the same programming
        at the same device time reuse it and give bit-identical outputs to a
        fresh factorization (emulator shortcut; each call is still charged
        a full settle in usage)."""
        p = self.p
        A = np.ascontiguousarray(A, dtype=np.float64)
        b = np.ascontiguousarray(b, dtype=np.float64)
        if A.ndim != 2 or A.shape[0] != A.shape[1] or b.shape != (A.shape[0],):
            raise ValueError("analog engine: solve needs a square A (n x n) and b of length n")
        n = A.shape[0]
        self._check_finite(A, b)
        R = float(p.solve_out_range if out_range is None else out_range)
        if not (math.isfinite(R) and R > 0):
            raise ValueError("analog engine: out_range must be a positive finite number")
        now_ns = int(now_ns)
        arr, reason = self._array_for(key or _content_key(A), A, now_ns)
        cache = arr.settle_cache
        hit = cache is not None and cache[0] == now_ns
        age_s, tau, L, c, Geff = self._read_state(arr, now_ns, conductances=not hit)
        if not hit:
            try:
                with np.errstate(all="ignore"):
                    factors = _lu_factor(Geff[0] - Geff[1])
            except SingularSettle:
                factors = None
            arr.settle_cache = cache = (now_ns, factors)
        factors = cache[1]
        bs, bn, bq = self._dac(b)
        singular = factors is None
        if singular:
            xn = np.full(n, np.inf)
        else:
            with np.errstate(all="ignore"):
                xn = _lu_apply(factors, bq)
        xs_ = xn * (1.0 - p.loop_gain_error)
        call_index = self._call_count
        self._call_count += 1
        r = self._rng(1, call_index).standard_normal(n) * (p.sigma_read * R)
        with np.errstate(all="ignore"):
            Xq, clipped, step = self._adc(xs_ + r, R)
        if arr.w > 0:
            x = (Xq * bs) / (arr.w * c)
        else:
            x = Xq * 0.0
        detail = self._detail(arr, reason, age_s, int(np.count_nonzero(clipped)), n, n, "settle_solve")
        detail["singular"] = singular
        detail["out_range"] = R
        detail["settle_cache_hit"] = hit
        self.last_terms = None
        return x, detail

    # ------------------------------------------------------------------ common --
    @staticmethod
    def _check_finite(*arrs):
        for a in arrs:
            if not np.all(np.isfinite(a)):
                raise ValueError("analog engine: inputs must be finite (a crossbar cannot be "
                                 "programmed or driven with NaN or infinity)")

    def _detail(self, arr: _Array, reason, age_s, clipped, m, n, settle) -> dict:
        p = self.p
        programmed = reason is not None
        verify_reads = 2 * m * n if (programmed and p.program_verify) else 0
        dev_ns = DEVICE_NS[settle] + n * DEVICE_NS["dac"] + m * DEVICE_NS["adc"]
        if programmed:
            dev_ns += m * n * DEVICE_NS["program_cell"]
        return {
            "programming_events": 1 if programmed else 0,
            "programming_events_total": self.programming_events_total,
            "reprogram_reason": reason,
            "programming_index": arr.index,
            "clipped": clipped,
            "age_s": age_s,
            "verify_reads": verify_reads,
            "stuck_identified": int(np.count_nonzero(arr.known_stuck)) if p.program_verify else None,
            "device_time_ns_proxy": dev_ns,
            "k_sigma": p.k_sigma,
        }

    def _usage(self, m: int, n: int, detail: dict, wall_ns: int, bytes_in: int, bytes_out: int) -> Usage:
        p = self.p
        e = energy.analog_mvm(m, n, p.dac_bits, p.adc_bits)
        conv = n + m
        if detail["programming_events"]:
            e += m * n * PROGRAM_CELL_J
            if detail["verify_reads"]:
                e += energy.adc(p.adc_bits, detail["verify_reads"])
                conv += detail["verify_reads"]
        return Usage(wall_ns=wall_ns, energy_proxy_j=e, conversions=conv, bytes_in=bytes_in,
                     bytes_out=bytes_out, detail=detail)

    @staticmethod
    def _f64_input(v: Value, rank: int, what: str) -> np.ndarray:
        if v.repr.etype != "f64" or v.repr.affine is not None:
            raise ValueError(f"analog engine: {what} must be f64")
        if len(v.repr.dims) != rank:
            raise ValueError(f"analog engine: {what} must have rank {rank}")
        return v.denote()

    @staticmethod
    def _out_bound(op: str, inputs: list[Value], y: np.ndarray, lam: LocalError | None) -> Bound:
        """End-to-end bound: eca.core.compose.propagate from the local error
        (R-MATVEC with R-PROB for non-exact inputs; `unknown` for the solve,
        whose local error is None)."""
        return propagate(op, inputs, y, lam, out_gran="element", norm="max")

    def execute(self, call: Call) -> Result:
        t_start = time.perf_counter_ns()
        p = self.p
        if call.op not in OPS:
            raise ValueError(f"analog engine does not implement {call.op!r}")
        if len(call.inputs) != 2:
            raise ValueError(f"{call.op} takes two inputs")
        Av, v2 = call.inputs
        A = self._f64_input(Av, 2, "A")
        vec = self._f64_input(v2, 1, "x" if call.op == "linalg.matvec" else "b")
        m, n = A.shape
        now = int(call.ctx.device_time_ns)
        if call.op == "linalg.matvec":
            if call.params:
                raise ValueError(f"linalg.matvec takes no parameters, got {sorted(call.params)}")
            if vec.shape[0] != n:
                raise ValueError("linalg.matvec: x length must equal A's column count")
            if m > p.rows or n > p.cols:
                raise ValueError(f"linalg.matvec: {m}x{n} exceeds the {p.rows}x{p.cols} array (max_dims)")
            y, lam, detail = self.simulate_matvec(A, vec, now, key=Av.digest())
            out_dims = (m,)
        else:
            unknown = set(call.params) - {"out_range"}
            if unknown:
                raise ValueError(f"linalg.solve: unknown parameters {sorted(unknown)}")
            r = call.params.get("out_range")
            if r is not None and (isinstance(r, bool) or not isinstance(r, (int, float))
                                  or not (math.isfinite(r) and r > 0)):
                raise ValueError(f"linalg.solve: out_range must be a positive finite number, got {r!r}")
            if m != n:
                raise ValueError("linalg.solve: A must be square (precondition)")
            if vec.shape[0] != n:
                raise ValueError("linalg.solve: b length must equal n")
            if n > min(p.rows, p.cols):
                raise ValueError("linalg.solve: n exceeds the array (max_dims)")
            y, detail = self.simulate_solve(A, vec, now, key=Av.digest(), out_range=call.params.get("out_range"))
            lam = None      # error model 'unknown': no local bound (F-A4)
            out_dims = (n,)
        y = np.ascontiguousarray(y, dtype=np.float64)
        bound = self._out_bound(call.op, list(call.inputs), y, lam)
        prov = Prov("engine-output", producer=self.id, op=call.op,
                    inputs=tuple(v.digest() for v in call.inputs))
        out = Value(Repr("f64", out_dims), y, bound, prov)
        wall = time.perf_counter_ns() - t_start
        usage = self._usage(m, n, detail, wall, int(A.nbytes + vec.nbytes), int(y.nbytes))
        return Result([out], usage)
