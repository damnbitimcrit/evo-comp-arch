"""Regression tests for the independent review's codec findings (X-XF-1 to
X-XF-4): eca.contracts.xf, eca.boundary and eca.core.value.

Each test reproduces one reviewed defect and failed on the code before its
fix. Plug-ins are the fake engine and verifier of test_boundary, loaded with
the real loader; their misbehaviour is set in the manifest's `config`."""
import dataclasses
import json

import numpy as np
import pytest

from eca import boundary
from eca.boundary import BoundaryError, EngineEndpoint, EngineSession, VerifierSession
from eca.contracts import xf
from eca.core.value import Bound, Prov, Repr, Value, f64_value
from test_boundary import engine_descriptor, inputs, make_plugin, verifier_descriptor

TRANSPORTS = ["wire", "inproc"]
HELLO_FILE_OFFERS = [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.2"}]}]


def _stale(x) -> Value:
    """A value whose digest was cached, then its data changed in place."""
    v = f64_value(np.asarray(x, dtype=np.float64))
    v.digest()
    v.data[0] += 100.0
    return v


# ------------------------------------------------------------- X-XF-1 --
def test_replace_does_not_copy_the_digest_cache():
    """dataclasses.replace(v, data=...) is a new content: its digest is
    computed from the new data, not inherited (Value._digest is init=False).
    Attribute assignment of the cache still works (the coordinator re-bounds
    values with unchanged data that way)."""
    v = f64_value(np.arange(4.0))
    d = v.digest()
    w = dataclasses.replace(v, data=v.data + 1.0)
    assert w._digest is None
    assert w.digest() == xf.value_digest(w) != d
    u = dataclasses.replace(v, bound=Bound("abs", eps=[1.0]))
    u._digest = d
    assert u.digest() == d == xf.value_digest(u)


def test_encoders_never_emit_a_stale_digest():
    """encode_value / StreamWriter.value compute DIGEST from the bytes they
    emit. A cached digest that disagrees (data changed after .digest()) is
    E_DIGEST at the writer instead of a record every reader rejects; the
    stream stays usable. Without DIGEST the value encodes, and its decoded
    digest is that of the new data."""
    a = _stale([1.0, 2.0])
    with pytest.raises(xf.XFError) as e:
        xf.encode_value(a, digest=True)
    assert e.value.code == "E_DIGEST"
    w = xf.StreamWriter("file")
    w.hello("file", bytes(16), HELLO_FILE_OFFERS)
    with pytest.raises(xf.XFError) as e:
        w.value(a, digest=True)
    assert e.value.code == "E_DIGEST"
    w.value(a)                                  # no DIGEST: nothing stale is written
    fresh = f64_value(np.array([5.0, 6.0]))
    fresh.digest()
    w.value(fresh, digest=True)
    got = xf.decode_stream(w.getvalue())
    assert [m["t"] for m in got] == ["HELLO", "VALUE", "VALUE"]
    assert got[2]["digest"]["hex"] == xf.value_digest(fresh)
    rd = xf.StreamReader("file")
    vals = [m for m in rd.feed(w.getvalue()) if isinstance(m, Value)]
    assert vals[0].digest() == xf.value_digest(a) != a._digest


def test_canonical_value_recomputes_the_digest():
    """canonical_value never copies a cached digest: without DIGEST the
    result's digest is computed from its data; with DIGEST a stale cache is
    E_DIGEST, as on the wire."""
    a = _stale([1.0, 2.0, 3.0])
    c = xf.canonical_value(a)
    assert c.digest() == xf.value_digest(c) == xf.value_digest(a) != a._digest
    with pytest.raises(xf.XFError) as e:
        xf.canonical_value(a, digest=True)
    assert e.value.code == "E_DIGEST"


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_verifier_returning_replaced_candidate_with_other_data_is_refused(tmp_path, transport):
    """A verifier that returns dataclasses.replace(candidate, data=other) is
    refused with E_DIGEST in both transports (eca.verifier SPEC 1: same DATA
    and REPR). Before the fix, inproc accepted it as 'pass'/'certified'
    because the candidate's cached digest travelled with the new data."""
    he = make_plugin(tmp_path, engine_descriptor())
    hv = make_plugin(tmp_path, verifier_descriptor("replace-check"), kind="verifier", config={"replace_data": True})
    ins = inputs(4, seed=1)
    with EngineSession(he) as s:
        cand = s.call("arith.add", ins).outputs[0]
    with VerifierSession(hv, transport=transport) as vs:
        with pytest.raises(BoundaryError) as e:
            vs.check("arith.add", cand, ins)
    assert e.value.code == "E_DIGEST"


@pytest.mark.parametrize("digests", [True, False])
@pytest.mark.parametrize("transport", TRANSPORTS)
def test_input_changed_after_its_digest_is_refused(tmp_path, transport, digests):
    """An input whose data changed after its digest was cached is refused
    with E_DIGEST before anything is sent, in both transports and with or
    without DIGEST records; the engine is never invoked. Before the fix,
    inproc ran the engine on the new data and its output's PROV.INPUTS named
    a digest that matches no input."""
    he = make_plugin(tmp_path, engine_descriptor())
    a, b = _stale([1.0, 2.0, 3.0, 4.0]), f64_value(np.ones(4))
    with EngineSession(he, transport=transport, digests=digests) as s:
        with pytest.raises(BoundaryError) as e:
            s.call("arith.add", [a, b])
        assert e.value.code == "E_DIGEST" and s._ep.calls == 0
        r = s.call("arith.add", [f64_value(a.data), b])         # the session stays usable
    assert r.outputs[0].prov.inputs[0] == xf.value_digest(a)


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_candidate_changed_after_its_digest_is_refused(tmp_path, transport):
    """The same for a verifier's candidate: E_DIGEST, the verifier never runs."""
    he = make_plugin(tmp_path, engine_descriptor())
    hv = make_plugin(tmp_path, verifier_descriptor(), kind="verifier")
    ins = inputs(4, seed=2)
    with EngineSession(he) as s:
        cand = s.call("arith.add", ins).outputs[0]
    cand = dataclasses.replace(cand, data=np.array(cand.data))   # writable copy, digest recomputed
    cand.digest()
    cand.data[1] = 7.0
    with VerifierSession(hv, transport=transport) as vs:
        with pytest.raises(BoundaryError) as e:
            vs.check("arith.add", cand, ins)
        assert e.value.code == "E_DIGEST" and vs._ep.calls == 0


# ------------------------------------------------------------- X-XF-2 --
@pytest.mark.parametrize("transport", TRANSPORTS)
def test_delivered_values_are_snapshots(tmp_path, transport):
    """What crosses the boundary is a snapshot in both transports: an engine
    reusing its output buffer cannot change an output already delivered, and
    the coordinator changing its input array afterwards cannot change what
    the engine received (an engine may keep inputs, e.g. a factorization
    cache keyed by digest). Delivered arrays are read-only."""
    h = make_plugin(tmp_path, engine_descriptor("ws-add"), config={"reuse_buffer": True})
    x = np.ones(3)
    with EngineSession(h, transport=transport) as s:
        y1 = s.call("arith.add", [f64_value(x), f64_value(x)]).outputs[0]
        d1 = y1.digest()
        s.call("arith.add", [f64_value(np.full(3, 5.0)), f64_value(np.full(3, 5.0))])
    assert y1.data.tolist() == [2.0, 2.0, 2.0] and xf.value_digest(y1) == d1
    assert not y1.data.flags.writeable
    eng = h.instance
    assert not np.shares_memory(y1.data, eng._buf)
    # inputs: the delivered input is not the coordinator's array
    seen = {}
    orig = eng.execute

    def spy(call):
        seen["a"] = call.inputs[0]
        return orig(call)

    eng.execute = spy
    try:
        src = np.arange(3.0)
        a = f64_value(src)
        with EngineSession(h, transport=transport) as s:
            s.call("arith.add", [a, f64_value(np.ones(3))])
        src[0] = 99.0                                   # the coordinator's array (f64_value does not copy)
        assert seen["a"].data.tolist() == [0.0, 1.0, 2.0]
        assert xf.value_digest(seen["a"]) == seen["a"].digest()
        assert not seen["a"].data.flags.writeable
    finally:
        eng.execute = orig


def test_canonical_value_keeps_digest_children_rule_5_2():
    """With digests on, canonical_value builds the DIGEST node as the writer
    does, so its NOTE and unknown children survive (Rule 5.2); without, they
    are not written, exactly as on the wire. Same as decode(encode(v))."""
    v = f64_value(np.arange(3.0))
    v.extras.update({"digest.notes": ("digest note",), "digest.unknown": (xf.Skipped(0x7F, 1, b"cs"),)})
    for dg in (True, False):
        rd = xf.StreamReader("file")
        w = xf.StreamWriter("file")
        w.hello("file", bytes(16), HELLO_FILE_OFFERS)
        w.value(v, digest=dg)
        [wire] = [m for m in rd.feed(w.getvalue()) if isinstance(m, Value)]
        c = xf.canonical_value(v, digest=dg)
        assert c.extras == wire.extras, dg
        assert c.digest() == wire.digest() == xf.value_digest(v)
    assert c.extras == {}


@pytest.mark.parametrize("field", ["note", "evidence"])
def test_lone_surrogates_are_refused_without_serializing(field):
    """NOTE and EVIDENCE text that is not encodable as UTF-8 (a lone
    surrogate) is E_UTF8 in canonical_value as in encode_value."""
    bad = chr(0xD800) if field == "note" else chr(0xDC80)
    v = f64_value(np.arange(2.0), bound=Bound("abs", eps=[1.0], evidence=(bad,) if field == "evidence" else ()))
    if field == "note":
        v = dataclasses.replace(v, notes=(bad,))
    for f in (lambda: xf.encode_value(v), lambda: xf.canonical_value(v)):
        with pytest.raises(xf.XFError) as e:
            f()
        assert e.value.code == "E_UTF8"


@pytest.mark.parametrize("field", ["note", "evidence"])
@pytest.mark.parametrize("transport", TRANSPORTS)
def test_boundary_refuses_non_utf8_text_in_both_transports(tmp_path, transport, field):
    h = make_plugin(tmp_path, engine_descriptor(), config={"bad_text": field})
    with EngineSession(h, transport=transport) as s:
        with pytest.raises(BoundaryError) as e:
            s.call("arith.add", inputs())
    assert e.value.code == "E_UTF8"


# ------------------------------------------------------------- X-XF-3 --
def _record(rid, engine_desc, *, op="arith.add", cls="measured", **over):
    det = {"component": engine_desc["id"], "version": engine_desc["implementation"]["version"], "op": op,
           "family": engine_desc["operations"][0]["error_model"]["family"]}
    det.update(over)
    return {"schema": "measurement-log/1", "id": rid, "class": cls, "workstream": "ref-impl",
            "subject": "test record", "metric": "max error / bound", "value": 0.5, "unit": "n/a",
            "detail": {k: v for k, v in det.items() if v is not None}}


def _log(tmp_path, *records, name="ref-impl.jsonl"):
    d = tmp_path / "mlog"
    d.mkdir(exist_ok=True)
    with open(d / name, "a") as f:
        for r in records:
            f.write((r if isinstance(r, str) else json.dumps(r)) + "\n")
    return str(d)


def test_dangling_evidence_id_does_not_lift_the_cap(tmp_path):
    """A descriptor declaring provenance 'measured' with an evidence ID that
    no measurement-log record has is capped as 'claimed' (eca.engine Rule
    5.1: a self-description is a claim until measured); the cap detail says
    why. Before the fix the output stayed 'certified'."""
    desc = engine_descriptor("self-measured", provenance="measured")
    desc["operations"][0]["error_model"]["evidence"] = ["M-ref-impl-9999"]
    h = make_plugin(tmp_path, desc)
    logs = _log(tmp_path, _record("M-ref-impl-0001", desc))
    with EngineSession(h, evidence_dir=logs) as s:
        r = s.call("arith.add", inputs())
    cap = r.detail["cap"]
    assert r.outputs[0].bound.derivation == "claimed"
    assert cap["limit"] == "claimed" and cap["provenance"] == "measured" and cap["provenance_used"] == "claimed"
    assert cap["evidence"]["resolved"] is False
    assert any("M-ref-impl-9999" in w and "no record" in w for w in cap["evidence"]["why"])
    assert cap["lowered"][0]["from"] == "certified"


def test_default_evidence_dir_is_the_repository_log(tmp_path):
    """Without evidence_dir, IDs resolve against the repository's
    evidence/measurement-log; the reviewer's dangling ID is not there."""
    desc = engine_descriptor("self-measured-default", provenance="measured")
    desc["operations"][0]["error_model"]["evidence"] = ["M-ref-impl-9999"]
    h = make_plugin(tmp_path, desc)
    with EngineSession(h) as s:
        r = s.call("arith.add", inputs())
    assert r.outputs[0].bound.derivation == "claimed"
    assert r.detail["cap"]["evidence"]["log_dir"].endswith("evidence/measurement-log")


@pytest.mark.parametrize("bad", ["other-engine", "other-op", "other-version", "other-family", "observed",
                                 "no-detail", "superseded", "duplicate", "one-of-two"])
def test_evidence_must_be_about_this_engine_and_op(tmp_path, bad):
    """A record that exists but measures another engine, op, version or error
    model family, is qualitative, carries no binding, is superseded, is
    ambiguous (duplicate ID), or is only one of two cited IDs, does not lift
    the cap."""
    desc = engine_descriptor("measured-add", provenance="measured")
    rid = desc["operations"][0]["error_model"]["evidence"][0]
    recs = {
        "other-engine": [_record(rid, desc, component="ab" * 16)],
        "other-op": [_record(rid, desc, op="arith.mul")],
        "other-version": [_record(rid, desc, version="9.9.9")],
        "other-family": [_record(rid, desc, family="gaussian-noise")],
        "observed": [_record(rid, desc, cls="observed")],
        "no-detail": [{k: v for k, v in _record(rid, desc).items() if k != "detail"}],
        "superseded": [_record(rid, desc), dict(_record("M-ref-impl-0002", desc), supersedes=rid)],
        "duplicate": [_record(rid, desc), _record(rid, desc, value=0.7)],
        "one-of-two": [_record(rid, desc)],
    }[bad]
    if bad == "one-of-two":
        desc["operations"][0]["error_model"]["evidence"] = [rid, "M-ref-impl-0404"]
    h = make_plugin(tmp_path, desc)
    with EngineSession(h, evidence_dir=_log(tmp_path, *recs, "not json")) as s:
        r = s.call("arith.add", inputs())
    assert r.outputs[0].bound.derivation == "claimed", r.detail["cap"]
    assert r.detail["cap"]["evidence"]["resolved"] is False and r.detail["cap"]["evidence"]["why"]


def test_resolved_evidence_lifts_the_cap(tmp_path):
    """A record (in any *.jsonl of the log directory) that names this
    engine's id and version, this op and its error model family lifts the
    cap to the family's best derivation; the resolution is recorded."""
    desc = engine_descriptor("measured-add-ok", provenance="measured")
    rid = desc["operations"][0]["error_model"]["evidence"][0]
    h = make_plugin(tmp_path, desc)
    logs = _log(tmp_path, _record(rid, desc), name="exp-framework.jsonl")
    with EngineSession(h, evidence_dir=logs) as s:
        r = s.call("arith.add", inputs())
        r2 = s.call("arith.add", inputs())
    assert r.outputs[0].bound.derivation == r2.outputs[0].bound.derivation == "certified"
    cap = r.detail["cap"]
    assert cap["limit"] == "certified" and cap["provenance_used"] == "measured"
    assert cap["evidence"] == {"ids": [rid], "resolved": True, "why": [], "log_dir": logs}


def test_claimed_provenance_never_reads_the_log(tmp_path, monkeypatch):
    """Nothing is resolved for a 'claimed' error model (no cost, no detail)."""
    h = make_plugin(tmp_path, engine_descriptor())
    monkeypatch.setattr(boundary, "resolve_evidence", lambda *a, **k: pytest.fail("log read for 'claimed'"))
    with EngineSession(h, evidence_dir=str(tmp_path / "nowhere")) as s:
        r = s.call("arith.add", inputs())
    assert r.detail["cap"]["provenance_used"] == "claimed" and "evidence" not in r.detail["cap"]


# ------------------------------------------------------------- X-XF-4 --
def _stray_value(handle_id):
    return Value(Repr("f64", (1,)), np.array([42.0]), Bound("abs", derivation="certified", eps=[0.0]),
                 Prov("engine-output", handle_id, "arith.add"))


class _ValueAfterSelectR(EngineEndpoint):
    def on_hello(self, data):
        out = super().on_hello(data)
        self.writer.value(_stray_value(self.handle.id), digest=True)
        return out + self.writer.take()


class _DefsAfterSelectR(EngineEndpoint):
    def on_hello(self, data):
        out = super().on_hello(data)
        self.writer.defs([Repr("f64", (1,))])
        return out + self.writer.take()


@pytest.mark.parametrize("ep", [_ValueAfterSelectR, _DefsAfterSelectR])
def test_value_or_defs_in_the_handshake_from_the_component(tmp_path, ep):
    """A VALUE or DEFS that the component sends with its SELECT_R is
    E_UNEXPECTED: the coordinator sends ERROR, both sides end 'failed', and a
    second open() is E_STATE. Before the fix: AttributeError, session left
    'new', no ERROR, and a second open() raised a raw XFError."""
    h = make_plugin(tmp_path, engine_descriptor())
    s = EngineSession(h, endpoint_factory=ep, record=True)
    with pytest.raises(BoundaryError) as e:
        s.open()
    assert e.value.code == "E_UNEXPECTED"
    assert s.state == "failed" and s._ep.state == "failed" and s._ep.calls == 0
    sent = [m for m in xf.decode_stream(bytes(s.sent)) if isinstance(m["t"], str)]
    assert sent[-1]["t"] == "ERROR" and sent[-1]["code"] == xf.ERROR_CODES["E_UNEXPECTED"]
    with pytest.raises(BoundaryError) as e:
        s.open()
    assert e.value.code == "E_STATE"


def test_value_with_select_i_at_the_component(tmp_path):
    """SELECT_I followed by a VALUE in one chunk: the component answers
    ERROR E_UNEXPECTED and fails; the coordinator raises that code and fails."""
    h = make_plugin(tmp_path, engine_descriptor())
    s = EngineSession(h)
    ep = s._ep
    orig = ep.on_select

    def on_select(data):
        s._w.value(f64_value(np.array([1.0])), digest=True)
        return orig(data + s._w.take())

    ep.on_select = on_select
    with pytest.raises(BoundaryError) as e:
        s.open()
    assert e.value.code == "E_UNEXPECTED"
    assert s.state == "failed" and ep.state == "failed"


def test_any_exception_in_open_leaves_the_session_failed(tmp_path):
    h = make_plugin(tmp_path, engine_descriptor())

    class Broken(EngineEndpoint):
        def on_hello(self, data):
            raise RuntimeError("component crashed")

    s = EngineSession(h, endpoint_factory=Broken)
    with pytest.raises(RuntimeError):
        s.open()
    assert s.state == "failed"
    with pytest.raises(BoundaryError) as e:
        s.open()
    assert e.value.code == "E_STATE"
