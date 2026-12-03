"""Compiled BA64 (`sq0h.native`) against `sq0h.ba64` and formal's vectors.

Fixed: an outcome is either the same bits (signed zeros distinguished; any NaN
equals any NaN, since a NaN's payload carries no bound) or the same exception
class with the same message. The library is built fresh from `sq0h/native/ba64_native.c` by
`build.sh` into a temporary directory, so the tests never run a stale object.
Without a C compiler every test here is skipped.

Free: the random cases. They come from a public seed (SHA-256 of a fixed label),
sizes 1..300 drawn log-uniformly (small sizes are where tails and tiles change),
value regimes from normal to raw bit patterns (subnormal, huge, mixed-sign,
zero, inf, NaN), and layouts C, F, strided and negative-stride views. They are
a test distribution for agreement between two implementations, not a model of
any workload. theta (O(n^3) in the reference's Python loop) runs on cases with
n <= 48 plus a fixed list of sizes up to 300.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import warnings

import numpy as np
import pytest

from sq0h import ba64

HERE = os.path.dirname(os.path.abspath(__file__))
VEC_PATH = os.path.join(HERE, "vectors", "uncertainty-vectors.json")
BUILD = os.path.join(os.path.dirname(HERE), "sq0h", "native", "build.sh")
IS_X86_64 = platform.machine().lower() in ("x86_64", "amd64")
# The build's own scan, repeated here: FMA3/FMA4 or any x87 mnemonic (they all start with f).
SCAN = re.compile(r"^\s+[0-9a-f]+:\s+(v?f(n)?m(add|sub)|f[a-z])", re.M)


def _compiler():
    for c in (os.environ.get("CC"), "cc", "gcc", "clang"):
        if c and shutil.which(c):
            return shutil.which(c)
    return None


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    cc = _compiler()
    if cc is None:
        pytest.skip("no C compiler: native BA64 not built")
    out = tmp_path_factory.mktemp("ba64native")
    p = subprocess.run(["sh", BUILD], env=dict(os.environ, OUT=str(out), CC=cc),
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    return out


@pytest.fixture(scope="module")
def nat(built):
    from sq0h import native
    native.load(str(built / "libba64_native.so"))
    return native


# ----------------------------------------------------------------------------
# Outcome comparison
# ----------------------------------------------------------------------------

def _bits(a) -> np.ndarray:
    a = np.array(a, dtype=np.float64).reshape(-1)
    b = a.view(np.uint64).copy()
    b[np.isnan(a)] = 0x7FF8000000000000          # all NaNs compare equal
    return b


def outcome(f, *args, **kw):
    try:
        with warnings.catch_warnings(), np.errstate(all="ignore"):
            warnings.simplefilter("ignore")
            r = f(*args, **kw)
    except Exception as e:  # the class and the message are the outcome
        return ("raise", type(e).__name__, str(e))
    if isinstance(r, tuple):
        return tuple(outcome(lambda v=v: v) for v in r)
    if isinstance(r, np.ndarray):
        return ("array", r.shape, _bits(r).tobytes())
    if not isinstance(r, (float, np.floating)):
        return ("type", type(r).__name__)
    return ("value", int(_bits(r)[0]))


def show(o):
    if o and o[0] == "value":
        return float(np.uint64(o[1]).view(np.float64)).hex()
    return str(o)[:120]


# ----------------------------------------------------------------------------
# Build and floating-point mode
# ----------------------------------------------------------------------------

def test_object_has_no_fma_or_x87(built):
    dis = built / "ba64_native.dis"
    if not dis.exists():
        pytest.skip("objdump not available: scan not possible")
    text = dis.read_text()
    assert "<ba64n_theta_inf_up>:" in text
    assert SCAN.findall(text) == []


@pytest.mark.skipif(not IS_X86_64, reason="positive control uses x86-64 FMA and x87")
def test_scan_catches_fma_and_x87(tmp_path):
    """Positive control: the scan finds an FMA and an x87 instruction when present."""
    cc = _compiler()
    if cc is None or shutil.which("objdump") is None:
        pytest.skip("no compiler or objdump")
    src = tmp_path / "ctl.c"
    src.write_text("double f(double a, double b, double c) { return a * b + c; }\n"
                   "long double g(long double a, long double b) { return a * b; }\n")
    obj = tmp_path / "ctl.o"
    subprocess.run([cc, "-O2", "-mfma", "-ffp-contract=fast", "-c", "-o", str(obj), str(src)], check=True)
    dis = subprocess.run(["objdump", "-d", "--no-show-raw-insn", str(obj)], check=True,
                         capture_output=True, text=True).stdout
    found = {m.group(1) for m in SCAN.finditer(dis)}
    assert any(x.startswith("vfmadd") or x.startswith("vfm") for x in found), dis
    assert any(not x.startswith("v") for x in found), dis


def test_fp_mode_report_passes(nat):
    rep = nat.check_fp_mode()
    assert rep and all(rep.values())
    if IS_X86_64:
        assert {"native.simd.no_daz_mul", "native.mxcsr.no_daz", "native.scalar.no_ftz_div"} <= set(rep)


def test_probe_set_mirrors_reference(nat):
    """The native scalar and SIMD probe sets are the reference's probes, by name."""
    ref = [p[0] for p in getattr(ba64, "_PROBES", ())]
    if not ref:
        pytest.skip("sq0h.ba64 has no _PROBES table (version before review dot2-adversarial F1)")
    rep = nat.fp_mode_report()
    for path in ("scalar",) + (("simd",) if IS_X86_64 else ()):
        assert sorted(k.split(".", 2)[2] for k in rep if k.startswith(f"native.{path}.")) == sorted(ref)


_HELPER = r"""
#include <xmmintrin.h>
unsigned get_csr(void) { return _mm_getcsr(); }
void set_csr(unsigned v) { _mm_setcsr(v); }
"""
MODES = {"FTZ": 0x8000, "DAZ": 0x0040, "FTZ+DAZ": 0x8040, "RU": 0x4000, "RD": 0x2000, "RZ": 0x6000}


@pytest.fixture(scope="module")
def csr(tmp_path_factory):
    if not IS_X86_64:
        pytest.skip("MXCSR is x86")
    cc = _compiler()
    if cc is None:
        pytest.skip("no C compiler")
    d = tmp_path_factory.mktemp("csr")
    (d / "csr.c").write_text(_HELPER)
    subprocess.run([cc, "-O2", "-shared", "-fPIC", "-o", str(d / "csr.so"), str(d / "csr.c")], check=True)
    lib = ctypes.CDLL(str(d / "csr.so"))
    lib.get_csr.restype = ctypes.c_uint
    lib.set_csr.argtypes = [ctypes.c_uint]
    return lib


def _under(csr, bits, f):
    """Run f() with MXCSR control bits ORed with `bits`; always restore."""
    saved = csr.get_csr()
    try:
        csr.set_csr((saved & ~0xE040) | bits)
        try:
            return ("ok", f())
        except Exception as e:
            return ("raise", e)
    finally:
        csr.set_csr(saved)


@pytest.mark.parametrize("mode", list(MODES))
def test_native_refuses_each_forbidden_mode(nat, csr, mode):
    rep = _under(csr, MODES[mode], nat.fp_mode_report)
    assert rep[0] == "ok" and not all(rep[1].values()), rep
    for f in (nat.check_fp_mode, lambda: nat.vec_norm_inf(np.ones(3)),
              lambda: nat.residual_norm_bound_inf(np.eye(3), np.ones(3), np.ones(3))):
        r = _under(csr, MODES[mode], f)
        assert r[0] == "raise" and isinstance(r[1], ba64.FPModeError), (mode, r)
    assert all(nat.fp_mode_report().values())         # restored


@pytest.mark.parametrize("mode", list(MODES))
def test_reference_refuses_each_forbidden_mode(csr, mode):
    """Regression test for review dot2-adversarial F1 in sq0h.ba64: with `==` probes
    (sq0h.ba64 at 08595f3) check_fp_mode passed under DAZ and FTZ+DAZ, because an x86
    comparison also obeys DAZ [measured, 2026-12-02]; bit-pattern probes refuse."""
    r = _under(csr, MODES[mode], ba64.check_fp_mode)
    assert r[0] == "raise" and isinstance(r[1], ba64.FPModeError), f"ba64.check_fp_mode passed under {mode}"


def test_eq_comparison_obeys_daz(csr):
    """The mechanism: under DAZ, 0.0 == 2^-1073 is True on x86 (both read as 0)."""
    tiny = float.fromhex("0x1p-1073")
    r = _under(csr, MODES["DAZ"], lambda: (0.0 == tiny, tiny * 1.0 == tiny))
    assert r == ("ok", (True, True))
    assert (0.0 == tiny) is False


# ----------------------------------------------------------------------------
# nextUp / nextDown
# ----------------------------------------------------------------------------

EDGES = [0.0, -0.0, 5e-324, -5e-324, 2.225073858507201e-308, -2.225073858507201e-308,
         2.2250738585072014e-308, -2.2250738585072014e-308, 1.0, -1.0, 0.9999999999999999,
         -0.9999999999999999, 1.7976931348623157e308, -1.7976931348623157e308, math.inf, -math.inf, math.nan]


def test_bitform_nextafter_matches_math_nextafter(nat):
    rng = np.random.default_rng(int.from_bytes(hashlib.sha256(b"sq0h native ba64 nextafter").digest()[:8], "little"))
    raw = rng.integers(0, 2**64, size=50000, dtype=np.uint64).view(np.float64)
    xs = np.concatenate([np.array(EDGES * 2), raw, np.array(EDGES)])   # odd total: exercises the scalar tail
    for direction, target in ((1, math.inf), (-1, -math.inf)):
        got = nat.nextafter_array(xs, direction)
        want = np.array([math.nextafter(float(v), target) for v in xs])
        assert np.array_equal(_bits(got), _bits(want))
    assert nat.fp_mode_report()["native.selftest.nextup"]


# ----------------------------------------------------------------------------
# Formal's vectors
# ----------------------------------------------------------------------------

def h(s):
    return float.fromhex(s) if isinstance(s, str) else float(s)


def M(rows):
    return np.array([[h(v) for v in r] for r in rows], dtype=np.float64)


def V(xs):
    return np.array([h(v) for v in xs], dtype=np.float64)


def _impl(mod):
    return {
        "add_up": lambda a, b: mod.add_up(h(a), h(b)),
        "sub_down": lambda a, b: mod.sub_down(h(a), h(b)),
        "mul_up": lambda a, b: mod.mul_up(h(a), h(b)),
        "sqrt_up": lambda a: mod.sqrt_up(h(a)),
        "sqrt_down": lambda a: mod.sqrt_down(h(a)),
        "sum_up": lambda xs: mod.sum_up([h(x) for x in xs]),
        "gamma_up": lambda n, u="0x1.0p-53": mod.gamma_up(n, h(u)),
        "residual_rn": lambda A, b, x: mod.residual_rn(M(A), V(b), V(x)),
        "residual_bound_inf": lambda A, b, x: mod.residual_norm_bound_inf(M(A), V(b), V(x)),
        "inv_theta_inf": lambda A, R: mod.theta_inf_up(M(A), M(R)),
        "inv_norm_bound_certified_inf": lambda A, R: mod.inv_norm_bound_inf_up(M(A), M(R)),
        "solve_forward_bound_inf": lambda N, r, ea, eb, x: mod.solve_forward_bound_inf(h(N), h(r), h(ea), h(eb), V(x)),
        "backward_error_inf": lambda A, b, x, r: mod.backward_error_inf_up(M(A), V(b), V(x), h(r)),
    }


with open(VEC_PATH) as _f:
    VECTORS = json.load(_f)["vectors"]
_FNS = set(_impl(ba64))


@pytest.mark.parametrize("vec", [v for v in VECTORS if v["fn"] in _FNS], ids=lambda v: v["id"] + ":" + v["fn"])
def test_vector(nat, vec):
    got = outcome(_impl(nat)[vec["fn"]], *vec["args"])
    ref = outcome(_impl(ba64)[vec["fn"]], *vec["args"])
    want = vec["out"]
    want = ("array", (len(want),), _bits([h(w) for w in want]).tobytes()) if isinstance(want, list) \
        else ("value", int(_bits(h(want))[0]))
    assert got == want, f"{vec['id']}: native {show(got)} want {vec['out']}"
    assert got == ref


# ----------------------------------------------------------------------------
# Random cases
# ----------------------------------------------------------------------------

def _rng(label: str):
    return np.random.default_rng(int.from_bytes(hashlib.sha256(label.encode()).digest()[:8], "little"))


REGIMES = ("normal", "scales", "subnormal", "huge", "zeros", "bits", "ints")


def values(rng, shape, regime):
    if regime == "normal":
        v = rng.standard_normal(shape)
    elif regime == "scales":                     # mixed sign, exponents across the whole range
        v = np.ldexp(rng.uniform(-1.0, 1.0, shape), rng.integers(-1074, 1024, shape))
    elif regime == "subnormal":
        v = rng.integers(-2**52, 2**52, shape).astype(np.float64) * 2.0 ** -1074
    elif regime == "huge":
        v = rng.uniform(-1.0, 1.0, shape) * 1.7976931348623157e308
    elif regime == "zeros":
        v = rng.standard_normal(shape)
        v[rng.random(shape) < 0.7] = 0.0
        v[rng.random(shape) < 0.2] = -0.0
    elif regime == "bits":                       # raw patterns: NaN, inf, subnormal, huge
        v = rng.integers(0, 2**64, size=shape, dtype=np.uint64).view(np.float64).copy()
    else:                                        # small integers: many ties and exact zeros
        v = rng.integers(-3, 4, shape).astype(np.float64)
    return v


SPECIALS = np.array([np.inf, -np.inf, np.nan, 0.0, -0.0, 5e-324, -5e-324, 1.7976931348623157e308,
                     -1.7976931348623157e308, 2.2250738585072014e-308])


def inject(rng, v, p):
    if p > 0 and v.size:
        mask = rng.random(v.shape) < p
        v[mask] = rng.choice(SPECIALS, size=int(mask.sum()))
    return v


def layout(rng, a, kind):
    if kind == "C":
        return np.ascontiguousarray(a)
    if kind == "F":
        return np.asfortranarray(a)
    if kind == "strided":
        big = np.zeros(tuple(2 * s + 1 for s in a.shape))
        sl = tuple(slice(1, None, 2) for _ in a.shape)
        big[sl] = a
        return big[sl]
    # negative strides, same values
    rev = tuple(slice(None, None, -1) for _ in a.shape)
    return np.ascontiguousarray(a[rev])[rev]


def size(rng):
    return int(min(300, max(1, round(math.exp(rng.uniform(0.0, math.log(300.5)))))))


def make_case(rng, k):
    n = size(rng)
    m = n if rng.random() < 0.8 else size(rng)
    p = float(rng.choice([0.0, 0.0, 0.001, 0.02, 0.2]))
    A = inject(rng, values(rng, (m, n), REGIMES[rng.integers(len(REGIMES))]), p)
    b = inject(rng, values(rng, (m,), REGIMES[rng.integers(len(REGIMES))]), p)
    x = inject(rng, values(rng, (n,), REGIMES[rng.integers(len(REGIMES))]), p)
    kinds = ("C", "F", "strided", "neg")
    lay = kinds[k % 4]
    return layout(rng, A, lay), layout(rng, b, kinds[rng.integers(4)]), layout(rng, x, kinds[rng.integers(4)]), lay


N_CASES = 1200


def test_random_cases_bit_identical(nat):
    rng = _rng("sq0h native ba64 random cases v1")
    counts = {}
    sizes = set()
    mism = []

    def cmp(name, f_ref, f_nat, *args, **kw):
        a, b_ = outcome(f_ref, *args, **kw), outcome(f_nat, *args, **kw)
        counts[name] = counts.get(name, 0) + 1
        if a != b_ and len(mism) < 10:
            mism.append((name, args[0].shape if hasattr(args[0], "shape") else args, show(a), show(b_)))

    for k in range(N_CASES):
        A, b, x, lay = make_case(rng, k)
        sizes.add(A.shape[1])
        cmp("residual_rn", ba64.residual_rn, nat.residual_rn, A, b, x)
        cmp("residual_norm_bound_inf", ba64.residual_norm_bound_inf, nat.residual_norm_bound_inf, A, b, x)
        with np.errstate(all="ignore"):
            rh = ba64.residual_rn(A, b, x)
        cmp("residual_norm_bound_inf[rhat]", lambda *a: ba64.residual_norm_bound_inf(*a, rhat=rh),
            lambda *a: nat.residual_norm_bound_inf(*a, rhat=rh), A, b, x)
        # a finite r_hat passed in makes the zero-factor rule (0 * inf = 0) observable in the bound
        cmp("residual_norm_bound_inf[rhat0]", lambda *a: ba64.residual_norm_bound_inf(*a, rhat=np.zeros(1)),
            lambda *a: nat.residual_norm_bound_inf(*a, rhat=np.zeros(1)), A, b, x)
        cmp("residual_and_bound_inf",
            lambda A_, b_, x_: (ba64.residual_rn(A_, b_, x_), ba64.residual_norm_bound_inf(A_, b_, x_, rhat=rh)),
            nat.residual_and_bound_inf, A, b, x)
        cmp("rowsum_up", ba64.rowsum_up, nat.rowsum_up, A)
        cmp("rowsum_down", ba64.rowsum_down, nat.rowsum_down, A)
        cmp("mat_norm_inf_up", ba64.mat_norm_inf_up, nat.mat_norm_inf_up, A)
        cmp("mat_norm_inf_down", ba64.mat_norm_inf_down, nat.mat_norm_inf_down, A)
        cmp("vec_norm_inf", ba64.vec_norm_inf, nat.vec_norm_inf, x)
        r_bound = float(rng.choice([0.0, 1e-300, 1.0, np.inf, np.nan, float(rng.standard_normal())]))
        cmp("backward_error_inf_up", ba64.backward_error_inf_up, nat.backward_error_inf_up, A, b, x, r_bound)
        Nn, ea, eb = (float(v) for v in inject(rng, np.abs(values(rng, (3,), REGIMES[rng.integers(len(REGIMES))])), 0.1))
        cmp("solve_forward_bound_inf", ba64.solve_forward_bound_inf, nat.solve_forward_bound_inf,
            Nn, r_bound, ea, eb, x)
        if A.shape[0] == A.shape[1] and A.shape[0] <= 48:
            if rng.random() < 0.5:
                with np.errstate(all="ignore"):
                    try:
                        R = np.linalg.inv(np.ascontiguousarray(A))
                    except np.linalg.LinAlgError:
                        R = values(rng, A.shape, "normal")
                if not np.all(np.isfinite(R)):
                    R = values(rng, A.shape, "normal")
            else:
                R = inject(rng, values(rng, A.shape, REGIMES[rng.integers(len(REGIMES))]), p=0.01)
            R = layout(rng, R, ("C", "F", "strided", "neg")[rng.integers(4)])
            cmp("theta_inf_up", ba64.theta_inf_up, nat.theta_inf_up, A, R)
            cmp("inv_norm_bound_inf_up", ba64.inv_norm_bound_inf_up, nat.inv_norm_bound_inf_up, A, R)
            th = float(rng.choice([0.5, 0.999, 1.0, np.nan]))
            cmp("inv_norm_bound_inf_up[theta]", ba64.inv_norm_bound_inf_up, nat.inv_norm_bound_inf_up, A, R, th)

    print("native random cases per function:", counts, "sizes", min(sizes), "..", max(sizes))
    assert not mism, mism
    for name in ("residual_rn", "residual_norm_bound_inf", "rowsum_up", "rowsum_down", "mat_norm_inf_up",
                 "mat_norm_inf_down", "backward_error_inf_up", "solve_forward_bound_inf"):
        assert counts[name] >= 1000, (name, counts[name])
    assert counts["theta_inf_up"] >= 400, counts
    assert min(sizes) == 1 and max(sizes) >= 250, sorted(sizes)[-5:]


@pytest.mark.parametrize("n", [2, 3, 127, 128, 129, 255, 256, 257, 300])
def test_theta_sizes_and_layouts(nat, n):
    """Sizes around the tile edges (2-lane SIMD, IB=4 rows, JB=256 columns), well-conditioned A, R = inv(A)."""
    rng = _rng(f"sq0h native ba64 theta n={n}")
    A = rng.standard_normal((n, n)) + n * np.eye(n)
    R = np.linalg.inv(A)
    R2 = R.copy()
    R2[n // 2, n // 3] = np.inf                   # makes the lower sums NaN somewhere: Inapplicable
    ref = outcome(ba64.theta_inf_up, A, R)
    assert ref[0] == "value" and float(np.uint64(ref[1]).view(np.float64)) < 1.0
    ref_inv = outcome(ba64.inv_norm_bound_inf_up, A, R, float(np.uint64(ref[1]).view(np.float64)))
    for la in ("C", "F", "neg"):
        for lr in ("C", "F", "strided"):
            Al, Rl = layout(rng, A, la), layout(rng, R, lr)
            assert outcome(nat.theta_inf_up, Al, Rl) == ref, (la, lr)
            assert outcome(nat.inv_norm_bound_inf_up, Al, Rl) == ref_inv, (la, lr)
    assert outcome(nat.theta_inf_up, A, R2) == outcome(ba64.theta_inf_up, A, R2)


@pytest.mark.parametrize("n", [1, 2, 7, 8, 9, 17, 255, 256, 257, 300])
def test_residual_tile_edges(nat, n):
    """Row counts around the tiles (256 rows for F order, 8 for C order) and odd tails, both layouts."""
    rng = _rng(f"sq0h native ba64 residual n={n}")
    A = rng.standard_normal((n, n))
    x = rng.standard_normal(n)
    b = A @ x
    for la in ("C", "F"):
        Al = layout(rng, A, la)
        assert outcome(nat.residual_rn, Al, b, x) == outcome(ba64.residual_rn, A, b, x)
        assert outcome(nat.residual_norm_bound_inf, Al, b, x) == outcome(ba64.residual_norm_bound_inf, A, b, x)


@pytest.mark.parametrize("bad", [np.inf, -np.inf, np.nan])
def test_zero_factor_rule_in_residual_bound(nat, bad):
    """Rule 7.1 item 6: |a_ij| |x_j| with x_j = 0 is exactly 0 before rounding, even if a_ij is inf or NaN."""
    for n in (1, 2, 3, 5, 8):
        A = np.ones((n, n))
        A[:, 0] = bad
        x = np.ones(n)
        x[0] = 0.0
        for la in ("C", "F"):
            Al = layout(None, A, la)
            got = outcome(nat.residual_norm_bound_inf, Al, np.ones(n), x, rhat=np.zeros(n))
            assert got == outcome(ba64.residual_norm_bound_inf, A, np.ones(n), x, rhat=np.zeros(n))
            assert got[0] == "value" and math.isfinite(float(np.uint64(got[1]).view(np.float64)))
        # the other factor: x_j = inf or NaN against a zero column of A
        B = np.ones((n, n))
        B[:, -1] = 0.0
        B[0, -1] = -0.0
        y = np.ones(n)
        y[-1] = bad
        for la in ("C", "F"):
            got = outcome(nat.residual_norm_bound_inf, layout(None, B, la), np.ones(n), y, rhat=np.zeros(n))
            assert got == outcome(ba64.residual_norm_bound_inf, B, np.ones(n), y, rhat=np.zeros(n))
            assert got[0] == "value" and math.isfinite(float(np.uint64(got[1]).view(np.float64)))


NAN_PAYLOADS = [0x7FF8000000000000, 0xFFF8000000000000, 0x7FFFFFFFFFFFFFFF, 0xFFFFFFFFFFFFFFFF,
                0x7FF0000000000001, 0xFFF0000000000001]


@pytest.mark.parametrize("payload", NAN_PAYLOADS, ids=hex)
def test_nan_payloads(nat, payload):
    """Every NaN is +inf in an upper bound, whatever its payload: all-ones payloads wrap to a zero
    under a bare bits+1, so they test that NaN is mapped before nextUp."""
    nan = np.array([payload], dtype=np.uint64).view(np.float64)[0]
    for n in (1, 2, 3, 4):
        A = np.ones((n, n))
        A[0, -1] = nan
        for f in ("rowsum_up", "rowsum_down", "mat_norm_inf_up", "mat_norm_inf_down"):
            assert outcome(getattr(nat, f), A) == outcome(getattr(ba64, f), A), (f, n)
        for la in ("C", "F"):
            args = (layout(None, A, la), np.ones(n), np.ones(n))
            kw = {"rhat": np.zeros(n)}
            assert outcome(nat.residual_norm_bound_inf, *args, **kw) == \
                outcome(ba64.residual_norm_bound_inf, A, np.ones(n), np.ones(n), **kw)
        R = np.eye(n)
        R[-1, 0] = nan
        assert outcome(nat.theta_inf_up, np.eye(n), R) == outcome(ba64.theta_inf_up, np.eye(n), R)
    assert np.array_equal(_bits(nat.nextafter_array([nan] * 3, 1)), _bits([nan] * 3))


def test_scalar_ops_random(nat):
    rng = _rng("sq0h native ba64 scalar ops v1")
    k = 6000
    a = np.concatenate([rng.integers(0, 2**64, size=k, dtype=np.uint64).view(np.float64),
                        rng.choice(SPECIALS, size=k), np.ldexp(rng.uniform(-1, 1, k), rng.integers(-1074, 1024, k))])
    b = rng.permutation(a)
    two = ("add_up", "sub_up", "mul_up", "div_up", "add_down", "sub_down", "mul_down", "div_down")
    one = ("sqrt_up", "sqrt_down")
    bad = []
    for i in range(a.size):
        x, y = float(a[i]), float(b[i])
        for name in two:
            if outcome(getattr(ba64, name), x, y) != outcome(getattr(nat, name), x, y):
                bad.append((name, x.hex(), y.hex()))
        for name in one:
            if outcome(getattr(ba64, name), x) != outcome(getattr(nat, name), x):
                bad.append((name, x.hex()))
    for _ in range(300):
        t = [float(v) for v in inject(rng, values(rng, (int(rng.integers(0, 12)),),
                                                   REGIMES[rng.integers(len(REGIMES))]), 0.1)]
        for name in ("sum_up", "sum_down"):
            if outcome(getattr(ba64, name), t) != outcome(getattr(nat, name), t):
                bad.append((name, t))
    for n_ in (0, 1, 2, 5, 17, 2**20, 2**52, 2**53 - 1):
        for u in (ba64.U64, 2.0 ** -24, 0.5, 1.0, np.nan, np.inf, 0.0):
            if outcome(ba64.gamma_up, n_, u) != outcome(nat.gamma_up, n_, u):
                bad.append(("gamma_up", n_, u))
    assert not bad, bad[:10]


@pytest.mark.parametrize("case", ["empty_cols", "empty_rows", "b_long", "x_2d", "theta_rect", "vec_empty"])
def test_domain_falls_back_to_reference(nat, case):
    A = np.ones((3, 2))
    calls = {
        "empty_cols": [("residual_rn", (np.ones((3, 0)), np.ones(3), np.ones(0))),
                       ("rowsum_up", (np.ones((3, 0)),)), ("mat_norm_inf_up", (np.ones((3, 0)),))],
        "empty_rows": [("rowsum_down", (np.ones((0, 3)),)), ("mat_norm_inf_down", (np.ones((0, 3)),))],
        "b_long": [("residual_rn", (A, np.ones(4), np.ones(2))),
                   ("residual_norm_bound_inf", (A, np.ones(4), np.ones(2)))],
        "x_2d": [("residual_rn", (A, np.ones(3), np.ones((2, 1))))],
        "theta_rect": [("theta_inf_up", (A, np.ones((2, 3)))), ("inv_norm_bound_inf_up", (A, np.ones((2, 3))))],
        "vec_empty": [("vec_norm_inf", (np.ones(0),)), ("solve_forward_bound_inf", (1.0, 0.0, 0.0, 0.0, np.ones(0)))],
    }[case]
    for name, args in calls:
        assert outcome(getattr(nat, name), *args) == outcome(getattr(ba64, name), *args), name
