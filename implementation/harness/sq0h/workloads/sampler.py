"""Sampler workload generator: target distributions x sizes x planted defects.

A development set for the sampler verifier (`sq0h.verifiers.sampler`). Each
instance is one sampler task: a target distribution, a sample size n and a
planted defect (or none). `draw(instance, replicate)` plays the sampler under
test: it returns n draws from the defective (or correct) sampler. Every draw
is reproducible from (generator version, set seed, instance id, replicate),
and does not depend on which other instances or replicates were drawn.

What is fixed:
- Seeds, as in `sq0h.workloads.sets`: the set seed is
  SHA-256(b'sq0h public dev seed/' + set name), public by design; the
  replicate seed is SHA-256(b'sq0h-sampler-instance/v1' | set seed | id |
  replicate). Dev sets are public: anyone may tune on them. There is no
  held-out sampler set yet; one would take its seed from a committed secret
  bundle (`commit_reveal.py`), as LINSYS_HELDOUT_V1 does.
- The sampler under test draws with numpy's Generator methods (normal,
  uniform, exponential, choice). The verifier simulates power by inverse
  transform through scipy `ppf`, a different code path, so agreement between
  the two checks both the alternative definitions and the power computation
  [reasoned; computed: tests/test_sampler_verifier.py].
- Defects (s is the target's scale: normal sigma, uniform width, exponential
  mean; the definitions match `sq0h.verifiers.sampler`'s alternatives but are
  written separately):

| defect                 | applies to  | what the sampler does                                              | marginal changed? |
|------------------------|-------------|--------------------------------------------------------------------|-------------------|
| none                   | all         | correct i.i.d. draws                                               | no                |
| location-shift         | continuous  | adds delta s to every draw                                         | yes               |
| scale-change           | continuous  | c + (1 + delta)(x - c), c = loc (uniform: midpoint)                | yes               |
| contamination          | continuous  | with probability eps, a draw from a component (shift-3, scale-3, first-quarter) | yes  |
| category-bias          | categorical | q_j = p_j + delta, others scaled by (1 - q_j)/(1 - p_j)            | yes               |
| uniform-contamination  | categorical | q = (1 - eps) p + eps / k                                          | yes               |
| duplicated-stream      | all         | the first ceil(n/2) draws repeated (a seed collision between two streams) | no         |
| stratified             | all         | one draw per probability stratum, shuffled (continuous); floor(n p) of each category plus a multinomial remainder (categorical) | no |

The last two keep each draw's marginal law and break independence. They are
probes of the tests' fault model: duplication inflates the empirical
distribution's spread and is detected with some power; stratification fits
"too well" and is a blind spot of every goodness-of-fit test here.

What is free: the targets, the sizes and the defect parameters of a set.

Prototype limits: draws are binary64 (or int64 labels); numpy's Generator
streams are reproducible only within one numpy version (replay is
`seed+version`, as ref-impl's DESIGN.md says of its sampler) [source:
ws/ref-impl @ 19915b4, implementation/eca/DESIGN.md section 6].
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Iterator

import numpy as np
from scipy import special

from sq0h.workloads.sets import public_seed

GENERATOR = "sq0h.workloads.sampler"
GENERATOR_VERSION = "1"

TARGETS = {
    "cat-uniform-6": {"type": "categorical", "probs": [1 / 6] * 6, "labels": [0, 1, 2, 3, 4, 5]},
    "cat-skewed-5": {"type": "categorical", "probs": [0.4, 0.25, 0.15, 0.12, 0.08], "labels": [0, 1, 2, 3, 4]},
    "ternary-balanced": {"type": "ternary", "probs": [0.25, 0.5, 0.25], "labels": [-1, 0, 1]},
    "ternary-sparse": {"type": "ternary", "probs": [0.1, 0.8, 0.1], "labels": [-1, 0, 1]},
    "normal-std": {"type": "continuous", "family": "normal", "loc": 0.0, "scale": 1.0},
    "normal-shifted": {"type": "continuous", "family": "normal", "loc": 2.0, "scale": 0.5},
    "uniform-unit": {"type": "continuous", "family": "uniform", "loc": 0.0, "scale": 1.0},
    "uniform-wide": {"type": "continuous", "family": "uniform", "loc": -3.0, "scale": 8.0},
    "exponential-1": {"type": "continuous", "family": "exponential", "loc": 0.0, "scale": 1.0},
    "exponential-2.5": {"type": "continuous", "family": "exponential", "loc": 0.0, "scale": 2.5},
}

CONT_DEFECTS = ("none", "location-shift", "scale-change", "contamination", "duplicated-stream", "stratified")
CAT_DEFECTS = ("none", "category-bias", "uniform-contamination", "duplicated-stream", "stratified")

SAMPLER_DEV_V1 = {
    "set": "sampler-dev-v1",
    "kind": "dev",
    "generator": GENERATOR,
    "generator_version": GENERATOR_VERSION,
    "targets": list(TARGETS),
    "n": [30, 100, 1000],
    "defects": {"continuous": list(CONT_DEFECTS), "categorical": list(CAT_DEFECTS)},
    "seed_rule": "SHA-256(b'sq0h public dev seed/' + set name); public by design",
}

SETS = {SAMPLER_DEV_V1["set"]: SAMPLER_DEV_V1}


def defect_params(target_name: str, defect: str) -> dict:
    """The planted defect's parameters in this set (fixed, public)."""
    t = TARGETS[target_name]
    fam = t.get("family")
    if defect == "location-shift":
        return {"delta": 0.02 if fam == "uniform" else 0.25}
    if defect == "scale-change":
        return {"delta": -0.1 if fam == "uniform" else 0.25}
    if defect == "contamination":
        comp = {"normal": "shift-3", "uniform": "first-quarter", "exponential": "scale-3"}[fam]
        return {"eps": 0.1 if fam == "uniform" else 0.05, "component": comp}
    if defect == "category-bias":
        return {"category": 2 if t["type"] == "ternary" else 0, "delta": 0.05}
    if defect == "uniform-contamination":
        return {"eps": 0.1}
    return {}


@dataclass
class Instance:
    id: str
    target_name: str
    target: dict
    n: int
    defect: str
    params: dict
    seed_hex: str

    def meta(self) -> dict:
        return {"id": self.id, "target": self.target_name, "target_spec": self.target, "n": self.n,
                "defect": self.defect, "defect_params": self.params, "seed_sha256_prefix": self.seed_hex[:16],
                "generator": GENERATOR, "generator_version": GENERATOR_VERSION}


def instance_id(set_name: str, target_name: str, n: int, defect: str) -> str:
    return f"sampler/{set_name}/{target_name}/n={n}/defect={defect}"


def make(set_name: str, set_seed: bytes, target_name: str, n: int, defect: str) -> Instance:
    t = TARGETS[target_name]
    allowed = CONT_DEFECTS if t["type"] == "continuous" else CAT_DEFECTS
    if defect not in allowed:
        raise ValueError(f"defect {defect!r} does not apply to {target_name}")
    iid = instance_id(set_name, target_name, n, defect)
    h = hashlib.sha256(b"sq0h-sampler-instance/v1\x00" + set_seed + b"\x00" + iid.encode()).hexdigest()
    return Instance(iid, target_name, dict(t), int(n), defect, defect_params(target_name, defect), h)


def instances(set_def: dict = SAMPLER_DEV_V1, *, target_filter=None, n_filter=None,
              defect_filter=None) -> Iterator[Instance]:
    if set_def["kind"] != "dev":
        raise ValueError("only dev sampler sets exist")
    seed = public_seed(set_def["set"])
    for name in set_def["targets"]:
        if target_filter and name not in target_filter:
            continue
        kind = "continuous" if TARGETS[name]["type"] == "continuous" else "categorical"
        for n in set_def["n"]:
            if n_filter and n not in n_filter:
                continue
            for d in set_def["defects"][kind]:
                if defect_filter and d not in defect_filter:
                    continue
                yield make(set_def["set"], seed, name, n, d)


def instance(target_name: str, n: int, defect: str, set_name: str = "sampler-dev-v1") -> Instance:
    """One instance of a dev set by name (sizes outside the set's grid allowed:
    the id records n)."""
    return make(set_name, public_seed(set_name), target_name, n, defect)


def _rng(inst: Instance, replicate: int) -> np.random.Generator:
    h = hashlib.sha256(bytes.fromhex(inst.seed_hex) + b"\x00replicate\x00" + str(int(replicate)).encode()).digest()
    return np.random.default_rng(np.random.SeedSequence(int.from_bytes(h[:16], "little")))


def _base(t: dict, rng: np.random.Generator, n: int) -> np.ndarray:
    fam, loc, s = t["family"], float(t["loc"]), float(t["scale"])
    if fam == "normal":
        return rng.normal(loc, s, n)
    if fam == "uniform":
        return rng.uniform(loc, loc + s, n)
    return loc + rng.exponential(s, n)


def _quantile(t: dict, u: np.ndarray) -> np.ndarray:
    fam, loc, s = t["family"], float(t["loc"]), float(t["scale"])
    if fam == "normal":
        return loc + s * special.ndtri(u)
    if fam == "uniform":
        return loc + s * u
    return loc - s * np.log1p(-u)


def _component(t: dict, comp: str, rng: np.random.Generator, n: int) -> np.ndarray:
    loc, s = float(t["loc"]), float(t["scale"])
    if comp == "shift-3":
        return _base(dict(t, loc=loc + 3.0 * s), rng, n)
    if comp == "scale-3":
        return _base(dict(t, scale=3.0 * s), rng, n)
    if comp == "first-quarter":
        return rng.uniform(loc, loc + s / 4.0, n)
    raise ValueError(comp)


def _cat_probs(t: dict, defect: str, prm: dict) -> np.ndarray:
    p = np.array(t["probs"], dtype=np.float64)
    if defect == "category-bias":
        j, d = prm["category"], prm["delta"]
        q = np.empty_like(p)
        rest = [i for i in range(p.size) if i != j]
        q[rest] = p[rest] / p[rest].sum() * (1.0 - (p[j] + d))
        q[j] = p[j] + d
        return q
    if defect == "uniform-contamination":
        return (1.0 - prm["eps"]) * p + prm["eps"] * np.full(p.size, 1.0 / p.size)
    return p


def draw(inst: Instance, replicate: int = 0) -> np.ndarray:
    """n draws of the (possibly defective) sampler for this instance."""
    rng = _rng(inst, replicate)
    t, n, d, prm = inst.target, inst.n, inst.defect, inst.params
    if t["type"] == "continuous":
        if d == "duplicated-stream":
            half = _base(t, rng, math.ceil(n / 2))
            return np.concatenate([half, half])[:n]
        if d == "stratified":
            u = (rng.permutation(n) + rng.random(n)) / n
            return _quantile(t, u)
        x = _base(t, rng, n)
        if d == "location-shift":
            return x + prm["delta"] * float(t["scale"])
        if d == "scale-change":
            c = float(t["loc"]) + (float(t["scale"]) / 2 if t["family"] == "uniform" else 0.0)
            return c + (1.0 + prm["delta"]) * (x - c)
        if d == "contamination":
            hit = rng.random(n) < prm["eps"]
            return np.where(hit, _component(t, prm["component"], rng, n), x)
        return x
    labels = np.array(t["labels"], dtype=np.int64)
    q = _cat_probs(t, d, prm)
    if d == "duplicated-stream":
        half = rng.choice(labels, size=math.ceil(n / 2), p=q)
        return np.concatenate([half, half])[:n]
    if d == "stratified":
        base = np.floor(n * q).astype(np.int64)
        rem = n - int(base.sum())
        extra = rng.multinomial(rem, (n * q - base) / max(rem, 1)) if rem > 0 else np.zeros_like(base)
        return rng.permutation(np.repeat(labels, base + extra))
    return rng.choice(labels, size=n, p=q)
