"""The replay log: log only what cannot be replayed (DESIGN.md section 9;
eca.req 2.6 `replayable`; eca.engine section 7).

For every engine call of the request the log keeps the metadata that
re-executing it needs: engine id, `implementation.version` and lineage, op,
params, input digests, the seed for `seed` / `seed+version` ops, the virtual
device time and the request id the call saw. Values are logged in full only
where nothing could reproduce them:
- the program's inputs and any literal value a policy supplied;
- the outputs of `log-required` calls that are ANCESTORS of the committed
  value (physical noise cannot be re-drawn). A log-required output that the
  committed value does not depend on is not logged (digests only).

`replay(log, registry)` re-executes the committed value's ancestor calls in
order through `eca.boundary` sessions (version handshake included), takes
logged outputs where they exist, checks every output digest against the log,
and returns the committed value: its data bit for bit, with the committed
bound and provenance. It refuses (ReplayError) when the descriptor's replay
property cannot reproduce a call: `seed+version` needs the same
implementation version, `seed` the same lineage, `log-required` a logged
output, `none` is never replayable.

Integrity: the log's digests are unkeyed SHA-256 (eca.xf 6.6). They detect
accidental corruption of the log and of re-executed outputs. They do not
detect deliberate modification of the log: whoever can rewrite it can
recompute them. Authenticity would need a MAC or signature (nothing here
claims it).

Format: a JSON-serializable dict (`ReplayLog.to_json()`), contract name
`eca.replay` v0-prototype (no draft covers replay logs).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from eca.boundary import EngineSession
from eca.contracts import xf
from eca.core.value import Value
from eca.engines.api import ExecContext

CONTRACT = "eca.replay"
VERSION = {"major": 0, "label": "v0-prototype"}
FILE_OFFERS = [{"contract": "eca.xf", "min": 1, "versions": [dict(xf.WRITE_VERSION)]}]


class ReplayError(Exception):
    pass


def encode_values(values: list[Value]) -> str:
    """Values as one eca.xf file stream, hex (JSON-safe)."""
    w = xf.StreamWriter("file")
    w.hello("file", bytes(16), FILE_OFFERS)
    for v in values:
        w.value(v, digest=True)
    return w.getvalue().hex()


def decode_values(hexstream: str) -> list[Value]:
    r = xf.StreamReader("file", copy=True)
    msgs = r.feed(bytes.fromhex(hexstream))
    r.close()
    return [m for m in msgs if isinstance(m, Value)]


@dataclass
class ReplayEntry:
    index: int
    step: int
    position: int
    engine: str
    version: str
    lineage: str
    op: str
    params: dict
    inputs: list[str]
    outputs: list[str]
    replay: str
    seed: int | None
    device_time_ns: int
    request_id: str
    ancestor: bool = False
    logged_outputs: str | None = None      # hex eca.xf stream, log-required ancestors only
    fallback: bool = False


@dataclass
class ReplayLog:
    request_id: str
    op: str
    entries: list[ReplayEntry]
    values: str | None                     # program inputs and literals (hex eca.xf stream)
    committed: dict | None                 # {'entry', 'output', 'digest', 'value': diag VALUE without data}
    contract: str = CONTRACT
    version: dict = field(default_factory=lambda: dict(VERSION))

    def to_json(self) -> dict:
        return {"contract": self.contract, "version": self.version, "request_id": self.request_id, "op": self.op,
                "values": self.values, "committed": self.committed, "entries": [asdict(e) for e in self.entries]}

    @staticmethod
    def from_json(d: dict) -> "ReplayLog":
        if d.get("contract") != CONTRACT or d.get("version") != VERSION:
            raise ReplayError(f"not an {CONTRACT} {VERSION['label']} log")
        return ReplayLog(d["request_id"], d["op"], [ReplayEntry(**e) for e in d["entries"]], d["values"],
                         d["committed"])

    def dumps(self) -> str:
        return json.dumps(self.to_json(), sort_keys=True)

    @property
    def logged_bytes(self) -> int:
        n = len(self.values or "") // 2
        return n + sum(len(e.logged_outputs or "") // 2 for e in self.entries)


def _ancestors(calls, start: int) -> set[int]:
    """Indices of the calls the output of call `start` depends on (itself
    included): for each input digest, the latest earlier call producing it."""
    out = set()
    todo = [start]
    while todo:
        i = todo.pop()
        if i in out:
            continue
        out.add(i)
        for d in calls[i].inputs:
            for j in range(i - 1, -1, -1):
                if any(o.digest() == d for o in calls[j].outputs):
                    todo.append(j)
                    break
    return out


def build(mech, committed: Value | None, program_inputs: list[Value]) -> ReplayLog:
    """The log of one finished request (`mech`: the Mechanism)."""
    calls = mech.calls
    rec = None if mech.commit is None else mech.commit.record
    anc: set[int] = set()
    cinfo = None
    if committed is not None and rec is not None and rec.call is not None:
        ci, co = rec.call
        anc = _ancestors(calls, ci)
        diag = xf.value_to_msg(committed)
        diag.pop("data", None)
        diag.pop("digest", None)
        cinfo = {"entry": ci, "output": co, "digest": committed.digest(), "value": diag}
    lits: dict[str, Value] = {}
    for c in calls:
        if c.index in anc:
            lits.update(c.literal_inputs)
    vals = list(program_inputs) + [v for d, v in lits.items() if d not in {x.digest() for x in program_inputs}]
    entries = []
    for c in calls:
        a = c.index in anc
        logged = encode_values(c.outputs) if (a and c.replay == "log-required") else None
        entries.append(ReplayEntry(c.index, c.step, c.position, c.engine, c.version, c.lineage, c.op,
                                   dict(c.params), list(c.inputs), [o.digest() for o in c.outputs], c.replay,
                                   c.seed, int(c.device_time_ns), c.request_id, a, logged, c.fallback))
    return ReplayLog(mech.request_id, mech.op, entries, encode_values(vals) if vals else None, cinfo)


def replay(log: ReplayLog | dict, registry, *, inputs: list[Value] | None = None,
           transport: str = "wire") -> Value:
    """Re-execute the committed value's ancestors; return the committed value
    (data bit for bit, committed bound and provenance)."""
    if isinstance(log, dict):
        log = ReplayLog.from_json(log)
    if log.committed is None:
        raise ReplayError("the request committed no value")
    store: dict[str, Value] = {}
    for v in (decode_values(log.values) if log.values else []):
        store[v.digest()] = v
    for v in inputs or []:
        store[v.digest()] = v
    sessions: dict[str, EngineSession] = {}
    ci = int(log.committed["entry"])
    for e in sorted((x for x in log.entries if x.ancestor), key=lambda x: x.index):
        if e.logged_outputs is not None:
            outs = decode_values(e.logged_outputs)
        else:
            outs = _reexecute(e, registry, store, sessions, transport)
        got = [o.digest() for o in outs]
        if got != e.outputs:
            raise ReplayError(f"call {e.index} ({e.op} on {e.engine}): outputs {got} differ from the log {e.outputs}")
        for o in outs:
            store[o.digest()] = o
    for s in sessions.values():
        s.close()
    target = next(x for x in log.entries if x.index == ci)
    d = target.outputs[int(log.committed["output"])]
    if d != log.committed["digest"] or d not in store:
        raise ReplayError("the committed value was not reproduced")
    data_hex = xf.value_to_msg(store[d])["data"]
    msg = dict(log.committed["value"], data=data_hex)
    v = xf.msg_to_value(msg)
    if v.digest() != d:
        raise ReplayError("the rebuilt committed value's digest differs")
    return v


def _reexecute(e: ReplayEntry, registry, store, sessions, transport) -> list[Value]:
    h = registry.engines.get(e.engine)
    if h is None:
        raise ReplayError(f"call {e.index}: engine {e.engine} is not in the registry")
    impl = h.descriptor["implementation"]
    if e.replay == "seed+version" and impl["version"] != e.version:
        raise ReplayError(f"call {e.index}: seed+version replay needs version {e.version}, registry has {impl['version']}")
    if e.replay == "seed" and impl["lineage"] != e.lineage:
        raise ReplayError(f"call {e.index}: seed replay needs lineage {e.lineage}")
    if e.replay == "log-required":
        raise ReplayError(f"call {e.index}: log-required output was not logged")
    if e.replay not in ("seed", "seed+version"):
        raise ReplayError(f"call {e.index}: replay {e.replay!r} cannot be reproduced")
    missing = [d for d in e.inputs if d not in store]
    if missing:
        raise ReplayError(f"call {e.index}: inputs {missing} are neither logged nor reproduced")
    s = sessions.get(e.engine)
    if s is None:
        s = EngineSession(h, transport=transport)
        s.open()
        sessions[e.engine] = s
    rep = s.call(e.op, [store[d] for d in e.inputs], dict(e.params),
                 ExecContext(seed=e.seed, device_time_ns=e.device_time_ns, request_id=e.request_id))
    return list(rep.outputs)
