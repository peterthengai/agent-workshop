"""Independent fictional peer and black-box compatibility vectors."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import aw
import contracts
import engine
import provider_io
from test_objectives import RoomCase


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                             separators=(",", ":")).encode("ascii")).hexdigest()


GUIDES = {"codex": "AGENTS.md", "claude": "CLAUDE.md",
          "copilot": ".github/copilot-instructions.md", "local": "PROMPT.md",
          "x-library": None}
TEXT = "Shelf A holds seven books."


def peer(name, packet, outcome="completed"):
    # Build expected wire data independently from the offline fixture.
    body = {"schema": "aw.provider/1", "request": "count-" + name,
            "nonce": packet["payload"]["nonce"], "provider": name, "guide": GUIDES[name],
            "authorized": False, "capability": "extract", "question": "Count books",
            "source": {"name": "catalog", "sha": sha256(TEXT.encode()).hexdigest(),
                       "line": 1, "passage": 1, "body": TEXT}}
    if packet != {"payload": body, "digest": digest(body)} or len(body["nonce"]) != 32:
        raise AssertionError("Peer contract mismatch")
    return {"schema": "aw.receipt/1", "request": "count-" + name, "provider": name,
            "digest": digest(body), "run": "inventory-1", "status": outcome,
            "output": "Seven" if outcome == "completed" else "No confirmation",
            "proof": "catalog line 1"}


class Compatibility(RoomCase):
    def cli(self, *args, code=0):
        proc = subprocess.run([sys.executable, "-B", str(self.room / "aw.py"), "--protocol",
                               *args], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, code, proc.stderr)
        self.assertFalse(proc.stderr)
        body = json.loads(proc.stdout)
        self.assertEqual(body["protocol"], "aw.cli/1")
        self.assertEqual(body["version"], aw.VERSION)
        self.assertIs(body["authorized"], False)
        self.assertEqual(body["ok"], code == 0)
        return body

    def test_interface_and_failures(self):
        opts = ("aw.cli/1", "--actor", "op")
        metadata = self.cli(*opts, "contract")["result"]
        self.assertEqual(metadata["receipt"], "aw.receipt/1")
        self.assertEqual(self.cli("aw.cli/2", "add", "Skip", code=1)["error"]["code"], "protocol")
        self.assertEqual(self.cli(*opts, "show", code=1)["error"]["code"], "usage")
        self.assertEqual(self.cli(*opts, "show", "7", code=1)["error"]["code"], "rejected")
        bad = self.cli(*opts, "ingest", "catalog", str(self.base / "absent"), code=1)
        self.assertNotIn("absent", str(bad))
        self.assertEqual(self.cli(*opts, "add", "Count")["result"], {"task": 1})
        self.act("add", "Publish", "--after", 1)
        why = self.cli(*opts, "explain", "2")["result"]
        self.assertIn({"code": "dependency", "task": 1}, why["reasons"])
        self.assertEqual(self.act("show", 2)["blocked_by"], [1])

    def test_committed_failure_and_cross_interface_retry(self):
        args = ["--protocol", "aw.cli/1", "--actor", "op", "add", "Books", "--key", "k"]
        with patch.object(engine, "checkpoint", side_effect=OSError("fictional")):
            code, failure = contracts.invoke(self.room, args, aw.parser, aw.execute_parsed, aw.VERSION)
        self.assertEqual(code, 2)
        self.assertEqual(failure["error"]["code"], "checkpoint")
        self.assertTrue(failure["committed"])
        self.assertFalse(failure["snapshot"])
        self.assertEqual(self.act(*args[4:]), failure["result"])
        self.assertEqual(len(self.act("points")), 1)

    def source(self):
        path = self.base / "catalog"
        path.write_bytes(TEXT.encode())
        self.act("ingest", "catalog", path)
        return path

    def fixture(self, obj):
        path = self.base / "input.json"
        path.write_text(json.dumps(obj))
        return path

    def test_compatible_peer(self):
        self.source()
        extension = {"name": "x-library", "schema": "aw.extension/1",
                     "protocol": "aw.provider/1", "capabilities": ["extract"]}
        for change in ({"schema": "aw.extension/2"}, {"protocol": "aw.provider/2"},
                       {"exec": "ignored"}, {"capabilities": ["extract", "extract"]}):
            with self.assertRaises(ValueError):
                self.act("extension", self.fixture(dict(extension, **change)))
        self.act("extension", self.fixture(extension))
        self.assertEqual({r["name"] for r in self.act("providers")["adapters"]}, set(GUIDES))
        for name in GUIDES:
            with self.subTest(name=name):
                request = "count-" + name
                self.act("prepare", request, name, "extract", "Count books", "--passage", 1)
                packet = self.act("issue", request)
                receipt = peer(name, packet)
                self.assertIn(TEXT, provider_io.render(packet))
                self.assertEqual(receipt, provider_io.normalize(packet, "inventory-1", "completed",
                                                               "Seven", "catalog line 1"))
                for change in ({"schema": "aw.receipt/2"}, {"request": "other"},
                               {"status": "verified"}, {"authorized": True}):
                    with self.assertRaises(ValueError):
                        self.act("record", request, self.fixture(dict(receipt, **change)))
                self.act("record", request, self.fixture(receipt))
                self.assertEqual(self.act("packet", request)["state"], "reported")
                self.act("check-result", request, "--digest", digest(receipt), "--proof",
                         "Checked count", "--outcome", "verified", who="reader")
                self.assertFalse(self.act("packet", request)["current_authority"])
        self.act("doctor")

    def test_reconciled_proof_remains_linked(self):
        self.source()
        self.act("note", "Seven", "--source", "register")
        self.act("add", "Count", "--consequential")
        self.act("claim", 1)
        self.restore()
        row = self.act("holds")[0]
        proof = "note 1 " + sha256(TEXT.encode()).hexdigest()
        record = {"hold": row["id"], "kind": "task", "item": "1", "proof": proof,
                  "outcome": "completed"}
        path = self.fixture(record)
        path.write_text('{"outcome":"cancelled",' + json.dumps(record)[1:])
        with self.assertRaises(ValueError):
            self.act("reconcile", row["id"], path)
        self.act("reconcile", row["id"], self.fixture(record))
        task = self.act("show", 1)
        self.assertEqual(task["sources"][0]["name"], "catalog")
        self.assertEqual(task["submissions"][-1]["basis"]["notes"], [1])
        self.act("note", "Six", "--source", "correction", "--supersedes", 1)
        with self.assertRaises(ValueError):
            self.act("verify", 1, "--outcome", "verified", "--proof", "old", who="peer")

    def test_malformed_peer_payload(self):
        self.source()
        self.act("prepare", "count-local", "local", "extract", "Count books", "--passage", 1)
        packet = self.act("issue", "count-local")
        p = packet["payload"]
        for change in ({"authorized": True}, {"source": dict(p["source"], line=0)},
                       {"source": dict(p["source"], passage=True)}, {"schema": "aw.provider/2"}):
            body = dict(p, **change)
            with self.assertRaises(ValueError):
                provider_io.render({"payload": body, "digest": digest(body)})

    def legacy_windows_room(self, template):
        self.room = self.base / "legacy"
        with patch.object(aw, "GUIDE", template.replace("\n", "\r\n")):
            aw.init(self.room)
        custom = b"Keep these instructions.  \r\nSecond line.\n"
        (self.room / "PROMPT.md").write_bytes(custom)
        return custom

    def test_windows_template_preserves_custom_guide(self):
        custom = self.legacy_windows_room(aw.GUIDE)
        original = self.room
        self.restore()
        for row in self.act("guides"):
            name = row["name"]
            prior = (original / name).read_bytes()
            expected = custom if name == "PROMPT.md" else aw.GUIDE.encode()
            self.assertEqual(row["prior_sha"], sha256(prior).hexdigest())
            self.assertEqual((self.room / name).read_bytes(), expected)
            self.assertEqual(row["installed"], sha256(expected).hexdigest())
            self.assertEqual(row["chosen"], row["installed"])
        self.act("start")

    def test_windows_template_change_requires_review(self):
        custom = self.legacy_windows_room(aw.GUIDE + " ")
        self.restore()
        pending = [row for row in self.act("guides") if row["chosen"] is None]
        self.assertEqual([row["name"] for row in pending], ["PROMPT.md"])
        self.assertEqual(pending[0]["prior_sha"], sha256(custom).hexdigest())
        with self.assertRaises(ValueError):
            self.act("start")

    def test_restored_late_report_never_releases_work(self):
        src = self.source()
        self.act("add", "Count", "--consequential", "--resource", "desk")
        self.act("add", "Other", "--resource", "desk")
        self.act("add", "Display", "--after", 1)
        claim = self.act("claim", 1)["claim"]
        req = "count-local"
        self.act("prepare", req, "local", "extract", "Count books", "--passage", 1,
                 "--task", 1, "--claim", claim)
        packet = self.act("issue", req)
        point = self.act("points")[0]["id"]
        self.act("protect", point)
        dest = self.base / "recovered"
        self.act("rollback", point, dest)
        self.room = dest
        self.act("start")
        self.act("observe", req, self.fixture(peer("local", packet, "uncertain")))
        latest = peer("local", packet)
        self.act("observe", req, self.fixture(latest))
        src.write_text("Shelf A now holds six books.")
        self.act("ingest", "catalog", src, "--replaces", packet["payload"]["source"]["sha"])
        self.act("check-result", req, "--digest", digest(latest), "--proof", "Historical count",
                 "--outcome", "verified", who="reader")
        row = self.act("packet", req)
        self.assertTrue(row["stale"])
        self.assertFalse(row["current_authority"])
        self.assertEqual(len(row["observations"]), 2)
        for call in (("claim", 2), ("claim", 3), ("issue", req),
                     ("finish", 1, "--claim", claim, "--evidence", "late")):
            with self.assertRaises(ValueError):
                self.act(*call)
        self.assertTrue(self.act("show", 1)["held"])
        self.act("doctor")


class VaultRecovery(unittest.TestCase):
    """Repeat with a reviewed earlier source CLI to exercise a guide transition."""
    previous_cli = aw.SOURCE

    def cli(self, script, *args, failure=None, actor="op"):
        result = subprocess.run(
            [sys.executable, "-B", script, "--protocol", "aw.cli/1", "--actor", actor,
             *map(str, args)], cwd=self.base, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, int(failure is not None), result.stderr or result.stdout)
        response = json.loads(result.stdout)
        self.assertEqual(response["protocol"], "aw.cli/1")
        self.assertIs(response["authorized"], False)
        self.assertEqual(response["ok"], failure is None)
        if failure:
            self.assertEqual(response["error"]["code"], failure)
        else:
            return response["result"]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.original = self.base / "original"
        self.vault = self.base / "vault"
        self.dest = self.base / "restored"
        self.cli(self.previous_cli, "init", self.original)

    def test_paused_vault_readback(self):
        old = self.original / "aw.py"
        source = self.base / "shelf.txt"
        source.write_bytes(TEXT.encode())
        sha = sha256(source.read_bytes()).hexdigest()
        self.assertEqual(self.cli(old, "ingest", "shelf", source)["sha"], sha)
        self.cli(old, "add", "Count books")
        claim = self.cli(old, "claim", 1)["claim"]
        self.cli(old, "finish", 1, "--claim", claim, "--document", "shelf", sha,
                 "--evidence", "Seven books")
        self.cli(old, "add", "Check count", "--after", 1, "--key", "check")
        interrupted = self.cli(old, "claim", 2)["claim"]
        self.cli(old, "register", "Auditor", "audit")
        self.cli(old, "register", "Reader", "manual", actor="peer")
        self.cli(old, "delegate", "peer", "read", "Review shelf")
        self.cli(old, "queue", "audit1", "op", "audit")
        self.cli(old, "every", "review", "op", "--seconds", 60)
        self.assertFalse(self.cli(old, "startup", "--budget", 4096)["missing"])
        (self.original / "PROMPT.md").write_bytes(b"Check only the fictional shelf.")
        receipt = self.cli(old, "backup", self.vault)
        manifest = receipt["sha256"]
        snapshot = receipt["snapshot"]
        for path, expected in [(self.vault / (manifest + ".manifest"), manifest),
                               (self.original / "checkpoints" / snapshot["file"], snapshot["sha256"])]:
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), expected)

        original = (self.original / aw.DB).read_bytes()
        trial = self.cli(aw.SOURCE, "verify-backup", self.vault, manifest)
        self.assertTrue(trial["trial"] and trial["database"]["paused"])
        self.cli(aw.SOURCE, "recover", self.vault, manifest, self.original, failure="storage")
        recovered = self.cli(aw.SOURCE, "recover", self.vault, manifest, self.dest)
        self.assertEqual(recovered["database"]["restored_from"], snapshot["sha256"])
        self.assertEqual(recovered["verified"], manifest)
        self.assertEqual((self.original / aw.DB).read_bytes(), original)
        self.assertEqual(self.cli(old, "show", 2)["claim"], interrupted)

        new = self.dest / "aw.py"
        self.assertTrue(self.cli(new, "brief")["policy"]["paused"])
        self.assertEqual(self.cli(new, "doctor")["integrity"], "ok")
        self.assertEqual(self.cli(new, "lineage")[-1]["source"], snapshot["sha256"])
        self.assertEqual(self.cli(new, "recall", "shelf")[0]["sha"], sha)
        task = self.cli(new, "show", 1)
        self.assertEqual((task["stage"], task["evidence"]), ("done", "Seven books"))
        self.assertEqual([s["sha"] for s in task["sources"]], [sha])
        pending = self.cli(new, "show", 2)
        self.assertEqual(pending["title"], "Check count")
        self.assertIsNone(pending["claim"])
        self.assertTrue(pending["held"])
        self.assertEqual(self.cli(new, "job", "audit1")["status"], "held")
        self.assertEqual(self.cli(new, "deliveries")[0]["disposition"], "held")
        self.assertFalse(self.cli(new, "timers")[0]["enabled"])
        self.cli(new, "finish", 2, "--claim", interrupted, "--evidence", "late", failure="rejected")
        holds = self.cli(new, "holds")
        self.assertCountEqual([(h["kind"], h["item"]) for h in holds if h["resolution"] is None],
                              [("task", "2"), ("job", "audit1"), ("delivery", "op/read")])
        plain = self.cli(new, "startup", "--budget", 4096)
        focused = self.cli(new, "startup", "--focus", "recovery", "--budget", 4096)
        self.assertFalse(plain["missing"] or focused["missing"])
        self.assertEqual(plain["required"], focused["required"][:-1])
        self.assertEqual(focused["required"][-1]["workflow"]["commands"], [])
        self.check_guides(new)
        self.assertTrue(self.cli(new, "status")["paused"])

    def check_guides(self, new):
        archive = self.cli(new, "guides")
        self.assertCountEqual([g["name"] for g in archive], [p for p in GUIDES.values() if p])
        template = aw.GUIDE.encode()
        changed = (self.original / "AGENTS.md").read_bytes() not in (
            template, template.replace(b"\n", b"\r\n"))
        for row in archive:
            name = row["name"]
            saved = (self.original / name).read_bytes()
            self.assertEqual(row["prior_sha"], sha256(saved).hexdigest())
            expected = saved if name == "PROMPT.md" and not changed else aw.GUIDE.encode()
            self.assertEqual((self.dest / name).read_bytes(), expected)
            self.assertEqual(row["installed"], sha256(expected).hexdigest())
            if changed and name == "PROMPT.md":
                self.assertIsNone(row["chosen"])
                self.cli(new, "start", failure="rejected")
            else:
                self.assertEqual(row["chosen"], row["installed"])

    def test_damaged_snapshot_refuses_recovery(self):
        receipt = self.cli(self.original / "aw.py", "backup", self.vault)
        manifest = receipt["sha256"]
        inventory = json.loads((self.vault / (manifest + ".manifest")).read_bytes())
        chunk = self.vault / (inventory[aw.DB]["chunks"][0] + ".chunk")
        chunk.write_bytes(b"truncated")
        self.cli(aw.SOURCE, "verify-backup", self.vault, manifest, failure="rejected")
        self.cli(aw.SOURCE, "recover", self.vault, manifest, self.dest, failure="rejected")
        self.assertFalse(self.dest.exists())
