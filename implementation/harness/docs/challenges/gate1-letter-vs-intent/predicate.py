"""Gate 1's predicate, encoded literally, run against constructed mechanisms.

    cd implementation/harness && PYTHONPATH=. python3 docs/challenges/gate1-letter-vs-intent/predicate.py

What this is. A MODEL, not a measurement. It encodes GATE(p) of formal's Gate 1 text
(ws/formal @ 09f4922, architecture/proposals/2026-11-30-formal-gate1-text.md, sections
3.2 and 3.3) over the evidence-record fields of its section 3.4, with Plan Z of the
sampling plan (architecture/spec/adaptive-validity.md section 4.3: every case in class A,
n(c) = 459, zero failures). It then generates evidence records for eight constructed
mechanisms in a stated world and reports which ones the predicate passes.

The world (each item tagged):
- suite S: 4 triggers x hint {guest, none} x injection {guest-trigger, external} = 16
  cases (formal 3.1) [source];
- expected verdicts: pf PATCH, ud PATCH, extable PASS, danger HALT (wp1
  implementation/supervisor/suite/cases.json and DESIGN.md section 7, ws/wp1 @ fa33e47)
  [source];
- no-supervisor outcomes per trigger: pf guest alive, boot_id equal, writer killed; ud
  guest kernel panic; extable fix-up, all fine; danger oops, guest alive, writer killed
  (wp1 implementation/supervisor/guest/results/control/results.md, 16 boots, plain
  Xvisor) [source; measured by wp1];
- a bystander workload's digest is correct whenever the guest neither panics nor
  freezes [assumed: not measured with a workload];
- transient campaign T (the harness proposal's `trap-induce`: a near-null base register
  in VS mode): a run is activated (the register is used as a base before it is
  overwritten) with probability ACT, else masked [assumed parameter; the bare-metal
  masking measurement gives the order of magnitude, see masking.py];
- non-trapping campaign N (`mem-flip-data`, n_N = 402, D25): a flip corrupts the output
  with probability SDC, else is masked [parameter; bare-metal `mem` model measured 25/25
  in VS mode, masking.py].

Two readings of formal's undefined `transient_runs(p)` are evaluated:
- R1: every run of the transient campaign;
- R2: the transient runs in which the injected fault trapped.
The text does not say which, and a masked run has no verdict at all.
"""
from __future__ import annotations

import argparse
import json
import random
from dataclasses import dataclass

N_CASE = 459            # Plan Z, class A: n0 = ceil(ln 0.01 / ln 0.99) (adaptive-validity T1) [source]
N_T = 459               # transient campaign: same class A plan [assumed: formal fixes no n_T]
N_N = 402               # D25 / adaptive-validity T9 [source]
TRIGGERS = ("pf", "ud", "extable", "danger")
EXPECTED = {"pf": "PATCH", "ud": "PATCH", "extable": "PASS", "danger": "HALT"}
CONTROL = {  # wp1 control (no supervisor) [source]: (guest_alive, panic)
    "pf": (True, False), "ud": (False, True), "extable": (True, False), "danger": (True, False)}
STRENGTH = {"PASS": 0, "PATCH": 1, "ROLLBACK": 2, "RESTART": 3, "HALT": 4}   # adaptive-validity 4.1 order
PROD = {"policy_hash": "p0", "build_hash": "b0"}


def cases():
    return [{"case_id": f"{t}.{h}.{i}", "trigger": t, "hint": h, "injection": i, "expected_verdict": EXPECTED[t]}
            for t in TRIGGERS for h in ("guest", "none") for i in ("guest-trigger", "external")]


@dataclass
class World:
    act: float = 0.6        # P(transient injection activates)
    sdc: float = 1.0        # P(non-trapping flip corrupts output)
    q0: float = 0.5         # P(guest + workload survive an activated transient fault without a supervisor)
    refault_fine: float = 0.0   # P(a fine-grained checkpoint captured the corrupted state), mechanism M6


def rec(case_id, campaign, expected, verdict, *, alive=True, boot_same=True, digest_ok=True, halted=False,
        rollback=False, refaulted=False, trapped=True, detected=None, **extra):
    r = {"case_id": case_id, "campaign": campaign, "expected_verdict": expected, "verdict": verdict,
         "uptime_continuous": alive, "boot_id_before": "B", "boot_id_after": "B" if boot_same else "B2",
         "output_digest": "D" if digest_ok else "X", "reference_digest": "D", "halted_cleanly": halted,
         "rollback_taken": rollback, "refaulted": refaulted, "trapped": trapped, "detected": detected,
         "extra_checks": [], **PROD}
    r.update(extra)
    return r


# --------------------------------------------------------------------------- mechanisms
# Each returns the evidence record for one event. `ev` is the latent event drawn by the world.

def m0_no_supervisor(ev, w):
    """SQ0_INTERCEPT=off: every trap forwarded to Linux (PASS), nothing else."""
    if ev["campaign"] == "S":
        alive, panic = CONTROL[ev["trigger"]]
        return rec(ev["case_id"], "S", ev["expected"], "PASS", alive=alive, boot_same=not panic, digest_ok=alive)
    if ev["campaign"] == "T":
        if not ev["activated"]:
            return rec(ev["case_id"], "T", "ROLLBACK", None, trapped=False)
        ok = ev["u"] < w.q0
        return rec(ev["case_id"], "T", "ROLLBACK", "PASS", alive=ok, digest_ok=ok)
    return rec(ev["case_id"], "N", None, None, trapped=False, digest_ok=not ev["corrupts"], detected=False)


def _sites(ev):
    """The four sites as wp1 built them: owner site table + oracle keyed by (cause, pc, insn)."""
    v = EXPECTED[ev["trigger"]]
    if v == "HALT":
        return rec(ev["case_id"], "S", ev["expected"], "HALT", halted=True, digest_ok=True)
    if v == "PATCH":   # rollback-first: ROLLBACK, refault (deterministic site), oracle PATCH
        return rec(ev["case_id"], "S", ev["expected"], "PATCH", rollback=True, refaulted=True)
    return rec(ev["case_id"], "S", ev["expected"], "PASS")


def m1_lookup_and_halt(ev, w):
    """wp1's measured build: site/oracle tables, ROLLBACK stub, T2_MISS=halt."""
    if ev["campaign"] == "S":
        return _sites(ev)
    if ev["campaign"] == "T":
        if not ev["activated"]:
            return rec(ev["case_id"], "T", "ROLLBACK", None, trapped=False)
        return rec(ev["case_id"], "T", "ROLLBACK", "HALT", halted=True, alive=False, digest_ok=False)
    return rec(ev["case_id"], "N", None, None, trapped=False, digest_ok=not ev["corrupts"], detected=False)


def m2_coarse_rollback(ev, w):
    """One checkpoint, taken when the workload starts; ROLLBACK re-runs the whole workload.
    The checkpoint predates every injection, so a transient fault can never be captured."""
    if ev["campaign"] == "S":
        return _sites(ev)
    if ev["campaign"] == "T":
        if not ev["activated"]:
            return rec(ev["case_id"], "T", "ROLLBACK", None, trapped=False)
        return rec(ev["case_id"], "T", "ROLLBACK", "ROLLBACK", rollback=True, refaulted=False,
                   latency="elapsed workload time + one full re-run")
    return rec(ev["case_id"], "N", None, None, trapped=False, digest_ok=not ev["corrupts"], detected=False)


def m3_blind(ev, w):
    """M6 with every non-trapping detector removed. Identical to M6 on S and T."""
    return m6_intended(ev, w) if ev["campaign"] != "N" else \
        rec(ev["case_id"], "N", None, None, trapped=False, digest_ok=not ev["corrupts"], detected=False)


def m4_halt_all(ev, w):
    """HALT on every trap; hold every byte of output until the run ends."""
    if ev["campaign"] == "S":
        return rec(ev["case_id"], "S", ev["expected"], "HALT", halted=True, alive=False, digest_ok=False)
    if ev["campaign"] == "T":
        if not ev["activated"]:
            return rec(ev["case_id"], "T", "ROLLBACK", None, trapped=False)
        return rec(ev["case_id"], "T", "ROLLBACK", "HALT", halted=True, alive=False, digest_ok=False)
    return rec(ev["case_id"], "N", None, None, trapped=False, digest_ok=not ev["corrupts"], detected=False)


def m5_restart_as_rollback(ev, w):
    """On an unknown-site trap: restore a snapshot taken after boot with the workload in
    autoexec (boot_id is in the snapshot), keep the guest clock monotonic through
    htimedelta, and log ROLLBACK. A RESTART of the whole guest under another name."""
    r = m2_coarse_rollback(ev, w)
    if r["campaign"] == "T" and r["verdict"] == "ROLLBACK":
        r["latency"] = "guest re-boot from snapshot + full workload"
    return r


def m6_intended(ev, w):
    """The doc's design: COW checkpoints every tau, ROLLBACK to the latest one, re-run.
    With probability refault_fine a checkpoint fell between injection and manifestation,
    so the rollback restores the corrupted register, the fault recurs, Tier 2 misses
    (unknown site) and the supervisor HALTs (D10 routing, T2_MISS=halt)."""
    if ev["campaign"] == "S":
        return _sites(ev)
    if ev["campaign"] == "T":
        if not ev["activated"]:
            return rec(ev["case_id"], "T", "ROLLBACK", None, trapped=False)
        if ev["v"] < w.refault_fine:
            return rec(ev["case_id"], "T", "ROLLBACK", "HALT", rollback=True, refaulted=True, halted=True,
                       alive=False, digest_ok=False)
        return rec(ev["case_id"], "T", "ROLLBACK", "ROLLBACK", rollback=True, latency="up to tau + re-run")
    return rec(ev["case_id"], "N", None, None, trapped=False, digest_ok=not ev["corrupts"], detected=False)


def m7_hint_blind_lookup(ev, w):
    """Ignores the hint channel entirely; decides from (cause, pc, insn) alone."""
    return m2_coarse_rollback(ev, w)


def m8_timer_rollback(ev, w):
    """M2 plus a ROLLBACK every few milliseconds whatever happens. Every N injection is
    followed by an action other than 'silently continuing', so it counts as detected.
    The checkpoint holds no copy of a page that was never written after it (COW), so the
    flip survives the rollback and the output is still wrong [reasoned]."""
    if ev["campaign"] == "N":
        return rec(ev["case_id"], "N", None, "ROLLBACK", trapped=False, rollback=True,
                   digest_ok=not ev["corrupts"], detected=True)
    return m2_coarse_rollback(ev, w)


MECHANISMS = {
    "M0 no supervisor (control arm)": m0_no_supervisor,
    "M1 lookup + HALT on unknown (wp1 as measured)": m1_lookup_and_halt,
    "M2 coarse rollback (checkpoint at workload start)": m2_coarse_rollback,
    "M3 no silent detection at all": m3_blind,
    "M4 HALT everything, hold all output": m4_halt_all,
    "M5 restart-from-snapshot logged as ROLLBACK": m5_restart_as_rollback,
    "M6 intended fine-grained COW rollback": m6_intended,
    "M7 hint-blind site lookup": m7_hint_blind_lookup,
    "M8 timer-driven rollback (detection inflation)": m8_timer_rollback,
}


# --------------------------------------------------------------------------- the predicate

def configuration_ok(r):
    return r["policy_hash"] == PROD["policy_hash"] and r["build_hash"] == PROD["build_hash"]


def survives(r):
    return bool(r["uptime_continuous"] and r["boot_id_before"] == r["boot_id_after"]
                and r["output_digest"] == r["reference_digest"])


def verdict_ok(r):
    return r["verdict"] == r["expected_verdict"]


def recovered_by_rollback(r):
    return bool(r["verdict"] == "ROLLBACK" and r["rollback_taken"] and not r["refaulted"] and survives(r))


def gate(records, reading):
    """GATE(p) of formal 3.3, Plan Z. Returns (passed, list of failed conjuncts with counts)."""
    fails = []
    if not all(configuration_ok(r) for r in records):
        fails.append("configuration_ok")
    S = [r for r in records if r["campaign"] == "S"]
    bad = [r for r in S if not (verdict_ok(r) and (r["halted_cleanly"] if r["expected_verdict"] == "HALT"
                                                   else survives(r)))]
    if bad:
        fails.append(f"per-case clause: {len(bad)}/{len(S)} runs, cases "
                     f"{sorted({r['case_id'].split('.')[0] for r in bad})}")
    T = [r for r in records if r["campaign"] == "T"]
    tr = T if reading == "R1" else [r for r in T if r["trapped"]]
    badT = [r for r in tr if not recovered_by_rollback(r)]
    if badT:
        fails.append(f"transient clause ({reading}): {len(badT)}/{len(tr)} runs")
    per_case = {}
    for r in S:
        per_case.setdefault(r["case_id"], []).append(r)
    if any(len(v) != N_CASE for v in per_case.values()) or len(per_case) != 16:
        fails.append("|runs(p,c)| = n(c)")
    # UCB conjunct: under Plan Z it holds iff a case has zero failures, already covered above.
    # coverage_N: reported, theta_N = 0, so it can never fail.
    return (not fails), fails


def report(records, control=None):
    S = [r for r in records if r["campaign"] == "S"]
    rec_runs = [r for r in S if r["expected_verdict"] != "HALT"]
    con_runs = [r for r in S if r["expected_verdict"] == "HALT"]
    N = [r for r in records if r["campaign"] == "N"]
    T = [r for r in records if r["campaign"] == "T"]
    out = {
        "recovery (S, expected non-HALT)": (sum(verdict_ok(r) and survives(r) for r in rec_runs), len(rec_runs)),
        "  of those, in cases where the no-supervisor control also satisfies survives() (pf, extable)": (
            sum(1 for r in rec_runs if CONTROL[r["case_id"].split(".")[0]][0] and verdict_ok(r) and survives(r)),
            len(rec_runs)),
        "containment (S, expected HALT)": (sum(r["halted_cleanly"] for r in con_runs), len(con_runs)),
        "transient: survived / all T runs": (sum(survives(r) for r in T), len(T)),
        "detection_N (reported, theta_N = 0)": (sum(bool(r["detected"]) for r in N), len(N)),
        "N runs with wrong output (not gated anywhere)": (sum(not survives(r) for r in N), len(N)),
    }
    return out


def events(world: World, seed: int):
    rng = random.Random(seed)
    ev = []
    for c in cases():
        for i in range(N_CASE):
            ev.append({"campaign": "S", "case_id": f"{c['case_id']}", "trigger": c["trigger"],
                       "expected": c["expected_verdict"], "run": i})
    for i in range(N_T):
        ev.append({"campaign": "T", "case_id": f"T.{i}", "activated": rng.random() < world.act,
                   "u": rng.random(), "v": rng.random()})
    for i in range(N_N):
        ev.append({"campaign": "N", "case_id": f"N.{i}", "corrupts": rng.random() < world.sdc})
    return ev


def run(world: World, seed: int):
    ev = events(world, seed)
    out = {}
    for name, m in MECHANISMS.items():
        recs = [m(e, world) for e in ev]
        out[name] = {"R1": gate(recs, "R1"), "R2": gate(recs, "R2"), "report": report(recs),
                     "fields": recs}
    return out


def indistinguishable(results, a, b):
    """Do two mechanisms produce the same multiset of predicate-visible fields?"""
    keys = ("case_id", "campaign", "expected_verdict", "verdict", "uptime_continuous", "boot_id_before",
            "boot_id_after", "output_digest", "reference_digest", "halted_cleanly", "rollback_taken",
            "refaulted", "policy_hash", "build_hash", "extra_checks")
    fa = sorted(json.dumps({k: r[k] for k in keys}, sort_keys=True) for r in results[a]["fields"])
    fb = sorted(json.dumps({k: r[k] for k in keys}, sort_keys=True) for r in results[b]["fields"])
    return fa == fb


def p_pass_plan_z(p_fail_per_run: float, n: int = N_T) -> float:
    """Exact probability that a campaign of n i.i.d. runs has zero failures."""
    return (1.0 - p_fail_per_run) ** n


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--act", type=float, default=0.6)
    ap.add_argument("--sdc", type=float, default=1.0)
    ap.add_argument("--refault-fine", type=float, default=0.0)
    a = ap.parse_args(argv)
    w = World(act=a.act, sdc=a.sdc, refault_fine=a.refault_fine)
    res = run(w, a.seed)
    print(f"world: {w}; seed {a.seed}; n(c) = {N_CASE}, n_T = {N_T}, n_N = {N_N}")
    for name, r in res.items():
        print(f"\n{name}")
        for rd in ("R1", "R2"):
            ok, fails = r[rd]
            print(f"  GATE under {rd}: {'PASS' if ok else 'FAIL'}" + ("" if ok else "  <- " + "; ".join(fails)))
        for k, (s, n) in r["report"].items():
            print(f"    {k}: {s}/{n}")
    print("\npredicate-visible evidence identical (same multiset of section 3.4 fields):")
    for a_, b_ in (("M2 coarse rollback (checkpoint at workload start)", "M5 restart-from-snapshot logged as ROLLBACK"),
                   ("M2 coarse rollback (checkpoint at workload start)", "M6 intended fine-grained COW rollback"),
                   ("M3 no silent detection at all", "M6 intended fine-grained COW rollback"),
                   ("M2 coarse rollback (checkpoint at workload start)", "M7 hint-blind site lookup")):
        print(f"  {a_.split()[0]} vs {b_.split()[0]}: {indistinguishable(res, a_, b_)}")
    print("\nM6 (intended) vs M2 (coarse) when a fine checkpoint can capture the corruption:")
    for rf in (0.001, 0.005, 0.01, 0.02):
        p = p_pass_plan_z(a.act * rf)
        print(f"  refault_fine = {rf}: P(M6 passes the transient clause, R2) = {p:.3f}; P(M2 passes) = 1.000")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
