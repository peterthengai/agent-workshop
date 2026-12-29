"""Host-side permissions for scoped reads and one-shot provider handoffs.

The host owns the room, caller identity, destination, policy reader and dispatch
function. No part of the policy is decoded from model input or room content.
"""
from contextlib import contextmanager, closing
from dataclasses import dataclass
from pathlib import Path
import sqlite3
import time

import aw
import providers
import recall


class Denied(PermissionError):
    """A check failed. Do not fall back to a less restricted operation."""


def require(condition):
    if not condition:
        raise Denied("Current host permission required")


def label(value):
    return (type(value) is str and 0 < len(value) <= 256 and value == value.strip()
            and value.isprintable())


@dataclass(frozen=True)
class Scope:
    installation: str
    epoch: int
    actor: str
    operation: str
    resource: str
    destination: str
    capability: str
    binding: str


@dataclass(frozen=True)
class Rule:
    """Every resource must explicitly declare dependencies, including empty leaves."""
    resource: str
    parents: tuple[str, ...]
    readable: bool
    transferable: bool = False
    delegated: tuple[str, ...] = ()


@dataclass(frozen=True)
class Permit:
    scope: Scope
    expires: int
    rules: tuple[Rule, ...]
    withdrawn: tuple[str, ...] = ()
    ready: bool = False


def _names(values):
    return (type(values) is tuple and len(values) <= 128
            and all(label(v) for v in values) and len(set(values)) == len(values))


def check(scope, policy):
    """Return only on success. Deny missing, stale, contradictory or oversized state."""
    require(type(scope) is Scope and type(policy) is Permit and policy.ready is True)
    require(type(policy.scope) is Scope and type(policy.scope.epoch) is int)
    require(type(scope.epoch) is int and scope.epoch >= 0 and policy.scope == scope)
    require(all(label(v) for v in (scope.installation, scope.actor, scope.operation,
                                   scope.resource, scope.destination, scope.capability, scope.binding)))
    require(scope.operation in ("read", "send", "delegate"))
    require(type(policy.expires) is int and time.time() < policy.expires)
    require(type(policy.rules) is tuple and 0 < len(policy.rules) <= 128 and _names(policy.withdrawn))
    index = {}
    for rule in policy.rules:
        require(type(rule) is Rule and label(rule.resource) and rule.resource not in index)
        require(_names(rule.parents) and _names(rule.delegated))
        require(type(rule.readable) is bool and type(rule.transferable) is bool)
        index[rule.resource] = rule
    seen = set()
    stack = set()

    def visit(key):
        require(key in index and key not in stack and key not in policy.withdrawn)
        if key in seen:
            return
        r = index[key]
        require(r.readable)
        if scope.operation != "read":
            require(r.transferable)
        if scope.operation == "delegate":
            require(scope.capability in r.delegated)
        stack.add(key)
        for parent in r.parents:
            visit(parent)
        stack.remove(key)
        seen.add(key)

    visit(scope.resource)
    require(len(seen) == len(index))


class Gate:
    """One operation. The trusted zero-argument reader must return fresh host state."""
    def __init__(self, current):
        self.current = current
        self.initial = None

    def verify(self, scope):
        try:
            policy = self.current()
        except Exception:
            raise Denied("Host policy unavailable") from None
        check(scope, policy)
        if self.initial is None:
            self.initial = policy
        require(self.initial == policy)


@contextmanager
def _room(root):
    path = Path(root).resolve(strict=True) / aw.DB
    require(path.resolve(strict=True) == path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        yield db


def _identity(db):
    require(db.execute("PRAGMA user_version").fetchone()[0] == 11)
    row = db.execute("SELECT installation.id,policy.epoch FROM installation,policy WHERE paused=0").fetchall()
    require(len(row) == 1)
    return tuple(row[0])


def _group(db, actor, source, topic, destination):
    require(all(label(v) for v in (actor, source, topic, destination)) and len(topic) <= 120)
    identity = _identity(db)
    doc = db.execute("SELECT id,sha FROM current_docs WHERE name=?", (source,)).fetchone()
    # Supersession by a note in another group can change this group's visible results.
    watermark = db.execute("SELECT coalesce(max(id),0) FROM notes").fetchone()[0]
    binding = providers.digest([topic, list(doc) if doc else None, watermark])
    return Scope(*identity, actor, "read", source, destination, "search", binding)


def search_scope(room, actor, source, topic, destination):
    """Metadata for independent host review. Inspecting scope grants nothing."""
    with _room(room) as db:
        return _group(db, actor, source, topic, destination)


def search(room, actor, source, topic, destination, *, current):
    """Read just the authorized group. Never fall back to a global search."""
    gate = Gate(current)
    with _room(room) as db:
        gate.verify(_group(db, actor, source, topic, destination))
        packet = providers.canonical(dict(protocol=recall.PROTOCOL, op="search",
                                          source_group=source, topic=topic))
        result = recall.query(db, packet)
    gate.verify(search_scope(room, actor, source, topic, destination))
    return result


def _scope(db, actor, request, destination, operation, state):
    require(operation in ("send", "delegate") and label(destination) and label(request) and label(actor))
    identity = _identity(db)
    row = db.execute("""SELECT b.provider,b.capability,b.digest,d.name
                        FROM packet_status b JOIN passages p ON b.passage=p.id
                        JOIN current_docs d ON p.doc=d.id
                        WHERE b.id=? AND b.actor=? AND b.state=? AND NOT b.stale AND NOT b.interrupted""",
                     (request, actor, state)).fetchone()
    require(row is not None)
    # Packet digest covers question, nonce, request, provider, passage and source revision.
    return Scope(*identity, actor, operation, row[3], destination, row[1], row[2])


def packet_scope(room, actor, request, destination, *, operation="send"):
    """Return a binding for a prepared packet without loading the passage body."""
    with _room(room) as db:
        return _scope(db, actor, request, destination, operation, "prepared")


class Handoff:
    def __init__(self, room, actor, request, destination, operation, current):
        self.room = room
        self.actor = actor
        self.request = request
        self.destination = destination
        self.operation = operation
        self.gate = Gate(current)

    def verify(self, db, state):
        scope = _scope(db, self.actor, self.request, self.destination, self.operation, state)
        self.gate.verify(scope)

    def guard(self, state):
        with _room(self.room) as db:
            self.verify(db, state)

    def preview_local(self):
        with _room(self.room) as db:
            self.verify(db, "prepared")
            row = db.execute("SELECT * FROM packet_status WHERE id=?", (self.request,)).fetchone()
            require(row["provider"] == "local")
            return {"payload": providers.envelope(db, row), "digest": row["digest"]}

    def issue(self):
        self.guard("prepared")
        args = aw.parser().parse_args(["--actor", self.actor, "issue", self.request])
        # Only Python host code can supply this hook. The CLI parser has no grant option.
        args.before_issue = lambda db: self.verify(db, "prepared")
        packet = aw.execute_parsed(self.room, args)
        require(packet["digest"] == self.gate.initial.scope.binding)
        self.guard("issued")
        return packet


def deliver(room, actor, request, destination, *, current, dispatch, operation="send"):
    """Invoke a trusted destination adapter once. Never retry uncertain delivery."""
    require(callable(dispatch))
    handoff = Handoff(room, actor, request, destination, operation, current)
    packet = handoff.issue()
    return dispatch(destination, packet)


def local_destination(options):
    """The host supplies trusted, immutable runtime and model files."""
    return "local." + providers.digest([str(options.cli.resolve(strict=True)),
                                        str(options.model.resolve(strict=True)),
                                        options.ticket, options.timeout])


def local(options, *, current):
    """Run a host-selected offline model, rechecking permission during generation."""
    from types import SimpleNamespace
    import provider_io
    fixed = SimpleNamespace(room=options.room.resolve(strict=True), actor=options.actor,
                            request=options.request, ticket=options.ticket, timeout=options.timeout,
                            cli=options.cli.resolve(strict=True), model=options.model.resolve(strict=True))
    handoff = Handoff(fixed.room, fixed.actor, fixed.request, local_destination(fixed), "send", current)
    handoff.guard("prepared")
    return provider_io._local(fixed, handoff)
