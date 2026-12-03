"""Plug-in proof: an engine written OUTSIDE implementation/eca/ (in pytest's
tmp_path), discovered at run time through `eca.engines.loader` (both the
ECA_PLUGIN_PATH environment variable and explicit extra directories),
serves a request through the Coordinator, without any change to the
coordinator, the boundary or the engine layer, none of which mentions it.

The dummy implements `x-dummy.negate` (a vendor operation, eca.engine 4:
no composition rule, so its output carries the bound the engine reports).
"""
import hashlib
import json
import os
import textwrap

import numpy as np
import pytest

from eca.contracts.descriptors import component_id
from eca.core.value import f64_value
from eca.coordinator import Coordinator, Request, replay
from eca.engines import loader

ECA_PKG = os.path.dirname(os.path.dirname(os.path.abspath(loader.__file__)))       # .../eca/eca
WATCHED = [os.path.join(ECA_PKG, "coordinator"), os.path.join(ECA_PKG, "boundary.py"),
           os.path.join(ECA_PKG, "engines")]

DUMMY_NAME = "outside-negator"
DUMMY_OP = "x-dummy.negate"

ENGINE_PY = textwrap.dedent('''
    import numpy as np
    from eca.core.value import Bound, Prov, Repr, Value
    from eca.engines.api import Engine, Result, Usage

    class Negator(Engine):
        """y = -x, exact in binary64 (sign flip)."""
        def execute(self, call):
            (x,) = call.inputs
            y = np.ascontiguousarray(-np.asarray(x.data, dtype=np.float64))
            prov = Prov("engine-output", self.id, call.op, inputs=(x.digest(),))
            return Result([Value(Repr("f64", y.shape), y, Bound.exact(derivation="certified"), prov)],
                          Usage(wall_ns=1))
''')


def descriptor():
    return {
        "contract": "eca.engine", "version": {"major": 1, "label": "draft.1"},
        "id": component_id("outside/" + DUMMY_NAME), "name": DUMMY_NAME,
        "implementation": {"lineage": "outside-test-lineage", "version": "1.0"},
        "substrate": "cpu", "trust_domain": "local",
        "contracts": {"eca.xf": [{"major": 1, "label": "draft.2"}], "eca.engine": [{"major": 1, "label": "draft.1"}]},
        "operations": [{
            "op": DUMMY_OP, "inputs": [{"name": "x", "reprs": ["f64"]}], "outputs": [{"name": "y", "reprs": ["f64"]}],
            "error_model": {"family": "bounded", "params": {"abs": 0, "rel": 0}, "provenance": "claimed"},
            "cost_model": {"time_ns": {"terms": [{"coef": 1e6, "pow": {}}, {"coef": 100, "pow": {"n": 1}}]},
                           "energy_j": {"terms": [{"coef": 1e-12, "pow": {"n": 1}}]},
                           "memory_bytes": {"terms": [{"coef": 4096, "pow": {}}, {"coef": 16, "pow": {"n": 1}}]},
                           "kind": "upper", "provenance": "claimed"},
            "replay": "seed"}],
    }


def write_plugin(root):
    d = root / "plugins" / DUMMY_NAME
    d.mkdir(parents=True)
    (d / "descriptor.json").write_text(json.dumps(descriptor()))
    (d / "negator.py").write_text(ENGINE_PY)
    (d / "negator.plugin.json").write_text(json.dumps({
        "manifest": "eca.plugin", "version": "v0-prototype", "kind": "engine", "descriptor": "descriptor.json",
        "binding": {"kind": "python", "file": "negator.py", "class": "Negator"}}))
    return root / "plugins"


def tree_hashes():
    """SHA-256 of every file under the watched paths (compiled caches in
    __pycache__ excluded: the interpreter may rewrite them)."""
    out = {}
    for w in WATCHED:
        files = [w] if os.path.isfile(w) else [os.path.join(r, f) for r, ds, fs in os.walk(w)
                                               if "__pycache__" not in r.split(os.sep) for f in fs]
        for f in sorted(files):
            with open(f, "rb") as g:
                out[f] = hashlib.sha256(g.read()).hexdigest()
    return out


@pytest.mark.parametrize("via", ["ECA_PLUGIN_PATH", "extra_dirs"])
def test_engine_from_outside_serves_a_request_without_code_changes(tmp_path, monkeypatch, via):
    """Catches: a coordinator that can only use engines it was written
    against (by name or import), a plug-in path that does not work from
    outside the package, and a test or run that edits the coordinator,
    boundary or engine layer to make the dummy work."""
    before = tree_hashes()
    plugdir = write_plugin(tmp_path)
    assert not str(plugdir).startswith(os.path.dirname(ECA_PKG))          # outside implementation/eca/
    if via == "ECA_PLUGIN_PATH":
        monkeypatch.setenv("ECA_PLUGIN_PATH", str(plugdir))
        reg = loader.discover()
    else:
        monkeypatch.delenv("ECA_PLUGIN_PATH", raising=False)
        reg = loader.discover(extra_dirs=[str(plugdir)])
    did = component_id("outside/" + DUMMY_NAME)
    assert did in reg.engines and reg.engines_for(DUMMY_OP) == [reg.engines[did]]
    x = np.array([1.5, -2.0, 0.0, 3.25e-300, -7.0])
    req = {"contract": "eca.req", "version": {"major": 1, "label": "draft.1"},
           "accuracy": {"mode": "abs", "eps": 0.0}, "on_unmet": "reject",
           "deadline": {"ns": 10 ** 10, "kind": "hard"}}
    out = Coordinator(reg, verifier_defect={}).submit(Request(req, DUMMY_OP, [f64_value(x)]))
    assert out.status == "met", out.document
    assert out.result.prov.producer == did and out.result.prov.op == DUMMY_OP
    assert np.array_equal(out.result.data, -x)
    assert out.result.bound.kind == "exact"
    assert out.stats["consistency"] == []
    assert replay(out.replay_log, reg).digest() == out.result.digest()
    # nothing in the coordinator, the boundary or the engine layer changed ...
    assert tree_hashes() == before
    # ... and none of it mentions the dummy
    for f in before:
        text = open(f, encoding="utf-8").read()
        for needle in (DUMMY_NAME, DUMMY_OP, did, "x-dummy", "negat"):
            assert needle not in text, f"{f} mentions {needle!r}"
