"""Reading the measurement log, v0 and v1, and the v0 -> v1 migration view.

The log is append-only. Nothing here rewrites a record. A v0 record is read
as it was written and *normalized on read* into the v1 view; whether its
uncertainty has a sound v1 meaning is reported, never assumed.
"""
from __future__ import annotations

import glob
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

SCHEMA_V0 = "measurement-log/0"
SCHEMA_V1 = "measurement-log/1"
SCHEMAS = (SCHEMA_V0, SCHEMA_V1)

ID_RE = re.compile(r"^M-(?P<tag>[a-z0-9]+(?:-[a-z0-9]+)*)-(?P<num>[0-9]{4,})$")


def repo_root(start: str | None = None) -> str:
    env = os.environ.get("SQ0_ROOT")
    if env:
        return os.path.abspath(env)
    d = os.path.abspath(start or os.path.dirname(__file__))
    while True:
        if os.path.isdir(os.path.join(d, ".git")) or os.path.isfile(os.path.join(d, ".git")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            raise RuntimeError("cannot find the sq0 repository root; set SQ0_ROOT")
        d = parent


def default_log_dir() -> str:
    return os.path.join(repo_root(), "evidence", "measurement-log")


@dataclass
class Entry:
    path: str
    line: int                       # 1-based
    raw: str
    record: dict | None = None
    parse_error: str | None = None

    @property
    def file_tag(self) -> str:
        return os.path.splitext(os.path.basename(self.path))[0]


def read_file(path: str) -> list[Entry]:
    out: list[Entry] = []
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            s = line.rstrip("\n")
            if not s.strip():
                continue
            e = Entry(path=path, line=i, raw=s)
            try:
                r = json.loads(s)
                if not isinstance(r, dict):
                    e.parse_error = "line is not a JSON object"
                else:
                    e.record = r
            except json.JSONDecodeError as ex:
                e.parse_error = f"invalid JSON: {ex}"
            out.append(e)
    return out


def log_files(paths: Iterable[str] | None = None) -> list[str]:
    """Expand directories into their *.jsonl files; default: this repo's log."""
    paths = list(paths or [default_log_dir()])
    files: list[str] = []
    for p in paths:
        if os.path.isdir(p):
            files.extend(sorted(glob.glob(os.path.join(p, "*.jsonl"))))
        else:
            files.append(p)
    return files


def read_all(paths: Iterable[str] | None = None) -> list[Entry]:
    entries: list[Entry] = []
    for f in log_files(paths):
        entries.extend(read_file(f))
    return entries


# ----------------------------------------------------------------------------
# v0 -> v1 migration (normalize on read)
# ----------------------------------------------------------------------------

#: v0 uncertainty kinds seen in the log on 2026-11-30 and what v1 makes of them.
#: "sound" means the v0 record carries enough to state a v1 bound with the
#: same meaning; "dispersion" means it describes spread of runs, which v1
#: keeps in `stats` and which is not a bound on anything.
V0_KIND_MAP = {
    "exact": "sound",
    "interval.abs": "ambiguous",     # v0 never said whether lo/hi bound the value or describe spread
    "stddev": "dispersion",
    "sample": "dispersion",
    "range": "dispersion",
    "relative-spread": "dispersion",
    "single run": "none",
    "unstated": "none",
}


@dataclass
class View:
    """A record in v1 shape, with what the migration could and could not carry."""
    record: dict
    schema: str
    bound: dict | None                       # v1 uncertainty, or None if no sound bound
    stats: dict | None
    migration: str = ""                      # empty for v1 records
    flags: list[str] = field(default_factory=list)

    def __getitem__(self, k: str) -> Any:
        return self.record.get(k)


def normalize(rec: dict) -> View:
    schema = rec.get("schema")
    if schema == SCHEMA_V1:
        return View(record=rec, schema=schema, bound=rec.get("uncertainty"), stats=rec.get("stats"))
    u = rec.get("uncertainty") if isinstance(rec.get("uncertainty"), dict) else {}
    kind = u.get("kind")
    status = V0_KIND_MAP.get(kind, "unrecognized")
    stats: dict[str, Any] | None = None
    bound: dict | None = None
    flags: list[str] = []
    if status == "sound":
        bound = {"kind": "exact"}
        if rec.get("class") == "measured" and isinstance(rec.get("value"), float) and not float(rec["value"]).is_integer():
            flags.append("v0 'exact' on a measured non-integer value")
    elif status == "ambiguous":
        bound = {"kind": "abs.interval", "lo": u.get("lo"), "hi": u.get("hi"), "derivation": "claimed",
                 "note": "v0 interval.abs: meaning (bound vs spread) unspecified in v0"}
        note = (u.get("note") or "").lower()
        if any(w in note for w in ("interquartile", "iqr", "range of", "min", "max", "spread")):
            flags.append("v0 interval.abs whose note describes dispersion, not a bound")
    if status in ("dispersion", "none", "ambiguous", "unrecognized"):
        s: dict[str, Any] = {}
        for k_from, k_to in (("n", "n"), ("sd", "sd"), ("stddev", "sd"), ("min", "min"), ("max", "max"),
                             ("low", "min"), ("high", "max")):
            if k_from in u and isinstance(u[k_from], (int, float)):
                s[k_to] = u[k_from]
        if kind == "stddev" and "value" in u:
            s["sd"] = u["value"]
        stats = s or None
    mig = {
        "sound": "v0 exact -> v1 exact",
        "ambiguous": "v0 interval.abs -> v1 abs.interval, derivation 'claimed' (v0 meaning unspecified)",
        "dispersion": f"v0 '{kind}' is dispersion of runs -> v1 stats; no bound",
        "none": f"v0 '{kind}' states no bound",
        "unrecognized": f"v0 kind {kind!r} not in v0 README or the 2026-11-30 survey",
    }[status]
    return View(record=rec, schema=schema or "?", bound=bound, stats=stats, migration=mig, flags=flags)


def latest(views: list[View]) -> list[View]:
    """Drop every record that a later record supersedes (chains followed)."""
    superseded = {v.record.get("supersedes") for v in views if v.record.get("supersedes")}
    return [v for v in views if v.record.get("id") not in superseded]
