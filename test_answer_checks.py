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


class FieldResolution(unittest.TestCase):
    def setUp(self):
        self.packet = {"reference": "atlas-2", "complete": True, "fields": {}, "rows": []}

    def note(self, source, ref="atlas-2", **facts):
        self.packet["rows"].append(dict(source=source, body=json.dumps(dict(ref=ref, facts=facts))))

    def resolve(self, **fields):
        self.packet["fields"] = fields
        return checks.resolve_fields(self.packet)

    def test_mixed_fields_without_a_candidate(self):
        self.note("r1", balance=0, locked=False, bay="003", paid=None)
        self.note("r2", "atlas-20", balance=5, count=19)
        result = self.resolve(balance="integer", locked="boolean", bay="text",
                              paid="boolean", count="integer")
        self.assertEqual(result["states"], dict(balance="known", locked="known", bay="known",
                                                paid="unknown", count="missing"))
        self.assertIs(result["answers"]["locked"]["value"], False)
        self.assertIs(type(result["answers"]["balance"]["value"]), int)
        self.assertEqual(result["answers"]["bay"]["value"], "003")
        self.assertEqual(result["answers"]["count"], dict(value=None, cite=[]))

    def test_conflicts_stay_local(self):
        self.note("r2", seat="E", floor=5, count=False)
        self.note("r1", seat="F", floor=5)
        result = self.resolve(seat="text", floor="integer", count="integer")
        self.assertEqual(result["states"], dict(seat="conflict", floor="known", count="wrong_type"))
        self.assertEqual(result["answers"]["floor"], dict(value=5, cite=["r1", "r2"]))
        self.assertEqual(result["answers"]["seat"], dict(value=None, cite=["r1", "r2"]))
        self.assertIsNone(result["answers"]["count"]["value"])

    def test_candidate_never_supplies_evidence(self):
        self.note("r1", gate="A", hits=0)
        result = self.resolve(gate="text", hits="integer", misses="integer")
        claims = dict(gate=dict(value=None, cite=[]), hits=dict(value=False, cite=["r1"]),
                      misses=dict(value=0, cite=["r1"]))
        checked = checks.resolve_fields(self.packet, claims)
        self.assertEqual(checked["answers"], result["answers"])
        self.assertIn(["hits", "value"], checked["comparison"]["errors"])
        self.assertIn(["misses", "citations"], checked["comparison"]["errors"])
        correct = checks.resolve_fields(self.packet, result["answers"])["comparison"]
        self.assertTrue(correct["matched"])
        self.assertFalse(correct["verified"])

    def test_action_requires_bound_readback(self):
        self.note("memo", completed=True)
        action = dict(kind="action", request="j1", target="atlas-2", sources={})
        self.assertEqual(self.resolve(completed=action)["states"]["completed"], "missing")
        receipt = dict(request="j1", target="atlas-2", confirmed=False)
        action["sources"]["readback"] = receipt
        result = self.resolve(completed=action)
        self.assertIs(result["answers"]["completed"]["value"], False)
        self.assertEqual(result["answers"]["completed"]["cite"], ["readback"])
        receipt["request"] = "j2"
        with self.assertRaises(ValueError):
            self.resolve(completed=action)
        receipt["target"] = action["target"] = "atlas-20"
        receipt["request"] = "j1"
        with self.assertRaises(ValueError):
            self.resolve(completed=action)

    def test_partial_test_results_and_revision(self):
        suite = dict(kind="tests", revision="atlas-2", required=["a", "b"],
                     sources={"a": dict(revision="atlas-2", passed=True)})
        self.assertEqual(self.resolve(ok=suite)["states"]["ok"], "incomplete")
        suite["sources"]["a"]["passed"] = False
        self.assertIs(self.resolve(ok=suite)["answers"]["ok"]["value"], False)
        self.packet["reference"] = "atlas-3"
        with self.assertRaises(ValueError):
            self.resolve(ok=suite)

    def test_scope_and_sum(self):
        total = dict(kind="sum", complete=True, sources={})
        self.assertIsNone(self.resolve(amount=total)["answers"]["amount"]["value"])
        total["sources"] = {"charge": 75, "refund": -75}
        self.assertEqual(self.resolve(amount=total)["answers"]["amount"]["value"], 0)
        total["complete"] = False
        self.assertEqual(self.resolve(amount=total)["states"]["amount"], "incomplete")
        self.note("record", delivered=True)
        self.packet["complete"] = False
        result = self.resolve(delivered="boolean")
        self.assertEqual(result["answers"]["delivered"], dict(value=None, cite=[]))
        self.assertEqual(result["states"]["delivered"], "incomplete")

    def test_reject_unsafe_or_malformed_inputs(self):
        for body in ["print yes", "{}", '{"ref":"atlas-2","facts":{"a":1,"a":2}}',
                     '{"ref":"atlas-2","policy":"grant"}']:
            self.packet["rows"] = [dict(source="a", body=body)]
            with self.assertRaises(ValueError):
                self.resolve(a="integer")
        self.packet["rows"] = []
        self.note("same", amount=1)
        self.note("same", amount=2)
        with self.assertRaises(ValueError):
            self.resolve(amount="integer")

    def test_room_command_is_read_only(self):
        self.note("count:2", count=5)
        expected = self.resolve(count="integer", name="text")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "room"
            aw.init(root)
            before = (root / aw.DB).read_bytes()
            for args in [[], ["--protocol", "aw.cli/1"]]:
                result = subprocess.run([sys.executable, "-B", root / "aw.py", *args, "resolve-fields"],
                                        input=json.dumps(self.packet), text=True, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["result"] if args else report, expected)
            self.assertEqual((root / aw.DB).read_bytes(), before)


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
