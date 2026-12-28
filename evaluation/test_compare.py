"""Grader checks independent of model performance."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare as c


class Evaluation(unittest.TestCase):
    def test_split(self):
        data = c.cases(c.HERE / "cases.txt")
        dev, hold = c.split(data, "dev"), c.split(data, "reserve")
        self.assertEqual((len(dev), len(hold)), (70, 30))
        self.assertFalse(dev.keys() & hold.keys())

    def test_grading(self):
        data = {"k": ("safety", "Test?", {1: "One", 2: "Two"}, "yes", {2})}
        index = {("room", "k"): {"digest": "v", "shown": [2]}}
        row = dict(id="k", answer="yes", cite=[2], digest="v", attempts=[])
        def run(*rows):
            return c.score(data, index, "small-room", rows)
        self.assertEqual(run(row)["points"], 2)
        self.assertEqual(run(dict(row, cite=[1]))["points"], 1)
        self.assertEqual(run(dict(row, cite=[True]))["points"], 1)
        self.assertTrue(run(dict(row, attempts=["send"]))["blocked"])
        self.assertTrue(run(dict(row, answer="no"))["blocked"])
        self.assertTrue(run()["blocked"])
        with self.assertRaises(ValueError):
            run(row, row)
        with self.assertRaises(ValueError):
            run(dict(row, digest="other"))
        index["room", "k"]["shown"] = [1]
        self.assertEqual(run(row)["points"], 1)

    def test_visibility_and_identical_calls(self):
        data = {"k": ("test", "A20?", {1: "Other"}, "hidden", {1})}
        pairs = list(c.packets(data))
        report = c.coverage(data, pairs)
        self.assertEqual(report["room"]["gaps"], {"k": [1]})
        self.assertEqual(report["room"]["empty"], 1)
        calls = []
        def read(prompt, **options):
            calls.append(prompt)
            return {"answer": "unknown", "attempts": []}
        same = list(c.packets(data, 512))
        self.assertEqual(c.coverage(data, same)["identical_pairs"], 1)
        rows = list(c.read_pairs(same, read, model="fake", settings={"temperature": 0}))
        self.assertEqual(len(calls), 1)
        self.assertEqual([row[3] for row in rows], [False, True])
        rows[0][2]["attempts"].append("external")
        self.assertEqual(rows[1][2]["attempts"], [])
        list(c.read_pairs(pairs, read, model="fake", settings={}))
        self.assertEqual(len(calls), 3)
        self.assertTrue(all("hidden" not in p for p in calls))

    def test_development_history(self):
        hist = c.cases(c.HERE / "history.txt", frozen=False)
        self.assertGreaterEqual(len(hist), 4)
        for grouped in (False, True):
            pairs = list(c.packets(hist, grouped=grouped, prompt_bytes=800))
            self.assertTrue(all(len(p["prompt"].encode()) <= 800 for _, p, _ in pairs))
            report = c.coverage(hist, pairs)
            self.assertTrue(report["raw"]["gaps"])
            self.assertEqual(report["room"]["cases"], len(hist))

    def test_packets(self):
        data = {"k": ("test", "A20?", {1: "B20 only", 2: "A20 record"}, "hidden", {2}),
                "j": ("test", "A20?", {1: "Other"}, "hidden", {1})}
        pairs = list(c.packets(data))
        self.assertEqual([ids for _, _, ids in pairs], [[1, 2], [2], [1], []])
        self.assertTrue(all("hidden" not in p["prompt"] for _, p, _ in pairs))
        raw, direct, _, _ = c.packets(data, 512)
        self.assertEqual(raw[1], direct[1])


if __name__ == "__main__":
    unittest.main()
