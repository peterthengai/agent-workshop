"""Transactional creation receipts, claim generations and explicit decisions."""
import json
import uuid

import evidence
import objectives
import validity
from evidence import require

SCHEMA = """
CREATE TABLE requests(
 actor TEXT NOT NULL, key TEXT NOT NULL, fingerprint TEXT NOT NULL, result TEXT NOT NULL,
 PRIMARY KEY(actor,key)
);
ALTER TABLE tasks ADD COLUMN consequential INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN stage TEXT NOT NULL DEFAULT 'open';
ALTER TABLE tasks ADD COLUMN claim TEXT;
ALTER TABLE tasks ADD COLUMN held INTEGER NOT NULL DEFAULT 0;
CREATE TABLE events(
 id INTEGER PRIMARY KEY, task INTEGER NOT NULL REFERENCES tasks(id),
 actor TEXT NOT NULL, action TEXT NOT NULL, proof TEXT NOT NULL, claim TEXT,
 created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX by_task ON events(task,action,actor);
UPDATE tasks SET stage='done' WHERE evidence IS NOT NULL;
INSERT INTO events(task,actor,action,proof,created)
 SELECT id,owner,'legacy',evidence,completed FROM tasks WHERE evidence IS NOT NULL;
-- Old review text carries no machine-readable disposition.
UPDATE tasks SET stage='submitted',consequential=1
 WHERE id IN (SELECT task FROM task_sources WHERE proof IS NOT NULL);
DROP VIEW task_blocks;
CREATE VIEW task_blocks AS
 WITH RECURSIVE blocked(task,origin) AS (
   SELECT task,task FROM source_history WHERE latest AND superseded
   UNION
   SELECT id,id FROM tasks WHERE held OR stage NOT IN ('open','done','accepted')
   UNION
   SELECT t.id,b.origin FROM tasks t JOIN blocked b ON t.dependency=b.task
 )
 SELECT task,origin FROM blocked;
"""

KEYED = {"insight", "goal", "requirement", "add", "note", "register", "reserve", "queue", "trial", "every", "ingest", "pin"}
ACTIONS = {"claim", "finish", "release", "revoke", "verify", "review"}


class CommittedError(ValueError):
    def __init__(self, result, key, cause):
        self.result = result
        self.key = key
        super().__init__("Write committed but snapshot failed. Inspect state before retrying: "
                         + str(cause))


def create(db, a, execute):
    # Fingerprint parsed values, including the exact bytes the importer will use.
    payload = vars(a).copy()
    for field in ("topic", "expires", "scope"):
        if payload.get(field) is None:
            payload.pop(field, None)
    if a.command == "ingest":
        a.raw = evidence.read(a.path)
        payload["sha"] = evidence.fingerprint(a.raw)
    if a.command == "add" and not a.goal and not a.resource and len(a.after) <= 1:
        # Preserve v5 fingerprints for unchanged single-prerequisite calls.
        del payload["goal"], payload["resource"]
        payload["after"] = a.after[0] if a.after else None
    digest = evidence.fingerprint(json.dumps(payload, sort_keys=True, default=str).encode())
    prior = db.execute("SELECT fingerprint,result FROM requests WHERE actor=? AND key=?",
                       (a.actor, a.key)).fetchone()
    if prior:
        require(prior[0] == digest, "Conflicting request key")
        return json.loads(prior[1])
    result = execute(db, a)
    db.execute("INSERT INTO requests VALUES(?,?,?,?)",
               (a.actor, a.key, digest, json.dumps(result)))
    return result


def commands(cmd, label, content):
    for name in KEYED:
        cmd.choices[name].add_argument("--key", type=label, help="Stable per-actor creation key")
    cmd.choices["add"].add_argument("--consequential", action="store_true",
                                    help="Require verification and explicit acceptance")
    cmd.choices["claim"].add_argument("--rework", action="store_true",
                                      help="Begin a new attempt after rejection or revision")
    cmd.choices["finish"].add_argument("--uncertain", action="store_true",
                                       help="Report unresolved execution without accepting it")
    for name in ("finish", "release"):
        cmd.choices[name].add_argument("--claim", type=label)
    revoke = cmd.add_parser("revoke", help="Invalidate a specific active claim")
    revoke.add_argument("task", type=int)
    revoke.add_argument("--claim", type=label, required=True)
    revoke.add_argument("--proof", type=content, required=True)
    for name, choices in [("verify", ("verified", "uncertain", "failed")),
                          ("review", ("approve", "reject", "request-revision"))]:
        p = cmd.add_parser(name)
        p.add_argument("task", type=int)
        p.add_argument("--outcome", choices=choices, required=True)
        p.add_argument("--proof", type=content, required=True)
        if name == "review":
            p.add_argument("--document", nargs=2, metavar=("NAME", "SHA256"))


def event(db, task, actor, action, proof="", claim=None):
    db.execute("""INSERT INTO events(task,actor,action,proof,claim,submission)
                  SELECT id,?,?,?,?,submission FROM tasks WHERE id=?""",
               (actor, action, proof, claim, task))


def check_owner(db, t, a):
    require(t["claim"] and t["owner"] == a.actor, "No active claim for this actor")
    if a.claim is None and not t["consequential"]:
        # Only a first simple assignment to this actor is unambiguous.
        count = db.execute("""SELECT count(*) FROM events
            WHERE task=? AND action='claim' AND actor=?""", (a.task, a.actor)).fetchone()[0]
        require(count == 1, "Supply the current --claim ID")
    else:
        require(a.claim == t["claim"], "Missing or stale claim ID")


def claim(db, t, a, capacity):
    capacity(db)
    rework = t["stage"] in ("rejected", "revision")
    require(rework == a.rework and not t["claim"] and (rework or t["stage"] == "open"),
            "Task is not available for this claim")
    objectives.available(db, a.task)
    token = uuid.uuid4().hex
    db.execute("""UPDATE tasks SET owner=?,claim=?,exception_until=NULL,submission=NULL,evidence=NULL,completed=NULL,stage=?
                  WHERE id=?""", (a.actor, token, "reworking" if rework else "open", a.task))
    validity.consume(db, a.task)
    event(db, a.task, a.actor, "claim", claim=token)
    return {"claimed": a.task, "owner": a.actor, "claim": token}


def finish(db, t, a):
    check_owner(db, t, a)
    require(not db.execute("""SELECT 1 FROM task_blocks WHERE task=? AND origin!=?""",
                           (a.task, a.task)).fetchone(), "Task blocked by prerequisite")
    evidence.link_completion(db, a)
    validity.cite(db, a.task, a.evidence, a.note)
    stage = "uncertain" if a.uncertain else "submitted" if t["consequential"] else "done"
    db.execute("""UPDATE tasks SET stage=?,claim=NULL,evidence=?,completed=CURRENT_TIMESTAMP,
                  consequential=? WHERE id=?""",
               (stage, a.evidence, int(stage != "done"), a.task))
    db.execute("UPDATE transfers SET state='expired' WHERE kind='task' AND generation=? AND state='offered'", (t["claim"],))
    sha = validity.seal(db, a.task, "finish", a.actor)
    event(db, a.task, a.actor, stage, a.evidence, t["claim"])
    return {"task": a.task, "status": stage, "submission": sha}


def decide(db, t, a):
    require(t["submission"] == a.submission, "Stale or unknown submission")
    if a.command == "verify" or (a.outcome == "approve" and not a.document):
        require(not db.execute("SELECT 1 FROM obsolete WHERE task=?", (a.task,)).fetchone(),
                "Revalidate changed prerequisites or notes first")
    require(t["evidence"] and t["stage"] not in ("revision", "rejected", "cancelled"),
            "Expected a submitted result. Rework a negative decision first")
    require(not db.execute("SELECT 1 FROM task_blocks WHERE task=? AND origin!=?",
                           (a.task, a.task)).fetchone(), "Prerequisite blocked")
    stale = db.execute("""SELECT name FROM source_history
                          WHERE task=? AND latest AND superseded""", (a.task,)).fetchall()
    stage = t["stage"]
    if a.command == "verify":
        require(stage in ("submitted", "uncertain") and not stale, "Need a current submission")
        require(t["owner"] != a.actor, "Use an independent verifier")
        stage = {"verified": "verified", "uncertain": "uncertain", "failed": "rejected"}[a.outcome]
    else:
        if a.document:
            name, sha = a.document
            doc = evidence.current_version(db, name, sha)
            require(name in {s[0] for s in stale}, "No stale link for this document")
        if a.outcome != "approve":
            require(stage != "uncertain", "Resolve uncertain execution first")
            stage = "revision" if a.outcome == "request-revision" else "rejected"
        elif a.document:
            require(a.actor != t["owner"], "Source changes need independent review")
            db.execute("INSERT INTO task_sources(task,doc,actor,proof) VALUES(?,?,?,?)",
                       (a.task, doc, a.actor, a.proof))
            # Refreshing a source cannot certify a consequential result.
            if stage != "uncertain":
                stage = "submitted"
        else:
            require(stage == "verified" and not stale, "Need current verified evidence")
            require(t["owner"] != a.actor, "Submitters cannot accept their own work")
            stage = "accepted"
    db.execute("UPDATE tasks SET stage=?,consequential=? WHERE id=?",
               (stage, int(stage != "done"), a.task))
    action = a.outcome
    if getattr(a, "document", None):
        action = "source-" + action + " " + name + " " + sha
    event(db, a.task, a.actor, action, a.proof)
    sha = a.submission
    if getattr(a, "document", None) and a.outcome == "approve":
        sha = validity.seal(db, a.task, "source review", a.actor, a.proof)
    return {"task": a.task, "stage": stage, "outcome": a.outcome, "submission": sha}


def execute(db, a, capacity, interrupt):
    t = db.execute("SELECT * FROM tasks WHERE id=?", (a.task,)).fetchone()
    require(t and not t["held"], "Task missing or awaiting reconciliation")
    if a.command not in ("release", "revoke"):
        require(not db.execute("SELECT 1 FROM suspended WHERE id=?", (a.task,)).fetchone(),
                "Suspended scope or outdated goal")
    if a.command == "claim":
        return claim(db, t, a, capacity)
    if a.command in ("release", "revoke"):
        if a.command == "release":
            check_owner(db, t, a)
        else:
            validity.control(db, a.task, a.actor)
            require(t["claim"] == a.claim, "Missing or stale claim ID")
        interrupt(db, a.task, a.actor, a.command, getattr(a, "proof", ""))
        blocked = db.execute("SELECT 1 FROM task_blocks WHERE task=?", (a.task,)).fetchone()
        return {"task": a.task, "status": "blocked" if blocked else "ready"}
    if a.command == "finish":
        require(not db.execute("SELECT paused FROM policy").fetchone()[0], "Workspace paused")
        return finish(db, t, a)
    return decide(db, t, a)
