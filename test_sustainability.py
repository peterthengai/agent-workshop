"""Synthetic recovery, bounded context and scoped policy examples."""
from contextlib import closing
import json
import sqlite3
from unittest.mock import patch

import aw
import storage
from test_objectives import RoomCase


class Sustainability(RoomCase):
    def test_rollback_and_reviewed_retention(self):
        custom = self.room / "PROMPT.md"
        custom.write_text("A hand-written line")
        self.act("add", "Early")
        first = self.act("points")[0]["id"]
        self.act("protect", first)
        self.act("add", "Later")
        stale = self.act("retain", "--keep", 1)
        self.act("add", "Last")
        with self.assertRaises(ValueError):
            self.act("retain", "--keep", 1, "--apply", stale["plan"])
        plan = self.act("retain", "--keep", 1)
        self.assertEqual(len(plan["drop"]), 1)
        self.act("retain", "--keep", 1, "--apply", plan["plan"])
        self.assertEqual(len(self.act("points")), 2)
        dest = self.base / "restored"
        self.act("rollback", first, dest)
        self.assertEqual(self.act("show", 3)["title"], "Last")
        self.assertEqual(custom.read_bytes(), (dest / custom.name).read_bytes())
        self.room = dest
        self.assertTrue(self.act("status")["paused"])
        self.assertEqual(self.act("lineage")[-1]["source"], first)
        with self.assertRaises(ValueError):
            self.act("show", 2)

    def test_review_custom_guide(self):
        (self.room / "CLAUDE.md").write_text("Check the weather")
        with patch.object(aw, "GUIDE", aw.GUIDE + "A revised default."):
            self.restore()
        pending = [g for g in self.act("guides", "--text") if not g["chosen"]]
        self.assertEqual([g["prior_text"] for g in pending], ["Check the weather"])
        with self.assertRaises(ValueError):
            self.act("start")
        args = ("resolve-guide", "CLAUDE.md", "--proof", "Reviewed both versions", "--sha256")
        with self.assertRaises(ValueError):
            self.act(*args, "wrong")
        self.act(*args, pending[0]["installed"])
        self.act("start")

    def test_batch_is_atomic(self):
        self.act("register", "Auditor", "audit")
        for i in range(24):
            self.act("queue", "job" + str(i), "op", "audit")
        self.restore()
        batch = [{"hold": r["id"], "item": r["item"], "kind": r["kind"],
                  "outcome": "cancelled", "proof": "Log entry " + r["item"]} for r in self.act("holds")]
        self.assertEqual(len(batch), 24)
        path = self.base / "evidence.json"
        path.write_text(json.dumps(batch + [batch[0]]))
        with self.assertRaises(ValueError):
            self.act("reconcile-many", path)
        self.assertEqual(sum(r["resolution"] is None for r in self.act("holds")), 24)
        path.write_text(json.dumps(batch))
        self.assertEqual(len(self.act("reconcile-many", path)), 24)
        self.assertEqual([r["resolution"] for r in self.act("holds")], ["cancelled"] * 24)
        self.assertEqual(len(self.act("points")), 1)

    def test_context_caps_and_critical_items(self):
        source = self.base / "sample"
        source.write_text("Map route\n" * 1300)
        self.act("ingest", "guide", source)
        self.act("add", "Inspect")
        for i in range(1, 81):
            self.act("add", "Check", "--after", 1)
        self.act("add", "Travel")
        self.act("claim", 82)
        self.act("finish", 82, "--uncertain", "--evidence", "unconfirmed")
        self.assertTrue(self.act("brief")["compact"])
        report = self.act("startup", "--query", "map")
        self.assertFalse(report["missing"])
        self.assertIn({"waiting_on_prerequisites": 80}, report["required"])
        self.assertIn("uncertain", str(report["required"]))
        self.assertTrue(report["capped"] and report["overflow"])
        self.assertEqual(report["selected"][0]["more_refs"], 1021)
        self.assertEqual(len(self.act("startup", "--full", "--query", "map")["selected"][0]["refs"]), 1300)
        self.act("note", "A"*3000, "--source", "memo")
        self.assertTrue(self.act("changes")["items"][-1]["record"]["truncated"])

    def test_scopes_and_conflicts(self):
        self.goal()
        for body in ("Use train", "Use ferry"):
            self.act("requirement", "plan", 1, "policy", body, "--source", "letter", "--topic", "route")
        self.act("requirement", "plan", 1, "suggestion", "Try tram", "--source", "old",
                 "--expires", "2001-01-01")
        source = self.base / "sample"
        source.write_text("Check in early")
        sha = self.act("ingest", "guide", source)["sha"]
        self.act("insight", "lesson", "Arrive early", "--scope", "plan", 1, "--document", "guide", sha)
        self.act("promote", 1, "--outcome", "approve", "--proof", "checked", who="editor")
        report = self.act("startup")
        self.assertEqual(str(report["required"]).count("conflict"), 2)
        self.assertIn("expired", str(report["required"]))
        self.assertIn("Arrive early", str(report["selected"]))
        self.act("revise", "plan", 1, "Change route", "--source", "new instructions")
        self.assertNotIn("Arrive early", str(self.act("startup")["selected"]))
        self.assertEqual(self.act("detail", "requirement", 1)["applicability"], "retired")

    def test_expiring_exception(self):
        self.act("note", "Pier 1", "--source", "map")
        self.act("add", "Calculate fare")
        self.act("claim", 1)
        sub = self.act("finish", 1, "--evidence", "note 1")["submission"]
        self.act("note", "Pier 2", "--source", "new", "--supersedes", 1)
        args = ("revalidate", 1, "--submission", sub, "--basis", self.act("show", 1)["basis"],
                "--proof", "Fares identical", "--expires")
        with self.assertRaises(ValueError):
            self.act(*args, "2001-01-01", who="peer")
        self.act(*args, "2099-01-01", who="peer")
        self.assertEqual(self.act("show", 1)["submissions"][-1]["expires"], "2099-01-01")
        self.act("verify", 1, "--outcome", "verified", "--proof", "table", who="peer")
        self.act("review", 1, "--outcome", "approve", "--proof", "checked", who="peer")
        self.act("add", "Display", "--after", 1)
        self.act("claim", 2)
        with closing(sqlite3.connect(self.room / aw.DB)) as db, db:
            db.execute("UPDATE tasks SET exception_until='2001-01-01' WHERE id=1")
        self.assertTrue(self.act("show", 1)["obsolete"])
        with self.assertRaises(ValueError):
            self.act("finish", 2, "--evidence", "printed")

    def test_capacity_before_commit(self):
        with patch.object(storage, "MAX_DB", 1):
            with self.assertRaises(ValueError):
                self.act("add", "Too large")
        self.assertEqual(self.act("add", "Small")["task"], 1)
