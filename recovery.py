"""Quarantine uncertain work. A saved snapshot cannot report its own future."""
from types import SimpleNamespace
import uuid
from pathlib import Path

import evidence
from evidence import require
import lifecycle
import validity

SCHEMA = """
ALTER TABLE deliveries ADD COLUMN disposition TEXT;
CREATE TABLE holds(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, item TEXT NOT NULL, reason TEXT NOT NULL,
 created TEXT DEFAULT CURRENT_TIMESTAMP, resolution TEXT, proof TEXT, actor TEXT,
 resolved TEXT
);
CREATE UNIQUE INDEX unresolved ON holds(kind,item) WHERE resolution IS NULL;
PRAGMA user_version=5;
"""


def commands(cmd, label):
    cmd.add_parser("holds", help="Inspect recovery and interruption history")
    p = cmd.add_parser("reconcile", help="Record independent evidence for one hold")
    p.add_argument("hold", type=label)
    p.add_argument("record", type=Path)
    p.add_argument("--authorize-retry", action="store_true",
                   help="Separately authorize admission after a confirmed non-execution")


def hold(db, kind, item, reason):
    db.execute("INSERT INTO holds(id,kind,item,reason) VALUES(?,?,?,?)",
               (uuid.uuid4().hex, kind, str(item), reason))


def interrupt(db, task, actor, action, proof="", restore=False):
    owner, claim, strict, stage = db.execute(
        "SELECT owner,claim,consequential,stage FROM tasks WHERE id=?", (task,)).fetchone()
    if owner and not claim and stage == "open":
        # A pre-v5 claim must not count as a first assignment after recovery.
        lifecycle.event(db, task, owner, "claim", "legacy assignment")
    db.execute("UPDATE transfers SET state='expired' WHERE kind='task' AND generation=? AND state='offered'",
               (claim,))
    lifecycle.event(db, task, actor, action, proof, claim)
    if restore or strict:
        hold(db, "task", task, action)
        db.execute("UPDATE tasks SET held=1 WHERE id=?", (task,))
    db.execute("""UPDATE tasks SET claim=NULL,owner=NULL WHERE id=? AND evidence IS NULL""",
               (task,))


def suspend(db, actor, restore=False):
    db.execute("UPDATE transfers SET state='expired' WHERE state='offered'")
    reason = "restore" if restore else "stop"
    if restore:
        # A resolution prepared for another branch must not authorize this copy.
        for old, kind, item in db.execute(
                "SELECT id,kind,item FROM holds WHERE resolution IS NULL").fetchall():
            db.execute("""UPDATE holds SET resolution='superseded',actor='restore',
                          resolved=CURRENT_TIMESTAMP WHERE id=?""", (old,))
            hold(db, kind, item, reason)
        for job, in db.execute("SELECT id FROM jobs WHERE status='queued'").fetchall():
            hold(db, "job", job, reason)
        db.execute("UPDATE jobs SET status='held' WHERE status='queued'")
        tasks = db.execute("""SELECT id FROM tasks WHERE NOT held
            AND stage NOT IN ('accepted','done','cancelled')""").fetchall()
    else:
        tasks = db.execute("SELECT id FROM tasks WHERE claim IS NOT NULL").fetchall()
    for task, in tasks:
        interrupt(db, task, actor, reason, restore=restore)
    for sender, request in db.execute("""SELECT sender,request FROM deliveries
            WHERE finished IS NULL AND disposition IS NULL""").fetchall():
        hold(db, "delivery", sender + "/" + request, reason)
    db.execute("""UPDATE deliveries SET disposition='held'
                  WHERE finished IS NULL AND disposition IS NULL""")


def verify(db):
    # Fail closed if a held item lost its reconciliation record or vice versa.
    expected = set(map(tuple, db.execute("""
        SELECT 'job',id FROM jobs WHERE status='held'
        UNION ALL SELECT 'task',cast(id AS TEXT) FROM tasks WHERE held
        UNION ALL SELECT 'delivery',sender||'/'||request FROM deliveries WHERE disposition='held'
    """)))
    actual = set(map(tuple, db.execute("SELECT kind,item FROM holds WHERE resolution IS NULL")))
    require(actual == expected, "Inconsistent recovery holds")
    require(not db.execute("""SELECT 1 FROM tasks WHERE
        (claim IS NOT NULL AND (held OR owner IS NULL OR evidence IS NOT NULL))
        OR (evidence IS NULL AND owner IS NOT NULL AND claim IS NULL)
        OR (stage IN ('accepted','done','submitted','verified','uncertain') AND evidence IS NULL)
        LIMIT 1""").fetchone(), "Inconsistent task state")


def resolve_task(db, task, outcome, proof, actor):
    row = db.execute("SELECT * FROM tasks WHERE id=? AND held", (task,)).fetchone()
    require(row, "Task not held")
    validity.control(db, task, actor)
    if db.execute("SELECT 1 FROM cancelled WHERE id=?", (task,)).fetchone():
        require(outcome == "cancelled", "Confirm cancellation before releasing resources")
    if outcome == "completed":
        require(row["stage"] not in ("revision", "rejected"), "Rework is still required")
        # A later report is a submission, never independent verification.
        stage = "submitted"
        if row["evidence"] is None:
            # This report becomes the actual submission. Bind it like finish.
            evidence.link_completion(db, SimpleNamespace(task=task, document=(), evidence=proof, actor=actor))
            validity.cite(db, task, proof)
        db.execute("""UPDATE tasks SET owner=COALESCE(owner,?), evidence=COALESCE(evidence,?),
                      completed=COALESCE(completed,CURRENT_TIMESTAMP) WHERE id=?""",
                   (actor, proof, task))
    elif outcome == "not-run":
        require(row["stage"] in ("open", "reworking", "rejected", "revision"),
                "Cannot replay a reported execution")
        stage = "open" if row["stage"] == "open" else "revision"
    else:
        stage = "cancelled"
    db.execute("UPDATE tasks SET held=0,stage=?,consequential=1 WHERE id=?", (stage, task))
    if outcome == "completed":
        validity.seal(db, task, "reconciliation", actor, proof)
    lifecycle.event(db, task, actor, "reconcile-" + outcome, proof)


def reconcile(db, a):
    return resolve(db, a, evidence.read_json(a.record))


def resolve(db, a, record):
    row = db.execute("SELECT * FROM holds WHERE id=? AND resolution IS NULL",
                     (a.hold,)).fetchone()
    require(row, "No unresolved hold with this ID")
    require(isinstance(record, dict) and set(record) == {"hold", "kind", "item", "outcome", "proof"}
            and all(isinstance(v, str) and v.strip() for v in record.values())
            and (record["hold"], record["kind"], record["item"]) ==
            (a.hold, row["kind"], row["item"]), "Expected evidence for this exact hold")
    outcome, proof, item = record["outcome"], record["proof"], row["item"]
    require(outcome in ("cancelled", "completed", "not-run"), "Leave unknown outcomes on hold")
    retry = outcome == "not-run" and row["kind"] != "delivery"
    require(a.authorize_retry == retry, "Only confirmed non-execution needs --authorize-retry")
    if row["kind"] == "task":
        resolve_task(db, int(item), outcome, proof, a.actor)
    elif row["kind"] == "job":
        status = {"cancelled": "cancelled", "completed": "reported", "not-run": "queued"}[outcome]
        if status == "queued":
            require(db.execute("""SELECT 1 FROM jobs WHERE id=? AND
                (prerequisite IS NULL OR prerequisite IN
                 (SELECT id FROM jobs WHERE status IN ('done','queued')))""", (item,)).fetchone(),
                    "Resolve the prerequisite first. A reported result is insufficient")
        db.execute("""UPDATE jobs SET status=?,ended=CASE WHEN ?!='queued' THEN CURRENT_TIMESTAMP END
                      WHERE id=? AND status='held'""", (status, status, item))
    else:
        # Never revive an old packet. Any new delegation needs a new request ID.
        db.execute("UPDATE deliveries SET disposition=? WHERE sender=? AND request=?",
                   (outcome, *item.split("/", 1)))
    db.execute("""UPDATE holds SET resolution=?,proof=?,actor=?,resolved=CURRENT_TIMESTAMP
                  WHERE id=?""", (outcome, proof, a.actor, a.hold))
    return {"resolved": a.hold, "outcome": outcome}
