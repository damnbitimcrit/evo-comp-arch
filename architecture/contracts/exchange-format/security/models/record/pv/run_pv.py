#!/usr/bin/env python3
"""Run the ProVerif models of Profile R (session mode) and record the results.

    python3 run_pv.py --proverif PATH/proverif --work SCRATCH_DIR [--only MODEL ...]

Models come from gen_pv.py (generated/<model>.pv). For each model, ProVerif's
"Verification summary" is parsed, in query order, into true / false / cannot be proved.

Expectations:
  - base models: every property query "true" (it holds for unboundedly many sessions),
    every non-vacuity witness (W-*) "false" (ProVerif found a trace reaching the event);
  - mutants: each query listed in CAUGHT is "false" (ProVerif found an attack trace).
results.json and results.md (next to this file) summarise; the full ProVerif output of
each model, with its attack traces, stays in the work directory.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_pv  # noqa: E402

CAUGHT = {
    "hsI_M1a": (["SG1-I"], "an ignorable record in message 2 outside h: the initiator's view of the negotiation differs"),
    "hsR_M1b": (["SG1-R"], "the responder does not check the initiator's static key against its claimed id"),
    "hsI_M2a": (["SG2a-I-F"], "version lists outside h: a version is stripped and both accept the lower one"),
    "hsR_M6a": (["SG1-R", "SG6a-RR"], "nothing depends on the responder's ephemeral: messages 1 and 3 replayed to a new run"),
    "hsR_M7c": (["SG1-R"], "the initiator's message 3 is the responder's message 2 echoed (reflection)"),
    "hsI_M8a": (["SG2a-I-F"], "suite lists outside h: suites stripped, RP_RETRY forged, both accept S2"),
    "hsI_M9": (["SG2a-I-F"], "the retried offer is reduced to the suite an unauthenticated RP_RETRY names"),
    "kci_MKCI": (["SG1kci-I"], "message 2 authenticated by static-static DH instead of es"),
    "hs1_M1bI": (["SG1-I"], "the initiator does not check the responder's static key against the pinned one"),
    "kciR_MKCIR": (["SG1kci-R"], "message 3 authenticated by static-static DH instead of se (responder-side KCI)"),
    "rec_M3": (["SG3"], "records not authenticated"),
    "rec_M4a": (["SG3"], "position not in the authenticator (same nonce for every record)"),
    "rec_M4b": (["SG3"], "gaps accepted (a later position is accepted in place of the next)"),
    "rec_M5": (["SG5"], "a transport close is taken as the end"),
    "rec_M7a": (["SG3"], "one record key for both directions: a record reflected to its sender"),
    "conf_M13a": (["SG13a"], "integrity-only records where confidentiality is claimed"),
    "key_M13b": (["KS-FS"], "record keys from static keys only: learned after a later Reveal of the static keys"),
    "key_M6a": (["KS-FS"], "keys omit the responder's ephemeral: learned after a later Reveal of the static keys"),
}


def parse(out):
    m = out.rfind("Verification summary:")
    if m < 0:
        return None
    res = []
    for ln in out[m:].splitlines():
        ln = ln.strip()
        if not ln.startswith("Query "):
            continue
        if ln.endswith("is true."):
            res.append("true")
        elif ln.endswith("is false."):
            res.append("false")
        elif "cannot be proved" in ln:
            res.append("cannot be proved")
        else:
            res.append("?")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proverif", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    pj = os.path.join(HERE, "results.json")
    prev = {}
    if a.only and os.path.exists(pj):
        prev = {r["model"]: r for r in json.load(open(pj))["models"]}
    results = []
    for name, (flags, mode, groups, part) in gen_pv.MODELS.items():
        if a.only and name not in a.only:
            if name in prev:
                results.append(prev[name])
            continue
        text, queries = gen_pv.gen(name, flags, mode, groups, part)
        path = os.path.join(HERE, "generated", name + ".pv")
        with open(path, "w") as f:
            f.write(text)
        cmd = [a.proverif, path]
        t0 = time.time()
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=a.timeout)
            out, rc = p.stdout + p.stderr, p.returncode
        except subprocess.TimeoutExpired:
            out, rc = "", "timeout"
        dt = round(time.time() - t0, 1)
        with open(os.path.join(a.work, name + ".out"), "w") as f:
            f.write(out)
        got = parse(out)
        ids = [q for q, _ in queries]
        row = {"model": name, "flags": sorted(flags), "mode": mode, "part": part, "seconds": dt,
               "returncode": rc, "command": f"proverif models/record/pv/generated/{name}.pv",
               "queries": {}}
        if got is None or len(got) != len(ids):
            row["ok"] = False
            row["error"] = f"summary has {None if got is None else len(got)} results, expected {len(ids)}"
        else:
            row["queries"] = dict(zip(ids, got))
            if name in CAUGHT:
                tgt, what = CAUGHT[name]
                row["what"] = what
                row["expect"] = {q: "false" for q in tgt}
                row["ok"] = all(row["queries"].get(q) == "false" for q in tgt)
            else:
                row["expect"] = {q: e for q, e in queries}
                row["ok"] = all(row["queries"][q] == e for q, e in queries)
        results.append(row)
        print(f"{name:12s} {dt:7.1f}s ok={row['ok']} {row.get('error', '')} {row['queries']}", flush=True)
        write_summary(pj, results)
    write_summary(pj, results)
    bad = [r["model"] for r in results if not r["ok"]]
    print(f"{len(results)} models, {len(bad)} not as expected: {bad}")
    sys.exit(1 if bad else 0)


def write_summary(pj, results):
    with open(pj, "w") as f:
        json.dump({"tool": "ProVerif 2.05 (unbounded sessions)", "models": results}, f, indent=1)
    rows = ["| Model | Mutant | Expected | Results | s | OK |", "|---|---|---|---|---|---|"]
    for r in results:
        exp = ", ".join(f"{q}: {v}" for q, v in r.get("expect", {}).items())
        got = ", ".join(f"{q}: {v}" for q, v in r["queries"].items()) or r.get("error", "")
        rows.append(f"| {r['model']} | {' '.join(r['flags']) or '-'} | {exp} | {got} | {r['seconds']} | "
                    f"{'yes' if r['ok'] else '**NO**'} |")
    with open(os.path.join(HERE, "results.md"), "w") as f:
        f.write("# Profile R: ProVerif results (session mode, unbounded sessions)\n\n"
                "Generated by `run_pv.py`. Each row is one ProVerif run on `generated/<model>.pv`. "
                "\"true\": the property holds for unboundedly many sessions; \"false\": ProVerif found a trace "
                "(an attack on a mutant, or a reached witness). The models' abstractions are listed in "
                "profile-record.md section 9.\n\n" + "\n".join(rows) + "\n")


if __name__ == "__main__":
    main()
