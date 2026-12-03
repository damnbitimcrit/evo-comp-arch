# Template: wp1 reconciliation reports

- **Use for:** every wp1 reconciliation report from 2026-11-30 on. A reconciliation compares open findings with the latest implementation evidence at a milestone.
- **Why it exists:** owner decision D24: "Distinguish confirmed defects from mitigated defects in future reconciliation reports. Confirming that a vulnerability exists does not constitute resolving it." D24 applies to every workstream's reconciliation; nothing below is specific to wp1 except the file names.
- **First report in this format:** `evidence/reports/2026-11-30-wp1-1-reconciliation.md` (revised after D24).
- **File name:** `evidence/reports/<date>-wp1-<n>-reconciliation.md`, beside the milestone report `<date>-wp1-<n>.md`.
- **Revised 2026-11-30, after an independent check:** "superseded by decision" and the script accept the decision IDs that D-wp1-30 introduced (`D-<tag>-NN`) and refuse a bare number above 24; "refuted" says which claim it refers to; the cut-off names the last ID of each log and each decision tag.

The rule behind the format: every row answers two separate questions, and a good answer to one never improves the answer to the other.

1. **Investigation:** is the claim true, and who checked?
2. **Remediation:** is the defect removed or bounded, and who checked?

Closing an investigation is "confirmed" or "refuted". It is never "resolved".

## 1. Row format

Every finding is one row of a six-column table with exactly this header:

```markdown
| ID | Finding | Investigation status | Remediation status | Basis | What remains |
|---|---|---|---|---|---|
| X1 (part a) | One sentence stating the claim, the defect or the task. | confirmed by independent re-run | mitigation proposed only | Investigation: [measured, TCG] Builder: M-wp1-NNNN. Independent: M-wp1-NNNN. Remediation: a design only (DESIGN.md §3). | The next concrete step, and the row or owner that carries it. |
```

| Column | Content |
|---|---|
| ID | The row's identifier. See section 5. |
| Finding | The claim, defect or task, in one or two sentences. Once issued it is not reworded; a change of fact goes into Basis. |
| Investigation status | Exactly one value from section 2. |
| Remediation status | Exactly one value from section 3. |
| Basis | The evidence for each status. Give measurement-log IDs, or file and line. Name who took each piece of evidence (builder, independent verifier, reviewer, lead). Tag each claim [source], [computed], [measured], [reasoned] or [unverified]. Mark emulation as "TCG" or "qemu-user". When the two statuses rest on different evidence, write "Investigation: … Remediation: …". |
| What remains | The work that would move either status, and which row or workstream carries it. "Nothing." when nothing does. |

A cell must not contain the character `|`: the counting script splits on it.

## 2. Investigation status

For a row that states a claim (a finding, a defect, a fact):

| Value | Use it when |
|---|---|
| confirmed by independent re-run | A party that did not produce the first result ran the test or the computation and got the same result. If the re-run has no measurement-log record, Basis must contain the word "unlogged". |
| confirmed by independent source reading | A second party, not the one that made the claim, opened the cited source (code, a specification, a paper, the design doc) and found what the claim says. Nothing was executed. |
| confirmed by one party | One party measured, computed or read it. No second party has. A builder's own result is here, however careful. |
| refuted | Evidence at the level of an independent re-run or an independent source reading shows the claim is false. Basis says which. The claim is the Finding as written: a Finding that says someone's claim was wrong is confirmed, not refuted, when the evidence shows that claim false. |
| not yet investigated | There is no evidence beyond argument. A finding that is [reasoned] only stays here however many reviewers agree, because agreement is not evidence. Claims marked [unverified] are here too. |
| not applicable | The row is not a claim that evidence could confirm or refute: an owner decision request, a design choice, a stale text. |

For a row that is a task (a plan item, a measurement to take, a decision to obtain):

| Value | Use it when |
|---|---|
| done and verified | Carried out, and a party that did not do it re-ran or re-checked the result. |
| done, unverified | The party that did it reports it complete and has recorded its results. No second party has checked. |
| not done | Not started, or in progress. Work in progress is not done until the party doing it reports it complete and records its results. |

## 3. Remediation status

| Value | Use it when |
|---|---|
| mitigated and verified | A mechanism that removes or bounds the defect is built in the place where the defect acts, and a party that did not build it has re-run its test, with a measurement-log record. For a defect in a text, the correction is made and a second party has re-read it. |
| mitigation built, unverified | The mechanism is built in the place where the defect acts and its builder reports it complete, with recorded results. No second party has re-run it. |
| mitigation proposed only | A design exists (a proposal, a design file, a direction the owner approved, a suggested doc edit), or code is in progress, and nothing complete is built where the defect acts. An owner decision that approves a direction leaves the row here: a decision is not a mechanism. |
| no mitigation | No design exists. |
| not a defect: nothing to remediate | The row is a fact, a task, a measurement, an open question or an opportunity. Nothing is broken. |
| superseded by decision Dnn | The finding, plan item or open question is replaced by a recorded owner decision. Write the decision's full ID, or several: `superseded by decision D04, D19`, or with a later decision `superseded by decision D19, D-<tag>-NN`. D01 to D24 keep their short IDs; every later decision is `D-<tag>-NN` (D-wp1-30), and a bare number above 24 is not used. Work the decision creates is tracked in the rows that "What remains" names. A finding replaced by anything other than an owner decision does not get this value; give it the two statuses the evidence supports. |

## 4. Rules that apply to both statuses

- **Parts in different states.** Split the row if the parts can be named. If it is not split, the row takes the status of its least advanced part, and Basis names the parts.
- **"Built" means built where the defect acts.** A library that is not yet linked into the hypervisor mitigates nothing in a running system. Until it is, the status is "mitigation proposed only".
- **Defects in upstream code.** The remediation status describes Square 0's own code. Say in Basis that upstream is unchanged. Upstream contact requires project approval under D07 and D16.
- **A builder's word is not verification.** Only a party that did not build or measure the thing can move a status to "independent", "verified" or "refuted".
- **Emulation is a prototype limit.** A result under QEMU TCG or qemu-user confirms the claim for that emulator. Say so in Basis; do not state it as a fact about hardware or about the architecture.
- **Proposals are proposals.** Nothing is adopted except what `architecture/decisions/` records.
- **Evidence cut-off.** State near the top the last measurement-log ID of each log and the last decision ID of each tag that the report uses, and name any work in progress that is not counted.

## 5. Identifiers

- An identifier is unique within the report and stable across reports. It is never reused and never renumbered. If one has to change, the revision note says so and gives the old one.
- A finding from an earlier document keeps that document's identifier (`A1`, `C13`). If two source documents use the same identifier, prefix the second with its source (`audit-S1`).
- When a finding is split, each part keeps the identifier and adds the part in brackets: `X1 (part a)`, `X1 (mitigation)`.
- A finding first reported in a reconciliation gets the next free `N` number. In the next report it keeps that identifier and moves to the group its statuses give.

## 6. The four groups

The owner's four groups stay the top-level view. A row's group follows from its two statuses:

| Group | A row is here when |
|---|---|
| **Resolved and verified** | its remediation status is "mitigated and verified"; or it is "not a defect: nothing to remediate" and its investigation status is "confirmed by independent re-run", "confirmed by independent source reading", "refuted" or "done and verified". |
| **Still open** | none of the other rules applies. Every confirmed defect whose mitigation is not verified is here, with investigation status "confirmed". |
| **Superseded** | its remediation status is "superseded by decision Dnn". |
| **Newly discovered** | it was found during this milestone and is in no earlier report. It still carries both statuses, and the Counts section says where the rules above would place it. |

"Resolved and verified" is never used for a confirmed defect that is not mitigated (D24).

## 7. Skeleton

The counting script finds the groups by these four level-2 headings. Sub-headings at level 3 are counted as subsections. Row tables may appear only under these headings.

```markdown
# Work package 1, milestone <n>: reconciliation of open findings against the implementation evidence

- Date, session, design doc, the owner's request, D24.
- Evidence cut-off: measurement log to M-wp1-NNNN, decisions to D24 and D-<tag>-NN; what is in progress and not counted.

## What was reconciled, and against what
## Definitions            (copy sections 2, 3, 4 and 6 of this template, or cite it)

## 1. Resolved and verified
| ID | Finding | Investigation status | Remediation status | Basis | What remains |
|---|---|---|---|---|---|

## 2. Still open
### 2.1 <source of the findings>
| ID | Finding | Investigation status | Remediation status | Basis | What remains |
|---|---|---|---|---|---|

## 3. Superseded by another solution
## 4. Newly discovered

## Counts                 (the script's output, unedited, with the command)
## Confirmed defects awaiting mitigation
## What would change a status
```

After the tables, three sections are required.

**Counts.** Paste the counting script's output unedited, with the command that produced it: the four-group counts, and the two-way table of investigation status by remediation status. Do not count by hand.

**Confirmed defects awaiting mitigation.** One line for each defect whose rows have investigation status "confirmed by independent re-run" or "confirmed by independent source reading" and remediation status "mitigation built, unverified", "mitigation proposed only" or "no mitigation". The script prints the rows this rule selects; fold rows that describe one defect into one line, and account for every selected row. Use this table:

```markdown
| # | Defect | Rows | How it is confirmed | Planned mitigation | Artefact that will carry it |
|---|---|---|---|---|---|
```

Name defects confirmed by one party only in a separate sentence: for those the next step is a second check, not a mitigation.

**What would change a status.** For each open defect, the test whose independent re-run would move it to "mitigated and verified", and the owner decisions that are still open.

## 8. Moving a row

| From | To | What must exist |
|---|---|---|
| not yet investigated | confirmed by one party | A run with a measurement-log record, or a reading with file and line. |
| confirmed by one party | confirmed by independent re-run or source reading | A second party's run with its own log record, or a second party's reading with file and line. |
| mitigation proposed only | mitigation built, unverified | The mechanism in the repository where the defect acts, the builder's statement that it is complete, and the builder's results in the measurement log. |
| mitigation built, unverified | mitigated and verified | A re-run, by a party that did not build it, of the test that shows the defect gone or bounded, with a log record. For a Gate 1 claim the injector must also be independent of the supervisor (D04 c). |
| any status | superseded by decision Dnn | The decision file in `architecture/decisions/`. |
| Resolved and verified | Still open | A change to a pinned input, or evidence that contradicts the earlier check. Say which. |

A report that is revised after it is issued gets a dated revision note at its top that says what changed and why and cites the decision, and it keeps its row identifiers. The first issue stays reachable by its commit.

## 9. Counting script

Standard library only. It checks the vocabulary, the uniqueness of the identifiers and the placement of every row in sections 1 to 3, and exits with status 1 if a check fails. Extract and run it from the repository root:

```sh
awk '/^```python/{f=1;next} /^```/{f=0} f' evidence/reports/TEMPLATE-wp1-reconciliation.md > /tmp/count_reconciliation.py
python3 -I /tmp/count_reconciliation.py evidence/reports/<the report>.md
```

```python
#!/usr/bin/env python3
"""Count the rows of a wp1 reconciliation report and check them against its rules.

Usage: python3 -I count_reconciliation.py REPORT.md

Reads every table whose header is
  | ID | Finding | Investigation status | Remediation status | Basis | What remains |
under the four group headings, checks the vocabulary, the uniqueness of the IDs and
the placement of each row, and prints the counts as Markdown.
Exit status 0 when every check passes, 1 otherwise. Standard library only.
"""
import re
import sys

INV = [
    "confirmed by independent re-run",
    "confirmed by independent source reading",
    "confirmed by one party",
    "refuted",
    "not yet investigated",
    "not applicable",
    "done and verified",
    "done, unverified",
    "not done",
]
REM = [
    "mitigated and verified",
    "mitigation built, unverified",
    "mitigation proposed only",
    "no mitigation",
    "not a defect: nothing to remediate",
    "superseded by decision",
]
GROUPS = ["Resolved and verified", "Still open", "Superseded", "Newly discovered"]
HEADER = ["ID", "Finding", "Investigation status", "Remediation status", "Basis", "What remains"]
# D01 to D24, or D-<tag>-NN for every later decision (D-wp1-30); a bare number above 24 is refused
DECISION = r"D(?:0[1-9]|1\d|2[0-4]|-[a-z][a-z0-9]*(?:-[a-z][a-z0-9]*)*-\d{2,})"
SUPERSEDED = re.compile(rf"^superseded by decision {DECISION}(, {DECISION})*$")
SETTLED = {INV[0], INV[1], INV[3], INV[6]}      # investigation values that close a row that is not a defect
INDEPENDENT = {INV[0], INV[1]}
UNMITIGATED = {REM[1], REM[2], REM[3]}


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def derive(inv, rem):
    """The group the two statuses give (the 'Newly discovered' group is set by the section instead)."""
    if rem == REM[5]:
        return "Superseded"
    if rem == REM[0]:
        return "Resolved and verified"
    if rem == REM[4] and inv in SETTLED:
        return "Resolved and verified"
    return "Still open"


def parse(path):
    rows, errors = [], []
    group = sub = None
    in_table = False
    for n, line in enumerate(open(path, encoding="utf-8"), 1):
        line = line.rstrip("\n")
        if line.startswith("## "):
            title = re.sub(r"^\d+\.\s*", "", line[3:].strip())
            group = next((g for g in GROUPS if title.lower().startswith(g.lower())), None)
            sub, in_table = None, False
            continue
        if line.startswith("### "):
            sub, in_table = line[4:].strip(), False
            continue
        if not line.startswith("|"):
            in_table = False
            continue
        c = cells(line)
        if c == HEADER:
            in_table = group is not None
            if group is None:
                errors.append(f"line {n}: a row table outside the four group sections")
            continue
        if not in_table or set(line) <= set("|-: "):
            continue
        if len(c) != len(HEADER):
            errors.append(f"line {n}: {len(c)} cells, expected {len(HEADER)} (a cell must not contain '|')")
            continue
        rid, inv, rem_raw = c[0], c[2], c[3]
        rem = REM[5] if rem_raw.startswith(REM[5]) else rem_raw
        if inv not in INV:
            errors.append(f"line {n}: {rid}: unknown investigation status '{inv}'")
        if rem not in REM or (rem == REM[5] and not SUPERSEDED.match(rem_raw)):
            errors.append(f"line {n}: {rid}: unknown remediation status '{rem_raw}'")
        rows.append({"id": rid, "inv": inv, "rem": rem, "group": group, "sub": sub,
                     "basis": c[4], "line": n})
    seen = {}
    for r in rows:
        if r["id"] in seen:
            errors.append(f"line {r['line']}: ID '{r['id']}' already used on line {seen[r['id']]}")
        seen[r["id"]] = r["line"]
        if r["inv"] in INV and r["rem"] in REM:
            r["rule"] = derive(r["inv"], r["rem"])
            if r["group"] != "Newly discovered" and r["rule"] != r["group"]:
                errors.append(f"line {r['line']}: {r['id']} is under '{r['group']}' but its statuses give '{r['rule']}'")
    return rows, errors


def table(head, body):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(x) for x in line) + " |" for line in body]
    return "\n".join(out)


def cross(rows, row_keys, row_of, col_keys, col_of, corner):
    body = []
    for rk in row_keys:
        counts = [sum(1 for r in rows if row_of(r) == rk and col_of(r) == ck) for ck in col_keys]
        body.append([rk] + counts + [sum(counts)])
    totals = [sum(1 for r in rows if col_of(r) == ck) for ck in col_keys]
    body.append(["**Total**"] + totals + [f"**{len(rows)}**"])
    return table([corner] + col_keys + ["Total"], body)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    rows, errors = parse(sys.argv[1])
    for e in errors:
        print("ERROR:", e, file=sys.stderr)
    if errors or not rows:
        sys.exit(1)

    print("**Rows by group.**\n")
    body = []
    for g in GROUPS:
        mine = [r for r in rows if r["group"] == g]
        subs = []
        for r in mine:
            if r["sub"] and r["sub"] not in subs:
                subs.append(r["sub"])
        note = "; ".join(f"{s}: {sum(1 for r in mine if r['sub'] == s)}" for s in subs)
        body.append([g, len(mine), note])
    body.append(["**Total**", f"**{len(rows)}**", ""])
    print(table(["Group", "Rows", "By subsection"], body))

    print("\n**Investigation status by remediation status, all rows.**\n")
    print(cross(rows, INV, lambda r: r["inv"], REM, lambda r: r["rem"], "Investigation \\ Remediation"))

    print("\n**Group by investigation status.**\n")
    print(cross(rows, GROUPS, lambda r: r["group"], INV, lambda r: r["inv"], "Group \\ Investigation"))

    print("\n**Group by remediation status.**\n")
    print(cross(rows, GROUPS, lambda r: r["group"], REM, lambda r: r["rem"], "Group \\ Remediation"))

    new = [r for r in rows if r["group"] == "Newly discovered"]
    print("\n**Newly discovered rows, by the group their statuses would give.**\n")
    print(table(["Group by rule", "Rows", "IDs"],
                [[g, sum(1 for r in new if r["rule"] == g), ", ".join(r["id"] for r in new if r["rule"] == g)]
                 for g in GROUPS[:3]]))

    def ids(pred):
        sel = [r["id"] for r in rows if pred(r)]
        return f"{len(sel)} rows: " + "; ".join(sel) if sel else "0 rows"

    print("\n**Selections by status rule.**\n")
    print("- Confirmed by an independent party and not mitigated (investigation is an independent re-run or an "
          "independent source reading; remediation is built-unverified, proposed only, or none): "
          + ids(lambda r: r["inv"] in INDEPENDENT and r["rem"] in UNMITIGATED) + ".")
    print("- Confirmed by one party and not mitigated: "
          + ids(lambda r: r["inv"] == INV[2] and r["rem"] in UNMITIGATED) + ".")
    print("- Independent re-run with no measurement-log record (Basis says 'unlogged'): "
          + ids(lambda r: r["inv"] == INV[0] and "unlogged" in r["basis"]) + ".")
    print("- Mitigated and verified: " + ids(lambda r: r["rem"] == REM[0]) + ".")
    print("- Mitigation built, unverified: " + ids(lambda r: r["rem"] == REM[1]) + ".")


if __name__ == "__main__":
    main()
```
