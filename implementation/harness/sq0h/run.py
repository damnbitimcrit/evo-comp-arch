"""Benchmark runner: one command per experiment.

    cd implementation/harness && PYTHONPATH=. python3 -m sq0h.run experiments/<name>.json [--dry-run]

An experiment is a JSON spec (tunables: grid, warm-up, repetitions, seed,
confidence level, thread environment) plus a Python module that defines:

    setup(point, seed_seq) -> state                 # not timed; seeded
    measure(state, rep, rng) -> {name: float | [float]}  # one repetition (a list adds several samples)
    summarize_point(state) -> dict                  # optional: merged into each record's detail
    describe(point, name, spec) -> dict | None      # record fields for output `name`:
        subject, metric, unit, cost, class, prototype_limit, notes, estimand
        ('median' default, 'proportion' for 0/1 outcomes), stopping (the
        interval's stopping rule; falls back to detail.stopping, then to the
        runner's default "n fixed in advance by the experiment spec")
    cite_records(point_detail, ids_by_output, summary_id)   # optional: fills
        the per-point summary's evidence citations once its id is known

For each grid point the runner: runs `setup`; runs `warmup` discarded
repetitions; runs `reps` measured repetitions inside a host-noise monitor;
computes a confidence interval per output (distribution-free for medians,
Clopper-Pearson for proportions); and appends one validated v1 record per
output to `evidence/measurement-log/exp-framework.jsonl`.

Reproducibility guards:
- thread-count variables from the spec are set before numpy loads (re-exec);
- installed versions must equal the pins (`--allow-unpinned` records them);
- the harness tree must be committed (`--allow-dirty` records it), so that
  the `command` + `sq0_commit` in each record reproduce it;
- seeds: numpy SeedSequence(master, spawn_key=(point_index,)) for setup and
  (point_index, rep) for repetitions; all recorded.
"""
from __future__ import annotations

import argparse
import importlib
import itertools
import json
import os
import shlex
import sys


def _ensure_env(spec_env: dict) -> None:
    missing = {k: v for k, v in spec_env.items() if os.environ.get(k) != v}
    if missing and os.environ.get("SQ0H_REEXEC") != "1":
        env = dict(os.environ, **missing, SQ0H_REEXEC="1")
        os.execve(sys.executable, [sys.executable, "-m", "sq0h.run", *sys.argv[1:]], env)


def _points(grid: dict) -> list[dict]:
    keys = list(grid)
    return [dict(zip(keys, vals)) for vals in itertools.product(*(grid[k] for k in keys))]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m sq0h.run")
    ap.add_argument("spec")
    ap.add_argument("--dry-run", action="store_true", help="measure and print records; append nothing")
    ap.add_argument("--allow-dirty", action="store_true")
    ap.add_argument("--allow-unpinned", action="store_true")
    ap.add_argument("--only", action="append", default=[], help="key=value filter on grid points (repeatable)")
    ap.add_argument("--reps", type=int, help="override (recorded in the command)")
    ap.add_argument("--no-calibrate", action="store_true", help="skip the before/after calibration kernel")
    a = ap.parse_args(argv)

    with open(a.spec) as f:
        spec = json.load(f)
    _ensure_env(spec.get("env", {}))

    import numpy as np  # after the thread environment is fixed

    from sq0h import hostinfo, stats
    from sq0h.mlog import writer

    mism = hostinfo.pin_mismatches()
    if mism and not a.allow_unpinned:
        print(f"refusing: versions differ from pins {mism}; install requirements.txt or pass --allow-unpinned",
              file=sys.stderr)
        return 3
    from sq0h import ba64
    ba64.check_fp_mode()

    mod = importlib.import_module(spec["module"])

    def _dirty_loaded() -> list[str]:
        """Loaded repository files (and the spec) that are not committed as they are."""
        return hostinfo.uncommitted(hostinfo.loaded_repo_files(extra=[a.spec]))

    bad = _dirty_loaded()
    dirty = bool(bad)
    if dirty and not (a.allow_dirty or a.dry_run):
        print("refusing: files this run loads are uncommitted or modified: " + ", ".join(bad) +
              "; commit them first (the record's command must reproduce at sq0_commit) or pass --allow-dirty",
              file=sys.stderr)
        return 3
    reps = a.reps or int(spec["reps"])
    warmup = int(spec.get("warmup", 0))
    level = float(spec.get("level", 0.95))
    master = int(spec["seed"])

    pts = _points(spec["grid"])
    filt = dict(kv.split("=", 1) for kv in a.only)
    sel = [(i, p) for i, p in enumerate(pts) if all(str(p.get(k)) == v for k, v in filt.items())]

    spec_rel = os.path.relpath(os.path.abspath(a.spec), os.path.join(hostinfo.repo_root(), "implementation", "harness"))
    env_prefix = " ".join(f"{k}={shlex.quote(v)}" for k, v in sorted(spec.get("env", {}).items()))
    cmd = f"cd implementation/harness && PYTHONPATH=. {env_prefix} python3 -m sq0h.run {shlex.quote(spec_rel)}"
    cmd += "".join(f" --only {shlex.quote(o)}" for o in a.only)
    if a.reps:
        cmd += f" --reps {a.reps}"
    if a.no_calibrate:
        cmd += " --no-calibrate"

    environment = hostinfo.environment(pin_mismatches=mism or {}, fp_mode="RN, gradual underflow (probed)")
    import hashlib
    with open(a.spec, "rb") as f:
        spec_sha = hashlib.sha256(f.read()).hexdigest()
    committed = not (dirty or a.dry_run)
    plan = {"id": spec["name"], "spec_path": "implementation/harness/" + spec_rel, "spec_sha256": spec_sha,
            "design": "fixed-n",
            "preregistration": {"commit": environment["sq0_commit"], "published": False,
                                "note": ("the spec and the code measured were committed at this commit before the run "
                                         "(the runner refuses an uncommitted tree); 'published' means pushed before the "
                                         "run, which the runner cannot see") if committed else
                                        "NOT preregistered: run from an uncommitted tree"}}
    written = []
    for idx, point in sel:
        ss_setup = np.random.SeedSequence(master, spawn_key=(idx,))
        state = mod.setup(point, ss_setup)
        for w in range(warmup):
            mod.measure(state, -1 - w, np.random.default_rng(np.random.SeedSequence(master, spawn_key=(idx, 10**6 + w))))
        mon = stats.NoiseMonitor().start(calibrate=not a.no_calibrate)
        samples: dict[str, list[float]] = {}
        for r in range(reps):
            rng = np.random.default_rng(np.random.SeedSequence(master, spawn_key=(idx, r)))
            out = mod.measure(state, r, rng)
            for k, v in out.items():
                if isinstance(v, (list, tuple)):
                    samples.setdefault(k, []).extend(float(x) for x in v)
                else:
                    samples.setdefault(k, []).append(float(v))
        first_time = next((v for k, v in samples.items() if k.startswith("t_")), None)
        noise = mon.stop(first_time)
        point_detail = mod.summarize_point(state) if hasattr(mod, "summarize_point") else {}
        if hasattr(mod, "teardown"):
            mod.teardown(state)
        late = _dirty_loaded()
        if late and not (a.allow_dirty or a.dry_run):
            print("refusing to append: files loaded during the run are uncommitted or modified: " + ", ".join(late),
                  file=sys.stderr)
            return 3
        point_ids = []
        ids_by_output: dict[str, str] = {}

        for name, xs in samples.items():
            desc = mod.describe(point, name, spec)
            if desc is None:
                continue
            est = desc.pop("estimand", "median")
            stopping = desc.pop("stopping", None) or (desc.get("detail") or {}).get("stopping")
            s = stats.summarize(xs)
            s["warmup"] = warmup
            if len(xs) <= int(spec.get("keep_samples_up_to", 200)):
                s["samples"] = xs
            if est == "proportion":
                k = int(round(sum(xs)))
                ci = stats.proportion_ci(k, len(xs), level, sides=desc.pop("sides", "two"))
                value = k / len(xs)
                s["successes"] = k
            else:
                ci = stats.median_ci(xs, level)
                value = s["median"]
            if ci is None:
                print(f"skip {name} at {point}: n={len(xs)} too small for a {level:.0%} interval", file=sys.stderr)
                continue
            rec = {
                "subject": desc.pop("subject"),
                "metric": desc.pop("metric"),
                "value": value,
                "unit": desc.pop("unit"),
                "uncertainty": ci.uncertainty(stopping) if stopping else ci.uncertainty(),
                "class": desc.pop("class", "measured"),
                "command": cmd,
                "environment": environment,
                "stats": s,
                "noise": noise,
                "seeds": {"master": master, "scheme": "numpy SeedSequence(master, spawn_key=(point_index,)) for setup; (point_index, rep) per repetition; (point_index, 10**6 + w) per warm-up",
                          "point_index": idx, "numpy": np.__version__},
                "detail": {"experiment": spec["name"], "point": point, "output": name,
                           **({"point_summary": "the next record after this point's outputs"} if point_detail else {}),
                           **desc.pop("detail", {})},
            }
            rec["plan"] = plan
            for k in ("cost", "prototype_limit", "notes", "refs"):
                if k in desc:
                    rec[k] = desc.pop(k)
            full = writer.append(rec, dry_run=a.dry_run)
            written.append(full)
            point_ids.append(full["id"])
            ids_by_output[name] = full["id"]
            ci_s = f"[{ci.lo:.4g}, {ci.hi:.4g}]"
            print(f"{full['id']}{' (dry)' if a.dry_run else ''}  {spec['name']} {point} {name}: "
                  f"{value:.4g} {rec['unit']} {ci_s} {noise['verdict']}", flush=True)
        if point_detail:
            # One summary record per point carries the point's tallies and evidence,
            # instead of copying them into every output record; it cites the outputs.
            # Default citation: every output id of the point. An experiment whose
            # evidence entries should cite the summary record itself (which holds
            # their counts) defines cite_records; it runs once the id is known.
            for ev in point_detail.get("correlation_evidence", []) or []:
                if isinstance(ev, dict):
                    ev["records"] = list(point_ids)
            finalize = None
            if hasattr(mod, "cite_records"):
                def finalize(rec, _ids=dict(ids_by_output)):
                    mod.cite_records(rec["detail"], _ids, rec["id"])
            summary = {
                "subject": f"per-point summary of experiment {spec['name']} at {point}: tallies and evidence "
                           f"behind the records it cites",
                "metric": "repetitions at this point", "value": reps, "unit": "repetitions",
                "uncertainty": {"kind": "exact"}, "class": "measured", "command": cmd,
                "environment": environment, "noise": noise,
                "seeds": {"master": master, "point_index": idx, "numpy": np.__version__},
                "detail": {"experiment": spec["name"], "point": point, **point_detail},
                "refs": point_ids, "plan": plan,
            }
            full = writer.append(summary, dry_run=a.dry_run, finalize=finalize)
            written.append(full)
            print(f"{full['id']}{' (dry)' if a.dry_run else ''}  {spec['name']} {point} point summary "
                  f"(cites {len(point_ids)} records)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
