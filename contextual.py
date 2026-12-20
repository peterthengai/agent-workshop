"""Snapshot-consistent startup, knowledge changes and reviewed learning."""
import json
from itertools import islice
import sqlite3

import evidence
from evidence import require
from objectives import rows

SCHEMA = """
CREATE TABLE insights(
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, body TEXT NOT NULL,
 doc INTEGER NOT NULL REFERENCES documents(id), actor TEXT NOT NULL,
 previous INTEGER UNIQUE REFERENCES insights(id), proof TEXT,
 created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE lesson_reviews(
 insight INTEGER PRIMARY KEY REFERENCES insights(id), actor TEXT NOT NULL,
 outcome TEXT NOT NULL, proof TEXT NOT NULL, reviewed TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE VIEW knowledge AS
 SELECT i.*,d.name,d.sha,c.sha AS current_sha,d.id!=c.id AS stale,
        r.outcome,r.actor AS reviewer,r.proof AS review_proof,r.reviewed,
        next.id AS replaced_by
 FROM insights i JOIN documents d ON d.id=i.doc JOIN current_docs c ON c.name=d.name
 LEFT JOIN lesson_reviews r ON r.insight=i.id LEFT JOIN insights next ON next.previous=i.id;
CREATE TABLE changes(
 seq INTEGER PRIMARY KEY, cursor TEXT UNIQUE DEFAULT (lower(hex(randomblob(16)))),
 kind TEXT NOT NULL, item TEXT NOT NULL
);
INSERT INTO changes(kind,item) SELECT 'document',name FROM current_docs;
INSERT INTO changes(kind,item) SELECT 'note',id FROM notes n
 WHERE NOT EXISTS(SELECT 1 FROM notes next WHERE next.supersedes=n.id);
INSERT INTO changes(kind,item) SELECT 'requirement',id FROM requirements;
CREATE TRIGGER doc_delta AFTER INSERT ON documents BEGIN
 INSERT INTO changes(kind,item) VALUES('document',new.name);
 INSERT INTO changes(kind,item) SELECT 'insight',id FROM knowledge
 WHERE name=new.name AND replaced_by IS NULL;
END;
CREATE TRIGGER note_delta AFTER INSERT ON notes BEGIN
 INSERT INTO changes(kind,item) SELECT 'note',new.supersedes WHERE new.supersedes IS NOT NULL;
 INSERT INTO changes(kind,item) VALUES('note',new.id);
END;
CREATE TRIGGER insight_delta AFTER INSERT ON insights BEGIN
 INSERT INTO changes(kind,item) SELECT 'insight',new.previous WHERE new.previous IS NOT NULL;
 INSERT INTO changes(kind,item) VALUES('insight',new.id);
END;
CREATE TRIGGER review_delta AFTER INSERT ON lesson_reviews BEGIN
 INSERT INTO changes(kind,item) VALUES('insight',new.insight);
END;
CREATE TRIGGER requirement_delta AFTER INSERT ON requirements BEGIN
 INSERT INTO changes(kind,item) VALUES('requirement',new.id);
END;
PRAGMA user_version=7;
"""
READS = {"startup", "changes", "insights", "detail"}
WRITES = {"insight", "reconsider", "promote"}
DETAIL = {
    "document": "SELECT id,name,kind,author,sha,created FROM current_docs WHERE name=?",
    "insight": "SELECT * FROM scoped WHERE id=?",
    "note": """SELECT n.*,next.id AS replaced_by FROM notes n
               LEFT JOIN notes next ON next.supersedes=n.id WHERE n.id=?""",
    "requirement": "SELECT * FROM guidance WHERE id=?",
    "passage": """SELECT p.*,d.name,d.sha FROM passages p
                  JOIN documents d ON p.doc=d.id WHERE p.id=?""",
}


# Only the requested workflow enters the briefing. These are navigation
# hints for an existing CLI, never an allowlist or executable instructions.
FOCUS = {
    "read": (("find", "recall", "detail", "catalog"),
             "Find searches notes. Recall searches imports. Verify the current source and exact citation."),
    "task": (("show", "explain", "objective", "claim", "file-check", "finish", "release"),
             "Check goal revision, requirements, controls and resources. Accept transfers first. "
             "Use stable --key on creation and --consequential when needed. Use only this attempt's "
             "--claim ID. Supply --evidence and --document NAME SHA256 for each import. "
             "Use finish --uncertain and stop if execution is unclear."),
    "handoff": (("resume", "deliveries", "sent", "ack", "reply", "confirm"),
                "Check prior delivery first. Acknowledgment records receipt only. Reply with --proof. "
                "Confirm the exact request and completed turn in the authorized thread."),
    "provider": (("providers", "packet", "job", "check-result"),
                 "Inspect packet history and match job ID, scope, current sources and actual result. "
                 "Reservations do not authorize calls. Check independent evidence."),
    "review": (("show", "explain", "verify", "review", "holds", "check-answer"),
               "Inspect blocked_by origins. Require independent verification and separate explicit "
               "approval tied to the inspected --submission digest. Escalate unresolved holds."),
    "recovery": (("doctor", "guides", "recovery-status", "holds", "lineage", "points"),
                 "Preserve originals. Verify backups and restore separately. Review guide conflicts, "
                 "holds and uncertain effects with the operator before restart."),
}


def commands(cmd, label, content):
    p = cmd.add_parser("startup", help="Bounded inert briefing in one read transaction")
    budget = p.add_mutually_exclusive_group()
    budget.add_argument("--budget", type=int, default=4096)
    budget.add_argument("--full", action="store_true")
    p.add_argument("--query", type=content)
    p.add_argument("--focus", choices=tuple(FOCUS),
                   help="Include current resource usage and one workflow in the same snapshot")
    p = cmd.add_parser("changes", help="Incremental knowledge feed")
    p.add_argument("--after", type=label)
    p.add_argument("--limit", type=int, default=50)
    p = cmd.add_parser("detail")
    p.add_argument("kind", choices=tuple(DETAIL))
    p.add_argument("item", type=label)
    cmd.add_parser("insights").add_argument("--history", action="store_true")
    for name in ("insight", "reconsider", "promote"):
        p = cmd.add_parser(name)
        if name == "insight":
            p.add_argument("kind", choices=("assumption", "decision", "lesson"))
        else:
            p.add_argument("id", type=int)
            p.add_argument("--proof", type=content, required=True)
        if name == "promote":
            p.add_argument("--outcome", choices=("approve", "reject"), required=True)
        else:
            p.add_argument("body", type=content)
            p.add_argument("--document", nargs=2, required=True, metavar=("NAME", "SHA256"))


def detail(db, kind, item, complete=True):
    found = rows(db, DETAIL[kind], item)
    require(found, "Missing evidence")
    row = found[0]
    if complete and kind == "document":
        row["passages"] = rows(db, "SELECT * FROM passages WHERE doc=? ORDER BY line", row["id"])
    if complete and kind == "insight":
        row["passages"] = rows(db, "SELECT * FROM passages WHERE doc=? ORDER BY line", row["doc"])
    return row


def preview(db, kind, item):
    record = detail(db, kind, item, False)
    if len(encode(record)) > 2048:
        return {"truncated": True, "detail": [kind, item]}
    return record


def changes(db, a):
    require(1 <= a.limit <= 500, "Use a page of 1 to 500 changes")
    seq = 0
    if a.after:
        found = db.execute("SELECT seq FROM changes WHERE cursor=?", (a.after,)).fetchone()
        require(found, "Unknown cursor. Rebuild from the beginning")
        seq = found[0]
    page = rows(db, "SELECT * FROM changes WHERE seq>? ORDER BY seq LIMIT ?", seq, a.limit+1)
    more = len(page) > a.limit
    page = page[:a.limit]
    unique = dict.fromkeys((r["kind"], r["item"]) for r in page)
    return {"cursor": page[-1]["cursor"] if page else a.after, "more": more,
            "items": [{"kind": k, "item": i, "record": preview(db, k, i)} for k, i in unique]}


def encode(result):
    return json.dumps(result, ensure_ascii=True, separators=(",", ":"))


def required(db, actor):
    yield {"policy": dict(db.execute("SELECT * FROM policy").fetchone())}
    for kind, sql, args in (
        ("guide_review", "SELECT name FROM guide_archive WHERE chosen IS NULL", ()),
        ("requirement", """SELECT * FROM guidance WHERE
            (kind IN ('instruction','policy','dependency') OR applicability IN ('expired','conflict'))
            ORDER BY id""", ()),
        ("obsolete", "SELECT DISTINCT task FROM obsolete ORDER BY task", ()),
        ("goal", "SELECT name,revision,mode FROM goal_state WHERE blocked ORDER BY name", ()),
        ("hold", "SELECT id,kind,item FROM holds WHERE resolution IS NULL ORDER BY rowid", ()),
        ("task", """SELECT id,title,stage,mode,held,owner FROM tasks WHERE mode!='active'
            OR stage NOT IN ('done','open','accepted') OR claim IS NOT NULL
            ORDER BY id""", ()),
        ("source", """SELECT task,name,sha,current_sha FROM source_history
            WHERE latest AND superseded ORDER BY task,name""", ()),
        ("request", """SELECT sender,request,route FROM deliveries WHERE finished IS NULL
            AND disposition IS NULL ORDER BY rowid""", ()),
        ("ticket", "SELECT ticket,actor FROM reservations WHERE closed IS NULL ORDER BY ticket", ()),
        ("job", "SELECT id,agent,status FROM jobs WHERE status='queued' ORDER BY rowid", ()),
        ("provider", """SELECT id,provider,state,stale,interrupted FROM packet_status
            WHERE state NOT IN ('verified','rejected','withdrawn') OR stale ORDER BY id""", ()),
        ("offer", """SELECT id,kind,item,recipient FROM transfers
            WHERE state='offered' ORDER BY rowid""", ()),
        ("unread", """SELECT sender,request FROM messages m WHERE recipient=? AND acknowledged IS NULL
            AND NOT EXISTS (SELECT 1 FROM deliveries d WHERE d.sender=m.sender AND d.request=m.request
                            AND disposition IS NOT NULL) ORDER BY rowid""", (actor,)),
        ("reconsider", """SELECT id,kind,name,sha,current_sha,applicability FROM scoped WHERE replaced_by IS NULL
            AND (applicability IN ('inactive','expired') OR stale OR (kind='lesson' AND outcome IS NULL)) ORDER BY id""", ()),
    ):
        for row in db.execute(sql, args):
            yield {kind: dict(row)}
    waiting = db.execute("""SELECT count(*) FROM tasks t WHERE stage='open' AND claim IS NULL
        AND EXISTS(SELECT 1 FROM needs n JOIN tasks p ON n.prerequisite=p.id
                   WHERE n.task=t.id AND p.stage NOT IN ('done','accepted'))""").fetchone()[0]
    if waiting:
        yield {"waiting_on_prerequisites": waiting}
    for pin in evidence.context(db):
        if pin["stale"]:
            yield {"stale_pin": pin["name"]}


def relevant(db, query, full=False):
    """Only current content. Group exact text matches and bound the ordinary read."""
    terms = evidence.search_terms(query) if query else []
    def match(text):
        return all(w.casefold() in text.casefold() for w in terms)

    grouped = {}
    limit = -1 if full else 1025
    scanned = 0
    truncated = {}

    def candidates(rows):
        nonlocal scanned
        for row in rows:
            scanned += 1
            if not full and scanned > 1024:
                break
            yield row

    def include(body, locator):
        refs = grouped.setdefault(body, [])
        if full or len(refs) < 3:
            refs.append(locator)
        else:
            truncated[body] = truncated.get(body, 0) + 1

    for r in candidates(db.execute("""SELECT id,kind,body FROM scoped WHERE applicability IN ('room','current') AND NOT stale
            AND replaced_by IS NULL AND (kind!='lesson' OR outcome='approve') ORDER BY id DESC""")):
        if match(r["body"]):
            include(r["body"], [r["kind"], r["id"]])
    for r in candidates(db.execute("SELECT name,revision,body FROM goal_state WHERE NOT blocked ORDER BY name")):
        if match(r["body"]):
            include(r["body"], ["goal", r["name"], r["revision"]])
    for r in candidates(db.execute("""SELECT r.id,r.kind,r.body FROM guidance r JOIN goal_state g
            ON g.name=r.goal AND g.revision=r.revision WHERE NOT g.blocked
            AND r.applicability='current' AND r.kind IN ('preference','suggestion') ORDER BY r.id""")):
        if match(r["body"]):
            include(r["body"], [r["kind"], r["id"]])
    if terms:
        for r in candidates(evidence.search(db, query, limit=limit)):
            include(r["body"], ["passage", r["passage"], r["kind"]])
        fts = " AND ".join('"' + w + '"' for w in terms)
        for r in candidates(db.execute("""SELECT n.id,n.body FROM lookup JOIN notes n ON n.id=lookup.rowid
                WHERE lookup MATCH ? AND NOT EXISTS(SELECT 1 FROM notes x WHERE x.supersedes=n.id)
                ORDER BY rank,n.id DESC""", (fts,))):
            include(r["body"], ["note", r["id"]])
    else:
        for p in candidates(evidence.context(db)):
            if not p["stale"]:
                include(p["excerpt"], ["passage", p["passage"], p["purpose"]])
    for r in candidates(db.execute("""SELECT id,title FROM tasks WHERE stage='open' AND claim IS NULL
            AND id NOT IN (SELECT task FROM task_blocks) ORDER BY id""")):
        if match(r["title"]):
            include(r["title"], ["task", r["id"]])
    return [dict(body=k, refs=refs, **({"more_refs": truncated[k]} if k in truncated else {}))
            for k, refs in grouped.items()], scanned > 1024 and not full


def startup(db, a, state=None):
    require(a.budget >= 128, "Budget must allow 128 units for the overflow report")

    def records():
        yield from required(db, a.actor)
        focus = getattr(a, "focus", None)
        if focus:
            commands, checks = FOCUS[focus]
            status = state(db)
            if status["paused"]:
                commands = ()
                checks = "Paused. Stop and refer recovery to the operator."
            usage = {k: status[k] for k in ("occupied", "tokens_reserved", "micros_reserved")}
            yield {"workflow": {"focus": focus, "commands": list(commands), "checks": checks,
                                "authorized": False, "usage": usage}}

    if a.full:
        return assemble(a, list(records()), *relevant(db, a.query, True))
    # Cap SQLite VM work as well as returned bytes. Never hide a failed read.
    ticks = iter(range(2000))
    db.set_progress_handler(lambda: next(ticks, None) is None, 10000)
    try:
        mandatory = list(islice(records(), 513))
        if len(mandatory) > 512:
            return assemble(a, mandatory, [], True)
        return assemble(a, mandatory, *relevant(db, a.query))
    except sqlite3.OperationalError as err:
        if str(err) != "interrupted":
            raise
        return {"untrusted": True, "overflow": True, "missing": 1, "omitted": 0,
                "required": [], "selected": [], "capped": True}
    finally:
        db.set_progress_handler(None, 0)


def assemble(a, mandatory, optional, capped):
    result = {"untrusted": True, "overflow": False, "missing": len(mandatory),
              "omitted": len(optional), "required": [], "selected": []}
    # Compact ASCII JSON bytes give a conservative token estimate. Reserve two
    # bytes for the newline. Metadata only shrinks as counts decrease.
    if capped:
        result["capped"] = True
        if len(mandatory) > 512:
            mandatory = mandatory[:512]
    remaining = a.budget - len(encode(result)) - 2
    for key, count, data in (("required", "missing", mandatory), ("selected", "omitted", optional)):
        if key == "selected" and result["missing"]:
            break
        for item in data:
            # Workflow is last. A large earlier restriction might not fit
            # even though the command list would. Fail closed in that case.
            if key == "required" and "workflow" in item and result["missing"] != 1:
                continue
            cost = len(encode(item)) + bool(result[key])
            if a.full or cost <= remaining:
                remaining -= cost
                result[key].append(item)
                result[count] -= 1
    result["overflow"] = bool(capped or result["missing"] or result["omitted"])
    return result


def execute(db, a, state=None):
    if a.command == "startup":
        return startup(db, a, state)
    if a.command == "changes":
        return changes(db, a)
    if a.command == "detail":
        return detail(db, a.kind, a.item)
    if a.command == "insights":
        return rows(db, "SELECT * FROM scoped WHERE ? OR replaced_by IS NULL ORDER BY id", a.history)
    if a.command != "insight":
        old = detail(db, "insight", a.id, False)
        require(not old["replaced_by"], "Reconsider the latest version")
        if a.command == "promote":
            require(old["kind"] == "lesson" and not old["stale"] and not old["outcome"]
                    and old["applicability"] in ("current", "room")
                    and old["actor"] != a.actor, "Need an independent review of a current pending lesson")
            db.execute("INSERT INTO lesson_reviews(insight,actor,outcome,proof) VALUES(?,?,?,?)",
                       (a.id, a.actor, a.outcome, a.proof))
            return {"lesson": a.id, "outcome": a.outcome}
    doc = evidence.current_version(db, *a.document)
    kind = a.kind if a.command == "insight" else old["kind"]
    scope, rev, expires = None, None, a.expires
    if a.command == "reconsider":
        scope, rev = old["scope_goal"], old["scope_rev"]
        expires = expires or old["expires"]
    if a.scope:
        scope, rev = a.scope[0], int(a.scope[1])
    if scope is not None:
        require(db.execute("SELECT 1 FROM goal_state WHERE name=? AND revision=? AND NOT blocked",
                           (scope, rev)).fetchone(), "Expected current active goal")
    cur = db.execute("""INSERT INTO insights(kind,body,doc,actor,previous,proof,scope_goal,scope_rev,expires)
                        VALUES(?,?,?,?,?,?,?,?,?)""", (kind, a.body, doc, a.actor, getattr(a, "id", None),
                                                 getattr(a, "proof", None), scope, rev, expires))
    return {"insight": cur.lastrowid}
