#!/usr/bin/env python3
"""Assemble evidence/prior-art/claims.jsonl from the raw research outputs.

Usage: python3 -I evidence/prior-art/tools/assemble.py

Inputs (all committed, under evidence/prior-art/raw/):
  ledger-*.json      lists of {cluster, research: {records, ...}, verify: {checks, ...} | null}
  adjudications.json the workstream's rulings on verifier disagreements, by record id:
                     {"<id>": {"verdict": ..., "reason": ..., "add_sources": [...], "notes_append": ...}}
Rules applied, in order:
  1. Each research record is taken as written.
  2. If an independent verifier agrees, verification.status = "agreed".
  3. If it disagrees and its revised verdict is more conservative (confirmed > partly > unverifiable,
     or anything -> refuted when it re-opened a source), the revised verdict is applied:
     verification.status = "revised".
  4. If it disagrees in the less conservative direction, the original stands, unless adjudicated:
     verification.status = "disputed".
  5. Access recovery (raw/recovery-*.json, the open-access waterfall): a record update is applied
     when the recovery reached an opened primary source (best_source.opened and .primary); the
     source is added with its waterfall step in access_note, and verification.recovery records it.
     Updates that would raise a verdict to 'confirmed' need that opened primary source too.
  6. An entry in adjudications.json overrides 2-5: verification.status = "disputed-adjudicated".
  7. 'confirmed' with no opened primary source is downgraded to 'unverifiable' (rule from the workstream
     prompt: only primary sources opened count as confirmation).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw"
OUT = ROOT / "claims.jsonl"

PRIORITY = {"F6": 1, "F5": 1, "F2a": 2, "F2b": 2, "F4": 3, "F3": 4, "F10": 5, "F8": 6}
RANK = {"confirmed": 3, "partly": 2, "unverifiable": 1, "refuted": 0}


def conservative(orig, rev, reopened, claim_type="factual"):
    """True if the verifier's revision is the stricter outcome and may be applied automatically.
    For novelty claims, finding prior art (partly/refuted) is stricter than 'no evidence found'
    (unverifiable), so the order is reversed for those transitions."""
    if rev == orig:
        return True
    if claim_type == "novelty" and orig == "unverifiable" and rev in ("partly", "refuted"):
        return True
    if rev == "refuted":
        return bool(reopened)
    if orig == "refuted":
        return False
    return RANK[rev] < RANK[orig]


def main():
    adjud = {}
    if (RAW / "adjudications.json").exists():
        adjud = json.loads((RAW / "adjudications.json").read_text(encoding="utf-8"))
    recov = {}
    for f in sorted(RAW.glob("recovery-out-*.json")):
        for blk in json.loads(f.read_text(encoding="utf-8")):
            for it in (blk or {}).get("items", []):
                for u in it.get("record_updates", []):
                    if u.get("new_verdict") in (None, "unchanged"):
                        continue
                    bs = it.get("best_source") or {}
                    recov.setdefault(u["id"], []).append({"file": f.name, "ref": it.get("ref"), "new_verdict": u["new_verdict"],
                                                          "reason": u.get("reason", ""), "source": bs,
                                                          "ok": bool(it.get("recovered") and bs.get("opened") and bs.get("primary"))})
    recs, seen = [], {}
    for f in sorted(RAW.glob("ledger-*.json")):
        for item in json.loads(f.read_text(encoding="utf-8")):
            if not item:
                continue
            cl = item["cluster"]
            checks = {c["id"]: c for c in ((item.get("verify") or {}).get("checks") or [])}
            for r in item["research"]["records"]:
                r = dict(r)
                r["schema"] = "prior-art-claims/0"
                r["cluster"] = cl
                r["priority"] = PRIORITY.get(cl, 7)
                r["raw_file"] = f"raw/{f.name}"
                ver = {"status": "none"}
                c = checks.get(r["id"])
                if c:
                    reopened = c.get("sources_reopened") or []
                    if c.get("agrees"):
                        ver = {"status": "agreed", "note": c.get("reason", "")}
                    elif conservative(r["verdict"], c["revised_verdict"], reopened, r.get("claim_type", "factual")):
                        ver = {"status": "revised", "from": r["verdict"], "note": c.get("reason", "")}
                        r["verdict"] = c["revised_verdict"]
                        r["sources"] = r["sources"] + [dict(s, access_note=(s.get("access_note") or "") + " [added by verifier]") for s in reopened]
                    else:
                        ver = {"status": "disputed", "verifier_verdict": c["revised_verdict"], "note": c.get("reason", "")}
                    if c.get("missed_prior_art"):
                        ver["missed_prior_art"] = c["missed_prior_art"]
                for u in recov.get(r["id"], []):
                    if not u["ok"]:
                        ver.setdefault("recovery_not_applied", []).append({"ref": u["ref"], "proposed": u["new_verdict"], "reason": u["reason"]})
                        continue
                    ver.setdefault("recovery", []).append({"ref": u["ref"], "from": r["verdict"], "to": u["new_verdict"], "reason": u["reason"], "file": u["file"]})
                    r["verdict"] = u["new_verdict"]
                    src = dict(u["source"]); src["access_note"] = (src.get("access_note") or "") + " [open-access waterfall recovery]"
                    r["sources"] = r["sources"] + [src]
                    if ver.get("status") == "none":
                        ver["status"] = "recovered"
                a = adjud.get(r["id"])
                if a:
                    ver = dict(ver, status="disputed-adjudicated", ruling=a["reason"], before=r["verdict"])
                    r["verdict"] = a["verdict"]
                    r["sources"] = r["sources"] + a.get("add_sources", [])
                    if a.get("notes_append"):
                        r["notes"] = (r.get("notes") or "") + " | Adjudication: " + a["notes_append"]
                    if a.get("proposed_doc_edit"):
                        r["proposed_doc_edit"] = a["proposed_doc_edit"]
                if r["verdict"] == "confirmed" and not any(s.get("opened") and s.get("primary") for s in r["sources"]):
                    r["verdict"] = "unverifiable"
                    r["notes"] = (r.get("notes") or "") + " | Downgraded by assemble.py: no opened primary source recorded."
                r["verification"] = ver
                if r["id"] in seen:
                    r["id"] = f"{r['id']}~{cl}"
                seen[r["id"]] = True
                recs.append(r)
    with OUT.open("w", encoding="utf-8") as fh:
        for r in recs:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"wrote {OUT} ({len(recs)} records)")


if __name__ == "__main__":
    sys.exit(main())
