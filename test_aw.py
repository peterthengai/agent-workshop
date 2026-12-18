"""Synthetic, offline tests. No credentials or external services required."""
import concurrent.futures
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

import aw


class WorkshopTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.base = Path(workspace.name).resolve()
        self.root = self.base / "private room"
        aw.init(self.root)

    def act(self, who, *args):
        return aw.run(self.root, ["--actor", who, *args])

    def cli(self, *args, ok=True):
        result = subprocess.run(
            [sys.executable, "-B", str(self.root / "aw.py"), *args],
            cwd=self.base, capture_output=True, text=True, timeout=20)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0)
        return result.stderr

    def test_assessment_does_not_touch_instance(self):
        self.act("test", "add", "Synthetic private task")
        path = self.root / aw.DB
        original = path.read_bytes()
        report = self.cli("assess")
        self.assertEqual(len(report["passed"]), 11)
        self.assertEqual(original, path.read_bytes())
        self.assertNotIn("private task", json.dumps(report))

    def test_adapter_contents(self):
        for name in ["AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md", "PROMPT.md"]:
            self.assertEqual((self.root / name).read_text(encoding="utf-8"), aw.GUIDE)

    def test_init_refuses_existing_and_git_directories(self):
        with self.assertRaises(FileExistsError):
            aw.init(self.root)
        (self.base / ".git").mkdir()
        with self.assertRaises(ValueError):
            aw.init(self.base / "another")
        with self.assertRaises(ValueError):
            aw.init(aw.SOURCE.parent / "private")

    def test_no_implicit_database(self):
        with self.assertRaises(ValueError):
            aw.run(self.base, ["--actor", "writer", "resume"])
        self.assertFalse((self.base / aw.DB).exists())

    def test_context_isolation(self):
        other = self.base / "other"
        aw.init(other)
        self.act("writer", "note", "blue", "--source", "fixture")
        self.act("writer", "send", "reader", "abc", "hello")
        self.assertEqual(aw.run(other, ["--actor", "reader", "find", "blue"]), [])
        self.assertEqual(aw.run(other, ["--actor", "reader", "resume"])["inbox"], [])

    def test_racing_claims(self):
        self.act("alpha", "add", "one task")
        barrier = threading.Barrier(2)

        def attempt(name):
            barrier.wait(timeout=5)
            try:
                return self.act(name, "claim", "1")["owner"]
            except ValueError:
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            winners = list(filter(None, pool.map(attempt, ("alpha", "beta"))))
        self.assertEqual(len(winners), 1)
        self.assertEqual(self.act("reader", "show", "1")["owner"], winners[0])

    def test_release_and_completion(self):
        self.act("one", "add", "one task")
        self.act("one", "claim", "1")
        with self.assertRaises(ValueError):
            self.act("two", "release", "1")
        self.act("one", "release", "1")
        self.act("two", "claim", "1")
        self.cli("--actor", "two", "finish", "1", "--evidence", "   ", ok=False)
        self.act("two", "finish", "1", "--evidence", "verified in fixture")
        with self.assertRaises(ValueError):
            self.act("two", "release", "1")
        self.assertEqual(self.act("one", "resume")["tasks"], [])
        self.assertEqual(self.act("one", "show", "1")["evidence"], "verified in fixture")

    def test_no_cycles_and_invalid_references(self):
        for key in ("1", "99"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.act("one", "add", "unreachable task", "--after", key)
            with self.assertRaises(sqlite3.IntegrityError):
                self.act("one", "note", "bad", "--source", "fixture", "--supersedes", key)
        self.assertEqual(self.act("one", "resume")["tasks"], [])

    def test_corrections_and_quotes(self):
        self.act("one", "note", "A guide to café tables", "--source", "draft")
        self.act("two", "note", "New café chairs", "--source", "review", "--supersedes", "1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.act("one", "note", "Old", "--source", "x", "--supersedes", "1")
        self.assertEqual(self.act("one", "find", "tables"), [])
        self.assertEqual(self.act("one", "find", "tables", "--history")[0]["replaced_by"], 2)
        self.assertEqual(self.act("one", "find", '"café" chairs')[0]["author"], "two")
        self.assertEqual(self.act("one", "find", 'chairs OR "anything"'), [])

    def test_message_receipt_survives_restarts(self):
        send = ("--actor", "first", "send", "second", "req1", "please review")
        self.assertTrue(self.cli(*send)["created"])
        self.assertEqual(len(self.cli("--actor", "second", "resume")["inbox"]), 1)
        self.cli("--actor", "second", "ack", "first", "req1")
        self.assertFalse(self.cli(*send)["created"])
        self.assertEqual(self.cli("--actor", "second", "resume")["inbox"], [])
        self.assertTrue(self.cli("--actor", "first", "sent")[0]["acknowledged"])
        self.cli("--actor", "first", "send", "third", "req1", "please review", ok=False)

    def test_requires_actor(self):
        self.assertIn("actor", self.cli("resume", ok=False))
        self.cli("--actor", "../bad", "resume", ok=False)


if __name__ == "__main__":
    unittest.main()
