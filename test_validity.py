"""Adversarial ordering of independent fictional room operations."""
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch

import aw
import engine
import provider_io
from test_objectives import RoomCase


class Validity(RoomCase):
    def submit(self, task, text, *args, redo=False):
        token = self.act("claim", task, *(["--rework"] if redo else []))["claim"]
        return self.act("finish", task, "--claim", token, "--evidence", text, *args)["submission"]

    def decide(self, task, sha, action="verify", outcome="verified"):
        return aw.run(self.room, ["--actor", "checker", action, str(task), "--submission", sha,
                                   "--outcome", outcome, "--proof", "Reviewed exact revision"])

    def accept(self, task, sha):
        self.decide(task, sha)
        self.decide(task, sha, "review", "approve")

    def test_same_text_different_attempt_and_resource(self):
        self.act("add", "Print", "--consequential", "--resource", "tray")
        self.act("add", "Another", "--resource", "tray")
        old = self.submit(1, "copy")
        self.accept(1, old)
        self.decide(1, old, "review", "request-revision")
        new = self.submit(1, "copy", redo=True)
        self.assertNotEqual(new, old)
        with self.assertRaises(ValueError):
            self.decide(1, old)
        self.decide(1, new)
        with self.assertRaises(ValueError):
            self.decide(1, old, "review", "approve")
        with self.assertRaises(ValueError):
            self.act("claim", 2)
        self.decide(1, new, "review", "approve")
        self.act("claim", 2)

    def test_chain_requires_explicit_revalidation(self):
        self.act("note", "Station A", "--source", "map")
        self.act("add", "Select")
        self.act("add", "Compute tariff", "--after", 1)
        self.act("add", "Display", "--after", 2)
        first = self.submit(1, "note 1")
        second = self.submit(2, "zone 4")
        token = self.act("claim", 3)["claim"]
        self.act("note", "Station B", "--source", "notice", "--supersedes", 1)
        self.assertIsNone(self.act("show", 3)["claim"])
        self.decide(1, first, "review", "reject")
        self.accept(1, self.submit(1, "Station B", "--note", 2, redo=True))
        self.assertTrue(self.act("show", 2)["obsolete"])
        with self.assertRaises(ValueError):
            self.act("claim", 3)
        args = ("revalidate", 2, "--submission", second, "--proof", "Both in same zone", "--basis")
        with self.assertRaises(ValueError):
            self.act(*args, "wrong", who="peer")
        info = self.act("show", 2)
        same = self.act(*args, info["basis"], who="peer")
        self.accept(2, same["submission"])
        self.act("claim", 3)
        with self.assertRaises(ValueError):
            self.act("finish", 3, "--claim", token, "--evidence", "old")

    def test_cancel_in_original_room(self):
        self.goal()
        self.act("add", "Test", "--goal", "plan", 1, "--consequential", "--resource", "bench")
        self.act("add", "More", "--resource", "bench")
        self.submit(1, "Checked")
        for kind, item in (("task", 1), ("goal", "plan")):
            with self.assertRaises(ValueError):
                self.act("scope", kind, item, "cancel", "--proof", "wrong", who="other")
        self.act("scope", "goal", "plan", "cancel", "--proof", "discontinued")
        hold = self.act("holds")[0]
        path = self.base / "record"
        path.write_text(json.dumps(dict(kind="task", item="1", hold=hold["id"],
                                        outcome="cancelled", proof="Bench inspected and free")))
        with self.assertRaises(ValueError):
            self.act("reconcile", hold["id"], path, who="other")
        with self.assertRaises(ValueError):
            self.act("claim", 2)
        self.act("reconcile", hold["id"], path)
        self.act("claim", 2)

    def test_late_observation_after_claim_ends(self):
        path = self.base / "fixture"
        path.write_text("Gate one")
        self.act("ingest", "map", path)
        self.act("add", "Read")
        token = self.act("claim", 1)["claim"]
        self.act("prepare", "p", "local", "review", "Gate?", "--passage", 1,
                 "--task", 1, "--claim", token)
        packet = self.act("issue", "p")
        for op, status in (("record", "uncertain"), ("observe", "completed")):
            receipt = provider_io.normalize(packet, "same", status, "Gate one", "Record")
            path.write_text(json.dumps(receipt))
            self.act(op, "p", path)
            if op == "record":
                self.act("finish", 1, "--evidence", "read")
                self.assertEqual(self.act("packet", "p")["state"], "reported")
        p = self.act("packet", "p")
        self.assertEqual(len(p["observations"]), 2)
        self.assertEqual(p["receipt"]["status"], "uncertain")
        self.act("check-result", "p", "--outcome", "verified", "--digest", p["receipt_digest"],
                 "--proof", "Checked original", who="peer")
        self.assertFalse(self.act("packet", "p")["current_authority"])
        with self.assertRaises(ValueError):
            self.act("issue", "p")

    def test_large_prompt_never_reserves(self):
        source = self.base / "input"
        source.write_text("q"*3100)
        self.act("ingest", "large", source)
        self.act("register", "Check", "review")
        self.act("limits", "--slots", 2, "--tokens", 5000, "--micros", 0)
        self.act("prepare", "p", "local", "extract", "Check", "--passage", 1)
        a = SimpleNamespace(cli=self.base/"llama-cli", model=self.base/"fake.gguf",
                            timeout=2, actor="op", ticket="one", room=self.room, request="p")
        a.cli.touch()
        a.model.touch()
        with self.assertRaisesRegex(ValueError, "large"):
            provider_io.local(a)
        self.assertEqual(self.act("packet", "p")["state"], "prepared")
        self.assertEqual(self.act("status")["tokens_reserved"], 0)

    def test_failed_snapshot_then_repeated_key(self):
        create = ("add", "Once", "--key", "intent")
        with patch.object(engine, "checkpoint", side_effect=OSError("full")):
            with self.assertRaisesRegex(ValueError, "Write committed"):
                self.act(*create)
        for _ in range(4):
            self.assertEqual(self.act(*create)["task"], 1)
        self.assertEqual(len(self.act("points")), 1)
        with closing(sqlite3.connect(self.room/"checkpoints"/"history.sqlite")) as db:
            db.execute("UPDATE blobs SET body=x'01'")
            db.commit()
        self.act(*create)
        points = self.act("points")
        self.assertEqual(len(points), 1)
        self.act("protect", points[0]["id"])
