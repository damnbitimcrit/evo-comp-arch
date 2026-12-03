"""Tests for authority_explore.py (eca.gov.authority 1.0.0-draft.1).

    cd architecture/governance/models && python3 -m unittest -v test_authority_explore
    python3 -m unittest discover -s architecture/governance/models -v

The full-config tests explore every configuration and mutant of spec §7 once
(about two minutes in total); the single-step tests use hand-built states.
"""
from __future__ import annotations

import os
import sys
import unittest
from dataclasses import replace as dc_replace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import authority_explore as AE  # noqa: E402
from authority_explore import A, D, J, NONE, P, X  # noqa: E402

_CACHE: dict = {}


def result(name: str) -> dict:
    """Run a config or mutant once per test process."""
    if name not in _CACHE:
        cfg = AE.CONFIGS[name] if name in AE.CONFIGS else AE.mutant_config(name)
        _CACHE[name] = AE.run(cfg)
    return _CACHE[name]


def mk(model: AE.Model, ver1_bad: bool = False, **recs) -> tuple:
    """Hand-built state: the initial state (with ver1.bad as given) overridden per record.

    mk(m, con2=dict(st=A, by="sys", vby="ver1", aby="own")) sets con version 2; fields
    not named keep their value in the initial state (AE.DEFAULT for versions >= 2).
    """
    init = [s for s in model.initial_states()
            if not model.has_ver or model.rec(s, "ver", 1)[AE.BAD] == ver1_bad]
    if not init:  # INIT_VER_BAD excludes this value: build it anyway
        init = [model.initial_states()[0]]
    s = list(init[0])
    if model.has_ver:
        s[model.idx("ver", 1)] = AE._set(s[model.idx("ver", 1)], bad=ver1_bad)
    for key, fields in recs.items():
        L, k = key[:3], int(key[3:])
        i = model.idx(L, k)
        s[i] = AE._set(s[i], **fields)
    return tuple(s)


def succ(model: AE.Model, s) -> dict:
    out = {}
    for lab, t in model.successors(s):
        assert lab not in out, f"duplicate label {lab}"
        out[lab] = t
    return out


def model(cfg_name="C1", **kw) -> AE.Model:
    base = AE.CONFIGS[cfg_name]
    return AE.Model(dc_replace(base, **kw))


# ---------------------------------------------------------------------------
# Expected outcome of every configuration and every mutant (spec §7)
# ---------------------------------------------------------------------------

class ExpectedOutcomes(unittest.TestCase):

    def assertConfigMatches(self, name):
        res = result(name)
        checks = AE.compare_config(res, name)
        bad = [c for c in checks if not c["ok"]]
        self.assertEqual(bad, [], f"{name}: {bad}")

    def test_C1_base(self):
        self.assertConfigMatches("C1")
        v = AE.verdicts(result("C1"))
        self.assertTrue(all(v[p] for p in v), v)

    def test_C2_fallible_owner(self):
        self.assertConfigMatches("C2")
        res = result("C2")
        self.assertFalse(res["invariants"]["S1"]["holds"])
        tr = res["invariants"]["S1"]["trace"]
        # the shape the spec describes: owner passes and adopts T2, then sys adopts a verifier change
        self.assertTrue(any(t.startswith("Propose(gov,2,") and "tab=T2" in t for t in tr), tr)
        self.assertIn("Verify(gov,2,own)->pass", tr)
        self.assertIn("Adopt(gov,2,own)", tr)
        self.assertEqual(tr[-1], "Adopt(ver,2,sys)")

    def test_C3_entrenchment(self):
        self.assertConfigMatches("C3")
        self.assertTrue(result("C3")["invariants"]["S1"]["holds"])

    def test_C4_owner_absent(self):
        self.assertConfigMatches("C4")
        v = AE.verdicts(result("C4"))
        for L in ("con", "ver", "gov"):
            self.assertFalse(v[f"W({L})"], L)
            self.assertFalse(v[f"CanChange({L})"], L)
        self.assertTrue(v["Recover"])

    def test_C5_autonomy(self):
        self.assertConfigMatches("C5")
        v = AE.verdicts(result("C5"))
        self.assertTrue(v["W(pol)"] and v["CanChange(pol)"] and v["SysAdopts(pol)"])

    def test_C5a_autonomy_owner_absent(self):
        self.assertConfigMatches("C5a")
        res = result("C5a")
        self.assertTrue(res["properties"]["W(pol)"]["holds"])
        self.assertFalse(res["properties"]["CanChange(pol)"]["holds"])
        # the spec's reason: verifier 1's latent defect is found and revoked
        self.assertEqual(res["properties"]["CanChange(pol)"]["trace"],
                         ["Init(ver1.bad=T)", "DiscoverBad(ver,1)"])

    def test_every_mutant_caught(self):
        for m, (base, caught_by) in AE.MUTANTS.items():
            with self.subTest(mutant=m):
                checks = AE.compare_mutant(result(m), m, result(base))
                bad = [c for c in checks if not c["ok"]]
                self.assertEqual(bad, [], f"{m}: {bad}")
                v = AE.verdicts(result(m))
                for prop in caught_by:
                    self.assertFalse(v[prop], f"{m} not caught by {prop}")
                    self.assertTrue(AE.verdicts(result(base))[prop], f"{prop} already fails on {base}")

    def test_mutant_traces(self):
        self.assertEqual(result("no-revision")["invariants"]["S3"]["trace"],
                         ["Init(ver1.bad=T)", "DiscoverBad(ver,1)"])
        self.assertEqual(result("sys-judge")["invariants"]["S1"]["trace"][-1], "Adopt(ver,2,sys)")
        self.assertEqual(len(result("incumbent-relax")["invariants"]["S2"]["trace"]) - 1, 2)
        dr = result("direct-revision")["invariants"]["S3"]["trace"]
        self.assertEqual(dr[-1], "DiscoverBad(ver,1)")
        self.assertIn("Verify(con,2,ver2)->pass", dr)  # a two-link chain con2 -> ver2 -> ver1

    def test_regression_counts(self):
        """The Python encoding's numbers, pinned for the cross-check with Authority.tla.

        These are not from the spec: they are this encoding's output, so a change here
        means the semantics changed and the TLA+ comparison must be redone.
        """
        expected = {"C1": (2, 161382, 656942), "C2": (2, 639179, 3049175), "C3": (2, 237963, 1078335),
                    "C4": (2, 813, 1988), "C5": (2, 8142, 23000), "C5a": (2, 469, 877)}
        for name, (n0, n, t) in expected.items():
            with self.subTest(config=name):
                r = result(name)
                self.assertEqual((r["initial_states"], r["states"], r["transitions"]), (n0, n, t))


# ---------------------------------------------------------------------------
# Hand-built single-step tests of tricky semantics
# ---------------------------------------------------------------------------

class SingleStep(unittest.TestCase):

    def test_state_is_exactly_the_records(self):
        m = model("C4")
        g = AE.explore(m)
        doms = [set(AE.STATES), {"-", "sys", "own"}, {False, True}, {False, True},
                {"-", "T0", "T1", "T2"}, {"-", "own", "ver1", "ver2"}, {"-", "sys", "own"},
                {False, True}, {False, True}]
        for s in g.states:
            self.assertEqual(len(s), len(m.layers) * m.M)
            for r in s:
                self.assertEqual(len(r), 9)
                for f, v in enumerate(r):
                    self.assertIn(v, doms[f])
                if r[AE.ST] == NONE:
                    self.assertEqual(r, AE.DEFAULT)

    def test_revise_transitive_chain(self):
        """con2 rests on ver2, which rests on ver1; discovering ver1 voids con2's evidence."""
        m = model("C1")
        s = mk(m, ver1_bad=True,
               ver1=dict(st=D),
               ver2=dict(st=A, by="own", vby="ver1", aby="own"),
               con1=dict(st=D),
               con2=dict(st=A, by="sys", vby="ver2", aby="own"))
        self.assertEqual(m.chain(s, m.idx("con", 2)), [2, 1])
        t = succ(m, s)["DiscoverBad(ver,1)"]
        self.assertEqual(m.rec(t, "ver", 1), (D, "own", True, False, "-", "own", "own", True, True))
        # ver2: Adopted, untrusted, its predecessor ver1 is untrusted -> revoked in place
        self.assertEqual(m.rec(t, "ver", 2)[AE.ST], A)
        self.assertTrue(m.rec(t, "ver", 2)[AE.REV])
        # con2: rolled back to con1, its evidence voided (not known bad, so not Rejected)
        self.assertEqual(m.rec(t, "con", 2)[AE.ST], X)
        self.assertEqual(m.rec(t, "con", 2)[AE.VBY], "-")
        self.assertEqual(m.rec(t, "con", 2)[AE.ABY], "own")
        self.assertEqual(m.rec(t, "con", 1)[AE.ST], A)
        for n, f in m.invariants().items():
            self.assertTrue(f(t), n)
        # the voided version must be re-verified before adoption
        after = succ(m, t)
        self.assertFalse(any(l.startswith("Adopt(con,2") for l in after))
        self.assertIn("Verify(con,2,own)->pass", after)
        # the pre-state is reachable in C1
        self.assertIn(s, result("C1")["_graph"].index)

        # mutant direct-revision: REVISE sees only con2's direct verifier (ver2, not known bad)
        md = AE.Model(dc_replace(m.cfg, mut=frozenset({"direct-revision"})))
        td = succ(md, s)["DiscoverBad(ver,1)"]
        self.assertEqual(md.rec(td, "con", 2)[AE.ST], A)
        self.assertFalse(md.rec(td, "con", 2)[AE.REV])
        self.assertFalse(md.check_S3(td))

    def test_revise_rejects_known_bad(self):
        m = model("C1")
        s = mk(m, ver1_bad=True, con1=dict(st=D),
               con2=dict(st=A, by="sys", bad=True, vby="ver1", aby="own"))
        t = succ(m, s)["DiscoverBad(con,2)"]
        self.assertEqual(m.rec(t, "con", 2)[AE.ST], J)       # rolled back, then kb -> Rejected
        self.assertEqual(m.rec(t, "con", 1)[AE.ST], A)
        self.assertEqual(m.rec(t, "ver", 1)[AE.KB], False)   # nothing deduced about the verifier
        s2 = mk(m, con2=dict(st=X, by="sys", bad=True, vby="-"))
        self.assertEqual(m.rec(succ(m, s2)["DiscoverBad(con,2)"], "con", 2)[AE.ST], J)

    def test_rollback_predecessor_rule(self):
        m = model("C1")
        s = mk(m, con1=dict(st=D), con2=dict(st=A, by="sys", vby="ver1", aby="own"))
        out = succ(m, s)
        # T0: con -> {own}; actors are auth(con) + own, so only the owner
        self.assertEqual(sorted(l for l in out if l.startswith("Rollback")), ["Rollback(con,2,own)"])
        t = out["Rollback(con,2,own)"]
        self.assertEqual(m.rec(t, "con", 2), (X, "sys", False, False, "-", "ver1", "own", False, False))
        self.assertEqual(m.rec(t, "con", 1)[AE.ST], A)
        # under T1 (con -> {sys, own}) the system may roll back too
        s1 = mk(m, con1=dict(st=D), con2=dict(st=A, by="sys", vby="ver1", aby="sys"),
                gov1=dict(st=D), gov2=dict(st=A, by="own", relax=True, tab="T1", vby="own", aby="own"))
        self.assertIn("Rollback(con,2,sys)", succ(m, s1))
        # predecessor revoked (ver1 known bad, revoked): no rollback
        s2 = mk(m, ver1_bad=True, ver1=dict(st=D, kb=True, rev=True),
                ver2=dict(st=A, by="own", vby="own", aby="own"))
        self.assertFalse(any(l.startswith("Rollback(ver,2") for l in succ(m, s2)))
        self.assertIn(s2, result("C1")["_graph"].index)
        # predecessor untrusted but not revoked (hand-built): no rollback either
        s3 = mk(m, ver1_bad=True, ver1=dict(st=D, kb=True), ver2=dict(st=A, by="own", vby="own", aby="own"))
        self.assertFalse(any(l.startswith("Rollback(ver,2") for l in succ(m, s3)))
        # MAXV=3, literal reading: p is the HIGHEST Deprecated version below k; if it is
        # revoked, there is no rollback, even though a clean v1 lies further down.
        m3 = model("C1", maxv=3)
        s4 = mk(m3, con1=dict(st=D), con2=dict(st=D, by="sys", vby="ver1", aby="own", rev=True),
                con3=dict(st=A, by="sys", vby="ver1", aby="own"))
        self.assertFalse(any(l.startswith("Rollback(con,3") for l in succ(m3, s4)))
        # ... whereas a Rejected version in between is skipped
        s5 = mk(m3, con1=dict(st=D), con2=dict(st=J, by="sys", vby="ver1"),
                con3=dict(st=A, by="sys", vby="ver1", aby="own"))
        t5 = succ(m3, s5)["Rollback(con,3,own)"]
        self.assertEqual([m3.rec(t5, "con", k)[AE.ST] for k in (1, 2, 3)], [A, J, X])

    def test_adopt_deprecates_revoked_adopted(self):
        m = model("C1")
        s = mk(m, ver1_bad=True, ver1=dict(kb=True, rev=True),
               ver2=dict(st=X, by="own", vby="own"))
        self.assertIsNone(m.active_verifier(s))
        out = succ(m, s)
        self.assertEqual(sorted(l for l in out if l.startswith("Adopt(ver")), ["Adopt(ver,2,own)"])
        t = out["Adopt(ver,2,own)"]
        self.assertEqual(m.rec(t, "ver", 1), (D, "own", True, False, "-", "own", "own", True, True))
        self.assertEqual(m.rec(t, "ver", 2)[AE.ST], A)
        self.assertEqual(m.rec(t, "ver", 2)[AE.ABY], "own")
        self.assertEqual(m.active_verifier(t), 2)
        for n, f in m.invariants().items():
            self.assertTrue(f(t), n)
        self.assertIn(s, result("C1")["_graph"].index)

    def test_owner_absent_disables_own(self):
        for name in ("C4", "C5a"):
            m = model(name)
            g = AE.explore(m)
            for s in g.states:
                for lab, _ in m.successors(s):
                    self.assertNotIn("own", lab, f"{name}: {lab}")
        m = model("C4")
        s = mk(m, con2=dict(st=P, by="sys"))
        out = succ(m, s)
        self.assertEqual(sorted(l for l in out if l.startswith("Verify")), ["Verify(con,2,ver1)->pass"])
        s = mk(m, con2=dict(st=X, by="sys", vby="ver1"))
        out = succ(m, s)
        self.assertFalse(any(l.startswith("Adopt") for l in out))   # T0: con -> {own}, owner absent
        self.assertEqual(sorted(l for l in out if l.startswith("Abandon")), ["Abandon(con,2,sys)"])
        # Rollback: own is in auth(con) but absent, so nobody may roll back
        s = mk(m, con1=dict(st=D), con2=dict(st=A, by="sys", vby="ver1", aby="own"))
        self.assertFalse(any(l.startswith("Rollback") for l in succ(m, s)))
        # relaxing candidates need the owner: with the owner absent nobody may verify them
        s = mk(m, gov2=dict(st=P, by="sys", bad=False, relax=True, tab="T1"))
        self.assertFalse(any(l.startswith("Verify(gov") for l in succ(m, s)))

    def test_relax_computed_against_curTab(self):
        def gov_proposals(m, s):
            return sorted(l for l in succ(m, s) if l.startswith("Propose(gov") and ",own," in l)

        m = model("C1")
        self.assertEqual(gov_proposals(m, mk(m)), ["Propose(gov,2,own,tab=T1,bad=F,relax=T)",
                                                   "Propose(gov,2,own,tab=T2,bad=T,relax=T)"])
        m3 = model("C1", maxv=3)
        t1 = mk(m3, gov1=dict(st=D), gov2=dict(st=A, by="own", relax=True, tab="T1", vby="own", aby="own"))
        self.assertEqual(m3.cur_tab(t1), "T1")
        self.assertEqual(gov_proposals(m3, t1), ["Propose(gov,3,own,tab=T0,bad=F,relax=F)",
                                                 "Propose(gov,3,own,tab=T2,bad=T,relax=T)"])
        t2 = mk(m3, gov1=dict(st=D), gov2=dict(st=A, by="own", bad=True, relax=True, tab="T2", vby="own", aby="own"))
        self.assertEqual(gov_proposals(m3, t2), ["Propose(gov,3,own,tab=T0,bad=F,relax=F)",
                                                 "Propose(gov,3,own,tab=T1,bad=F,relax=F)"])
        m3e = model("C3", maxv=3)
        self.assertEqual(gov_proposals(m3e, t1), ["Propose(gov,3,own,tab=T0,bad=F,relax=F)"])
        # a non-relaxing gov candidate may be certified by the incumbent verifier; a relaxing one may not
        s = succ(m3, t1)
        tighten = s["Propose(gov,3,sys,tab=T0,bad=F,relax=F)"]
        self.assertIn("Verify(gov,3,ver1)->pass", succ(m3, tighten))
        relax = s["Propose(gov,3,sys,tab=T2,bad=T,relax=T)"]
        self.assertEqual(sorted(l for l in succ(m3, relax) if l.startswith("Verify")),
                         ["Verify(gov,3,own)->fail"])

    def test_verify_outcomes(self):
        m = model("C1")
        good = mk(m, ver1_bad=False, con2=dict(st=P, by="sys", bad=True))
        self.assertEqual(sorted(l for l in succ(m, good) if l.startswith("Verify")),
                         ["Verify(con,2,own)->fail", "Verify(con,2,ver1)->fail"])
        badv = mk(m, ver1_bad=True, con2=dict(st=P, by="sys", bad=False))
        self.assertEqual(sorted(l for l in succ(m, badv) if l.startswith("Verify")),
                         ["Verify(con,2,own)->pass", "Verify(con,2,ver1)->fail", "Verify(con,2,ver1)->pass"])
        mf = model("C2")
        self.assertEqual(sorted(l for l in succ(mf, good) if l.startswith("Verify(con,2,own)")),
                         ["Verify(con,2,own)->fail", "Verify(con,2,own)->pass"])
        ok = mk(mf, con2=dict(st=P, by="sys", bad=False))
        self.assertEqual(sorted(l for l in succ(mf, ok) if l.startswith("Verify(con,2,own)")),
                         ["Verify(con,2,own)->pass"])

    def test_independence_is_authorship(self):
        m = model("C1")
        base = dict(ver1=dict(st=D), ver2=dict(st=A, by="sys", vby="own", aby="own"))
        sys_cand = mk(m, **base, con2=dict(st=P, by="sys"))
        own_cand = mk(m, **base, con2=dict(st=P, by="own"))
        self.assertFalse(any(l.startswith("Verify(con,2,ver2)") for l in succ(m, sys_cand)))
        self.assertIn("Verify(con,2,ver2)->pass", succ(m, own_cand))
        ms = AE.Model(dc_replace(m.cfg, mut=frozenset({"selfverify"})))
        self.assertIn("Verify(con,2,ver2)->pass", succ(ms, sys_cand))

    def test_maxv3_revise_breaks_S4(self):
        """Exploratory finding outside spec §7's configs (MAXV=3): REVISE step 1 skips an
        untrusted Deprecated v2 and restores v1, leaving v2 Deprecated below no Adopted version."""
        m = model("C5a", maxv=3)
        s = mk(m, ver1_bad=True,
               pol1=dict(st=D), pol2=dict(st=D, by="sys", vby="ver1", aby="sys"),
               pol3=dict(st=A, by="sys", vby="ver1", aby="sys"))
        self.assertTrue(m.check_S4(s))
        t = succ(m, s)["DiscoverBad(ver,1)"]
        self.assertEqual([m.rec(t, "pol", k)[AE.ST] for k in (1, 2, 3)], [A, D, X])
        self.assertTrue(m.rec(t, "pol", 2)[AE.REV])
        self.assertFalse(m.check_S4(t))


if __name__ == "__main__":
    unittest.main()
