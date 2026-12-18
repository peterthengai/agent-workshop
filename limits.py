"""Scope and time limits, plus atomic reconciliation of reviewed records."""
from datetime import date
import json
from pathlib import Path
from types import SimpleNamespace

import evidence
from evidence import require
import recovery

SCHEMA = """
ALTER TABLE requirements ADD COLUMN topic TEXT;
ALTER TABLE requirements ADD COLUMN expires TEXT;
ALTER TABLE insights ADD COLUMN scope_goal TEXT;
ALTER TABLE insights ADD COLUMN scope_rev INTEGER;
ALTER TABLE insights ADD COLUMN expires TEXT;
ALTER TABLE tasks ADD COLUMN exception_until TEXT;
CREATE INDEX by_topic ON requirements(goal,revision,topic);
CREATE VIEW guidance AS
 SELECT r.*, CASE
 WHEN r.revision!=g.revision THEN 'retired'
 WHEN r.expires<=date('now') THEN 'expired'
 WHEN EXISTS(SELECT 1 FROM requirements x WHERE x.goal=r.goal AND x.revision=r.revision
    AND x.topic=r.topic AND x.body!=r.body AND (x.expires IS NULL OR x.expires>date('now')))
 THEN 'conflict' WHEN g.blocked THEN 'inactive' ELSE 'current' END AS applicability
 FROM requirements r JOIN goal_state g ON g.name=r.goal;
CREATE VIEW scoped AS SELECT k.*, CASE
 WHEN k.expires<=date('now') THEN 'expired'
 WHEN scope_goal IS NULL THEN 'room'
 WHEN g.revision IS NOT k.scope_rev OR g.blocked THEN 'inactive' ELSE 'current' END AS applicability
 FROM knowledge k LEFT JOIN goal_state g ON g.name=k.scope_goal;
CREATE TRIGGER scope_refresh AFTER UPDATE ON goals BEGIN
 INSERT INTO changes(kind,item) SELECT 'requirement',id FROM requirements WHERE goal=new.name;
 INSERT INTO changes(kind,item) SELECT 'insight',id FROM insights WHERE scope_goal=new.name;
END;
CREATE TRIGGER topic_refresh AFTER INSERT ON requirements BEGIN
 INSERT INTO changes(kind,item) SELECT 'requirement',id FROM requirements
 WHERE goal=new.goal AND revision=new.revision AND topic=new.topic AND id!=new.id;
END;
DROP VIEW obsolete;
CREATE VIEW obsolete AS
 SELECT n.task FROM needs n JOIN tasks t ON t.id=n.task JOIN tasks p ON p.id=n.prerequisite
 LEFT JOIN consumed c ON c.task=n.task AND c.prerequisite=n.prerequisite
 WHERE (t.evidence IS NOT NULL OR t.claim IS NOT NULL) AND
       (c.digest IS NULL OR c.digest IS NOT p.submission)
 UNION SELECT c.task FROM citations c JOIN notes n ON n.supersedes=c.note
 UNION SELECT id FROM tasks WHERE exception_until<=date('now');
PRAGMA user_version=10;
"""


def commands(cmd, label):
    for op in ("requirement", "insight", "reconsider", "revalidate"):
        cmd.choices[op].add_argument("--expires", type=lambda s: date.fromisoformat(s).isoformat())
    cmd.choices["requirement"].add_argument("--topic", type=label)
    for op in ("insight", "reconsider"):
        cmd.choices[op].add_argument("--scope", nargs=2, metavar=("GOAL", "REVISION"))
    p = cmd.add_parser("reconcile-many")
    p.add_argument("record", type=Path)
    p.add_argument("--authorize-retry", action="store_true")


def batch(db, a):
    records = json.loads(evidence.read(a.record))
    require(isinstance(records, list) and 1 <= len(records) <= 200, "Expected 1 to 200 records")
    results = []
    retried = False
    for record in records:
        require(isinstance(record, dict) and isinstance(record.get("hold"), str), "Invalid hold")
        retry = record.get("outcome") == "not-run" and record.get("kind") != "delivery"
        retried |= retry
        args = SimpleNamespace(actor=a.actor, hold=record["hold"], authorize_retry=retry and a.authorize_retry)
        results.append(recovery.resolve(db, args, record))
    require(retried == a.authorize_retry, "Only authorize confirmed retries")
    return results
