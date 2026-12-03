#!/usr/bin/env python3
"""Render evidence/prior-art/claims.jsonl as claims.md.

Usage: python3 -I evidence/prior-art/tools/render_claims.py [claims.jsonl] [claims.md]

Pure standard library. The JSONL is the source of truth; the Markdown is generated
and must not be edited by hand.
"""
import json
import os
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
REPO = HERE.parent.parent
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "claims.jsonl"
DST = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "claims.md"

VERDICTS = ["confirmed", "partly", "refuted", "unverifiable"]
PRIORITY_NAMES = {1: "F6 first hybrid", 2: "F2 rollback and output commit", 3: "F4 runtime patching",
                  4: "F3 fault attribution", 5: "F10 CVA6", 6: "F8 contract evolution", 7: "other"}


def esc(s):
    return (s or "").replace("|", "\\|").replace("\n", " ").strip()


def href(url):
    """Link target for a source. A URL without a scheme is a path from the repository root,
    so it is linked relative to evidence/prior-art/, where claims.md lives."""
    return url if SCHEME.match(url) else Path(os.path.relpath(REPO / url, HERE)).as_posix()


def short(s, n=160):
    s = esc(s)
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def main():
    recs = [json.loads(l) for l in SRC.read_text(encoding="utf-8").splitlines() if l.strip()]
    ids = [r["id"] for r in recs]
    dup = [i for i, c in Counter(ids).items() if c > 1]
    if dup:
        sys.exit(f"duplicate ids: {dup}")
    for r in recs:
        if r["verdict"] not in VERDICTS:
            sys.exit(f"{r['id']}: bad verdict {r['verdict']}")
        if r["verdict"] == "confirmed" and not any(s.get("opened") and s.get("primary") for s in r["sources"]):
            sys.exit(f"{r['id']}: 'confirmed' without an opened primary source")
        for s in r["sources"]:
            if not s.get("accessed"):
                sys.exit(f"{r['id']}: source without access date: {s.get('url')}")

    out = []
    w = out.append
    w("# Claims ledger\n")
    w("Generated from `claims.jsonl` by `tools/render_claims.py`. Do not edit by hand.\n")
    w("Verdicts: **confirmed** (an opened primary source supports the claim as stated), **partly** "
      "(supported in part or needs a correction), **refuted** (an opened primary source contradicts it), "
      "**unverifiable** (no primary source could be opened, or the claim is a novelty claim for which "
      "no counter-evidence was found; such records say *No evidence found* and are not evidence of absence).\n")
    c = Counter(r["verdict"] for r in recs)
    w(f"**{len(recs)} records.** " + ", ".join(f"{v}: {c.get(v, 0)}" for v in VERDICTS) + ".\n")
    ct = Counter(r["claim_type"] for r in recs)
    w("By type: " + ", ".join(f"{k}: {v}" for k, v in sorted(ct.items())) + ".\n")
    disputed = [r for r in recs if (r.get("verification") or {}).get("status") == "disputed-adjudicated"]
    revised = [r for r in recs if (r.get("verification") or {}).get("status") == "revised"]
    w(f"Second-agent re-check: {sum(1 for r in recs if (r.get('verification') or {}).get('status') in ('agreed', 'revised', 'disputed', 'disputed-adjudicated'))} "
      f"records re-checked by a second agent; {len(revised)} verdicts revised by it; {len(disputed)} disagreements adjudicated "
      "by the workstream (reason in the record).\n")
    w("**Independence is not established** (D-ref-impl-01): the researcher, the re-checker and the adjudicator are agents of the same "
      "model family, using the same tools and search engines, and some re-checkers ran with an exhausted web-search budget. "
      "A re-check lowers the risk of a misread quote or a wrong pin; it does not protect against a shared blind spot. "
      "'Agreed' means a second same-family agent reached the same verdict, nothing more.\n")

    w("\n## Summary by priority\n")
    w("| Priority | Records | confirmed | partly | refuted | unverifiable |")
    w("|---|---|---|---|---|---|")
    for p in sorted(PRIORITY_NAMES):
        rs = [r for r in recs if r.get("priority", 7) == p]
        if not rs:
            continue
        cc = Counter(r["verdict"] for r in rs)
        w(f"| {p}. {PRIORITY_NAMES[p]} | {len(rs)} | " + " | ".join(str(cc.get(v, 0)) for v in VERDICTS) + " |")

    groups = OrderedDict()
    for r in sorted(recs, key=lambda r: (r.get("priority", 7), r.get("cluster", ""), r["id"])):
        groups.setdefault((r.get("priority", 7), r.get("cluster", "?")), []).append(r)

    w("\n## Index\n")
    w("| ID | Doc section | Claim | Verdict | Class |")
    w("|---|---|---|---|---|")
    for (_, _), rs in groups.items():
        for r in rs:
            w(f"| [{r['id']}](#{r['id'].lower()}) | {short(r['doc_section'], 60)} | {short(r['claim'], 110)} | "
              f"**{r['verdict']}** | {esc(r['evidence_class'])} |")

    w("\n## Records\n")
    for (p, cl), rs in groups.items():
        w(f"\n### Cluster {cl} (priority {p}: {PRIORITY_NAMES.get(p, '')})\n")
        for r in rs:
            w(f"\n#### {r['id']}\n")
            w(f"- **Claim** ({r['claim_type']}; doc tier: {r.get('doc_tier', 'n/a')}): {esc(r['claim'])}")
            w(f"- **Doc section:** {esc(r['doc_section'])}")
            w(f"- **Verdict:** **{r['verdict']}** {esc(r['evidence_class'])}")
            v = r.get("verification") or {}
            if v.get("status") and v["status"] != "none":
                w(f"- **Independent check:** {v['status']}" + (f": {esc(v.get('note'))}" if v.get("note") else ""))
            w(f"- **Quote or location:** {esc(r['quote_or_location'])}")
            w(f"- **Notes:** {esc(r['notes'])}")
            if r.get("proposed_doc_edit"):
                w(f"- **Proposed doc edit:** {esc(r['proposed_doc_edit'])}")
            w("- **Sources:**")
            for s in r["sources"]:
                flag = "opened" if s.get("opened") else "not opened"
                kind = "primary" if s.get("primary") else "secondary/lead"
                note = f"; {esc(s['access_note'])}" if s.get("access_note") else ""
                w(f"  - [{esc(s.get('title') or s['url'])}]({href(s['url'])}) · {esc(s.get('version'))} · accessed {s['accessed']} · {flag}, {kind}{note}")
    DST.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote {DST} ({len(recs)} records)")


if __name__ == "__main__":
    main()
