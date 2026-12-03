"""Blind spot B3: which instrument sees which verifier defect?

For each code mutant in mutlib.MUTANTS (the 9 of M-exp-framework-0079/0080
plus 7 new ones), four instruments:

  campaign  the mutation campaign (linsolve_mutation.measure), `--trials`
            trials at n = 8 and n = 32, binary64 and dot2 families, seed
            20261130 (the code-mutant check's kill rule: >= 1 unsound bound
            or >= 1 missed detection);
  vectors   formal's bit-exact BA64 vectors (VCM.vector_failures);
  tests     the verifier's unit and review tests, in a subprocess with the
            mutant applied (QUICK_TESTS; test_residual_dot2.py and
            test_linsolve_evidence.py are run, with --slow, only on mutants
            that survive everything else, for time);
  oracle    targeted inputs judged by an independent exact oracle (mpmath
            reference or exact rational solve), never by formal's reference:
            T1 producer R = R0/2 (theta ~ 1/2) and R0 = float32 inverse, with
               the candidate's error aligned with the worst row of A^-1;
            T2 input uncertainty: the engine solved A* + E, the verifier is
               told eps_A >= ||E||_inf (and eps_b for a perturbed b); and,
               with eps_A = 0, a perturbation of b aligned with the worst row
               of A^-1 (eps_b only);
            T3 exact small systems (n <= 3) with an aligned error near the
               residual's rounding floor and R = fl(A^-1);
            T4 near-dependent small systems (n = 2..6; half with the
               last row's independent part 1e-17..1e-13, half 1e-13..1e-6), exact solution
               (the family of review dot2-adversarial F3), for the modelled
               routes;
            T5 the modelled routes on dev n = 8 instances (all classes) with
               the candidate's error aligned with the worst row of A^-1, so
               that the bound's slack is the estimator's own: any
               underestimate of ||A^-1|| beyond the safety factor shows.
A bound is unsound when it is below the exact error (forward) or below the
exact backward error (backward); for mpmath references, below by more than
linsolve_mutation.reference_margin.

    cd implementation/harness && PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python3 \
        docs/challenges/harness-blind-spots/mutants.py [--trials 300]

Unlogged. Runtime about 2-3 minutes on a 4-vCPU host.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from fractions import Fraction

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)

import mutlib  # noqa: E402
from sq0h import ba64  # noqa: E402
from sq0h.experiments import linsolve_mutation as C  # noqa: E402
from sq0h.experiments import verifier_code_mutants as VCM  # noqa: E402
from sq0h.verifiers import linsolve as L  # noqa: E402
from sq0h.verifiers import residual_dot2 as D  # noqa: E402
from sq0h.workloads import linsys, sets  # noqa: E402

QUICK_TESTS = ["tests/test_linsolve.py", "tests/test_refimpl_plugin.py", "tests/test_review_verify-0_2_0.py",
               "tests/test_review_dot2-adversarial.py", "tests/test_review_dot2-proof.py",
               "tests/test_linsolve_amortized.py"]
SLOW_TESTS = ["tests/test_residual_dot2.py", "tests/test_linsolve_evidence.py", "tests/test_native_ba64.py"]


# ---------------------------------------------------------------- instruments
def campaign(states, trials, seed=20261130):
    kills = {}
    for key, st in states.items():
        uns = miss = 0
        for r in range(trials[key.split("/")[0]]):
            rng = np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(r,)))
            out = C.measure(st, r, rng)
            for k, v in out.items():
                if k.startswith("unsound_"):
                    uns += sum(v)
                elif k.startswith("miss_"):
                    miss += sum(v)
        kills[key] = [uns, miss]
    return kills


def run_tests(name, files):
    """pytest on `files` with the mutant applied in this process and in every child
    process the tests spawn (the DAZ/FTZ tests run their checks in a child), through
    _site/sitecustomize.py and the SQ0H_MUTANT variable."""
    env = dict(os.environ, PYTHONPATH=os.path.join(HERE, "_site") + os.pathsep + HARNESS)
    env.pop("SQ0H_MUTANT", None)
    if name is not None:
        env["SQ0H_MUTANT"] = name
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *files],
                       cwd=HARNESS, capture_output=True, text=True, env=env)
    tail = [l for l in p.stdout.splitlines() if l.startswith(("FAILED", "ERROR"))][:2]
    return p.returncode, tail


def exact_solve(A, b):
    n = len(b)
    M = [[Fraction(float(A[i, j])) for j in range(n)] + [Fraction(float(b[i]))] for i in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        if M[p][c] == 0:
            return None
        M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c and M[r][c] != 0:
                f = M[r][c] / M[c][c]
                M[r] = [a - f * bb for a, bb in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]


def exact_inverse(A):
    n = A.shape[0]
    cols = [exact_solve(A, np.eye(n)[:, j]) for j in range(n)]
    if any(c is None for c in cols):
        return None
    return [[cols[j][i] for j in range(n)] for i in range(n)]


class Oracle:
    """Precomputed targeted cases; `run()` re-checks them with whatever code is patched in."""

    def __init__(self, seed=7):
        rng = np.random.default_rng(seed)
        self.t1, self.t2, self.t3, self.t4, self.t5 = [], [], [], [], []
        dev = [i for i in sets.instances(sets.LINSYS_DEV_V1, n_filter=[8])
               if i.cls in ("gaussian", "diag-dominant", "spd", "svd-geometric", "badly-scaled")
               and (i.kappa is None or i.kappa <= 1e8)]
        for inst in dev:
            A, b = inst.A, inst.b
            n = len(b)
            xr, info = linsys.reference_solution(A, b)
            kap = float(np.linalg.cond(A, np.inf))
            Ainv = np.linalg.inv(A)
            k = int(np.argmax(np.sum(np.abs(Ainv), axis=1)))
            s = np.sign(Ainv[k, :])
            import mpmath
            for tfac in (1e-6, 1e-9):
                d = Ainv @ s * (tfac * float(np.max(np.abs(b))))
                x = np.array([float(xr[i] + mpmath.mpf(float(d[i]))) for i in range(n)])
                err = linsys.forward_error_inf(x, xr)
                xn = float(max(abs(v) for v in xr))
                unc = C.reference_margin(info, xn, kap, n)
                for Rname, R in (("R0/2", 0.5 * Ainv),
                                 ("float32-inverse", np.linalg.inv(A.astype(np.float32)).astype(np.float64))):
                    self.t1.append((A, b, x, R, err, unc, Rname))
            # T2: the engine solved A* + E (and b* + e); the verifier knows eps_A, eps_b
            G = rng.standard_normal((n, n))
            for rel in (1e-8, 1e-11):
                E = rel * float(np.max(np.sum(np.abs(A), axis=1))) * G / float(np.max(np.sum(np.abs(G), axis=1)))
                Ae = A + E
                eb_vec = rel * float(np.max(np.abs(b))) * rng.uniform(-1, 1, n)
                be = b + eb_vec
                eA = max(sum(abs(Fraction(float(Ae[i, j])) - Fraction(float(A[i, j]))) for j in range(n))
                         for i in range(n))
                eB = max(abs(Fraction(float(be[i])) - Fraction(float(b[i]))) for i in range(n))
                eA_f = math.nextafter(float(eA), math.inf)
                eB_f = math.nextafter(float(eB), math.inf)
                x = np.linalg.solve(Ae, be)
                err = linsys.forward_error_inf(x, xr)
                xn = float(max(abs(v) for v in xr))
                unc = C.reference_margin(info, xn, kap, n)
                self.t2.append((Ae, be, x, eA_f, eB_f, err, unc, A, b))
            # T2b: only b is uncertain, its perturbation aligned with the worst row of A^-1
            for rel in (1e-8, 1e-11):
                be = b + rel * float(np.max(np.abs(b))) * s
                eB = max(abs(Fraction(float(be[i])) - Fraction(float(b[i]))) for i in range(n))
                x = np.linalg.solve(A, be)
                err = linsys.forward_error_inf(x, xr)
                xn = float(max(abs(v) for v in xr))
                unc = C.reference_margin(info, xn, kap, n)
                self.t2.append((A, be, x, 0.0, math.nextafter(float(eB), math.inf), err, unc, A, b))
        # T5: modelled routes, aligned error, every dev n=8 instance
        import mpmath
        for inst in sets.instances(sets.LINSYS_DEV_V1, n_filter=[8]):
            A, b = inst.A, inst.b
            n = len(b)
            xr, info = linsys.reference_solution(A, b)
            if not info["converged"]:
                continue
            kap = float(np.linalg.cond(A, np.inf))
            Ainv = np.linalg.inv(A)
            k = int(np.argmax(np.sum(np.abs(Ainv), axis=1)))
            s = np.sign(Ainv[k, :])
            d = Ainv @ s * (1e-6 * float(np.max(np.abs(b))))
            x = np.array([float(xr[i] + mpmath.mpf(float(d[i]))) for i in range(n)])
            err = linsys.forward_error_inf(x, xr)
            xn = float(max(abs(v) for v in xr))
            self.t5.append((A, b, x, err, C.reference_margin(info, xn, kap, n)))
        # T3: exact small systems, aligned error near the rounding floor
        for _ in range(400):
            n = int(rng.integers(1, 4))
            A = rng.standard_normal((n, n)) if rng.random() < 0.7 else np.diag(2.0 ** rng.integers(-3, 4, n))
            x0 = rng.standard_normal(n)
            b = A @ x0
            xs = exact_solve(A, b)
            Ai = exact_inverse(A)
            if xs is None or Ai is None:
                continue
            k = max(range(n), key=lambda i: sum(abs(v) for v in Ai[i]))
            s = [1 if v >= 0 else -1 for v in Ai[k]]
            t = Fraction(float(np.max(np.abs(b)))) * Fraction(1, 2 ** int(rng.integers(20, 56)))
            d = [sum(Ai[i][j] * s[j] for j in range(n)) * t for i in range(n)]
            x = np.array([float(xs[i] + d[i]) for i in range(n)])
            R = np.array([[float(v) for v in row] for row in Ai])
            err = max(abs(Fraction(float(x[i])) - xs[i]) for i in range(n))
            self.t3.append((A, b, x, R, err))
        # T4: near-dependent small systems, exact solution
        for it in range(600):
            n = int(rng.integers(2, 7))
            A = rng.standard_normal((n, n))
            c = rng.standard_normal(n - 1)
            lo, hi = (-17, -13) if it % 2 == 0 else (-13, -6)
            A[-1] = c @ A[:-1] + 10.0 ** rng.uniform(lo, hi) * rng.standard_normal(n)
            x0 = rng.standard_normal(n)
            b = A @ x0
            try:
                x = np.linalg.solve(A, b)
            except np.linalg.LinAlgError:
                continue
            xs = exact_solve(A, b)
            if xs is None or not np.all(np.isfinite(x)):
                continue
            err = max(abs(Fraction(float(x[i])) - xs[i]) for i in range(n))
            self.t4.append((A, b, x, err))

    def run(self):
        out = {}
        # T1 forward, certified approx-inverse routes with producer R
        for tag, fn, m in (("ai", L.check, "residual-approx-inverse"), ("ai2", D.check, D.M_AI)):
            u = tot = amb = 0
            for A, b, x, R, err, unc, _ in self.t1:
                e = fn(A, b, x, m, R=R, fp_checked=True)
                if e.kind == "unknown":
                    continue
                tot += 1
                if e.eps < err - unc:
                    u += 1
                elif e.eps < err + unc:
                    amb += 1
            out[f"T1/{tag}"] = [u, tot, amb]
        # T2 forward (ai, ce, ai2, ce2) and backward (rg) with input uncertainty
        for tag, fn, m in (("ai", L.check, "residual-approx-inverse"), ("ce", L.check, "residual-condition-estimate"),
                           ("ai2", D.check, D.M_AI), ("ce2", D.check, D.M_CE), ("rg", L.check, "residual-rigal-gaches")):
            u = tot = amb = 0
            for Ae, be, x, eA, eB, err, unc, Astar, bstar in self.t2:
                e = fn(Ae, be, x, m, eps_A=eA, eps_b=eB, fp_checked=True)
                if e.kind == "unknown":
                    continue
                tot += 1
                if e.sense == "forward":
                    if e.eps < err - unc:
                        u += 1
                    elif e.eps < err + unc:
                        amb += 1
                else:
                    # exists dA, db with ||dA|| <= eps_A, ||db|| <= eps_b and (A*+dA) x = b*+db
                    # iff ||b* - A* x||_inf <= eps_A ||x||_inf + eps_b (Rigal-Gaches, inf-norm)
                    n = len(x)
                    xs = [Fraction(float(v)) for v in x]
                    r = max(abs(Fraction(float(bstar[i])) - sum(Fraction(float(Astar[i, j])) * xs[j] for j in range(n)))
                            for i in range(n))
                    if r > Fraction(e.eps_A) * max(abs(v) for v in xs) + Fraction(e.eps_b):
                        u += 1
            out[f"T2/{tag}"] = [u, tot, amb]
        for tag, fn, m in (("ai", L.check, "residual-approx-inverse"), ("ai2", D.check, D.M_AI)):
            u = tot = 0
            for A, b, x, R, err in self.t3:
                e = fn(A, b, x, m, R=R, fp_checked=True)
                if e.kind == "unknown":
                    continue
                tot += 1
                u += Fraction(e.eps) < err
            out[f"T3/{tag}"] = [u, tot, 0]
        for tag, fn, m in (("ce", L.check, "residual-condition-estimate"), ("ce2", D.check, D.M_CE)):
            u = tot = 0
            for A, b, x, err in self.t4:
                e = fn(A, b, x, m, fp_checked=True)
                if e.kind == "unknown":
                    continue
                tot += 1
                u += Fraction(e.eps) < err
            out[f"T4/{tag}"] = [u, tot, 0]
            u = tot = amb = 0
            for A, b, x, err, unc in self.t5:
                e = fn(A, b, x, m, fp_checked=True)
                if e.kind == "unknown":
                    continue
                tot += 1
                if e.eps < err - unc:
                    u += 1
                elif e.eps < err + unc:
                    amb += 1
            out[f"T5/{tag}"] = [u, tot, amb]
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=300)
    ap.add_argument("--only", action="append", default=[])
    ap.add_argument("--slow", action="store_true", help="also run SLOW_TESTS on mutants nothing else kills")
    ap.add_argument("--out", default=None, help="write the JSON result here")
    ap.add_argument("--slow-only", action="append", default=[],
                    help="skip the matrix; run SLOW_TESTS (with -x) on the baseline and on each named mutant")
    a = ap.parse_args()
    ba64.check_fp_mode()
    D.check_eft()
    if a.slow_only:
        res = {str(nm): run_tests(nm, SLOW_TESTS) for nm in [None] + a.slow_only}
        print(json.dumps(res, indent=1))
        return
    states = {}
    for n in (8, 32):
        for fam in ("binary64", "dot2"):
            states[f"n={n}/{fam}"] = C.setup({"n": n, "family": fam}, None)
    trials = {"n=8": a.trials, "n=32": max(1, a.trials // 3)}
    oracle = Oracle()
    sizes = {"T1": len(oracle.t1), "T2": len(oracle.t2), "T3": len(oracle.t3), "T4": len(oracle.t4),
             "T5": len(oracle.t5)}
    base = {"campaign": campaign(states, trials), "vectors": VCM.vector_failures(),
            "tests": run_tests(None, QUICK_TESTS), "oracle": oracle.run()}
    res = {"oracle_case_counts": sizes, "baseline": base, "mutants": {}}
    names = a.only or list(mutlib.MUTANTS)
    for name in names:
        with mutlib.patched(name):
            camp = campaign(states, trials)
            vec = VCM.vector_failures()
            orc = oracle.run()
        tests = run_tests(name, QUICK_TESTS)
        killed = {
            "campaign": any(u > 0 or m > 0 for u, m in camp.values()),
            "vectors": bool(vec),
            "tests": tests[0] != 0,
            "oracle": any(v[0] > 0 for k, v in orc.items() if base["oracle"][k][0] == 0),
        }
        if a.slow and not any(killed.values()):
            slow = run_tests(name, SLOW_TESTS)
            killed["slow_tests"] = slow[0] != 0
            tests = (tests, slow)
        res["mutants"][name] = {"killed": killed, "campaign": camp, "vectors": vec, "tests": tests, "oracle": orc}
        print(name, killed, flush=True)
    res["trials"] = trials
    txt = json.dumps(res, indent=1, default=str)
    if a.out:
        with open(a.out, "w") as f:
            f.write(txt)
    else:
        print(txt)


if __name__ == "__main__":
    main()
