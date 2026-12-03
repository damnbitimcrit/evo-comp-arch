"""The first hybrid through the coordinator (eca.spec.coordinator draft.4,
composite engine steps, the refine strategy), with exp-framework's
linear-solve verifier as the check, and a bit-for-bit comparison with the bare
kernel (experiments/hybrid/kernel.py).

This file is EXPERIMENT CONFIGURATION: it may name engines (which plug-ins
are registered for a variant, the analog noise parameters, the delta_defect
assumption). The coordinator and its strategies never name an engine.

Requirement used (eca.req draft.1):
- accuracy: sense backward, abs, max norm, tensor, eps = 16 n 2^-53 x
  max(||A||_inf, ||b||_inf) (HPL-MxP's acceptance threshold expressed as the
  absolute backward perturbations eca.xf's backward bound carries);
- reliability 0.999; on_unmet best_effort_with_bounds; deadline 600 s (the
  plug-ins' cost models are generous claimed bounds);
- acceptable_uncertainty.min_derivation 'claimed', because delta_fault is
  'claimed' by default and SAT-ACC step 8 takes the weaker of the two
  (friction F-C18): stated, not hidden.
"""
from __future__ import annotations

import os
import time

import numpy as np

from eca.coordinator import Coordinator, Request
from eca.coordinator.policy import DefaultPolicy
from eca.coordinator.strategies.direct import DirectStrategy
from eca.coordinator.strategies.refine import RefineStrategy
from eca.core.value import f64_value
from eca.engines.loader import Registry, load_manifest
from eca.verifiers.external import register_expfw_linsolve

EMU = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "eca", "emulators")
U64 = 2.0 ** -53
DELTA_DEFECT = {"delta": 1e-6, "justification": (
    "EXPERIMENT CONFIGURATION: no mutation-test evidence of this verifier lineage's defect rate is cited "
    "yet; 1e-6 is an assumption made to run the first hybrid, not evidence (D-formal-31: it never defaults to 0)")}

LADDERS = {
    "analog-ir": ["analog/analog.plugin.json"],
    "ir/f16": ["lowfloat/fp16.plugin.json"],
    "ir/f32": ["lowfloat/fp32.plugin.json"],
    "adaptive": ["analog/analog.plugin.json", "lowfloat/fp16.plugin.json", "lowfloat/fp32.plugin.json"],
}
FALLBACK = "digital64/digital64.plugin.json"          # this experiment's fallback (D-ref-impl-02 amendment 1)


def registry(variant: str, analog_config: dict | None, analog_seed: int, workdir: str) -> Registry:
    reg = Registry()
    for rel in LADDERS[variant] + [FALLBACK]:
        cfg = None
        if rel.startswith("analog/"):
            cfg = dict(analog_config or {})
            cfg["seed"] = int(analog_seed)
        reg.register(load_manifest(os.path.join(EMU, rel), cfg))
    register_expfw_linsolve(reg, os.path.join(workdir, "expfw"))
    return reg


def requirement(problem) -> dict:
    A, b, n = problem.A, problem.b, problem.n
    nA = float(np.max(np.sum(np.abs(A), axis=1)))
    nb = float(np.max(np.abs(b)))
    eps = 16 * n * U64 * max(nA, nb)
    return {"contract": "eca.req", "version": {"major": 1, "label": "draft.1"},
            "accuracy": {"mode": "abs", "sense": "backward", "norm": "max", "gran": "tensor", "eps": eps},
            "reliability": 0.999, "deadline": {"ns": 600_000_000_000, "kind": "hard"},
            "acceptable_uncertainty": {"min_derivation": "claimed"},
            "on_unmet": "best_effort_with_bounds"}


def run(problem, variant: str, *, analog_config: dict | None = None, analog_seed: int = 0,
        workdir: str = "/tmp", transport: str = "wire", costmodel=None, kappa_hint=None,
        kappa_norm: str | None = None, workload_family: str | None = None, mix_ids: dict | None = None) -> dict:
    """With `costmodel` (experiments/hybrid/evidence.py), the ladder is ordered
    by matching evidence; the program states what it knows about its problem:
    `kappa_hint` with its `kappa_norm` and the `workload_family`
    (evidence.family_id). `mix_ids` defaults to evidence.MIX_IDS."""
    reg = registry(variant, analog_config, analog_seed, workdir)
    if mix_ids is None:
        from .evidence import MIX_IDS
        mix_ids = MIX_IDS
    strategy = RefineStrategy(costmodel=costmodel, kappa_hint=kappa_hint, kappa_norm=kappa_norm,
                              workload_family=workload_family, mix_ids=mix_ids)
    co = Coordinator(reg, policy=DefaultPolicy([strategy, DirectStrategy()]), transport=transport,
                     verifier_defect={h.lineage: DELTA_DEFECT for h in reg.verifiers.values()})
    req = Request(requirement(problem), "linalg.solve", [f64_value(problem.A), f64_value(problem.b)],
                  request_id=f"hybrid-{variant}-{problem.n}-{problem.kappa_target:g}-{problem.seed}",
                  assume=("square", "nonsingular"))   # the program knows: A is built from a nonsingular SVD
    t = time.perf_counter_ns()
    out = co.submit(req)
    wall = time.perf_counter_ns() - t
    x = out.result.denote() if out.result is not None else None
    recs = out.stats.get("boundary", out.stats.get("records", []))
    return {"variant": variant, "status": out.document["status"], "unmet": out.document.get("unmet", []),
            "x": x, "forward_error": None if x is None else problem.forward_error(x),
            "trace": strategy.trace, "ladder_source": strategy.ladder_source, "wall_s": wall / 1e9,
            "stats": out.stats, "outcome": out.document, "boundary_records": recs}
