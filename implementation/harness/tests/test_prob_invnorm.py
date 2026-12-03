"""Probabilistic ||A^-1||_inf bound (Cauchy projections) and its prob.abs forward check.

What is tested, and against what:
- the plan's failure probability, exactly (rational arithmetic);
- the sampler's law (KS against the standard Cauchy) and its discretization
  enclosure (exact rationals);
- the empirical failure rate P(N < ||A^-1||_inf) on public dev instances
  (n = 8), with ||A^-1||_inf computed EXACTLY (Gauss-Jordan in fractions),
  many fresh seeds per instance, and a one-sided Clopper-Pearson interval;
- power: the same test must reject a mutant whose threshold t is doubled;
- soundness end to end against linsys.reference_solution;
- independence: a supplied factorization changes applicability only; vectors
  chosen with knowledge of A defeat the estimate (why they are never accepted).

Seeds: every random stream is a SHAKE-256 stream whose seed is a fixed
string, domain-separated from the dev set's generator seed, so it is fixed
independently of the instance (the hypothesis (H-RAND) of the module, in its
testing form). Held-out data is never touched.
"""
from __future__ import annotations

import json
import math
import os
from fractions import Fraction

import numpy as np
import pytest
from scipy.stats import beta, binom

from sq0h import ba64
from sq0h.verifiers import prob_invnorm as P
from sq0h.workloads import linsys, sets

HERE = os.path.dirname(os.path.abspath(__file__))

ALPHA = 1e-3          # one-sided level of every Clopper-Pearson decision below, fixed in advance
TRIALS = 400          # fresh draws per instance and configuration (power below)
CONFIGS = ((0.2, 1), (0.05, 6))   # (delta, r): large deltas so that failures are observable


def exact_inv_norm_inf(A: np.ndarray) -> Fraction:
    """||A^-1||_inf exactly: Gauss-Jordan with partial pivoting in rationals."""
    n = A.shape[0]
    M = [[ba64.exact_fraction(float(A[i, j])) for j in range(n)] + [Fraction(int(i == j)) for j in range(n)]
         for i in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda i: abs(M[i][c]))
        if M[p][c] == 0:
            raise ZeroDivisionError("singular")
        M[c], M[p] = M[p], M[c]
        piv = M[c][c]
        M[c] = [v / piv for v in M[c]]
        for i in range(n):
            if i != c and M[i][c] != 0:
                f = M[i][c]
                M[i] = [a - f * b for a, b in zip(M[i], M[c])]
    return max(sum(abs(v) for v in M[i][n:]) for i in range(n))


def cp_lower(k: int, n: int, alpha: float = ALPHA) -> float:
    return 0.0 if k == 0 else float(beta.ppf(alpha, k, n - k + 1))


def cp_upper(k: int, n: int, alpha: float = ALPHA) -> float:
    return 1.0 if k == n else float(beta.ppf(1 - alpha, k + 1, n - k))


def power_against(rate: float, delta: float, T: int = TRIALS, alpha: float = ALPHA) -> float:
    """P(Clopper-Pearson lower bound > delta) when the true failure rate is `rate`."""
    ks = [k for k in range(T + 1) if cp_lower(k, T, alpha) > delta]
    return float(binom.sf(ks[0] - 1, T, rate)) if ks else 0.0


# ----------------------------------------------------------------------------
# Plan and constants
# ----------------------------------------------------------------------------

def test_pi_lo_is_below_pi():
    import mpmath
    mpmath.mp.dps = 50
    assert mpmath.mpf(math.pi) < mpmath.pi
    assert ba64.exact_fraction(P.PI_LO_HALF) * 2 == ba64.exact_fraction(math.pi)


@pytest.mark.parametrize("delta,r", [(0.2, 1), (0.05, 6), (1e-3, 8), (1e-6, 16), (1e-9, 32), (0.5, 64)])
def test_plan_failure_probability_is_exact(delta, r):
    pl = P.plan(delta, r)
    assert 1 <= pl["k"] <= r
    p = ba64.exact_fraction(pl["p"])
    tail = P.binom_tail_exact(pl["k"], r, p)
    assert tail <= Fraction(delta)
    assert ba64.exact_fraction(pl["delta_bound"]) >= tail and pl["delta_bound"] <= delta
    # t <= pi p / 2, so (2/pi) arctan t <= 2 t / pi <= p
    assert ba64.exact_fraction(pl["t"]) <= ba64.exact_fraction(P.PI_LO_HALF) * p
    with pytest.raises(ValueError):
        P.plan(0.0, r)
    with pytest.raises(ValueError):
        P.plan(delta, P.MAX_R + 1)


# ----------------------------------------------------------------------------
# Sampler
# ----------------------------------------------------------------------------

def test_cauchy_sampler_law():
    from scipy.stats import cauchy, kstest
    C, D, st = P.draw_cauchy(20000, 1, P.ShakeStream(b"sq0h test/prob_invnorm/law"))
    res = kstest(C[:, 0], cauchy.cdf)
    assert res.pvalue > ALPHA, (res.statistic, res.pvalue)
    assert float(D[0]) < 1e-6, D       # enclosure widths are tiny except in the far tail
    assert st["bytes_drawn"] > 0


class _FixedBits:
    """A bit source that returns given integers (test of the enclosure only)."""

    def __init__(self, values):
        self.values = list(values)

    def take(self, nbits):
        return self.values.pop(0) & ((1 << nbits) - 1)


@pytest.mark.parametrize("seed", range(40))
def test_discretization_enclosure_exact(seed):
    rng = np.random.default_rng(seed)
    m = P.BOX_BITS
    s = 1 << (m - 1)
    # a box inside the disk, at a random place (radius <= 0.7)
    rad, ang = 0.7 * math.sqrt(rng.random()), 2 * math.pi * rng.random()
    kx = int((math.cos(ang) * rad) * s) + s
    ky = int((math.sin(ang) * rad) * s) + s
    c, d, nref = P.cauchy_entry(_FixedBits([kx, ky]), m)
    assert nref == 0
    xlo, ylo = kx - s, ky - s
    cf = ba64.exact_fraction(c)
    for _ in range(50):
        # random rational points of the box, including its corners
        fx = Fraction(int(rng.integers(0, 1 << 20)), 1 << 20)
        fy = Fraction(int(rng.integers(0, 1 << 20)), 1 << 20)
        X, Y = xlo + fx, ylo + fy
        if X == 0:
            continue
        assert abs(cf - Y / X) <= ba64.exact_fraction(d)
    for X in (xlo, xlo + 1):
        for Y in (ylo, ylo + 1):
            if X != 0:
                assert abs(cf - Fraction(Y, X)) <= ba64.exact_fraction(d)


def test_box_touching_the_axis_has_infinite_enclosure():
    s = 1 << (P.BOX_BITS - 1)
    c, d, _ = P.cauchy_entry(_FixedBits([s, s + 12345]), P.BOX_BITS)    # xlo = 0
    assert d == math.inf and math.isfinite(c)


def test_one_stable_projection():
    """a^T C has the law of ||a||_1 C_0 (item 1 of the module docstring)."""
    from scipy.stats import cauchy, kstest
    a = np.array([3.0, -1.0, 0.5, 0.0, 2.0, -7.0, 0.25, 1.0])
    C, _, _ = P.draw_cauchy(a.size, 4000, P.ShakeStream(b"sq0h test/prob_invnorm/1-stable"))
    z = (a @ C) / np.abs(a).sum()
    res = kstest(z, cauchy.cdf)
    assert res.pvalue > ALPHA, (res.statistic, res.pvalue)


# ----------------------------------------------------------------------------
# Empirical failure rate against exact inverse norms (the main check)
# ----------------------------------------------------------------------------

def _dev_n8():
    want = {("svd-one-small", 1e8), ("svd-one-small", 1e4), ("gaussian", None), ("triangular", None),
            ("svd-geometric", 1e4), ("badly-scaled", None)}
    out = []
    for inst in sets.instances(sets.LINSYS_DEV_V1, n_filter=[8]):
        if inst.id.endswith("i=0") and (inst.cls, inst.kappa) in want:
            out.append(inst)
    return out


DEV8 = _dev_n8()
_EXACT: dict[str, Fraction] = {}


def _exact(inst) -> Fraction:
    if inst.id not in _EXACT:
        _EXACT[inst.id] = exact_inv_norm_inf(inst.A)
    return _EXACT[inst.id]


def _mutant_N(A, b: P.InvNormBound, factor: float) -> float:
    """The bound recomputed from the same vectors with t multiplied by `factor`
    (a deliberate slip in the derivation), or +inf if none."""
    pl = dict(b.plan)
    pl["t"] = ba64.mul_down(pl["t"], factor)
    m = P.bound_from_vectors(A, b.vectors, np.asarray(b.evidence["D_inf"]), pl, delta=b.delta)
    return math.inf if m.N is None else m.N


def test_sample_size_is_justified():
    """TRIALS = 400 at one-sided level ALPHA = 0.001 detects a doubled threshold
    (rate ~0.357 at delta 0.2; ~0.254 at delta 0.05) with power >= 0.999, and a
    failure rate of 2 delta with power >= 0.99 at delta = 0.2 (0.77 at 0.05)."""
    for delta, r in CONFIGS:
        pl = P.plan(delta, r)
        q2 = 2 / math.pi * math.atan(2 * pl["t"])
        mutant_rate = float(binom.sf(pl["k"] - 1, r, q2))
        assert power_against(mutant_rate, delta) >= 0.999, (delta, r, mutant_rate)
    assert power_against(0.4, 0.2) >= 0.99
    assert power_against(0.10, 0.05) >= 0.75


@pytest.mark.parametrize("delta,r", CONFIGS)
@pytest.mark.parametrize("inst", DEV8, ids=lambda i: i.id.split("/", 2)[2])
def test_failure_rate_within_delta(inst, delta, r):
    exact = _exact(inst)
    pl = P.plan(delta, r)
    fails = mfails = unknown = 0
    for s in range(TRIALS):
        ent = P.ShakeStream(f"sq0h test/prob_invnorm/rate/{delta}/{r}/{s}".encode())
        b = P.inv_norm_upper(inst.A, delta=delta, r=r, entropy=ent, fp_checked=True)
        if b.N is None:
            unknown += 1
            continue
        fails += ba64.exact_fraction(b.N) < exact
        assert ba64.exact_fraction(b.lower_certified) <= exact          # deterministic, never fails
        mN = _mutant_N(inst.A, b, 2.0)
        mfails += math.isfinite(mN) and ba64.exact_fraction(mN) < exact
    assert unknown == 0, unknown
    lo, hi = cp_lower(fails, TRIALS), cp_upper(fails, TRIALS)
    # the data must not show the failure rate above delta (one-sided CP, level 1 - ALPHA)
    assert lo <= delta, f"{inst.id}: {fails}/{TRIALS} failures, CP [{lo:.4f}, {hi:.4f}] vs delta {delta}"
    if inst.cls == "svd-one-small" and inst.kappa == 1e8:
        # the sharp case (A^-1 nearly rank one): the theorem is nearly attained,
        # and the doubled-threshold mutant must be caught
        assert hi >= 0.5 * delta, (fails, TRIALS)
        assert cp_lower(mfails, TRIALS) > delta, f"mutant not detected: {mfails}/{TRIALS}"


# ----------------------------------------------------------------------------
# End to end, independence, refusals
# ----------------------------------------------------------------------------

DEV8_ALL = [inst for inst in sets.instances(sets.LINSYS_DEV_V1, n_filter=[8]) if inst.id.endswith("i=0")]


@pytest.mark.parametrize("inst", DEV8_ALL, ids=lambda i: i.id.split("/", 2)[2])
def test_sound_end_to_end_on_dev_n8(inst):
    x_hat = np.linalg.solve(inst.A, inst.b)
    x_ref, info = linsys.reference_solution(inst.A, inst.b)
    if not info["converged"]:
        pytest.skip("reference did not converge")
    err = linsys.forward_error_inf(x_hat, x_ref)
    e = P.check(inst.A, inst.b, x_hat, delta=1e-6, entropy=P.ShakeStream(f"sq0h test/e2e/{inst.id}".encode()))
    if e.kind == "unknown":
        return
    assert (e.kind, e.derivation, e.sense, e.delta) == ("prob.abs", "modelled", "forward", 1e-6)
    assert e.eps >= err, (e.eps, err)
    exact = _exact(inst) if inst.id in _EXACT else exact_inv_norm_inf(inst.A)
    assert ba64.exact_fraction(e.evidence["inv_norm"]["inv_norm_prob_inf"]) >= exact


def test_supplied_factorization_affects_applicability_only():
    from scipy.linalg import lu_factor
    inst = linsys.make("t", b"k", "gaussian", 12, None, 0)
    exact = exact_inv_norm_inf(inst.A)
    rng = np.random.default_rng(9)
    honest = lu_factor(inst.A)
    near = lu_factor(inst.A + 1e-4 * rng.standard_normal(inst.A.shape))
    garbage = (rng.standard_normal((12, 12)), np.arange(12, dtype=np.int32))
    outcomes = {"honest": 0, "near": 0, "garbage": 0}
    for s in range(30):
        for name, lu in (("honest", honest), ("near", near), ("garbage", garbage)):
            b = P.inv_norm_upper(inst.A, delta=1e-6, r=16, lu=lu, entropy=P.ShakeStream(f"lu/{s}".encode()))
            if b.N is not None:
                assert ba64.exact_fraction(b.N) >= exact, (name, s)
                outcomes[name] += 1
    assert outcomes["honest"] == 30 and outcomes["garbage"] == 0
    bad = P.inv_norm_upper(inst.A, delta=1e-6, lu=(honest[0], honest[1] + 100), entropy=P.ShakeStream(b"x"))
    assert bad.N is None and "pivot" in bad.reason


def test_producer_chosen_vectors_defeat_the_estimate():
    """Why the vectors are drawn by the verifier: whoever sees A can choose
    vectors orthogonal to the dominant row of A^-1, and the 'bound' falls
    below ||A^-1||_inf."""
    inst = linsys.make("t", b"k", "svd-one-small", 8, 1e6, 0)
    exact = exact_inv_norm_inf(inst.A)
    Ainv = np.linalg.inv(inst.A)
    i_star = int(np.argmax(np.abs(Ainv).sum(axis=1)))
    row = Ainv[i_star]
    pl = P.plan(1e-6, 16)
    rng = np.random.default_rng(0)
    C = rng.standard_cauchy((8, 16))
    C -= np.outer(row, row @ C) / (row @ row)       # project out the dominant row
    b = P.bound_from_vectors(inst.A, C, np.zeros(16), pl, delta=1e-6)
    assert b.N is not None and ba64.exact_fraction(b.N) < exact / 1000
    honest = P.inv_norm_upper(inst.A, delta=1e-6, r=16, entropy=P.ShakeStream(b"honest"))
    assert ba64.exact_fraction(honest.N) >= exact


def test_singular_and_near_singular_give_unknown():
    rng = np.random.default_rng(1)
    U = rng.standard_normal((6, 5))
    A = U @ rng.standard_normal((5, 6))                       # rank 5
    x = rng.standard_normal(6)
    b = A @ x
    for s in range(10):
        e = P.check(A, b, x, delta=1e-6, entropy=P.ShakeStream(f"sing/{s}".encode()))
        assert e.kind == "unknown", e.eps
    A2 = linsys.make("t", b"k", "svd-geometric", 32, 1e15, 0).A
    e = P.check(A2, A2 @ np.ones(32), np.ones(32), delta=1e-6, entropy=P.ShakeStream(b"near"))
    assert e.kind == "unknown"


def test_fresh_draw_per_call_and_replay():
    inst = linsys.make("t", b"k", "gaussian", 10, None, 0)
    x = np.linalg.solve(inst.A, inst.b)
    e1 = P.check(inst.A, inst.b, x, delta=1e-6)
    e2 = P.check(inst.A, inst.b, x, delta=1e-6)
    d1 = e1.evidence["inv_norm"]["vectors_digest_sha256"]
    assert d1 != e2.evidence["inv_norm"]["vectors_digest_sha256"]
    assert e1.evidence["inv_norm"]["entropy_source"].startswith("os.urandom")
    r1 = P.check(inst.A, inst.b, x, delta=1e-6, entropy=P.ShakeStream(b"replay"))
    r2 = P.check(inst.A, inst.b, x, delta=1e-6, entropy=P.ShakeStream(b"replay"))
    assert r1.eps == r2.eps and r1.evidence["inv_norm"] == r2.evidence["inv_norm"]


def test_check_many_one_event_for_all_columns():
    inst = linsys.make("t", b"k", "svd-geometric", 12, 1e6, 0)
    rng = np.random.default_rng(2)
    X0 = rng.standard_normal((12, 5))
    B = inst.A @ X0
    Xh = np.linalg.solve(inst.A, B)
    res = P.check_many(inst.A, B, Xh, delta=1e-6, entropy=P.ShakeStream(b"many"))
    digests = {c.evidence["inv_norm"]["vectors_digest_sha256"] for c in res}
    assert len(digests) == 1 and all(c.evidence["joint_over_columns"] == 5 for c in res)
    for c in range(5):
        x_ref, info = linsys.reference_solution(inst.A, B[:, c])
        assert res[c].kind == "prob.abs" and res[c].eps >= linsys.forward_error_inf(Xh[:, c], x_ref)


def test_claim_verdicts():
    inst = linsys.make("t", b"k", "gaussian", 16, None, 0)
    x = np.linalg.solve(inst.A, inst.b)
    ent = lambda: P.ShakeStream(b"claims")  # noqa: E731
    ok = {"sense": "forward", "kind": "prob.abs", "eps": 1e-3, "delta": 1e-6, "derivation": "modelled"}
    assert P.check(inst.A, inst.b, x, delta=1e-6, claim=ok, entropy=ent()).verdict == "pass"
    for change, word in (({"kind": "abs"}, "form"), ({"derivation": "certified"}, "derivation"),
                         ({"delta": 1e-9}, "delta"), ({"eps": 1e-300}, "looser")):
        e = P.check(inst.A, inst.b, x, delta=1e-6, claim={**ok, **change}, entropy=ent())
        assert e.verdict == "fail" and word in e.reason, (change, e.reason)
    bad = x.copy()
    bad[0] = np.inf
    e = P.check(inst.A, inst.b, bad, delta=1e-6, claim=ok, entropy=ent())
    assert e.kind == "unknown" and e.verdict == "fail"


def test_descriptor_valid_against_formal_schema():
    from jsonschema import Draft202012Validator
    with open(os.path.join(HERE, "vectors", "verifier-interface-schema.json")) as f:
        schema = json.load(f)
    errs = list(Draft202012Validator(schema).iter_errors(P.descriptor()))
    assert not errs, [e.message for e in errs]
