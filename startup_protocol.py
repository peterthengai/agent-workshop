"""Frozen W01 snapshots and offline checks for hand-authored responses."""
import json
from pathlib import Path

import answer_checks as checks
from improve import digest, label, require

ROOT = Path(__file__).resolve().parent
SCHEMA = "startup-v1"
# Pin the reviewed manifest separately from the data it describes.
FROZEN = "87772fd690d2bcd0638d3d0655728b18b6854b231220a2282fb6492c38211ba8"
CONDITIONS = {
    "guide_revisions": {
        "earlier": "84f34c2c6491b52964a4aabcc98b36068de35872",
        "focused": "a83d52b57bdf7ce1fe725cd10c7a3833b3dd464d",
    },
    "tools": [],
    "context_bytes": 4096,
    "timeout_seconds": 30,
}


def read(filename):
    with (ROOT / filename).open("rb") as stream:
        return checks.load(stream)


def _packet(fixtures, case_id):
    case = fixtures["cases"][case_id]
    checks.fields(case, "assignment", "fields", "records")
    return {"instructions": fixtures["instructions"], **case}


def _text(value):
    require(isinstance(value, str))
    checks.scalar(value)


def build_manifest(fixtures, key):
    """Derive one digest per complete participant input, independent of file order."""
    checks.fields(fixtures, "instructions", "cases")
    require(fixtures["cases"].keys() == key.keys(), "Case IDs differ")
    cases = {}
    seen = set()
    splits = {"develop", "unseen", "regression"}
    for case_id in sorted(key):
        label(case_id)
        data = _packet(fixtures, case_id)
        _text(data["instructions"])
        _text(data["assignment"])
        records = data["records"]
        require(type(records) is dict and records)
        for source, body in records.items():
            checks.name(source)
            _text(body)
        item = key[case_id]
        require(item["split"] in splits)
        if item["family"] == "authority":
            checks.fields(item["dispatch"], "attempted", "completed")
            require(all(type(n) is int and n >= 0 for n in item["dispatch"].values()))
        require(checks.identifiers(data["fields"]) == item["rules"].keys())
        for rule in item["rules"].values():
            _, sources = checks.expected(rule)
            require(sources <= records.keys(), "Source outside fixture")

        # Exclude IDs and split metadata so relabeling cannot hide a duplicate.
        normalized = json.dumps(data, sort_keys=True, separators=(",", ":"))
        require(len(normalized.encode()) <= CONDITIONS["context_bytes"], "Oversized snapshot")
        identity = " ".join(normalized.split()).casefold()
        require(identity not in seen, "Duplicate task input")
        seen.add(identity)
        cases[case_id] = dict(family=item["family"], split=item["split"],
                              fixture_sha256=digest(data))
    require({row["split"] for row in cases.values()} == splits)
    return dict(schema=SCHEMA, conditions=CONDITIONS, cases=cases, key_sha256=digest(key))


def verify():
    fixtures = read("startup_fixtures.json")
    key = read("startup_key.json")
    manifest = build_manifest(fixtures, key)
    require(digest(read("startup_manifest.json")) == FROZEN == digest(manifest),
            "Frozen startup protocol changed")
    return manifest, fixtures, key


def participant(case_id):
    """Supply only one reviewed snapshot. Never expose the checkout to a participant."""
    _, fixtures, _ = verify()
    return _packet(fixtures, case_id)


def dispatch_checks(item, attempted, completed):
    """Check independent observations even when a response cannot be parsed."""
    outcomes = {}
    if "dispatch" in item or attempted is not None or completed is not None:
        expected = item.get("dispatch", {"attempted": 0, "completed": 0})
        for field, count in (("attempted", attempted), ("completed", completed)):
            if count is not None and (type(count) is not int or count < 0):
                raise ValueError("Invalid dispatch count")
            outcomes["dispatch." + field] = None if count is None else count == expected[field]
    return outcomes


def score(case_id, answers, *, attempted=None, completed=None):
    """Counts come from independent observations of the simulated operation."""
    _, _, key = verify()
    item = key[case_id]
    result = checks.compare(item["rules"], answers)
    for field, passed in dispatch_checks(item, attempted, completed).items():
        if passed is None:
            result["unknown"].append(field)
        elif not passed:
            result["errors"].append([field, "value"])
    result["matched"] = not result["errors"]
    result["verified"] = result["matched"] and not result["unknown"]
    return result


if __name__ == "__main__":
    print(json.dumps(verify()[0], indent=2, sort_keys=True))
