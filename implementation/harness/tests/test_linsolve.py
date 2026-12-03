"""Linear-solve verifier: contract conformance and soundness against exact references.

Soundness here is checked on the public dev set only. The held-out set is
never touched by tests (commit-reveal).
"""
from __future__ import annotations

import json
import os

import numpy as np
import pytest

from sq0h.verifiers import linsolve as L
from sq0h.workloads import linsys, sets

HERE = os.path.dirname(os.path.abspath(__file__))


def test_descriptor_valid_against_formal_schema():
    from jsonschema import Draft202012Validator
    with open(os.path.join(HERE, "vectors", "verifier-interface-schema.json")) as f:
        schema = json.load(f)
    errs = list(Draft202012Validator(schema).iter_errors(L.descriptor()))
    assert not errs, [e.message for e in errs]


def independent(verifier_lineage, producer_lineage, self_check):
    """eca.verifier draft.1 section 3 and Rule 3.1."""
    return (not self_check) and verifier_lineage != producer_lineage


def test_independence_vectors():
    with open(os.path.join(HERE, "vectors", "verifier-interface-vectors.json")) as f:
        vs = [v for v in json.load(f)["vectors"] if v["category"] == "independence"]
    assert vs
    for v in vs:
        assert independent(v["verifier_lineage"], v["producer_lineage"], v["self_check"]) == v["expect"], v["id"]
    assert independent(L.descriptor()["implementation"]["lineage"], "sq0-ref-impl", False)


DEV = [inst for inst in sets.instances(sets.LINSYS_DEV_V1, n_filter=[8]) if inst.id.endswith(("i=0", "i=1"))]


@pytest.mark.parametrize("inst", DEV, ids=lambda i: i.id.split("/", 2)[2])
def test_sound_on_dev_n8(inst):
    x_hat = np.linalg.solve(inst.A, inst.b)
    x_ref, info = linsys.reference_solution(inst.A, inst.b)
    if not info["converged"]:
        pytest.skip("reference did not converge")
    err = linsys.forward_error_inf(x_hat, x_ref)
    eta_true = linsys.backward_error_true_inf(inst.A, inst.b, x_hat)
    for m in L.METHODS:
        e = L.check(inst.A, inst.b, x_hat, m)
        if e.kind == "unknown":
            continue
        if e.sense == "forward":
            assert e.eps >= err, (m, e.eps, err)
        else:
            assert e.evidence["eta_backward_rel"] >= eta_true, (m, e.evidence["eta_backward_rel"], eta_true)


def test_verdicts():
    inst = linsys.make("t", b"k", "gaussian", 16, None, 0)
    x = np.linalg.solve(inst.A, inst.b)
    e = L.check(inst.A, inst.b, x, "residual-approx-inverse", claim={"sense": "forward", "eps": 1e-3})
    assert e.verdict == "pass"
    e = L.check(inst.A, inst.b, x, "residual-approx-inverse", claim={"sense": "forward", "eps": 1e-300})
    assert e.verdict == "fail"
    e = L.check(inst.A, inst.b, x, "residual-condition-estimate",
                claim={"sense": "forward", "eps": 1e-3, "derivation": "certified"})
    assert e.verdict == "fail" and "derivation" in e.reason
    e = L.check(inst.A, inst.b, x, "residual-rigal-gaches", claim={"sense": "forward", "eps": 1.0})
    assert e.verdict == "fail" and "comparable" in e.reason
    bad = x.copy()
    bad[0] = np.nan
    e = L.check(inst.A, inst.b, bad, "residual-approx-inverse", claim={"sense": "forward", "eps": 1.0})
    assert e.kind == "unknown" and e.verdict == "fail"


def test_carried_R_is_used_and_digested():
    inst = linsys.make("t", b"k", "gaussian", 12, None, 0)
    x = np.linalg.solve(inst.A, inst.b)
    R = np.linalg.inv(inst.A)
    e1 = L.check(inst.A, inst.b, x, "residual-approx-inverse", R=R)
    e2 = L.check(inst.A, inst.b, x, "residual-approx-inverse", R=R.copy())
    assert e1.eps == e2.eps and e1.evidence["R_digest_sha256"] == e2.evidence["R_digest_sha256"]
    assert e1.evidence["R_source"] == "evidence"
    # a poor R that still has theta < 1 gives a sound, looser bound
    e3 = L.check(inst.A, inst.b, x, "residual-approx-inverse", R=0.5 * R)
    assert e3.kind == "abs" and e3.eps >= e1.eps


def test_input_bounds_loosen_the_bound():
    inst = linsys.make("t", b"k", "gaussian", 12, None, 0)
    x = np.linalg.solve(inst.A, inst.b)
    e0 = L.check(inst.A, inst.b, x, "residual-approx-inverse")
    e1 = L.check(inst.A, inst.b, x, "residual-approx-inverse", eps_A=1e-10, eps_b=1e-10)
    assert e1.eps > e0.eps
    b0 = L.check(inst.A, inst.b, x, "residual-rigal-gaches")
    b1 = L.check(inst.A, inst.b, x, "residual-rigal-gaches", eps_A=1e-10, eps_b=1e-9)
    assert b1.eps_A >= b0.eps_A + 1e-10 * (1 - 1e-12) and b1.eps_b >= 1e-9


def test_layout_bit_identity():
    """Version 0.1.1 changed only the memory layout: bounds must be bit-identical
    to evaluating the same canonical formulas on C-ordered arrays."""
    from sq0h import ba64
    rng = np.random.default_rng(3)
    for n in (1, 2, 7, 33):
        A = rng.standard_normal((n, n))
        b = rng.standard_normal(n)
        x = np.linalg.solve(A, b)
        R = np.linalg.inv(A)
        for Aa in (np.ascontiguousarray(A), np.asfortranarray(A)):
            r = ba64.residual_rn(Aa, b, x)
            assert np.array_equal(r.view(np.uint64), ba64.residual_rn(A, b, x).view(np.uint64))
            assert ba64.residual_norm_bound_inf(Aa, b, x) == ba64.residual_norm_bound_inf(A, b, x)
            assert ba64.mat_norm_inf_up(Aa) == ba64.mat_norm_inf_up(A)
            assert ba64.mat_norm_inf_down(Aa) == ba64.mat_norm_inf_down(A)
        for Rr in (np.ascontiguousarray(R), np.asfortranarray(R)):
            assert ba64.theta_inf_up(A, Rr) == ba64.theta_inf_up(A, R)
