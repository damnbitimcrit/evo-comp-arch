"""Derive the factual edges of the session self-approval graph from git.

    python3 -I architecture/governance/graphs/derive_evidence.py [--repo .] [--json OUT]

Run inside a clone that has fetched every branch (refs/remotes/origin/*). Computes, without
judgment:
1. prompt-text overlap: for each built workstream prompt on lead/step0, the share of its
   non-blank lines that also occur in the shared block `workstreams/src/common.md`;
2. commit identities per branch: distinct author and committer identities (reported as
   short SHA-256 digests, never as names or addresses), the model names in
   `Co-Authored-By:` trailers, and distinct `Claude-Session:` trailers (as digests);
3. branch bases: the merge base of each ws/* branch with lead/step0, and whether the branch
   descends from lead/step0 directly;
4. signing keys: per branch, commits by SSH signing-key fingerprint, PGP, or unsigned;
5. shared files: paths whose content (blob hash) is identical on two or more branches,
   outside lead/step0's own files, i.e. files one session copied from another.
The output is evidence for `sessions.json`; it decides nothing.
Standard library only; read-only git commands.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import struct
import subprocess
import sys

BASE = "origin/lead/step0"


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, text=True).stdout


def branches(repo):
    out = git(repo, "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin/")
    return sorted(b for b in out.split() if b != "origin/HEAD" and b != "origin")


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()[:10]


def prompt_overlap(repo):
    common = git(repo, "show", f"{BASE}:workstreams/src/common.md").splitlines()
    common_set = {ln.strip() for ln in common if ln.strip()}
    files = [p for p in git(repo, "ls-tree", "--name-only", f"{BASE}", "workstreams/").split()
             if p.endswith(".prompt.md")]
    out = {}
    for p in files:
        lines = [ln.strip() for ln in git(repo, "show", f"{BASE}:{p}").splitlines() if ln.strip()]
        shared = sum(1 for ln in lines if ln in common_set)
        out[p.split("/")[-1]] = {"lines": len(lines), "from_common": shared,
                                 "share": round(shared / len(lines), 3) if lines else 0.0}
    return out


TRAILER = re.compile(r"^Co-Authored-By:\s*(.+?)\s*<", re.M | re.I)
SESSION = re.compile(r"^Claude-Session:\s*(\S+)", re.M | re.I)


def identities(repo, br):
    log = git(repo, "log", "--format=%H%x1f%an <%ae>%x1f%cn <%ce>%x1f%B%x1e", br)
    authors, committers, models, sessions, n = {}, {}, {}, {}, 0
    for rec in log.split("\x1e"):
        rec = rec.strip()
        if not rec:
            continue
        n += 1
        h, a, c, body = rec.split("\x1f", 3)
        authors[digest(a)] = authors.get(digest(a), 0) + 1
        committers[digest(c)] = committers.get(digest(c), 0) + 1
        for m in TRAILER.findall(body):
            models[m] = models.get(m, 0) + 1
        for u in SESSION.findall(body):
            sessions[digest(u)] = sessions.get(digest(u), 0) + 1
    return {"commits": n, "author_ids": authors, "committer_ids": committers, "coauthor_models": models,
            "session_trailer_ids": sessions}


def signing_keys(repo, br):
    """Count commits by signing key: SSH signatures give the signer's public-key fingerprint
    (parsed from the armored SSHSIG blob, not verified); PGP signatures and unsigned commits
    are counted as such. A signature authenticates a key holder, not a session or role."""
    out = {}
    for c in git(repo, "rev-list", br).split():
        o = git(repo, "cat-file", "commit", c)
        if "\ngpgsig " not in o:
            k = "unsigned"
        elif "BEGIN PGP SIGNATURE" in o:
            k = "pgp"
        else:
            lines = o.split("\n")
            i = next(n for n, l in enumerate(lines) if l.startswith("gpgsig "))
            arm = []
            while True:
                ln = lines[i].replace("gpgsig ", "", 1).strip()
                arm.append(ln)
                if "END SSH SIGNATURE" in ln:
                    break
                i += 1
            blob = base64.b64decode("".join(x for x in arm if not x.startswith("-----")))
            n = struct.unpack(">I", blob[10:14])[0]
            pk = blob[14:14 + n]
            k = "ssh:SHA256:" + base64.b64encode(hashlib.sha256(pk).digest()).decode().rstrip("=")[:12]
        out[k] = out.get(k, 0) + 1
    return out


def bases(repo, brs):
    """For each branch: does it contain lead/step0, and which of its commits beyond lead/step0
    are also on other branches (history it carries from another session)."""
    own = {b: set(git(repo, "rev-list", f"{BASE}..{b}").split()) for b in brs}
    out = {}
    for b in brs:
        anc = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", BASE, b]).returncode == 0
        shared = {}
        for o in brs:
            if o == b:
                continue
            n = len(own[b] & own[o])
            if n:
                shared[o] = n
        out[b] = {"contains_lead_step0": anc, "commits_beyond_step0": len(own[b]),
                  "commits_also_on": shared}
    return out


def shared_files(repo, brs):
    base_blobs = {}
    for line in git(repo, "ls-tree", "-r", BASE).splitlines():
        meta, path = line.split("\t", 1)
        base_blobs[path] = meta.split()[2]
    where = {}
    for b in brs:
        for line in git(repo, "ls-tree", "-r", b).splitlines():
            meta, path = line.split("\t", 1)
            blob = meta.split()[2]
            if base_blobs.get(path) == blob:
                continue                                # unchanged from lead/step0
            where.setdefault((path, blob), []).append(b)
    out = []
    for (path, blob), brs_ in sorted(where.items()):
        if len(brs_) > 1:
            out.append({"path": path, "blob": blob[:9], "branches": brs_})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    brs = [b for b in branches(a.repo) if b.startswith("origin/ws/") or b in ("origin/main", "origin/lead/step0")
           or b.startswith("origin/claude/")]
    res = {"base": BASE, "base_commit": git(a.repo, "rev-parse", BASE).strip()[:9],
           "prompt_overlap": prompt_overlap(a.repo),
           "identities": {b: identities(a.repo, b) for b in brs},
           "signing_keys": {b: signing_keys(a.repo, b) for b in brs},
           "bases": bases(a.repo, [b for b in brs if b != BASE]),
           "shared_files": shared_files(a.repo, [b for b in brs if b != BASE])}
    print("Prompt overlap with common.md:")
    for k, v in sorted(res["prompt_overlap"].items()):
        print(f"  {k}: {v['from_common']}/{v['lines']} non-blank lines ({v['share']:.1%})")
    print("Identities (digests) and co-author models per branch:")
    for b, v in res["identities"].items():
        print(f"  {b}: {v['commits']} commits; authors {v['author_ids']}; committers {v['committer_ids']}; "
              f"models {v['coauthor_models']}; session trailers {v['session_trailer_ids']}")
    print("Commit signing keys per branch (fingerprint prefix; parsed, not verified):")
    for b, v in res["signing_keys"].items():
        print(f"  {b}: {v}")
    print("Branch bases:")
    for b, v in res["bases"].items():
        print(f"  {b}: {v}")
    print(f"Files with identical content on 2+ branches, changed from lead/step0: {len(res['shared_files'])}")
    by_pair = {}
    for f in res["shared_files"]:
        key = " + ".join(x.replace("origin/", "") for x in f["branches"])
        by_pair.setdefault(key, []).append(f["path"])
    for k, v in sorted(by_pair.items(), key=lambda kv: -len(kv[1])):
        print(f"  {k}: {len(v)} files, e.g. {v[0]}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
