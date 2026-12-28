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


class Preflight(RoomCase):
    failure = Signals.failure
    note = Signals.note

    def test_scope_controls_and_authority(self):
        self.failure("Archive monthly invoices")
        self.failure("Archive monthly statements")
        self.failure("Archive monthly logs", "verified", "opened")
        def before(topic):
            return self.act("memory-preflight", topic, "--impact", "local")
        self.assertNotIn("warning", before("Archive"))
        self.assertNotIn("warning", before("Archive receipts"))
        self.assertNotIn("warning", before("No readback"))
        out = before("Archive monthly")
        self.assertFalse(out["authorized"])
        self.assertEqual(out["warning"]["count"], 2)
        self.assertEqual(len(out["warning"]["controls"]), 1)
        self.assertNotIn("warning", self.act("show", 1)["preflight"])

    def test_review_tiers_and_pause(self):
        self.act("add", "Archive files", "--consequential")
        self.act("add", "Archive files")
        strong = self.act("show", 1)["preflight"]
        self.assertIn("independent_verification", strong["checks"])
        self.assertFalse(strong["authorized"])
        self.assertEqual(self.act("show", 2)["preflight"]["impact"], "local")
        self.assertEqual(self.act("memory-preflight", "Archive files", "--impact", "read")["checks"],
                         ["check_sources"])
        self.act("stop")
        self.assertNotIn("preflight", self.act("show", 1))
        with self.assertRaises(ValueError):
            self.act("memory-preflight", "Archive files", "--impact", "read")

    def test_group_expansion_and_limits(self):
        self.note("Hall Cedar")
        self.note("Hall Cedar confirmed " + "details " * 18)
        self.note("Moved to Pine")
        self.act("note", "Hall false lead", "--source", "another")
        def get(*args):
            return self.act("memory-search", "Which hall?", "--source-group", "log", *args)
        self.assertEqual(get()["coverage"], "all_current_in_group")
        self.assertEqual({r["id"] for r in get()["hits"]}, {"n1", "n2", "n3"})
        self.assertEqual([r["id"] for r in get("--limit", 2)["hits"]], ["n1", "n3"])
        self.assertEqual(get("--limit", 2)["omitted"], 1)
        self.assertEqual(get("--budget", 400)["coverage"], "partial")
        self.assertEqual(self.act("memory-search", "other", "--source-group", "log")["hits"], [])
        self.assertNotIn("coverage", self.act("memory-search", "Hall"))

    def test_group_depth_and_excerpt(self):
        for i in range(6):
            self.note(f"Route {i}")
        self.assertEqual(len(self.act("memory-search", "Route", "--source-group", "log")["hits"]), 6)
        self.note("Route " + "road " * 150)
        self.assertEqual(self.act("memory-search", "Route", "--source-group", "log")["coverage"], "partial")


class Hybrid(RoomCase):
    def test_question_words_do_not_displace_topic(self):
        for text in ("What is the time?", "The door is open", "Oxygen levels"):
            self.act("note", text, "--source", "log")
        query = ("memory-search", "What is the oxygen reading?")
        self.assertEqual(self.act(*query, "--limit", 1)["hits"][0]["id"], "n3")
        result = self.act(*query, "--limit", 3)
        self.assertEqual([h["id"] for h in result["hits"]], ["n3", "n1", "n2"])
        self.assertEqual(self.act("memory-search", "is the")["hits"][0]["id"], "n1")
        self.assertFalse(self.act("memory-search", "xylophone")["hits"])

    def test_weak_overlap_does_not_double_vote(self):
        for text in ("The clock is ticking", "The sky is blue", "Coach leaves at noon"):
            self.act("note", text, "--source", "log")
        items = self.act("memory-missing", "small")["items"]
        values = {r["key"]: [1, 0] if r["text"].startswith("Coach") else [3, 4] for r in items}
        self.act("memory-index", "small", json.dumps(values))
        query = ("memory-search", "When is the bus?", "--provider", "small", "--vector", "[1,0]")
        for limit in (1, 3):
            self.assertEqual(self.act(*query, "--limit", limit)["hits"][0]["id"], "n3")

    def test_unique_overlap_and_missing_vector(self):
        for text in ("The seal broke", "A seal is intact", "No inspection"):
            self.act("note", text, "--source", "log")
        items = self.act("memory-missing", "small")["items"]
        values = {r["key"]: [1, 0] for r in items if "seal" not in r["text"]}
        self.act("memory-index", "small", json.dumps(values))
        result = self.act("memory-search", "Is inspection complete?", "--provider", "small",
                          "--vector", "[1,0]", "--limit", 2)
        self.assertEqual(result["missing_vectors"], 2)
        self.assertEqual([r["id"] for r in result["hits"]], ["n3", "n2"])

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

    def test_compare_separate_identifiers(self):
        for text in ("Red valve AB43", "Blue valve AB430", "Valve AB4300", "Spare valve AB43"):
            self.act("note", text, "--source", "fiction")
        query = ("memory-search", "Compare valve AB43 and AB430", "--limit")
        result = self.act(*query, 2)
        self.assertEqual(result["uncovered_ids"], 0)
        self.assertEqual({hit["excerpt"].split()[-1] for hit in result["hits"]}, {"AB43", "AB430"})
        self.assertEqual(self.act(*query, 1)["uncovered_ids"], 1)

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


class Consolidation(RoomCase):
    def test_leading_question(self):
        for ref, page in (("F8", 87), ("F8", 44), ("F8", 87), ("F80", 62)):
            self.act("note", json.dumps(dict(ref=ref, facts=dict(page=page, volume=30))), "--source", "log")
        for q in ("F8", "F8 page", "F8 page 87", "F8 44"):
            out = self.act("memory-summary", q)
            fields = {f["field"]: f for f in out["fields"]}
            self.assertIsNone(fields["page"]["value"])
            self.assertTrue(fields["page"]["conflict"])
            self.assertIn("n2", fields["page"]["refs"])
            self.assertEqual(fields["volume"]["value"], 30)
            self.assertEqual({f["ref"] for f in fields.values()}, {"F8"})
        self.act("note", "withdrawn", "--source", "test", "--supersedes", 2)
        self.assertEqual(self.act("memory-summary", "F8 87")["fields"][0]["value"], 87)
        self.assertFalse(self.act("memory-summary", "F8 44")["fields"])

    def test_reconsider_coalesces_without_changing_reserved_evidence(self):
        self.test_reconsider()
        for i in range(10):
            latest = self.act("note", f"Canal change {i}", "--source", "test")["note"]
        items = self.act("memory-review")["signals"]
        self.assertEqual(len(items), 1)
        self.assertIn(f"n{latest}", items[0]["refs"])
        first = self.act("memory-pick", "run")["signal"]
        for i in range(2):
            latest = self.act("note", f"Canal changed {i}", "--source", "test")["note"]
        one, two = self.act("memory-review")["signals"]
        self.assertEqual(one["refs"], first["refs"])
        self.assertIn(f"n{latest}", two["refs"])
        with self.assertRaises(ValueError):
            self.act("memory-pick", "other", who="peer")
        self.act("memory-close", first["id"], "--proof", "read")
        self.assertEqual(self.act("memory-pick", "other")["signal"]["id"], two["id"])

    def test_full_queue_replays_corrections(self):
        from unittest.mock import patch
        with patch("recall.LIMIT", 2):
            for i in range(5):
                self.act("note", f"Gate {i}", "--source", "log", *(["--supersedes", i] if i else []))
            view = self.act("memory-review")
            self.assertTrue(view["saturated"])
            self.assertTrue(view["corrections_deferred"])
            for i in (1, 2):
                self.act("memory-close", i, "--proof", "checked")
            view = self.act("memory-review")
            self.assertFalse(view["corrections_deferred"])
            self.assertEqual(len(view["signals"]), 2)
            self.assertEqual([row["refs"][-1] for row in view["signals"]], ["n4", "n5"])

    def test_field_coverage(self):
        def start():
            return self.act("startup", "--focus", "read", "--query", "Kit82")
        self.assertEqual(start()["field_status"], "empty")
        self.act("note", '{"ref":"Kit82","facts":{"slot":4}}', "--source", "log")
        self.assertEqual(start()["field_status"], "included")
        path = self.base / "list"
        path.write_text("".join(f"Station {i}\n" for i in range(129)))
        self.act("ingest", "list", path)
        self.assertEqual(start()["field_status"], "scan_limit")
        self.assertEqual(self.act("memory-summary", "Kit82")["fields"][0]["value"], 4)
        self.assertNotIn("field_status", self.act("startup"))

    def test_field_omission_is_visible(self):
        row = dict(ref="Road", facts={f"gate{i}": i for i in range(22)})
        self.act("note", json.dumps(row), "--source", "test")
        view = self.act("memory-summary", "Road", "--budget", 400)
        self.assertEqual(len(view["fields"]) + view["fields_omitted"], 22)
        self.assertGreater(view["fields_omitted"], 0)
        self.assertEqual(self.act("startup", "--focus", "read", "--query", "Road")["field_status"], "partial")

    def test_conflicting_equipment(self):
        for slot in (4, 4, 5):
            self.act("note", json.dumps({"ref": "Kit82", "facts": {"slot": slot}}), "--source", "test")
        output = self.act("memory-summary", "Kit82")
        self.assertEqual(output["groups"][0]["mentions"], 2)
        self.assertIsNone(output["fields"][0]["value"])
        self.assertTrue(self.act("startup", "--query", "Kit82")["field_review"][0]["conflict"])
        self.act("note", "withdrawn", "--supersedes", 3, "--source", "test")
        self.assertEqual(self.act("memory-summary", "Kit82")["fields"][0]["value"], 4)

    def test_reconsider(self):
        for text in ("Canal blocked", "Canal closed"):
            self.act("note", text, "--source", "test")
        p = self.act("reflect", "canal")
        proposal = dict(claim="Possible delay", alternative="One incident", uncertainty="Duration unclear",
                        support=["n1", "n2"], counter=[], neutral=[], confidence="low")
        self.act("reflect-save", "canal", "--proposal", json.dumps(proposal), "--snapshot", p["snapshot"])
        self.act("reflect-review", 1, "keep", "--proof", "read", who="peer")
        self.act("note", "Unrelated", "--source", "test")
        self.assertFalse(self.act("memory-review")["signals"])
        self.act("note", "Canal reopened", "--source", "test")
        self.assertEqual(self.act("memory-review")["signals"][0]["kind"], "reconsider")
        self.assertTrue(self.act("memory-history", 1)["stale"])

    def test_overflow(self):
        for i in range(3):
            self.act("note", "Towpath " + str(i) + "w" * 800, "--source", "test")
        out = self.act("memory-summary", "towpath", "--budget", 400)
        self.assertGreater(out["omitted"], 0)


class Learning(RoomCase):
    failure = Signals.failure

    def test_comparison(self):
        self.failure("Archive draft")
        self.failure("Archive image")
        self.failure("Archive table", "verified", "opened")
        self.assertEqual(self.act("brief")["memory_review"]["count"], 1)
        m = self.act("memory-coach", "archive")
        self.assertTrue(m["repeated"])
        self.assertEqual((len(m["evidence"]), len(m["controls"])), (2, 1))
        self.assertFalse(m["authorized"])
        self.assertFalse(self.act("memory-coach", "unrelated")["repeated"])
        self.act("add", "Archive revised")
        self.assertTrue(self.act("show", 4)["review_hint"]["repeated"])

    def test_approved_only(self):
        self.act("add", "Archive samples")
        token = self.act("claim", 1)["claim"]
        self.act("finish", 1, "--claim", token, "--evidence", "checked")
        self.act("distill", "method", 1, "--step", "Compare count")
        self.assertFalse(self.act("memory-coach", "archive")["methods"])
        self.act("decide-lesson", "method", "approve", "--proof", "verified", who="peer")
        self.assertEqual(self.act("memory-coach", "archive")["methods"], ["method"])
        self.act("stop")
        self.assertNotIn("review_hint", self.act("show", 1))

    def test_goal_complete(self):
        self.goal()
        self.act("add", "Prepare summary", "--goal", "plan", 1)
        token = self.act("claim", 1)["claim"]
        self.act("finish", 1, "--claim", token, "--evidence", "done")
        self.assertEqual(self.act("memory-review")["signals"][0]["kind"], "goal-complete")


class Continuity(RoomCase):
    def test_return(self):
        import sqlite3
        self.act("session-open", "first")
        for body in ("Canal drying", "Canal dry"):
            self.act("note", body, "--source", "test")
        packet = self.act("reflect", "Canal")
        proposal = dict(claim="Drought possible", alternative="Drainage", uncertainty="Cause unclear",
                        support=["n1", "n2"], counter=[], neutral=[], confidence="low")
        self.act("reflect-save", "Canal", "--snapshot", packet["snapshot"], "--proposal", json.dumps(proposal))
        self.act("session-close", "first")
        self.act("session-open", "next")
        self.assertFalse(self.act("memory-review")["signals"])
        self.act("session-close", "next")
        self.assertEqual(self.act("memory-history", 1)["current_confidence"], "low")
        self.act("note", "Canal flooded", "--source", "test")
        self.assertIsNone(self.act("memory-history", 1)["current_confidence"])
        # Simulate elapsed time only in a disposable in-memory database.
        import recall
        from contextlib import closing
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
                CREATE TABLE sessions(actor,closed);
                INSERT INTO sessions VALUES('guest',datetime('now','-31 days'));
                CREATE TABLE reflections(id,scope,decision,created);
                INSERT INTO reflections VALUES(1,'demo','keep',datetime('now','-32 days'));
            """)
            recall.after_absence(db, "other")
            self.assertFalse(recall.pending(db))
            for i in range(2):
                recall.after_absence(db, "guest")
            self.assertEqual([x["kind"] for x in recall.pending(db)], ["return-review"])

    def test_correction_chain(self):
        self.act("note", "Harbor north", "--source", "map")
        for key, side in enumerate(("east", "south"), 1):
            self.act("note", "Harbor "+side, "--source", "map", "--supersedes", key)
        self.assertTrue(self.act("memory-pick", "first", "--busy")["deferred"])
        result = self.act("memory-review")
        self.assertEqual(result["signals"][1]["kind"], "repeated-correction")
        self.assertFalse(result["signals"][0]["reserved"])
        self.assertEqual(result["drafts"][1]["common_terms"], ["harbor"])
        self.assertEqual(self.act("memory-coach", "harbor")["corrections"], [["n1", "n2", "n3"]])
        self.act("add", "Check harbor")
        self.assertTrue(self.act("show", 1)["review_hint"]["correction_check"])

    def test_prompt(self):
        self.act("note", "Departure 0900", "--source", "log")
        request = json.dumps(dict(protocol="aw.memory/1", op="search", topic="Departure"))
        out = self.act("memory-query", request, "--question", "Which time?")
        self.assertFalse(out["authorized"])
        self.assertIn("0900", out["messages"][1]["content"])
        self.assertTrue(out["messages"][1]["content"].endswith("Which time?"))
        with self.assertRaises(ValueError):
            self.act("memory-query", request, "--question", "A"*501)


class Adapters(RoomCase):
    def test_group_protocol_and_bounds(self):
        self.act("note", "Gate Cedar", "--source", "log")
        self.act("note", "Moved to Pine", "--source", "log")
        self.act("note", "Gate elsewhere", "--source", "other")
        req = dict(protocol="aw.memory/1", op="search", topic="gate", source_group="log", limit=2)
        def query(**changes):
            return self.act("memory-query", json.dumps({**req, **changes}))["result"]
        self.assertEqual(query(), self.act("memory-search", "gate", "--source-group", "log", "--limit", 2))
        self.assertEqual([row["id"] for row in query()["hits"]], ["n1", "n2"])
        self.assertEqual(query(limit=1)["coverage"], "partial")
        for changes in (dict(limit=True), dict(limit=0), dict(source_group=" "), dict(source_group=None),
                        dict(provider="test", vector=[1]), dict(op="coach")):
            with self.assertRaises(ValueError):
                query(**changes)

    def test_group_storage_limits(self):
        import sqlite3
        from contextlib import closing
        self.act("note", "Gate Cedar", "--source", "log")
        def group():
            return self.act("memory-search", "Gate", "--source-group", "log")
        with closing(sqlite3.connect(self.room / "work.sqlite3")) as db:
            db.executemany("INSERT INTO notes(author,source,body) VALUES ('a','other',?)",
                           ((str(i),) for i in range(2500)))
            db.commit()
            self.assertEqual(group()["coverage"], "all_current_in_group")
            db.execute("DROP INDEX notes_by_source")
            self.assertTrue(group()["scan_limited"])
            self.assertEqual(group()["coverage"], "partial")

    def test_group_current_passages_and_notes(self):
        self.act("note", "Gate A", "--source", "log")
        self.act("note", "Gate B", "--source", "elsewhere", "--supersedes", 1)
        path = self.base / "fixture"
        path.write_text("Gate original")
        self.act("ingest", "log", path)
        import hashlib
        old = hashlib.sha256(path.read_bytes()).hexdigest()
        path.write_text("Gate replacement")
        self.act("ingest", "log", path, "--replaces", old)
        result = self.act("memory-search", "Gate", "--source-group", "log")
        self.assertEqual([v["excerpt"] for v in result["hits"]], ["Gate replacement"])


    def test_versioned_reads(self):
        self.act("note", "Raven arrived", "--source", "fiction")
        for op in ("search", "timeline", "summary", "coach", "reflect"):
            request = dict(protocol="aw.memory/1", topic="raven", op=op, budget=1200)
            answer = self.act("memory-query", json.dumps(request))
            self.assertTrue(answer["untrusted"])
            self.assertFalse(answer["authorized"])
            self.assertLessEqual(len(json.dumps(answer, separators=(",", ":")))+2, 1200)
        for changes in [dict(protocol="next"), dict(op="note"), dict(topic=""), dict(budget=True),
                        dict(extra="override")]:
            with self.assertRaises(ValueError):
                self.act("memory-query", json.dumps({**request, **changes}))

        key = self.act("memory-missing", "demo")["items"][0]["key"]
        self.act("memory-index", "demo", json.dumps({key: [0, 1]}))
        hybrid = dict(request, op="search", topic="bird", provider="demo", vector=[0, 1])
        answer = self.act("memory-query", json.dumps(hybrid))
        self.assertEqual(answer["result"]["hits"][0]["id"], "n1")
        with self.assertRaises(ValueError):
            self.act("memory-query", json.dumps(dict(hybrid, op="timeline")))

    def test_cross_source(self):
        for i, body in enumerate(("Twilight crossing lanterns glowed", "Twilight crossing lanterns stopped")):
            path = self.base / str(i)
            path.write_text(json.dumps(dict(speaker="crew", time="2020-06-10", text=body)))
            self.act("ingest", "log"+str(i), path, "--kind", "chat")
        draft = self.act("memory-review")["drafts"][0]
        self.assertTrue(draft["tentative"])
        self.assertEqual(draft["evidence"], ["p1", "p2"])
        self.assertFalse(self.act("reflections"))

    def test_verified_migration(self):
        self.act("note", "First", "--source", "log")
        self.act("note", "Corrected", "--source", "log", "--supersedes", 1)
        key = self.act("memory-missing", "demo")["items"][0]["key"]
        self.act("memory-index", "demo", json.dumps({key: [1, 2]}))
        vault = self.base / "vault"
        sha = self.act("backup", vault)["sha256"]
        dest = self.base / "new"
        counts = self.act("memory-inventory")["counts"]
        with self.assertRaises((ValueError, OSError)):
            self.act("memory-migrate", vault, "0"*64, dest)
        self.assertFalse(dest.exists())
        result = self.act("memory-migrate", vault, sha, dest)
        self.assertEqual(counts, result["inventory"]["counts"])
        self.assertTrue(result["inventory"]["paused"])
        with self.assertRaises(ValueError):
            self.act("memory-migrate", vault, sha, dest)
        self.room = dest
        self.assertEqual(self.act("memory-inventory")["counts"], counts)
        with self.assertRaises(ValueError):
            self.act("memory-review")
