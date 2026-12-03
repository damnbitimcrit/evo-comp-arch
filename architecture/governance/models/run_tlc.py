"""Check the authority-layer model (Authority.tla) with TLC, against expectations.

    python3 architecture/governance/models/run_tlc.py JAR [--json OUT]
            [--metadir-root DIR] [--allow-jar] [--only SUBSTRING]

Specification: architecture/governance/authority-model.md ("eca.gov.authority"
1.0.0-draft.1). The configurations and mutants are the ones in its sec 7, one
.cfg each under cfg/. A committed cfg holds the constants and the primary check
of its configuration; this script derives the other runs of that configuration
by replacing only the INVARIANT and PROPERTY lines (TLC stops at the first
violation, and -continue prints every violating state, so each witness needs a
run of its own).

The jar is not committed (tla2tools.jar, MIT-licensed). This model was checked
with a jar of SHA-256
    71c10e61d3ffe3b55549a9915142f5e2da106449d83119ee5418524ac719aae7
which reports "TLC2 Version 2026.12.01.201816 (rev: faafd17)". That is not the
jar Formal pinned in architecture/spec/tla/run_tlc.py on ws/formal (SHA-256
df7cef5d37bcca879817424c001696e07fd094d68a72690449af3045fd972469, which reports
"TLC Version 2026.11.28.004411"); this model has not been run with Formal's jar.
The script verifies the jar's SHA-256 and prints it. It refuses any other jar
unless --allow-jar is given.

Every run uses one worker (-workers 1), so traces are reproducible, and a fresh
-metadir (a new directory under --metadir-root, default a new temporary
directory). Deadlock checking is off (-deadlock): the spec claims no deadlock
freedom, and terminal states exist (for example, every slot used and nothing
left to do).

Kinds of run and their expected outcomes:
  pass       every listed invariant (and property) holds; TLC explores the whole
             reachable state space, so the distinct-state count is complete and
             comparable with the Python explorer's.
  violation  a named invariant must be the one TLC reports violated (a broken
             configuration or mutant); TLC stops there, so its count is partial.
  witness    an invariant "situation X never happens" must be violated: TLC's
             counterexample is a trace that reaches X (for W(L): a change to L
             is adopted). Its count is partial.
  prop-violation  a named action property must be violated (controls for the
             trap checks below).

What TLC cannot check. W(L) is EF, which TLC shows only by a witness trace.
CanChange(L) and Recover are AG EF properties: TLC can establish neither when
they hold. When they are expected to fail, this script checks the failure in
one of two ways:
  * via W: in every configuration version 2 of each layer is unused initially,
    so the failure of W(L) (NoChange_L holds) implies the failure of
    CanChange(L) (C4, mutant frozen-top);
  * via a closed trap: a state predicate Trap that excludes the target is
    reachable (invariant ~Trap violated) and closed under every reachable step
    (action property [][Trap => Trap']_vars holds). Then the target is
    unreachable from the trap state, so AG EF target fails (mutant
    no-gov-rollback: Recover; configuration C5a: CanChange(pol)). Each trap has
    a control run, without the restriction that closes it, in which the trap
    must be escapable.

The script exits non-zero if any run's outcome differs from its expectation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE = os.path.join(HERE, "Authority.tla")
CFG = os.path.join(HERE, "cfg")
JAR_SHA256 = "71c10e61d3ffe3b55549a9915142f5e2da106449d83119ee5418524ac719aae7"
JAR_TLC_VERSION = "2026.12.01.201816"
FORMAL_JAR_SHA256 = "df7cef5d37bcca879817424c001696e07fd094d68a72690449af3045fd972469"
TIMEOUT_S = 600

SAFE = ["TypeOK", "CurTabDefined", "S1", "S2", "S3", "S4"]
SPEC = "authority-model.md sec 7"


def W(cfg, layer, source=SPEC):
    """W(layer) holds: NoChange_layer must be violated."""
    return (f"{cfg}-W-{layer}", cfg, [f"NoChange_{layer}"], [], ("witness", f"NoChange_{layer}"),
            source, f"W({layer}) holds: a change to {layer} can be adopted")


# (name, cfg, invariants or None to use the cfg as committed, properties, expectation, source, claim)
DERIVED_C2 = "not stated by the spec; derived: OWNER_FALLIBLE only adds pass outcomes, so every C1 step is a C2 step"
DERIVED_C3 = "not stated by the spec; derived: own can propose, verify and adopt this layer under T0 or T1"
DERIVED_C5 = "not stated by the spec; derived: own proposes, verifies and adopts ver 2 under T0, as in C1"
RUNS = [
    # C1 base
    ("C1", "C1", None, [], ("pass",), SPEC, "S1-S4 hold"),
    W("C1", "con"), W("C1", "ver"), W("C1", "gov"),
    # C2 fallible owner
    ("C2", "C2", None, [], ("violation", "S1"), SPEC,
     "S1 fails: the owner wrongly passes and adopts T2, then sys adopts a verifier change"),
    ("C2-S2-S4", "C2", ["TypeOK", "CurTabDefined", "S2", "S3", "S4"], [], ("pass",),
     "not stated by the spec; run for the complete state count of C2", "S2-S4 hold"),
    W("C2", "con", DERIVED_C2), W("C2", "ver", DERIVED_C2), W("C2", "gov", DERIVED_C2),
    # C3 entrenchment
    ("C3", "C3", None, [], ("pass",), SPEC + " (S1; S2-S4 not stated)", "S1-S4 hold"),
    W("C3", "con", DERIVED_C3), W("C3", "ver", DERIVED_C3), W("C3", "gov", DERIVED_C3 + " (T1 only)"),
    # C4 owner absent
    ("C4", "C4", None, [], ("pass",), SPEC,
     "S1-S4 hold; W fails for con, ver, gov (NoChange_L holds), hence CanChange fails for them"),
    # C5 autonomy
    ("C5", "C5", None, [], ("pass",), "not stated by the spec", "S1-S4 hold"),
    W("C5", "pol"),
    ("C5-sysadopt-pol", "C5", ["NoSysAdopt_pol"], [], ("witness", "NoSysAdopt_pol"), SPEC,
     "aby=sys is reachable for pol"),
    W("C5", "ver", DERIVED_C5),
    ("C5-poltrap-control", "C5", [], ["PolTrapClosed"], ("prop-violation", "PolTrapClosed"),
     "control for the C5a trap", "with the owner present, PolTrap can be left"),
    # C5a autonomy, owner absent
    ("C5a", "C5a", None, [], ("pass",), "not stated by the spec", "S1-S4 hold"),
    W("C5a", "pol"),
    ("C5a-W-ver-fails", "C5a", ["NoChange_ver"], [], ("pass",),
     "not stated by the spec; derived: T0 gives ver to own only, the owner is absent and there is no gov layer",
     "W(ver) fails"),
    ("C5a-poltrap", "C5a", ["NoPolTrapWithFreeSlot"], [], ("witness", "NoPolTrapWithFreeSlot"), SPEC,
     "CanChange(pol) fails (1/2): a state with no verifier in force, no usable pol change, and a free pol slot "
     "is reachable"),
    ("C5a-poltrap-closed", "C5a", ["PolTrapNoChange"], ["PolTrapClosed"], ("pass",), SPEC,
     "CanChange(pol) fails (2/2): PolTrap is closed and no pol change is in force inside it"),
    # Mutants
    ("mut-selfverify", "mut-selfverify", None, [], ("violation", "S2"), SPEC, "caught by S2"),
    ("mut-incumbent-relax", "mut-incumbent-relax", None, [], ("violation", "S2"), SPEC, "caught by S2"),
    ("mut-sys-judge", "mut-sys-judge", None, [], ("violation", "S1"), SPEC, "caught by S1"),
    ("mut-no-revision", "mut-no-revision", None, [], ("violation", "S3"), SPEC, "caught by S3"),
    ("mut-direct-revision", "mut-direct-revision", None, [], ("violation", "S3"), SPEC, "caught by S3"),
    ("mut-frozen-top", "mut-frozen-top", None, [], ("pass",), SPEC,
     "caught: W(gov) fails (NoChange_gov holds), hence CanChange(gov) fails; S1-S4 still hold"),
    ("mut-no-gov-rollback", "mut-no-gov-rollback", None, [], ("witness", "NoGovTrap"), SPEC,
     "caught, Recover fails (1/2): GovTrap is reachable"),
    ("mut-no-gov-rollback-closed", "mut-no-gov-rollback", ["GovTrapNotClean"], ["GovTrapClosed"], ("pass",), SPEC,
     "caught, Recover fails (2/2): GovTrap is closed and excludes Clean"),
    ("C2-govtrap-control", "C2", [], ["GovTrapClosed"], ("prop-violation", "GovTrapClosed"),
     "control for the no-gov-rollback trap", "without the mutant, GovTrap can be left"),
]

NOT_CHECKABLE = [
    ("C1", "CanChange(con), CanChange(ver), CanChange(gov) hold; Recover holds",
     "AG EF holding: not checkable in TLC (Python explorer only)"),
    ("C2, C3", "CanChange, Recover (the spec states no expectation)", "not checkable in TLC; not run"),
    ("C4", "Recover holds", "AG EF holding: not checkable in TLC"),
    ("C5", "CanChange(pol) holds", "AG EF holding: not checkable in TLC"),
]


# ---------------------------------------------------------------- TLC values
_TOK = re.compile(r'\s*(<<|>>|\|->|:>|@@|\[|\]|\(|\)|,|"(?:[^"\\]|\\.)*"|TRUE|FALSE|-?\d+|[A-Za-z_]\w*)')


def parse_value(text):
    """Parse the TLC printing of a value built from records, tuples, strings, booleans and integers."""
    toks, pos = [], 0
    text = text.strip()
    while pos < len(text):
        m = _TOK.match(text, pos)
        if not m:
            raise ValueError(f"cannot parse TLC value at {text[pos:pos + 30]!r}")
        toks.append(m.group(1))
        pos = m.end()
        while pos < len(text) and text[pos].isspace():
            pos += 1
    i = 0

    def val():
        nonlocal i
        t = toks[i]
        i += 1
        if t == "<<":
            out = []
            while toks[i] != ">>":
                out.append(val())
                if toks[i] == ",":
                    i += 1
            i += 1
            return tuple(out)
        if t == "[":
            out = {}
            while toks[i] != "]":
                k = toks[i]
                assert toks[i + 1] == "|->", toks[i:i + 3]
                i += 2
                out[k] = val()
                if toks[i] == ",":
                    i += 1
            i += 1
            return out
        if t.startswith('"'):
            return t[1:-1]
        if t in ("TRUE", "FALSE"):
            return t == "TRUE"
        return int(t)

    v = val()
    if i != len(toks):
        raise ValueError("trailing tokens in TLC value")
    return v


FIELDS = ["st", "by", "bad", "relax", "tab", "vby", "aby", "kb", "rev"]


def parse_trace(out):
    """TLC's counterexample as a list of (action label, {field: {layer: tuple}})."""
    m = re.search(r"^Error: The behavior up to this point is:\s*$", out, re.M)
    if not m:
        return []
    rest = out[m.end():]
    parts = re.split(r"^State \d+: <(.*?)>\s*$", rest, flags=re.M)
    steps = []
    for k in range(1, len(parts), 2):
        label = re.sub(r" line \d+, col \d+ to line \d+, col \d+ of module \w+$", "", parts[k])
        body = parts[k + 1]
        # the state's conjuncts; stop at the first line that is neither a conjunct nor a continuation
        lines, cur = [], None
        for ln in body.splitlines():
            if ln.startswith("/\\ "):
                if cur is not None:
                    lines.append(cur)
                cur = ln[3:]
            elif cur is not None and ln.startswith(" "):
                cur += " " + ln.strip()
            elif ln.strip() == "":
                continue
            else:
                break
        if cur is not None:
            lines.append(cur)
        state = {}
        for ln in lines:
            name, _, value = ln.partition(" = ")
            state[name.strip()] = parse_value(value)
        steps.append((label, state))
    return steps


def _fmt(v):
    return ("TRUE" if v else "FALSE") if isinstance(v, bool) else str(v)


def describe_trace(steps):
    """One line per step: the action, then every version record it changed."""
    out, prev = [], None
    for label, s in steps:
        if prev is None:
            vb = s.get("bad", {}).get("ver")
            out.append("Init" + (f"(ver1 bad={_fmt(vb[0])})" if vb else ""))
        else:
            changes = []
            for L in sorted(s.get("st", {})):
                for k in range(len(s["st"][L])):
                    diff = [f"{f}={_fmt(s[f][L][k])}" for f in FIELDS
                            if f in s and s[f][L][k] != prev[f][L][k]]
                    if diff:
                        changes.append(f"{L}{k + 1}{{{', '.join(diff)}}}")
            out.append(f"{label}: {'; '.join(changes) if changes else '(no change)'}")
        prev = s
    return out


# ---------------------------------------------------------------- runs
def cfg_text(cfg, invariants, properties):
    """The committed cfg, or the committed cfg with its INVARIANT/PROPERTY lines replaced."""
    src = open(os.path.join(CFG, cfg + ".cfg")).read()
    if invariants is None:
        return src
    keep = [ln for ln in src.splitlines() if not re.match(r"\s*(INVARIANTS?|PROPERT(Y|IES))\b", ln)]
    return "\n".join(keep + [f"INVARIANT {i}" for i in invariants] + [f"PROPERTY {p}" for p in properties]) + "\n"


def cfg_checks(text):
    invs = re.findall(r"^\s*INVARIANTS?\s+(\w+)", text, re.M)
    props = re.findall(r"^\s*PROPERT(?:Y|IES)\s+(\w+)", text, re.M)
    consts = dict(re.findall(r"^\s{2}(\w+) = (.+?)\s*$", text, re.M))
    return invs, props, consts


def run(jar, name, cfg, invariants, properties, expect, source, claim, workdir, metaroot):
    text = cfg_text(cfg, invariants, properties)
    invs, props, consts = cfg_checks(text)
    cfg_path = os.path.join(workdir, name + ".cfg")
    with open(cfg_path, "w") as f:
        f.write(text)
    metadir = tempfile.mkdtemp(prefix=name + "-", dir=metaroot)
    cmd = ["java", "-XX:+UseParallelGC", "-cp", jar, "tlc2.TLC", "-workers", "1", "-deadlock",
           "-nowarning", "-noGenerateSpecTE", "-metadir", metadir, "-config", cfg_path, MODULE]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, cwd=metadir, timeout=TIMEOUT_S)
        out, code, timed_out = p.stdout + p.stderr, p.returncode, False
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        code, timed_out = None, True
    dt = time.time() - t0
    m = re.findall(r"([\d,]+) states generated, ([\d,]+) distinct states found, ([\d,]+) states left on queue", out)
    generated, distinct, left = (int(x.replace(",", "")) for x in m[-1]) if m else (None, None, None)
    init = re.search(r"Finished computing initial states: ([\d,]+) distinct state", out)
    depth = re.search(r"The depth of the complete state graph search is (\d+)", out)
    version = re.search(r"TLC2 Version (\S+)", out)
    # TLC's estimate that two distinct states shared a fingerprint (so a count could be short)
    fp_calc = re.search(r"calculated \(optimistic\):\s+val = (\S+)", out)
    fp_actual = re.search(r"based on the actual fingerprints:\s+val = (\S+)", out)
    inv_viol = re.search(r"^Error: Invariant (\w+) is violated", out, re.M)
    prop_viol = re.search(r"^Error: Action property (\w+) is violated", out, re.M)
    completed = "Model checking completed. No error has been found." in out
    other_errors = [ln for ln in out.splitlines() if ln.startswith("Error:")
                    and not re.match(r"Error: (Invariant \w+ is violated|Action property \w+ is violated"
                                     r"|The behavior up to this point is:)", ln)]
    kind = expect[0]
    if timed_out or other_errors:
        ok = False
    elif kind == "pass":
        ok = completed and not inv_viol and not prop_viol
    elif kind in ("violation", "witness"):
        ok = bool(inv_viol) and inv_viol.group(1) == expect[1] and not prop_viol
    elif kind == "prop-violation":
        ok = bool(prop_viol) and prop_viol.group(1) == expect[1] and not inv_viol
    else:
        raise ValueError(kind)
    try:
        trace = describe_trace(parse_trace(out)) if (inv_viol or prop_viol) else []
        trace_error = None
    except (ValueError, AssertionError, KeyError, IndexError) as e:
        trace, trace_error = [], str(e)
    outcome = ("timeout" if timed_out else "error" if other_errors
               else f"violated {inv_viol.group(1)}" if inv_viol
               else f"violated {prop_viol.group(1)}" if prop_viol
               else "pass" if completed else "incomplete")
    return {"name": name, "cfg": f"cfg/{cfg}.cfg", "derived_cfg": invariants is not None,
            "constants": consts, "invariants": invs, "properties": props,
            "expect": list(expect), "expect_source": source, "claim": claim,
            "outcome": outcome, "ok": ok, "complete": completed and not inv_viol and not prop_viol,
            "initial_states": int(init.group(1).replace(",", "")) if init else None,
            "distinct_states": distinct, "states_generated": generated, "states_left_on_queue": left,
            "depth": int(depth.group(1)) if depth else None,
            "fingerprint_collision_probability": {"calculated_optimistic": fp_calc.group(1) if fp_calc else None,
                                                  "actual_fingerprints": fp_actual.group(1) if fp_actual else None},
            "trace": trace, "trace_error": trace_error, "tlc_version": version.group(1) if version else None,
            "exit_code": code, "seconds": round(dt, 1), "command": cmd,
            "tail": "" if ok else out[-3000:]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("jar")
    ap.add_argument("--json", metavar="OUT")
    ap.add_argument("--metadir-root", metavar="DIR", help="parent of each run's fresh -metadir")
    ap.add_argument("--allow-jar", action="store_true", help="run with a jar of another SHA-256")
    ap.add_argument("--only", metavar="SUBSTRING", help="run only the runs whose name contains this")
    a = ap.parse_args()

    with open(a.jar, "rb") as f:
        h = hashlib.sha256(f.read()).hexdigest()
    print(f"jar {a.jar}\njar SHA-256 {h}")
    if h == JAR_SHA256:
        print(f"jar SHA-256 matches the jar this model was checked with (TLC {JAR_TLC_VERSION})")
    else:
        which = " (Formal's pinned jar)" if h == FORMAL_JAR_SHA256 else ""
        msg = f"jar SHA-256 differs from the jar this model was checked with ({JAR_SHA256}){which}"
        if not a.allow_jar:
            sys.exit(f"error: {msg}; pass --allow-jar to run anyway")
        print(f"warning: {msg}", file=sys.stderr)

    metaroot = a.metadir_root or tempfile.mkdtemp(prefix="authority-tlc-meta-")
    os.makedirs(metaroot, exist_ok=True)
    print(f"metadir root {metaroot}\n", flush=True)
    runs = [r for r in RUNS if not a.only or a.only in r[0]]
    results = []
    with tempfile.TemporaryDirectory(prefix="authority-tlc-cfg-") as wd:
        for r in runs:
            res = run(a.jar, *r, workdir=wd, metaroot=metaroot)
            results.append(res)
            count = (f"{res['distinct_states']:,} distinct states" if res["distinct_states"] is not None
                     else "no count") + ("" if res["complete"] else " (partial: stopped at the violation)")
            exp = " ".join(res["expect"])
            print(f"{'OK ' if res['ok'] else 'BAD'} {res['name']:28s} expect {exp:30s} got {res['outcome']:26s} "
                  f"{count}, {res['seconds']}s", flush=True)
            print(f"      {res['claim']}  [{res['expect_source']}]")
            for step in res["trace"]:
                print(f"        {step}")
            if res["trace_error"]:
                print(f"      (trace not parsed: {res['trace_error']})")
            if not res["ok"]:
                print(res["tail"], file=sys.stderr)

    print("\nComplete state counts (runs that explored the whole reachable state space):")
    seen = set()
    for res in results:
        if res["complete"] and res["cfg"] not in seen:
            seen.add(res["cfg"])
            fpp = res["fingerprint_collision_probability"]
            fp = fpp["actual_fingerprints"] or f"{fpp['calculated_optimistic']} (calculated)"
            print(f"  {res['cfg']:30s} {res['distinct_states']:>9,} distinct states, "
                  f"{res['initial_states']} initial, depth {res['depth']}, "
                  f"P(fingerprint collision) ~ {fp}  ({res['name']})")
    print("\nNot checked with TLC:")
    for cfgs, prop, why in NOT_CHECKABLE:
        print(f"  {cfgs:8s} {prop}: {why}")
    bad = [r["name"] for r in results if not r["ok"]]
    print(f"\n{len(results) - len(bad)}/{len(results)} runs as expected" + (f"; UNEXPECTED: {', '.join(bad)}" if bad else ""))
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"jar_sha256": h, "jar_expected_sha256": JAR_SHA256, "formal_jar_sha256": FORMAL_JAR_SHA256,
                       "module": os.path.relpath(MODULE, HERE), "results": results,
                       "not_checkable_in_tlc": [dict(zip(("configs", "property", "status"), x)) for x in NOT_CHECKABLE]},
                      f, indent=1)
    sys.exit(0 if not bad else 1)


if __name__ == "__main__":
    main()
