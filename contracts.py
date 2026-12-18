"""Stable offline CLI envelope and compatibility discovery."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import sqlite3

import lifecycle
import providers
from evidence import require

PROTOCOL = "aw.cli/1"
SCHEMA = "PRAGMA user_version=11;"
ERRORS = {
    "protocol": "Use --protocol aw.cli/1 before other options.",
    "usage": "Check the command and arguments with plain --help.",
    "rejected": "Check current state, exact IDs, actor and supplied evidence.",
    "storage": "Check the database, file paths and available space.",
    "checkpoint": "Committed without a confirmed checkpoint. Inspect before retry.",
    "internal": "Unexpected failure. Inspect state before retry.",
}


def describe():
    return {"cli": PROTOCOL, "provider": providers.PROTOCOL, "receipt": providers.RECEIPT,
            "extension": providers.EXTENSION, "errors": ERRORS, "authorized": False,
            "schema": 11, "restore": [1, 11], "capabilities": list(providers.CAPS)}


def explain(db, task):
    row = db.execute("SELECT stage,held,claim FROM tasks WHERE id=?", (task,)).fetchone()
    require(row, "Unknown task")
    reasons = []
    for code, sql in (
        ("held", "SELECT id FROM tasks WHERE held AND id=?"),
        ("scope", "SELECT id FROM suspended WHERE id=?"),
        ("resource", "SELECT task FROM busy WHERE task=?"),
        ("obsolete", "SELECT task FROM obsolete WHERE task=?"),
        ("source", "SELECT task FROM source_history WHERE latest AND superseded AND task=?"),
        ("decision", "SELECT id FROM tasks WHERE stage NOT IN ('open','accepted','done') AND id=?"),
        ("dependency", "SELECT DISTINCT origin FROM task_blocks WHERE task=? AND origin!=task ORDER BY origin"),
    ):
        reasons.extend({"code": code, "task": origin} for origin, in db.execute(sql, (task,)))
    return {"task": task, "stage": row["stage"], "claimed": bool(row["claim"]),
            "paused": bool(db.execute("SELECT paused FROM policy").fetchone()[0]),
            "reasons": reasons, "authorized": False}


def invoke(root, argv, parser, execute, version):
    """One JSON response. Never serialize exception text or echo raw arguments."""
    base = {"protocol": PROTOCOL, "version": version, "command": None, "authorized": False}

    def fail(code, committed=None, **details):
        return (2 if code == "checkpoint" else 1,
                dict(base, ok=False, error={"code": code, "message": ERRORS[code]},
                     committed=committed, **details))

    if argv[:2] != ["--protocol", PROTOCOL]:
        return fail("protocol", False)
    try:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            try:
                args = parser().parse_args(argv[2:])
            except (SystemExit, ValueError):
                return fail("usage", False)
        base["command"] = args.command
        result = execute(root, args)
        return 0, dict(base, ok=True, result=result)
    except lifecycle.CommittedError as err:
        return fail("checkpoint", True, snapshot=False, key=err.key, result=err.result)
    except (ValueError, OverflowError, RecursionError):
        return fail("rejected")
    except (OSError, sqlite3.Error):
        return fail("storage")
    except Exception:
        return fail("internal")
