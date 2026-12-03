"""Run every TLA+ model of the formal specs with TLC and check expected outcomes.

    python3 architecture/spec/tla/run_tlc.py /path/to/tla2tools.jar [--json OUT]

The jar is not committed (it is a tool, MIT-licensed, ~4.5 MB). This session
used https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar,
SHA-256 df7cef5d37bcca879817424c001696e07fd094d68a72690449af3045fd972469,
which reports "TLC Version 2026.11.28.004411".

Each run is one of:
  pass       the model satisfies every invariant (and the temporal property,
             where one is given) with no deadlock;
  violation  a deliberately broken variant (mutant) must violate an invariant;
  witness    an invariant of the form "situation X never happens" must be
             violated: TLC's counterexample is a trace that reaches X.
  pass       (with Faults = TRUE) the coordinator under injected faults satisfies
             I1b, I6, I7 and J, with no deadlock, and terminates.
For every passing run of the coordinator and two-request models the script also
runs the Python explorer (architecture/spec/coordinator/) over exactly the same
parameter ranges and requires its distinct-state count to equal TLC's: the two
checkers were written separately, and their agreement to the state is the
evidence that each encodes the protocol faithfully (research log, Q3).
Mutant runs stop at the first violation, so their counts are partial and are
not compared; their violated invariant and trace are printed instead (TLC runs
them with one worker, so the trace is reproducible).
The script exits non-zero if any run's outcome differs from its expectation.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
JAR_SHA256 = "df7cef5d37bcca879817424c001696e07fd094d68a72690449af3045fd972469"

FULL = '{"verify-pass", "verify-fail", "abandon", "adopt", "rollback", "deprecate", "undeprecate", "retire", "revoke"}'
DOC = '{"verify-pass", "abandon", "adopt", "deprecate", "retire"}'

# draft.4 ranges: failure allowance A 0..2, certification cost 0..1, verifier defect allowance 0..1.
COORD = {"MaxB": "12", "MaxA": "2", "MaxCert": "1", "MaxDdef": "1", "Faults": "FALSE"}
# The draft.3 model is the draft.4 model with A = CERT = DDEF = 0 (67,762 states, M-formal-0074).
COORD_D3 = {"MaxB": "12", "MaxA": "0", "MaxCert": "0", "MaxDdef": "0", "Faults": "FALSE"}
# The same ranges with one injected failure per run (draft.4 review): I1b, I6, I7 and J are claimed.
COORD_FI = {**COORD, "Faults": "TRUE"}
# Each invariant listed separately, in the Python explorer's order, so TLC names the one violated.
COORD_INVS = ["TypeOK", "I2", "I1", "I1b", "I3", "I4", "I5", "I7", "I8", "I6"]
COORD_FI_INVS = ["TypeOK", "I1b", "I7", "J", "I6"]
COORD_MUTANTS = ["no-reserve", "unbudgeted-check", "release-unverified", "commit-unverified",
                 "fallback-from-unverified", "unsound-verifier",
                 # draft.4
                 "per-attempt-delta", "forget-rejected-delta", "forget-discarded-delta", "reset-after-recovery",
                 "reserve-without-certification", "no-defect-allowance",
                 # draft.4, after the adversarial review (the review's own five, and the defect it found)
                 "forget-unkept-delta", "reset-on-improvement", "launder-on-check", "release-drops-cert", "no-guards",
                 "fallback-ignores-seed-delta"]
# Under injected faults each of these must break J, checked alone
COORD_FI_MUTANTS = ["per-attempt-delta", "forget-rejected-delta", "forget-discarded-delta", "reset-after-recovery",
                    "no-defect-allowance", "forget-unkept-delta", "reset-on-improvement", "launder-on-check",
                    "fallback-ignores-seed-delta"]
TWO = {"MaxC": "8", "MaxB": "5", "MaxCert": "1"}
TWO_D3 = {"MaxC": "8", "MaxB": "5", "MaxCert": "0"}
ONE_WORKER = ["-workers", "1"]

RUNS = [
    # (name, module, constants, invariants, property, expect, extra TLC flags)
    ("coordinator", "CoordinatorProtocol", {**COORD, "Mut": "{}"}, ["Inv"], "Termination", "pass", []),
    ("coordinator-draft3-ranges", "CoordinatorProtocol", {**COORD_D3, "Mut": "{}"}, ["Inv"], "Termination", "pass", []),
] + [
    (f"coordinator-mutant-{m}", "CoordinatorProtocol", {**COORD, "Mut": f'{{"{m}"}}'}, COORD_INVS, None,
     "violation", ONE_WORKER)
    for m in COORD_MUTANTS
] + [
    # I8 on its own: the consequence of a reserve without certification, even with I1 not checked
    ("coordinator-mutant-reserve-without-certification-I8-only", "CoordinatorProtocol",
     {**COORD, "Mut": '{"reserve-without-certification"}'}, ["I8"], None, "violation", ONE_WORKER),
] + [
    ("coordinator-faults", "CoordinatorProtocol", {**COORD_FI, "Mut": "{}"}, COORD_FI_INVS, "Termination", "pass", []),
] + [
    (f"coordinator-faults-mutant-{m}-J-only", "CoordinatorProtocol", {**COORD_FI, "Mut": f'{{"{m}"}}'}, ["J"], None,
     "violation", ONE_WORKER)
    for m in COORD_FI_MUTANTS
] + [
    ("two-requests", "TwoRequests", {**TWO, "Mut": "{}"}, ["Inv"], "Termination", "pass", []),
    ("two-requests-draft3-ranges", "TwoRequests", {**TWO_D3, "Mut": "{}"}, ["Inv"], "Termination", "pass", []),
] + [
    (f"two-requests-mutant-{m}", "TwoRequests", {**TWO, "Mut": f'{{"{m}"}}'}, ["Inv"], None, "violation", ONE_WORKER)
    for m in ["overbook", "borrow-reserve"]
] + [
    ("lifecycle", "Lifecycle", {"Allowed": FULL, "Mut": "{}"}, ["Inv"], None, "pass", ["-deadlock"]),
    ("lifecycle-doc-diagram", "Lifecycle", {"Allowed": DOC, "Mut": "{}"},
     ["Inv", "NoRevokeWithoutSuccessor", "NoProposalRejected", "NoRollback", "NoV1DefaultAfterV2Rollback"],
     None, "pass", ["-deadlock"]),
] + [
    (f"lifecycle-witness-{w}", "Lifecycle", {"Allowed": FULL, "Mut": "{}"}, [w], None, "witness", ["-deadlock"])
    for w in ["NoRevokeWithoutSuccessor", "NoProposalRejected", "NoRollback", "NoV1DefaultAfterV2Rollback"]
] + [
    (f"lifecycle-mutant-{'+'.join(m)}", "Lifecycle", {"Allowed": FULL, "Mut": "{" + ", ".join(f'"{x}"' for x in m) + "}"},
     ["Inv"], None, "violation", ["-deadlock"])
    for m in [("retire-with-dependents",), ("unread-retired",), ("no-atomic-undeprecate",),
              ("no-atomic-undeprecate", "retire-without-successor")]
]


def python_count(module, consts):
    """The Python explorer's distinct-state count for the same ranges, or None if there is no twin."""
    sys.path.insert(0, os.path.join(HERE, "..", "coordinator"))
    if module == "CoordinatorProtocol":
        import explore
        return explore.count_states(explore.params_tlc(int(consts["MaxB"]), int(consts["MaxA"]),
                                                       int(consts["MaxCert"]), int(consts["MaxDdef"]),
                                                       1 if consts["Faults"] == "TRUE" else 0))
    if module == "TwoRequests":
        import explore_multi
        return explore_multi.count_states(explore_multi.params_tlc(int(consts["MaxC"]), int(consts["MaxB"]),
                                                                   int(consts["MaxCert"])))
    return None


def trace_actions(out):
    """Action names of TLC's counterexample; an engine step is shown with the candidate it produced,
    and a defective verifier lineage chosen in the initial state is shown first."""
    steps = []
    for i, block in enumerate(re.split(r"^State \d+: <", out, flags=re.M)[1:]):
        name = re.match(r"\w+", block).group(0)
        c = re.search(r"^/\\ cand = \[([^\]]*)\]", block, re.M)
        if i == 0 and re.search(r"^/\\ defect = TRUE", block, re.M):
            steps.append("(defective lineage)")
        if name == "EngineStep" and c:
            f = dict(re.findall(r"(\w+) \|-> (\w+)", c.group(1)))
            name += (f"(claim={f.get('claim')}" + (",prob" if f.get("d", "0") != "0" else "")
                     + (",FAILS" if f.get("f") == "TRUE" else ",corrupt" if f.get("true") == "99" else "") + ")")
        steps.append(name)
    return steps


def run(jar, name, module, consts, invs, prop, expect, flags, workdir):
    cfg = os.path.join(workdir, f"{name}.cfg")
    with open(cfg, "w") as f:
        f.write("SPECIFICATION Spec\n")
        f.write("CONSTANTS\n" + "".join(f"  {k} = {v}\n" for k, v in consts.items()))
        for inv in invs:
            f.write(f"INVARIANT {inv}\n")
        if prop:
            f.write(f"PROPERTY {prop}\n")
    workers = [] if "-workers" in flags else ["-workers", "auto"]
    cmd = ["java", "-XX:+UseParallelGC", "-cp", jar, "tlc2.TLC"] + workers + ["-nowarning", "-noGenerateSpecTE",
           "-metadir", os.path.join(workdir, name + ".states"), "-config", cfg] + flags + [os.path.join(HERE, module + ".tla")]
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=workdir)
    dt = time.time() - t0
    out = p.stdout + p.stderr
    m = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found", out)
    distinct = int(m.group(2).replace(",", "")) if m else None
    viol = re.search(r"Invariant (\w+) is violated", out)
    tprop = re.search(r"Temporal properties were violated|is violated by the initial state", out)
    deadlock = "Deadlock reached" in out
    ok_finish = "Model checking completed. No error has been found." in out
    py_states, py_seconds = None, None
    if expect == "pass":
        ok = ok_finish and not viol and not deadlock and not tprop
        if "Mut" in consts and consts["Mut"] == "{}":
            t1 = time.time()
            py_states = python_count(module, consts)
            py_seconds = round(time.time() - t1, 1)
            if py_states is not None and py_states != distinct:
                ok = False
    else:
        ok = bool(viol)
    trace = []
    if viol:
        trace = trace_actions(out)
    return {"name": name, "module": module, "constants": consts, "invariants": invs, "property": prop,
            "expect": expect, "ok": ok, "distinct_states": distinct,
            "python_states": py_states, "python_seconds": py_seconds,
            "violated": viol.group(1) if viol else None, "trace_actions": trace,
            "deadlock": deadlock, "seconds": round(dt, 1),
            "tail": "" if ok else out[-1500:]}


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: run_tlc.py /path/to/tla2tools.jar [--json OUT]")
    jar = sys.argv[1]
    h = hashlib.sha256(open(jar, "rb").read()).hexdigest()
    if h != JAR_SHA256:
        print(f"note: jar SHA-256 {h} differs from the one this was checked with", file=sys.stderr)
    results = []
    with tempfile.TemporaryDirectory() as wd:
        for r in RUNS:
            res = run(jar, *r, workdir=wd)
            results.append(res)
            print(f"{'OK ' if res['ok'] else 'BAD'} {res['name']:58s} expect={res['expect']:9s} "
                  f"states={res['distinct_states']} violated={res['violated']} {res['seconds']}s"
                  + (f"  python={res['python_states']} ({res['python_seconds']}s)" if res['python_states'] is not None else "")
                  + (f"  trace: {' -> '.join(res['trace_actions'])}" if res['trace_actions'] else ""), flush=True)
            if not res["ok"]:
                print(res["tail"], file=sys.stderr)
    if "--json" in sys.argv:
        json.dump({"jar_sha256": h, "results": results}, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1)
    sys.exit(0 if all(r["ok"] for r in results) else 1)


if __name__ == "__main__":
    main()
