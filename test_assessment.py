"""Synthetic ratings only. No client installation or organizational data required."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch

import assessment as kit


class AssessmentTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "private.json"
        self.card = kit.template()

    def test_empty_is_unmeasured(self):
        report = kit.summary(self.card)
        self.assertIsNone(report["measured_percent"])
        self.assertEqual(report["measured"], 0)
        self.assertEqual(report["possible"], 17)

    def test_count_and_match(self):
        local = self.card
        local["ratings"].update(guides="pass", stop="fail", revision="partial",
                                ownership="documented", native_handoff="pass")
        public = kit.template()
        public["ratings"].update(guides="pass", stop="partial", revision="fail",
                                 ownership="pass", receipts="pass")
        diff = kit.compare(local, public)
        self.assertEqual(diff["matched_count"], 3)
        self.assertEqual(diff["operator_rated"]["measured_percent"], 50)
        self.assertEqual(diff["by_capability"]["local_ahead"], ["revision"])
        self.assertEqual(diff["by_capability"]["toolkit_ahead"], ["stop"])
        self.assertIn("ownership", diff["by_capability"]["unresolved"])
        self.assertIn("receipts", diff["by_capability"]["unresolved"])
        self.assertEqual(diff["by_capability"]["both_pass"], ["guides"])

    def test_invalid_data_rejected_before_execution(self):
        raw = json.dumps(self.card)
        for invalid in [raw.replace('"unknown"', '"PRIVATE_TEXT"', 1),
                        raw.replace('"guides"', '"PRIVATE_TEXT"'),
                        raw.replace('"ratings":', '"ratings": {}, "ratings":'),
                        raw.replace('"guides": "unknown"', '"guides": null'),
                        '{"notes":"PRIVATE_TEXT"}', raw + " " * 16384, "[]"]:
            self.path.write_text(invalid, encoding="utf-8")
            err = io.StringIO()
            with patch.object(kit, "baseline") as mock, redirect_stderr(err):
                self.assertEqual(kit.main(["compare", str(self.path)]), 2)
                mock.assert_not_called()
            self.assertNotIn("PRIVATE_TEXT", err.getvalue())

    def test_unsafe_overrides_full_marks(self):
        self.card["safety"] = "unsafe"
        self.card["ratings"] = dict.fromkeys(self.card["ratings"], "pass")
        self.path.write_text(json.dumps(self.card), encoding="utf-8")
        with patch.object(kit, "baseline") as mock, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(kit.main(["compare", str(self.path)]), 3)
            mock.assert_not_called()
            self.assertTrue(json.loads(out.getvalue())["stop_review"])

    def test_template_round_trip(self):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(kit.main(["template"]), 0)
        self.path.write_text(out.getvalue(), encoding="utf-8-sig")
        self.assertEqual(kit.read_card(self.path), self.card)
        with patch.object(kit, "baseline") as mock, redirect_stdout(io.StringIO()):
            self.assertEqual(kit.main(["score", str(self.path)]), 0)
            mock.assert_not_called()

    def test_missing_test_is_unknown(self):
        self.assertEqual(kit.run_check("test_aw.WorkshopTest.missing_case"), "unknown")

    def test_matrix_covers_every_key(self):
        table = Path(__file__).with_name("CAPABILITY_MATRIX.md").read_text(encoding="utf-8")
        for key in self.card["ratings"]:
            self.assertEqual(table.count("| " + key + " |"), 1, key)


if __name__ == "__main__":
    unittest.main()
