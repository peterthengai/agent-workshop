"""Local-only fixtures for the optional experiment runner."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import improve as lab


class Experiments(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.calls = []

    def run_trial(self, fn, **changes):
        def generate(messages, limit, timeout):
            self.assertGreater(timeout, 0)
            self.assertEqual(limit, 32)
            arm = tuple(k for k, v in lab.ADVICE.items() if v in messages[0]["content"])
            case = messages[-1]["content"]
            self.calls.append((arm, case))
            return json.dumps(fn(arm, case)), 5

        def grade(key, replies):
            passed, stable = json.loads(replies[-1])
            return {"result": passed, "stable": stable}, []

        args = dict(model="model-a", suite="first", system="private system text",
                    develop=[lab.Case("a", ("dev",), "status")],
                    unseen=[lab.Case("b", ("new",), "status")],
                    regression=[lab.Case("c", ("control",), "identity")],
                    generate=generate, grade=grade, budget=lab.Budget(8, 32, 256, 10))
        return lab.run(self.home, **dict(args, **changes))

    def test_compose_and_freeze(self):
        r = lab.demo(self.home)
        self.assertEqual(r["state"], "review")
        self.assertEqual(r["plan"], ["audit", "status"])
        self.assertEqual(r["calls"], 8)
        self.assertEqual(r["output_tokens"], 64)
        self.assertEqual(r, next(lab.history(self.home)))
        frozen = json.loads((self.home/r["run"]/"frozen.json").read_bytes())
        self.assertEqual(frozen["digest"], lab.digest(lab.guidance(r["plan"])))

    def test_no_probe_when_clean(self):
        r = self.run_trial(lambda *_: [True, True])
        self.assertEqual((r["state"], r["calls"]), ("clean", 1))

    def test_flat_history_and_model_isolation(self):
        flat = lambda *_: [False, True]
        a = self.run_trial(flat)
        b = self.run_trial(flat)
        c = self.run_trial(flat, model="model-b")
        self.assertEqual(a["proposals"], ["audit", "status"])
        self.assertEqual(b["proposals"], ["trace", "status-example"])
        self.assertEqual(c["proposals"], a["proposals"])
        self.assertEqual(b["state"], "inconclusive")
        self.assertFalse(any(q != "dev" for _, q in self.calls))

    def test_unseen_loss_blocks_and_cannot_reuse(self):
        def model(arm, q):
            return [bool(arm), not (arm and q == "new")]
        r = self.run_trial(model)
        self.assertEqual(r["unseen"]["lost"], [["b", "stable"]])
        self.assertEqual(r["state"], "rejected")
        self.assertEqual(r["lessons"][r["plan"][0]], "harmful")
        with self.assertRaisesRegex(ValueError, "fresh"):
            self.run_trial(model)

    def test_regression_blocks(self):
        r = self.run_trial(lambda a, q: [bool(a), not (a and q == "control")])
        self.assertEqual(r["state"], "rejected")
        self.assertTrue(r["regression"]["lost"])

    def test_holdout_gain_required(self):
        r = self.run_trial(lambda a, q: [bool(a) or q != "dev", True])
        self.assertEqual(r["state"], "rejected")
        self.assertEqual(r["unseen"]["gained"], [])

    def test_combination_can_lose(self):
        r = self.run_trial(lambda a, q: [bool(a), len(a) < 2])
        self.assertEqual(r["plan"], ["audit"])
        self.assertEqual(r["state"], "review")
        self.assertTrue(r["combined"]["lost"])

    def test_critical_errors_veto(self):
        def grade(key, answers):
            win, stable = json.loads(answers[0])
            return {"x": win, "y": False}, ["y"] if key == "c" and win else []
        r = self.run_trial(lambda a, q: [bool(a), True], grade=grade)
        self.assertEqual(r["state"], "rejected")
        self.assertTrue(r["regression"]["critical"])

    def test_no_leaking_between_histories(self):
        def generate(messages, limit, timeout):
            self.assertEqual([m["role"] for m in messages],
                             ["system", "user"] if len(messages) == 2 else
                             ["system", "user", "assistant", "user"])
            if len(messages) == 4:
                self.assertEqual(messages[2]["content"], messages[0]["content"])
            return messages[0]["content"], 5
        r = self.run_trial(None, develop=[lab.Case("a", ("dev", "next"), "status")],
                           budget=lab.Budget(12, 32, 384, 5), generate=generate,
                           grade=lambda k, v: ({"x": False}, []))
        self.assertEqual(r["calls"], 6)
        for p in self.home.rglob("*.json"):
            self.assertNotIn("private system text", p.read_text())

    def test_budget_preflight(self):
        for limits in [(7, 32, 256, 1), (8, 32, 255, 1), (128, 32, 256, 0)]:
            with self.assertRaises(ValueError):
                self.run_trial(None, budget=lab.Budget(*limits))
        self.assertEqual([], self.calls)

    def test_bad_provider_receipt(self):
        for n in [0, True, 33]:
            with self.assertRaises(ValueError):
                self.run_trial(None, generate=lambda *_: ("x", n))
        self.assertFalse(list(lab.history(self.home)))
        self.assertEqual(len(list(self.home.glob("*/failed.json"))), 3)

    def test_deadline(self):
        with patch("improve.monotonic", side_effect=[0, 1, 12]):
            with self.assertRaises(TimeoutError):
                self.run_trial(lambda *_: [True, True])
        self.assertFalse(list(lab.history(self.home)))

    def test_changed_rubric(self):
        fields = iter(["a", "b"])
        with self.assertRaisesRegex(ValueError, "Scorer"):
            self.run_trial(lambda *_: [True, True],
                           grade=lambda *_: ({next(fields): False}, []))
        self.assertFalse(list(lab.history(self.home)))

    def test_duplicate_prompt(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.run_trial(None, unseen=[lab.Case("b", (" DEV ", "anything"), "status")])
        self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
