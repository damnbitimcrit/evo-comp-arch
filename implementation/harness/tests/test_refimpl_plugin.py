"""The sq0h linear-solve verifier as a ref-impl plug-in, through ref-impl's public interface only.

Uses ref-impl's loader (`eca.engines.loader.load_manifest`), verifier API
(`eca.verifiers.api`), value types (`eca.core.value`) and derived-independence
profile (`eca.verifiers.independence.derive_profile`) from a read-only worktree
of `ws/ref-impl` (default /home/user/wt/ref-impl, override with SQ0_REFIMPL_ECA).
Skipped if that tree is absent.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

ECA = os.environ.get("SQ0_REFIMPL_ECA", "/home/user/wt/ref-impl/implementation/eca")
HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(os.path.dirname(HERE), "plugins", "sq0h-linsolve", "sq0h-linsolve.plugin.json")

pytestmark = pytest.mark.skipif(not os.path.isdir(os.path.join(ECA, "eca")), reason=f"ref-impl tree not at {ECA}")


@pytest.fixture(scope="module")
def eca():
    if ECA not in sys.path:
        sys.path.insert(0, ECA)
    from eca.core import value
    from eca.engines import loader
    from eca.verifiers import api
    return loader, api, value


def test_loads_through_refimpl_loader(eca):
    loader, api, value = eca
    h = loader.load_manifest(MANIFEST)
    assert h.kind == "verifier" and h.lineage == "sq0-harness-verifiers"
    assert {c["method"] for c in h.descriptor["checks"]} == {
        "residual-rigal-gaches", "residual-approx-inverse", "residual-condition-estimate"}


@pytest.mark.parametrize("method", ["residual-rigal-gaches", "residual-approx-inverse", "residual-condition-estimate"])
def test_check_through_refimpl_types(eca, method):
    loader, api, value = eca
    h = loader.load_manifest(MANIFEST)
    rng = np.random.default_rng(5)
    A = rng.standard_normal((12, 12))
    b = rng.standard_normal(12)
    x = np.linalg.solve(A, b)
    sense = "backward" if method == "residual-rigal-gaches" else "forward"
    claim = (value.Bound("abs", sense="backward", eps=[1e-6, 1e-6]) if sense == "backward"
             else value.Bound("abs", sense="forward", eps=[1e-6]))
    cand = value.f64_value(x, bound=claim, prov=value.Prov("engine-output", op="linalg.solve"))
    req = api.CheckRequest(op="linalg.solve", candidate=cand, inputs=[value.f64_value(A), value.f64_value(b)],
                           method=method)
    res = h.instance.check(req)
    assert res.verdict == "pass", res.detail.get("reason")
    est = res.established
    assert est.prov.origin == "verifier-output" and est.prov.producer == h.id
    assert est.bound.sense == sense and est.bound.kind == "abs"
    assert np.array_equal(est.data, x)


def test_unconvertible_input_bound_gives_unknown(eca):
    loader, api, value = eca
    h = loader.load_manifest(MANIFEST)
    A = np.eye(3) * 2
    b = np.ones(3)
    x = np.full(3, 0.5)
    rel_A = value.f64_value(A, bound=value.Bound("rel", eps=[1e-8]))
    cand = value.f64_value(x, bound=value.Bound("abs", eps=[1e-3]), prov=value.Prov("engine-output"))
    res = h.instance.check(api.CheckRequest(op="linalg.solve", candidate=cand, inputs=[rel_A, value.f64_value(b)],
                                            method="residual-approx-inverse"))
    assert res.established.bound.kind == "unknown" and res.verdict == "fail"


def test_refimpl_derivation_of_this_verifier(eca):
    """What ref-impl's derived-independence profile records about this verifier.

    Not an assertion of independence (D-ref-impl-01: independence is derived per
    fault model, never declared). It checks that the profile sees the
    dependencies a common cause could run through: the shared process and host,
    numpy and its BLAS, scipy (LAPACK dgecon in the modelled route), and the
    authoring model family from commit trailers.
    """
    loader, api, value = eca
    from eca.verifiers import independence
    h = loader.load_manifest(MANIFEST)
    p = independence.derive_profile(h)
    assert p.version == h.descriptor["implementation"]["version"]
    libs = p.atoms.get("library", set())
    assert any(a.startswith("numpy==") for a in libs)
    assert p.atoms.get("process") and p.atoms.get("environment")
    assert p.atoms.get("lineage") == {"sq0-harness-verifiers"}
    # The adapter decodes inputs with ref-impl's own value types, so the plug-in
    # route shares code with ref-impl's engines (a real common-cause path).
    assert any(m.startswith("eca/core/value.py@") for m in p.atoms.get("module", set()))


@pytest.mark.xfail(strict=True, reason=(
    "FINDING for ref-impl (exp-framework, 2026-12-02): derive_profile's static import closure treats sq0h as an "
    "opaque external package and does not follow imports made inside functions, so scipy (LAPACK dgecon, used by "
    "residual-condition-estimate) is missing from the verifier's profile; the derivation can under-report a "
    "common cause. strict: this test starts failing when ref-impl fixes it, and must then be turned into a plain test."))
def test_refimpl_profile_sees_lapack_dependency(eca):
    loader, api, value = eca
    from eca.verifiers import independence
    p = independence.derive_profile(loader.load_manifest(MANIFEST))
    assert any(a.startswith("scipy==") for a in p.atoms.get("library", set()))
