"""Conformance of wp1's patch-policy library, sq0_pp_check(), with its header sq0_pp.h.

Audit A3; proposal architecture/proposals/2026-11-30-exp-framework-gate1-harness-interface.md
section 5. The library is built from wp1's read-only worktree (sq0h.gate1.patch_policy.build)
into SQ0_PP_BUILD_DIR (default a neutral temporary directory); every test skips, with the reason,
when the worktree or the C compiler is absent.

Fixed: the header text at the built commit is the specification; the oracle
(sq0h.gate1.patch_policy.oracle) encodes it; requests come from this harness's own RV64GC
encoder (sq0h.gate1.patch_policy.rv). Every library call in this module goes through
`call()`, which asserts the oracle finds no departure (allowlist-only, reason soundness,
verdict well formed) and prints a minimal reproducer when it does. Free: seeds and sizes
are constants below, fixed before the first run.

Kinds of test, by name (sq0h.gate1.patch_policy.mutation.test_kind; review patch-policy-suite M1):
  * test_char_*: CHARACTERISATION of behaviour the header leaves open (which of several true
    reasons wp1's library returns, which matching rule a REJECT names, the row-content checks).
    A failure means wp1's behaviour changed, not that it departs from the header.
  * test_reach_*: REACHABILITY: every documented reason is returned by some input.
  * test_reading_*: this suite's own reading R-RULE-NONE (oracle.READINGS), not header text.
  * every other test: CONFORMANCE with the header (or the build identity, which is skipped
    when a library under test is supplied).

Library under test: by default the object built from wp1's worktree. With
SQ0_PP_LIB_UNDER_TEST=<.so> (used by `mutation --full` to run a mutant through this whole
file), that object is tested instead, fuzz artefacts go to SQ0_PP_LIB_ARTEFACTS, and the
tests about the build itself (pinned hashes, reproducible build, the ASan and riscv64
drivers, which are built from the unmutated source) skip with that reason.

Sample sizes: the seeded fuzz draws N_FUZZ = 100,000 requests. With zero false accepts this
bounds the per-draw false-accept probability UNDER THE FUZZ DISTRIBUTION at 3.0e-5 (one-sided
95% Clopper-Pearson); zero_failure_sample_size(3e-5) = 99,857 <= N_FUZZ. It says nothing
about inputs the distribution rarely draws; the exhaustive sweeps (all 2^16 two-byte faults,
all 2^16 two-byte replacements, every 16-bit low parcel of four-byte faults, 2^17 four-byte
replacements, the no-op class over 2^16 + 2^17 replacements) carry that part of the argument.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import struct
import subprocess
import sys

import pytest

from sq0h import stats
from sq0h.gate1.patch_policy import build, cases, fuzz, mutation, oracle, rv
from sq0h.gate1.patch_policy import layout as L
from sq0h.gate1.patch_policy.ffi import PatchPolicyLib

HARNESS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED = 20261202
N_FUZZ = 100_000
P_MAX_FUZZ = 3e-5

#: SHA-256 recorded on 2026-12-02 for the parity check [measured: this file's test_build_and_hashes].
#: Keyed by (source commit, compiler --version first line); asserted only when both match, so a
#: different compiler gives a new record instead of a failure. Unkeyed hashes: they detect an
#: accidental difference between builds, not a deliberate substitution.
RECORDED = {
    ("fa33e470c764a160ef6207f8073176182fe54db1", "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0"): {
        "host/libsq0pp.so": "5477f604e1566e8a3c8ca309c6b7a6caf37405cdda74a8951b6525b2d2de0103",
        "host/patch_policy.o": "dae2c6fcab2abb8d57ac325899c4bb4cba2c2c57dce381611041ff3f9ece48f3",
        "host/riscv/rv_decode.o": "2c734d34a9758f994c8e00a97ef8f4b3c11d44122ccd697c459f544416a19606",
    },
    ("fa33e470c764a160ef6207f8073176182fe54db1",
     "riscv64-linux-gnu-gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0"): {
        "riscv64/patch_policy.o": "026f11cdf9735fc43d79ea2cd86b5701f56c878d30d01c6f193429d09e2c766d",
        "riscv64/riscv/rv_decode.o": "bf969c2adcc5e5a81dd96ebb0275f1ca4e89c372935dd1600b0e33d367e44bc4",
    },
}
#: SHA-256 of the library's source files at fa33e47 (README section 2). The object pins above and
#: the two hashes below apply whenever these files are byte-identical, whatever the worktree's commit.
#: Keyed by commit alone, the pins silently checked nothing once wp1's worktree moved on (to ffa8068 on
#: 2026-12-02, with these five files unchanged) [measured: test_build_and_hashes printed "no recorded
#: object hashes for this commit"].
RECORDED_SOURCES = {
    "include/sq0_pp.h": "b8710667117a7ff45915872c6a958d27075f357a788dbdd77e1e724cb844ff55",
    "patch_policy.c": "0faece8e5ae66d5e50293b0fc80911967ba193650317b812445beff1d1a9a346",
    "riscv/rv_decode.c": "bb82372aa4dfa7908dba5f64d51fb7132165a9e56ab3012535db8366599aba77",
    "riscv/rv_decode.h": "f6f701b26ddba71b0341b4cf9d894cbffc8c59798c1af260071e053788046504",
    "policy_v0.txt": "8dbf7914158a1bcd509dcab7f2d246365f74bd5796d60595deab3c480471c680",
}
#: independent of the compiler: SHA-256 of the table bytes and wp1's source hash, at fa33e47
RECORDED_POLICY_SHA256 = "bf6a39f40e3b7817a51039779b332e375ccec04b27cd2a14addce645482643a2"
RECORDED_VERIFIER_HASH = "c7ae7c67d1bc56cc126608178d7d66e054da4923f3e07bcecca82515c1bda914"

NOP4, NOP2 = rv.NOP4, rv.NOP2
STORE_SW, C_SW, GOOD = cases.STORE_SW, cases.C_SW, cases.GOOD

_ACCEPTED: list = []          # every ACCEPT seen through call(): re-checked by test_allowlist_only


# ----------------------------------------------------------------------------
# Fixtures
# ----------------------------------------------------------------------------

OVERRIDE = os.environ.get("SQ0_PP_LIB_UNDER_TEST")


def _skip_if_override(what: str) -> None:
    if OVERRIDE:
        pytest.skip("library under test overridden (SQ0_PP_LIB_UNDER_TEST=%s): %s" % (OVERRIDE, what))


@pytest.fixture(scope="module")
def built():
    try:
        build.check_available()
    except build.BuildUnavailable as e:
        pytest.skip(str(e))
    if not OVERRIDE:
        return build.build()
    prov = dict(build.load_provenance() or build.build())
    art = os.environ.get("SQ0_PP_LIB_ARTEFACTS") or os.path.join(os.path.dirname(OVERRIDE), "full")
    os.makedirs(art, exist_ok=True)
    prov["host"] = dict(prov["host"], so=OVERRIDE, so_sha256=build.sha256_file(OVERRIDE))
    prov["build_dir"] = art
    prov["host_san"] = {"unavailable": "library under test overridden; the driver is built from unmutated source"}
    prov["riscv64"] = {"unavailable": "library under test overridden; the driver is built from unmutated source"}
    return prov


@pytest.fixture(scope="module")
def lib(built):
    return PatchPolicyLib(built["host"]["so"])


@pytest.fixture(scope="module")
def shipped(built):
    return build.shipped_policy(built["src_dir"])


def _repro(pol, req, v, bad) -> str:
    return ("sq0_pp_check departs from sq0_pp.h:\n  %s\n  policy=%s\n  req=%s\n  verdict=%s"
            % ("\n  ".join(bad), None if pol is None else pol.hex(), None if req is None else req.hex(), v))


def call(lib, pol, req, **kw) -> L.Verdict:
    v = lib.check(pol, req, **kw)
    if "policy_len" not in kw and "req_len" not in kw:
        bad = oracle.violations(pol, req, v)
        assert not bad, _repro(pol, req, v, bad)
    if v.accepted:
        _ACCEPTED.append((pol, req, v))
    return v


# ----------------------------------------------------------------------------
# Build identity, hashes, policy table
# ----------------------------------------------------------------------------

def test_build_and_hashes(built):
    """Source commit and the SHA-256 of what was built, recorded for the parity check (D19)."""
    _skip_if_override("build identity is about the unmutated build")
    src = built["source"]
    assert src["clean"], "wp1 worktree differs from its commit: %s" % {
        k: v for k, v in src["files"].items() if not v["equals_commit"]}
    hashes = {"host/libsq0pp.so": built["host"]["so_sha256"]}
    hashes.update({"host/" + k: v for k, v in built["host"]["objects"].items()})
    if "objects" in built.get("riscv64", {}):
        hashes.update({"riscv64/" + k: v for k, v in built["riscv64"]["objects"].items()})
    record = {"commit": src["commit"], "hashes": hashes, "policy_sha256": built["policy"]["sha256"],
              "verifier_hash": built["verifier_hash_independent"],
              "compilers": [built["host"]["cc_version"], built.get("riscv64", {}).get("cc_version")]}
    print(json.dumps(record, indent=1, sort_keys=True))
    with open(os.path.join(built["build_dir"], "hashes.json"), "w") as f:
        json.dump(record, f, indent=1, sort_keys=True)
    same_sources = all(src["files"].get(f, {}).get("sha256") == h for f, h in RECORDED_SOURCES.items())
    checked = 0
    for (commit, ccv), want in RECORDED.items():
        if not (commit == src["commit"] or same_sources) or ccv not in record["compilers"]:
            continue
        for k, h in want.items():
            assert hashes.get(k) == h, "%s: built %s, recorded %s (same sources and compiler)" % (k, hashes.get(k), h)
            checked += 1
    if src["commit"] == "fa33e470c764a160ef6207f8073176182fe54db1" or same_sources:
        assert built["policy"]["sha256"] == RECORDED_POLICY_SHA256
        assert built["verifier_hash_independent"] == RECORDED_VERIFIER_HASH
    if not checked:
        print("no recorded object hashes for these sources/compiler: new record printed above")
    else:
        print("%d object hashes equal the record (commit %s; library sources %s fa33e47's)"
              % (checked, src["commit"][:7], "equal to" if same_sources else "differ from"))


def test_build_is_reproducible(built, tmp_path):
    """A second build from the same sources gives byte-identical objects: a precondition for
    comparing object hashes across builds at all (wp1 enforcement-parity T8)."""
    _skip_if_override("build reproducibility is about the unmutated build")
    again = build.build(out=str(tmp_path / "again"), sanitize=False)
    assert again["host"]["objects"] == built["host"]["objects"]
    assert again["host"]["so_sha256"] == built["host"]["so_sha256"]
    if "objects" in built.get("riscv64", {}):
        assert again["riscv64"]["objects"] == built["riscv64"]["objects"]


def test_policy_table_independent_vs_wp1_generator(built):
    """policy_v0.bin compiled here (independently) equals what wp1's gen_ids.py hashes."""
    x = build.crosscheck_policy_hash(built["src_dir"])
    assert x["policy_hash_equal"], x
    assert x["verifier_hash_equal"], x


def test_shipped_table_means_design_section_4(shipped):
    """The rows, decoded with OUR classifier, admit exactly DESIGN.md section 4's list:
    rule 0 = sb/sh/sw/sd, rule 1 = unimp, rule 2 = c.sw/c.sd/c.swsp/c.sdsp, rule 3 = c.unimp."""
    pv = oracle.view_policy(shipped)
    assert pv.ok and len(pv.rows) == 5
    names = {0: set(), 1: set(), 2: set(), 3: set()}
    for lo in range(1 << 16):
        b2 = lo.to_bytes(2, "little")
        for r in pv.rows:
            if r.fault_len == 2 and oracle.row_matches(r, 1, 1, b2):
                names[r.rule].add(rv.classify(b2).name)
            if r.fault_len == 4 and r.rule == 0 and oracle.row_matches(r, 1, 1, b2 + b"\0\0"):
                names[0].add(rv.classify(b2 + b"\0\0").name)
    assert names[0] == {"sb", "sh", "sw", "sd"}
    assert names[2] == {"c.sw", "c.sd", "c.swsp", "c.sdsp"}
    assert names[3] == {"c.unimp"}
    r1 = [r for r in pv.rows if r.rule == 1]
    assert len(r1) == 1 and r1[0].mask == b"\xff" * 4 and r1[0].value == rv.UNIMP4
    assert all(rv.is_nop(r.patch[:r.patch_len]) for r in pv.rows)


def test_oracle_reads_each_condition_from_its_own_bytes(shipped):
    """The oracle, not the library: each documented condition is judged on the bytes its header
    sentence names, whenever they are present, and never gated on another condition or on the
    library's order (review patch-policy-suite S5, N1, and the same-pattern audit after it)."""
    def why(pol, req):
        return {L.REASONS[r] for r in oracle.expect(pol, req).reasons}
    Q = L.pack_request
    # S5: PATCH_CLASS ("replacement does not decode as a no-op") whatever the table
    assert why(shipped, Q(cases.LW, cases.ADDI_X1)) == {"NO_RULE", "PATCH_CLASS"}
    assert why(shipped, Q(STORE_SW, cases.ADDI_X1)) == {"WRONG_REPLACEMENT", "PATCH_CLASS"}
    assert why(shipped, Q(STORE_SW, b"")) >= {"PATCH_CLASS", "PATCH_LEN", "LEN_MISMATCH"}
    # audit: NO_RULE needs the fault and the table, not a complete patch
    assert "NO_RULE" in why(shipped, Q(cases.LW, NOP4)[:-1])
    assert "WRONG_REPLACEMENT" in why(shipped, Q(STORE_SW, cases.ADDI_X1)[:-1])     # present bytes differ
    assert "WRONG_REPLACEMENT" not in why(shipped, Q(STORE_SW, NOP4)[:-1])           # a prefix: undetermined
    # audit: fields of a record shorter than its header, and a NULL other argument
    assert why(shipped, Q(STORE_SW, NOP4, type_=7)[:9]) == {"REQ_TRUNCATED", "REQ_TYPE", "REQ_LENGTH"}
    assert why(shipped, GOOD[:7]) == {"REQ_TRUNCATED"}
    assert why(None, Q(STORE_SW, NOP4, type_=7)) == {"BAD_ARGS", "REQ_TYPE"}
    assert why(L.pack_policy([], version=1), None) == {"BAD_ARGS", "POLICY_VERSION"}
    assert why(shipped[:4] + b"\x01\x00" + shipped[6:15], GOOD) == {"POLICY_MALFORMED", "POLICY_VERSION"}
    # N1: PATCH_LEN by the expanded length rule; patch_len > 4 never alone (LEN_MISMATCH)
    p48 = b"\x1f\0\0\0\0\0"
    assert "PATCH_LEN" not in why(shipped, Q(STORE_SW, p48)) and "LEN_MISMATCH" in why(shipped, Q(STORE_SW, p48))
    assert "PATCH_LEN" in why(shipped, Q(STORE_SW, NOP4 + NOP2))                    # 4 + 2 bytes: two
    assert "PATCH_LEN" in why(shipped, Q(STORE_SW, NOP4, patch_len=5))              # no 5-byte instruction
    # S4: an ACCEPT naming a 0xffff row conforms to the header; the suite's reading flags it apart
    pol = L.pack_policy([L.Row(0xFFFF, 4, cases.STORE_MASK, cases.STORE_VALUE, NOP4)])
    v = L.Verdict(0, L.TYPE_VERDICT, L.VERSION, L.VERDICT_SIZE, L.ACCEPT, L.R["OK"], 0xFFFF)
    assert oracle.violations(pol, GOOD, v) == [] and oracle.reading_violations(pol, GOOD, v)


# ----------------------------------------------------------------------------
# Accepts and the documented reject reasons
# ----------------------------------------------------------------------------

def test_accepts_each_rule(lib, shipped):
    rng = random.Random(SEED)
    for _ in range(200):
        v = call(lib, shipped, L.pack_request(rv.gen_store(rng).bytes, NOP4))
        assert v.accepted and v.rule_index == 0
        c = rv.gen_c_store(rng, fp=False)
        v = call(lib, shipped, L.pack_request(c.bytes, NOP2))
        assert v.accepted and v.rule_index == 2, c.asm
    assert call(lib, shipped, L.pack_request(rv.UNIMP4, NOP4)).rule_index == 1
    assert call(lib, shipped, L.pack_request(rv.CUNIMP2, NOP2)).rule_index == 3


def _pol(rows):
    return L.pack_policy(rows)


def test_each_reject_reason_true_when_returned(lib, shipped):
    """Every reason case is rejected with a reason that is TRUE of its bytes (call(): the
    oracle), and a pure case, where the header alone fixes the answer, with exactly its reason.
    cases.py says which cases are pure. The kill inputs K120a/b and K036a/b (review S1, S2) are
    among them: a library without its LEN_MISMATCH check or its row check patch_len ==
    fault_len ACCEPTs them, and call() reports a FALSE ACCEPT."""
    for cid, pol, req, want, pure in cases.reason_cases(shipped):
        e = oracle.expect(pol, req)
        assert L.R[want] in e.reasons, "test construction: %s does not make %s true" % (cid, want)
        if pure:
            assert e.reasons == {L.R[want]}, "test construction: %s not pure: %s" % (
                cid, sorted(L.REASONS[r] for r in e.reasons))
        v = call(lib, pol, req)
        assert not v.accepted, cid
        if pure:
            assert v.reason == L.R[want], "%s: returned %s, the only true reason is %s\n%s" % (
                cid, v.reason_name, want, _repro(pol, req, v, []))


def test_reach_every_reason_by_cases(lib, shipped):
    """Reachability: each documented reason is returned for some reason case. Which case
    reaches a reason that is never alone (ISA, LEN_MISMATCH, PATCH_LEN) depends on the library's
    order; this test asks only that some case reaches it."""
    seen = {call(lib, pol, req).reason for _, pol, req, _, _ in cases.reason_cases(shipped)}
    seen |= {call(lib, shipped, L.pack_request(STORE_SW, NOP4, target=t)).reason for t in (0, 2, 255)}
    missing = set(range(1, L.R_N)) - seen
    assert not missing, "reasons never returned: %s" % sorted(L.REASONS[r] for r in missing)


def test_char_reason_order_wp1(lib, shipped):
    """Characterisation (README G3): where several reasons are true, the one wp1's library
    returns at fa33e47, as recorded in cases.py (`want`). A failure is a change in wp1's order,
    not a departure from the header, which leaves precedence open. Also: a non-RAM target with
    the shipped table (TARGET_CLASS and NO_RULE are both true) gives TARGET_CLASS."""
    diff = []
    for cid, pol, req, want, pure in cases.reason_cases(shipped):
        v = call(lib, pol, req)
        if not pure and v.reason != L.R[want]:
            diff.append("%s: returned %s, wp1 order gives %s" % (cid, v.reason_name, want))
    for t in range(256):
        if t != L.TGT_RAM:
            v = call(lib, shipped, L.pack_request(STORE_SW, NOP4, target=t))
            if v.reason != L.R["TARGET_CLASS"]:
                diff.append("target_class %d: returned %s, wp1 order gives TARGET_CLASS" % (t, v.reason_name))
    assert not diff, "wp1's reason order changed (characterisation, not a departure):\n  " + "\n  ".join(diff)


def test_char_rule_index_choice_wp1(lib):
    """Characterisation (README G4): a REJECT with several matching rows names the first
    matching row's rule in wp1's library. Any matching rule conforms (call() checks that)."""
    for cid, pol, req, rule in cases.rule_index_cases():
        v = call(lib, pol, req)
        assert v.rule_index == rule, "%s: named rule %d, wp1 names %d (characterisation)" % (cid, v.rule_index, rule)


def test_every_non_ram_target_class(lib, shipped):
    """Decision per target_class; the reason must be true (call()). Which true reason is
    returned is in test_char_reason_order_wp1."""
    for t in range(256):
        v = call(lib, shipped, L.pack_request(STORE_SW, NOP4, target=t))
        assert v.accepted == (t == L.TGT_RAM)


def test_every_isa_value(lib, shipped):
    for isa in range(256):
        v = call(lib, shipped, L.pack_request(STORE_SW, NOP4, isa=isa))
        assert v.accepted == (isa == L.ISA_RV64)


def test_char_row_contents_not_named_by_the_header(lib, shipped):
    """Characterisation, not conformance: the header says only "row contents"; these five are
    rejected as POLICY_MALFORMED (patch_policy.c). Listed as under-documented in the README."""
    for name, pol in cases.row_content_cases(shipped).items():
        e = oracle.expect(pol, GOOD)
        assert not e.policy.documented and e.policy.row_content, name
        v = call(lib, pol, GOOD)
        assert v.reason == L.R["POLICY_MALFORMED"], (name, v)


def test_reading_rule_none_never_accepted(lib, shipped, fuzz_main):
    """This suite's own reading R-RULE-NONE (oracle.READINGS; review S4), NOT header text: an
    ACCEPT should not name rule_index 0xffff. The header allows it (a 0xffff row is a matching
    rule); a failure here is a header gap to relay to wp1 (G1), not a conformance failure.
    Exercised by tables whose only row has rule_index 0xffff (cases.reading_cases) and by every
    fuzz verdict."""
    bad = []
    for cid, pol, req in cases.reading_cases():
        v = call(lib, pol, req)
        bad += ["%s: %s" % (cid, b) for b in oracle.reading_violations(pol, req, v)]
    s, _ = fuzz_main
    assert not bad and s["reading_violations"] == 0, (bad, s.get("reading_examples"))


def test_verdict_is_a_pure_function_of_the_bytes(lib, shipped):
    """Header: "The verdict is a pure function of the policy bytes and the request bytes." Same
    policy and request buffers (same addresses, same lengths), bytes overwritten in place
    between calls: each verdict equals a call on fresh buffers. A library that caches table
    validation by (pointer, length) fails here (review 2.3, P37: killed before only through
    CPython reusing a buffer address)."""
    n = 0
    for pol, req, v, fresh in mutation.purity_check(lib, *mutation.purity_pairs(shipped, GOOD)):
        assert v == fresh, "purity: verdict %s with reused buffers, %s with fresh ones\n%s" % (
            v, fresh, _repro(pol, req, v, []))
        bad = oracle.violations(pol, req, v)
        assert not bad, _repro(pol, req, v, bad)
        n += 1
    assert n == 24


def test_boundaries(lib, shipped):
    """Edges of the documented limits (64 rows is SQ0_PP_POL_MAX_ROWS, a maximum; the last row of
    a full table; the shortest well-formed request). Added after the mutation check (README
    section 7): a 64-row table was never exercised, so `rows >= 64` survived."""
    for cid, pol, req, must in cases.boundary_cases(shipped):
        v = call(lib, pol, req)
        assert v.accepted == must, (cid, v)


def test_out_null_returns_nonzero(lib, shipped):
    v = lib.check(shipped, GOOD, out=False)
    assert v.rc != 0
    assert not v.accepted


def test_u32_length_fields_against_size_t(lib, shipped):
    """hdr.length / the table's total length are u32; req_len / policy_len are size_t. A record
    whose size_t length is 2^32 + its real length must not pass the "equal exactly" checks.
    The buffers are the real records: a correct library reads no further than 12 or 16 bytes
    here, and a truncating one would read only bytes inside the buffer.
    The only true reason for the request is REQ_LENGTH ("hdr.length != req_len"); REQ_TRUNCATED
    ("shorter than ... hdr.length") is false, since req_len exceeds hdr.length. Until 2026-12-02
    this test also allowed REQ_TRUNCATED, which is looser than the header."""
    vr, vp = mutation.size_t_pair(lib, shipped, GOOD)
    assert vr.rc == 0 and not vr.accepted and vr.reason == L.R["REQ_LENGTH"], vr
    assert vp.rc == 0 and not vp.accepted and vp.reason == L.R["POLICY_MALFORMED"], vp


# ----------------------------------------------------------------------------
# Exhaustive sweeps
# ----------------------------------------------------------------------------

def test_exhaustive_two_byte_faults(lib, shipped):
    """All 65,536 two-byte fault encodings with c.nop: ACCEPT exactly for the rows' classes."""
    acc = {}
    for h in range(1 << 16):
        b = h.to_bytes(2, "little")
        v = call(lib, shipped, L.pack_request(b, NOP2))
        if v.accepted:
            acc[rv.classify(b).name] = acc.get(rv.classify(b).name, 0) + 1
    # c.sw, c.sd, c.swsp, c.sdsp: 16 - 2 (quadrant) - 3 (funct3) = 11 free bits each; c.unimp: one
    assert acc == {"c.sw": 2048, "c.sd": 2048, "c.swsp": 2048, "c.sdsp": 2048, "c.unimp": 1}, acc


def test_exhaustive_two_byte_replacements(lib, shipped):
    """All 65,536 two-byte replacements for c.sw, c.sdsp and c.unimp: only c.nop is accepted."""
    for fault in (C_SW, rv.c_ssp(7, 5, 16, True), rv.CUNIMP2):
        n = 0
        for h in range(1 << 16):
            v = call(lib, shipped, L.pack_request(fault, h.to_bytes(2, "little")))
            n += v.accepted
            assert v.accepted == (h == 0x0001)
        assert n == 1


def test_four_byte_faults_every_low_parcel(lib, shipped):
    """Every 16-bit low parcel x four upper halves, replacement addi x0,x0,0. Under the header's
    row semantics rule 0 depends only on the low parcel and rule 1 on the whole word, so this
    covers every equivalence class of the shipped table for four-byte faults [reasoned]."""
    rng = random.Random(SEED + 4)
    n_acc = 0
    for hi in (0x0000, 0xFFFF, 0xC000, rng.getrandbits(16)):
        for lo in range(1 << 16):
            w = lo | (hi << 16)
            v = call(lib, shipped, L.pack_request(w.to_bytes(4, "little"), NOP4))
            if v.accepted:
                n_acc += 1
                assert rv.classify(w.to_bytes(4, "little")).name in ("sb", "sh", "sw", "sd", "unimp")
    # per upper half: 2^16 low parcels, of which opcode 0100011 with funct3 0..3 = 2^16 / 2^7 / 2 = 256
    assert n_acc == 4 * 256 + 1, n_acc       # + unimp (0xc0001073), which only hi = 0xc000 reaches


def test_four_byte_replacements(lib, shipped):
    """2^17 replacements for a store: every low parcel with upper half 0, and the whole
    addi x0,rs1,imm (HINT) space; only 13 00 00 00 is accepted."""
    for lo in range(1 << 16):
        v = call(lib, shipped, L.pack_request(STORE_SW, lo.to_bytes(4, "little")))
        assert v.accepted == (lo == 0x0013)
    for hi in range(1 << 16):
        v = call(lib, shipped, L.pack_request(STORE_SW, (0x0013 | (hi << 16)).to_bytes(4, "little")))
        assert v.accepted == (hi == 0)


def test_noop_class_is_canonical_whatever_the_table(lib):
    """The table-independent no-op check (header: PATCH_CLASS "replacement does not decode as a
    no-op"). A synthetic table names replacement P; the library may accept only if P is one of
    the two canonical no-ops under rv.py. Covers all 2^16 two-byte P, and four-byte P over all
    low parcels (upper 0), all addi x0,rs1,imm, and 2,000 random HINTs (rd = x0)."""
    def one(fl, p, fault):
        pol = _pol([L.Row(3, fl, bytes(fl), bytes(fl), p)])
        v = call(lib, pol, L.pack_request(fault, p))
        assert v.accepted == rv.is_nop(p), (p.hex(), v)
        return v
    for h in range(1 << 16):
        one(2, h.to_bytes(2, "little"), C_SW)
    for lo in range(1 << 16):
        one(4, lo.to_bytes(4, "little"), STORE_SW)
    for hi in range(1 << 16):
        one(4, (0x0013 | (hi << 16)).to_bytes(4, "little"), STORE_SW)
    rng = random.Random(SEED + 5)
    n_hint = 0
    while n_hint < 2000:
        i = rng.choice((rv.gen_alu, rv.gen_c_alu))(rng)
        b = bytearray(i.bytes)
        if len(b) == 4:
            b[0] &= 0x7F
            b[1] &= 0xF0                        # rd = x0
        else:
            b[1] &= 0xF0
            b[0] &= 0x7F                        # rd/rs1 = x0 in CI/CR forms
        d = rv.classify(bytes(b))
        if d.cls in ("alu", "nop"):
            one(len(b), bytes(b), C_SW if len(b) == 2 else STORE_SW)
            n_hint += d.hint
    assert n_hint >= 1000


# ----------------------------------------------------------------------------
# Fuzz, determinism, cross-build parity of verdicts
# ----------------------------------------------------------------------------

def _run_fuzz(built, n, seed, tag):
    d = built["build_dir"]
    paths = {k: os.path.join(d, "fuzz-%s.%s" % (tag, k)) for k in ("json", "corpus", "accepts")}
    env = dict(os.environ, PYTHONPATH=HARNESS + os.pathsep + os.environ.get("PYTHONPATH", ""))
    r = subprocess.run([sys.executable, "-B", "-m", "sq0h.gate1.patch_policy.fuzz", "--lib", built["host"]["so"],
                        "--n", str(n), "--seed", str(seed), "--policy-src", built["src_dir"],
                        "--corpus", paths["corpus"], "--accepts", paths["accepts"], "--json", paths["json"]],
                       env=env, capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, "fuzz process died (crash => no verdict): rc=%d\n%s" % (r.returncode, r.stderr[-3000:])
    with open(paths["json"]) as f:
        s = json.load(f)
    return s, paths


@pytest.fixture(scope="module")
def fuzz_main(built):
    return _run_fuzz(built, N_FUZZ, SEED, "main")


def test_fuzz_no_accept_outside_table_no_crash(fuzz_main):
    s, _ = fuzz_main
    assert s["n"] >= 100_000
    assert s["false_accepts"] == 0 and s["n_violating"] == 0, json.dumps(s["examples"][:5], indent=1)
    n = s["n"]
    ub = stats.proportion_ci(0, n, 0.95, sides="upper")
    need = stats.zero_failure_sample_size(P_MAX_FUZZ, 0.95)
    assert need <= n
    print("fuzz n=%d seed=%d accepts=%d false accepts=0: 95%% upper bound on the per-draw false-accept "
          "probability under this distribution %.2e (Clopper-Pearson); n needed for %.0e: %d"
          % (n, s["seed"], s["accepts"], ub.hi, P_MAX_FUZZ, need))


def test_reach_every_reason_by_fuzz(fuzz_main):
    """Reachability: the fuzz draws reach OK and all 15 reject reasons."""
    s, _ = fuzz_main
    reached = set(s["by_reason"])
    assert reached >= set(L.REASONS), "reasons not reached by the fuzz: %s" % (set(L.REASONS) - reached)


def test_allowlist_only(built, fuzz_main):
    """Every ACCEPT (fuzz and this module's sweeps) matches a row of the table it was checked
    against exactly as the header states, with the same length, and its replacement is a no-op
    under rv.py. Re-derived here directly from the bytes, not through the oracle."""
    _, paths = fuzz_main
    accepted = list(fuzz.read_frames(paths["accepts"], with_verdict=True))
    accepted += [(p, q, v.to_bytes()) for p, q, v in _ACCEPTED]
    assert len(accepted) > 10_000
    for pol, req, vb in accepted:
        rc, _t, _v, _len, decision, reason, rule = struct.unpack("<iHHIBBH", vb)
        assert rc == 0 and decision == L.ACCEPT and reason == 0
        t, ver, length, isa, tgt, fl, pl = struct.unpack_from("<HHIBBBB", req)
        fault, patch = req[12:12 + fl], req[12 + fl:12 + fl + pl]
        assert (t, ver, length) == (L.TYPE_REQ, 0, len(req)) and len(req) == 12 + fl + pl
        assert fl == pl and fl in (2, 4) and rv.insn_length(fault) == fl
        assert rv.is_nop(patch) and rv.classify(patch).nop
        n_rows = struct.unpack_from("<H", pol, 6)[0]
        assert len(pol) == 16 + 20 * n_rows and pol[:4] == b"SQ0P"
        hits = []
        for i in range(n_rows):
            row = pol[16 + 20 * i: 36 + 20 * i]
            if (row[2], row[3], row[4], row[5]) != (isa, tgt, fl, pl):
                continue
            if all(fault[k] & row[8 + k] == row[12 + k] for k in range(fl)) and row[16:16 + pl] == patch:
                hits.append(struct.unpack_from("<H", row)[0])
        assert rule in hits, "ACCEPT without a matching row: policy=%s req=%s" % (pol.hex(), req.hex())


@pytest.fixture(scope="module")
def fuzz_repeat(built):
    return _run_fuzz(built, N_FUZZ, SEED, "repeat")


def test_determinism(lib, shipped, fuzz_main, fuzz_repeat):
    """Same seed, separate process: identical request corpus and identical verdict stream.
    In process: the verdict does not depend on the verdict buffer's prior content or on
    repetition, and the inputs are not written (ffi raises InputModified)."""
    a, b = fuzz_main[0], fuzz_repeat[0]
    assert a["corpus_sha256"] == b["corpus_sha256"]
    assert a["verdicts_sha256"] == b["verdicts_sha256"]
    rng = random.Random(SEED + 6)
    for _ in range(2000):
        pol, req, _, _ = fuzz.draw(rng, fuzz.rows_of(shipped))
        vs = {lib.check(pol, req, fill=f) for f in (0x00, 0xA5, 0xFF)}
        assert len(vs) == 1


def _driver_digest(cmd, corpus):
    out, err, rc = fuzz.run_driver(cmd, corpus)
    return hashlib.sha256(out).hexdigest(), len(out) // 16, err, rc


def _case_inputs(shipped) -> list:
    out = [(pol, req) for _, pol, req, _, _ in cases.reason_cases(shipped)]
    out += [(pol, req) for _, pol, req, _ in cases.boundary_cases(shipped)]
    out += [(pol, GOOD) for pol in cases.row_content_cases(shipped).values()]
    out += [(pol, req) for _, pol, req, _ in cases.rule_index_cases()]
    out += [(pol, req) for _, pol, req in cases.reading_cases()]
    return out


def test_asan_driver_same_verdicts(built, fuzz_main, lib, shipped, tmp_path):
    """The fuzz corpus AND the constructed cases through an ASan+UBSan build (exact-size malloc'd
    buffers): no memory error, and verdicts identical to the shared object's. The cases were
    added after planted defects P10/P11 (a request length check of 11 or 8 instead of 12) survived:
    their only effect is an over-read on a short record with hdr.length <= req_len, which no
    verdict shows and the fuzz practically never draws. With SQ0_PP_LIB_UNDER_TEST, the driver is
    SQ0_PP_SAN_DRIVER_UNDER_TEST (the same mutant's sanitizer build), or the test skips."""
    if OVERRIDE:
        drv = os.environ.get("SQ0_PP_SAN_DRIVER_UNDER_TEST")
        if not drv:
            pytest.skip("library under test overridden and no SQ0_PP_SAN_DRIVER_UNDER_TEST given")
    else:
        drv = built.get("host_san", {}).get("driver")
    if not drv:
        pytest.skip("sanitizer build unavailable: %s" % built.get("host_san"))
    s, paths = fuzz_main
    dig, n, err, rc = _driver_digest([drv], paths["corpus"])
    assert rc == 0 and "AddressSanitizer" not in err and "runtime error" not in err, err[-3000:]
    assert n == s["n"] and dig == s["verdicts_sha256"]
    inputs = _case_inputs(shipped)
    cpath = str(tmp_path / "cases.corpus")
    with open(cpath, "wb") as f:
        for pol, req in inputs:
            f.write(fuzz.frame(pol, req))
    out, err, rc = fuzz.run_driver([drv], cpath)
    assert rc == 0 and "AddressSanitizer" not in err and "runtime error" not in err, err[-3000:]
    assert len(out) == 16 * len(inputs)
    for i, (pol, req) in enumerate(inputs):
        assert out[16 * i:16 * i + 16] == lib.check(pol, req).to_bytes(), (i, pol and pol.hex(), req and req.hex())


def test_riscv64_object_same_verdicts(built, fuzz_main):
    """The riscv64 objects (wp1's library flags) under qemu-riscv64 give the identical verdict
    stream: conformance evidence between builds, which parity level S1 requires."""
    _skip_if_override("the riscv64 driver is built from the unmutated source")
    s, paths = fuzz_main
    drv = built.get("riscv64", {}).get("driver")
    runner = shutil.which("qemu-riscv64")
    if not drv or not runner:
        pytest.skip("riscv64 driver or qemu-riscv64 unavailable")
    dig, n, err, rc = _driver_digest([runner, drv], paths["corpus"])
    assert rc == 0, err[-2000:]
    assert n == s["n"] and dig == s["verdicts_sha256"]


# ----------------------------------------------------------------------------
# The harness's own encoder, against GNU as
# ----------------------------------------------------------------------------

def test_encoder_matches_gas(tmp_path):
    """rv.py's generators against riscv64-linux-gnu-as (binutils): same bytes, and rv.classify
    gives each generated instruction the class it was generated as."""
    as_, objcopy = shutil.which("riscv64-linux-gnu-as"), shutil.which("riscv64-linux-gnu-objcopy")
    if not as_ or not objcopy:
        pytest.skip("riscv64-linux-gnu-as/objcopy not installed")
    rng = random.Random(SEED + 7)
    insns = [rv.GENERATORS[g](rng) for g in sorted(rv.GENERATORS) for _ in range(80)] + rv.specials()
    lines = []
    for i in insns:
        lines += [".option rvc" if i.compressed else ".option norvc", i.asm]
        assert rv.classify(i.bytes).cls == i.cls, (i.asm, rv.classify(i.bytes))
    (tmp_path / "t.s").write_text("\n".join(lines) + "\n")
    subprocess.run([as_, "-march=rv64gc_zicsr_zifencei", "-mno-relax", "-o", str(tmp_path / "t.o"),
                    str(tmp_path / "t.s")], check=True, capture_output=True)
    subprocess.run([objcopy, "-O", "binary", "-j", ".text", str(tmp_path / "t.o"), str(tmp_path / "t.bin")],
                   check=True)
    data = (tmp_path / "t.bin").read_bytes()
    off = 0
    for i in insns:
        assert data[off:off + len(i.bytes)] == i.bytes, (i.asm, i.bytes.hex(), data[off:off + len(i.bytes)].hex())
        off += len(i.bytes)
    assert off == len(data)
    gens = set(rv.GENERATORS)
    assert {"load", "store", "branch", "jal", "jalr", "csr", "amo", "fence", "system", "c.load", "c.store",
            "c.branch", "c.jump", "c.alu", "c.nop", "nop"} <= gens
