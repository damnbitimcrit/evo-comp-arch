"""Exhaustive explorer for the ECA contract lifecycle (meta-architecture.md).

Python explicit-state search, not TLA+ (same reason as the coordinator model).
Models one contract with two versions, v1 and v2 (v2 a successor of v1), each
moving through the lifecycle, plus dependents (live, dormant, archived)
counted per version and an acceptance-revocation flag per version.

    python3 architecture/spec/lifecycle/explore_lifecycle.py
"""
from __future__ import annotations

import itertools
import sys
from collections import deque

P, X, A, D, T, J = "Proposed", "Experimental", "Adopted", "Deprecated", "Retired", "Rejected"
STATES = [P, X, A, D, T, J]

# The transition relation of meta-architecture.md sec 2 (label: (from, to, gate))
TRANSITIONS = [
    ("verify-pass", P, X, "independent verification by a non-proposer lineage"),
    ("verify-fail", P, J, "independent verification fails or proposer withdraws"),
    ("abandon", X, J, "fails or is outperformed"),
    ("adopt", X, A, "staged reversible rollout approved at the layer's authority"),
    ("rollback", A, X, "adoption reversed during or after rollout"),
    ("deprecate", A, D, "a successor is adopted"),
    ("undeprecate", D, A, "the successor's adoption is rolled back"),
    ("retire", D, T, "no live, dormant or archived dependent without an adapter, AND the successor is adopted"),
]
DOC_DIAGRAM = {"verify-pass", "abandon", "adopt", "deprecate", "retire"}  # what the doc's diagram draws
POLICY = {"revoke"}  # acceptance revocation (rule M3), absent from the doc


def readable(state, ever_ran):
    """Archival readability (meta-architecture rule M2): anything that ever ran stays decodable."""
    return ever_ran


def acceptable(state, revoked):
    """Acceptance for new work (rule M3): a revocable policy, separate from readability."""
    return state in (A, D) and not revoked


def successors(s, allowed, mut):
    # s = ((st1, ran1, rev1, dep1), (st2, ran2, rev2, dep2), default)
    v = list(s[0]), list(s[1])
    default = s[2]
    out = []
    for i in (0, 1):
        st, ran, rev, dep = v[i]
        other = v[1 - i]
        for label, frm, to, _ in TRANSITIONS:
            if label not in allowed or st != frm:
                continue
            if label == "deprecate" and not (i == 0 and other[0] == A) and "deprecate-without-successor" not in mut:
                continue  # only v1 is deprecated, and only once v2 is adopted
            if label == "undeprecate" and other[0] == A:
                continue  # undeprecate only when the successor is no longer adopted
            if label == "retire" and dep > 0 and "retire-with-dependents" not in mut:
                continue
            if label == "retire" and other[0] != A and "retire-without-successor" not in mut:
                continue  # the doc's gate alone allows retiring the only usable version
            if label == "adopt" and i == 1 and v[0][0] in (P, X, J):
                pass
            nv = [list(v[0]), list(v[1])]
            nv[i][0] = to
            if to == X:
                nv[i][1] = True
            nd = default
            if to == A:
                nd = i
            if frm == A and to in (X,) and default == i:
                nd = 1 - i if nv[1 - i][0] in (A, D) else None
                if nv[1 - i][0] == D and "no-atomic-undeprecate" not in mut:
                    nv[1 - i][0] = A  # rolling back the successor un-deprecates the predecessor atomically
            if frm == D and to == A:
                nd = i
            if label == "deprecate" and default == i:
                nd = 1 - i
            if "unread-retired" in mut and to == T:
                nv[i][1] = False
            out.append((f"{label}(v{i + 1})", (tuple(nv[0]), tuple(nv[1]), nd)))
        if "revoke" in allowed and acceptable(st, rev) and not rev:
            nv = [list(v[0]), list(v[1])]
            nv[i][2] = True
            out.append((f"revoke(v{i + 1})", (tuple(nv[0]), tuple(nv[1]), default)))
        if st in (X, A, D) and dep < 2:
            nv = [list(v[0]), list(v[1])]
            nv[i][3] = dep + 1
            out.append((f"depend(v{i + 1})", (tuple(nv[0]), tuple(nv[1]), default)))
        if dep > 0:
            nv = [list(v[0]), list(v[1])]
            nv[i][3] = dep - 1
            out.append((f"adapt-or-drop(v{i + 1})", (tuple(nv[0]), tuple(nv[1]), default)))
    return out


def invariants(s):
    bad = []
    v, default = (s[0], s[1]), s[2]
    for i, (st, ran, rev, dep) in enumerate(v):
        if st == T and dep > 0:
            bad.append("M4 retired only without dependents")
        if st in (X, A, D, T) and not ran:
            bad.append("M2 a version that ran stays readable")
        if st == J and ran is False and False:
            pass
    for i in (0, 1):
        if v[i][0] == D and v[1 - i][0] != A:
            bad.append("M6 a deprecated version has an adopted successor")
    adopted = [i for i in (0, 1) if v[i][0] == A]
    if default is not None and v[default][0] != A:
        bad.append("M5 the default version is adopted")
    if adopted and default is None:
        bad.append("M5 an adopted version means there is a default")
    return bad


def explore(allowed, mut=frozenset()):
    start = ((P, False, False, 0), (P, False, False, 0), None)
    seen = {start: None}
    q = deque([start])
    viol = []
    while q:
        s = q.popleft()
        for b in invariants(s):
            viol.append((b, s))
        for label, t in successors(s, allowed, mut):
            if t not in seen:
                seen[t] = (s, label)
                q.append(t)
    return seen, viol


def reachable_situations(seen):
    """Situations the doc's text requires to be expressible (C11, 'Reversible', 'Rejected: kept on record')."""
    labels = {lab for v in seen.values() if v for lab in [v[1].split("(")[0]]}
    return {
        "a flawed adopted version with no successor stops being accepted for new work, stays readable (audit C11)":
            any(st[0][0] == A and st[0][2] and st[0][1] for st in seen),
        "a proposal that fails verification is kept on record (Proposed -> Rejected)":
            any(st[0][0] == J and not st[0][1] for st in seen),
        "an adoption is reversed (doc: Adopted is 'Reversible')": "rollback" in labels,
        "v1 is the default again after v2's adoption is rolled back":
            any(st[0][0] == A and st[1][0] == X and st[2] == 0 and st[1][1] for st in seen if seen[st] and seen[st][1].startswith("rollback(v2)")),
    }


def trace(seen, s):
    path = []
    while seen.get(s) is not None:
        prev, label = seen[s]
        path.append(label)
        s = prev
    return list(reversed(path))


if __name__ == "__main__":
    full = {t[0] for t in TRANSITIONS} | POLICY
    seen, viol = explore(full)
    print(f"lifecycle (proposed, full transition set): {len(seen)} states, invariant violations: {len(viol)}")
    for k, v in reachable_situations(seen).items():
        print(f"  expressible: {v!s:5s} {k}")
    seen_d, viol_d = explore(DOC_DIAGRAM)
    print(f"lifecycle (doc diagram only): {len(seen_d)} states, invariant violations: {len(viol_d)}")
    for k, v in reachable_situations(seen_d).items():
        print(f"  expressible: {v!s:5s} {k}")
    ok = not viol and all(reachable_situations(seen).values())
    for name, m in [("retire-with-dependents", {"retire-with-dependents"}), ("unread-retired", {"unread-retired"}),
                    ("no-atomic-undeprecate", {"no-atomic-undeprecate"}),
                    ("doc-gates-only", {"no-atomic-undeprecate", "retire-without-successor"})]:
        s2, v2 = explore(full, frozenset(m))
        caught = bool(v2)
        ok = ok and caught
        print(f"mutant {name:24s} caught: {caught}" + (f"  {v2[0][0]} via {' -> '.join(trace(s2, v2[0][1]))}" if caught else ""))
    sys.exit(0 if ok else 1)
