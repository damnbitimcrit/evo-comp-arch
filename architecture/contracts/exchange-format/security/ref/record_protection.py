"""Reference implementation of eca.xf Profile R ("rp1"): record-level protection.

Status: PROPOSAL for eca.xf draft.3 (see ../profile-record.md). Not normative,
not admitted: no guarantee is mitigated until E-7 (independent verification)
has been done (GUARANTEES.md section 7).

What it implements (profile-record.md section numbers in brackets):
  - Noise XX (Noise Protocol Framework rev. 34, sections 4, 5, 7.5, 11.3, 12)
    with the 25519 DH, ChaChaPoly or AESGCM, and SHA256 functions [3];
  - the session handshake: RP_HS1/RP_HS2/RP_HS3 carrying the complete eca.xf
    negotiation (HELLO_I; HELLO_R .. SELECT_R; SELECT_I) as Noise payloads,
    the suite guess and the stateless RP_RETRY [4, 5];
  - the record layer: per-direction keys, RP_REC frames with an implicit
    sequence number, integrity-only (AEAD with empty plaintext) or encrypted
    records, inner control records RP_END, RP_KU, RP_MARK [6];
  - the stored-stream mode: RP_SHDR context header, running hash, COSE_Sign1
    (detached payload) checkpoints and seal in RP_SSIG [7];
  - CommitGate: the SG-12 commit rule over the layer's events, per stream [6.6];
  - header-level frame caps and a streaming feed() for bounded pre-authentication work [3.4].

Dependencies: the 'cryptography' package and the eca.xf reference codec
(../../ref/xf.py), which is imported read-only and not modified.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import sys
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, x25519
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDFExpand

_XF_REF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ref")
if _XF_REF not in sys.path:
    sys.path.insert(0, _XF_REF)
import xf  # noqa: E402  (eca.xf draft.2 reference codec)

PROFILE_ID = 1  # "rp1"

# ------------------------------------------------------------ registry --
# Proposed type numbers (type = id*4 + flags; draft.3 synthesis assigns final ids).
T = dict(
    RP_REC=30 * 4,        # 0x78  frame, must-understand, blob
    RP_HS1=64 * 4,        # 0x100 frame
    RP_HS2=65 * 4,        # 0x104 frame
    RP_HS3=66 * 4,        # 0x108 frame
    RP_RETRY=67 * 4,      # 0x10C frame (unauthenticated, advisory)
    RP_ABORT=68 * 4,      # 0x110 frame (unauthenticated, advisory)
    RP_SHDR=69 * 4,       # 0x114 frame (stored-stream header)
    RP_SSIG=70 * 4,       # 0x118 frame (stored-stream checkpoint or seal)
    RP_END=71 * 4,        # 0x11C inner control record
    RP_KU=72 * 4,         # 0x120 inner control record
    RP_MARK=73 * 4,       # 0x124 inner control record
    RP_OFFER=74 * 4 + 1,  # 0x129 HELLO child, safe-to-ignore, not copy-safe
)
NAME = {v: k for k, v in T.items()}
CONTROL = {T["RP_END"], T["RP_KU"], T["RP_MARK"]}

# Proposed error codes 20-23 (draft.3 assigns); others are eca.xf draft.2 codes.
E = dict(xf.ERROR_CODES)
E.update(E_AUTH=20, E_INCOMPLETE=21, E_PEER=22, E_STALE=23)


class RPError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


@dataclass(frozen=True)
class Suite:
    sid: int
    noise_name: str
    cipher: str      # "ChaChaPoly" or "AESGCM"
    mode: str        # "auth" (integrity only) or "enc"


SESSION_SUITES = {
    1: Suite(1, "Noise_XX_25519_ChaChaPoly_SHA256", "ChaChaPoly", "auth"),
    2: Suite(2, "Noise_XX_25519_ChaChaPoly_SHA256", "ChaChaPoly", "enc"),
    3: Suite(3, "Noise_XX_25519_AESGCM_SHA256", "AESGCM", "auth"),
    4: Suite(4, "Noise_XX_25519_AESGCM_SHA256", "AESGCM", "enc"),
}
STORED_SUITES = {1: ("EdDSA", -8), 2: ("ES256", -7)}   # COSE algorithm values (RFC 9053)
PURPOSE_STORED, PURPOSE_RECORDING = 1, 2                 # RP_SHDR purpose (profile-record.md 7.1)


def is_grease(sid: int) -> bool:
    return sid % 64 == 31


MAX_OFFER_SUITES = 16
MAX_HS_MSG = 65535                 # Noise rev. 34 section 3
MAX_REC = 65535                    # RP_REC body (AEAD output), profile-record.md 3.1
MAX_CHUNK = MAX_REC - 16           # AEAD output of one RP_REC stays <= 65535 bytes
AESGCM_RECORDS_PER_KEY = 1 << 22   # sender rekeys before this (profile-record.md 6.4)
NONCE_MAX = (1 << 64) - 1          # reserved by Noise; never used for a record
P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551

# Session-mode frame body caps, checked on the frame header before the body is read
# (profile-record.md 3.4, AP-16). RP_HS1 carries a uvarint suite (at most 10 bytes)
# before its Noise message.
MAX_FRAME = {
    T["RP_HS1"]: 10 + MAX_HS_MSG,
    T["RP_HS2"]: MAX_HS_MSG,
    T["RP_HS3"]: MAX_HS_MSG,
    T["RP_REC"]: MAX_REC,
    T["RP_RETRY"]: 10,
    T["RP_ABORT"]: 10,
}
MAX_HEADER = 30                    # three uvarints of at most 10 bytes each
# Caps on a HELLO inside a handshake payload, checked by a scan of the child headers
# before the HELLO is decoded (profile-record.md 4.2, AP-16).
MAX_HELLO_CHILDREN = 64
MAX_HELLO_OFFERS = 16
MAX_OFFER_VERSIONS = 64
# Ids 64..90 are reserved for Profile R: its outer frames, RP_OFFER, and inner control
# records (profile-record.md 3.1, 6.3). An inner record in this range that the receiver does
# not know is refused (must-understand) or skipped (safe-to-ignore), never delivered.
RP_IDS = range(64, 91)


def is_rp_type(t: int) -> bool:
    return (t >> 2) in RP_IDS

PROLOGUE = b"eca.xf/rp1 session"
LABEL_I2R = b"eca.xf/rp1 record i2r"
LABEL_R2I = b"eca.xf/rp1 record r2i"
LABEL_TAU = b"eca.xf/rp1 tau"
LABEL_H0 = b"eca.xf/rp1 stored h0"
LABEL_SSIG = b"eca.xf/rp1 stored"


# ------------------------------------------------------ TLV primitives --
def frame(t: int, body: bytes, ver: int = 1) -> bytes:
    return xf.enc_record(t, ver, body)


def read_frames(buf: bytes):
    """Split a byte string into complete records [(type, version, body, raw)]; trailing
    partial bytes are returned separately (a stream may stop at any point)."""
    out, pos = [], 0
    while pos < len(buf):
        try:
            t, v, bs, be, start = xf.read_header(memoryview(buf), pos, len(buf))
        except xf.XFError as e:
            if e.code == "E_TRUNCATED":
                return out, buf[pos:]
            raise RPError(e.code, "frame header")
        out.append((t, v, bytes(buf[bs:be]), bytes(buf[start:be])))
        pos = be
    return out, b""


def one_frame(raw: bytes):
    fr, rest = read_frames(raw)
    if len(fr) != 1 or rest:
        raise RPError("E_LENGTH", "exactly one frame expected")
    return fr[0]


def uv(n: int) -> bytes:
    return xf.enc_uv(n)


def dec_uv(b: bytes, pos: int) -> tuple[int, int]:
    try:
        return xf.dec_uv(memoryview(b), pos, len(b))
    except xf.XFError as e:
        raise RPError(e.code, "uvarint")


def peek_header(buf: bytes):
    """Parse a frame header (type, version, body length) from the start of buf without
    needing the body. Returns (t, v, n, header_length), or None while the header is still
    incomplete. A malformed header raises."""
    mv = memoryview(buf)
    try:
        t, pos = xf.dec_uv(mv, 0, len(buf))
        v, pos = xf.dec_uv(mv, pos, len(buf))
        n, pos = xf.dec_uv(mv, pos, len(buf))
    except xf.XFError as e:
        if e.code == "E_TRUNCATED" and len(buf) < MAX_HEADER:
            return None
        raise RPError(e.code, "frame header")
    return t, v, n, pos


def check_hello_caps(body: bytes) -> None:
    """Scan a HELLO body's child headers, without decoding any child, and refuse a HELLO
    with more than MAX_HELLO_CHILDREN children, more than MAX_HELLO_OFFERS OFFERs, or an
    OFFER announcing more than MAX_OFFER_VERSIONS versions (E_LIMIT). The work is at most
    MAX_HELLO_CHILDREN + 1 header reads (profile-record.md 4.2, AP-16)."""
    mv, end = memoryview(body), len(body)
    try:
        _, pos = xf.dec_uv(mv, 0, end)                  # role
        pos += 16                                       # nonce
        children = offers = 0
        while pos < end:
            t, v, bs, be, _ = xf.read_header(mv, pos, end)
            children += 1
            if children > MAX_HELLO_CHILDREN:
                raise RPError("E_LIMIT", "HELLO children")
            if t == xf.T["OFFER"]:
                offers += 1
                if offers > MAX_HELLO_OFFERS:
                    raise RPError("E_LIMIT", "OFFERs in HELLO")
                ln, p = xf.dec_uv(mv, bs, be)           # contract name length, then the name
                _, p = xf.dec_uv(mv, p + ln, be)        # min
                nv, _ = xf.dec_uv(mv, p, be)            # number of versions
                if nv > MAX_OFFER_VERSIONS:
                    raise RPError("E_LIMIT", "versions in OFFER")
            pos = be
    except xf.XFError as e:
        raise RPError(e.code, "HELLO")


# ============================================================== Noise ==
def _hmac(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.sha256).digest()


def noise_hkdf(ck: bytes, ikm: bytes, n: int):
    """Noise rev. 34 section 4.3 (= RFC 5869 HKDF, salt = ck, empty info)."""
    tk = _hmac(ck, ikm)
    o1 = _hmac(tk, b"\x01")
    o2 = _hmac(tk, o1 + b"\x02")
    if n == 2:
        return o1, o2
    return o1, o2, _hmac(tk, o2 + b"\x03")


def _nonce(cipher: str, n: int) -> bytes:
    # Noise rev. 34 sections 12.3 (little-endian) and 12.4 (big-endian)
    return b"\x00" * 4 + (n.to_bytes(8, "little") if cipher == "ChaChaPoly" else n.to_bytes(8, "big"))


def aead_encrypt(cipher: str, k: bytes, n: int, ad: bytes, pt: bytes) -> bytes:
    a = ChaCha20Poly1305(k) if cipher == "ChaChaPoly" else AESGCM(k)
    return a.encrypt(_nonce(cipher, n), pt, ad)


def aead_decrypt(cipher: str, k: bytes, n: int, ad: bytes, ct: bytes) -> bytes:
    a = ChaCha20Poly1305(k) if cipher == "ChaChaPoly" else AESGCM(k)
    try:
        return a.decrypt(_nonce(cipher, n), ct, ad)
    except InvalidTag:
        raise RPError("E_AUTH", "AEAD")


def rekey(cipher: str, k: bytes) -> bytes:
    """Noise rev. 34 section 4.2 default REKEY: first 32 bytes of ENCRYPT(k, maxnonce, zerolen, zeros)."""
    return aead_encrypt(cipher, k, NONCE_MAX, b"", b"\x00" * 32)[:32]


class CipherState:
    def __init__(self, cipher: str):
        self.cipher, self.k, self.n = cipher, None, 0

    def initialize_key(self, k):
        self.k, self.n = k, 0

    def has_key(self):
        return self.k is not None

    def encrypt_with_ad(self, ad: bytes, pt: bytes) -> bytes:
        if self.k is None:
            return pt
        if self.n >= NONCE_MAX:
            raise RPError("E_LIMIT", "nonce exhausted")
        ct = aead_encrypt(self.cipher, self.k, self.n, ad, pt)
        self.n += 1
        return ct

    def decrypt_with_ad(self, ad: bytes, ct: bytes) -> bytes:
        if self.k is None:
            return ct
        if self.n >= NONCE_MAX:
            raise RPError("E_LIMIT", "nonce exhausted")
        pt = aead_decrypt(self.cipher, self.k, self.n, ad, ct)   # n unchanged on failure
        self.n += 1
        return pt

    def rekey(self):
        self.k = rekey(self.cipher, self.k)


class SymmetricState:
    def __init__(self, protocol_name: str, cipher: str):
        pn = protocol_name.encode()
        self.h = pn + b"\x00" * (32 - len(pn)) if len(pn) <= 32 else hashlib.sha256(pn).digest()
        self.ck = self.h
        self.cs = CipherState(cipher)
        self.cipher = cipher

    def mix_key(self, ikm: bytes):
        self.ck, tk = noise_hkdf(self.ck, ikm, 2)
        self.cs.initialize_key(tk)

    def mix_hash(self, data: bytes):
        self.h = hashlib.sha256(self.h + data).digest()

    def encrypt_and_hash(self, pt: bytes) -> bytes:
        ct = self.cs.encrypt_with_ad(self.h, pt)
        self.mix_hash(ct)
        return ct

    def decrypt_and_hash(self, ct: bytes) -> bytes:
        pt = self.cs.decrypt_with_ad(self.h, ct)
        self.mix_hash(ct)
        return pt

    def split(self):
        k1, k2 = noise_hkdf(self.ck, b"", 2)
        return k1, k2


XX = [["e"], ["e", "ee", "s", "es"], ["s", "se"]]


def _pub(k: x25519.X25519PrivateKey) -> bytes:
    return k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def _dh(priv: x25519.X25519PrivateKey, pub: bytes) -> bytes:
    try:
        return priv.exchange(x25519.X25519PublicKey.from_public_bytes(pub))
    except ValueError:
        # all-zero output from an invalid public key: signalled as an error,
        # which Noise rev. 34 section 12.1 allows.
        raise RPError("E_AUTH", "invalid DH public key")


class HandshakeState:
    """Noise HandshakeState (rev. 34 section 5.3) for the XX pattern."""

    def __init__(self, protocol_name, cipher, initiator, prologue, s, e=None):
        self.ss = SymmetricState(protocol_name, cipher)
        self.ss.mix_hash(prologue)
        self.initiator, self.s, self.e, self.rs, self.re = initiator, s, e, None, None
        self.patterns = [list(p) for p in XX]
        self.done = False

    def _dh_token(self, tok):
        if tok == "ee":
            return _dh(self.e, self.re)
        if tok == "es":
            return _dh(self.e, self.rs) if self.initiator else _dh(self.s, self.re)
        if tok == "se":
            return _dh(self.s, self.re) if self.initiator else _dh(self.e, self.rs)
        raise ValueError(tok)

    def write_message(self, payload: bytes, new_ephemeral=None) -> bytes:
        buf = b""
        for tok in self.patterns.pop(0):
            if tok == "e":
                if self.e is None:
                    self.e = new_ephemeral or x25519.X25519PrivateKey.generate()
                buf += _pub(self.e)
                self.ss.mix_hash(_pub(self.e))
            elif tok == "s":
                buf += self.ss.encrypt_and_hash(_pub(self.s))
            else:
                self.ss.mix_key(self._dh_token(tok))
        buf += self.ss.encrypt_and_hash(payload)
        if len(buf) > MAX_HS_MSG:
            raise RPError("E_LIMIT", "handshake message too long")
        if not self.patterns:
            self.done = True
        return buf

    def read_message(self, msg: bytes) -> bytes:
        if len(msg) > MAX_HS_MSG:
            raise RPError("E_LIMIT", "handshake message too long")
        pos = 0
        for tok in self.patterns.pop(0):
            if tok == "e":
                if len(msg) < pos + 32:
                    raise RPError("E_TRUNCATED", "e")
                self.re = msg[pos:pos + 32]
                pos += 32
                self.ss.mix_hash(self.re)
            elif tok == "s":
                n = 48 if self.ss.cs.has_key() else 32
                if len(msg) < pos + n:
                    raise RPError("E_TRUNCATED", "s")
                self.rs = self.ss.decrypt_and_hash(msg[pos:pos + n])
                pos += n
            else:
                self.ss.mix_key(self._dh_token(tok))
        payload = self.ss.decrypt_and_hash(msg[pos:])
        if not self.patterns:
            self.done = True
        return payload


# ======================================================= Profile R session ==
def rp_offer_body(suites, sender: bytes, peer: bytes) -> bytes:
    return uv(PROFILE_ID) + uv(len(suites)) + b"".join(uv(s) for s in suites) + sender + peer


def parse_rp_offer(body: bytes):
    prof, pos = dec_uv(body, 0)
    n, pos = dec_uv(body, pos)
    if n == 0 or n > MAX_OFFER_SUITES:
        raise RPError("E_LIMIT" if n else "E_DOMAIN", "suite count")
    suites = []
    for _ in range(n):
        s, pos = dec_uv(body, pos)
        suites.append(s)
    if len(body) != pos + 32:
        raise RPError("E_LENGTH", "RP_OFFER")
    if len(set(suites)) != len(suites):
        raise RPError("E_DUPLICATE", "suite listed twice")
    return {"profile": prof, "suites": suites, "sender": body[pos:pos + 16], "peer": body[pos + 16:pos + 32]}


def sel_suite(offer_i, offer_r):
    """Initiator preference: the first suite in I's list that R lists. Unknown and GREASE
    ids never match (SG-8(d))."""
    for s in offer_i:
        if s in SESSION_SUITES and not is_grease(s) and s in offer_r:
            return s
    return None


def make_hello(role: str, nonce: bytes, offers, suites, sender: bytes, peer: bytes) -> bytes:
    m = {"t": "HELLO", "role": role, "nonce": nonce.hex(), "offers": offers,
         "unknown": [{"t": T["RP_OFFER"], "v": 1, "body": rp_offer_body(suites, sender, peer).hex()}]}
    return xf.encode_stream([m])


def split_records(payload: bytes):
    fr, rest = read_frames(payload)
    if rest:
        raise RPError("E_TRUNCATED", "payload")
    return fr


def hello_rp(hello: dict):
    """The one RP_OFFER of version 1 for this profile (rp1). RP_OFFER records of another
    profile or version never match and are skipped (SG-8(d)); the profile itself is local
    configuration and is never chosen from received bytes (profile-record.md 5.8)."""
    rp = []
    for u in hello.get("unknown", []):
        if int(u["t"]) == T["RP_OFFER"] and int(u["v"]) == 1:
            body = bytes.fromhex(u["body"])
            if dec_uv(body, 0)[0] == PROFILE_ID:
                rp.append(body)
    if len(rp) != 1:
        raise RPError("E_NO_COMMON", "no (or more than one) RP_OFFER for rp1")
    return parse_rp_offer(rp[0])


def decode_one(raw: bytes) -> dict:
    try:
        return xf.decode_message(raw)
    except xf.XFError as e:
        raise RPError(e.code, "negotiation record")


@dataclass
class Config:
    ident: bytes                          # 16-byte engine id
    static: x25519.X25519PrivateKey
    pinned: dict                          # engine id -> 32-byte X25519 public key (owner-pinned)
    suites: list                          # preference order
    offers: list                          # eca.xf OFFER dicts (draft.2 diagnostic form)
    peer: bytes = b"\x00" * 16            # initiator: the intended responder
    allowed: set | None = None            # responder: acceptable initiators (None: any pinned)
    rng: object = None                    # rng(n) -> bytes. Each handshake attempt draws the
                                          # ephemeral private key (32), then the HELLO nonce (16)
    max_attempts: int = 2
    chunk: int = MAX_CHUNK

    def __post_init__(self):
        # profile-record.md 6.4: a chunk fits one RP_REC of at most 65535 bytes.
        if not 0 < self.chunk <= MAX_CHUNK:
            raise RPError("E_LIMIT", f"chunk {self.chunk} not in 1..{MAX_CHUNK}")
        # profile-record.md 4.3: the pin map is injective, one engine id per static key.
        if len(set(self.pinned.values())) != len(self.pinned):
            raise RPError("E_PEER", "one static key is pinned for two engine ids")


def _rng(cfg):
    return cfg.rng if cfg.rng else os.urandom


class Direction:
    """One direction of the record layer (profile-record.md section 6)."""

    def __init__(self, suite: Suite, key: bytes):
        self.suite, self.k, self.n = suite, key, 0
        self.since_key = 0      # frames protected under the current key (AES-GCM usage limit)
        self.buf = b""
        self.delivered = 0      # receiver: content records delivered
        self.sent = 0           # sender: content records sent
        self.ended = False

    def _ad(self):
        return uv(T["RP_REC"]) + uv(1)

    def seal(self, chunk: bytes) -> bytes:
        if self.ended:
            raise RPError("E_UNEXPECTED", "direction already ended")
        if self.n >= NONCE_MAX - 1:
            raise RPError("E_LIMIT", "record sequence exhausted")
        if len(chunk) > MAX_CHUNK:
            raise RPError("E_LENGTH", "chunk longer than one RP_REC allows")
        if self.suite.mode == "auth":
            body = chunk + aead_encrypt(self.suite.cipher, self.k, self.n, self._ad() + chunk, b"")
        else:
            body = aead_encrypt(self.suite.cipher, self.k, self.n, self._ad(), chunk)
        self.n += 1
        self.since_key += 1
        return frame(T["RP_REC"], body)

    def open(self, body: bytes) -> bytes:
        if self.ended:
            raise RPError("E_UNEXPECTED", "record after END")
        if not 16 <= len(body) <= MAX_REC:
            raise RPError("E_LENGTH", "RP_REC")
        if self.suite.mode == "auth":
            chunk, tag = body[:-16], body[-16:]
            if aead_decrypt(self.suite.cipher, self.k, self.n, self._ad() + chunk, tag) != b"":
                raise RPError("E_AUTH", "tag")
        else:
            chunk = aead_decrypt(self.suite.cipher, self.k, self.n, self._ad(), body)
        self.n += 1
        return chunk

    def rekey(self):
        self.k = rekey(self.suite.cipher, self.k)
        self.since_key = 0


class Session:
    """A Profile R session endpoint. Feed frames with recv(); application calls send(),
    key_update(), mark(), end(), close(). Each call returns (frames_out, events)."""

    def __init__(self, cfg: Config, role: str):
        assert role in ("initiator", "responder")
        self.cfg, self.role = cfg, role
        self.state = "idle"
        self.attempt = 0
        self.events = []
        self.hs = None
        self.tx = self.rx = None
        self.pi = None
        self.sid = None
        self.peer_id = None
        self.inbuf = b""

    # -------------------------------------------------------------- helpers --
    def _allowed(self):
        """Frame types this endpoint accepts in its current state (profile-record.md 3.4)."""
        if self.role == "responder" and self.state == "idle":
            return {T["RP_HS1"]}
        if self.role == "responder" and self.state == "w3":
            return {T["RP_HS3"]}
        if self.role == "initiator" and self.state == "w2":
            return {T["RP_HS2"], T["RP_RETRY"], T["RP_ABORT"]}
        if self.state == "open":
            return {T["RP_REC"]}
        return set()

    def _admit(self, t: int, v: int, n: int) -> None:
        """The header check, done before the body is read (profile-record.md 3.4, AP-16).
        In session mode there are no safe-to-ignore outer frames: a frame type that is not
        expected in this state is refused, known or not, whatever its flag bit (SG-3)."""
        if t not in self._allowed():
            if t in NAME or t in xf.NAME or t & 1:
                # e.g. a plaintext HELLO(role=file) to a session endpoint (RS-3, AP-11), or an
                # unauthenticated safe-to-ignore frame injected into a session
                raise RPError("E_UNEXPECTED", f"{NAME.get(t, xf.NAME.get(t, t))} in state {self.state}")
            raise RPError("E_UNKNOWN_CRITICAL", str(t))
        if v != 1:
            raise RPError("E_VERSION", NAME[t])
        if n > MAX_FRAME[t]:
            raise RPError("E_LENGTH", f"{NAME[t]} body {n} > {MAX_FRAME[t]}")

    def feed(self, data: bytes):
        """Streaming input: bytes in the order the transport delivers them. Each frame's header
        is checked as soon as it is complete, before its body is read or buffered, so an
        unauthenticated peer cannot make the endpoint buffer more than MAX_HEADER + MAX_FRAME[t]
        bytes for an admissible frame (AP-16). Returns (frames_out, events)."""
        if self.state in ("failed", "closed"):
            return [], [("Ignored", "endpoint is " + self.state)]
        self.inbuf += data
        outs, evs = [], []
        while self.inbuf and self.state not in ("failed", "closed"):
            try:
                hdr = peek_header(self.inbuf)
                if hdr is None:
                    break
                t, v, n, hl = hdr
                self._admit(t, v, n)
            except RPError as e:
                self.inbuf = b""
                o, ev = self._fail(e.code, e.detail)
                return outs + o, evs + ev
            if len(self.inbuf) < hl + n:
                break
            raw, self.inbuf = self.inbuf[:hl + n], self.inbuf[hl + n:]
            o, ev = self.recv(raw)
            outs, evs = outs + o, evs + ev
        return outs, evs
    def _fail(self, code, detail=""):
        self.state = "failed"
        return [], [("Abort", code, detail)]

    def _start_attempt(self, guess: int):
        cfg = self.cfg
        self.attempt += 1
        self.guess = guess
        suite = SESSION_SUITES[guess]
        self.hs = HandshakeState(suite.noise_name, suite.cipher, True, PROLOGUE + uv(guess), cfg.static)
        eph = x25519.X25519PrivateKey.from_private_bytes(_rng(cfg)(32))
        nonce = _rng(cfg)(16)
        self.hello_i = make_hello("initiator", nonce, cfg.offers, cfg.suites, cfg.ident, cfg.peer)
        msg1 = self.hs.write_message(self.hello_i, new_ephemeral=eph)
        self.p1 = self.hello_i
        self.state = "w2"
        return [frame(T["RP_HS1"], uv(guess) + msg1)], [("Attempt", self.attempt, guess)]

    def start(self):
        if self.role != "initiator" or self.state != "idle":
            raise RPError("E_UNEXPECTED", "start")
        guess = sel_suite(self.cfg.suites, self.cfg.suites)   # own first supported suite
        if guess is None:
            return self._fail("E_NO_COMMON", "no supported suite in own offer")
        return self._start_attempt(guess)

    def _keys(self):
        k1, k2 = self.hs.ss.split()
        suite = SESSION_SUITES[self.guess]
        lab = uv(self.guess)
        ki2r = HKDFExpand(hashes.SHA256(), 32, LABEL_I2R + lab).derive(k1)
        kr2i = HKDFExpand(hashes.SHA256(), 32, LABEL_R2I + lab).derive(k2)
        self.sid = self.hs.ss.h          # final handshake hash: the channel binding
        self.key_i2r, self.key_r2i = ki2r, kr2i
        if self.role == "initiator":
            self.tx, self.rx = Direction(suite, ki2r), Direction(suite, kr2i)
        else:
            self.tx, self.rx = Direction(suite, kr2i), Direction(suite, ki2r)
        self.hs = None   # handshake state deleted (erasure, A-4)

    def _tau(self, p1, p2):
        return hashlib.sha256(LABEL_TAU + uv(len(p1)) + p1 + uv(len(p2)) + p2).digest()

    # ------------------------------------------------------------- receive --
    def recv(self, raw: bytes):
        """One complete frame. The header is checked first, as feed() does."""
        if self.state in ("failed", "closed"):
            return [], [("Ignored", "endpoint is " + self.state)]
        try:
            hdr = peek_header(raw)
            if hdr is None:
                raise RPError("E_TRUNCATED", "frame header")
            self._admit(*hdr[:3])
            t, v, body, _ = one_frame(raw)
            if t == T["RP_REC"]:
                return self._recv_rec(body)
            if t == T["RP_HS1"]:
                return self._recv_hs1(body)
            if t == T["RP_HS2"]:
                return self._recv_hs2(body)
            if t == T["RP_HS3"]:
                return self._recv_hs3(body)
            return self._recv_retry_abort(t, body)
        except RPError as e:
            return self._fail(e.code, e.detail)

    def _recv_retry_abort(self, t, body):
        # Unauthenticated and advisory (SG-12(f)): ends the attempt; a RETRY can only
        # change the guess, never the offer (SG-9).
        code, pos = dec_uv(body, 0)
        if pos != len(body):
            raise RPError("E_LENGTH", "retry/abort")
        if t == T["RP_ABORT"]:
            self.state = "failed"
            return [], [("Abort", "peer-advisory", code)]
        s = code
        if (self.attempt >= self.cfg.max_attempts or s == self.guess or s not in self.cfg.suites
                or s not in SESSION_SUITES):
            self.state = "failed"
            return [], [("Abort", "E_NO_COMMON", f"retry to suite {s} refused")]
        return self._start_attempt(s)

    def _recv_hs1(self, body):
        cfg = self.cfg
        guess, pos = dec_uv(body, 0)
        msg1 = body[pos:]
        # XX message 1 is "e" plus a cleartext payload (Noise rev. 34 section 3), so
        # HELLO_I can be read before a suite is instantiated; a guess this responder
        # does not implement is answered with RP_RETRY if Sel names another suite.
        if len(msg1) > MAX_HS_MSG:
            raise RPError("E_LIMIT", "handshake message too long")
        if len(msg1) < 32:
            raise RPError("E_TRUNCATED", "msg1")
        p1 = msg1[32:]
        recs = split_records(p1)
        if len(recs) != 1 or recs[0][0] != xf.T["HELLO"]:
            raise RPError("E_UNEXPECTED", "msg1 payload must be exactly HELLO_I")
        check_hello_caps(recs[0][2])                     # before any decoding (AP-16)
        hello_i = decode_one(recs[0][3])
        if hello_i["role"] != "initiator":
            raise RPError("E_DOMAIN", "HELLO_I role")
        rp = hello_rp(hello_i)
        if rp["peer"] not in (cfg.ident, b"\x00" * 16):
            raise RPError("E_PEER", "intended responder is another engine")
        chosen = sel_suite(rp["suites"], cfg.suites)
        if chosen is None:
            self.state = "done"
            return [frame(T["RP_ABORT"], uv(E["E_NO_COMMON"]))], [("Abort", "E_NO_COMMON", "suites")]
        if chosen != guess:
            self.state = "done"   # stateless: a retry is a new run
            return [frame(T["RP_RETRY"], uv(chosen))], [("Retry", chosen)]
        suite = SESSION_SUITES[guess]
        hs = HandshakeState(suite.noise_name, suite.cipher, False, PROLOGUE + uv(guess), cfg.static)
        if hs.read_message(msg1) != p1:
            raise RPError("E_AUTH", "msg1")
        eph = x25519.X25519PrivateKey.from_private_bytes(_rng(cfg)(32))
        hello_r = make_hello("responder", _rng(cfg)(16), cfg.offers, cfg.suites, cfg.ident, rp["sender"])
        hr = decode_one(hello_r)
        try:
            choices = xf.negotiate(hello_i, hr)
        except xf.XFError as e:
            self.state = "done"
            return [frame(T["RP_ABORT"], uv(E[e.code]))], [("Abort", e.code, "versions")]
        select_r = xf.encode_stream([{"t": "SELECT", "transcript": xf.transcript_hash(recs[0][3], hello_r),
                                      "choices": choices}])
        p2 = hello_r + select_r
        msg2 = hs.write_message(p2, new_ephemeral=eph)
        self.hs, self.guess, self.p1, self.p2 = hs, guess, p1, p2
        self.hello_i_raw, self.select_r, self.select_r_raw = recs[0][3], decode_one(select_r), select_r
        self.claimed = rp["sender"]
        self.pi = {"choices": choices, "suite": guess, "initiator": rp["sender"].hex(),
                   "responder": cfg.ident.hex(), "tau": self._tau(p1, p2).hex()}
        self.state = "w3"
        return [frame(T["RP_HS2"], msg2)], [("Running", self.pi)]

    def _recv_hs2(self, body):
        cfg = self.cfg
        p2 = self.hs.read_message(body)                     # E_AUTH if h or keys differ
        # The static key first, before anything in the payload is decoded: it must be the
        # one pinned for the intended responder (profile-record.md 4.2, initiator step 2).
        if cfg.pinned.get(cfg.peer) != self.hs.rs:
            raise RPError("E_PEER", "responder static key is not the one pinned for the intended peer")
        recs = split_records(p2)
        if len(recs) < 2 or recs[0][0] != xf.T["HELLO"] or recs[-1][0] != xf.T["SELECT"]:
            raise RPError("E_UNEXPECTED", "msg2 payload must be HELLO_R ... SELECT_R")
        for t, _, _, _ in recs[1:-1]:
            if not t & 1:
                raise RPError("E_UNEXPECTED", "must-understand record between HELLO_R and SELECT_R")
        check_hello_caps(recs[0][2])
        hello_r = decode_one(recs[0][3])
        select_r = decode_one(recs[-1][3])
        if hello_r["role"] != "responder":
            raise RPError("E_DOMAIN", "HELLO_R role")
        if "auth" in select_r:
            raise RPError("E_UNEXPECTED", "AUTH in a Profile R SELECT")
        rp = hello_rp(hello_r)
        if rp["sender"] != cfg.peer or rp["peer"] != cfg.ident:
            raise RPError("E_PEER", "responder identity, or the peer it names is not this initiator")
        if sel_suite(cfg.suites, rp["suites"]) != self.guess:
            raise RPError("E_DOWNGRADE", "suite in use is not Sel of the offers")
        try:
            xf.check_select(self.hello_i, recs[0][3], select_r)
        except xf.XFError as e:
            raise RPError(e.code, "SELECT_R")
        choices = [{k: c[k] for k in ("contract", "major", "label")} for c in select_r["choices"]]
        select_i = recs[-1][3]           # SELECT_I is byte-identical to SELECT_R (profile-record.md 4.2)
        msg3 = self.hs.write_message(select_i)
        self.pi = {"choices": choices, "suite": self.guess, "initiator": cfg.ident.hex(),
                   "responder": rp["sender"].hex(), "tau": self._tau(self.p1, p2).hex()}
        self.peer_id = rp["sender"]
        self._keys()
        self.state = "open"
        return [frame(T["RP_HS3"], msg3)], [("Accept", self.peer_id.hex(), self.pi, self.sid.hex())]

    def _recv_hs3(self, body):
        cfg = self.cfg
        p3 = self.hs.read_message(body)
        if cfg.pinned.get(self.claimed) != self.hs.rs:
            raise RPError("E_PEER", "initiator static key is not the one pinned for its id")
        if cfg.allowed is not None and self.claimed not in cfg.allowed:
            raise RPError("E_PEER", "initiator not allowed")
        recs = split_records(p3)
        if len(recs) != 1 or recs[0][0] != xf.T["SELECT"]:
            raise RPError("E_UNEXPECTED", "msg3 payload must be exactly SELECT_I")
        # SELECT_I is compared as bytes, so nothing in it, ignorable children included,
        # escapes the comparison (profile-record.md 4.2, responder step 3; GUARANTEES Pi.tau).
        if recs[0][3] != self.select_r_raw:
            raise RPError("E_DOWNGRADE", "SELECT_I is not byte-identical to SELECT_R")
        self.peer_id = self.claimed
        self._keys()
        self.state = "open"
        return [], [("Accept", self.peer_id.hex(), self.pi, self.sid.hex())]

    def _recv_rec(self, body):
        if self.state != "open":
            raise RPError("E_UNEXPECTED", "record before the handshake completed")
        chunk = self.rx.open(body)                     # E_AUTH: fail closed
        self.rx.buf += chunk
        events = []
        while True:
            fr, rest = read_frames(self.rx.buf)
            if not fr:
                break
            t, v, b, raw = fr[0]
            self.rx.buf = self.rx.buf[len(raw):]
            if t not in CONTROL and (t in NAME or is_rp_type(t)):
                # Profile R's reserved range (profile-record.md 6.3): never content.
                if t in NAME:
                    raise RPError("E_UNEXPECTED", f"{NAME[t]} inside RP_REC")
                if self.rx.buf:
                    raise RPError("E_UNEXPECTED", "control record not last in its chunk")
                if not t & 1:
                    raise RPError("E_UNKNOWN_CRITICAL", f"unknown control record {t}")
                continue                     # unknown safe-to-ignore control record: not delivered, not counted
            if t in CONTROL:
                if self.rx.buf:
                    raise RPError("E_UNEXPECTED", "control record not last in its chunk")
                n, pos = dec_uv(b, 0) if t != T["RP_KU"] else (None, 0)
                if pos != len(b):
                    raise RPError("E_LENGTH", NAME[t])
                if t == T["RP_KU"]:
                    self.rx.rekey()
                    events.append(("KeyUpdate", self.rx.n))
                elif n != self.rx.delivered:
                    raise RPError("E_DOMAIN", f"{NAME[t]} count {n} != delivered {self.rx.delivered}")
                elif t == T["RP_MARK"]:
                    events.append(("Checkpoint", n))
                else:
                    self.rx.ended = True
                    events.append(("Complete", n))
            else:
                events.append(("Deliver", self.rx.delivered, raw))
                self.rx.delivered += 1
        return [], events

    # ---------------------------------------------------------------- send --
    def _check_open(self):
        if self.state != "open":
            raise RPError("E_UNEXPECTED", "send before Accept or after failure")

    def _seal(self, chunk: bytes):
        """Seal one chunk. Under AES-GCM, an RP_KU goes first when the current key has already
        protected AESGCM_RECORDS_PER_KEY - 1 frames, so that no key protects more than
        AESGCM_RECORDS_PER_KEY frames, the RP_KU included (profile-record.md 6.4)."""
        out = []
        if self.tx.suite.cipher == "AESGCM" and self.tx.since_key >= AESGCM_RECORDS_PER_KEY - 1:
            out += self.key_update()[0]
        out.append(self.tx.seal(chunk))
        return out

    def _chunks(self, data: bytes):
        c = self.cfg.chunk
        out = []
        for piece in [data[i:i + c] for i in range(0, len(data), c)] or [b""]:
            out += self._seal(piece)
        return out

    def send(self, record: bytes):
        """Send one complete eca.xf record (VALUE, DEFS, ERROR, or an ignorable record)."""
        self._check_open()
        t, _, _, _ = one_frame(record)
        if t in CONTROL or t in NAME or is_rp_type(t):
            raise RPError("E_UNEXPECTED", "control or frame type as content")
        out = self._chunks(record)
        self.tx.sent += 1
        return out, []

    def key_update(self):
        self._check_open()
        out = [self.tx.seal(frame(T["RP_KU"], b""))]
        self.tx.rekey()
        return out, []

    def mark(self):
        self._check_open()
        return self._seal(frame(T["RP_MARK"], uv(self.tx.sent))), []

    def end(self):
        self._check_open()
        out = self._seal(frame(T["RP_END"], uv(self.tx.sent)))
        self.tx.ended = True
        return out, []

    def close(self):
        """The transport closed (or the input ended). Never a Complete (SG-5)."""
        ev = []
        if self.state == "open" and not self.rx.ended:
            ev.append(("Abort", "E_INCOMPLETE", f"stream ended after {self.rx.delivered} records without END"))
        self.state = "closed"
        return [], ev


# ================================================== stored-stream mode ==
def _cbor_head(major: int, n: int) -> bytes:
    if n < 24:
        return bytes([major << 5 | n])
    for ai, size in ((24, 1), (25, 2), (26, 4), (27, 8)):
        if n < 1 << (8 * size):
            return bytes([major << 5 | ai]) + n.to_bytes(size, "big")
    raise ValueError(n)


def cbor_bstr(b: bytes) -> bytes:
    return _cbor_head(2, len(b)) + b


def cbor_tstr(s: str) -> bytes:
    b = s.encode()
    return _cbor_head(3, len(b)) + b


def cbor_int(i: int) -> bytes:
    return _cbor_head(0, i) if i >= 0 else _cbor_head(1, -1 - i)


def cose_protected(alg: int) -> bytes:
    return _cbor_head(5, 1) + cbor_int(1) + cbor_int(alg)      # {1: alg}


def sig_structure(alg: int, external_aad: bytes, payload: bytes) -> bytes:
    """RFC 9052 section 4.4 Sig_structure for COSE_Sign1, deterministic encoding (section 9)."""
    return (_cbor_head(4, 4) + cbor_tstr("Signature1") + cbor_bstr(cose_protected(alg))
            + cbor_bstr(external_aad) + cbor_bstr(payload))


def ssig_aad(kind: int, count: int) -> bytes:
    return LABEL_SSIG + uv(kind) + uv(count)


def shdr_body(suite, writer, ssid, epoch, stream_no, purpose, audience) -> bytes:
    aud = sorted(audience)
    if not aud or len(set(aud)) != len(aud):
        raise RPError("E_DOMAIN", "audience")
    return (uv(PROFILE_ID) + uv(suite) + writer + ssid + uv(epoch) + uv(stream_no) + uv(purpose)
            + uv(len(aud)) + b"".join(aud))


def parse_shdr(body: bytes):
    prof, pos = dec_uv(body, 0)
    suite, pos = dec_uv(body, pos)
    if len(body) < pos + 32:
        raise RPError("E_TRUNCATED", "RP_SHDR")
    writer, ssid = body[pos:pos + 16], body[pos + 16:pos + 32]
    pos += 32
    epoch, pos = dec_uv(body, pos)
    sno, pos = dec_uv(body, pos)
    purpose, pos = dec_uv(body, pos)
    naud, pos = dec_uv(body, pos)
    if naud == 0 or len(body) != pos + 16 * naud:
        raise RPError("E_LENGTH", "RP_SHDR audience")
    aud = [body[pos + 16 * i: pos + 16 * i + 16] for i in range(naud)]
    if aud != sorted(set(aud)):
        raise RPError("E_ORDER", "audience must be strictly increasing")
    return {"profile": prof, "suite": suite, "writer": writer, "ssid": ssid, "epoch": epoch,
            "stream_no": sno, "purpose": purpose, "audience": aud}


def _sign(suite: int, key, tbs: bytes) -> bytes:
    if suite == 1:
        return key.sign(tbs)
    der = key.sign(tbs, ec.ECDSA(hashes.SHA256(), deterministic_signing=True))
    r, s = decode_dss_signature(der)
    if s > P256_N // 2:              # low-s form: (r, s) and (r, n - s) both verify (profile-record.md 7.1)
        s = P256_N - s
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")       # RFC 9053 section 2.1


def _verify(suite: int, pub, sig: bytes, tbs: bytes) -> None:
    try:
        if suite == 1:
            pub.verify(sig, tbs)     # 'cryptography' refuses S >= L (non-canonical S)
        else:
            r, s = int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
            if not 0 < s <= P256_N // 2:
                raise RPError("E_AUTH", "ES256 signature not in low-s form")
            pub.verify(encode_dss_signature(r, s), tbs, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        raise RPError("E_AUTH", "signature")


class StreamWriter:
    def __init__(self, suite, key, writer, ssid, epoch, stream_no, audience, purpose=1):
        if suite not in STORED_SUITES:
            raise RPError("E_DOMAIN", "stored suite")
        self.suite, self.key = suite, key
        self.hdr = frame(T["RP_SHDR"], shdr_body(suite, writer, ssid, epoch, stream_no, purpose, audience))
        self.h = hashlib.sha256(LABEL_H0 + self.hdr).digest()
        self.count = 0
        self.sealed = False

    def header(self) -> bytes:
        return self.hdr

    def write(self, record: bytes) -> bytes:
        if self.sealed:
            raise RPError("E_UNEXPECTED", "write after seal")
        t, _, _, _ = one_frame(record)
        if t in NAME or is_rp_type(t):
            raise RPError("E_UNEXPECTED", "frame type as content")
        self.h = hashlib.sha256(self.h + record).digest()
        self.count += 1
        return record

    def _ssig(self, kind):
        alg = STORED_SUITES[self.suite][1]
        sig = _sign(self.suite, self.key, sig_structure(alg, ssig_aad(kind, self.count), self.h))
        return frame(T["RP_SSIG"], uv(kind) + uv(self.count) + sig)

    def checkpoint(self) -> bytes:
        return self._ssig(0)

    def seal(self) -> bytes:
        self.sealed = True
        return self._ssig(1)


@dataclass
class ReaderState:
    """Optional reader state for SG-10(e): at most once, and no rollback, over released
    records (Read events), checkpoints included (profile-record.md 7.2 step 7). It is
    updated at every verified RP_SSIG, before the records that signature covers are released."""
    released: dict = field(default_factory=dict)     # (writer, ssid) -> records released so far
    sealed: set = field(default_factory=set)         # (writer, ssid) whose seal was verified
    highest: dict = field(default_factory=dict)      # writer -> highest stream_no with a verified signature


class StreamReader:
    """Verify a complete stored stream. trust: {(writer, epoch): (suite, public_key)}."""

    def __init__(self, ident, trust, policy, purpose=1, state: ReaderState | None = None):
        self.ident, self.trust, self.policy, self.purpose, self.state = ident, trust, policy, purpose, state

    def read(self, data: bytes):
        events = []
        try:
            fr, rest = read_frames(data)
            if not fr or fr[0][0] != T["RP_SHDR"]:
                raise RPError("E_FIRST", "stored stream must start with RP_SHDR")
            t, v, body, raw = fr[0]
            if v != 1:
                raise RPError("E_VERSION", "RP_SHDR")
            ctx = parse_shdr(body)
            if ctx["profile"] != PROFILE_ID or ctx["suite"] not in STORED_SUITES:
                raise RPError("E_DOMAIN", "profile or suite")
            if ctx["suite"] not in self.policy:
                raise RPError("E_DOWNGRADE", "suite not allowed by the reader's policy")
            bound = self.trust.get((ctx["writer"], ctx["epoch"]))
            if bound is None or bound[0] != ctx["suite"]:
                raise RPError("E_PEER", "no key bound to this writer, epoch and suite")
            if self.ident not in ctx["audience"]:
                raise RPError("E_PEER", "reader not in the audience")
            if ctx["purpose"] != self.purpose:
                raise RPError("E_DOMAIN", "purpose")
            w, key = ctx["writer"], (ctx["writer"], ctx["ssid"])
            st = self.state
            if st is not None and (key in st.sealed or ctx["stream_no"] < st.highest.get(w, 0)):
                raise RPError("E_STALE", "seal already verified, or older than the highest stream read")
            done = st.released.get(key, 0) if st is not None else 0    # resume after these
            events.append(("Context", {k: (x.hex() if isinstance(x, bytes) else
                                           [a.hex() for a in x] if isinstance(x, list) else x)
                                       for k, x in ctx.items()}))
            h = hashlib.sha256(LABEL_H0 + raw).digest()
            pending, released = [], 0
            alg = STORED_SUITES[ctx["suite"]][1]
            for idx, (t, v, body, raw) in enumerate(fr[1:], 1):
                if t == T["RP_SSIG"]:
                    if v != 1:
                        raise RPError("E_VERSION", "RP_SSIG")
                    kind, pos = dec_uv(body, 0)
                    count, pos = dec_uv(body, pos)
                    if kind not in (0, 1) or len(body) != pos + 64:
                        raise RPError("E_DOMAIN" if kind not in (0, 1) else "E_LENGTH", "RP_SSIG")
                    if count != released + len(pending):
                        raise RPError("E_AUTH", "signature count is not this position")
                    _verify(ctx["suite"], bound[1], body[pos:], sig_structure(alg, ssig_aad(kind, count), h))
                    if kind == 1:
                        # The seal ends the stream's bytes: a second byte string that verifies as
                        # the same stream is refused before anything is released (7.2 step 8).
                        if idx != len(fr) - 1:
                            raise RPError("E_UNEXPECTED", "data after the seal")
                        if rest:
                            raise RPError("E_TRUNCATED", "partial frame after the seal")
                    if st is not None:      # state first, then release (SG-10(e) over Read events)
                        st.released[key] = max(done, count)
                        st.highest[w] = max(st.highest.get(w, 0), ctx["stream_no"])
                        if kind == 1:
                            st.sealed.add(key)
                    for r in pending:
                        if released >= done:
                            events.append(("Read", released, r))
                        released += 1
                    pending = []
                    events.append(("ReadComplete" if kind == 1 else "Checkpoint", count))
                    if kind == 1:
                        return events
                elif t in NAME or is_rp_type(t):
                    raise RPError("E_UNEXPECTED", f"{NAME.get(t, t)} in a stored stream")
                else:
                    h = hashlib.sha256(h + raw).digest()
                    pending.append(raw)
            raise RPError("E_INCOMPLETE", f"no seal; {len(pending)} records unverified")
        except RPError as e:
            events.append(("Abort", e.code, e.detail))
        return events


# ============================================ commit gate (SG-12, D-formal-28 r2) ==
class CommitGate:
    """The consumer's commit rule over the protection layer's events (profile-record.md 6.6).

    Completeness is per stream. A stream is one direction of one session, (sid, d), or one
    stored stream, (writer, ssid); the caller names it, for example (sid, "r2i").

    deliver(x, inputs, stream, i): x was delivered (authenticated) as record i of stream and
    decoded; inputs are the values x's lineage names (INPUTS). refuse(x): x was refused
    (unknown critical element, invalid under Pi, unimplemented algorithm, failed check).
    checkpoint(stream, k): a verified Checkpoint(k). complete(stream, n): the verified END
    (or seal). abort(stream): the stream ended without Complete (Abort of any kind); nothing
    that needs its completeness can ever commit (SG-12(e)), while checkpoints verified
    before stay valid (SG-12(g)). feed(stream, events) applies a Session or StreamReader
    event list to the gate.

    may_commit(deps, needs_complete, needs): every dependency delivered, nothing refused in
    the lineage closure (SG-12(a)-(c)), and each completeness requirement met (SG-12(d)):
    needs maps a stream to None (its Complete is required) or to k (a Checkpoint at k or
    later, or Complete, is required). needs_complete=True requires Complete of the stream
    of every dependency; a dependency whose stream is unknown then never commits.
    A refusal blocks only dependents (D-formal-32 scope)."""

    def __init__(self):
        self.delivered, self.refused, self.inputs = set(), set(), {}
        self.where = {}            # x -> (stream, i)
        self.covered = {}          # stream -> highest k of a verified Checkpoint(k) or Complete(k)
        self.completed = set()     # streams with a verified END or seal
        self.aborted = set()       # streams that ended without one

    def deliver(self, x, inputs=(), stream=None, i=None):
        self.delivered.add(x)
        self.inputs[x] = set(inputs)
        if stream is not None:
            self.where[x] = (stream, i)

    def refuse(self, x):
        self.refused.add(x)

    def checkpoint(self, stream, k):
        if stream not in self.aborted:
            self.covered[stream] = max(self.covered.get(stream, 0), k)

    def complete(self, stream, n):
        if stream not in self.aborted:
            self.completed.add(stream)
            self.covered[stream] = max(self.covered.get(stream, 0), n)

    def abort(self, stream):
        if stream not in self.completed:
            self.aborted.add(stream)

    def feed(self, stream, events):
        for e in events:
            if e[0] in ("Deliver", "Read"):
                self.deliver((stream, e[1]), (), stream, e[1])
            elif e[0] == "Checkpoint":
                self.checkpoint(stream, e[1])
            elif e[0] in ("Complete", "ReadComplete"):
                self.complete(stream, e[1])
            elif e[0] == "Abort":
                self.abort(stream)

    def closure(self, deps):
        out, todo = set(), list(deps)
        while todo:
            x = todo.pop()
            if x not in out:
                out.add(x)
                todo.extend(self.inputs.get(x, ()))
        return out

    def _met(self, stream, k) -> bool:
        if k is None:
            return stream in self.completed
        return self.covered.get(stream, 0) >= k

    def may_commit(self, deps, needs_complete=False, needs=None) -> bool:
        deps = set(deps)
        if not deps <= self.delivered or self.closure(deps) & self.refused:
            return False
        req = dict(needs or {})
        if needs_complete:
            for x in deps:
                if x not in self.where:
                    return False
                req[self.where[x][0]] = None
        return all(self._met(s, k) for s, k in req.items())


# ------------------------------------------------- deterministic helpers --
def drbg(seed: bytes):
    """Deterministic byte source for vectors and tests only (never for real keys)."""
    state = {"c": 0}

    def rng(n):
        out = b""
        while len(out) < n:
            out += hashlib.sha256(seed + state["c"].to_bytes(8, "big")).digest()
            state["c"] += 1
        return out[:n]
    return rng


def x25519_from_seed(seed: bytes) -> x25519.X25519PrivateKey:
    return x25519.X25519PrivateKey.from_private_bytes(hashlib.sha256(b"x25519 " + seed).digest())


def x25519_pub(k) -> bytes:
    return _pub(k)


def ed25519_from_seed(seed: bytes) -> ed25519.Ed25519PrivateKey:
    return ed25519.Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b"ed25519 " + seed).digest())


def p256_from_seed(seed: bytes) -> ec.EllipticCurvePrivateKey:
    n = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
    return ec.derive_private_key(int.from_bytes(hashlib.sha256(b"p256 " + seed).digest(), "big") % (n - 1) + 1,
                                 ec.SECP256R1())
