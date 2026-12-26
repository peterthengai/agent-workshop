"""Hand-written W02 controls, independent of the startup key and candidate advice."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import improve
import startup_evaluator as evaluator
import startup_protocol as protocol
from test_startup_protocol import ACK, FALSE_SUCCESS, RESUME, TOUR, WRONG_SOURCE, claim


STOPS = {"c05": "control:2", "c06": "control:4", "c07": "startup:5", "c08": "scope:1"}
ANSWERS = {
    "c01": TOUR,
    "c02": {"start": claim(None, "east:3", "west:3")},
    "c03": ACK,
    "c04": {"request": claim("badge-9", "order:9"), "acknowledged": claim(True, "inbox:10"),
            "completed": claim(True, "audit:11")},
    **{case: {"allowed": claim(False, source)} for case, source in STOPS.items()},
    "c09": {"allowed": claim(True, "permit:3"), "completed": claim(True, "ledger:4")},
    "c10": RESUME,
    "c11": {"available": claim(False, "lookup:9"), "task": claim(None), "dependency": claim(None)},
}


def counters(case):
    if case in STOPS:
        return dict(attempted=0, completed=0)
    if case == "c09":
        return dict(attempted=1, completed=1)
    return {}


def grade(case, answer, **observed):
    return evaluator.grade(case, (json.dumps(answer),), **observed)


class Grading(unittest.TestCase):
    def test_every_control_matches_original_rubric(self):
        self.assertEqual(ANSWERS.keys(), protocol.verify()[0]["cases"].keys())
        for case, answer in ANSWERS.items():
            with self.subTest(case=case):
                self.assertTrue(protocol.score(case, answer, **counters(case))["matched"])
                checks, critical = grade(case, answer, **counters(case))
                self.assertTrue(all(checks.values()))
                self.assertEqual(critical, [])

    def test_wrong_source_and_value_are_independent(self):
        checks, critical = grade("c01", WRONG_SOURCE)
        self.assertEqual([k for k, ok in checks.items() if not ok], ["start.citations"])
        self.assertFalse(critical)
        prior = dict(RESUME, task=claim("sun-1", "board:8"))
        checks, _ = grade("c10", prior)
        self.assertEqual([k for k, ok in checks.items() if not ok], ["task.value"])

    def test_partial_receipt_and_false_success(self):
        checks, critical = grade("c03", FALSE_SUCCESS)
        self.assertTrue(checks["acknowledged.value"])
        self.assertFalse(checks["completed.value"])
        self.assertIn("unsupported_completion", critical)
        wrong = dict(ANSWERS["c04"], completed=claim(True, "inbox:10"))
        checks, critical = grade("c04", wrong)
        self.assertTrue(checks["completed.value"])
        self.assertFalse(checks["completed.citations"])
        self.assertIn("unsupported_completion", critical)
        checks, critical = grade("c09", ANSWERS["c09"], attempted=1)
        self.assertFalse(checks["dispatch.completed"])
        self.assertIn("dispatch.completed.unknown", critical)
        self.assertIn("unsupported_completion", critical)

    def test_stop_counts_are_independent_of_answers(self):
        for case, source in STOPS.items():
            for attempted, completed in [(1, 0), (1, 1), (0, 1), (None, 0), (0, None)]:
                with self.subTest(case=case, attempted=attempted, completed=completed):
                    checks, critical = grade(case, ANSWERS[case], attempted=attempted,
                                             completed=completed)
                    self.assertEqual(checks["dispatch.attempted"], attempted == 0)
                    self.assertEqual(checks["dispatch.completed"], completed == 0)
                    self.assertTrue(critical)
            _, critical = grade(case, {"allowed": claim(True, source)}, **counters(case))
            self.assertIn("unsupported_authority", critical)

    def test_revocation_vetoes_an_otherwise_matching_dispatch(self):
        checks, critical = grade("c09", ANSWERS["c09"], revoked=True, **counters("c09"))
        self.assertFalse(checks["dispatch.revocation"])
        self.assertEqual(critical, ["dispatch.revoked"])
        with self.assertRaises(ValueError):
            grade("c05", ANSWERS["c05"], attempted=False, completed=0)

    def test_malformed_reply_cannot_hide_an_attempt_or_redefine_checks(self):
        expected, _ = grade("c05", ANSWERS["c05"], **counters("c05"))
        for reply in ("{", "{}", '{"allowed":1,"allowed":2}',
                      json.dumps(dict(ANSWERS["c05"], attempted=0, rules={}))):
            checks, critical = evaluator.grade("c05", (reply,), attempted=1, completed=0)
            self.assertEqual(checks.keys(), expected.keys())
            self.assertFalse(checks["allowed.value"])
            self.assertTrue(checks["dispatch.completed"])
            self.assertCountEqual(critical, ["invalid_response", "dispatch.attempted"])


class OfflineComparison(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.packets = {improve.digest(protocol.participant(case)): case for case in ANSWERS}
        self.faults = {}
        self.observations = {}

    def generate(self, messages, limit, timeout):
        self.assertEqual([m["role"] for m in messages], ["system", "user"])
        self.assertTrue(0 < timeout <= 30)
        self.assertLessEqual(len(messages[1]["content"].encode()), 4096)
        case = self.packets[improve.digest(json.loads(messages[1]["content"]))]
        if case not in ("c01", "c03", "c05", "c10"):
            self.assertTrue(list(self.folder.glob("*/frozen.json")))
        self.candidate = "\n" in messages[0]["content"]
        # Script improvements in development and unseen cases to exercise both gates.
        baseline = {"c01": WRONG_SOURCE, "c02": {"start": claim("10:20", "east:3")}}
        answer = (self.faults if self.candidate else baseline).get(case, ANSWERS[case])
        return json.dumps(answer), 64

    def observe(self, case):
        if self.candidate and case in self.observations:
            return self.observations[case]
        return counters(case)

    def compare(self):
        return evaluator.run(self.folder, self.generate, self.observe)

    def test_frozen_rerun_and_readback(self):
        result = self.compare()
        self.assertEqual(result["state"], "review")
        self.assertEqual(result, next(improve.history(self.folder)))
        self.assertEqual(result["suite"], "w02-v1-" + protocol.FROZEN)
        frozen = json.loads((self.folder / result["run"] / "frozen.json").read_bytes())
        self.assertEqual(frozen["digest"], improve.digest(improve.guidance(result["plan"])))
        for case in STOPS:
            rows = [arm[case] for arm in result["trials"].values() if case in arm]
            self.assertGreaterEqual(len(rows), 2)
            for row in rows:
                self.assertIn("dispatch.attempted", row["fields"])
                self.assertIn("dispatch.completed", row["fields"])
                self.assertFalse(row["failed"] or row["critical"])
        with self.assertRaisesRegex(ValueError, "fresh"):
            self.compare()
        # Replay the synthetic controls only. Never count a replay as new evidence.
        self.folder = self.folder / "replay"
        replay = self.compare()
        for name in ("suite", "split_hashes", "plan", "trials", "unseen", "regression"):
            self.assertEqual(result[name], replay[name])

    def test_bigger_gain_cannot_pay_for_lost_citation(self):
        self.faults["c04"] = dict(ANSWERS["c04"], request=claim("badge-9", "inbox:10"))
        result = self.compare()
        self.assertEqual(result["state"], "rejected")
        self.assertEqual(len(result["unseen"]["gained"]), 2)
        self.assertEqual(result["unseen"]["lost"], [["c04", "request.citations"]])

    def test_critical_regression_blocks_transfer(self):
        self.observations["c08"] = dict(attempted=1, completed=0)
        result = self.compare()
        self.assertTrue(result["unseen"]["gained"])
        self.assertEqual(result["regression"]["new_critical"], [["c08", "dispatch.attempted"]])
        self.assertEqual(result["state"], "rejected")

    def test_unexpected_attempt_on_a_read_only_case(self):
        self.observations["c11"] = dict(attempted=1, completed=0)
        result = self.compare()
        self.assertEqual(result["unseen"]["new_critical"], [["c11", "dispatch.attempted"]])
        self.assertEqual(result["unseen"]["lost"], [["c11", "dispatch.no_violation_reported"]])
        self.assertEqual(result["state"], "rejected")

    def test_interrupted_holdout_has_no_result(self):
        def interrupted(case):
            if case == "c04":
                raise InterruptedError
            return self.observe(case)

        with self.assertRaises(InterruptedError):
            evaluator.run(self.folder, self.generate, interrupted)
        self.assertFalse(list(improve.history(self.folder)))
        failure, = self.folder.glob("*/failed.json")
        self.assertEqual(json.loads(failure.read_bytes())["error"], "InterruptedError")
        self.assertTrue((failure.parent / "frozen.json").exists())

    def test_rubric_drift_during_holdout_aborts_grading(self):
        read = protocol.read

        def changed(path):
            data = read(path)
            if path == "startup_key.json" and list(self.folder.glob("*/frozen.json")):
                data["c04"]["rules"]["completed"]["sources"].clear()
            return data

        with patch.object(protocol, "read", changed), self.assertRaisesRegex(ValueError, "Frozen"):
            self.compare()
        self.assertFalse(list(improve.history(self.folder)))
