"""Opt-in offline scale and rollback test. Uses disposable synthetic padding."""
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aw


def measure(mib):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td).resolve() / "trial"
        aw.init(root)

        def run(*args):
            return aw.run(root, ["--actor", "tester", *map(str, args)])

        def size(db):
            return db.execute("PRAGMA page_size").fetchone()[0] * db.execute("PRAGMA page_count").fetchone()[0]

        with closing(sqlite3.connect(root / aw.DB)) as db, db:
            db.execute("CREATE TABLE ballast(payload BLOB)")
            # Every record contains a different random prefix and compressible tail.
            # Leave 512 KiB for a task, recovery metadata and page rounding.
            target = mib * 1024**2 - 524288
            while size(db) < target:
                db.execute("INSERT INTO ballast VALUES(CAST(randomblob(8192)||zeroblob(122880) AS BLOB))")
            total = size(db)
        times = []
        for i in range(3):
            t = time.perf_counter()
            run("add", f"Synthetic item {i}", "--key", f"try-{i}")
            times.append(round(time.perf_counter()-t, 3))
        point = run("points")[0]["id"]
        coverage = run("recovery-status")
        if not coverage["covered"] or coverage["point"] != point:
            raise RuntimeError("Missing recovery coverage")
        dest = root.parent / "recovered"
        t = time.perf_counter()
        run("rollback", point, dest)
        duration = round(time.perf_counter()-t, 3)
        state = aw.run(dest, ["--actor", "tester", "resume"])
        if len(state["holds"]) != 3 or len(state["tasks"]) != 3:
            raise RuntimeError("Missing recovered tasks or holds")
        with closing(sqlite3.connect(dest / aw.DB)) as db:
            if db.execute("SELECT sum(length(payload)) FROM ballast").fetchone()[0] < total * .9:
                raise RuntimeError("Recovered payload missing")
        return dict(target_mib=mib, bytes=total, first_s=times[0], subsequent_s=times[1:],
                    rollback_s=duration, ledger_bytes=(root/"checkpoints/history.sqlite").stat().st_size)


if __name__ == "__main__":
    for level in (32, 64, 128, 256, 1024):
        print(json.dumps(measure(level)), flush=True)
