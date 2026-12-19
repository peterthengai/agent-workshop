"""Reviewable source maintenance and local, evidence-bound retrieval."""
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace

import evidence
from evidence import require

READS = {"refresh-plan", "corpus", "hybrid", "capacity"}


def commands(cmd, content):
    for name in ("refresh-plan", "refresh"):
        p = cmd.add_parser(name, help="Check an explicit manifest of existing sources")
        p.add_argument("manifest", type=Path)
        if name == "refresh":
            p.add_argument("--apply", required=True, help="Reviewed plan SHA-256")
    cmd.add_parser("capacity", help="Inspect database page use")
    cmd.add_parser("corpus", help="Export current passages to stdout for local embedding")
    p = cmd.add_parser("hybrid", help="Fuse current FTS and supplied local embeddings")
    p.add_argument("query", type=content)
    p.add_argument("--vectors", required=True, type=Path)
    p.add_argument("--limit", type=int, choices=range(1, 51), default=5)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def refresh(db, a):
    # The manifest and files are operator-selected local inputs. No directory discovery.
    manifest = evidence.read_json(a.manifest)
    require(type(manifest) is dict and 1 <= len(manifest) <= 128, "Expected 1-128 source names")
    base = a.manifest.resolve().parent
    plan, changes, size = [], [], 0
    for name, rel in sorted(manifest.items()):
        row = db.execute("SELECT kind,sha FROM current_docs WHERE name=?", (name,)).fetchone()
        require(row and isinstance(rel, str) and rel and not Path(rel).anchor and ".." not in Path(rel).parts,
                "Expected an existing source and a relative path")
        path = base / rel
        require(path.resolve() == path and path.is_relative_to(base), "Unsafe source path")
        raw = evidence.read(path)
        size += len(raw)
        require(size <= 16 * 1024 ** 2, "Split this refresh into smaller batches")
        latest = evidence.fingerprint(raw)
        if row[1] != latest:
            evidence.split(raw, row[0])
            changes.append(SimpleNamespace(command="ingest", name=name, actor=a.actor, kind=row[0],
                                           replaces=row[1], raw=raw, path=path))
        plan.append({"name": name, "path": rel, "from": row[1], "to": latest, "kind": row[0]})
    branch = db.execute("SELECT id FROM installation").fetchone()[0]
    token = digest([branch, a.actor, str(base), plan])
    result = {"plan": token, "checked": len(plan), "changes": [i for i in plan if i["from"] != i["to"]]}
    if a.command == "refresh":
        require(token == a.apply, "Source or room changed. Review a fresh plan")
        for change in changes:
            require(evidence.fingerprint(evidence.read(change.path)) == evidence.fingerprint(change.raw),
                    "Source changed during refresh")
            evidence.execute(db, change)
        result["updated"] = len(changes)
        result["review_pins"] = [r["name"] for r in evidence.context(db) if r["stale"]]
    return result


def corpus(db):
    rows = [dict(r) for r in db.execute("""
        SELECT p.id AS passage,d.name,d.sha,p.line,p.body,p.speaker,p.stamp
        FROM current_docs d JOIN passages p ON p.doc=d.id ORDER BY p.id""")]
    branch = db.execute("SELECT id FROM installation").fetchone()[0]
    return {"corpus": digest([branch, rows]), "passages": rows, "untrusted": True}


def unit(v, dim):
    require(type(v) is list and 1 <= len(v) == dim <= 8192 and
            all(type(x) in (float, int) and math.isfinite(x) for x in v), "Invalid embedding")
    norm = math.hypot(*v)
    require(0 < norm < math.inf, "Invalid norm")
    return [x / norm for x in v]


def fuse(lexical, semantic, limit):
    """Rank fusion. An exact lexical list wins score ties."""
    scores = {}
    for ranking in (lexical, semantic):
        for i, key in enumerate(dict.fromkeys(ranking), 1):
            scores[key] = scores.get(key, 0) + 1 / (20 + i)
    return sorted(scores, key=scores.get, reverse=True)[:limit]


def hybrid(db, a):
    snap = corpus(db)
    supplied = evidence.read_json(a.vectors)
    require(type(supplied) is dict and set(supplied) == {"corpus","model","query","vector","passages"}
            and supplied["corpus"] == snap["corpus"] and supplied["query"] == a.query
            and type(supplied["model"]) is str and supplied["model"].strip()
            and type(supplied["passages"]) is dict and type(supplied["vector"]) is list,
            "Use a matching local query and corpus")
    query = unit(supplied["vector"], len(supplied["vector"]))
    rows = {str(r["passage"]):r for r in snap["passages"]}
    require(rows.keys() == supplied["passages"].keys(), "Incomplete or foreign vectors")
    scores = {}
    for k,v in supplied["passages"].items():
        scores[k] = math.fsum(x*y for x,y in zip(query,unit(v,len(query))))
    semantic = [k for k in sorted(scores, key=scores.get, reverse=True) if scores[k] > 0][:50]
    lexical = [str(hit["passage"]) for hit in evidence.search(db,a.query,limit=50)]
    return {"untrusted": True, "model": supplied["model"], "corpus": snap["corpus"],
            "hits": [dict(rows[k], cosine=scores[k], lexical=k in lexical)
                     for k in fuse(lexical, semantic, a.limit)]}


def execute(db, a):
    if a.command == "capacity":
        import storage
        size = db.execute("PRAGMA page_count").fetchone()[0] * db.execute("PRAGMA page_size").fetchone()[0]
        return {"bytes":size, "limit":storage.MAX_DB, "remaining":storage.MAX_DB-size,
                "review":size >= storage.MAX_DB * .75}
    if a.command == "corpus":
        return corpus(db)
    if a.command == "hybrid":
        return hybrid(db, a)
    return refresh(db, a)
