"""Tests for revise.py. Run: python3 -I -m unittest discover -s architecture/governance/trust"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import revise  # noqa: E402


def run(ledger):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(ledger, fh)
    try:
        L = revise.load(fh.name)
    finally:
        os.unlink(fh.name)
    sa, sj, sx = revise.reverify_set(L)
    return sa, sj, sx, revise.beliefs(L, sa, sj)


def chain_ledger(defect_since=None):
    """authority-model.md's direct-revision mutant scenario: ver1 (defective) admits ver2,
    ver2 passes con2. Finding ver1 defective must put con2 in the re-verify set."""
    return {
        "judges": [{"id": "ver1"}, {"id": "ver2", "as_artifact": "ver2-art", "admitted_by": ["a-ver2"]}],
        "artifacts": [{"id": "ver2-art"}, {"id": "con2"}, {"id": "con3"}, {"id": "doc", "derived_from": ["con2"]}],
        "approvals": [
            {"id": "a-ver2", "artifact": "ver2-art", "judge": "ver1", "date": "2026-11-30", "scope": ["specification"], "outcome": "pass"},
            {"id": "a-con2", "artifact": "con2", "judge": "ver2", "date": "2026-12-01", "scope": ["specification"], "outcome": "pass"},
            {"id": "a-con3", "artifact": "con3", "judge": "ver1", "date": "2026-11-29", "scope": ["toolchain"], "outcome": "pass"},
        ],
        "defects": [{"id": "d1", "judge": "ver1", "classes": ["specification"], "since": defect_since,
                     "found": "2026-12-02", "miss_after": 0.95}],
    }


class Revise(unittest.TestCase):
    def test_transitive_chain(self):
        sa, sj, sx, _ = run(chain_ledger())
        self.assertIn("a-ver2", sa)                 # direct
        self.assertIn("ver2", sj)                   # admitted on a suspect approval
        self.assertIn("a-con2", sa)                 # passed by an admitted judge
        self.assertTrue(sa["a-con2"].startswith("admitted"))
        self.assertIn("doc", sx)                    # derived from a suspect artifact
        self.assertNotIn("a-con3", sa)              # scope outside the defect's classes

    def test_since_excludes_older_approvals(self):
        sa, _, _, _ = run(chain_ledger(defect_since="2026-12-01"))
        self.assertNotIn("a-ver2", sa)
        self.assertNotIn("a-con2", sa)              # nothing admitted ver2 on a suspect approval

    def test_unscoped_approval_is_included(self):
        L = chain_ledger()
        L["approvals"][2]["scope"] = []
        sa, _, _, _ = run(L)
        self.assertIn("a-con3", sa)

    def test_belief_rises_for_suspect_and_not_for_others(self):
        _, _, _, bel = run(chain_ledger())
        b, a = bel["con2"]
        self.assertGreater(a, b)
        b3, a3 = bel["con3"]
        self.assertAlmostEqual(b3, a3)

    def test_fail_is_never_suspect(self):
        L = chain_ledger()
        L["approvals"][0]["outcome"] = "fail"
        sa, sj, _, _ = run(L)
        self.assertNotIn("a-ver2", sa)
        self.assertNotIn("ver2", sj)

    def test_common_cause_passes_count_once(self):
        base = {
            "judges": [{"id": "j1"}, {"id": "j2"}],
            "artifacts": [{"id": "x", "prior_bad": 0.5}],
            "approvals": [{"id": "p1", "artifact": "x", "judge": "j1", "outcome": "pass"},
                          {"id": "p2", "artifact": "x", "judge": "j2", "outcome": "pass"}],
            "defects": [],
        }
        _, _, _, bel_indep = run(base)
        shared = dict(base, common_cause=[{"judges": ["j1", "j2"], "classes": ["authorship"]}])
        _, _, _, bel_shared = run(shared)
        one = dict(base, approvals=base["approvals"][:1])
        _, _, _, bel_one = run(one)
        self.assertLess(bel_indep["x"][0], bel_shared["x"][0])   # two independent passes are worth more
        self.assertAlmostEqual(bel_shared["x"][0], bel_one["x"][0])  # two correlated passes are worth one

    def test_fail_raises_belief_in_bad(self):
        L = {"judges": [{"id": "j"}, {"id": "k"}], "artifacts": [{"id": "x"}],
             "approvals": [{"id": "p", "artifact": "x", "judge": "j", "outcome": "pass"},
                           {"id": "f", "artifact": "x", "judge": "k", "outcome": "fail"}], "defects": []}
        _, _, _, bel = run(L)
        L2 = dict(L, approvals=L["approvals"][:1])
        _, _, _, bel2 = run(L2)
        self.assertGreater(bel["x"][0], bel2["x"][0])
        # closed form: odds = .3/.7 * (.2/.95) * (.8/.05)
        odds = 0.3 / 0.7 * (0.2 / 0.95) * (0.8 / 0.05)
        self.assertAlmostEqual(bel["x"][0], odds / (1 + odds))

    def test_posterior_matches_closed_form(self):
        # One judge, miss 0.2, false alarm 0.05, prior 0.3: P(bad|pass) = .3*.2 / (.3*.2 + .7*.95)
        L = {"judges": [{"id": "j"}], "artifacts": [{"id": "x"}],
             "approvals": [{"id": "p", "artifact": "x", "judge": "j", "outcome": "pass"}], "defects": []}
        _, _, _, bel = run(L)
        self.assertAlmostEqual(bel["x"][0], 0.06 / (0.06 + 0.665))


if __name__ == "__main__":
    unittest.main()
