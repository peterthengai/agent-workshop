"""Bind claims, results and decisions to immutable evidence."""
import json
import re
import uuid

from evidence import fingerprint, require

SCHEMA = """
ALTER TABLE tasks ADD COLUMN steward TEXT;
ALTER TABLE tasks ADD COLUMN submission TEXT;
UPDATE tasks SET steward=owner;
ALTER TABLE events ADD COLUMN submission TEXT;
CREATE TABLE submissions(
 digest TEXT PRIMARY KEY, task INTEGER REFERENCES tasks(id), body TEXT NOT NULL,
 created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX result_history ON submissions(task);
CREATE TABLE consumed(
 task INTEGER REFERENCES tasks(id), prerequisite INTEGER REFERENCES tasks(id),
 digest TEXT REFERENCES submissions(digest), PRIMARY KEY(task,prerequisite));
CREATE TABLE citations(task INTEGER REFERENCES tasks(id), note INTEGER REFERENCES notes(id),
 PRIMARY KEY(task,note));
CREATE VIEW obsolete AS
 SELECT n.task FROM needs n JOIN tasks t ON t.id=n.task JOIN tasks p ON p.id=n.prerequisite
 LEFT JOIN consumed c ON c.task=n.task AND c.prerequisite=n.prerequisite
 WHERE (t.evidence IS NOT NULL OR t.claim IS NOT NULL) AND
       (c.digest IS NULL OR c.digest IS NOT p.submission)
 UNION SELECT c.task FROM citations c JOIN notes n ON n.supersedes=c.note;
CREATE VIEW cancelled AS
 WITH RECURSIVE closed(name) AS (
 SELECT name FROM goals WHERE mode='cancelled'
 UNION SELECT g.name FROM goals g JOIN closed c ON c.name=g.parent)
 SELECT id FROM tasks WHERE mode='cancelled' OR goal IN (SELECT name FROM closed);
DROP VIEW busy;
CREATE VIEW busy AS
 SELECT DISTINCT r.task FROM resources r JOIN resources s ON r.name=s.name AND r.task!=s.task
 JOIN tasks t ON t.id=s.task WHERE t.claim IS NOT NULL OR t.stage IN ('uncertain','submitted','verified')
 OR (t.held AND t.consequential);
DROP VIEW task_blocks;
CREATE VIEW task_blocks AS
 WITH RECURSIVE blocked(task,origin) AS (
   SELECT task,task FROM source_history WHERE latest AND superseded
   UNION SELECT task,task FROM obsolete
   UNION SELECT id,id FROM suspended
   UNION SELECT id,id FROM tasks WHERE held OR stage NOT IN ('open','done','accepted')
   UNION SELECT n.task,n.prerequisite FROM needs n JOIN tasks t ON t.id=n.prerequisite
         WHERE t.evidence IS NULL AND t.stage='open' AND NOT t.held
   UNION SELECT n.task,b.origin FROM needs n JOIN blocked b ON n.prerequisite=b.task
 )
 SELECT task,origin FROM blocked;
CREATE TABLE observations(
 id INTEGER PRIMARY KEY, packet TEXT REFERENCES packets(id), digest TEXT UNIQUE,
 receipt TEXT NOT NULL, actor TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX packet_observations ON observations(packet,id);
PRAGMA user_version=9;
"""


def commands(cmd, content):
    cmd.choices["finish"].add_argument("--note", action="append", type=int, default=[])
    for op in ("verify", "review"):
        cmd.choices[op].add_argument("--submission", required=True)
    p = cmd.add_parser("revalidate")
    p.add_argument("task", type=int)
    p.add_argument("--submission", required=True)
    p.add_argument("--basis", required=True)
    p.add_argument("--proof", type=content, required=True)


def control(db, task, actor):
    row = db.execute("""SELECT coalesce(g.owner,t.steward) FROM tasks t
                        LEFT JOIN goals g ON g.name=t.goal WHERE t.id=?""", (task,)).fetchone()
    require(row and row[0] == actor, "Only the goal owner or standalone task steward can control work")


def consume(db, task):
    db.execute("DELETE FROM consumed WHERE task=?", (task,))
    db.execute("""INSERT INTO consumed SELECT n.task,n.prerequisite,p.submission FROM needs n
                  JOIN tasks p ON p.id=n.prerequisite WHERE n.task=?""", (task,))


def latest(db, note):
    while True:
        row = db.execute("SELECT id FROM notes WHERE supersedes=?", (note,)).fetchone()
        if not row:
            return note
        note = row[0]


def cite(db, task, text, notes=(), legacy=False):
    links = set(notes)
    for n in re.findall(r"\bnote\s+#?([0-9]{1,18})\b", text, flags=re.I):
        if db.execute("SELECT 1 FROM notes WHERE id=?", (int(n),)).fetchone():
            links.add(int(n))
    if not legacy:
        prior = {latest(db, n) for n, in db.execute("SELECT note FROM citations WHERE task=?", (task,))}
        require(prior <= links, "Rework must cite current replacement notes")
        for n in links:
            require(db.execute("SELECT 1 FROM notes WHERE id=?", (n,)).fetchone()
                    and latest(db, n) == n, "Expected current note ID")
    db.execute("DELETE FROM citations WHERE task=?", (task,))
    db.executemany("INSERT INTO citations VALUES(?,?)", ((task, n) for n in sorted(links)))


def basis(db, task, current=False):
    prereqs = ("SELECT n.prerequisite,p.submission FROM needs n JOIN tasks p ON p.id=n.prerequisite"
               " WHERE n.task=? ORDER BY 1" if current else
               "SELECT prerequisite,digest FROM consumed WHERE task=? ORDER BY 1")
    notes = [n for n, in db.execute("SELECT note FROM citations WHERE task=? ORDER BY note", (task,))]
    if current:
        notes = sorted({latest(db, n) for n in notes})
    return {"prerequisites": list(map(tuple, db.execute(prereqs, (task,)))),
            "notes": notes, "documents": list(map(tuple, db.execute(
                "SELECT doc,name,sha FROM source_history WHERE latest AND task=? ORDER BY name", (task,)))),
            "goal": tuple(db.execute("SELECT goal,revision FROM tasks WHERE id=?", (task,)).fetchone())}


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def seal(db, task, reason, actor, proof="", expires=None):
    owner, text, claim = db.execute("SELECT owner,evidence,claim FROM tasks WHERE id=?", (task,)).fetchone()
    require(text and not claim, "Expected completed evidence")
    body = encode(dict(task=task, author=owner, evidence=text, actor=actor, reason=reason,
                       proof=proof, expires=expires, basis=basis(db, task), nonce=uuid.uuid4().hex))
    sha = fingerprint(body.encode())
    db.execute("INSERT INTO submissions(digest,task,body) VALUES(?,?,?)", (sha, task, body))
    db.execute("UPDATE tasks SET submission=? WHERE id=?", (sha, task))
    return sha


def history(db, task):
    items = [dict(digest=s, **json.loads(b)) for s, b in db.execute(
        "SELECT digest,body FROM submissions WHERE task=? ORDER BY rowid", (task,))]
    expected = basis(db, task, True)
    return {"submissions": items, "current_inputs": expected,
            "basis": fingerprint(encode(expected).encode()),
            "obsolete": bool(db.execute("SELECT 1 FROM obsolete WHERE task=?", (task,)).fetchone())}


def revalidate(db, a):
    row = db.execute("SELECT * FROM tasks WHERE id=?", (a.task,)).fetchone()
    require(row and row["submission"] == a.submission and row["owner"] != a.actor
            and not row["held"] and row["stage"] in ("done","accepted","submitted","verified"),
            "Expected an independent reviewer and exact completed submission")
    data = history(db, a.task)
    require(data["obsolete"] and data["basis"] == a.basis, "Inspect current inputs again")
    require(not db.execute("""SELECT 1 FROM task_blocks WHERE task=? AND origin!=?
              UNION SELECT 1 FROM suspended WHERE id=?
              UNION SELECT 1 FROM source_history WHERE task=? AND latest AND superseded""",
              (a.task,)*4).fetchone(), "Resolve scope, sources and prerequisites first")
    consume(db, a.task)
    cite(db, a.task, "", data["current_inputs"]["notes"])
    db.execute("UPDATE tasks SET stage='submitted',consequential=1 WHERE id=?", (a.task,))
    require(db.execute("SELECT ? IS NULL OR ?>date('now')", (a.expires, a.expires)).fetchone()[0],
            "Use a future exception expiry")
    db.execute("UPDATE tasks SET exception_until=? WHERE id=?", (a.expires, a.task))
    sha = seal(db, a.task, "exception", a.actor, a.proof, a.expires)
    db.execute("""INSERT INTO events(task,actor,action,proof,submission)
                  VALUES(?,?,'revalidate',?,?)""", (a.task, a.actor, a.proof, sha))
    return {"task": a.task, "submission": sha, "stage": "submitted"}


def invalidate(db, actor):
    import recovery
    for task, in db.execute("""SELECT id FROM tasks WHERE claim IS NOT NULL AND id IN
                    (SELECT task FROM task_blocks WHERE task!=origin)""").fetchall():
        recovery.interrupt(db, task, actor, "prerequisite changed")
    for task, in db.execute("""SELECT id FROM tasks WHERE NOT held AND id IN (SELECT id FROM cancelled)
                         AND stage IN ('submitted','verified','uncertain')""").fetchall():
        recovery.interrupt(db, task, actor, "cancelled scope")


def migrate(db, actor):
    db.executescript(SCHEMA)
    db.execute("UPDATE tasks SET steward=? WHERE steward IS NULL", (actor,))
    for task, text in db.execute("SELECT id,evidence FROM tasks WHERE evidence IS NOT NULL").fetchall():
        cite(db, task, text, legacy=True)
        seal(db, task, "legacy", actor)
    # Prior versions cannot prove which prerequisite revisions they consumed.
    db.execute("""UPDATE tasks SET stage='submitted' WHERE stage IN ('accepted','verified')""")
    for key, raw, who in db.execute("SELECT id,receipt,recorded_by FROM packets WHERE receipt IS NOT NULL"):
        db.execute("INSERT INTO observations(packet,digest,receipt,actor) VALUES(?,?,?,?)",
                   (key, fingerprint(raw.encode()), raw, who))


def verify(db):
    require(not db.execute("""SELECT 1 FROM tasks t LEFT JOIN submissions s ON s.digest=t.submission
        WHERE t.evidence IS NOT NULL AND s.task IS NOT t.id LIMIT 1""").fetchone(), "Missing submission")
    for sha, body in db.execute("SELECT digest,body FROM submissions UNION ALL SELECT digest,receipt FROM observations"):
        require(fingerprint(body.encode()) == sha, "Historical evidence mismatch")
