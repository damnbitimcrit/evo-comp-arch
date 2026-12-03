"""eca.boundary: handshake, value transport and coordinator-side checks.

Fake engine and verifier plug-ins are written into pytest's tmp_path
(manifest + descriptor + engine.py) and loaded with the real loader, so the
descriptor goes through the vendored eca.engine / eca.verifier document
check like any plug-in. Their behaviour (lying about the producer, a bound
derivation, a wrong op) is set in the manifest's `config`, which is the
vehicle side, not the descriptor."""
import copy
import json
import textwrap

import numpy as np
import pytest

from eca import boundary, formalref
from eca.boundary import BoundaryError, EngineEndpoint, EngineSession, VerifierSession
from eca.contracts import xf
from eca.contracts.descriptors import component_id
from eca.core.value import Bound, Prov, Repr, Value, f64_value
from eca.engines.api import ExecContext
from eca.engines.loader import load_manifest

U64 = 1.1102230246251565e-16

ENGINE_PY = textwrap.dedent('''
    import numpy as np
    from eca.contracts.xf import Skipped
    from eca.core.value import Bound, Prov, Repr, Value
    from eca.engines.api import Engine, Result, Usage

    class FakeAdd(Engine):
        """arith.add in binary64; misbehaves as its config says (test only)."""
        def execute(self, call):
            cfg = self.config
            a, b = call.inputs
            y = np.asarray(a.data, dtype=np.float64) + np.asarray(b.data, dtype=np.float64)
            eps = np.abs(y).reshape(-1) * 2.0 ** -53
            if cfg.get("bad_count"):
                eps = eps[:-1]
            evidence = tuple(cfg.get("evidence", ()))
            notes = ("fake",)
            if cfg.get("bad_text") == "evidence":      # a lone surrogate: not encodable as UTF-8
                evidence += (chr(0xDC80),)
            if cfg.get("bad_text") == "note":
                notes += (chr(0xD800),)
            bound = Bound("abs", derivation=cfg.get("derivation", "certified"), gran="element",
                          mtype=cfg.get("mtype", "f64"), eps=eps, evidence=evidence,
                          notes=("bound note",))
            seed = None if call.ctx.seed is None else int(call.ctx.seed).to_bytes(8, "little")
            prov = Prov(cfg.get("origin", "engine-output"), cfg.get("producer", self.id), cfg.get("op", call.op),
                        inputs=tuple(v.digest() for v in call.inputs), seed=seed)
            extras = {"unknown": (Skipped(0x7D, 1, b"nc"), Skipped(0x7F, 1, b"cs"))}
            if cfg.get("digest_extras"):           # children of DIGEST (kept when digests are on)
                extras["digest.notes"] = ("digest note",)
                extras["digest.unknown"] = (Skipped(0x7D, 1, b"dn"), Skipped(0x7F, 1, b"dc"))
            if cfg.get("reuse_buffer"):            # one workspace written by every call
                if getattr(self, "_buf", None) is None or self._buf.shape != y.shape:
                    self._buf = np.empty(y.shape)
                self._buf[...] = y
                y = self._buf
            out = Value(Repr("f64", y.shape), y, bound, prov, notes=notes, extras=extras)
            outs = [out] * int(cfg.get("n_outputs", 1))
            if cfg.get("bad_second"):          # a valid first output, then an invalid one
                outs = [out, Value(out.repr, y, Bound("abs", gran="element", eps=eps[:-1]), prov)]
            return Result(outs, Usage(wall_ns=7, detail={"seed": call.ctx.seed, "params": call.params,
                                                         "device_time_ns": call.ctx.device_time_ns,
                                                         "input_writeable": bool(a.data.flags.writeable)}))
''')

VERIFIER_PY = textwrap.dedent('''
    import numpy as np
    from eca.core.value import Bound, Prov, Value
    from eca.engines.api import Usage
    from eca.verifiers.api import CheckResult, Verifier

    class FakeAddCheck(Verifier):
        """Recomputes a + b in binary64 and reports |candidate - recomputed|
        (a FAKE, not a rigorous enclosure: test only)."""
        def check(self, req):
            cfg = self.config
            a, b = req.inputs
            err = np.abs(req.candidate.data - (a.data + b.data)).reshape(-1)
            bound = Bound("abs", derivation=cfg.get("derivation", "certified"), gran="element", eps=err)
            prov = Prov(cfg.get("origin", "verifier-output"), cfg.get("producer", self.id), req.op,
                        inputs=tuple(v.digest() for v in req.inputs))
            data = req.candidate.data + (1.0 if cfg.get("alter_data") else 0.0)
            est = Value(req.candidate.repr, np.array(data), bound, prov)
            if cfg.get("replace_data"):        # the candidate object with other DATA (dataclasses.replace)
                import dataclasses
                est = dataclasses.replace(req.candidate, data=np.array(req.candidate.data) + 1.0,
                                          bound=bound, prov=prov)
            return CheckResult(est, cfg.get("verdict", "pass"), Usage(wall_ns=3),
                               {"method": req.method, "extra": sorted(req.extra)})
''')


def engine_descriptor(name="fake-add", *, provenance="claimed", contracts=None, family="ieee-rn"):
    em = {"family": family, "params": {"u": U64}, "provenance": provenance}
    if provenance == "measured":
        em["evidence"] = ["M-ref-impl-0001"]
    return {
        "contract": "eca.engine", "version": {"major": 1, "label": "draft.1"},
        "id": component_id("test/" + name), "name": name,
        "implementation": {"lineage": "sq0-ref-impl-test", "version": "0.0.1"},
        "substrate": "emulator:test", "trust_domain": "local",
        "contracts": contracts if contracts is not None else
        {"eca.xf": [{"major": 1, "label": "draft.2"}], "eca.engine": [{"major": 1, "label": "draft.1"}]},
        "operations": [{
            "op": "arith.add",
            "inputs": [{"name": "a", "reprs": ["f64"]}, {"name": "b", "reprs": ["f64"]}],
            "outputs": [{"name": "y", "reprs": ["f64"]}],
            "error_model": em,
            "cost_model": {"time_ns": {"terms": [{"coef": 1000, "pow": {"n": 1}}]}, "kind": "upper",
                           "provenance": "claimed"},
            "replay": "seed+version"}],
    }


def verifier_descriptor(name="fake-check", derivation="certified"):
    return {
        "contract": "eca.verifier", "version": {"major": 1, "label": "draft.1"},
        "id": component_id("test/" + name), "name": name,
        "implementation": {"lineage": "sq0-ref-impl-test-verifier", "version": "0.0.1"},
        "trust_domain": "local",
        "checks": [{
            "op": "arith.add",
            "certifies": {"sense": "forward", "kind": "abs", "norm": "max", "gran": "element"},
            "derivation": derivation, "method": "exact-recompute",
            "precision": {"etype": "f64", "u": U64}, "needs": ["inputs"],
            "cost_model": {"time_ns": {"terms": [{"coef": 10, "pow": {"n": 1}}]}, "kind": "upper",
                           "provenance": "claimed"}}],
    }


def evidence_log(tmp_path, *descs) -> str:
    """A measurement-log directory with one record per engine descriptor that
    names its id, version, op and error-model family (what
    boundary.resolve_evidence requires), and the descriptors' evidence lists
    pointed at those records. Test records only, never the repository log."""
    d = tmp_path / "evidence-log"
    d.mkdir(exist_ok=True)
    with open(d / "test.jsonl", "a") as f:
        for k, desc in enumerate(descs):
            em = desc["operations"][0]["error_model"]
            rid = f"M-test-{k + 1:04d}"
            em["evidence"] = [rid]
            f.write(json.dumps({
                "schema": "measurement-log/1", "id": rid, "class": "measured", "workstream": "test",
                "subject": f"error model of {desc['name']} (test record)", "metric": "max |error| / bound",
                "value": 0.5, "unit": "n/a",
                "detail": {"component": desc["id"], "version": desc["implementation"]["version"],
                           "op": desc["operations"][0]["op"], "family": em["family"]}}) + "\n")
    return str(d)


def make_plugin(tmp_path, desc, *, kind="engine", config=None):
    d = tmp_path / (desc["name"] + "-" + kind + str(abs(hash(json.dumps(config, sort_keys=True))) % 10 ** 8))
    d.mkdir()
    (d / "descriptor.json").write_text(json.dumps(desc))
    if kind == "engine":
        (d / "engine.py").write_text(ENGINE_PY)
        binding = {"kind": "python", "file": "engine.py", "class": "FakeAdd"}
    else:
        (d / "verifier.py").write_text(VERIFIER_PY)
        binding = {"kind": "python", "file": "verifier.py", "class": "FakeAddCheck"}
    man = {"manifest": "eca.plugin", "version": "v0-prototype", "kind": kind, "descriptor": "descriptor.json",
           "binding": binding, "config": config or {}}
    p = d / (desc["name"] + ".plugin.json")
    p.write_text(json.dumps(man))
    return load_manifest(str(p))


@pytest.fixture
def engine(tmp_path):
    return make_plugin(tmp_path, engine_descriptor())


def inputs(n=4, seed=0):
    rng = np.random.default_rng(seed)
    return [f64_value(rng.standard_normal(n)), f64_value(rng.standard_normal(n))]


# ------------------------------------------------------------- handshake --
def test_handshake_negotiates_both_contracts(engine):
    """open() negotiates eca.engine draft.1 and eca.xf draft.2, reports a
    transcript that equals SHA-256 of the two HELLOs actually exchanged, and
    the recorded handshake bytes are valid session streams for the reference
    codec too. Catches offers out of contract order (E_ORDER at the peer), a
    transcript over re-encoded rather than received bytes, SELECT_I not
    echoing SELECT_R."""
    s = EngineSession(engine, record=True, nonce=b"\xa1" * 16)
    rep = s.open()
    assert rep.negotiated == {"eca.engine": {"major": 1, "label": "draft.1"},
                              "eca.xf": {"major": 1, "label": "draft.2"}}
    assert s.negotiated == rep.negotiated and rep.ns > 0
    assert rep.bytes_sent == len(s.sent) and rep.bytes_received == len(s.received)
    ref = formalref.xf()
    mine_i, mine_r = ref.decode_stream(bytes(s.sent)), ref.decode_stream(bytes(s.received))
    # one GREASE record each side (type id 31 + 64k, safe-to-ignore), skipped by both readers
    assert [m["t"] for m in mine_i][:2] == ["HELLO", "SELECT"] and len(mine_i) == 3
    assert [m["t"] for m in mine_r][::2] == ["HELLO", "SELECT"] and len(mine_r) == 3
    for g in (mine_i[2], mine_r[1]):
        assert (g["t"] >> 2) % 64 == 31 and g["t"] & 1
    mine_r = [mine_r[0], mine_r[2]]
    assert [o["contract"] for o in mine_i[0]["offers"]] == ["eca.engine", "eca.xf"]
    assert mine_i[0]["role"] == "initiator" and mine_r[0]["role"] == "responder"
    hi = ref.enc_message(mine_i[0], [])
    hr = ref.enc_message(mine_r[0], [])
    assert rep.transcript == ref.transcript_hash(hi, hr) == mine_r[1]["transcript"] == mine_i[1]["transcript"]
    assert mine_i[1]["choices"] == mine_r[1]["choices"]
    assert s.engine_id == engine.id and s.lineage == "sq0-ref-impl-test" and s.descriptor is engine.descriptor


def test_state_rules(engine):
    """call() before open() and after close() is E_STATE; open() twice too;
    an op the descriptor does not declare is E_OP before anything is sent."""
    s = EngineSession(engine)
    with pytest.raises(BoundaryError) as e:
        s.call("arith.add", inputs())
    assert e.value.code == "E_STATE"
    s.open()
    with pytest.raises(BoundaryError) as e:
        s.open()
    assert e.value.code == "E_STATE"
    with pytest.raises(BoundaryError) as e:
        s.call("linalg.matvec", inputs())
    assert e.value.code == "E_OP" and s._ep.calls == 0
    s.close()
    with pytest.raises(BoundaryError) as e:
        s.call("arith.add", inputs())
    assert e.value.code == "E_STATE"


@pytest.mark.parametrize("floors", [{"eca.xf": 2}, {"eca.engine": 2}])
def test_floor_failure_is_no_common(engine, floors):
    """A floor above every common version fails the whole negotiation with
    E_NO_COMMON (SPEC 8.2, N04) rather than degrading; the engine is never
    invoked and the session is unusable."""
    s = EngineSession(engine, min_versions=floors)
    with pytest.raises(BoundaryError) as e:
        s.open()
    assert e.value.code == "E_NO_COMMON"
    assert s._ep.state == "failed" and s._ep.calls == 0
    with pytest.raises(BoundaryError) as e:
        s.call("arith.add", inputs())
    assert e.value.code == "E_STATE"


def test_descriptor_without_engine_contract_is_no_common(tmp_path):
    """An engine whose descriptor does not list eca.engine cannot be talked
    to: E_NO_COMMON (the initiator's contracts all need a common version)."""
    h = make_plugin(tmp_path, engine_descriptor(contracts={"eca.xf": [{"major": 1, "label": "draft.2"}]}))
    with pytest.raises(BoundaryError) as e:
        EngineSession(h).open()
    assert e.value.code == "E_NO_COMMON"


class _WrongChoice(EngineEndpoint):
    """Answers with a SELECT whose eca.engine choice is not the selection."""
    def choose(self, hello_i, hello_r):
        ch = super().choose(hello_i, hello_r)
        return [dict(c, label="draft.2") if c["contract"] == "eca.engine" else c for c in ch]


class _DroppedChoice(EngineEndpoint):
    def choose(self, hello_i, hello_r):
        return [c for c in super().choose(hello_i, hello_r) if c["contract"] == "eca.xf"]


class _WrongTranscript(EngineEndpoint):
    def transcript(self, hi, hr):
        return xf.transcript_hash(hi[:-1] + bytes([hi[-1] ^ 0xFF]), hr)


@pytest.mark.parametrize("ep", [_WrongChoice, _DroppedChoice, _WrongTranscript])
def test_tampered_endpoint_is_downgrade(engine, ep):
    """A component side whose SELECT_R does not match the selection, or whose
    transcript is not over the HELLOs exchanged, is refused with E_DOWNGRADE;
    the coordinator sends ERROR, so the endpoint fails too, and no value is
    ever exchanged (SPEC 8.3 step 5)."""
    s = EngineSession(engine, endpoint_factory=ep, record=True)
    with pytest.raises(BoundaryError) as e:
        s.open()
    assert e.value.code == "E_DOWNGRADE"
    assert s._ep.state == "failed" and s._ep.calls == 0
    sent = xf.decode_stream(bytes(s.sent))
    assert [m["t"] for m in sent] == ["HELLO", "ERROR"] and sent[1]["code"] == xf.ERROR_CODES["E_DOWNGRADE"]
    with pytest.raises(BoundaryError):
        s.call("arith.add", inputs())


# ------------------------------------------------------------------ calls --
def _value_signature(v: Value) -> dict:
    return {"msg": xf.value_to_msg(v), "extras": v.extras, "writeable": v.data.flags.writeable}


@pytest.mark.parametrize("extra_cfg", [{}, {"reuse_buffer": True}, {"digest_extras": True}],
                         ids=["plain", "reused-buffer", "digest-children"])
def test_wire_and_inproc_give_identical_outputs(tmp_path, extra_cfg):
    """The same call over 'wire' and 'inproc' gives the same outputs (data
    bits, bound magnitudes rounded to f32 as the wire would, retained
    children, read-only data) and the engine sees the same parameters,
    context and read-only inputs. Catches an in-process path that skips
    canonicalization (unrounded magnitudes, writable shared arrays).
    Second case (review X-XF-2): an engine that writes every output into one
    reused buffer, and outputs whose DIGEST carries NOTE and unknown children.
    A delivered output keeps its data and digest after the next call (inproc
    delivers a snapshot, as the wire does), and the DIGEST children arrive in
    both transports (Rule 5.2). Catches a read-only *view* of the engine's
    still-writable array, and a DIGEST node that inproc never builds."""
    h = make_plugin(tmp_path, engine_descriptor(), config={"mtype": "f32", **extra_cfg})
    ins = inputs(5, seed=3)
    ins2 = inputs(5, seed=4)
    ctx = ExecContext(seed=12345, device_time_ns=99, request_id="r1", extra={"k": [1, 2]})
    params = {"alpha": 0.5, "mode": "x", "dims": (2, 3), "np": np.float32(1.5)}
    reps = {}
    for tr in ("wire", "inproc"):
        with EngineSession(h, transport=tr) as s:
            reps[tr] = s.call("arith.add", ins, params, ctx)
            first = reps[tr].outputs[0]
            bits0, dig0 = first.data.tobytes(), first.digest()
            again = s.call("arith.add", ins2, params, ctx).outputs[0]
            assert first.data.tobytes() == bits0, tr                 # not overwritten by the next call
            assert xf.value_digest(first) == dig0 == first.digest(), tr
            assert np.array_equal(again.data, ins2[0].data + ins2[1].data), tr
    w, i = reps["wire"], reps["inproc"]
    if extra_cfg.get("digest_extras"):
        for o in (w.outputs[0], i.outputs[0]):
            assert o.extras["digest.notes"] == ("digest note",)
            assert [u.t for u in o.extras["digest.unknown"]] == [0x7D, 0x7F]
    assert len(w.outputs) == len(i.outputs) == 1
    assert _value_signature(w.outputs[0]) == _value_signature(i.outputs[0])
    from test_xf_codec import value_diff                 # field by field, magnitudes by bit pattern
    assert value_diff(w.outputs[0], i.outputs[0]) is None, value_diff(w.outputs[0], i.outputs[0])
    eps = i.outputs[0].bound.eps
    assert np.array_equal(eps.astype(np.float32).astype(np.float64), eps)    # on the f32 grid in-process too
    assert np.array_equal(w.outputs[0].data, ins[0].data + ins[1].data)
    assert w.outputs[0].bound.eps[0] != (abs(ins[0].data[0] + ins[1].data[0]) * 2.0 ** -53)    # rounded to f32 (RU)
    assert w.usage == i.usage
    assert w.usage.detail == {"seed": 12345, "params": {"alpha": 0.5, "mode": "x", "dims": [2, 3], "np": 1.5},
                              "device_time_ns": 99, "input_writeable": False}
    assert w.outputs[0].prov.seed == (12345).to_bytes(8, "little")
    assert w.bytes_to_engine > i.bytes_to_engine and w.detail["value_bytes_to"] > 0 == i.detail["value_bytes_to"]
    assert all(r.total_ns >= r.encode_ns + r.decode_ns for r in (w, i))


@pytest.mark.parametrize("cfg,code", [({"producer": "ff" * 16}, "E_PRODUCER"),
                                      ({"op": "arith.mul"}, "E_OP"),
                                      ({"origin": "fallback-output"}, "E_ORIGIN")])
@pytest.mark.parametrize("transport", ["wire", "inproc"])
def test_engine_lying_about_provenance_is_refused(tmp_path, cfg, code, transport):
    """An engine whose output names another producer, another op, or another
    origin is refused (the coordinator never trusts PROV without checking)."""
    h = make_plugin(tmp_path, engine_descriptor(), config=cfg)
    with EngineSession(h, transport=transport) as s:
        with pytest.raises(BoundaryError) as e:
            s.call("arith.add", inputs())
    assert e.value.code == code


@pytest.mark.parametrize("transport", ["wire", "inproc"])
def test_cap_lowers_certified_to_claimed(tmp_path, transport):
    """eca.engine Rule 5.1: an ieee-rn error model with provenance 'claimed'
    caps derivation at 'claimed', whatever the engine writes; the lowering is
    recorded; re-bounding applies Rule 5.3 (EVIDENCE and the not-copy-safe
    unknown child are dropped, the copy-safe one and NOTEs kept). With a
    'measured' error model whose evidence resolves to a measurement-log record
    about this engine, or apply_cap=False, the bound stays 'certified'.
    Catches a cap read from the wrong entry or a cap that is never applied.
    (Changed for review X-XF-3: the 'measured' engines used to cite
    M-ref-impl-0001, which is in no log, and the test expected that
    self-declaration alone to lift the cap; they now cite records in a test
    log, see test_review_codec.py for the dangling-ID case.)"""
    cfg = {"evidence": ["M-ref-impl-0042"]}
    h = make_plugin(tmp_path, engine_descriptor(), config=cfg)
    with EngineSession(h, transport=transport) as s:
        r = s.call("arith.add", inputs())
    out = r.outputs[0]
    assert out.bound.derivation == "claimed" and out.bound.evidence == ()
    assert [u.t for u in out.extras["unknown"]] == [0x7F] and out.notes == ("fake",)
    assert out.bound.notes == ("bound note",)
    low = r.detail["cap"]["lowered"]
    assert r.detail["cap"]["limit"] == "claimed" and low[0]["from"] == "certified" and low[0]["to"] == "claimed"
    assert low[0]["dropped_evidence"] == ["M-ref-impl-0042"]
    assert out.digest() == xf.value_digest(out)            # content unchanged: same digest
    dm = engine_descriptor("fake-add-measured", provenance="measured")
    du = engine_descriptor("fake-add-gauss", provenance="measured", family="gaussian-noise")
    logs = evidence_log(tmp_path, dm, du)
    hm = make_plugin(tmp_path, dm, config=cfg)
    with EngineSession(hm, transport=transport, evidence_dir=logs) as s:
        r2 = s.call("arith.add", inputs())
    assert r2.outputs[0].bound.derivation == "certified" and r2.detail["cap"]["lowered"] == []
    assert r2.outputs[0].bound.evidence == ("M-ref-impl-0042",)
    with EngineSession(h, transport=transport, apply_cap=False) as s:
        assert s.call("arith.add", inputs()).outputs[0].bound.derivation == "certified"
    hu = make_plugin(tmp_path, du)
    with EngineSession(hu, transport=transport, evidence_dir=logs) as s:
        assert s.call("arith.add", inputs()).outputs[0].bound.derivation == "modelled"


def test_many_sequential_calls_keep_the_streams_valid(engine):
    """60 calls on one wire session: every result is right, and the whole
    recorded stream in each direction is one valid eca.xf session stream for
    both our decoder and the reference (HELLO, SELECT, then 120 / 60 VALUEs
    with verified DIGESTs). Catches per-call writers or readers (a second
    HELLO), lost stream state, and pending bytes leaking between calls."""
    s = EngineSession(engine, record=True)
    s.open()
    for k in range(60):
        a, b = inputs(k % 7, seed=k)
        r = s.call("arith.add", [a, b], {"k": k}, ExecContext(seed=k))
        assert np.array_equal(r.outputs[0].data, a.data + b.data)
        assert r.outputs[0].prov.inputs == (a.digest(), b.digest())
        assert r.detail["call_index"] == k + 1
    ref = formalref.xf()
    for stream, n in ((bytes(s.sent), 120), (bytes(s.received), 60)):
        for dec in (xf.decode_stream(stream), ref.decode_stream(stream)):
            known = [m for m in dec if isinstance(m["t"], str)]      # drop the one GREASE record
            assert [m["t"] for m in known[:2]] == ["HELLO", "SELECT"] and len(dec) == len(known) + 1
            assert len(known) == 2 + n and all(m["t"] == "VALUE" and "digest" in m for m in known[2:])
    assert len(s.frames_sent) == len(s.frames_received) == 60
    assert s._ep.calls == 60


@pytest.mark.parametrize("fault", ["bad_count", "bad_second"])
def test_invalid_engine_output_does_not_desync_the_session(tmp_path, fault):
    """An engine output that is not a valid value (eps count != granules) is
    refused with the eca.xf code. Nothing of that call reaches the stream,
    not even a valid output encoded before the bad one ('bad_second'), so the
    next call on the same session gets exactly its own output. Catches an
    endpoint that leaves the earlier output pending in its writer."""
    bad = make_plugin(tmp_path, engine_descriptor(), config={fault: True})
    s = EngineSession(bad, record=True)
    s.open()
    with pytest.raises(BoundaryError) as e:
        s.call("arith.add", inputs())
    assert e.value.code == "E_SHAPE"
    s._ep.handle.instance.config[fault] = False
    r = s.call("arith.add", inputs())
    assert len(r.outputs) == 1 and r.outputs[0].bound.kind == "abs"
    assert [m["t"] for m in xf.decode_stream(bytes(s.received)) if isinstance(m["t"], str)] == \
        ["HELLO", "SELECT", "VALUE"]


class _CorruptingEndpoint(EngineEndpoint):
    """Flips one DATA byte of the first input in transit (an accidental fault)."""
    def invoke(self, frame, payload):
        b = bytearray(payload)
        b[len(b) // 4] ^= 0x01
        return super().invoke(frame, bytes(b))


@pytest.mark.parametrize("digests", [True, False])
def test_corrupted_input_is_detected(engine, digests):
    """A bit flip in transit is caught: by the VALUE's DIGEST (E_DIGEST from
    the reader) or, without DIGEST records, by the envelope's input digests.
    Unkeyed: this detects accidental corruption only, not a malicious relay."""
    s = EngineSession(engine, digests=digests, endpoint_factory=_CorruptingEndpoint)
    s.open()
    a = f64_value(np.arange(64.0))
    with pytest.raises(BoundaryError) as e:
        s.call("arith.add", [a, a])
    assert e.value.code == "E_DIGEST"
    assert s._ep.calls == 0


def test_two_outputs_and_unicode_params(tmp_path):
    """Several outputs come back in order; params are JSON (tuples -> lists)
    in both transports."""
    h = make_plugin(tmp_path, engine_descriptor(), config={"n_outputs": 3})
    for tr in ("wire", "inproc"):
        with EngineSession(h, transport=tr) as s:
            r = s.call("arith.add", inputs(), {"name": "ü\U0001d518"})
        assert len(r.outputs) == 3 and r.usage.detail["params"] == {"name": "ü\U0001d518"}


# -------------------------------------------------------------- verifiers --
def _candidate(engine, ins):
    with EngineSession(engine) as s:
        return s.call("arith.add", ins).outputs[0]


@pytest.mark.parametrize("transport", ["wire", "inproc"])
def test_verifier_session_check(engine, tmp_path, transport):
    """Handshake with a verifier (descriptor has no `contracts`: the endpoint
    offers eca.verifier draft.1 + eca.xf draft.2), then check(): the
    established value has the candidate's REPR and DATA, origin
    verifier-output, producer = the verifier, and the verdict."""
    hv = make_plugin(tmp_path, verifier_descriptor(), kind="verifier")
    ins = inputs(6, seed=9)
    cand = _candidate(engine, ins)
    with VerifierSession(hv, transport=transport) as vs:
        assert vs.negotiated == {"eca.verifier": {"major": 1, "label": "draft.1"},
                                 "eca.xf": {"major": 1, "label": "draft.2"}}
        rep = vs.check("arith.add", cand, ins, extra={"z": [ins[0]], "a": []})
    est = rep.established
    assert rep.verdict == "pass" and est.prov.origin == "verifier-output" and est.prov.producer == hv.id
    assert est.digest() == cand.digest() and np.all(est.bound.eps == 0.0)
    assert est.bound.derivation == "certified" and rep.detail["method"] == "exact-recompute"
    assert rep.detail["verifier_detail"] == {"method": "exact-recompute", "extra": ["a", "z"]}
    assert vs.verifier_id == hv.id and vs.lineage == "sq0-ref-impl-test-verifier"


@pytest.mark.parametrize("cfg,code", [({"producer": "ab" * 16}, "E_PRODUCER"),
                                      ({"origin": "engine-output"}, "E_ORIGIN"),
                                      ({"alter_data": True}, "E_DIGEST"),
                                      ({"verdict": "maybe"}, "E_DOMAIN")])
def test_verifier_misbehaviour_is_refused(engine, tmp_path, cfg, code):
    """A verifier output that names another producer, is not a
    verifier-output, changes the candidate's data, or gives no valid verdict
    is refused."""
    hv = make_plugin(tmp_path, verifier_descriptor(), kind="verifier", config=cfg)
    ins = inputs()
    cand = _candidate(engine, ins)
    with VerifierSession(hv) as vs:
        with pytest.raises(BoundaryError) as e:
            vs.check("arith.add", cand, ins)
    assert e.value.code == code


def test_verifier_cap_and_unknown_check(engine, tmp_path):
    """A verifier whose check entry says 'measured' cannot deliver
    'certified': lowered and recorded. A check the descriptor does not list
    is E_OP. The verifier floor applies like the engine's."""
    hv = make_plugin(tmp_path, verifier_descriptor("fake-check-m", derivation="measured"), kind="verifier")
    ins = inputs()
    cand = _candidate(engine, ins)
    with VerifierSession(hv) as vs:
        rep = vs.check("arith.add", cand, ins)
        assert rep.established.bound.derivation == "measured"
        assert rep.detail["cap"]["lowered"][0]["from"] == "certified"
        with pytest.raises(BoundaryError) as e:
            vs.check("arith.add", cand, ins, method="residual-rigal-gaches")
        assert e.value.code == "E_OP"
    with pytest.raises(BoundaryError) as e:
        VerifierSession(hv, min_versions={"eca.verifier": 2}).open()
    assert e.value.code == "E_NO_COMMON"


def test_session_kinds_are_checked(engine, tmp_path):
    hv = make_plugin(tmp_path, verifier_descriptor(), kind="verifier")
    with pytest.raises(ValueError):
        EngineSession(hv)
    with pytest.raises(ValueError):
        VerifierSession(engine)
    with pytest.raises(ValueError):
        EngineSession(engine, transport="carrier-pigeon")


@pytest.mark.parametrize("tamper", ["transcript", "choices"])
def test_endpoint_checks_select_i_echo(engine, tamper):
    """SPEC 8.3 step 4 on the component side: a SELECT_I whose transcript or
    choices differ from the SELECT_R sent is answered with ERROR E_DOWNGRADE
    and the endpoint never opens (driven by a dishonest initiator, since the
    real coordinator always echoes)."""
    ep = EngineEndpoint(engine, transport="wire", digests=True, grease=False)
    w = xf.StreamWriter("session")
    hi = w.hello("initiator", b"\x01" * 16, [{"contract": "eca.engine", "min": 1, "versions": [{"major": 1, "label": "draft.1"}]},
                                             {"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.2"}]}])
    r = xf.StreamReader("session", role="responder")
    sel_r = r.feed(ep.on_hello(hi))[1]
    assert sel_r["t"] == "SELECT"
    sel = dict(sel_r)
    if tamper == "transcript":
        sel["transcript"] = "00" * 32
    else:
        sel["choices"] = [dict(c, label="draft.3") if c["contract"] == "eca.engine" else c for c in sel_r["choices"]]
    back = r.feed(ep.on_select(w.select(sel["transcript"], sel["choices"])))
    assert back[0]["t"] == "ERROR" and back[0]["code"] == xf.ERROR_CODES["E_DOWNGRADE"]
    assert ep.state == "failed"
    with pytest.raises(BoundaryError) as e:
        ep.invoke(b"{}", b"")
    assert e.value.code == "E_STATE"
