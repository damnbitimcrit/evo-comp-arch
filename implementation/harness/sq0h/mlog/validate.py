"""Validator for the measurement log (v1 rules, and v0 rules for v0 records).

Rejects (level `error`) any record without a command, an environment or an
uncertainty bound, plus structural and identity errors. Quality problems that
do not make a record unusable are `warning`s. Errors on a record that a later
record supersedes are reported at level `superseded`: the record stays in the
append-only log, and its correction is the later record.

Usage: python3 -m sq0h.mlog validate [paths...] [--json] [--quiet]
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from datetime import date, timedelta

from sq0h.mlog.core import (ID_RE, SCHEMA_V0, SCHEMA_V1, V0_KIND_MAP, Entry,
                            normalize, read_all, repo_root)

PLACEHOLDER_COMMANDS = {"", "n/a", "na", "none", "-", "see above", "same", "as above", "tbd", "todo", "unknown"}
BACKREF_SUBJECTS = {"same", "as above", "ditto", "see above", "same as above", "idem"}
TIME_UNITS = {"s", "ms", "us", "µs", "ns", "min", "h"}

_V1_VALIDATOR = None


def _v1_validator():
    global _V1_VALIDATOR
    if _V1_VALIDATOR is None:
        from jsonschema import Draft202012Validator
        path = os.path.join(repo_root(), "evidence", "measurement-log", "schema", "v1.json")
        with open(path) as f:
            schema = json.load(f)
        Draft202012Validator.check_schema(schema)
        _V1_VALIDATOR = Draft202012Validator(schema)
    return _V1_VALIDATOR


KIND_DEF = {"exact": "u_exact", "abs": "u_abs", "rel": "u_abs", "abs.interval": "u_interval", "ci": "u_ci",
            "prob.abs": "u_prob", "prob.rel": "u_prob", "dist.moments": "u_moments"}


def _uncertainty_errors(u) -> list[str]:
    """Specific reasons an `uncertainty` object fails, dispatched on its kind."""
    if not isinstance(u, dict):
        return ["not an object"]
    k = u.get("kind")
    if k not in KIND_DEF:
        return [f"kind {k!r} is not a v1 bound kind ({', '.join(sorted(KIND_DEF))}); "
                "a record without a bound is not accepted"]
    from jsonschema import Draft202012Validator
    v = _v1_validator()
    sub = dict(v.schema["$defs"][KIND_DEF[k]])
    sub["$defs"] = v.schema["$defs"]
    return [e.message[:300] for e in Draft202012Validator(sub).iter_errors(u)] or ["does not match its kind"]


@dataclass
class Finding:
    level: str          # 'error' | 'warning' | 'superseded'
    code: str
    path: str
    line: int
    id: str
    message: str

    def as_dict(self) -> dict:
        return self.__dict__.copy()

    def __str__(self) -> str:
        rel = os.path.relpath(self.path)
        return f"{self.level:10s} {self.code:22s} {rel}:{self.line} {self.id or '-'}: {self.message}"


def _has_command(cmd) -> bool:
    if isinstance(cmd, str):
        return cmd.strip().lower() not in PLACEHOLDER_COMMANDS
    if isinstance(cmd, list):
        return len(cmd) > 0 and all(isinstance(c, str) and c.strip() for c in cmd) and \
            not all(c.strip().lower() in PLACEHOLDER_COMMANDS for c in cmd)
    return False


def _has_environment(env, strict: bool) -> tuple[bool, str]:
    if isinstance(env, dict):
        if not env:
            return False, "environment is empty"
        if strict:
            if not str(env.get("host", "")).strip():
                return False, "environment.host missing"
            if not (env.get("sq0_commit") or env.get("repo_commit")):
                return False, "environment names no sq0 commit (sq0_commit or repo_commit)"
        return True, ""
    if isinstance(env, str) and env.strip():
        return (not strict), "environment is a string, v1 needs an object" if strict else ""
    return False, "environment missing"


def check_record(e: Entry, today: date | None = None) -> list[Finding]:
    today = today or date.today()
    out: list[Finding] = []

    def add(level, code, msg, rid=""):
        out.append(Finding(level, code, e.path, e.line, rid, msg))

    if e.parse_error:
        add("error", "json", e.parse_error)
        return out
    r = e.record
    rid = str(r.get("id", ""))
    schema = r.get("schema")
    if schema not in (SCHEMA_V0, SCHEMA_V1):
        add("error", "schema", f"unknown schema {schema!r}", rid)
        return out
    v1 = schema == SCHEMA_V1

    # --- identity -------------------------------------------------------
    m = ID_RE.match(rid)
    if not m:
        add("error", "id", "id does not match M-<tag>-NNNN", rid)
    else:
        if m.group("tag") != r.get("workstream"):
            add("error", "id-tag", f"id tag {m.group('tag')!r} != workstream {r.get('workstream')!r}", rid)
        if m.group("tag") != e.file_tag:
            add("error", "id-file", f"id tag {m.group('tag')!r} != file {e.file_tag!r}.jsonl", rid)

    # --- the three things every record must have -----------------------
    if not _has_command(r.get("command")):
        add("error", "no-command", "no reproducible command", rid)
    ok, why = _has_environment(r.get("environment"), strict=v1)
    if not ok:
        add("error", "no-environment", why, rid)

    if v1:
        for err in sorted(_v1_validator().iter_errors(r), key=lambda x: list(x.absolute_path)):
            where = "/".join(str(p) for p in err.absolute_path) or "(record)"
            if where == "uncertainty" and err.validator == "oneOf":
                for msg in _uncertainty_errors(r.get("uncertainty")):
                    add("error", "no-bound", f"uncertainty: {msg}", rid)
                continue
            code = "no-bound" if where.startswith("uncertainty") else "v1-schema"
            add("error", code, f"{where}: {err.message[:300]}", rid)
        u = r.get("uncertainty") if isinstance(r.get("uncertainty"), dict) else {}
        k = u.get("kind")
        if k in ("abs.interval", "ci"):
            lo, hi = u.get("lo"), u.get("hi")
            if isinstance(lo, (int, float)) and isinstance(hi, (int, float)):
                if not lo <= hi:
                    add("error", "interval", f"lo {lo} > hi {hi}", rid)
                val = r.get("value")
                if k == "ci" and u.get("estimand") in ("mean", "median", "proportion") and \
                        isinstance(val, (int, float)) and not isinstance(val, bool) and not lo <= val <= hi:
                    add("warning", "value-outside-ci", f"value {val} outside its own CI [{lo}, {hi}]", rid)
        if k == "ci":
            st = r.get("stats") or {}
            if u.get("estimand") == "proportion" and "successes" not in st:
                add("error", "rate-counts", "a rate needs its counts: stats.successes and stats.n (P-LOG-2)", rid)
            meth = str(u.get("method", "")).lower()
            sequential = any(w in meth for w in ("sequence", "sequential", "anytime", "cs-t", "seq-z", "e-value", "e-process"))
            if not sequential and "fixed" not in str(u.get("stopping", "")).lower():
                add("error", "stopping", "a fixed-n interval method needs a stopping rule fixed in advance; "
                    "otherwise use a sequential method (P-LOG-2, eca.spec.adaptive 4.6)", rid)
            if r.get("class") == "measured" and "plan" not in r:
                add("warning", "no-plan", "measured interval without a plan block (P-LOG-3)", rid)
        if str(r.get("subject", "")).strip().lower() in BACKREF_SUBJECTS:
            add("error", "subject", "subject refers to another record; v1 subjects are self-contained", rid)
        c = r.get("cost") or {}
        if c.get("quantity") == "time" and r.get("unit") not in TIME_UNITS:
            add("warning", "cost-unit", f"cost.quantity 'time' with unit {r.get('unit')!r}", rid)
    else:
        for f in ("id", "date", "workstream", "subject", "metric", "value", "unit", "uncertainty", "class"):
            if f not in r:
                add("error", "v0-missing", f"v0 field {f!r} missing", rid)
        if r.get("class") not in ("measured", "computed", "observed"):
            add("error", "v0-class", f"class {r.get('class')!r}", rid)
        u = r.get("uncertainty")
        if not isinstance(u, dict) or "kind" not in u:
            add("error", "no-bound", "uncertainty missing or has no kind", rid)
        else:
            status = V0_KIND_MAP.get(u["kind"], "unrecognized")
            if status == "none":
                add("error", "no-bound", f"uncertainty kind {u['kind']!r} states no bound (v0's own rule: every value carries a bound)", rid)
            elif status == "dispersion":
                add("warning", "v0-dispersion", f"uncertainty kind {u['kind']!r} describes spread of runs, not a bound; v1 has no bound for it", rid)
            elif status == "ambiguous":
                add("warning", "v0-ambiguous", "v0 interval.abs: whether lo/hi bound the value or describe spread is unspecified", rid)
            elif status == "unrecognized":
                add("warning", "v0-kind", f"uncertainty kind {u['kind']!r} is not one v0 documents", rid)
        if str(r.get("subject", "")).strip().lower() in BACKREF_SUBJECTS:
            add("warning", "subject", "subject refers to another record (not self-contained)", rid)

    # --- quality --------------------------------------------------------
    view = normalize(r)
    for fl in view.flags:
        add("warning", "migration-flag", fl, rid)
    d = r.get("date")
    try:
        dd = date.fromisoformat(str(d))
        if dd > today + timedelta(days=1):
            add("warning", "date", f"date {d} is in the future", rid)
    except ValueError:
        add("error", "date", f"date {d!r} is not ISO 8601", rid)
    val = r.get("value")
    if isinstance(val, float) and not math.isfinite(val):
        add("error", "value", "non-finite value", rid)
    return out


def validate(paths=None, today: date | None = None) -> tuple[list[Finding], dict]:
    entries = read_all(paths)
    findings: list[Finding] = []
    by_file: dict[str, list[Entry]] = {}
    for e in entries:
        by_file.setdefault(e.path, []).append(e)
        findings.extend(check_record(e, today))

    # ids: unique across the union, increasing within each file
    seen: dict[str, Entry] = {}
    for path, es in by_file.items():
        last = -1
        for e in es:
            if not e.record:
                continue
            rid = str(e.record.get("id", ""))
            m = ID_RE.match(rid)
            if rid in seen:
                findings.append(Finding("error", "id-duplicate", e.path, e.line, rid,
                                        f"also at {os.path.relpath(seen[rid].path)}:{seen[rid].line}"))
            else:
                seen[rid] = e
            if m:
                num = int(m.group("num"))
                if num <= last:
                    findings.append(Finding("error", "id-order", e.path, e.line, rid, "id number does not increase"))
                last = max(last, num)

    superseded = {}
    for e in entries:
        if e.record and e.record.get("supersedes"):
            tgt = e.record["supersedes"]
            superseded[tgt] = e.record.get("id")
            if tgt == e.record.get("id"):
                findings.append(Finding("error", "supersedes", e.path, e.line, tgt, "record supersedes itself"))
            elif tgt not in seen:
                findings.append(Finding("warning", "supersedes", e.path, e.line, e.record.get("id", ""),
                                        f"supersedes {tgt}, which is not in the files read"))
    for f in findings:
        if f.level == "error" and f.id in superseded and f.code not in ("id-duplicate", "id-order", "json"):
            f.level = "superseded"
            f.message += f" (superseded by {superseded[f.id]})"

    summary = {
        "files": len(by_file),
        "records": sum(1 for e in entries if e.record),
        "v0": sum(1 for e in entries if e.record and e.record.get("schema") == SCHEMA_V0),
        "v1": sum(1 for e in entries if e.record and e.record.get("schema") == SCHEMA_V1),
        "errors": sum(1 for f in findings if f.level == "error"),
        "warnings": sum(1 for f in findings if f.level == "warning"),
        "superseded": sum(1 for f in findings if f.level == "superseded"),
        "records_with_errors": len({(f.path, f.line) for f in findings if f.level == "error"}),
    }
    return findings, summary
