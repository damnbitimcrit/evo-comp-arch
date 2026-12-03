"""Property and unit tests of our eca.xf codec (eca.contracts.xf) against the
vendored reference codec as an oracle, and of the value and stream layers.

The random values are deterministic (one seed per value) so a failure names
the value that failed; 600 values cover every etype, bound kind,
granularity, mtype and sense (the coverage test fails if the generator
stops covering one)."""
import hashlib
import json
import math
import struct
import time

import numpy as np
import pytest

from eca import formalref
from eca.contracts import xf
from eca.core import etypes as core_etypes
from eca.core import value as core_value
from eca.core.value import Affine, Bound, Prov, Repr, Value

R = formalref.xf()
N_VALUES = 600
BATCH = 50
HELLO_FILE = {"t": "HELLO", "role": "file", "nonce": "00" * 16,
              "offers": [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.2"}]}]}
OPS = ["arith.add", "linalg.matvec", "linalg.solve", "linalg.solve", "convert", "x-sq0.op", "", "x-ü.テ"]
TEXTS = ["", "plain", "ünïcödé", "\U0001d518\U0001d52b", "日本語", "a\x00b", "M-ref-impl-0001"]
# unknown safe-to-ignore types (not in the registry), and known types that are
# not allowed in a given parent (skipped as unknown there, SPEC 3 rule 4)
UNKNOWN_TYPES = [0x21, 0x2B, 0x35, 0x3D, 0x79, 0x7D, 0x7F, 0x179, 0x2001]
MISPLACED = {"unknown": [0x4D, 0x51], "bound.unknown": [0x51, 0x55], "prov.unknown": [0x4D], "repr.unknown": [0x4D]}
FDT = {"f64": "<f8", "f32": "<f4", "f16": "<f2"}


# ---------------------------------------------------------------- generator --
def _dims(rng):
    return tuple(0 if rng.random() < 0.08 else int(rng.integers(1, 6)) for _ in range(int(rng.integers(0, 4))))


def _data(rng, et, dims):
    n = math.prod(dims)
    if et == "trit5":
        return rng.integers(-1, 2, size=dims).astype(np.int8)
    dt = xf.WIRE_DTYPE[et]
    if et in xf.FLOAT_ETYPES:                 # every bit pattern, NaN and inf included
        u = {8: np.uint64, 4: np.uint32, 2: np.uint16}[dt.itemsize]
        return rng.integers(0, np.iinfo(u).max, size=n, dtype=u, endpoint=True).view(dt).reshape(dims)
    info = np.iinfo(dt)
    return rng.integers(info.min, info.max, size=n, dtype=dt, endpoint=True).reshape(dims)


def _mags(rng, n):
    out = []
    for _ in range(n):
        r = rng.random()
        if r < 0.1:
            out.append(0.0)
        elif r < 0.17:
            out.append(math.inf)
        elif r < 0.27:
            out.append(2.0 ** int(rng.integers(-150, 150)))          # exact powers, beyond f16/e8 ranges
        elif r < 0.32:
            out.append(5e-324 * int(rng.integers(1, 1000)))         # binary64 subnormals
        else:
            out.append(float(rng.random()) * 2.0 ** int(rng.integers(-160, 160)))
    return np.array(out, dtype=np.float64)


def _texts(rng, k_max=2, skipped_type=None):
    out = [TEXTS[int(rng.integers(len(TEXTS)))] for _ in range(int(rng.integers(0, k_max + 1)))]
    if skipped_type is not None and rng.random() < 0.15:     # other version, or invalid UTF-8
        sk = xf.Skipped(skipped_type, 2, b"x") if rng.random() < 0.5 else xf.Skipped(skipped_type, 1, b"\xc3\x28")
        out.insert(int(rng.integers(0, len(out) + 1)), sk)
    return tuple(out)


def _unknowns(rng, key):
    if rng.random() < 0.7:
        return ()
    pool = UNKNOWN_TYPES + MISPLACED.get(key, [])
    return tuple(xf.Skipped(int(pool[int(rng.integers(len(pool)))]), int(rng.integers(1, 3)),
                            rng.bytes(int(rng.integers(0, 4)))) for _ in range(int(rng.integers(1, 3))))


def _block(rng, rank):
    return tuple(int(rng.integers(1, 4)) for _ in range(rank))


def _granules(gran, dims, block):
    return xf._granules(gran, dims, block)


def rand_value(i: int) -> Value:
    rng = np.random.default_rng(1_000_003 + i)
    et = list(xf.ETYPE_CODES)[i % 13]
    dims = _dims(rng)
    extras = {}
    affine = None
    if et not in xf.FLOAT_ETYPES and rng.random() < 0.5:
        stype = ["f64", "f32", "f16"][int(rng.integers(3))]
        gran = "tensor" if rng.random() < 0.5 else "block"
        block = _block(rng, len(dims)) if gran == "block" else None
        cnt = _granules(gran, dims, block)
        sc = rng.standard_normal(cnt).astype(FDT[stype]).astype(np.float64)
        if cnt and rng.random() < 0.2:
            sc[0] = -0.0
        affine = Affine(stype, gran, block, sc)
        extras["affine.notes"] = _texts(rng, 1)
        extras["affine.unknown"] = _unknowns(rng, "affine.unknown")
    rep = Repr(et, dims, affine, _texts(rng, 2, skipped_type=0x3F))
    op = OPS[int(rng.integers(len(OPS)))]
    kind = xf.KINDS[int(rng.integers(7))]
    backward = op == "linalg.solve" and kind in ("abs", "prob.abs") and rng.random() < 0.6
    kw = {}
    if kind not in ("exact", "unknown"):
        mtype = ["f64", "f32", "f16", "e8"][int(rng.integers(4))]
        if backward:
            gran, block, cnt = "tensor", None, 2
        else:
            gran = xf.GRANS[int(rng.integers(3))]
            block = _block(rng, len(dims)) if gran == "block" else None
            cnt = _granules(gran, dims, block)
        norm = "max" if kind == "dist.moments" else xf.NORMS[int(rng.integers(3))]
        kw.update(norm=norm, gran=gran, block=block, mtype=mtype, eps=_mags(rng, cnt))
        if kind in ("prob.abs", "prob.rel"):
            kw.update(delta=[0.0, 1.0, 1e-9, 5e-324, float(rng.random())][int(rng.integers(5))],
                      scope=xf.SCOPES[int(rng.integers(2))])
        if kind == "dist.moments":
            kw.update(sigma=_mags(rng, cnt), family=xf.FAMILIES[int(rng.integers(2))],
                      corr=xf.CORRS[int(rng.integers(2))])
    ev = _texts(rng, 2, skipped_type=0x4D)
    bound = Bound(kind, sense="backward" if backward else "forward",
                  derivation=xf.DERIVATIONS[int(rng.integers(4))], evidence=ev, notes=_texts(rng, 1), **kw)
    verified = None
    if rng.random() < 0.3:
        verified = (rng.bytes(16).hex(), xf.VERDICTS[int(rng.integers(2))])
        extras["verified.notes"] = _texts(rng, 1)
    prov = Prov(xf.ORIGINS[int(rng.integers(5))], rng.bytes(16).hex(), op,
                inputs=None if rng.random() < 0.4 else tuple(rng.bytes(32).hex() for _ in range(int(rng.integers(0, 4)))),
                seed=None if rng.random() < 0.5 else rng.bytes(int(rng.integers(0, 9))),
                verified=verified, notes=_texts(rng, 1))
    if prov.inputs is not None:
        extras["inputs.notes"] = _texts(rng, 1)
    if verified is None and rng.random() < 0.1:        # a malformed VERIFIED (vector U13) is retained as unknown
        extras["prov.unknown"] = (xf.Skipped(0x55, 1, bytes.fromhex("22" * 16) + b"\x09"),)
    for key in ("unknown", "repr.unknown", "bound.unknown"):
        extras[key] = _unknowns(rng, key)
    extras.setdefault("prov.unknown", _unknowns(rng, "prov.unknown"))
    extras = {k: v for k, v in extras.items() if v}
    return Value(rep, _data(rng, et, dims), bound, prov, _texts(rng, 2, skipped_type=0x3F), extras)


VALUES = [rand_value(i) for i in range(N_VALUES)]


def file_bytes_ours(v, digest=False):
    w = xf.StreamWriter("file")
    w.hello("file", bytes(16), HELLO_FILE["offers"])
    w.value(v, digest=digest)
    return w.getvalue()


def bits(x) -> bytes:
    return np.ascontiguousarray(np.asarray(x, dtype=np.float64)).tobytes()


def value_diff(a: Value, b: Value) -> str | None:
    """None if a and b carry the same information (bit-exact data, magnitudes)."""
    ra, rb = a.repr, b.repr
    if (ra.etype, ra.dims, ra.notes) != (rb.etype, rb.dims, rb.notes):
        return "repr"
    if (ra.affine is None) != (rb.affine is None):
        return "affine presence"
    if ra.affine is not None:
        fa, fb = ra.affine, rb.affine
        if (fa.stype, fa.gran, fa.block) != (fb.stype, fb.gran, fb.block) or bits(fa.scales) != bits(fb.scales):
            return "affine"
    if a.data.dtype != b.data.dtype or a.data.shape != b.data.shape \
            or np.ascontiguousarray(a.data).tobytes() != np.ascontiguousarray(b.data).tobytes():
        return "data"
    ba, bb = a.bound, b.bound
    if (ba.kind, ba.sense, ba.derivation, ba.evidence, ba.notes) != (bb.kind, bb.sense, bb.derivation, bb.evidence, bb.notes):
        return "bound header"
    if ba.kind not in ("exact", "unknown"):
        if (ba.norm, ba.gran, ba.mtype) != (bb.norm, bb.gran, bb.mtype):
            return "bound norm/gran/mtype"
        if ba.gran == "block" and tuple(ba.block) != tuple(bb.block):
            return "bound block"
        if bits(ba.eps) != bits(bb.eps):
            return "bound eps"
        if ba.kind in ("prob.abs", "prob.rel") and (bits([ba.delta]) != bits([bb.delta]) or ba.scope != bb.scope):
            return "bound delta/scope"
        if ba.kind == "dist.moments" and (bits(ba.sigma) != bits(bb.sigma) or (ba.family, ba.corr) != (bb.family, bb.corr)):
            return "bound moments"
    pa, pb = a.prov, b.prov
    if (pa.origin, pa.producer, pa.op, pa.inputs, pa.seed, pa.verified, pa.notes) != \
            (pb.origin, pb.producer, pb.op, pb.inputs, pb.seed, pb.verified, pb.notes):
        return "prov"
    if a.notes != b.notes:
        return "notes"
    ea = {k: v for k, v in a.extras.items() if k != "digest"}
    eb = {k: v for k, v in b.extras.items() if k != "digest"}
    if ea != eb:
        return f"extras {ea} != {eb}"
    return None


# ------------------------------------------------------------ the oracle --
def _diag_diff(a, b):
    from test_xf_vectors import diff
    return diff(a, b)


def ref_digest(msg: dict) -> str:
    data_rec = R.enc_record(R.T["DATA"], 1, bytes.fromhex(msg["data"]))
    return hashlib.sha256(R.canonical_repr_bytes(msg["repr"]) + data_rec).hexdigest()


@pytest.mark.parametrize("batch", range(N_VALUES // BATCH))
def test_values_against_reference(batch):
    """For each random value, both directions through the reference oracle:
    1. ours encodes -> the reference decodes to exactly our diagnostic form,
       and the reference encoding of that form is byte-identical to ours;
    2. the reference encodes -> we decode (StreamReader) -> we re-encode the
       decoded Value byte-identically;
    3. digests: ours == the reference's SPEC 6.6 computation, and a DIGEST we
       write passes the reference's E_DIGEST check;
    4. canonical_value(v) == what our reader decodes.
    Catches: wrong child order or flags, magnitude rounding that differs from
    RU, a dropped NOTE/unknown child, bf16/trit5 packing errors, digest over
    the wrong bytes, a value layer that loses or reorders information."""
    for i in range(batch * BATCH, (batch + 1) * BATCH):
        v = VALUES[i]
        msg = xf.value_to_msg(v)
        ours = file_bytes_ours(v)
        ref_dec = R.decode_stream(ours)
        r = _diag_diff(ref_dec, [HELLO_FILE, msg])
        assert r is None, (i, "reference decode of our bytes", r)
        assert xf.decode_stream(ours) == ref_dec or _diag_diff(xf.decode_stream(ours), ref_dec) is None, i
        ref_bytes = R.encode_stream([HELLO_FILE, msg])
        assert ref_bytes == ours, (i, "reference encoding differs from ours")
        rd = xf.StreamReader("file")
        got = rd.feed(ref_bytes)
        rd.close()
        assert len(got) == 2 and isinstance(got[1], Value), i
        assert file_bytes_ours(got[1]) == ref_bytes, (i, "re-encode of decoded value")
        assert value_diff(got[1], xf.canonical_value(v)) is None, (i, value_diff(got[1], xf.canonical_value(v)))
        assert value_diff(xf.msg_to_value(msg), got[1]) is None, i
        dg = xf.value_digest(v)
        assert dg == ref_digest(msg), (i, "digest")
        with_dg = file_bytes_ours(v, digest=True)
        assert R.decode_stream(with_dg)[1]["digest"]["hex"] == dg, i
        assert got[1].digest() == dg, i


def test_generator_coverage():
    """The random values really cover what the properties claim to cover."""
    seen = {k: set() for k in ("etype", "kind", "gran", "mtype", "sense", "norm", "scope", "family", "corr", "origin")}
    flags = dict(bf16=0, trit5_affine=0, int_affine_block=0, zero_elem=0, scalar=0, backward_solve=0,
                 inputs=0, seed=0, verified=0, notes=0, skipped_note=0, unknown=0, evidence=0, nan_data=0)
    for v in VALUES:
        b, p, r = v.bound, v.prov, v.repr
        seen["etype"].add(r.etype)
        seen["kind"].add(b.kind)
        seen["sense"].add(b.sense)
        seen["origin"].add(p.origin)
        if b.kind not in ("exact", "unknown"):
            seen["gran"].add(b.gran)
            seen["mtype"].add(b.mtype)
            seen["norm"].add(b.norm)
        if b.kind in ("prob.abs", "prob.rel"):
            seen["scope"].add(b.scope)
        if b.kind == "dist.moments":
            seen["family"].add(b.family)
            seen["corr"].add(b.corr)
        if b.sense == "backward":
            assert p.op == "linalg.solve" and b.kind in ("abs", "prob.abs")
            flags["backward_solve"] += 1
        flags["bf16"] += r.etype == "bf16"
        flags["trit5_affine"] += r.etype == "trit5" and r.affine is not None
        flags["int_affine_block"] += r.affine is not None and r.affine.gran == "block"
        flags["zero_elem"] += r.count == 0
        flags["scalar"] += r.dims == ()
        flags["inputs"] += p.inputs is not None
        flags["seed"] += p.seed is not None
        flags["verified"] += p.verified is not None
        flags["notes"] += bool(v.notes or r.notes or b.notes or p.notes)
        flags["skipped_note"] += any(isinstance(n, xf.Skipped) for n in v.notes + r.notes)
        flags["unknown"] += bool(v.extras)
        flags["evidence"] += bool(b.evidence)
        flags["nan_data"] += r.etype in ("f64", "f32", "f16") and bool(np.isnan(v.data).any())
    assert seen["etype"] == set(xf.ETYPE_CODES)
    assert seen["kind"] == set(xf.KINDS)
    assert seen["gran"] == set(xf.GRANS)
    assert seen["mtype"] == set(xf.MTYPE_CODES)
    assert seen["sense"] == set(xf.SENSES)
    assert seen["norm"] == set(xf.NORMS)
    assert seen["scope"] == set(xf.SCOPES) and seen["family"] == set(xf.FAMILIES) and seen["corr"] == set(xf.CORRS)
    assert seen["origin"] == set(xf.ORIGINS)
    assert all(c > 0 for c in flags.values()), flags


# ------------------------------------------------------------- registry --
def test_tables_match_registry_json():
    """Our hand-written registry equals registry.json (types, flags, children,
    repeatability, required groups in order, code tables), and the core
    tables (eca.core.value / etypes) agree with the codec. Catches a typo in a
    type number or a child rule that no vector happens to exercise."""
    with open(formalref.XF_DIR.replace("/ref", "/registry.json")) as f:
        reg = json.load(f)
    assert {r["type"]: r["name"] for r in reg["record_types"]} == xf.TYPE_NAMES
    for r in reg["record_types"]:
        t = r["type"]
        assert (not r["must_understand"]) == xf.is_ignorable(t)
        assert r["copy_safe"] == xf.is_copy_safe(t)
        assert r["versions"] == [1]
        assert (r["body"] == "blob") == (t in xf.BLOB_TYPES)
        if t in xf.CHILDREN:
            spec = xf.CHILDREN[t]
            assert spec.allowed == {xf.TYPE_CODES[c] for c in r["children"]}, r["name"]
            assert spec.repeatable == {xf.TYPE_CODES[c] for c in r["repeatable"]} | {xf.T_NOTE}, r["name"]
            assert [set(g) for g in spec.required] == [{xf.TYPE_CODES[c] for c in g} for g in r["required_groups"]]
        else:
            assert r["children"] == [] or r["body"] == "blob"
    assert xf.TOP_LEVEL == {xf.TYPE_CODES[n] for n in reg["top_level"]}
    c = reg["codes"]
    assert {int(k): v["name"] for k, v in c["etype"].items()} == xf.ETYPE_NAMES
    assert {int(k): v for k, v in c["mtype"].items()} == xf.MTYPE_NAMES
    assert {int(k): v for k, v in c["stype"].items()} == xf.STYPE_NAMES
    for key, table in (("kind", xf.KINDS), ("sense", xf.SENSES), ("derivation", xf.DERIVATIONS),
                       ("norm", xf.NORMS), ("granularity", xf.GRANS), ("scope", xf.SCOPES),
                       ("family", xf.FAMILIES), ("corr", xf.CORRS), ("role", xf.ROLES),
                       ("origin", xf.ORIGINS), ("verdict", xf.VERDICTS)):
        assert [c[key][str(i)] for i in range(len(c[key]))] == list(table), key
    assert {int(k): v for k, v in c["error"].items()} == xf.ERROR_NAMES
    assert reg["limits"]["rank"] == xf.LIMIT_RANK and reg["limits"]["elements"] == xf.LIMIT_ELEMENTS
    for name, e in core_etypes.ETYPES.items():
        assert xf.ETYPE_CODES[name] == e.code
        assert e.storage == (xf.TRIT5_STORAGE if name == "trit5" else xf.WIRE_DTYPE[name])
    assert core_value.BOUND_KINDS == xf.KINDS and core_value.DERIVATIONS == xf.DERIVATIONS
    assert core_value.ORIGINS == xf.ORIGINS and core_value.GRANS == xf.GRANS and core_value.MTYPES == tuple(xf.MTYPE_CODES)
    assert all(t not in xf.TYPE_NAMES and t & 1 for t in UNKNOWN_TYPES)


# ------------------------------------------------------------ magnitudes --
def _edge_mags():
    f32max = float(np.finfo(np.float32).max)
    f16max = float(np.finfo(np.float16).max)
    xs = [0.0, 5e-324, 2.0 ** -1022, 2.0 ** -149, 2.0 ** -150, 2.0 ** -126, 2.0 ** -126 * (1 + 2.0 ** -52),
          2.0 ** -127, 2.0 ** -24, 2.0 ** -25, 2.0 ** -14, 1.0, 1.0 + 2.0 ** -52, 1.5, 3.0, 2.0 ** 127,
          2.0 ** 127 * (1 + 2.0 ** -52), 2.0 ** 128, f32max, f32max * (1 + 2.0 ** -40), f16max, f16max + 1.0,
          65520.0, 1e308, math.inf, 0.1, 1 / 3]
    rng = np.random.default_rng(7)
    xs += list(rng.random(4000) * np.exp2(rng.integers(-160, 140, 4000)))
    # values just above and below f32/f16 grid points: the cases where RU != nextUp(RN)
    grid32 = rng.standard_normal(1000).astype(np.float32).astype(np.float64)
    grid16 = rng.standard_normal(1000).astype(np.float16).astype(np.float64)
    for g in np.abs(np.concatenate([grid32, grid16])):
        xs += [g, np.nextafter(g, np.inf), np.nextafter(g, 0)]
    return np.array(xs, dtype=np.float64)


@pytest.mark.parametrize("mtype", ["f64", "f32", "f16", "e8"])
def test_magnitude_rounding_is_ru_and_matches_reference(mtype):
    """Encoded magnitudes are RU(m): >= m, and the next value down in the
    format is < m. Catches nextUp(RN(m)) (one ULP too high when m is on the
    grid; the vectors only contain grid values) and round-to-nearest (below
    m). Bytes equal the reference's enc_mag for every input."""
    xs = _edge_mags()
    mt = xf.MTYPE_CODES[mtype]
    raw = xf._mag_encode(xs, mt)
    assert raw == b"".join(R.enc_mag(float(x), mt) for x in xs)
    y = xf.round_magnitudes(xs, mtype)
    assert np.all(y >= xs)
    if mtype in ("f32", "f16"):
        dt = np.float32 if mtype == "f32" else np.float16
        yy = y.astype(dt)
        down = np.nextafter(yy, dt(0)).astype(np.float64)
        pos = y > 0
        assert np.all(down[pos] < xs[pos])
        assert np.all(y[xs == yy.astype(np.float64)] == xs[xs == yy.astype(np.float64)])   # on-grid stays
    if mtype == "e8":
        fin = (y > 0) & np.isfinite(y) & (xs > 2.0 ** -126)
        assert np.all(y[fin] / 2 < xs[fin])          # least power of two >= m
        k = np.frombuffer(raw, np.uint8)
        assert np.all(k[(xs > 0) & (xs <= 2.0 ** -126)] == 1) and np.all(k[xs > 2.0 ** 127] == 255)
        assert np.all(k[xs == 2.0 ** 127] == 254) and np.all(k[xs == 0] == 0)


def test_magnitude_domain_errors_on_encode():
    """The encoder refuses magnitudes a reader would reject (E_DOMAIN)."""
    for bad in (-1.0, -0.0, math.nan):
        for mt in (1, 2, 3, 4):
            with pytest.raises(xf.XFError) as e:
                xf._mag_encode(np.array([1.0, bad]), mt)
            assert e.value.code == "E_DOMAIN"


# ----------------------------------------------------------------- trit5 --
def test_trit5_pack_layout_and_domain():
    """Layout b = sum (t_k + 1) 3**(4-k), first trit most significant,
    padding digit 1; bytes 243-255 and bad padding are E_DOMAIN; pack and
    unpack are inverse. Catches reversed digit order and padding with -1."""
    rng = np.random.default_rng(3)
    for n in list(range(0, 13)) + [999, 1000, 1001]:
        t = rng.integers(-1, 2, n).astype(np.int8)
        b = xf.trit5_pack(t)
        digit = lambda j: int(t[j]) + 1 if j < n else 1          # noqa: E731  (padding digit 1)
        want = bytes(sum(digit(5 * g + k) * 3 ** (4 - k) for k in range(5)) for g in range((n + 4) // 5))
        assert b == want
        assert np.array_equal(xf.trit5_unpack(b, n), t)
        assert all(R.trit_digits(x) == [(int(t[j]) + 1) if j < n else 1 for j in range(5 * g, 5 * g + 5)]
                   for g, x in enumerate(b))
    assert xf.trit5_pack(np.array([1, -1], np.int8)) == bytes([2 * 81 + 0 * 27 + 1 * 9 + 1 * 3 + 1])
    for bad in range(243, 256):
        with pytest.raises(xf.XFError) as e:
            xf.trit5_unpack(bytes([bad]), 5)
        assert e.value.code == "E_DOMAIN"
    with pytest.raises(xf.XFError) as e:          # 2 trits, pad digits must be 1: byte 0 has pad digits 0
        xf.trit5_unpack(bytes([0]), 2)
    assert e.value.code == "E_DOMAIN"
    assert np.array_equal(xf.trit5_unpack(bytes([0]), 5), [-1] * 5)   # no padding when n % 5 == 0
    with pytest.raises(xf.XFError):
        xf.trit5_pack(np.array([2], np.int8))


def test_trit5_and_bulk_codec_are_vectorized():
    """1e6 trits pack+unpack, and a 1e6-element f64 value with an element e8
    bound, encode and decode far faster than any per-element Python loop
    (which takes seconds here). Generous limits: this guards the design, it
    is not a benchmark. [unverified: one informal run gave ~10 ms trit5,
    ~50 ms encode, ~15 ms decode; not in the measurement log, the contract-
    overhead benchmarks measure the codec properly.]"""
    rng = np.random.default_rng(5)
    t = rng.integers(-1, 2, 10 ** 6).astype(np.int8)
    t0 = time.perf_counter()
    assert np.array_equal(xf.trit5_unpack(xf.trit5_pack(t), t.size), t)
    assert time.perf_counter() - t0 < 1.0
    v = Value(Repr("f64", (1000, 1000)), rng.standard_normal((1000, 1000)),
              Bound("abs", gran="element", mtype="e8", eps=np.full(10 ** 6, 3e-9)),
              Prov("engine-output", "11" * 16, "linalg.matmul"))
    t0 = time.perf_counter()
    b = file_bytes_ours(v)
    t1 = time.perf_counter()
    r = xf.StreamReader("file")
    out = r.feed(b)
    t2 = time.perf_counter()
    assert t1 - t0 < 2.0 and t2 - t1 < 1.0, (t1 - t0, t2 - t1)
    assert np.array_equal(out[1].data, v.data) and np.all(out[1].bound.eps == 2.0 ** -28)


def test_decode_is_zero_copy_unless_asked():
    """A decoded f64 tensor is a read-only view of the received bytes; with
    copy=True it is a writable copy. Catches an accidental copy (the waist's
    decode cost) and a writable view of a shared buffer."""
    rng = np.random.default_rng(1)
    v = Value(Repr("f64", (200, 300)), rng.standard_normal((200, 300)), Bound.exact(),
              Prov("program-input"))
    b = file_bytes_ours(v)
    buf = np.frombuffer(b, np.uint8)
    got = xf.StreamReader("file").feed(b)[1]
    assert np.shares_memory(got.data, buf) and not got.data.flags.writeable
    got2 = xf.StreamReader("file", copy=True).feed(b)[1]
    assert not np.shares_memory(got2.data, buf) and got2.data.flags.writeable
    assert np.array_equal(got.data, v.data) and np.array_equal(got2.data, v.data)


def test_bf16_bits_round_trip():
    """bf16 travels as its bit pattern: 1.0, -0, NaN payloads, inf and
    subnormals survive bit for bit and the reference reads the same bytes."""
    pats = np.array([0x3F80, 0x8000, 0x7FC1, 0xFF81, 0x7F80, 0x0001, 0x80FF, 0x4049], dtype="<u2")
    v = Value(Repr("bf16", (8,)), pats, Bound.exact(), Prov("program-input"))
    b = file_bytes_ours(v)
    assert R.decode_stream(b)[1]["data"] == pats.tobytes().hex()
    got = xf.StreamReader("file").feed(b)[1]
    assert got.data.dtype == np.dtype("<u2") and np.array_equal(got.data, pats)
    with np.errstate(invalid="ignore"):            # NaN patterns widen with a warning
        assert got.denote()[0] == 1.0


# --------------------------------------------------------- Rule 5.2 / 5.3 --
def _rich_stream_msgs():
    """A file stream with retained records at every level, DEFS references,
    digests, a top-level GREASE record and an ERROR."""
    u = lambda t, body="aa", v=1: {"t": t, "v": v, "body": body}   # noqa: E731
    repr_def = {"t": "REPR", "etype": "i8", "dims": [2, 3],
                "affine": {"stype": "f16", "gran": "block", "block": [1, 3], "scales": [0.5, -0.25],
                           "notes": ["affine note"], "unknown": [u(0x7D)]},
                "notes": ["repr note", u(0x3F, "78", 2)], "unknown": [u(0x21), u(0x4D, "c328")]}
    prov_def = {"t": "PROV", "origin": "engine-output", "producer": "11" * 16, "op": "arith.add",
                "inputs": {"digests": ["ab" * 32], "notes": ["in"], "unknown": [u(0x7F)]},
                "seed": "0102", "verified": {"verifier": "22" * 16, "verdict": "pass", "notes": ["v"], "unknown": [u(0x179)]},
                "notes": ["p"], "unknown": [u(0x2001, "")]}
    bound = {"kind": "abs", "sense": "forward", "derivation": "measured", "norm": "l1", "gran": "element",
             "mtype": "e8", "eps": [0.5, 1.0, 2.0, "inf", 0.0, 0.125],
             "evidence": ["M-ref-impl-0001", u(0x4D, "ff", 1)], "notes": ["b"], "unknown": [u(0x55, "00")]}
    hello = dict(HELLO_FILE, notes=["hello note", u(0x3F, "c328")])
    hello["offers"] = [dict(HELLO_FILE["offers"][0], unknown=[u(0x7F)])]
    return [
        hello,
        u(0x17D, "ab"),
        {"t": "DEFS", "defs": [repr_def, prov_def], "notes": ["defs"], "unknown": [u(0x7F)]},
        {"t": "VALUE", "repr_ref": {"index": 0, "notes": ["rr"], "unknown": [u(0x7D)]},
         "prov_ref": {"index": 0, "notes": ["pr"]}, "bound": bound,
         "data": "01ff7f800002", "digest": {"alg": "sha256", "hex": "auto", "notes": ["d"], "unknown": [u(0x7F)]},
         "notes": [u(0x3F, "00", 3), "value note"], "unknown": [u(0x2B), u(0x4D, "")]},
        {"t": "VALUE", "repr": {"t": "REPR", "etype": "trit5", "dims": [7],
                                "affine": {"stype": "f32", "gran": "tensor", "scales": [0.5]}},
         "prov": {"t": "PROV", "origin": "conversion", "producer": "33" * 16, "op": "convert"},
         "bound": {"kind": "dist.moments", "sense": "forward", "derivation": "modelled", "norm": "max",
                   "gran": "tensor", "mtype": "f16", "mu": [0.0], "sigma": [0.5], "family": "gaussian", "corr": "any"},
         "data": "34af"},
        {"t": "ERROR", "code": 99, "detail": "future", "notes": ["e"]},
        {"t": "VALUE", "repr_ref": {"index": 0}, "prov": {"t": "PROV", "origin": "program-input", "producer": "00" * 16, "op": ""},
         "bound": {"kind": "prob.rel", "sense": "forward", "derivation": "claimed", "norm": "max", "gran": "block",
                   "block": [2, 2], "mtype": "f32", "eps": [0.25, 0.5], "delta": 1e-6, "scope": "each"},
         "data": "000102030405"},
    ]


def test_forwarding_is_byte_exact_rule_5_2():
    """Read a stream rich in retained records with StreamReader (Values) and
    write it back with StreamWriter: identical bytes. Catches any retained
    child lost or moved by the value layer, refs/DEFS state, NOTE-type
    records of another version, skipped EVIDENCE, top-level skipped records."""
    b = xf.encode_stream(_rich_stream_msgs())
    assert R.encode_stream(R.decode_stream(b)) == b          # the oracle agrees it is a valid stream
    r = xf.StreamReader("file")
    msgs = r.feed(b)
    r.close()
    assert sum(isinstance(m, Value) for m in msgs) == 3
    w = xf.StreamWriter("file")
    for m in msgs:
        if isinstance(m, Value):
            w.value(m, digest=m.extras.get("digest", False), repr_ref=m.extras.get("repr_ref.index"),
                    prov_ref=m.extras.get("prov_ref.index"))
        else:
            w.message(m)
    assert w.getvalue() == b
    # and the value with an inline REPR is forwarded byte-exactly by encode_value alone
    v = msgs[4]
    assert xf.encode_value(v) == b"".join(xf._e_message(xf.decode_stream(b)[4], []))


def test_value_changing_relay_rule_5_3():
    """drop_not_copy_safe: default drops every not-copy-safe child anywhere
    (EVIDENCE, SEED, VERIFIED, unknown with bit 1 = 0) and keeps copy-safe
    ones (NOTE text, NOTE records of other versions, unknown 0x..3); with
    changed={'bound'} PROV keeps SEED and VERIFIED."""
    b = xf.encode_stream(_rich_stream_msgs())
    v = xf.StreamReader("file").feed(b)[3]
    assert v.prov.seed and v.prov.verified and v.bound.evidence
    d = xf.drop_not_copy_safe(v)
    assert d.prov.seed is None and d.prov.verified is None and d.bound.evidence == ()
    for key, items in d.extras.items():
        if isinstance(items, tuple):
            assert all(isinstance(i, str) or i.copy_safe for i in items), key
    assert [i.t for i in d.extras["unknown"]] == [0x2B]
    assert d.notes == v.notes and d.repr.notes == v.repr.notes and d.extras["affine.notes"] == ("affine note",)
    assert "affine.unknown" not in d.extras and d.extras["inputs.unknown"][0].t == 0x7F
    b2 = xf.drop_not_copy_safe(v, changed={"bound"})
    assert b2.prov.seed == v.prov.seed and b2.prov.verified == v.prov.verified and b2.bound.evidence == ()
    assert b2.extras["repr.unknown"] == v.extras["repr.unknown"]
    assert "bound.unknown" not in b2.extras
    assert xf.decode_stream(file_bytes_ours(d))       # still encodes to a valid stream


# ---------------------------------------------------------------- streams --
def test_stream_kind_and_role_are_local_inputs():
    """The reader takes the stream kind and role from its caller: a file
    HELLO in a session reader, a session HELLO in a file reader, and an
    unexpected role are E_DOMAIN (decode_stream alone would accept them)."""
    fb = file_bytes_ours(VALUES[0])
    w = xf.StreamWriter("session")
    w.hello("initiator", bytes(16), HELLO_FILE["offers"])
    sb = w.getvalue()
    for kind, b, role in (("session", fb, None), ("file", sb, None), ("session", sb, "responder")):
        with pytest.raises(xf.XFError) as e:
            xf.StreamReader(kind, role=role).feed(b)
        assert e.value.code == "E_DOMAIN", (kind, role)
    assert xf.StreamReader("session", role="initiator").feed(sb)[0]["role"] == "initiator"


def test_reader_end_of_stream_offsets_and_sticky_failure():
    """close() reports E_FIRST for nothing and E_TRUNCATED for a partial
    record; error offsets count from the start of the stream across feeds;
    a failed reader keeps failing."""
    r = xf.StreamReader("file")
    with pytest.raises(xf.XFError) as e:
        r.close()
    assert e.value.code == "E_FIRST"
    b = file_bytes_ours(VALUES[1])
    r = xf.StreamReader("file")
    r.feed(b[:-1])
    with pytest.raises(xf.XFError) as e:
        r.close()
    assert e.value.code == "E_TRUNCATED"
    hello = file_bytes_ours(VALUES[1])[:len(xf.encode_stream([HELLO_FILE]))]
    r = xf.StreamReader("file")
    assert len(r.feed(hello)) == 1
    with pytest.raises(xf.XFError) as e:
        r.feed(hello)                              # second HELLO
    assert e.value.code == "E_UNEXPECTED" and e.value.offset == len(hello)
    with pytest.raises(xf.XFError) as e2:
        r.feed(b"\x00")
    assert e2.value is r._failed


def test_many_values_in_one_session_over_many_feeds():
    """A session stream of 200 values written in pieces and read in random
    chunks: the same Values, and DEFS numbering survives across feeds."""
    rng = np.random.default_rng(11)
    w = xf.StreamWriter("session", keep=False)
    r = xf.StreamReader("session", role="initiator")
    hi = w.hello("initiator", rng.bytes(16), HELLO_FILE["offers"])
    assert w.take() == hi
    assert r.feed(hi[:3]) == [] and r.feed(hi[3:])[0]["t"] == "HELLO"
    w.select("cd" * 32, [{"contract": "eca.xf", "major": 1, "label": "draft.2"}])
    w.defs([Repr("f64", (3,))], [Prov("engine-output", "11" * 16, "arith.add")])
    pending = w.take()
    got = []
    for i in range(200):
        v = VALUES[i]
        if i % 7 == 0:
            v = Value(Repr("f64", (3,)), np.arange(3.0) + i, Bound.exact(), Prov("engine-output", "11" * 16, "arith.add"))
            w.value(v, repr_ref=0, prov_ref=0, digest=True)
        else:
            w.value(v)
        pending += w.take()
        cut = int(rng.integers(0, len(pending) + 1))
        got += r.feed(pending[:cut])
        pending = pending[cut:]
    got += r.feed(pending)
    r.close()
    values = [m for m in got if isinstance(m, Value)]
    assert len(values) == 200 and got[0]["t"] == "SELECT" and got[1]["t"] == "DEFS"
    for i, v in enumerate(values):
        if i % 7:
            assert value_diff(v, xf.canonical_value(VALUES[i])) is None, i
        else:
            assert v.extras["repr_ref.index"] == 0 and np.array_equal(v.data, np.arange(3.0) + i)


def test_writer_enforces_stream_rules():
    """The writer refuses what a reader would reject, with the reader's code,
    and a refused message leaves its state usable."""
    v = VALUES[2]
    w = xf.StreamWriter("file")
    for call, code in ((lambda: w.value(v), "E_FIRST"),
                       (lambda: w.hello("initiator", bytes(16), HELLO_FILE["offers"]), "E_DOMAIN"),
                       (lambda: w.hello("file", bytes(16), [{"contract": "eca.xf", "min": 1,
                                                             "versions": [{"major": 1, "label": "draft.1"}]}]),
                        "E_NO_COMMON"),
                       (lambda: w.hello("file", bytes(16), [{"contract": "eca.xf", "min": 1, "versions": [
                           {"major": 1, "label": "draft.2"}, {"major": 1, "label": "draft.1"}]}]), "E_ORDER")):
        with pytest.raises(xf.XFError) as e:
            call()
        assert e.value.code == code
    w.hello("file", bytes(16), HELLO_FILE["offers"])
    for call, code in ((lambda: w.hello("file", bytes(16), HELLO_FILE["offers"]), "E_UNEXPECTED"),
                       (lambda: w.select("00" * 32, [{"contract": "eca.xf", "major": 1, "label": "draft.2"}]), "E_UNEXPECTED"),
                       (lambda: w.value(v, repr_ref=0), "E_REF")):
        with pytest.raises(xf.XFError) as e:
            call()
        assert e.value.code == code
    w.defs([Repr("f64", (2,))])
    with pytest.raises(xf.XFError) as e:
        w.value(v, repr_ref=0)                     # value's REPR differs from definition 0
    assert e.value.code == "E_REF"
    w.value(v)
    s = xf.StreamWriter("session")
    s.hello("responder", bytes(16), HELLO_FILE["offers"])
    with pytest.raises(xf.XFError) as e:
        s.value(v)
    assert e.value.code == "E_UNEXPECTED"
    with pytest.raises(xf.XFError) as e:
        s.select("00" * 32, [{"contract": "eca.xf", "major": 1, "label": "draft.1"}])
    assert e.value.code == "E_NO_COMMON"
    s.select("00" * 32, [{"contract": "eca.xf", "major": 1, "label": "draft.2"}])
    s.value(v)
    s.grease(b"\x01")
    out = xf.StreamReader("session").feed(s.getvalue())
    assert out[-1]["t"] == 0x7F and isinstance(out[-2], Value)


def _bad(v: Value, **changes) -> Value:
    parts = {"repr": v.repr, "data": v.data, "bound": v.bound, "prov": v.prov}
    parts.update(changes)
    return Value(parts["repr"], parts["data"], parts["bound"], parts["prov"])


def test_encoder_refuses_invalid_values():
    """encode_value never emits a record a reader would reject: each fault
    gets the code the reader would report."""
    base = Value(Repr("f64", (2, 2)), np.zeros((2, 2)), Bound("abs", gran="element", eps=[1e-16] * 4),
                 Prov("engine-output", "11" * 16, "arith.add"))
    xf.encode_value(base)
    cases = [
        (_bad(base, bound=Bound("abs", gran="element", eps=[1e-16] * 3)), "E_SHAPE"),
        (_bad(base, bound=Bound("abs", gran="block", block=(2,), eps=[1e-16])), "E_SHAPE"),
        (_bad(base, bound=Bound("abs", gran="element", eps=[1e-16, -1.0, 0, 0])), "E_DOMAIN"),
        (_bad(base, bound=Bound("abs", sense="backward", eps=[1, 2])), "E_DOMAIN"),
        (_bad(base, bound=Bound("rel", sense="backward", eps=[1, 2]),
              prov=Prov("engine-output", "11" * 16, "linalg.solve")), "E_DOMAIN"),
        (_bad(base, bound=Bound("abs", sense="backward", eps=[1, 2, 3]),
              prov=Prov("engine-output", "11" * 16, "linalg.solve")), "E_SHAPE"),
        (_bad(base, bound=Bound("prob.abs", eps=[1.0], delta=1.5, scope="joint")), "E_DOMAIN"),
        (_bad(base, bound=Bound("dist.moments", norm="l2", eps=[1.0], sigma=[1.0], family="any", corr="any")), "E_DOMAIN"),
        (_bad(base, prov=Prov("engine-output", "xyz", "arith.add")), "E_DOMAIN"),
        (Value(Repr("trit5", (3,)), np.array([1, 2, 0], np.int8), Bound.exact(), Prov("program-input")), "E_DOMAIN"),
        (Value(Repr("i8", (2,), Affine("f16", "tensor", None, [0.1])), np.zeros(2, np.int8), Bound.exact(),
               Prov("program-input")), "E_DOMAIN"),
        (Value(Repr("i8", (2,), Affine("f16", "tensor", None, [0.5, 0.5])), np.zeros(2, np.int8), Bound.exact(),
               Prov("program-input")), "E_SHAPE"),
        (Value(Repr("f32", (2,), Affine("f16", "tensor", None, [0.5])), np.zeros(2, np.float32), Bound.exact(),
               Prov("program-input")), "E_DOMAIN"),
    ]
    for i, (v, code) in enumerate(cases):
        with pytest.raises(xf.XFError) as e:
            xf.encode_value(v)
        assert e.value.code == code, (i, e.value)


def test_value_layer_limit_on_numpy_shapes():
    """A zero-element tensor with a dimension >= 2**63 is valid on the wire
    (diagnostic layer decodes it) but cannot be a NumPy array: the value layer
    says E_LIMIT (labelled prototype limit) instead of crashing."""
    msg = {"t": "VALUE", "repr": {"t": "REPR", "etype": "f64", "dims": [0, 2 ** 63]},
           "prov": {"t": "PROV", "origin": "program-input", "producer": "00" * 16, "op": ""},
           "bound": {"kind": "exact", "sense": "forward", "derivation": "certified"}, "data": ""}
    b = xf.encode_stream([HELLO_FILE, msg])
    assert xf.decode_stream(b)[1]["repr"]["dims"] == [0, str(2 ** 63)]
    with pytest.raises(xf.XFError) as e:
        xf.StreamReader("file").feed(b)
    assert e.value.code == "E_LIMIT"


def test_msg_to_value_with_defs_and_rounding():
    """msg_to_value resolves references from decoded DEFS (vector V11), and
    value_to_msg reports magnitudes as the wire carries them (RU)."""
    from test_xf_vectors import BY_ID
    dec = xf.decode_stream(bytes.fromhex(BY_ID["V11"]["hex"]))
    vals = [xf.msg_to_value(m, dec) for m in dec if m["t"] == "VALUE"]
    assert len(vals) == 2 and all(v.repr.etype == dec[1]["defs"][0]["etype"] for v in vals)
    v = Value(Repr("f64", ()), np.array(1.0), Bound("abs", mtype="f16", eps=[0.1]), Prov("program-input"))
    m = xf.value_to_msg(v)
    e = m["bound"]["eps"][0]
    assert e >= 0.1 and float(np.float16(e)) == e                      # on the f16 grid, not below 0.1
    assert float(np.nextafter(np.float16(e), np.float16(0))) < 0.1     # and the least such value (RU)


# ------------------------------------------------------------ negotiation --
def _rand_offer(rng, contract):
    universe = [(1, "draft.1"), (1, "draft.2"), (1, "draft.10"), (1, ""), (2, "draft.1"), (2, ""), (3, "")]
    k = int(rng.integers(1, 5))
    picks = sorted({universe[int(j)] for j in rng.integers(0, len(universe), k)}, key=lambda mv: xf._vkey(*mv))
    return {"contract": contract, "min": int(rng.integers(0, 4)),
            "versions": [{"major": m, "label": l} for m, l in picks]}


def test_selection_matches_reference_on_random_offers():
    """Our SPEC 8.2 selection equals the reference's on 3000 random offer
    pairs: the same choices, or E_NO_COMMON from both. Catches floors applied
    to one side only, draft-vs-adopted order, draft.10 < draft.9 string order."""
    rng = np.random.default_rng(99)
    names = ["eca.engine", "eca.req", "eca.xf"]
    fails = no_common = 0
    for _ in range(3000):
        ci = sorted(set(names[int(j)] for j in rng.integers(0, 3, int(rng.integers(1, 4)))))
        cr = sorted(set(names[int(j)] for j in rng.integers(0, 3, int(rng.integers(1, 4)))))
        hi = {"offers": [_rand_offer(rng, c) for c in ci]}
        hr = {"offers": [_rand_offer(rng, c) for c in cr]}
        try:
            want = R.negotiate(hi, hr)
        except R.XFError:
            want = "E_NO_COMMON"
        try:
            got = xf.select(hi, hr)
        except xf.XFError as e:
            got = e.code
        no_common += want == "E_NO_COMMON"
        fails += got != want
    assert fails == 0 and 100 < no_common < 2900


def test_check_select_faults():
    """check_select: roles swapped (E_DOMAIN), a HELLO byte changed after
    hashing (E_DOWNGRADE), a choice changed or dropped (E_DOWNGRADE), and a
    NOTE on a CHOICE is not compared."""
    wi = xf.StreamWriter("session")
    hi = wi.hello("initiator", b"\xa1" * 16, [{"contract": "eca.engine", "min": 1, "versions": [{"major": 1, "label": "draft.1"}]},
                                              {"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.2"}]}])
    wr = xf.StreamWriter("session")
    hr = wr.hello("responder", b"\xb2" * 16, [{"contract": "eca.engine", "min": 1, "versions": [{"major": 1, "label": "draft.1"}]},
                                              {"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.1"},
                                                                                             {"major": 1, "label": "draft.2"}]}])
    choices = xf.select(xf.decode_message(hi), xf.decode_message(hr))
    sel = {"transcript": xf.transcript_hash(hi, hr), "choices": choices}
    xf.check_select(hi, hr, sel)
    xf.check_select(hi, hr, dict(sel, choices=[dict(choices[0], notes=["n"]), choices[1]]))
    cases = [((hr, hi, sel), "E_DOMAIN"),
             ((hi[:-1] + bytes([hi[-1] ^ 1]), hr, sel), "E_DOWNGRADE"),
             ((hi, hr, dict(sel, choices=choices[:1])), "E_DOWNGRADE"),
             ((hi, hr, dict(sel, choices=[choices[0], {"contract": "eca.xf", "major": 1, "label": "draft.1"}])), "E_DOWNGRADE")]
    for args, code in cases:
        with pytest.raises(xf.XFError) as e:
            xf.check_select(*args)
        assert e.value.code == code
    with pytest.raises(xf.XFError) as e:
        xf.check_select_echo(sel, dict(sel, transcript="00" * 32))
    assert e.value.code == "E_DOWNGRADE"


# ------------------------------------------- precedence beyond the vectors --
def _hdr_stream(*records: bytes) -> bytes:
    return R.encode_stream([HELLO_FILE]) + b"".join(records)


def _value_rec(repr_rec=None, prov_children=b"", bound_rec=None, extra=b"", data=b"\x00" * 8):
    E = R.enc_record
    repr_rec = repr_rec if repr_rec is not None else E(0x20, 1, b"\x01\x00")
    bound_rec = bound_rec if bound_rec is not None else E(0x28, 1, b"\x00\x00\x03")
    prov = E(0x2C, 1, b"\x01" + b"\x11" * 16 + R.enc_str("arith.add") + prov_children)
    return E(0x0C, 1, repr_rec + bound_rec + prov + E(0x34, 1, data) + extra)


DUPLICATE_CASES = {
    # rule 2 on types that no required group covers (vector X08 only has BOUND)
    "two SEEDs in PROV": _value_rec(prov_children=R.enc_record(0x51, 1, b"\x01") + R.enc_record(0x51, 1, b"\x02")),
    "malformed then valid VERIFIED": _value_rec(prov_children=R.enc_record(0x55, 1, b"\x22" * 16 + b"\x09")
                                                + R.enc_record(0x55, 1, b"\x22" * 16 + b"\x00")),
    "SEED v2 then SEED v1 (every occurrence counts)": _value_rec(
        prov_children=R.enc_record(0x51, 2, b"") + R.enc_record(0x51, 1, b"")),
    "two DIGESTs": _value_rec(extra=R.enc_record(0x38, 1, b"\x01" + b"\x00" * 32) * 2),
    "two AFFINEs": _value_rec(repr_rec=R.enc_record(0x20, 1, b"\x05\x00" + R.enc_record(0x44, 1, b"\x01\x00\x01" + b"\x00" * 8) * 2),
                              data=b"\x00"),
}


@pytest.mark.parametrize("case", sorted(DUPLICATE_CASES))
def test_duplicate_rule_2_beyond_required_groups(case):
    """SPEC 3 rule 2: a non-repeatable known child twice is E_DUPLICATE, also
    for safe-to-ignore types and whatever the versions. The vectors only
    cover BOUND, which rule 6 would catch anyway; this catches a reader that
    drops rule 2 and silently keeps the second SEED."""
    b = _hdr_stream(DUPLICATE_CASES[case])
    for codec in (R, xf):
        with pytest.raises(codec.XFError) as e:
            codec.decode_stream(b)
        assert e.value.code == "E_DUPLICATE", (codec.__name__, e.value)


PRECHECK_CASES = {
    # SPEC 4 rule 2: the count check comes before reading any element, so it
    # wins over faults a reader would only see while reading the elements
    "rank 40 with no dims (not E_LIMIT)": _hdr_stream(_value_rec(repr_rec=R.enc_record(0x20, 1, b"\x01\x28"))),
    "block rank 50 with a 0 dim (not E_DOMAIN)": _hdr_stream(_value_rec(
        bound_rec=R.enc_record(0x28, 1, b"\x01\x00\x03\x00\x02\x32\x00"))),
    "OFFER count 100, first label invalid (not E_DOMAIN)": R.enc_record(0x04, 1, b"\x02" + b"\x00" * 16 + R.enc_record(
        0x18, 1, R.enc_str("eca.xf") + b"\x01\x64\x01" + R.enc_str("x"))),
    "INPUTS count 5 with one digest": _hdr_stream(_value_rec(prov_children=R.enc_record(0x48, 1, b"\x05" + b"\xab" * 32))),
}


@pytest.mark.parametrize("case", sorted(PRECHECK_CASES))
def test_count_precheck_precedence(case):
    """Catches a reader without the count pre-check (it would report the
    element's own fault, or E_LIMIT, instead of E_TRUNCATED)."""
    b = PRECHECK_CASES[case]
    for codec in (R, xf):
        with pytest.raises(codec.XFError) as e:
            codec.decode_stream(b)
        assert e.value.code == "E_TRUNCATED", (codec.__name__, e.value)
