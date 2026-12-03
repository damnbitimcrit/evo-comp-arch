"""Check the lifecycle section of a Markdown file against the model, using the text as adopted.

    python3 -I check_lifecycle_section.py FILE [--expect-sha256 HEX]

Version 2 (2026-12-02), after an independent adversarial review of version 1 found that a PASS
without the hash pin was not verification, that the hash was not byte-exact, and that decoy
blocks, look-alike headings and unmodelled diagram syntax could pass (review findings M-6,
m-2, m-4, m-5, m-7; `README.md`).

What it does, on the file as adopted (ARCHITECTURE.md on main, or a proposed section):
1. Finds the one `## Contract evolution lifecycle` section (heading line through the line before
   the next `## ` heading). FAILS if any other heading in the file looks the same after Unicode
   normalisation, case folding and mapping of common Cyrillic and Greek look-alikes.
2. Hashes the section's raw bytes (line endings as stored; trailing blank lines removed) and
   prints the SHA-256. With --expect-sha256 the section must match byte for byte.
3. STRUCTURE: the section must contain exactly one mermaid block, no HTML comment, and the block
   may contain only `stateDiagram-v2`, blank lines, `%%` comments and arrows. Each arrow must be
   one the model covers; anything else (notes, `state ... as`, composite states, the
   `Adopted --> Adopted` self-loop, unknown arrows) FAILS.
4. MODEL: maps the arrows to parts of Formal's lifecycle model (vendored unchanged from
   ws/formal @ 09f4922) and explores exactly that configuration with Formal's own successor
   function. Checks Formal's invariants M2, M4, M5, M6, and four situations with this tool's own
   edge-based definitions (version 1 used Formal's first-discovery predicates, which undercount):
     S1 a flawed adopted version with NO successor (v2 Proposed or Rejected) has its acceptance
        revoked and stays readable;
     S2 a proposal that fails verification is kept on record (Proposed -> Rejected, never ran);
     S3 an adoption is reversed (some rollback edge exists);
     S4 returning to the predecessor: a rollback(v2) edge from a state with v1 Deprecated leads
        to a state with v1 Adopted and the default on v1.
   It also reports states whose default's acceptance is revoked, and from how many of them a
   state with an accepted default is still reachable within the model's two versions.
5. Exit 0 only if STRUCTURE and MODEL pass AND the section matches --expect-sha256. Without a
   pin it exits 2 ("UNPINNED"): phrases in labels and prose are not understood by this tool, so
   only the pin ties its verdict to the exact text that was reviewed. Exit 1 on any failure.
Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
import unicodedata
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(HERE, "..", "models", "vendor", "formal-09f4922")
sys.path.insert(0, VENDOR)
import explore_lifecycle as fx  # noqa: E402

HEADING = "## Contract evolution lifecycle"
ARROW = re.compile(r"^\s*(\[\*\]|[A-Za-z]+)\s*-->\s*(\[\*\]|[A-Za-z]+)\s*(?::\s*(.*?))?\s*$")
REQUIRED = {("Proposed", "Experimental"): "verify-pass", ("Experimental", "Adopted"): "adopt",
            ("Experimental", "Rejected"): "abandon", ("Adopted", "Deprecated"): "deprecate",
            ("Deprecated", "Retired"): "retire"}
OPTIONAL = {("Proposed", "Rejected"): "F", ("Adopted", "Experimental"): "R", ("Deprecated", "Adopted"): "U/D",
            ("Rejected", "[*]"): "terminal", ("Retired", "[*]"): "terminal", ("[*]", "Proposed"): "initial"}
CONFUSABLE = str.maketrans({"а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i",
                            "ј": "j", "ԁ": "d", "ӏ": "l", "ѕ": "s", "һ": "h", "ν": "v", "ο": "o", "ρ": "p",
                            "τ": "t", "κ": "k", "ι": "i", "α": "a", "ε": "e", "Ϲ": "c", "С": "c", "Е": "e",
                            "О": "o", "Р": "p", "А": "a", "Т": "t", "К": "k", "М": "m", "Н": "h", "В": "b"})
NEGATION = re.compile(r"\b(not|no|never|without|unless|except|rather|instead|irrelevant|regardless)\b", re.I)


def skeleton(line):
    s = unicodedata.normalize("NFKC", line).translate(CONFUSABLE).casefold()
    return re.sub(r"[^a-z0-9]+", "", s)


def read_section(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    lines = raw.split(b"\n")
    text_lines = [ln.decode("utf-8") for ln in lines]
    problems = []
    starts = [i for i, ln in enumerate(text_lines) if ln == HEADING]
    if len(starts) != 1:
        raise SystemExit(f"FAIL: expected exactly one line '{HEADING}', found {len(starts)}")
    start = starts[0]
    end = next((i for i in range(start + 1, len(text_lines)) if text_lines[i].startswith("## ")), len(text_lines))
    for i, ln in enumerate(text_lines):
        if i == start:
            continue
        if ln.lstrip().startswith("#") and "lifecycle" in skeleton(ln):
            problems.append(f"another heading mentions the lifecycle (line {i + 1}): {ln!r}")
        if not (start < i < end) and "statediagram" in skeleton(ln):
            problems.append(f"a state diagram outside the lifecycle section (line {i + 1}): {ln.strip()!r}")
    body = lines[start:end]
    while body and not body[-1].strip():
        body.pop()
    section_bytes = b"\n".join(body) + b"\n"
    return section_bytes, section_bytes.decode("utf-8"), problems, (start, end, len(text_lines))


def structure(text):
    problems, arrows = [], []
    if "<!--" in text:
        problems.append("the section contains an HTML comment")
    blocks = re.findall(r"```mermaid\r?\n(.*?)```", text, re.S)
    if len(blocks) != 1:
        problems.append(f"expected exactly one mermaid block, found {len(blocks)}")
    if text.count("```") != 2:
        problems.append("the section contains code fences other than the one mermaid block")
    if not blocks:
        return problems, arrows
    first = True
    for ln in blocks[0].splitlines():
        s = ln.strip()
        if not s or s.startswith("%%"):
            continue
        if first:
            first = False
            if s != "stateDiagram-v2":
                problems.append(f"the block must start with stateDiagram-v2, got {s!r}")
            continue
        m = ARROW.match(ln)
        if not m:
            problems.append(f"line is not an arrow the tool understands (notes, aliases, composite states are not allowed): {s!r}")
            continue
        a, b, label = m.group(1), m.group(2), m.group(3) or ""
        if (a, b) not in REQUIRED and (a, b) not in OPTIONAL:
            problems.append(f"arrow not covered by the model (unverified content): {s}")
            continue
        arrows.append((a, b, label, s))
    have = {(a, b) for a, b, _, _ in arrows}
    for (a, b), name in REQUIRED.items():
        if (a, b) not in have:
            problems.append(f"required arrow {a} --> {b} ({name}) is missing")
    return problems, arrows


def positive(text, phrase):
    m = re.search(phrase, text, re.I)
    if not m:
        return False
    cut = [text.rfind(c, 0, m.start()) for c in ",;.("] + [-1]
    start = max(cut) + 1
    ends = [i for i in (text.find(c, m.end()) for c in ",;.)") if i >= 0]
    return not NEGATION.search(text[start:min(ends) if ends else len(text)])


def derive(text, arrows):
    parts, why = set(), {}
    for a, b, label, s in arrows:
        if (a, b) == ("Deprecated", "Retired") and positive(label, r"the successor is adopted"):
            parts.add("S"), why.setdefault("S", s)
        elif (a, b) == ("Proposed", "Rejected"):
            parts.add("F"), why.setdefault("F", s)
        elif (a, b) == ("Adopted", "Experimental"):
            parts.add("R"), why.setdefault("R", s)
        elif (a, b) == ("Deprecated", "Adopted"):
            if positive(label, r"in the same step"):
                parts.add("U"), why.setdefault("U", s)
            else:
                parts.add("D"), why.setdefault("D", s)
    for m in re.finditer(r"^\d+\. .*$", text, re.M):
        if positive(m.group(0), r"can be revoked"):
            parts.add("V"), why.setdefault("V", m.group(0).strip())
            break
    return parts, why


def config(parts):
    allowed, mut = set(fx.DOC_DIAGRAM), set()
    for p, label in (("R", "rollback"), ("D", "undeprecate"), ("F", "verify-fail"), ("V", "revoke")):
        if p in parts:
            allowed.add(label)
    if "U" not in parts:
        mut.add("no-atomic-undeprecate")
    if "S" not in parts:
        mut.add("retire-without-successor")
    return allowed, frozenset(mut)


def graph(allowed, mut):
    start = ((fx.P, False, False, 0), (fx.P, False, False, 0), None)
    seen, edges, q = {start}, {}, deque([start])
    while q:
        s = q.popleft()
        edges[s] = fx.successors(s, allowed, mut)
        for _, t in edges[s]:
            if t not in seen:
                seen.add(t)
                q.append(t)
    return seen, edges


def situations(seen, edges):
    P, X, A, D, J = fx.P, fx.X, fx.A, fx.D, fx.J
    s1 = any(s[0][0] == A and s[0][2] and s[0][1] and s[1][0] in (P, J) for s in seen)
    s2 = any(s[0][0] == J and not s[0][1] for s in seen)
    s3 = any(lab.startswith("rollback(") for s in seen for lab, _ in edges[s])
    s4 = any(lab == "rollback(v2)" and s[0][0] == D and t[0][0] == A and t[2] == 0
             for s in seen for lab, t in edges[s])
    return {"S1 revoke a flawed adopted version that has no successor": s1,
            "S2 reject a failed proposal, kept on record": s2,
            "S3 reverse an adoption": s3,
            "S4 return to the predecessor after rolling back its successor": s4}


def revoked_default(seen, edges):
    def accepted_default(s):
        d = s[2]
        return d is not None and not s[d][2]
    bad = [s for s in seen if s[2] is not None and s[s[2]][2]]
    rev = {}
    for s in seen:
        for _, t in edges[s]:
            rev.setdefault(t, []).append(s)
    good = {s for s in seen if accepted_default(s)}
    reach, q = set(good), deque(good)
    while q:
        u = q.popleft()
        for w in rev.get(u, []):
            if w not in reach:
                reach.add(w)
                q.append(w)
    return len(bad), sum(1 for s in bad if s in reach)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("file")
    ap.add_argument("--expect-sha256")
    a = ap.parse_args(argv)
    sec_bytes, text, problems, (start, end, n) = read_section(a.file)
    digest = hashlib.sha256(sec_bytes).hexdigest()
    print(f"section: lines {start + 1}-{end} of {n}; sha256 {digest}")
    with open(os.path.join(VENDOR, "SHA256SUMS")) as fh:
        print("model: Formal's eca.meta explorer, vendored from ws/formal @ 09f4922:\n  "
              + fh.read().strip().replace("\n", "\n  "))
    sp, arrows = structure(text)
    problems += sp
    parts, why = derive(text, arrows)
    print(f"arrows understood: {len(arrows)}")
    for p in "RUDSFV":
        print(f"  part {p}: {'adopted' if p in parts else 'absent '}" + (f"  <- {why[p]}" if p in why else ""))
    allowed, mut = config(parts)
    seen, edges = graph(allowed, mut)
    viol = {}
    for s in seen:
        for b in fx.invariants(s):
            viol.setdefault(b, s)
    print(f"model: {len(seen)} reachable states")
    for b in viol:
        print(f"  FAILS {b}")
    sits = situations(seen, edges)
    for k, v in sits.items():
        print(f"  {'reachable  ' if v else 'UNREACHABLE'} {k}")
    nb, nrec = revoked_default(seen, edges)
    print(f"  states whose default's acceptance is revoked: {nb}; of these, {nrec} can still reach a state with an "
          f"accepted default within the model's two versions")
    for p in problems:
        print(f"  FAIL {p}")
    ok = not viol and all(sits.values()) and not problems
    if not ok:
        print("RESULT: FAIL")
        return 1
    if not a.expect_sha256:
        print("RESULT: UNPINNED (structure and model pass; give --expect-sha256 to verify the exact text)")
        return 2
    if a.expect_sha256 != digest:
        print(f"  FAIL section hash differs from the approved one ({a.expect_sha256})")
        print("RESULT: FAIL")
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
