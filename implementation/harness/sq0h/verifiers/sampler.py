"""Sampler-output verifier: goodness-of-fit tests fixed in advance, with stated power.

Requirement: sampler output is judged by statistical tests fixed in advance, with
stated power.

What a sampler's output is. A sampler draws from a target distribution P*;
its reference is that distribution, not a value, and the bound v1 names for it
is `dist.tv`, TV(Q, P*) <= eps, where Q is the law the sampler induces
[source: ws/formal @ 09f4922, architecture/spec/uncertainty.md section 1
"Values that are samples", Definition 1.8, section 3]. How to *establish* a
`dist.tv` bound by testing, with a stated sample size, is still open (O1,
narrowed), and the requirement contract leaves distributional requirements
open too (eca.req Q-O3) [source: same file section 6.8 and section 9 row O1;
architecture/contracts/requirement/SPEC.md Q-O3]. So this verifier
establishes no bound: the bound it returns is kind `unknown`. What it returns
is the verdict of a test fixed in advance (the acceptance test a requirement
would state), with that test's level, its power against named alternatives,
n, the seeds, and the status of the samples' randomness.

Why a passing test is not a `dist.tv` bound [reasoned]:
- the tests below have H0: Q = P*. A `dist.tv(eps)` claim is H0: TV <= eps.
  A pass says nothing about eps. A rejection does say something: by
  R-SAMPLE-POST any acceptance test accepts with a probability within eps of
  what the ideal sampler gives [source: uncertainty.md section 6.8], so under
  a claim TV(Q_n, P*_n) <= eps on the joint law of the n draws checked, the
  test rejects with probability <= size + eps. A rejection therefore refutes
  such a claim at level size + eps (`claim_test` in the result); for a
  per-draw eps_1 on i.i.d. draws the joint eps is at most n eps_1 [reasoned:
  coupling];
- for a continuous target no finite-sample test has power against every TV
  alternative: a Q that puts all its mass on a fine grid of points has
  TV(Q, P*) = 1 and is indistinguishable from P* by KS or AD at any fixed n
  once the grid is fine enough. Every binary64 sampler is such a Q: its
  output lies in the countable set of binary64 numbers, which has probability
  0 under a continuous P*, so TV(Q, P*) = 1 for every digital sampler of a
  continuous target, however good. Definition 1.8 therefore needs P* read as
  P* rounded to the output representation; H0 is read that way here;
- for a categorical target a level-alpha test of TV <= eps does exist (a
  deviation bound on the empirical distribution), which is a route for O1
  that this module does not build.

| op (eca.engine section 4 has no sampler op) | method                         | test                          | level                               |
|---------------------------------------------|--------------------------------|-------------------------------|-------------------------------------|
| `x-sq0h.sample.categorical`, `.ternary`     | `x-sq0h.gof-chi-square`        | Pearson chi-square, df = k'-1 | asymptotic; finite-n size stated    |
| `x-sq0h.sample.categorical`, `.ternary`     | `x-sq0h.gof-multinomial-exact` | exact multinomial (probability ordering) | exact, conservative (size <= alpha, stated) |
| `x-sq0h.sample.continuous`                  | `x-sq0h.gof-ks`                | Kolmogorov-Smirnov, F fully specified | exact (distribution-free), scipy `kstwo` |
| `x-sq0h.sample.continuous`                  | `x-sq0h.gof-anderson-darling`  | Anderson-Darling A^2, F fully specified | Monte Carlo calibrated, size interval stated |

Op names. The v1 operation registry lists arith.add, arith.mul,
linalg.matvec, linalg.matmul, linalg.solve and convert, and says an operation
not in it is named with an `x-<vendor>.` prefix [source: ws/formal @ 09f4922,
architecture/contracts/engine-descriptor/SPEC.md section 4]. It has no
sampler op, so the ops here are `x-sq0h.sample.*`. (`sample.mean` appears
once, as a PROV op string in an eca.xf conformance vector, not in the
registry, and it names an estimator, not a sampler [source:
architecture/contracts/exchange-format/vectors/vectors.json].) Method names
follow eca.verifier's `x-<vendor>.<name>` pattern [source:
architecture/contracts/verifier-interface/schema.json, `method`].

What is fixed:
- Statistics. With k' the categories of positive target probability, counts
  O_i and E_i = n p_i: X^2 = sum (O_i - E_i)^2 / E_i, rejected iff
  X^2 >= chi2.isf(alpha, k'-1). Exact multinomial: p(x) = P*[P*(Y) <= P*(x)]
  over all count vectors Y with sum n, with near-ties merged (below); rejected
  iff p(x) (1 + 2 M u) <= alpha, M = C(n+k'-1, k'-1) outcomes, u = 2^-53. KS:
  D = max_i max(i/n - F(x_(i)), F(x_(i)) - (i-1)/n), rejected iff
  D >= kstwo.isf(alpha, n). AD: A^2 = -n - (1/n) sum_i (2i-1)
  [log F(x_(i)) + log(1 - F(x_(n+1-i)))], computed with the target's
  logcdf/logsf; rejected iff #{null replicates >= A^2} <= m with
  m = floor(alpha (B+1)) - 1, i.e. the Monte Carlo p-value
  (1 + #{T_b >= A^2}) / (B+1) is <= alpha.
- Support and validity. A sample that is non-finite, outside the target's
  closed support, an unknown label, or in a category of probability 0 has
  probability 0 under H0 and is rejected outright, by every method. This adds
  power and no type-I error [reasoned].
- Level semantics. KS: P(reject | H0) = alpha for a continuous F (the
  statistic is distribution-free), up to the accuracy of scipy's `kstwo`.
  By Simard and L'Ecuyer's rules it uses exact algorithms (Durbin's matrix as
  Marsaglia-Tsang-Wang, Pomeranz) or approximations (the Pelz-Good series;
  twice the one-sided Smirnov tail, which drops the probability that both
  one-sided statistics exceed d and so over-states the tail: conservative)
  depending on n and n d^2 [source: scipy 1.16.3 scipy/stats/_ksstats.py,
  header and `_kolmogn`]; the plan records which (`null_algorithm`). At
  alpha = 0.05 the critical value is computed exactly for n <= 140 (Pomeranz,
  or twice Smirnov when d >= 1/2, where it is exact) and by Pelz-Good for
  larger n; at alpha = 0.01 by the conservative approximation for n > 140
  [computed: `kstwo_algorithm`]. The size at n = 1000 (Pelz-Good) is checked
  by simulation [computed: test_type_one_error_within_clopper_pearson].
  Exact multinomial: the size is computed by enumeration and stated; it is
  <= alpha [computed: test_exact_multinomial_pvalues_match_rational_enumeration
  checks p-values and the region against exact rationals]. Chi-square:
  asymptotic; the finite-n size is computed exactly by enumeration when
  M <= MAX_OUTCOMES, else estimated by simulation with a Clopper-Pearson
  interval, and the plan refuses n with min E_i < 5 (Cochran's convention,
  [unverified]: not checked in a primary source here; the stated size is what
  carries the guarantee). AD: the null distribution of A^2 is the same for
  every continuous F (probability integral transform), so B = 19999 null
  replicates of uniform samples, drawn from a public recorded seed, calibrate
  it; over the table's draw the size has expectation (m+1)/(B+1) <= alpha and
  lies in a stated Beta(m+1, B-m) interval [reasoned: order statistics].
- Power. Named alternatives (`alt`): location-shift(delta): X + delta s;
  scale-change(delta): c + (1+delta)(X - c), c the centre (normal: loc;
  uniform: midpoint; exponential: loc); contamination(eps, component): with
  probability eps a draw from the component (shift-3: loc + 3 s; scale-3:
  scale 3 s; first-quarter: uniform on [loc, loc + s/4]); category-bias(j,
  delta): q_j = p_j + delta, the others scaled by (1 - q_j)/(1 - p_j);
  uniform-contamination(eps): q = (1-eps) p + eps/k. Here s is the target's
  scale (normal: sigma; uniform: width; exponential: mean). Power is computed
  by simulation with a recorded seed (Clopper-Pearson interval), or exactly by
  enumeration for the exact multinomial test; chi-square rows also carry the
  noncentral-chi-square approximation (lambda = n w^2, Cohen's
  w^2 = sum (q-p)^2/p) [unverified: standard result, not checked in a primary
  source here; the simulated power is the stated one].
- Sample-size planning (`required_n`): the smallest n with power >= 1 - beta
  at a stated alternative. Criterion `lower` (default) requires the one-sided
  95% Clopper-Pearson lower bound of the simulated power to reach 1 - beta;
  chi-square also reports the noncentral-chi-square n; the exact test scans
  n upward, because its power is not monotone in n.
- Seeds. Power and size simulations use seeds derived by SHA-256 from the
  plan's content (public, replayable) or from a caller seed (for example a
  coordinator nonce); the AD null table uses a public seed per (n, B). All are
  recorded in the plan.
- Fixed n, one attempt per subject (eca.spec.adaptive). `plan` fixes n,
  alpha, the method and the alternatives before any data; `check` refuses a
  sample of another size (a fixed-n test reported at a data-dependent n is
  invalid; Rule A-4) and refuses a second check of the same subject under the
  same plan (`RetryNotAllowed`). Re-running a test until it passes is
  invalid: a defective sampler with power p per attempt passes one of K
  attempts with probability 1 - p^K (0.67 for p = 0.8, K = 5) [reasoned;
  computed: test_retry_until_pass_collapses_detection]. Sequential use
  (sampling until the evidence suffices) needs eca.spec.adaptive's
  anytime-valid methods (section 2.5, Theorems 2.10-2.12; Rule A-4), which
  are not built here.
- Randomness (`needs: seed`). The level and power statements assume the n
  samples are a fresh draw. `check` reads a seed record (seed, commitment,
  who drew it, whether committed before the run) and reports one status:
  committed, producer-drawn, uncommitted, commitment-mismatch, replay or
  unrecorded [source: uncertainty.md Rule 3.1; adaptive-validity.md
  Definitions 1.4, 1.5, Rule A-5]. A mismatch or a replay makes the verdict
  `fail` (inadmissible evidence). The commitment check is an unkeyed SHA-256
  consistency check: it detects an accidentally corrupted record, not
  tampering, and the before-run timing is the record's statement, not
  verified here. Under seed grinding neither statement holds: power can be
  driven to 0 and the rejection rate of a correct sampler to 1 [reasoned].

What is free: alpha, n, the alternatives and their effect sizes, the number
of power replicates, the caller seed, the AD null replicates B.

Fault model and independence (D-ref-impl-01, derived, not declared). The
tests detect defects that change the marginal law of one draw (wrong
parameters, wrong transform, biased category, contamination). They are blind
to dependence that leaves the marginal and its sampling variance alone, and
to samples that fit "too well" (a stratified or quasi-random sample passes
more often than an i.i.d. one) [computed: test_blind_spot_stratified].
Repeating half the draws (a seed collision) keeps the marginal but halves
the information, and is detected only weakly [computed:
test_duplicated_stream_detected_weakly]. Shared dependencies with a producer: numpy (the AD null table uses numpy's
PCG64; a numpy sampler shares that generator family) and scipy's special
functions (ndtr, log-cdf). A sampler built by inverse transform with scipy's
`ppf` shares the CDF code path with these statistics, so a defect in scipy's
CDF can be common-cause; the CDFs used are cross-checked against mpmath
[computed: test_cdfs_match_mpmath]. Checking the producer's own sample costs
no extra draws, but its validity then rests on the producer's seed record (an
assurance trade-off, D-exp-framework-04 amendment 1); a coordinator-drawn
seed with a fresh draw (eca.spec.adaptive Rule A-3) removes the grinding
mode at the cost of n more draws.

Prototype limits:
- binary64 samples are discrete, so H0 "Q = P*" is read as "Q is P* rounded
  to binary64"; the atoms (about 2^-53 relative) are far below any power or
  level stated here [reasoned]. An AD statistic is +inf when a sample sits
  exactly where F = 0 or 1 (for example a uniform draw equal to its lower
  end), probability about n 2^-53 per test under a binary64 sampler.
- enumeration is capped at MAX_OUTCOMES outcomes; beyond it the exact test is
  inapplicable and chi-square's size is simulated.
- the retry ledger is per process: it guards against misuse, it is not the
  accounting. The accounting is the coordinator's attempt record
  (eca.spec.adaptive Rule A-1 `examined`).
- costs are Python-vehicle costs: per check O(n log n) for KS/AD (sort),
  O(n + k) for chi-square, O(n + k + log M) for the exact test after an
  O(M k) enumeration per plan. These are method costs; the interpreter's
  constant overhead per call is vehicle cost.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy import special
from scipy import stats as sst

from sq0h import LINEAGE, __version__
from sq0h.stats import proportion_ci

CONTRACT_VERSION = {"major": 1, "label": "draft.1"}
VERIFIER_NAME = "sq0h-sampler-gof"
VERIFIER_ID = hashlib.sha256(b"sq0-harness-verifiers/" + VERIFIER_NAME.encode()).hexdigest()[:32]
U64 = 2.0 ** -53

#: eca.engine draft.1 section 4, operation registry v1 [source: ws/formal @ 09f4922].
REGISTRY_V1_OPS = ("arith.add", "arith.mul", "linalg.matvec", "linalg.matmul", "linalg.solve", "convert")

OP_CATEGORICAL = "x-sq0h.sample.categorical"
OP_TERNARY = "x-sq0h.sample.ternary"
OP_CONTINUOUS = "x-sq0h.sample.continuous"
OPS = (OP_CATEGORICAL, OP_TERNARY, OP_CONTINUOUS)

M_CHI2 = "x-sq0h.gof-chi-square"
M_EXACT = "x-sq0h.gof-multinomial-exact"
M_KS = "x-sq0h.gof-ks"
M_AD = "x-sq0h.gof-anderson-darling"
METHODS_FOR_OP = {OP_CATEGORICAL: (M_CHI2, M_EXACT), OP_TERNARY: (M_CHI2, M_EXACT),
                  OP_CONTINUOUS: (M_KS, M_AD)}

FAMILIES = ("normal", "uniform", "exponential")
MAX_OUTCOMES = 2_000_000
AD_NULL_REPLICATES = 19_999
MIN_EXPECTED = 5.0
DEFAULT_REPLICATES = 4000

RANDOMNESS_STATUSES = ("committed", "producer-drawn", "uncommitted", "commitment-mismatch", "replay", "unrecorded")
INADMISSIBLE = ("commitment-mismatch", "replay")


class Inapplicable(ValueError):
    """The method cannot give its stated level for this target and n (decided before data)."""


class RetryNotAllowed(RuntimeError):
    """A second check of one subject under one plan: retry-until-pass is invalid."""


# ----------------------------------------------------------------------------
# Targets and alternatives
# ----------------------------------------------------------------------------

@dataclass(frozen=True)
class CategoricalTarget:
    probs: tuple
    labels: tuple
    op: str = OP_CATEGORICAL

    @property
    def k(self) -> int:
        return len(self.probs)

    def spec(self) -> dict:
        return {"type": "ternary" if self.op == OP_TERNARY else "categorical",
                "probs": [float(p) for p in self.probs], "labels": list(self.labels)}


@dataclass(frozen=True)
class ContinuousTarget:
    family: str
    loc: float
    scale: float
    op: str = OP_CONTINUOUS

    def spec(self) -> dict:
        return {"type": "continuous", "family": self.family, "loc": float(self.loc), "scale": float(self.scale)}

    def dist(self):
        return _frozen(self.family, self.loc, self.scale)

    def support(self) -> tuple[float, float]:
        if self.family == "normal":
            return (-math.inf, math.inf)
        if self.family == "uniform":
            return (self.loc, self.loc + self.scale)
        return (self.loc, math.inf)

    def centre(self) -> float:
        return self.loc + self.scale / 2 if self.family == "uniform" else self.loc


def _frozen(family: str, loc: float, scale: float):
    return {"normal": sst.norm, "uniform": sst.uniform, "exponential": sst.expon}[family](loc=loc, scale=scale)


def _check_probs(probs) -> tuple:
    p = [float(v) for v in probs]
    if len(p) < 2 or not all(math.isfinite(v) and v >= 0 for v in p):
        raise ValueError("need >= 2 finite non-negative probabilities")
    if abs(math.fsum(p) - 1.0) > 1e-12 * len(p):
        raise ValueError(f"probabilities sum to {math.fsum(p)!r}, not 1")
    if sum(v > 0 for v in p) < 2:
        raise ValueError("need >= 2 categories of positive probability")
    return tuple(p)


def categorical(probs, labels=None) -> CategoricalTarget:
    p = _check_probs(probs)
    lab = tuple(range(len(p))) if labels is None else tuple(v.item() if hasattr(v, "item") else v for v in labels)
    if len(lab) != len(p) or len(set(lab)) != len(lab):
        raise ValueError("labels must be distinct, one per probability")
    return CategoricalTarget(p, lab, OP_CATEGORICAL)


def ternary(p_minus: float, p_zero: float, p_plus: float) -> CategoricalTarget:
    """Ternary weights in {-1, 0, +1}, i.i.d. with the given probabilities."""
    return CategoricalTarget(_check_probs((p_minus, p_zero, p_plus)), (-1, 0, 1), OP_TERNARY)


def continuous(family: str, loc: float = 0.0, scale: float = 1.0) -> ContinuousTarget:
    if family not in FAMILIES:
        raise ValueError(f"family {family!r} not in {FAMILIES}")
    if not (math.isfinite(loc) and math.isfinite(scale) and scale > 0):
        raise ValueError("loc finite, scale finite and > 0")
    return ContinuousTarget(family, float(loc), float(scale))


def normal(mu: float = 0.0, sigma: float = 1.0) -> ContinuousTarget:
    return continuous("normal", mu, sigma)


def uniform(a: float = 0.0, b: float = 1.0) -> ContinuousTarget:
    return continuous("uniform", a, b - a)


def exponential(rate: float = 1.0, loc: float = 0.0) -> ContinuousTarget:
    return continuous("exponential", loc, 1.0 / rate)


def target_from_spec(spec: dict):
    t = spec["type"]
    if t == "continuous":
        return continuous(spec["family"], spec["loc"], spec["scale"])
    if t == "ternary":
        return ternary(*spec["probs"])
    if t == "categorical":
        return categorical(spec["probs"], spec.get("labels"))
    raise ValueError(f"unknown target type {t!r}")


@dataclass(frozen=True)
class Alternative:
    name: str
    params: tuple          # sorted (key, value) pairs

    def as_dict(self) -> dict:
        return {"name": self.name, "params": dict(self.params)}


CONT_ALTS = ("location-shift", "scale-change", "contamination")
CAT_ALTS = ("category-bias", "uniform-contamination")
COMPONENTS = ("shift-3", "scale-3", "first-quarter")
DEFAULT_COMPONENT = {"normal": "shift-3", "uniform": "first-quarter", "exponential": "scale-3"}


def alt(name: str, **params) -> Alternative:
    if name not in CONT_ALTS + CAT_ALTS:
        raise ValueError(f"unknown alternative {name!r}")
    return Alternative(name, tuple(sorted(params.items())))


def default_alternatives(target) -> list[Alternative]:
    if isinstance(target, ContinuousTarget):
        if target.family == "uniform":
            return [alt("location-shift", delta=0.02), alt("scale-change", delta=-0.1),
                    alt("contamination", eps=0.1, component="first-quarter")]
        return [alt("location-shift", delta=0.25), alt("scale-change", delta=0.25),
                alt("contamination", eps=0.05, component=DEFAULT_COMPONENT[target.family])]
    j = 2 if target.op == OP_TERNARY else 0
    out = [alt("category-bias", category=j, delta=0.05)]
    if max(target.probs) - min(target.probs) > 1e-12:
        out.append(alt("uniform-contamination", eps=0.1))
    return out


def alternative_probs(target: CategoricalTarget, a: Alternative) -> np.ndarray:
    """The alternative's category probabilities q (exact definition, module docstring)."""
    p = np.asarray(target.probs, dtype=np.float64)
    prm = dict(a.params)
    if a.name == "category-bias":
        j, d = int(prm["category"]), float(prm["delta"])
        qj = p[j] + d
        if not 0.0 <= qj <= 1.0 or p[j] >= 1.0:
            raise ValueError("category-bias leaves [0, 1]")
        q = p * ((1.0 - qj) / (1.0 - p[j]))
        q[j] = qj
        return q
    if a.name == "uniform-contamination":
        e = float(prm["eps"])
        return (1.0 - e) * p + e / p.size
    raise ValueError(f"{a.name} is not a categorical alternative")


def _component(target: ContinuousTarget, name: str):
    if name == "shift-3":
        return _frozen(target.family, target.loc + 3.0 * target.scale, target.scale)
    if name == "scale-3":
        return _frozen(target.family, target.loc, 3.0 * target.scale)
    if name == "first-quarter":
        return sst.uniform(loc=target.loc, scale=target.scale / 4.0)
    raise ValueError(f"unknown component {name!r}")


def _draw_continuous(target: ContinuousTarget, a: Alternative | None, rng: np.random.Generator, shape) -> np.ndarray:
    """The verifier's own draws for power and size simulation: inverse transform
    through scipy `ppf` of uniforms (the dev workload uses numpy's generators,
    a different code path, so agreement between the two is a check)."""
    F = target.dist()
    v = rng.random(shape)
    if a is None:
        return F.ppf(v)
    prm = dict(a.params)
    if a.name == "location-shift":
        return F.ppf(v) + float(prm["delta"]) * target.scale
    if a.name == "scale-change":
        c = target.centre()
        return c + (1.0 + float(prm["delta"])) * (F.ppf(v) - c)
    if a.name == "contamination":
        mix = rng.random(shape) < float(prm["eps"])
        G = _component(target, prm.get("component", DEFAULT_COMPONENT[target.family]))
        return np.where(mix, G.ppf(v), F.ppf(v))
    raise ValueError(f"{a.name} is not a continuous alternative")


# ----------------------------------------------------------------------------
# Statistics (vectorised over leading axes)
# ----------------------------------------------------------------------------

def _ks_stat(u_sorted: np.ndarray) -> np.ndarray:
    n = u_sorted.shape[-1]
    i = np.arange(1, n + 1, dtype=np.float64)
    dplus = np.max(i / n - u_sorted, axis=-1)
    dminus = np.max(u_sorted - (i - 1) / n, axis=-1)
    return np.maximum(dplus, dminus)


def _ad_stat(logcdf_sorted: np.ndarray, logsf_sorted: np.ndarray) -> np.ndarray:
    n = logcdf_sorted.shape[-1]
    w = (2.0 * np.arange(1, n + 1) - 1.0) / n
    with np.errstate(invalid="ignore"):
        s = np.sum(w * (logcdf_sorted + logsf_sorted[..., ::-1]), axis=-1)
    a2 = -n - s
    return np.where(np.isnan(a2), np.inf, a2)


def _support_violation(x: np.ndarray, target: ContinuousTarget) -> np.ndarray:
    lo, hi = target.support()
    with np.errstate(invalid="ignore"):
        bad = ~np.isfinite(x) | (x < lo) | (x > hi)
    return np.any(bad, axis=-1)


def _cont_stat(target: ContinuousTarget, method: str, x: np.ndarray) -> np.ndarray:
    xs = np.sort(x, axis=-1)
    F = target.dist()
    if method == M_KS:
        return _ks_stat(F.cdf(xs))
    with np.errstate(divide="ignore"):
        return _ad_stat(F.logcdf(xs), F.logsf(xs))


_AD_TABLES: dict = {}


def ad_null_table(n: int, B: int = AD_NULL_REPLICATES) -> tuple[np.ndarray, str]:
    """Sorted A^2 of B uniform samples of size n (the null for every continuous F).

    Seed: SHA-256(b'sq0h-sampler-ad-null/v1' | n | B), public and recorded."""
    h = hashlib.sha256(f"sq0h-sampler-ad-null/v1\x00{n}\x00{B}".encode()).digest()
    key = (n, B, h.hex())
    if key not in _AD_TABLES:
        rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(int.from_bytes(h[:16], "little"))))
        out = np.empty(B)
        rows = max(1, 2_000_000 // n)
        for s in range(0, B, rows):
            m = min(rows, B - s)
            u = np.sort(rng.random((m, n)), axis=1)
            with np.errstate(divide="ignore"):
                out[s:s + m] = _ad_stat(np.log(u), np.log1p(-u))
        _AD_TABLES[key] = np.sort(out)
    return _AD_TABLES[key], h.hex()


def _compositions(n: int, k: int) -> np.ndarray:
    """All count vectors of length k with sum n, as an (M, k) int64 array."""
    X = np.zeros((1, 0), dtype=np.int64)
    rem = np.array([n], dtype=np.int64)
    for _ in range(k - 1):
        cnt = rem + 1
        idx = np.repeat(np.arange(rem.size), cnt)
        starts = np.cumsum(cnt) - cnt
        vals = np.arange(int(cnt.sum()), dtype=np.int64) - np.repeat(starts, cnt)
        X = np.concatenate([X[idx], vals[:, None]], axis=1)
        rem = rem[idx] - vals
    return np.concatenate([X, rem[:, None]], axis=1)


def n_outcomes(n: int, k: int) -> int:
    return math.comb(n + k - 1, k - 1)


class _Enumeration:
    """Every outcome of Mult(n, p) over the positive-probability categories."""

    def __init__(self, n: int, p_pos: np.ndarray):
        k = p_pos.size
        self.M = n_outcomes(n, k)
        if self.M > MAX_OUTCOMES:
            raise Inapplicable(f"{self.M} outcomes > MAX_OUTCOMES = {MAX_OUTCOMES}")
        self.n = n
        self.X = _compositions(n, k)
        self.lg = special.gammaln(np.arange(n + 1, dtype=np.float64) + 1.0)
        self.logp = np.log(p_pos)
        self.L = self.logprob(self.X, self.logp)
        # Near-ties: rounding error of L is <= (k+2) u S, S below; 2^-30 S
        # merges every pair closer than that, which only enlarges p-values.
        S = float(self.lg[n]) + n * float(np.max(np.abs(self.logp)))
        self.tol = 2.0 ** -30 * max(1.0, S)
        order = np.argsort(self.L, kind="stable")
        self.Ls = self.L[order]
        self.cum = np.cumsum(np.exp(self.Ls))
        self.margin = 1.0 + 2.0 * self.M * U64

    def logprob(self, X: np.ndarray, logq: np.ndarray) -> np.ndarray:
        X = np.atleast_2d(X)
        with np.errstate(invalid="ignore"):
            t = np.where(X > 0, X * logq, 0.0)
        return self.lg[self.n] - np.sum(self.lg[X], axis=1) + np.sum(t, axis=1)

    def pvalue_of_logprob(self, L: np.ndarray) -> np.ndarray:
        i = np.searchsorted(self.Ls, L + self.tol, side="right") - 1
        return np.where(i >= 0, self.cum[np.maximum(i, 0)], 0.0)

    def rejection_region(self, alpha: float) -> np.ndarray:
        return self.pvalue_of_logprob(self.L) * self.margin <= alpha


def _chi2_stat(counts: np.ndarray, n: int, p_pos: np.ndarray) -> np.ndarray:
    E = n * p_pos
    return np.sum((counts - E) ** 2 / E, axis=-1)


# ----------------------------------------------------------------------------
# Plans
# ----------------------------------------------------------------------------

def _canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _subseed(root: bytes, tag: str) -> tuple[np.random.SeedSequence, str]:
    h = hashlib.sha256(root + b"\x00" + tag.encode()).digest()
    return np.random.SeedSequence(int.from_bytes(h[:16], "little")), h[:16].hex()


@dataclass
class Plan:
    """A test fixed before any data: method, target, n, alpha, decision rule,
    size statement, power table and seeds. `digest` is SHA-256 of the plan's
    canonical JSON: it identifies the plan for pre-registration and detects
    accidental change; it does not authenticate it."""
    op: str
    method: str
    target: Any
    n: int
    alpha: float
    rule: dict
    size: dict
    power_table: list
    seeds: dict
    applicability: dict
    digest: str = ""
    _cache: dict = field(default_factory=dict, repr=False)

    def core(self) -> dict:
        return {"op": self.op, "method": self.method, "target": self.target.spec(), "n": self.n,
                "alpha": self.alpha, "rule": self.rule, "size": self.size, "power_table": self.power_table,
                "seeds": self.seeds, "applicability": self.applicability,
                "verifier": {"name": VERIFIER_NAME, "version": __version__}}

    def as_dict(self) -> dict:
        d = self.core()
        d["digest"] = self.digest
        return d


def _cat_parts(target: CategoricalTarget):
    p = np.asarray(target.probs, dtype=np.float64)
    pos = p > 0
    return p, pos, p[pos]


def plan(target, method: str, n: int, alpha: float = 0.05, alternatives=None, *,
         replicates: int = DEFAULT_REPLICATES, seed: bytes | None = None,
         null_replicates: int = AD_NULL_REPLICATES, min_expected: float = MIN_EXPECTED) -> Plan:
    """Fix the test before any data. Raises `Inapplicable` when the method
    cannot give its stated level for this target and n."""
    if method not in METHODS_FOR_OP[target.op]:
        raise ValueError(f"method {method!r} does not check op {target.op!r}")
    if int(n) != n or n < 1:
        raise ValueError("n must be a positive integer")
    n = int(n)
    if not 0.0 < alpha <= 0.5:
        raise ValueError("alpha in (0, 0.5]")
    alts = default_alternatives(target) if alternatives is None else list(alternatives)
    core = {"op": target.op, "method": method, "target": target.spec(), "n": n, "alpha": alpha,
            "replicates": replicates, "alternatives": [a.as_dict() for a in alts]}
    if method == M_AD:
        core["null_replicates"] = null_replicates
    root = hashlib.sha256(b"sq0h-sampler-plan/v1\x00" + _canon(core) + b"\x00" + (seed or b"")).digest()
    seeds = {"root": root.hex(), "source": "caller" if seed else "derived from plan content (public)"}
    if seed:
        seeds["caller_seed_sha256"] = hashlib.sha256(seed).hexdigest()
    cache: dict = {}
    applicability: dict = {}
    if isinstance(target, ContinuousTarget):
        rule, size = _plan_continuous(target, method, n, alpha, null_replicates, root, replicates, seeds, cache)
    else:
        rule, size, applicability = _plan_categorical(target, method, n, alpha, root, replicates, seeds,
                                                      cache, min_expected)
    p = Plan(target.op, method, target, n, alpha, rule, size, [], seeds, applicability, _cache=cache)
    p.power_table = [power_row(p, a, replicates=replicates) for a in alts]
    p.digest = hashlib.sha256(_canon(p.core())).hexdigest()
    return p


def kstwo_algorithm(n: int, d: float) -> str:
    """Which algorithm scipy 1.16.3's `kstwo.sf(d, n)` uses (mirrors the
    branches of `scipy.stats._ksstats._kolmogn` for the survival function)."""
    if d <= 0.0 or d >= 1.0:
        return "trivial"
    t = n * d
    if t <= 1.0 or t >= n - 1:
        return "exact (Ruben-Gambino)"
    if d >= 0.5:
        return "exact (2 x Smirnov, d >= 1/2)"
    nx2 = t * d
    if n <= 140:
        if nx2 <= 0.754693:
            return "exact (Durbin matrix, Marsaglia-Tsang-Wang)"
        if nx2 <= 4:
            return "exact (Pomeranz)"
        return "approximate, conservative (2 x Smirnov)"
    if nx2 >= 370.0:
        return "sf = 0"
    if nx2 >= 2.2:
        return "approximate, conservative (2 x Smirnov)"
    if n <= 100000 and n * d ** 1.5 <= 1.4:
        return "exact (Durbin matrix, Marsaglia-Tsang-Wang)"
    return "asymptotic (Pelz-Good series)"


def _plan_continuous(target, method, n, alpha, B, root, R, seeds, cache):
    if method == M_KS:
        d = float(sst.kstwo.isf(alpha, n))
        rule = {"statistic": "D", "reject_if": "D >= critical, or a support violation", "critical": d,
                "critical_hex": d.hex(), "null": "scipy.stats.kstwo", "null_algorithm": kstwo_algorithm(n, d),
                "scipy": __import__("scipy").__version__}
        size = {"kind": "exact", "alpha": alpha, "sf_at_critical": float(sst.kstwo.sf(d, n)),
                "null_algorithm": kstwo_algorithm(n, d),
                "basis": "distribution-free for continuous F; scipy kstwo accuracy; binary64 atoms (prototype limit)"}
        cache["critical"] = d
        return rule, size
    table, tseed = ad_null_table(n, B)
    m = int(math.floor(alpha * (B + 1))) - 1
    if m < 0:
        raise Inapplicable(f"alpha (B+1) < 1 with B = {B}: no Monte Carlo rejection region")
    thr = float(table[B - 1 - m])
    seeds["ad_null_table"] = tseed
    cache["threshold"], cache["table"], cache["m"] = thr, table, m
    lo, hi = (float(v) for v in sst.beta.ppf([0.005, 0.995], m + 1, B - m))
    rule = {"statistic": "A2", "reject_if": "#{null A2 >= A2} <= m (A2 > threshold), or a support violation",
            "threshold": thr, "threshold_hex": thr.hex(), "m": m, "null_replicates": B,
            "null": "A2 of B uniform samples of size n, PCG64, public seed (seeds.ad_null_table)"}
    size = {"kind": "monte-carlo-calibrated", "alpha": alpha, "expected_over_table": (m + 1) / (B + 1),
            "ci99_over_table": [lo, hi],
            "basis": "conditional size = 1 - F(T_(B-m)) ~ Beta(m+1, B-m) over the table's draw"}
    return rule, size


def _plan_categorical(target, method, n, alpha, root, R, seeds, cache, min_expected):
    p, pos, p_pos = _cat_parts(target)
    kp = int(p_pos.size)
    M = n_outcomes(n, kp)
    app = {"k_positive": kp, "outcomes": M, "min_expected": float(n * p_pos.min())}
    if method == M_CHI2:
        if n * p_pos.min() < min_expected:
            raise Inapplicable(f"min expected count {n * p_pos.min():.3g} < {min_expected} "
                               f"(use {M_EXACT})")
        crit = float(sst.chi2.isf(alpha, kp - 1))
        cache["critical"] = crit
        rule = {"statistic": "X2", "df": kp - 1, "reject_if": "X2 >= critical, or a support violation",
                "critical": crit, "critical_hex": crit.hex()}
        if M <= MAX_OUTCOMES:
            en = _Enumeration(n, p_pos)
            rej = _chi2_stat(en.X.astype(np.float64), n, p_pos) >= crit
            s = math.fsum(np.exp(en.L[rej]).tolist())
            size = {"kind": "asymptotic", "alpha": alpha, "finite_n_size": s,
                    "finite_n_size_method": f"exact enumeration of {M} outcomes (binary64 log-probabilities)"}
        else:
            ss, shex = _subseed(root, "size")
            seeds["size"] = shex
            rng = np.random.default_rng(ss)
            k = int(np.sum(_chi2_stat(rng.multinomial(n, p_pos, size=R).astype(np.float64), n, p_pos) >= crit))
            ci = proportion_ci(k, R, 0.95)
            size = {"kind": "asymptotic", "alpha": alpha, "finite_n_size": k / R, "ci95": [ci.lo, ci.hi],
                    "finite_n_size_method": f"simulation, {R} replicates, Clopper-Pearson", "rejections": k}
        return rule, size, app
    en = _Enumeration(n, p_pos)
    rej = en.rejection_region(alpha)
    cache["enum"], cache["region"] = en, rej
    s = math.fsum(np.exp(en.L[rej]).tolist())
    rule = {"statistic": "P*(x)", "reject_if": "p(x) (1 + 2 M u) <= alpha, or a support violation",
            "outcomes": M, "tie_tolerance_log": en.tol, "margin": en.margin}
    size = {"kind": "exact-conservative", "alpha": alpha, "size": s,
            "basis": f"exact enumeration of {M} outcomes; size <= alpha"}
    return rule, size, app


# ----------------------------------------------------------------------------
# Power
# ----------------------------------------------------------------------------

def _row_ci(k: int, R: int) -> list:
    c = proportion_ci(k, R, 0.95)
    return [c.lo, c.hi]


def _sim_rejections_continuous(p: Plan, a: Alternative | None, R: int, ss) -> int:
    rng = np.random.default_rng(ss)
    t = p.target
    rows = max(1, 2_000_000 // p.n)
    k = 0
    for s in range(0, R, rows):
        m = min(rows, R - s)
        x = _draw_continuous(t, a, rng, (m, p.n))
        bad = _support_violation(x, t)
        stat = _cont_stat(t, p.method, np.where(np.isfinite(x), x, 0.0))
        if p.method == M_KS:
            rej = stat >= p._cache["critical"]
        else:
            rej = stat > p._cache["threshold"]
        k += int(np.sum(bad | rej))
    return k


def power_row(p: Plan, a: Alternative, *, replicates: int = DEFAULT_REPLICATES) -> dict:
    """Power of plan `p` against alternative `a`, with its interval and seed."""
    row = {"alternative": a.name, "params": dict(a.params)}
    tag = "power/" + _canon(a.as_dict()).decode() + f"/R={replicates}"
    ss, shex = _subseed(bytes.fromhex(p.seeds["root"]), tag)
    if isinstance(p.target, ContinuousTarget):
        if a.name not in CONT_ALTS:
            raise ValueError(f"{a.name} is not a continuous alternative")
        k = _sim_rejections_continuous(p, a, replicates, ss)
        row.update({"power": k / replicates, "ci95": _row_ci(k, replicates), "how": "simulation",
                    "replicates": replicates, "rejections": k, "seed": shex})
        return row
    q = alternative_probs(p.target, a)
    _, pos, p_pos = _cat_parts(p.target)
    q_out = float(np.sum(q[~pos]))
    if p.method == M_EXACT:
        en, reg = p._cache["enum"], p._cache["region"]
        q_in = q[pos] / (1.0 - q_out) if q_out < 1.0 else q[pos]
        with np.errstate(divide="ignore"):
            Lq = en.logprob(en.X, np.log(q_in))
        inside = math.fsum(np.exp(Lq[reg]).tolist())
        none_out = (1.0 - q_out) ** p.n
        pw = (1.0 - none_out) + none_out * inside
        row.update({"power": pw, "ci95": [pw, pw], "how": "exact enumeration (binary64)"})
        return row
    rng = np.random.default_rng(ss)
    counts = rng.multinomial(p.n, q, size=replicates)
    out = np.any(counts[:, ~pos] > 0, axis=1)
    rej = out | (_chi2_stat(counts[:, pos].astype(np.float64), p.n, p_pos) >= p._cache["critical"])
    k = int(np.sum(rej))
    row.update({"power": k / replicates, "ci95": _row_ci(k, replicates), "how": "simulation",
                "replicates": replicates, "rejections": k, "seed": shex})
    if q_out == 0:
        w2 = float(np.sum((q[pos] - p_pos) ** 2 / p_pos))
        row.update({"cohen_w": math.sqrt(w2),
                    "noncentral_chi2_approx": float(sst.ncx2.sf(p._cache["critical"], p_pos.size - 1, p.n * w2))})
    return row


def retry_until_pass_miss(power: float, attempts: int) -> float:
    """P(a defective sampler passes at least one of `attempts` independent
    checks), each rejecting it with probability `power`: 1 - power^attempts."""
    return 1.0 - power ** attempts


# ----------------------------------------------------------------------------
# Sample-size planning
# ----------------------------------------------------------------------------

def required_n(target, method: str, alternative: Alternative, *, alpha: float = 0.05, power: float = 0.8,
               criterion: str = "lower", level: float = 0.95, replicates: int = 2000,
               n_max: int = 20000, seed: bytes | None = None) -> dict:
    """Smallest n (found by bracketing and bisection under a monotone-power
    assumption; a linear scan for the exact test, whose power is not monotone
    in n) at which the test reaches power >= `power` against `alternative`.

    criterion 'point': the simulated power >= target; 'lower': its one-sided
    Clopper-Pearson lower bound at `level` >= target (conservative). Exact
    enumeration (exact test) has no simulation error, so both coincide."""
    if criterion not in ("point", "lower"):
        raise ValueError(criterion)
    evals: dict[int, dict] = {}

    def at(n: int) -> dict | None:
        if n not in evals:
            try:
                pl = plan(target, method, n, alpha, [alternative], replicates=replicates, seed=seed)
            except Inapplicable:
                evals[n] = None
                return None
            row = pl.power_table[0]
            if row["how"] == "simulation":
                lb = proportion_ci(row["rejections"], replicates, level, sides="lower").lo
            else:
                lb = row["power"]
            evals[n] = {"n": n, "power": row["power"], "lower": lb, "row": row}
        return evals[n]

    def ok(n: int) -> bool:
        e = at(n)
        return e is not None and (e["lower"] if criterion == "lower" else e["power"]) >= power

    n_lo = 1
    if isinstance(target, CategoricalTarget):
        _, _, p_pos = _cat_parts(target)
        if method == M_CHI2:
            n_lo = int(math.ceil(MIN_EXPECTED / float(p_pos.min())))
    result = {"method": method, "alternative": alternative.as_dict(), "alpha": alpha, "target_power": power,
              "criterion": criterion, "level": level, "replicates": replicates}
    analytic = None
    if method == M_CHI2:
        q = alternative_probs(target, alternative)
        _, pos, p_pos = _cat_parts(target)
        w2 = float(np.sum((q[pos] - p_pos) ** 2 / p_pos))
        crit = float(sst.chi2.isf(alpha, p_pos.size - 1))
        lo, hi = n_lo, n_lo
        while sst.ncx2.sf(crit, p_pos.size - 1, hi * w2) < power and hi < n_max:
            lo, hi = hi, min(2 * hi, n_max)
        while lo < hi:
            mid = (lo + hi) // 2
            if sst.ncx2.sf(crit, p_pos.size - 1, mid * w2) >= power:
                hi = mid
            else:
                lo = mid + 1
        analytic = hi
        result["noncentral_chi2_n"] = analytic
    if method == M_EXACT:
        n = max(n_lo, 1)
        while n <= n_max and not ok(n):
            n += 1
        result.update({"how": "linear scan, exact enumeration", "n": n if n <= n_max else None,
                       "at_n": evals.get(n), "evaluated": sorted(evals)})
        return result
    start = max(n_lo, analytic // 2 if analytic else 8)
    lo, hi = n_lo - 1, start
    while not ok(hi):
        lo = hi
        if hi >= n_max:
            result.update({"how": "bracketing", "n": None, "evaluated": sorted(evals)})
            return result
        hi = min(2 * hi, n_max)
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if ok(mid):
            hi = mid
        else:
            lo = mid
    result.update({"how": "simulation, bracketing and bisection (monotone power assumed)", "n": hi,
                   "at_n": evals[hi], "below": evals.get(hi - 1), "evaluated": sorted(evals)})
    return result


# ----------------------------------------------------------------------------
# Checking
# ----------------------------------------------------------------------------

_LEDGER: dict = {}
_SEEDS_SEEN: dict = {}


@dataclass
class SamplerCheck:
    """The result of one check, following eca.verifier draft.1 section 1."""
    op: str
    method: str
    subject: str
    n: int
    alpha: float
    verdict: str                    # 'pass' | 'fail' (the acceptance test's verdict)
    decision: str                   # 'reject' | 'no-reject' | 'not-run'
    reason: str
    statistic: float | None
    p_value: float | None
    plan_digest: str
    plan: dict
    randomness: dict
    claim_verdict: str | None = None
    claim_test: dict | None = None
    bound: dict = field(default_factory=lambda: {
        "kind": "unknown",
        "reason": "eca.spec.uncertainty O1: v1 has no route from a test to a dist.tv bound"})
    time_ns: int = 0

    def as_dict(self) -> dict:
        """JSON-safe: a non-finite statistic (a support violation, or an AD
        sample where F = 0 or 1) is written as the string '+inf'."""
        d = self._fields()
        if d["statistic"] is not None and not math.isfinite(d["statistic"]):
            d["statistic"] = "+inf" if d["statistic"] > 0 else str(d["statistic"])
        return d

    def _fields(self) -> dict:
        return {k: getattr(self, k) for k in ("op", "method", "subject", "n", "alpha", "verdict", "decision",
                                              "reason", "statistic", "p_value", "plan_digest", "plan",
                                              "randomness", "claim_verdict", "claim_test", "bound",
                                              "time_ns")}


def randomness_status(p: Plan, record: dict | None) -> dict:
    """Classify the samples' seed record (uncertainty Rule 3.1; adaptive
    Definitions 1.4, 1.5). `record`: {seed: hex, commitment: hex SHA-256 of
    the seed bytes, drawn_by: 'coordinator' | 'beacon' | 'producer' | ...,
    committed_before_run: bool}."""
    if record is None:
        return {"status": "unrecorded", "fresh": None,
                "note": "no seed record: freshness of the n samples is assumed, not shown (Rule 3.1: claimed)"}
    seed = record.get("seed")
    out = {"seed": seed, "commitment": record.get("commitment"), "drawn_by": record.get("drawn_by"),
           "committed_before_run": record.get("committed_before_run"),
           "commitment_check": "unkeyed SHA-256: detects accidental corruption of the record, not tampering"}
    seen = _SEEDS_SEEN.setdefault(p.digest, set())
    if seed is not None and seed in seen:
        out.update(status="replay", fresh=False,
                   note="seed already checked under this plan: a replay adds no evidence (adaptive Definition 1.4)")
        return out
    if seed is not None:
        seen.add(seed)
    if seed is None or not record.get("commitment"):
        out.update(status="uncommitted", fresh=False, note="no commitment: Rule 3.1 makes the guarantee claimed")
        return out
    try:
        ok = hashlib.sha256(bytes.fromhex(seed)).hexdigest() == str(record["commitment"]).lower()
    except ValueError:
        ok = False
    if not ok:
        out.update(status="commitment-mismatch", fresh=False, note="commitment does not match the seed")
        return out
    if not record.get("committed_before_run"):
        out.update(status="uncommitted", fresh=False, note="commitment not recorded before the run (Rule 3.1)")
        return out
    if record.get("drawn_by") == "producer":
        out.update(status="producer-drawn", fresh=False,
                   note="a producer-drawn seed may have been ground privately before commitment (Rule 3.1)")
        return out
    out.update(status="committed", fresh=True,
               note="drawn and committed before the run by a party other than the producer, as the record states")
    return out


def _claim_verdict(claim: dict | None) -> str | None:
    """eca.verifier section 1 VERIFIED reading: pass iff the established bound
    (here `unknown`) is at least as strong as the claim."""
    if claim is None:
        return None
    return "pass" if claim.get("kind", "unknown") == "unknown" else "fail"


def size_upper(p: Plan) -> float:
    """An upper value for the plan's size, as its size statement gives it."""
    sz = p.size
    if sz["kind"] == "exact":
        return max(sz["alpha"], sz["sf_at_critical"])
    if sz["kind"] == "exact-conservative":
        return sz["size"]
    if sz["kind"] == "monte-carlo-calibrated":
        return sz["ci99_over_table"][1]
    return sz["ci95"][1] if "ci95" in sz else sz["finite_n_size"]


def _claim_test(p: Plan, claim: dict | None, decision: str, rnd: dict) -> dict | None:
    """What the test says about a producer's `dist.tv` claim (R-SAMPLE-POST)."""
    if claim is None or claim.get("kind") != "dist.tv":
        return None
    e = claim.get("eps")
    eps = max(float(v) for v in e) if isinstance(e, (list, tuple)) else float(e)
    level = min(1.0, size_upper(p) + eps)
    return {"reads_claim_as": "TV(Q_n, P*_n) <= eps on the joint law of the n draws checked (granularity tensor)",
            "eps": eps, "level": level,
            "refuted_at_level": level if decision == "reject" and level < 1.0 else None,
            "basis": "R-SAMPLE-POST: under the claim P(reject) <= size + eps; a pass establishes nothing about eps",
            "requires": "fresh randomness (status 'committed'); here: " + rnd["status"]}


def check(p: Plan, samples, *, subject: str, randomness: dict | None = None,
          claim: dict | None = None) -> SamplerCheck:
    """Run plan `p` once on `samples` (n i.i.d. draws, any shape, read in C
    order) for `subject` (the sampler run being checked). A second check of
    the same subject under the same plan raises `RetryNotAllowed`."""
    t0 = time.perf_counter_ns()
    key = (p.digest, subject)
    if key in _LEDGER:
        raise RetryNotAllowed(f"subject {subject!r} was already checked under plan {p.digest[:16]}: re-running "
                              "a fixed-n test until it passes is invalid (eca.spec.adaptive Rule A-4, Theorem 2.16)")
    _LEDGER[key] = 1
    rnd = randomness_status(p, randomness)
    pd = p.as_dict()

    def done(decision: str, reason: str, stat=None, pval=None) -> SamplerCheck:
        verdict = "pass" if decision == "no-reject" else "fail"
        if verdict == "pass" and rnd["status"] in INADMISSIBLE:
            verdict, reason = "fail", f"inadmissible randomness record ({rnd['status']}); test: {reason}"
        return SamplerCheck(p.op, p.method, subject, p.n, p.alpha, verdict, decision, reason,
                            None if stat is None else float(stat), None if pval is None else float(pval),
                            p.digest, pd, rnd, _claim_verdict(claim), _claim_test(p, claim, decision, rnd),
                            time_ns=time.perf_counter_ns() - t0)

    arr = np.asarray(samples)
    if arr.size != p.n:
        return done("not-run", f"sample size {arr.size} differs from the plan's fixed n = {p.n}: a fixed-n test "
                               "at a data-dependent n is invalid (eca.spec.adaptive Rule A-4)")
    arr = arr.reshape(-1)
    if isinstance(p.target, ContinuousTarget):
        if arr.dtype.kind not in "iuf" or arr.dtype.itemsize > 8:
            return done("not-run", f"unsupported sample dtype {arr.dtype} (binary64, binary32, binary16 or integers)")
        x = arr.astype(np.float64)
        if bool(_support_violation(x[None, :], p.target)[0]):
            return done("reject", "a sample is non-finite or outside the target's support (P = 0 under H0)",
                        math.inf, 0.0)
        stat = float(_cont_stat(p.target, p.method, x[None, :])[0])
        if p.method == M_KS:
            pval = float(sst.kstwo.sf(stat, p.n))
            rej = stat >= p._cache["critical"]
        else:
            tab = p._cache["table"]
            ge = tab.size - int(np.searchsorted(tab, stat, side="left"))
            pval = (1 + ge) / (tab.size + 1)
            rej = stat > p._cache["threshold"]
        return done("reject" if rej else "no-reject", f"{'rejected' if rej else 'not rejected'} at alpha = {p.alpha}",
                    stat, pval)
    # categorical
    p_all, pos, p_pos = _cat_parts(p.target)
    index = {lab: i for i, lab in enumerate(p.target.labels)}
    counts = np.zeros(p.target.k, dtype=np.int64)
    try:
        vals, cnt = np.unique(arr, return_counts=True)
        tally = zip(vals.tolist(), cnt.tolist())
    except TypeError:
        tally = Counter(arr.tolist()).items()
    for v, c in tally:
        i = index.get(v)
        if i is None or not pos[i]:
            return done("reject", f"label {v!r} is outside the target's support (P = 0 under H0)", math.inf, 0.0)
        counts[i] += c
    cp = counts[pos]
    if p.method == M_CHI2:
        stat = float(_chi2_stat(cp.astype(np.float64), p.n, p_pos))
        pval = float(sst.chi2.sf(stat, p_pos.size - 1))
        rej = stat >= p._cache["critical"]
    else:
        en = p._cache["enum"]
        L = en.logprob(cp[None, :], en.logp)
        pval = float(en.pvalue_of_logprob(L)[0])
        stat = float(L[0])
        rej = pval * en.margin <= p.alpha
    return done("reject" if rej else "no-reject", f"{'rejected' if rej else 'not rejected'} at alpha = {p.alpha}",
                stat, pval)


# ----------------------------------------------------------------------------
# Descriptor
# ----------------------------------------------------------------------------

def descriptor(cost_models: dict | None = None) -> dict:
    """The eca.verifier draft.1 descriptor. Every check certifies kind
    `unknown` (uncertainty O1) with derivation `claimed`, the lowest, since an
    `unknown` bound states nothing; the test's level and power are in the
    result, for which draft.1 has no field (reported as friction)."""
    cm = cost_models or {}
    cert = {"sense": "forward", "kind": "unknown", "norm": "max", "gran": "tensor"}
    prec = {"etype": "f64", "u": U64}
    lin = {"time_ns": {"terms": [{"coef": 200, "pow": {"n": 1}}, {"coef": 200, "pow": {"k": 1}},
                                 {"coef": 2000000, "pow": {}}]}, "kind": "upper", "provenance": "claimed"}
    exact = {"time_ns": {"terms": [{"coef": 200, "pow": {"n": 1}}, {"coef": 2000, "pow": {"m": 1, "k": 1}},
                                   {"coef": 2000000, "pow": {}}]}, "kind": "upper", "provenance": "claimed"}
    sort = {"time_ns": {"terms": [{"coef": 12800, "pow": {"n": 1}}, {"coef": 20000000, "pow": {}}]},
            "kind": "upper", "provenance": "claimed"}
    default = {M_CHI2: lin, M_EXACT: exact, M_KS: sort, M_AD: sort}
    checks = []
    for op in OPS:
        for m in METHODS_FOR_OP[op]:
            checks.append({"op": op, "certifies": dict(cert), "derivation": "claimed", "method": m,
                           "precision": dict(prec), "needs": ["inputs", "seed"],
                           "cost_model": cm.get(m, default[m])})
    return {
        "contract": "eca.verifier",
        "version": dict(CONTRACT_VERSION),
        "id": VERIFIER_ID,
        "name": VERIFIER_NAME,
        "implementation": {"lineage": LINEAGE, "version": __version__,
                           "source": "implementation/harness/sq0h/verifiers/sampler.py"},
        "trust_domain": "local",
        "checks": checks,
        "advisory": {
            "op_note": "eca.engine draft.1 section 4 registers no sampler op, so the ops are x-sq0h.sample.*",
            "size_variables": "n: samples; k: categories; m: outcomes C(n+k'-1, k'-1) of the exact test",
            "statement": "a test verdict at a stated level with a stated power table; the bound on the values "
                         "stays kind unknown (eca.spec.uncertainty O1)",
            "cost_note": "per-check costs, claimed; plan-time costs (power simulation, AD null table, "
                         "enumeration) are per plan; n log2 n <= 64 n is folded into the KS/AD coefficient",
            "adaptive": "fixed n, one attempt per subject; sequential use needs anytime-valid methods "
                        "(eca.spec.adaptive section 2.5)",
        },
    }
