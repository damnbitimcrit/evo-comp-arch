"""Review findings H-F1 .. H-F10 on the first hybrid (cost model, refine
strategy, hybrid experiment scripts). Each test names the finding it pins and
fails on the code before the fix."""
import json
import math
import os
import sys
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("scipy")
pytest.importorskip("mpmath")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from eca import mlog                                                       # noqa: E402
from eca.core.value import f64_value                                       # noqa: E402
from eca.costmodel import Conditions, CostModel, Entry, Features  # noqa: E402

SWEEP_GENERAL = os.path.join(ROOT, "experiments", "results", "hybrid-sweep-general.json")
CFG = {"sigma_prog": 0.005, "p_stuck": 0.0, "nu_mean": 0.0, "nu_std": 0.0}
U64 = 2.0 ** -53


@pytest.fixture(scope="module")
def sweep():
    with open(SWEEP_GENERAL) as f:
        return json.load(f)


@pytest.fixture(scope="module")
def sweep_cm(sweep):
    from experiments.hybrid import evidence
    return evidence.build(sweep, SWEEP_GENERAL)


def _analog_request(sweep_cm, **override):
    """Features for analog-ir at sigma 0.005, kappa2 of the kappa=1e2 cell,
    stating exactly what the evidence was measured under, then `override`."""
    from experiments.hybrid import evidence
    e = next(x for x in sweep_cm.entries if x.conditions.mix == "analog-ir"
             and x.conditions.params()["analog.sigma_prog"] == 0.005 and x.conditions.kappa[0] > 50
             and x.conditions.kappa[1] < 200)
    params = {k: (list(v) if isinstance(v, tuple) else v) for k, v in e.conditions.engine_params}
    params.update({f"analog.{k}": v for k, v in override.items()})
    return Features("linalg.solve", 128, sum(e.conditions.kappa) / 2, {"analog-ir": params},
                    workload_family=evidence.family_id("general"), emulated=True, vehicle=e.conditions.vehicle,
                    kappa_norm="2"), e


# ------------------------------------------------------------------ H-F1 --
def test_hf1_reviewer_probe_request_has_no_evidence(sweep_cm):
    """Catches: the reviewer's probe (sigma 0.005, 4-bit DAC/ADC, p_stuck 1e-2,
    range 1000) matched the 8-bit, p_stuck-0 entry and came back 'supported'."""
    f2 = Features("linalg.solve", 128, 1e2, {"analog-ir": {"sigma_prog": 0.005, "adc_bits": 4, "dac_bits": 4,
                                                           "p_stuck": 0.01, "solve_out_range": 1000.0}})
    assert not sweep_cm.matching(f2, "analog-ir")
    assert [(r["mix"], r["status"]) for r in sweep_cm.recommend(f2, ["analog-ir"])] == [("analog-ir", "no-evidence")]


def test_hf1_sweep_entries_store_the_whole_datasheet(sweep_cm):
    """Catches: from_hybrid_sweep storing sigma_prog only, so converter bits,
    stuck cells, program-verify, drift and the output range were not conditions."""
    e = next(x for x in sweep_cm.entries if x.conditions.mix == "analog-ir")
    p = e.conditions.params()
    for k in ("adc_bits", "dac_bits", "p_stuck", "program_verify", "solve_out_range", "nu_mean", "nu_std",
              "drift_compensation", "sigma_read", "adc_range", "sigma_prog"):
        assert f"analog.{k}" in p, k
    assert p["analog.adc_bits"] == 8 and p["analog.p_stuck"] == 0.0 and p["analog.solve_out_range"] == 16.0
    assert dict(e.conditions.method)["gmres_maxit" if "gmres" in e.conditions.mix else "maxit"] is not None


def test_hf1_a_4bit_adc_request_does_not_match_8bit_evidence(sweep_cm):
    f, e = _analog_request(sweep_cm)
    assert sweep_cm.matching(f, "analog-ir") == [e]
    assert sweep_cm.recommend(f, ["analog-ir"])[0]["status"] == "supported"
    for k, v in (("adc_bits", 4), ("dac_bits", 4), ("p_stuck", 0.01), ("solve_out_range", 1.0),
                 ("program_verify", False)):
        g, _ = _analog_request(sweep_cm, **{k: v})
        assert not sweep_cm.matching(g, "analog-ir"), k


def test_hf1_match_is_two_sided():
    """Catches: one-sided matching. An entry that stored only sigma_prog (what
    the old from_hybrid_sweep wrote) spoke for a request with any other
    converter, stuck-cell or range setting; a request that omits a parameter
    the entry has is also no evidence."""
    ci = mlog.proportion_ci(7, 7)
    e = Entry(Conditions("linalg.solve", "analog-ir", "dev", (128, 128), (1e2, 1e2), (("sigma_prog", 0.005),)),
              7, 7, (ci["lo"], ci["hi"]), 1.0, 0.1, 3)
    cm = CostModel([e])
    base = dict(workload_family="dev", emulated=True, vehicle=e.conditions.vehicle, kappa_norm="2")
    assert cm.matching(Features("linalg.solve", 128, 1e2, {"analog-ir": {"sigma_prog": 0.005}}, **base))
    extra = {"analog-ir": {"sigma_prog": 0.005, "adc_bits": 4}}
    assert not cm.matching(Features("linalg.solve", 128, 1e2, extra, **base))
    e2 = Entry(Conditions("linalg.solve", "analog-ir", "dev", (128, 128), (1e2, 1e2),
                          (("adc_bits", 8), ("sigma_prog", 0.005))), 7, 7, (ci["lo"], ci["hi"]), 1.0, 0.1, 3)
    assert not CostModel([e2]).matching(Features("linalg.solve", 128, 1e2, {"analog-ir": {"sigma_prog": 0.005}},
                                                 **base))


def test_hf1_family_emulation_and_vehicle_must_be_stated_and_equal(sweep_cm):
    """Catches: an 'spd' (or sparse, or unstated-family) request matched by
    dense-general evidence; emulated and vehicle never compared."""
    f, e = _analog_request(sweep_cm)
    assert sweep_cm.matching(f, "analog-ir")
    for k, v in (("workload_family", "ref-impl-dev/spd"), ("workload_family", None), ("emulated", False),
                 ("emulated", None), ("vehicle", "python3.12+numpy1.26"), ("vehicle", None)):
        g = Features(f.op, f.n, f.kappa, f.engine_params, **{**dict(workload_family=f.workload_family,
                                                                     emulated=f.emulated, vehicle=f.vehicle,
                                                                     kappa_norm=f.kappa_norm), k: v})
        assert not sweep_cm.matching(g, "analog-ir"), (k, v)


# ------------------------------------------------------------------ H-F2 --
def test_hf2_kappa_is_the_measured_interval_in_its_norm(sweep, sweep_cm):
    """Catches: kappa stored as the single target point with no norm, so a
    measured 2-norm kappa (or a 1-norm Hager-Higham estimate) matched by
    accident or never."""
    rs = [r for r in sweep["runs"] if r["variant"] == "ir" and r["fmt"] == "f16" and r["kappa_target"] == 1e3]
    e = next(x for x in sweep_cm.entries if x.conditions.mix == "ir/f16" and x.conditions.kappa[0] > 500
             and x.conditions.kappa[1] < 2000)
    assert e.conditions.kappa == (min(r["kappa2"] for r in rs), max(r["kappa2"] for r in rs))
    assert e.conditions.kappa_norm == "2"
    from experiments.hybrid import evidence
    f = Features("linalg.solve", 128, rs[0]["kappa2"], {"ir/f16": {}}, workload_family=evidence.family_id("general"),
                 emulated=True, vehicle=e.conditions.vehicle, kappa_norm="2")
    assert sweep_cm.matching(f, "ir/f16") == [e]
    f.kappa_norm = "1"
    assert not sweep_cm.matching(f, "ir/f16")
    f.kappa_norm = None
    assert not sweep_cm.matching(f, "ir/f16")


def test_hf2_one_mix_id_one_method():
    """Catches: two method configurations (e.g. GMRES capped and uncapped)
    filed under one mix id, so the id no longer says what was run."""
    ci = mlog.proportion_ci(7, 7)
    mk = lambda m: Entry(Conditions("linalg.solve", "gmres-ir/f16", "dev", (128, 128), (1e6, 1e6),  # noqa: E731
                                    method=tuple(sorted(m.items()))), 7, 7, (ci["lo"], ci["hi"]), 1.0, 0.1, 3)
    cm = CostModel([mk({"gmres_maxit": 30})])
    with pytest.raises(ValueError, match="mix id"):
        cm.add(mk({"gmres_maxit": 128}))


def _small_sweep(n=32, kappa=1e5):
    from experiments.hybrid.kernel import run
    from experiments.hybrid.problems import make
    import platform
    runs = []
    for seed in range(7):
        p = make(n, kappa, seed)
        for v, f in (("analog-ir", "f16"), ("ir", "f16"), ("ir", "f32")):
            r = run(p, v, fmt=f, analog_config=CFG if v == "analog-ir" else None, analog_seed=1000 + seed)
            d = r.as_dict()
            d["sigma_prog"] = CFG["sigma_prog"] if v == "analog-ir" else None
            if v == "analog-ir":
                d["fmt"] = "none"
            runs.append(d)
    return {"meta": {"grid": {"family": "general", "n": n}, "python": platform.python_version(),
                     "numpy": np.__version__}, "runs": runs}


def test_hf2_sweep_evidence_reaches_the_refine_ladder_end_to_end(tmp_path):
    """Catches: the ladder queried the cost model by engine name ('analog',
    'fp16') while entries are keyed by mix id ('analog-ir', 'ir/f16'), so
    every rung was 'no-evidence' and the ladder fell back to descriptor cost
    order. Small sweep (n = 32, kappa 1e5, 7 problems) -> cost model ->
    RefineStrategy: fp32 supported (7/7), analog and fp16 refuted (0/7)."""
    from experiments.hybrid import coordinated as C
    from experiments.hybrid import evidence
    from experiments.hybrid.problems import make
    cm = evidence.build(_small_sweep(), "test small sweep")
    assert {e.conditions.mix: (e.successes, e.trials) for e in cm.entries} == \
        {"analog-ir": (0, 7), "ir/f16": (0, 7), "ir/f32": (7, 7)}
    p = make(32, 1e5, 3)
    r = C.run(p, "adaptive", analog_config=CFG, analog_seed=1003, workdir=str(tmp_path), costmodel=cm,
              kappa_hint=p.kappa2, kappa_norm="2", workload_family=evidence.family_id("general"))
    src = r["ladder_source"]
    assert "fp32=ir/f32:supported" in src and "analog=analog-ir:refuted" in src and "fp16=ir/f16:refuted" in src, src
    assert [st["rung"] for st in r["trace"]][0] == "fp32"
    assert r["status"] == "met"
    # the same request with its kappa in another norm, or an SPD family, has no evidence
    r2 = C.run(p, "adaptive", analog_config=CFG, analog_seed=1003, workdir=str(tmp_path), costmodel=cm,
               kappa_hint=p.kappa2, kappa_norm="1", workload_family=evidence.family_id("general"))
    assert "supported" not in r2["ladder_source"] and "refuted" not in r2["ladder_source"]
    r3 = C.run(p, "adaptive", analog_config=CFG, analog_seed=1003, workdir=str(tmp_path), costmodel=cm,
               kappa_hint=p.kappa2, kappa_norm="2", workload_family=evidence.family_id("spd"))
    assert "supported" not in r3["ladder_source"] and "refuted" not in r3["ladder_source"]


# ------------------------------------------------------------ H-F4, H-F5 --
def test_hf5_default_kernel_reproduces_the_committed_sweep_bit_for_bit(sweep):
    """Guard (passes before and after): range fitting is off by default, so
    the pre-registered sweep reproduces exactly."""
    from experiments.hybrid.kernel import run
    from experiments.hybrid.problems import make
    c = next(r for r in sweep["runs"] if r["variant"] == "analog-ir" and r["sigma_prog"] == 0.02
             and r["kappa_target"] == 100.0 and r["seed"] == 3)
    r = run(make(128, 100.0, 3), "analog-ir", analog_config={"sigma_prog": 0.02, "p_stuck": 0.0},
            analog_seed=1003).as_dict()
    assert r["eta_history"] == c["eta_history"] and r["counts"] == c["counts"] and r["energy"] == c["energy"]


def test_hf5_range_fitting_narrows_the_range_and_charges_every_solve():
    """Catches: no way to fit the analog output range (the seed's error was
    set by a 16x over-ranged ADC). With range_fit the first solve is
    repeated at a fitted range; both solves are counted."""
    from experiments.hybrid.kernel import run
    from experiments.hybrid.problems import make
    p = make(128, 10.0, 0)
    cfg = {"sigma_prog": 0.0, "p_stuck": 0.0}
    a = run(p, "seed-ir", fmt="bf16", analog_config=cfg, analog_seed=1000)
    b = run(p, "seed-ir", fmt="bf16", analog_config=cfg, analog_seed=1000, range_fit=True)
    assert a.counts["analog_solves"] == 1 and b.counts["analog_solves"] == 2
    assert b.counts["dac"] == b.counts["adc"] == 2 * p.n
    assert b.energy["analog_j"] > a.energy["analog_j"]
    assert b.seed_forward_error < a.seed_forward_error / 4      # 0.017 against 0.216 [computed]
    assert b.config["range_fit"] is True and a.config["range_fit"] is False


def test_hf4_hf5_sweep_meta_states_the_configuration(tmp_path):
    """Catches: the GMRES cap (30, 1e-6), solve_out_range 16 and the
    widen-only ranging rule were nowhere in the results."""
    from experiments.hybrid import sweep
    out = tmp_path / "s.json"
    sweep.main(["--out", str(out), "--limit", "2", "--n", "32"])
    d = json.loads(out.read_text())
    m = d["meta"]["config"]
    assert m["method"]["gmres_maxit"] == 30 and m["method"]["gmres_rtol"] == 1e-6
    assert m["analog_datasheet"]["0.05"]["solve_out_range"] == 16.0
    assert m["analog_datasheet"]["0.05"]["adc_bits"] == 8 and m["analog_datasheet"]["0.05"]["p_stuck"] == 0.0
    assert "never narrowed" in m["analog_ranging"]
    assert d["meta"]["kernel"]["path"].endswith("kernel.py") and len(d["meta"]["kernel"]["sha256"]) == 64
    assert all("config" in r and r["config"]["tol"] > 0 for r in d["runs"])


def test_hf4_hf5_followup_is_labelled_post_hoc_and_records_its_configuration(tmp_path):
    from experiments.hybrid import followup
    out = tmp_path / "f.json"
    followup.main(["--out", str(out), "--limit", "12", "--n", "32"])
    d = json.loads(out.read_text())
    assert "POST-HOC" in d["meta"]["post_hoc"] and all(r["post_hoc"] for r in d["runs"])
    assert d["meta"]["kernel"]["commit"] is not None and "OPENBLAS_NUM_THREADS" in d["meta"]
    labels = {r["label"] for r in d["runs"]}
    assert {"gmres-ir+uncapped", "analog-ir+fit", "analog-ir"} <= labels
    unc = next(r for r in d["runs"] if r["label"] == "gmres-ir+uncapped")
    assert unc["config"]["gmres_maxit"] == 32 and unc["config"]["gmres_rtol"] == 1e-10
    fit = next(r for r in d["runs"] if r["label"] == "analog-ir+fit")
    assert fit["config"]["range_fit"] is True
    # it never claims to be the sweep, and its mix ids differ from the sweep's
    from experiments.hybrid import evidence
    assert {evidence.mix_id(r) for r in d["runs"]} >= {"gmres-ir+uncapped/f16", "analog-ir+fit"}


# ------------------------------------------------------------------ H-F6 --
def _run(label, conv, its, energy, fe=1e-15, seed=0, kappa=1e2, sigma=None, fmt="f16", final_eta=1e-16,
         stop="tolerance"):
    v = label.split("+")[0]
    return {"variant": v, "label": label, "fmt": fmt, "sigma_prog": sigma, "kappa_target": kappa, "seed": seed,
            "converged": conv, "iterations": its, "inner_iterations": 0, "final_eta": final_eta,
            "forward_error": fe, "seed_forward_error": 0.2 if v.startswith("seed-") else None,
            "kappa1_estimate": None, "kappa1": 1.0, "stop_reason": stop if conv else "stagnated",
            "energy": {"total_j": energy, "digital_j": energy, "conversion_j": 0.0, "analog_j": 0.0},
            "counts": {"conversions_fmt": 1, "dac": 0, "adc": 0, "analog_solves": 1 if v != "ir" else 0},
            "times_s": {"total": 0.1}}


def test_hf6_every_count_and_median_carries_its_interval():
    from experiments.hybrid import analyze as A
    runs = [_run("ir", False, 50, 1.0, seed=s) for s in range(7)] + \
           [_run("ir", True, 3 + s % 2, 1.0, seed=s, kappa=1e1) for s in range(7)]
    t = A.table_convergence(runs)
    assert "0/7 [0.00, 0.41]" in t and "7/7 [0.59, 1.00]" in t
    assert "it 3 [3, 4] n=7" in t
    runs[0]["forward_error"] = float("nan")
    assert "(1 non-finite dropped)" in A.table_forward(runs)
    assert "n=6" in A.table_forward(runs)


def test_hf6_seed_energy_difference_only_over_both_converged_pairs():
    """Catches: a Delta energy over pairs where neither run converged, which
    read as the seed saving energy when both failed."""
    from experiments.hybrid import analyze as A
    runs = []
    for s in range(7):
        runs.append(_run("ir", False, 5, 10.0, seed=s, kappa=1e7))
        runs.append(_run("seed-ir", False, 4, 5.0, seed=s, kappa=1e7, sigma=0.0))
    t = A.table_seed(runs)
    row = [ln for ln in t.splitlines() if ln.startswith("| seed-ir vs ir")][0]
    assert "0/7 [0.00, 0.41]" in row and "0/0" in row
    assert "-5.00e+00" not in row and row.rstrip(" |").endswith("—")
    runs2 = []
    for s in range(7):
        runs2.append(_run("ir", True, 5, 10.0, seed=s))
        runs2.append(_run("seed-ir", s < 3, 4, 12.0, seed=s, sigma=0.0))
    row2 = [ln for ln in A.table_seed(runs2).splitlines() if ln.startswith("| seed-ir vs ir")][0]
    assert "3/7 [0.10, 0.82]" in row2 and "+2.00e+00 [range +2.00e+00, +2.00e+00] n=3" in row2
    assert "3/3 [0.29, 1.00]" in row2         # seed saved >= 1 iteration, with its CP interval


# ------------------------------------------------------------------ H-F7 --
def test_hf7_sample_size_statement_matches_the_computation():
    """Catches: 'n = 7 is the smallest n with a 95% median interval' (it is 6),
    and no statement of the convergence-proportion resolution."""
    from experiments.hybrid import sweep
    d = sweep.design_resolution()
    assert d["median_interval_min_n"] == 6
    mlog.median_ci(list(range(6)))                       # n = 6 suffices
    with pytest.raises(ValueError):
        mlog.median_ci(list(range(5)))
    assert d["median_interval_coverage"] == pytest.approx(1 - 2 / 128)
    assert d["proportion_ci_zero"][1] == pytest.approx(0.4096, abs=1e-3)
    assert "smallest n for which" not in sweep.__doc__ and "[0, 0.41]" in sweep.__doc__


# ------------------------------------------------------------------ H-F9 --
def test_hf9_divergence_to_inf_is_not_stagnation():
    """Catches: the committed run (seed-ir, f16, sigma 0.05, kappa 1e5, seed 2)
    reaches eta = inf after more than 3 iterations and was labelled
    'stagnated' because the stagnation rule ran first."""
    from experiments.hybrid.kernel import run
    from experiments.hybrid.problems import make
    r = run(make(128, 1e5, 2), "seed-ir", fmt="f16", analog_config={"sigma_prog": 0.05, "p_stuck": 0.0},
            analog_seed=1002)
    assert not math.isfinite(r.final_eta) and len(r.eta_history) >= 4
    assert r.stop_reason == "diverged"


def test_hf9_analysis_relabels_committed_results(sweep, tmp_path):
    from experiments.hybrid import analyze as A
    from experiments.hybrid import log_results as L
    fixed = [r for r in A.relabel(sweep["runs"]) if r.get("stop_reason_corrected_in_analysis")]
    assert [(r["variant"], r["fmt"], r["sigma_prog"], r["kappa_target"], r["seed"], r["stop_reason_recorded"])
            for r in fixed] == [("seed-ir", "f16", 0.05, 1e5, 2, "stagnated")]
    assert "relabelled 'diverged'" in A.corrections(A.relabel(sweep["runs"]))
    cell = [r for r in sweep["runs"] if r["variant"] == "seed-ir" and r["fmt"] == "f16"
            and r["sigma_prog"] == 0.05 and r["kappa_target"] == 1e5]
    gm = [r for r in sweep["runs"] if r["variant"] == "gmres-ir" and r["fmt"] == "f16" and r["kappa_target"] == 1e6]
    src = tmp_path / "cell.json"
    src.write_text(json.dumps({"meta": sweep["meta"], "runs": cell + gm}))
    log = tmp_path / "log.jsonl"
    L.log_sweep(str(src), "test", log_path=str(log))
    recs = [json.loads(ln) for ln in log.read_text().splitlines()]
    seed = next(r for r in recs if "seed-ir" in r["subject"])
    # the cell's seed 2 reached eta = inf (recorded 'stagnated'); the other 6 stagnated at finite eta
    assert seed["detail"]["stop_reasons"] == {"diverged": 1, "stagnated": 6}
    corr = seed["detail"]["stop_reason_corrections"]
    assert [(c["seed"], c["recorded"], c["corrected"]) for c in corr] == [(2, "stagnated", "diverged")]
    assert "corrected in analysis" in corr[0]["why"]
    assert seed["detail"]["forward_error"]["dropped"] == 1
    g = next(r for r in recs if "gmres-ir" in r["subject"])
    assert g["detail"]["configuration"]["method"]["gmres_maxit"] == 30
    assert g["detail"]["configuration"]["method"]["gmres_rtol"] == 1e-6


# ----------------------------------------------------------------- H-F10 --
def _cm(coef):
    return {"time_ns": {"terms": [{"coef": coef, "pow": {"n": 1}}]},
            "energy_j": {"terms": [{"coef": coef * 1e-12, "pow": {"n": 1}}]},
            "memory_bytes": {"terms": [{"coef": 64, "pow": {"n": 1}}]}, "kind": "upper", "provenance": "claimed"}


def _engine(name, family, params, coef, reprs=("f64",)):
    em = {"family": family, "params": params, "provenance": "claimed"}
    ops = []
    for op, slots in (("arith.mul", 2), ("linalg.matvec", 2), ("arith.add", 2)):
        cm = _cm(coef)
        if op == "linalg.matvec":
            cm = {**cm, "time_ns": {"terms": [{"coef": coef, "pow": {"m": 1, "n": 1}}]},
                  "energy_j": {"terms": [{"coef": coef * 1e-12, "pow": {"m": 1, "n": 1}}]},
                  "memory_bytes": {"terms": [{"coef": 64, "pow": {"m": 1, "n": 1}}]}}
        ops.append({"op": op, "error_model": em, "cost_model": cm,
                    "inputs": [{"name": f"i{k}", "reprs": list(reprs)} for k in range(slots)]})
    return SimpleNamespace(descriptor={"name": name, "operations": ops}, id=name)


def _ctx(req, engines, n=16):
    rng = np.random.default_rng(0)
    A, b = rng.standard_normal((n, n)), rng.standard_normal(n)
    return SimpleNamespace(registry=SimpleNamespace(engines={e.id: e for e in engines}), req=req,
                           inputs=[f64_value(A), f64_value(b)], notes=[],
                           order_key=lambda v: (v.time_ns, v.energy_j, v.memory_bytes)), A, b


def _req(eta_target, A, b):
    nA, nb = float(np.max(np.sum(np.abs(A), axis=1))), float(np.max(np.abs(b)))
    return {"accuracy": {"mode": "abs", "sense": "backward", "norm": "max", "gran": "tensor",
                         "eps": eta_target * max(nA, nb)}}


def test_hf10_required_residual_precision_follows_the_requirement():
    from eca.coordinator.strategies.refine import RESIDUAL_MARGIN, required_residual_u
    for n in (1, 2, 64, 128, 4096):
        u = required_residual_u({"accuracy": {"mode": "abs", "sense": "backward", "norm": "max", "gran": "tensor",
                                              "eps": 16 * n * U64 * 3.0}}, n, 3.0, 1.0)
        assert U64 <= u < 2.0 ** -24          # binary64 qualifies for HPL-MxP's target, binary32 does not
        assert u == pytest.approx(16 * n * U64 / (RESIDUAL_MARGIN * (n + 1)))
    assert required_residual_u({"accuracy": {"mode": "abs", "sense": "forward", "norm": "max", "gran": "tensor",
                                             "eps": 1e-3}}, 8, 1.0, 1.0) is None
    assert required_residual_u({"accuracy": "any"}, 8, 1.0, 1.0) is None


def test_hf10_residual_engine_is_chosen_from_the_requirement_not_fixed_to_binary64():
    """Catches: the residual engine had to be ieee-rn at u <= 2^-53 with 'f64'
    inputs whatever the requirement, so a looser requirement could never use
    a cheaper residual engine, and a 'bounded' (e.g. exact dot product)
    engine was excluded by construction. The first hybrid's requirement
    still gets the binary64 engine."""
    from eca.coordinator.strategies.refine import RefineStrategy
    b64 = _engine("b64", "ieee-rn", {"u": U64, "eta": 5e-324}, 10.0)
    f32 = _engine("f32acc", "ieee-rn", {"u": 2.0 ** -24, "eta": 1e-45}, 1.0)
    noisy = _engine("noisy", "gaussian-noise", {"sigma_abs": 0, "sigma_rel": 1e-20}, 0.1)
    no64 = _engine("no-f64", "ieee-rn", {"u": U64 / 2, "eta": 5e-324}, 0.5, reprs=("f32",))
    S = RefineStrategy()
    ctx, A, b = _ctx(None, [b64, f32, noisy, no64])
    n = A.shape[0]
    ctx.req = _req(16 * n * U64, A, b)                     # the first hybrid's requirement
    assert S._residual_engine(ctx) is b64
    ctx.req = _req(1e-3, A, b)                             # a looser one: binary32 residuals suffice
    assert S._residual_engine(ctx) is f32
    exact = _engine("exact-dot", "bounded", {"abs": 0.0, "rel": U64 / 4}, 5.0)
    ctx2, A, b = _ctx(None, [b64, exact])
    ctx2.req = _req(16 * n * U64, A, b)
    assert S._residual_engine(ctx2) is exact               # certifies, and is cheaper
    ctx3, A, b = _ctx(None, [f32, noisy])
    ctx3.req = _req(16 * n * U64, A, b)
    assert S._residual_engine(ctx3) is None and any("RI-L03" in s for s in ctx3.notes)


def test_hf10_shipped_coordinated_run_keeps_digital64_residuals(tmp_path):
    """The first hybrid's requirement through the coordinator still computes
    its residuals on the binary64 engine (shipped behaviour kept)."""
    from experiments.hybrid import coordinated as C
    from experiments.hybrid.problems import make
    r = C.run(make(32, 1e2, 0), "ir/f32", workdir=str(tmp_path))
    notes = " ".join(r["stats"].get("notes", []))
    assert "residual engine digital64: cheapest certifying" in notes
    assert r["status"] == "met"


def test_current_vehicle_names_this_runtime():
    import platform

    from eca.costmodel import current_vehicle
    assert current_vehicle() == f"python{'.'.join(platform.python_version().split('.')[:2])}+numpy" \
                                f"{'.'.join(np.__version__.split('.')[:2])}"
