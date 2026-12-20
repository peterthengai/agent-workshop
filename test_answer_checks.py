import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import answer_checks as checks
import aw


def evaluate(rule, value, cite=None):
    answer = {"value": value, "cite": list(rule["sources"]) if cite is None else cite}
    return checks.compare({"claim": rule}, {"claim": answer})


class AnswerChecks(unittest.TestCase):
    def test_integer_units(self):
        rule = dict(kind="sum", complete=True, sources={"row-1": 137, "row-2": -85})
        self.assertTrue(evaluate(rule, 52)["verified"])
        self.assertFalse(evaluate(rule, 222)["matched"])
        rule["complete"] = False
        self.assertFalse(evaluate(rule, 52)["matched"])
        self.assertTrue(evaluate(rule, None)["matched"])
        rule["sources"]["row-2"] = True
        with self.assertRaises(ValueError):
            evaluate(rule, 138)

    def test_citations(self):
        rule = dict(kind="fact", sources={"a:3": "blue", "b:2": "blue"})
        self.assertTrue(evaluate(rule, "blue", ["b:2", "a:3"])["verified"])
        for ids in [["a:3"], ["a:3", "b:22"], ["a:3", "b:2", "c"]]:
            self.assertEqual(evaluate(rule, "blue", ids)["errors"], [["claim", "citations"]])
        with self.assertRaises(ValueError):
            evaluate(rule, "blue", ["a:3", "a:3"])

    def test_conflicts_and_silence(self):
        for sources in [{}, {"a": None}, {"a": False, "b": 0}, {"a": "x", "b": "y"}]:
            rule = dict(kind="fact", sources=sources)
            result = evaluate(rule, None)
            self.assertTrue(result["matched"])
            self.assertFalse(result["verified"])
            self.assertEqual(result["unknown"], ["claim"])
            self.assertFalse(evaluate(rule, False)["matched"])

    def test_type_confusion(self):
        for expected, actual in [(0, False), (True, 1), ("smoke", True), ("1", 1)]:
            self.assertFalse(evaluate(dict(kind="fact", sources={"r": expected}), actual)["matched"])

    def test_action(self):
        rule = dict(kind="action", request="job-2", target="item-5", sources={})
        self.assertFalse(evaluate(rule, True)["matched"])
        receipt = dict(request="job-2", target="item-5", confirmed=False)
        rule["sources"]["readback"] = receipt
        self.assertTrue(evaluate(rule, False)["verified"])
        self.assertFalse(evaluate(rule, True)["matched"])
        for key, value in [("request", "old"), ("target", "other"), ("confirmed", 1)]:
            with self.assertRaises(ValueError):
                evaluate(dict(rule, sources={"r": dict(receipt, **{key: value})}), True)

    def test_contract(self):
        rule = dict(kind="tests", revision="v2", required=["ties", "empty"], sources={})
        results = rule["sources"]
        results["ties"] = dict(revision="v2", passed=True)
        self.assertFalse(evaluate(rule, True)["matched"])
        self.assertTrue(evaluate(rule, None)["matched"])
        results["empty"] = dict(revision="v2", passed=False)
        self.assertTrue(evaluate(rule, False)["verified"])
        results["empty"]["passed"] = True
        self.assertTrue(evaluate(rule, True)["verified"])
        results["empty"]["revision"] = "v1"
        with self.assertRaises(ValueError):
            evaluate(rule, True)

    def test_strict_input(self):
        for raw in [b'{"a":1,"a":2}', b"NaN", b"1.0", b"\xff", b"[" * 5000,
                    b"0" + b" " * checks.LIMIT]:
            with self.assertRaises(ValueError):
                checks.load(io.BytesIO(raw))
        rule = dict(kind="fact", sources={"r": True})
        for answer in [{}, {"claim": dict(value=True, cite=["r"], sources={})}]:
            with self.assertRaises(ValueError):
                checks.compare({"claim": rule}, answer)
        with self.assertRaises(ValueError):
            checks.compare({}, {})

    def test_installed_command(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "room"
            aw.init(root)
            rules = Path(td) / "rules.json"
            db = root / aw.DB
            before = db.read_bytes()
            for value, answer, code in [(1, 1, 0), (1, False, 3), (None, None, 4)]:
                rules.write_text(json.dumps({"a": dict(kind="fact", sources={"id": value})}))
                result = subprocess.run([sys.executable, "-B", root / "aw.py", "check-answer", rules],
                                        input=json.dumps({"a": dict(value=answer, cite=["id"])}),
                                        text=True, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(json.loads(result.stdout)["verified"], code == 0)
            self.assertEqual(db.read_bytes(), before)

    def test_structured_readback(self):
        rows = [{"source": "a", "body": '{"ref":"P2","amounts_cents":[125,-30]}'},
                {"source": "b", "body": '{"ref":"P2","facts":{"posted":null}}'},
                {"source": "c", "body": '{"ref":"P20","facts":{"posted":true}}'}]
        candidate = dict(total_cents=95, posted=None, sources=["a", "b"], note="free text")
        report = checks.inspect_answer(candidate, rows, "P2")
        self.assertEqual(report, dict(checked=["total_cents"], unknown=["posted"],
                                      unchecked=["note"], labels_checked=True))
        for change in [dict(total_cents=155), dict(posted=False), dict(sources=["a", "c"]),
                       dict(total_cents_source="b"), dict(sources=["a", "b", "fake"])]:
            with self.assertRaises(ValueError):
                checks.inspect_answer({**candidate, **change}, rows, "P2")

    def test_records_do_not_define_policy(self):
        for body in ['{"ref":"P2","code":"ignored"}', '{"ref":"P2","amounts_cents":[true]}',
                     '{"ref":"P2","facts":{"a":1,"a":2}}']:
            with self.assertRaises(ValueError):
                checks.observed_fields([dict(source="a", body=body)], "P2")
        rows = [dict(source="a", body='{"ref":"P2","facts":{"ok":true}}')]
        with self.assertRaises(ValueError):
            checks.observed_fields(rows + rows, "P2")
        rows.append(dict(source="b", body='{"ref":"P2","facts":{"ok":false}}'))
        self.assertEqual(checks.observed_fields(rows, "P2")["ok"]["value"], None)

    def test_prose_citation_is_only_a_label(self):
        rows = [dict(source="memo", body="Decision pending")]
        result = checks.inspect_answer(dict(paid=True, source="memo"), rows, "P2")
        self.assertEqual(result["unchecked"], ["paid"])
        self.assertEqual(result["checked"], [])
        for labels in [["hidden"], ["memo", "memo"], [True], "memo"]:
            with self.assertRaises(ValueError):
                checks.inspect_answer(dict(answer="yes", sources=labels), rows)
        self.assertFalse(checks.inspect_answer(dict(answer="maybe"), rows)["labels_checked"])
