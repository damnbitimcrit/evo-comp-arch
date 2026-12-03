"""Probabilistic sampler engine (eca/emulators/sampler).

Central property: an output's seed is recorded (PROV.SEED, 16 bytes
little-endian) and replaying op + params + inputs + that seed reproduces the
output bit for bit, on fresh engine instances and over the eca.xf wire.

Statistical tests use fixed seeds (a master generator drawn before any
verdict, so every candidate's seed is independent of earlier results, as
R-SELECT item 2 requires), sample sizes justified in each docstring, and
Clopper-Pearson intervals from eca.mlog.proportion_ci. Exact probabilities
are computed in rational arithmetic wherever the distribution allows it.
Oracles: mpmath (ln, Hoeffding radius), math.comb (binomial laws), a Python
loop (recursive summation).
"""
from __future__ import annotations

import json
import math
import os
from fractions import Fraction

import mpmath
import numpy as np
import pytest

from eca import mlog
from eca.boundary import EngineSession
from eca.contracts import descriptors as D
from eca.contracts import xf
from eca.core import ba64, compose
from eca.core.value import Bound, Prov, Repr, Value, f64_value
from eca.emulators.sampler import engine as S
from eca.engines import loader
from eca.engines.api import Call, ExecContext

HERE = os.path.dirname(os.path.abspath(S.__file__))
MANIFEST = os.path.join(HERE, "sampler.plugin.json")
DESC_JSON = os.path.join(HERE, "descriptor.json")

# 100 seeds: edge cases of the 128-bit range, then draws of a fixed master generator.
_MASTER = np.random.default_rng(20261202)
EDGE_SEEDS = [0, 1, 2 ** 32 - 1, 2 ** 64 - 1, 2 ** 64, 2 ** 127, 2 ** 128 - 1]
SEEDS = EDGE_SEEDS + [int.from_bytes(_MASTER.bytes(16), "little") for _ in range(100 - len(EDGE_SEEDS))]
assert len(set(SEEDS)) == 100

_RV = np.random.default_rng(7)
MEAN_V = f64_value(_RV.uniform(-1.0, 2.0, size=50))
CASES = {
    S.OP_NORMAL: ([], {"shape": [7, 5], "mean": 1.5, "std": 2.0}),
    S.OP_UNIFORM: ([], {"shape": [33], "low": -2.0, "high": 3.0}),
    S.OP_RADEMACHER: ([], {"shape": [64]}),
    S.OP_SKETCH: ([], {"n": 6, "k": 4}),
    S.OP_MEAN: ([MEAN_V], {"a": -1.0, "b": 2.0, "k": 200, "delta": 1e-3}),
}


def fresh():
    """A fresh engine instance: the loader executes engine.py afresh for
    every manifest it loads, so no module or instance state is shared."""
    return loader.load_manifest(MANIFEST).instance


def cls_of(eng, name):
    """A class of the module copy the engine was defined in."""
    return type(eng).execute.__globals__[name]


def run(eng, op, seed, params=None, inputs=None):
    ins, ps = CASES[op]
    return eng.execute(Call(op, list(ins if inputs is None else inputs), dict(ps if params is None else params),
                            ExecContext(seed=seed)))


def same_value(a: Value, b: Value) -> bool:
    """Byte-identical content, representation, bound magnitudes and provenance."""
    return (a.repr == b.repr and a.data.dtype == b.data.dtype and a.data.tobytes() == b.data.tobytes()
            and a.digest() == b.digest() and a.prov == b.prov and a.bound.kind == b.bound.kind
            and a.bound.delta == b.bound.delta
            and (a.bound.eps is None) == (b.bound.eps is None)
            and (a.bound.eps is None or a.bound.eps.tobytes() == b.bound.eps.tobytes()))


def ci_complement(misses: int, n: int, conf: float = 0.95) -> tuple[float, float]:
    """Clopper-Pearson interval of the success rate (n - misses)/n, computed
    as 1 - CP(misses): the Clopper-Pearson interval is exactly symmetric
    under complement. Used because eca.mlog.proportion_ci overflows for
    n above about 1030 when the count is large (requests_for_other_files)."""
    ci = mlog.proportion_ci(misses, n, conf)
    return 1.0 - ci["hi"], 1.0 - ci["lo"]


# ============================================================ descriptor --
def test_descriptor_valid_matches_generator_and_states_no_internals():
    """descriptor.json passes the vendored eca.engine draft.1 document check,
    equals build_descriptor() apart from implementation.version, follows
    DESIGN.md section 6 conventions, and states nothing a physical sampler
    could not state. Catches: a hand-edited JSON drifting from the code; a
    registry name or private field (schema/must-understand failure); an
    error model claiming more than 'unknown, claimed'; the generator, its
    seeding or other emulator internals leaking into the descriptor."""
    with open(DESC_JSON) as f:
        doc = json.load(f)
    assert D.check_document(doc) is None
    want = S.build_descriptor()
    doc["implementation"]["version"] = want["implementation"]["version"]
    assert doc == want
    assert doc["id"] == D.component_id("sampler") and doc["name"] == "sampler"
    assert doc["implementation"] == {"lineage": "sq0-ref-impl", "version": D.implementation_version()}
    assert "numpy" + np.__version__ in doc["implementation"]["version"]
    assert doc["trust_domain"] == "local" and doc["contracts"] == D.CONTRACTS_ENGINE
    assert sorted(e["op"] for e in doc["operations"]) == sorted(S.OPS)
    for e in doc["operations"]:
        assert e["op"].startswith("x-sq0.")
        assert e["error_model"] == {"family": "unknown", "provenance": "claimed"}
        assert e["cost_model"]["kind"] == "upper" and e["cost_model"]["provenance"] == "claimed"
        assert e["replay"] == "seed+version" and e["verification_hooks"] == ["deterministic-reexecution"]
    text = json.dumps(doc).lower()
    for internal in ("pcg", "seedsequence", "generator(", "numpy.random", "mersenne", "ziggurat", "lemire",
                     "rng", "max_elements"):
        assert internal not in text, internal


def test_loader_loads_and_discovers():
    """The manifest loads through eca.engines.loader (document check,
    describe(), class binding), and discovery of this directory registers
    the engine with nothing refused. Catches: a manifest naming a missing
    class or descriptor; describe() producing an invalid descriptor."""
    h = loader.load_manifest(MANIFEST)
    assert h.kind == "engine" and type(h.instance).__name__ == "SamplerEngine"
    assert h.descriptor["implementation"]["version"] == D.implementation_version()
    reg = loader.discover([HERE], builtin=False, strict=True)
    assert [x.descriptor["name"] for x in reg.engines.values()] == ["sampler"] and reg.refused == []
    assert {x.descriptor["name"] for x in reg.engines_for(S.OP_MEAN)} == {"sampler"}


def test_cost_models_bound_the_engines_own_usage():
    """For every op, the descriptor's cost polynomials, evaluated under the
    normative BA64 rule at the engine's size variables, are finite, usable
    for a reserve, and bound the energy PROXY the engine itself reports and
    the observed wall time. The shared descriptors.op_sizes cannot see
    params, so evaluating at its sizes must fail loudly (KeyError) rather
    than silently under-reserve. Catches: a cost model below the engine's
    own proxy accounting; size variables renamed to ones op_sizes fills
    with wrong values (n = 0 for an op without inputs)."""
    eng = fresh()
    for op, (ins, params) in CASES.items():
        e = eng.op_entry(op)
        sizes = S.op_sizes(op, [v.repr.dims for v in ins], params)
        cb = D.cost_bound(e["cost_model"], sizes)
        assert cb["usable_for_reserve"]
        assert all(math.isfinite(cb[r]) and cb[r] > 0 for r in ("time_ns", "energy_j", "memory_bytes"))
        r = run(eng, op, 12345)
        assert 0 < r.usage.energy_proxy_j <= cb["energy_j"], op
        assert r.usage.wall_ns <= cb["time_ns"], op
        assert r.usage.conversions > 0
        with pytest.raises(KeyError):
            D.cost_bound(e["cost_model"], D.op_sizes(op, [v.repr.dims for v in ins]))


# ================================================================ replay --
def test_replay_bit_identical_on_fresh_instances_100_seeds():
    """THE CENTRAL TEST. For every op and each of 100 seeds (the 128-bit edge
    cases 0, 1, 2^32-1, 2^64-1, 2^64, 2^127, 2^128-1 and 93 master draws),
    two fresh engine instances given the same op, params, inputs and seed
    produce byte-identical data, digest, bound magnitudes and provenance,
    and PROV.SEED holds the seed (16 bytes little-endian). Catches: any
    randomness not derived from ExecContext.seed (an unseeded generator,
    os.urandom, state carried between calls or instances), a seed truncated
    or re-encoded before use, a PROV.SEED that is not the seed used."""
    e1, e2 = fresh(), fresh()
    assert e1 is not e2 and type(e1) is not type(e2)      # separate module copies
    for op in CASES:
        for s in SEEDS:
            a, b = run(e1, op, s).outputs[0], run(e2, op, s).outputs[0]
            assert same_value(a, b), (op, s)
            assert a.prov.seed == s.to_bytes(16, "little") and S.seed_from_bytes(a.prov.seed) == s
            assert a.prov.origin == "engine-output" and a.prov.op == op and a.prov.producer == e1.id
            assert a.prov.inputs == tuple(v.digest() for v in CASES[op][0])
    # and the same instance called again (no state carried between calls)
    for op in CASES:
        first = run(e1, op, SEEDS[10]).outputs[0]
        run(e1, op, SEEDS[11])
        assert same_value(first, run(e1, op, SEEDS[10]).outputs[0])


def test_different_seeds_give_different_outputs():
    """Across the 100 seeds every op gives 100 distinct outputs, and seeds
    that differ only in bit 64 or bit 127 give different outputs. Catches: a
    seed ignored or replaced by a constant; a seed truncated to 64 bits
    (which would make the 16-byte record claim more than was used)."""
    eng = fresh()
    for op in CASES:
        digests = {run(eng, op, s).outputs[0].data.tobytes() for s in SEEDS}
        assert len(digests) == len(SEEDS), op
        base = SEEDS[20] & ((1 << 64) - 1)
        outs = {run(eng, op, s).outputs[0].data.tobytes() for s in (base, base | (1 << 64), base | (1 << 127))}
        assert len(outs) == 3, op


def test_replay_over_the_wire_from_decoded_prov_seed():
    """Through eca.boundary.EngineSession over the wire (handshake, eca.xf
    VALUE records): run each op with 100 seeds, take the seed from each
    *decoded* output's PROV.SEED, replay it in a second session with a
    fresh engine, and compare bytes; the wire output also equals the
    in-process execute. The boundary caps mc.mean's derivation (family
    unknown, claimed) and must keep PROV.SEED while doing so. Catches: SEED
    dropped or altered by the codec, the JSON frame or the cap's
    re-bounding (Rule 5.3 applies to BOUND, not PROV); a seed that does
    not survive the trip at full 128-bit width."""
    h1, h2 = loader.load_manifest(MANIFEST), loader.load_manifest(MANIFEST)
    local = fresh()
    with EngineSession(h1) as s1, EngineSession(h2) as s2:
        assert s1.transport == "wire"
        for op, (ins, params) in CASES.items():
            for seed in SEEDS:
                r1 = s1.call(op, ins, params, ExecContext(seed=seed))
                (o1,) = r1.outputs
                got = S.seed_from_bytes(o1.prov.seed)
                assert got == seed
                (o2,) = s2.call(op, ins, params, ExecContext(seed=got)).outputs
                assert o1.data.tobytes() == o2.data.tobytes() and o1.digest() == o2.digest()
                assert o1.prov == o2.prov
                lo = run(local, op, seed).outputs[0]
                assert lo.data.tobytes() == o1.data.tobytes() and lo.prov.seed == o1.prov.seed
                if op == S.OP_MEAN:
                    assert lo.bound.derivation == "modelled" and o1.bound.derivation == "claimed"
                    assert r1.detail["cap"]["limit"] == "claimed" and r1.detail["cap"]["lowered"]
                    assert o1.bound.kind == "prob.abs" and o1.bound.delta == params["delta"]
                    assert o1.bound.eps[0] >= lo.bound.eps[0]
                else:
                    assert o1.bound.kind == "unknown"


def test_call_without_seed_is_refused():
    """A call without a seed (or with one that cannot be recorded in 16
    bytes) is refused for every op, directly and through EngineSession, and
    nothing is produced. Catches: an engine that falls back to OS entropy or
    a default seed, whose output could then never be replayed; a seed
    silently reduced modulo 2^128 or a negative/boolean/float seed
    accepted."""
    eng = fresh()
    refused = cls_of(eng, "SeedRequired")
    for op, (ins, params) in CASES.items():
        with pytest.raises(refused):
            eng.execute(Call(op, list(ins), dict(params)))
        for bad in (-1, 2 ** 128, True, 1.5, "7"):
            with pytest.raises(refused):
                eng.execute(Call(op, list(ins), dict(params), ExecContext(seed=bad)))
    h = loader.load_manifest(MANIFEST)
    with EngineSession(h) as s:
        for op, (ins, params) in CASES.items():
            with pytest.raises(cls_of(h.instance, "SeedRequired")):
                s.call(op, ins, params)
        s.call(S.OP_NORMAL, [], {"shape": [2]}, ExecContext(seed=0))      # session still usable


def test_prov_seed_roundtrips_eca_xf():
    """Every op's output encoded as one eca.xf VALUE record and decoded again
    keeps PROV.SEED byte for byte (a 16-byte SEED child of PROV) and decodes
    to the same seed; the digest and data are unchanged. Catches: a codec
    that drops or truncates the ignorable SEED record, or a seed encoding
    that is not little-endian/16 bytes."""
    eng = fresh()
    for op in CASES:
        for seed in (0, 2 ** 64 + 5, 2 ** 128 - 1, SEEDS[50]):
            v = run(eng, op, seed).outputs[0]
            b = xf.encode_value(v, digest=True)
            msg = xf.decode_message(b)
            assert msg["prov"]["seed"] == seed.to_bytes(16, "little").hex() and len(msg["prov"]["seed"]) == 32
            w = xf.msg_to_value(msg)
            assert w.prov.seed == v.prov.seed and S.seed_from_bytes(w.prov.seed) == seed
            assert w.digest() == v.digest() and w.data.tobytes() == v.data.tobytes()
    with pytest.raises(ValueError):
        S.seed_from_bytes(bytes(8))


# ==================================================== bound arithmetic --
LN_POINTS = [Fraction(1), Fraction(2), Fraction(3), Fraction(4, 3), Fraction(2) ** 52 + 1,
             Fraction(2) / Fraction(1e-300), Fraction(2) / Fraction(5e-324), Fraction(2) / Fraction(0.999999),
             Fraction(2) / Fraction(0.05), Fraction(2) / Fraction(0.2), Fraction(2) / Fraction(2.0 ** -8),
             Fraction(2) / Fraction(1e-3), Fraction(10)] + \
            [Fraction(2) / Fraction(float(d)) for d in np.random.default_rng(3).uniform(1e-12, 1.0, 40)]


def test_ln_up_is_a_rigorous_tight_upper_bound():
    """ln_up(x) >= ln(x) exactly (mpmath at 400 digits) and is RU(ln x) or at
    most one binary64 step above it, for exact powers of two, values just
    above them, ln(2/delta) for delta down to the smallest subnormal, and
    random deltas. Catches: a lower bound (math.log rounded to nearest is
    below ln x about half the time), a wrong argument reduction or a
    missing series tail term."""
    mpmath.mp.dps = 400
    for x in LN_POINTS:
        u = S.ln_up(x)
        exact = mpmath.log(mpmath.mpf(x.numerator) / mpmath.mpf(x.denominator))
        assert mpmath.mpf(u) >= exact, x
        ru = float(ba64.const_up(Fraction(mpmath.nstr(exact, 300, strip_zeros=False)) + Fraction(1, 10 ** 290)))
        # ru is a float >= ln x (the decimal string is padded upward); u may be at most one step above it
        assert u <= math.nextafter(ru, math.inf), x
    assert S.ln_up(Fraction(1)) == 0.0
    with pytest.raises(ValueError):
        S.ln_up(Fraction(1, 2))


def test_hoeffding_eps_is_ba64_upper_bound_of_the_formula():
    """hoeffding_eps(a, b, k, delta) >= (b - a) sqrt(ln(2/delta)/(2k)) in
    exact arithmetic (mpmath, 100 digits) and within 1e-14 relative of it,
    over a grid of ranges, k and delta. Catches: a missing factor 2 in 2k,
    sqrt(1/k) vs 1/k, ln(1/delta) instead of ln(2/delta) (one-sided), or
    round-to-nearest steps that land below the exact value."""
    mpmath.mp.dps = 100
    for a, b in ((0.0, 1.0), (-1.0, 2.0), (-1e-3, 3e5), (2.5, 2.5)):
        for k in (1, 2, 16, 100, 12345, 2 ** 30):
            for delta in (0.5, 0.2, 0.1, 1e-3, 1e-9, 1e-300):
                e = S.hoeffding_eps(a, b, k, delta)
                exact = (mpmath.mpf(b) - mpmath.mpf(a)) * mpmath.sqrt(
                    mpmath.log(2 / mpmath.mpf(delta)) / (2 * k))
                assert mpmath.mpf(e) >= exact
                if b > a:
                    assert mpmath.mpf(e) <= exact * (1 + mpmath.mpf(1e-14))
                else:
                    assert e <= 1e-300            # zero width: only the upward rounding of 0 remains


def test_recursive_sum_is_sequential_round_to_nearest():
    """recursive_sum equals the Python loop ((x0 + x1) + x2) + ... bit for
    bit, on data where summation order changes the result. The rounding
    bound gamma_{k-1} assumes exactly such a chain of RN additions, and
    replay needs an order that does not depend on SIMD width. Catches: a
    switch to np.sum (pairwise, CPU-dependent blocking) or math.fsum
    without updating the bound."""
    rng = np.random.default_rng(11)
    for n in (1, 2, 3, 8, 9, 100, 1001, 4096):
        x = rng.standard_normal(n) * 10.0 ** rng.integers(-8, 9, n)
        want = 0.0
        for i, xi in enumerate(x.tolist()):
            want = xi if i == 0 else want + xi
        assert S.recursive_sum(x) == want
    assert S.recursive_sum(np.zeros(0)) == 0.0
    y = np.array([1.0, 2.0 ** -53, 2.0 ** -53, 2.0 ** -53, 2.0 ** -53])
    assert S.recursive_sum(y) == 1.0 and np.sum(y[::-1]) != 1.0     # order matters here


# ============================================================== mc.mean --
def test_mc_mean_bound_fields_local_error_and_refusals():
    """The mc.mean output is a scalar f64 whose bound is prob.abs, scope
    joint, tensor granularity, max norm, delta = params.delta, derivation
    modelled (engine side), eps = Hoeffding + the two rounding terms summed
    upward; the estimate is fl(recursive sum of the drawn values / k).
    Inputs: values outside [a, b] or NaN are refused, as are wrong ranks,
    etypes, params out of range and unknown params; a non-exact input
    bound gives `unknown` (x- ops have no composition rule). Catches: a
    bound that omits the rounding of the estimate, a delta that is not the
    requested one, a range check that lets NaN or out-of-range data through
    (Hoeffding then says nothing), a bound propagated through an op without
    a rule."""
    eng = fresh()
    refused = cls_of(eng, "InputRefused")
    v = f64_value(np.array([0.0, 0.25, 1.0]))
    p = {"a": 0.0, "b": 1.0, "k": 37, "delta": 0.05}
    r = eng.execute(Call(S.OP_MEAN, [v], p, ExecContext(seed=99)))
    (o,) = r.outputs
    b = o.bound
    assert o.repr == Repr("f64", ()) and o.data.shape == ()
    assert (b.kind, b.scope, b.gran, b.norm, b.derivation, b.delta) == ("prob.abs", "joint", "tensor", "max",
                                                                        "modelled", 0.05)
    d = r.usage.detail
    eh, es, ed = S.hoeffding_eps(0.0, 1.0, 37, 0.05), S.sum_rounding_eps(37, 0.0, 1.0), \
        float(compose.local_mul(float(o.data)))
    assert (d["eps_hoeffding"], d["eps_rounding_sum"], d["eps_rounding_div"]) == (eh, es, ed)
    assert b.eps[0] == ba64.add_up(ba64.add_up(eh, es), ed) and b.eps[0] > eh and es > 0 and ed > 0
    # the estimate is the recursive sum of the drawn values divided by k
    idx = np.random.Generator(np.random.PCG64DXSM(99)).integers(0, 3, size=37, dtype=np.int64)
    assert float(o.data) == S.recursive_sum(v.data[idx]) / 37
    for bad_v in ([0.0, 1.5], [-0.1, 0.5], [0.0, float("nan")], [float("inf")]):
        with pytest.raises(refused):
            eng.execute(Call(S.OP_MEAN, [f64_value(np.array(bad_v))], p, ExecContext(seed=1)))
    for bad_p in ({**p, "delta": 0.0}, {**p, "delta": 1.0}, {**p, "k": 0}, {**p, "a": 2.0}, {**p, "extra": 1},
                  {k: p[k] for k in ("a", "b", "k")}, {**p, "k": 2.5}, {**p, "a": float("-inf")},
                  {**p, "b": 2 ** 60 + 1}):
        with pytest.raises(refused):
            eng.execute(Call(S.OP_MEAN, [v], bad_p, ExecContext(seed=1)))
    for bad_in in ([], [v, v], [f64_value(np.zeros((2, 2)))], [f64_value(np.zeros(0))],
                   [Value(Repr("f32", (2,)), np.zeros(2, np.float32), Bound.exact(), Prov("program-input"))]):
        with pytest.raises(refused):
            eng.execute(Call(S.OP_MEAN, bad_in, p, ExecContext(seed=1)))
    vn = f64_value(np.array([0.0, 1.0]), bound=Bound("abs", derivation="certified", eps=[1e-3]))
    on = eng.execute(Call(S.OP_MEAN, [vn], p, ExecContext(seed=1))).outputs[0]
    assert on.bound.kind == "unknown" and any("composition rule" in n for n in on.bound.notes)


def test_mc_mean_overflow_gives_unbounded_granule():
    """Values near the binary64 maximum make the sum overflow: the estimate
    is +inf and its bound magnitude must be +inf (Rule 1.4), never a finite
    number. Catches: a finite Hoeffding radius attached to a non-finite
    estimate."""
    big = float.fromhex("0x1.fffffffffffffp+1023")
    eng = fresh()
    o = eng.execute(Call(S.OP_MEAN, [f64_value(np.array([big, big]))],
                         {"a": big, "b": big, "k": 4, "delta": 0.1}, ExecContext(seed=3))).outputs[0]
    assert float(o.data) == math.inf and o.bound.kind == "prob.abs" and o.bound.eps[0] == math.inf


def _two_point_law(k: int, delta: float, c: Fraction | None = None):
    """For v = [0, 1] (mean 1/2) and k draws: S ~ Bin(k, 1/2), estimate
    y = fl(S/k), the engine's eps(y). Returns exact Fractions
    (P[miss], P[y - eps > c], P[miss and not y - eps > c])."""
    p_miss = p_good = p_miss_not_good = Fraction(0)
    eh, es = S.hoeffding_eps(0.0, 1.0, k, delta), S.sum_rounding_eps(k, 0.0, 1.0)
    for s in range(k + 1):
        y = float(np.float64(s) / np.float64(k))
        e = Fraction(float(ba64.add_up(ba64.add_up(eh, es), compose.local_mul(y))))
        w = Fraction(math.comb(k, s), 2 ** k)
        miss = abs(Fraction(y) - Fraction(1, 2)) > e
        good = c is not None and Fraction(y) - e > c
        p_miss += w * miss
        if good:
            p_good += w
        elif miss:
            p_miss_not_good += w
    return p_miss, p_good, p_miss_not_good


def test_mc_mean_exact_miss_probability_is_at_most_delta():
    """Exact (not sampled): for v = [0, 1], where the draws are Bernoulli(1/2)
    and the miss probability of the engine's bound is a finite binomial
    sum, P[|y - 1/2| > eps] <= delta for k in {1, 2, 3, 10, 16, 100, 500}
    and delta in {0.5, 0.2, 0.1, 0.01, 1e-4}. Catches: a radius that is too
    small by any constant factor that matters at these k (for example
    ln(1/delta) for a two-sided bound, or k in place of 2k inside the root
    in the other direction)."""
    for k in (1, 2, 3, 10, 16, 100, 500):
        for delta in (0.5, 0.2, 0.1, 0.01, 1e-4):
            p_miss, _, _ = _two_point_law(k, delta)
            assert p_miss <= Fraction(delta), (k, delta, float(p_miss))


def test_hoeffding_coverage_monte_carlo():
    """Coverage of mc.mean's bound over N = 2000 independent seeds (fixed
    master generator), v = [0, 1], k = 100, delta = 0.1: the estimate is
    within eps of mean(v) = 1/2 in at least 1 - delta of the runs.

    Sample size: at the exact miss probability (computed below, about
    0.012) the 95% Clopper-Pearson interval of the miss rate has width
    about 0.01 at N = 2000, so (1) the coverage interval's lower end lies far
    above 1 - delta = 0.9 if the bound is right, while a bound that missed
    10% of the time would put it below 0.9 with probability ~0.97; and (2)
    a sampler whose index draws were biased enough to double the miss
    probability would fall outside the 99% interval around the exact
    value. Catches: a bound that does not cover (formula or rounding
    errors), and a sampler that does not draw indices uniformly with
    replacement (the exact binomial law then fails)."""
    n_runs, k, delta = 2000, 100, 0.1
    eng = fresh()
    v = f64_value(np.array([0.0, 1.0]))
    master = np.random.default_rng(424242)
    misses = 0
    for _ in range(n_runs):
        seed = int.from_bytes(master.bytes(16), "little")
        o = eng.execute(Call(S.OP_MEAN, [v], {"a": 0.0, "b": 1.0, "k": k, "delta": delta},
                             ExecContext(seed=seed))).outputs[0]
        misses += abs(Fraction(float(o.data)) - Fraction(1, 2)) > Fraction(float(o.bound.eps[0]))
    lo, hi = ci_complement(misses, n_runs, 0.95)
    p_exact, _, _ = _two_point_law(k, delta)
    ci99 = mlog.proportion_ci(misses, n_runs, 0.99)
    print(f"\n[computed] Hoeffding coverage, v=[0,1], k={k}, delta={delta}: {n_runs - misses}/{n_runs} covered, "
          f"95% CP coverage interval [{lo:.4f}, {hi:.4f}]; exact miss probability {float(p_exact):.5f}, "
          f"observed {misses / n_runs:.5f} (99% CP [{ci99['lo']:.5f}, {ci99['hi']:.5f}])")
    assert lo >= 1 - delta
    assert ci99["lo"] <= float(p_exact) <= ci99["hi"]


# ============================================================ R-SELECT --
def _retry(eng, v, delta, attempts, seeds, c):
    """Retry mc.mean until the estimate "looks good" (y - eps > c, the lower
    end clears the target), at most `attempts` times; commit the first that
    does, else the last. Returns (attempt index committed, 1-based; failed)."""
    for j in range(attempts):
        o = eng.execute(Call(S.OP_MEAN, [v], {"a": 0.0, "b": 1.0, "k": 16, "delta": delta},
                             ExecContext(seed=seeds[j]))).outputs[0]
        y, e = Fraction(float(o.data)), Fraction(float(o.bound.eps[0]))
        if y - e > c or j == attempts - 1:
            return j + 1, abs(y - Fraction(1, 2)) > e
    raise AssertionError("unreachable")


def test_rselect_retry_until_good_needs_accumulated_delta():
    """R-SELECT selection effect, [computed] with fixed seeds.

    Procedure: an analyst wants mean(v) > c = 1/2 (true mean exactly 1/2,
    v = [0, 1], k = 16) and retries mc.mean, with a fresh seed per attempt
    drawn before any verdict, until the estimate's lower end y - eps clears
    c, at most R = 50 attempts, committing the first such attempt or the
    last one.
    - A: every attempt asks delta = 0.2 and the committed result reports
      the per-attempt 0.2. Exact probability that the committed bound
      fails: about 0.42 > 0.2: under-coverage.
    - A, accumulated: the same runs reporting R-SELECT's accumulated
      Delta_j = sum of the j deltas examined (compose.select_delta). For
      thresholds D fixed before the run, P[committed bound fails and
      Delta_j <= D] <= D (Proposition 8.6): no under-coverage.
    - B: the same retry rule with the budget D = 0.2 split in advance,
      delta = 2^-8 per attempt, so Delta_j <= 50 * 2^-8 < 0.2 at every
      commit (checked in BA64 with Definition 8.5's comparison).

    Sample size: N = 300 trials per procedure. A's exact failure rate is
    about 0.42, and the 95% Clopper-Pearson interval at N = 300 has a lower
    end near 0.36, far above 0.2 (a deviation of about 6 standard errors
    would be needed to miss); B's exact rate is about 8e-4, and even 3
    failures in 300 would keep the upper end below 0.04 << 0.2. The exact
    values must also lie in the 99% intervals (checks the sampler and the
    bound together). Catches: an accounting that reports per-attempt delta
    after selection (A must be flagged), and an accumulated accounting
    that under-covers (it must not)."""
    eng = fresh()
    v = f64_value(np.array([0.0, 1.0]))
    c, R, D, n_trials = Fraction(1, 2), 50, 0.2, 300
    master = np.random.default_rng(8086)
    trial_seeds = [[int.from_bytes(master.bytes(16), "little") for _ in range(R)] for _ in range(2 * n_trials)]
    # --- A: per-attempt delta 0.2
    dA = 0.2
    resA = [_retry(eng, v, dA, R, trial_seeds[t], c) for t in range(n_trials)]
    failsA = sum(f for _, f in resA)
    _, pg, pmng = _two_point_law(16, dA, c)
    exactA = 1 - (1 - pg) ** R + (1 - pg) ** (R - 1) * pmng
    ciA, ciA99 = mlog.proportion_ci(failsA, n_trials), mlog.proportion_ci(failsA, n_trials, 0.99)
    assert ciA["lo"] > dA and exactA > dA                       # per-attempt delta under-covers
    assert ciA99["lo"] <= float(exactA) <= ciA99["hi"]
    # --- A with the accumulated delta: P[fail and Delta_J <= Dt] <= Dt for thresholds fixed in advance
    acc_rows = []
    for Dt in (0.25, 0.45, 0.65, 0.85):
        js = [j for j in range(1, R + 1) if ba64.satisfies_le(compose.select_delta([dA] * j), Dt)]
        jmax = max(js) if js else 0
        cnt = sum(1 for j, f in resA if f and j <= jmax)
        exact = sum((1 - pg) ** (j - 1) * pg for j in range(1, jmax + 1)) + \
            ((1 - pg) ** (R - 1) * pmng if jmax >= R else 0)
        ci = mlog.proportion_ci(cnt, n_trials)
        acc_rows.append((Dt, jmax, cnt, ci["hi"], float(exact)))
        assert ci["hi"] < Dt and exact <= Fraction(Dt)
    # --- B: budget D split in advance, 2^-8 per attempt
    dB = 2.0 ** -8
    assert ba64.satisfies_le(compose.select_delta([dB] * R), D)
    assert compose.reliability_evidence(compose.select_delta([dB] * R), 0.0, 1 - D)   # delta_fault = 0: test setting
    resB = [_retry(eng, v, dB, R, trial_seeds[n_trials + t], c) for t in range(n_trials)]
    failsB = sum(f for _, f in resB)
    _, pgB, pmngB = _two_point_law(16, dB, c)
    exactB = 1 - (1 - pgB) ** R + (1 - pgB) ** (R - 1) * pmngB
    ciB, ciB99 = mlog.proportion_ci(failsB, n_trials), mlog.proportion_ci(failsB, n_trials, 0.99)
    assert ciB["hi"] < D and exactB <= Fraction(D)
    assert ciB99["lo"] <= float(exactB) <= ciB99["hi"]
    print(f"\n[computed] R-SELECT, v=[0,1], k=16, target c=1/2, R={R}, N={n_trials} trials per procedure:"
          f"\n  A per-attempt delta {dA}: committed bound failed {failsA}/{n_trials}, 95% CP "
          f"[{ciA['lo']:.3f}, {ciA['hi']:.3f}], exact {float(exactA):.4f} > claimed {dA}"
          + "".join(f"\n  A accumulated, Delta_j <= {Dt}: commits j <= {jm}, failed {cn}/{n_trials}, CP hi "
                    f"{hi:.4f}, exact {ex:.4f} <= {Dt}" for Dt, jm, cn, hi, ex in acc_rows)
          + f"\n  B budget {D} split (delta {dB} per attempt): failed {failsB}/{n_trials}, 95% CP "
            f"[{ciB['lo']:.4f}, {ciB['hi']:.4f}], exact {float(exactB):.5f} <= {D}")


# ================================================================ samples --
def test_sample_ops_shapes_types_and_laws():
    """Each sampler op returns the requested shape and etype, unknown bound
    with its note, and follows its law on a fixed seed: n = 1000 draws per
    check (eca.mlog.proportion_ci is exact up to about n = 1030), 99.9%
    Clopper-Pearson intervals around distribution-free proportions:
    rademacher P[+1] = 1/2 and only +-1; uniform in [low, high) with
    P[x < midpoint] = 1/2; normal P[x < mean] = 1/2 and
    P[|x - mean| < std] = erf(1/sqrt 2); sketch entries the same with mean 0,
    std 1. Each interval has half-width about 0.08 at n = 400, so std read
    as a variance (std = 2 gives P = 0.843 instead of 0.683) or a mean
    shifted by half a standard deviation (P[x < mean] = 0.69) is caught.
    Also: shape [] gives a scalar, zero-size shapes are allowed, bad params
    are refused."""
    eng = fresh()
    refused = cls_of(eng, "InputRefused")
    n = 400
    p1 = math.erf(1 / math.sqrt(2))

    def inside(count, p):
        ci = mlog.proportion_ci(int(count), n, 0.999)
        return ci["lo"] <= p <= ci["hi"]

    x = run(eng, S.OP_RADEMACHER, 5, {"shape": [n]}).outputs[0]
    assert x.repr.etype == "i8" and set(np.unique(x.data).tolist()) <= {-1, 1} and inside((x.data == 1).sum(), 0.5)
    x = run(eng, S.OP_UNIFORM, 6, {"shape": [n], "low": -2.0, "high": 3.0}).outputs[0].data
    assert x.min() >= -2.0 and x.max() < 3.0 and inside((x < 0.5).sum(), 0.5)
    x = run(eng, S.OP_NORMAL, 7, {"shape": [n], "mean": 1.5, "std": 2.0}).outputs[0].data
    assert inside((x < 1.5).sum(), 0.5) and inside((np.abs(x - 1.5) < 2.0).sum(), p1)
    o = run(eng, S.OP_SKETCH, 8, {"n": 20, "k": 20}).outputs[0]
    assert o.repr == Repr("f64", (20, 20)) and inside((np.abs(o.data) < 1.0).sum(), p1)
    for op in (S.OP_NORMAL, S.OP_UNIFORM, S.OP_RADEMACHER):
        o = run(eng, op, 9, {"shape": []}).outputs[0]
        assert o.repr.dims == () and o.data.shape == ()
        assert o.bound.kind == "unknown" and any("no deterministic reference" in t for t in o.bound.notes)
        assert run(eng, op, 9, {"shape": [3, 0]}).outputs[0].data.shape == (3, 0)
    for op, bad in ((S.OP_NORMAL, {"shape": [2], "std": -1.0}), (S.OP_NORMAL, {"shape": [-1]}),
                    (S.OP_NORMAL, {"shape": 3}), (S.OP_NORMAL, {}), (S.OP_NORMAL, {"shape": [2], "scale": 1}),
                    (S.OP_UNIFORM, {"shape": [2], "low": 1.0, "high": 1.0}),
                    (S.OP_UNIFORM, {"shape": [2], "low": -1e308, "high": 1e308}),
                    (S.OP_RADEMACHER, {"shape": [2 ** 20, 2 ** 20]}), (S.OP_SKETCH, {"n": 3}),
                    (S.OP_SKETCH, {"n": True, "k": 2})):
        with pytest.raises(refused):
            eng.execute(Call(op, [], bad, ExecContext(seed=1)))
    with pytest.raises(refused):
        eng.execute(Call(S.OP_NORMAL, [MEAN_V], {"shape": [2]}, ExecContext(seed=1)))
    with pytest.raises(refused):
        eng.execute(Call("linalg.matvec", [], {}, ExecContext(seed=1)))


# ============================================================ slow reports --
def _slow_selected(request) -> bool:
    expr = request.config.getoption("markexpr") or ""
    return ("slow" in expr and "not slow" not in expr) or os.environ.get("ECA_RUN_SLOW") == "1"


@pytest.mark.slow
def test_cost_model_timing_and_memory_report(request):
    """[measured] Wall time and tracemalloc peak of each op at sizes up to
    10^7 elements, 7 runs per cell (the smallest n with a 95% order-statistic
    median interval is 6), a fresh input Value per run so that mc.mean pays
    its first-call input digest. Asserts that every observation is below the
    descriptor's `upper` cost bound (time and memory) and prints the median
    with its interval and the bound/median ratio. Prototype limit: Python
    times on this host, OPENBLAS_NUM_THREADS as set by the caller. Run with
    -m slow."""
    if not _slow_selected(request):
        pytest.skip("timing report: run with -m slow (or ECA_RUN_SLOW=1)")
    import time
    import tracemalloc
    eng = fresh()
    rng = np.random.default_rng(31)
    cells = [(S.OP_NORMAL, None, {"shape": [s]}) for s in (10 ** 3, 10 ** 5, 10 ** 7)]
    cells += [(S.OP_UNIFORM, None, {"shape": [s]}) for s in (10 ** 3, 10 ** 7)]
    cells += [(S.OP_RADEMACHER, None, {"shape": [s]}) for s in (10 ** 3, 10 ** 7)]
    cells += [(S.OP_SKETCH, None, {"n": n, "k": n}) for n in (100, 3000)]
    cells += [(S.OP_MEAN, rng.uniform(0, 1, n), {"a": 0.0, "b": 1.0, "k": k, "delta": 1e-6})
              for n, k in ((10, 10), (10 ** 7, 10), (10, 10 ** 7), (10 ** 6, 10 ** 6))]
    print("\n[measured] sampler cost models vs observations (7 runs per cell):")
    for op, x, params in cells:
        ts, peaks = [], []
        for r in range(7):
            ins = [] if x is None else [f64_value(x.copy())]
            tracemalloc.start()
            t0 = time.perf_counter_ns()
            eng.execute(Call(op, ins, params, ExecContext(seed=1000 + r)))
            t1 = time.perf_counter_ns()
            peaks.append(tracemalloc.get_traced_memory()[1])
            tracemalloc.stop()
            ts.append(t1 - t0)
        sizes = S.op_sizes(op, [v.repr.dims for v in ins], params)
        cb = D.cost_bound(eng.op_entry(op)["cost_model"], sizes)
        mci = mlog.median_ci(ts)
        med = float(np.median(ts))
        print(f"  {op:24s} {str(sizes):28s} median {med / 1e6:9.3f} ms [{mci['lo'] / 1e6:.3f}, "
              f"{mci['hi'] / 1e6:.3f}]  bound/median {cb['time_ns'] / med:7.1f}  peak {max(peaks) / 1e6:8.2f} MB "
              f" bound/peak {cb['memory_bytes'] / max(peaks):5.1f}")
        assert max(ts) <= cb["time_ns"] and max(peaks) <= cb["memory_bytes"], (op, sizes)


@pytest.mark.slow
def test_hoeffding_coverage_other_vectors(request):
    """[computed] Coverage of mc.mean's bound on vectors other than the
    two-point one, N = 5000 seeds each (95% Clopper-Pearson half-width
    about 0.003 near full coverage): a skewed vector (mostly a, a few b), a
    many-valued vector strictly inside [a, b], and a range [a, b] wider than
    the data. Asserts the coverage interval's lower end is >= 1 - delta.
    Catches: a bound that covers only the symmetric two-point case. Run
    with -m slow."""
    if not _slow_selected(request):
        pytest.skip("statistical report: run with -m slow (or ECA_RUN_SLOW=1)")
    eng = fresh()
    rng = np.random.default_rng(99)
    configs = [
        ("skewed", np.array([0.0] * 95 + [1.0] * 5), 0.0, 1.0, 30, 0.05),
        ("many-valued", rng.uniform(-3.0, 5.0, 1000), -3.0, 5.0, 64, 0.1),
        ("wide range", rng.uniform(0.25, 0.75, 200), 0.0, 1.0, 10, 0.2),
    ]
    master = np.random.default_rng(5150)
    n_runs = 5000
    print("\n[computed] Hoeffding coverage, other vectors:")
    for name, x, a, b, k, delta in configs:
        v = f64_value(x)
        mu = sum(Fraction(float(t)) for t in x) / len(x)
        misses = 0
        for _ in range(n_runs):
            o = eng.execute(Call(S.OP_MEAN, [v], {"a": a, "b": b, "k": k, "delta": delta},
                                 ExecContext(seed=int.from_bytes(master.bytes(16), "little")))).outputs[0]
            misses += abs(Fraction(float(o.data)) - mu) > Fraction(float(o.bound.eps[0]))
        lo, hi = ci_complement(misses, n_runs)
        print(f"  {name:12s} k={k:3d} delta={delta}: {n_runs - misses}/{n_runs} covered, 95% CP [{lo:.4f}, {hi:.4f}]")
        assert lo >= 1 - delta
