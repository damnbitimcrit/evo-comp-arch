"""Run every encoding (baselines + candidates/*/codec.py) over every workload.

    python3 evidence/scripts/formal_xf_economy/bench.py [--only W1,W9] [--candidates a,b] [--no-baselines]
                                                        [--reps N] [--no-validate] [--parts] [--json OUT]

For each workload, first check that it is valid eca.xf draft.2 (baselines.validate: the inline stream
decodes under the reference reader to exactly the same rich values); a workload that is not is
reported and skipped, because no encoding could be judged on it.

For each (encoding, workload): encode a private deep copy of the values, decode, and check the decoded
values equal the pristine source exactly under the strict rich form (semantics.same: every child
record, floats by bit pattern). Report total bytes, metadata bytes (total - payload), metadata bytes
per value, and median encode/decode time (pure Python: a prototype limit; compare bytes first).

An encoding that fails the check is reported LOSSY, with the fields that differ (positions folded,
with how many values differ in each) and the first differing value; its numbers are not comparable.
A crash in encode or decode is LOSSY too. With --parts, an encoding that is LOSSY on a workload that
has parts (workloads.PARTS: W9's five families, W10's eleven reviewer corpora) is rerun on each part
alone, so the report says which corpora it fails and why. A candidate that is LOSSY is information,
not a harness failure. A baseline that is LOSSY is a harness bug: the exit status is then 1 (also for an invalid
workload), else 0.
"""
import argparse
import copy
import importlib.util
import json
import lzma
import os
import statistics
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import baselines  # noqa: E402
import semantics as S  # noqa: E402
import workloads as W  # noqa: E402


def load_candidates(only=None):
    out = []
    cdir = os.path.join(HERE, "candidates")
    for name in sorted(os.listdir(cdir)):
        p = os.path.join(cdir, name, "codec.py")
        if not os.path.exists(p) or (only and name not in only):
            continue
        spec = importlib.util.spec_from_file_location(f"cand_{name}", p)
        mod = importlib.util.module_from_spec(spec)
        sys.path.insert(0, os.path.dirname(p))
        spec.loader.exec_module(mod)
        sys.path.pop(0)
        out.append(mod)
    return out


def timed(fn, reps):
    ts, res = [], None
    for _ in range(reps):
        t0 = time.perf_counter()
        res = fn()
        ts.append(time.perf_counter() - t0)
    return res, statistics.median(ts)


def lossy_detail(src, dec, labels):
    """Which fields differ, in how many values, and the first differing value (with its label)."""
    try:
        sm = S.summarize(src, dec)
    except Exception as ex:  # noqa: BLE001  (a decoder that returns something that is not a list of values)
        return {"summary_error": repr(ex)[:200]}
    if labels and sm.get("first") is not None and sm["first"] < len(labels):
        sm["first_label"] = labels[sm["first"]]
    return sm


def fmt_detail(d):
    if "count_mismatch" in d:
        return f"value count {d['count_mismatch'][0]} != {d['count_mismatch'][1]}"
    if "paths" not in d:
        return str(d)
    paths = ", ".join(f"{p} ({c})" for p, c in sorted(d["paths"].items(), key=lambda kv: (-kv[1], kv[0]))[:12])
    more = "" if len(d["paths"]) <= 12 else f", +{len(d['paths']) - 12} more"
    first = f"; first: value {d['first']}" + (f" = {d['first_label']}" if "first_label" in d else "")
    return f"{d['values_differing']} values differ in: {paths}{more}{first}"


def run_one(enc, src):
    """(ok, why, bytes, detail) for one encoding on one value list; never raises."""
    vals, stage = copy.deepcopy(src), "encode"
    try:
        b = enc.encode(vals)
        stage = "decode"
        dec = enc.decode(b)
        stage = "compare"
        ok, why = S.same(src, dec)
        return ok, why, b, ({} if ok else lossy_detail(src, dec, None))
    except Exception as ex:  # noqa: BLE001
        return False, f"{stage} crash: {ex!r}"[:300], b"", {"crash": stage}


def parts_report(enc, wname):
    out = []
    for pname, pvals in W.PARTS[wname]().items():
        ok, why, b, d = run_one(enc, pvals)
        state = "ok" if ok else ("CRASH" if "crash" in d else "LOSSY")
        out.append({"part": pname, "values": len(pvals), "state": state, "why": "" if ok else why,
                    "paths": d.get("paths", {}), "values_differing": d.get("values_differing")})
        tail = "" if ok else (f" {why}" if state == "CRASH" else f" {d.get('values_differing')} of {len(pvals)} differ: "
                              + ", ".join(sorted(d.get("paths", {}))))
        print(f"      part {pname:42s} {state:5s}{tail[:220]}", flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--candidates")
    ap.add_argument("--no-baselines", action="store_true")
    ap.add_argument("--no-validate", action="store_true")
    ap.add_argument("--parts", action="store_true")
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--json")
    a = ap.parse_args()
    wl = {k: f for k, f in W.ALL.items() if not a.only or k in a.only.split(",")}
    base_names = {e.NAME for e in baselines.ALL}
    encs = ([] if a.no_baselines else list(baselines.ALL)) + load_candidates(a.candidates.split(",") if a.candidates else None)
    rows, harness_ok = [], True
    for wname, gen in wl.items():
        src = gen()
        pay = S.payload_bytes(src)
        labels = W.LABELS[wname]() if hasattr(W, "LABELS") and wname in W.LABELS else None
        if not a.no_validate:
            ok, why = baselines.validate(src)
            if not ok:
                print(f"== {wname}: NOT valid draft.2 ({why}); skipped", flush=True)
                harness_ok = False
                continue
        print(f"== {wname}: {len(src)} values, payload {pay} B{'' if a.no_validate else ', valid draft.2'}", flush=True)
        raw = b"".join(bytes(v["data"]) for v in src)
        for enc in encs:
            vals = copy.deepcopy(src)  # each encoder gets its own copy; the comparison is always against src
            b, te, td, dec, stage = b"", 0.0, 0.0, None, "encode"
            try:
                b, te = timed(lambda: enc.encode(vals), a.reps)
                stage = "decode"
                dec, td = timed(lambda: enc.decode(b), a.reps)
                stage = "compare"
                ok, why = S.same(src, dec)
                detail = {} if ok else lossy_detail(src, dec, labels)
            except Exception as ex:  # a crash is reported, not hidden
                ok, why, detail = False, f"{stage} crash: {ex!r}"[:300], {"crash": stage}
            comp = getattr(enc, "COMPRESSOR", None)
            base = {"zlib": lambda: len(zlib.compress(raw, 9)), "lzma": lambda: len(lzma.compress(raw, preset=9))}.get(comp, lambda: pay)()
            meta = len(b) - base  # metadata cost against the same compressor applied to the payload alone
            n = max(len(src), 1)
            row = {"workload": wname, "encoding": enc.NAME, "values": len(src), "payload": pay, "payload_baseline": base, "bytes": len(b),
                   "meta_bytes": meta, "meta_per_value": meta / n, "meta_ratio": meta / pay if pay else None,
                   "encode_s": te, "decode_s": td, "lossless": ok, "why": "" if ok else why, "detail": detail}
            rows.append(row)
            if not ok and enc.NAME in base_names:
                harness_ok = False
            ratio = f"{meta / pay:8.3%}" if pay else "     n/a"
            print(f"   {enc.NAME:24s} {'ok   ' if ok else 'LOSSY'} bytes={len(b):>10d} meta/value={meta / n:9.2f} "
                  f"meta={ratio} enc={te:7.3f}s dec={td:7.3f}s", flush=True)
            if not ok:
                print(f"      first difference: {why}", flush=True)
                if detail and "crash" not in detail:
                    print(f"      {fmt_detail(detail)}", flush=True)
                if a.parts and wname in getattr(W, "PARTS", {}):
                    row["parts"] = parts_report(enc, wname)
    names = list(dict.fromkeys(r["encoding"] for r in rows))
    wls = list(dict.fromkeys(r["workload"] for r in rows))
    cell = {(r["workload"], r["encoding"]): r for r in rows}
    print("\n== metadata bytes per value (LOSSY: the encoding does not preserve the strict rich form; numbers not comparable)")
    print(f"   {'encoding':24s}" + "".join(f"{w:>10s}" for w in wls))
    for e in names:
        cells = []
        for w in wls:
            r = cell.get((w, e))
            cells.append("" if r is None else f"{r['meta_per_value']:10.2f}" if r["lossless"] else
                         ("     CRASH" if "crash" in r["detail"] else "     LOSSY"))
        print(f"   {e:24s}" + "".join(f"{c:>10s}" for c in cells))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(rows, f, indent=1)
    if not harness_ok:
        print("\nHARNESS PROBLEM: a baseline is LOSSY or a workload is not valid draft.2", flush=True)
    sys.exit(0 if harness_ok else 1)


if __name__ == "__main__":
    main()
