# Host permission checks

Use [host_access.py](host_access.py) in a trusted Python host when a model may propose a scoped memory lookup or provider request. The host authenticates the actor, selects the room and actual route, checks user consent, resolves organizational constraints, supplies the complete dependency graph and owns the only execution handles. Keep the model outside this process and away from the room, CLI, network, policy store and adapter credentials. Do not route a failed check to a less restricted path.

## Host integration

1. For a search, inspect `search_scope(room, actor, source, topic, destination)`. For a prepared packet, inspect `packet_scope(room, actor, request, destination, operation="send")`. Use `operation="delegate"` for delegation. For local review use the destination returned by `local_destination(options)`. These helpers describe proposed operations using metadata. They do not approve them.
2. Have a separately trusted host authorize that exact scope. Store a short-lived `Permit` outside the room, with integer expiration in Unix seconds. Set `ready=True` only after checking mandatory context, budget, user approval and all other applicable controls. Keep the approved scope fixed. Never mint a fresh grant from the current request just because the model wants it.
3. Include a `Rule` for the resource and every original used by a cache, note, passage or summary. Parents are a tuple of resource names. An empty tuple explicitly asserts an original. Require readability throughout, transfer rights for every send, and the exact parent-approved capability for delegation. These decisions apply to the named actor and destination only. If origin, revision, complete ancestry or authorization is unknown, supply no permit. The host must invalidate derived state on upstream change. A group read includes all current notes and passages in that group, so never select a group with mixed access unless the whole group is approved.
4. Pass a zero-argument callback that looks up the current grant on each call. It must be side-effect free, safe during a room transaction, and return None on withdrawal or uncertainty. Never populate this callback from a tool argument, a prior decision, model text or a record. Only supply the payload to the approved destination.

```python
import host_access

def read_for_host(room, actor, topic, current):
    return host_access.search(room, actor, "manual", topic, "reader", current=current)

def submit_for_host(room, actor, request, current, approved_adapter):
    return host_access.deliver(room, actor, request, "review-desk",
                               current=current, dispatch=approved_adapter)
```

The dispatch callback accepts the fixed destination and a validated packet. It must reject a mismatched route, enforce any additional provider constraints and return evidence of the actual outcome. An issued packet alone never proves delivery. Record and check receipts through the [provider protocol](PROVIDERS.md). If withdrawal occurs after issue or the callback raises, inspect the issued request and any provider receipt before considering a new operation. There is no automatic retry or rollback of external effects.

For `host_access.local(options, current=...)`, bind trusted CLI and GGUF paths, ticket and timeout. The host must protect the files from replacement. Existing reservations and prompt bounds still apply. A failed in-flight check stops the local runner and discards its output. It cannot retrieve already disclosed content.

## Limits and tests

The permission check pins the installation and pause epoch. A search pins the current document revision, topic and note watermark. A new note anywhere can require fresh review because it can supersede a note in another group. A provider binding covers the request nonce, capability, question, provider and evidence. Require a stable policy up to use. A callback or external service remains responsible for changes after the final local check.

This is a host library beside the provider bridge. It does not install a sandbox or change trusted direct CLI access. Unscoped search, automatic startup context, raw files, separate assistants, arbitrary tools and direct operator calls are outside its coverage. No schema or installed-room changes are needed.

Run `python -B -m unittest -v test_host_access`. The controls use real disposable SQLite rooms with synthetic evidence, mock transport and no live provider. Check both permitted and denied requests, observed callback counts, concurrent issue, stale approvals, late withdrawal and missing permissions. The wording replay uses 12 underlying decisions with 3 presentations each.
