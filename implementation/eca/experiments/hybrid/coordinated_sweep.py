"""The first hybrid through the coordinator, on a subset of the bare sweep's
grid, plus two fault scenarios. Fixed in advance:

A. Coordinated subset: n = 128, kappa in {1e1, 1e2, 1e3, 1e4}, problem
   seeds 0..6, sigma_prog in {0.005, 0.02} (drift off, stuck cells off),
   variants analog-ir, ir/f16, ir/f32, adaptive. For each run: status, the
   ladder trace, wall time; and the bare kernel's wall time for the same
   number of corrections (the contract layer's cost on this workload), and
   whether the committed iterate is bit-identical to the bare one (only
   meaningful when the refinement itself committed).
B. Unmodelled analog fault: stuck cells (p_stuck = 1e-3, program_verify off,
   which the engine's model does not cover), kappa in {1e1, 1e2}, seeds
   0..6, variants analog-ir and adaptive. Question: does any committed result
   fail the requirement? (The verifier checks every iterate's real residual.)
C. Drift: sigma_prog = 0.005, drift on (engine defaults nu_mean 0.05,
   nu_std 0.01, compensation on), device age before the first solve set by
   the coordinator's virtual clock; ages 0 and the engine's max age.
   Reported as an empirical finding of this noise model only.

Usage:
  OPENBLAS_NUM_THREADS=1 python3 -m experiments.hybrid.coordinated_sweep --out experiments/results/hybrid-coordinated.json
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
import time

import numpy as np

from . import coordinated as C
from .kernel import run as bare_run
from .problems import make

BARE = {"analog-ir": ("analog-ir", "f16"), "ir/f16": ("ir", "f16"), "ir/f32": ("ir", "f32")}


def _bsum(bs):
    """Totals over every boundary crossing of the run (engine and verifier)."""
    out = {"calls": 0, "checks": 0, "encode_ns": 0, "decode_ns": 0, "component_ns": 0, "total_ns": 0,
           "bytes": 0, "energy_proxy_j": 0.0}
    for b in bs:
        out["calls" if b["kind"] == "engine" else "checks"] += 1
        for k in ("encode_ns", "decode_ns", "total_ns"):
            out[k] += int(b[k])
        out["component_ns"] += int(b["component_ns"])
        out["bytes"] += int(b["bytes_to"]) + int(b["bytes_from"])
        out["energy_proxy_j"] += float(b["energy_proxy_j"])
    return out


def _summ(r, p):
    tr = r["trace"]
    return {"status": r["status"], "unmet": r["unmet"], "forward_error": r["forward_error"],
            "ladder": [{"rung": st["rung"], "left": st["left"], "steps": len(st["steps"]),
                        "eta": [s["eta"] for s in st["steps"]]} for st in tr],
            "committed_by": tr[-1]["rung"] if tr and tr[-1]["left"] == "committed" else "fallback",
            "wall_s": r["wall_s"],
            "boundaries": _bsum(r["stats"].get("boundaries", [])),
            "delta": r["stats"].get("delta"), "independence": (r["stats"].get("independence") or {}).get("statement"),
            "integrity": r["outcome"]["evidence"].get("integrity")}


def part_a(n, seeds, out):
    for kappa in (1e1, 1e2, 1e3, 1e4):
        for seed in seeds:
            p = make(n, kappa, seed)
            for sigma in (0.005, 0.02):
                cfg = {"sigma_prog": sigma, "p_stuck": 0.0, "nu_mean": 0.0, "nu_std": 0.0}
                for v in ("analog-ir", "ir/f16", "ir/f32", "adaptive"):
                    if v.startswith("ir/") and sigma != 0.005:
                        continue        # no analog engine involved: one noise level suffices
                    r = C.run(p, v, analog_config=cfg, analog_seed=1000 + seed, workdir=tempfile.mkdtemp())
                    row = {"part": "A", "variant": v, "kappa": kappa, "seed": seed, "sigma_prog": sigma, **_summ(r, p)}
                    if v in BARE and row["committed_by"] != "fallback":
                        ncorr = sum(len(st["steps"]) for st in r["trace"]) - 1
                        bv, fmt = BARE[v]
                        t = time.perf_counter_ns()
                        _, xb = bare_run(p, bv, fmt=fmt, analog_config=cfg, analog_seed=1000 + seed, tol=0.0,
                                         maxit=ncorr, stagnation=float("inf"), want_x=True)
                        row["bare_wall_s"] = (time.perf_counter_ns() - t) / 1e9
                        row["bit_identical"] = bool(np.array_equal(r["x"], xb))
                        row["corrections"] = ncorr
                    out.append(row)
            print(f"A kappa={kappa:g} seed={seed} done", flush=True)


def part_b(n, seeds, out):
    for kappa in (1e1, 1e2):
        for seed in seeds:
            p = make(n, kappa, seed)
            cfg = {"sigma_prog": 0.005, "p_stuck": 1e-3, "program_verify": False, "nu_mean": 0.0, "nu_std": 0.0}
            for v in ("analog-ir", "adaptive"):
                r = C.run(p, v, analog_config=cfg, analog_seed=1000 + seed, workdir=tempfile.mkdtemp())
                out.append({"part": "B", "variant": v, "kappa": kappa, "seed": seed, "fault": "stuck cells 1e-3, unverified",
                            **_summ(r, p)})
        print(f"B kappa={kappa:g} done", flush=True)


def part_c(n, seeds, out):
    for kappa in (1e1, 1e2):
        for seed in seeds:
            p = make(n, kappa, seed)
            for drift in (False, True):
                cfg = {"sigma_prog": 0.005, "p_stuck": 0.0}
                if not drift:
                    cfg.update(nu_mean=0.0, nu_std=0.0)
                r = C.run(p, "analog-ir", analog_config=cfg, analog_seed=1000 + seed, workdir=tempfile.mkdtemp())
                out.append({"part": "C", "variant": "analog-ir", "kappa": kappa, "seed": seed, "drift": drift,
                            **_summ(r, p)})
        print(f"C kappa={kappa:g} done", flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=128)
    ap.add_argument("--seeds", type=int, default=7)
    ap.add_argument("--parts", default="ABC")
    a = ap.parse_args(argv)
    seeds = list(range(a.seeds))
    rows, t0 = [], time.time()
    if "A" in a.parts:
        part_a(a.n, seeds, rows)
    if "B" in a.parts:
        part_b(a.n, seeds, rows)
    if "C" in a.parts:
        part_c(a.n, seeds, rows)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump({"meta": {"n": a.n, "seeds": seeds, "parts": a.parts, "wall_s": time.time() - t0,
                            "OPENBLAS_NUM_THREADS": os.environ.get("OPENBLAS_NUM_THREADS", "unset"),
                            "delta_defect_assumption": C.DELTA_DEFECT},
                   "runs": rows}, f, default=float)
    print(f"wrote {len(rows)} rows in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
