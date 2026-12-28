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
    commands26(cmd, content, label)
    commands27(cmd, content, label)
    commands28(cmd, content, label)
    commands29(cmd, content, label)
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
        if last[4] and last[5] in ("done", "accepted") and not db.execute(
                "SELECT 1 FROM tasks WHERE goal=? AND stage NOT IN ('done','accepted')", (last[4],)).fetchone():
            signal(db, "goal-complete", [f"e{last[0]}"])
    track_changes(db, a, result)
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
    if a.query and len(a.query) <= 120 and rf.terms(a.query) and not output.get("capped"):
        brief = summary(db, a.query, 900)
        if brief["fields"]:
            output["field_review"] = brief["fields"]
            if not a.full and len(encode(output)) + 2 > a.budget:
                del output["field_review"]


def verify(db):
    if exists(db, "memory_signals"):
        for kind, refs, key in db.execute("SELECT kind,refs,digest FROM memory_signals"):
            require(key == rf.digest([kind, json.loads(refs)]), "Invalid signal digest")
    # Verify extensions


def execute(db, a):
    require(not paused(db), "Workspace paused")
    if a.command == "memory-review":
        items = pending(db)
        for item in items:
            item["suggestion"] = SUGGESTIONS.get(item["kind"])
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
        item["suggestion"] = SUGGESTIONS.get(item["kind"])
        return dict(untrusted=True, signal=item, remaining=1-used)
    if a.command == "memory-close":
        require(exists(db, "memory_signals") and len(a.proof) <= 500, "Missing signal or oversized proof")
        changed = db.execute("""UPDATE memory_signals SET closed=? WHERE id=? AND closed IS NULL
                                AND (picked IS NULL OR picked=?)""", (a.proof, a.id, a.actor))
        require(changed.rowcount == 1 and db.execute("SELECT closed FROM memory_signals WHERE id=?",
                (a.id,)).fetchone()[0] == a.proof, "Unknown, reserved or already closed")
        return dict(closed=a.id)
    if a.command in OPS26:
        return execute26(db, a)
    if a.command in OPS27:
        return execute27(db, a)
    if a.command in OPS28:
        return execute28(db, a)
    if a.command in OPS29:
        return execute29(db, a)
    raise ValueError("Unknown memory operation")


OPS26 = {"memory-search", "memory-missing", "memory-index"}
READS.update(OPS26 - {"memory-index"})
WRITES.add("memory-index")


def commands26(cmd, content, label):
    p = cmd.add_parser("memory-search", help="Search current evidence with optional local vectors")
    p.add_argument("query", type=content)
    p.add_argument("--vector", type=content)
    p.add_argument("--provider", type=label)
    p.add_argument("--limit", type=int, default=4)
    p.add_argument("--budget", type=int, default=3600)
    for op in ("memory-missing", "memory-index"):
        p = cmd.add_parser(op)
        p.add_argument("provider", type=label)
        if op == "memory-index":
            p.add_argument("vectors", help="JSON object keyed by content hash, or - for stdin")


def vector(v):
    import math
    require(isinstance(v, list) and 2 <= len(v) <= 4096 and
            all(type(n) in (int, float) and abs(n) <= 1e12 for n in v), "Invalid vector")
    length = math.sqrt(sum(n*n for n in v))
    require(length >= 1e-12, "Zero vector")
    return [n / length for n in v]


def index(db, provider, raw):
    require(len(raw) <= 1048576, "Oversized vector batch")
    batch = json.loads(raw)
    require(isinstance(batch, dict) and 1 <= len(batch) <= 32, "Expected 1 to 32 vectors")
    missing = {v["key"] for v in missing_batch(db, provider)["items"]}
    require(batch.keys() <= missing, "Stale, duplicate or unknown vector input")
    db.execute("""CREATE TABLE IF NOT EXISTS recall_vectors(
        provider TEXT, hash TEXT, value TEXT NOT NULL, PRIMARY KEY(provider,hash))""")
    sample = db.execute("SELECT value FROM recall_vectors WHERE provider=? LIMIT 1", (provider,)).fetchone()
    dim = len(json.loads(sample[0])) if sample else None
    for key, value in batch.items():
        vector(value)
        dim = dim or len(value)
        require(len(value) == dim, "Vector dimension changed")
        db.execute("INSERT INTO recall_vectors VALUES(?,?,?)", (provider, key, encode(value)))
        stored = db.execute("SELECT value FROM recall_vectors WHERE provider=? AND hash=?", (provider, key))
        require(stored.fetchone()[0] == encode(value), "Vector readback failed")
    return dict(indexed=len(batch), dimension=dim)


def missing_batch(db, provider):
    seen = set()
    if exists(db, "recall_vectors"):
        seen.update(r[0] for r in db.execute("SELECT hash FROM recall_vectors WHERE provider=?", (provider,)))
    todo = []
    size = 0
    for row in rf.records(db, "pattern"):
        key = rf.digest(row["text"])
        if key not in seen:
            if len(todo) == 32 or (todo and size + len(row["text"]) > 32000):
                return dict(untrusted=True, items=todo, more=True)
            todo.append(dict(key=key, text=row["text"]))
            seen.add(key)
            size += len(row["text"])
    return dict(untrusted=True, items=todo, more=False)


def search(db, query, provider=None, direction=None, limit=4, budget=3600):
    from heapq import nlargest
    from record_context import ids, window
    require(1 <= limit <= 20 and 400 <= budget <= 12000 and 0 < len(query) <= 500, "Invalid search bounds")
    require(bool(provider) == (direction is not None), "Supply both provider and query vector")
    q = vector(direction) if provider else None
    vocab, exact = rf.terms(query), set(ids(query))
    require(vocab, "Empty search")
    available = bool(q and exists(db, "recall_vectors"))
    ranked, missing = [], 0
    for row in rf.records(db, "pattern"):
        text = row["text"]
        if not exact <= set(ids(text)):
            continue
        lexical = len(vocab & rf.terms(text)) / len(vocab)
        semantic = 0.0
        if q:
            stored = available and db.execute("SELECT value FROM recall_vectors WHERE provider=? AND hash=?",
                                              (provider, rf.digest(text))).fetchone()
            if not stored:
                missing += 1
            else:
                v = vector(json.loads(stored[0]))
                require(len(v) == len(q), "Wrong query dimension")
                similarity = sum(a*b for a, b in zip(q, v))
                if similarity >= 0.45:
                    semantic = similarity
        if lexical or semantic:
            row["excerpt"] = window(text, query, 360)
            row["partial"] = row["excerpt"] != row.pop("text")
            ranked.append((lexical, semantic, row))
    scores = {}
    for col in range(2):
        for rank, item in enumerate(nlargest(60, ranked, key=lambda x: x[col])):
            if item[col] > 0:
                key = item[2]["id"]
                scores[key] = scores.get(key, 0) + 1 / (10 + rank)
    result = dict(untrusted=True, hits=[], missing_vectors=missing, omitted=len(ranked))
    for _, _, row in nlargest(limit, ranked, key=lambda x: scores.get(x[2]["id"], 0)):
        result["hits"].append(row)
        if len(encode(result)) + 2 > budget:
            result["hits"].pop()
        else:
            result["omitted"] -= 1
    return result


def execute26(db, a):
    if a.command == "memory-missing":
        return missing_batch(db, a.provider)
    if a.command == "memory-index":
        return index(db, a.provider, a.vectors)
    return search(db, a.query, a.provider, json.loads(a.vector) if a.vector else None, a.limit, a.budget)


OPS27 = {"memory-timeline", "memory-links"}
READS.update(OPS27)


def commands27(cmd, content, label):
    p = cmd.add_parser("memory-timeline", help="Inspect matching history including superseded material")
    p.add_argument("topic", type=content)
    p.add_argument("--as-of", help="Last UTC import day, inclusive")
    p.add_argument("--event-through", help="Only explicitly dated chat passages through this source day")
    p.add_argument("--limit", default=20, type=int)
    p = cmd.add_parser("memory-links", help="Co-mentions of supplied names in current passages")
    p.add_argument("entities", type=content, nargs="+", help="Use name=alias for explicit alternatives")


def timeline(db, query, until=None, through=None, limit=20):
    from record_context import window
    for value in (until, through):
        if value is not None:
            require(value and rf.day(value) == value, "Use YYYY-MM-DD")
    require(1 <= limit <= 100 and len(query) <= 120 and rf.terms(query), "Invalid timeline bounds")
    cutoff = until or "9999-12-31"
    sql = """
        SELECT 'n'||n.id AS ref,n.source,n.created,'' AS stamp,n.body,
               'n'||n.supersedes AS prior,'n'||x.id AS newer,NULL AS line
        FROM notes n LEFT JOIN notes x ON x.supersedes=n.id AND date(x.created)<=?
        WHERE date(n.created)<=?
        UNION ALL
        SELECT 'p'||p.id,d.name,d.created,p.stamp,p.body,'d'||d.previous,'d'||x.id,p.line
        FROM passages p JOIN documents d ON d.id=p.doc
        LEFT JOIN documents x ON x.previous=d.id AND date(x.created)<=?
        WHERE date(d.created)<=?
        ORDER BY 3 DESC,1 DESC"""
    items = []
    for ref, source, at, stamp, body, prior, newer, line in db.execute(sql, (cutoff,)*4):
        day = rf.day(stamp)
        if through and (not day or day > through):
            continue
        if rf.terms(query) <= rf.terms(body):
            items.append(dict(id=ref, recorded=at, day=day or None, source=source, line=line,
                              prior=prior, superseded_by=newer, excerpt=window(body, query, 300)))
            if len(items) > limit:
                break
    return dict(untrusted=True, order="import time descending", history=items[:limit], more=len(items) > limit)


def links(db, labels):
    from itertools import combinations
    require(2 <= len(labels) <= 16, "Supply 2 to 16 entities")
    rules, owners = {}, set()
    for label in labels:
        parts = [s.strip().casefold() for s in label.split("=")]
        require(len(label) <= 120 and all(parts) and not owners.intersection(parts), "Ambiguous entity")
        owners.update(parts)
        rules[parts[0]] = re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, parts)) + r")(?![\w-])")
    edges = {}
    for item in rf.records(db, "pattern"):
        text = item["text"].casefold()
        for pair in combinations((n for n, rule in rules.items() if rule.search(text)), 2):
            edge = edges.setdefault(pair, dict(labels=pair, refs=[], count=0))
            edge["count"] += 1
            if len(edge["refs"]) < 5:
                edge["refs"].append(item["id"])
    return dict(untrusted=True, meaning="co-mention only", edges=list(edges.values()))


def execute27(db, a):
    if a.command == "memory-timeline":
        return timeline(db, a.topic, a.as_of, a.event_through, a.limit)
    return links(db, a.entities)


OPS28 = {"memory-summary", "memory-history"}
READS.update(OPS28)


def commands28(cmd, content, label):
    p = cmd.add_parser("memory-summary", help="Consolidate current claims and surface disagreements")
    p.add_argument("topic", type=content)
    p.add_argument("--budget", default=3200, type=int)
    p = cmd.add_parser("memory-history", help="Compare historical proposals with current evidence")
    p.add_argument("id", type=int)


def track_changes(db, a, result):
    if not rf.installed(db) or not result:
        return
    if a.command == "note":
        kind, key = "n", result["note"]
    elif a.command == "ingest" and result.get("changed"):
        kind = "d"
        key = db.execute("SELECT id FROM current_docs WHERE name=?", (a.name,)).fetchone()[0]
    elif a.command in ("review", "verify"):
        kind = "e"
        key = db.execute("SELECT max(id) FROM events WHERE task=?", (a.task,)).fetchone()[0]
    else:
        return
    # Match just the changed material against the latest proposal per recent scope.
    watched = {}
    for i, scope, decision in db.execute("SELECT id,scope,decision FROM reflections ORDER BY id DESC LIMIT 64"):
        watched.setdefault(scope, (i, decision))
    if kind == "d":
        rows = db.execute("""SELECT body FROM passages WHERE doc=? OR doc=(
                          SELECT previous FROM documents WHERE id=?) LIMIT 128""", (key, key))
    elif kind == "e":
        rows = db.execute("SELECT t.title||' | '||e.proof FROM events e JOIN tasks t ON t.id=e.task WHERE e.id=?",
                          (key,))
    else:
        rows = db.execute("SELECT body FROM notes WHERE id=? OR id=?", (key, a.supersedes))
    changed = [rf.terms(r[0]) for r in rows]
    for scope, (i, decision) in watched.items():
        topic, focus, lens = json.loads(scope)
        if decision == "reject" or (lens == "failure") != (kind == "e"):
            continue
        wanted = rf.terms(topic) | rf.terms(focus)
        if any(wanted <= terms for terms in changed):
            signal(db, "reconsider", [f"h{i}", f"{kind}{key}"])


def history(db, key):
    current = rf.inspect(db, key)
    scope = encode(current["scope"])
    rows = db.execute("""SELECT id,decision,revision FROM reflections WHERE scope=?
                         ORDER BY id DESC LIMIT 25""", (scope,))
    items = [dict(id=i, decision=d, same_evidence=r == current["revision"]) for i, d, r in rows]
    return dict(untrusted=True, tentative=True, inspected=key, stale=current["stale"],
                delta=current.get("delta"), latest=items[0]["id"], recent=items)


def summary(db, topic, budget):
    from record_context import window
    wanted = rf.terms(topic)
    require(400 <= budget <= 12000 and wanted and len(topic) <= 120, "Invalid summary bounds")
    groups, fields = {}, {}
    for row in rf.records(db, "pattern"):
        body = row["text"]
        if not wanted <= rf.terms(body):
            continue
        ref = row["id"]
        key = " ".join(body.split())
        group = groups.setdefault(key, dict(excerpt=window(body, topic, 220), refs=[], mentions=0))
        group["mentions"] += 1
        if len(group["refs"]) < 5:
            group["refs"].append(ref)
        for field, value in facts(body).items():
            fields.setdefault(field, {}).setdefault(value, []).append(ref)
    out = dict(untrusted=True, tentative=True, fields=[], groups=[], omitted=len(groups)+len(fields))
    def insert(name, item):
        out[name].append(item)
        if len(encode(out))+2 > budget:
            out[name].pop()
        else:
            out["omitted"] -= 1
    for (ref, field), values in sorted(fields.items(), key=lambda kv: -len(kv[1])):
        conflict = len(values) > 1
        insert("fields", dict(ref=ref, field=field, conflict=conflict,
                              value=None if conflict else json.loads(next(iter(values))),
                              refs=[refs[0] for refs in values.values()][:5]))
    for item in sorted(groups.values(), key=lambda g: -g["mentions"]):
        insert("groups", item)
    return out


def execute28(db, a):
    if a.command == "memory-history":
        return history(db, a.id)
    return summary(db, a.topic, a.budget)


OPS29 = {"memory-coach"}
READS.update(OPS29)
SUGGESTIONS = {
    "correction": "Check earlier conclusions that cited the replaced note.",
    "source-revision": "Recheck cited passages against the replacement.",
    "possible-preference": "Check for exceptions and a change in circumstances.",
    "possible-conflict": "Resolve the conflicting field before using it.",
    "recurring-failure": "Compare both reviews with a successful control before proposing a check.",
    "goal-complete": "Review which checks helped and whether any method is reusable.",
    "reconsider": "Re-evaluate the hypothesis with fresh evidence."
}


def commands29(cmd, content, label):
    cmd.add_parser("memory-coach", help="Compare repeated failures with controls and reviewed methods"
                   ).add_argument("topic", type=content)


def coach(db, topic):
    import harness
    wanted = rf.terms(topic)
    require(wanted and len(topic) <= 120, "Invalid topic")
    negative, positive = {}, {}
    for event in rf.records(db, "failure"):
        if wanted <= rf.terms(event["text"]):
            bucket = negative if event["action"] in rf.FAILURES else positive
            bucket[event["source"]] = event["id"]
    signals = list(negative.values())
    controls = list(positive.values())
    methods = []
    if harness.installed(db):
        for row in harness.proposals(db):
            if row["decision"] == "approve" and row["current"] and wanted <= rf.terms(row["title"]):
                methods.append(row["name"])
    repeated = len(signals) >= 2
    return dict(untrusted=True, tentative=True, authorized=False, repeated=repeated,
                failed_or_disputed_tasks=len(signals), successful_reviews_by_task=len(controls),
                evidence=signals[-5:], controls=controls[-5:], methods=methods[:3],
                suggestion=SUGGESTIONS["recurring-failure"] if repeated else None)


def execute29(db, a):
    return coach(db, a.topic)


def advice(db, title):
    if paused(db) or not exists(db, "memory_signals"):
        return {}
    candidates = sorted(words(title), key=lambda w: (-len(w), w))
    for topic in [w for w in candidates if len(w) <= 120][:3]:
        item = coach(db, topic)
        if item["repeated"] or item["methods"]:
            return {"review_hint": dict(item, matched_term=topic)}
    return {}


def brief(db, result):
    if not paused(db) and not result.get("startup", {}).get("missing"):
        queue = pending(db)
        if queue:
            result["memory_review"] = dict(count=len(queue), first=queue[0]["kind"], authorized=False)
    return result
