"""Appending v1 records to this session's log, validated before they are written.

A record that fails the v1 rules is refused: nothing invalid enters the log
through this writer. IDs are allocated under an exclusive file lock.
"""
from __future__ import annotations

import fcntl
import json
import os
from datetime import datetime, timezone

from sq0h import TAG, __version__
from sq0h.mlog.core import ID_RE, SCHEMA_V1, Entry, default_log_dir
from sq0h.mlog.validate import check_record


class InvalidRecord(ValueError):
    pass


def log_path(tag: str = TAG) -> str:
    return os.environ.get("SQ0_MLOG_PATH") or os.path.join(default_log_dir(), f"{tag}.jsonl")


def append(rec: dict, *, tag: str = TAG, path: str | None = None, dry_run: bool = False,
           finalize=None) -> dict:
    """Fill the bookkeeping fields, validate, append. Returns the full record.

    `finalize(rec)`, if given, is called once the record's id is allocated
    (under the log lock) and before it is validated and written, so that a
    record can cite its own id (the runner's `cite_records` hook)."""
    path = path or log_path(tag)
    now = datetime.now(timezone.utc)
    rec = dict(rec)
    rec.setdefault("schema", SCHEMA_V1)
    rec["workstream"] = tag
    rec.setdefault("date", now.date().isoformat())
    rec.setdefault("time", now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    if "writer" not in rec:
        from sq0h.hostinfo import sq0_commit
        rec["writer"] = {"tool": "sq0h", "version": __version__, "commit": sq0_commit()}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "r" if dry_run and os.path.exists(path) else "a+"
    if dry_run and not os.path.exists(path):
        last = 0
        rec["id"] = f"M-{tag}-{last + 1:04d}"
        if finalize is not None:
            finalize(rec)
        _check(rec, path)
        return rec
    with open(path, mode, encoding="utf-8") as f:
        if not dry_run:
            fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            last = 0
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    m = ID_RE.match(json.loads(line).get("id", ""))
                except json.JSONDecodeError:
                    continue
                if m:
                    last = max(last, int(m.group("num")))
            rec["id"] = f"M-{tag}-{last + 1:04d}"
            # Keep the field order readable: identity first.
            order = ["schema", "id", "date", "time", "workstream", "subject", "metric", "value", "unit",
                     "uncertainty", "class", "command", "environment"]
            rec = {k: rec[k] for k in order if k in rec} | {k: v for k, v in rec.items() if k not in order}
            if finalize is not None:
                finalize(rec)
            _check(rec, path)
            if not dry_run:
                f.seek(0, os.SEEK_END)
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
        finally:
            if not dry_run:
                fcntl.flock(f, fcntl.LOCK_UN)
    return rec


def _check(rec: dict, path: str) -> None:
    e = Entry(path=path, line=0, raw="", record=rec)
    errs = [f for f in check_record(e) if f.level == "error"]
    if errs:
        raise InvalidRecord("; ".join(f"{f.code}: {f.message}" for f in errs))
