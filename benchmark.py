"""Measure public in-process CLI operations on disposable local fixtures."""
import argparse
import json
import math
from pathlib import Path
import sqlite3
from statistics import median
import sys
import tempfile
from time import perf_counter

import aw
import contextual


def measure(count, repeats=7):
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder).resolve()
        room = base / "room"
        aw.init(room)
        times = {}

        def run(metric, *args):
            started = perf_counter()
            value = aw.run(room, ["--actor", "fixture", *map(str, args)])
            times.setdefault(metric, []).append((perf_counter()-started)*1000)
            return value

        doc = base / "source.txt"
        passages = count * 50
        doc.write_text("\n".join(f"Ferry route {i} departs pier {i%9}. Verify the timetable."
                                 for i in range(passages)), encoding="utf8")
        sha = run("import", "ingest", "schedule", doc)["sha"]
        run("goal", "goal", "trip", "Ferry trip", "--source", "request")
        run("requirement", "requirement", "trip", 1, "policy", "Use local data", "--source", "policy")
        for i in range(count):
            run("add", "add", f"Review ferry route {i}", "--goal", "trip", 1, "--key", f"k{i}")
            run("note", "note", f"Ferry ticket {i} unconfirmed", "--source", "fixture")
        run("claim", "claim", 1)
        run("finish", "finish", 1, "--evidence", sha)
        for _ in range(repeats):
            run("recall", "recall", "ferry")
            report = run("startup", "startup", "--query", "ferry", "--budget", 4096)
            run("show", "show", 1)
        run("doctor", "doctor")
        files = list((room / "checkpoints").iterdir())
        return {"passages": passages, "tasks": count, "notes": count,
                "database_bytes": (room / aw.DB).stat().st_size,
                "snapshot_count": len(aw.run(room, ["--actor", "fixture", "points"])),
                "checkpoint_bytes": sum(p.stat().st_size for p in files),
                "startup_json_bytes": len(contextual.encode(report)),
                "omitted_groups": report["omitted"], "missing_required": report["missing"],
                "milliseconds": {k: {"n": len(v), "median": round(median(v), 2),
                                     "p95_nearest_rank": round(sorted(v)[math.ceil(.95*len(v))-1], 2)}
                                 for k, v in times.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[10, 50])
    args = parser.parse_args()
    if not 1 <= len(args.sizes) <= 4 or not all(1 <= i <= 100 for i in args.sizes):
        parser.error("Choose one to four sizes between 1 and 100")
    print(json.dumps({"version": aw.VERSION, "python": sys.version.split()[0],
                      "sqlite": sqlite3.sqlite_version, "platform": sys.platform,
                      "workloads": [measure(n) for n in args.sizes]}, indent=2))
