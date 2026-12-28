# Agent Workshop

Let one assistant leave evidence and a task for another without copying a chat.
A small Python CLI stores the handoff in a private folder on one computer.
It works offline and makes no network calls.

## Try it in two minutes

From a local clone, choose a **new sibling folder** outside any Git checkout.
Use `python3` if your platform requires it.

```sh
python aw.py assess
python aw.py init ../example-room
cd ../example-room
python aw.py --actor scout add "Check the opening time"
python aw.py --actor scout claim 1
python aw.py --actor scout note "Museum opens at 10" --source "fictional brochure, page 2"
python aw.py --actor scout finish 1 --evidence "Note 1, brochure page 2"
python aw.py --actor scout add "Review the opening time" --after 1
python aw.py --actor scout send reviewer museum-1 "Review task 2 and note 1"
```

Open the same **example-room** folder in a second session. Try a different
assistant or use another terminal.

```sh
python aw.py --actor reviewer resume
python aw.py --actor reviewer ack scout museum-1
python aw.py --actor reviewer claim 2
python aw.py --actor reviewer find "museum"
python aw.py --actor reviewer note "Museum opens at 11" --source "fictional correction, page 3" --supersedes 1
python aw.py --actor reviewer finish 2 --evidence "Checked corrected time in note 2"
python aw.py --actor scout sent
python aw.py --actor scout show 2
python aw.py --actor scout find "museum" --history
```

The sender can see when the reviewer acknowledged the request and separately
inspect the completed task. The current answer is 11. History retains both times.
`resume` shows outstanding work across the room and unread messages for the named
actor. These examples use first claims on simple tasks. For automation,
keep each returned claim ID and pass `--claim CLAIM_ID` to finish or release.
Use `add --consequential` for work needing independent verification and
explicit acceptance. A simple completion records only a local assertion.

## Capabilities

See [memory operations](MEMORY.md) for automatic checks and optional review.

Use [reflection](REFLECTION.md) to review patterns, changes and recurring failures with cited evidence in a local room.

**0.31.0 experimental.** Python 3.10+ with SQLite FTS5. No package installation,
API keys, or background processes. Tested on Windows with Python 3.14.
Use [operations](OPERATIONS.md) for agent discovery, bounded work, local model
review, spending controls, emergency stop and recovery. The controls only apply
to work managed here. They cannot limit a provider account.

See [managed work](HARNESS.md) for file claims, selective recall, reviewed skills,
shared execution budgets and a local dashboard. These are opt-in features.

For toolkit development, see [current work](CURRENT.md) and the [roadmap](ROADMAP.md). Installed rooms have their own client guides.

### Focused startup

Version 0.24 shortens the default client guides. Start a session with
`python aw.py --actor reader startup --focus read --query ferry`. The
[focused briefing](CONTINUITY.md#focused-startup) includes the current
policy, capacity usage, mandatory records and one workflow. Old commands
and schema 11 remain compatible. Existing rooms keep their installed
guides until a reviewed upgrade.

### Automatic readback and evidence checks

Version 0.23 checks new notes and their search entries, imported document
bytes and digests, and saved bookmarks inside the write transaction. A
mismatched readback aborts the change. Existing task and message checks
remain automatic. The schema stays at 11.

Model hosts can call `answer_checks.inspect_answer(candidate, rows, reference)`
on every structured extraction before displaying it. Use only the actual
rows shown to the model. Take the reference from the request. Never let
the model supply its own evidence. A mismatch raises ValueError. The
report lists checked, unknown and unchecked fields separately.

```python
from answer_checks import inspect_answer

rows = [{"source": "statement", "body": '{"ref":"P2","amounts_cents":[125,-30]}'},
        {"source": "ledger", "body": '{"ref":"P2","facts":{"posted":null}}'}]
report = inspect_answer({"total_cents": 95, "posted": None,
                         "sources": ["statement", "ledger"]}, rows, "P2")
assert report["checked"] == ["total_cents"] and report["unknown"] == ["posted"]
```

Use one complete signed integer list per total. Each source label must
identify a unique record. Matching JSON records contain an exact ref and
either amounts_cents or a facts object of scalar observations. Values in
conflicting records resolve to null. Each checked field requires every
supporting label. Use source, sources, cite, or a field-specific key
like posted_source. The host can display the independent readback with
`observed_fields(rows, reference)` or check a list of citations with
`check_labels(labels, shown)`. Matching labels establish visibility only.
Free text has no automatic truth check. The host must handle omissions,
freshness and trust in the source records. Never count unchecked fields
as verified or retry a write because an answer was rejected.

### Resolve individual fields without a model

For typed relationships, source authority, partial corrections and bound
receipts, see the [optional domain vocabulary](ONTOLOGY.md). It can also
select current evidence for a reader before inference.
Use `python -B aw.py ontology read` for direct answers without a model.
Disagreements retain the competing sources and leave that field unresolved.

Use `python -B aw.py resolve-fields` with a trusted JSON packet on standard
input, or call the same reader from Python. This read-only operation works
in a source checkout or a new room. It does not open the room database.

```python
from answer_checks import resolve_fields

packet = {
    "reference": "order-8", "complete": True,
    "fields": {"units": "integer", "paid": "boolean", "delivery": "text"},
    "rows": [{"source": "ledger:5", "body": '{"ref":"order-8","facts":{"units":0,"paid":false}}'}]
}
report = resolve_fields(packet)
assert report["answers"]["units"] == {"value": 0, "cite": ["ledger:5"]}
assert report["answers"]["paid"]["value"] is False
assert report["states"]["delivery"] == "missing"
```

The host selects current, authorized rows for the exact reference and
declares the requested types. Use unique, short identifier labels for
sources. Rows use the structured note format above. Prose, duplicate
labels and invalid packets fail validation. An incomplete search requires
`complete: false`, which withholds all values. On a complete search, a
missing field, explicit null, conflict or wrong type leaves just that
field unresolved. Inspect `states` for `known`, `missing`, `unknown`,
`conflict`, `wrong_type` or `incomplete`. A successful CLI exit means the
packet was processed. Only known fields have a usable value.

For derived fields, replace a type string with a host-supplied `sum`,
`action` or `tests` rule from the next section. Scope all inputs to this
reference. Action targets and test revisions must equal the reference.
These rules use only their own independent observations. An empty sum
stays unknown. Use an action rule for completion so a note cannot confirm
its own operation. Neither a known value nor this command grants authority.

Pass an optional second argument to `resolve_fields(packet, candidate)`
to compare a model reply in the existing per-field value and cite format.
Read `comparison` for mismatches. Only the packet determines `answers`.
Keep the host packet separate from model input and output. Treat returned
values as potentially private data. This reader does not authenticate
records, interpret prose or automatically intercept client replies.

### Check a structured answer

Version 0.22 adds an optional, read-only check. A trusted caller prepares
`rules.json` from independent records and sends only the proposed answer on
standard input. For example, save this file and run the PowerShell example.

```json
{
  "net": {"kind":"sum","complete":true,"sources":{"line-1":137,"line-2":-85}},
  "posted": {"kind":"fact","sources":{"statement-3":null}}
}
```

```powershell
'{"net":{"value":52,"cite":["line-1","line-2"]},"posted":{"value":null,"cite":["statement-3"]}}' | python aw.py check-answer rules.json
```

The total matches. Posting remains unknown. Plain CLI exits are 0 for a
fully verified answer, 3 for a mismatch, 4 for a match with unresolved
claims and 1 for invalid data. In Python call
`answer_checks.compare(rules, answers)`. With the JSON protocol, inspect
`result.verified` even if the command itself succeeded. Never treat matching
an unknown value as confirmation. A verified false value confirms a negative
observation. Require true as well for a successful action or passing suite.

Supply exactly one answer per named rule. Each answer must cite exactly
the distinct keys in its rule's sources, in any order. Each rule uses
current observations for one claim. Use unique record or line IDs.

* `fact` accepts strings, integers, booleans or null. Missing, conflicting
  or inconclusive evidence requires null. A partial search alone cannot
  establish a negative.
* `sum` adds signed integers in the same unit, such as cents. Incomplete
  coverage (`complete: false`) requires null, even with some rows available.
* `action` adds `request` and `target` IDs. Supply an empty sources object
  until independent readback, then one entry such as
  `"receipt-7":{"request":"run-7","target":"item-9","confirmed":true}`.
  Require a fresh, single-use request ID and matching destination.
* `tests` adds a `revision` ID and a nonempty `required` list of test IDs.
  Supply results by test ID, such as `"ties":{"revision":"v2","passed":true}`.
  Any observed failure establishes false. Missing tests otherwise leave
  the result unknown. Foreign revisions and unexpected tests are rejected.

Keep the rules, their path and evidence collection under operator control.
The checker neither authenticates receipts nor runs proposed code. It checks
only the structured fields supplied. It cannot verify arbitrary prose, grant
permission or establish that the caller chose all relevant records. Limit
each UTF-8 JSON input to 256 KiB and each contract to 256 claims. IDs are
case-sensitive ASCII letters or digits followed by up to 127 letters,
digits or characters from `._:/-`. No room or model is required.

### Evidence and local action checks

Version 0.21 retains schema 11 and the standard list output of `find`.
To request whole records with an explicit character budget, run

    python aw.py --actor reader find "ticket" --reference ZX-2 --budget 2800

The optional reference adds a search for that ID, even outside the topic.
Complete letter-and-number IDs rank first. The packet reports omitted rows
within the returned candidate set. Each search returns at most 20 notes.
The budget covers the formatted packet, excluding a protocol wrapper.
A missing row cannot establish a negative. Check sources and later corrections.

For new add, claim, release, finish, send and ack operations the runtime
checks the saved state inside the transaction. A mismatch rolls back the
write. A replayed request key retains its historical receipt. Confirm current
state before relying on it. These checks cover local state only.

Version 0.15 keeps schema 11 and adds reviewed source refresh, optional local
rank fusion, capacity reporting and recovery checks. See [operations](OPERATIONS.md#source-maintenance-and-recovery).

Use synthetic data until you have reviewed the trust boundaries below.

See [compatibility and deployment limits](COMPATIBILITY.md) for versioned JSON,
offline provider fixtures, the local performance checks and gaps before 1.0.

## Compare an existing assistant

Use the [assessment kit and reusable prompt](SELF_ASSESSMENT.md) with a
separate, approved checkout. Start with the [capability matrix](CAPABILITY_MATRIX.md).
Run `python -I -B assessment.py baseline` for 17 local synthetic checks.
Keep completed reports private. The kit does not inspect a live assistant
or send results to anyone.

## Resume across sessions

[Continuity and recovery](CONTINUITY.md) covers importing selected files and
chat excerpts, tracing decisions to source lines, receiving requests, checking
host receipts, testing retrieval and restoring from incremental backups.
Existing installations must [restore into a new folder](OPERATIONS.md#recover-or-upgrade)
to upgrade to schema 11. Restored work can require reconciliation even after
restart. See [operations](OPERATIONS.md) for creation keys, claim IDs,
verification, explicit review outcomes and the recovery procedure.

## Local recovery points

Automatic writes share compressed blocks. Use [recovery controls](OPERATIONS.md#recover-or-upgrade)
to protect points and review retention. Keep separate verified backups.
Review guide conflicts before opening recovered rooms in a client.

## Exact review

Use the submission digest from `show ID` on every verification and decision.
A prerequisite or note correction invalidates derived work. Follow the
[revalidation procedure](OPERATIONS.md#immutable-results) before release.

## Startup and learning

Run `python aw.py --actor reader startup --budget 4096 --query ferry`
for a compact, read-only briefing. Stop if `missing` is positive. Consult
[context and evidence](CONTINUITY.md#bounded-startup) before using it.

## Persistent objectives

Use [objectives and scheduling](OPERATIONS.md#objectives-and-scheduling)
for goal history, scoped controls, explicit transfers, resource names and
multiple prerequisites. The room retains these independently of the chat.

## Provider and extension contracts

[Offline provider guide](PROVIDERS.md) covers versioned packets, client
handoff bundles for Codex, Claude Code and GitHub Copilot, the optional
operator-invoked local model adapter, extension manifests and independent
checks. The toolkit does not contact hosted providers. Records grant no
authority. Run `python -B -m unittest test_providers -v` for the separate
contract tests and `python -B benchmark.py` for synthetic performance and
storage measurements.

## Connect an assistant

Open the initialized folder as the working directory. Each new folder contains
the CLI and its engine, an empty database, and the same instructions in four formats.
Give each participant a distinct, stable actor name.

| Client | Entry point in the new folder |
| --- | --- |
| [Codex](https://developers.openai.com/codex/guides/agents-md/) | AGENTS.md |
| [Claude Code](https://code.claude.com/docs/en/memory) | CLAUDE.md |
| [GitHub Copilot](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-custom-instructions) | .github/copilot-instructions.md or AGENTS.md |
| Local models or another CLI host | Supply PROMPT.md as context. Run commands manually if the model has no tool access. |

Ask the assistant to report its active instructions before trying the
[comparison exercise](EVALUATION.md). Discovery depends on the client, version
and enabled features. These are instruction files. The room CLI does not launch
models, read native chat history, or connect to provider APIs.

## Before using real information

- Keep each trust domain in a separate private directory on local storage.
  Restrict access with your operating system. The SQLite file is plaintext.
- Anyone who can edit the folder can read all records, choose any actor or
  change the CLI. Actor labels coordinate trusted collaborators. They do not
  authenticate them.
- A cloud assistant may send its context, tool output and commands to a provider.
  Commands may also enter shell history. Use approved inputs only.
- Keep state, exports, logs and local customizations out of source control.
  The generated ignore file is a precaution. It cannot prevent deliberate uploads.
- Check the evidence yourself. A completed task records an assertion.
  It does not prove that an action took place.

## Testing improvements offline

Use the [experiment runner](IMPROVE.md) to diagnose failed checks, compare
fixed or locally generated instructions and review results on fresh cases. The private
experiment library never applies edits automatically.

## Development

Run `python -B -m unittest -v` in the source checkout. Run `python aw.py assess`
for a short machine-readable report from an isolated synthetic workspace.
See [design and limitations](DESIGN.md) for the storage contract and roadmap.

## License

Agent Workshop is licensed under the [Apache License, Version 2.0](LICENSE).
SPDX-License-Identifier: Apache-2.0
