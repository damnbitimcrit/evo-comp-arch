"""Trust revision over provenance: the re-verify set and a belief update when a judge is found defective.

    python3 -I architecture/governance/trust/revise.py LEDGER.json [--json OUT]

Q3 of the recursive-evolution workstream: "How should trust be revised when a verifier is
found defective after it has approved changes?" This tool answers two parts of it for a
recorded history of approvals.

1. **Which approvals must be re-verified** (set computation, no probabilities):
   - *direct*: every `pass` by a defective judge version, dated on or after the defect's
     `since` (when known), whose recorded `scope` overlaps the defect's fault classes. An
     approval with no recorded scope is included: it cannot be shown to be outside the defect.
   - *admitted*: a judge that was admitted into use on the strength of a suspect approval is
     itself suspect, and so are all its passes (transitively). This is the REVISE rule of
     `authority-model.md` §6, which the `direct-revision` mutant there drops.
   - *derived*: an artifact derived from a suspect artifact has suspect inputs, whatever
     its own approvals say.
2. **How much belief should move** (Bayes, per artifact): P(bad | the verdicts it received),
   before and after the defect is known. Verdicts from judges that the self-approval graph
   calls independent in the relevant class multiply as evidence; verdicts from judges that
   share a common cause count once, as the weakest of the group. That is the point of
   measuring independence: it decides whether two approvals are worth more than one.

Ledger format (all ids are strings):
  judges:      [{id, as_artifact, admitted_by: [approval ids], miss: {a, b}, false_alarm}]
               miss is a Beta prior on P(pass | bad) for an intact judge; default a=1, b=4
               (mean 0.2). as_artifact names the artifact record of the judge itself (a
               verifier is also an artifact that was approved), when it has one.
  artifacts:   [{id, prior_bad, derived_from: [artifact ids]}]   prior_bad defaults to 0.3
  approvals:   [{id, artifact, judge, date, scope: [classes], outcome: pass|fail, evidence}]
  defects:     [{id, judge, classes: [..], since: date|null, found: date, miss_after, evidence}]
  common_cause:[{judges: [ids], classes: [..], evidence}]   groups that are NOT independent
Dates are ISO strings compared lexically. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import math
import sys

DEFAULT_PRIOR_BAD = 0.3
DEFAULT_MISS = {"a": 1.0, "b": 4.0}
DEFAULT_FALSE_ALARM = 0.05


def load(path):
    with open(path, encoding="utf-8") as fh:
        L = json.load(fh)
    for k in ("judges", "artifacts", "approvals", "defects"):
        L.setdefault(k, [])
    L.setdefault("common_cause", [])
    ids = {}
    for kind in ("judges", "artifacts", "approvals", "defects"):
        for x in L[kind]:
            if x["id"] in ids:
                raise SystemExit(f"duplicate id {x['id']} ({kind} and {ids[x['id']]})")
            ids[x["id"]] = kind
    for a in L["approvals"]:
        if ids.get(a["artifact"]) != "artifacts" or ids.get(a["judge"]) != "judges":
            raise SystemExit(f"approval {a['id']} names an unknown artifact or judge")
        if a["outcome"] not in ("pass", "fail"):
            raise SystemExit(f"approval {a['id']}: outcome must be pass or fail")
    for d in L["defects"]:
        if ids.get(d["judge"]) != "judges":
            raise SystemExit(f"defect {d['id']} names unknown judge {d['judge']}")
    return L


def reverify_set(L):
    """Return {approval id: reason} and {artifact id: reason} for the re-verify set."""
    judges = {j["id"]: j for j in L["judges"]}
    approvals = {a["id"]: a for a in L["approvals"]}
    by_judge = {}
    for a in L["approvals"]:
        by_judge.setdefault(a["judge"], []).append(a)
    suspect_approval, suspect_judge = {}, {}
    for d in L["defects"]:
        suspect_judge.setdefault(d["judge"], f"defect {d['id']}")
        for a in by_judge.get(d["judge"], []):
            if a["outcome"] != "pass":
                continue
            if d.get("since") and a.get("date", "") < d["since"]:
                continue
            scope = a.get("scope") or []
            if scope and not set(scope) & set(d["classes"]):
                continue
            suspect_approval.setdefault(a["id"], f"direct: passed by {d['judge']} (defect {d['id']}"
                                        + ("" if scope else "; no scope recorded") + ")")
    changed = True
    while changed:                                  # admitted judges, transitively
        changed = False
        for jid, j in judges.items():
            if jid in suspect_judge:
                continue
            via = [x for x in j.get("admitted_by", []) if x in suspect_approval]
            if via:
                suspect_judge[jid] = f"admitted on suspect approval {via[0]}"
                for a in by_judge.get(jid, []):
                    if a["outcome"] == "pass" and a["id"] not in suspect_approval:
                        suspect_approval[a["id"]] = f"admitted: passed by {jid}, which was admitted on {via[0]}"
                changed = True
    suspect_artifact = {}
    for aid, why in suspect_approval.items():
        suspect_artifact.setdefault(approvals[aid]["artifact"], f"approval {aid}")
    arts = {x["id"]: x for x in L["artifacts"]}
    changed = True
    while changed:                                  # derived artifacts, transitively
        changed = False
        for xid, x in arts.items():
            if xid in suspect_artifact:
                continue
            src = [s for s in x.get("derived_from", []) if s in suspect_artifact]
            if src:
                suspect_artifact[xid] = f"derived from suspect {src[0]}"
                changed = True
    return suspect_approval, suspect_judge, suspect_artifact


def miss_mean(j):
    m = j.get("miss", DEFAULT_MISS)
    return m["a"] / (m["a"] + m["b"])


def posterior_bad(prior, verdicts, judges, groups, miss_of):
    """P(bad | every listed verdict). A pass has likelihood ratio P(pass|bad)/P(pass|good) =
    m/(1-fa); a fail has (1-m)/fa. Verdicts from one common-cause group count once, as the
    group's weakest piece of evidence (the ratio closest to 1)."""
    if not verdicts:
        return prior
    group_of = {}
    for gi, g in enumerate(groups):
        for jid in g["judges"]:
            group_of.setdefault(jid, gi)
    best = {}                                       # (group key, outcome) -> likelihood ratio
    for a in verdicts:
        jid = a["judge"]
        m = miss_of(a)
        fa = judges[jid].get("false_alarm", DEFAULT_FALSE_ALARM)
        lr = m / (1.0 - fa) if a["outcome"] == "pass" else (1.0 - m) / fa
        key = (("g", group_of[jid]) if jid in group_of else ("j", jid), a["outcome"])
        if key not in best or abs(math.log(lr)) < abs(math.log(best[key])):
            best[key] = lr                          # the weakest evidence in a group
    odds = prior / (1.0 - prior)
    for lr in best.values():
        odds *= lr
    return odds / (1.0 + odds)


def beliefs(L, suspect_approval, suspect_judge):
    judges = {j["id"]: j for j in L["judges"]}
    defects_by_judge = {}
    for d in L["defects"]:
        defects_by_judge.setdefault(d["judge"], []).append(d)
    arts = {x["id"]: x for x in L["artifacts"]}
    passes = {}                                     # all verdicts per artifact (passes and fails)
    for a in L["approvals"]:
        passes.setdefault(a["artifact"], []).append(a)

    def miss_before(a):
        return miss_mean(judges[a["judge"]])

    p_def = {}                                      # P(judge defective), for admitted judges

    def miss_after(a):
        jid = a["judge"]
        if a["id"] not in suspect_approval:
            return miss_before(a)
        if jid in defects_by_judge:
            return max(d.get("miss_after", 0.9) for d in defects_by_judge[jid])
        q = p_def.get(jid, 0.0)
        return q * 0.9 + (1.0 - q) * miss_before(a)

    groups = L["common_cause"]
    out = {}
    # Admitted judges: P(defective) depends on the judges that admitted them, which may be
    # admitted judges too. Recompute to a fixpoint (depth of the admission chain suffices).
    order = sorted(j for j in suspect_judge if j not in defects_by_judge)
    for _ in range(len(order) + 1):
        for jid in order:
            xid = judges[jid].get("as_artifact")
            if xid not in arts:
                continue
            prior = arts[xid].get("prior_bad", DEFAULT_PRIOR_BAD)
            before_x = posterior_bad(prior, passes.get(xid, []), judges, groups, miss_before)
            p_def[jid] = posterior_bad(prior, passes.get(xid, []), judges, groups, miss_after)
            out[xid] = (before_x, p_def[jid])
    for xid, x in arts.items():
        if xid in out:
            continue
        prior = x.get("prior_bad", DEFAULT_PRIOR_BAD)
        out[xid] = (posterior_bad(prior, passes.get(xid, []), judges, groups, miss_before),
                    posterior_bad(prior, passes.get(xid, []), judges, groups, miss_after))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ledger")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    L = load(a.ledger)
    sa, sj, sx = reverify_set(L)
    bel = beliefs(L, sa, sj)
    print(f"Defects: {len(L['defects'])}. Suspect judges: {len(sj)}. Re-verify set: {len(sa)} approvals, "
          f"{len(sx)} artifacts.\n")
    print("| Approval | Artifact | Judge | Why |")
    print("|---|---|---|---|")
    appr = {x["id"]: x for x in L["approvals"]}
    for aid in sorted(sa):
        x = appr[aid]
        print(f"| {aid} | {x['artifact']} | {x['judge']} | {sa[aid]} |")
    print("\n| Artifact | In re-verify set because | P(bad) before | P(bad) after |")
    print("|---|---|---|---|")
    for xid in sorted(bel, key=lambda k: -bel[k][1]):
        before, after = bel[xid]
        print(f"| {xid} | {sx.get(xid, '-')} | {before:.3f} | {after:.3f} |")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump({"approvals": sa, "judges": sj, "artifacts": sx,
                       "beliefs": {k: {"before": v[0], "after": v[1]} for k, v in bel.items()}},
                      fh, indent=1, sort_keys=True)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
