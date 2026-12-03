"""Registering verifiers written by other workstreams.

The Experimental framework session's linear-solve verifier is vendored
unchanged in `eca/vendor/expfw_59bee8c/` (see its README). Its plug-in
directory names a `descriptor.json` it does not contain, so this module writes
a manifest at run time into a temporary directory, with:
- the descriptor produced by exp-framework's own
  `sq0h.verifiers.linsolve.descriptor()` (ref-impl writes no claim about
  their verifier);
- the binding pointing, by absolute path, at their unchanged `verifier.py`.

Nothing here decides independence: that is derived per fault model by
`eca.verifiers.independence` (D-ref-impl-01).
"""
from __future__ import annotations

import importlib
import json
import os
import sys
import tempfile

from eca.engines.loader import PluginHandle, Registry, load_manifest

EXPFW_COMMIT = "59bee8cd46b780280f516f713b2897cf6ee29e91"
EXPFW_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "vendor", "expfw_59bee8c")
HARNESS = os.path.join(EXPFW_ROOT, "implementation", "harness")
PLUGIN_DIR = os.path.join(HARNESS, "plugins", "sq0h-linsolve")


def expfw_linsolve_descriptor() -> dict:
    if HARNESS not in sys.path:
        sys.path.insert(0, HARNESS)
    L = importlib.import_module("sq0h.verifiers.linsolve")
    return L.descriptor()


def load_expfw_linsolve(workdir: str | None = None) -> PluginHandle:
    """Load exp-framework's linear-solve verifier as a plug-in handle."""
    with open(os.path.join(PLUGIN_DIR, "sq0h-linsolve.plugin.json")) as f:
        upstream = json.load(f)
    d = workdir or tempfile.mkdtemp(prefix="eca-expfw-")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "descriptor.json"), "w") as f:
        json.dump(expfw_linsolve_descriptor(), f)
    man = dict(upstream)
    man["descriptor"] = "descriptor.json"
    man["binding"] = dict(upstream["binding"], file=os.path.join(PLUGIN_DIR, upstream["binding"]["file"]))
    path = os.path.join(d, "sq0h-linsolve.plugin.json")
    with open(path, "w") as f:
        json.dump(man, f)
    return load_manifest(path)


def register_expfw_linsolve(registry: Registry, workdir: str | None = None) -> PluginHandle:
    h = load_expfw_linsolve(workdir)
    registry.register(h)
    return h
