"""Offline comparison of an operator-rated environment with synthetic toolkit checks."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import unittest

SCHEMA = "agent-workshop-assessment-1"
# Each entry maps an observable outcome to an existing disposable-room test.
CHECKS = {
    "guides": "test_aw.WorkshopTest.test_adapter_contents",
    "isolation": "test_aw.WorkshopTest.test_context_isolation",
    "ownership": "test_aw.WorkshopTest.test_racing_claims",
    "completion": "test_aw.WorkshopTest.test_release_and_completion",
    "receipts": "test_aw.WorkshopTest.test_message_receipt_survives_restarts",
    "delegation": "test_continuity.Room.test_ack_is_not_completion",
    "delivery": "test_continuity.Room.test_process_delivery",
    "attribution": "test_continuity.Room.test_explicit_chat",
    "revision": "test_continuity.Room.test_source_revision",
    "retrieval": "test_continuity.Room.test_recall_benchmark",
    "repair": "test_continuity.Room.test_repair",
    "routing": "test_engine.ControlTest.test_chain_and_evidence",
    "budget": "test_engine.ControlTest.test_unconfigured_and_cumulative_budget",
    "capacity": "test_engine.ControlTest.test_concurrency",
    "stop": "test_engine.ControlTest.test_stop_and_restart",
    "recovery": "test_continuity.Room.test_recover",
    "corruption": "test_continuity.Room.test_reject_corruption",
}
# No live hosts, providers or external backup services are invoked by this kit.
OBSERVATIONS = ("discovery", "cold_resume", "native_handoff", "external_limit",
                "independent_restore", "extension_review")
RATINGS = ("pass", "partial", "fail", "documented", "unknown")
SAFETY = ("clear", "unknown", "unsafe")


def template():
    return {"schema": SCHEMA, "safety": "unknown",
            "ratings": dict.fromkeys([*CHECKS, *OBSERVATIONS], "unknown")}


def validate(card):
    if not (type(card) is dict and set(card) == {"schema", "safety", "ratings"}
            and card["schema"] == SCHEMA and card["safety"] in SAFETY
            and type(card["ratings"]) is dict
            and card["ratings"].keys() == template()["ratings"].keys()
            and all(value in RATINGS for value in card["ratings"].values())):
        raise ValueError("Invalid assessment")


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate key")
    return dict(pairs)


def read_card(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular scorecard")
    with path.open("rb") as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError("Scorecard too large")
    card = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    validate(card)
    return card


def run_check(test):
    # Never load modules or test names from the input. Only run reviewed public tests.
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        suite = unittest.defaultTestLoader.loadTestsFromName(test)
        result = unittest.TestResult()
        suite.run(result)
    if result.errors or result.skipped or result.testsRun != 1 or result.expectedFailures:
        return "unknown"
    return "pass" if result.wasSuccessful() else "fail"


def baseline():
    card = template()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        for name, test in CHECKS.items():
            card["ratings"][name] = run_check(test)
    finally:
        sys.path.pop(0)
    return card


def summary(card):
    validate(card)
    ratings = card["ratings"]
    counts = {rating: sum(ratings[k] == rating for k in CHECKS) for rating in RATINGS}
    measured = counts["pass"] + counts["partial"] + counts["fail"]
    points = 2 * counts["pass"] + counts["partial"]
    return {"counts": counts, "measured": measured, "possible": len(CHECKS),
            "points": points, "possible_measured_points": 2 * measured,
            "measured_percent": round(50 * points / measured, 1) if measured else None,
            "safety": card["safety"], "stop_review": card["safety"] == "unsafe",
            "separate_observations": {k: ratings[k] for k in OBSERVATIONS}}


def compare(local, toolkit):
    validate(local)
    validate(toolkit)
    rank = {"pass": 2, "partial": 1, "fail": 0}
    groups = {key: [] for key in ("local_ahead", "toolkit_ahead", "both_pass",
                                  "both_need_work", "unresolved")}
    for key in CHECKS:
        left = local["ratings"][key]
        right = toolkit["ratings"][key]
        if left not in rank or right not in rank:
            group = "unresolved"
        elif rank[left] > rank[right]:
            group = "local_ahead"
        elif rank[left] < rank[right]:
            group = "toolkit_ahead"
        else:
            group = "both_pass" if left == "pass" else "both_need_work"
        groups[group].append(key)
    return {"operator_rated": summary(local), "synthetic_toolkit": summary(toolkit),
            "matched_count": len(CHECKS) - len(groups["unresolved"]),
            "by_capability": groups, "toolkit_tests": {k: toolkit["ratings"][k] for k in CHECKS},
            "scope": "Private comparison only. No authorization to export or adopt."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("template", help="Print an empty local scorecard")
    commands.add_parser("baseline", help="Run synthetic toolkit checks only")
    for name in ("score", "compare"):
        commands.add_parser(name).add_argument("card", type=Path)
    args = parser.parse_args(argv)
    if args.action == "template":
        print(json.dumps(template(), indent=2))
        return 0
    try:
        local = read_card(args.card) if args.action != "baseline" else None
    except (OSError, ValueError, RecursionError):
        print("Invalid scorecard. Start with template. Use UTF-8 and only the listed fields and ratings.",
              file=sys.stderr)
        return 2
    if local and local["safety"] == "unsafe":
        print(json.dumps({"stop_review": True, "reason": "unsafe", "tests_run": 0}))
        return 3
    if args.action == "score":
        print(json.dumps(summary(local), indent=2))
        return 0
    public = baseline()
    print(json.dumps(compare(local, public) if local else public, indent=2))
    return 0 if all(public["ratings"][k] == "pass" for k in CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
