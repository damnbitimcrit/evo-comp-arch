"""Access to the engines' kernels for the bare hybrid, through the same
plug-in files the coordinator loads (so the numerics are identical)."""
from __future__ import annotations

import functools
import importlib.util
import os

from eca.engines.loader import load_manifest

EMU = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "eca", "emulators")


class AnalogKernel:
    """The analog engine's physics, called directly (no Values, no bounds)."""

    def __init__(self, handle):
        self.handle = handle
        self.engine = handle.instance

    def simulate_solve(self, A, b, now_ns=0, key=None, out_range=None):
        return self.engine.simulate_solve(A, b, now_ns=now_ns, key=key, out_range=out_range)

    def energy_proxy(self, n: int, detail: dict) -> float:
        """The engine's own usage proxy for one n x n solve with this detail."""
        return self.engine._usage(n, n, detail, 0, 0, 0).energy_proxy_j

    @property
    def params(self):
        return self.engine.p


def analog_engine(config: dict, seed: int) -> AnalogKernel:
    cfg = dict(config)
    cfg["seed"] = int(seed)
    h = load_manifest(os.path.join(EMU, "analog", "analog.plugin.json"), cfg)
    return AnalogKernel(h)


@functools.cache
def lowfloat_kernels():
    path = os.path.join(EMU, "lowfloat", "engine.py")
    spec = importlib.util.spec_from_file_location("eca_lowfloat_kernels", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
