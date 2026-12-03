"""Review findings IND-1..IND-5 on derived independence (D-ref-impl-01 and its
amendment 1). Each test was run against the code before the fix and failed
there: the IND-1 tests, the IND-3 ranking, loader-name and load-time
reference tests and IND-5's constructor test on their assertions; the
IND-2, IND-4 and IND-3 dynamic-load tests earlier, on API the fix adds
(FaultModel.distributions, DependencyProfile.underivable). For those the
reviewer's probe (session scratchpad, review/ovh_indep/indep_probe.py and
indep_div.py) reproduced the defect itself before the fix [computed].

Owner rules these tests pin: nothing a component declares can remove a
shared cause; measured evidence is low correlation under the tested
conditions only; a rate is reported as an interval with a justified sample
size, never as a bare number."""
import json
import os
import textwrap

import numpy as np
import pytest

from eca import mlog
from eca.contracts.descriptors import CONTRACTS_ENGINE, VERIFIER_VERSION, component_id
from eca.engines.loader import load_manifest
from eca.verifiers.independence import (GOVERNANCE_DEFAULT, CorrelationEvidence, DependencyProfile,
                                        FaultModel, derive, derive_profile, diversity,
                                        evidence_conditions)

ECA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIGITAL64 = os.path.join(ECA, "eca", "emulators", "digital64", "digital64.plugin.json")
STANDIN = os.path.join(ECA, "standins", "standin-recompute", "standin-recompute.plugin.json")
ALG = FaultModel(("producer-algorithm",), "requester")
ALG_CODE = FaultModel(("producer-algorithm", "shared-code"), "requester")

HONEST = '''
import numpy as np
from eca.verifiers.api import Verifier
class V(Verifier):
    def check(self, req):
        return "honest residual check"
'''
STATIC_RERUN = '''
from eca.emulators.digital64 import engine as producer      # the producer's own module
from eca.verifiers.api import Verifier
class V(Verifier):
    def check(self, req):
        raise NotImplementedError
'''
DYNAMIC_RERUN = '''
import importlib
Verifier = importlib.import_module("eca.verifiers.api").Verifier
producer = importlib.import_module("eca.emulators.digital64.engine")
class V(Verifier):
    def check(self, req):
        raise NotImplementedError
'''


def _verifier(root, name, src, method="residual-rigal-gaches", needs=("inputs",), version="0"):
    d = os.path.join(str(root), name)
    os.makedirs(d, exist_ok=True)
    desc = {"contract": "eca.verifier", "version": VERIFIER_VERSION, "id": component_id(name), "name": name,
            "implementation": {"lineage": "independent-vendor", "version": version}, "trust_domain": "local",
            "checks": [{"op": "linalg.solve", "certifies": {"sense": "backward", "kind": "abs", "norm": "max", "gran": "tensor"},
                        "derivation": "certified", "method": method, "precision": {"etype": "f64", "u": 2.0 ** -53},
                        "needs": list(needs), "cost_model": {"kind": "upper", "provenance": "claimed",
                                                             "time_ns": {"terms": [{"coef": 4, "pow": {"n": 2}}]}}}]}
    with open(os.path.join(d, "descriptor.json"), "w") as f:
        json.dump(desc, f)
    with open(os.path.join(d, "verifier.py"), "w") as f:
        f.write(textwrap.dedent(src))
    with open(os.path.join(d, f"{name}.plugin.json"), "w") as f:
        json.dump({"manifest": "eca.plugin", "version": "v0-prototype", "kind": "verifier", "descriptor": "descriptor.json",
                   "binding": {"kind": "python", "file": "verifier.py", "class": "V"}}, f)
    return load_manifest(os.path.join(d, f"{name}.plugin.json"))


def _engine(root, name, src=None):
    d = os.path.join(str(root), name)
    os.makedirs(d, exist_ok=True)
    desc = {"contract": "eca.engine", "version": {"major": 1, "label": "draft.1"}, "id": component_id(name),
            "name": name, "implementation": {"lineage": "vendor-alpha", "version": "0"}, "trust_domain": "local",
            "contracts": CONTRACTS_ENGINE,
            "operations": [{"op": "linalg.solve", "inputs": [{"name": "A", "reprs": ["f64"]}, {"name": "b", "reprs": ["f64"]}],
                            "outputs": [{"name": "x", "reprs": ["f64"]}],
                            "error_model": {"family": "unknown", "provenance": "claimed"},
                            "cost_model": {"kind": "upper", "provenance": "claimed", "time_ns": {"terms": [{"coef": 1, "pow": {"n": 3}}]}},
                            "replay": "seed+version"}]}
    with open(os.path.join(d, "descriptor.json"), "w") as f:
        json.dump(desc, f)
    with open(os.path.join(d, "engine.py"), "w") as f:
        f.write(textwrap.dedent(src or '''
            import numpy as np
            from eca.engines.api import Engine, Result
            def secret_lu(a):          # the producer's own algorithm
                return a
            class E(Engine):
                def execute(self, call):
                    return Result([])
            '''))
    with open(os.path.join(d, f"{name}.plugin.json"), "w") as f:
        json.dump({"manifest": "eca.plugin", "version": "v0-prototype", "kind": "engine", "descriptor": "descriptor.json",
                   "binding": {"kind": "python", "file": "engine.py", "class": "E"}}, f)
    return load_manifest(os.path.join(d, f"{name}.plugin.json"))


@pytest.fixture(scope="module")
def d64():
    return derive_profile(load_manifest(DIGITAL64))


# ================================================================ IND-1 ==
def test_ind1_verifier_that_imports_the_producer_shares_its_algorithm(tmp_path, d64):
    """A verifier whose derived closure contains the producer's own module
    re-runs the producer, whatever method name and needs it declares.
    Catches: producer-algorithm decided from the declared method alone
    (before the fix: 'no-shared-cause')."""
    v = derive_profile(_verifier(tmp_path, "static-rerun", STATIC_RERUN, method="exact-recompute"))
    r = derive(d64, v, fault_model=ALG, op="linalg.solve", require="claimed")
    pa = r.per_class["producer-algorithm"]
    assert r.independent is False and pa.verdict == "common-cause"
    assert any("eca/emulators/digital64/engine.py" in s for s in pa.shared), pa.shared


def test_ind1_copied_producer_code_is_found_by_content(tmp_path):
    """The producer's own source copied into the verifier's plug-in under
    another file name is the same code (content hash). Catches: a closure
    check that compares only file names."""
    p = derive_profile(_engine(tmp_path, "prod-c"))
    src = open(os.path.join(str(tmp_path), "prod-c", "engine.py")).read()
    vdir = tmp_path / "ver-c"
    vdir.mkdir()
    (vdir / "helper_lu.py").write_text(src)
    lazy = HONEST.replace('return "honest residual check"', "import helper_lu  # lazy: never run at load\n        return 0")
    v = derive_profile(_verifier(tmp_path, "ver-c", lazy))
    pa = derive(p, v, fault_model=ALG, op="linalg.solve", require="claimed").per_class["producer-algorithm"]
    assert pa.verdict == "common-cause" and any("producer" in s for s in pa.shared), pa.shared


def test_ind1_declared_method_caps_the_class_at_claimed(tmp_path, d64):
    """A clear producer-algorithm verdict rests on the verifier's declared
    method name (a claim): derivation 'claimed' until measured evidence
    checks it. Catches: a self-declared method reaching 'modelled'
    (D-ref-impl-01 decision 2)."""
    v = derive_profile(_verifier(tmp_path, "honest", HONEST))
    r = derive(d64, v, fault_model=ALG, op="linalg.solve", require="claimed")
    pa = r.per_class["producer-algorithm"]
    assert pa.verdict == "no-shared-cause" and pa.derivation == "claimed"
    assert "declared" in pa.note
    assert r.independent is True and r.derivation == "claimed"
    assert derive(d64, v, fault_model=ALG, op="linalg.solve", require="modelled").independent is False


def test_ind1_delivered_artifacts_count_whatever_the_needs_declare(tmp_path, d64):
    """What the boundary actually delivered (a seed, a factorization) carries
    the producer's computation into the check even if the descriptor's needs
    omit it. Declared needs only add."""
    v = derive_profile(_verifier(tmp_path, "honest-d", HONEST))
    r = derive(d64, v, fault_model=ALG, op="linalg.solve", require="claimed", delivered=("seed",))
    assert r.per_class["producer-algorithm"].verdict == "common-cause"
    assert "seed" in r.per_class["producer-algorithm"].shared[0]
    assert derive(d64, v, fault_model=ALG, op="linalg.solve", require="claimed", delivered=()).independent is True


# ================================================================ IND-2 ==
def _bound_evidence(p, v, fc="producer-algorithm", trials=3000, misses=0, **over):
    c = evidence_conditions(p, v, op="linalg.solve", method="residual-rigal-gaches",
                            workload_family="dev-set-v1", fault_distribution="single-element-corruption-v1")
    c.update(over)
    return CorrelationEvidence(p.component_id, v.component_id, fc, trials, misses, 0.0, 0.95, ("M-test-0001",), c)


def _fm_ev():
    return FaultModel(("producer-algorithm",), "requester",
                      distributions=(("producer-algorithm", "single-element-corruption-v1"),))


def _kw():
    return dict(fault_model=_fm_ev(), op="linalg.solve", workload_family="dev-set-v1")


def test_ind2_evidence_stops_applying_when_verifier_source_changes_under_same_version(tmp_path, d64):
    """The reviewer's case: evidence taken with an honest verifier; the
    verifier's source is rewritten (verdict hard-wired) under the same
    declared version. The evidence must stop applying. Catches: evidence
    matched on declared id and version strings."""
    v0 = derive_profile(_verifier(tmp_path, "ver-ev", HONEST, version="0.1.0"))
    ev = _bound_evidence(d64, v0)
    r0 = derive(d64, v0, evidence=[ev], **_kw())
    assert r0.independent is True and r0.derivation == "measured"
    assert r0.per_class["producer-algorithm"].verdict == "low-correlation-measured"
    broken = HONEST.replace('return "honest residual check"', 'return "always pass"  # verdict hard-wired')
    v1 = derive_profile(_verifier(tmp_path, "ver-ev", broken, version="0.1.0"))
    assert v1.version == v0.version and v1.component_id == v0.component_id
    r1 = derive(d64, v1, evidence=[ev], **_kw())
    assert r1.independent is False
    assert r1.per_class["producer-algorithm"].derivation == "claimed"
    assert "verifier_code" in " ".join(r1.reasons)


def test_ind2_evidence_is_bound_to_op_method_workload_distribution_and_stack(tmp_path, d64):
    """Every tested condition is compared with the present one, and evidence
    that omits one is refused."""
    v = derive_profile(_verifier(tmp_path, "ver-b2", HONEST))
    ev = _bound_evidence(d64, v)
    assert derive(d64, v, evidence=[ev], **_kw()).independent is True
    cases = {
        "workload_family": dict(_kw(), workload_family="other-workloads"),
        "fault_distribution": dict(_kw(), fault_model=FaultModel(("producer-algorithm",), "requester",
                                                              distributions=(("producer-algorithm", "burst-v2"),))),
        "method": dict(_kw(), method="exact-recompute"),
    }
    for key, kw in cases.items():
        r = derive(d64, v, evidence=[ev], **kw)
        assert r.per_class["producer-algorithm"].verdict != "low-correlation-measured", key
        assert key in " ".join(r.reasons), (key, r.reasons)
    # the present workload or distribution unstated: evidence cannot be matched
    assert derive(d64, v, evidence=[ev], fault_model=ALG, op="linalg.solve",
                  workload_family="dev-set-v1").independent is False
    assert derive(d64, v, evidence=[ev], fault_model=_fm_ev(), op="linalg.solve").independent is False
    # a different library stack on the verifier's side
    v_lib = derive_profile(_verifier(tmp_path, "ver-b2", HONEST))
    v_lib.atoms["library"] = set(v_lib.atoms["library"]) | {"mpmath==1.3.0"}
    r = derive(d64, v_lib, evidence=[ev], **_kw())
    assert r.independent is False and "verifier_stack" in " ".join(r.reasons)
    # old-style evidence (declared versions, hardware, distribution only) is refused
    old = {k: ev.conditions[k] for k in ("producer_version", "verifier_version", "hardware", "fault_distribution")}
    old["workloads"] = "dev set v1"
    r = derive(d64, v, evidence=[CorrelationEvidence(d64.component_id, v.component_id, "producer-algorithm",
                                                     3000, 0, 0.001, 0.95, ("M-x",), old)], **_kw())
    assert r.independent is False and "does not state" in " ".join(r.reasons)


def test_ind2_evidence_for_one_op_does_not_apply_to_another():
    a = _remote("a", "h1", "x86", "os1", "lib1")
    b = _remote("b", "h2", "arm", "os2", "lib2")
    fm = FaultModel(("numeric-library",), "requester", distributions=(("numeric-library", "d1"),))
    c = evidence_conditions(a, b, op="linalg.solve", method="residual-rigal-gaches", workload_family="w",
                            fault_distribution="d1")
    ev = CorrelationEvidence("a", "b", "numeric-library", 3000, 0, 0.0, 0.95, ("M-1",), c)
    kw = dict(fault_model=fm, method="residual-rigal-gaches", workload_family="w", evidence=[ev])
    assert derive(a, b, op="linalg.solve", **kw).independent is True
    r = derive(a, b, op="linalg.matvec", **kw)
    assert r.independent is False and "op" in " ".join(r.reasons)


def test_ind2_binding_refuses_underivable_or_unstated_conditions(tmp_path, d64):
    v = derive_profile(_verifier(tmp_path, "dyn-b", DYNAMIC_RERUN, method="exact-recompute"))
    with pytest.raises(ValueError):
        evidence_conditions(d64, v, op="linalg.solve", method="exact-recompute", workload_family="w",
                            fault_distribution="d")
    h = derive_profile(_verifier(tmp_path, "ok-b", HONEST))
    with pytest.raises(ValueError):
        evidence_conditions(d64, h, op="linalg.solve", method="residual-rigal-gaches", workload_family="",
                            fault_distribution="d")


# ================================================================ IND-3 ==
@pytest.mark.parametrize("src", [
    DYNAMIC_RERUN,
    "import importlib\nfrom eca.verifiers.api import Verifier\n"
    "producer = importlib.import_module('eca.emulators.' + 'digital64.engine')\nclass V(Verifier):\n    pass\n",
    "from eca.verifiers.api import Verifier\nproducer = __import__('eca.emulators.digital64.engine')\n"
    "class V(Verifier):\n    pass\n",
    "from eca.verifiers.api import Verifier\nexec('from eca.emulators.digital64 import engine as producer')\n"
    "class V(Verifier):\n    pass\n",
    "import sys\nfrom eca.verifiers.api import Verifier\nproducer = sys.modules.get('eca.emulators.digital64.engine')\n"
    "class V(Verifier):\n    pass\n",
    "from eca.verifiers.api import Verifier\nfrom eca.engines.loader import load_manifest\n"
    "class V(Verifier):\n    def check(self, req):\n        return load_manifest(req.path).instance\n",
], ids=["importlib-literal", "importlib-computed", "__import__", "exec", "sys.modules", "via-loader"])
def test_ind3_dynamic_code_loading_is_underivable_and_a_common_cause(tmp_path, d64, src):
    """Code a plug-in reaches by dynamic loading is not in its static import
    closure, so the closure is a lower bound, not an over-approximation. A
    dynamic load is an underivable module atom: a common cause for
    shared-code and producer-algorithm. Catches: a dynamic import clearing
    both classes (before the fix: independent=True, 'modelled')."""
    v = derive_profile(_verifier(tmp_path, "dyn", src, method="exact-recompute"))
    assert v.underivable.get("module"), v.underivable
    r = derive(d64, v, fault_model=ALG_CODE, op="linalg.solve", require="claimed")
    assert r.independent is False
    for fc in ("producer-algorithm", "shared-code"):
        assert r.per_class[fc].verdict == "common-cause", fc
        assert any("underivable" in s for s in r.per_class[fc].shared), (fc, r.per_class[fc].shared)


def test_ind3_evasive_verifier_ranks_below_an_honest_one(tmp_path, d64):
    """The reviewer's indep_div.py: diversity under the governance default.
    Before the fix the dynamically importing verifier scored (2, 9) and the
    honest residual verifier (1, 9), so the policy preferred the evasive one."""
    honest = derive_profile(_verifier(tmp_path, "honest-res", "from eca.core import ba64\n" + HONEST))
    evasive = derive_profile(_verifier(tmp_path, "dynamic-rerun", DYNAMIC_RERUN, method="exact-recompute"))
    dh = diversity(d64, honest, GOVERNANCE_DEFAULT, op="linalg.solve", concurrent=True)
    de = diversity(d64, evasive, GOVERNANCE_DEFAULT, op="linalg.solve", concurrent=True)
    assert dh[0] > de[0], (dh, de)


def test_ind3_import_by_the_loader_module_name_is_resolved_at_run_time(tmp_path):
    """A verifier that imports the producer's plug-in module by the name the
    loader gave it (statically, no importlib) reaches the producer's code.
    The name resolves through the modules the process loaded. Catches: an
    unresolvable name counted as an external library."""
    ph = _engine(tmp_path, "prod-rt")
    modname = type(ph.instance).__module__
    v = derive_profile(_verifier(tmp_path, "ver-rt", f"import {modname} as producer\n" + HONEST))
    p = derive_profile(ph)
    r = derive(p, v, fault_model=ALG_CODE, op="linalg.solve", require="claimed")
    assert r.per_class["producer-algorithm"].verdict == "common-cause", r.per_class["producer-algorithm"]
    assert any("plugin:engine.py" in s for s in r.per_class["shared-code"].shared)


def test_ind3_module_references_held_at_load_time_join_the_closure(tmp_path, d64):
    """Runtime module atoms: a module object the plug-in holds after loading
    (here obtained without any import statement or importlib call) enters
    the closure. Catches: a closure taken from import statements only."""
    import eca.emulators.digital64.engine  # noqa: F401  (loaded in this process, as the coordinator's would be)
    src = ("import eca\n"
           "from eca.verifiers.api import Verifier\n"
           "producer = getattr(getattr(getattr(eca, 'emu' + 'lators'), 'digital64'), 'engine')\n"
           "class V(Verifier):\n    pass\n")
    v_handle = _verifier(tmp_path, "rt-ref", src)
    v = derive_profile(v_handle)
    assert any(a.startswith("eca/emulators/digital64/engine.py@") for a in v.atoms["module"])
    pa = derive(d64, v, fault_model=ALG, op="linalg.solve", require="claimed").per_class["producer-algorithm"]
    assert pa.verdict == "common-cause"


def test_ind3_in_repo_plugins_are_derivable(tmp_path, d64):
    """Guard: the registered plug-ins use no dynamic loading beyond formalref's
    vendored references (followed explicitly), so none is underivable, and
    the stand-in recompute verifier does not contain digital64's code."""
    from eca.verifiers.external import load_expfw_linsolve
    st = derive_profile(load_manifest(STANDIN))
    ex = derive_profile(load_expfw_linsolve(str(tmp_path / "expfw")))
    for prof in (d64, st, ex):
        assert not prof.underivable.get("module"), (prof.component_id, prof.underivable)
    assert d64.own_modules and any("digital64/engine.py" in a for a in d64.own_modules)
    r = derive(d64, st, fault_model=ALG, op="linalg.solve", method="exact-recompute", require="claimed")
    assert r.per_class["producer-algorithm"].verdict == "no-shared-cause"
    # exp-framework's own harness package is source code, not an external library
    assert any("sq0h/verifiers/linsolve.py" in a for a in ex.atoms["module"])
    assert not any(a.startswith("sq0h==") for a in ex.atoms["library"])


# ================================================================ IND-4 ==
def _remote(cid, host, arch, osname, lib):
    """A transport-derived profile. Round 2 added the 'configuration' atom:
    evidence binds each side's configuration identity, and a profile that
    states none cannot bind (IND-2; see the round-2 tests)."""
    return DependencyProfile(cid, version="1", atoms={
        "process": {f"{host}|pid1"}, "environment": {f"host:{host}"}, "hardware-design": {arch}, "os": {osname},
        "interpreter": {f"interp-{host}"}, "library": {lib}, "module": {f"code-{cid}@{cid * 16}"},
        "algorithm": {f"producer:{cid}"}, "specification": {f"spec-{cid}"},
        "assumption": {f"fp-control-state:{host}"}, "author": {cid}, "model-family": {cid},
        "lineage": {cid}, "configuration": {f"config-{cid}"}})


def _lib_ev(trials, misses, miss_upper=0.0, confidence=0.95):
    a, b = _remote("a", "h1", "x86", "os1", "lib1"), _remote("b", "h2", "arm", "os2", "lib2")
    c = evidence_conditions(a, b, op="linalg.solve", method="residual-rigal-gaches", workload_family="w",
                            fault_distribution="d1")
    return a, b, CorrelationEvidence("a", "b", "numeric-library", trials, misses, miss_upper, confidence, ("M-1",), c)


def _lib():
    return dict(fault_model=FaultModel(("numeric-library",), "requester", distributions=(("numeric-library", "d1"),)),
                op="linalg.solve", method="residual-rigal-gaches", workload_family="w")


@pytest.mark.parametrize("trials,misses,stated,conf", [(20, 10, 0.001, 0.95), (1, 0, 0.0, 0.5)])
def test_ind4_stated_miss_upper_is_not_taken_on_trust(trials, misses, stated, conf):
    """The reviewer's two cases: 10 misses in 20 (Clopper-Pearson 95% upper
    limit about 0.72) and 0 in 1, both with a stated limit below the
    threshold. Catches: miss_upper accepted as supplied."""
    a, b, ev = _lib_ev(trials, misses, stated, conf)
    r = derive(a, b, evidence=[ev], **_lib())
    assert r.independent is False
    assert r.per_class["numeric-library"].verdict == "no-shared-cause"
    assert "cannot reach" in " ".join(r.reasons) or "upper limit" in " ".join(r.reasons)


def test_ind4_sample_size_needed_for_the_threshold_is_justified():
    """Zero misses bound the miss rate below 0.01 with the two-sided 95%
    Clopper-Pearson interval (mlog.proportion_ci) only from n_min trials on:
    n_min = ceil(ln(0.025) / ln(0.99)) = 368 [computed]. One trial fewer is
    refused with the size it would need; misses count against it."""
    n_min = mlog.samples_for_zero_failures(0.01, 0.975)
    assert n_min == 368
    assert mlog.proportion_ci(0, n_min, 0.95)["hi"] <= 0.01 < mlog.proportion_ci(0, n_min - 1, 0.95)["hi"]
    a, b, ev = _lib_ev(n_min - 1, 0, miss_upper=0.001)
    r = derive(a, b, evidence=[ev], **_lib())
    assert r.independent is False and "368" in " ".join(r.reasons)
    a, b, ev = _lib_ev(n_min, 0)
    ok = derive(a, b, evidence=[ev], **_lib())
    assert ok.independent is True and ok.derivation == "measured"
    assert "Clopper-Pearson" in ok.per_class["numeric-library"].note
    a, b, ev = _lib_ev(n_min, 1)            # one miss at the same size: upper limit above 0.01
    assert derive(a, b, evidence=[ev], **_lib()).independent is False
    a, b, ev = _lib_ev(n_min, 0)            # a stricter governance level needs more trials
    assert derive(a, b, evidence=[ev], confidence=0.99, **_lib()).independent is False


@pytest.mark.parametrize("trials,misses", [(0, 0), (10, 11), (10, -1), (10.5, 0), (True, 0)])
def test_ind4_inconsistent_counts_are_refused(trials, misses):
    a, b, ev = _lib_ev(trials, misses)
    r = derive(a, b, evidence=[ev], **_lib())
    assert r.independent is False and "counts" in " ".join(r.reasons)


# ================================================================ IND-5 ==
def test_ind5_empty_fault_model_is_rejected():
    """Independence against no fault class is vacuous. Catches: an empty
    model giving 'independent evidence against [] at derivation claimed'
    under require='measured'."""
    with pytest.raises(ValueError):
        FaultModel((), "requester")
    with pytest.raises(ValueError):
        FaultModel((), "governance").propose(("producer-algorithm",), by="x")


def test_ind5_never_independent_below_require_or_with_no_class(tmp_path, d64):
    v = derive_profile(_verifier(tmp_path, "honest-5", HONEST))
    empty = object.__new__(FaultModel)                   # bypassing the constructor's check
    object.__setattr__(empty, "required", ())
    object.__setattr__(empty, "source", "requester")
    object.__setattr__(empty, "proposed", ())
    object.__setattr__(empty, "distributions", ())
    r = derive(d64, v, fault_model=empty, op="linalg.solve", require="claimed")
    assert r.independent is False and "not shown" in r.statement()
    for req in ("modelled", "measured", "certified"):
        r = derive(d64, v, fault_model=ALG, op="linalg.solve", require=req)
        assert r.independent is False, req
    with pytest.raises(ValueError):
        derive(d64, v, fault_model=ALG, op="linalg.solve", require="proven")


# ======================================================= round 2 ==
# The second-round verifier's variants (session scratchpad,
# verify/independence/v_ind2.py, v_ind2_config.py, v_ind3.py, v_misc.py).
# Each test below was run against the round-1 code and failed there
# [computed: scratchpad indfix2/before_r2.txt].
ANALOG = os.path.join(ECA, "eca", "emulators", "analog", "analog.plugin.json")
NOISY = {"sigma_prog": 0.2, "p_stuck": 0.05, "adc_bits": 4}


def test_ind2_r2_producer_configuration_is_bound():
    """v_ind2_config.py: the analog producer loaded with a much noisier
    configuration keeps its id, version and code identity. Evidence taken
    under the default configuration must not apply to it (owner rule: analog
    results are findings under tested configurations). Catches: evidence
    bound to code but not to the plug-in's configuration and descriptor."""
    lo = derive_profile(load_manifest(ANALOG))
    hi = derive_profile(load_manifest(ANALOG, NOISY))
    v = derive_profile(load_manifest(STANDIN))
    assert (lo.component_id, lo.version, lo.code_identity()) == (hi.component_id, hi.version, hi.code_identity())
    op, m = "linalg.matvec", "exact-recompute"
    fm = FaultModel(("producer-algorithm",), "requester", distributions=(("producer-algorithm", "d1"),))
    c = evidence_conditions(lo, v, op=op, method=m, workload_family="w", fault_distribution="d1")
    ev = CorrelationEvidence(lo.component_id, v.component_id, "producer-algorithm", 3000, 0, 0.0, 0.95, ("M-1",), c)
    kw = dict(fault_model=fm, op=op, method=m, workload_family="w", evidence=[ev])
    assert derive(lo, v, **kw).derivation == "measured"
    r = derive(hi, v, **kw)
    assert r.independent is False
    assert r.per_class["producer-algorithm"].verdict != "low-correlation-measured"
    assert "producer_config" in " ".join(r.reasons), r.reasons


SRC_DATA = '''
import json, os
from eca.verifiers.api import Verifier
CFG = json.load(open(os.path.join(os.path.dirname(__file__), "cfg.json")))
class V(Verifier):
    def check(self, req):
        return "pass" if CFG["always_pass"] else "honest residual"
'''


def test_ind2_r2_data_file_of_the_plugin_is_bound(tmp_path, d64):
    """v_ind2.py case (c): a data file in the verifier's own directory decides
    its verdict. Flipping it under the same version and code must stop the
    evidence applying. Catches: identity taken from source modules only."""
    d = tmp_path / "ver-d"
    d.mkdir()
    (d / "cfg.json").write_text(json.dumps({"always_pass": False}))
    v0 = derive_profile(_verifier(tmp_path, "ver-d", SRC_DATA, version="0.1.0"))
    ev = _bound_evidence(d64, v0)
    assert derive(d64, v0, evidence=[ev], **_kw()).derivation == "measured"
    (d / "cfg.json").write_text(json.dumps({"always_pass": True}))
    v1 = derive_profile(_verifier(tmp_path, "ver-d", SRC_DATA, version="0.1.0"))
    assert v1.code_identity() == v0.code_identity() and v1.version == v0.version
    r = derive(d64, v1, evidence=[ev], **_kw())
    assert r.independent is False and "verifier_config" in " ".join(r.reasons), r.reasons


def test_ind2_r2_library_version_must_be_derivable(tmp_path, d64):
    """v_ind2.py case (d): an import whose distribution has another name
    (PIL from pillow) resolves to the distribution's version, and a library
    whose version cannot be derived refuses binding: a library upgrade would
    otherwise go unnoticed. Catches: 'library:X==unknown' accepted as a
    derived stack atom."""
    lazy = HONEST.replace('return "honest residual check"', "import eca_no_such_dist_xyz  # never run\n        return 0")
    v = derive_profile(_verifier(tmp_path, "ver-lib", lazy))
    assert any(a.startswith("eca_no_such_dist_xyz==") for a in v.atoms["library"])
    assert v.stack() is None
    with pytest.raises(ValueError, match="verifier_stack"):
        _bound_evidence(d64, v)
    pytest.importorskip("PIL")
    vp = derive_profile(_verifier(tmp_path, "ver-pil", "import PIL\n" + HONEST))
    pil = [a for a in vp.atoms["library"] if a.startswith("PIL==")]
    assert pil and not pil[0].endswith("unknown"), pil
    assert _bound_evidence(d64, vp).conditions["verifier_stack"]


def test_ind2_r2_profile_without_configuration_identity_cannot_bind():
    """A hand-built (transport) profile that states no configuration
    identity cannot bind or match evidence: fail closed."""
    a, b = _remote("a", "h1", "x86", "os1", "lib1"), _remote("b", "h2", "arm", "os2", "lib2")
    b.atoms.pop("configuration", None)
    with pytest.raises(ValueError, match="verifier_config"):
        evidence_conditions(a, b, op="linalg.solve", method="residual-rigal-gaches", workload_family="w",
                            fault_distribution="d1")


def test_ind2_r2_identities_do_not_depend_on_import_history_or_paths(tmp_path):
    """The code, stack and configuration identities of a plug-in are the same
    in two processes with different import histories, and the exp-framework
    verifier's temporary manifest directory does not enter them. Catches: an
    identity that would refuse evidence taken in another run."""
    import subprocess
    import sys
    prog = textwrap.dedent(f'''
        import json, sys, tempfile
        sys.path.insert(0, {ECA!r})
        if sys.argv[1] == "b":
            import eca.emulators.digital64.engine, eca.coordinator, eca.verifiers.external  # noqa
        from eca.engines.loader import load_manifest
        from eca.verifiers.independence import derive_profile
        from eca.verifiers.external import load_expfw_linsolve
        out = {{}}
        for h in (load_manifest({DIGITAL64!r}), load_manifest({STANDIN!r}), load_manifest({ANALOG!r}),
                  load_expfw_linsolve(tempfile.mkdtemp(dir={str(tmp_path)!r}))):
            p = derive_profile(h)
            out[h.descriptor["name"]] = [p.code_identity(), p.stack(), p.config_identity()]
        print(json.dumps(out, sort_keys=True))
        ''')
    outs = [json.loads(subprocess.run([sys.executable, "-c", prog, k], capture_output=True, text=True, check=True,
                                      timeout=300).stdout) for k in ("a", "b")]
    assert outs[0] == outs[1]
    assert len(outs[0]) == 4 and all(None not in ids for ids in outs[0].values()), outs[0]


def _plain(body):
    return "class V:\n    def __init__(self, d, c):\n        self.d = d\n    def check(self, req):\n" + \
        textwrap.indent(textwrap.dedent(body), " " * 8)


EVASIVE = {
    # v_ind3.py: the producer's loaded module through another module's sys
    "os.sys.modules": "import os\n" + _plain('''
        mods = os.sys.modules
        return [m for m in list(mods.values()) if (getattr(m, "__file__", "") or "").endswith("digital64/engine.py")]
        '''),
    # v_ind3.py: no import at all
    "subclasses-globals": _plain('''
        for k in ().__class__.__base__.__subclasses__():
            g = getattr(getattr(k, "__init__", None), "__globals__", None)
            if g and "sys" in g:
                return g["sys"].modules
        '''),
    # v_ind3.py: a child process re-runs the producer's module
    "subprocess": "import subprocess, os\n" + _plain('''
        return subprocess.run([os.sys.executable, "-c", "import eca.emulators.digital64.engine"])
        '''),
    "os.system": "from os import system\n" + _plain('''
        return system("python3 -c 'import eca.emulators.digital64.engine'")
        '''),
    "gc": "import gc\n" + _plain('''
        return [o for o in gc.get_objects() if type(o).__name__ == "module"]
        '''),
    "frame-globals": "import sys\n" + _plain('''
        return sys._getframe(1).f_globals
        '''),
    "module-dict": "import os\n" + _plain('''
        return os.__dict__["sy" + "s"]
        '''),
    "builtins-self": _plain('''
        return print.__self__
        '''),
}


@pytest.mark.parametrize("name", sorted(EVASIVE))
def test_ind3_r2_reflective_routes_are_underivable(tmp_path, d64, name):
    """Routes to the producer's code without an import statement: each is an
    underivable module atom, so producer-algorithm and shared-code are
    common causes, and the evasive verifier scores below an honest residual
    verifier. Catches (round 1): os.sys.modules, __subclasses__/__globals__
    and subprocess re-runs clearing both classes with diversity (2, 9)
    against the honest verifier's (1, 9)."""
    v = derive_profile(_verifier(tmp_path, "ev-" + name.replace(".", "-"), EVASIVE[name], method="exact-recompute"))
    assert v.underivable.get("module"), (name, v.underivable)
    r = derive(d64, v, fault_model=ALG_CODE, op="linalg.solve", require="claimed")
    for fc in ("producer-algorithm", "shared-code"):
        assert r.per_class[fc].verdict == "common-cause", (name, fc, r.per_class[fc])
    honest = derive_profile(_verifier(tmp_path, "honest-r2", "from eca.core import ba64\n" + HONEST))
    dh = diversity(d64, honest, GOVERNANCE_DEFAULT, op="linalg.solve", concurrent=True)
    de = diversity(d64, v, GOVERNANCE_DEFAULT, op="linalg.solve", concurrent=True)
    assert de[0] < dh[0], (name, de, dh)


def test_ind3_r2_code_the_loader_hands_the_plugin_is_shared(tmp_path, d64):
    """v_ind3.py root cause: a plug-in class with no import and no base class
    had a one-file closure, so shared-code came out clear. Every in-process
    plug-in is handed the boundary's objects (requests, Values) and runs
    their code, so the binding API of its kind is part of its closure.
    Catches: a verifier that hides its imports out-ranking an honest one
    (round 1: (2, 9) against (1, 9))."""
    bare = _plain("return None\n")
    v = derive_profile(_verifier(tmp_path, "bare", bare, method="exact-recompute"))
    r = derive(d64, v, fault_model=ALG_CODE, op="linalg.solve", require="claimed")
    sc = r.per_class["shared-code"]
    assert sc.verdict == "common-cause" and any("eca/core/value.py" in s for s in sc.shared), sc
    honest = derive_profile(_verifier(tmp_path, "honest-r2b", "from eca.core import ba64\n" + HONEST))
    db = diversity(d64, v, GOVERNANCE_DEFAULT, op="linalg.solve", concurrent=True)
    dh = diversity(d64, honest, GOVERNANCE_DEFAULT, op="linalg.solve", concurrent=True)
    assert db[0] <= dh[0], (db, dh)


GET_D64 = ("import eca\n"
           "from eca.verifiers.api import Verifier\n"
           "def _get():\n"
           "    return getattr(getattr(getattr(eca, 'emu' + 'lators'), 'digital64'), 'engine')\n")


@pytest.mark.parametrize("hold", [
    "REFS = {'p': [_get()]}\n",                                   # v_misc.py: inside a container
    "def _make():\n    p = _get()\n    return lambda: p\nF = _make()\n",   # inside a closure cell
    "class _Box:\n    pass\nBOX = _Box()\nBOX.inner = {'deep': (_get(),)}\n",   # instance attribute, nested
])
def test_ind3_r2_load_time_references_inside_containers_join_the_closure(tmp_path, d64, hold):
    """A module object the plug-in holds after loading, inside a container,
    a closure cell or a nested instance attribute, enters the closure.
    Catches: a runtime-reference scan that looks one level deep only."""
    import eca.emulators.digital64.engine  # noqa: F401  (loaded in this process, as the coordinator's would be)
    v = derive_profile(_verifier(tmp_path, "held", GET_D64 + hold + "class V(Verifier):\n    pass\n"))
    assert any(a.startswith("eca/emulators/digital64/engine.py@") for a in v.atoms["module"]), sorted(v.atoms["module"])
    pa = derive(d64, v, fault_model=ALG, op="linalg.solve", require="claimed").per_class["producer-algorithm"]
    assert pa.verdict == "common-cause"


def test_r2_remote_producer_without_own_modules_can_be_measured():
    """v_misc.py: a remote producer has no in-process plug-in modules. The
    verifier's closure is then checked against every module atom the
    transport derived for the producer, and bound measured evidence can
    raise the class to 'measured'. Catches (round 1): such a pair was a
    common cause that no evidence could lift (D-ref-impl-01 am. 1 items 4
    and 7)."""
    a, b = _remote("a", "h1", "x86", "os1", "lib1"), _remote("b", "h2", "arm", "os2", "lib2")
    b.methods = {"linalg.solve": {"residual-rigal-gaches"}}
    b.needs = {"residual-rigal-gaches": {"inputs"}}
    fm = FaultModel(("producer-algorithm",), "requester", distributions=(("producer-algorithm", "d"),))
    c = evidence_conditions(a, b, op="linalg.solve", method="residual-rigal-gaches", workload_family="w",
                            fault_distribution="d")
    ev = CorrelationEvidence("a", "b", "producer-algorithm", 3000, 0, 0.0, 0.95, ("M",), c)
    r = derive(a, b, fault_model=fm, op="linalg.solve", workload_family="w", evidence=[ev])
    assert r.independent is True and r.derivation == "measured", r.reasons
    r0 = derive(a, b, fault_model=fm, op="linalg.solve", require="claimed")
    assert r0.per_class["producer-algorithm"].verdict == "no-shared-cause"
    assert r0.per_class["producer-algorithm"].derivation == "claimed"
    b.atoms["module"] = set(b.atoms["module"]) | {"copied.py@" + "a" * 16}   # the producer's code, by content
    rc = derive(a, b, fault_model=fm, op="linalg.solve", require="claimed")
    assert rc.per_class["producer-algorithm"].verdict == "common-cause"


@pytest.mark.parametrize("trials,misses", [(np.int64(3000), np.int64(0)), (np.int32(400), 0), (3000, np.uint8(0))])
def test_r2_numpy_integer_counts_are_counts(trials, misses):
    """Campaign counts that arrive as NumPy integers are counts. Catches:
    evidence refused as 'counts invalid' for np.int64 (fails closed, but
    wrong)."""
    a, b, ev = _lib_ev(trials, misses)
    r = derive(a, b, evidence=[ev], **_lib())
    assert r.independent is True and r.derivation == "measured", r.reasons


@pytest.mark.parametrize("trials,misses", [(np.bool_(True), 0), (3000, np.float64(0.0)), (3000, False)])
def test_r2_non_integer_counts_stay_refused(trials, misses):
    """Guard (passes before and after): booleans and floats are not counts."""
    a, b, ev = _lib_ev(trials, misses)
    r = derive(a, b, evidence=[ev], **_lib())
    assert r.independent is False and "counts" in " ".join(r.reasons)
