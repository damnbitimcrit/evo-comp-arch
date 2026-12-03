#!/usr/bin/env python3
"""Run the bounded TLC checks of Profile T and compare each result with its expectation.

    python3 run_tlc.py --jar PATH/tla2tools.jar [--logs DIR] [name ...]

Each entry below writes its .cfg file (into cfg/), runs
    java -cp tla2tools.jar tlc2.TLC -noGenerateSpecTE -deadlock -workers 2 -config cfg/<name>.cfg <Spec>.tla
and reads TLC's verdict. 'holds' means "Model checking completed. No error has been
found."  A violation names the invariant that TLC reports violated, and that is the
counterexample (base safety checks must hold; mutants must violate the named invariant;
witness checks must be VIOLATED, which shows that the premise is reachable, E-3(i)).
Results go to results.json next to this file.  Exit status 0 iff all match.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

OFF = {"MutNoIdCheck": "FALSE", "MutResumeOwn": "FALSE", "CheckMode": '"start"', "Abandon": '"hello"',
       "MutCloseIsEnd": "FALSE", "MutDefsPerConn": "FALSE", "MutNoPiCheck": "FALSE",
       "MutContAfterComplete": "FALSE"}


def cont(inv, maxconn=3, **flags):
    c = {"N": "3", "MaxConn": str(maxconn), **OFF}
    for k, v in flags.items():
        c[k] = v if isinstance(v, str) else ("TRUE" if v else "FALSE")
    return ("TCont", c, inv)


def relay(inv, invent=False, silent=False, faulty=True):
    return ("TRelay", {"N": "2", "MutRelayInventsEnd": str(invent).upper(), "AFaulty": str(faulty).upper(),
                       "MutRelaySilent": str(silent).upper()}, inv)


def tset(xs):
    return "{" + ", ".join(f'"{x}"' for x in xs) + "}"


def retry(inv, reduce=(), persist=(), indicator=False):
    return ("TRetry", {"MaxAttempts": "3", "MaxChains": "2", "ReduceDims": tset(reduce),
                       "PersistDims": tset(persist), "Indicator": str(indicator).upper()}, inv)


def front(inv, nocb=False, noid=False):
    return ("TFront", {"NoCB": str(nocb).upper(), "NoID": str(noid).upper()}, inv)


# name -> (spec, constants, invariant, expected)  expected: "holds" or "violated:<Invariant>"
CHECKS = {
    # a TLS-terminating front end holding B's certificate, with the attacker as one of its
    # clients: SG-1 identity agreement in both roles (AP-15)
    "front_base": (*front("Agreement"), "holds"),
    "front_reach_accept": (*front("NotAccepted"), "violated:NotAccepted"),
    "front_reach_refused": (*front("NotFrontRefused"), "violated:NotFrontRefused"),
    "front_reach_mrefused": (*front("NotMForwardRefused"), "violated:NotMForwardRefused"),
    "front_mut_nocb": (*front("Agreement", nocb=True), "violated:Agreement"),     # identity echo alone fails
    "front_mut_noid": (*front("Agreement", noid=True), "holds"),                   # cb suffices (certificate mode)
    "front_mut_cbid": (*front("Agreement", nocb=True, noid=True), "violated:Agreement"),  # M1b
    # continuation across TLS connections: SG-3, SG-4, SG-5 for a stream that outlives a
    # connection, decoder state (C-4) and Pi per session
    "cont_base": (*cont("Safety"), "holds"),                                       # freeze at HELLO_R + RESUME
    "cont_base_4conn": (*cont("Safety", maxconn=4), "holds"),                      # same, larger bound
    "cont_alt_record": (*cont("Safety", CheckMode='"record"', Abandon='"none"'), "holds"),  # per-record index
    "cont_alt_lateabandon": (*cont("Safety", Abandon='"accept"'), "holds"),        # freeze at Accept + RESUME
    "cont_reach_multi": (*cont("NotCompleteMulti"), "violated:NotCompleteMulti"),
    "cont_reach_cut": (*cont("NotCompleteAfterCut"), "violated:NotCompleteAfterCut"),
    "cont_reach_m": (*cont("NotMOpened"), "violated:NotMOpened"),
    "cont_reach_across": (*cont("NotInterpretedAcross"), "violated:NotInterpretedAcross"),
    "cont_reach_verrefused": (*cont("NotVerRefused"), "violated:NotVerRefused"),
    "cont_reach_aftercomplete": (*cont("NotRefusedAfterComplete"), "violated:NotRefusedAfterComplete"),
    "cont_mut_noid": (*cont("Safety", MutNoIdCheck=True), "violated:Safety"),      # C-1 removed: hijack
    "cont_mut_noabandon": (*cont("Safety", Abandon='"none"'), "violated:Safety"),  # a draining connection duplicates
    "cont_mut_late_noidx": (*cont("Safety", Abandon='"accept"', CheckMode='"none"'), "violated:Safety"),  # review: duplicate
    "cont_mut_noidx": (*cont("Safety", CheckMode='"none"'), "holds"),              # freeze at HELLO_R suffices vs network
    "cont_mut_resumeown": (*cont("Safety", MutResumeOwn=True), "holds"),           # B's RESUME check catches the fault
    "cont_mut_gap": (*cont("Safety", MutResumeOwn=True, CheckMode='"none"'), "violated:Safety"),  # M4b: gap
    "cont_mut_closeend": (*cont("Safety", MutCloseIsEnd=True), "violated:Safety"),  # M5: truncation
    "cont_mut_defsperconn": (*cont("Safety", MutDefsPerConn=True), "violated:Safety"),  # RS-12(1) remap
    "cont_mut_nopicheck": (*cont("Safety", MutNoPiCheck=True), "violated:Safety"),  # Pi.ver changes mid-stream
    "cont_mut_aftercomplete": (*cont("Safety", MutContAfterComplete=True), "violated:Safety"),  # second Complete
    # relays: SG-11(b)
    "relay_base": (*relay("SafetyR"), "holds"),
    "relay_reach_complete": (*relay("NotComplete"), "violated:NotComplete"),
    "relay_reach_incomplete": (*relay("NotIncompleteSignalled"), "violated:NotIncompleteSignalled"),
    "relay_mut_invent": (*relay("SafetyR", invent=True), "violated:SafetyR"),       # M11d
    "relay_mut_silent": (*relay("SafetyR", silent=True), "violated:SafetyR"),      # no signal on a bad END
    # retry chains: SG-9, every negotiable dimension
    "retry_base": (*retry("NoDowngrade"), "holds"),
    "retry_reach": (*retry("NotAcceptedAfterFailure"), "violated:NotAcceptedAfterFailure"),
    "retry_mut_reduce": (*retry("NoDowngrade", reduce=["ver"]), "violated:NoDowngrade"),        # M9
    "retry_mut_suite": (*retry("NoDowngrade", reduce=["suite"]), "violated:NoDowngrade"),       # TLS suites
    "retry_mut_alpn": (*retry("NoDowngrade", reduce=["alpn"]), "violated:NoDowngrade"),         # profile version
    "retry_mut_mode": (*retry("NoDowngrade", reduce=["mode"]), "violated:NoDowngrade"),         # cert -> PSK
    "retry_mut_persist": (*retry("NoDowngrade", persist=["ver"]), "violated:NoDowngrade"),      # SG-12(f)
    "retry_indicator": (*retry("NoDowngrade", reduce=["ver"], indicator=True), "holds"),        # 2nd design
    "retry_indicator_suite": (*retry("NoDowngrade", reduce=["suite"], indicator=True), "violated:NoDowngrade"),
    "retry_indicator_reach": (*retry("NotAccepted", reduce=["ver"], indicator=True), "violated:NotAccepted"),
}


def write_cfg(name, spec, consts, inv):
    os.makedirs(os.path.join(HERE, "cfg"), exist_ok=True)
    path = os.path.join(HERE, "cfg", f"{name}.cfg")
    with open(path, "w") as fh:
        fh.write(f"\\* generated by run_tlc.py for check '{name}' of {spec}.tla\n")
        fh.write("SPECIFICATION Spec\nCONSTANTS\n")
        for k, v in consts.items():
            fh.write(f"  {k} = {v}\n")
        fh.write(f"INVARIANT {inv}\n")
    return path


def run(name, jar, logdir):
    spec, consts, inv, want = CHECKS[name]
    cfg = write_cfg(name, spec, consts, inv)
    meta = os.path.join(logdir, f"tlc-meta-{name}")
    cmd = ["java", "-XX:+UseParallelGC", "-cp", jar, "tlc2.TLC", "-noGenerateSpecTE", "-deadlock",
           "-workers", "2", "-metadir", meta, "-config", os.path.relpath(cfg, HERE), f"{spec}.tla"]
    t0 = time.time()
    p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=3600)
    dt = round(time.time() - t0, 1)
    out = p.stdout + p.stderr
    with open(os.path.join(logdir, f"tlc-{name}.log"), "w") as fh:
        fh.write(out)
    if "Model checking completed. No error has been found." in out:
        got = "holds"
    else:
        m = re.search(r"Error: Invariant (\w+) is violated", out)
        got = f"violated:{m.group(1)}" if m else "ERROR"
    states = re.findall(r"(\d[\d,]*) distinct states found", out)
    depth = re.findall(r"The depth of the complete state graph search is (\d+)", out)
    return {"name": name, "spec": spec, "constants": consts, "invariant": inv, "expected": want, "got": got,
            "status": "OK" if got == want else "MISMATCH", "seconds": dt,
            "distinct_states": states[-1] if states else None, "depth": depth[-1] if depth else None,
            "command": " ".join(["java", "-cp", "tla2tools.jar"] + cmd[4:])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", required=True)
    ap.add_argument("--logs", default=os.path.join(HERE, "logs"))
    ap.add_argument("names", nargs="*")
    a = ap.parse_args()
    os.makedirs(a.logs, exist_ok=True)
    names = a.names or list(CHECKS)
    res = [run(n, os.path.abspath(a.jar), a.logs) for n in names]
    ver = subprocess.run(["java", "-cp", os.path.abspath(a.jar), "tlc2.TLC", "-h"], capture_output=True,
                         text=True).stdout.splitlines()
    path = os.path.join(HERE, "results.json")
    old = {}
    if os.path.exists(path) and a.names:
        with open(path) as fh:
            old = {r["name"]: r for r in json.load(fh)["runs"]}
    for r in res:
        old[r["name"]] = r
    with open(path, "w") as fh:
        json.dump({"tlc": next((l for l in ver if "TLC" in l), "?"), "runs": [old[k] for k in CHECKS if k in old]},
                  fh, indent=1)
    bad = 0
    for r in res:
        bad += r["status"] != "OK"
        print(f"{r['status']:9} {r['name']:24} {r['got']:34} states={r['distinct_states']} {r['seconds']}s")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
