"""Run TxEffects.tla with TLC on every run of explore_tx.RUNS and compare with the Python explorer.

    python3 architecture/spec/wp1-machines/transaction/run_tlc.py /path/to/tla2tools.jar
    python3 architecture/spec/wp1-machines/transaction/run_tlc.py JAR --json OUT [--extended] [--only NAME ...]

A local copy of the pattern of architecture/spec/tla/run_tlc.py (same jar check, same
-noGenerateSpecTE, same outcome classes), extended with the Python comparison. The jar is not
committed; this was checked with TLC "Version 2026.11.28.004411" (SHA-256 below).

Expectations (explore_tx.py, "the runs"):
  pass        TLC: no error with every invariant of the run and RecBound, the run's action properties
              (T4Act, T7Seal, EdgesOK with the invariants), the temporal property Termination
              (<>Terminated under Spec, weak fairness of Next, or SpecService, which adds strong
              fairness of every record's success step) and, under Spec, HeldResolved and
              CommittedReleased; distinct states must EQUAL the Python explorer's count, and
              Python's leads-to check must agree.
  equivalent  as pass, and the count must also equal the baseline run's (the mutant's graph is the
              model's).
  violation   TLC (-deadlock, one worker, so the trace is shortest): the same invariant or action
              property as Python, with a step-for-step identical trace.
  witness     the same, for a situation.
  leadsto     TLC: Termination holds and the named leads-to property is violated, after a complete
              search whose count must EQUAL Python's; Python's leads-to check finds the same failure.
  liveness    TLC run 1 (-deadlock, PROPERTY Termination): the temporal property is violated; the
              distinct-state count of a complete search must EQUAL Python's (TLC checks liveness during
              the search and may stop at the violation first; then a safety-only search counts the
              states). TLC run 2 (deadlock checking on), when Python found a deadlock: "Deadlock
              reached" with the same trace.
The script exits non-zero if any outcome or comparison differs.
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
sys.path.insert(0, HERE)
import explore_tx as X  # noqa: E402

JAR_SHA256 = "df7cef5d37bcca879817424c001696e07fd094d68a72690449af3045fd972469"
MODULE = os.path.join(HERE, "TxEffects.tla")
# HeldResolved and CommittedReleased (2 x MaxRecs leads-to properties) are left to Python above this
LEADS_TO_LIMIT = 300000


def tla_value(v):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, (set, frozenset, list, tuple)):
        return "{" + ", ".join(f'"{m}"' for m in sorted(v)) + "}"
    return f'"{v}"'


CONST_MAP = [("ProgName", "prog"), ("Faults", "faults"), ("Latent", "latent"), ("Checks", "checks"),
             ("CheckMiss", "checkmiss"), ("VoteMiss", "votemiss"), ("A1Reading", "a1"), ("Routing", "routing"),
             ("HaltPolicy", "halt"), ("ReleasePolicy", "release"), ("InternalPolicy", "internal"),
             ("MaxUns", "uns"), ("LateResp", "late"), ("Res", "res"), ("EarlyPolicy", "early"),
             ("Clock", "clock"), ("Reopen", "reopen"), ("Deadline", "deadline"), ("Mut", "mut")]


def write_cfg(path, cfg, maxrecs, invariants, properties):
    with open(path, "w") as f:
        f.write(f"SPECIFICATION {'SpecService' if cfg.fair == 'service' else 'Spec'}\nCONSTANTS\n")
        for k, field in CONST_MAP:
            f.write(f"  {k} = {tla_value(getattr(cfg, field))}\n")
        # TLC's configuration files take no negative literal: unbounded failures are a flag
        f.write(f"  Env = {max(cfg.env, 0)}\n  EnvInf = {tla_value(cfg.env < 0)}\n  MaxRecs = {maxrecs}\n")
        for inv in invariants:
            f.write(f"INVARIANT {inv}\n")
        for p in properties:
            f.write(f"PROPERTY {p}\n")


def tlc(jar, name, cfg, maxrecs, invariants, properties, flags, workdir):
    cfgp = os.path.join(workdir, name + ".cfg")
    write_cfg(cfgp, cfg, maxrecs, invariants, properties)
    cmd = ["java", "-XX:+UseParallelGC", "-cp", jar, "tlc2.TLC", "-nowarning", "-noGenerateSpecTE",
           "-metadir", os.path.join(workdir, name + ".states"), "-config", cfgp] + flags + [MODULE]
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=workdir)
    dt = time.time() - t0
    out = p.stdout + p.stderr
    m = re.findall(r"([\d,]+) states generated, ([\d,]+) distinct states found", out)
    distinct = int(m[-1][1].replace(",", "")) if m else None
    viol = re.search(r"Invariant (\w+) is violated", out)
    aprop = re.search(r"Action property (\w+) is violated", out)
    tprop = re.search(r"Temporal propert(?:y|ies) (\w+)? ?(?:was|were) violated", out)
    deadlock = "Deadlock reached" in out
    clean = "Model checking completed. No error has been found." in out
    steps = re.findall(r"^State (\d+): <(\w+)", out, re.M)
    trace = [a for _, a in steps]
    return {"distinct": distinct, "invariant": viol.group(1) if viol else None,
            "action_property": aprop.group(1) if aprop else None, "temporal": bool(tprop),
            "deadlock": deadlock, "clean": clean, "trace": trace, "seconds": round(dt, 1),
            "tail": out[-2500:]}


def run(jar, entry, workdir, baselines=None):
    name, kw, expect, check = entry
    cfg = X.cfg_of(kw)
    props = X.props_of(kw, check)
    py = X.run_one(name, kw, expect, check)
    res = {"name": name, "expect": expect, "config": cfg.as_dict(), "props": props, "python": py}
    maxrecs = max(py["max_records"], 1)
    if expect in ("pass", "equivalent"):
        temporal = ["Termination"]
        if cfg.fair == "weak" and py["states"] <= LEADS_TO_LIMIT:
            temporal += ["HeldResolved", "CommittedReleased"]
        t = tlc(jar, name, cfg, maxrecs, list(check) + ["RecBound"], props + temporal, ["-workers", "auto"], workdir)
        ok = t["clean"] and t["distinct"] == py["states"] and py["ok"]
        if expect == "equivalent":
            base = kw["baseline"]
            bentry = next(e for e in X.RUNS if e[0] == base)
            bstates = (baselines or {}).get(base) or X.run_one(*bentry)["states"]
            res["baseline_states"] = bstates
            ok = ok and py["states"] == bstates
        res["tlc"] = t
    elif expect in ("violation", "witness"):
        t = tlc(jar, name, cfg, 16, check, props, ["-deadlock", "-workers", "1"], workdir)
        tname = t["invariant"] or t["action_property"]
        res["trace_identical"] = t["trace"][1:] == py["trace"]
        ok = bool(tname) and tname == py["violated"] and py["ok"] and res["trace_identical"]
        res["tlc"] = t
    elif expect == "leadsto":
        t = tlc(jar, name, cfg, maxrecs, list(check) + ["RecBound"], props + ["Termination", kw["leadsto"]],
                ["-workers", "auto"], workdir)
        ok = t["temporal"] and not t["invariant"] and not t["action_property"] and not t["deadlock"] \
            and t["distinct"] == py["states"] and py["ok"]
        res["tlc"] = t
    else:  # liveness
        t = tlc(jar, name, cfg, maxrecs, check, props + ["Termination"], ["-deadlock", "-workers", "auto"], workdir)
        res["tlc"] = t
        distinct = t["distinct"]
        if t["temporal"] and distinct != py["states"]:
            # TLC checks liveness during the search and may stop at the violation before the search is
            # complete: count the states with a second, safety-only search
            tf = tlc(jar, name + "-full", cfg, maxrecs, check, props, ["-deadlock", "-workers", "auto"], workdir)
            res["tlc_full"] = tf
            distinct = tf["distinct"] if tf["clean"] else None
        ok = t["temporal"] and not t["invariant"] and not t["action_property"] and distinct == py["states"] \
            and py["ok"]
        if py["deadlock"]:
            t2 = tlc(jar, name + "-dl", cfg, maxrecs, check, props, ["-workers", "1"], workdir)
            res["trace_identical"] = t2["trace"][1:] == py["deadlock_trace"]
            ok = ok and t2["deadlock"] and res["trace_identical"]
            res["tlc_deadlock"] = t2
    res["ok"] = ok
    for k in ("tlc", "tlc_deadlock", "tlc_full"):
        if k in res and ok:
            res[k].pop("tail", None)
    return res


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: run_tlc.py /path/to/tla2tools.jar [--json OUT] [--extended] [--only NAME ...]")
    jar = sys.argv[1]
    h = hashlib.sha256(open(jar, "rb").read()).hexdigest()
    if h != JAR_SHA256:
        print(f"note: jar SHA-256 {h} differs from the one this was checked with", file=sys.stderr)
    runs = X.RUNS + (X.EXTENDED if "--extended" in sys.argv else [])
    if "--only" in sys.argv:
        names = sys.argv[sys.argv.index("--only") + 1:]
        names = [n for n in names if not n.startswith("--")]
        runs = [r for r in runs if r[0] in names]
    results, counts = [], {}
    with tempfile.TemporaryDirectory() as wd:
        for entry in runs:
            r = run(jar, entry, wd, counts)
            results.append(r)
            t, py = r["tlc"], r["python"]
            if r["expect"] in ("pass", "equivalent"):
                counts[r["name"]] = py["states"]
            what = (f"TLC distinct={t['distinct']} python={py['states']}"
                    if r["expect"] in ("pass", "liveness", "equivalent", "leadsto")
                    else f"TLC {t['invariant'] or t['action_property']} in {max(len(t['trace']) - 1, 0)} steps, "
                         f"python {py['violated']} in {len(py['trace'] or [])} steps")
            same = "" if "trace_identical" not in r else (" same trace" if r["trace_identical"] else " OTHER TRACE")
            print(f"{'OK ' if r['ok'] else 'BAD'} {r['name']:40s} expect={r['expect']:10s} {what}{same} "
                  f"tlc {t['seconds']}s py {py['seconds']}s", flush=True)
            if not r["ok"]:
                print(t.get("tail", ""), file=sys.stderr)
    if "--json" in sys.argv:
        with open(sys.argv[sys.argv.index("--json") + 1], "w") as f:
            json.dump({"jar_sha256": h, "tlc_version": "2026.11.28.004411", "results": results}, f, indent=1)
    sys.exit(0 if all(r["ok"] for r in results) else 1)


if __name__ == "__main__":
    main()
