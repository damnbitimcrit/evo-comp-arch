"""Tests for the Profile R reference implementation (record_protection.py).

    python3 -m pytest -q test_record_protection.py

The vector tests rebuild every endpoint from the explicit data in
../vectors/record_protection.json (private keys, random values in order,
offers, pinned keys), not from the generator's seeds, and replay each step.
"""
from __future__ import annotations

import json
import os
import sys

import pytest
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, x25519

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_record_vectors as gen  # noqa: E402
import record_protection as rp  # noqa: E402
import xf  # noqa: E402

VEC = json.load(open(os.path.join(HERE, "..", "vectors", "record_protection.json")))
NOISE = json.load(open(os.path.join(HERE, "..", "vectors", "noise_xx_cacophony.json")))


# ------------------------------------------------------- external checks --
@pytest.mark.parametrize("v", NOISE["vectors"], ids=lambda v: v["protocol_name"])
def test_noise_xx_cacophony(v):
    cipher = "ChaChaPoly" if "ChaChaPoly" in v["protocol_name"] else "AESGCM"
    K = lambda h: x25519.X25519PrivateKey.from_private_bytes(bytes.fromhex(h))
    i = rp.HandshakeState(v["protocol_name"], cipher, True, bytes.fromhex(v["init_prologue"]), K(v["init_static"]))
    r = rp.HandshakeState(v["protocol_name"], cipher, False, bytes.fromhex(v["resp_prologue"]), K(v["resp_static"]))
    eph = [K(v["init_ephemeral"]), K(v["resp_ephemeral"]), None]
    for n, m in enumerate(v["messages"][:3]):
        snd, rcv = (i, r) if n % 2 == 0 else (r, i)
        ct = snd.write_message(bytes.fromhex(m["payload"]), new_ephemeral=eph[n])
        assert ct.hex() == m["ciphertext"]
        assert rcv.read_message(ct).hex() == m["payload"]
    assert i.ss.h.hex() == r.ss.h.hex() == v["handshake_hash"]
    k1, k2 = i.ss.split()
    c = [rp.CipherState(cipher), rp.CipherState(cipher)]
    c[0].initialize_key(k1)
    c[1].initialize_key(k2)
    for n, m in enumerate(v["messages"][3:]):
        assert c[(n + 3) % 2].encrypt_with_ad(b"", bytes.fromhex(m["payload"])).hex() == m["ciphertext"]


def test_rfc5869_a3_via_noise_hkdf():
    x = [e for e in VEC["external"] if e["id"] == "X01"][0]
    o1, o2 = rp.noise_hkdf(b"", bytes.fromhex(x["ikm"]), 2)
    assert (o1 + o2)[:42].hex() == x["okm"]


def test_vectors_file_is_what_the_generator_produces():
    assert json.dumps(gen.build(), indent=1) + "\n" == open(gen.OUT).read()


# ----------------------------------------------------- vector replays --
class FixedRng:
    def __init__(self, values):
        self.values = [bytes.fromhex(v) for v in values]

    def __call__(self, n):
        b = self.values.pop(0)
        assert len(b) == n
        return b


def endpoint_from(e, pinned):
    static = x25519.X25519PrivateKey.from_private_bytes(bytes.fromhex(e["static_private"]))
    allowed = None if e["allowed"] is None else {bytes.fromhex(a) for a in e["allowed"]}
    cfg = rp.Config(bytes.fromhex(e["ident"]), static, pinned, e["suites"], e["offers"],
                    peer=bytes.fromhex(e["peer"]), allowed=allowed, rng=FixedRng(e["random"]),
                    max_attempts=e["max_attempts"], chunk=e["chunk"])
    return rp.Session(cfg, e["role"])


@pytest.mark.parametrize("v", VEC["session"], ids=lambda v: v["id"])
def test_session_vector(v):
    pinned = {bytes.fromhex(k): bytes.fromhex(p) for k, p in VEC["pinned"].items()}
    ep = {n: endpoint_from(e, pinned) for n, e in v["endpoints"].items()}
    for st in v["steps"]:
        s = ep[st["at"]]
        arg = bytes.fromhex(st["in"]) if "in" in st else None
        op = st["op"]
        out, ev = s.start() if op == "start" else s.recv(arg) if op == "recv" else \
            s.send(arg) if op == "send" else s.feed(arg) if op == "feed" else \
            (s._seal(arg), []) if op == "seal_raw" else getattr(s, op)()
        assert [f.hex() for f in out] == st["out"], st
        assert gen.ev_json(ev) == st["events"], st
    for n, e in v["endpoints"].items():
        if "derived" in e:
            assert ep[n].sid.hex() == e["derived"]["handshake_hash"]


def test_negative_session_vectors_never_deliver_after_refusal():
    for v in VEC["session"]:
        if v["category"] != "session-negative":
            continue
        refused = set()
        for st in v["steps"]:
            if st["at"] in refused:
                assert not any(e[0] in ("Deliver", "Complete", "Accept") for e in st["events"]), v["id"]
            if any(e[0] == "Abort" for e in st["events"]):
                refused.add(st["at"])
        assert refused, v["id"]


def reader_from(r):
    trust = {}
    for t in VEC["stored_trust"]:
        pub = bytes.fromhex(t["public"])
        key = ed25519.Ed25519PublicKey.from_public_bytes(pub) if t["suite"] == 1 else \
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub)
        trust[(bytes.fromhex(t["writer"]), t["epoch"])] = (t["suite"], key)
    return lambda state: rp.StreamReader(bytes.fromhex(r["ident"]), trust, r["policy"], state=state)


@pytest.mark.parametrize("v", VEC["stored"], ids=lambda v: v["id"])
def test_stored_vector(v):
    for r in v["readers"]:
        mk = reader_from(r)
        st = rp.ReaderState() if r["stateful"] else None
        for p, pev in zip(r["preceding"], r["preceding_events"]):
            assert gen.ev_json(mk(st).read(bytes.fromhex(p))) == pev
        assert gen.ev_json(mk(st).read(bytes.fromhex(v["stream"]))) == r["events"]


@pytest.mark.parametrize("v", VEC["behavioural"], ids=lambda v: v["id"])
def test_commit_gate_vector(v):
    g = rp.CommitGate()
    for st in v["steps"]:
        op = st["op"]
        if op == "deliver":
            g.deliver(st["x"], st["inputs"], tuple(st["stream"]), st["i"])
        elif op == "refuse":
            g.refuse(st["x"])
        elif op == "abort":
            g.abort(tuple(st["stream"]))
        elif op in ("checkpoint", "complete"):
            getattr(g, op)(tuple(st["stream"]), st["k"])
        else:
            needs = {tuple(s): k for s, k in st["needs"]}
            assert g.may_commit(set(st["deps"]), st["needs_complete"], needs) == st["expect"], st


# --------------------------------------------------------------- units --
A, B, E = gen.IDS["A"], gen.IDS["B"], gen.IDS["E"]


def pair(si=(1,), sr=(1,), offers=gen.OFF2, seed=b"t", allowed=None, chunk=rp.MAX_CHUNK):
    ci = rp.Config(A, gen.STATIC["A"], gen.PINNED, list(si), offers, peer=B, rng=rp.drbg(seed + b"I"), chunk=chunk)
    cr = rp.Config(B, gen.STATIC["B"], gen.PINNED, list(sr), offers, rng=rp.drbg(seed + b"R"), allowed=allowed)
    return rp.Session(ci, "initiator"), rp.Session(cr, "responder")


def run_hs(i, r):
    f1, _ = i.start()
    f2, _ = r.recv(f1[0])
    f3, e3 = i.recv(f2[0])
    _, e4 = r.recv(f3[0])
    return e3, e4


def test_both_sides_agree_and_keys_are_separated():
    i, r = pair()
    e3, e4 = run_hs(i, r)
    assert e3[0][0] == e4[0][0] == "Accept"
    assert e3[0][2] == e4[0][2] and e3[0][3] == e4[0][3]          # same Pi, same sid
    assert i.key_i2r == r.key_i2r and i.key_r2i == r.key_r2i
    assert i.key_i2r != i.key_r2i                                  # per-direction keys (SG-7)
    i2, r2 = pair(seed=b"other")
    run_hs(i2, r2)
    assert i2.sid != i.sid and i2.key_i2r != i.key_i2r            # per-session keys (SG-6)


def test_decoder_sees_a_valid_eca_xf_session_stream():
    """The inner stream the eca.xf decoder sees: HELLO_I, SELECT_I, then the delivered records."""
    C, _ = gen.content_records()
    i, r = pair()
    f1, _ = i.start()
    f2, _ = r.recv(f1[0])
    f3, _ = i.recv(f2[0])
    r.recv(f3[0])
    delivered = []
    for c in C:
        out, _ = i.send(c)
        for f in out:
            delivered += [e[2] for e in r.recv(f)[1] if e[0] == "Deliver"]
    select_i = xf.encode_stream([{"t": "SELECT", "transcript": r.select_r["transcript"],
                                  "choices": [{k: c[k] for k in ("contract", "major", "label")}
                                              for c in r.select_r["choices"]]}])
    msgs = xf.decode_stream(r.hello_i_raw + select_i + b"".join(delivered))
    assert [m.get("t") for m in msgs][:2] == ["HELLO", "SELECT"] and len(msgs) == 2 + len(C)


def test_integrity_mode_is_cleartext_and_encrypted_mode_is_not():
    C, _ = gen.content_records()
    for suite, visible in ((1, True), (2, False), (3, True), (4, False)):
        i, r = pair((suite,), (suite,))
        run_hs(i, r)
        f, _ = i.send(C[0])
        assert (C[0] in f[0]) == visible
        assert r.recv(f[0])[1] == [("Deliver", 0, C[0])]


def test_unknown_and_grease_suites_never_match():
    assert rp.sel_suite([31, 77, 2], [2, 31, 77]) == 2
    assert rp.sel_suite([31, 95], [31, 95]) is None


def test_send_before_accept_is_refused():
    i, _ = pair()
    with pytest.raises(rp.RPError):
        i.send(gen.content_records()[0][0])


def test_responder_policy_refuses_initiator():
    i, r = pair(allowed={E})
    f1, _ = i.start()
    f2, _ = r.recv(f1[0])
    f3, _ = i.recv(f2[0])
    assert r.recv(f3[0])[1][0][:2] == ("Abort", "E_PEER")


def test_too_many_offered_suites():
    with pytest.raises(rp.RPError) as ex:
        rp.parse_rp_offer(rp.rp_offer_body(list(range(1, 18)), A, B))
    assert ex.value.code == "E_LIMIT"


def test_unknown_frames_are_refused_in_session_mode():
    # no safe-to-ignore outer frames in session mode (SG-3): odd and even unknown types refused
    _, r = pair()
    assert r.recv(rp.frame(99 * 4 + 1, b"x"))[1][0][:2] == ("Abort", "E_UNEXPECTED")
    _, r = pair()
    assert r.recv(rp.frame(99 * 4, b"x"))[1][0][:2] == ("Abort", "E_UNKNOWN_CRITICAL")
    i, r = pair()
    run_hs(i, r)
    assert r.recv(rp.frame(99 * 4 + 1, b"x"))[1][0][:2] == ("Abort", "E_UNEXPECTED") and r.state == "failed"


def test_retry_limit():
    i, _ = pair((2, 1), (2, 1))
    i.start()
    out, ev = i.recv(rp.frame(rp.T["RP_RETRY"], rp.uv(1)))
    assert ev == [("Attempt", 2, 1)]
    out, ev = i.recv(rp.frame(rp.T["RP_RETRY"], rp.uv(2)))
    assert ev[0][:2] == ("Abort", "E_NO_COMMON") and out == []


def test_aesgcm_sender_rekeys_before_the_usage_limit(monkeypatch):
    monkeypatch.setattr(rp, "AESGCM_RECORDS_PER_KEY", 3)
    C, _ = gen.content_records()
    i, r = pair((4,), (4,))
    run_hs(i, r)
    kinds, per_key, n = [], [], 0
    frames = [f for c in C * 3 for f in i.send(c)[0]] + i.mark()[0] + i.end()[0]
    for f in frames:
        ev = [e[0] for e in r.recv(f)[1]]
        kinds += ev
        n += 1
        if "KeyUpdate" in ev:          # the RP_KU frame is the last one under the old key
            per_key.append(n)
            n = 0
    per_key.append(n)
    assert kinds.count("KeyUpdate") >= 2 and kinds.count("Deliver") == 3 * len(C)
    assert kinds[-1] == "Complete"
    assert max(per_key) <= 3, per_key  # no key protects more frames than the limit
    assert len(frames) - kinds.count("KeyUpdate") == 3 * len(C) + 2
    assert kinds.count("KeyUpdate") <= (3 * len(C) + 2) // 2         # no RP_KU before a key is used up


def test_mark_and_end_counts():
    C, _ = gen.content_records()
    i, r = pair()
    run_hs(i, r)
    r.recv(i.send(C[0])[0][0])
    assert r.recv(i.mark()[0][0])[1] == [("Checkpoint", 1)]
    assert r.recv(i.end()[0][0])[1] == [("Complete", 1)]


def test_commit_gate_rule():
    S = ("s", "r2i")
    g = rp.CommitGate()
    g.deliver("x1", (), S, 0)
    g.deliver("y1", ["x1"], S, 1)
    g.deliver("x2", (), S, 2)
    g.refuse("x1")
    assert not g.may_commit({"y1"})            # lineage closure (SG-12(b))
    assert g.may_commit({"x2"})                # only dependents stop (SG-12(c), D-formal-32)
    assert not g.may_commit({"x2"}, True)      # completeness-dependent (SG-12(d))
    g.complete(S, 3)
    assert g.may_commit({"x2"}, True)
    assert not g.may_commit({"never"})         # authenticated inputs only (SG-12(a))


def test_commit_gate_is_per_stream_and_honours_abort():
    """Review finding P6: completeness of one stream never satisfies another."""
    g = rp.CommitGate()
    g.deliver(("s1", 0), (), ("s1", "r2i"), 0)
    g.deliver(("s2", 0), (), ("s2", "r2i"), 0)
    g.complete(("s1", "r2i"), 1)
    assert not g.may_commit({("s2", 0)}, needs_complete=True)
    g.deliver("loose")                         # no stream known: never completeness-committable
    assert not g.may_commit({"loose"}, needs_complete=True) and g.may_commit({"loose"})
    g.checkpoint(("s2", "r2i"), 1)
    assert g.may_commit({("s2", 0)}, needs={("s2", "r2i"): 1})
    assert not g.may_commit({("s2", 0)}, needs={("s2", "r2i"): 2})
    g.abort(("s2", "r2i"))
    g.complete(("s2", "r2i"), 1)               # ignored after the abort
    assert not g.may_commit({("s2", 0)}, needs_complete=True)


def test_commit_gate_feed_from_session_events():
    C, _ = gen.content_records()
    i, r = pair()
    run_hs(i, r)
    S = (r.sid.hex(), "i2r")
    g = rp.CommitGate()
    for c in C[:2]:
        g.feed(S, r.recv(i.send(c)[0][0])[1])
    g.feed(S, r.close()[1])                    # transport close, no END: Abort(E_INCOMPLETE)
    assert g.may_commit({(S, 0), (S, 1)}) and not g.may_commit({(S, 0)}, needs_complete=True)


def test_frame_caps_are_checked_on_the_header():
    """Review findings P4 and P5: refusal before the body is read."""
    _, r = pair()
    hdr = rp.uv(rp.T["RP_HS1"]) + rp.uv(1) + rp.uv(10 + rp.MAX_HS_MSG + 1)
    out, ev = r.feed(hdr[:2])
    assert ev == [] and r.state == "idle"      # header not complete yet
    out, ev = r.feed(hdr[2:])
    assert ev[0][:2] == ("Abort", "E_LENGTH") and r.inbuf == b""
    i, r = pair()
    run_hs(i, r)
    assert r.feed(rp.uv(rp.T["RP_REC"]) + rp.uv(1) + rp.uv(rp.MAX_REC + 1))[1][0][:2] == ("Abort", "E_LENGTH")
    with pytest.raises(rp.RPError) as ex:
        pair(chunk=rp.MAX_CHUNK + 1)
    assert ex.value.code == "E_LIMIT"


def test_feed_reassembles_frames_split_anywhere():
    C, _ = gen.content_records()
    i, r = pair()
    f1, _ = i.start()
    out, ev = [], []
    for b in [f1[0][k:k + 5] for k in range(0, len(f1[0]), 5)]:
        o, e = r.feed(b)
        out += o; ev += e
    assert [e[0] for e in ev] == ["Running"] and len(out) == 1
    f3, _ = i.recv(out[0])
    _, e = r.feed(f3[0])
    assert e[0][0] == "Accept"
    data = b"".join(i.send(c)[0][0] for c in C)
    _, e = r.feed(data)
    assert [x[0] for x in e] == ["Deliver"] * len(C)


def test_hello_caps_before_decoding():
    big = gen.OFF2 + [{"contract": f"x{k:02d}", "min": 1, "versions": [{"major": 1, "label": "draft.2"}]}
                      for k in range(16)]
    i = rp.Session(rp.Config(A, gen.STATIC["A"], gen.PINNED, [1], big, peer=B, rng=rp.drbg(b"c")), "initiator")
    f1, _ = i.start()
    _, r = pair()
    assert r.recv(f1[0])[1][0][:2] == ("Abort", "E_LIMIT")
    vers = [{"major": 1, "label": f"draft.{k}"} for k in range(1, 66)]
    i = rp.Session(rp.Config(A, gen.STATIC["A"], gen.PINNED, [1], [{"contract": "eca.xf", "min": 1, "versions": vers}],
                             peer=B, rng=rp.drbg(b"v")), "initiator")
    _, r = pair()
    assert r.recv(i.start()[0][0])[1][0][:2] == ("Abort", "E_LIMIT")


def test_profile_identifier_is_checked_and_other_profiles_never_match():
    """Review finding P1: RP_OFFER.profile = 7 is not an rp1 offer."""
    hello = {"t": "HELLO", "role": "initiator", "nonce": "00" * 16, "offers": gen.OFF2,
             "unknown": [{"t": rp.T["RP_OFFER"], "v": 1, "body": (rp.uv(7) + rp.rp_offer_body([1], A, B)[1:]).hex()}]}
    with pytest.raises(rp.RPError) as ex:
        rp.hello_rp(xf.decode_message(xf.encode_stream([hello])))
    assert ex.value.code == "E_NO_COMMON"
    # an rp1 offer next to an offer for another profile: the other one is skipped
    hello["unknown"].append({"t": rp.T["RP_OFFER"], "v": 1, "body": rp.rp_offer_body([1, 2], A, B).hex()})
    hello["unknown"].sort(key=lambda u: bytes.fromhex(u["body"]))
    assert rp.hello_rp(xf.decode_message(xf.encode_stream([hello])))["suites"] == [1, 2]


def test_pin_map_must_be_injective():
    """Review finding P8: one static key pinned for two engine ids is a configuration error."""
    pinned = dict(gen.PINNED)
    pinned[b"\x77" * 16] = gen.PINNED[A]
    with pytest.raises(rp.RPError) as ex:
        rp.Config(A, gen.STATIC["A"], pinned, [1], gen.OFF2, peer=B)
    assert ex.value.code == "E_PEER"


def test_initiator_checks_that_hello_r_names_it(monkeypatch):
    i, r = pair()
    f1, _ = i.start()
    orig = rp.make_hello
    monkeypatch.setattr(rp, "make_hello", lambda role, n, o, s, snd, peer: orig(role, n, o, s, snd, E))
    f2, _ = r.recv(f1[0])
    assert i.recv(f2[0])[1][0][:2] == ("Abort", "E_PEER")


def test_select_i_must_be_byte_identical_to_select_r():
    i, r = pair()
    f1, _ = i.start()
    f2, _ = r.recv(f1[0])
    orig = i.hs.write_message
    sel = xf.decode_message(r.select_r_raw)
    with_note = xf.encode_stream([{**sel, "notes": ["extra ignorable child"]}])
    i.hs.write_message = lambda payload: orig(with_note)
    f3, _ = i.recv(f2[0])
    assert r.recv(f3[0])[1][0][:2] == ("Abort", "E_DOWNGRADE")


def test_unknown_inner_control_records():
    """Review finding P10: never delivered, never counted."""
    C, _ = gen.content_records()
    for t, want in ((75 * 4, ("Abort", "E_UNKNOWN_CRITICAL")), (75 * 4 + 1, None)):
        i, r = pair()
        run_hs(i, r)
        ev = r.recv(i._seal(rp.frame(t, b""))[0])[1]
        assert (ev[0][:2] if ev else None) == want
        if want is None:
            r.recv(i.send(C[0])[0][0])
            assert r.recv(i.end()[0][0])[1] == [("Complete", 1)]
    with pytest.raises(rp.RPError):
        i.send(rp.frame(80 * 4 + 1, b""))      # the reserved range is never content


def test_stateful_reader_counts_released_records():
    """Review finding P3: at most once and no rollback over Read events, with resumption."""
    F = gen.file_records(gen.content_records()[0])
    s1 = gen.write_stream(1, 1, b"\x01" * 16, 1, [gen.IDS["R1"]], F, cp_after=(2,))
    s2 = gen.write_stream(1, 1, b"\x02" * 16, 2, [gen.IDS["R1"]], F, cp_after=(2,))
    cut = lambda s: s[:s.index([raw for t, v, b, raw in rp.read_frames(s)[0] if t == rp.T["RP_SSIG"]][0])
                      + len([raw for t, v, b, raw in rp.read_frames(s)[0] if t == rp.T["RP_SSIG"]][0])]
    st = rp.ReaderState()
    rd = rp.StreamReader(gen.IDS["R1"], gen.TRUST, [1], state=st)
    reads = lambda ev: [e[1] for e in ev if e[0] == "Read"]
    assert reads(rd.read(cut(s1))) == [0, 1]
    assert reads(rd.read(cut(s1))) == []                     # the prefix again: nothing released
    ev = rd.read(s1)
    assert reads(ev) == [2, 3] and ev[-1][0] == "ReadComplete"
    assert rd.read(s1)[-1][:2] == ("Abort", "E_STALE")
    st2 = rp.ReaderState()
    rd2 = rp.StreamReader(gen.IDS["R1"], gen.TRUST, [1], state=st2)
    assert reads(rd2.read(cut(s2))) == [0, 1]
    assert rd2.read(s1)[-1][:2] == ("Abort", "E_STALE")    # rollback refused


def test_stored_stream_bytes_are_unique():
    """Review finding P7: no high-s twin, no trailing bytes."""
    F = gen.file_records([])
    w = rp.StreamWriter(2, gen.WKEY[2], gen.IDS["W"], b"\x03" * 16, 2, 1, [gen.IDS["R1"]])
    s = w.header() + w.write(F[0]) + w.seal()
    t, v, b, raw = rp.read_frames(s)[0][-1]
    sig = b[-64:]
    assert int.from_bytes(sig[32:], "big") <= rp.P256_N // 2
    twin = s[:-64] + sig[:32] + (rp.P256_N - int.from_bytes(sig[32:], "big")).to_bytes(32, "big")
    rd = rp.StreamReader(gen.IDS["R1"], gen.TRUST, [2])
    assert [e[0] for e in rd.read(s)] == ["Context", "Read", "ReadComplete"]
    assert rd.read(twin)[-1][:2] == ("Abort", "E_AUTH")
    assert rd.read(s + b"\x0c")[-1][:2] == ("Abort", "E_TRUNCATED")
    assert rd.read(s + F[0])[-1][:2] == ("Abort", "E_UNEXPECTED")
    assert [e[0] for e in rd.read(s + F[0])] == ["Context", "Abort"]       # nothing released


def test_stored_writer_refuses_after_seal_and_reader_needs_seal():
    w = rp.StreamWriter(1, gen.WKEY[1], gen.IDS["W"], b"\x01" * 16, 1, 1, [gen.IDS["R1"]])
    hello = gen.file_records([])[0]
    s = w.header() + w.write(hello) + w.seal()
    with pytest.raises(rp.RPError):
        w.write(hello)
    rd = rp.StreamReader(gen.IDS["R1"], gen.TRUST, [1])
    assert [e[0] for e in rd.read(s)] == ["Context", "Read", "ReadComplete"]
    assert rd.read(s[:-len(rp.read_frames(s)[0][-1][3])])[-1][:2] == ("Abort", "E_INCOMPLETE")
