"""Tests for the eca.xf reference codec.

    python3 -m pytest -q architecture/contracts/exchange-format/ref/test_xf.py
"""
import io
import json
import os
import random
import struct
import contextlib

import pytest

import xf
import gen_registry
import check_vectors

HERE = os.path.dirname(os.path.abspath(__file__))
VEC = os.path.join(HERE, "..", "vectors", "vectors.json")
REG = os.path.join(HERE, "..", "registry.json")


def test_vectors_pass():
    assert check_vectors.run(VEC) == 0


def test_vectors_file_is_regenerable():
    """The committed vectors are exactly what gen_vectors.py produces."""
    import subprocess, sys
    out = subprocess.run([sys.executable, os.path.join(HERE, "gen_vectors.py")], capture_output=True, check=True, cwd=HERE).stdout
    assert out == open(VEC, "rb").read()


def test_registry_matches_codec():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        gen_registry.main()
    assert json.loads(buf.getvalue()) == json.load(open(REG))


def test_type_flags_follow_rule_5_1():
    must = {"HELLO", "SELECT", "VALUE", "DEFS", "ERROR", "OFFER", "CHOICE", "REPR", "REPR_REF", "BOUND",
            "PROV", "PROV_REF", "DATA", "DIGEST", "AUTH", "AFFINE", "INPUTS"}
    for name, t in xf.T.items():
        assert (not xf.is_ignorable(t)) == (name in must), name
    assert xf.is_copy_safe(xf.T["NOTE"]) and not xf.is_copy_safe(xf.T["EVIDENCE"])


def test_uvarint_roundtrip_and_canonical():
    rng = random.Random(1)
    for _ in range(5000):
        n = rng.getrandbits(rng.randint(1, 64))
        b = xf.enc_uv(n)
        v, p = xf.dec_uv(b, 0, len(b))
        assert v == n and p == len(b)
    for n in [0, 1, 127, 128, 2**63, 2**64 - 1]:
        b = xf.enc_uv(n)
        assert xf.dec_uv(b, 0, len(b))[0] == n
    assert len(xf.enc_uv(2**64 - 1)) == 10


def test_e8_rounds_up():
    rng = random.Random(2)
    for _ in range(5000):
        x = abs(rng.gauss(0, 1)) * 2.0 ** rng.randint(-140, 140)
        y = xf.dec_mag(xf.enc_mag(x, 4), 4, 0)
        assert y >= x
        if 2.0**-126 <= x <= 2.0**126:
            assert y < 2 * x or y == x


@pytest.mark.parametrize("mt", [2, 3])
def test_narrow_floats_round_up(mt):
    rng = random.Random(3)
    for _ in range(5000):
        x = abs(rng.gauss(0, 1)) * 2.0 ** rng.randint(-30, 30)
        assert xf.dec_mag(xf.enc_mag(x, mt), mt, 0) >= x


def random_value(rng):
    et = rng.choice(["f64", "f32", "i8", "trit5", "u16"])
    rank = rng.randint(0, 3)
    dims = [rng.randint(0, 4) for _ in range(rank)]
    n = xf.elem_count(dims)
    rep = {"t": "REPR", "etype": et, "dims": dims}
    if et == "trit5":
        trits = [rng.choice([-1, 0, 1]) for _ in range(n)]
        out = []
        for i in range(0, n, 5):
            g = trits[i:i + 5] + [0] * (5 - len(trits[i:i + 5]))
            v = 0
            for t in g:
                v = v * 3 + t + 1
            out.append(v)
        data = bytes(out)
    else:
        data = bytes(rng.getrandbits(8) for _ in range(xf.data_size(xf.ETYPE_CODE[et], dims)))
    kind = rng.choice(xf.KINDS)
    bd = {"kind": kind, "sense": "forward", "derivation": rng.choice(xf.DERIVS)}
    if kind not in ("exact", "unknown"):
        gran = rng.choice(["tensor", "element", "block"]) if rank else rng.choice(["tensor", "element"])
        bd.update(norm="max" if kind == "dist.moments" else rng.choice(xf.NORMS), gran=gran,
                  mtype=rng.choice(["f64", "f32", "f16", "e8"]))
        if gran == "block":
            bd["block"] = [rng.randint(1, 3) for _ in range(rank)]
        c = xf.granule_count(gran, dims, bd.get("block"))
        mt = xf.MTYPE_CODE[bd["mtype"]]
        mags = [xf.dec_mag(xf.enc_mag(abs(rng.gauss(0, 1e-3)), mt), mt, 0) for _ in range(c)]
        if kind == "dist.moments":
            bd.update(mu=mags, sigma=list(mags), family=rng.choice(xf.FAMILIES), corr=rng.choice(xf.CORRS))
        else:
            bd["eps"] = mags
        if kind.startswith("prob"):
            bd.update(delta=rng.random(), scope=rng.choice(xf.SCOPES))
    v = {"t": "VALUE", "repr": rep, "bound": bd,
         "prov": {"t": "PROV", "origin": "engine-output", "producer": "33" * 16, "op": "x.y"},
         "data": data.hex()}
    if rng.random() < 0.5:
        v["digest"] = {"alg": "sha256", "hex": "auto"}
    return v


HELLO = {"t": "HELLO", "role": "file", "nonce": "00" * 16,
         "offers": [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.2"}]}]}


def test_random_roundtrip():
    rng = random.Random(4)
    for _ in range(500):
        b = xf.encode_stream([HELLO, random_value(rng)])
        dec = xf.decode_stream(b)
        assert xf.encode_stream(dec) == b


def test_mutations_never_crash():
    """Any byte string either decodes (and then re-encodes identically) or
    raises XFError. Nothing else: no other exception, no silent change."""
    rng = random.Random(5)
    for _ in range(3000):
        b = bytearray(xf.encode_stream([HELLO, random_value(rng)]))
        for _ in range(rng.randint(1, 4)):
            op = rng.random()
            i = rng.randrange(len(b))
            if op < 0.6:
                b[i] = rng.getrandbits(8)
            elif op < 0.8:
                del b[i]
            else:
                b.insert(i, rng.getrandbits(8))
        try:
            dec = xf.decode_stream(bytes(b))
        except xf.XFError:
            continue
        assert xf.encode_stream(dec) == bytes(b)
