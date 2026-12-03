from __future__ import annotations

import json
import os

import pytest

from sq0h.mlog import core, query
from sq0h.mlog.validate import validate
from sq0h.mlog.writer import InvalidRecord, append

GOOD = {
    "subject": "test subject that stands alone",
    "metric": "wall time",
    "value": 1.5,
    "unit": "s",
    "uncertainty": {"kind": "ci", "estimand": "median", "lo": 1.4, "hi": 1.6, "level": 0.95,
                    "method": "order-statistic", "n": 30, "stopping": "fixed", "derivation": "measured"},
    "class": "measured",
    "command": "python3 -m something",
    "environment": {"host": "test host", "sq0_commit": "0" * 40},
}


@pytest.fixture
def logdir(tmp_path, monkeypatch):
    d = tmp_path / "measurement-log"
    d.mkdir()
    monkeypatch.setenv("SQ0_MLOG_PATH", str(d / "exp-framework.jsonl"))
    return d


def test_writer_accepts_good_record(logdir):
    r = append(GOOD)
    assert r["id"] == "M-exp-framework-0001"
    r2 = append(GOOD)
    assert r2["id"] == "M-exp-framework-0002"
    f, s = validate([str(logdir)])
    assert s["errors"] == 0, [str(x) for x in f]


def test_writer_finalize_sees_own_id_and_is_validated(logdir):
    """The runner's cite_records hook: finalize runs after the id is allocated
    and before validation, so a record can cite its own id, and a finalize
    that breaks the record is refused like any other invalid record."""
    seen = []

    def cite(rec):
        seen.append(rec["id"])
        rec.setdefault("detail", {})["self_cite"] = rec["id"]

    r = append(GOOD, finalize=cite)
    assert seen == [r["id"]] == ["M-exp-framework-0001"]
    assert r["detail"]["self_cite"] == r["id"]
    with pytest.raises(InvalidRecord):
        append(GOOD, finalize=lambda rec: rec.pop("command"))
    assert append(GOOD)["id"] == "M-exp-framework-0002"   # the refused record took no id


@pytest.mark.parametrize("mut,code", [
    (lambda r: r.pop("command"), "no-command"),
    (lambda r: r.update(command="see above"), "no-command"),
    (lambda r: r.pop("environment"), "no-environment"),
    (lambda r: r.update(environment={"host": "h"}), "no-environment"),
    (lambda r: r.pop("uncertainty"), "uncertainty"),
    (lambda r: r.update(uncertainty={"kind": "unknown"}), "uncertainty"),
    (lambda r: r.update(uncertainty={"kind": "unstated", "n": 3}), "uncertainty"),
    (lambda r: r.update(uncertainty={"kind": "ci", "estimand": "median", "lo": 1, "hi": 2, "level": 0.95,
                                     "method": "x", "n": 3, "derivation": "measured"}), "stopping"),
    (lambda r: r.update(subject="same"), "subject"),
])
def test_writer_refuses(logdir, mut, code):
    r = json.loads(json.dumps(GOOD))
    mut(r)
    with pytest.raises(InvalidRecord) as e:
        append(r)
    assert code in str(e.value) or "required" in str(e.value)


def _write(path, recs):
    with open(path, "w") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")


def test_v0_records_read_and_classified(tmp_path):
    base = {"schema": "measurement-log/0", "date": "2026-11-30", "workstream": "wp1", "subject": "s",
            "metric": "m", "value": 1.0, "unit": "s", "class": "measured", "command": "c",
            "environment": {"host": "h"}}
    recs = [dict(base, id="M-wp1-0001", uncertainty={"kind": "exact"}),
            dict(base, id="M-wp1-0002", uncertainty={"kind": "unstated", "n": 3, "stddev": 0.1}),
            dict(base, id="M-wp1-0003", uncertainty={"kind": "interval.abs", "lo": 0.9, "hi": 1.1,
                                                     "note": "interquartile range of 5 repetitions"}),
            dict(base, id="M-wp1-0004", uncertainty={"kind": "unstated"}, supersedes=None)]
    recs[3].pop("supersedes")
    recs.append(dict(base, id="M-wp1-0005", uncertainty={"kind": "exact"}, supersedes="M-wp1-0004"))
    p = tmp_path / "wp1.jsonl"
    _write(p, recs)
    f, s = validate([str(p)])
    levels = {(x.id, x.code): x.level for x in f}
    assert levels[("M-wp1-0002", "no-bound")] == "error"
    assert levels[("M-wp1-0004", "no-bound")] == "superseded"
    assert levels[("M-wp1-0003", "v0-ambiguous")] == "warning"
    assert s["errors"] == 1
    v = core.normalize(recs[1])
    assert v.bound is None and v.stats == {"n": 3, "sd": 0.1}
    v3 = core.normalize(recs[2])
    assert v3.bound["kind"] == "abs.interval" and v3.flags


def test_identity_rules(tmp_path):
    r = dict(GOOD, schema="measurement-log/1", id="M-formal-0002", date="2026-11-30", workstream="formal")
    r2 = dict(r, id="M-formal-0001")
    r3 = dict(r, id="M-wp1-0003")
    p = tmp_path / "formal.jsonl"
    _write(p, [r, r2, r3])
    f, s = validate([str(p)])
    codes = {x.code for x in f if x.level == "error"}
    assert {"id-order", "id-tag", "id-file"} <= codes


def test_costview_groups(logdir):
    for comp, val in (("compute", 10.0), ("verification", 3.0)):
        append(dict(GOOD, value=val, cost={"mix": "m1", "workload": "w1", "workload_set": "dev",
                                           "quantity": "time", "component": comp, "size": {"n": 8}}))
    views = query.select(query.load_views([str(logdir)]), has_cost=True)
    cm = query.cost_model(views)
    (key, cells), = cm.items()
    assert set(cells) == {"time/compute", "time/verification"}
    assert "time/verification" in query.cost_model_markdown(views)
