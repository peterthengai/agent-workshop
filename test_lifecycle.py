"""Disposable-room regressions for retries, review, interruption and recovery."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr
import io
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import aw
import engine


class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.room = self.base / "room"
        aw.init(self.room)

    def act(self, *args, who="op"):
        if args[0] in ("verify", "review") and "--submission" not in args:
            args = (*args, "--submission", self.act("show", args[1])["submission"])
        return aw.run(self.room, ["--actor", who, *map(str, args)])

    def race(self, *calls):
        gate = threading.Barrier(len(calls))

        def run(fn):
            gate.wait(timeout=10)
            try:
                return fn()
            except ValueError:
                return None
        with ThreadPoolExecutor(len(calls)) as pool:
            return list(pool.map(run, calls))

    def test_snapshot_failure_and_retry(self):
        args = ("add", "Calibrate", "--key", "run-1")
        with patch.object(engine, "checkpoint", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(ValueError, "Write committed") as caught:
                self.act(*args)
        self.assertEqual(caught.exception.result, {"task": 1})
        self.assertEqual(self.act(*args), {"task": 1})
        with self.assertRaises(ValueError):
            self.act(*args, "--consequential")
        with self.assertRaises(ValueError):
            self.act("note", "x", "--source", "fixture", "--key", "run-1")
        self.assertEqual(self.act(*args, who="other"), {"task": 2})
        self.assertEqual(len(self.act("resume")["tasks"]), 2)

    def test_racing_keys_and_rollback(self):
        note = lambda: self.act("note", "calibrated", "--source", "test", "--key", "n")
        self.assertEqual(self.race(note, note), [{"note": 1}, {"note": 1}])
        self.assertEqual(len(self.act("find", "calibrated")), 1)
        with self.assertRaises(ValueError):
            self.act("queue", "q", "op", "audit", "--key", "q")
        self.act("register", "Inspect", "audit")
        queue = ("queue", "q", "op", "audit", "--key", "q")
        original = self.act(*queue)
        self.act("work")
        self.assertEqual(original, self.act(*queue))
        self.assertEqual(self.act("work"), [])

    def test_uncertainty_receipt_verification_and_acceptance(self):
        self.act("add", "Prepare proof", "--consequential")
        self.act("add", "Use proof", "--after", 1)
        claim = self.act("claim", 1)["claim"]
        with self.assertRaises(ValueError):
            self.act("finish", 1, "--evidence", "receipt")
        self.act("finish", 1, "--claim", claim, "--evidence", "receipt", "--uncertain")
        self.assertEqual(self.act("show", 1)["stage"], "uncertain")
        for args in [("review", 1, "--outcome", "approve", "--proof", "yes"),
                     ("claim", 2)]:
            with self.assertRaises(ValueError):
                self.act(*args, who="peer")
        verify = ("verify", 1, "--outcome", "verified", "--proof", "read back")
        with self.assertRaises(ValueError):
            self.act(*verify)
        self.act(*verify, who="peer")
        self.assertEqual(self.act("show", 2)["status"], "blocked")
        self.act("review", 1, "--outcome", "approve", "--proof", "accepted", who="peer")
        self.assertEqual(self.act("show", 1)["stage"], "accepted")
        self.act("claim", 2)

    def test_claim_revocation_and_same_actor(self):
        self.act("add", "Plan")
        old = self.act("claim", 1)["claim"]
        self.act("revoke", 1, "--claim", old, "--proof", "cancelled")
        current = self.act("claim", 1)["claim"]
        for args in [(), ("--claim", old)]:
            with self.assertRaises(ValueError):
                self.act("finish", 1, "--evidence", "late", *args)
        self.act("stop")
        self.act("start")
        fresh = self.act("claim", 1)["claim"]
        late = lambda: self.act("finish", 1, "--claim", current, "--evidence", "late")
        good = lambda: self.act("finish", 1, "--claim", fresh, "--evidence", "current")
        self.assertEqual(self.race(late, good)[0], None)
        self.assertEqual(self.act("show", 1)["evidence"], "current")

    def test_negative_decisions_and_transitive_rework(self):
        self.act("add", "A")
        self.act("add", "B", "--after", 1)
        self.act("add", "C", "--after", 2)
        for i in (1, 2):
            self.act("claim", i)
            self.act("finish", i, "--evidence", "original")
        self.act("claim", 3)
        self.act("review", 1, "--outcome", "request-revision", "--proof", "recount")
        self.assertEqual(self.act("show", 3)["blocked_by"], [1])
        with self.assertRaises(ValueError):
            self.act("finish", 3, "--evidence", "late")
        with self.assertRaises(ValueError):
            self.act("review", 1, "--outcome", "approve", "--proof", "changed mind")
        for outcome in ("reject", "approve"):
            token = self.act("claim", 1, "--rework")["claim"]
            self.act("finish", 1, "--claim", token, "--evidence", "recounted")
            self.act("verify", 1, "--outcome", "verified", "--proof", "readback", who="peer")
            self.act("review", 1, "--outcome", outcome, "--proof", "decision", who="peer")
            if outcome == "reject":
                self.assertEqual(self.act("show", 3)["status"], "blocked")
        self.assertIn("original", [r["proof"] for r in self.act("show", 1)["history"]])
        self.assertTrue(self.act("show", 2)["obsolete"])
        self.assertEqual(self.act("show", 3)["status"], "blocked")
        self.assertIsNone(self.act("show", 3)["claim"])

    def snapshot(self):
        receipt = self.act("checkpoint")
        return self.room / "checkpoints" / receipt["file"], receipt["sha256"]

    def restore(self, point, name="restored"):
        target = self.base / name
        self.act("restore", point[0], target, "--sha256", point[1])
        self.room = target
        self.assertTrue(self.act("status")["paused"])
        self.act("start")

    def resolve(self, row, outcome, **changes):
        doc = dict(hold=row["id"], kind=row["kind"], item=row["item"],
                   outcome=outcome, proof="Independent log, entry 7")
        doc.update(changes)
        path = self.base / "history.json"
        path.write_text(json.dumps(doc), encoding="utf8")
        flags = ["--authorize-retry"] if outcome == "not-run" and row["kind"] != "delivery" else []
        return self.act("reconcile", row["id"], path, *flags)

    def test_restored_jobs_need_independent_history(self):
        self.act("register", "Auditor", "audit")
        for name in ("prior", "cancel", "missing"):
            self.act("queue", name, "op", "audit")
        point = self.snapshot()
        self.assertEqual(self.act("work")[0]["completed"], "prior")
        self.act("stop")
        self.assertEqual(self.act("job", "cancel")["status"], "cancelled")
        self.restore(point)
        self.assertEqual(self.act("work"), [])
        holds = {h["item"]: h for h in self.act("holds")}
        for change in ({"item": "other"}, {"proof": " "}, {"hold": "other"}):
            with self.assertRaises(ValueError):
                self.resolve(holds["missing"], "not-run", **change)
        with self.assertRaises(ValueError):
            self.resolve(holds["missing"], "unknown")
        self.resolve(holds["prior"], "completed")
        self.resolve(holds["cancel"], "cancelled")
        self.assertEqual(self.act("job", "prior")["status"], "reported")
        self.assertEqual(self.act("job", "cancel")["status"], "cancelled")
        self.assertEqual(self.act("job", "missing")["status"], "held")
        self.assertEqual(self.act("work"), [])
        with self.assertRaises(ValueError):
            self.resolve(holds["prior"], "not-run")
        self.restore(self.snapshot(), "again")
        self.assertEqual(self.act("work"), [])
        self.assertEqual(len(self.act("brief")["holds"]), 1)
        with self.assertRaises(ValueError):
            self.resolve(holds["missing"], "not-run")

    def test_deliberate_readmission_requires_separate_authorization(self):
        self.act("register", "Checker", "audit")
        self.act("queue", "safe", "op", "audit")
        self.restore(self.snapshot())
        row = self.act("holds")[0]
        record = self.base / "entry.json"
        record.write_text(json.dumps(dict(hold=row["id"], kind="job", item="safe",
                                          proof="Execution log shows no run", outcome="not-run")))
        with self.assertRaises(ValueError):
            self.act("reconcile", row["id"], record)
        self.assertEqual(self.act("work"), [])
        self.act("reconcile", row["id"], record, "--authorize-retry")
        self.assertEqual(self.act("work")[0]["completed"], "safe")
        self.assertEqual(self.act("work"), [])

    def test_restored_uncertainty_is_not_a_retry_license(self):
        self.act("add", "Inspect", "--consequential")
        token = self.act("claim", 1)["claim"]
        self.act("finish", 1, "--claim", token, "--evidence", "timeout", "--uncertain")
        self.restore(self.snapshot())
        row = self.act("holds")[0]
        with self.assertRaises(ValueError):
            self.resolve(row, "not-run")
        with self.assertRaises(ValueError):
            self.act("claim", 1)
        self.resolve(row, "completed")
        self.assertEqual(self.act("show", 1)["stage"], "submitted")
        self.assertEqual(self.act("show", 1)["evidence"], "timeout")

    def test_cli_reports_committed_failure(self):
        (self.room / "checkpoints").write_text("synthetic obstruction")
        args = [sys.executable, "-B", str(self.room / "aw.py"), "--actor", "op",
                "add", "Scale", "--key", "scale-1"]
        for _ in range(2):
            result = subprocess.run(args, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 2)
            info = json.loads(result.stderr)
            self.assertTrue(info["committed"])
            self.assertFalse(info["snapshot"])
            self.assertEqual(info["result"], {"task": 1})
        self.assertEqual(len(self.act("resume")["tasks"]), 1)

    def test_one_snapshot_for_brief(self):
        self.act("add", "Scale")
        with closing(sqlite3.connect(self.room / aw.DB)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        original = aw.evidence.context

        def interleave(conn):
            self.act("claim", 1)
            return original(conn)

        with patch.object(aw.evidence, "context", side_effect=interleave):
            brief = self.act("brief")
        self.assertEqual(brief["policy"]["occupied"], 0)
        self.assertIsNone(brief["tasks"][0]["owner"])
        self.assertEqual(self.act("status")["occupied"], 1)

    def test_batch_cannot_consume_new_work_after_restart(self):
        self.act("register", "Check", "audit")
        self.act("queue", "first", "op", "audit")
        self.act("queue", "second", "op", "audit")
        real = engine.checkpoint
        interrupted = False

        def between_jobs(conn, root):
            nonlocal interrupted
            result = real(conn, root)
            if not interrupted:
                interrupted = True
                self.act("stop")
                self.act("start")
                self.act("queue", "fresh", "op", "audit")
            return result

        with patch.object(engine, "checkpoint", side_effect=between_jobs):
            with self.assertRaisesRegex(ValueError, "interrupted"):
                self.act("work", "--limit", 2)
        self.assertEqual(self.act("job", "first")["status"], "done")
        self.assertEqual(self.act("job", "second")["status"], "cancelled")
        self.assertEqual(self.act("job", "fresh")["status"], "queued")

    def test_failed_verification_requires_a_new_attempt(self):
        self.act("add", "Check count", "--consequential")
        self.act("add", "Use count", "--after", 1)
        old = self.act("claim", 1)["claim"]
        self.act("finish", 1, "--claim", old, "--evidence", "three")
        self.act("verify", 1, "--outcome", "uncertain", "--proof", "not legible", who="peer")
        self.assertEqual(self.act("show", 1)["stage"], "uncertain")
        self.act("verify", 1, "--outcome", "failed", "--proof", "saw four", who="peer")
        self.assertEqual(self.act("show", 1)["stage"], "rejected")
        fresh = self.act("claim", 1, "--rework")["claim"]
        with self.assertRaises(ValueError):
            self.act("finish", 1, "--claim", old, "--evidence", "late")
        self.act("finish", 1, "--claim", fresh, "--evidence", "four")
        self.assertEqual(self.act("show", 2)["status"], "blocked")
        self.assertIn("three", [r["proof"] for r in self.act("show", 1)["history"]])

    def test_recovered_task_and_delegation(self):
        self.act("register", "Operator", "manual", who="peer")
        request = ("delegate", "peer", "one", "Read fictional log")
        self.act(*request)
        self.act("add", "Prepare", "--consequential", "--key", "first")
        token = self.act("claim", 1)["claim"]
        self.restore(self.snapshot())
        self.assertEqual(self.act("add", "Prepare", "--consequential", "--key", "first"),
                         {"task": 1})
        self.assertFalse(self.act("resume", who="peer")["inbox"])
        with self.assertRaises(ValueError):
            self.act(*request)
        with self.assertRaises(ValueError):
            self.act("claim", 1)
        with self.assertRaises(ValueError):
            self.act("finish", 1, "--claim", token, "--evidence", "late")
        holds = {h["kind"]: h for h in self.act("holds")}
        self.resolve(holds["delivery"], "completed")
        self.resolve(holds["task"], "completed")
        self.assertEqual(self.act("show", 1)["stage"], "submitted")
        with self.assertRaises(ValueError):
            self.act("claim", 1)
        self.assertFalse(self.act("deliveries")[0]["finished"])
        self.assertEqual(self.act("deliveries")[0]["disposition"], "completed")

    def test_interrupted_action_and_late_reply(self):
        self.act("register", "Reviewer", "manual", who="peer")
        self.act("delegate", "peer", "r", "Review")
        self.act("ack", "op", "r", who="peer")
        self.act("add", "Act", "--consequential")
        claim = self.act("claim", 1)["claim"]
        self.act("stop")
        self.act("start")
        with self.assertRaises(ValueError):
            self.act("reply", "op", "r", "delayed", "--proof", "fixture", who="peer")
        with self.assertRaises(ValueError):
            self.act("claim", 1)
        hold = next(h for h in self.act("holds") if h["kind"] == "task")
        self.resolve(hold, "not-run")
        fresh = self.act("claim", 1)["claim"]
        with self.assertRaises(ValueError):
            self.act("finish", 1, "--claim", claim, "--evidence", "late")
        self.act("finish", 1, "--claim", fresh, "--evidence", "fresh")
        self.assertEqual(self.act("show", 1)["stage"], "submitted")

    def test_reassignment_and_concurrent_revocation(self):
        self.act("add", "Plan")
        old = self.act("claim", 1)["claim"]
        self.act("release", 1, "--claim", old)
        fresh = self.act("claim", 1, who="peer")["claim"]
        for who in ("op", "peer"):
            with self.assertRaises(ValueError):
                self.act("finish", 1, "--claim", old, "--evidence", "late", who=who)
        finish = lambda: self.act("finish", 1, "--claim", fresh, "--evidence", "ok", who="peer")
        revoke = lambda: self.act("revoke", 1, "--claim", fresh, "--proof", "halt")
        self.assertEqual(sum(bool(r) for r in self.race(finish, revoke)), 1)
        self.assertEqual(self.act("status")["occupied"], 0)

    def test_review_disposition_sources_and_reverification(self):
        path = self.base / "limit.txt"
        path.write_text("20 kg", encoding="utf8")
        old = self.act("ingest", "limit", path, "--key", "source")["sha"]
        self.act("add", "Pack")
        self.act("add", "Dispatch", "--after", 1)
        self.act("claim", 1)
        self.act("finish", 1, "--evidence", old)
        path.write_text("15 kg", encoding="utf8")
        with self.assertRaises(ValueError):
            self.act("ingest", "limit", path, "--key", "source")
        new = self.act("ingest", "limit", path, "--replaces", old)["sha"]
        review = ("review", 1, "--document", "limit", new, "--proof", "Repack required")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.act(*review)
        self.act(*review, "--outcome", "request-revision")
        with self.assertRaises(ValueError):
            self.act("claim", 2)
        token = self.act("claim", 1, "--rework")["claim"]
        with self.assertRaises(ValueError):
            self.act("finish", 1, "--claim", token, "--evidence", old)
        self.act("finish", 1, "--claim", token, "--evidence", new)
        verify = ("verify", 1, "--outcome", "verified", "--proof", "readback")
        self.act(*verify, who="peer")
        path.write_text("10 kg", encoding="utf8")
        latest = self.act("ingest", "limit", path, "--replaces", new)["sha"]
        approve = ("review", 1, "--outcome", "approve", "--proof", "checked")
        with self.assertRaises(ValueError):
            self.act(*approve, who="peer")
        self.act(*approve, "--document", "limit", latest, who="peer")
        with self.assertRaises(ValueError):
            self.act(*approve, who="peer")
        self.act(*verify, who="peer")
        self.act(*approve, who="peer")
        self.act("claim", 2)
        self.assertEqual([s["sha"] for s in self.act("show", 1)["sources"]], [old, new, latest])
