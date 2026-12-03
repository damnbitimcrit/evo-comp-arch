#!/usr/bin/env python3
"""Reproducible arithmetic behind ledger records NEW-F11-01, NEW-F11-02, NEW-COV-03-01 and PA-ENC-02.

Those records first cited scratchpad scripts under /tmp, which an outside auditor cannot re-run.
This script replaces them. It uses exact integer comparisons (r**k <= 2**b), not floating-point
ceilings, and checks the design doc's "Beyond ternary" table (doc lines 313-322) row by row.

"Best packing up to 32 bits" is read as: the highest storage efficiency k*log2(r)/b over all
group sizes b <= 32 bits, where k is the largest digit count with r**k <= 2**b. Ties (multiples
of the same packing, e.g. 5-in-8 and 10-in-16 and 20-in-32 for radix 3) are reported.

Usage: python3 -I tools/radix_packing.py   (writes raw/radix-packing.json and prints a summary)
"""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DOC_TABLE = {  # radix: list of (digits, bits, efficiency as printed)
    3: [(5, 8, "99.06%"), (17, 27, "99.79%")],
    4: [(1, 2, "100%")],
    5: [(3, 7, "99.51%")],
    6: [(5, 13, "99.42%")],
    7: [(11, 31, "99.62%")],
    10: [(3, 10, "99.66%")],
}


def kmax(r, b):
    k = 0
    while r ** (k + 1) <= 2 ** b:
        k += 1
    return k


def eff(r, k, b):
    return k * math.log2(r) / b


def best_upto(r, B):
    rows = [(eff(r, kmax(r, b), b), kmax(r, b), b) for b in range(1, B + 1) if kmax(r, b) > 0]
    top = max(e for e, _, _ in rows)
    return top, [(k, b) for e, k, b in rows if abs(e - top) < 1e-12]


def fmt(e, nd=2):
    return f"{100 * e:.{nd}f}%"


def main():
    out = {"about": __doc__.strip().splitlines()[0], "rows": [], "radix_economy": {}, "trit5": {},
           "worst_within": {}}
    ok_all = True
    for r, rows in DOC_TABLE.items():
        top, argmax = best_upto(r, 32)
        for k, b, printed in rows:
            fits = r ** k <= 2 ** b
            exact = eff(r, k, b)
            printed_ok = fmt(exact) == printed or (printed == "100%" and abs(exact - 1) < 1e-12)
            is_best = abs(exact - top) < 1e-12
            ok_all &= fits and printed_ok
            out["rows"].append({"radix": r, "digits": k, "bits": b, "fits": fits, "efficiency": round(exact, 6),
                                "printed": printed, "printed_matches": printed_ok, "best_within_32_bits": is_best,
                                "best_value_within_32_bits": round(top, 6), "argmax_within_32_bits": argmax})
    # radix economy (PA-ENC-02): cost ~ b / ln b, optimum at e
    E = lambda b: b / math.log(b)
    out["radix_economy"] = {"E(e)": E(math.e), "E(2)": E(2), "E(3)": E(3), "E(4)": E(4),
                            "base3_vs_optimum": E(math.e) / E(3), "base2_vs_optimum": E(math.e) / E(2)}
    # trit5 (NEW-F11-01)
    out["trit5"] = {"3^5": 3 ** 5, "bits_per_byte": 5 * math.log2(3), "efficiency": 5 * math.log2(3) / 8,
                    "unused_byte_values": list(range(3 ** 5, 256))[:1] + ["..."] + [255]}
    # worst radix within one group (NEW-COV-03-01 caveat)
    for B in (8, 16, 32, 64):
        worst = min(((best_upto(r, B)[0], r) for r in range(2, 17)))
        out["worst_within"][f"{B}_bits_radix_2_16"] = {"radix": worst[1], "best_efficiency": round(worst[0], 6)}
    (ROOT / "raw" / "radix-packing.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    for row in out["rows"]:
        print(f"radix {row['radix']:>2}: {row['digits']:>2} in {row['bits']:>2} bits = {fmt(row['efficiency'], 3)} "
              f"(doc {row['printed']}; matches {row['printed_matches']}; best within 32 bits {row['best_within_32_bits']}; "
              f"argmax {row['argmax_within_32_bits']})")
    re_ = out["radix_economy"]
    print(f"radix economy: base 3 at {fmt(re_['base3_vs_optimum'], 3)} of optimum, base 2 at {fmt(re_['base2_vs_optimum'], 3)}")
    print(f"trit5: {out['trit5']['bits_per_byte']:.4f} bits per byte, {fmt(out['trit5']['efficiency'])}")
    print("worst radix 2-16:", out["worst_within"])
    print("all doc rows fit and match as printed:", ok_all)


if __name__ == "__main__":
    main()
