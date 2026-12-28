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


class Hybrid(RoomCase):
    def test_fallback_and_replacement(self):
        self.act("note", "Starlight Q17", "--source", "day")
        self.act("note", "Lantern Q170", "--source", "night")
        args = ("--provider", "small", "--vector", "[1,0]")
        self.assertEqual(self.act("memory-search", "lantern", *args)["missing_vectors"], 2)
        missing = self.act("memory-missing", "small")["items"]
        values = {r["key"]: [1, 0] for r in missing}
        self.act("memory-index", "small", json.dumps(values))
        self.assertEqual(len(self.act("memory-search", "illumination", *args)["hits"]), 2)
        self.assertEqual(len(self.act("memory-search", "Q17", *args)["hits"]), 1)
        self.act("note", "Removed", "--source", "day", "--supersedes", 1)
        self.assertFalse(self.act("memory-search", "Q17", *args)["hits"])
        self.assertEqual(len(self.act("memory-missing", "small")["items"]), 1)
        with self.assertRaises(ValueError):
            self.act("memory-index", "small", json.dumps(values))

    def test_invalid_vectors(self):
        self.act("note", "Compass", "--source", "fiction")
        key = self.act("memory-missing", "small")["items"][0]["key"]
        for v in ([0, 0], [True, 1], [float("nan"), 1]):
            with self.assertRaises(ValueError):
                self.act("memory-index", "small", json.dumps({key: v}))
        self.assertEqual(self.act("memory-search", "compass")["hits"][0]["id"], "n1")


class Temporal(RoomCase):
    def test_history(self):
        self.act("note", "Tram at noon", "--source", "plan")
        self.act("note", "Tram at dusk", "--source", "receipt", "--supersedes", 1)
        h = self.act("memory-timeline", "tram")["history"]
        self.assertEqual({x["id"]: x["superseded_by"] for x in h}, {"n1": "n2", "n2": None})
        self.assertFalse(self.act("memory-timeline", "tram", "--as-of", "2001-01-01")["history"])
        self.assertFalse(self.act("memory-timeline", "tram", "--event-through", "2099-12-31")["history"])
        with self.assertRaises(ValueError):
            self.act("memory-timeline", "tram", "--as-of", "2021-02-29")

    def test_entity_boundaries(self):
        for body in ("Leo at Pier", "Leon at Pier", "Leo at Pier2"):
            self.act("note", body, "--source", "sample")
        edge = self.act("memory-links", "Leonard=Leo", "Pier")["edges"][0]
        self.assertEqual(edge["refs"], ["n1"])
        with self.assertRaises(ValueError):
            self.act("memory-links", "Leonard=Leo", "LEO")

    def test_chat_dates(self):
        path = self.base / "log"
        path.write_text(json.dumps(dict(speaker="pilot", time="2022-05-06", text="Gate closed")))
        self.act("ingest", "airfield", path, "--kind", "chat")
        item = self.act("memory-timeline", "Gate", "--event-through", "2022-05-06")["history"][0]
        self.assertEqual((item["line"], item["day"]), (1, "2022-05-06"))
