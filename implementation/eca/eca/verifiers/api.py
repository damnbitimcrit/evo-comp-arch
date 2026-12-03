"""The verifier side of the waist (eca.verifier 1.0.0-draft.1).

A verifier takes a candidate value, the inputs it was computed from, and
whatever its check `needs` (`inputs`, `factorization`, `reexecution`, `seed`),
and returns a value with the same REPR and DATA whose BOUND the verifier
*itself established*, without relying on any claim by the producer
(SPEC section 1). If it cannot establish a useful bound it returns kind
`unknown`; it never fails silently.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from eca.core.value import Value
from eca.engines.api import Usage


@dataclass
class CheckRequest:
    op: str
    candidate: Value
    inputs: list[Value]
    method: str
    # Values the check needs beyond the inputs, by name: e.g.
    # {"factorization": [L, U, perm]} or {"approx_inverse": [R]}.
    extra: dict[str, list[Value]] = field(default_factory=dict)
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class CheckResult:
    established: Value              # PROV.origin = verifier-output, producer = verifier id
    verdict: str                    # 'pass': established bound implies the candidate's claim; else 'fail'
    usage: Usage = field(default_factory=Usage)
    detail: dict[str, Any] = field(default_factory=dict)


class Verifier:
    def __init__(self, descriptor: dict, config: dict | None = None):
        self.descriptor = descriptor
        self.config = dict(config or {})

    @property
    def id(self) -> str:
        return self.descriptor["id"]

    def check_entry(self, op: str, method: str | None = None) -> dict:
        for c in self.descriptor["checks"]:
            if c["op"] == op and (method is None or c["method"] == method):
                return c
        raise KeyError(f"verifier {self.descriptor['name']} has no check for {op} {method or ''}")

    def check(self, req: CheckRequest) -> CheckResult:  # pragma: no cover - abstract
        raise NotImplementedError
