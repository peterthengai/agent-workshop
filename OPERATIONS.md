# Operating a room

Run these commands from an initialized room unless specified. Assign one
trusted operator. This role is an agreement between people. Anyone with
write access can act as the operator. Use local, access-controlled storage.

See [provider contracts](PROVIDERS.md) for versioned handoffs. Recovery
retires incomplete provider requests. Check the actual host independently.

## Stop work

```sh
python aw.py --actor operator stop
python aw.py --actor operator status
python aw.py --actor operator jobs
python aw.py --actor operator resume
```

Check for `paused: 1`. Stop blocks new claims, reservations, queue entries and
worker batches. It cancels queued jobs. A transaction already in progress can
finish first. The optional local reviewer checks for interruption approximately
every 0.3 seconds while waiting for its child process. Stop revokes active
claims. Consequential attempts and pending delegations go on hold. Inspect
`brief`, `show ID` and `holds` before assigning any replacement work.

**Cancel independent client runs, subagents and schedules in their own
systems.** This tool has no authority over them. Confirm they actually stopped
before closing orphaned tickets. To reopen admissions, run
`python aw.py --actor operator start`. Cancelled jobs stay cancelled. Timers stay disabled.

## Objectives and scheduling

Use a new room for this example. The goal owner can revise the goal and
record the source of each requirement. Replace CLAIM and OFFER with returned IDs.

```sh
python aw.py --actor lead goal route "Plan ferry crossing" --source "request 1"
python aw.py --actor lead requirement route 1 instruction "Day crossing only" --source "request 1"
python aw.py --actor lead goal seats "Check capacity" --parent route --source "plan 1"
python aw.py --actor lead add "Check seats" --goal seats 1 --resource manifest
python aw.py --actor lead add "Check departure" --goal route 1
python aw.py --actor lead add "Combine" --goal route 1 --after 1 --after 2
python aw.py --actor lead claim 1
python aw.py --actor lead offer task 1 peer --claim CLAIM
python aw.py --actor peer accept OFFER
python aw.py --actor lead objective route
python aw.py --actor lead scope goal route pause --proof "Recheck timetable"
python aw.py --actor lead scope goal route resume --proof "Checked current timetable"
python aw.py --actor lead revise route 1 "Plan morning ferry" --source "request 2"
python aw.py --actor lead revise seats 1 "Morning seats" --source "plan 2"
python aw.py --actor lead associate 1 seats 2
```

Use `goals` for the current tree and `objective NAME` for versions,
requirements, task IDs and controls. `goal` and `requirement` support
`--key`. Requirement kinds are instruction (user direction), policy,
dependency (technical need), preference and suggestion (temporary proposal).
Recording a requirement grants no authority. Recheck requirements at each
revision. Stale associations block work. Reassociate each affected task to
the new revision after checking it. Completed tasks need verification again.

Use `scope task ID` or `scope goal NAME` with pause, resume or cancel and
--proof. Resume changes only that scope. Cancellation is terminal. Affected
claims expire, including downstream claims. Interrupted consequential work
requires reconciliation. Scope actions are recorded locally. Operators
must stop any external effects separately.

Use `depend TASK PREREQUISITE` on an unclaimed open task to add an edge.
Cycles fail transactionally. All prerequisites must be current. Use repeatable
`--resource NAME` for shared local resources. Claims check all names in the
same transaction. Claims, uncertain, submitted or verified results and held consequential
work reserve their names. Reconcile holds before resolving conflicts.

Use `offer goal NAME ACTOR` or the task form above, then `offers` and
`accept OFFER` as the recipient. Until acceptance the sender owns the work.
Acceptance rotates a task claim without releasing resources. A newer offer
replaces the pending one. Stop and restore expire offers. Goal transfers
leave individual task owners unchanged. Actor names are cooperative labels.

## Retry a creation

Choose a stable, unique key before the first attempt. Reuse it with exactly
the same actor, command and inputs after a lost response.

```sh
python aw.py --actor operator add "Prepare the manifest" --consequential --key manifest-1
python aw.py --actor operator note "Scale checked" --source "Log 4" --key scale-check
```

`add`, `note`, `ingest`, `pin`, `register`, `every`, `trial`, `reserve` and
`queue` support `--key`. The command stores a fingerprint of the parsed
inputs and its output with the change in one transaction. An identical
retry returns the original response even if the item has since changed.
Inspect current state before acting. Reusing a key for other inputs fails.
An import retry needs the same path and bytes. Without a key, the original
creation semantics apply. Sends and delegations retain their existing
sender/request identity and return the current retry indicator.

A failed post-commit checkpoint exits 2 with JSON fields `committed: true`,
`snapshot: false`, `key` and `result`. Fix storage and run `checkpoint` or
repeat a keyed creation to obtain a new snapshot. Inspect unkeyed writes
and each completed job in a batch before retrying. A missing response alone
does not prove rollback. Keys cover only records in this database's retained
history. They cannot deduplicate external effects or later writes missing
from a restored copy.

## Execute, verify and decide

For the consequential task above, substitute its task number and the exact
`claim` value returned to the worker. Check `show` for the stage and history.

```sh
python aw.py --actor worker claim 1
python aw.py --actor worker finish 1 --claim CLAIM_ID --evidence "Manifest saved as revision 8"
python aw.py --actor checker verify 1 --submission DIGEST --outcome verified --proof "Opened revision 8 and matched all rows"
python aw.py --actor operator review 1 --submission DIGEST --outcome approve --proof "Approved the independently checked revision"
python aw.py --actor operator show 1
```

| Stage | Meaning and next action |
| --- | --- |
| open | Ready or claimed, subject to prerequisites and holds. |
| submitted | The worker reported execution. Check independent evidence. |
| uncertain | Use `finish --uncertain` for an unknown result. Investigate before acting. |
| verified | Evidence checked. A separate acceptance decision is still required. |
| rejected or revision | Recheck scope and use `claim ID --rework` only for authorized rework. |
| reworking | Finish the new attempt with its claim ID and all current linked sources. |
| accepted | Approved consequential result. Recheck any later source changes. |
| done | Ordinary completion without a verification requirement. |
| cancelled | Closed through reconciliation. Dependents stay blocked. |

Verification outcomes are `verified`, `uncertain` and `failed`. Failure
records rejection. Resolve uncertain execution through verification before
requesting rework. Review requires `approve`, `reject` or `request-revision`.
The tool never interprets proof text. Verification and final acceptance
must use an actor label other than the submitter. The same checker can
perform both steps. Labels cannot prove who performed either step.

Rejection and revision block all descendants, even across completed tasks
and existing claims. Rework requires verification and approval even for a
formerly simple task. Inspect downstream results before clearing the block.
If a claimed result is obsolete, revoke it before accepting a replacement.

Always pass the original claim ID to `finish` and `release`. For compatibility,
a first simple claim by a given actor can omit it. Consequential claims
and repeat claims by the same actor require it. An operator can run
`revoke ID --claim CLAIM_ID --proof "reason"` to invalidate an active attempt.
Releasing or revoking consequential work puts it on hold. Never use an ID
from a later assignment to submit a delayed result.

## Discover agents and run two dependent operations

In a fresh room, try the following. A queued operation is explicit approval
to perform that one local operation when the worker runs.

```sh
python aw.py --actor scout register "Search current notes" lookup
python aw.py --actor checker register "Verify local database" audit
python aw.py --actor operator agents --capability lookup
python aw.py --actor operator note "Ferry at 09:30" --source "sample schedule"
python aw.py --actor operator queue answer scout lookup --query ferry
python aw.py --actor operator queue check checker audit --after answer
python aw.py --actor operator work --limit 2
python aw.py --actor operator jobs
python aw.py --actor operator job answer
python aw.py --actor operator ack scout job.answer
python aw.py --actor operator ack checker job.check
```

Look for two completed jobs. The audit checks database consistency. It
cannot validate the schedule. Results are snapshots of the records at run
time. Check current sources before acting. The worker runs up to ten ready
jobs per invocation and exits. No polling, shell commands, model calls or
automatic retries. A failed transaction can leave a job queued. Inspect
`jobs` (latest 50) before running another batch. Other capabilities are
`manual` for human-directed work and `review` for the separate local tool.

Use `job ID` for a single exact, case-sensitive match, even after receipt
or after the job leaves the list. For a notice keyed `job.answer`, use
`job answer`. This reads the saved record without running anything. Its
`result` is decoded JSON or null for unfinished or cancelled jobs. The
bounded list keeps its original encoded result field.

### Delegate a search

The `lookup` operation searches current manual notes only, like `find`
(up to 20 matches). A separate `recall` registration and explicit queue
approval allow searches across current imported documents, like default
`recall` (up to five passages). Approve this only when all current imports
are in scope. Use a separate room when access must be narrower.

```sh
python aw.py --actor reader register "Search approved imports" recall
python aw.py --actor operator queue timetable reader recall --query ferry
python aw.py --actor reader work --mine
python aw.py --actor operator job timetable
```

Worker responses and job reads identify `current_notes` or
`current_documents` in `scope`, even for an empty result. The worker uses
current versions at execution time. A miss says nothing about other sources
or history. Neither search falls back to the other.

## Immutable results

Use the exact submission digest returned by finish or inspected in show.
Replace DIGEST in the examples. Each attempt has a new identity even when
the text is identical. Decisions record the digest. Rework preserves the
old submission and invalidates late claim IDs and decisions. Cite current
manual notes with repeatable `--note ID`. Recognized note references such
as "note 3" also link existing notes. Arbitrary prose cannot establish a link.

Claim captures the current prerequisite submissions. Superseded notes or
changed prerequisites block derived results and expire downstream claims.
This supersedes automatic resumption after upstream review. Check `show ID`
for obsolete, submissions, current_inputs and basis. Rework incorrect results.
Only if the old conclusion still holds may an independent reviewer use

```sh
python aw.py --actor checker revalidate 2 --submission OLD_DIGEST --basis CURRENT_BASIS --proof "Both terminals have the same fare under tariff 5"
```

This creates a new submission. Verify and approve that new digest. Source
approval also requires an independent actor, current source hash and exact
old submission. It creates a new submission requiring verification even for
a simple task. Review every affected level. Legacy results without proven
input bindings require review. Never automatically fetch the latest digest
to retry an earlier decision.

The current goal owner controls goal tasks. The creator controls standalone
tasks. This applies to scoped controls, revocation, linking, dependencies and
task reconciliation. For migrated standalone tasks the saved owner is the
steward, falling back to the restoring actor or operator. Check show first.
Submitted, uncertain and verified work holds its resources through acceptance.
Cancellation produces a hold in the original room. Check actual effects,
then reconcile the exact hold as cancelled. Restart cannot clear it.
Release of a resource does not reverse effects.

## Link and review task evidence

Use the exact name and full SHA-256 from `catalog` or `recall`. Replace
the uppercase placeholders. Assume task 1 is claimed and its answer depends
on an imported timetable. Repeat `--document NAME SHA256` for each source.

```sh
python aw.py --actor scout finish 1 --evidence "Checked Friday departure" --document timetable OLD_SHA
python aw.py --actor operator ingest timetable revised.txt --replaces OLD_SHA
python aw.py --actor operator brief
python aw.py --actor operator show 1
python aw.py --actor operator recall ferry --name timetable
python aw.py --actor operator review 1 --submission DIGEST --outcome approve --document timetable NEW_SHA --proof "Rechecked line 2. Sunday replaces Friday. Recalculated connections."
```

A revision lists stale links under `task_review` in `resume` and `brief`.
Follow `blocked_by` IDs to the original tasks. Descendants cannot be claimed
or finished while any link is stale. Affected downstream claims expire.
Reconcile any interrupted consequential work before reassignment. Recheck the task and dependent conclusions before reviewing
each changed source. Leave work blocked if the evidence is insufficient.
Source review requires a stale link, the current digest and nonempty proof.
Choose `--outcome request-revision` or `--outcome reject` if the result
cannot stand. Only explicit source approval advances that link. Consequential
tasks then need fresh verification and a separate final approval. Review
records the actor's assertion and cannot verify their reasoning or identity.
`show` preserves the original evidence and lists the full source history.
Reviewing a task leaves bookmark review separate.

For compatibility, full SHA-256 tokens in completion text link matching
imports automatically. Ambiguous names require an explicit link. A stale
digest alone fails. Unrecognized hashes, shortened digests and prose alone
create no links. Only ingested revisions trigger blocking. Use `drift` to
check external files and inspect unlinked tasks manually.

## Limit commitments

Defaults are two slots, zero tokens and zero microdollars. Each open claim
or open reservation counts as one slot, even for the same actor. The worker
needs an available slot and serializes its work inside the database.
Limits are **cumulative per room**. One million microdollars equals one USD.

```sh
python aw.py --actor operator limits --slots 1 --tokens 5000 --micros 0
python aw.py --actor helper register "Manual estimate" manual
python aw.py --actor helper reserve test1 --tokens 600 --micros 0
python aw.py --actor helper close test1
python aw.py --actor operator status
```

Closing frees the slot. The 600 tokens stay reserved. No automatic refund,
expiration or monthly reset. Use a unique ticket and an upper bound before
any manually coordinated work. A reservation cannot authorize spending.
This ledger cannot observe calls made elsewhere. Set real provider limits
independently and avoid paid work when the upper bound is unknown.

## Optional offline review

After the examples above, register a reviewer in the room with
`python aw.py --actor reader register "Read notes" review`. From the
**source checkout**, substitute the paths to your room, a trusted local
llama.cpp binary and a trusted local GGUF file.

```sh
python local_review.py ../example-room --actor reader --ticket read1 --cli /path/to/llama-cli --model /path/to/model.gguf --query ferry --question "When does the ferry leave?" --output 144
```

The example reserves 4,240 tokens (4,096 context plus 144 output) at zero
provider cost before launch. The runtime must support the offline and
single-turn flags used in local_review.py. Default timeout is 120 seconds.
The model receives matching current notes via a temporary prompt file.
The wrapper returns one structured answer, a matching source label and
unknowns. Malformed responses fail. A matching label does not guarantee an
accurate answer. Treat all output as untrusted. No model text is executed
or automatically saved as a finding. The child process runs with your local permissions.

## Recover or upgrade

Automatic writes store compressed, shared blocks in `checkpoints/history.sqlite`.
Treat the room, history and vault as sensitive plaintext. An unchanged retry
checks and repairs reusable blocks. A point shares the room's failure domain.
Keep an independent verified vault. Reserve space for history, full backups
and temporary copies. The mutation limit is 1 GiB of database pages. Split
work well before that point to leave space for reconciliation and controls.
The history and vault require separate monitoring.

Run the following as a trusted operator after inspecting current state.
Substitute exact point IDs and a fresh plan digest.

```sh
python aw.py --actor operator points
python aw.py --actor operator protect ID
python aw.py --actor operator retain --keep 30
python aw.py --actor operator retain --keep 30 --apply PLAN_DIGEST
python aw.py --actor operator rollback ID ../new-room
```

Only apply an independently authorized plan after checking the drop list.
Retention verifies all kept points, then removes unprotected older entries
and unused chunks in one transaction. The newest point always remains.
Space becomes reusable by SQLite. No automatic pruning, unprotect operation,
secure erasure or removal of standalone files or vault objects is provided.
Rollback checks the point and builds a separate paused branch. Inspect
`lineage` for branch IDs, parent, source digest or point and previous schema.
Return to the original only after reconciling any later activity in both branches.

Full checkpoints retain the standalone SQLite file and JSON receipt format.
A snapshot failure after commit leaves the change in the live database.
Inspect state before retrying. To take a fresh snapshot on demand, run
`python aw.py --actor operator checkpoint` and retain its file name and
SHA-256 independently. Keep protected off-device copies. A digest stored
beside a file alone cannot establish trust.

From the new source checkout, choose a **nonexistent** destination outside
Git. Replace the example values with the snapshot path and trusted digest.

```sh
python aw.py restore ../old-room/checkpoints/ID.sqlite3 ../recovered --sha256 TRUSTED_DIGEST
```

For 0.1 rooms, stop all writers first and take a trusted standalone SQLite
backup of work.sqlite3. Compute its SHA-256 independently. Never point restore
at an active database. Restore accepts schemas 1 through 11, creates new guides and
copies the database into a paused room. It leaves the source alone. Custom
guides and older snapshot files remain in the old room. Keep the original
until you confirm the new copy. Check status, agents, open tasks, jobs and
a known search result. Reconcile reservations with any work performed after
the snapshot before starting. Avoid operating both copies concurrently.

Schema 11 requires a new destination. Do not copy new modules over an old
room. A restore from schemas 1 through 3 links full matching digests in old
task evidence to every matching name and its earliest matching version.
Check `task_review` for conservative matches and inspect tasks without
digests separately. To retain custom guides use [vault recovery](CONTINUITY.md#back-up-and-restore)
and review the recovered instructions before resuming. Keep prior snapshots.

Explicit checkpoints from schema 10 onward include the four guides. For older
database-only files recover custom guides separately. Vault recovery and
rollback compare the original template, saved text and current template.
Known unchanged defaults upgrade. Unchanged templates keep local edits.
Unknown originals and divergent edits require operator review. Inspect
`guides --text` as inert data, compare the proposed files and merge in the
new folder only. Run `resolve-guide PROMPT.md --sha256 INSTALLED --proof REASON`
using the exact digest from `guides` after review. Repeat for each conflict.
The prior bytes remain in the archive. Confirm all four files and run
`doctor` before start. A pending review prevents start.

## Reconcile interrupted work

Restore disables timers and holds queued jobs, unfinished tasks and pending
delegations. A schema 4 source review had no explicit decision. The upgrade
retains its proof and holds the task for verification. Historical simple
completions remain simple. `start` never clears a hold. Review reservations
separately. Never assume that an old snapshot contains the latest outcome.

1. Inspect `brief`, `holds`, `job ID`, `show ID` or `deliveries`. Check the
   original room or an independent execution log for later activity.
2. If independent history is missing or inconclusive, leave the item held.
   Otherwise prepare one UTF-8 JSON record per hold using its exact ID,
   kind and item string. Delivery items use `sender/request`.
3. Run `python aw.py --actor operator reconcile HOLD_ID record.json`.
   A later restore issues fresh hold IDs. Keep the original evidence.

```json
{"hold":"HOLD_ID","kind":"job","item":"check1","outcome":"cancelled","proof":"Original audit log entry 42 records cancellation"}
```

For 1 to 200 reviewed records use `reconcile-many batch.json` with a JSON
array of the same evidence objects in prerequisite order. Validation and
resolution share one transaction. Include `--authorize-retry` only when
approving every eligible confirmed non-execution in that batch. Omit uncertain
items and leave them held. Inspect `holds` for both resolved and pending rows.

Use `cancelled` to close an item or `completed` to record evidence of a
prior execution. A reported job gets no invented result and cannot satisfy
a job prerequisite. A reported task needs verification and acceptance.
Interrupted delivery IDs remain retired in every case.

Only confirmed `not-run` evidence plus the separate `--authorize-retry`
flag can return a held job to the queue or permit a fresh task claim.
Resolve prerequisites first. A previously submitted uncertain action cannot
use this shortcut. A fresh task attempt requires consequential review.
For a retired delivery, `not-run` takes no retry flag. Any new delegation
needs separate approval and a fresh ID. The CLI checks the record structure
and exact hold binding. The operator must verify the source and its currency.
No local recovery procedure guarantees exactly-once external execution.

## Source maintenance and recovery

The 0.12 through 0.15 work ships together in 0.15.0. A room on schema 11 needs no database conversion. Back up and verify it first. Update all runtime modules together, including adoption.py. Leave local guides and data in their original room.

A trusted operator can check a set of previously imported documents against fresh local files. For example, save `{"ferry":"guide.txt"}` next to guide.txt in sources.json. Run the following in the room.

    python aw.py --actor operator refresh-plan sources.json
    python aw.py --actor operator refresh sources.json --apply REVIEWED_DIGEST
    python aw.py --actor operator doctor

Review the original changes first. The digest covers actor, installation, directory, selectors, kinds and old and new hashes. Changed input requires a new plan. Only relative paths within the manifest directory are accepted. Limit batches to 128 names, 4 MiB per file and 16 MiB total. The command adds revisions in one transaction, preserves earlier evidence, invalidates dependent decisions and flags old pins. Reconcile and re-pin after review. No unattended job runs.

For optional local retrieval use `corpus` to obtain the current digest and passages. Treat them as private and untrusted. Supply the exact query and a complete local embedding map for the same room in a JSON file of up to 4 MiB. For a single passage with ID 7 the shape is

    {"corpus":"DIGEST","query":"boat","model":"example","vector":[1,0],"passages":{"7":[1,1]}}

Run `python aw.py --actor operator hybrid boat --vectors local.json`. Use one model for all vectors. The CLI checks dimensions and hashes, but cannot attest model identity or vector quality. It combines up to 50 lexical and 50 positive cosine matches using reciprocal rank fusion with constant 20. It makes no model calls. Ordinary recall stays lexical. Do not put vectors or exports in Git. This small-corpus feature loads all passages in memory.

Use `capacity` to check page bytes and a 75% review threshold. The 1 GiB per-room guard bounds foreground recovery costs. It does not allocate space or limit original files. Beyond 32 MiB the incremental path streams a temporary SQLite image in 16 KiB chunks. It still hashes every page. Full exports, vault verification, restore and large searches may need several times the database size in RAM and disk. Keep headroom. Run `python -I -B scale_check.py` separately to measure local costs on synthetic partially compressible data near 32, 64, 128, 256 and 1024 MiB. Allow several GiB of free space. This tests storage and recovery, not large search performance.

After a process interruption stop other writers, inspect task and request keys, then run `recovery-status`. It checks the observed image and guides against a verified incremental point. If uncovered, check originals and run `doctor` before `repair-point`. Confirm coverage again and keep a separately verified vault. Never infer a failed transaction from a missing receipt. Repair saves current state and cannot recover lost edits. It cannot certify unrelated history. The tests stop child processes before and after commit and exercise simultaneous keyed submissions. Hardware failure and prolonged contention remain untested.
