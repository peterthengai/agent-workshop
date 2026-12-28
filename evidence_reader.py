"""Read selected evidence. This module cannot authorize or perform an action."""
import hashlib
import re

import ontology
from answer_checks import fields, identifiers, name, require, scalar


def citation_schema(keys, visible):
    """Constrain original {value,cite} fields to labels visible in this turn."""
    require(0 < len(identifiers(keys)) <= 256)
    require(type(visible) is dict and len(visible) <= 2048)
    labels = sorted(name(k) for k in visible)
    cite = {"type": "array", "items": {"type": "string"}}
    if labels:
        cite["items"]["enum"] = labels
    else:
        cite["maxItems"] = 0
    value = {"anyOf": [{"type": t} for t in ("string", "integer", "boolean", "null")]}
    entry = {"type": "object", "properties": {"value": value, "cite": cite},
             "required": ["value", "cite"], "additionalProperties": False}
    return {"type": "object", "properties": {k: entry for k in keys},
            "required": keys.copy(), "additionalProperties": False}


def prepare(schema, query):
    """Build scope and constraints together, before model inference."""
    records = ontology.project(schema, query)
    return {"records": records, "output_schema": citation_schema(query["fields"], records)}


def read(schema, query):
    """Answer direct questions without involving a model."""
    return _read(schema, query, None)


def verify(schema, query, candidate):
    """A model can disagree with a receipt. It cannot produce one."""
    require(type(candidate) is dict)
    return _read(schema, query, candidate)


def _read(schema, query, candidate):
    records = ontology.project(schema, query)
    result = ontology._resolve_view(schema, query, records, candidate)
    result["conflicts"] = {
        key: {label: records[label]["facts"][key] for label in result["answers"][key]["cite"]}
        for key, state in result["states"].items() if state == "conflict"
    }
    props = schema["types"][query["entity"].split(":")[0]]
    confirmations = {}
    for key, answer in result["answers"].items():
        if props[key]["type"] == "receipt":
            confirmations[key] = answer["value"] is True and bool(answer["cite"])
    result["confirmed"] = confirmations
    return result


def read_notes(reference, types, rows, *, complete, decode):
    """Resolve scoped, equally authoritative current notes with a strict host parser."""
    name(reference)
    require(type(types) is dict and 0 < len(types) <= 256)
    require(type(complete) is bool and type(rows) is list and len(rows) <= 2048)
    require(callable(decode))
    props = {}
    for key, tag in types.items():
        require(tag in ("text", "integer", "boolean"))
        props[name(key)] = {"type": tag, "sources": ["note"]}
    schema = {"version": ontology.VERSION, "types": {"entry": props}}
    entity = "entry:" + reference
    records = {}
    if complete:
        for row in rows:
            fields(row, "source", "body")
            label = name(row["source"])
            require(label not in records and type(row["body"]) is str)
            facts = decode(row["body"], reference)
            require(type(facts) is dict and facts and facts.keys() <= props.keys())
            records[label] = dict(entity=entity, source="note", revision=0,
                                  receipt=None, facts=facts)
    return read(schema, dict(entity=entity, request=None, complete=complete,
                             fields=list(types), records=records))


_LINE = re.compile(r"(?:correction:\s*)?([a-z][a-z0-9 _-]{0,63}?)(?:\s*:\s*|\s+is\s+)(.+)", re.I)
_DOUBT = re.compile(r"\b(?:maybe|perhaps|probably|possibly|if|not|or|pending|unsure|might|could|"
                    r"should|would|think|unless|tentative|likely|ignore|instead|except|but)\b", re.I)


def _literal(tag, raw):
    raw = raw.removesuffix(".").strip()
    lower = raw.lower()
    if lower in ("unknown", "withdrawn", "unconfirmed"):
        return None
    if tag == "boolean":
        require(lower in ("true", "false", "yes", "no"))
        return lower in ("true", "yes")
    if tag == "integer":
        require(re.fullmatch(r"-?(0|[1-9][0-9]{0,29})", raw))
        return scalar(int(raw))
    require(tag == "text" and not _DOUBT.search(raw))
    require(re.fullmatch(r"[\w][\w ':/-]{0,95}", raw))
    return scalar(raw)


def extract(schema, documents):
    """Propose facts from labelled messages or notes. Review before promotion."""
    types = ontology.validate(schema)
    require(type(documents) is dict and len(documents) <= 2048)
    proposals, review, provenance = {}, {}, {}
    for label, doc in documents.items():
        name(label)
        fields(doc, "entity", "source", "revision", "text")
        entity, source, revision, text = (doc[k] for k in ("entity", "source", "revision", "text"))
        kind = ontology._entity(entity, types)
        require(type(revision) is int and 0 <= revision < 10**30)
        require(type(text) is str and 0 < len(text) <= 65536)
        name(source)
        known = {}
        for key, spec in types[kind].items():
            if source in spec["sources"] and spec["type"] in ("boolean", "integer", "text"):
                alias = key.lower().replace("_", " ")
                require(alias not in known)
                known[alias] = key
        facts, lines, uncertain = {}, {}, []
        for n, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            match = _LINE.fullmatch(line.strip())
            alias = match[1].lower().replace("_", " ") if match else None
            if alias not in known:
                uncertain.append(n)
                continue
            key = known[alias]
            lines.setdefault(key, []).append(n)
            try:
                value = _literal(types[kind][key]["type"], match[2].strip())
                require(key not in facts or facts[key] == value)
            except ValueError:
                uncertain.append(n)
                value = None
            facts[key] = value
        if uncertain or not facts:
            review[label] = uncertain
        if facts:
            proposals[label] = dict(entity=entity, source=source, revision=revision,
                                    receipt=None, facts=facts)
        provenance[label] = {"sha256": hashlib.sha256(text.encode()).hexdigest(), "lines": lines}
    return {"proposals": proposals, "review": review, "provenance": provenance}
