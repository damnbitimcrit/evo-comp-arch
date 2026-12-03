"""Amortized certified forward check: every column bit-identical to linsolve's
`residual-approx-inverse` with the same R.

Public dev workloads and synthetic instances only (never the held-out set).
"""
from __future__ import annotations

import numpy as np
import pytest

from sq0h import ba64
from sq0h.verifiers import linsolve as L
from sq0h.verifiers import linsolve_amortized as M
from sq0h.workloads import linsys, sets

COMMON = ("r_hat_norm_inf", "r_bound_inf", "u_r", "eps_A_in", "eps_b_in", "n",
          "R_source", "R_digest_sha256", "theta", "inv_norm_bound_inf")


def _same(e: L.Established, m: L.Established, ctx=""):
    assert (e.method, e.sense, e.kind, e.derivation, e.norm, e.gran) == \
        (m.method, m.sense, m.kind, m.derivation, m.norm, m.gran), (ctx, e.reason, m.reason)
    assert e.verdict == m.verdict, (ctx, e.verdict, m.verdict, e.reason, m.reason)
    if e.eps is None:
        assert m.eps is None, ctx
    else:
        assert float(e.eps).hex() == float(m.eps).hex(), (ctx, e.eps, m.eps)
    for key in COMMON:
        if key in e.evidence:
            a, b = e.evidence[key], m.evidence.get(key, "<missing>")
            if isinstance(a, float):
                assert isinstance(b, float) and a.hex() == b.hex(), (ctx, key, a, b)
            else:
                assert a == b, (ctx, key, a, b)


def _batch(A, k, seed, eps_b=None):
    rng = np.random.default_rng(seed)
    n = A.shape[0]
    X0 = rng.standard_normal((n, k))
    B = A @ X0
    Xh = np.linalg.solve(A, B)
    # perturb some candidates so the columns differ in quality
    Xh[:, ::3] *= (1 + 1e-9 * rng.standard_normal((n, len(range(0, k, 3)))))
    return B, Xh


DEV = [inst for inst in sets.instances(sets.LINSYS_DEV_V1, n_filter=[8, 32]) if inst.id.endswith("i=0")]


@pytest.mark.parametrize("inst", DEV, ids=lambda i: i.id.split("/", 2)[2])
def test_columns_bit_identical_to_single_checks(inst):
    k = 7
    B, Xh = _batch(inst.A, k, 11)
    R = np.linalg.inv(inst.A)
    eps_A = 0.0 if inst.n == 32 else 1e-15
    eps_b = [0.0, 1e-13, 0.0, 2e-9, 0.0, 0.0, 1e-300]
    res = M.check_many(inst.A, B, Xh, R=R, eps_A=eps_A, eps_b=eps_b)
    assert len(res.columns) == k
    for c in range(k):
        e = L.check(inst.A, B[:, c], Xh[:, c], "residual-approx-inverse", R=R, eps_A=eps_A, eps_b=eps_b[c])
        _same(e, res.columns[c], f"{inst.id} column {c}")


def test_residual_helper_bit_identical():
    rng = np.random.default_rng(5)
    for n in (1, 2, 9, 40):
        A = rng.standard_normal((n, n)) * 10.0 ** rng.uniform(-3, 3, (n, n))
        X = rng.standard_normal((n, 4))
        B = A @ X + 1e-12
        rn, rb = M.residual_bounds_many(np.asfortranarray(A), B, X)
        for c in range(4):
            rhat = ba64.residual_rn(np.asfortranarray(A), B[:, c], X[:, c])
            assert rn[c] == ba64.vec_norm_inf(rhat)
            assert rb[c].hex() == ba64.residual_norm_bound_inf(np.asfortranarray(A), B[:, c], X[:, c]).hex()


def test_claims_and_verdicts_per_column():
    inst = linsys.make("t", b"k", "gaussian", 16, None, 0)
    B, Xh = _batch(inst.A, 3, 2)
    R = np.linalg.inv(inst.A)
    claims = [{"sense": "forward", "eps": 1e-3}, {"sense": "forward", "eps": 1e-300},
              {"sense": "backward", "eps_A": 1.0, "eps_b": 1.0}]
    res = M.check_many(inst.A, B, Xh, R=R, claims=claims)
    for c in range(3):
        e = L.check(inst.A, B[:, c], Xh[:, c], "residual-approx-inverse", R=R, claim=claims[c])
        _same(e, res.columns[c], f"claim column {c}")
    assert [m.verdict for m in res.columns] == ["pass", "fail", "fail"]
    one = M.check_many(inst.A, B, Xh, R=R, claims={"sense": "forward", "eps": 1e-3})
    assert all(m.verdict == "pass" for m in one.columns)
    with pytest.raises(ValueError):
        M.check_many(inst.A, B, Xh, R=R, claims=[None])


def test_bad_column_is_isolated():
    inst = linsys.make("t", b"k", "svd-geometric", 12, 1e4, 0)
    B, Xh = _batch(inst.A, 4, 3)
    Xh[2, 1] = np.nan
    R = np.linalg.inv(inst.A)
    res = M.check_many(inst.A, B, Xh, R=R, eps_b=[0.0, 0.0, -1.0, 0.0])
    assert res.columns[1].kind == "unknown" and res.columns[2].kind == "unknown"
    for c in (0, 3):
        _same(L.check(inst.A, B[:, c], Xh[:, c], "residual-approx-inverse", R=R), res.columns[c])
    for c, eb in ((1, 0.0), (2, -1.0)):
        e = L.check(inst.A, B[:, c], Xh[:, c], "residual-approx-inverse", R=R, eps_b=eb)
        assert e.kind == "unknown" and e.reason == res.columns[c].reason


def test_shared_failures_hit_every_column_as_in_single_checks():
    inst = linsys.make("t", b"k", "gaussian", 10, None, 0)
    B, Xh = _batch(inst.A, 3, 4)
    R = np.linalg.inv(inst.A)
    for kw in ({"R": 5.0 * R},                          # theta >= 1
               {"R": R[:-1]},                           # wrong shape
               {"R": R, "eps_A": 1e300}):               # ||A^-1|| eps_A >= 1
        res = M.check_many(inst.A, B, Xh, **kw)
        for c in range(3):
            e = L.check(inst.A, B[:, c], Xh[:, c], "residual-approx-inverse", **kw)
            assert e.kind == "unknown"
            _same(e, res.columns[c], str(list(kw)))
            assert e.reason == res.columns[c].reason


def test_input_domain_and_shapes():
    inst = linsys.make("t", b"k", "gaussian", 6, None, 0)
    B, Xh = _batch(inst.A, 2, 1)
    res = M.check_many(inst.A.astype(np.complex128), B, Xh)
    assert all(m.kind == "unknown" and "input domain" in m.reason for m in res.columns)
    res = M.check_many(inst.A, B, Xh[:, :1])
    assert all(m.kind == "unknown" for m in res.columns)
    # 1-D right-hand side and candidate: k = 1
    R = np.linalg.inv(inst.A)
    res = M.check_many(inst.A, B[:, 0], Xh[:, 0], R=R)
    assert len(res.columns) == 1
    _same(L.check(inst.A, B[:, 0], Xh[:, 0], "residual-approx-inverse", R=R), res.columns[0])
    res = M.check_many(inst.A, np.zeros((6, 0)), np.zeros((6, 0)))
    assert res.columns == []


def test_verifier_computed_R_is_returned_and_reproducible():
    inst = linsys.make("t", b"k", "triangular", 20, None, 0)
    B, Xh = _batch(inst.A, 3, 6)
    res = M.check_many(inst.A, B, Xh)
    assert res.R is not None and res.shared["R_source"].startswith("verifier")
    assert res.shared["R_digest_sha256"] == L.digest_f64(res.R)
    for c in range(3):
        e = L.check(inst.A, B[:, c], Xh[:, c], "residual-approx-inverse", R=res.R)
        m = res.columns[c]
        assert float(e.eps).hex() == float(m.eps).hex()
