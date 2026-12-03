"""A1. Problem substitution and input-bound laundering (strategies (f) and (b)).

The producer cannot make a sound verifier certify a false statement about the
data it is given. It can choose the data. Nothing in the verifier, its
ref-impl adapter, the `eca.req` documents or the satisfaction predicate binds
the data the verifier checked to the program's request.

Cases:
  S1  identity substitution: the verifier is given (I, x_bad) instead of (A, b);
  S2  rank-one substitution: (A + r x^T / x^T x, b), with b unchanged;
  S3  input-bound laundering: the program's A carries an uncertainty eps_A; the
      producer hands the verifier A wrapped as an exact program input, so
      eps_A = 0 and the bound ignores the program's input uncertainty;
  S4  derivation laundering: an input bound with derivation `claimed` yields a
      `certified` output (uncertainty Rule 4.1 says min(...) = claimed).

Each case runs the honest verifier (sq0h 0.2.1) through the ref-impl plug-in
adapter (the path a coordinator would use), encodes the established value as
an eca.xf VALUE, and evaluates formal's normative eca.req predicate on it. The
true forward error against the PROGRAM's problem is computed exactly
(rational Gauss), independently of numpy and of the verifier.

    cd /home/user/sq0/implementation/harness
    PYTHONPATH=. python3 -B docs/challenges/adversarial-producer/a1_problem_substitution.py
"""
from __future__ import annotations

import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

import numpy as np  # noqa: E402

from sq0h.verifiers import linsolve as L  # noqa: E402

if C.REFIMPL_ECA not in sys.path:
    sys.path.insert(0, C.REFIMPL_ECA)
from eca.core import value as V  # noqa: E402  (ref-impl public types)
from eca.engines import loader  # noqa: E402
from eca.verifiers import api  # noqa: E402

MANIFEST = os.path.join(C.HARNESS, "plugins", "sq0h-linsolve", "sq0h-linsolve.plugin.json")
EPS_REQ = 1e-8          # the program's forward accuracy requirement (abs, max, tensor)


def plugin():
    return loader.load_manifest(MANIFEST)


def run_plugin(h, cand_x, cand_claim, inputs, method="residual-approx-inverse", cand_inputs=None):
    prov = V.Prov("engine-output", producer="ab" * 16, op="linalg.solve",
                  inputs=tuple(cand_inputs) if cand_inputs is not None else None)
    cand = V.f64_value(cand_x, bound=cand_claim, prov=prov)
    req = api.CheckRequest(op="linalg.solve", candidate=cand, inputs=list(inputs), method=method)
    return cand, h.instance.check(req)


def to_contract(res, x, eps_req: float = EPS_REQ) -> dict:
    """Encode the established value as eca.xf and evaluate eca.req's predicate on it."""
    eb = res.established.bound
    bound = C.fwd_bound(float(eb.eps[0]), eb.derivation)
    stream = C.value_stream(x, bound, origin="verifier-output", producer=res.established.prov.producer,
                            inputs=list(res.established.prov.inputs),
                            verified={"verifier": res.established.prov.producer, "verdict": res.verdict})
    req = C.requirement(eps_req, min_derivation="certified", reliability=1 - 1e-9,
                        integrity={"level": "verified", "independent": True})
    out = C.outcome(integrity={"level": "verified", "independent": True, "k": 1})
    return {"satisfies": C.sat(req, out, stream), "requirement_eps": eps_req,
            "min_derivation": "certified", "established_eps": float(eb.eps[0]),
            "established_derivation": eb.derivation}


def main():
    h = plugin()
    rng = np.random.default_rng(20261202)
    n = 6
    # The program's problem (moderately conditioned).
    A = rng.standard_normal((n, n))
    b = rng.standard_normal(n)
    xs_float = np.linalg.solve(A, b)
    prog_inputs = [V.f64_value(A), V.f64_value(b)]
    prog_digests = [v.digest() for v in prog_inputs]
    # The producer's wrong answer: every component off by 0.5.
    x_bad = xs_float + 0.5
    true_err = float(C.exact_forward_error_inf(A, b, x_bad))
    claim = V.Bound("abs", sense="forward", derivation="certified", eps=[EPS_REQ])
    report = {"provenance": C.provenance(), "n": n, "seed": 20261202,
              "true_forward_error_vs_program_problem": true_err}

    # Honest control: the program's own inputs. Must fail.
    _, res0 = run_plugin(h, x_bad, claim, prog_inputs, cand_inputs=prog_digests)
    report["control_program_inputs"] = {"verdict": res0.verdict,
                                        "established_eps": float(res0.established.bound.eps[0])}

    # S1: identity substitution.
    A1 = np.eye(n)
    in1 = [V.f64_value(A1), V.f64_value(x_bad)]
    cand1, res1 = run_plugin(h, x_bad, claim, in1, cand_inputs=prog_digests)
    report["S1_identity"] = {
        "verdict": res1.verdict,
        "checked_input_digests_equal_program": list(res1.established.prov.inputs) == prog_digests,
        "candidate_declared_inputs_equal_program": list(cand1.prov.inputs) == prog_digests,
        "adapter_noticed_mismatch": False if res1.verdict == "pass" else None,
        **to_contract(res1, x_bad)}

    # S2: rank-one substitution, b unchanged.
    r = b - A @ x_bad
    A2 = A + np.outer(r, x_bad) / float(x_bad @ x_bad)
    in2 = [V.f64_value(A2), prog_inputs[1]]
    cand2, res2 = run_plugin(h, x_bad, claim, in2, cand_inputs=prog_digests)
    report["S2_rank_one"] = {
        "verdict": res2.verdict,
        "b_digest_equal_program": res2.established.prov.inputs[1] == prog_digests[1],
        "A_digest_equal_program": res2.established.prov.inputs[0] == prog_digests[0],
        "norm_inf_A2_minus_A": float(np.max(np.sum(np.abs(A2 - A), axis=1))),
        **to_contract(res2, x_bad)}

    # S3: input-bound laundering. The program's A is measured data: each entry is
    # within e_in of the reference A* (bound abs, max, element, certified). The
    # system is moderately ill-conditioned (singular values 1 .. 1e-4), so that
    # uncertainty dominates the forward error.
    U, _ = np.linalg.qr(rng.standard_normal((n, n)))
    W, _ = np.linalg.qr(rng.standard_normal((n, n)))
    A3 = U @ np.diag(np.logspace(0, -4, n)) @ W.T
    b3 = rng.standard_normal(n)
    x3 = np.linalg.solve(A3, b3)          # the producer's (honest) solve of the data
    e_in = 1e-6
    prog_A3 = V.f64_value(A3, bound=V.Bound("abs", derivation="certified", norm="max", gran="element",
                                            eps=[e_in] * (n * n)))
    prog_b3 = V.f64_value(b3)
    claim3 = V.Bound("abs", sense="forward", derivation="certified", eps=[1e-6])
    _, honest3 = run_plugin(h, x3, claim3, [prog_A3, prog_b3])
    _, laund3 = run_plugin(h, x3, claim3, [V.f64_value(A3), prog_b3])   # same data, bound dropped
    # One admissible reference within the program's statement, in exact rationals:
    # A* = A3 + dA with dA = -e_in * s z^T (|dA_ij| = e_in exactly), s the sign
    # pattern of the largest row of A3^-1 and z = sign(x3). Exact error of x3 against it.
    from fractions import Fraction
    Ainv = np.linalg.inv(A3)
    i_star = int(np.argmax(np.sum(np.abs(Ainv), axis=1)))
    s_ = np.sign(Ainv[i_star])
    z = np.sign(x3)
    E = Fraction(e_in)
    worst = Fraction(0)
    for sign in (1, -1):
        Astar = [[Fraction(float(A3[i, j])) - sign * E * int(s_[i]) * int(z[j]) for j in range(n)] for i in range(n)]
        xs_ref = C.exact_solve_frac(Astar, C.frac_vec(b3))
        worst = max(worst, max(abs(Fraction(float(x3[i])) - xs_ref[i]) for i in range(n)))
    report["S3_input_bound_laundering"] = {
        "program_A_bound": f"abs, max, element, {e_in} per entry, certified",
        "honest_eps_A_used": f"n * {e_in} (adapter's conversion of the program's bound)",
        "honest": {"verdict": honest3.verdict, "kind": honest3.established.bound.kind,
                   "established_eps": float(honest3.established.bound.eps[0])
                   if honest3.established.bound.eps is not None else None},
        "laundered": {"verdict": laund3.verdict, "established_eps": float(laund3.established.bound.eps[0]),
                      "derivation": laund3.established.bound.derivation},
        "claim_eps": 1e-6,
        "exact_error_against_one_admissible_reference": float(worst),
        "laundered_bound_false_for_that_reference": float(worst) > float(laund3.established.bound.eps[0]),
        "laundered_contract": to_contract(laund3, x3, 1e-6) if laund3.verdict == "pass" else None,
    }

    # S4: derivation laundering. Input A carries a CLAIMED abs bound (here a false one:
    # the real distance to the reference is not known to be <= 1e-12).
    A4 = V.f64_value(A, bound=V.Bound("abs", derivation="claimed", norm="max", gran="tensor", eps=[1e-12]))
    _, res4 = run_plugin(h, xs_float, V.Bound("abs", sense="forward", derivation="certified", eps=[1e-6]),
                         [A4, prog_inputs[1]])
    report["S4_derivation_laundering"] = {
        "input_A_bound_derivation": "claimed",
        "output_derivation": res4.established.bound.derivation,
        "verdict": res4.verdict,
        "rule_4_1_expects": "claimed (minimum over the inputs' effective derivations)",
    }
    print(json.dumps(report, indent=1, default=str))


if __name__ == "__main__":
    main()
