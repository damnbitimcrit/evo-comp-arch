"""Mutation check for the eca.spec.uncertainty reference (triage row RM-11).

Each mutant weakens, reorders or drops one part of a rule in reference.py.
The script applies each to a temporary copy of this directory, runs the test
suite there, and reports which mutants survive. A surviving mutant is a rule
part that no test makes matter. Nothing in the repository is modified.

Mutants M01-M21 are the adversarial math review's list (scratch mutate.py),
adapted to draft.3's code. M22-M63 cover the rules part 1 of draft.3 adds or
changes, M64-M112 the semantic rules of part 2 (RC-4 to RC-23), M113-M115
derived independence in Definition 4.3 (owner decision D-ref-impl-01), and M116
the cap on seeded bounds (Rule 3.1). M117-M138 are the further mutants X01-X26
of the adversarial math review of draft.3 (2026-12-02; X09, X10, X11 and X14
repeat M50, M51, M104 and M38 and are left out), and M139-M166 cover the rules
changed in answer to that review and to the consistency review of the same date.

--soundness-only deselects the tests that pin bits (conformance vectors and
the second BA64 implementation). Mutants that only reorder a sound formula
(EXPECTED_SOUND below) then survive by design: they change bits, not
soundness, and only the bit-pinning tests can catch them. Every other mutant
must still die.

Run:  python3 architecture/spec/uncertainty/mutate.py [--jobs N] [--soundness-only] [NAME ...]
Exit status: 0 if every mutant is killed (or, with --soundness-only, every
mutant outside EXPECTED_SOUND), 1 otherwise.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ["reference.py", "test_reference.py", "erfc_table.py", "uncertainty_vectors.py", "vectors.json"]

# (id, name, triage row or spec rule, old text, new text). Each old text must
# occur exactly once in reference.py.
MUTANTS = [
    # --- the review's 21 mutants (RM-11) ---
    ("M01", "local_add_zero", "6.2", "    if subnormals == \"gradual\":\n        return lam\n",
     "    if subnormals == \"gradual\":\n        return 0.0\n"),
    ("M02", "local_mul_no_eta", "6.2", "    return add_up(mul_up(const_up(fmt.u), abs(y_hat)), _eta_mode(fmt, subnormals))",
     "    return mul_up(const_up(fmt.u), abs(y_hat))"),
    ("M03", "local_mul_zero", "6.2", "    return add_up(mul_up(const_up(fmt.u), abs(y_hat)), _eta_mode(fmt, subnormals))",
     "    return 0.0"),
    ("M04", "local_matvec_zero", "6.2", "        out.append(add_up(mul_up(g, s), tail))", "        out.append(0.0)"),
    ("M05", "local_matvec_no_tail", "6.2", "        out.append(add_up(mul_up(g, s), tail))",
     "        out.append(mul_up(g, s))"),
    ("M06", "gamma_half", "6.2", "    nu = mul_up(float(n), u)", "    nu = mul_up(float(n), u / 2)"),
    ("M07", "r_mul_no_ab", "R-MUL", "    return add_up(s, mul_up(alpha, beta))", "    return s"),
    ("M08", "r_mul_half_cross", "R-MUL",
     "    s = add_up(lam, mul_up(abs(a_hat), beta))\n    s = add_up(s, mul_up(abs(b_hat), alpha))",
     "    s = add_up(lam, 0.5 * mul_up(abs(a_hat), beta))\n    s = add_up(s, 0.5 * mul_up(abs(b_hat), alpha))"),
    ("M09", "r_matvec_no_EAbeta", "R-MATVEC",
     "    return [add_up(add_up(add_up(Lam[i], t1[i]), t2[i]), t3[i]) for i in range(len(A_hat))]",
     "    return [add_up(add_up(Lam[i], t1[i]), t2[i]) for i in range(len(A_hat))]"),
    ("M10", "r_matvec_half_Abeta", "R-MATVEC", "t1, t2, t3 = matvec_up(absA, beta),",
     "t1, t2, t3 = matvec_up(absA, [0.5 * b for b in beta]),"),
    ("M11", "resid_no_gamma", "6.3 residual",
     "    return add_up(add_up(norm_up(r_hat, \"max\"), mul_up(g, norm_up(mags, \"max\"))), tail)",
     "    return add_up(norm_up(r_hat, \"max\"), tail)"),
    ("M12", "resid_only_rhat", "6.3 residual",
     "    return add_up(add_up(norm_up(r_hat, \"max\"), mul_up(g, norm_up(mags, \"max\"))), tail)",
     "    return norm_up(r_hat, \"max\")"),
    ("M13", "inv_ignore_theta", "6.3 inverse", "    return div_up(mat_inf_up(R), den)", "    return mat_inf_up(R)"),
    ("M14", "inv_half", "6.3 inverse", "    return div_up(mat_inf_up(R), den)",
     "    return 0.5 * div_up(mat_inf_up(R), den)"),
    ("M15", "fwd_no_denominator", "Thm 6.1", "    k = div_up(inv_norm_up, den)", "    k = inv_norm_up"),
    ("M16", "fwd_no_epsA_x", "Thm 6.1",
     "    s = add_up(add_up(r_norm_up, eps_b), mul_up(eps_A, norm_up(x_hat, \"max\")))",
     "    s = add_up(r_norm_up, eps_b)"),
    ("M17", "fwd_no_eps", "Thm 6.1",
     "    s = add_up(add_up(r_norm_up, eps_b), mul_up(eps_A, norm_up(x_hat, \"max\")))", "    s = r_norm_up"),
    ("M18", "fwd_tenth", "Thm 6.1", "    return mul_up(k, s)", "    return 0.1 * mul_up(k, s)"),
    ("M19", "fwd_1e-3", "Thm 6.1", "    return mul_up(k, s)", "    return 1e-3 * mul_up(k, s)"),
    ("M20", "bwd_halved", "Thm 6.2",
     "    den = add_down(mul_down(mat_inf_down(A_hat), norm_down(x_hat, \"max\")), norm_down(b_hat, \"max\"))",
     "    den = 2 * add_up(mul_up(mat_inf_up(A_hat), norm_up(x_hat, \"max\")), norm_up(b_hat, \"max\"))"),
    ("M21", "add_up_no_nextup", "Rule 7.1", "def add_up(a: float, b: float) -> float:\n    return up(a + b)",
     "def add_up(a: float, b: float) -> float:\n    return (a + b)"),
    # --- draft.3: NaN and zero-times-infinity (RM-14) ---
    ("M22", "nan_upper_stays_nan", "RM-14", "    if x != x or x == INF:\n        return INF",
     "    if x == INF:\n        return INF"),
    ("M23", "zero_times_inf_nan", "RM-14", "    if (a == 0.0 and math.isinf(b)) or (b == 0.0 and math.isinf(a)):",
     "    if False:"),
    ("M24", "nan_lower_silent", "RM-14",
     "        raise Inapplicable(\"NaN in a lower-bound computation\")\n    if x == -INF:",
     "        return x\n    if x == -INF:"),
    # --- canonical evaluation order (RM-7) ---
    ("M25", "sum_reversed", "RM-7", "    s = None\n    for x in xs:\n        s = x if s is None else add_up(s, x)",
     "    s = None\n    for x in reversed(list(xs)):\n        s = x if s is None else add_up(s, x)"),
    ("M26", "sum_first_term_rounded", "RM-7", "        s = x if s is None else add_up(s, x)",
     "        s = up(x) if s is None else add_up(s, x)"),
    ("M27", "r_mul_draft2_association", "RM-7",
     "    s = add_up(lam, mul_up(abs(a_hat), beta))\n    s = add_up(s, mul_up(abs(b_hat), alpha))",
     "    s = add_up(lam, add_up(mul_up(abs(a_hat), beta), mul_up(abs(b_hat), alpha)))"),
    ("M28", "r_matvec_interleaved", "RM-7",
     "    return [add_up(add_up(add_up(Lam[i], t1[i]), t2[i]), t3[i]) for i in range(len(A_hat))]",
     "    out = []\n    for i, row in enumerate(A_hat):\n        s = Lam[i]\n"
     "        for j, a in enumerate(row):\n            s = add_up(s, mul_up(abs(a), beta[j]))\n"
     "            s = add_up(s, mul_up(EA[i][j], abs(x_hat[j])))\n            s = add_up(s, mul_up(EA[i][j], beta[j]))\n"
     "        out.append(s)\n    return out"),
    ("M29", "residual_sequential", "RM-7",
     "    return [b_hat[i] - sum_rn([a * xj for a, xj in zip(row, x_hat)]) for i, row in enumerate(A_hat)]",
     "    return [sum_rn([b_hat[i]] + [-(a * xj) for a, xj in zip(row, x_hat)]) for i, row in enumerate(A_hat)]"),
    ("M30", "residual_fma", "RM-7",
     "    return [b_hat[i] - sum_rn([a * xj for a, xj in zip(row, x_hat)]) for i, row in enumerate(A_hat)]",
     "    out = []\n    for i, row in enumerate(A_hat):\n        acc = b_hat[i]\n"
     "        for a, xj in zip(row, x_hat):\n            acc = math.fma(-a, xj, acc)\n        out.append(acc)\n    return out"),
    ("M31", "local_matvec_scalar_first", "RM-7",
     "        s = sum_up([mul_up(abs(a), abs(xj)) for a, xj in zip(row, x)])\n        out.append(add_up(mul_up(g, s), tail))",
     "        s = sum_up([mul_up(mul_up(g, abs(a)), abs(xj)) for a, xj in zip(row, x)])\n        out.append(add_up(s, tail))"),
    ("M32", "theta_interleaved", "RM-7",
     "            s_hi = sum_up([mul_up(R[i][k], A_hat[k][j]) for k in range(n)])\n"
     "            s_lo = sum_down([mul_down(R[i][k], A_hat[k][j]) for k in range(n)])\n"
     "            lo, hi = sub_down(d, s_hi), sub_up(d, s_lo)",
     "            lo = hi = d\n            for k in range(n):\n                p = R[i][k] * A_hat[k][j]\n"
     "                lo, hi = down(lo - up(p)), up(hi - down(p))"),
    ("M33", "gamma_no_denominator", "RM-7", "    return div_up(nu, den)", "    return nu"),
    # --- section 5 restrictions (RM-3), conversions, constants (RM-10, RM-13) ---
    ("M34", "c4a_allows_rel", "RM-3", "    if kind not in (\"exact\", \"abs\", \"prob.abs\"):",
     "    if kind not in (\"exact\", \"abs\", \"prob.abs\", \"rel\", \"prob.rel\"):"),
    ("M35", "c4b_allows_each", "RM-3",
     "        if scope != \"joint\":\n            raise Inapplicable(\"C4b needs scope joint: apply C7b first\")",
     "        if False:\n            raise Inapplicable(\"C4b needs scope joint: apply C7b first\")"),
    ("M36", "c5a_no_denominator", "C5a", "    return div_up(mul_up(eps, vnorm_up), sub_down(1.0, eps))",
     "    return mul_up(eps, vnorm_up)"),
    ("M37", "c7b_no_G", "C7b", "    return mul_up(float(n_granules), delta)", "    return delta"),
    ("M38", "c9a_delta_half", "C9a", "div_up(1.0, mul_down(k, k))", "div_up(0.5, mul_down(k, k))"),
    ("M39", "c9b_no_rounding_lambda", "RM-13", "    eps = add_up(add_up(mu, mul_up(float(k), sigma)), lam_round)",
     "    eps = add_up(mu, mul_up(float(k), sigma))"),
    ("M40", "erfc_entry_one_ulp_low", "RM-10", "    3: float.fromhex(\"0x1.61de1f985b5d7p-9\"),",
     "    3: float.fromhex(\"0x1.61de1f985b5d6p-9\"),"),
    ("M41", "sqrt_down_no_nextdown", "RM-10", "    return down(math.sqrt(max(a, 0.0)))",
     "    return math.sqrt(max(a, 0.0))"),
    ("M42", "l2_lower_uses_sqrt_up", "RM-10",
     "        return sqrt_down(sum_down([mul_down(abs(x), abs(x)) for x in v]))",
     "        return sqrt_up(sum_down([mul_down(abs(x), abs(x)) for x in v]))"),
    ("M43", "mat_inf_down_rounds_up", "RM-12",
     "    return max((sum_down([abs(a) for a in row]) for row in M), default=0.0)",
     "    return max((sum_up([abs(a) for a in row]) for row in M), default=0.0)"),
    # --- Rule 6.3, R-PROB, R-PROB-IND (RM-2, RM-11) ---
    ("M44", "rule63_keeps_max_delta", "RM-2", "        return mins, add_up(delta1, delta2)",
     "        return mins, max(delta1, delta2)"),
    ("M45", "rule63_allows_each", "RM-2",
     "        if scope != \"joint\":\n            raise Inapplicable(\"Rule 6.3 on prob needs scope joint: apply C7b first\")",
     "        if False:\n            raise Inapplicable(\"Rule 6.3 on prob needs scope joint: apply C7b first\")"),
    ("M46", "r_prob_max_delta", "R-PROB", "    return sum_up(list(deltas))", "    return max(deltas)"),
    ("M47", "r_prob_ind_wrong_direction", "R-PROB-IND", "        f = sub_down(1.0, d)", "        f = sub_up(1.0, d)"),
    # --- R-MOMENTS (RM-4, RM-16) ---
    ("M48", "moments_corr_independent", "RM-4", "\"corr\": \"any\"", "\"corr\": \"independent\""),
    ("M49", "moments_rss_by_default", "RM-4",
     "        s = sum_up([mul_up(abs(cj), sj) for cj, sj in zip(c, sigma)])",
     "        s = sqrt_up(sum_up([mul_up(mul_up(abs(cj), sj), mul_up(abs(cj), sj)) for cj, sj in zip(c, sigma)]))"),
    ("M50", "moments_local_not_in_sd", "RM-4", "        sigma_y = add_up(s, L)", "        sigma_y = s"),
    ("M51", "moments_local_not_in_mean", "RM-16",
     "    mu_y = add_up(sum_up([mul_up(abs(cj), m) for cj, m in zip(c, mu)]), L)",
     "    mu_y = sum_up([mul_up(abs(cj), m) for cj, m in zip(c, mu)])"),
    # --- subnormal modes (RM-5) ---
    ("M52", "daz_not_modelled", "RM-5", "    if is_subnormal(x_hat, fmt):", "    if False:"),
    ("M53", "ftz_uses_gradual_eta", "RM-5", "        return const_up(fmt.tiny)", "        return const_up(fmt.eta)"),
    ("M54", "ftz_add_no_tiny", "RM-5", "    return add_up(lam, _eta_mode(fmt, subnormals))", "    return lam"),
    ("M55", "matvec_tail_n_minus_1", "6.2",
     "    tail = mul_up(mul_up(float(n), _eta_mode(fmt, subnormals)), add_up(1.0, g))",
     "    tail = mul_up(mul_up(float(n - 1), _eta_mode(fmt, subnormals)), add_up(1.0, g))"),
    ("M56", "probes_drop_ftz", "RM-5",
     "    (\"no FTZ: subnormal product\", \"*\", \"0x1p-1022\", \"0x1p-1\", \"0x1p-1023\"),\n"
     "    (\"no FTZ: subnormal difference\", \"-\", \"0x1.8p-1022\", \"0x1p-1022\", \"0x1p-1023\"),\n", ""),
    ("M57", "probes_drop_daz", "RM-5",
     "    (\"no DAZ: subnormal factor\", \"*\", \"0x1p-1074\", \"0x1p+1000\", \"0x1p-74\"),\n"
     "    (\"no DAZ: subnormal addends\", \"+\", \"0x1.8p-1023\", \"0x1.8p-1023\", \"0x1.8p-1022\"),\n", ""),
    # --- R-CONVERT (RM-8, RM-9) ---
    ("M58", "convert_no_saturation_check", "RM-8",
     "    if not math.isfinite(y_hat) or not abs(x_hat) < const_down(fmt.overflow_threshold):",
     "    if not math.isfinite(y_hat):"),
    ("M59", "convert_no_eta", "R-CONVERT",
     "    return add_up(mul_up(u_t, abs(y_hat)), _eta_mode(fmt, subnormals))",
     "    return mul_up(u_t, abs(y_hat))"),
    ("M60", "quantizer_float_no_u", "RM-9",
     "        lam = add_up(add_up(lam, mul_up(U64, abs(x_hat))), mul_up(s, ETA64_UP))",
     "        lam = add_up(lam, mul_up(s, ETA64_UP))"),
    # --- R-SELECT, Definition 8.5 (RM-1) ---
    ("M61", "select_per_attempt_delta", "RM-1", "    return sum_up(list(deltas_launched))",
     "    return max(deltas_launched, default=0.0)"),
    ("M62", "evidence_ignores_fault", "RM-1",
     "    return satisfies_le(add_up(add_up(delta_acc, delta_fault), delta_defect), sub_down(1.0, rho))",
     "    return satisfies_le(add_up(delta_acc, delta_defect), sub_down(1.0, rho))"),
    ("M63", "select_charges_deterministic", "RM-1", "        if committed_charge == 0.0:\n            return 0.0\n", ""),
    # --- part 2: defect allowance and outcomes (RC-18, D-formal-31) ---
    ("M64", "evidence_ignores_defect", "RC-18",
     "    return satisfies_le(add_up(add_up(delta_acc, delta_fault), delta_defect), sub_down(1.0, rho))",
     "    return satisfies_le(add_up(delta_acc, delta_fault), sub_down(1.0, rho))"),
    ("M65", "defect_needs_no_justification", "D-formal-31", "        if not justification:\n            raise",
     "        if False:\n            raise"),
    ("M66", "defect_defaults_to_zero", "D-formal-31", "    if not allowances:\n        raise", "    if False:\n        raise"),
    ("M67", "waiver_gives_met", "D-formal-31", "            return \"WAIVED\"", "            return \"REQUIREMENT_MET\""),
    # --- effective derivation (RC-10) ---
    ("M68", "eff_ignores_cap", "RC-10",
     "    base = derivation_min(stated, cap if registered else \"claimed\", *provenance_caps)",
     "    base = derivation_min(stated, *provenance_caps)"),
    ("M69", "eff_unregistered_uses_cap", "RC-10", "cap if registered else \"claimed\"", "cap"),
    ("M70", "eff_same_lineage", "RC-10", "a.lineage != producer_lineage and not a.self_check", "not a.self_check"),
    ("M71", "eff_self_check", "RC-10", "a.lineage != producer_lineage and not a.self_check",
     "a.lineage != producer_lineage"),
    ("M72", "eff_unauthenticated", "RC-10", "and a.authenticated and a.tag == value_tag", "and a.tag == value_tag"),
    ("M73", "eff_moved_attestation", "RC-10", "and a.authenticated and a.tag == value_tag", "and a.authenticated"),
    ("M74", "eff_ignores_refutation", "RC-10", "    if any(a.verdict != \"pass\" for a in valid):\n        return None",
     "    if False:\n        return None"),
    # --- value states, trit5c, U-1, Rule 1.4 (RC-4, RC-11, RC-21) ---
    ("M75", "state_absent_before_invalid", "RC-4", "    for st in (INVALID, ABSENT, WITHHELD):",
     "    for st in (ABSENT, INVALID, WITHHELD):"),
    ("M76", "state_withheld_before_absent", "RC-4", "    for st in (INVALID, ABSENT, WITHHELD):",
     "    for st in (INVALID, WITHHELD, ABSENT):"),
    ("M77", "matvec_state_ignores_x", "RC-4", "    return [strict_state(list(row) + [xs]) for row in A_states]",
     "    return [strict_state(list(row)) for row in A_states]"),
    ("M78", "choose_condition_not_strict", "RC-4", "    if cond != PRESENT:\n        return cond\n", ""),
    ("M79", "trit5c_undeclared_accepted", "D-formal-32", "    if not declares_control_codes:\n        raise",
     "    if False:\n        raise"),
    ("M80", "trit5c_243_is_data", "RC-4", "TRIT5C_STATES = {243: WITHHELD,", "TRIT5C_STATES = {243: PRESENT,"),
    ("M81", "trit5c_unmet_sent_as_data", "RC-4", "        return \"data\" if bound_meets(bound, declared) else 243",
     "        return \"data\""),
    ("M82", "restrict_allows_rel", "RC-4", "RESTRICTABLE = (\"exact\",", "RESTRICTABLE = (\"rel\", \"exact\","),
    ("M83", "unknown_kind_read_as_exact", "U-1", "    return kind if kind in understood else \"unknown\"",
     "    return kind if kind in understood else \"exact\""),
    ("M84", "unreadable_value_present", "D-formal-28", "    return PRESENT if representation_understood else INVALID",
     "    return PRESENT"),
    ("M85", "rule14_granule_kept", "RC-21", "        if b:\n            out[k] = INF", "        if False:\n            out[k] = INF"),
    ("M86", "rule14_exact_kept", "RC-21", "        return (\"unknown\", None) if any(bad) else (\"exact\", None)",
     "        return (\"exact\", None)"),
    # --- located values, seeds (RC-5, RC-7(a)) ---
    ("M87", "located_digest_unchecked", "RC-5", "    if digest_fn(data) != loc.digest:\n        return INVALID, None",
     "    if False:\n        return INVALID, None"),
    ("M88", "seed_committed_after_run_kept", "RC-7(a)", "    if commitment is None or not committed_before_run:",
     "    if commitment is None:"),
    ("M89", "seed_mismatch_kept", "RC-7(a)", "    elif seed_commitment(seed) != commitment:\n        return \"claimed\"",
     "    elif False:\n        return \"claimed\""),
    # --- independence licence (RC-11, D-formal-29) ---
    ("M90", "licence_without_model", "D-formal-29", "    if model is None or not model.name:", "    if model is None:"),
    ("M91", "licence_allows_overlap", "D-formal-29", "        if seen & s:\n            raise", "        if False:\n            raise"),
    ("M92", "licence_allows_any", "D-formal-29",
     "        if s == ANY:\n            raise Inapplicable(\"a noise-source set is ANY\")",
     "        if s == ANY:\n            continue"),
    ("M93", "licence_measured_without_evidence", "D-formal-29", "    if model.derivation == \"measured\" and model.evidence:",
     "    if model.derivation == \"measured\":"),
    ("M94", "licence_ignores_model_derivation", "D-formal-29", "    return derivation_min(model.derivation, \"modelled\")",
     "    return \"modelled\""),
    ("M95", "moments_cross_value_unlicensed", "D-formal-29",
     "    if uncorrelated == \"disjoint-src\" and licence is None:\n        raise", "    if False:\n        raise"),
    ("M96", "src_union_ignores_cap", "RC-11", "    return ANY if len(u) > cap else u", "    return u"),
    # --- abs.interval (RC-11) ---
    ("M97", "iv_add_lower_rounded_up", "RC-11", "    lo = down_end(down_end(l_lo + a_lo) + b_lo)",
     "    lo = up(up(l_lo + a_lo) + b_lo)"),
    ("M98", "iv_two_corners", "RC-11", "    for p, q in ((p_lo, q_lo), (p_lo, q_hi), (p_hi, q_lo), (p_hi, q_hi)):",
     "    for p, q in ((p_lo, q_lo), (p_hi, q_hi)):"),
    ("M99", "iv_no_pq_upper", "RC-11", " + up(_rn_mul_signed(p, q))))", "))"),
    ("M100", "iv_mul_no_local", "RC-11", "    return down_end(l_lo + rlo), up(l_hi + rhi)", "    return rlo, rhi"),
    ("M101", "iv_matvec_no_local", "RC-11", "        rl, rh = [L_lo[i]], [L_hi[i]]", "        rl, rh = [0.0], [0.0]"),
    ("M102", "iv_convert_no_offset", "RC-11",
     "    return down_end(a_lo + down_end(x_hat - y_hat)), up(a_hi + up(x_hat - y_hat))", "    return a_lo, a_hi"),
    ("M103", "interval_to_abs_hi_only", "RC-11", "    return max(abs(lo), abs(hi))", "    return abs(hi)"),
    ("M104", "interval_moments_quarter", "RC-11", "mul_up(0.5, sub_up(hi, lo))", "mul_up(0.25, sub_up(hi, lo))"),
    ("M105", "interval_conjunction_no_check", "RC-11", "    if lo > hi:\n        raise Inconsistent",
     "    if False:\n        raise Inconsistent"),
    ("M106", "down_end_nan_escapes", "RC-11", "    if x != x or x == -INF:\n        return -INF",
     "    if x == -INF:\n        return -INF"),
    # --- categorical values, decisions, samplers, stddev (RC-6, RC-11) ---
    ("M107", "cat_max_delta", "RC-6", "    return sum_up([*delta_inputs, delta_local])",
     "    return max([*delta_inputs, delta_local])"),
    ("M108", "threshold_margin_rn", "RC-6", "    if down(x_hat - alpha) >= t or up(x_hat + alpha) < t:",
     "    if (x_hat - alpha) >= t or up(x_hat + alpha) < t:"),
    ("M109", "threshold_upper_ignores_alpha", "RC-6", "    if down(x_hat - alpha) >= t or up(x_hat + alpha) < t:",
     "    if down(x_hat - alpha) >= t or x_hat < t:"),
    ("M110", "choose_no_condition_delta", "RC-6", "    return eps, add_up(add_up(delta_c, delta_a), delta_b)",
     "    return eps, add_up(delta_a, delta_b)"),
    ("M111", "tv_without_half", "RC-6", "for k in keys), Fraction(0)) / 2", "for k in keys), Fraction(0))"),
    ("M112", "stddev_read_as_sigma", "D-formal-29",
     "    if not procedure or not procedure.get(\"name\") or \"sigma_factor\" not in procedure or "
     "\"bias_bound\" not in procedure:\n        raise Inapplicable(",
     "    if not procedure:\n        return {\"mu\": 0.0, \"sigma\": value, \"derivation_cap\": None}\n    if False:\n"
     "        raise Inapplicable("),
    # --- derived independence in Definition 4.3 (D-ref-impl-01) ---
    ("M113", "eff_lineage_label_is_independence", "D-ref-impl-01",
     "            and set(fault_model) <= a.independent_against\n", ""),
    ("M114", "eff_fault_model_narrowed", "D-ref-impl-01", "set(fault_model) <= a.independent_against",
     "bool(set(fault_model) & a.independent_against)"),
    ("M115", "eff_without_fault_model", "D-ref-impl-01", "    if not fault_model:\n        return False\n", ""),
    # --- a seeded bound is never certified (RC-7(a), section 6.5, eca.spec.adaptive Definition 1.5) ---
    ("M116", "seeded_certified_kept", "RC-7(a)", "    if derivation == \"certified\":\n        return \"modelled\"\n", ""),
    # --- answer to the draft.3 reviews (2026-12-02): the math review's further mutants X01-X26 ---
    ("M117", "X01_select_delta_reversed", "R-SELECT order",
     "    return sum_up(list(deltas_launched))", "    return sum_up(list(reversed(deltas_launched)))"),
    ("M118", "X02_delta_defect_unsorted", "Def 8.5 order",
     "    names = sorted(allowances, key=lambda k: k.encode(\"utf-8\"))", "    names = list(allowances)"),
    ("M119", "X03_r_prob_delta_reversed", "R-PROB order",
     "    return sum_up(list(deltas))\n", "    return sum_up(list(reversed(deltas)))\n"),
    ("M120", "X04_c4b_l1_reversed", "C4b order",
     "        return sum_up(list(eps_elems))", "        return sum_up(list(reversed(eps_elems)))"),
    ("M121", "X05_norm_l2_reversed", "norm order",
     "        return sqrt_up(sum_up([mul_up(abs(x), abs(x)) for x in v]))",
     "        return sqrt_up(sum_up([mul_up(abs(x), abs(x)) for x in reversed(v)]))"),
    ("M122", "X06_fro_column_major", "Frobenius order",
     "    return norm_up([a for row in M for a in row], \"l2\")",
     "    return norm_up([M[i][j] for j in range(len(M[0])) for i in range(len(M))] if M else [], \"l2\")"),
    ("M123", "X07_evidence_rhs_rounded_up", "Def 8.5 direction",
     "    return satisfies_le(add_up(add_up(delta_acc, delta_fault), delta_defect), sub_down(1.0, rho))",
     "    return satisfies_le(add_up(add_up(delta_acc, delta_fault), delta_defect), sub_up(1.0, rho))"),
    ("M124", "X08_residual_gamma_n", "6.3 residual", "    g = gamma_up(n + 1)\n", "    g = gamma_up(n)\n"),
    ("M125", "X12_c11d_mu_mean_of_ends", "C11d",
     "    return interval_to_abs(lo, hi), mul_up(0.5, sub_up(hi, lo))",
     "    return mul_up(0.5, add_up(abs(lo), abs(hi))), mul_up(0.5, sub_up(hi, lo))"),
    ("M126", "X13_c5b_no_minus_eps", "C5b",
     "    return div_up(eps, sub_down(vnorm_down, eps))", "    return div_up(eps, vnorm_down)"),
    ("M127", "X15_theta_hi_only", "6.3 inverse",
     "            mags.append(max(abs(lo), abs(hi)))", "            mags.append(abs(hi))"),
    ("M128", "X16_iv_convert_rn_local", "R-CONVERT.I direction",
     "    return down_end(a_lo + down_end(x_hat - y_hat)), up(a_hi + up(x_hat - y_hat))",
     "    return down_end(a_lo + (x_hat - y_hat)), up(a_hi + (x_hat - y_hat))"),
    ("M129", "X17_c11d_sigma_down", "C11d direction",
     "    return interval_to_abs(lo, hi), mul_up(0.5, sub_up(hi, lo))",
     "    return interval_to_abs(lo, hi), mul_up(0.5, sub_down(hi, lo))"),
    ("M130", "X18_c4b_l2_sqrt_down", "C4b direction",
     "        return sqrt_up(sum_up([mul_up(e, e) for e in eps_elems]))",
     "        return sqrt_down(sum_up([mul_up(e, e) for e in eps_elems]))"),
    ("M131", "X19_induced_inf_max_n_minus_1", "R-MATVEC normwise",
     "        return mul_up(float(n), eps)", "        return mul_up(float(max(n - 1, 1)), eps)"),
    ("M132", "X20_norm2_uses_inf_matrix_norm", "R-MATVEC normwise 2",
     "    s = add_up(norm_up(Lam, \"l2\"), mul_up(mat_fro_up(A_hat), beta))",
     "    s = add_up(norm_up(Lam, \"l2\"), mul_up(mat_inf_up(A_hat), beta))"),
    ("M133", "X21_norm2_x_max_norm", "R-MATVEC normwise 2",
     "    return add_up(s, mul_up(eps_A_fro, add_up(norm_up(x_hat, \"l2\"), beta)))",
     "    return add_up(s, mul_up(eps_A_fro, add_up(norm_up(x_hat, \"max\"), beta)))"),
    ("M134", "X22_local_matvec_gamma_n_minus_1", "6.2",
     "    g = gamma_up(n, const_up(fmt.u))", "    g = gamma_up(max(n - 1, 1), const_up(fmt.u))"),
    ("M135", "X23_three_corners", "R-MUL.I",
     "    for p, q in ((p_lo, q_lo), (p_lo, q_hi), (p_hi, q_lo), (p_hi, q_hi)):",
     "    for p, q in ((p_lo, q_lo), (p_lo, q_hi), (p_hi, q_hi)):"),
    ("M136", "X24_tv_quarter", "TV", "for k in keys), Fraction(0)) / 2", "for k in keys), Fraction(0)) / 4"),
    ("M137", "X25_select_delta_last_only", "R-SELECT",
     "    return sum_up(list(deltas_launched))", "    return deltas_launched[-1] if deltas_launched else 0.0"),
    ("M138", "X26_sum_rn_reversed", "Rule 7.1 item 4",
     "    for x in xs:\n        s = x if s is None else s + x\n",
     "    for x in reversed(list(xs)):\n        s = x if s is None else s + x\n"),
    # --- answer to the draft.3 reviews: the new and changed rules ---
    ("M139", "select_exempt_any_derivation", "R-SELECT item 4",
     "        if committed_eff != \"certified\" and len(deltas_launched) > 1:\n            raise",
     "        if False:\n            raise"),
    ("M140", "select_exempt_with_per_use_charge", "Def 8.5 per-use",
     "        if committed_charge == 0.0:\n", "        if True:\n"),
    ("M141", "prob_charge_stated_delta", "R-SELECT delta_i", "        return c7b(delta, n_granules)", "        return delta"),
    ("M142", "attempt_charge_no_per_use", "Def 8.5 per-use",
     "    return sum_up([delta_bound, *per_use])", "    return delta_bound"),
    ("M143", "defect_form_defaults_design", "Def 8.5 forms",
     "        if len(entry) != 3:\n            raise", "        if len(entry) == 2:\n            entry = (*entry, \"design\")\n        if False:\n            raise"),
    ("M144", "defect_per_use_counted_once", "Def 8.5 forms",
     "    return sum_up([allowances[k][0] for k in names if allowances[k][2] == \"design\"])",
     "    return sum_up([allowances[k][0] for k in names])"),
    ("M145", "evidence_ignores_completeness", "Def 8.5 complete",
     "    if any(s != PRESENT for s in states):\n        return False\n", ""),
    ("M146", "outcome_ignores_completeness", "Def 8.5 complete",
     "    if any(s != PRESENT for s in states):\n        return \"UNMET\"\n", ""),
    ("M147", "evidence_ignores_accuracy_bullet", "Def 8.5",
     "    if len(eps_implied) != len(eps_required) or not all(", "    if False and not all("),
    ("M148", "lineages_not_transitive", "Def 8.5 lineages", "        stack.extend(inputs)\n", ""),
    ("M149", "src_ignores_own_sources", "Rule 6.4", "    u = frozenset(own).union(*sets)", "    u = frozenset().union(*sets)"),
    ("M150", "src_missing_own_not_any", "Rule 6.4", "    if own is None or own == ANY or any(", "    if own == ANY or any("),
    ("M151", "prob_ind_local_set_unchecked", "Rule 6.4", "    if len(src_sets) != len(deltas):\n        raise",
     "    if False:\n        raise"),
    ("M152", "convert_ftz_gradual_eta", "R-CONVERT mode",
     "    return add_up(mul_up(u_t, abs(y_hat)), _eta_mode(fmt, subnormals))",
     "    return add_up(mul_up(u_t, abs(y_hat)), const_up(fmt.eta))"),
    ("M153", "eff_ignores_evidence_cap", "Def 4.3 d_i",
     "derivation_min(a.derivation, a.evidence_cap) for a in valid", "a.derivation for a in valid"),
    ("M154", "eff_ignores_provenance_caps", "Def 4.3 Rule 3.1",
     "    base = derivation_min(stated, cap if registered else \"claimed\", *provenance_caps)",
     "    base = derivation_min(stated, cap if registered else \"claimed\")"),
    ("M155", "refuted_not_invalid", "Def 3.2", "    return INVALID if any(a.verdict == \"refuted\" for a in valid) else PRESENT",
     "    return PRESENT"),
    ("M156", "refuted_unvalidated", "Def 3.2",
     "    return INVALID if any(a.verdict == \"refuted\" for a in valid) else PRESENT",
     "    return INVALID if any(a.verdict == \"refuted\" for a in attestations) else PRESENT"),
    ("M157", "restrict_moments_always", "Rule 3.4",
     "    if kind in RESTRICTABLE_FIXED_PRESENCE and not presence_depends_on_outcome:",
     "    if kind in RESTRICTABLE_FIXED_PRESENCE:"),
    ("M158", "trit5c_246_no_state", "trit5c 246", "245: ABSENT, 246: ABSENT}", "245: ABSENT}"),
    ("M159", "meets_ignores_derivation", "trit5c T7",
     "    if DERIVATIONS.index(bound.get(\"derivation\") or \"claimed\") < DERIVATIONS.index(declared[\"derivation\"]):",
     "    if False:"),
    ("M160", "meets_each_without_c7b", "trit5c T7",
     "            delta = c7b(delta, len(bound[\"eps\"]))  # C7b", "            pass"),
    ("M161", "meets_unknown_meets", "trit5c T7", "    if bk == \"unknown\":\n        return False\n", ""),
    ("M162", "nonce_index_unchecked", "Rule 3.1 nonce",
     "                or seed_index < 1 or prf_seed(nonce, request_id, seed_index) != seed):",
     "                or seed_index < 1):"),
    ("M163", "granule_elements_reversed", "Def 2.1 order",
     "for idx in rowmajor(ranges)])", "for idx in reversed(rowmajor(ranges))])"),
    ("M164", "granules_axes_swapped", "Def 2.1",
     "            out = [p + [i] for p in out for i in rg]", "            out = [[i] + p for p in out for i in rg]"),
    ("M165", "matmul_state_ignores_B", "Rule 3.3",
     "    return [[strict_state(list(row) + list(col)) for col in cols] for row in A_states]",
     "    return [[strict_state(list(row)) for col in cols] for row in A_states]"),
    ("M166", "select_exempt_any_count", "R-SELECT item 4",
     "        if committed_eff != \"certified\" and len(deltas_launched) > 1:",
     "        if committed_eff != \"certified\" and len(deltas_launched) > 9:"),
]


BIT_PINNING = "not (conformance_vectors or two_ba64_implementations or canonical_order or order_is_pinned)"
# Pure reorderings of a sound formula: same soundness, different bits. M117-M122
# (X01-X06) reorder R-SELECT's, delta_defect's and R-PROB's sums, C4b's l1, the
# l2 norm and the Frobenius norm; M140 (X26) reverses r_hat's RN sum and M165
# the element order within a granule.
EXPECTED_SOUND = {"M25", "M26", "M27", "M28", "M29", "M30", "M31", "M32",
                  "M117", "M118", "M119", "M120", "M121", "M122", "M138", "M163"}
SELECT: list[str] = []


def run(test_dir: str) -> tuple[bool, str]:
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *SELECT, test_dir],
                       capture_output=True, text=True, cwd=test_dir)
    failed = re.findall(r"FAILED \S+::(\S+)", p.stdout)
    errors = re.findall(r"ERROR \S+", p.stdout)
    last = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else p.stderr.strip()[-200:]
    return p.returncode != 0, (failed[0] if failed else (errors[0] if errors else last))


def trial(src: str, mutant) -> tuple[str, bool, str]:
    mid, name, row, old, new = mutant
    with tempfile.TemporaryDirectory(prefix="mut_") as d:
        for f in FILES:
            shutil.copy(os.path.join(HERE, f), d)
        if old is not None:
            open(os.path.join(d, "reference.py"), "w").write(src.replace(old, new))
        killed, why = run(d)
    return mid, killed, why


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--soundness-only", action="store_true")
    ap.add_argument("names", nargs="*")
    args = ap.parse_args()
    if args.soundness_only:
        SELECT.extend(["-k", BIT_PINNING])
    src = open(os.path.join(HERE, "reference.py")).read()
    chosen = [m for m in MUTANTS if not args.names or m[0] in args.names or m[1] in args.names]
    for mid, name, _, old, _ in chosen:
        if src.count(old) != 1:
            print(f"{mid} {name}: target text occurs {src.count(old)} times, not once")
            return 2
    killed_base, why = trial(src, ("M00", "baseline", "", None, None))[1:]
    if killed_base:
        print("baseline (unmutated) suite fails:", why)
        return 2
    with ThreadPoolExecutor(max_workers=args.jobs) as ex:
        results = list(ex.map(lambda m: trial(src, m), chosen))
    by_id = {m[0]: m for m in chosen}
    survivors = []
    for mid, killed, why in results:
        _, name, row, _, _ = by_id[mid]
        print(f"{mid} {name:30s} {row:13s} {'killed' if killed else 'SURVIVED':8s} {why if killed else ''}")
        if not killed:
            survivors.append(mid)
    n = len(results)
    print(f"\n{n - len(survivors)} of {n} mutants killed; {len(survivors)} survived"
          + (f": {', '.join(survivors)}" if survivors else ""))
    if args.soundness_only:
        unexpected = [m for m in survivors if m not in EXPECTED_SOUND]
        print("soundness-only: unexpected survivors:", ", ".join(unexpected) or "none")
        return 1 if unexpected else 0
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
