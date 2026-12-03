"""Compare TLC's state graph of tla/CoordinatorProtocol.tla with explore.py's, edge for edge.

Stronger than equal state counts: the two checkers must have the same states and the same transitions.
Adapted from the cmpgraph.py of the adversarial review of draft.4 (2026-11-30), extended to the
records with ghost fields and to fault injection.

    java -cp tla2tools.jar tlc2.TLC -workers 2 -noGenerateSpecTE -config G.cfg -dump dot graph.dot \
         architecture/spec/tla/CoordinatorProtocol.tla
    python3 architecture/spec/coordinator/compare_tlc_graph.py graph.dot MAXB MAXA MAXCERT MAXDDEF FAULTS [MUT...]

G.cfg sets MaxB, MaxA, MaxCert, MaxDdef, Faults (FALSE or TRUE, given here as 0 or 1) and Mut = {} (or the
mutants named here), with no INVARIANT line. The dump is large (about 130 MB at MaxB = 7 without faults,
280 MB with them); keep it out of the repository.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explore as e  # noqa: E402

dot, maxb, maxa, maxc, maxd, fi = sys.argv[1], *map(int, sys.argv[2:7])
mut = frozenset(sys.argv[7:])
PHN = {"INIT": e.INIT, "RUN": e.RUN, "MET": e.MET, "UNMET": e.UNMET, "REJ": e.REJ}


def val(x):
    return {"TRUE": True, "FALSE": False}.get(x, None) if x in ("TRUE", "FALSE") else int(x)


def rec(s):
    f = dict(re.findall(r"(\w+) \|-> (\w+)", s))
    return (int(f["claim"]), int(f["true"]), int(f["d"]), val(f["v"]), int(f["gk"]), val(f["gv"]), val(f["f"]))


def parse_label(lab):
    v, last = {}, None
    for part in lab.split("\\n"):
        m = re.match(r"/\\\\ (\w+) = (.*)$", part)
        if m:
            last = m.group(1)
            v[last] = m.group(2)
        else:  # a record printed over several lines
            v[last] += " " + part.strip()
    return v


NOC = (100, 100, 0, False, 0, False, False)


def key(v):
    costs = tuple(sorted(int(x) for x in re.findall(r"\d+", v["Costs"])))
    prm = (int(v["B"]), int(v["E0"]), int(v["EREQ"]), costs, int(v["CV"]), int(v["A"]), int(v["CERT"]), int(v["DDEF"]))
    ph = PHN[v["ph"].strip('\\"')]
    c = rec(v["cand"])
    cand = None if c == NOC else c
    best = rec(v["best"])
    if ph in (e.MET, e.UNMET):
        out = (int(v["outT"]), int(v["outR"]), int(v["outD"]), int(v["outG"]), v["outCert"] == "TRUE", int(v["outDd"]))
    else:
        assert (v["outT"], v["outR"], v["outD"], v["outDd"], v["outG"], v["outCert"]) == ("0",) * 5 + ("FALSE",), v
        out = e.NOOUT
    st = (ph, int(v["R"]), int(v["S"]), cand, best, int(v["D"]), int(v["G"])) + out + (int(v["failk"]),
                                                                                       v["defect"] == "TRUE")
    return prm, st


ids = {}
tlc_edges = set()
txt = open(dot).read()
for m in re.finditer(r'^(-?\d+) \[label="((?:[^"\\]|\\.)*)"', txt, re.M):
    ids[m.group(1)] = key(parse_label(m.group(2)))
for m in re.finditer(r'^(-?\d+) -> (-?\d+) \[label="([^"]*)"', txt, re.M):
    a, b, lab = m.groups()
    if a != b:
        tlc_edges.add((a, b))
tlc_nodes = set(ids.values())
tlc_e = {(ids[a], ids[b]) for a, b in tlc_edges}

py_nodes, py_e = set(), set()
for kw in e.params_tlc(maxb, maxa, maxc, maxd, fi):
    p = e.Params(**kw)
    prm = (p.B, p.E0, p.EREQ, tuple(p.costs), p.cv, p.A, p.CERT, p.DDEF)
    r = e.explore(p, mut)
    for s in r["parents"]:
        py_nodes.add((prm, s))
        for _, t in e.successors(s, p, mut):
            if t != s:
                py_e.add(((prm, s), (prm, t)))
print("nodes: tlc", len(tlc_nodes), "python", len(py_nodes), "equal", tlc_nodes == py_nodes)
print("edges: tlc", len(tlc_e), "python", len(py_e), "equal", tlc_e == py_e)
same = tlc_nodes == py_nodes and tlc_e == py_e
for x in list(tlc_nodes - py_nodes)[:3]:
    print(" only TLC node", x)
for x in list(py_nodes - tlc_nodes)[:3]:
    print(" only Python node", x)
for x in list(tlc_e - py_e)[:3]:
    print(" only TLC edge", x)
for x in list(py_e - tlc_e)[:3]:
    print(" only Python edge", x)
sys.exit(0 if same else 1)
