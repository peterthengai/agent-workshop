"""Separate offline acceptance workload for the current distribution."""
import json
import sqlite3
import sys

import aw
import benchmark


def evaluate(report):
    tests = {
        "workload": (report["tasks"], report["notes"], report["passages"]) == (100, 100, 5000),
        "recovery": report["snapshot_count"] == 205,
        "storage": report["checkpoint_bytes"] <= 16 * 1024**2,
        "database": report["database_bytes"] <= 4 * 1024**2,
        "startup": report["startup_json_bytes"] + 2 <= 4096 and not report["missing_required"],
    }
    for key, limit in (("add", 500), ("note", 500), ("startup", 500), ("recall", 500),
                       ("show", 500), ("doctor", 2000)):
        tests[key + "_ms"] = report["milliseconds"][key]["p95_nearest_rank"] <= limit
    return tests


if __name__ == "__main__":
    report = benchmark.measure(100, repeats=20)
    tests = evaluate(report)
    print(json.dumps({"assessment": "aw.offline/1", "version": aw.VERSION,
                      "python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version,
                      "platform": sys.platform, "checks": tests, "report": report}, indent=2))
    sys.exit(0 if all(tests.values()) else 1)
