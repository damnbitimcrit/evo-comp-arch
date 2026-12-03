"""Commit-reveal for held-out workload sets (audit C12).

Protocol:
1. **Commit.** The judge (this session) draws a secret bundle: a 256-bit seed
   from the OS CSPRNG plus hidden parameters (for linear systems: condition
   numbers off the public dev grid). It appends to
   `evidence/workloads/heldout/commitments.jsonl` the SHA-256 of a canonical
   encoding of (domain tag, set name, generator, generator version, secret
   bundle), and pushes. The bundle itself stays outside the repository.
2. **Freeze.** The proposer names the commit it submits for evaluation.
3. **Reveal.** After the freeze, the judge appends the bundle to
   `reveals.jsonl`. Anyone recomputes the hash and regenerates the instances.

What it guarantees, and against whom (threat model):
- *Binding:* the judge cannot pick a different seed after seeing the
  proposer's version, unless it finds a SHA-256 collision. This rests on the
  commitment being the one published **before** the freeze. The commitment's
  timing is evidenced by the git history as pushed to GitHub. That is a third
  party's record, not a signature: an unkeyed hash detects a changed seed
  only relative to a commitment the checker already trusts (owner's rule on
  unkeyed digests).
- *Hiding:* the proposer cannot learn the instances from the commitment: the
  seed has 256 bits from `secrets.token_bytes`, so the hash reveals nothing
  usable. Hiding fails if the bundle leaks (it must never enter the repo, a
  shared channel or another session's context).
- *Not covered:* the generator and its structure classes are public, so the
  proposer can still fit the *distribution*; the hidden parameters shift it
  off the dev grid, which limits but does not remove this. A judge who
  colludes with the proposer defeats the scheme; separating them is a
  governance matter (principle 12).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import secrets
from datetime import datetime, timezone

from sq0h.mlog.core import repo_root

DOMAIN = "sq0-heldout-commitment/v1"


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def commitment(set_name: str, generator: str, generator_version: str, bundle: dict) -> str:
    payload = {"domain": DOMAIN, "set": set_name, "generator": generator,
               "generator_version": generator_version, "bundle": bundle}
    return hashlib.sha256(canonical(payload)).hexdigest()


def heldout_dir() -> str:
    return os.path.join(repo_root(), "evidence", "workloads", "heldout")


def _append(path: str, rec: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def read_jsonl(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [json.loads(l) for l in f if l.strip()]


def new_linsys_bundle(n_kappas: int = 6, kappa_lo: float = 1e1, kappa_hi: float = 1e13) -> dict:
    """Secret bundle for a held-out linear-system set: a seed and hidden
    condition numbers, log-uniform in [kappa_lo, kappa_hi], drawn from the
    OS CSPRNG (so they are as secret as the seed)."""
    seed = secrets.token_bytes(32)
    lo, hi = math.log10(kappa_lo), math.log10(kappa_hi)
    kappas = sorted(round(10 ** (lo + (hi - lo) * secrets.randbelow(10**9) / 10**9), 6) for _ in range(n_kappas))
    return {"seed_hex": seed.hex(), "kappas": kappas}


def commit(set_name: str, generator: str, generator_version: str, bundle: dict, *,
           public_params: dict, reveal_condition: str, secret_path: str) -> dict:
    """Write the bundle to `secret_path` (mode 0600, outside the repo) and
    append the commitment record. Refuses a path inside the repository."""
    root = repo_root()
    sp = os.path.abspath(secret_path)
    if sp.startswith(os.path.abspath(root) + os.sep):
        raise ValueError("the secret bundle must not be stored inside the repository")
    existing = [c for c in read_jsonl(os.path.join(heldout_dir(), "commitments.jsonl")) if c["set"] == set_name]
    if existing:
        raise ValueError(f"set {set_name} already committed; held-out sets are single-use, name a new one")
    os.makedirs(os.path.dirname(sp), exist_ok=True)
    fd = os.open(sp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"set": set_name, "generator": generator, "generator_version": generator_version,
                   "bundle": bundle}, f)
    rec = {
        "set": set_name,
        "generator": generator,
        "generator_version": generator_version,
        "commitment_sha256": commitment(set_name, generator, generator_version, bundle),
        "scheme": f"SHA-256 of canonical JSON {{domain:{DOMAIN!r}, set, generator, generator_version, bundle}} "
                  "(keys sorted, no whitespace, ASCII); bundle = {seed_hex: 256-bit CSPRNG seed, hidden params}",
        "public_params": public_params,
        "bundle_fields": sorted(bundle),
        "reveal_condition": reveal_condition,
        "committed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "committed_by": "exp-framework",
        "status": "committed",
    }
    _append(os.path.join(heldout_dir(), "commitments.jsonl"), rec)
    return rec


def verify_reveal(set_name: str, bundle: dict) -> bool:
    cs = [c for c in read_jsonl(os.path.join(heldout_dir(), "commitments.jsonl")) if c["set"] == set_name]
    if len(cs) != 1:
        return False
    c = cs[0]
    return commitment(set_name, c["generator"], c["generator_version"], bundle) == c["commitment_sha256"]


def reveal(set_name: str, secret_path: str, *, freeze_ref: str) -> dict:
    with open(secret_path) as f:
        s = json.load(f)
    if s["set"] != set_name:
        raise ValueError("secret file is for another set")
    if not verify_reveal(set_name, s["bundle"]):
        raise ValueError("bundle does not match the commitment")
    rec = {"set": set_name, "bundle": s["bundle"], "freeze_ref": freeze_ref,
           "revealed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "verified": True}
    _append(os.path.join(heldout_dir(), "reveals.jsonl"), rec)
    return rec
