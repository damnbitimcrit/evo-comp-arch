"""FP64 digital engine (eca/emulators/digital64): the coordinator's default
fallback.

Oracles: exact rational arithmetic (fractions.Fraction; Python's
Fraction -> float conversion is correctly rounded), the Formal reference's
`rn_format` (exact RN into binary32/binary16/bfloat16) and `frac_solve`
(exact Gaussian elimination), and numpy.linalg.solve (LAPACK) for the LU.
Engine-level tests go through the real loader, so the descriptor passes the
vendored eca.engine draft.1 document check first."""
from __future__ import annotations

import json
import math
import os
from fractions import Fraction

import numpy as np
import pytest

from eca import formalref
from eca.boundary import EngineSession
from eca.contracts import descriptors as D
from eca.core.value import Affine, Bound, Prov, Repr, Value, f64_value
from eca.emulators.digital64 import engine as D64
from eca.engines import loader
from eca.engines.api import Call, ExecContext

HERE = os.path.dirname(os.path.abspath(D64.__file__))
MANIFEST = os.path.join(HERE, "digital64.plugin.json")
REF = formalref.uncertainty()
U = 2.0 ** -53
REF_FMT = {"f32": REF.BINARY32, "f16": REF.BINARY16, "bf16": REF.BFLOAT16}


# ================================================================ helpers --
@pytest.fixture(scope="module")
def handle():
    return loader.load_manifest(MANIFEST)


@pytest.fixture(scope="module")
def eng(handle):
    return handle.instance


def slow_selected(request) -> bool:
    """Slow tests run only with -m slow (or ECA_RUN_SLOW=1), as elsewhere in tests/."""
    expr = request.config.getoption("markexpr") or ""
    return ("slow" in expr and "not slow" not in expr) or os.environ.get("ECA_RUN_SLOW") == "1"


def refused(e):
    """InputRefused of the module copy the engine's class was defined in (the
    loader executes engine.py afresh for every manifest)."""
    return type(e).execute.__globals__["InputRefused"]


def rnd(rng, shape, lo=-20, hi=20, zeros=0.0):
    """Random binary64 values: random sign, log-uniform magnitude in
    [2^lo, 2^hi), full 53-bit significands, optionally some exact zeros."""
    x = rng.choice([-1.0, 1.0], shape) * rng.uniform(1.0, 2.0, shape) * np.exp2(rng.integers(lo, hi, shape))
    if zeros:
        x = np.where(rng.random(shape) < zeros, 0.0, x)
    return x


def F(x) -> list:
    return [Fraction(float(v)) for v in np.asarray(x, dtype=np.float64).reshape(-1)]


def errors(y: Value, ref: list) -> list:
    """|val(y)_i - ref_i| exactly."""
    return [abs(Fraction(float(v)) - r) for v, r in zip(y.denote().reshape(-1), ref)]


def assert_bound_holds(y: Value, ref: list):
    """The bound on y (abs, norm max, tensor or element) holds against the
    exact reference values `ref` (row-major)."""
    b = y.bound
    assert b.kind == "abs" and b.norm == "max" and b.sense == "forward", b
    err = errors(y, ref)
    if b.gran == "tensor":
        assert max(err, default=Fraction(0)) <= Fraction(float(b.eps[0])), (float(max(err)), b.eps)
    else:
        assert b.gran == "element"
        for i, (e, eps) in enumerate(zip(err, b.eps)):
            assert e <= Fraction(float(eps)), (i, float(e), eps)


def with_abs_bound(x: np.ndarray, eps, gran="element", derivation="claimed") -> Value:
    eps = np.asarray(eps, dtype=np.float64).reshape(-1)
    return f64_value(x, bound=Bound("abs", derivation=derivation, gran=gran, eps=eps))


def references(v: Value, rng, how: str) -> list:
    """Exact reference values consistent with v's bound: 'lo'/'hi' at the
    corners of an abs bound, 'mix' random inside it; rel element bounds give
    x/(1 -+ eps), whose distance to x is exactly eps |x*|."""
    x = F(v.denote())
    b = v.bound
    if b.kind == "exact":
        return x
    n = len(x)
    eps = [Fraction(float(e)) for e in (b.eps if b.gran == "element" else np.repeat(b.eps, n))]
    if b.kind == "rel":
        assert b.gran == "element"
        return [xi / (1 - e) if how == "hi" or (how == "mix" and rng.random() < 0.5) else xi / (1 + e)
                for xi, e in zip(x, eps)]
    out = []
    for xi, e in zip(x, eps):
        t = {"lo": Fraction(-1), "hi": Fraction(1)}.get(how)
        if t is None:
            t = Fraction(int(rng.integers(-1000, 1001)), 1000)
        out.append(xi + t * e)
    return out


def exact_matvec(A: list, x: list, m: int, n: int) -> list:
    return [sum(A[i * n + j] * x[j] for j in range(n)) for i in range(m)]


def exact_matmul(A: list, B: list, m: int, k: int, n: int) -> list:
    return [sum(A[i * k + t] * B[t * n + j] for t in range(k)) for i in range(m) for j in range(n)]


# ============================================================ descriptor --
def test_descriptor_valid_and_matches_generator():
    """descriptor.json passes the vendored eca.engine draft.1 check, equals
    build_descriptor() (code and what a coordinator reads cannot drift) and
    follows DESIGN.md section 6. Catches: a hand-edited descriptor, a cost
    model that is not 'upper' (the coordinator sizes the solve reserve from
    it), an emulator detail leaking into the descriptor."""
    with open(os.path.join(HERE, "descriptor.json")) as f:
        doc = json.load(f)
    assert D.check_document(doc) is None
    want = D64.build_descriptor()
    doc["implementation"]["version"] = want["implementation"]["version"]
    assert doc == want
    assert doc["id"] == D.component_id("digital64") and doc["name"] == "digital64"
    assert doc["implementation"]["lineage"] == "sq0-ref-impl"
    assert doc["implementation"]["version"] == D.implementation_version()
    assert doc["trust_domain"] == "local" and doc["contracts"] == D.CONTRACTS_ENGINE
    ops = {e["op"]: e for e in doc["operations"]}
    assert set(ops) == {"arith.add", "arith.mul", "linalg.matvec", "linalg.matmul", "linalg.solve", "convert"}
    for e in ops.values():
        assert e["cost_model"]["kind"] == "upper" and e["cost_model"]["provenance"] == "claimed"
        assert set(e["cost_model"]) >= {"time_ns", "energy_j", "memory_bytes"}
        assert e["error_model"]["provenance"] == "claimed" and e["replay"] == "seed+version"
    for op in ("arith.add", "arith.mul", "linalg.matvec", "linalg.matmul"):
        em = ops[op]["error_model"]
        assert em["family"] == "ieee-rn"
        assert em["params"] == {"u": 2.0 ** -53, "eta": 2.0 ** -1074, "subnormals": "gradual"}
    solve = ops["linalg.solve"]
    assert solve["error_model"]["family"] == "unknown"
    assert solve["verification_hooks"] == ["factorization-export", "deterministic-reexecution"]
    assert solve["preconditions"] == ["square", "nonsingular"]
    conv = ops["convert"]
    assert conv["outputs"][0]["reprs"] == ["f32", "f16", "bf16"]
    p = conv["error_model"]["params"]
    for t in ("f32", "f16", "bf16"):                  # the one statement covers every target
        f = REF_FMT[t]
        assert Fraction(p["u"]) >= f.u and Fraction(p["eta"]) >= f.eta, t
    text = json.dumps(doc)
    assert text.count("seed") == text.count('"seed+version"') + text.count("seed+version:")


def test_loadable_and_discovered(handle):
    """The plug-in loads through eca.engines.loader and is found by
    discover() on the built-in search path, as the fallback for every op it
    declares. Catches: a manifest or binding that the loader refuses."""
    assert handle.kind == "engine" and handle.id == D.component_id("digital64")
    reg = loader.discover()
    assert not [e for e in reg.refused if "digital64" in e.path]
    assert handle.id in reg.engines
    for op in ("arith.add", "arith.mul", "linalg.matvec", "linalg.matmul", "linalg.solve", "convert"):
        assert handle.id in [h.id for h in reg.engines_for(op)]


def test_cost_models_evaluate_and_bound_the_energy_proxy(eng):
    """Every cost model evaluates under the normative BA64 rule and is usable
    for a reserve; the energy the engine reports (PROXY event counts) never
    exceeds the descriptor's energy polynomial, on a cache miss included.
    Catches: solve_counts and the solve energy polynomial drifting apart."""
    rng = np.random.default_rng(5)
    for n in (1, 2, 7, 40):
        A = f64_value(rnd(rng, (n, n), -2, 2) + 4 * n * np.eye(n))
        b = f64_value(rnd(rng, n, -2, 2))
        eng._lu_cache.clear()
        r = eng.execute(Call("linalg.solve", [A, b]))
        cb = D.cost_bound(eng.op_entry("linalg.solve")["cost_model"], {"n": n})
        assert cb["usable_for_reserve"] and r.usage.energy_proxy_j <= cb["energy_j"]
        m, k = 3, n
        B = f64_value(rnd(rng, (k, 5)))
        Am = f64_value(rnd(rng, (m, k)))
        for op, ins, sizes in (("linalg.matvec", [Am, b], {"m": m, "n": n}),
                               ("linalg.matmul", [Am, B], {"m": m, "k": k, "n": 5}),
                               ("arith.add", [b, b], {"n": n}), ("arith.mul", [b, b], {"n": n})):
            r = eng.execute(Call(op, ins))
            cb = D.cost_bound(eng.op_entry(op)["cost_model"], sizes)
            assert cb["usable_for_reserve"] and 0 < r.usage.energy_proxy_j <= cb["energy_j"], op
        r = eng.execute(Call("convert", [b], {"to": "f16"}))
        assert r.usage.energy_proxy_j <= D.cost_bound(eng.op_entry("convert")["cost_model"], {"n": n})["energy_j"]


# ============================================================ arithmetic --
@pytest.mark.parametrize("op", ["arith.add", "arith.mul"])
def test_arith_exact_inputs_correctly_rounded_and_bounded(eng, op):
    """add/mul on exact inputs: every element is the correctly rounded exact
    result, and the bound (tensor and element) holds exactly, including
    underflow into the subnormal range and cancellation. Catches: a wrong
    local error (missing eta for products that underflow), a rounding bug."""
    rng = np.random.default_rng(11 if op == "arith.add" else 12)
    for lo, hi in ((-30, 30), (-560, -500), (-1074 // 2, -1000 // 2), (500, 510)):
        a = rnd(rng, 64, lo, hi, zeros=0.05)
        b = rnd(rng, 64, lo, hi, zeros=0.05)
        if op == "arith.add":
            b[:8] = -a[:8] * (1 + 2.0 ** -40)            # heavy cancellation
        for gran in ("tensor", "element"):
            y = eng.execute(Call(op, [f64_value(a), f64_value(b)], {"bound_gran": gran})).outputs[0]
            ref = [x + z if op == "arith.add" else x * z for x, z in zip(F(a), F(b))]
            assert np.array_equal(y.data, np.array([float(r) for r in ref])), "not correctly rounded"
            assert y.bound.gran == gran and y.bound.derivation == "claimed"
            assert_bound_holds(y, ref)


def test_mul_underflow_needs_eta(eng):
    """3*2^-600 * 2^-500 underflows to a subnormal; u|y| alone (~2^-1152)
    is far below the actual error (up to 2^-1075): the bound must contain
    eta. Catches: local_mul without the underflow term."""
    a = np.array([3 * 2.0 ** -600, 5 * 2.0 ** -540])
    b = np.array([2.0 ** -500 * 1.25, 2.0 ** -533 * 1.75])
    y = eng.execute(Call("arith.mul", [f64_value(a), f64_value(b)], {"bound_gran": "element"})).outputs[0]
    ref = [x * z for x, z in zip(F(a), F(b))]
    assert any(e > Fraction(U) * abs(Fraction(float(v))) for e, v in zip(errors(y, ref), y.data))
    assert_bound_holds(y, ref)


@pytest.mark.parametrize("op", ["arith.add", "arith.mul"])
@pytest.mark.parametrize("kind", ["abs-element", "abs-tensor", "rel-element"])
def test_arith_nonexact_inputs_end_to_end_bound_holds(eng, op, kind):
    """Inputs carrying bounds: the output bound (R-ADD / R-MUL) holds
    against the exact result on reference values at the corners and inside
    the input bounds. Catches: propagation that ignores input bounds, or
    R-MUL without the |a| beta, |b| alpha or alpha beta terms."""
    rng = np.random.default_rng(hash((op, kind)) % 2 ** 32)
    n = 24
    xa, xb = rnd(rng, n, -8, 8), rnd(rng, n, -8, 8)

    def bounded(x):
        if kind == "abs-element":
            return with_abs_bound(x, np.abs(x) * rng.uniform(0, 1e-3, n))
        if kind == "abs-tensor":
            return with_abs_bound(x, [float(np.abs(x).max()) * 1e-4], gran="tensor")
        return f64_value(x, bound=Bound("rel", derivation="claimed", gran="element", eps=rng.uniform(0, 1e-3, n)))

    a, b = bounded(xa), bounded(xb)
    y = eng.execute(Call(op, [a, b], {"bound_gran": "element"})).outputs[0]
    assert y.bound.derivation == "claimed"
    for how in ("lo", "hi", "mix", "mix"):
        ra, rb = references(a, rng, how), references(b, rng, "hi" if how == "lo" else how)
        ref = [x + z if op == "arith.add" else x * z for x, z in zip(ra, rb)]
        assert_bound_holds(y, ref)


def test_overflow_and_nonfinite_inputs_get_infinite_bounds(eng):
    """Rule 1.4 and the ieee-rn validity condition: an overflowed result, and
    every result that depends on a non-finite input, carries +inf. Catches:
    a finite bound on an infinite or NaN output."""
    # A value with non-finite elements may not carry `exact` (Rule 1.4: compose
    # reads that as +inf everywhere), so these inputs carry element bounds that
    # are +inf exactly on their non-finite elements.
    def nf(x):
        x = np.asarray(x, dtype=np.float64)
        return with_abs_bound(x, np.where(np.isfinite(x), 0.0, np.inf).reshape(-1))

    y = eng.execute(Call("arith.mul", [f64_value(np.array([1e308, 1.0, 2.0])), f64_value(np.array([10.0, 1.0, 3.0]))],
                         {"bound_gran": "element"})).outputs[0]
    assert np.isinf(y.data[0]) and list(np.isinf(y.bound.eps)) == [True, False, False]     # overflow
    # the kernels' own contract (propagate's Rule 1.4 would mask a kernel that forgot it)
    for k, args in ((D64.k_arith, ("arith.add", np.array([1.7e308, 1.0]), np.array([1.7e308, 1.0]))),
                    (D64.k_arith, ("arith.mul", np.array([1e308, 1.0]), np.array([10.0, 1.0]))),
                    (D64.k_matvec, (np.array([[1e308, 1e308], [1.0, 1.0]]), np.array([10.0, 1.0]))),
                    (D64.k_matmul, (np.array([[1e308, 1e308], [1.0, 1.0]]), np.array([[10.0], [1.0]])))):
        _, lam = k(*args)
        assert list(np.isinf(lam).reshape(-1)) == [True, False], k.__name__
    y = eng.execute(Call("arith.mul", [nf([1.0, 1.0, 2.0, np.inf]), nf([10.0, 1.0, np.nan, 1.0])],
                         {"bound_gran": "element"})).outputs[0]
    assert list(np.isinf(y.bound.eps)) == [False, False, True, True]
    A = np.ones((3, 2))
    A[1, 0] = np.nan
    y = eng.execute(Call("linalg.matvec", [nf(A), f64_value(np.ones(2))], {"bound_gran": "element"})).outputs[0]
    assert list(np.isinf(y.bound.eps)) == [False, True, False]
    y = eng.execute(Call("linalg.matvec", [nf(A), f64_value(np.ones(2))])).outputs[0]
    assert np.isinf(y.bound.eps[0])                      # tensor granule contains a NaN


# ======================================================== matvec / matmul --
@pytest.mark.parametrize("nonexact", [False, True])
def test_matvec_bound_holds_against_fractions(eng, nonexact):
    """y = A x through BLAS: |y - A* x*| within the bound (R-MATVEC with
    gamma_n |A||x| + n eta (1 + gamma_n)) on random shapes and magnitudes,
    exact and bounded inputs. Catches: a local error that is too small for
    BLAS's order or FMA, wrong composition of the input bounds."""
    rng = np.random.default_rng(21 + nonexact)
    for m, n in ((1, 1), (3, 7), (9, 4), (16, 33)):
        Av, xv = rnd(rng, (m, n), -10, 10, zeros=0.1), rnd(rng, n, -10, 10)
        if nonexact:
            A = with_abs_bound(Av, np.abs(Av).reshape(-1) * 1e-6)
            x = with_abs_bound(xv, [float(np.abs(xv).max()) * 1e-7], gran="tensor")
        else:
            A, x = f64_value(Av), f64_value(xv)
        for gran in ("element", "tensor"):
            y = eng.execute(Call("linalg.matvec", [A, x], {"bound_gran": gran})).outputs[0]
            assert y.repr.etype == "f64" and y.repr.dims == (m,)
            for how in (("lo", "hi", "mix") if nonexact else ("exact",)):
                ra = references(A, rng, how) if nonexact else F(Av)
                rx = references(x, rng, how) if nonexact else F(xv)
                assert_bound_holds(y, exact_matvec(ra, rx, m, n))


@pytest.mark.parametrize("nonexact", [False, True])
def test_matmul_bound_holds_against_fractions(eng, nonexact):
    """matmul per column: as the matvec test. Catches: a column/row mix-up
    in the composition, a missing per-column local error."""
    rng = np.random.default_rng(31 + nonexact)
    for m, k, n in ((1, 1, 1), (4, 6, 3), (7, 2, 5)):
        Av, Bv = rnd(rng, (m, k), -6, 6), rnd(rng, (k, n), -6, 6)
        if nonexact:
            A = with_abs_bound(Av, np.abs(Av).reshape(-1) * 1e-5)
            B = with_abs_bound(Bv, np.abs(Bv).reshape(-1) * 1e-5)
        else:
            A, B = f64_value(Av), f64_value(Bv)
        y = eng.execute(Call("linalg.matmul", [A, B], {"bound_gran": "element"})).outputs[0]
        assert y.repr.dims == (m, n)
        for how in (("lo", "hi", "mix") if nonexact else ("exact",)):
            ra = references(A, rng, how) if nonexact else F(Av)
            rb = references(B, rng, how) if nonexact else F(Bv)
            assert_bound_holds(y, exact_matmul(ra, rb, m, k, n))


def test_narrower_float_inputs_widen_exactly(eng):
    """f32 / f16 / bf16 inputs are computed on their exact binary64 values.
    Catches: an input read through a lossy conversion."""
    rng = np.random.default_rng(41)
    x32 = rnd(rng, 10, -4, 4).astype(np.float32)
    x16 = rnd(rng, 10, -4, 4).astype(np.float16)
    a = Value(Repr("f32", (10,)), x32, Bound.exact(), Prov("program-input"))
    b = Value(Repr("f16", (10,)), x16, Bound.exact(), Prov("program-input"))
    y = eng.execute(Call("arith.add", [a, b], {"bound_gran": "element"})).outputs[0]
    ref = [Fraction(float(p)) + Fraction(float(q)) for p, q in zip(x32, x16)]
    assert np.array_equal(y.data, [float(r) for r in ref])
    assert_bound_holds(y, ref)


# ================================================================ convert --
@pytest.mark.parametrize("to", ["f32", "f16", "bf16"])
def test_convert_correctly_rounded_bounded_and_overflow(eng, to):
    """convert to binary32/binary16/bfloat16: every element equals the exact
    RN-even of its binary64 value (Formal reference rn_format), is carried in
    that etype, and the bound holds; overflowing elements become inf with
    bound inf (R-CONVERT's check). Catches: double rounding through float32,
    a missing overflow check, the wrong target's constants."""
    rng = np.random.default_rng({"f32": 51, "f16": 52, "bf16": 53}[to])
    fmt = REF_FMT[to]
    thr = float(fmt.max_finite + fmt.ulp_max / 2)        # exact in binary64; RN overflows at and above it
    x = np.concatenate([rnd(rng, 200, int(fmt.emin) - 12, int(fmt.emax) - 1),
                        [0.0, -0.0, np.nextafter(thr, 0.0), -np.nextafter(thr, 0.0), thr, -2 * thr]])
    for gran in ("element", "tensor"):
        y = eng.execute(Call("convert", [f64_value(x)], {"to": to, "bound_gran": gran})).outputs[0]
        assert y.repr.etype == to and y.repr.dims == x.shape
        ref = [REF.rn_format(Fraction(float(v)), fmt) for v in x]
        want = np.array([float(r) if not isinstance(r, float) else r for r in ref])
        assert np.array_equal(y.denote(), want), to
        over = ~np.isfinite(want)
        assert over.sum() == 2
        if gran == "element":
            assert np.all(np.isinf(y.bound.eps[over])) and np.all(np.isfinite(y.bound.eps[~over]))
            fin = [i for i in range(x.size) if not over[i]]
            sub = Value(Repr(to, (len(fin),)), y.data[fin], Bound("abs", gran="element", eps=y.bound.eps[fin]),
                        y.prov)
            assert_bound_holds(sub, [Fraction(float(x[i])) for i in fin])
        else:
            assert np.isinf(y.bound.eps[0])


def test_convert_of_bounded_input_composes(eng):
    """R-CONVERT: lambda + alpha. Catches: dropping the input's bound."""
    rng = np.random.default_rng(54)
    xv = rnd(rng, 30, -3, 3)
    x = with_abs_bound(xv, np.abs(xv) * 1e-3)
    y = eng.execute(Call("convert", [x], {"to": "bf16", "bound_gran": "element"})).outputs[0]
    for how in ("lo", "hi", "mix"):
        assert_bound_holds(y, references(x, rng, how))


# ================================================================== solve --
def conditioned(rng, n, kappa):
    """A random n x n matrix with 2-norm condition number kappa."""
    Q1, _ = np.linalg.qr(rng.standard_normal((n, n)))
    Q2, _ = np.linalg.qr(rng.standard_normal((n, n)))
    s = np.geomspace(1.0, 1.0 / kappa, n) if n > 1 else np.ones(1)
    return (Q1 * s) @ Q2.T


@pytest.mark.parametrize("n,kappa", [(1, 1.0), (2, 10.0), (8, 1e3), (32, 1e6), (64, 1e10), (100, 1e4)])
def test_solve_matches_numpy_to_kappa_u(eng, n, kappa):
    """LU solve agrees with numpy.linalg.solve (LAPACK dgesv) within
    c kappa u, and its normwise backward error is O(n u) (partial pivoting is
    backward stable in practice). Catches: a broken pivot search, a wrong
    triangular solve, a permutation applied the wrong way round."""
    rng = np.random.default_rng(int(n * 7 + math.log10(kappa)))
    A = conditioned(rng, n, kappa)
    b = rng.standard_normal(n)
    out = eng.execute(Call("linalg.solve", [f64_value(A), f64_value(b)]))
    x = out.outputs[0]
    assert x.repr.etype == "f64" and x.bound.kind == "unknown"
    xs = x.data
    xn = np.linalg.solve(A, b)
    kinf = np.linalg.cond(A, np.inf)
    assert np.max(np.abs(xs - xn)) <= 8 * n * kinf * U * np.max(np.abs(xn)) + 1e-300
    eta = np.max(np.abs(b - A @ xs)) / (np.max(np.abs(A).sum(axis=1)) * np.max(np.abs(xs)) + np.max(np.abs(b)))
    assert eta <= 10 * n * U, eta


def test_solve_forward_error_against_exact_solution(eng):
    """Small systems against the exact rational solution (frac_solve), with
    pivoting forced (tiny leading entries): |x - x*| <= c kappa u |x*|.
    Catches: LU without pivoting (unstable on these matrices)."""
    rng = np.random.default_rng(61)
    for n in (2, 3, 5, 8):
        A = rng.standard_normal((n, n))
        A[0, 0] = 1e-14
        if n > 2:
            A[1, 1] = 1e-15
        b = rng.standard_normal(n)
        xs = eng.execute(Call("linalg.solve", [f64_value(A), f64_value(b)])).outputs[0].data
        xstar = REF.frac_solve([[Fraction(float(v)) for v in row] for row in A], F(b))
        kinf = np.linalg.cond(A, np.inf)
        xmax = max(abs(v) for v in xstar)
        for got, want in zip(xs, xstar):
            assert abs(Fraction(float(got)) - want) <= Fraction(8 * n * kinf * U) * xmax


def test_exported_factors_reconstruct_PA_equals_LU(eng):
    """params {'export_factors': true}: outputs x, L, U, perm with
    (P A) = A[perm] = L U, checked exactly against Higham's componentwise
    bound |A[perm] - L U| <= gamma_n |L||U|; L unit lower triangular with
    |L| <= 1 (partial pivoting), U upper triangular, perm a permutation.
    Every output carries PROV op linalg.solve and an unknown bound. Catches:
    perm exported as its inverse, L and U split at the wrong diagonal, a
    factorization other than the one used for x."""
    rng = np.random.default_rng(71)
    for n in (1, 2, 6, 13):
        A = rnd(rng, (n, n), -3, 3)
        b = rnd(rng, n, -3, 3)
        outs = eng.execute(Call("linalg.solve", [f64_value(A), f64_value(b)], {"export_factors": True})).outputs
        assert [v.repr.etype for v in outs] == ["f64", "f64", "f64", "i32"]
        x, L, Uf, P = (v.data for v in outs)
        perm = P.astype(int)
        assert sorted(perm.tolist()) == list(range(n))
        assert np.array_equal(np.diag(L), np.ones(n)) and np.all(np.triu(L, 1) == 0) and np.all(np.abs(L) <= 1)
        assert np.all(np.tril(Uf, -1) == 0)
        for v in outs:
            assert v.bound.kind == "unknown" and v.prov.op == "linalg.solve" and v.prov.origin == "engine-output"
        g = Fraction(n * U) / (1 - n * Fraction(U))
        Lf = [[Fraction(float(v)) for v in r] for r in L]
        Uff = [[Fraction(float(v)) for v in r] for r in Uf]
        for i in range(n):
            for j in range(n):
                lu = sum(Lf[i][t] * Uff[t][j] for t in range(n))
                mag = sum(abs(Lf[i][t]) * abs(Uff[t][j]) for t in range(n))
                assert abs(Fraction(float(A[perm[i], j])) - lu) <= g * mag, (n, i, j)
        # x is the solution through exactly these factors
        assert np.array_equal(x, D64.lu_solve(np.tril(L, -1) + Uf, perm, b))


def test_solve_cache_by_digest_and_lru(handle):
    """The factorization is cached by A's digest: a repeated A is a hit with
    bit-identical x, a different A (or a changed element) a miss; the LRU
    keeps cache_entries entries. Catches: a cache keyed by something other
    than the content (a stale factorization for a changed matrix)."""
    e = type(handle.instance)(handle.descriptor, {"cache_entries": 2})
    rng = np.random.default_rng(81)
    As = [rnd(rng, (5, 5), -2, 2) + 8 * np.eye(5) for _ in range(3)]
    b = f64_value(rnd(rng, 5, -2, 2))
    r0 = e.execute(Call("linalg.solve", [f64_value(As[0]), b]))
    r1 = e.execute(Call("linalg.solve", [f64_value(As[0].copy()), b]))
    assert r0.usage.detail["cache"] == "miss" and r1.usage.detail["cache"] == "hit"
    assert r0.outputs[0].data.tobytes() == r1.outputs[0].data.tobytes()
    changed = As[0].copy()
    changed[2, 3] = np.nextafter(changed[2, 3], np.inf)
    rc = e.execute(Call("linalg.solve", [f64_value(changed), b]))
    assert rc.usage.detail["cache"] == "miss"
    e.execute(Call("linalg.solve", [f64_value(As[1]), b]))
    assert e.execute(Call("linalg.solve", [f64_value(As[0]), b])).usage.detail["cache"] == "miss"   # evicted
    assert len(e._lu_cache) == 2
    assert r1.usage.energy_proxy_j < r0.usage.energy_proxy_j    # a hit does only the triangular solves


def test_singular_matrix_is_flagged(eng):
    """An exactly singular A (zero pivot): the engine reports zero_pivot, the
    output is non-finite and its bound unknown (precondition 'nonsingular'
    violated). Catches: a division by zero turned into a finite answer."""
    A = np.array([[1.0, 2.0, 3.0], [2.0, 4.0, 6.0], [1.0, 0.0, 1.0]])
    r = eng.execute(Call("linalg.solve", [f64_value(A), f64_value(np.ones(3))]))
    assert r.usage.detail["zero_pivot"] is True and r.usage.detail["finite"] is False
    assert r.outputs[0].bound.kind == "unknown"


# ============================================== provenance, replay, boundary --
def all_calls(rng):
    a, b = f64_value(rnd(rng, 17, -5, 5)), f64_value(rnd(rng, 17, -5, 5))
    A, x = f64_value(rnd(rng, (12, 17), -5, 5)), f64_value(rnd(rng, 17, -5, 5))
    B = f64_value(rnd(rng, (17, 6), -5, 5))
    S = f64_value(rnd(rng, (17, 17), -2, 2) + 20 * np.eye(17))
    return [("arith.add", [a, b], {}), ("arith.mul", [a, b], {"bound_gran": "element"}),
            ("linalg.matvec", [A, x], {}), ("linalg.matmul", [A, B], {"bound_gran": "element"}),
            ("linalg.solve", [S, x], {"export_factors": True}), ("convert", [a], {"to": "f16"}),
            ("convert", [a], {"to": "bf16"}), ("convert", [a], {"to": "f32"})]


def test_provenance_of_every_output(eng):
    """PROV origin engine-output, producer = the engine's id, op, INPUTS =
    the inputs' digests in operand order, the coordinator's seed recorded.
    Catches: outputs the boundary would refuse (E_PRODUCER, E_OP)."""
    rng = np.random.default_rng(91)
    for op, ins, params in all_calls(rng):
        r = eng.execute(Call(op, ins, params, ExecContext(seed=12345)))
        for v in r.outputs:
            assert v.prov.origin == "engine-output" and v.prov.producer == eng.id and v.prov.op == op
            assert v.prov.inputs == tuple(i.digest() for i in ins)
            assert v.prov.seed == (12345).to_bytes(8, "little")
        assert eng.execute(Call(op, ins, params)).outputs[0].prov.seed is None


def test_replay_bit_identical_across_fresh_instances():
    """replay seed+version: two freshly loaded instances (and repeated calls)
    give bit-identical outputs and bounds for every op. Catches: hidden state
    or nondeterminism (the LU is elementwise NumPy only; BLAS for matvec and
    matmul is deterministic for a fixed host and thread count)."""
    outs = []
    for _ in range(2):
        e = loader.load_manifest(MANIFEST).instance
        rng = np.random.default_rng(101)
        run = []
        for op, ins, params in all_calls(rng):
            for v in e.execute(Call(op, ins, params)).outputs + e.execute(Call(op, ins, params)).outputs:
                run.append((v.repr.etype, v.data.tobytes(), v.digest(), v.bound.kind,
                            None if v.bound.eps is None else v.bound.eps.tobytes()))
        outs.append(run)
    assert outs[0] == outs[1]


@pytest.mark.parametrize("transport", ["wire", "inproc"])
def test_outputs_survive_an_engine_session(handle, transport):
    """Through eca.boundary.EngineSession (version handshake, eca.xf VALUE
    records): the outputs equal the direct execution's bit for bit (data,
    digest, bound magnitudes), pass the coordinator-side PROV checks, and
    keep derivation claimed (the cap of ieee-rn/claimed and unknown/claimed).
    Catches: an output the eca.xf codec cannot carry (bf16 bits, i32 perm,
    +inf magnitudes), a PROV mismatch."""
    rng = np.random.default_rng(111)
    direct = loader.load_manifest(MANIFEST).instance
    with EngineSession(handle, transport=transport) as s:
        assert s.negotiated == {"eca.engine": {"major": 1, "label": "draft.1"}, "eca.xf": {"major": 1, "label": "draft.2"}}
        for op, ins, params in all_calls(rng) + [("arith.mul", [f64_value(np.array([1e308, 1.0])),
                                                                 f64_value(np.array([10.0, 3.0]))], {"bound_gran": "element"})]:
            rep = s.call(op, ins, params)
            want = direct.execute(Call(op, ins, params)).outputs
            assert len(rep.outputs) == len(want)
            for got, w in zip(rep.outputs, want):
                assert got.repr.etype == w.repr.etype and got.repr.dims == w.repr.dims
                assert got.data.tobytes() == w.data.tobytes() and got.digest() == w.digest()
                assert got.bound.kind == w.bound.kind and got.bound.derivation == "claimed"
                if w.bound.eps is not None:
                    assert got.bound.eps.tobytes() == w.bound.eps.tobytes()
                assert got.prov.producer == handle.id and got.prov.inputs == w.prov.inputs
            assert rep.detail["cap"]["lowered"] == []          # the engine never claims above its cap


def test_refusals(eng):
    """Inputs the engine cannot compute on correctly are refused, never
    computed wrongly: AFFINE, integer etypes, shape mismatches, a convert
    without a valid target, a bad bound granularity, a non-square solve.
    Catches: silently reading AFFINE values through a rounded denote()."""
    R = refused(eng)
    q = Value(Repr("i8", (3,), Affine("f32", "tensor", None, np.array([0.5]))), np.array([1, 2, 3], dtype=np.int8),
              Bound.exact(), Prov("program-input"))
    v3 = f64_value(np.ones(3))
    bad = [("arith.add", [q, v3], {}), ("arith.add", [v3, f64_value(np.ones(4))], {}),
           ("arith.mul", [Value(Repr("i32", (3,)), np.ones(3, dtype=np.int32), Bound.exact(), Prov("program-input")), v3], {}),
           ("linalg.matvec", [f64_value(np.ones((2, 4))), v3], {}),
           ("linalg.matmul", [f64_value(np.ones((2, 4))), f64_value(np.ones((3, 2)))], {}),
           ("convert", [v3], {}), ("convert", [v3], {"to": "f8"}), ("arith.add", [v3, v3], {"bound_gran": "block"}),
           ("linalg.solve", [f64_value(np.ones((2, 3))), f64_value(np.ones(2))], {}),
           ("linalg.solve", [f64_value(np.eye(3)), f64_value(np.ones(2))], {}),
           ("x-acme.fft", [v3], {})]
    for op, ins, params in bad:
        with pytest.raises((R, KeyError)):
            eng.execute(Call(op, ins, params))
    with pytest.raises(R):
        eng.execute(Call("arith.add", [v3, v3], {}, ExecContext(seed=-1)))


@pytest.mark.slow
def test_slow_large_solve_and_bounds(request):
    """Larger sizes (run with -m slow): n = 400 solve against LAPACK and a
    256 x 256 matvec bound against exact rational arithmetic on 8 rows."""
    if not slow_selected(request):
        pytest.skip("run with -m slow")
    e = loader.load_manifest(MANIFEST).instance
    rng = np.random.default_rng(121)
    A = conditioned(rng, 400, 1e8)
    b = rng.standard_normal(400)
    xs = e.execute(Call("linalg.solve", [f64_value(A), f64_value(b)])).outputs[0].data
    xn = np.linalg.solve(A, b)
    assert np.max(np.abs(xs - xn)) <= 8 * 400 * np.linalg.cond(A, np.inf) * U * np.max(np.abs(xn))
    M = rnd(rng, (256, 256), -30, 30)
    v = rnd(rng, 256, -30, 30)
    y = e.execute(Call("linalg.matvec", [f64_value(M), f64_value(v)], {"bound_gran": "element"})).outputs[0]
    for i in rng.choice(256, 8, replace=False):
        exact = sum(Fraction(float(M[i, j])) * Fraction(float(v[j])) for j in range(256))
        assert abs(Fraction(float(y.data[i])) - exact) <= Fraction(float(y.bound.eps[i]))
