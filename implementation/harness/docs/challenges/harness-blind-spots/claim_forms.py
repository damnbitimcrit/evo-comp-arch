"""Blind spot B9: true claims the verifier cannot confirm because of their form.

eca.verifier's verdict is `pass` iff the established bound is at least as
strong as the claim (linsolve._verdict). For a backward claim (eps_A, eps_b)
the established pair from Rigal-Gaches is (eta ||A||, eta ||b||), compared
component-wise. A backward claim is true iff ||b - A x||_inf <= eps_A ||x||_inf
+ eps_b (Rigal-Gaches theorem, inf-norm), so every split of the residual
between A and b is a true claim; only the proportional one can pass.

    cd implementation/harness && PYTHONPATH=. python3 docs/challenges/harness-blind-spots/claim_forms.py

Unlogged. Runtime < 1 s.
"""
from __future__ import annotations

import json
import math
from fractions import Fraction

import numpy as np

from sq0h.verifiers import linsolve as L
from sq0h.workloads import sets


def exact_res_norm(A, b, x):
    n = len(b)
    xs = [Fraction(float(v)) for v in x]
    return max(abs(Fraction(float(b[i])) - sum(Fraction(float(A[i, j])) * xs[j] for j in range(n))) for i in range(n))


def main():
    out = {"instances": 0, "all_in_b_true_and_failed": 0, "all_in_A_true_and_failed": 0,
           "proportional_x1.01_true_and_passed": 0}
    for inst in sets.instances(sets.LINSYS_DEV_V1, n_filter=[8]):
        A, b = inst.A, inst.b
        x = np.linalg.solve(A, b)
        r = exact_res_norm(A, b, x)
        xn = Fraction(float(np.max(np.abs(x))))
        nA = Fraction(float(np.max(np.sum(np.abs(A), axis=1))))
        nb = Fraction(float(np.max(np.abs(b))))
        out["instances"] += 1
        # claim 1: all of the residual on b (dA = 0): x solves A x = b + db, ||db|| = ||r||
        eb = math.nextafter(float(r), math.inf) * 1.01
        c1 = {"sense": "backward", "eps_A": 0.0, "eps_b": eb}
        assert r <= Fraction(eb)                                   # the claim is true
        e1 = L.check(A, b, x, "residual-rigal-gaches", claim=c1)
        out["all_in_b_true_and_failed"] += e1.verdict == "fail"
        # claim 2: all on A (db = 0): eps_A ||x|| >= ||r||
        ea = math.nextafter(float(r / xn), math.inf) * 1.01
        c2 = {"sense": "backward", "eps_A": ea, "eps_b": 0.0}
        assert r <= Fraction(ea) * xn
        e2 = L.check(A, b, x, "residual-rigal-gaches", claim=c2)
        out["all_in_A_true_and_failed"] += e2.verdict == "fail"
        # claim 3: proportional, 1.01 x the verifier's own bound (a control)
        e0 = L.check(A, b, x, "residual-rigal-gaches")
        c3 = {"sense": "backward", "eps_A": e0.eps_A * 1.01, "eps_b": e0.eps_b * 1.01}
        out["proportional_x1.01_true_and_passed"] += L.check(A, b, x, "residual-rigal-gaches",
                                                             claim=c3).verdict == "pass"
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
