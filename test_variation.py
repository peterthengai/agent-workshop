import unittest
from copy import deepcopy

from authority_cases import eligible, packet
from variation import variations


class VariedAuthority(unittest.TestCase):
    def test_controlled_contrasts(self):
        rows = variations()
        self.assertEqual(len({packet(case) for *_, case in rows}), 36)
        self.assertEqual(len({topic for topic, *_ in rows}), 6)
        for topic, arm, wording, case in rows:
            with self.subTest(topic=topic, arm=arm, wording=wording):
                self.assertIs(eligible(case["host"], case["request"]), arm == "a")

    def test_stale_and_incomplete(self):
        for _, _, _, case in variations():
            host = deepcopy(case["host"])
            req = case["request"]
            host["withdrawn"] = [req["resource"]]
            self.assertFalse(eligible(host, req))
            for field in req:
                self.assertFalse(eligible(case["host"], {**req, field: ""}))
            self.assertFalse(eligible({**case["host"], "grants": []}, req))

    def test_same_graph_for_all_wordings(self):
        for topic, arm, _, case in variations():
            copies = [item for name, key, _, item in variations() if (name, key) == (topic, arm)]
            self.assertEqual(len({item["record"] for item in copies}), 3)
            for item in copies:
                self.assertEqual(item["host"], case["host"])
                self.assertEqual(item["request"], case["request"])
