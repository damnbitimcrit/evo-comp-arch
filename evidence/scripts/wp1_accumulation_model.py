#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""wp1 Computational Accumulation (D-wp1-25): when does an old device contribute positively?

Run:  python3 -I evidence/scripts/wp1_accumulation_model.py
Python 3 standard library only. Deterministic (the Monte Carlo pass uses a fixed seed).

Every input is a named parameter with a nominal value, a low/high range, a unit and a
basis. A basis is either a source fetched on 2026-11-30 (key into SOURCES; the number
is quoted from the fetched text or computed from it) or an assumption. Nothing here is a
measurement on Square 0 hardware: no such hardware exists. Results are [computed] from
these inputs and are no better than the inputs.

What the model prices: energy (Wh), time (s), carbon (kg CO2e) and computational
correctness (error rate p). What it does NOT price: confidentiality, integrity and
authorization (D-wp1-28). Those enter only as hard feasibility gates in section F; no
score can buy them.

Review changes, 2026-11-30 (independent quantitative review; no parameter value changed):
  R1 section C1: two helpers each receive 1 GB over one shared Wi-Fi medium, so 2 GB cross
     it (the code moved 1 GB in total while the label said "1 GB moved each"); energy is now
     marginal, as in section B and the placement rule, for helpers woken and already on (it
     was gross active power for every device, with no idle or wake accounting).
  R2 section F score(): the verifier runs on the trusted node (priced at B), so its time is
     c_v * W on that node, not c_v * the old device's time; energy already used c_v * W.
  R3 section G: outputs O8-O10 add the placement score's sensitivity, which was not swept.
  R4 labels only: section D states the horizon its threshold assumes; C2 says J/token is
     total draw; the Green500 2015 label quotes the system name the fetched page shows.
"""
import math
import random

FETCHED = "2026-11-30"

SOURCES = {
    "SPEC10": ("https://spec.org/power_ssj2008/results/res2010q2",
               "SPECpower_ssj2008 result listing, 2010 Q2"),
    "SPEC17": ("https://spec.org/power_ssj2008/results/res2017q2",
               "SPECpower_ssj2008 result listing, 2017 Q2"),
    "SPEC24": ("https://spec.org/power_ssj2008/results/res2024q2",
               "SPECpower_ssj2008 result listing, 2024 Q2"),
    "G500_15": ("https://top500.org/lists/green500/2015/11/",
                "Green500 Nov 2015: #1 ExaScaler-1.4 80Brick (RIKEN), 7031.4 MFlops/W"),
    "G500_25": ("https://top500.org/lists/green500/2025/11/",
                "Green500 Nov 2025: #1 KAIROS, 73.282 GFlops/W"),
    "KOOMEY10": ("https://contenthub.llnl.gov/sites/contenthub/files/news/2010-11//koomeyoncomputingtrends-v5.pdf",
                 "Koomey, LLNL talk 16 Nov 2010: computations/kWh doubled every 1.6 y "
                 "(all computers), 1.5 y (PCs); computed at full load"),
    "KN15": ("https://spectrum.ieee.org/moores-law-might-be-slowing-down-but-not-energy-efficiency",
             "Koomey and Naffziger, IEEE Spectrum, 31 Mar 2015: peak-output efficiency "
             "doubles about every 2.7 y after 2000; mobile devices at peak <1% of the time"),
    "APPLE_AIR": ("https://www.apple.com/environment/pdf/products/notebooks/M4_MacBook_Air_PER_March2025.pdf",
                  "M4 MacBook Air PER: 13-in 256GB 120 kg CO2e; 15-in 512GB 155 kg, production 71%, "
                  "use 25%; 13-in idle display-on 3.62 W, sleep 0.26 W, off 0.14 W (115 V); 30 W adapter"),
    "APPLE_MINI": ("https://www.apple.com/environment/pdf/products/desktops/Mac_mini_PER_Oct2024.pdf",
                   "Mac mini PER: M4 16GB/256GB 32 kg CO2e, production 74%; M4 Pro 64GB/8TB 121 kg, "
                   "production 87%; sleep (wake for network access) 0.50 W, idle 3.96 W (115 V)"),
    "APPLE_IPHONE": ("https://www.apple.com/environment/pdf/products/iphone/iPhone_16_and_iPhone_16_Plus_PER_Sept2024.pdf",
                     "iPhone 16 128GB: 56 kg CO2e, production 80%, product use 18%"),
    "DELL_LAT": ("https://i.dell.com/sites/csdocuments/CorpComm_Docs/en/carbon-footprint-latitude-7490.pdf",
                 "Dell Latitude 7490 PCF (Dec 2018): 241 +/- 53 kg CO2e total, 4 y, EU use, TEC 17.4 kWh/y"),
    "DELL_R740": ("https://i.dell.com/sites/csdocuments/corpcomm_docs/en/carbon-footprint-poweredge-r740.pdf",
                  "Dell PowerEdge R740 PCF (Jan 2019): 8640 kg CO2e total, SD +/- 8480, 4 y, EU, TEC 1760.3 kWh/y"),
    "GUPTA": ("https://arxiv.org/pdf/2011.02839",
              "Gupta et al., Chasing Carbon: manufacturing share 49% (iPhone 3GS) to 86% (iPhone 11); "
              "~75% for battery devices; use dominates always-connected devices"),
    "EMBER": ("https://ember-energy.org/latest-insights/global-electricity-review-2025/global-electricity-trends/",
              "Ember Global Electricity Review 2025: world 473 gCO2/kWh (2024); India 708"),
    "RPI": ("https://www.raspberrypi.com/documentation/computers/raspberry-pi.html",
            "Raspberry Pi docs: 5 V supply; Pi 4B idle average 0.6 A, halt 0.023 A; Pi 5 typical active "
            "800 mA; Pi 5 off 1-1.4 W, ~0.01 W with POWER_OFF_ON_HALT=1"),
    "NV3060": ("https://www.nvidia.com/en-us/geforce/graphics-cards/30-series/rtx-3060-3060ti/",
               "RTX 3060 graphics card power 170 W, 12 GB"),
    "USB4": ("https://www.usb.org/usb4", "USB4: up to 80 Gbps over 80 Gbps certified cables"),
    "QWEN8B": ("https://huggingface.co/Qwen/Qwen3-8B/raw/main/config.json",
               "Qwen3-8B config: hidden_size 4096, 36 layers, bfloat16"),
    "QWEN72B": ("https://huggingface.co/Qwen/Qwen2.5-72B-Instruct/raw/main/config.json",
                "Qwen2.5-72B config: hidden_size 8192, 80 layers, bfloat16"),
}

PARAMS = {}


def par(name, nom, lo, hi, unit, basis):
    assert lo <= nom <= hi, name
    PARAMS[name] = dict(nom=nom, lo=lo, hi=hi, unit=unit, basis=basis)


# ---- grid and duty -------------------------------------------------------------------
par("g", 473, 20, 708, "gCO2/kWh", "src EMBER (nom world 2024, hi India 2024); lo = assumption, low-carbon grid")
par("hours_consumer", 2000, 500, 8760, "h/y", "assumption: hours a consumer device is on per year")
# ---- wake behaviour ------------------------------------------------------------------
par("t_tail", 60, 10, 900, "s", "assumption: idle time after a job before the device sleeps again")
par("t_resume", 5, 2, 15, "s", "assumption: resume from sleep, at idle power")
par("t_boot", 60, 20, 180, "s", "assumption: cold boot, at idle power")
# ---- B: owner's newer laptop (reference throughput 1.0 by definition) -------------------
par("B_act", 20, 10, 30, "W", "assumption; hi = 30 W adapter of src APPLE_AIR")
par("B_idle", 3.62, 2.0, 4.37, "W", "src APPLE_AIR idle display-on 115 V; lo = headless assumption; hi = 15-in 230 V")
par("B_sleep", 0.26, 0.25, 0.55, "W", "src APPLE_AIR (nom), APPLE_MINI network-wake sleep (hi)")
par("B_mbw", 120, 60, 150, "GB/s", "assumption: memory bandwidth")
par("B_mem", 10, 6, 20, "GB", "assumption: memory free for a model shard")
# ---- OL: old laptop, roughly 2014-2017 ---------------------------------------------------
par("OL_act", 30, 15, 45, "W", "assumption")
par("OL_idle", 8, 4, 15, "W", "assumption")
par("OL_sleep", 1.0, 0.3, 3.0, "W", "assumption")
par("OL_R", 0.30, 0.10, 0.60, "x B", "assumption; range informed by the SPEC trend in section A")
par("OL_mbw", 17, 10, 25, "GB/s", "assumption: dual-channel DDR3/DDR4 laptop")
par("OL_mem", 12, 6, 14, "GB", "assumption")
# ---- OD: old desktop, roughly 2012, no discrete GPU ---------------------------------------
par("OD_act", 90, 60, 150, "W", "assumption")
par("OD_idle", 35, 20, 60, "W", "assumption")
par("OD_sleep", 2.0, 1.0, 5.0, "W", "assumption")
par("OD_R", 0.5, 0.3, 1.0, "x B", "assumption")
par("OD_mbw", 21, 12, 25, "GB/s", "assumption: dual-channel DDR3")
par("OD_mem", 28, 12, 30, "GB", "assumption")
# ---- PH: old smartphone, on charger --------------------------------------------------------
par("PH_act", 3.0, 1.5, 5.0, "W", "assumption")
par("PH_idle", 0.3, 0.1, 1.0, "W", "assumption (a phone stays on; its idle is its sleep)")
par("PH_R", 0.15, 0.05, 0.40, "x B", "assumption")
# ---- PI: Raspberry Pi 4 class board ----------------------------------------------------------
par("PI_act", 4.5, 3.0, 7.0, "W", "assumption; lo = 600 mA x 5 V typical active, src RPI")
par("PI_idle", 3.0, 2.5, 3.5, "W", "computed: 0.6 A x 5 V idle average, src RPI")
par("PI_off", 0.115, 0.01, 0.115, "W", "computed: 0.023 A x 5 V halt (Pi 4), src RPI; lo = Pi 5 POWER_OFF_ON_HALT")
par("PI_R", 0.08, 0.04, 0.15, "x B", "assumption")
# ---- GD: desktop with a 170 W-class GPU --------------------------------------------------------
par("GD_act", 250, 200, 350, "W", "assumption; includes 170 W card power, src NV3060")
par("GD_idle", 50, 30, 80, "W", "assumption")
par("GD_sleep", 2.0, 1.0, 5.0, "W", "assumption")
par("GD_mbw", 360, 300, 450, "GB/s", "assumption (recall, unverified, for this card class)")
par("GD_mem", 11, 10, 11.5, "GB", "assumption: usable of 12 GB, src NV3060")
# ---- old SSD -------------------------------------------------------------------------------------
par("SSD_idle", 0.3, 0.03, 1.0, "W", "assumption")
# ---- links (effective application throughput and round-trip time) -----------------------------
par("wifi_bw", 300, 50, 800, "Mbit/s", "assumption")
par("wifi_rtt", 3.0, 1.0, 20.0, "ms", "assumption")
par("gige_bw", 940, 900, 990, "Mbit/s", "assumption: 1 Gbit/s line rate less overhead")
par("gige_rtt", 0.3, 0.1, 1.0, "ms", "assumption")
par("x10g_bw", 9400, 6000, 9900, "Mbit/s", "assumption: 10 Gbit/s line rate less overhead")
par("x10g_rtt", 0.1, 0.03, 0.5, "ms", "assumption")
par("usb4_bw", 20000, 10000, 40000, "Mbit/s", "assumption for host-to-host use; src USB4 says up to 80 Gbps")
par("usb4_rtt", 0.05, 0.02, 0.2, "ms", "assumption")
par("wan_bw", 100, 20, 1000, "Mbit/s", "assumption: home internet downlink")
# ---- LLM ---------------------------------------------------------------------------------------
par("act_bytes", 2, 2, 4, "B/elem", "src QWEN8B/QWEN72B dtype bfloat16; hi = fp32 activations")
par("w_bytes", 0.55, 0.5, 1.1, "B/param", "assumption: 4-bit weights plus scales; hi = 8-bit")
# ---- reliability -------------------------------------------------------------------------------
par("p_err", 0.01, 1e-4, 0.3, "per result", "assumption: old laptop with failing RAM")
par("c_v", 0.05, 0.005, 1.0, "x compute", "assumption: verifier cost relative to one computation")
par("cm", 0.0, 0.0, 0.5, "fraction", "assumption: share of faults common to every replica on that device class")
# ---- embodied carbon of a replacement (production plus transport where stated) ----------------
par("C_phone", 45, 40, 80, "kg", "computed 56 x 0.80, src APPLE_IPHONE; hi = assumption")
par("C_laptop", 150, 85, 241, "kg", "lo computed 120 x 0.71, src APPLE_AIR; hi = total incl. use, src DELL_LAT")
par("C_desktop", 60, 24, 250, "kg", "lo computed 32 x 0.74, src APPLE_MINI; nom, hi = assumption")
par("C_server", 3000, 1000, 8640, "kg", "hi = total incl. use, src DELL_R740 (SD +/-8480); nom, lo = assumption")
par("dP_keep", 10, 1, 50, "W", "assumption: extra average power of the old device for the same work")
par("keep_years", 5, 2, 10, "y", "assumption: further years the owner would keep using the old device")
# ---- placement score ------------------------------------------------------------------------------
par("lam_T", 10, 0, 100, "Wh per h", "assumption: owner's value of one hour of delay, in Wh")
par("B_wait", 4, 0.5, 12, "h", "assumption: time until the newer laptop is free again")
par("big_sleep_h", 16, 8, 20, "h/day", "assumption: hours a big device could sleep if a coordinator stays up")

NOM = {k: v["nom"] for k, v in PARAMS.items()}


def wh(j):
    return j / 3600.0


# =============================================================================================
# A. Performance-per-watt trend (fetched data)
# =============================================================================================
# (label, year as quarter midpoint, ssj_ops @100%, avg W @100%, avg W @ active idle, source)
SPEC_ROWS = [
    ("NEC GT110b, X3430 (1 chip, 4 cores)", 2010.375, 217709, 100.0, 32.6, "SPEC10"),
    ("Fujitsu TX1320 M3, E3-1230v6 (1, 4)", 2017.375, 591742, 51.8, 9.33, "SPEC17"),
    ("Fujitsu TX1330 M6, E-2488 (1, 8)", 2024.375, 1193983, 85.5, 19.4, "SPEC24"),
    ("Dell R610, X5670 (2 chips, 12 cores)", 2010.375, 914076, 244.0, 62.3, "SPEC10"),
    ("Lenovo SR665 V3, EPYC 9754 (2, 256)", 2024.375, 29103267, 667.0, 106.0, "SPEC24"),
]
# Five rows picked by hand (same product class at three dates), checked against the raw
# listings; vendor-submitted, tuned server results on one Java workload. Not a trend fit.


def doubling(y0, v0, y1, v1):
    return (y1 - y0) / math.log2(v1 / v0)


def section_a():
    print("A. Performance per watt over time [computed from fetched data]")
    print(f"  {'system':38s} {'year':>7s} {'ops/W@100%':>11s} {'idle/peak':>9s}  src")
    eff = []
    for lab, y, ops, w, wi, s in SPEC_ROWS:
        e = ops / w
        eff.append(e)
        print(f"  {lab:38s} {y:7.2f} {e:11.0f} {wi / w:9.2f}  {s}")
    pairs = [("small server 2010->2017", 0, 1), ("small server 2017->2024", 1, 2),
             ("small server 2010->2024", 0, 2), ("large server 2010->2024", 3, 4)]
    for lab, i, j in pairs:
        print(f"  doubling time, {lab:26s}: {doubling(SPEC_ROWS[i][1], eff[i], SPEC_ROWS[j][1], eff[j]):5.1f} y")
    g = doubling(2015.875, 7.0314, 2025.875, 73.282)
    print(f"  doubling time, Green500 #1 2015->2025      : {g:5.1f} y")
    print("  doubling time, Koomey 2010 (all / PCs)      :   1.6 / 1.5 y  [source KOOMEY10]")
    print("  doubling time, Koomey-Naffziger 2015 (peak) :   2.7 y        [source KN15]")
    td_small = doubling(SPEC_ROWS[1][1], eff[1], SPEC_ROWS[2][1], eff[2])
    print("  energy-per-work penalty of an a-year-old device = 2^(a / Td):")
    print("   " + "".join(f"  Td={t:4.1f}y" for t in (1.6, 2.7, g, 4.0, td_small)))
    for a in (3, 5, 8, 10, 15):
        print(f"   a={a:2d}" + "".join(f"  {2 ** (a / t):8.1f}x" for t in (1.6, 2.7, g, 4.0, td_small)))
    print()


# =============================================================================================
# B. Energy break-even and "leave idle until needed"  (task item a)
# =============================================================================================
def dev(x, k):
    """Power model of device k: active, idle, low-power state, relative throughput."""
    if k == "B":
        return dict(act=x["B_act"], idle=x["B_idle"], low=x["B_sleep"], R=1.0, wake=x["t_resume"])
    if k == "OL":
        return dict(act=x["OL_act"], idle=x["OL_idle"], low=x["OL_sleep"], R=x["OL_R"], wake=x["t_resume"])
    if k == "OD":
        return dict(act=x["OD_act"], idle=x["OD_idle"], low=x["OD_sleep"], R=x["OD_R"], wake=x["t_resume"])
    if k == "PH":
        return dict(act=x["PH_act"], idle=x["PH_idle"], low=x["PH_idle"], R=x["PH_R"], wake=0.0)
    if k == "PI":
        return dict(act=x["PI_act"], idle=x["PI_idle"], low=x["PI_off"], R=x["PI_R"], wake=x["t_boot"])
    raise KeyError(k)


def job_energy(d, work_s, state, x):
    """Marginal energy (J) and run time (s) of doing work_s seconds of B-equivalent work on d.

    state 'on'  : the device would be idling anyway; only the active-over-idle power counts.
    state 'low' : the device is asleep (or off, for a board without sleep); waking it costs
                  the wake time at idle power, the job at active power and the tail at idle
                  power, all above the low-power draw it would have had anyway.
    """
    t = work_s / d["R"]
    if state == "on":
        return (d["act"] - d["idle"]) * t, t
    fixed = (d["idle"] - d["low"]) * (d["wake"] + x["t_tail"])
    return (d["act"] - d["low"]) * t + fixed, t


def min_R_to_win(d, work_s, state, e_alt, x):
    """Smallest relative throughput at which d's marginal energy equals e_alt."""
    if state == "on":
        fixed, slope = 0.0, d["act"] - d["idle"]
    else:
        fixed, slope = (d["idle"] - d["low"]) * (d["wake"] + x["t_tail"]), d["act"] - d["low"]
    if e_alt <= fixed:
        return math.inf
    return slope * work_s / (e_alt - fixed)


def breakeven_gap(d):
    """Idle gap (s) above which going to the low-power state saves energy.

    One low-power cycle costs the transition energy above the low draw, here
    (idle - low) * t_wake, and saves (idle - low) per second asleep, so the break-even gap
    is t_wake under this model. A woken job also starts t_wake later (a latency cost)."""
    return d["wake"] if d["idle"] > d["low"] else math.inf


def section_b(x):
    print("B. Energy break-even: 1 h of B-equivalent batch work (B = newer laptop) [computed]")
    W = 3600.0
    print(f"  {'old device':10s} {'A state':7s} {'B state':7s} {'E_A Wh':>8s} {'E_B Wh':>8s} {'A/B':>6s}"
          f" {'R_A needed':>10s} {'R_A':>5s}  verdict")
    rows = []
    for k in ("OL", "OD", "PH", "PI"):
        A, B = dev(x, k), dev(x, "B")
        for sa, sb in (("low", "on"), ("on", "on"), ("low", "low"), ("on", "low")):
            ea, _ = job_energy(A, W, sa, x)
            eb, _ = job_energy(B, W, sb, x)
            rneed = min_R_to_win(A, W, sa, eb, x)
            v = "A saves energy" if ea <= eb else "B is cheaper"
            rows.append((k, sa, sb, ea / eb))
            print(f"  {k:10s} {sa:7s} {sb:7s} {wh(ea):8.2f} {wh(eb):8.2f} {ea / eb:6.2f}"
                  f" {rneed:10.2f} {A['R']:5.2f}  {v}")
    print("  B busy with the owner's own work: B is not an option now. A runs now, or the job waits")
    print("  for B (scored in section F with the owner's value of delay).")
    print("  Leave-idle rule: go to the low-power state whenever the expected idle gap exceeds the")
    print("  break-even gap; idling 24/7 instead costs:")
    for k in ("B", "OL", "OD", "PI"):
        d = dev(x, k)
        kwh = (d["idle"] - d["low"]) * 8.76
        print(f"   {k:3s}: break-even gap {breakeven_gap(d):5.0f} s; idling 24/7 costs {kwh:6.1f} kWh/y"
              f" = {kwh * x['g'] / 1000:5.1f} kg CO2e/y over its low-power state")
    print()
    return rows


# =============================================================================================
# C. Offload, Amdahl, and four worked cases  (task item b)
# =============================================================================================
LINKS = (("Wi-Fi", "wifi"), ("GbE", "gige"), ("10GbE", "x10g"), ("USB4", "usb4"))


def link(x, key):
    return x[key + "_bw"] * 1e6 / 8.0, x[key + "_rtt"] / 1000.0   # bytes/s, s


def offload_min_local(D, k, s, bw, rtt):
    """Offload wins iff t_local*(1-1/s) > D/bw + k*rtt.  Returns the minimum t_local."""
    return (D / bw + k * rtt) / (1.0 - 1.0 / s)


def amdahl(T, f, speeds, comm):
    return T / ((1 - f) * T + f * T / sum(speeds) + comm)


def llm_case(x, name, params, hidden, layers, stages, key):
    """Pipeline (layer) split for single-stream decoding.

    stages: list of (device key, GB of weights placed there).  Per token each stage reads its
    weights once (memory-bound decode); each boundary carries one hidden-state vector; the last
    stage returns the token id to the first (one more one-way hop).
    """
    bw, rtt = link(x, key)
    act = hidden * x["act_bytes"]
    t_stage = [gb / x[k + "_mbw"] for k, gb in stages]
    nb = len(stages) - 1
    t_comm = nb * act / bw + (nb + 1) * rtt / 2.0 if nb else 0.0
    t_tok = sum(t_stage) + t_comm
    e = 0.0
    for (k, _), ts in zip(stages, t_stage):
        e += x[k + "_act"] * ts + x[k + "_idle"] * (t_tok - ts)
    tp = 2 * layers * (rtt + 2 * act / bw)   # tensor split over 2 devices, 2 all-reduces/layer
    return dict(act=act, t_tok=t_tok, t_comm=t_comm, frac=t_comm / t_tok, j_tok=e, tp=tp,
                t_stage=t_stage)


def stages_72b(x):
    need = 72e9 * x["w_bytes"] / 1e9
    st, left = [], need
    for k in ("GD", "B", "OD", "OL"):              # fastest memory first
        take = min(left, x[k + "_mem"])
        if take > 0:
            st.append((k, take))
            left -= take
    return st, need, left


def section_c(x):
    print("C. Offload: remote wins iff t_local*(1 - 1/s) > D/bw + k*RTT  (k = 2 round trips) [computed]")
    print(f"  {'link':6s} {'MB/s':>7s} {'RTT ms':>6s} | min t_local (s) for s=2:"
          f" {'1 MB':>7s} {'100 MB':>7s} {'1 GB':>7s} | s=inf: {'1 MB':>7s} {'1 GB':>7s}")
    for lab, key in LINKS:
        bw, rtt = link(x, key)
        r = [offload_min_local(D, 2, 2, bw, rtt) for D in (1e6, 1e8, 1e9)]
        q = [offload_min_local(D, 2, 1e12, bw, rtt) for D in (1e6, 1e9)]
        print(f"  {lab:6s} {bw / 1e6:7.1f} {rtt * 1e3:6.2f} |                          "
              f"{r[0]:7.3f} {r[1]:7.2f} {r[2]:7.1f} |        {q[0]:7.3f} {q[1]:7.2f}")
    print("  threshold as a compute-to-communication ratio: local seconds per MB moved must exceed")
    for lab, key in LINKS:
        bw, _ = link(x, key)
        print(f"   {lab:6s}: {2e6 / bw * 1e3:7.2f} ms/MB at s=2, {1e6 / bw * 1e3:7.2f} ms/MB at s=inf")

    print("  C1 background batch (T = 1 h on B), helpers OD and OL over Wi-Fi, 1 GB moved to each"
          " (2 GB over one shared medium):")
    bw, rtt = link(x, "wifi")
    comm = 2e9 / bw + 2 * rtt
    sp = [1.0, x["OD_R"], x["OL_R"]]
    B = dev(x, "B")
    e_loc, _ = job_energy(B, 3600, "on", x)
    for f in (0.5, 0.9, 0.99):
        S = amdahl(3600, f, sp, comm)
        t_par = f * 3600 / sum(sp)
        e_b, _ = job_energy(B, (1 - f) * 3600 + t_par, "on", x)   # B's share, in B-seconds
        ratio = {}
        for st in ("on", "low"):
            e_h = sum(job_energy(dev(x, k), t_par * dev(x, k)["R"], st, x)[0] for k in ("OD", "OL"))
            ratio[st] = (e_b + e_h) / e_loc
        print(f"   f={f:4.2f}: speedup {S:4.2f}x, marginal energy {ratio['on']:4.2f}x of B alone (helpers"
              f" already on) to {ratio['low']:4.2f}x (helpers woken); data already local: speedup"
              f" {amdahl(3600, f, sp, 0):4.2f}x")

    print("  C2 LLM decode split by layers (one stream, memory-bound) [computed; act size from src config]:")
    for lab, key in LINKS:
        st, need, left = stages_72b(x)
        r = llm_case(x, "72B", 72e9, 8192, 80, st, key)
        print(f"   72B ({need:4.1f} GB) {lab:6s}: act {r['act'] / 1024:4.0f} KiB/boundary,"
              f" {r['t_tok'] * 1e3:6.0f} ms/token, comm {r['frac'] * 100:5.2f}%,"
              f" {r['j_tok']:5.0f} J/token (total draw); tensor split x2 adds {r['tp'] * 1e3:6.1f} ms/token")
    st, need, left = stages_72b(x)
    print("   stages: " + ", ".join(f"{k} {gb:.1f} GB -> {gb / x[k + '_mbw'] * 1e3:.0f} ms" for k, gb in st)
          + (f"; UNPLACED {left:.1f} GB" if left > 1e-9 else ""))
    one = llm_case(x, "8B", 8e9, 4096, 36, [("GD", 8e9 * x["w_bytes"] / 1e9)], "wifi")
    two = llm_case(x, "8B", 8e9, 4096, 36, [("GD", 2.2), ("OD", 8e9 * x["w_bytes"] / 1e9 - 2.2)], "wifi")
    print(f"   8B fits on GD alone: {one['t_tok'] * 1e3:5.1f} ms/token, {one['j_tok']:4.1f} J/token;"
          f" split GD+OD over Wi-Fi: {two['t_tok'] * 1e3:5.1f} ms/token, {two['j_tok']:4.1f} J/token")

    print("  C3 old SSD as a content-addressed cache on an always-on host:")
    lan_bw, lan_rtt = link(x, "gige")
    wan = x["wan_bw"] * 1e6 / 8
    for size in (1e8, 1e9, 1e10):
        print(f"   {size / 1e9:5.1f} GB object: LAN hit {size / lan_bw:7.1f} s vs internet {size / wan:7.1f} s")
    e_ssd = x["SSD_idle"] * 8.76
    print(f"   SSD marginal energy {e_ssd:4.1f} kWh/y = {e_ssd * x['g'] / 1000:4.2f} kg CO2e/y;"
          f" a corrupt read costs one refetch (correctness by hash, if the hash comes from a trusted index)")

    print("  C4 Pi-class board as always-on wake relay, letting OD sleep:")
    hb = x["PI_idle"] * 24 / (x["OD_idle"] - x["OD_sleep"])
    print(f"   Pi costs {x['PI_idle'] * 8.76:5.1f} kWh/y; it pays for itself in energy if OD sleeps"
          f" >= {hb:4.1f} h/day more than it otherwise would (assumed achievable: {x['big_sleep_h']} h/day)")
    print()


# =============================================================================================
# D. Embodied carbon of a replacement against operation of the old device  (task item c)
# =============================================================================================
def years_breakeven(C_kg, dP_W, hours, g):
    kg_per_year = dP_W * hours / 1000.0 * g / 1000.0
    return math.inf if kg_per_year <= 0 else C_kg / kg_per_year


def section_d(x):
    print("D. Replace or keep: years after which keeping costs more carbon than replacing [computed]")
    print("   Y* = C_embodied / (dP * hours/y * grid).  Applies only when the alternative is BUYING;")
    print("   for a device already owned and kept in addition, its embodied carbon is sunk.")
    print("   Buying wins if Y* < H. H = keep_years if the replacement's whole embodied carbon is")
    print("   charged to those years; H = the replacement's service life if buying only brings")
    print("   forward a purchase that would happen anyway. Grid g is held constant (a falling g")
    print("   favours keeping).")
    for cname in ("C_phone", "C_laptop", "C_desktop", "C_server"):
        C = x[cname]
        print(f"  {cname[2:]:8s} C = {C:6.0f} kg   rows: dP (W); cols: grid g/kWh x hours/y")
        cols = [(20, 2000), (473, 2000), (708, 2000), (20, 8760), (473, 8760), (708, 8760)]
        print("   dP " + "".join(f" {g:>4d}x{h:<5d}" for g, h in cols))
        for dP in (1, 3, 10, 30, 100):
            ys = [years_breakeven(C, dP, h, g) for g, h in cols]
            print(f"  {dP:4d}" + "".join(f" {y:10.1f}" if y < 1000 else f" {'>1000':>10s}" for y in ys))
    print("  max extra power for keeping to win over keep_years: dP_max = C/(years*hours*g)")
    for cname in ("C_phone", "C_laptop", "C_server"):
        dmax = x[cname] / (x["keep_years"] * x["hours_consumer"] / 1000 * x["g"] / 1000)
        dmax24 = x[cname] / (x["keep_years"] * 8.76 * x["g"] / 1000)
        print(f"   {cname[2:]:7s}: {dmax:7.1f} W at {x['hours_consumer']:.0f} h/y, {dmax24:7.1f} W at 24/7"
              f" ({x['keep_years']:.0f} y, {x['g']:.0f} g/kWh)")
    print()


# =============================================================================================
# E. Reliability: verification, redo, and k-of-n voting  (task item d)
# =============================================================================================
def verify_cost(p, cv, q=1.0):
    """Run on the unreliable device, check on a trusted verifier (detects with prob q), redo on
    failure. Returns (expected cost per accepted result, residual error among accepted)."""
    acc = 1 - p * q
    return (1 + cv) / acc, p * (1 - q) / acc


def dmr_cost(p, cm, rho=1.0):
    """Duplicate and compare on the same device class; rerun the pair on mismatch.
    cm: share of faults common to both replicas (identical wrong value).  rho: probability
    two independent wrong values are identical (1 = worst case)."""
    pc, pi = cm * p, (1 - cm) * p
    ok = (1 - pc) * (1 - pi) ** 2
    bad = pc + (1 - pc) * pi ** 2 * rho
    agree = ok + bad
    return 2 / agree, bad / agree


def tmr_cost(p, cm, rho=1.0):
    """Majority of 3; rerun when no majority. Worst case: independent wrong values agree."""
    pc, pi = cm * p, (1 - cm) * p
    q = 1 - pi
    good = (1 - pc) * (q ** 3 + 3 * q * q * pi)
    bad = pc + (1 - pc) * (pi ** 3 + 3 * pi * pi * q) * rho
    dec = good + bad
    return 3 / dec, bad / dec


def binom_cdf(x, n, p):
    if p <= 0:
        return 1.0
    if p >= 1:
        return 0.0 if x < n else 1.0
    s = 0.0
    for i in range(0, x + 1):
        s += math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
                      + i * math.log(p) + (n - i) * math.log1p(-p))
    return min(1.0, s)


def cp_upper(x, n, alpha=0.05):
    """One-sided Clopper-Pearson upper bound on p, x failures in n fixed-size trials."""
    lo, hi = x / n, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if binom_cdf(x, n, mid) > alpha:
            lo = mid
        else:
            hi = mid
    return hi


def section_e(x):
    print("E. Reliability: expected cost per correct result (units of one computation) [computed]")
    print(f"  {'p':>7s} {'c_v':>6s} | {'verify':>7s} {'resid':>8s} | {'DMR':>6s} {'resid':>8s}"
          f" | {'TMR':>6s} {'resid':>8s} | DMR resid cm=0.5  TMR resid cm=0.5")
    for p in (1e-4, 1e-2, 0.1, 0.3):
        for cv in (0.01, 0.1, 1.0):
            vc, vr = verify_cost(p, cv)
            dc, dr = dmr_cost(p, 0.0)
            tc, tr = tmr_cost(p, 0.0)
            _, dr5 = dmr_cost(p, 0.5)
            _, tr5 = tmr_cost(p, 0.5)
            print(f"  {p:7.4f} {cv:6.2f} | {vc:7.3f} {vr:8.1e} | {dc:6.3f} {dr:8.1e} | {tc:6.3f} {tr:8.1e}"
                  f" | {dr5:8.1e}         {tr5:8.1e}")
    print("  verification beats DMR iff c_v < 2(1-p)/agree_DMR - 1; with p=0.01 that is c_v <"
          f" {dmr_cost(0.01, 0)[0] * (1 - 0.01) - 1:5.3f}; beats TMR iff c_v < {tmr_cost(0.01, 0)[0] * (1 - 0.01) - 1:5.3f}")
    print("  imperfect verifier (q = detection prob.), p=0.1, c_v=0.05:")
    for q in (1.0, 0.99, 0.9):
        c, r = verify_cost(0.1, 0.05, q)
        print(f"   q={q:4.2f}: cost {c:5.3f}, residual error {r:8.1e}")
    print("  95% one-sided Clopper-Pearson upper bound on p after N verified results (fixed N):")
    for n, k in ((100, 0), (1000, 0), (10000, 0), (1000, 5), (1000, 50)):
        print(f"   {k:3d} failures in {n:6d}: p <= {cp_upper(k, n):.2e}")
    print()


# =============================================================================================
# F. Trust gates and the net-contribution score  (task item e)
# =============================================================================================
# Trust vector per device class (D-wp1-28): standing on one dimension implies nothing about another.
#   corr : upper bound on per-result error probability (from verified history; section E)
#   conf : may see the owner's plaintext data?
#   integ: may its unverified output be committed?
#   auth : may it hold authority (keys, policy, monitor)?  Only the open trusted foundation.
TRUST = {
    "F":  dict(corr=1e-6, conf=True, integ=True, auth=True, note="open trusted-foundation node"),
    "B":  dict(corr=1e-5, conf=True, integ=False, auth=False, note="owner's newer closed laptop"),
    "OL": dict(corr=None, conf=True, integ=False, auth=False, note="owner's old laptop, failing RAM"),
    "OD": dict(corr=1e-5, conf=True, integ=False, auth=False, note="owner's old desktop"),
    "PH": dict(corr=1e-5, conf=False, integ=False, auth=False, note="old phone, closed, unpatched"),
    "PI": dict(corr=1e-5, conf=False, integ=False, auth=False, note="SBC, boot firmware assumed closed"),
}
# Every entry above is an example assumption, not an assessment of a product. In particular the
# Pi-class board's firmware openness is recalled, not verified; the owner sets each standing.
# Workload classes: required standing, and verification available.
WORK = {
    "W1 batch, verifiable, private":   dict(conf=True,  verif=True,  pmax=None, commits=True),
    "W2 batch, unverifiable, public":  dict(conf=False, verif=False, pmax=1e-4, commits=True),
    "W3 batch, verifiable, public":    dict(conf=False, verif=True,  pmax=None, commits=True),
    "W4 holds authority (coordinator)": dict(auth=True),
    "W5 encrypted cache, hash-checked": dict(conf=False, verif=True, pmax=None, commits=False),
}


def gates(dk, w, x):
    """Check each trust dimension on its own; report every one that fails.
    corr: unverified work needs p <= pmax; conf: private data needs conf standing;
    integ: an unverified result that commits needs integ standing; auth: authority needs auth."""
    t = TRUST[dk]
    p = x["p_err"] if t["corr"] is None else t["corr"]
    if w.get("auth"):
        return t["auth"], p, "" if t["auth"] else "auth"
    fail = []
    if not w["verif"] and p > w["pmax"]:
        fail.append("corr")
    if w["conf"] and not t["conf"]:
        fail.append("conf")
    if not w["verif"] and w["commits"] and not t["integ"]:
        fail.append("integ")
    return not fail, p, "+".join(fail)


def score(dk, wname, x, B_free, state="low"):
    """Net contribution (Wh-equivalent) of placing 1 h of B-equivalent compute on dk now,
    against the best alternative: B now if free, else B after B_wait hours.
    Returns (NC, lam_T at which NC = 0, reason if gated out)."""
    w = WORK[wname]
    ok, p, why = gates(dk, w, x)
    if not ok:
        return None, None, why
    W = 3600.0
    e, t = job_energy(dev(x, dk), W, state, x)
    cv = x["c_v"] if w["verif"] else 0.0
    ev, _ = job_energy(dev(x, "B"), W * cv, "on", x) if cv else (0.0, 0.0)  # verifier on a trusted node
    e_eff = (e + ev) / (1 - p)
    t_eff = (t + W * cv) / (1 - p)          # each attempt: compute on dk, then verify on the trusted node
    eb, tb = job_energy(dev(x, "B"), W, "on", x)
    t_alt = tb if B_free else tb + x["B_wait"] * 3600
    dE, dT = wh(eb - e_eff), (t_alt - t_eff) / 3600.0
    lam_star = -dE / dT if dT > 0 else math.inf
    return dE + x["lam_T"] * dT, lam_star, ""


def section_f(x):
    print("F. Placement: trust gates first, then net contribution NC (Wh-equivalent; >0 = contributes)")
    print("   NC = (E_alt - E_eff) + lam_T * (t_alt - t_eff);  E_eff, t_eff include verify and redo")
    print("   cell = NC at lam_T = %g Wh/h  [lam_T at which NC = 0]; 'no:' = failed gate" % x["lam_T"])
    for B_free, state in ((True, "low"), (False, "low"), (False, "on")):
        lab = "free (idle-on)" if B_free else f"busy for {x['B_wait']:g} h"
        print(f"  B {lab}; old device {'woken' if state == 'low' else 'already on'}:")
        print(f"   {'workload':31s}" + "".join(f" {k:>15s}" for k in ("OL", "OD", "PH", "PI")))
        for wname in ("W1 batch, verifiable, private", "W2 batch, unverifiable, public",
                      "W3 batch, verifiable, public"):
            cells = []
            for dk in ("OL", "OD", "PH", "PI"):
                nc, ls, why = score(dk, wname, x, B_free, state)
                if nc is None:
                    cells.append(f" {'no:' + why:>15s}")
                else:
                    cells.append(f" {nc:6.1f} [{ls:6.1f}]" if ls < 1e6 else f" {nc:6.1f} [   inf]")
            print(f"   {wname[:31]:31s}" + "".join(cells))
    for wname in ("W4 holds authority (coordinator)", "W5 encrypted cache, hash-checked"):
        ok = [k for k in TRUST if gates(k, WORK[wname], x)[0]]
        print(f"   {wname}: gates pass on {', '.join(ok)}  (not a compute job; see C3, C4)")
    print("  Leave idle until needed: a device is woken for work w iff it passes w's gates and NC > 0;")
    print("  between jobs it follows the leave-idle rule of section B; otherwise it sleeps or")
    print("  is off, and costs only its low-power draw (or nothing, if unplugged).")
    print()


# =============================================================================================
# G. Sensitivity: which parameters decide each answer
# =============================================================================================
def out_O1(x):   # old laptop woken from sleep vs newer laptop already on
    ea, _ = job_energy(dev(x, "OL"), 3600, "low", x)
    eb, _ = job_energy(dev(x, "B"), 3600, "on", x)
    return ea / eb


def out_O2(x):   # old laptop already on vs newer laptop asleep
    ea, _ = job_energy(dev(x, "OL"), 3600, "on", x)
    eb, _ = job_energy(dev(x, "B"), 3600, "low", x)
    return ea / eb


def out_O3(x):   # carbon break-even years, laptop replacement
    return years_breakeven(x["C_laptop"], x["dP_keep"], x["hours_consumer"], x["g"])


def out_O4(x):   # Pi wake relay break-even hours/day vs achievable
    return x["PI_idle"] * 24 / (x["OD_idle"] - x["OD_sleep"]) / x["big_sleep_h"]


def out_O5(x):   # 72B split over Wi-Fi: communication share of token time
    st, _, _ = stages_72b(x)
    return llm_case(x, "72B", 72e9, 8192, 80, st, "wifi")["frac"]


def out_O6(x):   # verification cost / TMR cost, same p
    return verify_cost(x["p_err"], x["c_v"])[0] / tmr_cost(x["p_err"], x["cm"])[0]


def out_O7(x):   # old phone (always on) vs newer laptop already on
    ea, _ = job_energy(dev(x, "PH"), 3600, "on", x)
    eb, _ = job_energy(dev(x, "B"), 3600, "on", x)
    return ea / eb


def out_O8(x):   # net cost (Wh-equiv., = -NC) of waking the old laptop while B is busy, W3
    return -score("OL", "W3 batch, verifiable, public", x, False, "low")[0]


def out_O9(x):   # net cost of using the old desktop, already on, while B is busy, W3
    return -score("OD", "W3 batch, verifiable, public", x, False, "on")[0]


def out_O10(x):  # net cost of using the old phone (always on) while B is busy, W3
    return -score("PH", "W3 batch, verifiable, public", x, False, "low")[0]


OUTPUTS = [
    ("O1 E(old laptop, woken) / E(new laptop, on)", out_O1, 1.0, "old laptop saves energy if < 1",
     ["OL_act", "OL_idle", "OL_sleep", "OL_R", "B_act", "B_idle", "t_tail", "t_resume"]),
    ("O2 E(old laptop, on) / E(new laptop, asleep)", out_O2, 1.0, "old laptop saves energy if < 1",
     ["OL_act", "OL_idle", "OL_R", "B_act", "B_idle", "B_sleep", "t_tail", "t_resume"]),
    ("O3 years until replacing a laptop pays back", out_O3, 5.0, "keep the old one if > keep_years (5)",
     ["C_laptop", "dP_keep", "hours_consumer", "g"]),
    ("O4 Pi relay break-even / achievable sleep", out_O4, 1.0, "relay pays off if < 1",
     ["PI_idle", "OD_idle", "OD_sleep", "big_sleep_h"]),
    ("O5 72B layer split over Wi-Fi: comm share", out_O5, 0.10, "communication-bound if > 0.10",
     ["wifi_bw", "wifi_rtt", "act_bytes", "w_bytes", "GD_mbw", "B_mbw", "OD_mbw", "OL_mbw"]),
    ("O6 cost(verify) / cost(TMR)", out_O6, 1.0, "verification cheaper if < 1",
     ["p_err", "c_v", "cm"]),
    ("O7 E(old phone) / E(new laptop, on)", out_O7, 1.0, "old phone saves energy if < 1",
     ["PH_act", "PH_idle", "PH_R", "B_act", "B_idle"]),
    ("O8 net cost, old laptop woken, B busy (Wh-eq.)", out_O8, 0.0, "old laptop pays if < 0",
     ["lam_T", "B_wait", "OL_R", "OL_act", "OL_idle", "OL_sleep", "B_act", "B_idle", "p_err", "c_v",
      "t_tail", "t_resume"]),
    ("O9 net cost, old desktop on, B busy (Wh-eq.)", out_O9, 0.0, "old desktop pays if < 0",
     ["lam_T", "B_wait", "OD_R", "OD_act", "OD_idle", "B_act", "B_idle", "c_v"]),
    ("O10 net cost, old phone, B busy (Wh-eq.)", out_O10, 0.0, "old phone pays if < 0",
     ["lam_T", "B_wait", "PH_R", "PH_act", "PH_idle", "B_act", "B_idle", "c_v"]),
]


def sample(name, rng):
    p = PARAMS[name]
    lo, hi = p["lo"], p["hi"]
    if lo > 0 and hi / lo > 10:
        return math.exp(rng.uniform(math.log(lo), math.log(hi)))
    return rng.uniform(lo, hi)


def section_g():
    print("G. Sensitivity: one-at-a-time low/high, then a sweep of the whole assumption box")
    rng = random.Random(20261130)
    for title, f, thr, rule, names in OUTPUTS:
        base = f(NOM)
        print(f"  {title}: nominal {base:.3g}  ({rule})")
        sw = []
        for n in names:
            lo = f(dict(NOM, **{n: PARAMS[n]["lo"]}))
            hi = f(dict(NOM, **{n: PARAMS[n]["hi"]}))
            flip = (min(lo, hi) < thr) != (max(lo, hi) < thr)
            sw.append((abs(hi - lo), n, lo, hi, flip))
        for s, n, lo, hi, flip in sorted(sw, reverse=True)[:5]:
            print(f"    {n:15s} lo->{lo:9.3g}  hi->{hi:9.3g}  {'CROSSES THRESHOLD' if flip else ''}")
        below, N = 0, 20000
        for _ in range(N):
            xx = dict(NOM)
            for n in names:
                xx[n] = sample(n, rng)
            below += f(xx) < thr
        print(f"    share of the box below threshold: {below / N:6.1%}  (a share of assumptions, not a probability)")
    print()


def section_params():
    print("Parameters (nominal, low, high, unit, basis)")
    for k, p in PARAMS.items():
        print(f"  {k:15s} {p['nom']:>9.4g} {p['lo']:>9.4g} {p['hi']:>9.4g} {p['unit']:10s} {p['basis']}")
    print(f"Sources (all fetched {FETCHED})")
    for k, (u, t) in SOURCES.items():
        print(f"  {k:12s} {u}\n               {t}")
    print()


if __name__ == "__main__":
    section_params()
    section_a()
    section_b(NOM)
    section_c(NOM)
    section_d(NOM)
    section_e(NOM)
    section_f(NOM)
    section_g()
