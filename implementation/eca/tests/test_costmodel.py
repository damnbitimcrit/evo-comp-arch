"""Evidence-driven engine choice (D-ref-impl-02): entries speak only inside
their tested conditions; nothing is extrapolated."""
from eca.costmodel import Conditions, CostModel, Entry
from eca.costmodel import Features as _Features


def _e(mix, n, kappa, succ, trials=7, energy=1.0, params=()):
    from eca import mlog
    ci = mlog.proportion_ci(succ, trials)
    return Entry(Conditions("linalg.solve", mix, "dev", (n, n), (kappa, kappa), tuple(sorted(params))),
                 trials, succ, (ci["lo"], ci["hi"]), energy, 0.1, 3, ["test"])


_ENTRY = Conditions("linalg.solve", "-", "dev", (0, 0), (0.0, 0.0))


def Features(op, n, kappa=None, engine_params=None):            # noqa: N802
    """A request that states the conditions the entries above were measured
    under (workload family 'dev', emulated, the default vehicle, kappa in the
    2-norm). Review H-F1/H-F2 made these conditions of every match: a request
    that leaves them unstated has no evidence (see tests/test_review_hybrid.py),
    so these tests state them and keep their assertions unchanged."""
    return _Features(op, n, kappa, engine_params if engine_params is not None else {}, workload_family="dev",
                     emulated=_ENTRY.emulated, vehicle=_ENTRY.vehicle, kappa_norm=_ENTRY.kappa_norm)


def test_no_extrapolation_beyond_tested_kappa_or_size():
    """Catches: evidence at kappa 1e2 used for a kappa 1e3 request, or n=128 for n=256."""
    cm = CostModel([_e("analog-ir", 128, 1e2, 7, params=(("sigma_prog", 0.005),))])
    f = Features("linalg.solve", 128, 1e2, {"analog-ir": {"sigma_prog": 0.005}})
    assert cm.matching(f)
    assert not cm.matching(Features("linalg.solve", 128, 1e3, f.engine_params))
    assert not cm.matching(Features("linalg.solve", 256, 1e2, f.engine_params))


def test_different_engine_parameters_are_outside_the_tested_configuration():
    """Catches: a result measured at sigma_prog 0.5% applied to a 5% engine
    (analog results are findings under their configuration, not properties
    of analog computing)."""
    cm = CostModel([_e("analog-ir", 128, 1e2, 7, params=(("sigma_prog", 0.005),))])
    assert not cm.matching(Features("linalg.solve", 128, 1e2, {"analog-ir": {"sigma_prog": 0.05}}))
    assert not cm.matching(Features("linalg.solve", 128, 1e2, {}))


def test_unknown_kappa_means_no_evidence():
    cm = CostModel([_e("fp64", 128, 1e2, 7)])
    assert cm.recommend(Features("linalg.solve", 128, None), ["fp64"])[0]["status"] == "no-evidence"


def test_recommend_orders_supported_by_cost_then_default_then_refuted():
    """Catches: a refuted mix ranked above an untested one, or supported
    mixes not ordered by the objective."""
    p = {"analog-ir": {"sigma_prog": 0.05}}
    cm = CostModel([_e("fp64", 128, 1e2, 7, energy=2.0), _e("ir/f32", 128, 1e2, 7, energy=0.5),
                    _e("analog-ir", 128, 1e2, 0, params=(("sigma_prog", 0.05),))])
    rec = cm.recommend(Features("linalg.solve", 128, 1e2, p), ["analog-ir", "gmres-ir/f16", "fp64", "ir/f32"])
    assert [r["mix"] for r in rec] == ["ir/f32", "fp64", "gmres-ir/f16", "analog-ir"]
    assert [r["status"] for r in rec] == ["supported", "supported", "no-evidence", "refuted"]


def test_small_samples_stay_inconclusive():
    """With 3 of 3 successes the Clopper-Pearson lower limit is 0.29 < 0.5:
    not enough evidence to call a mix supported."""
    cm = CostModel([_e("fp64", 128, 1e2, 3, trials=3)])
    assert cm.recommend(Features("linalg.solve", 128, 1e2), ["fp64"])[0]["status"] == "inconclusive"


def test_save_load_roundtrip(tmp_path):
    cm = CostModel([_e("analog-ir", 128, 1e2, 7, params=(("sigma_prog", 0.005),))])
    p = tmp_path / "cm.json"
    cm.save(str(p))
    cm2 = CostModel.load(str(p))
    assert cm2.entries[0].conditions == cm.entries[0].conditions
