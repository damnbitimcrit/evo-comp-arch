#!/usr/bin/env python3
"""F1 run 2: scripted, logged retrieval for the pre-registered gap search.

Usage:
  python3 -I evidence/prior-art/tools/f1_run2_retrieve.py retrieve   # keyword modality, all databases
  python3 -I evidence/prior-art/tools/f1_run2_retrieve.py snowball SEEDS.json   # citation modality (OpenAlex)
  python3 -I evidence/prior-art/tools/f1_run2_retrieve.py tag        # re-tag and re-select from saved records

Reads the frozen spec evidence/prior-art/f1-run2-spec.json. Writes under evidence/prior-art/raw/f1-run2/:
  requests.jsonl   every request: database, family, split, URL or body, HTTP status, total hits, time (UTC)
  records.jsonl    every retrieved item, trimmed to the fields screening uses, with its database and family
  candidates.jsonl deduplicated items with deterministic block tags and the selection flag
  snowball-*.jsonl citation-modality equivalents

Anyone can re-run it from a clean checkout. Indexes change, so a re-run can return different items;
the request log shows what was returned on the day. Metadata only: no PDF is downloaded and nothing
fetched is executed. Standard library only; uses the environment's HTTPS proxy and CA bundle.
Lens: the proxy injects the owner's token; this script never reads or prints it. It stops at the
spec's request cap and honours the per-minute limit.
"""
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = json.loads((ROOT / "f1-run2-spec.json").read_text(encoding="utf-8"))
OUT = ROOT / "raw" / "f1-run2"
UA = "sq0-prior-art-f1-run2/0 (research; no personal contact)"
CTX = ssl.create_default_context()
LENS_CAP = SPEC["databases"]["lens_patent"]["request_cap"]
_lens_used = 0  # set in retrieve() from requests already spent this run (attempt logs and probes)


def lens_already_spent():
    """Lens requests already spent in this run before the current attempt: the stopped attempts'
    request logs and the logged probes all count against the pre-registered cap."""
    n = 0
    for f in list(OUT.glob("attempt*-requests.jsonl")) + [OUT / "lens-probes.jsonl"]:
        if f.exists():
            n += sum(1 for l in f.open(encoding="utf-8") if '"lens_patent"' in l and '"skipped' not in l)
    return n


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


REQ_LOG = "requests.jsonl"  # snowball runs log to their own file (set in __main__)


def log_request(rec):
    with (OUT / REQ_LOG).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def http(url, data=None, headers=None, timeout=60, tries=4):
    h = {"User-Agent": UA, "Accept": "application/json"}
    h.update(headers or {})
    last = (0, b"", {})
    for i in range(tries):
        req = urllib.request.Request(url, data=data, headers=h, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            last = (e.code, e.read() if hasattr(e, "read") else b"", dict(e.headers or {}))
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(5 * (2 ** i))
                continue
            return last
        except Exception as e:  # network errors are logged, not raised
            last = (0, str(e).encode(), {})
            time.sleep(3 * (2 ** i))
    return last


# ---------- vocabulary ----------

def terms(group):
    b = SPEC["blocks"]
    cg = SPEC["composite_groups"]
    if group in b:
        return b[group]["terms"]
    g = cg[group]
    if isinstance(g, list):
        return [t for k in g for t in b[k]["terms"]]
    return g["terms"]


def halves(lst):
    m = (len(lst) + 1) // 2
    return [lst[:m], lst[m:]]


def family_splits(fam, max_terms=None):
    """Yield (split_label, [term lists per group]). Splits A and B into halves when the
    expression would be long (the spec's split rule)."""
    groups = SPEC["families"][fam]["all_of"]
    lists = [terms(g) for g in groups]
    total = sum(len(x) for x in lists)
    if max_terms is None or total <= max_terms:
        yield "whole", lists
        return
    idx_split = [i for i, g in enumerate(groups) if g in ("A", "B", "AG", "BG")]
    combos = [([], "")]
    for i, lst in enumerate(lists):
        parts = halves(lst) if i in idx_split else [lst]
        new = []
        for c, lab in combos:
            for j, p in enumerate(parts):
                new.append((c + [p], lab + (f"{groups[i]}{j+1}" if len(parts) > 1 else "")))
        combos = new
    for c, lab in combos:
        yield lab or "whole", c


def q_phrase(t):
    return f'"{t}"' if (" " in t or "-" in t or "/" in t or "," in t) else t


# ---------- databases ----------

def openalex(fam, split, lists):
    expr = " AND ".join("(" + " OR ".join(q_phrase(t) for t in lst) + ")" for lst in lists)
    out = []
    for page in (1, 2):
        url = ("https://api.openalex.org/works?" + urllib.parse.urlencode({
            "filter": f"title_and_abstract.search:{expr}", "per_page": 50, "page": page,
            "select": "id,doi,display_name,publication_year,primary_location,type,abstract_inverted_index,cited_by_count,language"}))
        st, body, _ = http(url)
        total = None
        items = []
        if st == 200:
            d = json.loads(body)
            total = d.get("meta", {}).get("count")
            for w in d.get("results", []):
                items.append({"id": w.get("id"), "doi": w.get("doi"), "title": w.get("display_name"),
                              "year": w.get("publication_year"), "type": w.get("type"), "lang": w.get("language"),
                              "venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name"),
                              "abstract": inv_to_text(w.get("abstract_inverted_index")), "cited_by": w.get("cited_by_count")})
        log_request({"db": "openalex", "family": fam, "split": split, "page": page, "url": url, "status": st,
                     "total": total, "returned": len(items), "at": now()})
        out += items
        if st != 200 or total is None or total <= 50 * page:
            break
        time.sleep(0.5)
    return out


def inv_to_text(inv):
    if not inv:
        return None
    pos = []
    for w, ps in inv.items():
        for p in ps:
            pos.append((p, w))
    return " ".join(w for _, w in sorted(pos))


def arxiv(fam, split, lists):
    def term(t):
        t2 = t.replace('"', "")
        return f'abs:"{t2}"' if " " in t2 or "-" in t2 else f"abs:{t2}"
    expr = " AND ".join("(" + " OR ".join(term(t) for t in lst) + ")" for lst in lists)
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
        {"search_query": expr, "start": 0, "max_results": 50, "sortBy": "relevance"})
    st, body, _ = http(url, headers={"Accept": "application/atom+xml"}, tries=1)
    items, total = [], None
    if st == 200:
        ns = {"a": "http://www.w3.org/2005/Atom", "o": "http://a9.com/-/spec/opensearch/1.1/"}
        root = ET.fromstring(body)
        tr = root.find("o:totalResults", ns)
        total = int(tr.text) if tr is not None else None
        for e in root.findall("a:entry", ns):
            items.append({"id": (e.findtext("a:id", default="", namespaces=ns) or "").strip(), "doi": None,
                          "title": " ".join((e.findtext("a:title", default="", namespaces=ns) or "").split()),
                          "year": (e.findtext("a:published", default="", namespaces=ns) or "")[:4],
                          "type": "preprint", "venue": "arXiv",
                          "abstract": " ".join((e.findtext("a:summary", default="", namespaces=ns) or "").split())})
    entry = {"db": "arxiv", "family": fam, "split": split, "url": url, "status": st, "total": total,
             "returned": len(items), "at": now()}
    if st != 200:
        entry["error"] = body[:300].decode("utf-8", "replace") if isinstance(body, bytes) else str(body)[:300]
    log_request(entry)
    time.sleep(3.5)  # arXiv API etiquette
    arxiv.last_status = st
    return items


def crossref(fam):
    phrase = SPEC["families"][fam]["what"].split(":", 1)[-1]
    phrase = re.sub(r"\b(and|or)\b|[()]", " ", phrase)
    words = []
    for g in SPEC["families"][fam]["all_of"]:
        words.append(terms(g)[0])
    q = " ".join(words)
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(
        {"query.bibliographic": q, "rows": 50, "select": "DOI,title,issued,type,container-title,abstract"})
    st, body, _ = http(url)
    items, total = [], None
    if st == 200:
        d = json.loads(body)["message"]
        total = d.get("total-results")
        for w in d.get("items", []):
            items.append({"id": "doi:" + w.get("DOI", ""), "doi": "https://doi.org/" + w.get("DOI", ""),
                          "title": " ".join(w.get("title") or []),
                          "year": ((w.get("issued") or {}).get("date-parts") or [[None]])[0][0],
                          "type": w.get("type"), "venue": " ".join(w.get("container-title") or []),
                          "abstract": re.sub(r"<[^>]+>", " ", w.get("abstract") or "") or None})
    log_request({"db": "crossref", "family": fam, "split": "phrase", "url": url, "status": st, "total": total,
                 "returned": len(items), "at": now()})
    return items


def s2(fam, split, lists):
    def t(x):
        return f'"{x}"' if " " in x or "-" in x else x
    expr = " + ".join("(" + " | ".join(t(x) for x in lst) + ")" for lst in lists)
    url = "https://api.semanticscholar.org/graph/v1/paper/search/bulk?" + urllib.parse.urlencode(
        {"query": expr, "fields": "title,year,abstract,externalIds,venue,citationCount", "limit": 100})
    st, body, _ = http(url, tries=3)
    items, total = [], None
    if st == 200:
        d = json.loads(body)
        total = d.get("total")
        for w in (d.get("data") or [])[:100]:
            ids = w.get("externalIds") or {}
            items.append({"id": "s2:" + (w.get("paperId") or ""),
                          "doi": ("https://doi.org/" + ids["DOI"]) if ids.get("DOI") else None,
                          "title": w.get("title"), "year": w.get("year"), "type": None, "venue": w.get("venue"),
                          "abstract": w.get("abstract"), "cited_by": w.get("citationCount")})
    log_request({"db": "semanticscholar", "family": fam, "split": split, "url": url, "status": st, "total": total,
                 "returned": len(items), "at": now()})
    time.sleep(2)
    return items


def lens(fam, split, lists):
    global _lens_used
    if _lens_used >= LENS_CAP:
        log_request({"db": "lens_patent", "family": fam, "split": split, "status": "skipped: request cap reached",
                     "at": now()})
        return [], "skipped"
    def t(x):
        x = x.replace('"', "")
        return f'"{x}"' if " " in x or "-" in x or "/" in x else x
    expr = " AND ".join("(" + " OR ".join(t(x) for x in lst) + ")" for lst in lists)
    body = {"query": {"query_string": {"query": expr, "fields": ["title", "abstract", "claim"]}}, "size": 50,
            "include": ["lens_id", "biblio.invention_title", "abstract", "biblio.publication_reference",
                        "date_published", "biblio.parties.applicants"]}
    # Deviation 2: "families.simple_family.id" was rejected by Lens ("Unrecognized fields"), HTTP 400.
    st, raw, hdr = http("https://api.lens.org/patent/search", data=json.dumps(body).encode(),
                        headers={"Content-Type": "application/json"}, tries=2)
    _lens_used += 1
    items, total = [], None
    if st == 200:
        d = json.loads(raw)
        total = d.get("total")
        for w in d.get("data", []):
            pr = (w.get("biblio") or {}).get("publication_reference") or {}
            title = " ".join(x.get("text", "") for x in (w.get("biblio") or {}).get("invention_title", [])[:1])
            ab = " ".join(x.get("text", "") for x in (w.get("abstract") or [])[:1])
            apps = [(a.get("extracted_name") or {}).get("value") for a in
                    ((w.get("biblio") or {}).get("parties") or {}).get("applicants", [])]
            items.append({"id": "lens:" + w.get("lens_id", ""), "doi": None, "title": title,
                          "year": (w.get("date_published") or "")[:4], "type": "patent",
                          "venue": f"{pr.get('jurisdiction','')}{pr.get('doc_number','')}{pr.get('kind','')}",
                          "applicants": [a for a in apps if a], "abstract": ab or None})
    rem = {k: v for k, v in hdr.items() if k.lower().startswith("x-rate-limit")}
    entry = {"db": "lens_patent", "family": fam, "split": split, "body": body, "status": st, "total": total,
             "returned": len(items), "rate_headers": rem, "at": now()}
    if st != 200:
        entry["error"] = raw[:400].decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)[:400]
    log_request(entry)
    time.sleep(7)  # 10 requests per minute
    return items, st


# ---------- tagging and selection ----------

def block_regexes():
    rx = {}
    extra = SPEC.get("screen_regex_extra", {})
    for k, b in SPEC["blocks"].items():
        pats = []
        for t in b["terms"]:
            p = re.escape(t.lower()).replace(r"\ ", r"[\s-]+").replace(r"\-", r"[\s-]?")
            if len(t) <= 4 and t.isupper():
                pats.append(r"\b" + re.escape(t) + r"\b")   # acronyms: case-sensitive, word-bounded
            else:
                pats.append(r"(?i)\b" + p)
        for e in extra.get(k, []):
            pats.append(r"(?i)\b" + re.escape(e))
        rx[k] = [re.compile(p) for p in pats]
    return rx


RX = block_regexes()


def tag(text):
    if not text:
        return []
    return sorted(k for k, ps in RX.items() if any(p.search(text) for p in ps))


def selected(tags, has_abstract, fam_groups):
    s = set(tags)
    if has_abstract:
        return len(s) >= 3 and (("A" in s or "H" in s) or {"G", "B", "C"} <= s)
    return len(s) >= 2


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def dedupe_and_tag(rec_path, out_path):
    seen = {}
    for line in rec_path.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        key = (r.get("doi") or "").lower().replace("https://doi.org/", "") or norm_title(r.get("title"))
        if not key:
            continue
        cur = seen.get(key)
        if cur is None:
            cur = dict(r, found_by=[], families=[])
            seen[key] = cur
        cur["found_by"] = sorted(set(cur["found_by"]) | {r["db"]})
        cur["families"] = sorted(set(cur["families"]) | {r["family"]})
        if not cur.get("abstract") and r.get("abstract"):
            cur["abstract"] = r["abstract"]
    n_sel = 0
    with out_path.open("w", encoding="utf-8") as fh:
        for key, r in seen.items():
            text = " ".join(x for x in [r.get("title"), r.get("abstract")] if x)
            r["tags"] = tag(text)
            r["selected"] = selected(r["tags"], bool(r.get("abstract")), None)
            r["key"] = key
            n_sel += r["selected"]
            r.pop("db", None); r.pop("family", None)
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(seen), n_sel


# ---------- modes ----------

def retrieve():
    global _lens_used
    OUT.mkdir(parents=True, exist_ok=True)
    _lens_used = lens_already_spent()
    print(f"lens requests already spent this run: {_lens_used} of {LENS_CAP}", flush=True)
    recs = (OUT / "records.jsonl").open("a", encoding="utf-8")
    # Deviation 1 (f1-run2-protocol.md section 9): OpenAlex stops queries that run longer than 9 s,
    # so the spec's split rule (halve blocks A and B) is applied to OpenAlex above 45 terms.
    # arXiv and Semantic Scholar take the whole expression.
    for fam in SPEC["families"]:
        # Deviation 3: arXiv answered "Rate exceeded" (429) to every request in attempts 2 and 3, so it is
        # taken out of this loop and run afterwards as its own spaced pass (mode "arxiv").
        for db, fn, cap in (("openalex", openalex, 45), ("semanticscholar", s2, 70)):
            for split, lists in family_splits(fam, max_terms=cap):
                for it in fn(fam, split, lists):
                    recs.write(json.dumps(dict(it, db=db, family=fam, split=split), ensure_ascii=False) + "\n")
                if db == "openalex":
                    time.sleep(1.5)
            # Deviation 2: arXiv answered 429 to the whole 59-term F-1 expression after retries. When the
            # whole expression fails, the spec's split rule (halve A and B) is applied, as for OpenAlex.
            if db == "arxiv" and getattr(arxiv, "last_status", 200) != 200:
                for split, lists in family_splits(fam, max_terms=45):
                    if split == "whole":
                        break
                    for it in fn(fam, split, lists):
                        recs.write(json.dumps(dict(it, db=db, family=fam, split=split), ensure_ascii=False) + "\n")
        for it in crossref(fam):
            recs.write(json.dumps(dict(it, db="crossref", family=fam, split="phrase"), ensure_ascii=False) + "\n")
        # Lens: one request per family with the full expression (fewer requests); split only if Lens rejects it
        lists = [terms(g) for g in SPEC["families"][fam]["all_of"]]
        got, st = lens(fam, "whole", lists)
        if st not in (200, None) and not str(st).startswith("skipped"):
            # split only when Lens rejects the whole expression, not when it legitimately returns 0 hits
            for split, sl in family_splits(fam, max_terms=40):
                if split == "whole":
                    break
                g2, _ = lens(fam, split, sl)
                got += g2
        for it in got:
            recs.write(json.dumps(dict(it, db="lens_patent", family=fam, split="lens"), ensure_ascii=False) + "\n")
        recs.flush()
    recs.close()
    n, s = dedupe_and_tag(OUT / "records.jsonl", OUT / "candidates.jsonl")
    print(f"unique items {n}; selected for screening {s}; lens requests used {_lens_used}")


def snowball(seed_file):
    """Backward (referenced_works) and forward (cites:) neighbours of each seed, via OpenAlex."""
    seeds = json.loads(Path(seed_file).read_text(encoding="utf-8"))
    recs = (OUT / "snowball-records.jsonl").open("a", encoding="utf-8")
    sel = "id,doi,display_name,publication_year,primary_location,type,abstract_inverted_index,cited_by_count,referenced_works"
    for s in seeds:
        q = s.get("doi") or s.get("title")
        if s.get("doi"):
            url = "https://api.openalex.org/works/https://doi.org/" + urllib.parse.quote(s["doi"].replace("https://doi.org/", ""), safe="/")
        else:
            url = "https://api.openalex.org/works?" + urllib.parse.urlencode({"search": s["title"], "per_page": 1})
        st, body, _ = http(url)
        w = None
        if st == 200:
            d = json.loads(body)
            w = d["results"][0] if "results" in d and d["results"] else (d if "id" in d else None)
        log_request({"db": "openalex", "family": "snowball-seed", "seed": q, "url": url, "status": st,
                     "resolved": (w or {}).get("id"), "at": now()})
        if not w:
            continue
        wid = w["id"].rsplit("/", 1)[-1]
        refs = [r.rsplit("/", 1)[-1] for r in (w.get("referenced_works") or [])]
        batches = [refs[i:i + 50] for i in range(0, len(refs), 50)]
        jobs = [("backward", "filter=openalex:" + "|".join(b)) for b in batches]
        jobs += [("forward", f"filter=cites:{wid}&sort=cited_by_count:desc")]
        for direction, f in jobs:
            for page in (1, 2, 3, 4):
                url = f"https://api.openalex.org/works?{f}&per_page=50&page={page}&select=" + sel
                st, body, _ = http(url)
                total, n = None, 0
                if st == 200:
                    d = json.loads(body)
                    total = d.get("meta", {}).get("count")
                    for x in d.get("results", []):
                        n += 1
                        recs.write(json.dumps({
                            "id": x.get("id"), "doi": x.get("doi"), "title": x.get("display_name"),
                            "year": x.get("publication_year"), "type": x.get("type"),
                            "venue": ((x.get("primary_location") or {}).get("source") or {}).get("display_name"),
                            "abstract": inv_to_text(x.get("abstract_inverted_index")), "cited_by": x.get("cited_by_count"),
                            "db": "openalex-snowball", "family": f"{direction}:{s.get('label', q)}"}, ensure_ascii=False) + "\n")
                log_request({"db": "openalex", "family": f"snowball-{direction}", "seed": q, "page": page, "url": url,
                             "status": st, "total": total, "returned": n, "at": now()})
                if st != 200 or total is None or total <= 50 * page or direction == "backward":
                    break
                time.sleep(0.3)
    recs.close()
    n, s = dedupe_and_tag(OUT / "snowball-records.jsonl", OUT / "snowball-candidates.jsonl")
    print(f"snowball unique items {n}; selected {s}")


def arxiv_pass(spacing=20, wait_429=150, max_429=3):
    """Deviation 3: arXiv run on its own after the other databases, one request every `spacing` seconds.
    A 429 ("Rate exceeded") is a rate limit, not a length problem: wait and resend the same expression,
    up to `max_429` times. Only a non-429 failure of the whole expression triggers the spec's split rule."""
    recs = (OUT / "records.jsonl").open("a", encoding="utf-8")
    for fam in SPEC["families"]:
        lists = [terms(g) for g in SPEC["families"][fam]["all_of"]]
        items, n429 = [], 0
        while True:
            items = arxiv(fam, "whole", lists)
            st = getattr(arxiv, "last_status", 0)
            if st == 429 and n429 < max_429:
                n429 += 1
                time.sleep(wait_429)
                continue
            break
        if st not in (200, 429):
            for split, sl in family_splits(fam, max_terms=45):
                if split == "whole":
                    break
                time.sleep(spacing)
                items += arxiv(fam, split, sl)
        for it in items:
            recs.write(json.dumps(dict(it, db="arxiv", family=fam, split="whole" if st in (200, 429) else "split"),
                                  ensure_ascii=False) + "\n")
        recs.flush()
        time.sleep(spacing)
    # Semantic Scholar is best effort (429s logged). Families whose every S2 request failed get one more try here.
    done = set()
    for l in (OUT / "requests.jsonl").open(encoding="utf-8"):
        r = json.loads(l)
        if r.get("db") == "semanticscholar" and r.get("status") == 200:
            done.add(r["family"])
    for fam in SPEC["families"]:
        if fam in done:
            continue
        time.sleep(spacing)
        for split, lists in family_splits(fam, max_terms=70):
            for it in s2(fam, split + "-retry", lists):
                recs.write(json.dumps(dict(it, db="semanticscholar", family=fam, split=split + "-retry"),
                                      ensure_ascii=False) + "\n")
        recs.flush()
    recs.close()
    n, s_ = dedupe_and_tag(OUT / "records.jsonl", OUT / "candidates.jsonl")
    print(f"after arXiv pass and S2 retries: unique items {n}; selected for screening {s_}")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "retrieve":
        retrieve()
    elif mode == "arxiv":
        arxiv_pass()
    elif mode == "snowball":
        REQ_LOG = "snowball-requests.jsonl"
        snowball(sys.argv[2])
    elif mode == "tag":
        print(dedupe_and_tag(OUT / "records.jsonl", OUT / "candidates.jsonl"))
    else:
        print(__doc__)
        sys.exit(2)
