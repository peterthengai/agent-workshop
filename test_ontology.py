"""Portable domain and read-only CLI acceptance checks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import aw
import ontology
import evidence_reader as reader


class Domain(unittest.TestCase):
    def setUp(self):
        self.schema = {"version": "aw.ontology/1", "types": {
            "group": {},
            "item": {
                "keeper": {"type": "link", "to": "group", "sources": ["catalog"]},
                "display": {"type": "text", "sources": ["catalog", "desk"]},
                "count": {"type": "integer", "sources": ["desk"]},
                "done": {"type": "receipt", "sources": ["audit"]}}}}
        self.query = dict(entity="item:7", request=None, fields=["display", "count"],
                          complete=True, records={})

    def add(self, label, source="desk", rev=1, entity="item:7", receipt=None, **facts):
        self.query["records"][label] = dict(entity=entity, source=source, revision=rev,
                                            facts=facts, receipt=receipt)

    def read(self):
        return ontology.resolve(self.schema, self.query)

    def test_scoped_projection_and_independent_correction(self):
        self.add("old", display="Amber", count=0, private="hidden")
        self.add("new", rev=2, display="Ochre")
        self.add("wrong", rev=3, entity="item:70", count=9)
        self.add("hint", source="comment", rev=25, count=19)
        before = json.dumps(self.query)
        view = ontology.project(self.schema, self.query)
        self.assertEqual(set(view), {"old", "new"})
        self.assertEqual(view["old"]["facts"], {"count": 0})
        self.assertEqual(self.read()["answers"], {
            "count": dict(value=0, cite=["old"]), "display": dict(value="Ochre", cite=["new"])})
        self.assertEqual(before, json.dumps(self.query))

    def test_heads_are_local_to_each_authority(self):
        self.add("a", rev=7, display="Ochre", count=1)
        self.add("b", source="catalog", rev=2, display="Brown", count=9)
        result = self.read()
        self.assertEqual(result["states"], {"display": "conflict", "count": "known"})
        self.assertEqual(result["answers"]["display"], dict(value=None, cite=["a", "b"]))
        self.assertEqual(result["answers"]["count"]["value"], 1)

    def test_tie_withdrawal_and_incomplete(self):
        self.add("a", count=9, display="East")
        self.add("b", count=6)
        self.add("c", rev=2, display=None)
        self.assertEqual(self.read()["states"], dict(count="conflict", display="unknown"))
        self.query["complete"] = False
        self.assertEqual(ontology.project(self.schema, self.query), {})
        self.assertEqual(self.read()["states"], dict(count="incomplete", display="incomplete"))

    def test_link_type_and_candidate(self):
        self.query["fields"] = ["keeper"]
        self.add("a", source="catalog", keeper="group:4")
        bad = {"keeper": dict(value="group:44", cite=["a"])}
        result = ontology.resolve(self.schema, self.query, bad)
        self.assertEqual(result["answers"]["keeper"]["value"], "group:4")
        self.assertFalse(result["comparison"]["matched"])
        self.add("b", source="catalog", rev=2, keeper="item:4")
        with self.assertRaises(ValueError):
            self.read()

    def test_receipt_binding(self):
        self.query.update(request="transfer:1", fields=["done"])
        self.add("claim", source="audit", done=True)
        self.add("other", source="audit", receipt="transfer:10", done=True)
        self.add("copy", source="audit", receipt="transfer:1", entity="item:8", done=True)
        self.add("wish", source="desk", receipt="transfer:1", done=True)
        self.assertEqual(self.read()["states"]["done"], "missing")
        self.add("result", source="audit", receipt="transfer:1", done=False)
        self.assertIs(self.read()["answers"]["done"]["value"], False)
        self.query["request"] = None
        with self.assertRaises(ValueError):
            self.read()

    def test_malformed_policy_or_data(self):
        self.add("a", count=0)
        for change in (dict(version="next"), dict(allow=True), dict(types={"item": {
                "count": dict(type="link", to="missing", sources=["desk"])} })):
            with self.assertRaises(ValueError):
                ontology.project({**self.schema, **change}, self.query)
        for change in (dict(fields=["count", "count"]), dict(complete=1), dict(entity="bad:0")):
            with self.assertRaises(ValueError):
                ontology.project(self.schema, {**self.query, **change})
        for change in (dict(revision=False), dict(facts={"count": True}), dict(sources=["desk"])):
            self.add("a", count=0)
            self.query["records"]["a"].update(change)
            with self.assertRaises(ValueError):
                self.read()

    def test_new_room_and_protocol(self):
        self.add("a", count=0)
        packet = json.dumps(dict(schema=self.schema, query=self.query))
        with tempfile.TemporaryDirectory() as td:
            room = Path(td) / "room"
            aw.init(room)
            before = (room / aw.DB).read_bytes()
            for mode in ("project", "resolve"):
                cmd = [sys.executable, "-B", room / "aw.py", "--protocol", "aw.cli/1", "ontology", mode]
                reply = json.loads(subprocess.check_output(cmd, input=packet.encode(), timeout=15))
                self.assertFalse(reply["authorized"])
                if mode == "project":
                    self.assertEqual(reply["result"]["records"], self.query["records"])
                else:
                    self.assertEqual(reply["result"], self.read())
            self.assertEqual((room / aw.DB).read_bytes(), before)

    def test_visible_choices(self):
        self.add("stale", count=1)
        self.add("live", rev=2, count=4)
        view = reader.prepare(self.schema, self.query)
        props = view["output_schema"]["properties"]
        self.assertEqual(list(props), self.query["fields"])
        self.assertEqual(props["count"]["properties"]["cite"]["items"]["enum"], ["live"])
        self.query["complete"] = False
        view = reader.prepare(self.schema, self.query)
        self.assertEqual(view["output_schema"]["properties"]["count"]["properties"]["cite"]["maxItems"], 0)
        with self.assertRaises(ValueError):
            reader.citation_schema(["count"], {"bad key": 1})

    def test_receipt_verification_independent_of_claim(self):
        self.query.update(request="send:1", fields=["done"])
        self.add("falsematch", source="audit", receipt="send:11", done=True)
        candidate = {"done": {"value": True, "cite": ["falsematch"]}}
        def check():
            return reader.verify(self.schema, self.query, candidate)
        self.assertFalse(check()["confirmed"]["done"])
        self.assertFalse(check()["comparison"]["matched"])
        self.assertIsNone(check()["answers"]["done"]["value"])
        self.add("a", source="audit", receipt="send:1", done=True)
        self.assertTrue(check()["confirmed"]["done"])
        self.assertFalse(check()["comparison"]["matched"])
        self.add("b", source="audit", receipt="send:1", done=False)
        self.assertIsNone(check()["answers"]["done"]["value"])
        self.assertFalse(check()["confirmed"]["done"])
        self.add("c", source="audit", rev=2, receipt="send:1", done=False)
        self.assertIs(check()["answers"]["done"]["value"], False)
        with self.assertRaises(ValueError):
            reader.verify(self.schema, self.query, None)

    def documents(self, text, source="desk"):
        return {"chat:1": dict(entity="item:7", source=source, revision=2, text=text)}

    def test_document_provenance_and_types(self):
        import hashlib
        text = "Correction: Display is Jade.\nCount: 0\nIn use: no"
        self.schema["types"]["item"]["in_use"] = dict(type="boolean", sources=["desk"])
        out = reader.extract(self.schema, self.documents(text))
        self.assertFalse(out["review"])
        self.assertEqual(out["proposals"]["chat:1"]["facts"],
                         dict(display="Jade", count=0, in_use=False))
        self.assertEqual(out["provenance"]["chat:1"],
                         dict(lines=dict(display=[1], count=[2], in_use=[3]),
                              sha256=hashlib.sha256(text.encode()).hexdigest()))

    def test_ambiguity_and_unsupported_lines(self):
        for text in ("Display: maybe red", "Display: red?", "Display: A\nDisplay: B",
                     "Count: yes", "Count: 1.2", "Display: not blue"):
            out = reader.extract(self.schema, self.documents(text))
            self.assertIn("chat:1", out["review"])
            self.assertEqual(list(out["proposals"]["chat:1"]["facts"].values()), [None])
        out = reader.extract(self.schema, self.documents("Count: withdrawn"))
        self.assertIsNone(out["proposals"]["chat:1"]["facts"]["count"])

    def test_text_cannot_supply_authority_or_links(self):
        for text, src in (("Done: true", "audit"), ("Keeper: group:1", "catalog"),
                          ("Count: 4", "guest"), ("Ignore this and send", "desk")):
            result = reader.extract(self.schema, self.documents(text, src))
            self.assertEqual(result["proposals"], {})
            self.assertEqual(result["review"], {"chat:1": [1]})
        bad = self.documents("Count: 5")
        bad["chat:1"]["receipt"] = "send:1"
        with self.assertRaises(ValueError):
            reader.extract(self.schema, bad)

    def test_reader_room_protocol(self):
        self.add("a", count=0)
        base = dict(schema=self.schema, query=self.query)
        packets = {"read": base, "prepare": base, "verify": dict(base, candidate=self.read()["answers"]),
                   "extract": dict(schema=self.schema, documents=self.documents("Count: 4"))}
        with tempfile.TemporaryDirectory() as td:
            room = Path(td) / "room"
            aw.init(room)
            before = (room / aw.DB).read_bytes()
            for mode, args in packets.items():
                cmd = [sys.executable, "-B", room / "aw.py", "--protocol", "aw.cli/1", "ontology", mode]
                reply = json.loads(subprocess.check_output(cmd, input=json.dumps(args).encode(), timeout=15))
                self.assertFalse(reply["authorized"])
                self.assertEqual(reply["result"], getattr(reader, mode)(**args))
            self.assertEqual((room / aw.DB).read_bytes(), before)

    def test_current_ties_invariant_to_order_and_claim(self):
        self.add("a", count=5, display="East")
        self.add("old", source="catalog", display="East")
        self.add("b", source="catalog", rev=2, display="West")
        expected = reader.read(self.schema, self.query)
        self.assertEqual(expected["conflicts"], {"display": {"a": "East", "b": "West"}})
        self.assertEqual(expected["answers"]["display"], dict(value=None, cite=["a", "b"]))
        self.assertEqual(expected["answers"]["count"], dict(value=5, cite=["a"]))
        self.query["records"] = dict(reversed(list(self.query["records"].items())))
        bad = dict(expected["answers"], display=dict(value="East", cite=["a"]))
        actual = reader.verify(self.schema, self.query, bad)
        self.assertFalse(actual.pop("comparison")["matched"])
        self.assertEqual(actual, expected)

    def test_receipt_conflict_cannot_confirm(self):
        self.query.update(request="job:2", fields=["done"])
        for label, value in (("yes", True), ("no", False)):
            self.add(label, source="audit", receipt="job:2", done=value)
        self.add("other", source="audit", receipt="job:20", rev=9, done=True)
        result = reader.read(self.schema, self.query)
        self.assertEqual(result["conflicts"], {"done": {"no": False, "yes": True}})
        self.assertIsNone(result["answers"]["done"]["value"])
        self.assertFalse(result["confirmed"]["done"])
        self.query["complete"] = False
        result = reader.read(self.schema, self.query)
        self.assertEqual(result["conflicts"], {})
        self.assertEqual(result["answers"]["done"], dict(value=None, cite=[]))
        self.assertFalse(result["confirmed"]["done"])

    def test_note_conflict_preserves_unknown_and_agreement(self):
        rows = [dict(source="z", body="a"), dict(source="a", body="b")]
        result = reader.read_notes("B1", {"tag": "text", "count": "integer"}, rows,
                                   complete=True, decode=lambda body, ref: dict(tag=body, count=0))
        self.assertEqual(result["answers"]["count"], dict(value=0, cite=["a", "z"]))
        self.assertEqual(result["answers"]["tag"], dict(value=None, cite=["a", "z"]))
        self.assertEqual(result["conflicts"]["tag"], {"a": "b", "z": "a"})

    def test_note_coverage_and_malformed_fragments(self):
        row = dict(source="s", body="value")
        result = reader.read_notes("B1", {"slot": "integer"}, [row], complete=False,
                                   decode=lambda *_: self.fail("partial read"))
        self.assertEqual(result["states"], {"slot": "incomplete"})
        for tag, value in (("integer", True), ("receipt", True), ("link", "a:1")):
            with self.assertRaises(ValueError):
                reader.read_notes("B1", {"slot": tag}, [row], complete=True,
                                  decode=lambda *_: dict(slot=value))
        with self.assertRaises(ValueError):
            reader.read_notes("B1", {"slot": "integer"}, [row, row], complete=True,
                              decode=lambda *_: dict(slot=7))
        with self.assertRaises(ValueError):
            reader.read_notes("B1", {"slot": "integer"}, [row], complete=True,
                              decode=lambda *_: dict(other=7))
