"""Advisory file ownership. Only explicit commands inspect a supplied local tree."""
import hashlib
import json
import os
import ntpath
from pathlib import Path, PureWindowsPath
import subprocess

from evidence import require

DDL = """CREATE TABLE file_leases(
 task INTEGER REFERENCES tasks(id), claim TEXT, root TEXT, names TEXT,
 aliases TEXT, start TEXT, git INTEGER, final TEXT, PRIMARY KEY(task,claim))"""


def commands(cmd, label):
    p = cmd.choices["claim"]
    p.add_argument("--file", action="append", default=[])
    p.add_argument("--git", action="store_true")
    check = cmd.add_parser("file-check")
    check.add_argument("task", type=int)
    check.add_argument("--expect")
    for sub in (p, check, cmd.choices["finish"]):
        sub.add_argument("--repo", type=Path)
    cmd.choices["finish"].add_argument("--fingerprint")


def project(path):
    require(path and not str(path).startswith(("//", "\\\\")), "Supply a local --repo")
    root = path.resolve(strict=True)
    require(root.is_dir() and root.parent != root, "Expected a project directory")
    return root


def git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    try:
        return subprocess.check_output(
            ["git", "--no-optional-locks", "--literal-pathspecs", "-C", str(root),
             "-c", "core.fsmonitor=false", *args], env=env, timeout=10,
            stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.SubprocessError as exc:
        raise ValueError("Could not inspect Git checkout") from exc


def identity(path):
    stat = path.lstat()
    require(not path.is_symlink() and not (getattr(stat, "st_file_attributes", 0) & 1024),
            "Links and reparse points are unsupported")
    return f"{stat.st_dev}/{stat.st_ino}"


def reserved(part):
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()


def inspect(root, names, use_git):
    require(0 < len(names) <= 64, "Expected 1 to 64 file paths")
    aliases, roots, rows = set(), [], []
    total = 0

    def visit(p):
        nonlocal total
        require(len(rows) < 4096, "Narrow the file claim")
        key = p.relative_to(root).as_posix()
        if not p.exists() and not p.is_symlink():
            rows.append([key, None])
            return
        aliases.add(identity(p))
        require(p.resolve().is_relative_to(root), "Path escaped project")
        if p.is_dir():
            rows.append([key, "directory"])
            for child in sorted(p.iterdir()):
                require(child.name.casefold() != ".git", "Nested Git directory")
                visit(child)
            return
        require(p.is_file(), "Only regular files supported")
        digest = hashlib.sha256()
        before = p.stat()
        with p.open("rb") as stream:
            for block in iter(lambda: stream.read(65536), b""):
                total += len(block)
                require(total <= 128 * 1024**2, "Narrow the file claim")
                digest.update(block)
        after = p.stat()
        require((before.st_ino, before.st_size, before.st_mtime_ns) ==
                (after.st_ino, after.st_size, after.st_mtime_ns), "Changing file")
        rows.append([key, digest.hexdigest(), after.st_mode])

    for name in names:
        parts = name.replace("\\", "/").split("/")
        require(not PureWindowsPath(name).anchor and all(
            part and not part.endswith((".", " ")) and ":" not in part and
            part.casefold() != ".git" and not reserved(part)
            for part in parts), "Supply simple relative project paths")
        p = root
        for part in parts:
            p = p / part
            if p.exists() or p.is_symlink():
                identity(p)
        require(p.resolve().is_relative_to(root), "Path escaped project")
        roots.append(p.resolve().as_posix().casefold())
        visit(p)
    data = {"tree": hashlib.sha256(json.dumps(rows).encode()).hexdigest(), "entries": len(rows)}
    if use_git:
        require(Path(os.fsdecode(git(root, "rev-parse", "--show-toplevel").strip())).resolve() == root,
                "Use the Git project root")
        data["head"] = git(root, "rev-parse", "--verify", "HEAD").decode().strip()
        data["index"] = hashlib.sha256(git(root, "ls-files", "-sz", "--",
                                         *(s.replace("\\", "/") for s in names))).hexdigest()
    data["fingerprint"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return {"paths": roots, "ids": sorted(aliases)}, data


def overlaps(a, b):
    return bool(set(a["ids"]).intersection(b["ids"])) or any(
        x == y or x.startswith(y + "/") or y.startswith(x + "/")
        for x in a["paths"] for y in b["paths"])


def acquire(db, a, result):
    if not a.file:
        require(not a.repo and not a.git, "Missing --file")
        return
    root = project(a.repo)
    aliases, start = inspect(root, a.file, a.git)
    for task, held in db.execute("""SELECT l.task,l.aliases FROM file_leases l
            JOIN tasks t ON t.id=l.task AND t.claim=l.claim"""):
        require(not overlaps(aliases, json.loads(held)), f"File overlap with task {task}")
    db.execute("INSERT INTO file_leases VALUES(?,?,?,?,?,?,?,NULL)",
               (a.task, result["claim"], str(root), json.dumps(a.file),
                json.dumps(aliases), json.dumps(start), a.git))
    result["baseline"] = start


def check(db, a):
    lease = db.execute("""SELECT l.* FROM file_leases l JOIN tasks t
        ON t.id=l.task AND l.claim=t.claim WHERE t.id=? AND t.owner=?""",
                       (a.task, a.actor)).fetchone()
    if not lease and a.command == "finish":
        require(not a.repo and not a.fingerprint, "No active file claim")
        return
    require(lease, "No active file claim for actor")
    root = project(a.repo)
    require(str(root) == lease["root"], "Project changed")
    names = json.loads(lease["names"])
    aliases, current = inspect(root, names, lease["git"])
    for other, in db.execute("""SELECT l.aliases FROM file_leases l JOIN tasks t
          ON t.id=l.task AND t.claim=l.claim WHERE t.id!=?""", (a.task,)):
        require(not overlaps(aliases, json.loads(other)), "New overlap detected")
    before = json.loads(lease["start"])
    if a.command == "finish":
        require(a.fingerprint == current["fingerprint"], "Review current file-check fingerprint")
        db.execute("UPDATE file_leases SET final=? WHERE task=? AND claim=?",
                   (json.dumps(current), a.task, lease["claim"]))
    elif a.expect:
        require(a.expect == current["fingerprint"], "Files or Git state changed")
    return {"files": names, "baseline": before, "current": current,
            "changed": [k for k in ("tree", "head", "index") if current.get(k) != before.get(k)]}
