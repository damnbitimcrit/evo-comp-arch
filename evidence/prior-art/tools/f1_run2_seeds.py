#!/usr/bin/env python3
"""F1 run 2: freeze the round-1 snowball seeds and the known-item list (protocol sections 6 and 7).

Built deterministically from run 1's close hits (raw/gap-and-patents-final.json: f1_papers, f1_repos)
and the critic's missed close hits (raw/f1-critic.json), before any run-2 candidate is screened.

Outputs (raw/f1-run2/):
  seeds-round1.json  scholarly close hits, each with a DOI (or arXiv DOI) or a title for OpenAlex lookup
  known-items.json   every run-1 and critic close hit, with the kind (paper, patent, repository) and
                     whether run 2's databases could in principle return it (repositories: no)

Usage: python3 -I tools/f1_run2_seeds.py
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "raw" / "f1-run2"

DOI = re.compile(r"10\.\d{4,9}/[^\s\"'<>),;]+", re.I)
ARXIV = re.compile(r"arxiv\.org/abs/(\d{4}\.\d{4,5})", re.I)
PATENT = re.compile(r"patents\.google\.com/patent/([A-Z]{2}\d+[A-Z]\d?)", re.I)


def clean_title(t):
    t = re.split(r"\s+\(|;\s", t)[0]
    return t.strip().rstrip(":").strip()


def classify(h):
    url = h.get("url") or ""
    if PATENT.search(url):
        return "patent"
    if "github.com" in url or "gitlab" in url:
        return "repository"
    return "paper"


def main():
    run1 = json.loads((ROOT / "raw" / "gap-and-patents-final.json").read_text(encoding="utf-8"))
    critic = json.loads((ROOT / "raw" / "f1-critic.json").read_text(encoding="utf-8"))
    hits = [("run1-papers", h) for h in run1["f1_papers"]["close_hits"]]
    hits += [("run1-repos", h) for h in run1["f1_repos"]["close_hits"]]
    hits += [("critic", h) for h in critic["missed_close_hits"]]
    known, seeds = [], []
    for i, (src, h) in enumerate(hits, 1):
        kind = classify(h)
        text = " ".join(str(h.get(k) or "") for k in ("url", "citation", "version"))
        doi = None
        m = ARXIV.search(text)
        if m:
            doi = "10.48550/arXiv." + m.group(1)
        m2 = DOI.search(h.get("url") or "") or DOI.search(h.get("citation") or "")
        if m2:
            doi = m2.group(0).rstrip(".")
        pat = PATENT.search(h.get("url") or "")
        item = {"k": f"K{i:02d}", "source": src, "kind": kind, "title": h["title"],
                "search_title": clean_title(h["title"]), "doi": doi.lower() if doi else None,
                "arxiv": m.group(1) if m else None, "patent": pat.group(1) if pat else None,
                "url": h.get("url"), "blocks_run1": h.get("layers_covered"),
                "retrievable_by_run2": kind != "repository"}
        known.append(item)
        if kind == "paper":
            seeds.append({"label": item["k"], "doi": item["doi"], "title": None if item["doi"] else item["search_title"]})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "known-items.json").write_text(json.dumps(known, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / "seeds-round1.json").write_text(json.dumps(seeds, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    by = {}
    for k in known:
        by[k["kind"]] = by.get(k["kind"], 0) + 1
    print(f"known items {len(known)} {by}; seeds {len(seeds)} "
          f"(with DOI {sum(1 for s in seeds if s['doi'])}, title lookup {sum(1 for s in seeds if not s['doi'])})")


if __name__ == "__main__":
    main()
