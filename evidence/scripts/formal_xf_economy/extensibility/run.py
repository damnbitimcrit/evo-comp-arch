"""Forward-compatibility harness: run the properties against adapters, then the mutants (harness power).

    python3 -B evidence/scripts/formal_xf_economy/extensibility/run.py                 # everything (about 1 min)
    python3 -B .../run.py --adapters synthesis [--only P2,P5] [--flips 150] [--no-mutants] [--json out.json]

Exit status: 0 when the harness's own controls behave (the positive control passes P1-P8 and scores on P9, and every
mutant fails the property it targets); 1 otherwise. A candidate's FAIL is a result, not an exit error.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True        # write nothing outside this directory (codec, semantics and xf live elsewhere)

import argparse  # noqa: E402
import importlib  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import time  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import adapters  # noqa: E402
import props  # noqa: E402


def load(name):
    return importlib.import_module(f"adapters.{name}").ADAPTER


def table(name, results):
    print(f"\n=== {name} ===")
    for r in results:
        print(f"  {r['id']:4} {r['status']:12} {r['title']}")
        print(f"       {r['summary']}")
        for f in r.get("failures", [])[:4]:
            print(f"       - {f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapters", default=",".join(adapters.CANDIDATES))
    ap.add_argument("--only", default="")
    ap.add_argument("--flips", type=int, default=150)
    ap.add_argument("--no-mutants", action="store_true")
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    only = {x.strip().upper() for x in a.only.split(",") if x.strip()}
    report, ok, t0 = {"adapters": {}, "mutants": {}}, True, time.time()
    for name in [x for x in a.adapters.split(",") if x]:
        A = load(name)
        t = time.time()
        res = props.run(A, a.flips, only)
        import model
        sizes = {}
        for pol in A.writer_policies:
            sizes[pol] = {"archive G8": len(A.encode(model.archive(8)[0], 8, pol))}
            for f in ("MODE", "SEEDS", "COLUMN", "CRIT"):
                sizes[pol][f"{f} workload at G{model.gen_of(f)}"] = len(A.encode(model.workload(f)[0], model.gen_of(f), pol))
        report["adapters"][A.name] = {"description": A.description, "notes": A.notes, "results": res,
                                      "reader_state_G8": A.reader_state(8), "stream_bytes": sizes,
                                      "seconds": round(time.time() - t, 1)}
        table(f"{A.name}: {A.description}", res)
        print(f"  bytes (INFO; tiny interleaved workloads, not economy evidence): {sizes}")
        if A.name == "control":
            bad = [r["id"] for r in res if r["status"] not in ("PASS", "SCORE") and r["id"] != "P6r"]
            if bad:
                ok = False
                print(f"  !! positive control does not pass {bad}: harness defect or contradictory properties")
    if not a.no_mutants:
        from adapters.mutants import MUTANTS
        ctl = load("control")
        base = {r["id"]: r for r in props.run(ctl, 30, only)} if "control" not in report["adapters"] else \
            {r["id"]: r for r in report["adapters"]["control"]["results"]}
        print("\n=== mutants of the positive control (harness power): status of every property ===")
        ids = [r for r in base]
        print("  " + "mutant".ljust(38) + "target  detected  " + " ".join(i.ljust(5) for i in ids))
        for M in MUTANTS:
            res = {r["id"]: r for r in props.run(M, 30, only)}
            tgt = res.get(M.target)
            if tgt is None:
                continue
            if M.target == "P9":
                det = tgt["status"] == "FAIL" or tgt["metrics"]["score"] < base["P9"]["metrics"]["score"]
            else:
                det = tgt["status"] == "FAIL"
            ok &= det
            report["mutants"][M.name] = {"target": M.target, "detected": det,
                                         "statuses": {k: v["status"] for k, v in res.items()},
                                         "target_summary": tgt["summary"], "target_failures": tgt.get("failures", [])[:3]}
            print("  " + M.name.ljust(38) + M.target.ljust(8) + ("yes" if det else "NO").ljust(10) +
                  " ".join(res[i]["status"][:5].ljust(5) if i in res else "-    " for i in ids))
    print(f"\nharness controls {'OK' if ok else 'NOT OK'}; {round(time.time() - t0, 1)} s")
    if a.json:
        with open(a.json, "w") as f:
            json.dump(report, f, indent=1, default=lambda x: x.hex() if isinstance(x, bytes) else str(x))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
