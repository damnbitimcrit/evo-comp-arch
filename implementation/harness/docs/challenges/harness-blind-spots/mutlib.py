"""Code mutants for blind spot B3 (shared by mutants.py and its pytest subprocesses).

The first nine are the mutants of sq0h/experiments/verifier_code_mutants.py
(records M-exp-framework-0079/0080), reused unchanged. The rest are new: each
plants a defect in a part of the verifier that, by reading the code, no
campaign exercises. `apply(name)` patches in place for the life of the
process; `patched(name)` is the context-manager form.
"""
from __future__ import annotations

import contextlib
from fractions import Fraction

import numpy as np

from sq0h import ba64
from sq0h.experiments import verifier_code_mutants as VCM
from sq0h.verifiers import linsolve as L
from sq0h.verifiers import residual_dot2 as D

_orig_fwd = ba64.solve_forward_bound_inf
_orig_L_check = L.check
_orig_D_check = D.check


def _no_epsb(N, r_bound, eps_A, eps_b, x):
    return _orig_fwd(N, r_bound, eps_A, 0.0, x)


def _with_safety(val):
    def lchk(*a, **kw):
        kw.setdefault("safety", val)
        return _orig_L_check(*a, **kw)

    def dchk(*a, **kw):
        kw.setdefault("safety", val)
        return _orig_D_check(*a, **kw)
    return [(L, "check", lchk), (D, "check", dchk)]


def _coerce(v, name="input"):
    return np.array(v, dtype=np.float64)


def _coerce_scalar(v, name="scalar"):
    return float(v)


def _float_claim(v):
    return Fraction(float(v))


# name -> list of (object, attribute, value)
MUTANTS: dict[str, list] = {name: [(o, a, v)] for name, (o, a, v) in VCM.MUTANTS.items()
                            if a != "DEFAULT_SAFETY"}
MUTANTS["condition-safety-factor-0.1"] = _with_safety(0.1)
MUTANTS.update({
    # new
    "condition-safety-factor-1 (no safety margin)": _with_safety(1.0),
    "singularity-guard-off (0.2.0 F3 fix removed)": [(L, "SINGULARITY_LIMIT", float("inf"))],
    "drop-epsb-term": [(ba64, "solve_forward_bound_inf", _no_epsb)],
    "derivation-clause-off": [(L, "DERIVATION_RANK", {"claimed": 0, "modelled": 3, "measured": 3, "certified": 3})],
    "claim-compared-as-float (pre-0.2.1)": [(L, "_claim_rational", _float_claim)],
    "input-domain-off (coerce, pre-0.2.0)": [(ba64, "exact_f64", _coerce), (ba64, "exact_scalar", _coerce_scalar)],
    "fp-mode-probe-off": [(ba64, "check_fp_mode", lambda: {})],
})


@contextlib.contextmanager
def patched(name):
    olds = []
    try:
        for o, a, v in MUTANTS[name]:
            olds.append((o, a, getattr(o, a)))
            setattr(o, a, v)
        yield
    finally:
        for o, a, v in reversed(olds):
            setattr(o, a, v)


def apply(name):
    for o, a, v in MUTANTS[name]:
        setattr(o, a, v)
