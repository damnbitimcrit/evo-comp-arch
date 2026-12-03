#!/usr/bin/env python3
"""Run every ProVerif model of Profile T and compare each result with its expectation.

    python3 run.py [--proverif PATH] [--jobs N] [--mem-kb N] [--timeout S] [--logs DIR] [variant ...]

For each variant this generates the model (gen_xf.py, gen_tls.py, gen_psk.py), runs
ProVerif on it, reads the "Verification summary" and checks it against EXPECT below:
  * every base variant: each safety query is true, and each reachability query
    (E-3(i), non-vacuity) is false, meaning that ProVerif exhibits a trace reaching it;
  * every mutant: the queries named in its expectation give the stated result; other
    deviations from the base are listed as collateral.  A mutant whose expectation is
    empty is one the model is expected NOT to catch (a redundancy or benign-mutant
    finding), so all its queries must give the base result, except those listed in
    INCONCLUSIVE, which must give ProVerif's "cannot be proved".  A mutant counts as caught only when
    ProVerif reports 'false' (an attack trace was reconstructed) for a safety query,
    or 'true' for a reachability query that the base reaches (reachability lost).

The result table is written to results.json next to this file.  Full ProVerif logs,
attack traces included, go to --logs (default: a 'logs' directory next to this file).
Exit status 0 means that every variant matched its expectation.
"""
import argparse
import json
import os
import re
import resource
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_psk  # noqa: E402
import gen_tls  # noqa: E402
import gen_xf  # noqa: E402

# query ids, in the order in which each scope declares its queries
QIDS = {
    "xf.hs": gen_xf.QIDS["hs"],
    "xf.rec": gen_xf.QIDS["rec"],
    "tls": gen_tls.QIDS["tls"],
    "tls.kci_c": gen_tls.QIDS["kci_c"],
    "tls.kci_s": gen_tls.QIDS["kci_s"],
    "psk": ["P-auth-I", "P-auth-R", "P-rec", "P-uniq", "P-secret", "R-P-acc", "R-P-del"],
}

# expected result for base runs: reachability ids start with "R-"
def base_expect(variant):
    return {q: ("false" if q.startswith("R-") else "true") for q in qids_of(variant)}


def qids_of(variant):
    """The query ids a variant's model declares, in order (a variant may keep a subset)."""
    gen, name = variant.split("/")
    if gen == "xf":
        return list(gen_xf.spec(name)[2])
    if gen == "tls":
        return list(gen_tls.qids(name))
    return QIDS[gen]


# variant -> {query id: expected result}; the rest must equal the base expectation.
# "same" means the mutant is expected NOT to be caught (a redundancy finding).
EXPECT = {
    # eca.xf layer, negotiation scope (ProVerif option preciseActions set, gen_xf.header)
    "xf/hs_base": {},
    # cb check removed, identity echo kept: the attacker connects to the TLS-terminating front
    # end F as hM, F connects to B as hF, and the attacker's HELLO_I claims self = hF, which
    # B's identity echo accepts.  B accepts a session with hF that hF never ran.
    "xf/hs_mut_cb": {"SG1-R": "false", "SG3": "false"},
    "xf/hs_mut_idchk": {},                               # identity echo redundant in certificate mode
    "xf/hs_mut_cbid": {"SG1-I": "false", "SG1-R": "false", "SG2a": "false", "SG3": "false"},  # M1b
    "xf/hs_mut_idbytes": {"SG1-I": "false", "SG1-R": "false", "SG2a": "false", "SG3": "false"},
    "xf/hs_mut_tr_hellos": {},                           # M1a not representable: no ignorable records (F-T2)
    "xf/hs_psk_base": {},
    # PSK flavour, identity echo removed: Selfie (RFC 9846 App. F.8), B's own connection
    # rerouted to B's server, which believes its peer is "the other holder" hA
    "xf/hs_psk_mut_idchk": {"SG1-I": "false", "SG1-R": "false", "SG3": "false"},
    "xf/hs_mut_nosel": {"SG2b-ver": "false"},
    "xf/hs_mut_req": {"SG2b-req": "false"},
    "xf/hs_mut_req_i": {"SG2b-req": "false"},
    "xf/hs_mut_sid": {"SG6a": "false"},
    "xf/hs_mut_dir_chain": {"SG3": "false"},
    "xf/hs_mut_dir_nochain": {"SG1-R": "false", "SG3": "false"},
    "xf/hs_mut_kind": {"SG2b-file": "false", "SG3-acc": "false"},
    "xf/hs_mut_strip": {"SG1-I": "false", "SG2a": "false", "SG3": "false"},
    "xf/hs_mut_gate": {"SG3-acc": "false"},
    # eca.xf layer, record scope
    "xf/rec_base": {},
    "xf/rec_mut_rv": {"SG2c-v2": "false", "SG2c-v1": "false", "SG12b": "false", "SG12b-all": "false"},
    "xf/rec_mut_seq": {"SG3": "false"},
    "xf/rec_mut_eof": {"SG5": "false"},
    "xf/rec_mut_cn": {"SG5": "false"},
    "xf/rec_mut_dir": {"SG3": "false"},
    "xf/rec_mut_earlyc": {"SG12d": "false"},
    "xf/rec_mut_crit": {"SG12b": "false", "SG12b-all": "false"},
    "xf/rec_mut_broad": {"R-SG12c": "true"},
    "xf/rec_mut_plain": {"SG13a": "false"},
}
EXPECT.update(gen_tls.EXPECT)

# variant -> {query id: "cannot be proved"}: queries for which ProVerif is expected to give
# its "don't know" answer.  They are compared exactly, like any expectation, but they never
# count as a caught mutant: only a reconstructed attack ('false') does.  Empty since the
# fix round of 2026-12-02: the two entries it held (xf/hs_mut_cb, xf/hs_mut_cbid) were
# real attacks that ProVerif reconstructs once preciseActions is set (profile-transport.md
# section 18, F-T1).
INCONCLUSIVE = {}
EXPECT.update(gen_psk.EXPECT)

GENERATORS = {"xf": gen_xf, "tls": gen_tls, "psk": gen_psk}


def scope_of(variant):
    gen, name = variant.split("/")
    if gen == "xf":
        return "xf." + gen_xf.spec(name)[0]
    if gen == "tls" and gen_tls.qkind(gen_tls.VARIANTS[name]) != "tls":
        return "tls." + gen_tls.qkind(gen_tls.VARIANTS[name])
    return gen


def write_model(variant, outdir):
    gen, name = variant.split("/")
    mod = GENERATORS[gen]
    if gen == "xf":
        scope, flags, keep = mod.spec(name)
        text = mod.model(scope, flags, keep)
    else:
        text = mod.model(mod.VARIANTS[name])
    path = os.path.join(outdir, f"{gen}_{name}.pv")
    with open(path, "w") as fh:
        fh.write(text)
    return path


SUMMARY_RE = re.compile(r"^Query (.*) (is true|is false|cannot be proved)\.$")


def parse_summary(log):
    lines = log.splitlines()
    try:
        start = max(i for i, l in enumerate(lines) if l.startswith("Verification summary"))
    except ValueError:
        return None
    out = []
    for l in lines[start + 1:]:
        m = SUMMARY_RE.match(l.strip())
        if m:
            verdict = {"is true": "true", "is false": "false", "cannot be proved": "cannot be proved"}[m.group(2)]
            q = m.group(1)
            # reachability queries print as 'not event(...)' / 'not attacker(...)'
            out.append((q, verdict))
    return out


def run_one(variant, pv, outdir, logdir, mem_kb, timeout):
    path = write_model(variant, outdir)
    logpath = os.path.join(logdir, os.path.basename(path)[:-3] + ".log")

    def limit():
        resource.setrlimit(resource.RLIMIT_AS, (mem_kb * 1024, mem_kb * 1024))

    t0 = time.time()
    try:
        p = subprocess.run([pv, path], capture_output=True, text=True, timeout=timeout, preexec_fn=limit)
        log, rc = p.stdout + p.stderr, p.returncode
    except subprocess.TimeoutExpired as e:
        log, rc = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), "timeout"
    dt = round(time.time() - t0, 1)
    with open(logpath, "w") as fh:
        fh.write(log)
    summ = parse_summary(log)
    qids = qids_of(variant)
    res = {"variant": variant, "model": os.path.relpath(path, HERE), "rc": rc, "seconds": dt,
           "command": f"{os.path.basename(pv)} {os.path.relpath(path, HERE)}"}
    if summ is None or len(summ) != len(qids):
        res["status"] = "ERROR"
        res["detail"] = f"summary has {None if summ is None else len(summ)} queries, expected {len(qids)}"
        return res
    if len(qids) != len(QIDS[scope_of(variant)]):
        res["queries_kept"] = qids
    got = {qid: v for qid, (_, v) in zip(qids, summ)}
    want = base_expect(variant)
    want.update(INCONCLUSIVE.get(variant, {}))
    want.update(EXPECT[variant])
    res["results"] = got
    res["queries"] = {qid: q for qid, (q, _) in zip(qids, summ)}
    targeted = EXPECT[variant]
    if targeted:
        # a mutant passes when every targeted query gives its expected result; other
        # deviations from the base are recorded as collateral, not as mismatches
        mism = {q: {"expected": v, "got": got[q]} for q, v in targeted.items() if got[q] != v}
        res["collateral"] = {q: got[q] for q in want if q not in targeted and got[q] != want[q]}
    else:
        # base runs, and mutants expected NOT to be caught: every query as in the base
        mism = {q: {"expected": want[q], "got": got[q]} for q in want if got[q] != want[q]}
    res["mismatches"] = mism
    res["status"] = "OK" if not mism else "MISMATCH"
    res["caught_by"] = [q for q, v in targeted.items() if got.get(q) == v]
    res["inconclusive_expected"] = sorted(INCONCLUSIVE.get(variant, {}))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proverif", default=os.environ.get("PROVERIF", "proverif"))
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--mem-kb", type=int, default=5_000_000)
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--logs", default=os.path.join(HERE, "logs"))
    ap.add_argument("--out", default=os.path.join(HERE, "generated"))
    ap.add_argument("--results", default=os.path.join(HERE, "results.json"))
    ap.add_argument("variants", nargs="*")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    os.makedirs(a.logs, exist_ok=True)
    variants = a.variants or list(EXPECT)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(a.jobs) as ex:
        results = list(ex.map(lambda v: run_one(v, a.proverif, a.out, a.logs, a.mem_kb, a.timeout), variants))
    old = {}
    if os.path.exists(a.results) and a.variants:
        with open(a.results) as fh:
            old = {r["variant"]: r for r in json.load(fh)["runs"]}
    for r in results:
        old[r["variant"]] = r
    ver = subprocess.run([a.proverif, "-help"], capture_output=True, text=True).stdout.splitlines()[0]
    with open(a.results, "w") as fh:
        json.dump({"proverif": ver, "runs": [old[k] for k in sorted(old)]}, fh, indent=1)
    bad = 0
    for r in results:
        flag = r["status"]
        if flag != "OK":
            bad += 1
        print(f"{flag:9} {r['variant']:28} {r['seconds']:7}s  caught_by={r.get('caught_by')}  "
              f"{r.get('mismatches') or r.get('detail') or ''}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
