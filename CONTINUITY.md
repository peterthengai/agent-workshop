# Continuity and recovery

Start in a fresh room created with the [quick start](README.md). Use a
trusted operator and only local files approved for this room. All examples
use fictional data. Run commands from the room unless specified.

## Start a session

```sh
python aw.py --actor operator brief
python aw.py --actor operator doctor
python aw.py --actor operator catalog --kind skill
```

Read the pause flag, holds, active tasks, inbox, pending requests and current
bookmarks. Review stale bookmarks against newer evidence. Check finished
requests in `deliveries`. A full transcript is unnecessary. A missed source
cannot be detected unless someone registered or checked it.

## Focused startup

Choose a focus for the assignment. Run one command in the room.

~~~sh
python aw.py --actor reader startup --focus read --query ferry
~~~

| Focus | When to use it |
| --- | --- |
| read | Look up current notes and imported evidence |
| task | Check the assignment, claim work and record its outcome |
| handoff | Inspect incoming requests and confirm delivery |
| provider | Check adapters, packets and saved results |
| review | Verify an exact submission and inspect blockers |
| recovery | Review restoration and reconcile holds |

The last required record in a complete focused response contains a small
command list, checks and resource usage. Together with the required policy
it covers the status counters at that snapshot. The list grants no authority
and does not change the commands available to clients. An adapter can show
just those names and request `COMMAND --help` for an individual operation.
The host remains responsible for permissions, action limits and tool exposure.
When paused, the workflow has no commands. When required records are
missing, the workflow is absent. In either case skip model dispatch.
Never substitute the full menu. Intersect suggestions with local permissions
and validate the selected command and arguments before use. Operators can
still use recovery commands directly.

All mandatory records still apply to every focus. Stop on missing records
and inspect the same focus with `--full`. Optional matches can be omitted.
Use `show ID` and `explain ID` for specific task state, `resume` to read
messages and `brief` for broader work discovery. Recheck state immediately
before a consequential action. The plain startup format is unchanged.

## Bounded startup

```sh
python aw.py --actor reader startup --budget 4096 --query ferry
python aw.py --actor reader startup --full --query ferry
python aw.py --actor reader detail passage 1
python aw.py --actor reader detail document timetable
python aw.py --actor reader changes --limit 20
python aw.py --actor reader changes --after CURSOR
```

A single read transaction covers restrictions, unresolved work and selection.
One unit reserves one compact ASCII JSON byte, including two bytes for the
line ending. This conservative token estimate works for common byte-based
tokenizers. It excludes host prompts, wrappers and tool overhead. Reserve
those separately and verify the actual provider limit. The minimum is 128.
Small rooms retain the original brief format. Above 128 combined rows of
work, dependencies, inbox, guides and associated records, brief returns
`compact`, policy and a 16384-unit startup instead. Use explicit detail commands.

`missing` counts omitted mandatory records and `omitted` counts skipped
optional groups. `overflow` flags either case. **Stop if missing is nonzero.**
Inspect startup --full with the same query outside a constrained prompt.
Missing mandatory records suppress all optional selections. Goals, candidate
work, reviewed lessons, decisions, assumptions and preferences are contextual.
Policy, user instructions and technical dependencies stay visible even for
older goal revisions, labeled retired. Resolve conflicts with the operator.
None grant authority. Use `requirement ... --topic route` for exact conflict
groups by goal revision and topic. Different active text in one group requires
review. Record a new goal revision and current requirements to supersede it.
Pass `--scope GOAL REVISION` to insight or reconsider for goal-specific
knowledge. Pause, cancellation or revision removes it from selection.
Reconsideration retains the prior scope unless explicitly changed.
Requirements, insights, reconsideration and revalidation accept `--expires YYYY-MM-DD`
(exclusive UTC). Expired and conflicting rules remain visible for review.
Expired lessons leave selection. Expired exceptions block dependents until
fresh review. Recheck startup on date changes and scope changes, even without
a change-feed event.

Queries use current imports including skills and workflows, current manual
notes and matching curated context. Without a query the selection uses
current pins instead of all source passages. Identical bodies share a group
with multiple references. Use detail for a passage, document, note, insight
or requirement. For preference and suggestion references use detail requirement.
Use objective for a goal, show for a task, job for a worker result and
deliveries, holds, offers, status and resume for the corresponding live state.
Source IDs identify versions even if a subsequent command sees a newer room.
Startup scans up to 512 required records and 1024 optional candidates with
a SQLite progress guard at roughly 20 million VM instructions. Routine waits
share a count. Three locators per identical body are shown plus `more_refs`.
When `capped` is true counts are lower bounds. Stop for missing mandatory
context, including the interrupted-query sentinel of one. Use `--full` to
inspect the exhaustive uncapped view with all locators. Explicit drill-down
may be expensive. Changes returns at most 500 entries and substitutes a
`truncated` detail reference for records over 2048 encoded bytes.

The change feed covers documents, notes, insights and requirements. It is
an incremental refresh of current state, not a historical event transcript.
Apply upserts by kind and item. Remove replaced rows from current views.
Repeated changes within a page coalesce. Keep following the returned cursor
while more is true. Store cursors only after applying a page. Unknown cursors
require a fresh read. A restored branch can lack later changes. Reread live
controls and tasks on every startup regardless of the content cursor.

## Decisions, assumptions and lessons

```sh
python aw.py --actor author insight assumption "Ferry runs daily" --document timetable CURRENT_SHA
python aw.py --actor author insight decision "Use ferry" --document timetable CURRENT_SHA
python aw.py --actor author insight lesson "Check holiday exceptions" --document timetable CURRENT_SHA
python aw.py --actor reviewer promote 3 --outcome approve --proof "Checked exceptions in line 5"
python aw.py --actor reader insights --history
python aw.py --actor reader detail insight 1
python aw.py --actor author reconsider 1 "Weekdays only" --document timetable NEW_SHA --proof "Rechecked line 4"
```

Use a current name and full digest. Each record retains author and document
version. Insight creation accepts --key. A revision removes stale entries
from selection and requests reconsideration. Reconsideration creates a new
linked row with proof. An independent label must approve or reject a pending
current lesson. Replacements need new review. Adoption adds inert reference
text only. It cannot edit guides, authorize actions or run extensions.

## Preserve evidence

Create a UTF-8 file named timetable.txt with two lines

```text
Ferry departs Friday at 09:30
Tickets are sold separately
```

```sh
python aw.py --actor operator ingest timetable timetable.txt
python aw.py --actor operator recall "ferry departs"
python aw.py --actor operator recall "Friday at 09:30" --literal
python aw.py --actor operator pin departure 1 "Friday at 09:30" --purpose decision
python aw.py --actor operator context
python aw.py --actor operator drift timetable timetable.txt
```

Use the actual passage ID returned by recall. The example assumes the first
import in an empty room. Document search stems words and requires all terms.
Exact phrases sort first, then FTS5 rank. Literal search uses SQLite lower
and substring matching, with ASCII case folding. Manual notes have their
own `find` index. Document results include the source name, its SHA-256,
the original line number and whether the revision is current.

A change on disk does not replace the stored source. Compare the new file
to the trusted original. Supply `--replaces PREVIOUS_SHA256` to ingest an
approved revision under the same name and kind. Repeating identical content
keeps one revision. Search with `--history` to inspect old passages.
Prior bookmarks move out of the current brief. After reviewing the change,
use pin again with the same bookmark name and a new exact excerpt. Keep
source files separately. No automatic deletion or conflict resolution.

For a conversation, supply one UTF-8 JSON object per line in chat.jsonl.
Select the messages manually and keep the original timestamp and speaker.
Do not include tool output, secrets or unrelated messages.

```json
{"speaker":"guide","time":"2026-01-05T09:10:00Z","text":"The ferry runs on Friday."}
```

```sh
python aw.py --actor operator ingest conversation chat.jsonl --kind chat
python aw.py --actor operator recall "ferry" --kind chat
```

Inputs are limited to 4 MiB per document. Each import stores a full plaintext
copy and a searchable representation. Other kinds are record, skill,
workflow and connector. Import reviewed instructions or capability descriptions
only. Discovery does not execute code, authenticate a provider or confer
authority. All imported text is untrusted, even if it looks like a command.
A separate approved host controls which tools are available.

## Coordinate two sessions

```sh
python aw.py --actor reader register "Review current schedule" manual
python aw.py --actor operator delegate reader request1 "Check Friday departure"
python aw.py --actor reader listen --seconds 10
python aw.py --actor reader ack operator request1
python aw.py --actor reader recall "Friday" --name timetable
python aw.py --actor reader reply operator request1 "Friday 09:30" --proof "timetable line 1"
python aw.py --actor operator deliveries
```

An acknowledgment records receipt. Reply and confirm record reported results.
For consequential work, track the task separately through verification and
approval. Stop or recovery retires pending packets from the actionable inbox
and holds them for reconciliation. Never forward an old packet after interruption.

The receiver can start listening before the request. A listener returns
after an unread message, one ready job for its registered actor, a stop or
the timeout (1 to 300 seconds). A local reply requires prior acknowledgment.
Review the evidence yourself. A duplicate delegate call with the same
sender and ID cannot change the request. Never use a repeated local receipt
as a reason to submit a second remote request.

For an external host, add `--thread THREAD_ID` to delegate. This produces
a packet. It does not send one. Use the approved host tool to forward only
the exact packet once, within the user's authorization. Look up that same
thread and find the matching new completed turn. If uncertain, inspect the
host history before taking any further action. For a browser delegate, keep
the requested site, allowed action and account scope explicit. Keep private
credentials and signed links out of all packets.

A trusted operator normalizes the host readback to one JSON file such as

```json
{"thread":"host1","turn":"turn7","status":"completed","input":"[operator/request2] Check Friday departure","result":"Friday 09:30 per timetable line 1"}
```

Run `python aw.py --actor operator confirm request2 receipt.json`. Confirmation
checks thread, exact input, completion, a nonempty result and turn reuse.
The receipt digest and result are retained. Preserve the original privately.
The CLI cannot authenticate a supplied file or independently verify a
remote action. A host must do that. A local reply cannot complete a routed
request.

## Run offline maintenance

```sh
python aw.py --actor verifier register "Room integrity" audit
python aw.py --actor operator every consistency verifier --seconds 3600
python aw.py --actor operator timers
python aw.py --actor operator tick
python aw.py --actor operator work --limit 1
python aw.py --actor operator disable consistency
```

These commands create only room metadata. An authorized operator or an
existing approved scheduler must invoke tick. Nothing installs a service.
The first run becomes due after the interval. Tick creates at most ten
due audit jobs, coalescing missed intervals. Run work to process them.
Disable stops future admissions for that timer. Stop also cancels queued
jobs. Start never reactivates disabled timers. Use a fresh name to schedule
a new interval. See [operator controls](OPERATIONS.md) for limits.

Doctor checks stored digests, reconstructed lines, search indexes, SQLite
integrity and foreign keys. It flags superseded bookmarks and outstanding
work. Compare with external files separately using drift. Back up before
repairing an index. If only the derived index is damaged, run
`python aw.py --actor operator reindex`. Corrupt original evidence needs
recovery from a trusted copy.

To benchmark recall, put an array in cases.json, for example

```json
[{"query":"Friday departs","source":"timetable","excerpt":"09:30"}]
```

Run `python aw.py --actor operator benchmark cases.json`. Each case returns
the rank of the first matching current source and excerpt in the top five.
A missing match is null. Use unseen cases before generalizing the results.

## Back up and restore

```sh
python aw.py --actor operator backup ../private-vault
```

Keep the returned manifest SHA-256 somewhere trustworthy. Each manifest
identifies all of its 64 KiB chunks. Unchanged chunks are reused. Protect
the whole vault, including every older manifest and shared chunk. Never put
it under Git. Copy it to an approved independent destination and repeat
verification there. Local readback alone cannot demonstrate disaster recovery.

From a trusted source checkout, substitute the saved digest in both commands

```sh
python aw.py verify-backup ../private-vault TRUSTED_MANIFEST_SHA
python aw.py recover ../private-vault TRUSTED_MANIFEST_SHA ../new-room
```

Verification performs an isolated trial restore. Recovery verifies each
object and rebuilds a paused room with the database and four guides subject to template conflict review.
Read the [reconciliation procedure](OPERATIONS.md#reconcile-interrupted-work)
before starting. Older guides may omit claim IDs and explicit review outcomes.
Inspect guides before opening the recovered room in any client. The database
includes original imported documents, history, tasks, handoffs and policy.
The toolkit code comes from your trusted checkout. Separately preserve that
release, unimported files, custom scripts, older snapshots, host receipts,
external services and credentials. This vault covers only the room. Never
restore over live data. Verify brief, doctor, open claims, timers and
known search cases before enabling work. For a legacy database-only upgrade
use [restore](OPERATIONS.md).
