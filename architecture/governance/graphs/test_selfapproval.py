"""Tests for selfapproval.py. Run: python3 -I -m unittest discover -s architecture/governance/graphs"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import selfapproval as sa  # noqa: E402


def graph(nodes, edges, judgments):
    return {"nodes": [{"id": i, "kind": k, "label": i, **({"carries": c} if c else {})} for i, k, c in nodes],
            "edges": [{"src": s, "dst": d, "rel": r, "evidence": "t", "class": "reasoned"} for s, d, r in edges],
            "judgments": [{"id": i, "judge": j, "artifact": a, "proposer": p, "check": "t"} for i, j, a, p in judgments]}


class SelfApproval(unittest.TestCase):
    def run_graph(self, g):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(g, fh)
        try:
            return sa.analyse(sa.load(fh.name))
        finally:
            os.unlink(fh.name)

    def test_independent_when_nothing_shared(self):
        g = graph([("P", "role", None), ("J", "role", None), ("A", "artifact", None)],
                  [("P", "A", "authors"), ("J", "A", "judges")], [("j1", "J", "A", "P")])
        r = self.run_graph(g)[0]
        self.assertEqual(r["cycles"], [])
        # No node carries any class, so nothing is modelled: absence of a cause is not evidence.
        self.assertTrue(all(v == "not-modelled" for v in r["per_class"].values()))
        g["nodes"].append({"id": "M", "kind": "cause", "label": "M", "carries": ["authorship"]})
        r = self.run_graph(g)[0]
        self.assertEqual(r["per_class"]["authorship"], "no-shared-cause-found")

    def test_trusted_mediator_breaks_governance_loop(self):
        # P reports to the owner, the owner writes the doc the judge reads: not a cycle if the
        # owner is a trusted mediator; a cycle otherwise.
        g = graph([("P", "role", None), ("J", "role", None), ("A", "artifact", None), ("O", "role", None),
                   ("R", "artifact", None), ("D", "artifact", None)],
                  [("P", "A", "authors"), ("P", "R", "authors"), ("R", "O", "supplies_input"),
                   ("O", "D", "authors"), ("D", "J", "reads"), ("J", "A", "judges")],
                  [("j1", "J", "A", "P"), ("j2", "O", "A", "P")])
        self.assertTrue(self.run_graph(g)[0]["cycles"])
        g["trusted_mediators"] = ["O"]
        res = self.run_graph(g)
        self.assertEqual(res[0]["cycles"], [])
        self.assertTrue(res[1]["cycles"])           # the owner as judge still reads P's own report

    def test_proposer_writes_judges_input_is_a_cycle(self):
        # The judged party supplies the judge's inputs: a cycle.
        g = graph([("P", "role", None), ("J", "role", None), ("A", "artifact", None), ("H", "artifact", None)],
                  [("P", "A", "authors"), ("P", "H", "authors"), ("H", "J", "supplies_input"), ("J", "A", "judges")],
                  [("j1", "J", "A", "P")])
        r = self.run_graph(g)[0]
        self.assertTrue(r["cycles"])
        self.assertEqual(r["cycles"][0]["from"], "P")
        self.assertTrue(all(v == "cycle" for v in r["per_class"].values()))

    def test_artifact_feeding_judge_is_a_cycle(self):
        g = graph([("P", "role", None), ("J", "role", None), ("A", "artifact", None)],
                  [("P", "A", "authors"), ("A", "J", "supplies_input"), ("J", "A", "judges")], [("j1", "J", "A", "P")])
        self.assertTrue(self.run_graph(g)[0]["cycles"])

    def test_common_cause_only_in_its_classes(self):
        g = graph([("P", "role", None), ("J", "role", None), ("A", "artifact", None),
                   ("M", "cause", ["authorship"]), ("S", "cause", ["specification"])],
                  [("M", "P", "instance_of"), ("M", "J", "instance_of"), ("S", "P", "reads"),
                   ("P", "A", "authors"), ("J", "A", "judges")],
                  [("j1", "J", "A", "P")])
        r = self.run_graph(g)[0]
        self.assertEqual(r["cycles"], [])
        self.assertEqual(r["per_class"]["authorship"], "common-cause")
        self.assertEqual(r["per_class"]["specification"], "no-shared-cause-found")  # only P reads S
        self.assertEqual(r["common_causes"], {"authorship": ["M"]})

    def test_indirect_common_cause(self):
        # A cause two hops up still counts: prompt text -> session -> artifact the judge reads.
        g = graph([("P", "role", None), ("J", "role", None), ("A", "artifact", None), ("X", "artifact", None),
                   ("C", "cause", ["assumption"])],
                  [("C", "P", "reads"), ("C", "X", "derives"), ("X", "J", "reads"), ("P", "A", "authors"),
                   ("J", "A", "judges")],
                  [("j1", "J", "A", "P")])
        r = self.run_graph(g)[0]
        self.assertEqual(r["per_class"]["assumption"], "common-cause")

    def test_unknown_node_rejected(self):
        g = graph([("P", "role", None)], [("P", "Q", "authors")], [])
        with self.assertRaises(SystemExit):
            self.run_graph(g)

    def test_judges_edge_is_not_influence(self):
        # A judgment alone must not make the judge an influence on the proposer (no spurious cycle).
        g = graph([("P", "role", None), ("J", "role", None), ("A", "artifact", None)],
                  [("P", "A", "authors"), ("J", "A", "judges"), ("J", "P", "judges")], [("j1", "J", "A", "P")])
        self.assertEqual(self.run_graph(g)[0]["cycles"], [])


if __name__ == "__main__":
    unittest.main()
