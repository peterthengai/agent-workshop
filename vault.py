"""Content-addressed room backups with independent recovery manifests."""
import hashlib
import json
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace

from evidence import require

GUIDES = ("AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md", "PROMPT.md")
CHUNK = 65536


def commands(cmd):
    cmd.add_parser("backup").add_argument("vault", type=Path)
    for op in ("verify-backup", "recover"):
        p = cmd.add_parser(op)
        p.add_argument("vault", type=Path)
        p.add_argument("sha256")
        if op == "recover":
            p.add_argument("destination", type=Path)


def checked(path):
    require(not path.is_symlink() and path.is_file(), "Expected a regular file")
    return path.read_bytes()


def key(raw):
    return hashlib.sha256(raw).hexdigest()


def safe(path):
    path = path.resolve()
    require(not any((p / ".git").exists() for p in (path, *path.parents)), "Keep vault outside Git")
    return path


def put(root, raw, suffix):
    sha = key(raw)
    path = root / (sha + suffix)
    if path.exists():
        require(checked(path) == raw, "Existing backup object is corrupt")
        return sha, False
    with path.open("xb") as out:
        out.write(raw)
    require(checked(path) == raw, "Backup readback mismatch")
    return sha, True


def backup(root, db, vault, engine):
    directory = safe(vault)
    require(not directory.is_relative_to(root) and not root.is_relative_to(directory),
            "Use a dedicated external vault")
    directory.mkdir(mode=0o700, exist_ok=True)
    snap = engine.checkpoint(db, root)
    entries = {}
    added = 0
    for name in (*GUIDES, "work.sqlite3"):
        src = root / "checkpoints" / snap["file"] if name == "work.sqlite3" else root / name
        require(src.resolve().is_relative_to(root), "Unsafe input")
        chunks = []
        raw = checked(src)
        require(raw, "Empty input")
        for i in range(0, len(raw), CHUNK):
            sha, fresh = put(directory, raw[i:i+CHUNK], ".chunk")
            added += int(fresh)
            chunks.append(sha)
        entries[name] = {"chunks": chunks, "sha": key(raw)}
    require(entries["work.sqlite3"]["sha"] == snap["sha256"], "Snapshot changed")
    for name in GUIDES:
        require(key(checked(root / name)) == entries[name]["sha"], "Guide changed")
    encoded = json.dumps(entries, sort_keys=True).encode()
    receipt, _ = put(directory, encoded, ".manifest")
    return {"sha256": receipt, "new_chunks": added, "snapshot": snap}


def get(root, sha, suffix):
    require(isinstance(sha, str) and re.fullmatch("[a-f0-9]{64}", sha), "Invalid digest")
    data = checked(root / (sha + suffix))
    require(key(data) == sha, "Damaged backup object")
    return data


def recover(a, engine, init, filename):
    directory = safe(a.vault)
    entries = json.loads(get(directory, a.sha256, ".manifest"))
    require(isinstance(entries, dict) and set(entries) == set(GUIDES) | {filename},
            "Unexpected backup inventory")
    buffers = {}
    for name, item in entries.items():
        require(isinstance(item, dict) and set(item) == {"chunks", "sha"}
                and isinstance(item["chunks"], list) and item["chunks"], "Bad manifest")
        raw = b"".join(get(directory, sha, ".chunk") for sha in item["chunks"])
        require(key(raw) == item["sha"], "File digest mismatch")
        buffers[name] = raw
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder).resolve()
        src = path / filename
        src.write_bytes(buffers[filename])
        dest = path / "trial" if a.command == "verify-backup" else a.destination.resolve()
        require(not dest.is_relative_to(directory), "Do not restore inside a vault")
        result = engine.restore(SimpleNamespace(snapshot=src, destination=dest, actor=a.actor,
                                                sha256=entries[filename]["sha"]), init, filename)
        for name in GUIDES:
            target = dest / name
            require(target.resolve().is_relative_to(dest) and not target.is_symlink(), "Unsafe guide")
            target.write_bytes(buffers[name])
            require(checked(target) == buffers[name], "Guide mismatch")
    return {"verified": a.sha256, "files": len(entries), "trial": a.command == "verify-backup",
            "database": result}
