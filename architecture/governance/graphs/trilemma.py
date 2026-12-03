"""Classify authority structures: frozen rules, circular approval, external authority.

    python3 -I architecture/governance/graphs/trilemma.py architecture/governance/graphs/authority-structures.json

Each structure lists its rules and, for each rule, who may approve a change to it:
    {"name": ..., "source": ..., "rules": [{"id", "label", "changed_by": [rule ids or "EXT:<name>"],
      "conservative_only": [rule ids whose self-approval is limited to tightening]}]}
An entry "EXT:<name>" is an authority outside the rule set (the owner, a court, a fork).

The governance trilemma (authority-model.md §8, a coarse corollary of Formal's Theorem 23.1,
proposed limits entry L123 on ws/formal): in a finite rule set, either some rule has no
approver (frozen), or the approves-changes-to relation has a cycle (circular), or some
approval comes from outside (external). Enforcers are not modelled here; Theorem 23.1(d)
covers them. The tool reports which apply, and it marks a cycle
as *tightening-only* when every edge on it is listed in `conservative_only`.
Standard library only.
"""
from __future__ import annotations

import json
import sys


def sccs(nodes, adj):
    """Tarjan's strongly connected components (iterative)."""
    index, low, on, stack, out = {}, {}, set(), [], []
    counter = [0]
    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(adj.get(root, ())))]
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        on.add(root)
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]
                    counter[0] += 1
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(adj.get(w, ()))))
                    advanced = True
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                out.append(sorted(comp))
    return out


def classify(struct):
    rules = {r["id"]: r for r in struct["rules"]}
    adj = {rid: [] for rid in rules}          # approver -> rule it may change
    external, frozen = {}, []
    for rid, r in rules.items():
        if not r["changed_by"]:
            frozen.append(rid)
        for a in r["changed_by"]:
            if a.startswith("EXT:"):
                external.setdefault(rid, []).append(a[4:])
            elif a in rules:
                adj[a].append(rid)
            else:
                raise SystemExit(f"{struct['name']}: rule {rid} names unknown approver {a}")
    cycles = []
    for comp in sccs(list(rules), adj):
        if len(comp) > 1 or comp[0] in adj[comp[0]]:
            members = set(comp)
            edges = [(a, b) for a in comp for b in adj[a] if b in members]
            tight = all(a in rules[b].get("conservative_only", []) for a, b in edges)
            cycles.append({"rules": comp, "tightening_only": tight})
    options = []
    if frozen:
        options.append("frozen")
    if cycles:
        options.append("circular")
    if external:
        options.append("external")
    return {"name": struct["name"], "source": struct.get("source", ""), "frozen": frozen,
            "cycles": cycles, "external": external, "options": options}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    with open(argv[0], encoding="utf-8") as fh:
        data = json.load(fh)
    print("| Structure | Frozen rules | Cycles | External authority | Trilemma options |")
    print("|---|---|---|---|---|")
    results = [classify(s) for s in data["structures"]]
    for r in results:
        cyc = "; ".join(("{" + ", ".join(c["rules"]) + "}") + (" (tightening only)" if c["tightening_only"] else "")
                        for c in r["cycles"]) or "none"
        ext = "; ".join(f"{k} <- {', '.join(v)}" for k, v in r["external"].items()) or "none"
        print(f"| {r['name']} | {', '.join(r['frozen']) or 'none'} | {cyc} | {ext} | {', '.join(r['options'])} |")
    bad = [r["name"] for r in results if not r["options"]]
    if bad:
        print(f"ERROR: no option applies to {bad}; the trilemma claim would be false", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
