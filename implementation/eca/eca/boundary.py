"""eca.boundary: the only way the coordinator reaches engines and verifiers
(DESIGN.md section 5).

One `EngineSession` (or `VerifierSession`) is one eca.xf 1.0.0-draft.2
session between the coordinator (initiator) and one component (responder):

1. **Handshake first** (eca.xf SPEC 8.3). The coordinator sends `HELLO_I`
   offering `eca.engine` draft.1 (or `eca.verifier` draft.1) and `eca.xf`
   draft.2, sorted by contract name, each with `min` from `min_versions`
   (default 1). The component side answers `HELLO_R` + `SELECT_R`; the
   coordinator checks the transcript, recomputes the selection (floors
   included) and compares it (`check_select`), then sends `SELECT_I`, which
   the component side checks against its `SELECT_R`. Nothing else is
   exchanged before both checks pass; `call()` / `check()` before `open()`
   is `BoundaryError('E_STATE')`. A failed negotiation raises the eca.xf code
   (`E_NO_COMMON`, `E_DOWNGRADE`, ...) after sending `ERROR`. Each side sends
   one GREASE record per session (`grease=True`, SPEC 2 SHOULD): the component
   between HELLO_R and SELECT_R, the coordinator after SELECT_I; neither is
   in the transcript, and both readers skip them.
2. **Values as eca.xf VALUE records** in the two session streams (transport
   `'wire'`, the default), or as `Value` objects (transport `'inproc'`: the
   same steps, values not serialized, kept to measure what serialization
   costs). In-process values go through `xf.canonical_value(snapshot=True)`:
   DATA is copied once and delivered read-only, with the DIGEST node (and its
   NOTE and unknown children) built when digests are on, so both transports
   deliver the same information (bound magnitudes rounded up to their mtype,
   normalized fields, UTF-8-checked text, a snapshot no later write to the
   sender's array can reach) [computed: tests/test_boundary.py::
   test_wire_and_inproc_give_identical_outputs, tests/test_review_codec.py].
   The **v0-prototype invocation envelope** (`eca.engines.api.Call.envelope()`,
   no draft covers it: eca.engine E-O2) travels beside the stream as a JSON
   frame, with the execution context (seed, device time), which the envelope
   lacks. Frames are JSON in both transports, so an engine sees identical
   parameters either way.
3. **Coordinator-side checks of every output**: `PROV.producer` is the
   session's component id (`E_PRODUCER`), `PROV.op` the op called (`E_OP`),
   `PROV.origin` `engine-output` / `verifier-output` (`E_ORIGIN`); a
   verifier's value has the candidate's REPR and DATA (`E_DIGEST`; verifier
   SPEC 1), compared by digests recomputed from the data, never by caches.
   With `apply_cap`, an engine output's bound derivation is lowered to
   `cap(error_model.family, provenance)` of the op's descriptor entry
   (eca.engine Rule 5.1), and a verifier's to its check entry's
   `derivation`. A declared provenance other than `claimed` is used only if
   every evidence ID resolves to a measurement-log record about this engine,
   version, op and error-model family (`resolve_evidence`); otherwise the cap
   is computed as `claimed` and `detail['cap']['evidence']` says why. Lowering
   re-bounds the value, so eca.xf Rule 5.3 applies: not-copy-safe children of
   BOUND and VALUE (EVIDENCE, unknown 0x..1 records) are dropped. Every
   lowering is recorded in `detail`.

Integrity and trust: the channel is in-process, so it is protected against
accidental corruption by the host; no `AUTH` is used (draft.2's AUTH covers
the handshake only, and key establishment is open, eca.xf X-O1). `DIGEST`
records (on by default, `digests=True`) and the envelope's input digests are
unkeyed SHA-256: they detect accidental corruption of values in transit, and
values changed in place after their digest was taken (every digest the
boundary sends or compares is recomputed from the data and checked against
the value's cache: `xf.checked_digest`), not a malicious component, which
can recompute them. An engine's descriptor and outputs remain claims until
measured or verified; this module only enforces what the contracts make
checkable. Evidence resolution checks that a cited record exists and names
this engine; the measurement log is an unauthenticated file, so it does not
prove who wrote the record (eca.engine E-O3 asks for a signed link)
[reasoned].

Prototype limits: in-process only (a physical engine would be reached
through a driver or queue, E-O2); times are Python times from
`time.perf_counter_ns`; engine exceptions propagate unchanged to the caller
(no eca.xf ERROR code covers "the engine failed"), leaving the session
usable because nothing was written for the failed call. Recomputing digests
at every trust point costs one SHA-256 pass over each value per check, and
the in-process snapshot one copy per value: vehicle costs of this prototype,
included in the transport timings [reasoned].
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

import numpy as np

from eca.contracts import xf
from eca.contracts.descriptors import cap as derivation_cap
from eca.core.value import Bound, Value, derivation_rank
from eca.engines.api import INVOKE_CONTRACT, INVOKE_VERSION, Call, ExecContext, Result, Usage
from eca.engines.loader import PluginHandle
from eca.mlog import REPO_ROOT
from eca.verifiers.api import CheckRequest, CheckResult

XF_VERSION = {"major": 1, "label": "draft.2"}
ENGINE_VERSION = {"major": 1, "label": "draft.1"}
VERIFIER_VERSION = {"major": 1, "label": "draft.1"}
# v0-prototype verifier invocation envelope (no draft covers it either)
CHECK_CONTRACT = "eca.check"
CHECK_VERSION = {"major": 0, "label": "v0-prototype"}

_now = time.perf_counter_ns

# Where evidence IDs of error models are resolved: the union of the *.jsonl
# files of the repository's measurement log (evidence/measurement-log/README).
EVIDENCE_DIR = os.environ.get("ECA_EVIDENCE_DIR") or os.path.join(REPO_ROOT, "evidence", "measurement-log")
# Record classes that can support an error model (`observed` is qualitative).
EVIDENCE_CLASSES = ("measured", "computed")


class BoundaryError(Exception):
    """`code`: an eca.xf error name, or 'E_PRODUCER' / 'E_OP' / 'E_ORIGIN' /
    'E_STATE' for the boundary's own checks."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass
class HandshakeReport:
    negotiated: dict[str, dict]
    transcript: str
    bytes_sent: int
    bytes_received: int
    ns: int


@dataclass
class CallReport:
    outputs: list[Value]
    usage: Usage
    encode_ns: int
    decode_ns: int
    engine_ns: int
    total_ns: int
    bytes_to_engine: int
    bytes_from_engine: int
    detail: dict = field(default_factory=dict)


@dataclass
class CheckReport:
    established: Value
    verdict: str
    usage: Usage
    encode_ns: int
    decode_ns: int
    verifier_ns: int
    total_ns: int
    bytes_to: int
    bytes_from: int
    detail: dict = field(default_factory=dict)


# ------------------------------------------------------------ JSON frames --
def _strict(o):
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    if isinstance(o, (bytes, bytearray)):
        return bytes(o).hex()
    raise TypeError(f"{type(o).__name__} cannot travel in a v0-prototype JSON frame; pass it as a Value")


def _lenient(o):
    try:
        return _strict(o)
    except TypeError:
        return repr(o)          # informational fields only (usage.detail, verifier detail)


def _frame(obj, strict: bool = True) -> bytes:
    return json.dumps(obj, default=_strict if strict else _lenient, separators=(",", ":"), sort_keys=True).encode()


def _error_name(msg: dict) -> str:
    code = int(msg["code"])
    return xf.ERROR_NAMES.get(code, f"ERROR_{code}")


def _deliver(v: Value, digests: bool) -> Value:
    """In-process delivery of what the wire would deliver: the canonical
    value as a snapshot (DATA copied once, read-only, so neither the sender's
    later writes nor a reused engine buffer can change it), and with digests
    on the DIGEST node as the writer builds it (computed from DATA, a stale
    cache is E_DIGEST, NOTE and unknown children kept, extras['digest'])."""
    return xf.canonical_value(v, digest=digests, snapshot=True)


def _digest(v: Value, what: str) -> str:
    """The digest recomputed from `v`'s data, checked against its cache."""
    try:
        return xf.checked_digest(v)
    except xf.XFError as e:
        raise BoundaryError(e.code, f"{what}: {e.detail}") from e


def _read_logs(log_dir: str) -> tuple[dict, set, dict]:
    """(id -> record, ids seen more than once, superseded id -> superseding id)
    over every *.jsonl file directly in `log_dir`. Unparseable lines are skipped."""
    recs: dict[str, dict] = {}
    dups: set[str] = set()
    sup: dict[str, str] = {}
    try:
        names = sorted(n for n in os.listdir(log_dir) if n.endswith(".jsonl"))
    except OSError:
        return recs, dups, sup
    for n in names:
        try:
            with open(os.path.join(log_dir, n), encoding="utf-8") as f:
                lines = f.readlines()
        except (OSError, UnicodeDecodeError):
            continue
        for line in lines:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not isinstance(r, dict) or not isinstance(r.get("id"), str):
                continue
            rid = r["id"]
            if rid in recs:
                dups.add(rid)
            recs[rid] = r
            if isinstance(r.get("supersedes"), str):
                sup[r["supersedes"]] = rid
    return recs, dups, sup


def resolve_evidence(ids, *, component: str, version: str, op: str, family: str,
                     log_dir: str | None = None) -> dict:
    """Does every evidence ID of an error model name a measurement of this
    engine's error model? Each ID must be exactly one record in the log, not
    superseded, of class `measured` or `computed`, whose `detail` names
    `component` (the descriptor's id), `version` (implementation.version),
    `op` and `family` (the error model's). No ID, or any ID failing, is
    unresolved. Returns {'ids', 'resolved', 'why': [reasons], 'log_dir'}.

    This is a prototype stand-in for eca.engine E-O3: it checks that the
    cited record exists and is about this engine, version and op; it does not
    authenticate the record (the log is a plain file), nor re-check its
    numbers against the error model's parameters [reasoned]."""
    log_dir = log_dir or EVIDENCE_DIR
    ids = list(ids or [])
    why: list[str] = []
    if not ids:
        why.append("no evidence IDs")
    recs, dups, sup = _read_logs(log_dir) if ids else ({}, set(), {})
    want = {"component": component, "version": version, "op": op, "family": family}
    for i in ids:
        r = recs.get(i) if isinstance(i, str) else None
        if r is None:
            why.append(f"{i}: no record with this id in {log_dir}")
            continue
        if i in dups:
            why.append(f"{i}: more than one record has this id")
            continue
        if i in sup:
            why.append(f"{i}: superseded by {sup[i]}")
            continue
        if r.get("class") not in EVIDENCE_CLASSES:
            why.append(f"{i}: class {r.get('class')!r} is not one of {list(EVIDENCE_CLASSES)}")
            continue
        det = r.get("detail") if isinstance(r.get("detail"), dict) else {}
        bad = [f"{k} {det.get(k)!r} != {v!r}" for k, v in want.items() if det.get(k) != v]
        if bad:
            why.append(f"{i}: detail does not name this engine's error model ({'; '.join(bad)})")
    return {"ids": ids, "resolved": not why, "why": why, "log_dir": log_dir}


def _is_value_or_defs(m) -> bool:
    return isinstance(m, Value) or (isinstance(m, dict) and m.get("t") == "DEFS")


def _grease(w: xf.StreamWriter, nonce: bytes) -> bytes:
    """One GREASE record (eca.xf SPEC 2: a sender SHOULD occasionally send
    one, so that unknown-record handling stays exercised). Type id 31 + 64k
    and the copy-safe flag vary with the session nonce; always safe-to-ignore."""
    return w.grease(nonce[:2], k=nonce[0] % 3, copy_safe=bool(nonce[1] & 1))


def _offer_list(contracts: dict[str, list[dict]], mins: dict[str, int]) -> list[dict]:
    out = []
    for name in sorted(contracts, key=lambda s: s.encode("utf-8")):
        vers = sorted(({"major": int(v["major"]), "label": v["label"]} for v in contracts[name]), key=xf.version_key)
        out.append({"contract": name, "min": int(mins[name]), "versions": vers})
    return out


# ================================================================ endpoint ==
class Endpoint:
    """The component side of one session (eca.xf responder), wrapping
    `handle.instance`. It holds its own reader (the coordinator's stream) and
    writer (its stream back). Subclass and override `choose` / `transcript`
    only to inject faults in tests (EngineSession(endpoint_factory=...))."""

    peer_contract = ""

    def __init__(self, handle: PluginHandle, *, transport: str, digests: bool, grease: bool = True,
                 nonce: bytes | None = None):
        self.handle = handle
        self.transport = transport
        self.digests = digests
        self.grease = grease
        self.nonce = nonce if nonce is not None else os.urandom(16)
        self.reader = xf.StreamReader("session", role="initiator")
        self.writer = xf.StreamWriter("session", keep=False)
        self.state = "new"           # new -> selected -> open, or failed
        self.select_r: dict | None = None
        self.calls = 0

    # -- what this side offers (subclasses)
    def offers(self) -> list[dict]:
        raise NotImplementedError

    # -- fault-injection points
    def choose(self, hello_i: dict, hello_r: dict) -> list[dict]:
        return xf.select(hello_i, hello_r)

    def transcript(self, hello_i_bytes: bytes, hello_r_bytes: bytes) -> str:
        return xf.transcript_hash(hello_i_bytes, hello_r_bytes)

    # -- plumbing
    def _read(self, data) -> list:
        try:
            return self.reader.feed(data)
        except xf.XFError as e:
            self.state = "failed"
            raise BoundaryError(e.code, f"component side: {e.detail}") from e

    def _refuse(self, code: str, detail: str) -> bytes:
        self.writer.error(code, detail)
        self.state = "failed"
        return self.writer.take()

    def on_hello(self, data: bytes) -> bytes:
        if self.state != "new":
            raise BoundaryError("E_STATE", f"HELLO in endpoint state {self.state}")
        msgs = self._read(data)
        if len(msgs) != 1 or msgs[0].get("t") != "HELLO":
            self.state = "failed"
            raise BoundaryError("E_UNEXPECTED", "expected exactly HELLO_I")
        hi = self.reader.hello_bytes
        try:
            hr = self.writer.hello("responder", self.nonce, self.offers())
        except xf.XFError as e:
            self.state = "failed"
            raise BoundaryError(e.code, f"cannot offer from the descriptor: {e.detail}") from e
        try:
            choices = self.choose(msgs[0], xf.decode_message(hr))
        except xf.XFError as e:
            return self._refuse(e.code, e.detail)
        tr = self.transcript(hi, hr)
        if self.grease:
            _grease(self.writer, self.nonce)       # between HELLO_R and SELECT_R: allowed (SPEC 7)
        self.writer.select(tr, choices)
        self.select_r = {"transcript": tr, "choices": choices}
        self.state = "selected"
        return self.writer.take()

    def on_select(self, data: bytes) -> bytes:
        if self.state != "selected":
            raise BoundaryError("E_STATE", f"SELECT in endpoint state {self.state}")
        got = self._read(data)
        msgs = [m for m in got if isinstance(m, dict) and m.get("t") in ("SELECT", "ERROR")]   # skip GREASE etc.
        if msgs and msgs[0].get("t") == "ERROR":
            self.state = "failed"
            return b""
        if len(msgs) != 1 or msgs[0].get("t") != "SELECT":
            self.state = "failed"
            raise BoundaryError("E_UNEXPECTED", "expected exactly SELECT_I")
        try:
            xf.check_select_echo(self.select_r, msgs[0])
        except xf.XFError as e:
            return self._refuse(e.code, e.detail)
        if any(_is_value_or_defs(m) for m in got):
            # values cross only in invoke(), with their envelope (SPEC 8.3 step 5)
            return self._refuse("E_UNEXPECTED", "VALUE or DEFS during the handshake")
        self.state = "open"
        return b""

    def _values_in(self, payload, n: int) -> list[Value]:
        if self.transport == "wire":
            msgs = self._read(payload)
            for m in msgs:
                if isinstance(m, dict) and m.get("t") == "ERROR":
                    raise BoundaryError(_error_name(m), f"coordinator sent ERROR: {m['detail']}")
            values = [m for m in msgs if isinstance(m, Value)]
        else:
            values = list(payload)
        if len(values) != n:
            raise BoundaryError("E_MISSING" if len(values) < n else "E_UNEXPECTED",
                                f"{len(values)} values for an envelope naming {n}")
        return values

    def _values_out(self, outputs: list[Value]):
        if self.transport == "wire":
            try:
                for v in outputs:
                    self.writer.value(v, digest=self.digests)
            except xf.XFError as e:
                self.writer.take()   # discard: inline VALUE records leave the stream state unchanged
                raise BoundaryError(e.code, f"component output is not a valid eca.xf value: {e.detail}") from e
            return self.writer.take()
        try:
            return [_deliver(v, self.digests) for v in outputs]
        except xf.XFError as e:
            raise BoundaryError(e.code, f"component output is not a valid eca.xf value: {e.detail}") from e

    def _require_open(self):
        if self.state != "open":
            raise BoundaryError("E_STATE", f"endpoint state {self.state}")


class EngineEndpoint(Endpoint):
    peer_contract = "eca.engine"

    def offers(self) -> list[dict]:
        """HELLO_R from the descriptor's `contracts`. The descriptor states no
        floor, so `min` is the lowest major the engine lists (it accepts
        nothing below its own versions anyway) [friction-xf.md]."""
        cs = self.handle.descriptor.get("contracts") or {}
        return _offer_list(cs, {n: min(int(v["major"]) for v in vs) for n, vs in cs.items()})

    def invoke(self, frame: bytes, payload):
        self._require_open()
        t0 = _now()
        f = json.loads(frame)
        env = f.get("envelope") or {}
        if env.get("contract") != INVOKE_CONTRACT or env.get("version") != INVOKE_VERSION:
            raise BoundaryError("E_VERSION", f"invocation envelope {env.get('contract')} {env.get('version')}")
        values = self._values_in(payload, len(env["inputs"]))
        if [_digest(v, "input") for v in values] != list(env["inputs"]):
            raise BoundaryError("E_DIGEST", "input values do not match the envelope's digests")
        call = Call(env["op"], values, env.get("params") or {}, ExecContext(**f["ctx"]))
        t1 = _now()
        result = self.handle.instance.execute(call)
        t2 = _now()
        self.calls += 1
        if not isinstance(result, Result):
            raise TypeError(f"{type(self.handle.instance).__name__}.execute returned {type(result).__name__}, not Result")
        out = self._values_out(list(result.outputs))
        t3 = _now()
        return _frame({"usage": asdict(result.usage), "n_outputs": len(result.outputs), "engine_ns": t2 - t1,
                       "endpoint_decode_ns": t1 - t0, "endpoint_encode_ns": t3 - t2}, strict=False), out


class VerifierEndpoint(Endpoint):
    peer_contract = "eca.verifier"

    def offers(self) -> list[dict]:
        """A verifier descriptor has no `contracts` field (eca.verifier
        draft.1), so the endpoint offers what it can state: the descriptor's
        own eca.verifier version and the eca.xf version this codec writes
        [friction-xf.md]."""
        v = self.handle.descriptor["version"]
        cs = {"eca.verifier": [v], "eca.xf": [XF_VERSION]}
        return _offer_list(cs, {"eca.verifier": int(v["major"]), "eca.xf": 1})

    def invoke(self, frame: bytes, payload):
        self._require_open()
        t0 = _now()
        c = (json.loads(frame).get("check") or {})
        if c.get("contract") != CHECK_CONTRACT or c.get("version") != CHECK_VERSION:
            raise BoundaryError("E_VERSION", f"check envelope {c.get('contract')} {c.get('version')}")
        names = sorted(c["extra"])
        want = [c["candidate"]] + list(c["inputs"]) + [d for k in names for d in c["extra"][k]]
        values = self._values_in(payload, len(want))
        if [_digest(v, "check value") for v in values] != want:
            raise BoundaryError("E_DIGEST", "values do not match the check envelope's digests")
        ni = len(c["inputs"])
        extra, pos = {}, 1 + ni
        for k in names:
            extra[k] = values[pos:pos + len(c["extra"][k])]
            pos += len(c["extra"][k])
        req = CheckRequest(c["op"], values[0], values[1:1 + ni], c["method"], extra, c.get("params") or {})
        t1 = _now()
        res = self.handle.instance.check(req)
        t2 = _now()
        self.calls += 1
        if not isinstance(res, CheckResult):
            raise TypeError(f"{type(self.handle.instance).__name__}.check returned {type(res).__name__}, not CheckResult")
        out = self._values_out([res.established])
        t3 = _now()
        return _frame({"verdict": res.verdict, "usage": asdict(res.usage), "detail": res.detail,
                       "verifier_ns": t2 - t1, "endpoint_decode_ns": t1 - t0, "endpoint_encode_ns": t3 - t2},
                      strict=False), out


# ========================================================= coordinator side ==
class _Session:
    kind = ""
    peer_contract = ""
    peer_version: dict = {}
    endpoint_cls: type = Endpoint

    def __init__(self, handle: PluginHandle, *, transport: str = "wire", min_versions: dict[str, int] | None = None,
                 nonce: bytes | None = None, digests: bool = True, record: bool = False, grease: bool = True,
                 endpoint_factory: Callable[..., Endpoint] | None = None):
        if not isinstance(handle, PluginHandle) or handle.kind != self.kind:
            raise ValueError(f"{type(self).__name__} needs a {self.kind} PluginHandle")
        if transport not in ("wire", "inproc"):
            raise ValueError(f"transport {transport!r}")
        self.handle = handle
        self.descriptor = handle.descriptor
        self.transport = transport
        self.digests = digests
        self.min_versions = {k: int(v) for k, v in (min_versions or {}).items()}
        if any(v < 0 for v in self.min_versions.values()):
            raise ValueError("min_versions must be >= 0")
        self._nonce = nonce
        self.grease = grease
        self._ep = (endpoint_factory or self.endpoint_cls)(handle, transport=transport, digests=digests, grease=grease)
        self._w = xf.StreamWriter("session", keep=False)
        self._r = xf.StreamReader("session", role="responder")
        self.record = record
        self.sent = bytearray()        # the coordinator's eca.xf stream, every byte (record=True)
        self.received = bytearray()    # the component's eca.xf stream, every byte (record=True)
        self.frames_sent: list[bytes] = []       # v0-prototype JSON frames beside the streams
        self.frames_received: list[bytes] = []
        self.negotiated: dict[str, dict] | None = None
        self.transcript: str | None = None
        self.state = "new"             # new -> open -> closed, or failed
        self.calls = 0

    # -- identity
    @property
    def lineage(self) -> str:
        return self.handle.lineage

    # -- plumbing
    def _send(self, b: bytes) -> bytes:
        if self.record:
            self.sent += b
        return b

    def _recv(self, b: bytes) -> list:
        if self.record:
            self.received += b
        try:
            return self._r.feed(b)
        except xf.XFError as e:
            self.state = "failed"
            raise BoundaryError(e.code, f"component stream: {e.detail}") from e

    def _offers(self) -> list[dict]:
        cs = {self.peer_contract: [self.peer_version], "eca.xf": [XF_VERSION]}
        return _offer_list(cs, {n: self.min_versions.get(n, 1) for n in cs})

    def _send_error(self, e: xf.XFError) -> int:
        b = self._send(self._w.error(e.code, e.detail))
        self._w.take()
        if self._ep.state == "selected":
            self._ep.on_select(b)
        return len(b)

    def __enter__(self):
        if self.state == "new":
            self.open()
        return self

    def __exit__(self, *exc):
        self.close()

    def open(self) -> HandshakeReport:
        if self.state != "new":
            raise BoundaryError("E_STATE", f"open() in state {self.state}")
        t0 = _now()
        sent = received = 0
        try:
            hi = self._send(self._w.hello("initiator", self._nonce if self._nonce is not None else os.urandom(16),
                                          self._offers()))
            self._w.take()
            sent += len(hi)
            resp = self._ep.on_hello(hi)
            received += len(resp)
            msgs = self._recv(resp)
            if not msgs or msgs[0].get("t") != "HELLO":
                raise BoundaryError("E_UNEXPECTED", "the component did not answer with HELLO_R")
            hr = self._r.hello_bytes
            rest = [m for m in msgs[1:] if isinstance(m, dict) and m.get("t") in ("SELECT", "ERROR")]
            if not rest or rest[0]["t"] == "ERROR":
                # The component refused. Our own selection says which failure it is.
                try:
                    xf.select(xf.decode_message(hi), msgs[0])
                except xf.XFError as e:
                    raise BoundaryError(e.code, f"negotiation failed: {e.detail}") from e
                why = _error_name(rest[0]) if rest else "E_MISSING"
                raise BoundaryError(why, "the component refused the handshake: "
                                    + (rest[0]["detail"] if rest else "no SELECT_R"))
            select_r = rest[0]
            try:
                xf.check_select(hi, hr, select_r)
                if any(_is_value_or_defs(m) for m in msgs[1:]):
                    # nothing is acted on before the checks (SPEC 8.3 step 5); values
                    # cross only in call()/check(), with their envelope
                    raise xf.XFError("E_UNEXPECTED", "VALUE or DEFS during the handshake")
            except xf.XFError as e:
                sent += self._send_error(e)
                raise BoundaryError(e.code, f"SELECT_R rejected: {e.detail}") from e
            self._w.select(select_r["transcript"], select_r["choices"])
            if self.grease:
                _grease(self._w, hi[3:5])          # after SELECT_I: allowed anywhere after HELLO
            si = self._send(self._w.take())
            sent += len(si)
            back = self._ep.on_select(si)
            received += len(back)
            if back:
                got = self._recv(back)
                for m in got:
                    if isinstance(m, dict) and m.get("t") == "ERROR":
                        raise BoundaryError(_error_name(m), f"the component rejected SELECT_I: {m['detail']}")
                if any(_is_value_or_defs(m) for m in got):
                    e = xf.XFError("E_UNEXPECTED", "VALUE or DEFS during the handshake")
                    sent += self._send_error(e)
                    raise BoundaryError(e.code, e.detail)
        except BaseException:
            self.state = "failed"           # any failure, not only BoundaryError (review X-XF-4)
            raise
        self.negotiated = {c["contract"]: {"major": int(c["major"]), "label": c["label"]}
                           for c in select_r["choices"]}
        self.transcript = select_r["transcript"]
        self.state = "open"
        return HandshakeReport(dict(self.negotiated), self.transcript, sent, received, _now() - t0)

    def close(self) -> None:
        """Ends the session. The component instance is not closed: its
        PluginHandle owner decides that (one engine may serve many sessions)."""
        if self.state in ("new", "open"):
            self.state = "closed"

    def _require_open(self):
        if self.state != "open":
            raise BoundaryError("E_STATE", f"session state {self.state}: open() first"
                                if self.state == "new" else f"session state {self.state}")

    def _send_values(self, values: list[Value]):
        for v in values:
            if not isinstance(v, Value):
                raise TypeError(f"expected Value, got {type(v).__name__}")
        if self.transport == "wire":
            try:
                for v in values:
                    self._w.value(v, digest=self.digests)
            except xf.XFError as e:
                self._w.take()       # discard: inline VALUE records leave the stream state unchanged
                raise BoundaryError(e.code, f"input is not a valid eca.xf value: {e.detail}") from e
            return self._send(self._w.take())
        try:
            return [_deliver(v, self.digests) for v in values]
        except xf.XFError as e:
            raise BoundaryError(e.code, f"input is not a valid eca.xf value: {e.detail}") from e

    def _recv_values(self, payload, n: int) -> list[Value]:
        if self.transport == "wire":
            msgs = self._recv(payload)
            for m in msgs:
                if isinstance(m, dict) and m.get("t") == "ERROR":
                    raise BoundaryError(_error_name(m), f"component sent ERROR: {m['detail']}")
            values = [m for m in msgs if isinstance(m, Value)]
        else:
            values = list(payload)
        if len(values) != n:
            raise BoundaryError("E_MISSING" if len(values) < n else "E_UNEXPECTED",
                                f"{len(values)} values, the frame announced {n}")
        return values

    def _prov_checks(self, i: int, v: Value, op: str, origin: str) -> None:
        p = v.prov
        if p.producer != self.handle.id:
            raise BoundaryError("E_PRODUCER", f"output {i}: PROV.producer {p.producer} is not {self.handle.id}")
        if p.op != op:
            raise BoundaryError("E_OP", f"output {i}: PROV.op {p.op!r} is not the op called, {op!r}")
        if p.origin != origin:
            raise BoundaryError("E_ORIGIN", f"output {i}: PROV.origin {p.origin!r}, expected {origin!r}")

    @staticmethod
    def _lower(i: int, v: Value, limit: str, records: list) -> Value:
        """Lower the bound's derivation to `limit` (re-bounding: Rule 5.3 on
        BOUND and its ancestor VALUE)."""
        if derivation_rank(v.bound.derivation) <= derivation_rank(limit):
            return v
        d = xf.drop_not_copy_safe(v, changed={"bound"})
        dropped = [k for k in ("unknown", "bound.unknown") if v.extras.get(k) != d.extras.get(k)]
        records.append({"output": i, "from": v.bound.derivation, "to": limit,
                        "dropped_evidence": list(e if isinstance(e, str) else e.diag() for e in v.bound.evidence),
                        "dropped_unknown_in": dropped})
        return d.with_bound(Bound(**{**vars(d.bound), "derivation": limit}))


class EngineSession(_Session):
    """Coordinator side of a session with one engine."""
    kind = "engine"
    peer_contract = "eca.engine"
    peer_version = ENGINE_VERSION
    endpoint_cls = EngineEndpoint

    def __init__(self, handle: PluginHandle, *, transport: str = "wire", min_versions: dict[str, int] | None = None,
                 apply_cap: bool = True, nonce: bytes | None = None, digests: bool = True, record: bool = False,
                 grease: bool = True, endpoint_factory: Callable[..., Endpoint] | None = None,
                 evidence_dir: str | None = None):
        super().__init__(handle, transport=transport, min_versions=min_versions, nonce=nonce, digests=digests,
                         record=record, grease=grease, endpoint_factory=endpoint_factory)
        self.apply_cap = apply_cap
        self.evidence_dir = evidence_dir or EVIDENCE_DIR
        self._caps: dict[str, dict] = {}

    def cap_for(self, op: str) -> dict:
        """The derivation cap of `op`'s error model (eca.engine Rule 5.1), with
        the declared provenance honoured only when its evidence resolves
        (`resolve_evidence`). Resolved once per op and session (the log is
        append-only; a session started later sees later records)."""
        c = self._caps.get(op)
        if c is None:
            em = self.op_entry(op)["error_model"]
            declared = em.get("provenance", "claimed")
            c = {"family": em["family"], "provenance": declared, "provenance_used": declared}
            if declared != "claimed":
                ev = resolve_evidence(em.get("evidence"), component=self.handle.id,
                                      version=str((self.descriptor.get("implementation") or {}).get("version")),
                                      op=op, family=em["family"], log_dir=self.evidence_dir)
                c["evidence"] = ev
                if not ev["resolved"]:
                    c["provenance_used"] = "claimed"
            c["limit"] = derivation_cap(em["family"], c["provenance_used"])
            self._caps[op] = c
        return c

    @property
    def engine_id(self) -> str:
        return self.handle.id

    def op_entry(self, op: str) -> dict:
        for e in self.descriptor["operations"]:
            if e["op"] == op:
                return e
        raise BoundaryError("E_OP", f"engine {self.descriptor['name']} does not declare {op!r}")

    def call(self, op: str, inputs: list[Value], params: dict | None = None,
             ctx: ExecContext | None = None) -> CallReport:
        self._require_open()
        self.op_entry(op)                       # E_OP before anything is sent
        t0 = _now()
        inputs = list(inputs)
        for v in inputs:
            if not isinstance(v, Value):
                raise TypeError(f"expected Value, got {type(v).__name__}")
        digs = [_digest(v, f"input {k}") for k, v in enumerate(inputs)]   # recomputed, checked against caches
        ctx = ctx if ctx is not None else ExecContext()
        call = Call(op, inputs, dict(params or {}), ctx)
        env = call.envelope()
        env["inputs"] = digs
        frame = _frame({"envelope": env, "ctx": asdict(ctx)})
        payload = self._send_values(inputs)
        t1 = _now()
        out_frame, out_payload = self._ep.invoke(frame, payload)
        if self.record:
            self.frames_sent.append(frame)
            self.frames_received.append(out_frame)
        t2 = _now()
        resp = json.loads(out_frame)
        outputs = self._recv_values(out_payload, resp["n_outputs"])
        t3 = _now()
        lowered: list = []
        capd = self.cap_for(op)
        limit = capd["limit"]
        checked = []
        for i, v in enumerate(outputs):
            self._prov_checks(i, v, op, "engine-output")
            checked.append(self._lower(i, v, limit, lowered) if self.apply_cap else v)
        t4 = _now()
        self.calls += 1
        wire = self.transport == "wire"
        vb_to = len(payload) if wire else 0
        vb_from = len(out_payload) if wire else 0
        detail = {
            "transport": self.transport, "digests": self.digests, "call_index": self.calls,
            "cap": {"applied": self.apply_cap, **capd, "lowered": lowered},
            "frame_bytes_to": len(frame), "frame_bytes_from": len(out_frame),
            "value_bytes_to": vb_to, "value_bytes_from": vb_from,
            "endpoint_decode_ns": resp["endpoint_decode_ns"], "endpoint_encode_ns": resp["endpoint_encode_ns"],
            "check_ns": t4 - t3, "invoke_ns": t2 - t1,
        }
        return CallReport(checked, Usage(**resp["usage"]), t1 - t0, t3 - t2, resp["engine_ns"], t4 - t0,
                          len(frame) + vb_to, len(out_frame) + vb_from, detail)


class VerifierSession(_Session):
    """Coordinator side of a session with one verifier."""
    kind = "verifier"
    peer_contract = "eca.verifier"
    peer_version = VERIFIER_VERSION
    endpoint_cls = VerifierEndpoint

    def __init__(self, handle: PluginHandle, *, transport: str = "wire", min_versions: dict[str, int] | None = None,
                 nonce: bytes | None = None, apply_cap: bool = True, digests: bool = True, record: bool = False,
                 grease: bool = True, endpoint_factory: Callable[..., Endpoint] | None = None):
        super().__init__(handle, transport=transport, min_versions=min_versions, nonce=nonce, digests=digests,
                         record=record, grease=grease, endpoint_factory=endpoint_factory)
        self.apply_cap = apply_cap

    @property
    def verifier_id(self) -> str:
        return self.handle.id

    def check_entry(self, op: str, method: str | None = None) -> dict:
        for c in self.descriptor["checks"]:
            if c["op"] == op and (method is None or c["method"] == method):
                return c
        raise BoundaryError("E_OP", f"verifier {self.descriptor['name']} has no check for {op!r}"
                            + (f" with method {method!r}" if method else ""))

    def check(self, op: str, candidate: Value, inputs: list[Value], *, method: str | None = None,
              extra: dict[str, list[Value]] | None = None, params: dict | None = None) -> CheckReport:
        self._require_open()
        entry = self.check_entry(op, method)
        t0 = _now()
        inputs = list(inputs)
        extra = {k: list(v) for k, v in (extra or {}).items()}
        names = sorted(extra)
        values = [candidate] + inputs + [x for k in names for x in extra[k]]
        for v in values:
            if not isinstance(v, Value):
                raise TypeError(f"expected Value, got {type(v).__name__}")
        cand_digest = _digest(candidate, "candidate")      # recomputed, checked against caches
        frame = (_frame({"check": {
            "contract": CHECK_CONTRACT, "version": CHECK_VERSION, "op": op, "method": entry["method"],
            "params": dict(params or {}), "candidate": cand_digest,
            "inputs": [_digest(v, "input") for v in inputs],
            "extra": {k: [_digest(v, f"extra {k}") for v in extra[k]] for k in names}}}))
        payload = self._send_values(values)
        t1 = _now()
        out_frame, out_payload = self._ep.invoke(frame, payload)
        if self.record:
            self.frames_sent.append(frame)
            self.frames_received.append(out_frame)
        t2 = _now()
        resp = json.loads(out_frame)
        [est] = self._recv_values(out_payload, 1)
        t3 = _now()
        self._prov_checks(0, est, op, "verifier-output")
        if xf.value_digest(est) != cand_digest:
            raise BoundaryError("E_DIGEST", "the established value's REPR and DATA differ from the candidate's")
        verdict = resp["verdict"]
        if verdict not in xf.VERDICTS:
            raise BoundaryError("E_DOMAIN", f"verdict {verdict!r}")
        lowered: list = []
        if self.apply_cap:
            est = self._lower(0, est, entry["derivation"], lowered)
        t4 = _now()
        self.calls += 1
        wire = self.transport == "wire"
        vb_to = len(payload) if wire else 0
        vb_from = len(out_payload) if wire else 0
        detail = {
            "transport": self.transport, "digests": self.digests, "method": entry["method"],
            "verifier_detail": resp.get("detail"), "call_index": self.calls,
            "cap": {"applied": self.apply_cap, "limit": entry["derivation"], "lowered": lowered},
            "frame_bytes_to": len(frame), "frame_bytes_from": len(out_frame),
            "value_bytes_to": vb_to, "value_bytes_from": vb_from,
            "endpoint_decode_ns": resp["endpoint_decode_ns"], "endpoint_encode_ns": resp["endpoint_encode_ns"],
            "check_ns": t4 - t3, "invoke_ns": t2 - t1,
        }
        return CheckReport(est, verdict, Usage(**resp["usage"]), t1 - t0, t3 - t2, resp["verifier_ns"], t4 - t0,
                           len(frame) + vb_to, len(out_frame) + vb_from, detail)
