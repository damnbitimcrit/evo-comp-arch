"""Access to the Formal session's vendored executable references
(`eca/vendor/formal_636a286/`, unchanged copies; see its README).

They import each other by bare module names (`xf`, `reference`), so they are
loaded once, here, with their own directories on sys.path.
"""
from __future__ import annotations

import functools
import importlib
import os
import sys

FORMAL_COMMIT = "636a2863a1d031d3bc37ce9727055deed0a6c12d"
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor", "formal_636a286")
CONTRACTS = os.path.join(ROOT, "architecture", "contracts")
UNCERTAINTY_DIR = os.path.join(ROOT, "architecture", "spec", "uncertainty")
XF_DIR = os.path.join(CONTRACTS, "exchange-format", "ref")
REQ_DIR = os.path.join(CONTRACTS, "requirement", "ref")
ENGINE_DIR = os.path.join(CONTRACTS, "engine-descriptor", "ref")

XF_VECTORS = os.path.join(CONTRACTS, "exchange-format", "vectors", "vectors.json")
REQ_VECTORS = os.path.join(CONTRACTS, "requirement", "vectors", "vectors.json")
ENGINE_VECTORS = os.path.join(CONTRACTS, "engine-descriptor", "vectors", "vectors.json")
VERIFIER_VECTORS = os.path.join(CONTRACTS, "verifier-interface", "vectors", "vectors.json")
UNCERTAINTY_VECTORS = os.path.join(UNCERTAINTY_DIR, "vectors.json")


def _load(name: str, directory: str):
    if name in sys.modules:
        mod = sys.modules[name]
        if os.path.dirname(os.path.abspath(getattr(mod, "__file__", ""))) == os.path.abspath(directory):
            return mod
        raise ImportError(f"module name {name!r} already taken by {getattr(mod, '__file__', mod)}")
    for d in (UNCERTAINTY_DIR, XF_DIR, directory):
        if d not in sys.path:
            sys.path.insert(0, d)
    return importlib.import_module(name)


@functools.cache
def uncertainty():
    """eca.spec.uncertainty reference (BA64, composition rules)."""
    return _load("reference", UNCERTAINTY_DIR)


@functools.cache
def xf():
    """eca.xf reference codec."""
    uncertainty()
    return _load("xf", XF_DIR)


@functools.cache
def satisfies():
    """eca.req satisfaction predicate (SAT-ACC, resource predicates)."""
    xf()
    return _load("satisfies", REQ_DIR)


@functools.cache
def descriptor():
    """eca.engine / eca.verifier document checks, cost bounds, cap."""
    uncertainty()
    return _load("descriptor", ENGINE_DIR)
