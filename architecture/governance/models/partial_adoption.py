"""Partial adoption of a verified bundle: check every subset of the lifecycle correction.

    python3 -I architecture/governance/models/partial_adoption.py [--tlc JAR] [--json OUT]

Formal's lifecycle correction (`eca.meta` draft.3 on ws/formal @ 09f4922, its edit E4) is a
bundle of six changes to the doc's lifecycle diagram. Formal checked the bundle as a whole.
The owner's `main` (f2a1b54) adopted one part of it. This script checks every one of the
2^6 = 64 subsets an adopter could take, with both of Formal's encodings, vendored unchanged
under vendor/formal-09f4922/ (SHA256SUMS there):
- the Python explorer (`explore_lifecycle.py`), for every subset;
- TLC on `Lifecycle.tla` (with --tlc JAR), for every subset, each invariant separately.

Components (each switches a part of the correction on; the baseline is the doc's diagram):
  R  rollback edge, Adopted -> Experimental                 (label 'rollback')
  U  rollback un-deprecates the predecessor in the same step (absent = mutant 'no-atomic-undeprecate')
  D  undeprecate edge, Deprecated -> Adopted               (label 'undeprecate')
  S  retirement also needs an adopted successor            (absent = mutant 'retire-without-successor')
  F  verify-fail edge, Proposed -> Rejected                 (label 'verify-fail')
  V  revocation of acceptance, a policy, not a state change (label 'revoke')
`main` today = baseline + R. The full correction = all six.

Reported per subset: Formal's invariants M2, M4, M5, M6 (which hold in every reachable state),
the four situations the doc's text requires to be expressible, and the reachable-state count.
Exit status 0 if the full bundle passes and the two encodings agree on every verdict.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(HERE, "vendor", "formal-09f4922")
sys.path.insert(0, VENDOR)
import explore_lifecycle as fx  # noqa: E402  (Formal's explorer, unchanged)

COMPONENTS = "RUDSFV"
NAMES = {"R": "rollback edge", "U": "atomic un-deprecation on rollback", "D": "undeprecate edge",
         "S": "retirement needs an adopted successor", "F": "verify-fail edge", "V": "acceptance revocation"}
INVARIANTS = {"M2": "M2 a version that ran stays readable", "M4": "M4 retired only without dependents",
              "M5a": "M5 the default version is adopted", "M5b": "M5 an adopted version means there is a default",
              "M6": "M6 a deprecated version has an adopted successor"}
SITUATIONS = ["revoke-without-successor", "proposal-rejected", "adoption-reversed", "v1-default-after-v2-rollback"]


def config(subset):
    allowed = set(fx.DOC_DIAGRAM)
    mut = set()
    if "R" in subset:
        allowed.add("rollback")
    if "D" in subset:
        allowed.add("undeprecate")
    if "F" in subset:
        allowed.add("verify-fail")
    if "V" in subset:
        allowed.add("revoke")
    if "U" not in subset:
        mut.add("no-atomic-undeprecate")
    if "S" not in subset:
        mut.add("retire-without-successor")
    return allowed, frozenset(mut)


def python_check(subset):
    allowed, mut = config(subset)
    seen, viol = fx.explore(allowed, mut)
    failed = {}
    for name, text in INVARIANTS.items():
        for b, s in viol:
            if b == text:
                failed.setdefault(name, fx.trace(seen, s))
                break
    sit = list(fx.reachable_situations(seen).values())
    return {"states": len(seen), "failed": {k: " -> ".join(v) for k, v in failed.items()},
            "expressible": dict(zip(SITUATIONS, sit))}


TLA_INV = {"M2": "M2", "M4": "M4", "M5": "M5", "M6": "M6"}


def tlc_check(subset, jar):
    allowed, mut = config(subset)
    out = {"states": None, "failed": {}}
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "Lifecycle.tla")
        with open(os.path.join(VENDOR, "Lifecycle.tla")) as fh, open(src, "w") as fo:
            fo.write(fh.read())
        for inv in TLA_INV.values():
            cfg = os.path.join(td, f"{inv}.cfg")
            with open(cfg, "w") as fh:
                fh.write("SPECIFICATION Spec\n")
                fh.write("CONSTANTS\n  Allowed = {" + ", ".join(f'"{a}"' for a in sorted(allowed)) + "}\n")
                fh.write("  Mut = {" + ", ".join(f'"{m}"' for m in sorted(mut)) + "}\n")
                fh.write(f"INVARIANT {inv}\n")
            r = subprocess.run(["java", "-XX:+UseParallelGC", "-cp", jar, "tlc2.TLC", "-workers", "1", "-deadlock",
                                "-metadir", os.path.join(td, "meta-" + inv), "-config", cfg, src],
                               capture_output=True, text=True, cwd=td)
            txt = r.stdout
            m = re.search(r"(\d+) distinct states found", txt)
            if m and out["states"] is None:
                out["states"] = int(m.group(1))
            if f"Invariant {inv} is violated" in txt:
                out["failed"][inv] = True
            elif "No error has been found" not in txt:
                raise SystemExit(f"TLC run for {subset} {inv} ended unexpectedly:\n{txt[-2000:]}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tlc")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    if a.tlc:
        with open(a.tlc, "rb") as fh:
            print(f"TLC jar sha256 {hashlib.sha256(fh.read()).hexdigest()}")
    with open(os.path.join(VENDOR, "SHA256SUMS")) as fh:
        print("Vendored encodings (ws/formal @ 09f4922):\n" + fh.read().strip())
    rows = []
    t0 = time.time()
    for r in range(len(COMPONENTS) + 1):
        for subset in itertools.combinations(COMPONENTS, r):
            subset = "".join(subset)
            py = python_check(subset)
            row = {"subset": subset or "-", "python": py}
            if a.tlc:
                tl = tlc_check(subset, a.tlc)
                row["tlc"] = tl
                py_m5 = "M5a" in py["failed"] or "M5b" in py["failed"]
                py_set = {k for k in py["failed"] if k in ("M2", "M4", "M6")} | ({"M5"} if py_m5 else set())
                row["agree"] = py_set == set(tl["failed"])
            rows.append(row)
    full = next(r for r in rows if r["subset"] == COMPONENTS)
    main_row = next(r for r in rows if r["subset"] == "R")
    print(f"\n{len(rows)} subsets checked in {time.time() - t0:.1f} s\n")
    print("| Adopted parts | States (Python) | States (TLC) | Invariants that fail | Encodings agree | Expressible (of 4) |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        py = r["python"]
        fails = ", ".join(sorted(py["failed"])) or "none"
        tl = r.get("tlc", {})
        print(f"| {r['subset']} | {py['states']} | {tl.get('states', '-')} | {fails} | "
              f"{r.get('agree', '-')} | {sum(py['expressible'].values())} |")
    n_fail = sum(1 for r in rows if r["python"]["failed"])
    n_full_expr = sum(1 for r in rows if not r["python"]["failed"] and all(r["python"]["expressible"].values()))
    print(f"\nSubsets that break an invariant: {n_fail} of {len(rows)}. "
          f"Subsets that keep every invariant and express all four situations: {n_full_expr} of {len(rows)}.")
    print(f"main today (baseline + R): fails {sorted(main_row['python']['failed'])}; shortest traces:")
    for k, v in main_row["python"]["failed"].items():
        print(f"  {k}: {v}")
    print(f"Full bundle: fails {sorted(full['python']['failed']) or 'nothing'}; expressible "
          f"{sum(full['python']['expressible'].values())}/4.")
    ok = not full["python"]["failed"] and all(r.get("agree", True) for r in rows)
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(rows, fh, indent=1)
            fh.write("\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
