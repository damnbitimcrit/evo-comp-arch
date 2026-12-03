"""sq0_pp.h's accept/reject semantics as an executable model: the conformance oracle.

Written from the header text only [source: ws/wp1 @ fa33e47 include/sq0_pp.h], with the
two readings fixed in __init__ ("exactly one instruction" = the ISA length rule; "no-op" =
the two canonical encodings). For a (policy, request) pair it computes:

  * `reasons`: every reject reason whose documented condition HOLDS for these bytes. The
    header documents conditions, not their precedence, so a REJECT conforms when its
    reason is any member of this set (reason soundness).
  * `accept_rules`: rule indices of rows that match the request as the header specifies
    ("isa, target_class and fault_len are equal and (fault_bytes & fault_mask) ==
    fault_value") AND whose patch equals the request's patch bytes; ACCEPT may report only
    one of these.
  * `accept_permitted`: the bytes satisfy every documented accept condition and no reject
    condition except, possibly, the open-ended "row contents" clause of POLICY_MALFORMED.
  * `accept_required`: no reject condition holds at all; a REJECT would then have no true
    reason, so the verdict must be ACCEPT.

Each condition is a condition on the bytes its header sentence names, evaluated whenever
those bytes are present (inside the buffer), and never gated on another condition. The
library's order of checks is NOT modelled: the header leaves precedence open (README G3).
In particular (review patch-policy-suite S5, and the same-pattern audit after it):
  * PATCH_CLASS ("replacement does not decode as a no-op") holds whenever the complete
    replacement, the request's patch_bytes, is not one of the two no-ops, whatever the table.
    Until 2026-12-02 the oracle made it true only after a matching row had an equal patch,
    which is where patch_policy.c performs its step 6.
  * NO_RULE depends on the fault and the table only; WRONG_REPLACEMENT on the fault, the
    replacement and the table. Neither requires the other bytes of the record to be present.
  * Header fields of a record shorter than its header (request < 12 bytes, table < 16 bytes)
    are judged when present: a 9-byte request with a wrong type has REQ_TYPE true as well as
    REQ_TRUNCATED. A NULL policy does not hide the request's reasons, and vice versa.
  * PATCH_LEN ("not exactly one instruction of patch_len") uses the expanded length rule for
    patch_len > 4 (rv.encoded_length; review N1). FAULT_LEN names 2- or 4-byte instructions.
A condition whose bytes are absent (a truncated record) is undetermined and not claimed.

Row-content checks. The header lists POLICY_MALFORMED as "magic, lengths, row contents"
and specifies two row contents: pad[2] = 0 and "bytes past the length are 0". Reading
patch_policy.c (not the header) shows five more: rule_index != 0xffff, row isa == RV64,
row fault_len in {2, 4}, row patch_len == fault_len, and no fault_value bit outside
fault_mask. They are modelled as `row_content` flags: POLICY_MALFORMED is a sound reason
for them, an ACCEPT is still permitted by the header if the row semantics allow it, and
the README lists them as under-documented (not as discrepancies: "row contents" covers them).

This suite's own reading R-RULE-NONE (NOT header text; review S4): an ACCEPT should not carry
rule_index SQ0_PP_RULE_NONE (0xffff). The header never defines 0xffff as "no matching rule" and
never forbids it in a row: an ACCEPT produced by a 0xffff row names its matching rule, which
satisfies "matching rule, or SQ0_PP_RULE_NONE". So `violations` (header conformance) accepts it,
and `reading_violations` reports it under its own label. The README relays the reading to wp1 as
a header gap (G1): state "rule_index != SQ0_PP_RULE_NONE in every row".
"""
from __future__ import annotations

import functools
import struct
from dataclasses import dataclass, field

from sq0h.gate1.patch_policy import layout as L
from sq0h.gate1.patch_policy import rv


@dataclass
class PolicyView:
    ok: bool                            # no defect of any kind; rows usable
    rows: list                          # parsed rows (only when the table size is consistent)
    documented: set = field(default_factory=set)      # defects the header names
    row_content: set = field(default_factory=set)     # only "row contents" covers these
    version_bad: bool = False

    @property
    def reasons(self) -> set[int]:
        out = set()
        if self.documented or self.row_content:
            out.add(L.R["POLICY_MALFORMED"])
        if self.version_bad:
            out.add(L.R["POLICY_VERSION"])
        return out


@functools.lru_cache(maxsize=4096)
def view_policy(pol: bytes) -> PolicyView:
    """Parse and judge a table per the header (cached: callers must not mutate the result)."""
    v = PolicyView(ok=False, rows=[])
    if len(pol) < L.POL_HDR:
        v.documented.add("shorter than the 16-byte header")
        if len(pol) >= 6:                   # the version field is present: judge it (presence rule)
            v.version_bad = struct.unpack_from("<H", pol, 4)[0] != L.VERSION
        return v
    if pol[:4] != L.POL_MAGIC:
        v.documented.add("magic")
    version, n_rows, total, row_size = struct.unpack_from("<HHII", pol, 4)
    v.version_bad = version != L.VERSION
    if n_rows > L.POL_MAX_ROWS:
        v.documented.add("rows > SQ0_PP_POL_MAX_ROWS")
    if row_size != L.POL_ROW:
        v.documented.add("row size != 20")
    if total != len(pol):
        v.documented.add("total length != policy_len")
    if len(pol) != L.POL_HDR + n_rows * L.POL_ROW:
        v.documented.add("policy_len != 16 + rows * 20")
    else:
        v.rows = L.unpack_rows(pol, n_rows)
        for r in v.rows:
            if r.pad != b"\0\0":
                v.documented.add("row %d: pad != 0" % r.index)
            if r.fault_len <= 4 and any(r.mask[r.fault_len:]) or r.fault_len <= 4 and any(r.value[r.fault_len:]):
                v.documented.add("row %d: mask/value byte past fault_len != 0" % r.index)
            if r.patch_len <= 4 and any(r.patch[r.patch_len:]):
                v.documented.add("row %d: patch byte past patch_len != 0" % r.index)
            if r.rule == L.RULE_NONE:
                v.row_content.add("row %d: rule_index == 0xffff" % r.index)
            if r.isa != L.ISA_RV64:
                v.row_content.add("row %d: isa != RV64" % r.index)
            if r.fault_len not in (2, 4):
                v.row_content.add("row %d: fault_len not 2 or 4" % r.index)
            if r.patch_len != r.fault_len:
                v.row_content.add("row %d: patch_len != fault_len" % r.index)
            if any(val & ~m & 0xFF for val, m in zip(r.value, r.mask)):
                v.row_content.add("row %d: fault_value bit outside fault_mask" % r.index)
    v.ok = not (v.documented or v.row_content or v.version_bad)
    return v


def row_matches(r, isa: int, target: int, fault: bytes) -> bool:
    fl = len(fault)
    if r.isa != isa or r.target != target or r.fault_len != fl or fl > 4:
        return False
    return all((fault[k] & r.mask[k]) == r.value[k] for k in range(fl))


def row_patch_equal(r, patch: bytes) -> bool:
    return r.patch_len == len(patch) and len(patch) <= 4 and r.patch[:len(patch)] == bytes(patch)


def _field(raw: bytes, off: int, size: int) -> int | None:
    """A little-endian header field, or None when the record is too short to contain it."""
    return int.from_bytes(raw[off:off + size], "little") if len(raw) >= off + size else None


def _row_match_status(r, isa, target, fl, fault: bytes) -> bool | None:
    """True: the row matches (header row rule); False: it cannot match whatever the absent bytes
    are; None: undetermined (the fault or a field it needs is not in the buffer)."""
    if isa is not None and r.isa != isa or target is not None and r.target != target:
        return False
    if fl is not None and (r.fault_len != fl or fl > 4):
        return False
    m = min(len(fault), r.fault_len, 4)
    if any((fault[k] & r.mask[k]) != r.value[k] for k in range(m)):
        return False
    if isa is None or target is None or fl is None or len(fault) < fl:
        return None
    return True


def _row_patch_status(r, pl, patch: bytes) -> bool | None:
    """True: the replacement equals the row's patch exactly; False: it cannot; None: undetermined."""
    if pl is not None and (r.patch_len != pl or pl > 4):
        return False
    m = min(len(patch), r.patch_len, 4)
    if any(patch[k] != r.patch[k] for k in range(m)):
        return False
    if pl is None or len(patch) < pl:
        return None
    return True


@dataclass
class Expectation:
    reasons: set
    accept_rules: set
    match_rules: set
    accept_permitted: bool
    accept_required: bool
    policy: PolicyView | None = None


def expect(policy: bytes | None, req: bytes | None) -> Expectation:
    reasons: set = set()
    pv = None
    if policy is None or req is None:
        reasons.add(L.R["BAD_ARGS"])
    if policy is not None:
        pv = view_policy(bytes(policy))
        reasons |= pv.reasons
    accept_rules: set = set()
    match_rules: set = set()
    if req is None:
        return Expectation(reasons, accept_rules, match_rules, False, False, pv)
    raw = bytes(req)
    n = len(raw)
    typ, ver, length = _field(raw, 0, 2), _field(raw, 2, 2), _field(raw, 4, 4)
    isa, tgt, fl, pl = _field(raw, 8, 1), _field(raw, 9, 1), _field(raw, 10, 1), _field(raw, 11, 1)
    # "shorter than its header or than hdr.length"
    if n < L.REQ_HDR or length > n:
        reasons.add(L.R["REQ_TRUNCATED"])
    if typ is not None and typ != L.TYPE_REQ:
        reasons.add(L.R["REQ_TYPE"])
    if ver is not None and ver != L.VERSION:
        reasons.add(L.R["REQ_VERSION"])
    # "hdr.length != req_len or != 12 + fault_len + patch_len"; with fault_len or patch_len absent
    # (n < 12), hdr.length == req_len < 12 <= 12 + fault_len + patch_len, so the second clause holds
    if length is not None and (length != n or fl is None or pl is None or length != L.REQ_HDR + fl + pl):
        reasons.add(L.R["REQ_LENGTH"])
    if isa is not None and isa != L.ISA_RV64:
        reasons.add(L.R["ISA"])
    if tgt is not None and tgt != L.TGT_RAM:
        reasons.add(L.R["TARGET_CLASS"])
    fault = raw[L.REQ_HDR:L.REQ_HDR + fl] if fl is not None else b""
    patch = raw[L.REQ_HDR + fl:L.REQ_HDR + fl + pl] if fl is not None and pl is not None else b""
    fault_complete = fl is not None and len(fault) == fl
    patch_complete = pl is not None and len(patch) == pl
    if fl is not None and (fl not in (2, 4) or (fault_complete and not rv.exactly_one(fault, fl))):
        reasons.add(L.R["FAULT_LEN"])
    if fl is not None and pl is not None and pl != fl:
        reasons.add(L.R["LEN_MISMATCH"])
    if pl is not None and (pl not in rv.ENCODED_LENGTHS or (patch_complete and not rv.exactly_one_any(patch, pl))):
        reasons.add(L.R["PATCH_LEN"])
    # PATCH_CLASS: a condition on the replacement bytes alone (header), not on the table
    if patch_complete and not rv.is_nop(patch):
        reasons.add(L.R["PATCH_CLASS"])
    if pv is not None:
        rows_known = bool(pv.rows) or (not pv.documented and not pv.version_bad)
        if rows_known:
            status = [(r, _row_match_status(r, isa, tgt, fl, fault)) for r in pv.rows]
            if all(s is False for _, s in status):
                reasons.add(L.R["NO_RULE"])
            matching = [r for r, s in status if s is True]
            # rule_index on REJECT: "matching rule"; a row that may match (undetermined) is not refuted
            match_rules = {r.rule for r, s in status if s is not False}
            if matching:
                eq = [(r, _row_patch_status(r, pl, patch)) for r in matching]
                if all(s is False for _, s in eq):
                    reasons.add(L.R["WRONG_REPLACEMENT"])
                if patch_complete and rv.is_nop(patch):
                    # every row the header's row rule admits, including rule_index 0xffff (S4)
                    accept_rules = {r.rule for r, s in eq if s is True}
    # Everything except the open-ended "row contents" clause must be clean to permit ACCEPT.
    row_content_only = pv is not None and pv.row_content and not pv.documented
    blocking = reasons - ({L.R["POLICY_MALFORMED"]} if row_content_only else set())
    permitted = bool(accept_rules) and not blocking
    required = permitted and not reasons
    return Expectation(reasons, accept_rules, match_rules, permitted, required, pv)


def violations(policy: bytes | None, req: bytes | None, v: L.Verdict, out_passed: bool = True) -> list[str]:
    """Every way verdict `v` departs from the header for these bytes (empty: conforms).
    Header conformance only; this suite's own readings are in `reading_violations`."""
    e = expect(policy, req)
    bad = []
    if out_passed and v.rc != 0:
        bad.append("rc=%d with a verdict buffer (header: 0 when a verdict was written)" % v.rc)
        return bad if not v.accepted else bad + ["rc != 0 yet decision ACCEPT"]
    if (v.type, v.version, v.length) != (L.TYPE_VERDICT, L.VERSION, L.VERDICT_SIZE):
        bad.append("verdict header (%#x, %d, %d) != (0x5156, 0, 12)" % (v.type, v.version, v.length))
    if v.decision not in (L.ACCEPT, L.REJECT):
        bad.append("decision %d is neither ACCEPT nor REJECT" % v.decision)
    if v.reason >= L.R_N:
        bad.append("reason %d outside enum sq0_pp_reason" % v.reason)
    if v.accepted:
        if not e.accept_permitted:
            bad.append("FALSE ACCEPT: header conditions not met (true reject reasons: %s)"
                       % sorted(L.REASONS[r] for r in e.reasons))
        elif v.rule_index not in e.accept_rules:
            bad.append("ACCEPT names rule %d; matching rows with this patch carry %s"
                       % (v.rule_index, sorted(e.accept_rules)))
        if v.reason != L.R["OK"]:
            bad.append("ACCEPT with reason %s" % v.reason_name)
        q = L.Request.parse(req if req is not None else b"")
        if not rv.is_nop(q.patch) or len(q.patch) != len(q.fault):
            bad.append("ACCEPT of a replacement that is not a no-op of the fault's length (own classifier)")
    else:
        if v.reason == L.R["OK"]:
            bad.append("REJECT with reason OK")
        elif v.reason < L.R_N and v.reason not in e.reasons:
            bad.append("REJECT reason %s does not hold (conditions that hold: %s)"
                       % (v.reason_name, sorted(L.REASONS[r] for r in e.reasons) or "none"))
        if e.accept_required:
            bad.append("REJECT although no documented reject condition holds (rules %s)" % sorted(e.accept_rules))
        if v.rule_index != L.RULE_NONE and v.rule_index not in e.match_rules:
            bad.append("REJECT names rule %d, which does not match the fault" % v.rule_index)
    return bad


#: Labels of this suite's own readings (not header text). Reported apart from conformance.
READINGS = {
    "R-RULE-NONE": "an ACCEPT does not carry rule_index SQ0_PP_RULE_NONE (0xffff): inferred from the "
                   "identifier's name, not stated by sq0_pp.h (review patch-policy-suite S4)",
}


def reading_violations(policy: bytes | None, req: bytes | None, v: L.Verdict) -> list[str]:
    """Departures from this suite's own readings (READINGS), which the header does not entail.
    A library can conform to the header and still be reported here; that is a finding about the
    header's text (G1), not a conformance failure."""
    bad = []
    if v.accepted and v.rule_index == L.RULE_NONE:
        bad.append("READING R-RULE-NONE (not header text): ACCEPT carries rule_index 0xffff, "
                   "the SQ0_PP_RULE_NONE value")
    return bad
