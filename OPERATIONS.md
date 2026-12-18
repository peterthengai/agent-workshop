# Operating a room

Run these commands from an initialized room unless specified. Assign one
trusted operator. This role is an agreement between people. Anyone with
write access can act as the operator. Use local, access-controlled storage.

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
every 0.3 seconds while waiting for its child process. Existing task claims
remain visible. Evidence, receipts, release and close remain available.

**Cancel independent client runs, subagents and schedules in their own
systems.** This tool has no authority over them. Confirm they actually stopped
before closing orphaned tickets. To reopen admissions, run
`python aw.py --actor operator start`. Cancelled jobs stay cancelled. Timers stay disabled.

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

Each successful room record mutation creates a full plaintext SQLite snapshot and JSON
receipt in `checkpoints/`. Monitor disk space. There is no automatic cleanup.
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
at an active database. Restore accepts schemas 1 through 3, creates new guides and
copies the database into a paused room. It leaves the source alone. Custom
guides and older snapshot files remain in the old room. Keep the original
until you confirm the new copy. Check status, agents, open tasks, jobs and
a known search result. Reconcile reservations with any work performed after
the snapshot before starting. Avoid operating both copies concurrently.
