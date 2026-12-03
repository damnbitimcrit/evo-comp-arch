#!/usr/bin/env python3
"""Run every bounded symbolic check of eca.xf Profile R and record the results.

    python3 run_checks.py --tla2tools PATH/tla2tools.jar --work SCRATCH_DIR [--only ID ...] [--workers N]

For each check it writes cfg/<id>.cfg, runs TLC on a copy of the module in the
work directory (so nothing is written next to the specs), and records the exact
command, the outcome, the state counts and, for a violated invariant, the
counterexample trace in traces/<id>.txt. results.json and results.md summarise.

A check passes when TLC's outcome equals its expectation:
  - "pass":    no invariant violated (the guarantee holds within the bounds);
  - "violate": the named invariant is violated (a mutant is caught, a non-vacuity
               witness is reached, or a stated limit is exhibited).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

S_HS = ["SG1", "SG2a", "SG2b", "SG6a", "SG8a", "SG9"]
S_REC = ["SG1", "SG2b", "SG3", "SG4", "SG5", "SG6a", "SG7a"]
ST_ALL = ["SG10a", "SG10b", "SG10c", "SG10d"]
LOC_ALL = ["SG12a", "SG12b", "SG12d", "SG12g", "SG2c", "SG11b"]

# (id, module, scope, mutant, invariants, expect, what it demonstrates)
CHECKS = [
    # ---- session model: the profile as specified, every claimed property at once
    ("S-hs1", "RPSession", "hs1", "none", S_HS, "pass", "SG-1, SG-2(a)(b), SG-6(a), SG-8(a), SG-9 hold: 1 initiator (2 attempts), 1 responder, attacker identity E"),
    ("S-hsR", "RPSession", "hsR", "none", S_HS, "pass", "as S-hs1 with an honest retry (responder offers S2 only)"),
    ("S-hs2", "RPSession", "hs2", "none", S_HS, "pass", "as S-hs1 with two responder runs (replay to a second run)"),
    ("S-hs3", "RPSession", "hs3", "none", S_HS, "pass", "as S-hs1 with two initiator runs (replay to a second run)"),
    ("S-hsE", "RPSession", "hsE", "none", ["SG1", "SG2b", "SG6a"], "pass", "SG-2(b) against a corrupt responder E (A's offer {V3},{S1})"),
    ("S-hsX", "RPSession", "hsX", "none", S_HS, "pass", "GUARANTEES 7.2 scope for SG-1/2: A and B each as initiator and as responder, concurrently"),
    ("S-brk", "RPSession", "brk", "none", S_HS, "pass", "SG-8(e): S2 broken, A offers only S1, B offers S1,S2"),
    ("S-rec1", "RPSession", "rec1", "none", S_REC, "pass", "SG-3, SG-4, SG-5, SG-7(a): 3 records + END each direction"),
    ("S-rec2", "RPSession", "rec2", "none", S_REC, "pass", "SG-3, SG-6(b): two sessions between A and B (cross-session splicing)"),
    ("S-recku", "RPSession", "recku", "none", ["SG3", "SG4", "SG5", "SG5m", "SG7a"], "pass", "SG-3/4/5 and checkpoints across a key update (d0, KU, d1, MARK, END)"),
    ("S-kci", "RPSession", "kci", "none", ["SG1kci", "SG2b"], "pass", "KCI resistance (optional): A's static key known to the attacker from the start"),
    ("S-self", "RPSession", "self", "none", S_REC, "pass", "SG-7(a) Selfie: A in session with itself"),
    ("S-conf", "RPSession", "conf", "none", ["SG3", "SG4", "SG5", "SG13"], "pass", "SG-13(a),(b): encrypted mode, long-term keys revealed after the session"),
    # ---- session model: non-vacuity witnesses (must be reached)
    ("W-hs1-accI", "RPSession", "hs1", "none", ["W_AccI"], "violate", "honest initiator Accept reachable"),
    ("W-hs1-accR", "RPSession", "hs1", "none", ["W_AccR"], "violate", "honest responder Accept reachable"),
    ("W-hsR-retry", "RPSession", "hsR", "none", ["W_Retry"], "violate", "Accept after an honest RETRY reachable"),
    ("W-hs2-accR", "RPSession", "hs2", "none", ["W_AccR"], "violate", "responder Accept reachable with two responder runs"),
    ("W-hs3-accI", "RPSession", "hs3", "none", ["W_AccI"], "violate", "initiator Accept reachable with two initiator runs"),
    ("W-hsE-accE", "RPSession", "hsE", "none", ["W_AccE"], "violate", "Accept with the corrupt peer E reachable"),
    ("W-hsX-accR", "RPSession", "hsX", "none", ["W_AccR"], "violate", "responder Accept reachable in the two-role scope"),
    ("W-brk-accI", "RPSession", "brk", "none", ["W_AccI"], "violate", "Accept reachable while S2 is broken"),
    ("W-rec1-del", "RPSession", "rec1", "none", ["W_Del"], "violate", "Deliver reachable"),
    ("W-rec1-cmp", "RPSession", "rec1", "none", ["W_Cmp"], "violate", "Complete reachable"),
    ("W-rec1-both", "RPSession", "rec1", "none", ["W_Both"], "violate", "both directions Complete reachable"),
    ("W-rec2-both", "RPSession", "rec2", "none", ["W_Both"], "violate", "all four runs Complete reachable"),
    ("W-recku", "RPSession", "recku", "none", ["W_KU"], "violate", "Complete after a key update reachable"),
    ("W-recku-mark", "RPSession", "recku", "none", ["W_Mark"], "violate", "Checkpoint reachable"),
    ("W-kci-accI", "RPSession", "kci", "none", ["W_AccI"], "violate", "A still accepts B honestly while A's key is compromised"),
    ("W-self-both", "RPSession", "self", "none", ["W_Both"], "violate", "Selfie session completes both directions"),
    ("W-conf-rev", "RPSession", "conf", "none", ["W_Rev"], "violate", "Reveal of long-term keys after the secret was sent is reachable"),
    # ---- session model: stated limit exhibited
    ("L-brk2", "RPSession", "brk2", "none", ["SG1u"], "violate", "limit L-S10 / SG-8(e): A offers broken S2 and is impersonated"),
    # ---- session model: canonical and profile-specific mutants (must be caught)
    ("M1a", "RPSession", "hs1", "M1a", ["SG1"], "violate", "transcript misses an ignorable record in the negotiation"),
    ("M1b", "RPSession", "hs1", "M1b", ["SG1"], "violate", "initiator identity not bound to its static key"),
    ("M2a", "RPSession", "hs1", "M2a", ["SG2a"], "violate", "version lists outside the handshake hash"),
    ("M2b", "RPSession", "hsE", "M2b", ["SG2b"], "violate", "initiator does not recompute Sel"),
    ("M3", "RPSession", "rec1", "M3", ["SG3"], "violate", "records after the handshake not authenticated"),
    ("M4a", "RPSession", "rec1", "M4a", ["SG4"], "violate", "sequence number not authenticated"),
    ("M4b", "RPSession", "rec1", "M4b", ["SG4"], "violate", "gaps accepted"),
    ("M5", "RPSession", "rec1", "M5", ["SG5"], "violate", "transport close taken as END"),
    ("M6a", "RPSession", "hs2", "M6a", ["SG6a"], "violate", "keys and sid omit the responder's ephemeral"),
    ("M6a-SG1", "RPSession", "hs2", "M6a", ["SG1"], "violate", "same mutant breaks injective agreement"),
    ("M6b", "RPSession", "hs3", "M6b", ["SG6a"], "violate", "keys and sid omit the initiator's ephemeral"),
    ("M7a", "RPSession", "self", "M7a", ["SG7a"], "violate", "one record key for both directions (reflection, Selfie)"),
    ("M7a-rec1", "RPSession", "rec1", "M7a", ["SG7a"], "violate", "same mutant between A and B"),
    ("M7b", "RPSession", "hs1", "M7b", ["SG3"], "violate", "stream kind taken from bytes (role=file strips the handshake)"),
    ("M7c", "RPSession", "hs1", "M7c", ["SG1"], "violate", "initiator's authenticator equals the responder's (reflection)"),
    ("M8a", "RPSession", "hs1", "M8a", ["SG8a"], "violate", "suite lists outside the handshake hash (downgrade via retry)"),
    ("M9", "RPSession", "hs1", "M9", ["SG9"], "violate", "offer reduced on retry after an unauthenticated RETRY"),
    ("M13a", "RPSession", "conf", "M13a", ["SG13"], "violate", "integrity-only records where confidentiality is claimed"),
    ("M13b", "RPSession", "conf", "M13b", ["SG13"], "violate", "record keys from static keys only (no forward secrecy)"),
    ("MR1", "RPSession", "rec1", "MR1", ["SG5"], "violate", "inner record type outside the record authenticator"),
    ("MR1-mark", "RPSession", "recku", "MR1", ["SG5m"], "violate", "same mutant forges a checkpoint"),
    ("M13b-rec2", "RPSession", "rec2", "M13b", ["SG3"], "violate", "record keys from static keys only: records spliced across sessions (SG-6(b))"),
    ("M8bs", "RPSession", "hs1", "M8bs", ["SG1"], "violate", "suite id bound neither in h nor in keys, and not compared (algorithm confusion)"),
    ("MKCI", "RPSession", "kci", "MKCI", ["SG1kci"], "violate", "msg2 authenticated by static-static DH (KCI-vulnerable)"),
    # ---- session model: added by the review fixes (profile-record.md 17)
    ("S-kciR", "RPSession", "kciR", "none", ["SG1kciR", "SG2b"], "pass", "KCI resistance on the responder side: B's static key known to the attacker from the start"),
    ("W-kciR-accR", "RPSession", "kciR", "none", ["W_AccR"], "violate", "B still accepts A honestly while B's key is compromised"),
    ("MKCIR", "RPSession", "kciR", "MKCIR", ["SG1kciR"], "violate", "msg3 authenticated by static-static DH instead of se (responder-side KCI)"),
    ("M1bI", "RPSession", "hs1", "M1bI", ["SG1"], "violate", "responder's static key not checked against its claimed id (M1b on the initiator side)"),
    ("MP1", "RPSession", "hs1", "MP1", ["SG1"], "violate", "profile chosen after a failure: fallback to a profile whose peer authentication the attacker completes"),
    ("MR2", "RPSession", "recku", "MR2", ["SG3"], "violate", "an unknown control record of a later sender delivered to the decoder as content"),
    # ---- stored-stream model
    ("S-st", "RPStored", "st", "none", ST_ALL, "pass", "SG-10(a)-(d): two streams to one audience, one to another, two epochs, checkpoints, seal"),
    ("S-stS", "RPStored", "stS", "none", ST_ALL + ["SG10e1", "SG10e2"], "pass", "SG-10(e)(i),(ii) with a stateful reader"),
    ("S-stbrk", "RPStored", "stbrk", "none", ST_ALL, "pass", "SG-8(b)(c)(e) for stored streams: SS2 broken (forgery and key recovery)"),
    ("W-st-read", "RPStored", "st", "none", ["W_Read"], "violate", "ReadComplete of an honest stream reachable"),
    ("W-st-readE", "RPStored", "st", "none", ["W_ReadE"], "violate", "ReadComplete of the attacker's own stream reachable"),
    ("W-st-cp", "RPStored", "st", "none", ["W_CpOnly"], "violate", "read up to a checkpoint without completion reachable"),
    ("W-stS-read", "RPStored", "stS", "none", ["W_Read"], "violate", "stateful reader still completes"),
    ("W-stbrk-read", "RPStored", "stbrk", "none", ["W_Read"], "violate", "SS1 stream readable while SS2 is broken"),
    ("L-st-e1", "RPStored", "st", "none", ["SG10e1"], "violate", "limit L-S2: stateless reader accepts a stream twice"),
    ("L-st-e2", "RPStored", "st", "none", ["SG10e2"], "violate", "limit L-S2: stateless reader accepts an older stream (rollback)"),
    ("L-stbrk", "RPStored", "stbrk", "none", ["SG10au"], "violate", "limit L-S10: reader whose policy admits broken SS2 is fooled"),
    ("M10a", "RPStored", "st", "M10a", ["SG10a"], "violate", "audience not signed (redirection)"),
    ("M10b", "RPStored", "st", "M10b", ["SG10a"], "violate", "stream id not bound (splicing across streams)"),
    ("M10c", "RPStored", "st", "M10c", ["SG10c"], "violate", "checkpoint and seal indistinguishable (truncation)"),
    ("MS1", "RPStored", "st", "MS1", ["SG10d"], "violate", "reader does not check it is in the audience"),
    ("M8b", "RPStored", "stbrk", "M8b", ["SG10a"], "violate", "algorithm taken from an unauthenticated field"),
    ("M8c", "RPStored", "stbrk", "M8c", ["SG10a"], "violate", "one signing key used under two algorithms"),
    # ---- stored-stream model: added by the review fixes (profile-record.md 17)
    ("S-stP", "RPStored", "stP", "none", ST_ALL, "pass", "SG-10(d), (f): purpose and epoch; a stored stream and a recording to R1, which reads both kinds, and a stream of epoch 2 to R2"),
    ("W-stP-rec", "RPStored", "stP", "none", ["W_ReadRec"], "violate", "a recording is read as a recording"),
    ("W-stS-resume", "RPStored", "stS", "none", ["W_Resume"], "violate", "a stateful reader resumes a stream after a checkpoint-only reading and completes it"),
    ("MS2", "RPStored", "stS", "MS2", ["SG10e1"], "violate", "reader state recorded only at the seal: records released at a checkpoint are released again"),
    ("MS2-e2", "RPStored", "stS", "MS2", ["SG10e2"], "violate", "same mutant: an older stream accepted after a checkpoint-only read of a newer one"),
    ("MS3", "RPStored", "stP", "MS3", ["SG10d"], "violate", "reader does not check the purpose: a recording read as a stored stream"),
    ("M10d", "RPStored", "stP", "M10d", ["SG10a"], "violate", "purpose not signed: a recording presented as a stored stream"),
    ("M10e", "RPStored", "stP", "M10e", ["SG10a"], "violate", "epoch neither signed nor bound by the key: a stream of epoch 2 presented as epoch 1"),
    # ---- local model
    ("S-local", "RPLocal", None, "none", LOC_ALL, "pass", "SG-12(a)(b)(d)(g), SG-2(c), SG-11(b)"),
    ("W-local-indep", "RPLocal", None, "none", ["W_Indep"], "violate", "SG-12(c): an independent commit happens while a value is refused"),
    ("W-local-c3", "RPLocal", None, "none", ["W_Commit3"], "violate", "completeness-dependent commit reachable"),
    ("W-local-relay", "RPLocal", None, "none", ["W_RelayEnd"], "violate", "relay forwards an end"),
    ("W-local-refuse", "RPLocal", None, "none", ["W_Refuse"], "violate", "both refusal kinds reachable"),
    ("M12a", "RPLocal", None, "M12a", ["SG12a"], "violate", "commit on unauthenticated (pre-Accept) input"),
    ("M12b", "RPLocal", None, "M12b", ["SG12d"], "violate", "completeness-dependent commit before the END"),
    ("M12c", "RPLocal", None, "M12c", ["SG12b"], "violate", "lineage of a refused value ignored"),
    ("M12d", "RPLocal", None, "M12d", ["W_Indep"], "pass", "over-broad refusal: the independent commit becomes unreachable"),
    ("M12g", "RPLocal", None, "M12g", ["SG12g"], "violate", "delivery continues after an authentication failure"),
    ("M2c", "RPLocal", None, "M2c", ["SG2c"], "violate", "content not checked against Pi (per-record downgrade)"),
    ("M11d", "RPLocal", None, "M11d", ["SG11b"], "violate", "relay sends an END it did not receive"),
    # ---- local model: added by the review fixes (profile-record.md 17)
    ("W-local-cp", "RPLocal", None, "none", ["W_Cp"], "violate", "a checkpoint lets a commit happen before the END of its stream"),
    ("W-local-c9", "RPLocal", None, "none", ["W_Commit9"], "violate", "a commit that needs s2's END is reachable"),
    ("M12e", "RPLocal", None, "M12e", ["SG12d"], "violate", "completeness taken from another stream (one flag for all streams)"),
    ("M12k", "RPLocal", None, "M12k", ["SG12d"], "violate", "a checkpoint taken to cover every position of its stream"),
]


def cfg_text(module, scope, mut, invs):
    lines = ["CONSTANTS"]
    if scope is not None:
        lines.append(f'  Scope = "{scope}"')
    lines.append(f'  Mut = "{mut}"')
    lines.append("SPECIFICATION Spec")
    lines.append("INVARIANTS " + " ".join(invs))
    return "\n".join(lines) + "\n"


def run_one(chk, jar, work, workers, timeout):
    cid, module, scope, mut, invs, expect, what = chk
    cfg_rel = f"cfg/{cid}.cfg"
    cfg_path = os.path.join(HERE, cfg_rel)
    with open(cfg_path, "w") as f:
        f.write(cfg_text(module, scope, mut, invs))
    wdir = os.path.join(work, "run", cid)
    shutil.rmtree(wdir, ignore_errors=True)
    os.makedirs(wdir)
    shutil.copy(os.path.join(HERE, module + ".tla"), wdir)
    cmd = ["java", "-XX:+UseParallelGC", "-cp", jar, "tlc2.TLC", "-noGenerateSpecTE", "-deadlock",
           "-workers", str(workers), "-metadir", os.path.join(wdir, "meta"), "-config", cfg_path, module + ".tla"]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=wdir, capture_output=True, text=True, timeout=timeout)
        out = p.stdout + p.stderr
        rc = p.returncode
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        rc = "timeout"
    dt = time.time() - t0
    with open(os.path.join(wdir, "tlc.out"), "w") as f:
        f.write(out)
    m = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found", out)
    gen, dist = (int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))) if m else (None, None)
    md = re.search(r"The depth of the complete state graph search is (\d+)", out)
    viol = re.findall(r"Invariant (\w+) is violated", out)
    if rc == "timeout":
        outcome = "timeout"
    elif "Model checking completed. No error has been found." in out:
        outcome = "pass"
    elif viol:
        outcome = "violate"
    else:
        outcome = "error"
    trace_states = len(re.findall(r"^State \d+:", out, re.M))
    ok = outcome == expect and (expect != "violate" or (viol and viol[0] in invs))
    res = {
        "id": cid, "module": module, "scope": scope, "mutant": mut, "invariants": invs,
        "expect": expect, "outcome": outcome, "violated": viol[0] if viol else None,
        "ok": bool(ok), "states_generated": gen, "distinct_states": dist,
        "depth": int(md.group(1)) if md else None, "trace_states": trace_states,
        "seconds": round(dt, 1), "what": what,
        "command": " ".join(["java", "-XX:+UseParallelGC", "-cp", "tla2tools.jar", "tlc2.TLC",
                             "-noGenerateSpecTE", "-deadlock", "-workers", str(workers),
                             "-metadir", "<work>/meta", "-config", cfg_rel, module + ".tla"]),
    }
    if viol:
        os.makedirs(os.path.join(HERE, "traces"), exist_ok=True)
        keep = []
        on = False
        for ln in out.splitlines():
            if ln.startswith("Error: Invariant"):
                on = True
            if on and (ln.startswith("Picked up") or "states generated" in ln):
                break
            if on:
                keep.append(ln)
        with open(os.path.join(HERE, "traces", cid + ".txt"), "w") as f:
            f.write(f"# {cid}: {what}\n# module {module}, scope {scope}, mutant {mut}\n# {res['command']}\n")
            f.write("\n".join(keep) + "\n")
    return res


def write_summary(results):
    with open(os.path.join(HERE, "results.json"), "w") as f:
        json.dump({"tool": "TLC (tla2tools.jar), bounded symbolic check", "checks": results}, f, indent=1)
    rows = ["| Check | Module | Scope | Mutant | Invariants | Expect | Outcome | Distinct states | Depth / trace | s | OK |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        dep = r["depth"] if r["outcome"] == "pass" else (f"trace {r['trace_states']}" if r["trace_states"] else "")
        out = r["outcome"] + (f" ({r['violated']})" if r["violated"] else "")
        rows.append(f"| {r['id']} | {r['module']} | {r['scope'] or '-'} | {r['mutant']} | {' '.join(r['invariants'])} | "
                    f"{r['expect']} | {out} | {r['distinct_states']} | {dep} | {r['seconds']} | {'yes' if r['ok'] else '**NO**'} |")
    with open(os.path.join(HERE, "results.md"), "w") as f:
        f.write("# Profile R: bounded symbolic check results\n\n")
        f.write("Generated by `run_checks.py`. Every row is one TLC run; `cfg/<id>.cfg` is its configuration and "
                "`traces/<id>.txt` its counterexample when an invariant is violated. A bounded check claims nothing "
                "beyond its bounds (profile-record.md section 8).\n\n"
                "Outcomes are reproducible, and so are the state counts of passing checks. The state counts of a "
                "check that stops at a violation depend on how TLC's workers interleave (`-workers` > 1), so they "
                "differ between runs and are not a stable figure.\n\n")
        f.write("\n".join(rows) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tla2tools", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    os.makedirs(os.path.join(HERE, "cfg"), exist_ok=True)
    prev = {}
    pj = os.path.join(HERE, "results.json")
    if a.only and os.path.exists(pj):
        prev = {r["id"]: r for r in json.load(open(pj))["checks"]}
    results = []
    for chk in CHECKS:
        if a.only and chk[0] not in a.only:
            if chk[0] in prev:
                results.append(prev[chk[0]])
            continue
        r = run_one(chk, os.path.abspath(a.tla2tools), os.path.abspath(a.work), a.workers, a.timeout)
        print(f"{r['id']:16s} {r['outcome']:8s} {str(r['violated'] or ''):8s} states={r['distinct_states']} "
              f"{r['seconds']}s {'ok' if r['ok'] else 'MISMATCH'}", flush=True)
        results.append(r)
    write_summary(results)
    bad = [r["id"] for r in results if not r["ok"]]
    print(f"{len(results)} checks, {len(bad)} not as expected: {bad}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
