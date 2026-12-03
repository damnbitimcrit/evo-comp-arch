"""Check that gexplore.py with default options reproduces explore.py (draft.4, no mutant) state for state
and edge for edge on explore.py's default sweep, with and without fault injection.

    python3 evidence/scripts/formal_truth_audit/model-checking/validate.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "architecture", "spec", "coordinator"))
sys.path.insert(0, HERE)
import explore as orig  # noqa: E402
import gexplore as g  # noqa: E402

ok = True
for fi in (0, 1):
    n_o = n_g = 0
    for kw in g.default_params():
        po = orig.Params(FI=fi, **kw)
        pg = g.P(FI=fi, **kw)
        ro = orig.explore(po)
        rg = g.explore(pg)
        so, sg = set(ro["parents"]), set(rg["parents"])
        eo = {(a, b) for a in so for _, b in orig.successors(a, po, frozenset())}
        eg = {(a, b) for a in sg for _, b in g.successors(a, pg)}
        n_o += len(so)
        n_g += len(sg)
        if so != sg or eo != eg:
            ok = False
            print("DIFFERS", fi, kw, len(so), len(sg))
            break
    print(f"FI={fi}: explore.py {n_o} states, gexplore.py {n_g} states, identical graphs: {ok}")
sys.exit(0 if ok else 1)
