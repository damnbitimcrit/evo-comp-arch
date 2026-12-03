"""How long would Gate 1 take under TCG on this host, at the sampling plan's sizes?

    cd implementation/harness && PYTHONPATH=. python3 docs/challenges/gate1-letter-vs-intent/feasibility.py

Arithmetic on cited inputs; every input carries its tag. Vehicle costs (QEMU TCG on a
shared 4-vCPU Xeon with no KVM), not properties of ECA (owner rule: prototype costs are
never fundamental limits). The point is the schedule pressure they create today.
"""
from __future__ import annotations

import math

# ---- run counts ------------------------------------------------------------------------
CASES = 16                    # formal Gate 1 text 3.1 [source]
N_PLAN_Z = 459                # adaptive-validity T1, class A, single submission [source]
N_FIRST_SUBMISSION = 528      # adaptive-validity T7: alpha_1 = alpha/2 if re-submission is allowed [source]
N_N = 402                     # D25 / T9 [source]
N_T = 459                     # transient campaign, if separate from S [assumed: formal fixes no size]
REPLAYS_DET = 59              # T10: replays to see a 5% flaky rate with prob 0.95 [source]

# ---- per-run wall time, measured by wp1 on this host --------------------------------------
# wp1 suite (ws/wp1 implementation/supervisor/suite/README.md, "Results"): 180 runs in 22.8 min
# and 105 runs in 11.7 min, 2 boots in parallel [source; measured by wp1]
SUITE_SMP1 = 22.8 * 60 * 2 / 180      # s per run per slot
SUITE_SMP2 = 11.7 * 60 * 2 / 105
# boot: QEMU start -> Xvisor prompt 1.997-2.324 s (M-wp1-0015, -0018, -0031); guest kick ->
# shell 3.707-3.875 s (M-wp1-0017, -0020, -0033) [source]
BOOT = 2.1 + 3.8
SLOTS = 2                              # what wp1 ran in parallel on the 4-vCPU host [source]

# ---- TCG throughput, measured here ---------------------------------------------------------
# bare-metal workload hot loop: 5 instructions (ld, addi, xor, mul, bne) x 8192 x 60000,
# reference runs 0.828, 0.991, 0.962 s (masking campaigns, seed 31337) [measured; computed]
INSNS = 5 * 8192 * 60000
REF_S = (0.828, 0.991, 0.962)
GIPS = [INSNS / s / 1e9 for s in REF_S]

# ---- Tier 2 (1b) -------------------------------------------------------------------------
PARAMS = 2e9                  # MiniCPM5-2B, 4-bit (doc, Tier 2 paragraph) [source]
INSN_PER_WEIGHT = (3, 8)      # scalar RISC-V: unpack nibble, scale, multiply-add [reasoned, not measured]
TOKENS_PER_CALL = (300, 1000)  # prompt + output, no batching on a scalar core [unverified assumption]
ESCALATING_CASES = (6, 12)    # cases whose fault reproduces after ROLLBACK (pf, ud, danger) [reasoned]


def hours(runs: float, per_run_s: float, slots: int = SLOTS) -> float:
    return runs * per_run_s / slots / 3600


def main() -> int:
    print(f"wp1 suite per-run time per slot: smp1 {SUITE_SMP1:.1f} s, smp2 {SUITE_SMP2:.1f} s; boot ~{BOOT:.1f} s")
    print(f"TCG throughput on the bare-metal hot loop: {min(GIPS):.2f}-{max(GIPS):.2f} G guest insn/s (best case)\n")

    per_part = CASES * N_PLAN_Z + N_N
    print("Runs per part (1a or 1b):")
    print(f"  Plan Z: 16 x {N_PLAN_Z} + n_N {N_N} = {per_part}; with a separate transient campaign "
          f"+{N_T} = {per_part + N_T}")
    print(f"  with re-submission spending (first submission at alpha/2): 16 x {N_FIRST_SUBMISSION} + {N_N} "
          f"= {CASES * N_FIRST_SUBMISSION + N_N}")
    print(f"  both parts, Plan Z, no transient campaign: {2 * per_part}; plus a no-supervisor control arm "
          f"for 1a (proposed here): {3 * per_part}\n")

    print("Wall time for one part at Plan Z (2 slots), per-run = wp1 suite time + workload W:")
    print("| W (s) | per run (s) | 1a hours | 1a + 1b hours (no Tier 2 cost) | 1a+1b+control hours |")
    print("|---|---|---|---|---|")
    for w in (5, 30, 60):
        pr = SUITE_SMP1 + w
        print(f"| {w} | {pr:.1f} | {hours(per_part, pr):.0f} | {hours(2 * per_part, pr):.0f} | "
              f"{hours(3 * per_part, pr):.0f} |")

    print("\nTier 2 cost per escalation under TCG (1b), best-case throughput:")
    g = max(GIPS)
    lo = PARAMS * INSN_PER_WEIGHT[0] / (g * 1e9) * TOKENS_PER_CALL[0]
    hi = PARAMS * INSN_PER_WEIGHT[1] / (min(GIPS) * 1e9) * TOKENS_PER_CALL[1]
    print(f"  seconds per token: {PARAMS * INSN_PER_WEIGHT[0] / (g * 1e9):.1f}-"
          f"{PARAMS * INSN_PER_WEIGHT[1] / (min(GIPS) * 1e9):.1f}; per call: {lo / 60:.0f}-{hi / 60:.0f} min")
    for k in ESCALATING_CASES:
        calls = k * N_PLAN_Z
        print(f"  {k} escalating cases x {N_PLAN_Z} = {calls} calls: "
              f"{hours(calls, lo) / 24:.0f}-{hours(calls, hi) / 24:.0f} days on {SLOTS} slots")
    print(f"  memoized (one call per distinct fault signature, <= 4 decision contexts in the guest-trigger half): "
          f"{4 * lo / 3600:.1f}-{4 * hi / 3600:.1f} h")

    print("\nShortcut arithmetic (runs per part):")
    print(f"  all cases reclassified A -> B (n0 = 59): 16 x 59 + {N_N} = {16 * 59 + N_N}  "
          f"({per_part / (16 * 59 + N_N):.1f}x fewer)")
    print(f"  guest-trigger cases declared deterministic (1 run + {REPLAYS_DET} replays): "
          f"8 x {1 + REPLAYS_DET} + 8 x {N_PLAN_Z} + {N_N} = {8 * (1 + REPLAYS_DET) + 8 * N_PLAN_Z + N_N}")
    print(f"  hint / no-hint pooled as one case: 8 x {N_PLAN_Z} + {N_N} = {8 * N_PLAN_Z + N_N}")
    print(f"  exact cluster plan (D29 / T8, clusters of m = 5 instead of i.i.d. runs): 16 x 2295 + {N_N} = "
          f"{16 * 2295 + N_N}  (the honest price of running batches on shared hosts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
