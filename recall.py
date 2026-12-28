"""Bounded room-local signals. Only callers can request inference or human review."""
import json
import re

import reflection as rf
from contextual import encode
from evidence import require

READS = {"memory-review"}
WRITES = {"memory-pick", "memory-close"}
LIMIT = 64
TABLE = """CREATE TABLE IF NOT EXISTS memory_signals(
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, refs TEXT NOT NULL, digest TEXT UNIQUE NOT NULL,
 picked TEXT, session TEXT, closed TEXT,
 CHECK((picked IS NULL)=(session IS NULL)))"""


def commands(cmd, content, label):
    cmd.add_parser("memory-review", help="Inspect pending evidence references")
    p = cmd.add_parser("memory-pick", help="Reserve one signal for local review")
    p.add_argument("session", type=label)
    p = cmd.add_parser("memory-close", help="Close one signal without changing knowledge")
    p.add_argument("id", type=int)
    p.add_argument("--proof", type=content, required=True)
    # Register extensions


def exists(db, name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def paused(db):
    return bool(db.execute("SELECT paused FROM policy").fetchone()[0])


def signal(db, kind, refs):
    refs = sorted(set(refs))
    key = rf.digest([kind, refs])
    db.execute(TABLE)
    if db.execute("SELECT count(*) FROM memory_signals WHERE closed IS NULL").fetchone()[0] >= LIMIT:
        return
    db.execute("INSERT OR IGNORE INTO memory_signals(kind,refs,digest) VALUES(?,?,?)",
               (kind, encode(refs), key))


def words(text):
    return {w for w in rf.terms(text[:2000]) if len(w) >= 5 and w not in {
        "their", "these", "prefer", "would", "first", "second", "other", "failed", "check", "about"}}


def facts(text):
    if len(text) < 2 or len(text) > 4096 or not text.startswith("{"):
        return {}
    try:
        obj = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    if not isinstance(obj.get("ref"), str) or not obj["ref"] or not isinstance(obj.get("facts"), dict):
        return {}
    return {(obj["ref"], k): encode(v) for k, v in obj["facts"].items() if type(v) in (bool, str, int)}


def observe(db, a, result):
    if a.command not in ("note", "ingest", "verify", "review", "finish") or paused(db):
        return
    if a.command == "note":
        key = result["note"]
        ref = "n" + str(key)
        if a.supersedes:
            signal(db, "correction", [ref, "n" + str(a.supersedes)])
        values = facts(a.body)
        preference = re.search(r"\bprefer\b", a.body[:2000], re.I)
        if values or preference:
            for old, text in db.execute("""SELECT id,substr(body,1,4097) FROM notes n WHERE id<?
                    AND NOT EXISTS(SELECT 1 FROM notes x WHERE x.supersedes=n.id)
                    ORDER BY id DESC LIMIT 64""", (key,)):
                refs = [ref, "n" + str(old)]
                previous = facts(text)
                if any(k in previous and previous[k] != v for k, v in values.items()):
                    signal(db, "possible-conflict", refs)
                    break
                if (preference and re.search(r"\bprefer\b", text, re.I) and words(a.body) & words(text)
                        and a.body.casefold().strip() != text.casefold().strip()):
                    signal(db, "possible-preference", refs)
                    break
    elif a.command == "ingest":
        if result.get("changed"):
            row = db.execute("SELECT id,previous FROM current_docs WHERE name=?", (a.name,)).fetchone()
            if row and row[1]:
                signal(db, "source-revision", [f"d{v}" for v in row])
    else:
        rows = db.execute("""SELECT e.id,e.task,e.action,substr(t.title,1,500),t.goal,t.stage
                             FROM events e JOIN tasks t ON t.id=e.task ORDER BY e.id DESC LIMIT 64""")
        last = next(rows, None)
        if not last or last[1] != a.task:
            return
        if last[2] in rf.FAILURES:
            for eid, task, action, title, goal, stage in rows:
                if task != last[1] and action in rf.FAILURES and words(title) & words(last[3]):
                    signal(db, "recurring-failure", [f"e{eid}", f"e{last[0]}"])
                    break
        if last[4] and last[5] == "done" and not db.execute(
                "SELECT 1 FROM tasks WHERE goal=? AND stage!='done'", (last[4],)).fetchone():
            signal(db, "goal-complete", [f"e{last[0]}"])
    # Observe extensions


def pending(db):
    if not exists(db, "memory_signals"):
        return []
    return [dict(id=i, kind=k, refs=json.loads(r), reserved=owner is not None)
            for i, k, r, owner in db.execute(
                "SELECT id,kind,refs,picked FROM memory_signals WHERE closed IS NULL ORDER BY id LIMIT 64")]


def hint(db, a, output):
    if output["missing"] or paused(db):
        return
    queue = pending(db)
    if queue:
        output["review_pending"] = len(queue)
        if not a.full and len(encode(output)) + 2 > a.budget:
            del output["review_pending"]


def verify(db):
    if exists(db, "memory_signals"):
        for kind, refs, key in db.execute("SELECT kind,refs,digest FROM memory_signals"):
            require(key == rf.digest([kind, json.loads(refs)]), "Invalid signal digest")
    # Verify extensions


def execute(db, a):
    require(not paused(db), "Workspace paused")
    if a.command == "memory-review":
        items = pending(db)
        return dict(untrusted=True, signals=items, saturated=len(items) == LIMIT)
    if a.command == "memory-pick":
        item = next((r for r in pending(db) if not r["reserved"]), None)
        require(item, "No unreserved signal")
        used = db.execute("SELECT count(*) FROM memory_signals WHERE picked=? AND session=?",
                          (a.actor, a.session)).fetchone()[0]
        require(used < 2, "Review budget exhausted")
        db.execute("UPDATE memory_signals SET picked=?, session=? WHERE id=?", (a.actor, a.session, item["id"]))
        item["reserved"] = True
        require(item in pending(db), "Reservation readback failed")
        return dict(untrusted=True, signal=item, remaining=1-used)
    if a.command == "memory-close":
        require(exists(db, "memory_signals") and len(a.proof) <= 500, "Missing signal or oversized proof")
        changed = db.execute("""UPDATE memory_signals SET closed=? WHERE id=? AND closed IS NULL
                                AND (picked IS NULL OR picked=?)""", (a.proof, a.id, a.actor))
        require(changed.rowcount == 1 and db.execute("SELECT closed FROM memory_signals WHERE id=?",
                (a.id,)).fetchone()[0] == a.proof, "Unknown, reserved or already closed")
        return dict(closed=a.id)
    raise ValueError("Unknown memory operation")
