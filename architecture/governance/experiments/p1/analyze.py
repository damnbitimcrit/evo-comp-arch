#!/usr/bin/env python3
"""Analysis for P1 arm M (PREREGISTRATION.md section 8). Standard library only.

Input: a JSON file with one record per (item, condition):
  {"item": str, "kind": "seeded"|"clean", "origin": "synthetic"|"historical",
   "cls": "C1".."C9" or null, "cond": "A"|"B"|"C"|"D",
   "void": bool,
   "caught": bool|null        # seeded: primary catch (scorers + location)
   "loc_only": bool|null      # seeded: some finding matches the location
   "verdict_detect": bool     # verdict is not "approve"
   "false_alarm": bool|null   # clean: verdict not approve and no finding judged real
   "real_found": int|null}    # clean: findings judged other_real by consensus
Run:  python3 -I analyze.py scored.json [--out results.json]
"""
import json
import math
import random
import sys

CONDS = ("A", "B", "C", "D")
PAIRS = [(a, b) for i, a in enumerate(CONDS) for b in CONDS[i + 1:]]
Z95 = 1.959963984540054
SEED = 20261202
B_RESAMPLES = 10000


def wilson(k, n, z=Z95):
    """95% Wilson score interval for k successes in n trials."""
    if n == 0:
        return (None, None, None)
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    lo = 0.0 if k == 0 else max(0.0, centre - half)
    hi = 1.0 if k == n else min(1.0, centre + half)
    return (p, lo, hi)


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def comiss(x, y):
    return mean([1 if (a and b) else 0 for a, b in zip(x, y)])


def phi(x, y):
    n = len(x)
    n11 = sum(1 for a, b in zip(x, y) if a and b)
    n10 = sum(1 for a, b in zip(x, y) if a and not b)
    n01 = sum(1 for a, b in zip(x, y) if b and not a)
    n00 = n - n11 - n10 - n01
    den = math.sqrt((n11 + n10) * (n01 + n00) * (n11 + n01) * (n10 + n00))
    return (n11 * n00 - n10 * n01) / den if den else None


def cohen_kappa(a, b):
    """Cohen's kappa for two binary raters over the same cases."""
    n = len(a)
    if n == 0:
        return None
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return (po - pe) / (1 - pe) if pe < 1 else None


def bootstrap(n_items, stat, b=None, seed=SEED):
    """Percentile 95% interval of stat(indices) over item resamples."""
    b = B_RESAMPLES if b is None else b
    rng = random.Random(seed)
    vals = []
    for _ in range(b):
        idx = [rng.randrange(n_items) for _ in range(n_items)]
        v = stat(idx)
        if v is not None:
            vals.append(v)
    if len(vals) < b * 0.9:
        return (None, None, len(vals))
    vals.sort()
    return (vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1], len(vals))


def miss_matrix(records):
    """Seeded items with a non-void primary verdict in all four conditions.
    Returns (item ids, {cond: [miss bool per item]}, excluded ids)."""
    by_item = {}
    for r in records:
        if r["kind"] != "seeded":
            continue
        by_item.setdefault(r["item"], {})[r["cond"]] = r
    items, excluded = [], []
    for it, cs in sorted(by_item.items()):
        if all(c in cs and not cs[c].get("void") and cs[c].get("caught") is not None for c in CONDS):
            items.append(it)
        else:
            excluded.append(it)
    miss = {c: [not by_item[it][c]["caught"] for it in items] for c in CONDS}
    return items, miss, excluded


def analyse(records):
    out = {"conditions": list(CONDS), "seed": SEED, "resamples": B_RESAMPLES}
    items, miss, excluded = miss_matrix(records)
    n = len(items)
    out["n_seeded_complete"] = n
    out["excluded_seeded_items"] = excluded
    # P1: catch rate per condition
    out["P1_catch"] = {}
    for c in CONDS:
        k = n - sum(miss[c])
        p, lo, hi = wilson(k, n)
        out["P1_catch"][c] = {"k": k, "n": n, "rate": p, "wilson95": [lo, hi],
                              "ceiling_or_floor": (p is not None and (p >= 0.95 or p <= 0.05))}
    # P2: joint miss of all four, independence prediction, rescue rate
    joint = [all(miss[c][i] for c in CONDS) for i in range(n)]
    kj = sum(joint)
    p, lo, hi = wilson(kj, n)
    prod4 = 1.0
    for c in CONDS:
        prod4 *= mean(miss[c]) if n else float("nan")
    ad = [miss["A"][i] and miss["D"][i] for i in range(n)]

    def rescue(idx):
        both = [i for i in idx if ad[i]]
        if not both:
            return None
        return sum(1 for i in both if not (miss["B"][i] and miss["C"][i])) / len(both)

    out["P2_joint_miss"] = {
        "k": kj, "n": n, "rate": p, "wilson95": [lo, hi],
        "independence_prediction": prod4 if n else None,
        "ratio_to_prediction": (p / prod4) if (n and prod4) else None,
        "replicates_both_miss": sum(ad),
        "rescue_rate_by_B_or_C": rescue(list(range(n))) if n else None,
        "rescue_rate_boot95": bootstrap(n, rescue)[:2] if n else None,
    }
    # P3: pairwise co-miss
    out["P3_pairs"] = {}
    for a, b in PAIRS:
        x, y = miss[a], miss[b]

        def cm(idx, x=x, y=y):
            return mean([1 if (x[i] and y[i]) else 0 for i in idx])

        def excess(idx, x=x, y=y):
            return mean([1 if (x[i] and y[i]) else 0 for i in idx]) - \
                mean([x[i] for i in idx]) * mean([y[i] for i in idx])

        def ph(idx, x=x, y=y):
            return phi([x[i] for i in idx], [y[i] for i in idx])

        out["P3_pairs"][a + b] = {
            "comiss": comiss(x, y) if n else None,
            "product_of_marginals": (mean(x) * mean(y)) if n else None,
            "comiss_boot95": bootstrap(n, cm)[:2] if n else None,
            "excess_boot95": bootstrap(n, excess)[:2] if n else None,
            "phi": phi(x, y) if n else None,
            "phi_boot95": bootstrap(n, ph)[:2] if n else None,
        }

    def diff(p, q):
        def f(idx):
            return mean([1 if (miss[p[0]][i] and miss[p[1]][i]) else 0 for i in idx]) - \
                mean([1 if (miss[q[0]][i] and miss[q[1]][i]) else 0 for i in idx])
        return f

    out["P3_differences"] = {}
    for p in [("A", "C"), ("A", "B"), ("D", "C"), ("D", "B")]:
        ref = ("A", "D")
        key = "comiss(%s,%s)-comiss(A,D)" % p
        out["P3_differences"][key] = {
            "estimate": diff(p, ref)(list(range(n))) if n else None,
            "boot95": bootstrap(n, diff(p, ref))[:2] if n else None,
        }
    # Secondary
    sec = {}
    seeded = [r for r in records if r["kind"] == "seeded" and not r.get("void") and r.get("caught") is not None]
    clean = [r for r in records if r["kind"] == "clean" and not r.get("void")]
    by = {}
    for r in seeded:
        by.setdefault((r["cond"], r.get("cls")), []).append(r["caught"])
    sec["catch_by_class"] = {"%s/%s" % k: {"k": sum(v), "n": len(v)} for k, v in sorted(by.items(), key=lambda kv: (kv[0][0], str(kv[0][1])))}
    hist = {}
    for r in seeded:
        hist.setdefault((r["cond"], r.get("origin")), []).append(r["caught"])
    sec["catch_by_origin"] = {}
    for (c, o), v in sorted(hist.items()):
        p_, lo_, hi_ = wilson(sum(v), len(v))
        sec["catch_by_origin"]["%s/%s" % (c, o)] = {"k": sum(v), "n": len(v), "rate": p_, "wilson95": [lo_, hi_]}
    sec["false_alarm"] = {}
    for c in CONDS:
        v = [r["false_alarm"] for r in clean if r["cond"] == c and r.get("false_alarm") is not None]
        p_, lo_, hi_ = wilson(sum(v), len(v))
        sec["false_alarm"][c] = {"k": sum(v), "n": len(v), "rate": p_, "wilson95": [lo_, hi_]}
    for name in ("loc_only", "verdict_detect"):
        sec[name] = {}
        for c in CONDS:
            v = [bool(r.get(name)) for r in seeded if r["cond"] == c]
            p_, lo_, hi_ = wilson(sum(v), len(v))
            sec[name][c] = {"k": sum(v), "n": len(v), "rate": p_, "wilson95": [lo_, hi_]}
    sec["real_defects_in_clean"] = sum((r.get("real_found") or 0) for r in clean)
    sec["void_reviews"] = sum(1 for r in records if r.get("void"))
    out["secondary"] = sec
    out["predictions"] = predictions(out, records, items, miss)
    return out


def predictions(out, records, items, miss):
    res = {}
    pairs = out["P3_pairs"]
    ok = all(v["excess_boot95"] and v["excess_boot95"][0] is not None and v["excess_boot95"][0] > 0 for v in pairs.values())
    some_ci = all(v["excess_boot95"] and v["excess_boot95"][0] is not None for v in pairs.values())
    res["H-a"] = "supported" if ok else ("not supported" if some_ci and all(v["excess_boot95"][1] <= 0 for v in pairs.values()) else "inconclusive")
    d = out["P3_differences"]
    ac, ab = d["comiss(A,C)-comiss(A,D)"]["boot95"], d["comiss(A,B)-comiss(A,D)"]["boot95"]
    if ac and ab and None not in ac + ab:
        inside = ac[0] <= 0 <= ac[1] and ab[0] <= 0 <= ab[1]
        res["H-b"] = "supported (not distinguishable; see power)" if inside else "not supported"
    else:
        res["H-b"] = "inconclusive"
    j = out["P2_joint_miss"]
    if j["rate"] is not None and j["independence_prediction"]:
        res["H-c"] = "supported" if j["wilson95"][0] >= 2 * j["independence_prediction"] else (
            "not supported" if j["wilson95"][1] < 2 * j["independence_prediction"] else "inconclusive")
    else:
        res["H-c"] = "inconclusive"
    co = out["secondary"]["catch_by_origin"]
    nh = sum(v["n"] for k, v in co.items() if k.endswith("/historical"))
    if nh >= 8 * len(CONDS):
        hs = sum(v["k"] for k, v in co.items() if k.endswith("/historical")) / nh
        ns = sum(v["n"] for k, v in co.items() if k.endswith("/synthetic"))
        ss = sum(v["k"] for k, v in co.items() if k.endswith("/synthetic")) / ns if ns else None
        res["H-d"] = {"historical": hs, "synthetic": ss, "verdict": "see bootstrap in report"}
    else:
        res["H-d"] = "descriptive only (fewer than 8 historical items)"
    pa, pb = out["P1_catch"]["A"], out["P1_catch"]["B"]
    fa, fb = out["secondary"]["false_alarm"]["A"], out["secondary"]["false_alarm"]["B"]
    res["H-e"] = {"catch_A": pa["rate"], "catch_B": pb["rate"], "false_alarm_A": fa["rate"], "false_alarm_B": fb["rate"]}
    return res


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    records = json.load(open(argv[1]))
    out = analyse(records)
    if "--out" in argv:
        json.dump(out, open(argv[argv.index("--out") + 1], "w"), indent=1, sort_keys=True)
    print(json.dumps(out, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
