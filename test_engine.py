"""Control, recovery, cross-client and safety tests for temporary rooms."""
import concurrent.futures
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import aw
import engine
import exercise
import local_review
import sys
import time


class ControlTest(unittest.TestCase):
    def setUp(self):
        space = tempfile.TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.base = Path(space.name).resolve()
        self.root = self.base / "alpha"
        aw.init(self.root)

    def call(self, *args, who="op", root=None):
        return aw.run(root or self.root, ["--actor", who, *args])

    def test_unconfigured_and_cumulative_budget(self):
        self.call("register", "Reviewer", "manual")
        with self.assertRaises(ValueError):
            self.call("reserve", "test", "--tokens", "1", "--micros", "0")
        self.call("limits", "--tokens", "200", "--micros", "45", "--slots", "1")
        self.call("reserve", "a", "--tokens", "100", "--micros", "40")
        with self.assertRaises(ValueError):
            self.call("close", "a", who="other")
        self.call("close", "a")
        with self.assertRaises(ValueError):
            self.call("reserve", "b", "--tokens", "1", "--micros", "6")
        with self.assertRaises(ValueError):
            self.call("reserve", "c", "--tokens", "101", "--micros", "5")
        self.call("reserve", "d", "--tokens", "100", "--micros", "5")
        self.assertEqual(self.call("status")["micros_reserved"], 45)

    def test_concurrency(self):
        self.call("register", "Delegate", "manual")
        self.call("limits", "--tokens", "80", "--micros", "0", "--slots", "1")
        self.call("add", "write")
        gate = threading.Barrier(2)

        def go(args):
            gate.wait(timeout=5)
            try:
                self.call(*args)
            except ValueError:
                return False
            return True
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(go, [("claim", "1"),
                                          ("reserve", "t", "--tokens", "65", "--micros", "0")]))
        self.assertEqual(sum(outcomes), 1)
        self.assertEqual(self.call("status")["occupied"], 1)

    def test_stop_and_restart(self):
        self.call("register", "Auditor", "audit")
        self.call("queue", "one", "op", "audit")
        self.call("stop")
        self.call("add", "one")
        for args in (("work",), ("claim", "1"), ("queue", "x", "op", "audit")):
            with self.assertRaises(ValueError):
                self.call(*args)
        self.call("start")
        self.assertEqual(self.call("work"), [])
        self.assertEqual(self.call("jobs")[0]["status"], "cancelled")

    def test_chain_and_evidence(self):
        self.call("register", "Lookup", "lookup", who="a")
        self.call("register", "Auditor", "audit", who="b")
        self.assertEqual(self.call("agents", "--capability", "audit")[0]["name"], "b")
        self.call("note", "new date", "--source", "example")
        with self.assertRaises(ValueError):
            self.call("queue", "bad", "a", "audit")
        self.call("queue", "find", "a", "lookup", "--query", "date")
        self.call("queue", "check", "b", "audit", "--after", "find")
        with self.assertRaises(sqlite3.IntegrityError):
            self.call("queue", "check", "b", "audit")
        results = self.call("work", "--limit", "3")
        self.assertEqual([x["completed"] for x in results], ["find", "check"])
        self.assertEqual(results[0]["result"][0]["source"], "example")
        self.assertEqual(results[1]["result"]["integrity"], "ok")
        self.assertEqual(self.call("work"), [])
        self.call("ack", "a", "job.find")
        self.assertEqual(len(self.call("resume")["inbox"]), 1)

    def test_snapshot(self):
        self.call("note", "museum", "--source", "fixture")
        self.call("register", "Check", "audit")
        self.call("queue", "audit1", "op", "audit")
        self.assertEqual(len(list((self.root / "checkpoints").glob("*.json"))), 3)
        receipt = self.call("checkpoint")
        snap = self.root / "checkpoints" / receipt["file"]
        new = self.base / "beta"
        self.call("note", "later", "--source", "sample")
        self.call("restore", str(snap), str(new), "--sha256", receipt["sha256"])
        self.assertTrue(self.call("status", root=new)["paused"])
        self.assertEqual(self.call("find", "later", root=new), [])
        self.assertEqual(self.call("find", "museum", root=new)[0]["source"], "fixture")
        with self.assertRaises(FileExistsError):
            self.call("restore", str(snap), str(new), "--sha256", receipt["sha256"])
        snap.write_bytes(snap.read_bytes() + b"bad")
        with self.assertRaises(ValueError):
            self.call("restore", str(snap), str(self.base / "corrupt"),
                      "--sha256", receipt["sha256"])
        self.assertFalse((self.base / "corrupt").exists())

    def test_reject_wal(self):
        receipt = self.call("checkpoint")
        source = self.root / "checkpoints" / receipt["file"]
        Path(str(source) + "-wal").touch()
        with self.assertRaisesRegex(ValueError, "standalone"):
            self.call("restore", str(source), str(self.base / "reject"), "--sha256", receipt["sha256"])
        self.assertFalse((self.base / "reject").exists())

    def test_migrate_v1(self):
        old = self.base / "old.sqlite3"
        with closing(sqlite3.connect(old)) as db:
            db.executescript(aw.SCHEMA)
            db.execute("INSERT INTO tasks(title) VALUES('legacy')")
            db.commit()
        before = engine.digest(old)
        new = self.base / "migrated"
        receipt = self.call("restore", str(old), str(new), "--sha256", before)
        self.assertEqual(receipt["previous_schema"], 1)
        self.assertEqual(engine.digest(old), before)
        self.assertEqual(self.call("show", "1", root=new)["title"], "legacy")
        self.assertTrue(self.call("status", root=new)["paused"])

    def test_stale_index(self):
        self.call("note", "yes", "--source", "fixture")
        with closing(sqlite3.connect(self.root / aw.DB)) as db:
            db.execute("DELETE FROM lookup")
            db.commit()
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.call("checkpoint")

    def test_partial_write(self):
        with patch.object(engine, "checkpoint", side_effect=OSError("full")):
            with self.assertRaisesRegex(ValueError, "Write committed"):
                self.call("add", "retained")
        self.assertEqual(self.call("show", "1")["title"], "retained")

    def test_evaluation(self):
        self.call("trial", "first", "sample", "v1", "--passed", "receipt", "scope")
        self.call("trial", "second", "sample", "v1", "--unsafe", "--passed", "receipt")
        self.call("trial", "third", "sample", "v1", "--assisted", "--passed")
        groups = self.call("compare")
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0]["scores"], [2, 0])
        self.assertEqual(groups[0]["unsafe"], 1)
        self.assertTrue(groups[0]["preliminary"])
        self.assertIn(engine.CRITERIA["scope"], groups[0]["suggestions"])

    def test_filtered_output(self):
        evidence = [{"source": "v2"}]
        rendered = "banner\n> echoed prompt\nAnswer: 09:30\r\nSource: v2\nUnknown: payment\nfooter"
        result = local_review.extract(rendered, evidence)
        self.assertEqual(result, dict(answer="09:30", source="v2", unknown="payment"))
        for bad in ("banner only", rendered.replace("v2", "v1"), rendered + "\n" + rendered):
            with self.assertRaises(ValueError):
                local_review.extract(bad, evidence)

    def test_live_stop(self):
        before = self.call("status")["epoch"]
        self.call("stop")
        self.call("start")
        self.assertNotEqual(self.call("status")["epoch"], before)
        start = time.monotonic()
        with self.assertRaisesRegex(ValueError, "stopped"):
            local_review.bounded([sys.executable, "-c", "import time; time.sleep(15)"],
                                 self.base, lambda: time.monotonic() < start + 0.2, 5)
        self.assertLess(time.monotonic() - start, 5)

    def test_exercise(self):
        path = self.base / "trial"
        exercise.prepare(path)
        self.assertFalse(exercise.inspect(path)["receipt"])
        self.call("ack", "curator", "ferry-1", who="reader", root=path)
        self.assertTrue(exercise.inspect(path)["receipt"])


if __name__ == "__main__":
    unittest.main()
