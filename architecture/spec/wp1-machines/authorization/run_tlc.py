"""Run the authorization-monitor model with TLC and with the Python explorer, and compare.

    python3 architecture/spec/wp1-machines/authorization/run_tlc.py /path/to/tla2tools.jar
    python3 architecture/spec/wp1-machines/authorization/run_tlc.py /path/to/tla2tools.jar --json OUT
    python3 architecture/spec/wp1-machines/authorization/run_tlc.py JAR --only NAME[,NAME...]
    python3 architecture/spec/wp1-machines/authorization/run_tlc.py JAR --json OUT --resume   # finish an interrupted run

Follows architecture/spec/tla/run_tlc.py. The jar is not committed; this session used the
one that reports "TLC Version 2026.11.28.004411" (SHA-256 below). TLC is always run with
-noGenerateSpecTE, so no trace files are written, one TLC process at a time (other agents
run TLC on the same machine), with its scratch files under $TMPDIR.

The suite is authz_explore.RUNS (one list, so both tools run the same entries), plus
authz_explore.LIVE_RUNS and authz_explore.COUNT_RUNS:
  pass       full search; every listed invariant holds, no deadlock, and <>Terminated holds
             under weak fairness. TLC's distinct-state count must equal the explorer's.
  violation  the one listed invariant (or action property) must be violated, by TLC
             (one worker, breadth-first, so the trace is a shortest one) and by the
             explorer; the two shortest traces must have the same length.
  live       Resub = "unbounded": EventsClose under SpecLW or SpecLS; TLC's verdict must
             equal the explorer's (authz_explore.liveness). When the property holds the
             distinct-state counts must be equal too; when it fails, TLC stops at the first
             violation and its count is partial. TLC's lasso is not compared (it is not a
             shortest one).
  count      every reading and mutant configuration fully explored at NEv = 1 with TypeOK
             only, deadlock checking on; the two distinct-state counts must be equal.
The script exits non-zero if any comparison or expectation fails.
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
import authz_explore as explore  # noqa: E402

JAR_SHA256 = "df7cef5d37bcca879817424c001696e07fd094d68a72690449af3045fd972469"
MODULE = "AuthzMonitor"


def tla_value(v):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, (list, tuple, frozenset, set)):
        return "{" + ", ".join(f'"{x}"' for x in sorted(v)) + "}"
    return f'"{v}"'


def norm(label):
    """TLC prints Receive("c1","rules","PASS",1,"S",TRUE,FALSE); the explorer Receive(c1,rules,PASS,1,S,True,False)."""
    return label.replace('"', "").replace("TRUE", "True").replace("FALSE", "False")


def run_tlc(jar, name, consts, invs, props, expect, workdir, spec="Spec"):
    cfg = os.path.join(workdir, f"{name}.cfg")
    with open(cfg, "w") as f:
        f.write(f"SPECIFICATION {spec}\nCONSTANTS\n")
        for k, v in consts.items():
            f.write(f"  {k} = {tla_value(v)}\n")
        for inv in invs:
            f.write(f"INVARIANT {inv}\n")
        for p in props:
            f.write(f"PROPERTY {p}\n")
    workers = "1" if expect == "violation" else "auto"
    cmd = ["java", "-Xmx3g", "-XX:+UseParallelGC", "-cp", jar, "tlc2.TLC", "-workers", workers, "-nowarning",
           "-noGenerateSpecTE", "-metadir", os.path.join(workdir, name + ".states"), "-config", cfg,
           os.path.join(HERE, MODULE + ".tla")]
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=workdir)
    dt = time.time() - t0
    out = p.stdout + p.stderr
    m = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found", out)
    distinct = int(m.group(2).replace(",", "")) if m else None
    viol = re.search(r"(?:Invariant|Action property|Temporal properties?) (\w+)? ?(?:is|were) violated", out)
    vname = None
    if viol:
        vname = viol.group(1) or "temporal"
    # "State 1: <Initial predicate>", then "State n: <Action(args) line l, col c to ... of module M>"
    trace = [norm(x) for x in re.findall(r"^State \d+: <(.+?)(?: line \d+, col [^>]*)?>\s*$", out, re.M)]
    if viol and not trace and "violated by the initial state" in out:
        trace = ["Initial predicate"]
    const = re.search(r"The invariant of (\w+) is equal to FALSE", out)   # a constant-level invariant
    if const and not viol:
        vname, trace = const.group(1), ["Initial predicate"]
    return {"distinct_states": distinct, "violated": vname, "trace": trace,
            "deadlock": "Deadlock reached" in out,
            "completed": "Model checking completed. No error has been found." in out,
            "seconds": round(dt, 1), "tail": out[-2500:]}


def consts_of(c):
    return {k: getattr(c, k) for k in explore.FIXED} | {"Mut": sorted(c.mut)}


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: run_tlc.py /path/to/tla2tools.jar [--json OUT [--resume]] [--only NAME,...]")
    jar = sys.argv[1]
    only = set(sys.argv[sys.argv.index("--only") + 1].split(",")) if "--only" in sys.argv else None
    h = hashlib.sha256(open(jar, "rb").read()).hexdigest()
    if h != JAR_SHA256:
        print(f"note: jar SHA-256 {h} differs from the one this was checked with", file=sys.stderr)
    results = []
    out_json = sys.argv[sys.argv.index("--json") + 1] if "--json" in sys.argv else None
    if "--resume" in sys.argv and out_json and os.path.exists(out_json):
        # keep the entries an interrupted run already finished, run only the rest
        with open(out_json) as f:
            results = json.load(f)["results"]
        done = {r["name"] for r in results}
        only = (only or ({r[0] for r in explore.RUNS} | {r[0] for r in explore.LIVE_RUNS}
                         | {explore.count_name(o, m) for o, m in explore.COUNT_RUNS})) - done

    def save():
        # written after every entry, so an interrupted run keeps what it finished
        if out_json:
            with open(out_json, "w") as f:
                json.dump({"jar_sha256": h, "results": results}, f, indent=1, default=str)

    with tempfile.TemporaryDirectory() as wd:
        for name, over, muts, invs, props, expect in explore.RUNS:
            if only is not None and name not in only:
                continue
            c = explore.cfg_of(over, muts)
            consts = consts_of(c)
            tprops = list(props) + (["Termination"] if expect == "pass" else [])
            t = run_tlc(jar, name, consts, list(invs), tprops, expect, wd)
            py = explore.explore(c, invs, props, stop=(expect == "violation"))
            if expect == "pass":
                ok = (t["completed"] and not t["violated"] and not t["deadlock"]
                      and t["distinct_states"] == py["states"] and py["complete"]
                      and not py["violations"] and not py["deadlocks"] and not py["rank_errors"])
                py_trace = None
            else:
                target = (list(invs) + list(props))[0]
                py_trace = py["violations"].get(target)
                ok = (t["violated"] == target and py_trace is not None
                      and len(t["trace"]) - 1 == len(py_trace))
            same_path = (py_trace is not None and
                         [explore.action_name(x) for x in py_trace] == t["trace"][1:])
            r = {"kind": "run", "name": name, "constants": consts, "invariants": list(invs),
                 "properties": tprops, "expect": expect, "ok": ok,
                 "tlc": {k: v for k, v in t.items() if k != "tail"},
                 "python": {"states": py["states"], "complete": py["complete"], "seconds": py["seconds"],
                            "deadlocks": py["deadlocks"], "rank_errors": py["rank_errors"],
                            "edges": py["edges"], "violations": py["violations"]},
                 "same_path": same_path}
            results.append(r)
            save()
            line = (f"{'OK ' if ok else 'BAD'} {name:44s} expect={expect:9s} tlc={t['distinct_states']} "
                    f"py={py['states']} {t['seconds']}s")
            if expect == "violation":
                line += f" violated={t['violated']} steps tlc={len(t['trace']) - 1} py={len(py_trace or [])}"
                line += f" same_path={same_path}  trace: {' -> '.join(t['trace'][1:])}"
            print(line, flush=True)
            if not ok:
                print(t["tail"], file=sys.stderr)
        for name, over, muts, tf, expect in explore.LIVE_RUNS:
            if only is not None and name not in only:
                continue
            c = explore.cfg_of(over, muts)
            consts = consts_of(c)
            t = run_tlc(jar, name, consts, [], ["EventsClose"], "live", wd, spec="SpecL" + tf[0])
            py = explore.liveness(c, tf)
            tlc_holds = t["completed"] and not t["violated"]
            # TLC stops at the first liveness violation, so its count is complete (and compared)
            # only when the property holds
            ok = (tlc_holds == py["holds"] == (expect == "holds") and not t["deadlock"]
                  and (t["violated"] in (None, "temporal"))
                  and (not tlc_holds or t["distinct_states"] == py["states"]))
            results.append({"kind": "live", "name": name, "constants": consts, "fairness": tf,
                            "expect": expect, "ok": ok, "tlc": {k: v for k, v in t.items() if k != "tail"},
                            "python": py})
            save()
            print(f"{'OK ' if ok else 'BAD'} {name:44s} expect={expect:9s} tlc={t['distinct_states']} "
                  f"py={py['states']} {t['seconds']}s tlc_holds={tlc_holds} py_holds={py['holds']} "
                  f"lasso_tlc={len(t['trace'])} {py['witness'] or ''}", flush=True)
            if not ok:
                print(t["tail"], file=sys.stderr)
        for over, muts in explore.COUNT_RUNS:
            name = explore.count_name(over, muts)
            if only is not None and name not in only:
                continue
            c = explore.cfg_of(dict(over), muts, small=True)
            consts = consts_of(c)
            t = run_tlc(jar, name, consts, ["TypeOK"], [], "count", wd)
            py = explore.explore(c, ["TypeOK"], (), stop=False)
            ok = (t["completed"] and not t["deadlock"] and t["distinct_states"] == py["states"]
                  and py["complete"] and not py["deadlocks"] and not py["rank_errors"] and not py["violations"])
            results.append({"kind": "count", "name": name, "constants": consts, "ok": ok,
                            "tlc": {k: v for k, v in t.items() if k != "tail"},
                            "python": {"states": py["states"], "seconds": py["seconds"], "edges": py["edges"],
                                       "deadlocks": py["deadlocks"], "rank_errors": py["rank_errors"]}})
            save()
            print(f"{'OK ' if ok else 'BAD'} {name:64s} tlc={t['distinct_states']} py={py['states']} "
                  f"{t['seconds']}s", flush=True)
            if not ok:
                print(t["tail"], file=sys.stderr)
    save()
    sys.exit(0 if all(r["ok"] for r in results) else 1)


if __name__ == "__main__":
    main()
