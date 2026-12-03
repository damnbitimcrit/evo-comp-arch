"""Smoke check of the vectorized BA64 core against the vendored reference
(the exhaustive comparison is tests/test_ba64.py)."""
import numpy as np

from eca import formalref
from eca.core import ba64


def test_elementwise_and_sums_match_reference():
    R = formalref.uncertainty()
    rng = np.random.default_rng(1)
    a = rng.standard_normal(200) * 10.0 ** rng.integers(-300, 300, 200)
    b = rng.standard_normal(200) * 10.0 ** rng.integers(-300, 300, 200)
    for f, g in ((ba64.add_up, R.add_up), (ba64.mul_up, R.mul_up), (ba64.sub_down, R.sub_down)):
        got = f(a, b)
        want = [g(float(x), float(y)) for x, y in zip(a, b)]
        assert np.array_equal(got.view(np.uint64), np.array(want).view(np.uint64))
    M = np.abs(rng.standard_normal((7, 13)))
    v = np.abs(rng.standard_normal(13))
    want = [R.sum_up([R.mul_up(float(M[i, j]), float(v[j])) for j in range(13)]) for i in range(7)]
    assert np.array_equal(ba64.matvec_up(M, v), np.array(want))
    assert ba64.gamma_up(100) == R.gamma_up(100)
    assert ba64.mul_up(0.0, np.inf) == R.mul_up(0.0, float("inf"))
