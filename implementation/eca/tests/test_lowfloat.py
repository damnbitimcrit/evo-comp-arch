"""Low-precision float engines (eca/emulators/lowfloat): fp8-e4m3, fp8-e5m2,
fp16, bf16, fp32.

Kernel tests (pure NumPy functions of engine.py) always run. Tests that call
Engine.execute need Value.digest() (eca.contracts.xf, written by another
agent) and skip with that reason until it exists; tests that feed non-exact
inputs through propagate skip if eca.core.compose cannot propagate them yet.
Oracles: an exact rational reference (tests/test_formats.py ExactRounder,
the Formal reference's rn_format), ml_dtypes / NumPy native arithmetic.
"""
from __future__ import annotations

import glob
import json
import math
import os
import time
from fractions import Fraction

import ml_dtypes
import numpy as np
import pytest

from eca import formalref
from eca import formats as F
from eca.contracts import descriptors as D
from eca.core import ba64
from eca.core.compose import LocalError, propagate
from eca.core.value import Bound, Prov, Repr, Value, f64_value
from eca.emulators.lowfloat import engine as LF
from eca.engines import loader
from eca.engines.api import Call
from test_formats import ExactRounder, _slow_selected

HERE = os.path.dirname(os.path.abspath(LF.__file__))
REF = formalref.uncertainty()
NATIVE = {"e4m3": ml_dtypes.float8_e4m3fn, "e5m2": ml_dtypes.float8_e5m2, "f16": np.float16,
          "bf16": ml_dtypes.bfloat16, "f32": np.float32}
REF_FMT = {"f16": REF.BINARY16, "bf16": REF.BFLOAT16, "f32": REF.BINARY32}
FNAMES = ("e4m3", "e5m2", "f16", "bf16", "f32")
INST = {v[0]: k for k, v in LF.INSTANCES.items()}


def _digest_ok() -> bool:
    try:
        f64_value(np.zeros(1)).digest()
        return True
    except Exception:
        return False


def _nonexact_ok() -> bool:
    try:
        v = f64_value(np.ones(2), bound=Bound("abs", derivation="claimed", eps=[1e-3]))
        propagate("arith.add", [v, v], np.full(2, 2.0), LocalError(np.zeros(2), "claimed"))
        return True
    except NotImplementedError:
        return False


NEEDS_DIGEST = pytest.mark.skipif(not _digest_ok(), reason="Value.digest() needs eca.contracts.xf (codec not "
                                  "written yet by its agent); engine-level tests run once it exists")
NEEDS_NONEXACT = pytest.mark.skipif(not _nonexact_ok(), reason="eca.core.compose.propagate does not yet "
                                    "support non-exact inputs")


def refused(eng):
    """InputRefused of the module copy the engine's class was defined in (the
    loader executes engine.py afresh for every manifest)."""
    return type(eng).execute.__globals__["InputRefused"]


def engines() -> dict:
    out = {}
    for p in sorted(glob.glob(os.path.join(HERE, "*.plugin.json"))):
        h = loader.load_manifest(p)
        out[h.descriptor["name"]] = h.instance
    return out


def grid_values(fname: str, rng, n: int, lo: float, hi: float) -> np.ndarray:
    """Random values of the format, log-uniform magnitude in [2^lo, 2^hi], random sign."""
    mag = np.exp2(rng.uniform(lo, hi, n))
    return F.round_to(mag * rng.choice([-1.0, 1.0], n), fname)


def exact_round(z: Fraction, fname: str) -> float:
    """Exact RN-even of a rational into the format (non-saturating)."""
    if fname in ("e4m3", "e5m2"):
        return ExactRounder(fname)(float(z))           # only called with z exact in binary64
    r = REF.rn_format(z, REF_FMT[fname])
    return float(r)


# ============================================================ descriptors --
@pytest.mark.parametrize("inst", list(LF.INSTANCES))
def test_descriptor_valid_and_matches_generator(inst):
    """The shipped JSON passes the vendored eca.engine draft.1 document check
    and equals build_descriptor() (so the code and what a coordinator reads
    cannot drift), apart from implementation.version, set at load."""
    with open(os.path.join(HERE, f"{inst}.descriptor.json")) as f:
        doc = json.load(f)
    assert D.check_document(doc) is None
    want = LF.build_descriptor(inst)
    doc["implementation"]["version"] = want["implementation"]["version"]
    assert doc == want
    assert doc["id"] == D.component_id(inst) and doc["implementation"]["lineage"] == "sq0-ref-impl"
    assert doc["trust_domain"] == "local" and doc["contracts"] == D.CONTRACTS_ENGINE
    for e in doc["operations"]:
        assert e["error_model"]["provenance"] == "claimed" and e["cost_model"]["provenance"] == "claimed"
        assert e["cost_model"]["kind"] == "upper"
        assert e["op"] in ("convert", "arith.add", "arith.mul", "linalg.matvec", "linalg.matmul", "linalg.solve")
    # a descriptor states nothing about the emulator's internals: 'seed' appears only as the replay class
    text = json.dumps(doc)
    assert text.count("seed") == text.count('"seed+version"')
    solve = next(e for e in doc["operations"] if e["op"] == "linalg.solve")
    assert solve["error_model"]["family"] == "unknown"
    assert solve["verification_hooks"] == ["factorization-export", "deterministic-reexecution"]
    fname = LF.INSTANCES[inst][0]
    conv = next(e for e in doc["operations"] if e["op"] == "convert")
    assert conv["error_model"]["params"] == {"u": F.FORMATS[fname].u, "eta": F.FORMATS[fname].eta,
                                             "subnormals": "gradual"}
    mv = next(e for e in doc["operations"] if e["op"] == "linalg.matvec")
    assert mv["error_model"]["params"]["u"] == 2.0 ** -24 and mv["outputs"][0]["reprs"] == ["f32"]


def test_loader_loads_every_instance():
    """Every manifest loads through eca.engines.loader (descriptor check,
    describe(), class binding); discovery over this directory registers all
    five with nothing refused."""
    for p in sorted(glob.glob(os.path.join(HERE, "*.plugin.json"))):
        h = loader.load_manifest(p)
        # the loader imports engine.py under its own module name, so compare by name
        assert type(h.instance).__name__ == "LowFloatEngine" and h.kind == "engine"
        assert h.descriptor["implementation"]["version"] == D.implementation_version()
        assert h.instance.fname == LF.INSTANCES[h.descriptor["name"]][0]
    reg = loader.discover([HERE], builtin=False, strict=True)
    assert sorted(h.descriptor["name"] for h in reg.engines.values()) == sorted(LF.INSTANCES)
    assert reg.refused == []


@pytest.mark.parametrize("inst", list(LF.INSTANCES))
def test_cost_models_evaluate(inst):
    """Every cost model evaluates under the normative BA64 rule to finite
    upper bounds usable for a reserve."""
    d = LF.build_descriptor(inst)
    for e in d["operations"]:
        sizes = D.op_sizes(e["op"], {"convert": [(64,)], "arith.add": [(64,), (64,)], "arith.mul": [(64,), (64,)],
                                     "linalg.matvec": [(32, 48), (48,)], "linalg.matmul": [(8, 9), (9, 10)],
                                     "linalg.solve": [(128, 128), (128,)]}[e["op"]])
        cb = D.cost_bound(e["cost_model"], sizes)
        assert cb["usable_for_reserve"] and all(math.isfinite(cb[r]) and cb[r] > 0
                                                for r in ("time_ns", "energy_j", "memory_bytes"))


# ================================================================ kernels --
def _all_values(fname):
    f = F.FORMATS[fname]
    b = np.arange(1 << f.nbits, dtype=np.uint64).astype(f.dtype)
    v = F.decode(b, fname)
    return v[~np.isnan(v)]


@pytest.mark.parametrize("fname", ["e4m3", "e5m2"])
@pytest.mark.parametrize("op", ["arith.add", "arith.mul"])
def test_arith_fp8_all_pairs(fname, op):
    """Every pair of FP8 values (65k pairs): the engine's result equals the
    exact rational RN-even of the exact sum/product (catches double rounding
    and overflow handling), equals ml_dtypes' native FP8 arithmetic bit for
    bit, and the ieee-rn local error bounds the exact error on every finite
    pair (catches a missing eta for products that underflow)."""
    v = _all_values(fname)
    v = v[np.isfinite(v)]
    A, B = np.meshgrid(v, v, indexing="ij")
    a, b = A.reshape(-1), B.reshape(-1)
    r, lam = LF.k_arith(op, a, b, fname)
    z = a + b if op == "arith.add" else a * b                      # exact in binary64 for FP8
    rnd = ExactRounder(fname)
    want = np.array([rnd(float(t)) for t in z])
    same = (r == want) | (np.isnan(r) & np.isnan(want))
    assert np.all(same) and np.array_equal(np.signbit(r[~np.isnan(r)]), np.signbit(want[~np.isnan(want)]))
    T = NATIVE[fname]
    with np.errstate(all="ignore"):
        nat = (a.astype(T) + b.astype(T)) if op == "arith.add" else (a.astype(T) * b.astype(T))
    assert np.array_equal(F.encode(r, fname), nat.view(np.uint8))
    fin = np.isfinite(lam)
    assert np.all(fin == np.isfinite(r) & (np.abs(z) < F.FORMATS[fname].overflow_threshold))
    for ri, zi, li in zip(r[fin], z[fin], lam[fin]):
        assert abs(Fraction(float(ri)) - Fraction(float(zi))) <= Fraction(float(li))


@pytest.mark.parametrize("fname", ["f16", "bf16", "f32"])
@pytest.mark.parametrize("op", ["arith.add", "arith.mul"])
def test_arith_wide_random(fname, op):
    """4000 random pairs per case, magnitudes spanning subnormals to overflow
    and exponent gaps of every size: equals the exact RN-even of the exact
    rational result (catches double rounding of a binary64 intermediate),
    equals native NumPy/ml_dtypes arithmetic, and the local error holds."""
    f = F.FORMATS[fname]
    rng = np.random.default_rng(len(fname) * 7 + len(op))
    lo, hi = math.log2(f.min_subnormal), math.log2(f.max_finite)
    a = grid_values(fname, rng, 4000, lo, hi)
    b = grid_values(fname, rng, 4000, lo, hi)
    b[:500] = grid_values(fname, rng, 500, -1, 1)              # near-1 partners for cancellations
    r, lam = LF.k_arith(op, a, b, fname)
    for ai, bi, ri, li in zip(a, b, r, lam):
        z = Fraction(float(ai)) + Fraction(float(bi)) if op == "arith.add" else Fraction(float(ai)) * Fraction(float(bi))
        w = exact_round(z, fname)
        assert ri == w or (math.isnan(ri) and math.isnan(w))
        if math.isfinite(li):
            assert abs(Fraction(float(ri)) - z) <= Fraction(float(li))
        else:
            assert not math.isfinite(ri) or abs(z) >= Fraction(f.overflow_threshold)
    T = NATIVE[fname]
    with np.errstate(all="ignore"):
        nat = (a.astype(T) + b.astype(T)) if op == "arith.add" else (a.astype(T) * b.astype(T))
    natf = nat.astype(np.float64)
    assert np.all((natf == r) | (np.isnan(natf) & np.isnan(r)))


@pytest.mark.parametrize("fname", FNAMES)
def test_convert_kernel(fname):
    """convert = formats.round_to, and R-CONVERT's local error with the
    saturation check: +inf exactly where |x| >= max + ulp/2 or the result is
    not finite (catches E4M3 saturation hidden behind a finite 448), and a
    true bound elsewhere; bit-identical to the vendored convert_local where
    the reference defines the format."""
    f = F.FORMATS[fname]
    rng = np.random.default_rng(3)
    x = np.exp2(rng.uniform(math.log2(f.min_subnormal) - 4, math.log2(f.max_finite) + 2, 3000))
    x = np.concatenate([x * rng.choice([-1, 1], x.size), [f.overflow_threshold, f.max_finite, 0.0, -0.0, np.nan, np.inf]])
    for sat in (False, True):
        r, lam = LF.k_convert(x, fname, sat)
        assert np.array_equal(r, F.round_to(x, fname, saturate=sat), equal_nan=True)
        with np.errstate(invalid="ignore"):
            inf_expected = ~np.isfinite(r) | ~(np.abs(x) < f.overflow_threshold)
        assert np.array_equal(np.isinf(lam), inf_expected)
        for xi, ri, li in zip(x[~inf_expected], r[~inf_expected], lam[~inf_expected]):
            assert abs(Fraction(float(ri)) - Fraction(float(xi))) <= Fraction(float(li))
    if fname in ("e4m3", "f16", "bf16", "f32"):
        rf = {"e4m3": REF.E4M3, **REF_FMT}[fname]
        r, lam = LF.k_convert(x[:300], fname)
        for xi, ri, li in zip(x[:300], r, lam):
            assert li == REF.convert_local(float(xi), float(ri), rf)


@pytest.mark.parametrize("fname", FNAMES)
def test_matvec_matmul_kernels_bound(fname):
    """binary32 accumulation of format values: the local error
    gamma_n|A||x| + n eta (1 + gamma_n) (u = 2^-24) bounds the exact error
    of every output element (exact rational reference), including bf16 data
    whose products underflow binary32 (needs the n eta tail) and data that
    overflows binary32 (lam = +inf); bit-identical to the vendored
    local_matvec(..., BINARY32)."""
    rng = np.random.default_rng(17)
    f = F.FORMATS[fname]
    lo, hi = max(math.log2(f.min_subnormal), -20), min(math.log2(f.max_finite) - 1, 20)
    cases = [(grid_values(fname, rng, 17 * 33, lo, hi).reshape(17, 33), grid_values(fname, rng, 33, lo, hi))]
    if fname == "bf16":
        cases.append((grid_values(fname, rng, 6 * 40, -76, -70).reshape(6, 40), grid_values(fname, rng, 40, -76, -70)))
        big = grid_values(fname, rng, 4 * 5, 126, 127).reshape(4, 5)
        cases.append((np.abs(big), np.abs(grid_values(fname, rng, 5, 126, 127))))
    for A, x in cases:
        y, lam = LF.k_matvec(A, x)
        assert y.dtype == np.float32
        for i in range(A.shape[0]):
            exact = sum(Fraction(float(a)) * Fraction(float(b)) for a, b in zip(A[i], x))
            if np.isfinite(lam[i]):
                assert abs(Fraction(float(y[i])) - exact) <= Fraction(float(lam[i]))
            else:
                assert not np.isfinite(y[i])
        ref = REF.local_matvec(A[:5].tolist(), x.tolist(), REF.BINARY32)
        fin = np.isfinite(y[:5])
        assert np.array_equal(lam[:5][fin], np.array(ref)[fin])
    A = grid_values(fname, rng, 9 * 13, lo, hi).reshape(9, 13)
    B = grid_values(fname, rng, 13 * 7, lo, hi).reshape(13, 7)
    C, lamC = LF.k_matmul(A, B)
    for j in range(7):
        y, lam = LF.k_matvec(A, B[:, j])
        assert np.array_equal(lamC[:, j], lam)
        for i in range(9):
            exact = sum(Fraction(float(a)) * Fraction(float(b)) for a, b in zip(A[i], B[:, j]))
            assert abs(Fraction(float(C[i, j])) - exact) <= Fraction(float(lamC[i, j]))


def test_grid_check_refuses_off_grid_fp8():
    """1.0625 is a binary16 value but not an E4M3 value: an FP8 engine must
    refuse it, because its error model assumes inputs on the E4M3 grid."""
    LF.check_grid("linalg.matvec", "A", np.array([1.0, 1.125]), "e4m3")
    with pytest.raises(LF.InputRefused):
        LF.check_grid("linalg.matvec", "A", np.array([1.0, 1.0625]), "e4m3")
    with pytest.raises(LF.InputRefused):
        LF.check_grid("arith.add", "a", np.array([np.inf]), "e4m3")      # no infinity in E4M3
    LF.check_grid("arith.add", "a", np.array([np.inf, np.nan]), "e5m2")
    with pytest.raises(LF.InputRefused):
        LF.check_grid("arith.add", "a", np.array([1.0 + 2 ** -3]), "e5m2")


# ======================================================================= LU --
def native_lu(A, T):
    """The same algorithm in a native NumPy / ml_dtypes dtype: each ufunc
    rounds its result to T (ml_dtypes and float16 compute in binary32 and
    round once, which is innocuous for these p)."""
    n = A.shape[0]
    LU = A.astype(T)
    perm = np.arange(n)
    with np.errstate(all="ignore"):
        for k in range(n - 1):
            p = k + int(np.argmax(np.abs(LU[k:, k]).astype(np.float64)))
            if p != k:
                LU[[k, p]] = LU[[p, k]]
                perm[[k, p]] = perm[[p, k]]
            l = (LU[k + 1:, k] / LU[k, k]).astype(T)
            LU[k + 1:, k] = l
            LU[k + 1:, k + 1:] = (LU[k + 1:, k + 1:] - np.multiply.outer(l, LU[k, k + 1:]).astype(T)).astype(T)
    return LU.astype(np.float64), perm


def native_solve(LU, perm, b, T):
    M = LU.astype(T)
    y = b.astype(T)[perm]
    n = y.size
    with np.errstate(all="ignore"):
        for j in range(n - 1):
            y[j + 1:] = (y[j + 1:] - (M[j + 1:, j] * y[j]).astype(T)).astype(T)
        for j in range(n - 1, -1, -1):
            y[j] = T(y[j] / M[j, j])
            if j:
                y[:j] = (y[:j] - (M[:j, j] * y[j]).astype(T)).astype(T)
    return y.astype(np.float64)


@pytest.mark.parametrize("fname", FNAMES)
def test_lu_bit_identical_to_native_arithmetic(fname):
    """The emulated LU and triangular solves give exactly the bits of the
    same algorithm run in the native dtype (NumPy float16, ml_dtypes
    bfloat16/float8, float32): every elementary operation really is rounded
    to the format once (catches a missing rounding, an FMA, a wrong pivot)."""
    rng = np.random.default_rng(23)
    n = 24
    scale = 4.0 if fname in ("e4m3", "e5m2") else 1.0
    A = F.round_to(rng.standard_normal((n, n)) * scale, fname)
    b = F.round_to(rng.standard_normal(n), fname)
    LU, perm, _ = LF.lu_factor(A, fname)
    LU2, perm2 = native_lu(A, NATIVE[fname])
    assert np.array_equal(perm, perm2)
    assert np.array_equal(LU, LU2, equal_nan=True)
    x = LF.lu_solve(LU, perm, b, fname)
    assert np.array_equal(x, native_solve(LU, perm, b, NATIVE[fname]), equal_nan=True)


def test_lu_f32_native_equals_emulated():
    """binary32 runs natively; emulating binary32 rounding in binary64 gives
    the same bits (double rounding innocuous for p = 24, 53 >= 2p + 2)."""
    rng = np.random.default_rng(29)
    A = F.round_to(rng.standard_normal((40, 40)), "f32")
    b = F.round_to(rng.standard_normal(40), "f32")
    LU1, p1, _ = LF.lu_factor(A, "f32", native=True)
    LU2, p2, _ = LF.lu_factor(A, "f32", native=False)
    assert np.array_equal(p1, p2) and np.array_equal(LU1, LU2)
    assert np.array_equal(LF.lu_solve(LU1, p1, b, "f32", native=True), LF.lu_solve(LU2, p2, b, "f32", native=False))


def _backward_check(fname, A, b):
    """Higham, ASNA 2nd ed. Thm 9.4 [unverified: recalled, not re-read this
    session]: the computed solution satisfies (A + dA) x = b with
    |dA| <= gamma_3n |L||U| (no underflow/overflow). So |P(b - A x)| <=
    gamma_3n |L||U||x| componentwise, with the residual exact (Fractions)."""
    n = A.shape[0]
    LU, perm, info = LF.lu_factor(A, fname)
    x = LF.lu_solve(LU, perm, b, fname)
    L = np.tril(LU, -1) + np.eye(n)
    U = np.triu(LU)
    g = ba64.gamma_up(3 * n, F.FORMATS[fname].u)
    t = ba64.matvec_up(np.abs(U), np.abs(x))
    bound = ba64.mul_up(g, ba64.matvec_up(np.abs(L), t))
    Fx = [Fraction(float(v)) for v in x]
    r = [Fraction(float(b[i])) - sum(Fraction(float(a)) * xv for a, xv in zip(A[i], Fx)) for i in range(n)]
    pr = [r[i] for i in perm]
    ok = all(abs(pr[i]) <= Fraction(float(bound[i])) for i in range(n))
    rn = max(abs(v) for v in r)
    eta = float(rn) / (np.max(np.sum(np.abs(A), axis=1)) * np.max(np.abs(x)) + np.max(np.abs(b)))
    return ok, eta


@pytest.mark.parametrize("fname", ["f16", "bf16", "f32"])
def test_solve_backward_error_order_of_u(fname):
    """Expected accuracy order: on 10 random matrices (n = 32) the residual
    satisfies the rigorous componentwise LU backward-error bound (a single
    violation is an arithmetic bug), and the normwise backward error is not
    implausibly small (>= u * 2^-20: catches 'forgot to round', which would
    give binary64-level residuals). Sample: 10 matrices, deterministic
    seeds; the bound is a theorem, so one counterexample suffices."""
    u = F.FORMATS[fname].u
    rng = np.random.default_rng(31)
    etas = []
    for _ in range(10):
        A = F.round_to(rng.standard_normal((32, 32)), fname)
        b = F.round_to(rng.standard_normal(32), fname)
        ok, eta = _backward_check(fname, A, b)
        assert ok
        assert eta >= u * 2.0 ** -20
        etas.append(eta)
    assert max(etas) <= ba64.gamma_up(3 * 32, u) * 32       # gross check of the order


# ============================================================ engine level --
def _exact_carried(v: np.ndarray, fname: str) -> Value:
    f = F.FORMATS[fname]
    data = F.to_carrier(v, fname)
    return Value(Repr(f.carrier, data.shape), data, Bound.exact(), Prov("program-input"))


@NEEDS_DIGEST
@pytest.mark.parametrize("inst", list(LF.INSTANCES))
def test_execute_provenance_bounds_usage(inst):
    """Every output: PROV origin engine-output, producer = engine id, op =
    op name, INPUTS = input digests; derivation 'claimed' (the descriptor's
    cap); the declared output etype; the local error holds end to end with
    exact inputs; usage energy within the cost model's PROXY bound."""
    eng = engines()[inst]
    fname = eng.fname
    rng = np.random.default_rng(41)
    x = f64_value(rng.standard_normal((6, 5)) * 3)
    a = _exact_carried(F.round_to(rng.standard_normal((6, 5)), fname), fname)
    b = _exact_carried(F.round_to(rng.standard_normal((6, 5)), fname), fname)
    A = _exact_carried(F.round_to(rng.standard_normal((6, 5)), fname), fname)
    v = _exact_carried(F.round_to(rng.standard_normal(5), fname), fname)
    B = _exact_carried(F.round_to(rng.standard_normal((5, 4)), fname), fname)
    S = f64_value(rng.standard_normal((5, 5)) + 5 * np.eye(5))
    rhs = f64_value(rng.standard_normal(5))
    calls = [Call("convert", [x], {"bound_gran": "element"}), Call("arith.add", [a, b], {"bound_gran": "element"}),
             Call("arith.mul", [a, b], {"bound_gran": "element"}), Call("linalg.matvec", [A, v], {"bound_gran": "element"}),
             Call("linalg.matmul", [A, B], {"bound_gran": "element"}), Call("linalg.solve", [S, rhs])]
    for c in calls:
        res = eng.execute(c)
        (out,) = res.outputs
        entry = eng.op_entry(c.op)
        assert out.prov.origin == "engine-output" and out.prov.producer == eng.id and out.prov.op == c.op
        assert out.prov.inputs == tuple(i.digest() for i in c.inputs)
        assert out.repr.etype in entry["outputs"][0]["reprs"]
        sizes = D.op_sizes(c.op, [i.repr.dims for i in c.inputs])
        cb = D.cost_bound(entry["cost_model"], sizes)
        assert 0 < res.usage.energy_proxy_j <= cb["energy_j"]
        if c.op == "linalg.solve":
            assert out.bound.kind == "unknown"
            continue
        assert out.bound.kind == "abs" and out.bound.derivation == "claimed" and out.bound.gran == "element"
        y = out.denote().reshape(-1)
        ins = [i.denote() for i in c.inputs]
        if c.op == "convert":
            exact = [Fraction(float(t)) for t in ins[0].reshape(-1)]
        elif c.op in ("arith.add", "arith.mul"):
            exact = [Fraction(float(p)) + Fraction(float(q)) if c.op == "arith.add" else Fraction(float(p)) * Fraction(float(q))
                     for p, q in zip(ins[0].reshape(-1), ins[1].reshape(-1))]
        elif c.op == "linalg.matvec":
            exact = [sum(Fraction(float(p)) * Fraction(float(q)) for p, q in zip(row, ins[1])) for row in ins[0]]
        else:
            exact = [sum(Fraction(float(p)) * Fraction(float(q)) for p, q in zip(ins[0][i], ins[1][:, j]))
                     for i in range(ins[0].shape[0]) for j in range(ins[1].shape[1])]
        for yi, ei, bi in zip(y, exact, out.bound.eps):
            if math.isfinite(bi):
                assert abs(Fraction(float(yi)) - ei) <= Fraction(float(bi))


@NEEDS_DIGEST
def test_execute_refusals():
    """Wrong etype, off-grid FP8 values, a non-square solve: refused, never
    computed on (a coordinator must not get a result the error model does
    not cover)."""
    e4 = engines()["fp8-e4m3"]
    off = Value(Repr("f16", (2,)), np.array([1.0, 1.0625], dtype=np.float16), Bound.exact(), Prov("program-input"))
    on = Value(Repr("f16", (2,)), np.array([1.0, 1.125], dtype=np.float16), Bound.exact(), Prov("program-input"))
    with pytest.raises(refused(e4), match="not a e4m3 value"):
        e4.execute(Call("arith.add", [off, on]))
    with pytest.raises(refused(e4), match="must be one of"):
        e4.execute(Call("arith.add", [f64_value([1.0, 2.0]), on]))
    with pytest.raises(refused(e4), match="square"):
        e4.execute(Call("linalg.solve", [f64_value(np.ones((2, 3))), f64_value(np.ones(2))]))
    with pytest.raises(refused(e4), match="does not implement"):
        e4.execute(Call("x-sq0.unknown", [on]))


@NEEDS_DIGEST
@pytest.mark.parametrize("inst", ["fp16", "bf16", "fp32"])
def test_solve_cache_reused(inst):
    """A repeated A reuses the cached factorization: identical output bits,
    usage.detail cache 'hit', and less time than any cache miss (n = 128;
    misses cost O(n^3) rounding emulation, hits O(n^2)). Three distinct
    matrices, so the comparison is max(hit) < min(miss), not one pair."""
    eng = engines()[inst]
    rng = np.random.default_rng(53)
    miss_t, hit_t = [], []
    for _ in range(3):
        A = f64_value(rng.standard_normal((128, 128)))
        b = f64_value(rng.standard_normal(128))
        r1 = eng.execute(Call("linalg.solve", [A, b]))
        r2 = eng.execute(Call("linalg.solve", [A, b]))
        assert r1.usage.detail["cache"] == "miss" and r2.usage.detail["cache"] == "hit"
        assert np.array_equal(r1.outputs[0].data, r2.outputs[0].data)
        assert r2.outputs[0].digest() == r1.outputs[0].digest()
        miss_t.append(r1.usage.wall_ns)
        hit_t.append(r2.usage.wall_ns)
    assert max(hit_t) < min(miss_t), (miss_t, hit_t)


@NEEDS_DIGEST
def test_solve_cache_lru_eviction():
    """The cache is bounded (cache_entries): the oldest factorization is
    evicted and recomputed, with the same result."""
    h = loader.load_manifest(os.path.join(HERE, "fp16.plugin.json"), {"cache_entries": 2})
    eng = h.instance
    rng = np.random.default_rng(59)
    As = [f64_value(rng.standard_normal((8, 8))) for _ in range(3)]
    b = f64_value(rng.standard_normal(8))
    first = [eng.execute(Call("linalg.solve", [A, b])).outputs[0].data for A in As]
    r = eng.execute(Call("linalg.solve", [As[0], b]))
    assert r.usage.detail["cache"] == "miss" and np.array_equal(r.outputs[0].data, first[0])
    assert eng.execute(Call("linalg.solve", [As[2], b])).usage.detail["cache"] == "hit"


@NEEDS_DIGEST
@pytest.mark.parametrize("inst", list(LF.INSTANCES))
def test_solve_export_factors(inst):
    """factorization-export: outputs x, L, U, perm; L unit lower and U upper
    triangular on the format's grid; perm a permutation; L U = P A + dA with
    |dA| <= gamma_n |L||U| (Higham ASNA Thm 9.3 [unverified: recalled]),
    checked exactly; the factors carry bound unknown."""
    eng = engines()[inst]
    fname = eng.fname
    rng = np.random.default_rng(61)
    n = 6 if fname == "e5m2" else 12           # the theorem needs n u < 1 (E5M2: u = 1/8)
    scale = 4.0 if fname in ("e4m3", "e5m2") else 1.0
    A = f64_value(F.round_to(rng.standard_normal((n, n)) * scale, fname))
    b = f64_value(F.round_to(rng.standard_normal(n), fname))
    res = eng.execute(Call("linalg.solve", [A, b], {"export_factors": True}))
    x, L, U, P = res.outputs
    assert [o.prov.op for o in res.outputs] == ["linalg.solve"] * 4
    assert all(o.bound.kind == "unknown" for o in res.outputs)
    Lf, Uf, perm = L.denote(), U.denote(), P.data.astype(int)
    assert sorted(perm) == list(range(n)) and P.repr.etype == "i32"
    assert np.all(np.triu(Lf, 1) == 0) and np.all(np.diag(Lf) == 1) and np.all(np.tril(Uf, -1) == 0)
    assert np.all(F.on_grid(Lf, fname)) and np.all(F.on_grid(Uf, fname))
    g = Fraction(ba64.gamma_up(n, F.FORMATS[fname].u))
    Ab = A.data[perm]
    for i in range(n):
        for j in range(n):
            terms = [(Fraction(float(Lf[i, k])), Fraction(float(Uf[k, j]))) for k in range(n)]
            lu = sum(p * q for p, q in terms)
            alu = sum(abs(p) * abs(q) for p, q in terms)
            assert abs(lu - Fraction(float(Ab[i, j]))) <= g * alu
    # the exported factors reproduce the engine's solution through the same solve
    assert np.array_equal(LF.lu_solve(np.tril(Lf, -1) + Uf, perm, b.data, fname), x.denote())


@NEEDS_DIGEST
@NEEDS_NONEXACT
def test_chain_convert_then_add_bound_holds():
    """End to end with non-exact inputs: x (exact f64) -> convert (abs
    bound) -> add(y, y): R-ADD's propagated bound contains 2x exactly."""
    for inst in ("fp8-e4m3", "bf16", "fp16"):
        eng = engines()[inst]
        rng = np.random.default_rng(67)
        xv = rng.standard_normal(50) * 10
        y = eng.execute(Call("convert", [f64_value(xv)], {"bound_gran": "element"})).outputs[0]
        z = eng.execute(Call("arith.add", [y, y], {"bound_gran": "element"})).outputs[0]
        assert z.bound.kind == "abs"
        for zi, xi, bi in zip(z.denote(), xv, z.bound.eps):
            if math.isfinite(bi):
                assert abs(Fraction(float(zi)) - 2 * Fraction(float(xi))) <= Fraction(float(bi))


@pytest.mark.slow
def test_solve_timing_report(request):
    """Times of linalg.solve (cache miss: factorization + solve; cache hit:
    triangular solves only) for n = 128 and 256 per format, median of 3 runs
    per cell, OPENBLAS_NUM_THREADS as set by the caller. Prototype limit:
    Python/NumPy emulation times, not engine times. Run with -m slow."""
    if not _slow_selected(request):
        pytest.skip("timing report: run with -m slow")
    rng = np.random.default_rng(71)
    rows = []
    for fname in FNAMES:
        for n in (128, 256):
            A = F.round_to(rng.standard_normal((n, n)), fname)
            b = F.round_to(rng.standard_normal(n), fname)
            tf, ts = [], []
            for _ in range(3):
                t0 = time.perf_counter()
                LU, perm, _ = LF.lu_factor(A, fname)
                t1 = time.perf_counter()
                LF.lu_solve(LU, perm, b, fname)
                t2 = time.perf_counter()
                tf.append(t1 - t0)
                ts.append(t2 - t1)
            rows.append((fname, n, sorted(tf)[1], sorted(ts)[1]))
    print("\nsolve timing (median of 3, s): format n factor solve")
    for r in rows:
        print(f"  {r[0]:5s} {r[1]:4d} {r[2]:.4f} {r[3]:.4f}")
    assert all(r[2] < 30 for r in rows)


@pytest.mark.parametrize("inst", ["fp16", "bf16", "fp32"])
def test_solve_scales_before_demotion_and_returns_f64_on_request(inst):
    """A refinement residual of size ~1e-10 must not underflow in the format,
    and params {'out': 'f64'} must return the scaled solution exactly.
    Catches: demotion without scaling (the correction becomes 0 in fp16) and
    a carried output that underflows. The result must equal the bare
    kernel's scaled solve (experiments/hybrid/kernel.py) bit for bit."""
    import math as _m
    eng = engines()[inst]
    fname = eng.fname
    rng = np.random.default_rng(7)
    n = 16
    A = rng.standard_normal((n, n)) + n * np.eye(n)
    r = rng.standard_normal(n) * 1e-10
    res = eng.execute(Call("linalg.solve", [f64_value(A), f64_value(r)], {"out": "f64"}))
    d = res.outputs[0]
    assert d.repr.etype == "f64"
    x = d.denote()
    assert np.all(x != 0) and np.linalg.norm(A @ x - r) / np.linalg.norm(r) < 0.1
    sA = LF.pow2_scale(A)
    sr = LF.pow2_scale(r)
    assert sA == _m.ldexp(1.0, _m.frexp(float(np.max(np.abs(A))))[1])
    LU, perm, _ = LF.lu_factor(F.round_to(A / sA, fname), fname)
    want = LF.lu_solve(LU, perm, F.round_to(r / sr, fname), fname) * (sr / sA)
    assert np.array_equal(x, want)
