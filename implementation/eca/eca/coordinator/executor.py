"""The coordinator's only path to engines and verifiers: `eca.boundary`
sessions, opened lazily, one per component per request (version handshake
first, with the request's `min_versions` as floors), then values as eca.xf
records.

The executor does I/O and keeps what the run report needs (handshake
reports, per-call CallReport/CheckReport timings and bytes). It makes no
decision: the mechanism (`protocol.py`) decides what may run, the policy what
should. It learns everything about a component from the registry's
descriptors; it never names an engine.

Prototype limits: sessions are in-process (eca.boundary); times are Python
`perf_counter_ns` times measured around Python calls, not engine times.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from eca.boundary import CallReport, CheckReport, EngineSession, HandshakeReport, VerifierSession
from eca.engines.api import ExecContext
from eca.engines.loader import PluginHandle, Registry
from eca.core.value import Value


@dataclass
class BoundaryRecord:
    """One boundary crossing, as measured (beside the model cost the
    mechanism charged for it)."""
    kind: str                 # 'engine' | 'verifier'
    component: str            # descriptor id
    name: str
    op: str
    method: str | None
    step: int                 # mechanism step index (-1: none)
    call: int                 # call index inside the step
    encode_ns: int
    decode_ns: int
    component_ns: int
    total_ns: int
    bytes_to: int
    bytes_from: int
    energy_proxy_j: float     # as the component reported it (PROXY)
    wall_ns: int              # as the component reported it
    model: dict = field(default_factory=dict)    # the cost-model bound charged (filled by the mechanism)
    detail: dict = field(default_factory=dict)
    # The payload bytes the mechanism charged for this crossing (op sizes x
    # declared etype widths, protocol.call_transfer_bytes /
    # check_transfer_bytes); `bytes_to` + `bytes_from` are the bytes the
    # prototype's transport actually moved (eca.xf encoding and JSON frames
    # included; 0 value bytes in-process). Filled by the mechanism.
    transfer_model_bytes: float | None = None


class SessionExecutor:
    def __init__(self, registry: Registry, *, transport: str = "wire", min_versions: dict | None = None,
                 digests: bool = True):
        self.registry = registry
        self.transport = transport
        self.min_versions = {k: int(v) for k, v in (min_versions or {}).items()}
        self.digests = digests
        self._esessions: dict[str, EngineSession] = {}
        self._vsessions: dict[str, VerifierSession] = {}
        self.handshakes: list[dict] = []
        self.records: list[BoundaryRecord] = []

    # ---------------------------------------------------------- descriptors --
    def engine(self, engine_id: str) -> PluginHandle:
        try:
            return self.registry.engines[engine_id]
        except KeyError:
            raise KeyError(f"no engine with id {engine_id} in the registry") from None

    def verifier(self, verifier_id: str) -> PluginHandle:
        try:
            return self.registry.verifiers[verifier_id]
        except KeyError:
            raise KeyError(f"no verifier with id {verifier_id} in the registry") from None

    def engine_entry(self, engine_id: str, op: str) -> dict:
        for e in self.engine(engine_id).descriptor["operations"]:
            if e["op"] == op:
                return e
        raise KeyError(f"engine {engine_id} does not declare {op}")

    def check_entry(self, verifier_id: str, op: str, method: str | None) -> dict:
        for c in self.verifier(verifier_id).descriptor["checks"]:
            if c["op"] == op and (method is None or c["method"] == method):
                return c
        raise KeyError(f"verifier {verifier_id} has no check for {op} {method or ''}")

    # ------------------------------------------------------------- sessions --
    def _hs(self, kind: str, h: PluginHandle, rep: HandshakeReport) -> None:
        self.handshakes.append({"kind": kind, "component": h.id, "name": h.descriptor["name"],
                                "negotiated": rep.negotiated, "transcript": rep.transcript,
                                "bytes_sent": rep.bytes_sent, "bytes_received": rep.bytes_received, "ns": rep.ns})

    def _engine_session(self, engine_id: str) -> EngineSession:
        s = self._esessions.get(engine_id)
        if s is None:
            h = self.engine(engine_id)
            s = EngineSession(h, transport=self.transport, min_versions=self.min_versions, digests=self.digests)
            self._hs("engine", h, s.open())
            self._esessions[engine_id] = s
        return s

    def _verifier_session(self, verifier_id: str) -> VerifierSession:
        s = self._vsessions.get(verifier_id)
        if s is None:
            h = self.verifier(verifier_id)
            s = VerifierSession(h, transport=self.transport, min_versions=self.min_versions, digests=self.digests)
            self._hs("verifier", h, s.open())
            self._vsessions[verifier_id] = s
        return s

    def versions_used(self) -> dict[str, list[dict]]:
        """Every contract version negotiated on a link that carried this
        request's values (eca.req 2.13)."""
        out: dict[str, list[dict]] = {}
        for hs in self.handshakes:
            for c, v in hs["negotiated"].items():
                lst = out.setdefault(c, [])
                if v not in lst:
                    lst.append(dict(v))
        return out

    def domains_used(self) -> list[str]:
        doms = []
        for hs in self.handshakes:
            h = self.engine(hs["component"]) if hs["kind"] == "engine" else self.verifier(hs["component"])
            d = h.descriptor["trust_domain"]
            if d not in doms:
                doms.append(d)
        return doms

    # ---------------------------------------------------------------- calls --
    def call(self, engine_id: str, op: str, inputs: list[Value], params: dict, ctx: ExecContext,
             *, step: int = -1, call: int = 0) -> tuple[CallReport, BoundaryRecord]:
        s = self._engine_session(engine_id)
        rep = s.call(op, inputs, params, ctx)
        rec = BoundaryRecord("engine", engine_id, s.descriptor["name"], op, None, step, call, rep.encode_ns,
                             rep.decode_ns, rep.engine_ns, rep.total_ns, rep.bytes_to_engine, rep.bytes_from_engine,
                             float(rep.usage.energy_proxy_j), int(rep.usage.wall_ns),
                             detail={"cap": rep.detail.get("cap"), "usage_detail": dict(rep.usage.detail or {})})
        self.records.append(rec)
        return rep, rec

    def check(self, verifier_id: str, op: str, candidate: Value, inputs: list[Value], *, method: str | None,
              extra: dict | None = None, params: dict | None = None, step: int = -1
              ) -> tuple[CheckReport, BoundaryRecord]:
        s = self._verifier_session(verifier_id)
        rep = s.check(op, candidate, inputs, method=method, extra=extra, params=params)
        rec = BoundaryRecord("verifier", verifier_id, s.descriptor["name"], op, rep.detail.get("method"), step, 0,
                             rep.encode_ns, rep.decode_ns, rep.verifier_ns, rep.total_ns, rep.bytes_to, rep.bytes_from,
                             float(rep.usage.energy_proxy_j), int(rep.usage.wall_ns),
                             detail={"verdict": rep.verdict, "cap": rep.detail.get("cap")})
        self.records.append(rec)
        return rep, rec

    def close(self) -> None:
        for s in list(self._esessions.values()) + list(self._vsessions.values()):
            s.close()
