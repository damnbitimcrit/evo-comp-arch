"""What does checking a linear solve cost, relative to the solve it checks?

Design rule (doc, "Check cheaply"): a verifier must cost less than the
computation it checks. Each repetition times, on one instance:
- the producer's solve, `numpy.linalg.solve` (LAPACK dgesv: LU plus solves);
- each verifier route, called through `sq0h.verifiers.linsolve.check`:
  - rigal-gaches (certified backward, O(n^2));
  - approx-inverse with R computed by the verifier (certified forward, O(n^3));
  - approx-inverse with R carried in the evidence (theta check only, O(n^3));
  - condition-estimate with the producer's LU (`needs: factorization`, O(n^2));
  - condition-estimate factoring A itself (O(n^3)).
The per-repetition ratio verifier/solve is paired, so the ratio's interval is
for the median of paired ratios.

Prototype limits: Python and numpy on a 4-vCPU VM, single-threaded BLAS.
The canonical-order BA64 sums run as n numpy calls on length-n vectors, so the
verifier pays interpreter overhead per column that a compiled BA64 kernel
would not. The solve runs in optimized LAPACK. The ratios therefore overstate
the verifier's cost relative to a compiled implementation; by how much is not
measured here.
"""
from __future__ import annotations

import time

import numpy as np
from scipy.linalg import lu_factor

from sq0h.verifiers import linsolve as L
from sq0h.workloads import linsys

SET = "linsys-cost-v1"   # synthetic, public seed: SHA-256 of the set name

ROUTES = {
    "rg": ("residual-rigal-gaches", {}),
    "ai_selfR": ("residual-approx-inverse", {}),
    "ai_givenR": ("residual-approx-inverse", {"R": True}),
    "ce_givenLU": ("residual-condition-estimate", {"lu": True}),
    "ce_selfLU": ("residual-condition-estimate", {}),
    # dot2 residual (sq0h/verifiers/residual_dot2.py): same statements, tighter bounds
    "rg2": ("x-sq0h.rigal-gaches-dot2", {}),
    "ai2_givenR": ("x-sq0h.approx-inverse-dot2", {"R": True}),
    "ce2_givenLU": ("x-sq0h.condition-estimate-dot2", {"lu": True}),
    "ce2_selfLU": ("x-sq0h.condition-estimate-dot2", {}),
}
#: Routes run when a point does not name its routes: the original five, so that
#: specs written before the dot2 routes existed keep their meaning.
DEFAULT_ROUTES = ("rg", "ai_selfR", "ai_givenR", "ce_givenLU", "ce_selfLU")
LABEL = {
    "rg": "residual-rigal-gaches (certified backward)",
    "ai_selfR": "residual-approx-inverse, verifier computes R (certified forward)",
    "ai_givenR": "residual-approx-inverse, R carried in evidence (certified forward)",
    "ce_givenLU": "residual-condition-estimate, producer's LU (modelled forward)",
    "ce_selfLU": "residual-condition-estimate, verifier factors A (modelled forward)",
    "rg2": "x-sq0h.rigal-gaches-dot2 (certified backward, dot2 residual)",
    "ai2_givenR": "x-sq0h.approx-inverse-dot2, R carried in evidence (certified forward, dot2 residual)",
    "ce2_givenLU": "x-sq0h.condition-estimate-dot2, producer's LU (modelled forward, dot2 residual)",
    "ce2_selfLU": "x-sq0h.condition-estimate-dot2, verifier factors A (modelled forward, dot2 residual)",
}


def setup(point, seed_seq):
    import hashlib
    seed = hashlib.sha256(b"sq0h public dev seed/" + SET.encode()).digest()
    inst = linsys.make(SET, seed, point["cls"], int(point["n"]), point.get("kappa"), 0)
    routes = point.get("routes", "all")
    keys = list(DEFAULT_ROUTES) if routes == "all" else routes.split("+")
    R = np.linalg.inv(inst.A) if any(k.startswith("ai") for k in keys) else None
    lu = lu_factor(inst.A)
    return {"inst": inst, "R": R, "lu": lu, "keys": keys}


def measure(state, rep, rng):
    inst = state["inst"]
    A, b = inst.A, inst.b
    out = {}
    t0 = time.perf_counter_ns(); c0 = time.process_time_ns()
    x = np.linalg.solve(A, b)
    t1 = time.perf_counter_ns(); c1 = time.process_time_ns()
    ts = t1 - t0
    out["t_solve_ns"] = ts
    out["cpu_solve_ns"] = c1 - c0
    for key in state["keys"]:
        method, opts = ROUTES[key]
        kw = {}
        if opts.get("R"):
            kw["R"] = state["R"]
        if opts.get("lu"):
            kw["lu"] = state["lu"]
        t0 = time.perf_counter_ns(); c0 = time.process_time_ns()
        chk = L.check
        if method.startswith("x-sq0h."):
            from sq0h.verifiers import residual_dot2 as D
            chk = D.check
        e = chk(A, b, x, method, fp_checked=True, **kw)
        t1 = time.perf_counter_ns(); c1 = time.process_time_ns()
        if e.kind == "unknown":
            raise RuntimeError(f"{method} returned unknown on a cost instance: {e.reason}")
        out[f"t_verify_{key}_ns"] = t1 - t0
        out[f"cpu_verify_{key}_ns"] = c1 - c0
        out[f"ratio_{key}"] = (t1 - t0) / ts
    return out


def describe(point, name, spec):
    n = int(point["n"])
    wl = f"linsys/{SET}/{point['cls']}/n={n}"
    mix = "numpy-lapack-dgesv-f64 + sq0h-linsolve-verifier"
    pl = ("Python/numpy vehicle on a 4-vCPU VM, single-threaded BLAS; the verifier's canonical-order BA64 "
          "sums pay per-column interpreter overhead that a compiled kernel would not; CPU time is an energy "
          "proxy only (no RAPL or performance counters in this VM)")
    base = {"prototype_limit": pl}
    if name == "t_solve_ns":
        return dict(base, subject=f"wall time of numpy.linalg.solve (LAPACK dgesv), {point['cls']} n={n}, binary64",
                    metric="producer solve time", unit="ns",
                    cost={"mix": mix, "workload": wl, "workload_set": "synthetic", "quantity": "time",
                          "component": "compute", "size": {"n": n}})
    if name == "cpu_solve_ns":
        return dict(base, subject=f"process CPU time of numpy.linalg.solve, {point['cls']} n={n} (energy proxy)",
                    metric="producer solve CPU time (energy proxy)", unit="ns",
                    cost={"mix": mix, "workload": wl, "workload_set": "synthetic", "quantity": "energy_proxy",
                          "component": "compute", "size": {"n": n}})
    for key in ROUTES:
        if name == f"t_verify_{key}_ns":
            return dict(base, subject=f"wall time of verifier route {LABEL[key]}, {point['cls']} n={n}",
                        metric=f"verification time, {key}", unit="ns",
                        cost={"mix": mix + f" [{key}]", "workload": wl, "workload_set": "synthetic",
                              "quantity": "time", "component": "verification", "size": {"n": n}})
        if name == f"ratio_{key}":
            return dict(base, subject=f"paired ratio verifier/solve wall time, route {LABEL[key]}, {point['cls']} n={n}",
                        metric=f"verification cost relative to the solve, {key}", unit="ratio",
                        cost={"mix": mix + f" [{key}]", "workload": wl, "workload_set": "synthetic",
                              "quantity": "ratio", "component": "verification", "size": {"n": n}},
                        notes="design rule 'check cheaply' holds where the ratio's CI is below 1")
    return None  # CPU time of verifier routes is kept in samples only via the time records
