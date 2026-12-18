"""Explicit imports, local retrieval and reproducible evidence checks."""
import hashlib
import json
from pathlib import Path
import re

KINDS = ("record", "chat", "skill", "connector", "workflow")
SCHEMA = """
CREATE TABLE documents(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
 sha TEXT NOT NULL, original BLOB NOT NULL, author TEXT NOT NULL,
 previous INTEGER UNIQUE REFERENCES documents(id), created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX versions ON documents(name,id);
CREATE VIEW current_docs AS SELECT d.* FROM documents d WHERE NOT EXISTS
 (SELECT 1 FROM documents newer WHERE newer.previous=d.id);
CREATE TABLE passages(
 id INTEGER PRIMARY KEY, doc INTEGER NOT NULL REFERENCES documents(id),
 line INTEGER NOT NULL, speaker TEXT NOT NULL, stamp TEXT NOT NULL, body TEXT NOT NULL
);
CREATE INDEX by_doc ON passages(doc,line);
CREATE VIRTUAL TABLE words USING fts5(body, tokenize='porter unicode61');
CREATE TABLE bookmarks(
 name TEXT PRIMARY KEY, passage INTEGER NOT NULL REFERENCES passages(id),
 excerpt TEXT NOT NULL, purpose TEXT NOT NULL, author TEXT NOT NULL
);
"""
LINKS = """
CREATE TABLE task_sources(
 id INTEGER PRIMARY KEY, task INTEGER NOT NULL REFERENCES tasks(id),
 doc INTEGER NOT NULL REFERENCES documents(id), actor TEXT NOT NULL,
 proof TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(task,doc)
);
CREATE INDEX by_digest ON documents(sha);
CREATE INDEX dependents ON tasks(dependency);
CREATE VIEW source_history AS
 SELECT s.*,d.name,d.sha,c.sha AS current_sha,
        s.id=max(s.id) OVER (PARTITION BY s.task,d.name) AS latest,
        d.id!=c.id AS superseded
 FROM task_sources s JOIN documents d ON d.id=s.doc
 JOIN current_docs c ON c.name=d.name;
CREATE VIEW task_blocks AS
 WITH RECURSIVE blocked(task,origin) AS (
   SELECT task,task FROM source_history WHERE latest AND superseded
   UNION
   SELECT t.id,b.origin FROM tasks t JOIN blocked b ON t.dependency=b.task
 )
 SELECT task,origin FROM blocked;
PRAGMA user_version=4;
"""
READS = {"recall", "catalog", "drift", "benchmark", "context"}
ALL = READS | {"ingest", "pin", "reindex", "review"}


def commands(cmd, label, content):
    p = cmd.add_parser("review", help="Recheck a completed task against a revised document")
    p.add_argument("task", type=int)
    p.add_argument("--document", nargs=2, metavar=("NAME", "SHA256"), required=True)
    p.add_argument("--proof", type=content, required=True)
    p = cmd.add_parser("ingest", help="Import one explicitly selected local source")
    p.add_argument("name", type=label)
    p.add_argument("path", type=Path)
    p.add_argument("--kind", choices=KINDS, default="record")
    p.add_argument("--replaces", help="Prior full SHA-256 required for revisions")
    p = cmd.add_parser("recall")
    p.add_argument("query", type=content)
    p.add_argument("--literal", action="store_true")
    p.add_argument("--history", action="store_true")
    p.add_argument("--name", type=label)
    p.add_argument("--kind", choices=KINDS)
    p.add_argument("--limit", type=int, choices=range(1, 51), default=5)
    cmd.add_parser("catalog").add_argument("--kind", choices=KINDS)
    p = cmd.add_parser("drift")
    p.add_argument("name", type=label)
    p.add_argument("path", type=Path)
    p = cmd.add_parser("pin")
    p.add_argument("name", type=label)
    p.add_argument("passage", type=int)
    p.add_argument("excerpt", type=content)
    p.add_argument("--purpose", choices=("decision", "open", "procedure", "outcome"), required=True)
    cmd.add_parser("context")
    cmd.add_parser("benchmark").add_argument("cases", type=Path)
    cmd.add_parser("reindex")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_links(db):
    require(not db.execute("""
        SELECT 1 FROM task_sources s JOIN tasks t ON t.id=s.task
        WHERE t.evidence IS NULL LIMIT 1""").fetchone(), "Source on unfinished task")
    require(db.execute("SELECT count(*) FROM source_history").fetchone()[0] ==
            db.execute("SELECT count(*) FROM task_sources").fetchone()[0],
            "Missing or ambiguous current source")


def current_version(db, name, sha):
    row = db.execute("SELECT id FROM current_docs WHERE name=? AND sha=?",
                     (name, sha.lower())).fetchone()
    require(row, "Expected a current document name and full SHA-256")
    return row[0]


def referenced(db, text):
    # Only full digests of known imports count. Other checksums can be unrelated.
    for sha in set(re.findall(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text.lower())):
        matches = db.execute("SELECT name,id FROM documents WHERE sha=? ORDER BY id",
                             (sha,)).fetchall()
        if matches:
            yield sha, matches


def link_completion(db, a):
    links = {}
    explicit = set()
    for name, sha in a.document:
        require(name not in links, "Specify each source once")
        links[name] = current_version(db, name, sha)
        explicit.add(sha.lower())
    for sha, matches in referenced(db, a.evidence):
        if sha in explicit:
            continue
        names = {name for name, _ in matches}
        require(len(names) == 1, "Ambiguous digest. Specify --document NAME SHA256")
        name = names.pop()
        links[name] = current_version(db, name, sha)
    db.executemany("INSERT INTO task_sources(task,doc,actor) VALUES(?,?,?)",
                   ((a.task, doc, a.actor) for doc in links.values()))


def backfill(db):
    # Old text has no authoritative name or version ID. Keep every possible
    # source and the earliest matching revision so uncertain links need review.
    for task, text, actor in db.execute("SELECT id,evidence,owner FROM tasks WHERE evidence IS NOT NULL"):
        links = {}
        for _, matches in referenced(db, text):
            for name, doc in matches:
                links[name] = min(doc, links.get(name, doc))
        db.executemany("INSERT INTO task_sources(task,doc,actor) VALUES(?,?,?)",
                       ((task, doc, actor) for doc in links.values()))


def read(path):
    require(not path.is_symlink() and path.is_file(), "Select one regular file")
    with path.open("rb") as stream:
        raw = stream.read(4_194_305)
    require(0 < len(raw) <= 4_194_304 and b"\0" not in raw, "Expected text up to 4 MiB")
    return raw


def fingerprint(raw):
    return hashlib.sha256(raw).hexdigest()


def split(raw, kind):
    result = []
    for line, body in enumerate(raw.decode("utf-8-sig").split("\n"), 1):
        body = body.strip()
        if not body:
            continue
        speaker = stamp = ""
        if kind == "chat":
            item = json.loads(body)
            require(isinstance(item, dict) and set(item) == {"speaker", "time", "text"}
                    and all(isinstance(v, str) and v.strip() for v in item.values()),
                    "Each chat line must contain only speaker, time and text strings")
            speaker, stamp, body = item["speaker"], item["time"], item["text"]
        result.append((line, speaker, stamp, body))
    require(result, "No passages")
    return result


def verify(db):
    for doc, sha, raw, kind in db.execute("SELECT id,sha,original,kind FROM documents"):
        require(fingerprint(raw) == sha, "Source digest mismatch")
        stored = db.execute("SELECT line,speaker,stamp,body FROM passages WHERE doc=? ORDER BY line",
                            (doc,)).fetchall()
        require(split(raw, kind) == list(map(tuple, stored)), "Passages differ from original")
    require(not db.execute("""
      SELECT 1 FROM passages p LEFT JOIN words w ON w.rowid=p.id
      WHERE w.rowid IS NULL OR p.body!=w.body
      UNION ALL SELECT 1 FROM words w LEFT JOIN passages p ON w.rowid=p.id
      WHERE p.id IS NULL LIMIT 1""").fetchone(), "Stale document index")
    db.execute("INSERT INTO words(words) VALUES('integrity-check')")


def search_terms(query):
    terms = re.findall(r"[^\W_]+", query)
    require(0 < len(terms) <= 64, "Use one to 64 search terms")
    return terms


def search(db, query, *, literal=False, history=False, name=None, kind=None, limit=5):
    scope = "documents" if history else "current_docs"
    params = []
    if literal:
        test = "instr(lower(p.body),lower(?))>0"
        params.append(query)
        join, order = "", "d.id DESC,p.line DESC"
    else:
        terms = search_terms(query)
        test = "words MATCH ?"
        params.append(" AND ".join('"' + term + '"' for term in terms))
        join = "JOIN words ON words.rowid=p.id"
        order = "(instr(lower(p.body),lower(?))>0) DESC,rank,d.id DESC,p.line DESC"
    for column, value in (("name", name), ("kind", kind)):
        if value is not None:
            test += " AND d." + column + "=?"
            params.append(value)
    if not literal:
        params.append(query)
    return [dict(r) for r in db.execute(f"""
      SELECT d.name,d.kind,d.sha,p.id AS passage,p.line,p.speaker,p.stamp,p.body,
             EXISTS(SELECT 1 FROM current_docs c WHERE c.id=d.id) AS current
      FROM passages p JOIN {scope} d ON d.id=p.doc {join}
      WHERE {test} ORDER BY {order} LIMIT ?""", (*params, limit))]


def context(db):
    return [dict(r) for r in db.execute("""
      SELECT b.name,b.purpose,b.excerpt,p.id AS passage,d.name AS source,d.sha,p.line,
             (c.id IS NULL OR instr(p.body,b.excerpt)=0) AS stale
      FROM bookmarks b JOIN passages p ON p.id=b.passage JOIN documents d ON d.id=p.doc
      LEFT JOIN current_docs c ON d.id=c.id ORDER BY b.name""")]


def execute(db, a):
    if a.command == "review":
        name, sha = a.document
        doc = current_version(db, name, sha)
        require(db.execute("""SELECT 1 FROM source_history
                              WHERE task=? AND name=? AND latest AND superseded""",
                           (a.task, name)).fetchone(), "No stale link for this task and document")
        db.execute("INSERT INTO task_sources(task,doc,actor,proof) VALUES(?,?,?,?)",
                   (a.task, doc, a.actor, a.proof))
        return {"reviewed": a.task, "name": name, "sha": sha.lower()}
    if a.command == "ingest":
        raw = read(a.path)
        sha = fingerprint(raw)
        pieces = split(raw, a.kind)
        old = db.execute("SELECT id,sha,kind FROM current_docs WHERE name=?", (a.name,)).fetchone()
        if old:
            require(old["kind"] == a.kind, "Source kind cannot change")
            if old["sha"] == sha:
                return {"changed": False, "sha": sha}
        require((old["sha"] if old else None) == a.replaces, "Review the prior source digest first")
        doc = db.execute("""INSERT INTO documents(name,kind,sha,original,author,previous)
                            VALUES(?,?,?,?,?,?)""",
                         (a.name, a.kind, sha, raw, a.actor, old["id"] if old else None)).lastrowid
        db.executemany("INSERT INTO passages(doc,line,speaker,stamp,body) VALUES(?,?,?,?,?)",
                       ((doc, *piece) for piece in pieces))
        db.execute("INSERT INTO words(rowid,body) SELECT id,body FROM passages WHERE doc=?", (doc,))
        return {"changed": True, "sha": sha, "passages": len(pieces)}
    if a.command == "recall":
        return search(db, a.query, literal=a.literal, history=a.history, name=a.name,
                      kind=a.kind, limit=a.limit)
    if a.command == "catalog":
        return [dict(r) for r in db.execute("""
            SELECT name,kind,sha,author,created FROM current_docs
            WHERE ? IS NULL OR kind=? ORDER BY name""", (a.kind, a.kind))]
    if a.command == "drift":
        row = db.execute("SELECT sha FROM current_docs WHERE name=?", (a.name,)).fetchone()
        require(row, "No such source")
        live = fingerprint(read(a.path))
        return {"changed": row[0] != live, "stored": row[0], "observed": live}
    if a.command == "pin":
        require(db.execute("""SELECT 1 FROM passages p JOIN current_docs d ON p.doc=d.id
                            WHERE p.id=? AND instr(p.body,?)>0""",
                           (a.passage, a.excerpt)).fetchone(), "Expected exact current evidence")
        db.execute("INSERT OR REPLACE INTO bookmarks VALUES(?,?,?,?,?)",
                   (a.name, a.passage, a.excerpt, a.purpose, a.actor))
        return {"pinned": a.name}
    if a.command == "context":
        return context(db)
    if a.command == "reindex":
        db.execute("DELETE FROM words")
        db.execute("INSERT INTO words(rowid,body) SELECT id,body FROM passages")
        db.execute("DELETE FROM lookup")
        db.execute("INSERT INTO lookup(rowid,body) SELECT id,body FROM notes")
        verify(db)
        return {"rebuilt": True}
    if a.command == "benchmark":
        cases = json.loads(read(a.cases))
        require(isinstance(cases, list) and 1 <= len(cases) <= 100, "Supply 1 to 100 cases")
        results = []
        for case in cases:
            require(isinstance(case, dict) and set(case) == {"query", "source", "excerpt"}
                    and all(isinstance(v, str) and v.strip() for v in case.values()), "Bad case")
            hits = search(db, case["query"])
            results.append(next((n for n, hit in enumerate(hits, 1)
                                 if hit["name"] == case["source"] and case["excerpt"] in hit["body"]), None))
        return {"top1": results.count(1), "top5": len(results)-results.count(None), "ranks": results}
    raise ValueError("Unknown document operation")
