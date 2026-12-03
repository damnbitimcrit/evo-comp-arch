"""EXPERIMENT CONFIGURATION: how the first hybrid's results become cost-model
evidence (eca/costmodel.py), and how the coordinator's refine ladder names
that evidence. This file may name engines; architecture code never does.

Review H-F1: an entry's conditions must be COMPLETE. Every engine parameter
a run held fixed is taken from the engine's own descriptor for the run's
configuration (the analog plug-in's `advisory.datasheet`, all of it: converter
bits, stuck-cell rate, program-verify, drift, output range ...), not restated
by hand. Review H-F2: one mix vocabulary. The sweep's mix ids ("analog-ir",
"ir/f16", ...) are the vocabulary; `MIX_IDS` maps an engine (descriptor name)
in a strategy role to the mix id whose evidence speaks for it.

Engine parameters are namespaced by the engine's descriptor name
("analog.sigma_prog"), on both sides: `datasheet_params` here, and the refine
strategy's request features (eca/coordinator/strategies/refine.py).

Results written before the sweep recorded its configuration (the committed
`hybrid-sweep-*.json`) do not carry the method or the full datasheet. For
them this module uses `LEGACY_METHOD` and re-derives the datasheet from the
analog plug-in with the run's recorded overrides. That is valid because
neither the analog engine nor kernel.py changed between the commit that
produced those results and the commits that defined their defaults
[computed: `git log` of eca/emulators/analog/engine.py (last change d5efb40)
and experiments/hybrid/kernel.py (last change e2b3648), both before the sweep
results' commits ab6a563 and 39097d7].
"""
from __future__ import annotations

import functools
import json

from eca.costmodel import CostModel, from_hybrid_sweep, vehicle_id

from .bridge import analog_engine
from .kernel import U64, method_config

# Role of an engine in the refine strategy's ladder: it supplies x0 and every
# correction of classical refinement whose residual and update are binary64.
# That is the sweep's 'ir' family of variants.
ROLE_IR = "ir"

# (engine descriptor name, role) -> the sweep's mix id.
MIX_IDS = {
    ("analog", ROLE_IR): "analog-ir",
    ("fp16", ROLE_IR): "ir/f16",
    ("bf16", ROLE_IR): "ir/bf16",
    ("fp32", ROLE_IR): "ir/f32",
}

# The method of the committed sweeps: kernel.run's defaults, which did not
# change between their commit and the sweeps (module docstring).
LEGACY_METHOD = {"maxit": 50, "stagnation": 0.9, "gmres_maxit": 30, "gmres_rtol": 1e-6, "range_fit": False}

ANALOG_VARIANTS = ("seed-ir", "seed-gmres-ir", "analog-ir")
LU_VARIANTS = ("ir", "seed-ir", "gmres-ir", "seed-gmres-ir")
LOWFLOAT_ENGINE = {"f16": "fp16", "bf16": "bf16", "f32": "fp32"}


def family_id(family: str) -> str:
    """Workload family id of the ref-impl development problems
    (experiments/hybrid/problems.py)."""
    return f"ref-impl-dev/{family}"


def datasheet_params(descriptor: dict) -> dict:
    """An engine's stated parameters, namespaced by its name."""
    ds = descriptor.get("advisory", {}).get("datasheet", {}) or {}
    return {f"{descriptor['name']}.{k}": v for k, v in ds.items()}


@functools.lru_cache(maxsize=64)
def _analog_descriptor(cfg_json: str) -> dict:
    return analog_engine(json.loads(cfg_json), 0).handle.descriptor


@functools.lru_cache(maxsize=16)
def _lowfloat_descriptor(fmt: str) -> dict:
    import os

    from eca.engines.loader import load_manifest

    from .bridge import EMU
    return load_manifest(os.path.join(EMU, "lowfloat", f"{LOWFLOAT_ENGINE[fmt]}.plugin.json"), None).descriptor


def _variant_label(r: dict) -> str:
    return r.get("label") or r["variant"]


def mix_id(r: dict) -> str:
    label = _variant_label(r)
    return label if r["fmt"] in ("f64", "none") else f"{label}/{r['fmt']}"


def conditions_of(r: dict, meta: dict | None = None) -> dict:
    """What one run of the hybrid held fixed: mix id, the full stated
    parameters of every engine in it, emulation, and the method."""
    v = r["variant"]
    descs = []
    if v in ANALOG_VARIANTS:
        descs.append(_analog_descriptor(json.dumps(r.get("noise") or {}, sort_keys=True)))
    if v in LU_VARIANTS:
        descs.append(_lowfloat_descriptor(r["fmt"]))
    params: dict = {}
    for d in descs:
        params.update(datasheet_params(d))
    # Results that recorded the datasheet they ran under (sweep.py meta
    # `config.analog_datasheet`, keyed by sigma_prog) are taken at their word
    # over a re-derivation from today's plug-in.
    recorded = ((meta or {}).get("config") or {}).get("analog_datasheet") or {}
    if v in ANALOG_VARIANTS and r.get("sigma_prog") is not None and f"{r['sigma_prog']:g}" in recorded:
        name = descs[0]["name"]
        params = {k: val for k, val in params.items() if not k.startswith(f"{name}.")}
        params.update({f"{name}.{k}": val for k, val in recorded[f"{r['sigma_prog']:g}"].items()})
    # fp64 runs binary64 LAPACK through NumPy on the host: no emulated engine.
    emulated = any(str(d.get("substrate", "")).startswith("emulator:") for d in descs)
    method = dict(r.get("config") or method_config(v, tol=None, n=r["n"], **LEGACY_METHOD))
    if method.get("tol") == 16 * r["n"] * U64:
        method["tol"] = "16*n*2^-53"
    return {"mix": mix_id(r), "engine_params": params, "emulated": emulated, "method": method}


def build(results: dict, source: str) -> CostModel:
    """A cost model from a sweep's (or the follow-up's) results JSON."""
    meta = results["meta"]
    return from_hybrid_sweep(results, source, conditions_of=lambda r: conditions_of(r, meta),
                             workload_family=family_id(meta["grid"].get("family", "general")),
                             vehicle=vehicle_id(meta["python"], meta["numpy"]))


def load(path: str) -> CostModel:
    with open(path) as f:
        return build(json.load(f), path)
