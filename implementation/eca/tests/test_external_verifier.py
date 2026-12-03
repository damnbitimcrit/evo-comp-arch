"""exp-framework's linear-solve verifier plugs in through its own descriptor,
with no change to ref-impl's code, and checks a ref-impl value."""
import numpy as np
import pytest

pytest.importorskip("scipy")

from eca.core.value import Bound, Prov, Value, f64_value
from eca.engines.loader import Registry
from eca.verifiers.api import CheckRequest
from eca.verifiers.external import register_expfw_linsolve
from eca.verifiers.independence import FaultModel, derive, derive_profile


def _solve_case(n=20, seed=3):
    rng = np.random.default_rng(seed)
    A = rng.standard_normal((n, n)) + n * np.eye(n)
    b = rng.standard_normal(n)
    x = np.linalg.solve(A, b)
    return A, b, x


def test_expfw_verifier_registers_and_checks(tmp_path):
    reg = Registry()
    h = register_expfw_linsolve(reg, str(tmp_path))
    assert h.kind == "verifier" and reg.verifiers_for("linalg.solve")
    A, b, x = _solve_case()
    Av, bv = f64_value(A), f64_value(b)
    cand = f64_value(x, bound=Bound.unknown(), prov=Prov("engine-output", "1" * 32, "linalg.solve", (Av.digest(), bv.digest())))
    res = h.instance.check(CheckRequest("linalg.solve", cand, [Av, bv], "residual-rigal-gaches"))
    est = res.established
    assert est.prov.origin == "verifier-output" and est.prov.producer == h.id
    assert est.bound.sense == "backward" and est.bound.kind == "abs" and est.bound.derivation == "certified"
    assert np.all(np.isfinite(est.bound.eps)) and est.bound.eps[0] < 1e-10


def test_expfw_verifier_catches_wrong_solution(tmp_path):
    """Catches: a verifier that restates the producer's claim. A perturbed
    solution claiming a tiny backward error must fail."""
    reg = Registry()
    h = register_expfw_linsolve(reg, str(tmp_path))
    A, b, x = _solve_case()
    x_bad = x.copy()
    x_bad[3] += 1e-3
    Av, bv = f64_value(A), f64_value(b)
    claim = Bound("abs", sense="backward", derivation="claimed", norm="max", gran="tensor", eps=[1e-14, 1e-14])
    cand = f64_value(x_bad, bound=claim, prov=Prov("engine-output", "1" * 32, "linalg.solve", (Av.digest(), bv.digest())))
    res = h.instance.check(CheckRequest("linalg.solve", cand, [Av, bv], "residual-rigal-gaches"))
    assert res.verdict == "fail"


def test_expfw_verifier_independence_is_derived_not_declared(tmp_path):
    """Its lineage differs from ref-impl's, yet it shares this process, NumPy
    and ref-impl's own eca.core.value: not independent under the governance
    default. Against producer-algorithm errors a residual check is independent
    (modelled)."""
    from eca.engines.loader import load_manifest
    import json
    from eca.contracts.descriptors import CONTRACTS_ENGINE, component_id
    reg = Registry()
    v = register_expfw_linsolve(reg, str(tmp_path / "v"))
    assert v.lineage != "sq0-ref-impl"
    d = tmp_path / "p"
    d.mkdir()
    desc = {"contract": "eca.engine", "version": {"major": 1, "label": "draft.1"}, "id": component_id("p"), "name": "p",
            "implementation": {"lineage": "sq0-ref-impl", "version": "0"}, "trust_domain": "local", "contracts": CONTRACTS_ENGINE,
            "operations": [{"op": "linalg.solve", "inputs": [{"name": "A", "reprs": ["f64"]}, {"name": "b", "reprs": ["f64"]}],
                            "outputs": [{"name": "x", "reprs": ["f64"]}], "error_model": {"family": "unknown", "provenance": "claimed"},
                            "cost_model": {"kind": "upper", "provenance": "claimed", "time_ns": {"terms": [{"coef": 1, "pow": {"n": 3}}]}},
                            "replay": "seed+version"}]}
    (d / "descriptor.json").write_text(json.dumps(desc))
    (d / "engine.py").write_text("import numpy as np\nfrom eca.core.value import Value\nfrom eca.engines.api import Engine\nclass E(Engine):\n    pass\n")
    (d / "p.plugin.json").write_text(json.dumps({"manifest": "eca.plugin", "version": "v0-prototype", "kind": "engine",
                                                 "descriptor": "descriptor.json", "binding": {"kind": "python", "file": "engine.py", "class": "E"}}))
    p = load_manifest(str(d / "p.plugin.json"))
    pp, vp = derive_profile(p), derive_profile(v)
    full = derive(pp, vp, op="linalg.solve", method="residual-rigal-gaches")
    assert full.independent is False
    assert any("eca/core/value.py" in s for s in full.per_class["shared-code"].shared)
    alg = derive(pp, vp, fault_model=FaultModel(("producer-algorithm",), "requester"),
                 method="residual-rigal-gaches", require="modelled")
    assert alg.independent is True
