"""Versioned offline handoffs. No provider process, import hook or network client."""
import json
from pathlib import Path
import re
import uuid

import evidence
from evidence import require
from objectives import rows

SCHEMA = """
CREATE TABLE extensions(name TEXT PRIMARY KEY, manifest TEXT NOT NULL, actor TEXT NOT NULL);
CREATE TABLE packets(
 id TEXT PRIMARY KEY, provider TEXT NOT NULL, actor TEXT NOT NULL, capability TEXT NOT NULL,
 question TEXT NOT NULL, passage INTEGER REFERENCES passages(id), task INTEGER REFERENCES tasks(id),
 claim TEXT, nonce TEXT NOT NULL UNIQUE, digest TEXT NOT NULL, state TEXT NOT NULL,
 receipt TEXT, run TEXT, recorded_by TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(provider,run)
);
CREATE TABLE packet_events(
 id INTEGER PRIMARY KEY, packet TEXT REFERENCES packets(id), actor TEXT NOT NULL,
 action TEXT NOT NULL, proof TEXT NOT NULL, stamp TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE VIEW packet_status AS
 SELECT b.*,c.id IS NULL AS stale,
    (b.task IS NOT NULL AND (t.claim IS NOT b.claim OR t.held OR
       EXISTS (SELECT 1 FROM task_blocks WHERE task=b.task AND origin!=task) OR
       EXISTS (SELECT 1 FROM suspended WHERE id=b.task))) AS interrupted
 FROM packets b JOIN passages p ON p.id=b.passage LEFT JOIN current_docs c ON c.id=p.doc
 LEFT JOIN tasks t ON t.id=b.task;
PRAGMA user_version=8;
"""
PROTOCOL = "aw.provider/1"
EXTENSION = "aw.extension/1"
RECEIPT = "aw.receipt/1"
GUIDES = {"codex": "AGENTS.md", "claude": "CLAUDE.md",
          "copilot": ".github/copilot-instructions.md", "local": "PROMPT.md"}
CAPS = ("extract", "summarize", "review")
READS = {"providers", "packet"}
WRITES = {"extension", "prepare", "issue", "record", "observe", "check-result", "withdraw"}


def commands(cmd, label, content):
    cmd.add_parser("providers", help="List offline adapter contracts")
    cmd.add_parser("extension").add_argument("manifest", type=Path)
    for op in ("prepare", "issue", "packet", "record", "observe", "check-result", "withdraw"):
        p = cmd.add_parser(op)
        p.add_argument("packet", type=label)
        if op == "prepare":
            p.add_argument("provider", type=label)
            p.add_argument("capability", choices=CAPS)
            p.add_argument("question", type=content)
            p.add_argument("--passage", type=int, required=True)
            p.add_argument("--task", type=int)
            p.add_argument("--claim", type=label)
        if op in ("record","observe"):
            p.add_argument("receipt", type=Path)
        if op == "check-result":
            p.add_argument("--outcome", choices=("verified", "rejected", "uncertain"), required=True)
            p.add_argument("--digest", required=True)
        if op in ("check-result", "withdraw"):
            p.add_argument("--proof", type=content, required=True)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return evidence.fingerprint(canonical(value).encode())


def read_json(path):
    def distinct(pairs):
        require(len(dict(pairs)) == len(pairs), "Duplicate JSON field")
        return dict(pairs)
    return json.loads(evidence.read(path).decode("utf-8-sig"), object_pairs_hook=distinct)


def manifest(value):
    require(isinstance(value, dict) and set(value) == {"schema", "name", "protocol", "capabilities"}
            and value["schema"] == EXTENSION and value["protocol"] == PROTOCOL
            and isinstance(value["name"], str) and re.fullmatch(r"x-[a-z0-9-]{1,40}", value["name"]),
            "Expected a compatible data-only extension")
    caps = value["capabilities"]
    require(isinstance(caps, list) and caps and all(c in CAPS for c in caps)
            and len(set(caps)) == len(caps), "Unsupported or repeated capability")
    return value


def directory(db):
    builtins = [{"name": name, "guide": guide, "protocol": PROTOCOL,
                 "capabilities": list(CAPS)} for name, guide in GUIDES.items()]
    return builtins + [manifest(json.loads(r[0])) for r in
                       db.execute("SELECT manifest FROM extensions ORDER BY name")]


def envelope(db, row):
    source = db.execute("""SELECT d.name,d.sha,p.id,p.line,p.body FROM passages p
                           JOIN documents d ON d.id=p.doc WHERE p.id=?""",
                        (row["passage"],)).fetchone()
    return {"schema": PROTOCOL, "request": row["id"], "nonce": row["nonce"],
            "provider": row["provider"], "capability": row["capability"],
            "guide": GUIDES.get(row["provider"]), "question": row["question"],
            "source": dict(zip(("name", "sha", "passage", "line", "body"), source)),
            "authorized": False}


def validate_packet(value):
    require(isinstance(value, dict) and set(value) == {"payload", "digest"}, "Expected issued packet")
    p = value["payload"]
    require(isinstance(p, dict) and set(p) == {"schema", "request", "nonce", "provider",
            "capability", "guide", "question", "source", "authorized"}
            and p["schema"] == PROTOCOL and p["authorized"] is False
            and p["capability"] in CAPS and isinstance(p["provider"], str)
            and (p["provider"] in GUIDES or re.fullmatch(r"x-[a-z0-9-]{1,40}", p["provider"]))
            and p["guide"] == GUIDES.get(p["provider"]) and value["digest"] == digest(p),
            "Incompatible or altered packet")
    s = p["source"]
    require(isinstance(s, dict) and set(s) == {"name", "sha", "passage", "line", "body"}
            and all(isinstance(v, str) and v.strip() for v in
                    (p["request"], p["nonce"], p["question"], s["name"], s["sha"], s["body"]))
            and re.fullmatch("[A-Za-z0-9][A-Za-z0-9._-]{0,63}", p["request"])
            and len(s["body"]) <= 8000 and len(p["question"]) <= 2000
            and type(s["passage"]) is int and type(s["line"]) is int
            and re.fullmatch("[0-9a-f]{64}", s["sha"]) and re.fullmatch("[0-9a-f]{32}", p["nonce"]),
            "Invalid request or evidence")
    return p


def validate_receipt(doc, provider, packet, sha):
    require(isinstance(doc, dict) and set(doc) == {"schema", "request", "provider", "digest",
            "run", "status", "output", "proof"} and doc["schema"] == RECEIPT
            and all(isinstance(v, str) and v.strip() for v in doc.values())
            and (doc["provider"], doc["request"], doc["digest"]) == (provider, packet, sha)
            and doc["status"] in ("completed", "failed", "uncertain")
            and len(doc["run"]) <= 256 and len(doc["output"]) <= 65536 and len(doc["proof"]) <= 4096,
            "Incompatible or mismatched receipt")
    return doc


def log(db, packet, actor, state, proof=""):
    db.execute("UPDATE packets SET state=? WHERE id=?", (state, packet))
    db.execute("INSERT INTO packet_events(packet,actor,action,proof) VALUES(?,?,?,?)",
               (packet, actor, state, proof))
    return {"request": packet, "state": state}


def expire(db, reason=None):
    for key, state in db.execute("""SELECT id,state FROM packet_status
             WHERE state IN ('prepared','issued','reported','uncertain')
             AND (? IS NOT NULL OR stale OR interrupted)""", (reason,)).fetchall():
        if reason is None and state in ("reported","uncertain"):
            continue
        log(db, key, "room", "withdrawn" if state == "prepared" else "interrupted",
            reason or "Claim or source changed")


def verify(db):
    directory(db)
    cursor = db.execute("SELECT * FROM packets")
    fields = [column[0] for column in cursor.description]
    for values in cursor:
        row = dict(zip(fields, values))
        require(row["digest"] == digest(envelope(db, row)), "Stored packet mismatch")
        if row["receipt"]:
            doc = validate_receipt(json.loads(row["receipt"]), row["provider"], row["id"], row["digest"])
            require(row["run"] == doc["run"], "Stored run mismatch")


def prepare(db, a):
    args = (a.provider, a.actor, a.capability, a.question, a.passage, a.task, a.claim)
    prior = db.execute("""SELECT provider,actor,capability,question,passage,task,claim FROM packets
                          WHERE id=?""", (a.packet,)).fetchone()
    if prior:
        require(tuple(prior) == args, "Conflicting request ID")
        return {"request": a.packet, "created": False}
    require(any(m["name"] == a.provider and a.capability in m["capabilities"] for m in directory(db)),
            "Unknown provider or unsupported capability")
    require(db.execute("""SELECT 1 FROM passages p JOIN current_docs c ON c.id=p.doc
                          WHERE p.id=? AND length(p.body)<=8000""", (a.passage,)).fetchone()
            and len(a.question) <= 2000, "Select one bounded current passage and question")
    require((a.task is None) == (a.claim is None), "Supply task and claim together")
    if a.task is not None:
        require(db.execute("SELECT 1 FROM tasks WHERE id=? AND owner=? AND claim=?",
                           (a.task, a.actor, a.claim)).fetchone(), "Wrong owner or claim")
    db.execute("""INSERT INTO packets(id,provider,actor,capability,question,passage,task,claim,
                  nonce,digest,state) VALUES(?,?,?,?,?,?,?,?,?,'','prepared')""",
               (a.packet, *args, uuid.uuid4().hex))
    row = db.execute("SELECT * FROM packet_status WHERE id=?", (a.packet,)).fetchone()
    require(not row["interrupted"], "Task blocked")
    db.execute("UPDATE packets SET digest=? WHERE id=?", (digest(envelope(db, row)), a.packet))
    log(db, a.packet, a.actor, "prepared")
    return {"request": a.packet, "created": True}


def execute(db, a):
    op = a.command
    if op == "providers":
        return {"protocol": PROTOCOL, "authorized": False, "adapters": directory(db)}
    if op == "extension":
        data = manifest(read_json(a.manifest))
        old = db.execute("SELECT manifest FROM extensions WHERE name=?", (data["name"],)).fetchone()
        require(not old or old[0] == canonical(data), "Conflicting extension name")
        if not old:
            db.execute("INSERT INTO extensions VALUES(?,?,?)", (data["name"], canonical(data), a.actor))
        return {"registered": data["name"], "authorized": False}
    if op in ("prepare", "issue"):
        require(not db.execute("SELECT paused FROM policy").fetchone()[0], "Workspace paused")
    if op == "prepare":
        return prepare(db, a)
    row = db.execute("SELECT * FROM packet_status WHERE id=?", (a.packet,)).fetchone()
    require(row, "Unknown request")
    state = row["state"]
    if op == "packet":
        info = dict(row)
        if info["receipt"]:
            info["receipt"] = json.loads(info["receipt"])
            info["receipt_digest"] = digest(info["receipt"])
        observations = rows(db, "SELECT * FROM observations WHERE packet=? ORDER BY id", a.packet)
        for entry in observations:
            entry["receipt"] = json.loads(entry["receipt"])
        info["observations"] = observations
        info["current_authority"] = False
        if observations:
            info["receipt_digest"] = observations[-1]["digest"]
        info["events"] = rows(db, "SELECT * FROM packet_events WHERE packet=? ORDER BY id", a.packet)
        info["authorized"] = False
        return info
    if op == "withdraw":
        require(row["actor"] == a.actor and state in ("prepared", "issued"), "No active request")
        return log(db, a.packet, a.actor, "withdrawn" if state == "prepared" else "interrupted", a.proof)
    if op in ("issue", "record"):
        require(not row["stale"] and not row["interrupted"], "Stale evidence or claim")
    if op == "observe":
        doc = validate_receipt(read_json(a.receipt), row["provider"], a.packet, row["digest"])
        sha = digest(doc)
        require(state not in ("prepared","withdrawn"), "No issued operation")
        require(not row["run"] or row["run"] == doc["run"], "Different provider run")
        if db.execute("SELECT 1 FROM observations WHERE digest=?", (sha,)).fetchone():
            return {"request": a.packet, "state": state, "duplicate": True}
        if not row["run"]:
            require(not db.execute("SELECT 1 FROM packets WHERE provider=? AND run=?",
                                   (row["provider"], doc["run"])).fetchone(), "Run already used")
            db.execute("UPDATE packets SET run=? WHERE id=?", (doc["run"], a.packet))
        db.execute("INSERT INTO observations(packet,digest,receipt,actor) VALUES(?,?,?,?)",
                   (a.packet, sha, canonical(doc), a.actor))
        return log(db, a.packet, a.actor, "reported", sha)
    if op == "issue":
        require(row["actor"] == a.actor and state == "prepared", "Request unavailable")
        packet = {"payload": envelope(db, row), "digest": row["digest"]}
        validate_packet(packet)
        log(db, a.packet, a.actor, "issued")
        return packet
    if op == "record":
        doc = validate_receipt(read_json(a.receipt), row["provider"], a.packet, row["digest"])
        if row["receipt"]:
            require(row["receipt"] == canonical(doc), "Conflicting receipt")
            return {"request": a.packet, "state": state, "duplicate": True}
        require(state == "issued", "No outstanding request")
        require(not db.execute("SELECT 1 FROM packets WHERE provider=? AND run=?",
                               (row["provider"], doc["run"])).fetchone(), "Run already used")
        db.execute("UPDATE packets SET receipt=?,run=?,recorded_by=? WHERE id=?",
                   (canonical(doc), doc["run"], a.actor, a.packet))
        db.execute("INSERT INTO observations(packet,digest,receipt,actor) VALUES(?,?,?,?)",
                   (a.packet, digest(doc), canonical(doc), a.actor))
        return log(db, a.packet, a.actor, "reported", digest(doc))
    require(state in ("reported", "uncertain") and a.actor not in (row["actor"], row["recorded_by"]),
            "An independent checker and a reported receipt are required")
    latest = db.execute("SELECT receipt,actor FROM observations WHERE packet=? ORDER BY id DESC",
                        (a.packet,)).fetchone()
    require(latest and latest["actor"] != a.actor, "Observer cannot verify their own evidence")
    receipt = json.loads(latest["receipt"])
    require(a.digest == digest(receipt), "Inspect the exact current receipt first")
    require(a.outcome != "verified" or receipt["status"] == "completed",
            "Only a reported completion can be verified")
    return log(db, a.packet, a.actor, a.outcome, a.digest + " " + a.proof)
