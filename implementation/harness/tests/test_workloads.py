from __future__ import annotations

import json

import numpy as np
import pytest

from sq0h.workloads import commit_reveal as cr
from sq0h.workloads import linsys, sets


def test_reproducible_and_order_independent():
    a = linsys.make("s", b"seed", "svd-geometric", 12, 1e6, 3)
    b = linsys.make("s", b"seed", "svd-geometric", 12, 1e6, 3)
    c = linsys.make("s", b"seed", "svd-geometric", 12, 1e6, 4)
    assert np.array_equal(a.A, b.A) and np.array_equal(a.b, b.b)
    assert not np.array_equal(a.A, c.A)


@pytest.mark.parametrize("cls", sorted(linsys.PRESCRIBED_KAPPA))
def test_prescribed_kappa_realized(cls):
    inst = linsys.make("s", b"seed", cls, 24, 1e7, 0)
    k = np.linalg.cond(inst.A, 2)
    assert abs(k / 1e7 - 1) < 1e-3


def test_dev_set_size():
    n = sum(1 for _ in sets.instances(sets.LINSYS_DEV_V1))
    # 4 prescribed classes x 3 n x 4 kappas x 3 + 4 other classes x 3 n x 3
    assert n == 4 * 3 * 4 * 3 + 4 * 3 * 3


def test_heldout_needs_bundle():
    with pytest.raises(ValueError):
        next(sets.instances(sets.LINSYS_HELDOUT_V1))


def test_commit_reveal_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(cr, "heldout_dir", lambda: str(tmp_path / "heldout"))
    secret = tmp_path / "outside" / "s.json"
    monkeypatch.setattr(cr, "repo_root", lambda: str(tmp_path / "repo"))
    b = cr.new_linsys_bundle()
    rec = cr.commit("t-set", "g", "1", b, public_params={}, reveal_condition="test", secret_path=str(secret))
    assert len(rec["commitment_sha256"]) == 64
    assert cr.verify_reveal("t-set", b)
    tampered = json.loads(json.dumps(b))
    tampered["kappas"][0] *= 2
    assert not cr.verify_reveal("t-set", tampered)
    with pytest.raises(ValueError):
        cr.commit("t-set", "g", "1", b, public_params={}, reveal_condition="t", secret_path=str(tmp_path / "x.json"))
    with pytest.raises(ValueError):  # never inside the repository
        cr.commit("t2", "g", "1", b, public_params={}, reveal_condition="t",
                  secret_path=str(tmp_path / "repo" / "s.json"))


def test_reference_solution_accuracy():
    inst = linsys.make("s", b"seed", "svd-geometric", 10, 1e8, 0)
    x, info = linsys.reference_solution(inst.A, inst.b)
    assert info["converged"]
    # residual of the reference in exact arithmetic is tiny relative to b
    import mpmath
    r = max(abs(mpmath.mpf(float(inst.b[i])) - mpmath.fsum(mpmath.mpf(float(inst.A[i, j])) * x[j] for j in range(10)))
            for i in range(10))
    assert float(r) < 1e-25 * float(np.max(np.abs(inst.b)))
