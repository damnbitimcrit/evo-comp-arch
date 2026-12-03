"""Blind spot B1: how many distinct computations stand behind the mutation campaign's n?

Replays only the random draws of `sq0h.experiments.linsolve_mutation.measure`
(the runner's seed scheme: SeedSequence(master, spawn_key=(point_index, rep))),
for the specs experiments/linsolve-mutation.json and linsolve-mutation-dot2.json
(same seed 20261130 and same point indices 0 (n=8) and 1 (n=32), so the same
draws). It regenerates each mutated result exactly (the same rng stream that
`measure` passes to `mutate`) and counts distinct inputs to the verifier.

The verifier is deterministic (one thread, no randomness), so two identical
(A, b, x) give identical verdicts and bounds: a repeat adds no information.

    cd implementation/harness && PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python3 \
        docs/challenges/harness-blind-spots/clustering.py

Unlogged. Runtime about 5 s.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict

import numpy as np

from sq0h.experiments import linsolve_mutation as C
from sq0h.workloads import linsys, sets

MASTER = 20261130
REPS = 3000


def cp_upper_zero(n: int, level: float = 0.95) -> float:
    return 1.0 - (1.0 - level) ** (1.0 / n)


def main():
    out = {}
    for idx, n in enumerate((8, 32)):
        insts = list(sets.instances(sets.LINSYS_DEV_V1, n_filter=[n]))
        # every reference converged at both n (setup skips none; verified by running C.setup)
        xg = [np.linalg.solve(i.A, i.b) for i in insts]
        good_cases = set()
        bad_keys = set()
        per_kind_total = Counter()
        per_kind_distinct = defaultdict(set)
        bad_per_case = Counter()
        for r in range(REPS):
            rng = np.random.default_rng(np.random.SeedSequence(MASTER, spawn_key=(idx, r)))
            ci = int(rng.integers(len(insts)))
            kind = C.MUTATIONS[int(rng.integers(len(C.MUTATIONS)))]
            inst = insts[ci]
            xb = C.mutate(kind, inst.A, inst.b, xg[ci], rng)
            h = hashlib.sha256(np.ascontiguousarray(xb).tobytes()).hexdigest()
            good_cases.add(ci)
            bad_keys.add((ci, h))
            per_kind_total[kind] += 1
            per_kind_distinct[kind].add((ci, h))
            bad_per_case[ci] += 1
        # a mutant can coincide with the producer's result (e.g. swap of equal entries): count it once
        g_hashes = {(ci, hashlib.sha256(np.ascontiguousarray(xg[ci]).tobytes()).hexdigest()) for ci in good_cases}
        distinct_all = len(g_hashes | bad_keys)
        res = {
            "trials": REPS,
            "instances_in_set": len(insts),
            "distinct_producer_results_checked (good arm)": len(good_cases),
            "good_arm_checks": REPS,
            "repeats_per_producer_result_mean": REPS / len(good_cases),
            "distinct_mutated_results (bad arm)": len(bad_keys),
            "distinct_inputs_total": distinct_all,
            "bad_arm_per_kind": {k: {"draws": per_kind_total[k], "distinct": len(per_kind_distinct[k])}
                                 for k in C.MUTATIONS},
            "mutants_per_instance_min_max": [min(bad_per_case.values()), max(bad_per_case.values())],
            "cp95_upper_k0": {
                "as_logged_falsealarm_n=3000": cp_upper_zero(3000),
                "falsealarm_distinct_inputs": cp_upper_zero(len(good_cases)),
                "as_logged_unsound_n~6000": cp_upper_zero(2 * REPS),
                "unsound_distinct_inputs": cp_upper_zero(distinct_all),
                "unsound_instances_as_clusters (n_eff lower end)": cp_upper_zero(len(insts)),
            },
        }
        out[f"n={n}"] = res
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
