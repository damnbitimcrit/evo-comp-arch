#!/usr/bin/env python3
"""F1 run 2, protocol section 7: how far the search reached. Reported, never as a guarantee.

1. Known-item re-retrieval: the fraction of run 1's and the critic's close hits (raw/f1-run2/known-items.json,
   frozen before screening) that run 2's keyword retrieval returns again, and the fraction its tagger selects.
   LEAKY: the run-2 vocabulary was written after those hits were seen, so this is an optimistic bound.
2. Capture-recapture over close hits (Chapman): N = (n1+1)(n2+1)/(m+1) - 1, where n1 = close hits found by
   keyword retrieval, n2 = close hits found by citation snowballing, m = found by both. Two 95% intervals:
   Wald (Seber's variance) and Chao's log-normal interval, which stays above the observed count.
   Both modalities favour well-cited English computer-science papers, so they do not capture independently;
   N is probably an UNDERESTIMATE.

Usage:
  python3 -I tools/f1_run2_reach.py known
  python3 -I tools/f1_run2_reach.py chapman CLOSE_HITS.json   (a JSON list of {key, by_keyword, by_snowball})
"""
import difflib
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
R2 = ROOT / "raw" / "f1-run2"


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def norm_doi(d):
    if not d:
        return None
    d = d.lower().strip()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d)
    return d


def arxiv_id(x):
    s = " ".join(str(x.get(k) or "") for k in ("id", "doi", "url"))
    m = re.search(r"(\d{4}\.\d{4,5})", s) if "arxiv" in s.lower() else None
    return m.group(1) if m else None


def patent_no(x):
    v = (x.get("venue") or "") if x.get("type") == "patent" else ""
    m = re.match(r"([A-Z]{2})(\d+)", v)
    return (m.group(1) + m.group(2)) if m else None


def load(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def match(k, recs, idx):
    """Return the matched record keys for known item k, and how."""
    hits = []
    d = norm_doi(k.get("doi"))
    if d and d in idx["doi"]:
        hits.append(("doi", idx["doi"][d]))
    if k.get("arxiv") and k["arxiv"] in idx["arxiv"]:
        hits.append(("arxiv", idx["arxiv"][k["arxiv"]]))
    if k.get("patent"):
        m = re.match(r"([A-Z]{2})(\d+)", k["patent"])
        if m and (m.group(1) + m.group(2)) in idx["patent"]:
            hits.append(("patent", idx["patent"][m.group(1) + m.group(2)]))
    t = norm_title(k.get("search_title"))
    if len(t) >= 20:
        for rt, key in idx["title"].items():
            if t == rt or (len(rt) >= 20 and (t in rt or rt in t)) or difflib.SequenceMatcher(None, t, rt).ratio() >= 0.9:
                hits.append(("title", key))
                break
    return hits


def index(recs, keyf):
    idx = {"doi": {}, "arxiv": {}, "patent": {}, "title": {}}
    for r in recs:
        key = keyf(r)
        d = norm_doi(r.get("doi"))
        if d:
            idx["doi"].setdefault(d, key)
            m = re.match(r"10\.48550/arxiv\.(\d{4}\.\d{4,5})", d)
            if m:
                idx["arxiv"].setdefault(m.group(1), key)
        a = arxiv_id(r)
        if a:
            idx["arxiv"].setdefault(a, key)
        p = patent_no(r)
        if p:
            idx["patent"].setdefault(p, key)
        t = norm_title(r.get("title"))
        if t:
            idx["title"].setdefault(t, key)
    return idx


def run1_scores(blocks):
    """Approximate run-2 block scores from run 1's block labels (a different scale: critic defect 8).
    A bare letter counts 2; a letter qualified as partial, weak, simulated, infrastructure-only, offline,
    design-only or similar counts 1."""
    sc = {}
    for b in blocks or []:
        m = re.match(r"\s*([A-H])\b(.*)", str(b))
        if not m:
            continue
        q = m.group(2).lower()
        weak = any(w in q for w in ("partial", "weak", "simulated", "only", "offline", "design", "management interface"))
        sc[m.group(1)] = max(sc.get(m.group(1), 0), 1 if weak else 2)
    return sc


def meets_run2_rule(sc):
    g = lambda k: sc.get(k, 0)
    return (g("A") >= 1 and g("A") + g("B") + g("C") + g("D") >= 5) or (g("A") >= 1 and g("G") == 2 and g("B") == 2 and g("C") >= 1)


def known():
    items = json.loads((R2 / "known-items.json").read_text(encoding="utf-8"))
    recs = load(R2 / "records.jsonl")
    cands = load(R2 / "candidates.jsonl") or load(R2 / "candidates-mainpass.jsonl")
    sel = [c for c in cands if c.get("selected")]
    sb = load(R2 / "snowball-records.jsonl")
    i_rec = index(recs, lambda r: r.get("id"))
    i_sel = index(sel, lambda r: r.get("key"))
    i_sb = index(sb, lambda r: r.get("id"))
    out = []
    for k in items:
        sc = run1_scores(k.get("blocks_run1"))
        out.append({"k": k["k"], "kind": k["kind"], "title": k["search_title"][:90],
                    "retrievable_by_run2": k["retrievable_by_run2"], "run1_blocks_as_scores": sc,
                    "meets_run2_close_hit_rule_approx": meets_run2_rule(sc),
                    "retrieved": bool(match(k, recs, i_rec)), "selected": bool(match(k, sel, i_sel)),
                    "snowball_neighbour": bool(match(k, sb, i_sb))})
    elig = [o for o in out if o["retrievable_by_run2"]]

    def frac(n, d):
        return {"n": n, "of": d, "rate": round(n / d, 3) if d else None, "wilson95": wilson(n, d)}
    res = {"leaky": True, "note": "optimistic bound: the run-2 vocabulary was written after these hits were seen",
           "eligible": len(elig), "excluded_repositories": len(out) - len(elig),
           "retrieved": frac(sum(o["retrieved"] for o in elig), len(elig)),
           "selected": frac(sum(o["selected"] for o in elig), len(elig)),
           "by_kind": {kind: {"retrieved": frac(sum(o["retrieved"] for o in elig if o["kind"] == kind),
                                                sum(1 for o in elig if o["kind"] == kind)),
                              "selected": frac(sum(o["selected"] for o in elig if o["kind"] == kind),
                                               sum(1 for o in elig if o["kind"] == kind))}
                       for kind in sorted({o["kind"] for o in elig})},
           "run2_rule_subset": {
               "note": "known items whose run-1 block labels, mapped to run-2 scores, meet run 2's close-hit rule (approximate: run 1 used a different scale)",
               "eligible": sum(1 for o in elig if o["meets_run2_close_hit_rule_approx"]),
               "retrieved": frac(sum(o["retrieved"] for o in elig if o["meets_run2_close_hit_rule_approx"]),
                                 sum(1 for o in elig if o["meets_run2_close_hit_rule_approx"])),
               "selected": frac(sum(o["selected"] for o in elig if o["meets_run2_close_hit_rule_approx"]),
                                sum(1 for o in elig if o["meets_run2_close_hit_rule_approx"]))},
           "items": out}
    (R2 / "reach-known-items.json").write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "items"}, indent=1))
    for o in out:
        if o["retrievable_by_run2"] and not o["retrieved"]:
            print("missed:", o["k"], o["kind"], o["title"])


def wilson(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


def chapman(n1, n2, m, z=1.96):
    N = (n1 + 1) * (n2 + 1) / (m + 1) - 1
    var = (n1 + 1) * (n2 + 1) * (n1 - m) * (n2 - m) / ((m + 1) ** 2 * (m + 2))
    r = n1 + n2 - m
    wald = [N - z * math.sqrt(var), N + z * math.sqrt(var)]
    f0 = N - r
    if f0 > 0:
        C = math.exp(z * math.sqrt(math.log(1 + var / f0 ** 2)))
        chao = [r + f0 / C, r + f0 * C]
    else:
        chao = [r, r]
    return {"n1": n1, "n2": n2, "m": m, "observed_distinct": r, "N_chapman": round(N, 1),
            "wald95": [round(x, 1) for x in wald], "chao_lognormal95": [round(x, 1) for x in chao],
            "estimated_unseen": round(N - r, 1),
            "caveat": "assumes independent capture; both modalities favour well-cited English CS papers, so N is probably an underestimate"}


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "known":
        known()
    elif mode == "chapman":
        hits = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        n1 = sum(1 for h in hits if h["by_keyword"])
        n2 = sum(1 for h in hits if h["by_snowball"])
        m = sum(1 for h in hits if h["by_keyword"] and h["by_snowball"])
        print(json.dumps(chapman(n1, n2, m), indent=1))
    else:
        print(__doc__)
        sys.exit(2)
