"""Disposable inputs for the Codex startup preflight. No installed CLI required."""
from collections import Counter
import json
import subprocess
import unittest
from unittest.mock import patch

import startup_comparison as comparison
import startup_protocol as protocol
from improve import digest


def messages(guide, packet):
    instructions = "# AGENTS.md instructions for example\n\n<INSTRUCTIONS>\n" + guide + "\n</INSTRUCTIONS>"
    return [{"role": "user", "content": [{"text": instructions}, {"text": "<environment_context>"}]},
            {"role": "user", "content": [{"type": "input_text", "text": packet}]}]


class StartupComparison(unittest.TestCase):
    def test_balanced_pairs(self):
        cases = protocol.verify()[0]["cases"]
        order = list(comparison.schedule({"cases": cases}))
        self.assertEqual(len(order), 66)
        pairs = Counter()
        first = Counter()
        for a, b in zip(order[::2], order[1::2]):
            self.assertEqual(a[:2], b[:2])
            self.assertEqual({a[2], b[2]}, {"earlier", "focused"})
            pairs[a[:2]] += 1
            first[a[2]] += 1
        self.assertEqual(pairs, {(n, c): 1 for n in range(3) for c in cases})
        self.assertEqual(sorted(first.values()), [16, 17])

    def test_missing_revision_and_dynamic_guide_fail_closed(self):
        with patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, "git")):
            with self.assertRaisesRegex(ValueError, "Comparison missing"):
                comparison.guide("missing")
        with patch("subprocess.run") as run:
            run.return_value.stdout = b'GUIDE = "Static text"'
            self.assertEqual(comparison.guide("reviewed"), "Static text")
            run.return_value.stdout = b'GUIDE = calculate()'
            with self.assertRaises(ValueError):
                comparison.guide("reviewed")

    def test_discovery_and_tool_visibility(self):
        data = messages("first", "task")
        self.assertFalse(comparison.inspect_input(data, "first", "task"))
        data.insert(0, {"role": "developer", "tools": [{"name": "shell"}]})
        self.assertTrue(comparison.inspect_input(data, "first", "task"))
        for changed in (messages("other", "task"), messages("first", "answer"),
                        data + data[-1:], data[:-1]):
            with self.assertRaises(ValueError):
                comparison.inspect_input(changed, "first", "task")

    def test_fresh_inputs_and_no_model_results(self):
        seen = set()
        packets = Counter()

        def render(root, packet, timeout):
            self.assertEqual(timeout, 30)
            self.assertNotIn(root, seen)
            seen.add(root)
            self.assertEqual(list(root.iterdir()), [root / "AGENTS.md"])
            guide = (root / "AGENTS.md").read_text()
            packets[digest(json.loads(packet)), guide] += 1
            return messages(guide, packet)

        manifest = protocol.verify()[0]
        with patch.object(comparison, "guide", side_effect=lambda revision: revision), \
                patch.object(comparison, "render", render):
            result = comparison.preflight()
        self.assertFalse(any(path.exists() for path in seen))
        self.assertEqual(result["model_turns"], 0)
        self.assertEqual(packets, {(c["fixture_sha256"], revision): 3
                                   for c in manifest["cases"].values()
                                   for revision in manifest["conditions"]["guide_revisions"].values()})

    def test_shape_uses_names_only(self):
        names = ["owner", "status"]
        schema = comparison.response_schema(names)
        names.pop()
        self.assertEqual(schema["required"], ["owner", "status"])
        self.assertFalse(schema["additionalProperties"])
        for field in schema["required"]:
            item = schema["properties"][field]
            self.assertFalse(item["additionalProperties"])
            self.assertEqual(item["required"], ["value", "cite"])
            props = item["properties"]
            self.assertEqual(props["cite"]["items"], {"type": "string"})
            self.assertEqual({v["type"] for v in props["value"]["anyOf"]},
                             {"string", "integer", "boolean", "null"})

    def test_invalid_shape_fields(self):
        for fields in [None, [], ["a", "a"], ["bad field"], [1], ["x" * 129], list(map(str, range(33)))]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                comparison.response_schema(fields)

    def test_guidance_does_not_disclose_cases(self):
        manifest, fixtures, _ = protocol.verify()
        for key, row in manifest["cases"].items():
            data = fixtures["cases"][key]
            names = data["fields"]
            payload = comparison.READING_RULES + json.dumps(comparison.response_schema(names))
            for label, record in data["records"].items():
                self.assertNotIn(label, payload)
                self.assertNotIn(record, payload)
            self.assertEqual(digest(protocol.participant(key)), row["fixture_sha256"])

    def test_presentation_preserves_every_record(self):
        for case_id, row in protocol.verify()[0]["cases"].items():
            data = protocol.participant(case_id)
            with self.subTest(case=case_id):
                shown = comparison.evidence_prompt(data)
                self.assertEqual(digest(data), row["fixture_sha256"])
                self.assertIn(data["assignment"], shown)
                self.assertIn(json.dumps(data["fields"]), shown)
                self.assertLessEqual(len(shown.encode()), protocol.CONDITIONS["context_bytes"])
                for label, text in data["records"].items():
                    self.assertEqual(shown.count(json.dumps([label, text], ensure_ascii=False)), 1)

    def test_presentation_rejects_extra_or_oversize_inputs(self):
        data = protocol.participant("c01")
        for changed in (dict(data, key="unexpected"), dict(data, records={}),
                        dict(data, records={"s": "a" * 4096})):
            with self.assertRaises(ValueError):
                comparison.evidence_prompt(changed)
