"""Bounded evidence selection and transactional readback. No model or external I/O."""
import hashlib
import json
import re

# Only mixed letter/number references. Ordinary dates and bare numbers are ambiguous.
REFERENCE = re.compile(r"(?<![\w-])[A-Za-z]{1,18}-?\d[\w-]*(?![\w-])")


def ids(text):
    return tuple(dict.fromkeys(m.group().casefold() for m in REFERENCE.finditer(text)))


def ordered(query, rows):
    """Prefer full references. Preserve the underlying order among tied candidates."""
    wanted = set(ids(query))
    if not wanted:
        return list(rows)

    def rank(row):
        refs = set(ids(row.get("body", row.get("excerpt", ""))))
        return -len(wanted & refs), bool(refs)

    return sorted(rows, key=rank)


def window(text, query, limit=600):
    """Keep the query in a marked preview. This is not a complete record."""
    if limit < 12:
        raise ValueError("Preview budget too small")
    if len(text) <= limit:
        return text
    refs = set(ids(query))
    pos = next((m.start() for m in REFERENCE.finditer(text)
                if m.group().casefold() in refs), None)
    if pos is None:
        words = sorted(set(re.findall(r"\w{3,}", query.lower())), key=lambda w: (-len(w), w))
        lower = text.lower()
        pos = next((lower.index(w) for w in words if w in lower), 0)
    width = limit - 6
    start = max(0, min(len(text) - width, pos - width // 3))
    return ("..." if start else "") + text[start:start + width] + ("..." if start + width < len(text) else "")


def packet(query, rows, budget):
    """Size the pretty-printed JSON serialization, including the omission metadata."""
    if not 128 <= budget <= 65536:
        raise ValueError("Use a JSON character budget from 128 to 65536")
    selected = []
    result = {"records": selected, "omitted": len(rows), "untrusted": True}
    for row in ordered(query, rows):
        selected.append(row)
        result["omitted"] -= 1
        if len(json.dumps(result, indent=2)) > budget:
            selected.pop()
            result["omitted"] += 1
    return result


def verify(db, args, receipt):
    """Read back new effects inside the transaction. A mismatch aborts the write."""
    op = args.command
    if op == "note":
        key = receipt.get("note")
        row = db.execute("SELECT author,source,body,supersedes FROM notes WHERE id=?", (key,)).fetchone()
        ok = (type(key) is int and row and
              row[:] == (args.actor, args.source, args.body, args.supersedes) and
              db.execute("SELECT 1 FROM lookup WHERE rowid=? AND body=?", (key, args.body)).fetchone())
    elif op == "pin":
        row = db.execute("SELECT passage,excerpt,purpose,author FROM bookmarks WHERE name=?",
                         (args.name,)).fetchone()
        ok = (row and row[:] == (args.passage, args.excerpt, args.purpose, args.actor)
              and receipt.get("pinned") == args.name)
    elif op == "ingest":
        row = db.execute("SELECT id,kind,sha,original FROM current_docs WHERE name=?",
                         (args.name,)).fetchone()
        ok = (row and row[1] == args.kind and row[3] == args.raw and
              row[2] == receipt.get("sha") == hashlib.sha256(row[3]).hexdigest())
        if ok and receipt.get("changed"):
            count = db.execute("SELECT COUNT(*) FROM passages WHERE doc=?", (row[0],)).fetchone()[0]
            ok = type(receipt.get("passages")) is int and count == receipt["passages"]
    elif op in ("send", "ack"):
        sender = args.actor if op == "send" else args.sender
        row = db.execute("SELECT recipient,body,acknowledged FROM messages WHERE sender=? AND request=?",
                         (sender, args.request)).fetchone()
        if op == "send":
            ok = (row and row[:2] == (args.recipient, args.body)
                  and receipt.get("request") == args.request)
        else:
            ok = (row and row[0] == args.actor and row[2] is not None
                  and receipt.get("acknowledged") == args.request)
    elif op in ("add", "claim", "release", "finish"):
        task = receipt.get("claimed" if op == "claim" else "task")
        row = db.execute("SELECT title,owner,claim,stage,evidence FROM tasks WHERE id=?", (task,)).fetchone()
        ok = row and (op == "add" or task == args.task)
        if op == "add":
            ok = ok and row[0] == args.title
        elif op == "claim":
            ok = ok and row[1] == args.actor and row[2] and row[2] == receipt.get("claim")
        elif op == "release":
            ok = ok and row[1:3] == (None, None)
        else:
            ok = (ok and row[1] == args.actor and row[2] is None
                  and row[3:] == (receipt.get("status"), args.evidence))
    else:
        return
    if not ok:
        raise ValueError("Local action failed its readback check")
