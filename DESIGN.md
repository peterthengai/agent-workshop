# Design and limitations

## Boundary

One folder represents one installation. A new installation starts with no
tasks, notes or messages. The initializer refuses existing paths and paths
inside Git worktrees. It copies runtime Python files and generates instruction files
from a common template. Updating the source checkout leaves existing copies
unchanged. Use the new checkout's restore command
to migrate a closed schema 1 through 11 snapshot to a separate schema 11 room. Review
custom guidance separately. There is no automatic updater.

The CLI locates work.sqlite3 beside its own script. Operational commands refuse
to create a missing database. Use `python aw.py --version` to identify a copy.
Times are SQLite UTC timestamps. Writes use transactions with a bounded wait
for a local writer. Avoid network filesystems and synchronized folders.

## Contracts

**Tasks.** A task can have several prerequisites. The needs table includes
the legacy single prerequisite. Adding an edge must leave the graph acyclic.
A task belongs to at most one goal revision. A parent revision invalidates
child bindings until each affected goal and task is explicitly updated. A writer transaction checks all prerequisites and grants one fresh
claim ID. Finish, release, revocation and stop serialize on the same lock.
The first commit wins a race. An interruption cannot undo a committed result.
Each batch checks its starting epoch between local jobs. A stale process
must retain its original claim ID. IDs distinguish attempts, not identities.
Cooperating clients must never substitute the ID of a later attempt.

**Decisions.** Simple tasks can finish directly. Consequential submissions
remain blocked until verification and approval. An event log preserves
attempts, results, uncertainty, reviewer labels, evidence and decisions.
Rejection or requested revision requires a fresh claim and elevates simple
work to consequential review. A receipt, response or reported success
cannot provide acceptance. Results are local assertions by trusted actors.

**Source corrections.** Completion and document links commit together.
Each link points to a document row, so importing earlier bytes again still
creates a new version after an intervening correction. The latest link for
each task and source name controls readiness. A recursive view propagates
stale links through completed and open descendants. Claim and finish check
that view inside the write transaction. Release remains available. Source
approval appends a link with the reviewer and proof. It preserves completion
history, earlier links and bookmarks. The reviewer must check downstream
conclusions before clearing the originating link. See [operations](OPERATIONS.md).

**Notes.** A correction references an earlier note and preserves its text.
Only the latest revision appears in default searches. A note can have at most
one direct successor. SQLite FTS5 matches all search words in the body, returns
up to 20 results in relevance order, and includes source and author. Search
does not establish the truth of the results. Inspect competing sources manually.

**Handoffs.** Sender and request ID identify one message. An identical retry
returns the existing receipt. Reusing the key for different content or another
recipient fails. An acknowledgment clears the recipient's unread entry without
erasing history. The sender sees the latest 20 receipts. A bounded listener can receive a message while running. Check the inbox at the
beginning of each session. Native clients require a host bridge.

**Failures.** Commands write JSON on success. Treat every nonzero process exit
as a failure. Inspect state before retrying an uncertain write. Message sends, acknowledgments and identical document imports support replay. Inputs are data.
The CLI never executes stored text.

## Operator controls

Registration stores one role and capability per name. Registration is optional
for manual tasks. The queue accepts only existing prerequisites and executes
one ready job per write transaction. Workers run synchronously, serializing
database operations with claims, reservations and stop requests. A worker
cannot roll back earlier completed jobs if the next operation fails.

Stop and start each increment a generation counter. An active reviewer checks
both the counter and the pause flag so even a brief stop invalidates the run.
Each normal mutation attempts to record a compressed recovery point. The foreground
path streams larger images via a temporary SQLite backup and hashes an image of at most 1 GiB and checks shared 16 KiB blocks before
reuse. Cost still grows with database size. Expensive relational and full-text
checks run during doctor, full checkpoint and restore. The incremental tier
can preserve logical corruption, so keep verified standalone backups. Another writer may
commit before the snapshot, so the snapshot can include additional changes.
Recovery verifies SQLite, foreign keys, full-text index consistency and the
expected checksum. See [operations](OPERATIONS.md) for failure handling.

## Provider boundary

The room imports only built-in data validators. Issuing a packet is a
single local transition. See [provider contracts](PROVIDERS.md) for the
separate operator-controlled bridge and the limits of receipt checks.
The core never imports executable extensions or invokes a model.

## Remaining boundaries

No user authentication, network sync, automatic provider invocation, billing
integration or permission isolation. An actor with write access can change the
limits. Test client discovery independently. No local check proves what a remote
service processed or charged.

Keep code delivery separate from instance data. Do not merge a working
directory back into the distribution. Review every public change independently.
