"""The first hybrid through the coordinator: composite refinement steps over
eca.xf boundaries, each iterate certified by exp-framework's verifier, must
reproduce the bare kernel's iterates bit for bit (same engines, same seeds,
drift off so that the coordinator's virtual device clock and the bare
kernel's agree)."""
import os
import sys

import numpy as np
import pytest

pytest.importorskip("scipy")
pytest.importorskip("mpmath")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from experiments.hybrid import coordinated as C          # noqa: E402
from experiments.hybrid.kernel import run                 # noqa: E402
from experiments.hybrid.problems import make              # noqa: E402

CFG = {"sigma_prog": 0.005, "p_stuck": 0.0, "nu_mean": 0.0, "nu_std": 0.0}


@pytest.mark.parametrize("cvar,bvar,fmt", [("analog-ir", "analog-ir", "f16"), ("ir/f16", "ir", "f16"), ("ir/f32", "ir", "f32")])
def test_coordinated_refinement_is_bit_identical_to_bare(tmp_path, cvar, bvar, fmt):
    """Catches: a contract layer that changes the numerics (re-encoding,
    a residual computed differently, a correction rounded through a carrier),
    or a strategy that feeds the wrong iterate forward."""
    p = make(64, 1e2, 0)
    r = C.run(p, cvar, analog_config=CFG, analog_seed=1000, workdir=str(tmp_path))
    assert r["status"] == "met"
    assert r["trace"] and r["trace"][-1]["left"] == "committed", "the refinement itself must commit"
    ncorr = sum(len(st["steps"]) for st in r["trace"]) - 1
    _, xb = run(p, bvar, fmt=fmt, analog_config=CFG, analog_seed=1000, tol=0.0, maxit=ncorr,
                stagnation=float("inf"), want_x=True)
    assert np.array_equal(r["x"], xb)
    assert r["outcome"]["evidence"]["integrity"]["independent"] is False


def test_adaptive_ladder_commits_with_certified_backward_bound(tmp_path):
    """The adaptive ladder (analog, then fp16, then fp32, fallback last) meets
    the backward-error requirement, and the committed bound is the verifier's
    certified backward bound."""
    p = make(64, 1e3, 1)
    r = C.run(p, "adaptive", analog_config=CFG, analog_seed=1001, workdir=str(tmp_path))
    assert r["status"] == "met"
    res = r["outcome"]["result"]
    assert res["bound"]["sense"] == "backward"
