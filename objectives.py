"""Persistent objectives, scoped controls and transactional scheduling."""
import uuid
import validity

from evidence import require

SCHEMA = """
CREATE TABLE goals(
 name TEXT PRIMARY KEY, owner TEXT NOT NULL, revision INTEGER NOT NULL,
 parent TEXT REFERENCES goals(name), parent_rev INTEGER, mode TEXT DEFAULT 'active'
);
CREATE TABLE versions_goal(
 goal TEXT REFERENCES goals(name), revision INTEGER, body TEXT NOT NULL,
 source TEXT NOT NULL, actor TEXT NOT NULL, stamp TEXT DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(goal,revision)
);
CREATE TABLE requirements(
 id INTEGER PRIMARY KEY, goal TEXT, revision INTEGER, kind TEXT NOT NULL,
 body TEXT NOT NULL, source TEXT NOT NULL, actor TEXT NOT NULL,
 FOREIGN KEY(goal,revision) REFERENCES versions_goal(goal,revision)
);
ALTER TABLE tasks ADD COLUMN goal TEXT REFERENCES goals(name);
ALTER TABLE tasks ADD COLUMN revision INTEGER;
ALTER TABLE tasks ADD COLUMN mode TEXT NOT NULL DEFAULT 'active';
CREATE TABLE needs(task INTEGER REFERENCES tasks(id), prerequisite INTEGER REFERENCES tasks(id),
 PRIMARY KEY(task,prerequisite), CHECK(task!=prerequisite));
INSERT INTO needs SELECT id,dependency FROM tasks WHERE dependency IS NOT NULL;
CREATE INDEX next_tasks ON needs(prerequisite);
CREATE TABLE resources(task INTEGER REFERENCES tasks(id), name TEXT, PRIMARY KEY(task,name));
CREATE INDEX by_resource ON resources(name);
CREATE TABLE transfers(
 id TEXT PRIMARY KEY, kind TEXT, item TEXT, sender TEXT, recipient TEXT, generation TEXT,
 state TEXT DEFAULT 'offered', created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX one_offer ON transfers(kind,item) WHERE state='offered';
CREATE TABLE scope_log(id INTEGER PRIMARY KEY,kind TEXT,item TEXT,actor TEXT,action TEXT,
 proof TEXT,stamp TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE VIEW goal_state AS
 WITH RECURSIVE tree(name,blocked) AS (
   SELECT name,mode!='active' FROM goals WHERE parent IS NULL
   UNION ALL
   SELECT child.name,tree.blocked OR child.mode!='active' OR child.parent_rev!=p.revision
    FROM tree JOIN goals p ON p.name=tree.name JOIN goals child ON child.parent=p.name
 )
 SELECT g.*,v.body,v.source,tree.blocked FROM tree JOIN goals g USING(name)
 JOIN versions_goal v ON v.goal=g.name AND v.revision=g.revision;
CREATE VIEW suspended AS
 SELECT t.id FROM tasks t LEFT JOIN goal_state g ON t.goal=g.name
 WHERE t.mode!='active' OR (t.goal IS NOT NULL AND
 (g.blocked OR t.revision IS NOT g.revision OR g.name IS NULL));
CREATE VIEW busy AS
 SELECT DISTINCT r.task FROM resources r JOIN resources s ON r.name=s.name AND r.task!=s.task
 JOIN tasks t ON t.id=s.task WHERE t.claim IS NOT NULL OR t.stage IN ('uncertain','submitted')
 OR (t.held AND t.consequential);
DROP VIEW task_blocks;
CREATE VIEW task_blocks AS
 WITH RECURSIVE blocked(task,origin) AS (
   SELECT task,task FROM source_history WHERE latest AND superseded
   UNION SELECT id,id FROM suspended
   UNION SELECT id,id FROM tasks WHERE held OR stage NOT IN ('open','done','accepted')
   UNION SELECT n.task,n.prerequisite FROM needs n JOIN tasks t ON t.id=n.prerequisite
         WHERE t.evidence IS NULL AND t.stage='open' AND NOT t.held
   UNION SELECT n.task,b.origin FROM needs n JOIN blocked b ON n.prerequisite=b.task
 )
 SELECT task,origin FROM blocked;
PRAGMA user_version=6;
"""
KINDS = ("instruction", "policy", "dependency", "preference", "suggestion")
READS = {"goals", "objective", "offers"}
WRITES = {"goal", "revise", "associate", "requirement", "depend", "scope", "offer", "accept"}


def commands(cmd, label, content):
    add = cmd.choices["add"]
    add.add_argument("--goal", nargs=2, metavar=("NAME", "REV"))
    add.add_argument("--resource", action="append", default=[], type=label)
    cmd.add_parser("goals")
    cmd.add_parser("offers")
    for name in ("goal", "revise", "objective", "associate", "requirement"):
        p = cmd.add_parser(name)
        if name == "associate":
            p.add_argument("task", type=int)
        p.add_argument("goal", type=label)
        if name not in ("goal", "objective"):
            p.add_argument("revision", type=int)
        if name == "goal":
            p.add_argument("--parent", type=label)
        if name == "requirement":
            p.add_argument("kind", choices=KINDS)
        if name in ("goal", "revise", "requirement"):
            p.add_argument("body", type=content)
            p.add_argument("--source", type=content, required=True)
    p = cmd.add_parser("depend")
    p.add_argument("task", type=int)
    p.add_argument("prerequisite", type=int)
    for name in ("scope", "offer"):
        p = cmd.add_parser(name)
        p.add_argument("kind", choices=("goal", "task"))
        p.add_argument("item", type=label)
        if name == "scope":
            p.add_argument("action", choices=("pause", "resume", "cancel"))
            p.add_argument("--proof", type=content, required=True)
        else:
            p.add_argument("recipient", type=label)
            p.add_argument("--claim", type=label)
    cmd.add_parser("accept").add_argument("transfer", type=label)


def rows(db, sql, *args):
    return [dict(r) for r in db.execute(sql, args)]


def verify(db):
    require(not db.execute("""SELECT 1 FROM goals WHERE name NOT IN (SELECT name FROM goal_state)
        UNION ALL SELECT 1 FROM tasks t WHERE t.goal IS NOT NULL AND NOT EXISTS
        (SELECT 1 FROM versions_goal WHERE goal=t.goal AND revision=t.revision)
        LIMIT 1""").fetchone(), "Invalid objective history")
    require(not db.execute("""WITH RECURSIVE paths(a,b) AS (
        SELECT task,prerequisite FROM needs UNION
        SELECT p.a,n.prerequisite FROM paths p JOIN needs n ON n.task=p.b)
        SELECT 1 FROM paths WHERE a=b LIMIT 1""").fetchone(), "Dependency cycle")
    require(not db.execute("""SELECT 1 FROM resources r JOIN tasks t ON t.id=r.task
        WHERE t.claim IS NOT NULL GROUP BY r.name HAVING count(*)>1""").fetchone(),
            "Conflicting resource owners")


def current(db, name, revision=None):
    g = db.execute("SELECT * FROM goal_state WHERE name=?", (name,)).fetchone()
    require(g and (revision is None or g["revision"] == int(revision)), "Unknown or stale objective")
    return g


def add_task(db, a):
    deps = list(dict.fromkeys(a.after))
    goal, revision = a.goal or (None, None)
    if goal:
        require(not current(db, goal, revision)["blocked"], "Inactive objective")
    cur = db.execute("""INSERT INTO tasks(title,dependency,consequential,goal,revision)
                        VALUES(?,?,?,?,?)""",
                     (a.title, deps[0] if deps else None, int(a.consequential), goal, revision))
    task = cur.lastrowid
    db.execute("UPDATE tasks SET steward=? WHERE id=?", (a.actor, task))
    if goal:
        db.execute("""INSERT INTO scope_log(kind,item,actor,action,proof)
                      VALUES('task',?,?,'associate',?)""", (str(task), a.actor, f"{goal}/{revision}"))
    db.executemany("INSERT INTO needs VALUES(?,?)", ((task, d) for d in deps))
    db.executemany("INSERT INTO resources VALUES(?,?)", ((task, r) for r in set(a.resource)))
    return {"task": task}


def available(db, task):
    require(not db.execute("SELECT 1 FROM suspended WHERE id=?", (task,)).fetchone(),
            "Task suspended or objective changed")
    require(not db.execute("SELECT 1 FROM task_blocks WHERE task=? AND origin!=?",
                           (task, task)).fetchone(), "Prerequisite blocked")
    require(not db.execute("SELECT 1 FROM busy WHERE task=?", (task,)).fetchone(),
            "Shared resource busy")


def invalidate(db, actor, reason):
    import recovery
    for task, in db.execute("""SELECT id FROM tasks WHERE claim IS NOT NULL AND id IN
            (SELECT task FROM task_blocks WHERE origin IN (SELECT id FROM suspended))""").fetchall():
        recovery.interrupt(db, task, actor, reason)
    db.execute("""UPDATE transfers SET state='expired' WHERE state='offered' AND
        ((kind='goal' AND item IN (SELECT name FROM goal_state WHERE blocked))
         OR (kind='task' AND NOT EXISTS (SELECT 1 FROM tasks WHERE claim=generation)))""")


def transfer(db, a):
    import lifecycle
    require(not db.execute("SELECT paused FROM policy").fetchone()[0], "Workspace paused")
    if a.command == "accept":
        r = db.execute("""SELECT * FROM transfers WHERE id=? AND state='offered'
                          AND recipient=?""", (a.transfer, a.actor)).fetchone()
        require(r, "No current offer to this actor")
        kind, item, owner = r["kind"], r["item"], r["sender"]
    else:
        kind, item, owner = a.kind, a.item, a.actor
        require(owner != a.recipient, "Choose another actor")
    if kind == "goal":
        g = current(db, item)
        require(not g["blocked"] and g["owner"] == owner, "Inactive goal or wrong owner")
        generation = str(g["revision"])
    else:
        item = str(int(item))
        available(db, int(item))
        t = db.execute("SELECT * FROM tasks WHERE id=?", (item,)).fetchone()
        require(t and t["owner"] == owner and t["claim"], "Missing active claim")
        generation = t["claim"]
        if a.command == "offer":
            require(generation == a.claim, "Expected current claim ID")
    if a.command == "offer":
        key = uuid.uuid4().hex
        db.execute("""UPDATE transfers SET state='expired' WHERE kind=? AND item=?
                      AND state='offered'""", (kind, item))
        db.execute("""INSERT INTO transfers(id,kind,item,sender,recipient,generation)
                      VALUES(?,?,?,?,?,?)""", (key, kind, item, owner, a.recipient, generation))
        return {"offer": key}
    require(generation == r["generation"], "Stale transfer")
    db.execute("UPDATE transfers SET state='accepted' WHERE id=?", (a.transfer,))
    if kind == "goal":
        db.execute("UPDATE goals SET owner=? WHERE name=?", (a.actor, item))
        return {"goal": item, "owner": a.actor}
    token = uuid.uuid4().hex
    db.execute("UPDATE tasks SET owner=?,claim=? WHERE id=?", (a.actor, token, item))
    lifecycle.event(db, int(item), a.actor, "claim", "transfer " + a.transfer, token)
    return {"claimed": int(item), "owner": a.actor, "claim": token}


def execute(db, a):
    op = a.command
    if op == "goals":
        return rows(db, "SELECT * FROM goal_state ORDER BY name")
    if op == "offers":
        return rows(db, "SELECT * FROM transfers WHERE sender=? OR recipient=? ORDER BY rowid",
                    a.actor, a.actor)
    if op in ("offer", "accept"):
        return transfer(db, a)
    if op == "scope":
        mode = {"pause": "paused", "resume": "active", "cancel": "cancelled"}[a.action]
        if a.kind == "goal":
            require(current(db, a.item)["owner"] == a.actor, "Only the goal owner changes scope")
            sql = "UPDATE goals SET mode=? WHERE name=? AND mode!='cancelled'"
        else:
            validity.control(db, a.item, a.actor)
            sql = "UPDATE tasks SET mode=? WHERE id=? AND mode!='cancelled'"
        require(db.execute(sql, (mode, a.item)).rowcount, "Unknown or cancelled scope")
        db.execute("INSERT INTO scope_log(kind,item,actor,action,proof) VALUES(?,?,?,?,?)",
                   (a.kind, a.item, a.actor, a.action, a.proof))
        invalidate(db, a.actor, a.action)
        return {"mode": mode}
    if op == "depend":
        validity.control(db, a.task, a.actor)
        require(db.execute("""SELECT 1 FROM tasks WHERE id=? AND stage='open' AND NOT held
                              AND claim IS NULL""", (a.task,)).fetchone(), "Expected unclaimed task")
        require(a.task != a.prerequisite, "Self dependency")
        db.execute("INSERT INTO needs VALUES(?,?)", (a.task, a.prerequisite))
        verify(db)
        return {"task": a.task, "needs": a.prerequisite}
    if op == "goal":
        rev = current(db, a.parent)["revision"] if a.parent else None
        db.execute("INSERT INTO goals(name,owner,revision,parent,parent_rev) VALUES(?,?,1,?,?)",
                   (a.goal, a.actor, a.parent, rev))
        revision = 1
    else:
        g = current(db, a.goal, getattr(a, "revision", None))
        if op == "objective":
            return {**dict(g), "versions": rows(db, "SELECT * FROM versions_goal WHERE goal=? ORDER BY revision", a.goal),
                    "requirements": rows(db, "SELECT * FROM guidance WHERE goal=? ORDER BY id", a.goal),
                    "tasks": rows(db, "SELECT id,revision,mode FROM tasks WHERE goal=?", a.goal),
                    "controls": rows(db, "SELECT * FROM scope_log WHERE kind='goal' AND item=?", a.goal)}
        require(g["mode"] != "cancelled" and g["owner"] == a.actor, "Expected current goal owner")
        if op == "requirement":
            cur = db.execute("""INSERT INTO requirements(goal,revision,kind,body,source,actor,topic,expires)
                                VALUES(?,?,?,?,?,?,?,?)""",
                             (a.goal, a.revision, a.kind, a.body, a.source, a.actor, a.topic, a.expires))
            return {"requirement": cur.lastrowid}
        if op == "associate":
            validity.control(db, a.task, a.actor)
            require(not g["blocked"], "Inactive objective")
            cur = db.execute("""UPDATE tasks SET goal=?,revision=?,
                 consequential=CASE WHEN evidence IS NOT NULL THEN 1 ELSE consequential END,
                 stage=CASE WHEN stage IN ('accepted','done','verified') THEN 'submitted' ELSE stage END
                 WHERE id=? AND (goal IS NULL OR (goal=? AND revision!=?))
                 AND claim IS NULL AND NOT held AND mode!='cancelled'""",
                             (a.goal, a.revision, a.task, a.goal, a.revision))
            require(cur.rowcount, "Need an unclaimed task and a new compatible revision")
            db.execute("""INSERT INTO scope_log(kind,item,actor,action,proof)
                          VALUES('task',?,?,'associate',?)""", (str(a.task), a.actor, f"{a.goal}/{a.revision}"))
            if db.execute("SELECT evidence FROM tasks WHERE id=?", (a.task,)).fetchone()[0]:
                validity.seal(db, a.task, "objective revision", a.actor)
            return {"task": a.task, "revision": a.revision}
        revision = a.revision + 1
        rev = current(db, g["parent"])["revision"] if g["parent"] else None
        db.execute("UPDATE goals SET revision=?,parent_rev=? WHERE name=?", (revision, rev, a.goal))
        db.execute("UPDATE transfers SET state='expired' WHERE kind='goal' AND item=? AND state='offered'",
                   (a.goal,))
    db.execute("INSERT INTO versions_goal(goal,revision,body,source,actor) VALUES(?,?,?,?,?)",
               (a.goal, revision, a.body, a.source, a.actor))
    if op == "revise":
        invalidate(db, a.actor, op)
    return {"goal": a.goal, "revision": revision}
