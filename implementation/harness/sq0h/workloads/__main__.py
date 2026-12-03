"""CLI: python3 -m sq0h.workloads {list,commit,verify,reveal} ...

  list SET [--bundle FILE]           print instance ids and metadata
  commit SET --secret FILE           draw a secret bundle, write it to FILE (outside the repo), append the commitment
  verify SET --bundle-json JSON      check a revealed bundle against the commitment
  reveal SET --secret FILE --freeze REF   append the bundle to reveals.jsonl (after the proposer's freeze)
"""
from __future__ import annotations

import argparse
import json
import sys

from sq0h.workloads import commit_reveal as cr
from sq0h.workloads import linsys, sets


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m sq0h.workloads")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list"); p.add_argument("set"); p.add_argument("--bundle")
    p = sub.add_parser("commit"); p.add_argument("set"); p.add_argument("--secret", required=True)
    p = sub.add_parser("verify"); p.add_argument("set"); p.add_argument("--bundle-json", required=True)
    p = sub.add_parser("reveal"); p.add_argument("set"); p.add_argument("--secret", required=True)
    p.add_argument("--freeze", required=True, help="the proposer's frozen commit or tag")
    a = ap.parse_args(argv)
    sd = sets.SETS.get(a.set)
    if sd is None:
        print(f"unknown set {a.set}; known: {sorted(sets.SETS)}", file=sys.stderr)
        return 2
    if a.cmd == "list":
        bundle = None
        if a.bundle:
            with open(a.bundle) as f:
                bundle = json.load(f)["bundle"]
        k = 0
        for inst in sets.instances(sd, bundle):
            print(json.dumps(inst.meta()))
            k += 1
        print(f"{k} instances", file=sys.stderr)
        return 0
    if a.cmd == "commit":
        if sd["kind"] != "heldout":
            print("only held-out sets are committed", file=sys.stderr)
            return 2
        import hashlib
        import os

        from sq0h import hostinfo
        if hostinfo.worktree_dirty():
            print("refusing: commit the generator code first, so the commitment pins committed code", file=sys.stderr)
            return 3
        here = os.path.dirname(os.path.abspath(__file__))
        src = {f: hashlib.sha256(open(os.path.join(here, f), "rb").read()).hexdigest()
               for f in ("linsys.py", "sets.py", "commit_reveal.py")}
        bundle = cr.new_linsys_bundle()
        public = {k: v for k, v in sd.items() if k not in ("set",)}
        public.update({"generator_source_sha256": src, "sq0_commit": hostinfo.sq0_commit(),
                       "numpy": __import__("numpy").__version__})
        rec = cr.commit(a.set, linsys.GENERATOR, linsys.GENERATOR_VERSION, bundle,
                        public_params=public,
                        reveal_condition="after the proposer (ref-impl, or a Generation-3 contract proposal) names "
                                         "the commit it submits for evaluation; evaluation runs at that commit only",
                        secret_path=a.secret)
        print(json.dumps(rec, indent=1))
        return 0
    if a.cmd == "verify":
        ok = cr.verify_reveal(a.set, json.loads(a.bundle_json))
        print("match" if ok else "MISMATCH")
        return 0 if ok else 1
    if a.cmd == "reveal":
        print(json.dumps(cr.reveal(a.set, a.secret, freeze_ref=a.freeze), indent=1))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
