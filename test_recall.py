"""Synthetic memory acceptance cases."""
import json

from test_objectives import RoomCase


class Signals(RoomCase):
    def note(self, body, *args):
        return self.act("note", body, "--source", "log", *args)["note"]

    def failure(self, title, outcome="failed", proof="No readback"):
        i = self.act("add", title, "--consequential")["task"]
        token = self.act("claim", i)["claim"]
        self.act("finish", i, "--claim", token, "--evidence", "submitted")
        self.act("verify", i, "--outcome", outcome, "--proof", proof, who="peer")

    def test_conflict_and_preference(self):
        for value in (1, 1, 2):
            self.note(json.dumps({"ref": "R9", "facts": {"gate": value}}))
        self.note("I prefer early trains")
        self.note("I prefer trains after noon")
        signals = self.act("memory-review")["signals"]
        self.assertEqual([s["kind"] for s in signals], ["possible-conflict", "possible-preference"])
        self.assertEqual(self.act("startup")["review_pending"], 2)

    def test_limits(self):
        self.note("Version one")
        for i in range(1, 4):
            self.note(str(i), "--supersedes", i)
        for i in range(1, 3):
            self.assertEqual(self.act("memory-pick", "run")["signal"]["id"], i)
        with self.assertRaises(ValueError):
            self.act("memory-pick", "run")
        with self.assertRaises(ValueError):
            self.act("memory-close", 1, "--proof", "duplicate", who="peer")
        self.act("memory-close", 1, "--proof", "reviewed")
        self.assertEqual(len(self.act("memory-review")["signals"]), 2)
        self.act("stop")
        self.assertNotIn("review_pending", self.act("startup"))
        with self.assertRaises(ValueError):
            self.act("memory-pick", "next")

    def test_failure_pair(self):
        self.failure("Export tables")
        self.failure("Inspect doors")
        self.assertFalse(self.act("memory-review")["signals"])
        self.failure("Export records")
        self.assertEqual(self.act("memory-review")["signals"][0]["kind"], "recurring-failure")
