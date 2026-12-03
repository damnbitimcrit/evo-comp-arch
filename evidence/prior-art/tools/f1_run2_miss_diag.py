#!/usr/bin/env python3
"""F1 run 2: why did keyword retrieval miss known close hits? A post-hoc diagnostic, not part of retrieval.

For each known scholarly item that run 2's keyword retrieval did not return (raw/f1-run2/reach-known-items.json),
fetch its OpenAlex record by DOI and classify the miss:
  not-indexed       OpenAlex has no record for the DOI
  no-abstract       the record has no abstract, so the title-and-abstract boolean rarely matches
  vocabulary        the run-2 tagger finds too few blocks in title+abstract for any family's boolean
  cap-truncation    title+abstract satisfy at least one family's boolean (approximated with the run-2 tagger's
                    regexes, one block per family group), so the item probably lies below the per-database
                    relevance cap (OpenAlex 100 per split)
The approximation differs from OpenAlex's own search (stemming, tokenisation), so the classes are indicative.
It changes nothing in the candidate set. Output: raw/f1-run2/reach-miss-diagnosis.json.

Usage: python3 -I tools/f1_run2_miss_diag.py
"""
import json
import time
import urllib.parse
import urllib.request
import ssl
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
R2 = ROOT / "raw" / "f1-run2"
SPEC = json.loads((ROOT / "f1-run2-spec.json").read_text(encoding="utf-8"))

import importlib.util
_spec = importlib.util.spec_from_file_location("ret", ROOT / "tools" / "f1_run2_retrieve.py")
ret = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ret)


def group_hit(group, tags, text):
    """Does title+abstract contain a term of this family group? Blocks use the tagger; composite term
    groups use a plain case-insensitive substring test on their terms."""
    b = SPEC["blocks"]
    cg = SPEC["composite_groups"]
    if group in b:
        return group in tags
    g = cg[group]
    if isinstance(g, list):
        return any(k in tags for k in g)
    low = text.lower()
    return any(t.lower() in low for t in g["terms"])


def main():
    known = json.loads((R2 / "reach-known-items.json").read_text(encoding="utf-8"))
    items = {k["k"]: k for k in json.loads((R2 / "known-items.json").read_text(encoding="utf-8"))}
    out = []
    ctx = ssl.create_default_context()
    for o in known["items"]:
        if not o["retrievable_by_run2"] or o["retrieved"] or o["kind"] != "paper":
            continue
        k = items[o["k"]]
        rec = {"k": k["k"], "title": k["search_title"][:100], "doi": k["doi"]}
        if not k["doi"]:
            rec["class"] = "not-indexed"
            rec["detail"] = "no DOI; title search finds no matching OpenAlex work (see deviation 4 for K01)"
            out.append(rec)
            continue
        url = "https://api.openalex.org/works/https://doi.org/" + urllib.parse.quote(k["doi"], safe="/") + \
              "?select=id,display_name,abstract_inverted_index,type,publication_year"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ret.UA}), timeout=30, context=ctx) as r:
                w = json.loads(r.read())
        except Exception as e:
            rec["class"] = "not-indexed"
            rec["detail"] = f"OpenAlex DOI lookup failed: {str(e)[:80]}"
            out.append(rec)
            time.sleep(1)
            continue
        ab = ret.inv_to_text(w.get("abstract_inverted_index"))
        text = (w.get("display_name") or "") + " " + (ab or "")
        tags = ret.tag(text)
        tags = sorted(tags) if not isinstance(tags, dict) else sorted(tags)
        fams = [f for f, d in SPEC["families"].items() if all(group_hit(g, tags, text) for g in d["all_of"])]
        rec.update({"openalex": w.get("id"), "has_abstract": bool(ab), "tagger_blocks": tags, "families_matched": fams})
        if not ab:
            rec["class"] = "no-abstract"
        elif fams:
            rec["class"] = "cap-truncation"
        else:
            rec["class"] = "vocabulary"
        out.append(rec)
        time.sleep(1)
    summary = {}
    for r in out:
        summary[r["class"]] = summary.get(r["class"], 0) + 1
    res = {"about": "post-hoc diagnosis of known scholarly close hits that run 2's keyword retrieval missed; indicative only",
           "summary": summary, "items": out}
    (R2 / "reach-miss-diagnosis.json").write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary))
    for r in out:
        print(r["k"], r["class"], r.get("tagger_blocks"), r.get("families_matched"), r["title"][:60])


if __name__ == "__main__":
    main()
