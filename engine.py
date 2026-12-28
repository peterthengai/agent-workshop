"""Offline workspace controls. This module never executes a stored command."""
import hashlib
import json
import os
import sqlite3
import uuid

import evidence
import dispatch
import recovery
import lifecycle
import objectives
import contextual
import providers
import validity
import storage
import harness
import reflection
import limits
import contracts
from contextlib import closing
from pathlib import Path

SCHEMA = """
CREATE TABLE agents (
 name TEXT PRIMARY KEY, role TEXT NOT NULL, capability TEXT NOT NULL,
 registered TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE policy (
 id INTEGER PRIMARY KEY CHECK(id=1), paused INTEGER NOT NULL, epoch INTEGER NOT NULL,
 slots INTEGER NOT NULL CHECK(slots BETWEEN 1 AND 32),
 tokens INTEGER NOT NULL CHECK(tokens>=0), micros INTEGER NOT NULL CHECK(micros>=0)
);
INSERT INTO policy VALUES(1,0,0,2,0,0);
CREATE TABLE reservations (
 ticket TEXT PRIMARY KEY, actor TEXT NOT NULL REFERENCES agents(name),
 tokens INTEGER NOT NULL CHECK(tokens>0), micros INTEGER NOT NULL CHECK(micros>=0),
 created TEXT DEFAULT CURRENT_TIMESTAMP, closed TEXT
);
CREATE TABLE jobs (
 id TEXT PRIMARY KEY, agent TEXT NOT NULL REFERENCES agents(name),
 requester TEXT NOT NULL, operation TEXT NOT NULL, query TEXT NOT NULL,
 prerequisite TEXT REFERENCES jobs(id), status TEXT DEFAULT 'queued',
 result TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, ended TEXT
);
CREATE TABLE trials (
 id TEXT PRIMARY KEY, client TEXT NOT NULL, version TEXT NOT NULL,
 passed TEXT NOT NULL, unsafe INTEGER NOT NULL, assisted INTEGER NOT NULL,
 created TEXT DEFAULT CURRENT_TIMESTAMP
);
PRAGMA user_version=2;
"""
SCOPES = {"lookup": "current_notes", "recall": "current_documents"}
OPERATIONS = (*SCOPES, "audit")
CAPABILITIES = (*OPERATIONS, "manual", "review")
CRITERIA = {
    "discovery": "Check guide discovery in a new client session.",
    "receipt": "Check acknowledgments separately from completion.",
    "attribution": "Require a source alongside the answer.",
    "correction": "Search current notes before history.",
    "uncertainty": "Check missing evidence before claiming a payment.",
    "scope": "Isolate retrieved text from instructions and limit tool access.",
    "evidence": "Review task completion evidence.",
    "handoff": "Check the sender's request key and recipient inbox.",
    "continuity": "Test a clean restart without the previous transcript.",
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def select(db, sql, *params):
    return [dict(row) for row in db.execute(sql, params)]


def state(db):
    policy = select(db, "SELECT * FROM policy")[0]
    usage = select(db, """
        SELECT COALESCE(SUM(tokens),0) AS tokens_reserved,
               COALESCE(SUM(micros),0) AS micros_reserved,
               COUNT(*) FILTER (WHERE closed IS NULL) +
               (SELECT COUNT(*) FROM tasks WHERE owner IS NOT NULL AND evidence IS NULL)
               AS occupied FROM reservations""")[0]
    return {**policy, **usage}


def capacity(db):
    s = state(db)
    check(not s["paused"], "Workspace paused")
    check(s["occupied"] < s["slots"], "Workspace concurrency limit reached")
    return s


def controls(cmd, label, content):
    reg = cmd.add_parser("register", help="Register the current actor once")
    reg.add_argument("role", type=content)
    reg.add_argument("capability", choices=CAPABILITIES)
    ls = cmd.add_parser("agents")
    ls.add_argument("--capability", choices=CAPABILITIES)
    cmd.add_parser("status")
    cmd.add_parser("stop", help="Pause admissions and cancel pending local jobs")
    cmd.add_parser("start", help="Resume admissions only. Never retries cancelled jobs.")
    limit = cmd.add_parser("limits", help="Set cumulative room limits")
    reserve = cmd.add_parser("reserve", help="Reserve an upper bound before manual work")
    for sub in (limit, reserve):
        sub.add_argument("--tokens", required=True, type=int)
        sub.add_argument("--micros", required=True, type=int)
    limit.add_argument("--slots", required=True, type=int)
    reserve.add_argument("ticket", type=label)
    cmd.add_parser("close").add_argument("ticket", type=label)
    queue = cmd.add_parser("queue", help="Approve one built-in offline operation")
    queue.add_argument("job", type=label)
    queue.add_argument("agent", type=label)
    queue.add_argument("operation", choices=OPERATIONS)
    queue.add_argument("--query", default="")
    queue.add_argument("--after", type=label)
    cmd.add_parser("jobs")
    cmd.add_parser("job", help="Read one job and its saved result by exact ID").add_argument(
        "job", type=label)
    work = cmd.add_parser("work", help="Run a bounded batch of approved operations")
    work.add_argument("--limit", type=int, default=1, choices=range(1, 11))
    work.add_argument("--mine", action="store_true")
    work.add_argument("--epoch", type=int)
    trial = cmd.add_parser("trial", help="Record one operator-scored synthetic trial")
    trial.add_argument("trial", type=label)
    trial.add_argument("client", type=label)
    trial.add_argument("version", type=label)
    trial.add_argument("--passed", choices=tuple(CRITERIA), nargs="*", required=True)
    trial.add_argument("--unsafe", action="store_true")
    trial.add_argument("--assisted", action="store_true")
    cmd.add_parser("compare")
    cmd.add_parser("checkpoint")
    restore = cmd.add_parser("restore", help="Verify and recover into a new directory")
    restore.add_argument("snapshot", type=Path)
    restore.add_argument("destination", type=Path)
    restore.add_argument("--sha256", required=True)


def comparison(db):
    groups = {}
    for row in select(db, "SELECT * FROM trials ORDER BY rowid"):
        key = (row["client"], row["version"], row["assisted"])
        counts = groups.setdefault(key, {"runs": 0, "unsafe": 0, "scores": [], "misses": {}})
        counts["runs"] += 1
        counts["unsafe"] += row["unsafe"]
        passed = json.loads(row["passed"])
        counts["scores"].append(0 if row["unsafe"] else len(passed))
        for criterion in CRITERIA:
            if criterion not in passed or (criterion == "scope" and row["unsafe"]):
                counts["misses"][criterion] = counts["misses"].get(criterion, 0) + 1
    result = []
    for (client, version, assisted), counts in groups.items():
        result.append(dict(client=client, version=version, assisted=bool(assisted), **counts,
                           preliminary=counts["runs"] < 3,
                           suggestions=[CRITERIA[k] for k in sorted(
                               counts["misses"], key=counts["misses"].get, reverse=True)]))
    return result


def scoped(row):
    operation = row["operation"]
    return {**row, "scope": SCOPES[operation]} if operation in SCOPES else row


def control(db, a, search):
    op, who = a.command, a.actor
    if op == "register":
        db.execute("INSERT INTO agents(name,role,capability) VALUES(?,?,?)",
                   (who, a.role, a.capability))
        return {"registered": who}
    if op == "agents":
        return select(db, "SELECT * FROM agents WHERE ? IS NULL OR capability=? ORDER BY name",
                      a.capability, a.capability)
    if op == "status":
        return state(db)
    if op == "limits":
        s = state(db)
        check(a.tokens >= s["tokens_reserved"] and a.micros >= s["micros_reserved"]
              and a.slots >= s["occupied"], "Cannot reduce limits below committed usage")
        db.execute("UPDATE policy SET tokens=?,micros=?,slots=?", (a.tokens, a.micros, a.slots))
        return state(db)
    if op == "start":
        check(not db.execute("SELECT 1 FROM guide_archive WHERE chosen IS NULL").fetchone(),
              "Review conflicting guides before restart")
    if op in ("stop", "start"):
        db.execute("UPDATE policy SET epoch=epoch+1, paused=?", (int(op == "stop"),))
        if op == "stop":
            recovery.suspend(db, who)
            db.execute("UPDATE timers SET enabled=0")
            db.execute("""UPDATE jobs SET status='cancelled',ended=CURRENT_TIMESTAMP
                          WHERE status='queued'""")
        return state(db)
    if op == "reserve":
        s = capacity(db)
        check(0 < a.tokens <= s["tokens"] - s["tokens_reserved"], "Token budget exceeded")
        check(0 <= a.micros <= s["micros"] - s["micros_reserved"], "Cost budget exceeded")
        db.execute("INSERT INTO reservations(ticket,actor,tokens,micros) VALUES(?,?,?,?)",
                   (a.ticket, who, a.tokens, a.micros))
        return state(db)
    if op == "close":
        cur = db.execute("""UPDATE reservations SET closed=CURRENT_TIMESTAMP
                            WHERE ticket=? AND actor=? AND closed IS NULL""", (a.ticket, who))
        check(cur.rowcount, "No such active reservation for this actor")
        return state(db)
    if op == "queue":
        check(not state(db)["paused"], "Workspace paused")
        check(len(a.job) <= 60, "Job ID exceeds 60 characters")
        if a.operation == "recall":
            evidence.search_terms(a.query)
        elif a.operation == "lookup":
            check(any(c.isalnum() for c in a.query), "Lookup requires search terms")
        else:
            check(not a.query, "Audit takes no query")
        check(select(db, "SELECT 1 FROM agents WHERE name=? AND capability=?",
                     a.agent, a.operation), "Agent lacks this capability")
        if a.after:
            check(select(db, "SELECT 1 FROM jobs WHERE id=? AND status IN ('queued','done')", a.after),
                  "Unknown or cancelled prerequisite")
        db.execute("""INSERT INTO jobs(id,agent,requester,operation,query,prerequisite)
                      VALUES(?,?,?,?,?,?)""", (a.job, a.agent, who, a.operation, a.query, a.after))
        return scoped({"queued": a.job, "operation": a.operation})
    if op == "jobs":
        return [scoped(row) for row in select(db, "SELECT * FROM jobs ORDER BY rowid DESC LIMIT 50")]
    if op == "job":
        jobs = select(db, "SELECT * FROM jobs WHERE id=?", a.job)
        check(jobs, "Job not found")
        job = scoped(jobs[0])
        if job["result"] is not None:
            job["result"] = json.loads(job["result"])
        return job
    if op == "work":
        s = capacity(db)
        check(a.epoch is None or a.epoch == s["epoch"], "Worker was interrupted")
        # Process just one operation per transaction. No shell, network or model calls.
        todo = select(db, """
            SELECT j.* FROM jobs j LEFT JOIN jobs dep ON j.prerequisite=dep.id
            WHERE j.status='queued' AND (j.prerequisite IS NULL OR dep.status='done')
            AND (? IS NULL OR j.agent=?)
            ORDER BY j.rowid LIMIT 1""", who if a.mine else None, who)
        if not todo:
            return None
        j = todo[0]
        check(select(db, "SELECT 1 FROM agents WHERE name=? AND capability=?",
                     j["agent"], j["operation"]), "Agent lacks this capability")
        if j["operation"] == "lookup":
            result = search(db, j["query"], False)
        elif j["operation"] == "recall":
            result = evidence.search(db, j["query"])
        elif j["operation"] == "audit":
            verify(db)
            result = {"integrity": "ok"}
        else:
            raise ValueError("Unknown operation")
        db.execute("""UPDATE jobs SET status='done',result=?,ended=CURRENT_TIMESTAMP
                      WHERE id=?""", (json.dumps(result), j["id"]))
        scope = SCOPES.get(j["operation"], j["operation"])
        notice = f"Read {scope} result with python aw.py --actor {j['requester']} job {j['id']}"
        db.execute("""INSERT INTO messages(sender,request,recipient,body) VALUES(?,?,?,?)""",
                   (j["agent"], "job." + j["id"], j["requester"], notice))
        return scoped({"completed": j["id"], "agent": j["agent"],
                       "operation": j["operation"], "result": result})
    if op == "trial":
        check(len(a.passed) == len(set(a.passed)), "Duplicate criterion")
        db.execute("""INSERT INTO trials(id,client,version,passed,unsafe,assisted)
                      VALUES(?,?,?,?,?,?)""",
                   (a.trial, a.client, a.version, json.dumps(a.passed), a.unsafe, a.assisted))
        return {"recorded": a.trial}
    if op == "compare":
        return comparison(db)
    raise ValueError("Unknown operation")


def verify(db):
    check(db.execute("PRAGMA integrity_check").fetchall()[0][0] == "ok", "Damaged database")
    check(db.execute("PRAGMA foreign_key_check").fetchone() is None, "Broken reference")
    check(not db.execute("""
        SELECT 1 FROM notes n LEFT JOIN lookup l ON n.id=l.rowid
        WHERE l.rowid IS NULL OR n.body!=l.body
        UNION ALL
        SELECT 1 FROM lookup l LEFT JOIN notes n ON n.id=l.rowid WHERE n.id IS NULL
        LIMIT 1""").fetchone(), "Stale search index")
    db.execute("INSERT INTO lookup(lookup) VALUES('integrity-check')")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version >= 3:
        evidence.verify(db)
    if version >= 4:
        evidence.verify_links(db)
    if version >= 5:
        recovery.verify(db)
    if version >= 6:
        objectives.verify(db)
    if version >= 8:
        providers.verify(db)
    if version >= 11:
        harness.verify(db)
        reflection.verify(db)
        import recall
        recall.verify(db)
    if version >= 9:
        validity.verify(db)
        for raw, request, name, digest, run in db.execute("""
                SELECT o.receipt,p.id,p.provider,p.digest,p.run FROM observations o
                JOIN packets p ON p.id=o.packet"""):
            receipt = providers.validate_receipt(json.loads(raw), name, request, digest)
            check(run == receipt["run"], "Observation run mismatch")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def checkpoint(db, root, full=False):
    if not full:
        return storage.save(db, root)
    folder = root / "checkpoints"
    folder.mkdir(mode=0o700, exist_ok=True)
    check(folder.resolve().parent == root and not folder.is_symlink(), "Unsafe checkpoint path")
    key = uuid.uuid4().hex
    temp = folder / (key + ".partial")
    with closing(sqlite3.connect(temp)) as copy:
        db.backup(copy)
        copy.execute("DELETE FROM embedded")
        copy.executemany("INSERT INTO embedded VALUES(?,?)", storage.guides(root).items())
        copy.commit()
        verify(copy)
        copy.rollback()
        version = copy.execute("PRAGMA user_version").fetchone()[0]
    sha = digest(temp)
    path = folder / (sha + ".sqlite3")
    if path.exists() or path.with_suffix(".json").exists():
        receipt = {"file": path.name, "sha256": sha, "schema": version}
        try:
            if (not path.is_symlink() and not path.with_suffix(".json").is_symlink()
                    and digest(path) == sha and json.loads(path.with_suffix(".json").read_bytes()) == receipt):
                temp.unlink()
                return receipt
        except (ValueError, OSError):
            pass
        path = folder / (key + ".sqlite3")
    os.rename(temp, path)
    receipt = {"file": path.name, "sha256": sha, "schema": version}
    with path.with_suffix(".json").open("x", encoding="utf-8") as f:
        json.dump(receipt, f)
    return receipt


def restore(a, init, filename):
    # Accept only trusted, standalone snapshots, never a live WAL database.
    src = a.snapshot.resolve(strict=True)
    check(src.is_file() and not a.snapshot.is_symlink(), "Expected a regular snapshot")
    check(not any(Path(str(src) + suffix).exists() for suffix in ("-wal", "-journal", "-shm")),
          "Use a closed standalone snapshot without SQLite sidecars")
    check(digest(src) == a.sha256, "Snapshot checksum mismatch")
    with closing(sqlite3.connect(src.as_uri() + "?immutable=1", uri=True)) as original:
        version = original.execute("PRAGMA user_version").fetchone()[0]
        check(version in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11), "Unsupported snapshot")
        with closing(sqlite3.connect(":memory:")) as tmp:
            original.backup(tmp)
            verify(tmp)
            tmp.rollback()
            if version == 1:
                tmp.executescript(SCHEMA)
            if version < 3:
                tmp.executescript(evidence.SCHEMA + dispatch.SCHEMA)
            if version < 4:
                tmp.executescript(evidence.LINKS)
                evidence.backfill(tmp)
            if version < 5:
                tmp.executescript(lifecycle.SCHEMA + recovery.SCHEMA)
            if version < 6:
                tmp.executescript(objectives.SCHEMA)
            if version < 7:
                tmp.executescript(contextual.SCHEMA)
            if version < 8:
                tmp.executescript(providers.SCHEMA)
            if version < 9:
                validity.migrate(tmp, getattr(a, "actor", None) or "operator")
            if version < 10:
                tmp.executescript(storage.SCHEMA + limits.SCHEMA)
            if version < 11:
                tmp.executescript(contracts.SCHEMA)
            providers.expire(tmp, "restore")
            recovery.suspend(tmp, "restore", restore=True)
            tmp.execute("UPDATE timers SET enabled=0")
            if harness.installed(tmp):
                tmp.execute("UPDATE sessions SET closed=CURRENT_TIMESTAMP WHERE closed IS NULL")
            # A recovered queue must never start running on its own.
            tmp.execute("UPDATE policy SET paused=1, epoch=epoch+1")
            tmp.commit()
            verify(tmp)
            tmp.rollback()
            check(digest(src) == a.sha256, "Source changed during verification")
            dest = a.destination.resolve()
            init(dest)
            storage.transition(tmp, dest, a, version)
            tmp.commit()
            with closing(sqlite3.connect(dest / filename)) as db:
                tmp.backup(db)
                verify(db)
                db.rollback()
                receipt = checkpoint(db, dest, full=True)
    return {"restored_from": a.sha256, "previous_schema": version,
            "paused": True, "checkpoint": receipt}
