"""Public CLI regressions using only new temporary rooms and invented records."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

import aw
import dispatch
import engine
import evidence


class Boundaries(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.room = self.base / "room"
        aw.init(self.room)

    def call(self, *args, actor="op", root=None):
        if args[0] in ("review", "verify"):
            args = (*args, "--submission", self.call("show", args[1], root=root)["submission"])
        return aw.run(root or self.room, ["--actor", actor, *map(str, args)])

    def source(self, text, prior=None, name="lift"):
        path = self.base / "input.txt"
        path.write_text(text, encoding="utf8")
        opts = ["--replaces", prior] if prior else []
        return self.call("ingest", name, path, *opts)["sha"]

    def accept(self, task):
        self.call("verify", task, "--outcome", "verified", "--proof", "checked", actor="peer")
        self.call("review", task, "--outcome", "approve", "--proof", "approved", actor="peer")

    def test_exact_result_outside_window(self):
        self.call("register", "Validator", "audit", actor="val")
        for i in range(52):
            self.call("queue", f"check{i}", "val", "audit")
        result = self.call("work")[0]
        listing = self.call("jobs")
        self.assertEqual((len(listing), listing[-1]["id"]), (50, "check2"))
        notice = self.call("resume")["inbox"][0]
        self.assertIn("job check0", notice["body"])
        self.call("ack", "val", "job.check0")
        self.assertEqual(self.call("job", "check0")["result"], result["result"])
        self.assertEqual(self.call("job", "check1")["status"], "queued")
        self.assertEqual(self.call("jobs"), listing)
        with self.assertRaises(ValueError):
            self.call("job", "check")

    def test_separate_scope_even_on_miss(self):
        sha = self.source("Cargo on Monday")
        self.call("register", "Manual", "lookup", actor="n")
        self.call("queue", "notes", "n", "lookup", "--query", "cargo")
        miss = self.call("work")[0]
        self.assertEqual((miss["scope"], miss["result"]), ("current_notes", []))
        self.assertEqual(self.call("job", "notes")["scope"], miss["scope"])
        self.call("register", "Imports", "recall", actor="d")
        for agent, op in [("n", "recall"), ("d", "lookup")]:
            with self.assertRaises(ValueError):
                self.call("queue", "wrong", agent, op, "--query", "cargo")
        for query in ("", "?", "x " * 65):
            with self.assertRaises(ValueError):
                self.call("queue", "invalid", "d", "recall", "--query", query)
        self.call("note", "Cargo on Friday", "--source", "manual")
        self.call("queue", "imports", "d", "recall", "--query", "cargo")
        self.call("queue", "old", "d", "recall", "--query", "Monday")
        new = self.source("Cargo on Sunday", sha)
        done, empty = self.call("work", "--limit", 2)
        self.assertEqual(done["result"], self.call("recall", "cargo"))
        self.assertEqual(done["result"][0]["sha"], new)
        self.assertEqual((empty["scope"], empty["result"]), ("current_documents", []))
        self.assertEqual(self.call("jobs")[0]["scope"], empty["scope"])
        self.assertEqual(self.call("job", "imports")["result"], done["result"])
        self.assertEqual(len(self.call("find", "cargo")), 1)

    def test_digest_blocks_claim_and_stale_finish_until_review(self):
        old = self.source("Cargo limit 450 kg")
        self.call("pin", "weights", 1, "450 kg", "--purpose", "decision")
        self.call("add", "Compute batches")
        self.call("add", "Load crates", "--after", 1)
        self.call("add", "Second load", "--after", 1)
        self.call("add", "Unrelated")
        self.call("claim", 1)
        proof = "Maximum 450 kilograms from lift, " + old
        self.call("finish", 1, "--evidence", proof)
        self.call("claim", 2)
        new = self.source("Cargo limit 200 kg", old)
        brief = self.call("brief")
        self.assertEqual(brief["review"], ["weights"])
        self.assertEqual(brief["task_review"], [
            {"task": 1, "name": "lift", "sha": old, "current_sha": new}])
        self.assertEqual([t["status"] for t in brief["tasks"]], ["blocked", "blocked", "ready"])
        self.assertIsNone(brief["tasks"][0]["owner"])
        with self.assertRaises(ValueError):
            self.call("claim", 3)
        with self.assertRaises(ValueError):
            self.call("finish", 2, "--evidence", "old load")
        self.call("claim", 4)
        self.call("finish", 4, "--evidence", "independent")
        with self.assertRaises(ValueError):
            self.call("release", 2)
        for name, sha in [("lift", old), ("wrong", new)]:
            with self.assertRaises(ValueError):
                self.call("review", 1, "--outcome", "approve", "--document", name, sha, "--proof", "wrong")
        self.call("review", 1, "--outcome", "approve", "--document", "lift", new, "--proof", "Recalculated at 200 kg", actor="peer")
        self.accept(1)
        shown = self.call("show", 1)
        self.assertEqual(shown["evidence"], proof)
        self.assertEqual([s["sha"] for s in shown["sources"]], [old, new])
        self.assertEqual(shown["sources"][-1]["proof"], "Recalculated at 200 kg")
        self.assertEqual(self.call("resume")["task_review"], [])
        with self.assertRaises(ValueError):
            self.call("review", 1, "--outcome", "approve", "--document", "lift", new, "--proof", "duplicate")
        self.call("claim", 2)
        self.assertEqual(self.call("brief")["review"], ["weights"])

    def test_transitive_and_multiple_sources(self):
        old = self.source("First")
        other = self.source("Second", name="dock")
        self.call("add", "A")
        self.call("add", "B", "--after", 1)
        self.call("add", "C", "--after", 2)
        self.call("claim", 1)
        self.call("finish", 1, "--evidence", "checked", "--document", "lift", old,
                  "--document", "dock", other)
        self.call("claim", 2)
        self.call("finish", 2, "--evidence", "derived")
        new = self.source("Changed", old)
        latest = self.source("Updated", other, "dock")
        self.assertEqual(self.call("resume")["tasks"][0]["blocked_by"], [1])
        self.call("review", 1, "--outcome", "approve", "--document", "lift", new, "--proof", "checked lift", actor="peer")
        with self.assertRaises(ValueError):
            self.call("claim", 3)
        self.call("review", 1, "--outcome", "approve", "--document", "dock", latest, "--proof", "checked dock", actor="peer")
        self.accept(1)
        old_result = self.call("show", 2)
        with self.assertRaises(ValueError):
            self.call("claim", 3)
        self.call("revalidate", 2, "--submission", old_result["submission"], "--basis",
                  old_result["basis"], "--proof", "Derived result unchanged", actor="peer")
        self.accept(2)
        self.call("claim", 3)
        self.source("First", new)
        with self.assertRaises(ValueError):
            self.call("finish", 3, "--evidence", "stale")

    def test_reject_stale_or_ambiguous_links(self):
        old = self.source("Identical")
        self.source("Identical", name="copy")
        self.call("add", "Plan")
        self.call("claim", 1)
        with self.assertRaises(ValueError):
            self.call("finish", 1, "--evidence", old)
        self.source("Edited", old)
        with self.assertRaises(ValueError):
            self.call("finish", 1, "--evidence", "checked", "--document", "lift", old)
        self.call("finish", 1, "--evidence", old, "--document", "copy", old)
        self.assertEqual(len(self.call("show", 1)["sources"]), 1)

    def test_historical_digest_and_repeat_content(self):
        old = self.source("Before")
        new = self.source("After", old)
        self.call("add", "Verify")
        self.call("claim", 1)
        with self.assertRaises(ValueError):
            self.call("finish", 1, "--evidence", "using " + old.upper())
        self.assertIsNone(self.call("show", 1)["evidence"])
        self.call("finish", 1, "--evidence", new.upper())
        self.source("After", self.source("Before", new))
        self.assertEqual(self.call("show", 1)["blocked_by"], [1])
        self.call("review", 1, "--outcome", "approve", "--document", "lift", new, "--proof", "rechecked", actor="peer")
        self.assertEqual(self.call("show", 1)["sources"][-1]["actor"], "peer")
        self.assertEqual(self.call("resume")["task_review"], [])

    def test_schema_three_restore_preserves_old_result_and_infers_stale_link(self):
        old = self.base / "old.sqlite3"
        with closing(sqlite3.connect(old)) as db:
            db.executescript(aw.SCHEMA + engine.SCHEMA + evidence.SCHEMA + dispatch.SCHEMA)
            for i, text in enumerate(("old", "new"), 1):
                sha = evidence.fingerprint(text.encode())
                db.execute("""INSERT INTO documents(name,kind,sha,original,author,previous)
                              VALUES('file','record',?,?,'op',?)""", (sha, text.encode(), i-1 or None))
                db.execute("INSERT INTO passages VALUES(?,?,1,'','',?)", (i, i, text))
                db.execute("INSERT INTO words(rowid,body) VALUES(?,?)", (i, text))
                if i == 1:
                    db.execute("INSERT INTO tasks(title,owner,evidence) VALUES('A','op',?)", (sha,))
            db.execute("INSERT INTO tasks(title,dependency) VALUES('B',1)")
            db.execute("INSERT INTO agents(name,role,capability) VALUES('n','Notes','lookup')")
            db.execute("""INSERT INTO jobs(id,agent,requester,operation,query,status,result)
                          VALUES('prior','n','op','lookup','word','done','[]')""")
            db.commit()
        digest = engine.digest(old)
        target = self.base / "restored"
        receipt = self.call("restore", old, target, "--sha256", digest)
        self.assertEqual(receipt["checkpoint"]["schema"], aw.contracts.describe()["schema"])
        self.assertEqual(engine.digest(old), digest)
        self.assertEqual(self.call("status", root=target)["paused"], 1)
        self.assertEqual(self.call("job", "prior", root=target)["scope"], "current_notes")
        self.assertEqual(self.call("resume", root=target)["tasks"][0]["status"], "blocked")
        self.call("review", 1, "--outcome", "approve", "--document", "file", sha, "--proof", "verified", root=target, actor="peer")
        vault = self.base / "vault"
        saved = self.call("backup", vault, root=target)
        again = self.base / "again"
        self.call("recover", vault, saved["sha256"], again)
        self.assertEqual(self.call("show", 1, root=again)["submissions"],
                         self.call("show", 1, root=target)["submissions"])
        self.assertEqual(self.call("resume", root=again)["tasks"][0]["status"], "blocked")
        self.assertTrue(self.call("show", 2, root=again)["held"])
