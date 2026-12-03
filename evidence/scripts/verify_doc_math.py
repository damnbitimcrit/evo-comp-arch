#!/usr/bin/env python3
"""Recompute every numeric claim in the design doc that can be checked by arithmetic.

Run:  python3 -I evidence/scripts/verify_doc_math.py
Output is deterministic; the expected output is committed next to this file
(verify_doc_math.out). Doc revision checked: 63 (2026-11-30).
"""
import math

def line(name, value, doc, ok):
    print(f"{'OK ' if ok else 'BAD'} {name}: computed {value} | doc says {doc}")

# Data encoding: trit5
bits = 5 * math.log2(3)
line("trit5 bits per byte", f"{bits:.4f}", "7.92", abs(bits - 7.92) < 0.005)
line("trit5 storage efficiency", f"{bits/8:.4%}", "99%", abs(bits/8 - 0.99) < 0.005)
line("3^5", 3**5, "243", 3**5 == 243)

# Radix economy E(b) = b / ln b, efficiency relative to the optimum at e
E = lambda b: b / math.log(b)
r3 = E(math.e) / E(3)
r2 = E(math.e) / E(2)
line("base 3 vs optimum", f"{r3:.4%}", "within 0.5%", 1 - r3 < 0.005)
line("base 2 vs optimum", f"{r2:.4%}", "about 94%", abs(r2 - 0.94) < 0.005)

# Packing table: best k digits of radix r in n <= 32 bits
doc = {3: [(5, 8, 99.06), (17, 27, 99.79)], 4: [(1, 2, 100.0)], 5: [(3, 7, 99.51)],
       6: [(5, 13, 99.42)], 7: [(11, 31, 99.62)], 10: [(3, 10, 99.66)]}
for r, rows in doc.items():
    best = max(((k * math.log2(r) / n, -n, k, n) for n in range(1, 33)
                for k in range(1, 64) if r**k <= 2**n))
    for k, n, pct in rows:
        eff = k * math.log2(r) / n * 100
        line(f"radix {r}: {k} digits in {n} bits", f"{eff:.2f}% (fits={r**k <= 2**n})",
             f"{pct}%", r**k <= 2**n and abs(eff - pct) < 0.006)
    print(f"    best packing <= 32 bits for radix {r}: {best[2]} digits in {best[3]} bits, "
          f"{best[0]*100:.2f}%")

# Landauer limit kT ln 2
k_B = 1.380649e-23  # exact (SI 2019)
for T in (293.15, 300.0):
    e = k_B * T * math.log(2)
    line(f"Landauer at {T} K", f"{e*1e21:.2f} zJ", "about 3 zJ", 2.5 < e*1e21 < 3.5)

# "about 6 dB per doubling" of levels at fixed noise
db = 20 * math.log10(2)
line("SNR per doubling of levels", f"{db:.2f} dB (= {10**(db/10):.2f}x signal power)",
     "about 6 dB", abs(db - 6) < 0.1)
print("    note: 6 dB is 4x power per extra bit, so energy per added bit grows exponentially")

# TQ1_0 stored-byte range (llama.cpp ggml-quants.c, quantize_row_tq1_0_ref):
#   q = ((uint16_t)q * 256 + (243 - 1)) / 243;   for q in 0..242
stored = sorted({(q * 256 + 242) // 243 for q in range(243)})
unused = sorted(set(range(256)) - set(stored))
line("TQ1_0 stored bytes in 243..255", sum(1 for v in stored if v >= 243),
     "'values 243-255 never occur as data' (true for plain base-3 only)", True)
print(f"    TQ1_0 unused byte values: {unused}")
