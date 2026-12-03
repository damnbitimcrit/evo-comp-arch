"""Self-approval graph: find circular approval and common causes behind each judgment.

    python3 -I architecture/governance/graphs/selfapproval.py architecture/governance/graphs/sessions.json [--json OUT] [--mermaid OUT]

Input: a JSON graph (schema in graphs/README.md).
- `nodes`: {id, kind, label, carries?}. `kind` is role | cause | artifact. `carries` lists the
  fault classes a common cause can carry (vocabulary below).
- `edges`: {src, dst, rel, evidence, class}. Every rel except `judges` means "src can influence
  dst's content or behaviour": authors, instance_of, reads, supplies_input, edits, records, hosts.
- `judgments`: {id, judge, artifact, proposer, check, evidence}. A judgment is a verdict by
  `judge` on `artifact`, which `proposer` wrote.

Optional `trusted_mediators`: node ids (normally the owner) that cycle paths may not pass
through, unless the mediator is the judge itself. Such a path is the intended governance loop
(a session reports, the owner changes the doc, every judge reads the doc); counting it would
flag every judgment. The exclusion is an assumption, stated in the output.
A class that no node `carries` is reported as `not-modelled`, never as independent.

For every judgment the tool reports:
- **cycle**: the proposer, or the artifact itself, can influence the judge
  (a directed path proposer ~> judge or artifact ~> judge in the influence graph). The judged
  party shapes its own judge: circular self-approval.
- **common causes**: nodes C, other than the judge and the proposer, with paths C ~> proposer
  and C ~> judge. Each carries fault classes; a judgment is independent evidence against a
  fault class only if no cycle exists and no common cause carries that class.
This is the owner's derived-independence rule (D-ref-impl-01, amendment 1) applied to
sessions instead of engines: independence is relative to a fault class and derived from
shared causes, never declared.

Fault-class vocabulary: ref-impl's `eca.verifiers.independence.REGISTRY` on ws/ref-impl
(transient-hardware, systematic-hardware, toolchain, numeric-library, shared-code,
producer-algorithm, specification, assumption, authorship), plus `shared-data` (test vectors,
datasets, oracles and held-out sets both sides use) for session-level judgments.

Standard library only. Exit status 0; the report is the output.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import deque

CLASSES = ("transient-hardware", "systematic-hardware", "toolchain", "numeric-library", "shared-code",
           "producer-algorithm", "specification", "assumption", "authorship", "shared-data")
INFLUENCE = {"authors", "instance_of", "reads", "supplies_input", "edits", "records", "hosts", "derives"}


def load(path):
    with open(path, encoding="utf-8") as fh:
        g = json.load(fh)
    ids = {n["id"] for n in g["nodes"]}
    for e in g["edges"]:
        for end in (e["src"], e["dst"]):
            if end not in ids:
                raise SystemExit(f"edge {e} names unknown node {end}")
        if e["rel"] not in INFLUENCE | {"judges"}:
            raise SystemExit(f"unknown rel {e['rel']} in {e}")
    for j in g["judgments"]:
        for end in (j["judge"], j["artifact"], j["proposer"]):
            if end not in ids:
                raise SystemExit(f"judgment {j['id']} names unknown node {end}")
    for n in g["nodes"]:
        for c in n.get("carries", []):
            if c not in CLASSES:
                raise SystemExit(f"node {n['id']} carries unknown class {c}")
    return g


def influence_graph(g):
    adj = {n["id"]: [] for n in g["nodes"]}
    for e in g["edges"]:
        if e["rel"] in INFLUENCE:
            adj[e["src"]].append((e["dst"], e))
    return adj


def path(adj, src, dst, avoid=frozenset()):
    """Shortest influence path src ~> dst (list of edges), not passing through `avoid`."""
    if src == dst:
        return []
    prev = {src: None}
    q = deque([src])
    while q:
        u = q.popleft()
        for v, e in adj[u]:
            if v in prev or v in avoid:
                continue
            prev[v] = (u, e)
            if v == dst:
                out = []
                while prev[v] is not None:
                    u2, e2 = prev[v]
                    out.append(e2)
                    v = u2
                return list(reversed(out))
            q.append(v)
    return None


def ancestors(adj, target):
    rev = {}
    for u, outs in adj.items():
        for v, _ in outs:
            rev.setdefault(v, []).append(u)
    seen = {target}
    q = deque([target])
    while q:
        u = q.popleft()
        for w in rev.get(u, []):
            if w not in seen:
                seen.add(w)
                q.append(w)
    seen.discard(target)
    return seen


def analyse(g):
    adj = influence_graph(g)
    node = {n["id"]: n for n in g["nodes"]}
    mediators = frozenset(g.get("trusted_mediators", []))
    modelled = {fc for n in g["nodes"] for fc in n.get("carries", [])}
    out = []
    for j in g["judgments"]:
        J, A, P = j["judge"], j["artifact"], j["proposer"]
        cyc = []
        for src in (P, A):
            if src == J:
                cyc.append({"from": src, "path": ["(same node)"]})
                continue
            p = path(adj, src, J, avoid=mediators - {J, src})
            if p is not None:
                cyc.append({"from": src, "path": [f"{e['src']} -{e['rel']}-> {e['dst']}" for e in p]})
        common = sorted((ancestors(adj, P) & ancestors(adj, J)) - {P, J, A})
        carried = {}
        for c in common:
            for fc in node[c].get("carries", []):
                carried.setdefault(fc, []).append(c)
        per_class = {}
        for fc in CLASSES:
            if cyc:
                per_class[fc] = "cycle"
            elif fc in carried:
                per_class[fc] = "common-cause"
            elif fc not in modelled:
                per_class[fc] = "not-modelled"
            else:
                per_class[fc] = "no-shared-cause-found"
        out.append({"id": j["id"], "judge": J, "artifact": A, "proposer": P, "check": j.get("check", ""),
                    "cycles": cyc, "common_causes": {k: sorted(v) for k, v in carried.items()},
                    "per_class": per_class, "evidence": j.get("evidence", "")})
    return out


def mermaid(g, max_label=40):
    lines = ["flowchart LR"]
    shape = {"role": ('(["', '"])'), "cause": ('[("', '")]'), "artifact": ('["', '"]')}
    for n in g["nodes"]:
        a, b = shape.get(n["kind"], ('["', '"]'))
        lines.append(f'    {n["id"].replace("-", "_")}{a}{n["label"][:max_label]}{b}')
    for e in g["edges"]:
        arrow = "-.->" if e["rel"] == "judges" else "-->"
        lines.append(f'    {e["src"].replace("-", "_")} {arrow}|{e["rel"]}| {e["dst"].replace("-", "_")}')
    return "\n".join(lines)


def report(res):
    lines = ["| Judgment | Judge | Proposer | Cycle | Common causes (class: nodes) |", "|---|---|---|---|---|"]
    for r in res:
        cyc = "; ".join(f"{c['from']}: {' / '.join(c['path'])}" for c in r["cycles"]) or "none"
        cc = "; ".join(f"{k}: {', '.join(v)}" for k, v in sorted(r["common_causes"].items())) or "none"
        lines.append(f"| {r['id']} | {r['judge']} | {r['proposer']} | {cyc} | {cc} |")
    n = len(res)
    with_cycle = sum(1 for r in res if r["cycles"])
    lines.append("")
    lines.append(f"Judgments: {n}. With a cycle: {with_cycle}.")
    for fc in CLASSES:
        clear = sum(1 for r in res if r["per_class"][fc] == "no-shared-cause-found")
        unmod = sum(1 for r in res if r["per_class"][fc] == "not-modelled")
        tail = f" (class not modelled for {unmod}: no node carries it, so absence of a cause is not evidence)" if unmod else ""
        lines.append(f"- {fc}: no cycle and no shared cause found in {clear} of {n}{tail}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("graph")
    ap.add_argument("--json")
    ap.add_argument("--mermaid")
    a = ap.parse_args(argv)
    g = load(a.graph)
    res = analyse(g)
    if g.get("trusted_mediators"):
        print(f"Assumption: paths through {', '.join(g['trusted_mediators'])} are not counted as cycles "
              "(the intended governance loop).\n")
    print(report(res))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)
            fh.write("\n")
    if a.mermaid:
        with open(a.mermaid, "w", encoding="utf-8") as fh:
            fh.write(mermaid(g) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
