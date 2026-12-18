"""Offline objective and scheduling contracts."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import unittest

import aw


class RoomCase(unittest.TestCase):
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

    def goal(self):
        self.act("goal", "plan", "Plan trip", "--source", "request 1")

    def restore(self):
        snap = self.act("checkpoint")
        dest = self.base / "copy"
        self.act("restore", self.room / "checkpoints" / snap["file"], dest, "--sha256", snap["sha256"])
        self.room = dest
        self.assertTrue(self.act("status")["paused"])


class Objectives(RoomCase):
    def test_nested_controls(self):
        self.goal()
        self.act("goal", "sub", "Tickets", "--parent", "plan", "--source", "request")
        for g in ("plan", "sub", "plan"):
            self.act("add", "Trip", "--goal", g, 1)
        prior = self.act("claim", 1)["claim"]
        for kind, item, action in [("goal", "plan", "pause"), ("goal", "sub", "cancel"),
                                   ("task", 3, "cancel"), ("goal", "plan", "resume")]:
            self.act("scope", kind, item, action, "--proof", "operator")
        self.assertEqual([r["status"] for r in self.act("resume")["tasks"]],
                         ["ready", "blocked", "blocked"])
        self.act("claim", 1)
        with self.assertRaises(ValueError):
            self.act("finish", 1, "--claim", prior, "--evidence", "late")
        for kind, item in [("goal", "sub"), ("task", 3)]:
            with self.assertRaises(ValueError):
                self.act("scope", kind, item, "resume", "--proof", "wrong")

    def test_revisions(self):
        self.goal()
        for kind in ("policy", "instruction", "dependency", "preference", "suggestion"):
            self.act("requirement", "plan", 1, kind, "Consider timing", "--source", "row 2")
        self.act("add", "First", "--goal", "plan", 1)
        self.act("add", "Next", "--after", 1)
        self.act("claim", 1)
        self.act("finish", 1, "--evidence", "checked")
        self.act("claim", 2)
        self.act("revise", "plan", 1, "New route", "--source", "request 2")
        with self.assertRaises(ValueError):
            self.act("associate", 1, "plan", 1)
        self.act("associate", 1, "plan", 2)
        with self.assertRaises(ValueError):
            self.act("claim", 2)
        self.act("verify", 1, "--outcome", "verified", "--proof", "checked", who="peer")
        self.act("review", 1, "--outcome", "approve", "--proof", "safe", who="peer")
        self.act("claim", 2)
        self.restore()
        data = self.act("objective", "plan")
        self.assertEqual((len(data["versions"]), len(data["requirements"])), (2, 5))
        self.assertEqual(data["tasks"][0]["revision"], 2)
        self.assertTrue(self.act("show", 2)["held"])

    def test_accepted_transfer(self):
        self.goal()
        self.act("add", "Review", "--goal", "plan", 1)
        old = self.act("claim", 1)["claim"]
        offer = self.act("offer", "task", 1, "next", "--claim", old)["offer"]
        self.assertEqual(self.act("show", 1)["owner"], "op")
        with self.assertRaises(ValueError):
            self.act("accept", offer, who="stranger")
        fresh = self.act("accept", offer, who="next")["claim"]
        self.assertNotEqual(old, fresh)
        with self.assertRaises(ValueError):
            self.act("finish", 1, "--claim", old, "--evidence", "late")
        self.act("finish", 1, "--claim", fresh, "--evidence", "ok", who="next")
        offer = self.act("offer", "goal", "plan", "next")["offer"]
        self.act("accept", offer, who="next")
        self.assertEqual(self.act("goals")[0]["owner"], "next")
        with self.assertRaises(ValueError):
            self.act("accept", offer, who="next")

    def test_join_cycle_and_rejection(self):
        self.act("add", "One")
        self.act("add", "Two")
        self.act("add", "Both", "--after", 1, "--after", 2)
        self.act("add", "Last")
        self.act("depend", 4, 3)
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.act("depend", 2, 4)
        for task in (1, 2):
            with self.assertRaises(ValueError):
                self.act("claim", 3)
            self.act("claim", task)
            self.act("finish", task, "--evidence", "checked")
        self.act("claim", 3)
        self.act("finish", 3, "--evidence", "merged")
        self.act("claim", 4)
        self.act("review", 2, "--outcome", "reject", "--proof", "wrong")
        with self.assertRaises(ValueError):
            self.act("finish", 4, "--evidence", "late")
        self.assertEqual(self.act("show", 4)["blocked_by"], [2])

    def test_shared_resource_race(self):
        for title in ("red", "blue"):
            self.act("add", title, "--resource", "press", "--resource", title)
        gate = threading.Barrier(2)

        def attempt(n):
            gate.wait(timeout=10)
            try:
                return self.act("claim", n)["claimed"]
            except ValueError:
                return None
        with ThreadPoolExecutor(2) as pool:
            winners = list(filter(bool, pool.map(attempt, (1, 2))))
        self.assertEqual(len(winners), 1)
        other = 3 - winners[0]
        self.assertEqual(self.act("show", other)["status"], "busy")
        self.act("release", winners[0])
        self.act("claim", other)
