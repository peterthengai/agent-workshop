"""Local compressed recovery points and reviewed guide transitions."""
from contextlib import closing
import hashlib
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import uuid
import zlib

from evidence import require
from vault import GUIDES, checked

SCHEMA = """
CREATE TABLE installation(id TEXT PRIMARY KEY, default_hash TEXT NOT NULL);
CREATE TABLE lineage(id TEXT PRIMARY KEY, parent TEXT, source TEXT, version INTEGER, stamp TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE guide_archive(
 branch TEXT, name TEXT, prior BLOB, proposed TEXT, chosen TEXT, actor TEXT, proof TEXT,
 PRIMARY KEY(branch,name));
CREATE TABLE embedded(name TEXT PRIMARY KEY, body BLOB);
PRAGMA user_version=10;
"""
INDEX = """
CREATE TABLE IF NOT EXISTS blobs(sha TEXT PRIMARY KEY, body BLOB);
CREATE TABLE IF NOT EXISTS points(seq INTEGER PRIMARY KEY,id TEXT UNIQUE, chunks BLOB,
 guides BLOB, protected INTEGER DEFAULT 0, stamp TEXT DEFAULT CURRENT_TIMESTAMP);
"""
BLOCK = 16384
MAX_DB = 1024 * 1024 * 1024
V9_DEFAULTS = {"dde6b0aeedc711dae555eb02f3b1bc42bf939adf1f67c442759c175a085ce37f",
               "6f7d4ccccb141412e70fb23008b1ee1307444b4f396f7d86e2df1dc4308f6ab9"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def guides(root):
    result = {}
    for name in GUIDES:
        p = root / name
        require(p.resolve().is_relative_to(root) and p.stat().st_size <= 262144, "Unsafe or large guide")
        result[name] = checked(p)
        result[name].decode("utf-8-sig")
    return result


def commands(cmd, label, content):
    cmd.add_parser("points")
    p = cmd.add_parser("protect")
    p.add_argument("point", type=label)
    p = cmd.add_parser("retain")
    p.add_argument("--keep", type=int, required=True)
    p.add_argument("--apply")
    p = cmd.add_parser("rollback")
    p.add_argument("point", type=label)
    p.add_argument("destination", type=Path)
    cmd.add_parser("lineage")
    cmd.add_parser("guides").add_argument("--text", action="store_true")
    p = cmd.add_parser("resolve-guide")
    p.add_argument("name", choices=GUIDES)
    p.add_argument("--sha256", required=True)
    p.add_argument("--proof", type=content, required=True)


def initialize(db, root):
    db.execute("INSERT INTO installation VALUES(?,?)", (uuid.uuid4().hex, sha(guides(root)["AGENTS.md"])))
    db.commit()


def transition(db, root, a, version):
    old = db.execute("SELECT * FROM installation").fetchone()
    default = {old[1]} if old else V9_DEFAULTS if version == 9 else set()
    current = guides(root)
    branch = uuid.uuid4().hex
    db.execute("DELETE FROM installation")
    db.execute("INSERT INTO installation VALUES(?,?)", (branch, sha(current["AGENTS.md"])))
    db.execute("INSERT INTO lineage(id,parent,source,version) VALUES(?,?,?,?)",
               (branch, old[0] if old else None, getattr(a, "point", a.sha256), version))
    saved = getattr(a, "guides", None) or dict(db.execute("SELECT name,body FROM embedded"))
    db.execute("DELETE FROM embedded")
    if not saved:
        return  # Legacy database-only snapshots contain no effective guides.
    require(set(saved) == set(GUIDES), "Incomplete guides")
    for name, raw in saved.items():
        require(len(raw) <= 262144, "Oversized guide")
        raw.decode("utf-8-sig")
        proposed = sha(current[name])
        choice = None
        if sha(raw) in default or sha(raw) == proposed:
            choice = proposed
        elif proposed in default or sha(current[name].replace(b"\n", b"\r\n")) in default:
            # Older Windows installs hashed the generated template with CRLF.
            # Compare only that variant of the new template. Preserve custom bytes.
            (root / name).write_bytes(raw)
            require(checked(root / name) == raw, "Guide readback failed")
            choice = sha(raw)
        db.execute("""INSERT INTO guide_archive(branch,name,prior,proposed,chosen)
                      VALUES(?,?,?,?,?)""", (branch, name, raw, proposed, choice))


def guide_action(db, root, a):
    if a.command == "lineage":
        return [dict(r) for r in db.execute("SELECT * FROM lineage ORDER BY rowid")]
    files = guides(root)
    if a.command == "guides":
        data = []
        for r in db.execute("SELECT * FROM guide_archive ORDER BY rowid"):
            item = dict(r)
            raw = item.pop("prior")
            item.update(prior_sha=sha(raw), installed=sha(files[r["name"]]))
            if a.text:
                item["prior_text"] = raw.decode("utf-8-sig")
            data.append(item)
        return data
    require(sha(files[a.name]) == a.sha256 and files[a.name].strip(), "Check the installed guide first")
    cur = db.execute("""UPDATE guide_archive SET chosen=?,actor=?,proof=? WHERE name=? AND chosen IS NULL""",
                     (a.sha256, a.actor, a.proof, a.name))
    require(cur.rowcount, "No pending guide review")
    return {"reviewed": a.name, "sha256": a.sha256}


def capacity(db):
    pages = db.execute("PRAGMA page_count").fetchone()[0]
    require(pages * db.execute("PRAGMA page_size").fetchone()[0] <= MAX_DB,
            "1 GiB operating limit. Use a smaller room before admitting more records")


def ledger(root):
    folder = root / "checkpoints"
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / "history.sqlite"
    require(folder.resolve().parent == root and not folder.is_symlink() and not path.is_symlink()
            and path.resolve().parent == folder, "Unsafe history path")
    return path


@contextmanager
def blocks(db):
    """Read a consistent image. Bound Python allocation even on large rooms."""
    capacity(db)
    size = db.execute("PRAGMA page_count").fetchone()[0] * db.execute("PRAGMA page_size").fetchone()[0]
    if (size <= 32 * 1024**2 and hasattr(db, "serialize")
            and db.execute("PRAGMA journal_mode").fetchone()[0] != "wal"):
        raw = memoryview(db.serialize())
        yield (raw[i:i+BLOCK] for i in range(0, len(raw), BLOCK))
        return
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "image"
        with closing(sqlite3.connect(path)) as dest:
            db.backup(dest)
            dest.execute("PRAGMA journal_mode=DELETE")
            capacity(dest)
        with path.open("rb") as f:
            yield iter(lambda: f.read(BLOCK), b"")


def packed_guides(root):
    return zlib.compress(json.dumps({k: v.decode() for k, v in guides(root).items()},
                                    sort_keys=True).encode())


def coverage(db, root):
    """Check the latest image against a point, including the actual block contents."""
    digest = hashlib.sha256()
    with blocks(db) as chunks:
        for chunk in chunks:
            digest.update(chunk)
    digest.update(packed_guides(root))
    point = digest.hexdigest()
    report = {"point": point, "covered": False, "scope": "observed snapshot"}
    path = root / "checkpoints" / "history.sqlite"
    if not path.exists():
        return report
    require(path.resolve() == path, "Unsafe history path")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as log:
        log.execute("BEGIN")
        if log.execute("SELECT 1 FROM points WHERE id=?", (point,)).fetchone():
            try:
                rebuild(log, point)
            except zlib.error as exc:
                raise ValueError("Damaged compressed recovery point") from exc
            report["covered"] = True
    return report


def save(db, root):
    with closing(sqlite3.connect(ledger(root), timeout=60)) as log, log:
        log.executescript(INDEX)
        log.execute("BEGIN IMMEDIATE")
        packed = packed_guides(root)
        digest = hashlib.sha256()
        ordered = bytearray()
        seen = set()
        with blocks(db) as chunks:
            for chunk in chunks:
                digest.update(chunk)
                key = hashlib.sha256(chunk).digest()
                ordered.extend(key)
                if key in seen:
                    continue
                seen.add(key)
                found = log.execute("SELECT body FROM blobs WHERE sha=?", (key.hex(),)).fetchone()
                try:
                    if found and zlib.decompress(found[0]) == chunk:
                        continue
                except zlib.error:
                    pass
                log.execute("INSERT OR REPLACE INTO blobs VALUES(?,?)", (key.hex(), zlib.compress(chunk, 1)))
        digest.update(packed)
        identity = digest.hexdigest()
        index = zlib.compress(ordered)
        log.execute("""INSERT INTO points(id,chunks,guides) VALUES(?,?,?)
                       ON CONFLICT(id) DO UPDATE SET chunks=excluded.chunks,guides=excluded.guides
                       WHERE chunks!=excluded.chunks OR guides!=excluded.guides""",
                    (identity, index, packed))
        require(log.execute("SELECT chunks,guides FROM points WHERE id=?", (identity,)).fetchone()
                == (index, packed), "Recovery point readback failed")
        return {"point": identity, "tier": "incremental"}


def keys(index):
    raw = zlib.decompress(index)
    require(0 < len(raw) <= 32 * (MAX_DB // BLOCK) and len(raw)%32 == 0, "Damaged point")
    return [raw[i:i+32].hex() for i in range(0, len(raw), 32)]


def rebuild(log, point, sink=None):
    row = log.execute("SELECT chunks,guides FROM points WHERE id=?", (point,)).fetchone()
    require(row, "No such point")
    digest = hashlib.sha256()
    for key in keys(row[0]):
        r = log.execute("SELECT body FROM blobs WHERE sha=?", (key,)).fetchone()
        require(r, "Missing chunk")
        data = zlib.decompress(r[0])
        require(sha(data) == key, "Damaged chunk")
        require(0 < len(data) <= BLOCK, "Invalid recovery block")
        digest.update(data)
        if sink is not None:
            sink.write(data)
    digest.update(row[1])
    require(digest.hexdigest() == point, "Point mismatch")
    return {k: v.encode() for k,v in json.loads(zlib.decompress(row[1])).items()}


def manage(root, a, restore, init, filename):
    require(ledger(root).exists(), "No history in this room")
    try:
        with closing(sqlite3.connect(ledger(root), timeout=8)) as log, log:
            log.row_factory = sqlite3.Row
            log.execute("BEGIN IMMEDIATE" if a.command in ("retain", "protect") else "BEGIN")
            if a.command == "rollback":
                with tempfile.TemporaryDirectory() as tmp:
                    src = Path(tmp) / "point"
                    with src.open("xb") as sink:
                        files = rebuild(log, a.point, sink)
                    digest = hashlib.sha256()
                    with src.open("rb") as stream:
                        for data in iter(lambda: stream.read(1048576), b""):
                            digest.update(data)
                    return restore(SimpleNamespace(snapshot=src, destination=a.destination, actor=a.actor,
                                                   point=a.point, guides=files, sha256=digest.hexdigest()), init, filename)
            if a.command == "protect":
                rebuild(log, a.point)
                log.execute("UPDATE points SET protected=1 WHERE id=?", (a.point,))
                return {"protected": a.point}
            points = [dict(r) for r in log.execute("SELECT id,protected,stamp FROM points ORDER BY seq DESC")]
            if a.command == "points":
                return points
            require(a.keep >= 1, "Keep at least the latest point")
            drop = [p["id"] for p in points[a.keep:] if not p["protected"]]
            plan = sha(json.dumps([points, a.keep]).encode())
            if a.apply is not None:
                require(plan == a.apply, "Review a fresh retention plan")
                for p in points:
                    if p["id"] not in drop:
                        rebuild(log, p["id"])
                log.executemany("DELETE FROM points WHERE id=?", ((k,) for k in drop))
                live = {k for r in log.execute("SELECT chunks FROM points") for k in keys(r[0])}
                unused = [r[0] for r in log.execute("SELECT sha FROM blobs") if r[0] not in live]
                log.executemany("DELETE FROM blobs WHERE sha=?", ((k,) for k in unused))
            return {"drop": drop, "plan": plan, "applied": bool(a.apply)}
    except zlib.error as exc:
        raise ValueError("Damaged compressed history") from exc
