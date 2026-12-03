"""eca.xf 1.0.0-draft.2 conformance: all 100 vectors through OUR codec
(eca.contracts.xf), with the comparison rules of SPEC 10.1.

The vendored reference codec appears only as an oracle for the harness
itself (test_harness_accepts_reference / rejects_mutants), so that a bug in
the comparator cannot make every vector pass vacuously."""
import json
import random
import struct

import numpy as np
import pytest

from eca import formalref
from eca.contracts import xf
from eca.core.value import Bound, Prov, Repr, Value

with open(formalref.XF_VECTORS) as _f:
    VFILE = json.load(_f)
VECTORS = VFILE["vectors"]
BY_ID = {v["id"]: v for v in VECTORS}
STREAM_CATS = ("valid", "invalid", "unknown-field", "version-mismatch")

# SPEC 10.1: floating fields compare by binary64 bit pattern ("inf" = +inf);
# integer fields exactly as integers; everything else exactly.
FLOAT_KEYS = {"eps", "mu", "sigma", "scales", "delta"}


def diff(a, b, key=None, path="$"):
    """None if equal under SPEC 10.1, else the path of the first difference."""
    if key in FLOAT_KEYS:
        if isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                return path + " (length)"
            for i, (x, y) in enumerate(zip(a, b)):
                r = diff(x, y, key, f"{path}[{i}]")
                if r:
                    return r
            return None
        if a == "inf" or b == "inf":
            return None if a == b else path
        if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, (int, float)) \
                or not isinstance(b, (int, float)):
            return path + " (not a number)"
        return None if struct.pack("<d", float(a)) == struct.pack("<d", float(b)) else path
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            return f"{path} keys {sorted(a)} != {sorted(b)}"
        for k in a:
            r = diff(a[k], b[k], k, f"{path}.{k}")
            if r:
                return r
        return None
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return path + " (length)"
        for i, (x, y) in enumerate(zip(a, b)):
            r = diff(x, y, key, f"{path}[{i}]")
            if r:
                return r
        return None
    return None if (type(a) is type(b) and a == b) else f"{path}: {a!r} != {b!r}"


def run_vector(codec, v) -> tuple[bool, str]:
    """SPEC 10.1 for one vector against `codec` (ours, or the reference)."""
    e = v["expect"]
    cat = v["category"]
    if cat == "negotiation":
        bi, br = bytes.fromhex(v["hello_i"]), bytes.fromhex(v["hello_r"])
        try:
            sel = codec.select if codec is xf else codec.negotiate
            ch = sel(codec.decode_message(bi), codec.decode_message(br))
            got = {"ok": True, "choices": ch, "transcript": codec.transcript_hash(bi, br)}
        except codec.XFError as ex:
            got = {"ok": False, "error": ex.code}
        if got["ok"] != e["ok"]:
            return False, f"ok {got} vs {e}"
        for k in got:
            r = diff(got[k], e[k], None, k)
            if r:
                return False, r
        if e["ok"]:
            try:
                codec.check_select(bi, br, codec.decode_message(bytes.fromhex(v["select"])))
                sc = "ok"
            except codec.XFError as ex:
                sc = ex.code
            if sc != e["select_check"]:
                return False, f"select_check {sc} != {e['select_check']}"
        return True, ""
    b = bytes.fromhex(v["hex"])
    try:
        dec, err = codec.decode_stream(b), None
    except codec.XFError as ex:
        dec, err = None, ex.code
    if not e["ok"]:
        return (err == e["error"]), f"error {err} != {e['error']}"
    if err is not None:
        return False, f"rejected a valid stream with {err}"
    r = diff(dec, e["decoded"])
    if r:
        return False, "decoded differs at " + r
    if codec.encode_stream(dec) != b:
        return False, "re-encoding our diagnostic form changed the bytes"
    if codec.encode_stream(e["decoded"]) != b:
        return False, "re-encoding expect.decoded changed the bytes"
    return True, ""


def test_vector_file_is_draft2_with_100_vectors():
    assert VFILE["contract"] == "eca.xf" and VFILE["revision"] == xf.REVISION == "1.0.0-draft.2"
    assert len(VECTORS) == 100 and len(BY_ID) == 100
    cats = {v["category"] for v in VECTORS}
    assert cats == {"valid", "invalid", "unknown-field", "version-mismatch", "negotiation", "relay"}


@pytest.mark.parametrize("vid", [v["id"] for v in VECTORS if v["category"] != "relay"])
def test_vector(vid):
    """Every non-relay vector, per SPEC 10.1, through our codec."""
    ok, why = run_vector(xf, BY_ID[vid])
    assert ok, f"{vid} ({BY_ID[vid]['description']}): {why}"


def test_harness_accepts_reference_codec():
    """The same harness passes the reference codec on every vector, so a
    failure above is our codec's, not the harness's."""
    ref = formalref.xf()
    bad = [v["id"] for v in VECTORS if v["category"] != "relay" and not run_vector(ref, v)[0]]
    assert bad == []


def test_harness_rejects_mutants():
    """Catches a vacuous comparator: -0 vs +0, 1 vs 1.0 in an integer field,
    a changed magnitude and a missing key must all be reported."""
    good = BY_ID["V03"]["expect"]["decoded"]
    assert diff(good, json.loads(json.dumps(good))) is None
    m = json.loads(json.dumps(good))
    m[1]["bound"]["eps"][0] = -m[1]["bound"]["eps"][0]
    assert diff(m, good)
    m = json.loads(json.dumps(good))
    m[0]["offers"][0]["min"] = 1.0
    assert diff(m, good)
    m = json.loads(json.dumps(good))
    del m[1]["digest"]
    assert diff(m, good)
    assert diff({"eps": [0.0]}, {"eps": [-0.0]})
    assert diff({"eps": ["inf"]}, {"eps": [1e308]})


# ------------------------------------------------------- incremental reader --
def _stream_kind(b: bytes) -> str:
    """The kind a caller would pass for this vector (a local input): from the
    first HELLO's role byte when there is one."""
    try:
        t, p = xf._rd_uv(b, 0, len(b))
        _, p = xf._rd_uv(b, p, len(b))
        _, p = xf._rd_uv(b, p, len(b))
        if t == xf.T_HELLO and p < len(b) and b[p] in (0, 1):
            return "session"
    except xf.XFError:
        pass
    return "file"


def _resolve_refs(msgs: list) -> list:
    """Expected messages with VALUE references replaced by their definitions
    (a Value always carries its REPR and PROV)."""
    reprs, provs, out = [], [], []
    for m in msgs:
        if m.get("t") == "DEFS":
            reprs += [d for d in m["defs"] if d["t"] == "REPR"]
            provs += [d for d in m["defs"] if d["t"] == "PROV"]
        if m.get("t") == "VALUE":
            m = dict(m)
            if "repr_ref" in m:
                m["repr"] = reprs[m.pop("repr_ref")["index"]]
            if "prov_ref" in m:
                m["prov"] = provs[m.pop("prov_ref")["index"]]
        out.append(m)
    return out


def _feed_chunks(b: bytes, kind: str, sizes) -> list:
    r = xf.StreamReader(kind)
    out, pos = [], 0
    for s in sizes:
        out += r.feed(b[pos:pos + s])
        pos += s
        if pos >= len(b):
            break
    out += r.feed(b[pos:])
    r.close()
    return out


@pytest.mark.parametrize("vid", [v["id"] for v in VECTORS if v["category"] in STREAM_CATS])
def test_vector_through_stream_reader(vid):
    """StreamReader, fed one byte at a time and in random chunks, gives the
    same messages (Values for VALUE) and the same error code as the one-shot
    decode. Catches a reader that checks a record before it is complete
    (wrong code on a split header) or loses DEFS state between feeds."""
    v = BY_ID[vid]
    b = bytes.fromhex(v["hex"])
    e = v["expect"]
    kind = _stream_kind(b)
    rng = random.Random(vid)
    plans = [[1] * len(b), [rng.randint(1, 7) for _ in range(len(b))], [len(b)]]
    for plan in plans:
        try:
            got, err = _feed_chunks(b, kind, plan), None
        except xf.XFError as ex:
            got, err = None, ex.code
        if not e["ok"]:
            assert err == e["error"], (vid, plan[:3], err)
            continue
        assert err is None, (vid, err)
        want = _resolve_refs(e["decoded"])
        assert len(got) == len(want)
        for g, w in zip(got, want):
            if isinstance(g, Value):
                g = xf.value_to_msg(g, digest="digest" in w)
            r = diff(g, w)
            assert r is None, (vid, r)


# ------------------------------------------------------------------ relay --
def test_relay_vector_r01():
    """R01: a value-changing relay keeps unknown copy-safe children (0x7F) and
    drops unknown not-copy-safe ones (0x79, 0x7D), at every level it changes
    (Rule 5.3), and the result is still a valid value. Catches a relay that
    forwards everything (Rule 5.2 applied to a changed value) or drops all."""
    v = BY_ID["R01"]
    types = v["unknown_types"]
    keep = v["expect"]["keep"]
    sk = tuple(xf.Skipped(t, 1, bytes([t])) for t in types)
    ex = {k: sk for k in ("unknown", "repr.unknown", "bound.unknown", "prov.unknown")}
    val = Value(Repr("f64", (2,)), np.array([1.0, 2.0]),
                Bound("abs", derivation="certified", eps=[1e-16]),
                Prov("engine-output", "11" * 16, "arith.add"), extras=ex)
    # the relay re-encodes f64 as f32 (R-CONVERT): REPR, DATA, BOUND, PROV change
    dropped = xf.drop_not_copy_safe(val)
    conv = Value(Repr("f32", (2,)), val.data.astype("<f4"),
                 Bound("abs", derivation="certified", eps=[1e-16 + 2.0 ** -24 * 2.0]),
                 Prov("conversion", "33" * 16, "convert"), extras=dropped.extras)
    msg = xf.decode_stream(_file_stream(conv))[1]
    seen = {path: sorted(int(u["t"]) for u in node.get("unknown", []))
            for path, node in (("VALUE", msg), ("REPR", msg["repr"]), ("BOUND", msg["bound"]), ("PROV", msg["prov"]))}
    assert seen == {p: keep for p in seen}
    assert sorted(t for t in types if xf.is_copy_safe(t)) == keep
    # a pass-through relay (nothing changed) forwards all of them byte for byte
    assert xf.decode_stream(_file_stream(val))[1]["unknown"] == [s.diag() for s in sk]


def _file_stream(v: Value) -> bytes:
    w = xf.StreamWriter("file")
    w.hello("file", bytes(16), [{"contract": "eca.xf", "min": 1, "versions": [xf.WRITE_VERSION]}])
    w.value(v)
    return w.getvalue()
