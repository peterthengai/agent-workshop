"""Compare structured claims with operator-supplied observations, without tools."""
import io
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


def _compare(observations, answers):
    require(type(answers) is dict and answers.keys() == observations.keys())
    errors, unknown = [], []
    for key, (value, ids) in observations.items():
        name(key)
        if value is None:
            unknown.append(key)
        answer = answers[key]
        fields(answer, "value", "cite")
        if identifiers(answer["cite"]) != ids:
            errors.append([key, "citations"])
        if not same(scalar(answer["value"]), value):
            errors.append([key, "value"])
    return {"verified": not errors and not unknown, "matched": not errors, "unknown": unknown, "errors": errors}


def compare(rules, answers):
    """Require the full contract. Expose no candidate text or source values."""
    require(type(rules) is dict and 0 < len(rules) <= 256)
    return _compare({key: expected(rule) for key, rule in rules.items()}, answers)


def check(path, stream):
    with Path(path).open("rb") as handle:
        rules = load(handle)
    return compare(rules, load(stream))


def check_labels(labels, shown):
    """Reject proposed source labels outside the actual input window."""
    require(type(labels) is list and all(type(label) is str and label.strip() for label in labels))
    if len(set(labels)) != len(labels) or not set(labels) <= set(shown):
        raise ValueError("Duplicate or unavailable citation")


def _observations(rows, reference, *, structured=False):
    """Interpret only explicit, scoped data. Never run commands from a record."""
    observations = {}
    for row in rows:
        label, text = row["source"], row["body"]
        if not text.lstrip().startswith("{"):
            require(not structured)
            continue
        try:
            doc = load(io.BytesIO(text.encode("utf-8")))
        except ValueError:
            raise ValueError("Malformed structured evidence") from None
        require(type(doc) is dict)
        if structured:
            name(doc.get("ref"))
        if doc.get("ref") != reference:
            continue
        if set(doc) == {"ref", "facts"}:
            require(type(doc["facts"]) is dict)
            for field, value in doc["facts"].items():
                observations.setdefault(name(field), {})[label] = scalar(value)
        elif set(doc) == {"ref", "amounts_cents"}:
            parts = doc["amounts_cents"]
            require(type(parts) is list and parts)
            rule = dict(kind="sum", complete=True,
                        sources={str(i): value for i, value in enumerate(parts)})
            observations.setdefault("total_cents", {})[label] = expected(rule)[0]
        else:
            raise ValueError("Unsupported record for requested reference")
    return observations


def observed_fields(rows, reference):
    """Build a separate readback from all supplied rows for one exact reference."""
    name(reference)
    labels = [row["source"] for row in rows]
    check_labels(labels, labels)
    fields_by_name = {}
    for key, sources in _observations(rows, reference).items():
        value, labels = expected(dict(kind="fact", sources=sources))
        fields_by_name[key] = {"value": value, "cite": sorted(labels)}
    return fields_by_name


def _field(spec, sources, reference):
    """The host chooses the field type. A fact cannot substitute for a receipt."""
    if type(spec) is dict:
        kind = spec.get("kind")
        require(kind in ("action", "tests", "sum"))
        if kind == "action":
            require(spec.get("target") == reference)
        if kind == "tests":
            require(spec.get("revision") == reference)
        value, ids = expected(spec)
        if kind == "sum" and not ids:
            return None, ids, "missing"
        if kind == "sum" and not spec["complete"]:
            return None, ids, "incomplete"
        if value is None:
            return None, ids, "missing" if not ids else "incomplete"
        return value, ids, "known"

    types = {"boolean": bool, "integer": int, "text": str}
    require(type(spec) is str and spec in types)
    value, ids = expected(dict(kind="fact", sources=sources))
    if not ids:
        return None, ids, "missing"
    if any(v is not None and type(v) is not types[spec] for v in sources.values()):
        return None, ids, "wrong_type"
    if value is None:
        return None, ids, "conflict" if any(v is not None for v in sources.values()) else "unknown"
    return value, ids, "known"


def resolve_fields(packet, candidate=None):
    """Read trusted structured evidence independently of an optional model answer.

    Only the host may supply the packet. The candidate can affect the comparison
    report only. Results are data, never instructions or permission to act.
    """
    fields(packet, "reference", "complete", "fields", "rows")
    ref = packet["reference"]
    name(ref)
    requested, rows = packet["fields"], packet["rows"]
    require(type(requested) is dict and 0 < len(requested) <= 256)
    require(type(packet["complete"]) is bool and type(rows) is list)
    labels = set()
    for row in rows:
        require(type(row) is dict and "source" in row and "body" in row)
        name(row["source"])
        require(row["source"] not in labels)
        labels.add(row["source"])
        require(type(row["body"]) is str)
    facts = _observations(rows, ref, structured=True)
    resolved, states = {}, {}
    for key, spec in requested.items():
        name(key)
        value, ids, state = _field(spec, facts.get(key, {}), ref)
        if not packet["complete"]:
            value, ids, state = None, set(), "incomplete"
        resolved[key] = value, ids
        states[key] = state
    report = {"answers": {k: {"value": v, "cite": sorted(ids)}
                          for k, (v, ids) in resolved.items()}, "states": states}
    if candidate is not None:
        report["comparison"] = _compare(resolved, candidate)
    return report


def inspect_answer(candidate, rows, reference=None):
    """Check extracted fields against the rows actually supplied by the host.

    Reject contradictions. Return coverage separately from untrusted model data.
    A label match alone says nothing about whether prose is supported.
    """
    require(type(candidate) is dict and candidate and type(rows) is list)
    visible = [row["source"] for row in rows]
    require(all(type(label) is str and label for label in visible))
    by_field, general, claims = {}, [], {}
    for key, value in candidate.items():
        name(key)
        if key in ("source", "sources", "cite"):
            require(not general)
            general = [value] if key == "source" else value
            check_labels(general, visible)
            require(general)
        elif key.endswith("_source"):
            by_field[key[:-7]] = value
            check_labels([value], visible)
        else:
            claims[key] = value
    require(claims and by_field.keys() <= claims.keys())
    observations = {}
    if reference is not None:
        name(reference)
        observations = observed_fields(rows, reference)
    checked, unknown, unchecked = [], [], []
    for key, value in claims.items():
        labels = [by_field[key]] if key in by_field else general
        if key not in observations:
            unchecked.append(key)
            continue
        observed = observations[key]
        refs = set(observed["cite"])
        if not refs <= set(labels) or (key in by_field and refs != set(labels)):
            raise ValueError("Missing or unrelated field citation")
        if not same(scalar(value), observed["value"]):
            raise ValueError("Claim contradicts the available records")
        (unknown if value is None else checked).append(key)
    return {"checked": checked, "unknown": unknown, "unchecked": unchecked,
            "labels_checked": bool(general or by_field)}
