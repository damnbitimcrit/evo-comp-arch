"""The first hybrid as bare numerics: an emulated analog solver seeds (or
drives) a digital mixed-precision refinement of the same linear system, in
the style of HPL-MxP, checked by its residual.

"Bare" means: the same numerical kernels the engines use (the analog
engine's `simulate_solve`, the low-precision engines' `lu_factor` /
`lu_solve`), called directly on arrays, with no Values, bounds, boundaries or
coordinator. This is (a) the bare-function baseline against which the
contract layer's cost is measured, and (b) fast enough for the full sweep.
`experiments/hybrid/coordinated.py` runs the same algorithms through the
coordinator and checks that the iterates are bit-identical.

Variants (see README.md for why each exists):
  fp64          pure binary64 LU solve (baseline 2)
  ir            LU in format f, x0 from that LU, classical refinement (baseline 1: no seed)
  seed-ir       x0 from the analog solver, then the same refinement
  gmres-ir      LU_f-preconditioned GMRES corrections (HPL-MxP's route for large kappa), no seed
  seed-gmres-ir the same, seeded by the analog solver
  analog-ir     no digital factorization at all: every correction is an analog solve

Configuration every result depends on (recorded per run in `RunResult.config`
and in the sweep's meta; review H-F4, H-F5):
  - stopping: backward error <= 16 n 2^-53 (HPL-MxP), stagnation when eta is
    no better than 0.9 of its value three iterations earlier, divergence when
    eta is not finite (tested FIRST, so a run that reaches eta = inf is
    'diverged', never 'stagnated'; review H-F9), at most 50 iterations;
  - GMRES inner solver: at most `gmres_maxit` = 30 iterations per correction,
    relative tolerance `gmres_rtol` = 1e-6 (a cost choice of the sweep; the
    GMRES rows at large kappa are findings under that cap, not of
    Carson-Higham GMRES-IR in general);
  - analog output ADC range: starts at the engine's `solve_out_range`
    (datasheet, 16 in the sweep's configuration), WIDENED by 8x on clipping
    (at most 8 attempts), never narrowed. With `range_fit=True` (off by
    default, so the pre-registered sweep reproduces bit for bit; used only by
    the post-hoc follow-up) a solve whose output peak is below a quarter of
    its range is repeated once at the next power of two above 1.1 x the peak.
    Every attempt is a real solve: it is counted in analog_solves, DAC and ADC
    conversions and the energy proxy.

Prototype limits: Python and NumPy speed (times are vehicle times, not engine
times); low-precision arithmetic is emulated by rounding binary64 results;
the analog solver's settled state is computed in binary64 by the emulator.
The energy numbers are a PROXY (eca/energy.py, constants [unverified]).
"""
from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass, field

import numpy as np

from eca import energy, formats
from .bridge import analog_engine, lowfloat_kernels

U64 = 2.0 ** -53
VARIANTS = ("fp64", "ir", "seed-ir", "gmres-ir", "seed-gmres-ir", "analog-ir")

# The method configuration of `run` (its defaults are the pre-registered
# sweep's). Recorded with every result.
METHOD_DEFAULTS = {"tol": "16*n*2^-53", "maxit": 50, "stagnation": 0.9, "gmres_maxit": 30, "gmres_rtol": 1e-6,
                   "range_fit": False}
RANGING_RULE = ("output range starts at the engine's solve_out_range; on clipping the solve is repeated with an "
                "8x wider range, at most 8 attempts; never narrowed")
RANGE_FIT_RULE = ("after a solve that does not clip, if the output peak (normalized units of the settled state) "
                  "is below a quarter of the range, the solve is repeated once at the next power of two above "
                  "1.1 x the peak; every attempt is a real solve (counted in analog_solves, DAC/ADC "
                  "conversions and energy)")


def method_config(variant: str, *, tol: float | None, n: int, maxit: int, stagnation: float, gmres_rtol: float,
                  gmres_maxit: int, range_fit: bool) -> dict:
    """The configuration one run of `variant` depends on (keys that do not
    apply to the variant are omitted)."""
    cfg = {"tol": 16 * n * U64 if tol is None else tol}
    if variant != "fp64":
        cfg.update({"maxit": maxit, "stagnation": stagnation})
    if "gmres" in variant:
        cfg.update({"gmres_maxit": gmres_maxit, "gmres_rtol": gmres_rtol})
    if variant in ("seed-ir", "seed-gmres-ir", "analog-ir"):
        cfg.update({"analog_ranging": RANGING_RULE, "range_fit": bool(range_fit)})
        if range_fit:
            cfg["range_fit_rule"] = RANGE_FIT_RULE
    return cfg


def analog_solve_ranged(eng, A: np.ndarray, rhs: np.ndarray, key: str, c: "Counts", *,
                        range_fit: bool = False, attempts: int = 8):
    """One analog solve with the experiment's output-ranging rule (module
    docstring). Every attempt is counted in `c`. Returns (x, detail of the
    attempt returned, number of attempts)."""
    n = A.shape[0]
    R, fitted, tries = None, False, 0
    g_max = float(eng.handle.descriptor["advisory"]["datasheet"]["g_max"])
    for _attempt in range(attempts):
        x, detail = eng.simulate_solve(A, rhs, now_ns=0, key=key, out_range=R)
        tries += 1
        c.analog_solves += 1
        c.dac += n
        c.adc += n
        c.analog_programs += int(detail.get("programming_events", 0))
        c.analog_energy_j += eng.energy_proxy(n, detail)
        if detail.get("singular"):
            break
        if detail.get("clipped"):
            R = detail["out_range"] * 8.0
            continue
        if range_fit and not fitted:
            # The settled state in the ADC's normalized units is
            # x * (max|A| / g_max) * c_drift / max|rhs| (engine.py: x =
            # ADC(xn) * max|b| / (w c), w = max|A| / g_max). The bare kernel
            # solves at device time 0, where the drift compensation factor
            # c is exactly 1 [reasoned: engine.py _read_state, tau = 1].
            bs = float(np.max(np.abs(rhs))) if rhs.size else 0.0
            peak = float(np.max(np.abs(x))) * float(np.max(np.abs(A))) / g_max / bs if bs > 0 else 0.0
            if math.isfinite(peak) and 0.0 < peak < detail["out_range"] / 4.0:
                R = math.ldexp(1.0, math.ceil(math.log2(1.1 * peak)))
                fitted = True
                continue
        break
    return x, detail, tries


@dataclass
class Counts:
    """Events for the energy proxy and the conversion cost."""
    flops: dict = field(default_factory=dict)          # fmt -> [mults, adds]
    conversions_fmt: int = 0                            # f64 <-> low-precision element conversions
    dac: int = 0                                        # analog input conversions
    adc: int = 0                                        # analog output conversions
    analog_solves: int = 0
    analog_programs: int = 0
    analog_energy_j: float = 0.0                        # from the engine's own usage proxy

    def add(self, fmt: str, mults: int, adds: int) -> None:
        m, a = self.flops.get(fmt, [0, 0])
        self.flops[fmt] = [m + int(mults), a + int(adds)]

    def energy_proxy(self) -> dict:
        digital = sum(energy.digital(_efmt(f), m, a) for f, (m, a) in self.flops.items())
        conv = energy.digital("f16", 0, self.conversions_fmt)      # one add-equivalent per conversion [unverified]
        return {"digital_j": digital, "conversion_j": conv, "analog_j": self.analog_energy_j,
                "total_j": digital + conv + self.analog_energy_j}


def _efmt(f: str) -> str:
    return {"e4m3": "f8", "e5m2": "f8", "f16": "f16", "bf16": "bf16", "f32": "f32", "f64": "f64"}[f]


@dataclass
class RunResult:
    variant: str
    fmt: str
    n: int
    kappa_target: float
    kappa2: float
    kappa_inf: float
    seed: int
    noise: dict
    converged: bool
    stop_reason: str
    iterations: int
    inner_iterations: int
    eta_history: list
    final_eta: float
    forward_error: float
    seed_forward_error: float | None
    kappa1_estimate: float | None
    kappa1: float
    times_s: dict
    counts: dict
    energy: dict
    config: dict = field(default_factory=dict)      # method configuration (method_config)

    def as_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------- pieces --
def pow2_scale(v: np.ndarray) -> float:
    """A power of two near max|v|, so that v / scale lies in [0.5, 1] in
    magnitude and the division is exact (no rounding is added by scaling)."""
    m = float(np.max(np.abs(v))) if v.size else 0.0
    if m == 0.0 or not math.isfinite(m):
        return 1.0
    return math.ldexp(1.0, math.frexp(m)[1])


def to_fmt(v: np.ndarray, fmt: str) -> np.ndarray:
    if fmt == "f32":
        return np.asarray(v, dtype=np.float32).astype(np.float64)
    return formats.decode(formats.encode(v, fmt), fmt)


def residual(A: np.ndarray, b: np.ndarray, x: np.ndarray) -> np.ndarray:
    """r = b - A x in binary64 (BLAS order; the certified bound is the verifier's job)."""
    return b - A @ x


def backward_error(A, b, x, r=None) -> float:
    """Normwise backward error eta = ||r||_inf / (||A||_inf ||x||_inf + ||b||_inf) (Rigal-Gaches)."""
    r = residual(A, b, x) if r is None else r
    den = np.max(np.sum(np.abs(A), axis=1)) * np.max(np.abs(x)) + np.max(np.abs(b))
    return float(np.max(np.abs(r)) / den) if den > 0 else math.inf


def hager_higham_inv_norm1(apply_inv, apply_inv_t, n: int, itmax: int = 5) -> float:
    """Hager-Higham 1-norm estimate of ||A^-1||_1 (a lower bound in exact
    arithmetic; Higham & Tisseur 2000) [source: uncertainty spec 6.3 cites it]."""
    x = np.full(n, 1.0 / n)
    est = 0.0
    for _ in range(itmax):
        y = apply_inv(x)
        new = float(np.sum(np.abs(y)))
        if new <= est:
            break
        est = new
        xi = np.where(y >= 0, 1.0, -1.0)
        z = apply_inv_t(xi)
        j = int(np.argmax(np.abs(z)))
        if np.abs(z[j]) <= z @ x:
            break
        x = np.zeros(n)
        x[j] = 1.0
    return est


def _lu_apply_f64(LU, perm):
    """Apply (P^T L U)^-1 and its transpose in binary64 using low-precision factors."""
    import scipy.linalg as sl
    L = np.tril(LU, -1) + np.eye(LU.shape[0])
    U = np.triu(LU)
    inv_perm = np.argsort(perm)

    def inv(v):
        return sl.solve_triangular(U, sl.solve_triangular(L, v[perm], lower=True, unit_diagonal=True))

    def inv_t(v):
        w = sl.solve_triangular(L.T, sl.solve_triangular(U.T, v, lower=True), lower=False, unit_diagonal=True)
        return w[inv_perm]

    return inv, inv_t


def gmres(matvec, precond, r: np.ndarray, rtol: float, maxit: int) -> tuple[np.ndarray, int]:
    """Left-preconditioned GMRES in binary64 for A d = r, x0 = 0, Householder-free
    (modified Gram-Schmidt). Returns (d, inner iterations)."""
    z = precond(r)
    beta = float(np.linalg.norm(z))
    n = r.size
    if beta == 0:
        return np.zeros(n), 0
    V = np.zeros((n, maxit + 1))
    H = np.zeros((maxit + 1, maxit))
    V[:, 0] = z / beta
    g = np.zeros(maxit + 1)
    g[0] = beta
    cs, sn = np.zeros(maxit), np.zeros(maxit)
    k = 0
    for k in range(maxit):
        w = precond(matvec(V[:, k]))
        for i in range(k + 1):
            H[i, k] = w @ V[:, i]
            w = w - H[i, k] * V[:, i]
        H[k + 1, k] = np.linalg.norm(w)
        if H[k + 1, k] > 0:
            V[:, k + 1] = w / H[k + 1, k]
        for i in range(k):
            t = cs[i] * H[i, k] + sn[i] * H[i + 1, k]
            H[i + 1, k] = -sn[i] * H[i, k] + cs[i] * H[i + 1, k]
            H[i, k] = t
        den = math.hypot(H[k, k], H[k + 1, k])
        cs[k], sn[k] = (1.0, 0.0) if den == 0 else (H[k, k] / den, H[k + 1, k] / den)
        H[k, k] = cs[k] * H[k, k] + sn[k] * H[k + 1, k]
        H[k + 1, k] = 0.0
        g[k + 1] = -sn[k] * g[k]
        g[k] = cs[k] * g[k]
        if abs(g[k + 1]) <= rtol * beta:
            k += 1
            break
    else:
        k = maxit
    y = np.linalg.solve(np.triu(H[:k, :k]), g[:k]) if k else np.zeros(0)
    return V[:, :k] @ y, k


# ------------------------------------------------------------------ run --
def run(problem, variant: str, *, fmt: str = "f16", analog_config: dict | None = None,
        analog_seed: int = 0, tol: float | None = None, maxit: int = 50, gmres_rtol: float = 1e-6,
        gmres_maxit: int = 30, stagnation: float = 0.9, want_x: bool = False, range_fit: bool = False):
    """One run of one variant on one problem. `range_fit` (off by default):
    the analog solves fit their output range (module docstring)."""
    A, b, n = problem.A, problem.b, problem.n
    config = method_config(variant, tol=tol, n=n, maxit=maxit, stagnation=stagnation, gmres_rtol=gmres_rtol,
                           gmres_maxit=gmres_maxit, range_fit=range_fit)
    tol = 16 * n * U64 if tol is None else tol          # HPL-MxP's acceptance threshold, in binary64 units
    times, c = {}, Counts()
    t_all = time.perf_counter_ns()
    eta_hist, inner_total, kappa_est, seed_fe = [], 0, None, None
    LU = perm = None
    eng = None

    def analog_solve(rhs):
        """One analog solve with the experiment's ranging rule
        (`analog_solve_ranged`; each attempt is a real solve: it costs DAC
        and ADC conversions and energy)."""
        nonlocal eng
        t = time.perf_counter_ns()
        if eng is None:
            eng = analog_engine(dict(analog_config or {}), analog_seed)
        x, _detail, _tries = analog_solve_ranged(eng, A, rhs, f"problem-{problem.seed}-{problem.n}", c,
                                                 range_fit=range_fit)
        times["analog"] = times.get("analog", 0) + time.perf_counter_ns() - t
        return x

    sA = pow2_scale(A)

    def factor():
        """LU of the scaled matrix A / sA in the format (HPL-MxP scales before
        demoting, so that small entries do not underflow)."""
        nonlocal LU, perm
        t = time.perf_counter_ns()
        K = lowfloat_kernels()
        Af = to_fmt(A / sA, fmt)
        c.conversions_fmt += n * n
        LU, perm, info = K.lu_factor(Af, fmt)
        m, a, _ = K.solve_counts(n, cached=False)
        tm, ta, _ = K.solve_counts(n, cached=True)
        c.add(fmt, m - tm, a - ta)
        times["factor"] = time.perf_counter_ns() - t
        return info

    def lu_correction(rhs):
        """d with (A/sA) d' = rhs/sr in the format, d = d' sr / sA: both scales
        are powers of two, so scaling adds no rounding."""
        t = time.perf_counter_ns()
        K = lowfloat_kernels()
        sr = pow2_scale(rhs)
        rf = to_fmt(rhs / sr, fmt)
        c.conversions_fmt += 2 * n
        d = K.lu_solve(LU, perm, rf, fmt) * (sr / sA)
        tm, ta, _ = K.solve_counts(n, cached=True)
        c.add(fmt, tm, ta)
        times["correction"] = times.get("correction", 0) + time.perf_counter_ns() - t
        return d

    if variant == "fp64":
        t = time.perf_counter_ns()
        x = np.linalg.solve(A, b)
        c.add("f64", n ** 3 // 3 + n * n, n ** 3 // 3 + n * n)
        times["solve"] = time.perf_counter_ns() - t
        eta_hist.append(backward_error(A, b, x))
        converged, reason, its = eta_hist[-1] <= tol, "direct", 0
    else:
        if variant in ("ir", "seed-ir", "gmres-ir", "seed-gmres-ir"):
            factor()
            inv, inv_t = _lu_apply_f64(LU, perm)            # inverse of A / sA
            kappa_est = float(np.max(np.sum(np.abs(A / sA), axis=0))) * hager_higham_inv_norm1(inv, inv_t, n)
        if variant in ("seed-ir", "seed-gmres-ir", "analog-ir"):
            x = analog_solve(b)
            seed_fe = problem.forward_error(x) if np.all(np.isfinite(x)) else math.inf
        else:
            x = lu_correction(b)
        if not np.all(np.isfinite(x)):
            x = np.zeros(n)
        converged, reason, its = False, "maxit", 0
        precond = None
        if "gmres" in variant:
            # GMRES-IR applies the low-precision factors in working precision
            # (binary64), as in Carson & Higham's GMRES-IR [source: uncertainty
            # spec 6.4 summarizes it]: (A/sA)^-1 v / sA approximates A^-1 v.
            def precond(v):
                c.add("f64", 2 * n * n, 2 * n * n)
                return inv(v) / sA
        for its in range(1, maxit + 1):
            t = time.perf_counter_ns()
            r = residual(A, b, x)
            c.add("f64", n * n, n * n)
            eta = backward_error(A, b, x, r)
            times["residual"] = times.get("residual", 0) + time.perf_counter_ns() - t
            eta_hist.append(eta)
            if eta <= tol:
                converged, reason, its = True, "tolerance", its - 1
                break
            # Finiteness before stagnation: inf > 0.9 * anything, so testing
            # stagnation first labelled a divergence 'stagnated' (review H-F9).
            if not math.isfinite(eta):
                reason, its = "diverged", its - 1
                break
            if len(eta_hist) >= 4 and eta_hist[-1] > stagnation * eta_hist[-4]:
                reason, its = "stagnated", its - 1
                break
            if variant == "analog-ir":
                d = analog_solve(r)
            elif precond is not None:
                def mv(v):
                    c.add("f64", n * n, n * n)
                    return A @ v
                d, k = gmres(mv, precond, r, gmres_rtol, gmres_maxit)
                inner_total += k
            else:
                d = lu_correction(r)
            x = x + d
            c.add("f64", 0, n)
        else:
            r = residual(A, b, x)
            eta_hist.append(backward_error(A, b, x, r))
            converged = eta_hist[-1] <= tol
            reason = "tolerance" if converged else "maxit"
    times["total"] = time.perf_counter_ns() - t_all
    analog_cfg = dict(analog_config or {})
    kappa1 = float(np.max(np.sum(np.abs(A), axis=0)) * np.max(np.sum(np.abs(np.linalg.inv(A)), axis=0)))
    res = RunResult(variant, fmt if variant != "fp64" else "f64", n, problem.kappa_target, problem.kappa2,
                    problem.kappa_inf, problem.seed, analog_cfg, bool(converged), reason, int(its), int(inner_total),
                    [float(e) for e in eta_hist], float(eta_hist[-1]), problem.forward_error(x), seed_fe, kappa_est,
                    kappa1, {k: v / 1e9 for k, v in times.items()},
                    {"flops": c.flops, "conversions_fmt": c.conversions_fmt, "dac": c.dac, "adc": c.adc,
                     "analog_solves": c.analog_solves, "analog_programs": c.analog_programs},
                    c.energy_proxy(), config)
    return (res, x) if want_x else res


# ------------------------------------------------------------- adaptive --
# The first hybrid's configuration: a ladder of mixes ending in this experiment's
# fallback. Not an architectural default (D-ref-impl-02 amendment 1).
DEFAULT_LADDER = ("analog-ir", "gmres-ir/f16", "ir/f32")


@dataclass
class AdaptiveResult:
    stages: list               # [{mix, iterations, entered_eta, left_eta, reason}]
    converged: bool
    final_eta: float
    forward_error: float
    iterations: int
    energy: dict
    counts: dict
    times_s: dict
    ladder: list
    ladder_source: str

    def as_dict(self) -> dict:
        return asdict(self)


def run_adaptive(problem, *, ladder=None, ladder_source: str = "default order", fallback: str = "fp64",
                 analog_config: dict | None = None,
                 analog_seed: int = 0, tol: float | None = None, switch_rho: float = 0.5, patience: int = 2,
                 max_stage_iters: int = 50, gmres_rtol: float = 1e-6, gmres_maxit: int = 30) -> AdaptiveResult:
    """Discovery inside one request (D-ref-impl-02): try the mixes of the
    ladder in order, keep the best iterate (smallest backward error), and move
    to the next mix when the in-flight check shows the current one is not
    paying off: the backward error grows, or the contraction ratio
    eta_k / eta_{k-1} exceeds `switch_rho` for `patience` consecutive
    iterations. The next mix starts from the best iterate (intermediate
    results are kept). `fallback` ends the ladder: "fp64" in THIS
    experiment's configuration only (owner decision D-ref-impl-02 amendment
    1: the fallback is chosen from descriptors and evidence, never fixed in
    the architecture; future engines may give better guarantees at lower cost).

    `switch_rho` = 0.5 and `patience` = 2 are fixed before any adaptive run:
    at a contraction of 0.5, refinement needs about 40 iterations per 1e-12
    of backward-error reduction, past which a factorization is the cheaper
    route for n = 128 (stated policy, not a tuned value)."""
    A, b, n = problem.A, problem.b, problem.n
    tol = 16 * n * U64 if tol is None else tol
    ladder = list(ladder or DEFAULT_LADDER)
    if fallback not in ("fp64",):
        raise ValueError(f"this experiment implements only the fp64 fallback, not {fallback!r}")
    if ladder[-1] != fallback:
        ladder.append(fallback)
    c, times = Counts(), {}
    t_all = time.perf_counter_ns()
    sA = pow2_scale(A)
    eng = None
    best_x, best_eta = None, math.inf
    stages, total_its = [], 0
    factors = {}

    def note(x):
        nonlocal best_x, best_eta
        r = residual(A, b, x)
        c.add("f64", n * n, n * n)
        eta = backward_error(A, b, x, r) if np.all(np.isfinite(x)) else math.inf
        if eta < best_eta:
            best_x, best_eta = x, eta
        return r, eta

    def analog_solve(rhs):
        nonlocal eng
        if eng is None:
            eng = analog_engine(dict(analog_config or {}), analog_seed)
        x, _detail, _tries = analog_solve_ranged(eng, A, rhs, f"problem-{problem.seed}-{problem.n}", c)
        return x

    def factor(fmt):
        if fmt in factors:
            return factors[fmt]
        K = lowfloat_kernels()
        LU, perm, _ = K.lu_factor(to_fmt(A / sA, fmt), fmt)
        c.conversions_fmt += n * n
        m, a, _ = K.solve_counts(n, cached=False)
        tm, ta, _ = K.solve_counts(n, cached=True)
        c.add(fmt, m - tm, a - ta)
        factors[fmt] = (LU, perm, _lu_apply_f64(LU, perm)[0])
        return factors[fmt]

    def lu_solve_f(fmt, rhs):
        K = lowfloat_kernels()
        LU, perm, _ = factor(fmt)
        sr = pow2_scale(rhs)
        c.conversions_fmt += 2 * n
        tm, ta, _ = K.solve_counts(n, cached=True)
        c.add(fmt, tm, ta)
        return K.lu_solve(LU, perm, to_fmt(rhs / sr, fmt), fmt) * (sr / sA)

    converged = False
    for mix in ladder:
        t0 = time.perf_counter_ns()
        if mix == fallback:
            x = np.linalg.solve(A, b)
            c.add("f64", n ** 3 // 3 + n * n, n ** 3 // 3 + n * n)
            _, eta = note(x)
            stages.append({"mix": mix, "iterations": 0, "entered_eta": best_eta, "left_eta": eta, "reason": "fallback"})
            converged = eta <= tol
            times[mix] = time.perf_counter_ns() - t0
            break
        kind, _, fmt = mix.partition("/")
        if best_x is None:
            x = analog_solve(b) if kind == "analog-ir" else lu_solve_f(fmt, b)
            if not np.all(np.isfinite(x)):
                x = np.zeros(n)
        else:
            x = best_x.copy()
        r, eta = note(x)
        entered, its, slow, reason, prev = best_eta, 0, 0, "max iterations", eta
        while its < max_stage_iters:
            if best_eta <= tol:
                converged, reason = True, "tolerance"
                break
            if kind == "analog-ir":
                d = analog_solve(r)
            elif kind == "gmres-ir":
                _, _, inv = factor(fmt)

                def precond(v):
                    c.add("f64", 2 * n * n, 2 * n * n)
                    return inv(v) / sA

                def mv(v):
                    c.add("f64", n * n, n * n)
                    return A @ v
                d, _k = gmres(mv, precond, r, gmres_rtol, gmres_maxit)
            else:
                d = lu_solve_f(fmt, r)
            x = x + d
            c.add("f64", 0, n)
            its += 1
            r, eta = note(x)
            if not math.isfinite(eta) or eta > prev:
                reason = "backward error grew"
                break
            slow = slow + 1 if eta > switch_rho * prev else 0
            if slow >= patience:
                reason = f"contraction above {switch_rho} for {patience} iterations"
                break
            prev = eta
            x = x if eta <= best_eta else best_x.copy()
        total_its += its
        stages.append({"mix": mix, "iterations": its, "entered_eta": entered, "left_eta": best_eta, "reason": reason})
        times[mix] = time.perf_counter_ns() - t0
        if converged:
            break
    times["total"] = time.perf_counter_ns() - t_all
    return AdaptiveResult(stages, bool(converged), float(best_eta), problem.forward_error(best_x), total_its,
                          c.energy_proxy(), {"flops": c.flops, "conversions_fmt": c.conversions_fmt, "dac": c.dac,
                                             "adc": c.adc, "analog_solves": c.analog_solves,
                                             "analog_programs": c.analog_programs},
                          {k: v / 1e9 for k, v in times.items()}, ladder, ladder_source)
