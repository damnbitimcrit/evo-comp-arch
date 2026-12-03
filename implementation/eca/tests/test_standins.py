"""STAND-IN verifier `STANDIN-recompute` (standins/standin-recompute):
method exact-recompute for arith.add, arith.mul, linalg.matvec,
linalg.matmul and convert.

Oracle: exact rational arithmetic (fractions.Fraction) and BA64's const_up
(the least binary64 >= a rational), both independent of the verifier's
integer-and-exponent arithmetic. Candidates come from the digital64 engine
(and, for coverage of other representations, the lowfloat and lowint
engines), loaded through the real loader."""
from __future__ import annotations

import glob
import json
import os
import sys
from fractions import Fraction

import numpy as np
import pytest

from eca.boundary import VerifierSession
from eca.contracts import descriptors as D
from eca.core import ba64
from eca.core.value import Affine, Bound, Prov, Repr, Value, f64_value
from eca.engines import loader
from eca.engines.api import Call
from eca.verifiers.api import CheckRequest
from eca.verifiers.independence import GOVERNANCE_DEFAULT, derive, derive_profile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SDIR = os.path.join(ROOT, "standins", "standin-recompute")
MANIFEST = os.path.join(SDIR, "standin-recompute.plugin.json")
D64 = os.path.join(ROOT, "eca", "emulators", "digital64", "digital64.plugin.json")
OPS = ("arith.add", "arith.mul", "linalg.matvec", "linalg.matmul", "convert")
M = "exact-recompute"


@pytest.fixture(scope="module")
def vh():
    return loader.load_manifest(MANIFEST)


@pytest.fixture(scope="module")
def ver(vh):
    return vh.instance


@pytest.fixture(scope="module")
def mod(ver):
    """The verifier module as the loader executed it."""
    return sys.modules[type(ver).__module__]


@pytest.fixture(scope="module")
def dh():
    return loader.load_manifest(D64)


@pytest.fixture(scope="module")
def eng(dh):
    return dh.instance


def slow_selected(request) -> bool:
    expr = request.config.getoption("markexpr") or ""
    return ("slow" in expr and "not slow" not in expr) or os.environ.get("ECA_RUN_SLOW") == "1"


def rnd(rng, shape, lo=-20, hi=20, zeros=0.0):
    x = rng.choice([-1.0, 1.0], shape) * rng.uniform(1.0, 2.0, shape) * np.exp2(rng.integers(lo, hi, shape))
    if zeros:
        x = np.where(rng.random(shape) < zeros, 0.0, x)
    return x


def exact_values(v: Value) -> list:
    """val(v) element by element as Fractions, computed independently of the
    verifier: Fraction(float) of the widened storage, AFFINE as Fraction(scale) * q.
    None for a non-finite element (no real value)."""
    a = v.repr.affine
    if a is None:
        return [Fraction(float(x)) if np.isfinite(x) else None for x in v.denote().reshape(-1)]
    from eca.core.value import granule_index
    g = granule_index(a.gran, v.repr.dims, a.block)
    q = np.asarray(v.data).reshape(-1).tolist()
    return [Fraction(float(a.scales[gi])) * int(qi) for gi, qi in zip(g, q)]


def holds_exactly(eps, cand: Value, ref: list) -> None:
    """eps_i == RU(|val(y)_i - ref_i|) for finite candidate elements, +inf otherwise."""
    for i, (g, f) in enumerate(zip(exact_values(cand), ref)):
        if g is None:
            assert eps[i] == np.inf, i
        else:
            assert float(eps[i]) == ba64.const_up(abs(g - f)), (i, float(eps[i]), float(abs(g - f)))


def holds(eps, cand: Value, ref: list) -> None:
    """|val(y)_i - ref_i| <= eps_i (soundness only)."""
    for i, (g, f) in enumerate(zip(exact_values(cand), ref)):
        if g is None:
            assert eps[i] == np.inf, i
        else:
            assert abs(g - f) <= Fraction(float(eps[i])), (i, float(eps[i]), float(abs(g - f)))


def exact_result(op: str, inputs: list[Value]) -> list:
    xs = [exact_values(v) for v in inputs]
    if op == "arith.add":
        return [p + q for p, q in zip(*xs)]
    if op == "arith.mul":
        return [p * q for p, q in zip(*xs)]
    if op == "convert":
        return xs[0]
    if op == "linalg.matvec":
        m, n = inputs[0].repr.dims
        return [sum(xs[0][i * n + j] * xs[1][j] for j in range(n)) for i in range(m)]
    m, k = inputs[0].repr.dims
    n = inputs[1].repr.dims[1]
    return [sum(xs[0][i * k + t] * xs[1][t * n + j] for t in range(k)) for i in range(m) for j in range(n)]


def check(ver, op, cand, inputs):
    return ver.check(CheckRequest(op, cand, list(inputs), M))


def corrupt(v: Value, i: int, delta: float) -> Value:
    d = np.array(v.data, copy=True)
    d.reshape(-1)[i] += delta
    return Value(v.repr, d, v.bound, v.prov)


def cases(eng, rng, lo=-12, hi=12):
    """(op, inputs, params) with candidates from the digital64 engine."""
    a, b = f64_value(rnd(rng, 9, lo, hi, 0.1)), f64_value(rnd(rng, 9, lo, hi, 0.1))
    A, x = f64_value(rnd(rng, (6, 11), lo, hi, 0.1)), f64_value(rnd(rng, 11, lo, hi))
    B = f64_value(rnd(rng, (11, 4), lo, hi))
    return [("arith.add", [a, b], {}), ("arith.mul", [a, b], {}), ("linalg.matvec", [A, x], {}),
            ("linalg.matmul", [A, B], {}), ("convert", [a], {"to": "f16"}), ("convert", [a], {"to": "bf16"}),
            ("convert", [a], {"to": "f32"})]


# ============================================================ descriptor --
def test_descriptor_valid_and_matches_generator():
    """descriptor.json passes the vendored eca.verifier draft.1 check and
    equals build_descriptor(); exactly the five stand-in checks, method
    exact-recompute, statement forward/abs/max/element, needs inputs only,
    'upper' cost models; no linalg.solve check (exp-framework's verifier
    covers it). Catches: a hand-edited descriptor, a solve check sneaking in."""
    with open(os.path.join(SDIR, "descriptor.json")) as f:
        doc = json.load(f)
    assert D.check_document(doc) is None
    spec = __import__("importlib.util").util.spec_from_file_location("_standin_gen", os.path.join(SDIR, "verifier.py"))
    m = __import__("importlib.util").util.module_from_spec(spec)
    spec.loader.exec_module(m)
    want = m.build_descriptor()
    doc["implementation"]["version"] = want["implementation"]["version"]
    assert doc == want
    assert doc["contract"] == "eca.verifier" and doc["version"] == D.VERIFIER_VERSION
    assert doc["id"] == D.component_id("standin-recompute") and doc["name"] == "STANDIN-recompute"
    assert doc["implementation"]["lineage"] == "sq0-ref-impl" and doc["trust_domain"] == "local"
    assert [c["op"] for c in doc["checks"]] == list(OPS)
    for c in doc["checks"]:
        assert c["method"] == M and c["needs"] == ["inputs"] and c["derivation"] == "certified"
        assert c["certifies"] == {"sense": "forward", "kind": "abs", "norm": "max", "gran": "element"}
        assert c["cost_model"]["kind"] == "upper" and c["cost_model"]["provenance"] == "claimed"
        cb = D.cost_bound(c["cost_model"], {"m": 3, "k": 4, "n": 5})
        assert cb["usable_for_reserve"] and cb["time_ns"] > 0


def test_loads_as_a_verifier_plugin(vh):
    """Loads through eca.engines.loader as kind 'verifier'; discover() finds
    it only when its directory is asked for (stand-ins are opt-in). Catches:
    a stand-in registered by default."""
    assert vh.kind == "verifier" and vh.id == D.component_id("standin-recompute")
    assert vh.id not in loader.discover().verifiers
    reg = loader.discover([os.path.join(ROOT, "standins")])
    assert vh.id in reg.verifiers
    for op in OPS:
        assert vh.id in [h.id for h in reg.verifiers_for(op)]
    assert not reg.verifiers_for("linalg.solve") or vh.id not in [h.id for h in reg.verifiers_for("linalg.solve")]


# ============================================================ exact numbers --
def test_ru_is_the_least_binary64_above(mod):
    """ru(N, E) = RU(N * 2^E), checked against BA64's const_up on random and
    edge cases: exact values, subnormals, the smallest subnormal, rounding
    across a binade, overflow. Catches: an off-by-one ulp in either
    direction (an unsound or a needlessly loose bound)."""
    rng = np.random.default_rng(1)
    cases_ = [(0, 0), (1, -1074), (1, -1075), (3, -1076), (1, -2000), ((1 << 53) - 1, 970), ((1 << 53) + 1, 970),
              (1, 1024), ((1 << 54) - 1, 970), ((1 << 60) + 1, -1100), (5, 0), ((1 << 53) + 1, -1)]
    for _ in range(3000):
        N = int(rng.integers(1, 2 ** 62)) >> int(rng.integers(0, 60))
        N = N * (1 << int(rng.integers(0, 80))) + int(rng.integers(0, 3))
        cases_.append((N, int(rng.integers(-1250, 1000))))
    for N, E in cases_:
        want = ba64.const_up(Fraction(N) * Fraction(2) ** E)
        got = mod.ru(N, E)
        assert got == want, (N, E, got, want)


def test_exact_parts_denote_exactly(mod):
    """exact_parts gives M * 2^E == val(v) for every representation the
    waist carries: f64 (subnormals, zeros, signed zero), f32, f16, bf16,
    integers up to u64, trit5, AFFINE i8 with block scales; non-finite
    elements are flagged. Catches: a lossy decomposition (the whole check
    rests on it)."""
    rng = np.random.default_rng(2)
    vals = [f64_value(np.concatenate([rnd(rng, 30, -1074, 1000), [0.0, -0.0, 5e-324, -2.0 ** -1022, np.inf, np.nan]]),
                      bound=Bound("abs", gran="element", eps=np.r_[np.zeros(34), np.inf, np.inf])),
            Value(Repr("f32", (5,)), rnd(rng, 5, -140, 120).astype(np.float32), Bound.exact(), Prov("program-input")),
            Value(Repr("f16", (5,)), rnd(rng, 5, -24, 15).astype(np.float16), Bound.exact(), Prov("program-input")),
            Value(Repr("bf16", (3,)), np.array([0x3F80, 0xC0A1, 0x0001], dtype=np.uint16), Bound.exact(),
                  Prov("program-input")),
            Value(Repr("u64", (2,)), np.array([2 ** 64 - 1, 7], dtype=np.uint64), Bound.exact(), Prov("program-input")),
            Value(Repr("i64", (2,)), np.array([-(2 ** 63), 2 ** 62 + 1], dtype=np.int64), Bound.exact(),
                  Prov("program-input")),
            Value(Repr("trit5", (4,)), np.array([-1, 0, 1, 1], dtype=np.int8), Bound.exact(), Prov("program-input")),
            Value(Repr("i8", (2, 4), Affine("f32", "block", (1, 4), np.array([0.375, 3.0517578125e-05]))),
                  np.array([[-127, 3, 0, 9], [127, -1, 5, 2]], dtype=np.int8), Bound.exact(), Prov("program-input"))]
    for v in vals:
        Mv, Ev, fin = mod.exact_parts(v)
        if v.repr.etype in ("u64", "i64"):
            want = [Fraction(int(q)) for q in v.data]
        else:
            want = exact_values(v)
        for i, (mm, ee, ok) in enumerate(zip(Mv.reshape(-1), Ev.reshape(-1), fin.reshape(-1))):
            if not ok:
                assert want[i] is None
                continue
            assert Fraction(int(mm)) * Fraction(2) ** int(ee) == want[i], (v.repr.etype, i)


# ========================================================== verdicts --
def test_certifies_a_correct_matvec(ver, eng):
    """A correct digital64 matvec on exact inputs passes: the established
    bound is certified, element-wise, and implies the engine's claimed
    gamma_n |A||x| bound. Catches: an enclosure looser than the engine's own
    model (false alarms on correct results)."""
    rng = np.random.default_rng(3)
    for m, n, spread in ((1, 1, 5), (7, 3, 5), (20, 50, 30), (64, 64, 2), (5, 200, 300)):
        A, x = f64_value(rnd(rng, (m, n), -spread, spread)), f64_value(rnd(rng, n, -spread, spread))
        for gran in ("tensor", "element"):
            y = eng.execute(Call("linalg.matvec", [A, x], {"bound_gran": gran})).outputs[0]
            r = check(ver, "linalg.matvec", y, [A, x])
            assert r.verdict == "pass", (m, n, gran, r.detail)
            b = r.established.bound
            assert (b.kind, b.sense, b.gran, b.norm, b.derivation) == ("abs", "forward", "element", "max", "certified")
            assert r.detail["path"] == "exact"
    # all-positive data: the case where a directed-rounding enclosure alone is too loose
    A, x = f64_value(rng.uniform(1, 2, (8, 400))), f64_value(rng.uniform(1, 2, 400))
    y = eng.execute(Call("linalg.matvec", [A, x])).outputs[0]
    assert check(ver, "linalg.matvec", y, [A, x]).verdict == "pass"


def test_fails_a_matvec_with_one_corrupted_element(ver, eng):
    """One element moved outside the engine's claimed (small) bound fails;
    the established bound pins the corruption to that element; a change
    inside the claim still passes (the verifier checks the claim, not bit
    identity). Catches: a verifier that restates the claim, or one that only
    looks at the norm of the whole output."""
    rng = np.random.default_rng(4)
    A, x = f64_value(rnd(rng, (12, 30), -3, 3)), f64_value(rnd(rng, 30, -3, 3))
    y = eng.execute(Call("linalg.matvec", [A, x])).outputs[0]
    claim = float(y.bound.eps[0])
    i = 5
    for delta in (4 * claim, -1e-3, 1.0, float(y.data[i]) * 2.0 ** -20):
        bad = corrupt(y, i, delta)
        r = check(ver, "linalg.matvec", bad, [A, x])
        assert r.verdict == "fail", delta
        eps = r.established.bound.eps
        actual = abs(Fraction(float(bad.data[i])) - exact_result("linalg.matvec", [A, x])[i])
        assert Fraction(float(eps[i])) >= actual > Fraction(claim)
        assert np.all(np.delete(eps, i) <= claim)                     # the other elements are fine
    ok = corrupt(y, i, float(np.spacing(y.data[i])))                  # one ulp: inside the claim
    assert check(ver, "linalg.matvec", ok, [A, x]).verdict == "pass"


def test_established_bound_holds_and_is_tight(ver, mod, eng):
    """For every op, on correct and corrupted candidates from random inputs
    (wide magnitude ranges, subnormals, zeros): the established element
    bound is exactly RU(|y_i - f(x)_i|), computed here with Fractions and
    const_up. So it always holds (soundness) and is never more than one
    rounding above the truth. Catches: any error in the integer arithmetic,
    the exponent alignment, signs, or the column order of matmul."""
    rng = np.random.default_rng(5)
    for lo, hi in ((-12, 12), (-1074, -1000), (-600, 600)):
        for op, ins, params in cases(eng, rng, lo, hi):
            y = eng.execute(Call(op, ins, params)).outputs[0]
            ref = exact_result(op, ins)
            if y.repr.etype == "bf16":              # bit patterns: flip the last bit of a finite element
                d = np.array(y.data, copy=True)
                j = int(np.flatnonzero(np.isfinite(y.denote()))[0])
                d[j] ^= np.uint16(1)
                bad = Value(y.repr, d, y.bound, y.prov)
            else:
                bad = corrupt(y, 0, float(rng.standard_normal()) * 2.0 ** max(lo, -1074))
            for cand in (y, bad):
                r = check(ver, op, cand, ins)
                holds_exactly(r.established.bound.eps, cand, ref)


@pytest.mark.parametrize("bkind", ["abs-element", "abs-tensor", "rel-element", "claimed-exact-mix"])
def test_end_to_end_bound_holds_for_bounded_inputs(ver, eng, bkind):
    """Inputs with their own bounds: the established bound (the certified
    local enclosure composed by compose.propagate) holds against the exact
    result on reference inputs at the corners and inside the input bounds,
    and its derivation is the inputs' (claimed). Catches: an established
    bound that ignores the inputs' errors, or one that claims 'certified'
    on claimed inputs."""
    rng = np.random.default_rng(abs(hash(bkind)) % 2 ** 32)

    def bounded(x):
        n = x.size
        if bkind == "abs-element":
            return f64_value(x, bound=Bound("abs", gran="element", eps=np.abs(x).reshape(-1) * rng.uniform(0, 1e-4, n)))
        if bkind == "abs-tensor":
            return f64_value(x, bound=Bound("abs", gran="tensor", eps=[float(np.abs(x).max()) * 1e-5]))
        if bkind == "rel-element":
            return f64_value(x, bound=Bound("rel", gran="element", eps=rng.uniform(0, 1e-4, n)))
        return f64_value(x) if rng.random() < 0.5 else f64_value(x, bound=Bound("abs", eps=[1e-6]))

    def refs(v, how):
        x = exact_values(v)
        b = v.bound
        if b.kind == "exact":
            return x
        eps = [Fraction(float(e)) for e in (b.eps if b.gran == "element" else np.repeat(b.eps, len(x)))]
        if b.kind == "rel":
            return [xi / (1 - e) if (how == "hi" or (how == "mix" and rng.random() < .5)) else xi / (1 + e)
                    for xi, e in zip(x, eps)]
        t = {"lo": -1, "hi": 1}
        return [xi + (Fraction(t[how]) if how in t else Fraction(int(rng.integers(-99, 100)), 100)) * e
                for xi, e in zip(x, eps)]

    for op, ins, params in cases(eng, rng, -6, 6):
        bins = [bounded(v.denote()) for v in ins]
        y = eng.execute(Call(op, bins, params)).outputs[0]
        r = check(ver, op, y, bins)
        b = r.established.bound
        any_claimed = any(v.bound.kind != "exact" for v in bins)
        assert b.kind == "abs" and b.derivation == ("claimed" if any_claimed else "certified")
        for how in ("lo", "hi", "mix", "mix"):
            ref = exact_result_from(op, [refs(v, how) for v in bins], bins)
            for i, (g, f) in enumerate(zip(exact_values(y), ref)):
                assert abs(g - f) <= Fraction(float(b.eps[i])), (op, bkind, how, i)


def exact_result_from(op, xs, ins):
    if op == "arith.add":
        return [p + q for p, q in zip(*xs)]
    if op == "arith.mul":
        return [p * q for p, q in zip(*xs)]
    if op == "convert":
        return xs[0]
    if op == "linalg.matvec":
        m, n = ins[0].repr.dims
        return [sum(xs[0][i * n + j] * xs[1][j] for j in range(n)) for i in range(m)]
    m, k = ins[0].repr.dims
    n = ins[1].repr.dims[1]
    return [sum(xs[0][i * k + t] * xs[1][t * n + j] for t in range(k)) for i in range(m) for j in range(n)]


def test_never_uses_the_candidates_claim(ver, eng):
    """The established bound is the same whatever the candidate claims (a
    tiny claim, a huge one, unknown); only the verdict changes. Catches: a
    'verifier' that restates or reuses the producer's bound (eca.verifier 1)."""
    rng = np.random.default_rng(6)
    A, B = f64_value(rnd(rng, (5, 8), -4, 4)), f64_value(rnd(rng, (8, 3), -4, 4))
    y = eng.execute(Call("linalg.matmul", [A, B])).outputs[0]
    outs = []
    for claim in (Bound("abs", eps=[0.0]), Bound("abs", eps=[1e300]), Bound.unknown(), y.bound):
        r = check(ver, "linalg.matmul", Value(y.repr, y.data, claim, y.prov), [A, B])
        outs.append((r.established.bound.eps.tobytes(), r.verdict))
    assert len({o[0] for o in outs}) == 1
    assert [o[1] for o in outs] == ["fail", "pass", "pass", "pass"]


def test_unknown_input_bound_gives_unknown(ver, eng):
    """An input whose bound is unknown: no end-to-end statement exists, so
    the established bound is unknown and a claimed abs bound fails. Catches:
    a local enclosure passed off as an end-to-end bound."""
    rng = np.random.default_rng(7)
    a = f64_value(rnd(rng, 4, -2, 2))
    b = f64_value(rnd(rng, 4, -2, 2), bound=Bound.unknown())
    y = eng.execute(Call("arith.add", [a, f64_value(b.data)])).outputs[0]
    r = check(ver, "arith.add", y, [a, b])
    assert r.established.bound.kind == "unknown" and r.verdict == "fail"


def test_nonfinite_values(ver, eng, mod):
    """Rule 1.4: a NaN or infinite candidate element, and every element that
    depends on a non-finite input, gets +inf; a finite claim then fails.
    Catches: a finite enclosure of an undefined error."""
    y = eng.execute(Call("arith.add", [f64_value(np.ones(3)), f64_value(np.ones(3))])).outputs[0]
    bad = Value(y.repr, np.array([2.0, np.nan, 2.0]), y.bound, y.prov)
    r = check(ver, "arith.add", bad, [f64_value(np.ones(3)), f64_value(np.ones(3))])
    assert list(np.isinf(r.established.bound.eps)) == [False, True, False] and r.verdict == "fail"
    A = np.ones((3, 2))
    A[2, 1] = np.inf
    Av = f64_value(A, bound=Bound("abs", gran="element", eps=np.where(np.isfinite(A), 0.0, np.inf).reshape(-1)))
    x = f64_value(np.ones(2))
    y = eng.execute(Call("linalg.matvec", [Av, x], {"bound_gran": "element"})).outputs[0]
    r = check(ver, "linalg.matvec", y, [Av, x])
    assert list(np.isinf(r.established.bound.eps)) == [False, False, True]
    assert r.verdict == "pass"                         # the engine claimed +inf there too
    # the local enclosures themselves, before composition (which would mask a
    # local statement that is finite where the error is undefined)
    B = np.ones((2, 3))
    B[0, 2] = np.nan
    Bv = f64_value(B, bound=Bound("abs", gran="element", eps=np.where(np.isfinite(B), 0.0, np.inf).reshape(-1)))
    C = eng.execute(Call("linalg.matmul", [f64_value(np.ones((2, 2))), Bv], {"bound_gran": "element"})).outputs[0]
    a3 = f64_value(np.array([1.0, np.inf, 2.0]), bound=Bound("abs", gran="element", eps=[0.0, np.inf, 0.0]))
    ya = eng.execute(Call("arith.add", [a3, f64_value(np.ones(3))], {"bound_gran": "element"})).outputs[0]
    # candidates that are finite (a lying engine) where an input is not: the
    # reference is not real there, so the local error must be +inf
    finite = lambda v: Value(v.repr, np.where(np.isfinite(v.data), v.data, 2.0), v.bound, v.prov)
    for local in (mod.local_exact, mod.local_interval):
        for cand in (y, finite(y)):
            assert list(np.isinf(local("linalg.matvec", cand, [Av, x]))) == [False, False, True]
        for cand in (C, finite(C)):
            assert np.isinf(local("linalg.matmul", cand, [f64_value(np.ones((2, 2))), Bv])).tolist() == [[False, False, True]] * 2
        for cand in (ya, finite(ya)):
            assert list(np.isinf(local("arith.add", cand, [a3, f64_value(np.ones(3))]))) == [False, True, False]


def test_refused_requests_are_unknown_and_fail(ver, eng):
    """Wrong method, an op without a check (linalg.solve belongs to
    exp-framework's verifier), wrong arity or shapes: unknown, fail, and a
    reason; never a silent pass, even against an unknown claim. Catches: a
    stand-in that pretends to verify solves."""
    v = f64_value(np.ones(3))
    y = Value(v.repr, v.data, Bound.unknown(), Prov("engine-output", eng.id, "arith.add"))
    for op, method, ins in (("arith.add", "residual-rigal-gaches", [v, v]), ("linalg.solve", M, [v, v]),
                            ("arith.add", M, [v]), ("arith.add", M, [v, f64_value(np.ones(4))]),
                            ("linalg.matvec", M, [f64_value(np.ones((3, 2))), v])):
        r = ver.check(CheckRequest(op, y, [*ins], method))
        assert r.verdict == "fail" and r.established.bound.kind == "unknown" and r.detail.get("reason"), op


def test_interval_path_is_sound_and_looser(ver, eng, vh):
    """Above exact_max_terms the BA64 interval enclosure is used: its bound
    still holds (Fraction check) and is never tighter than the exact one;
    AFFINE inputs are refused there (they are not exactly binary64).
    Catches: an interval end rounded the wrong way."""
    vi = type(ver)(vh.descriptor, {"exact_max_terms": 0})
    rng = np.random.default_rng(8)
    for lo, hi in ((-12, 12), (-1074, -1040), (-500, 500)):
        for op, ins, params in cases(eng, rng, lo, hi):
            y = eng.execute(Call(op, ins, params)).outputs[0]
            ri, rx = check(vi, op, y, ins), check(ver, op, y, ins)
            assert ri.detail["path"] == "interval" and rx.detail["path"] == "exact"
            ei = ri.established.bound.eps
            assert np.all(ei >= rx.established.bound.eps)
            holds(ei, y, exact_result(op, ins))
    q = Value(Repr("i8", (2,), Affine("f32", "tensor", None, np.array([0.5]))), np.array([3, -4], dtype=np.int8),
              Bound.exact(), Prov("program-input"))
    yq = f64_value(np.array([1.5, -2.0]), bound=Bound("abs", eps=[0.0]))   # an `exact` claim never passes (F-D4)
    r = check(vi, "convert", yq, [q])
    assert r.established.bound.kind == "unknown" and r.verdict == "fail" and "AFFINE" in r.detail["reason"]
    assert check(ver, "convert", yq, [q]).verdict == "pass"        # the exact path handles AFFINE


def test_checks_other_engines_outputs(ver):
    """Representations other engines produce: lowfloat fp16 add (f16
    carrier), bf16 convert (bit patterns), fp32 matvec (f32 output from f32
    inputs), lowint int8 convert (AFFINE i8 candidate) and matvec (AFFINE
    inputs). Correct outputs pass, with bounds that hold exactly. Catches:
    an exact decomposition that only works for f64."""
    rng = np.random.default_rng(9)
    emu = os.path.join(ROOT, "eca", "emulators")
    engines = {}
    for p in glob.glob(os.path.join(emu, "lowfloat", "*.plugin.json")) + glob.glob(os.path.join(emu, "lowint", "*.plugin.json")):
        h = loader.load_manifest(p)
        engines[h.descriptor["name"]] = h.instance
    x64 = f64_value(rnd(rng, 16, -3, 3))
    runs = []
    e16 = engines["fp16"]
    a16 = e16.execute(Call("convert", [x64])).outputs[0]
    b16 = e16.execute(Call("convert", [f64_value(rnd(rng, 16, -3, 3))])).outputs[0]
    runs.append(("convert", e16.execute(Call("convert", [x64])).outputs[0], [x64]))
    runs.append(("arith.add", e16.execute(Call("arith.add", [a16, b16])).outputs[0], [a16, b16]))
    eb = engines["bf16"]
    runs.append(("convert", eb.execute(Call("convert", [x64])).outputs[0], [x64]))
    e32 = engines["fp32"]
    A32 = e32.execute(Call("convert", [f64_value(rnd(rng, (5, 16), -3, 3))])).outputs[0]
    v32 = e32.execute(Call("convert", [x64])).outputs[0]
    runs.append(("linalg.matvec", e32.execute(Call("linalg.matvec", [A32, v32])).outputs[0], [A32, v32]))
    i8 = engines["int8"]
    qA = i8.execute(Call("convert", [f64_value(rnd(rng, (4, 16), -3, 3))])).outputs[0]
    qx = i8.execute(Call("convert", [x64])).outputs[0]
    runs.append(("convert", qx, [x64]))
    runs.append(("linalg.matvec", i8.execute(Call("linalg.matvec", [qA, qx])).outputs[0], [qA, qx]))
    for op, y, ins in runs:
        r = check(ver, op, y, ins)
        assert r.verdict == "pass", (op, y.repr, r.detail)
        holds(r.established.bound.eps, y, exact_result(op, ins))           # end-to-end >= local
        # the same inputs declared exact: the established bound is exactly RU(local error)
        exact_ins = [Value(v.repr, v.data, Bound.exact(), v.prov) for v in ins]
        r = check(ver, op, y, exact_ins)
        holds_exactly(r.established.bound.eps, y, exact_result(op, exact_ins))


@pytest.mark.parametrize("transport", ["wire", "inproc"])
def test_through_a_verifier_session(vh, eng, transport):
    """Through eca.boundary.VerifierSession (handshake, eca.xf values): the
    established value keeps the candidate's REPR and DATA (same digest),
    PROV is verifier-output by this verifier, the verdicts and bounds equal
    the direct call's. Catches: an established value the boundary refuses
    (E_DIGEST, E_PRODUCER, E_ORIGIN)."""
    rng = np.random.default_rng(10)
    A, x = f64_value(rnd(rng, (6, 9), -3, 3)), f64_value(rnd(rng, 9, -3, 3))
    y = eng.execute(Call("linalg.matvec", [A, x])).outputs[0]
    bad = corrupt(y, 2, 1e-3)
    with VerifierSession(vh, transport=transport) as s:
        for cand, want in ((y, "pass"), (bad, "fail")):
            rep = s.check("linalg.matvec", cand, [A, x], method=M)
            assert rep.verdict == want
            est = rep.established
            assert est.digest() == cand.digest() and est.prov.producer == vh.id
            assert est.prov.origin == "verifier-output" and est.prov.inputs == (A.digest(), x.digest())
            direct = vh.instance.check(CheckRequest("linalg.matvec", cand, [A, x], M))
            assert est.bound.eps.tobytes() == direct.established.bound.eps.tobytes()
            assert est.bound.derivation == "certified" and rep.detail["cap"]["lowered"] == []


def test_independence_is_derived_not_declared(vh, dh):
    """The stand-in shares process, host, NumPy and eca code with the
    digital64 engine and the same lineage: under the governance default
    fault model it is NOT independent, with shared code among the common
    causes; against producer-algorithm errors it is clear (modelled),
    because exact recompute tests a defining property of the result from the
    inputs alone. Catches: a README claim about independence that the
    derivation does not support."""
    p, v = derive_profile(dh), derive_profile(vh)
    verdict = derive(p, v, fault_model=GOVERNANCE_DEFAULT, op="linalg.matvec", method=M)
    assert verdict.independent is False
    pc = verdict.per_class
    assert pc["shared-code"].verdict == "common-cause"
    assert any("compose.py" in s for s in pc["shared-code"].shared)
    assert pc["numeric-library"].verdict == "common-cause" and pc["transient-hardware"].verdict == "common-cause"
    assert pc["producer-algorithm"].verdict == "no-shared-cause" and pc["producer-algorithm"].derivation == "modelled"


def test_exact_claim_never_passes(ver, eng):
    """Pins a documented conservative behaviour (friction-digital64.md F-D4):
    the stand-in reports kind abs (its declared statement form), and
    compose.implies does not read abs(0) as exact, so a claim of kind exact
    fails even when the candidate is exactly right."""
    v = f64_value(np.array([1.0, 2.0]))
    y = eng.execute(Call("arith.mul", [v, f64_value(np.ones(2))])).outputs[0]
    r = check(ver, "arith.mul", Value(y.repr, y.data, Bound.exact(), y.prov), [v, f64_value(np.ones(2))])
    assert np.all(r.established.bound.eps == 0) and r.verdict == "fail"


@pytest.mark.slow
def test_slow_random_sweep_and_large_paths(request, ver, eng, vh):
    """Run with -m slow: 300 random small cases per op checked for exact
    tightness, a detection and false-alarm campaign on corrupted and correct
    matvec outputs, and a 2048 x 2048 matvec through both paths (exact, and
    interval with a lowered limit) with the bound checked on 4 rows."""
    if not slow_selected(request):
        pytest.skip("run with -m slow")
    rng = np.random.default_rng(11)
    for _ in range(300):
        lo = int(rng.integers(-1074, 900))
        for op, ins, params in cases(eng, rng, lo, lo + int(rng.integers(1, 120))):
            y = eng.execute(Call(op, ins, params)).outputs[0]
            holds_exactly(check(ver, op, y, ins).established.bound.eps, y, exact_result(op, ins))
    # Detection / false-alarm campaign (eca.verifier 5), N = 2000 each. Fault
    # model: one element of a correct digital64 matvec moved by delta with
    # |delta| in [2.1, 1e6] x the claim (so its error certainly exceeds the
    # claim). Zero misses in N = 2000 bounds the miss rate below
    # 1 - 0.025^(1/N) = 0.18% (Clopper-Pearson, two-sided 95%); the same for
    # false alarms on correct outputs. Prints the counts; not logged.
    N = 2000
    misses = alarms = 0
    for t in range(N):
        m, n = int(rng.integers(1, 12)), int(rng.integers(1, 40))
        lo = int(rng.integers(-300, 300))
        A, x = f64_value(rnd(rng, (m, n), lo, lo + 30)), f64_value(rnd(rng, n, -lo // 2, -lo // 2 + 30))
        y = eng.execute(Call("linalg.matvec", [A, x])).outputs[0]
        alarms += check(ver, "linalg.matvec", y, [A, x]).verdict != "pass"
        claim = float(y.bound.eps[0])
        delta = claim * float(rng.choice([-1, 1]) * np.exp(rng.uniform(np.log(2.1), np.log(1e6))))
        bad = corrupt(y, int(rng.integers(0, m)), delta)
        assert not np.array_equal(bad.data, y.data)
        misses += check(ver, "linalg.matvec", bad, [A, x]).verdict != "fail"
    ub = 1 - 0.025 ** (1 / N)
    print(f"\ncampaign: misses {misses}/{N}, false alarms {alarms}/{N}; 95% CP upper bound if 0: {ub:.5f}")
    assert misses == 0 and alarms == 0
    A, x = f64_value(rnd(rng, (2048, 2048), -20, 20)), f64_value(rnd(rng, 2048, -20, 20))
    y = eng.execute(Call("linalg.matvec", [A, x])).outputs[0]
    vx = type(ver)(vh.descriptor, {"exact_max_terms": 1 << 23})
    vi = type(ver)(vh.descriptor, {"exact_max_terms": 1 << 20})
    for v_, path in ((vx, "exact"), (vi, "interval")):
        r = check(v_, "linalg.matvec", y, [A, x])
        assert r.detail["path"] == path and r.verdict == "pass"
        for i in rng.choice(2048, 4, replace=False):
            exact = sum(Fraction(float(A.data[i, j])) * Fraction(float(x.data[j])) for j in range(2048))
            assert abs(Fraction(float(y.data[i])) - exact) <= Fraction(float(r.established.bound.eps[i]))
