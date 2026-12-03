"""Review patch-policy-suite: reproducers for gaps in the patch-policy conformance suite.

Adversarial review of sq0h/gate1/patch_policy (oracle, cases, mutation check) and
tests/test_patch_policy_conformance.py against wp1's sq0_pp.h / patch_policy.c at
ws/wp1 fa33e47 (docs/reviews/patch-policy-suite.md). Every test here FAILS on
ws/exp-framework at 68caf44 with the patch_policy package as it stands (oracle.py,
cases.py, mutation.py unchanged since 4f5797a). Each failure is a gap in the SUITE
(or, for P1, in wp1's header text); none is a defect found in wp1's library.

Mutants are planted into a scratch copy of patch_policy.c under pytest's tmp_path (the
wp1 worktree is read only and never written). They are judged by the suite's own
reduced check, `mutation.quick_check`, in a child process, as README section 7 does.

S1 (M120 class; suite misses a false ACCEPT): deleting `return PP_REJECT(LEN_MISMATCH)`
   makes the library ACCEPT a 2-byte c.nop for a 4-byte store, given a header-valid row
   whose 4-byte replacement starts with 01 00. Half the trapping instruction is left in
   place. README section 7 calls M120 "characterisation" and section 5 G3 says the
   library stays conformant without the check; both are wrong. The full test file fails
   on M120 only through reason-reachability assertions; its oracle sees no departure.
   Expected after a fix: the reduced check kills M120 (status "killed").
S2 (M036 class): `fl = row[5]` in table validation drops the row check
   patch_len == fault_len, and the library then accepts a prefix of a longer row patch.
   The reduced check calls it "characterisation"; the full file's fuzz kills it only in
   2 of 100,000 draws, through an unrelated documented defect. Expected: killed.
S3 (M048): killed by the reduced check only through the oracle's narrow PATCH_CLASS
   reading (S5). With PATCH_CLASS read as the header's text, the reduced check no longer
   kills it, although it is a real departure (the S2 input kills it). Expected: killed
   under the header-text reading as well.
S4 (question 4, RULE_NONE): a table whose only row has rule_index 0xffff, request GOOD,
   verdict ACCEPT naming 0xffff. The header's accept conditions hold (the row matches;
   the patch equals the row's exactly) and the field comment is "matching rule, or
   SQ0_PP_RULE_NONE". The oracle reports "FALSE ACCEPT: header conditions not met".
   Expected: not reported as a FALSE ACCEPT (it may be reported as a rule_index reading).
S5 (oracle restates patch_policy.c): PATCH_CLASS is documented as "replacement does not
   decode as a no-op", a condition on the request's patch bytes alone. The oracle makes it
   true only when a matching row has an equal patch (the library's step 6 placement), so
   a header-conformant library that checks the replacement class first is "killed".
   Expected: PATCH_CLASS is a true reason for any complete non-no-op replacement, and the
   reordered library (ALT1) is not killed.
N1 (nit, oracle looser than the header): PATCH_LEN "patch bytes are not exactly one
   instruction of patch_len" is made true for patch_len 6 even when the 6 bytes are
   exactly one 48-bit instruction under the suite's own fixed reading (the ISA length
   rule). Expected: PATCH_LEN not among the true reasons there.
P1 (wp1 header text): sq0_pp.h says the hypervisor core and the host verifier "link the
   same patch_policy object", while hv-xvisor/build.sh copies patch_policy.c into the
   Xvisor tree (Xvisor compiles its own copy). README P1's reproducer (host and riscv64
   object hashes differ) cannot show this: objects for two ISAs always differ. Expected
   after wp1 changes the wording: the header no longer claims one object.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from sq0h.gate1.patch_policy import build, cases, mutation, oracle, rv
from sq0h.gate1.patch_policy import layout as L

HARNESS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

P, Q, R = L.pack_policy, L.pack_request, L.Row

# Planted defects: (old, new) replacements in patch_policy.c; `old` must occur once.
PLANTS = {
    "M120": [("return PP_REJECT(SQ0_PP_R_LEN_MISMATCH);", ";")],
    "M036": [("unsigned fl = row[4], pl = row[5];", "unsigned fl = row[5], pl = row[5];")],
    "M048": [("if ((fl != 2u && fl != 4u) || pl != fl || row[6] != 0 || row[7] != 0)",
              "if ((fl != 2u && fl != 4u) && pl != fl || row[6] != 0 || row[7] != 0)")],
    # header-conformant alternative: the table-independent class check before the allowlist
    "ALT1": [("    /* 5. allowlist */",
              "    if (pi.cls != RV_CL_NOP)\n        return PP_REJECT(SQ0_PP_R_PATCH_CLASS);\n    /* 5. allowlist */")],
}

# Child script: quick_check with PATCH_CLASS read as the header's text (S3).
_HT_CHILD = r"""
import json, sys
from sq0h.gate1.patch_policy import build, mutation, oracle, rv
from sq0h.gate1.patch_policy import layout as L
_e = oracle.expect
def expect(policy, req):
    e = _e(policy, req)
    if policy is None or req is None:
        return e
    q = L.Request.parse(req)
    if not q.ok_header or len(q.patch) != q.patch_len or rv.is_nop(q.patch):
        return e
    reasons = set(e.reasons) | {L.R["PATCH_CLASS"]}
    return oracle.Expectation(reasons, e.accept_rules, e.match_rules, False, False, e.policy)
oracle.expect = expect
print(json.dumps(mutation.quick_check(sys.argv[1], sys.argv[2])))
"""


@pytest.fixture(scope="module")
def src():
    try:
        build.check_available()
    except build.BuildUnavailable as e:
        pytest.skip(str(e))
    return build.src_dir()


@pytest.fixture(scope="module")
def shipped(src):
    return build.shipped_policy(src)


@pytest.fixture(scope="module")
def rv_obj(src, tmp_path_factory):
    out = str(tmp_path_factory.mktemp("pp-review-host"))
    objs = build._objects(os.environ.get("CC", "gcc"), build.CORE_CFLAGS + build.HOST_EXTRA, src, out)
    return objs["riscv/rv_decode.o"]


def _plant(src, rv_obj, tmp_path, pid) -> str:
    with open(os.path.join(src, mutation.TARGET)) as f:
        text = f.read()
    for old, new in PLANTS[pid]:
        if text.count(old) != 1:
            pytest.skip("%s: anchor not found exactly once in patch_policy.c at this commit" % pid)
        text = text.replace(old, new)
    so = mutation.compile_mutant(src, text, str(tmp_path / pid), rv_obj)
    assert so, "%s did not compile" % pid
    return so


def _env():
    return dict(os.environ, PYTHONPATH=HARNESS + os.pathsep + os.environ.get("PYTHONPATH", ""))


def _quick_check(so, src, header_text_patch_class=False) -> dict:
    if header_text_patch_class:
        cmd = [sys.executable, "-B", "-c", _HT_CHILD, so, src]
    else:
        cmd = [sys.executable, "-B", "-m", "sq0h.gate1.patch_policy.mutation", "--check", so, "--src", src]
    r = subprocess.run(cmd, env=_env(), capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


# ----------------------------------------------------------------------------
# S1-S3: killable mutants the suite does not kill
# ----------------------------------------------------------------------------

def test_s1_len_mismatch_deletion_M120_is_killed(src, rv_obj, tmp_path):
    """M120 ACCEPTs c.nop (2 bytes) for a 4-byte store under a header-valid row whose
    replacement is 01 00 00 00: P([R(9, 4, STORE_MASK, STORE_VALUE, 01 00 00 00)]),
    Q(sw, 01 00). The suite's reduced check calls it characterisation."""
    so = _plant(src, rv_obj, tmp_path, "M120")
    res = _quick_check(so, src)
    assert res["status"] == "killed", (
        "M120 (LEN_MISMATCH check deleted) is a FALSE ACCEPT the suite does not see: %s. Kill input: "
        "policy=%s req=%s" % (res, P([R(9, 4, cases.STORE_MASK, cases.STORE_VALUE, rv.NOP2 + b"\0\0")]).hex(),
                              Q(cases.STORE_SW, rv.NOP2).hex()))


def test_s2_row_patch_len_unchecked_M036_is_killed(src, rv_obj, tmp_path):
    """M036 ACCEPTs c.nop under a row with fault_len 2, patch_len 4, patch 01 00 00 00
    (the header: the patch must equal the row's patch exactly)."""
    so = _plant(src, rv_obj, tmp_path, "M036")
    res = _quick_check(so, src)
    assert res["status"] == "killed", (
        "M036 (row patch_len == fault_len not checked) admits a prefix of a longer row patch: %s. Kill input: "
        "policy=%s req=%s" % (res, P([R(9, 2, b"\0\0", b"\0\0", rv.NOP2 + b"\0\0", patch_len=4)]).hex(),
                              Q(cases.C_SW, rv.NOP2).hex()))


def test_s3_M048_killed_for_a_true_reason(src, rv_obj, tmp_path):
    """M048 is a real departure (the S2 input makes it ACCEPT), but the reduced check kills
    it only by rejecting PATCH_CLASS as untrue for a non-no-op replacement (S5)."""
    so = _plant(src, rv_obj, tmp_path, "M048")
    res = _quick_check(so, src, header_text_patch_class=True)
    assert res["status"] == "killed", (
        "with PATCH_CLASS read as the header's text, M048 survives the reduced check: %s" % res)


# ----------------------------------------------------------------------------
# S4: an ACCEPT naming RULE_NONE (question 4)
# ----------------------------------------------------------------------------

def test_s4_rule_none_row_accept_is_not_a_false_accept():
    pol = P([R(0xFFFF, 4, cases.STORE_MASK, cases.STORE_VALUE, rv.NOP4)])
    v = L.Verdict(0, L.TYPE_VERDICT, L.VERSION, L.VERDICT_SIZE, L.ACCEPT, L.R["OK"], 0xFFFF)
    bad = oracle.violations(pol, cases.GOOD, v)
    assert not any(b.startswith("FALSE ACCEPT") for b in bad), (
        "the header's accept conditions hold (row matches, patch equal exactly; only the open 'row "
        "contents' clause is true), yet the oracle reports: %s" % bad)


# ----------------------------------------------------------------------------
# S5: PATCH_CLASS as the header states it
# ----------------------------------------------------------------------------

@pytest.mark.parametrize("fault,patch", [(cases.LW, cases.ADDI_X1), (cases.STORE_SW, cases.ADDI_X1),
                                         (cases.STORE_SW, cases.HINT_ADDI_X0_X1)],
                         ids=["lw-addi_x1-no_rule", "sw-addi_x1-rule0", "sw-hint_addi_x0_x1-rule0"])
def test_s5_patch_class_true_for_any_non_noop_replacement(shipped, fault, patch):
    req = Q(fault, patch)
    e = oracle.expect(shipped, req)
    v = L.Verdict(0, L.TYPE_VERDICT, L.VERSION, L.VERDICT_SIZE, L.REJECT, L.R["PATCH_CLASS"], L.RULE_NONE)
    assert L.R["PATCH_CLASS"] in e.reasons and not oracle.violations(shipped, req, v), (
        "PATCH_CLASS ('replacement does not decode as a no-op') holds for %s, but the oracle's true "
        "reasons are %s" % (patch.hex(), sorted(L.REASONS[r] for r in e.reasons)))


def test_s5_header_conformant_reordering_is_not_killed(src, rv_obj, tmp_path):
    """ALT1 checks the replacement class before the allowlist. Every verdict it returns is
    allowed by the header text; only reason precedence (left open, G3) changes."""
    so = _plant(src, rv_obj, tmp_path, "ALT1")
    res = _quick_check(so, src)
    assert res["status"] != "killed", "a header-conformant library is reported as departing: %s" % res


# ----------------------------------------------------------------------------
# N1: PATCH_LEN for a 6-byte patch that is exactly one 48-bit instruction
# ----------------------------------------------------------------------------

def test_n1_patch_len_not_true_for_one_48_bit_instruction(shipped):
    p48 = b"\x1f\x00\x00\x00\x00\x00"            # bits[4:0] = 11111, bit 5 = 0: one 48-bit instruction
    e = oracle.expect(shipped, Q(cases.STORE_SW, p48))
    assert L.R["PATCH_LEN"] not in e.reasons, (
        "the oracle makes PATCH_LEN true for one 48-bit instruction of patch_len 6; true reasons %s"
        % sorted(L.REASONS[r] for r in e.reasons))


# ----------------------------------------------------------------------------
# P1: the header's "same object" claim against wp1's Xvisor build script
# ----------------------------------------------------------------------------

def test_p1_header_same_object_claim_vs_xvisor_build(src):
    hdr = open(os.path.join(src, "include", "sq0_pp.h")).read()
    bsh = os.path.join(os.path.dirname(src.rstrip("/")), "hv-xvisor", "build.sh")
    if not os.path.isfile(bsh):
        pytest.skip("hv-xvisor/build.sh not found next to the core directory")
    script = open(bsh).read()
    claims_one_object = "link the same patch_policy object" in " ".join(hdr.split())
    xvisor_compiles_copy = "patch_policy.c" in script and "install" in script
    assert not (claims_one_object and xvisor_compiles_copy), (
        "sq0_pp.h claims the hypervisor core and sq0-verify link the same patch_policy object, but "
        "hv-xvisor/build.sh copies patch_policy.c into the Xvisor tree, which compiles its own copy "
        "(wp1 core/README.md: 'no S2 claim is made')")
