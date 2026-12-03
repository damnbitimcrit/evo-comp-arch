"""Experiment 12: small-scope hypothesis. Inside the models' own abstraction, do larger ranges than the published
sweeps expose anything? Ranges beyond every published sweep:
  E0 2..5, EREQ 0..2 (< E0), costs {1} {1,2} {2,3} {1,3} {1,2,3}, check cost 1..3, B from F0 = E0 + 1 + CERT (admitted) to F0 + 7,
  A 0..4 units, CERT 0..2, DDEF 0..2, delta units per probabilistic candidate {1} or {1,2} (heterogeneous),
  fault injection with one or TWO failures per run (the spec argues one is enough, sec 2.1, [reasoned]).
A seeded random sample of parameter sets is checked: without faults I1-I8, deadlock, termination; with faults
I1b, I6, I7, J (generalised to several failures), deadlock, termination.

    python3 evidence/scripts/formal_truth_audit/model-checking/exp12_enlarged_ranges.py [N] [--jobs 2]
"""
import os
import random
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gexplore as g  # noqa: E402

ALL = ("I1", "I1b", "I2", "I3", "I4", "I5", "I6", "I7", "I8")
FIV = ("I1b", "I6", "I7", "J")


def space():
    out = []
    for e0 in (2, 3, 4, 5):
        for er in (0, 1, 2):
            if er >= e0:
                continue
            for c in [(1,), (1, 2), (2, 3), (1, 3), (1, 2, 3)]:
                for cv in (1, 2, 3):
                    for ce in (0, 1, 2):
                        for b in range(e0 + 1 + ce, e0 + 1 + ce + 8):   # admitted: F0 <= B <= F0 + 7
                            for a in range(0, 5):
                                for dd in (0, 1, 2):
                                    for dls in ((1,), (1, 2)):
                                        out.append(dict(B=b, E0=e0, EREQ=er, costs=c, cv=cv, A=a, CERT=ce, DDEF=dd,
                                                        dls=dls))
    return out


def check(kw):
    res = []
    for fi, mf in ((0, 1), (1, 1), (1, 2)):
        p = g.P(FI=fi, maxfail=mf, **kw)
        r = g.explore(p, which=ALL if fi == 0 else FIV)
        bad = r["viol"] or r["dead"] or r["cycle"] is not None
        res.append((fi, mf, r["states"], bool(bad),
                    (r["viol"][0][0], g.trace(r, r["viol"][0][1])) if r["viol"] else None))
    return kw, res


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else 600
    jobs = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 2
    sp = space()
    rnd = random.Random(20261202)
    sample = rnd.sample(sp, n)
    with Pool(jobs) as pool:
        results = pool.map(check, sample, chunksize=4)
    tot = {(0, 1): 0, (1, 1): 0, (1, 2): 0}
    bad = []
    for kw, res in results:
        for fi, mf, st, b, v in res:
            tot[(fi, mf)] += st
            if b:
                bad.append((kw, fi, mf, v))
    print(f"parameter space {len(sp)} sets; random sample {n} (seed 20261202)")
    print(f"states: no faults {tot[(0, 1)]}, one failure {tot[(1, 1)]}, two failures {tot[(1, 2)]}")
    print(f"runs with a violation, deadlock or cycle: {len(bad)}")
    for x in bad[:10]:
        print("  ", x)
