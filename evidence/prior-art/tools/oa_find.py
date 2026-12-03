#!/usr/bin/env python3
"""Open-access fallback waterfall: find legal open copies and metadata for a paper.

Usage:
  python3 -I evidence/prior-art/tools/oa_find.py --doi 10.1145/1629575.1629585
  python3 -I evidence/prior-art/tools/oa_find.py --title "Automatically patching errors in deployed software"
  python3 -I evidence/prior-art/tools/oa_find.py --doi ... --title ... --patents   # also step 4 (related patents)

Runs the metadata steps of evidence/prior-art/access-waterfall.md and prints JSON:
candidate open locations (each tagged with its waterfall step and source), the abstract,
citation counts, and related patents. It fetches metadata only: it downloads no PDF and
runs nothing it fetches. Standard library only; uses the environment's HTTPS proxy and CA.

It never queries Sci-Hub, LibGen, Anna's Archive or any unofficial mirror.
Unpaywall requires an email parameter; a generic project address is sent, not a person's.
"""
import argparse
import json
import re
import ssl
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

UA = "sq0-prior-art-oa-waterfall/0 (research; no personal contact)"
UNPAYWALL_EMAIL = "prior-art-research@example.org"
CTX = ssl.create_default_context()


def get(url, accept="application/json", timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception as e:  # network errors are recorded, not raised
        return 0, str(e).encode()


def jget(url):
    st, body = get(url)
    if st != 200:
        return st, None
    try:
        return st, json.loads(body)
    except ValueError:
        return st, None


def norm(t):
    return re.sub(r"[^a-z0-9 ]", "", (t or "").lower()).strip()


def abstract_from_inverted(inv):
    if not inv:
        return None
    pos = {}
    for w, idx in inv.items():
        for i in idx:
            pos[i] = w
    return " ".join(pos[i] for i in sorted(pos))


def run(doi, title, patents):
    out = {"query": {"doi": doi, "title": title}, "steps": [], "candidates": [], "abstract": None,
           "citations": {}, "related_patents": [], "notes": []}

    def log(step, source, url, status, n=0):
        out["steps"].append({"step": step, "source": source, "url": url, "http": status, "found": n})

    def cand(step, source, url, kind, version=None, note=None):
        if url and url not in {c["url"] for c in out["candidates"]}:
            out["candidates"].append({"step": step, "source": source, "url": url, "kind": kind,
                                      "version": version, "note": note})

    # Resolve DOI from title if needed (Crossref), and title from DOI.
    if doi:
        u = f"https://api.crossref.org/works/{urllib.parse.quote(doi)}"
        st, d = jget(u)
        log("0-metadata", "Crossref", u, st)
        if d:
            m = d["message"]
            title = title or (m.get("title") or [None])[0]
            for l in m.get("link", []):
                cand("2-aggregator", "Crossref link", l.get("URL"), l.get("content-type"), l.get("content-version"))
            for rel, items in (m.get("relation") or {}).items():
                for it in items:
                    if it.get("id-type") == "doi":
                        out["notes"].append(f"Crossref relation {rel}: doi:{it.get('id')}")
            out["citations"]["crossref_is_referenced_by"] = m.get("is-referenced-by-count")
    elif title:
        u = "https://api.crossref.org/works?rows=3&query.bibliographic=" + urllib.parse.quote(title)
        st, d = jget(u)
        log("0-metadata", "Crossref search", u, st)
        if d:
            for it in d["message"]["items"]:
                if norm((it.get("title") or [""])[0]) == norm(title):
                    doi = it["DOI"]
                    out["query"]["doi_resolved"] = doi
                    break

    # Step 1: author preprints -- arXiv (title search), OpenAlex repository locations, Semantic Scholar.
    if title:
        q = urllib.parse.quote(f'ti:"{title}"')
        u = f"http://export.arxiv.org/api/query?search_query={q}&max_results=5"
        st, body = get(u, accept="application/atom+xml")
        n = 0
        if st == 200:
            ns = {"a": "http://www.w3.org/2005/Atom"}
            for e in ET.fromstring(body).findall("a:entry", ns):
                et = e.findtext("a:title", default="", namespaces=ns)
                if norm(et) == norm(title) or norm(title) in norm(et):
                    aid = e.findtext("a:id", default="", namespaces=ns)
                    cand("1-preprint", "arXiv", aid, "preprint", aid.rsplit("/", 1)[-1], "arXiv version may differ from the published paper")
                    n += 1
        log("1-preprint", "arXiv API", u, st, n)

    oa = None
    if doi:
        u = f"https://api.openalex.org/works/doi:{urllib.parse.quote(doi)}"
        st, oa = jget(u)
    elif title:
        u = "https://api.openalex.org/works?per-page=3&search=" + urllib.parse.quote(title)
        st, d = jget(u)
        oa = None
        if d:
            for w in d.get("results", []):
                if norm(w.get("title")) == norm(title):
                    oa = w
                    break
    if oa:
        n = 0
        for l in oa.get("locations", []):
            src = (l.get("source") or {}).get("display_name") or "unknown"
            typ = (l.get("source") or {}).get("type")
            url = l.get("pdf_url") or l.get("landing_page_url")
            step = "1-preprint" if typ == "repository" else "2-aggregator"
            cand(step, f"OpenAlex location: {src}", url, "pdf" if l.get("pdf_url") else "landing",
                 l.get("version"), f"is_oa={l.get('is_oa')}")
            n += 1
        out["abstract"] = abstract_from_inverted(oa.get("abstract_inverted_index"))
        out["citations"]["openalex_cited_by"] = oa.get("cited_by_count")
        out["citations"]["openalex_id"] = oa.get("id")
        out["notes"].append(f"OpenAlex open_access: {oa.get('open_access')}")
        log("1-preprint/2-aggregator/5-metadata", "OpenAlex", u, 200, n)
    else:
        log("1-preprint/2-aggregator", "OpenAlex", u if (doi or title) else "", 0)

    if doi:
        u = f"https://api.semanticscholar.org/graph/v1/paper/DOI:{urllib.parse.quote(doi)}?fields=title,openAccessPdf,externalIds,abstract,citationCount"
        st, d = jget(u)
        log("1-preprint/2-aggregator", "Semantic Scholar", u, st)
        if d:
            p = (d.get("openAccessPdf") or {}).get("url")
            if p:
                cand("2-aggregator", "Semantic Scholar openAccessPdf", p, "pdf")
            ax = (d.get("externalIds") or {}).get("ArXiv")
            if ax:
                cand("1-preprint", "Semantic Scholar -> arXiv", f"https://arxiv.org/abs/{ax}", "preprint")
            out["abstract"] = out["abstract"] or d.get("abstract")
            out["citations"]["s2_citation_count"] = d.get("citationCount")

        # Step 2: Unpaywall.
        u = f"https://api.unpaywall.org/v2/{urllib.parse.quote(doi)}?email={UNPAYWALL_EMAIL}"
        st, d = jget(u)
        n = 0
        if d:
            for l in d.get("oa_locations", []) or []:
                cand("2-aggregator", f"Unpaywall ({l.get('host_type')})", l.get("url_for_pdf") or l.get("url"),
                     "pdf" if l.get("url_for_pdf") else "landing", l.get("version"), l.get("license"))
                n += 1
        log("2-aggregator", "Unpaywall", u.replace(UNPAYWALL_EMAIL, "<generic>"), st, n)

        # Step 5: citations (OpenCitations) -- counts only.
        u = f"https://api.opencitations.net/index/v2/citation-count/doi:{urllib.parse.quote(doi)}"
        st, d = jget(u)
        if d and isinstance(d, list) and d:
            out["citations"]["opencitations_count"] = d[0].get("count")
        log("5-metadata", "OpenCitations", u, st)

    # Step 1b: dblp electronic editions (often author or open proceedings copies).
    if title:
        u = "https://dblp.org/search/publ/api?format=json&h=5&q=" + urllib.parse.quote(title)
        st, d = jget(u)
        if st == 202:
            time.sleep(3)
            st, d = jget(u)
        n = 0
        if d:
            for h in ((d.get("result") or {}).get("hits") or {}).get("hit", []) or []:
                info = h.get("info", {})
                if norm(info.get("title", "").rstrip(".")) == norm(title):
                    ee = info.get("ee")
                    for e in (ee if isinstance(ee, list) else [ee]):
                        if e:
                            cand("1-preprint/2-aggregator", "dblp ee", e, "landing")
                            n += 1
        log("1-preprint", "dblp", u, st, n)

    # Step 3 helper: Wayback availability of an author-homepage copy is left to the agent (needs a URL).

    # Step 4: related patents and applications (same system, often same figures), Google Patents.
    if patents and title:
        words = " ".join(w for w in norm(title).split() if len(w) > 3)[:120]
        q = urllib.parse.quote(f"q=({words})&num=10")
        u = f"https://patents.google.com/xhr/query?url={q}&exp="
        st, d = jget(u)
        n = 0
        if d:
            for cl in (d.get("results") or {}).get("cluster", []):
                for r in cl.get("result", []):
                    p = r.get("patent") or {}
                    out["related_patents"].append({
                        "id": r.get("id"), "title": re.sub(r"\s+", " ", p.get("title", "")).strip(),
                        "assignee": p.get("assignee"), "priority_date": p.get("priority_date"),
                        "url": f"https://patents.google.com/{r.get('id')}"})
                    n += 1
        log("4-patents", "Google Patents", u, st, n)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--doi")
    ap.add_argument("--title")
    ap.add_argument("--patents", action="store_true")
    a = ap.parse_args()
    if not (a.doi or a.title):
        ap.error("give --doi or --title")
    json.dump(run(a.doi, a.title, a.patents), sys.stdout, indent=1, ensure_ascii=False)
    print()


if __name__ == "__main__":
    main()
