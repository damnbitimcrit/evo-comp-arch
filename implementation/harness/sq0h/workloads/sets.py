"""Workload sets: the public development set and the held-out sets.

Development sets are public: their seed is derived from their name, and
anyone (proposer included) may tune on them. Held-out sets take their seed and
hidden parameters from a committed secret bundle (commit_reveal.py) and are
used only after the proposer's version is frozen.
"""
from __future__ import annotations

import hashlib
from typing import Iterator

from sq0h.workloads import linsys

LINSYS_DEV_V1 = {
    "set": "linsys-dev-v1",
    "kind": "dev",
    "generator": linsys.GENERATOR,
    "generator_version": linsys.GENERATOR_VERSION,
    "classes": list(linsys.CLASSES),
    "n": [8, 32, 128],
    "kappas": [1e1, 1e4, 1e8, 1e12],
    "per_cell": 3,
    "badly_scaled_s": [3.0],
    "seed_rule": "SHA-256(b'sq0h public dev seed/' + set name); public by design",
}

#: Public half of the first held-out linear-system set. Its seed and its
#: condition numbers are in the secret bundle committed in
#: evidence/workloads/heldout/commitments.jsonl.
LINSYS_HELDOUT_V1 = {
    "set": "linsys-heldout-v1",
    "kind": "heldout",
    "generator": linsys.GENERATOR,
    "generator_version": linsys.GENERATOR_VERSION,
    "classes": list(linsys.CLASSES),
    "n": [8, 32, 128],
    "kappas": "hidden (secret bundle: 6 values log-uniform in [1e1, 1e13])",
    "per_cell": 5,
    "badly_scaled_s": "hidden: derived from the bundle seed, uniform in [1, 4]",
}

SETS = {s["set"]: s for s in (LINSYS_DEV_V1, LINSYS_HELDOUT_V1)}


def public_seed(set_name: str) -> bytes:
    return hashlib.sha256(b"sq0h public dev seed/" + set_name.encode()).digest()


def instances(set_def: dict, bundle: dict | None = None, *, n_filter=None, cls_filter=None) -> Iterator[linsys.Instance]:
    if set_def["kind"] == "dev":
        seed = public_seed(set_def["set"])
        kappas = set_def["kappas"]
        scales = set_def["badly_scaled_s"]
    else:
        if bundle is None:
            raise ValueError(f"{set_def['set']} is held out: its secret bundle is needed (after reveal)")
        seed = bytes.fromhex(bundle["seed_hex"])
        kappas = bundle["kappas"]
        h = hashlib.sha256(b"badly-scaled-s/" + seed).digest()
        scales = [1.0 + 3.0 * int.from_bytes(h[:4], "little") / 2**32]
    for cls in set_def["classes"]:
        if cls_filter and cls not in cls_filter:
            continue
        for n in set_def["n"]:
            if n_filter and n not in n_filter:
                continue
            ks = kappas if cls in linsys.PRESCRIBED_KAPPA else [None]
            ss = scales if cls == "badly-scaled" else [None]
            for k in ks:
                for s in ss:
                    for i in range(set_def["per_cell"]):
                        yield linsys.make(set_def["set"], seed, cls, n, k, i, scale=s)
