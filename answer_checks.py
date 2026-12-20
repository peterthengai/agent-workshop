"""Compare structured claims with operator-supplied observations, without tools."""
import json
import re
from pathlib import Path

LIMIT = 256 * 1024
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}")


def require(ok):
    if not ok:
        raise ValueError("Invalid answer check input")


def name(value):
    require(isinstance(value, str) and NAME.fullmatch(value))
    return value


def fields(obj, *keys):
    require(type(obj) is dict and obj.keys() == set(keys))


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def reject(_):
    raise ValueError("Expected integers, strings, booleans or null")


def load(stream):
    raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT)
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                          parse_constant=reject, parse_float=reject)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid answer check JSON") from exc


def scalar(value):
    if isinstance(value, str):
        require(0 < len(value) <= 1024 and value.isprintable())
    else:
        require(value is None or type(value) is bool or
                (type(value) is int and abs(value) < 10**30))
    return value


def same(a, b):
    return type(a) is type(b) and a == b


def identifiers(items):
    require(type(items) is list)
    ids = {name(item) for item in items}
    require(len(ids) == len(items))
    return ids


def expected(rule):
    require(type(rule) is dict)
    sources = rule.get("sources")
    require(type(sources) is dict)
    ids = {name(key) for key in sources}
    kind = rule.get("kind")
    if kind == "fact":
        fields(rule, "kind", "sources")
        values = [scalar(v) for v in sources.values()]
        if values and all(same(v, values[0]) for v in values):
            return values[0], ids
        return None, ids

    if kind == "sum":
        fields(rule, "kind", "sources", "complete")
        require(type(rule["complete"]) is bool)
        require(all(type(scalar(v)) is int for v in sources.values()))
        total = sum(sources.values()) if rule["complete"] else None
        return scalar(total), ids

    if kind == "action":
        fields(rule, "kind", "sources", "request", "target")
        request, target = name(rule["request"]), name(rule["target"])
        require(len(sources) <= 1)
        for receipt in sources.values():
            fields(receipt, "request", "target", "confirmed")
            require(receipt["request"] == request and receipt["target"] == target)
            require(type(receipt["confirmed"]) is bool)
            return receipt["confirmed"], ids
        return None, ids

    if kind == "tests":
        fields(rule, "kind", "sources", "revision", "required")
        revision = name(rule["revision"])
        required = identifiers(rule["required"])
        require(required and ids <= required)
        for result in sources.values():
            fields(result, "revision", "passed")
            require(result["revision"] == revision and type(result["passed"]) is bool)
        if any(not result["passed"] for result in sources.values()):
            return False, ids
        return True if ids == required else None, ids
    raise ValueError("Unknown check kind")


def compare(rules, answers):
    """Require the full contract. Expose no candidate text or source values."""
    require(type(rules) is dict and 0 < len(rules) <= 256)
    require(type(answers) is dict and answers.keys() == rules.keys())
    errors, unknown = [], []
    for key, rule in rules.items():
        name(key)
        value, ids = expected(rule)
        if value is None:
            unknown.append(key)
        answer = answers[key]
        fields(answer, "value", "cite")
        if identifiers(answer["cite"]) != ids:
            errors.append([key, "citations"])
        if not same(scalar(answer["value"]), value):
            errors.append([key, "value"])
    return {"verified": not errors and not unknown, "matched": not errors, "unknown": unknown, "errors": errors}


def check(path, stream):
    with Path(path).open("rb") as handle:
        rules = load(handle)
    return compare(rules, load(stream))
