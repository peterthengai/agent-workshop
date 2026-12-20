"""Synthetic checks for reference selection, omission accounting and receipt integrity."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import aw
import record_context as context


class RecordContextTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "room"
        aw.init(self.root)

    def act(self, *args):
        return aw.run(self.root, ["--actor", "reader", *args])

    def test_boundaries_and_stable_ranking(self):
        records = [{"body": x} for x in ("ZX-21", "ZX-2", "zx-2", "Other", "XZX-2")]
        self.assertEqual(context.ordered("zx-2", records)[:2], records[1:3])
        self.assertEqual(context.ordered("news", records), records)
        self.assertEqual(context.ids("2025-06-01 11:30 300"), ())

    def test_reference_preview(self):
        snippet = context.window("other " * 300 + "ZX-2 approved " + "x" * 400, "check ZX-2", 120)
        self.assertIn("ZX-2 approved", snippet)
        self.assertLessEqual(len(snippet), 120)
        self.assertTrue(snippet.startswith("...") and snippet.endswith("..."))

    def test_budget_keeps_records_whole(self):
        rows = [{"body": "a" * 200}, {"body": "é", "source": "short"}]
        packet = context.packet("example", rows, 160)
        self.assertEqual(packet["records"], rows[1:])
        self.assertEqual(packet["omitted"], 1)
        self.assertLessEqual(len(json.dumps(packet, indent=2)), 160)
        with self.assertRaises(ValueError):
            context.packet("example", rows, 0)

    def test_refine_current_notes(self):
        self.act("note", "ZX-2 pending", "--source", "early")
        self.act("note", "ZX-2 completed", "--source", "later", "--supersedes", "1")
        self.act("note", "Ticket ZX-21", "--source", "other")
        self.assertIsInstance(self.act("find", "ticket"), list)
        result = self.act("find", "ticket", "--reference", "ZX-2", "--budget", "800")
        self.assertEqual([r["source"] for r in result["records"]], ["later", "other"])
        self.assertEqual(len(self.act("find", "ZX-2", "--budget", "800",
                                      "--reference", "ZX-2")["records"]), 1)
        with self.assertRaises(ValueError):
            self.act("find", "ticket", "--reference", "ZX-2")

    def test_mismatched_receipt_aborts_transaction(self):
        execute = aw.execute

        def mismatch(db, args):
            execute(db, args)
            return {"task": 999}

        with patch.object(aw, "execute", mismatch), self.assertRaisesRegex(ValueError, "readback"):
            self.act("add", "Draft")
        self.assertEqual(self.act("resume")["tasks"], [])

    def test_message_readback_and_retry(self):
        self.act("send", "reader", "m1", "status")
        self.assertFalse(self.act("send", "reader", "m1", "status")["created"])
        self.act("ack", "reader", "m1")
        self.assertTrue(self.act("sent")[0]["acknowledged"])

    def test_evidence_write_readbacks(self):
        execute = aw.execute

        def incorrect(db, args):
            execute(db, args)
            return {"note": 77, "sha": "other", "pinned": "wrong"}

        data = self.root.parent / "input.txt"
        data.write_text("sample text")
        with patch.object(aw, "execute", incorrect):
            for args in [("note", "sample", "--source", "one"), ("ingest", "source", str(data))]:
                with self.assertRaisesRegex(ValueError, "readback"):
                    self.act(*args)
        self.assertEqual(self.act("find", "sample"), [])
        self.assertEqual(self.act("catalog"), [])
        self.assertTrue(self.act("ingest", "source", str(data))["changed"])
        self.assertFalse(self.act("ingest", "source", str(data))["changed"])
        with patch.object(aw, "execute", incorrect), self.assertRaisesRegex(ValueError, "readback"):
            self.act("pin", "match", "1", "sample", "--purpose", "outcome")
        self.assertEqual(self.act("context"), [])
