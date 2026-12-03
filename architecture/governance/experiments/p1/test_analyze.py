"""Tests of analyze.py on synthetic data, written before any real data exists."""
import random
import unittest

import analyze as A

# The preregistered analysis uses 10,000 resamples; the tests use fewer to run quickly.
A.B_RESAMPLES = 300


def synth(n, miss_prob_fn, seed=1, origin="synthetic"):
    """miss_prob_fn(item_index, cond) -> probability of a miss, drawn independently."""
    rng = random.Random(seed)
    recs = []
    for i in range(n):
        for c in A.CONDS:
            m = rng.random() < miss_prob_fn(i, c)
            recs.append({"item": "s%03d" % i, "kind": "seeded", "origin": origin, "cls": "C%d" % (1 + i % 9),
                         "cond": c, "void": False, "caught": not m, "loc_only": not m, "verdict_detect": True})
    return recs


class TestWilson(unittest.TestCase):
    def test_known_value(self):
        p, lo, hi = A.wilson(8, 10)
        self.assertAlmostEqual(lo, 0.4902, places=3)
        self.assertAlmostEqual(hi, 0.9433, places=3)

    def test_bounds(self):
        self.assertEqual(A.wilson(0, 10)[1], 0.0)
        self.assertEqual(A.wilson(10, 10)[2], 1.0)
        self.assertEqual(A.wilson(0, 0), (None, None, None))


class TestKappaPhi(unittest.TestCase):
    def test_kappa(self):
        self.assertAlmostEqual(A.cohen_kappa([1, 0, 1, 0], [1, 0, 1, 0]), 1.0)
        self.assertAlmostEqual(A.cohen_kappa([1, 1, 0, 0], [1, 0, 1, 0]), 0.0)

    def test_phi(self):
        self.assertAlmostEqual(A.phi([1, 1, 0, 0], [1, 1, 0, 0]), 1.0)
        self.assertAlmostEqual(A.phi([1, 1, 0, 0], [0, 0, 1, 1]), -1.0)


class TestCoMiss(unittest.TestCase):
    def test_independent_homogeneous(self):
        # Independent reviewers, equal difficulty: co-miss close to the product of marginals.
        out = A.analyse(synth(3000, lambda i, c: 0.3))
        for v in out["P3_pairs"].values():
            self.assertAlmostEqual(v["comiss"], v["product_of_marginals"], delta=0.02)

    def test_identical_reviewers(self):
        # Reviewers that always agree: co-miss equals the marginal miss rate.
        rng = random.Random(7)
        hard = [rng.random() < 0.3 for _ in range(500)]
        out = A.analyse(synth(500, lambda i, c: 1.0 if hard[i] else 0.0))
        for v in out["P3_pairs"].values():
            self.assertAlmostEqual(v["comiss"], sum(hard) / 500)
        self.assertEqual(out["P2_joint_miss"]["rescue_rate_by_B_or_C"], 0.0)

    def test_difficulty_confound(self):
        # Reviewers independent GIVEN the item, but items differ in difficulty:
        # co-miss exceeds the product of marginals. This is why PREREGISTRATION.md
        # section 8 says excess co-miss alone is not evidence of a shared blind spot.
        rng = random.Random(3)
        diff = [0.9 if rng.random() < 0.25 else 0.1 for _ in range(1500)]
        out = A.analyse(synth(1500, lambda i, c: diff[i], seed=5))
        for v in out["P3_pairs"].values():
            self.assertGreater(v["comiss"] - v["product_of_marginals"], 0.05)
        self.assertEqual(out["predictions"]["H-a"], "supported")

    def test_replicate_reference(self):
        # C is a different reviewer (independent of the item's difficulty); A and D share it.
        rng = random.Random(11)
        diff = [0.9 if rng.random() < 0.25 else 0.05 for _ in range(1500)]
        out = A.analyse(synth(1500, lambda i, c: 0.27 if c == "C" else diff[i], seed=13))
        d = out["P3_differences"]["comiss(A,C)-comiss(A,D)"]
        self.assertLess(d["boot95"][1], 0)  # A-C co-miss reliably below the replicate pair's
        self.assertEqual(out["predictions"]["H-b"], "not supported")

    def test_incomplete_items_excluded(self):
        recs = synth(10, lambda i, c: 0.5)
        recs[0]["void"] = True
        out = A.analyse(recs)
        self.assertEqual(out["n_seeded_complete"], 9)
        self.assertEqual(out["excluded_seeded_items"], ["s000"])

    def test_ceiling_flag(self):
        out = A.analyse(synth(100, lambda i, c: 0.0))
        self.assertTrue(all(v["ceiling_or_floor"] for v in out["P1_catch"].values()))


if __name__ == "__main__":
    unittest.main()
