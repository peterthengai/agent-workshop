"""Synthetic, offline integration and race tests."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import shutil
import subprocess
import unittest
from unittest.mock import patch

from test_objectives import RoomCase


class Harness(RoomCase):
    def setUp(self):
        super().setUp()
        self.repo = self.base / "checkout"
        self.repo.mkdir()
        self.file = self.repo / "README.md"
        self.file.write_text("old")
        self.act("limits", "--slots", 8, "--tokens", 200, "--micros", 100)

    def claim(self, n, path, *args):
        return self.act("claim", n, "--repo", self.repo, "--file", path, *args)

    def test_files(self):
        for name in ("first", "second", "third"):
            self.act("add", name)
        (self.repo / "src").mkdir()
        token = self.claim(1, "README.md")["claim"]
        with self.assertRaises(ValueError):
            self.claim(2, "readme.md")
        self.claim(2, "src/README.md")
        with self.assertRaises(ValueError):
            self.claim(3, "src")
        self.act("release", 1, "--claim", token)
        self.claim(3, "README.md")
        self.assertEqual(len(self.act("files")), 2)

    def test_hardlinks_and_boundary(self):
        self.act("add", "A")
        self.act("add", "B")
        os.link(self.file, self.repo / "same")
        self.claim(1, "same")
        for name in ("README.md", "../room", ".git/config", "x:stream", "x\\..\\y", "CON"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.claim(2, name)
        self.assertFalse(self.act("show", 2)["claim"])

    def test_transfer_drift_and_review(self):
        self.act("add", "work")
        prior = self.claim(1, "README.md")
        offer = self.act("offer", "task", 1, "b", "--claim", prior["claim"])["offer"]
        self.act("accept", offer, who="b")
        self.file.write_text("someone changed this")
        with self.assertRaises(ValueError):
            self.act("file-check", 1, "--repo", self.repo, "--expect", prior["baseline"]["fingerprint"], who="b")
        with self.assertRaises(ValueError):
            self.act("finish", 1, "--evidence", "no review", who="b")
        now = self.act("file-check", 1, "--repo", self.repo, who="b")
        self.assertIn("tree", now["changed"])
        self.act("finish", 1, "--evidence", "reviewed", "--repo", self.repo,
                 "--fingerprint", now["current"]["fingerprint"], who="b")
        self.assertEqual(self.act("files"), [])
        self.assertTrue(self.act("files", "--task", 1)[0]["final"])

    @unittest.skipUnless(shutil.which("git"), "Git missing")
    def test_index_changes(self):
        def git(*args):
            subprocess.check_call(["git", "-C", str(self.repo), "-c", "core.hooksPath=disabled",
                                   "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                                   "-c", "commit.gpgSign=false", *args], stdout=subprocess.DEVNULL)
        git("init", "-q")
        git("add", "README.md")
        git("commit", "-qm", "fixture")
        self.act("add", "Git test")
        self.claim(1, "README.md", "--git")
        self.file.write_text("replacement")
        git("add", "README.md")
        check = self.act("file-check", 1, "--repo", self.repo)
        self.assertEqual(check["changed"], ["tree", "index"])
        git("commit", "-qm", "replacement")
        self.assertIn("head", self.act("file-check", 1, "--repo", self.repo)["changed"])

    def test_selective_recovery(self):
        self.act("session-open", "work", "--include", "notes", "tasks")
        self.act("note", "secret", "--source", "fixture")
        self.act("add", "status")
        self.act("send", "a", "id", "confidential")
        self.act("note", "update", "--source", "later", "--supersedes", 1, who="b")
        self.act("claim", 1, who="b")
        self.act("session-close", "work")
        self.act("add", "other")
        r = self.act("session-resume", "work")
        self.assertEqual(len(r["events"]), 2)
        self.assertEqual(r["events"][0]["current"]["current_note"], 2)
        self.assertEqual(r["events"][1]["current"]["owner"], "b")
        for word in ("secret", "confidential", "other"):
            self.assertNotIn(word, json.dumps(r))
        with self.assertRaises(ValueError):
            self.act("session-resume", "work", who="a")

    def test_review_and_invalidation(self):
        self.act("note", "input", "--source", "paper")
        self.act("add", "method")
        self.act("claim", 1)
        with self.assertRaises(ValueError):
            self.act("distill", "method", 1)
        self.act("finish", 1, "--evidence", "tested", "--note", 1)
        self.act("distill", "method", 1, "--step", "Repeat the test")
        with self.assertRaises(ValueError):
            self.act("skill", "method")
        with self.assertRaises(ValueError):
            self.act("decide-lesson", "method", "approve", "--proof", "self")
        self.act("decide-lesson", "method", "approve", "--proof", "confirmed", who="r")
        self.assertIn("Repeat the test", self.act("skill", "method")["markdown"])
        self.act("note", "correction", "--source", "new", "--supersedes", 1)
        with self.assertRaises(ValueError):
            self.act("skill", "method")

    def pool(self, parallel=3):
        for who in ["op", "b", "c"]:
            self.act("register", "worker", "manual", who=who)
        self.act("pool", "group", "--parallel", parallel, "--tokens", 100, "--micros", 60,
                 "--runs", 5, "--depth", 1, "--retries", 1, "--seconds", 300)
        self.act("admit", "group", "root", "--tokens", 20, "--micros", 10)

    def child(self, name, *args, who="op"):
        return self.act("admit", "group", name, "--parent", "root", "--tokens", 20,
                        "--micros", 15, *args, who=who)

    def settle(self, name, value=10):
        return self.act("settle", name, "--tokens", 10, "--micros", value)

    def test_race(self):
        self.pool(2)
        def go(who):
            try:
                self.child(who, who=who)
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(2) as workers:
            self.assertEqual(sum(workers.map(go, ("b", "c"))), 1)
        self.assertEqual(self.act("pools")[0]["active"], 2)

    def test_tree(self):
        self.pool()
        self.child("one")
        with self.assertRaises(ValueError):
            self.settle("root")
        with self.assertRaises(ValueError):
            self.act("admit", "group", "deep", "--parent", "one", "--tokens", 1, "--micros", 1)
        self.settle("one")
        self.child("two", "--retry", "one")
        self.settle("two")
        with self.assertRaises(ValueError):
            self.child("three", "--retry", "two")
        self.child("four")
        self.settle("four")
        with self.assertRaises(ValueError):
            self.child("five")
        self.assertEqual(self.act("pools")[0]["committed_micros"], 55)

    def test_overrun(self):
        self.pool()
        with self.assertRaises(ValueError):
            self.act("close", "root")
        self.child("one")
        self.assertTrue(self.settle("one", 40)["blocked"])
        self.assertEqual(self.act("status")["micros_reserved"], 50)
        with self.assertRaises(ValueError):
            self.child("next")

    def test_packet_gate_and_expiry(self):
        self.pool()
        self.act("ingest", "guide", self.file)
        for key in ("a", "b"):
            self.act("prepare", key, "codex", "extract", "Text?", "--passage", 1)
        with self.assertRaises(ValueError):
            self.act("issue", "a")
        with patch("budgets.time.time", return_value=10**12), self.assertRaises(ValueError):
            self.act("issue", "a", "--ticket", "root")
        self.act("issue", "a", "--ticket", "root")
        with self.assertRaises(ValueError):
            self.act("issue", "b", "--ticket", "root")
        self.act("halt-pool", "group")
        with self.assertRaises(ValueError):
            self.child("child")

    def test_restore(self):
        self.pool()
        self.act("session-open", "test")
        self.act("add", "fixture")
        self.claim(1, "README.md")
        self.restore()
        self.act("start")
        self.assertEqual(self.act("files"), [])
        self.assertTrue(self.act("session-resume", "test")["session"]["closed"])
        with self.assertRaises(ValueError):
            self.child("child")

    def test_dashboard(self):
        self.act("add", "<script>danger()</script>")
        self.act("add", "next", "--after", 1)
        self.assertEqual(self.act("dashboard")["tasks"][0]["needs"], "1")
        view = self.act("dashboard", "--html")
        self.assertNotIn("<script>danger", view)
        self.assertIn("&lt;script&gt;", view)
        self.assertNotIn("https://", view)

    def test_global_ceiling_and_unmanaged_bypass(self):
        self.pool()
        with self.assertRaises(ValueError):
            self.act("reserve", "loose", "--tokens", 2, "--micros", 1)
        self.act("pool", "other", "--parallel", 1, "--tokens", 200, "--micros", 100,
                 "--runs", 1, "--depth", 0, "--retries", 0, "--seconds", 60)
        with self.assertRaises(ValueError):
            self.act("admit", "other", "new", "--tokens", 200, "--micros", 90)
        with self.assertRaises(ValueError):
            self.act("admit", "other", "new", "--tokens", 50, "--micros", 0)
        self.act("admit", "other", "new", "--tokens", 50, "--micros", 20)
        self.assertEqual(self.act("status")["micros_reserved"], 30)
        self.act("stop")
        self.act("start")
        with self.assertRaises(ValueError):
            self.child("child")

    def test_wrong_ticket_owner_and_failed_issue_rollback(self):
        self.pool()
        self.act("ingest", "manual", self.file)
        self.act("prepare", "test", "codex", "extract", "Question", "--passage", 1, who="b")
        with self.assertRaises(ValueError):
            self.act("issue", "test", "--ticket", "root", who="b")
        with self.assertRaises(ValueError):
            self.act("issue", "test", "--ticket", "root")
        self.assertIsNone(self.act("dashboard")["runs"][0]["packet"])

    def test_messages_and_rejection(self):
        self.act("session-open", "test", "--include", "messages")
        self.act("send", "b", "ping", "private body")
        self.act("ack", "op", "ping", who="b")
        trace = self.act("session-resume", "test")
        self.assertTrue(trace["events"][0]["current"]["acknowledged"])
        self.assertNotIn("private body", json.dumps(trace))
        self.act("add", "work")
        self.act("claim", 1)
        self.act("finish", 1, "--evidence", "confirmed")
        self.act("distill", "practice", 1)
        self.act("decide-lesson", "practice", "reject", "--proof", "not reusable", who="b")
        with self.assertRaises(ValueError):
            self.act("skill", "practice")
