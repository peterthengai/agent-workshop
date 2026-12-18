# Compatibility and deployment limits

## CLI version 1

The legacy command line and Python run function retain their ordinary output.
For machine use put `--protocol aw.cli/1` first. Run discovery from a trusted
checkout. Run room operations from an initialized room.

```sh
python aw.py --protocol aw.cli/1 contract
python aw.py --protocol aw.cli/1 --actor reader explain 1
python aw.py --protocol aw.cli/1 --actor reader startup --budget 4096
```

Read a single ASCII JSON object on stdout. The startup budget covers only
the result body. Account for the envelope separately. Use plain help for
interactive command discovery. A successful example follows.

```json
{"protocol":"aw.cli/1","version":"0.11.0","command":"add","authorized":false,"ok":true,"result":{"task":1}}
```

| Field | Version 1 meaning |
|---|---|
| protocol | Exact string aw.cli/1. Reject unknown major versions. |
| version | Toolkit version string. Database schema is a separate integer. |
| command | Parsed command name or null if parsing failed. |
| authorized | Always false. Local records cannot grant permission. |
| ok | True means the local command returned successfully. Check the actual receipt, stage and holds separately. |
| result | Original command payload on success or the committed operation on checkpoint failure. |
| error | On failure, a stable code and a human hint. Match the code only. |
| committed | On failure, false for rejected syntax or protocol, true for a known committed checkpoint failure, null if uncertain. |

Exit 0 means success. Exit 1 reports `protocol`, `usage`, `rejected`,
`storage` or `internal`. Exit 2 reports `checkpoint` and includes
`snapshot=false`, the creation key or null, and the saved result.
A multi-step command may have committed earlier work. Inspect state before
retrying after interruption, ambiguous output or any unconfirmed write.
The CLI masks exception text. Treat results as private, untrusted data.

Discover versions, error codes, capability names and the inclusive schema
range with `contract`. Within CLI version 1 clients can ignore additional
response fields. Stable results include `add.task` (integer), `claim.claim`
(string), `finish.submission` (digest), `show.stage`, `show.blocked_by`
(integer array), `startup.missing`, `startup.omitted` and `startup.overflow`.
Use `explain TASK` for task, stage, claimed and paused booleans and an array
of reasons. Each reason has a task ID and code from held, scope, resource,
obsolete, source, decision or dependency. Follow each dependency ID with
show. This diagnostic does not reserve a resource or guarantee eligibility.
Check the other command-specific result shapes against the toolkit version.

## Offline adapters

The [provider guide](PROVIDERS.md) specifies the exact closed objects
`aw.provider/1`, `aw.receipt/1` and `aw.extension/1`. Pass the issue result
itself to an adapter. Strip the CLI envelope first. Reject unknown versions,
extra fields, duplicate keys and inconsistent identities. The digest covers
compact sorted ASCII JSON of the payload. It provides no authentication.
Extensions are data only. Additive changes to closed objects require a new
wire contract. Keep authority outside the room.

`test_compatibility.py` constructs a separate offline peer with fixed source
bytes, guide names, protocol identifiers and independently computed hashes.
It exercises Codex, Claude, GitHub Copilot, local and a fictional extension.
Another case recovers an issued request, observes uncertainty and later
completion, corrects a source and verifies the historical receipt. The old
worker and dependent work remain blocked. A recovered completion that
creates a submission binds cited notes and known document digests. Reconcile
only with independent history. Ambiguous JSON evidence is rejected.

## Local acceptance workload

Run each command from a clean source export with Python and SQLite FTS5.

```sh
python -B -m unittest discover -v
python -B aw.py assess
python -I -B assessment.py baseline
python -B qualification.py
```

Keep the original 17 checks separate from the new tests and the
`aw.offline/1` measurements. The suites overlap. Qualification exits nonzero
on a missed target. It creates a disposable room with 100 tasks, 100 notes
and 5000 fictional passages. Record Python, SQLite, operating system and
machine load when comparing runs. In-process timings exclude launching the
interpreter. These targets apply only to this fixture.

| Metric | Target |
|---|---|
| Recovery points | 205 |
| Main database and history | At most 4 MiB and 16 MiB respectively |
| Startup | Up to 4096 encoded units, zero mandatory omissions |
| Add, note, show, recall, startup | Each at most 500 ms at nearest-rank p95 |
| Doctor | One full check at most 2000 ms |

Read commands use 20 repeats. Add and note use 100 samples each. The
workload measures a single trusted local installation. Digest sharing varies
with input entropy. A local recovery point cannot replace a separate backup.
Use [reviewed migration](OPERATIONS.md#recover-or-upgrade) into an empty
destination. Keep the previous room intact. A schema upgrade creates a
separate paused copy. Verify source and vault hashes, guide decisions, claim
invalidation, holds, history, lookup and retry identities before resuming.

## Before 1.0

Keep this experimental build on a local filesystem with trusted participants.
Avoid synchronized folders, shared services and concurrent use of restored
branches. Account for database growth and disk headroom well below the
32 MiB write limit. A dense dependency graph, full history read, retention
review or broad search can be expensive. Use compact startup and inspect
overflow before acting. Actor strings are assertions. The tool cannot
guarantee exactly-once external effects or authenticate evidence.

Still outstanding are independent client discovery and permission checks,
live provider and model behavior, native handoff, cold resume, real spending
limits, independent disaster recovery, extension review, sustained contention,
crash and power-loss trials, and qualification on other platforms and Python
versions. No online service or paid model is required to run the offline suite.
