"""Ternary engine (eca/emulators/ternary): TQ1_0 weight memory, absmean
convert, linalg.matvec / linalg.matmul.

Oracles:
- wp1's independent Python reference for trit5 and TQ1_0,
  implementation/trit5/ref/trit5_ref.py, built against commit
  bdb7d9710bf26ec0deff5a8d09bd8de1d79f6a08 (git log -1 -- implementation/trit5);
- exact rational arithmetic (fractions.Fraction) for scales, quantization,
  local errors and products;
- the eca.xf codec (eca.contracts.xf) for the wire form.

Every random input comes from a fixed seed. No test here estimates a rate:
each one checks a deterministic property on every element of its inputs,
so there is no interval to report; sample sizes are justified where they
matter (the 10,000 random blocks).
"""
from __future__ import annotations

import glob
import importlib.util
import json
import math
import os
import time
from fractions import Fraction

import numpy as np
import pytest

from eca.boundary import EngineSession
from eca.contracts import descriptors as D
from eca.contracts import xf
from eca.core import compose
from eca.core.value import Affine, Bound, Prov, Repr, Value, f64_value
from eca.emulators.ternary import engine as TE
from eca.emulators.ternary import tq1
from eca.engines import loader
from eca.engines.api import Call
from test_lowfloat import refused

HERE = os.path.dirname(os.path.abspath(TE.__file__))
TRIT5_REF = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "trit5", "ref", "trit5_ref.py"))
TRIT5_COMMIT = "bdb7d9710bf26ec0deff5a8d09bd8de1d79f6a08"


def _load_ref():
    spec = importlib.util.spec_from_file_location("trit5_ref", TRIT5_REF)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = _load_ref()
AUDIT_UNUSED = [1, 20, 40, 60, 79, 99, 119, 138, 158, 178, 197, 217, 237]


@pytest.fixture(scope="module")
def eng():
    return loader.load_manifest(os.path.join(HERE, "ternary.plugin.json")).instance


def Fr(x) -> Fraction:
    return Fraction(float(x))


def trit_value(q, scales=None, gran="block", block=(1, 256), stype="f16", bound=None) -> Value:
    q = np.ascontiguousarray(np.asarray(q, dtype=np.int8))
    aff = None if scales is None else Affine(stype, gran, block, np.asarray(scales, dtype=np.float64))
    return Value(Repr("trit5", q.shape, aff), q, bound if bound is not None else Bound.exact(),
                 Prov("program-input"))


def f16_scales(rng, size, lo=-14, hi=8, zero_frac=0.1):
    s = np.exp2(rng.uniform(lo, hi, size)).astype(np.float16).astype(np.float64)
    s[rng.uniform(size=size) < zero_frac] = 0.0
    return s


def random_trits(rng, shape, p0=1 / 3):
    q = rng.choice(np.array([-1, 1], dtype=np.int8), size=shape)
    q[rng.uniform(size=shape) < p0] = 0
    return q


# ===================================================== byte map and blocks --
def test_byte_map_identical_to_reference_all_256_bytes():
    """raw -> TQ1_0 and TQ1_0 -> raw, one byte at a time, for all 256 byte
    values: same result as trit5_ref.raw_to_tq1 / tq1_to_raw, or the same
    error status (control codes 243-255 have no TQ1_0 form; the 13 non-image
    bytes are invalid). Also the vectorized call over whole arrays and the
    audit B2 facts. Catches a wrong rounding constant (floor instead of
    ceil), a decoder that accepts non-image bytes (llama.cpp does), and a
    mapper that silently maps a control code."""
    for b in range(256):
        for ours, ref in ((tq1.raw_to_tq1, R.raw_to_tq1), (tq1.tq1_to_raw, R.tq1_to_raw)):
            try:
                want, status = ref(b), None
            except R.Trit5Error as e:
                want, status = None, e.status
            if status is None:
                got = ours(np.array([b], dtype=np.uint8))
                assert got.dtype == np.uint8 and int(got[0]) == want, (ours.__name__, b)
                assert int(ours(b)) == want
            else:
                with pytest.raises(tq1.TQ1Error) as e:
                    ours(np.array([b], dtype=np.uint8))
                assert e.value.status == status and e.value.index == 0, (ours.__name__, b)
    raw = np.arange(243)
    images = tq1.raw_to_tq1(raw)
    assert images.tolist() == [R.raw_to_tq1(v) for v in range(243)]
    assert tq1.tq1_to_raw(images).tolist() == raw.tolist()
    assert sorted(set(range(256)) - set(images.tolist())) == AUDIT_UNUSED          # audit B2
    assert int(np.count_nonzero(images >= 243)) == 13                               # audit B2
    with pytest.raises(tq1.TQ1Error) as e:
        tq1.raw_to_tq1(np.arange(256))
    assert e.value.status == "TRIT5_ERR_CONTROL" and e.value.index == 243
    with pytest.raises(tq1.TQ1Error) as e:
        tq1.tq1_to_raw(np.arange(256))
    assert e.value.status == "TRIT5_ERR_TQ1_INVALID" and e.value.index == 1


def _block_of_value(v: int) -> list:
    """A block whose every 5-element group holds the trits of raw value v
    (the four qh groups its first four trits), laid out by the reference's
    own BLOCK_BYTES table."""
    trits = R.unpack5(v)
    block = [None] * 256
    for elems in R.BLOCK_BYTES:
        for e, t in zip(elems, trits):
            block[e] = t
    return block


def test_block_pack_unpack_all_243_values_identical_to_reference():
    """Every one of the 243 data values in every qs byte position (and all
    81 qh values in every qh position): the vectorized packer's bytes equal
    trit5_ref.block_pack's, and the vectorized unpacker inverts both.
    Catches a wrong element order (qs stride 32 / 16, qh stride 4), a wrong
    digit order, and qh's fifth digit set to 1 (trit5-raw padding) instead
    of 0."""
    blocks = [_block_of_value(v) for v in range(243)]
    T = np.array(blocks, dtype=np.int8)
    qs, qh = tq1.block_pack(T)
    assert qs.shape == (243, 48) and qh.shape == (243, 4) and qs.dtype == qh.dtype == np.uint8
    for i, blk in enumerate(blocks):
        rq, rh = R.block_pack(blk)
        assert bytes(qs[i]) == rq and bytes(qh[i]) == rh, i
        assert R.block_unpack(bytes(qs[i]), bytes(qh[i])) == blk
    assert np.array_equal(tq1.block_unpack(qs, qh), T)
    seen_qh = {int(b) for b in qh.reshape(-1)}
    assert len(seen_qh) == 81                                                       # all valid qh bytes
    one_qs, one_qh = tq1.block_pack(T[7])                                           # single-block form
    assert bytes(one_qs) == bytes(qs[7]) and np.array_equal(tq1.block_unpack(one_qs, one_qh), T[7])


def test_block_unpack_every_byte_value_at_every_position():
    """Each of the 52 byte positions of a valid block set to each of the 256
    byte values (13,312 blocks): our trits equal trit5_ref.block_unpack's, or
    both report the same error (TQ1_INVALID for the 13 non-image bytes,
    TQ1_TAIL for a qh byte with a non-zero fifth digit) at the same byte.
    Catches an unchecked qh tail digit and a decoder that reads non-image
    bytes as some neighbouring value."""
    base_qs, base_qh = R.block_pack(R.Lcg(4242).trits(256))
    base = np.frombuffer(base_qs + base_qh, dtype=np.uint8)
    allb = np.tile(base, (52 * 256, 1))
    pos = np.repeat(np.arange(52), 256)
    val = np.tile(np.arange(256), 52)
    allb[np.arange(allb.shape[0]), pos] = val
    T, _, _ = tq1.block_decode(allb[:, :48], allb[:, 48:])
    errs = tq1.block_errors(allb[:, :48], allb[:, 48:])
    n_err = 0
    for i in range(allb.shape[0]):
        try:
            want = R.block_unpack(bytes(allb[i, :48]), bytes(allb[i, 48:]))
            assert errs[i] is None and T[i].tolist() == want, i
        except R.Trit5Error as e:
            n_err += 1
            assert errs[i] == (e.status, e.index), (i, errs[i], e.status, e.index)
    assert n_err == 48 * 13 + 4 * (256 - 81)
    with pytest.raises(tq1.TQ1Error) as e:
        tq1.block_unpack(allb[:, :48], allb[:, 48:])
    first = next(i for i, x in enumerate(errs) if x is not None)
    assert e.value.index == (first, errs[first][1]) and e.value.status == errs[first][0]


def test_block_pack_unpack_10000_random_blocks_identical_to_reference():
    """10,000 random blocks: byte-identical to trit5_ref.block_pack, and
    block_unpack inverts both. Mix: 7,000 uniform blocks, 1,000 sparse
    (90 % zeros), 1,000 dense (5 % zeros), 1,000 runs of a constant trit.
    Sample size: in a uniform block each qs byte holds a given raw value with
    probability 1/243, so a given (position, value) pair is missed by 7,000
    uniform blocks with probability (242/243)^7000 < 3e-13, and some pair of
    the 48*243 + 4*81 = 11,988 is missed with probability < 4e-9 (union
    bound). The test asserts the full coverage on its fixed seed, so every
    byte value is compared at every position."""
    rng = np.random.default_rng(20261202)
    parts = [random_trits(rng, (7000, 256)), random_trits(rng, (1000, 256), p0=0.9),
             random_trits(rng, (1000, 256), p0=0.05)]
    runs = np.repeat(rng.integers(-1, 2, size=(1000, 16)).astype(np.int8), 16, axis=1)
    T = np.concatenate(parts + [runs])
    assert T.shape == (10000, 256)
    qs, qh = tq1.block_pack(T)
    pairs = set()
    for i in range(T.shape[0]):
        rq, rh = R.block_pack(T[i].tolist())
        assert bytes(qs[i]) == rq and bytes(qh[i]) == rh, i
    for i in range(0, T.shape[0], 7):                    # reference unpack on every 7th (it is the slow side)
        assert R.block_unpack(bytes(qs[i]), bytes(qh[i])) == T[i].tolist()
    assert np.array_equal(tq1.block_unpack(qs, qh), T)
    raw = tq1.tq1_to_raw(np.concatenate([qs, qh], axis=1))
    for p in range(52):
        pairs.update((p, int(v)) for v in np.unique(raw[:, p]))
    assert len(pairs) == 48 * 243 + 4 * 81


def test_packer_is_vectorized():
    """Pack and unpack of 4,096 blocks (1,048,576 trits) take well under a
    second; a per-element Python loop takes seconds. Generous limit: this
    guards the design, it is not a benchmark. Catches a per-element loop."""
    rng = np.random.default_rng(3)
    T = random_trits(rng, (4096, 256))
    t0 = time.perf_counter()
    qs, qh = tq1.block_pack(T)
    U = tq1.block_unpack(qs, qh)
    dt = time.perf_counter() - t0
    assert np.array_equal(U, T) and dt < 1.0, dt


def test_weight_memory_layout_and_corruption():
    """pack_matrix: one 54-byte block per (row, 256-column block), struct
    order qs (offset 0), qh (48), fp16 d (52), d = the block scale's binary16
    bits, the partial last block completed with trit 0; unpack_matrix
    inverts it and refuses a corrupted memory (an invalid qh byte, a non-zero
    padding trit) and a non-binary16 scale. Catches a scale stored in the
    wrong block and a padding lane that leaks into the product."""
    assert tq1.BLOCK_DTYPE.itemsize == 54
    assert [tq1.BLOCK_DTYPE.fields[f][1] for f in ("qs", "qh", "d")] == [0, 48, 52]
    rng = np.random.default_rng(11)
    m, n = 3, 700
    q = random_trits(rng, (m, n))
    d = f16_scales(rng, (m, 3))
    mem = tq1.pack_matrix(q, d)
    assert mem.shape == (9,) and mem.nbytes == 9 * 54 and len(mem.tobytes()) == 9 * 54
    assert np.array_equal(mem["d"].view(np.uint16), d.reshape(-1).astype(np.float16).view(np.uint16))
    t, d2 = tq1.unpack_matrix(mem, m, n)
    assert np.array_equal(t.reshape(m, -1)[:, :n], q) and np.all(t.reshape(m, -1)[:, n:] == 0)
    assert np.array_equal(d2, d)
    raw = mem.tobytes()
    blk = raw[54:108]
    assert R.block_unpack(blk[:48], blk[48:52]) == t.reshape(-1, 256)[1].tolist()
    bad = mem.copy()
    bad["qh"][4, 2] = 20                                     # a non-image byte
    with pytest.raises(tq1.TQ1Error, match="INVALID"):
        tq1.unpack_matrix(bad, m, n)
    bad = mem.copy()
    tt = np.zeros(256, dtype=np.int8)
    tt[-1] = 1                                               # element 255 sits in a padding lane (n = 700)
    bad["qs"][2], bad["qh"][2] = tq1.block_pack(tt)
    with pytest.raises(tq1.TQ1Error, match="PADDING"):
        tq1.unpack_matrix(bad, m, n)
    with pytest.raises(ValueError, match="binary16"):
        tq1.pack_matrix(q, d + 2.0 ** -30)


# =============================================================== the wire --
@pytest.mark.parametrize("shape", [(1,), (4,), (5,), (6,), (3, 7), (2, 256), (5, 700)])
def test_xf_trit5_data_equals_reference_pack_and_rejects_control_codes(shape):
    """eca.xf encodes a trit5 value whose DATA bytes are trit5_ref.pack of
    its trits in row-major order (first trit most significant, padding digit
    1 = trit 0), and the reference unpacks them back. A DATA byte 243-255 (a
    control code) makes the decoder fail with E_DOMAIN, through the binary
    record and the diagnostic form. Catches a codec and wp1 reference that
    have drifted apart (eca.xf 6.3 says they must agree)."""
    rng = np.random.default_rng(sum(shape) + 1)
    q = random_trits(rng, shape)
    flat = q.reshape(-1).tolist()
    want = R.pack(flat)
    for aff in (None, Affine("f16", "tensor", None, np.array([0.5]))):
        v = Value(Repr("trit5", q.shape, aff), q, Bound.exact(), Prov("program-input"))
        msg = xf.value_to_msg(v)
        assert bytes.fromhex(msg["data"]) == want
        assert R.unpack(want, len(flat)) == flat
        enc = xf.encode_value(v)
        assert enc.endswith(want)                              # DATA is the last child of VALUE
        back = xf.decode_message(enc)
        assert bytes.fromhex(back["data"]) == want
        for bad in range(243, 256):
            b2 = enc[:-len(want)] + bytes([bad]) + enc[len(enc) - len(want) + 1:]
            with pytest.raises(xf.XFError) as e:
                xf.decode_message(b2)
            assert e.value.code == "E_DOMAIN"
            m2 = dict(msg, data=(bytes([bad]) + want[1:]).hex())
            with pytest.raises(xf.XFError) as e:
                xf.msg_to_value(m2)
            assert e.value.code == "E_DOMAIN"


def test_convert_output_wire_bytes_are_trit5_raw_not_tq1(eng):
    """convert's output travels as trit5-raw (bytes 0..242), never as TQ1_0
    bytes, whose images reach 243..255 (audit B2); its DATA equals
    trit5_ref.pack of the trits. Catches an engine that leaks its TQ1_0
    weight memory onto the wire."""
    rng = np.random.default_rng(5)
    W = rng.standard_normal((4, 300)) * 3
    y = eng.execute(Call("convert", [f64_value(W)])).outputs[0]
    data = bytes.fromhex(xf.value_to_msg(y)["data"])
    assert data == R.pack(y.data.reshape(-1).tolist())
    assert max(data) <= 242
    # the same weights in the engine's TQ1_0 memory do use bytes 243..255 (on this seed: checked)
    mem = tq1.pack_matrix(y.data, y.repr.affine.scales.reshape(4, 2))
    stored = np.concatenate([mem["qs"].reshape(-1), mem["qh"].reshape(-1)])
    assert int(np.count_nonzero(stored >= 243)) > 0


# ================================================================ convert --
def _convert_inputs():
    rng = np.random.default_rng(29)
    X1 = rng.standard_normal((3, 700))
    X1[1, 256:512] = 0.0                                          # a zero block
    X1[2] *= rng.standard_cauchy(700)                              # heavy tails: clipping
    X2 = rng.standard_normal((5, 256)) * np.exp2(rng.uniform(-20, 10, (5, 1)))   # incl. subnormal f16 scales
    X3 = rng.standard_normal((2, 1))
    X4 = rng.standard_normal((4, 513)) * 1e4                       # scales near the top of binary16
    X5 = np.full((1, 255), 2.0 ** -40) * rng.choice([-1, 1], 255)   # mean rounds to f16 0: zero scale, nonzero W
    X6 = np.array([[0.5, -0.5, 1.5, -1.5]])                         # mean 1: ties at s/2 (-> 0) and 1.5 s (-> +-1)
    return [X1, X2, X3, X4, X5, X6]


def _exact_mean(row_block) -> Fraction:
    return sum(Fr(abs(v)) for v in row_block) / len(row_block)


def test_convert_scales_and_quantization_exact(eng):
    """AFFINE stype f16, block (1, 256), one scale per 256 consecutive
    weights of a row (last block partial); each scale is a binary16 number
    within half a binary16 spacing (plus the binary64 mean's rounding) of the
    exact block mean of |W|; q = clip(round(W / scale), -1, 1) with ties to
    even, checked in exact rationals; a zero block has scale 0. Catches
    absmax instead of absmean, a per-row instead of per-block scale, an
    unrounded scale, ties rounded away from zero, and quantizing with the
    unrounded s while storing f16(s)."""
    for X in _convert_inputs():
        m, n = X.shape
        nb = -(-n // 256)
        y = eng.execute(Call("convert", [f64_value(X)])).outputs[0]
        a = y.repr.affine
        assert y.repr.etype == "trit5" and y.repr.dims == (m, n) and y.data.dtype == np.int8
        assert a.stype == "f16" and a.gran == "block" and a.block == (1, 256) and a.scales.size == m * nb
        s = a.scales.reshape(m, nb)
        assert np.array_equal(s.astype(np.float16).astype(np.float64), s) and np.all(s >= 0)
        for i in range(m):
            for j in range(nb):
                blk = X[i, 256 * j:256 * (j + 1)]
                mean = _exact_mean(blk)
                spacing = Fr(np.spacing(np.float16(s[i, j])))
                assert abs(Fr(s[i, j]) - mean) <= spacing / 2 + mean * Fraction(1, 2 ** 44), (i, j)
                if mean == 0:
                    assert s[i, j] == 0
                sj = Fr(s[i, j])
                for k, xv in enumerate(blk):
                    qk = int(y.data[i, 256 * j + k])
                    want = 0 if sj == 0 else max(-1, min(1, round(Fr(xv) / sj)))   # Fraction round: half to even
                    assert qk == want, (i, j, k)
    y = eng.execute(Call("convert", [f64_value(_convert_inputs()[5])])).outputs[0]
    assert y.repr.affine.scales.tolist() == [1.0] and y.data.tolist() == [[0, 0, 1, -1]]
    y = eng.execute(Call("convert", [f64_value(_convert_inputs()[4])])).outputs[0]
    assert y.repr.affine.scales.tolist() == [0.0] and not np.any(y.data)


def test_abs_diff_up_against_fractions():
    """The local-error helper: |a - b| exact where the binary64 difference is
    exact (TwoSum), else rounded up by one step; never below the exact
    |a - b|. 200,000 pairs over a wide exponent range include tens of
    thousands of inexact differences, so both branches are exercised.
    Catches a bound taken as |RN(a - b)| (too small when inexact)."""
    rng = np.random.default_rng(31)
    N = 200_000
    a = rng.standard_normal(N) * np.exp2(rng.integers(-60, 60, N))
    b = rng.standard_normal(N) * np.exp2(rng.integers(-60, 60, N))
    b[:1000] = a[:1000] * (1 + 2.0 ** -40)                           # near-cancellation (Sterbenz: exact)
    a[1000:1100] = 2.0 ** -1070 * rng.integers(1, 9, 100)             # subnormal differences
    b[1000:1100] = 2.0 ** -1072 * rng.integers(1, 9, 100)
    lam = TE.abs_diff_up(a, b)
    inexact = 0
    for ai, bi, li in zip(a.tolist(), b.tolist(), lam.tolist()):
        ex = abs(Fraction(ai) - Fraction(bi))
        rn = abs(ai - bi)
        assert Fraction(li) >= ex
        if Fraction(rn) == ex:
            assert li == rn
        else:
            inexact += 1
            assert li == math.nextafter(rn, math.inf)
    assert inexact > 10_000


def test_convert_local_error_exact_against_fractions(eng):
    """The attached local error lambda_i = |W_i - f16(s) q_i| holds against
    exact rational arithmetic for every element, and is exactly that
    difference (the subtraction is exact in binary64 here: README 2.2), on
    inputs with clipping, ties, zero blocks, subnormal and near-overflow
    binary16 scales. Element granularity, exact inputs: the bound's
    magnitudes are the local errors themselves. Catches a bound that ignores
    clipping (s/2 alone) or uses the unrounded s."""
    for X in _convert_inputs():
        y = eng.execute(Call("convert", [f64_value(X)], {"bound_gran": "element"})).outputs[0]
        m, n = X.shape
        s = y.repr.affine.scales.reshape(m, -1)
        lam = y.bound.eps.reshape(m, n)
        assert y.bound.kind == "abs" and y.bound.gran == "element"
        for i in range(m):
            for k in range(n):
                exact = abs(Fr(X[i, k]) - Fr(s[i, k // 256]) * int(y.data[i, k]))
                assert Fr(lam[i, k]) == exact, (i, k)


@pytest.mark.parametrize("gran", ["block", "element", "tensor"])
def test_convert_bound_provenance_usage(eng, gran):
    """The bound (abs, max norm, derivation claimed: family unknown caps it)
    at block (1, 256) by default, element or tensor on request, contains the
    exact quantization error of every element; PROV origin engine-output,
    producer = engine id, op convert, INPUTS = the input digest; usage:
    conversions = elements, energy within the descriptor's PROXY cost bound,
    byte counts of the trit5 wire form, TQ1_0 memory and dense f16. Catches
    a granule-order mix-up between AFFINE scales and bound granules."""
    X = _convert_inputs()[0]
    v = f64_value(X)
    res = eng.execute(Call("convert", [v], {} if gran == "block" else {"bound_gran": gran}))
    (y,) = res.outputs
    b = y.bound
    assert b.kind == "abs" and b.norm == "max" and b.derivation == "claimed" and b.gran == gran
    assert b.block == ((1, 256) if gran == "block" else None)
    el = compose.element_abs(b, y)
    den = y.denote()
    for di, xi, ei in zip(den.reshape(-1), X.reshape(-1), el.reshape(-1)):
        assert abs(Fr(di) - Fr(xi)) <= Fr(ei)
    assert y.prov.origin == "engine-output" and y.prov.producer == eng.id == D.component_id("ternary")
    assert y.prov.op == "convert" and y.prov.inputs == (v.digest(),) and y.prov.seed is None
    u = res.usage
    cb = D.cost_bound(eng.op_entry("convert")["cost_model"], D.op_sizes("convert", [X.shape]))
    assert u.conversions == X.size and 0 < u.energy_proxy_j <= cb["energy_j"]
    det = u.detail
    assert det["scales"] == 9 and det["tq1_0_bytes"] == 9 * 54 and det["dense_f16_bytes"] == 2 * X.size
    assert det["trit5_wire_bytes"] == (X.size + 4) // 5 + 2 * 9 and det["zero_blocks"] == 1
    assert det["zero_weights"] == int(np.count_nonzero(y.data == 0))
    assert u.bytes_out == det["trit5_wire_bytes"] and u.bytes_in == X.nbytes


def test_convert_refusals(eng):
    """Inputs convert cannot handle with a sound bound are refused, never
    converted: non-finite values, a block mean beyond binary16 (no finite
    fp16 scale), non-matrices, an empty matrix, a non-float etype, an
    unknown bound granularity."""
    R_ = refused(eng)
    for bad, match in ((np.array([[1.0, np.inf]]), "non-finite"), (np.full((2, 3), 7e4), "binary16"),
                       (np.ones(5), "matrix"), (np.ones((2, 2, 2)), "matrix"), (np.ones((0, 3)), "empty")):
        with pytest.raises(R_, match=match):
            eng.execute(Call("convert", [f64_value(bad)]))
    with pytest.raises(R_, match="must be one of"):
        eng.execute(Call("convert", [trit_value(np.zeros((2, 2)))]))
    with pytest.raises(R_, match="bound_gran"):
        eng.execute(Call("convert", [f64_value(np.ones((2, 2)))], {"bound_gran": "row"}))
    ok = eng.execute(Call("convert", [f64_value(np.full((2, 3), 6e4))])).outputs[0]
    assert ok.repr.affine.scales.tolist() == [60000.0, 60000.0]


# ========================================================= matvec, matmul --
def _exact_products(q, s_blocks, X):
    """Exact (f16(s) q) X in rationals: (m, c) list of Fractions."""
    m, n = q.shape
    c = X.shape[1]
    Xf = [[Fr(X[k, j]) for j in range(c)] for k in range(n)]
    out = []
    for i in range(m):
        row = []
        for j in range(c):
            acc = Fraction(0)
            for k in range(n):
                if q[i, k]:
                    acc += Fr(s_blocks[i, k // 256]) * int(q[i, k]) * Xf[k][j]
            row.append(acc)
        out.append(row)
    return out


def _mm_cases():
    rng = np.random.default_rng(37)
    cases = []
    for (m, n), p0 in (((6, 700), 1 / 3), ((4, 256), 0.0), ((3, 1), 0.5), ((5, 513), 0.8), ((2, 255), 1 / 3)):
        q = random_trits(rng, (m, n), p0)
        s = f16_scales(rng, (m, -(-n // 256)))
        x = rng.standard_normal(n) * np.exp2(rng.uniform(-30, 30, n))
        cases.append((q, s, x))
    # underflow: the smallest subnormal binary16 scale times tiny activations
    q = random_trits(rng, (3, 600), 0.2)
    s = np.full((3, 3), 2.0 ** -24)
    x = rng.standard_normal(600) * 2.0 ** -1040
    cases.append((q, s, x))
    # cancellation: row 0 alternates +1, -1 over x = 1e8 + noise, so its
    # block sums are tiny against |A||x|
    q = random_trits(rng, (4, 520), 0.1)
    q[0] = np.where(np.arange(520) % 2 == 0, 1, -1)
    x = 1e8 + rng.standard_normal(520)
    cases.append((q, f16_scales(rng, (4, 3), zero_frac=0.0), x))
    return cases


def test_matvec_within_ieee_rn_bound_of_dense_reference(eng):
    """y = linalg.matvec(A, x) for exact trit5 + f16 block-scale A: the
    exact dense reference (f16(s) q) x, in rationals, is within the attached
    local error of every output, and that local error is the descriptor's
    ieee-rn formula gamma_n |A||x| + n eta (1 + gamma_n) with u = 2^-53 (README
    section 3). Cases: partial blocks, n < 256, n = 1, zero scales,
    subnormal results (eta matters), heavy cancellation. Catches a wrong
    TQ1_0 element order, a scale applied to the wrong block, padding lanes
    entering the sum, and an error model too small for the blocked
    accumulation."""
    for q, s, x in _mm_cases():
        A = trit_value(q, s.reshape(-1))
        res = eng.execute(Call("linalg.matvec", [A, f64_value(x)], {"bound_gran": "element"}))
        (y,) = res.outputs
        assert y.repr.etype == "f64" and y.repr.dims == (q.shape[0],)
        assert y.bound.kind == "abs" and y.bound.derivation == "claimed"
        exact = _exact_products(q, s, x.reshape(-1, 1))
        absA = np.abs(TE.scales_per_element(s, q.shape[1])) * np.abs(q)
        formula = np.asarray(compose.local_matvec(absA, np.abs(x), "f64"))
        assert np.array_equal(y.bound.eps, formula)
        for i in range(q.shape[0]):
            assert abs(Fr(y.data[i]) - exact[i][0]) <= Fr(y.bound.eps[i]), i
        assert y.prov.op == "linalg.matvec" and y.prov.inputs == (A.digest(), f64_value(x).digest())


def test_matmul_within_ieee_rn_bound_and_equals_matvec_per_column(eng):
    """linalg.matmul: every column within the ieee-rn formula of the exact
    product, and bit-identical to linalg.matvec of that column (eca.engine:
    matmul is matvec per column). Catches a matmul path that reorders the
    accumulation or mixes up columns."""
    rng = np.random.default_rng(41)
    for m, k, n in ((5, 600, 3), (3, 256, 4), (2, 1, 2), (4, 300, 1)):
        q = random_trits(rng, (m, k))
        s = f16_scales(rng, (m, -(-k // 256)))
        B = rng.standard_normal((k, n)) * np.exp2(rng.uniform(-20, 20, (k, 1)))
        A = trit_value(q, s.reshape(-1))
        C = eng.execute(Call("linalg.matmul", [A, f64_value(B)], {"bound_gran": "element"})).outputs[0]
        assert C.repr.dims == (m, n) and C.prov.op == "linalg.matmul"
        lam = C.bound.eps.reshape(m, n)
        exact = _exact_products(q, s, B)
        for i in range(m):
            for j in range(n):
                assert abs(Fr(C.data[i, j]) - exact[i][j]) <= Fr(lam[i, j]), (i, j)
        for j in range(n):
            yj = eng.execute(Call("linalg.matvec", [A, f64_value(B[:, j].copy())], {"bound_gran": "element"})).outputs[0]
            assert np.array_equal(yj.data, C.data[:, j]) and np.array_equal(yj.bound.eps, lam[:, j])


def test_accumulation_order_is_the_documented_one(eng):
    """Bit-identical to a plain-Python restatement of README section 3:
    per block, a running binary64 sum over the block's columns left to
    right, adding x_k for weight +1, subtracting it for -1, skipping 0;
    then fl(d * block sum); then the block products summed left to right.
    Pins the order that `replay: seed+version` and the README describe.
    Catches a pairwise or BLAS reduction slipped into the kernel."""
    rng = np.random.default_rng(43)
    m, n = 4, 700
    q = random_trits(rng, (m, n))
    s = f16_scales(rng, (m, 3), zero_frac=0.0)
    x = rng.standard_normal(n) * np.exp2(rng.uniform(-40, 40, n))
    y = eng.execute(Call("linalg.matvec", [trit_value(q, s.reshape(-1)), f64_value(x)])).outputs[0]
    xs = x.tolist()
    for i in range(m):
        tot = None
        for j in range(3):
            acc = 0.0
            for k in range(256 * j, min(n, 256 * (j + 1))):
                if q[i, k] == 1:
                    acc = acc + xs[k]
                elif q[i, k] == -1:
                    acc = acc - xs[k]
            p = float(s[i, j]) * acc
            tot = p if tot is None else tot + p
        assert y.data[i] == tot, i


def test_zero_weights_are_skipped_not_multiplied(eng):
    """Columns whose weights are all 0 are skipped lanes: a NaN or an
    infinity of x there does not reach y (0 * inf would give NaN in a
    multiply-based emulation). The bound of such an output is +inf anyway
    (Rule 1.4 via propagate: a non-finite input element), which is
    conservative. usage.detail counts the skipped lanes. Catches a dense
    multiply in place of add/subtract/skip."""
    rng = np.random.default_rng(47)
    q = random_trits(rng, (3, 300))
    q[:, [5, 280]] = 0
    s = f16_scales(rng, (3, 2), zero_frac=0.0)
    x = rng.standard_normal(300)
    x_bad = x.copy()
    x_bad[5], x_bad[280] = np.nan, np.inf
    A = trit_value(q, s.reshape(-1))
    y0 = eng.execute(Call("linalg.matvec", [A, f64_value(x)])).outputs[0]
    res = eng.execute(Call("linalg.matvec", [A, f64_value(x_bad)], {"bound_gran": "element"}))
    y1 = res.outputs[0]
    assert np.all(np.isfinite(y1.data)) and np.array_equal(y0.data, y1.data)
    assert np.all(np.isinf(y1.bound.eps))
    zeros = int(np.count_nonzero(q == 0))
    assert res.usage.detail["skipped_lanes"] == zeros and res.usage.detail["zero_weights"] == zeros


def test_matvec_affine_forms_and_refusals(eng):
    """Any AFFINE whose scale is constant within each (row, 256-column) block
    and a binary16 number gives the same y bits as the equivalent block
    (1, 256) scales (tensor scale, block (2, 512), no AFFINE = scale 1);
    others are refused: f32 scales off the binary16 grid, a scale that
    varies inside a block, a scale count that does not match the shape, a
    non-f64 x, mismatched shapes, a trit5 element outside {-1, 0, 1}, an
    empty operand. Catches a TQ1_0 d taken from the wrong granule."""
    rng = np.random.default_rng(53)
    m, n = 4, 600
    q = random_trits(rng, (m, n))
    x = f64_value(rng.standard_normal(n))
    blk = lambda s: eng.execute(Call("linalg.matvec", [trit_value(q, s.reshape(-1)), x])).outputs[0].data  # noqa: E731
    one = eng.execute(Call("linalg.matvec", [trit_value(q), x])).outputs[0].data
    assert np.array_equal(one, blk(np.ones((m, 3))))
    t = eng.execute(Call("linalg.matvec", [trit_value(q, [0.375], "tensor", None, "f32"), x])).outputs[0].data
    assert np.array_equal(t, blk(np.full((m, 3), 0.375)))
    s2 = f16_scales(rng, (2, 2), zero_frac=0.0)
    b2 = eng.execute(Call("linalg.matvec", [trit_value(q, s2.reshape(-1), "block", (2, 512)), x])).outputs[0].data
    exp = np.repeat(s2, 2, axis=0)[:, [0, 0, 1]]          # 256-blocks 0, 1 lie in tile column 0, block 2 in 1
    assert np.array_equal(b2, blk(exp))
    R_ = refused(eng)
    with pytest.raises(R_, match="binary16"):
        eng.execute(Call("linalg.matvec", [trit_value(q, [0.1], "tensor", None, "f32"), x]))
    with pytest.raises(R_, match="varies"):
        eng.execute(Call("linalg.matvec", [trit_value(q, np.arange(1, 4 * 5 + 1, dtype=float), "block", (1, 128)), x]))
    with pytest.raises(R_, match="scales for 12"):                 # a program input the codec never checked
        eng.execute(Call("linalg.matvec", [trit_value(q, np.ones(5)), x]))
    with pytest.raises(R_, match="must be one of"):
        eng.execute(Call("linalg.matvec", [trit_value(q), Value(Repr("f32", (n,)), np.ones(n, np.float32),
                                                                 Bound.exact(), Prov("program-input"))]))
    with pytest.raises(R_, match="shapes"):
        eng.execute(Call("linalg.matvec", [trit_value(q), f64_value(np.ones(n + 1))]))
    q2 = q.copy()
    q2[0, 0] = 2
    with pytest.raises(R_, match="outside"):
        eng.execute(Call("linalg.matvec", [trit_value(q2), x]))
    with pytest.raises(R_, match="empty"):
        eng.execute(Call("linalg.matmul", [trit_value(q), f64_value(np.ones((n, 0)))]))


def test_usage_detail_and_energy(eng):
    """usage.detail reports the TQ1_0 memory (54 bytes per block, padding
    lanes included) against dense f16 (2 bytes per weight), the fraction of
    zero weights (skipped lanes), and the PROXY energy events; the energy
    equals those events times eca/energy.py's constants and stays within the
    descriptor's energy_j bound; conversions = block dequantizations."""
    from eca import energy
    rng = np.random.default_rng(59)
    m, n, c = 8, 600, 3
    q = random_trits(rng, (m, n), p0=0.6)
    A = trit_value(q, f16_scales(rng, (m, 3)).reshape(-1))
    for op, B in (("linalg.matvec", f64_value(rng.standard_normal(n))),
                  ("linalg.matmul", f64_value(rng.standard_normal((n, c))))):
        cc = 1 if op == "linalg.matvec" else c
        res = eng.execute(Call(op, [A, B]))
        det = res.usage.detail
        zeros = int(np.count_nonzero(q == 0))
        assert det["weight_memory"] == "TQ1_0" and det["tq1_0_blocks"] == m * 3
        assert det["tq1_0_bytes"] == m * 3 * 54 and det["dense_f16_bytes"] == 2 * m * n
        assert det["padding_lanes"] == m * (3 * 256 - n)
        assert det["zero_weights"] == zeros and det["zero_fraction"] == zeros / (m * n)
        assert det["skipped_lanes"] == zeros * cc and det["accumulate_ops"] == (m * n - zeros) * cc
        ev = det["energy_events"]
        assert ev == {"f64.add": (m * n - zeros) * cc + m * 2 * cc, "f64.mul": m * 3 * cc}
        e = energy.digital("f64", ev["f64.mul"], ev["f64.add"])
        assert res.usage.energy_proxy_j == pytest.approx(e, rel=1e-12)
        cb = D.cost_bound(eng.op_entry(op)["cost_model"], D.op_sizes(op, [A.repr.dims, B.repr.dims]))
        assert res.usage.energy_proxy_j <= cb["energy_j"]
        assert res.usage.conversions == m * 3 * cc
        assert res.usage.bytes_in == (m * n + 4) // 5 + 2 * m * 3 + B.data.nbytes


def test_chain_convert_then_matvec_contains_exact_product(eng):
    """End to end: exact f64 W -> convert (run-time quantization bound,
    clipping included) -> matvec with exact x: the propagated R-MATVEC bound
    contains the exact W x of the original matrix (Definition 1.2), element
    by element; the same through matmul. Catches a convert bound that
    composes wrongly (granule mix-up, missing clipped mass)."""
    rng = np.random.default_rng(61)
    W = rng.standard_normal((5, 600)) * rng.standard_cauchy((5, 1))
    W[:, :3] *= 50                                                 # clipped outliers
    x = rng.standard_normal(600)
    B = rng.standard_normal((600, 2))
    Aq = eng.execute(Call("convert", [f64_value(W)])).outputs[0]
    y = eng.execute(Call("linalg.matvec", [Aq, f64_value(x)], {"bound_gran": "element"})).outputs[0]
    C = eng.execute(Call("linalg.matmul", [Aq, f64_value(B)], {"bound_gran": "element"})).outputs[0]
    assert y.bound.kind == "abs" and y.bound.derivation == "claimed"
    for i in range(5):
        ex = sum(Fr(a) * Fr(b) for a, b in zip(W[i], x))
        assert abs(Fr(y.data[i]) - ex) <= Fr(y.bound.eps[i])
        for j in range(2):
            ex = sum(Fr(a) * Fr(b) for a, b in zip(W[i], B[:, j]))
            assert abs(Fr(C.data[i, j]) - ex) <= Fr(C.bound.eps.reshape(5, 2)[i, j])


# ================================================== boundary, descriptor --
@pytest.mark.parametrize("transport", ["wire", "inproc"])
def test_engine_session_round_trip(transport):
    """Through eca.boundary.EngineSession (handshake, then values as eca.xf
    records): convert's trit5 + AFFINE output crosses the wire, comes back
    as the input of matvec and matmul, and every result equals a direct
    execute bit for bit (data, scales, bound magnitudes); the coordinator's
    PROV checks pass and the cap leaves 'claimed'. Catches a trit5 value
    that does not survive the codec (packing, AFFINE, block bound)."""
    h = loader.load_manifest(os.path.join(HERE, "ternary.plugin.json"))
    direct = h.instance
    rng = np.random.default_rng(67)
    W = rng.standard_normal((6, 520))
    x = rng.standard_normal(520)
    B = rng.standard_normal((520, 2))
    with EngineSession(h, transport=transport) as s:
        rc = s.call("convert", [f64_value(W)])
        (A,) = rc.outputs
        ry = s.call("linalg.matvec", [A, f64_value(x)], {"bound_gran": "element"})
        rm = s.call("linalg.matmul", [A, f64_value(B)])
    dA = direct.execute(Call("convert", [f64_value(W)])).outputs[0]
    ra, rd = A.repr, dA.repr
    assert (ra.etype, ra.dims, ra.affine.stype, ra.affine.gran, ra.affine.block) == \
        (rd.etype, rd.dims, rd.affine.stype, rd.affine.gran, rd.affine.block)
    assert np.array_equal(ra.affine.scales, rd.affine.scales)
    assert np.array_equal(A.data, dA.data) and np.array_equal(A.bound.eps, dA.bound.eps)
    assert A.digest() == dA.digest() and A.bound.derivation == "claimed" and A.bound.block == (1, 256)
    dy = direct.execute(Call("linalg.matvec", [dA, f64_value(x)], {"bound_gran": "element"})).outputs[0]
    assert np.array_equal(ry.outputs[0].data, dy.data) and np.array_equal(ry.outputs[0].bound.eps, dy.bound.eps)
    dm = direct.execute(Call("linalg.matmul", [dA, f64_value(B)])).outputs[0]
    assert np.array_equal(rm.outputs[0].data, dm.data)
    assert ry.outputs[0].prov.producer == h.id and ry.outputs[0].prov.inputs[0] == A.digest()
    assert rc.detail["cap"]["limit"] == "claimed" and ry.detail["cap"]["limit"] == "claimed"
    if transport == "wire":
        assert rc.detail["value_bytes_from"] > (W.size + 4) // 5               # trit5 DATA travelled packed
        assert rc.detail["value_bytes_from"] < W.size                          # ... five per byte
    assert rc.usage.detail["tq1_0_bytes"] == 6 * 3 * 54


def test_descriptor_valid_loadable_and_matches_generator():
    """The shipped JSON passes the vendored eca.engine document check,
    equals build_descriptor() apart from implementation.version, and loads
    through the loader (discovery, strict). It says only what a physical
    engine could say: no seed, no RNG, no code internals; convert family
    unknown, matvec/matmul ieee-rn with u = 2^-53 and eta = RU(2^-1075)."""
    with open(os.path.join(HERE, "ternary.descriptor.json")) as f:
        doc = json.load(f)
    assert D.check_document(doc) is None
    want = TE.build_descriptor("ternary")
    doc["implementation"]["version"] = want["implementation"]["version"]
    assert doc == want
    assert doc["id"] == D.component_id("ternary") and doc["trust_domain"] == "local"
    assert doc["implementation"]["lineage"] == "sq0-ref-impl" and doc["contracts"] == D.CONTRACTS_ENGINE
    ops = {e["op"]: e for e in doc["operations"]}
    assert set(ops) == {"convert", "linalg.matvec", "linalg.matmul"}
    assert ops["convert"]["error_model"] == {"family": "unknown", "provenance": "claimed"}
    assert ops["convert"]["outputs"][0]["reprs"] == ["trit5"]
    for op in ("linalg.matvec", "linalg.matmul"):
        em = ops[op]["error_model"]
        assert em["family"] == "ieee-rn" and em["params"]["u"] == 2.0 ** -53 and em["params"]["eta"] == 2.0 ** -1074
        assert em["provenance"] == "claimed" and ops[op]["inputs"][0]["reprs"] == ["trit5"]
    text = json.dumps(doc).lower()
    assert text.count("seed") == text.count('"seed+version"') and "rng" not in text and "numpy" not in \
        json.dumps({k: v for k, v in doc.items() if k != "implementation"}).lower()
    h = loader.load_manifest(os.path.join(HERE, "ternary.plugin.json"))
    assert type(h.instance).__name__ == "TernaryEngine"
    assert h.descriptor["implementation"]["version"] == D.implementation_version()
    reg = loader.discover([HERE], builtin=False, strict=True)
    assert [hh.descriptor["name"] for hh in reg.engines.values()] == ["ternary"]


# =================================================================== slow --
def _slow_selected(request) -> bool:
    return "slow" in (request.config.getoption("-m") or "")


@pytest.mark.slow
def test_timing_report(request):
    """Times of the TQ1_0 packer/unpacker and of matvec on this host, 15
    runs each, medians with distribution-free order-statistic 95 % intervals
    (eca.mlog.median_ci). n = 15 gives the interval [x_(4), x_(12)] at an
    achieved 96.5 %, so up to three disturbed runs on either side (other
    agents share this machine) cannot set an endpoint. Prototype limit: Python/NumPy emulation
    times, not engine times. Not written to the measurement log. Run with
    -m slow."""
    if not _slow_selected(request):
        pytest.skip("timing report: run with -m slow")
    from eca import mlog
    eng_ = loader.load_manifest(os.path.join(HERE, "ternary.plugin.json")).instance
    rng = np.random.default_rng(71)
    rows = []
    T = random_trits(rng, (4096, 256))
    for name, fn in (("block_pack 4096 blocks", lambda: tq1.block_pack(T)),
                     ("block_unpack 4096 blocks", lambda: tq1.block_unpack(*tq1.block_pack(T)))):
        ts = []
        for _ in range(15):
            t0 = time.perf_counter_ns()
            fn()
            ts.append(time.perf_counter_ns() - t0)
        rows.append((name, float(np.median(ts)), mlog.median_ci(ts)))
    for m, n in ((1024, 1024), (4096, 4096)):
        A = trit_value(random_trits(rng, (m, n)), f16_scales(rng, (m, -(-n // 256))).reshape(-1))
        x = f64_value(rng.standard_normal(n))
        A.digest(), x.digest()
        ts = []
        for _ in range(15):
            t0 = time.perf_counter_ns()
            eng_.execute(Call("linalg.matvec", [A, x]))
            ts.append(time.perf_counter_ns() - t0)
        rows.append((f"matvec {m}x{n}", float(np.median(ts)), mlog.median_ci(ts)))
    print("\nternary timing, ns: median [95% CI]")
    for name, med, ci in rows:
        print(f"  {name:28s} {med:.3e} [{ci['lo']:.3e}, {ci['hi']:.3e}]  {ci['method']}")
    assert all(ci["hi"] < 6e10 for _, _, ci in rows)
