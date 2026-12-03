"""Generate ../vectors/record_protection.json: deterministic Profile R conformance vectors.

    python3 gen_record_vectors.py [--check]

Every key and random value is fixed and listed in the vector, so an independent
implementation can reproduce every byte without this code (E-5, E-7):

  session vectors   a script of steps per endpoint ("start", "recv" a frame,
                    "feed" bytes as they arrive, "send" a record, "key_update",
                    "mark", "end", "close", and the test hook "seal_raw") with
                    the exact frames each step must output and the events it
                    must report; negative steps come "from" the attacker;
  stored vectors    a stream and, per reader, the events it must report;
  behavioural       retry handling (SG-9) and the commit gate (SG-12);
  external          RFC 5869 A.3 (HKDF) and two Noise XX vectors (cacophony).

--check regenerates in memory and compares with the file on disk.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import record_protection as rp  # noqa: E402
import xf  # noqa: E402  (put on sys.path by record_protection)

OUT = os.path.join(HERE, "..", "vectors", "record_protection.json")

# ------------------------------------------------------------- fixtures --
IDS = {n: bytes([c]) * 16 for n, c in (("A", 0xA1), ("B", 0xB2), ("E", 0xE5), ("R1", 0xD1), ("R2", 0xD2), ("W", 0xC3))}
STATIC = {n: rp.x25519_from_seed(n.encode()) for n in ("A", "B", "E")}
PINNED = {IDS[n]: rp.x25519_pub(STATIC[n]) for n in ("A", "B", "E")}
OFF2 = [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.2"}]}]
OFF23 = [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": "draft.2"}, {"major": 1, "label": "draft.3"}]}]


def priv_hex(k):
    from cryptography.hazmat.primitives import serialization as s
    return k.private_bytes(s.Encoding.Raw, s.PrivateFormat.Raw, s.NoEncryption()).hex()


def content_records():
    """Three eca.xf records to carry: a DEFS and two VALUEs taken from the draft.2
    conformance vectors (valid file streams), plus an ERROR."""
    vec = json.load(open(os.path.join(HERE, "..", "..", "vectors", "vectors.json")))
    recs = []
    for v in vec["vectors"]:
        if v["category"] != "valid" or not v["expect"].get("ok", True):
            continue
        fr, rest = rp.read_frames(bytes.fromhex(v["hex"]))
        for t, _, _, raw in fr:
            if t == xf.T["VALUE"] and len(recs) < 2 and len(raw) < 120:
                # only values that do not reference DEFS (decodable on their own)
                try:
                    xf.decode_stream(xf.encode_stream([{"t": "HELLO", "role": "file", "nonce": "00" * 16,
                                                        "offers": OFF2}]) + raw)
                    recs.append(raw)
                except xf.XFError:
                    pass
        if len(recs) == 2:
            break
    err = xf.encode_stream([{"t": "ERROR", "code": 17, "detail": "example"}])
    big = xf.encode_stream([{"t": "ERROR", "code": 9, "detail": "x" * 150}])
    return recs + [err], big


class ListRng:
    def __init__(self):
        self.values = []
        self.src = None

    def bind(self, seed):
        self.src = rp.drbg(seed)
        return self

    def __call__(self, n):
        b = self.src(n)
        self.values.append(b.hex())
        return b


def ev_json(ev):
    """Conformance form of an event: detail strings are not compared."""
    out = []
    for e in ev:
        k = e[0]
        if k == "Abort":
            out.append(["Abort", e[1]] if e[1] != "peer-advisory" else ["Abort", "peer-advisory", e[2]])
        elif k == "Deliver":
            out.append(["Deliver", e[1], e[2].hex()])
        elif k == "Read":
            out.append(["Read", e[1], e[2].hex()])
        elif k in ("Complete", "Checkpoint", "Retry", "ReadComplete"):
            out.append([k, e[1]])
        elif k == "KeyUpdate":
            out.append(["KeyUpdate"])
        elif k == "Attempt":
            out.append(["Attempt", e[1], e[2]])
        elif k == "Accept":
            out.append(["Accept", e[1], e[2], e[3]])
        elif k in ("Running", "Context"):
            out.append([k, e[1]])
        else:
            out.append(list(e[:2]) if len(e) > 1 else [k])
    return out


class Script:
    """Drive endpoints and record a step script."""

    def __init__(self, vid, desc, guarantees, mutant=None):
        self.v = {"id": vid, "category": "session", "description": desc, "guarantees": guarantees,
                  "mutant": mutant, "endpoints": {}, "steps": []}
        self.ep, self.rngs = {}, {}

    def endpoint(self, name, role, ident, static, suites, offers, peer=None, allowed=None, max_attempts=2, chunk=None):
        rng = ListRng().bind(f"{self.v['id']}/{name}".encode())
        cfg = rp.Config(ident, static, PINNED, suites, copy.deepcopy(offers), peer=peer or b"\x00" * 16,
                        allowed=allowed, rng=rng, max_attempts=max_attempts, chunk=chunk or rp.MAX_CHUNK)
        self.ep[name], self.rngs[name] = rp.Session(cfg, role), rng
        self.v["endpoints"][name] = {"role": role, "ident": ident.hex(), "static_private": priv_hex(static),
                                     "suites": suites, "offers": offers, "peer": (peer or b"\x00" * 16).hex(),
                                     "allowed": None if allowed is None else sorted(a.hex() for a in allowed),
                                     "max_attempts": max_attempts, "chunk": chunk or rp.MAX_CHUNK}
        return self.ep[name]

    def step(self, at, op, arg=None, src=None):
        s = self.ep[at]
        if op == "start":
            out, ev = s.start()
        elif op == "recv":
            out, ev = s.recv(arg)
        elif op == "send":
            out, ev = s.send(arg)
        elif op == "feed":
            out, ev = s.feed(arg)
        elif op == "seal_raw":
            # test hook: seal an inner record the way a later rp1.x sender would (here, a control
            # record this implementation does not know); not part of the API (6.3)
            out, ev = s._seal(arg), []
        elif op in ("key_update", "mark", "end", "close"):
            out, ev = getattr(s, op)()
        else:
            raise ValueError(op)
        st = {"at": at, "op": op}
        if arg is not None:
            st["in"] = arg.hex()
        if src:
            st["from"] = src
        st["out"] = [f.hex() for f in out]
        st["events"] = ev_json(ev)
        self.v["steps"].append(st)
        return out, ev

    def finish(self, **derived):
        for n, r in self.rngs.items():
            self.v["endpoints"][n]["random"] = r.values
        for n, s in self.ep.items():
            if getattr(s, "sid", None):
                self.v["endpoints"][n]["derived"] = {"handshake_hash": s.sid.hex(), "k_i2r": s.key_i2r.hex(),
                                                     "k_r2i": s.key_r2i.hex()}
        self.v.update(derived)
        return self.v


def handshake(sc, i="I", r="R"):
    f1, _ = sc.step(i, "start")
    f2, _ = sc.step(r, "recv", f1[0])
    f3, _ = sc.step(i, "recv", f2[0])
    sc.step(r, "recv", f3[0])
    return f1[0], f2[0], f3[0]


def modify_hello_i(hs1: bytes, fn) -> bytes:
    """Rewrite HELLO_I inside a cleartext RP_HS1 (what an on-path attacker can do)."""
    t, v, body, _ = rp.one_frame(hs1)
    guess, pos = rp.dec_uv(body, 0)
    e, p1 = body[pos:pos + 32], body[pos + 32:]
    hello = xf.decode_message(p1)
    new = xf.encode_stream([fn(hello)])
    return rp.frame(t, rp.uv(guess) + e + new)


def session_vectors(C, big):
    vs = []
    A, B = IDS["A"], IDS["B"]
    # ---------------------------------------------------------------- positive --
    sc = Script("RS01", "Suite 1 (ChaChaPoly, integrity only), GREASE suite ids in both offers; I sends 3 records, "
                "a checkpoint and END; R sends 1 record and END", ["SG-1", "SG-2", "SG-3", "SG-4", "SG-5", "SG-8(d)"])
    sc.endpoint("I", "initiator", A, STATIC["A"], [1, 31, 3], OFF2, peer=B)
    sc.endpoint("R", "responder", B, STATIC["B"], [95, 1, 3], OFF2)
    handshake(sc)
    for c in C:
        f, _ = sc.step("I", "send", c)
        sc.step("R", "recv", f[0])
    f, _ = sc.step("I", "mark"); sc.step("R", "recv", f[0])
    f, _ = sc.step("I", "end"); sc.step("R", "recv", f[0])
    f, _ = sc.step("R", "send", C[2]); sc.step("I", "recv", f[0])
    f, _ = sc.step("R", "end"); sc.step("I", "recv", f[0])
    vs.append(sc.finish())

    sc = Script("RS02", "Suite 2 (ChaChaPoly, encrypted), a key update, and a record split into chunks (chunk = 64)",
                ["SG-3", "SG-4", "SG-5", "SG-13"])
    sc.endpoint("I", "initiator", A, STATIC["A"], [2, 1], OFF2, peer=B, chunk=64)
    sc.endpoint("R", "responder", B, STATIC["B"], [2, 1], OFF2)
    handshake(sc)
    f, _ = sc.step("I", "send", C[0]); [sc.step("R", "recv", x) for x in f]
    f, _ = sc.step("I", "key_update"); sc.step("R", "recv", f[0])
    f, _ = sc.step("I", "send", big); [sc.step("R", "recv", x) for x in f]
    f, _ = sc.step("I", "end"); sc.step("R", "recv", f[0])
    vs.append(sc.finish())

    sc = Script("RS03", "Suite 4 (AESGCM, encrypted), both directions", ["SG-3", "SG-4", "SG-5"])
    sc.endpoint("I", "initiator", A, STATIC["A"], [4, 2], OFF2, peer=B)
    sc.endpoint("R", "responder", B, STATIC["B"], [4], OFF2)
    handshake(sc)
    f, _ = sc.step("R", "send", C[1]); sc.step("I", "recv", f[0])
    f, _ = sc.step("I", "send", C[0]); sc.step("R", "recv", f[0])
    f, _ = sc.step("R", "end"); sc.step("I", "recv", f[0])
    f, _ = sc.step("I", "end"); sc.step("R", "recv", f[0])
    vs.append(sc.finish())

    sc = Script("RS04", "Honest retry: I guesses suite 4, R supports 1 and 2, Sel = 2; RP_RETRY, then attempt 2 "
                "with the same full offer at a fresh responder run", ["SG-8", "SG-9"])
    sc.endpoint("I", "initiator", A, STATIC["A"], [4, 2, 1], OFF2, peer=B)
    sc.endpoint("R", "responder", B, STATIC["B"], [1, 2], OFF2)
    sc.endpoint("R2", "responder", B, STATIC["B"], [1, 2], OFF2)
    f1, _ = sc.step("I", "start")
    r, _ = sc.step("R", "recv", f1[0])
    f1b, _ = sc.step("I", "recv", r[0])
    f2, _ = sc.step("R2", "recv", f1b[0])
    f3, _ = sc.step("I", "recv", f2[0])
    sc.step("R2", "recv", f3[0])
    f, _ = sc.step("I", "send", C[0]); sc.step("R2", "recv", f[0])
    vs.append(sc.finish())

    sc = Script("RS05", "Suite 3 (AESGCM, integrity only); negotiation picks eca.xf draft.3 from both offers",
                ["SG-1", "SG-2"])
    sc.endpoint("I", "initiator", A, STATIC["A"], [3], OFF23, peer=B)
    sc.endpoint("R", "responder", B, STATIC["B"], [3, 1], OFF23)
    handshake(sc)
    f, _ = sc.step("I", "send", C[0]); sc.step("R", "recv", f[0])
    vs.append(sc.finish())

    # ---------------------------------------------------------------- negative --
    def base(vid, desc, g, mut, suites=(1,), offers=OFF2):
        sc = Script(vid, desc, g, mut)
        sc.v["category"] = "session-negative"
        sc.endpoint("I", "initiator", A, STATIC["A"], list(suites), offers, peer=B)
        sc.endpoint("R", "responder", B, STATIC["B"], list(suites), offers)
        return sc

    sc = base("RN01", "Replayed record: R receives I's record 0 twice", ["SG-4"], "M4a")
    handshake(sc)
    f0, _ = sc.step("I", "send", C[0]); f1, _ = sc.step("I", "send", C[1])
    sc.step("R", "recv", f0[0]); sc.step("R", "recv", f0[0], "attacker"); sc.step("R", "recv", f1[0])
    vs.append(sc.finish())

    sc = base("RN02", "Reordered records: record 1 before record 0", ["SG-4"], "M4a")
    handshake(sc)
    f0, _ = sc.step("I", "send", C[0]); f1, _ = sc.step("I", "send", C[1])
    sc.step("R", "recv", f1[0], "attacker")
    vs.append(sc.finish())

    sc = base("RN03", "Deleted middle record: records 0 and 2 only", ["SG-4"], "M4b")
    handshake(sc)
    fs = [sc.step("I", "send", c)[0][0] for c in C]
    sc.step("R", "recv", fs[0]); sc.step("R", "recv", fs[2], "attacker")
    vs.append(sc.finish())

    sc = base("RN04", "Truncation: END dropped, then the transport closes", ["SG-5"], "M5")
    handshake(sc)
    fs = [sc.step("I", "send", c)[0][0] for c in C[:2]]
    sc.step("I", "end")
    sc.step("R", "recv", fs[0]); sc.step("R", "recv", fs[1]); sc.step("R", "close", None, "attacker")
    vs.append(sc.finish())

    sc = base("RN05", "Reflection: I's own record 0 delivered back to I", ["SG-7(a)"], "M7a")
    handshake(sc)
    f0, _ = sc.step("I", "send", C[0])
    sc.step("I", "recv", f0[0], "attacker")
    vs.append(sc.finish())

    sc = base("RN06", "Stripped offer entry: draft.3 removed from HELLO_I in transit; R selects draft.2, "
              "I refuses RP_HS2 (handshake hash differs)", ["SG-1", "SG-2(a)"], "M2a", offers=OFF23)
    f1, _ = sc.step("I", "start")
    bad = modify_hello_i(f1[0], lambda h: {**h, "offers": OFF2,
                                           "unknown": h.get("unknown", [])})
    f2, _ = sc.step("R", "recv", bad, "attacker")
    sc.step("I", "recv", f2[0])
    vs.append(sc.finish())

    sc = base("RN07", "Injected ignorable child (NOTE) in HELLO_I: R accepts it, I refuses RP_HS2", ["SG-1"], "M1a")
    f1, _ = sc.step("I", "start")
    bad = modify_hello_i(f1[0], lambda h: {**h, "notes": ["injected"]})
    f2, _ = sc.step("R", "recv", bad, "attacker")
    sc.step("I", "recv", f2[0])
    vs.append(sc.finish())

    sc = base("RN08", "Substituted suite id in RP_HS1 (1 -> 3): R answers RP_RETRY(1); I refuses a retry to its "
              "current guess. No session under 3", ["SG-8(a)", "SG-9"], "M8a", suites=(1, 3))
    f1, _ = sc.step("I", "start")
    t, v, body, _ = rp.one_frame(f1[0])
    g, pos = rp.dec_uv(body, 0)
    r, _ = sc.step("R", "recv", rp.frame(t, rp.uv(3) + body[pos:]), "attacker")
    sc.step("I", "recv", r[0])
    vs.append(sc.finish())

    sc = base("RN09", "Handshake stripping: plaintext HELLO(role=file) + VALUE sent to a session responder", ["SG-7(b)"], "M7b")
    plain = xf.encode_stream([{"t": "HELLO", "role": "file", "nonce": "00" * 16, "offers": OFF2}])
    sc.step("R", "recv", plain, "attacker"); sc.step("R", "recv", C[0], "attacker")
    vs.append(sc.finish())

    sc = Script("RN10", "Impersonation: E, with its own static key, answers as B", ["SG-1"], "M1b")
    sc.v["category"] = "session-negative"
    sc.endpoint("I", "initiator", A, STATIC["A"], [1], OFF2, peer=B)
    sc.endpoint("R", "responder", B, STATIC["E"], [1], OFF2)
    f1, _ = sc.step("I", "start"); f2, _ = sc.step("R", "recv", f1[0]); sc.step("I", "recv", f2[0], "attacker")
    vs.append(sc.finish())

    sc = base("RN11", "Tampered record: one byte of an integrity-only record changed", ["SG-3"], "M3")
    handshake(sc)
    f0, _ = sc.step("I", "send", C[0])
    b = bytearray(f0[0]); b[6] ^= 0x01
    sc.step("R", "recv", bytes(b), "attacker")
    vs.append(sc.finish())

    sc = base("RN12", "END replayed after the direction ended", ["SG-5"], None)
    handshake(sc)
    f, _ = sc.step("I", "end"); sc.step("R", "recv", f[0]); sc.step("R", "recv", f[0], "attacker")
    vs.append(sc.finish())

    sc = base("RN13", "Session replay: RP_HS1 and RP_HS3 of a completed session replayed to a fresh responder run",
              ["SG-6"], "M6a")
    sc.endpoint("R2", "responder", B, STATIC["B"], [1], OFF2)
    f1, f2, f3 = handshake(sc)
    sc.step("R2", "recv", f1, "attacker"); sc.step("R2", "recv", f3, "attacker")
    vs.append(sc.finish())

    sc = base("RN14", "Reflected handshake message: R's RP_HS2 body echoed to R as RP_HS3", ["SG-7(c)"], "M7c")
    f1, _ = sc.step("I", "start"); f2, _ = sc.step("R", "recv", f1[0])
    t, v, body, _ = rp.one_frame(f2[0])
    sc.step("R", "recv", rp.frame(rp.T["RP_HS3"], body), "attacker")
    vs.append(sc.finish())

    sc = base("RN15", "Record before the handshake completed", ["SG-12(f)"], None)
    f1, _ = sc.step("I", "start"); sc.step("R", "recv", f1[0])
    sc.step("R", "recv", rp.frame(rp.T["RP_REC"], b"\x00" * 40), "attacker")
    vs.append(sc.finish())

    sc = base("RN16", "Unauthenticated downgrade by RP_RETRY: the attacker tells I to retry with suite 1; the "
              "full offer is resent, the responder's Sel is 2, it answers RP_RETRY(2), I stops: no session under 1",
              ["SG-9", "SG-12(f)"], "M9", suites=(2, 1))
    sc.endpoint("R2", "responder", B, STATIC["B"], [2, 1], OFF2)
    f1, _ = sc.step("I", "start")
    f1b, _ = sc.step("I", "recv", rp.frame(rp.T["RP_RETRY"], rp.uv(1)), "attacker")
    r, _ = sc.step("R2", "recv", f1b[0])
    sc.step("I", "recv", r[0])
    vs.append(sc.finish())

    # ------------------------------------------- added by the review fixes (profile-record.md 17) --
    def with_rp_offer_profile(hs1: bytes, prof: int) -> bytes:
        def fn(h):
            unk = []
            for u in h.get("unknown", []):
                if int(u["t"]) == rp.T["RP_OFFER"]:
                    body = bytes.fromhex(u["body"])
                    _, pos = rp.dec_uv(body, 0)
                    u = {**u, "body": (rp.uv(prof) + body[pos:]).hex()}
                unk.append(u)
            return {**h, "unknown": unk}
        return modify_hello_i(hs1, fn)

    sc = Script("RS06", "A later rp1.x sender's unknown safe-to-ignore control record (id 75, 0x12D) is skipped: "
                "never delivered and not counted, so the END count still matches", ["SG-3", "SG-5", "D-formal-28 r1"])
    sc.endpoint("I", "initiator", A, STATIC["A"], [1], OFF2, peer=B)
    sc.endpoint("R", "responder", B, STATIC["B"], [1], OFF2)
    handshake(sc)
    f, _ = sc.step("I", "seal_raw", rp.frame(75 * 4 + 1, b"")); sc.step("R", "recv", f[0])
    f, _ = sc.step("I", "send", C[0]); sc.step("R", "recv", f[0])
    f, _ = sc.step("I", "end"); sc.step("R", "recv", f[0])
    vs.append(sc.finish())

    sc = base("RN17", "Profile identifier: HELLO_I's only RP_OFFER names profile 7, not rp1. An offer for another "
              "profile never matches, so there is no rp1 offer and the responder refuses (E_NO_COMMON); the "
              "profile is local configuration and is never taken from bytes", ["SG-8(a)", "SG-8(d)"], "MP1")
    f1, _ = sc.step("I", "start")
    sc.step("R", "recv", with_rp_offer_profile(f1[0], 7), "attacker")
    vs.append(sc.finish())

    sc = base("RN18", "Profile version rollback: RP_HS1 re-framed as version 2 is refused (E_VERSION); a forged "
              "RP_ABORT(E_VERSION) ends the initiator's attempt with no new attempt and no fallback",
              ["SG-8(a)", "SG-9", "SG-12(f)"], "MP1")
    f1, _ = sc.step("I", "start")
    t, v, body, _ = rp.one_frame(f1[0])
    sc.step("R", "recv", rp.frame(t, body, ver=2), "attacker")
    sc.step("I", "recv", rp.frame(rp.T["RP_ABORT"], rp.uv(rp.E["E_VERSION"])), "attacker")
    vs.append(sc.finish())

    sc = base("RN19", "Unauthenticated safe-to-ignore outer frame (type 0x18D) injected into an open session: "
              "refused (E_UNEXPECTED); the session fails closed", ["SG-3", "SG-12(g)"], None)
    handshake(sc)
    sc.step("R", "recv", rp.frame(99 * 4 + 1, b"attacker bytes"), "attacker")
    f, _ = sc.step("I", "send", C[0]); sc.step("R", "recv", f[0])
    vs.append(sc.finish())

    sc = base("RN20", "Pre-authentication work: an RP_HS1 header declaring a 2,200,000-byte body is refused "
              "(E_LENGTH) from the header alone, before any body byte is read", ["AP-16"], None)
    sc.step("R", "feed", rp.uv(rp.T["RP_HS1"]) + rp.uv(1) + rp.uv(2_200_000), "attacker")
    vs.append(sc.finish())

    sc = base("RN21", "An RP_REC header declaring a 65,536-byte body (over the 65,535-byte maximum) is refused "
              "from the header (E_LENGTH)", ["AP-8", "AP-16"], None)
    handshake(sc)
    sc.step("R", "feed", rp.uv(rp.T["RP_REC"]) + rp.uv(1) + rp.uv(65536), "attacker")
    vs.append(sc.finish())

    many = OFF2 + [{"contract": f"x{k:02d}", "min": 1, "versions": [{"major": 1, "label": "draft.2"}]}
                   for k in range(16)]
    sc = base("RN22", "HELLO_I with 17 OFFERs (cap 16) is refused (E_LIMIT) by a scan of its child headers, "
              "before it is decoded", ["AP-16"], None)
    f1, _ = sc.step("I", "start")
    sc.step("R", "recv", modify_hello_i(f1[0], lambda h: {**h, "offers": many}), "attacker")
    vs.append(sc.finish())

    sc = base("RN23", "A later rp1.x sender's unknown must-understand control record (id 75, 0x12C): refused at "
              "the layer (E_UNKNOWN_CRITICAL), never delivered to the eca.xf decoder", ["SG-12(b)", "D-formal-28 r2"],
              None)
    handshake(sc)
    f, _ = sc.step("I", "seal_raw", rp.frame(75 * 4, b"")); sc.step("R", "recv", f[0])
    f, _ = sc.step("I", "send", C[0]); sc.step("R", "recv", f[0])
    vs.append(sc.finish())
    return vs


# ---------------------------------------------------------------- stored --
WKEY = {1: rp.ed25519_from_seed(b"W-epoch1"), 2: rp.p256_from_seed(b"W-epoch2")}


def pub_hex(k):
    from cryptography.hazmat.primitives import serialization as s
    if hasattr(k, "curve"):
        return k.public_key().public_bytes(s.Encoding.X962, s.PublicFormat.UncompressedPoint).hex()
    return k.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw).hex()


TRUST = {(IDS["W"], 1): (1, WKEY[1].public_key()), (IDS["W"], 2): (2, WKEY[2].public_key())}
TRUST_J = [{"writer": IDS["W"].hex(), "epoch": 1, "suite": 1, "public": pub_hex(WKEY[1])},
           {"writer": IDS["W"].hex(), "epoch": 2, "suite": 2, "public": pub_hex(WKEY[2])}]


def write_stream(suite, epoch, ssid, sno, aud, recs, cp_after=()):
    w = rp.StreamWriter(suite, WKEY[epoch], IDS["W"], ssid, epoch, sno, aud)
    out = w.header()
    for i, r in enumerate(recs, 1):
        out += w.write(r)
        if i in cp_after:
            out += w.checkpoint()
    return out + w.seal()


def file_records(C):
    hello = xf.encode_stream([{"t": "HELLO", "role": "file", "nonce": "00" * 16, "offers": OFF2}])
    return [hello] + C


def stored_vectors(C):
    vs = []
    F = file_records(C)
    R1, R2 = IDS["R1"], IDS["R2"]

    def reader(ident, policy=(1, 2), state=None):
        return rp.StreamReader(ident, TRUST, list(policy), state=state)

    def vec(vid, cat, desc, g, mut, stream, readers, writer):
        rs = []
        for name, ident, policy, stateful, pre in readers:
            st = rp.ReaderState() if stateful else None
            pre_ev = [ev_json(reader(ident, policy, st).read(p)) for p in pre or []]
            rs.append({"reader": name, "ident": ident.hex(), "policy": list(policy), "stateful": stateful,
                       "preceding": [p.hex() for p in (pre or [])], "preceding_events": pre_ev,
                       "events": ev_json(reader(ident, policy, st).read(stream))})
        return {"id": vid, "category": cat, "description": desc, "guarantees": g, "mutant": mut,
                "writer": writer, "stream": stream.hex(), "readers": rs}

    ssa, ssb = b"\x5a" * 16, b"\x5b" * 16
    wA = {"suite": 1, "epoch": 1, "ssid": ssa.hex(), "stream_no": 1, "audience": [R1.hex()], "checkpoint_after": [2],
          "private": priv_hex(WKEY[1])}
    sA = write_stream(1, 1, ssa, 1, [R1], F, cp_after=(2,))
    vs.append(vec("SS01", "stored", "Ed25519 (COSE EdDSA) stream to R1: HELLO(file), 3 records, a checkpoint "
                  "after 2, the seal; R2 (not in the audience) refuses", ["SG-10(a)-(d)"], None, sA,
                  [("R1", R1, (1, 2), False, None), ("R2", R2, (1, 2), False, None)], wA))
    wB = {"suite": 2, "epoch": 2, "ssid": ssb.hex(), "stream_no": 2, "audience": sorted([R1.hex(), R2.hex()]),
          "checkpoint_after": [], "private": hex(WKEY[2].private_numbers().private_value)}
    sB = write_stream(2, 2, ssb, 2, [R1, R2], F[:2])
    vs.append(vec("SS02", "stored", "ES256 (deterministic ECDSA, RFC 6979) stream to R1 and R2, seal only",
                  ["SG-10(a)-(d)", "SG-8(b)"], None, sB,
                  [("R1", R1, (1, 2), False, None), ("R2", R2, (2,), False, None)], wB))

    fr, _ = rp.read_frames(sA)
    hdr_t, _, hdr_b, hdr_raw = fr[0]
    ctx = rp.parse_shdr(hdr_b)

    def with_hdr(**chg):
        c = {**ctx, **chg}
        return rp.frame(rp.T["RP_SHDR"], rp.shdr_body(c["suite"], c["writer"], c["ssid"], c["epoch"],
                                                      c["stream_no"], c["purpose"], c["audience"]))

    rest = sA[len(hdr_raw):]
    vs.append(vec("SN01", "stored-negative", "Audience edited in RP_SHDR to add R2", ["SG-10(d)"], "M10a",
                  with_hdr(audience=[R1, R2]) + rest, [("R2", R2, (1, 2), False, None)], wA))
    vs.append(vec("SN02", "stored-negative", "Stream id edited in RP_SHDR (splicing into another stream)",
                  ["SG-10(b)"], "M10b", with_hdr(ssid=ssb) + rest, [("R1", R1, (1, 2), False, None)], wA))
    last = fr[-1]
    kind_swapped = None
    for t, v, b, raw in fr:
        if t == rp.T["RP_SSIG"] and b[0] == 0:
            kind_swapped = sA.replace(raw, rp.frame(t, b"\x01" + b[1:]))
            trunc_at_cp = sA[:sA.index(raw) + len(raw)]
    vs.append(vec("SN03", "stored-negative", "Checkpoint presented as the seal (kind 0 -> 1)", ["SG-10(c)"], "M10c",
                  kind_swapped, [("R1", R1, (1, 2), False, None)], wA))
    vs.append(vec("SN04", "stored-negative", "Truncated after the checkpoint (seal dropped): only the checkpointed "
                  "records are released, then E_INCOMPLETE", ["SG-10(c)"], "M10c", trunc_at_cp,
                  [("R1", R1, (1, 2), False, None)], wA))
    sB_fr, _ = rp.read_frames(sB)
    moved = sA[:len(sA) - len(last[3])] + sB_fr[-1][3]
    vs.append(vec("SN05", "stored-negative", "Seal of another stream moved onto this one", ["SG-10(a)"], "M10b",
                  moved, [("R1", R1, (1, 2), False, None)], wA))
    vs.append(vec("SN06", "stored-negative", "Suite in RP_SHDR substituted (1 -> 2): the key is bound to suite 1",
                  ["SG-8(b)", "SG-8(c)"], "M8b", with_hdr(suite=2) + rest, [("R1", R1, (1, 2), False, None)], wA))
    vs.append(vec("SN07", "stored-negative", "Stream replayed to a stateful reader (at most once, SG-10(e)(i))",
                  ["SG-10(e)"], None, sA, [("R1", R1, (1, 2), True, [sA])], wA))
    sA0 = write_stream(1, 1, b"\x59" * 16, 0, [R1], F[:2])
    vs.append(vec("SN08", "stored-negative", "Older stream (stream_no 0) after a newer one (stream_no 1) to a "
                  "stateful reader (no rollback, SG-10(e)(ii))", ["SG-10(e)"], None, sA0,
                  [("R1", R1, (1, 2), True, [sA])], {**wA, "ssid": ("59" * 16), "stream_no": 0, "checkpoint_after": []}))
    tampered = bytearray(sA); idx = sA.index(F[1]) + len(F[1]) - 1; tampered[idx] ^= 0x01
    vs.append(vec("SN09", "stored-negative", "One byte of a record changed", ["SG-10(a)"], None, bytes(tampered),
                  [("R1", R1, (1, 2), False, None)], wA))
    vs.append(vec("SN10", "stored-negative", "Reader policy excludes the stream's suite", ["SG-2(b)", "SG-8(e)"], None,
                  sA, [("R1", R1, (2,), False, None)], wA))

    # ------------------------------------------- added by the review fixes (profile-record.md 17) --
    vs.append(vec("SS03", "stored", "Resumption by a stateful reader: the stream cut after its checkpoint is read "
                  "first (records 0 and 1 released), then the whole stream: only records 2 and 3 are released, "
                  "then the seal", ["SG-10(e)"], None, sA, [("R1", R1, (1, 2), True, [trunc_at_cp])], wA))
    vs.append(vec("SN11", "stored-negative", "Checkpoint prefix replayed to a stateful reader: the second reading "
                  "releases nothing (at most once over Read events, SG-10(e)(i))", ["SG-10(e)"], "MS2",
                  trunc_at_cp, [("R1", R1, (1, 2), True, [trunc_at_cp])], wA))
    ssc = b"\x5c" * 16
    sC = write_stream(1, 1, ssc, 2, [R1], F, cp_after=(2,))
    fC, _ = rp.read_frames(sC)
    cpC = [raw for t, v, b, raw in fC if t == rp.T["RP_SSIG"] and b[0] == 0][0]
    sC_prefix = sC[:sC.index(cpC) + len(cpC)]
    vs.append(vec("SN12", "stored-negative", "Rollback after a checkpoint-only read: records of stream_no 2 were "
                  "released at its checkpoint, so the older stream_no 1, complete, is refused (E_STALE, "
                  "SG-10(e)(ii))", ["SG-10(e)"], "MS2", sA, [("R1", R1, (1, 2), True, [sC_prefix])],
                  {**wA, "also_written": {"ssid": ssc.hex(), "stream_no": 2, "checkpoint_after": [2]}}))
    t, v, b, raw = sB_fr[-1]
    kind, pos = rp.dec_uv(b, 0)
    cnt, pos = rp.dec_uv(b, pos)
    r_, s_ = int.from_bytes(b[pos:pos + 32], "big"), int.from_bytes(b[pos + 32:], "big")
    high = rp.frame(t, rp.uv(kind) + rp.uv(cnt) + r_.to_bytes(32, "big") + (rp.P256_N - s_).to_bytes(32, "big"))
    vs.append(vec("SN13", "stored-negative", "ES256 signature replaced by its high-s twin (r, n - s), which ECDSA "
                  "verification accepts: refused (E_AUTH), so each stream has one valid byte string",
                  ["SG-10(a)", "A-2"], None, sB[:len(sB) - len(raw)] + high, [("R1", R1, (1, 2), False, None)], wB))
    vs.append(vec("SN14", "stored-negative", "A partial frame appended after the seal: refused (E_TRUNCATED) "
                  "before the records the seal covers are released", ["SG-10(c)", "A-2"], None,
                  sA + bytes([xf.T["VALUE"], 1, 0x7F]), [("R1", R1, (1, 2), False, None)], wA))
    return vs


# ------------------------------------------------------------ behavioural --
class GateScript:
    """Drive a CommitGate and record its steps. Streams are JSON lists, e.g. ["s1", "i2r"]."""

    def __init__(self):
        self.g, self.steps = rp.CommitGate(), []

    def deliver(self, x, ins, stream, i):
        self.g.deliver(x, ins, tuple(stream), i)
        self.steps.append({"op": "deliver", "x": x, "inputs": list(ins), "stream": stream, "i": i})

    def do(self, op, stream=None, k=None, x=None):
        if op == "refuse":
            self.g.refuse(x); self.steps.append({"op": "refuse", "x": x})
        elif op == "abort":
            self.g.abort(tuple(stream)); self.steps.append({"op": "abort", "stream": stream})
        else:
            getattr(self.g, op)(tuple(stream), k); self.steps.append({"op": op, "stream": stream, "k": k})

    def ask(self, name, deps, nc=False, needs=()):
        exp = self.g.may_commit(deps, nc, {tuple(s): k for s, k in needs})
        self.steps.append({"op": "may_commit", "name": name, "deps": sorted(deps), "needs_complete": nc,
                           "needs": [list(n) for n in needs], "expect": exp})


def gate_vectors():
    S = ["s1", "r2i"]
    a = GateScript()
    for i, (x, ins) in enumerate((("x1", ()), ("x2", ()), ("y1", ("x1",)), ("x3", ()))):
        a.deliver(x, ins, S, i)
    a.do("refuse", x="x1")
    a.ask("op1", {"x1"}); a.ask("op2", {"x2"}); a.ask("op4", {"y1"}); a.ask("op3", {"x3"}, True); a.ask("op5", {"p1"})
    a.do("complete", S, 4)
    a.ask("op3", {"x3"}, True); a.ask("op4", {"y1"})
    b01 = {"id": "B01", "category": "behavioural", "description": "Commit gate (SG-12): refused x1 blocks op1 and "
           "op4 (lineage), not op2; op3 waits for Complete of its stream; p1 (never delivered) never commits",
           "guarantees": ["SG-12(a)-(d)"], "steps": a.steps}
    S1, S2 = ["s1", "r2i"], ["s2", "r2i"]
    b = GateScript()
    b.deliver("a0", (), S1, 0)
    b.deliver("b0", (), S2, 0); b.deliver("b1", (), S2, 1)
    b.do("checkpoint", S2, 1)
    b.do("complete", S1, 1)
    b.ask("opA", {"a0"}, True)
    b.ask("opB", {"b0"}, True)                       # s1's END says nothing about s2
    b.ask("opB-cp1", {"b0"}, False, [(S2, 1)])       # the checkpoint at 1 covers b0
    b.ask("opB-cp2", {"b1"}, False, [(S2, 2)])       # but not b1
    b.do("abort", S2)                                # s2 ends without END (E_INCOMPLETE)
    b.do("complete", S2, 2)                          # a Complete after the abort changes nothing
    b.ask("opB-after", {"b1"}, True); b.ask("opB-cp1-after", {"b0"}, False, [(S2, 1)])
    b02 = {"id": "B02", "category": "behavioural", "description": "Commit gate with two sessions (SG-12(d), (e)): "
           "s1 completes and s2 is cut after a checkpoint at 1. Completeness of s1 does not satisfy an operation "
           "on s2; the checkpoint covers b0 only; after s2's abort nothing that needs its END ever commits, and "
           "the earlier checkpoint stays valid", "guarantees": ["SG-12(d)", "SG-12(e)", "SG-12(g)"],
           "steps": b.steps}
    return [b01, b02]


def external_vectors():
    import hmac as _h
    ikm = bytes([0x0B]) * 22
    o1, o2 = rp.noise_hkdf(b"", ikm, 2)
    okm = (o1 + o2)[:42]
    ext = [{"id": "X01", "source": "RFC 5869 Appendix A.3 (SHA-256, zero-length salt and info)",
            "url": "https://www.rfc-editor.org/rfc/rfc5869.txt", "ikm": ikm.hex(),
            "okm": "8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d9d201395faa4b61a96c8",
            "computed_by_noise_hkdf": okm.hex()}]
    return ext


def build():
    C, big = content_records()
    noise = json.load(open(os.path.join(HERE, "..", "vectors", "noise_xx_cacophony.json")))
    return {
        "profile": "eca.xf Profile R (rp1), record-level protection",
        "status": "proposal for eca.xf draft.3; not admitted (GUARANTEES.md section 7.5)",
        "generator": "security/ref/gen_record_vectors.py",
        "type_numbers": {k: v for k, v in rp.T.items()},
        "error_codes": {k: rp.E[k] for k in ("E_AUTH", "E_INCOMPLETE", "E_PEER", "E_STALE")},
        "session_suites": {str(k): {"noise": s.noise_name, "cipher": s.cipher, "mode": s.mode}
                           for k, s in rp.SESSION_SUITES.items()},
        "stored_suites": {str(k): {"cose_alg_name": n, "cose_alg": a} for k, (n, a) in rp.STORED_SUITES.items()},
        "pinned": {k.hex(): v.hex() for k, v in PINNED.items()},
        "stored_trust": TRUST_J,
        "conventions": {
            "randomness": "per handshake attempt each endpoint draws 32 bytes (X25519 ephemeral private key) then "
                          "16 bytes (HELLO nonce); endpoints[*].random lists them in order",
            "events": "Abort carries the error code only; detail strings are not compared",
            "steps": "an implementation passes a session vector if, fed each step in order, every step outputs "
                     "exactly 'out' and reports exactly 'events'",
        },
        "external": external_vectors() + noise["vectors"],
        "external_provenance": noise["provenance"],
        "session": session_vectors(C, big),
        "stored": stored_vectors(C),
        "behavioural": gate_vectors(),
    }


def main():
    v = build()
    text = json.dumps(v, indent=1) + "\n"
    if "--check" in sys.argv:
        old = open(OUT).read()
        print("vectors up to date" if old == text else "vectors DIFFER from the generator")
        sys.exit(0 if old == text else 1)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w").write(text)
    n = sum(len(v[k]) for k in ("session", "stored", "behavioural", "external"))
    print(f"wrote {OUT}: {n} vectors ({len(v['session'])} session, {len(v['stored'])} stored, "
          f"{len(v['behavioural'])} behavioural, {len(v['external'])} external)")


if __name__ == "__main__":
    main()
