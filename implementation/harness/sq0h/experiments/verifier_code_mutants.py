"""Does the mutation campaign have the power to see verifier defects? (eca.verifier VI-O3)

A zero-failure mutation campaign bounds only the defects it can detect. This
script plants known defects in the verifier's code (code mutants), runs a
reduced campaign against each, and reports which are killed (the campaign
sees at least one unsound bound or one missed detection) and which survive.
A survivor is a blind spot. The delta_defect argument must then exclude that
defect class by another argument, a proof or a review, or the campaign must
grow.

    cd implementation/harness && PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python3 -m sq0h.experiments.verifier_code_mutants [--trials N] [--append]
"""
from __future__ import annotations

import argparse
import contextlib
import json
import sys

import numpy as np

from sq0h import ba64
from sq0h.experiments import linsolve_mutation as C
from sq0h.verifiers import linsolve as L


@contextlib.contextmanager
def patched(obj, name, value):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        yield
    finally:
        setattr(obj, name, old)


_orig_resbound = ba64.residual_norm_bound_inf
_orig_invnorm = ba64.inv_norm_bound_inf_up
_orig_fwd = ba64.solve_forward_bound_inf
_orig_theta = ba64.theta_inf_up
_orig_bwd = ba64.backward_error_inf_up
_orig_verdict = L._verdict


def m_no_gamma(A, b, x, u_r=ba64.U64, rhat=None):
    rhat = ba64.residual_rn(A, b, x) if rhat is None else rhat
    return ba64.vec_norm_inf(rhat)


def m_no_theta_factor(A, R, theta=None):
    return ba64.mat_norm_inf_up(R)


def m_no_epsA_term(N, r_bound, eps_A, eps_b, x):
    return _orig_fwd(N, r_bound, 0.0, eps_b, x)


def m_theta_half(A, R):
    return _orig_theta(A, R) / 2


def m_bwd_half(A, b, x, r_bound):
    return _orig_bwd(A, b, x, r_bound) / 2


def m_verdict_inverted(est, claim):
    _orig_verdict(est, claim)
    if est.verdict in ("pass", "fail") and est.kind != "unknown" and claim is not None:
        est.verdict = "fail" if est.verdict == "pass" else "pass"


def m_residual_sign(A, b, x):
    A = np.asarray(A, dtype=np.float64)
    acc = np.multiply(A[:, 0], x[0])
    for j in range(1, A.shape[1]):
        acc = np.add(acc, np.multiply(A[:, j], x[j]))
    return np.add(b, acc)


def m_no_outward_rounding(x):
    return np.where(np.isnan(x), np.inf, x)


MUTANTS = {
    "drop-gamma-rounding-term": (ba64, "residual_norm_bound_inf", m_no_gamma),
    "drop-1/(1-theta)": (ba64, "inv_norm_bound_inf_up", m_no_theta_factor),
    "drop-epsA-term": (ba64, "solve_forward_bound_inf", m_no_epsA_term),
    "theta-halved": (ba64, "theta_inf_up", m_theta_half),
    "backward-eta-halved": (ba64, "backward_error_inf_up", m_bwd_half),
    "verdict-inverted": (L, "_verdict", m_verdict_inverted),
    "residual-sign-error": (ba64, "residual_rn", m_residual_sign),
    "no-outward-rounding (vup = identity)": (ba64, "vup", m_no_outward_rounding),
    "condition-safety-factor-0.1": (L, "DEFAULT_SAFETY", 0.1),
}


def campaign(n: int, trials: int, seed: int) -> dict:
    state = C.setup({"n": n}, None)
    unsound = miss = fa = 0
    for r in range(trials):
        rng = np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(r,)))
        out = C.measure(state, r, rng)
        for k, v in out.items():
            if k.startswith("unsound_"):
                unsound += sum(v)
            elif k.startswith("miss_"):
                miss += sum(v)
            elif k.startswith("falsealarm_"):
                fa += sum(v)
    return {"unsound": unsound, "missed": miss, "false_alarms": fa}


def vector_failures() -> list[str]:
    """Formal's BA64 conformance vectors (tests/vectors/uncertainty-vectors.json) that fail now."""
    import os
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "tests")
    sys.path.insert(0, here)
    import test_ba64_vectors as T
    bad = []
    for v in T.VECTORS:
        if v["fn"] not in T.IMPL:
            continue
        try:
            T.test_vector(v)
        except AssertionError:
            bad.append(v["id"])
        except Exception as e:  # noqa: BLE001 - any exception means the vector does not pass
            bad.append(f"{v['id']}:{type(e).__name__}")
    return bad


def main_vectors(append: bool) -> int:
    """Which code mutants do the bit-exact conformance vectors kill?"""
    base = vector_failures()
    per = {}
    for name, (obj, attr, val) in MUTANTS.items():
        if attr == "DEFAULT_SAFETY":
            per[name] = "not applicable: the vectors do not exercise the modelled route"
            continue
        with patched(obj, attr, val):
            per[name] = vector_failures()
    killed = {k: bool(v) and not isinstance(v, str) for k, v in per.items()}
    summary = {"baseline_failures": base, "per_mutant": per, "killed": killed,
               "killed_count": sum(killed.values()), "applicable": sum(1 for v in per.values() if not isinstance(v, str))}
    print(json.dumps(summary, indent=1))
    if append:
        from sq0h import hostinfo
        from sq0h.mlog import writer
        rec = writer.append({
            "subject": "code mutants of the sq0h linear-solve verifier killed by formal's bit-exact BA64 conformance "
                       "vectors (eca.spec.uncertainty draft.3 vectors V01-V09, V20-V25)",
            "metric": "mutants killed by the vectors (any vector no longer bit-identical)",
            "value": summary["killed_count"], "unit": f"of {summary['applicable']} applicable mutants",
            "uncertainty": {"kind": "exact", "note": "deterministic; says nothing about defects outside this mutant list"},
            "class": "measured",
            "command": "cd implementation/harness && PYTHONPATH=. python3 -m sq0h.experiments.verifier_code_mutants --vectors --append",
            "environment": hostinfo.environment(), "detail": summary, "refs": ["M-exp-framework-0079"],
            "notes": "complements M-exp-framework-0079: the campaign kills gross defects on realistic inputs, the "
                     "vectors kill marginal ones (1/(1-theta), eps_A term, theta halved, outward rounding) at a few points",
        })
        print("appended", rec["id"])
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vectors", action="store_true", help="run the mutants against the conformance vectors instead")
    ap.add_argument("--trials", type=int, default=300)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--seed", type=int, default=20261130)
    ap.add_argument("--append", action="store_true")
    a = ap.parse_args(argv)
    ba64.check_fp_mode()
    if a.vectors:
        return main_vectors(a.append)
    results = {"(unmutated)": campaign(a.n, a.trials, a.seed)}
    for name, (obj, attr, val) in MUTANTS.items():
        if attr == "DEFAULT_SAFETY":
            # the default is bound at call time through check()'s signature: patch check instead
            orig_check = L.check
            def chk(*args, _o=orig_check, **kw):
                kw.setdefault("safety", val)
                return _o(*args, **kw)
            with patched(L, "check", chk):
                results[name] = campaign(a.n, a.trials, a.seed)
        else:
            with patched(obj, attr, val):
                results[name] = campaign(a.n, a.trials, a.seed)
        print(name, results[name], flush=True)
    base = results["(unmutated)"]
    killed = {k: (v["unsound"] > 0 or v["missed"] > 0) for k, v in results.items() if k != "(unmutated)"}
    summary = {"baseline": base, "per_mutant": results, "killed": killed,
               "killed_count": sum(killed.values()), "mutants": len(killed)}
    print(json.dumps(summary, indent=1))
    if a.append:
        from sq0h import hostinfo
        from sq0h.mlog import writer
        cmd = (f"cd implementation/harness && PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 "
               f"python3 -m sq0h.experiments.verifier_code_mutants --trials {a.trials} --n {a.n} --seed {a.seed} --append")
        rec = writer.append({
            "subject": f"code mutants of the sq0h linear-solve verifier killed by the mutation campaign "
                       f"(linsys-dev-v1 n={a.n}, {a.trials} trials per mutant, seed {a.seed})",
            "metric": "mutants killed (an unsound bound or a missed detection observed)",
            "value": summary["killed_count"], "unit": f"of {len(killed)} mutants",
            "uncertainty": {"kind": "exact", "note": "deterministic given the seed; says nothing about defects outside this mutant list"},
            "class": "measured", "command": cmd,
            "environment": hostinfo.environment(),
            "seeds": {"master": a.seed, "scheme": "SeedSequence(seed, spawn_key=(trial,))"},
            "detail": summary,
            "prototype_limit": "mutants are hand-written; a survivor means the campaign is blind to that defect class, "
                               "not that the defect is harmless",
        })
        print("appended", rec["id"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
