"""Runtime discovery of engines and verifiers from their descriptors.

**Plug-in manifest (v0-prototype; a vehicle detail, not a contract).** A
plug-in is a directory holding one or more `*.plugin.json` files:

```json
{
  "manifest": "eca.plugin", "version": "v0-prototype",
  "kind": "engine",                     // or "verifier"
  "descriptor": "descriptor.json",      // eca.engine or eca.verifier document
  "binding": {"kind": "python", "file": "engine.py", "class": "MyEngine"},
  "config": {}                          // instance configuration, vehicle side
}
```

The descriptor is the only thing the coordinator learns about the engine.
The binding says how *this prototype* reaches the implementation; a physical
engine would name a driver or a command queue instead (eca.engine E-O2).
If the bound class has a `describe(base_descriptor, config)` classmethod, the
loader calls it, so that an engine can derive descriptor fields (such as an
error model) from its configuration, as a physical engine derives them from
calibration. Every descriptor is checked with the eca.engine/eca.verifier
draft.1 document check (must-understand rule, version, schema) before it is
registered; a descriptor that fails is refused, never partially used.

Search path: the built-in `eca/emulators/` directory, then every directory in
the `ECA_PLUGIN_PATH` environment variable (os.pathsep-separated), then any
directories passed explicitly. A directory is scanned recursively for
`*.plugin.json`.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
from dataclasses import dataclass, field
from typing import Any

from eca import formalref

MANIFEST_KIND = "eca.plugin"
MANIFEST_VERSION = "v0-prototype"
BUILTIN_DIRS = [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "emulators")]


class PluginError(Exception):
    def __init__(self, path: str, reason: str):
        super().__init__(f"{path}: {reason}")
        self.path = path
        self.reason = reason


@dataclass
class PluginHandle:
    kind: str                  # 'engine' | 'verifier'
    descriptor: dict
    instance: Any
    manifest_path: str
    config: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return self.descriptor["id"]

    @property
    def lineage(self) -> str:
        return self.descriptor["implementation"]["lineage"]


def _import_class(path: str, filename: str, clsname: str):
    file = os.path.join(os.path.dirname(path), filename)
    if not os.path.isfile(file):
        raise PluginError(path, f"binding file {filename} not found")
    modname = "eca_plugin_" + hashlib.sha1(os.path.abspath(file).encode()).hexdigest()[:16]
    spec = importlib.util.spec_from_file_location(modname, file)
    mod = importlib.util.module_from_spec(spec)
    import sys
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    try:
        return getattr(mod, clsname)
    except AttributeError:
        raise PluginError(path, f"class {clsname} not in {filename}") from None


def check_descriptor(doc: dict) -> str | None:
    """eca.engine / eca.verifier draft.1 document check (vendored reference)."""
    return formalref.descriptor().check_document(doc)


def load_manifest(path: str, config_override: dict | None = None) -> PluginHandle:
    with open(path) as f:
        man = json.load(f)
    if man.get("manifest") != MANIFEST_KIND or man.get("version") != MANIFEST_VERSION:
        raise PluginError(path, "not an eca.plugin v0-prototype manifest")
    kind = man.get("kind")
    if kind not in ("engine", "verifier"):
        raise PluginError(path, f"unknown plug-in kind {kind!r}")
    with open(os.path.join(os.path.dirname(path), man["descriptor"])) as f:
        base = json.load(f)
    b = man.get("binding", {})
    if b.get("kind") != "python":
        raise PluginError(path, f"unsupported binding kind {b.get('kind')!r}")
    cls = _import_class(path, b["file"], b["class"])
    config = dict(man.get("config", {}))
    if config_override:
        config.update(config_override)
    desc = copy.deepcopy(base)
    if hasattr(cls, "describe"):
        desc = cls.describe(desc, config)
    err = check_descriptor(desc)
    if err is not None:
        raise PluginError(path, f"descriptor refused: {err}")
    expected = "eca.engine" if kind == "engine" else "eca.verifier"
    if desc["contract"] != expected:
        raise PluginError(path, f"kind {kind} needs a {expected} descriptor")
    inst = cls(desc, config)
    return PluginHandle(kind, desc, inst, os.path.abspath(path), config)


def find_manifests(dirs: list[str]) -> list[str]:
    out = []
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for root, subdirs, files in os.walk(d):
            subdirs.sort()
            for fn in sorted(files):
                if fn.endswith(".plugin.json"):
                    out.append(os.path.join(root, fn))
    return out


def search_path(extra: list[str] | None = None, builtin: bool = True) -> list[str]:
    dirs = list(BUILTIN_DIRS) if builtin else []
    env = os.environ.get("ECA_PLUGIN_PATH", "")
    dirs += [d for d in env.split(os.pathsep) if d]
    dirs += list(extra or [])
    return dirs


class Registry:
    """Engines and verifiers known at runtime, by descriptor id."""

    def __init__(self):
        self.engines: dict[str, PluginHandle] = {}
        self.verifiers: dict[str, PluginHandle] = {}
        self.refused: list[PluginError] = []

    def register(self, h: PluginHandle) -> None:
        table = self.engines if h.kind == "engine" else self.verifiers
        if h.id in self.engines or h.id in self.verifiers:
            raise PluginError(h.manifest_path, f"duplicate id {h.id}")
        table[h.id] = h

    def engines_for(self, op: str) -> list[PluginHandle]:
        return [h for h in self.engines.values() if any(e["op"] == op for e in h.descriptor["operations"])]

    def verifiers_for(self, op: str) -> list[PluginHandle]:
        return [h for h in self.verifiers.values() if any(c["op"] == op for c in h.descriptor["checks"])]

    def by_name(self, name: str) -> PluginHandle:
        for h in list(self.engines.values()) + list(self.verifiers.values()):
            if h.descriptor["name"] == name:
                return h
        raise KeyError(name)


def discover(extra_dirs: list[str] | None = None, *, builtin: bool = True,
             strict: bool = False, overrides: dict[str, dict] | None = None) -> Registry:
    """Load every plug-in on the search path into a new Registry.

    `overrides` maps a manifest's file name to config overrides (e.g. noise
    parameters for an analog engine). A manifest that fails is recorded in
    `registry.refused` (or raised if `strict`)."""
    reg = Registry()
    for path in find_manifests(search_path(extra_dirs, builtin)):
        try:
            h = load_manifest(path, (overrides or {}).get(os.path.basename(path)))
            reg.register(h)
        except PluginError as e:
            if strict:
                raise
            reg.refused.append(e)
    return reg
