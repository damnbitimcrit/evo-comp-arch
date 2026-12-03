"""Attributable recovery: Gate 1 credits only survival beyond what occurs without intervention.

Owner, on Gate 1: "If faults naturally disappear without intervention, ECA must
not take credit for healing them." On this prototype about half of the
guest-owned injections are masked (challenge gate1-letter-vs-intent §3), so a
survival count without a control arm credits the supervisor for the fault model.

Estimand (unpaired). Over ONE injection distribution F (fault model, target
draw, stop-instant distribution, workload, SUT build except the supervisor):

    Delta = P(S = 1 | supervisor arm) - P(S = 1 | control arm)

where S = 1 means the run `survived` (full output stream equal to the
fault-free reference). Gate 1 credits only Delta, never P(S = 1 | supervisor).
`credited_lower_bound` is max(0, L), L the lower end of the interval below.

Intervals. Two are reported for each design, and they answer different needs:
- Newcombe's score intervals (unpaired: Newcombe 1998, Statistics in Medicine
  17:873-890, method 10, from the two Wilson score intervals; paired: Newcombe
  1998, Statistics in Medicine 17:2635-2650, method 10). Close to nominal on
  average, but APPROXIMATE: exact enumeration found coverage 0.885 for the
  paired interval at n = 25, p = (0.6, 0.02, 0.08, 0.3) [computed:
  tests/test_gate1_attribution.py].
- A Bonferroni combination of exact Clopper-Pearson intervals, with coverage
  GUARANTEED >= the level for every parameter value (union bound over two
  intervals at level 1 - alpha/2 each): unpaired, [lo1 - hi0, hi1 - lo0];
  paired, Delta = p_d (2 pi - 1) over the box of p_d = P(discordant) and
  pi = P(S1 = 1 | discordant). Conservative (wider).
Gate 1's credit, `credited_lower_bound`, uses the guaranteed interval. An exact
unconditional interval (tighter, still guaranteed) is not implemented [open].

Population rule, fixed before any run (review of this module's design): the
estimand is over all drawn injections of the class that are ELIGIBLE in their
arm (guest-owned, live at the instant, no exclusion). Exclusions depend on
timing and a real supervisor can change timing, so each arm's exclusion counts
and their difference are reported next to Delta; a large difference means the
two conditional populations differ and Delta is not interpretable alone.

Paired design. Each draw (seed, run index) fixes the delay fraction, the step
count, the target and the bit; the same draw runs in both arms (proto.py
derives every draw from SeedSequence([seed, index]), independent of --arm).
For pairs eligible in both arms, with a = #(S1=1, S0=1), b = #(S1=1, S0=0),
c = #(S1=0, S0=1), d = #(S1=0, S0=0), n = a + b + c + d:
- Delta = (b - c) / n, with both paired intervals above. When survival in the
  two arms is positively correlated within pairs, the paired intervals are
  narrower than the unpaired ones at the same n: more power (tested by exact
  expected width).
- Attributable recovery AR = P(S1 = 1 | S0 = 0) = b / (b + d) and harm
  H = P(S1 = 0 | S0 = 1) = c / (a + c), each with a Clopper-Pearson interval
  conditional on its denominator; McNemar's exact test of b against c.
- Pairs eligible in only one arm are counted and reported, never dropped.

Limit of the paired design (stated, not solved). The prototype's delay is
wall-clock, so the two runs of a pair stop at different instructions (pc, mode
and virtual time are recorded). Pairs then share the draw, not the fault event:
AR and H mix the supervisor's effect with stop-instant variation, and Delta's
paired interval is still valid for Delta (pairs remain independent of each
other) but gains less. On the prototype the two arms are the SAME system (the
stand-in has no recovery), so the discordance rate (b + c) / n measures that
variation directly: a pairing-noise floor that a real AR or H must exceed.
Deterministic replay (an instruction-count stop) would remove it.

Tags: method citations are from memory of the papers [unverified as citations];
the unpaired implementation reproduces seven of the eight worked examples of
Newcombe's Table II as I recall them, to four decimals (the eighth, 6/7 - 2/7,
does not match my recollection and is left out of the test, not forced).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from sq0h.stats import proportion_ci


@dataclass
class DiffCI:
    estimand: str
    estimate: float
    lo: float
    hi: float
    level: float
    method: str
    n1: int
    n0: int
    note: str = ""

    @property
    def credited_lower_bound(self) -> float:
        """Survival Gate 1 may attribute to the supervisor: max(0, lower end).
        The lower end of a two-sided interval at level L is a one-sided bound at
        level (1 + L) / 2 (0.975 for L = 0.95)."""
        return max(0.0, self.lo)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["credited_lower_bound"] = self.credited_lower_bound
        d["one_sided_level_of_lo"] = (1 + self.level) / 2
        return d


def _z(level: float) -> float:
    from scipy.stats import norm
    return float(norm.ppf(0.5 + level / 2))


def wilson(k: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """Wilson score interval for k successes in n trials (no continuity correction)."""
    if n < 1 or not 0 <= k <= n:
        raise ValueError("need 0 <= k <= n, n >= 1")
    z = _z(level)
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def newcombe_unpaired(k1: int, n1: int, k0: int, n0: int, level: float = 0.95) -> DiffCI:
    """Newcombe's hybrid score interval (method 10) for p1 - p0, independent samples."""
    p1, p0 = k1 / n1, k0 / n0
    l1, u1 = wilson(k1, n1, level)
    l0, u0 = wilson(k0, n0, level)
    d = p1 - p0
    lo = d - math.sqrt((p1 - l1) ** 2 + (u0 - p0) ** 2)
    hi = d + math.sqrt((u1 - p1) ** 2 + (p0 - l0) ** 2)
    return DiffCI("P(S|supervisor) - P(S|control)", d, max(-1.0, lo), min(1.0, hi), level,
                  "Newcombe hybrid score (1998, method 10); approximate coverage", n1, n0)


def newcombe_paired(a: int, b: int, c: int, d: int, level: float = 0.95) -> DiffCI:
    """Newcombe's interval (paired, method 10) for p1 - p0 = (b - c) / n.

    Cells: a (S1=1, S0=1), b (S1=1, S0=0), c (S1=0, S0=1), d (S1=0, S0=0)."""
    n = a + b + c + d
    if n < 1 or min(a, b, c, d) < 0:
        raise ValueError("need non-negative cells with n >= 1")
    p1, p0 = (a + b) / n, (a + c) / n
    l1, u1 = wilson(a + b, n, level)
    l0, u0 = wilson(a + c, n, level)
    den = (a + b) * (c + d) * (a + c) * (b + d)
    phi = (a * d - b * c) / math.sqrt(den) if den > 0 else 0.0
    est = p1 - p0
    dl = (p1 - l1) ** 2 - 2 * phi * (p1 - l1) * (u0 - p0) + (u0 - p0) ** 2
    du = (u1 - p1) ** 2 - 2 * phi * (u1 - p1) * (p0 - l0) + (p0 - l0) ** 2
    lo = est - math.sqrt(max(dl, 0.0))
    hi = est + math.sqrt(max(du, 0.0))
    return DiffCI("P(S1=1) - P(S0=1), paired", est, max(-1.0, lo), min(1.0, hi), level,
                  "Newcombe paired (1998, method 10, phi-corrected Wilson limits); approximate coverage", n, n,
                  note=f"phi={phi:.4f}")


def _cp2(k: int, n: int, level: float) -> tuple[float, float]:
    ci = proportion_ci(k, n, level)
    return ci.lo, ci.hi


def bonferroni_cp_unpaired(k1: int, n1: int, k0: int, n0: int, level: float = 0.95) -> DiffCI:
    """Guaranteed-coverage interval for p1 - p0: each proportion's Clopper-Pearson
    interval at level 1 - alpha/2, combined by the union bound."""
    lvl = 1 - (1 - level) / 2
    l1, u1 = _cp2(k1, n1, lvl)
    l0, u0 = _cp2(k0, n0, lvl)
    return DiffCI("P(S|supervisor) - P(S|control)", k1 / n1 - k0 / n0, l1 - u0, u1 - l0, level,
                  "Bonferroni of two Clopper-Pearson intervals at 1 - alpha/2; coverage >= level guaranteed", n1, n0)


def bonferroni_cp_paired(a: int, b: int, c: int, d: int, level: float = 0.95) -> DiffCI:
    """Guaranteed-coverage interval for (p10 - p01) from paired counts.

    Delta = p_d (2 pi - 1), p_d = P(discordant) and pi = P(S1 = 1 | discordant).
    Clopper-Pearson intervals at 1 - alpha/2 for p_d (from b + c of n) and for pi
    (from b of b + c, conditionally exact; [0, 1] when b + c = 0) hold jointly
    with probability >= level (union bound); the interval is Delta's range over
    that box."""
    n, m = a + b + c + d, b + c
    lvl = 1 - (1 - level) / 2
    dl, du = _cp2(m, n, lvl)
    pl, pu = _cp2(b, m, lvl) if m else (0.0, 1.0)
    vals = [x * (2 * y - 1) for x in (dl, du) for y in (pl, pu)]
    return DiffCI("P(S1=1) - P(S0=1), paired", (b - c) / n, min(vals), max(vals), level,
                  "Bonferroni of Clopper-Pearson for P(discordant) and P(S1=1|discordant); coverage >= level "
                  "guaranteed", n, n)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value: b ~ Bin(b + c, 1/2) under no effect."""
    from scipy.stats import binom
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    return float(min(1.0, 2 * binom.cdf(k, m, 0.5)))


# ----------------------------------------------------------------------------
# From run records (proto.py runs.jsonl)
# ----------------------------------------------------------------------------

def eligible(rec: dict, owner: str = "guest") -> bool:
    """In the estimand's population: the class's owner, live, no exclusion."""
    return rec.get("owner") == owner and not rec.get("excluded_reason")


def survived(rec: dict) -> int:
    return int(rec.get("outcome") == "survived")


def unpaired(sup: list[dict], ctl: list[dict], owner: str = "guest", level: float = 0.95) -> dict:
    s1 = [r for r in sup if eligible(r, owner)]
    s0 = [r for r in ctl if eligible(r, owner)]
    out = {"population": f"owner={owner}, live, not excluded; per arm",
           "supervisor": {"drawn": len(sup), "eligible": len(s1), "survived": sum(map(survived, s1))},
           "control": {"drawn": len(ctl), "eligible": len(s0), "survived": sum(map(survived, s0))}}
    for arm, rs, allr in (("supervisor", s1, sup), ("control", s0, ctl)):
        excl = {}
        for r in allr:
            if r.get("owner") == owner and r.get("excluded_reason"):
                excl[r["excluded_reason"]] = excl.get(r["excluded_reason"], 0) + 1
        out[arm]["excluded"] = excl
        if rs:
            ci = proportion_ci(out[arm]["survived"], len(rs), level)
            out[arm]["survival_ci"] = [ci.lo, ci.hi]
    if s1 and s0:
        k1, k0 = out["supervisor"]["survived"], out["control"]["survived"]
        out["delta"] = bonferroni_cp_unpaired(k1, len(s1), k0, len(s0), level).as_dict()
        out["delta_newcombe"] = newcombe_unpaired(k1, len(s1), k0, len(s0), level).as_dict()
        e1 = sum(1 for r in sup if r.get("owner") == owner and r.get("excluded_reason"))
        e0 = sum(1 for r in ctl if r.get("owner") == owner and r.get("excluded_reason"))
        n1 = sum(1 for r in sup if r.get("owner") == owner)
        n0 = sum(1 for r in ctl if r.get("owner") == owner)
        if n1 and n0:
            out["exclusion_difference"] = newcombe_unpaired(e1, n1, e0, n0, level).as_dict()
            out["exclusion_difference"]["estimand"] = "P(excluded|supervisor) - P(excluded|control)"
    return out


def pair_records(sup: list[dict], ctl: list[dict]) -> list[tuple[dict, dict]]:
    """Pairs by (seed, run index, model); the draw (target, bit, delay, steps) must agree."""
    key = lambda r: (r.get("seed"), r.get("run"), r.get("model"))
    c = {key(r): r for r in ctl}
    pairs = []
    for r in sup:
        k = key(r)
        if k in c:
            if r.get("choice") != c[k].get("choice"):
                raise ValueError(f"pair {k}: the two arms drew different targets; not the same draw")
            pairs.append((r, c[k]))
    return pairs


def paired(pairs: list[tuple[dict, dict]], owner: str = "guest", level: float = 0.95) -> dict:
    both = [(s, c) for s, c in pairs if eligible(s, owner) and eligible(c, owner)]
    only_sup = sum(1 for s, c in pairs if eligible(s, owner) and not eligible(c, owner))
    only_ctl = sum(1 for s, c in pairs if eligible(c, owner) and not eligible(s, owner))
    a = sum(1 for s, c in both if survived(s) and survived(c))
    b = sum(1 for s, c in both if survived(s) and not survived(c))
    cc = sum(1 for s, c in both if not survived(s) and survived(c))
    d = sum(1 for s, c in both if not survived(s) and not survived(c))
    n = len(both)
    out = {"pairs_drawn": len(pairs), "pairs_eligible_in_both": n,
           "eligible_in_supervisor_arm_only": only_sup, "eligible_in_control_arm_only": only_ctl,
           "table": {"a_S1=1_S0=1": a, "b_S1=1_S0=0": b, "c_S1=0_S0=1": cc, "d_S1=0_S0=0": d}}
    if not n:
        return out
    out["delta"] = bonferroni_cp_paired(a, b, cc, d, level).as_dict()
    out["delta_newcombe"] = newcombe_paired(a, b, cc, d, level).as_dict()
    out["mcnemar_exact_p"] = mcnemar_exact(b, cc)
    disc = proportion_ci(b + cc, n, level)
    out["discordance"] = {"k": b + cc, "n": n, "rate": (b + cc) / n, "ci": [disc.lo, disc.hi],
                          "method": disc.method}
    if b + d:
        ci = proportion_ci(b, b + d, level)
        out["attributable_recovery"] = {"k": b, "n": b + d, "rate": b / (b + d), "ci": [ci.lo, ci.hi],
                                        "estimand": "P(S1=1 | S0=0), conditional on the paired control"}
    if a + cc:
        ci = proportion_ci(cc, a + cc, level)
        out["harm"] = {"k": cc, "n": a + cc, "rate": cc / (a + cc), "ci": [ci.lo, ci.hi],
                       "estimand": "P(S1=0 | S0=1), conditional on the paired control"}
    same = [(s, c) for s, c in both if s.get("pc") == c.get("pc") and s.get("mode") == c.get("mode")]
    out["same_stop_instruction"] = {"k": len(same), "n": n,
                                    "note": "pairs whose two runs injected at the same pc and mode; with "
                                            "wall-clock stops the rest share the draw, not the fault event"}
    dv = [abs(int(s["vclock_at_injection"]) - int(c["vclock_at_injection"])) for s, c in both
          if s.get("vclock_at_injection") is not None and c.get("vclock_at_injection") is not None]
    if dv:
        dv.sort()
        out["stop_distance_virtual_ns"] = {"n": len(dv), "median": dv[len(dv) // 2], "min": dv[0], "max": dv[-1],
                                           "note": "|virtual time at injection, supervisor - control| per pair "
                                                   "(icount ns, shift 0: about one instruction per ns)"}
    return out


def load_runs(d: Path) -> list[dict]:
    return [json.loads(l) for l in (Path(d) / "runs.jsonl").read_text().splitlines() if l.strip()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m sq0h.gate1.attribution",
                                 description="Attributable survival: supervisor arm against the no-supervisor control")
    ap.add_argument("supervisor_dir")
    ap.add_argument("control_dir")
    ap.add_argument("--owner", default="guest")
    ap.add_argument("--level", type=float, default=0.95)
    a = ap.parse_args(argv)
    sup, ctl = load_runs(Path(a.supervisor_dir)), load_runs(Path(a.control_dir))
    res = {"unpaired": unpaired(sup, ctl, a.owner, a.level), "paired": paired(pair_records(sup, ctl), a.owner, a.level)}
    print(json.dumps(res, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
