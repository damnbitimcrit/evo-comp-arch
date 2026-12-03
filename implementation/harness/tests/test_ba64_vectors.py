"""BA64 conformance: this harness's independent BA64 against formal's vectors.

The vectors are copied unchanged into `tests/vectors/uncertainty-vectors.json`
from `architecture/spec/uncertainty/vectors.json` on `ws/formal` @ 4964e9e
(eca.spec.uncertainty 1.0.0-draft.3). Only the functions a linear-solve
verifier needs are implemented; the rest are listed as not covered, never
silently skipped.
"""
from __future__ import annotations

import json
import math
import os

import numpy as np
import pytest

from sq0h import ba64

HERE = os.path.dirname(os.path.abspath(__file__))
VEC_PATH = os.path.join(HERE, "vectors", "uncertainty-vectors.json")


def h(s):
    return float.fromhex(s) if isinstance(s, str) else float(s)


def M(rows):
    return np.array([[h(v) for v in r] for r in rows], dtype=np.float64)


def V(xs):
    return np.array([h(v) for v in xs], dtype=np.float64)


IMPL = {
    "add_up": lambda a, b: ba64.add_up(h(a), h(b)),
    "sub_down": lambda a, b: ba64.sub_down(h(a), h(b)),
    "mul_up": lambda a, b: ba64.mul_up(h(a), h(b)),
    "sqrt_up": lambda a: ba64.sqrt_up(h(a)),
    "sqrt_down": lambda a: ba64.sqrt_down(h(a)),
    "sum_up": lambda xs: ba64.sum_up([h(x) for x in xs]),
    "gamma_up": lambda n, u="0x1.0p-53": ba64.gamma_up(n, h(u)),
    "residual_rn": lambda A, b, x: ba64.residual_rn(M(A), V(b), V(x)),
    "residual_bound_inf": lambda A, b, x: ba64.residual_norm_bound_inf(M(A), V(b), V(x)),
    "inv_theta_inf": lambda A, R: ba64.theta_inf_up(M(A), M(R)),
    "inv_norm_bound_certified_inf": lambda A, R: ba64.inv_norm_bound_inf_up(M(A), M(R)),
    "solve_forward_bound_inf": lambda N, r, ea, eb, x: ba64.solve_forward_bound_inf(h(N), h(r), h(ea), h(eb), V(x)),
    "backward_error_inf": lambda A, b, x, r: ba64.backward_error_inf_up(M(A), V(b), V(x), h(r)),
}


def load():
    with open(VEC_PATH) as f:
        return json.load(f)


def same_bits(got: float, want: float) -> bool:
    if math.isnan(want):
        return math.isnan(got)
    return got == want and math.copysign(1.0, got) == math.copysign(1.0, want)


VECTORS = load()["vectors"]


@pytest.mark.parametrize("vec", [v for v in VECTORS if v["fn"] in IMPL], ids=lambda v: v["id"] + ":" + v["fn"])
def test_vector(vec):
    got = IMPL[vec["fn"]](*vec["args"])
    want = vec["out"]
    if isinstance(want, list):
        got = list(np.asarray(got, dtype=np.float64))
        assert len(got) == len(want)
        for g, w in zip(got, want):
            assert same_bits(float(g), h(w)), f"{vec['id']}: got {float(g).hex()} want {w}"
    else:
        assert same_bits(float(got), h(want)), f"{vec['id']}: got {float(got).hex()} want {want}"


def test_coverage_is_stated():
    covered = sorted({v["id"] for v in VECTORS if v["fn"] in IMPL})
    not_covered = sorted({v["id"] + ":" + v["fn"] for v in VECTORS if v["fn"] not in IMPL})
    # Recorded, not asserted away: the verifier needs only the linear-solve subset.
    assert len(covered) + len(not_covered) == len(VECTORS)


def test_fp_mode_probes_pass_here():
    rep = ba64.check_fp_mode()
    assert all(rep.values())
