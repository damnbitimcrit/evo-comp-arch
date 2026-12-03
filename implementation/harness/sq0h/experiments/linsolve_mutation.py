"""Mutation campaign for the linear-solve verifier (eca.verifier section 5; owner's D31).

Evidence for the verifier lineage's defect allowance delta_defect, which D31
says must be justified and never defaults to zero.

One trial:
1. draw a dev instance (`linsys-dev-v1`, the point's n) and a mutation class;
2. the producer's result `x_good = numpy.linalg.solve(A, b)`, and its claims.
   Primary (`model`): the a priori error model a LAPACK-based engine would
   declare: forward eps = 2 n u kappa_inf(A) ||x_good||, backward c = 2 n u
   (u = 2^-53), stated as (c ||A||, c ||b||). Secondary (`tight`, tally only):
   S = 10 times the true error, which no producer can know; it shows how far
   an a posteriori bound sits above the actual error. (A dry run with `tight`
   as the primary claim gave a 100% forward false-alarm rate: uninformative.
   The design was changed before the measured run; research log, 2026-11-30.)
3. a mutated result `x_bad` carrying the same claims;
4. ground truth: err(x) = ||x - x*||_inf against a reference x* accurate to
   about 30 digits (mpmath refinement), and eta(x) exactly (rational
   arithmetic). A result is *bad* if its claim is false; a margin of the
   reference's own uncertainty separates bad, good and ambiguous;
5. every method checks both results.

Outputs (proportions with Clopper-Pearson intervals):
- `unsound_<m>`: the established bound is below the truth (forward: eps < err;
  backward: eta_est < eta). Any 1 here is a verifier defect.
- `miss_<m>`: among results whose `model` claim is false, the verifier said `pass`.
- `falsealarm_<m>`: among producer results whose `model` claim is true, the
  verifier said `fail` (which includes "could not tell"). The `tight` claim's
  rates are in the detail tally.

What the rates mean: they are rates over *this* distribution (dev instances x
10 mutation classes, uniform), not over all inputs. Extrapolating them to
another distribution is modelled, not measured.
"""
from __future__ import annotations

import copy
import math
from collections import Counter, defaultdict

import numpy as np

from sq0h.verifiers import linsolve as L
from sq0h.workloads import linsys, sets

S_CLAIM = 10.0
S_LOOSE = 1000.0
U = 2.0 ** -53
MUTATIONS = ("flip-low", "flip-high", "flip-exp", "flip-sign", "rel-noise", "stale-rhs",
             "perturbed-A", "float32", "swap", "zero")
SHORT = {"residual-rigal-gaches": "rg", "residual-approx-inverse": "ai", "residual-condition-estimate": "ce"}
#: Method families, chosen by the grid key "family" (default "binary64", which keeps
#: the meaning of specs written before the key existed). "dot2" is the residual
#: computed with error-free transformations (sq0h/verifiers/residual_dot2.py).
FAMILIES = {
    "binary64": SHORT,
    "dot2": {"x-sq0h.rigal-gaches-dot2": "rg2", "x-sq0h.approx-inverse-dot2": "ai2",
             "x-sq0h.condition-estimate-dot2": "ce2"},
}
BACKWARD = {"residual-rigal-gaches", "x-sq0h.rigal-gaches-dot2"}


def _checker(method):
    if method.startswith("x-sq0h."):
        from sq0h.verifiers import residual_dot2 as D
        return D.check
    return L.check


def mutate(kind: str, A, b, x, rng):
    y = x.copy()
    n = len(x)
    i = int(rng.integers(n))
    if kind.startswith("flip"):
        lo, hi = {"flip-low": (0, 26), "flip-high": (26, 52), "flip-exp": (52, 63), "flip-sign": (63, 64)}[kind]
        bit = int(rng.integers(lo, hi))
        u = y.view(np.uint64)
        u[i] ^= np.uint64(1) << np.uint64(bit)
    elif kind == "rel-noise":
        d = 10.0 ** rng.uniform(-15, -3)
        y = x + d * np.abs(x) * rng.standard_normal(n)
    elif kind == "stale-rhs":
        d = 10.0 ** rng.uniform(-12, -2)
        b2 = b.copy()
        b2[i] += d * float(np.max(np.abs(b)))
        y = np.linalg.solve(A, b2)
    elif kind == "perturbed-A":
        d = 10.0 ** rng.uniform(-14, -4)
        G = rng.standard_normal((n, n))
        E = d * np.linalg.norm(A, np.inf) * G / np.linalg.norm(G, np.inf)
        y = np.linalg.solve(A + E, b)
    elif kind == "float32":
        y = np.linalg.solve(A.astype(np.float32), b.astype(np.float32)).astype(np.float64)
    elif kind == "swap":
        if n > 1:
            j = (i + 1 + int(rng.integers(n - 1))) % n
            y[i], y[j] = y[j], y[i]
    elif kind == "zero":
        y[i] = 0.0
    return y


def setup(point, seed_seq):
    st = _setup(point, seed_seq)
    fam = point.get("family", "binary64")
    st["methods"] = FAMILIES[fam]
    if fam == "dot2":
        from sq0h.verifiers import residual_dot2 as D
        D.check_eft()
    return st


def reference_margin(info: dict, xnorm: float, kappa_inf: float, n: int) -> float:
    """Ambiguity margin of the reference x* from `linsys.reference_solution`:
    a reasoned bound on ||x_ref - x*||_inf (review evidence-campaign-design F10).

    Argument [reasoned]. The refinement computes r = b - A x_k in mpmath at
    p bits (p = dps_to_prec(info['dps']), unit roundoff u_p = 2^-p), solves for
    the correction d_k with the binary64 LU, and stores x_{k+1} = x_k + d_k
    rounded to p bits. With e_k = x_k - x*:
      e_{k+1} = -E A e_k + (A^-1 + E)(dr + d64) + dx,
    where E is the binary64 solve's error (||E A|| <= rho, rho ~ n kappa 2^-53),
    dr the residual's rounding at p bits, |dr| <= gamma_{n+1}(|b| + |A||x_k|)
    with gamma_{n+1} ~ (n+1) u_p, d64 the rounding of r to binary64 (a
    contraction term ~ kappa 2^-53 ||e_k||), and |dx| <= u_p |x_{k+1}|. So
      ||e_{k+1}|| <= rho' ||e_k|| + (1+rho) ||A^-1|| ||dr|| + u_p ||x||,
    and ||A^-1|| ||dr|| <= gamma_{n+1} ||A^-1|| (||b|| + ||A|| ||x||)
    <= 2 (n+1) u_p kappa_inf ||x|| (||b|| <= ||A|| ||x*||). With rho' <= 1/2,
    which convergence to 10^-tol_digits implies, eliminating ||e_k|| through
    ||d_k|| >= ||e_k|| - ||e_{k+1}|| - u_p ||x|| gives
      ||e_final|| <= ||d_last|| + 6 (n+1) kappa_inf u_p ||x|| + 3 u_p ||x||.
    The old margin 4 ||d_last|| (= 4 rel_correction ||x||) covers the first
    term only: once the corrections reach the residual's noise floor
    kappa u_p, the last correction no longer measures the error (17x too small
    on svd-one-small n=8 kappa=1e12 i=0 against a 90-digit reference). The
    second term is taken as 8 (n+2) kappa_inf u_p ||x||, which covers
    6 (n+1) + 3 with room for kappa_inf being computed in binary64.
    """
    import mpmath
    u_p = 2.0 ** -mpmath.libmp.dps_to_prec(int(info["dps"]))
    return (4.0 * info["rel_correction"] + 8.0 * (n + 2) * kappa_inf * u_p) * xnorm + 1e-300


def _setup(point, seed_seq):
    n = int(point["n"])
    cases, skipped = [], []
    for inst in sets.instances(sets.LINSYS_DEV_V1, n_filter=[n]):
        x_ref, info = linsys.reference_solution(inst.A, inst.b)
        if not info["converged"]:
            skipped.append(inst.id)
            continue
        xg = np.linalg.solve(inst.A, inst.b)
        xnorm = float(max(abs(v) for v in x_ref))
        kappa = float(np.linalg.cond(inst.A, np.inf))
        cases.append({"inst": inst, "x_ref": x_ref, "ref_unc": reference_margin(info, xnorm, kappa, n),
                      "xnorm": xnorm, "xg": xg, "err_g": linsys.forward_error_inf(xg, x_ref),
                      "eta_g": linsys.backward_error_true_inf(inst.A, inst.b, xg),
                      "kappa_inf": kappa})
    return {"cases": cases, "skipped": skipped, "tally": defaultdict(Counter), "n": n}


def _truth_forward(err, eps, unc):
    if err > eps + unc:
        return "bad"
    if err <= eps - unc:
        return "good"
    return "ambiguous"


def _truth_backward(eta, c):
    if eta > c * (1 + 1e-9):
        return "bad"
    if eta <= c * (1 - 1e-9):
        return "good"
    return "ambiguous"


# Public names for other campaigns that reuse this ground truth (linsolve_evidence).
truth_forward = _truth_forward
truth_backward = _truth_backward


def measure(state, rep, rng):
    case = state["cases"][int(rng.integers(len(state["cases"])))]
    kind = MUTATIONS[int(rng.integers(len(MUTATIONS)))]
    inst = case["inst"]
    A, b, xg = inst.A, inst.b, case["xg"]
    xb = mutate(kind, A, b, xg, rng)
    finite_b = bool(np.all(np.isfinite(xb)))
    err_b = linsys.forward_error_inf(xb, case["x_ref"]) if finite_b else math.inf
    eta_b = linsys.backward_error_true_inf(A, b, xb) if finite_b else math.inf
    n = A.shape[0]
    nA, nb = float(np.max(np.sum(np.abs(A), axis=1))), float(np.max(np.abs(b)))
    # primary: the a priori model claim
    eps_claim = 2 * n * U * case["kappa_inf"] * float(np.max(np.abs(xg)))
    c_claim = 2 * n * U
    # secondary: oracle-tight claim (tally only)
    eps_tight = S_CLAIM * max(case["err_g"], U * case["xnorm"])
    c_tight = S_CLAIM * max(case["eta_g"], U)
    claims = {
        "forward": {"sense": "forward", "eps": eps_claim},
        "backward": {"sense": "backward", "eps_A": c_claim * nA, "eps_b": c_claim * nb},
    }
    loose = {
        "forward": {"sense": "forward", "eps": eps_tight},
        "backward": {"sense": "backward", "eps_A": c_tight * nA, "eps_b": c_tight * nb},
    }
    tg = {"forward": _truth_forward(case["err_g"], eps_claim, case["ref_unc"]),
          "backward": _truth_backward(case["eta_g"], c_claim)}
    tb = {"forward": _truth_forward(err_b, eps_claim, case["ref_unc"]),
          "backward": _truth_backward(eta_b, c_claim)}
    out: dict[str, list] = {}
    tally = state["tally"]
    for m, s in state.get("methods", SHORT).items():
        sense = "backward" if m in BACKWARD else "forward"
        unsound = []
        for which, x, err, eta, truth in (("good", xg, case["err_g"], case["eta_g"], tg[sense]),
                                          ("bad", xb, err_b, eta_b, tb[sense])):
            e = _checker(m)(A, b, x, m, claim=claims[sense], fp_checked=True)
            key = f"{s}/{kind}" if which == "bad" else f"{s}/(good)"
            tally[key]["trials"] += 1
            if e.kind == "unknown":
                tally[key]["unknown"] += 1
            else:
                if sense == "forward":
                    if e.eps < err - case["ref_unc"]:
                        unsound.append(1)
                        tally[key]["UNSOUND"] += 1
                    elif e.eps < err + case["ref_unc"]:
                        tally[key]["soundness_ambiguous"] += 1
                    else:
                        unsound.append(0)
                else:
                    est_eta = e.evidence["eta_backward_rel"]
                    if est_eta < eta:
                        unsound.append(1)
                        tally[key]["UNSOUND"] += 1
                    else:
                        unsound.append(0)
            if which == "bad":
                if truth == "bad":
                    tally[key]["bad"] += 1
                    hit = e.verdict == "fail"
                    tally[key]["detected" if hit else "MISSED"] += 1
                    out.setdefault(f"miss_{s}", []).append(0 if hit else 1)
                elif truth == "ambiguous":
                    tally[key]["truth_ambiguous"] += 1
                else:
                    tally[key]["mutant_within_claim"] += 1
            else:
                if truth == "good":
                    fa = e.verdict == "fail"
                    out.setdefault(f"falsealarm_{s}", []).append(1 if fa else 0)
                    tally[key]["false_alarm_model_claim"] += fa
                    tally[key]["good_model_claims"] += 1
                else:
                    tally[key]["producer_model_claim_false"] += 1
                e2 = copy.copy(e)
                e2.reason = ""
                L._verdict(e2, loose[sense])
                tally[key]["fail_on_tight_claim_S10"] += e2.verdict == "fail"
        out[f"unsound_{s}"] = unsound
    return out


def summarize_point(state):
    return {"tally": {k: dict(v) for k, v in sorted(state["tally"].items())},
            "instances_used": len(state["cases"]), "instances_skipped_reference_not_converged": state["skipped"],
            "claims": {"model_forward": "2 n u kappa_inf(A) ||x_good||_inf", "model_backward": "c = 2 n u",
                       "tight_slack": S_CLAIM}, "mutations": list(MUTATIONS)}


def describe(point, name, spec):
    n = int(point["n"])
    kind, s = name.rsplit("_", 1)
    m = {v: k for fam in FAMILIES.values() for k, v in fam.items()}[s]
    pop = f"linsys-dev-v1 n={n} (all classes and kappas whose reference converged) x 10 mutation classes, uniform"
    base = {"estimand": "proportion",
            "prototype_limit": "binary64 inputs; reference x* by mpmath refinement (~30 digits); rates hold for this "
                               "distribution of instances and mutations only"}
    if kind == "unsound":
        return dict(base, sides="upper",
                    subject=f"soundness violations of verifier {m} (lineage sq0-harness-verifiers): established bound "
                            f"below the true error, over producer and mutated results; {pop}",
                    metric=f"unsound rate, {m}", unit="fraction",
                    notes="one-sided upper bound; evidence for delta_defect (D31)")
    if kind == "miss":
        return dict(base, sides="upper",
                    subject=f"missed detections by verifier {m}: verdict 'pass' on a mutated result whose claimed bound "
                            f"(the producer's a priori model: forward 2 n u kappa_inf ||x||, backward 2 n u) is false; {pop}",
                    metric=f"miss rate, {m}", unit="fraction")
    if kind == "falsealarm":
        return dict(base, sides="two",
                    subject=f"false alarms by verifier {m}: verdict 'fail' on the producer's result whose a priori "
                            f"model claim (forward 2 n u kappa_inf ||x||, backward 2 n u) is true; {pop}",
                    metric=f"false-alarm rate on true model claims, {m}", unit="fraction",
                    notes="a 'fail' here includes 'could not tell': the verifier's bound was looser than the claim")
    return None
