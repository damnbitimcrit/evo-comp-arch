"""The engine side of the waist.

An engine is anything that implements operations from the eca.engine operation
registry (or `x-<vendor>.` operations) and announces itself with an eca.engine
1.0.0-draft.1 descriptor. The coordinator never imports an engine by name: it
learns engines only from descriptors registered at runtime (see `loader.py`).

What an engine receives and returns are `eca.core.value.Value`s, which cross
the boundary through an `eca.boundary.EngineSession` (version handshake first,
then eca.xf values). The operation name and its parameters travel in a
**v0-prototype invocation envelope** (`Call`), because no draft contract yet
defines how an operation is invoked (eca.engine open issue E-O2). See
architecture/proposals/2026-11-30-ref-impl-contract-friction.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from eca.core.value import Value

INVOKE_CONTRACT = "eca.invoke"
INVOKE_VERSION = {"major": 0, "label": "v0-prototype"}


@dataclass
class ExecContext:
    """Per-call context supplied by the coordinator.

    `seed`: for operations whose descriptor says replay = seed or seed+version,
    the coordinator chooses the seed (fresh per candidate, R-SELECT item 2)
    and the engine records it in the output's PROV.SEED.
    `device_time_ns`: the coordinator's virtual clock, for engines whose
    behaviour depends on time (analog drift). Virtual, so that runs replay.
    `request_id`: opaque, for logs."""
    seed: int | None = None
    device_time_ns: int = 0
    request_id: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Call:
    """v0-prototype invocation envelope (not an adopted contract)."""
    op: str
    inputs: list[Value]
    params: dict[str, Any] = field(default_factory=dict)
    ctx: ExecContext = field(default_factory=ExecContext)

    def envelope(self) -> dict:
        return {"contract": INVOKE_CONTRACT, "version": INVOKE_VERSION, "op": self.op,
                "params": self.params, "inputs": [v.digest() for v in self.inputs]}


@dataclass
class Usage:
    """What one execution actually used, as the engine observed it.

    These are observations, reported beside the descriptor's a-priori cost
    model; the coordinator's guards use the cost model (so its decisions do
    not depend on timing), and the measurement log records both."""
    wall_ns: int = 0
    energy_proxy_j: float = 0.0       # PROXY: see the engine's README for the model
    conversions: int = 0              # DAC/ADC or representation conversions
    bytes_in: int = 0
    bytes_out: int = 0
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class Result:
    outputs: list[Value]
    usage: Usage = field(default_factory=Usage)


class Engine:
    """Base class for engine implementations (emulators or drivers).

    Subclasses set nothing about themselves in code that the coordinator
    reads: everything the coordinator may know is in `self.descriptor`."""

    def __init__(self, descriptor: dict, config: dict | None = None):
        self.descriptor = descriptor
        self.config = dict(config or {})

    @property
    def id(self) -> str:
        return self.descriptor["id"]

    def operations(self) -> list[dict]:
        return self.descriptor["operations"]

    def op_entry(self, op: str) -> dict:
        for e in self.descriptor["operations"]:
            if e["op"] == op:
                return e
        raise KeyError(f"engine {self.descriptor['name']} does not implement {op}")

    def execute(self, call: Call) -> Result:  # pragma: no cover - abstract
        raise NotImplementedError

    def close(self) -> None:
        pass
