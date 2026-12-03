"""CLI: python3 -m sq0h.mlog {validate,query,costview,migration} [options] [paths...]

Paths are log files or directories (default: this repository's
evidence/measurement-log/). To check another branch's log without merging it,
point at a read-only worktree of that branch.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from sq0h.mlog import query as q
from sq0h.mlog.core import normalize, read_all
from sq0h.mlog.validate import validate


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m sq0h.mlog")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pv = sub.add_parser("validate", help="check records; exit 1 if any error")
    pv.add_argument("paths", nargs="*")
    pv.add_argument("--json", action="store_true")
    pv.add_argument("--quiet", action="store_true", help="summary only")
    pv.add_argument("--errors-only", action="store_true")

    pq = sub.add_parser("query", help="filter records")
    pq.add_argument("paths", nargs="*")
    for opt in ("--workstream", "--metric", "--subject", "--class", "--schema", "--mix", "--workload"):
        pq.add_argument(opt)
    pq.add_argument("--id", action="append")
    pq.add_argument("--has-cost", action="store_true")
    pq.add_argument("--all", action="store_true", help="include superseded records")
    pq.add_argument("--json", action="store_true")

    pc = sub.add_parser("costview", help="the cost model: engine mix x workload x quantity/component")
    pc.add_argument("paths", nargs="*")
    pc.add_argument("--json", action="store_true")
    pc.add_argument("--mix")
    pc.add_argument("--workload")

    pm = sub.add_parser("migration", help="how v0 records map to v1")
    pm.add_argument("paths", nargs="*")
    pm.add_argument("--json", action="store_true")

    a = ap.parse_args(argv)
    paths = a.paths or None

    if a.cmd == "validate":
        findings, summary = validate(paths)
        if a.json:
            print(json.dumps({"summary": summary, "findings": [f.as_dict() for f in findings]}, indent=1))
        else:
            if not a.quiet:
                for f in findings:
                    if a.errors_only and f.level != "error":
                        continue
                    print(f)
            print(json.dumps(summary))
        return 1 if summary["errors"] else 0

    if a.cmd == "query":
        vs = q.select(q.load_views(paths, include_superseded=a.all), ids=a.id, workstream=a.workstream,
                      metric=a.metric, subject=a.subject, cls=getattr(a, "class"), schema=a.schema,
                      mix=a.mix, workload=a.workload, has_cost=a.has_cost)
        if a.json:
            print(json.dumps([dict(v.record, _bound_v1=v.bound, _migration=v.migration) for v in vs], indent=1))
        else:
            print(q.table(vs))
            print(f"\n{len(vs)} record(s)")
        return 0

    if a.cmd == "costview":
        vs = q.select(q.load_views(paths), mix=a.mix, workload=a.workload, has_cost=True)
        print(json.dumps(q.cost_model(vs), indent=1) if a.json else q.cost_model_markdown(vs))
        return 0

    if a.cmd == "migration":
        c = Counter()
        rows = []
        for e in read_all(paths):
            if not e.record:
                continue
            v = normalize(e.record)
            if v.schema.endswith("/0"):
                c[v.migration] += 1
                rows.append({"id": e.record.get("id"), "migration": v.migration, "flags": v.flags})
        if a.json:
            print(json.dumps({"counts": c, "records": rows}, indent=1))
        else:
            for k, n in c.most_common():
                print(f"{n:5d}  {k}")
            for r in rows:
                if r["flags"]:
                    print(f"       {r['id']}: {'; '.join(r['flags'])}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
