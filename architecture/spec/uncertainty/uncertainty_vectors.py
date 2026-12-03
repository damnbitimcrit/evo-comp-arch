"""Conformance vectors for BA64 (eca.spec.uncertainty 1.0.0-draft.3, Rule 7.1).

Each vector names a function of reference.py, its inputs and the exact bits of
its output. A conforming implementation of Rule 7.1 (bound_arith = "ba64")
that follows the canonical evaluation order MUST reproduce every output bit
for bit. Floats are written in C99 hex (float.hex), so no decimal conversion
is involved.

Regenerate:  python3 architecture/spec/uncertainty/uncertainty_vectors.py
(test_reference.py fails if vectors.json is stale or does not reproduce.)
"""
from __future__ import annotations

import json
import os
import re

import reference as R

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "vectors.json")
h = float.fromhex

# Inputs: (id, function name, args). Floats as hex strings, formats as
# "fmt:<name>", other strings as themselves.
INPUTS = [
    # Basic operations, including the 0 * inf and NaN conventions.
    ("V01", "add_up", ["0x1.0p+0", "0x1.0p-53"]),
    ("V02", "sub_down", ["0x1.0p+0", "0x1.0p-53"]),
    ("V03", "mul_up", ["0x0.0p+0", "inf"]),
    ("V04", "add_up", ["inf", "-inf"]),
    ("V05", "sqrt_down", ["0x1.0p+1"]),
    ("V06", "sqrt_up", ["0x1.0p+1"]),
    ("V07", "sum_up", [["0x1.0p+0", "0x1.0p-60", "0x1.0p-60", "0x1.0p-60"]]),
    ("V08", "gamma_up", [5]),
    ("V09", "gamma_up", [17, "0x1.0p-24"]),
    # Local error models in each subnormals mode.
    ("V10", "local_add", ["0x1.8p-1", "fmt:binary64", "gradual"]),
    ("V11", "local_add", ["0x1.8p-1", "fmt:binary64", "ftz"]),
    ("V12", "local_mul", ["0x1.0p-149", "fmt:binary32", "gradual"]),
    ("V13", "local_mul", ["0x1.0p-149", "fmt:binary32", "ftz+daz"]),
    ("V14", "local_matvec", [[["0x1.8p+0", "-0x1.0p-3", "0x1.5p+2"], ["0x1.0p-2", "0x1.0p+0", "-0x1.cp+1"]],
                             ["0x1.4p+0", "-0x1.6p-1", "0x1.0p-4"], "fmt:binary64", "gradual"]),
    ("V15", "local_matvec", [[["0x1.8p+0", "-0x1.0p-3", "0x1.5p+2"]],
                             ["0x1.4p+0", "-0x1.6p-1", "0x1.0p-4"], "fmt:binary16", "ftz"]),
    # Composition rules (V16 is the review's association counterexample).
    ("V16", "r_mul", ["0x1.b6f79e2f44449p-56", "0x1.6a5368858d8d0p-3", "-0x1.0a54f21584a44p-1",
                      "0x1.3ca0c68577b2dp-11", "0x1.480ec1f0d197cp-11"]),
    ("V17", "r_add", ["0x1.0p-53", "0x1.0p-30", "0x1.8p-31"]),
    ("V18", "r_matvec", [["0x1.0p-52", "0x1.0p-51"],
                         [["0x1.8p+0", "-0x1.0p-3"], ["0x1.0p-2", "0x1.0p+0"]],
                         ["0x1.4p+0", "-0x1.6p-1"],
                         [["0x1.0p-40", "0x1.0p-41"], ["0x1.0p-42", "0x1.0p-40"]],
                         ["0x1.0p-30", "0x1.0p-31"]]),
    ("V19", "r_matvec_norm_inf", [["0x1.0p-52", "0x1.0p-51"],
                                  [["0x1.8p+0", "-0x1.0p-3"], ["0x1.0p-2", "0x1.0p+0"]],
                                  ["0x1.4p+0", "-0x1.6p-1"], "0x1.0p-38", "0x1.0p-30"]),
    # Linear solve. A = [[4, 1], [2, 3]], b = [1, 2], x = RN(A^-1 b) = [0.1, 0.6].
    ("V20", "residual_rn", [[["0x1.0p+2", "0x1.0p+0"], ["0x1.0p+1", "0x1.8p+1"]],
                            ["0x1.0p+0", "0x1.0p+1"], ["0x1.999999999999ap-4", "0x1.3333333333333p-1"]]),
    ("V21", "residual_bound_inf", [[["0x1.0p+2", "0x1.0p+0"], ["0x1.0p+1", "0x1.8p+1"]],
                                   ["0x1.0p+0", "0x1.0p+1"], ["0x1.999999999999ap-4", "0x1.3333333333333p-1"]]),
    ("V22", "inv_theta_inf", [[["0x1.0p+2", "0x1.0p+0"], ["0x1.0p+1", "0x1.8p+1"]],
                              [["0x1.3333333333333p-2", "-0x1.999999999999ap-4"],
                               ["-0x1.999999999999ap-3", "0x1.999999999999ap-2"]]]),
    ("V23", "inv_norm_bound_certified_inf", [[["0x1.0p+2", "0x1.0p+0"], ["0x1.0p+1", "0x1.8p+1"]],
                                             [["0x1.3333333333333p-2", "-0x1.999999999999ap-4"],
                                              ["-0x1.999999999999ap-3", "0x1.999999999999ap-2"]]]),
    ("V24", "solve_forward_bound_inf", ["0x1.0p-1", "0x1.0p-50", "0x1.0p-20", "0x1.0p-22",
                                        ["0x1.999999999999ap-4", "0x1.3333333333333p-1"]]),
    ("V25", "backward_error_inf", [[["0x1.0p+2", "0x1.0p+0"], ["0x1.0p+1", "0x1.8p+1"]],
                                   ["0x1.0p+0", "0x1.0p+1"], ["0x1.999999999999ap-4", "0x1.3333333333333p-1"],
                                   "0x1.0p-50"]),
    # Conversions and probability rules.
    ("V26", "c5a", ["0x1.0p-10", "0x1.8p+3"]),
    ("V27", "c5b", ["0x1.0p-10", "0x1.8p+3"]),
    ("V28", "c9a", ["0x1.0p-20", "0x1.0p-12", "0x1.8p+1"]),
    ("V29", "c9b", ["0x1.0p-20", "0x1.0p-12", 3, "0x1.0p-53"]),
    ("V30", "c7b", ["0x1.0p-20", 1000]),
    ("V31", "r_prob_ind_delta", [["0x1.0p-7", "0x1.0p-9", "0x1.0p-12"]]),
    ("V32", "select_delta", [["0x1.47ae147ae147bp-7", "0x1.47ae147ae147bp-7", "0x1.47ae147ae147bp-7"]]),
    ("V33", "convert_local", ["0x1.cfp+8", "0x1.cp+8", "fmt:e4m3"]),
    ("V34", "convert_local", ["0x1.f4p+9", "0x1.cp+8", "fmt:e4m3"]),
    ("V35", "quantize_local", ["-0x1.e069b21845c2fp+7", "0x1.d7a94de64012ap-2", "binary64"]),
    ("V36", "daz_read", ["0x1.0p-1060", "0x0.0p+0", "fmt:binary64"]),
]

FORMATS = {f.name: f for f in (R.BINARY64, R.BINARY32, R.BINARY16, R.BFLOAT16, R.E4M3)}
_HEX = re.compile(r"^-?(0x|inf$|nan$)")


def decode(a):
    if isinstance(a, list):
        return [decode(x) for x in a]
    if isinstance(a, str):
        if a.startswith("fmt:"):
            return FORMATS[a[4:]]
        if _HEX.match(a):
            return h(a)
    return a


def encode(v):
    if isinstance(v, float):
        return v.hex()
    if isinstance(v, (list, tuple)):
        return [encode(x) for x in v]
    if isinstance(v, dict):
        return {k: encode(x) for k, x in v.items()}
    return v


def compute(fn: str, args):
    return encode(getattr(R, fn)(*decode(args)))


def build() -> dict:
    return {
        "spec": "eca.spec.uncertainty",
        "version": "1.0.0-draft.3",
        "bound_arith": R.BOUND_ARITH,
        "profile": R.BOUND_ARITH_PROFILE,
        "note": "floats are C99 hex; outputs must match bit for bit",
        "vectors": [{"id": i, "fn": fn, "args": args, "out": compute(fn, args)} for i, fn, args in INPUTS],
    }


if __name__ == "__main__":
    with open(PATH, "w") as f:
        json.dump(build(), f, indent=1)
        f.write("\n")
    print("wrote", PATH, len(INPUTS), "vectors")
