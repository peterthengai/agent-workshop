"""Optional capabilities for schema 11. All mutations share the command transaction."""
import json

import budgets
import validity
import workfiles
from evidence import require

READS = {"file-check", "files", "session-resume", "lessons", "skill", "pools", "dashboard"}
WRITES = {"session-open", "session-close", "distill", "decide-lesson",
          "pool", "halt-pool", "admit", "settle"}
TASKS = {"add", "claim", "finish", "release", "verify", "review", "revalidate", "revoke"}
DDL = [workfiles.DDL, *budgets.DDL,
       """CREATE TABLE sessions(name TEXT, actor TEXT, categories TEXT, epoch INTEGER,
          opened TEXT DEFAULT CURRENT_TIMESTAMP, closed TEXT, PRIMARY KEY(name,actor))""",
       "CREATE UNIQUE INDEX active_session ON sessions(actor) WHERE closed IS NULL",
       """CREATE TABLE captures(id INTEGER PRIMARY KEY, name TEXT, actor TEXT,
          kind TEXT, action TEXT, ref TEXT, stamp TEXT DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(name,actor) REFERENCES sessions(name,actor))""",
       """CREATE TABLE lessons(name TEXT PRIMARY KEY, task INTEGER REFERENCES tasks(id),
          submission TEXT REFERENCES submissions(digest), proposer TEXT, title TEXT, steps TEXT,
          decision TEXT DEFAULT 'pending', reviewer TEXT, proof TEXT)"""]


def commands(cmd, label, content):
    workfiles.commands(cmd, label)
    budgets.commands(cmd, label)
    p = cmd.add_parser("files")
    p.add_argument("--task", type=int)
    p = cmd.add_parser("session-open")
    p.add_argument("name", type=label)
    p.add_argument("--include", choices=("tasks", "notes", "messages"), nargs="+", default=["tasks"])
    for op in ("session-close", "session-resume", "skill"):
        cmd.add_parser(op).add_argument("name", type=label)
    p = cmd.add_parser("distill")
    p.add_argument("name", type=label)
    p.add_argument("task", type=int)
    p.add_argument("--step", action="append", type=content)
    cmd.add_parser("lessons")
    p = cmd.add_parser("decide-lesson")
    p.add_argument("name", type=label)
    p.add_argument("decision", choices=("approve", "reject"))
    p.add_argument("--proof", required=True, type=content)
    cmd.add_parser("dashboard").add_argument("--html", action="store_true")


def installed(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pools'").fetchone()


def before(db, a):
    op = a.command
    if not installed(db):
        if op in WRITES or (op == "claim" and a.file):
            for sql in DDL:
                db.execute(sql)
        else:
            if op == "claim":
                require(not a.repo and not a.git, "Missing --file")
            if op == "finish":
                require(not a.repo and not a.fingerprint, "No file claim")
            if op == "issue":
                require(not a.ticket, "Unknown ticket")
            return
    budgets.gate(db, a)
    if op == "finish":
        workfiles.check(db, a)
    if op in ("start", "stop"):
        db.execute("UPDATE sessions SET closed=CURRENT_TIMESTAMP WHERE closed IS NULL")


def after(db, a, result):
    if not installed(db):
        return
    op = a.command
    if op == "claim":
        workfiles.acquire(db, a, result)
    elif isinstance(result, dict) and "claimed" in result and "claim" in result:
        db.execute("""UPDATE file_leases SET claim=? WHERE task=? AND claim IN
            (SELECT generation FROM transfers WHERE id=? AND state='accepted')""",
                   (result["claim"], result["claimed"], a.transfer))
    if op not in TASKS | {"note", "send", "ack"}:
        return
    s = db.execute("""SELECT name,categories FROM sessions WHERE actor=? AND closed IS NULL
                   AND epoch=(SELECT epoch FROM policy)""", (a.actor,)).fetchone()
    if not s:
        return
    if op in TASKS:
        kind, ref = "tasks", result["task"] if op == "add" else a.task
    elif op == "note":
        kind, ref = "notes", result["note"]
    else:
        kind, ref = "messages", [a.actor if op == "send" else a.sender, a.request]
    if kind in s["categories"].split():
        db.execute("INSERT INTO captures(name,actor,kind,action,ref) VALUES(?,?,?,?,?)",
                   (s["name"], a.actor, kind, op, json.dumps(ref)))


def resume(db, name, actor):
    s = db.execute("SELECT * FROM sessions WHERE name=? AND actor=?", (name, actor)).fetchone()
    require(s, "No session for this actor")
    rows = db.execute("""SELECT kind,action,ref,stamp FROM captures
        WHERE name=? AND actor=? ORDER BY id DESC LIMIT 101""", (name, actor)).fetchall()
    events = []
    for kind, action, raw, stamp in reversed(rows[:100]):
        ref = json.loads(raw)
        if kind == "tasks":
            value = dict(db.execute("""SELECT id,stage,owner,substr(title,1,180) title,submission,
                EXISTS(SELECT 1 FROM task_blocks WHERE task=t.id) blocked
                FROM tasks t WHERE id=?""", (ref,)).fetchone())
        elif kind == "notes":
            value = {"current_note": validity.latest(db, ref)}
        else:
            value = dict(db.execute("SELECT recipient,acknowledged FROM messages WHERE sender=? AND request=?",
                                    ref).fetchone())
        events.append(dict(kind=kind, action=action, ref=ref, stamp=stamp, current=value))
    return {"session": dict(s), "events": events, "truncated": len(rows) > 100, "untrusted": True}


def proposals(db):
    return [dict(r) for r in db.execute("""SELECT l.*,
        (l.submission=t.submission AND t.stage IN ('done','accepted') AND
         NOT EXISTS(SELECT 1 FROM task_blocks b WHERE b.task=t.id)) current
        FROM lessons l JOIN tasks t ON l.task=t.id ORDER BY l.rowid""")]


def learning(db, a):
    if a.command == "distill":
        t = db.execute("""SELECT * FROM tasks WHERE id=? AND stage IN ('done','accepted')
            AND submission IS NOT NULL AND NOT EXISTS
            (SELECT 1 FROM task_blocks WHERE task=tasks.id)""", (a.task,)).fetchone()
        require(t, "A current successful submission is required")
        steps = [f"Check prerequisite #{r[0]} against its current submission."
                 for r in db.execute("SELECT prerequisite FROM needs WHERE task=?", (a.task,))]
        steps += [f"Review current note #{r[0]}."
                  for r in db.execute("SELECT note FROM citations WHERE task=?", (a.task,))]
        steps += a.step or [t["title"]]
        steps.append("Verify independently against the prior evidence: " + t["evidence"])
        db.execute("""INSERT INTO lessons(name,task,submission,proposer,title,steps)
                   VALUES(?,?,?,?,?,?)""", (a.name, a.task, t["submission"], a.actor,
                                             t["title"], json.dumps(steps)))
    if a.command == "lessons":
        return {"untrusted": True, "lessons": proposals(db)}
    row = next((p for p in proposals(db) if p["name"] == a.name), None)
    require(row, "Unknown lesson")
    if a.command == "decide-lesson":
        owner = db.execute("SELECT owner FROM tasks WHERE id=?", (row["task"],)).fetchone()[0]
        require(row["decision"] == "pending" and a.actor not in (owner, row["proposer"])
                and (row["current"] or a.decision == "reject"), "Need independent current review")
        db.execute("UPDATE lessons SET decision=?,reviewer=?,proof=? WHERE name=?",
                   (a.decision, a.actor, a.proof, a.name))
        return {"lesson": a.name, "decision": a.decision}
    if a.command == "skill":
        require(row["decision"] == "approve" and row["current"], "No current approved skill")
    lines = [f"# {row['name']}", "", f"Source task #{row['task']} / {row['submission']}",
             "", "Local reference only. Check scope and obtain fresh authorization.", ""]
    lines += [f"{i}. {s}" for i, s in enumerate(json.loads(row["steps"]), 1)]
    return {"untrusted": True, "decision": row["decision"], "markdown": "\n".join(lines)}


def execute(db, a):
    op = a.command
    active = installed(db)
    if op == "dashboard":
        import dashboard
        return dashboard.render(db, a.html)
    if op == "files":
        if not active:
            return []
        return [dict(r) for r in db.execute("""SELECT l.task,l.names,l.start,l.final,
            t.claim IS l.claim active FROM file_leases l JOIN tasks t ON t.id=l.task
            WHERE (? IS NULL AND t.claim=l.claim) OR l.task=? ORDER BY l.rowid""", (a.task, a.task))]
    if op == "pools":
        return [budgets.status(db, name) for name, in db.execute("SELECT name FROM pools")] if active else []
    if op == "lessons" and not active:
        return {"lessons": [], "untrusted": True}
    require(active, "No matching state")
    if op == "file-check":
        return workfiles.check(db, a)
    if op in ("pool", "halt-pool", "admit", "settle"):
        return budgets.execute(db, a)
    if op.startswith("session-"):
        if op == "session-open":
            db.execute("""INSERT INTO sessions(name,actor,categories,epoch)
                       SELECT ?,?,?,epoch FROM policy""", (a.name, a.actor, " ".join(a.include)))
        elif op == "session-close":
            require(db.execute("""UPDATE sessions SET closed=CURRENT_TIMESTAMP
                WHERE name=? AND actor=? AND closed IS NULL""", (a.name, a.actor)).rowcount,
                    "Unknown active session")
        return resume(db, a.name, a.actor)
    return learning(db, a)


def verify(db):
    if not installed(db):
        return
    require(not db.execute("""SELECT 1 FROM ledger l LEFT JOIN ledger p ON l.parent=p.ticket
        WHERE (l.parent IS NOT NULL AND (p.pool!=l.pool OR p.depth+1!=l.depth))
           OR (l.parent IS NULL AND l.depth!=0)
           OR (l.closed IS NULL) != (l.used_tokens IS NULL)
           OR (l.closed IS NULL) != (l.used_micros IS NULL)
           OR l.tokens < l.used_tokens OR l.micros < l.used_micros LIMIT 1""").fetchone(),
        "Invalid budget ledger")
    require(not db.execute("""SELECT 1 FROM lessons l JOIN submissions s ON s.digest=l.submission
        WHERE l.task!=s.task OR (l.decision='approve' AND
        (l.reviewer IS NULL OR l.proposer=l.reviewer))""").fetchone(), "Invalid lesson")
