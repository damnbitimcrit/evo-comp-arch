"""Blind spot B10: is the shared specification itself sound where the vectors cannot look?

formal's BA64 vectors (V20-V25: one 2x2 system) check that an implementation
computes the same bits as formal's executable reference. They cannot tell
whether the reference's bounds are true. This runs formal's reference
(ws/formal @ 09f4922, architecture/spec/uncertainty/reference.py, imported
read-only, no bytecode written) on the targeted families of mutants.py's
Oracle (T1 producer R with theta up to ~1/2 and aligned errors; T2/T2b input
uncertainty; T3 exact small systems near the rounding floor) and judges its
bounds with the same independent oracle (mpmath reference or exact rationals).

    cd implementation/harness && PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python3 \
        docs/challenges/harness-blind-spots/spec_oracle.py [formal_worktree]

Unlogged. Runtime about 30 s.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from fractions import Fraction

sys.dont_write_bytecode = True          # never write into the read-only worktree
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import mutants  # noqa: E402  (the Oracle families)


def load_reference(root):
    path = os.path.join(root, "architecture", "spec", "uncertainty", "reference.py")
    spec = importlib.util.spec_from_file_location("formal_uncertainty_reference", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def L2(M):
    return [[float(v) for v in row] for row in M]


def V1(v):
    return [float(t) for t in v]


def main(root):
    ref = load_reference(root)
    if hasattr(ref, "check_fp_environment"):
        ref.check_fp_environment()
    o = mutants.Oracle()
    res = {}

    def fwd(A, b, x, R, eA=0.0, eB=0.0):
        try:
            N = ref.inv_norm_bound_certified_inf(L2(A), L2(R))
            r = ref.residual_bound_inf(L2(A), V1(b), V1(x))
            return ref.solve_forward_bound_inf(N, r, float(eA), float(eB), V1(x))
        except ref.Inapplicable:
            return None

    u = tot = amb = 0
    for A, b, x, R, err, unc, _ in o.t1:
        e = fwd(A, b, x, R)
        if e is None:
            continue
        tot += 1
        u += e < err - unc
        amb += err - unc <= e < err + unc
    res["T1 producer R (R0/2, float32 inverse), aligned error"] = [u, tot, amb]
    import numpy as np
    u = tot = amb = 0
    for Ae, be, x, eA, eB, err, unc, Astar, bstar in o.t2:
        e = fwd(Ae, be, x, np.linalg.inv(Ae), eA, eB)
        if e is None:
            continue
        tot += 1
        u += e < err - unc
        amb += err - unc <= e < err + unc
    res["T2/T2b input uncertainty (eps_A, eps_b; aligned eps_b)"] = [u, tot, amb]
    u = tot = 0
    for A, b, x, R, err in o.t3:
        e = fwd(A, b, x, R)
        if e is None:
            continue
        tot += 1
        u += Fraction(e) < err
    res["T3 exact small systems near the rounding floor"] = [u, tot, 0]
    print(json.dumps({"reference": os.path.join(root, "architecture/spec/uncertainty/reference.py"),
                      "unsound_total_ambiguous": res}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/home/user/wt/formal")
