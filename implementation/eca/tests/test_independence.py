"""Derived independence relative to a fault model (D-ref-impl-01 and its
amendment 1). Independence is never declared, and never absolute."""
import json
import textwrap

import pytest

from eca.contracts.descriptors import CONTRACTS_ENGINE, VERIFIER_VERSION, component_id
from eca.engines.loader import load_manifest
from eca.verifiers.independence import (GOVERNANCE_DEFAULT, REGISTRY, CorrelationEvidence,
                                        DependencyProfile, FaultModel, derive, derive_profile,
                                        diversity, evidence_conditions)

ENGINE_SRC = '''
import numpy as np
from eca.engines.api import Engine, Result
class E(Engine):
    def execute(self, call):
        return Result([])
'''
VERIFIER_SRC = '''
import numpy as np
from eca.verifiers.api import Verifier
class V(Verifier):
    def check(self, req):
        raise NotImplementedError
'''


def _engine(tmp_path, name, lineage):
    d = tmp_path / name
    d.mkdir()
    desc = {"contract": "eca.engine", "version": {"major": 1, "label": "draft.1"}, "id": component_id(name),
            "name": name, "implementation": {"lineage": lineage, "version": "0"}, "trust_domain": "local",
            "contracts": CONTRACTS_ENGINE,
            "operations": [{"op": "linalg.solve", "inputs": [{"name": "A", "reprs": ["f64"]}, {"name": "b", "reprs": ["f64"]}],
                            "outputs": [{"name": "x", "reprs": ["f64"]}],
                            "error_model": {"family": "unknown", "provenance": "claimed"},
                            "cost_model": {"kind": "upper", "provenance": "claimed", "time_ns": {"terms": [{"coef": 1, "pow": {"n": 3}}]}},
                            "replay": "seed+version"}]}
    (d / "descriptor.json").write_text(json.dumps(desc))
    (d / "engine.py").write_text(textwrap.dedent(ENGINE_SRC))
    (d / f"{name}.plugin.json").write_text(json.dumps({"manifest": "eca.plugin", "version": "v0-prototype", "kind": "engine",
                                                       "descriptor": "descriptor.json",
                                                       "binding": {"kind": "python", "file": "engine.py", "class": "E"}}))
    return load_manifest(str(d / f"{name}.plugin.json"))


def _verifier(tmp_path, name, lineage, method="residual-rigal-gaches", needs=("inputs",)):
    d = tmp_path / name
    d.mkdir()
    desc = {"contract": "eca.verifier", "version": VERIFIER_VERSION, "id": component_id(name), "name": name,
            "implementation": {"lineage": lineage, "version": "0"}, "trust_domain": "local",
            "checks": [{"op": "linalg.solve", "certifies": {"sense": "backward", "kind": "abs", "norm": "max", "gran": "tensor"},
                        "derivation": "certified", "method": method, "precision": {"etype": "f64", "u": 2.0 ** -53},
                        "needs": list(needs), "cost_model": {"kind": "upper", "provenance": "claimed",
                                                             "time_ns": {"terms": [{"coef": 4, "pow": {"n": 2}}]}}}]}
    (d / "descriptor.json").write_text(json.dumps(desc))
    (d / "verifier.py").write_text(textwrap.dedent(VERIFIER_SRC))
    (d / f"{name}.plugin.json").write_text(json.dumps({"manifest": "eca.plugin", "version": "v0-prototype", "kind": "verifier",
                                                       "descriptor": "descriptor.json",
                                                       "binding": {"kind": "python", "file": "verifier.py", "class": "V"}}))
    return load_manifest(str(d / f"{name}.plugin.json"))


@pytest.fixture
def pair(tmp_path):
    return derive_profile(_engine(tmp_path, "prod-a", "vendor-alpha")), derive_profile(_verifier(tmp_path, "ver-b", "vendor-beta"))


def test_different_lineage_labels_do_not_make_independence(pair):
    """The owner's first point: different lineage strings, shared everything
    else. Under the governance default (every class) the verdict is no.
    Catches: a fallback to the draft.1 lineage test."""
    p, v = pair
    verdict = derive(p, v, op="linalg.solve")
    assert verdict.independent is False
    for fc in ("transient-hardware", "systematic-hardware", "toolchain", "numeric-library", "shared-code",
               "specification", "assumption", "authorship"):
        assert verdict.per_class[fc].verdict == "common-cause", fc
    assert any(s.startswith("library:numpy==") for s in verdict.per_class["numeric-library"].shared)


def test_same_hardware_can_be_independent_against_algorithmic_errors(pair):
    """Amendment 1 item 4: a residual check on the same machine is
    independent evidence against the producer's algorithmic errors, because
    it tests a defining property of the result. Catches: shared hardware or
    libraries being counted against a class they cannot cause.

    Changed for review finding IND-1: this test used to expect derivation
    'modelled' with no evidence, but that verdict rested on the verifier's
    self-declared method name, and D-ref-impl-01 decision 2 says a plug-in
    cannot set independence by declaring something about itself. Without
    evidence the class is clear at 'claimed'; measured correlation evidence
    bound to this pair, op and method raises it to 'measured'. The amendment's
    point (same hardware, independent against algorithmic errors) still holds."""
    p, v = pair
    fm = FaultModel(("producer-algorithm",), "requester",
                    distributions=(("producer-algorithm", "single-element corruption v1"),))
    verdict = derive(p, v, fault_model=fm, op="linalg.solve", require="claimed")
    assert verdict.independent is True
    assert verdict.derivation == "claimed"
    assert "defining property" in verdict.per_class["producer-algorithm"].note
    assert derive(p, v, fault_model=fm, op="linalg.solve", require="modelled").independent is False
    assert derive(p, v, fault_model=fm, op="linalg.solve").independent is False   # default requires measured
    cond = evidence_conditions(p, v, op="linalg.solve", method="residual-rigal-gaches",
                               workload_family="dev set v1", fault_distribution="single-element corruption v1")
    ev = CorrelationEvidence(p.component_id, v.component_id, "producer-algorithm", 3000, 0, 0.001, 0.95,
                             ("M-test-0002",), cond)
    measured = derive(p, v, fault_model=fm, op="linalg.solve", workload_family="dev set v1", evidence=[ev])
    assert measured.independent is True and measured.derivation == "measured"


def test_check_consuming_producer_artifacts_shares_its_algorithm(tmp_path):
    """A condition estimate built from the producer's exported factorization
    carries the producer's computation into the check. Catches: treating
    every residual-family method as algorithm-independent."""
    p = derive_profile(_engine(tmp_path, "prod-f", "a"))
    v = derive_profile(_verifier(tmp_path, "ver-f", "b", method="residual-condition-estimate", needs=("factorization",)))
    fm = FaultModel(("producer-algorithm",), "requester")
    verdict = derive(p, v, fault_model=fm, op="linalg.solve", require="modelled")
    assert verdict.independent is False
    assert "producer artifacts" in verdict.per_class["producer-algorithm"].shared[0]


def test_transient_faults_reach_both_through_shared_state(pair):
    """Qualification 1: shared hardware is not excluded for transient faults;
    shared state (one process, shared input buffers) and a correlated
    environment carry them. Catches: transient faults dismissed because
    upsets 'do not repeat'."""
    p, v = pair
    fm = FaultModel(("transient-hardware",), "requester")
    verdict = derive(p, v, fault_model=fm, shared_inputs=("ab" * 32,), concurrent=True, require="modelled")
    assert verdict.independent is False
    shared = verdict.per_class["transient-hardware"].shared
    assert any(s.startswith("process:") for s in shared)
    assert any(s.startswith("input-state:") for s in shared)


def _remote(component_id, host, arch, osname, lib, author, family="fam"):
    """Profiles as a transport would derive them for components on other machines.

    The 'configuration' atom was added for the second review round (IND-2):
    evidence now binds each side's configuration identity (descriptor,
    instance configuration, plug-in files), and a profile that states none
    cannot bind evidence (fail closed). A transport states it; so does this
    fixture. No fault class reads the category, so no other verdict moves."""
    return DependencyProfile(component_id, atoms={
        "process": {f"{host}|pid1"}, "environment": {f"host:{host}"}, "hardware-design": {arch}, "os": {osname},
        "interpreter": {f"interp-{host}"}, "library": {lib}, "module": {f"code-{component_id}"},
        "algorithm": {f"producer:{component_id}"}, "specification": {"eca.engine§4"},
        "assumption": {f"fp-control-state:{host}"}, "author": {author}, "model-family": {family},
        "lineage": {component_id}, "configuration": {f"config-{component_id}"}})


def test_hardware_diversity_is_an_asset():
    """P.P.S.: an old laptop with another ISA, OS and library clears more
    classes than an identical new server. Catches: a diversity measure that
    ignores hardware heterogeneity."""
    prod = _remote("prod", "server-1", "x86_64|ModelX", "Linux-6", "openblas-0.3", "alice")
    twin = _remote("twin", "server-2", "x86_64|ModelX", "Linux-6", "openblas-0.3", "bob")
    laptop = _remote("laptop", "laptop-1", "aarch64|OldChip", "OtherOS-1", "accelerate-1", "carol")
    fm = FaultModel(("systematic-hardware", "toolchain", "numeric-library", "transient-hardware"), "requester")
    d_twin = diversity(prod, twin, fm, concurrent=False)
    d_laptop = diversity(prod, laptop, fm, concurrent=False)
    assert d_laptop[0] > d_twin[0]
    assert d_laptop == (4, 4)


def test_shared_specification_is_an_indirect_common_cause():
    """Qualification 2: indirect causes count alongside path overlap. Two
    components on different machines that implement one specification section
    share its defects. Catches: indirect causes ignored."""
    a = _remote("a", "h1", "x86", "os1", "lib1", "alice")
    b = _remote("b", "h2", "arm", "os2", "lib2", "bob")
    v = derive(a, b, fault_model=FaultModel(("specification",), "requester"), require="modelled")
    assert v.per_class["specification"].verdict == "common-cause"
    assert v.per_class["specification"].kind == "indirect"


def test_components_can_widen_but_not_narrow_the_fault_model():
    """Requester or governance sets the model; a component's proposal only
    adds. Catches: a component narrowing coverage, or a component setting a
    model itself."""
    fm = FaultModel(("producer-algorithm",), "requester")
    wider = fm.propose(("numeric-library",), by="ver-b")
    assert wider.effective() == ("producer-algorithm", "numeric-library")
    assert wider.propose((), by="ver-b").effective() == wider.effective()
    assert set(fm.propose(("producer-algorithm",), by="x").effective()) == {"producer-algorithm"}
    with pytest.raises(ValueError):
        FaultModel(("producer-algorithm",), "component")


def test_unregistered_class_counts_as_common_cause():
    a = _remote("a", "h1", "x86", "os1", "lib1", "alice")
    b = _remote("b", "h2", "arm", "os2", "lib2", "bob")
    v = derive(a, b, fault_model=FaultModel(("cosmic-voodoo",), "requester"), require="claimed")
    assert v.independent is False


def _clean_pair():
    a = _remote("a", "h1", "x86", "os1", "lib1", "alice")
    b = _remote("b", "h2", "arm", "os2", "lib2", "bob")
    a.version, b.version = "1.0", "2.0"
    return a, b


DIST = "uniform single-element corruption, |delta| in [1e-12, 1]"


def _ev(fc, **cond):
    a, b = _clean_pair()
    c = evidence_conditions(a, b, op="linalg.solve", method="residual-rigal-gaches", workload_family="dev set v1",
                            fault_distribution=DIST)
    c.update(cond)
    return CorrelationEvidence("a", "b", fc, 3000, 0, 0.001, 0.95, ("M-test-0001",), c)


def test_measured_evidence_is_low_correlation_under_tested_conditions():
    """Amendment 1 item 5: evidence upgrades a class to 'measured' only under
    the conditions it was taken in. Catches: evidence transferred to another
    version or hardware, or reported as universal independence.

    Changed for review finding IND-2: the evidence used to state only
    declared versions, hardware, distribution and workloads, and derive()
    matched it without knowing the op, method or present workload. It is now
    bound to the derived identity (evidence_conditions) and derive() is given
    the present op, method, workload family and the fault model's
    distribution. Every original assertion is kept."""
    a, b = _clean_pair()
    fm = FaultModel(("numeric-library",), "requester", distributions=(("numeric-library", DIST),))
    kw = dict(fault_model=fm, op="linalg.solve", method="residual-rigal-gaches", workload_family="dev set v1")
    ok = derive(a, b, evidence=[_ev("numeric-library")], **kw)
    assert ok.independent is True and ok.per_class["numeric-library"].verdict == "low-correlation-measured"
    assert "tested conditions" in ok.per_class["numeric-library"].note
    stale = derive(a, b, evidence=[_ev("numeric-library", verifier_version="1.9")], **kw)
    assert stale.independent is False and "verifier_version" in " ".join(stale.reasons)
    other_hw = derive(a, b, evidence=[_ev("numeric-library", hardware="elsewhere")], **kw)
    assert other_hw.independent is False
    no_dist = derive(a, b, evidence=[_ev("numeric-library", fault_distribution="")], **kw)
    assert no_dist.independent is False


def test_governance_default_covers_every_registered_class():
    assert set(GOVERNANCE_DEFAULT.effective()) == set(REGISTRY)
    assert GOVERNANCE_DEFAULT.source == "governance"


def test_statement_names_its_fault_model(pair):
    """Changed for review finding IND-1: the clear producer-algorithm verdict
    is now 'claimed' (it rests on the declared method), so the statement is
    asked for at require='claimed' and must name that derivation; at
    'modelled' it must say the pair is not shown independent."""
    p, v = pair
    fm = FaultModel(("producer-algorithm",), "requester")
    s = derive(p, v, fault_model=fm, op="linalg.solve", require="claimed").statement()
    assert "producer-algorithm" in s and "claimed" in s
    s = derive(p, v, fault_model=fm, op="linalg.solve", require="modelled").statement()
    assert "producer-algorithm" in s and s.startswith("not shown")
