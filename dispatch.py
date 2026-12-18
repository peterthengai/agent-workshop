"""Cooperative handoffs and bounded offline workers. No implicit client launches."""
import json
from pathlib import Path
import time

import evidence
import contextual

SCHEMA = """
CREATE TABLE deliveries(
 sender TEXT NOT NULL, request TEXT NOT NULL, route TEXT NOT NULL,
 result TEXT, proof TEXT, finished TEXT, turn TEXT UNIQUE,
 PRIMARY KEY(sender,request), FOREIGN KEY(sender,request) REFERENCES messages(sender,request)
);
CREATE TABLE timers(
 name TEXT PRIMARY KEY, requester TEXT NOT NULL, agent TEXT NOT NULL REFERENCES agents(name),
 seconds INTEGER NOT NULL, due INTEGER NOT NULL, enabled INTEGER NOT NULL
);
PRAGMA user_version=3;
"""
READS = {"deliveries", "timers", "brief", "doctor"}
ALL = READS | {"delegate", "reply", "confirm", "every", "disable", "tick"}


def commands(cmd, label, content):
    p = cmd.add_parser("delegate")
    p.add_argument("recipient", type=label)
    p.add_argument("request", type=label)
    p.add_argument("body", type=content)
    p.add_argument("--thread", type=label, help="Host thread for separately authorized delivery")
    p = cmd.add_parser("reply")
    p.add_argument("sender", type=label)
    p.add_argument("request", type=label)
    p.add_argument("result", type=content)
    p.add_argument("--proof", type=content, required=True)
    p = cmd.add_parser("confirm", help="Check a single host turn normalized by a trusted operator")
    p.add_argument("request", type=label)
    p.add_argument("receipt", type=Path)
    for op in READS:
        cmd.add_parser(op)
    p = cmd.add_parser("every", help="Register an interval for local integrity audits")
    p.add_argument("name", type=label)
    p.add_argument("agent", type=label)
    p.add_argument("--seconds", type=int, required=True)
    cmd.add_parser("disable").add_argument("name", type=label)
    cmd.add_parser("tick")
    p = cmd.add_parser("listen", help="Wait a bounded time for a message or a matching job")
    p.add_argument("--seconds", type=int, default=10)


def deliveries(db, who):
    return [dict(r) for r in db.execute("""
       SELECT d.*,m.recipient,m.acknowledged,m.body FROM deliveries d
       JOIN messages m USING(sender,request) WHERE d.sender=? OR m.recipient=?
       ORDER BY d.rowid DESC""", (who, who))]


def execute(db, a, state, resume, verify):
    op, who = a.command, a.actor
    check = evidence.require
    policy = state(db)
    if op == "deliveries":
        return deliveries(db, who)
    if op == "timers":
        return [dict(r) for r in db.execute("SELECT * FROM timers ORDER BY name")]
    if op == "brief":
        # Avoid expanding every dependency origin or copying a large inbox.
        if sum(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in
               ("tasks", "needs", "goals", "messages", "documents", "holds", "bookmarks",
                "jobs", "deliveries", "resources")) > 128:
            a.full, a.budget, a.query = False, 16384, None
            return {"compact": True, "policy": policy, "startup": contextual.startup(db, a)}
        pins = evidence.context(db)
        return {**resume(db, who), "policy": policy,
                "current": [p for p in pins if not p["stale"]],
                "review": [p["name"] for p in pins if p["stale"]],
                "pending": [r for r in deliveries(db, who) if not r["finished"] and not r["disposition"]],
                "directory": [dict(r) for r in db.execute(
                    "SELECT name,kind FROM current_docs ORDER BY kind,name")],
                "jobs": [r[0] for r in db.execute("SELECT id FROM jobs WHERE status='queued'")]}
    if op == "doctor":
        verify(db)
        stale = [r["name"] for r in evidence.context(db) if r["stale"]]
        dangling = [r[0] for r in db.execute("SELECT ticket FROM reservations WHERE closed IS NULL")]
        waiting = [r["request"] for r in deliveries(db, who) if not r["finished"] and not r["disposition"]]
        return {"integrity": "ok", "stale": stale, "active_tickets": dangling,
                "pending": waiting, "paused": bool(policy["paused"]),
                "suggestions": (["Review superseded bookmarks before reuse."] if stale else [])
                + (["Confirm each worker is alive before releasing any ticket."] if dangling else [])
                + (["Check for matching results before resending."] if waiting else [])}
    if op == "disable":
        check(db.execute("UPDATE timers SET enabled=0 WHERE name=?", (a.name,)).rowcount,
              "Unknown timer")
        return {"disabled": a.name}
    if op in ("delegate", "tick", "every"):
        check(not policy["paused"], "Workspace paused")
    if op == "delegate":
        check(not a.request.startswith("job."), "Reserved prefix")
        check(db.execute("SELECT 1 FROM agents WHERE name=?", (a.recipient,)).fetchone(),
              "Register the recipient")
        route = a.thread or ""
        previous = db.execute("""SELECT m.recipient,m.body,d.route FROM messages m
             LEFT JOIN deliveries d USING(sender,request) WHERE m.sender=? AND m.request=?""",
                              (who, a.request)).fetchone()
        if previous:
            check(not db.execute("""SELECT 1 FROM deliveries WHERE sender=? AND request=?
                                  AND disposition IS NOT NULL""", (who, a.request)).fetchone(),
                  "Interrupted delegation. Inspect holds before any new request")
            check(tuple(previous) == (a.recipient, a.body, route), "Conflicting request")
        else:
            db.execute("INSERT INTO messages(sender,request,recipient,body) VALUES(?,?,?,?)",
                       (who, a.request, a.recipient, a.body))
            db.execute("INSERT INTO deliveries(sender,request,route) VALUES(?,?,?)",
                       (who, a.request, route))
        return {"created": not previous, "request": a.request, "thread": route,
                "packet": f"[{who}/{a.request}] {a.body}", "host_sent": False}
    if op in ("reply", "confirm"):
        sender = who if op == "confirm" else a.sender
        row = db.execute("""SELECT m.recipient,m.acknowledged,m.body,d.route,d.finished
            FROM messages m JOIN deliveries d USING(sender,request)
            WHERE m.sender=? AND m.request=? AND d.disposition IS NULL""", (sender, a.request)).fetchone()
        check(row and not row["finished"], "Unknown or already finished request")
        turn = None
        if op == "confirm":
            raw = evidence.read(a.receipt)
            doc = json.loads(raw)
            check(isinstance(doc, dict) and set(doc) == {"thread", "turn", "status", "input", "result"}
                  and all(isinstance(v, str) and v.strip() for v in doc.values()), "Invalid receipt")
            check(row["route"] and doc["thread"] == row["route"] and doc["status"] == "completed"
                  and doc["input"] == f"[{sender}/{a.request}] {row['body']}", "Wrong host turn")
            turn, result, proof = doc["turn"], doc["result"], evidence.fingerprint(raw)
            db.execute("""UPDATE messages SET acknowledged=COALESCE(acknowledged,CURRENT_TIMESTAMP)
                          WHERE sender=? AND request=?""", (sender, a.request))
        else:
            check(not row["route"] and row["recipient"] == who and row["acknowledged"],
                  "Recipient must acknowledge a local request before replying")
            result, proof = a.result, a.proof
        db.execute("""UPDATE deliveries SET result=?,proof=?,turn=?,finished=CURRENT_TIMESTAMP
                      WHERE sender=? AND request=?""", (result, proof, turn, sender, a.request))
        return {"completed": a.request, "proof": proof}
    now = int(time.time())
    if op == "every":
        check(60 <= a.seconds <= 31536000 and len(a.name) <= 32, "Invalid interval or name")
        check(db.execute("SELECT 1 FROM agents WHERE name=? AND capability='audit'",
                         (a.agent,)).fetchone(), "Only local audit actors may run on a timer")
        db.execute("INSERT INTO timers VALUES(?,?,?,?,?,1)",
                   (a.name, who, a.agent, a.seconds, now + a.seconds))
        return {"due": now + a.seconds}
    if op == "tick":
        due = db.execute("SELECT * FROM timers WHERE enabled=1 AND due<=? ORDER BY due LIMIT 10",
                         (now,)).fetchall()
        for t in due:
            key = f"timer.{t['name']}.{t['due']}"
            db.execute("INSERT INTO jobs(id,agent,requester,operation,query) VALUES(?,?,?,'audit','')",
                       (key, t["agent"], t["requester"]))
            db.execute("UPDATE timers SET due=? WHERE name=?", (now+t["seconds"], t["name"]))
        return {"queued": len(due)} if due else None
    raise ValueError("Unknown operation")


def listen(root, a, run):
    evidence.require(1 <= a.seconds <= 300, "Use 1 to 300 seconds")
    def call(*args):
        return run(root, ["--actor", a.actor, *args])
    deadline = time.monotonic() + a.seconds
    epoch = call("status")["epoch"]
    while time.monotonic() < deadline:
        state = call("status")
        if state["paused"] or state["epoch"] != epoch:
            return {"stopped": True}
        inbox = call("resume")["inbox"]
        if inbox:
            return {"inbox": inbox}
        if state["occupied"] < state["slots"]:
            done = call("work", "--mine", "--epoch", str(epoch))
            if done:
                return {"completed": done}
        time.sleep(0.3)
    return {"timeout": True}
