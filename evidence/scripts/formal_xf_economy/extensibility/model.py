"""The harness's model of generations, of the elements each one adds, and of the values that use them.

Everything here is candidate-agnostic: values are semantics.py RichValues (the strict rich form of the economy
harness) plus two harness keys, and every element is defined by what a value carries, not by how a candidate encodes
it. A candidate's adapter decides the wire form.

GENERATIONS. A chain: G1 is the baseline; each later generation adds one element (FEATURES[g-2]) and knows every
earlier one. Independent parallel extensions (two vendors adding different elements) are NOT modelled.

  G2 MODE    a new magnitude encoding mode. Pure encoding: no value changes. Values whose bounds carry magnitudes
             are eligible (class E); values whose bound kind carries none cannot use it (class I).
  G3 SEEDS   a new encoding form for seeds. Pure encoding. Values with seeds are eligible (E).
  G4 COLUMN  a new per-member attribute, safe to ignore and copy-safe: in the rich form a value-level child record
             of type COL_T with a per-value body (class N, non-critical). A candidate may give it a compact column.
  G5 IGN     a new safe-to-ignore, not-copy-safe child: a value-level record of type IGN_T, and on some values also a
             BOUND-level one (class N).
  G6 CRIT    a new must-understand child: the harness key "x_crit" (hex) on a value (class D, critical). A reader
             that does not know it must refuse that value; one that does returns x_crit.
  G7 ETYPE   a new element type, "f8e4m3" (1 byte per element) (class D).
  G8 KIND    a new bound kind, "abs.ulp", with one array of magnitudes laid out like "abs" (class D).

Every workload interleaves blocks of values that carry the element with blocks that cannot (class I), so a reader
that refuses more than what depends on the element is visible (P2).
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import hmac
import math
import os
import random
import struct
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))          # evidence/scripts/formal_xf_economy
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import semantics as S  # noqa: E402
from semantics import xf  # noqa: E402

FEATURES = ["MODE", "SEEDS", "COLUMN", "IGN", "CRIT", "ETYPE", "KIND"]
GENERATIONS = list(range(1, len(FEATURES) + 2))            # 1..8
NEWEST = GENERATIONS[-1]
ENCODING_FEATURES = ("MODE", "SEEDS")                      # no value changes; only the bytes may
NONCRITICAL_FEATURES = ("COLUMN", "IGN")
CRITICAL_FEATURES = ("CRIT", "ETYPE", "KIND")


def gen_of(feature: str) -> int:
    return FEATURES.index(feature) + 2


def known(gen: int) -> set:
    return set(FEATURES[:gen - 1])


# ------------------------------------------------------------------ the new elements (harness-defined) --
# Type numbers: id*4 + flags (bit0 safe-to-ignore, bit1 copy-safe). Ids 4097..4099 are used by no registry, candidate
# or workload in this tree (workloads.py uses 4096 as U_WIDE); each is a 2-byte uvarint.
IGN_T = 4097 * 4 + 1     # 0x4005: safe-to-ignore, not copy-safe
COL_T = 4098 * 4 + 3     # 0x400B: safe-to-ignore, copy-safe (the per-member attribute)
CRIT_T = 4099 * 4 + 0    # 0x400C: must-understand (adapters may use it as the wire type of "x_crit")
NEW_ETYPE, NEW_ETYPE_CODE = "f8e4m3", 14
NEW_KIND = "abs.ulp"
NONCRIT_TYPES = {IGN_T: "IGN", COL_T: "COLUMN"}


@contextlib.contextmanager
def registry(etype: bool = False, kind: bool = False):
    """Teach the eca.xf reference codec (shared by semantics.py and every adapter that uses xf.py) the G7 etype and
    the G8 bound kind for the duration of the block. Restores the registry afterwards, even on error."""
    added_e = added_k = False
    try:
        if etype and NEW_ETYPE_CODE not in xf.ETYPES:
            xf.ETYPES[NEW_ETYPE_CODE] = (NEW_ETYPE, 1, None, "float")
            xf.ETYPE_CODE[NEW_ETYPE] = NEW_ETYPE_CODE
            added_e = True
        if kind and NEW_KIND not in xf.KINDS:
            xf.KINDS.append(NEW_KIND)
            added_k = True
        yield
    finally:
        if added_e:
            del xf.ETYPES[NEW_ETYPE_CODE]
            del xf.ETYPE_CODE[NEW_ETYPE]
        if added_k:
            xf.KINDS.remove(NEW_KIND)


def registry_for(gen: int):
    return registry(etype=gen >= gen_of("ETYPE"), kind=gen >= gen_of("KIND"))


# ------------------------------------------------------------------ value builders --
ENG = ["11" * 16, "22" * 16, "33" * 16]


def _rec(t, body: bytes):
    return {"t": t, "v": 1, "body": body.hex()}


def _scalar(rng, i, bound=None, op_tag=None):
    x = rng.uniform(1.0, 1000.0) * (1 if rng.random() < 0.5 else -1)
    b = bound if bound is not None else {"kind": "exact", "sense": "forward", "derivation": "certified"}
    op = f"x.{'keep' if (op_tag if op_tag is not None else i) % 2 == 0 else 'drop'}"
    return {"repr": {"etype": "f64", "dims": []}, "bound": b,
            "prov": {"origin": "engine-output", "producer": ENG[0], "op": op}, "data": struct.pack("<d", x)}


def _op(i):
    return f"x.{'keep' if i % 2 == 0 else 'drop'}"


def _mode_value(rng, i, m=8):
    """f64[m], element-granularity abs bound with eps_k = |x_k| * 2^-53 exactly (a POW2-shaped bound)."""
    xs = [rng.uniform(1e-3, 1e3) * (1 if rng.random() < 0.5 else -1) for _ in range(m)]
    eps = [math.ldexp(abs(x), -53) for x in xs]
    b = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max", "gran": "element",
         "mtype": "f64", "eps": eps}
    return {"repr": {"etype": "f64", "dims": [m]}, "bound": b,
            "prov": {"origin": "engine-output", "producer": ENG[1], "op": _op(i)},
            "data": struct.pack(f"<{m}d", *xs)}


def plain(n=10, seed=100):
    """Values that use no element beyond G1: f64 scalars, exact bound, no seed, no extension."""
    rng = random.Random(seed)
    return [_scalar(rng, i) for i in range(n)]


def _interleave(n_blocks, block, make_e, make_i):
    """Blocks of `block` E/D/N values, then `block` I values, n_blocks times. Returns (values, classes)."""
    vals, cls = [], []
    k = 0
    for _ in range(n_blocks):
        for _ in range(block):
            v, c = make_e(k)
            vals.append(v)
            cls.append(c)
            k += 1
        for _ in range(block):
            vals.append(make_i(k))
            cls.append("I")
            k += 1
    return vals, cls


def workload(feature: str, n_blocks=4, block=5, seed=None):
    """The values for one element, interleaved with values that cannot use it. Returns (values, classes):
    class E = may use an encoding element (refusal allowed, misreading not), N = carries a non-critical extension (must
    be delivered), D = depends on a critical element (an older reader must refuse it), I = independent (must be
    delivered exactly by every reader that knows everything else)."""
    rng = random.Random(seed if seed is not None else 1000 + FEATURES.index(feature))
    if feature == "MODE":
        return _interleave(n_blocks, block, lambda k: (_mode_value(rng, k), "E"), lambda k: _scalar(rng, k))
    if feature == "SEEDS":
        s0 = int.from_bytes(bytes.fromhex("00000000fffffff0"), "big")
        cnt = [0]

        def e(k):
            v = _scalar(rng, k)
            v["prov"]["seed"] = ((s0 + 2 * cnt[0]) % (1 << 64)).to_bytes(8, "big").hex()  # stride 2, wraps 2^32 digits
            cnt[0] += 1
            return v, "E"
        return _interleave(n_blocks, block, e, lambda k: _scalar(rng, k))
    if feature == "COLUMN":
        def e(k):
            v = _scalar(rng, k)
            v["unknown"] = [_rec(COL_T, struct.pack(">Q", 0xC0100000 + 7 * k))]
            return v, "N"
        return _interleave(n_blocks, block, e, lambda k: _scalar(rng, k))
    if feature == "IGN":
        def e(k):
            v = _scalar(rng, k)
            v["unknown"] = [_rec(IGN_T, b"ign-value")]
            if k % 3 == 0:
                v["bound"] = dict(v["bound"], unknown=[_rec(IGN_T, b"ign-bound")])
            return v, "N"
        return _interleave(n_blocks, block, e, lambda k: _scalar(rng, k))
    if feature == "CRIT":
        def e(k):
            v = _scalar(rng, k)
            v["x_crit"] = struct.pack(">I", 0xC1170000 + k).hex()
            return v, "D"
        return _interleave(n_blocks, block, e, lambda k: _scalar(rng, k))
    if feature == "ETYPE":
        def e(k):
            v = _scalar(rng, k)
            v["repr"] = {"etype": NEW_ETYPE, "dims": [4]}
            v["data"] = bytes(rng.randrange(256) for _ in range(4))
            return v, "D"
        return _interleave(n_blocks, block, e, lambda k: _scalar(rng, k))
    if feature == "KIND":
        def e(k):
            v = _scalar(rng, k)
            x = struct.unpack("<d", v["data"])[0]
            v["bound"] = {"kind": NEW_KIND, "sense": "forward", "derivation": "certified", "norm": "max",
                          "gran": "tensor", "mtype": "f64", "eps": [math.ldexp(abs(x), -52)]}
            return v, "D"

        def i(k):
            v = _scalar(rng, k)
            x = struct.unpack("<d", v["data"])[0]
            v["bound"] = {"kind": "abs", "sense": "forward", "derivation": "certified", "norm": "max",
                          "gran": "tensor", "mtype": "f64", "eps": [math.ldexp(abs(x), -52)]}
            return v
        return _interleave(n_blocks, block, e, i)
    raise KeyError(feature)


def archive(gen: int):
    """Everything a generation-`gen` writer can express: the encoding and non-critical workloads (whose values every
    generation can express), the critical ones up to gen, and plain values. Returns (values, classes, features)."""
    vals, cls, feats = [], [], []
    for f in FEATURES:
        if f in CRITICAL_FEATURES and gen_of(f) > gen:
            continue
        v, c = workload(f, n_blocks=2, block=3)
        vals += v
        cls += c
        feats += [f] * len(v)
    p = plain(6, seed=200 + gen)
    vals += p
    cls += ["I"] * len(p)
    feats += [None] * len(p)
    return vals, cls, feats


def session_values():
    """Values a session writer can always serve to any reader: no critical element (P7)."""
    vals = []
    for f in ENCODING_FEATURES + NONCRITICAL_FEATURES:
        vals += workload(f, n_blocks=2, block=3)[0]
    return vals + plain(6, seed=300)


# ------------------------------------------------------------------ what a value depends on --

def _has_rec(x, t):
    if isinstance(x, dict):
        if any(isinstance(r, dict) and r.get("t") == t for r in x.get("unknown") or []):
            return True
        return any(_has_rec(y, t) for y in x.values())
    if isinstance(x, list):
        return any(_has_rec(y, t) for y in x)
    return False


def elements(v: dict) -> dict:
    """The new elements a value can involve, from its content alone (never from a candidate's report):
    E = an encoding element may be used for it (MODE if its bound carries magnitudes, SEEDS if it has a seed);
    N = it carries a non-critical extension; D = it carries a critical element."""
    out = {}
    b = v.get("bound", {})
    if b.get("eps") or b.get("mu"):
        out["MODE"] = "E"
    if "seed" in v.get("prov", {}):
        out["SEEDS"] = "E"
    if _has_rec(v, COL_T):
        out["COLUMN"] = "N"
    if _has_rec(v, IGN_T):
        out["IGN"] = "N"
    if "x_crit" in v:
        out["CRIT"] = "D"
    if v.get("repr", {}).get("etype") == NEW_ETYPE:
        out["ETYPE"] = "D"
    if b.get("kind") == NEW_KIND:
        out["KIND"] = "D"
    return out


def expectation(v: dict, reader_gen: int) -> str:
    """What D-formal-28 lets a reader of `reader_gen` do with value v, whatever the encoding:
    must_refuse  v carries a critical element the reader does not know;
    may_refuse   v may have been encoded with an element the reader does not know (refusing it is allowed);
    must_deliver nothing about v needs an element the reader lacks (unknown non-critical extensions included)."""
    unk = [c for e, c in elements(v).items() if gen_of(e) > reader_gen]
    if "D" in unk:
        return "must_refuse"
    if "E" in unk:
        return "may_refuse"
    return "must_deliver"


# ------------------------------------------------------------------ comparison --

def _strip_noncrit(x, types):
    if isinstance(x, dict):
        out = {}
        for k, y in x.items():
            if k == "unknown" and isinstance(y, list):
                y = [r for r in y if not (isinstance(r, dict) and r.get("t") in types)]
                if not y:
                    continue
            out[k] = _strip_noncrit(y, types)
        return out
    if isinstance(x, list):
        return [_strip_noncrit(y, types) for y in x]
    return x


def core(v: dict, reader_gen: int) -> dict:
    """The part of a value a reader of `reader_gen` must deliver bit-exactly: everything except the non-critical
    extensions (IGN_T, COL_T records) that reader does not know. Retaining those is checked separately (P8)."""
    types = {t for t, f in NONCRIT_TYPES.items() if gen_of(f) > reader_gen}
    return _strip_noncrit(v, types) if types else v


def same(a: dict, b: dict) -> bool:
    """Strict equality under semantics.normalize (bit patterns, every child, harness keys verbatim)."""
    with registry(etype=True, kind=True):
        return S.normalize(a) == S.normalize(b)


def diff(a: dict, b: dict) -> str:
    with registry(etype=True, kind=True):
        d = S.differences([a], [b], limit_paths=4)
    return "; ".join(str(x) for x in d)[:300] if d else ""


# ------------------------------------------------------------------ authentication stand-ins --
# HMAC-SHA256 under a key the relay does not hold. A STAND-IN for what a D-formal-33 profile would provide (a MAC or a
# signature, with a key schedule, replay and order protection); it is not an admitted profile. An unkeyed digest in
# its place would show only that bytes were not changed accidentally: a relay that rewrites content can recompute it.
KEY = hashlib.sha256(b"forward-compat harness endpoint key (test only)").digest()


def unit_tags(units: list, key=KEY):
    return [hmac.new(key, b"unit\x00" + i.to_bytes(4, "big") + u, "sha256").digest() for i, u in enumerate(units)]


def content_tags(units: list, key=KEY):
    """Per-unit tags bound to the unit's bytes only (record-level origin and integrity, SG-3, without SG-4 order)."""
    return [hmac.new(key, b"unit-content\x00" + u, "sha256").digest() for u in units]


def identity_tag(idents: list, key=KEY):
    h = hmac.new(key, b"identities\x00", "sha256")
    for d in idents:
        h.update(len(d).to_bytes(2, "big") + d)
    return h.digest()


def upper95(failures: int, n: int) -> float:
    """One-sided 95 % upper confidence bound on a rate (Clopper-Pearson); 3/n is its approximation at 0 failures."""
    if n == 0:
        return 1.0
    if failures == 0:
        return 1 - 0.05 ** (1 / n)
    lo, hi = failures / n, 1.0
    for _ in range(60):  # bisection on the binomial CDF
        mid = (lo + hi) / 2
        cdf = sum(math.comb(n, k) * mid ** k * (1 - mid) ** (n - k) for k in range(failures + 1))
        lo, hi = (mid, hi) if cdf > 0.05 else (lo, mid)
    return hi


# ------------------------------------------------------------------ future magnitude representations (P9) --
# Each is an exact definition eps_k = RU_f64(f(x)), RU = least binary64 >= the exact real. The catalog is the harness
# author's choice of "plausible future representations" [reasoned]; a different catalog gives a different score.

def _ru(q: Fraction) -> float:
    if q <= 0:
        return 0.0
    try:
        f = q.numerator / q.denominator          # correctly rounded (CPython int true division)
    except OverflowError:
        return math.inf
    if math.isinf(f):
        return math.inf
    if Fraction(f) < q:
        f = math.nextafter(f, math.inf)
    return f


def _sqrt_ru(q: Fraction) -> Fraction:
    """Least dyadic with 200 fraction bits >= sqrt(q) (then RU to binary64 is exact for the harness's ranges)."""
    s = 200
    a = q.numerator * (1 << (2 * s))
    r = math.isqrt(a // q.denominator)
    while Fraction(r * r, 1 << (2 * s)) < q:
        r += 1
    return Fraction(r, 1 << s)


FUTURE_REPS = {
    "FR1 affine floor  RU(2^-50|x| + 2^-60)":
        lambda xs, k: _ru(abs(Fraction(xs[k])) * Fraction(1, 1 << 50) + Fraction(1, 1 << 60)),
    "FR2 gamma-3       RU(3*2^-53|x|)":
        lambda xs, k: _ru(3 * abs(Fraction(xs[k])) * Fraction(1, 1 << 53)),
    "FR3 clamped floor RU(max(2^-52|x|, 2^-33))":
        lambda xs, k: _ru(max(abs(Fraction(xs[k])) * Fraction(1, 1 << 52), Fraction(1, 1 << 33))),
    "FR4 block max     RU(2^-52 max_{block of 4}|x|)":
        lambda xs, k: _ru(max(abs(Fraction(x)) for x in xs[k - k % 4:k - k % 4 + 4]) * Fraction(1, 1 << 52)),
    "FR5 sqrt          RU(2^-30 sqrt|x|)":
        lambda xs, k: _ru(_sqrt_ru(abs(Fraction(xs[k]))) * Fraction(1, 1 << 30)),
}


def future_values(rep: str, n=6, m=32, seed=77):
    """f64[m] vectors whose element-granularity abs bound follows `rep` exactly."""
    rng = random.Random(seed)
    f = FUTURE_REPS[rep]
    out = []
    for i in range(n):
        xs = [rng.uniform(1e-6, 1e6) * (1 if rng.random() < 0.5 else -1) for _ in range(m)]
        eps = [f(xs, k) for k in range(m)]
        b = {"kind": "abs", "sense": "forward", "derivation": "modelled", "norm": "max", "gran": "element",
             "mtype": "f64", "eps": eps}
        out.append({"repr": {"etype": "f64", "dims": [m]}, "bound": b,
                    "prov": {"origin": "engine-output", "producer": ENG[2], "op": _op(i)},
                    "data": struct.pack(f"<{m}d", *xs)})
    return out


def deep(x):
    return copy.deepcopy(x)
