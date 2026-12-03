"""Masking baseline of the bare-metal Gate 1 prototype: how often a run "survives" with no recovery at all.

    cd implementation/harness
    for m in gpr mem text; do
      PYTHONPATH=. python3 -m sq0h.gate1.proto --runs 30 --seed 31337 --model $m --out <DIR>/mask-$m
    done
    PYTHONPATH=. python3 docs/challenges/gate1-letter-vs-intent/masking.py <DIR>/mask-gpr <DIR>/mask-mem <DIR>/mask-text

The prototype's HS stand-in has no recovery mechanism (sq0h/gate1/README.md, "Target"), so
every `survived` run is a masked fault: the counterfactual a supervisor would be credited
with if the gate counted survival without a control arm.

Two classifications are reported side by side:
- by hart mode at the stop (what proto.py does, D-exp-framework-01);
- by ownership of the corrupted state (D-exp-framework-05): `mem` and `text` always corrupt
  guest-owned state; `gpr` corrupts the register file of whatever mode the hart is in.
`late` runs (the workload had already finished) are excluded and counted.

Intervals: Clopper-Pearson, from sq0h.stats.proportion_ci; n fixed in advance (30 per
model), class counts random (they depend on where the stop lands), so the intervals are
conditional on the class count.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from sq0h.stats import proportion_ci


def load(d: Path) -> tuple[dict, list[dict]]:
    meta = json.loads((d / "summary.json").read_text())["meta"]
    runs = [json.loads(l) for l in (d / "runs.jsonl").read_text().splitlines() if l.strip()]
    return meta, runs


def owner(r: dict) -> str:
    if r["model"] in ("mem", "text"):
        return "guest"
    return {"VS": "guest", "VU": "guest", "HS": "hypervisor", "M": "firmware"}.get(r.get("mode"), "unclassified")


def line(label: str, k: int, n: int) -> str:
    if n == 0:
        return f"| {label} | 0/0 | - | - | - |"
    two = proportion_ci(k, n, 0.95)
    lo = proportion_ci(k, n, 0.95, sides="lower")
    hi = proportion_ci(k, n, 0.95, sides="upper")
    return (f"| {label} | {k}/{n} | [{two.lo:.3f}, {two.hi:.3f}] | {lo.lo:.3f} | {hi.hi:.3f} |")


def main(dirs: list[str]) -> int:
    allruns = []
    print("| campaign | ELF sha256 (16) | QEMU | reference digest | reference s | started | finished |")
    print("|---|---|---|---|---|---|---|")
    for d in map(Path, dirs):
        meta, runs = load(d)
        allruns += runs
        print(f"| {meta['model']} seed {meta['seed']} n {meta['runs']} | {meta['elf_sha256'][:16]} | "
              f"{meta['qemu'].split('(')[0].strip()} | {meta['reference']['digest']} | "
              f"{meta['reference']['duration_s']:.3f} | {meta['started']} | {meta['finished']} |")
    print()
    hdr = "| class | masked (survived) k/n | 95% two-sided CP | one-sided 95% lower | one-sided 95% upper |\n|---|---|---|---|---|"
    late = [r for r in allruns if r["outcome"] == "late"]
    use = [r for r in allruns if r["outcome"] != "late"]
    print(f"late runs excluded: {len(late)} ({', '.join(r['model'] + '#' + str(r['run']) for r in late)})\n")
    print("By hart mode at the stop (proto.py's classification):\n")
    print(hdr)
    for m in ("gpr", "mem", "text"):
        for cls in ("workload", "hypervisor-firmware"):
            rs = [r for r in use if r["model"] == m and r.get("class") == cls]
            print(line(f"{m}, {cls}", sum(r["outcome"] == "survived" for r in rs), len(rs)))
    print("\nBy ownership of the corrupted state (D-exp-framework-05):\n")
    print(hdr)
    for m in ("gpr", "mem", "text"):
        rs = [r for r in use if r["model"] == m and owner(r) == "guest"]
        print(line(f"{m}, guest-owned", sum(r["outcome"] == "survived" for r in rs), len(rs)))
    rs = [r for r in use if owner(r) == "guest"]
    print(line("all models, guest-owned (pooled; models differ, so this is a mix, not a rate)",
               sum(r["outcome"] == "survived" for r in rs), len(rs)))
    print("\nOutcome counts, guest-owned runs:\n")
    print("| model | survived | sdc | trapped | hang | other | n |\n|---|---|---|---|---|---|---|")
    for m in ("gpr", "mem", "text"):
        rs = [r for r in use if r["model"] == m and owner(r) == "guest"]
        c = {o: sum(r["outcome"] == o for r in rs) for o in ("survived", "sdc", "trapped", "hang", "other")}
        print(f"| {m} | {c['survived']} | {c['sdc']} | {c['trapped']} | {c['hang']} | {c['other']} | {len(rs)} |")
    print("\nOf the guest-owned runs that were NOT masked, how many trapped (the only ones a trap-driven "
          "supervisor can see) and how many stayed silent (sdc or hang):\n")
    print(hdr.replace("masked (survived)", "trapped"))
    tot_t = tot_n = 0
    for m in ("gpr", "mem", "text"):
        rs = [r for r in use if r["model"] == m and owner(r) == "guest" and r["outcome"] != "survived"]
        k = sum(r["outcome"] == "trapped" for r in rs)
        tot_t += k
        tot_n += len(rs)
        print(line(f"{m}, guest-owned, not masked", k, len(rs)))
    print(line("all models (pooled mix)", tot_t, tot_n))
    print("\nDilution: with masked fraction m, a supervisor whose failure rate on activated faults is q shows "
          "(1 - m) q per injected run. Largest q that still passes a zero-failure plan as often as a q = 0.01 "
          "system without masking, by model (point estimate of m, guest-owned):\n")
    for m in ("gpr", "mem", "text"):
        rs = [r for r in use if r["model"] == m and owner(r) == "guest"]
        mm = sum(r["outcome"] == "survived" for r in rs) / len(rs)
        print(f"- {m}: m = {mm:.3f}; q = 0.01 / (1 - m) = {0.01 / (1 - mm) if mm < 1 else float('inf'):.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
