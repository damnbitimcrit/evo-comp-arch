"""Blind spot B5: invalid measurement-log records the validator accepts.

Takes a real record (M-exp-framework-0115, the n=8 unsound rate of
x-sq0h.rigal-gaches-dot2, which carries a plan block), plants one defect at a time, and runs the validator's
own check_record (in memory; nothing is appended), then the whole-log checks
on a scratch copy of the log with one record deleted or edited. A probe
"passes undetected" when it yields no finding at level `error` (warnings are
listed too).

    cd implementation/harness && PYTHONPATH=. python3 \
        docs/challenges/harness-blind-spots/validator_probe.py [scratch_dir]

Unlogged; writes only into scratch_dir (default: a temporary directory).
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile

from sq0h.mlog import validate as V
from sq0h.mlog.core import Entry, default_log_dir


def load(rid):
    with open(os.path.join(default_log_dir(), "exp-framework.jsonl")) as f:
        for line in f:
            r = json.loads(line)
            if r["id"] == rid:
                return r
    raise KeyError(rid)


def findings(rec):
    fs = V.check_record(Entry(path="exp-framework.jsonl", line=1, raw="", record=rec))
    return [f"{f.level}:{f.code}" for f in fs]


def main(scratch):
    base = load("M-exp-framework-0115")
    N = base["stats"]["n"]
    probes = {}

    def probe(name, mut):
        r = copy.deepcopy(base)
        mut(r)
        probes[name] = findings(r)

    probe("(unmodified)", lambda r: None)
    probe(f"value != successes/n (value 0, successes 50 of {N})",
          lambda r: r["stats"].update(successes=50))
    probe(f"CI not Clopper-Pearson for (k, n): hi = 1e-9 with k = 0, n = {N}",
          lambda r: r["uncertainty"].update(hi=1e-9))
    probe(f"stats.n != uncertainty.n ({N} vs 12)", lambda r: r["stats"].update(n=12))
    probe("level stated 0.95, interval is the 50% one",
          lambda r: r["uncertainty"].update(hi=1 - 0.5 ** (1 / N)))
    probe("stopping 'not fixed in advance'", lambda r: r["uncertainty"].update(stopping="not fixed in advance"))
    probe("stopping 'optional stopping, fixed after peeking'",
          lambda r: r["uncertainty"].update(stopping="optional stopping, fixed after peeking"))
    probe("environment.worktree_dirty = true", lambda r: r["environment"].update(worktree_dirty=True))
    probe("sq0_commit names no existing commit", lambda r: r["environment"].update(sq0_commit="0" * 40))
    probe("preregistration commit != sq0_commit", lambda r: r["plan"]["preregistration"].update(commit="f" * 40))
    probe("spec_sha256 of another file", lambda r: r["plan"].update(spec_sha256="0" * 64))
    probe("command that reproduces nothing ('true')", lambda r: r.update(command="true"))
    probe("noise verdict 'noisy' on a time record", lambda r: r.update(noise={"verdict": "noisy", "checks": {}}))
    probe("class 'computed' for a sampled rate", lambda r: r.update({"class": "computed"}))
    probe("writer version 9.9 vs environment harness sq0h 0.1.1",
          lambda r: r["writer"].update(version="9.9"))
    probe("pin mismatch recorded (numpy 1.0 vs pinned 2.5.3)",
          lambda r: r["environment"].update(pin_mismatches={"numpy": {"pinned": "2.5.3", "found": "1.0"}}))
    probe("estimand 'proportion' with sides 'two' but a one-sided bound", lambda r: r["uncertainty"].update(sides="two"))
    probe("date in the past relative to the commit (1999-01-01)", lambda r: r.update(date="1999-01-01"))

    # whole-log checks on a scratch copy
    src = os.path.join(default_log_dir(), "exp-framework.jsonl")
    with open(src) as f:
        lines = f.readlines()
    os.makedirs(scratch, exist_ok=True)
    out = {}
    for name, edit in (
            ("delete one record (M-exp-framework-0067, the 1.0 false-alarm rate)",
             lambda ls: [l for l in ls if '"M-exp-framework-0067"' not in l]),
            ("edit a value in place (0067: 1.0 -> 0.0)",
             lambda ls: [l.replace('"value": 1.0', '"value": 0.0', 1) if '"M-exp-framework-0067"' in l else l
                         for l in ls]),
            ("append a second run of the same plan and point (selective reporting possible)",
             lambda ls: ls + [ls[-1].replace('"M-exp-framework-0132"', '"M-exp-framework-0133"')])):
        p = os.path.join(scratch, name.split(" (")[0].replace(" ", "_"))
        os.makedirs(p, exist_ok=True)
        fp = os.path.join(p, "exp-framework.jsonl")
        with open(fp, "w") as f:
            f.writelines(edit(list(lines)))
        fs, summ = V.validate([fp])
        out[name] = {"errors": summ["errors"], "warnings": summ["warnings"],
                     "error_codes": sorted({f.code for f in fs if f.level == "error"})}
    fs0, s0 = V.validate([src])
    res = {"record_probes": {k: {"undetected": not any(x.startswith("error") for x in v), "findings": v}
                             for k, v in probes.items()},
           "log_probes": out, "unmodified_log": {"errors": s0["errors"], "warnings": s0["warnings"]}}
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
