"""Blind spot B7: do the logged false-alarm records still describe the verifier?

The good arm of the mutation campaign is a census of 60 deterministic checks
per n (clustering.py). This recomputes that census with the code as it is now
(sq0h.__version__) and the campaign's own claims (the a priori model claim,
linsolve_mutation.measure), and prints it next to the logged records, which
were written by earlier code (0061-0078 at f917cb0, 0113-0132 at 85da22e).

    cd implementation/harness && PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python3 \
        docs/challenges/harness-blind-spots/stale_census.py

Unlogged. Runtime about 5 s.
"""
from __future__ import annotations

import json
import os

import numpy as np

import sq0h
from sq0h.experiments import linsolve_mutation as C
from sq0h.mlog.core import default_log_dir
from sq0h.verifiers import linsolve as L
from sq0h.verifiers import residual_dot2 as D

ROUTES = [("rg", L.check, "residual-rigal-gaches"), ("ai", L.check, "residual-approx-inverse"),
          ("ce", L.check, "residual-condition-estimate"), ("rg2", D.check, D.M_RG),
          ("ai2", D.check, D.M_AI), ("ce2", D.check, D.M_CE)]


def logged():
    out = {}
    with open(os.path.join(default_log_dir(), "exp-framework.jsonl")) as f:
        for line in f:
            r = json.loads(line)
            d = r.get("detail") or {}
            o = d.get("output", "")
            if o.startswith("falsealarm_"):
                out[(d["point"]["n"], o.split("_", 1)[1])] = (r["id"], r["value"], r["stats"]["n"],
                                                              r["writer"]["commit"][:7])
    return out


def main():
    D.check_eft()
    lg = logged()
    res = {"code_version": sq0h.__version__, "census": {}}
    for n in (8, 32):
        st = C.setup({"n": n}, None)
        for s, fn, m in ROUTES:
            fails = unknown = good = 0
            for case in st["cases"]:
                inst = case["inst"]
                eps_claim = 2 * n * C.U * case["kappa_inf"] * float(np.max(np.abs(case["xg"])))
                nA = float(np.max(np.sum(np.abs(inst.A), axis=1)))
                nb = float(np.max(np.abs(inst.b)))
                c = 2 * n * C.U
                claim = ({"sense": "backward", "eps_A": c * nA, "eps_b": c * nb} if s.startswith("rg")
                         else {"sense": "forward", "eps": eps_claim})
                truth = (C.truth_backward(case["eta_g"], c) if s.startswith("rg")
                         else C.truth_forward(case["err_g"], eps_claim, case["ref_unc"]))
                if truth != "good":
                    continue
                good += 1
                e = fn(inst.A, inst.b, case["xg"], m, claim=claim, fp_checked=True)
                fails += e.verdict == "fail"
                unknown += e.kind == "unknown"
            rid, val, nn, commit = lg.get((n, s), (None, None, None, None))
            res["census"][f"n={n}/{s}"] = {"now_fail_on_true_claim": f"{fails}/{good}", "now_unknown": unknown,
                                           "logged": {"id": rid, "value": val, "n": nn, "writer_commit": commit}}
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
