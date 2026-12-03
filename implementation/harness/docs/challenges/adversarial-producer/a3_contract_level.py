"""A3. Attacks on the contracts themselves: (a) sense, (b) derivation, (d) selection, (e) lineage.

No verifier runs here except in C5. Every case evaluates formal's normative
eca.req 1.0.0-draft.1 predicate (`requirement/ref/satisfies.py`, ws/formal @
09f4922) or formal's references for eca.engine and eca.spec.uncertainty
(draft.3 working-tree text) on documents a producer can write.

  C1  derivation inflation: a producer's own `certified` (or `exact`) bound on a
      wrong value meets a requirement with min_derivation = certified; the
      predicate reads B.derivation as stated, while uncertainty Rule 4.4 says
      SAT-ACC MUST use eff(B), which here is `claimed`;
  C2  forged VERIFIED: the record decodes; it carries no signature, no
      method, no sense, no binding to the bound;
  C3  per-attempt delta: a two-point engine retried until its bound passes. The
      committed value's own delta meets rho; the outcome document has no member
      that can carry R-SELECT's accumulated delta;
  C4  modelled deterministic bounds: kind `abs` carries no delta, so R-SELECT
      and SAT-ACC step 7 charge 0 for any number of retries;
  C5  sense transplant: one DATA, two bounds (backward and forward): the DIGEST
      is identical, so anything keyed to it covers both;
  C6  lineage spoofing: independence is string inequality, in eca.engine's
      reference, in eca.verifier section 3, and in Definition 4.3's
      attestation_valid.

    cd /home/user/sq0/implementation/harness
    PYTHONPATH=. python3 -B docs/challenges/adversarial-producer/a3_contract_level.py
"""
from __future__ import annotations

import json
import os
import sys
from fractions import Fraction

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

import numpy as np  # noqa: E402

from sq0h.verifiers import linsolve as L  # noqa: E402

SEED = 20261202


def c1_derivation(F, A, b, x_bad):
    te = float(C.exact_forward_error_inf(A, b, x_bad))
    req = C.requirement(1e-10, min_derivation="certified", reliability=1 - 1e-12,
                        integrity={"level": "verified", "independent": True})
    out = C.outcome(integrity={"level": "verified", "independent": True, "k": 1})
    s_abs = C.value_stream(x_bad, C.fwd_bound(1e-12, "certified"))               # engine-output, no VERIFIED
    s_exact = C.value_stream(x_bad, C.fwd_bound(0.0, "certified", kind="exact"))
    tag = "t" * 8
    eff = F.UREF.effective_derivation("certified", "claimed", "producer-lineage", tag, attestations=())
    return {"true_error": te, "requirement": "abs 1e-10, min_derivation certified, rho 1-1e-12, integrity verified+independent",
            "abs_certified_self_declared": C.sat(req, out, s_abs),
            "exact_certified_self_declared": C.sat(req, out, s_exact),
            "prov_origin_read_by_predicate": False,
            "eff_B_by_uncertainty_reference": eff,
            "note": "satisfies() never sees attestations or the producer's descriptor; integrity comes from the outcome document"}


def c2_forged_verified(F, x_bad):
    s = C.value_stream(x_bad, C.fwd_bound(1e-12, "certified"),
                       verified={"verifier": L.VERIFIER_ID, "verdict": "pass"}, digest=True)
    v = C.decoded_value(s)
    return {"decodes": True, "verified_record": v["prov"].get("verified"),
            "fields_in_record": sorted(v["prov"].get("verified", {}).keys())}


def c3_per_attempt_delta(F):
    """Two-point engine (uncertainty section 8's own example): each attempt is
    accurate with a wide bound (prob 99/100) or wrong with a narrow one (1/100);
    delta = 0.01 is valid per attempt. Retry until the bound meets eps."""
    rho = Fraction(95, 100)
    eps_req = 1e-6
    req = C.requirement(eps_req, reliability=float(rho), kinds=["exact", "abs", "rel", "prob.abs", "prob.rel"])
    out = C.outcome(delta_fault=0.0, df_derivation="certified")
    committed = C.value_stream([1.0, 2.0], C.fwd_bound(1e-9, "modelled", kind="prob.abs", delta=0.01, scope="joint"))
    verdict = C.sat(req, out, committed)
    rows = []
    for K in (1, 5, 6, 10, 50):
        p_wrong = 1 - Fraction(99, 100) ** K
        rows.append({"max_attempts": K, "P_commit_wrong_exact": float(p_wrong),
                     "R_SELECT_delta_upper": K * 0.01, "satisfies_on_committed_value": verdict["met"]})
    bad = C.outcome()
    bad["evidence"]["delta_selection"] = {"hi": 0.5, "derivation": "certified"}
    folded = C.outcome(delta_fault=0.5, df_derivation="certified")
    return {"rho": float(rho), "per_K": rows,
            "outcome_with_a_selection_member": F.S.check_document(bad),
            "if_coordinator_folds_delta_into_delta_fault": C.sat(req, folded, committed)}


def c4_modelled_deterministic(F):
    req = C.requirement(1e-8, min_derivation="modelled", reliability=1 - 1e-12)
    out = C.outcome(delta_fault=0.0)
    s = C.value_stream([0.0, 0.0], C.fwd_bound(1e-11, "modelled"))
    return {"satisfies": C.sat(req, out, s),
            "delta_charged_by_SAT_ACC_step_3": 0.0,
            "note": "kind abs has no delta on the wire; R-SELECT item 1 and C-SELECT item 3 give delta' = 0 for any K"}


def c5_sense_transplant(F, rng):
    n = 6
    U, _ = np.linalg.qr(rng.standard_normal((n, n)))
    W, _ = np.linalg.qr(rng.standard_normal((n, n)))
    A = U @ np.diag(np.logspace(0, -12, n)) @ W.T
    b = A @ rng.standard_normal(n)
    xs = np.linalg.solve(A, b)
    x = xs + 1e-2 * W[:, -1]                  # far off along the near-null right singular vector
    bw = L.check(A, b, x, "residual-rigal-gaches", claim={"sense": "backward", "eps_A": 1e-13, "eps_b": 1e-13})
    te = float(C.exact_forward_error_inf(A, b, x))
    s_b = C.value_stream(x, C.bwd_bound(bw.eps_A, bw.eps_b, "certified"), digest=True,
                         verified={"verifier": L.VERIFIER_ID, "verdict": bw.verdict})
    s_f = C.value_stream(x, C.fwd_bound(bw.eps_A, "certified"), digest=True,
                         verified={"verifier": L.VERIFIER_ID, "verdict": bw.verdict})
    d_b, d_f = C.decoded_value(s_b)["digest"]["hex"], C.decoded_value(s_f)["digest"]["hex"]
    fwd_req = C.requirement(1e-12, min_derivation="certified")
    bwd_req = C.requirement(1e-12, sense="backward", min_derivation="certified")
    return {"backward_verdict": bw.verdict, "eps_A": bw.eps_A, "eps_b": bw.eps_b, "true_forward_error": te,
            "digest_equal": d_b == d_f,
            "backward_value_vs_forward_requirement": C.sat(fwd_req, C.outcome(), s_b),
            "backward_value_vs_backward_requirement": C.sat(bwd_req, C.outcome(), s_b),
            "transplanted_forward_value_vs_forward_requirement": C.sat(fwd_req, C.outcome(), s_f)}


def c6_lineage(F):
    ind = F.ED.independent
    tag = "t" * 8
    att = F.UREF.Attestation(lineage="sq0-harness-verifiers", verdict="pass", derivation="certified", tag=tag,
                             authenticated=True)
    return {
        "same_code_new_label": ind("sq0-harness-verifiers", "sq0-harness-verifiers-fork"),
        "trailing_space": ind("sq0-harness-verifiers", "sq0-harness-verifiers "),
        "case_change": ind("sq0-harness-verifiers", "SQ0-harness-verifiers"),
        "squatting_denies_independence": ind("sq0-harness-verifiers", "sq0-harness-verifiers"),
        "attestation_valid_against_spoofed_producer_lineage":
            F.UREF.attestation_valid(att, "sq0-harness-verifiers ", tag),
        "eff_B_raised_to": F.UREF.effective_derivation("certified", "claimed", "sq0-harness-verifiers ", tag, [att]),
    }


def main():
    F = C.formal()
    rng = np.random.default_rng(SEED)
    n = 6
    A = rng.standard_normal((n, n))
    b = rng.standard_normal(n)
    x_bad = np.linalg.solve(A, b) + 1.0
    rep = {"provenance": C.provenance(), "seed": SEED}
    rep["C1_derivation_inflation"] = c1_derivation(F, A, b, x_bad)
    rep["C2_forged_VERIFIED"] = c2_forged_verified(F, x_bad)
    rep["C3_per_attempt_delta"] = c3_per_attempt_delta(F)
    rep["C4_modelled_deterministic"] = c4_modelled_deterministic(F)
    rep["C5_sense_transplant"] = c5_sense_transplant(F, rng)
    rep["C6_lineage"] = c6_lineage(F)
    print(json.dumps(rep, indent=1, default=float))


if __name__ == "__main__":
    main()
