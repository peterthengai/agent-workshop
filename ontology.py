"""Host-defined evidence vocabulary and scoped projection for structured data."""
import json

from answer_checks import fields, identifiers, name, require, resolve_fields, scalar

VERSION = "aw.ontology/1"
TYPES = {"boolean": bool, "integer": int, "text": str, "link": str, "receipt": bool}


def _entity(value, types):
    name(value)
    kind, _, key = value.partition(":")
    require(kind in types and key and ":" not in key)
    name(key)
    return kind


def validate(schema):
    """Validate a complete domain definition without evaluating extensions."""
    fields(schema, "version", "types")
    types = schema["types"]
    require(schema["version"] == VERSION and type(types) is dict and 0 < len(types) <= 64)
    for kind, properties in types.items():
        require(":" not in name(kind) and type(properties) is dict and len(properties) <= 256)
        for key, spec in properties.items():
            name(key)
            require(type(spec) is dict)
            tag = spec.get("type")
            if tag == "link":
                fields(spec, "type", "sources", "to")
            else:
                fields(spec, "type", "sources")
            require(type(tag) is str and tag in TYPES and identifiers(spec["sources"]))
            if tag == "link":
                require(name(spec["to"]) in types)
    return types


def project(schema, query):
    """Return only matching record fragments. Never choose a winner between peers."""
    types = validate(schema)
    fields(query, "entity", "fields", "complete", "request", "records")
    kind = _entity(query["entity"], types)
    props = types[kind]
    wanted = identifiers(query["fields"])
    require(wanted and wanted <= props.keys() and type(query["complete"]) is bool)
    request = query["request"]
    if any(props[key]["type"] == "receipt" for key in wanted):
        name(request)
    else:
        require(request is None)
    records = query["records"]
    require(type(records) is dict and len(records) <= 2048)
    # Revisions are local to one entity, property and issuing source.
    latest = {}
    for label, row in records.items():
        name(label)
        fields(row, "entity", "source", "revision", "facts", "receipt")
        _entity(row["entity"], types)
        source = name(row["source"])
        rev, facts, receipt = row["revision"], row["facts"], row["receipt"]
        require(type(rev) is int and 0 <= rev < 10**30 and type(facts) is dict and facts)
        if receipt is not None:
            name(receipt)
        if row["entity"] != query["entity"]:
            continue
        for key in wanted.intersection(facts):
            spec = props[key]
            if source not in spec["sources"]:
                continue
            if spec["type"] == "receipt":
                if receipt != request:
                    continue
            elif receipt is not None:
                continue
            group = key, source
            if group not in latest or rev > latest[group][0]:
                latest[group] = rev, []
            if rev == latest[group][0]:
                latest[group][1].append(label)
    selected = {}
    if query["complete"]:
        for (key, _), (_, labels) in latest.items():
            spec = props[key]
            for label in labels:
                row = records[label]
                value = scalar(row["facts"][key])
                if value is not None:
                    require(type(value) is TYPES[spec["type"]])
                    if spec["type"] == "link":
                        require(_entity(value, types) == spec["to"])
                if label not in selected:
                    selected[label] = dict(row, facts={})
                selected[label]["facts"][key] = value
    return {k: selected[k] for k in records if k in selected}


def resolve(schema, query, candidate=None):
    """Resolve a typed view with stable citations and optional independent comparison."""
    return _resolve_view(schema, query, project(schema, query), candidate)


def _resolve_view(schema, query, records, candidate):
    """Internal only. Records must be a projection from this exact query."""
    ref = query["entity"]
    props = schema["types"][ref.partition(":")[0]]
    tags = {"link": "text", "receipt": "boolean"}
    requested = {}
    for key in query["fields"]:
        tag = props[key]["type"]
        requested[key] = tags.get(tag, tag)
    rows = [{"source": label, "body": json.dumps({"ref": ref, "facts": row["facts"]})}
            for label, row in records.items()]
    return resolve_fields(dict(reference=ref, rows=rows, complete=query["complete"],
                               fields=requested), candidate)
