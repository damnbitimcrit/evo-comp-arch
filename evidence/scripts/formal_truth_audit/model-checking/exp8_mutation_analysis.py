"""Experiment 8: how strong are the coordinator invariants against defects nobody imagined?

The 18 + 9 designed mutants of explore.py were chosen by the authors (and their reviewers, of the same model
family) to show that each invariant has teeth. Here the mutants are generated mechanically from the protocol
code (explore.py's `successors`, i.e. the transition relation), with standard operators:
  ROR  relational operator: < <-> <=, > <-> >=, == <-> !=, in <-> not in
  AOR  arithmetic: + <-> -
  LCR  logical: and <-> or
  UOI  remove a `not`
  CRP  integer constant n -> n + 1 and n -> n - 1
  IFX  swap the branches of a conditional expression
  SDL  delete one `out.append(...)` (one transition)
Each mutant is executed with mut = {} over explore.py's default sweep (720 parameter sets) without faults
(I1-I8, deadlock, termination) and with fault injection (I1b, I6, I7, J, deadlock, termination), using
explore.py's own unmodified invariant checks. Outcomes:
  killed      some check fails (the search stops at the first failing state)
  unbounded   the mutant's state space exceeds 200,000 states in one parameter set, or exhausts 2.5 GB
              (an infinite model; reported separately, not as a detection by the invariants)
  crash       the mutant raises (not a detection by the invariants; reported separately)
  equivalent  survives and its state graphs are identical to the original's on the whole sweep
  survivor    survives with a different reachable state graph: a different protocol that passes every check
Survivors are then split by whether they reach states the original never reaches (permissive) or only drop
behaviour (restrictive).

    python3 evidence/scripts/formal_truth_audit/model-checking/exp8_mutation_analysis.py [--jobs 3]
"""
from __future__ import annotations

import ast
import copy
import json
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
EXPLORE = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "architecture", "spec", "coordinator", "explore.py"))
SRC = open(EXPLORE).read()

SWAP_CMP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq,
            ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In}


def mentions_mut(node):
    return any(isinstance(n, ast.Name) and n.id == "mut" for n in ast.walk(node))


def sites(func):
    """List of (op, node path) mutation sites inside func. Expressions that test a designed mutant
    ("x" in mut) are skipped: flipping them re-enables a designed mutant."""
    out = []
    for node in ast.walk(func):
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in SWAP_CMP:
            if not mentions_mut(node):
                out.append(("ROR", node))
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            out.append(("AOR", node))
        elif isinstance(node, ast.BoolOp):
            if not mentions_mut(node):
                out.append(("LCR", node))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            if not mentions_mut(node):
                out.append(("UOI", node))
        elif isinstance(node, ast.Constant) and type(node.value) is int:
            out.append(("CRP+", node))
            out.append(("CRP-", node))
        elif isinstance(node, ast.IfExp):
            if not mentions_mut(node.test):
                out.append(("IFX", node))
        elif (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
              and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == "append"
              and isinstance(node.value.func.value, ast.Name) and node.value.func.value.id == "out"):
            out.append(("SDL", node))
    return out


def build(k):
    """Source of explore.py with mutation k applied to `successors`; and a description."""
    tree = ast.parse(SRC)
    func = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "successors")
    op, node = sites(func)[k]
    desc_before = ast.unparse(node)
    lineno = getattr(node, "lineno", None)
    if op == "ROR":
        node.ops[0] = SWAP_CMP[type(node.ops[0])]()
    elif op == "AOR":
        node.op = ast.Sub() if isinstance(node.op, ast.Add) else ast.Add()
    elif op == "LCR":
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
    elif op == "UOI":
        # replace `not x` by `x`: find the parent and substitute
        for parent in ast.walk(func):
            for field, value in ast.iter_fields(parent):
                if value is node:
                    setattr(parent, field, node.operand)
                elif isinstance(value, list):
                    for i, v in enumerate(value):
                        if v is node:
                            value[i] = node.operand
    elif op == "CRP+":
        node.value = node.value + 1
    elif op == "CRP-":
        node.value = node.value - 1
    elif op == "IFX":
        node.body, node.orelse = node.orelse, node.body
    elif op == "SDL":
        node.value = ast.Constant(value=None)
    ast.fix_missing_locations(tree)
    return ast.unparse(tree), f"{op} line {lineno}: {desc_before}"


def load(src):
    m = types.ModuleType("explore_mut")
    m.__file__ = EXPLORE
    exec(compile(src, EXPLORE, "exec"), m.__dict__)
    return m


ORIG = load(SRC)


CAP = 200_000          # states per parameter set; the original's largest set has a few thousand
TIMEOUT = 900          # seconds per mutant (whole sweep)


def bfs(mod, p, stop_on_violation):
    """Explicit-state search with the mutant's successors and explore.py's own invariants (unmutated).
    Returns (verdict, states, edges): verdict None, or the first failing check."""
    from collections import deque
    starts = mod.initials(p)
    seen = set(starts)
    q = deque(starts)
    edges = {}
    while q:
        s = q.popleft()
        bad = mod.invariants(s, p, frozenset())
        if bad and stop_on_violation:
            return bad[0].split()[0], seen, edges
        succ = mod.successors(s, p, frozenset())
        edges[s] = [t for _, t in succ]
        if not succ and s[0] in (mod.INIT, mod.RUN) and stop_on_violation:
            return "deadlock", seen, edges
        for _, t in succ:
            if t not in seen:
                seen.add(t)
                q.append(t)
                if len(seen) > CAP:
                    return "unbounded", seen, edges
    if stop_on_violation and mod.find_cycle(edges) is not None:
        return "termination", seen, edges
    return None, seen, edges


def run_one(k):
    src, desc = build(k)
    try:
        mod = load(src)
        for fi in (0, 1):
            for kw in ORIG.PARAMS:
                v, _, _ = bfs(mod, mod.Params(FI=fi, **kw), True)
                if v:
                    return {"k": k, "desc": desc, "outcome": "unbounded" if v == "unbounded" else "killed",
                            "by": v, "fi": fi, "params": kw}
    except Exception as e:  # noqa: BLE001
        return {"k": k, "desc": desc, "outcome": "crash", "by": type(e).__name__}
    new_states = dropped = 0
    example = None
    for fi in (0, 1):
        for kw in ORIG.PARAMS:
            kw2 = dict(FI=fi, **kw)
            _, so, eo = bfs(ORIG, ORIG.Params(**kw2), False)
            _, sm, em = bfs(mod, mod.Params(**kw2), False)
            eo = {(a, b) for a, bs in eo.items() for b in bs}
            em = {(a, b) for a, bs in em.items() for b in bs}
            if so != sm or eo != em:
                extra = sm - so
                new_states += len(extra)
                dropped += len(so - sm)
                if extra and example is None:
                    s = sorted(extra, key=lambda x: str(x))[0]
                    r = mod.explore(mod.Params(**kw2))
                    example = {"params": kw2, "state": str(s), "trace": mod.trace(r, s)}
    if new_states == 0 and dropped == 0:
        return {"k": k, "desc": desc, "outcome": "equivalent"}
    return {"k": k, "desc": desc, "outcome": "survivor", "kind": "permissive" if new_states else "restrictive",
            "new_states": new_states, "dropped_states": dropped, "example": example}


def child(k, out):
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (2_500_000_000, 2_500_000_000))
    try:
        res = run_one(k)
    except MemoryError:
        res = {"k": k, "desc": build(k)[1], "outcome": "unbounded", "by": "MemoryError"}
    json.dump(res, open(out, "w"), default=str)


def main():
    import subprocess
    import tempfile
    from concurrent.futures import ThreadPoolExecutor
    from collections import Counter
    jobs = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 3
    tree = ast.parse(SRC)
    func = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "successors")
    n = len(sites(func))
    tmp = tempfile.mkdtemp()

    def launch(k):
        out = os.path.join(tmp, f"{k}.json")
        try:
            subprocess.run([sys.executable, os.path.abspath(__file__), "--child", str(k), out],
                           timeout=TIMEOUT, capture_output=True)
            return json.load(open(out))
        except subprocess.TimeoutExpired:
            return {"k": k, "desc": build(k)[1], "outcome": "timeout"}
        except Exception as e:  # noqa: BLE001  (child killed, no output)
            return {"k": k, "desc": build(k)[1], "outcome": "unbounded", "by": f"child died: {type(e).__name__}"}

    with ThreadPoolExecutor(jobs) as ex:
        res = sorted(ex.map(launch, range(n)), key=lambda r: r["k"])
    json.dump(res, open(os.path.join(HERE, "exp8_mutants.json"), "w"), indent=1, default=str)
    c = Counter(r["outcome"] for r in res)
    print(f"mutation sites in successors: {n}; outcomes: {dict(c)}")
    valid = c["killed"] + c["survivor"]
    print(f"kill rate among non-equivalent mutants that terminate without crashing: {c['killed']}/{valid} = "
          f"{c['killed'] / valid:.3f}")
    byop = {}
    for r in res:
        byop.setdefault(r["desc"].split()[0], Counter())[r["outcome"]] += 1
    for op, cc in sorted(byop.items()):
        print(f"  {op:5s} {dict(cc)}")
    print("killed by:", dict(Counter(r["by"] for r in res if r["outcome"] == "killed")))
    print("unbounded / timeout / crash:")
    for r in res:
        if r["outcome"] in ("unbounded", "timeout", "crash"):
            print(f"  [{r['outcome']}:{r.get('by', '')}] {r['desc'][:140]}")
    print("survivors:")
    for r in res:
        if r["outcome"] == "survivor":
            print(f"  [{r['kind']}] {r['desc'][:160]}  (+{r['new_states']} / -{r['dropped_states']} states)")
            if r["example"]:
                print(f"      e.g. {r['example']['params']}: {' -> '.join(r['example']['trace'])}")


if __name__ == "__main__":
    if "--child" in sys.argv:
        i = sys.argv.index("--child")
        child(int(sys.argv[i + 1]), sys.argv[i + 2])
    else:
        main()
