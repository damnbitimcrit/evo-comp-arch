"""Query tool and cost-model view over the union of all session logs."""
from __future__ import annotations

import json
import re
from collections import defaultdict

from sq0h.mlog.core import View, latest, normalize, read_all


def fmt_num(x) -> str:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return str(x)
    if isinstance(x, int):
        return str(x)
    if x == 0:
        return "0"
    a = abs(x)
    if 1e-3 <= a < 1e6:
        return f"{x:.4g}"
    return f"{x:.3e}"


def bound_summary(v: View) -> str:
    u = v.bound
    if u is None:
        return f"no bound ({v.migration})" if v.migration else "no bound"
    k = u.get("kind")
    d = u.get("derivation", "")
    if k == "exact":
        return "exact"
    if k in ("abs", "rel"):
        return f"{k} ±{fmt_num(u.get('eps'))} ({d})"
    if k == "abs.interval":
        return f"[{fmt_num(u.get('lo'))}, {fmt_num(u.get('hi'))}] ({d})"
    if k == "ci":
        lvl = u.get("level", 0)
        return f"[{fmt_num(u.get('lo'))}, {fmt_num(u.get('hi'))}] {lvl:.0%} CI {u.get('estimand')} ({u.get('method')}, n={u.get('n')})"
    if k in ("prob.abs", "prob.rel"):
        return f"{k} ±{fmt_num(u.get('eps'))} w.p. ≥ 1-{fmt_num(u.get('delta'))} ({d})"
    return k or "?"


def load_views(paths=None, include_superseded: bool = False) -> list[View]:
    views = [normalize(e.record) for e in read_all(paths) if e.record]
    return views if include_superseded else latest(views)


def select(views: list[View], *, ids=None, workstream=None, metric=None, subject=None, cls=None,
           schema=None, mix=None, workload=None, has_cost=False) -> list[View]:
    out = []
    for v in views:
        r = v.record
        if ids and r.get("id") not in ids:
            continue
        if workstream and r.get("workstream") != workstream:
            continue
        if metric and not re.search(metric, str(r.get("metric", "")), re.I):
            continue
        if subject and not re.search(subject, str(r.get("subject", "")), re.I):
            continue
        if cls and r.get("class") != cls:
            continue
        if schema and not str(r.get("schema", "")).endswith("/" + str(schema)):
            continue
        c = r.get("cost") or {}
        if has_cost and not c:
            continue
        if mix and not re.search(mix, str(c.get("mix", "")), re.I):
            continue
        if workload and not re.search(workload, str(c.get("workload", "")), re.I):
            continue
        out.append(v)
    return out


def table(views: list[View], width: int = 60) -> str:
    rows = ["| id | metric | value | bound | subject |", "|---|---|---|---|---|"]
    for v in views:
        r = v.record
        val = r.get("value")
        sval = (fmt_num(val) if not isinstance(val, (dict, list)) else json.dumps(val))[:40]
        subj = str(r.get("subject", ""))
        subj = subj if len(subj) <= width else subj[: width - 1] + "…"
        rows.append(f"| {r.get('id')} | {r.get('metric')} | {sval} {r.get('unit')} | {bound_summary(v)} | {subj} |")
    return "\n".join(rows)


# ----------------------------------------------------------------------------
# Cost-model view
# ----------------------------------------------------------------------------

QUANTITIES = ("time", "energy_proxy", "accuracy_forward", "accuracy_backward", "memory", "bytes", "iterations", "ratio", "rate")
COMPONENTS = ("compute", "conversion", "switching", "contract", "verification", "total")


def cost_model(views: list[View]) -> dict:
    """Group records by (mix, workload, size) -> {quantity/component: cell}.

    A cell keeps the value, its unit, its bound and the record id, so that
    every number in the cost model traces to a record and its command.
    Only v1 records carry `cost`; v0 records cannot enter the cost model.
    """
    groups: dict[tuple, dict] = defaultdict(dict)
    for v in views:
        c = v.record.get("cost")
        if not c:
            continue
        size = ",".join(f"{k}={fmt_num(x)}" for k, x in sorted((c.get("size") or {}).items()))
        key = (c["mix"], c["workload"], size, c["workload_set"])
        cell_key = f"{c['quantity']}/{c['component']}"
        cell = {"value": v.record.get("value"), "unit": v.record.get("unit"),
                "bound": bound_summary(v), "id": v.record.get("id")}
        if cell_key in groups[key]:
            # several records for one cell: keep all, the newest last
            prev = groups[key][cell_key]
            groups[key][cell_key] = (prev if isinstance(prev, list) else [prev]) + [cell]
        else:
            groups[key][cell_key] = cell
    return {" | ".join(k): v for k, v in sorted(groups.items())}


def cost_model_markdown(views: list[View]) -> str:
    cm = cost_model(views)
    if not cm:
        return "(no v1 records with a `cost` block)"
    cols = sorted({ck for g in cm.values() for ck in g},
                  key=lambda s: (QUANTITIES.index(s.split("/")[0]) if s.split("/")[0] in QUANTITIES else 99,
                                 COMPONENTS.index(s.split("/")[1]) if s.split("/")[1] in COMPONENTS else 99))
    lines = ["| mix | workload | size | set | " + " | ".join(cols) + " |",
             "|---|---|---|---|" + "---|" * len(cols)]
    for key, g in cm.items():
        mix, wl, size, ws = key.split(" | ")
        cells = []
        for ck in cols:
            c = g.get(ck)
            if c is None:
                cells.append("")
                continue
            c = c[-1] if isinstance(c, list) else c
            cells.append(f"{fmt_num(c['value'])} {c['unit']} [{c['id']}]")
        lines.append(f"| {mix} | {wl} | {size} | {ws} | " + " | ".join(cells) + " |")
    return "\n".join(lines)
