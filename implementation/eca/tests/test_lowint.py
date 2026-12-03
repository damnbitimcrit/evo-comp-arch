"""Low-bit integer engines (eca/emulators/lowint): int8, int4.

Kernel tests always run; engine-level tests need Value.digest()
(eca.contracts.xf) and skip until it exists; the convert -> matvec chain
needs non-exact propagation in eca.core.compose and skips without it.
References: exact integer and rational arithmetic (Python ints, Fractions).
"""
from __future__ import annotations

import glob
import json
import math
import os
from fractions import Fraction

import numpy as np
import pytest

from eca import formats as F
from eca.contracts import descriptors as D
from eca.core import compose
from eca.core.value import Affine, Bound, Prov, Repr, Value, f64_value
from eca.emulators.lowint import engine as LI
from eca.engines import loader
from eca.engines.api import Call
from test_lowfloat import NEEDS_DIGEST, NEEDS_NONEXACT, refused

HERE = os.path.dirname(os.path.abspath(LI.__file__))


def engines() -> dict:
    out = {}
    for p in sorted(glob.glob(os.path.join(HERE, "*.plugin.json"))):
        h = loader.load_manifest(p)
        out[h.descriptor["name"]] = h.instance
    return out


def Fr(x) -> Fraction:
    return Fraction(float(x))


# ============================================================ descriptors --
@pytest.mark.parametrize("inst", list(LI.INSTANCES))
def test_descriptor_valid_and_matches_generator(inst):
    """Shipped JSON passes the vendored document check and equals
    build_descriptor() apart from implementation.version; convert declares
    family 'unknown' (no draft.1 family states a data-dependent local
    error), matvec/matmul ieee-rn with u = 2^-53 and eta = RU(2^-1075)."""
    with open(os.path.join(HERE, f"{inst}.descriptor.json")) as f:
        doc = json.load(f)
    assert D.check_document(doc) is None
    want = LI.build_descriptor(inst)
    doc["implementation"]["version"] = want["implementation"]["version"]
    assert doc == want
    assert doc["id"] == D.component_id(inst) and doc["trust_domain"] == "local"
    ops = {e["op"]: e for e in doc["operations"]}
    assert set(ops) == {"convert", "linalg.matvec", "linalg.matmul"}
    assert ops["convert"]["error_model"] == {"family": "unknown", "provenance": "claimed"}
    assert ops["convert"]["outputs"][0]["reprs"] == ["i8"]
    for op in ("linalg.matvec", "linalg.matmul"):
        em = ops[op]["error_model"]
        assert em["family"] == "ieee-rn" and em["params"]["u"] == 2.0 ** -53 and em["params"]["eta"] == 2.0 ** -1074
        assert ops[op]["outputs"][0]["reprs"] == ["f64"]
    text = json.dumps(doc)
    assert text.count("seed") == text.count('"seed+version"')


def test_loader_loads_both():
    for p in sorted(glob.glob(os.path.join(HERE, "*.plugin.json"))):
        h = loader.load_manifest(p)
        assert type(h.instance).__name__ == "LowIntEngine"
        assert h.descriptor["implementation"]["version"] == D.implementation_version()
    reg = loader.discover([HERE], builtin=False, strict=True)
    assert sorted(h.descriptor["name"] for h in reg.engines.values()) == ["int4", "int8"]


# ================================================================ kernels --
def _exact_check(op, qa, sa, qb, sb, y, lam):
    """|y - (sa_i sb_j) sum_k qa_ik qb_kj| <= lam exactly; returns the max
    ratio err / lam over finite lam (for information)."""
    m, k = qa.shape
    n = 1 if qb.ndim == 1 else qb.shape[1]
    worst = 0.0
    for i in range(m):
        for j in range(n):
            col = qb if qb.ndim == 1 else qb[:, j]
            S = sum(int(a) * int(b) for a, b in zip(qa[i], col))
            sj = sb[0] if qb.ndim == 1 else sb[j]
            exact = Fr(sa[i]) * Fr(sj) * S
            yy = y[i] if qb.ndim == 1 else y[i, j]
            ll = lam[i] if qb.ndim == 1 else lam[i, j]
            if math.isfinite(ll):
                err = abs(Fr(yy) - exact)
                assert err <= Fr(ll), (i, j)
                if ll > 0:
                    worst = max(worst, float(err / Fr(ll)))
    return worst


def _scales(rng, n, stype, lo=-30, hi=30):
    s = np.exp2(rng.uniform(lo, hi, n))
    if stype == "f32":
        return s.astype(np.float32).astype(np.float64)
    if stype == "f16":
        return np.clip(s, 2 ** -14, 6e4).astype(np.float16).astype(np.float64)
    return s * (1 + rng.uniform(0, 1, n) * 2.0 ** -20)                 # f64: full-precision scales


@pytest.mark.parametrize("bits", [8, 4])
@pytest.mark.parametrize("stype", ["f32", "f16", "f64"])
def test_k_mm_exact_accumulation_and_bound(bits, stype):
    """Integer sums are exact (vs Python ints), and the ieee-rn local error
    with u = 2^-53 bounds the exact dequantization error of every output,
    for f32/f16 scales (one rounding: the scale product is exact) and f64
    scales (two roundings, k >= 2: the README's proof). Includes scales near
    the ends of the binary64 range (y underflows or overflows)."""
    rng = np.random.default_rng(bits * 3 + len(stype))
    qmax = F.qmax_for(bits)
    for m, k, n, lo, hi in ((7, 33, 5, -30, 30), (4, 9, 3, -540, -500), (3, 5, 2, 500, 511)):
        if stype != "f64" and (lo < -100 or hi > 100):
            lo, hi = (-149, -140) if lo < 0 else (120, 127)
            if stype == "f16":
                lo, hi = (-24, -20) if lo < 0 else (14, 15)
        qa = rng.integers(-qmax, qmax + 1, size=(m, k))
        qb = rng.integers(-qmax, qmax + 1, size=(k, n))
        sa, sb = _scales(rng, m, stype, lo, hi), _scales(rng, n, stype, lo, hi)
        y, lam, S = LI.k_mm("linalg.matmul", qa, sa, stype, qb, sb, stype)
        assert np.array_equal(S, np.array([[sum(int(a) * int(b) for a, b in zip(qa[i], qb[:, j]))
                                            for j in range(n)] for i in range(m)]))
        _exact_check("linalg.matmul", qa, sa, qb, sb, y, lam)
        yv, lamv, _ = LI.k_mm("linalg.matvec", qa, sa, stype, qb[:, 0], sb[:1], stype)
        _exact_check("linalg.matvec", qa, sa, qb[:, 0], sb[:1], yv, lamv)
        assert np.array_equal(yv, y[:, 0]) and np.array_equal(lamv, lam[:, 0])


def test_k_mm_scale_product_exact_for_f32():
    """The README's proof rests on fl(sa*sb) being exact for f32 (and f16)
    scales, including subnormal ones: 24 + 24 significant bits, exponent
    >= -298, both inside binary64."""
    rng = np.random.default_rng(5)
    s = np.concatenate([np.exp2(rng.uniform(-149, 127, 4000)).astype(np.float32).astype(np.float64),
                        [2.0 ** -149, float(np.finfo(np.float32).max)]])
    t = rng.permutation(s)
    for a, b in zip(s, t):
        assert Fraction(a * b) == Fr(a) * Fr(b)


def test_k_mm_f64_hypotheses_enforced():
    """With f64 scales the bound needs two roundings at most AND k >= 2 (for
    k = 1, gamma_1 < 2u + u^2), and no underflow of the scale product: the
    kernel returns +inf exactly there (catches a silently unsound bound).
    The k = 1 case below has a real error above gamma_1 |y|."""
    sa = np.array([1 + 2.0 ** -52])
    sb = np.array([1 + 2.0 ** -52 + 2.0 ** -51])
    qa = np.array([[3]])
    qb = np.array([[5]])
    y, lam, _ = LI.k_mm("linalg.matmul", qa, sa, "f64", qb, sb, "f64")
    assert np.isinf(lam[0, 0])
    # an exact f64 scale product keeps a finite (valid) bound even for k = 1
    y, lam, _ = LI.k_mm("linalg.matmul", qa, np.array([0.5]), "f64", qb, np.array([3.0]), "f64")
    assert np.isfinite(lam[0, 0])
    _exact_check("linalg.matmul", qa, np.array([0.5]), qb, np.array([3.0]), y, lam)
    # an inexact scale product that underflows, k >= 2, large integer sum:
    # sa*sb = 1.5 * 2^-1074 rounds (tie to even) to 2^-1073, an error of
    # 2^-1075 that the integer sum S = 32258 multiplies. The finite formula
    # would be violated by a factor of thousands, so +inf is required.
    sa = np.array([1.5 * 2.0 ** -537])
    sb = np.array([2.0 ** -537])
    qa, qb = np.array([[127, 127]]), np.array([[127], [127]])
    y, lam, S = LI.k_mm("linalg.matmul", qa, sa, "f64", qb, sb, "f64")
    assert np.isinf(lam[0, 0])
    formula = compose.local_matmul(LI.abs_denoted(qa, sa, "f64", True), LI.abs_denoted(qb, sb, "f64", False), "f64")
    err = abs(Fr(y[0, 0]) - Fr(sa[0]) * Fr(sb[0]) * int(S[0, 0]))
    assert err > 1000 * Fr(float(np.asarray(formula).reshape(-1)[0]))
    # a product that underflows to 0 is not an exact zero
    y, lam, _ = LI.k_mm("linalg.matmul", np.array([[1, 2]]), np.array([2.0 ** -600]), "f64",
                        np.array([[3], [4]]), np.array([2.0 ** -500]), "f64")
    assert np.isinf(lam[0, 0])


def test_abs_denoted_rounds_up_for_f64():
    """|q s| enters the bound formula as an upper bound: exact for f32
    scales, rounded up (never down) for f64 scales."""
    rng = np.random.default_rng(9)
    q = rng.integers(-127, 128, size=(5, 6))
    s = rng.uniform(0.1, 10, 5) * (1 + 2.0 ** -30)
    up = LI.abs_denoted(q, s, "f64", rows=True)
    for i in range(5):
        for j in range(6):
            assert Fr(up[i, j]) >= abs(q[i, j]) * Fr(s[i])
    s32 = s.astype(np.float32).astype(np.float64)
    ex = LI.abs_denoted(q, s32, "f32", rows=True)
    assert all(Fr(ex[i, j]) == abs(q[i, j]) * Fr(s32[i]) for i in range(5) for j in range(6))


# ============================================================ engine level --
def _exact_i8(q, scales, gran, block, stype="f32"):
    q = np.asarray(q, dtype=np.int8)
    return Value(Repr("i8", q.shape, Affine(stype, gran, block, np.asarray(scales, dtype=np.float64))),
                 q, Bound.exact(), Prov("program-input"))


@NEEDS_DIGEST
@pytest.mark.parametrize("inst", ["int8", "int4"])
def test_convert_affine_and_bound(inst):
    """convert: i8 + AFFINE stype f32, per-row block (1, n) for a matrix,
    per-tensor for a vector, column/tensor on request; q within the
    instance's symmetric range; the attached bound (abs, block/tensor max,
    derivation claimed) contains the exact quantization error of every
    element (catches a bound computed from the rounded quotient only)."""
    eng = engines()[inst]
    qmax = F.qmax_for(eng.bits)
    rng = np.random.default_rng(13)
    X = rng.standard_normal((6, 9)) * np.exp2(rng.uniform(-8, 8, (6, 1)))
    v = rng.standard_cauchy(11)
    for x, params, gran, block in ((X, {}, "block", (1, 9)), (v, {}, "tensor", None),
                                   (X, {"granularity": "column"}, "block", (6, 1)),
                                   (X, {"granularity": "tensor"}, "tensor", None)):
        res = eng.execute(Call("convert", [f64_value(x)], params))
        (y,) = res.outputs
        a = y.repr.affine
        assert y.repr.etype == "i8" and a.stype == "f32" and a.gran == gran and a.block == block
        assert np.all(np.abs(y.data.astype(int)) <= qmax)
        assert np.all(a.scales.astype(np.float32).astype(np.float64) == a.scales)
        assert y.bound.kind == "abs" and y.bound.derivation == "claimed" and y.bound.gran == gran
        assert y.prov.producer == eng.id and y.prov.op == "convert" and y.prov.inputs == (f64_value(x).digest(),)
        el = compose.element_abs(y.bound, y)
        den = y.denote()
        for di, xi, ei in zip(den.reshape(-1), x.reshape(-1), np.asarray(el).reshape(-1)):
            assert abs(Fr(di) - Fr(xi)) <= Fr(ei)
        assert res.usage.conversions == x.size and res.usage.energy_proxy_j > 0
        if eng.bits == 4:
            assert res.usage.detail["bytes_packed"] < res.usage.detail["bytes_carried"]


@NEEDS_DIGEST
@pytest.mark.parametrize("inst", ["int8", "int4"])
def test_matvec_matmul_execute(inst):
    """Exact i8 + AFFINE inputs: f64 output, PROV, ieee-rn bound containing
    the exact product (elementwise bound requested), usage energy within the
    PROXY cost bound, and for INT4 the packed byte count reported beside the
    carried one."""
    eng = engines()[inst]
    qmax = F.qmax_for(eng.bits)
    rng = np.random.default_rng(17)
    m, k, n = 8, 20, 5
    qa = rng.integers(-qmax, qmax + 1, size=(m, k))
    qx = rng.integers(-qmax, qmax + 1, size=k)
    qb = rng.integers(-qmax, qmax + 1, size=(k, n))
    sa = np.exp2(rng.uniform(-10, 10, m)).astype(np.float32).astype(np.float64)
    sx = np.array([float(np.float32(0.37))])
    sb = np.exp2(rng.uniform(-10, 10, n)).astype(np.float32).astype(np.float64)
    A = _exact_i8(qa, sa, "block", (1, k))
    x = _exact_i8(qx, sx, "tensor", None)
    B = _exact_i8(qb, sb, "block", (k, 1))
    for op, ins, ref_b, ref_s in (("linalg.matvec", [A, x], qx, sx), ("linalg.matmul", [A, B], qb, sb)):
        res = eng.execute(Call(op, ins, {"bound_gran": "element"}))
        (y,) = res.outputs
        assert y.repr.etype == "f64" and y.prov.producer == eng.id and y.prov.op == op
        assert y.prov.inputs == tuple(i.digest() for i in ins)
        assert y.bound.kind == "abs" and y.bound.derivation == "claimed"
        lam = y.bound.eps.reshape(y.repr.dims)
        _exact_check(op, qa, sa, ref_b, ref_s, y.data, lam)
        cb = D.cost_bound(eng.op_entry(op)["cost_model"], D.op_sizes(op, [i.repr.dims for i in ins]))
        assert 0 < res.usage.energy_proxy_j <= cb["energy_j"]
        det = res.usage.detail
        if eng.bits == 4:
            assert det["bytes_packed"] == sum((i.repr.count + 1) // 2 for i in ins)
            assert det["bytes_carried"] == sum(i.repr.count for i in ins)


@NEEDS_DIGEST
def test_refusals():
    """Granularities whose scale varies along the summation index (B per
    row), values outside INT4's range, a non-i8 etype, and a possible
    accumulation overflow are refused, never computed with a wrong bound."""
    e8, e4 = engines()["int8"], engines()["int4"]
    rng = np.random.default_rng(19)
    A = _exact_i8(rng.integers(-7, 8, size=(3, 4)), [1.0, 2.0, 0.5], "block", (1, 4))
    Brow = _exact_i8(rng.integers(-7, 8, size=(4, 2)), [1.0, 2.0, 0.5, 4.0], "block", (1, 2))
    with pytest.raises(refused(e8), match="summation index"):
        e8.execute(Call("linalg.matmul", [A, Brow]))
    Acol = _exact_i8(rng.integers(-7, 8, size=(3, 4)), [1.0, 2.0, 0.5, 4.0], "block", (3, 1))
    with pytest.raises(refused(e8), match="summation index"):
        e8.execute(Call("linalg.matvec", [Acol, _exact_i8(rng.integers(-7, 8, size=4), [1.0], "tensor", None)]))
    big = _exact_i8(np.full((3, 4), 9), [1.0], "tensor", None)
    with pytest.raises(refused(e4), match="range"):
        e4.execute(Call("linalg.matvec", [big, _exact_i8(np.ones(4), [1.0], "tensor", None)]))
    with pytest.raises(refused(e8), match="must be one of"):
        e8.execute(Call("linalg.matvec", [f64_value(np.ones((3, 4))), f64_value(np.ones(4))]))
    with pytest.raises(refused(e8), match="non-finite"):
        e8.execute(Call("convert", [f64_value([1.0, np.nan])]))
    g = type(e8).execute.__globals__
    old = g["TWO53"]
    try:
        g["TWO53"] = 10                                   # exercise the overflow guard
        with pytest.raises(refused(e8), match="2\\^53"):
            e8.execute(Call("linalg.matvec", [A, _exact_i8(np.full(4, 5), [1.0], "tensor", None)]))
    finally:
        g["TWO53"] = old


@NEEDS_DIGEST
@NEEDS_NONEXACT
@pytest.mark.parametrize("inst", ["int8", "int4"])
def test_chain_convert_matvec_end_to_end(inst):
    """Exact f64 A, x -> convert (run-time quantization bounds) -> matvec:
    the propagated R-MATVEC bound contains the exact A x (the end-to-end
    reference, Definition 1.2), element by element."""
    eng = engines()[inst]
    rng = np.random.default_rng(23)
    A = rng.standard_normal((7, 16))
    x = rng.standard_normal(16)
    Aq = eng.execute(Call("convert", [f64_value(A)])).outputs[0]
    xq = eng.execute(Call("convert", [f64_value(x)])).outputs[0]
    y = eng.execute(Call("linalg.matvec", [Aq, xq], {"bound_gran": "element"})).outputs[0]
    assert y.bound.kind == "abs"
    for i in range(7):
        exact = sum(Fr(a) * Fr(b) for a, b in zip(A[i], x))
        assert abs(Fr(y.data[i]) - exact) <= Fr(y.bound.eps[i])
