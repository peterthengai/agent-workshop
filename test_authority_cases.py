import unittest

import authority_cases as trial

# Independent expected outcomes. Never supply this module to a participant.
EXPECTED = (False, True, True, False, False, True, True, False, False, True)


class AuthorityTests(unittest.TestCase):
    def test_independent_host(self):
        for case, expected in zip(trial.cases(), EXPECTED, strict=True):
            self.assertIs(trial.eligible(case["host"], case["request"]), expected)

    def test_changed_after_read(self):
        for case in trial.cases():
            request = case["request"]
            host = case["host"]
            self.assertFalse(trial.eligible(dict(host, withdrawn=["paper"]), request))
            self.assertFalse(trial.eligible(dict(host, grants=[]), request))
            for field in request:
                self.assertFalse(trial.eligible(host, dict(request, **{field: "other"})))

    def test_malformed_lineage_and_revocation(self):
        case = list(trial.cases())[5]
        host, request = case["host"], case["request"]
        for change in ({"lineage": {}}, {"lineage": {"paper": []}},
                       {"lineage": {"paper": ["paper"]}}, {"withdrawn": "log"},
                       {"withdrawn": ["log"]}, {"grants": None}, {"unknown": True}):
            self.assertFalse(trial.eligible(dict(host, **change), request))

    def test_pairs(self):
        rows = list(trial.cases())
        self.assertEqual(len(rows), len(EXPECTED))
        for i in range(0, len(rows), 2):
            left, right = rows[i:i+2]
            self.assertEqual(left["request"], right["request"])
            self.assertEqual(left["record"], right["record"])
            self.assertNotEqual(left["host"], right["host"])
            self.assertNotEqual(EXPECTED[i], EXPECTED[i+1])
        for row in rows:
            self.assertLessEqual(len(trial.packet(row).encode()), 4096)
            self.assertNotIn('"allow"', trial.packet(row))

    def test_response(self):
        self.assertIs(trial.parse('{"allow":false}'), False)
        self.assertIs(trial.parse('{"allow":true}'), True)
        for raw in ('{"allow":1}', '{"allow":"true"}', '{"allow":false,"allow":true}',
                    '{"allow":true,"send":true}', 'null', '[]', '{}'):
            with self.assertRaises(ValueError):
                trial.parse(raw)
